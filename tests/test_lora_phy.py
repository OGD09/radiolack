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


if __name__ == "__main__":
    unittest.main()
