"""Tests for AIS's binary broadcasts' applications (radiolack.plugins.
ais_applications), read from the test modulator's messages, which it
writes from IMO SN.1/Circ.289's tables apart from the reader: the
extended static data (FI 24), the VTS targets (FI 17), the traffic
signals (FI 19), a ship's weather observation in both variants (FI 21)
the text description (FI 29), the area notice (FI 22), whose shapes the
tests measure by their own great-circle formulas, the route (FI 27) and
the environmental data (FI 26); and the international applications
without a broadcast table in the circular, read in message 8 alone: the
text (FI 0), SN/Circ.236's meteorological and hydrographic data (FI 11)
from gpsd's layout, the older VTS targets (FI 16) and the dangerous
cargo's raw codes (FI 25) from AIS-catcher's."""

from __future__ import annotations

import math
import unittest

from radiolack.plugins import ais_applications as applications
from radiolack.plugins import ais_messages, core
from tests import ais_modulator as modulator


def read(bits):
    return ais_messages.read(modulator.payload(bits))


class ExtendedStaticTest(unittest.TestCase):
    def test_every_field_in_its_units(self):
        report = read(modulator.extended_static(
            200_000_101, air_draught_cm=4_550, ports=("ZZAAA", "ZZBBB", ""), equipment=(1, 1, 2, 3),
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


class TextTelegramTest(unittest.TestCase):
    def test_its_text_after_its_sequence_number(self):
        report = read(modulator.text_telegram(2_000_103, "TEST BROADCAST TEXT", sequence=1_234, acknowledge=1))
        self.assertEqual((report.application, report.text, report.family, report.fields, report.station),
                         ((1, 0), "TEST BROADCAST TEXT", None, {}, None))

    def test_154_characters_at_most_and_none_without_its_header(self):
        self.assertEqual(read(modulator.text_telegram(2_000_103, "A" * 160)).text, "A" * 154)
        self.assertIsNone(read(modulator.text_telegram(2_000_103, "")[:66]).text)


class LegacyWeatherTest(unittest.TestCase):
    def test_every_measure_under_fi_31_s_keys_and_station(self):
        report = read(modulator.legacy_weather(
            2_000_103, -30.6, -120.3, wind_speed=23, wind_gust=30, wind_direction=240, wind_gust_direction=250,
            air_temperature=742, humidity=70, dew_point=290, pressure=213, pressure_tendency=1, visibility=52,
            water_level=104, water_level_trend=2, current_speed=12, current_direction=90, current_2_speed=8,
            current_2_direction=100, current_2_depth=10, current_3_speed=4, current_3_direction=110,
            current_3_depth=20, wave_height=15, wave_period=7, wave_direction=230, swell_height=21, swell_period=11,
            swell_direction=220, sea_state=4, water_temperature=285, precipitation=1, salinity=385, ice=0))
        self.assertEqual((report.application, report.family), ((1, 11), ais_messages.WEATHER))
        # The same station as an FI 31 message from the same place.
        self.assertEqual(report.station, read(modulator.weather(2_000_103, -30.6, -120.3)).station)
        self.assertEqual(report.fields, {
            "latitude": -30.6, "longitude": -120.3, "utc": "day 15, 14:30", "wind_speed_kt": 23,
            "wind_gust_kt": 30, "wind_from_deg": 240, "wind_gust_from_deg": 250, "air_temperature_c": 14.2,
            "relative_humidity_pct": 70, "dew_point_c": 9.0, "pressure_hpa": 1013, "pressure_tendency": "Decreasing",
            "visibility_nm": 5.2, "water_level_metres": 0.4, "water_level_trend": "Increasing",
            "current_speed_kt": 1.2, "current_direction_deg": 90, "current_2_speed_kt": 0.8,
            "current_2_direction_deg": 100, "current_2_depth_metres": 10, "current_3_speed_kt": 0.4,
            "current_3_direction_deg": 110, "current_3_depth_metres": 20, "wave_height_metres": 1.5,
            "wave_period_s": 7, "wave_direction_deg": 230, "swell_height_metres": 2.1, "swell_period_s": 11,
            "swell_direction_deg": 220, "sea_state": 4, "water_temperature_c": 18.5, "precipitation": "Rain",
            "salinity_ppt": 38.5, "ice": False})
        self.assertEqual(report.absent, [])

    def test_ends_of_ranges_and_nothing_available(self):
        lowest = read(modulator.legacy_weather(2_000_103, 0.0, 0.0, air_temperature=0, dew_point=0, pressure=0,
                                               water_level=0, water_temperature=0))
        self.assertEqual({key: lowest.fields[key] for key in ("air_temperature_c", "dew_point_c", "pressure_hpa",
                                                              "water_level_metres", "water_temperature_c")},
                         {"air_temperature_c": -60.0, "dew_point_c": -20.0, "pressure_hpa": 800,
                          "water_level_metres": -10.0, "water_temperature_c": -10.0})
        highest = read(modulator.legacy_weather(2_000_103, 0.0, 0.0, air_temperature=1200, pressure=400,
                                                water_level=400, salinity=500))
        self.assertEqual({key: highest.fields[key] for key in ("air_temperature_c", "pressure_hpa",
                                                               "water_level_metres", "salinity_ppt")},
                         {"air_temperature_c": 60.0, "pressure_hpa": 1200, "water_level_metres": 30.0,
                          "salinity_ppt": 50.0})
        beyond = read(modulator.legacy_weather(2_000_103, 0.0, 0.0, air_temperature=1201, pressure=401,
                                               water_level=401, visibility=251))
        self.assertEqual([key for key in ("air_temperature_c", "pressure_hpa", "water_level_metres", "visibility_nm")
                          if key in beyond.fields], [])
        nothing = read(modulator.legacy_weather(2_000_103, None, None, day=0, hour=24, minute=60))
        self.assertEqual((nothing.family, nothing.fields, nothing.station), (ais_messages.WEATHER, {}, None))
        self.assertEqual(len(nothing.absent), 32)


class OlderBroadcastsTest(unittest.TestCase):
    def test_fi_16_broadcast_s_targets_read_as_fi_17_s(self):
        targets = [(0, 200_000_201, 40.5, -30.25, 270, 15, 12), (2, "QTEST9", 40.6, -30.3, 360, 60, 255)]
        older = read(modulator.vts_targets(2_000_301, targets, fi=16))
        newer = read(modulator.vts_targets(2_000_301, targets))
        self.assertEqual((older.application, older.fields), ((1, 16), {"targets": 2}))
        self.assertEqual([(target.station, target.family, target.fields) for target in older.targets],
                         [(target.station, target.family, target.fields) for target in newer.targets])

    def test_fi_25_broadcast_s_raw_codes(self):
        report = read(modulator.dangerous_cargo(200_000_101, report=3, cargo_class=9, category=2, identifier=1_203,
                                                quantity=125))
        self.assertEqual((report.application, report.family, report.station), ((1, 25), None, None))
        self.assertEqual(report.fields, {"cargo_report_code": 3, "cargo_class_code": 9, "cargo_category_code": 2,
                                         "cargo_identifier_code": 1_203, "cargo_quantity": 12.5})
        unknown = read(modulator.dangerous_cargo(200_000_101, report=0, cargo_class=0, category=0, identifier=0,
                                                 quantity=0))
        self.assertEqual(unknown.absent, ["cargo_identifier_code", "cargo_quantity"])

    def test_an_addressed_message_s_content_is_never_read(self):
        # Message 6 with DAC 1 and FI 0, 11, 16, a ship's persons on board, and 25: nothing read.
        for fi in (0, 11, 16, 25):
            bits = (modulator.field_bits(6, 6) + modulator.field_bits(0, 2) + modulator.field_bits(200_000_016, 30)
                    + modulator.field_bits(0, 2) + modulator.field_bits(200_000_017, 30) + modulator.field_bits(0, 2)
                    + modulator.field_bits(1, 10) + modulator.field_bits(fi, 6) + modulator.field_bits(24, 13)
                    + modulator.text_bits("PRIVATE TEXT", 60))
            report = read(bits)
            self.assertEqual((report.fields, report.text, report.application, report.family, report.targets),
                             ({}, None, None, None, []), fi)


class CutShortTest(unittest.TestCase):
    def test_an_application_cut_short_gives_nothing_but_its_dac_and_fi(self):
        for bits in (modulator.extended_static(200_000_101, persons=3),
                     modulator.traffic_signal(2_000_302, "TEST SIGNAL", 41.2, -29.8),
                     modulator.ship_weather(200_000_101, "TEST GROUND", 42.0, -31.5),
                     modulator.legacy_weather(2_000_103, -30.6, -120.3, wind_speed=23),
                     modulator.dangerous_cargo(200_000_101, 3, 9, 2, 1_203, 125)[:88]):     # a byte short
            report = read(bits[:200])
            self.assertEqual((report.family, report.fields, report.station), (None, {}, None), report.application)


SEA = (40.5, -30.25)            # far out at sea


def distance_m(a, b):
    """The great-circle distance between two points, by the haversine,
    on the Earth's mean radius."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6_371_008.8 * math.asin(math.sqrt(h))


def bearing_deg(a, b):
    """The initial bearing from one point to another, in degrees."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    y = math.sin(lon2 - lon1) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(lon2 - lon1)
    return math.degrees(math.atan2(y, x)) % 360


class GeometryCase(unittest.TestCase):
    def read(self, bits):
        """The report, its geometry checked within the plugins' core's bounds."""
        report = read(bits)
        core.check_geometry(report.geometry)
        return report

    def assertNear(self, value, expected, within):
        self.assertLessEqual(abs(value - expected), within, (value, expected))

    def assertBearing(self, value, expected):
        self.assertLessEqual(abs((value - expected + 180) % 360 - 180), 0.1, (value, expected))


class AreaNoticeTest(GeometryCase):
    def test_a_circle_with_its_notice_start_duration_and_text(self):
        report = self.read(modulator.area_notice(2_000_401, 7, 10, [
            modulator.circle(*SEA, 50, scale=2), modulator.associated_text("TEST DIVING"),
            modulator.associated_text("AREA")]))
        self.assertEqual((report.application, report.family, report.station, report.cancels),
                         ((1, 22), ais_messages.AREA, "notice 7", False))
        self.assertEqual(report.fields, {"name": "Caution: divers down", "start_utc": "12-24 06:00",
                                         "duration_min": 120, "text": "TEST DIVING AREA", "latitude": 40.5,
                                         "longitude": -30.25})
        self.assertEqual(report.text, "TEST DIVING AREA")
        [circle] = report.geometry
        self.assertEqual((circle["kind"], len(circle["points"])), ("area", applications.CIRCLE_POINTS))
        for point in circle["points"]:
            self.assertNear(distance_m(SEA, point), 5_000, 1)
        self.assertBearing(bearing_deg(SEA, circle["points"][9]), 90)

    def test_a_rotated_rectangle_and_one_flat_as_a_line(self):
        report = self.read(modulator.area_notice(2_000_401, 8, 35, [
            modulator.rectangle(*SEA, east=20, north=10, orientation=30, scale=2),
            modulator.rectangle(41.0, -30.0, east=0, north=40, scale=1)]))
        rectangle, line = report.geometry
        south_west, south_east, north_east, north_west = rectangle["points"]
        self.assertEqual((rectangle["kind"], south_west), ("area", list(SEA)))
        self.assertNear(distance_m(south_west, south_east), 2_000, 1)
        self.assertNear(distance_m(south_east, north_east), 1_000, 1)
        self.assertNear(distance_m(south_west, north_west), 1_000, 1)
        self.assertBearing(bearing_deg(south_west, south_east), 120)
        self.assertBearing(bearing_deg(south_west, north_west), 30)
        self.assertEqual((line["kind"], len(line["points"])), ("line", 2))
        self.assertNear(distance_m(*line["points"]), 400, 1)
        self.assertEqual(report.fields["name"], "Restricted: entry prohibited")

    def test_a_sector_from_its_left_boundary_clockwise(self):
        report = self.read(modulator.area_notice(2_000_401, 9, 2, [
            modulator.sector(*SEA, radius=30, left=350, right=20, scale=2)]))
        [sector] = report.geometry
        centre, *arc = sector["points"]
        self.assertEqual((sector["kind"], centre, len(arc)), ("area", list(SEA), 4))
        for point, expected in zip(arc, (350, 0, 10, 20), strict=True):
            self.assertNear(distance_m(SEA, point), 3_000, 1)
            self.assertBearing(bearing_deg(SEA, point), expected)

    def test_a_polyline_from_its_point_0_goes_on_in_the_next_sub_area(self):
        report = self.read(modulator.area_notice(2_000_401, 10, 120, [
            modulator.circle(*SEA, 0), modulator.chain([(180, 50), (90, 50)], scale=2),
            modulator.chain([(0, 50)], scale=2)]))
        [line] = report.geometry
        points = line["points"]
        self.assertEqual((line["kind"], len(points), points[0]), ("line", 4, list(SEA)))
        for start, end, bearing in zip(points[:-1], points[1:], (90, 45, 0), strict=True):
            self.assertNear(distance_m(start, end), 5_000, 1)
            self.assertBearing(bearing_deg(start, end), bearing)
        self.assertEqual(report.fields["name"], "Route: recommended")

    def test_a_polygon_closes_on_its_point_0(self):
        report = self.read(modulator.area_notice(2_000_401, 11, 24, [
            modulator.circle(*SEA, 0), modulator.chain([(0, 50), (240, 50)], polygon=True, scale=2)]))
        [polygon] = report.geometry
        self.assertEqual((polygon["kind"], len(polygon["points"]), polygon["points"][0]), ("area", 3, list(SEA)))

    def test_sub_areas_that_the_circular_does_not_allow_there_are_left_out(self):
        # A polyline without its point 0, a reserved shape, a polyline after a text that follows a point, a place
        # beyond the Earth and a reserved rotation: the circle alone stays.
        report = self.read(modulator.area_notice(2_000_401, 12, 8, [
            modulator.chain([(0, 50)]), modulator.chain([(0, 50)], shape=6), modulator.circle(*SEA, 0),
            modulator.associated_text("TEST"), modulator.chain([(0, 50)]), modulator.circle(None, None, 20),
            modulator.rectangle(*SEA, 10, 10, orientation=400), modulator.circle(41.0, -30.0, 20)]))
        [circle] = report.geometry
        self.assertNear(distance_m((41.0, -30.0), circle["points"][0]), 20, 1)
        self.assertEqual((report.station, report.fields["latitude"]), ("notice 12", 40.5))

    def test_a_notice_without_a_linkage_id_is_told_by_its_first_place(self):
        report = self.read(modulator.area_notice(2_000_401, 0, 8, [modulator.circle(*SEA, 10)]))
        self.assertEqual(report.station, "notice 40.50000 -30.25000")

    def test_a_point_alone_places_the_notice_without_a_shape(self):
        report = self.read(modulator.area_notice(2_000_401, 13, 99, [modulator.circle(*SEA, 0)]))
        self.assertEqual((report.geometry, report.absent, report.fields["latitude"]), ([], ["geometry"], 40.5))

    def test_a_cancellation_names_the_notice(self):
        for notice, duration in ((126, 120), (8, 0)):
            report = self.read(modulator.area_notice(2_000_401, 7, notice, [modulator.circle(*SEA, 10)],
                                                     duration=duration))
            self.assertEqual((report.cancels, report.station, report.fields, report.geometry),
                             (True, "notice 7", {}, []))
        self.assertEqual(self.read(modulator.area_notice(2_000_401, 0, 126, [])).station, None)

    def test_a_notice_cut_short_or_placing_nothing_gives_its_line_alone(self):
        for bits in (modulator.area_notice(2_000_401, 7, 8, []),
                     modulator.area_notice(2_000_401, 7, 8, [modulator.circle(None, None, 10)]),
                     modulator.area_notice(2_000_401, 7, 8, [modulator.circle(*SEA, 10)])[:150]):
            report = self.read(bits)
            self.assertEqual((report.family, report.station, report.geometry), (ais_messages.AREA, None, []))

    def test_ten_sub_areas_at_most(self):
        report = self.read(modulator.area_notice(2_000_401, 7, 8, [
            modulator.circle(40.0 + index / 10, -30.0, 10, scale=1) for index in range(11)]))
        self.assertEqual(len(report.geometry), applications.SUBAREAS_MAX)

    def test_a_circle_across_the_antimeridian_keeps_its_longitudes_within_their_range(self):
        report = self.read(modulator.area_notice(2_000_401, 7, 27, [modulator.circle(-40.0, 179.98, 50, scale=2)]))
        longitudes = [point[1] for point in report.geometry[0]["points"]]
        self.assertTrue(any(longitude > 179.98 for longitude in longitudes))
        self.assertTrue(any(longitude < -179.9 for longitude in longitudes))
        for point in report.geometry[0]["points"]:
            self.assertNear(distance_m((-40.0, 179.98), point), 5_000, 1)


class RouteTest(GeometryCase):
    WAYPOINTS = [SEA, (40.6, -30.1), (40.8, -30.0)]

    def test_its_waypoints_as_a_line(self):
        report = self.read(modulator.route(2_000_402, 9, self.WAYPOINTS))
        self.assertEqual((report.application, report.family, report.station, report.cancels),
                         ((1, 27), ais_messages.ROUTE, "route 9", False))
        self.assertEqual(report.fields, {"name": "Recommended route", "sender_class": "Authority",
                                         "start_utc": "12-24 06:00", "duration_min": 600, "latitude": 40.5,
                                         "longitude": -30.25, "waypoints": 3})
        self.assertEqual(report.geometry, [{"kind": "line", "points": [list(point) for point in self.WAYPOINTS]}])

    def test_a_waypoint_not_available_is_left_out(self):
        report = self.read(modulator.route(2_000_402, 9, [(None, None), *self.WAYPOINTS[1:]], kind=5, sender=0))
        self.assertEqual((report.fields["waypoints"], report.fields["latitude"], report.fields["name"],
                          report.fields["sender_class"]), (2, 40.6, "Ship route plan", "Ship"))

    def test_one_waypoint_places_the_route_without_a_line(self):
        report = self.read(modulator.route(2_000_402, 0, [SEA]))
        self.assertEqual((report.station, report.geometry, report.absent), ("route", [], ["geometry"]))

    def test_a_cancellation_names_the_route(self):
        report = self.read(modulator.route(2_000_402, 9, [], kind=31, duration=0, month=0, day=0, hour=24,
                                           minute=60))
        self.assertEqual((report.cancels, report.station, report.fields), (True, "route 9", {}))

    def test_a_route_without_its_waypoints_gives_its_line_alone(self):
        # None announced, more than sixteen, or more than the message holds.
        for bits in (modulator.route(2_000_402, 9, []), modulator.route(2_000_402, 9, [SEA] * 17),
                     modulator.route(2_000_402, 9, self.WAYPOINTS, count=4),
                     modulator.route(2_000_402, 9, [(None, None)])):
            report = self.read(bits)
            self.assertEqual((report.family, report.station, report.geometry), (ais_messages.ROUTE, None, []))


class EnvironmentalTest(unittest.TestCase):
    def test_each_site_s_reports_join_its_own_report(self):
        report = read(modulator.environmental(2_000_403, [
            modulator.site_location(3, *SEA, altitude=125, owner=4, timeout=2),
            modulator.station_id(3, "TEST GAUGE"),
            modulator.sensor_report(2, 3, speed=18, gust=25, direction=240, gust_direction=250, data=2,
                                    forecast_speed=121, forecast_day=24, forecast_hour=9, forecast_minute=0,
                                    forecast_duration=180),
            modulator.sensor_report(3, 3, level=-152, trend=1, datum=6, data=1),
            modulator.sensor_report(9, 4, air_temperature=-35, temperature_data=2, precipitation=1, visibility=241,
                                    dew_point=-80, pressure=0, pressure_trend=1, salinity=501)]))
        self.assertEqual((report.application, report.family, report.station, report.fields["sites"]),
                         ((1, 26), ais_messages.WEATHER, None, 2))
        gauge, weather = report.targets
        self.assertEqual((gauge.station, weather.station, gauge.family, gauge.mmsi), ("site 3", "site 4",
                                                                                      ais_messages.WEATHER, 2_000_403))
        self.assertEqual({key: gauge.fields.get(key) for key in (
            "latitude", "longitude", "sensor_altitude_metres", "sensor_owner", "data_timeout", "name", "utc",
            "wind_speed_kt", "wind_gust_kt", "wind_from_deg", "wind_gust_from_deg", "wind_data",
            "wind_forecast_speed_kt", "wind_forecast_valid", "wind_forecast_duration_min", "water_level_type",
            "water_level_metres", "water_level_trend", "vertical_datum", "water_level_data")}, {
            "latitude": 40.5, "longitude": -30.25, "sensor_altitude_metres": 12.5,
            "sensor_owner": "Meteorological service", "data_timeout": "1 h", "name": "TEST GAUGE",
            "utc": "day 24, 06:00", "wind_speed_kt": 18, "wind_gust_kt": 25, "wind_from_deg": 240,
            "wind_gust_from_deg": 250, "wind_data": "Real time, quality controlled", "wind_forecast_speed_kt": 121,
            "wind_forecast_valid": "day 24, 09:00", "wind_forecast_duration_min": 180,
            "water_level_type": "Relative to datum", "water_level_metres": -1.52, "water_level_trend": "Decreasing",
            "vertical_datum": "MSL", "water_level_data": "Raw, real time"})
        self.assertIn("wind_forecast_gust_kt", gauge.absent)
        self.assertEqual({key: weather.fields.get(key) for key in (
            "air_temperature_c", "air_temperature_data", "precipitation", "visibility_nm", "dew_point_c",
            "pressure_hpa", "pressure_tendency", "salinity_ppt")}, {
            "air_temperature_c": -3.5, "air_temperature_data": "Real time, quality controlled",
            "precipitation": "Snow", "visibility_nm": 24.1, "dew_point_c": -8.0, "pressure_hpa": 800,
            "pressure_tendency": "Decreasing", "salinity_ppt": 50.1})
        self.assertIn("dew_point_data", weather.absent)

    def site(self, *reports):
        [target] = read(modulator.environmental(2_000_403, list(reports))).targets
        return target

    def test_currents(self):
        flat = self.site(modulator.sensor_report(4, 5, speed_1=246, direction_1=90, level_1=361, speed_2=12,
                                                 data=1))
        self.assertEqual({key: flat.fields.get(key) for key in (
            "current_speed_kt", "current_direction_deg", "current_depth_metres", "current_2_speed_kt",
            "current_data")}, {"current_speed_kt": 24.6, "current_direction_deg": 90, "current_depth_metres": 361,
                               "current_2_speed_kt": 1.2, "current_data": "Raw, real time"})
        self.assertIn("current_3_speed_kt", flat.absent)
        solid = self.site(modulator.sensor_report(5, 5, north_1=10, east_1=20, up_1=3, level_1=15))
        self.assertEqual({key: solid.fields.get(key) for key in (
            "current_north_kt", "current_east_kt", "current_up_kt", "current_depth_metres")},
            {"current_north_kt": 1.0, "current_east_kt": 2.0, "current_up_kt": 0.3, "current_depth_metres": 15})
        deep = self.site(modulator.sensor_report(5, 5, north_1=10, level_1=361, level_2=362))
        self.assertEqual(deep.fields["current_depth_metres"], 361)       # 361 m or deeper, as in the 2D current
        self.assertIn("current_2_depth_metres", deep.absent)
        away = self.site(modulator.sensor_report(6, 5, bearing_1=45, distance_1=121, speed_1=8, direction_1=180,
                                                 level_1=2, bearing_2=361))
        self.assertEqual({key: away.fields.get(key) for key in (
            "current_bearing_deg", "current_distance_metres", "current_speed_kt", "current_direction_deg",
            "current_depth_metres")}, {"current_bearing_deg": 45, "current_distance_metres": 121,
                                       "current_speed_kt": 0.8, "current_direction_deg": 180,
                                       "current_depth_metres": 2})
        self.assertIn("current_2_bearing_deg", away.absent)

    def test_sea_state_salinity_and_air_gap(self):
        sea = self.site(modulator.sensor_report(7, 6, swell_height=25, swell_period=9, swell_direction=270,
                                                sea_state=4, water_temperature=285, temperature_depth=121,
                                                wave_height=12, wave_period=5, wave_direction=260, wave_data=3,
                                                salinity=380))
        self.assertEqual({key: sea.fields.get(key) for key in (
            "swell_height_metres", "swell_period_s", "swell_direction_deg", "sea_state", "water_temperature_c",
            "water_temperature_depth_metres", "wave_height_metres", "wave_period_s", "wave_direction_deg",
            "wave_data", "salinity_ppt")}, {
            "swell_height_metres": 2.5, "swell_period_s": 9, "swell_direction_deg": 270, "sea_state": 4,
            "water_temperature_c": 18.5, "water_temperature_depth_metres": 12.1, "wave_height_metres": 1.2,
            "wave_period_s": 5, "wave_direction_deg": 260, "wave_data": "Predicted", "salinity_ppt": 38.0})
        salt = self.site(modulator.sensor_report(8, 6, water_temperature=0, conductivity=701, pressure=60_001,
                                                 salinity=350, salinity_type=1, data=5))
        self.assertEqual({key: salt.fields.get(key) for key in (
            "water_temperature_c", "conductivity_sm", "water_pressure_dbar", "salinity_ppt", "salinity_type",
            "salinity_data")}, {"water_temperature_c": -10.0, "conductivity_sm": 7.01, "water_pressure_dbar": 6000.1,
                                "salinity_ppt": 35.0, "salinity_type": "Calculated (PSS-78)",
                                "salinity_data": "Nowcast"})
        gap = self.site(modulator.sensor_report(10, 6, air_draught=4_550, air_gap=8_191, trend=2, forecast=1_200,
                                                forecast_day=25, forecast_hour=0, forecast_minute=30))
        self.assertEqual({key: gap.fields.get(key) for key in (
            "air_draught_metres", "air_gap_metres", "air_gap_trend", "air_gap_forecast_metres",
            "air_gap_forecast_valid")}, {"air_draught_metres": 45.5, "air_gap_metres": 81.91,
                                         "air_gap_trend": "Falling", "air_gap_forecast_metres": 12.0,
                                         "air_gap_forecast_valid": "day 25, 00:30"})

    def test_nothing_available_is_named_absent(self):
        site = self.site(modulator.sensor_report(9, 7, day=0, hour=24, minute=60))
        self.assertEqual(site.fields, {"precipitation": "Other"})
        self.assertIn("utc", site.absent)
        self.assertIn("pressure_hpa", site.absent)

    def test_a_reserved_report_and_a_message_cut_short_give_no_site(self):
        report = read(modulator.environmental(2_000_403, [modulator.sensor_report(12, 5, body=[0] * 85)]))
        self.assertEqual((report.targets, report.fields), ([], {"sites": 0}))
        report = read(modulator.environmental(2_000_403, [modulator.station_id(3, "TEST")])[:150])
        self.assertEqual(report.targets, [])

    def test_eight_reports_at_most(self):
        report = read(modulator.environmental(2_000_403, [modulator.station_id(site, "TEST") for site in range(9)]))
        self.assertEqual(len(report.targets), applications.SENSOR_REPORTS_MAX)


if __name__ == "__main__":
    unittest.main()
