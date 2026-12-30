"""Tests for ADS-C's position reports (radiolack/plugins/acars_adsc.py), on
fictitious aircraft's, far out at sea, written apart from the reader
(tests/acars_modulator.py)."""

import unittest

from radiolack.plugins import acars_adsc
from tests.acars_modulator import position_group, position_report, route_group, vector_group

HERE = position_group(45.62, -34.35, 37_000, 1327.5)
FIRST, SECOND = (46.5, -40.0, 37_000), (47.0, -50.0, 38_000)


class PositionReportTest(unittest.TestCase):
    def test_a_report_tells_where_the_aircraft_is_and_goes(self):
        report = acars_adsc.read(position_report("QQ-TST", [HERE, route_group(FIRST, 1740, SECOND),
                                                            vector_group(287, 468.5)]))
        self.assertEqual((report.registration, report.emergency), ("QQ-TST", False))
        self.assertAlmostEqual(report.position.latitude, 45.62, places=4)
        self.assertAlmostEqual(report.position.longitude, -34.35, places=4)
        self.assertEqual((report.position.altitude_ft, report.past_hour_s), (37_000, 1327.5))
        self.assertAlmostEqual(report.track_deg, 287, delta=0.05)
        self.assertEqual((report.speed_kt, report.next_in_s), (468.5, 1740))
        for point, sent in zip(report.route, (FIRST, SECOND), strict=True):
            self.assertAlmostEqual(point.latitude, sent[0], places=4)
            self.assertAlmostEqual(point.longitude, sent[1], places=4)
            self.assertEqual(point.altitude_ft, sent[2])

    def test_every_hemisphere_and_kind_of_report_reads(self):
        for number in acars_adsc.POSITIONS:
            for latitude, longitude in ((-41.25, 170.5), (-10.0, -20.0), (60.0, 1.0), (89.9, -179.9)):
                with self.subTest(number=number, latitude=latitude):
                    report = acars_adsc.read(position_report("QQ-TST", [
                        position_group(latitude, longitude, -400, 0, number)], ground="ZZZZ"))
                    self.assertAlmostEqual(report.position.latitude, latitude, places=3)
                    self.assertAlmostEqual(report.position.longitude, longitude, places=3)
                    self.assertEqual((report.position.altitude_ft, report.emergency), (-400, number == 9))
                    self.assertEqual((report.track_deg, report.speed_kt, report.route), (None, None, ()))

    def test_the_other_groups_are_passed_over(self):
        others = [f"{number:08b}" + "01" * (4 * length) for number, length in acars_adsc.LENGTHS.items()
                  if number not in (*acars_adsc.POSITIONS, 13, 14)]
        refused = "00000100" + "00000001" + "00000101"                          # no more to say
        refused_more = "00000100" + "00000001" + "00000111" + "00000011"        # the group that it does not know
        # Two groups not complied with: one whole, one for three of its values.
        partly = "00000101" + "00000001" + "00000010" + "00010000" + "01000000" + "00001101" + "00000011" + "0" * 16
        for before in (*others, refused, refused_more, partly, "".join([*others, partly])):
            with self.subTest(before=before[:8]):
                report = acars_adsc.read(position_report("QQ-TST", [before, HERE]))
                self.assertEqual(report.position.altitude_ft, 37_000)

    def test_what_does_not_read_whole_gives_nothing(self):
        sound = position_report("QQ-TST", [HERE])
        self.assertIsNotNone(acars_adsc.read(sound))
        digit = sound[-9]
        refused = {
            "a wrong digit": sound[:-9] + ("0" if digit != "0" else "1") + sound[-8:],
            "another registration": sound.replace("QQ-TST", "QQ-ABC"),
            "cut short": sound[:-6],
            "no digits": "/ZZZZCAA.ADS.QQ-TST",
            "another service": position_report("QQ-TST", [HERE], kind="AT1"),
            "an address of five": position_report("QQ-TST", [HERE], ground="ZZZZC"),
            "text": "TEST WEATHER REQUEST",
            "a group unknown": position_report("QQ-TST", [HERE, f"{99:08b}"]),
            "a group cut short": position_report("QQ-TST", [HERE, vector_group(10, 400)[:-8]]),
            "refusals cut short": position_report("QQ-TST", [HERE, "00000101" + "00000001" + "00000010"]),
            "no position": position_report("QQ-TST", [vector_group(10, 400)]),
            "a latitude that is none": position_report("QQ-TST", [position_group(-180, -180, 0, 0)]),
            "a position lost": position_report("QQ-TST", [position_group(45, -30, 37_000, 0, accuracy=0)]),
        }
        for why, text in refused.items():
            with self.subTest(why=why):
                self.assertIsNone(acars_adsc.read(text))

    def test_a_track_or_a_waypoint_unknown_is_left_out(self):
        nowhere = (-180.0, -180.0, 0)
        report = acars_adsc.read(position_report("QQ-TST", [HERE, vector_group(10, 400, unknown=True),
                                                            route_group(FIRST, 600, nowhere)]))
        self.assertEqual((report.track_deg, report.speed_kt), (None, 400))
        self.assertEqual((len(report.route), report.next_in_s), (1, 600))
        report = acars_adsc.read(position_report("QQ-TST", [HERE, route_group(nowhere, 600, SECOND)]))
        self.assertEqual((report.route, report.next_in_s), ((), None))

    def test_a_report_s_hour_is_that_of_its_reception(self):
        report = acars_adsc.read(position_report("QQ-TST", [position_group(45, -30, 37_000, 3540)]))
        for received_s, reported_s in ((7199, 7140), (7210, 7140), (6845, 7140), (6800, 3540)):
            with self.subTest(received_s=received_s):       # the clock five minutes behind at most
                self.assertEqual(report.reported_s(received_s), reported_s)
        report = acars_adsc.read(position_report("QQ-TST", [position_group(45, -30, 37_000, 3601)]))
        self.assertIsNone(report.reported_s(7200))


if __name__ == "__main__":
    unittest.main()
