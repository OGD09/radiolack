"""Tests for Mode S frames (radiolack/plugins/mode_s.py), ADS-B's decoding
core, on the test modulator's frames (tests/mode_s_modulator.py): fictitious
aircraft, synthetic samples only."""

import dataclasses
import itertools
import unittest

import numpy as np

from radiolack.plugins import mode_s
from radiolack.plugins.mode_s import Frame, FrameFinder
from tests import mode_s_modulator as modulator
from tests.mode_s_modulator import Scene, Sent

RATE_HZ = 2_400_000.0
BLOCK = 80_000                  # the engine's block at 2.4 MS/s
LEVEL_DB = 20.0


def decode(scene: Scene, count: int, sizes=(BLOCK,), correct: bool = False) -> list[Frame]:
    """The frames a finder returns for the scene's first ``count``
    samples, taken in blocks of the ``sizes`` in turn."""
    finder = FrameFinder(scene.rate_hz, correct)
    samples = scene.block(0, count)
    frames = []
    start = 0
    for size in itertools.cycle(sizes):
        if start >= count:
            break
        frames += finder.process(samples[start:start + size])
        start += size
    return frames


def spaced(rng: np.random.Generator, data: list[bytes], level_db: float = LEVEL_DB, first: float = 500.0,
           gap: float = 900.0) -> list[Sent]:
    """Frames of ``data``, one every ``gap`` samples, none overlapping,
    each at a random fraction of a sample, phase and frequency."""
    return [Sent(first + index * gap + rng.uniform(0, 1), payload, level_db, rng.uniform(0, 2 * np.pi),
                 rng.uniform(-modulator.OFFSET_HZ, modulator.OFFSET_HZ))
            for index, payload in enumerate(data)]


def squitters(rng: np.random.Generator, count: int) -> list[bytes]:
    """Extended squitters, DF 17 and 18, and acquisition squitters, from
    fictitious addresses."""
    frames = []
    for index in range(count):
        address = int(rng.integers(1, 1 << 24))
        if index % 3 == 2:
            frames.append(modulator.all_call_reply(address))
        else:
            frames.append(modulator.extended_squitter(address, rng.bytes(7), 18 if index % 6 == 4 else 17))
    return frames


class ParityTest(unittest.TestCase):

    def test_the_generator(self):
        self.assertEqual(modulator.GENERATOR, mode_s.POLYNOMIAL)

    def test_tables_agree_with_long_division(self):
        rng = np.random.default_rng(1)
        for size in (4, 11):
            for _ in range(200):
                head = rng.bytes(size)
                frame = head + modulator.parity(head).to_bytes(3, "big")
                self.assertEqual(mode_s.syndrome(frame), 0)
                bit = int(rng.integers(0, 8 * len(frame)))
                flipped = bytearray(frame)
                flipped[bit // 8] ^= 0x80 >> bit % 8
                self.assertEqual(mode_s.syndrome(bytes(flipped)), mode_s._remainders(8 * len(frame))[bit])

    def test_several_rows_at_once(self):
        rng = np.random.default_rng(2)
        frames = [modulator.extended_squitter(int(rng.integers(1, 1 << 24)), rng.bytes(7)) for _ in range(5)]
        rows = np.frombuffer(b"".join(frames), dtype=np.uint8).reshape(5, 14).copy()
        rows[3, 9] ^= 0x10
        self.assertEqual(mode_s.syndromes(rows).tolist()[:3], [0, 0, 0])
        self.assertNotEqual(int(mode_s.syndromes(rows)[3]), 0)

    def test_no_parity_word_of_fewer_than_six_bits(self):
        # What makes correcting one bit safe: no error of two to four bits
        # leaves the remainder of one bit, or none, nor does one of five:
        # no three bits' remainder is a pair's.
        for bits in (mode_s.LONG_BITS, mode_s.SHORT_BITS):
            single = mode_s._remainders(bits)
            self.assertEqual(len(set(single)), bits)
            self.assertNotIn(0, single)
            pairs = [a ^ b for a, b in itertools.combinations(single, 2)]
            self.assertEqual(len(set(pairs)), len(pairs))
            self.assertFalse(set(pairs) & set(single))
            self.assertNotIn(0, pairs)
            pair_set = set(pairs)
            self.assertFalse(any(a ^ b ^ c in pair_set or a ^ b ^ c in (0, *single)
                                 for a, b, c in itertools.combinations(single, 3)))

    def test_a_frame_has_7_or_14_bytes(self):
        with self.assertRaises(ValueError):
            mode_s.syndrome(bytes(10))

    def test_frame_fields(self):
        frame = Frame(12.5, modulator.extended_squitter(0xABCDEF, bytes(7), 18))
        self.assertEqual(frame.downlink_format, 18)
        self.assertEqual(frame.address, 0xABCDEF)
        self.assertEqual(Frame(0.0, modulator.all_call_reply(0x123456)).address, 0x123456)


class FinderTest(unittest.TestCase):

    def assertFound(self, frames: list[Frame], sent: list[Sent], tolerance: float = 0.3):
        self.assertEqual([frame.data for frame in frames], [each.data for each in sent])
        for frame, each in zip(frames, sent):
            self.assertLess(abs(frame.start - each.start), tolerance)
            self.assertFalse(frame.corrected)

    def test_finds_every_frame_alone(self):
        for rate_hz in (2_400_000.0, 3_200_000.0, 8_000_000.0):
            with self.subTest(rate_hz=rate_hz):
                rng = np.random.default_rng(3)
                sent = spaced(rng, squitters(rng, 40), gap=900.0 * rate_hz / RATE_HZ)
                scene = Scene(rate_hz, sent, seed=4)
                self.assertFound(decode(scene, round(sent[-1].start) + 3000, (round(rate_hz / 30),)), sent)

    def test_blocks_of_any_size(self):
        rng = np.random.default_rng(5)
        sent = spaced(rng, squitters(rng, 30), gap=1001.0)
        scene = Scene(RATE_HZ, sent, seed=6)
        count = round(sent[-1].start) + 3000
        whole = decode(scene, count, (count,))
        self.assertFound(whole, sent)
        for sizes in ((1, 77, 290, 291, 292, 5000), (13,), (BLOCK // 7, 1)):
            with self.subTest(sizes=sizes):
                self.assertEqual(decode(scene, count, sizes), whole)

    def test_the_first_frame_and_the_last(self):
        rng = np.random.default_rng(7)
        sent = spaced(rng, squitters(rng, 2), first=0.0, gap=BLOCK - 290.0)   # the last ends within the block
        scene = Scene(RATE_HZ, sent, seed=8)
        self.assertLess(sent[-1].start + sent[-1].duration(RATE_HZ), BLOCK)
        finder = FrameFinder(RATE_HZ)
        first = finder.process(scene.block(0, BLOCK))
        self.assertFound(first, sent[:1])
        self.assertFound(finder.process(scene.block(BLOCK, 300)), sent[1:])   # within the block, it waited

    def test_nothing_in_noise(self):
        scene = Scene(RATE_HZ, [], seed=9)
        finder = FrameFinder(RATE_HZ, correct=True)
        for index in range(30):
            self.assertEqual(finder.process(scene.block(index * BLOCK, BLOCK)), [])
        self.assertEqual(finder.activity.samples, 30 * BLOCK)

    def test_silence(self):
        self.assertEqual(FrameFinder(RATE_HZ).process(np.zeros(BLOCK, dtype=np.complex64)), [])

    def test_samples_that_are_not_numbers(self):
        # A block of them, or a few among the frames: silence, the frames
        # around them still found, the next blocks unharmed.
        rng = np.random.default_rng(17)
        sent = spaced(rng, squitters(rng, 12), gap=1200.0)
        scene = Scene(RATE_HZ, sent, seed=18)
        samples = scene.block(0, round(sent[-1].start) + 3000)
        samples[round(sent[5].start) - 200:round(sent[5].start) - 150] = np.nan
        samples[round(sent[8].start) - 100] = complex(np.inf, 0.0)
        finder = FrameFinder(RATE_HZ)
        self.assertEqual(finder.process(np.full(BLOCK, np.nan, dtype=np.complex64)), [])
        found = finder.process(samples)
        self.assertFound([dataclasses.replace(frame, start=frame.start - BLOCK) for frame in found], sent)

    def test_short_and_long_frames_at_one_level(self):
        # An acquisition squitter's amplitude from its own 56 bits, never
        # from what follows them.
        for rate_hz in (2_400_000.0, 3_200_000.0):
            with self.subTest(rate_hz=rate_hz):
                rng = np.random.default_rng(19)
                sent = spaced(rng, squitters(rng, 30), gap=900.0 * rate_hz / RATE_HZ)
                frames = decode(Scene(rate_hz, sent, seed=20), round(sent[-1].start) + 3000)
                self.assertEqual({frame.downlink_format for frame in frames}, {11, 17, 18})
                for frame in frames:
                    self.assertAlmostEqual(20 * np.log10(frame.amplitude / modulator.amplitude(LEVEL_DB)), 0.0,
                                           delta=0.5)

    def test_sets_aside_other_formats(self):
        rng = np.random.default_rng(10)
        replies = [modulator.surveillance_reply(form, int(rng.integers(1, 1 << 24)),
                                                rng.bytes(10 if form >= 16 else 3))
                   for form in (4, 5, 20, 21) * 5]
        damaged = bytearray(modulator.extended_squitter(0x3C6F21, rng.bytes(7)))
        damaged[8] ^= 0x04
        sent = spaced(rng, replies + [bytes(damaged)])
        scene = Scene(RATE_HZ, sent, seed=11)
        self.assertEqual(decode(scene, round(sent[-1].start) + 3000, correct=True), [])

    def test_weak_frames_bring_no_false_ones(self):
        rng = np.random.default_rng(12)
        sent = spaced(rng, squitters(rng, 60), level_db=3.0, gap=300.0)
        scene = Scene(RATE_HZ, sent, seed=13)
        found = decode(scene, round(sent[-1].start) + 3000, correct=True)
        self.assertTrue({frame.data for frame in found} <= {each.data for each in sent})

    def test_a_busy_sky_brings_no_false_frames(self):
        scene = modulator.busy_sky(RATE_HZ, 1.0, 1000.0, seed=14)
        found = decode(scene, round(RATE_HZ), correct=True)
        sent = {}
        for each in scene.frames:
            sent.setdefault(each.data, []).append(each.start)
        for frame in found:
            self.assertTrue(any(abs(frame.start - start) < 2.5 for start in sent.get(frame.data, ())), frame)
        ends = [each.start + each.duration(RATE_HZ) for each in scene.frames]
        alone = [each for index, each in enumerate(scene.frames)
                 if each.level_db >= 20 and each.downlink_format in (11, 17, 18)
                 and max(ends[:index], default=-1.0) <= each.start
                 and (index + 1 == len(ends) or scene.frames[index + 1].start >= ends[index])]
        missed = {each.data for each in alone} - {frame.data for frame in found}
        self.assertFalse(missed)
        self.assertGreater(len(alone), 200)

    def test_rates_below_two_megasamples(self):
        for rate_hz in (1_999_999.0, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                FrameFinder(rate_hz)

    def test_samples_in_one_row(self):
        with self.assertRaises(ValueError):
            FrameFinder(RATE_HZ).process(np.zeros((2, 100), dtype=np.complex64))


class CorrectionTest(unittest.TestCase):
    """One bit read wrong: a pulse, a little stronger than the bit's own, in
    the half that should be quiet."""

    ADDRESS = 0x4B1D07

    def scene(self, first_address: int, bits: tuple[int, ...] = (60,)) -> tuple[np.ndarray, bytes]:
        squitter = modulator.extended_squitter(self.ADDRESS, bytes.fromhex("58b986d0b3bd25"))
        sent = [Sent(500.3, modulator.all_call_reply(first_address), LEVEL_DB, 0.4),
                Sent(2000.6, squitter, LEVEL_DB, 1.1)]
        samples = Scene(RATE_HZ, sent, seed=16).block(0, 6000)
        chip = modulator.CHIP_S * RATE_HZ
        values = np.unpackbits(np.frombuffer(squitter, dtype=np.uint8))
        for bit in bits:
            quiet_half = 16 + 2 * bit + int(values[bit])       # a one's second half, a zero's first
            first, pulse = modulator.keyed([1], sent[1].start + quiet_half * chip, RATE_HZ,
                                           1.15 * modulator.amplitude(LEVEL_DB), 1.1)
            samples[first:first + pulse.size] += pulse
        return samples, squitter

    def test_corrects_one_bit_of_an_aircraft_heard(self):
        samples, squitter = self.scene(self.ADDRESS)
        frames = FrameFinder(RATE_HZ, correct=True).process(samples)
        self.assertEqual([frame.corrected for frame in frames], [False, True])
        self.assertEqual(frames[1].data, squitter)
        self.assertAlmostEqual(frames[1].start, 2000.6, delta=0.3)

    def test_never_for_an_aircraft_not_heard(self):
        samples, _ = self.scene(0x700001)
        self.assertEqual([frame.downlink_format for frame in FrameFinder(RATE_HZ, correct=True).process(samples)],
                         [11])

    def test_never_without_asking(self):
        samples, _ = self.scene(self.ADDRESS)
        self.assertEqual([frame.downlink_format for frame in FrameFinder(RATE_HZ).process(samples)], [11])

    def test_never_two_bits(self):
        samples, _ = self.scene(self.ADDRESS, bits=(40, 75))
        self.assertEqual([frame.downlink_format for frame in FrameFinder(RATE_HZ, correct=True).process(samples)],
                         [11])


class ModulatorTest(unittest.TestCase):

    def test_frames_formats_and_lengths(self):
        self.assertEqual(len(modulator.extended_squitter(1, bytes(7))), 14)
        self.assertEqual(len(modulator.all_call_reply(1)), 7)
        reply = modulator.surveillance_reply(20, 0x00FACE, bytes(10))
        self.assertEqual(reply[0] >> 3, 20)
        self.assertEqual(mode_s.syndrome(reply), 0x00FACE)       # the address overlaid on the parity
        with self.assertRaises(ValueError):
            modulator.surveillance_reply(4, 1, bytes(10))
        with self.assertRaises(ValueError):
            modulator.extended_squitter(1, bytes(6))

    def test_each_pulse_integrated_over_each_sample(self):
        sent = Sent(10.37, modulator.all_call_reply(0x123456), 20.0, 0.7, 0.0)
        first, wave = modulator.waveform(sent, RATE_HZ)
        self.assertEqual(first, 10)
        bits = np.unpackbits(np.frombuffer(sent.data, dtype=np.uint8))
        chips_on = sum(modulator.PREAMBLE_CHIPS) + bits.size
        on_time = chips_on * modulator.CHIP_S * RATE_HZ
        self.assertAlmostEqual(float(np.abs(wave).sum()), modulator.amplitude(20.0) * on_time, places=4)
        self.assertLessEqual(float(np.abs(wave).max()), modulator.amplitude(20.0) * (1 + 1e-6))

    def test_the_noise(self):
        noise = Scene(RATE_HZ, [], seed=17).block(1000, 200_000)
        self.assertAlmostEqual(float(np.mean(np.abs(noise) ** 2)), modulator.NOISE_RMS ** 2, delta=0.02 * 1e-3)
        self.assertTrue(np.array_equal(Scene(RATE_HZ, [], seed=17).block(1000, 200_000), noise))

    def test_a_busy_sky(self):
        scene = modulator.busy_sky(RATE_HZ, 2.0, 1000.0, seed=18)
        self.assertTrue(1800 < len(scene.frames) < 2200)
        formats = [each.downlink_format for each in scene.frames]
        self.assertAlmostEqual(formats.count(11) / len(formats), 0.25, delta=0.04)
        self.assertAlmostEqual(sum(form in (17, 18) for form in formats) / len(formats), 0.5, delta=0.04)
        self.assertEqual({each.level_db for each in scene.frames}, set(modulator.LEVELS_DB))
        end = 2.0 * RATE_HZ - 2 * modulator.LONGEST_S * RATE_HZ
        self.assertTrue(all(0 <= each.start < end for each in scene.frames))
        self.assertTrue(all(abs(each.offset_hz) <= modulator.OFFSET_HZ for each in scene.frames))
        addresses = {int.from_bytes(each.data[1:4], "big") for each in scene.frames if each.downlink_format in (11, 17)}
        self.assertLessEqual(len(addresses), modulator.AIRCRAFT)
        self.assertEqual([each.data for each in modulator.busy_sky(RATE_HZ, 2.0, 1000.0, seed=18).frames],
                         [each.data for each in scene.frames])


if __name__ == "__main__":
    unittest.main()
