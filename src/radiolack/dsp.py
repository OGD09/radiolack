"""Signal processing building blocks: FIR filter design and FFT filtering.

Filters run by fast convolution (overlap-save): each segment of samples, with
the end of the previous one, goes through an FFT, is multiplied by the
filter's frequency response and comes back through a smaller inverse FFT,
which also shifts it in frequency and lowers its sample rate. NumPy computes
this far faster than a convolution sample by sample, and any filter length
costs about the same. The segments go straight from the samples into one
array, in double precision, whose transforms NumPy 2 computes faster than in
single precision; the output keeps single precision, as the input.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Sequence
from fractions import Fraction

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

_SEGMENT_FACTOR = 3     # FFT segments hold at least 3 times the filter's memory,
_PERIODS = 16           # and 16 times the samples that whole outputs take (down), fewer where those are many:
_LONG_SEGMENT = 16_384  # for them alone a segment is no longer than this, as longer transforms cost more a sample
# NumPy 2 transforms an array in place; NumPy 1 returns a new one.
_FFT_IN_PLACE = np.lib.NumpyVersion(np.__version__) >= "2.0.0"


def kaiser_beta(attenuation_db: float) -> float:
    """Kaiser window parameter for a stopband attenuation (Kaiser's formula)."""
    if attenuation_db > 50:
        return 0.1102 * (attenuation_db - 8.7)
    if attenuation_db >= 21:
        excess = attenuation_db - 21
        return 0.5842 * excess ** 0.4 + 0.07886 * excess
    return 0.0


def kaiser_length(attenuation_db: float, transition_hz: float, rate_hz: float) -> int:
    """Odd number of taps of a Kaiser-window filter with this transition band."""
    if not 0 < transition_hz < rate_hz / 2:
        raise ValueError(f"the transition band must be between 0 and {rate_hz / 2} Hz, not {transition_hz}")
    width = 2 * math.pi * transition_hz / rate_hz
    taps = math.ceil(max(attenuation_db - 7.95, 0.0) / (2.285 * width)) + 1
    return taps | 1             # odd: the delay is a whole number of samples


def lowpass(cutoff_hz: float, transition_hz: float, rate_hz: float,
            attenuation_db: float = 70.0) -> np.ndarray:
    """Linear-phase low-pass FIR filter with unit gain at 0 Hz: half gain at
    ``cutoff_hz``, full attenuation from ``cutoff_hz + transition_hz / 2``."""
    taps = kaiser_length(attenuation_db, transition_hz, rate_hz)
    t = np.arange(taps) - (taps - 1) / 2
    band = 2 * cutoff_hz / rate_hz
    h = band * np.sinc(band * t) * np.kaiser(taps, kaiser_beta(attenuation_db))
    return h / h.sum()


def shaped(response: Callable[[np.ndarray], np.ndarray], transition_hz: float, rate_hz: float,
           attenuation_db: float) -> np.ndarray:
    """Linear-phase FIR filter whose gain follows ``response``, a function of
    the frequency in Hz (0 to rate / 2): window method, where each step of
    the response spreads over ``transition_hz``."""
    taps = kaiser_length(attenuation_db, transition_hz, rate_hz)
    grid = 1 << max(14, (16 * taps).bit_length())
    gain = response(np.fft.rfftfreq(grid, 1 / rate_hz))
    ideal = np.fft.irfft(gain, grid)                    # zero phase: centred on sample 0
    return np.roll(ideal, taps // 2)[:taps] * np.kaiser(taps, kaiser_beta(attenuation_db))


def hann(size: int) -> np.ndarray:
    """Periodic Hann window of ``size`` samples, for FFTs."""
    return (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(size) / size)).astype(np.float32)


def _row_ffts(rows: np.ndarray) -> np.ndarray:
    """The FFT of each row of ``rows``, a complex128 array, in its place
    where NumPy can."""
    return np.fft.fft(rows, axis=1, out=rows) if _FFT_IN_PLACE else np.fft.fft(rows, axis=1)


class FftFilter:
    """FIR filter that runs on a stream of samples by overlap-save FFTs.

    ``process`` takes any number of samples and returns the filtered ones,
    ``up / down`` times as many: samples that do not make up a whole output
    sample wait for the next call. ``set_shift`` moves the signal down in
    frequency on the way, so that ``shift_hz`` comes out at 0 Hz; the taps
    filter the shifted signal. The output lags the input by the filter's
    delay, ``(len(taps) - 1) / 2`` input samples for a linear-phase filter.

    The filter's response must be negligible beyond the output's Nyquist
    frequency, which the output cannot hold. Like any mixer on sampled
    signals, the shift wraps around: a passband that reaches past the
    input's Nyquist frequency picks up the opposite edge of the input band.
    """

    def __init__(self, taps: np.ndarray, rate_hz: float, *, up: int = 1, down: int = 1) -> None:
        if not 1 <= up <= down:
            raise ValueError(f"cannot change the rate by {up}/{down}: only by 1 or less")
        common = math.gcd(up, down)
        self.up, self.down = up // common, down // common
        self.rate_hz = float(rate_hz)
        self.output_rate_hz = self.rate_hz * self.up / self.down
        self._shift_hz = 0.0
        self._bin_shift = 0
        self._fine_hz = 0.0     # what the whole-bin shift leaves, removed after the inverse FFT
        self._fine_phase = 0.0  # cycles
        self._turned = 0.0      # cycles that go on from the shift and the segments before the latest change
        self._start = 0         # input index of the buffer's first sample
        self._buffer = np.zeros(0, np.complex64)
        self._overlap = 0
        self._delay = 0.0       # the taps', in input samples
        self._turn: np.ndarray | None = None    # a direct transform's exponentials, when it first runs
        self.set_taps(taps)

    @property
    def shift_hz(self) -> float:
        return self._shift_hz

    @property
    def held(self) -> int:
        """The input samples that wait for the next call, too few for a whole output sample."""
        return len(self._buffer) - self._overlap

    def set_taps(self, taps: np.ndarray) -> None:
        """Change the filter, keeping the samples it remembers."""
        taps = np.asarray(taps, np.complex128)
        if taps.ndim != 1 or not len(taps):
            raise ValueError("a filter needs at least one tap")
        self._taps = taps
        self._segment(self.down * math.ceil((len(taps) - 1) / self.down), self.down)

    def _segment(self, overlap: int, q: int) -> None:
        """Take segments that remember ``overlap`` samples, their size a
        multiple of ``q``, both multiples of ``down``. A running filter's
        output goes on, its phase included."""
        reached = self._cycles() if self._reached else 0.0
        size = q
        while size < max(_SEGMENT_FACTOR * overlap, min(_PERIODS * q, _LONG_SEGMENT)):
            size *= 2
        # Keep the remembered samples: pad with silence before them, or drop the oldest.
        grow = overlap - self._overlap
        if grow > 0:
            self._buffer = np.concatenate((np.zeros(grow, np.complex64), self._buffer))
        elif grow < 0:
            self._buffer = self._buffer[-grow:]
        self._start -= grow
        self._overlap = overlap
        self._delay = (len(self._taps) - 1) / 2
        self._size = size
        self._outputs = size * self.up // self.down
        self._response = np.fft.fft(self._taps, size)
        self._plan()
        self._fine_phase = self._turned = 0.0
        if self._reached:
            self._turned = (reached - self._cycles()) % 1.0

    @property
    def _reached(self) -> int:
        """The input samples filtered so far: the next output sample's place."""
        return self._start + self._overlap

    def _cycles(self) -> float:
        """How far the shift has turned what comes out at 0 Hz by the next
        output sample: the fine part, removed after the taps, by their delay
        too."""
        whole = self._bin_shift * self._reached % self._size / self._size
        return whole + self._fine_phase + self._fine_hz * self._delay / self.rate_hz + self._turned

    def set_shift(self, shift_hz: float) -> None:
        """Bring ``shift_hz`` down to 0 Hz from now on. A running filter's
        output goes on in phase, whatever its frequency."""
        shift_hz = float(shift_hz)
        if shift_hz == self._shift_hz:
            return
        self._shift_hz = shift_hz
        before = self._bin_shift
        self._plan()
        if self._reached:
            # The whole-bin part counts from the first sample, before the taps, the fine part from here, after them.
            whole = (before - self._bin_shift) * (self._reached - self._delay) / self._size
            self._turned = (self._turned + self._fine_phase + whole) % 1.0
            self._fine_phase = 0.0

    def _plan(self) -> None:
        """Which input bins make the output bins, and with what gain."""
        n, m = self._size, self._outputs
        bin_hz = self.rate_hz / n
        self._bin_shift = round(self._shift_hz / bin_hz)
        self._fine_hz = self._shift_hz - self._bin_shift * bin_hz
        signed = np.arange(m)
        signed[(m + 1) // 2:] -= m                      # output bins in FFT order: 0, 1, ..., -1
        self._bins = (self._bin_shift + signed) % n     # the input bins they come from
        # Scaled so that the smaller inverse FFT gives the input's units.
        self._weights = self._response[signed % n] * (m / n)

    def silent_copy(self) -> FftFilter:
        """A copy of this filter, at the same point of the stream and with
        the same taps and shift, that remembers silence: what it filters
        from now on adds to this filter's output as its input adds to this
        filter's input, the filters being linear."""
        twin = copy.deepcopy(self)
        twin._buffer[:] = 0
        return twin

    def _usable(self, held: int) -> int:
        """The samples processed now, of ``held`` waiting: whole output
        samples' worth, beyond the filter's memory."""
        return (held - self._overlap) // self.down * self.down

    def process(self, samples: np.ndarray) -> np.ndarray:
        """Filter ``samples`` (complex), continuing the previous ones."""
        samples = np.asarray(samples, np.complex64)
        held = len(self._buffer)
        usable = self._usable(held + len(samples))      # samples processed now, the remembered ones first
        if usable <= 0:
            self._buffer = np.concatenate((self._buffer, samples))
            return np.zeros(0, np.complex64)
        output = self._output(self._spectra(samples, usable)[:, self._bins], None, usable)
        # What waits for the next call, copied: the caller may reuse its array.
        self._buffer = (samples[usable - held:].copy() if usable >= held
                        else np.concatenate((self._buffer[usable:], samples)))
        return output

    def _spectra(self, samples: np.ndarray, usable: int) -> np.ndarray:
        """The spectra of the segments of the remembered samples followed by
        ``samples`` that process ``usable`` of them: whole segments, one
        every hop, then a shorter one for what is left. Gathered straight
        into one array, in double precision, rather than joined first."""
        held = len(self._buffer)
        n, overlap = self._size, self._overlap
        hop = n - overlap
        full = usable // hop                            # whole segments; a shorter one may follow
        rest = usable - full * hop
        rows = full + (1 if rest else 0)
        # Not cleared, which costs a pass over it: every sample is written
        # below, as what an array starts with may be anything, NaN included,
        # which the FFT would spread to every bin.
        segments = np.empty((rows, n), np.complex128)
        # Segment r reads the stream from r * hop: those that start among the
        # remembered samples go on into the new ones. The zeros after a short
        # segment reach none of its valid outputs.
        inside = min(rows, -(-held // hop))
        for row in range(inside):
            start = row * hop
            length = n if row < full else overlap + rest
            kept = min(held - start, length)
            segments[row, :kept] = self._buffer[start:start + kept]
            segments[row, kept:length] = samples[:length - kept]
            segments[row, length:] = 0
        if full > inside:
            # A strided view: NumPy reads the segments in place, which is much faster.
            first = inside * hop - held
            segments[inside:full] = sliding_window_view(samples[first:], n)[:(full - inside) * hop:hop]
        if rest and full >= inside:
            start = full * hop - held
            segments[full, :overlap + rest] = samples[start:start + overlap + rest]
            segments[full, overlap + rest:] = 0
        return _row_ffts(segments)

    def process_sparse(self, count: int, indices: np.ndarray, values: np.ndarray) -> np.ndarray:
        """Filter ``count`` samples that are zero but at ``indices``, in
        increasing order, where they are ``values``, continuing the previous
        ones: what ``process`` gives for them, within rounding, computing
        only the segments that read a sample other than zero, and of each
        only the bins that the output takes, by a direct transform where the
        samples are few. For a few samples, such as the impulses that the
        noise blanker zeroes, it costs far less than ``process``."""
        held = len(self._buffer)
        n, overlap = self._size, self._overlap
        indices = np.asarray(indices, np.intp)
        values = np.asarray(values, np.complex64)
        usable = self._usable(held + count)
        remembered = np.flatnonzero(self._buffer)
        positions = np.concatenate((remembered, indices + held))
        numbers = np.concatenate((self._buffer[remembered], values))
        if usable <= 0:
            buffer = np.zeros(held + count, np.complex64)
            buffer[positions] = numbers
            self._buffer = buffer
            return np.zeros(0, np.complex64)
        hop = n - overlap
        full = usable // hop
        rows = full + (1 if usable > full * hop else 0)
        # Segment r reads samples r * hop to r * hop + n, the last no further
        # than usable + overlap; segments overlap by less than half (n is at
        # least three times overlap), so a sample lies in two at most. The
        # positions are in order: those remembered come first.
        read = positions[:np.searchsorted(positions, usable + overlap)]
        later = read // hop
        touched = np.unique(np.concatenate((later - 1, later)))
        touched = touched[(touched >= 0) & (touched < rows)]
        starts = touched * hop
        bounds = np.searchsorted(read, np.concatenate((starts, starts + n)))
        low, counts = bounds[:len(touched)], bounds[len(touched):] - bounds[:len(touched)]
        some = counts > 0
        touched, starts, low, counts = touched[some], starts[some], low[some], counts[some]
        firsts = np.cumsum(counts) - counts         # where each segment's samples start, gathered
        gathered = np.arange(int(counts.sum())) + np.repeat(low - firsts, counts)
        offsets = read[gathered] - np.repeat(starts, counts)
        picked = numbers[gathered].astype(np.complex128)
        if not len(touched):
            chosen = np.zeros((0, len(self._bins)), np.complex128)
        # A direct transform takes a product per sample and bin, an FFT a
        # few operations per bin of the segment: the cheaper one.
        elif 4 * len(gathered) * len(self._bins) <= len(touched) * n * n.bit_length():
            if self._turn is None or len(self._turn) != n:
                self._turn = np.exp(-2j * np.pi * np.arange(n) / n)    # once per segment size
            terms = picked[:, np.newaxis] * self._turn[np.outer(offsets, self._bins) % n]
            chosen = np.add.reduceat(terms, firsts, axis=0)
        else:
            dense = np.zeros((len(touched), n), np.complex128)
            dense[np.repeat(np.arange(len(touched)), counts), offsets] = picked
            chosen = _row_ffts(dense)[:, self._bins]
        output = self._output(chosen, touched, usable)
        rest = held + count - usable
        buffer = np.zeros(rest, np.complex64)
        kept = positions >= usable
        buffer[positions[kept] - usable] = numbers[kept]
        self._buffer = buffer
        return output

    def _output(self, chosen: np.ndarray, rows: np.ndarray | None, usable: int) -> np.ndarray:
        """The output of ``usable`` new samples from the bins ``chosen`` of
        their segments' spectra: of every segment, or of the segments
        ``rows`` only, the others' output being zero."""
        q, n, overlap = self.down, self._size, self._overlap
        hop = n - overlap
        full = usable // hop
        rest = usable - full * hop
        filtered = np.fft.ifft(chosen * self._weights, axis=1)
        # The whole-bin shift counts from each segment's first sample: carry its phase on.
        numbers = range(len(filtered)) if rows is None else rows.tolist()
        turns = [(self._bin_shift * (self._start + row * hop)) % n for row in numbers]
        turn = np.exp(-2j * np.pi * np.array(turns) / n) * np.exp(-2j * np.pi * self._turned)
        filtered *= turn[:, np.newaxis]
        first = overlap * self.up // q                  # outputs before it are wrapped around
        per_hop = hop * self.up // q
        if rows is None:
            output = filtered[:full, first:first + per_hop].reshape(-1)
            if rest:
                output = np.concatenate((output, filtered[-1, first:first + rest * self.up // q]))
        else:
            output = np.zeros(full * per_hop + rest * self.up // q, np.complex128)
            for row, values in zip(numbers, filtered):
                length = per_hop if row < full else rest * self.up // q
                output[row * per_hop:row * per_hop + length] = values[first:first + length]
        if self._fine_hz:
            cycles = self._fine_phase + np.arange(len(output)) * (self._fine_hz / self.output_rate_hz)
            output *= np.exp(-2j * np.pi * cycles)
            self._fine_phase = (self._fine_phase + len(output) * self._fine_hz / self.output_rate_hz) % 1.0
        self._start += usable
        return output.astype(np.complex64)


class FilterBank:
    """Several ``FftFilter`` that run on the same samples and share one
    transform of them, most of what each would cost alone: channels of one
    receiver's samples, each with its own taps, rate and shift. The filters
    take samples at one rate; ``set_shift`` still moves each, but
    ``process`` and ``set_taps`` are no longer theirs to call. Those of an
    earlier bank, which is then left, go on where they were
    (``together``), and new ones join them there.
    """

    def __init__(self, filters: Sequence[FftFilter]) -> None:
        if not filters:
            raise ValueError("a bank needs at least one filter")
        if any(each.rate_hz != filters[0].rate_hz for each in filters):
            raise ValueError("a bank's filters take samples at one rate")
        if not self.together(filters):
            raise ValueError("a bank's filters go on from one point of the samples")
        self.filters = tuple(filters)
        # Whole output samples for every filter in a segment, and in what it remembers.
        self._down = math.lcm(*(each.down for each in filters))
        overlap = self._down * math.ceil(max(len(each._taps) - 1 for each in filters) / self._down)
        running = [each for each in filters if self._runs(each)]
        if running:
            # The one that remembers the most: what another would put silence for, this one may need.
            longest = max(running, key=lambda each: each._overlap)
            start, remembered, buffer = longest._start, longest._overlap, longest._buffer
            for each in filters:
                if each not in running:
                    each._start, each._overlap, each._buffer = start, remembered, buffer
        for each in filters:
            each._segment(overlap, self._down)
        if running:
            self._remember(longest._buffer)

    @staticmethod
    def _runs(each: FftFilter) -> bool:
        return bool(each._reached or each.held)

    @staticmethod
    def together(filters: Sequence[FftFilter]) -> bool:
        """Whether those of ``filters`` that have taken samples are at one
        point of them, as those of one bank are."""
        return len({(each._reached, each.held) for each in filters if FilterBank._runs(each)}) <= 1

    def process(self, samples: np.ndarray) -> list[np.ndarray]:
        """What each filter gives for ``samples``, continuing the previous
        ones, as ``FftFilter.process`` does."""
        samples = np.asarray(samples, np.complex64)
        first = self.filters[0]
        held = len(first._buffer)
        usable = (held + len(samples) - first._overlap) // self._down * self._down
        if usable <= 0:
            self._remember(np.concatenate((first._buffer, samples)))
            return [np.zeros(0, np.complex64) for _ in self.filters]
        spectra = first._spectra(samples, usable)
        self._remember(samples[usable - held:].copy() if usable >= held
                       else np.concatenate((first._buffer[usable:], samples)))
        return [each._output(spectra[:, each._bins], None, usable) for each in self.filters]

    def _remember(self, buffer: np.ndarray) -> None:
        """The filters remember the same samples, one array for all."""
        for each in self.filters:
            each._buffer = buffer


def smooth_numbers(limit: int) -> list[int]:
    """Numbers up to ``limit`` with no prime factor above 7, in order: FFT
    sizes that NumPy computes quickly."""
    numbers = {1}
    for prime in (2, 3, 5, 7):
        for value in list(numbers):
            value *= prime
            while value <= limit:
                numbers.add(value)
                value *= prime
    return sorted(numbers)


def rate_ratio(rate_hz: float, target_hz: float, max_down: int = 1024) -> tuple[int, int]:
    """(up, down), with ``up <= down`` and ``down`` a smooth number up to
    ``max_down``, such that ``rate_hz * up / down`` comes closest to
    ``target_hz``: exactly for the usual receiver rates."""
    if not 0 < target_hz <= rate_hz:
        raise ValueError(f"cannot bring {rate_hz} Hz to {target_hz} Hz")
    best = (1, 1)
    best_error = math.inf
    for down in smooth_numbers(max_down):
        up = min(down, max(1, round(target_hz * down / rate_hz)))
        error = abs(rate_hz * up / down - target_hz)
        if error < best_error - 1e-9 * target_hz:
            best, best_error = (up, down), error
    up, down = best
    common = math.gcd(up, down)
    return up // common, down // common


def exact_ratio(rate_hz: float, target_hz: float, max_down: int) -> tuple[int, int] | None:
    """(up, down) in lowest terms, ``down`` up to ``max_down`` whatever its
    factors, such that ``rate_hz * up / down`` is ``target_hz``, to a
    float's rounding; None where there is none."""
    if not 0 < target_hz <= rate_hz:
        raise ValueError(f"cannot bring {rate_hz} Hz to {target_hz} Hz")
    ratio = Fraction(target_hz / rate_hz).limit_denominator(max_down)
    if abs(rate_hz * float(ratio) / target_hz - 1) > 1e-12:
        return None
    return ratio.numerator, ratio.denominator
