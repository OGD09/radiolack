#!/usr/bin/env python3
"""Build the offline map's files from Natural Earth's vector data:
docs/design/plugins.md, The map.

Natural Earth's data is in the public domain (https://www.naturalearthdata.com/
about/terms-of-use/). The map takes four of its 1:10m layers, as GeoJSON, from
the repository https://github.com/nvkelso/natural-earth-vector, under
``geojson/``:

- ``ne_10m_coastline.geojson``: the coastlines;
- ``ne_10m_admin_0_boundary_lines_land.geojson``: the borders on land;
- ``ne_10m_populated_places_simple.geojson``: the populated places;
- ``ne_10m_airports.geojson``: the airports.

Download them into a folder of their own, for instance::

    mkdir -p /tmp/natural-earth && cd /tmp/natural-earth
    for name in ne_10m_coastline ne_10m_admin_0_boundary_lines_land \\
                ne_10m_populated_places_simple ne_10m_airports; do
      curl -fsSLO "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/$COMMIT/geojson/$name.geojson"
    done

with ``COMMIT`` the commit that ``SOURCE_COMMIT`` names, then run, from a
checkout::

    python3 tools/build_map.py /tmp/natural-earth

which writes ``src/radiolack/web/map-lines.bin`` and
``src/radiolack/web/map-places.json``, the files that the interface's map
(``web/map.js``) reads. The same sources give the same files, byte for byte.

The lines file, little-endian:

- the header: the bytes ``RLMAPLN1``, then the number of layers, a uint16;
- each layer: its kind (0 the coastlines, 1 the borders) and its detail (0
  the fine lines, drawn when the view spans less than ``COARSE_BELOW_DEG``
  degrees of longitude, 1 the coarse ones, drawn beyond), two uint8, then
  its number of lines, a uint32;
- each line: its number of points, a varint, then its points, each the
  longitude and then the latitude in ``QUANTUM_DEG`` steps, the first as
  zigzag varints of their value, the others as zigzag varints of their
  difference with the point before.

A varint is LEB128: seven bits a byte, the lowest first, the high bit set on
every byte but the last; zigzag maps 0, -1, 1, -2 to 0, 1, 2, 3.

The fine lines keep Natural Earth's 1:10m points within ``FINE_TOLERANCE_DEG``
(Douglas and Peucker's simplification), the coarse ones within
``COARSE_TOLERANCE_DEG``; a line whose bounding box spans less than its
tolerance is left out.

The places file is JSON: ``{"source": ..., "places": [[name, latitude,
longitude, rank], ...], "airports": [[code, name, latitude, longitude, kind],
...]}``, coordinates rounded to ``PLACE_DECIMALS`` decimals; a place's rank is
Natural Earth's ``scalerank``, 0 for the largest, an airport's kind its
``type`` (major, mid, small, military and the like), its code the IATA code,
or the ICAO code without one. Names are written in ASCII, Natural Earth's
``nameascii`` for the places, the accents removed for the airports.
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
import unicodedata
from pathlib import Path

SOURCE_COMMIT = "ca96624a56bd078437bca8184e78163e5039ad19"
SOURCE = ("Natural Earth 1:10m (public domain), "
          f"github.com/nvkelso/natural-earth-vector at {SOURCE_COMMIT[:10]}")

QUANTUM_DEG = 1e-4
FINE_TOLERANCE_DEG = 0.002
COARSE_TOLERANCE_DEG = 0.05
COARSE_BELOW_DEG = 30.0
PLACE_DECIMALS = 4

MAGIC = b"RLMAPLN1"
KIND_COAST = 0
KIND_BORDER = 1
DETAIL_FINE = 0
DETAIL_COARSE = 1

COASTLINE = "ne_10m_coastline.geojson"
BORDERS = "ne_10m_admin_0_boundary_lines_land.geojson"
PLACES = "ne_10m_populated_places_simple.geojson"
AIRPORTS = "ne_10m_airports.geojson"

WEB = Path(__file__).resolve().parent.parent / "src" / "radiolack" / "web"


def simplify(points: list[tuple[float, float]], tolerance: float) -> list[tuple[float, float]]:
    """Douglas and Peucker's simplification of a line: the points kept lie
    within ``tolerance`` degrees of the line given; its ends always stay."""
    if len(points) < 3:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        ax, ay = points[first]
        bx, by = points[last]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        farthest, index = -1.0, -1
        for i in range(first + 1, last):
            px, py = points[i]
            if length == 0:
                distance = math.hypot(px - ax, py - ay)
            else:
                distance = abs(dy * (px - ax) - dx * (py - ay)) / length
            if distance > farthest:
                farthest, index = distance, i
        if index >= 0 and farthest > tolerance:
            keep[index] = True
            stack.append((first, index))
            stack.append((index, last))
    return [point for point, kept in zip(points, keep) if kept]


def lines_of(path: Path) -> list[list[tuple[float, float]]]:
    """The lines of a GeoJSON file of LineStrings and MultiLineStrings, as
    (longitude, latitude) points."""
    data = json.loads(path.read_text(encoding="utf-8"))
    lines = []
    for feature in data["features"]:
        geometry = feature["geometry"]
        if geometry is None:
            continue
        if geometry["type"] == "LineString":
            parts = [geometry["coordinates"]]
        elif geometry["type"] == "MultiLineString":
            parts = geometry["coordinates"]
        else:
            raise ValueError(f"{path.name}: unexpected geometry {geometry['type']}")
        for part in parts:
            lines.append([(float(x), float(y)) for x, y, *_ in part])
    return lines


def zigzag(value: int) -> int:
    return value * 2 if value >= 0 else -value * 2 - 1


def varint(value: int) -> bytes:
    if value < 0:
        raise ValueError("a varint is never negative")
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def quantized(points: list[tuple[float, float]]) -> list[tuple[int, int]]:
    """A line's points in steps of QUANTUM_DEG, a point equal to the one
    before it left out."""
    steps = [(round(x / QUANTUM_DEG), round(y / QUANTUM_DEG)) for x, y in points]
    kept = steps[:1]
    for step in steps[1:]:
        if step != kept[-1]:
            kept.append(step)
    return kept


def encode_line(steps: list[tuple[int, int]]) -> bytes:
    """A line's bytes from its quantized points: their number, then the
    points, the first whole and the others as differences."""
    out = bytearray(varint(len(steps)))
    previous = (0, 0)
    for x, y in steps:
        out += varint(zigzag(x - previous[0])) + varint(zigzag(y - previous[1]))
        previous = (x, y)
    return bytes(out)


def encode_layer(kind: int, detail: int, lines: list[list[tuple[float, float]]],
                 tolerance: float) -> bytes:
    """A layer's bytes: its lines simplified within ``tolerance``, the
    lines smaller than it, or left with a single point once quantized, left
    out."""
    encoded = []
    for line in lines:
        xs = [x for x, _ in line]
        ys = [y for _, y in line]
        if max(max(xs) - min(xs), max(ys) - min(ys)) < tolerance:
            continue
        steps = quantized(simplify(line, tolerance))
        if len(steps) >= 2:
            encoded.append(encode_line(steps))
    return struct.pack("<BBI", kind, detail, len(encoded)) + b"".join(encoded)


def ascii_name(text: str) -> str:
    """``text`` in ASCII: accents removed, other characters left out."""
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return " ".join(folded.split())


def places_of(path: Path) -> list[list]:
    data = json.loads(path.read_text(encoding="utf-8"))
    places = []
    for feature in data["features"]:
        props = feature["properties"]
        name = ascii_name(props.get("nameascii") or props.get("name") or "")
        if not name:
            continue
        x, y = feature["geometry"]["coordinates"][:2]
        places.append([name, round(float(y), PLACE_DECIMALS), round(float(x), PLACE_DECIMALS),
                       int(props.get("scalerank") or 0)])
    places.sort(key=lambda place: (place[3], place[0], place[1], place[2]))
    return places


def airports_of(path: Path) -> list[list]:
    data = json.loads(path.read_text(encoding="utf-8"))
    airports = []
    for feature in data["features"]:
        props = feature["properties"]
        code = ascii_name(props.get("iata_code") or props.get("gps_code") or "")
        name = ascii_name(props.get("name") or "")
        if not name:
            continue
        x, y = feature["geometry"]["coordinates"][:2]
        airports.append([code, name, round(float(y), PLACE_DECIMALS), round(float(x), PLACE_DECIMALS),
                         ascii_name(props.get("type") or "")])
    airports.sort(key=lambda airport: (airport[1], airport[0], airport[2], airport[3]))
    return airports


def build(source: Path, out: Path) -> tuple[Path, Path]:
    """Write the lines and places files from the GeoJSON files in ``source``
    into the folder ``out``; returns their paths."""
    coast = lines_of(source / COASTLINE)
    borders = lines_of(source / BORDERS)
    layers = [
        encode_layer(KIND_COAST, DETAIL_FINE, coast, FINE_TOLERANCE_DEG),
        encode_layer(KIND_BORDER, DETAIL_FINE, borders, FINE_TOLERANCE_DEG),
        encode_layer(KIND_COAST, DETAIL_COARSE, coast, COARSE_TOLERANCE_DEG),
        encode_layer(KIND_BORDER, DETAIL_COARSE, borders, COARSE_TOLERANCE_DEG),
    ]
    lines_path = out / "map-lines.bin"
    lines_path.write_bytes(MAGIC + struct.pack("<H", len(layers)) + b"".join(layers))
    places_path = out / "map-places.json"
    document = {"source": SOURCE, "places": places_of(source / PLACES),
                "airports": airports_of(source / AIRPORTS)}
    places_path.write_text(json.dumps(document, ensure_ascii=True, separators=(",", ":")) + "\n",
                           encoding="ascii")
    return lines_path, places_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="the folder of Natural Earth's four GeoJSON files")
    parser.add_argument("--output", type=Path, default=WEB,
                        help="the folder to write the map's files into (default: the package's web/)")
    args = parser.parse_args(argv)
    try:
        lines_path, places_path = build(args.source, args.output)
    except (OSError, ValueError, KeyError) as error:
        print(f"build_map: {error}", file=sys.stderr)
        return 1
    for path in (lines_path, places_path):
        print(f"{path}: {path.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
