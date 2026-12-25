"""Meteor-M's LRPT blocks (radiolack/plugins/lrpt_demod.py, ccsds.py,
lrpt.py and msumr.py) against the test modulator (tests/lrpt_modulator.py),
written apart from them: the codes, the link's layers, the packets and the
images, and the demodulator on a short pass."""

from __future__ import annotations

import dataclasses
import math
import tracemalloc
import unittest
from collections.abc import Callable, Iterable, Iterator
from typing import Any
from unittest import mock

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


def peak_of(work: Callable[[], Any]) -> int:
    """The most memory, in bytes, that ``work`` holds at once."""
    tracemalloc.start()
    try:
        work()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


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
        # A fade of 1.2 s takes little more than itself: the blocks are short beside the 18 s of the branches.
        fade, middle = 192_000, 4 * 80 * 4096
        sent[middle - fade // 2:middle + fade // 2] = rng.integers(-60, 61, fade)
        out = lrpt.deinterleave(sent)
        wrong = np.count_nonzero(np.sign(out.bits) != levels[:len(out.bits)])
        self.assertLess(wrong / len(out.bits), 1.5 * fade / (len(sent) - 80 * 5000))

    def test_deinterleaving_keeps_step_over_bits_lost_and_a_fade(self) -> None:
        # Short branches, which span fewer than 5 of the markers' blocks, short too.
        for module, name, value in ((modulator, "BRANCH_BITS", 16), (lrpt, "BRANCH_DELAY", 36 * 16),
                                    (lrpt, "MARKER_BLOCK", 80 * 64)):
            self.enterContext(mock.patch.object(module, name, value))
        rng, block = np.random.default_rng(11), 80 * 64
        levels = (2 * rng.integers(0, 2, 72 * 64 * 40) - 1).astype(np.int8)
        sent = soft(modulator.interleaved(levels, rng))
        noise = rng.integers(-60, 61, 3 * block).astype(np.int8)
        middle = 20 * block + 700
        for name, stream, blocks in (
                ("whole", sent, 0), ("3 bits lost", np.concatenate((sent[:middle], sent[middle + 3:])), 1),
                ("3 bits gained", np.concatenate((sent[:middle], noise[:3], sent[middle:])), 1),
                ("a fade", np.concatenate((sent[:middle], noise, sent[middle + len(noise):])), 4)):
            with self.subTest(name):
                out = lrpt.deinterleave(stream)
                wrong = np.sign(out.bits) != levels[:len(out.bits)]
                # The blocks that it cuts alone, spread over the branches' span: every bit after them as sent.
                self.assertLessEqual(int(wrong.sum()), blocks * 72 * 64)
                self.assertFalse(wrong[:15 * 72 * 64].any() or wrong[25 * 72 * 64:].any())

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

    def test_the_80k_mode_told_by_any_of_its_blocks(self) -> None:
        # A fade over the first blocks, or a cut that moves the markers, hides nothing from the others.
        rng, block = np.random.default_rng(10), 80 * 256
        sent = soft(modulator.interleaved((2 * rng.integers(0, 2, 72 * 1100) - 1).astype(np.int8), rng))
        noise = rng.integers(-60, 61, len(sent)).astype(np.int8)
        with mock.patch.object(lrpt, "MARKER_BLOCK", block):
            self.assertTrue(lrpt.marked(sent))
            self.assertTrue(lrpt.marked(np.concatenate((noise, sent[33:]))))
            self.assertTrue(lrpt.marked(np.concatenate((sent[33:], noise))))
            between = np.concatenate((noise[:3 * block // 10], sent[33:33 + 7 * block // 5], noise))
            self.assertTrue(lrpt.marked(between))               # astride two blocks, 70% of each
            self.assertFalse(lrpt.marked(noise))
            self.assertTrue(lrpt.marked(sent[:80 * 100]))       # shorter than a block

    def test_what_is_read_at_once_changes_nothing(self) -> None:
        # Frames astride two slices, at any place of them, the batches' too.
        for dual_basis in (False, True):
            passing = modulator.Pass(seconds=1.2, level_db=10, dual_basis=dual_basis)
            stream = with_errors(lrpt.patterned(soft(passing.levels)[5:], 2, 1), 0.02, 1)
            whole = lrpt.link(stream, "72k", coded=True)
            self.assertEqual((whole.failed, whole.dual_basis), (0, dual_basis))
            for bits in (1 << 10, 5_000):
                with self.subTest(dual_basis=dual_basis, bits=bits), mock.patch.object(lrpt, "SLICE_BITS", bits), \
                        mock.patch.object(lrpt, "VITERBI_ROWS", 3), mock.patch.object(lrpt, "BASIS_FRAMES", 3), \
                        mock.patch.object(ccsds, "CODEWORDS", 5):
                    self.assertEqual(lrpt.link(stream, "72k", coded=True), whole)
                    np.testing.assert_array_equal(lrpt.differential(stream[:4 * bits + 3]),
                                                  self.differential(stream[:4 * bits + 3]))

    @staticmethod
    def differential(bits: np.ndarray) -> np.ndarray:
        """``lrpt.differential`` a bit at a time."""
        out = [0, 0]
        for index in range(2, len(bits)):
            product = int(bits[index]) * int(bits[index - 2]) * (-1 if index % 2 else 1)
            out.append(int(math.copysign(math.sqrt(abs(product)), product)))
        return np.array(out, np.int8)

    def test_a_long_pass_takes_little_memory_beyond_its_bits(self) -> None:
        count = 2_000_000
        noise = np.random.default_rng(12).integers(-127, 128, count).astype(np.int8)
        with mock.patch.object(lrpt, "SLICE_BITS", 1 << 14), mock.patch.object(lrpt, "MARKER_BLOCK", 80 * 64), \
                mock.patch.object(lrpt, "BRANCH_DELAY", 36 * 16):
            self.assertLess(peak_of(lambda: lrpt.frames(noise)), count / 2)
            for step in (lrpt.differential, lrpt.deinterleave):       # which give a byte a bit
                self.assertLess(peak_of(lambda: step(noise)), 1.5 * count)
        codewords = np.random.default_rng(13).integers(0, 256, (800, 255))
        with mock.patch.object(ccsds, "CODEWORDS", 16):
            self.assertLess(peak_of(lambda: ccsds.ReedSolomon().syndromes(codewords)), 800 * 255 * 32)

    def test_the_link_tells_its_progress_and_may_be_stopped(self) -> None:
        stream = soft(modulator.Pass(seconds=1.2, level_db=10).levels)
        shares: list[float] = []
        with mock.patch.object(lrpt, "VITERBI_ROWS", 3):
            lrpt.link(stream, "72k", True, progress=shares.append)
            self.assertGreater(len(shares), 4)
            self.assertEqual((shares, shares[-1]), (sorted(shares), 1.0))
            for after in range(1, len(shares) + 1):

                def stop(share: float) -> None:
                    told.append(share)
                    if len(told) == after:
                        raise InterruptedError

                told: list[float] = []
                with self.assertRaises(InterruptedError):
                    lrpt.link(stream, "72k", True, progress=stop)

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

    def test_another_virtual_channel_and_idle_units_cost_no_packet(self) -> None:
        units = [ccsds.Vcdu.read(bytes(unit)) for unit in self.passing.frames]
        expected = packets_of(units)
        mixed = []
        for index, unit in enumerate(units):
            if index % 5 == 2:      # another channel's, with a count of its own
                mixed.append(dataclasses.replace(unit, vcid=12, counter=index // 5, first_header=ccsds.NO_HEADER,
                                                 zone=bytes(ccsds.ZONE_BYTES)))
            mixed.append(unit)
        self.assertEqual(packets_of(mixed), expected)
        idle = dataclasses.replace(units[20], first_header=ccsds.IDLE_DATA, zone=b"\x55" * ccsds.ZONE_BYTES)
        later = [dataclasses.replace(unit, counter=unit.counter + 1) for unit in units[20:]]
        self.assertEqual(packets_of([*units[:20], idle, *later]), expected)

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

    def packets(self, strips: Iterable[int]) -> Iterator[tuple[int, int, bytes]]:
        """The packets of ``strips`` of a pass, whose sequence count and
        clock run on between them."""
        picture = self.passing.picture
        for strip in strips:
            sequence, milliseconds = strip * msumr.PERIOD, 36_000_000 + strip * modulator.STRIP_MS
            for apid in modulator.APIDS:
                for packet in range(msumr.PACKETS_PER_LINE):
                    yield apid, sequence % msumr.SEQUENCE_MODULO, modulator.image_packet(
                        apid, 0, milliseconds, packet, picture.quality,
                        picture.data[(apid, strip % picture.strips, packet)])[6:]
                    sequence += 1
            yield (msumr.TELEMETRY_APID, sequence % msumr.SEQUENCE_MODULO,
                   modulator.time_stamp(milliseconds) + bytes(114))

    def test_a_long_gap_leaves_the_later_strips_in_their_place(self) -> None:
        # The count turns every 381 strips, 7.6 minutes: it may turn unseen in a gap, once, twice or more.
        for later in (150, 250, 400, 900):
            with self.subTest(later=later):
                gathered = msumr.Channels()
                for packet in self.packets((370, 371, 370 + later, 371 + later)):
                    gathered.add(*packet)
                channels = gathered.channels()
                self.assertEqual(gathered.origin // msumr.PERIOD, 370)
                for apid in modulator.APIDS:
                    self.assertEqual(sorted(channels[apid].strips), [0, 1, later, later + 1])
                    self.assertEqual(channels[apid].whole_lines(), 32)
                self.assertEqual(gathered.misplaced, 0)

    def test_another_application_s_packets_are_left_aside(self) -> None:
        gathered = msumr.Channels()
        for index, (apid, sequence, data) in enumerate(self.packets(range(4))):
            gathered.add(apid, sequence, data)
            if index % 10 == 0:         # one with a count of its own
                gathered.add(100, 9000 if index % 20 else 100, data)
        channels = gathered.channels()
        self.assertEqual({apid: sorted(channel.strips) for apid, channel in channels.items()},
                         {apid: [0, 1, 2, 3] for apid in modulator.APIDS})
        self.assertEqual(gathered.unread + gathered.misplaced, 0)

    def test_codes_cut_short_or_made_up_never_raise(self) -> None:
        header = modulator.time_stamp(0) + bytes((0, 0, 0, 0xFF, 0xF0, modulator.QUALITY))
        for packet in (0, 5):
            data = self.passing.picture.data[(65, 1, packet)]
            self.assertIsNotNone(msumr.read_packet(65, 0, header + data))
            for length in range(len(data)):
                self.assertIsNone(msumr.read_packet(65, 0, header + data[:length]), length)
        rng = np.random.default_rng(11)
        for length in (1, 2, 5, 20, 100):
            for _ in range(100):
                msumr.read_packet(65, 0, header + rng.integers(0, 256, length).astype(np.uint8).tobytes())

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

    def test_silence_keeps_the_count_of_the_bits(self) -> None:
        # Several chunks of it, in the place of samples lost: what comes after them stays in its place.
        rate_hz, symbol_rate = modulator.CHANNEL_RATE_HZ, lrpt.symbol_rate("80k")
        samples = modulator.Pass(seconds=0.7, level_db=10, mode="80k", seed=3).samples(0, round(0.7 * rate_hz))
        samples[round(0.2 * rate_hz):round(0.5 * rate_hz)] = 0
        bits = lrpt_demod.demodulate(samples, rate_hz, symbol_rate, chunk_s=0.05, warmup_s=0.03).bits
        self.assertLessEqual(abs(len(bits) - 2 * 0.7 * symbol_rate), 8)

    def alike(self, sound: np.ndarray, other: np.ndarray, first: int, last: int) -> float:
        """How well ``other`` agrees with ``sound``'s bits from ``first`` to ``last``, but for a shift and the signs
        of I and Q, 1 when they all do."""
        signs = [np.sign(each.astype(int)) for each in (sound, other)]
        expected = signs[0][first:last].reshape(-1, 2)
        return max(float(np.abs(np.mean(expected * signs[1][start:start + expected.size].reshape(-1, 2), axis=0)).min())
                   for start in range(first - 32, first + 33))

    def test_silence_costs_the_samples_after_it_nothing(self) -> None:
        # In the place of samples lost: over the start of the second chunk, whose gain and carrier come from what
        # follows it, and within that chunk.
        rate_hz, bits_s, seconds = modulator.CHANNEL_RATE_HZ, 2 * 72_000, 0.45
        samples = modulator.Pass(seconds=0.5, level_db=10, offset_hz=2500, seed=3).samples(0, round(seconds * rate_hz))
        cases = [(scale, silence) for scale in (1.0, 0.03) for silence in ((0.0, 0.0), (0.14, 0.18), (0.17, 0.23))]
        stream = np.concatenate([samples.astype(np.complex64) * np.float32(scale) for scale, _ in cases])
        for index, (_, silence) in enumerate(cases):
            begin, end = (index * len(samples) + round(at * rate_hz) for at in silence)
            stream[begin:end] = 0
        # Every case at once, three chunks each.
        bits = lrpt_demod.demodulate(stream, rate_hz, 72_000.0, chunk_s=seconds / 3, warmup_s=0.1).bits
        sound, each = bits, round(seconds * bits_s)
        for index, (scale, silence) in enumerate(cases):
            silent = bits[index * each:]
            if silence == (0.0, 0.0):
                sound = silent
                continue
            with self.subTest(scale=scale, silence=silence):
                first, last = 2 * round((silence[1] + 0.015) * bits_s / 2), 2 * round(0.29 * bits_s / 2)
                self.assertGreater(self.alike(sound, silent, first, last), 0.98)

    def test_a_last_chunk_of_a_few_samples_costs_the_others_nothing(self) -> None:
        rate_hz = modulator.CHANNEL_RATE_HZ
        core = round(0.04 * rate_hz)
        for mode, rest in (("72k", 2), ("80k", 8)):
            samples = modulator.Pass(seconds=0.3, level_db=10, mode=mode, seed=3).samples(0, 4 * core)

            def bits(count: int) -> np.ndarray:
                return lrpt_demod.demodulate(samples[:count], rate_hz, lrpt.symbol_rate(mode), chunk_s=0.04,
                                             warmup_s=0.03).bits.astype(int)

            whole = bits(3 * core)[:-200]       # but its end, which the samples after it change
            self.assertGreater(len(whole), 0.95 * 0.12 * 2 * lrpt.symbol_rate(mode))
            # To the rounding: the samples are not filtered in the same blocks.
            np.testing.assert_allclose(bits(3 * core + rest)[:len(whole)], whole, atol=1)
        with mock.patch.object(lrpt_demod, "TIMING_LIMIT", np.inf):
            bits(3 * core + 8)          # its clock far ahead of the others: cut short, never an error

    def test_what_is_read_at_once_changes_no_bit(self) -> None:
        rate_hz = modulator.CHANNEL_RATE_HZ
        samples = modulator.Pass(seconds=0.4, level_db=6, offset_hz=900, seed=5).samples(0, round(0.4 * rate_hz))
        samples[round(0.21 * rate_hz):round(0.22 * rate_hz)] = 0

        def demodulated(progress: Callable[[float], None] | None = None) -> lrpt_demod.Demodulated:
            return lrpt_demod.demodulate(samples, rate_hz, 72_000.0, chunk_s=0.05, warmup_s=0.03, progress=progress)

        whole = demodulated()
        for rows, symbols in ((1, 7), (3, 1000)):
            with self.subTest(rows=rows, symbols=symbols), mock.patch.object(lrpt_demod, "ROWS", rows), \
                    mock.patch.object(lrpt_demod, "SYMBOLS", symbols):
                shares: list[float] = []
                each = demodulated(shares.append)
                np.testing.assert_array_equal(each.bits, whole.bits)
                self.assertEqual((each.locked, each.poor_joins), (whole.locked, whole.poor_joins))
                # Told while its one batch goes on, not at its end alone.
                self.assertGreaterEqual(len(shares), 7_000 // symbols)
                self.assertEqual((shares, shares[-1]), (sorted(shares), 1.0))

    def test_a_sample_far_too_loud_costs_its_chunk_alone(self) -> None:
        rate_hz = modulator.CHANNEL_RATE_HZ
        core, chunk_bits = round(0.08 * rate_hz), 11_520
        samples = modulator.Pass(seconds=0.5, level_db=10, seed=3).samples(0, 4 * core).astype(np.complex64)
        loud = samples.copy()
        loud[2 * core + round(0.035 * rate_hz)] = 1e12      # in the third chunk alone
        sound, damaged = (lrpt_demod.demodulate(each, rate_hz, 72_000.0, chunk_s=0.08, warmup_s=0.04).bits.astype(int)
                          for each in (samples, loud))
        self.assertLessEqual(abs(len(damaged) - len(sound)), 8)
        before = 2 * chunk_bits - 100
        np.testing.assert_allclose(damaged[:before], sound[:before], atol=1)
        # The last chunk's bits, joined on damaged ones: the same but for a shift and the signs of I and Q.
        self.assertGreater(self.alike(sound, damaged, 3 * chunk_bits + 100, len(sound) - 100), 0.99)

    def test_the_line_tells_a_signal_from_noise(self) -> None:
        count, rate_hz = lrpt_demod.LINE_SAMPLES, modulator.CHANNEL_RATE_HZ
        for seed in range(4):
            passing = modulator.Pass(seconds=0.1, level_db=4, offset_hz=1500, seed=seed)
            self.assertGreaterEqual(lrpt_demod.line_db(passing.samples(0, count), rate_hz), lrpt_demod.LOCK_DB)
            noise = modulator.noise_samples(rate_hz, 0, count, seed)
            self.assertLess(lrpt_demod.line_db(noise, rate_hz), lrpt_demod.LOCK_DB)
        self.assertEqual(lrpt_demod.line_db(np.zeros(count, np.complex64), rate_hz), 0.0)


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

    def test_the_mode_and_coding_chosen_where_the_signal_is(self) -> None:
        # A satellite heard at the end of its recording alone, the middle in noise, without the differential coding.
        rate_hz = modulator.CHANNEL_RATE_HZ
        passing = modulator.Pass(seconds=1.6, level_db=10, differential=False, seed=6)
        heard = passing.samples(0, passing.length())
        samples = np.concatenate((modulator.noise_samples(rate_hz, 0, round(3 * rate_hz), 7), heard))
        with mock.patch.object(lrpt, "DETECT_S", 1.2), mock.patch.object(lrpt, "LOOK_S", 0.2), \
                mock.patch.object(lrpt_demod, "CHUNK_S", 0.1), mock.patch.object(lrpt_demod, "WARMUP_S", 0.05):
            self.assertGreaterEqual(lrpt.strongest(samples, rate_hz), 3 * rate_hz)
            self.assertEqual(lrpt.choose(samples, rate_hz), ("72k", False))
            decoded = lrpt.decode(samples, rate_hz, "72k")          # the mode imposed: the coding alone
            self.assertFalse(decoded.coded)
            self.assertGreaterEqual(decoded.linked.corrected, modulator.frames_carried(passing) - 2)
            # Heard throughout, or nowhere: its middle; shorter than what chooses: all of it.
            self.assertEqual(lrpt.strongest(heard, rate_hz), round(0.2 * rate_hz))
            self.assertEqual(lrpt.strongest(samples[:round(3 * rate_hz)], rate_hz), round(0.9 * rate_hz))
            self.assertEqual(lrpt.strongest(heard[:round(rate_hz)], rate_hz), 0)


if __name__ == "__main__":
    unittest.main()
