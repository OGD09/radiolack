"""Tests for DRM's channel decoder (radiolack.drm) against the test
transmitter (tests/drm_modulator.py), with the Viterbi decoder of
drm/radiolack_drm.c compiled here. They need a C compiler, as on Debian
and Ubuntu."""

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from radiolack.drmlib import LIBRARY
from radiolack.drm import coding, fac, layout, mlc, msc, sdc
from radiolack.drm.receiver import Receiver
from tests import drm_modulator as modulator

ROOT = Path(__file__).resolve().parents[1]
COMPILER = shutil.which("cc")
_FOLDER: tempfile.TemporaryDirectory | None = None
_VITERBI = None


def library_path() -> Path:
    """drm/radiolack_drm.c's library, compiled once for the run, in a
    folder that the run removes at its end."""
    global _FOLDER
    if _FOLDER is None:
        _FOLDER = tempfile.TemporaryDirectory(prefix="radiolack-drm-")
        subprocess.run([COMPILER, "-shared", "-fPIC", "-O2", "-Wall", "-Werror",
                        str(ROOT / "drm" / "radiolack_drm.c"), "-o", str(Path(_FOLDER.name) / LIBRARY)],
                       check=True, capture_output=True, timeout=120)
    return Path(_FOLDER.name) / LIBRARY


def viterbi() -> coding.Viterbi:
    """The Viterbi decoder of that library."""
    global _VITERBI
    if _VITERBI is None:
        _VITERBI = coding.Viterbi(ctypes.CDLL(str(library_path())))
    return _VITERBI


class CodingTest(unittest.TestCase):
    def test_the_interleavers_are_permutations(self):
        for size, t0 in ((130, 21), (644, 13), (4674, 21), (2337, 5)):
            self.assertEqual(sorted(coding.interleaver(size, t0)), list(range(size)))

    def test_the_energy_dispersal_is_the_transmitters(self):
        np.testing.assert_array_equal(coding.prbs(1000), modulator.prbs(1000))

    def test_the_crcs_agree_with_the_transmitter(self):
        rng = np.random.default_rng(5)
        for degree, polynomial, taps in ((8, 0x1D, [0, 2, 3, 4]), (16, 0x1021, [0, 5, 12])):
            for length in (1, 64, 300):
                bits = rng.integers(0, 2, length)
                self.assertEqual(coding.crc(bits, degree, polynomial),
                                 coding.bits_value(modulator.crc_bits(list(bits), degree, taps)))

    def test_each_code_rate_punctures_as_the_transmitter(self):
        rng = np.random.default_rng(6)
        names = list(modulator.PUNCTURING)
        for index, name in enumerate(names):
            rx, ry = modulator.rate_size(name)
            sent_b = 2 * 300
            code = coding.punctured(index, 0, index, sent_b)
            info = rng.integers(0, 2, code.info).astype(np.uint8)
            expected = modulator.punctured_code([(name, list(info))], name, sent_b)
            self.assertEqual(list(code.encode(info)), expected, name)
            self.assertEqual(code.sent, sent_b, name)

    @unittest.skipUnless(COMPILER, "a C compiler")
    def test_the_viterbi_decoder_corrects_errors(self):
        rng = np.random.default_rng(7)
        code = coding.punctured(7, 0, 7, 1200)
        info = rng.integers(0, 2, code.info).astype(np.uint8)
        sent = code.encode(info)
        soft = (1 - 2 * sent.astype(float)) + rng.normal(0, 0.6, len(sent))
        self.assertGreater(np.sum((soft < 0) != (sent == 1)), 10)
        np.testing.assert_array_equal(viterbi()(soft, code), info)

    @unittest.skipUnless(COMPILER, "a C compiler")
    def test_the_viterbi_decoder_refuses_metrics_that_its_masks_do_not_take(self):
        code = coding.punctured(4, 0, 4, 100)
        with self.assertRaises(ValueError):
            viterbi()(np.zeros(code.sent - 1), code)


CASES = [(mode, occupancy) for mode in "AB" for occupancy in range(6)] + [(mode, occupancy) for mode in "CD"
                                                                         for occupancy in (3, 5)]
"""Every robustness mode at every spectrum occupancy that it takes."""


class LayoutTest(unittest.TestCase):
    def test_the_cells_are_the_transmitters(self):
        for mode, occupancy in CASES:
            with self.subTest(mode=mode, occupancy=occupancy):
                cells, frame = layout.layout(mode, occupancy), modulator.frame_map(mode, occupancy)
                self.assertEqual((cells.kmin, cells.kmax), (frame.kmin, frame.kmax))
                self.assertEqual(cells.n_mux, frame.n_mux)
                self.assertEqual(len(cells.sdc[0]), len(frame.sdc_cells))
                self.assertEqual(cells.pilots.shape[0], len(frame.pilots))
                for s in range(len(frame.pilots)):
                    expected = frame.pilots[s]
                    found = {k + cells.kmin: cells.pilots[s, k] for k in np.nonzero(cells.is_pilot[s])[0]}
                    self.assertEqual(sorted(found), sorted(expected))
                    for k, value in expected.items():
                        self.assertAlmostEqual(found[k], value)
                fac_cells = [(int(s), int(c) + cells.kmin) for s, c in zip(*cells.fac)]
                self.assertEqual(fac_cells, [(s, k) for s in sorted(modulator.ROBUSTNESS[mode].fac_cells)
                                             for k in modulator.ROBUSTNESS[mode].fac_cells[s]])
                msc_cells = [(int(f), int(s), int(c) + cells.kmin) for f, s, c in zip(*cells.msc)]
                self.assertEqual(msc_cells, frame.msc_cells[:3 * frame.n_mux])

    def test_the_standard_s_cell_counts(self):
        # ES 201 980's tables of the SDC's and the MSC's cells, by occupancy.
        counts = {
            "A": [(167, 1259), (190, 1422), (359, 2632), (405, 2959), (754, 5464), (846, 6118)],
            "B": [(130, 966), (150, 1110), (282, 2051), (322, 2337), (588, 4249), (662, 4774)],
            "C": [None, None, None, (288, 1844), None, (607, 3867)],
            "D": [None, None, None, (152, 1226), None, (332, 2606)],
        }
        for mode, occupancy in CASES:
            cells = layout.layout(mode, occupancy)
            self.assertEqual((len(cells.sdc[0]), cells.n_mux), counts[mode][occupancy], (mode, occupancy))

    def test_mode_d_s_centre_carries_no_gain_reference(self):
        cells = layout.layout("D", 3)
        self.assertFalse(cells.is_pilot[:, cells.column(0)].any())
        self.assertTrue(all(0 not in layout.scattered_pilots(cells.mode, -44, 44, s) for s in range(24)))

    def test_other_modes_and_occupancies_are_refused_by_name(self):
        with self.assertRaisesRegex(layout.Unsupported, "robustness mode E"):
            layout.layout("E", 3)
        for mode in "CD":
            for occupancy in (0, 1, 2, 4):
                with self.assertRaisesRegex(layout.Unsupported, f"spectrum occupancy {occupancy} in robustness mode {mode}"):
                    layout.layout(mode, occupancy)


@unittest.skipUnless(COMPILER, "a C compiler")
class MultilevelTest(unittest.TestCase):
    """The transmitter's cells, without noise, read back."""

    def check(self, code: modulator.Multilevel, scheme: mlc.Scheme, iterations: int = 0):
        rng = np.random.default_rng(8)
        self.assertEqual(scheme.bits, code.bits)
        self.assertEqual((scheme.n1, scheme.n2), (code.n1, code.n2))
        data = rng.integers(0, 2, code.bits).astype(np.uint8)
        cells = code.cells(data)
        bits, sent = scheme.decode(cells, np.ones(len(cells)), viterbi(), iterations)
        np.testing.assert_array_equal(bits, data)
        np.testing.assert_allclose(scheme.remodulate(sent), cells)

    def test_the_fac(self):
        self.check(modulator.Multilevel(4, ["3/5"], ["3/5"], 0, 65, cyclic_tail=True), mlc.fac_scheme(65))

    def test_the_sdc_in_4_qam_and_16_qam(self):
        n = len(modulator.SDC_CELLS)
        self.check(modulator.Multilevel(4, ["1/2"], ["1/2"], 0, n), mlc.sdc_scheme(4, n))
        self.check(modulator.Multilevel(16, ["1/3", "2/3"], ["1/3", "2/3"], 0, n), mlc.sdc_scheme(16, n), 1)

    def test_the_msc_with_equal_and_unequal_protection(self):
        n = modulator.N_MUX
        for qam, protection_a, protection_b, bytes_a in ((16, 0, 1, 0), (16, 0, 1, 100), (64, 0, 1, 0),
                                                         (64, 1, 3, 0), (64, 0, 2, 120), (64, 2, 3, 37)):
            with self.subTest(qam=qam, a=protection_a, b=protection_b, bytes_a=bytes_a):
                self.check(modulator.msc_code(qam, protection_a, protection_b, bytes_a, n),
                           mlc.msc_scheme(qam, protection_a, protection_b, bytes_a, n), 1)

    def test_the_iterations_correct_a_frame_near_the_threshold(self):
        rng = np.random.default_rng(9)
        n = modulator.N_MUX
        code = modulator.msc_code(64, 0, 1, 0, n)
        scheme = mlc.msc_scheme(64, 0, 1, 0, n)
        data = rng.integers(0, 2, code.bits).astype(np.uint8)
        cells = code.cells(data)
        errors = {0: 0, 2: 0}
        for draw in range(4):
            noise = np.random.default_rng(100 + draw)
            noisy = cells + (noise.normal(size=n) + 1j * noise.normal(size=n)) * np.sqrt(10 ** (-15 / 10) / 2)
            for iterations in errors:
                bits, _ = scheme.decode(noisy, np.ones(n), viterbi(), iterations)
                errors[iterations] += int(np.sum(bits != data))
        self.assertGreater(errors[0], 100)
        self.assertEqual(errors[2], 0)

    def test_lengths_that_no_frame_holds_are_refused(self):
        with self.assertRaises(mlc.Unprotectable):
            mlc.msc_scheme(16, 0, 1, 5000, modulator.N_MUX)
        with self.assertRaises(mlc.Unprotectable):
            mlc.msc_scheme(16, 2, 1, 0, modulator.N_MUX)


class ParseTest(unittest.TestCase):
    def test_the_fac_reads_what_the_transmitter_sends(self):
        transmitter = modulator.Transmitter(modulator.Service(msc_qam=16, sdc_qam=4, long_interleaving=False,
                                                              streams=[(0, 600)]))
        found = fac.parse(np.array(transmitter.fac_bits(2), np.uint8))
        self.assertEqual((found.identity, found.frame, found.occupancy), (2, 2, 3))
        self.assertEqual((found.msc_mode, found.sdc_qam, found.long_interleaving), (3, 4, False))
        self.assertEqual((found.services, found.service_id, found.data_service), ((1, 0), 0xE0F001, False))
        bits = np.array(transmitter.fac_bits(0), np.uint8)
        bits[30] ^= 1
        self.assertIsNone(fac.parse(bits))

    def test_the_sdc_reads_what_the_transmitter_sends(self):
        service = modulator.Service(protection_a=1, protection_b=3, streams=[(90, 700), (10, 130)], label="Test 2")
        bits = modulator.Transmitter(service).sdc_bits()
        useful = 20 + 8 * ((len(bits) - 20) // 8)
        found = sdc.parse(bits[:useful])
        self.assertEqual(found.multiplex, sdc.Multiplex(1, 3, (sdc.Stream(90, 700), sdc.Stream(10, 130))))
        self.assertEqual(found.labels, {0: "Test 2"})
        audio = found.audio[0]
        self.assertEqual((audio.stream, audio.coding, audio.sbr, audio.mode, audio.rate, audio.text),
                         (0, 0, True, 1, 3, True))
        broken = bits[:useful].copy()
        broken[40] ^= 1
        self.assertIsNone(sdc.parse(broken))

    def test_streams_take_part_a_then_part_b(self):
        multiplex = sdc.Multiplex(0, 1, (sdc.Stream(2, 3), sdc.Stream(1, 2)))
        data = bytes([10, 11, 20, 12, 13, 14, 21, 22])
        bits = np.unpackbits(np.frombuffer(data + bytes(4), np.uint8))
        self.assertEqual(msc.streams(bits, multiplex), [bytes([10, 11, 12, 13, 14]), bytes([20, 21, 22])])
        self.assertIsNone(msc.streams(bits[:60], multiplex))


@unittest.skipUnless(COMPILER, "a C compiler")
class ReceiverTest(unittest.TestCase):
    """The transmitter's signal through a channel, fed in blocks as the
    radio would."""

    def receive(self, samples: np.ndarray, iterations: int = 1) -> tuple[Receiver, list]:
        receiver = Receiver(viterbi(), iterations=iterations)
        frames = []
        for start in range(0, len(samples), 4096):
            frames.extend(receiver.feed(samples[start:start + 4096]))
        return receiver, frames

    def check(self, service: modulator.Service, channel: modulator.Channel, superframes: int = 7,
              lost: int = 4):
        transmitter = modulator.Transmitter(service)
        receiver, frames = self.receive(channel.apply(transmitter.samples(superframes)))
        self.assertEqual(receiver.status.state, "synchronised")
        self.assertEqual(receiver.status.labels, {0: service.label})
        self.assertGreater(len(frames), 0)
        sent = transmitter.sent
        first = sent.index(frames[0].streams)
        self.assertEqual([frame.streams for frame in frames], sent[first:first + len(frames)])
        self.assertLessEqual(receiver.status.frames_lost, lost)
        return receiver, frames

    def test_64_qam_with_a_frequency_offset_and_noise(self):
        receiver, _ = self.check(modulator.Service(), modulator.Channel(snr_db=20, frequency_hz=97.3))
        self.assertAlmostEqual(receiver.status.frequency_hz, 97.3, delta=0.5)
        self.assertAlmostEqual(receiver.status.snr_db, 20, delta=3)

    def test_a_sample_clock_off_by_50_ppm(self):
        self.check(modulator.Service(), modulator.Channel(snr_db=20, frequency_hz=-131.0, clock_ppm=50), 8)

    def test_an_echo_that_moves(self):
        self.check(modulator.Service(), modulator.Channel(snr_db=18, echo=(60, 0.5, 0.7)))

    def test_16_qam_with_a_4_qam_sdc_and_short_interleaving(self):
        self.check(modulator.Service(msc_qam=16, sdc_qam=4, long_interleaving=False, streams=[(0, 600)]),
                   modulator.Channel(snr_db=12), 6, lost=0)

    def test_unequal_protection_over_two_streams(self):
        _, frames = self.check(modulator.Service(protection_a=0, protection_b=2, streams=[(90, 700), (10, 130)]),
                               modulator.Channel(snr_db=20))
        self.assertEqual([len(stream) for stream in frames[0].streams], [790, 140])

    def test_samples_lost_are_a_jump_that_it_follows(self):
        for count in (640, 7777):
            with self.subTest(lost=count):
                receiver, frames = self.check(modulator.Service(), modulator.Channel(snr_db=20, lost=(150000, count)),
                                              10, lost=12)
                self.assertGreater(len(frames), 10)

    def test_samples_lost_soon_after_the_acquisition(self):
        # The acquisition comes about 0.4 s in: samples lost within two
        # seconds of it, with an echo or without, cost the frames that they
        # cut and those held, never a frame that comes out wrong, and the
        # signal is followed again, within a superframe or two, to its last
        # frame that the interleaving lets out.
        def places(echo, lost):
            transmitter = modulator.Transmitter(modulator.Service())
            receiver, frames = self.receive(
                modulator.Channel(snr_db=20, echo=echo, lost=lost).apply(transmitter.samples(10)))
            self.assertEqual(receiver.status.state, "synchronised")
            sent = transmitter.sent
            return [sent.index(frame.streams) if frame.streams in sent else None for frame in frames]

        last = places(None, None)[-1]
        for at in (30_000, 60_000, 110_000):
            for echo in (None, (60, 0.4, 0.5)):
                with self.subTest(at=at, echo=echo):
                    found = places(echo, (at, 2222))
                    self.assertNotIn(None, found)
                    self.assertEqual(found, sorted(found))
                    self.assertGreaterEqual(len(found), 8)
                    self.assertEqual(found[-1], last)

    def test_a_reserved_msc_mode_is_refused_by_name(self):
        # Modes 1 and 2, hierarchical modulation before ES 201 980's
        # version 4, which reserves them.
        for msc_mode in (1, 2):
            with self.subTest(msc_mode=msc_mode):
                transmitter = modulator.Transmitter(modulator.Service(msc_mode=msc_mode))
                receiver, frames = self.receive(modulator.Channel(snr_db=20).apply(transmitter.samples(3)))
                self.assertEqual(frames, [])
                self.assertEqual((receiver.status.state, receiver.status.unsupported),
                                 ("unsupported", "an MSC mode that the standard reserves"))

    def test_noise_is_no_drm(self):
        rng = np.random.default_rng(10)
        receiver, frames = self.receive(rng.normal(size=4 * 48000) + 1j * rng.normal(size=4 * 48000))
        self.assertEqual((receiver.status.state, frames), ("no signal", []))

    def test_an_am_broadcast_is_named(self):
        rng = np.random.default_rng(11)
        noise = rng.normal(size=4 * 48000) + 1j * rng.normal(size=4 * 48000)
        receiver, frames = self.receive(modulator.am_carrier(4.0, offset_hz=40.0) + 0.05 * noise)
        self.assertEqual((receiver.status.state, frames), ("am", []))

    def test_drm_beside_a_carrier_off_centre_is_still_drm(self):
        transmitter = modulator.Transmitter(modulator.Service())
        samples = modulator.Channel(snr_db=20).apply(transmitter.samples(6))
        tone = 0.1 * np.exp(2j * np.pi * 1000.0 / modulator.FS * np.arange(len(samples)))
        receiver, frames = self.receive(samples + tone)
        self.assertEqual(receiver.status.state, "synchronised")
        self.assertGreater(len(frames), 0)

    def test_ofdm_without_drm_s_pilots_is_no_drm(self):
        receiver, frames = self.receive(modulator.ofdm_noise(704, 256, 200))
        self.assertEqual((receiver.status.state, receiver.status.fac, frames), ("searching", None, []))

    # Robustness mode A, which no broadcast received here uses: the test
    # transmitter's signals alone check it.

    def test_mode_a_in_64_qam_with_a_frequency_offset_and_noise(self):
        receiver, _ = self.check(modulator.Service(robustness="A"),
                                 modulator.Channel(snr_db=20, frequency_hz=-61.7, robustness="A"))
        self.assertEqual(receiver.status.mode, "A")
        self.assertAlmostEqual(receiver.status.frequency_hz, -61.7, delta=0.5)
        self.assertAlmostEqual(receiver.status.snr_db, 20, delta=3)

    def test_mode_a_with_a_clock_off_an_echo_and_samples_lost(self):
        self.check(modulator.Service(robustness="A"),
                   modulator.Channel(snr_db=20, frequency_hz=40.0, clock_ppm=-30, echo=(40, 0.4, 0.2),
                                     lost=(150000, 3333), robustness="A"), 10, lost=12)

    def test_mode_a_in_16_qam_with_unequal_protection_and_short_interleaving(self):
        _, frames = self.check(modulator.Service(robustness="A", msc_qam=16, sdc_qam=4, long_interleaving=False,
                                                 protection_a=0, protection_b=1, streams=[(60, 700)]),
                               modulator.Channel(snr_db=13, robustness="A"), 6, lost=0)
        self.assertEqual([len(stream) for stream in frames[0].streams], [760])

    # Robustness modes C and D, which no broadcast received here uses
    # either.

    # A multiplex frame's bytes in 64-QAM at protection levels 0 and 1, the
    # transmitter's default.
    CAPACITY = {"C": 826, "D": 548}

    def test_modes_c_and_d_with_frequency_and_clock_offsets_and_an_echo(self):
        for mode in "CD":
            with self.subTest(mode=mode):
                receiver, frames = self.check(
                    modulator.Service(robustness=mode, streams=[(0, self.CAPACITY[mode])]),
                    modulator.Channel(snr_db=20, frequency_hz=-83.0, clock_ppm=40, echo=(60, 0.4, 0.5),
                                      robustness=mode), 10)
                self.assertEqual(receiver.status.mode, mode)
                self.assertAlmostEqual(receiver.status.frequency_hz, -83.0, delta=0.5)
                self.assertGreater(len(frames), 15)

    def test_modes_c_and_d_follow_samples_lost(self):
        for mode in "CD":
            for count in (640, 2222, 7777):
                with self.subTest(mode=mode, lost=count):
                    _, frames = self.check(
                        modulator.Service(robustness=mode, streams=[(0, self.CAPACITY[mode])]),
                        modulator.Channel(snr_db=20, lost=(150000, count), robustness=mode), 10, lost=12)
                    self.assertGreater(len(frames), 10)

    def test_modes_c_and_d_in_16_qam_with_unequal_protection_and_short_interleaving(self):
        for mode in "CD":
            with self.subTest(mode=mode):
                _, frames = self.check(
                    modulator.Service(robustness=mode, msc_qam=16, sdc_qam=4, long_interleaving=False,
                                      streams=[(40, 300)]),
                    modulator.Channel(snr_db=13, robustness=mode), 6, lost=0)
                self.assertEqual([len(stream) for stream in frames[0].streams], [340])

    def test_mode_d_takes_an_echo_beyond_mode_b_s_guard(self):
        # Mode D's purpose: a second path 6.25 ms late, within its guard of
        # 7.3 ms and beyond mode B's 5.3 ms, which then decodes nothing.
        echo = (300, 0.5, 0.7)
        self.check(modulator.Service(robustness="D", streams=[(0, self.CAPACITY["D"])]),
                   modulator.Channel(snr_db=22, echo=echo, robustness="D"), 8)
        transmitter = modulator.Transmitter(modulator.Service())
        _, frames = self.receive(modulator.Channel(snr_db=22, echo=echo).apply(transmitter.samples(8)))
        self.assertEqual(frames, [])

    def test_an_echo_nearly_as_strong_as_the_signal(self):
        # 0.7 of the signal, 4 ms late, within the guard of modes B, C and D:
        # the frequency pilots give the integer offset, and the timing
        # follows the first path, which the window keeps whole.
        for mode, doppler in (("B", 0.0), ("B", 1.0), ("C", 0.0), ("D", 0.0)):
            with self.subTest(mode=mode, doppler=doppler):
                capacity = modulator.msc_code(64, 0, 1, 0, modulator.frame_map(mode).n_mux).bits // 8
                receiver, frames = self.check(
                    modulator.Service(robustness=mode, streams=[(0, capacity)]),
                    modulator.Channel(snr_db=25, echo=(192, 0.7, doppler), robustness=mode), 8)
                self.assertGreater(len(frames), 8)

    # The other spectrum occupancies, 4.5 to 20 kHz: the receiver searches
    # on 10 kHz, reads the signal's occupancy in its FAC and takes it.

    def test_each_occupancy_is_read_from_the_fac_and_taken(self):
        for mode, occupancy in (("B", 0), ("B", 1), ("B", 2), ("B", 4), ("B", 5), ("A", 0), ("A", 5),
                                ("C", 5), ("D", 5)):
            with self.subTest(mode=mode, occupancy=occupancy):
                n_mux = modulator.frame_map(mode, occupancy).n_mux
                capacity = modulator.msc_code(64, 0, 1, 0, n_mux).bits // 8
                receiver, frames = self.check(
                    modulator.Service(robustness=mode, occupancy=occupancy, streams=[(0, capacity)]),
                    modulator.Channel(snr_db=20, frequency_hz=31.0, robustness=mode, occupancy=occupancy), 10)
                self.assertEqual((receiver.status.mode, receiver.status.occupancy), (mode, occupancy))
                self.assertEqual(len(frames[0].streams[0]), capacity)

    def test_a_wide_occupancy_with_an_echo_and_samples_lost(self):
        # Samples lost soon after it follows the wide channel.
        receiver, frames = self.check(
            modulator.Service(occupancy=5, streams=[(0, 2000)]),
            modulator.Channel(snr_db=20, echo=(60, 0.4, 0.5), lost=(150000, 2222), occupancy=5), 12, lost=12)
        self.assertGreater(len(frames), 10)
        self.assertEqual(receiver.status.occupancy, 5)

    def test_a_station_in_mode_a_after_one_in_mode_b(self):
        first = modulator.Transmitter(modulator.Service(label="First"))
        second = modulator.Transmitter(modulator.Service(robustness="A", label="Second"))
        samples = np.concatenate([modulator.Channel(snr_db=20).apply(first.samples(5)),
                                  modulator.Channel(snr_db=20, robustness="A").apply(second.samples(16))])
        receiver, frames = self.receive(samples)
        self.assertEqual((receiver.status.state, receiver.status.mode), ("synchronised", "A"))
        self.assertIn("Second", receiver.status.labels.values())
        self.assertIn(frames[-1].streams, second.sent)

    def test_a_channel_cut_at_one_edge_is_incomplete(self):
        transmitter = modulator.Transmitter(modulator.Service())
        samples = modulator.Channel(snr_db=25).apply(transmitter.samples(4))
        spectrum = np.fft.fft(samples)
        frequencies = np.fft.fftfreq(len(samples), 1 / modulator.FS)
        spectrum[frequencies < -1700] = 0
        receiver, _ = self.receive(np.fft.ifft(spectrum))
        self.assertEqual(receiver.status.state, "synchronised")
        self.assertIsNotNone(receiver.status.fac)
        self.assertTrue(receiver.status.incomplete)
        whole, _ = self.receive(samples)
        self.assertFalse(whole.status.incomplete)


if __name__ == "__main__":
    unittest.main()
