"""The MSU-MR's swath on the ground (docs/design/plugins.md, Meteor-M's
decoding, The geometry, pull request 5), apart from the plugin: where
each pixel of a pass's image lies, whether the image must turn to stand
north up, and the offline map's coastlines and borders drawn into it.

- **Each line's time** from its packets' (``msumr.Segment.seconds``),
  the seconds of a day on the satellite's clock, whose zone no public
  document gives: the whole hours between it and the recording's clock
  are taken from the recording's middle, so that a pass of less than
  half an hour is placed whatever zone the satellite keeps. A strip of
  8 lines takes its channels' median time; the lines' times follow a
  straight line fitted to the strips' (the median of the steps between
  them and of the start that each gives), so that a packet whose time
  reads wrong moves nothing.
- **The satellite** at each line's time from SGP4 (``orbits``): its
  position and its velocity in TEME, its attitude taken as the orbit's,
  its scan's plane across the inertial velocity, the nadir the Earth's
  centre's direction.
- **The scan**, from the MSU-MR's published scanning angle, 54 degrees
  either side of the nadir (``SCAN_HALF_ANGLE_DEG``), which with an
  altitude of 830 km gives the 2,800 km of swath that WMO OSCAR gives:
  the 1,568 pixels of a line at equal steps of angle across it, the
  first on the right of the track (``FIRST_PIXEL_RIGHT``), as a pass
  going south shows west on the left, north up as it comes.
- **A small offset of time and roll** per satellite (``OFFSETS``, by
  catalogue number), fitted on the owner's passes against the
  coastlines, never taken from another program, corrects what the
  elements and the satellite's attitude leave; none is fitted yet.
- **The ground**: each line of sight meets WGS 84's ellipsoid, turned
  Earth-fixed by the line's sidereal time (``orbits.gmst_rad``).
- **The lines**: ``web/map-lines.bin``'s fine coastlines and borders
  (``tools/build_map.py`` describes its format), each point placed in
  the image by the line whose scan's plane holds it, found by bisection
  over the lines, and the angle at which the satellite sees it within
  that plane; a point beyond the swath, behind the Earth or outside the
  pass is left out, and so is a segment longer than ``MAX_SEGMENT_PX``;
  one that crosses the swath's edge is drawn up to it.
  They are drawn a pixel wide into a mask of the image's size
  (``Swath.lines_mask``).
- **The mesh** (``Swath.mesh``, pull request 6): the latitude and
  longitude of a grid of the image's pixels, every ``MESH_ROW_STEP``
  lines across ``MESH_COLUMNS`` columns, by which an interface's map
  warps the image.
"""

from __future__ import annotations

import functools
import math
import struct
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .. import orbits
from . import msumr
from .core import Mesh

SCAN_HALF_ANGLE_DEG = 54.0      # the MSU-MR's scan either side of the nadir
FIRST_PIXEL_RIGHT = True        # a line's first pixel on the right of the track
# Each satellite's offsets of time (s) and roll (degrees, positive to the right of the track),
# by catalogue number, fitted on the owner's passes against the coastlines.
OFFSETS: dict[int, tuple[float, float]] = {}
LINES_PER_STRIP = 8
STRIP_S_RANGE = (0.5, 5.0)      # a strip's step on the clock, 1.2 s as a rule, beyond which the times read wrong
MAX_SEGMENT_PX = 64             # a segment longer than this in the image joins two places that it does not show
MESH_ROW_STEP = 128             # the mesh's rows: every 128 lines, about 140 km, and the last
MESH_COLUMNS = 41               # its columns, evenly across the line, the middle among them: a pixel between them
                                # lies within 8 km of its place, against 20 km with 21, the ground's widening at the edges
LINES_FILE = Path(__file__).resolve().parent.parent / "web" / "map-lines.bin"
_MAGIC = b"RLMAPLN1"
_QUANTUM_DEG = 1e-4             # tools/build_map.py's
_FINE = 0                       # the layers' detail drawn here
_DAY_S = 86_400.0


def line_times(strip_seconds: Mapping[int, float], first: int, last: int, reference_s: float) -> np.ndarray | None:
    """The POSIX time of each line of the strips ``first`` to ``last``,
    from the strips' times of day on the satellite's clock, the whole hours
    between that clock and the recording's taken at ``reference_s``, a
    time of the recording within the pass; None without two strips' times
    or where their step reads wrong (module docstring)."""
    known = sorted((strip, float(seconds)) for strip, seconds in strip_seconds.items()
                   if first <= strip <= last and math.isfinite(seconds))
    if len(known) < 2:
        return None
    strips = np.array([strip for strip, _ in known], float)
    seconds = np.array([value for _, value in known])
    of_day = reference_s % _DAY_S
    apart = np.mod(seconds - of_day + _DAY_S / 2, _DAY_S) - _DAY_S / 2
    hours = 3600.0 * round(float(np.median(apart)) / 3600.0)
    times = reference_s + np.mod(seconds - of_day - hours + _DAY_S / 2, _DAY_S) - _DAY_S / 2
    step = float(np.median(np.diff(times) / np.diff(strips)))
    if not STRIP_S_RANGE[0] <= step <= STRIP_S_RANGE[1]:
        return None
    start = float(np.median(times - step * strips))
    rows = np.arange(LINES_PER_STRIP * (last - first + 1)) / LINES_PER_STRIP + first
    return start + step * rows


def _unit(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.linalg.norm(vectors, axis=-1, keepdims=True)


def _about_z(angle: np.ndarray, vectors: np.ndarray) -> np.ndarray:
    """``vectors`` (n, 3) turned by ``angle`` (n) about the z axis, from TEME
    to Earth-fixed for the sidereal time ``angle``."""
    cos, sin = np.cos(angle), np.sin(angle)
    return np.stack([cos * vectors[:, 0] + sin * vectors[:, 1], -sin * vectors[:, 0] + cos * vectors[:, 1],
                     vectors[:, 2]], axis=1)


def earth_fixed(latitude_deg: np.ndarray, longitude_deg: np.ndarray) -> np.ndarray:
    """Points on WGS 84's ellipsoid, Earth-fixed, in km, shape (n, 3)."""
    lat, lon = np.radians(latitude_deg), np.radians(longitude_deg)
    e2 = orbits.WGS84_F * (2 - orbits.WGS84_F)
    n = orbits.WGS84_A_KM / np.sqrt(1 - e2 * np.sin(lat) ** 2)
    return np.stack([n * np.cos(lat) * np.cos(lon), n * np.cos(lat) * np.sin(lon), n * (1 - e2) * np.sin(lat)], axis=1)


@dataclass
class Swath:
    """A pass's lines placed: each line's satellite position, Earth-fixed
    at its time, and its scan's axes, the nadir and the right of the
    track, in km and unit vectors (n, 3); ``width`` pixels a line."""

    position: np.ndarray
    nadir: np.ndarray
    right: np.ndarray
    along: np.ndarray
    width: int = msumr.WIDTH
    half_angle_rad: float = math.radians(SCAN_HALF_ANGLE_DEG)
    roll_rad: float = 0.0

    @classmethod
    def of(cls, times_s: np.ndarray, r_teme_km: np.ndarray, v_teme_km_s: np.ndarray, roll_deg: float = 0.0,
           width: int = msumr.WIDTH) -> Swath:
        """The swath of lines at ``times_s`` from the satellite's TEME
        positions and velocities there."""
        theta = orbits.gmst_rad(times_s)
        position = _about_z(theta, r_teme_km)
        velocity = _about_z(theta, v_teme_km_s)     # the inertial velocity, seen in Earth-fixed axes
        nadir = _unit(-position)
        along = _unit(velocity - np.sum(velocity * nadir, axis=1, keepdims=True) * nadir)
        right = np.cross(nadir, along)
        return cls(position, nadir, right, along, width, roll_rad=math.radians(roll_deg))

    @property
    def lines(self) -> int:
        return len(self.position)

    def mesh(self, turned: bool = False) -> Mesh:
        """Where a grid of the image's pixels lies, every ``MESH_ROW_STEP``
        lines and the last, and across ``MESH_COLUMNS`` columns, for an
        interface's map; of the image ``turned`` half a turn, north up,
        while it is."""
        rows = np.unique(np.r_[np.arange(0, self.lines, MESH_ROW_STEP), self.lines - 1])
        columns = np.linspace(0, self.width - 1, MESH_COLUMNS)
        latitude, longitude = self.ground(np.repeat(rows, len(columns)), np.tile(columns, len(rows)))
        latitude = latitude.reshape(len(rows), len(columns))
        longitude = longitude.reshape(len(rows), len(columns))
        if turned:      # its first row its last, and its first column too, the columns' grid even
            rows = (self.lines - 1 - rows)[::-1]
            latitude, longitude = latitude[::-1, ::-1], longitude[::-1, ::-1]
        return Mesh(rows.astype(float), columns, latitude, longitude)

    @property
    def step_rad(self) -> float:
        return 2 * self.half_angle_rad / self.width

    def _angle(self, columns: np.ndarray) -> np.ndarray:
        """Each column's scan angle, positive to the right of the track."""
        centre = (self.width - 1) / 2
        offset = (centre - columns) if FIRST_PIXEL_RIGHT else (columns - centre)
        return offset * self.step_rad + self.roll_rad

    def _column(self, angle: np.ndarray) -> np.ndarray:
        centre = (self.width - 1) / 2
        offset = (angle - self.roll_rad) / self.step_rad
        return centre - offset if FIRST_PIXEL_RIGHT else centre + offset

    def ground(self, rows: np.ndarray, columns: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The latitudes and longitudes in degrees of the pixels at
        ``rows`` (integers) and ``columns``, NaN where a line of sight
        misses the Earth."""
        rows = np.asarray(rows, int)
        angle = self._angle(np.asarray(columns, float))
        sight = (np.cos(angle)[:, None] * self.nadir[rows] + np.sin(angle)[:, None] * self.right[rows])
        origin = self.position[rows]
        scale = np.array([1.0, 1.0, 1.0 / (1 - orbits.WGS84_F)]) / orbits.WGS84_A_KM
        o, d = origin * scale, sight * scale
        a = np.sum(d * d, axis=1)
        b = 2 * np.sum(o * d, axis=1)
        c = np.sum(o * o, axis=1) - 1
        discriminant = b * b - 4 * a * c
        distance = np.where(discriminant >= 0, (-b - np.sqrt(np.maximum(discriminant, 0))) / (2 * a), np.nan)
        latitude, longitude, _ = orbits.geodetic(origin + distance[:, None] * sight)
        return latitude, longitude

    def pixels(self, latitude_deg: np.ndarray, longitude_deg: np.ndarray,
               beyond: bool = False) -> tuple[np.ndarray, np.ndarray]:
        """Where the points on the ground at ``latitude_deg`` and
        ``longitude_deg`` lie in the image, rows and columns as floats,
        NaN for those that it does not show (module docstring), or, while
        ``beyond``, those seen beyond the swath's edges too, their columns
        then outside the image's."""
        point = earth_fixed(np.asarray(latitude_deg, float), np.asarray(longitude_deg, float))
        count = len(point)
        row = np.full(count, np.nan)
        column = np.full(count, np.nan)
        if self.lines < 2 or not count:
            return row, column

        def before(index: np.ndarray, which: np.ndarray) -> np.ndarray:
            """Signed: positive while the point lies ahead of line ``index``'s plane."""
            return np.sum((point[which] - self.position[index]) * self.along[index], axis=1)

        everyone = np.arange(count)
        first = before(np.zeros(count, int), everyone)
        last = before(np.full(count, self.lines - 1), everyone)
        inside = np.flatnonzero((first >= 0) & (last <= 0))
        low = np.zeros(len(inside), int)
        high = np.full(len(inside), self.lines - 1)
        while True:
            open_ = high - low > 1
            if not open_.any():
                break
            middle = (low + high) // 2
            ahead = before(middle, inside) >= 0
            low = np.where(open_ & ahead, middle, low)
            high = np.where(open_ & ~ahead, middle, high)
        at_low, at_high = before(low, inside), before(high, inside)
        share = np.where(at_low - at_high > 0, at_low / np.where(at_low - at_high > 0, at_low - at_high, 1), 0.0)
        share = share[:, None]
        position = (1 - share) * self.position[low] + share * self.position[high]
        nadir = (1 - share) * self.nadir[low] + share * self.nadir[high]
        right = (1 - share) * self.right[low] + share * self.right[high]
        sight = point[inside] - position
        down = np.sum(sight * nadir, axis=1)
        angle = np.arctan2(np.sum(sight * right, axis=1), down)
        columns = self._column(angle)
        # Seen from above the point's horizon, within the scan.
        above = np.sum(-sight * point[inside], axis=1) > 0
        shown = (down > 0) & above
        if not beyond:
            shown &= (columns >= -0.5) & (columns <= self.width - 0.5)
        row[inside[shown]] = low[shown] + share[shown, 0]
        column[inside[shown]] = columns[shown]
        return row, column

    def northward(self) -> bool:
        """Whether the satellite goes north over the pass: its image then
        turns to stand north up."""
        return bool(self.position[-1, 2] > self.position[0, 2])

    def lines_mask(self, latitude_deg: np.ndarray, longitude_deg: np.ndarray, starts: np.ndarray) -> np.ndarray:
        """The lines through the points given, each line starting at the
        indices ``starts``, drawn a pixel wide into a mask of the image's
        size, 255 on a line, 0 elsewhere."""
        mask = np.zeros((self.lines, self.width), np.uint8)
        row, column = self.pixels(latitude_deg, longitude_deg, beyond=True)     # a line cut at the edges
        if len(row) < 2:
            return mask
        joined = np.ones(len(row) - 1, bool)
        joined[np.asarray(starts, int)[np.asarray(starts, int) > 0] - 1] = False
        r0, c0, r1, c1 = row[:-1], column[:-1], row[1:], column[1:]
        length = np.hypot(r1 - r0, c1 - c0)
        keep = joined & np.isfinite(length) & (length <= MAX_SEGMENT_PX)
        r0, c0, r1, c1, length = r0[keep], c0[keep], r1[keep], c1[keep], length[keep]
        steps = np.ceil(length * 2).astype(int) + 1     # half a pixel apart
        segment = np.repeat(np.arange(len(steps)), steps)
        start = np.cumsum(steps) - steps
        share = (np.arange(int(steps.sum())) - start[segment]) / np.maximum(steps[segment] - 1, 1)
        rows = np.rint(r0[segment] + share * (r1 - r0)[segment]).astype(int)
        columns = np.rint(c0[segment] + share * (c1 - c0)[segment]).astype(int)
        inside = (rows >= 0) & (rows < self.lines) & (columns >= 0) & (columns < self.width)
        mask[rows[inside], columns[inside]] = 255
        return mask


def _varints(data: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Every LEB128 varint of ``data`` from its start, and the offset of
    each one's last byte."""
    ends = np.flatnonzero(data < 0x80)
    starts = np.concatenate(([0], ends[:-1] + 1))
    lengths = ends - starts + 1
    values = np.zeros(len(ends), np.int64)
    for shift in range(int(lengths.max()) if len(lengths) else 0):
        has = lengths > shift
        values[has] |= (data[starts[has] + shift].astype(np.int64) & 0x7F) << (7 * shift)
    return values, ends


@dataclass(frozen=True)
class MapLines:
    """The offline map's fine coastlines and borders: every point's
    latitude and longitude in degrees, and the index of each line's first
    point."""

    latitude: np.ndarray
    longitude: np.ndarray
    starts: np.ndarray


def read_lines(data: bytes) -> MapLines:
    """The fine layers of a lines file (``tools/build_map.py``); raises
    ValueError for a file that does not read."""
    if not data.startswith(_MAGIC) or len(data) < len(_MAGIC) + 2:
        raise ValueError("not a map's lines file")
    (layers,) = struct.unpack_from("<H", data, len(_MAGIC))
    at = len(_MAGIC) + 2
    raw = np.frombuffer(data, np.uint8)
    latitudes, longitudes, starts = [], [], []
    total = 0
    for _ in range(layers):
        if at + 6 > len(data):
            raise ValueError("a map's lines file cut short")
        _kind, detail, count = struct.unpack_from("<BBI", data, at)
        at += 6
        values, ends = _varints(raw[at:])
        counts, points, index = [], [], 0
        for _line in range(count):
            if index >= len(values):
                raise ValueError("a map's lines file cut short")
            size = int(values[index])
            if size < 1 or index + 1 + 2 * size > len(values):
                raise ValueError("a map's lines file cut short")
            counts.append(size)
            points.append(values[index + 1:index + 1 + 2 * size])
            index += 1 + 2 * size
        at += int(ends[index - 1]) + 1 if index else 0
        if detail != _FINE or not counts:
            continue
        steps = np.concatenate(points).reshape(-1, 2)
        steps = (steps >> 1) ^ -(steps & 1)                 # zigzag
        sums = np.cumsum(steps, axis=0)
        sizes = np.array(counts)
        first = np.cumsum(sizes) - sizes
        before = np.where(first[:, None] > 0, sums[np.maximum(first - 1, 0)], 0)
        absolute = sums - np.repeat(before, sizes, axis=0)
        longitudes.append(absolute[:, 0] * _QUANTUM_DEG)
        latitudes.append(absolute[:, 1] * _QUANTUM_DEG)
        starts.append(first + total)
        total += int(sizes.sum())
    if not starts:
        return MapLines(np.zeros(0), np.zeros(0), np.zeros(0, int))
    return MapLines(np.concatenate(latitudes), np.concatenate(longitudes), np.concatenate(starts))


@functools.lru_cache(maxsize=1)
def map_lines() -> MapLines:
    """The shipped lines file's fine coastlines and borders, read once."""
    return read_lines(LINES_FILE.read_bytes())
