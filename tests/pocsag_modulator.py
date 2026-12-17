"""POCSAG's pages made from known content, as a paging transmitter sends
them, for the tests and tools/measure_plugins.py (docs/design/plugins.md,
Pagers, Pagers' tests): fictitious addresses and made-up content,
numeric, alphanumeric and tone-only, never a recording.

Written from Recommendation ITU-R M.584-2 (11/1997), Annex 1, Radiopaging
Code No. 1, apart from the plugin's code (radiolack/plugins/pocsag.py), by
other means where there are two, so that the tests compare two
computations: ``check_bits`` computes a codeword's ten check bits with a
shift register that divides by the generator polynomial, x^10 + x^9 +
x^8 + x^6 + x^5 + x^3 + 1, a bit at a time, where the decoder reads
tables of syndromes, and ``codeword`` adds the bit of even parity (1.4);
``address_codeword`` writes the flag 0, the address's 18 most significant
bits and the two function bits (1.3.2), ``message_codeword`` the flag 1
and 20 bits of message (1.3.3); ``numeric_page`` and
``alphanumeric_page`` lay their characters out bit by bit, each
character's bit 1 first, from Table 3 and from International Alphabet
No. 5, a numeric message's last codeword filled with spaces and an
alphanumeric one's with nulls (2.1, 2.2); ``codewords`` puts each page's
address codeword in the frame that its three least significant bits
name, idle codewords filling the codewords between, its message after
it, across batches, and ends the transmission with an idle codeword, at
the end of a batch (1.2, 1.3); ``air_bits`` sends the preamble's 576
reversals first (1.1) and each batch's synchronisation codeword before
its eight frames (1.2).

Recommendation ITU-R M.539-3 (09/1994), 4.3, gives the modulation:
``Transmission`` sends the bits as direct FSK, NRZ, a binary 1 a negative
shift of 4.5 kHz and a 0 a positive one, the opposite when ``inverted``,
the frequency stepping at each bit's edge, at a carrier offset, with a
clock off by ``clock_ppm``, at a C/N measured in 12.5 kHz; its phase is
computed at each sample's time, so that a scene at a receiver's rate
needs no copy of its samples. ``Scene`` lays transmissions over white
noise as complex samples centred on their channel, block after block;
``alone``, ``busy`` and ``quiet`` make the measure's scenes: pages at
each C/N and rate one transmission after another, a busy channel, and
noise alone.

It imports only NumPy, so that the measure can load it from its file
without the tests' package.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

BAUDS = (512, 1200, 2400)
DEVIATION_HZ = 4_500.0                  # M.539-3, 4.3: ±4.5 kHz in a 25 kHz channel
NOISE_BANDWIDTH_HZ = 12_500.0           # where a C/N is measured
NOISE_DENSITY = 1e-9                    # the noise's power per hertz, in full scale's units
PREAMBLE_BITS = 576
SYNC = 0x7CD215D8                       # the synchronisation codeword, 1.2
IDLE = 0x7A89C197                       # the idle codeword, 1.3.4
GENERATOR_POWERS = (10, 9, 8, 6, 5, 3, 0)
FRAMES = 8
BATCH_CODEWORDS = 2 * FRAMES
LEVELS_DB = (6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 20.0)
OFFSET_HZ = 2_500.0                     # the transmitters' carriers, within this of the channel's
CLOCK_PPM = 50.0                        # the bit rate's error, at most
# Table 3's characters by value, the spare one (1010) left out.
NUMERIC_VALUES = {**{str(digit): digit for digit in range(10)},
                  "U": 0b1011, " ": 0b1100, "-": 0b1101, "]": 0b1110, "[": 0b1111}
NUMERIC_FUNCTION = 0
ALPHANUMERIC_FUNCTION = 3
END_OF_TRANSMISSION = 0x04
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
TEXT_CHARACTERS = LETTERS + LETTERS.lower() + "0123456789 .,:;-+/()?!'"
NUMERIC_CHARACTERS = "0123456789 -U[]"


def check_bits(data: int) -> int:
    """The ten check bits of a codeword's 21 first bits, flag first: the
    remainder of the data times x^10 by the generator polynomial, from a
    shift register that takes the data a bit at a time, most significant
    first."""
    feedback_taps = sum(1 << power for power in GENERATOR_POWERS if power < 10)
    register = 0
    for place in range(20, -1, -1):
        feedback = (data >> place & 1) ^ (register >> 9 & 1)
        register = register << 1 & 0x3FF
        if feedback:
            register ^= feedback_taps
    return register


def codeword(flag: int, content: int) -> int:
    """A 32-bit codeword: the flag, 20 bits, the check bits and the even
    parity."""
    if flag not in (0, 1) or not 0 <= content < 1 << 20:
        raise ValueError(f"no codeword of flag {flag} and content {content}")
    data = flag << 20 | content
    word = (data << 10 | check_bits(data)) << 1
    return word | bin(word).count("1") % 2


def address_codeword(address: int, function: int) -> int:
    if not 0 <= address < 1 << 21 or not 0 <= function < 4:
        raise ValueError(f"no address codeword for {address} and function {function}")
    return codeword(0, (address >> 3) << 2 | function)


def message_codeword(content: int) -> int:
    return codeword(1, content)


# Nothing may give an address codeword these 18 bits: the idle and synchronisation codewords' own.
RESERVED_PREFIXES = frozenset({IDLE >> 13 & 0x3FFFF, SYNC >> 13 & 0x3FFFF})


@dataclass(frozen=True)
class Page:
    """A page sent: its 21-bit address, its function, its message's
    20-bit words, none for a tone-only page, and its text."""

    address: int
    function: int
    words: tuple[int, ...] = ()
    text: str = ""


def _words(bits: Sequence[int]) -> tuple[int, ...]:
    return tuple(int("".join(map(str, bits[start:start + 20])), 2) for start in range(0, len(bits), 20))


def numeric_page(address: int, text: str, function: int = NUMERIC_FUNCTION) -> Page:
    """A numeric page: four bits a character, bit 1 first, the last word
    filled with spaces."""
    bits = []
    for character in text:
        bits += [NUMERIC_VALUES[character] >> place & 1 for place in range(4)]
    while len(bits) % 20:
        bits += [NUMERIC_VALUES[" "] >> place & 1 for place in range(4)]
    return Page(address, function, _words(bits), text)


def alphanumeric_page(address: int, text: str, function: int = ALPHANUMERIC_FUNCTION,
                      end: int | None = None) -> Page:
    """An alphanumeric page: seven bits of IA5 a character, bit 1 first,
    then ``end`` if given, the last word filled with nulls, the last of
    them cut short."""
    codes = [ord(character) for character in text] + ([] if end is None else [end])
    if any(code > 0x7F for code in codes):
        raise ValueError(f"not International Alphabet No. 5: {text!r}")
    bits = [code >> place & 1 for code in codes for place in range(7)]
    bits += [0] * (-len(bits) % 20)
    return Page(address, function, _words(bits), text)


def codewords(pages: Sequence[Page], errors: Mapping[int, int] | None = None) -> list[int]:
    """The codewords of whole batches, without their synchronisation
    codewords, that carry ``pages`` in their order: each address
    codeword in its frame, the idle codeword filling the codewords before
    it, its message after it; an idle codeword last. ``errors`` flips the
    bits of a codeword by its place."""
    stream: list[int] = []
    for page in pages:
        frame = page.address & (FRAMES - 1)
        place = len(stream) % BATCH_CODEWORDS
        if place > 2 * frame + 1:
            stream += [IDLE] * (BATCH_CODEWORDS - place)
            place = 0
        stream += [IDLE] * max(0, 2 * frame - place)
        stream.append(address_codeword(page.address, page.function))
        stream += [message_codeword(word) for word in page.words]
    stream.append(IDLE)
    stream += [IDLE] * (-len(stream) % BATCH_CODEWORDS)
    for place, flips in (errors or {}).items():
        stream[place] ^= flips
    return stream


def air_bits(stream: Sequence[int], preamble_bits: int = PREAMBLE_BITS) -> np.ndarray:
    """What the air carries: the preamble's reversals, 1 first, then each
    batch, its synchronisation codeword first, each codeword most
    significant bit first."""
    if len(stream) % BATCH_CODEWORDS:
        raise ValueError("not whole batches")
    words = []
    for start in range(0, len(stream), BATCH_CODEWORDS):
        words += [SYNC, *stream[start:start + BATCH_CODEWORDS]]
    bits = [(1 - index % 2) for index in range(preamble_bits)]
    for word in words:
        bits += [word >> (31 - place) & 1 for place in range(32)]
    return np.array(bits, np.int8)


@dataclass
class Transmission:
    """Pages sent at ``baud``: from ``start`` (in samples of its scene),
    at ``level_db`` of C/N in 12.5 kHz, ``offset_hz`` from the channel's
    centre; ``stream`` replaces the codewords that the pages make, and
    ``preamble_bits`` the preamble's length."""

    pages: list[Page]
    baud: int
    start: int
    level_db: float
    offset_hz: float = 0.0
    inverted: bool = False
    delay_s: float = 0.0
    clock_ppm: float = 0.0
    phase: float = 0.0
    errors: dict[int, int] = field(default_factory=dict)
    stream: list[int] | None = None
    preamble_bits: int = PREAMBLE_BITS
    _shifts: np.ndarray | None = field(default=None, repr=False, compare=False)
    _edges: np.ndarray | None = field(default=None, repr=False, compare=False)

    @property
    def bit_s(self) -> float:
        return 1.0 / (self.baud * (1.0 + self.clock_ppm * 1e-6))

    def codewords(self) -> list[int]:
        return list(self.stream) if self.stream is not None else codewords(self.pages, self.errors)

    def bits(self) -> np.ndarray:
        return air_bits(self.codewords(), self.preamble_bits)

    def _made(self) -> tuple[np.ndarray, np.ndarray]:
        """Each bit's shift, +1 or -1 of the deviation, and the phase at
        each bit's start in seconds of deviation, made once."""
        if self._shifts is None:
            shifts = 1.0 - 2.0 * self.bits()            # a binary 1 a negative shift
            if self.inverted:
                shifts = -shifts
            self._shifts = shifts
            self._edges = np.concatenate(([0.0], np.cumsum(shifts) * self.bit_s))
        assert self._edges is not None
        return self._shifts, self._edges

    def length(self, rate_hz: float) -> int:
        shifts, _ = self._made()
        return math.ceil((self.delay_s + len(shifts) * self.bit_s) * rate_hz)

    def end(self, rate_hz: float) -> int:
        return self.start + self.length(rate_hz)

    def samples(self, first: int, count: int, rate_hz: float) -> np.ndarray:
        """Its complex samples at its level and frequency for the scene's
        samples ``first`` to ``first + count``, zero outside it."""
        shifts, edges = self._made()
        elapsed = (np.arange(first, first + count) - self.start) / rate_hz - self.delay_s
        index = np.clip(np.floor(elapsed / self.bit_s).astype(np.int64), 0, len(shifts) - 1)
        within_s = elapsed - index * self.bit_s
        cycles = self.offset_hz * elapsed + DEVIATION_HZ * (edges[index] + shifts[index] * within_s)
        amplitude = math.sqrt(10 ** (self.level_db / 10) * NOISE_DENSITY * NOISE_BANDWIDTH_HZ)
        wave = amplitude * np.exp(1j * (self.phase + 2 * math.pi * cycles))
        wave[(elapsed < 0) | (elapsed >= len(shifts) * self.bit_s)] = 0
        return wave.astype(np.complex64)


@dataclass
class Scene:
    """Transmissions, one at a time, over white noise of
    ``NOISE_DENSITY``, as complex samples at ``rate_hz`` centred on their
    channel; the noise of each block comes from ``seed`` and the block's
    start, so that a block is the same whenever it is asked."""

    rate_hz: float
    transmissions: list[Transmission]
    seed: int = 0
    end: int = 0
    _starts: list[int] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        self.transmissions.sort(key=lambda each: each.start)
        self._starts = [each.start for each in self.transmissions]

    def block(self, start: int, count: int, noise: bool = True) -> np.ndarray:
        """Samples ``start`` to ``start + count``."""
        if noise:
            rng = np.random.default_rng((self.seed, start))
            sigma = math.sqrt(NOISE_DENSITY * self.rate_hz / 2)
            samples = (rng.normal(0.0, sigma, count) + 1j * rng.normal(0.0, sigma, count)).astype(np.complex64)
        else:
            samples = np.zeros(count, np.complex64)
        for index in range(bisect.bisect_left(self._starts, start + count) - 1, -1, -1):
            each = self.transmissions[index]
            low, high = max(each.start, start), min(each.end(self.rate_hz), start + count)
            if low < high:
                samples[low - start:high - start] += each.samples(low, high - low, self.rate_hz)
            elif each.end(self.rate_hz) <= start:
                break
        return samples


# Fictitious pages.

def fictitious_address(rng: np.random.Generator) -> int:
    """An address drawn at random, never one whose address codeword could
    be an idle or synchronisation codeword."""
    while True:
        address = int(rng.integers(0, 1 << 21))
        if address >> 3 not in RESERVED_PREFIXES:
            return address


def page(rng: np.random.Generator) -> Page:
    """A fictitious page: tone-only now and then, numeric or
    alphanumeric otherwise, some of the alphanumeric ones ended by End
    of Transmission."""
    address = fictitious_address(rng)
    draw = rng.random()
    if draw < 0.15:
        return Page(address, int(rng.integers(0, 4)))
    if draw < 0.5:
        text = "".join(rng.choice(list(NUMERIC_CHARACTERS), int(rng.integers(1, 41))))
        return numeric_page(address, text)
    text = "TEST " + "".join(rng.choice(list(TEXT_CHARACTERS), int(rng.integers(0, 76))))
    return alphanumeric_page(address, text, end=END_OF_TRANSMISSION if rng.random() < 0.5 else None)


def _sent(rng: np.random.Generator, pages: list[Page], baud: int, start: int, level_db: float, rate_hz: float,
          offset_hz: float) -> Transmission:
    return Transmission(pages, baud, start, level_db, float(rng.uniform(-offset_hz, offset_hz)),
                        bool(rng.random() < 0.5), float(rng.uniform(0, 1 / rate_hz)),
                        float(rng.uniform(-CLOCK_PPM, CLOCK_PPM)), float(rng.uniform(0, 2 * math.pi)))


def alone(rate_hz: float, count: int, seed: int, levels: Sequence[float] = LEVELS_DB,
          bauds: Sequence[int] = BAUDS, offset_hz: float = OFFSET_HZ, per_transmission: int = 4) -> Scene:
    """``count`` pages at each level at each rate, one to
    ``per_transmission`` in each transmission, the transmissions in a
    random order one after another, a quarter to half a second apart;
    each inverted or not, its carrier within ``offset_hz``."""
    rng = np.random.default_rng(seed)
    planned = []
    for baud in bauds:
        for level in levels:
            left = count
            while left:
                size = min(left, int(rng.integers(1, per_transmission + 1)))
                planned.append((baud, level, [page(rng) for _ in range(size)]))
                left -= size
    transmissions = []
    time_s = 0.25
    for index in rng.permutation(len(planned)).tolist():
        baud, level, pages = planned[index]
        sent = _sent(rng, pages, baud, round(time_s * rate_hz), level, rate_hz, offset_hz)
        transmissions.append(sent)
        time_s = sent.end(rate_hz) / rate_hz + float(rng.uniform(0.25, 0.5))
    return Scene(rate_hz, transmissions, seed, round(time_s * rate_hz))


def busy(rate_hz: float, seconds: float, seed: int, levels: Sequence[float] = LEVELS_DB[3:],
         offset_hz: float = OFFSET_HZ) -> Scene:
    """A busy channel for ``seconds``: transmissions of one to eight pages
    at a rate drawn among the three, 50 to 500 ms apart, at levels drawn
    among ``levels``."""
    rng = np.random.default_rng(seed)
    transmissions = []
    time_s = 0.05
    end = round(seconds * rate_hz)
    while True:
        pages = [page(rng) for _ in range(int(rng.integers(1, 9)))]
        sent = _sent(rng, pages, int(rng.choice(BAUDS)), round(time_s * rate_hz), float(rng.choice(levels)),
                     rate_hz, offset_hz)
        if sent.end(rate_hz) > end:
            break
        transmissions.append(sent)
        time_s = sent.end(rate_hz) / rate_hz + float(rng.uniform(0.05, 0.5))
    return Scene(rate_hz, transmissions, seed, end)


def quiet(rate_hz: float, seconds: float, seed: int) -> Scene:
    """Noise alone."""
    return Scene(rate_hz, [], seed, round(seconds * rate_hz))


# The fake band's pagers (tests/fake_rtl_tcp.py's "pagers" device).

PAGERS_LEVEL_DB = 20.0
PAGERS_GAP_S = 0.5


def pagers() -> list[tuple[int, bool, list[Page]]]:
    """The fake band's transmissions, each its rate, its polarity and its
    pages to fictitious addresses: an alphanumeric page at 1200 bauds, a
    numeric one at 512 bauds, inverted, and a tone-only page then an
    alphanumeric one at 2400 bauds."""
    return [(1200, False, [alphanumeric_page(1_000_003, "TEST PAGE AT 1200 BAUDS")]),
            (512, True, [numeric_page(1_000_014, "0123456789")]),
            (2400, False, [Page(1_000_025, 1), alphanumeric_page(1_000_036, "TEST PAGE AT 2400 BAUDS")])]


class Pagers:
    """``pagers``' transmissions sent one after another, ``gap_s`` apart,
    from time 0, round and round, each at ``level_db`` of C/N in 12.5 kHz,
    as the fake rtl_tcp's ``sky`` takes them (tests/fakes.py): their
    ``samples`` alone for a span of time, at a rate and an offset of the
    channel, over a noise whose RMS the caller gives. ``sent`` are the
    pages with their rate, the same every round."""

    def __init__(self, level_db: float = PAGERS_LEVEL_DB, gap_s: float = PAGERS_GAP_S) -> None:
        self._planned = pagers()
        self.sent = [(baud, page) for baud, _, pages in self._planned for page in pages]
        self._level_db = level_db
        self._starts_s: list[float] = []
        time_s = 0.0
        for baud, inverted, pages in self._planned:
            self._starts_s.append(time_s)
            sent = Transmission(pages, baud, 0, 0.0, inverted=inverted)
            time_s += len(sent.bits()) * sent.bit_s + gap_s
        self.period_s = time_s
        self._sent: dict[tuple[int, float], Transmission] = {}     # each transmission at an offset, the latest few

    def _transmission(self, index: int, offset_hz: float) -> Transmission:
        key = (index, offset_hz)
        if key not in self._sent:
            if len(self._sent) > 2 * len(self._planned):
                self._sent.clear()
            baud, inverted, pages = self._planned[index]
            self._sent[key] = Transmission(pages, baud, 0, 0.0, offset_hz, inverted)
        return self._sent[key]

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        out = np.zeros(count, np.complex64)
        amplitude = math.sqrt(10 ** (self._level_db / 10) * noise_rms ** 2 / rate_hz * NOISE_BANDWIDTH_HZ)
        unit = math.sqrt(NOISE_DENSITY * NOISE_BANDWIDTH_HZ)       # a level of 0 dB's amplitude, divided out
        end_s = start_s + count / rate_hz
        for cycle in range(max(0, math.floor(start_s / self.period_s) - 1), math.floor(end_s / self.period_s) + 1):
            for index, begin_s in enumerate(self._starts_s):
                sent = self._transmission(index, offset_hz)
                first_s = cycle * self.period_s + begin_s
                if first_s < end_s and first_s + len(sent.bits()) * sent.bit_s > start_s:
                    out += amplitude / unit * sent.samples(round((start_s - first_s) * rate_hz), count, rate_hz)
        return out
