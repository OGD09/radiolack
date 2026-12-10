"""Tests for SSTV's decoding blocks (radiolack/plugins/sstv.py) against the
tests' modulator (tests/sstv_modulator.py), which lays the modes out apart
from the decoder: the frequency track, the VIS, each mode's lines, the
pulses that name a mode without its VIS, the corrections of a clock and a
tuning off, and the ends of an image."""

import math
import unittest

import numpy as np

from radiolack.plugins import sstv
from tests import sstv_modulator as modulator

RATE_HZ = sstv.AUDIO_RATE_HZ
SIGN = "QX0ABC"


def picture(name, seed=0):
    mode = modulator.MODES[name]
    return modulator.picture(mode.width, mode.height, SIGN, seed)


def decode(audio, decoder=None, block=400):
    """Every image that ``audio`` gives, block after block as the engine
    hands them, then the one being received, if any."""
    decoder = decoder or sstv.SstvDecoder()
    images = []
    for start in range(0, len(audio), block):
        images += decoder.process(audio[start:start + block])
    if decoder.receiving is not None:
        images.append(decoder.receiving)
    return images


class ModulatorTest(unittest.TestCase):
    """The modulator's own timing, against the handbook's tables."""

    def test_the_lines_last_as_the_tables_say(self):
        # Lines a minute (lpm) in the handbook's tables.
        for name, per_minute in (("Martin 1", 134.3947532), ("Martin 2", 264.5525975),
                                 ("Scottie 1", 140.1148942), ("Scottie 2", 216.0667214),
                                 ("Scottie DX", 57.12653528), ("Robot 36", 400.0), ("Robot 72", 200.0)):
            with self.subTest(name=name):
                self.assertAlmostEqual(60 / modulator.line_s(modulator.MODES[name]), per_minute, places=5)
        # PD's lpm counts the picture's rows, two a line.
        for name, per_minute in (("PD 50", 309.150866), ("PD 90", 170.687301), ("PD 120", 235.997483),
                                 ("PD 160", 149.176545), ("PD 180", 159.100552), ("PD 240", 120.0),
                                 ("PD 290", 128.030044)):
            with self.subTest(name=name):
                self.assertAlmostEqual(120 / modulator.line_s(modulator.MODES[name]), per_minute, places=4)

    def test_the_vis_header(self):
        tones = modulator.vis(44)       # Martin 1: 0101100, three ones, the parity a one
        self.assertEqual(sum(ms for ms, _ in tones), 910.0)
        bits = [hz for _, hz in tones[4:12]]
        self.assertEqual(bits, [modulator.ZERO_HZ, modulator.ZERO_HZ, modulator.ONE_HZ, modulator.ONE_HZ,
                                modulator.ZERO_HZ, modulator.ONE_HZ, modulator.ZERO_HZ, modulator.ONE_HZ])

    def test_both_tables_agree(self):
        """The decoder's modes are the modulator's, by name, VIS code and size."""
        self.assertEqual({mode.name: (mode.vis, mode.width, mode.height) for mode in sstv.MODES},
                         {mode.name: (mode.vis, mode.width, mode.height) for mode in modulator.MODES.values()})
        for mode in sstv.MODES:
            with self.subTest(mode=mode.name):
                self.assertAlmostEqual(mode.line_ms / 1000, modulator.line_s(modulator.MODES[mode.name]), places=9)

    def test_ycbcr_comes_back(self):
        rng = np.random.default_rng(1)
        rgb = rng.integers(0, 256, (1000, 3))
        y, cb, cr = np.moveaxis(modulator.ycbcr(rgb), -1, 0)
        back = sstv.ycbcr_to_rgb(y, cb, cr).astype(int)
        self.assertLessEqual(np.abs(back - rgb).max(), 1)


class FrequencyTrackTest(unittest.TestCase):
    def test_a_tones_mean_frequency(self):
        track = sstv.FrequencyTrack(RATE_HZ)
        times = np.arange(round(RATE_HZ)) / RATE_HZ
        track.add(np.sin(2 * math.pi * 1650.0 * times))
        start = track.base + 2000
        self.assertAlmostEqual(float(track.mean(start, start + 1200.5)), 1650.0, delta=0.5)

    def test_silence_reads_its_own_frequency(self):
        track = sstv.FrequencyTrack(RATE_HZ)
        track.add(np.zeros(4000))
        self.assertTrue(np.all(track.values[-1000:] == sstv.SILENT_HZ))

    def test_the_sums_hold_across_the_moves_back(self):
        """Fed in blocks long past what it keeps, its means are those of the
        frequencies themselves."""
        track = sstv.FrequencyTrack(RATE_HZ, keep_s=1.0)
        rng = np.random.default_rng(2)
        audio = rng.normal(0, 0.1, round(5.3 * RATE_HZ))
        for start in range(0, len(audio), 777):
            track.add(audio[start:start + 777])
        self.assertEqual(len(track.values), round(RATE_HZ))
        self.assertEqual(track.end - track.base, len(track.values))
        low, high = track.base + 10, track.end - 10
        self.assertAlmostEqual(float(track.mean(low, high)), float(track.values[10:-10].mean()), places=6)
        with self.assertRaises(ValueError):
            track.integral(track.base - 1)


class VisTest(unittest.TestCase):
    def test_every_code_is_read_whatever_the_tuning(self):
        for mode in sstv.MODES:
            for tuning in (-100.0, 0.0, 100.0):
                with self.subTest(mode=mode.name, tuning=tuning):
                    durations, frequencies = zip(*modulator.vis(mode.vis))
                    tones = modulator.Tones(np.array(durations), np.array(frequencies), tuning_hz=tuning)
                    count = math.ceil(tones.duration_s * RATE_HZ)
                    audio = np.concatenate((np.zeros(3000), np.sin(tones.phase(np.arange(count) / RATE_HZ)),
                                            np.zeros(3000)))
                    track = sstv.FrequencyTrack(RATE_HZ)
                    track.add(audio)
                    read = sstv.VisReader(RATE_HZ).read(track)
                    self.assertIsNotNone(read)
                    position, found, measured = read
                    self.assertEqual(found.name, mode.name)
                    self.assertAlmostEqual(measured, tuning, delta=3.0)
                    # The start bit, 610 ms after the first tone, where the frequencies lag the audio.
                    expected = 3000 + 0.610 * RATE_HZ + track.delay
                    self.assertLess(abs(position - expected), 0.003 * RATE_HZ)

    def test_a_wrong_parity_or_an_unknown_code_is_refused(self):
        def read(tones):
            durations, frequencies = zip(*tones)
            wave = modulator.Tones(np.array(durations), np.array(frequencies))
            audio = np.sin(wave.phase(np.arange(math.ceil(wave.duration_s * RATE_HZ)) / RATE_HZ))
            track = sstv.FrequencyTrack(RATE_HZ)
            track.add(np.concatenate((np.zeros(3000), audio, np.zeros(3000))))
            return sstv.VisReader(RATE_HZ).read(track)

        good = modulator.vis(44)
        self.assertIsNotNone(read(good))
        parity = list(good)
        parity[11] = (30.0, modulator.ZERO_HZ)      # the parity bit flipped
        self.assertIsNone(read(parity))
        self.assertIsNone(read(modulator.vis(3)))   # Robot's black and white, not decoded here


class ModesTest(unittest.TestCase):
    def check(self, image, sent, rows=None, colour_pct=4.0):
        rows = rows if rows is not None else len(sent)
        self.assertEqual(image.rows, rows)
        received = image.pixels[:rows]
        sent = sent[:rows]
        self.assertLess(modulator.slant(modulator.row_shifts(received, sent)), 1.0)
        absolute, cast = modulator.colour_error(received, sent)
        self.assertLess(absolute, colour_pct)
        self.assertLess(cast, 1.0)

    def test_each_mode_starts_by_its_vis(self):
        """Each mode's first lines, by its VIS, against the lines sent."""
        for mode in sstv.MODES:
            with self.subTest(mode=mode.name):
                image = picture(mode.name)
                count = max(4, math.ceil(4.0 / (mode.line_ms / 1000)))
                images = decode(modulator.audio(mode.name, image, 30.0, count=count, after_s=0.0))
                self.assertEqual(len(images), 1)
                received = images[0]
                self.assertEqual((received.mode.name, received.found), (mode.name, "VIS"))
                self.assertFalse(received.complete)
                rows = count * mode.rows_per_line
                # The last line, its pulse never followed by another, may be left out.
                self.assertIn(received.rows, (rows, rows - mode.rows_per_line))
                self.check(received, image, received.rows)

    def test_whole_images_of_each_family(self):
        for name in ("Martin 4", "Scottie 4", "Robot 36", "PD 50"):
            with self.subTest(name=name):
                image = picture(name)
                images = decode(modulator.audio(name, image, 30.0))
                self.assertEqual(len(images), 1)
                self.assertTrue(images[0].complete)
                self.check(images[0], image)

    def test_the_clock_and_the_tuning_are_corrected(self):
        for name, clock, tuning in (("Martin 4", 0.001, -100.0), ("Robot 36", -0.001, 100.0)):
            with self.subTest(name=name):
                image = picture(name)
                images = decode(modulator.audio(name, image, 30.0, clock_error=clock, tuning_hz=tuning))
                self.assertTrue(images[0].complete)
                # The tones lower by the clock's share; Martin's short pulses
                # lean a few hertz towards their neighbours' tones, a level of
                # the 255 at most.
                self.assertAlmostEqual(images[0].tuning_hz, tuning - 1200 * clock, delta=5.0)
                self.assertAlmostEqual(images[0].clock_error, clock, delta=2e-5)
                self.check(images[0], image, colour_pct=5.0)


class SyncTest(unittest.TestCase):
    def test_the_pulses_name_a_mode_without_its_vis(self):
        for name in ("Martin 2", "Scottie 1", "Robot 36", "Robot 72", "PD 90"):
            with self.subTest(name=name):
                mode = sstv.BY_NAME[name]
                count = sstv.CHAIN_SYNCS + 4
                images = decode(modulator.audio(name, picture(name), 30.0, with_vis=False, first=5, count=count,
                                                after_s=12.0))
                self.assertEqual(len(images), 1)
                self.assertEqual((images[0].mode.name, images[0].found), (name, "sync"))
                self.assertFalse(images[0].complete)
                self.assertIn(images[0].rows, range((count - 1) * mode.rows_per_line, (count + 1) * mode.rows_per_line))

    def test_a_mode_that_shares_its_line_is_named_by_the_other(self):
        images = decode(modulator.audio("Martin 3", picture("Martin 3"), 30.0, with_vis=False, first=2, count=12,
                                        after_s=8.0))
        self.assertEqual([image.mode.name for image in images], ["Martin 1"])

    def test_pulses_a_line_apart_in_tones_that_disagree_name_nothing(self):
        # Noise through an open squelch makes dozens of chance pulses a
        # second, which line up at times, never in one tone.
        mode = sstv.BY_NAME["Martin 2"]
        sync_s, line_s = mode.sync_ms / 1000, mode.line_ms / 1000

        def pulses(tones):
            durations = [0.5] + [each for _ in tones for each in (sync_s, line_s - sync_s)]
            frequencies = [1500.0] + [each for tone in tones for each in (tone, 1500.0)]
            hertz = np.repeat(frequencies, np.round(np.array(durations) * RATE_HZ).astype(int))
            return 0.3 * np.sin(2 * math.pi * np.cumsum(hertz) / RATE_HZ)

        count = sstv.CHAIN_SYNCS + 4
        agreeing = decode(pulses([1260.0] * count))
        self.assertEqual([(image.mode.name, image.found) for image in agreeing], [("Martin 2", "sync")])
        spread = [1200.0 + 60.0 * (-1) ** line + 10.0 * (line % 3) for line in range(count)]
        self.assertEqual(decode(pulses(spread)), [])

    def test_an_imposed_mode(self):
        robot = modulator.audio("Robot 36", picture("Robot 36"), 30.0, count=12, after_s=3.0)
        images = decode(robot, sstv.SstvDecoder(mode="Martin 2"))
        self.assertEqual([(image.mode.name, image.found) for image in images], [("Martin 2", "VIS")])
        alone = modulator.audio("Robot 36", picture("Robot 36"), 30.0, with_vis=False, count=12, after_s=3.0)
        self.assertEqual(decode(alone, sstv.SstvDecoder(mode="Martin 2")), [])
        with self.assertRaises(ValueError):
            sstv.SstvDecoder(mode="Martin 9")
        with self.assertRaises(ValueError):
            sstv.SstvDecoder(rate_hz=48_000.0)


class EndsTest(unittest.TestCase):
    def test_an_image_cut_short_keeps_the_rows_with_their_pulses(self):
        image = picture("Martin 2")
        audio = modulator.audio("Martin 2", image, 30.0, count=20, after_s=4.0)
        images = decode(audio)
        self.assertEqual(len(images), 1)
        self.assertFalse(images[0].complete)
        self.assertIn(images[0].rows, (19, 20))
        ModesTest.check(self, images[0], image, images[0].rows)

    def test_a_new_vis_ends_the_image(self):
        first = modulator.audio("Martin 2", picture("Martin 2"), 30.0, count=10, before_s=0.5, after_s=0.0)
        second = modulator.audio("Robot 36", picture("Robot 36", 1), 30.0, before_s=0.0)
        images = decode(np.concatenate((first, second)))
        self.assertEqual([(image.mode.name, image.complete) for image in images],
                         [("Martin 2", False), ("Robot 36", True)])

    def test_listening_that_begins_within_a_tone(self):
        # The band-pass filter's start, on a tone from the first sample,
        # once read as a pulse before the first frequency kept.
        for hertz in (1500.0, 1900.0):
            with self.subTest(hertz=hertz):
                self.assertEqual(decode(0.3 * np.sin(2 * math.pi * hertz * np.arange(round(2 * RATE_HZ)) / RATE_HZ)),
                                 [])

    def test_nothing_starts_in_the_noise(self):
        rng = np.random.default_rng(3)
        self.assertEqual(decode(rng.normal(0, 0.3, round(90 * RATE_HZ))), [])

    def test_an_image_starts_where_its_first_line_does(self):
        images = decode(modulator.audio("Robot 36", picture("Robot 36"), 30.0, count=12, before_s=1.0))
        # The VIS: 910 ms; the first line after it.
        self.assertAlmostEqual(images[0].start, (1.0 + 0.910) * RATE_HZ, delta=0.001 * RATE_HZ)


if __name__ == "__main__":
    unittest.main()
