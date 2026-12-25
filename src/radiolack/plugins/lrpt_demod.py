"""LRPT's OQPSK demodulator (docs/design/plugins.md, Meteor-M's decoding),
ported from meteor_demod, MIT, by dbdexter-dev, at its commit
bf8f6eb14b1abd952c7ec46b4a9b6e64d4d4d885 of 2021-06-03
(https://github.com/dbdexter-dev/meteor_demod): its root-raised-cosine
filter, interpolated by five (dsp/filter.c), its automatic gain
(dsp/agc.c), its Costas loop on hard decisions (dsp/pll.c), its
Mueller and Muller symbol clock on the Q branch, half a symbol after the
I branch's sample (dsp/timing.c, demod.c's ``demod_oqpsk``), with their
constants (demod.h). Its notice::

    Copyright (c) 2021 dbdexter-dev

    Permission is hereby granted, free of charge, to any person obtaining
    a copy of this software and associated documentation files (the
    "Software"), to deal in the Software without restriction, including
    without limitation the rights to use, copy, modify, merge, publish,
    distribute, sublicense, and/or sell copies of the Software, and to
    permit persons to whom the Software is furnished to do so, subject to
    the following conditions:

    The above copyright notice and this permission notice shall be
    included in all copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
    EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
    MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
    IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY
    CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT,
    TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE
    SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

What differs from meteor_demod, so that NumPy runs it: a recording is
cut into chunks of ``CHUNK_S``, each with ``WARMUP_S`` before it and
``SPLICE_S`` after it, and the loops run on every chunk at once, half
a symbol of each at each step (``run_chunks``, ``demodulate``); each
chunk's gain starts at its own level and its carrier at the line that its
samples to the fourth power show (``coarse_offsets``), where meteor_demod
sweeps from zero, a chunk being too short for the sweep, the zeros that
stand for samples lost left out of both (``heard``); the clock's error is
held within ``TIMING_LIMIT``, which no signal reaches, so that a chunk
whose gain starts far off, as one of a few samples and then silence,
never runs ahead of the others or behind them; the sine and cosine are
NumPy's rather than its fixed-point ones; the interpolated filter's
outputs are computed for a block of samples at once, read from the
recording as the loops reach them, a few chunks' at a time, and the
symbols turned into soft bits every ``SYMBOLS`` of them, so that the
memory taken stays far below the recording's own; and the chunks'
symbols are joined where they overlap (``Splicer``), each chunk's
ambiguity, a shift of a bit and the signs of I and Q, taken from the
one before, so that the whole recording comes out as one stream of soft
bits, I then Q, in its first chunk's reference. What remains of the
ambiguity is the link's (radiolack/plugins/lrpt.py).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

# demod.h
ROLL_OFF = 0.6
RRC_ORDER = 32
INTERPOLATION = 5
SYMBOL_BANDWIDTH = 0.00005
PLL_BANDWIDTH = 1.0
# dsp/agc.c
TARGET_MAGNITUDE = 190.0
BIAS_POLE = 0.001
GAIN_POLE = 0.0001
# dsp/pll.c
ERROR_POLE = 0.001
LOCK_BELOW = 85.0
UNLOCK_ABOVE = 105.0
SWEEP = 0.000001
DAMPING = 1 / math.sqrt(2)
# dsp/timing.c
FREQUENCY_DEVIATION_EXPONENT = 12

MAX_OFFSET_HZ = 6_000.0         # the carrier sought within this of the channel's centre
CHUNK_S = 1.0
WARMUP_S = 0.25
SPLICE_S = 0.03
COARSE_S = 0.2                  # the samples to the fourth power's FFT, per chunk
COARSE_SIZE = 1 << 16
BLOCK = 2048                    # samples filtered at once
ROWS = 16                       # chunks whose Fourier transforms are held at once
SYMBOLS = 2048                  # symbols of each chunk between two calls of ``progress``, about 3 s for 256 chunks
SOFT_SCALE = 64.0 / TARGET_MAGNITUDE   # a symbol at the target's magnitude as 64 in int8
SHIFTS = (0, -1, 1, -2, 2, -3, 3, -4, 4)     # bits, the nearest first: alike in silence, they add none
TIMING_LIMIT = 5 * TARGET_MAGNITUDE     # a chunk's clock drifts by 1,200 samples at most, less than SPLICE_S
LINE_SAMPLES = 4096             # 27 ms at 150 kS/s: noise alone shows 11 dB at most, a signal at 4 dB of C/N 18
LOCK_DB = 14.0                  # the line over the spectrum's median that tells a signal locked


def rrc_coefficient(stage: int, taps: int, oversampling: float, alpha: float) -> float:
    """dsp/filter.c's ``rrc_coeff``: the root-raised-cosine's coefficient
    of a stage, under its Blackman window, scaled by 2/5; the point where
    its formula divides by zero taken at its limit."""
    norm = 2.0 / 5.0
    order = (taps - 1) // 2
    if stage == order:
        return norm * (1 - alpha + 4 * alpha / math.pi)
    t = abs(order - stage) / oversampling
    window = 0.42 - 0.5 * math.cos(2 * math.pi * stage / (taps - 1)) + 0.08 * math.cos(4 * math.pi * stage / (taps - 1))
    denominator = math.pi * t * (1 - (4 * alpha * t) ** 2)
    if abs(1 - (4 * alpha * t) ** 2) < 1e-9:
        value = alpha / math.sqrt(2) * ((1 + 2 / math.pi) * math.sin(math.pi / (4 * alpha))
                                        + (1 - 2 / math.pi) * math.cos(math.pi / (4 * alpha)))
        return value * window * norm
    numerator = math.sin(math.pi * t * (1 - alpha)) + 4 * alpha * t * math.cos(math.pi * t * (1 + alpha))
    return numerator * window / denominator * norm


def rrc_phases(rate_hz: float, symbol_rate: float) -> np.ndarray:
    """``filter_init_rrc``'s coefficients, one row per interpolated
    phase, each row's taps oldest sample first, as ``filter_get`` takes
    them: phase p's row is the prototype's taps t x 5 + 4 - p."""
    taps = 2 * RRC_ORDER + 1
    oversampling = rate_hz / symbol_rate
    rows = np.empty((INTERPOLATION, taps))
    for phase in range(INTERPOLATION):
        row = INTERPOLATION - 1 - phase
        rows[phase] = [rrc_coefficient(t * INTERPOLATION + row, taps * INTERPOLATION,
                                       oversampling * INTERPOLATION, ROLL_OFF) for t in range(taps)]
    return rows


def filtered(samples: np.ndarray, rows: np.ndarray) -> np.ndarray:
    """Every phase's filter output at every sample of each chunk:
    ``samples`` (chunks, n), the result (chunks, phases, n), the samples
    before the first taken as zeros, as the filter's memory starts."""
    taps, count = rows.shape[1], samples.shape[1]
    size = 1 << math.ceil(math.log2(count + taps))
    responses = np.fft.fft(rows[:, ::-1], size, axis=1)
    out = np.empty((len(samples), len(rows), count), np.complex64)
    for first in range(0, len(samples), ROWS):
        spectrum = np.fft.fft(samples[first:first + ROWS], size, axis=1)
        out[first:first + ROWS] = np.fft.ifft(spectrum[:, None, :] * responses[None, :, :], axis=2)[:, :, :count]
    return out


def coarse_offsets(chunks: np.ndarray, rate_hz: float) -> np.ndarray:
    """Each chunk's carrier in hertz from the line of its samples to the
    fourth power, OQPSK's 4 fc, placed by a parabola, within
    ``MAX_OFFSET_HZ``."""
    count = min(chunks.shape[1], round(COARSE_S * rate_hz))
    part = chunks[:, :count].astype(np.complex128)
    if count == 0:
        return np.zeros(len(chunks))
    power = np.abs(part) ** 2
    scale = np.mean(power, axis=1, keepdims=True)
    scale[scale == 0] = 1.0
    fourth = (part ** 4) / scale ** 2 * np.hanning(count)[None, :]
    spectrum = np.abs(np.fft.fft(fourth, COARSE_SIZE, axis=1)) ** 2
    frequencies = np.fft.fftfreq(COARSE_SIZE, 1 / rate_hz) / 4
    allowed = np.abs(frequencies) <= MAX_OFFSET_HZ
    spectrum[:, ~allowed] = 0
    peak = np.argmax(spectrum, axis=1)
    rows = np.arange(len(chunks))
    left = spectrum[rows, (peak - 1) % COARSE_SIZE]
    centre = spectrum[rows, peak]
    right = spectrum[rows, (peak + 1) % COARSE_SIZE]
    curvature = left - 2 * centre + right
    with np.errstate(divide="ignore", invalid="ignore"):
        delta = np.where(curvature < 0, 0.5 * (left - right) / curvature, 0.0)
    step = rate_hz / COARSE_SIZE / 4
    return frequencies[peak] + np.clip(delta, -0.5, 0.5) * step


def heard(chunks: np.ndarray, count: int) -> np.ndarray:
    """The first ``count`` samples of each chunk but its zeros, which stand
    for samples lost, then zeros where it holds fewer."""
    start = chunks[:, :count].copy()
    for row in np.flatnonzero((start == 0).any(axis=1)):
        samples = chunks[row][chunks[row] != 0][:count]
        start[row] = 0
        start[row, :len(samples)] = samples
    return start


def line_db(samples: np.ndarray, rate_hz: float) -> float:
    """The line that the first ``LINE_SAMPLES`` to the fourth power show
    within ``MAX_OFFSET_HZ``, over its spectrum's median, in dB."""
    part = np.asarray(samples[:LINE_SAMPLES], np.complex128)
    power = float(np.mean(np.abs(part) ** 2)) if len(part) else 0.0
    if power <= 0:
        return 0.0
    fourth = part ** 4 / power ** 2 * np.hanning(len(part))
    spectrum = np.abs(np.fft.fft(fourth, 1 << 14)) ** 2
    frequencies = np.fft.fftfreq(1 << 14, 1 / rate_hz) / 4
    spectrum = spectrum[np.abs(frequencies) <= MAX_OFFSET_HZ]
    median = float(np.median(spectrum))
    return 0.0 if median <= 0 else round(10 * math.log10(float(spectrum.max()) / median), 1)


def _alpha_beta(damping: float, bandwidth: float) -> tuple[float, float]:
    denominator = 1 + 2 * damping * bandwidth + bandwidth * bandwidth
    return 4 * damping * bandwidth / denominator, 4 * bandwidth * bandwidth / denominator


def _read(samples: np.ndarray, starts: np.ndarray, first: int, last: int) -> np.ndarray:
    """The samples ``first`` to ``last`` of each chunk, which begins at
    ``starts`` in the recording, zeros where it holds none."""
    out = np.zeros((len(starts), last - first), np.complex64)
    for row, start in enumerate(starts):
        low, high = max(0, start + first), min(len(samples), start + last)
        if high > low:
            out[row, low - start - first:high - start - first] = samples[low:high]
    return out


@dataclass
class Chunks:
    """Each chunk's soft bits, I then Q, as ``bits_of`` gives them, and
    how many of its symbols come before its core and before its core's
    end, by the sample, with its interpolated phase in fifths, where each
    Q was taken."""

    bits: np.ndarray                # (chunks, 2 x symbols) int8
    before: np.ndarray              # (chunks,)
    within: np.ndarray              # (chunks,)
    locked: np.ndarray              # (chunks,) the share of symbols with the carrier locked


class _Gathered:
    """The loops' symbols as they come, a symbol of every chunk at once,
    into ``Chunks``, every ``SYMBOLS`` of them."""

    def __init__(self, cores: np.ndarray, core_ends: np.ndarray, most: int) -> None:
        self._cores, self._ends = cores[:, None], core_ends[:, None]
        self._bits = np.empty((len(cores), 2 * most), np.int8)
        self._before = np.zeros(len(cores), np.int64)
        self._within = np.zeros(len(cores), np.int64)
        self._symbols = np.empty((len(cores), SYMBOLS), np.complex64)   # I and Q, about TARGET_MAGNITUDE
        self._positions = np.empty((len(cores), SYMBOLS))               # in samples of the recording
        self._held = 0
        self.count = 0

    def add(self, inphase: np.ndarray, quad: np.ndarray, positions: np.ndarray) -> bool:
        """Take a symbol of each chunk, about ``TARGET_MAGNITUDE``; whether
        those held became bits."""
        self._symbols[:, self._held] = inphase + 1j * quad
        self._positions[:, self._held] = positions
        self._held += 1
        self.count += 1
        if self._held < SYMBOLS:
            return False
        self._turn()
        return True

    def _turn(self) -> None:
        symbols, positions = self._symbols[:, :self._held], self._positions[:, :self._held]
        self._bits[:, 2 * (self.count - self._held):2 * self.count] = bits_of(symbols)
        self._before += np.count_nonzero(positions < self._cores, axis=1)
        self._within += np.count_nonzero(positions < self._ends, axis=1)
        self._held = 0

    def chunks(self, locked: np.ndarray) -> Chunks:
        self._turn()
        return Chunks(self._bits[:, :2 * self.count], self._before, self._within, locked / max(self.count, 1))


def run_chunks(samples: np.ndarray, starts: np.ndarray, warmup: int, core: int, extra: int, rate_hz: float,
               symbol_rate: float, progress: Callable[[float], None] | None = None) -> Chunks:
    """meteor_demod's ``demod_oqpsk`` on every chunk at once, a half
    symbol of every chunk at each step rather than a sample: the timing's
    phase advances by the interpolated steps up to its next slot, the
    intersample taking I and the sample Q from the filter's phase of that
    step, then the clock's and the carrier's updates, as the loop over
    the samples and their five phases would, every chunk's slot the same
    at each step. ``starts`` gives each chunk's first sample in the
    recording, ``samples``, zeros standing beyond it: ``warmup`` of them,
    then its ``core``, then ``extra``; the gain and the carrier start from
    the samples after the warm-up, which may hold none. ``progress`` is
    told the share done every ``SYMBOLS``, and may raise to stop."""
    n_chunks, length = len(starts), warmup + core + extra
    rows = rrc_phases(rate_hz, symbol_rate)
    taps = rows.shape[1]
    pll_bandwidth = 2 * math.pi * PLL_BANDWIDTH / symbol_rate        # OQPSK: multiplier 1
    pll_alpha, pll_beta = _alpha_beta(DAMPING, pll_bandwidth)
    timing_alpha, timing_beta = _alpha_beta(1.0, SYMBOL_BANDWIDTH / INTERPOLATION)
    centre = 2 * math.pi * symbol_rate / (rate_hz * INTERPOLATION)
    deviation = centre / (1 << FREQUENCY_DEVIATION_EXPONENT)
    # The carrier's increment is per half symbol, as each of pll_mix_i and pll_mix_q advances it.
    limit = MAX_OFFSET_HZ * 2 * math.pi / (2 * symbol_rate)

    frequency, level = np.zeros(n_chunks), np.zeros(n_chunks, np.float32)
    for few in range(0, n_chunks, ROWS):
        some = slice(few, few + ROWS)
        started = heard(_read(samples, starts[some], warmup, length), max(BLOCK, round(COARSE_S * rate_hz)))
        frequency[some] = coarse_offsets(started, rate_hz) * 2 * math.pi / (2 * symbol_rate)
        first = filtered(started[:, :BLOCK], rows)
        if first.shape[2] > taps:
            level[some] = np.sqrt(np.mean(np.abs(first[:, 0, taps:]) ** 2, axis=1))
    phase = np.zeros(n_chunks)
    error = np.full(n_chunks, 1000.0)
    locked = np.zeros(n_chunks, bool)
    updown = np.ones(n_chunks)
    bias = np.zeros(n_chunks, np.complex128)
    clock = np.zeros(n_chunks)
    clock_frequency = np.full(n_chunks, centre)
    previous_q = np.zeros(n_chunks)
    inphase = np.zeros(n_chunks)
    # The interpolated step that each chunk is at: 5 n + i, sample n's phase i; the first step of a
    # sample comes once the sample is in the filter.
    step = np.full(n_chunks, -1, np.int64)
    gain = np.where(level > 0, TARGET_MAGNITUDE / np.maximum(level, 1e-30), 1.0)

    most = math.ceil(length / (rate_hz / symbol_rate) * (1 + 1e-3)) + 16
    begins = starts.astype(np.float64)
    core_ends = np.minimum(starts + warmup + core, len(samples)).astype(np.float64)
    gathered = _Gathered((starts + warmup).astype(np.float64), core_ends, most)
    locked_count = np.zeros(n_chunks, np.int64)
    every = np.arange(n_chunks)
    window_start = 0
    window = filtered(_read(samples, starts, 0, min(length, BLOCK)), rows)
    while gathered.count < most:
        for slot in (1, 2):
            threshold = slot * math.pi
            needed = np.maximum(1.0, np.ceil((threshold - clock) / clock_frequency))
            clock = clock + needed * clock_frequency
            step = step + needed.astype(np.int64)
            sample = step // INTERPOLATION
            if sample.max() >= length:
                return gathered.chunks(locked_count)
            if sample.max() >= window_start + window.shape[2]:
                window_start = int(sample.min())
                low = max(0, window_start - taps + 1)
                high = min(length, max(window_start + BLOCK, int(sample.max()) + BLOCK // 2))
                window = filtered(_read(samples, starts, low, high), rows)[:, :, window_start - low:]
            value = window[every, step % INTERPOLATION, sample - window_start].astype(np.complex128)
            # agc_apply
            bias = bias * (1 - BIAS_POLE) + BIAS_POLE * value
            value = (value - bias) * gain
            gain = np.maximum(0.0, gain + GAIN_POLE * (TARGET_MAGNITUDE - np.abs(value)))
            # pll_mix_i or pll_mix_q
            cosine, sine = np.cos(phase), np.sin(phase)
            phase = phase + frequency
            phase = np.where(phase >= 2 * math.pi, phase - 2 * math.pi, phase)
            if slot == 1:
                inphase = value.real * cosine + value.imag * sine
                continue
            quad = value.imag * cosine - value.real * sine
            # retime
            timing_error = np.clip(_sign(previous_q) * quad - _sign(quad) * previous_q, -TIMING_LIMIT, TIMING_LIMIT)
            previous_q = quad
            clock = clock - (2 * math.pi + timing_alpha * timing_error)
            clock_frequency = centre + np.clip(clock_frequency - centre - timing_beta * timing_error,
                                               -deviation, deviation)
            # pll_update_estimate
            carrier_error = _tanh_table(inphase) * quad - _tanh_table(quad) * inphase
            phase = np.fmod(phase + pll_alpha * carrier_error, 2 * math.pi)
            frequency = frequency + pll_beta * carrier_error
            error = error * (1 - ERROR_POLE) + np.abs(carrier_error) * ERROR_POLE
            locked = np.where(error < LOCK_BELOW, True, np.where(error > UNLOCK_ABOVE, False, locked))
            frequency = np.where(locked, frequency, frequency + SWEEP * updown)
            updown = np.where(frequency >= limit, -1.0, np.where(frequency <= -limit, 1.0, updown))
            frequency = np.clip(frequency, -limit, limit)
            locked_count += locked
            if gathered.add(inphase, quad, begins + (step + 1) / INTERPOLATION) and progress is not None:
                progress(min(1.0, gathered.count / most))
    return gathered.chunks(locked_count)


def _sign(values: np.ndarray) -> np.ndarray:
    """utils.h's ``sgn``: -1 below zero, 1 otherwise."""
    return np.where(values < 0, -1.0, 1.0)


def _tanh_table(values: np.ndarray) -> np.ndarray:
    """dsp/pll.c's ``lut_tanh``: tanh of the value truncated towards zero,
    1 above 15 and -1 below -16."""
    return np.tanh(np.clip(np.trunc(values), -16.0, 16.0))


def bits_of(symbols: np.ndarray) -> np.ndarray:
    """Each row's symbols into soft bits, I then Q, as int8 at
    ``SOFT_SCALE``."""
    pairs = np.stack((symbols.real, symbols.imag), axis=-1).reshape(len(symbols), -1)
    return np.clip(np.rint(pairs * SOFT_SCALE), -127, 127).astype(np.int8)


def _patterned(bits: np.ndarray, pattern: int, first: int) -> np.ndarray:
    """``bits`` whose index in their stream starts at ``first``, the even
    ones' sign flipped when pattern's bit 0 is set and the odd ones' when
    its bit 1 is."""
    signs = np.ones(2, np.int16)
    if pattern & 1:
        signs[0] = -1
    if pattern & 2:
        signs[1] = -1
    index = (first + np.arange(len(bits))) % 2
    return (bits.astype(np.int16) * signs[index]).astype(np.int8)


TAIL_BITS = 2000                # the bits past a chunk's core that the next one is joined on


class Splicer:
    """The chunks' soft bits as one stream: each chunk's bits of its core,
    ``begin`` to ``stop``, the next chunk joined where its bits, shifted by a few
    of them and their signs chosen, agree best with the bits that the one
    before gave past its core; the joins whose agreement was poor
    counted."""

    def __init__(self) -> None:
        self.tail: np.ndarray | None = None
        self.poor = 0

    def add(self, bits: np.ndarray, begin: int, stop: int) -> np.ndarray:
        if self.tail is None:
            start, pattern = begin, 0
        else:
            start, pattern, agreement = _join(self.tail, bits, begin)
            if agreement < 0.8:
                self.poor += 1
        piece = _patterned(bits[start:stop], pattern, start) if stop > start else np.zeros(0, np.int8)
        tail_end = min(len(bits), max(stop, start) + TAIL_BITS)
        tail_start = max(stop, start)
        self.tail = _patterned(bits[tail_start:tail_end], pattern, tail_start) \
            if tail_end - tail_start >= 64 else None
        return piece


def _join(tail: np.ndarray, bits: np.ndarray, nominal: int) -> tuple[int, int, float]:
    """Where in ``bits`` the stream goes on after ``tail``, the bits that
    the chunk before gave past its core: the shift around ``nominal`` and
    the signs that agree best, and the agreement's share."""
    best = (nominal, 0, -1.0)
    hard_tail = np.where(tail < 0, -1, 1)
    for shift in SHIFTS:
        start = nominal + shift
        if start < 0 or start + len(tail) > len(bits):
            continue
        piece = np.where(bits[start:start + len(tail)] < 0, -1, 1)
        for pattern in range(4):
            signs = np.ones(2, np.int64)
            if pattern & 1:
                signs[0] = -1
            if pattern & 2:
                signs[1] = -1
            agreement = float(np.mean(hard_tail * piece * signs[(start + np.arange(len(tail))) % 2]))
            if agreement > best[2]:
                best = (start, pattern, agreement)
    return best


@dataclass
class Demodulated:
    """A recording's soft bits, I then Q, in int8; the chunks' share of
    symbols with the carrier locked; the joins that agreed poorly."""

    bits: np.ndarray
    locked: float
    poor_joins: int


def demodulate(samples: np.ndarray, rate_hz: float, symbol_rate: float, chunk_s: float | None = None,
               warmup_s: float | None = None, batch: int = 256,
               progress: Callable[[float], None] | None = None) -> Demodulated:
    """A recording's samples at ``rate_hz``, its channel centred, into
    soft bits: chunks of ``chunk_s``, ``CHUNK_S`` by default, each with
    ``warmup_s``, ``WARMUP_S``, before it, run ``batch`` at a time;
    ``progress`` told the share done every few seconds, which may raise to
    stop. ``samples`` may be a file's, read as they are needed."""
    core = max(1, round((CHUNK_S if chunk_s is None else chunk_s) * rate_hz))
    warmup = round((WARMUP_S if warmup_s is None else warmup_s) * rate_hz)
    extra = round(SPLICE_S * rate_hz)
    total = len(samples)
    if total == 0:
        return Demodulated(np.zeros(0, np.int8), 0.0, 0)
    count = math.ceil(total / core)
    tell = progress or (lambda share: None)
    splicer = Splicer()
    bits = bytearray()              # grown in place: the pieces joined at the end would take twice their size
    shares = []
    for first in range(0, count, batch):
        last = min(count, first + batch)
        result = run_chunks(samples, np.arange(first, last) * core - warmup, warmup, core, extra, rate_hz, symbol_rate,
                            lambda share: tell((first + (last - first) * share) / count))
        for row in range(last - first):
            bits += splicer.add(result.bits[row], 2 * int(result.before[row]), 2 * int(result.within[row])).tobytes()
        shares.append(result.locked)
        tell(last / count)
    return Demodulated(np.frombuffer(bits, np.int8), float(np.mean(np.concatenate(shares))), splicer.poor)
