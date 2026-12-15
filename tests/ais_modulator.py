"""AIS's messages made from known content, as a ship's transponder sends
them, for the tests and tools/measure_plugins.py (docs/design/plugins.md,
AIS, AIS's tests): fictitious vessels, their MMSIs under MID 200, which
the ITU gives no country, and their positions far out at sea in the
South Pacific, never a recording.

Written from Recommendation ITU-R M.1371-6 (02/2026), apart from the
plugin's code (radiolack/plugins/gmsk.py and ais_link.py) and from
AIS-catcher's, by other means where there are two, so that the tests
compare two computations: ``fcs`` computes the frame check sequence bit
after bit from its polynomial, where the decoder reads a table (Annex 2,
A2-3.2.2.6, ISO/IEC 13239's CRC preset to ones); ``message_bits`` writes
a message's fields most significant bit first, from the tables of
Annex 8 (``position_report``, ``class_b_position``, ``static_voyage``),
text in six-bit ASCII; ``packet`` lays out what the air carries (A2-3.2.2,
Fig. 6): ramp up, a 24-bit training sequence of alternating bits, the
start flag, the data in bytes each least significant bit first (Annex 2,
A2-3.3.7's last paragraphs), the FCS, a zero stuffed after five ones
between the flags, the end flag; ``nrzi`` writes the levels, a zero
changing the level (A2-2.6); ``gmsk`` frequency-modulates them, a
Gaussian filter of BT 0.4 (A2-2.3.1.2) on the levels and a modulation
index of 0.5 (A2-2.3.2), 2,400 Hz of peak deviation at 9,600 bit/s,
computed from the Gaussian's integral at 32 points a bit and the phase
then read at each sample's time, a clock off by ``clock_ppm``.

``Transmission`` is a message sent on AIS 1 (channel A, 25 kHz under the
middle) or AIS 2 (B, 25 kHz above), at a carrier offset and a C/N
measured in 25 kHz, its power ramped up over the 8 bits of A2-3.2.2.9's
ramp and down after the end flag; ``Scene`` lays transmissions over
white noise as complex samples centred between the two channels, block
after block; ``alone``, ``busy`` and ``quiet`` make the measure's scenes:
the messages of each level one slot apart on both channels at once, the
slots of a busy pair of channels, and noise alone.

It imports only NumPy, so that the measure can load it from its file
without the tests' package.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

BAUD = 9_600.0
BT = 0.4
DEVIATION_HZ = 2_400.0                  # modulation index 0.5: a quarter of the bit rate
CHANNELS_HZ = {"A": -25_000.0, "B": 25_000.0}   # AIS 1 and AIS 2 around 162.000 MHz
NOISE_BANDWIDTH_HZ = 25_000.0           # where a C/N is measured
NOISE_DENSITY = 1e-9                    # the noise's power per hertz, in full scale's units
SLOT_S = 60.0 / 2_250                   # 26.67 ms
RAMP_BITS = 8
TRAINING_BITS = 24
TAIL_BITS = 3                           # the power ramped down after the end flag
FLAG = (0, 1, 1, 1, 1, 1, 1, 0)
POLYNOMIAL = 0x8408                     # x^16 + x^12 + x^5 + 1, bit-reversed, for the serial register
SAMPLES_PER_BIT = 32                    # the frequency's grid, before the phase is read at the samples' times
GAUSSIAN_SPAN = 3                       # bits on either side of a bit's centre
LEVELS_DB = (6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 20.0)
OFFSET_HZ = 1_000.0                     # the transmitters' carriers, within this of their channel's
CLOCK_PPM = 50.0                        # A2-2.4's tolerance on the bit rate
MID = 200                               # no country's
SIX_BIT = "@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_ !\"#$%&'()*+,-./0123456789:;<=>?"
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


# The messages' fields.

def field_bits(value: int, width: int) -> list[int]:
    """``value`` in ``width`` bits, most significant first, a negative one
    in two's complement."""
    if not -(1 << (width - 1)) <= value < (1 << width):
        raise ValueError(f"{value} does not fit in {width} bits")
    value &= (1 << width) - 1
    return [(value >> (width - 1 - index)) & 1 for index in range(width)]


def text_bits(text: str, characters: int) -> list[int]:
    """``text`` in six-bit ASCII, padded with @ to ``characters``."""
    text = text.upper()[:characters].ljust(characters, "@")
    bits: list[int] = []
    for character in text:
        bits += field_bits(SIX_BIT.index(character), 6)
    return bits


def position_report(mmsi: int, latitude: float, longitude: float, speed_kn: float = 12.3,
                    course_deg: float = 87.5, heading_deg: int = 88, status: int = 0, kind: int = 1,
                    second: int = 30) -> list[int]:
    """Message 1, 2 or 3 (Annex 8, Table 46): 168 bits."""
    return (field_bits(kind, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(status, 4)
            + field_bits(0, 8) + field_bits(round(speed_kn * 10), 10) + field_bits(1, 1)
            + field_bits(round(longitude * 600_000), 28) + field_bits(round(latitude * 600_000), 27)
            + field_bits(round(course_deg * 10), 12) + field_bits(heading_deg, 9) + field_bits(second, 6)
            + field_bits(0, 2) + field_bits(0, 3) + field_bits(0, 1) + field_bits(0x1234, 19))


def class_b_position(mmsi: int, latitude: float, longitude: float, speed_kn: float = 5.4,
                     course_deg: float = 210.0, heading_deg: int = 511, second: int = 12) -> list[int]:
    """Message 18 (Annex 8, Table 71): 168 bits, a CS unit with SOTDMA's
    communication state."""
    return (field_bits(18, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(0, 8)
            + field_bits(round(speed_kn * 10), 10) + field_bits(0, 1)
            + field_bits(round(longitude * 600_000), 28) + field_bits(round(latitude * 600_000), 27)
            + field_bits(round(course_deg * 10), 12) + field_bits(heading_deg, 9) + field_bits(second, 6)
            + field_bits(0, 2) + field_bits(1, 1) + field_bits(0, 1) + field_bits(0, 1) + field_bits(1, 1)
            + field_bits(0, 1) + field_bits(0, 1) + field_bits(0, 1) + field_bits(0, 1) + field_bits(0x0567, 19))


def static_voyage(mmsi: int, name: str, call_sign: str, destination: str, ship_type: int = 70,
                  imo: int = 9_000_001) -> list[int]:
    """Message 5 (Annex 8, Table 52): 424 bits, two slots."""
    return (field_bits(5, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(1, 2)
            + field_bits(imo, 30) + text_bits(call_sign, 7) + text_bits(name, 20) + field_bits(ship_type, 8)
            + field_bits(120, 9) + field_bits(30, 9) + field_bits(10, 6) + field_bits(12, 6) + field_bits(1, 4)
            + field_bits(12, 4) + field_bits(24, 5) + field_bits(18, 5) + field_bits(30, 6)
            + field_bits(84, 8) + text_bits(destination, 20) + field_bits(0, 1) + field_bits(0, 1))


def payload(bits: Sequence[int]) -> bytes:
    """A message's bits grouped in bytes from its first, the last byte's
    unused bits zero (Annex 2, A2-3.3.7)."""
    padded = list(bits) + [0] * (-len(bits) % 8)
    return bytes(int("".join(map(str, padded[index:index + 8])), 2) for index in range(0, len(padded), 8))


# The packet.

def air_order(data: bytes) -> list[int]:
    """``data``'s bits as they go on the air: each byte least significant
    bit first."""
    return [(byte >> shift) & 1 for byte in data for shift in range(8)]


def fcs(bits: Sequence[int]) -> list[int]:
    """The FCS of the data's bits in their order on the air, bit after bit:
    the register preset to ones, complemented at the end, sent from its
    least significant bit."""
    register = 0xFFFF
    for bit in bits:
        if (register ^ bit) & 1:
            register = (register >> 1) ^ POLYNOMIAL
        else:
            register >>= 1
    register ^= 0xFFFF
    return [(register >> shift) & 1 for shift in range(16)]


def stuffed(bits: Sequence[int]) -> list[int]:
    """``bits`` with a zero after any five ones."""
    out: list[int] = []
    ones = 0
    for bit in bits:
        out.append(bit)
        ones = ones + 1 if bit else 0
        if ones == 5:
            out.append(0)
            ones = 0
    return out


def packet(message: Sequence[int], training_first: int = 0) -> list[int]:
    """What the air carries of ``message``: ramp up, training sequence,
    start flag, data and FCS stuffed, end flag, and the bits that the
    power's ramp down covers."""
    data = air_order(payload(message))
    training = [(training_first + index) % 2 for index in range(TRAINING_BITS)]
    return ([0] * RAMP_BITS + training + list(FLAG) + stuffed(data + fcs(data)) + list(FLAG)
            + [0] * TAIL_BITS)


def nrzi(bits: Sequence[int], level: int = 1) -> list[int]:
    """``bits`` as levels, +1 or -1: a zero changes the level, a one keeps it."""
    levels = []
    for bit in bits:
        if bit == 0:
            level = -level
        levels.append(level)
    return levels


def erf(x: np.ndarray) -> np.ndarray:
    """The error function, Abramowitz and Stegun's 7.1.26 (error under
    1.5e-7)."""
    sign = np.sign(x)
    x = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * x)
    poly = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))))
    return sign * (1.0 - poly * np.exp(-x * x))


def gaussian_pulse(bt: float = BT) -> np.ndarray:
    """A rectangular bit through the Gaussian filter of ``bt``, on the grid
    of ``SAMPLES_PER_BIT`` a bit, over ``GAUSSIAN_SPAN`` bits on either side
    of its centre: 1 where the filter's integral holds the whole bit."""
    t = (np.arange(-GAUSSIAN_SPAN * SAMPLES_PER_BIT, GAUSSIAN_SPAN * SAMPLES_PER_BIT + 1)
         / SAMPLES_PER_BIT)
    k = 2 * math.pi * bt / math.sqrt(math.log(2))
    return 0.5 * (erf(k * (t + 0.5) / math.sqrt(2)) - erf(k * (t - 0.5) / math.sqrt(2)))


def gmsk(levels: Sequence[int], rate_hz: float, delay_s: float = 0.0, clock_ppm: float = 0.0) -> np.ndarray:
    """The phase, in radians, at each sample at ``rate_hz`` of ``levels``
    sent at 9,600 bit/s off by ``clock_ppm``, the first bit's start
    ``delay_s`` after the first sample; each level's frequency is
    DEVIATION_HZ times its Gaussian-filtered pulse."""
    grid = np.zeros(len(levels) * SAMPLES_PER_BIT + 2 * GAUSSIAN_SPAN * SAMPLES_PER_BIT + 1)
    centres = np.arange(len(levels)) * SAMPLES_PER_BIT + SAMPLES_PER_BIT // 2
    grid[centres] = levels
    frequency = DEVIATION_HZ * np.convolve(grid, gaussian_pulse())[:len(grid)]
    bit_s = 1.0 / (BAUD * (1.0 + clock_ppm * 1e-6))
    step_s = bit_s / SAMPLES_PER_BIT
    phase = np.concatenate(([0.0], 2 * math.pi * np.cumsum(frequency) * step_s))
    # The grid's point i holds the frequency from i * step to (i + 1) * step, the pulse's span before the first bit.
    count = math.ceil((delay_s + len(levels) * bit_s) * rate_hz)
    times = np.arange(count) / rate_hz - delay_s + GAUSSIAN_SPAN * bit_s
    return np.interp(times / step_s, np.arange(len(phase)), phase)


@dataclass
class Transmission:
    """A message sent: its bits, from ``start`` (in samples of its scene),
    on ``channel`` "A" or "B", at ``level_db`` of C/N, ``offset_hz`` from
    its channel's frequency."""

    message: list[int]
    channel: str
    start: int
    level_db: float
    offset_hz: float
    delay_s: float = 0.0
    clock_ppm: float = 0.0
    training_first: int = 0
    _bits: list[int] = field(default_factory=list, repr=False, compare=False)

    @property
    def data(self) -> bytes:
        return payload(self.message)

    def bits(self) -> list[int]:
        """What the air carries, made once."""
        if not self._bits:
            self._bits = packet(self.message, self.training_first)
        return self._bits

    def length(self, rate_hz: float) -> int:
        bit_s = 1.0 / (BAUD * (1.0 + self.clock_ppm * 1e-6))
        return math.ceil((self.delay_s + len(self.bits()) * bit_s) * rate_hz)

    def end(self, rate_hz: float) -> int:
        return self.start + self.length(rate_hz)

    def samples(self, rate_hz: float) -> np.ndarray:
        """Its complex samples at its level and frequency within the
        scene, the power ramped up over the ramp's bits and down over the
        tail's."""
        bits = self.bits()
        phase = gmsk(nrzi(bits), rate_hz, self.delay_s, self.clock_ppm)
        count = len(phase)
        shift = CHANNELS_HZ[self.channel] + self.offset_hz
        phase = phase + 2 * math.pi * shift * np.arange(count) / rate_hz
        bit_s = 1.0 / (BAUD * (1.0 + self.clock_ppm * 1e-6))
        elapsed = np.arange(count) / rate_hz - self.delay_s
        ramp_s = RAMP_BITS * bit_s
        up = np.clip(elapsed / ramp_s, 0.0, 1.0)
        down = np.clip((len(bits) * bit_s - elapsed) / (TAIL_BITS * bit_s), 0.0, 1.0)
        envelope = np.sin(0.5 * math.pi * np.minimum(up, down)) ** 2
        amplitude = math.sqrt(10 ** (self.level_db / 10) * NOISE_DENSITY * NOISE_BANDWIDTH_HZ)
        return (amplitude * envelope * np.exp(1j * phase)).astype(np.complex64)


@dataclass
class Scene:
    """Transmissions over white noise of ``NOISE_DENSITY``, as complex
    samples at ``rate_hz`` centred between AIS 1 and AIS 2; the noise of
    each block comes from ``seed`` and the block's start, so that a block
    is the same whenever it is asked."""

    rate_hz: float
    transmissions: list[Transmission]
    seed: int = 0
    end: int = 0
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
                if len(self._cache) > 8:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[index] = each.samples(self.rate_hz)
            wave = self._cache[index]
            first, last = max(low, start), min(high, start + count)
            samples[first - start:last - start] += wave[first - low:last - low]
        return samples


# Fictitious vessels.

def mmsi(rng: np.random.Generator) -> int:
    """A fictitious ship's MMSI: MID 200, which no country has."""
    return MID * 1_000_000 + int(rng.integers(0, 1_000_000))


def sea(rng: np.random.Generator) -> tuple[float, float]:
    """A position far out at sea, in the South Pacific."""
    return float(rng.uniform(-40.0, -20.0)), float(rng.uniform(-140.0, -100.0))


def name(rng: np.random.Generator) -> str:
    return "TEST " + "".join(rng.choice(list(LETTERS), int(rng.integers(3, 12))))


def message(rng: np.random.Generator) -> list[int]:
    """A fictitious vessel's message: a class A position (1, 2 or 3) most
    often, a class B position (18), or static and voyage data (5)."""
    draw = rng.random()
    vessel = mmsi(rng)
    latitude, longitude = sea(rng)
    if draw < 0.6:
        return position_report(vessel, latitude, longitude, float(rng.uniform(0, 30)), float(rng.uniform(0, 359.9)),
                                int(rng.integers(0, 360)), int(rng.integers(0, 9)), int(rng.integers(1, 4)),
                                int(rng.integers(0, 60)))
    if draw < 0.85:
        return class_b_position(vessel, latitude, longitude, float(rng.uniform(0, 15)), float(rng.uniform(0, 359.9)),
                                511, int(rng.integers(0, 60)))
    return static_voyage(vessel, name(rng), f"Q{''.join(rng.choice(list(LETTERS), 4))}", "NOWHERE AT SEA",
                         int(rng.integers(20, 100)))


def _sent(rng: np.random.Generator, bits: list[int], channel: str, start: int, level_db: float, rate_hz: float,
          offset_hz: float) -> Transmission:
    return Transmission(bits, channel, start, level_db, float(rng.uniform(-offset_hz, offset_hz)),
                        float(rng.uniform(0, 1 / rate_hz)), float(rng.uniform(-CLOCK_PPM, CLOCK_PPM)),
                        int(rng.integers(0, 2)))


def alone(rate_hz: float, count: int, seed: int, levels: Sequence[float] = LEVELS_DB,
          offset_hz: float = OFFSET_HZ) -> Scene:
    """``count`` messages at each level on each channel, every other slot
    on both channels at once, each level in turn; a two-slot message
    taking the slot between."""
    rng = np.random.default_rng(seed)
    transmissions = []
    slot = 0
    for number in range(count * len(levels)):
        level = levels[number % len(levels)]
        width = 1
        for channel in CHANNELS_HZ:
            bits = message(rng)
            transmissions.append(_sent(rng, bits, channel, round((slot + 1) * SLOT_S * rate_hz), level, rate_hz,
                                       offset_hz))
            width = max(width, 1 + (len(bits) > 168))
        slot += width + 1
    return Scene(rate_hz, transmissions, seed, round((slot + 2) * SLOT_S * rate_hz))


def busy(rate_hz: float, per_s: float, seconds: float, seed: int, levels: Sequence[float] = LEVELS_DB[2:],
         offset_hz: float = OFFSET_HZ) -> Scene:
    """``per_s`` messages a second across both channels for ``seconds``,
    each in a free slot drawn at random on its channel, at levels drawn
    among ``levels``."""
    rng = np.random.default_rng(seed)
    slots = int(seconds / SLOT_S)
    per_channel = min(int(round(per_s * seconds / len(CHANNELS_HZ))), slots // 3)
    transmissions = []
    for channel in CHANNELS_HZ:
        taken: set[int] = set()
        sent = 0
        for start_slot in (int(each) for each in rng.permutation(slots - 2)):
            if sent >= per_channel:
                break
            bits = message(rng)
            wanted = set(range(start_slot, start_slot + 1 + (len(bits) > 168)))
            if wanted & taken:
                continue
            taken |= wanted
            transmissions.append(_sent(rng, bits, channel, round(start_slot * SLOT_S * rate_hz),
                                       float(rng.choice(levels)), rate_hz, offset_hz))
            sent += 1
    transmissions.sort(key=lambda each: each.start)
    return Scene(rate_hz, transmissions, seed, round(slots * SLOT_S * rate_hz))


def quiet(rate_hz: float, seconds: float, seed: int) -> Scene:
    """Noise alone."""
    return Scene(rate_hz, [], seed, round(seconds * rate_hz))
