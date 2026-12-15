"""GMSK at 9,600 bit/s, AIS's modulation (docs/design/plugins.md, AIS's
decoding): one AIS channel's samples at 48 kS/s, five a bit, into the
data bits that each of the five sampling phases decides, by an FM
discriminator, by a coherent demodulation, or both, for ``ais_link`` to
find the frames in.

Recommendation ITU-R M.1371-6, Annex 2, gives the signal: NRZI, a zero
changing the level (A2-2.6), Gaussian-filtered (BT 0.4 at the
transmitter, A2-2.3.1.2) and sent as FM of index 0.5 (A2-2.3.2), so that
each bit turns the carrier's phase by a quarter turn, one way or the
other.

The structure of the coherent demodulation is ported from AIS-catcher
(https://github.com/jvde-github/AIS-catcher, v0.71 at commit
4257b45251e007bec56b2ec930ec997c8dc42c1e, Source/DSP/DSP.cpp's
``SquareFreqOffsetCorrection``, Source/DSP/Demod.cpp's ``PhaseSearch``
and Source/DSP/Model.cpp's ``ModelDefault``), rewritten for NumPy's
arrays:

    Copyright(c) 2021-2026 jvde.github@gmail.com

    This program is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.

What it takes from there: the carrier's offset found in the spectrum of
the squared samples, where GMSK's two lines lie 9,600 Hz apart around
twice the offset (``FrequencyCorrection``, over a window centred on each
stretch of samples rather than block after block); a
sampling phase per sample of a bit, each with its own decisions; and
the samples of each phase turned back a quarter turn a bit, so that the
symbols fall on one line through the origin, whose sign changes where
the level is low. Where AIS-catcher searches sixteen directions for that
line, symbol after symbol, this module estimates it from the squared
symbols averaged over ``HISTORY_BITS``, as a BPSK receiver does, which
NumPy computes for a whole block at once. The FM discriminator, the
Gaussian filters and the decisions are written from the Recommendation.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

BAUD = 9_600.0
RATE_HZ = 48_000.0
SAMPLES_PER_BIT = 5
CORRECTION_SIZE = 480           # the squared samples' FFT: 10 ms, bins of 100 Hz
CORRECTION_HOP = 80             # an offset found for every 1.7 ms
OFFSET_REACH_HZ = 2_000.0       # the carrier's offset sought within this
HISTORY_BITS = 8                # the coherent demodulation's estimate of the carrier's phase
METHODS = ("fm", "coherent")


def gaussian_taps(bt: float, samples_per_bit: int = SAMPLES_PER_BIT, span_bits: float = 1.6) -> np.ndarray:
    """A Gaussian filter of ``bt`` at ``samples_per_bit``, over
    ``span_bits`` bits on either side, of unit gain at 0 Hz."""
    sigma = math.sqrt(math.log(2)) / (2 * math.pi * bt) * samples_per_bit
    half = math.ceil(span_bits * samples_per_bit)
    t = np.arange(-half, half + 1)
    taps = np.exp(-t * t / (2 * sigma * sigma))
    return taps / taps.sum()


class FrequencyCorrection:
    """The carrier brought to 0 Hz, ``CORRECTION_HOP`` samples after
    another: the offset that the squared samples' spectrum shows over the
    ``CORRECTION_SIZE`` samples centred on them, half the middle of the pair
    of lines 9,600 Hz apart, within ``OFFSET_REACH_HZ`` of 0 Hz, whose
    magnitudes' product is the largest: alternating bits, a long run of
    zeros in NRZI, put a strong line at twice the offset and others every
    4,800 Hz around it, which a sum would pair with a weak one 2,400 Hz
    off; a product needs both lines. The phase runs on. A window centred
    on each hop, rather
    than a block, lets a message that follows another closely take its own
    offset from its training sequence on; the samples wait for the half
    window that follows them, and those that make no whole hop for the
    next call."""

    def __init__(self, rate_hz: float = RATE_HZ, size: int = CORRECTION_SIZE, hop: int = CORRECTION_HOP,
                 reach_hz: float = OFFSET_REACH_HZ) -> None:
        if (size - hop) % 2:
            raise ValueError("the window must exceed the hop by an even number of samples")
        self.rate_hz = rate_hz
        self.size = size
        self.hop = hop
        bin_hz = rate_hz / size
        self._apart = round(BAUD / bin_hz)
        if abs(self._apart * bin_hz - BAUD) > 1e-6 * BAUD:
            raise ValueError("the FFT's bins must divide 9,600 Hz")
        # Twice the offset, within twice the reach, at the pair's middle: the lower line's bin, from the centre.
        reach = math.ceil(2 * reach_hz / bin_hz)
        lower = np.arange(-reach, reach + 1) - self._apart // 2
        self._bins = (lower % size, (lower + self._apart) % size)
        self._offsets_hz = (lower + self._apart / 2) * bin_hz / 2
        # Each offset's turn back across a hop, from the hop's first sample.
        self._turns = np.exp(-2j * math.pi * np.outer(self._offsets_hz, np.arange(hop)) / rate_hz)
        self._context = (size - hop) // 2
        # The window's start: the context before the next hop's samples, zeros at first.
        self._buffer = np.zeros(self._context, np.complex128)
        self._phase = 0.0       # cycles
        self.offsets_hz: list[float] = []

    @property
    def delay(self) -> int:
        """Samples held back for the windows that follow them."""
        return self._context

    def process(self, samples: np.ndarray) -> np.ndarray:
        buffer = np.concatenate((self._buffer, samples.astype(np.complex128, copy=False)))
        hops = (len(buffer) - self.size) // self.hop + 1 if len(buffer) >= self.size else 0
        if not hops:
            self._buffer = buffer
            return np.zeros(0, np.complex128)
        windows = np.lib.stride_tricks.sliding_window_view(buffer, self.size)[:hops * self.hop:self.hop]
        spectra = np.fft.fft(windows * windows, axis=1)
        lower, upper = self._bins
        best = np.argmax(np.abs(spectra[:, lower] * spectra[:, upper]), axis=1)
        offsets_hz = self._offsets_hz[best]
        self.offsets_hz = offsets_hz.tolist()
        out = buffer[self._context:self._context + hops * self.hop].reshape(hops, self.hop)
        self._buffer = buffer[hops * self.hop:]
        # The phase at each hop's first sample, in cycles, running on from the previous call.
        steps = -offsets_hz * self.hop / self.rate_hz
        starts = self._phase + np.cumsum(steps) - steps
        self._phase = float((starts[-1] + steps[-1]) % 1.0)
        return (out * self._turns[best] * np.exp(2j * math.pi * starts)[:, None]).ravel()


class _Fir:
    """A FIR filter run on a stream with ``np.convolve``, its history kept."""

    def __init__(self, taps: np.ndarray, dtype: type) -> None:
        self.taps = taps
        self._history = np.zeros(len(taps) - 1, dtype)

    def process(self, samples: np.ndarray) -> np.ndarray:
        if not len(samples):
            # np.convolve would swap a shorter input with the taps.
            return np.zeros(0, self._history.dtype)
        joined = np.concatenate((self._history, samples))
        self._history = joined[len(joined) - len(self.taps) + 1:]
        return np.convolve(joined, self.taps, mode="valid")


class Demodulator:
    """One AIS channel at 48 kS/s into data bits: a row for each of
    ``streams``, a (method, phase) each, ``process`` returning the bits
    decided since its last call, the same number in every row, counted
    from the channel's start (``bits_out``)."""

    def __init__(self, methods: Sequence[str] = METHODS) -> None:
        unknown = set(methods) - set(METHODS)
        if unknown or not methods:
            raise ValueError(f"unknown demodulation: {sorted(unknown)}")
        self.methods = tuple(method for method in METHODS if method in methods)
        self.streams = tuple((method, phase) for method in self.methods for phase in range(SAMPLES_PER_BIT))
        self.correction = FrequencyCorrection()
        self._coherent = _Fir(gaussian_taps(0.4).astype(np.complex128), np.complex128)
        self._fm = _Fir(gaussian_taps(0.5), np.float64)
        self._previous = 0j                     # the discriminator's last sample
        self._pending = np.zeros(0, np.complex128)
        self._pending_fm = np.zeros(0, np.float64)
        # The coherent phases' squared symbols of the latest bits and their line's last direction.
        self._squares = np.zeros((SAMPLES_PER_BIT, HISTORY_BITS - 1), np.complex128)
        self._direction = np.ones((SAMPLES_PER_BIT, 1), np.complex128)
        self._signs = np.zeros((SAMPLES_PER_BIT, 1), bool)   # each coherent phase's last sign
        self._levels = np.zeros((len(self.streams), 1), bool)  # each stream's last level
        self._symbols = 0
        self._turn = 0                          # the quarter turns of the coherent rotation so far

    @property
    def bits_out(self) -> int:
        return self._symbols

    def process(self, samples: np.ndarray) -> np.ndarray:
        corrected = self.correction.process(samples)
        rows: list[np.ndarray] = []
        if "fm" in self.methods:
            if len(corrected):
                previous = np.concatenate(([self._previous], corrected[:-1]))
                self._previous = corrected[-1]
                frequency = self._fm.process(np.angle(corrected * np.conj(previous)))
            else:
                frequency = np.zeros(0)
            joined = np.concatenate((self._pending_fm, frequency))
            symbols = len(joined) // SAMPLES_PER_BIT
            self._pending_fm = joined[symbols * SAMPLES_PER_BIT:]
            rows.append(joined[:symbols * SAMPLES_PER_BIT].reshape(symbols, SAMPLES_PER_BIT).T > 0)
        if "coherent" in self.methods:
            joined = np.concatenate((self._pending, self._coherent.process(corrected)))
            symbols = len(joined) // SAMPLES_PER_BIT
            self._pending = joined[symbols * SAMPLES_PER_BIT:]
            phases = joined[:symbols * SAMPLES_PER_BIT].reshape(symbols, SAMPLES_PER_BIT).T
            rows.append(self._coherent_levels(phases))
        levels = np.concatenate(rows)
        symbols = levels.shape[1]
        previous = np.concatenate((self._levels, levels[:, :-1]), axis=1)
        if symbols:
            self._levels = levels[:, -1:]
        self._symbols += symbols
        return (levels == previous).astype(np.uint8)    # NRZI: 1 where the level stays

    def _coherent_levels(self, phases: np.ndarray) -> np.ndarray:
        """Each phase's symbols turned back a quarter turn a bit, so that
        they lie on a line through the origin; the line's direction from
        the squared symbols over the latest ``HISTORY_BITS``, their sum's
        square root, turned half a turn wherever it would jump by more
        than a quarter turn, as unwrapping the doubled angle would; each
        symbol's sign on it, the level low where the sign changes."""
        symbols = phases.shape[1]
        turned = phases * (-1j) ** ((self._turn + np.arange(symbols)) % 4)
        self._turn = (self._turn + symbols) % 4
        squares = np.concatenate((self._squares, turned * turned), axis=1)
        self._squares = squares[:, squares.shape[1] - HISTORY_BITS + 1:]
        sums = np.cumsum(np.concatenate((np.zeros((SAMPLES_PER_BIT, 1), np.complex128), squares), axis=1), axis=1)
        window = sums[:, HISTORY_BITS:] - sums[:, :-HISTORY_BITS]
        # The line's direction, conjugated, up to its sign; its magnitude matters to no sign below.
        direction = np.sqrt(np.conj(window))
        before = np.concatenate((self._direction, direction[:, :-1]), axis=1)
        flipped = np.cumsum((direction * np.conj(before)).real < 0, axis=1) % 2 == 1
        signs = ((turned * direction).real > 0) ^ flipped
        previous = np.concatenate((self._signs, signs[:, :-1]), axis=1)
        if symbols:
            self._direction = np.where(flipped[:, -1:], -direction[:, -1:], direction[:, -1:])
            self._signs = signs[:, -1:]
        return signs != previous
