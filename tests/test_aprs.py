"""Tests for APRS, the second plugin (radiolack/plugins/aprs.py): every
format it reads, on information fields that the test modulator writes from
the specification (tests/afsk_modulator.py), the examples of the APRS
Protocol Reference, what it keeps as text, and the decoder from audio and
from a channel, with fictitious stations far out at sea."""

from __future__ import annotations

import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from radiolack import recordings, transmit
from radiolack.plugins import aprs, ax25
from radiolack.plugins.core import Block, ChannelInput, Output, _Channel
from radiolack.server import WEB_DIR
from tests import afsk_modulator as modulator

DELTA = 1e-5        # degrees: a hundredth of a minute is 1.7e-4
BUOY = "\\N"        # the buoy's symbol: a backslash, kept out of the f-strings for Python 3.11


def packet(information: bytes | str, source: str = "QX0AA-9", destination: str = "APRS",
           path: tuple[str, ...] = ()) -> ax25.Packet:
    """A packet as the AX.25 decoder returns it, from the modulator's frame."""
    if isinstance(information, str):
        information = information.encode("latin-1")
    frame = modulator.frame(destination, source, information, path)
    parsed = ax25.parse(frame[:-2])
    assert parsed is not None
    return parsed


# TNC2 as APRS-IS and APRS's programs read it: SOURCE>DESTINATION, the path,
# a digipeater that repeated marked by an asterisk, then the information's
# bytes as they came.
_CALL = rb"[A-Z0-9]{1,6}(?:-(?:1[0-5]|[1-9]))?"
_TNC2 = re.compile(rb"(?P<source>" + _CALL + rb")>(?P<destination>" + _CALL + rb")(?P<path>(?:," + _CALL
                   + rb"\*?)*):(?P<information>[^\r\n]*)", re.DOTALL)


def tnc2_line(line: bytes) -> tuple[str, str, list[str], bytes]:
    """A TNC2 line read: its source, destination, path and information."""
    match = _TNC2.fullmatch(line)
    if match is None:
        raise AssertionError(f"not a TNC2 line: {line!r}")
    path = [hop.decode("ascii") for hop in match["path"].split(b",")[1:]]
    return (match["source"].decode("ascii"), match["destination"].decode("ascii"), path, match["information"])


def read(information: bytes | str, **options) -> aprs.Report:
    return aprs.read(packet(information, **options))


class PositionTest(unittest.TestCase):
    def test_uncompressed_positions_at_sea(self) -> None:
        for latitude, longitude in ((-30.25, -120.5), (-55.123, -170.987), (12.0, -150.25), (-0.5, 179.99)):
            for kind in "!=":
                with self.subTest(latitude=latitude, longitude=longitude, kind=kind):
                    report = read(f"{kind}{modulator.uncompressed(latitude, longitude, '/>')}")
                    self.assertAlmostEqual(report.fields["latitude"], latitude, delta=1e-4)
                    self.assertAlmostEqual(report.fields["longitude"], longitude, delta=1e-4)
                    self.assertEqual((report.fields["symbol"], report.fields["shape"]), ("Car", "vehicle"))
                    self.assertTrue(report.says.startswith("Position "))

    def test_the_specification_s_examples(self) -> None:
        report = read("!4903.50N/07201.75W-Test /A=001234")
        self.assertAlmostEqual(report.fields["latitude"], 49 + 3.5 / 60, delta=DELTA)
        self.assertAlmostEqual(report.fields["longitude"], -(72 + 1.75 / 60), delta=DELTA)
        self.assertEqual(report.fields["altitude_m"], round(1234 * 0.3048))
        self.assertEqual((report.fields["symbol"], report.fields["comment"]), ("House", "Test"))
        timed = read("@092345z4903.50N/07201.75W>088/036")
        self.assertEqual((timed.fields["course_deg"], timed.fields["speed_km_h"]), (88, round(36 * 1.852, 1)))
        self.assertAlmostEqual(read("/092345z4903.50N/07201.75W>").fields["latitude"], 49 + 3.5 / 60, delta=DELTA)

    def test_ambiguity_takes_the_box_s_centre(self) -> None:
        for ambiguity, box_minutes in ((1, 0.1), (2, 1.0), (3, 10.0), (4, 60.0)):
            with self.subTest(ambiguity=ambiguity):
                fields = read(f"!{modulator.uncompressed(-30.0, -120.0, '/-', ambiguity)}").fields
                self.assertAlmostEqual(fields["latitude"], -(30 + box_minutes / 2 / 60), delta=DELTA)
                self.assertAlmostEqual(fields["longitude"], -(120 + box_minutes / 2 / 60), delta=DELTA)

    def test_the_dao_extension_adds_digits(self) -> None:
        human = read("!3015.00S/12030.00W>Comment!W37!").fields
        self.assertAlmostEqual(human["latitude"], -(30 + 15.003 / 60), delta=1e-7)
        self.assertAlmostEqual(human["longitude"], -(120 + 30.007 / 60), delta=1e-7)
        self.assertEqual(human["comment"], "Comment")
        base = read("!3015.00S/12030.00W>!wA(!").fields     # 'A' and '(' are 32 and 7 in base 91
        self.assertAlmostEqual(base["latitude"], -(30 + (15 + 32 / 91 * 0.01) / 60), delta=1e-7)
        self.assertAlmostEqual(base["longitude"], -(120 + (30 + 7 / 91 * 0.01) / 60), delta=1e-7)
        self.assertNotIn("comment", base)
        # Datum without added precision.
        self.assertAlmostEqual(read("!3015.00S/12030.00W>!W  !").fields["latitude"], -(30 + 15 / 60), delta=DELTA)
        # A DAO whose digits are neither digits nor base 91 adds nothing, the position kept.
        for dao in ("!w\x7f\x7f!", "!w  !", "!wA\x80!"):
            with self.subTest(dao=dao):
                fields = read(f"!3015.00S/12030.00W>{dao}").fields
                self.assertAlmostEqual(fields["latitude"], -(30 + 15 / 60), delta=DELTA)
                self.assertAlmostEqual(fields["longitude"], -(120 + 30 / 60), delta=DELTA)

    def test_minutes_beyond_59_are_unreadable(self) -> None:
        for text in ("!3060.00S/12030.00W>", "!3015.00S/12060.00W>", "!3099.99S/12030.00W>"):
            with self.subTest(text=text), self.assertRaises(aprs.Unreadable):
                read(text)
        fields = read("!3059.99S/12059.99W>").fields
        self.assertAlmostEqual(fields["latitude"], -(30 + 59.99 / 60), delta=DELTA)

    def test_compressed_positions(self) -> None:
        for latitude, longitude in ((-30.25, -120.5), (49.5, -72.75), (-89.9, 179.9)):
            with self.subTest(latitude=latitude, longitude=longitude):
                fields = read(f"!{modulator.compressed(latitude, longitude, '/>')}").fields
                self.assertAlmostEqual(fields["latitude"], latitude, delta=1e-5)
                self.assertAlmostEqual(fields["longitude"], longitude, delta=1e-5)
                self.assertNotIn("speed_km_h", fields)
        moving = read(f"={modulator.compressed(-30.0, -120.0, '/>', course_deg=88, speed_kt=36.2)}").fields
        self.assertEqual(moving["course_deg"], 88)
        self.assertAlmostEqual(moving["speed_km_h"], 36.2 * 1.852, delta=1.5)       # 8% steps
        high = read(f"!{modulator.compressed(-30.0, -120.0, '/O', altitude_ft=10_000)}").fields
        self.assertAlmostEqual(high["altitude_m"], 3048, delta=7)
        self.assertEqual(high["shape"], "balloon")
        # The specification's examples: a car at 49.5 N 72.75 W, 36.2 kt, 88 degrees.
        example = read("=/5L!!<*e7>7P[").fields
        self.assertAlmostEqual(example["latitude"], 49.5, delta=DELTA)
        self.assertAlmostEqual(example["longitude"], -72.75, delta=DELTA)
        self.assertEqual(example["course_deg"], 88)
        self.assertAlmostEqual(read("=/5L!!<*e7OS]S").fields["altitude_m"], 10004 * 0.3048, delta=3)

    def test_mic_e_from_its_formulas(self) -> None:
        cases = [(-31.5, -121.25), (-12.75, -5.5), (-45.0, -105.33), (33.43, -12.13), (-20.0, 150.0), (-10.0, 99.5)]
        for latitude, longitude in cases:
            for speed, course in ((0, 0), (42, 270), (199, 359), (5, 360)):
                with self.subTest(latitude=latitude, longitude=longitude, speed=speed, course=course):
                    destination, information = modulator.mic_e(latitude, longitude, speed, course, "/>")
                    fields = read(information, destination=destination).fields
                    self.assertAlmostEqual(fields["latitude"], latitude, delta=1e-4)
                    self.assertAlmostEqual(fields["longitude"], longitude, delta=1e-4)
                    self.assertEqual(fields["speed_km_h"], round(speed * 1.852, 1))
                    self.assertEqual(fields.get("course_deg"), None if course == 0 else course % 360)

    def test_mic_e_s_messages(self) -> None:
        for name, value in modulator.MIC_E_MESSAGES.items():
            with self.subTest(name=name):
                destination, information = modulator.mic_e(-30.0, -120.0, 10, 90, message=value)
                report = read(information, destination=destination)
                self.assertEqual(report.fields["mic_e"], name)
                self.assertTrue(report.says.endswith(f"· {name}"))
        for value in range(1, 8):
            with self.subTest(custom=value):
                destination, information = modulator.mic_e(-30.0, -120.0, 10, 90, message=value, custom=True)
                self.assertEqual(read(information, destination=destination).fields["mic_e"], f"Custom-{7 - value}")

    def test_mic_e_s_specification_example(self) -> None:
        report = read('`(_fn"Oj/', destination="S32U6T")
        self.assertAlmostEqual(report.fields["latitude"], 33 + 25.64 / 60, delta=DELTA)
        self.assertAlmostEqual(report.fields["longitude"], -(12 + 7.74 / 60), delta=DELTA)
        self.assertEqual((report.fields["speed_km_h"], report.fields["course_deg"]), (round(20 * 1.852, 1), 251))
        self.assertEqual((report.fields["symbol"], report.fields["mic_e"]), ("Jeep", "Returning"))

    def test_mic_e_s_altitude_and_radio_types(self) -> None:
        for status, comment in ((">Mobile=", "Mobile"), ("]On the road=", "On the road"), ("`Hiking_(", "Hiking"),
                                ("'Tracker|3", "Tracker"), (" Plain", "Plain")):
            with self.subTest(status=status):
                destination, information = modulator.mic_e(-30.0, -120.0, 10, 90, status=status)
                self.assertEqual(read(information, destination=destination).fields["comment"], comment)
        destination, information = modulator.mic_e(-30.0, -120.0, 10, 90, altitude_m=1234, status="Up")
        fields = read(information, destination=destination).fields
        self.assertEqual((fields["altitude_m"], fields["comment"]), (1234, "Up"))

    def test_mic_e_s_ambiguity(self) -> None:
        destination, information = modulator.mic_e(-30.0, -120.0, 10, 90, ambiguity=2)
        self.assertEqual(destination[-2:], "ZZ")        # the longitude's offset and west, the latitude's last two digits
        fields = read(information, destination=destination).fields
        self.assertAlmostEqual(fields["latitude"], -(30 + 0.5 / 60), delta=DELTA)
        self.assertAlmostEqual(fields["longitude"], -(120 + 0.5 / 60), delta=DELTA)

    def test_course_and_speed_and_the_rest_of_the_comment(self) -> None:
        fields = read("!3015.00S/12030.00W>045/020PHG2360 Rolling /A=000328 on").fields
        self.assertEqual((fields["course_deg"], fields["speed_km_h"]), (45, round(20 * 1.852, 1)))
        self.assertEqual(fields["altitude_m"], round(328 * 0.3048))
        self.assertEqual(fields["comment"], "PHG2360 Rolling  on")
        self.assertEqual(read("!3015.00S/12030.00W>/A=-00012").fields["altitude_m"], round(-12 * 0.3048))

    def test_symbols_and_overlays(self) -> None:
        self.assertEqual(aprs.symbol("/", "_"), ("Weather station", "weather"))
        self.assertEqual(aprs.symbol("\\", "#"), ("Digipeater", "digipeater"))
        self.assertEqual(aprs.symbol("R", "#"), ("Digipeater (R)", "digipeater"))
        self.assertEqual(aprs.symbol("/", "~"), ("Symbol /~", "point"))
        self.assertEqual(aprs.symbol("/", "\n"), ("Symbol /0x0A", "point"))        # on one line, whatever came
        self.assertEqual(aprs.symbol("\xff", " "), ("Symbol 0xFF0x20", "point"))
        self.assertEqual({shape for _, shape in aprs.SYMBOLS.values()}, set(aprs.SHAPES))
        # Every shape is one that the interface draws (shapes.js).
        drawn = set(re.findall(r"^  (\w+): \{ path", (WEB_DIR / "shapes.js").read_text(encoding="utf-8"), re.M))
        self.assertLessEqual(set(aprs.SHAPES), drawn)
        self.assertEqual(aprs.symbol("/", "X"), ("Helicopter", "rotorcraft"))
        # A compressed position's overlay digits are a to j.
        self.assertEqual(read(f"!{modulator.compressed(-30.0, -120.0, 'c#')}").fields["symbol"], "Digipeater (2)")


class ObjectTest(unittest.TestCase):
    def test_objects_and_items_and_their_kill(self) -> None:
        live = read(f";BUOY 1   *010000z{modulator.uncompressed(-30.5, -120.0, BUOY)}Drifting")
        self.assertEqual((live.key, live.killed), ("*BUOY 1", False))
        self.assertEqual((live.fields["name"], live.fields["kind"], live.fields["symbol"], live.fields["comment"]),
                         ("BUOY 1", "object", "Buoy", "Drifting"))
        # The map outlines an object's shape, and an item's.
        self.assertEqual((live.fields["shape"], live.fields["outlined"]), ("point", True))
        self.assertAlmostEqual(live.fields["latitude"], -30.5, delta=DELTA)
        killed = read(f";BUOY 1   _010000z{modulator.uncompressed(-30.5, -120.0, BUOY)}")
        self.assertEqual((killed.key, killed.killed, killed.says), ("*BUOY 1", True, "Object BUOY 1 killed"))
        item = read(f")AID 2!{modulator.uncompressed(-31.0, -121.0, '/A')}")
        self.assertEqual((item.key, item.fields["kind"], item.fields["name"], item.fields["outlined"]),
                         ("*AID 2", "item", "AID 2", True))
        self.assertEqual(read(f")AID 2_{modulator.uncompressed(-31.0, -121.0, '/A')}").killed, True)
        compressed = read(f";BALLOON  *010000h{modulator.compressed(-30.0, -120.0, '/O', altitude_ft=30000)}")
        self.assertAlmostEqual(compressed.fields["altitude_m"], 9144, delta=20)


class MessageTest(unittest.TestCase):
    def test_messages_acknowledgements_and_bulletins(self) -> None:
        for information, says in ((":QX0AB    :Hello there{12", "Message to QX0AB: Hello there (number 12)"),
                                  (":QX0AB-7  :No number", "Message to QX0AB-7: No number"),
                                  (":QX0AB    :ack12", "Acknowledgement to QX0AB of 12"),
                                  (":QX0AB    :rej12", "Rejection to QX0AB of 12"),
                                  (":QX0AB    :Reply{MM}AA", "Message to QX0AB: Reply (number MM}AA)"),
                                  (":BLN3     :Net at nine", "Bulletin 3: Net at nine"),
                                  (":BLN4WX   :Gale warning", "Bulletin 4 to WX: Gale warning"),
                                  (":BLNQ     :Digipeater off", "Announcement Q: Digipeater off")):
            with self.subTest(information=information):
                report = read(information)
                self.assertEqual((report.says, report.fields, report.key), (says, {}, None))
                # A station may answer a message alone, not an acknowledgement, a rejection or a bulletin.
                self.assertEqual(report.reply, says.startswith("Message"))
        self.assertFalse(read(":QX0AB    :PARM.Battery").reply)

    def test_status(self) -> None:
        self.assertEqual(read(">Net tonight").fields, {"status": "Net tonight"})
        self.assertEqual(read(">092345zOn the air").fields, {"status": "On the air"})


class WeatherTest(unittest.TestCase):
    def test_a_weather_station_s_position(self) -> None:
        text = f"!{modulator.uncompressed(-30.75, -119.75, '/_')}{modulator.weather(180, 10, 15, 68, 2, 100, 10132)}"
        fields = read(text + "wRSW").fields
        self.assertEqual(fields["shape"], "weather")
        self.assertEqual(fields["wind_direction_deg"], 180)
        self.assertEqual(fields["wind_speed_km_h"], round(10 * 1.609344, 1))
        self.assertEqual(fields["wind_gust_km_h"], round(15 * 1.609344, 1))
        self.assertEqual(fields["temperature_c"], 20.0)
        self.assertEqual(fields["rain_1h_mm"], round(2 * 0.254, 1))
        self.assertEqual(fields["humidity_pct"], 100)
        self.assertEqual(fields["pressure_hpa"], 1013.2)
        self.assertEqual(fields["comment"], "wRSW")

    def test_positionless_weather_and_unknown_values(self) -> None:
        report = read("_10090556c220s004g005t-04r...p000P000h50b09900L123")
        self.assertEqual(report.fields["wind_direction_deg"], 220)
        self.assertEqual(report.fields["temperature_c"], round((-4 - 32) * 5 / 9, 1))
        self.assertNotIn("rain_1h_mm", report.fields)
        self.assertEqual(report.fields["luminosity_w_m2"], 123)
        self.assertTrue(report.says.startswith("Weather -20 °C, wind {wind_speed_km_h} from 220°, "
                                               "gusts {wind_gust_km_h}"))
        self.assertEqual(aprs._journal_values(report), {"wind_speed_km_h": 6.4, "wind_gust_km_h": 8.0})
        self.assertEqual(read("_10090556c...s...g...t...l045").fields, {"luminosity_w_m2": 1045})

    def test_a_pressure_that_no_weather_has_is_left_out(self) -> None:
        # A station without a barometer may fill the field with zeros, which the
        # specification does not name as unknown: such a pressure is left out.
        for pressure in ("b00000", "b00009", "b11001", "b99999"):
            with self.subTest(pressure=pressure):
                report = read(f"_10090556c178s000g000t042r000p000P000h90{pressure}WX")
                self.assertNotIn("pressure_hpa", report.fields)
                self.assertNotIn("hPa", report.says)
                self.assertEqual(report.fields["humidity_pct"], 90)
                self.assertEqual(report.fields["rain_1h_mm"], 0)
        # The bounds themselves, and a balloon's pressure, are kept.
        for pressure, hpa in (("b00010", 1.0), ("b00123", 12.3), ("b11000", 1100.0)):
            with self.subTest(pressure=pressure):
                self.assertEqual(read(f"_10090556c...s...g...t...{pressure}").fields["pressure_hpa"], hpa)

    def test_a_humidity_of_00_is_100_percent(self) -> None:
        self.assertEqual(read("_10090556c...s...g...t...h00").fields["humidity_pct"], 100)
        self.assertEqual(read("_10090556c...s...g...t...h01").fields["humidity_pct"], 1)

    def test_a_comment_after_a_weather_symbol_is_not_weather(self) -> None:
        fields = read(f"!{modulator.uncompressed(-30.0, -120.0, '/_')}temporary site").fields
        self.assertEqual(fields["comment"], "temporary site")
        self.assertNotIn("temperature_c", fields)

    def test_snowfall_is_never_the_wind_s_speed(self) -> None:
        # Without a position, ``s`` is the wind's speed only right after ``c``; elsewhere it is the snowfall.
        fields = read("_10090556c220g005t050s010").fields
        self.assertNotIn("wind_speed_km_h", fields)
        self.assertEqual((fields["wind_gust_km_h"], fields["temperature_c"]), (8.0, 10.0))
        # With a position, its wind comes first: a later ``s`` is the snowfall too.
        position = modulator.uncompressed(-30.75, -119.75, '/_')
        fields = read(f"!{position}{modulator.weather(180, 10, 15, 68, 2, 50, 10132)}s005").fields
        self.assertEqual(fields["wind_speed_km_h"], round(10 * 1.609344, 1))

    def test_a_value_that_is_not_digits_ends_the_weather(self) -> None:
        for value in ("nan", "inf", "1e3", "0x5"):
            with self.subTest(value=value):
                fields = read(f"_10090556c180s...g...h50t{value}").fields
                self.assertNotIn("temperature_c", fields)
                self.assertEqual(fields["humidity_pct"], 50)


class JournalTest(unittest.TestCase):
    """The journal's line shows speeds and altitudes between braces, by
    their keys, which the message carries for the interface to convert
    (plugins.md, Where the units stand)."""

    def test_a_position_s_speed_and_altitude_by_their_keys(self) -> None:
        report = read(f"!{modulator.uncompressed(-30.5, -120.0)}088/036/A=001234Moving")
        self.assertEqual(report.says, "Position -30.50000, -120.00000, {speed_km_h}, {altitude_m}")
        self.assertEqual(aprs._journal_values(report), {"speed_km_h": round(36 * 1.852, 1),
                                                         "altitude_m": round(1234 * 0.3048)})

    def test_an_object_s_too(self) -> None:
        report = read(f";BUOY 1   *010000z{modulator.uncompressed(-30.5, -120.0, BUOY)}000/005/A=000010")
        self.assertEqual(report.says, "Object BUOY 1 at -30.50000, -120.00000, {speed_km_h}, {altitude_m}")
        self.assertEqual(aprs._journal_values(report), {"speed_km_h": round(5 * 1.852, 1), "altitude_m": 3})

    def test_a_position_without_them_carries_none(self) -> None:
        report = read(f"!{modulator.uncompressed(-30.5, -120.0)}Fixed")
        self.assertEqual((report.says, aprs._journal_values(report)), ("Position -30.50000, -120.00000", {}))

    def test_a_weather_station_s_position_says_its_weather(self) -> None:
        report = read(f"!{modulator.uncompressed(-30.75, -119.75, '/_')}"
                      f"{modulator.weather(180, 10, 15, 68, 2, 80, 10132)}")
        self.assertEqual(report.says, "Position -30.75000, -119.75000, 20 °C, wind {wind_speed_km_h} from 180°, "
                                      "gusts {wind_gust_km_h}, 80%, 1013.2 hPa, rain 0.5 mm in the hour")
        self.assertEqual(aprs._journal_values(report), {"wind_speed_km_h": round(10 * 1.609344, 1),
                                                         "wind_gust_km_h": round(15 * 1.609344, 1)})

    def test_a_compressed_one_s_wind_from_its_course_and_speed(self) -> None:
        report = read(f"!{modulator.compressed(-30.75, -119.75, '/_', course_deg=220, speed_kt=10)}g015t068")
        self.assertEqual(report.says, "Position -30.75000, -119.75000, 20 °C, wind {wind_speed_km_h} from 220°, "
                                      "gusts {wind_gust_km_h}")
        values = aprs._journal_values(report)
        self.assertEqual(set(values), {"wind_speed_km_h", "wind_gust_km_h"})
        self.assertAlmostEqual(values["wind_speed_km_h"], 10 * 1.852, delta=1.852)    # the speed's log steps

    def test_a_weather_object_s_too(self) -> None:
        report = read(f";WX 1     *010000z{modulator.uncompressed(-30.5, -120.0, '/_')}"
                      f"{modulator.weather(90, 5, 8, 50, 0, 60, 10100)}")
        self.assertEqual(report.says, "Object WX 1 at -30.50000, -120.00000, 10 °C, wind {wind_speed_km_h} from 90°, "
                                      "gusts {wind_gust_km_h}, 60%, 1010 hPa, rain 0 mm in the hour")
        self.assertEqual(aprs._journal_values(report), {"wind_speed_km_h": round(5 * 1.609344, 1),
                                                         "wind_gust_km_h": round(8 * 1.609344, 1)})

    def test_a_station_s_own_braces_carry_nothing(self) -> None:
        for information in (">{speed_km_h} is not a speed", "{altitude_m} kept as text"):
            with self.subTest(information=information):
                report = read(information) if information[0] == ">" else aprs.Report(information)
                self.assertIn("{", report.says)
                self.assertEqual(aprs._journal_values(report), {})


class TelemetryTest(unittest.TestCase):
    def test_reports_named_and_scaled_by_their_station(self) -> None:
        decoder = aprs.AprsDecoder(12_000.0, {"listen": "audio"})
        output = Output()
        for information in (":QX0TLM   :PARM.Battery,Temp,,,,Door,Light", ":QX0TLM   :UNIT.V,C",
                            ":QX0TLM   :EQNS.0,0.1,0,0,1,-40", ":QX0TLM   :BITS.11000000,Test",
                            "T#001,132,62,7,0,0,10000001"):
            decoder.stations.read(packet(information, source="QX0TLM"), 100.0, output)
        self.assertEqual(output.entities["QX0TLM"]["telemetry"],
                         "Battery 13.2 V, Temp 22 C, A3 7, A4 0, A5 0, on: Door")     # the named bits alone
        self.assertEqual(output.messages[-1]["says"], "Telemetry 001")

    def test_a_decoder_made_again_keeps_the_stations_counts_and_names_until_the_plugin_stops(self) -> None:
        # A decoder made again for new settings, as the core makes it: the station's packets counted on, and
        # its telemetry still named, as it sends its names once in a while.
        first = aprs.AprsDecoder(12_000.0, {"listen": "audio"})
        output = Output()
        for information in (":QX0TLM   :PARM.Battery", ":QX0TLM   :UNIT.V", ":QX0TLM   :EQNS.0,0.1,0"):
            first.stations.read(packet(information, source="QX0TLM"), 100.0, output)
        self.assertEqual(output.entities["QX0TLM"]["packets"], 3)
        carried = aprs.AprsDecoder(aprs.CHANNEL_RATE_HZ, {"listen": "channel"})
        carried.carry(first)
        output = Output()
        carried.stations.read(packet("T#001,132,0,0,0,0", source="QX0TLM"), 101.0, output)
        self.assertEqual((output.entities["QX0TLM"]["packets"], output.entities["QX0TLM"]["telemetry"]),
                         (4, "Battery 13.2 V, A2 0, A3 0, A4 0, A5 0"))
        # A start begins without.
        output = Output()
        again = aprs.AprsDecoder(12_000.0, {"listen": "audio"})
        again.stations.read(packet("T#001,132,0,0,0,0", source="QX0TLM"), 102.0, output)
        self.assertEqual((output.entities["QX0TLM"]["packets"], output.entities["QX0TLM"]["telemetry"]),
                         (1, "A1 132, A2 0, A3 0, A4 0, A5 0"))

    def test_without_names_and_the_mic_e_sequence(self) -> None:
        decoder = aprs.AprsDecoder(12_000.0, {"listen": "audio"})
        output = Output()
        decoder.stations.read(packet("T#MIC199,000,255,073,123,01101001"), 1.0, output)
        self.assertEqual(output.entities["QX0AA-9"]["telemetry"],
                         "A1 199, A2 0, A3 255, A4 73, A5 123, on: B2, B3, B5, B8")
        decoder.stations.read(packet("T#151,45.7,2.3,190.0,91.0,-7.3,00001100"), 2.0, output)
        self.assertEqual(output.entities["QX0AA-9"]["telemetry"],
                         "A1 45.7, A2 2.3, A3 190, A4 91, A5 -7.3, on: B5, B6")

    def test_a_comment_s_base_91_telemetry(self) -> None:
        values = [modulator.base91(value, 2) for value in (5, 1, 8280, 300)]
        decoder = aprs.AprsDecoder(12_000.0, {"listen": "audio"})
        output = Output()
        decoder.stations.read(packet(f"!3015.00S/12030.00W>Hi |{''.join(values)}|"), 1.0, output)
        fields = output.entities["QX0AA-9"]
        self.assertEqual((fields["telemetry"], fields["comment"]), ("A1 1, A2 8280, A3 300", "Hi"))
        bits = [modulator.base91(value, 2) for value in (1, 1, 2, 3, 4, 5, 0b101)]
        decoder.stations.read(packet(f"!3015.00S/12030.00W>|{''.join(bits)}|"), 2.0, output)
        self.assertEqual(output.entities["QX0AA-9"]["telemetry"], "A1 1, A2 2, A3 3, A4 4, A5 5, on: B1, B3")

    def test_wrong_equations_leave_the_values_raw(self) -> None:
        decoder = aprs.AprsDecoder(12_000.0, {"listen": "audio"})
        output = Output()
        decoder.stations.read(packet(":QX0AA-9  :EQNS.1e308,1e308,0,x,1,0"), 1.0, output)
        decoder.stations.read(packet("T#002,999,5,0,0,0"), 2.0, output)
        self.assertEqual(output.entities["QX0AA-9"]["telemetry"], "A1 999, A2 5, A3 0, A4 0, A5 0")

    def test_bits_other_than_eight_leave_the_default(self) -> None:
        # Fewer or more than eight senses, or one that is not a bit, never stop the plugin (APRS-01).
        for bits in ("", "1", "1111111", "111111111", "1x000000"):
            with self.subTest(bits=bits):
                decoder = aprs.AprsDecoder(12_000.0, {"listen": "audio"})
                output = Output()
                decoder.stations.read(packet(f":QX0AA-9  :BITS.{bits},Project"), 1.0, output)
                decoder.stations.read(packet("T#001,1,2,3,4,5,01101001"), 2.0, output)
                self.assertEqual(output.entities["QX0AA-9"]["telemetry"],
                                 "A1 1, A2 2, A3 3, A4 4, A5 5, on: B2, B3, B5, B8")


class TextTest(unittest.TestCase):
    def test_what_it_does_not_read_is_kept_as_text(self) -> None:
        decoder = aprs.AprsDecoder(12_000.0, {"listen": "audio"})
        for information, says in (("$GPRMC,123519,A,4807.038,N", "$GPRMC,123519,A,4807.038,N"),
                                  ("?APRS?", "?APRS?"), ("{Q1 user defined", "{Q1 user defined"),
                                  ("}QX0CC>APRS,TCPIP:>third", "Third-party packet: QX0CC>APRS,TCPIP:>third"),
                                  ("!4903.50N/0720", "!4903.50N/0720"), ("!9903.50N/07201.75W-", "!9903.50N/07201.75W-"),
                                  ("`(_f", "`(_f"), (":SHORT:", ":SHORT:"), ("T#", "T#"), ("", "Empty"),
                                  ("caf\xc3\xa9", "café")):
            with self.subTest(information=information):
                output = Output()
                decoder.stations.read(packet(information), 1.0, output)
                self.assertEqual(output.messages[-1]["says"], says)
                self.assertEqual(set(output.entities["QX0AA-9"]), {"callsign", "path", "packets"})

    def test_noise_in_the_information_never_stops_it(self) -> None:
        rng = np.random.default_rng(1)
        decoder = aprs.AprsDecoder(12_000.0, {"listen": "audio"})
        heads = list("!=/@;)`':>_T}") + ["T#", ";NAME     *", ")NAME!", ":QX0AA-9  :BITS.", ":QX0AA-9  :PARM.",
                                           ":QX0AA-9  :UNIT.", ":QX0AA-9  :EQNS."]
        for index in range(4000):
            body = bytes(rng.integers(0, 256, int(rng.integers(0, 80))).tolist())
            information = heads[index % len(heads)].encode() + body
            output = Output()
            decoder.stations.read(packet(information, destination="S32U6T"), float(index), output)
            self.assertEqual(len(output.messages), 1)


class DecoderTest(unittest.TestCase):
    def sent(self) -> list[tuple[str, str, bytes, tuple[str, ...]]]:
        return modulator.stations()

    def audio(self, rate_hz: float = 12_000.0, sent=None) -> np.ndarray:
        parts = [np.zeros(int(rate_hz / 10))]
        for source, destination, information, path in self.sent() if sent is None else sent:
            frame = modulator.frame(destination, source, information, path)
            parts += [0.4 * modulator.afsk(modulator.tones(modulator.hdlc_bits(frame)), rate_hz),
                      np.zeros(int(rate_hz / 10))]
        return np.concatenate(parts)

    def check(self, outputs: list[Output]) -> None:
        entities: dict[str, dict] = {}
        gone: set[str] = set()
        messages = []
        for output in outputs:
            for key, fields in output.entities.items():
                entities.setdefault(key, {}).update(fields)
                gone.discard(key)
            for key in output.gone:
                entities.pop(key, None)
                gone.add(key)
            messages += output.messages
        self.assertEqual(len(messages), len(self.sent()))
        self.assertEqual(set(entities), {"QX0MOB-9", "QX0HOM", "QX0WX", "QX0TLM"})
        self.assertEqual(gone, {"*BUOY 1"})
        mobile = entities["QX0MOB-9"]
        self.assertAlmostEqual(mobile["latitude"], -31.5, delta=1e-4)
        self.assertEqual((mobile["mic_e"], mobile["comment"], mobile["path"], mobile["packets"]),
                         ("En route", "Mobile", "WIDE1-1", 2))
        self.assertEqual(entities["QX0WX"]["temperature_c"], 20.0)
        self.assertEqual(entities["QX0TLM"]["telemetry"], "Battery 13.2 V, Temp 22 C, A3 0, A4 0, A5 0, on: none")
        self.assertEqual(entities["QX0HOM"]["packets"], 3)
        self.assertEqual(messages[-1], {"frame": "QX0MOB-9>APRS,WIDE1-1::QX0HOM   :Hello{7",
                                        "says": "Message to QX0HOM: Hello (number 7)", "reply": "QX0MOB-9"})
        # The mobile's 42 kt, in the units of its fields, for the interface to convert.
        self.assertEqual((messages[0]["says"], messages[0]["speed_km_h"]),
                         ("Position -31.50000, -121.25000, {speed_km_h} · En route", round(42 * 1.852, 1)))
        self.assertEqual(messages[1], {"frame": "QX0HOM>APRS:!3015.00S/12030.00W-Fixed station",
                                       "says": "Position -30.25000, -120.50000"})
        # The weather station's wind too, by its keys.
        weather = next(message for message in messages if message["frame"].startswith("QX0WX>"))
        self.assertIn(", wind {wind_speed_km_h} from 180°, gusts {wind_gust_km_h}, ", weather["says"])
        self.assertEqual((weather["wind_speed_km_h"], weather["wind_gust_km_h"]),
                         (round(10 * 1.609344, 1), round(15 * 1.609344, 1)))

    def test_from_the_vfo_s_audio(self) -> None:
        decoder = aprs.AprsDecoder(12_000.0, {"listen": "audio"})
        audio = self.audio()
        outputs = []
        for start in range(0, len(audio), 1200):
            output = decoder.process(Block(audio[start:start + 1200], 12_000.0, 144_800_000.0, start / 12_000,
                                           "NFM"))
            if output is not None:
                outputs.append(output)
        self.check(outputs)
        # The KISS output's frames: each as received, FCS left out, read back as a KISS program reads them.
        sent = [modulator.frame(destination, source, information, path)[:-2]
                for source, destination, information, path in self.sent()]
        frames = [frame for output in outputs for frame in output.frames]
        self.assertEqual(frames, sent)
        written = b"".join(aprs.kiss(output.frames) for output in outputs)
        self.assertEqual(ax25.KissDecoder().push(written), [b"\x00" + frame for frame in sent])

    def test_from_its_channel(self) -> None:
        rate_hz = 48_000.0
        transmissions = []
        at = int(rate_hz / 10)
        for source, destination, information, path in self.sent():
            sent = modulator.Transmission(modulator.frame(destination, source, information, path), at, 20.0,
                                          300.0, 0.0)
            transmissions.append(sent)
            at += len(sent.samples(rate_hz)) + int(rate_hz / 10)
        scene = modulator.Scene(rate_hz, transmissions, 7, at)
        channel = _Channel(ChannelInput(0.0, 12_500.0, aprs.CHANNEL_RATE_HZ), 0.0, rate_hz, 1.0)
        decoder = aprs.AprsDecoder(channel.rate_hz, {"listen": "channel"})
        outputs = []
        for start in range(0, scene.end, 4800):
            samples = channel.filter.process(scene.block(start, 4800))
            output = decoder.process(Block(samples, channel.rate_hz, 144_800_000.0, start / rate_hz))
            if output is not None:
                outputs.append(output)
        self.check(outputs)

    def saved_journal(self, sent=None) -> list[bytes]:
        """The stations' packets, or those ``sent``, decoded and saved as the
        plugin's journal, each line of the file."""
        decoder = aprs.AprsDecoder(12_000.0, {"listen": "audio"})
        audio = self.audio(sent=sent)
        lines = []
        for start in range(0, len(audio), 1200):
            output = decoder.process(Block(audio[start:start + 1200], 12_000.0, 144_800_000.0,
                                           1_794_000_000.0 + start / 12_000, "NFM"))
            if output is not None:
                lines += output.journal
        events: list[tuple[str, object]] = []
        stopped = threading.Event()

        def report(_recording, event: str, value: object) -> None:
            events.append((event, value))
            if event == "stopped":
                stopped.set()
        with tempfile.TemporaryDirectory() as folder:
            journal = recordings.JournalRecording(Path(folder), 1_794_000_000.0, "aprs", make_folder=False,
                                                  report=report)
            journal.start()
            self.assertTrue(journal.write(lines))
            journal.stop()
            self.assertTrue(stopped.wait(10))
            journal.join(10)
            [name] = [value for event, value in events if event == "opened"]
            return (Path(folder) / str(name)).read_bytes().split(b"\n")[:-1]

    def test_its_saved_journal_s_lines_read_as_tnc2_once_their_time_is_cut(self) -> None:
        read = []
        for line in self.saved_journal():
            # As `cut -d' ' -f2-` does: the time, then a TNC2 line.
            time, tnc2 = line.split(b" ", 1)
            self.assertRegex(time.decode("ascii"), r"^2026-11-06T21:\d{2}:\d{2}\.\d{3}Z$")
            read.append(tnc2_line(tnc2))
        # Every packet sent, its information's bytes as they came, Mic-E's included.
        self.assertEqual(read, [(source, destination, list(path), information)
                                for source, destination, information, path in self.sent()])

    def test_its_saved_journal_keeps_the_bytes_above_ascii_as_they_came(self) -> None:
        sent = [("QX0AA", "APRS", b">Caf\xc3\xa9 20\xb0C \xff\x80", ()),    # UTF-8, then bytes that are not
                ("QX0AB", "APRS", b"`a\x1c\x1d\x1e\x1f\x7f>/", ("WIDE1-1",))]
        read = [tnc2_line(line.split(b" ", 1)[1]) for line in self.saved_journal(sent)]
        self.assertEqual([information for *_, information in read], [information for _s, _d, information, _p in sent])

    def test_its_rates(self) -> None:
        aprs.AprsDecoder(24_100.0, {"listen": "channel"})        # within 1%
        for rate_hz, listen in ((25_000.0, "channel"), (32_000.0, "audio"), (24_000.0, "audio")):
            with self.subTest(rate_hz=rate_hz, listen=listen), self.assertRaises(ValueError):
                aprs.AprsDecoder(rate_hz, {"listen": listen})

    def test_stations_are_forgotten_after_an_hour(self) -> None:
        decoder = aprs.AprsDecoder(12_000.0, {"listen": "audio"})
        output = Output()
        decoder.stations.read(packet(">One"), 0.0, output)
        decoder.stations.read(packet(">Two"), 1.0, output)
        self.assertEqual(output.entities["QX0AA-9"]["packets"], 2)
        decoder.stations.read(packet(">Other", source="QX0BB"), 3601.0, Output())
        decoder.stations.forget(3601.0)
        later = Output()
        decoder.stations.read(packet(">Back"), 3602.0, later)
        self.assertEqual(later.entities["QX0AA-9"]["packets"], 1)


class KissClientTest(unittest.TestCase):
    """What a KISS client sends goes to the seam of transmission, which
    refuses it: counted for APRS's state, logged at most once a minute,
    without its content, the client kept connected."""

    def setUp(self) -> None:
        self.now = 1000.0
        for patch in (mock.patch.object(transmit, "clock", lambda: self.now),
                      mock.patch.dict(transmit._refused, clear=True), mock.patch.dict(transmit._reports, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def client(self) -> aprs.KissClient:
        return aprs.KissClient(2, clock=lambda: self.now)

    def beacon(self) -> bytes:
        frame = modulator.frame("APRS", "QX0AA", b"!0000.00S/00000.00W-Beacon")[:-2]
        return ax25.kiss_frame(frame)

    def test_data_and_parameters_are_refused_at_the_seam(self) -> None:
        client = self.client()
        with self.assertLogs(transmit.log, "WARNING") as logged:
            # Data, then TXDELAY and the return from KISS, two parameters.
            self.assertTrue(client.receive(self.beacon() + b"\xc0\x01\x32\xc0\xc0\xff\xc0"))
        self.assertEqual(transmit.refused("aprs", 2), 3)
        self.assertEqual(transmit.refused("aprs", 1), 0)
        self.assertEqual(logged.output, ["WARNING:radiolack.transmit:plugin aprs: KISS programs sent 1 frames to "
                                         "transmit; Radiolack does not transmit"])
        self.assertNotIn("QX0AA", logged.output[0])

    def test_a_frame_split_across_reads_and_clients_apart(self) -> None:
        beacon = self.beacon()
        one, two = self.client(), self.client()
        with self.assertLogs(transmit.log, "WARNING"):
            self.assertTrue(one.receive(beacon[:10]))
            self.assertTrue(two.receive(beacon[10:]))       # another client's bytes join nothing of the first's
            self.assertEqual(transmit.refused("aprs", 2), 0)
            self.assertTrue(one.receive(beacon[10:]))
        self.assertEqual(transmit.refused("aprs", 2), 1)

    def test_a_client_that_beacons_stays_connected(self) -> None:
        client = self.client()
        with self.assertLogs(transmit.log, "WARNING"):
            for _ in range(100):
                self.now += 30.0
                self.assertTrue(client.receive(self.beacon()))
        self.assertEqual(transmit.refused("aprs", 2), 100)

    def test_a_frame_beyond_the_limit_drops_the_client(self) -> None:
        client = self.client()
        with self.assertNoLogs(transmit.log):
            self.assertTrue(client.receive(b"\xc0\x00" + b"x" * (ax25.KISS_LIMIT - 1)))
            self.assertFalse(client.receive(b"xx"))
            self.assertFalse(client.receive(self.beacon()))
        self.assertEqual(transmit.refused("aprs", 2), 0)
        # A frame as long as the limit is still read.
        with self.assertLogs(transmit.log, "WARNING"):
            self.assertTrue(self.client().receive(b"\xc0\x00" + b"x" * (ax25.KISS_LIMIT - 1) + b"\xc0"))

    def test_bytes_without_an_fend_beyond_64_kib_drop_the_client(self) -> None:
        client = self.client()
        with self.assertNoLogs(transmit.log):
            for _ in range(64):
                self.assertTrue(client.receive(b"x" * 1024))        # 64 KiB exactly, outside any frame
            self.assertFalse(client.receive(b"x"))
            self.assertFalse(client.receive(self.beacon()))
        # An FEND starts the count again: a client's bytes across many frames, far beyond 64 KiB, are not pending.
        client = self.client()
        with self.assertLogs(transmit.log, "WARNING"):
            self.assertTrue(client.receive(b"x" * 60_000 + self.beacon()))
            for _ in range(2000):
                self.now += 0.02
                self.assertTrue(client.receive(self.beacon()))
        self.assertEqual(transmit.refused("aprs", 2), 2001)

    def test_more_than_100_frames_in_a_second_drop_the_client(self) -> None:
        # A hundred frames within a second, in one read, are refused and the client kept.
        client = self.client()
        with self.assertLogs(transmit.log, "WARNING"):
            self.assertTrue(client.receive(self.beacon() * aprs.KISS_FRAMES_PER_S))
        self.assertEqual(transmit.refused("aprs", 2), 100)
        # A second later, the count starts again; one frame beyond a hundred drops it, unrequested.
        self.now += 1.0
        self.assertTrue(client.receive(self.beacon() * 60))
        self.assertTrue(client.receive(self.beacon() * 40))
        self.assertFalse(client.receive(self.beacon()))
        self.assertEqual(transmit.refused("aprs", 2), 200)
        self.assertFalse(client.receive(self.beacon()))

    def test_a_flood_in_one_read_is_cut_short(self) -> None:
        # 256 KiB of one-byte frames, what one read takes: a hundred reach the seam, the client is dropped.
        with self.assertLogs(transmit.log, "WARNING"):
            self.assertFalse(self.client().receive(b"\xc0\x00" * 131_072))
        self.assertEqual(transmit.refused("aprs", 2), 100)

    def test_a_closed_client_reads_nothing(self) -> None:
        client = self.client()
        self.assertTrue(client.receive(self.beacon()[:10]))
        client.close()
        with self.assertNoLogs(transmit.log):
            self.assertFalse(client.receive(self.beacon()[10:] + self.beacon()))
        self.assertEqual(transmit.refused("aprs", 2), 0)

    def test_nothing_complete_reaches_the_seam(self) -> None:
        with self.assertNoLogs(transmit.log):
            self.assertTrue(self.client().receive(b"garbage\xc0\xc0\x00\xdbz\xc0"))
        self.assertEqual(transmit.refused("aprs", 2), 0)


class PluginTest(unittest.TestCase):
    def test_its_declaration(self) -> None:
        plugin = aprs.PLUGIN
        self.assertEqual((plugin.id, plugin.inputs, plugin.modes, plugin.views, plugin.entity_s),
                         ("aprs", ("channel", "audio"), ("NFM",), ("map", "table", "journal"), 3600.0))
        self.assertEqual((plugin.entity_names, plugin.track_s), (("station", "stations"), 3600.0))
        self.assertEqual(plugin.defaults(), {"listen": "channel", "frequency_hz": 0, "width": "12.5"})
        self.assertIsNone(plugin.channel(plugin.defaults()))
        self.assertEqual(plugin.channel({"listen": "channel", "frequency_hz": 144_800_000, "width": "20"}),
                         ChannelInput(144_800_000.0, 20_000.0, 24_000.0))
        self.assertEqual(plugin.channel({"listen": "channel", "frequency_hz": 144_800_000, "width": "12.5"}).width_hz,
                         12_500.0)
        self.assertTrue(next(setting for setting in plugin.settings if setting.key == "frequency_hz").planned)
        self.assertEqual(plugin.describe()["outputs"], [{"name": "kiss", "label": "KISS", "port": 8001, "kind": "tcp"}])
        self.assertIsInstance(plugin.outputs[0].connect(1), aprs.KissClient)


if __name__ == "__main__":
    unittest.main()
