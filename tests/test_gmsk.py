"""Tests for AIS's GMSK demodulation (radiolack/plugins/gmsk.py), on the
test modulator's packets (tests/ais_modulator.py) at 48 kS/s: the
Gaussian filters, the carrier's offset found, each method's bits, and the
same bits whatever the blocks."""

import math
import unittest

import numpy as np

from radiolack.plugins import gmsk
from tests import ais_modulator as modulator


def burst(message, offset_hz=0.0, clock_ppm=0.0, training_first=0, lead=480, seed=0):
    """One packet of ``message`` at 48 kS/s, ``offset_hz`` from 0 Hz,
    after ``lead`` samples without it and before as many, over a faint
    noise, 40 dB below it, that keeps every decision off exact zeros."""
    levels = modulator.nrzi(modulator.packet(message, training_first))
    phase = modulator.gmsk(levels, gmsk.RATE_HZ, 0.3 / gmsk.RATE_HZ, clock_ppm)
    phase = phase + 2 * math.pi * offset_hz * np.arange(len(phase)) / gmsk.RATE_HZ
    silence = np.zeros(lead, np.complex128)
    samples = np.concatenate((silence, np.exp(1j * phase), silence))
    rng = np.random.default_rng(seed)
    return samples + 0.01 * (rng.normal(size=len(samples)) + 1j * rng.normal(size=len(samples))) / math.sqrt(2)


def frame_bits(message):
    """What a demodulator's row must hold of ``message``: the start flag,
    its data and FCS stuffed, and the end flag, as data bits."""
    data = modulator.air_order(modulator.payload(message))
    return np.array(list(modulator.FLAG) + modulator.stuffed(data + modulator.fcs(data)) + list(modulator.FLAG),
                    np.uint8)


def holds(row, pattern):
    return row.tobytes().find(pattern.tobytes()) >= 0


def a_message(seed=1):
    rng = np.random.default_rng(seed)
    latitude, longitude = modulator.sea(rng)
    return modulator.position_report(modulator.mmsi(rng), latitude, longitude)


class GaussianTapsTest(unittest.TestCase):
    def test_unit_gain_and_symmetry(self):
        for bt in (0.4, 0.5):
            with self.subTest(bt=bt):
                taps = gmsk.gaussian_taps(bt)
                self.assertAlmostEqual(taps.sum(), 1.0)
                np.testing.assert_allclose(taps, taps[::-1])
                self.assertEqual(int(np.argmax(taps)), len(taps) // 2)

    def test_a_narrower_filter_spreads_further(self):
        wide, narrow = gmsk.gaussian_taps(0.5), gmsk.gaussian_taps(0.4)
        self.assertLess(narrow[len(narrow) // 2], wide[len(wide) // 2])


class FrequencyCorrectionTest(unittest.TestCase):
    def test_the_offset_is_found_within_half_a_bin(self):
        message = a_message()
        for offset_hz in (-1_500.0, -320.0, 0.0, 740.0, 1_900.0):
            with self.subTest(offset_hz=offset_hz):
                correction = gmsk.FrequencyCorrection()
                samples = burst(message, offset_hz, lead=0)
                found = []
                for start in range(0, len(samples), 480):
                    correction.process(samples[start:start + 480])
                    found += correction.offsets_hz
                # The windows that lie within the burst alone.
                middle = np.array(found[4:-4])
                self.assertLessEqual(float(np.max(np.abs(middle - offset_hz))), 50.0)

    def test_the_samples_keep_their_place(self):
        correction = gmsk.FrequencyCorrection()
        samples = burst(a_message(), 600.0)
        out = np.concatenate([correction.process(samples[start:start + 333])
                              for start in range(0, len(samples), 333)])
        self.assertEqual(correction.delay, (gmsk.CORRECTION_SIZE - gmsk.CORRECTION_HOP) // 2)
        # The samples held back for their window's end, never more than a hop besides.
        self.assertLessEqual(len(samples) - correction.delay - gmsk.CORRECTION_HOP, len(out))
        self.assertLessEqual(len(out), len(samples) - correction.delay)
        # The samples come out in their place, their magnitude unchanged.
        np.testing.assert_allclose(np.abs(out), np.abs(samples[:len(out)]))

    def test_alternating_bits_keep_the_offset(self):
        # A run of zeros, as static data's padding sends, alternates the levels: a strong line at twice the
        # offset and others every 4,800 Hz, which must not move the estimate by 2,400 Hz.
        levels = [(-1) ** index for index in range(400)]
        phase = modulator.gmsk(levels, gmsk.RATE_HZ)
        for offset_hz in (-1_500.0, -926.0, 926.0, 1_500.0):
            with self.subTest(offset_hz=offset_hz):
                samples = np.exp(1j * (phase + 2 * math.pi * offset_hz * np.arange(len(phase)) / gmsk.RATE_HZ))
                correction = gmsk.FrequencyCorrection()
                correction.process(samples)
                found = np.array(correction.offsets_hz[4:-4])
                self.assertLessEqual(float(np.max(np.abs(found - offset_hz))), 50.0)

    def test_a_short_call_waits(self):
        correction = gmsk.FrequencyCorrection()
        self.assertEqual(len(correction.process(np.ones(100, np.complex128))), 0)
        self.assertEqual(len(correction.process(np.ones(0, np.complex128))), 0)

    def test_an_uneven_window_is_refused(self):
        with self.assertRaises(ValueError):
            gmsk.FrequencyCorrection(hop=81)


class DemodulatorTest(unittest.TestCase):
    def test_every_method_reads_the_frame(self):
        message = a_message(2)
        expected = frame_bits(message)
        for methods in (("fm",), ("coherent",), gmsk.METHODS):
            for offset_hz, clock_ppm, training_first in ((0.0, 0.0, 0), (900.0, 50.0, 1), (-1_200.0, -50.0, 0)):
                with self.subTest(methods=methods, offset_hz=offset_hz):
                    demodulator = gmsk.Demodulator(methods)
                    bits = demodulator.process(burst(message, offset_hz, clock_ppm, training_first))
                    self.assertEqual(bits.shape[0], len(demodulator.streams))
                    self.assertEqual(len(demodulator.streams), gmsk.SAMPLES_PER_BIT * len(methods))
                    self.assertEqual({method for method, _ in demodulator.streams}, set(methods))
                    self.assertEqual(demodulator.bits_out, bits.shape[1])
                    for method in methods:
                        rows = [row for row, (each, _) in zip(bits, demodulator.streams) if each == method]
                        self.assertTrue(any(holds(row, expected) for row in rows), method)

    def test_any_block_size_gives_the_same_bits(self):
        samples = np.concatenate((burst(a_message(3), 400.0), burst(a_message(4), -700.0)))
        whole = gmsk.Demodulator().process(samples)
        for size in (1, 97, 480, 1_601):
            with self.subTest(size=size):
                demodulator = gmsk.Demodulator()
                parts = [demodulator.process(samples[start:start + size]) for start in range(0, len(samples), size)]
                np.testing.assert_array_equal(np.concatenate(parts, axis=1), whole)

    def test_unknown_methods_are_refused(self):
        for methods in ((), ("fm", "viterbi")):
            with self.subTest(methods=methods), self.assertRaises(ValueError):
                gmsk.Demodulator(methods)


if __name__ == "__main__":
    unittest.main()
