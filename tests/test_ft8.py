"""Tests for FT8's blocks (radiolack/plugins/ft8_ldpc.py and ft8.py), on
the test modulator's codewords and audio (tests/ft8_modulator.py),
written apart from the decoder: the CRC against the modulator's long
division, the parity checks against its generator, belief propagation
with errors and its refusals, the tones, then whole slots: stations
found with their frequency, time and SNR, the clock 2 s early or late,
their SNR beside silence in place of audio lost, a strong signal
returned once, a hashed call sign resolved from an earlier slot, audio
too short, and the noise alone."""

import unittest

import numpy as np

from radiolack.plugins import ft4, ft8, ft8_ldpc
from tests import ft8_modulator as modulator


def word(bits):
    return np.array(modulator.codeword(bits), dtype=np.uint8)


def llrs_of(codeword, size=4.0):
    return (2.0 * np.asarray(codeword, dtype=float) - 1.0) * size


def slot(stations, rng):
    return modulator.slot_audio(stations, ft8.audio_samples() / ft8.RATE_HZ, ft8.SEARCH_S, rng)


class CodeTest(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(5)
        self.messages = [modulator.ft8_message(self.rng)[1] for _ in range(20)]

    def test_crc_against_the_modulator(self):
        for bits in self.messages:
            crc = modulator.crc14(bits)
            self.assertEqual(ft8_ldpc.crc14(np.array(bits, dtype=np.uint8)), int("".join(map(str, crc)), 2))
            self.assertTrue(ft8_ldpc.crc_matches(word(bits)))

    def test_a_wrong_crc(self):
        codeword = word(self.messages[0])
        codeword[80] ^= 1
        self.assertFalse(ft8_ldpc.crc_matches(codeword))

    def test_generator_meets_the_checks(self):
        words = np.array([word(bits) for bits in self.messages])
        self.assertFalse(ft8_ldpc.syndromes(words).any())

    def test_checks_find_an_error(self):
        codeword = word(self.messages[0])
        codeword[100] ^= 1
        self.assertTrue(ft8_ldpc.syndromes(codeword[None, :]).any())

    def test_decoding_without_errors(self):
        words = np.array([word(bits) for bits in self.messages])
        bits, ok = ft8_ldpc.decode(np.array([llrs_of(w) for w in words]))
        self.assertTrue(ok.all())
        np.testing.assert_array_equal(bits, words)

    def test_decoding_corrects_weak_errors(self):
        for bits in self.messages:
            codeword = word(bits)
            llrs = llrs_of(codeword) + self.rng.normal(0, 1.0, ft8_ldpc.N)
            wrong = self.rng.choice(ft8_ldpc.N, 12, replace=False)
            llrs[wrong] = -0.5 * np.sign(llrs[wrong])
            decoded, ok = ft8_ldpc.decode(llrs[None, :])
            self.assertTrue(ok[0])
            np.testing.assert_array_equal(decoded[0], codeword)

    def test_all_zeros_refused(self):
        _, ok = ft8_ldpc.decode(llrs_of(np.zeros(ft8_ldpc.N))[None, :])
        self.assertFalse(ok[0])

    def test_noise_does_not_decode(self):
        _, ok = ft8_ldpc.decode(self.rng.normal(0, 1, (50, ft8_ldpc.N)))
        self.assertFalse(ok.any())

    def test_tones_against_the_modulator(self):
        for bits in self.messages:
            codeword = modulator.codeword(bits)
            self.assertEqual(list(ft8.tones_of(np.array(codeword))), modulator.tones(codeword))


class SlotTest(unittest.TestCase):
    def test_stations_found_with_the_clock_off(self):
        for side in (-2.0, 2.0):
            rng = np.random.default_rng(11 if side < 0 else 12)
            stations = modulator.ft8_stations(rng, 12, -12.0, (side - 0.1, side + 0.1))
            decodes = ft8.Decoder().decode(slot(stations, rng))
            by_text = {decode.message.text: decode for decode in decodes}
            self.assertEqual(set(by_text), {station.text for station in stations})
            for station in stations:
                decode = by_text[station.text]
                self.assertLess(abs(decode.frequency_hz - station.frequency_hz), ft8.BIN_HZ)
                self.assertLess(abs(decode.dt_s - station.dt_s), 0.1)
                self.assertLessEqual(abs(decode.snr_db - station.snr_db), 2)
                codeword = modulator.codeword(station.bits)
                self.assertEqual(list(decode.tones), modulator.tones(codeword))

    def test_the_snr_leaves_out_the_silence_in_place_of_audio_lost(self):
        rng = np.random.default_rng(16)
        stations = modulator.ft8_stations(rng, 6, -6.0, (-0.1, 0.1))
        audio = slot(stations, rng)
        over_s = ft8.SEARCH_S + ft8.SYMBOLS * ft8.SYMBOL_S
        for name, start_s, end_s in (("before", 0.0, ft8.SEARCH_S - 0.5), ("after", over_s + 0.2, over_s + 5.0),
                                     ("within", ft8.SEARCH_S + 3.0, ft8.SEARCH_S + 5.0)):
            with self.subTest(name):
                heard = audio.copy()
                heard[round(start_s * ft8.RATE_HZ):round(end_s * ft8.RATE_HZ)] = 0.0
                decodes = ft8.Decoder().decode(heard)
                self.assertEqual({decode.message.text for decode in decodes}, {station.text for station in stations})
                for decode in decodes:
                    self.assertLessEqual(abs(decode.snr_db + 6), 2, decode.message.text)

    def test_the_steps_that_have_audio_throughout(self):
        rng = np.random.default_rng(17)
        for protocol in (ft8.FT8, ft4.PROTOCOL):
            audio = rng.standard_normal(100_123)
            cut = audio.copy()
            cut[40_123:47_321] = 0.0
            inside = ft8.sounding(audio, protocol)
            # Those whose power the silence changes have none, nor those whose window goes beyond the ends.
            same = (ft8.waterfall(audio, protocol) == ft8.waterfall(cut, protocol)).all(axis=1)
            np.testing.assert_array_equal(ft8.sounding(cut, protocol), inside & same)
            first = np.arange(len(inside)) * protocol.step - protocol.symbol_samples // 2
            np.testing.assert_array_equal(inside, (first >= 0) & (first + 2 * protocol.symbol_samples <= len(audio)))
            for length in (0, 1, 1_919, 1_920, 5_000):
                self.assertEqual(len(ft8.sounding(audio[:length], protocol)),
                                 len(ft8.waterfall(audio[:length], protocol)))

    def test_a_strong_signal_once(self):
        rng = np.random.default_rng(13)
        text, bits = modulator.ft8_message(rng)
        stations = [modulator.Station(text, tuple(bits), 1000.0, 0.0, 10.0)]
        decodes = ft8.Decoder().decode(slot(stations, rng))
        self.assertEqual([decode.message.text for decode in decodes], [text])

    def test_a_hashed_call_sign_from_an_earlier_slot(self):
        rng = np.random.default_rng(14)
        decoder = ft8.Decoder()
        heard = modulator.standard("CQ", "Q1XYZ", "AN12")
        decoder.decode(slot([modulator.Station("CQ Q1XYZ AN12", tuple(heard), 800.0, 0.0, -5.0)], rng))
        later = modulator.nonstandard("Q2ABC/MM", "Q1XYZ", "RR73")
        decodes = decoder.decode(slot([modulator.Station("", tuple(later), 800.0, 0.0, -5.0)], rng))
        self.assertEqual([decode.message.text for decode in decodes], ["<Q1XYZ> Q2ABC/MM RR73"])

    def test_audio_too_short(self):
        self.assertEqual(ft8.Decoder().decode(np.zeros(ft8.RATE_HZ, dtype=np.float32)), [])

    def test_noise_alone(self):
        rng = np.random.default_rng(15)
        decoder = ft8.Decoder()
        for _ in range(4):
            self.assertEqual(decoder.decode(slot([], rng)), [])


if __name__ == "__main__":
    unittest.main()
