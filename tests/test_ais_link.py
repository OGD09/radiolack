"""Tests for AIS's link layer (radiolack/plugins/ais_link.py), on the test
modulator's packets (tests/ais_modulator.py): AX.25's FCS against the
modulator's, bit after bit, the messages' lengths, a frame read from its
bits or refused, and the receiver on the span's channel, both AIS
channels, each method, whatever the blocks, and the noise alone."""

import unittest

import numpy as np

from radiolack.plugins import ais_link, ax25, gmsk
from tests import ais_modulator as modulator

RATE_HZ = ais_link.CHANNEL_RATE_HZ


def messages(count, seed):
    rng = np.random.default_rng(seed)
    return [modulator.message(rng) for _ in range(count)]


def frame_bits(message, end=modulator.FLAG):
    """The data bits that follow a frame's start flag: its data and FCS
    stuffed, then ``end``, and a few zeros."""
    data = modulator.air_order(modulator.payload(message))
    return np.array(modulator.stuffed(data + modulator.fcs(data)) + list(end) + [0] * 8, np.uint8)


def receive(scene, size, methods=gmsk.METHODS):
    receiver = ais_link.Receiver(scene.rate_hz, methods)
    frames = []
    for start in range(0, scene.end, size):
        frames += receiver.process(scene.block(start, min(size, scene.end - start)))
    return frames + receiver.process(scene.block(scene.end, round(0.1 * scene.rate_hz)))


def carried(frames):
    return sorted((frame.channel, frame.data) for frame in frames)


def sent(scene):
    return sorted((each.channel, each.data) for each in scene.transmissions)


class CheckTest(unittest.TestCase):
    def test_ax25_s_fcs_is_ais_s(self):
        rng = np.random.default_rng(1)
        for length in (0, 1, 5, 21, 53, 126):
            with self.subTest(length=length):
                data = bytes(rng.integers(0, 256, length, dtype=np.uint8))
                bits = modulator.fcs(modulator.air_order(data))
                self.assertEqual(ax25.fcs(data), modulator.payload(bits[:8][::-1] + bits[8:][::-1]))

    def test_lengths_by_type(self):
        def of(kind, bits):
            return bytes([kind << 2]) + bytes((bits + 7) // 8 - 1)
        self.assertTrue(ais_link.length_agrees(of(1, 168)))
        self.assertFalse(ais_link.length_agrees(of(1, 160)))
        self.assertTrue(ais_link.length_agrees(of(5, 424)))       # 53 bytes
        self.assertTrue(ais_link.length_agrees(of(18, 168)))
        self.assertTrue(ais_link.length_agrees(of(24, 160)))
        self.assertTrue(ais_link.length_agrees(of(24, 168)))
        self.assertTrue(ais_link.length_agrees(of(8, 56)))
        self.assertTrue(ais_link.length_agrees(of(8, 1008)))
        self.assertFalse(ais_link.length_agrees(of(8, 1016)))
        self.assertFalse(ais_link.length_agrees(of(0, 168)))     # no such type
        self.assertFalse(ais_link.length_agrees(of(28, 168)))
        self.assertFalse(ais_link.length_agrees(b""))


class ReadFrameTest(unittest.TestCase):
    def test_a_frame_is_read(self):
        for message in messages(8, 2):
            with self.subTest(kind=message[:6]):
                self.assertEqual(ais_link.read_frame(frame_bits(message)), modulator.payload(message))

    def test_a_wrong_bit_is_refused(self):
        message = messages(1, 3)[0]
        bits = frame_bits(message)
        for index in (0, 40, 100, 160):
            with self.subTest(index=index):
                changed = bits.copy()
                changed[index] ^= 1
                self.assertNotEqual(ais_link.read_frame(changed), modulator.payload(message))

    def test_a_frame_cut_short_waits(self):
        bits = frame_bits(messages(1, 4)[0])
        for keep in (0, 3, 100, len(bits) - 11):
            with self.subTest(keep=keep):
                self.assertIs(ais_link.read_frame(bits[:keep]), False)

    def test_an_abort_and_noise_are_refused(self):
        aborted = frame_bits(messages(1, 5)[0], end=(0, 1, 1, 1, 1, 1, 1, 1))
        self.assertIsNone(ais_link.read_frame(aborted))
        rng = np.random.default_rng(6)
        refused = [ais_link.read_frame(rng.integers(0, 2, ais_link.MAX_FRAME_BITS + 1).astype(np.uint8))
                   for _ in range(200)]
        self.assertTrue(all(each is None for each in refused))
        # Without six ones within the longest frame, nothing more can come.
        self.assertIsNone(ais_link.read_frame(np.zeros(ais_link.MAX_FRAME_BITS + 1, np.uint8)))


class ReceiverTest(unittest.TestCase):
    def test_both_channels_and_every_method(self):
        scene = modulator.alone(RATE_HZ, 3, 7, levels=(20.0,))
        for methods in (("fm",), ("coherent",), gmsk.METHODS):
            with self.subTest(methods=methods):
                frames = receive(scene, round(RATE_HZ / 30), methods)
                self.assertEqual(carried(frames), sent(scene))
                self.assertEqual({frame.channel for frame in frames}, {"A", "B"})
                self.assertTrue(all(frame.method in methods for frame in frames))

    def test_each_frame_once_at_its_time(self):
        scene = modulator.alone(RATE_HZ, 2, 8, levels=(20.0,))
        frames = receive(scene, round(RATE_HZ / 30))
        self.assertEqual(len(frames), len(scene.transmissions))
        for frame in frames:
            each = next(one for one in scene.transmissions if (one.channel, one.data) == (frame.channel, frame.data))
            # The data starts after the ramp, the training sequence and the flag.
            starts_s = each.start / RATE_HZ + (modulator.RAMP_BITS + modulator.TRAINING_BITS + 8) / gmsk.BAUD
            self.assertAlmostEqual(frame.time_s, starts_s, delta=1e-3)
            self.assertEqual(frame.kind, frame.data[0] >> 2)

    def test_each_frame_s_level_is_its_power_over_its_data(self):
        # The carrier's power at a C/N measured in 25 kHz, the noise in the AIS channel's filter well below it.
        rng = np.random.default_rng(10)
        levels = (14.0, 24.0)
        transmissions = [modulator.Transmission(modulator.message(rng), "A", round((0.05 + 0.1 * index) * RATE_HZ),
                                                level, 300.0) for index, level in enumerate(levels)]
        scene = modulator.Scene(RATE_HZ, transmissions, seed=10, end=round(0.3 * RATE_HZ))
        frames = sorted(receive(scene, round(RATE_HZ / 30)), key=lambda frame: frame.time_s)
        self.assertEqual(len(frames), 2)
        for frame, level in zip(frames, levels):
            expected = 10 * np.log10(10 ** (level / 10) * modulator.NOISE_DENSITY * modulator.NOISE_BANDWIDTH_HZ)
            self.assertAlmostEqual(frame.level_dbfs, expected, delta=1.0)
        self.assertAlmostEqual(frames[1].level_dbfs - frames[0].level_dbfs, 10.0, delta=0.5)

    def test_any_block_size(self):
        scene = modulator.alone(RATE_HZ, 1, 9, levels=(20.0,))
        expected = carried(receive(scene, round(RATE_HZ / 30)))
        self.assertEqual(expected, sent(scene))
        for size in (997, 4_800, 30_001):
            with self.subTest(size=size):
                self.assertEqual(carried(receive(scene, size)), expected)

    def test_noise_alone_gives_nothing(self):
        self.assertEqual(receive(modulator.quiet(RATE_HZ, 4.0, 10), round(RATE_HZ / 30)), [])

    def test_rates(self):
        self.assertTrue(ais_link.rate_holds(RATE_HZ))
        self.assertTrue(ais_link.rate_holds(96_000.0))
        self.assertFalse(ais_link.rate_holds(100_003.0))
        with self.assertRaises(ValueError):
            ais_link.Receiver(100_003.0)


if __name__ == "__main__":
    unittest.main()
