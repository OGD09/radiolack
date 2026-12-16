"""Tests for Inland AIS's broadcasts (radiolack.plugins.ais_inland), read
from the test modulator's messages, which it writes from CESNI's ES-RIS
2027 and, for VTT 1.2's older messages, from gpsd's AIVDM page, apart
from the reader: the inland static data (FI 10), the persons on board
(FI 55), the bridge clearance (FI 25), the water levels (FI 26), the
signal stations (FI 41 and FI 40), the waterway text (FI 44) and the
EMMA warning (FI 23), with fictitious places, gauges and MMSIs."""

from __future__ import annotations

import unittest

from radiolack.plugins import ais_inland, ais_messages
from tests import ais_modulator as modulator


def read(bits):
    return ais_messages.read(modulator.payload(bits))


class InlandStaticTest(unittest.TestCase):
    def test_every_field_and_the_maritime_type_for_the_map(self):
        report = read(modulator.inland_static(200_000_301, eni="09912345", length_dm=1105, beam_dm=114, kind=8030,
                                              cones=2, draught_cm=285, loaded=1, qualities=(1, 0, 1)))
        self.assertEqual((report.application, report.family, report.station, report.ship_code),
                         (ais_inland.INLAND_STATIC, ais_messages.VESSEL, None, 79))
        self.assertEqual(report.fields, {
            "eni": "09912345", "length_metres": 110.5, "beam_metres": 11.4, "inland_type": "Container vessel",
            "dangerous_cargo_signal": "2 blue cones", "draught_metres": 2.85, "loading": "Loaded",
            "speed_quality": "High", "course_quality": "Low", "heading_quality": "High"})
        self.assertEqual(report.absent, [])

    def test_defaults_are_not_available(self):
        report = read(modulator.inland_static(200_000_301, eni="00000000"))
        self.assertEqual(report.absent, ["eni", "length_metres", "beam_metres", "inland_type",
                                         "dangerous_cargo_signal", "draught_metres", "loading"])
        self.assertIsNone(report.ship_code)

    def test_a_type_outside_the_annex_is_named_by_its_code_and_the_ranges_end(self):
        report = read(modulator.inland_static(200_000_301, kind=8999, cones=4, length_dm=8001, draught_cm=2000,
                                              loaded=3))
        self.assertEqual((report.fields["inland_type"], report.fields["dangerous_cargo_signal"],
                          report.fields["draught_metres"], report.ship_code), ("Code 8999", "B flag", 20.0, None))
        self.assertIn("length_metres", report.absent)
        self.assertIn("loading", report.absent)


class PersonsTest(unittest.TestCase):
    def test_broadcast_counts(self):
        report = read(modulator.inland_persons(200_000_301, crew=4, passengers=120, personnel=12))
        self.assertEqual((report.family, report.fields),
                         (ais_messages.VESSEL, {"crew_on_board": 4, "passengers_on_board": 120,
                                                "shipboard_personnel_on_board": 12}))
        self.assertEqual(read(modulator.inland_persons(200_000_301)).absent,
                         ["crew_on_board", "passengers_on_board", "shipboard_personnel_on_board"])

    def test_an_addressed_message_s_content_is_never_read(self):
        # Message 6 with DAC 200 and FI 55, 10, 25 and 26: nothing read, whatever follows.
        for fi in (55, 10, 25, 26):
            bits = (modulator.field_bits(6, 6) + modulator.field_bits(0, 2) + modulator.field_bits(200_000_301, 30)
                    + modulator.field_bits(0, 2) + modulator.field_bits(200_000_302, 30) + modulator.field_bits(0, 2)
                    + modulator.field_bits(200, 10) + modulator.field_bits(fi, 6) + modulator.field_bits(24, 8)
                    + modulator.text_bits("PRIVATE TEXT", 40))
            report = read(bits)
            self.assertEqual((report.fields, report.text, report.application, report.family, report.station),
                             ({}, None, None, None, None), fi)


class BridgeClearanceTest(unittest.TestCase):
    def test_a_bridge_told_by_its_place(self):
        report = read(modulator.bridge_clearance(2_000_401, "ZZ", "ZZ001", "BR001", 1234, 712, minutes=605,
                                                 accuracy=5))
        self.assertEqual((report.family, report.station), (ais_messages.SIGNAL, "bridge ZZ ZZ001 BR001 01234"))
        self.assertEqual(report.fields, {
            "name": "Bridge ZZ ZZ001 BR001 01234", "un_country": "ZZ", "fairway_section": "ZZ001",
            "object_code": "BR001", "fairway_hectometre": 1234, "bridge_clearance_metres": 7.12,
            "measured_utc": "10:05", "clearance_accuracy": "within 5 cm"})

    def test_unknowns_and_the_worst_accuracy(self):
        report = read(modulator.bridge_clearance(2_000_401, "", "00000", "BR001", 0, 0, accuracy=31))
        self.assertEqual(report.station, "bridge ?? ????? BR001 00000")
        self.assertEqual(report.fields["clearance_accuracy"], "worse than 30 cm")
        self.assertEqual(report.absent, ["un_country", "fairway_section", "fairway_hectometre",
                                         "bridge_clearance_metres", "measured_utc"])

    def test_another_version_is_not_read(self):
        report = read(modulator.bridge_clearance(2_000_401, "ZZ", "ZZ001", "BR001", 1234, 712, version=1))
        self.assertEqual((report.application, report.family, report.station, report.fields),
                         (ais_inland.BRIDGE_CLEARANCE, None, None, {}))


class WaterLevelsTest(unittest.TestCase):
    def test_each_gauge_an_entity_of_its_own(self):
        report = read(modulator.water_levels(2_000_401, "ZZ", [(1501, 0, 352), (1502, 4, -48), (1503, 1, None)]))
        self.assertEqual((report.family, report.fields), (ais_messages.WEATHER, {"gauges": 2}))
        self.assertEqual([(target.station, target.family, target.fields) for target in report.targets], [
            ("gauge ZZ 1501", ais_messages.WEATHER, {"name": "Gauge ZZ 1501", "un_country": "ZZ", "gauge_id": 1501,
                                                     "water_level_metres": 3.52,
                                                     "water_level_reference": "Gauge's own value"}),
            ("gauge ZZ 1502", ais_messages.WEATHER, {"name": "Gauge ZZ 1502", "un_country": "ZZ", "gauge_id": 1502,
                                                     "water_level_metres": -0.48,
                                                     "water_level_reference": "RIS Index zero point"})])

    def test_the_level_s_ends_and_a_reserved_reference(self):
        report = read(modulator.water_levels(2_000_401, "ZZ", [(1, 5, 65_535), (2, 0, -65_535)]))
        self.assertEqual([target.fields["water_level_metres"] for target in report.targets], [655.35, -655.35])
        self.assertEqual(report.targets[0].absent, ["water_level_reference"])


class SignalStationTest(unittest.TestCase):
    def test_its_type_number_signal_and_lights(self):
        report = read(modulator.signal_station(2_000_401, "ZZ", "ZZ001", 2, 3, 987, 6, (5, 4, 4, 4),
                                               orientation=270, impact=2))
        self.assertEqual((report.family, report.station), (ais_messages.SIGNAL, "signal ZZ ZZ001 Lock 3 00987"))
        self.assertEqual(report.fields, {
            "name": "Lock signal station 3", "un_country": "ZZ", "fairway_section": "ZZ001",
            "fairway_hectometre": 987, "signal_form": 6, "orientation_deg": 270, "signal_impact": "Downstream",
            "lights": "Red, green, green, green"})

    def test_unknowns(self):
        report = read(modulator.signal_station(2_000_401, "ZZ", "ZZ001", 0, 10, 987, 15, (0, 1, 7)))
        self.assertEqual((report.fields["name"], report.fields["lights"]),
                         ("Signal station", "Unknown, no light, yellow flashing"))
        self.assertEqual(report.absent, ["signal_form", "orientation_deg", "signal_impact"])
        self.assertIsNone(read(modulator.signal_station(2_000_401, "ZZ", "ZZ001", 1, 1, 9, 1, ())).fields.get(
            "lights"))

    def test_the_older_signal_status_by_its_position(self):
        report = read(modulator.signal_status(2_000_401, 40.5, -30.25, 6, 544_400_000, orientation=90, impact=1))
        self.assertEqual((report.application, report.family, report.station),
                         (ais_inland.SIGNAL_STATUS, ais_messages.SIGNAL, "40.50000 -30.25000"))
        self.assertEqual(report.fields, {"latitude": 40.5, "longitude": -30.25, "signal_form": 6,
                                         "orientation_deg": 90, "signal_impact": "Upstream",
                                         "lights": "Red, green, green, green"})
        nowhere = read(modulator.signal_status(2_000_401, None, None, 0, 999_999_999 + 1))
        self.assertEqual((nowhere.station, nowhere.fields), (None, {}))


class IsrsTextTest(unittest.TestCase):
    def test_its_text_and_place(self):
        report = read(modulator.isrs_text(2_000_401, "ZZ", "ZZ001", "TX001", 55, "TEST WATERWAY NOTICE"))
        self.assertEqual((report.text, report.fields, report.family, report.station),
                         ("TEST WATERWAY NOTICE", {"isrs_code": "ZZ ZZ001 TX001 00055"}, None, None))

    def test_two_at_signs_withdraw_it(self):
        report = read(modulator.isrs_text(2_000_401, "ZZ", "ZZ001", "TX001", 55, "@@ TEST"))
        self.assertEqual((report.text, report.fields["withdrawn"]), (None, True))


class EmmaWarningTest(unittest.TestCase):
    def test_its_type_period_places_and_intensity(self):
        report = read(modulator.emma_warning(2_000_401, (26, 12, 16, 8, 0), (26, 12, 17, 18, 30), (40.5, -30.25),
                                             (40.6, -30.1), kind=1, intensity=3, wind=6, minimum=20, maximum=40))
        self.assertEqual((report.family, report.station), (None, None))
        self.assertEqual(report.fields, {"from_utc": "2026-12-16 08:00", "until_utc": "2026-12-17 18:30",
                                         "from_position": "40.50000, -30.25000", "to_position": "40.60000, -30.10000",
                                         "emma_type": "Wind", "emma_intensity": "Strong", "wind_from": "SW"})

    def test_nothing_available(self):
        report = read(modulator.emma_warning(2_000_401, (0, 0, 0, 24, 60), (0, 0, 0, 24, 60), (None, None),
                                             (None, None), kind=0, intensity=0, wind=0))
        self.assertEqual(report.fields, {})
        self.assertEqual(len(report.absent), 7)


class CutShortTest(unittest.TestCase):
    def test_a_message_a_byte_short_gives_nothing(self):
        for bits, length in ((modulator.inland_static(200_000_301, kind=8030), 152),
                             (modulator.inland_persons(200_000_301, crew=3), 80),
                             (modulator.bridge_clearance(2_000_401, "ZZ", "ZZ001", "BR001", 1, 712), 176),
                             (modulator.water_levels(2_000_401, "ZZ", [(1501, 0, 352)]), 160),
                             (modulator.signal_station(2_000_401, "ZZ", "ZZ001", 2, 3, 987, 6, (5,)), 160),
                             (modulator.signal_status(2_000_401, 40.5, -30.25, 6, 5), 152),
                             (modulator.emma_warning(2_000_401, (26, 12, 16, 8, 0), (26, 12, 17, 18, 30),
                                                     (40.5, -30.25), (40.6, -30.1), 1, 3, 6), 248)):
            report = read(bits[:length])
            self.assertEqual((report.family, report.fields, report.station, report.targets), (None, {}, None, []),
                             report.application)

    def test_the_older_water_levels_are_named_alone(self):
        bits = modulator.application(2_000_401, 24, modulator.text_bits("ZZ", 2) + modulator.field_bits(1501, 11)
                                     + modulator.field_bits(352, 14) + modulator.field_bits(0, 75), dac=200)
        report = read(bits)
        self.assertEqual((report.application, report.family, report.fields), (ais_inland.OLDER_WATER_LEVELS, None, {}))


if __name__ == "__main__":
    unittest.main()
