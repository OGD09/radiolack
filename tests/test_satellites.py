"""The satellites (satellites.py): the shipped file, checked as the band
plans are, and the user's satellites, their checks, limits and saved form."""

import datetime
import json
import tempfile
import unittest
from pathlib import Path

from radiolack import satellites, sky
from radiolack.elements import Elements, Kept
from radiolack.satellites import MAX_FREQUENCIES, MAX_OWN, SHIPPED_FILE, Satellites, checked_satellite, load_shipped

# The amateur-satellite service's bands that a satellite's frequency may lie
# in (ITU Radio Regulations, article 5): 10 m, 2 m, 70 cm, 23 cm, 13 cm and
# 3 cm, in Hz.
SATELLITE_BANDS_HZ = ((29_300_000, 29_510_000), (144_000_000, 146_000_000), (435_000_000, 438_000_000),
                      (1_260_000_000, 1_270_000_000), (2_400_000_000, 2_450_000_000),
                      (10_450_000_000, 10_500_000_000))
# The meteorological-satellite service's band of LRPT's downlinks (article 5), in Hz.
WEATHER_BAND_HZ = (137_000_000, 138_000_000)
DOWNLINK = {"frequency_hz": 436_795_000, "direction": "downlink", "mode": "NFM", "use": "repeater"}
UPLINK = {"frequency_hz": 145_850_000, "direction": "uplink", "mode": "NFM", "use": "repeater", "tone_hz": 67}
MINE = {"number": 90001, "name": "Test sat", "frequencies": [DOWNLINK, UPLINK]}


class ShippedFileTest(unittest.TestCase):

    def setUp(self):
        self.text = SHIPPED_FILE.read_text(encoding="utf-8")
        self.shipped = load_shipped()

    def test_every_satellite_is_valid_and_named_once(self):
        content = json.loads(self.text)
        self.assertEqual(len(self.shipped), len(content["satellites"]))
        self.assertGreater(len(self.shipped), 0)
        self.assertEqual(len({satellite.name.casefold() for satellite in self.shipped}), len(self.shipped))

    def test_it_stays_generic_and_readable(self):
        self.assertTrue(self.text.isascii())
        # One frequency per line, as the band plans keep one entry per line.
        for line in self.text.splitlines():
            self.assertLessEqual(line.count('"frequency_hz"'), 1, line)
        self.assertLess(len(self.text), 50_000)

    def test_every_frequency_lies_in_an_amateur_satellite_band(self):
        # But LRPT's, a weather satellite's, in the meteorological-satellite service's.
        for satellite in self.shipped:
            for frequency in satellite.frequencies:
                with self.subTest(satellite=satellite.name, hz=frequency.frequency_hz):
                    bands = (WEATHER_BAND_HZ,) if frequency.use == "lrpt" else SATELLITE_BANDS_HZ
                    self.assertTrue(any(low <= frequency.frequency_hz <= high for low, high in bands))
            self.assertTrue(any(frequency.direction == "downlink" for frequency in satellite.frequencies),
                            satellite.name)

    def test_the_iss_s_frequencies_as_ariss_gives_them(self):
        iss = next(satellite for satellite in self.shipped if satellite.number == 25544)
        found = {(each.frequency_hz, each.direction, each.use): each for each in iss.frequencies}
        self.assertEqual(found[(145_800_000, "downlink", "voice")].mode, "NFM")
        self.assertIn((437_825_000, "downlink", "aprs"), found)     # no longer 145.825 MHz
        self.assertEqual(found[(437_825_000, "uplink", "aprs")].path, "ARISS")
        self.assertEqual(found[(145_990_000, "uplink", "repeater")].tone_hz, 67.0)

    def test_meteor_m_s_lrpt_downlinks_and_never_follow_s(self):
        for number in (57166, 59051):
            meteor = next(satellite for satellite in self.shipped if satellite.number == number)
            self.assertEqual({(each.frequency_hz, each.direction, each.mode, each.use) for each in meteor.frequencies},
                             {(137_900_000, "downlink", "OQPSK", "lrpt"), (137_100_000, "downlink", "OQPSK", "lrpt")})
            self.assertEqual(sky.followable(meteor), ())

    def test_a_file_that_cannot_be_read_gives_none(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for content in ("not json", json.dumps({"format": 2, "satellites": []}),
                        json.dumps({"format": 1, "satellites": [MINE, MINE]}),
                        json.dumps({"format": 1, "satellites": [MINE], "extra": 1}),
                        json.dumps({"format": 1, "satellites": [{**MINE, "name": ""}]})):
            with self.subTest(content=content):
                path = folder / "satellites.json"
                path.write_text(content, encoding="utf-8")
                with self.assertLogs("radiolack", "WARNING"):
                    self.assertEqual(load_shipped(path), ())
        with self.assertLogs("radiolack", "WARNING"):
            self.assertEqual(load_shipped(folder / "missing.json"), ())


class ChecksTest(unittest.TestCase):

    def test_a_valid_satellite(self):
        found = checked_satellite({**MINE, "name": "  Test   sat "})
        self.assertEqual((found.number, found.name, len(found.frequencies)), (90001, "Test sat", 2))
        self.assertEqual(found.frequencies[1].tone_hz, 67.0)
        self.assertEqual(found.stored()["frequencies"][0],
                         {**DOWNLINK, "tone_hz": None, "path": None})

    def test_what_is_refused(self):
        aprs_up = {"frequency_hz": 437_825_000, "direction": "uplink", "mode": "NFM", "use": "aprs"}
        for entry in ([], {**MINE, "extra": 1}, {"number": 1, "name": "x"},
                      {**MINE, "number": 0}, {**MINE, "number": True}, {**MINE, "number": 1_000_000_000},
                      {**MINE, "name": 5}, {**MINE, "name": "x" * 41}, {**MINE, "name": "a​b"},
                      {**MINE, "frequencies": []}, {**MINE, "frequencies": [DOWNLINK] * 2},
                      {**MINE, "frequencies": [DOWNLINK] * (MAX_FREQUENCIES + 1)},
                      {**MINE, "frequencies": [{**DOWNLINK, "frequency_hz": 436.5e6}]},
                      {**MINE, "frequencies": [{**DOWNLINK, "frequency_hz": 0}]},
                      {**MINE, "frequencies": [{**DOWNLINK, "direction": "both"}]},
                      {**MINE, "frequencies": [{**DOWNLINK, "mode": "WFM"}]},
                      {**MINE, "frequencies": [{**DOWNLINK, "use": "tv"}]},
                      {**MINE, "frequencies": [{**DOWNLINK, "use": "lrpt"}]},
                      {**MINE, "frequencies": [{**DOWNLINK, "mode": "OQPSK"}]},
                      {**MINE, "frequencies": [{**UPLINK, "mode": "OQPSK", "use": "lrpt", "tone_hz": None}]},
                      {**MINE, "frequencies": [{**DOWNLINK, "tone_hz": 67}]},
                      {**MINE, "frequencies": [{**UPLINK, "tone_hz": 300}]},
                      {**MINE, "frequencies": [{**UPLINK, "tone_hz": "67"}]},
                      {**MINE, "frequencies": [{**UPLINK, "path": "ARISS"}]},
                      {**MINE, "frequencies": [{**aprs_up, "path": "ariss"}]},
                      {**MINE, "frequencies": [{**aprs_up, "path": "ARISS,,WIDE"}]},
                      {**MINE, "frequencies": [{**DOWNLINK, "other": 1}]}, {**MINE, "frequencies": ["x"]}):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                checked_satellite(entry)
        self.assertEqual(checked_satellite({**MINE, "frequencies": [{**aprs_up, "path": "ARISS,WIDE2-1"}]})
                         .frequencies[0].path, "ARISS,WIDE2-1")


class UsersSatellitesTest(unittest.TestCase):

    def setUp(self):
        self.shipped = load_shipped()
        self.listed = Satellites(self.shipped)

    def test_add_change_and_remove(self):
        self.listed.apply({"action": "add", **MINE})
        self.assertEqual(self.listed.get(90001).name, "Test sat")
        self.listed.apply({"action": "change", "number": 90001, "name": "Renamed"})
        self.assertEqual((self.listed.get(90001).name, len(self.listed.get(90001).frequencies)), ("Renamed", 2))
        self.listed.apply({"action": "change", "number": 90001, "frequencies": [DOWNLINK]})
        self.assertEqual(len(self.listed.get(90001).frequencies), 1)
        self.listed.apply({"action": "remove", "number": 90001})
        self.assertIsNone(self.listed.get(90001))

    def test_one_of_the_user_s_replaces_a_shipped_one_until_removed(self):
        shipped = self.listed.get(27607)
        self.listed.apply({"action": "add", **MINE, "number": 27607, "name": "SO-50 fixed"})
        self.assertEqual(self.listed.get(27607).name, "SO-50 fixed")
        [entry] = [each for each in self.listed.describe(Kept()) if each["number"] == 27607]
        self.assertEqual((entry["own"], entry["shipped"]), (True, True))
        self.listed.apply({"action": "remove", "number": 27607})
        self.assertEqual(self.listed.get(27607), shipped)

    def test_refused_commands_change_nothing(self):
        self.listed.apply({"action": "add", **MINE})
        before = self.listed.stored()
        for command in ({"action": "add", **MINE}, {"action": "rename", "number": 90001},
                        {"action": "remove"}, {"action": "remove", "number": 25544},
                        {"action": "remove", "number": 90001, "name": "x"},
                        {"action": "change", "number": 25544, "name": "x"},
                        {"action": "change", "number": 90001},
                        {"action": "change", "number": 90001, "name": ""},
                        {"action": "change", "number": 90001, "colour": "red"},
                        {"action": "add", **MINE, "number": 90002, "frequencies": []}):
            with self.subTest(command=command), self.assertRaises(ValueError):
                self.listed.apply(command)
        self.assertEqual(self.listed.stored(), before)

    def test_a_few_dozen_at_most(self):
        for number in range(1, MAX_OWN + 1):
            self.listed.apply({"action": "add", **MINE, "number": 200_000 + number})
        with self.assertRaisesRegex(ValueError, f"already {MAX_OWN}"):
            self.listed.apply({"action": "add", **MINE, "number": 300_000})

    def test_described_by_name_with_their_elements(self):
        self.listed.apply({"action": "add", **MINE, "name": "aaa"})
        kept = Kept()
        epoch = datetime.datetime(2026, 12, 8, 11, 56, 35, 123456, tzinfo=datetime.timezone.utc)
        kept.take([Elements(number=90001, epoch=epoch, mean_motion=15.5, eccentricity=0.001, inclination_deg=51.6,
                            raan_deg=10.0, arg_perigee_deg=20.0, mean_anomaly_deg=30.0)], "file", {90001},
                  epoch.timestamp())
        described = self.listed.describe(kept)
        self.assertEqual(described[0], {**checked_satellite({**MINE, "name": "aaa"}).stored(), "own": True,
                                        "shipped": False,
                                        "elements": {"epoch": "2026-12-08T11:56:35.123456Z", "source": "file"}})
        names = [each["name"].casefold() for each in described]
        self.assertEqual(names, sorted(names))
        self.assertEqual(len(described), len(self.shipped) + 1)
        self.assertEqual(self.listed.numbers(), {satellite.number for satellite in self.shipped} | {90001})

    def test_kept_and_read_back(self):
        self.listed.apply({"action": "add", **MINE})
        self.listed.apply({"action": "add", **MINE, "number": 25544, "name": "ISS fixed"})
        stored = json.loads(json.dumps(self.listed.stored()))
        self.assertEqual([entry["number"] for entry in stored], [25544, 90001])
        self.assertEqual(Satellites(self.shipped, stored).stored(), stored)

    def test_saved_entries_that_are_not_valid_are_left_out(self):
        for stored in ([MINE, MINE], [MINE, {**MINE, "number": 90002, "name": ""}], [MINE, "text"]):
            with self.subTest(stored=stored), self.assertLogs("radiolack", "WARNING") as logged:
                self.assertEqual(len(Satellites(self.shipped, stored).stored()), 1)
            self.assertNotIn(str(MINE["number"]), "\n".join(logged.output))     # a problem report repeats it
        with self.assertLogs("radiolack", "WARNING"):
            self.assertEqual(Satellites(self.shipped, {"satellites": []}).stored(), [])
        with self.assertLogs("radiolack", "WARNING"):
            many = [{**MINE, "number": 200_000 + number} for number in range(MAX_OWN + 1)]
            self.assertEqual(len(Satellites(self.shipped, many).stored()), MAX_OWN)

    def test_the_shipped_file_is_the_web_folder_s(self):
        self.assertEqual(satellites.SHIPPED_FILE.parent.name, "web")


if __name__ == "__main__":
    unittest.main()
