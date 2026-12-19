"""Meteor-M's LRPT blocks (radiolack/plugins/lrpt_demod.py, ccsds.py,
lrpt.py and msumr.py) against the test modulator (tests/lrpt_modulator.py),
written apart from them: the codes, the link's layers, the packets and the
images, and the demodulator on a short pass."""

from __future__ import annotations

import unittest

import numpy as np

from radiolack.plugins import ccsds, lrpt, lrpt_demod, msumr
from tests import lrpt_modulator as modulator


def soft(levels: np.ndarray, scale: int = 60) -> np.ndarray:
    return (levels.astype(np.int16) * scale).astype(np.int8)


def with_errors(bits: np.ndarray, share: float, seed: int) -> np.ndarray:
    """Soft bits with ``share`` of them of the wrong sign."""
    rng = np.random.default_rng(seed)
    wrong = rng.random(len(bits)) < share
    return np.where(wrong, -bits, bits).astype(np.int8)


def packets_of(units: list[ccsds.Vcdu]) -> list[ccsds.Packet]:
    gathered = ccsds.Packets()
    return [packet for unit in units for packet in gathered.add(unit)]


class CodesTest(unittest.TestCase):
    def test_randomiser(self) -> None:
        np.testing.assert_array_equal(ccsds.RANDOMISER, modulator.randomiser())
        self.assertEqual(ccsds.RANDOMISER[:5].tobytes().hex(), "ff480ec09a")

    def test_convolutional_code(self) -> None:
        bits = np.random.default_rng(1).integers(0, 2, 4000).astype(np.uint8)
        coded, _ = ccsds.encode_bits(bits)
        np.testing.assert_array_equal(coded, modulator.convolutional(bits))

    def test_viterbi_corrects_errors(self) -> None:
        rng = np.random.default_rng(2)
        bits = rng.integers(0, 2, (3, 8192)).astype(np.uint8)
        levels = np.stack([2 * modulator.convolutional(row).astype(np.int8) - 1 for row in bits])
        noisy = np.stack([with_errors(soft(row), 0.02, seed) for seed, row in enumerate(levels)])
        decoded = ccsds.viterbi(noisy, 0, 8000)
        np.testing.assert_array_equal(decoded, bits[:, :8000])

    def test_reed_solomon_in_both_bases(self) -> None:
        units = np.random.default_rng(3).integers(0, 256, (4, ccsds.VCDU_BYTES)).astype(np.uint8)
        for dual in (False, True):
            with self.subTest(dual=dual):
                blocks = modulator.reed_solomon(units, dual)
                rng = np.random.default_rng(4)
                damaged = blocks.copy()
                for row in range(len(damaged)):
                    for codeword in range(4):
                        places = 4 * rng.choice(255, 16, replace=False) + codeword
                        damaged[row, places] ^= rng.integers(1, 256, 16).astype(np.uint8)
                fixed = ccsds.ReedSolomon(dual).correct(damaged)
                for row, each in enumerate(fixed):
                    self.assertIsNotNone(each.data)
                    np.testing.assert_array_equal(each.data[:ccsds.VCDU_BYTES], units[row])
                    self.assertEqual(each.errors, (16, 16, 16, 16))
                other = ccsds.ReedSolomon(not dual).correct(blocks[:1])
                self.assertIsNone(other[0].data)

    def test_reed_solomon_gives_up_beyond_its_reach(self) -> None:
        units = np.random.default_rng(5).integers(0, 256, (8, ccsds.VCDU_BYTES)).astype(np.uint8)
        blocks = modulator.reed_solomon(units)
        rng = np.random.default_rng(6)
        for row in range(len(blocks)):
            places = 4 * rng.choice(255, 40, replace=False)
            blocks[row, places] ^= rng.integers(1, 256, 40).astype(np.uint8)
        self.assertTrue(all(each.data is None for each in ccsds.ReedSolomon().correct(blocks)))


class LinkTest(unittest.TestCase):
    def test_differential_coding_undone(self) -> None:
        levels = (2 * np.random.default_rng(7).integers(0, 2, 2000) - 1).astype(np.int8)
        undone = lrpt.differential(soft(modulator.differential(levels)))
        np.testing.assert_array_equal(np.sign(undone[2:]), levels[2:])

    def test_deinterleaving(self) -> None:
        rng = np.random.default_rng(8)
        delay = (lrpt.BRANCHES - 1) * lrpt.BRANCH_DELAY
        levels = (2 * rng.integers(0, 2, delay + 72 * 5000) - 1).astype(np.int8)
        sent = soft(modulator.interleaved(levels, rng))
        for pattern in range(4):
            with self.subTest(pattern=pattern):
                stream = lrpt.patterned(sent[37:], pattern, 1)       # cut within a group, signs flipped
                out = lrpt.deinterleave(stream)
                self.assertEqual(out.lost_blocks, 0)
                # The data start with the group after the cut, the second one.
                first = modulator.MARKER_GROUP
                np.testing.assert_array_equal(np.sign(out.bits), levels[first:first + len(out.bits)])

    def test_frames_found_under_every_ambiguity(self) -> None:
        passing = modulator.Pass(seconds=0.6, level_db=10, differential=False)
        sent = soft(passing.levels)
        for pattern in range(4):
            for cut in (0, 5):
                with self.subTest(pattern=pattern, cut=cut):
                    stream = with_errors(lrpt.patterned(sent[cut:], pattern, 1), 0.02, pattern)
                    linked = lrpt.link(stream, "72k", coded=False)
                    self.assertEqual(linked.failed, 0)
                    self.assertGreaterEqual(linked.corrected, len(passing.frames) - 3)
                    counters = [unit.counter for unit in linked.units]
                    self.assertEqual(counters, sorted(counters))
                    for unit in linked.units:
                        np.testing.assert_array_equal(
                            np.frombuffer(bytes(unit.zone), np.uint8),
                            passing.frames[unit.counter][10:])

    def test_dual_basis_chosen(self) -> None:
        passing = modulator.Pass(seconds=0.6, level_db=10, differential=False, dual_basis=True)
        linked = lrpt.link(soft(passing.levels), "72k", coded=False)
        self.assertTrue(linked.dual_basis)
        self.assertGreaterEqual(linked.corrected, len(passing.frames) - 2)

    def test_noise_gives_nothing(self) -> None:
        noise = np.random.default_rng(9).integers(-127, 128, 2_000_000).astype(np.int8)
        for mode, coded in (("72k", True), ("72k", False)):
            self.assertEqual(lrpt.link(noise, mode, coded).corrected, 0)


class ImageTest(unittest.TestCase):
    def setUp(self) -> None:
        self.passing = modulator.Pass(seconds=6.0, level_db=10, differential=False)

    def test_tables(self) -> None:
        for quality in (10, 49, 50, 80, 100):
            np.testing.assert_array_equal(msumr.quantisation(quality), modulator.quantisation(quality))

    def test_packets(self) -> None:
        stream, starts, _ = modulator.packet_stream(self.passing.picture, len(self.passing.sent))
        units = [ccsds.Vcdu.read(bytes(unit)) for unit in self.passing.frames]
        packets = packets_of(units)
        self.assertEqual(len(packets), len([start for start in starts
                                            if start + 20 < len(units) * modulator.ZONE_BYTES]) - 1)
        for packet, start, end in zip(packets, starts, starts[1:]):
            self.assertEqual(stream[start + 6:end], packet.data)

    def test_strips(self) -> None:
        units = [ccsds.Vcdu.read(bytes(unit)) for unit in self.passing.frames]
        gathered = msumr.Channels()
        for packet in packets_of(units):
            gathered.add(packet.apid, packet.sequence, packet.data)
        channels = gathered.channels()
        self.assertEqual(sorted(channels), list(modulator.APIDS))
        carried = modulator.strips_carried(self.passing)
        self.assertGreater(carried, 3)
        for apid, channel in channels.items():
            for strip in range(carried):
                self.assertTrue(channel.came[strip].all())
                difference = channel.strips[strip].astype(int) - modulator.expected_strip(self.passing, strip, apid)
                self.assertLessEqual(np.abs(difference).max(), 2)
            self.assertGreaterEqual(channel.whole_lines(), 8 * carried)
            image = channel.image(0, carried)
            self.assertEqual(image.shape, (8 * (carried + 1), msumr.WIDTH))
            np.testing.assert_array_equal(image[8:16], channel.strips[1])
        self.assertEqual(gathered.unread + gathered.misplaced, 0)

    def test_a_packet_lost_leaves_its_place_black(self) -> None:
        units = [ccsds.Vcdu.read(bytes(unit)) for unit in self.passing.frames]
        gathered = msumr.Channels()
        for index, packet in enumerate(packets_of(units)):
            if index != 50:           # strip 1's packet 7 of channel 64
                gathered.add(packet.apid, packet.sequence, packet.data)
        channel = gathered.channels()[64]
        self.assertFalse(channel.came[1][7])
        self.assertEqual(int(channel.strips[1][:, 7 * 112:8 * 112].max()), 0)

    def test_damaged_codes_unread(self) -> None:
        data = bytearray(self.passing.picture.data[(64, 0, 0)])
        header = modulator.time_stamp(0) + bytes((0, 0, 0, 0xFF, 0xF0, modulator.QUALITY))
        self.assertIsNotNone(msumr.read_packet(64, 0, header + bytes(data)))
        self.assertIsNone(msumr.read_packet(64, 0, header[:8] + bytes((5,)) + header[9:] + bytes(data)))
        self.assertIsNone(msumr.read_packet(64, 0, header[:13] + bytes((0,)) + bytes(data)))


class DemodulatorTest(unittest.TestCase):
    def check(self, mode: str) -> None:
        passing = modulator.Pass(seconds=1.2, level_db=10, mode=mode, offset_hz=1500, clock_ppm=50,
                                 differential=False)
        samples = passing.samples(0, passing.length())
        demodulated = lrpt_demod.demodulate(samples, modulator.CHANNEL_RATE_HZ, modulator.SYMBOL_RATES_HZ[mode],
                                            chunk_s=0.15, warmup_s=0.1)
        self.assertEqual(demodulated.poor_joins, 0)
        hard = np.where(demodulated.bits < 0, -1, 1)
        sent = passing.levels
        best = 0.0
        middle = hard[2000:len(hard) - 2000]
        for shift in range(-48, 48):
            reference = sent[2000 + shift:2000 + shift + len(middle)]
            if len(reference) < len(middle):
                continue
            for pattern in range(4):
                agreement = float(np.mean(lrpt.patterned(middle.astype(np.int8), pattern, shift) == reference))
                best = max(best, agreement)
        self.assertGreater(best, 0.995)

    def test_72k(self) -> None:
        self.check("72k")

    def test_80k(self) -> None:
        self.check("80k")


class ChainTest(unittest.TestCase):
    def test_a_short_pass_into_images(self) -> None:
        passing = modulator.Pass(seconds=2.5, level_db=8, offset_hz=-900, clock_ppm=-50, seed=2)
        decoded = lrpt.decode(passing.samples(0, passing.length()), modulator.CHANNEL_RATE_HZ, "72k", True,
                              chunk_s=0.15, warmup_s=0.1)
        self.assertFalse(decoded.linked.dual_basis)
        self.assertGreaterEqual(decoded.linked.corrected, modulator.frames_carried(passing) - 2)
        first = decoded.origin // msumr.PERIOD
        whole = 0
        for apid, channel in decoded.channels.items():
            for strip, rows in channel.strips.items():
                if channel.came[strip].all():
                    expected = modulator.expected_strip(passing, first + strip, apid)
                    self.assertLessEqual(np.abs(rows.astype(int) - expected).max(), 2)
                    whole += 1
        self.assertGreaterEqual(whole, 3 * (modulator.strips_carried(passing) - 1))


if __name__ == "__main__":
    unittest.main()
