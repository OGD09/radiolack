"""Tests for VDL Mode 2's decoding blocks (radiolack/plugins/vdl2_link.py),
on the test modulator's bursts of fictitious aircraft."""

import math
import unittest

import numpy as np

from radiolack.plugins import vdl2_link as link
from tests import vdl2_modulator as modulator
from tests.vdl2_modulator import Block, Frame, Scene, Transmission

RATE_HZ = link.CHANNEL_RATE_HZ
CLEAR_DB = 40.0
SHORT = Block("2", ".QQ-ABC", "3", "_\x7f", "B")
LONG = Block(text="M01AXX0123" + "TEST REPORT 25\r\n" * 13, more=True)


def carrying(block, **fields):
    return Frame(data=block.data(), **fields)


def scene(*transmissions, tail_s=0.05, seed=3):
    return Scene(RATE_HZ, list(transmissions), seed,
                 max(each.end(RATE_HZ) for each in transmissions) + round(tail_s * RATE_HZ))


def decode(source, size=1_400, change=lambda samples, start: samples):
    """A scene's frames, given to the receiver as the engine gives its
    samples."""
    receiver = link.Receiver()
    return [frame for start in range(0, source.end, size)
            for frame in receiver.process(change(source.block(start, size), start))]


def sent(frame):
    """A frame returned, as the modulator writes it."""
    return Frame((frame.source.kind, frame.source.address), (frame.destination.kind, frame.destination.address),
                 frame.control, frame.data, frame.on_ground, frame.response)


def block(frame):
    """A frame's ACARS block, as the modulator writes it."""
    each = frame.acars
    return Block(each.mode, each.registration, each.acknowledgement, each.label, each.block_id, each.text, each.more)


def bits_of(text):
    return np.array([int(bit) for bit in text], np.uint8)


class HeaderTest(unittest.TestCase):
    @staticmethod
    def header(length):
        clear = "000" + f"{length:017b}"[::-1]
        return bits_of(clear + "".join(str(sum(int(a) & int(b) for a, b in zip(row, clear)) % 2)
                                       for row in modulator.PARITY))

    def test_a_length_is_read_with_any_one_bit_wrong(self):
        for length in (104, 1_992, 9_999, link.LENGTH_MAX):
            header = self.header(length)
            self.assertEqual(link.length_of(header), length)
            for place in range(len(header)):
                wrong = header.copy()
                wrong[place] ^= 1
                self.assertEqual(link.length_of(wrong), length, (length, place))

    def test_a_length_that_no_burst_has_is_refused(self):
        for length in (0, 103, link.LENGTH_MAX + 1, 0x1FFFF):
            self.assertIsNone(link.length_of(self.header(length)), length)

    def test_the_scrambler_is_the_modulator_s(self):
        length = 8 * 300
        clear = modulator.octet_bits(modulator.octets("0" * length))
        scrambled = bits_of(modulator.burst_bits("0" * length))
        size = link.burst_bits(length)
        self.assertEqual(size, link.HEADER_BITS + len(clear))
        read = scrambled[:size] ^ link._SCRAMBLING[:size]
        self.assertEqual(link.length_of(read[:link.HEADER_BITS]), length)
        np.testing.assert_array_equal(read[link.HEADER_BITS:], bits_of(clear))


class RowTest(unittest.TestCase):
    def rows(self):
        rng = np.random.default_rng(5)
        for size in (3, 17, 30, 31, 50, 67, 68, 200, 249):
            data = rng.integers(0, 256, size, np.uint8).tobytes()
            checks = modulator.check_octets(data)
            row = np.zeros(255, np.int64)
            row[:size] = list(data)
            row[249:249 + len(checks)] = list(checks)
            yield rng, row, size, len(checks)

    def test_as_many_wrong_octets_as_half_the_checks_are_put_right(self):
        for rng, row, size, checks in self.rows():
            sent_at = np.array([*range(size), *range(249, 249 + checks)])
            for count in range(checks // 2 + 1):
                for _ in range(20):
                    wrong = row.copy()
                    places = rng.choice(sent_at, count, replace=False)
                    wrong[places] ^= rng.integers(1, 256, count)
                    right = link.put_right(wrong, size, checks)
                    self.assertIsNotNone(right, (size, count))
                    self.assertEqual(right[1], count)
                    np.testing.assert_array_equal(right[0][sent_at], row[sent_at])

    def test_more_wrong_octets_are_never_said_right(self):
        refused = tried = 0
        for rng, row, size, checks in self.rows():
            for _ in range(50):
                wrong = row.copy()
                wrong[rng.choice(size, checks // 2 + 1, replace=False)] ^= int(rng.integers(1, 256))
                right = link.put_right(wrong, size, checks)
                tried += 1
                refused += right is None
                if right is not None:       # another row of the code, near enough: the frame's own check tells
                    self.assertGreater(right[1], 0)
        self.assertGreater(refused, 0.8 * tried)


class FrameTest(unittest.TestCase):
    def test_a_burst_s_frames_come_with_their_addresses_and_their_blocks(self):
        frames = [carrying(LONG, control=0x22, on_ground=True),
                  carrying(SHORT, source=(5, 0x345678), destination=(1, 0xF07FFF), control=0x34, response=True),
                  Frame(control=0xBF, data=b"\x82\x80\x00\x7e\xff\xff")]
        got = decode(scene(Transmission(frames, 500, CLEAR_DB, 400.0, 20.0)))
        self.assertEqual([sent(each) for each in got], frames)
        self.assertEqual([block(each) for each in got[:2]], [LONG, SHORT])
        self.assertIsNone(got[2].acars)
        self.assertEqual({each.corrected for each in got}, {0})
        self.assertEqual(got[0].acars.time_s, got[0].time_s)

    def test_what_a_burst_measures(self):
        source = Transmission([carrying(LONG)], 777, CLEAR_DB, -812.0, -30.0)
        frame, = decode(scene(source))
        self.assertAlmostEqual(frame.time_s, 777 / RATE_HZ + source.word_s, delta=0.1 / modulator.SYMBOLS_PER_S)
        self.assertAlmostEqual(frame.offset_hz, -812.0, delta=5.0)
        power_db = 10 * math.log10(10 ** (CLEAR_DB / 10) * modulator.NOISE_BANDWIDTH_HZ)
        self.assertAlmostEqual(frame.level_db, power_db, delta=0.3)

    def test_only_an_aircraft_is_on_the_ground(self):
        got, = decode(scene(Transmission([carrying(SHORT, source=(4, 0x100001), destination=(1, 0xF00001),
                                                   on_ground=True)], 100, CLEAR_DB)))
        self.assertFalse(got.on_ground)

    def test_the_longest_burst_with_its_carrier_and_its_clock_at_their_worst(self):
        frames = [Frame(control=number << 1, data=LONG.data()) for number in range(7)]
        self.assertLess(len(modulator.data_bits(frames)), link.LENGTH_MAX)
        for offset_hz, clock_ppm in ((1_000.0, 50.0), (-1_000.0, -50.0), (1_000.0, -50.0)):
            with self.subTest(offset_hz=offset_hz, clock_ppm=clock_ppm):
                got = decode(scene(Transmission(frames, 300, 18.0, offset_hz, clock_ppm, 1.0)))
                self.assertEqual([sent(each) for each in got], frames)

    def test_the_same_frames_whatever_the_blocks_sizes(self):
        source = modulator.alone(RATE_HZ, 12, 8, (18.0, 25.0))
        expected = [each.frames[0] for each in source.transmissions]
        for size in (97, 1_400, source.end):
            with self.subTest(size=size):
                self.assertEqual([sent(each) for each in decode(source, size)], expected)

    def test_octets_wrong_on_the_air_are_put_right_and_counted(self):
        clear = modulator.burst_bits(modulator.data_bits([carrying(LONG)]))
        wrong = clear[:200] + "10"[int(clear[200])] + clear[201:]
        got, = decode(scene(Transmission([], 100, CLEAR_DB, bits=wrong)))
        self.assertEqual((block(got), got.corrected), (LONG, 1))

    def test_a_burst_that_cannot_be_put_right_gives_nothing(self):
        clear = modulator.burst_bits(modulator.data_bits([carrying(LONG)]))
        wrong = clear[:200] + "".join("10"[int(bit)] for bit in clear[200:400]) + clear[400:]
        self.assertEqual(decode(scene(Transmission([], 100, CLEAR_DB, bits=wrong))), [])

    def test_a_frame_whose_check_fails_is_left_out_alone(self):
        good, bad = carrying(SHORT), modulator.frame_bits(carrying(LONG))
        bad = bad[:90] + "10"[int(bad[90])] + bad[91:]
        bits = modulator.FLAG + bad + modulator.data_bits([good])
        got = decode(scene(Transmission([], 100, CLEAR_DB, bits=modulator.burst_bits(bits))))
        self.assertEqual([sent(each) for each in got], [good])


class AcarsTest(unittest.TestCase):
    def read(self, data):
        return link.acars_of(data, 0.0, 0.0)

    def test_a_block_whose_check_fails_or_that_lacks_a_part_is_none(self):
        data = LONG.data()
        self.assertIsNotNone(self.read(data))
        for wrong in (b"", data[:3], data[1:], data[:-1], data[:20] + b"\0" + data[21:]):
            self.assertIsNone(self.read(wrong), wrong[:8])
        for text in ("2.QQ-TST", "2.QQ-TST\x15H11TEST"):        # nothing ends it, or its text begins without STX
            checked = text.encode() + (b"\x03" if "H1" in text else b"")
            check = modulator.remainder_bits(modulator.octet_bits(checked), 0)
            sum_ = bytes(int(check[at:at + 8][::-1], 2) for at in (0, 8))
            self.assertIsNone(self.read(link.ACARS + checked + sum_ + b"\x7f"), text)


class ReceiverTest(unittest.TestCase):
    def test_noise_gives_nothing(self):
        self.assertEqual(decode(modulator.quiet(RATE_HZ, 60.0, 2), 42_000), [])

    def test_samples_that_are_not_numbers_are_silence(self):
        source = scene(Transmission([carrying(SHORT)], 3_000, CLEAR_DB))

        def broken(samples, start):
            if start == 0:
                samples[:] = np.nan
            return samples

        self.assertEqual(len(decode(source, 1_400, broken)), 1)

    def test_samples_lost_end_the_burst_under_way_and_keep_the_time(self):
        first = Transmission([carrying(LONG)], 1_000, CLEAR_DB)
        second = Transmission([carrying(SHORT)], first.end(RATE_HZ) + 2_000, CLEAR_DB)
        source = scene(first, second)
        receiver = link.Receiver()
        self.assertEqual(receiver.process(source.block(0, 3_000)), [])
        receiver.restart(1_000)
        got = receiver.process(source.block(4_000, source.end - 4_000))
        self.assertEqual([block(each) for each in got], [SHORT])
        self.assertAlmostEqual(got[0].time_s, second.start / RATE_HZ + second.word_s, delta=1e-5)

    def test_what_it_keeps_does_not_grow(self):
        receiver = link.Receiver()
        receiver.process(modulator.quiet(RATE_HZ, 10.0, 4).block(0, 420_000))
        self.assertLess(len(receiver._kept), 30_000)


if __name__ == "__main__":
    unittest.main()
