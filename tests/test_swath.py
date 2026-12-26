"""The MSU-MR's swath on the ground (docs/design/plugins.md, Meteor-M's
decoding, The geometry, pull request 5): the lines' times from the
packets' on a clock of any zone, the pixels placed on a fictitious
satellite's pass over a fictitious position at sea
(tests/satellite_sky.py), checked against a sphere's formula worked
apart, the points of the ground placed back into the image, the image
turned for a pass going north, and the offline map's lines drawn and
read."""

from __future__ import annotations

import importlib.util
import math
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from radiolack.orbits import propagator
from radiolack.plugins import msumr, swath
from radiolack.plugins.core import MESH_POINTS_MAX
from tests import satellite_sky

HIGHEST_S = 1_900_000_000.0
LINE_S = 0.15
LINES = 2001                    # 300 s, the highest point at the middle line
MIDDLE = LINES // 2
TOOL = Path(__file__).resolve().parent.parent / "tools" / "build_map.py"


def build_map():
    spec = importlib.util.spec_from_file_location("build_map", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pass_swath(highest_s: float = HIGHEST_S, roll_deg: float = 0.0) -> swath.Swath:
    elements = satellite_sky.overhead(HIGHEST_S)
    times = highest_s + (np.arange(LINES) - MIDDLE) * LINE_S
    r, v, errors = propagator(elements).teme(times)
    assert not errors.any()
    return swath.Swath.of(times, r, v, roll_deg)


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float, radius: float = 6378.137) -> float:
    """On a sphere, of WGS 84's equatorial radius by default: enough for a few km."""
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    cos = math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl)
    return radius * math.acos(max(-1.0, min(1.0, cos)))


class LineTimesTest(unittest.TestCase):
    def test_any_zone_s_clock_and_midnight(self) -> None:
        reference = 1_900_000_000.0         # 2030-03-17 17:46:40 UTC
        of_day = reference % 86_400
        for hours in (0, 3, -5, 12.0):
            with self.subTest(hours=hours):
                strips = {strip: (of_day + 3600 * hours + 1.2 * strip) % 86_400 for strip in range(10)}
                times = swath.line_times(strips, 0, 9, reference)
                assert times is not None
                self.assertEqual(len(times), 80)
                np.testing.assert_allclose(times[::8], reference + 1.2 * np.arange(10), atol=1e-6)
                np.testing.assert_allclose(np.diff(times), 0.15, atol=1e-6)
        # A pass across midnight on the satellite's clock.
        midnight = 1_900_022_400.0 - 6.0      # 6 s before a UTC midnight
        strips = {strip: (midnight + 1.2 * strip) % 86_400 for strip in range(10)}
        times = swath.line_times(strips, 0, 9, midnight + 3)
        assert times is not None
        np.testing.assert_allclose(times[::8], midnight + 1.2 * np.arange(10), atol=1e-6)

    def test_a_wrong_time_moves_nothing_and_the_strips_shown_alone_count(self) -> None:
        strips = {strip: 36_000.0 + 1.2 * strip for strip in range(20)}
        strips[7] = 12_345.0
        times = swath.line_times(strips, 5, 9, 1_900_000_000.0 - 1_900_000_000.0 % 86_400 + 36_000.0)
        assert times is not None
        self.assertEqual(len(times), 40)
        self.assertAlmostEqual(times[0] % 86_400, 36_006.0, places=6)
        self.assertAlmostEqual(times[-1] - times[0], 39 * 0.15, places=6)

    def test_too_few_strips_or_a_wrong_step_place_nothing(self) -> None:
        self.assertIsNone(swath.line_times({3: 100.0}, 0, 9, 100.0))
        self.assertIsNone(swath.line_times({3: 100.0, 40: 100.0}, 0, 50, 100.0))
        self.assertIsNone(swath.line_times({0: 100.0, 1: 110.0}, 0, 1, 100.0))
        self.assertIsNone(swath.line_times({0: 100.0, 1: math.nan, 2: 102.4}, 0, 1, 100.0))


class SwathTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.swath = pass_swath()

    def test_the_nadir_and_the_edges(self) -> None:
        centre = (msumr.WIDTH - 1) / 2
        lat, lon = self.swath.ground(np.full(3, MIDDLE), np.array([centre, 0, msumr.WIDTH - 1]))
        # The nadir: the Earth's centre's direction, about a kilometre from the point under the satellite.
        self.assertLess(distance_km(lat[0], lon[0], *satellite_sky.POSITION), 2.0)
        # The edges, worked apart on a sphere through the nadir's point: from an altitude h, an angle a
        # from the nadir meets the ground at an angle asin((R + h) / R sin a) - a from the Earth's centre.
        radius = float(np.linalg.norm(swath.earth_fixed(lat[:1], lon[:1])))
        height = float(np.linalg.norm(self.swath.position[MIDDLE])) - radius
        edge = math.radians(swath.SCAN_HALF_ANGLE_DEG) * (1 - 1 / msumr.WIDTH)
        expected = radius * (math.asin((radius + height) / radius * math.sin(edge)) - edge)
        for side in (1, 2):
            self.assertAlmostEqual(distance_km(lat[0], lon[0], lat[side], lon[side], radius) / expected, 1.0,
                                   delta=0.01)
        # Going north, the first pixel lies east, on the track's right.
        self.assertTrue(self.swath.northward())
        self.assertGreater(lon[1], lon[0])
        self.assertLess(lon[2], lon[0])

    def test_the_ground_placed_back_into_the_image(self) -> None:
        rng = np.random.default_rng(5)
        rows = rng.integers(0, LINES, 3000)
        columns = rng.uniform(0, msumr.WIDTH - 1, 3000)
        lat, lon = self.swath.ground(rows, columns)
        row, column = self.swath.pixels(lat, lon)
        np.testing.assert_allclose(row, rows, atol=1e-6)
        np.testing.assert_allclose(column, columns, atol=1e-6)

    def test_what_it_does_not_show(self) -> None:
        lat, lon = satellite_sky.POSITION
        row, column = self.swath.pixels(np.array([lat, -lat, lat, lat, lat + 20, 30.0]),
                                        np.array([lon, lon + 180, lon + 25, lon - 25, lon, lon + 1]))
        self.assertAlmostEqual(row[0], MIDDLE, delta=1.0)
        self.assertTrue(np.isnan(row[1:]).all())        # behind the Earth, beyond the swath, before or after
        self.assertTrue(np.isnan(column[1:]).all())

    def test_a_roll_moves_the_columns(self) -> None:
        rolled = pass_swath(roll_deg=1.0)
        lat, lon = satellite_sky.POSITION
        _, column = self.swath.pixels(np.array([lat]), np.array([lon]))
        _, moved = rolled.pixels(np.array([lat]), np.array([lon]))
        # Rolled to the right, the scan sees the nadir's point a degree further left, at greater columns.
        self.assertAlmostEqual(moved[0] - column[0], 1.0 / math.degrees(self.swath.step_rad), delta=0.01)

    def test_going_south(self) -> None:
        period_s = 86_400 / satellite_sky.overhead(HIGHEST_S).mean_motion
        self.assertFalse(pass_swath(HIGHEST_S + period_s / 2).northward())

    def test_the_mesh(self) -> None:
        mesh = self.swath.mesh()
        rows = [*range(0, LINES, swath.MESH_ROW_STEP), LINES - 1]
        self.assertEqual(mesh.rows.tolist(), [float(row) for row in rows])
        self.assertEqual(len(mesh.columns), swath.MESH_COLUMNS)
        self.assertEqual((mesh.columns[0], mesh.columns[swath.MESH_COLUMNS // 2], mesh.columns[-1]),
                         (0.0, (msumr.WIDTH - 1) / 2, msumr.WIDTH - 1.0))
        # Each point where its pixel lies.
        lat, lon = self.swath.ground(np.repeat(rows, len(mesh.columns)), np.tile(mesh.columns, len(rows)))
        np.testing.assert_allclose(mesh.latitude.ravel(), lat)
        np.testing.assert_allclose(mesh.longitude.ravel(), lon)
        # A pixel laid halfway between two of its points stays within 8 km of its place, at the edges too.
        halves = (mesh.columns[:-1] + mesh.columns[1:]) / 2
        lat, lon = self.swath.ground(np.repeat(rows, len(halves)), np.tile(halves, len(rows)))
        points = swath.earth_fixed(mesh.latitude.ravel(), mesh.longitude.ravel()).reshape(len(rows), -1, 3)
        strayed = np.linalg.norm((points[:, :-1] + points[:, 1:]).reshape(-1, 3) / 2 - swath.earth_fixed(lat, lon),
                                 axis=1)
        self.assertLess(strayed.max(), 8.0)
        self.assertLessEqual(mesh.latitude.size, MESH_POINTS_MAX)
        # Turned half a turn, north up: its first row the last line, its first column the last, the grid the same.
        turned = self.swath.mesh(turned=True)
        self.assertEqual(turned.rows.tolist(), [LINES - 1 - row for row in reversed(mesh.rows.tolist())])
        np.testing.assert_array_equal(turned.columns, mesh.columns)
        np.testing.assert_array_equal(turned.latitude, mesh.latitude[::-1, ::-1])
        self.assertGreater(turned.latitude[0, 10], turned.latitude[-1, 10])     # north at the top

    def test_lines_drawn_into_the_mask(self) -> None:
        # The track's own nadir, and a line across the swath at the middle line, both in two pieces.
        rows = np.arange(0, LINES, 50)
        nadir = self.swath.ground(rows, np.full(len(rows), (msumr.WIDTH - 1) / 2))
        across = self.swath.ground(np.full(200, MIDDLE), np.linspace(-40, msumr.WIDTH + 40, 200))
        latitude = np.concatenate([nadir[0], across[0]])
        longitude = np.concatenate([nadir[1], across[1]])
        starts = np.array([0, 10, len(rows), len(rows) + 30])
        mask = self.swath.lines_mask(latitude, longitude, starts)
        self.assertEqual(mask.shape, (LINES, msumr.WIDTH))
        self.assertEqual(set(np.unique(mask)), {0, 255})
        self.assertTrue(mask[MIDDLE].any())
        self.assertTrue((mask[MIDDLE + 1:LINES - 51, 783:785] == 255).any(axis=1).all())
        # The nadir's two pieces do not join: from row 450 to 500 nothing is drawn on it.
        self.assertFalse(mask[452:498, 783:785].any())
        # The line across reaches the swath's edges, its points beyond them seen yet not shown.
        self.assertTrue(mask[MIDDLE - 1:MIDDLE + 2, 0].any())
        self.assertTrue(mask[MIDDLE - 1:MIDDLE + 2, -1].any())
        # A segment longer than the bound is left out.
        with mock.patch.object(swath, "MAX_SEGMENT_PX", 10):
            self.assertFalse(self.swath.lines_mask(latitude, longitude, starts)[MIDDLE + 5:LINES - 51].any())


class MapLinesTest(unittest.TestCase):
    def test_a_built_file_reads_back_its_fine_lines(self) -> None:
        tool = build_map()
        fine = [[(1.0, 2.0), (1.5, 2.5), (2.0, 2.0)], [(-170.0, -10.0), (-169.0, -11.0)]]
        coarse = [[(10.0, 20.0), (11.0, 21.0)]]
        data = (tool.MAGIC + b"\x03\x00" + tool.encode_layer(0, 0, fine, tool.FINE_TOLERANCE_DEG)
                + tool.encode_layer(0, 1, coarse, tool.COARSE_TOLERANCE_DEG)
                + tool.encode_layer(1, 0, [[(5.0, 6.0), (5.0, 7.0)]], tool.FINE_TOLERANCE_DEG))
        read = swath.read_lines(data)
        np.testing.assert_allclose(read.longitude, [1.0, 1.5, 2.0, -170.0, -169.0, 5.0, 5.0])
        np.testing.assert_allclose(read.latitude, [2.0, 2.5, 2.0, -10.0, -11.0, 6.0, 7.0])
        np.testing.assert_array_equal(read.starts, [0, 3, 5])
        for broken in (b"NOTAMAP1\x01\x00", data[:-3], data[:20]):
            with self.subTest(broken=broken[:12]), self.assertRaises(ValueError):
                swath.read_lines(broken)

    def test_the_shipped_file(self) -> None:
        lines = swath.map_lines()
        self.assertGreater(len(lines.starts), 1000)
        self.assertEqual(len(lines.latitude), len(lines.longitude))
        self.assertTrue(((lines.latitude >= -90) & (lines.latitude <= 90)).all())
        self.assertTrue(((lines.longitude >= -180) & (lines.longitude <= 180)).all())
        self.assertTrue((np.diff(lines.starts) >= 2).all())


if __name__ == "__main__":
    unittest.main()
