"""Tests for LoRa's coding, against the test modulator's symbols
(tests/lora_modulator.py), written apart from it."""

import unittest

import numpy as np

from radiolack.plugins import lora_coding
from radiolack.plugins.lora_coding import Header
from tests import lora_modulator


def soft_of(symbols, spreading: int, reduced: bool) -> np.ndarray:
    """The soft bits that symbols received without noise give."""
    values = (np.array(symbols) - 1) % 2 ** spreading
    size = spreading - 2 if reduced else spreading
    if reduced:
        values //= 4
    values ^= values >> 1
    return np.array([[1.0 if value >> (size - 1 - bit) & 1 else -1.0 for bit in range(size)] for value in values])


def nibbles_of(symbols, spreading: int, parity_bits: int, reduced: bool) -> np.ndarray:
    first, _ = lora_coding.decode_blocks(soft_of(symbols[:8], spreading, True), 4)
    if len(symbols) == 8:
        return first
    rest, _ = lora_coding.decode_blocks(soft_of(symbols[8:], spreading, reduced), parity_bits)
    return np.concatenate((first, rest))


class CodingTest(unittest.TestCase):
    def test_the_whitening_is_the_registers(self):
        self.assertEqual(list(lora_coding.WHITENING), lora_modulator.whitening(lora_coding.MAX_PAYLOAD))

    def test_every_setting_reads_back(self):
        rng = np.random.default_rng(1)
        for spreading in range(7, 13):
            for parity_bits in (1, 2, 3, 4):
                for with_crc in (True, False):
                    for length in (2, 3, 17, 255):
                        with self.subTest(spreading=spreading, parity_bits=parity_bits, crc=with_crc, length=length):
                            payload = rng.bytes(length)
                            reduced = lora_coding.low_rate(spreading, 125_000)
                            symbols = lora_modulator.symbols(payload, spreading, rate=parity_bits, with_crc=with_crc,
                                                             low_data_rate=reduced)
                            nibbles = nibbles_of(symbols, spreading, parity_bits, reduced)
                            header = lora_coding.read_header(nibbles)
                            self.assertEqual(header, Header(length, parity_bits, with_crc))
                            self.assertEqual(lora_coding.payload_symbols(header, spreading, reduced), len(symbols) - 8)
                            self.assertEqual(lora_coding.read_payload(nibbles[5:], header),
                                             (payload, True if with_crc else None))

    def test_the_low_data_rate_is_the_symbols_length(self):
        for bandwidth, reduced in ((62_500, 10), (125_000, 11), (250_000, 12), (500_000, 13)):
            with self.subTest(bandwidth=bandwidth):
                self.assertEqual([lora_coding.low_rate(each, bandwidth) for each in range(7, 13)],
                                 [each >= reduced for each in range(7, 13)])
                self.assertEqual([lora_modulator.low_rate(each, bandwidth) for each in range(7, 13)],
                                 [each >= reduced for each in range(7, 13)])

    def test_a_bit_wrong_is_corrected_from_4_7(self):
        payload = b"QTH at sea"
        for parity_bits, corrected in ((1, False), (3, True), (4, True)):
            with self.subTest(parity_bits=parity_bits):
                symbols = lora_modulator.symbols(payload, 9, rate=parity_bits)
                first, _ = lora_coding.decode_blocks(soft_of(symbols[:8], 9, True), 4)
                soft = soft_of(symbols[8:], 9, False)
                soft[0, 4] *= -1.5                  # one bit of one codeword, surer than the others
                rest, margin = lora_coding.decode_blocks(soft, parity_bits)
                header = lora_coding.read_header(first)
                got = lora_coding.read_payload(np.concatenate((first, rest))[5:], header)
                self.assertEqual(got == (payload, True), corrected)
                self.assertLess(margin, 1.0)

    def test_a_header_wrong_is_refused(self):
        good = lora_modulator.header(40, 1, True)
        self.assertEqual(lora_coding.read_header(np.array(good)), Header(40, 1, True))
        for nibble in range(5):
            for bit in range(4):
                wrong = list(good)
                wrong[nibble] ^= 1 << bit
                with self.subTest(nibble=nibble, bit=bit):
                    self.assertIsNone(lora_coding.read_header(np.array(wrong)))
        for length, rate in ((0, 1), (40, 0), (40, 5), (40, 7)):
            with self.subTest(length=length, rate=rate):
                self.assertIsNone(lora_coding.read_header(np.array(lora_modulator.header(length, rate, True))))

    def test_a_payload_wrong_fails_its_crc(self):
        payload = bytes(range(20))
        nibbles = nibbles_of(lora_modulator.symbols(payload, 8), 8, 1, False)
        header = lora_coding.read_header(nibbles)
        for place in range(5, 5 + 2 * 22):
            wrong = nibbles.copy()
            wrong[place] ^= 4
            with self.subTest(place=place):
                self.assertIs(lora_coding.read_payload(wrong[5:], header)[1], False)

    def test_a_byte_alone_with_a_crc_never_passes(self):
        self.assertIs(lora_coding.read_payload(np.zeros(6, np.uint8), Header(1, 1, True))[1], False)

    def test_silence_has_no_margin(self):
        nibbles, margin = lora_coding.decode_blocks(np.zeros((8, 5)), 4)
        self.assertEqual((len(nibbles), margin), (5, 0.0))


if __name__ == "__main__":
    unittest.main()
