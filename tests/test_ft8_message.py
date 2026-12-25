"""Tests for FT8's messages (radiolack/plugins/ft8_message.py), on the
test modulator's packing (tests/ft8_modulator.py), written apart from
the decoder: the hashes of 22 bits, standard messages of every turn of a
QSO, with /R and /P, nonstandard call signs and their hashes, heard or
not, free text, telemetry, the kinds not read, the hashes' bound, and
what no station sends, refused."""

import unittest

import numpy as np

from radiolack.plugins import ft8_message
from radiolack.plugins.ft8_message import Hashes, unpack
from tests import ft8_modulator as modulator


def read(bits, hashes=None):
    return unpack(bits, hashes if hashes is not None else Hashes())


def fields(to, de, *, roger=0, last=modulator.GRID_LIMIT + 1, i3=1):
    """A standard message's bits from its fields' values: the call signs',
    28 bits each, without a suffix, the R bit and the last 15 bits, by
    default those of a message that ends after the call signs."""
    return (modulator._bits(to, 28) + [0] + modulator._bits(de, 28) + [0, roger] + modulator._bits(last, 15)
            + modulator._bits(i3, 3))


def six(characters):
    """The 28 bits' value of a call sign's six characters, as they stand."""
    value = 0
    for char, table in zip(characters, (modulator._A37, modulator._A36, "0123456789", *[modulator._L27] * 3)):
        value = value * len(table) + table.index(char)
    return modulator.TOKENS + modulator.HASHES22 + value


CQ = 2
CQ_DX = 1_003 + 27 * modulator._L27.index("D") + modulator._L27.index("X")     # letters after CQ, ranged right
CQ_123 = 3 + 123
Q1ABC = six(" Q1ABC")
Q2DEF = six(" Q2DEF")
LOCATOR = modulator._grid15("GM30")[0]


class HashTest(unittest.TestCase):
    def test_against_the_modulator(self):
        for call in ("Q1ABC", "Q0ZZZ", "Q9AB/P", "Q2ABC/MM", "Q1/Q3XYZ"):
            self.assertEqual(ft8_message.call_hash(call), modulator.hash22(call), call)

    def test_a_character_not_in_call_signs(self):
        with self.assertRaises(ValueError):
            ft8_message.call_hash("Q1A*C")

    def test_bound_forgets_the_oldest(self):
        hashes = Hashes(limit=2)
        for call in ("Q1AA", "Q1BB", "Q1CC"):
            hashes.add(call)
        self.assertEqual(len(hashes), 2)
        self.assertEqual(hashes.lookup(22, modulator.hash22("Q1AA")), ft8_message.UNKNOWN_CALL)
        self.assertEqual(hashes.lookup(22, modulator.hash22("Q1CC")), "<Q1CC>")
        self.assertEqual(hashes.lookup(12, modulator.hash22("Q1BB") >> 10), "<Q1BB>")
        self.assertEqual(hashes.lookup(10, modulator.hash22("Q1BB") >> 12), "<Q1BB>")

    def test_hearing_again_keeps_a_call(self):
        hashes = Hashes(limit=2)
        for call in ("Q1AA", "Q1BB", "Q1AA", "Q1CC"):
            hashes.add(call)
        self.assertEqual(hashes.lookup(22, modulator.hash22("Q1AA")), "<Q1AA>")
        self.assertEqual(hashes.lookup(22, modulator.hash22("Q1BB")), ft8_message.UNKNOWN_CALL)


class StandardTest(unittest.TestCase):
    def test_every_turn_of_a_qso(self):
        rng = np.random.default_rng(3)
        for _ in range(300):
            text, bits = modulator.ft8_message(rng)
            message = read(bits)
            self.assertIsNotNone(message, text)
            self.assertEqual(message.text, text)

    def test_cq_with_its_locator(self):
        message = read(modulator.standard("CQ", "Q1ABC", "AN12"))
        self.assertEqual((message.kind, message.to, message.de, message.locator, message.report),
                         (ft8_message.STANDARD, "CQ", "Q1ABC", "AN12", None))

    def test_reports(self):
        message = read(modulator.standard("Q1ABC", "Q2DEF", "-05"))
        self.assertEqual((message.text, message.report, message.locator), ("Q1ABC Q2DEF -05", -5, None))
        message = read(modulator.standard("Q1ABC", "Q2DEF", "R+10"))
        self.assertEqual((message.text, message.report), ("Q1ABC Q2DEF R+10", 10))

    def test_tokens(self):
        for extra in ("", "RRR", "RR73", "73"):
            message = read(modulator.standard("Q1ABC", "Q2DEF", extra))
            self.assertEqual(message.text, f"Q1ABC Q2DEF {extra}".strip())
        self.assertEqual(read(modulator.standard("QRZ", "Q2DEF", "BE45")).text, "QRZ Q2DEF BE45")
        self.assertEqual(read(modulator.standard("DE", "Q2DEF")).text, "DE Q2DEF")

    def test_roger_with_a_locator(self):
        self.assertEqual(read(modulator.standard("Q1ABC", "Q2DEF", "R GM30")).text, "Q1ABC Q2DEF R GM30")

    def test_rover_and_portable(self):
        self.assertEqual(read(modulator.standard("CQ", "Q1ABC/R", "JD10")).text, "CQ Q1ABC/R JD10")
        self.assertEqual(read(modulator.standard("Q2DEF", "Q1ABC/P", "LD99")).text, "Q2DEF Q1ABC/P LD99")

    def test_call_signs_are_heard(self):
        hashes = Hashes()
        read(modulator.standard("Q1ABC", "Q2DEF", "73"), hashes)
        self.assertEqual(hashes.lookup(22, modulator.hash22("Q2DEF")), "<Q2DEF>")


class NonstandardTest(unittest.TestCase):
    def test_hashed_call_unknown_then_heard(self):
        bits = modulator.nonstandard("Q2ABC/MM", "Q1XYZ", "RR73")
        self.assertEqual(read(bits).text, "<...> Q2ABC/MM RR73")
        hashes = Hashes()
        read(modulator.standard("CQ", "Q1XYZ", "FE11"), hashes)
        message = read(bits, hashes)
        self.assertEqual((message.kind, message.text), (ft8_message.NONSTANDARD, "<Q1XYZ> Q2ABC/MM RR73"))

    def test_plain_call_first(self):
        hashes = Hashes()
        hashes.add("Q1XYZ")
        bits = modulator.nonstandard("Q2ABC/MM", "Q1XYZ", plain_first=True)
        self.assertEqual(read(bits, hashes).text, "Q2ABC/MM <Q1XYZ>")

    def test_cq(self):
        self.assertEqual(read(modulator.nonstandard("Q2ABC/MM", "", cq=True)).text, "CQ Q2ABC/MM")

    def test_the_plain_call_is_heard(self):
        hashes = Hashes()
        read(modulator.nonstandard("Q2ABC/MM", "Q1XYZ"), hashes)
        self.assertEqual(hashes.lookup(22, modulator.hash22("Q2ABC/MM")), "<Q2ABC/MM>")


class OtherKindsTest(unittest.TestCase):
    def test_free_text(self):
        message = read(modulator.free_text("TNX 042 QSO"))
        self.assertEqual((message.kind, message.text), (ft8_message.FREE_TEXT, "TNX 042 QSO"))

    def test_telemetry(self):
        bits = [1, 0] * 35 + [1] + [1, 0, 1] + [0, 0, 0]
        message = read(bits)
        self.assertEqual(message.kind, ft8_message.TELEMETRY)
        self.assertEqual(len(message.text), 18)
        self.assertEqual(int(message.text, 16), int("".join(map(str, bits[:71])), 2))

    def test_kinds_not_read(self):
        for i3 in (3, 5, 6, 7):
            bits = [0] * 74 + [int(c) for c in f"{i3:03b}"]
            self.assertIsNone(read(bits), i3)
        self.assertIsNone(read([0] * 71 + [0, 1, 0] + [0, 0, 0]))     # i3 0, n3 2

    def test_a_token_not_read(self):
        bits = modulator.standard("Q1ABC", "Q2DEF")
        bits[0:28] = [int(c) for c in f"{600_000:028b}"]     # past the CQ's letters, before the hashes
        self.assertIsNone(read(bits))


class RefusedTest(unittest.TestCase):
    """What passes the CRC and no station sends: noise, refused as WSJT-X
    refuses it."""

    def test_the_fields_as_the_modulator_packs_them(self):
        self.assertEqual(fields(CQ, Q1ABC, last=LOCATOR), modulator.standard("CQ", "Q1ABC", "GM30"))
        self.assertEqual(fields(Q1ABC, Q2DEF), modulator.standard("Q1ABC", "Q2DEF"))

    def test_a_cq_followed_by_anything_but_a_locator(self):
        for to, text in ((CQ, "CQ"), (CQ_DX, "CQ DX"), (CQ_123, "CQ 123")):
            for i3 in (1, 2):
                with self.subTest(to=text, i3=i3):
                    self.assertEqual(read(fields(to, Q1ABC, i3=i3)).text, f"{text} Q1ABC")
                    self.assertEqual(read(fields(to, Q1ABC, last=LOCATOR, i3=i3)).text, f"{text} Q1ABC GM30")
                    self.assertIsNone(read(fields(to, Q1ABC, roger=1, last=LOCATOR, i3=i3)))
                    for value in (2, 3, 4, 25, 35, 84):      # RRR, RR73, 73, then reports
                        self.assertIsNone(read(fields(to, Q1ABC, last=modulator.GRID_LIMIT + value, i3=i3)), value)
        # To DE, QRZ or a call sign, CQ7ABC's among them, the same are read.
        for to, text in (("DE", "DE"), ("QRZ", "QRZ"), ("CQ7ABC", "CQ7ABC")):
            self.assertEqual(read(modulator.standard(to, "Q1ABC", "-12")).text, f"{text} Q1ABC -12")

    def test_a_cq_from_a_call_sign_given_by_its_hash(self):
        hashes = Hashes()
        hashes.add("Q2ABC/MM")
        hashed = modulator.TOKENS + modulator.hash22("Q2ABC/MM")
        for known in (hashes, Hashes()):
            for to in (CQ, CQ_DX):
                self.assertIsNone(read(fields(to, hashed, last=LOCATOR), known))
            self.assertIsNone(read(modulator.nonstandard("Q2ABC/MM", "Q1XYZ", cq=True, plain_first=True), known))
        # To a station, its hash is a sender's.
        self.assertEqual(read(fields(Q1ABC, hashed), hashes).text, "Q1ABC <Q2ABC/MM>")

    def test_a_call_sign_with_a_blank_inside(self):
        for characters in (" Q1A B", " Q1 AB", " Q1  B", "Q 1ABC"):
            with self.subTest(characters):
                self.assertIsNone(read(fields(six(characters), Q2DEF)) if characters[1] != " " else None)
                self.assertIsNone(read(fields(Q2DEF, six(characters))) if characters[1] != " " else None)
        self.assertEqual(read(fields(six(" Q1A  "), Q2DEF)).to, "Q1A")
        self.assertIsNone(read(modulator.nonstandard("Q2 ABC", "Q1XYZ")))

    def test_a_locator_beyond_the_last(self):
        self.assertEqual(read(fields(Q1ABC, Q2DEF, last=modulator.GRID_LIMIT - 1)).locator, "RR99")
        self.assertIsNone(read(fields(Q1ABC, Q2DEF, last=modulator.GRID_LIMIT)))

    def test_the_reports_that_the_field_may_carry(self):
        found = {value: read(fields(Q1ABC, Q2DEF, last=modulator.GRID_LIMIT + 35 + value)) for value in range(-30, 333)}
        # -30 to +50 as themselves, then -50 to -31, then none.
        self.assertEqual({value: message.report for value, message in found.items() if message is not None},
                         {**{value: value for value in range(-30, 51)}, **{value: value - 101 for value in range(51, 71)}})
        self.assertEqual(found[51].text, "Q1ABC Q2DEF -50")

    def test_an_empty_free_text(self):
        self.assertIsNone(read([0] * 77))
        self.assertEqual(read(modulator.free_text("?")).text, "?")

    def test_their_call_signs_are_not_kept(self):
        hashes = Hashes()
        for bits in (fields(CQ, Q1ABC, last=modulator.GRID_LIMIT + 4), fields(Q1ABC, six(" Q1A B")),
                     fields(Q1ABC, Q2DEF, last=modulator.GRID_LIMIT),
                     modulator.nonstandard("Q2ABC/MM", "Q1XYZ", cq=True, plain_first=True)):
            self.assertIsNone(read(bits, hashes))
        self.assertEqual(len(hashes), 0)


if __name__ == "__main__":
    unittest.main()
