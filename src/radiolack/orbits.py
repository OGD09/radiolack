"""Where a satellite stands, seen from the antenna, and its passes
(docs/design/plugins.md, Satellites, the third plugin, What it is).

SGP4 propagates an element set (elements.py) through ``python3-sgp4``,
Vallado's reference code, which the Debian package recommends: the
``sgp4`` module is imported only when ``propagator`` first runs, and
``SGP4_MISSING`` says what is missing without it, as a SoapySDR source
names its module. The rest is this module's:

- SGP4's positions are in TEME, the true equator and mean equinox of
  the moment; Earth's rotation turns them into Earth-fixed ones by the
  Greenwich mean sidereal time of IAU 1982, as Vallado's ``teme2ecef``
  does, UTC standing for UT1 and polar motion left out: their effect,
  under a second of time and a few metres, is far below the elements'
  own error, a kilometre or more a day after their epoch.
- The antenna stands on WGS 84's ellipsoid, at the latitude and
  longitude of its position (position.py), at height zero: the
  position holds no height, and a few hundred metres change an
  elevation by a fraction of a degree only for a satellite on the
  horizon.
- A ``Look`` gives the satellite's azimuth, from north through east, its
  elevation, its range and its range rate, positive while it moves
  away, and the point under it.
- The Doppler: a downlink at ``f`` reaches the antenna at
  ``f * c / (c + rate)``; an uplink must leave at ``f * c / (c - rate)``
  to reach the satellite at ``f``.
- The passes over a window, 24 hours by default: the times when the
  satellite stands above a minimum elevation, found every ``STEP_S``
  seconds, their rise and set within ``EDGE_S`` and their highest point
  within ``EDGE_S`` too, each with its azimuth. A pass already under way
  at the window's start is searched back up to ``LOOKBACK_S``; one that
  rose before, or sets after the window's end, has no rise, or no set.
"""

from __future__ import annotations

import dataclasses
import datetime
import functools
import importlib
import math
from collections.abc import Sequence
from typing import Any

import numpy as np

from .elements import Elements

SGP4_MODULE = "python3-sgp4"        # the Debian package that brings the sgp4 module
SGP4_MISSING = f"the satellites' predictions need SGP4: install {SGP4_MODULE}"
SPEED_OF_LIGHT_KM_S = 299_792.458
EARTH_ROTATION_RAD_S = 7.292115146706979e-5     # Vallado's, as teme2ecef takes it
WGS84_A_KM = 6378.137
WGS84_F = 1 / 298.257223563
_E2 = WGS84_F * (2 - WGS84_F)
_EPOCH_1949 = datetime.datetime(1949, 12, 31, tzinfo=datetime.timezone.utc)    # SGP4's day zero
_JD_1970 = 2_440_587.5                  # the Julian date of POSIX time's start
DEFAULT_HOURS = 24.0
MIN_ELEVATION_DEG = 5.0                 # the plugin's default (plugins.md, What it is)
STEP_S = 10.0                           # a pass shorter than this above the minimum may go unseen
EDGE_S = 0.1                            # rise, set and highest point to this
LOOKBACK_S = 3600.0                     # a pass under way is searched back this far


class PredictionError(Exception):
    """SGP4 is missing, or cannot propagate these elements to that time (a
    decayed orbit, for instance)."""


@dataclasses.dataclass(frozen=True)
class Observer:
    """The antenna: its latitude and longitude in degrees, on the
    ellipsoid."""

    latitude_deg: float
    longitude_deg: float

    def __post_init__(self) -> None:
        if not (math.isfinite(self.latitude_deg) and -90 <= self.latitude_deg <= 90
                and math.isfinite(self.longitude_deg) and -180 <= self.longitude_deg <= 180):
            raise ValueError("the antenna's position must be a latitude and a longitude in degrees")

    @functools.cached_property
    def ecef_km(self) -> np.ndarray:
        """Where the antenna stands, Earth-fixed, in km."""
        lat, lon = math.radians(self.latitude_deg), math.radians(self.longitude_deg)
        n = WGS84_A_KM / math.sqrt(1 - _E2 * math.sin(lat) ** 2)
        return np.array([n * math.cos(lat) * math.cos(lon), n * math.cos(lat) * math.sin(lon),
                         n * (1 - _E2) * math.sin(lat)])

    @functools.cached_property
    def to_enu(self) -> np.ndarray:
        """The rotation from Earth-fixed axes to the antenna's east, north
        and up."""
        lat, lon = math.radians(self.latitude_deg), math.radians(self.longitude_deg)
        return np.array([[-math.sin(lon), math.cos(lon), 0.0],
                         [-math.sin(lat) * math.cos(lon), -math.sin(lat) * math.sin(lon), math.cos(lat)],
                         [math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)]])


@dataclasses.dataclass(frozen=True)
class Look:
    """A satellite seen from the antenna at ``time_s`` (POSIX time)."""

    time_s: float
    azimuth_deg: float          # from north, through east, 0 to 360
    elevation_deg: float        # -90 to 90
    range_km: float
    range_rate_km_s: float      # positive while it moves away
    latitude_deg: float         # the point under it, geodetic
    longitude_deg: float        # -180 to 180
    altitude_km: float          # above the ellipsoid


@dataclasses.dataclass(frozen=True)
class Pass:
    """A pass above the minimum elevation: its rise, highest point and set,
    in POSIX time, each with its azimuth in degrees. A pass under way at the
    search's start has no rise, one that sets after its end no set."""

    rise_s: float | None
    rise_azimuth_deg: float | None
    highest_s: float
    highest_azimuth_deg: float
    highest_elevation_deg: float
    set_s: float | None
    set_azimuth_deg: float | None


def doppler_hz(frequency_hz: float, range_rate_km_s: float) -> float:
    """How far a downlink at ``frequency_hz`` arrives from it, in Hz, the
    satellite moving away at ``range_rate_km_s``."""
    return frequency_hz * SPEED_OF_LIGHT_KM_S / (SPEED_OF_LIGHT_KM_S + range_rate_km_s) - frequency_hz


def uplink_correction_hz(frequency_hz: float, range_rate_km_s: float) -> float:
    """What to add to an uplink's ``frequency_hz`` so that it reaches the
    satellite there, the satellite moving away at ``range_rate_km_s``."""
    return frequency_hz * SPEED_OF_LIGHT_KM_S / (SPEED_OF_LIGHT_KM_S - range_rate_km_s) - frequency_hz


def gmst_rad(time_s: np.ndarray | float) -> np.ndarray:
    """Greenwich mean sidereal time at ``time_s`` (POSIX time, standing for
    UT1), IAU 1982, as Vallado's ``gstime``."""
    days = np.asarray(time_s, dtype=float) / 86_400.0
    centuries = (days + (_JD_1970 - 2_451_545.0)) / 36_525.0
    seconds = (67_310.54841 + (876_600.0 * 3600 + 8_640_184.812866) * centuries
               + 0.093104 * centuries ** 2 - 6.2e-6 * centuries ** 3)
    return np.mod(np.radians(seconds / 240.0), 2 * math.pi)


def teme_to_ecef(time_s: np.ndarray | float, r_km: np.ndarray, v_km_s: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """TEME's positions and velocities ``r_km`` and ``v_km_s``, each of shape
    (n, 3), at the times ``time_s``, Earth-fixed: the velocity is the one
    that the Earth's rotation sees."""
    theta = gmst_rad(time_s)
    cos, sin = np.cos(theta), np.sin(theta)
    r = np.stack([cos * r_km[:, 0] + sin * r_km[:, 1], -sin * r_km[:, 0] + cos * r_km[:, 1], r_km[:, 2]], axis=1)
    v = np.stack([cos * v_km_s[:, 0] + sin * v_km_s[:, 1] + EARTH_ROTATION_RAD_S * r[:, 1],
                  -sin * v_km_s[:, 0] + cos * v_km_s[:, 1] - EARTH_ROTATION_RAD_S * r[:, 0],
                  v_km_s[:, 2]], axis=1)
    return r, v


def geodetic(r_km: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The latitudes and longitudes in degrees and the heights in km over
    WGS 84 of Earth-fixed positions ``r_km``, of shape (n, 3)."""
    x, y, z = r_km[:, 0], r_km[:, 1], r_km[:, 2]
    p = np.hypot(x, y)
    lat = np.arctan2(z, p * (1 - _E2))
    for _ in range(5):          # Bowring's iteration: below a millimetre after three
        n = WGS84_A_KM / np.sqrt(1 - _E2 * np.sin(lat) ** 2)
        lat = np.arctan2(z + _E2 * n * np.sin(lat), p)
    n = WGS84_A_KM / np.sqrt(1 - _E2 * np.sin(lat) ** 2)
    cos_lat = np.cos(lat)
    height = np.where(np.abs(cos_lat) > 1e-9, p / np.where(cos_lat == 0, 1, cos_lat) - n,
                      np.abs(z) - n * (1 - _E2))
    return np.degrees(lat), np.degrees(np.arctan2(y, x)), height


class Propagator:
    """SGP4 on one element set."""

    def __init__(self, elements: Elements, sgp4: Any) -> None:
        self.elements = elements
        self._epoch_s = elements.epoch_s
        per_minute = 2 * math.pi / 1440.0       # revolutions a day: radians a minute
        satrec = sgp4.Satrec()
        # The catalogue number is the engine's; SGP4's own field takes 5 digits in older releases.
        # WGS 72's constants and the improved mode, as two-line elements are made for and
        # as the published test vectors take them.
        satrec.sgp4init(sgp4.WGS72, "i", 0, (elements.epoch - _EPOCH_1949).total_seconds() / 86_400.0,
                        elements.bstar, elements.mean_motion_dot * per_minute / 1440.0,
                        elements.mean_motion_ddot * per_minute / 1440.0 ** 2, elements.eccentricity,
                        math.radians(elements.arg_perigee_deg), math.radians(elements.inclination_deg),
                        math.radians(elements.mean_anomaly_deg), elements.mean_motion * per_minute,
                        math.radians(elements.raan_deg))
        # Its error after sgp4init means nothing in sgp4 2.15 (Debian 12's): SGP4's errors
        # come with each position instead.
        self._satrec = satrec

    def teme(self, times_s: Sequence[float] | np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """SGP4's positions (km) and velocities (km/s) in TEME at the POSIX
        times ``times_s``, and their error codes, 0 where it propagated."""
        times = np.asarray(times_s, dtype=float).reshape(-1)
        errors = np.zeros(len(times), dtype=int)
        r = np.zeros((len(times), 3))
        v = np.zeros((len(times), 3))
        # Minutes since the epoch, from the epoch kept to the microsecond,
        # which SGP4's own Julian dates would round.
        for index, minutes in enumerate((times - self._epoch_s) / 60.0):
            errors[index], r[index], v[index] = self._satrec.sgp4_tsince(float(minutes))
        return r, v, errors

    def looks(self, observer: Observer, times_s: Sequence[float] | np.ndarray) -> list[Look | None]:
        """The satellite seen from ``observer`` at ``times_s``: None where
        SGP4 could not propagate."""
        times = np.asarray(times_s, dtype=float).reshape(-1)
        r_teme, v_teme, errors = self.teme(times)
        az, el, rng, rate, r = _topocentric(observer, times, r_teme, v_teme)
        lat, lon, height = geodetic(r)
        return [None if errors[i] else Look(float(times[i]), float(az[i]), float(el[i]), float(rng[i]),
                                             float(rate[i]), float(lat[i]), float(lon[i]), float(height[i]))
                for i in range(len(times))]

    def look(self, observer: Observer, time_s: float) -> Look:
        """The satellite seen from ``observer`` at ``time_s``. Raises
        PredictionError where SGP4 cannot propagate."""
        found = self.looks(observer, [time_s])[0]
        if found is None:
            raise PredictionError(f"SGP4 cannot propagate satellite {self.elements.number} to that time")
        return found

    def elevations(self, observer: Observer, times_s: np.ndarray) -> np.ndarray:
        """The elevations in degrees at ``times_s``: -90 where SGP4 could not
        propagate."""
        r_teme, v_teme, errors = self.teme(times_s)
        elevation = _topocentric(observer, times_s, r_teme, v_teme)[1]
        return np.where(errors == 0, elevation, -90.0)

    def passes(self, observer: Observer, start_s: float, hours: float = DEFAULT_HOURS,
               min_elevation_deg: float = MIN_ELEVATION_DEG) -> list[Pass]:
        """The passes above ``min_elevation_deg`` seen from ``observer``
        between ``start_s`` and ``hours`` later: those that set after
        ``start_s`` and rise before the end, in order."""
        if not 0 < hours <= 7 * 24:
            raise ValueError("the passes are searched over up to a week")
        if not 0 <= min_elevation_deg < 90:
            raise ValueError("the minimum elevation lies from 0° to under 90°")
        end_s = start_s + hours * 3600.0
        times = np.arange(start_s - LOOKBACK_S, end_s + STEP_S, STEP_S)
        above = self.elevations(observer, times) > min_elevation_deg
        found = []
        index = 0
        while index < len(times):
            if not above[index]:
                index += 1
                continue
            first = index
            while index < len(times) and above[index]:
                index += 1
            last = index - 1
            rise = None if first == 0 else self._edge(observer, times[first - 1], times[first], min_elevation_deg)
            set_ = (None if last == len(times) - 1
                    else self._edge(observer, times[last + 1], times[last], min_elevation_deg))
            if set_ is not None and set_ <= start_s or rise is not None and rise >= end_s:
                continue
            highest = self._highest(observer, times[max(first - 1, 0)], times[min(last + 1, len(times) - 1)])
            peak = self.look(observer, highest)
            found.append(Pass(
                rise, None if rise is None else self.look(observer, rise).azimuth_deg,
                highest, peak.azimuth_deg, peak.elevation_deg,
                set_, None if set_ is None else self.look(observer, set_).azimuth_deg))
        return found

    def _edge(self, observer: Observer, below_s: float, above_s: float, limit_deg: float) -> float:
        """Where the elevation crosses ``limit_deg`` between ``below_s``, under
        it, and ``above_s``, over it, by bisection: the time over it nearest
        the crossing, where SGP4 propagated, so that a satellite that SGP4
        sees decay during a pass sets where it could still place it. Within
        half EDGE_S, as close as the bracket's middle would be at EDGE_S."""
        while abs(above_s - below_s) > EDGE_S / 2:
            middle = (below_s + above_s) / 2
            if self.elevations(observer, np.array([middle]))[0] > limit_deg:
                above_s = middle
            else:
                below_s = middle
        # To the millisecond, rounded away from the side under the limit.
        rounded = math.ceil if above_s > below_s else math.floor
        return rounded(float(above_s) * 1000) / 1000

    def _highest(self, observer: Observer, low_s: float, high_s: float) -> float:
        """The time of the highest elevation between ``low_s`` and ``high_s``:
        a dense look, then a golden-section search around its best, which
        ends on the highest of its last three times, one where SGP4
        propagated."""
        times = np.linspace(low_s, high_s, max(int((high_s - low_s) / STEP_S) * 4 + 1, 3))
        best = int(np.argmax(self.elevations(observer, times)))
        low, high = times[max(best - 1, 0)], times[min(best + 1, len(times) - 1)]
        ratio = (math.sqrt(5) - 1) / 2
        while high - low > EDGE_S:
            a, b = high - ratio * (high - low), low + ratio * (high - low)
            ea, eb = self.elevations(observer, np.array([a, b]))
            if ea >= eb:
                high = b
            else:
                low = a
        ends = np.array([low, (low + high) / 2, high])
        best_s = float(ends[int(np.argmax(self.elevations(observer, ends)))])
        rounded = round(best_s, 3)
        # SGP4's failures count as -90°: the best end propagated, and so does its rounding unless an
        # error starts within half a millisecond of it.
        return rounded if self.elevations(observer, np.array([rounded]))[0] > -90 else best_s


def propagator(elements: Elements) -> Propagator:
    """SGP4 on ``elements``. Raises PredictionError when the sgp4 module is
    missing."""
    try:
        sgp4 = importlib.import_module("sgp4.api")
    except ImportError:
        raise PredictionError(SGP4_MISSING) from None
    return Propagator(elements, sgp4)


def _topocentric(observer: Observer, times_s: np.ndarray, r_teme: np.ndarray,
                 v_teme: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Azimuths and elevations in degrees, ranges in km and range rates in
    km/s from ``observer``, and the Earth-fixed positions."""
    r, v = teme_to_ecef(times_s, r_teme, v_teme)
    seen = r - observer.ecef_km
    east, north, up = observer.to_enu @ seen.T
    distance = np.linalg.norm(seen, axis=1)
    rate = np.einsum("ij,ij->i", seen, v) / np.where(distance > 0, distance, 1.0)
    azimuth = np.mod(np.degrees(np.arctan2(east, north)), 360.0)
    elevation = np.degrees(np.arctan2(up, np.hypot(east, north)))
    return azimuth, elevation, distance, rate, r
