"""Tests for AIS's binary broadcasts' applications (radiolack.plugins.
ais_applications), read from the test modulator's messages, which it
writes from IMO SN.1/Circ.289's tables apart from the reader: the
extended static data (FI 24), the VTS targets (FI 17), the traffic
signals (FI 19), a ship's weather observation in both variants (FI 21)
and the text description (FI 29)."""

from __future__ import annotations

import unittest

from radiolack.plugins import ais_messages
from tests import ais_modulator as modulator


def read(bits):
    return ais_messages.read(modulator.payload(bits))


class ExtendedStaticTest(unittest.TestCase):
    def test_every_field_in_its_units(self):
        report = read(modulator.extended_static(
            200_000_101, air_draught_dm=455, ports=("ZZAAA", "ZZBBB", ""), equipment=(1, 1, 2, 3),
            lloyds_type="TSTTYPE", ice_class=1, shaft_power=12_000, vhf_channel=16, gross_tonnage=35_000,
            loading=1, heavy_fuel_oil=2, light_fuel_oil=1, diesel=3, bunker=1_500, persons=24))
        self.assertEqual((report.application, report.family, report.station), ((1, 24), ais_messages.VESSEL, None))
        self.assertEqual(report.fields, {
            "air_draught_metres": 45.5, "last_port": "ZZAAA", "next_port": "ZZBBB",
            "equipment_operational": "AIS class A, ATA", "equipment_not_operational": "BNWAS",
            "ice_class": "IACS PC 1", "shaft_power_hp": 12_000, "vhf_channel": 16, "lloyds_type": "TSTTYPE",
            "gross_tonnage": 35_000, "loading": "Laden", "heavy_fuel_oil": True, "light_fuel_oil": False,
            "bunker_tonnes": 1_500, "persons_on_board": 24})
        self.assertEqual(report.absent, ["second_port", "diesel"])

    def test_nothing_available(self):
        report = read(modulator.extended_static(200_000_101))
        self.assertEqual(report.fields, {})
        self.assertEqual(len(report.absent), 17)

    def test_the_last_equipment_is_read_in_its_place(self):
        report = read(modulator.extended_static(200_000_101, equipment=(0,) * 24 + (2,)))
        self.assertEqual(report.fields, {"equipment_not_operational": "VDR or S-VDR"})


class VtsTargetsTest(unittest.TestCase):
    def test_each_target_with_its_identifier(self):
        report = read(modulator.vts_targets(2_000_301, [
            (0, 200_000_201, 40.5, -30.25, 270, 15, 12), (2, "QTEST9", 40.6, -30.3, 360, 60, 255),
            (3, "@@@@@@@", 40.7, -30.4, 90, 5, 3), (0, 200_000_204, None, None, 0, 0, 0)]))
        self.assertEqual((report.application, report.fields, report.family), ((1, 17), {"targets": 3}, None))
        self.assertEqual([target.station for target in report.targets],
                         ["target MMSI 200000201", "target Call sign QTEST9", "target 3"])
        first, second, third = report.targets
        self.assertEqual((first.mmsi, first.family), (2_000_301, ais_messages.VTS))
        self.assertEqual(first.fields, {"latitude": 40.5, "longitude": -30.25, "target_identifier": "200000201",
                                        "target_identifier_type": "MMSI", "course_deg": 270, "second": 15,
                                        "speed_kt": 12})
        self.assertEqual(second.fields["target_identifier"], "QTEST9")
        self.assertEqual(second.absent, ["course_deg", "second", "speed_kt"])
        self.assertNotIn("target_identifier", third.fields)

    def test_a_message_of_one_target(self):
        report = read(modulator.vts_targets(2_000_301, [(1, 9_000_007, -10.0, 60.0, 0, 0, 0)]))
        self.assertEqual([(target.station, target.fields["target_identifier_type"]) for target in report.targets],
                         [("target IMO 9000007", "IMO")])


class TrafficSignalTest(unittest.TestCase):
    def test_the_signal_station_and_its_signals(self):
        report = read(modulator.traffic_signal(2_000_302, "TEST SIGNAL", 41.2, -29.8, service=1, signal=3, hour=15,
                                               minute=45, next_signal=4))
        self.assertEqual((report.application, report.family, report.station),
                         ((1, 19), ais_messages.SIGNAL, "41.20000 -29.80000"))
        self.assertEqual(report.fields, {
            "name": "TEST SIGNAL", "latitude": 41.2, "longitude": -29.8, "service": "Regular",
            "signal": "IALA 3: proceed, one-way traffic", "next_shift": "15:45",
            "next_signal": "IALA 4: proceed, two-way traffic"})

    def test_values_not_available(self):
        report = read(modulator.traffic_signal(2_000_302, "", None, None, service=0, signal=0))
        self.assertEqual((report.fields, report.station), ({}, None))
        self.assertEqual(report.absent, ["name", "service", "signal", "next_shift", "next_signal"])

    def test_a_reserved_signal_is_left_out(self):
        self.assertIn("signal", read(modulator.traffic_signal(2_000_302, "X", 41.0, -29.0, signal=14)).absent)


class ShipWeatherTest(unittest.TestCase):
    def test_the_ship_s_own_variant(self):
        report = read(modulator.ship_weather(
            200_000_101, "TEST GROUND", 42.0, -31.5, present_weather=2, visibility=55, humidity=80, wind_speed=18,
            wind_direction=200, pressure=210, pressure_tendency=3, air_temperature=125, water_temperature=160,
            wave_period=7, wave_height=20, wave_direction=210, swell_height=25, swell_direction=230, swell_period=11))
        self.assertEqual((report.application, report.family, report.station),
                         ((1, 21), ais_messages.WEATHER, "observation"))
        self.assertEqual(report.fields, {
            "location": "TEST GROUND", "latitude": 42.0, "longitude": -31.5, "utc": "day 15, 14:30",
            "present_weather": "Rain", "visibility_nm": 5.5, "visibility_beyond_range": False,
            "relative_humidity_pct": 80, "wind_speed_kt": 18, "wind_from_deg": 200, "pressure_hpa": 1009,
            "pressure_tendency_code": 3, "air_temperature_c": 12.5, "water_temperature_c": 16.0, "wave_period_s": 7,
            "wave_height_metres": 2.0, "wave_direction_deg": 210, "swell_height_metres": 2.5,
            "swell_direction_deg": 230, "swell_period_s": 11})
        self.assertEqual(report.absent, [])

    def test_the_ship_s_own_variant_not_available(self):
        report = read(modulator.ship_weather(200_000_101, "", None, None, day=0))
        self.assertEqual(report.fields, {})
        self.assertEqual(len(report.absent), 18)

    def test_wmo_s_variant_in_radiolack_s_units(self):
        report = read(modulator.wmo_weather(
            200_000_101, longitude=14_850, latitude=13_200, month=12, day=16, hour=9, minute=3, course=18, speed=12,
            heading=19, pressure=1_132, pressure_change=512, pressure_tendency=2, wind_direction=46, wind_speed=20,
            relative_wind_direction=10, relative_wind_speed=16, gust_speed=30, gust_direction=47,
            air_temperature=651, humidity=75, sea_temperature=210, visibility=20, present_weather=2,
            past_weather_1=1, past_weather_2=0, cloud_cover=6, low_cloud_amount=3, low_cloud_type=31,
            middle_cloud_type=21, high_cloud_type=11, cloud_base=50, wave_period=6, wave_height=4,
            swell_direction=27, swell_period=9, swell_height=5))
        self.assertEqual((report.family, report.station), (ais_messages.WEATHER, "observation"))
        self.assertEqual(report.fields, {
            "latitude": 42.0, "longitude": -31.5, "utc": "12-16 09:30", "ship_course_deg": 90,
            "ship_speed_kt": 11.7, "ship_heading_deg": 95, "pressure_hpa": 1013.2, "pressure_change_hpa": 1.2,
            "pressure_tendency_code": 2, "wind_from_deg": 230, "wind_speed_kt": 19.4, "relative_wind_from_deg": 50,
            "relative_wind_speed_kt": 15.6, "wind_gust_kt": 29.2, "wind_gust_from_deg": 235,
            "air_temperature_c": 14.95, "relative_humidity_pct": 75, "water_temperature_c": 15.85,
            "visibility_km": 5.23, "present_weather_code": 2, "past_weather_1_code": 1, "past_weather_2_code": 0,
            "cloud_cover_pct": 60, "low_cloud_amount_code": 3, "low_cloud_type_code": 31,
            "middle_cloud_type_code": 21, "high_cloud_type_code": 11, "cloud_base_metres": 400, "wave_period_s": 6,
            "wave_height_metres": 2.0, "swell_direction_deg": 270, "swell_period_s": 9, "swell_height_metres": 2.5})
        self.assertEqual(report.absent, [
            "swell_2_direction_deg", "swell_2_period_s", "swell_2_height_metres", "ice_deposit_cm",
            "ice_accretion_rate_code", "ice_accretion_cause_code", "sea_ice_concentration_code", "ice_amount_code",
            "ice_situation_code", "ice_development_code", "ice_edge_bearing_deg"])

    def test_wmo_s_calm_and_ends_of_ranges(self):
        report = read(modulator.wmo_weather(200_000_101, wind_direction=0, course=0, speed=30, cloud_base=126,
                                            ice_edge_bearing=8))
        self.assertEqual({key: report.fields.get(key) for key in ("wind_from_deg", "ship_course_deg",
                                                                   "ship_speed_kt", "cloud_base_metres",
                                                                   "ice_edge_bearing_deg")},
                         {"wind_from_deg": None, "ship_course_deg": None, "ship_speed_kt": 29.2,
                          "cloud_base_metres": 2500, "ice_edge_bearing_deg": 360})
        self.assertNotIn("latitude", report.fields)


class TextDescriptionTest(unittest.TestCase):
    def test_its_text(self):
        report = read(modulator.text_description(200_000_101, "TEST NOTICE"))
        self.assertEqual((report.application, report.text, report.family, report.fields),
                         ((1, 29), "TEST NOTICE", None, {}))


class CutShortTest(unittest.TestCase):
    def test_an_application_cut_short_gives_nothing_but_its_dac_and_fi(self):
        for bits in (modulator.extended_static(200_000_101, persons=3),
                     modulator.traffic_signal(2_000_302, "TEST SIGNAL", 41.2, -29.8),
                     modulator.ship_weather(200_000_101, "TEST GROUND", 42.0, -31.5)):
            report = read(bits[:200])
            self.assertEqual((report.family, report.fields, report.station), (None, {}, None), report.application)


if __name__ == "__main__":
    unittest.main()
