"""Tests for WSPR's decoding (radiolack/plugins/wspr.py), on the test
modulator's messages and audio (tests/ft8_modulator.py), written apart
from the decoder: lookup3 on Bob Jenkins's published values, both
messages' packing, the hash heard or not, the refusals, the symbols'
synchronisation and data against the modulator's coder and interleaver,
Fano's algorithm with and without errors, then whole minutes: beacons
found with their frequency, time and SNR, the clock 2 s early or late,
and the noise alone."""

import unittest

import numpy as np

from radiolack.plugins import wspr
from radiolack.plugins.wspr import Hashes, unpack
from tests import ft8_modulator as modulator


def minute(beacons, rng):
    seconds = 2 * wspr.SEARCH_S + wspr.SYMBOLS * wspr.SYMBOL_S + 1.0
    return modulator.slot_audio(beacons, seconds, wspr.SEARCH_S, rng)


def coded_llrs(bits, size=8.0):
    """The coded bits' LLRs, positive for a 1, in the coder's order."""
    data = np.array([symbol >> 1 for symbol in modulator.wspr_symbols(bits)], dtype=float)
    return (2.0 * data[list(wspr.INTERLEAVE)] - 1.0) * size


class HashTest(unittest.TestCase):
    VECTORS = ((b"", 0, 0xDEADBEEF), (b"", 0xDEADBEEF, 0xBD5B7DDE),
               (b"Four score and seven years ago", 0, 0x17770551),
               (b"Four score and seven years ago", 1, 0xCD628161))

    def test_published_values(self):
        for data, seed, value in self.VECTORS:
            self.assertEqual(wspr.hashlittle(data, seed), value)
            self.assertEqual(modulator.lookup3(data, seed), value)

    def test_every_length(self):
        for length in range(0, 30):
            data = bytes(range(65, 65 + length))
            self.assertEqual(wspr.hashlittle(data, 146), modulator.lookup3(data, 146), length)

    def test_bound_forgets_the_oldest(self):
        hashes = Hashes(limit=1)
        hashes.add("Q1AA")
        hashes.add("Q1BB")
        self.assertEqual(hashes.lookup(wspr.call_hash("Q1AA")), "<...>")
        self.assertEqual(hashes.lookup(wspr.call_hash("Q1BB")), "<Q1BB>")


class MessageTest(unittest.TestCase):
    def test_standard_messages(self):
        rng = np.random.default_rng(2)
        for _ in range(200):
            call, grid = modulator.call(rng), modulator.sea_locator(rng)
            dbm = int(rng.choice([0, 3, 7, 10, 23, 37, 60]))
            message = unpack(modulator.wspr_standard(call, grid, dbm), Hashes())
            self.assertEqual((message.text, message.call, message.locator, message.dbm, message.hashed),
                             (f"{call} {grid} {dbm}", call, grid, dbm, False))

    def test_a_one_letter_prefix(self):
        self.assertEqual(unpack(modulator.wspr_standard("Q1A", "AN01", 30), Hashes()).text, "Q1A AN01 30")

    def test_the_second_message(self):
        bits = modulator.wspr_hashed("Q3XYZ", "JD12AB", 27)
        message = unpack(bits, Hashes())
        self.assertEqual((message.text, message.hashed, message.locator), ("<...> JD12AB 27", True, "JD12AB"))
        hashes = Hashes()
        unpack(modulator.wspr_standard("Q3XYZ", "JD12", 27), hashes)
        self.assertEqual(unpack(bits, hashes).text, "<Q3XYZ> JD12AB 27")

    def test_refusals(self):
        bits = modulator.wspr_standard("Q1ABC", "AN12", 30)
        value = int("".join(map(str, bits)), 2)
        for power in (1, 61, 63):
            changed = (value >> 7 << 7) | (power + 64)
            self.assertIsNone(unpack([int(c) for c in f"{changed:050b}"], Hashes()), power)
        beyond = (wspr.NBASE << 22) | (value & ((1 << 22) - 1))
        self.assertIsNone(unpack([int(c) for c in f"{beyond:050b}"], Hashes()))


class CodeTest(unittest.TestCase):
    def setUp(self):
        self.bits = modulator.wspr_standard("Q1ABC", "BE45", 37)

    def test_symbols_against_the_modulator(self):
        symbols = modulator.wspr_symbols(self.bits)
        self.assertEqual([symbol & 1 for symbol in symbols], list(wspr.SYNC))
        self.assertEqual([symbol >> 1 for symbol in symbols], wspr.Decoder._data_bits(self.bits))

    def test_fano_without_errors(self):
        self.assertEqual(wspr.fano(wspr.bit_metrics(coded_llrs(self.bits))), self.bits)

    def test_fano_corrects_errors(self):
        rng = np.random.default_rng(4)
        llrs = coded_llrs(self.bits, 3.0) + rng.normal(0, 1.0, 162)
        wrong = rng.choice(162, 10, replace=False)
        llrs[wrong] = -0.7 * np.sign(llrs[wrong])
        self.assertEqual(wspr.fano(wspr.bit_metrics(llrs)), self.bits)

    def test_fano_gives_up_on_noise(self):
        rng = np.random.default_rng(5)
        self.assertIsNone(wspr.fano(wspr.bit_metrics(rng.normal(0, 1.0, 162)), max_steps=2000))


class MinuteTest(unittest.TestCase):
    def test_beacons_found_with_the_clock_off(self):
        for side in (-2.0, 2.0):
            rng = np.random.default_rng(21 if side < 0 else 22)
            beacons = modulator.wspr_beacons(rng, 6, -20.0, (side - 0.1, side + 0.1))
            decodes = wspr.Decoder().decode(minute(beacons, rng))
            by_text = {decode.message.text: decode for decode in decodes}
            self.assertEqual(set(by_text), {beacon.text for beacon in beacons})
            for beacon in beacons:
                decode = by_text[beacon.text]
                self.assertLess(abs(decode.frequency_hz - beacon.frequency_hz), 0.5)
                self.assertLess(abs(decode.dt_s - beacon.dt_s), 0.3)
                self.assertLessEqual(abs(decode.snr_db - beacon.snr_db), 2)

    def test_noise_alone(self):
        rng = np.random.default_rng(23)
        self.assertEqual(wspr.Decoder().decode(minute([], rng)), [])


if __name__ == "__main__":
    unittest.main()
