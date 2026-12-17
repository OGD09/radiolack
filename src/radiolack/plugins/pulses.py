"""The chain of pulses that the ISM sensors' protocols share
(docs/design/plugins.md, ISM sensors, The chain): a channel's samples
into signals, each signal into candidates, bands of its samples at a
lower rate, each candidate into pulses and gaps, by its envelope for
on-off keying (OOK) and by an FM discriminator for FSK, then into rows of
bits by the slicers that the protocols name, and the checks they use.

1. ``SignalFinder``: the channel's spectrogram, in tiles of about a
   quarter of a millisecond (``TILE_S``) and bins of about 4 kHz, each
   bin against its own noise, which follows the quieter tiles, nothing
   found until a few dozen milliseconds have shown it; a cell is
   active some decibels over its bin's noise (``CELL_DB``), beside an
   active bin, and not far under the strongest cell nearby
   (``SPLASH_DB``), which leaves out the splash of a strong carrier's
   keying. The active cells of each slot of ``SLOT_TILES`` tiles are
   joined into tracks, each following the band where it is busiest, its
   core; a track ends after a gap longer than any protocol's
   (``GAP_S``), or once it lasts ``LONGEST_S``, a busy channel never
   falling quiet, and gives a ``Signal``: its samples, band, level and
   span, kept across blocks; two sensors that send at once at different
   frequencies give signals of their own.
2. Each signal is read as OOK over its ``Keyed`` band, ``OOK_WIDEST_HZ``
   at most around its busiest bin, and the tiles where that band was
   active; and its solid pieces (``Piece``), where its band holds a
   carrier without a break as FSK's does and a keyed carrier's does not,
   with the band of the bins that stay over the noise during them, are
   gathered from every signal, as one FSK signal's two tones may make
   two, and read as FSK by clusters of pieces that start together, then
   each piece alone where its cluster gives nothing, as two sensors may
   start together. FSK sent in NRZ holds a tone through a run of the
   same bits, so that its two tones make two signals, each broken, with
   no solid piece of the frame's length: each signal's bursts
   (``Burst``), the stretches of its span without a gap of
   ``BURST_GAP_S``, are read as FSK too, by clusters of those that
   start together, or alone where their bins stayed active
   (``FSK_ACTIVE``), as a track that a noise blip began, or that the
   transmission before joined in the same bins, starts too early.
3. ``cut``: a ``Candidate``, the band of a signal's samples brought to
   0 Hz at a rate its modulation's shortest element needs, by a
   decimating filter (``decimate``) or, where it would keep one sample in
   two or more, from the samples' transform, its edges tapered. Each
   candidate is read as its modulation (``ook_runs``, ``fsk_runs``): the
   envelope against a threshold halfway between its level and the floor,
   or the phase's step between samples against the midpoint of the two
   tones that its histogram shows, which follows a carrier off the
   channel's centre. The crossings are placed between samples, and runs
   shorter than a third of the shortest element are merged into their
   neighbours.
4. ``Runs``: the levels, 1 for a pulse (the carrier on, or the higher
   tone) and 0 for a gap, -1 where an FSK candidate's carrier is absent,
   and their durations in seconds.
5. The slicers, each given a protocol's timings: ``Pwm`` (a short or long
   pulse), ``Ppm`` (a short or long gap), ``Manchester`` (each bit the
   level of its first half), ``Nrz`` (a run's length in bits), each
   giving rows of bits split at a long gap, as a frame repeated within a
   transmission gives rows that should agree.
6. The checks: sums, XOR, CRC-8 and CRC-16 with their polynomial and
   initial value, from byte tables, and Wireless M-Bus's 3-of-6 coding.

A protocol (``Protocol``) declares its name, its family, its modulation,
its slicer, the function that reads its rows into readings, checking
them, and the channel's rate it needs; ``Chain`` tries every protocol of
a candidate's modulation on it, keeps the readings that a protocol
accepts, a frame read again within ``SAME_FRAME_S`` once, an OOK frame
read from one tone of an FSK frame read with it left out, and gives them
as ``Frame``s with their time, frequency and level. NumPy does the work over samples; Python goes
through tracks, signals, rows and fields.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ..dsp import hann, lowpass, smooth_numbers

OOK = "OOK"
FSK = "FSK"
TILE_S = 256e-6             # the spectrogram's tiles, a power of two of samples about this long
CELL_DB = 10.0              # a cell this far above its bin's noise is active, with a neighbour in frequency
SPLASH_DB = 25.0            # nor if this far under the strongest cell in groups of bins nearby,
SPLASH_HZ = 40_000.0        # each this wide at most
FLOOR_PERCENTILE = 20.0     # each bin's noise follows this percentile of the tiles pooled
FLOOR_SHARE = -math.log(1 - FLOOR_PERCENTILE / 100)     # that percentile's share of the mean, for noise
FLOOR_RISE = 0.05           # the noise rises this share of the way each time FLOOR_TILES tiles are pooled
FLOOR_FALL = 0.5            # and falls this share
FLOOR_TILES = 512           # the tiles of the latest blocks pooled, this many at least: about 0.13 s
SLOT_TILES = 32             # the tracks are followed over slots of this many tiles
MIN_TILES = 3               # a signal is active in this many tiles at least
CORE_SLOTS = 4              # a track's core is found again every so many slots
CORE_SHARE = 0.25           # its band: the bins active in this share of the tiles of its busiest bin
GAP_S = 0.04                # a signal ends after this long without an active tile: past EV1527's preamble
LONGEST_S = 1.2             # or once it lasts this long
MARGIN_S = 0.002            # samples kept before and after a signal's active tiles
SOLID_DB = 6.0              # a solid piece's band holds this much over its noise in every tile
PIECE_SHARE = 0.8           # its band: the bins over SOLID_DB in this share of its tiles at least
SOLID_S = 2.5e-3            # a solid piece lasts this long at least, past a remote's longest pulse
FSK_LONGEST_S = 0.25        # and this long at most, as every FSK frame of the ISM bands does
CLUSTER_TILES = 4           # solid pieces whose starts lie this close may be one FSK signal's tones,
CLUSTER_DB = 8.0            # those within this of the strongest's level
FSK_NARROWEST_HZ = 16_000.0  # a cluster's tones span this at least
CLUSTER_SPAN_HZ = 320_000.0  # whose outer edges lie within this: Wireless M-Bus T1's widest
FSK_ACTIVE = 0.9            # a burst alone active this share of its span at least may hold both FSK tones
BURST_GAP_S = 0.005         # a signal's bursts part at a gap this long: past NRZ's longest run of one tone
FSK_MARGIN = 0.25           # an FSK candidate's band is widened by this share of its tones' on each side
OOK_WIDEST_HZ = 36_000.0    # an OOK candidate's band at most
TAPER_HZ = 2000.0           # a candidate's band is widened by this on each side
NEIGHBOUR_HZ = 14_000.0     # a decimating filter rejects what lies this far beyond the band
DECIMATOR_DB = 45.0         # by this much
DECIMATE_PIECE = 8192       # a decimating filter's outputs computed this many at a time
TWO_STEPS = 4               # a factor twice this at least is split, the second step this one
MIN_ROW_BITS = 8            # rows shorter than this are left out
GLITCH = 1 / 3              # runs shorter than this share of the shortest element merge away
SAME_FRAME_S = 1.5          # a frame read again within this is the same: past LONGEST_S and GAP_S
TONE_KEYED_S = 0.001        # an OOK frame starting this close to an FSK frame is one of its tones keyed
SAMPLES_PER_ELEMENT = 6.0   # a candidate's rate gives its shortest element at least this many samples
_FAST = smooth_numbers(1 << 24)


def fast_length(count: int) -> int:
    """The smallest length at least ``count`` that NumPy transforms quickly."""
    return _FAST[bisect.bisect_left(_FAST, count)]


# Signals ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Piece:
    """A solid piece of a signal, where its carrier stays, as FSK's does:
    its first and last tiles, its strongest cell over its bin's noise, in
    decibels, and its band's edges in hertz from the channel's centre."""

    first_tile: int
    last_tile: int
    level_db: float
    low_hz: float
    high_hz: float


@dataclass(frozen=True)
class Burst:
    """A stretch of a signal's tiles where its bins were active without a
    gap of ``BURST_GAP_S``, as a track that a noise blip began, or that
    the previous transmission in the same bins joined within ``GAP_S``,
    holds several: its first and last tiles and the share of its tiles
    where those bins were active."""

    first_tile: int
    last_tile: int
    activity: float


@dataclass(frozen=True)
class Keyed:
    """Where a signal would be read as on-off keying: the band within
    ``OOK_WIDEST_HZ`` of its busiest bin, as several signals that a busy
    channel joins would make a wide band, its edges in hertz from the
    channel's centre, and the tiles where that band was active."""

    low_hz: float
    high_hz: float
    first_tile: int
    last_tile: int


@dataclass(frozen=True)
class Signal:
    """A signal found in the channel: its samples from ``start``, in
    samples since the finder's first, ``MARGIN_S`` before and after it
    included, at ``rate_hz``; its band's edges in hertz from the channel's
    centre; its strongest cell over its bin's noise, in decibels; the share
    of the tiles of its span where it was active; its span in tiles; its
    solid pieces; where it would be read as on-off keying; and its
    bursts."""

    samples: np.ndarray
    start: int
    rate_hz: float
    low_hz: float
    high_hz: float
    level_db: float
    activity: float
    first_tile: int
    last_tile: int
    pieces: tuple[Piece, ...] = ()
    keyed: Keyed | None = None
    bursts: tuple[Burst, ...] = ()

    @property
    def time_s(self) -> float:
        return self.start / self.rate_hz

    @property
    def duration_s(self) -> float:
        return len(self.samples) / self.rate_hz

    @property
    def centre_hz(self) -> float:
        return (self.low_hz + self.high_hz) / 2


class _Rows:
    """The rows of an array from ``start`` on, numbered since the first:
    each block appended in place and the oldest rows let go, the storage
    doubled or compacted when full, so that a block costs its own length
    alone, never the whole of what is kept."""

    def __init__(self, shape: tuple[int, ...], dtype: Any) -> None:
        self._data = np.zeros((4096, *shape), dtype)
        self._first = 0             # the first row kept, in the storage
        self._length = 0
        self.start = 0

    @property
    def end(self) -> int:
        return self.start + self._length

    def view(self) -> np.ndarray:
        return self._data[self._first:self._first + self._length]

    def append(self, rows: np.ndarray) -> None:
        count = len(rows)
        if self._first + self._length + count > len(self._data):
            kept = self.view()
            if 2 * (self._length + count) > len(self._data):
                self._data = np.zeros((2 * (self._length + count), *self._data.shape[1:]), self._data.dtype)
            self._data[:self._length] = kept.copy()
            self._first = 0
        self._data[self._first + self._length:self._first + self._length + count] = rows
        self._length += count

    def keep_from(self, row: int) -> None:
        drop = min(row - self.start, self._length)
        if drop > 0:
            self._first += drop
            self._length -= drop
            self.start += drop


class _Track:
    """A signal being followed: its latest slot's bins, from ``low`` to
    before ``high``; how many slots each bin of the channel was active in,
    and its core, the bins around the busiest active often enough, a
    keyed carrier's edges splashing wider at times; its first and latest
    active slots."""

    def __init__(self, low: int, high: int, slot: int, bins: int) -> None:
        self.low, self.high = low, high
        self.counts = np.zeros(bins, np.int32)
        self.counts[low:high] = 1
        self.core_low, self.core_high = low, high
        self.first = self.last = slot

    def add(self, low: int, high: int, slot: int) -> None:
        if self.last == slot:
            self.low, self.high = min(self.low, low), max(self.high, high)
        else:
            self.low, self.high, self.last = low, high, slot
        self.counts[low:high] += 1

    def find_core(self) -> None:
        peak = int(np.argmax(self.counts))
        rare = self.counts < CORE_SHARE * self.counts[peak]
        below = np.flatnonzero(rare[:peak])
        above = np.flatnonzero(rare[peak:])
        self.core_low = int(below[-1]) + 1 if len(below) else 0
        self.core_high = peak + int(above[0]) if len(above) else len(self.counts)


class SignalFinder:
    """Signals in a stream of complex samples, block after block, by their
    spectrogram: tiles of ``TILE_S``, each bin against its own noise,
    which follows the quieter tiles; a signal is the bins active together
    over slots of ``SLOT_TILES`` tiles, followed while it lasts and closed
    after a gap longer than any protocol's (``GAP_S``), or once it lasts
    ``LONGEST_S``."""

    def __init__(self, rate_hz: float) -> None:
        self.rate_hz = float(rate_hz)
        self.tile = 1 << max(4, round(math.log2(TILE_S * rate_hz)))
        self.bin_hz = self.rate_hz / self.tile
        self.window = hann(self.tile)
        self.threshold = 10 ** (CELL_DB / 10)
        # Groups of bins a power of two wide, at most SPLASH_HZ.
        self.splash = min(self.tile, 1 << max(0, int(math.log2(max(1.0, SPLASH_HZ / self.bin_hz)))))
        self.splash_ratio = 10 ** (SPLASH_DB / 10)
        self.solid = 10 ** (SOLID_DB / 10)
        slot_s = SLOT_TILES * self.tile / self.rate_hz
        self.gap = max(1, math.ceil(GAP_S / slot_s))                # in slots
        self.longest = max(self.gap + 1, round(LONGEST_S / slot_s))
        self.margin = round(MARGIN_S * rate_hz)
        self.floor: np.ndarray | None = None    # each bin's mean noise power in a tile
        self._samples = _Rows((), np.complex64)     # numbered since the first
        self._power = _Rows((self.tile,), np.float32)    # tiles, numbered since the first
        self._active = _Rows((self.tile,), bool)
        self._tiles = 0                     # the tiles computed
        self._slots = 0                     # the slots followed
        self._open: list[_Track] = []
        self._pooled: list[np.ndarray] = []
        self._pooled_tiles = 0
        self._settled = False       # the noise known from FLOOR_TILES tiles at least

    def process(self, samples: np.ndarray) -> list[Signal]:
        """The signals that end within these samples."""
        self._samples.append(np.asarray(samples, np.complex64))
        count = self._samples.end // self.tile - self._tiles
        if count > 0:
            first = self._tiles * self.tile - self._samples.start
            block = self._samples.view()[first:first + count * self.tile].reshape(count, self.tile) * self.window
            spectra = np.fft.fft(block.astype(np.complex128), axis=1)     # faster than single precision
            power = np.fft.fftshift((spectra.real ** 2 + spectra.imag ** 2).astype(np.float32), axes=1)
            self._follow_floor(power)
            assert self.floor is not None
            above = power > self.floor * self.threshold
            if not self._settled and self._pooled_tiles < FLOOR_TILES // 4:
                above[:] = False    # nothing found against the noise of a few tiles
            # Nor in the splash of a strong carrier nearby, its keyed edges spreading wide.
            # The strongest cell nearby: in its group of bins and the two groups beside it.
            groups = power.reshape(count, -1, self.splash).max(axis=2)
            nearby = groups.copy()
            np.maximum(nearby[:, 1:], groups[:, :-1], out=nearby[:, 1:])
            np.maximum(nearby[:, :-1], groups[:, 1:], out=nearby[:, :-1])
            above &= power * self.splash_ratio > np.repeat(nearby, self.splash, axis=1)
            # A cell counts with a neighbour in frequency: noise rarely gives two.
            beside = np.zeros_like(above)
            beside[:, 1:] |= above[:, :-1]
            beside[:, :-1] |= above[:, 1:]
            self._power.append(power)
            self._active.append(above & beside)
            self._tiles += count
        signals = self._follow()
        self._trim()
        return signals

    def _follow_floor(self, power: np.ndarray) -> None:
        """Each bin's noise, from the tiles of the latest blocks, once
        ``FLOOR_TILES`` of them are pooled; at the start, from every tile
        seen so far, until that many are."""
        self._pooled.append(power)
        self._pooled_tiles += len(power)
        if self._settled and self._pooled_tiles < FLOOR_TILES:
            return
        pooled = np.concatenate(self._pooled) if len(self._pooled) > 1 else power
        first = not self._settled
        if self._pooled_tiles >= FLOOR_TILES:
            self._pooled, self._pooled_tiles, self._settled = [], 0, True
        else:
            self._pooled = [pooled]
        pooled = pooled[::2] if len(pooled) >= 2 * FLOOR_TILES // 4 else pooled    # every other tile is enough
        rank = int(len(pooled) * FLOOR_PERCENTILE / 100)
        quiet = np.partition(pooled, rank, axis=0)[rank] / FLOOR_SHARE
        if first:
            self.floor = quiet.astype(np.float32)
            return
        rate = np.where(quiet < self.floor, FLOOR_FALL, FLOOR_RISE)
        self.floor = (self.floor + rate * (quiet - self.floor)).astype(np.float32)

    def _follow(self) -> list[Signal]:
        """The slots that the tiles complete, their stretches of active
        bins joined to the tracks they touch; the tracks that end."""
        count = self._tiles // SLOT_TILES - self._slots
        if count <= 0:
            return []
        first = self._slots * SLOT_TILES - self._active.start
        slots = self._active.view()[first:first + count * SLOT_TILES].reshape(count, SLOT_TILES,
                                                                             self.tile).any(axis=1)
        edges = np.diff(np.pad(slots.astype(np.int8), ((0, 0), (1, 1))), axis=1)
        rows, lows = np.nonzero(edges == 1)
        highs = np.nonzero(edges == -1)[1]
        bounds = np.searchsorted(rows, np.arange(count + 1))
        signals: list[Signal] = []
        bins = self.tile
        for index in range(count):
            slot = self._slots + index
            touched: list[_Track] = []
            for low, high in zip(lows[bounds[index]:bounds[index + 1]].tolist(),
                                 highs[bounds[index]:bounds[index + 1]].tolist()):
                # A stretch joins the track whose core it overlaps most, or failing that whose
                # latest slot's bins, never two tracks, as the splash of a keyed carrier's edges
                # would chain every signal of a busy channel: the core first, which that
                # splash leaves where it was.
                best, overlap = None, -1
                for track in self._open:
                    shared = ((high if high < track.core_high else track.core_high)
                              - (low if low > track.core_low else track.core_low))
                    if shared >= 0:
                        shared += bins
                    else:
                        shared = ((high if high < track.high else track.high)
                                  - (low if low > track.low else track.low))
                    if shared > overlap:
                        best, overlap = track, shared
                if best is None:
                    best = _Track(low, high, slot, self.tile)
                    self._open.append(best)
                else:
                    best.add(low, high, slot)
                touched.append(best)
            for track in touched:
                if slot % CORE_SLOTS == 0 or track.first == slot:
                    track.find_core()
            ended = [track for track in self._open
                     if slot - track.last > self.gap or slot - track.first >= self.longest]
            for track in ended:
                self._open.remove(track)
                track.find_core()
                # A track that a stretch began beside another, on the same core, rejoins it.
                same = next((other for other in self._open
                             if min(track.core_high, other.core_high) > max(track.core_low, other.core_low)
                             and other.first <= track.last + self.gap
                             and max(other.last, track.last) - min(other.first, track.first) < self.longest), None)
                if same is not None:
                    same.counts += track.counts
                    same.first = min(same.first, track.first)
                    same.find_core()
                    continue
                signal = self._signal(track)
                if signal is not None:
                    signals.append(signal)
        self._slots += count
        return signals

    def _signal(self, track: _Track) -> Signal | None:
        first = track.first * SLOT_TILES - self._active.start
        last = (track.last + 1) * SLOT_TILES - self._active.start
        low, high = track.core_low, track.core_high
        active = self._active.view()[first:last, low:high].any(axis=1)
        tiles = np.flatnonzero(active)
        if len(tiles) < MIN_TILES:
            return None
        first_tile = track.first * SLOT_TILES + int(tiles[0])
        last_tile = track.first * SLOT_TILES + int(tiles[-1])
        assert self.floor is not None
        power = self._power.view()[first + int(tiles[0]):first + int(tiles[-1]) + 1, low:high]
        level = float(np.max(power / self.floor[low:high]))
        start = max(self._samples.start, first_tile * self.tile - self.margin)
        end = min(self._samples.end, (last_tile + 1) * self.tile + self.margin)
        samples = self._samples.view()[start - self._samples.start:end - self._samples.start].copy()
        half = self.tile // 2
        return Signal(samples, start, self.rate_hz,
                      (low - half - 0.5) * self.bin_hz, (high - 1 - half + 0.5) * self.bin_hz,
                      10 * math.log10(max(level, 1e-12)),
                      float(active[tiles[0]:tiles[-1] + 1].mean()), first_tile, last_tile,
                      self._pieces(tiles, first, track.first * SLOT_TILES, low, high),
                      self._keyed(first, last, track.first * SLOT_TILES, low, high),
                      self._bursts(active, tiles, track.first * SLOT_TILES))

    def _bursts(self, active: np.ndarray, tiles: np.ndarray, origin: int) -> tuple[Burst, ...]:
        """A signal's bursts (``Burst``) from its ``active`` tiles, the
        first of which is tile ``origin``, those of ``MIN_TILES`` active
        tiles at least."""
        gap = max(1, round(BURST_GAP_S * self.rate_hz / self.tile))
        parts = np.flatnonzero(np.diff(tiles) > gap)
        bursts = []
        for begin, end in zip(np.concatenate(([0], parts + 1)).tolist(),
                              np.concatenate((parts, [len(tiles) - 1])).tolist()):
            if end - begin + 1 < MIN_TILES:
                continue
            first, last = int(tiles[begin]), int(tiles[end])
            bursts.append(Burst(origin + first, origin + last, float(active[first:last + 1].mean())))
        return tuple(bursts)

    def _keyed(self, first: int, last: int, origin: int, low: int, high: int) -> Keyed:
        """Where a signal over the kept tiles ``first`` to ``last``, the
        first of which is tile ``origin``, and over the bins ``low`` to
        ``high`` would be read as on-off keying: ``OOK_WIDEST_HZ`` at most
        around its strongest bin, the one whose power over its own noise,
        summed over those tiles, is the highest, over the tiles where
        those bins were active, as a long signal that a busy channel joins
        holds a keyed carrier over a part of it alone. Never around its
        busiest bin: a strong keyed carrier's edges splash across the
        whole channel, every bin of which is then active as often as the
        carrier's own, but far weaker."""
        widest = max(1, round(OOK_WIDEST_HZ / self.bin_hz))
        if high - low > widest:
            assert self.floor is not None
            # In double precision, a floor of zeros, which stretches of zeros in the samples give, kept above zero.
            noise = np.maximum(self.floor[low:high].astype(np.float64), np.finfo(np.float32).tiny)
            peak = low + int(np.argmax((self._power.view()[first:last, low:high] / noise).sum(axis=0)))
            low = max(low, min(peak - widest // 2, high - widest))
            high = low + widest
        tiles = np.flatnonzero(self._active.view()[first:last, low:high].any(axis=1))
        half = self.tile // 2
        return Keyed((low - half - 0.5) * self.bin_hz, (high - 1 - half + 0.5) * self.bin_hz,
                     origin + int(tiles[0]) if len(tiles) else origin,
                     origin + int(tiles[-1]) if len(tiles) else origin + last - first - 1)

    def _pieces(self, tiles: np.ndarray, first: int, origin: int, low: int, high: int) -> tuple[Piece, ...]:
        """The solid pieces of a signal whose active ``tiles`` are counted
        from the kept tile ``first``, which is tile ``origin``: the tiles
        where its band's power stays ``SOLID_DB`` over the band's noise
        without a break, as a keyed carrier's gaps hold none."""
        assert self.floor is not None
        power = self._power.view()[first + int(tiles[0]):first + int(tiles[-1]) + 1, low:high]
        on = power.sum(axis=1) > self.solid * float(self.floor[low:high].sum())
        edges = np.flatnonzero(np.diff(np.concatenate(([0], on.astype(np.int8), [0]))))
        starts, ends = edges[::2], edges[1::2] - 1
        lengths = ends - starts + 1
        keep = (lengths >= SOLID_S * self.rate_hz / self.tile) & (lengths <= FSK_LONGEST_S * self.rate_hz / self.tile)
        pieces = []
        offset = int(tiles[0])
        for begin, end in zip(starts[keep].tolist(), ends[keep].tolist()):
            level = float(np.max(power[begin:end + 1] / self.floor[low:high]))
            band = self._piece_band(first + offset + begin, first + offset + end + 1, low, high)
            if band is None:
                continue
            band_low, band_high = band
            half = self.tile // 2
            pieces.append(Piece(origin + offset + begin, origin + offset + end, 10 * math.log10(max(level, 1e-12)),
                                (band_low - half - 0.5) * self.bin_hz, (band_high - 1 - half + 0.5) * self.bin_hz))
        return tuple(pieces)

    def _piece_band(self, begin: int, end: int, low: int, high: int) -> tuple[int, int] | None:
        """A solid piece's bins during its kept tiles ``begin`` to ``end``:
        those active in nearly all of them, as an FSK signal's tones are
        and a keyed carrier's are not, in stretches that reach the
        signal's own bins, ``low`` to ``high``, within ``CLUSTER_DB`` of
        the strongest and ``CLUSTER_SPAN_HZ`` together; None without any:
        keyed carriers that overlap, each on and off, are no solid
        piece."""
        assert self.floor is not None
        cells = self._power.view()[begin:end] / self.floor
        solid = (cells > self.solid).mean(axis=0) >= PIECE_SHARE
        if not solid[low:high].any():
            return None
        edges = np.flatnonzero(np.diff(np.concatenate(([0], solid.astype(np.int8), [0]))))
        levels = cells.mean(axis=0)
        stretches = [(float(levels[first:last].max()), first, last)
                     for first, last in zip(edges[::2].tolist(), edges[1::2].tolist()) if first < high and low < last]
        strongest = max(level for level, first, last in stretches)
        span = round(CLUSTER_SPAN_HZ / self.bin_hz)
        band_low, band_high = self.tile, 0
        for level, first, last in sorted(stretches, reverse=True):
            if level * 10 ** (CLUSTER_DB / 10) < strongest:
                break
            if max(band_high, last) - min(band_low, first) <= span:
                band_low, band_high = min(band_low, first), max(band_high, last)
        return band_low, band_high

    @property
    def horizon(self) -> int:
        """The tile before which every signal has ended: none still
        followed began before it."""
        return min([track.first for track in self._open] + [self._slots]) * SLOT_TILES

    def _trim(self) -> None:
        keep = min([track.first for track in self._open] + [self._slots]) * SLOT_TILES
        self._power.keep_from(keep)
        self._active.keep_from(keep)
        self._samples.keep_from(keep * self.tile - self.margin)


# Candidates -------------------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    """A band cut from one signal, or from two that may be one FSK
    signal's tones: its complex samples at ``rate_hz``, its first sample's
    time in seconds since the finder's first, its centre in hertz from the
    channel's, and its level in decibels."""

    samples: np.ndarray
    rate_hz: float
    time_s: float
    centre_hz: float
    level_db: float


_TAPS: dict[tuple[float, int, int, int], np.ndarray] = {}


def _decimator(rate_hz: float, factor: int, passband_hz: float, stop_hz: float | None = None) -> np.ndarray:
    """A low-pass filter's taps that keep ``passband_hz`` on each side of
    the centre and reject from ``stop_hz``: by default what lies
    ``NEIGHBOUR_HZ`` beyond the passband, or would alias at ``rate_hz /
    factor``; kept for each such filter."""
    if stop_hz is None:
        stop_hz = min(passband_hz + NEIGHBOUR_HZ, rate_hz / factor - passband_hz)
    key = (rate_hz, factor, round(passband_hz), round(stop_hz))
    taps = _TAPS.get(key)
    if taps is None:
        taps = lowpass((passband_hz + stop_hz) / 2, stop_hz - passband_hz, rate_hz, DECIMATOR_DB)
        if len(_TAPS) > 64:
            _TAPS.clear()
        _TAPS[key] = taps
    return taps


def decimate(samples: np.ndarray, rate_hz: float, centre_hz: float, taps: np.ndarray,
             factor: int) -> tuple[np.ndarray, float]:
    """The samples brought from ``centre_hz`` to 0 Hz, filtered by
    ``taps`` and kept one in ``factor``: each tap, turned by its place's
    share of the shift, over the samples it meets, one in ``factor``,
    ``DECIMATE_PIECE`` outputs at a time, then each output turned by its
    own; in a single thread, as NumPy's
    matrix product would take every core for little. The output and the
    delay of its first sample, in seconds."""
    count = (len(samples) - len(taps)) // factor + 1
    if count < 1:
        return np.zeros(0, np.complex64), 0.0
    turn = -2j * math.pi * centre_hz / rate_hz
    turned = (taps * np.exp(turn * np.arange(len(taps)))).astype(np.complex64)
    output = np.zeros(count, np.complex64)
    scratch = np.empty(min(count, DECIMATE_PIECE), np.complex64)
    # Piece by piece, each tap's samples staying in the processor's cache for the next.
    for begin in range(0, count, DECIMATE_PIECE):
        size = min(DECIMATE_PIECE, count - begin)
        piece, products = output[begin:begin + size], scratch[:size]
        first, stop = begin * factor, begin * factor + (size - 1) * factor + 1
        for index, tap in enumerate(turned):
            np.multiply(samples[first + index:stop + index:factor], tap, out=products)
            piece += products
    output *= np.exp(turn * factor * np.arange(count)).astype(np.complex64)
    return output, (len(taps) - 1) / 2 / rate_hz


def cut(samples: np.ndarray, rate_hz: float, time_s: float, low_hz: float, high_hz: float,
        wanted_hz: float, level_db: float) -> Candidate:
    """The band from ``low_hz`` to ``high_hz`` of samples that start at
    ``time_s``, widened by ``TAPER_HZ`` on each side, at a rate of
    ``wanted_hz`` at least, where what lies ``NEIGHBOUR_HZ`` beyond the
    band aliases outside it: by a decimating filter where it keeps one
    sample in three or fewer, otherwise from the samples' transform, its
    edges tapered."""
    low_hz -= TAPER_HZ
    high_hz += TAPER_HZ
    centre_hz = (low_hz + high_hz) / 2
    width = high_hz - low_hz
    factor = int(rate_hz // max(wanted_hz, width + NEIGHBOUR_HZ))
    if factor >= 3:
        # A large factor in two steps: a short filter first, the sharp one at a lower rate.
        first = factor // TWO_STEPS if factor >= 2 * TWO_STEPS else 1
        delay = 0.0
        if first > 1:
            taps = _decimator(rate_hz, first, width / 2, rate_hz / first - width / 2)
            samples, delay = decimate(samples, rate_hz, centre_hz, taps, first)
            rate_hz, centre_hz, factor = rate_hz / first, 0.0, factor // first
        taps = _decimator(rate_hz, factor, width / 2)
        output, second = decimate(samples, rate_hz, centre_hz, taps, factor)
        return Candidate(output, rate_hz / factor, time_s + delay + second, (low_hz + high_hz) / 2, level_db)
    length = fast_length(len(samples))
    transform = np.fft.fft(samples.astype(np.complex128), length)
    bin_hz = rate_hz / length
    wanted = max(1.25 * width, wanted_hz)
    size = min(length, fast_length(math.ceil(wanted / bin_hz)))
    centre_bin = round(centre_hz / bin_hz)
    half = size // 2
    offsets = np.arange(-half, size - half)
    frequencies = (centre_bin + offsets) * bin_hz
    gain = np.clip(np.minimum(frequencies - low_hz, high_hz - frequencies) / TAPER_HZ, 0.0, 1.0)
    gain = 0.5 - 0.5 * np.cos(np.pi * gain)
    picked = transform[(centre_bin + offsets) % length] * gain
    output = np.fft.ifft(np.fft.ifftshift(picked)) * (size / length)
    output = output[:math.ceil(len(samples) * size / length)]
    return Candidate(output, rate_hz * size / length, time_s, centre_bin * bin_hz, level_db)


# Runs -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Runs:
    """A candidate read one way: ``levels``, 1 for a pulse, 0 for a gap,
    -1 where an FSK signal's carrier is absent; ``durations`` in seconds;
    the first run starts ``start_s`` after the candidate's start."""

    levels: np.ndarray
    durations: np.ndarray
    start_s: float = 0.0

    def __len__(self) -> int:
        return len(self.levels)


def _moving_average(values: np.ndarray, width: int) -> np.ndarray:
    if width <= 1:
        return values
    sums = np.cumsum(np.concatenate(([0.0], values)))
    smoothed = (sums[width:] - sums[:-width]) / width
    pad = width - 1
    return np.concatenate((np.full(pad // 2, smoothed[0]), smoothed, np.full(pad - pad // 2, smoothed[-1])))


def runs_of(signal: np.ndarray, threshold: float, rate_hz: float, absent: np.ndarray | None = None,
            shortest_s: float = 0.0) -> Runs:
    """The runs of ``signal`` above (1) and below (0) ``threshold``, their
    edges placed between samples, -1 where ``absent``; runs shorter than
    ``GLITCH`` of ``shortest_s`` merged into their neighbours."""
    count = len(signal)
    if count < 2:
        return Runs(np.zeros(0, np.int8), np.zeros(0))
    states = (signal > threshold).astype(np.int8)
    if absent is not None:
        states[absent] = -1
    changes = np.flatnonzero(states[1:] != states[:-1])
    # Each change placed where the signal crosses the threshold, between its two samples.
    before, after = signal[changes], signal[changes + 1]
    step = after - before
    crossing = changes + np.where(np.abs(step) > 1e-12, np.clip((threshold - before) / np.where(step == 0, 1, step),
                                                                0.0, 1.0), 0.5)
    if absent is not None:
        # The carrier's coming and going are placed at the sample.
        either = (states[changes] == -1) | (states[changes + 1] == -1)
        crossing = np.where(either, changes + 0.5, crossing)
    edges = np.concatenate(([0.0], crossing + 0.5, [float(count)]))
    levels = np.concatenate((states[changes], states[-1:]))
    durations = np.diff(edges) / rate_hz
    return merge_glitches(Runs(levels, durations), shortest_s * GLITCH)


def merge_glitches(runs: Runs, shortest_s: float) -> Runs:
    """Runs shorter than ``shortest_s`` taken into the run before them, and
    runs of the same level then joined."""
    levels, durations = runs.levels, runs.durations
    if not len(levels) or shortest_s <= 0:
        return runs
    keep = durations >= shortest_s
    keep[0] = True
    groups = np.cumsum(keep) - 1
    durations = np.bincount(groups, weights=durations)
    levels = levels[keep]
    joined = np.concatenate(([True], levels[1:] != levels[:-1]))
    groups = np.cumsum(joined) - 1
    return Runs(levels[joined], np.bincount(groups, weights=durations), runs.start_s)


def _quantiles(values: np.ndarray, shares: tuple[float, ...]) -> list[float]:
    """The values at these shares of their order, the nearest ranks, at
    the cost of one partial sort."""
    ranks = [min(len(values) - 1, round(share * (len(values) - 1))) for share in shares]
    ordered = np.partition(values, ranks)
    return [float(ordered[rank]) for rank in ranks]


def ook_runs(candidate: Candidate, shortest_s: float) -> Runs:
    """The candidate's envelope against the midpoint between its level and
    the floor."""
    if len(candidate.samples) < 4:
        return Runs(np.zeros(0, np.int8), np.zeros(0))
    envelope = np.abs(candidate.samples)
    width = max(1, round(candidate.rate_hz * shortest_s / 4))
    envelope = _moving_average(envelope, width)
    low, high = _quantiles(envelope, (0.1, 0.99))
    if high <= 2 * low:
        return Runs(np.zeros(0, np.int8), np.zeros(0))
    runs = runs_of(envelope, (high + low) / 2, candidate.rate_hz, shortest_s=shortest_s)
    return _from_first_pulse(runs)


def fsk_runs(candidate: Candidate, shortest_s: float) -> Runs:
    """The candidate's frequency, where its carrier is present, against the
    midpoint of the two tones that its histogram shows; -1 where the
    carrier is absent."""
    samples = candidate.samples
    if len(samples) < 4:
        return Runs(np.zeros(0, np.int8), np.zeros(0))
    rate = candidate.rate_hz
    width = max(1, round(rate * shortest_s / 4))
    envelope = _moving_average(np.abs(samples), max(width, round(rate * shortest_s)))
    low, high = _quantiles(envelope, (0.1, 0.99))
    present = envelope > (high + low) / 2 if high > 2 * low else np.ones(len(samples), bool)
    step = np.angle(samples[1:] * np.conj(samples[:-1])) * (rate / (2 * math.pi))
    step = _moving_average(np.concatenate((step, step[-1:])), width)
    tones = step[present]
    if len(tones) < 8:
        return Runs(np.zeros(0, np.int8), np.zeros(0))
    lower, upper = _quantiles(tones, (0.1, 0.9))
    for _ in range(6):         # two means of the frequencies seen
        middle = (lower + upper) / 2
        below, over = tones[tones <= middle], tones[tones > middle]
        if not len(below) or not len(over):
            return Runs(np.zeros(0, np.int8), np.zeros(0))
        lower, upper = float(below.mean()), float(over.mean())
    spread = float(np.std(np.concatenate((below - lower, over - upper))))
    if upper - lower < 3 * spread:
        return Runs(np.zeros(0, np.int8), np.zeros(0))
    runs = runs_of(step, (lower + upper) / 2, rate, absent=~present, shortest_s=shortest_s)
    return _within_carrier(runs)


def _from_first_pulse(runs: Runs) -> Runs:
    """The runs from the first pulse on, the candidate's noise before it left
    out; the last gap, whose end the candidate's end makes, kept."""
    pulses = np.flatnonzero(runs.levels == 1)
    if not len(pulses):
        return Runs(np.zeros(0, np.int8), np.zeros(0))
    first = int(pulses[0])
    return Runs(runs.levels[first:], runs.durations[first:], runs.start_s + float(runs.durations[:first].sum()))


def _within_carrier(runs: Runs) -> Runs:
    """The runs from the carrier's first coming to its last going."""
    present = np.flatnonzero(runs.levels >= 0)
    if not len(present):
        return Runs(np.zeros(0, np.int8), np.zeros(0))
    first, last = int(present[0]), int(present[-1])
    return Runs(runs.levels[first:last + 1], runs.durations[first:last + 1],
                runs.start_s + float(runs.durations[:first].sum()))


# Slicers ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Row:
    """A row of bits, 0 and 1, and when its first bit starts, in seconds
    after the candidate's start."""

    bits: np.ndarray
    start_s: float

    def __len__(self) -> int:
        return len(self.bits)

    def bytes(self, offset: int = 0, count: int | None = None) -> bytes:
        """The bits from ``offset``, ``count`` of them or all, most
        significant first, the last byte padded with zeros."""
        bits = self.bits[offset:] if count is None else self.bits[offset:offset + count]
        return np.packbits(bits.astype(np.uint8)).tobytes()


def _starts(runs: Runs) -> np.ndarray:
    return runs.start_s + np.concatenate(([0.0], np.cumsum(runs.durations)[:-1]))


def _stretches(breaks: np.ndarray, ends: np.ndarray, length: int, shortest: int) -> list[tuple[int, int]]:
    """The stretches between breaks, each from 0 or after a break to
    ``ends``, the end that each break gives, or to ``length``: those
    ``shortest`` long at least, found at once, as noise breaks a slicer's
    runs at almost every one."""
    firsts = np.concatenate(([0], breaks + 1))
    lasts = np.concatenate((ends, [length]))
    keep = lasts - firsts >= shortest
    return list(zip(firsts[keep].tolist(), lasts[keep].tolist()))


@dataclass(frozen=True)
class Pwm:
    """Pulse width: a short pulse 0 and a long one 1 (or the other way
    with ``long_is_one`` False), each within ``tolerance`` of its width;
    a gap longer than ``reset_s`` ends a row. With ``short_s`` None, the
    widths come from each candidate's pulses, the long one ``ratio`` times
    the short, the short within ``short_range_s``, and a row ends at a gap
    ``reset_units`` times the short."""

    short_s: float | None
    long_s: float | None
    reset_s: float | None
    tolerance: float = 0.35
    long_is_one: bool = True
    ratio: float = 3.0
    short_range_s: tuple[float, float] = (0.0, math.inf)
    reset_units: float = 8.0

    @property
    def shortest_s(self) -> float:
        return self.short_s if self.short_s is not None else self.short_range_s[0]

    def rows(self, runs: Runs) -> list[Row]:
        levels, durations = runs.levels, runs.durations
        starts = _starts(runs)
        pulses = np.flatnonzero(levels == 1)
        if not len(pulses):
            return []
        widths = durations[pulses]
        gaps = np.where(pulses + 1 < len(levels), durations[np.minimum(pulses + 1, len(levels) - 1)], np.inf)
        gaps[levels[np.minimum(pulses + 1, len(levels) - 1)] == -1] = np.inf
        short, long = self.short_s, self.long_s
        reset = self.reset_s
        if short is None:
            short = _short_width(widths, self.ratio, self.tolerance)
            if short is None or not self.short_range_s[0] <= short <= self.short_range_s[1]:
                return []
            long = short * self.ratio
            reset = short * self.reset_units
        assert long is not None and reset is not None
        is_short = np.abs(widths - short) <= self.tolerance * short
        is_long = np.abs(widths - long) <= self.tolerance * long
        bits = np.where(is_long, 1, 0) if self.long_is_one else np.where(is_short, 1, 0)
        valid = is_short | is_long
        ends = gaps > reset
        return _rows_from(bits, valid, ends, starts[pulses])


def _short_width(widths: np.ndarray, ratio: float, tolerance: float) -> float | None:
    """The short pulses' width in a candidate whose long pulses are ``ratio``
    times as long: of the widths seen, the one that, taken as the short,
    makes the most pulses either short or long within ``tolerance``."""
    if len(widths) < 4:
        return None
    trials = widths if len(widths) <= 64 else widths[np.linspace(0, len(widths) - 1, 64).astype(np.int64)]
    short = np.abs(widths[None, :] - trials[:, None]) <= tolerance * trials[:, None]
    long = np.abs(widths[None, :] - ratio * trials[:, None]) <= tolerance * ratio * trials[:, None]
    counts = (short | long).sum(axis=1) + 0.5 * short.any(axis=1)
    best = int(np.argmax(counts))
    chosen = widths[short[best]]
    return float(np.median(chosen)) if len(chosen) else None


def _rows_from(bits: np.ndarray, valid: np.ndarray, ends: np.ndarray, times: np.ndarray) -> list[Row]:
    """Rows of ``bits``, each ending after a bit whose ``ends`` is set or
    before an invalid one."""
    breaks = np.flatnonzero(ends | ~valid)
    return [Row(bits[first:last].astype(np.uint8), float(times[first]))
            for first, last in _stretches(breaks, breaks + valid[breaks], len(bits), MIN_ROW_BITS)]


@dataclass(frozen=True)
class Ppm:
    """Pulse position: a short gap after a pulse 0 and a long one 1, each
    within ``tolerance`` of its width; a gap longer than ``reset_s`` ends
    a row; the pulses within ``tolerance`` of ``pulse_s``."""

    pulse_s: float
    short_s: float
    long_s: float
    reset_s: float
    tolerance: float = 0.35

    @property
    def shortest_s(self) -> float:
        return min(self.pulse_s, self.short_s)

    def rows(self, runs: Runs) -> list[Row]:
        levels, durations = runs.levels, runs.durations
        starts = _starts(runs)
        gaps = np.flatnonzero(levels[1:] == 0) + 1
        gaps = gaps[levels[gaps - 1] == 1]
        if not len(gaps):
            return []
        widths = durations[gaps]
        pulse_ok = np.abs(durations[gaps - 1] - self.pulse_s) <= self.tolerance * self.pulse_s
        is_short = np.abs(widths - self.short_s) <= self.tolerance * self.short_s
        is_long = np.abs(widths - self.long_s) <= self.tolerance * self.long_s
        ends = widths > self.reset_s
        valid = (is_short | is_long) & pulse_ok
        # A gap that ends a row carries no bit, but its row keeps those before it.
        bits = np.where(is_long, 1, 0)
        breaks = np.flatnonzero(ends | ~valid)
        return [Row(bits[first:last].astype(np.uint8), float(starts[gaps[first] - 1]))
                for first, last in _stretches(breaks, breaks, len(bits), MIN_ROW_BITS)]


@dataclass(frozen=True)
class Manchester:
    """Manchester: each run one or two halves of ``half_s``, within
    ``tolerance``; each bit the level of its first half, the second its
    opposite. Both alignments are given: from the first run, and from
    the half before it. ``trim_s`` is how much shorter than their halves
    a transmitter makes its pulses (Oregon Scientific's)."""

    half_s: float
    tolerance: float = 0.35
    trim_s: float = 0.0

    @property
    def shortest_s(self) -> float:
        return self.half_s - self.trim_s

    def rows(self, runs: Runs) -> list[Row]:
        levels, durations = runs.levels, runs.durations
        if not len(levels):
            return []
        durations = durations + np.where(levels == 1, self.trim_s, -self.trim_s)
        halves = durations / self.half_s
        counts = np.rint(halves)
        valid = (levels >= 0) & (counts >= 1) & (counts <= 2) & (np.abs(halves - counts) <= self.tolerance)
        # A run longer than a bit, a gap or the carrier's coming before or after a frame,
        # still holds the half that the frame's first or last bit needs.
        long = (levels >= 0) & (halves > 2 + self.tolerance)
        counts = counts.astype(np.int64)
        starts = _starts(runs)
        rows: list[Row] = []
        breaks = np.flatnonzero(~valid)
        # Each run gives a bit at most, the two runs beside a stretch a half each.
        for first, index in _stretches(breaks, breaks, len(levels), MIN_ROW_BITS - 1):
            low = first - 1 if first > 0 and long[first - 1] else first
            high = index + 1 if index < len(levels) and long[index] else index
            if high - low >= 2:
                segment = counts[low:high].copy()
                if low < first:
                    segment[0] = 1
                if high > index:
                    segment[-1] = 1
                start = float(starts[first]) - (self.half_s if low < first else 0.0)
                rows += _manchester_rows(levels[low:high], segment, start, self.half_s)
        return rows


def _manchester_rows(levels: np.ndarray, counts: np.ndarray, start_s: float, half_s: float) -> list[Row]:
    """The bits of a stretch of halves, from either alignment, each up to
    its first pair of equal halves."""
    halves = np.repeat(levels, counts).astype(np.int8)
    rows: list[Row] = []
    for shift in (0, 1):
        sequence = np.concatenate(([1 - halves[0]], halves)) if shift else halves
        pairs = len(sequence) // 2
        if pairs < 2:
            continue
        first, second = sequence[0:2 * pairs:2], sequence[1:2 * pairs:2]
        broken = np.flatnonzero(first == second)
        end = int(broken[0]) if len(broken) else pairs
        if end >= 2:
            rows.append(Row(first[:end].astype(np.uint8), start_s - shift * half_s))
    return rows


@dataclass(frozen=True)
class Nrz:
    """Non-return to zero: each run a whole number of bits of ``bit_s``,
    the bit's length found again in each stretch from its runs within
    ``tolerance`` of one bit and ``spread`` of a bit beyond; a run longer
    than ``longest`` bits ends a row, and so does one that lies too far
    between two whole numbers of bits, which the row keeps, rounded, as
    the last run before the carrier stops, which the envelope's edge
    lengthens, would be lost with the frame's last bits."""

    bit_s: float
    tolerance: float = 0.12
    longest: int = 8
    spread: float = 0.5

    @property
    def shortest_s(self) -> float:
        return self.bit_s * (1 - self.tolerance)

    def rows(self, runs: Runs) -> list[Row]:
        levels, durations = runs.levels, runs.durations
        if len(levels) < 8:
            return []
        starts = _starts(runs)
        ones = durations[(durations > self.bit_s * (1 - self.tolerance) * (1 - self.spread))
                         & (durations < self.bit_s * (1 + self.tolerance) * (1 + self.spread))]
        if len(ones) < 8:
            return []
        bit = float(np.median(ones))
        counts = np.rint(durations / bit)
        closing = (levels >= 0) & (counts >= 1) & (counts <= self.longest)
        valid = closing & (np.abs(durations / bit - counts) <= 0.4)
        breaks = np.flatnonzero(~valid)
        return [Row(np.repeat(levels[first:last], counts[first:last].astype(np.int64)).astype(np.uint8),
                    float(starts[first]))
                for first, last in _stretches(breaks, breaks + closing[breaks], len(levels), MIN_ROW_BITS)]


Slicer = Pwm | Ppm | Manchester | Nrz


# Checks -----------------------------------------------------------------------------


def _crc8_table(polynomial: int) -> np.ndarray:
    table = np.zeros(256, np.uint8)
    for byte in range(256):
        value = byte
        for _ in range(8):
            value = ((value << 1) ^ polynomial) & 0xFF if value & 0x80 else (value << 1) & 0xFF
        table[byte] = value
    return table


def _crc16_table(polynomial: int) -> list[int]:
    table = []
    for byte in range(256):
        value = byte << 8
        for _ in range(8):
            value = ((value << 1) ^ polynomial) & 0xFFFF if value & 0x8000 else (value << 1) & 0xFFFF
        table.append(value)
    return table


_CRC8: dict[int, np.ndarray] = {}
_CRC16: dict[int, list[int]] = {}


def crc8(data: bytes, polynomial: int, initial: int = 0) -> int:
    """CRC-8, most significant bit first, without reflection or final XOR."""
    table = _CRC8.get(polynomial)
    if table is None:
        table = _CRC8[polynomial] = _crc8_table(polynomial)
    value = initial & 0xFF
    for byte in data:
        value = int(table[value ^ byte])
    return value


def crc16(data: bytes, polynomial: int, initial: int = 0) -> int:
    """CRC-16, most significant bit first, without reflection or final XOR."""
    table = _CRC16.get(polynomial)
    if table is None:
        table = _CRC16[polynomial] = _crc16_table(polynomial)
    value = initial & 0xFFFF
    for byte in data:
        value = ((value << 8) & 0xFFFF) ^ table[(value >> 8) ^ byte]
    return value


def add_bytes(data: bytes) -> int:
    """The sum of the bytes, modulo 256."""
    return sum(data) & 0xFF


def xor_bytes(data: bytes) -> int:
    """The XOR of the bytes."""
    value = 0
    for byte in data:
        value ^= byte
    return value


# Wireless M-Bus's 3-of-6 coding: each nibble's six chips, three of them ones
# (EN 13757-4, through TI's application note AN067 and OMS's specification).
THREE_OF_SIX = (0x16, 0x0D, 0x0E, 0x0B, 0x1C, 0x19, 0x1A, 0x13,
                0x2C, 0x25, 0x26, 0x23, 0x34, 0x31, 0x32, 0x29)
_FROM_SIX = np.full(64, -1, np.int8)
for _nibble, _code in enumerate(THREE_OF_SIX):
    _FROM_SIX[_code] = _nibble


def from_three_of_six(chips: np.ndarray) -> bytes | None:
    """The bytes of chips in 3-of-6, two codes a byte, the high nibble's
    first, most significant chip first; None at the first chip group that
    is no code."""
    groups = len(chips) // 12 * 2
    if not groups:
        return b""
    codes = chips[:groups * 6].reshape(groups, 6).astype(np.int64) @ (1 << np.arange(5, -1, -1))
    nibbles = _FROM_SIX[codes]
    if (nibbles < 0).any():
        return None
    return bytes((nibbles[0::2].astype(np.int64) << 4 | nibbles[1::2]).astype(np.uint8))


def find_pattern(bits: np.ndarray, pattern: Sequence[int], start: int = 0) -> list[int]:
    """Where ``pattern`` starts in ``bits``, from ``start``."""
    size = len(pattern)
    if len(bits) - start < size:
        return []
    windows = np.lib.stride_tricks.sliding_window_view(bits[start:], size)
    return [start + int(index) for index in np.flatnonzero((windows == np.asarray(pattern)).all(axis=1))]


# Protocols and the chain --------------------------------------------------------------


@dataclass(frozen=True)
class Reading:
    """What a protocol read from a row: the model, the sensor's identifier
    and channel (a number or a letter, None without one), its fields under
    their keys, the frame's bytes as received, whether a check accepted it
    (or a repeat), and when its row started, in seconds after the
    candidate's start."""

    model: str
    id: str
    channel: int | str | None
    fields: dict[str, Any]
    data: bytes
    start_s: float
    checked: str = "CRC"


@dataclass(frozen=True)
class Protocol:
    """A protocol's declaration: its name, its family, its modulation, its
    slicer, and ``read``, the readings from a candidate's rows, each
    checked; its source; and the channel's lowest rate on which it is
    tried, for a signal wider than the narrower channel."""

    name: str
    family: str
    modulation: str
    slicer: Slicer
    read: Callable[[list[Row]], list[Reading]]
    source: str = ""
    least_rate_hz: float = 0.0


def _without_tones_keyed(frames: list[Frame]) -> list[Frame]:
    """The frames but those read by on-off keying from one tone of an FSK
    frame read with them, starting within ``TONE_KEYED_S`` of it and
    within half ``CLUSTER_SPAN_HZ`` of its centre: a tone alone, keyed on
    and off as the bits change, reads as on-off keying, and a protocol
    sent both ways, as Nissan's and Schrader's SMD3MA4, would give the
    frame twice, the second wrong; rtl_433 never reads an FSK signal by
    on-off keying."""
    fsk = [(frame.time_s, frame.offset_hz) for frame in frames if frame.protocol.modulation == FSK]
    return [frame for frame in frames
            if frame.protocol.modulation != OOK
            or not any(abs(frame.time_s - time_s) <= TONE_KEYED_S and abs(frame.offset_hz - offset_hz)
                       <= CLUSTER_SPAN_HZ / 2 for time_s, offset_hz in fsk)]


def repeated(rows: Sequence[Row], length: int, count: int, longest: int | None = None) -> list[Row]:
    """Rows of ``length`` bits (up to ``longest``, the rest left out) that
    appear at least ``count`` times, identical, each given once with the
    first's start: the rule for a protocol without a check. It compares
    the rows' first ``length`` bits whatever their lengths within those
    bounds, so a row one bit longer repeats a row of ``length`` bits: more
    lenient than rtl_433's nexus.c and rubicson.c, which need identical
    rows of one length and give up when the first row repeated is too
    long; it gives no other value, as the bits it returns are those
    compared."""
    longest = length if longest is None else longest
    seen: dict[bytes, list[Row]] = {}
    for row in rows:
        if length <= len(row) <= longest:
            key = row.bits[:length].tobytes()
            seen.setdefault(key, []).append(row)
    return [Row(found[0].bits[:length], found[0].start_s) for found in seen.values() if len(found) >= count]


@dataclass(frozen=True)
class Frame:
    """A reading accepted, with its protocol, its time in seconds since
    the chain's first sample, its line's centre in hertz from the
    channel's, and its level over the floor in decibels."""

    protocol: Protocol
    reading: Reading
    time_s: float
    offset_hz: float
    level_db: float


@dataclass
class Activity:
    """What the chain did: signals, clusters of solid pieces, candidates,
    rows and frames."""

    signals: int = 0
    clusters: int = 0
    candidates: int = 0
    rows: int = 0
    frames: int = 0


class Chain:
    """The chain over a channel's samples at ``rate_hz``, trying
    ``protocols`` on each signal, but those that need a faster channel."""

    def __init__(self, rate_hz: float, protocols: Sequence[Protocol]) -> None:
        self.rate_hz = float(rate_hz)
        self.protocols = [each for each in protocols if each.least_rate_hz <= self.rate_hz]
        self.signals = SignalFinder(rate_hz)
        self.activity = Activity()
        self._pieces: list[tuple[Piece, Signal]] = []       # waiting for the signals that may join them
        self._wholes: list[tuple[Burst, Signal]] = []       # likewise, the signals' bursts, for NRZ's tones
        self._returned: dict[tuple[str, bytes], float] = {}  # each frame's latest time
        # Protocols whose shortest elements lie within a factor of two share their runs.
        self._classes: dict[tuple[str, float], list[Protocol]] = {}
        for protocol in sorted(self.protocols, key=lambda each: each.slicer.shortest_s):
            shortest = protocol.slicer.shortest_s
            key = next((key for key in self._classes if key[0] == protocol.modulation and shortest < 2 * key[1]),
                       (protocol.modulation, shortest))
            self._classes.setdefault(key, []).append(protocol)
        # Each modulation's candidates are cut once, at the rate its shortest element needs.
        self._rates = {modulation: SAMPLES_PER_ELEMENT / min(shortest for each, shortest in self._classes
                                                             if each == modulation)
                       for modulation in {key[0] for key in self._classes}}

    def process(self, samples: np.ndarray) -> list[Frame]:
        """The frames of the signals that end within these samples, and of
        the solid pieces that no signal still followed may join."""
        signals = self.signals.process(samples)
        self.activity.signals += len(signals)
        frames: list[Frame] = []
        if OOK in self._rates:
            for signal in signals:
                if signal.keyed is not None:
                    frames += self._read_tiles(signal, signal.keyed.first_tile, signal.keyed.last_tile,
                                               signal.keyed.low_hz, signal.keyed.high_hz, signal.level_db, OOK)
        if FSK in self._rates:
            self._pieces += [(piece, signal) for signal in signals for piece in signal.pieces]
            longest = FSK_LONGEST_S * self.rate_hz / self.signals.tile
            self._wholes += [(burst, signal) for signal in signals for burst in signal.bursts
                             if burst.last_tile - burst.first_tile <= longest]
            frames += self._read_pieces(self.signals.horizon)
            frames += self._read_wholes(self.signals.horizon,
                                        [(frame.time_s, frame.offset_hz) for frame in frames])
        frames = self._once(_without_tones_keyed(frames))
        self.activity.frames += len(frames)
        return frames

    def _read_pieces(self, horizon: int) -> list[Frame]:
        """The frames of the solid pieces whose partners have all ended,
        read as FSK: each cluster of those that start together, the two
        tones of one signal or its fragments, from the strongest, within
        ``CLUSTER_DB`` of it and ``CLUSTER_SPAN_HZ`` together, and each of
        them alone where the cluster gives nothing, as two sensors may
        start together."""
        ready = [each for each in self._pieces if each[0].first_tile + CLUSTER_TILES < horizon]
        if not ready:
            return []
        self._pieces = [each for each in self._pieces if each[0].first_tile + CLUSTER_TILES >= horizon]
        ready.sort(key=lambda each: -each[0].level_db)
        frames: list[Frame] = []
        while ready:
            (anchor, signal), ready = ready[0], ready[1:]
            low, high = anchor.low_hz, anchor.high_hz
            first, last = anchor.first_tile, anchor.last_tile
            members, rest = [(anchor, signal)], []
            for piece, other in ready:
                if (abs(piece.first_tile - anchor.first_tile) <= CLUSTER_TILES
                        and piece.level_db >= anchor.level_db - CLUSTER_DB
                        and max(high, piece.high_hz) - min(low, piece.low_hz) <= CLUSTER_SPAN_HZ):
                    low, high = min(low, piece.low_hz), max(high, piece.high_hz)
                    first, last = min(first, piece.first_tile), max(last, piece.last_tile)
                    members.append((piece, other))
                else:
                    rest.append((piece, other))
            ready = rest
            if high - low < FSK_NARROWEST_HZ:
                continue        # keyed carriers that overlap and beat, not FSK's tones
            self.activity.clusters += 1
            # The pieces' tiles, from the strongest's signal: the same samples as the others'.
            found = self._read_fsk(signal, first, last, low, high, anchor.level_db)
            if not found and len(members) > 1:
                # Two sensors that started together rather than one signal's tones: each alone.
                for piece, other in members:
                    found += self._read_fsk(other, piece.first_tile, piece.last_tile, piece.low_hz, piece.high_hz,
                                            piece.level_db)
            frames += found
        return frames

    def _read_wholes(self, horizon: int, read: Sequence[tuple[float, float]]) -> list[Frame]:
        """The frames of the signals' bursts whose partners have all
        ended, read as FSK sent in NRZ, whose two tones, far apart, make two
        signals, each broken wherever the bits stay the same, so that
        neither holds a solid piece of the frame's length: each cluster of
        the bursts that start together, from the strongest signal's,
        within ``CLUSTER_DB`` of it and ``CLUSTER_SPAN_HZ`` together, over
        the span of them all, from the samples of the signal whose burst
        ends last; and a burst alone where its signal's bins stayed active
        over ``FSK_ACTIVE`` of it, its tones close enough to make one
        signal, as a signal keyed on and off is on-off keying's. A burst,
        rather than its signal's span, leaves out a noise blip that began
        the track and the transmission before it in the same bins. A burst
        alone over whose span and band a frame was already read, at one of
        ``read``'s times and frequencies, is not read again, as FSK whose tones stay together gives its frame
        from its solid pieces; a cluster is, as it may hold another
        sensor's frame."""
        ready = [each for each in self._wholes if each[0].first_tile + CLUSTER_TILES < horizon]
        if not ready:
            return []
        self._wholes = [each for each in self._wholes if each[0].first_tile + CLUSTER_TILES >= horizon]
        ready.sort(key=lambda each: -each[1].level_db)
        frames: list[Frame] = []
        while ready:
            (anchor, signal), ready = ready[0], ready[1:]
            low, high = signal.low_hz, signal.high_hz
            first, last = anchor.first_tile, anchor.last_tile
            members, rest = [(anchor, signal)], []
            for burst, other in ready:
                if (abs(burst.first_tile - anchor.first_tile) <= CLUSTER_TILES
                        and other.level_db >= signal.level_db - CLUSTER_DB
                        and max(high, other.high_hz) - min(low, other.low_hz) <= CLUSTER_SPAN_HZ):
                    low, high = min(low, other.low_hz), max(high, other.high_hz)
                    first, last = min(first, burst.first_tile), max(last, burst.last_tile)
                    members.append((burst, other))
                else:
                    rest.append((burst, other))
            ready = rest
            if len(members) < 2 and anchor.activity < FSK_ACTIVE:
                continue        # a burst alone, keyed on and off: on-off keying's
            if high - low < FSK_NARROWEST_HZ:
                continue
            tile_s = self.signals.tile / self.rate_hz
            if len(members) == 1 and any(first * tile_s - MARGIN_S <= time_s <= (last + 1) * tile_s
                                         and low <= offset_hz <= high for time_s, offset_hz in read):
                continue        # its frame already read from its solid pieces
            self.activity.clusters += 1
            source = max(members, key=lambda each: each[0].last_tile)[1]
            frames += self._read_fsk(source, first, last, low, high, signal.level_db)
        return frames

    def _read_fsk(self, signal: Signal, first: int, last: int, low_hz: float, high_hz: float,
                  level_db: float) -> list[Frame]:
        """The frames of a signal's tiles ``first`` to ``last`` read as
        FSK over the band of its tones, widened beyond their solid bins
        for the sidebands of their changes."""
        margin = (high_hz - low_hz) * FSK_MARGIN
        return self._read_tiles(signal, first, last, low_hz - margin, high_hz + margin, level_db, FSK)

    def _read_tiles(self, signal: Signal, first: int, last: int, low_hz: float, high_hz: float,
                    level_db: float, modulation: str) -> list[Frame]:
        """The frames of a signal's band from ``low_hz`` to ``high_hz``
        over its tiles ``first`` to ``last``, ``MARGIN_S`` around them
        included, read as ``modulation``."""
        tile = self.signals.tile
        begin = max(0, first * tile - self.signals.margin - signal.start)
        end = min(len(signal.samples), (last + 1) * tile + self.signals.margin - signal.start)
        if end - begin <= tile:
            return []
        return self.read(signal.samples[begin:end], (signal.start + begin) / self.rate_hz, low_hz, high_hz,
                         level_db, modulation)

    def read(self, samples: np.ndarray, time_s: float, low_hz: float, high_hz: float, level_db: float,
             modulation: str) -> list[Frame]:
        """The frames of a band of samples that start at ``time_s``, read
        as ``modulation``."""
        self.activity.candidates += 1
        candidate = cut(samples, self.rate_hz, time_s, low_hz, high_hz, self._rates[modulation], level_db)
        frames: list[Frame] = []
        for (each, shortest), protocols in self._classes.items():
            if each != modulation:
                continue
            runs = ook_runs(candidate, shortest) if modulation == OOK else fsk_runs(candidate, shortest)
            if len(runs) < 8:
                continue
            sliced: dict[Slicer, list[Row]] = {}
            for protocol in protocols:
                rows = sliced.get(protocol.slicer)
                if rows is None:
                    rows = sliced[protocol.slicer] = protocol.slicer.rows(runs)
                    self.activity.rows += len(rows)
                if not rows:
                    continue
                for reading in protocol.read(rows):
                    frames.append(Frame(protocol, reading, candidate.time_s + reading.start_s,
                                        candidate.centre_hz, candidate.level_db))
        return frames

    def _once(self, frames: list[Frame]) -> list[Frame]:
        """Each frame once, where a signal read two ways, two of a
        protocol's classes, or two signals of one transmission, which
        ``LONGEST_S`` may split, gave it again: a frame within
        ``SAME_FRAME_S`` of the same one, as a remote's held key repeats
        it, is that one."""
        kept: list[Frame] = []
        for frame in sorted(frames, key=lambda each: each.time_s):
            key = (frame.protocol.name, frame.reading.data)
            last = self._returned.get(key)
            self._returned[key] = max(frame.time_s, last if last is not None else frame.time_s)
            if last is None or abs(frame.time_s - last) >= SAME_FRAME_S:
                kept.append(frame)
        if frames:
            latest = max(frame.time_s for frame in frames)
            self._returned = {key: time_s for key, time_s in self._returned.items()
                              if time_s > latest - 2 * SAME_FRAME_S}
        return kept
