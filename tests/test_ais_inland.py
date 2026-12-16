"""Tests for Inland AIS's broadcasts (radiolack.plugins.ais_inland), read
from the test modulator's messages, which it writes from CESNI's ES-RIS
2027 and, for VTT 1.2's older messages, from gpsd's AIVDM page, apart
from the reader: the inland static data (FI 10), the persons on board
(FI 55), the bridge clearance (FI 25), the water levels (FI 26), the
signal stations (FI 41 and FI 40), the waterway text (FI 44), the
EMMA warning (FI 23), the convoy (FI 11), the control message (FI 1)
and the geographic notice (FI 42), with fictitious places, gauges,
barges and MMSIs."""

from __future__ import annotations

import math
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
        # Message 6 with DAC 200 and FI 55, 10, 25, 26, 42, 11 and 1: nothing read, whatever follows.
        for fi in (55, 10, 25, 26, 42, 11, 1):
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


class ConvoyTest(unittest.TestCase):
    def test_its_formation_and_barges(self):
        report = read(modulator.convoy(200_000_301, 37, [(2_345_678, 1), (0, 2), (12_345_678, 3), (99_999_999, 0),
                                                         (100_000_000, 1)]))
        self.assertEqual((report.application, report.family, report.station),
                         (ais_inland.CONVOY, ais_messages.VESSEL, None))
        self.assertEqual(report.fields, {
            "convoy_formation": 37, "barges": 3,
            "barge_list": "02345678 loaded, 12345678 loaded with dangerous cargo, 99999999"})

    def test_without_barges_and_another_version(self):
        report = read(modulator.convoy(200_000_301, 5, []))
        self.assertEqual((report.fields, report.absent), ({"convoy_formation": 5, "barges": 0}, ["barge_list"]))
        self.assertEqual(read(modulator.convoy(200_000_301, 5, [(2_345_678, 1)], version=1)).fields, {})


class ControlTest(unittest.TestCase):
    def test_what_it_asks_and_where(self):
        report = read(modulator.control_message(2_000_401, "ZZ", "ZZ001", 12, 34, 200, 11, timeout=0, interval=6))
        self.assertEqual((report.application, report.family, report.station), (ais_inland.CONTROL, None, None))
        self.assertEqual(report.fields, {
            "isrs_code": "ZZ ZZ001", "fairway_km": "km 12 to 34", "control": "Enables",
            "controlled_application": "DAC 200, FI 11", "reporting_interval_min": 6,
            "control_timeout": "until disabled"})

    def test_the_whole_section_and_a_disabling(self):
        report = read(modulator.control_message(2_000_401, "ZZ", "00000", 4095, 4095, 200, 11, enable=0))
        self.assertEqual({key: report.fields[key] for key in ("isrs_code", "fairway_km", "control", "control_timeout")},
                         {"isrs_code": "ZZ ?????", "fairway_km": "whole section", "control": "Disables",
                          "control_timeout": "for 120 min"})
        self.assertEqual(report.absent, ["reporting_interval_min"])
        self.assertNotIn("fairway_km", read(modulator.control_message(2_000_401, "ZZ", "ZZ001", 4001, 12, 200,
                                                                      11)).fields)
        self.assertEqual(read(modulator.control_message(2_000_401, "ZZ", "ZZ001", 1, 2, 200, 11, version=0)).fields,
                         {})


def distance_m(one, other):
    """The great-circle distance between two latitudes and longitudes, on the reader's sphere."""
    first, second = math.radians(one[0]), math.radians(other[0])
    across = math.radians(other[1] - one[1])
    cosine = math.sin(first) * math.sin(second) + math.cos(first) * math.cos(second) * math.cos(across)
    return 6_371_008.8 * math.acos(max(-1.0, min(1.0, cosine)))


class GeographicNoticeTest(unittest.TestCase):
    def test_a_circle_with_its_action_start_duration_and_text(self):
        sub_areas = [modulator.inland_circle(40.5, -30.25, 300, scale=1), modulator.inland_text("FAIRWAY CLOSED"),
                     modulator.inland_text(" UNTIL NOON")]
        report = read(modulator.geographic_notice(2_000_401, 7, 18, sub_areas, action=1, duration=90))
        self.assertEqual((report.application, report.family, report.station, report.text),
                         (ais_inland.GEOGRAPHIC_NOTICE, ais_messages.AREA, "notice 7",
                          "FAIRWAY CLOSED  UNTIL NOON"))
        self.assertEqual({key: report.fields[key] for key in ("name", "notice_action", "start_utc", "duration_min",
                                                              "latitude", "longitude")},
                         {"name": "Caution: fairway closed", "notice_action": "Directive", "start_utc": "12-24 06:00",
                          "duration_min": 90, "latitude": 40.5, "longitude": -30.25})
        [outline] = report.geometry
        self.assertEqual((outline["kind"], len(outline["points"])), ("area", 36))
        for point in outline["points"]:
            self.assertAlmostEqual(distance_m([40.5, -30.25], point), 3000, delta=1)

    def test_a_rectangle_s_sides_are_rhumb_lines(self):
        report = read(modulator.geographic_notice(2_000_401, 8, 82, [modulator.inland_rectangle(40.5, -30.25, 20, 10,
                                                                                                scale=2)]))
        [rectangle] = report.geometry
        # East along the parallel, 2 km, then north along the meridian, 1 km, from the corner.
        east_deg = math.degrees(2000 / (6_371_008.8 * math.cos(math.radians(40.5))))
        north_deg = math.degrees(1000 / 6_371_008.8)
        expected = [[40.5, -30.25], [40.5, -30.25 + east_deg], [40.5 + north_deg, -30.25 + east_deg],
                    [40.5 + north_deg, -30.25]]
        self.assertEqual(rectangle["kind"], "area")
        for point, wanted in zip(rectangle["points"], expected, strict=True):
            self.assertAlmostEqual(point[0], wanted[0], places=5)
            self.assertAlmostEqual(point[1], wanted[1], places=5)

    def test_a_sector(self):
        report = read(modulator.geographic_notice(2_000_401, 9, 9, [modulator.inland_sector(40.5, -30.25, 500, 0, 90)]))
        [sector] = report.geometry
        self.assertEqual((sector["kind"], sector["points"][0], len(sector["points"])), ("area", [40.5, -30.25], 11))

    def test_points_linked_into_a_polyline_and_a_polygon(self):
        line = [modulator.inland_circle(40.5, -30.25, 0, link=1), modulator.inland_circle(40.51, -30.24, 0, link=1),
                modulator.inland_circle(40.52, -30.25, 0, link=0)]
        polygon = [modulator.inland_circle(40.6, -30.3, 0, link=2), modulator.inland_circle(40.61, -30.3, 0, link=2),
                   modulator.inland_circle(40.61, -30.29, 0, link=0)]
        report = read(modulator.geographic_notice(2_000_401, 10, 47, line + polygon))
        self.assertEqual(report.geometry, [
            {"kind": "line", "points": [[40.5, -30.25], [40.51, -30.24], [40.52, -30.25]]},
            {"kind": "area", "points": [[40.6, -30.3], [40.61, -30.3], [40.61, -30.29]]}])

    def test_a_polygon_from_its_point_0_and_a_mixed_polyline(self):
        # A polygon's sub-area after a point of link 0; a polyline of points and a polyline's sub-area, linked.
        report = read(modulator.geographic_notice(2_000_401, 11, 120, [
            modulator.inland_circle(40.5, -30.25, 0), modulator.inland_chain([(0, 1000), (360, 1000)], polygon=True),
            modulator.inland_circle(40.7, -30.25, 0, link=1), modulator.inland_chain([(0, 1000)], link=1),
            modulator.inland_circle(40.72, -30.25, 0)]))
        polygon, line = report.geometry
        north_deg = math.degrees(1000 / 6_371_008.8)
        self.assertEqual(polygon["kind"], "area")
        self.assertEqual(polygon["points"][0], [40.5, -30.25])
        self.assertAlmostEqual(polygon["points"][1][0], 40.5 + north_deg, places=5)
        self.assertAlmostEqual(polygon["points"][2][0], 40.5, places=5)
        self.assertEqual(line["kind"], "line")
        self.assertEqual([round(point[0], 4) for point in line["points"]], [40.7, round(40.7 + north_deg, 4), 40.72])

    def test_a_chain_without_its_point_0_is_left_out(self):
        report = read(modulator.geographic_notice(2_000_401, 12, 18, [modulator.inland_chain([(0, 1000)])]))
        self.assertEqual((report.geometry, report.station), ([], None))
        self.assertIn("geometry", report.absent)

    def test_without_a_start_or_a_duration_it_goes_to_the_journal_alone(self):
        for notice in (modulator.geographic_notice(2_000_401, 13, 18, [modulator.inland_circle(40.5, -30.25, 300)],
                                                   month=0),
                       modulator.geographic_notice(2_000_401, 13, 18, [modulator.inland_circle(40.5, -30.25, 300)],
                                                   duration=262_143)):
            report = read(notice)
            self.assertEqual((report.family, report.station, report.geometry, report.fields["name"]),
                             (ais_messages.AREA, None, [], "Caution: fairway closed"))

    def test_a_cancellation_and_another_version(self):
        report = read(modulator.geographic_notice(2_000_401, 7, 126, [], month=0, day=0, hour=24, minute=60,
                                                  duration=0))
        self.assertEqual((report.cancels, report.station), (True, "notice 7"))
        circle = modulator.inland_circle(40.5, -30.25, 300)
        self.assertEqual(read(modulator.geographic_notice(2_000_401, 7, 18, [circle], version=1)).fields, {})

    def test_rhumb_lines_due_north_and_due_east(self):
        self.assertEqual(ais_inland._rhumb([0.0, 10.0], 90, 111_195.08), [0.0, 11.0])
        north = ais_inland._rhumb([45.0, 10.0], 0, 111_195.08)
        self.assertAlmostEqual(north[0], 46.0, places=4)
        self.assertEqual(north[1], 10.0)


class CutShortTest(unittest.TestCase):
    def test_a_message_a_byte_short_gives_nothing(self):
        for bits, length in ((modulator.inland_static(200_000_301, kind=8030), 152),
                             (modulator.inland_persons(200_000_301, crew=3), 80),
                             (modulator.bridge_clearance(2_000_401, "ZZ", "ZZ001", "BR001", 1, 712), 176),
                             (modulator.water_levels(2_000_401, "ZZ", [(1501, 0, 352)]), 160),
                             (modulator.signal_station(2_000_401, "ZZ", "ZZ001", 2, 3, 987, 6, (5,)), 160),
                             (modulator.signal_status(2_000_401, 40.5, -30.25, 6, 5), 152),
                             (modulator.emma_warning(2_000_401, (26, 12, 16, 8, 0), (26, 12, 17, 18, 30),
                                                     (40.5, -30.25), (40.6, -30.1), 1, 3, 6), 248),
                             (modulator.convoy(200_000_301, 37, []), 64),
                             (modulator.control_message(2_000_401, "ZZ", "ZZ001", 12, 34, 200, 11), 160),
                             (modulator.geographic_notice(2_000_401, 7, 18, []), 112)):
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
