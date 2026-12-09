"""The channel's estimate in time and frequency (ES 201 980 leaves it to
the receiver; Dream's approach, docs/design/later-milestones.md, section 6).

Each symbol first loses its common phase, read on the frequency pilots and
smoothed over about 25 symbols, which a skywave signal needs. The gain
references then give the channel where they lie; a Wiener filter in time
brings it to every symbol on the carriers that carry them, from those
within nine symbols either way, and a Wiener filter in frequency to every
carrier, from the nearest of those carriers. The filters assume a Doppler
spread of `doppler_hz` either way and echoes within the guard interval,
and weigh the noise that the signal-to-noise ratio given sets.

The estimate lags the symbols by the common phase's half window and the
time filter's reach; a jump in the samples empties it.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .layout import Layout, scattered_pilots
from .ofdm import BACKOFF
from .tables import FS

PHASE_HALF_WINDOW = 12
"""Symbols either way over which the common phase is smoothed."""
TIME_REACH = 9
"""Symbols either way whose gain references the time filter reads."""
FREQUENCY_TAPS = 8
"""Carriers with gain references that the frequency filter reads for each carrier."""
DOPPLER_HZ = 2.0
"""The Doppler spread that the time filter assumes, either way."""
SNR_STEP_DB = 2.0


@dataclass
class Equalised:
    index: int
    """The symbol's place in its frame."""
    cells: np.ndarray
    """The carriers' cells divided by the channel's estimate."""
    weights: np.ndarray
    """Each cell's channel state: the estimate's power."""
    gains: np.ndarray
    """The channel's estimate on each carrier."""


@lru_cache(maxsize=64)
def _time_filters(period: int, symbol_s: float, doppler_hz: float, snr_db: float) -> dict[int, tuple[np.ndarray, np.ndarray, float]]:
    """For each offset o of a symbol after its carrier's latest reference:
    the references' relative times, their Wiener weights and the weights'
    noise gain."""
    noise = 10 ** (-snr_db / 10) / 2.0          # the noise over a reference of power 2
    filters = {}
    for offset in range(period):
        times = np.array([t for t in range(-TIME_REACH, TIME_REACH + 1) if (t + offset) % period == 0])
        lags = times[:, None] - times[None, :]
        r_pp = np.sinc(2 * doppler_hz * symbol_s * lags) + noise * np.eye(len(times))
        r_tp = np.sinc(2 * doppler_hz * symbol_s * times)
        weights = np.linalg.solve(r_pp, r_tp)
        filters[offset] = (times, weights, float(np.sum(weights ** 2)))
    return filters


def _frequency_correlation(lags: np.ndarray, tu: int, tg: int) -> np.ndarray:
    """Echoes spread evenly from BACKOFF samples early to the guard's end."""
    low, high = -BACKOFF, tg - BACKOFF
    return np.exp(-1j * np.pi * lags * (low + high) / tu) * np.sinc(lags * (high - low) / tu)


@lru_cache(maxsize=64)
def _frequency_filter(grid: tuple[int, ...], carriers: int, kmin: int, tu: int, tg: int,
                      noise: float) -> tuple[np.ndarray, np.ndarray]:
    """Each carrier's estimate from the grid's: the grid's indices that it
    reads, (carriers, FREQUENCY_TAPS), and their weights."""
    grid_k = np.array(grid)
    indices = np.empty((carriers, FREQUENCY_TAPS), np.int64)
    weights = np.empty((carriers, FREQUENCY_TAPS), np.complex128)
    for column in range(carriers):
        k = kmin + column
        nearest = np.sort(np.argsort(np.abs(grid_k - k), kind="stable")[:FREQUENCY_TAPS])
        ks = grid_k[nearest]
        r_pp = _frequency_correlation(ks[:, None] - ks[None, :], tu, tg) + noise * np.eye(len(ks))
        r_tp = _frequency_correlation(k - ks, tu, tg)
        indices[column] = nearest
        weights[column] = np.linalg.solve(r_pp.T, r_tp)
    return indices, weights


class Estimator:
    """Equalises a stream of symbols, in order, a few symbols late."""

    def __init__(self, layout: Layout, doppler_hz: float = DOPPLER_HZ, snr_db: float = 10.0):
        self.layout = layout
        self.doppler_hz = doppler_hz
        self.snr_db = snr_db
        mode = layout.mode
        self.period = mode.scattered_y
        self.symbol_s = mode.ts / FS
        # The gain references' carriers and, for each, the first symbol of
        # a frame that carries one: they recur every `period` symbols.
        grid, phases = [], []
        for symbol in range(self.period):
            for k in scattered_pilots(mode, layout.kmin, layout.kmax, symbol):
                grid.append(k - layout.kmin)
                phases.append(symbol)
        order = np.argsort(grid)
        grid, phases = np.array(grid)[order], np.array(phases)[order]
        self.grid = grid
        self.grid_phase = phases
        self._grid_slots = [np.nonzero(phases == phase)[0] for phase in range(self.period)]
        self._grid_groups = [grid[slots] for slots in self._grid_slots]
        self._filters_for: tuple[float, float] | None = None
        self._filters_cache: tuple[dict, tuple[np.ndarray, np.ndarray]] | None = None
        self.frequency_pilots = np.array([k - layout.kmin for k in mode.frequency_pilots
                                          if layout.kmin <= k <= layout.kmax])
        self.frequency_reference = np.conj(layout.pilots[1, self.frequency_pilots])
        self.reset()

    def reset(self) -> None:
        """Forgets every symbol, as after a jump in the samples."""
        self._raw: deque[tuple[int, np.ndarray, float]] = deque()
        self._phases: deque[float] = deque()
        self._corrected: deque[tuple[int, np.ndarray, np.ndarray]] = deque()
        self._last_phase: float | None = None
        self.frequency_error_hz = 0.0
        """The residual frequency offset that the common phase's slope shows."""

    @property
    def delay(self) -> int:
        """Symbols between one pushed and its equalised output."""
        return PHASE_HALF_WINDOW + TIME_REACH

    def push(self, index: int, spectrum: np.ndarray) -> Equalised | None:
        """Takes the next symbol's carriers and its place in the frame;
        returns the symbol `delay` symbols earlier, equalised, once known."""
        raw = float(np.angle(np.sum(spectrum[self.frequency_pilots] * self.frequency_reference)))
        if self._last_phase is not None:
            raw = self._last_phase + (raw - self._last_phase + np.pi) % (2 * np.pi) - np.pi
        self._last_phase = raw
        self._raw.append((index, spectrum, raw))
        if len(self._raw) < 2 * PHASE_HALF_WINDOW + 1:
            return None
        phases = np.array([phase for _, _, phase in self._raw])
        self.frequency_error_hz = (phases[-1] - phases[0]) / (len(phases) - 1) / (2 * np.pi * self.symbol_s)
        middle_index, middle, _ = self._raw[PHASE_HALF_WINDOW]
        corrected = middle * np.exp(-1j * phases.mean())
        self._raw.popleft()
        pilots = self.layout.pilots[middle_index]
        with np.errstate(invalid="ignore", divide="ignore"):
            references = np.where(self.layout.is_pilot[middle_index], corrected / np.where(pilots == 0, 1, pilots), 0)
        self._corrected.append((middle_index, corrected, references))
        if len(self._corrected) < 2 * TIME_REACH + 1:
            return None
        out = self._equalise()
        self._corrected.popleft()
        return out

    def _filters(self) -> tuple[dict, tuple[np.ndarray, np.ndarray]]:
        """The time filters and the frequency filter's matrix for the
        signal-to-noise ratio, in steps of SNR_STEP_DB."""
        snr = SNR_STEP_DB * round(self.snr_db / SNR_STEP_DB)
        if self._filters_for != (snr, self.doppler_hz):
            filters = _time_filters(self.period, self.symbol_s, self.doppler_hz, snr)
            noise = 10 ** (-snr / 10) / 2.0 * max(gain for _, _, gain in filters.values())
            layout = self.layout
            matrix = _frequency_filter(tuple(int(k) for k in self.grid + layout.kmin), layout.carriers,
                                       layout.kmin, layout.mode.tu, layout.mode.tg, round(noise, 4))
            self._filters_for, self._filters_cache = (snr, self.doppler_hz), (filters, matrix)
        return self._filters_cache

    def _equalise(self) -> Equalised:
        index, cells, _ = self._corrected[TIME_REACH]
        filters, matrix = self._filters()
        grid_gains = np.empty(len(self.grid), np.complex128)
        for phase, chosen in enumerate(self._grid_groups):
            times, weights, _ = filters[(index - phase) % self.period]
            rows = np.array([self._corrected[TIME_REACH + t][2][chosen] for t in times])
            # Weighted sums rather than matrix products: on such small
            # arrays, a threaded BLAS spends more than it saves.
            grid_gains[self._grid_slots[phase]] = (weights[:, None] * rows).sum(axis=0)
        indices, taps = matrix
        gains = (taps * grid_gains[indices]).sum(axis=1)
        power = np.abs(gains) ** 2
        usable = power > 1e-12
        return Equalised(index, cells / np.where(usable, gains, 1), np.where(usable, power, 0.0), gains)
