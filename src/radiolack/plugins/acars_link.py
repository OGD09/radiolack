"""Classic ACARS (docs/design/plugins.md, ACARS, the thirteenth plugin): a
channel's samples into the blocks that aircraft and ground stations send.

Written for Radiolack from WAVECOM's public description of ACARS: 2400 bits
a second as the audio of an AM carrier, minimum-shift keying between 1200
and 2400 Hz, a bit equal to the one before a whole period of 2400 Hz and one
that changes half a period of 1200 Hz; sixteen characters of ones, ``+*``,
two ``SYN``, ``SOH``, then the block; characters of seven bits, the lowest
first, and an odd parity bit. That the wave crosses zero between two bits
is a fact read in acarsdec's demodulator (GPL-2.0-only, nothing of it
copied); the check's polynomial, order and start one read in libacars's
crc.c (MIT, likewise).

``Receiver`` takes the samples by frames. A frame's strongest line within
``OFFSET_MAX_HZ`` is the carrier; the samples times the conjugate of the
carrier alone, through a filter around that line, give the audio, whatever
the carrier's offset, and leave out the noise in quadrature. A frame
without a line is silence, but while a block is being read.

The audio then goes through the filter matched to a bit, half a sine two
bits long around 1800 Hz, its negative frequencies left out. At the edge
that ends each bit, its output is the bit itself, plus or minus one, times
a phase that does not change: 1800 Hz turns by three quarters of a turn a
bit, and the keying by the fourth quarter. The five characters before the
block are sought at every sample, whatever that phase; it is then kept, and
the bits' timing alone follows the sender's clock, since a wave read late
turns by as much.

A block is returned only whole: its structure in place, every character's
parity and its check passing, or ``corrections`` wrong bits at most put
right, those that the parity and the check name together. Two wrong bits in
one character, which its parity does not tell, are never corrected."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import combinations, product

import numpy as np

from ..dsp import lowpass

BAUD = 2_400
CHANNEL_RATE_HZ = 12_000.0
CHANNEL_WIDTH_HZ = 10_000.0             # the audio's 3.6 kHz either side, and the carrier's offset
OFFSET_MAX_HZ = 1_500.0                 # a carrier's, sought
CENTRE_HZ = 1_800                       # of the two tones
BIT = round(CHANNEL_RATE_HZ / BAUD)     # samples

FRAME = 1_024
CARRIER_TAPS = lowpass(100.0, 170.0, CHANNEL_RATE_HZ, 50.0)
LINE = 25.0                             # a carrier's line above the median one, in power

SYNC_LEAST = 0.4                        # of the synchronisation's energy, along its bits
FOLLOWED = 2                            # characters between two corrections of the timing
FOLLOW = 0.3                            # of the timing's error, corrected at each

STX, ETX, ETB = 0x02, 0x83, 0x97        # with their parity
SYNC = (0xAB, 0x2A, 0x16, 0x16, 0x01)   # ``+``, ``*``, two ``SYN``, ``SOH``, likewise
HEADER = 12                             # characters: mode, registration, acknowledgement, label, block identifier
TEXT_MAX = 220
LENGTH_MAX = HEADER + 1 + TEXT_MAX + 3  # with ``STX``, ``ETX`` and the check
CORRECTIONS = 1                         # wrong bits put right in a block, at most: two let a false block through


@dataclass(frozen=True)
class Block:
    """A block: when its ``+*`` began, in seconds from the stream's start,
    its carrier's power in dBFS, its fields as sent, each character without
    its parity, whether another block follows it (``ETB``), and how many
    wrong bits were put right."""

    time_s: float
    level_db: float
    mode: str
    registration: str
    acknowledgement: str
    label: str
    block_id: str
    text: str
    more: bool
    corrected: int = 0


# ---------------------------------------------------------------- The check

def _crc_table() -> list[int]:
    table = []
    for value in range(256):
        for _ in range(8):
            value = value >> 1 ^ (0x8408 if value & 1 else 0)
        table.append(value)
    return table


_CRC = _crc_table()
_ODD = [bool(value.bit_count() & 1) for value in range(256)]


def check(data: bytes) -> int:
    """The check of ``data``: 0x1021, the lowest bit first, from zero. Over
    a block and the check it was sent with, zero."""
    value = 0
    for byte in data:
        value = value >> 8 ^ _CRC[(value ^ byte) & 0xFF]
    return value


def _syndromes() -> list[list[int]]:
    """What a wrong bit adds to the check, by its byte's distance from the
    last one, then by its place in it."""
    rows = [[check(bytes([1 << bit])) for bit in range(8)]]
    while len(rows) < LENGTH_MAX:
        rows.append([value >> 8 ^ _CRC[value & 0xFF] for value in rows[-1]])
    return rows


_SYNDROMES = _syndromes()


def corrected(data: bytes, corrections: int) -> tuple[bytes, int] | None:
    """``data``, a block from its mode to its check, with the wrong bits put
    right and how many they were; None where no ``corrections`` bits at most
    explain both the parities and the check, or where several do."""
    wrong = check(data)
    failing = [place for place, byte in enumerate(data[:-2]) if not _ODD[byte]]
    if not wrong and not failing:
        return data, 0
    last = len(data) - 1
    found = []
    # A wrong bit in each character whose parity fails, the others in the check, which has none.
    of_check = [(place, bit) for place in (last - 1, last) for bit in range(8)]
    for more in range(corrections - len(failing) + 1):
        for bits in product(range(8), repeat=len(failing)):
            errors = list(zip(failing, bits))
            left = wrong
            for place, bit in errors:
                left ^= _SYNDROMES[last - place][bit]
            for others in combinations(of_check, more):
                rest = left
                for place, bit in others:
                    rest ^= _SYNDROMES[last - place][bit]
                if not rest:
                    found.append([*errors, *others])
    if len(found) != 1:
        return None
    right = bytearray(data)
    for place, bit in found[0]:
        right[place] ^= 1 << bit
    return bytes(right), len(found[0])


def _near(byte: int, wanted: int, corrections: int) -> bool:
    return (byte ^ wanted).bit_count() <= corrections


# ---------------------------------------------------------------- The signal

_CARRIER_DELAY = (len(CARRIER_TAPS) - 1) // 2
_HOP = FRAME - len(CARRIER_TAPS) + 1
_CARRIER = np.fft.fft(CARRIER_TAPS, FRAME)
_REACH = round(OFFSET_MAX_HZ * FRAME / CHANNEL_RATE_HZ)


def _matched() -> np.ndarray:
    """Half a sine two bits long, without what lies as far below its centre
    as the audio's negative frequencies do."""
    half_sine = np.cos(np.pi * np.arange(1 - BIT, BIT) / (2 * BIT))
    taps = np.convolve(half_sine, lowpass(CENTRE_HZ, 1_000.0, CHANNEL_RATE_HZ, 40.0))
    return taps / math.sqrt(float(np.sum(taps ** 2)))


_BASEBAND = _matched()
_MATCHED_DELAY = (len(_BASEBAND) - 1) // 2
_MATCHED = _BASEBAND * np.exp(2j * np.pi * CENTRE_HZ / CHANNEL_RATE_HZ * np.arange(len(_BASEBAND)))
_TURN = 2 * math.pi * CENTRE_HZ / CHANNEL_RATE_HZ           # of the audio's centre, each sample
_TURNS = np.exp(-1j * _TURN * np.arange(20))                # three whole turns

_SYNC_SIGNS = np.array([1.0 if byte >> bit & 1 else -1.0 for byte in SYNC for bit in range(8)])
_SYNC_SPAN = (len(_SYNC_SIGNS) - 1) * BIT + 1
_SYNC_PATTERN = _SYNC_SIGNS * np.exp(1j * _TURN * BIT * np.arange(len(_SYNC_SIGNS)))
_STEP = BIT * 8 * FOLLOWED                                  # samples read between two corrections
_PLACES = BIT * np.arange(8 * FOLLOWED)
_KEEP = _SYNC_SPAN + _STEP + 4 * BIT                        # samples kept behind the latest


@dataclass
class _Reading:
    """A block being read: the edge that ends its synchronisation's first
    bit, the edge that ends the next bit to read, in samples, the phase that
    a one has at the first of them, the carrier's power and what came."""

    start: float
    next: float
    phase: float
    level: float
    characters: bytearray = field(default_factory=bytearray)
    failing: int = 0                    # parities, over the characters before the latest two


class Receiver:
    """The blocks heard on a channel at ``CHANNEL_RATE_HZ``, centred on its
    frequency."""

    def __init__(self, corrections: int = CORRECTIONS) -> None:
        self.corrections = corrections
        self.found = 0                  # synchronisations, for the measure
        self._count = 0                 # samples taken, those lost included
        self._begin()

    def _begin(self) -> None:
        self._waiting = np.zeros(0, np.complex64)
        self._tail = np.zeros(len(_MATCHED) - 1)
        self._bin: int | None = None    # the carrier's, in the latest frame
        self._level = 0.0
        self._soft = np.zeros(_KEEP, np.complex128)
        self._soft_first = self._count + _CARRIER_DELAY - _MATCHED_DELAY - _KEEP
        self._sought = self._soft_first + _KEEP + BIT
        self._readings: list[_Reading] = []

    def restart(self, missing: int) -> None:
        """``missing`` samples were lost before the next ones: a block under
        way cannot pass its check any more."""
        self._count += len(self._waiting) + missing
        self._begin()

    def process(self, samples: np.ndarray) -> list[Block]:
        """The blocks that ``samples`` complete, continuing the previous
        ones; samples that are not numbers are taken as silence."""
        samples = np.asarray(samples, np.complex64)
        waiting = np.concatenate((self._waiting, np.where(np.isfinite(samples), samples, np.complex64(0))))
        blocks: list[Block] = []
        start = 0
        while start + FRAME <= len(waiting):
            self._extend(self._audio(waiting[start:start + FRAME]))
            self._search()
            blocks += self._read()
            start += _HOP
        self._waiting = waiting[start:]
        self._count += start
        return blocks

    def _audio(self, frame: np.ndarray) -> np.ndarray | None:
        """The audio of a frame's middle, ``_HOP`` samples, or None without
        a carrier."""
        spectrum = np.fft.fft(frame)
        powers = np.abs(spectrum) ** 2
        near = np.concatenate((powers[-_REACH:], powers[:_REACH + 1]))
        strongest = int(np.argmax(near))
        if near[strongest] > LINE * float(np.median(powers)):
            self._bin = strongest - _REACH
        elif not self._readings:
            self._bin = None
        if self._bin is None:
            return None
        carrier = np.fft.ifft(spectrum * np.roll(_CARRIER, self._bin))[len(CARRIER_TAPS) - 1:]
        self._level = float(np.mean(np.abs(carrier) ** 2))
        # The filter delays the carrier's level, not its phase: turn it back by its delay.
        carrier *= np.exp(-2j * np.pi * self._bin * _CARRIER_DELAY / FRAME)
        return (frame[_CARRIER_DELAY:_CARRIER_DELAY + _HOP] * np.conj(carrier)).real

    def _extend(self, audio: np.ndarray | None) -> None:
        """Add the matched filter's output, at the audio's centre."""
        if audio is None:
            self._tail = np.zeros(len(self._tail))
            soft = np.zeros(_HOP, np.complex128)
        else:
            joined = np.concatenate((self._tail, audio))
            self._tail = joined[_HOP:]
            soft = np.convolve(joined, _MATCHED, "valid")
            first = self._soft_first + len(self._soft)
            soft *= np.resize(np.roll(_TURNS, -(first % len(_TURNS))), _HOP)
        joined = np.concatenate((self._soft, soft))
        self._soft_first += len(joined) - _KEEP - _HOP
        self._soft = joined[-(_KEEP + _HOP):]

    def _search(self) -> None:
        """Find the synchronisations that have come whole."""
        last = self._soft_first + len(self._soft) - _SYNC_SPAN - BIT        # the last start whose neighbours are known
        first, self._sought = max(self._sought, self._soft_first + BIT), last + 1
        if self._bin is None or first > last:
            return
        part = self._soft[first - BIT - self._soft_first:last + BIT + _SYNC_SPAN - self._soft_first]
        windows = np.lib.stride_tricks.sliding_window_view(part, _SYNC_SPAN)[:, ::BIT]
        sums = windows @ _SYNC_PATTERN
        along = np.abs(sums)
        energies = np.sum(np.abs(windows) ** 2, axis=1) * len(_SYNC_SIGNS)
        found = np.flatnonzero(along[BIT:-BIT] ** 2 > SYNC_LEAST * np.maximum(energies[BIT:-BIT], 1e-30)) + BIT
        for place in found.tolist():
            around = along[place - BIT:place + BIT + 1]
            if int(np.argmax(around)) != BIT:
                continue
            before, at, after = along[place - 1], along[place], along[place + 1]
            apart = float((before - after) / (2 * (before - 2 * at + after)))
            start = first - BIT + place
            self.found += 1
            self._readings.append(_Reading(start + apart, start + apart + len(_SYNC_SIGNS) * BIT,
                                           float(np.angle(sums[place])), self._level))

    def _read(self) -> list[Block]:
        """Go on with the blocks being read."""
        blocks, going = [], []
        latest = self._soft_first + len(self._soft) - 1
        for reading in self._readings:
            reading.level = max(reading.level, self._level)
            block, more = None, True
            while more and reading.next + _STEP <= latest:
                block, more = self._advance(reading)
            if block is not None:
                blocks.append(block)
            if more:
                going.append(reading)
        self._readings = going
        return blocks

    def _advance(self, reading: _Reading) -> tuple[Block | None, bool]:
        """Read ``FOLLOWED`` characters more: the block, if they complete
        it, and whether it goes on."""
        places = reading.next + _PLACES
        whole = np.floor(places).astype(np.int64)
        part = places - whole
        index = whole - self._soft_first
        soft = self._soft[index] * (1 - part) + self._soft[index + 1] * part
        soft = soft * np.exp(1j * (_TURN * (places - reading.start) - reading.phase))
        ones = soft.real > 0
        late = float(np.angle(np.sum(np.where(ones, soft, -soft)))) / _TURN
        reading.next += _STEP - FOLLOW * late
        for byte in np.packbits(ones, bitorder="little").tolist():
            reading.characters.append(byte)
            block, more = self._complete(reading)
            if not more:
                return block, False
        return None, True

    def _complete(self, reading: _Reading) -> tuple[Block | None, bool]:
        """The block, if the latest character is its check's second, and
        whether it may still go on."""
        characters, corrections = reading.characters, self.corrections
        end = len(characters) - 3
        if end < 0:
            return None, True
        last = characters[end]
        if end >= HEADER and (_near(last, ETX, corrections) or _near(last, ETB, corrections)):
            right = corrected(bytes(characters), corrections)
            if right is not None and _placed(right[0]):
                return self._block(reading, *right), False
        reading.failing += not _ODD[last]
        return None, reading.failing <= corrections and last not in (ETX, ETB) and len(characters) < LENGTH_MAX

    def _block(self, reading: _Reading, data: bytes, wrong: int) -> Block:
        shown = bytes(byte & 0x7F for byte in data[:-3]).decode("ascii")
        time_s = (reading.start - BIT) / CHANNEL_RATE_HZ
        level_db = 10 * math.log10(max(reading.level, 1e-20))
        return Block(time_s, level_db, shown[0], shown[1:8], shown[8], shown[9:11], shown[11], shown[HEADER + 1:],
                     data[-3] == ETB, wrong)


def _placed(data: bytes) -> bool:
    """Whether a block's ``STX`` and its end stand where they should."""
    return data[-3] in (ETX, ETB) and (len(data) == HEADER + 3 or data[HEADER] == STX)
