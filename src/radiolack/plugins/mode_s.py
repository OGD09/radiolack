"""Mode S frames, ADS-B's decoding core (docs/design/plugins.md, the spike):
found by their preamble in the magnitude of a receiver's samples, their
bits read from the position of their pulses, and accepted only where their
parity holds.

A frame opens with a preamble of four pulses of half a microsecond, at 0,
1, 3.5 and 4.5 us, quiet between them and until 8 us, where its 56 or 112
bits begin, a microsecond each: a pulse in a bit's first half for a one, in
its second half for a zero. Its first five bits are its downlink format
(DF); its last 24, its parity: the remainder of the bits before them,
followed by 24 zeros, divided by ICAO's generator polynomial (Annex 10,
volume IV), x^24 + x^23 + ... + x^12 + x^10 + x^3 + 1, over GF(2). Some
formats overlay an address or an interrogator's code on the parity; the
extended squitters, DF 17 and 18, and the acquisition squitters, DF 11,
which an aircraft sends unasked, do not.

``FrameFinder`` takes a receiver's samples, block after block, at 2 MS/s or
more, and returns the frames it accepts: where each starts, to a tenth of a
sample, and its bytes. NumPy does the work over every sample; Python
touches only the frames accepted. It works on the samples' magnitude and
its running sum, which integrates the magnitude over any span, whole
samples or not, in four steps:

1. Every sample is a possible start: windows of whole samples that hold
   the preamble's four pulses, wherever the start falls within its sample,
   must stand above the noise, the median of the latest magnitudes,
   16,384 of them at least, whatever the blocks' size, and two
   windows that stay quiet wherever it falls must stay near the noise, or
   far below the pulses.
2. Around each run of such starts, a start every tenth of a sample: the
   one whose samples best match what the preamble would put in them from
   that start (their correlation with it, its mean taken out and its
   energy made one) wins, if its pulses stand clearly above the noise and
   its quiet.
3. Its bits, in two passes. First, each bit's two halves, each sample
   counted for the time it spends in each, a one where the first holds
   more. At 2.4 MS/s a half bit spans 1.2 samples and shares its edge
   samples with its neighbours, whose pulses mislead that first reading.
   So, again: each bit's samples compared with what they would hold for a
   one and for a zero, its neighbours as the first pass read them and the
   frame's amplitude fitted to them, the noise's magnitude added; the
   closer wins.
4. Its parity: the remainder of the 112 or 56 bits, from tables of each
   byte's. A frame is accepted as an extended squitter or an acquisition
   squitter whose remainder is zero. With ``correct``, an extended
   squitter whose remainder is that of one bit is accepted too, that bit
   flipped, if the bit is among the frame's three closest decisions and
   the address it then carries was heard, without correction, in the last
   minute. Mode S's parity has no word of fewer than six bits over 112
   bits, so that a frame read with up to four errors is never
   corrected into another; it takes five.

What each step's geometry holds for each tenth of a sample, the samples a
bit touches and the time each spends in its halves and its neighbours',
is computed once, when the finder is made.

The last samples of a block, where a frame may start without ending, wait
for the next block; a frame found twice there is returned once.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

POLYNOMIAL = 0x1FFF409      # x^24 + x^23 + ... + x^12 + x^10 + x^3 + 1
PARITY_BITS = 24
LONG_BITS = 112
SHORT_BITS = 56
EXTENDED_SQUITTERS = (17, 18)
ALL_CALL_REPLY = 11         # the acquisition squitter's format, with no interrogator's code

MIN_RATE_HZ = 2_000_000.0   # two samples a bit
PULSE_US = 0.5              # a pulse, half a bit
PREAMBLE_PULSES_US = (0.0, 1.0, 3.5, 4.5)   # where the preamble's pulses start
DATA_US = 8.0               # where the bits start
BIT_US = 1.0
PHASES = 10                 # starts tried within a sample, a tenth of a sample apart
RUN_GAP = 3                 # starts this close make one run
CORRECTABLE = 3             # a corrected bit is among the frame's closest decisions
ADDRESS_S = 60.0            # how long an address heard without correction allows corrections
NOISE_SAMPLES = 16_384      # the noise is the median of this many latest magnitudes at least

# The limits, over the noise, the median of the magnitudes, or between the
# preamble's pulses and its quiet: coarse, the mean magnitude over windows
# of whole samples; fine, the mean of the samples weighted by the time each
# spends in the pulses, or in the quiet. A frame alone 12 dB above the
# noise passes them nearly always: in the spike's busy sky at 2.4 MS/s, the
# frames lost at that level are lost in their bits (docs/design/scoping.md,
# spike 11).
COARSE_PULSES = 1.7         # the pulses' windows over the noise, at least
COARSE_QUIET = 1.7          # the quiet windows over the noise, at most,
COARSE_CONTRAST = 3.0       # unless the pulses' windows stand this far above them
FINE_PULSES = 2.0           # the pulses' spans over the noise, at least
FINE_CONTRAST = 2.0         # the pulses' spans over the quiet's, at least


def _overlap(sample: np.ndarray, low: np.ndarray, high: np.ndarray) -> np.ndarray:
    """The time each sample, from ``sample`` to the next, spends between
    ``low`` and ``high``, in samples."""
    return np.clip(np.minimum(sample + 1, high) - np.maximum(sample, low), 0.0, None)


def _remainders(bits: int) -> list[int]:
    """The remainder of each bit of a frame of ``bits`` bits, the first
    sent first: x^(bits - 1 - i) modulo the generator."""
    powers = []
    value = 1
    for _ in range(bits):
        powers.append(value)
        value <<= 1
        if value >> PARITY_BITS:
            value ^= POLYNOMIAL
    return powers[::-1]


def _byte_tables(bits: int) -> np.ndarray:
    """For each byte of a frame of ``bits`` bits, the remainder of each of
    its 256 values."""
    values = np.arange(256)
    tables = np.zeros((bits // 8, 256), dtype=np.uint32)
    for index, remainder in enumerate(_remainders(bits)):
        byte, bit = divmod(index, 8)
        tables[byte, (values >> (7 - bit)) & 1 == 1] ^= remainder
    return tables


_TABLES = {LONG_BITS // 8: _byte_tables(LONG_BITS), SHORT_BITS // 8: _byte_tables(SHORT_BITS)}
_SINGLE_BITS = {remainder: bit for bit, remainder in enumerate(_remainders(LONG_BITS))}


def syndromes(rows: np.ndarray) -> np.ndarray:
    """The remainder of each row of bytes, a frame of 7 or 14 bytes with
    its parity: zero where the parity holds, what is overlaid on it, or
    what errors left, otherwise."""
    tables = _TABLES[rows.shape[1]]
    return np.bitwise_xor.reduce(tables[np.arange(rows.shape[1]), rows], axis=1)


def syndrome(data: bytes) -> int:
    """The remainder of one frame of 7 or 14 bytes, its parity included."""
    if len(data) not in _TABLES:
        raise ValueError(f"a Mode S frame has 7 or 14 bytes, not {len(data)}")
    return int(syndromes(np.frombuffer(data, dtype=np.uint8)[None, :])[0])


@dataclass(frozen=True)
class Frame:
    """A frame accepted: where it starts, in samples from the first that
    the finder took, to a tenth of a sample; its bytes, with its parity;
    whether one of its bits was corrected; its pulses' amplitude, the
    noise taken out, in the samples' units (1 for full scale)."""

    start: float
    data: bytes
    corrected: bool = False
    amplitude: float = field(default=0.0, compare=False)

    @property
    def downlink_format(self) -> int:
        return self.data[0] >> 3

    @property
    def address(self) -> int:
        """The aircraft's address, in the three bytes after the format's."""
        return int.from_bytes(self.data[1:4], "big")


@dataclass
class Activity:
    """What a finder did: the samples it searched, the starts that the
    coarse step kept, the runs of them it placed, the frames whose bits it
    read, and those it accepted, corrected ones included."""

    samples: int = 0
    starts: int = 0
    runs: int = 0
    read: int = 0
    frames: int = 0
    corrected: int = 0


class FrameFinder:
    """Finds the frames in a receiver's samples, taken block after block:
    ``process`` returns those that a block completes. With ``correct``, it
    corrects one bit of an extended squitter, within the limits that the
    module's docstring gives."""

    def __init__(self, rate_hz: float, correct: bool = False) -> None:
        if not (math.isfinite(rate_hz) and rate_hz >= MIN_RATE_HZ):
            raise ValueError(f"Mode S needs {MIN_RATE_HZ / 1e6:g} MS/s or more, not {rate_hz!r} S/s")
        self.rate_hz = float(rate_hz)
        self.correct = correct
        per_us = self.rate_hz / 1e6
        self._half = PULSE_US * per_us          # half a bit, in samples
        pulses = [start * per_us for start in PREAMBLE_PULSES_US]
        data = DATA_US * per_us
        # Coarse: the whole samples that hold each pulse wherever the
        # start falls within its sample, and two runs of samples that no
        # pulse reaches, between the second and third pulses and after the
        # fourth.
        self._pulse_windows = [(math.floor(at), math.ceil(at + self._half + 1)) for at in pulses]
        self._quiet_windows = [(self._pulse_windows[1][1], self._pulse_windows[2][0]),
                               (self._pulse_windows[3][1], math.floor(data))]
        # Placement: for each start tried within the first sample, the time
        # each sample of the preamble spends in its pulses and in its quiet;
        # the pattern the pulses make there, its mean taken out and its
        # energy made one; and the weights that average each.
        phases = (np.arange(PHASES) / PHASES)[:, None]
        self._window = np.arange(math.ceil(data) + 1)
        in_pulses = sum(_overlap(self._window, phases + at, phases + at + self._half) for at in pulses)
        in_preamble = _overlap(self._window, phases, phases + data)
        in_quiet = in_preamble - in_pulses
        share = in_pulses.sum(axis=1, keepdims=True) / in_preamble.sum(axis=1, keepdims=True)
        pattern = in_pulses - share * in_preamble
        self._pattern = (pattern / np.linalg.norm(pattern, axis=1, keepdims=True)).T
        self._pulse_weights = in_pulses / in_pulses.sum(axis=1, keepdims=True)
        self._quiet_weights = in_quiet / in_quiet.sum(axis=1, keepdims=True)
        # The bits: for each start tried, the samples that each bit
        # touches, from the start's sample, and the time each spends in the
        # bit's halves and in its neighbours' halves beside it.
        starts = phases + data + np.arange(LONG_BITS) * (BIT_US * per_us)
        self._bit_index = np.floor(starts).astype(np.intp)[..., None] + np.arange(math.ceil(2 * self._half) + 1)
        self._bit_shares = np.stack([
            _overlap(self._bit_index, (starts + low * self._half)[..., None], (starts + high * self._half)[..., None])
            for low, high in ((-1, 0), (0, 1), (1, 2), (2, 3))]).astype(np.float32)
        frame = (DATA_US + LONG_BITS * BIT_US) * per_us
        self._keep = math.ceil(frame) + 3       # a long frame and the last start's phases wait
        self._duplicate = frame                 # the same bytes closer than this: the same frame
        self._address_samples = ADDRESS_S * self.rate_hz
        self._tail = np.zeros(0, dtype=np.float32)
        self._latest = np.zeros(0, dtype=np.float32)    # the magnitudes before the block, for the noise
        self._first = 0                         # the tail's first sample, from the first taken
        self._recent: list[Frame] = []
        self._addresses: dict[int, float] = {}  # heard without correction: the latest frame's start
        self.activity = Activity()

    def process(self, samples: np.ndarray) -> list[Frame]:
        """Search the next block of complex samples, and return the frames
        it completes, in the order they start."""
        magnitude = np.abs(np.asarray(samples)).astype(np.float32, copy=False)
        if magnitude.ndim != 1:
            raise ValueError("the samples come as one row")
        finite = np.isfinite(magnitude)
        if not finite.all():
            # A sample that is not a number would poison the noise, the
            # sums and the next block's tail: it counts as silence.
            magnitude = np.where(finite, magnitude, np.float32(0.0))
        self.activity.samples += magnitude.size
        latest = np.concatenate((self._latest, magnitude))[-max(NOISE_SAMPLES, magnitude.size):]
        self._latest = latest[-NOISE_SAMPLES:].copy()
        buffer = np.concatenate((self._tail, magnitude)) if self._tail.size else magnitude
        last = buffer.size - self._keep         # the starts searched now; the others wait for more
        if last <= 0:
            self._tail = buffer.copy()
            return []
        noise = max(float(np.median(latest[::max(1, latest.size // 4096)])), float(np.finfo(np.float32).tiny))
        frames = self._search(buffer, last, noise)
        self._tail = buffer[last:].copy()
        self._first += last
        self._recent = [frame for frame in self._recent if frame.start > self._first - self._duplicate]
        self._addresses = {address: start for address, start in self._addresses.items()
                           if start > self._first - self._address_samples}
        return frames

    def _search(self, buffer: np.ndarray, last: int, noise: float) -> list[Frame]:
        total = np.empty(buffer.size + 1)       # total[i]: the magnitudes before sample i
        total[0] = 0.0
        np.cumsum(buffer, dtype=np.float64, out=total[1:])
        starts = self._coarse(total, last, noise)
        self.activity.starts += starts.size
        if not starts.size:
            return []
        positions, phases = self._place(buffer, starts, last, noise)
        self.activity.read += positions.size
        if not positions.size:
            return []
        rows, margins, amplitudes = self._bits(buffer, positions, phases, noise)
        frames = self._accept(rows, margins, positions + phases / PHASES, amplitudes)
        self.activity.frames += len(frames)
        self.activity.corrected += sum(frame.corrected for frame in frames)
        return frames

    def _coarse(self, total: np.ndarray, last: int, noise: float) -> np.ndarray:
        """The starts, among the first ``last`` samples, whose windows hold
        a preamble."""
        sums: dict[int, np.ndarray] = {}
        for low, high in self._pulse_windows:
            if high - low not in sums:
                sums[high - low] = total[high - low:] - total[:low - high]
        (low, high), *others = self._pulse_windows
        pulses = sums[high - low][low:low + last].copy()
        for low, high in others:
            pulses += sums[high - low][low:low + last]
        pulse_count = sum(high - low for low, high in self._pulse_windows)
        quiet_count = sum(high - low for low, high in self._quiet_windows)
        starts = np.flatnonzero(pulses >= COARSE_PULSES * pulse_count * noise)
        pulses = pulses[starts]
        quiet = sum(total[starts + high] - total[starts + low] for low, high in self._quiet_windows)
        kept = ((quiet <= COARSE_QUIET * quiet_count * noise)
                | (pulses * quiet_count >= COARSE_CONTRAST * pulse_count * quiet))
        return starts[kept]

    def _place(self, buffer: np.ndarray, starts: np.ndarray, last: int,
               noise: float) -> tuple[np.ndarray, np.ndarray]:
        """The start of each run of ``starts`` that stands out enough: its
        sample, and the tenth of a sample after it."""
        breaks = np.flatnonzero(np.diff(starts) > RUN_GAP) + 1
        low = np.maximum(starts[np.concatenate(([0], breaks))] - 1, 0)
        high = np.minimum(starts[np.concatenate((breaks - 1, [starts.size - 1]))] + 1, last - 1)
        lengths = high - low + 1
        run = np.repeat(np.arange(low.size), lengths)
        positions = np.repeat(low, lengths) + np.arange(run.size) - np.repeat(np.cumsum(lengths) - lengths, lengths)
        self.activity.runs += low.size
        preambles = buffer[positions[:, None] + self._window]
        # A sum that overflows is no preamble: never the highest of its run.
        match = np.nan_to_num((preambles @ self._pattern).ravel(), nan=-np.inf)
        # Each run's entries follow one another: its best is the first
        # that reaches its highest.
        peaks = np.maximum.reduceat(match, (np.cumsum(lengths) - lengths) * PHASES)
        reached = np.flatnonzero(match == np.repeat(peaks, lengths * PHASES))
        best = reached[np.concatenate(([True], np.diff(run[reached // PHASES]) != 0))]
        at, phase = best // PHASES, best % PHASES
        pulse = np.einsum("ij,ij->i", preambles[at], self._pulse_weights[phase])
        quiet = np.einsum("ij,ij->i", preambles[at], self._quiet_weights[phase])
        kept = (pulse >= FINE_PULSES * noise) & (pulse >= FINE_CONTRAST * quiet)
        return positions[at[kept]], phase[kept]

    def _bits(self, buffer: np.ndarray, positions: np.ndarray, phases: np.ndarray,
              noise: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The 112 bits of the frames starting at ``positions`` and
        ``phases``, packed in bytes, for each bit how much closer its
        samples stood to its value than to the other's, and each frame's
        amplitude as fitted to its samples."""
        magnitude = buffer[positions[:, None, None] + self._bit_index[phases]]
        before, first, second, after = self._bit_shares[:, phases]
        ones = ((first - second) * magnitude).sum(axis=-1) > 0
        # A format below 16, its first bit a zero, takes 56 bits: those
        # after them are another frame's or the noise's.
        inside = (np.arange(ones.shape[1]) < np.where(ones[:, :1], LONG_BITS, SHORT_BITS)).astype(np.float32)
        # The neighbours' halves beside each bit: the previous bit's second
        # half carries a pulse for a zero, the next bit's first half for a
        # one; the preamble's quiet and the frame's end, none.
        pulse_before = np.zeros(ones.shape, dtype=np.float32)
        pulse_before[:, 1:] = ~ones[:, :-1]
        pulse_after = np.zeros(ones.shape, dtype=np.float32)
        pulse_after[:, :-1] = ones[:, 1:] * inside[:, 1:]
        neighbours = before * pulse_before[..., None] + after * pulse_after[..., None]
        if_one = neighbours + first
        if_zero = neighbours + second
        noise_floor = np.float32(math.pi / 4 * noise ** 2 / math.log(2))     # the noise's mean magnitude, squared
        read = np.where(ones[..., None], if_one, if_zero)
        signal = np.sqrt(np.maximum(magnitude * magnitude - noise_floor, 0.0))
        weighed = read * inside[..., None]     # the amplitude from the frame's own bits
        amplitude = (np.einsum("ijk,ijk->i", signal, weighed)
                     / np.maximum(np.einsum("ijk,ijk->i", weighed, read), 1e-12))[:, None, None]
        miss_one = ((magnitude - np.sqrt(np.square(amplitude * if_one) + noise_floor)) ** 2).sum(axis=-1)
        miss_zero = ((magnitude - np.sqrt(np.square(amplitude * if_zero) + noise_floor)) ** 2).sum(axis=-1)
        return np.packbits(miss_one < miss_zero, axis=1), np.abs(miss_one - miss_zero), amplitude[:, 0, 0]

    def _accept(self, rows: np.ndarray, margins: np.ndarray, begin: np.ndarray,
                amplitudes: np.ndarray) -> list[Frame]:
        """The frames whose parity holds, then those corrected, without
        those already returned."""
        formats = rows[:, 0] >> 3
        remainders = syndromes(rows)
        squitter = (formats == EXTENDED_SQUITTERS[0]) | (formats == EXTENDED_SQUITTERS[1])
        exact = ((squitter & (remainders == 0))
                 | ((formats == ALL_CALL_REPLY) & (syndromes(rows[:, :SHORT_BITS // 8]) == 0)))
        frames: list[Frame] = []
        for at in np.flatnonzero(exact):
            size = LONG_BITS // 8 if squitter[at] else SHORT_BITS // 8
            self._add(frames, Frame(self._first + float(begin[at]), rows[at, :size].tobytes(),
                                    amplitude=float(amplitudes[at])))
        for at in np.flatnonzero(~exact) if self.correct else ():
            bit = _SINGLE_BITS.get(int(remainders[at]))
            if bit is None or np.count_nonzero(margins[at] < margins[at, bit]) >= CORRECTABLE:
                continue
            row = rows[at].copy()
            row[bit // 8] ^= 0x80 >> bit % 8
            frame = Frame(self._first + float(begin[at]), row.tobytes(), corrected=True,
                          amplitude=float(amplitudes[at]))
            heard = self._addresses.get(frame.address)
            if (frame.downlink_format in EXTENDED_SQUITTERS and heard is not None
                    and heard > frame.start - self._address_samples):
                self._add(frames, frame)
        frames.sort(key=lambda frame: frame.start)
        return frames

    def _add(self, frames: list[Frame], frame: Frame) -> None:
        if any(old.data == frame.data and abs(old.start - frame.start) < self._duplicate for old in self._recent):
            return
        self._recent.append(frame)
        frames.append(frame)
        if not frame.corrected:
            self._addresses[frame.address] = frame.start
