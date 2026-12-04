"""Mode S frames made from known content, as a receiver's samples, for the
tests and tools/measure_plugins.py (docs/design/plugins.md, Tests): frames
of fictitious aircraft, their addresses drawn at random, never a recording.

``parity`` computes a frame's parity by long division, bit after bit,
apart from the decoder's tables (radiolack/plugins/mode_s.py), so that the
tests compare two computations; the generator is written here from its
exponents. ``extended_squitter``, ``all_call_reply`` and
``surveillance_reply`` build frames; ``Scene`` lays frames over white
noise at a sample rate, each pulse integrated over each sample (a receiver
whose band is its sample rate), with each frame's phase and frequency
offset; ``busy_sky`` draws a scene's frames, arriving at random.

It imports only NumPy, so that the measure can load it from its file
without the tests' package.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

GENERATOR_EXPONENTS = (24, 23, 22, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 10, 3, 0)
GENERATOR = sum(1 << exponent for exponent in GENERATOR_EXPONENTS)
PREAMBLE_CHIPS = (1, 0, 1, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0)    # half microseconds
CHIP_S = 0.5e-6
LONGEST_S = (len(PREAMBLE_CHIPS) + 2 * 112) * CHIP_S
NOISE_RMS = 10 ** (-30 / 20)        # the noise's power at -30 dBFS: a frame 30 dB above it reaches full scale

# A busy sky: frames of each kind, as shares of all, the surveillance
# replies those that the spike's decoder sets aside; levels over the noise.
KINDS = (("extended squitter", 0.45), ("extended squitter, DF 18", 0.05), ("all-call reply", 0.25),
         ("surveillance reply", 0.25))
LEVELS_DB = (6.0, 9.0, 12.0, 15.0, 20.0, 30.0)
AIRCRAFT = 200
OFFSET_HZ = 200_000.0           # the transmitters' frequencies, around the receiver's


def parity(message: bytes) -> int:
    """The remainder of ``message`` followed by 24 zeros, divided by the
    generator, bit after bit."""
    register = 0
    for byte in message + bytes(3):
        for shift in range(7, -1, -1):
            register = (register << 1) | ((byte >> shift) & 1)
            if register >> 24:
                register ^= GENERATOR
    return register


def extended_squitter(address: int, message: bytes, downlink_format: int = 17, capability: int = 5) -> bytes:
    """DF 17, or 18, with its 56 bits of message, and its parity."""
    if len(message) != 7:
        raise ValueError("an extended squitter's message has 7 bytes")
    head = bytes([downlink_format << 3 | capability]) + address.to_bytes(3, "big") + message
    return head + parity(head).to_bytes(3, "big")


def all_call_reply(address: int, capability: int = 5) -> bytes:
    """DF 11, as an acquisition squitter: its parity with no
    interrogator's code."""
    head = bytes([11 << 3 | capability]) + address.to_bytes(3, "big")
    return head + parity(head).to_bytes(3, "big")


def surveillance_reply(downlink_format: int, address: int, body: bytes) -> bytes:
    """DF 4 or 5 (3 bytes of body), 20 or 21 (10), the address overlaid on
    the parity."""
    if len(body) != (10 if downlink_format >= 16 else 3):
        raise ValueError(f"DF {downlink_format} takes {10 if downlink_format >= 16 else 3} bytes of body")
    head = bytes([downlink_format << 3]) + body
    return head + (parity(head) ^ address).to_bytes(3, "big")


@dataclass(frozen=True)
class Sent:
    """A frame of a scene: where it starts, in samples from the scene's
    first; its bytes; its pulses' power over the noise's, in dB; its
    carrier's phase and its frequency from the receiver's."""

    start: float
    data: bytes
    level_db: float
    phase: float = 0.0
    offset_hz: float = 0.0

    @property
    def downlink_format(self) -> int:
        return self.data[0] >> 3

    def duration(self, rate_hz: float) -> float:
        """Its length in samples, preamble included."""
        return (len(PREAMBLE_CHIPS) + 16 * len(self.data)) * CHIP_S * rate_hz


def keyed(chips: Sequence[int], start: float, rate_hz: float, amplitude: float, phase: float = 0.0,
          offset_hz: float = 0.0) -> tuple[int, np.ndarray]:
    """A carrier keyed by ``chips``, half microseconds on (1) or off (0),
    from ``start``, in samples, without noise, and the index of its first
    sample: each sample is the signal averaged over the sample's time."""
    chips = np.asarray(chips)
    chip = CHIP_S * rate_hz             # a chip's length, in samples
    first = math.floor(start)
    stop = math.ceil(start + chips.size * chip)
    position = np.clip((np.arange(first, stop + 1) - start) / chip, 0.0, chips.size)
    whole = np.minimum(position.astype(np.intp), chips.size - 1)
    before = np.concatenate(([0], np.cumsum(chips)))         # the chips on before each chip
    on = (before[whole] + chips[whole] * (position - whole)) * chip
    middle = (np.arange(first, stop) + 0.5 - start) / rate_hz
    carrier = np.exp(1j * (phase + 2 * np.pi * offset_hz * middle))
    return first, (amplitude * np.diff(on) * carrier).astype(np.complex64)


def amplitude(level_db: float, noise_rms: float = NOISE_RMS) -> float:
    """The pulses' amplitude ``level_db`` above the noise."""
    return noise_rms * 10 ** (level_db / 20)


def waveform(sent: Sent, rate_hz: float, noise_rms: float = NOISE_RMS) -> tuple[int, np.ndarray]:
    """A frame's samples without noise, and the index of the first."""
    bits = np.unpackbits(np.frombuffer(sent.data, dtype=np.uint8))
    chips = np.concatenate((PREAMBLE_CHIPS, np.column_stack((bits, 1 - bits)).ravel()))
    return keyed(chips, sent.start, rate_hz, amplitude(sent.level_db, noise_rms), sent.phase, sent.offset_hz)


class Scene:
    """Frames over white noise, as a receiver's samples; any block can be
    made on its own, the same for a seed."""

    def __init__(self, rate_hz: float, frames: Sequence[Sent], seed: int, noise_rms: float = NOISE_RMS) -> None:
        self.rate_hz = rate_hz
        self.frames = sorted(frames, key=lambda sent: sent.start)
        self.seed = seed
        self.noise_rms = noise_rms
        self._starts = [sent.start for sent in self.frames]
        self._longest = LONGEST_S * rate_hz + 1

    def block(self, start: int, count: int) -> np.ndarray:
        rng = np.random.default_rng((self.seed, start))
        noise = rng.standard_normal((2, count), dtype=np.float32) * np.float32(self.noise_rms / math.sqrt(2))
        samples = np.empty(count, dtype=np.complex64)
        samples.real, samples.imag = noise
        low = bisect.bisect_left(self._starts, start - self._longest)
        high = bisect.bisect_left(self._starts, start + count)
        for sent in self.frames[low:high]:
            first, wave = waveform(sent, self.rate_hz, self.noise_rms)
            begin, end = max(first, start), min(first + wave.size, start + count)
            if begin < end:
                samples[begin - start:end - start] += wave[begin - first:end - first]
        return samples


def busy_sky(rate_hz: float, seconds: float, frames_per_s: float, seed: int,
             levels_db: Sequence[float] = LEVELS_DB) -> Scene:
    """A scene of ``seconds``, its frames arriving at random,
    ``frames_per_s`` of them a second on average, overlapping as they come,
    of the kinds and levels drawn in their shares, from fictitious
    aircraft; none starts in the last two frames' lengths, which a decoder
    may still hold at the end."""
    rng = np.random.default_rng(seed)
    end = seconds * rate_hz - 2 * LONGEST_S * rate_hz
    count = rng.poisson(frames_per_s * seconds) if end > 0 else 0
    starts = np.sort(rng.uniform(0.0, max(end, 0.0), count))
    addresses = rng.choice((1 << 24) - 1, AIRCRAFT, replace=False) + 1
    kinds = rng.choice(len(KINDS), count, p=[share for _, share in KINDS])
    frames = []
    for start, kind in zip(starts, kinds):
        address = int(rng.choice(addresses))
        name = KINDS[kind][0]
        if name.startswith("extended squitter"):
            data = extended_squitter(address, rng.bytes(7), 18 if "18" in name else 17)
        elif name == "all-call reply":
            data = all_call_reply(address)
        else:
            downlink_format = int(rng.choice((4, 5, 20, 21)))
            data = surveillance_reply(downlink_format, address, rng.bytes(10 if downlink_format >= 16 else 3))
        frames.append(Sent(float(start), data, float(rng.choice(levels_db)), float(rng.uniform(0, 2 * np.pi)),
                           float(rng.uniform(-OFFSET_HZ, OFFSET_HZ))))
    return Scene(rate_hz, frames, seed)
