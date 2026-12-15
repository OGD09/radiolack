"""Tests for AIS's messages (radiolack/plugins/ais_messages.py), on the
test modulator's messages (tests/ais_modulator.py), written apart from
the reader: each message's fields in their units, the values marked not
available left out and named, six-bit texts, and the addressed messages'
content never read."""

import unittest

from radiolack.plugins import ais_messages
from tests import ais_modulator as modulator


def read(bits):
    return ais_messages.read(modulator.payload(bits))


class PositionTest(unittest.TestCase):
    def test_a_class_a_position(self):
        report = read(modulator.position_report(200_000_001, -30.5, -120.25, 12.3, 45.5, 46, status=5, kind=3))
        self.assertEqual((report.kind, report.mmsi, report.family), (3, 200_000_001, ais_messages.VESSEL))
        # The modulator sends a rate of turn of 0: turning neither way.
        self.assertEqual(report.fields, {"class": "A", "status": "Moored", "turn_deg_min": 0.0, "speed_kt": 12.3,
                                         "latitude": -30.5, "longitude": -120.25, "course_deg": 45.5,
                                         "heading_deg": 46})
        self.assertEqual(report.absent, [])

    def test_values_not_available_are_named(self):
        bits = modulator.position_report(200_000_002, -30.0, -120.0, 0.0, 0.0, 511, status=15)
        # SOG 1023, COG 3600 and the rate of turn -128, written over the modulator's fields.
        bits[50:60] = modulator.field_bits(1023, 10)
        bits[116:128] = modulator.field_bits(3600, 12)
        bits[42:50] = modulator.field_bits(-128, 8)
        report = read(bits)
        self.assertEqual(sorted(report.absent), ["course_deg", "heading_deg", "speed_kt", "status", "turn_deg_min"])
        self.assertEqual(report.fields["latitude"], -30.0)

    def test_a_rate_of_turn(self):
        bits = modulator.position_report(200_000_003, -30.0, -120.0)
        for rot, expected in ((0, 0.0), (21, 19.7), (-21, -19.7), (126, 708.7)):
            with self.subTest(rot=rot):
                bits[42:50] = modulator.field_bits(rot, 8)
                self.assertEqual(read(bits).fields["turn_deg_min"], expected)
        bits[42:50] = modulator.field_bits(127, 8)
        self.assertIn("turn_deg_min", read(bits).absent)

    def test_a_position_not_available_is_left_out(self):
        bits = modulator.class_b_position(200_000_004, -30.0, -120.0)
        bits[57:112] = modulator.position_bits(None, None)
        report = read(bits)
        self.assertNotIn("latitude", report.fields)
        self.assertNotIn("longitude", report.fields)

    def test_a_class_b_position(self):
        report = read(modulator.class_b_position(200_000_005, 10.25, 150.5, 5.4, 210.0, 211))
        self.assertEqual(report.family, ais_messages.VESSEL)
        self.assertEqual(report.fields, {"class": "B", "speed_kt": 5.4, "latitude": 10.25, "longitude": 150.5,
                                         "course_deg": 210.0, "heading_deg": 211})

    def test_a_class_b_extended_position(self):
        report = read(modulator.class_b_extended(200_000_006, -35.0, -110.0, "TEST TERN", 37))
        self.assertEqual(report.fields, {"class": "B", "speed_kt": 6.5, "latitude": -35.0, "longitude": -110.0,
                                         "course_deg": 15.0, "heading_deg": 16, "name": "TEST TERN",
                                         "ship_type": "Pleasure craft", "length_metres": 12, "beam_metres": 4})

    def test_a_long_range_position(self):
        report = read(modulator.long_range(200_000_007, -25.5, -130.1, 11, 95, status=1))
        self.assertEqual(report.fields, {"status": "At anchor", "latitude": -25.5, "longitude": -130.1,
                                         "speed_kt": 11, "course_deg": 95})

    def test_a_sar_aircraft(self):
        report = read(modulator.sar_aircraft(111_200_008, -30.6, -120.1, 450, 120, 300.0))
        self.assertEqual(report.family, ais_messages.SAR)
        self.assertEqual(report.fields, {"altitude_m": 450, "speed_kt": 120, "latitude": -30.6, "longitude": -120.1,
                                         "course_deg": 300.0})


class StaticTest(unittest.TestCase):
    def test_static_and_voyage_data(self):
        report = read(modulator.static_voyage(200_000_009, "TEST ALBATROSS", "QTEST1", "NOWHERE AT SEA", 76,
                                              imo=9_000_001))
        self.assertEqual(report.fields, {"class": "A", "imo": 9_000_001, "call_sign": "QTEST1",
                                         "name": "TEST ALBATROSS", "ship_type": "Container ship", "length_metres": 150,
                                         "beam_metres": 22, "eta": "12-24 18:30", "draught_metres": 8.4,
                                         "destination": "NOWHERE AT SEA"})

    def test_static_data_parts(self):
        part_a = read(modulator.static_data_a(200_000_010, "TEST PETREL"))
        self.assertEqual((part_a.family, part_a.fields), (None, {"name": "TEST PETREL"}))
        part_b = read(modulator.static_data_b(200_000_010, "QTEST2", 36))
        self.assertEqual(part_b.fields, {"ship_type": "Sailing", "call_sign": "QTEST2", "length_metres": 11, "beam_metres": 3})

    def test_ship_types(self):
        self.assertEqual(ais_messages.ship_type(70), "Cargo")
        self.assertEqual(ais_messages.ship_type(84), "Tanker")
        self.assertEqual(ais_messages.ship_type(52), "Tug")
        for code in (0, 8, 10, 56, 100, 255):
            with self.subTest(code=code):
                self.assertIsNone(ais_messages.ship_type(code))

    def test_texts_of_at_signs_alone_are_not_available(self):
        report = read(modulator.static_data_a(200_000_011, ""))
        self.assertEqual(report.absent, ["name"])


class StationTest(unittest.TestCase):
    def test_a_base_station(self):
        report = read(modulator.base_station(2_000_012, -30.4, -120.3, (2026, 12, 15, 12, 0, 1)))
        self.assertEqual(report.family, ais_messages.BASE)
        self.assertEqual(report.fields, {"utc": "2026-12-15 12:00:01", "latitude": -30.4, "longitude": -120.3})
        unknown = read(modulator.base_station(2_000_012, -30.4, -120.3, (0, 0, 0, 24, 60, 60)))
        self.assertEqual(unknown.absent, ["utc"])

    def test_a_utc_response_names_no_family(self):
        report = read(modulator.base_station(200_000_013, -30.4, -120.3, (2026, 12, 15, 12, 0, 1), kind=11))
        self.assertIsNone(report.family)
        self.assertEqual(report.fields, {"latitude": -30.4, "longitude": -120.3})

    def test_an_aid_to_navigation_and_its_name_s_extension(self):
        report = read(modulator.aid_to_navigation(992_000_014, -30.45, -120.27, "TEST BUOY NUMBER ONE",
                                                  extension=" AND TWO", aton_type=25, virtual=True))
        self.assertEqual(report.family, ais_messages.ATON)
        self.assertEqual(report.fields, {"aton_type": "Starboard hand mark", "name": "TEST BUOY NUMBER ONE AND TWO",
                                         "latitude": -30.45, "longitude": -120.27, "off_position": False,
                                         "virtual": True})

    def test_a_safety_broadcast(self):
        report = read(modulator.safety_broadcast(200_000_015, "TEST MESSAGE, NO DANGER"))
        self.assertEqual((report.kind, report.text, report.fields), (14, "TEST MESSAGE, NO DANGER", {}))

    def test_an_addressed_message_s_content_is_never_read(self):
        bits = (modulator.field_bits(6, 6) + modulator.field_bits(0, 2) + modulator.field_bits(200_000_016, 30)
                + modulator.field_bits(0, 2) + modulator.field_bits(200_000_017, 30) + modulator.field_bits(0, 2)
                + modulator.text_bits("PRIVATE TEXT", 12))
        report = read(bits)
        self.assertEqual((report.kind, report.mmsi, report.addressee), (6, 200_000_016, 200_000_017))
        self.assertEqual((report.fields, report.text), ({}, None))

    def test_data_too_short_is_refused(self):
        self.assertIsNone(ais_messages.read(b"\x04\x00\x00"))


if __name__ == "__main__":
    unittest.main()
