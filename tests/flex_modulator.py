"""FLEX's frames made from known content, as a paging transmitter sends
them, for the tests and tools/measure_plugins.py (docs/design/plugins.md,
FLEX in Pagers): fictitious capcodes and made-up messages, alphanumeric,
numeric, short, binary, a group's and in fragments, never a recording.

Written apart from the decoder (radiolack/plugins/flex.py), from public
documents, by other means where there are two, so that the tests compare
two computations:

- Recommendation ITU-R M.584-2 (11/1997), Annex 2, FLEX-TD: a frame of
  1.875 s, 128 frames a cycle and 15 cycles an hour, the synchronisation
  and Frame Information Word in 90 ms at 1600 bit/s, the second
  synchronisation in 25 ms, 11 blocks of 160 ms, an idle block's symbols
  alternating between the outer levels at 1600 bit/s, whatever the mode
  (1.1); eight codewords a block and phase (1.3); Annex 1's codeword, ten
  check bits of a BCH (31,21) code whose generator is x^10 + x^9 + x^8 +
  x^6 + x^5 + x^3 + 1 and a bit of even parity, the information's least
  significant bit sent first (1.4, Figure 4); a word's checksum, the
  one's complement of its 4-bit groups' sum (1.4.1). ``check_bits``
  divides by the generator with a shift register, a bit at a time, where
  the decoder reads tables of syndromes.
- Texas Instruments' SPRA193 (1997), chapter 2 and 3.4: the address
  words, a short address its capcode plus 32,768, and the temporary ones
  from 0x1F7800 (Table 2-16); the vector's types (Tables 3-32, 3-36), the
  short message's digits and tone (Table 3-34), the short instruction's
  temporary address and frame (Table 3-38); the alphanumeric message's
  header, its fragment check, continuation, fragment number from 3 then
  0, 1, 2 and 0 again, and message number, its signature and three
  seven-bit characters a word, End of Text filling the rest (Table 2-5,
  2.4); the numeric digits, four bits each from bit 0, the space filling
  (Tables 2-1, 2-10), its check's sum shortened to eight bits, whose two
  highest are added to the six others (2.2.2); the four levels, +4800 Hz for 10, +1600 Hz for 11,
  -1600 Hz for 01 and -4800 Hz for 00 (Table 3-7).
- McCulley, "FLEX paging protocol" (M.S. thesis, Virginia Tech, 1997),
  2.2 and 2.3: +4.8 kHz a binary 1 at two levels; a block's codewords
  sent column after column, the first bit of each of the eight, then the
  second (Figure 2-5).
- US patent 6,396,411 B1, Figure 2: the synchronisation, 32 bits
  alternating from 1, a 32-bit rate word, 16 bits alternating from 0,
  and the rate word's complement.
- Jelmer Bruijn's pages on FLEX (http://www.jelmerbruijn.nl/), for the
  fields' places within the Frame Information Word, the Block
  Information Word and the vector, which no primary document gives.

No public document gives the rate words' values nor what a phase each
bit of a four-level symbol and each symbol at 3200 symbols a second
carries: ``RATE_WORDS``, phase A a symbol's first bit and phase C every
second symbol at 3200, are those of multimon-ng's demod_flex.c, which
the decoder ports. The second synchronisation, which no public document
describes at 3200 symbols a second, is sent as reversals of the outer
levels: the decoder skips it.

``Transmission`` sends frames one after another, each its own mode,
their symbols' frequencies stepping at each symbol's edge, at a carrier
offset, with a clock off by ``clock_ppm``, at a C/N measured in
12.5 kHz; ``Scene`` lays transmissions over white noise as complex
samples centred on their channel, block after block; ``alone``, ``busy``
and ``quiet`` make the measure's scenes.

It imports only NumPy, so that the measure can load it from its file
without the tests' package.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

DEVIATION_HZ = 4_800.0                  # the outer levels; the inner at a third
NOISE_BANDWIDTH_HZ = 12_500.0
NOISE_DENSITY = 1e-9
SYNC_BAUD = 1_600
# (symbols a second, levels): the rate word as multimon-ng compares it, a 1 at the lower frequency.
RATE_WORDS = {(1600, 2): 0x870C, (1600, 4): 0xB068, (3200, 2): 0x7B18, (3200, 4): 0xDEA0}
MODES = tuple(RATE_WORDS)
GENERATOR_POWERS = (10, 9, 8, 6, 5, 3, 0)
FRAME_S = 1.875
SYNC2_S = 0.025
BLOCKS = 11
PHASE_WORDS = 88
SHORT_OFFSET = 32_768
CAPCODES = (1, 0x1E0000 - SHORT_OFFSET)     # the short addresses' capcodes
TEMPORARY = 0x1F7800
# Each phase's idle words, those of even places then odd: together, an idle block's reversals.
IDLE_WORDS = {"A": (0x1FFFFF, 0), "B": (0, 0), "C": (0x1FFFFF, 0), "D": (0, 0)}
ETX = 0x03
NUMERIC_VALUES = {**{str(digit): digit for digit in range(10)},
                  "U": 0xB, " ": 0xC, "-": 0xD, "]": 0xE, "[": 0xF}
LEVELS_DB = (6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 18.0, 20.0, 24.0)
OFFSET_HZ = 2_500.0
CLOCK_PPM = 50.0
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
TEXT_CHARACTERS = LETTERS + LETTERS.lower() + "0123456789 .,:;-+/()?!'"
NUMERIC_CHARACTERS = "0123456789-U[]"

# A vector's types (SPRA193, Tables 3-32 and 3-36).
INSTRUCTION, SHORT, NUMERIC, NUMBERED, ALPHANUMERIC, BINARY = 1, 2, 3, 7, 5, 6


def check_bits(information: int) -> int:
    """The ten check bits of 21 bits of information, the first sent the
    highest power: the remainder of the information times x^10 by the
    generator, from a shift register that takes it a bit at a time, the
    first sent first."""
    taps = sum(1 << power for power in GENERATOR_POWERS if power < 10)
    register = 0
    for place in range(21):
        feedback = (information >> place & 1) ^ (register >> 9 & 1)
        register = register << 1 & 0x3FF
        if feedback:
            register ^= taps
    return register


def codeword(information: int) -> int:
    """A 32-bit codeword, its bit k the k-th on the air: the 21 bits of
    information from the least significant, the ten check bits from the
    highest power's, and the even parity."""
    if not 0 <= information < 1 << 21:
        raise ValueError(f"no codeword of {information}")
    check = check_bits(information)
    word = information
    for place in range(10):
        word |= (check >> (9 - place) & 1) << (21 + place)
    return word | (bin(word).count("1") % 2) << 31


def with_checksum(information: int) -> int:
    """A word whose four lowest bits make its checksum: the one's
    complement of the sum of its 4-bit groups and its last bit."""
    total = sum(information >> shift & 0xF for shift in range(4, 20, 4)) + (information >> 20 & 1)
    return information & ~0xF | (0xF - total) & 0xF


def frame_information(cycle: int, frame: int) -> int:
    return with_checksum(cycle << 4 | frame << 8)


def block_information(vectors: int) -> int:
    """The Block Information Word of a phase without others: its address
    field from its second word, its vector field from ``vectors``."""
    return with_checksum(vectors << 10)


def vector(kind: int, start: int = 0, length: int = 0, extra: int = 0) -> int:
    """A vector: its type, its message's first word and length, or the
    bits 7 to 20 that ``extra`` gives."""
    content = extra if extra else start | length << 7
    return with_checksum(kind << 4 | content << 7)


def _sum_groups(words: Sequence[int]) -> int:
    return sum((word & 0xFF) + (word >> 8 & 0xFF) + (word >> 16 & 0x1F) for word in words)


@dataclass(frozen=True)
class Message:
    """A message sent: to ``capcodes``, more than one through a group, of
    ``kind``, its text as a receiver shows it, and in how many
    fragments."""

    capcodes: tuple[int, ...]
    kind: str
    text: str
    fragments: int = 1


@dataclass
class Entry:
    """A page within a frame: its address word, its vector's type and
    extra bits, and its message's words."""

    address: int
    kind: int
    words: list[int] = field(default_factory=list)
    extra: int = 0


def alphanumeric_fragments(text: str, size: int = 75, number: int = 0) -> list[list[int]]:
    """An alphanumeric message's words, a list for each fragment of
    ``size`` characters at most: the header, its fragment check,
    continuation and fragment number, then the signature, in the first
    fragment, and three characters a word, End of Text filling the
    last."""
    codes = [ord(character) for character in text]
    if any(code > 0x7E or code < 0x20 for code in codes):
        raise ValueError(f"not printable International Alphabet No. 5: {text!r}")
    pieces = [codes[start:start + size] for start in range(0, len(codes), size)] or [[]]
    fragments = []
    for index, piece in enumerate(pieces):
        content = ([0x7F - sum(codes) % 0x80] if index == 0 else []) + piece
        content += [ETX] * (-len(content) % 3)
        words = [content[place] | content[place + 1] << 7 | content[place + 2] << 14
                 for place in range(0, len(content), 3)]
        fragment = 3 if index == 0 else (index - 1) % 3
        header = (index < len(pieces) - 1) << 10 | fragment << 11 | number << 13
        check = ~(_sum_groups(words) + _sum_groups([header])) & 0x3FF
        fragments.append([header | check] + words)
    return fragments


def numeric_words(text: str, numbered: bool = False) -> tuple[list[int], int]:
    """A numeric message's words, two check bits first, or ten with a
    numbered message's number, then four bits a digit from bit 0, the
    space filling the last word; and the vector's four check bits."""
    bits = [0, 0] + ([0] * 8 if numbered else [])
    for character in text:
        bits += [NUMERIC_VALUES[character] >> place & 1 for place in range(4)]
    while len(bits) % 21:
        bits += [NUMERIC_VALUES[" "] >> place & 1 for place in range(4)][:21 - len(bits) % 21]
    words = [sum(bit << place for place, bit in enumerate(bits[start:start + 21])) for start in range(0, len(bits), 21)]
    if len(words) > 8:
        raise ValueError("a numeric message takes eight words at most")
    total = _sum_groups(words) & 0xFF
    check = ~((total >> 6) + (total & 0x3F)) & 0x3F
    words[0] |= check >> 4 & 0x3
    return words, check & 0xF


def short_extra(digits: str) -> int:
    """A short message's bits 7 to 20: three digits, or a tone alone when
    ``digits`` is empty."""
    if not digits:
        return 0b01
    if len(digits) != 3:
        raise ValueError("a short message holds three digits")
    return sum(NUMERIC_VALUES[digit] << (2 + 4 * place) for place, digit in enumerate(digits))


def phase_words(entries: Sequence[Entry], name: str = "A") -> list[int]:
    """Phase ``name``'s 88 words of information: its Block Information
    Word, its addresses, their vectors and their messages, then idle
    words."""
    vectors = 1 + len(entries)
    first = vectors + len(entries)
    words = [block_information(vectors)] + [entry.address for entry in entries]
    messages: list[int] = []
    for entry in entries:
        if entry.words:
            start = first + len(messages)
            length = len(entry.words) - 1 if entry.kind in (NUMERIC, NUMBERED) else len(entry.words)
            if entry.kind in (NUMERIC, NUMBERED):
                words.append(vector(entry.kind, extra=start | length << 7 | entry.extra << 10))
            else:
                words.append(vector(entry.kind, start, length))
            messages += entry.words
        else:
            words.append(vector(entry.kind, extra=entry.extra))
    words += messages
    if len(words) > PHASE_WORDS:
        raise ValueError(f"{len(words)} words do not fit in a phase")
    return words + [IDLE_WORDS[name][place % 2] for place in range(len(words), PHASE_WORDS)]


def phase_capacity(entries: Sequence[Entry]) -> int:
    return 1 + 2 * len(entries) + sum(len(entry.words) for entry in entries)


def interleaved(words: Sequence[int]) -> np.ndarray:
    """A phase's bits as the air carries them: each block's eight
    codewords column after column."""
    if len(words) != PHASE_WORDS:
        raise ValueError("a phase holds 88 words")
    codewords = [codeword(word) for word in words]
    bits = []
    for block in range(BLOCKS):
        group = codewords[8 * block:8 * block + 8]
        for place in range(32):
            bits += [word >> place & 1 for word in group]
    return np.array(bits, np.int8)


@dataclass
class Frame:
    """A frame's mode, its cycle and number, and each phase's entries."""

    mode: tuple[int, int]
    cycle: int
    number: int
    phases: dict[str, list[Entry]] = field(default_factory=dict)

    def phase_names(self) -> str:
        baud, levels = self.mode
        return {(1600, 2): "A", (1600, 4): "AB", (3200, 2): "AC", (3200, 4): "ABCD"}[(baud, levels)]

    def levels(self) -> tuple[np.ndarray, np.ndarray]:
        """Each symbol's level, in units of the outer level, and its
        length in 1600ths of a second: the synchronisation, the Frame
        Information Word, the second synchronisation and the data."""
        baud, count = self.mode
        rate_word = RATE_WORDS[self.mode] ^ 0xFFFF       # a 1 at the higher frequency
        sync = [1 - place % 2 for place in range(32)]
        a_word = rate_word << 16 | 0x5939
        sync += [a_word >> (31 - place) & 1 for place in range(32)]
        sync += [place % 2 for place in range(16)]
        sync += [(a_word ^ 0xFFFFFFFF) >> (31 - place) & 1 for place in range(32)]
        information = codeword(frame_information(self.cycle, self.number))
        sync += [information >> place & 1 for place in range(32)]
        levels = [1.0 if bit else -1.0 for bit in sync]
        lengths = [1.0] * len(levels)
        ratio = SYNC_BAUD / baud
        second = round(SYNC2_S * baud)
        levels += [1.0 if place % 2 == 0 else -1.0 for place in range(second)]
        lengths += [ratio] * second
        streams = {name: interleaved(phase_words(self.phases.get(name, []), name)) for name in self.phase_names()}
        if baud == 1600:
            pairs = [("A", "B")]
        else:
            pairs = [("A", "B"), ("C", "D")]
        symbols = []
        for place in range(len(streams["A"])):
            for high, low in pairs:
                first = streams[high][place]
                if count == 2:
                    symbols.append(1.0 if first else -1.0)
                else:
                    second_bit = streams[low][place]
                    symbols.append({(1, 0): 1.0, (1, 1): 1 / 3, (0, 1): -1 / 3, (0, 0): -1.0}[(first, second_bit)])
        levels += symbols
        lengths += [ratio] * len(symbols)
        return np.array(levels), np.array(lengths)


@dataclass
class Transmission:
    """Frames sent one after another from ``start`` (in samples of its
    scene), at ``level_db`` of C/N in 12.5 kHz, ``offset_hz`` from the
    channel's centre, preceded by idle reversals for ``lead_s``."""

    frames: list[Frame]
    start: int
    level_db: float
    offset_hz: float = 0.0
    inverted: bool = False
    delay_s: float = 0.0
    clock_ppm: float = 0.0
    phase: float = 0.0
    messages: list[Message] = field(default_factory=list)
    lead_s: float = 0.04
    _shifts: np.ndarray | None = field(default=None, repr=False, compare=False)
    _times: np.ndarray | None = field(default=None, repr=False, compare=False)
    _edges: np.ndarray | None = field(default=None, repr=False, compare=False)

    def _made(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Each symbol's level, its start in seconds and the phase at its
        start in seconds of deviation, made once."""
        if self._shifts is None:
            lead = round(self.lead_s * SYNC_BAUD)
            levels = [np.array([1.0 if place % 2 else -1.0 for place in range(lead)])]
            lengths = [np.ones(lead)]
            for frame in self.frames:
                frame_levels, frame_lengths = frame.levels()
                levels.append(frame_levels)
                lengths.append(frame_lengths)
            shifts = np.concatenate(levels)
            durations = np.concatenate(lengths) / (SYNC_BAUD * (1.0 + self.clock_ppm * 1e-6))
            if self.inverted:
                shifts = -shifts
            self._shifts = shifts
            self._times = np.concatenate(([0.0], np.cumsum(durations)))
            self._edges = np.concatenate(([0.0], np.cumsum(shifts * durations)))
        assert self._times is not None and self._edges is not None
        return self._shifts, self._times, self._edges

    def duration_s(self) -> float:
        _, times, _ = self._made()
        return self.delay_s + float(times[-1])

    def end(self, rate_hz: float) -> int:
        return self.start + math.ceil(self.duration_s() * rate_hz)

    def samples(self, first: int, count: int, rate_hz: float) -> np.ndarray:
        """Its complex samples at its level and frequency for the scene's
        samples ``first`` to ``first + count``, zero outside it."""
        shifts, times, edges = self._made()
        elapsed = (np.arange(first, first + count) - self.start) / rate_hz - self.delay_s
        index = np.clip(np.searchsorted(times, elapsed, side="right") - 1, 0, len(shifts) - 1)
        within_s = elapsed - times[index]
        cycles = self.offset_hz * elapsed + DEVIATION_HZ * (edges[index] + shifts[index] * within_s)
        amplitude = math.sqrt(10 ** (self.level_db / 10) * NOISE_DENSITY * NOISE_BANDWIDTH_HZ)
        wave = amplitude * np.exp(1j * (self.phase + 2 * math.pi * cycles))
        wave[(elapsed < 0) | (elapsed >= times[-1])] = 0
        return wave.astype(np.complex64)


@dataclass
class Scene:
    """Transmissions, one at a time, over white noise of
    ``NOISE_DENSITY``, as complex samples at ``rate_hz`` centred on their
    channel; the noise of each block comes from ``seed`` and the block's
    start."""

    rate_hz: float
    transmissions: list[Transmission]
    seed: int = 0
    end: int = 0
    _starts: list[int] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        self.transmissions.sort(key=lambda each: each.start)
        self._starts = [each.start for each in self.transmissions]

    def block(self, start: int, count: int, noise: bool = True) -> np.ndarray:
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


# Fictitious messages.

def fictitious_capcode(rng: np.random.Generator) -> int:
    return int(rng.integers(CAPCODES[0], CAPCODES[1] + 1))


def single(rng: np.random.Generator) -> tuple[Message, list[Entry]]:
    """A message to one fictitious capcode, in one frame: alphanumeric,
    numeric, numbered, short, a tone alone or binary."""
    capcode = fictitious_capcode(rng)
    address = capcode + SHORT_OFFSET
    draw = rng.random()
    if draw < 0.4:
        text = "TEST " + "".join(rng.choice(list(TEXT_CHARACTERS), int(rng.integers(0, 70))))
        text = text.rstrip(" ")
        words = alphanumeric_fragments(text)[0]
        return Message((capcode,), "alphanumeric", text), [Entry(address, ALPHANUMERIC, words)]
    if draw < 0.65:
        numbered = draw > 0.6
        text = "".join(rng.choice(list(NUMERIC_CHARACTERS), int(rng.integers(1, 35))))
        words, check = numeric_words(text, numbered)
        return Message((capcode,), "numeric", text), [Entry(address, NUMBERED if numbered else NUMERIC, words,
                                                            check)]
    if draw < 0.8:
        digits = "".join(rng.choice(list("0123456789"), 3)) if rng.random() < 0.5 else ""
        return Message((capcode,), "tone", digits), [Entry(address, SHORT, extra=short_extra(digits))]
    words = [int(word) for word in rng.integers(0, 1 << 21, int(rng.integers(2, 6)))]
    return Message((capcode,), "binary", " ".join(f"{word:06x}" for word in words)), [Entry(address, BINARY, words)]


def frames_of(mode: tuple[int, int], messages: Sequence[tuple[Message, list[Entry]]], cycle: int, number: int,
              rng: np.random.Generator) -> list[Frame]:
    """The frames that carry ``messages``, each in a phase drawn among the
    mode's, a frame filled before the next."""
    frames = [Frame(mode, cycle, number)]
    for _, entries in messages:
        for entry in entries:
            names = frames[-1].phase_names()
            for name in rng.permutation(list(names)).tolist():
                phase = frames[-1].phases.setdefault(name, [])
                if phase_capacity(phase + [entry]) <= PHASE_WORDS:
                    phase.append(entry)
                    break
            else:
                total = cycle * 128 + number + len(frames)
                frames.append(Frame(mode, total // 128 % 15, total % 128, {names[0]: [entry]}))
    return frames


def fragmented(rng: np.random.Generator, mode: tuple[int, int], cycle: int, number: int) -> tuple[Message, list[Frame]]:
    """An alphanumeric message in two or three fragments, each in its own
    frame, one after another."""
    capcode = fictitious_capcode(rng)
    count = int(rng.integers(2, 4))
    text = "TEST LONG " + "".join(rng.choice(list(TEXT_CHARACTERS), 60 * count - 10))
    pieces = alphanumeric_fragments(text, 60, int(rng.integers(0, 64)))
    frames = []
    for index, words in enumerate(pieces):
        total = cycle * 128 + number + index
        frames.append(Frame(mode, total // 128 % 15, total % 128, {"A": [Entry(capcode + SHORT_OFFSET, ALPHANUMERIC,
                                                                             words)]}))
    return Message((capcode,), "alphanumeric", text, len(pieces)), frames


def group(rng: np.random.Generator, mode: tuple[int, int], cycle: int, number: int) -> tuple[Message, list[Frame]]:
    """A group's message: short instructions that assign a temporary
    address to three capcodes in one frame, the message to that address in
    the next."""
    capcodes = tuple(fictitious_capcode(rng) for _ in range(3))
    temporary = int(rng.integers(0, 16))
    following = (number + 1) % 128
    instruction = following << 3 | temporary << 10          # bits 7 to 20: kind 000, frame, address
    first = Frame(mode, cycle, number, {"A": [Entry(capcode + SHORT_OFFSET, INSTRUCTION, extra=instruction)
                                              for capcode in capcodes]})
    text = "TEST GROUP " + "".join(rng.choice(list(TEXT_CHARACTERS), int(rng.integers(5, 40))))
    text = text.rstrip(" ")
    total = cycle * 128 + number + 1
    second = Frame(mode, total // 128 % 15, total % 128,
                   {"A": [Entry(TEMPORARY + temporary, ALPHANUMERIC, alphanumeric_fragments(text)[0])]})
    return Message(capcodes, "alphanumeric", text), [first, second]


def _transmission(rng: np.random.Generator, frames: list[Frame], messages: list[Message], start: int,
                  level: float, rate_hz: float, offset_hz: float) -> Transmission:
    return Transmission(frames, start, level, float(rng.uniform(-offset_hz, offset_hz)), bool(rng.random() < 0.5),
                        float(rng.uniform(0, 1 / rate_hz)), float(rng.uniform(-CLOCK_PPM, CLOCK_PPM)),
                        float(rng.uniform(0, 2 * math.pi)), messages)


def transmission(rng: np.random.Generator, mode: tuple[int, int], count: int, start: int, level: float,
                 rate_hz: float, offset_hz: float = OFFSET_HZ) -> Transmission:
    """``count`` messages in a mode: single ones in as few frames as they
    take, or, for one message, a fragmented one or a group's now and
    then."""
    cycle, number = int(rng.integers(0, 15)), int(rng.integers(0, 128))
    draw = rng.random() if count == 1 else 1.0
    if draw < 0.15:
        message, frames = fragmented(rng, mode, cycle, number)
        return _transmission(rng, frames, [message], start, level, rate_hz, offset_hz)
    if draw < 0.25:
        message, frames = group(rng, mode, cycle, number)
        return _transmission(rng, frames, [message], start, level, rate_hz, offset_hz)
    made = [single(rng) for _ in range(count)]
    frames = frames_of(mode, made, cycle, number, rng)
    return _transmission(rng, frames, [message for message, _ in made], start, level, rate_hz, offset_hz)


def alone(rate_hz: float, count: int, seed: int, levels: Sequence[float] = LEVELS_DB,
          modes: Sequence[tuple[int, int]] = MODES, offset_hz: float = OFFSET_HZ, per_transmission: int = 4) -> Scene:
    """``count`` messages at each level in each mode, one to
    ``per_transmission`` in each transmission, the transmissions in a
    random order one after another, a quarter to half a second apart."""
    rng = np.random.default_rng(seed)
    planned = []
    for mode in modes:
        for level in levels:
            left = count
            while left > 0:
                size = min(left, int(rng.integers(1, per_transmission + 1)))
                planned.append((mode, level, size))
                left -= size
    transmissions = []
    time_s = 0.25
    for index in rng.permutation(len(planned)).tolist():
        mode, level, size = planned[index]
        sent = transmission(rng, mode, size, round(time_s * rate_hz), level, rate_hz, offset_hz)
        transmissions.append(sent)
        time_s = sent.end(rate_hz) / rate_hz + float(rng.uniform(0.25, 0.5))
    return Scene(rate_hz, transmissions, seed, round(time_s * rate_hz))


def busy(rate_hz: float, seconds: float, seed: int, levels: Sequence[float] = LEVELS_DB[3:],
         offset_hz: float = OFFSET_HZ) -> Scene:
    """A busy channel for ``seconds``: transmissions of one to twelve
    messages in a mode drawn among the four, 50 to 500 ms apart."""
    rng = np.random.default_rng(seed)
    transmissions = []
    time_s = 0.05
    end = round(seconds * rate_hz)
    while True:
        mode = MODES[int(rng.integers(0, len(MODES)))]
        sent = transmission(rng, mode, int(rng.integers(1, 13)), round(time_s * rate_hz), float(rng.choice(levels)),
                            rate_hz, offset_hz)
        if sent.end(rate_hz) > end:
            break
        transmissions.append(sent)
        time_s = sent.end(rate_hz) / rate_hz + float(rng.uniform(0.05, 0.5))
    return Scene(rate_hz, transmissions, seed, end)


def quiet(rate_hz: float, seconds: float, seed: int) -> Scene:
    """Noise alone."""
    return Scene(rate_hz, [], seed, round(seconds * rate_hz))


# The fake rtl_tcp's pagers.

PAGERS_LEVEL_DB = 20.0
PAGERS_GAP_S = 0.5
FIRST_CAPCODE = 1_200_001


def pagers() -> list[tuple[list[Frame], bool, list[Message]]]:
    """The fake band's FLEX transmissions, each its frames, its polarity
    and its messages to fictitious capcodes: an alphanumeric message at
    1600 bit/s, a numeric one at 3200 bit/s, inverted, in phase C, a
    group's message at 6400 bit/s, a short message and a tone at 3200
    bit/s in 4-FSK, and a message in two fragments, inverted."""
    capcode = FIRST_CAPCODE
    first = alphanumeric_fragments("FLEX TEST AT 1600/2")[0]
    digits, check = numeric_words("0123456789")
    group_capcodes = (capcode + 2, capcode + 3, capcode + 4)
    temporary = 5
    instruction = 3 << 3 | temporary << 10                  # bits 7 to 20: kind 000, frame 3, the address
    long_text = "FLEX TEST IN TWO FRAGMENTS, EACH IN A FRAME OF ITS OWN"
    fragments = alphanumeric_fragments(long_text, 30, 9)
    return [
        ([Frame((1600, 2), 0, 0, {"A": [Entry(capcode + SHORT_OFFSET, ALPHANUMERIC, first)]})], False,
         [Message((capcode,), "alphanumeric", "FLEX TEST AT 1600/2")]),
        ([Frame((3200, 2), 0, 1, {"C": [Entry(capcode + 1 + SHORT_OFFSET, NUMERIC, digits, check)]})], True,
         [Message((capcode + 1,), "numeric", "0123456789")]),
        ([Frame((3200, 4), 0, 2, {"A": [Entry(each + SHORT_OFFSET, INSTRUCTION, extra=instruction)
                                        for each in group_capcodes]}),
          Frame((3200, 4), 0, 3, {"A": [Entry(TEMPORARY + temporary, ALPHANUMERIC,
                                              alphanumeric_fragments("FLEX GROUP TEST")[0])]})], False,
         [Message(group_capcodes, "alphanumeric", "FLEX GROUP TEST")]),
        ([Frame((1600, 4), 0, 4, {"B": [Entry(capcode + 5 + SHORT_OFFSET, SHORT, extra=short_extra("042")),
                                        Entry(capcode + 6 + SHORT_OFFSET, SHORT, extra=short_extra(""))]})], False,
         [Message((capcode + 5,), "tone", "042"), Message((capcode + 6,), "tone", "")]),
        ([Frame((3200, 4), 0, 5 + index, {"D": [Entry(capcode + 7 + SHORT_OFFSET, ALPHANUMERIC, words)]})
          for index, words in enumerate(fragments)], True,
         [Message((capcode + 7,), "alphanumeric", long_text, len(fragments))]),
    ]


class Pagers:
    """``pagers``' transmissions sent one after another, ``gap_s`` apart,
    from time 0, round and round, each at ``level_db`` of C/N in 12.5 kHz,
    as the fake rtl_tcp's ``sky`` takes them (tests/fakes.py): their
    ``samples`` alone for a span of time, at a rate and an offset of the
    channel, over a noise whose RMS the caller gives. ``sent`` are the
    messages, the same every round."""

    def __init__(self, level_db: float = PAGERS_LEVEL_DB, gap_s: float = PAGERS_GAP_S) -> None:
        self._planned = pagers()
        self.sent = [message for _, _, messages in self._planned for message in messages]
        self._level_db = level_db
        self._starts_s: list[float] = []
        self._lengths_s: list[float] = []
        time_s = 0.0
        for frames, inverted, _ in self._planned:
            self._starts_s.append(time_s)
            self._lengths_s.append(Transmission(frames, 0, 0.0, inverted=inverted).duration_s())
            time_s += self._lengths_s[-1] + gap_s
        self.period_s = time_s
        self._sent: dict[tuple[int, float], Transmission] = {}     # each transmission at an offset, the latest few

    def _transmission(self, index: int, offset_hz: float) -> Transmission:
        key = (index, offset_hz)
        if key not in self._sent:
            if len(self._sent) > 2 * len(self._planned):
                self._sent.clear()
            frames, inverted, messages = self._planned[index]
            self._sent[key] = Transmission(frames, 0, 0.0, offset_hz, inverted, messages=messages)
        return self._sent[key]

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        out = np.zeros(count, np.complex64)
        amplitude = math.sqrt(10 ** (self._level_db / 10) * noise_rms ** 2 / rate_hz * NOISE_BANDWIDTH_HZ)
        unit = math.sqrt(NOISE_DENSITY * NOISE_BANDWIDTH_HZ)       # a level of 0 dB's amplitude, divided out
        end_s = start_s + count / rate_hz
        for cycle in range(max(0, math.floor(start_s / self.period_s) - 1), math.floor(end_s / self.period_s) + 1):
            for index, begin_s in enumerate(self._starts_s):
                first_s = cycle * self.period_s + begin_s
                if first_s < end_s and first_s + self._lengths_s[index] > start_s:
                    sent = self._transmission(index, offset_hz)
                    out += amplitude / unit * sent.samples(round((start_s - first_s) * rate_hz), count, rate_hz)
        return out
