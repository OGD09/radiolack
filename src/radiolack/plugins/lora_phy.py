"""LoRa's demodulation (docs/design/plugins.md, LoRa's decoding): a
channel's samples at twice its bandwidth into the frames that they carry,
every spreading factor asked for at once.

A LoRa symbol is a chirp that crosses the bandwidth in 2^SF chips, begun
at one of 2^SF frequencies; multiplied by the conjugate of the plain chirp,
it is a tone, whose bin a Fourier transform gives. A frame starts with
plain up-chirps, 8 most often, two symbols of a sync word, two down-chirps
and a quarter, then its header and payload
(radiolack/plugins/lora_coding.py).

Ported from gr-lora_sdr, GPL-3.0-or-later (its MANIFEST.yml and
CITATION.cff, its LICENSE file the GNU GPL version 3), by Joachim Tapparel
and the Telecommunication Circuits Laboratory, EPFL, at its commit
862746dd1cf635c9c8a4bfbaa2c3a0ec3a5306c9
(https://github.com/tapparelj/gr-lora_sdr): lib/frame_sync_impl.cc's
synchronisation, the up-chirps and down-chirps giving the carrier's offset
and the symbols' timing apart, the sender's clock off by what its carrier
is, both from one crystal; and lib/fft_demod_impl.cc's soft bits, the
strongest bin of those whose Gray code gives a 1 against the strongest of
those that give a 0.

What differs from gr-lora_sdr, so that NumPy runs it: the up-chirps are
sought in windows of a symbol one after another, whatever their place, by
the power that ``PREAMBLE`` windows in a row put in one bin over their
noise, many windows at once, where gr-lora_sdr follows the strongest bin
from symbol to symbol, which weak frames lose; the preamble's end is where
two windows in a row hold a down-chirp; the offsets come from the windows'
power spectra added up, measured again once the first estimate is applied;
the symbols are transformed together, each chip taken at its own time
through a filter of the chirps' band, as a chip taken late by a share of
itself would set the two parts of a chirp that folds against each other;
the soft bits take the bins' amplitudes, as a Bessel function's logarithm
nears them at the levels where frames decode; a frame is returned only when
its header's checksum, its margin and its CRC pass; one whose CRC fails, or
that carries none, is read again by the clock that its own symbols tell, for
a carrier and a clock that are off apart; and silence takes the place of the
samples lost, a frame without a CRC that they cut being left out.
"""

from __future__ import annotations

import copy
import functools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from ..dsp import kaiser_beta
from .lora_coding import (HEADER_NIBBLES, HEADER_SYMBOLS, Header, decode_blocks, low_rate, payload_symbols,
                          read_header, read_payload)

SPREADING_FACTORS = (7, 8, 9, 10, 11, 12)
OVERSAMPLING = 2                    # the samples a chip
PREAMBLE = 5                        # the up-chirps' windows added up
BATCH = 1 << 14                     # chips sought at once at least: fewer cost up to half as much again
DETECTION = 28.0                    # their power in one bin over the mean of the others, to seek a frame there
DETECTION_CAP = 10.0                # what one window counts for at most, so that a strong frame's symbol is no preamble
DOWN_DETECTION = 17.0               # the same of the two down-chirps
MAX_OFFSET = 0.13                   # the largest carrier's offset, a share of the bandwidth
MAX_RATE_ERROR = 1e-2               # the samples' rate off twice the bandwidth, at most: at a rate that no receiver
                                    # offers, as a recording's may be, the core's filters leave 0.6%
EXACT_RATE = 1e-6                   # and below this, taken as it
MAX_TRACKS = 4                      # preambles followed at once at one spreading factor
LOST_AFTER = 8                      # symbols without the up-chirps before their end is given up
UPS_USED = 6                        # up-chirps that the synchronisation measures
MAX_CLOCK = 5e-5                    # how far a sender's clock may be from what its carrier tells, a share
SYNC_TOLERANCE = 2                  # bins, each symbol of the sync word a multiple of 8
SAME_FRAME = 4.0                    # chips between two frames' starts, for one frame found twice: a strong one's
                                    # up-chirps show beside their bin
HEADER_MARGIN = 0.75                # the header's soft bits that agree with its codewords, at least
LONGEST_LOSS_S = 0.3                # the silence put in a loss's place, at most: no frame outlasts a longer one
CUT_AFTER_S = 0.01                  # how long after a block's samples a loss may still lie, held by the core's filters
LEAST_STORE = 1 << 17               # the samples that a path has room for, at least


@dataclass(frozen=True)
class Frame:
    """A frame received: its start in samples since the receiver's start,
    its settings, its sync word, its payload, ``crc_passed``, None without
    a CRC, its carrier's offset from the channel's centre, its SNR in its
    bandwidth, its level in dB of full scale, whether its chirps came
    inverted, and its symbols' count, its preamble's apart."""

    start: int
    spreading: int
    bandwidth_hz: float
    parity_bits: int
    sync_word: int
    payload: bytes
    crc_passed: bool | None
    offset_hz: float
    snr_db: float
    level_dbfs: float
    inverted: bool
    symbols: int


@functools.lru_cache(maxsize=None)
def _conjugate_chirp(spreading: int) -> np.ndarray:
    """The conjugate of the plain up-chirp, a sample a chip."""
    count = 1 << spreading
    n = np.arange(count)
    return np.exp(-2j * np.pi * (n * n / (2 * count) - n / 2)).astype(np.complex64)


@functools.lru_cache(maxsize=None)
def _bins_by_code(spreading: int) -> np.ndarray:
    """The bin of each value of a symbol's bits: a symbol is its bits' Gray
    number plus one."""
    codes = np.arange(1 << spreading)
    numbers = codes.copy()
    for shift in range(1, spreading):
        numbers ^= codes >> shift
    return (numbers + 1) % (1 << spreading)


@functools.lru_cache(maxsize=None)
def _reduced_bins(spreading: int) -> np.ndarray:
    """The same for the symbols that carry two bits less, in steps of four
    bins."""
    return (4 * (_bins_by_code(spreading - 2) - 1) + 1) % (1 << spreading)


# A frame's own low-pass filter, at half the bandwidth: what the channel's
# leaves beyond the chirps' band would fold on them as one sample a chip is
# taken. It also places the chips between the samples, to an eighth of a
# sample: where a chirp folds from the band's upper edge to its lower one,
# a chip taken late by a share of itself turns by that share of a circle,
# and the symbol's two parts would add up against each other.
_STEPS = 8                          # the places between two samples
_REACH = 12                         # the samples that the filter reads on each side
_AFTER = _REACH // OVERSAMPLING + 2 # the chips to wait for beyond a symbol's end, for it


def _bank(band: float) -> np.ndarray:
    """A low-pass filter of ``band``, a share of the samples' rate, at
    each place between two samples, a row each, the latest sample's tap
    first, as ``numpy.convolve`` takes them."""
    away = np.arange(-_REACH, _REACH + 1) - np.arange(_STEPS)[:, np.newaxis] / _STEPS
    span = np.clip(away / (_REACH + 1), -1, 1)
    beta = kaiser_beta(40.0)
    taps = np.sinc(away * band) * np.i0(beta * np.sqrt(1 - span * span))
    return (taps / taps.sum(axis=1, keepdims=True))[:, ::-1]


_BANK = _bank(1 / OVERSAMPLING)
_WIDE_BANK = _bank(0.8)             # the whole channel's, to move its samples in time alone (_Stretch)

# What the synchronisation reads of a tone near bin 0: its bins, in shares.
_FINE = 4
_NEAR = np.arange(-3 * _FINE, 3 * _FINE + 1)


@functools.lru_cache(maxsize=None)
def _near_tones(spreading: int) -> np.ndarray:
    """The Fourier transform's exponentials for ``_NEAR``, a column each."""
    count = 1 << spreading
    return np.exp(-2j * np.pi * np.outer(np.arange(count), _NEAR / (_FINE * count))).astype(np.complex64)


def soft_bits(amplitudes: np.ndarray, spreading: int, reduced: bool) -> np.ndarray:
    """Each symbol's soft bits from its bins' amplitudes, a row each, the
    highest bit first."""
    if reduced:
        # Two bits less: its neighbours count for a bin, as a sender's drift moves it.
        near = np.maximum(amplitudes, np.maximum(np.roll(amplitudes, 1, axis=1), np.roll(amplitudes, -1, axis=1)))
        values = near[:, _reduced_bins(spreading)]
        size = spreading - 2
    else:
        values = amplitudes[:, _bins_by_code(spreading)]
        size = spreading
    soft = np.empty((len(values), size))
    for bit in range(size):
        halves = values.reshape(len(values), 1 << bit, 2, -1)
        soft[:, bit] = halves[:, :, 1].max(axis=(1, 2)) - halves[:, :, 0].max(axis=(1, 2))
    return soft


@dataclass
class _Track:
    """A preamble being followed: a symbol's start by its up-chirps, in
    chips, off by the carrier's offset; the next window to look at for the
    down-chirps, the last one that held an up-chirp, and the power of the
    latest window's down-chirp."""

    start: int
    level: float = 0.0              # the up-chirps' power, as detected
    window: int = 0
    last_up: int = 0
    down: np.ndarray | None = None
    best: tuple[float, int, float] | None = None    # the down-chirps' power, first window and bin


@dataclass(frozen=True)
class _Timing:
    """Where a frame's symbols lie: its first down-chirp's start, in chips,
    its carrier's offset, in bins, and its symbols' length, in chips, a
    little off 2^SF as its sender's clock is."""

    origin: float
    offset: float
    length: float

    @property
    def begin(self) -> float:
        """The first up-chirp measured, before the sync word's two symbols."""
        return self.origin - (2 + UPS_USED) * self.length

    def symbol(self, number: float) -> float:
        """The start of a symbol after the preamble, the header's first 0."""
        return self.origin + (2.25 + number) * self.length


@dataclass
class _Pending:
    """A frame synchronised, waiting for its samples."""

    timing: _Timing
    sync_word: int
    snr_db: float
    level_dbfs: float
    header: Header | None = None
    nibbles: np.ndarray | None = None
    symbols: int = HEADER_SYMBOLS


@dataclass
class _Search:
    """The search for one spreading factor's preambles."""

    spreading: int
    next: int = 0                                   # the next window's start, in chips
    powers: np.ndarray | None = None                # the latest windows', over their noise
    tracks: list[_Track] = field(default_factory=list)
    pending: list[_Pending] = field(default_factory=list)
    starts: list[float] = field(default_factory=list)       # the latest frames', in chips


class Receiver:
    """The frames of one channel, from its samples at twice its bandwidth.

    ``rate_hz`` is the samples' rate on the air, where the receiver's clock
    or its channel's filter leaves it a little off twice the bandwidth: they
    are then brought to it, as a long frame's last symbols come out of place
    at a few parts per million. ``process`` takes any number of samples
    and returns the frames that end in them, or up to ``BATCH`` chips before
    them; ``finish`` those left. ``carrier_hz`` is the channel's frequency
    on the air, by which a carrier's offset tells how far the sender's clock
    is; ``inverted`` also seeks frames sent with I and Q swapped, as a
    LoRaWAN gateway's. ``failed`` counts the frames received whole whose
    header passed and whose payload's CRC did not, for the measure
    (tools/measure_plugins.py)."""

    def __init__(self, bandwidth_hz: float, carrier_hz: float, *,
                 spreading: Sequence[int] = SPREADING_FACTORS, inverted: bool = False,
                 rate_hz: float | None = None) -> None:
        self.bandwidth_hz = float(bandwidth_hz)
        self.carrier_hz = float(carrier_hz)
        self.failed = 0
        self._given: list[Frame] = []           # those that ``finish`` gave, while their samples are held
        wanted_hz = OVERSAMPLING * self.bandwidth_hz
        self.rate_hz = wanted_hz if rate_hz is None else float(rate_hz)
        ratio = self.rate_hz / wanted_hz
        if abs(ratio - 1) > MAX_RATE_ERROR:
            raise ValueError(f"LoRa's samples come at {self.rate_hz:g} Hz, not {wanted_hz:g}")
        self._stretch = _Stretch(ratio) if abs(ratio - 1) > EXACT_RATE else None
        self._paths = [_Path(self, spreading, False)]
        if inverted:
            self._paths.append(_Path(self, spreading, True))

    def process(self, samples: np.ndarray, lost_s: float = 0.0) -> list[Frame]:
        """The frames that ``samples`` complete, ``lost_s`` seconds missing
        before them, or among them. Silence takes the loss's place, so that
        the symbols after it keep theirs: a frame whose CRC passes all the
        same is whole, and one without a CRC is left out, as nothing would
        tell its wrong bytes."""
        if not lost_s:
            return self._frames(samples, False)
        silence = np.zeros(round(min(lost_s, LONGEST_LOSS_S) * self.rate_hz), np.complex64)
        return self._frames(np.concatenate((silence, samples)), True)

    def _frames(self, samples: np.ndarray, cut: bool) -> list[Frame]:
        if self._stretch is not None:
            samples = self._stretch.process(np.asarray(samples, np.complex64))
        frames = [frame for path in self._paths for frame in path.process(samples, cut)]
        if self._given:
            frames = [frame for frame in frames if not any(_same(frame, each) for each in self._given)]
            held = OVERSAMPLING * min(path.first for path in self._paths)
            self._given = [each for each in self._given if each.start >= held]
        return sorted(frames, key=lambda frame: frame.start)

    def finish(self) -> list[Frame]:
        """The frames received whole that wait for samples after the last
        ones, which a recording's end does not give. The receiver may go on
        after it, and gives none of them again."""
        ended = copy.deepcopy(self)
        frames = ended._frames(np.zeros(OVERSAMPLING * (BATCH + _AFTER), np.complex64), True)
        self._given += frames
        self.failed = ended.failed
        return frames


def _same(one: Frame, other: Frame) -> bool:
    """Whether two are one frame, found twice."""
    return ((one.spreading, one.inverted) == (other.spreading, other.inverted)
            and abs(one.start - other.start) < SAME_FRAME * OVERSAMPLING)


class _Stretch:
    """Samples whose rate is ``ratio`` times the one wanted, taken at that
    one: each at its own time, to an eighth of a sample."""

    def __init__(self, ratio: float) -> None:
        self._ratio = ratio
        self._next = 0.0                            # the next sample's place, from the first held
        self._held = np.zeros(_REACH, np.complex64)

    def process(self, samples: np.ndarray) -> np.ndarray:
        held = np.concatenate((self._held, samples))
        room = len(held) - 2 * _REACH - 1           # the places whose filter lies within the samples held
        count = max(0, math.ceil((room - self._next) / self._ratio))
        places = np.round((self._next + np.arange(count) * self._ratio) * _STEPS).astype(np.int64)
        out = np.empty(count, np.complex64)
        # Whole runs of samples share a step of the filter, as the ratio is near 1.
        lags = places - np.arange(count) * _STEPS
        ends = [*(np.flatnonzero(np.diff(lags)) + 1).tolist(), count] if count else []
        first = 0
        for end in ends:
            place, step = divmod(int(places[first]), _STEPS)
            part = held[place:place + end - first + 2 * _REACH]
            out[first:end] = np.convolve(part, _WIDE_BANK[step], "valid")
            first = end
        self._next += count * self._ratio
        gone = min(max(0, math.floor(self._next)), len(held))
        self._held, self._next = held[gone:], self._next - gone
        return out


class _Path:
    """One sense of the chirps."""

    def __init__(self, receiver: Receiver, spreading: Sequence[int], inverted: bool) -> None:
        self.receiver = receiver
        self.inverted = inverted
        self.searches = [_Search(each) for each in spreading]
        self.first = 0                              # the first chip held
        self.held = np.zeros(0, np.complex64)       # a view of the store
        self._store = np.zeros(LEAST_STORE, np.complex64)
        self._begin = 0                             # where the samples held begin in it
        self._cuts: list[tuple[int, int]] = []      # the chips between which samples are missing

    @property
    def end(self) -> int:
        """The chips received whole."""
        return self.first + len(self.held) // OVERSAMPLING

    def process(self, samples: np.ndarray, cut: bool) -> list[Frame]:
        first = self.end
        self._append(np.asarray(samples, np.complex64))
        if cut:
            # Anywhere among them (core.Block.lost_s), and a little after: consecutive ones make one.
            last = self.end + math.ceil(CUT_AFTER_S * self.receiver.bandwidth_hz)
            if self._cuts and first <= self._cuts[-1][1]:
                first = self._cuts.pop()[0]
            self._cuts.append((first, last))
        frames: list[Frame] = []
        for search in self.searches:
            self._detect(search)
            for track in list(search.tracks):
                self._follow(search, track, self.end)
            for pending in list(search.pending):
                frame = self._decode(search, pending)
                if frame is not None:
                    frames.append(frame)
        self._forget()
        return frames

    def _append(self, samples: np.ndarray) -> None:
        """Hold ``samples`` after the others, in place: a long frame waits
        for its end over many calls, and is not copied at each."""
        if not np.isfinite(samples.sum()):          # what is no number reads as silence
            samples = np.where(np.isfinite(samples), samples, 0)
        length = len(self.held) + len(samples)
        if self._begin + length > len(self._store):
            store, room = self._store, max(2 * length, LEAST_STORE)     # room for as many again
            if not room <= len(store) <= 4 * room:                      # a long frame's is given back after it
                store = np.zeros(room, np.complex64)
            store[:len(self.held)] = self.held.copy() if store is self._store else self.held
            self._store, self._begin = store, 0
        place = self._begin + len(self.held)
        self._store[place:place + len(samples)] = np.conj(samples) if self.inverted else samples
        self.held = self._store[self._begin:self._begin + length]

    def _forget(self) -> None:
        """Let go of the samples that nothing will read again."""
        needed = self.end
        for search in self.searches:
            count = 1 << search.spreading
            # A preamble found reaches back the windows added up, and one more.
            needed = min(needed, search.next - (PREAMBLE + 2) * count)
            for track in search.tracks:
                needed = min(needed, track.start + (track.window - UPS_USED - 6) * count)
            for pending in search.pending:          # its preamble is measured again by its own clock
                needed = min(needed, math.floor(pending.timing.begin) - count)
        self._cuts = [each for each in self._cuts if each[1] > needed]
        drop = max(0, needed - self.first)
        if drop:
            self.held = self.held[drop * OVERSAMPLING:]
            self._begin += drop * OVERSAMPLING
            self.first += drop

    def _detect(self, search: _Search) -> None:
        """Seek the up-chirps in the windows received since the last call."""
        count = 1 << search.spreading
        rows = (self.end - search.next) // count
        if rows * count < BATCH:
            return
        begin = (search.next - self.first) * OVERSAMPLING
        chips = self.held[begin:begin + rows * count * OVERSAMPLING:OVERSAMPLING].reshape(rows, count)
        powers = _powers(np.fft.fft(chips * _conjugate_chirp(search.spreading), axis=1))
        # In single precision throughout: this runs on every sample, at every spreading factor.
        powers *= np.float32(count) / np.maximum(powers.sum(axis=1, keepdims=True), np.float32(1e-30))
        np.minimum(powers, np.float32(DETECTION_CAP), out=powers)
        before = search.powers if search.powers is not None else np.zeros((0, count), powers.dtype)
        powers = np.concatenate((before, powers))
        if len(powers) >= PREAMBLE:
            pairs = powers[1:] + powers[:-1]
            sums = pairs[2:] + pairs[:-2]           # four windows, then the fifth
            sums = sums[:-1] + powers[PREAMBLE - 1:]
            for row in np.flatnonzero(sums.max(axis=1) > DETECTION).tolist():
                # The window's start, then its symbol's by the up-chirp's bin.
                window = search.next + (row + PREAMBLE - 1 - len(before)) * count
                self._open(search, window, int(sums[row].argmax()), float(sums[row].max()), count)
        search.powers = powers[-(PREAMBLE - 1):].copy()
        search.next += rows * count

    def _open(self, search: _Search, window: int, bin_: int, level: float, count: int) -> None:
        """Follow the up-chirps found at ``bin_`` of a window, in place of
        the faintest followed when there are too many."""
        start = window - bin_
        for track in search.tracks:
            apart = (start - track.start) % count
            if min(apart, count - apart) <= 2:
                track.last_up = max(track.last_up, (start - track.start) // count)
                track.level = max(track.level, level)
                return
        if len(search.tracks) >= MAX_TRACKS:        # those that end before this one leave first
            for track in list(search.tracks):
                self._follow(search, track, window)
        if len(search.tracks) >= MAX_TRACKS:
            faintest = min(search.tracks, key=lambda each: each.level)
            if faintest.level >= level:
                return
            search.tracks.remove(faintest)
        search.tracks.append(_Track(start, level))

    def _chips(self, spreading: int, starts: np.ndarray, offset: float, *, down: bool = False,
               narrow: bool = False) -> np.ndarray | None:
        """The symbols that start at ``starts``, in chips, a row each, a
        sample a chip, their chirp and their carrier's ``offset`` in bins
        taken off, so that each is a tone; None when the samples held lack
        one. ``narrow`` filters them to their own band first."""
        count = 1 << spreading
        steps = _STEPS if narrow else 1
        places = (starts - self.first) * OVERSAMPLING
        whole = np.round(places * steps).astype(np.int64)
        reach = _REACH if narrow else 0
        if whole[0] < 0 or whole[-1] // steps + count * OVERSAMPLING + reach >= len(self.held):
            return None
        if narrow:
            rows = self._narrowed(whole, count, offset)
        else:
            rows = self.held[whole[:, np.newaxis] + np.arange(count) * OVERSAMPLING]
        reference = _conjugate_chirp(spreading)
        rows = rows * (np.conj(reference) if down else reference)
        early = (whole / steps - places) / OVERSAMPLING     # in chips: a tone moved by as many bins
        turn = offset - early if down else offset + early
        if turn.any():
            rows *= _turns(turn, count)
        return rows

    def _narrowed(self, places: np.ndarray, count: int, offset: float) -> np.ndarray:
        """The ``count`` chips from each of ``places``, eighths of a sample
        in the samples held, through the filter of their own band around
        their carrier's ``offset``."""
        turns = np.exp(2j * np.pi * offset / (count * OVERSAMPLING) * np.arange(-_REACH, _REACH + 1))
        bank = (_BANK * turns).astype(np.complex64)
        rows = np.empty((len(places), count), np.complex64)
        between = places % (_STEPS * OVERSAMPLING)
        ends = [*(np.flatnonzero(np.diff(between)) + 1).tolist(), len(places)]
        first = 0
        for end in ends:                            # symbols in a row a whole number of chips apart
            starts = places[first:end] // _STEPS
            low, high = int(starts[0]), int(starts[-1]) + count * OVERSAMPLING
            part = self.held[max(0, low - _REACH):high + _REACH]
            if low < _REACH:
                part = np.concatenate((np.zeros(_REACH - low, np.complex64), part))
            taps = bank[int(between[first]) % _STEPS]
            # Every other output alone: the even taps on the even samples, the odd on the odd.
            chips = np.convolve(part[::2], taps[::2], "valid")[:(high - low) // OVERSAMPLING]
            chips += np.convolve(part[1::2], taps[1::2], "valid")[:len(chips)]
            rows[first:end] = chips[((starts - low) // OVERSAMPLING)[:, np.newaxis] + np.arange(count)]
            first = end
        return rows

    def _follow(self, search: _Search, track: _Track, until: int) -> None:
        """Seek the down-chirps that end a preamble, before the chip
        ``until``."""
        spreading = search.spreading
        count = 1 << spreading
        reach = math.ceil(2 * MAX_OFFSET * 2 * count)               # twice the offset, in half bins
        near = np.arange(-reach, reach + 1)
        while True:
            # The windows received, no further than where the preamble is given up.
            windows = min((until - track.start) // count, track.last_up + LOST_AFTER + 1) - track.window
            if windows <= 0:
                break
            rows = self._chips(spreading, track.start + (track.window + np.arange(windows, dtype=float)) * count,
                               0.0, down=True)
            if rows is None:
                search.tracks.remove(track)
                return
            powers = _powers(np.fft.fft(rows, 2 * count, axis=1))
            powers = powers[:, near] / np.maximum(powers.mean(axis=1, keepdims=True), 1e-30)
            for power in powers:
                window = track.window
                track.window += 1
                if track.down is not None:
                    both = track.down + power
                    best = int(both.argmax())
                    level = float(both[best])
                    if track.best is not None and level <= track.best[0]:
                        search.tracks.remove(track)
                        self._synchronise(search, track, track.best[1], track.best[2])
                        return
                    if level > DOWN_DETECTION:
                        track.best = (level, window - 1, near[best] / 2)
                track.down = power
        if track.window > track.last_up + LOST_AFTER:
            search.tracks.remove(track)
            if track.best is not None:
                self._synchronise(search, track, track.best[1], track.best[2])

    def _synchronise(self, search: _Search, track: _Track, down: int, down_bin: float) -> None:
        """Measure the carrier's offset and the symbols' timing on the
        up-chirps before the sync word and the two down-chirps from window
        ``down``."""
        spreading = search.spreading
        count = 1 << spreading
        # The windows follow the up-chirps, off by the carrier's offset, which a down-chirp shows twice.
        offset = down_bin / 2
        timing = self._measured(spreading, track.start + down * count + offset, offset)
        if timing is None:
            return
        places = timing.origin + np.arange(-2 - UPS_USED, 0) * timing.length
        chips = self._chips(spreading, places, timing.offset, narrow=True)
        if chips is None:
            return
        spectra = np.fft.fft(chips, axis=1)
        ups, words = spectra[:UPS_USED], spectra[UPS_USED:]
        values = np.abs(words).argmax(axis=1)
        nibbles = np.round(values / 8).astype(int)
        if (np.abs(values - 8 * nibbles) > SYNC_TOLERANCE).any():
            return
        nibbles %= max(16, count // 8)
        if (nibbles > 15).any():
            return
        power = np.abs(ups) ** 2
        noise = float(power[:, 3:-2].mean())
        signal = max(float(power[:, 0].mean()) - noise, noise * 1e-3)
        start = timing.symbol(0)
        if any(abs(start - each) < SAME_FRAME for each in search.starts):
            return                                  # found by another of its bins already
        search.starts = [*search.starts[-MAX_TRACKS:], start]
        search.pending.append(_Pending(
            timing, int(nibbles[0]) << 4 | int(nibbles[1]),
            10 * math.log10(signal / noise / count) if noise > 0 else 99.0,
            10 * math.log10(max(signal, 1e-30) / count ** 2)))

    def _measured(self, spreading: int, origin: float, offset: float, length: float | None = None) -> _Timing | None:
        """A frame's timing, by the up-chirps before its sync word and its
        two down-chirps, from where they show at first; its symbols'
        ``length`` where it is known, else as its carrier's offset tells it,
        both coming from one crystal."""
        count = 1 << spreading
        # A share of the symbols' length for each bin of offset: a clock too fast sends higher, and shorter symbols;
        # inverted chirps show the offset the other way round.
        clock = (1 if self.inverted else -1) * self.receiver.bandwidth_hz / count / self.receiver.carrier_hz
        for _ in range(3):
            step = count * (1 + offset * clock) if length is None else length
            ups = self._chips(spreading, origin + np.arange(-2 - UPS_USED, -2) * step, offset)
            downs = self._chips(spreading, origin + np.arange(2) * step, offset, down=True)
            if ups is None or downs is None:
                return None
            up = _peak((np.abs(ups @ _near_tones(spreading)) ** 2).sum(axis=0))
            down = _peak((np.abs(downs @ _near_tones(spreading)) ** 2).sum(axis=0))
            # A window late by d chips moves an up-chirp's tone d bins up, a down-chirp's d bins down.
            offset += (up + down) / 2
            origin -= (up - down) / 2
        return _Timing(origin, offset, count * (1 + offset * clock) if length is None else length)

    def _symbols(self, spreading: int, timing: _Timing, first: int, last: int) -> np.ndarray | None:
        """The symbols from ``first`` to ``last``, left out, each a tone, a
        row each, or None when the samples held lack one."""
        return self._chips(spreading, timing.symbol(0) + np.arange(first, last) * timing.length, timing.offset,
                           narrow=True)

    def _by_its_symbols(self, spreading: int, timing: _Timing, symbols: int, reduced: bool) -> _Timing | None:
        """The timing that a frame's own symbols tell, for a sender whose
        clock is not off by what its carrier is, as one whose carrier alone
        was trimmed, or a channel typed beside its frequency: how late the
        symbols come, measured on the header's, then on those after them,
        twice as many as all those before each time, which the clock found
        so far still places well. None where it is beyond ``MAX_CLOCK``."""
        count = 1 << spreading
        found: _Timing | None = timing
        first, last = 0, HEADER_SYMBOLS
        while found is not None and first < symbols:
            chips = self._symbols(spreading, found, first, last)
            if chips is None:
                return None
            late = _lateness(chips, reduced or not first)
            # The timing holds halfway from the up-chirps measured to the down-chirps, 4.25 symbols before the header.
            length = found.length - late / ((first + last) / 2 + 4.25)
            if abs(length - timing.length) > MAX_CLOCK * count:
                return None
            found = self._measured(spreading, found.origin, found.offset, length)
            first, last = last, min(3 * last, symbols)
        return found

    def _payload(self, spreading: int, timing: _Timing, pending: _Pending, reduced: bool) \
            -> tuple[bytes, bool | None, float] | None:
        """The payload read at ``timing``, whether its CRC passes, None
        without one, and how surely, or None when the samples held lack it."""
        assert pending.header is not None and pending.nibbles is not None
        nibbles, margin = pending.nibbles, 0.0
        if pending.symbols > HEADER_SYMBOLS:
            chips = self._symbols(spreading, timing, HEADER_SYMBOLS, pending.symbols)
            if chips is None:
                return None
            rest, margin = decode_blocks(soft_bits(np.abs(np.fft.fft(chips, axis=1)), spreading, reduced),
                                         pending.header.parity_bits)
            nibbles = np.concatenate((nibbles, rest))
        return *read_payload(nibbles, pending.header), margin

    def _received(self, pending: _Pending) -> bool:
        """Whether a frame's samples are there, whatever its clock."""
        length = pending.timing.length * (1 + MAX_CLOCK)
        return pending.timing.symbol(0) + pending.symbols * length + _AFTER <= self.end

    def _decode(self, search: _Search, pending: _Pending) -> Frame | None:
        """The frame, once its samples are there."""
        spreading, timing = search.spreading, pending.timing
        if not self._received(pending):
            return None
        reduced = low_rate(spreading, self.receiver.bandwidth_hz)
        if pending.header is None:
            chips = self._symbols(spreading, timing, 0, HEADER_SYMBOLS)
            nibbles, margin = (None, 0.0) if chips is None else decode_blocks(
                soft_bits(np.abs(np.fft.fft(chips, axis=1)), spreading, True), 4)
            header = None if nibbles is None or margin < HEADER_MARGIN else read_header(nibbles)
            if header is None:
                search.pending.remove(pending)
                return None
            pending.header, pending.nibbles = header, nibbles[HEADER_NIBBLES:]
            pending.symbols += payload_symbols(header, spreading, reduced)
            if not self._received(pending):
                return None
        search.pending.remove(pending)
        found = self._payload(spreading, timing, pending, reduced)
        if found is None:
            return None
        if not found[1] and pending.symbols > HEADER_SYMBOLS:
            # Its CRC fails, or it has none: read it again by its own clock. Without a CRC, the surest is kept.
            own = self._by_its_symbols(spreading, timing, pending.symbols, reduced)
            again = None if own is None else self._payload(spreading, own, pending, reduced)
            if again is not None and (again[1] or again[1] is None and again[2] > found[2]):
                found, timing = again, own
        payload, passed, _ = found
        end = timing.symbol(pending.symbols)
        cut = any(first < end and last > timing.begin for first, last in self._cuts)
        if passed is False and not cut:
            self.receiver.failed += 1
        if passed is False or passed is None and cut:
            return None
        return Frame(round(timing.begin * OVERSAMPLING), spreading, self.receiver.bandwidth_hz,
                     pending.header.parity_bits, pending.sync_word, payload, passed,
                     (-1 if self.inverted else 1) * timing.offset * self.receiver.bandwidth_hz / (1 << spreading),
                     pending.snr_db, pending.level_dbfs, self.inverted, pending.symbols)


def _lateness(chips: np.ndarray, reduced: bool) -> float:
    """How late the chips of ``chips``, a symbol's tone a row, were taken,
    in chips: the median of what each symbol tells. A chip taken late turns
    by its own frequency, which sweeps the band once in a symbol, wherever
    the symbol starts in it; and symbols ``reduced`` to every fourth bin
    show whole chips too."""
    count = chips.shape[1]
    bins = _powers(np.fft.fft(chips, axis=1)).argmax(axis=1)
    tones = chips * _turns(bins.astype(float), count)
    band = (np.arange(count) + bins[:, np.newaxis]) % count / count - 0.5
    whole = tones.sum(axis=1)
    late = 6 / np.pi * ((tones * band).sum(axis=1) * whole.conj()).imag / np.maximum(np.abs(whole) ** 2, 1e-30)
    if reduced:
        late += (bins + 1) % 4 - 2
    return float(np.median(late))


def _powers(spectra: np.ndarray) -> np.ndarray:
    # A copy: the real parts alone lie apart in memory, which slows whatever reads them next.
    return (spectra * spectra.conj()).real.copy()


def _turns(bins: np.ndarray, count: int) -> np.ndarray:
    """What takes a tone at each of ``bins`` off a symbol of ``count``
    chips, a row each: the product of a few exponentials, as computing
    each would cost more than the transform."""
    step = 64
    turn = (-2j * np.pi / count) * bins[:, np.newaxis]
    coarse = np.exp(turn * np.arange(0, count, step)).astype(np.complex64)
    fine = np.exp(turn * np.arange(step)).astype(np.complex64)
    return (coarse[:, :, np.newaxis] * fine[:, np.newaxis]).reshape(len(bins), count)


def _peak(power: np.ndarray) -> float:
    """Where the power over ``_NEAR`` peaks, in bins, by a parabola."""
    best = int(power.argmax())
    if not 0 < best < len(power) - 1:
        return float(_NEAR[best]) / _FINE
    left, middle, right = (float(power[best + step]) for step in (-1, 0, 1))
    bend = left - 2 * middle + right
    return (float(_NEAR[best]) + (0.5 * (left - right) / bend if bend < 0 else 0.0)) / _FINE
