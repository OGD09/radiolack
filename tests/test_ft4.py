"""Tests for FT4's decoder (radiolack/plugins/ft4.py, on ft8.py's), on
the test modulator's FT4 codewords and audio (tests/ft8_modulator.py),
written from the QEX paper apart from the decoder and from ft8_lib: the
layout's constants against the paper's, the tones and the XOR sequence,
then whole slots: stations found with their frequency, time and SNR,
the clock 1 s early or late, a strong signal returned once, audio too
short and the noise alone. Fictitious call signs under the Q prefix and
locators at sea."""

import unittest

import numpy as np

from radiolack.plugins import ft4, ft8, ft8_ldpc
from tests import ft8_modulator as modulator


def slot(stations, rng):
    return modulator.slot_audio(stations, ft4.audio_samples() / ft8.RATE_HZ, ft4.SEARCH_S, rng)


class LayoutTest(unittest.TestCase):
    def test_the_constants_are_the_paper_s(self):
        self.assertEqual(ft4.PROTOCOL.xor, modulator.FT4_XOR)
        self.assertEqual((ft4.SYMBOL_SAMPLES, ft4.TONE_HZ), (modulator.FT4_SYMBOL, modulator.FT4_TONE_HZ))
        self.assertEqual(ft4.COSTAS, modulator.FT4_COSTAS)
        self.assertEqual(ft4.GRAY, tuple(modulator.FT4_GRAY[value] for value in range(4)))
        self.assertEqual(len(ft4.DATA_SYMBOLS) * ft4.PROTOCOL.bits, ft8_ldpc.N)
        # 5.04 s of signal from 0.5 s into the slot, searched 1.25 s either side, within 7.5 s of the slot's own.
        self.assertLessEqual(ft4.START_S + ft4.SEARCH_S + ft4.SYMBOLS * ft4.SYMBOL_SAMPLES / ft8.RATE_HZ, ft4.SLOT_S)

    def test_tones_against_the_modulator(self):
        rng = np.random.default_rng(5)
        for _ in range(10):
            _, bits = modulator.ft8_message(rng)
            codeword = modulator.ft4_codeword(bits)
            self.assertEqual(list(ft4.tones_of(np.array(codeword))), modulator.ft4_tones(codeword))
            self.assertTrue(ft8_ldpc.crc_matches(np.array(codeword, dtype=np.uint8)))


class SlotTest(unittest.TestCase):
    def test_stations_found_with_the_clock_off(self):
        for side in (-1.0, 1.0):
            rng = np.random.default_rng(21 if side < 0 else 22)
            stations = modulator.ft4_stations(rng, 10, -8.0, (side - 0.1, side + 0.1))
            decodes = ft4.Decoder().decode(slot(stations, rng))
            by_text = {decode.message.text: decode for decode in decodes}
            self.assertEqual(set(by_text), {station.text for station in stations})
            for station in stations:
                decode = by_text[station.text]
                self.assertLess(abs(decode.frequency_hz - station.frequency_hz), ft4.BIN_HZ)
                self.assertLess(abs(decode.dt_s - station.dt_s), 0.05)
                self.assertLessEqual(abs(decode.snr_db - station.snr_db), 2)
                self.assertEqual(list(decode.tones), modulator.ft4_tones(modulator.ft4_codeword(station.bits)))

    def test_a_strong_signal_once(self):
        rng = np.random.default_rng(23)
        text, bits = modulator.ft8_message(rng)
        stations = [modulator.Ft4Station(text, tuple(bits), 1000.0, 0.0, 10.0)]
        decodes = ft4.Decoder().decode(slot(stations, rng))
        self.assertEqual([decode.message.text for decode in decodes], [text])

    def test_an_ft8_signal_is_not_ft4(self):
        rng = np.random.default_rng(24)
        text, bits = modulator.ft8_message(rng)
        stations = [modulator.Station(text, tuple(bits), 1000.0, 0.0, 10.0)]
        self.assertEqual(ft4.Decoder().decode(slot(stations, rng)), [])

    def test_audio_too_short(self):
        self.assertEqual(ft4.Decoder().decode(np.zeros(ft8.RATE_HZ, dtype=np.float32)), [])

    def test_noise_alone(self):
        rng = np.random.default_rng(25)
        decoder = ft4.Decoder()
        for _ in range(4):
            self.assertEqual(decoder.decode(slot([], rng)), [])


if __name__ == "__main__":
    unittest.main()
