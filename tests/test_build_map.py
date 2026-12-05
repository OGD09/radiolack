"""Checks of tools/build_map.py, which builds the offline map's files from
Natural Earth, on small GeoJSON files of the tests' own, and of the files
that the package ships, which it built."""

import importlib.util
import json
import struct
import tempfile
import unittest
from pathlib import Path

from radiolack.server import WEB_DIR

TOOL = Path(__file__).resolve().parent.parent / "tools" / "build_map.py"
_spec = importlib.util.spec_from_file_location("build_map", TOOL)
build_map = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_map)


def feature(geometry: dict, **properties) -> dict:
    return {"type": "Feature", "properties": properties, "geometry": geometry}


def collection(*features: dict) -> str:
    return json.dumps({"type": "FeatureCollection", "features": list(features)})


def read_varint(data: bytes, at: int) -> tuple[int, int]:
    value, shift = 0, 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, at
        shift += 7


def unzigzag(value: int) -> int:
    return value // 2 if value % 2 == 0 else -(value + 1) // 2


def decode_lines(data: bytes) -> list[tuple[int, int, list[list[tuple[float, float]]]]]:
    """The lines file's layers, as the tests read it apart from map.js:
    each layer's kind, detail and lines of (longitude, latitude)."""
    assert data[:8] == build_map.MAGIC
    (count,) = struct.unpack_from("<H", data, 8)
    at = 10
    layers = []
    for _ in range(count):
        kind, detail, line_count = struct.unpack_from("<BBI", data, at)
        at += 6
        lines = []
        for _ in range(line_count):
            points, at = read_varint(data, at)
            x = y = 0
            line = []
            for _ in range(points):
                dx, at = read_varint(data, at)
                dy, at = read_varint(data, at)
                x += unzigzag(dx)
                y += unzigzag(dy)
                line.append((x * build_map.QUANTUM_DEG, y * build_map.QUANTUM_DEG))
            lines.append(line)
        layers.append((kind, detail, lines))
    assert at == len(data), "bytes left after the last layer"
    return layers


# A coast with a bend that the coarse layer smooths away, an island as a
# MultiLineString, a line smaller than the fine tolerance, and a feature
# without geometry.
BEND = [(10.0, 40.0), (10.5, 40.01), (11.0, 40.0), (12.0, 41.0)]
ISLAND = [(-5.0, 50.0), (-4.9, 50.0), (-4.9, 50.1), (-5.0, 50.0)]
SPECK = [(1.0, 1.0), (1.0005, 1.0005)]
BORDER = [(20.0, 45.0), (20.25, 45.5), (20.5, 46.0)]


class BuildMapTest(unittest.TestCase):
    """build_map.build on four GeoJSON files of the tests' own."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "source"
        self.out = Path(folder.name) / "out"
        self.source.mkdir()
        self.out.mkdir()
        (self.source / build_map.COASTLINE).write_text(collection(
            feature({"type": "LineString", "coordinates": BEND}),
            feature({"type": "MultiLineString", "coordinates": [ISLAND, SPECK]}),
            feature(None),
        ))
        (self.source / build_map.BORDERS).write_text(collection(
            feature({"type": "LineString", "coordinates": [[x, y, 0.0] for x, y in BORDER]}),
        ))
        (self.source / build_map.PLACES).write_text(collection(
            feature({"type": "Point", "coordinates": [2.35222, 48.85661]}, name="Paris", nameascii="Paris",
                    scalerank=0),
            feature({"type": "Point", "coordinates": [-8.61099, 41.14961]}, name="Porto", nameascii="Porto",
                    scalerank=3),
            feature({"type": "Point", "coordinates": [4.83566, 45.76404]}, name="Lyon", nameascii="Lyon",
                    scalerank=3),
            feature({"type": "Point", "coordinates": [19.04, 47.4979]}, name="Budapest", nameascii=None,
                    scalerank=None),
            feature({"type": "Point", "coordinates": [0.0, 0.0]}, name="", nameascii=""),
        ))
        (self.source / build_map.AIRPORTS).write_text(collection(
            feature({"type": "Point", "coordinates": [2.54778, 49.00972]}, iata_code="CDG",
                    name="Charles de Gaulle", type="major"),
            feature({"type": "Point", "coordinates": [-0.5, 44.5]}, iata_code="", gps_code="LFXX",
                    name="Aérodrome d'Essai", type="small"),
            feature({"type": "Point", "coordinates": [1.0, 1.0]}, iata_code="ZZZ", name=""),
        ))

    def test_lines_round_trip(self) -> None:
        lines_path, _ = build_map.build(self.source, self.out)
        layers = decode_lines(lines_path.read_bytes())
        self.assertEqual([(kind, detail) for kind, detail, _ in layers],
                         [(0, 0), (1, 0), (0, 1), (1, 1)])
        fine_coast = layers[0][2]
        # The speck is left out; the bend and the island stay, within a quantum.
        self.assertEqual(len(fine_coast), 2)
        for line, source in zip(fine_coast, (BEND, ISLAND)):
            self.assertEqual(len(line), len(source))
            for (x, y), (sx, sy) in zip(line, source):
                self.assertAlmostEqual(x, sx, delta=build_map.QUANTUM_DEG / 2 + 1e-12)
                self.assertAlmostEqual(y, sy, delta=build_map.QUANTUM_DEG / 2 + 1e-12)
        # The coarse coast drops the bend's middle point, 0.01 degrees off the line.
        self.assertEqual(len(layers[2][2][0]), 3)
        # The border's middle point lies on the line: both details drop it.
        self.assertEqual(len(layers[1][2][0]), 2)
        self.assertEqual(len(layers[3][2][0]), 2)

    def test_places_and_airports(self) -> None:
        _, places_path = build_map.build(self.source, self.out)
        text = places_path.read_text(encoding="ascii")
        document = json.loads(text)
        self.assertEqual(document["source"], build_map.SOURCE)
        # By rank, then by name; Budapest's missing rank counts as 0.
        self.assertEqual(document["places"], [
            ["Budapest", 47.4979, 19.04, 0],
            ["Paris", 48.8566, 2.3522, 0],
            ["Lyon", 45.764, 4.8357, 3],
            ["Porto", 41.1496, -8.611, 3],
        ])
        # By name; the ICAO code without an IATA one; the accents removed.
        self.assertEqual(document["airports"], [
            ["LFXX", "Aerodrome d'Essai", 44.5, -0.5, "small"],
            ["CDG", "Charles de Gaulle", 49.0097, 2.5478, "major"],
        ])

    def test_same_sources_same_files(self) -> None:
        first = [path.read_bytes() for path in build_map.build(self.source, self.out)]
        again = self.out.parent / "again"
        again.mkdir()
        self.assertEqual([path.read_bytes() for path in build_map.build(self.source, again)], first)

    def test_main_reports_a_missing_source(self) -> None:
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(build_map.main([empty, "--output", str(self.out)]), 1)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_unexpected_geometry(self) -> None:
        (self.source / build_map.BORDERS).write_text(collection(
            feature({"type": "Polygon", "coordinates": [ISLAND]})))
        with self.assertRaisesRegex(ValueError, "unexpected geometry Polygon"):
            build_map.build(self.source, self.out)


class EncodingTest(unittest.TestCase):

    def test_varint_and_zigzag(self) -> None:
        self.assertEqual([build_map.zigzag(v) for v in (0, -1, 1, -2, 2)], [0, 1, 2, 3, 4])
        self.assertEqual(build_map.varint(0), b"\x00")
        self.assertEqual(build_map.varint(127), b"\x7f")
        self.assertEqual(build_map.varint(128), b"\x80\x01")
        self.assertEqual(build_map.varint(300), b"\xac\x02")
        self.assertEqual(read_varint(build_map.varint(3_600_000), 0), (3_600_000, 4))
        with self.assertRaises(ValueError):
            build_map.varint(-1)

    def test_simplify(self) -> None:
        straight = [(0.0, 0.0), (1.0, 0.0), (2.0, 0.0)]
        self.assertEqual(build_map.simplify(straight, 0.01), [(0.0, 0.0), (2.0, 0.0)])
        bent = [(0.0, 0.0), (1.0, 0.5), (2.0, 0.0)]
        self.assertEqual(build_map.simplify(bent, 0.01), bent)
        self.assertEqual(build_map.simplify(bent, 1.0), [(0.0, 0.0), (2.0, 0.0)])
        self.assertEqual(build_map.simplify(bent[:2], 1.0), bent[:2])

    def test_quantized_leaves_out_repeated_points(self) -> None:
        steps = build_map.quantized([(0.0, 0.0), (0.00001, 0.0), (0.001, -0.001), (0.00104, -0.00096)])
        self.assertEqual(steps, [(0, 0), (10, -10)])
        self.assertEqual(build_map.encode_line(steps),
                         build_map.varint(2) + bytes([0, 0]) + build_map.varint(20) + build_map.varint(19))

    def test_a_line_quantized_to_one_point_is_left_out(self) -> None:
        # Wider than the tolerance, but its two points round to one step.
        layer = build_map.encode_layer(0, 0, [[(0.0, 0.0), (0.00004, 0.0)]], 0.00001)
        self.assertEqual(layer, struct.pack("<BBI", 0, 0, 0))


class ShippedFilesTest(unittest.TestCase):
    """The map's files in the package, as tools/build_map.py wrote them."""

    def test_lines_file(self) -> None:
        layers = decode_lines((WEB_DIR / "map-lines.bin").read_bytes())
        self.assertEqual([(kind, detail) for kind, detail, _ in layers], [(0, 0), (1, 0), (0, 1), (1, 1)])
        for kind, detail, lines in layers:
            self.assertGreater(len(lines), 100, (kind, detail))
            for line in lines:
                self.assertGreaterEqual(len(line), 2)
                for x, y in line:
                    self.assertLessEqual(abs(x), 180.0001)
                    self.assertLessEqual(abs(y), 90.0001)

    def test_places_file(self) -> None:
        text = (WEB_DIR / "map-places.json").read_bytes().decode("ascii")
        document = json.loads(text)
        self.assertIn(build_map.SOURCE_COMMIT[:10], document["source"])
        self.assertIn("public domain", document["source"])
        self.assertGreater(len(document["places"]), 1000)
        self.assertGreater(len(document["airports"]), 100)
        for name, latitude, longitude, rank in document["places"]:
            self.assertTrue(name)
            self.assertLessEqual(abs(latitude), 90)
            self.assertLessEqual(abs(longitude), 180)
            self.assertIsInstance(rank, int)
        ranks = [place[3] for place in document["places"]]
        self.assertEqual(ranks, sorted(ranks))
        for code, name, latitude, longitude, kind in document["airports"]:
            self.assertTrue(name)
            self.assertLessEqual(abs(latitude), 90)
            self.assertLessEqual(abs(longitude), 180)
            self.assertIsInstance(code, str)
            self.assertIsInstance(kind, str)


if __name__ == "__main__":
    unittest.main()
