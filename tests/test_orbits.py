"""The satellites' predictions (orbits.py): SGP4 through the sgp4 module
against its published test vectors, the frames and the look angles
against known positions, the Doppler against its formula and the passes
over a fictitious position at sea. Skipped where the sgp4 module is
missing (pip's extra ``satellites``, python3-sgp4), but for what it says
then."""

import dataclasses
import datetime
import importlib
import json
import math
import pkgutil
import unittest
from unittest import mock

import numpy as np

from radiolack import orbits
from radiolack.elements import Elements, from_omm, from_tle
from radiolack.orbits import Observer, PredictionError, doppler_hz, propagator, teme_to_ecef, uplink_correction_hz

try:
    from sgp4.api import WGS72, Satrec
except ImportError:
    Satrec = None

from tests.test_elements import ISS_LINE1, ISS_LINE2, ISS_OMM

# A fictitious antenna far out at sea, in the North Atlantic.
AT_SEA = Observer(40.0, -30.0)
# Another, for the looks below.
ELSEWHERE = Observer(43.7, 7.25)


def vectors() -> tuple[str, str] | None:
    """SGP4's published test vectors, as the sgp4 module ships them
    (Vallado's SGP4-VER.TLE and tcppver.out), or None where it does not."""
    try:
        tle = pkgutil.get_data("sgp4", "SGP4-VER.TLE")
        out = pkgutil.get_data("sgp4", "tcppver.out")
    except (OSError, ImportError):
        return None
    return None if tle is None or out is None else (tle.decode("ascii"), out.decode("ascii"))


@unittest.skipIf(Satrec is None, "the sgp4 module is missing")
class Sgp4Test(unittest.TestCase):

    def test_the_published_test_vectors(self):
        found = vectors()
        if found is None:
            self.skipTest("this sgp4 module ships no test vectors")
        tle, out = found
        lines = [line[:69] for line in tle.splitlines() if line.startswith(("1 ", "2 "))]
        sets = {}
        refused = set()
        for line1, line2 in zip(lines[::2], lines[1::2]):
            try:
                elements = from_tle(line1, line2)
            except ValueError:
                refused.add(int(line1[2:7]))
                continue
            sets[elements.number] = elements
        # The three sets made to fail, whose checksums the file leaves wrong.
        self.assertEqual(refused, {33333, 33334, 33335})
        compared = 0
        current = None
        for line in out.splitlines():
            if line.endswith("xx"):
                number = int(line.split()[0])
                current = propagator(sets[number]) if number in sets else None
                continue
            if current is None:
                continue
            fields = [float(value) for value in line.split()[:7]]
            error, r, v = current._satrec.sgp4_tsince(fields[0])
            if error:
                continue
            for index in range(3):
                self.assertAlmostEqual(r[index], fields[1 + index], delta=1e-5)   # 1 cm
                self.assertAlmostEqual(v[index], fields[4 + index], delta=1e-8)
            compared += 1
        self.assertGreater(compared, 500)

    def test_elements_of_any_format_propagate_as_two_line_elements_do(self):
        reference = Satrec.twoline2rv(ISS_LINE1, ISS_LINE2, WGS72)
        epoch_s = from_tle(ISS_LINE1, ISS_LINE2).epoch_s
        times = epoch_s + np.array([-86_400.0, 0.0, 600.0, 3 * 86_400.0])
        for elements in (from_tle(ISS_LINE1, ISS_LINE2), from_omm(ISS_OMM)):
            r, v, errors = propagator(elements).teme(times)
            self.assertEqual(list(errors), [0, 0, 0, 0])
            for index, time_s in enumerate(times):
                _, expected_r, expected_v = reference.sgp4_tsince((time_s - epoch_s) / 60)
                np.testing.assert_allclose(r[index], expected_r, atol=1e-5)
                np.testing.assert_allclose(v[index], expected_v, atol=1e-8)

    def test_a_catalogue_number_beyond_two_line_elements(self):
        mine = propagator(from_omm({**ISS_OMM, "NORAD_CAT_ID": 101101}))
        iss = propagator(from_omm(ISS_OMM))
        time_s = iss.elements.epoch_s + 1000
        self.assertEqual(mine.look(AT_SEA, time_s), iss.look(AT_SEA, time_s))

    def test_elements_that_sgp4_cannot_take(self):
        # A perigee under the ground: SGP4 says so when it propagates there.
        sunk = propagator(from_omm({**ISS_OMM, "ECCENTRICITY": 0.5}))
        with self.assertRaisesRegex(PredictionError, "cannot propagate satellite 25544"):
            sunk.look(AT_SEA, sunk.elements.epoch_s + 3600)
        self.assertIsNone(sunk.looks(AT_SEA, [sunk.elements.epoch_s + 3600])[0])
        self.assertEqual(sunk.elevations(AT_SEA, np.array([sunk.elements.epoch_s + 3600]))[0], -90)


@unittest.skipIf(Satrec is None, "the sgp4 module is missing")
class LookTest(unittest.TestCase):

    def test_teme_to_earth_fixed_as_vallado_s_example(self):
        # Vallado, Crawford, Hujsak and Kelso, "Revisiting Spacetrack Report
        # #3" (AIAA 2006-6753), teme2ecef's example: 2004-04-06 07:51:28.386009
        # UTC, UT1 0.4399619 s earlier. Polar motion, left out here, moves the
        # result by about 15 m.
        time_s = datetime.datetime(2004, 4, 6, 7, 51, 28, 386009, tzinfo=datetime.timezone.utc).timestamp()
        r, v = teme_to_ecef(time_s - 0.4399619, np.array([[5094.18016210, 6127.64465950, 6380.34453270]]),
                            np.array([[-4.746131487, 0.785818041, 5.531931288]]))
        np.testing.assert_allclose(r[0], [-1033.4793830, 7901.2952754, 6380.3565958], atol=0.02)
        np.testing.assert_allclose(v[0], [-3.225636520, -2.872451450, 5.531924446], atol=1e-4)

    def test_looks_as_an_independent_program_gives_them(self):
        # Skyfield 1.55's look angles, range, range rate and point under the
        # ISS of ISS_LINE1 and ISS_LINE2 from ELSEWHERE, computed apart, with
        # nutation and the true time scales, which this module leaves out.
        iss = propagator(from_tle(ISS_LINE1, ISS_LINE2))
        epoch_s = iss.elements.epoch_s
        for after_s, expected in ((0, (309.6253, 13.5178, 1298.421, -6.53220, 49.8694, -5.5448, 421.661)),
                                  (600, (114.2160, -5.7529, 3079.325, 6.82792, 28.8493, 35.2116, 420.626)),
                                  (18_000, (200.5256, -21.6568, 5668.670, 4.09890, -5.3353, -8.5804, 422.943)),
                                  (86_400, (121.3883, -84.7377, 13113.389, 0.63632, -48.6530, 174.0845, 433.303))):
            with self.subTest(after_s=after_s):
                look = iss.look(ELSEWHERE, epoch_s + after_s)
                self.assertAlmostEqual(look.azimuth_deg, expected[0], delta=0.01)
                self.assertAlmostEqual(look.elevation_deg, expected[1], delta=0.01)
                self.assertAlmostEqual(look.range_km, expected[2], delta=0.2)
                self.assertAlmostEqual(look.range_rate_km_s, expected[3], delta=0.001)
                self.assertAlmostEqual(look.latitude_deg, expected[4], delta=0.01)
                self.assertAlmostEqual(look.longitude_deg, expected[5], delta=0.01)
                self.assertAlmostEqual(look.altitude_km, expected[6], delta=0.05)

    def test_the_range_rate_is_the_range_s_derivative(self):
        iss = propagator(from_tle(ISS_LINE1, ISS_LINE2))
        time_s = iss.elements.epoch_s + 300
        before, now, after = iss.looks(AT_SEA, [time_s - 0.5, time_s, time_s + 0.5])
        self.assertAlmostEqual(now.range_rate_km_s, after.range_km - before.range_km, delta=1e-4)


class DopplerTest(unittest.TestCase):

    def test_a_downlink_and_an_uplink(self):
        # Approaching at 7 km/s: a downlink at 145.800 MHz arrives about 3.4 kHz higher.
        self.assertAlmostEqual(doppler_hz(145_800_000, -7.0), 145_800_000 * 7.0 / (299_792.458 - 7.0), places=6)
        self.assertAlmostEqual(doppler_hz(145_800_000, -7.0), 3404.5, delta=0.1)
        self.assertAlmostEqual(doppler_hz(437_825_000, 7.0), -437_825_000 * 7.0 / (299_792.458 + 7.0), places=6)
        # An uplink leaves lower so that it reaches the satellite on its frequency.
        correction = uplink_correction_hz(437_825_000, -7.0)
        self.assertLess(correction, 0)
        arriving = 437_825_000 + correction
        self.assertAlmostEqual(arriving * (299_792.458 + 7.0) / 299_792.458, 437_825_000, places=3)
        self.assertEqual(doppler_hz(145_800_000, 0.0), 0.0)


@unittest.skipIf(Satrec is None, "the sgp4 module is missing")
class PassesTest(unittest.TestCase):

    def setUp(self):
        self.iss = propagator(from_tle(ISS_LINE1, ISS_LINE2))
        self.start_s = self.iss.elements.epoch_s

    def test_passes_as_an_independent_program_finds_them(self):
        # Skyfield 1.55's find_events over the 24 hours from the elements'
        # epoch, from AT_SEA, above 5°: rise, highest and set, POSIX time.
        expected = [(1575914910.62, 1575915116.83, 16.04, 1575915323.28),
                    (1575920696.86, 1575920951.86, 65.56, 1575921206.31),
                    (1575926545.89, 1575926733.22, 13.34, 1575926920.49),
                    (1575980833.19, 1575981066.87, 29.31, 1575981302.73),
                    (1575986628.36, 1575986868.41, 32.26, 1575987110.40),
                    (1575992536.70, 1575992720.50, 12.52, 1575992904.99)]
        found = self.iss.passes(AT_SEA, self.start_s)
        self.assertEqual(len(found), len(expected))
        for each, (rise, highest, elevation, set_) in zip(found, expected):
            self.assertAlmostEqual(each.rise_s, rise, delta=0.5)
            self.assertAlmostEqual(each.highest_s, highest, delta=1.0)    # a flat top
            self.assertAlmostEqual(each.highest_elevation_deg, elevation, delta=0.02)
            self.assertAlmostEqual(each.set_s, set_, delta=0.5)
            self.assertIsInstance(each.rise_s, float)

    def test_each_pass_s_edges_and_top(self):
        found = self.iss.passes(AT_SEA, self.start_s, min_elevation_deg=10)
        self.assertTrue(found)
        for each in found:
            for time_s, azimuth in ((each.rise_s, each.rise_azimuth_deg), (each.set_s, each.set_azimuth_deg)):
                look = self.iss.look(AT_SEA, time_s)
                self.assertAlmostEqual(look.elevation_deg, 10, delta=0.01)
                self.assertAlmostEqual(look.azimuth_deg, azimuth, places=6)
            seconds = np.arange(each.rise_s, each.set_s, 1.0)
            self.assertLessEqual(self.iss.elevations(AT_SEA, seconds).max(), each.highest_elevation_deg + 1e-6)
            self.assertLess(each.rise_s, each.highest_s)
            self.assertLess(each.highest_s, each.set_s)
        # Between passes, below the minimum.
        for before, after in zip(found, found[1:]):
            gap = np.arange(before.set_s + 1, after.rise_s - 1, 5.0)
            self.assertLess(self.iss.elevations(AT_SEA, gap).max(), 10)

    def test_a_pass_under_way_and_one_cut_by_the_window_s_end(self):
        first = self.iss.passes(AT_SEA, self.start_s)[1]
        during = self.iss.passes(AT_SEA, first.highest_s, hours=1)[0]
        self.assertAlmostEqual(during.rise_s, first.rise_s, delta=0.2)      # searched back
        cut = self.iss.passes(AT_SEA, first.rise_s - 600, hours=(600 + 60) / 3600)
        self.assertEqual(len(cut), 1)
        self.assertIsNone(cut[0].set_s)
        self.assertIsNone(cut[0].set_azimuth_deg)
        self.assertEqual(self.iss.passes(AT_SEA, first.set_s + 1, hours=0.5), [])

    def test_a_satellite_never_set(self):
        # A geostationary orbit over the antenna's longitude: up the whole window.
        geo = Elements(number=99999, epoch=self.iss.elements.epoch, mean_motion=1.00273791, eccentricity=0.0001,
                       inclination_deg=0.05, raan_deg=0.0, arg_perigee_deg=0.0, mean_anomaly_deg=0.0)
        found = propagator(geo)
        longitude = found.look(AT_SEA, self.start_s).longitude_deg
        under = Observer(30.0, longitude)
        [only] = found.passes(under, self.start_s, hours=2)
        self.assertEqual((only.rise_s, only.set_s), (None, None))
        self.assertGreater(only.highest_elevation_deg, 50)

    def test_a_pass_cut_short_by_sgp4_s_decay(self):
        # Elements whose drag SGP4 brings down 18 days after their epoch, seen
        # from under their track a second before: SGP4 fails just after the
        # pass's last moments, which the search must still place.
        decaying = propagator(dataclasses.replace(self.iss.elements, number=99998, bstar=0.02))
        coarse = self.start_s + np.arange(0, 30 * 86_400, 60.0)
        first = coarse[int(np.argmax(decaying.teme(coarse)[2] != 0))]
        fine = first - 60 + np.arange(0, 61, 0.05)
        decay_s = float(fine[int(np.argmax(decaying.teme(fine)[2] != 0))])
        under = decaying.look(AT_SEA, decay_s - 1)
        observer = Observer(round(under.latitude_deg, 5), round(under.longitude_deg, 5))
        for offset_s in np.arange(0.0, 10.0, 0.37):      # the search's grid, shifted across a step
            with self.subTest(offset_s=offset_s):
                found = decaying.passes(observer, decay_s - 3 * 3600 + offset_s)
                last = found[-1]
                self.assertLess(last.set_s, decay_s)
                self.assertGreater(decaying.look(observer, last.set_s).elevation_deg, 5)
                self.assertLess(last.highest_s, decay_s)

    def test_the_window_s_limits(self):
        for hours, elevation in ((0, 5), (24 * 8, 5), (24, -1), (24, 90)):
            with self.subTest(hours=hours, elevation=elevation), self.assertRaises(ValueError):
                self.iss.passes(AT_SEA, self.start_s, hours=hours, min_elevation_deg=elevation)


class WithoutSgp4Test(unittest.TestCase):

    def test_the_missing_module_is_named(self):
        real = importlib.import_module

        def missing(name, *args):
            if name.startswith("sgp4"):
                raise ImportError(name)
            return real(name, *args)

        with mock.patch.object(importlib, "import_module", missing):
            with self.assertRaisesRegex(PredictionError, "python3-sgp4"):
                propagator(from_tle(ISS_LINE1, ISS_LINE2))

    def test_an_observer_s_checks(self):
        for latitude, longitude in ((91, 0), (0, 181), (math.nan, 0)):
            with self.subTest(latitude=latitude, longitude=longitude), self.assertRaises(ValueError):
                Observer(latitude, longitude)
        self.assertEqual(json.dumps(orbits.SGP4_MISSING).count("python3-sgp4"), 1)


if __name__ == "__main__":
    unittest.main()
