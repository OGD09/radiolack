"""The OFDM symbols of a DRM signal (ES 201 980, section 8): finding them,
following them, and noticing when samples were lost.

Acquisition reads about a second of the channel. The guard interval's
correlation with the end of each symbol, folded over the symbol's period,
tells DRM from noise or a carrier only against the same measure at a lag
that no robustness mode uses, never a fixed threshold; its peak gives the
symbols' timing and its phase the frequency offset's fraction of a
carrier's spacing. Without DRM, a strong carrier at the centre between
two matching sidebands is an AM broadcast. The frequency pilots, the
same from symbol to symbol, then give the integer offset, up to four
carriers either way, whatever echoes shape the channel, and the time
pilots which symbol starts a frame.

Tracking follows the symbols' timing and the clocks' difference from the
first path's delay that the channel's estimate shows, and the frequency offset from
the slope of the common phase, the correction's phase accumulating from
symbol to symbol. Three symbols in a row whose guard correlation peaks at
the same distance from the expected timing, beyond 64 samples, are a jump,
as after samples lost: the timing moves at once and the time pilots name
the frame's first symbol again.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .layout import Layout
from .tables import FS

CONTROL_LAG = 900
"""A lag at which no robustness mode correlates, for the control measure."""

DETECTION_RATIO = 5.0
"""How much clearer the guard's correlation must stand out at the mode's
lag than at the control lag. On the owner's recordings, windows of a
second in 2.5 minutes of each, the measure at a mode that the signal does
not use reached 4.1 at most, and a strong DRM signal's stood about 8 in
the median window."""

AM_CARRIER_DB = 30.0
"""How far an AM broadcast's carrier stands above the channel's median
power, in bins of a second's spectrum: the AM broadcasts of the owner's
recordings stood 40 to 65 dB above it, the noise's highest bin about
11 dB, a weak line beside a faint DRM signal 20 dB."""

AM_CARRIER_HZ = 150.0
"""How far from the channel's centre an AM broadcast's carrier may lie."""

AM_SIDEBANDS_DB = 6.0
"""How closely an AM broadcast's two sidebands match in power. Their
spectra do not mirror each other on shortwave, a fading channel's
response differing on either side of the carrier."""

FRAME_RATIO = 2.0
"""How much the best frame start must stand out among the others."""

INTEGER_OFFSETS = 4
"""Carriers either way that the integer frequency offset may reach."""

BACKOFF = 32
"""Samples that the FFT's window starts before the guard interval's end,
so that an early echo or a timing error stays within the symbol."""


def moving_sum(values: np.ndarray, length: int) -> np.ndarray:
    """Sums of `length` consecutive values, one per start."""
    total = np.concatenate([[0], np.cumsum(values)])
    return total[length:] - total[:-length]


def guard_profile(samples: np.ndarray, tu: int, tg: int, ts: int) -> tuple[np.ndarray, np.ndarray]:
    """The guard correlation folded over the symbol's period: its complex
    sum and its normalised magnitude at each of the period's ts starts."""
    count = (len(samples) - tu - tg) // ts * ts
    if count < ts:
        raise ValueError("too few samples for one symbol")
    product = samples[:count + tg - 1] * np.conj(samples[tu:tu + count + tg - 1])
    power = (np.abs(samples[:count + tg - 1]) ** 2 + np.abs(samples[tu:tu + count + tg - 1]) ** 2) / 2
    correlation = moving_sum(product, tg)[:count].reshape(-1, ts).sum(axis=0)
    energy = moving_sum(power, tg)[:count].reshape(-1, ts).sum(axis=0)
    return correlation, np.abs(correlation) / np.maximum(energy, 1e-30)


def contrast(rho: np.ndarray) -> float:
    """How far the profile's peak stands above its median."""
    return float(rho.max() - np.median(rho))


@dataclass(frozen=True)
class Detection:
    present: bool
    start: int
    """A symbol's start, guard included, within the samples read."""
    fraction_hz: float
    """The frequency offset modulo a carrier's spacing, in (-spacing/2, spacing/2]."""
    ratio: float


def detect(samples: np.ndarray, tu: int, tg: int) -> Detection:
    """Whether the samples hold a DRM signal whose symbols have this useful
    part and guard interval, and where they start."""
    correlation, rho = guard_profile(samples, tu, tg, tu + tg)
    _, control = guard_profile(samples, CONTROL_LAG, tg, tu + tg)
    ratio = contrast(rho) / max(contrast(control), 1e-12)
    peak = int(np.argmax(rho))
    fraction = -float(np.angle(correlation[peak])) * FS / (2 * np.pi * tu)
    return Detection(ratio >= DETECTION_RATIO, peak, fraction, ratio)


def am_broadcast(samples: np.ndarray) -> bool:
    """Whether the samples hold an AM broadcast rather than DRM: a carrier
    near the centre, standing well above the channel, between two
    sidebands of about the same power. DRM puts no carrier at its centre."""
    spectrum = np.abs(np.fft.fftshift(np.fft.fft(samples * np.hanning(len(samples))))) ** 2
    frequencies = np.fft.fftshift(np.fft.fftfreq(len(samples), 1 / FS))
    near = np.abs(frequencies) <= AM_CARRIER_HZ
    carrier = int(np.flatnonzero(near)[np.argmax(spectrum[near])])
    offset = frequencies - frequencies[carrier]
    channel = np.abs(offset) <= 5000
    if spectrum[carrier] < np.median(spectrum[channel]) * 10 ** (AM_CARRIER_DB / 10):
        return False
    upper = np.sum(spectrum[(offset >= 200) & (offset <= 4500)])
    lower = np.sum(spectrum[(offset <= -200) & (offset >= -4500)])
    return bool(upper > 0 and lower > 0 and abs(10 * np.log10(upper / lower)) <= AM_SIDEBANDS_DB)


def time_pilot_score(spectrum: np.ndarray, layout: Layout, offset: int) -> float:
    """How well one symbol's spectrum, its carriers moved by `offset`, holds
    the time pilots: the differential correlation between neighbouring
    pilots, which a common phase and a smooth channel leave whole,
    normalised to 1."""
    carriers = np.array(sorted(k for k in layout.mode.time_pilots if layout.kmin <= k <= layout.kmax))
    reference = layout.pilots[0, carriers - layout.kmin]
    values = spectrum[(carriers + offset) % layout.mode.tu] * np.conj(reference)
    pairs = values[:-1] * np.conj(values[1:])
    return float(np.abs(pairs.sum()) / max(np.abs(pairs).sum(), 1e-30))


@dataclass(frozen=True)
class FrameStart:
    symbol: int
    """The index, among the symbols given, of a frame's first symbol."""
    offset: int
    """The integer frequency offset, in carriers."""
    ratio: float


def integer_offset(spectra: np.ndarray, layout: Layout) -> int:
    """The integer frequency offset, in carriers, under which the frequency
    pilots, which ES 201 980 places on the same carriers in every symbol
    for the frequency's synchronisation, stay the same from symbol to
    symbol: each carrier's products
    of consecutive symbols summed, against its power, which the channel's
    shape leaves whole where the time pilots' differences across carriers
    lose it under a strong echo."""
    mode = layout.mode
    best, best_score = 0, -1.0
    for offset in range(-INTEGER_OFFSETS, INTEGER_OFFSETS + 1):
        values = spectra[:, [(k + offset) % mode.tu for k in mode.frequency_pilots]]
        coherent = np.abs(np.sum(values[1:] * np.conj(values[:-1]), axis=0)).sum()
        score = coherent / max(float(np.sum(np.abs(values) ** 2)), 1e-30)
        if score > best_score:
            best, best_score = offset, score
    return best


def find_frame(spectra: np.ndarray, layout: Layout) -> FrameStart | None:
    """The integer frequency offset that the frequency pilots give, and the
    frame start that the time pilots give, from at least a frame's
    symbols, or None when none stands out."""
    symbols = layout.mode.symbols
    frames = len(spectra) // symbols
    if frames < 1:
        return None
    offset = integer_offset(spectra, layout)
    # The frame start must stand out among every offset's folded scores,
    # as when the time pilots chose the offset too.
    folded = {}
    for candidate in range(-INTEGER_OFFSETS, INTEGER_OFFSETS + 1):
        per_symbol = np.array([time_pilot_score(spectrum, layout, candidate)
                               for spectrum in spectra[:frames * symbols]])
        folded[candidate] = per_symbol.reshape(frames, symbols).sum(axis=0)
    start = int(np.argmax(folded[offset]))
    ratio = folded[offset][start] / max(float(np.median(np.concatenate(list(folded.values())))), 1e-12)
    if ratio < FRAME_RATIO:
        return None
    return FrameStart(start, offset, ratio)


@dataclass
class Symbol:
    index: int
    """The symbol's place in its frame."""
    spectrum: np.ndarray
    """The FFT's output over the layout's carriers, the backoff's phase removed."""
    jumped: bool
    """Whether samples were lost or repeated just before it."""
    time_pilots: float
    """Its time pilots' score, which is high on a frame's first symbol."""


class Tracker:
    """Follows the symbols from an acquisition: timing, clock rate and
    frequency offset, steered by the channel's estimate, and the frame's
    symbol count."""

    JUMP = 64
    """Samples by which the guard correlation's peak must move, three
    symbols in a row, for a jump."""
    TIMING_GAIN = 0.02
    DRIFT_GAIN = 0.0005
    FREQUENCY_GAIN = 0.05

    def __init__(self, layout: Layout, start: float, frequency_hz: float, index: int):
        self.layout = layout
        mode = layout.mode
        self.tu, self.tg, self.ts = mode.tu, mode.tg, mode.ts
        self.search = self.ts // 2
        """Samples either way that each symbol's guard correlation is searched for a jump."""
        self.position = float(start)
        """The current symbol's start, guard included, in the receiver's sample count."""
        self.frequency_hz = frequency_hz
        self.phase = 0.0
        self.phase_at = int(start)
        self.drift = 0.0
        """Samples that each symbol lasts beyond its nominal length: the clocks' difference."""
        self.index = index
        self.recent: list[int] = []
        self.unsure = False
        self.columns = np.arange(layout.kmin, layout.kmax + 1)
        self.bins = self.columns % self.tu
        self.backoff = np.exp(2j * np.pi * self.columns * BACKOFF / self.tu)
        self.pilot_history: list[float] = []
        self.since_jump: list[float] = []
        """The time pilots' scores since the latest jump, while unsure."""

    def needs(self) -> int:
        """The last sample (exclusive) that the next symbol needs, in the receiver's count."""
        return int(np.floor(self.position)) + self.search + self.ts + self.tu + 1

    def keeps(self) -> int:
        """The first sample that the next symbol may need."""
        return int(np.floor(self.position)) - self.search - 1

    def _rotate(self, samples: np.ndarray, first: int) -> np.ndarray:
        step = 2 * np.pi * self.frequency_hz / FS
        phase = self.phase + step * (first - self.phase_at)
        return samples * np.exp(-1j * (phase + step * np.arange(len(samples))))

    def symbol(self, samples: np.ndarray, first: int) -> Symbol:
        """The current symbol from the samples, `samples[0]` being sample
        `first` of the receiver's count, then moves to the next."""
        start = int(np.floor(self.position))
        low = start - self.search
        window = samples[low - first:low - first + 2 * self.search + self.tu + self.tg]
        product = window[:-self.tu] * np.conj(window[self.tu:])
        error = int(np.argmax(np.abs(moving_sum(product, self.tg)[:2 * self.search + 1]))) - self.search
        jumped = False
        if abs(error) > self.JUMP:
            self.recent.append(error)
            if len(self.recent) >= 3 and np.ptp(self.recent[-3:]) <= self.JUMP // 4:
                self._advance_phase(start)
                self.position += float(np.median(self.recent[-3:]))
                self.recent.clear()
                self.since_jump.clear()
                self.unsure = jumped = True
                start = int(np.floor(self.position))
        else:
            self.recent.clear()
        fft_start = start + self.tg - BACKOFF
        segment = self._rotate(samples[fft_start - first:fft_start - first + self.tu], fft_start)
        full = np.fft.fft(segment)
        score = time_pilot_score(full, self.layout, 0)
        self._check_frame(score)
        # The window starts at the whole sample before the symbol's exact
        # timing: the fraction's phase slope, removed, keeps the spectra
        # continuous from symbol to symbol for the channel's estimate.
        fraction = np.exp(2j * np.pi * self.columns * (self.position - start) / self.tu)
        out = Symbol(self.index, full[self.bins] * self.backoff * fraction, jumped, score)
        self.position += self.ts + self.drift
        self.index = (self.index + 1) % self.layout.mode.symbols
        return out

    def steer(self, delay_samples: float, frequency_error_hz: float) -> None:
        """Moves the timing toward a symbol's delay, which the channel's
        estimate measured, and the frequency toward its residual offset,
        which the common phase's slope measured, both some symbols late."""
        self._advance_phase(int(np.floor(self.position)))
        self.frequency_hz += self.FREQUENCY_GAIN * frequency_error_hz
        self.position += self.TIMING_GAIN * delay_samples
        self.drift += self.DRIFT_GAIN * delay_samples

    def _advance_phase(self, sample: int) -> None:
        self.phase = (self.phase + 2 * np.pi * self.frequency_hz / FS * (sample - self.phase_at)) % (2 * np.pi)
        self.phase_at = sample

    def _check_frame(self, score: float) -> None:
        """Names the current symbol a frame's first when its time pilots
        stand out among the latest frame's symbols where another was
        expected: at once after a jump, otherwise when they stood out one
        frame before too. After a jump, where a frame start from before it
        still stands higher, two frames' symbols since the jump, folded
        frame upon frame as an acquisition folds them, name the current
        symbol's place."""
        symbols = self.layout.mode.symbols
        self.pilot_history.append(score)
        del self.pilot_history[:-2 * symbols]
        if self.unsure:
            self.since_jump.append(score)
            if len(self.since_jump) == 2 * symbols:
                folded = np.add(*np.reshape(self.since_jump, (2, symbols)))
                start = int(np.argmax(folded))
                if folded[start] >= FRAME_RATIO * float(np.median(folded)):
                    self.index = (symbols - 1 - start) % symbols
                    self.unsure = False
                    return
                del self.since_jump[:symbols]
        if len(self.pilot_history) < symbols or not _stands_out(self.pilot_history[-symbols:]):
            return
        if self.index != 0 and (self.unsure or (len(self.pilot_history) == 2 * symbols
                                                 and _stands_out(self.pilot_history[:symbols]))):
            self.index = 0
        if self.index == 0:
            self.unsure = False


def _stands_out(scores: list[float]) -> bool:
    """Whether the last of a frame's scores is its highest, well above the others'."""
    return int(np.argmax(scores)) == len(scores) - 1 and scores[-1] >= 3.0 * float(np.median(scores))
