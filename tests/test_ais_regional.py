"""Tests for AIS's regional broadcasts (radiolack.plugins.ais_regional),
read from the test modulator's messages, which it writes from IALA's
collection of application specific messages apart from the reader: the
Saint Lawrence Seaway's stations, locks and version (DAC 316 and 366),
the GLA's monitoring data of an aid to navigation (DAC 235 and 250, FI
10), the national texts (FI 0), the US Coast Guard's notices, texts,
environmental sites, waterways and locks (DAC 367, and 366's lock
status) and Denmark's intended route (DAC 219), with fictitious
stations, locks, vessels and MMSIs."""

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


class UscgNoticeTest(unittest.TestCase):
    def test_a_notice_drawn_as_es_ris_s_its_polyline_from_a_rectangle_of_no_size(self):
        report = read(modulator.uscg_notice(2_000_401, 7, 47, [
            modulator.inland_rectangle(40.5, -30.25, 0, 0), modulator.inland_chain([(180, 500), (90, 300)]),
            modulator.inland_circle(40.6, -30.2, 250), modulator.inland_text("TEST ICE EDGE")], action=1))
        self.assertEqual((report.application, report.family, report.station), ((367, 22), ais_messages.AREA,
                                                                               "notice 7"))
        self.assertEqual(report.fields, {
            "name": "Ice: ice edge", "notice_action": "Directive", "start_utc": "12-24 06:00", "duration_min": 120,
            "text": "TEST ICE EDGE", "latitude": 40.5, "longitude": -30.25})
        line, circle = report.geometry
        self.assertEqual((line["kind"], len(line["points"]), line["points"][0]), ("line", 3, [40.5, -30.25]))
        self.assertEqual(circle["kind"], "area")

    def test_a_cancellation(self):
        report = read(modulator.uscg_notice(2_000_401, 7, 126, []))
        self.assertEqual((report.cancels, report.station), (True, "notice 7"))

    def test_another_version_is_named_and_left_unread(self):
        report = read(modulator.uscg_notice(2_000_401, 7, 47, [modulator.inland_circle(40.5, -30.25, 250)],
                                            version=1))
        self.assertEqual((report.family, report.station, report.fields, report.geometry),
                         (ais_messages.AREA, None, {"unexpected_version": 1}, []))


class LinkedTextTest(unittest.TestCase):
    def test_a_text_with_the_message_that_it_completes(self):
        report = read(modulator.linked_text(2_000_401, 7, "TEST LINKED TEXT"))
        self.assertEqual((report.application, report.fields, report.text),
                         ((367, 29), {"linkage_id": 7}, "TEST LINKED TEXT"))

    def test_a_test_message_is_left_unread(self):
        report = read(modulator.linked_text(2_000_401, 7, "TEST LINKED TEXT", version=0))
        self.assertEqual((report.fields, report.text), ({"unexpected_version": 0}, None))


class UscgEnvironmentalTest(unittest.TestCase):
    def test_the_reports_that_differ_from_imo_s(self):
        report = read(modulator.uscg_environmental(2_000_401, [
            modulator.uscg_site_location(3, 40.5, -30.25, altitude=-125, owner=12, timeout=6),
            modulator.station_id(3, "ZZ SITE THREE"),
            modulator.uscg_sensor_report(11, 3, speed=12, gust=20, direction=270, averaging=10, data=1,
                                         forecast_hour=18, forecast_minute=30, forecast_duration=60),
            modulator.uscg_sensor_report(9, 3, air_temperature=-35, temperature_data=1, precipitation=1,
                                         visibility=55, dew_point=150, pressure=214, pressure_trend=1),
            modulator.uscg_sensor_report(5, 4, north_1=-12, east_1=251, up_1=3, level_1=10, data=2)]))
        self.assertEqual((report.application, report.family, report.fields),
                         ((367, 33), ais_messages.WEATHER, {"sites": 2}))
        site, current = report.targets
        self.assertEqual((site.station, current.station), ("site 3", "site 4"))
        self.assertEqual(site.fields, {
            "utc": "day 24, 06:00", "latitude": 40.5, "longitude": -30.25, "sensor_altitude_metres": -12.5,
            "sensor_owner": "Marine exchange or port service", "data_timeout": "5 min", "name": "ZZ SITE THREE",
            "wind_speed_kt": 12, "wind_gust_kt": 20, "wind_from_deg": 270, "wind_averaging_min": 10,
            "wind_data": "Raw, real time", "wind_forecast_valid": "18:30", "wind_forecast_duration_min": 60,
            "air_temperature_c": -3.5, "air_temperature_data": "Raw, real time", "precipitation": "Snow",
            "visibility_nm": 5.5, "dew_point_c": -5.0, "pressure_hpa": 1013, "pressure_tendency": "Decreasing"})
        self.assertEqual(current.fields, {
            "utc": "day 24, 06:00", "current_north_kt": -1.2, "current_east_kt": 25.1, "current_up_kt": 0.3,
            "current_depth_metres": 10, "current_data": "Real time, quality controlled"})
        self.assertEqual(current.absent, ["current_2_north_kt", "current_2_east_kt", "current_2_up_kt",
                                          "current_2_depth_metres"])

    def test_the_horizontal_current_the_air_gap_and_the_dew_point_s_ends(self):
        report = read(modulator.uscg_environmental(2_000_401, [
            modulator.uscg_sensor_report(6, 5, bearing=45, distance_1=120, speed_1=15, direction_1=90, level_1=5),
            modulator.uscg_sensor_report(10, 6, air_draught=1520, air_gap=2210, trend=1, forecast=2190,
                                         forecast_day=24, forecast_hour=9, forecast_minute=0, data=3),
            modulator.uscg_sensor_report(9, 7, dew_point=702), modulator.uscg_sensor_report(9, 8, dew_point=703)]))
        current, gap, low, high = report.targets
        self.assertEqual(current.fields, {
            "utc": "day 24, 06:00", "current_bearing_deg": 45, "current_distance_metres": 120,
            "current_speed_kt": 1.5, "current_direction_deg": 90, "current_depth_metres": 5})
        self.assertEqual(gap.fields, {
            "utc": "day 24, 06:00", "air_draught_metres": 15.2, "air_gap_metres": 22.1, "air_gap_trend": "Rising",
            "air_gap_forecast_metres": 21.9, "air_gap_forecast_valid": "day 24, 09:00", "air_gap_data": "Predicted"})
        self.assertEqual((low.fields["dew_point_c"], high.fields["dew_point_c"], low.fields["precipitation"]),
                         (-20.0, 50.0, "None"))

    def test_a_site_location_of_another_version_is_named_and_left_unread(self):
        [site] = read(modulator.uscg_environmental(2_000_401, [
            modulator.uscg_site_location(7, 40.5, -30.25, version=2)])).targets
        self.assertEqual(site.fields, {"utc": "day 24, 06:00", "unexpected_version": 2})


class WaterwaysTest(unittest.TestCase):
    def test_a_place_by_its_linkage_id(self):
        report = read(modulator.waterway_place(2_000_401, 12, 0, 40.5, -30.25, "ZZ TEST LOCK"))
        self.assertEqual((report.application, report.family, report.station),
                         ((367, 35), ais_messages.SIGNAL, "waterway 12"))
        self.assertEqual(report.fields, {"waterway": "Lock", "latitude": 40.5, "longitude": -30.25,
                                         "name": "ZZ TEST LOCK"})

    def test_a_place_of_another_version_is_ignored(self):
        report = read(modulator.waterway_place(2_000_401, 12, 0, 40.5, -30.25, "ZZ TEST LOCK", version=1))
        self.assertEqual((report.station, report.fields), (None, {"waterway": "Lock", "unexpected_version": 1}))

    def test_the_vessels_at_a_lock(self):
        report = read(modulator.waterway_vessels(2_000_401, 12, 12, [
            (200_000_301, (24, 6, 30), 0, 2, 0, 6), (1_000_000_005, (24, 7, 0), 1, 0, 1, 0),
            (1_000_000_001, (0, 24, 60), 1, 0, 0, 9)]))
        self.assertEqual((report.station, report.fields), ("waterway 12", {
            "waterway": "Vessels awaiting lockage",
            "waterway_vessels": "200000301 up, in the lock, chamber 2, straight, day 24, 06:30; "
                                "vessel 5 down, at the check-in point, day 24, 07:00; "
                                "vessel without AIS up, at the check-in point, other"}))
        empty = read(modulator.waterway_vessels(2_000_401, 0, 0, [(0, (0, 24, 60), 0, 0, 0, 0)]))
        self.assertEqual((empty.station, empty.absent), (None, ["waterway_vessels"]))

    def test_a_vessel_s_name_for_its_number_to_the_journal_alone(self):
        report = read(modulator.waterway_vessel_name(2_000_401, 12, 0, 5, 0, "TEST VESSEL"))
        self.assertEqual((report.family, report.station, report.fields), (ais_messages.SIGNAL, None, {
            "waterway": "Lock", "waterway_vessel": 5, "vessel_descriptor": "Name", "vessel": "TEST VESSEL"}))


class LockStatusTest(unittest.TestCase):
    def test_every_field(self):
        report = read(modulator.lock_status(
            2_000_401, "ZZ01", "ZZT", linkage=12, hour=6, minute=30, status=2, stoppage=1, instructions=2,
            waiting_up=3, wait_up=45, waiting_down=14, wait_down=241, lockage=30, upper_pool=1825, upper_trend=-5,
            lower_pool=1504, lower_trend=126, air_temperature=-35, water_temperature=148, weather=5,
            stoppage_month=12, stoppage_day=24, stoppage_hour=8, stoppage_minute=0, return_month=12, return_day=25,
            return_hour=18, return_minute=0))
        self.assertEqual((report.application, report.family, report.station),
                         ((366, 19), ais_messages.SIGNAL, "lock ZZ01"))
        self.assertEqual(report.fields, {
            "name": "Lock ZZ01", "locode_place": "ZZT", "utc": "06:30", "lock_status": "Limited operation",
            "stoppage": "Weather", "locking_instructions": "Report to the lockmaster", "vessels_waiting_up": 3,
            "waiting_up_min": 45, "vessels_waiting_down": 14, "waiting_down_min": 241, "lockage_min": 30,
            "upper_pool_metres": 182.5, "upper_pool_change_metres": -0.5, "lower_pool_metres": 150.4,
            "lower_pool_change_metres": 12.6, "air_temperature_c": -3.5, "water_temperature_c": 4.8,
            "conditions": "Fog or haze", "stoppage_from_utc": "12-24 08:00", "full_operation_utc": "12-25 18:00"})

    def test_nothing_available_under_the_final_dac(self):
        report = read(modulator.lock_status(2_000_401, "ZZ01", "ZZT", dac=367))
        self.assertEqual((report.application, report.fields), ((367, 19), {"name": "Lock ZZ01", "locode_place": "ZZT"}))
        self.assertEqual(report.absent, [
            "utc", "lock_status", "stoppage", "locking_instructions", "vessels_waiting_up", "waiting_up_min",
            "vessels_waiting_down", "waiting_down_min", "lockage_min", "upper_pool_metres", "upper_pool_change_metres",
            "lower_pool_metres", "lower_pool_change_metres", "air_temperature_c", "water_temperature_c", "conditions",
            "stoppage_from_utc", "full_operation_utc"])

    def test_without_a_unit_or_of_another_version(self):
        self.assertIsNone(read(modulator.lock_status(2_000_401, "", "ZZT")).station)
        report = read(modulator.lock_status(2_000_401, "ZZ01", "ZZT", version=1))
        self.assertEqual((report.station, report.fields), (None, {"unexpected_version": 1}))


class IntendedRouteTest(unittest.TestCase):
    def test_a_route_drawn_as_a_line(self):
        report = read(modulator.intended_route(2_000_401, [(40.5, -30.25), (40.6, -30.1), (40.7, -30.0)]))
        self.assertEqual((report.application, report.family, report.station),
                         ((219, 1), ais_messages.ROUTE, "intended route"))
        self.assertEqual(report.fields, {"name": "Intended route", "waypoint_eta": "12-24 06:00", "duration_min": 120,
                                         "latitude": 40.5, "longitude": -30.25, "waypoints": 3})
        self.assertEqual(report.geometry, [{"kind": "line", "points": [[40.5, -30.25], [40.6, -30.1], [40.7, -30.0]]}])

    def test_no_waypoint_cancels_it(self):
        report = read(modulator.intended_route(2_000_401, []))
        self.assertEqual((report.cancels, report.station), (True, "intended route"))

    def test_waypoints_cut_short_place_nothing(self):
        report = read(modulator.intended_route(2_000_401, [(40.5, -30.25), (40.6, -30.1)])[:-64])
        self.assertEqual((report.station, report.geometry), (None, []))


class ScopeTest(unittest.TestCase):
    def test_the_applications_dispatch_every_regional_dac(self):
        self.assertEqual(ais_applications.REGIONAL_DACS, ais_regional.DACS)

    def test_an_addressed_message_s_content_is_never_read(self):
        for dac, fi in ((316, 1), (366, 2), (316, 32), (235, 10), (250, 10), (210, 0), (367, 22), (367, 29),
                        (367, 33), (367, 35), (366, 19), (219, 1)):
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
                             (modulator.seaway_version(2_000_401, 4, 0), 72),
                             (modulator.uscg_notice(2_000_401, 7, 47, []), 112),
                             (modulator.lock_status(2_000_401, "ZZ01", "ZZT"), 264),
                             (modulator.linked_text(2_000_401, 7, ""), 64)):
            report = read(bits[:length])
            self.assertEqual((report.family, report.fields, report.station, report.targets), (None, {}, None, []),
                             report.application)


if __name__ == "__main__":
    unittest.main()
