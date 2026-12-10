"""DRM's channel decoder on a stream of samples: the VFO's channel, centred
on the signal, at 48 kHz (docs/design/later-milestones.md, section 6).

`Receiver.feed` takes the samples as they come and returns the multiplex
frames decoded, each with its streams' bytes; `Receiver.status` says
whether it found DRM, the signal-to-noise ratio, the frames lost and the
latest FAC and SDC. Every setting comes from the FAC and the SDC. After a
jump in the samples, the receiver finds its symbols, frame and superframe
again, losing the cell deinterleaver's frames; after 4 s without a FAC, it
searches again.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from . import fac as fac_channel
from . import msc as msc_channel
from . import sdc as sdc_channel
from .channel import DOPPLER_HZ, Equalised, Estimator
from .coding import Viterbi
from .fac import Fac
from .layout import Layout, Unsupported, layout
from .mlc import Unprotectable
from .ofdm import Tracker, am_broadcast, detect, find_frame
from .sdc import Sdc
from .tables import FS, LONG_INTERLEAVING_FRAMES, MODES

ITERATIONS = 2
"""Decoding iterations of the MSC, as tools/measure_drm.py chose them on
the owner's recordings on 2026-12-09: of a strong broadcast's 1,715 audio
frames in 150 s, 1,462 came through without, 1,568 with one, 1,593 with
two and as many with three, each iteration adding about 1.5% of a core
to the 3.8% without."""

OCCUPANCY = 3
"""The spectrum occupancy that a search takes, 10 kHz around the centre:
its pilots and FAC lie where every occupancy has carriers, and the FAC
then gives the signal's own."""

SEARCH_S = 1.0
"""The samples that an acquisition reads, in seconds."""

FAC_MISSES = 10
"""Frames without a FAC, 4 s, after which the receiver searches again."""

FAC_COAST = 2
"""FACs lost in a row over which the frames' places in the superframe are
still counted from the latest FAC."""

FIRST_PATH_DB = -10.0
"""How far below the strongest path the first path that the timing
follows may lie."""

SNR_SMOOTHING = 0.2
EDGE_DB = -15.0
"""How far below the centre's power an edge of the channel must lie to
count as missing."""


@dataclass(frozen=True)
class MultiplexFrame:
    streams: list[bytes]
    """Each stream's bytes, in the SDC's order."""
    fac: Fac
    sdc: Sdc
    mer_db: float


@dataclass
class Status:
    state: str = "searching"
    """"searching", "no signal" (none found yet), "am" (an AM broadcast
    rather than DRM), "unsupported" (a DRM
    case that the decoder does not read yet, `unsupported` says which) or
    "synchronised" (FACs decode)."""
    mode: str | None = None
    occupancy: int = OCCUPANCY
    """The spectrum occupancy that the receiver reads: OCCUPANCY's while it
    searches, then the latest FAC's."""
    unsupported: str | None = None
    frequency_hz: float | None = None
    """The signal's offset from the channel's centre."""
    snr_db: float | None = None
    frames: int = 0
    """Transmission frames received since the first synchronisation."""
    frames_lost: int = 0
    """Multiplex frames that could not be decoded since then."""
    fac: Fac | None = None
    sdc: Sdc | None = None
    labels: dict[int, str] = field(default_factory=dict)
    incomplete: bool = False
    """Whether an edge of the channel arrives far weaker than its centre,
    as when a filter narrower than the signal cuts it."""


def delay(gains: np.ndarray, layout: Layout) -> float:
    """The first path's delay in samples, from the timing: the earliest
    peak of the channel's impulse response within FIRST_PATH_DB of the
    strongest, placed between samples by a parabola. The timing follows it
    rather than the mean delay, which a strong echo moves late enough for
    the first path to leave the FFT's window. The response repeats every
    useful part: it is read from a guard before the timing to a useful
    part later, so that an echo within the guard, beyond half the useful
    part in mode D, is never taken for an early path."""
    tu, tg = layout.mode.tu, layout.mode.tg
    spectrum = np.zeros(tu, np.complex128)
    spectrum[np.arange(layout.kmin, layout.kmax + 1) % tu] = gains * np.hanning(len(gains))
    early = tu - tg                                                   # delays from tg - tu
    power = np.roll(np.abs(np.fft.ifft(spectrum)) ** 2, early)
    first = int(np.argmax(power >= power.max() * 10 ** (FIRST_PATH_DB / 10)))
    while first + 1 < tu and power[first + 1] > power[first]:
        first += 1
    fraction = 0.0
    if 0 < first < tu - 1:
        before, peak, after = power[first - 1:first + 2]
        curvature = before - 2 * peak + after
        if curvature < 0:
            fraction = 0.5 * (before - after) / curvature
    return first + fraction - early


class Receiver:
    def __init__(self, viterbi: Viterbi, iterations: int = ITERATIONS, doppler_hz: float = DOPPLER_HZ):
        self.viterbi = viterbi
        self.iterations = iterations
        self.doppler_hz = doppler_hz
        self.status = Status()
        self._samples = np.zeros(0, np.complex128)
        self._first = 0
        """The receiver's count of the first sample held."""
        self._layout = layout("B", OCCUPANCY)
        """The layout of the robustness mode found last, mode B's before any."""
        self._search()

    # Samples -------------------------------------------------------------

    def feed(self, samples: np.ndarray) -> list[MultiplexFrame]:
        """Takes the next samples; returns the multiplex frames that they
        complete."""
        self._samples = np.concatenate([self._samples, np.asarray(samples, np.complex128)])
        out: list[MultiplexFrame] = []
        while True:
            if self._tracker is None:
                if not self._acquire():
                    break
                continue
            if self._first + len(self._samples) < self._tracker.needs():
                break
            symbol = self._tracker.symbol(self._samples, self._first)
            self._since_fac += 1
            if self._since_fac > FAC_MISSES * self._layout.mode.symbols + self._estimator.delay:
                self._search()
                continue
            if symbol.jumped:
                self._lose_sequence()
            if self._tracker.unsure:
                # Its place in the frame is unknown until the time pilots
                # name a frame's first symbol again: equalised on the wrong
                # pilots, it would steer the timing and the clock astray.
                self._estimator.reset()
                self._drop(self._tracker.keeps() - self._first)
                continue
            equalised = self._estimator.push(symbol.index, symbol.spectrum)
            if equalised is not None:
                self._tracker.steer(delay(equalised.gains, self._layout), self._estimator.frequency_error_hz)
                out.extend(self._take(equalised))
            if self._tracker is None:
                continue
            self._drop(self._tracker.keeps() - self._first)
        return out

    def _drop(self, count: int) -> None:
        if count > 0:
            self._samples = self._samples[count:]
            self._first += count

    # Acquisition -----------------------------------------------------------

    def _search(self) -> None:
        self._tracker: Tracker | None = None
        self._estimator = Estimator(self._layout, self.doppler_hz)
        self._deinterleaver: msc_channel.Deinterleaver | None = None
        self._frame: list[Equalised] = []
        self._superframe: list[tuple[list[Equalised], Fac]] = []
        self._fac_misses = 0
        self._since_fac = 0
        """Symbols since the latest FAC decoded."""
        self._last_fac: Fac | None = None
        self._last_frame_place: int | None = None
        self._multiplex = None
        if self.status.state == "synchronised":
            self.status.state = "searching"

    def _acquire(self) -> bool:
        """Searches the samples held for a DRM signal; True once tracking."""
        needed = int(SEARCH_S * FS)
        if len(self._samples) < needed:
            return False
        window = self._samples[:needed]
        detections = {name: detect(window, mode.tu, mode.tg) for name, mode in MODES.items()}
        name, found = max(detections.items(), key=lambda item: item[1].ratio)
        if not found.present:
            if am_broadcast(window):
                state = "am"
            else:
                state = "no signal" if self.status.frames == 0 else "searching"
            self.status = replace(self.status, state=state, mode=None, unsupported=None)
            self._drop(needed // 2)
            return False
        if name != self._layout.mode.name:
            # Another station, maybe: its occupancy is read again.
            self._layout = layout(name, OCCUPANCY)
            self._estimator = Estimator(self._layout, self.doppler_hz)
        mode = self._layout.mode
        start = found.start
        spectra = []
        rotation = np.exp(-2j * np.pi * found.fraction_hz / FS * np.arange(len(window)))
        position = start
        while position + mode.ts <= len(window):
            first = position + mode.tg
            spectra.append(np.fft.fft(window[first:first + mode.tu] * rotation[first:first + mode.tu]))
            position += mode.ts
        frame = find_frame(np.array(spectra), self._layout)
        if frame is None:
            self._drop(needed // 2)
            return False
        frequency = found.fraction_hz + frame.offset * FS / mode.tu
        first_symbol = start + frame.symbol * mode.ts
        while first_symbol - mode.ts // 2 - 1 < 0:
            first_symbol += mode.symbols * mode.ts       # the next frame, whose jump search fits in the samples held
        self._tracker = Tracker(self._layout, self._first + first_symbol, frequency, 0)
        self._drop(self._tracker.keeps() - self._first)
        self.status = replace(self.status, state="searching", mode=mode.name, occupancy=self._layout.occupancy,
                              unsupported=None, frequency_hz=frequency)
        return True

    def _lose_sequence(self) -> None:
        """After a jump: the symbols, frames and multiplex frames held are lost."""
        self._estimator.reset()
        if self._deinterleaver is not None:
            self.status.frames_lost += self._deinterleaver.depth
            self._deinterleaver.reset()
        self._frame = []
        self._superframe = []

    # Frames ----------------------------------------------------------------

    def _take(self, symbol: Equalised) -> list[MultiplexFrame]:
        if symbol.index != len(self._frame):
            self._frame = []
            if symbol.index != 0:
                return []
        self._frame.append(symbol)
        if len(self._frame) < self._layout.mode.symbols:
            return []
        frame, self._frame = self._frame, []
        return self._take_frame(frame)

    def _take_frame(self, frame: list[Equalised]) -> list[MultiplexFrame]:
        layout_ = self._layout
        cells = np.array([symbol.cells for symbol in frame])
        weights = np.array([symbol.weights for symbol in frame])
        self.status.frames += 1
        self.status.frequency_hz = self._tracker.frequency_hz if self._tracker else None
        found, mer = fac_channel.decode(cells[layout_.fac], weights[layout_.fac], self.viterbi)
        if found is not None:
            self._fac_misses = 0
            self._since_fac = 0
            self._last_fac = found
            place = found.frame
            snr = mer if self.status.snr_db is None else \
                (1 - SNR_SMOOTHING) * self.status.snr_db + SNR_SMOOTHING * mer
            self.status.snr_db = snr
            self._estimator.snr_db = float(np.clip(snr, 0.0, 30.0))
            self.status.fac = found
            self._incomplete(weights)
        else:
            self._fac_misses += 1
            if self._fac_misses > FAC_COAST or self._last_frame_place is None:
                self._superframe = []
                self._last_frame_place = None
                return []
            place = (self._last_frame_place + 1) % 3
        self._last_frame_place = place
        fac = self._last_fac
        if fac.occupancy != layout_.occupancy:
            try:
                self._layout = layout(layout_.mode.name, fac.occupancy)
            except Unsupported as error:
                self.status.state, self.status.unsupported = "unsupported", str(error)
                return []
            # The signal's own occupancy: its symbols are found again on
            # its own layout, the channel's filter widened or narrowed to it.
            self.status.occupancy = fac.occupancy
            self._search()
            return []
        if fac.msc_mode not in msc_channel.QAM:
            self.status.state = "unsupported"
            self.status.unsupported = "hierarchical modulation"
            return []
        self.status.state, self.status.unsupported = "synchronised", None
        if place == 0:
            if self._superframe:
                self.status.frames_lost += 3
            self._superframe = []
            self._take_sdc(cells, weights, fac)
        elif len(self._superframe) != place:
            self._superframe = []
            return []
        self._superframe.append((frame, fac))
        if len(self._superframe) < 3:
            return []
        superframe, self._superframe = self._superframe, []
        return self._take_superframe(superframe, fac)

    def _take_sdc(self, cells: np.ndarray, weights: np.ndarray, fac: Fac) -> None:
        sdc, _ = sdc_channel.decode(cells[self._layout.sdc], weights[self._layout.sdc], fac.sdc_qam, self.viterbi,
                                    self.iterations)
        if sdc is None:
            return
        self.status.sdc = sdc
        self.status.labels.update(sdc.labels)
        if sdc.multiplex is not None:
            self._multiplex = sdc.multiplex

    def _incomplete(self, weights: np.ndarray) -> None:
        power = weights.mean(axis=0)
        sixth = len(power) // 6
        centre = float(np.median(power[2 * sixth:-2 * sixth]))
        edges = min(float(power[:sixth].mean()), float(power[-sixth:].mean()))
        self.status.incomplete = centre > 0 and 10 * np.log10(max(edges, 1e-30) / centre) < EDGE_DB

    def _take_superframe(self, superframe, fac: Fac) -> list[MultiplexFrame]:
        layout_ = self._layout
        frames, symbols, columns = layout_.msc
        cells = np.array([[symbol.cells for symbol in frame] for frame, _ in superframe])
        weights = np.array([[symbol.weights for symbol in frame] for frame, _ in superframe])
        msc_cells = cells[frames, symbols, columns]
        msc_weights = weights[frames, symbols, columns]
        depth = LONG_INTERLEAVING_FRAMES if fac.long_interleaving else 1
        if self._deinterleaver is None or self._deinterleaver.depth != depth:
            self._deinterleaver = msc_channel.Deinterleaver(layout_.n_mux, depth)
        out = []
        sdc = self.status.sdc
        for part in range(3):
            chosen = slice(part * layout_.n_mux, (part + 1) * layout_.n_mux)
            whole = self._deinterleaver.push(msc_cells[chosen], msc_weights[chosen])
            if whole is None or self._multiplex is None or sdc is None:
                self.status.frames_lost += 1
                continue
            try:
                code = msc_channel.scheme(fac.msc_mode, self._multiplex, layout_.n_mux)
            except Unprotectable as error:
                self.status.state, self.status.unsupported = "unsupported", str(error)
                continue
            streams, mer = msc_channel.decode(*whole, code, self._multiplex, self.viterbi, self.iterations)
            if streams is None:
                self.status.frames_lost += 1
                continue
            out.append(MultiplexFrame(streams, fac, sdc, mer))
        return out
