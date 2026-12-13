"""Tests for the modulators (radiolack/modulate.py,
docs/design/outputs-and-transmit.md, Part 3, The modulators): every
output read back through Radiolack's own demodulators (demod.py), NFM,
USB, LSB and AM, into the tests' own arrays: the audio as sent, the
CTCSS tone and the 1750 Hz burst at their frequencies, the CW's call
sign by its timing, the occupied band within the mode's and the other
sideband's suppression. Nothing here goes through ``transmit.request``
or reaches a device: the modulators' output is an array that the
demodulators read. The call sign is fictitious, under the Q prefix."""

import ast
import math
import unittest
from pathlib import Path

import numpy as np

from radiolack import demod, modulate

CENTRE_HZ = 145_000_000.0
RATE_HZ = 96_000.0
OFFSET_HZ = 10_000.0
AUDIO_HZ = modulate.AUDIO_RATE_HZ
SETTLE = 6_000                      # samples of the received audio left out while the demodulator settles
WIDTHS_HZ = {"NFM": 12_500.0, "USB": 2_700.0, "LSB": 2_700.0, "AM": 8_000.0}
CALL_SIGN = "QX0ABC"


def voice(seconds: float = 3.0, level: float = 0.3, seed: int = 1) -> np.ndarray:
    """A voice's stand-in at 12 kHz: noise from 400 to 2500 Hz, its peak
    ``level``, in syllables three times a second."""
    count = round(seconds * AUDIO_HZ)
    spectrum = np.fft.rfft(np.random.default_rng(seed).standard_normal(count))
    frequencies = np.fft.rfftfreq(count, 1 / AUDIO_HZ)
    spectrum[(frequencies < 400) | (frequencies > 2_500)] = 0
    audio = np.fft.irfft(spectrum, count)
    audio *= 0.3 + 0.7 * np.abs(np.sin(2 * np.pi * 3 * np.arange(count) / AUDIO_HZ))
    return audio * level / np.max(np.abs(audio))


def tone(frequency_hz: float, seconds: float = 2.0, level: float = 0.3) -> np.ndarray:
    return level * np.sin(2 * np.pi * frequency_hz * np.arange(round(seconds * AUDIO_HZ)) / AUDIO_HZ)


def received(samples: np.ndarray, mode: str, rate_hz: float = RATE_HZ, offset_hz: float = OFFSET_HZ,
             tap: list | None = None) -> np.ndarray:
    """The audio at 12 kHz that demod's ``mode`` gives for ``samples``, the
    squelch open, the VFO on the offset; the channel before the detector
    into ``tap``."""
    demodulator = demod.Demodulator()
    settings = demod.DemodSettings(CENTRE_HZ + offset_hz, mode, WIDTHS_HZ[mode], squelch_db=-160.0,
                                   squelch_auto=False)
    block = round(rate_hz / 10)
    audio = []
    for start in range(0, len(samples), block):
        _, pcm = demodulator.process(samples[start:start + block], CENTRE_HZ, rate_hz,
                                           settings, None, True, None if tap is None else tap.append)
        audio.append(pcm)
    return np.concatenate(audio).astype(np.float64) / 32768


def similarity(sent: np.ndarray, heard: np.ndarray) -> float:
    """The correlation of ``heard`` with ``sent``, once aligned: the whole
    samples' delay by their cross-correlation, the fraction of a sample
    left by the slope of their cross-spectrum's phase."""
    size = len(sent) + len(heard)
    cross = np.fft.irfft(np.conj(np.fft.rfft(sent, size)) * np.fft.rfft(heard, size), size)
    lag = int(np.argmax(np.abs(cross[:len(heard)])))
    reference = sent[SETTLE:len(heard) - lag - 1_000]
    got = heard[lag + SETTLE:lag + SETTLE + len(reference)]
    spectrum_sent, spectrum_heard = np.fft.rfft(reference), np.fft.rfft(got)
    frequencies = np.fft.rfftfreq(len(reference), 1 / AUDIO_HZ)
    product = spectrum_heard * np.conj(spectrum_sent)
    weight = np.abs(product)
    delay = np.sum(weight * frequencies * np.angle(product)) / np.sum(weight * frequencies ** 2) / (2 * np.pi)
    aligned = np.fft.irfft(spectrum_heard * np.exp(-2j * np.pi * frequencies * delay), len(got))
    return float(np.dot(reference, aligned) / np.sqrt(np.dot(reference, reference) * np.dot(aligned, aligned)))


def spectrum(samples: np.ndarray, rate_hz: float, offset_hz: float) -> tuple[np.ndarray, np.ndarray]:
    """The power of ``samples`` under a Hann window, and each bin's
    frequency from the offset."""
    power = np.abs(np.fft.fft(samples * np.hanning(len(samples)))) ** 2
    return power, np.fft.fftfreq(len(samples), 1 / rate_hz) - offset_hz


def strongest_hz(audio: np.ndarray) -> float:
    power = np.abs(np.fft.rfft(audio * np.hanning(len(audio))))
    return float(np.fft.rfftfreq(len(audio), 1 / AUDIO_HZ)[int(np.argmax(power))])


def amplitude_at(audio: np.ndarray, frequency_hz: float, rate_hz: float = AUDIO_HZ) -> float:
    """The amplitude of ``audio``'s component at ``frequency_hz``."""
    turns = np.exp(-2j * np.pi * frequency_hz * np.arange(len(audio)) / rate_hz)
    return float(2 * abs(np.mean(audio * turns)))


class AdvancedTest(unittest.TestCase):
    def test_its_defaults_are_the_fixed_chain(self):
        self.assertEqual(modulate.ADVANCED, modulate.Advanced("Light", 0.0, 0.0, 2_500.0))

    def test_refuses_what_its_settings_do_not_offer(self):
        for wrong in ({"compression": "Heavy"}, {"bass_db": 6.5}, {"treble_db": -7}, {"bass_db": "3"},
                      {"treble_db": float("nan")}, {"deviation_hz": 3_000.0}):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                modulate.Advanced(**wrong)


class ChainTest(unittest.TestCase):
    def test_without_compression_it_keeps_the_level_within_its_band(self):
        chain = modulate.Chain("USB", modulate.Advanced(compression="Off"))
        for frequency_hz, expected in ((1_000.0, 0.2), (100.0, 0.0), (4_000.0, 0.0)):
            with self.subTest(frequency_hz=frequency_hz):
                output = chain.process(tone(frequency_hz, 1.0, 0.2))[3_000:]
                self.assertAlmostEqual(amplitude_at(output, frequency_hz), expected, delta=0.01)
        # FM's band reaches 3 kHz, SSB's 2.7 kHz.
        fm, ssb = modulate.Chain("NFM", modulate.Advanced(compression="Off")), modulate.Chain(
            "LSB", modulate.Advanced(compression="Off"))
        self.assertGreater(amplitude_at(fm.process(tone(2_850.0, 1.0, 0.2))[3_000:], 2_850.0), 0.18)
        self.assertLess(amplitude_at(ssb.process(tone(2_850.0, 1.0, 0.2))[3_000:], 2_850.0), 0.06)

    def test_bass_and_treble_shape_the_voice(self):
        def gain_db(advanced, frequency_hz):
            output = modulate.Chain("USB", advanced).process(tone(frequency_hz, 1.0, 0.1))[3_000:]
            return 20 * math.log10(amplitude_at(output, frequency_hz) / 0.1)

        flat = modulate.Advanced(compression="Off")
        bass, treble = modulate.Advanced("Off", bass_db=6.0), modulate.Advanced("Off", treble_db=-6.0)
        self.assertGreater(gain_db(bass, 400.0), 3.0)
        self.assertLess(abs(gain_db(bass, 2_000.0)), 0.5)
        self.assertLess(gain_db(treble, 2_500.0), -2.5)
        self.assertLess(abs(gain_db(treble, 500.0)), 0.5)
        self.assertLess(abs(gain_db(flat, 1_000.0)), 0.2)

    def test_its_level_rises_slowly_and_falls_quickly(self):
        # A loud voice, then a quiet one, then the loud one again: the gain rises over seconds towards the
        # target, falls within milliseconds, and the output never exceeds full scale.
        loud, quiet = tone(1_000.0, 1.0, 1.0), tone(1_000.0, 4.0, 0.03)
        for compression, rise_db in (("Light", 12.0), ("Strong", 18.0)):
            with self.subTest(compression=compression):
                chain = modulate.Chain("NFM", modulate.Advanced(compression=compression))
                output = chain.process(np.concatenate((loud, quiet, loud)))
                start = len(loud) + chain.delay
                first = amplitude_at(output[start + 600:start + 1_800], 1_000.0)
                settled = amplitude_at(output[start + 42_000:start + 47_000], 1_000.0)
                self.assertGreater(20 * math.log10(settled / 0.03), rise_db)
                self.assertGreater(settled / first, 2.0)        # slow to rise: far from its end at first
                self.assertLessEqual(float(np.max(np.abs(output))), 1.0)
                start += len(quiet)
                peaks = [float(np.max(np.abs(output[start + at:start + at + 12]))) for at in (120, 1_200)]
                self.assertLess(peaks[0], 0.75)                 # quick to fall: within 10 ms
                # Compression's ratio: the level's distance to the target divided by it.
                ratio = modulate.COMPRESSION_RATIOS[compression]
                expected_db = modulate.TARGET_DB * (1 - 1 / ratio)       # a tone at full scale, 0 dB
                self.assertAlmostEqual(20 * math.log10(peaks[1]), expected_db, delta=0.5)
        # Without compression, the quiet voice stays quiet.
        output = modulate.Chain("NFM", modulate.Advanced(compression="Off")).process(np.concatenate((loud, quiet)))
        self.assertAlmostEqual(amplitude_at(output[-24_000:], 1_000.0), 0.03, delta=0.002)

    def test_takes_blocks_as_one_stream(self):
        audio = voice(1.0)
        whole = modulate.Chain("USB").process(audio)
        chain = modulate.Chain("USB")
        blocks = np.concatenate([chain.process(audio[start:start + 240]) for start in range(0, len(audio), 240)])
        self.assertTrue(np.allclose(whole, blocks, atol=1e-6))


class ReadBackTest(unittest.TestCase):
    def test_every_mode_reads_back_as_the_audio_sent(self):
        audio = voice()
        for mode in modulate.MODES:
            with self.subTest(mode=mode):
                samples = modulate.transmission(audio, mode, RATE_HZ, OFFSET_HZ)
                self.assertGreater(similarity(audio, received(samples, mode)), 0.97)
                self.assertLessEqual(float(np.max(np.abs(samples))), 1.0 + 1e-5)

    def test_fm_s_deviation_is_the_one_set(self):
        # The NFM demodulator's full scale is 5 kHz of deviation; a tone at 1 kHz, where the pre-emphasis and
        # the de-emphasis are unit, reads back at its share of the deviation set.
        for deviation_hz in modulate.DEVIATIONS_HZ:
            with self.subTest(deviation_hz=deviation_hz):
                samples = modulate.transmission(tone(1_000.0, level=0.3), "NFM", RATE_HZ, OFFSET_HZ,
                                                modulate.Advanced(deviation_hz=deviation_hz))
                heard = received(samples, "NFM")[SETTLE:SETTLE + 12_000]
                self.assertAlmostEqual(amplitude_at(heard, 1_000.0), 0.3 * deviation_hz / demod.MAX_DEVIATION_HZ,
                                       delta=0.01)
        # A constant envelope, whatever the audio.
        samples = modulate.transmission(voice(level=1.0), "NFM", RATE_HZ, OFFSET_HZ)
        self.assertTrue(np.allclose(np.abs(samples), 1.0, atol=1e-4))

    def test_reads_back_at_a_receiver_s_rate_and_offset(self):
        rate_hz, offset_hz = 2_048_000.0, -300_000.0
        audio = voice(2.0)
        for mode in ("NFM", "LSB"):
            with self.subTest(mode=mode):
                samples = modulate.transmission(audio, mode, rate_hz, offset_hz)
                self.assertAlmostEqual(len(samples) / rate_hz, len(audio) / AUDIO_HZ, delta=0.05)
                self.assertGreater(similarity(audio, received(samples, mode, rate_hz, offset_hz)), 0.97)

    def test_takes_blocks_as_one_stream(self):
        audio = voice(1.0)
        for mode in modulate.MODES:
            with self.subTest(mode=mode):
                whole = modulate.transmission(audio, mode, RATE_HZ, OFFSET_HZ)
                one = modulate.modulator(mode, RATE_HZ, OFFSET_HZ)
                blocks = [one.process(audio[start:start + 240]) for start in range(0, len(audio), 240)]
                streamed = np.concatenate((*blocks, one.end()))
                self.assertEqual(len(streamed), len(whole))
                self.assertTrue(np.allclose(whole, streamed, atol=2e-3))


class OccupiedBandTest(unittest.TestCase):
    """The occupied band, which holds 99% of the power, within the
    mode's, however loud the audio: a voice three times beyond full scale,
    clipped."""

    loud = staticmethod(lambda: np.clip(3 * voice(level=1.0), -1.0, 1.0))

    def occupied_hz(self, samples, rate_hz=RATE_HZ, offset_hz=OFFSET_HZ):
        """The narrowest band about the offset that holds 99% of the power."""
        power, frequencies = spectrum(samples, rate_hz, offset_hz)
        order = np.argsort(np.abs(frequencies))
        held = np.cumsum(power[order]) / power.sum()
        return 2 * float(np.abs(frequencies[order][np.searchsorted(held, 0.99)]))

    def test_fm_within_carson_s_band(self):
        for deviation_hz, band_hz in ((2_500.0, 11_000.0), (5_000.0, 16_000.0)):
            with self.subTest(deviation_hz=deviation_hz):
                samples = modulate.transmission(self.loud(), "NFM", RATE_HZ, OFFSET_HZ,
                                                modulate.Advanced(deviation_hz=deviation_hz), tone_hz=88.5)
                self.assertLess(self.occupied_hz(samples), band_hz)
                steps = np.angle(samples[1:] * np.conj(samples[:-1])) * RATE_HZ / (2 * np.pi) - OFFSET_HZ
                self.assertLess(float(np.max(np.abs(steps))), deviation_hz * 1.01)

    def test_ssb_within_its_sideband_the_other_suppressed(self):
        for mode, side in (("USB", 1), ("LSB", -1)):
            with self.subTest(mode=mode):
                samples = modulate.transmission(self.loud(), mode, RATE_HZ, OFFSET_HZ)
                power, frequencies = spectrum(samples, RATE_HZ, OFFSET_HZ)
                within = (side * frequencies >= 0) & (side * frequencies <= 2_700.0)
                self.assertGreater(power[within].sum() / power.sum(), 0.99)
                wanted = power[(side * frequencies > 200) & (side * frequencies < 2_800)].sum()
                other = power[(side * frequencies < -200) & (side * frequencies > -2_800)].sum()
                self.assertLess(10 * math.log10(other / wanted), -40.0)

    def test_am_within_6_khz_at_90_percent_at_most(self):
        samples = modulate.transmission(self.loud(), "AM", RATE_HZ, OFFSET_HZ)
        self.assertLess(self.occupied_hz(samples), 6_000.0)
        steady = np.abs(samples[int(RATE_HZ):-int(RATE_HZ)])
        carrier = 1 / (1 + modulate.AM_DEPTH)
        self.assertLessEqual(float(np.max(steady)), 1.0 + 1e-5)
        self.assertGreaterEqual(float(np.min(steady)), carrier * (1 - modulate.AM_DEPTH) - 0.01)

    def test_nothing_beyond_the_channel_at_a_receiver_s_rate(self):
        # At 2.4 MS/s, 300 kHz off the centre: what lies beyond 25 kHz of the offset, the step up's images
        # included, 60 dB under the whole at least.
        rate_hz, offset_hz = 2_400_000.0, 300_000.0
        for mode in modulate.MODES:
            with self.subTest(mode=mode):
                samples = modulate.transmission(self.loud()[:12_000], mode, rate_hz, offset_hz)
                power, frequencies = spectrum(samples, rate_hz, offset_hz)
                self.assertLess(10 * math.log10(power[np.abs(frequencies) > 25_000].sum() / power.sum()), -60.0)


class ToneTest(unittest.TestCase):
    def test_the_ctcss_tone_at_its_share_of_the_deviation(self):
        channel: list = []
        samples = modulate.transmission(voice(), "NFM", RATE_HZ, OFFSET_HZ, tone_hz=88.5)
        audio = received(samples, "NFM", tap=channel)
        joined = np.concatenate(channel)
        # The discriminator's frequency, before the receiver's high-pass that takes tones away.
        frequency = np.angle(joined[1:] * np.conj(joined[:-1])) * demod.CHANNEL_RATE_HZ / (2 * np.pi)
        steady = frequency[round(demod.CHANNEL_RATE_HZ / 2):-round(demod.CHANNEL_RATE_HZ / 2)]
        power = np.abs(np.fft.rfft((steady - steady.mean()) * np.hanning(len(steady))))
        bins = np.fft.rfftfreq(len(steady), 1 / demod.CHANNEL_RATE_HZ)
        low = bins < 300
        self.assertAlmostEqual(float(bins[low][np.argmax(power[low])]), 88.5, delta=0.5)
        share = amplitude_at(steady, 88.5, demod.CHANNEL_RATE_HZ) / modulate.DEVIATIONS_HZ[0]
        self.assertAlmostEqual(share, modulate.TONE_SHARE, delta=0.01)
        # The voice still reads back, the tone gone from the audio.
        self.assertGreater(similarity(voice(), audio), 0.97)
        self.assertLess(amplitude_at(audio[SETTLE:], 88.5), 0.002)

    def test_the_1750_hz_burst(self):
        one = modulate.FmModulator(RATE_HZ, OFFSET_HZ)
        samples = np.concatenate([one.process(np.zeros(240), burst=True) for _ in range(100)])
        heard = received(samples, "NFM")[SETTLE:]
        self.assertAlmostEqual(strongest_hz(heard), modulate.BURST_HZ, delta=1.0)
        # Its share of the deviation after the pre-emphasis, which the receiver's de-emphasis takes away.
        corner = 1 / (2 * math.pi * demod.DEEMPHASIS_S)
        deemphasis = math.sqrt((1 + (demod.DEEMPHASIS_REFERENCE_HZ / corner) ** 2)
                               / (1 + (modulate.BURST_HZ / corner) ** 2))
        self.assertAlmostEqual(amplitude_at(heard, modulate.BURST_HZ), deemphasis * modulate.BURST_SHARE
                               * modulate.DEVIATIONS_HZ[0] / demod.MAX_DEVIATION_HZ, delta=0.01)

    def test_the_standard_tones(self):
        self.assertEqual(len(modulate.CTCSS_TONES_HZ), 50)
        self.assertEqual(list(modulate.CTCSS_TONES_HZ), sorted(set(modulate.CTCSS_TONES_HZ)))
        self.assertEqual((modulate.CTCSS_TONES_HZ[0], modulate.CTCSS_TONES_HZ[-1]), modulate.TONE_RANGE_HZ)


def morse_read(audio: np.ndarray, pitch_hz: float, speed_wpm: int) -> str:
    """The characters of keyed audio at ``pitch_hz``, by their timing: the
    tone's level over 5 ms, keyed above half its highest, each run of
    tone or silence counted in dots."""
    window = 60                     # 5 ms: whole periods of twice the pitch, which the mixing leaves
    turns = np.exp(-2j * np.pi * pitch_hz * np.arange(len(audio)) / AUDIO_HZ)
    level = np.abs(np.convolve(audio * turns, np.ones(window) / window, "same"))
    keyed = level > level.max() / 2
    edges = np.flatnonzero(np.diff(keyed.astype(np.int8))) + 1
    runs = np.diff(np.concatenate(([0], edges, [len(keyed)])))
    states = keyed[np.concatenate(([0], edges))]
    dot = 1.2 / speed_wpm * AUDIO_HZ
    letters = {code: letter for letter, code in modulate.MORSE.items()}
    text, signs = "", ""
    for state, run in zip(states.tolist(), (runs / dot).tolist()):
        if state:
            signs += "." if run < 2 else "-"
        elif signs and run >= 2:
            text, signs = text + letters[signs], ""
    return text + (letters[signs] if signs else "")


class MorseTest(unittest.TestCase):
    def test_its_timing(self):
        speed_wpm, pitch_hz = 20, 800.0
        audio = modulate.morse("E", speed_wpm, pitch_hz, level=0.5)
        dot = 1.2 / speed_wpm
        half = modulate.CW_EDGE_S / 2
        self.assertAlmostEqual(len(audio) / AUDIO_HZ, dot + 2 * half, delta=2 / AUDIO_HZ)
        self.assertAlmostEqual(float(np.max(np.abs(audio))), 0.5, delta=0.01)
        self.assertEqual(float(audio[0]), 0.0)
        self.assertEqual(morse_read(modulate.morse(CALL_SIGN + "/P", 25, 600.0), 600.0, 25), CALL_SIGN + "/P")

    def test_reads_back_through_the_voice_s_modulators(self):
        for mode, pitch_hz in (("NFM", 800.0), ("USB", 800.0), ("LSB", 800.0), ("AM", 1_000.0)):
            with self.subTest(mode=mode):
                audio = np.concatenate((np.zeros(SETTLE), modulate.morse(CALL_SIGN, 20, pitch_hz), np.zeros(1_200)))
                heard = received(modulate.transmission(audio, mode, RATE_HZ, OFFSET_HZ), mode)[SETTLE // 2:]
                self.assertEqual(morse_read(heard, pitch_hz, 20), CALL_SIGN)

    def test_refuses_what_its_settings_do_not_take(self):
        for arguments in (("",), ("qx0abc",), ("QX0-ABC",), (CALL_SIGN, 14), (CALL_SIGN, 31), (CALL_SIGN, 20.0),
                          (CALL_SIGN, 20, 500.0), (CALL_SIGN, 20, 1_100.0), (CALL_SIGN, 20, 800.0, 0.0),
                          (CALL_SIGN, 20, 800.0, 1.5)):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                modulate.morse(*arguments)


class RefusalTest(unittest.TestCase):
    def test_refuses_what_it_cannot_make(self):
        refused = (
            lambda: modulate.modulator("CW", RATE_HZ),
            lambda: modulate.modulator("WFM", RATE_HZ),
            lambda: modulate.modulator("USB", RATE_HZ, tone_hz=88.5),
            lambda: modulate.FmModulator(RATE_HZ, deviation_hz=3_000.0),
            lambda: modulate.FmModulator(RATE_HZ, tone_hz=300.0),
            lambda: modulate.FmModulator(12_000.0),
            lambda: modulate.FmModulator(float("nan")),
            lambda: modulate.FmModulator(RATE_HZ, 43_000.0),
            lambda: modulate.SsbModulator(RATE_HZ, float("inf")),
            lambda: modulate.AmModulator(RATE_HZ, -46_000.0),
            lambda: modulate.Chain("DRM"),
            lambda: modulate.SsbModulator(RATE_HZ).process(np.array([0.0, float("nan")])),
            lambda: modulate.AmModulator(RATE_HZ).process(np.zeros((2, 3))),
        )
        for index, call in enumerate(refused):
            with self.subTest(index=index), self.assertRaises(ValueError):
                call()

    def test_empty_audio_makes_nothing(self):
        for mode in modulate.MODES:
            self.assertEqual(len(modulate.modulator(mode, RATE_HZ).process(np.zeros(0))), 0)


class PureTest(unittest.TestCase):
    def test_imports_nothing_that_reaches_a_device(self):
        # Pure functions of arrays: the standard library's mathematics, NumPy and the filters alone.
        tree = ast.parse(Path(modulate.__file__).read_text(encoding="utf-8"))
        modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                modules.add(("." * node.level) + (node.module or ""))
        self.assertEqual(modules, {"__future__", "math", "collections.abc", "dataclasses", "typing", "numpy",
                                   ".dsp"})


if __name__ == "__main__":
    unittest.main()
