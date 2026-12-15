"""AIS's link layer (docs/design/plugins.md, AIS's decoding): the channel
of the span that holds AIS 1 and AIS 2 into each AIS channel at 48 kS/s,
``gmsk``'s data bits into frames, and the frames that pass their checks.

Written from Recommendation ITU-R M.1371-6, Annex 2: a frame starts with
a training sequence of alternating bits and the HDLC flag, 01111110
(A2-3.2.2.3 and A2-3.2.2.4), its data and FCS stuffed with a zero after
five ones up to the end flag (A2-3.2.2.1), the data in whole bytes, each
sent least significant bit first (A2-3.3.7), the FCS ISO/IEC 13239's
CRC-16 preset to ones over the data alone (A2-3.2.2.6), AX.25's, which
``ax25.fcs`` computes; and Annex 8's
messages, whose type and length a frame must agree on (``LENGTHS``).

Each of ``gmsk``'s phases and methods gives a stream of bits searched
alone: the last ``TRAINING_CHECKED`` bits of the training sequence and
the flag found by a sliding window, the frame read from there in Python,
up to five slots' bits; a frame found by several phases or methods
returned once (``SAME_FRAME_S``). Each frame's level is the mean power of
its AIS channel's samples over its data, in dB from full scale
(``_Power``).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .. import dsp
from . import ax25, gmsk

CHANNELS_HZ = {"A": -25_000.0, "B": 25_000.0}  # AIS 1 and AIS 2 from the channel's centre
CHANNEL_RATE_HZ = 144_000.0     # the span's channel, holding both
CHANNEL_WIDTH_HZ = 80_000.0
CUTOFF_HZ = 8_500.0             # each AIS channel's filter: half gain here
TRANSITION_HZ = 5_000.0
ATTENUATION_DB = 70.0
TRAINING_CHECKED = 6            # the training sequence's bits that must precede the flag
FLAG = (0, 1, 1, 1, 1, 1, 1, 0)
MAX_FRAME_BITS = 1_400          # five slots' data and FCS, stuffed (Table 21)
MIN_FRAME_BITS = 40 + 16        # the shortest message's data, and the FCS
KEPT_BITS = MAX_FRAME_BITS + TRAINING_CHECKED + 16
SAME_FRAME_S = 0.001            # a frame whose data starts within this of a found one is that one

# Each message type's data lengths in bits, whole bytes (Annex 8): a set, or the bounds of a variable length.
LENGTHS: dict[int, frozenset[int] | tuple[int, int]] = {
    1: frozenset({168}), 2: frozenset({168}), 3: frozenset({168}), 4: frozenset({168}),
    5: frozenset({424}), 6: (88, 1008), 7: (72, 168), 8: (56, 1008), 9: frozenset({168}),
    10: frozenset({72}), 11: frozenset({168}), 12: (72, 1008), 13: (72, 168), 14: (40, 1008),
    15: (88, 160), 16: frozenset({96, 144}), 17: (80, 816), 18: frozenset({168}), 19: frozenset({312}),
    20: (72, 160), 21: (272, 360), 22: frozenset({168}), 23: frozenset({160}), 24: frozenset({160, 168}),
    25: (40, 168), 26: (64, 1064), 27: frozenset({96}),
}


def length_agrees(data: bytes) -> bool:
    """Whether ``data``'s length is one that its message type takes."""
    if not data:
        return False
    lengths = LENGTHS.get(data[0] >> 2)
    bits = 8 * len(data)
    if lengths is None:
        return False
    if isinstance(lengths, tuple):
        low, high = lengths
        return low <= bits <= high + 7
    return any(bits == each + (-each % 8) for each in lengths)


@dataclass(frozen=True)
class Frame:
    """A frame that passed its checks: its data, its AIS channel, its
    time in seconds from the stream's start (its start flag's end), the
    method and phase that read it first, and its level in dBFS, None
    where its samples are no longer kept."""

    data: bytes
    channel: str
    time_s: float
    method: str
    phase: int
    level_dbfs: float | None = None

    @property
    def kind(self) -> int:
        return self.data[0] >> 2


def _patterns() -> tuple[int, int]:
    """The training sequence's last bits and the flag, as the sliding
    window's numbers, for both ways the sequence may end."""
    values = []
    for first in (0, 1):
        bits = [(first + index) % 2 for index in range(TRAINING_CHECKED)] + list(FLAG)
        values.append(int("".join(map(str, bits)), 2))
    return values[0], values[1]


_PATTERNS = _patterns()
_WINDOW = TRAINING_CHECKED + len(FLAG)
_WEIGHTS = 1 << np.arange(_WINDOW - 1, -1, -1)


_SIX = np.ones(6, np.int16)
_FIVE = np.ones(5, np.int16)


def read_frame(bits: np.ndarray) -> bytes | None | bool:
    """The data of the frame whose data begins at ``bits[0]``, once
    unstuffed, its FCS and length checked; None when it fails, False when
    ``bits`` end before the frame could. A frame's data and FCS never hold
    six ones in a row: the first six are the end flag's, a zero after
    them, and a zero after five ones is stuffed."""
    bits = bits[:MAX_FRAME_BITS + 1]
    if len(bits) < len(_SIX):
        return False
    runs = np.convolve(bits, _SIX, mode="valid")
    six = np.flatnonzero(runs == 6)
    if not len(six):
        return False if len(bits) <= MAX_FRAME_BITS else None
    end = int(six[0])
    if end + 6 >= len(bits):
        return False
    if bits[end + 6] != 0 or end < 1 or bits[end - 1] != 0:
        return None                                 # an abort, or no flag
    region = bits[:end - 1]
    if len(region) < MIN_FRAME_BITS:
        return None
    # The zeros that follow five ones were stuffed.
    fives = np.flatnonzero(np.convolve(region, _FIVE, mode="valid")[:-1] == 5) + 5
    kept = np.delete(region, fives[region[fives] == 0])
    return _checked(kept)


def _checked(bits: np.ndarray) -> bytes | None:
    if len(bits) < 24 or len(bits) % 8:
        return None
    raw = np.packbits(bits.reshape(-1, 8), axis=1, bitorder="little").reshape(-1).tobytes()
    data = raw[:-2]
    if ax25.fcs(data) != raw[-2:] or not length_agrees(data):
        return None
    return data


class _Streams:
    """One AIS channel's streams of bits, a row each, the latest
    ``KEPT_BITS`` kept, and the flags found whose frame waits for its
    end, by row and bit index."""

    def __init__(self, rows: int) -> None:
        self.bits = np.zeros((rows, 0), np.uint8)
        self.first = 0                  # the bit index of the columns' first
        self.searched = 0               # bit index up to which flags were sought
        self.waiting: list[tuple[int, int]] = []

    def add(self, new: np.ndarray) -> None:
        self.bits = np.concatenate((self.bits, new), axis=1)
        drop = self.bits.shape[1] - max(KEPT_BITS, new.shape[1]) - _WINDOW
        if drop > 0:
            self.bits = self.bits[:, drop:]
            self.first += drop
        self.waiting += self._starts()

    def _starts(self) -> list[tuple[int, int]]:
        """Where a newly found flag's frame data begins: (row, bit index)."""
        local = max(self.searched - self.first - _WINDOW + 1, 0)
        segment = self.bits[:, local:]
        self.searched = self.first + self.bits.shape[1]
        if segment.shape[1] < _WINDOW:
            return []
        # Six ones in a row first, cheaply, then the whole window where they lie.
        ones = np.cumsum(np.concatenate((np.zeros((segment.shape[0], 1), np.int32), segment), axis=1), axis=1)
        count = segment.shape[1] - _WINDOW + 1
        # The flag's six ones lie at the window's bits TRAINING_CHECKED + 1 to TRAINING_CHECKED + 6.
        flag_ones = (ones[:, TRAINING_CHECKED + 7:TRAINING_CHECKED + 7 + count]
                     - ones[:, TRAINING_CHECKED + 1:TRAINING_CHECKED + 1 + count])
        rows, columns = np.nonzero(flag_ones == 6)
        values = segment[rows[:, None], columns[:, None] + np.arange(_WINDOW)].astype(np.int64) @ _WEIGHTS
        kept = np.isin(values, _PATTERNS)
        starts = self.first + local + columns[kept] + _WINDOW
        return list(zip(rows[kept].tolist(), starts.tolist()))


class _Power:
    """An AIS channel's power, each bit's mean over its samples, for the
    bits that its streams keep: bit ``first + i``'s at ``values[i]``,
    bit ``b`` covering the channel's samples from ``b`` times
    ``gmsk.SAMPLES_PER_BIT``, as the demodulator's bits do."""

    def __init__(self) -> None:
        self.first = 0
        self.values = np.zeros(0)
        self._rest = np.zeros(0, np.complex128)    # the samples of a bit not yet whole

    def add(self, samples: np.ndarray) -> None:
        joined = np.concatenate((self._rest, samples))
        whole = len(joined) // gmsk.SAMPLES_PER_BIT * gmsk.SAMPLES_PER_BIT
        power = np.abs(joined[:whole]) ** 2
        self.values = np.concatenate((self.values, power.reshape(-1, gmsk.SAMPLES_PER_BIT).mean(axis=1)))
        self._rest = joined[whole:]

    def keep(self, first: int) -> None:
        """Let go of the bits before ``first``."""
        drop = min(first - self.first, len(self.values))
        if drop > 0:
            self.values = self.values[drop:]
            self.first += drop

    def level_dbfs(self, start: int, bits: int) -> float | None:
        """The mean power of the ``bits`` from bit ``start``, in dBFS, to a
        tenth; None where none of them is kept or there is no power."""
        part = self.values[max(start - self.first, 0):max(start - self.first + bits, 0)]
        mean = float(part.mean()) if part.size else 0.0
        return round(10 * math.log10(mean), 1) if mean > 0 else None


class Receiver:
    """The span's channel at ``rate_hz``, centred between AIS 1 and AIS 2,
    into the frames that pass their checks, block after block."""

    def __init__(self, rate_hz: float = CHANNEL_RATE_HZ, methods: Sequence[str] = gmsk.METHODS) -> None:
        if not rate_holds(rate_hz):
            raise ValueError(f"cannot bring {rate_hz} Hz to {gmsk.RATE_HZ} Hz exactly")
        up, down = dsp.rate_ratio(rate_hz, gmsk.RATE_HZ)
        taps = dsp.lowpass(CUTOFF_HZ, TRANSITION_HZ, rate_hz, ATTENUATION_DB)
        self.filters = {}
        for channel, shift_hz in CHANNELS_HZ.items():
            each = dsp.FftFilter(taps, rate_hz, up=up, down=down)
            each.set_shift(shift_hz)
            self.filters[channel] = each
        self.delay_s = (len(taps) - 1) / 2 / rate_hz
        self.demodulators = {channel: gmsk.Demodulator(methods) for channel in CHANNELS_HZ}
        self.methods = self.demodulators["A"].methods
        self.rows = self.demodulators["A"].streams
        self.streams = {channel: _Streams(len(self.rows)) for channel in CHANNELS_HZ}
        self.powers = {channel: _Power() for channel in CHANNELS_HZ}
        self._recent: list[Frame] = []
        self.candidates = 0             # flags whose frame was read, for the measure

    def process(self, samples: np.ndarray) -> list[Frame]:
        frames: list[Frame] = []
        for channel, each in self.filters.items():
            streams = self.streams[channel]
            narrow = each.process(samples)
            self.powers[channel].add(narrow)
            streams.add(self.demodulators[channel].process(narrow))
            self.powers[channel].keep(streams.first)
            frames += self._read(streams, channel)
        return frames

    def _read(self, streams: _Streams, channel: str) -> list[Frame]:
        frames = []
        still = []
        now_s = (streams.first + streams.bits.shape[1]) * gmsk.SAMPLES_PER_BIT / gmsk.RATE_HZ
        self._recent = [each for each in self._recent if each.time_s > now_s - 1.0]
        for row, start in streams.waiting:
            local = start - streams.first
            method, phase = self.rows[row]
            # The time of the frame's first data bit, at this phase, back through the filter's delay.
            time_s = (start * gmsk.SAMPLES_PER_BIT + phase) / gmsk.RATE_HZ - self.delay_s
            if local < 0 or self._found(channel, time_s):
                continue
            data = read_frame(streams.bits[row, local:])
            if data is False:
                still.append((row, start))
                continue
            self.candidates += 1
            if data is None:
                continue
            frame = Frame(data, channel, time_s, method, phase,
                          self.powers[channel].level_dbfs(start, 8 * len(data)))
            self._recent.append(frame)
            frames.append(frame)
        streams.waiting = still
        return frames

    def _found(self, channel: str, time_s: float) -> bool:
        """Whether a frame on ``channel`` starting within ``SAME_FRAME_S``
        of ``time_s`` was returned already, by another phase or method."""
        return any(each.channel == channel and abs(each.time_s - time_s) <= SAME_FRAME_S for each in self._recent)


def rate_holds(rate_hz: float) -> bool:
    """Whether ``rate_hz`` brings each AIS channel to 48 kS/s exactly."""
    up, down = dsp.rate_ratio(rate_hz, gmsk.RATE_HZ)
    return math.isclose(rate_hz * up / down, gmsk.RATE_HZ)
