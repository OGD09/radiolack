"""Tests for SSTV's decoding blocks (radiolack/plugins/sstv.py) against the
tests' modulator (tests/sstv_modulator.py), which lays the modes out apart
from the decoder: the frequency track, the VIS, MMSSTV's 16-bit VIS
included, each mode's lines, the pulses that name a mode without its VIS,
the corrections of a clock and a tuning off, the ends of an image, the
audio lost during one and the FSK ID."""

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


def expected(name, image):
    return modulator.expected(modulator.MODES[name], image)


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
                                 ("PD 290", 128.030044), ("MP73", 210.526316), ("MP115", 133.037694),
                                 ("MP140", 110.091743), ("MP175", 87.591241)):
            with self.subTest(name=name):
                self.assertAlmostEqual(120 / modulator.line_s(modulator.MODES[name]), per_minute, places=4)
        # The handbook's table 4.10 counts MR's and ML's lines twice.
        for name, per_minute in (("MR73", 419.140761), ("MR90", 340.618791), ("MR115", 266.489007),
                                 ("MR140", 218.858289), ("MR175", 175.361683), ("ML180", 330.305533),
                                 ("ML240", 248.292986), ("ML280", 212.276667), ("ML320", 185.960019)):
            with self.subTest(name=name):
                self.assertAlmostEqual(120 / modulator.line_s(modulator.MODES[name]), per_minute, places=4)
        for name, per_minute in (("Pasokon P3", 146.56488550), ("Pasokon P5", 97.70992366),
                                 ("Pasokon P7", 73.28244275), ("Wraase SC-2 120", 126.175),
                                 ("Wraase SC-2 60", 249.6), ("Wraase SC-2 30", 249.6), ("Robot 12", 600.0),
                                 ("Robot 24", 300.0), ("Robot B&W 8", 900.0), ("Robot B&W 12", 600.0),
                                 ("Robot B&W 24", 600.0), ("Robot B&W 36", 400.0)):
            with self.subTest(name=name):
                self.assertAlmostEqual(60 / modulator.line_s(modulator.MODES[name]), per_minute, places=5)
        # SC-2 180, the Dayton paper's line: within 0.003 lpm (0.02 ms a line) of the handbook's.
        self.assertAlmostEqual(60 / modulator.line_s(modulator.MODES["Wraase SC-2 180"]), 84.383, delta=0.003)

    def test_the_vis_header(self):
        tones = modulator.vis(44)       # Martin 1: 0101100, three ones, the parity a one
        self.assertEqual(sum(ms for ms, _ in tones), 910.0)
        bits = [hz for _, hz in tones[4:12]]
        self.assertEqual(bits, [modulator.ZERO_HZ, modulator.ZERO_HZ, modulator.ONE_HZ, modulator.ONE_HZ,
                                modulator.ZERO_HZ, modulator.ONE_HZ, modulator.ZERO_HZ, modulator.ONE_HZ])

    def test_mmsstvs_vis_header(self):
        # MP115, 0x2923, as the handbook's figure 4.10 draws it: 0x23 then 0x29, bit 0 first.
        tones = modulator.vis(0x2923)
        self.assertEqual(sum(ms for ms, _ in tones), 1150.0)
        one, zero = modulator.ONE_HZ, modulator.ZERO_HZ
        self.assertEqual([hz for _, hz in tones[4:20]],
                         [one, one, zero, zero, zero, one, zero, zero, one, zero, zero, one, zero, one, zero, zero])
        self.assertEqual(tones[20], (30.0, modulator.SYNC_HZ))

    def test_the_fsk_id(self):
        tones = modulator.fsk_id("QX0AB", lead=False)
        self.assertEqual(tones[:2], [(100.0, 2100.0), (22.0, 1900.0)])
        symbols = [tones[2 + 6 * index:8 + 6 * index] for index in range(len(tones[2:]) // 6)]
        # B0 first, as MMSSTV sends them (CSSTVMOD::WriteFSK).
        values = [sum((hz == 1900.0) << bit for bit, (_, hz) in enumerate(each)) for each in symbols]
        characters = [ord(each) - 0x20 for each in "QX0AB"]
        self.assertEqual(values[0], 0x2A)
        self.assertEqual(values[1:-2], characters)
        self.assertEqual(values[-2], 0x01)
        self.assertEqual(values[-1], characters[0] ^ characters[1] ^ characters[2] ^ characters[3] ^ characters[4])
        with self.assertRaises(ValueError):
            modulator.fsk_id("qx0~")

    def test_both_tables_agree(self):
        """The decoder's modes are the modulator's, by name, VIS code, size
        and family, and the black-and-white modes' codes."""
        self.assertEqual({mode.name: (mode.vis, mode.width, mode.height, mode.family) for mode in sstv.MODES},
                         {mode.name: (mode.vis, mode.width, mode.height, mode.family)
                          for mode in modulator.MODES.values()})
        for mode in sstv.MODES:
            with self.subTest(mode=mode.name):
                self.assertAlmostEqual(mode.line_ms / 1000, modulator.line_s(modulator.MODES[mode.name]), places=9)
                self.assertEqual(mode.lines, modulator.lines_of(modulator.MODES[mode.name]))
        self.assertEqual({mode.name: sorted((mode.vis, *mode.other_vis)) for mode in sstv.MODES if mode.other_vis},
                         {name: sorted(codes) for name, codes in modulator.BLACK_AND_WHITE_CODES.items()})
        self.assertEqual(set(modulator.FAMILIES), {mode.family for mode in sstv.MODES})

    def test_no_two_modes_sought_together_share_a_line(self):
        """Pulses sought at one length name one mode: the lines of those
        that the pulses name differ by half as much again as a chain's
        pulse may lie from where the line puts it (MP73's 570 ms and
        ML280's 565.3 ms, the closest, by 4.7 ms)."""
        finder = sstv.SyncFinder(RATE_HZ, sstv.MODES)
        named = [mode for mode in sstv.MODES if mode.name not in sstv.SHARED]
        for index, mode in enumerate(named):
            for other in named[index + 1:]:
                if finder.sought[finder.length(mode)] == finder.sought[finder.length(other)]:
                    with self.subTest(mode=mode.name, other=other.name):
                        longest = max(mode.line_ms, other.line_ms)
                        tolerance = max(sstv.CHAIN_TOLERANCE * longest, sstv.CHAIN_TOLERANCE_MS)
                        self.assertGreater(abs(mode.line_ms - other.line_ms), 1.5 * tolerance)
        for name, named_as in sstv.SHARED.items():
            self.assertNotIn(named_as, sstv.SHARED)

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

    def test_lost_audio_is_told_while_it_is_kept(self):
        track = sstv.FrequencyTrack(RATE_HZ, keep_s=1.0)
        track.add(np.sin(2 * np.pi * 1900.0 * np.arange(6_000) / RATE_HZ))
        track.lose(1_200)
        self.assertEqual(track.end, 7_200)
        first = 6_000 + track.delay             # the frequencies lag the audio
        self.assertEqual([track.lost(0, 9_000), track.lost(first + 200, first + 300), track.lost(0, first),
                          track.lost(first + 1_000, 9_000), track.lost(first + 1_200, 9_000)], [1_200, 100, 0, 200, 0])
        track.add(np.zeros(12_000))
        self.assertGreater(track.lost(0, 20_000), 0)
        track.add(np.zeros(1_000))
        self.assertEqual(track.lost(0, 21_000), 0)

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
        for mode, code in [(mode, code) for mode in sstv.MODES for code in (mode.vis, *mode.other_vis)]:
            for tuning in (-100.0, 0.0, 100.0):
                with self.subTest(mode=mode.name, code=code, tuning=tuning):
                    durations, frequencies = zip(*modulator.vis(code))
                    tones = modulator.Tones(np.array(durations), np.array(frequencies), tuning_hz=tuning)
                    count = math.ceil(tones.duration_s * RATE_HZ)
                    audio = np.concatenate((np.zeros(3000), np.sin(tones.phase(np.arange(count) / RATE_HZ)),
                                            np.zeros(3000)))
                    track = sstv.FrequencyTrack(RATE_HZ)
                    track.add(audio)
                    read = sstv.VisReader(RATE_HZ).read(track)
                    self.assertIsNotNone(read)
                    position, found, measured, length_ms = read
                    self.assertEqual(found.name, mode.name)
                    self.assertEqual(length_ms, sstv.VIS_LONG_MS if code > 0xFF else sstv.VIS_MS)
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
        self.assertIsNone(read(modulator.vis(100)))     # Proskan's J120, not decoded here
        mmsstv = modulator.vis(0x2923)
        self.assertIsNotNone(read(mmsstv))
        flipped = list(mmsstv)
        flipped[16] = (30.0, modulator.ONE_HZ)          # the second byte's bit 4: its parity even
        self.assertIsNone(read(flipped))
        self.assertIsNone(read(modulator.vis(0x2723)))  # a second byte of odd parity that names no mode

    def test_mmsstvs_code_waits_for_its_second_byte(self):
        """Fed in blocks, the long code is read once whole, never as a
        short one meanwhile."""
        image = picture("MR73")
        images = decode(modulator.audio("MR73", image, 30.0, count=6, after_s=0.0), block=120)
        self.assertEqual([(each.mode.name, each.found) for each in images], [("MR73", "VIS")])
        # The image's first line starts 1150 ms after the VIS's first tone.
        self.assertAlmostEqual(images[0].start, (0.5 + 1.150) * RATE_HZ, delta=0.001 * RATE_HZ)


class ModesTest(unittest.TestCase):
    def check(self, image, sent, rows=None, colour_pct=4.0):
        sent = modulator.expected(modulator.MODES[image.mode.name], sent)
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
                # Robot 12's chrominance, 160 columns in 30 ms of a line pair.
                self.check(received, image, received.rows, 6.0 if mode.name == "Robot 12" else 4.0)

    def test_whole_images_of_each_family(self):
        for name in ("Martin 4", "Scottie 4", "Robot 36", "PD 50", "Robot 24", "Wraase SC-2 30", "MR73",
                     "Robot B&W 12"):
            with self.subTest(name=name):
                image = picture(name)
                images = decode(modulator.audio(name, image, 30.0))
                self.assertEqual(len(images), 1)
                self.assertTrue(images[0].complete)
                self.check(images[0], image)

    def test_the_clock_and_the_tuning_are_corrected(self):
        for name, clock, tuning in (("Martin 4", 0.001, -100.0), ("Robot 36", -0.001, 100.0),
                                    ("MP73", 0.001, 100.0), ("Robot B&W 8", -0.001, -100.0)):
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
        for name in ("Martin 2", "Scottie 1", "Robot 36", "Robot 72", "PD 90", "Robot 12", "Robot 24",
                     "Wraase SC-2 180", "Pasokon P5", "MP73", "MR90", "ML280", "Robot B&W 8"):
            with self.subTest(name=name):
                mode = sstv.BY_NAME[name]
                count = sstv.CHAIN_SYNCS + 4
                images = decode(modulator.audio(name, picture(name), 30.0, with_vis=False, first=5, count=count,
                                                after_s=12.0))
                self.assertEqual(len(images), 1)
                self.assertEqual((images[0].mode.name, images[0].found), (name, "sync"))
                self.assertFalse(images[0].complete)
                self.assertIn(images[0].rows, range((count - 1) * mode.rows_per_line, (count + 1) * mode.rows_per_line))

    def test_pulses_sought_at_a_shorter_length_are_placed_at_their_own(self):
        # Pasokon P7's 10.417 ms pulses, sought among the 9 ms ones' lengths, and SC-2's 5.5 ms among Martin's.
        for name in ("Pasokon P7", "Wraase SC-2 120"):
            with self.subTest(name=name):
                image = picture(name)
                images = decode(modulator.audio(name, image, 30.0, with_vis=False, first=5, count=sstv.CHAIN_SYNCS + 2,
                                                after_s=1.0))
                self.assertEqual(images[0].found, "sync")
                rows = images[0].rows - 1
                received, sent = images[0].pixels[:rows], image[5:5 + rows]
                self.assertLess(abs(float(np.nanmedian(modulator.row_shifts(received, sent)))), 0.5)

    def test_a_mode_that_shares_its_line_is_named_by_the_other(self):
        for name in ("Martin 3", "Wraase SC-2 30", "Robot B&W 36", "Robot B&W 24"):
            with self.subTest(name=name):
                images = decode(modulator.audio(name, picture(name), 30.0, with_vis=False, first=2, count=12,
                                                after_s=8.0))
                self.assertEqual([image.mode.name for image in images], [sstv.SHARED[name]])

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

    def test_every_second_or_third_pulse_of_a_shorter_line_names_nothing(self):
        # Robot 24's line is three of the black-and-white 8's and two of
        # Robot 12's: imposed, it finds its own pulses alone.
        for name in ("Robot B&W 8", "Robot 12", "Robot 24"):
            with self.subTest(name=name):
                audio = modulator.audio(name, picture(name), 30.0, with_vis=False, first=2,
                                        count=4 * sstv.CHAIN_SYNCS, after_s=3.0)
                images = decode(audio, sstv.SstvDecoder(mode="Robot 24"))
                expected = [("Robot 24", "sync")] if name == "Robot 24" else []
                self.assertEqual([(image.mode.name, image.found) for image in images], expected)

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


class LostAudioTest(unittest.TestCase):
    """Samples missing before a block, heard as silence: the rows after them
    keep their place, though the clock may tell their number some tens of
    milliseconds off."""

    def received(self, name, holes, audio=None):
        """The images of ``name``'s picture without the audio of ``holes``,
        each a line it starts in, its seconds and how many more the decoder
        is told; and the rows that the holes touch."""
        mode = sstv.BY_NAME[name]
        audio = modulator.audio(name, picture(name), 30.0) if audio is None else audio
        before_s = 0.5 + (sstv.VIS_LONG_MS if mode.vis > 0xFF else sstv.VIS_MS) / 1000 + 0.61 + mode.lead_ms / 1000
        decoder = sstv.SstvDecoder()
        images, touched, at, lost = [], set(), 0, 0
        for line, seconds, more_s in (*holes, (None, 0.0, 0.0)):
            cut = len(audio) if line is None else round((before_s + line * mode.line_ms / 1000) * RATE_HZ)
            for start in range(at, cut, 400):
                images += decoder.process(audio[start:min(start + 400, cut)], lost)
                lost = 0
            at, lost = cut + round(seconds * RATE_HZ), round((seconds + more_s) * RATE_HZ)
            if line is not None:
                # The line's neighbours too: Robot 36's take its chrominance.
                last = math.floor(line + seconds * 1000 / mode.line_ms)
                touched.update(range(max(0, math.floor(line) - 1) * mode.rows_per_line,
                                     (last + 2) * mode.rows_per_line))
        return images + decoder.finish(), sorted(touched)

    def check(self, image, name, touched, complete=True):
        """An image whose rows but ``touched`` are as they were sent."""
        self.assertEqual((image.mode.name, image.found, image.complete), (name, "VIS", complete))
        sent = expected(name, picture(name))
        image.pixels[touched] = sent[touched]
        ModesTest.check(self, image, picture(name), None if complete else image.rows)

    def test_it_takes_its_own_rows_alone(self):
        # Scottie's first pulse comes after two scans: none is found yet when the first line loses its start.
        for name, line, seconds, more_s in (("Robot 36", 40.3, 0.1, 0.0), ("Robot 36", 40.3, 0.5, 0.03),
                                            ("Martin 4", 40.3, 0.1, -0.03), ("Scottie 4", 0.1, 0.05, 0.03),
                                            ("PD 50", 40.3, 0.3, 0.004), ("Robot B&W 8", 40.3, 0.1, -0.02)):
            with self.subTest(name=name, line=line, seconds=seconds, more_s=more_s):
                images, touched = self.received(name, [(line, seconds, more_s)])
                self.assertEqual(len(images), 1)
                self.assertAlmostEqual(images[0].lost_s, seconds + more_s, delta=0.05)
                self.assertLess(images[0].muted_s, 0.02)
                self.check(images[0], name, touched)

    def test_losses_all_along_an_image(self):
        # A computer too busy: 40 ms in each ten lines, told now more, now less.
        holes = [(line + 0.5, 0.04, 0.02 * (-1) ** (line // 10)) for line in range(5, 235, 10)]
        images, touched = self.received("Robot 36", holes)
        self.assertEqual(len(images), 1)
        self.check(images[0], "Robot 36", touched)

    def test_a_lone_pulse_after_it_moves_nothing(self):
        # 12 ms at 1200 Hz, 40 ms before the pulse of the line after the hole: the next pulses disagree.
        name = "Robot 36"
        audio = modulator.audio(name, picture(name), 30.0)
        line = sstv.BY_NAME[name].line_ms / 1000
        start = round((0.5 + 0.91 + 41 * line - 0.04) * RATE_HZ)
        length = round(0.012 * RATE_HZ)
        audio[start:start + length] = np.sin(2 * np.pi * modulator.SYNC_HZ * np.arange(length) / RATE_HZ)
        images, touched = self.received(name, [(40.2, 0.05, 0.0)], audio)
        self.assertEqual(len(images), 1)
        self.check(images[0], name, touched)

    def test_eight_lines_lost_end_the_image(self):
        name = "Robot 36"
        images, touched = self.received(name, [(40.5, sstv.MISSED_LINES * 0.15, 0.0)])
        # As a transmitter that stops: what came before, then the rest by its pulses.
        self.assertEqual([image.found for image in images], ["VIS", "sync"])
        self.assertIn(images[0].rows, (40, 41))
        self.check(images[0], name, touched, complete=False)
        self.assertGreater(images[1].rows, 180)
        # A line less, and it goes on.
        images, touched = self.received(name, [(40.5, (sstv.MISSED_LINES - 1) * 0.15, 0.0)])
        self.assertEqual(len(images), 1)
        self.check(images[0], name, touched)

    def test_pulses_on_both_sides_of_it_name_a_mode(self):
        audio = modulator.audio("Martin 2", picture("Martin 2"), 30.0, with_vis=False, first=5, count=12, after_s=3.0)
        decoder = sstv.SstvDecoder()
        cut, lost = round(1.6 * RATE_HZ), round(0.1 * RATE_HZ)
        images = decoder.process(audio[:cut]) + decoder.process(audio[cut + lost:], lost) + decoder.finish()
        self.assertEqual([(image.mode.name, image.found) for image in images], [("Martin 2", "sync")])
        self.assertIn(images[0].rows, (11, 12))


class FskIdTest(unittest.TestCase):
    """MMSSTV's FSK ID after an image (module docstring, step 7)."""

    def received(self, after, snr_db=30.0, tuning_hz=0.0, block=400, after_s=1.0, name="Martin 4", count=None):
        audio = modulator.audio(name, picture(name), snr_db, tuning_hz=tuning_hz, count=count, after=after,
                                after_s=after_s)
        decoder = sstv.SstvDecoder()
        images, identified = [], []
        for start in range(0, len(audio), block):
            images += decoder.process(audio[start:start + block])
            identified += decoder.identified
        return images, identified, decoder

    def test_the_call_sign_names_the_image_before_it(self):
        for msb_first in (False, True):
            for snr_db, tuning in ((30.0, 0.0), (6.0, 100.0), (10.0, -100.0)):
                with self.subTest(msb_first=msb_first, snr_db=snr_db, tuning=tuning):
                    images, identified, _ = self.received(modulator.fsk_id("QX0ABC", msb_first), snr_db, tuning)
                    self.assertEqual([(image.complete, image.fsk_id) for image in images], [(True, "QX0ABC")])
                    self.assertEqual(len(identified), 1)
                    self.assertIs(identified[0], images[0])

    def test_without_the_lead_and_in_small_blocks(self):
        images, _, _ = self.received(modulator.fsk_id("QY9ZZ", lead=False), block=37)
        self.assertEqual(images[0].fsk_id, "QY9ZZ")

    def test_a_wrong_checksum_or_a_cut_message_names_nothing(self):
        tones = modulator.fsk_id("QX0ABC")
        broken = tones[:-6] + [(22.0, 2100.0 if hz == 1900.0 else 1900.0) for _, hz in tones[-6:]]
        images, identified, _ = self.received(broken)
        self.assertEqual((images[0].fsk_id, identified), (None, []))
        images, identified, _ = self.received(tones[:-15])
        self.assertEqual((images[0].fsk_id, identified), (None, []))

    def test_an_image_still_received_takes_it(self):
        # The image cut short: its call sign comes before its pulses are missed long enough.
        images, identified, _ = self.received(modulator.fsk_id("QX0ABC"), name="Martin 1", count=12, after_s=5.0)
        self.assertEqual([(image.complete, image.fsk_id) for image in images], [(False, "QX0ABC")])
        self.assertEqual(identified, [])

    def test_an_id_long_after_the_image_or_alone_names_nothing(self):
        late = [(sstv.FSK_WITHIN_S * 1000 + 500.0, 1500.0)] + modulator.fsk_id("QX0ABC")
        images, identified, _ = self.received(late)
        self.assertEqual((images[0].fsk_id, identified), (None, []))
        durations, frequencies = zip(*modulator.fsk_id("QX0ABC"))
        tones = modulator.Tones(np.array(durations), np.array(frequencies))
        alone = np.sin(tones.phase(np.arange(math.ceil(tones.duration_s * RATE_HZ)) / RATE_HZ))
        decoder = sstv.SstvDecoder()
        self.assertEqual(decode(np.concatenate((np.zeros(3000), alone, np.zeros(6000))), decoder), [])


if __name__ == "__main__":
    unittest.main()
