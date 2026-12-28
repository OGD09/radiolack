"""Weather fax (docs/design/plugins.md, Weather fax, the twelfth plugin): a
station's samples into the charts that it sends on shortwave.

Written from the WMO's Manual on the Global Telecommunication System
(WMO-No. 386, Volume I, 2009 edition), Part III, section 5: a carrier
400 Hz below the station's frequency for black and 400 Hz above it for
white (5.5.2); a chart's index of cooperation given by black and white
alternating at 300 Hz for 576 and at 675 Hz for 288, 5 to 10 s (5.2.2);
its speed, 60, 90, 120 or 240 lines a minute, and the start of its lines
by 30 s of phasing, white for 5% of each line, or half of it, then black,
white's leading edge the line's start (5.2.3); its lines, from left to
right and from top to bottom (5.1.1), pi times the index long; then black
and white at 450 Hz for 5 s, and 10 s of black (5.2.5).

``FaxDecoder`` takes the samples at ``CHANNEL_RATE_HZ``, centred on the
station's frequency, and works on them in ``CHUNK``s, whatever the blocks:

1. ``_Track``: a filter as wide as a chart needs, then each sample times
   the conjugate of the one before, whose phase is the frequency, as a
   running sum. The phase of what the sum gains over a pixel is the
   pixel's frequency, each instant weighing as its power: the clicks that
   a discriminator makes near its threshold come where the signal fades,
   and weigh little. Each chunk is brought to the same power, its crackles
   cut.
2. The tones of 300, 675 and 450 Hz (``_Tones``), a line that holds most
   of the frequency's spectrum over half a second, for two seconds.
3. The phasing (``_phasing_in``): the lines folded over each other at each
   speed, compared with the two forms that the manual gives, then line
   after line until one is no longer phasing: the chart's first. White's
   leading edge, the mean of the latest lines', frames the chart, and
   their levels give its black and its white, whatever the tuning.
4. The lines, each pixel read at its time from the first line's start:
   nothing else tells where a line starts.
5. The end: the tone; else the next chart's start, a minute without a
   signal or without anything that comes back from line to line, or
   ``LINES_MAX``.

A chart whose start was missed is found by its lines, each much like the
one before (``_alike``), at 120 lines a minute unless a speed is imposed,
and kept from the first of them, not framed. Samples lost are replaced
with silence, which shows grey, so that the lines after them stay in
place.

``corrected`` shifts and straightens the lines of a chart, which are kept
as received: a chart is one long line, wrapped, and a slant is a wrong
length of its turns."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from ..dsp import FftFilter, lowpass

CHANNEL_RATE_HZ = 12_000.0
CHANNEL_WIDTH_HZ = 3_000.0
DEVIATION_HZ = 400.0            # black below the centre, white above it
PASSBAND_HZ = 1_000.0           # kept whole on either side: strokes of two pixels, and little noise
TRANSITION_HZ = 400.0
ATTENUATION_DB = 70.0

SPEEDS = (60, 90, 120, 240)     # lines a minute
INDEXES = (576, 288)
SPEED, INDEX = 120, 576         # what a chart whose tones are missed is taken for
START_TONES_HZ = {300.0: 576, 675.0: 288}
STOP_TONE_HZ = 450.0
DUTIES = (0.05, 0.5)            # of a phasing line, its white

LINES_MAX = 8_192               # an image's side at most (pngfile.MAX_SIDE)
LINES_MIN = 20                  # a chart kept
PHASING_S = 30.0
PHASING_LATEST_S = 40.0         # after the start's tone: beyond it, the phasing was missed
QUIET_S = 60.0                  # without a signal, or without lines, that end a chart
KEEP_S = 60.0                   # of the signal, kept: a phasing whole, and what finds it

CHUNK = 1_200                   # samples, 0.1 s
COARSE_HZ = 600.0               # the rate at which lines are compared: whole samples a line at every speed
FINE_HZ = 3_000.0               # the rate at which tones are sought
WEIGHT_MAX = 2.0                # an instant's power over its chunk's median, at most

TONE_WINDOW_S = 0.5
TONE_HOP = 3                    # chunks from a window to the next
TONE_WINDOWS = 6                # windows that hold a tone, 2 s
TONE_WITHIN = 0.015             # of its frequency: the manual's 1%, and the window's own width
TONE_SHARE = 0.15               # of the frequency's power, that it holds
TONE_SWING_HZ = 150.0           # its amplitude at least: a carrier's hum has a few hertz

SEARCH_S = 8.0                  # of phasing, that find it
PHASING_SHARE = 0.15            # of the frequency's power, that it explains
PHASING_MATCH = 0.5             # of the swing from black to white, that a line of phasing shows
PHASING_LINES = 0.8             # of the lines, that do
PHASING_MISSES = 4              # lines in a row that end it
FRAMED_S = 10.0                 # of its latest lines, that frame the chart
SWING_HZ = (400.0, 1_100.0)     # from black to white, as received: noise brings the two nearer
TUNING_HZ = 250.0               # the tuning's error, at most

ALIKE_S = 15.0                  # of lines, compared with those before them
ALIKE = 0.35                    # their correlation, at least, and this much
ALIKE_ABOVE = 0.15              # above any other lag's near a line's length
ALIKE_LAST = 0.10               # below it, no lines any more
SIGNAL_S = 2.0
SIGNAL = 0.15                   # how far the envelope is from noise's: 0 noise, 1 a carrier alone
LATE_SHARE = 0.1                # of a late chart's points, at the white that tells its tuning


@dataclass
class Chart:
    """A chart, or what came of it: ``start_s`` when its first line began,
    in seconds of the stream; its speed in lines a minute and its index;
    how it was found, by its ``tones``, its ``phasing`` alone or its
    ``lines``; whether its lines are framed; how far the station was from
    the channel's centre; its ``pixels``, a row a line, 0 black to 255
    white, as received; why it ended: its ``tone``, the ``next`` chart's,
    ``quiet``, the ``longest`` image, or ``stopped``, none while it comes;
    and how much of it was lost before the decoder."""

    start_s: float
    speed: int
    index: int
    found: str
    framed: bool
    tuning_hz: float
    pixels: np.ndarray = field(repr=False)
    ended: str | None = None
    lost_s: float = 0.0

    @property
    def lines(self) -> int:
        return len(self.pixels)

    @property
    def complete(self) -> bool:
        """Whether it came from its first line to its last."""
        return self.framed and self.ended in ("tone", "next")


def width(index: int) -> int:
    """The pixels of a line, as far apart as the lines are."""
    return round(math.pi * index)


def corrected(pixels: np.ndarray, shift: int = 0, slant_ppm: float = 0.0) -> np.ndarray:
    """A chart's lines moved ``shift`` pixels to the right, and straightened
    when they lean to the right by ``slant_ppm``, the parts per million of a
    line by which each one is off the one before: each pixel the nearest,
    as an average would blur the strokes. The lines given are left as they
    are, so that a correction may be taken back."""
    lines, across = pixels.shape
    moves = np.rint(slant_ppm * 1e-6 * across * np.arange(lines)).astype(np.int64) - shift
    # A chart is one long line, wrapped: what leaves a line on one side is the next one's, or the one before's.
    chart, out = pixels.reshape(-1), np.empty_like(pixels)
    # Line by line, as the places of the longest chart's points would take 340 MiB.
    for line, first in enumerate((np.arange(lines) * across + moves).tolist()):
        if 0 <= first <= (lines - 1) * across:
            out[line] = chart[first:first + across]
            continue
        # Nothing comes before the first line nor after the last one: their own other side.
        places = first + np.arange(across)
        places = np.where(places < 0, places % across, places)
        out[line] = chart[np.where(places >= lines * across, (lines - 1) * across + places % across, places)]
    return out


class _Track:
    """The signal's frequency, kept for ``KEEP_S`` as the running sum of
    each sample times the conjugate of the one before (module docstring).
    A position counts the samples since the start."""

    def __init__(self) -> None:
        taps = lowpass(PASSBAND_HZ + TRANSITION_HZ / 2, TRANSITION_HZ, CHANNEL_RATE_HZ, ATTENUATION_DB)
        self._filter = FftFilter(taps, CHANNEL_RATE_HZ)
        self.delay = (len(taps) - 1) / 2
        self._waiting = np.zeros(0, np.complex64)
        self._latest = np.complex64(0)
        self._keep = round(KEEP_S * CHANNEL_RATE_HZ)
        self._sums = np.zeros(2 * self._keep + 1, np.complex128)    # one longer than the samples: the sum before each
        self._first = 0                 # where the first kept lies
        self._count = 0
        self.base = 0                   # its position
        self._envelopes: deque[float] = deque(maxlen=round(SIGNAL_S * CHANNEL_RATE_HZ / CHUNK))

    @property
    def end(self) -> int:
        return self.base + self._count

    @property
    def given(self) -> int:
        """The samples given so far, those that no chunk took yet too."""
        return self.end + len(self._waiting)

    def add(self, samples: np.ndarray) -> None:
        """Filter ``samples``, whose whole chunks ``step`` then takes."""
        samples = np.asarray(samples, np.complex64)
        filtered = self._filter.process(np.where(np.isfinite(samples), samples, np.complex64(0)))
        self._waiting = np.concatenate((self._waiting, filtered))

    def step(self) -> bool:
        """Take the next chunk, if it has come whole."""
        if len(self._waiting) < CHUNK:
            return False
        chunk, self._waiting = self._waiting[:CHUNK], self._waiting[CHUNK:]
        products = (chunk * np.conj(np.concatenate(([self._latest], chunk[:-1])))).astype(np.complex128)
        self._latest = chunk[-1]
        powers = np.abs(products)
        heard = powers[powers > 0]
        level = float(np.median(heard)) if len(heard) else 1.0
        products /= np.maximum(powers / WEIGHT_MAX, level)
        if self._first + self._count + CHUNK >= len(self._sums):
            kept = self._sums[self._first:self._first + self._count + 1]
            self._sums[:len(kept)] = kept - kept[0]
            self._first = 0
        at = self._first + self._count
        self._sums[at + 1:at + 1 + CHUNK] = self._sums[at] + np.cumsum(products)
        self._count += CHUNK
        drop = max(0, self._count - self._keep)
        self._first += drop
        self._count -= drop
        self.base += drop
        power = np.abs(chunk).astype(np.float64) ** 2
        mean = float(power.mean())
        self._envelopes.append(2.0 - float((power ** 2).mean()) / mean ** 2 if mean > 0 else 0.0)
        return True

    @property
    def signal(self) -> bool:
        """Whether a signal has come lately: the envelope of noise spreads,
        a fax's stays."""
        return sum(self._envelopes) / self._envelopes.maxlen > SIGNAL

    def sums(self, positions: np.ndarray) -> np.ndarray:
        """The running sum at positions, which may fall between two
        samples; those not kept any more, or yet, take the nearest's."""
        places = np.clip(positions - self.base, 0, self._count)
        whole = np.minimum(places.astype(np.int64), self._count - 1)
        before = self._sums[self._first + whole]
        return before + (places - whole) * (self._sums[self._first + whole + 1] - before)

    def between(self, starts: np.ndarray, ends: np.ndarray) -> np.ndarray:
        """The frequency from each start to its end, in hertz from the
        channel's centre."""
        return np.angle(self.sums(ends) - self.sums(starts)) * (CHANNEL_RATE_HZ / (2 * math.pi))

    def latest(self, seconds: float, rate_hz: float, since: float = 0.0) -> np.ndarray | None:
        """The frequency over the latest ``seconds``, ``rate_hz`` times a
        second, none if they began before ``since`` or are not all kept."""
        step = round(CHANNEL_RATE_HZ / rate_hz)
        count = round(seconds * rate_hz)
        start = self.end - count * step
        if start < max(since, self.base):
            return None
        first = self._first + start - self.base
        sums = self._sums[first:first + count * step + 1:step]
        return np.angle(np.diff(sums)) * (CHANNEL_RATE_HZ / (2 * math.pi))


class _Tones:
    """The tones of black and white alternating: ``now`` the one that is
    heard, since ``began``, and ``ended`` where the latest stopped."""

    def __init__(self) -> None:
        count = round(TONE_WINDOW_S * FINE_HZ)
        self._window = np.hanning(count)
        frequencies = np.fft.rfftfreq(count, 1 / FINE_HZ)
        self._bands = {tone: np.abs(frequencies - tone) <= max(tone * TONE_WITHIN, 1.5 * FINE_HZ / count)
                       for tone in (*START_TONES_HZ, STOP_TONE_HZ)}
        self._heard: deque[float | None] = deque([None] * TONE_WINDOWS, TONE_WINDOWS)
        self._chunks = 0
        self.now: float | None = None
        self.began = 0.0
        self.ended = 0.0

    def update(self, track: _Track) -> None:
        """Take the chunk that ``track`` just took."""
        self._chunks += 1
        if self._chunks % TONE_HOP:
            return
        frequency = track.latest(TONE_WINDOW_S, FINE_HZ)
        if frequency is None:
            return
        self._heard.append(self._tone(frequency))
        half = TONE_WINDOW_S / 2 * CHANNEL_RATE_HZ
        if self.now is not None:
            if self.now not in list(self._heard)[-2:]:
                self.now = None
                self.ended = track.end - half - 2 * TONE_HOP * CHUNK
            return
        for tone in self._bands:
            # One window may be missed, a crackle's, but not the first.
            if self._heard[0] == tone and self._heard.count(tone) >= TONE_WINDOWS - 1:
                self.now = tone
                self.began = track.end - 2 * half - (TONE_WINDOWS - 1) * TONE_HOP * CHUNK + half / 2

    def _tone(self, frequency: np.ndarray) -> float | None:
        powers = np.abs(np.fft.rfft((frequency - frequency.mean()) * self._window)) ** 2
        total = float(powers.sum())
        if not total > 0:
            return None
        tone, share = max(((tone, float(powers[band].sum()) / total) for tone, band in self._bands.items()),
                          key=lambda each: each[1])
        swing = math.sqrt(2 * share * float(np.average((frequency - frequency.mean()) ** 2, weights=self._window ** 2)))
        return tone if share >= TONE_SHARE and swing >= TONE_SWING_HZ else None


@dataclass
class _Phasing:
    """The phasing being followed: its speed, the white part of its lines,
    a line's length and the start of the first in samples, the frequencies
    of its black and white, its lines read, and those in a row that were
    not phasing."""

    speed: int
    duty: float
    period: float
    start: float
    black_hz: float
    white_hz: float
    lines: int = 0
    misses: int = 0


@dataclass
class _Lines:
    """The chart being received: its lines' length and the first one's
    start in samples, its levels, and its pixels in an array that grows."""

    chart: Chart
    period: float
    start: float
    black_hz: float
    white_hz: float
    pixels: np.ndarray
    count: int = 0
    quiet_since: float | None = None


class FaxDecoder:
    """The charts of one station (module docstring). ``speed`` and
    ``index`` are imposed, or found when None. ``clock`` is how much
    faster than its rate says the samples come, by the receiver's frequency
    correction (``core.Block.rate_scale``)."""

    def __init__(self, speed: int | None = None, index: int | None = None, clock: float = 1.0) -> None:
        if speed not in (None, *SPEEDS) or index not in (None, *INDEXES):
            raise ValueError(f"no fax at {speed} lines a minute and index {index}")
        self._speed, self._index = speed, index
        self._clock = clock
        self._track = _Track()
        self._tones = _Tones()
        self._since = 0.0                           # nothing before it is read again: the latest chart's end
        self._announced: tuple[int, float] | None = None    # a start's tone: its index and its end
        self._phasing: _Phasing | None = None
        self._lines: _Lines | None = None
        self._chunks = 0
        self._before_s = 0.0                        # of the stream, before what the track counts from
        self._ended: list[Chart] = []

    @property
    def receiving(self) -> Chart | None:
        """The chart being received, its lines so far."""
        return None if self._lines is None else self._lines.chart

    @property
    def now_s(self) -> float:
        """When the latest sample given came, in seconds of the stream, as
        ``Chart.start_s`` counts them."""
        return self._before_s + self._track.given / (CHANNEL_RATE_HZ * self._clock)

    @property
    def signal(self) -> bool:
        """Whether a station is heard."""
        return self._track.signal

    @property
    def stage(self) -> str:
        """What comes: ``chart``, ``phasing``, ``tone``, or ``waiting``."""
        if self._lines is not None:
            return "chart"
        if self._phasing is not None:
            return "phasing"
        return "tone" if self._announced is not None or self._tones.now in START_TONES_HZ else "waiting"

    @property
    def clock(self) -> float:
        return self._clock

    @clock.setter
    def clock(self, clock: float) -> None:
        """Take another clock from the next line on."""
        scale = clock / self._clock
        self._clock = clock
        for each in (self._lines, self._phasing):
            if each is not None and scale != 1.0:
                done = each.count if isinstance(each, _Lines) else each.lines
                each.start += done * each.period * (1 - scale)
                each.period *= scale

    def process(self, samples: np.ndarray, lost_s: float = 0.0) -> list[Chart]:
        """The charts that end within ``samples``, which go on from the
        previous ones but for ``lost_s`` missing before them."""
        if lost_s > 0:
            if lost_s > QUIET_S:
                self._forget(lost_s)
            else:
                if self._lines is not None:
                    self._lines.chart.lost_s += lost_s
                self._take(np.zeros(round(lost_s * CHANNEL_RATE_HZ), np.complex64))
        self._take(samples)
        ended, self._ended = self._ended, []
        return ended

    def finish(self) -> list[Chart]:
        """The chart being received, cut short; the decoder may go on."""
        if self._lines is not None:
            self._close("stopped")
        self._phasing = self._announced = None
        ended, self._ended = self._ended, []
        return ended

    def _forget(self, lost_s: float) -> None:
        """Begin again after more missing than a chart goes on through."""
        if self._lines is not None:
            self._close("quiet")
        self._phasing = self._announced = None
        self._before_s += self._track.end / (CHANNEL_RATE_HZ * self._clock) + lost_s
        self._track = _Track()
        self._tones = _Tones()
        self._since = 0.0

    def _take(self, samples: np.ndarray) -> None:
        self._track.add(samples)
        while self._track.step():
            self._chunks += 1
            self._tones.update(self._track)
            self._start_or_stop()
            if self._lines is not None:
                self._read()
            elif self._phasing is not None:
                self._follow()
            elif self._chunks % 10 == 0:
                self._search()

    def _period(self, speed: int) -> float:
        return 60.0 / speed * CHANNEL_RATE_HZ * self._clock

    # The tones.

    def _start_or_stop(self) -> None:
        tone = self._tones.now
        if tone in START_TONES_HZ:
            if self._lines is not None:
                self._close("next", self._tones.began)
            self._phasing = None
            self._announced = (START_TONES_HZ[tone], math.inf)
        elif self._announced is not None and self._announced[1] == math.inf:
            self._announced = (self._announced[0], self._tones.ended)
            self._since = self._tones.ended
        elif tone == STOP_TONE_HZ:
            if self._lines is not None:
                self._close("tone", self._tones.began)
            self._phasing = self._announced = None
            self._since = float(self._track.end)

    # The start.

    def _search(self) -> None:
        """Look for a phasing, or for lines, every second."""
        if self._announced is not None and self._announced[1] == math.inf:
            return
        frequency = self._track.latest(SEARCH_S, COARSE_HZ, self._since)
        if frequency is not None and self._track.signal:
            self._phasing = self._phasing_in(frequency)
            if self._phasing is not None:
                self._follow()
                return
        if self._announced is None:
            self._search_lines()
        elif self._track.end > self._announced[1] + PHASING_LATEST_S * CHANNEL_RATE_HZ:
            index, end = self._announced
            self._announced = None
            if self._track.signal:
                self._open(self._speed or SPEED, index, "tones", False, end + PHASING_S * CHANNEL_RATE_HZ, None)

    def _phasing_in(self, frequency: np.ndarray) -> _Phasing | None:
        """The phasing that fills ``frequency``, the latest seconds at
        ``COARSE_HZ``."""
        varied = np.clip(frequency, -2 * DEVIATION_HZ, 2 * DEVIATION_HZ)
        varied = varied - varied.mean()
        power = float((varied ** 2).sum())
        if not power > 0:
            return None
        found = (PHASING_SHARE, 0, 0.0, 0)
        for speed in SPEEDS if self._speed is None else (self._speed,):
            across = round(COARSE_HZ * 60 / speed)
            lines = len(varied) // across
            folded = varied[-lines * across:].reshape(lines, across).mean(axis=0)
            for duty in DUTIES:
                form = np.where(np.arange(across) < duty * across, 1.0, 0.0)
                form -= form.mean()
                match = np.fft.irfft(np.fft.rfft(folded) * np.conj(np.fft.rfft(form)), across)
                place = int(np.argmax(match))
                share = lines * float(match[place]) ** 2 / float((form ** 2).sum()) / power
                if match[place] > 0 and share > found[0]:
                    found = (share, speed, duty, place - lines * across)
        _, speed, duty, place = found
        if not speed:
            return None
        period = self._period(speed)
        start = self._track.end + place * CHANNEL_RATE_HZ / COARSE_HZ
        phasing = _Phasing(speed, duty, period, start, -DEVIATION_HZ, DEVIATION_HZ)
        lines = int((self._track.end - start) / period)
        whites, blacks = self._levels(phasing, np.arange(lines))
        phasing.white_hz, phasing.black_hz = float(np.median(whites)), float(np.median(blacks))
        swing = phasing.white_hz - phasing.black_hz
        if not SWING_HZ[0] <= swing <= SWING_HZ[1] or abs(phasing.white_hz + phasing.black_hz) / 2 > TUNING_HZ:
            return None
        if np.mean(whites - blacks > PHASING_MATCH * swing) < PHASING_LINES:
            return None
        return phasing

    def _levels(self, phasing: _Phasing, lines: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The frequencies of the white and of the black of a phasing's
        lines, away from their edges."""
        starts = phasing.start + lines * phasing.period
        edges = [part * phasing.period for part in (0.1 * phasing.duty, 0.9 * phasing.duty, phasing.duty + 0.02, 0.98)]
        return (self._track.between(starts + edges[0], starts + edges[1]),
                self._track.between(starts + edges[2], starts + edges[3]))

    def _follow(self) -> None:
        """Read the phasing's lines that have come, until they are a
        chart's."""
        phasing = self._phasing
        assert phasing is not None
        while phasing.start + (phasing.lines + 1) * phasing.period <= self._track.end:
            white, black = self._levels(phasing, np.array([phasing.lines]))
            swing = phasing.white_hz - phasing.black_hz
            alike = white[0] - black[0] > PHASING_MATCH * swing
            if not alike and not phasing.lines:
                # Still the start's tone: the phasing begins with its first line.
                phasing.start += phasing.period
                continue
            phasing.misses = 0 if alike else phasing.misses + 1
            phasing.lines += 1
            if phasing.misses == PHASING_MISSES:
                self._frame(phasing)
                return

    def _frame(self, phasing: _Phasing) -> None:
        """Begin the chart that follows a phasing, on its latest lines'
        white leading edge and levels."""
        last = phasing.lines - PHASING_MISSES
        first = max(0, last - round(FRAMED_S * CHANNEL_RATE_HZ / phasing.period))
        across = width(INDEX)
        reach = round(min(phasing.duty, 1 - phasing.duty, 0.1) * across * 0.8)
        lines = phasing.start + np.arange(first, last)[:, None] * phasing.period
        columns = np.arange(-reach, reach + 1) * phasing.period / across
        folded = np.angle(np.diff(self._track.sums(lines + columns), axis=1).sum(axis=0))
        folded *= CHANNEL_RATE_HZ / (2 * math.pi)
        whites, blacks = self._levels(phasing, np.arange(first, last))
        phasing.white_hz, phasing.black_hz = float(np.median(whites)), float(np.median(blacks))
        # Where the area under the mean line would step at once from black to white.
        above = float(((folded - phasing.black_hz) / (phasing.white_hz - phasing.black_hz)).sum())
        edge = min(max(reach - above, -reach), reach) * phasing.period / across
        index, found = (self._announced[0], "tones") if self._announced is not None else (INDEX, "phasing")
        self._phasing = self._announced = None
        self._open(phasing.speed, index, found, True, phasing.start + edge + last * phasing.period,
                   (phasing.black_hz, phasing.white_hz))

    def _alike(self, speed: int) -> tuple[float, float] | None:
        """How much the latest lines are like those before them, and how
        much the signal is like itself at the other lags near a line."""
        lag = round(COARSE_HZ * 60 / speed)
        frequency = self._track.latest(ALIKE_S + 1.1 * lag / COARSE_HZ, COARSE_HZ, self._since)
        if frequency is None:
            return None
        varied = np.clip(frequency, -2 * DEVIATION_HZ, 2 * DEVIATION_HZ)
        count = round(ALIKE_S * COARSE_HZ)
        latest = varied[-count:] - varied[-count:].mean()

        def like(lag: int) -> float:
            before = varied[-count - lag:-lag]
            before = before - before.mean()
            powers = float((latest ** 2).sum()) * float((before ** 2).sum())
            return float((latest * before).sum()) / math.sqrt(powers) if powers > 0 else 0.0

        near = [round(lag * (1 + part / 100)) for part in range(-10, 11) if abs(part) > 1]
        return like(lag), max(like(each) for each in near)

    def _search_lines(self) -> None:
        """Find a chart whose start was missed."""
        speed = self._speed or SPEED
        alike = self._alike(speed) if self._track.signal else None
        if alike is None or alike[0] < ALIKE or alike[0] < alike[1] + ALIKE_ABOVE:
            return
        period = self._period(speed)
        start = self._track.end - ALIKE_S * CHANNEL_RATE_HZ - period
        self._open(speed, self._index or INDEX, "lines", False, start, None)

    # The chart.

    def _open(self, speed: int, index: int, found: str, framed: bool, start: float,
              levels: tuple[float, float] | None) -> None:
        index = self._index or index
        period = self._period(speed)
        if levels is None:
            levels = self._guessed(start)
        start_s = self._before_s + (start - self._track.delay) / (CHANNEL_RATE_HZ * self._clock)
        chart = Chart(start_s, speed, index, found, framed, sum(levels) / 2, np.zeros((0, width(index)), np.uint8))
        self._lines = _Lines(chart, period, start, *levels, np.zeros((1024, width(index)), np.uint8))
        self._read()

    def _guessed(self, start: float) -> tuple[float, float]:
        """The levels of a chart without a phasing: white where most of its
        light points are, as a chart is drawn on white, or as it should
        be."""
        starts = np.arange(max(start, self._track.base), self._track.end - 1, CHANNEL_RATE_HZ / COARSE_HZ)
        frequency = self._track.between(starts, starts + CHANNEL_RATE_HZ / COARSE_HZ)
        bins = np.arange(DEVIATION_HZ - TUNING_HZ, DEVIATION_HZ + TUNING_HZ + 1, 25.0)
        counts = np.histogram(frequency, bins)[0]
        shares = np.convolve(counts, np.ones(3), "same") / max(len(frequency), 1)
        best = int(np.argmax(shares))
        white = (bins[best] + bins[best + 1]) / 2 if shares[best] >= LATE_SHARE else DEVIATION_HZ
        return white - 2 * DEVIATION_HZ, white

    def _read(self) -> None:
        """Read the lines that have come whole, then end the chart if
        nothing comes any more."""
        lines = self._lines
        assert lines is not None
        coming = int((self._track.end - lines.start) / lines.period)
        coming = min(coming, LINES_MAX)
        if coming > lines.count:
            while len(lines.pixels) < coming:
                lines.pixels = np.concatenate((lines.pixels, np.zeros_like(lines.pixels)))
            across = lines.pixels.shape[1]
            rows = np.arange(lines.count, coming)[:, None]
            edges = lines.start + (rows + np.arange(across + 1) / across) * lines.period
            sums = self._track.sums(edges)
            frequency = np.angle(np.diff(sums, axis=1)) * (CHANNEL_RATE_HZ / (2 * math.pi))
            grey = (frequency - lines.black_hz) / (lines.white_hz - lines.black_hz)
            lines.pixels[lines.count:coming] = np.rint(255 * np.clip(grey, 0.0, 1.0)).astype(np.uint8)
            lines.count = coming
            lines.chart.pixels = lines.pixels[:coming]
        if lines.count == LINES_MAX:
            self._close("longest")
        elif self._chunks % 10 == 0:
            self._quiet(lines)

    def _quiet(self, lines: _Lines) -> None:
        """End a chart once a minute has passed without a signal, or
        without lines, and leave that minute out."""
        signal = self._track.signal
        alike = self._alike(lines.chart.speed) if signal else (0.0, 0.0)
        if alike is None or alike[0] >= ALIKE_LAST:
            lines.quiet_since = None
        elif lines.quiet_since is None:
            # What was looked at began before.
            lines.quiet_since = self._track.end - (ALIKE_S if signal else SIGNAL_S) * CHANNEL_RATE_HZ
        elif self._track.end - lines.quiet_since >= QUIET_S * CHANNEL_RATE_HZ:
            self._close("quiet", lines.quiet_since)

    def _close(self, why: str, end: float | None = None) -> None:
        """End the chart, at ``end`` when it ended before its latest
        line."""
        lines = self._lines
        assert lines is not None
        self._lines = None
        if end is not None:
            lines.count = min(lines.count, max(0, round((end - lines.start) / lines.period)))
        self._since = float(self._track.end)
        if lines.count >= LINES_MIN:
            lines.chart.ended = why
            lines.chart.pixels = lines.pixels[:lines.count].copy()
            self._ended.append(lines.chart)

