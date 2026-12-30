"""The controllers' and pilots' messages that ACARS carries
(``radiolack.plugins.acars_cpdlc``), written by the test modulator, for
aircraft and places that never were."""

from __future__ import annotations

import re
import unittest

from radiolack.plugins import acars_adsc, acars_cpdlc
from tests.acars_modulator import clock, cpdlc, fix, level, position_group, position_report, words


def says(uplink: bool, *phrases: tuple[int, str]) -> str:
    found = acars_cpdlc.read(cpdlc("QQ-TST", phrases), uplink)
    assert found is not None
    return found.says


class MessageTest(unittest.TestCase):

    def test_a_clearance_and_its_answer(self) -> None:
        clearance = acars_cpdlc.read(cpdlc("QQ-TST", [(20, level(350)), (129, level(350))], number=12,
                                           time=(11, 52, 7)), uplink=True)
        self.assertEqual(clearance, acars_cpdlc.Message(
            "ZZZZCAA", "QQ-TST", "AT1", 12, None, "11:52:07",
            (("uM20", "CLIMB TO AND MAINTAIN FL350"), ("uM129", "REPORT LEVEL FL350"))))
        self.assertEqual(clearance.says, "CLIMB TO AND MAINTAIN FL350 / REPORT LEVEL FL350")
        answer = acars_cpdlc.read(cpdlc("QQ-TST", [(0, "")], number=3, answers=12), uplink=False)
        self.assertEqual(answer, acars_cpdlc.Message("ZZZZCAA", "QQ-TST", "AT1", 3, 12, None, (("dM0", "WILCO"),)))
        self.assertFalse(answer.urgent)

    def test_a_call_for_help(self) -> None:
        for number, called in ((55, "PAN PAN PAN"), (56, "MAYDAY MAYDAY MAYDAY")):
            found = acars_cpdlc.read(cpdlc("QQ-TST", [(number, ""), (61, level(100))]), uplink=False)
            self.assertEqual(found.says, f"{called} / DESCENDING TO FL100")
            self.assertTrue(found.urgent)
        # The ground's phrases of the same numbers call for nothing.
        self.assertFalse(acars_cpdlc.read(cpdlc("QQ-TST", [(96, "")]), uplink=True).urgent)

    def test_a_connection_without_a_phrase(self) -> None:
        for kind, expected in (("CR1", "CONNECTION REQUEST"), ("CC1", "CONNECTION CONFIRMED"),
                               ("DR1", "DISCONNECTION REQUEST")):
            found = acars_cpdlc.read(cpdlc("QQ-TST", [], kind=kind), uplink=kind == "CR1")
            self.assertEqual((found.kind, found.says, found.phrases, found.number), (kind, expected, (), None))
        self.assertIsNone(acars_cpdlc.read(cpdlc("QQ-TST", []), uplink=True))
        refused = acars_cpdlc.read(cpdlc("QQ-TST", [(64, words("ZZZZ", 4, 4))], kind="DR1"), uplink=False)
        self.assertEqual(refused.says, "ZZZZ")

    def test_five_phrases_at_most(self) -> None:
        self.assertEqual(says(True, *[(3, "")] * 5), " / ".join(["ROGER"] * 5))


class ValuesTest(unittest.TestCase):

    def test_altitudes(self) -> None:
        for bits, expected in (
                (f"000{600:012b}", "6,000 ft"), (f"001{10_100:014b}", "10,100 m"), (f"010{250:012b}", "2,500 ft QFE"),
                (f"011{900:013b}", "900 m QFE"), (f"100{35_000:018b}", "35,000 ft GNSS"),
                (f"101{11_000:016b}", "11,000 m GNSS"), (level(80), "FL080"), (f"111{1010 - 100:011b}", "FL 10,100 m")):
            self.assertEqual(says(True, (19, bits)), f"MAINTAIN {expected}")

    def test_speeds(self) -> None:
        for bits, expected in (
                (f"000{25 - 7:05b}", "250 kt"), (f"001{46 - 10:07b}", "460 km/h"), (f"010{45 - 7:06b}", "450 kt TRUE"),
                (f"011{83 - 10:07b}", "830 km/h TRUE"), (f"100{47 - 7:06b}", "470 kt GROUND SPEED"),
                (f"101{87 - 10:08b}", "870 km/h GROUND SPEED"), (f"110{82 - 61:05b}", "M0.82"),
                (f"111{105 - 93:09b}", "M1.05")):
            self.assertEqual(says(True, (106, bits)), f"MAINTAIN {expected}")

    def test_positions(self) -> None:
        place = f"1{45:07b}{372:010b}0" + f"1{34:08b}{210:010b}1"
        whole_degrees = f"0{45:07b}1" + f"0{34:08b}0"
        for bits, expected in (
                (fix("QQABC"), "QQABC"), ("001" + words("QQT", 1, 4), "QQT"), ("010" + words("ZZAA", 4, 4), "ZZAA"),
                ("011" + place, "45°37.2'N 034°21.0'W"), ("011" + whole_degrees, "45°S 034°E"),
                ("1000" + words("QQABC", 1, 5) + f"0{90 - 1:09b}" + f"0{125:014b}", "QQABC BEARING 090° 12.5 NM"),
                ("1001" + words("QQABC", 1, 5) + place + f"1{270 - 1:09b}" + f"1{40 - 1:010b}",
                 "QQABC (45°37.2'N 034°21.0'W) BEARING 270° TRUE 40 km")):
            self.assertEqual(says(True, (74, bits)), f"PROCEED DIRECT TO {expected}")

    def test_who_to_call(self) -> None:
        centre = "0" + words("ZZZZ", 4, 4) + "000"
        tower = "1" + words("QQTOWN", 3, 18) + "010"
        for bits, expected in (
                (centre + f"01{132_450 - 117_000:015b}", "ZZZZ CENTER 132.450 MHz"),
                (centre + f"00{8_891 - 2_850:015b}", "ZZZZ CENTER 8,891 kHz"),
                (tower + f"10{243_000 - 225_000:018b}", "QQTOWN TOWER 243.000 MHz"),
                (tower + "11" + "".join(f"{' 0123456789'.index(each):04b}" for each in "000123456789"),
                 "QQTOWN TOWER SATCOM 000123456789")):
            self.assertEqual(says(True, (117, bits)), f"CONTACT {expected}")

    def test_the_other_values(self) -> None:
        for uplink, number, bits, expected in (
                (True, 26, level(370) + clock(12, 5), "CLIMB TO REACH FL370 BY 12:05 UTC"),
                (True, 64, f"0{10 - 1:07b}0001", "OFFSET 10 NM RIGHT OF ROUTE"),
                (True, 82, f"1{20 - 1:08b}0010", "CLEARED TO DEVIATE UP TO 20 km EITHER SIDE OF ROUTE"),
                (True, 94, "0000" + f"0{270 - 1:09b}", "TURN LEFT HEADING 270°"),
                (True, 123, "010011100001", "SQUAWK 2341"),
                (True, 153, f"0{2992 - 2200:010b}", "ALTIMETER 29.92 inHg"),
                (True, 153, f"1{10132 - 7500:013b}", "ALTIMETER 1,013.2 hPa"),
                (True, 158, words("K", 1, 1), "ATIS K"), (True, 159, f"{8:05b}", "ERROR INSUFFICIENT DATA"),
                (True, 163, words("ZZZZ", 4, 4) + "1", "ZZZZ LABEL B"),
                (True, 169, words("GOOD DAY", 1, 256), "GOOD DAY"),
                (True, 171, f"0{15:06b}", "CLIMB AT 1,500 ft/min MINIMUM"),
                (True, 172, f"1{50:08b}", "CLIMB AT 500 m/min MAXIMUM"),
                (True, 81, "1" + "00" + words("QQAB1A", 1, 6) + words("QQTRN", 1, 5),
                 "CLEARED ARRIVAL QQAB1A TRANSITION QQTRN"),
                (False, 57, clock(5, 30) + f"{187 - 1:010b}", "5 h 30 min OF FUEL REMAINING AND 187 SOULS ON BOARD"),
                (False, 73, "0001", "1"),
                (False, 78, clock(9, 7) + f"0{320:014b}" + "1" + fix("QQABC"), "AT 09:07 UTC 32.0 NM FROM QQABC")):
            self.assertEqual(says(uplink, (number, bits)), expected)

    def test_a_hold_with_and_without_its_legs(self) -> None:
        hold = fix("QQABC") + level(200) + f"0{180 - 1:09b}" + "0001"
        self.assertEqual(says(True, (91, "0" + hold)),
                         "HOLD AT QQABC MAINTAIN FL200 INBOUND TRACK 180° RIGHT TURNS")
        for legs, expected in ((f"1{15 - 1:07b}", "1.5 min LEGS"), (f"00{100 - 1:010b}", "10.0 NM LEGS"),
                               (f"01{20 - 1:07b}", "20 km LEGS")):
            self.assertEqual(says(True, (91, "1" + hold + legs)),
                             f"HOLD AT QQABC MAINTAIN FL200 INBOUND TRACK 180° RIGHT TURNS {expected}")

    def test_a_route(self) -> None:
        route = ("1110000010" + words("ZZAA", 4, 4) + words("ZZBB", 4, 4) + f"{27 - 1:06b}00"
                 + f"{3 - 1:07b}" + "0000" + words("QQABC", 1, 5) + "100" + words("QQ12", 1, 5)
                 + "101" + words("QQT", 3, 6) + f"{1 - 1:07b}" + f"0{45:07b}0" + f"0{34:08b}1")
        self.assertEqual(says(True, (80, route)), "CLEARED FROM ZZAA, TO ZZBB, DEPARTURE RUNWAY 27L, "
                                                  "ROUTE QQABC QQ12 TRACK QQT 45°N 034°W")

    def test_a_position_report(self) -> None:
        there = "".join("1" if place in (0, 1, 5, 6, 7) else "0" for place in range(19))
        report = (there + fix("QQABC") + clock(11, 52) + level(370) + fix("QQDEF") + clock(12, 21)
                  + f"0{-54 + 80:07b}" + f"{270 - 1:09b}0{85:08b}" + "01")
        self.assertEqual(says(False, (48, report)),
                         "POSITION REPORT QQABC, AT 11:52 UTC, FL370, NEXT QQDEF, AT 12:21 UTC, TEMPERATURE -54 °C, "
                         "WIND 270° 85 kt, TURBULENCE MODERATE")


class RefusedTest(unittest.TestCase):

    def test_a_message_that_does_not_read_whole(self) -> None:
        for uplink, phrases, why in (
                (True, [(178, "")], "a phrase withdrawn"), (True, [(183, "")], "no such phrase"),
                (False, [(81, "")], "a phrase reserved"), (True, [(19, "110" + "1" * 10)], "a level out of range"),
                (True, [(20, "")], "a value that is not there"), (True, [(3, "0" * 16)], "bytes left over")):
            self.assertIsNone(acars_cpdlc.read(cpdlc("QQ-TST", phrases), uplink), why)

    def test_a_text_altered(self) -> None:
        text = cpdlc("QQ-TST", [(20, level(350))])
        self.assertIsNotNone(acars_cpdlc.read(text, True))
        for place in range(text.index(".AT1") + 1, len(text)):
            other = "0" if text[place] != "0" else "1"
            self.assertIsNone(acars_cpdlc.read(text[:place] + other + text[place + 1:], True), place)
        self.assertIsNone(acars_cpdlc.read("TEST MESSAGE", True))

    def test_the_two_readers_leave_each_other_s_messages(self) -> None:
        report = position_report("QQ-TST", [position_group(45.0, -30.0, 35_000, 60.0)])
        self.assertIsNotNone(acars_adsc.read(report))
        self.assertIsNone(acars_cpdlc.read(report, False))
        self.assertIsNone(acars_adsc.read(cpdlc("QQ-TST", [(0, "")])))


class PhrasesTest(unittest.TestCase):

    def test_every_phrase_is_there_and_its_values_read(self) -> None:
        self.assertEqual((len(acars_cpdlc.UPLINKS), len(acars_cpdlc.DOWNLINKS)), (183, 81))
        named = {value for each in (*acars_cpdlc.UPLINKS, *acars_cpdlc.DOWNLINKS) if each
                 for value in re.findall(r"\[(\w+)\]", each)}
        self.assertEqual(named, set(acars_cpdlc.READERS))


if __name__ == "__main__":
    unittest.main()
