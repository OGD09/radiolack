"""Tests for AFSK's demodulator (radiolack/plugins/afsk.py), on the test
modulator's packets (tests/afsk_modulator.py): clean, with the tones'
twist either way, from a channel's FM, through noise, and the noise
alone."""

import unittest

import numpy as np

from radiolack.plugins import afsk, ax25
from radiolack.plugins.core import ChannelInput, _Channel
from tests import afsk_modulator as modulator

CHANNEL_RATE_HZ = 24_000.0


def frames(count, seed):
    rng = np.random.default_rng(seed)
    return [modulator.packet(rng) for _ in range(count)]


def sent(frame):
    """What a decoded packet must carry for ``frame``."""
    packet = ax25.parse(frame[:-2])
    return (packet.destination, packet.source, packet.path, packet.information)


def carried(packets):
    return [(packet.destination, packet.source, packet.path, packet.information) for packet in packets]


def audio_of(frames, twist_db=0.0, gap=700):
    """The frames' audio at 12 kHz, one after another, silence between."""
    parts = [np.zeros(gap)]
    for frame in frames:
        parts += [0.4 * modulator.afsk(modulator.tones(modulator.hdlc_bits(frame)), afsk.AUDIO_RATE_HZ, twist_db),
                  np.zeros(gap)]
    return np.concatenate(parts)


def demodulate(audio, block):
    demodulator = afsk.AfskDemodulator()
    packets = []
    for start in range(0, len(audio), block):
        packets += demodulator.process(audio[start:start + block])
    return packets


class AfskTest(unittest.TestCase):
    def test_every_twist(self):
        sending = frames(6, 1)
        for twist_db in (-9.0, -5.3, 0.0, 5.3, 9.0):
            with self.subTest(twist_db=twist_db):
                self.assertEqual(carried(demodulate(audio_of(sending, twist_db), 480)),
                                 [sent(frame) for frame in sending])

    def test_any_block_size(self):
        sending = frames(3, 2)
        audio = audio_of(sending)
        expected = demodulate(audio, len(audio))
        self.assertEqual(len(expected), 3)
        for block in (1, 7, 400, 4001):
            with self.subTest(block=block):
                packets = demodulate(audio, block)
                self.assertEqual(carried(packets), carried(expected))
                self.assertEqual([packet.end for packet in packets], [packet.end for packet in expected])

    def test_where_packets_end(self):
        sending = frames(2, 3)
        audio = audio_of(sending, gap=1000)
        ends = []
        position = 1000
        for frame in sending:
            position += len(modulator.afsk(modulator.tones(modulator.hdlc_bits(frame)), afsk.AUDIO_RATE_HZ))
            ends.append(position)
            position += 1000
        packets = demodulate(audio, 600)
        self.assertEqual(len(packets), len(ends))
        for packet, end in zip(packets, ends):
            # The closing flag's last bit is decided a few samples before the tail's flags end.
            self.assertLess(abs(packet.end - (end - modulator.TAIL_FLAGS * 80 + 80)), 30)

    def test_silence_and_no_samples(self):
        demodulator = afsk.AfskDemodulator()
        self.assertEqual(demodulator.process(np.zeros(0)), [])
        self.assertEqual(demodulator.process(np.zeros(12_000)), [])

    def test_only_its_rate(self):
        with self.assertRaises(ValueError):
            afsk.AfskDemodulator(48_000.0)


class ChannelTest(unittest.TestCase):
    def test_a_channel_of_noisy_packets(self):
        # 15 dB of C/N in 12.5 kHz, through the core's channel filter.
        rate_hz = 48_000.0
        scene = modulator.traffic(rate_hz, 6, 4, levels=(15.0,))
        channel = _Channel(ChannelInput(0.0, 12_500.0, CHANNEL_RATE_HZ), 0.0, rate_hz, 1.0)
        audio = afsk.FmAudio(CHANNEL_RATE_HZ)
        demodulator = afsk.AfskDemodulator()
        packets = []
        for start in range(0, scene.end, 1600):
            packets += demodulator.process(audio.process(channel.filter.process(scene.block(start, 1600))))
        self.assertEqual(carried(packets), [sent(each.data) for each in scene.transmissions])

    def test_noise_gives_nothing(self):
        rng = np.random.default_rng(6)
        audio = afsk.FmAudio(CHANNEL_RATE_HZ)
        demodulator = afsk.AfskDemodulator()
        for _ in range(60):
            noise = (rng.normal(size=24_000) + 1j * rng.normal(size=24_000)).astype(np.complex64)
            self.assertEqual(demodulator.process(audio.process(noise)), [])

    def test_fm_audio_rates(self):
        self.assertEqual(len(afsk.FmAudio(24_000.0).process(np.ones(24_000, np.complex64))), 12_000)
        self.assertEqual(len(afsk.FmAudio(24_000.0).process(np.zeros(0, np.complex64))), 0)
        for rate_hz in (18_000.0, 6_000.0):
            with self.subTest(rate_hz=rate_hz), self.assertRaises(ValueError):
                afsk.FmAudio(rate_hz)


if __name__ == "__main__":
    unittest.main()
