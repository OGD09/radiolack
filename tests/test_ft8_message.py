"""Tests for FT8's messages (radiolack/plugins/ft8_message.py), on the
test modulator's packing (tests/ft8_modulator.py), written apart from
the decoder: the hashes of 22 bits, standard messages of every turn of a
QSO, with /R and /P, nonstandard call signs and their hashes, heard or
not, free text, telemetry, the kinds not read, and the hashes' bound."""

import unittest

import numpy as np

from radiolack.plugins import ft8_message
from radiolack.plugins.ft8_message import Hashes, unpack
from tests import ft8_modulator as modulator


def read(bits, hashes=None):
    return unpack(bits, hashes if hashes is not None else Hashes())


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


if __name__ == "__main__":
    unittest.main()
