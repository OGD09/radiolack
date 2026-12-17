"""Tests for the ISM sensors' chain of pulses (radiolack/plugins/pulses.py)
on the test modulator's transmissions (tests/ism_modulator.py): the
signals found in the spectrogram, the candidates cut from them, the runs,
the slicers, the checks and the chain as a whole."""

import math
import unittest

import numpy as np

from radiolack.plugins import (ism, ism_meters, ism_remotes, ism_rtl433_nexus, ism_rtl433_tpms_renault, ism_weather,
                               pulses)
from tests import ism_modulator as modulator

SENSORS_HZ = 250_000.0
METERS_HZ = 1_000_000.0
PROTOCOLS = (ism_remotes.PROTOCOLS + ism_rtl433_nexus.PROTOCOLS + ism_weather.PROTOCOLS
             + ism_rtl433_tpms_renault.PROTOCOLS + ism_meters.PROTOCOLS)


def rate_of(coding):
    return METERS_HZ if coding in modulator.MBUS_CODINGS else SENSORS_HZ


def scene_of(transmissions, rate_hz, seed=1, quiet_s=0.2):
    width = modulator.METERS_WIDTH_HZ if rate_hz == METERS_HZ else modulator.SENSORS_WIDTH_HZ
    end = max(each.end(rate_hz) for each in transmissions) + round(quiet_s * rate_hz) if transmissions \
        else round(quiet_s * rate_hz)
    return modulator.Scene(rate_hz, width, list(transmissions), seed, end)


def blocks_of(scene, size):
    for start in range(0, scene.end, size):
        yield scene.block(start, min(size, scene.end - start))


def signals_in(scene, size=None):
    finder = pulses.SignalFinder(scene.rate_hz)
    found = []
    for block in blocks_of(scene, size or round(scene.rate_hz / 30)):
        found += finder.process(block)
    return found


def decoded(scene, size=None, protocols=PROTOCOLS):
    chain = pulses.Chain(scene.rate_hz, protocols)
    frames = []
    for block in blocks_of(scene, size or round(scene.rate_hz / 30)):
        frames += chain.process(block)
    return frames, chain


def one(coding, seed, level_db=15.0, **options):
    rng = np.random.default_rng(seed)
    return modulator.transmission(coding, rng, round(0.05 * rate_of(coding)), level_db, **options)


def runs_from(pairs, start_s=0.0):
    """Runs from (level, seconds) pairs."""
    return pulses.Runs(np.asarray([level for level, _ in pairs], np.int8),
                       np.asarray([seconds for _, seconds in pairs], np.float64), start_s)


class SignalFinderTest(unittest.TestCase):
    def test_a_transmission_is_one_signal_at_its_time_and_frequency(self):
        sent = one(modulator.OOK_MANCHESTER, 1, offset_hz=-40_000.0)
        found = signals_in(scene_of([sent], SENSORS_HZ))
        self.assertEqual(len(found), 1)
        signal = found[0]
        self.assertLessEqual(signal.low_hz, -40_000.0)
        self.assertGreaterEqual(signal.high_hz, -40_000.0)
        self.assertLess(signal.high_hz - signal.low_hz, 60_000.0)     # a keyed carrier's sidebands
        self.assertAlmostEqual(signal.time_s, sent.start / SENSORS_HZ, delta=0.005)
        self.assertAlmostEqual(signal.duration_s, sent.duration_s, delta=0.01)
        self.assertGreater(signal.level_db, 15.0)
        self.assertIsNotNone(signal.keyed)
        self.assertEqual(signal.pieces, ())     # a keyed carrier holds no solid piece

    def test_two_transmissions_at_once_are_two_signals(self):
        first = one(modulator.OOK_PWM, 2, offset_hz=-60_000.0)
        second = one(modulator.OOK_PPM, 3, offset_hz=50_000.0)
        found = sorted(signals_in(scene_of([first, second], SENSORS_HZ)), key=lambda each: each.centre_hz)
        self.assertEqual(len(found), 2)
        self.assertLess(found[0].high_hz, 0.0)
        self.assertGreater(found[1].low_hz, 0.0)

    def test_fsk_gives_solid_pieces_over_its_tones(self):
        sent = one(modulator.FSK_MANCHESTER, 4, offset_hz=10_000.0, deviation_hz=30_000.0)
        pieces = [piece for signal in signals_in(scene_of([sent], SENSORS_HZ)) for piece in signal.pieces]
        self.assertTrue(pieces)
        self.assertLessEqual(min(piece.low_hz for piece in pieces), -20_000.0 + 8_000.0)
        self.assertGreaterEqual(max(piece.high_hz for piece in pieces), 40_000.0 - 8_000.0)

    def test_a_signal_s_bursts_part_at_a_gap(self):
        # Two frames in the same bins 20 ms apart, within a track's gap: one signal, two bursts.
        first, other = (modulator.transmission(modulator.TX35, np.random.default_rng(seed), round(0.3 * SENSORS_HZ),
                                               15.0, offset_hz=30_000.0, deviation_hz=30_000.0) for seed in (6, 7))
        second = modulator.Transmission(other.coding, other.sent, first.end(SENSORS_HZ) + round(0.02 * SENSORS_HZ),
                                        other.level_db, other.offset_hz, chips=other.chips, chip_s=other.chip_s,
                                        deviation_hz=other.deviation_hz)
        found = signals_in(scene_of([first, second], SENSORS_HZ))
        bursts = [burst for signal in found for burst in signal.bursts]
        tile_s = pulses.SignalFinder(SENSORS_HZ).tile / SENSORS_HZ
        starts = sorted(burst.first_tile * tile_s for burst in bursts)
        for sent in (first, second):
            self.assertTrue(any(abs(start - sent.start / SENSORS_HZ) < 0.002 for start in starts), starts)
        self.assertTrue(all(burst.last_tile - burst.first_tile < 0.02 / tile_s for burst in bursts))
        # And the chain reads each frame from its burst.
        frames, _ = decoded(scene_of([first, second], SENSORS_HZ), protocols=ism.PROTOCOLS)
        self.assertEqual([frame.protocol.name for frame in frames], ["LaCrosse TX35DTH-IT"] * 2)

    def test_noise_alone_gives_nothing(self):
        self.assertEqual(signals_in(scene_of([], SENSORS_HZ, quiet_s=3.0)), [])
        self.assertEqual(signals_in(scene_of([], METERS_HZ, quiet_s=1.0)), [])

    def test_any_block_size_finds_the_same_signal(self):
        # The noise followed in steps that the blocks set: the signal itself is the same.
        sent = one(modulator.OOK_PPM, 5)
        spans = {size: max(((signal.start, len(signal.samples))
                            for signal in signals_in(scene_of([sent], SENSORS_HZ), size)), key=lambda span: span[1])
                 for size in (997, 8333, 40_000)}
        self.assertEqual(len(set(spans.values())), 1, spans)

    def test_nothing_is_found_against_the_noise_of_a_few_tiles(self):
        sent = one(modulator.OOK_PPM, 5)
        early = modulator.Transmission(sent.coding, sent.sent, 0, 20.0, sent.offset_hz, runs=sent.runs)
        found = signals_in(scene_of([early], SENSORS_HZ), 64)
        self.assertTrue(found)
        self.assertGreaterEqual(min(signal.first_tile for signal in found), pulses.FLOOR_TILES // 4)

    def test_a_channel_that_never_falls_quiet_still_gives_signals(self):
        # Keyed without a pause longer than a protocol's gap: a steady carrier would join the noise.
        carrier = modulator.Transmission(modulator.OOK_PWM, modulator.Sent("none", b""), 0, 20.0, 30_000.0,
                                         runs=((1, 1e-3), (0, 1e-3)) * 1500)
        found = signals_in(scene_of([carrier], SENSORS_HZ, quiet_s=0.1))
        self.assertGreaterEqual(len(found), 2)
        self.assertTrue(all(signal.duration_s <= pulses.LONGEST_S + 2 * pulses.MARGIN_S + 0.01 for signal in found))


class CutTest(unittest.TestCase):
    def tone(self, rate_hz, offset_hz, count):
        return np.exp(2j * math.pi * offset_hz * np.arange(count) / rate_hz).astype(np.complex64)

    def test_a_band_is_brought_to_zero_hertz_either_way(self):
        for rate_hz, offset_hz, wanted_hz, width_hz in ((SENSORS_HZ, 37_000.0, 25_000.0, 20_000.0),    # decimated
                                                        (SENSORS_HZ, -20_000.0, 200_000.0, 60_000.0)):  # transform
            with self.subTest(wanted_hz=wanted_hz):
                samples = self.tone(rate_hz, offset_hz + 1_000.0, 50_000)
                candidate = pulses.cut(samples, rate_hz, 0.5, offset_hz - width_hz / 2, offset_hz + width_hz / 2,
                                       wanted_hz, 10.0)
                self.assertGreaterEqual(candidate.rate_hz, wanted_hz)
                self.assertAlmostEqual(candidate.centre_hz, offset_hz, delta=rate_hz / 1000)
                middle = candidate.samples[len(candidate.samples) // 4:3 * len(candidate.samples) // 4]
                step = np.angle(np.mean(middle[1:] * np.conj(middle[:-1]))) * candidate.rate_hz / (2 * math.pi)
                self.assertAlmostEqual(step, 1_000.0 + offset_hz - candidate.centre_hz, delta=50.0)
                self.assertAlmostEqual(float(np.median(np.abs(middle))), 1.0, delta=0.05)

    def test_a_neighbour_beyond_the_band_is_rejected(self):
        samples = self.tone(SENSORS_HZ, 60_000.0, 50_000)
        candidate = pulses.cut(samples, SENSORS_HZ, 0.0, -10_000.0, 10_000.0, 25_000.0, 10.0)
        middle = candidate.samples[len(candidate.samples) // 4:3 * len(candidate.samples) // 4]
        self.assertLess(float(np.max(np.abs(middle))), 10 ** (-pulses.DECIMATOR_DB / 20) * 2)

    def test_decimate_by_pieces_matches_the_direct_sum(self):
        rng = np.random.default_rng(6)
        samples = (rng.standard_normal(3 * pulses.DECIMATE_PIECE * 4 + 17)
                   + 1j * rng.standard_normal(3 * pulses.DECIMATE_PIECE * 4 + 17)).astype(np.complex64)
        taps = np.hanning(21)
        output, delay = pulses.decimate(samples, SENSORS_HZ, 12_345.0, taps, 4)
        mixed = samples * np.exp(-2j * math.pi * 12_345.0 * np.arange(len(samples)) / SENSORS_HZ)
        expected = np.convolve(mixed, taps[::-1], mode="valid")[::4]
        self.assertEqual(len(output), len(expected))
        np.testing.assert_allclose(output, expected, atol=1e-3)
        self.assertAlmostEqual(delay, 10 / SENSORS_HZ)


class RunsTest(unittest.TestCase):
    def test_glitches_merge_into_the_run_before(self):
        runs = pulses.merge_glitches(runs_from([(1, 1e-3), (0, 1e-5), (1, 1e-3), (0, 2e-3)]), 1e-4)
        self.assertEqual(runs.levels.tolist(), [1, 0])
        np.testing.assert_allclose(runs.durations, [2.01e-3, 2e-3])

    def test_crossings_are_placed_between_samples(self):
        signal = np.asarray([0.0, 0.0, 1.0, 1.0, 1.0, 0.0, 0.0, 0.0])
        runs = pulses.runs_of(signal, 0.5, 1.0)
        self.assertEqual(runs.levels.tolist(), [0, 1, 0])
        np.testing.assert_allclose(runs.durations, [2.0, 3.0, 3.0])

    def test_an_fsk_candidate_reads_its_tones(self):
        rate = 200_000.0
        chips = [1, 0] * 20 + [1, 1, 0, 0] * 10
        frequency = np.repeat(np.where(np.asarray(chips) == 1, 30_000.0, -30_000.0), 10)
        samples = np.exp(2j * math.pi * np.cumsum(frequency) / rate).astype(np.complex64)
        runs = pulses.fsk_runs(pulses.Candidate(samples, rate, 0.0, 0.0, 20.0), 50e-6)
        self.assertGreaterEqual(len(runs), 40)
        np.testing.assert_allclose(runs.durations[1:20], 50e-6, atol=6e-6)

    def test_too_few_samples_give_no_runs(self):
        samples = np.ones(2, np.complex64)
        self.assertEqual(len(pulses.ook_runs(pulses.Candidate(samples, 50_000.0, 0.0, 0.0, 0.0), 2e-4)), 0)
        self.assertEqual(len(pulses.fsk_runs(pulses.Candidate(samples, 50_000.0, 0.0, 0.0, 0.0), 2e-4)), 0)


class SlicerTest(unittest.TestCase):
    bits = [1, 0, 1, 1, 0, 0, 1, 0, 1, 1]

    def test_pwm(self):
        pairs = []
        for bit in self.bits:
            pairs += [(1, 3e-4), (0, 1e-4)] if bit else [(1, 1e-4), (0, 3e-4)]
        pairs[-1] = (0, 5e-3)
        rows = pulses.Pwm(1e-4, 3e-4, 2e-3).rows(runs_from(pairs + pairs))
        self.assertEqual([row.bits.tolist() for row in rows], [self.bits, self.bits])

    def test_pwm_finds_its_own_width(self):
        pairs = []
        for bit in self.bits * 2:
            pairs += [(1, 1.2e-3), (0, 4e-4)] if bit else [(1, 4e-4), (0, 1.2e-3)]
        rows = pulses.Pwm(None, None, None, short_range_s=(1e-4, 1e-3)).rows(runs_from(pairs))
        self.assertEqual([row.bits.tolist() for row in rows], [self.bits * 2])

    def test_ppm(self):
        pairs = []
        for bit in self.bits:
            pairs += [(1, 5e-4), (0, 2e-3 if bit else 1e-3)]
        pairs += [(1, 5e-4), (0, 4e-3)]
        rows = pulses.Ppm(5e-4, 1e-3, 2e-3, 3e-3).rows(runs_from(pairs))
        self.assertEqual([row.bits.tolist() for row in rows], [self.bits])

    def test_manchester_gives_both_alignments(self):
        halves = [half for bit in self.bits for half in (bit, 1 - bit)]
        pairs = [(0, 2e-3)]
        for half in halves:
            if pairs[-1][0] == half:
                pairs[-1] = (half, pairs[-1][1] + 1e-4)
            else:
                pairs.append((half, 1e-4))
        pairs.append((0, 2e-3))
        # The frame's bits within a row, from the alignment that reads them; the long gap
        # before it may give a bit more.
        rows = ["".join(map(str, row.bits.tolist())) for row in pulses.Manchester(1e-4).rows(runs_from(pairs))]
        self.assertTrue(any("".join(map(str, self.bits)) in row for row in rows), rows)

    def test_nrz(self):
        chips = [0, 1] * 8 + self.bits
        pairs = []
        for chip in chips:
            if pairs and pairs[-1][0] == chip:
                pairs[-1] = (chip, pairs[-1][1] + 1e-5)
            else:
                pairs.append((chip, 1e-5))
        rows = pulses.Nrz(1e-5).rows(runs_from(pairs))
        self.assertEqual([row.bits.tolist() for row in rows], [chips])

    def test_nrz_keeps_the_last_run_that_the_carrier_s_end_lengthens(self):
        # Nine bits of the last run read as 11.5: the row keeps them, rounded, and ends there.
        pairs = [(0, 1e-5), (1, 1e-5)] * 8 + [(0, 1.15e-4), (1, 1e-5), (0, 1e-5)]
        rows = pulses.Nrz(1e-5, longest=16).rows(runs_from(pairs))
        self.assertEqual([row.bits.tolist() for row in rows], [[0, 1] * 8 + [0] * 12])
        # A run beyond the longest still ends a row without joining it.
        rows = pulses.Nrz(1e-5).rows(runs_from(pairs))
        self.assertEqual([row.bits.tolist() for row in rows], [[0, 1] * 8])


class ChecksTest(unittest.TestCase):
    def test_crcs_agree_with_the_bitwise_ones(self):
        rng = np.random.default_rng(8)
        for _ in range(50):
            data = bytes(int(value) for value in rng.integers(0, 256, int(rng.integers(1, 20))))
            for polynomial, initial in ((0x07, 0x00), (0x31, 0x6C), (0x31, 0x00)):
                self.assertEqual(pulses.crc8(data, polynomial, initial), modulator.crc8_bits(data, polynomial, initial))
            self.assertEqual(pulses.crc16(data, 0x3D65), modulator.crc16_bits(data, 0x3D65))

    def test_sums_and_xor(self):
        self.assertEqual(pulses.add_bytes(bytes([0xF0, 0x20])), 0x10)
        self.assertEqual(pulses.xor_bytes(bytes([0xF0, 0x3C])), 0xCC)

    def test_three_of_six_from_the_standards_table(self):
        data = bytes(range(256))
        chips = np.asarray([int(chip) for byte in data
                            for chip in modulator.THREE_OF_SIX[byte >> 4] + modulator.THREE_OF_SIX[byte & 0xF]],
                           np.uint8)
        self.assertEqual(pulses.from_three_of_six(chips), data)
        chips[:6] = 1
        self.assertIsNone(pulses.from_three_of_six(chips))

    def test_a_repeat_rule_needs_identical_rows(self):
        row = pulses.Row(np.asarray([1, 0] * 6, np.uint8), 0.0)
        other = pulses.Row(np.asarray([0, 1] * 6, np.uint8), 0.1)
        self.assertEqual(len(pulses.repeated([row, row, other], 12, 3)), 0)
        self.assertEqual(len(pulses.repeated([row, row, row, other], 12, 3)), 1)
        # Within the bounds, the first bits alone are compared, and given.
        longer = pulses.Row(np.asarray([1, 0] * 6 + [1], np.uint8), 0.2)
        self.assertEqual(len(pulses.repeated([row, row, longer], 12, 3)), 0)
        found = pulses.repeated([longer, row, row], 12, 3, 13)
        self.assertEqual([(each.bits.tolist(), each.start_s) for each in found], [([1, 0] * 6, 0.2)])


class ChainTest(unittest.TestCase):
    def test_each_coding_alone_whatever_the_blocks(self):
        for coding in modulator.SENSOR_CODINGS + modulator.METER_CODINGS:
            sent = one(coding, 9)
            scene = scene_of([sent], rate_of(coding))
            for size in (1_111, round(scene.rate_hz / 30)):
                with self.subTest(coding=coding, size=size):
                    frames, _ = decoded(scene, size)
                    self.assertEqual([(frame.protocol.name, frame.reading.data) for frame in frames],
                                     [(sent.sent.protocol, sent.sent.data)])
                    self.assertAlmostEqual(frames[0].time_s, sent.start / scene.rate_hz, delta=0.06)

    def test_two_sensors_at_once(self):
        scene = modulator.pairs(SENSORS_HZ, modulator.SENSORS_WIDTH_HZ, modulator.SENSOR_CODINGS, 3, 10, 12.0)
        frames, _ = decoded(scene)
        self.assertEqual({(frame.protocol.name, frame.reading.data) for frame in frames},
                         {(each.sent.protocol, each.sent.data) for each in scene.transmissions})

    def test_strong_keyed_carriers_are_read_near_their_carrier(self):
        # Far above the noise, a keyed carrier's edges splash across the whole channel, every bin of
        # which is then as busy as the carrier's: its keyed band follows the carrier's power.
        codings = (modulator.OOK_MANCHESTER, modulator.TX141TH, modulator.SCHRADER_EG53MA4, modulator.KEELOQ,
                   modulator.OOK_PPM, modulator.OOK_PWM)
        rng = np.random.default_rng(21)
        transmissions = []
        start = round(0.6 * SENSORS_HZ)
        for level_db in (30.0, 40.0):
            for coding in codings:
                sent = modulator.transmission(coding, rng, start, level_db, offset_hz=30_000.0)
                transmissions.append(sent)
                start = sent.end(SENSORS_HZ) + round(0.2 * SENSORS_HZ)
        frames, _ = decoded(scene_of(transmissions, SENSORS_HZ, seed=9), protocols=ism.PROTOCOLS)
        self.assertEqual(sorted((frame.protocol.name, frame.reading.data) for frame in frames),
                         sorted((each.sent.protocol, each.sent.data) for each in transmissions))
        for frame in frames:
            self.assertAlmostEqual(frame.offset_hz, 30_000.0, delta=10_000.0)

    def test_a_held_key_gives_one_frame(self):
        # Its repeats outlast LONGEST_S, which splits them into several signals.
        rng = np.random.default_rng(14)
        sent, runs = modulator.ev1527(rng, repeats=50)
        held = modulator.Transmission(modulator.OOK_PWM, sent, 5_000, 15.0, -20_000.0, runs=runs)
        self.assertGreater(held.duration_s, 2 * pulses.LONGEST_S)
        frames, chain = decoded(scene_of([held], SENSORS_HZ))
        self.assertGreaterEqual(chain.activity.signals, 2)
        self.assertEqual([(frame.protocol.name, frame.reading.data) for frame in frames], [(sent.protocol, sent.data)])

    def test_a_protocol_that_needs_a_faster_channel_is_left_out(self):
        _, chain = decoded(scene_of([], SENSORS_HZ, quiet_s=0.1))
        self.assertNotIn(ism_meters.WMBUS_T1, chain.protocols)
        _, chain = decoded(scene_of([], METERS_HZ, quiet_s=0.1))
        self.assertIn(ism_meters.WMBUS_T1, chain.protocols)

    def test_noise_alone_returns_nothing(self):
        frames, chain = decoded(scene_of([], SENSORS_HZ, quiet_s=5.0))
        self.assertEqual(frames, [])
        self.assertEqual(chain.activity.signals, 0)

    def test_a_tone_of_an_fsk_frame_is_not_read_again_by_on_off_keying(self):
        def frame(modulation, time_s, offset_hz):
            protocol = pulses.Protocol(modulation, "tyres", modulation, pulses.Nrz(100e-6), lambda rows: [])
            return pulses.Frame(protocol, pulses.Reading("m", "1", None, {}, b"\x01", 0.0), time_s, offset_hz, 10.0)

        fsk = frame(pulses.FSK, 1.0, 10_000.0)
        tone = frame(pulses.OOK, 1.0002, 50_000.0)              # its higher tone, keyed, starting with it
        later = frame(pulses.OOK, 1.01, 50_000.0)               # another sensor's, after it
        apart = frame(pulses.OOK, 1.0, 10_000.0 + pulses.CLUSTER_SPAN_HZ)  # another sensor's, far from it
        self.assertEqual(pulses._without_tones_keyed([tone, fsk, later, apart]), [fsk, later, apart])
        # Without an FSK frame, on-off keying's frames stay.
        self.assertEqual(pulses._without_tones_keyed([tone, later]), [tone, later])


if __name__ == "__main__":
    unittest.main()
