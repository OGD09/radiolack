"""The satellites' orbital elements (elements.py): OMM in JSON and XML and
two-line elements read alike, their checks, and the latest set of each
satellite kept with its source."""

import datetime
import json
import time
import unittest

from radiolack import elements
from radiolack.elements import Elements, Kept, from_omm, from_tle, parse

# A two-line element set of the ISS of 2019, as published, which other
# tests propagate too.
ISS_LINE1 = "1 25544U 98067A   19343.69339541  .00001764  00000-0  38792-4 0  9991"
ISS_LINE2 = "2 25544  51.6439 211.2001 0007417  17.6667  85.6398 15.50103472202482"
ISS = Elements(number=25544, epoch=datetime.datetime(2019, 12, 9, 16, 38, 29, 363424, tzinfo=datetime.timezone.utc),
               mean_motion=15.50103472, eccentricity=0.0007417, inclination_deg=51.6439, raan_deg=211.2001,
               arg_perigee_deg=17.6667, mean_anomaly_deg=85.6398, bstar=0.38792e-4, mean_motion_dot=0.00001764,
               mean_motion_ddot=0.0)
# The same in OMM, as CelesTrak's JSON writes it.
ISS_OMM = {"OBJECT_NAME": "ISS (ZARYA)", "OBJECT_ID": "1998-067A", "EPOCH": "2019-12-09T16:38:29.363424",
           "MEAN_MOTION": 15.50103472, "ECCENTRICITY": 0.0007417, "INCLINATION": 51.6439,
           "RA_OF_ASC_NODE": 211.2001, "ARG_OF_PERICENTER": 17.6667, "MEAN_ANOMALY": 85.6398,
           "EPHEMERIS_TYPE": 0, "CLASSIFICATION_TYPE": "U", "NORAD_CAT_ID": 25544, "ELEMENT_SET_NO": 999,
           "REV_AT_EPOCH": 20248, "BSTAR": 3.8792e-5, "MEAN_MOTION_DOT": 1.764e-5, "MEAN_MOTION_DDOT": 0}
ISS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<ndm xmlns:xsi="https://www.w3.org/2001/XMLSchema-instance">
<omm id="CCSDS_OMM_VERS" version="2.0"><header/><body><segment>
<metadata><OBJECT_NAME>ISS (ZARYA)</OBJECT_NAME><TIME_SYSTEM>UTC</TIME_SYSTEM></metadata>
<data><meanElements><EPOCH>2019-12-09T16:38:29.363424</EPOCH><MEAN_MOTION>15.50103472</MEAN_MOTION>
<ECCENTRICITY>.0007417</ECCENTRICITY><INCLINATION>51.6439</INCLINATION><RA_OF_ASC_NODE>211.2001</RA_OF_ASC_NODE>
<ARG_OF_PERICENTER>17.6667</ARG_OF_PERICENTER><MEAN_ANOMALY>85.6398</MEAN_ANOMALY></meanElements>
<tleParameters><NORAD_CAT_ID>25544</NORAD_CAT_ID><BSTAR>.38792E-4</BSTAR><MEAN_MOTION_DOT>.00001764</MEAN_MOTION_DOT>
<MEAN_MOTION_DDOT>0</MEAN_MOTION_DDOT></tleParameters></data></segment></body></omm>
</ndm>
"""


def with_checksum(line: str) -> str:
    """``line``'s first 68 characters with their checksum."""
    total = sum(int(char) if char.isdigit() else 1 if char == "-" else 0 for char in line[:68])
    return line[:68] + str(total % 10)


def assert_same(test: unittest.TestCase, found: Elements, expected: Elements) -> None:
    for field in ("number", "epoch"):
        test.assertEqual(getattr(found, field), getattr(expected, field), field)
    for field in ("mean_motion", "eccentricity", "inclination_deg", "raan_deg", "arg_perigee_deg",
                  "mean_anomaly_deg", "bstar", "mean_motion_dot", "mean_motion_ddot"):
        test.assertAlmostEqual(getattr(found, field), getattr(expected, field), places=12, msg=field)


class TwoLineElementsTest(unittest.TestCase):

    def test_a_set_is_read_field_by_field(self):
        assert_same(self, from_tle(ISS_LINE1, ISS_LINE2), ISS)

    def test_a_file_of_sets_with_or_without_names(self):
        text = f"ISS (ZARYA)\n{ISS_LINE1}\n{ISS_LINE2}\n\n0 ISS\r\n{ISS_LINE1}\r\n{ISS_LINE2}\r\n{ISS_LINE1}\n{ISS_LINE2}"
        found = parse(text.encode())
        self.assertEqual((len(found.elements), found.invalid), (3, 0))
        for each in found.elements:
            assert_same(self, each, ISS)

    def test_checksums_and_numbers_are_checked(self):
        wrong = ISS_LINE1[:68] + "0"
        with self.assertRaisesRegex(ValueError, "line 1's checksum"):
            from_tle(wrong, ISS_LINE2)
        other = with_checksum(ISS_LINE2[:2] + "25545" + ISS_LINE2[7:])
        with self.assertRaisesRegex(ValueError, "different satellites"):
            from_tle(ISS_LINE1, other)
        with self.assertRaisesRegex(ValueError, "not a two-line"):
            from_tle(ISS_LINE1[:60], ISS_LINE2)
        found = parse(f"{wrong}\n{ISS_LINE2}\n{ISS_LINE1}\n{ISS_LINE2}\n".encode())
        self.assertEqual((len(found.elements), found.invalid), (1, 1))

    def test_alpha_5_numbers_and_signed_exponents(self):
        line1 = with_checksum("1 A0001U 98067A   19343.69339541 -.00001764 -11606-4 -38792-3 0  999")
        line2 = with_checksum("2 A0001  51.6439 211.2001 0007417  17.6667  85.6398 15.50103472202482")
        found = from_tle(line1, line2)
        self.assertEqual(found.number, 100_001)
        self.assertAlmostEqual(found.mean_motion_dot, -0.00001764, places=12)
        self.assertAlmostEqual(found.mean_motion_ddot, -0.11606e-4, places=15)
        self.assertAlmostEqual(found.bstar, -0.38792e-3, places=15)

    def test_the_epoch_s_century(self):
        line1 = with_checksum("1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753")
        line2 = with_checksum("2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667")
        self.assertEqual(from_tle(line1, line2).epoch.year, 2000)
        line1 = with_checksum("1 00005U 58002B   58179.78495062  .00000023  00000-0  28098-4 0  4753")
        self.assertEqual(from_tle(line1, line2).epoch.year, 1958)


class OmmTest(unittest.TestCase):

    def test_json_as_celestrak_writes_it(self):
        found = parse(json.dumps([ISS_OMM, {**ISS_OMM, "NORAD_CAT_ID": 101101}]).encode())
        assert_same(self, found.elements[0], ISS)
        self.assertEqual(found.elements[1].number, 101_101)     # beyond two-line elements' reach

    def test_one_object_and_values_written_as_text(self):
        record = {key: str(value) for key, value in ISS_OMM.items()}
        assert_same(self, parse(json.dumps(record).encode("utf-8-sig")).elements[0], ISS)     # a BOM too

    def test_xml_as_celestrak_writes_it(self):
        assert_same(self, parse(ISS_XML.encode()).elements[0], ISS)
        namespaced = ISS_XML.replace("<omm ", '<omm xmlns="urn:ccsds:schema:ndmxml" ')
        assert_same(self, parse(namespaced.encode()).elements[0], ISS)

    def test_xml_with_a_document_type_is_refused(self):
        bomb = ('<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;">]>'
                "<ndm><omm>&lol2;</omm></ndm>")
        with self.assertRaisesRegex(ValueError, "document type"):
            parse(bomb.encode())

    def test_xml_nested_too_deep_or_an_omm_within_another_is_refused(self):
        deep = "<a>" * (elements.MAX_XML_DEPTH + 1) + "</a>" * (elements.MAX_XML_DEPTH + 1)
        with self.assertRaisesRegex(ValueError, "deeper than 16"):
            parse(deep.encode())
        nested = ISS_XML.replace("<header/>", "<header><omm/></header>")
        with self.assertRaisesRegex(ValueError, "an OMM within another"):
            parse(nested.encode())
        # Thousands of omm nested: refused at once, where reading every omm's
        # descendants took a time that grew as their square.
        started = time.perf_counter()
        with self.assertRaisesRegex(ValueError, "an OMM within another"):
            parse(("<omm>" * 200_000 + "</omm>" * 200_000).encode())
        self.assertLess(time.perf_counter() - started, 1.0)

    def test_many_omm_in_xml_beside_other_elements(self):
        body = ISS_XML.split("\n", 2)[2].rsplit("</ndm>", 1)[0]       # the omm alone
        others = [body.replace("<NORAD_CAT_ID>25544<", f"<NORAD_CAT_ID>{number}<") for number in range(1, 2001)]
        text = '<?xml version="1.0"?><ndm><note>a</note>' + "<skip/>".join(others) + "<omm><bad/></omm></ndm>"
        found = parse(text.encode())
        self.assertEqual((len(found.elements), found.invalid), (2000, 1))
        self.assertEqual([each.number for each in found.elements], list(range(1, 2001)))

    def test_the_epoch_s_forms(self):
        for text in ("2019-12-09T16:38:29.363424", "2019-12-09T16:38:29.363424Z", "2019-343T16:38:29.363424"):
            with self.subTest(text=text):
                self.assertEqual(from_omm({**ISS_OMM, "EPOCH": text}).epoch, ISS.epoch)
        self.assertEqual(from_omm({**ISS_OMM, "EPOCH": "2019-12-09T16:38:29"}).epoch,
                         ISS.epoch.replace(microsecond=0))

    def test_optional_and_required_fields(self):
        lean = {key: value for key, value in ISS_OMM.items() if key not in ("BSTAR", "MEAN_MOTION_DOT",
                                                                           "MEAN_MOTION_DDOT")}
        self.assertEqual(from_omm(lean).bstar, 0.0)
        for key in ("NORAD_CAT_ID", "EPOCH", "MEAN_MOTION", "ECCENTRICITY", "INCLINATION", "RA_OF_ASC_NODE",
                    "ARG_OF_PERICENTER", "MEAN_ANOMALY"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                from_omm({name: value for name, value in ISS_OMM.items() if name != key})

    def test_values_out_of_range_are_refused(self):
        for key, value in (("NORAD_CAT_ID", 0), ("NORAD_CAT_ID", 1_000_000_000), ("NORAD_CAT_ID", True),
                           ("NORAD_CAT_ID", 1.5), ("MEAN_MOTION", 0), ("MEAN_MOTION", 25),
                           ("ECCENTRICITY", 1.0), ("ECCENTRICITY", -0.1), ("INCLINATION", 181),
                           ("RA_OF_ASC_NODE", -1), ("MEAN_ANOMALY", float("nan")), ("BSTAR", "inf"),
                           ("EPOCH", "1950-01-01T00:00:00"), ("EPOCH", "yesterday"), ("EPOCH", 2019)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                from_omm({**ISS_OMM, key: value})


class FileTest(unittest.TestCase):

    def test_what_is_not_an_elements_file(self):
        for data, reason in ((b"\xff\xfe", "UTF-8"), (b"[1, 2", "not valid JSON"),
                             (b"<ndm></ndm>", "no OMM"), (b"<ndm>", "not valid XML"),
                             (b"hello\n", "no orbital elements"), (b"[]", "no orbital elements"),
                             (json.dumps([{**ISS_OMM, "MEAN_MOTION": -1}]).encode(), "1 not valid")):
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, reason):
                parse(data)

    def test_a_file_too_large_is_refused(self):
        with self.assertRaisesRegex(ValueError, "larger than 16 MiB"):
            parse(b" " * (elements.MAX_FILE_BYTES + 1))

    def test_invalid_records_are_counted_beside_the_valid(self):
        found = parse(json.dumps([ISS_OMM, {"NORAD_CAT_ID": 1}, "text"]).encode())
        self.assertEqual((len(found.elements), found.invalid), (1, 2))


NOW_S = ISS.epoch_s      # this computer's clock, for the tests that keep sets


class KeptTest(unittest.TestCase):

    def newer(self, days: float, number: int = 25544) -> Elements:
        return Elements(**{**ISS.saved(), "number": number,
                           "epoch": ISS.epoch + datetime.timedelta(days=days)})

    def test_the_latest_set_of_each_listed_satellite(self):
        kept = Kept()
        self.assertEqual(kept.take([ISS, self.newer(1), self.newer(0.5), self.newer(1, 27607)], "file", {25544},
                                   NOW_S),
                         (1, 1, 2, 0))
        self.assertEqual(kept.get(25544).elements.epoch, self.newer(1).epoch)
        self.assertEqual(kept.get(25544).source, "file")
        # An older set, or as recent, keeps the one kept.
        self.assertEqual(kept.take([self.newer(1), ISS], "celestrak", {25544}, NOW_S), (0, 0, 2, 0))
        self.assertEqual(kept.get(25544).source, "file")
        self.assertEqual(kept.take([self.newer(2)], "celestrak", {25544}, NOW_S), (1, 0, 0, 0))
        self.assertEqual(kept.get(25544).describe(), {"epoch": "2019-12-11T16:38:29.363424Z", "source": "celestrak"})
        with self.assertRaises(ValueError):
            kept.take([ISS], "somewhere", {25544}, NOW_S)

    def test_a_set_dated_more_than_30_days_ahead(self):
        kept = Kept()
        ahead = self.newer(31)
        self.assertEqual(kept.take([ISS, ahead], "file", {25544}, NOW_S), (1, 0, 0, 1))
        self.assertEqual(kept.get(25544).elements.epoch, ISS.epoch)
        self.assertEqual(kept.take([self.newer(29)], "file", {25544}, NOW_S), (1, 0, 0, 0))
        # One kept that far ahead, by a clock that was wrong then, keeps no
        # newer set out, and stays until another comes.
        saved = Kept([{"elements": ahead.saved(), "source": "file"}])
        self.assertEqual(saved.take([self.newer(1)], "celestrak", {25544}, NOW_S), (1, 0, 0, 0))
        self.assertEqual(saved.get(25544).elements.epoch, self.newer(1).epoch)
        later = Kept([{"elements": ahead.saved(), "source": "file"}])
        self.assertEqual(later.take([self.newer(1)], "celestrak", {25544}, NOW_S + 2 * 86_400), (0, 0, 1, 0))

    def test_kept_and_read_back(self):
        kept = Kept()
        kept.take([ISS, self.newer(0, 101101)], "file", {25544, 101101}, NOW_S)
        stored = kept.stored()
        self.assertEqual([entry["elements"]["number"] for entry in stored], [25544, 101101])
        again = Kept(json.loads(json.dumps(stored)))
        self.assertEqual(again.stored(), stored)
        assert_same(self, again.get(25544).elements, ISS)

    def test_saved_entries_that_are_not_valid_are_left_out(self):
        good = {"elements": ISS.saved(), "source": "file"}
        for saved in ([good, good], [good, {"elements": ISS.saved(), "source": "web"}],
                      [good, {"elements": {**ISS.saved(), "extra": 1}, "source": "file"}],
                      [good, {"elements": {**ISS.saved(), "number": 27607, "eccentricity": 2}, "source": "file"}],
                      [good, {"elements": {**ISS.saved(), "number": 27607, "epoch": 5}, "source": "file"}],
                      [good, "text"]):
            with self.subTest(saved=saved), self.assertLogs("radiolack", "WARNING"):
                self.assertEqual(Kept(saved).numbers(), {25544})
        with self.assertLogs("radiolack", "WARNING"):
            self.assertEqual(len(Kept({"elements": []})), 0)

    def test_the_log_names_no_satellite(self):
        # A problem report repeats the log's warnings.
        good = {"elements": ISS.saved(), "source": "file"}
        with self.assertLogs("radiolack", "WARNING") as logged:
            Kept([good, good])
        self.assertNotIn("25544", "\n".join(logged.output))

    def test_forgetting_the_satellites_no_longer_listed(self):
        kept = Kept()
        kept.take([ISS, self.newer(0, 27607)], "file", {25544, 27607}, NOW_S)
        self.assertFalse(kept.keep_only({25544, 27607}))
        self.assertTrue(kept.keep_only({27607}))
        self.assertEqual((kept.numbers(), 25544 in kept), ({27607}, False))


if __name__ == "__main__":
    unittest.main()
