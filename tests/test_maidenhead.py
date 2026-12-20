"""Tests for the Maidenhead locators (radiolack/plugins/maidenhead.py):
their checks, the centre of a square at each length, the distance and
bearing on a sphere, and the great circle between two positions, across
the antimeridian and between antipodes."""

import math
import unittest

from radiolack.plugins import maidenhead


class ValidTest(unittest.TestCase):
    def test_lengths_and_cases(self):
        for locator in ("JN", "JN03", "jn03ab", "JN03AB12", "AA00aa00", "RR99XX99"):
            self.assertTrue(maidenhead.valid(locator), locator)

    def test_refusals(self):
        for locator in ("", "J", "JN0", "SA00", "JS00", "JNAA", "JN03YA", "JN03AAAA", "JN0٣", None, 4):
            self.assertFalse(maidenhead.valid(locator), locator)


class PositionTest(unittest.TestCase):
    def test_corners_of_the_grid(self):
        self.assertEqual(maidenhead.position("AA"), (-85.0, -170.0))
        self.assertEqual(maidenhead.position("AA00"), (-89.5, -179.0))
        self.assertEqual(maidenhead.position("RR99"), (89.5, 179.0))

    def test_each_pair_halves_the_square(self):
        lat, lon = maidenhead.position("JJ00aa")
        self.assertAlmostEqual(lat, 1.25 / 60)
        self.assertAlmostEqual(lon, 2.5 / 60)
        lat, lon = maidenhead.position("JJ00aa00")
        self.assertAlmostEqual(lat, 7.5 / 3600)
        self.assertAlmostEqual(lon, 15 / 3600)

    def test_case_ignored(self):
        self.assertEqual(maidenhead.position("an12bc"), maidenhead.position("AN12BC"))

    def test_not_a_locator(self):
        with self.assertRaises(ValueError):
            maidenhead.position("ZZ00")


class DistanceTest(unittest.TestCase):
    def test_quarter_of_the_equator(self):
        self.assertAlmostEqual(maidenhead.distance_km((0.0, 0.0), (0.0, 90.0)),
                               math.pi / 2 * maidenhead.EARTH_RADIUS_KM)

    def test_same_place(self):
        self.assertEqual(maidenhead.distance_km((12.0, 34.0), (12.0, 34.0)), 0.0)

    def test_bearings(self):
        self.assertAlmostEqual(maidenhead.bearing_deg((0.0, 0.0), (0.0, 90.0)), 90.0)
        self.assertAlmostEqual(maidenhead.bearing_deg((0.0, 0.0), (10.0, 0.0)), 0.0)
        self.assertAlmostEqual(maidenhead.bearing_deg((0.0, 0.0), (-10.0, 0.0)), 180.0)
        self.assertAlmostEqual(maidenhead.bearing_deg((0.0, 0.0), (0.0, -90.0)), 270.0)


class GreatCircleTest(unittest.TestCase):
    def test_ends_and_count(self):
        line = maidenhead.great_circle((10.0, 20.0), (-30.0, 40.0), 16)
        self.assertEqual(len(line), 16)
        self.assertEqual(line[0], [10.0, 20.0])
        self.assertEqual(line[-1], [-30.0, 40.0])

    def test_along_the_equator(self):
        line = maidenhead.great_circle((0.0, 0.0), (0.0, 90.0), 3)
        self.assertEqual(line[1], [0.0, 45.0])

    def test_each_step_equal(self):
        line = maidenhead.great_circle((48.0, 2.0), (-33.0, 151.0), 9)
        steps = [maidenhead.distance_km(tuple(a), tuple(b)) for a, b in zip(line, line[1:])]
        for step in steps:
            self.assertAlmostEqual(step, steps[0], delta=0.01)

    def test_across_the_antimeridian(self):
        line = maidenhead.great_circle((0.0, 170.0), (0.0, -170.0), 5)
        self.assertTrue(all(-180.0 <= lon <= 180.0 for _, lon in line))
        self.assertAlmostEqual(abs(line[2][1]), 180.0)

    def test_antipodes(self):
        self.assertEqual(maidenhead.great_circle((10.0, 20.0), (-10.0, -160.0)),
                         [[10.0, 20.0], [-10.0, -160.0]])

    def test_two_points_at_least(self):
        self.assertEqual(len(maidenhead.great_circle((0.0, 0.0), (1.0, 1.0), 0)), 2)


if __name__ == "__main__":
    unittest.main()
