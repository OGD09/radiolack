"""Tests for AIS's regional broadcasts (radiolack.plugins.ais_regional),
read from the test modulator's messages, which it writes from IALA's
collection of application specific messages apart from the reader: the
Saint Lawrence Seaway's stations, locks and version (DAC 316 and 366),
the GLA's monitoring data of an aid to navigation (DAC 235 and 250, FI
10) and the national texts (FI 0), with fictitious stations, locks,
vessels and MMSIs."""

from __future__ import annotations

import unittest

from radiolack.plugins import ais_applications, ais_messages, ais_regional
from tests import ais_modulator as modulator


def read(bits):
    return ais_messages.read(modulator.payload(bits))


class SeawayStationsTest(unittest.TestCase):
    def test_a_weather_station_s_every_field(self):
        report = read(modulator.seaway(2_000_401, 1, [modulator.seaway_weather(
            "ZZTEST1", 40.5, -30.25, wind=123, gust=1022, direction=225, pressure=10_132, air=-35, dew=-511,
            visibility=254, water=48)], dac=366))
        self.assertEqual((report.application, report.family, report.fields), ((366, 1), ais_messages.WEATHER,
                                                                             {"stations": 1}))
        [station] = report.targets
        self.assertEqual((station.family, station.station), (ais_messages.WEATHER, "seaway ZZTEST1"))
        self.assertEqual(station.fields, {
            "utc": "12-24 06:00", "latitude": 40.5, "longitude": -30.25, "name": "ZZTEST1", "wind_speed_kt": 12.3,
            "wind_gust_kt": 102.2, "wind_from_deg": 225, "pressure_hpa": 1013.2, "air_temperature_c": -3.5,
            "dew_point_c": -51.1, "visibility_km": 25.4, "visibility_beyond_range": True,
            "water_temperature_c": 4.8})

    def test_nothing_available(self):
        [station] = read(modulator.seaway(2_000_401, 1, [modulator.seaway_weather(
            "ZZTEST1", None, None, utc=(0, 0, 24, 60))])).targets
        self.assertEqual(station.fields, {"name": "ZZTEST1"})
        self.assertEqual(station.absent, ["utc", "wind_speed_kt", "wind_gust_kt", "wind_from_deg", "pressure_hpa",
                                          "air_temperature_c", "dew_point_c", "visibility_km",
                                          "water_temperature_c"])

    def test_wind_level_and_flow_reports_each_station_by_its_id(self):
        wind = read(modulator.seaway(2_000_401, 2, [modulator.seaway_wind("ZZWIND1", 40.5, -30.25, 80, 150, 338),
                                                    modulator.seaway_wind("ZZWIND2", 40.6, -30.3, 1023, 1023, 511)]))
        self.assertEqual([target.station for target in wind.targets], ["seaway ZZWIND1", "seaway ZZWIND2"])
        self.assertEqual({key: wind.targets[0].fields[key] for key in ("wind_speed_kt", "wind_gust_kt",
                                                                       "wind_from_deg")},
                         {"wind_speed_kt": 8.0, "wind_gust_kt": 15.0, "wind_from_deg": 338})
        level = read(modulator.seaway(2_000_401, 3, [modulator.seaway_level("ZZLEVEL", 40.5, -30.25, -48)]))
        self.assertEqual({key: level.targets[0].fields[key] for key in ("water_level_type", "water_level_metres",
                                                                        "vertical_datum")},
                         {"water_level_type": "Relative to datum", "water_level_metres": -0.48,
                          "vertical_datum": "IGLD-85"})
        unknown = read(modulator.seaway(2_000_401, 3, [modulator.seaway_level("ZZLEVEL", 40.5, -30.25, -32_768,
                                                                               datum=2)])).targets[0]
        self.assertEqual(unknown.absent[-2:], ["water_level_metres", "vertical_datum"])
        flow = read(modulator.seaway(2_000_401, 6, [modulator.seaway_flow("ZZFLOW1", 40.5, -30.25, 7_120)]))
        self.assertEqual(flow.targets[0].fields["water_flow_m3_s"], 7_120)
        self.assertIn("water_flow_m3_s",
                      read(modulator.seaway(2_000_401, 6, [modulator.seaway_flow("ZZFLOW1", 40.5, -30.25,
                                                                                 16_383)])).targets[0].absent)

    def test_a_station_without_an_id_by_its_position_and_one_without_either_left_out(self):
        report = read(modulator.seaway(2_000_401, 2, [modulator.seaway_wind("", 40.5, -30.25, 80, 150, 0),
                                                      modulator.seaway_wind("", None, None, 80, 150, 0)]))
        self.assertEqual([target.station for target in report.targets], ["seaway 40.50000 -30.25000"])

    def test_an_unknown_identifier_is_not_read(self):
        report = read(modulator.seaway(2_000_401, 4, [modulator.seaway_flow("ZZFLOW1", 40.5, -30.25, 10)]))
        self.assertEqual((report.family, report.targets, report.fields), (None, [], {}))


class SeawayLocksTest(unittest.TestCase):
    def test_a_lockage_order(self):
        report = read(modulator.lockage_order(2_000_401, "ZZLOCK1", 40.5, -30.25, [
            ("TEST VESSEL ONE", 1, (12, 24, 7, 30)), ("", 0, (12, 24, 8, 0)), ("TEST VESSEL TWO", 0, (0, 0, 24, 60))]))
        self.assertEqual((report.application, report.family, report.station), ((316, 2), ais_messages.SIGNAL,
                                                                               "lock ZZLOCK1"))
        self.assertEqual(report.fields, {
            "utc": "12-24 06:00", "latitude": 40.5, "longitude": -30.25, "name": "Lock ZZLOCK1",
            "lockage_order": "TEST VESSEL ONE up 12-24 07:30; TEST VESSEL TWO down"})

    def test_a_lock_without_an_id_or_vessels(self):
        self.assertIsNone(read(modulator.lockage_order(2_000_401, "", 40.5, -30.25, [])).station)
        self.assertEqual(read(modulator.lockage_order(2_000_401, "ZZLOCK1", 40.5, -30.25, [])).absent,
                         ["lockage_order"])

    def test_a_vessel_s_estimated_lock_times(self):
        report = read(modulator.lock_times(2_000_401, "TEST VESSEL ONE", "ZZPLACE", (12, 24, 5, 10), "ZZLOCK1",
                                           (12, 24, 7, 30), "ZZLOCK2", (0, 0, 24, 60), "ZZLOCK2", dac=366))
        self.assertEqual((report.family, report.station), (None, None))
        self.assertEqual(report.fields, {
            "utc": "12-24 06:00", "vessel": "TEST VESSEL ONE", "last_location": "ZZPLACE",
            "last_ata_utc": "12-24 05:10", "first_lock": "ZZLOCK1", "first_lock_eta_utc": "12-24 07:30",
            "second_lock": "ZZLOCK2", "delayed_at": "ZZLOCK2"})
        self.assertEqual(report.absent, ["second_lock_eta_utc"])

    def test_the_version(self):
        self.assertEqual(read(modulator.seaway_version(2_000_401, 4, 0)).fields, {"seaway_version": "4.0"})


class AtonMonitoringTest(unittest.TestCase):
    def test_every_field(self):
        report = read(modulator.aton_monitoring(992_000_101, 250, external_1=81, racon=2, light=1, alarm=1,
                                                inputs=0b1000_0101, off_position=1, dac=250))
        self.assertEqual((report.application, report.family, report.station), ((250, 10), None, None))
        self.assertEqual(report.fields, {
            "supply_volts": 12.5, "analogue_1_volts": 4.05, "racon": "Operational", "light": "On",
            "aton_health": "Alarm", "inputs_on": "0, 2, 7", "off_position": True})
        self.assertEqual(report.absent, ["analogue_2_volts"])

    def test_nothing_monitored(self):
        report = read(modulator.aton_monitoring(992_000_101, 0))
        self.assertEqual({key: report.fields[key] for key in ("racon", "light", "aton_health", "inputs_on",
                                                              "off_position")},
                         {"racon": "Not installed", "light": "None or not monitored", "aton_health": "Good",
                          "inputs_on": "None", "off_position": False})


class NationalTextTest(unittest.TestCase):
    def test_a_text_under_a_national_dac(self):
        for dac in (210, 248, 353):
            bits = modulator.application(2_000_401, 0, modulator.field_bits(0, 12)
                                         + modulator.text_bits("TEST NATIONAL TEXT", 18), dac=dac)
            self.assertEqual(read(bits).text, "TEST NATIONAL TEXT", dac)


class ScopeTest(unittest.TestCase):
    def test_the_applications_dispatch_every_regional_dac(self):
        self.assertEqual(ais_applications.REGIONAL_DACS, ais_regional.DACS)

    def test_an_addressed_message_s_content_is_never_read(self):
        for dac, fi in ((316, 1), (366, 2), (316, 32), (235, 10), (250, 10), (210, 0)):
            bits = (modulator.field_bits(6, 6) + modulator.field_bits(0, 2) + modulator.field_bits(2_000_401, 30)
                    + modulator.field_bits(0, 2) + modulator.field_bits(200_000_302, 30) + modulator.field_bits(0, 2)
                    + modulator.field_bits(dac, 10) + modulator.field_bits(fi, 6) + modulator.field_bits(1, 8)
                    + modulator.text_bits("PRIVATE TEXT", 40))
            report = read(bits)
            self.assertEqual((report.fields, report.text, report.application, report.targets), ({}, None, None, []),
                             (dac, fi))

    def test_a_message_a_byte_short_gives_nothing(self):
        for bits, length in ((modulator.aton_monitoring(992_000_101, 250), 96),
                             (modulator.seaway(2_000_401, 2, [modulator.seaway_wind("ZZWIND1", 40.5, -30.25, 1, 2, 3)]),
                              192),
                             (modulator.lockage_order(2_000_401, "ZZLOCK1", 40.5, -30.25, []), 176),
                             (modulator.lock_times(2_000_401, "V", "A", (1, 1, 1, 1), "B", (1, 1, 1, 1), "C",
                                                   (1, 1, 1, 1), "D"), 400),
                             (modulator.seaway_version(2_000_401, 4, 0), 72)):
            report = read(bits[:length])
            self.assertEqual((report.family, report.fields, report.station, report.targets), (None, {}, None, []),
                             report.application)


if __name__ == "__main__":
    unittest.main()
