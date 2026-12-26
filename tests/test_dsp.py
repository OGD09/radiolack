"""Tests for the DSP building blocks: filter design and the overlap-save FFT
filter, with its frequency shift and rate change."""

import unittest
from unittest import mock

import numpy as np

from radiolack import dsp
from radiolack.dsp import (FftFilter, FilterBank, exact_ratio, kaiser_length, lowpass, rate_ratio, shaped,
                           smooth_numbers)

RNG = np.random.default_rng(7)


def complex_noise(count: int) -> np.ndarray:
    return (RNG.standard_normal(count) + 1j * RNG.standard_normal(count)).astype(np.complex64)


def in_chunks(filter_: FftFilter, samples: np.ndarray, cuts) -> np.ndarray:
    return np.concatenate([filter_.process(chunk) for chunk in np.split(samples, cuts)])


def gain_db(taps: np.ndarray, frequency_hz: float, rate_hz: float) -> float:
    t = np.arange(len(taps)) - (len(taps) - 1) / 2
    return 20 * np.log10(abs(np.sum(taps * np.exp(-2j * np.pi * frequency_hz / rate_hz * t))))


def tone_purity_db(samples: np.ndarray) -> float:
    """The strongest component other than the main one, in dB below it."""
    spectrum = np.abs(np.fft.fft(samples * np.blackman(len(samples)))) ** 2
    peak = int(np.argmax(spectrum))
    others = np.delete(spectrum, np.arange(peak - 8, peak + 9) % len(spectrum))
    return 10 * np.log10(others.max() / spectrum[peak])


class DesignTest(unittest.TestCase):
    def test_lowpass_passes_stops_and_halves_at_its_cutoff(self):
        taps = lowpass(5_000, 1_000, 48_000)
        self.assertEqual(len(taps) % 2, 1)
        self.assertAlmostEqual(gain_db(taps, 0, 48_000), 0.0, places=6)
        self.assertAlmostEqual(gain_db(taps, 4_400, 48_000), 0.0, delta=0.01)
        self.assertAlmostEqual(gain_db(taps, 5_000, 48_000), -6.02, delta=0.1)
        for frequency in (5_550, 7_000, 20_000):
            self.assertLess(gain_db(taps, frequency, 48_000), -69.0)

    def test_shaped_follows_its_response(self):
        taps = shaped(lambda f: np.where(f < 3_000, 2.0, 0.5), 200, 48_000, 60)
        self.assertAlmostEqual(gain_db(taps, 1_000, 48_000), 20 * np.log10(2.0), delta=0.01)
        self.assertAlmostEqual(gain_db(taps, 10_000, 48_000), 20 * np.log10(0.5), delta=0.01)

    def test_kaiser_length_refuses_impossible_transitions(self):
        for transition in (0, -5, 24_000):
            with self.subTest(transition=transition), self.assertRaises(ValueError):
                kaiser_length(60, transition, 48_000)

    def test_smooth_numbers(self):
        self.assertEqual(smooth_numbers(30), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 15, 16, 18, 20, 21,
                                              24, 25, 27, 28, 30])
        self.assertIn(1024, smooth_numbers(1024))

    def test_rate_ratio_is_exact_for_the_usual_rates(self):
        for rate in (250_000, 245_760, 960_000, 1_024_000, 1_400_000, 1_536_000, 1_792_000, 1_800_000,
                     1_920_000, 2_048_000, 2_160_000, 2_400_000, 2_560_000, 2_880_000, 3_200_000):
            with self.subTest(rate=rate):
                up, down = rate_ratio(rate, 48_000)
                self.assertEqual(rate * up / down, 48_000)
                self.assertLessEqual(down, 1024)

    def test_rate_ratio_comes_close_for_other_rates(self):
        for rate in (2_345_678, 1_000_003, 3_199_999):
            with self.subTest(rate=rate):
                up, down = rate_ratio(rate, 48_000)
                self.assertAlmostEqual(rate * up / down / 48_000, 1.0, delta=0.005)
        with self.assertRaises(ValueError):
            rate_ratio(24_000, 48_000)

    def test_exact_ratio_is_exact_or_none(self):
        for rate, target, ratio in ((2_500_000, 38_400, (48, 3125)), (7_000_000, 38_400, (24, 4375)),
                                    (8_000_000, 12_000, (3, 2000)), (912_000, 12_000, (1, 76)),
                                    (48_000, 48_000, (1, 1)), (2_500_000, 38_401, None),
                                    (2_345_678, 48_000, None), (1e12, 1, None)):
            with self.subTest(rate=rate, target=target):
                self.assertEqual(exact_ratio(rate, target, 8192), ratio)
        self.assertIsNone(exact_ratio(2_500_000, 38_400, 3124))
        with self.assertRaises(ValueError):
            exact_ratio(24_000, 48_000, 8192)


class FftFilterTest(unittest.TestCase):
    def test_filters_like_a_convolution_whatever_the_chunks(self):
        taps = RNG.standard_normal(301)
        samples = complex_noise(20_000)
        expected = np.convolve(samples.astype(np.complex128), taps)[:len(samples)]
        for cuts in ([], [1, 2, 3, 4000, 4001, 15000], list(range(0, 20_000, 777))):
            with self.subTest(cuts=cuts[:3]):
                output = in_chunks(FftFilter(taps, 1.0), samples, cuts)
                self.assertEqual(len(output), len(samples))
                np.testing.assert_allclose(output, expected, atol=1e-4 * np.abs(expected).max())

    def test_continues_across_calls_of_every_size(self):
        # Calls of no sample, a few, or that end within a segment, at its
        # edges or beyond: segments that start among the remembered samples
        # and go on into the new ones, short segments among them or after
        # them, whether NumPy transforms in place (NumPy 2) or not (NumPy 1),
        # and whatever the segments' array, not cleared, starts with: NaN
        # here, which the FFT would spread to every bin.
        def uncleared(shape, dtype):
            return np.full(shape, np.nan, dtype)

        for taps, down, tolerance in ((RNG.standard_normal(301), 1, 1e-6), (lowpass(0.08, 0.04, 1.0), 4, 1e-3)):
            probe = FftFilter(taps, 1.0, down=down)
            n, hop = probe._size, probe._size - probe._overlap
            sizes = [0, 1, down - 1, down, down + 1, hop - 1, hop, hop + 1, n - 1, n, n + 1, 2 * n + 3]
            chunks = [int(size) for _ in range(3) for size in RNG.permutation(sizes)]
            samples = complex_noise(sum(chunks))
            expected = np.convolve(samples.astype(np.complex128), taps)[:len(samples)][::down]
            for in_place in sorted({False, dsp._FFT_IN_PLACE}):
                with (self.subTest(down=down, in_place=in_place), mock.patch.object(dsp, "_FFT_IN_PLACE", in_place),
                      mock.patch.object(np, "empty", uncleared)):
                    filter_ = FftFilter(taps, 1.0, down=down)
                    parts = [filter_.process(chunk) for chunk in np.split(samples, np.cumsum(chunks)[:-1])]
                    self.assertEqual({part.dtype for part in parts}, {np.dtype(np.complex64)})
                    output = np.concatenate(parts)
                    self.assertEqual(len(output), len(samples) // down)
                    np.testing.assert_allclose(output, expected[:len(output)], rtol=0,
                                               atol=tolerance * np.abs(expected).max())

    def test_keeps_no_view_of_the_samples_it_is_given(self):
        # A source may fill the same array again with its next block.
        taps = RNG.standard_normal(301)
        samples = complex_noise(6_000)
        expected = np.convolve(samples.astype(np.complex128), taps)[:len(samples)]
        filter_ = FftFilter(taps, 1.0)
        block = np.empty(2_000, np.complex64)
        output = []
        for start in range(0, len(samples), len(block)):
            block[:] = samples[start:start + len(block)]
            output.append(filter_.process(block))
        np.testing.assert_allclose(np.concatenate(output), expected, rtol=0, atol=1e-6 * np.abs(expected).max())

    def test_lowers_the_rate_like_keeping_every_nth_sample(self):
        taps = lowpass(0.08, 0.04, 1.0)
        samples = complex_noise(20_003)
        output = in_chunks(FftFilter(taps, 1.0, down=4), samples, [5, 999, 1003, 12_001])
        self.assertEqual(len(output), 20_003 // 4)
        expected = np.convolve(samples.astype(np.complex128), taps)[:len(samples)][::4]
        np.testing.assert_allclose(output, expected[:len(output)], atol=1e-3 * np.abs(expected).max())

    def test_shifts_down_like_a_mixer_up_to_a_constant_phase(self):
        rate = 2_400_000.0
        taps = lowpass(20_000, 8_000, rate)
        t = np.arange(240_000)
        # The last tone lies past the band's upper edge: it wraps around like in any mixer.
        for shift, offset in ((499_875.0, 1234.5), (500_000.0, 1234.5), (-731_234.5, 1234.5),
                              (1_195_000.0, 10_000.0)):
            with self.subTest(shift=shift):
                samples = np.exp(2j * np.pi * (shift + offset) * t / rate).astype(np.complex64)
                filter_ = FftFilter(taps, rate, down=50)
                filter_.set_shift(shift)
                output = in_chunks(filter_, samples, range(0, len(t), 7_919))
                mixed = samples.astype(np.complex128) * np.exp(-2j * np.pi * shift * t / rate)
                expected = np.convolve(mixed, taps)[:len(t)][::50][:len(output)]
                ratio = output[100:] / expected[100:]
                np.testing.assert_allclose(np.abs(ratio), 1.0, atol=1e-4)
                self.assertLess(np.ptp(np.unwrap(np.angle(ratio))), 1e-3)

    def test_changes_the_rate_by_a_fraction_cleanly(self):
        rate = 2_048_000.0
        up, down = rate_ratio(rate, 48_000)
        self.assertEqual((up, down), (3, 128))
        filter_ = FftFilter(lowpass(20_000, 8_000, rate), rate, up=up, down=down)
        filter_.set_shift(-300_000)
        t = np.arange(400_000)
        samples = np.exp(2j * np.pi * (-300_000 + 2_000) * t / rate).astype(np.complex64)
        output = in_chunks(filter_, samples, range(0, len(t), 7_547))
        self.assertEqual(len(output), len(t) * 3 // 128)
        steady = output[3_000:]
        np.testing.assert_allclose(np.abs(steady), 1.0, atol=1e-3)
        self.assertLess(tone_purity_db(steady), -60.0)
        spectrum = np.abs(np.fft.fft(steady * np.blackman(len(steady))))
        self.assertAlmostEqual(abs(np.fft.fftfreq(len(steady), 1 / 48_000)[np.argmax(spectrum)]), 2_000, delta=10)

    def test_changes_the_rate_by_a_fraction_of_thousands_cleanly(self):
        # A pagers' channel at 2.5 MS/s, exactly at 38.4 kS/s: a segment holds few of its whole outputs' 3,125 samples.
        rate = 2_500_000.0
        up, down = exact_ratio(rate, 38_400, 8192)
        filter_ = FftFilter(lowpass(10_000, 9_200, rate), rate, up=up, down=down)
        filter_.set_shift(-300_123.0)
        t = np.arange(700_000)
        samples = np.exp(2j * np.pi * (-300_123.0 + 2_000) * t / rate).astype(np.complex64)
        output = in_chunks(filter_, samples, range(0, len(t), 83_333))
        self.assertEqual((filter_.output_rate_hz, len(output)), (38_400.0, len(t) // down * up))
        steady = output[1_000:]
        np.testing.assert_allclose(np.abs(steady), 1.0, atol=1e-3)
        self.assertLess(tone_purity_db(steady), -60.0)
        turns = np.unwrap(np.angle(steady)) / (2 * np.pi)
        self.assertAlmostEqual((turns[-1] - turns[0]) / (len(steady) - 1) * 38_400, 2_000, delta=0.01)

    def test_new_taps_keep_the_remembered_samples(self):
        taps = lowpass(0.1, 0.05, 1.0)
        samples = complex_noise(10_000)
        steady, changed = FftFilter(taps, 1.0), FftFilter(taps, 1.0)
        first = np.concatenate((steady.process(samples[:4_000]), steady.process(samples[4_000:])))
        part = changed.process(samples[:4_000])
        changed.set_taps(taps)
        np.testing.assert_allclose(np.concatenate((part, changed.process(samples[4_000:]))), first, atol=1e-6)
        longer = FftFilter(taps, 1.0)
        longer.process(samples[:4_000])
        longer.set_taps(lowpass(0.1, 0.01, 1.0))
        self.assertEqual(len(longer.process(samples[4_000:])), 6_000)

    def test_a_few_samples_filter_alone_as_among_zeros(self):
        # The engine's front filters: 2.4 MS/s to 48 kHz and to WFM's
        # 320 kHz, and 2.048 MS/s to 48 kHz, a fraction; blocks of every
        # size, a few samples or many, the shift changed on the way.
        rng = np.random.default_rng(3)
        for rate, target, cutoff, transition in ((2.4e6, 48e3, 20e3, 8e3), (2.4e6, 320e3, 142.5e3, 35e3),
                                                 (2.048e6, 48e3, 20e3, 8e3)):
            with self.subTest(rate=rate, target=target):
                up, down = rate_ratio(rate, target)
                taps = lowpass(cutoff, transition, rate)
                dense, sparse = FftFilter(taps, rate, up=up, down=down), FftFilter(taps, rate, up=up, down=down)
                for index, (count, few) in enumerate(((80_000, 3), (7, 1), (1, 0), (80_001, 0), (30_000, 3_000),
                                                      (999, 20), (0, 0), (80_000, 20), (50, 3))):
                    if index == 4:
                        dense.set_shift(31_234.5)
                        sparse.set_shift(31_234.5)
                    at = np.unique(rng.integers(0, max(count, 1), few)) if count else np.zeros(0, np.intp)
                    samples = np.zeros(count, np.complex64)
                    samples[at] = complex_noise(len(at))
                    expected = dense.process(samples)
                    got = sparse.process_sparse(count, at, samples[at])
                    self.assertEqual(got.dtype, np.complex64)
                    scale = max(1.0, float(np.abs(expected).max(initial=0)))
                    np.testing.assert_allclose(got, expected, rtol=0, atol=1e-6 * scale)
                # The same point of the stream: what follows filters the same way.
                more = complex_noise(20_000)
                np.testing.assert_allclose(sparse.process(more), dense.process(more), rtol=0, atol=1e-6)

    def test_a_silent_copy_adds_to_the_filter_as_its_samples_add(self):
        taps = lowpass(0.02, 0.01, 1.0)
        filter_, whole = FftFilter(taps, 1.0, up=1, down=5), FftFilter(taps, 1.0, up=1, down=5)
        for f in (filter_, whole):
            f.set_shift(0.013)
        first = complex_noise(10_000)
        filter_.process(first)
        whole.process(first)
        copy = filter_.silent_copy()
        self.assertFalse(np.any(copy._buffer))      # silence, where the filter remembers samples
        self.assertTrue(np.any(filter_._buffer))
        self.assertEqual(copy.shift_hz, 0.013)
        base, extra = complex_noise(10_000), np.zeros(10_000, np.complex64)
        extra[[10, 4_000, 9_999]] = 0.5
        at = np.flatnonzero(extra)
        summed = filter_.process(base) + copy.process_sparse(len(extra), at, extra[at])
        np.testing.assert_allclose(summed, whole.process(base + extra), rtol=0, atol=1e-5)

    def test_other_taps_keep_the_output_s_phase(self):
        # What comes out at 0 Hz stays where it was, the segments' size changing or not, the shift between two bins.
        shift, rate = 123_456.7, 2.4e6
        carrier = np.exp(2j * np.pi * (shift * np.arange(2_000_000) / rate % 1.0)).astype(np.complex64)
        filter_ = FftFilter(lowpass(6e3, 4e3, rate), rate, up=1, down=50)
        filter_.set_shift(shift)
        sizes, settled = [], []
        designs = (None, (8e3, 1e3), (14e3, 9e3), (2.5e3, 600.0), (2.6e3, 600.0), (6e3, 4e3))
        for design, part in zip(designs, np.array_split(carrier, len(designs))):
            if design is not None:
                filter_.set_taps(lowpass(*design, rate))
            sizes.append(filter_._size)
            settled.append(filter_.process(part)[-500:])
        self.assertGreater(len(set(sizes)), 2)
        self.assertEqual(sizes[3], sizes[4])
        for output in settled[1:]:
            np.testing.assert_allclose(output, settled[0][-1], atol=1e-4)

    def test_a_shift_that_moves_keeps_the_output_s_phase(self):
        # A carrier followed from bin to bin, onto a bin's very middle too, turns by what is left of it alone.
        rate, start_hz = 2.4e6, 123_400.0
        filter_ = FftFilter(lowpass(6e3, 4e3, rate), rate, up=1, down=50)
        bin_hz = rate / filter_._size
        moves = np.concatenate((np.arange(60) * 37.0, np.arange(60, 0, -1) * 53.0,
                                (round(start_hz / bin_hz) + np.arange(4)) * bin_hz - start_hz))
        count = 20_000
        shifts = np.repeat(start_hz + moves, count)
        carrier = np.exp(2j * np.pi * np.cumsum(shifts / rate)).astype(np.complex64)
        filter_.set_shift(start_hz + moves[0])
        bins, output = set(), []
        for move, part in zip(moves, np.split(carrier, len(moves))):
            filter_.set_shift(start_hz + move)
            bins.add(filter_._bin_shift)
            output.append(filter_.process(part))
        self.assertGreater(len(bins), 5)
        turned = np.angle(np.concatenate(output)[1:] * np.conj(np.concatenate(output)[:-1])) / (2 * np.pi)
        # The carrier's move reaches the output a filter's delay after the shift's: 3,200 Hz at most until then.
        self.assertLess(np.abs(turned[1000:]).max(), 3_300 / filter_.output_rate_hz)

    def test_refuses_raising_the_rate_and_empty_filters(self):
        with self.assertRaises(ValueError):
            FftFilter(np.ones(3), 1.0, up=2, down=1)
        with self.assertRaises(ValueError):
            FftFilter(np.ones(0), 1.0)


class FilterBankTest(unittest.TestCase):
    def filters(self) -> list[FftFilter]:
        """Channels of several widths and rates, one of which shares no
        segment size with the others, their shifts on or near a bin of every
        size, as a filter runs from the nearest one."""
        made = []
        for shift, cutoff, transition, up, down in ((100_000, 70e3, 55e3, 5, 48), (-349_998.5, 140e3, 110e3, 5, 24),
                                                    (812_500, 35e3, 27e3, 5, 96), (0, 10e3, 5e3, 1, 75)):
            each = FftFilter(lowpass(cutoff, transition, 2.4e6), 2.4e6, up=up, down=down)
            each.set_shift(shift)
            made.append(each)
        return made

    def test_gives_what_each_filter_gives_alone(self):
        samples = complex_noise(200_000)
        bank, alone = FilterBank(self.filters()), self.filters()
        given: list[list[np.ndarray]] = [[] for _ in alone]
        for chunk in np.split(samples, [0, 7, 40, 5_000, 85_000, 85_001, 165_000]):
            for parts, part in zip(given, bank.process(chunk)):
                parts.append(part)
        for parts, each in zip(given, alone):
            with self.subTest(down=each.down):
                output = np.concatenate(parts)
                wanted = each.process(samples)
                self.assertGreater(len(output), 0.98 * len(wanted))
                self.assertLessEqual(len(output), len(wanted))
                # Within what 70 dB of attenuation leave beyond the output's band, which each segment's size cuts.
                np.testing.assert_allclose(output, wanted[:len(output)], atol=1e-3)

    def test_each_filter_tells_the_samples_that_wait_for_a_whole_output(self):
        samples = complex_noise(200_000)
        bank, alone = FilterBank(self.filters()), self.filters()
        together = np.lcm.reduce([each.down for each in alone])     # what the bank's segments advance by
        fed, given = 0, np.zeros((2, len(alone)), int)
        for chunk in np.split(samples, [0, 7, 40, 5_000, 85_000, 85_001, 165_000]):
            fed += len(chunk)
            given[0] += [len(part) for part in bank.process(chunk)]
            given[1] += [len(each.process(chunk)) for each in alone]
            self.assertEqual([each.held for each in bank.filters], [fed % together] * len(alone))
            self.assertEqual([each.held for each in alone], [fed % each.down for each in alone])
            for filters, counts in zip((bank.filters, alone), given):
                self.assertEqual([fed - each.held for each in filters],
                                 [count * each.down // each.up for count, each in zip(counts, filters)])

    def test_moves_one_channel_alone(self):
        samples = complex_noise(160_000)
        bank, still = FilterBank(self.filters()), FilterBank(self.filters())
        bank.process(samples[:80_000])
        still.process(samples[:80_000])
        bank.filters[0].set_shift(110_000)
        moved, kept = bank.process(samples[80_000:]), still.process(samples[80_000:])
        self.assertGreater(np.abs(moved[0] - kept[0]).max(), 0.01)
        for one, other in zip(moved[1:], kept[1:]):
            np.testing.assert_array_equal(one, other)

    def test_the_filters_of_an_earlier_bank_go_on_in_the_next(self):
        # Others join and leave, whose segments differ: each gives what it gives alone since it joined.
        narrow = FftFilter(lowpass(3e3, 600.0, 2.4e6), 2.4e6, up=1, down=125)
        narrow.set_shift(-77_777.7)
        made = [*self.filters(), narrow]
        sets = ([0, 3], [0, 1, 3], [1, 0, 3, 4], [0, 2, 3], [3, 0])
        chunks = iter(np.split(complex_noise(600_000), np.cumsum([40_000, 7, 30_001, 25_000] * 6)[:19]))
        fed: dict[int, list[np.ndarray]] = {}
        given: dict[int, list[np.ndarray]] = {}
        sizes = []
        for channels in sets:
            for number in [each for each in given if each not in channels]:
                del fed[number], given[number]          # it left: one that comes back is a new filter
                made[number] = [*self.filters(), narrow][number]
            bank = FilterBank([made[number] for number in channels])
            sizes.append(bank.filters[0]._size)
            for _ in range(4):
                chunk = next(chunks)
                for number, part in zip(channels, bank.process(chunk)):
                    fed.setdefault(number, []).append(chunk)
                    given.setdefault(number, []).append(part)
        self.assertGreater(len(set(sizes)), 1)
        self.assertEqual(sizes[0], sizes[-1])           # nothing kept of those that left
        for number in (0, 3):
            with self.subTest(number=number):
                self.assertEqual(len(given[number]), 20)
                output = np.concatenate(given[number])
                wanted = [*self.filters(), narrow][number].process(np.concatenate(fed[number]))
                self.assertGreater(len(output), 0.98 * len(wanted))
                np.testing.assert_allclose(output, wanted[:len(output)], atol=1e-3)

    def test_refuses_filters_at_two_points_of_the_samples(self):
        filters = self.filters()
        filters[0].process(complex_noise(5_000))
        self.assertTrue(FilterBank.together(filters))       # the others have taken none: they join it
        filters[1].process(complex_noise(4_000))
        self.assertFalse(FilterBank.together(filters))
        with self.assertRaises(ValueError):
            FilterBank(filters)

    def test_refuses_no_filter_and_two_input_rates(self):
        with self.assertRaises(ValueError):
            FilterBank([])
        with self.assertRaises(ValueError):
            FilterBank([FftFilter(np.ones(3), 48_000), FftFilter(np.ones(3), 96_000)])


if __name__ == "__main__":
    unittest.main()
