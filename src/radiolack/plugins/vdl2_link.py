"""VDL Mode 2 (docs/design/plugins.md, ACARS, the thirteenth plugin): a
channel's samples into the frames that aircraft and ground stations send,
and the ACARS blocks that they carry.

Written for Radiolack from ICAO's Annex 10, Volume III, Part I, 6.4.2 and
6.4.3: 10,500 symbols a second, each a change of phase that says three bits,
through a raised cosine of 0.6; a burst's ramp-up, its unique word of
sixteen symbols, its length with the parity that puts one wrong bit right,
the scrambling, the interleaving and Reed-Solomon's (255, 249) code over the
field of ``ccsds``, its check octets two or four alone after a short row.
What the Annex leaves to its manual, how a frame's addresses are laid out,
what names ACARS in one, and the longest burst worth waiting for, are facts
read in dumpvdl2 (GPL-3.0-or-later) and libacars (MIT), nothing of them
copied.

``Receiver`` seeks the unique word at every sample by the phase from each
symbol to the next, whatever the carrier's offset, which the same sum tells;
it is then checked with the offset taken out, all its symbols together. A
burst is read once it has come whole: a filter that keeps the symbols apart
after the transmitter's raised cosine (``TAPS``), a straight line through
the timing that the signal's strength tells, for the sender's clock, and the
carrier's phase from the symbols' eighth power, smoothed over ``SMOOTHED``
symbols. A phase wrong by an eighth of a turn stays so: only the change from
one symbol to the next is read.

A frame is returned only whole: the rows of its burst that Reed-Solomon's
code puts right, then its own check. An ACARS block in it passes its own
check too (``acars_link.check``)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from . import ax25
from .acars_link import Block, check
from .ccsds import EXP, LOG

SYMBOLS_PER_S = 10_500
CHANNEL_RATE_HZ = 42_000.0
CHANNEL_WIDTH_HZ = 19_000.0             # the raised cosine's 8.4 kHz either side, and most of the carrier's offset
STEP = round(CHANNEL_RATE_HZ / SYMBOLS_PER_S)       # samples a symbol
ROLL_OFF = 0.6                          # the transmitter's
KEPT_ROLL_OFF = 0.4                     # after ``TAPS``: the least noise, but for a hundredth of a decibel

UNIQUE_WORD = np.array([0, 3, 2, 4, 0, 1, 6, 4, 1, 7, 2, 5, 6, 5, 7, 3])     # the phase's changes, in eighths
WORD = len(UNIQUE_WORD)
BITS_OF = np.array([0b000, 0b001, 0b011, 0b010, 0b110, 0b111, 0b101, 0b100])  # three bits, by the phase's change
APART_LEAST = 0.8                       # of the unique word's strength, from each symbol to the next
TOGETHER_LEAST = 0.6                    # of its energy, all its symbols together

LENGTH_BITS, PARITY_BITS = 17, 5
HEADER_BITS = 3 + LENGTH_BITS + PARITY_BITS
HEADER_SYMBOLS = -(-HEADER_BITS // 3)
LENGTH_MAX = 0x3FFF                     # bits: longer is a header misread
ROW, CHECKS = 249, 6                    # octets
FIRST_ROOT = 120

SMOOTHED = 33                           # symbols, over which the carrier's phase is smoothed
TIMED = 32                              # symbols, over which one timing is told
TIMING_ERROR = 0.05                     # symbols: the unique word's, and each of those timings'
CLOCK_ERROR = 60e-6                     # the sender's and the receiver's
WAITING_MAX = 8                         # bursts awaited at once: most are noise
PIECE = 4_096                           # samples taken at once, too few for as many bursts to come whole

FLAG = "01111110"
FRAME_LEAST = 11                        # octets: two addresses, the control octet and the check
ACARS = b"\xff\xff\x01"                 # what names ACARS in a frame, and its ``SOH``
STX, ETX, ETB, DEL = 0x02, 0x03, 0x17, 0x7F
ACARS_HEADER = 12

AIRCRAFT, GROUND, DELEGATED, EVERYONE = 1, 4, 5, 7      # an address's type


@dataclass(frozen=True)
class Address:
    """One end of a frame: its type, ``AIRCRAFT`` or a ground station's, and
    its 24 bits, for an aircraft its ICAO address."""

    kind: int
    address: int


@dataclass(frozen=True)
class Frame:
    """A frame: when its burst's unique word began, in seconds from the
    stream's start, its burst's power in dBFS and its carrier's offset, who
    sent it and to whom, whether the aircraft that sent it says that it is
    on the ground, whether it is a response, its control octet, what it
    carries, how many of its burst's octets were put right, and the ACARS
    block in it."""

    time_s: float
    level_db: float
    offset_hz: float
    source: Address
    destination: Address
    on_ground: bool
    response: bool
    control: int
    data: bytes
    corrected: int = 0
    acars: Block | None = None


# ---------------------------------------------------------------- The burst's bits

def _scrambling(count: int) -> np.ndarray:
    """The scrambler's first ``count`` bits."""
    register = [int(bit) for bit in "110100101011001"]
    bits = np.empty(count, np.uint8)
    for at in range(count):
        bits[at] = added = register[0] ^ register[14]
        register = [added] + register[:14]
    return bits


def _rows(octets: int) -> tuple[list[int], list[int]]:
    """How many octets each row of a burst holds, and how many check octets
    follow it."""
    rows = [ROW] * (octets // ROW) + ([octets % ROW] if octets % ROW else [])
    return rows, [0 if each < 3 else 2 if each < 31 else 4 if each < 68 else 6 for each in rows]


_LONGEST = -(-LENGTH_MAX // 8)
_SCRAMBLING = _scrambling(HEADER_BITS + 8 * (_LONGEST + sum(_rows(_LONGEST)[1])) + 3)
# What each bit of the header, but the reserved ones, adds to its parity.
_PARITY = np.array([[int(bit) for bit in row] for row in (
    "0000000011111111111110000", "0011111100001111111101000", "1100011100110000111100100",
    "1101101101010011001100010", "0110100111100101010100001")])


def length_of(header: np.ndarray) -> int | None:
    """The bits that a burst's header, unscrambled, says that its frames
    take, one wrong bit put right; None where it cannot be right."""
    header = header.copy()
    header[:3] = 0                      # reserved, always zero
    wrong = _PARITY @ header % 2
    if wrong.any():
        places = np.flatnonzero((_PARITY[:, 3:] == wrong[:, None]).all(axis=0))
        if len(places) != 1:
            return None
        header[3 + places[0]] ^= 1
    length = int(header[3:3 + LENGTH_BITS] @ (1 << np.arange(LENGTH_BITS)))
    return length if 8 * FRAME_LEAST + 2 * len(FLAG) <= length <= LENGTH_MAX else None


def burst_bits(length: int) -> int:
    """How many bits follow the unique word of a burst whose frames take
    ``length``."""
    octets = -(-length // 8)
    return HEADER_BITS + 8 * (octets + sum(_rows(octets)[1]))


_POWERS = (np.arange(FIRST_ROOT, FIRST_ROOT + CHECKS)[:, None] * np.arange(254, -1, -1)[None, :]) % 255


def _syndromes(row: np.ndarray) -> list[int]:
    sent = np.flatnonzero(row)
    return [int(each) for each in np.bitwise_xor.reduce(EXP[(LOG[row[sent]] + _POWERS[:, sent]) % 255], axis=1)]


def _times(a: int, b: int) -> int:
    return int(EXP[(LOG[a] + LOG[b]) % 255]) if a and b else 0


def _over(a: int, b: int) -> int:
    return int(EXP[(LOG[a] - LOG[b]) % 255]) if a else 0


def _product(a: Sequence[int], b: Sequence[int]) -> list[int]:
    """Two polynomials', their lowest power first."""
    out = [0] * (len(a) + len(b) - 1)
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            out[i + j] ^= _times(x, y)
    return out


def _at(polynomial: Sequence[int], log: int) -> int:
    """A polynomial's value at the power ``log`` of the field's root."""
    value = 0
    for power, term in enumerate(polynomial):
        value ^= int(EXP[(LOG[term] + power * log) % 255]) if term else 0
    return value


def put_right(row: np.ndarray, data: int, checks: int) -> tuple[np.ndarray, int] | None:
    """A row of 255 octets whose first ``data`` and the ``checks`` after its
    249th were sent, the others zero, with its wrong octets put right and how
    many they were: half as many as its check octets at most; None where that
    does not explain it."""
    syndromes = _syndromes(row)
    if not any(syndromes) and checks == CHECKS:
        return row, 0
    erased = [254 - place for place in range(ROW + checks, ROW + CHECKS)]       # as powers
    erasing = [1]
    for power in erased:
        erasing = _product(erasing, [1, int(EXP[power])])
    left = _product(erasing, syndromes)[len(erased):CHECKS]     # what the erasures do not explain
    # Berlekamp and Massey's shortest register that gives them.
    locator, before, length, shift, last = [1], [1], 0, 1, 1
    for at, value in enumerate(left):
        for i in range(1, min(length, len(locator) - 1) + 1):
            value ^= _times(locator[i], left[at - i])
        if not value:
            shift += 1
            continue
        scale = _over(value, last)
        updated = locator + [0] * max(0, len(before) + shift - len(locator))
        for i, term in enumerate(before):
            updated[i + shift] ^= _times(scale, term)
        if 2 * length <= at:
            before, length, last, shift = locator, at + 1 - length, value, 1
        else:
            shift += 1
        locator = updated
    if 2 * length > len(left):
        return None
    sent = [*range(data), *range(ROW, ROW + checks)]
    errors = [254 - place for place in sent if not _at(locator, place - 254)]
    if len(errors) != length:
        return None
    # Forney's values.
    locator = _product(erasing, locator[:length + 1])
    evaluator = _product(syndromes, locator)[:CHECKS]
    slope = [term if power % 2 else 0 for power, term in enumerate(locator)][1:]
    right = row.copy()
    for power in errors + erased:
        value = _over(_at(evaluator, -power), _at(slope, -power))
        right[254 - power] ^= _times(value, int(EXP[(1 - FIRST_ROOT) * power % 255]))
    return None if any(_syndromes(right)) else (right, length)


def octets_of(bits: np.ndarray, length: int) -> tuple[bytes, int] | None:
    """The octets of a burst's frames, from the bits after its header, each
    row put right, and how many octets were wrong; None where a row cannot
    be."""
    octets = -(-length // 8)
    rows, checks = _rows(octets)
    received = np.packbits(bits[:8 * (octets + sum(checks))], bitorder="little")
    table = np.zeros((len(rows), ROW + CHECKS), np.int64)
    # Column after column, a row that is over left out.
    held = np.arange(ROW + CHECKS)[None, :]
    first, second = np.array(rows)[:, None], np.array(checks)[:, None]
    sent = np.where(held < ROW, held < first, held - ROW < second)
    columns, lines = np.nonzero(sent.T)
    table[lines, columns] = received
    corrected = 0
    for number, (data, count) in enumerate(zip(rows, checks)):
        if count:
            right = put_right(table[number], data, count)
            if right is None:
                return None
            table[number] = right[0]
            corrected += right[1]
    return b"".join(table[number, :data].astype(np.uint8).tobytes() for number, data in enumerate(rows)), corrected


# ---------------------------------------------------------------- The frames

def frames_of(octets: bytes, length: int) -> list[bytes]:
    """The frames between the flags of a burst's bits that pass their check,
    without it."""
    sent = np.unpackbits(np.frombuffer(octets, np.uint8), bitorder="little")[:length]
    bits = (sent + ord("0")).tobytes().decode("ascii")
    frames = []
    for part in bits.split(FLAG):
        part = part.replace("111110", "11111")
        if len(part) % 8 or len(part) < 8 * FRAME_LEAST:
            continue
        data = np.packbits(np.frombuffer(part.encode("ascii"), np.uint8) - ord("0"), bitorder="little").tobytes()
        if ax25.crc(data) == ax25.FCS_GOOD:
            frames.append(data[:-2])
    return frames


def _address(octets: bytes) -> tuple[bool, Address]:
    """The first bit of an address's 28, and the address."""
    bits = 0
    for octet in octets:
        bits = bits << 7 | int(f"{octet:08b}"[::-1], 2) & 0x7F
    return bool(bits >> 27), Address(bits >> 24 & 7, bits & 0xFFFFFF)


def acars_of(data: bytes, time_s: float, level_db: float) -> Block | None:
    """The ACARS block that a frame carries, its check passing."""
    if not data.startswith(ACARS) or data[-1] & 0x7F != DEL or check(data[len(ACARS):-1]):
        return None
    block = bytes(octet & 0x7F for octet in data[len(ACARS):-3])
    end = len(block) - 1
    if end < ACARS_HEADER or block[end] not in (ETX, ETB) or (end > ACARS_HEADER and block[ACARS_HEADER] != STX):
        return None
    shown = block[:end].decode("ascii")
    return Block(time_s, level_db, shown[0], shown[1:8], shown[8], shown[9:11], shown[11], shown[ACARS_HEADER + 1:],
                 block[end] == ETB)


# ---------------------------------------------------------------- The signal

def _taps() -> np.ndarray:
    """The filter that turns the transmitter's raised cosine into another,
    of ``KEPT_ROLL_OFF``, whose symbols do not touch either."""
    size = 1024
    symbols = np.abs(np.fft.fftfreq(size)) * STEP       # frequency, in symbol rates

    def cosine(roll_off: float) -> np.ndarray:
        place = np.clip((symbols - (1 - roll_off) / 2) / roll_off, 0, 1)
        return (1 + np.cos(np.pi * place)) / 2

    wanted = cosine(KEPT_ROLL_OFF)
    response = np.divide(wanted, cosine(ROLL_OFF), out=np.zeros(size), where=wanted > 0)
    reach = 6 * STEP
    taps = np.roll(np.fft.ifft(response).real, reach)[:2 * reach + 1]
    return (taps * np.kaiser(len(taps), 3.0)).astype(np.float32)


TAPS = _taps()
_REACH = len(TAPS) // 2
_CHANGES = np.exp(-1j * np.pi / 4 * UNIQUE_WORD[1:]).astype(np.complex64)
_PHASES = np.exp(-1j * np.pi / 4 * np.cumsum(UNIQUE_WORD))
_SPAN = (WORD - 1) * STEP               # samples, from the unique word's first symbol to its last
_MARGIN = STEP + _REACH + 2             # samples needed beyond the symbols read


@dataclass
class _Waiting:
    """A burst awaited: where its unique word's first symbol is, in samples,
    its carrier's offset, in radians a sample, and how many symbols it has,
    its length once its header was read."""

    start: float
    turn: float
    symbols: int = WORD + HEADER_SYMBOLS
    length: int = 0


class Receiver:
    """The frames heard on a channel at ``CHANNEL_RATE_HZ``, centred on its
    frequency."""

    def __init__(self) -> None:
        self._first = 0                 # the first sample kept, those lost included
        self._begin()

    def _begin(self) -> None:
        self._kept = np.zeros(0, np.complex64)
        self._sought = self._first + _MARGIN
        self._waiting: list[_Waiting] = []

    def restart(self, missing: int) -> None:
        """``missing`` samples were lost before the next ones: a burst under
        way is not read."""
        self._first += len(self._kept) + missing
        self._begin()

    def process(self, samples: np.ndarray) -> list[Frame]:
        """The frames that ``samples`` complete, continuing the previous
        ones; samples that are not numbers are taken as silence."""
        return [frame for start in range(0, len(samples), PIECE) for frame in self._take(samples[start:start + PIECE])]

    def _take(self, samples: np.ndarray) -> list[Frame]:
        samples = np.asarray(samples, np.complex64)
        self._kept = np.concatenate((self._kept, np.where(np.isfinite(samples), samples, np.complex64(0))))
        self._search()
        frames = self._read()
        first = min([self._sought, *(math.floor(each.start) for each in self._waiting)]) - _MARGIN
        if first > self._first:
            self._kept = self._kept[first - self._first:]
            self._first = first
        return frames

    def _part(self, first: int, last: int) -> np.ndarray:
        return self._kept[first - self._first:last - self._first]

    def _search(self) -> None:
        """Find the unique words that have come whole."""
        first, last = self._sought, self._first + len(self._kept) - _SPAN - _MARGIN
        if last <= first:
            return
        self._sought = last
        # Not filtered: the transmitter's raised cosine alone keeps the symbols apart.
        signal = self._part(first - STEP, last + STEP + _SPAN)
        changes = signal[STEP:] * np.conj(signal[:-STEP])
        # The samples a symbol apart next to each other, in a row of their own.
        count = len(changes) - _SPAN + STEP
        rows = np.concatenate((changes, np.zeros(-len(changes) % STEP, np.complex64))).reshape(-1, STEP).T.copy()
        totals = np.cumsum(np.abs(rows), axis=1, dtype=np.float64)
        sums = (np.lib.stride_tricks.sliding_window_view(rows, WORD - 1, axis=1) @ _CHANGES).T.ravel()[:count]
        along = np.abs(sums)
        strengths = totals[:, WORD - 2:].copy()
        strengths[:, 1:] -= totals[:, :1 - WORD]
        strengths = strengths.T.ravel()[:count]
        for place in (np.flatnonzero(along[STEP:-STEP] > APART_LEAST * strengths[STEP:-STEP]) + STEP).tolist():
            if int(np.argmax(along[place - STEP:place + STEP + 1])) == STEP and strengths[place] > 0:
                found = self._together(first - STEP + place, float(np.angle(sums[place])) / STEP)
                if found is not None:
                    self._waiting = [*self._waiting[1 - WAITING_MAX:], found]

    def _together(self, place: int, turn: float) -> _Waiting | None:
        """The unique word around ``place``, its symbols taken together with
        the carrier's offset out, if it is one."""
        signal = self._straight(place - STEP, place + _SPAN + STEP + 1, turn)
        windows = np.lib.stride_tricks.sliding_window_view(signal, _SPAN + 1)[:, ::STEP]
        along = np.abs(windows @ _PHASES) ** 2
        best = int(np.argmax(along))
        if not along[best] > TOGETHER_LEAST * WORD * float(np.sum(np.abs(windows[best]) ** 2)):
            return None
        apart = 0.0
        if 0 < best < 2 * STEP:
            before, at, after = np.sqrt(along[best - 1:best + 2]).tolist()
            apart = (before - after) / (2 * (before - 2 * at + after)) if before - 2 * at + after else 0.0
        # What is left of the offset: a straight line through the symbols' phases.
        symbols = windows[best] * _PHASES
        phases = np.angle(symbols * np.conj(np.sum(symbols)))
        places = np.arange(WORD) - (WORD - 1) / 2
        turn += float(places @ phases / (places @ places)) / STEP
        return _Waiting(place - STEP + best + apart, turn)

    def _straight(self, first: int, last: int, turn: float) -> np.ndarray:
        """The filtered signal from ``first`` to ``last``, its carrier's
        offset taken out, its phase that of the first."""
        part = self._part(first - _REACH, last + _REACH)
        # The turns by rows of 64 samples: a row's, times its first one's.
        rows = np.exp(-1j * turn * (64 * np.arange(-(-len(part) // 64)) - _REACH))
        turns = np.outer(rows, np.exp(-1j * turn * np.arange(64))).ravel()[:len(part)].astype(np.complex64)
        return np.convolve(part * turns, TAPS, "valid")

    def _read(self) -> list[Frame]:
        """Read the headers and the bursts that have come whole."""
        frames: list[Frame] = []
        latest = self._first + len(self._kept)
        going = []
        for burst in self._waiting:
            while burst.start + (burst.symbols + 1) * STEP + _MARGIN <= latest:
                if not burst.length:
                    length = length_of(self._bits(burst)[:HEADER_BITS])
                    if length is None:
                        break
                    burst.length = length
                    burst.symbols = WORD + -(-burst_bits(length) // 3)
                    continue
                read = self._frames(burst)
                frames += read
                if read:                # what looked like a unique word inside it was not one
                    end = burst.start + burst.symbols * STEP
                    self._waiting = [each for each in self._waiting if not burst.start < each.start < end]
                    going = [each for each in going if not burst.start < each.start < end]
                break
            else:
                going.append(burst)
        kept = {id(each) for each in self._waiting}
        self._waiting = [each for each in going if id(each) in kept]
        return frames

    def _bits(self, burst: _Waiting) -> np.ndarray:
        """The bits after a burst's unique word, unscrambled."""
        first = math.floor(burst.start)
        signal = self._straight(first - 1, first + burst.symbols * STEP + 3, burst.turn)
        places = burst.start - first + 1 + STEP * np.arange(burst.symbols)
        places += STEP * _late(signal, places)
        symbols = _between(signal, places)
        turned = np.angle(symbols) - _carrier(symbols)
        eighths = np.rint(turned / (np.pi / 4)).astype(np.int64)
        said = BITS_OF[np.diff(eighths[WORD - 1:]) % 8]
        bits = (said[:, None] >> np.array([2, 1, 0]) & 1).ravel()
        return bits ^ _SCRAMBLING[:len(bits)]

    def _frames(self, burst: _Waiting) -> list[Frame]:
        read = octets_of(self._bits(burst)[HEADER_BITS:], burst.length)
        if read is None:
            return []
        first = math.floor(burst.start)
        power = float(np.mean(np.abs(self._part(first, first + burst.symbols * STEP)) ** 2))
        time_s, level_db = burst.start / CHANNEL_RATE_HZ, 10 * math.log10(max(power, 1e-20))
        offset_hz = burst.turn * CHANNEL_RATE_HZ / (2 * math.pi)
        frames = []
        for octets in frames_of(read[0], burst.length):
            on_ground, destination = _address(octets[:4])
            response, source = _address(octets[4:8])
            data = octets[9:]
            frames.append(Frame(time_s, level_db, offset_hz, source, destination,
                                on_ground and source.kind == AIRCRAFT, response, octets[8], data, read[1],
                                acars_of(data, time_s, level_db)))
        return frames


def _late(signal: np.ndarray, places: np.ndarray) -> np.ndarray:
    """How late each symbol is, in symbols: a straight line through what the
    signal's strength tells over each ``TIMED`` of them, held by how well the
    unique word placed the first and by how far a clock may be off."""
    parts = len(places) // TIMED
    if not parts:
        return np.zeros(len(places))
    first = round(float(places[0]))
    some = signal[first:first + parts * TIMED * STEP].reshape(parts, TIMED, STEP)
    powers = np.sum(some.real ** 2 + some.imag ** 2, axis=1) @ np.exp(-2j * np.pi / STEP * np.arange(STEP))
    told = -np.angle(powers * np.exp(-2j * np.pi / STEP * (first - places[0]))) / (2 * np.pi)
    middles = TIMED * (np.arange(parts) + 0.5)
    # Least squares, the start and the clock's error each with its own likely size.
    rows = np.vstack((np.column_stack((np.ones(parts), middles)) / TIMING_ERROR,
                      [[1 / TIMING_ERROR, 0]], [[0, 1 / CLOCK_ERROR]]))
    start, drift = np.linalg.lstsq(rows, np.concatenate((told / TIMING_ERROR, [0, 0])), rcond=None)[0]
    return start + drift * np.arange(len(places))


def _between(signal: np.ndarray, places: np.ndarray) -> np.ndarray:
    """The signal at places between its samples, by the cubic through the
    four around each."""
    whole = np.clip(np.floor(places).astype(np.int64), 1, len(signal) - 3)
    part = places - whole
    return (-part * (part - 1) * (part - 2) / 6 * signal[whole - 1]
            + (part + 1) * (part - 1) * (part - 2) / 2 * signal[whole]
            - (part + 1) * part * (part - 2) / 2 * signal[whole + 1]
            + (part + 1) * part * (part - 1) / 6 * signal[whole + 2])


def _carrier(symbols: np.ndarray) -> np.ndarray:
    """The carrier's phase at each symbol, but for eighths of a turn: that
    of the symbols' eighth power, over the symbols around it."""
    eighth = symbols / np.maximum(np.abs(symbols), 1e-30)
    for _ in range(3):
        eighth = eighth * eighth
    reach = SMOOTHED // 2
    totals = np.cumsum(np.concatenate((np.zeros(reach + 1), eighth, np.zeros(reach))))
    return np.unwrap(np.angle(totals[2 * reach + 1:] - totals[:-2 * reach - 1])) / 8
