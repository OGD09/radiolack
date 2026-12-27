"""Tests for the weather fax's decoding blocks (radiolack/plugins/fax.py),
on the test modulator's made-up charts."""

import unittest
from unittest import mock

import numpy as np

from radiolack.plugins import fax
from tests import fax_modulator as modulator
from tests.fax_modulator import Scene, Transmission

RATE_HZ = fax.CHANNEL_RATE_HZ


def sent(lines=60, level_db=20.0, start_s=1.0, **options):
    index = options.get("index", 576)
    pixels = modulator.chart(np.random.default_rng(lines), lines, index)
    return Transmission(pixels, round(start_s * RATE_HZ), level_db, **options)


def scene(*transmissions, tail_s=2.0, resting=None):
    last = max(each.end(RATE_HZ) for each in transmissions)
    return Scene(RATE_HZ, list(transmissions), 3, last + round(tail_s * RATE_HZ), resting)


def decode(source, size=12_000, start=0, decoder=None):
    """A scene's charts, in blocks of ``size`` samples from ``start``, the
    one that its end cuts short included."""
    decoder = decoder or fax.FaxDecoder()
    charts = []
    for first in range(start, source.end, size):
        charts += decoder.process(source.block(first, size))
    return charts + decoder.finish()


def off(chart, transmission):
    """How many pixels of 1,810 a chart's first line is from the one sent."""
    first_s = transmission.start / RATE_HZ + transmission.first_line_s
    return (chart.start_s - first_s) / transmission.line_s * 1810


class FramedTest(unittest.TestCase):
    """Charts started, framed and ended by their tones."""

    def check(self, chart, transmission, points=5):
        self.assertEqual((chart.found, chart.speed, chart.index, chart.framed, chart.ended, chart.complete),
                         ("tones", transmission.speed, transmission.index, True, "tone", True))
        self.assertAlmostEqual(chart.lines, len(transmission.pixels), delta=1)
        self.assertLess(abs(off(chart, transmission)), points)
        self.assertEqual(chart.pixels.shape, (chart.lines, fax.width(chart.index)))

    def test_joined_during_the_start_tone(self):
        # The phasing's search then holds lines that are the tone's.
        each = sent(60, speed=240, start_s=0.0)
        for part in range(12):
            with self.subTest(part=part):
                joined_s = 2 + part / 4
                charts = decode(scene(each), size=1200, start=round(joined_s * RATE_HZ))
                self.assertEqual([chart.framed for chart in charts], [True])
                charts[0].start_s += joined_s
                self.assertLess(abs(off(charts[0], each)), 5)

    def test_every_speed_and_index(self):
        for speed, index, duty in ((60, 576, 0.5), (90, 576, 0.05), (120, 576, 0.05), (120, 288, 0.5),
                                   (240, 576, 0.05)):
            with self.subTest(speed=speed, index=index, duty=duty):
                each = sent(speed // 2, speed=speed, index=index, duty=duty)
                charts = decode(scene(each))
                self.assertEqual(len(charts), 1)
                self.check(charts[0], each)

    def test_weak_and_off_its_frequency(self):
        each = sent(level_db=3.0, offset_hz=-50.0, clock_ppm=-30.0)
        charts = decode(scene(each))
        self.assertEqual(len(charts), 1)
        self.check(charts[0], each)
        self.assertAlmostEqual(charts[0].tuning_hz, -50.0, delta=20.0)

    def test_the_image_is_the_one_sent(self):
        # 425 Hz as Germany's service: the phasing gives the levels.
        for deviation_hz in (400.0, 425.0):
            with self.subTest(deviation_hz=deviation_hz):
                each = sent(100, level_db=40.0, offset_hz=40.0, deviation_hz=deviation_hz)
                chart, = decode(scene(each))
                received, pixels = chart.pixels, each.pixels
                self.assertGreater((received[pixels == 0] < 128).mean(), 0.999)
                self.assertGreater((received[pixels == 255] >= 128).mean(), 0.999)
                for grey in modulator.GREYS[1:-1]:
                    self.assertAlmostEqual(received[pixels == grey].mean(), grey, delta=5)

    def test_blocks_of_any_size_give_the_same_chart(self):
        source = scene(sent())
        whole, = decode(source, source.end)
        # The noise comes from each block's start: the same samples, cut otherwise.
        samples = source.block(0, source.end)
        decoder, charts = fax.FaxDecoder(), []
        for first in range(0, len(samples), 4_567):
            charts += decoder.process(samples[first:first + 4_567])
        self.assertEqual(len(charts), 1)
        self.assertTrue(np.array_equal(charts[0].pixels, whole.pixels))

    def test_one_after_another(self):
        first = sent(60, after_s=0.0)
        second = sent(80, start_s=first.end(RATE_HZ) / RATE_HZ)
        charts = decode(scene(first, second))
        self.assertEqual(len(charts), 2)
        self.check(charts[0], first)
        self.check(charts[1], second)

    def test_without_its_stop_a_chart_ends_at_the_next_start(self):
        first = sent(60, stop_s=0.0, after_s=0.0)
        second = sent(60, start_s=first.end(RATE_HZ) / RATE_HZ)
        charts = decode(scene(first, second))
        self.assertEqual([(chart.ended, chart.complete) for chart in charts], [("next", True), ("tone", True)])
        self.assertAlmostEqual(charts[0].lines, 60, delta=1)

    def test_phasing_alone_starts_a_chart(self):
        each = sent(60, start_s=0.0)
        each.start_s = 0.0          # the station's tone missed
        chart, = decode(scene(each))
        self.assertEqual((chart.found, chart.index, chart.framed, chart.complete), ("phasing", 576, True, True))

    def test_without_phasing_a_chart_is_not_framed(self):
        each = sent(100, phasing_s=0.0)
        chart, = decode(scene(each))
        self.assertEqual((chart.found, chart.framed, chart.complete), ("tones", False, False))
        # Begun half a minute after the tone, as if the phasing had been there.
        self.assertAlmostEqual(chart.lines, 40, delta=2)

    def test_speed_and_index_imposed(self):
        chart, = decode(scene(sent(60)), decoder=fax.FaxDecoder(speed=120, index=288))
        self.assertEqual((chart.speed, chart.index, chart.pixels.shape[1]), (120, 288, 905))
        # The phasing of another speed is not one: the chart begins without its frame.
        chart, = decode(scene(sent(120)), decoder=fax.FaxDecoder(speed=90))
        self.assertEqual((chart.speed, chart.framed), (90, False))
        with self.assertRaises(ValueError):
            fax.FaxDecoder(speed=100)
        with self.assertRaises(ValueError):
            fax.FaxDecoder(index=352)


class LateTest(unittest.TestCase):
    """Charts whose start was missed."""

    def test_kept_from_its_lines(self):
        each = sent(200, level_db=10.0)
        joined = each.start + round((each.first_line_s + 30) * RATE_HZ)
        decoder = fax.FaxDecoder()
        source = scene(each)
        for first in range(joined, joined + 20 * 12_000, 12_000):
            self.assertEqual(decoder.process(source.block(first, 12_000)), [])
        self.assertEqual(decoder.stage, "chart")
        self.assertGreater(decoder.receiving.lines, 30)
        chart, = decode(source, start=joined + 20 * 12_000, decoder=decoder)
        self.assertEqual((chart.found, chart.speed, chart.index, chart.framed, chart.ended, chart.complete),
                         ("lines", 120, 576, False, "tone", False))
        self.assertGreater(chart.lines, 135)

    def test_shifted_it_is_the_chart_sent(self):
        each = sent(200, level_db=30.0)
        joined = each.start + round((each.first_line_s + 30.2) * RATE_HZ)
        chart, = decode(scene(each), start=joined)
        away = joined / RATE_HZ + chart.start_s - each.start / RATE_HZ - each.first_line_s
        line, shift = divmod(round(away / each.line_s * 1810), 1810)
        received = fax.corrected(chart.pixels, shift)[1:-1]
        pixels = each.pixels[line + 1:line + chart.lines - 1]
        self.assertGreater((received[pixels == 0] < 128).mean(), 0.9)
        self.assertGreater((received[pixels == 255] >= 128).mean(), 0.98)

    def test_nothing_in_noise_nor_in_a_carrier_nor_in_radioteletype(self):
        seconds = 240
        self.assertEqual(decode(modulator.quiet(RATE_HZ, seconds, 5)), [])
        for offset_hz in (-400.0, 0.0, 400.0):
            self.assertEqual(decode(modulator.resting(RATE_HZ, seconds, 5, 20.0, offset_hz)), [])
        rng = np.random.default_rng(6)
        bits = rng.integers(0, 2, seconds * 50).repeat(round(RATE_HZ / 50))
        samples = np.exp(2j * np.pi * np.cumsum(np.where(bits, 225.0, -225.0)) / RATE_HZ)
        decoder = fax.FaxDecoder()
        self.assertEqual(decoder.process(samples) + decoder.finish(), [])


class EndTest(unittest.TestCase):
    def test_a_station_that_stops(self):
        # Into the noise, then into its carrier: the minute without lines is left out.
        for resting in (None, (20.0, 0.0), (20.0, 400.0)):
            with self.subTest(resting=resting):
                each = sent(120, stop_s=0.0, after_s=0.0)
                chart, = decode(scene(each, tail_s=90.0, resting=resting))
                self.assertEqual((chart.ended, chart.complete), ("quiet", False))
                self.assertAlmostEqual(chart.lines, 120, delta=8)

    def test_a_fade_does_not_cut_a_chart(self):
        each = sent(240)
        source = scene(each)
        decoder, charts = fax.FaxDecoder(), []
        faded = each.start / RATE_HZ + each.first_line_s + 40
        for second in range(source.end // 12_000 + 1):
            block = source.block(second * 12_000, 12_000)
            if faded <= second < faded + 30:
                block = modulator.quiet(RATE_HZ, 1, second).block(0, 12_000)
            charts += decoder.process(block)
        self.assertEqual(len(charts), 1)
        self.assertTrue(charts[0].complete)
        self.assertAlmostEqual(charts[0].lines, 240, delta=1)

    def test_the_longest_image(self):
        with mock.patch.object(fax, "LINES_MAX", 50):
            charts = decode(scene(sent(60)))
        self.assertEqual((charts[0].lines, charts[0].ended, charts[0].complete), (50, "longest", False))

    def test_stopped(self):
        each = sent(120)
        source = scene(each)
        source.end = each.start + round((each.first_line_s + 30) * RATE_HZ)
        chart, = decode(source)
        self.assertEqual((chart.ended, chart.complete), ("stopped", False))
        self.assertAlmostEqual(chart.lines, 60, delta=1)
        # A chart of a few lines alone is not kept.
        source.end = each.start + round((each.first_line_s + 7) * RATE_HZ)
        self.assertEqual(decode(source), [])


class LostTest(unittest.TestCase):
    """Samples that never came."""

    def decode(self, each, lost_s, tail_s=2.0):
        source = scene(each, tail_s=tail_s)
        samples = source.block(0, source.end)
        cut = each.start + round((each.first_line_s + 30.1) * RATE_HZ)
        decoder = fax.FaxDecoder()
        charts = decoder.process(samples[:cut])
        charts += decoder.process(samples[cut + round(lost_s * RATE_HZ):], lost_s)
        return charts + decoder.finish()

    def test_the_lines_after_them_stay_in_place(self):
        each = sent(120, level_db=40.0)
        chart, = self.decode(each, 2.3)
        self.assertEqual((chart.complete, chart.lost_s), (True, 2.3))
        self.assertAlmostEqual(chart.lines, 120, delta=1)
        after = slice(70, 118)
        self.assertGreater((chart.pixels[after][each.pixels[after] == 0] < 128).mean(), 0.99)
        # What was lost shows grey.
        self.assertAlmostEqual(float(chart.pixels[62:64].mean()), 127.5, delta=3)

    def test_more_than_a_minute_ends_it(self):
        each = sent(400)
        charts = self.decode(each, 70.0)
        self.assertEqual([chart.ended for chart in charts], ["quiet", "tone"])
        self.assertEqual(charts[1].found, "lines")
        # The stream's time goes on.
        first_s = each.start / RATE_HZ + each.first_line_s
        self.assertAlmostEqual(charts[1].start_s + charts[1].lines / 2, first_s + 200, delta=1.5)


class ClockTest(unittest.TestCase):
    """A chart has nothing but the clocks to keep its lines straight."""

    @staticmethod
    def away(received, pixels):
        """How far right of those sent the lines received are."""
        spectra = [np.fft.rfft(each - each.mean(), axis=1) for each in (received.astype(float), pixels.astype(float))]
        match = np.fft.irfft((spectra[0] * np.conj(spectra[1])).sum(axis=0), pixels.shape[1])
        return (int(np.argmax(match)) + 905) % 1810 - 905

    def test_the_receivers_correction_straightens(self):
        # The receiver's clock 100 ppm fast: its samples come as from a slow station.
        each = sent(400, clock_ppm=-100.0)
        slanted, = decode(scene(each))
        self.assertAlmostEqual(self.away(slanted.pixels[350:399], each.pixels[350:399]), 68, delta=3)
        straight, = decode(scene(each), decoder=fax.FaxDecoder(clock=1 + 100e-6))
        self.assertAlmostEqual(self.away(straight.pixels[350:399], each.pixels[350:399]), 0, delta=2)

    def test_the_hands_correction_straightens(self):
        each = sent(400, clock_ppm=-100.0)
        slanted, = decode(scene(each))
        before = slanted.pixels.copy()
        straight = fax.corrected(slanted.pixels, 0, 100.0)
        self.assertAlmostEqual(self.away(straight[350:399], each.pixels[350:399]), 0, delta=2)
        self.assertTrue(np.array_equal(slanted.pixels, before))

    def test_a_clock_changed_meanwhile(self):
        each = sent(200, clock_ppm=-200.0)
        source = scene(each)
        decoder, charts = fax.FaxDecoder(), []
        middle = each.start + round((each.first_line_s + 50) * RATE_HZ)
        for first in range(0, source.end, 12_000):
            if first >= middle:
                decoder.clock = 1 + 200e-6
            charts += decoder.process(source.block(first, 12_000))
        chart, = charts
        start, half, end = (self.away(chart.pixels[rows], each.pixels[rows])
                            for rows in (slice(0, 10), slice(90, 100), slice(188, 198)))
        self.assertAlmostEqual(half - start, 90 * 200e-6 * 1810, delta=3)
        self.assertAlmostEqual(end, half, delta=3)


class CorrectedTest(unittest.TestCase):
    def test_a_chart_is_one_long_line(self):
        pixels = np.arange(30, dtype=np.uint8).reshape(3, 10)
        self.assertEqual(fax.corrected(pixels, 2).tolist(),
                         [[8, 9, *range(8)], [*range(8, 18)], [*range(18, 28)]])
        self.assertEqual(fax.corrected(pixels, -2).tolist(),
                         [[*range(2, 12)], [*range(12, 22)], [*range(22, 30), 20, 21]])

    def test_a_slant_grows_from_line_to_line(self):
        pixels = np.zeros((5, 1000), np.uint8)
        pixels[np.arange(5), 500 + 2 * np.arange(5)] = 255
        straight = fax.corrected(pixels, 0, 2_000.0)
        self.assertEqual(np.argmax(straight, axis=1).tolist(), [500] * 5)
        self.assertEqual(np.argmax(fax.corrected(pixels, 10, 2_000.0), axis=1).tolist(), [510] * 5)

    def test_nothing_to_correct(self):
        pixels = np.arange(20, dtype=np.uint8).reshape(2, 10)
        same = fax.corrected(pixels)
        self.assertEqual(same.tolist(), pixels.tolist())
        self.assertFalse(np.shares_memory(same, pixels))
        self.assertEqual(fax.corrected(np.zeros((0, 10), np.uint8), 3, 5.0).shape, (0, 10))


class BadSamplesTest(unittest.TestCase):
    def test_samples_that_are_not_numbers_are_silence(self):
        decoder = fax.FaxDecoder()
        self.assertEqual(decoder.process(np.full(24_000, np.nan, np.complex64)), [])
        self.assertEqual(decoder.process(np.zeros(120_000, np.complex64)), [])
        self.assertEqual(decoder.process(np.zeros(0, np.complex64)), [])
        self.assertEqual((decoder.stage, decoder.signal, decoder.receiving), ("waiting", False, None))

    def test_a_crackle_leaves_a_chart_whole(self):
        each = sent(60)
        source = scene(each)
        samples = source.block(0, source.end)
        for second in range(3, 80, 7):
            samples[second * 12_000:second * 12_000 + 60] *= 1_000
        decoder = fax.FaxDecoder()
        chart, = decoder.process(samples)
        self.assertTrue(chart.complete)
        self.assertLess(abs(off(chart, each)), 5)


if __name__ == "__main__":
    unittest.main()
