"""Tests for LoRa's demodulation, on the test modulator's frames
(tests/lora_modulator.py): each spreading factor, bandwidth and sense of
the chirps, weak and strong, block after block."""

import unittest
import warnings
from dataclasses import replace

import numpy as np

from radiolack.dsp import FftFilter, lowpass
from radiolack.plugins import lora_phy
from radiolack.plugins.lora_phy import Frame, Receiver
from tests import lora_modulator
from tests.lora_modulator import Scene, Transmission

CARRIER_HZ = 868_300_000.0
APRS_HZ = 433_775_000.0


def receive(scene: Scene, receiver: Receiver, block: int = 8_333) -> list[Frame]:
    return [frame for samples in scene.blocks(block) for frame in receiver.process(samples)] + receiver.finish()


def in_a_row(*frames: Transmission, seed: int = 1) -> Scene:
    """These frames one after another, at twice their bandwidth."""
    at, sent = 0.0, []
    for frame in frames:
        sent.append(replace(frame, start_s=at + 4.3 * frame.symbol_s, carrier_hz=CARRIER_HZ))
        at = sent[-1].end_s
    return Scene(tuple(sent), at + 4 * frames[-1].symbol_s, seed, 2 * frames[0].bandwidth_hz)


class ReceiverTest(unittest.TestCase):
    def check(self, scene: Scene, frames: list[Frame]) -> None:
        self.assertEqual([frame.payload for frame in frames], [each.payload for each in scene.transmissions])
        for frame, sent in zip(frames, scene.transmissions):
            self.assertEqual((frame.spreading, frame.bandwidth_hz, frame.parity_bits, frame.sync_word, frame.inverted),
                             (sent.spreading, sent.bandwidth_hz, sent.rate, sent.sync_word, sent.inverted))
            self.assertIs(frame.crc_passed, True if sent.with_crc else None)
            self.assertEqual(frame.symbols, len(sent.values))
            self.assertAlmostEqual(frame.offset_hz, sent.offset_hz, delta=sent.bandwidth_hz / 2 ** sent.spreading / 2)
            # From the sixth up-chirp before the sync word.
            start = (sent.start_s + (sent.preamble - 6) * sent.symbol_s) * scene.rate_hz
            self.assertAlmostEqual(frame.start, start, delta=4)

    def test_every_spreading_factor_at_once(self):
        frames = [Transmission(f"SF {spreading}".encode(), spreading, 0, 5.0, rate=1 + spreading % 4,
                               ppm=8.0 if spreading % 2 else -8.0) for spreading in lora_phy.SPREADING_FACTORS]
        scene = in_a_row(*frames)
        receiver = Receiver(125_000, CARRIER_HZ)
        got = receive(scene, receiver)
        self.check(scene, got)
        for frame in got:
            self.assertAlmostEqual(frame.snr_db, 5.0, delta=2.0)
        self.assertEqual(receiver.failed, 0)

    def test_every_bandwidth(self):
        for bandwidth in (62_500.0, 250_000.0, 500_000.0):
            with self.subTest(bandwidth=bandwidth):
                scene = in_a_row(*(Transmission(b"%d Hz, SF %d" % (bandwidth, spreading), spreading, 0, 3.0,
                                                bandwidth_hz=bandwidth, ppm=5.0) for spreading in (7, 9)))
                self.check(scene, receive(scene, Receiver(bandwidth, CARRIER_HZ)))

    def test_inverted_chirps_only_when_asked(self):
        # A LoRaWAN gateway's: I and Q swapped, no CRC, the clock's drift the other way round for the receiver.
        scene = in_a_row(*(Transmission(bytes(range(30)), spreading, 0, 0.0, sync_word=0x34, with_crc=False,
                                        inverted=True, ppm=9.0) for spreading in (7, 10, 11)))
        self.check(scene, receive(scene, Receiver(125_000, CARRIER_HZ, inverted=True)))
        self.assertEqual(receive(scene, Receiver(125_000, CARRIER_HZ)), [])

    def test_samples_whose_rate_is_a_little_off(self):
        # A receiver's clock, as the user's correction gives it, and the core's filter at an unusual rate.
        for off in (30e-6, -381e-6, 5e-3, -5e-3):
            with self.subTest(off=off):
                scene = in_a_row(*(Transmission(b"SF %d, off" % spreading, spreading, 0, 3.0, ppm=5.0)
                                   for spreading in (7, 10, 12)))
                scene = replace(scene, rate_hz=250_000.0 * (1 + off))
                got = receive(scene, Receiver(125_000, CARRIER_HZ, rate_hz=scene.rate_hz))
                self.assertEqual([frame.payload for frame in got], [each.payload for each in scene.transmissions])
                for frame in got:
                    self.assertAlmostEqual(frame.snr_db, 3.0, delta=2.0)
        with self.assertRaisesRegex(ValueError, "come at 260000 Hz"):
            Receiver(125_000, CARRIER_HZ, rate_hz=260_000)

    def test_a_frame_s_level_is_its_mean_power(self):
        scene = in_a_row(Transmission(b"level", 9, 0, 20.0))
        frame, = receive(scene, Receiver(125_000, CARRIER_HZ))
        # The scene's noise has a power of 1 over twice the bandwidth: 0.5 in it.
        self.assertAlmostEqual(frame.level_dbfs, 20.0 - 10 * np.log10(2), delta=0.5)

    def test_sync_words_and_a_long_preamble(self):
        scene = in_a_row(*(Transmission(b"sync %02X" % word, 8, 0, 3.0, sync_word=word, preamble=preamble)
                           for word, preamble in ((0x00, 8), (0x12, 6), (0x2B, 16), (0x34, 8), (0xFF, 40))))
        self.check(scene, receive(scene, Receiver(125_000, CARRIER_HZ)))

    def test_weak_frames(self):
        # 2 dB above the datasheet's limit, through a filter as the plugin's would be from its channel.
        for spreading, snr_db in ((7, -5.5), (9, -10.5)):
            with self.subTest(spreading=spreading):
                scene = lora_modulator.alone(spreading, snr_db, 10, 3, 500_000)
                narrow = FftFilter(lowpass(70_000, 55_000, 500_000), 500_000, down=2)
                receiver = Receiver(125_000, lora_modulator.CARRIER_HZ)
                got = [frame for block in scene.blocks(16_667) for frame in receiver.process(narrow.process(block))]
                got += receiver.finish()
                self.assertGreaterEqual(len(got), 9)
                self.assertLessEqual({frame.payload for frame in got}, {each.payload for each in scene.transmissions})

    def test_a_strong_frame_comes_once(self):
        scene = in_a_row(*(Transmission(b"loud %d" % number, 7, 0, 40.0, ppm=10.0) for number in range(12)))
        self.check(scene, receive(scene, Receiver(125_000, CARRIER_HZ)))

    def test_two_spreading_factors_over_each_other(self):
        one = Transmission(bytes(60), 7, 0.10, 6.0, carrier_hz=CARRIER_HZ)
        other = Transmission(bytes(40), 9, 0.05, 6.0, carrier_hz=CARRIER_HZ)
        got = receive(Scene((one, other), 0.7, 2, 250_000), Receiver(125_000, CARRIER_HZ))
        self.assertEqual({(frame.spreading, frame.payload) for frame in got}, {(7, bytes(60)), (9, bytes(40))})

    def test_blocks_of_any_size_give_the_same(self):
        scene = in_a_row(Transmission(b"in pieces", 7, 0, 5.0), Transmission(b"and again", 8, 0, 5.0))
        samples = np.concatenate(list(scene.blocks(8_192)))
        whole = Receiver(125_000, CARRIER_HZ)
        wanted = whole.process(samples) + whole.finish()
        self.assertEqual(len(wanted), 2)
        for size in (101, 4_001):
            with self.subTest(size=size):
                receiver = Receiver(125_000, CARRIER_HZ)
                got = [frame for start in range(0, len(samples), size)
                       for frame in receiver.process(samples[start:start + size])] + receiver.finish()
                self.assertEqual([(frame.payload, frame.start) for frame in got],
                                 [(frame.payload, frame.start) for frame in wanted])

    def test_a_frame_cut_short_gives_nothing_and_its_samples_go(self):
        scene = in_a_row(Transmission(bytes(100), 7, 0, 10.0))
        samples = np.concatenate(list(scene.blocks(8_192)))
        receiver = Receiver(125_000, CARRIER_HZ)
        self.assertEqual(receiver.process(samples[:len(samples) // 2]), [])
        rng = np.random.default_rng(4)
        for _ in range(60):
            noise = rng.standard_normal(2 * 25_000, np.float32).view(np.complex64)
            self.assertEqual(receiver.process(noise), [])
        # What the longest symbols' search looks back on, and no more.
        self.assertLess(len(receiver._paths[0].held), 2 * 20 * 4_096)

    def test_the_room_of_a_long_frame_is_given_back(self):
        sent, = in_a_row(Transmission(bytes(255), 10, 0, 10.0, rate=4)).transmissions
        receiver = Receiver(125_000, CARRIER_HZ, spreading=(10,))
        path = receiver._paths[0]
        got = [frame for block in Scene((sent,), sent.end_s + 0.2, 1, 250_000).blocks(8_333)
               for frame in receiver.process(block)]
        self.assertEqual([frame.payload for frame in got], [sent.payload])
        self.assertGreater(len(path._store), 4 * lora_phy.LEAST_STORE)
        noise = np.random.default_rng(4).standard_normal(2 * 8_333, np.float32).view(np.complex64)
        for _ in range(250):
            receiver.process(noise)
        self.assertEqual(len(path._store), lora_phy.LEAST_STORE)

    def test_a_payload_wrong_is_dropped_and_counted(self):
        frame = Transmission(b"to be spoilt, a payload long enough", 7, 0, 20.0)
        scene = in_a_row(frame)
        samples = np.concatenate(list(scene.blocks(8_192)))
        sent = scene.transmissions[0]
        start = round((sent.start_s + (8 + 4.25 + 12) * sent.symbol_s) * scene.rate_hz)
        samples[start:start + 5 * 256] = 0
        receiver = Receiver(125_000, CARRIER_HZ)
        self.assertEqual(receiver.process(samples) + receiver.finish(), [])
        self.assertEqual(receiver.failed, 1)

    def test_what_is_no_signal_gives_nothing(self):
        carrier = np.exp(2j * np.pi * 0.03 * np.arange(150_000))
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            for name, samples in (("silence", np.zeros(150_000)), ("a carrier", carrier), ("no number", carrier * np.nan),
                                  ("infinite", np.full(150_000, np.inf))):
                with self.subTest(name):
                    receiver = Receiver(125_000, CARRIER_HZ, inverted=True)
                    self.assertEqual(receiver.process(samples), [])
                    self.assertEqual(receiver.process(samples[:1]), [])
                    self.assertEqual(receiver.process(samples[:0]), [])
                    self.assertEqual(receiver.finish(), [])


class ClockTest(unittest.TestCase):
    """A sender's clock is off by what its carrier is, both from one
    crystal, or not: a carrier trimmed, a channel typed beside its
    frequency."""

    def received(self, sent: Transmission) -> list[Frame]:
        scene = Scene((replace(sent, start_s=0.1, carrier_hz=APRS_HZ),), 0.2 + sent.seconds, 5, 250_000)
        return receive(scene, Receiver(125_000, APRS_HZ, spreading=(sent.spreading,)))

    def test_apart(self):
        for spreading, snr_db in ((9, -9.0), (10, -11.0), (12, -16.0)):     # 3.5 dB above the datasheet's limits
            for ppm, shift_hz in ((0.0, 7_500.0), (0.0, -7_500.0), (20.0, -20e-6 * APRS_HZ), (-15.0, 3_000.0)):
                with self.subTest(spreading=spreading, ppm=ppm, shift_hz=shift_hz):
                    sent = Transmission(bytes(range(60)), spreading, 0, snr_db, ppm=ppm, shift_hz=shift_hz)
                    frame, = self.received(sent)
                    self.assertEqual((frame.payload, frame.crc_passed), (sent.payload, True))
                    self.assertAlmostEqual(frame.offset_hz, shift_hz + ppm * 1e-6 * APRS_HZ, delta=30)

    def test_apart_without_a_crc(self):
        # Nothing tells which reading is right but how sure each is.
        for shift_hz in (0.0, 7_500.0):
            with self.subTest(shift_hz=shift_hz):
                sent = Transmission(bytes(range(60)), 10, 0, -9.0, shift_hz=shift_hz, with_crc=False, ppm=2.0)
                frame, = self.received(sent)
                self.assertEqual((frame.payload, frame.crc_passed), (sent.payload, None))

    def test_from_one_crystal_up_to_the_offset_that_the_search_reaches(self):
        # 13% of the bandwidth: 37 ppm at 433.775 MHz.
        for ppm, found in ((36.0, 1), (-36.0, 1), (45.0, 0)):
            with self.subTest(ppm=ppm):
                self.assertEqual(len(self.received(Transmission(bytes(60), 10, 0, 0.0, ppm=ppm))), found)


class CutTest(unittest.TestCase):
    """Frames that a loss, or the samples' end, cuts."""

    RATE_HZ = 250_000
    BLOCK = 4_096

    def fed(self, receiver: Receiver, samples: np.ndarray, *lost: tuple[int, int], within: int = 0,
            told: bool = True) -> list[Frame]:
        """What a receiver returns of ``samples``, a block at a time, less
        those from a place to another of each of ``lost``, in order, which
        the block that follows tells, or not; the loss lies ``within`` that
        block, this far from its start."""
        got, first, missing = [], 0, 0
        for start, end in (*lost, (len(samples), len(samples))):
            for place in range(first, start - within, self.BLOCK):
                part = samples[place:min(place + self.BLOCK, start - within)]
                got += receiver.process(part, missing / self.RATE_HZ if told else 0.0)
                missing = 0
            if end > start:
                samples = np.concatenate((samples[:end - within], samples[start - within:start], samples[end:]))
            first, missing = end - within, end - start
        return got

    def frame(self, spreading: int = 9, with_crc: bool = True) -> tuple[np.ndarray, Transmission]:
        """A frame's samples, a tenth of a second before it and after it."""
        sent = Transmission(bytes(range(60)), spreading, 0.1, 10.0, rate=4, with_crc=with_crc, carrier_hz=CARRIER_HZ)
        scene = Scene((sent,), sent.end_s + 0.1, 5, self.RATE_HZ)
        return np.concatenate(list(scene.blocks(self.BLOCK))), sent

    def at(self, sent: Transmission, share: float) -> int:
        """The sample at a share of a frame's length."""
        return round((sent.start_s + share * sent.seconds) * self.RATE_HZ)

    def test_without_a_crc_one_that_a_loss_cuts_is_left_out(self):
        samples, sent = self.frame(with_crc=False)
        wrong = []
        for share in (0.2, 0.4, 0.6, 0.8, 0.95):
            lost = self.at(sent, share), self.at(sent, share) + 8_192
            for within in (0, 700, self.BLOCK - 1):         # a source's overflow lies anywhere in its block
                with self.subTest(share=share, within=within):
                    receiver = Receiver(125_000, CARRIER_HZ)
                    self.assertEqual(self.fed(receiver, samples, lost, within=within) + receiver.finish(), [])
            wrong += self.fed(Receiver(125_000, CARRIER_HZ), samples, lost, told=False)
        self.assertGreater(len(wrong), 0)                   # wrong bytes, which nothing else tells
        self.assertNotIn(sent.payload, [frame.payload for frame in wrong])

    def test_without_a_crc_a_loss_beside_it_changes_nothing(self):
        samples, sent = self.frame(with_crc=False)
        before, after = (2_000, 9_000), (self.at(sent, 1.0) + 2_000, self.at(sent, 1.0) + 9_000)
        for lost in ([before], [after], [before, after]):
            with self.subTest(lost=lost):
                receiver = Receiver(125_000, CARRIER_HZ)
                got = self.fed(receiver, samples, *lost) + receiver.finish()
                self.assertEqual([frame.payload for frame in got], [sent.payload])

    def test_with_a_crc_one_that_a_short_loss_cuts_still_comes(self):
        # The symbols after it keep their places, and 4/8's code makes up for the few that miss.
        samples, sent = self.frame()
        for share in (0.2, 0.4, 0.6, 0.8, 0.95):
            for count in (1, 300, 1_024):                   # up to a symbol's length
                with self.subTest(share=share, count=count):
                    lost = self.at(sent, share), self.at(sent, share) + count
                    got = self.fed(Receiver(125_000, CARRIER_HZ), samples, lost)
                    self.assertEqual([(frame.payload, frame.crc_passed) for frame in got], [(sent.payload, True)])

    def test_with_a_crc_one_that_a_long_loss_cuts_is_dropped_uncounted(self):
        # ``failed`` measures the decoder, not the computer; and the next frame comes.
        samples, sent = self.frame()
        start = self.at(sent, 0.5)
        receiver = Receiver(125_000, CARRIER_HZ)
        got = self.fed(receiver, np.concatenate((samples, samples)), (start, start + 20_000))
        self.assertEqual(([frame.payload for frame in got], receiver.failed), ([sent.payload], 0))

    def test_losses_one_after_another_are_kept_as_one(self):
        receiver = Receiver(125_000, CARRIER_HZ, inverted=True)
        for _ in range(50):
            receiver.process(np.zeros(self.BLOCK, np.complex64), 10.0)
        self.assertEqual([len(path._cuts) for path in receiver._paths], [1, 1])
        for _ in range(100):
            receiver.process(np.zeros(self.BLOCK, np.complex64))
        self.assertEqual([len(path._cuts) for path in receiver._paths], [0, 0])     # nothing left to cut

    def test_the_samples_end_leaves_out_a_frame_without_a_crc_that_goes_on(self):
        samples, sent = self.frame(with_crc=False)
        for share, found in ((0.5, 0), (0.8, 0), (0.97, 0), (1.0, 1)):
            with self.subTest(share=share):
                receiver = Receiver(125_000, CARRIER_HZ)
                receiver.process(samples[:self.at(sent, share) + 8])
                self.assertEqual([frame.payload for frame in receiver.finish()], [sent.payload] * found)

    def test_after_finish_a_receiver_goes_on_and_gives_nothing_twice(self):
        # As a setting changed asks of it, wherever the frame is.
        for with_crc in (True, False):
            samples, sent = self.frame(7, with_crc)
            for share in np.arange(-0.2, 1.4, 0.1).tolist():
                with self.subTest(with_crc=with_crc, share=share):
                    receiver, cut = Receiver(125_000, CARRIER_HZ), self.at(sent, share)
                    got = [*receiver.process(samples[:cut]), *receiver.finish(), *receiver.finish()]
                    got += [*receiver.process(samples[cut:]), *receiver.finish()]
                    self.assertEqual([frame.payload for frame in got], [sent.payload])


if __name__ == "__main__":
    unittest.main()
