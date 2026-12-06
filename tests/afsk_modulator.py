"""APRS's packets made from known content, as a station sends them, for the
tests and tools/measure_plugins.py (docs/design/plugins.md, APRS, Its
tests): fictitious stations, their call signs under the Q prefix, which
the ITU gives no country, never a recording.

Written apart from the plugin's code (radiolack/plugins/ax25.py and
afsk.py), by other means where there are two, so that the tests compare
two computations: ``fcs`` computes the frame check sequence bit after bit
from its polynomial, where the decoder reads a table; ``frame`` lays out
an AX.25 UI frame's addresses, control and protocol bytes; ``hdlc_bits``
sends it least significant bit first, flags before and after, a zero
stuffed after five ones; ``tones`` writes the bits in NRZI; ``afsk``
makes the tones' audio at any rate, the phase continuous across bits, the
space tone ``twist_db`` above the mark (a transmitter's pre-emphasis gives
about 5 dB); ``Transmission`` is a packet sent as FM with 3 kHz of peak
deviation, at a carrier offset; ``Scene`` lays transmissions over white
noise, each at a C/N measured in 12.5 kHz, as complex samples at a rate,
block after block; ``traffic`` draws a scene's packets.

It imports only NumPy, so that the measure can load it from its file
without the tests' package.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

POLYNOMIAL = 0x8408             # x^16 + x^12 + x^5 + 1, bit-reversed
MARK_HZ = 1200.0
SPACE_HZ = 2200.0
BAUD = 1200.0
DEVIATION_HZ = 3_000.0          # the louder tone's peak deviation
NOISE_BANDWIDTH_HZ = 12_500.0   # where a C/N is measured
NOISE_DENSITY = 1e-9            # the noise's power per hertz, in full scale's units
PREAMBLE_FLAGS = 30             # 200 ms of flags before a frame, as a transmitter's TX delay
TAIL_FLAGS = 3
PRE_EMPHASIS_DB = 20 * math.log10(SPACE_HZ / MARK_HZ)  # 6 dB an octave between the tones: 5.3 dB
LEVELS_DB = (6.0, 8.0, 10.0, 12.0, 15.0, 20.0)
TWISTS_DB = (0.0, PRE_EMPHASIS_DB)       # a flat transmitter, and one that pre-emphasises
OFFSET_HZ = 1_000.0             # the transmitters' carriers, within this of the channel's centre
GAP_S = (0.3, 0.8)              # the quiet between two transmissions, drawn within
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def fcs(data: bytes) -> bytes:
    """The FCS of ``data``, bit after bit, its low byte first."""
    register = 0xFFFF
    for byte in data:
        for shift in range(8):
            bit = (byte >> shift) & 1
            if (register ^ bit) & 1:
                register = (register >> 1) ^ POLYNOMIAL
            else:
                register >>= 1
    return (register ^ 0xFFFF).to_bytes(2, "little")


def address(call_sign: str, ssid: int = 0, last: bool = False, high: bool = False) -> bytes:
    """An address's seven bytes: the call sign padded with spaces, each
    character shifted left by a bit, then the SSID's byte, its reserved
    bits set, the extension bit on the last."""
    if not (1 <= len(call_sign) <= 6 and 0 <= ssid <= 15):
        raise ValueError(f"not an address: {call_sign}-{ssid}")
    characters = bytes(ord(character) << 1 for character in call_sign.ljust(6))
    return characters + bytes([(0x80 if high else 0) | 0x60 | ssid << 1 | (1 if last else 0)])


def frame(destination: str, source: str, information: bytes, path: Sequence[str] = ()) -> bytes:
    """A UI frame, its FCS included; each address ``CALL`` or ``CALL-SSID``,
    a digipeater's ending in ``*`` once it repeated the frame."""
    names = [destination, source, *path]
    body = b""
    for index, name in enumerate(names):
        repeated = name.endswith("*")
        call_sign, _, ssid = name.rstrip("*").partition("-")
        body += address(call_sign, int(ssid or 0), index == len(names) - 1, repeated)
    body += bytes([0x03, 0xF0]) + information
    return body + fcs(body)


def hdlc_bits(data: bytes, before: int = PREAMBLE_FLAGS, after: int = TAIL_FLAGS) -> list[int]:
    """``data`` on the air: flags, its bits least significant first with a
    zero after any five ones, flags."""
    flag = [0, 1, 1, 1, 1, 1, 1, 0]
    bits = flag * before
    ones = 0
    for byte in data:
        for shift in range(8):
            bit = (byte >> shift) & 1
            bits.append(bit)
            ones = ones + 1 if bit else 0
            if ones == 5:
                bits.append(0)
                ones = 0
    return bits + flag * after


def tones(bits: Sequence[int], tone: int = 1) -> list[int]:
    """``bits`` in NRZI after ``tone``: a zero changes the tone, a one keeps
    it; 1 for mark, 0 for space."""
    sent = []
    for bit in bits:
        if bit == 0:
            tone = 1 - tone
        sent.append(tone)
    return sent


def afsk(sent: Sequence[int], rate_hz: float, twist_db: float = 0.0, delay_s: float = 0.0) -> np.ndarray:
    """The audio of ``sent`` tones at ``rate_hz``, the louder tone at 1, the
    first bit starting ``delay_s`` after the first sample: each sample's
    tone is the bit it falls in, the phase running on across bits."""
    count = math.ceil((delay_s + len(sent) / BAUD) * rate_hz)
    times = np.arange(count) / rate_hz - delay_s
    index = np.clip(np.floor(times * BAUD).astype(np.int64), 0, len(sent) - 1)
    mark = np.asarray(sent, np.int64)[index] == 1
    frequency = np.where(mark, MARK_HZ, SPACE_HZ)
    phase = 2 * math.pi * np.cumsum(frequency) / rate_hz
    space_gain = 10 ** (twist_db / 20)
    gains = np.where(mark, 1.0, space_gain) / max(1.0, space_gain)
    return gains * np.sin(phase)


@dataclass(frozen=True)
class Transmission:
    """A packet sent: its frame, FCS included, from ``start`` (in samples
    of its scene), at ``level_db`` of C/N, ``offset_hz`` from the channel's
    centre, with the space tone ``twist_db`` above the mark."""

    data: bytes
    start: int
    level_db: float
    offset_hz: float
    twist_db: float
    delay_s: float = 0.0        # the first bit's start within the first sample

    def length(self, rate_hz: float) -> int:
        """Its samples, flags included."""
        bits = len(hdlc_bits(self.data))
        return math.ceil((self.delay_s + bits / BAUD) * rate_hz)

    def end(self, rate_hz: float) -> int:
        return self.start + self.length(rate_hz)

    def samples(self, rate_hz: float) -> np.ndarray:
        """Its complex samples, FM of 3 kHz peak deviation at its level and
        offset, the carrier's phase starting at 0."""
        audio = afsk(tones(hdlc_bits(self.data)), rate_hz, self.twist_db, self.delay_s)
        amplitude = math.sqrt(10 ** (self.level_db / 10) * NOISE_DENSITY * NOISE_BANDWIDTH_HZ)
        frequency = self.offset_hz + DEVIATION_HZ * audio
        phase = 2 * math.pi * np.cumsum(frequency) / rate_hz
        return (amplitude * np.exp(1j * phase)).astype(np.complex64)


@dataclass
class Scene:
    """Transmissions over white noise of ``NOISE_DENSITY``, as complex
    samples at ``rate_hz``; the noise of each block comes from ``seed`` and
    the block's start, so that a block is the same whenever it is asked."""

    rate_hz: float
    transmissions: list[Transmission]
    seed: int = 0
    end: int = 0                # where the scene ends, after the quiet that follows the last
    _cache: dict[int, np.ndarray] = field(default_factory=dict, repr=False)

    def block(self, start: int, count: int, noise: bool = True) -> np.ndarray:
        """Samples ``start`` to ``start + count``."""
        rng = np.random.default_rng((self.seed, start))
        if noise:
            sigma = math.sqrt(NOISE_DENSITY * self.rate_hz / 2)
            samples = (rng.normal(0.0, sigma, count) + 1j * rng.normal(0.0, sigma, count)).astype(np.complex64)
        else:
            samples = np.zeros(count, np.complex64)
        for index, each in enumerate(self.transmissions):
            low, high = each.start, each.end(self.rate_hz)
            if high <= start or low >= start + count:
                continue
            if index not in self._cache:
                if len(self._cache) > 4:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[index] = each.samples(self.rate_hz)
            wave = self._cache[index]
            first, last = max(low, start), min(high, start + count)
            samples[first - start:last - start] += wave[first - low:last - low]
        return samples


def call_sign(rng: np.random.Generator) -> str:
    """A fictitious call sign: Q, a letter, a digit and two or three letters."""
    letters = "".join(rng.choice(list(LETTERS), int(rng.integers(2, 4))))
    return f"Q{rng.choice(list(LETTERS))}{int(rng.integers(10))}{letters}"


def information(rng: np.random.Generator) -> bytes:
    """An information field of APRS's look, from 20 to 100 bytes: a
    position far out at sea and a comment."""
    latitude = f"{int(rng.integers(10, 40)):02d}{rng.uniform(0, 59.99):05.2f}S"
    longitude = f"{int(rng.integers(100, 140)):03d}{rng.uniform(0, 59.99):05.2f}W"
    comment = "".join(rng.choice(list(LETTERS + "0123456789 "), int(rng.integers(0, 80))))
    return f"!{latitude}/{longitude}-{comment}".encode("ascii")


def packet(rng: np.random.Generator) -> bytes:
    """A frame of a fictitious station, to APRS's generic destination,
    through no digipeater, one or two."""
    source = f"{call_sign(rng)}-{int(rng.integers(16))}"
    path = [["WIDE1-1"], ["WIDE1-1", "WIDE2-1"], [f"{call_sign(rng)}*", "WIDE2-1"], []][int(rng.integers(4))]
    return frame("APRS", source, information(rng), path)


def traffic(rate_hz: float, count: int, seed: int, levels: Sequence[float] = LEVELS_DB,
            twists: Sequence[float] = TWISTS_DB, offset_hz: float = OFFSET_HZ, at_offset: bool = False) -> Scene:
    """``count`` packets one after another, each level and twist in turn,
    a quiet gap drawn before each; the carriers drawn within ``offset_hz``
    of the centre, or at it exactly, on either side, with ``at_offset``."""
    rng = np.random.default_rng(seed)
    transmissions = []
    start = 0
    for number in range(count):
        start += round(rng.uniform(*GAP_S) * rate_hz)
        offset = (offset_hz * (1 if rng.random() < 0.5 else -1) if at_offset
                  else rng.uniform(-offset_hz, offset_hz))
        each = Transmission(packet(rng), start, levels[number % len(levels)], offset,
                            twists[(number // len(levels)) % len(twists)], rng.uniform(0, 1 / rate_hz))
        transmissions.append(each)
        start = each.end(rate_hz)
    return Scene(rate_hz, transmissions, seed, start + round(GAP_S[1] * rate_hz))
