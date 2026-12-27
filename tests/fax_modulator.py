"""Weather charts made up and sent by fax, as a station sends them on
shortwave, for the tests and tools/measure_plugins.py
(docs/design/plugins.md, Weather fax, the twelfth plugin): drawings of a
weather that never was, never a recording.

Written from the WMO's Manual on the Global Telecommunication System
(WMO-No. 386, Volume I, 2009 edition), Part III, section 5, apart from the
plugin's code (radiolack/plugins/fax.py). ``chart`` draws one: the dead
sector that begins each line, white with its black pulse (5.1.3.3), a
frame, the lines of a pressure that random waves make, meridians and
parallels, blocks of strokes in place of the text, and a scale of the
eight greys (5.4.3). ``Transmission`` sends it: 300 Hz of black and white
for the index 576, 675 Hz for 288 (5.2.2), the phasing, its white first,
for 5% or half of each line (5.2.3), the lines, 450 Hz for 5 s, then 10 s
of black (5.2.5), as the frequency of a carrier, 400 Hz below and above
the station's (5.5.2), or 425 Hz as Germany's service gives; each run of
one grey ends at its own time, whatever the sample rate, the phase
computed at each sample's time, not summed. It has a carrier offset and a
clock off by ``clock_ppm``, at an SNR measured in 3 kHz.

``Scene`` lays transmissions over white noise, block after block, with a
carrier alone between them if ``resting``. ``Charts`` sends two short ones
round and round, as the fake rtl_tcp's ``sky`` takes them
(tests/fakes.py)."""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

BLACK, WHITE = 0, 255
DEVIATION_HZ = 400.0
NOISE_BANDWIDTH_HZ = 3_000.0
NOISE_DENSITY = 1.0             # the scenes' noise power per hertz
START_HZ = {576: 300.0, 288: 675.0}
STOP_HZ = 450.0
START_S, PHASING_S, STOP_S, AFTER_S = 5.0, 30.0, 5.0, 10.0
OFFSET_HZ = 50.0                # the carrier's, at most
CLOCK_PPM = 30.0
GREYS = tuple(round(255 * step / 7) for step in range(8))
LEVELS_DB = (0.0, 3.0, 6.0, 10.0, 20.0)
KINDS = ((120, 576, 0.05), (120, 576, 0.5), (120, 576, 0.05), (90, 576, 0.05), (60, 576, 0.5), (240, 576, 0.05),
         (120, 288, 0.05), (60, 288, 0.05))     # speed, index and phasing's white, one chart after another


def across(index: int) -> int:
    return round(math.pi * index)


def _line(pixels: np.ndarray, first: tuple[float, float], last: tuple[float, float], thick: int) -> None:
    """A black line from a row and a column to others."""
    count = int(max(abs(last[0] - first[0]), abs(last[1] - first[1]))) + 1
    rows = np.rint(np.linspace(first[0], last[0], count)).astype(int)
    columns = np.rint(np.linspace(first[1], last[1], count)).astype(int)
    for down in range(thick):
        for right in range(thick):
            pixels[np.minimum(rows + down, len(pixels) - 1), np.minimum(columns + right, pixels.shape[1] - 1)] = BLACK


def chart(rng: np.random.Generator, lines: int, index: int = 576) -> np.ndarray:
    """A chart of ``lines`` lines, 0 black to 255 white, its strokes two
    or three pixels wide."""
    wide = across(index)
    pixels = np.full((lines, wide), WHITE, np.uint8)
    dead = round(0.045 * wide)
    pixels[:, dead // 4:dead // 2] = BLACK
    left, right = dead + 10, wide - 12
    top, bottom = 4, lines - 6
    # The pressure, in steps between its lines: a few waves across the chart.
    rows, columns = np.mgrid[0:lines, 0:wide] / wide
    pressure = np.zeros((lines, wide))
    for _ in range(5):
        turns = rng.uniform(-14, 14, 2)
        pressure += rng.uniform(0.6, 1.6) * np.sin(turns[0] * rows + turns[1] * columns + rng.uniform(0, 2 * math.pi))
    slopes = np.hypot(*np.gradient(pressure)) + 1e-9
    away = np.abs(pressure - np.rint(pressure)) / slopes
    pixels[top:bottom, left:right][away[top:bottom, left:right] < 1.3] = BLACK
    for column in np.linspace(left, right, 7)[1:-1]:
        _line(pixels, (top, column), (bottom, column + rng.uniform(-40, 40)), 2)
    for row in range(top + 150, bottom, 300):
        _line(pixels, (row, left), (row, right), 2)
    # Blocks of strokes, as words and figures are.
    for _ in range(max(2, lines // 25)):
        high, long = 14, int(rng.integers(6, 16))
        row = int(rng.integers(top + 6, max(top + 7, bottom - high - 6)))
        column = int(rng.integers(left + 20, right - 14 * long - 20))
        pixels[row - 4:row + high + 4, column - 6:column + 14 * long + 6] = WHITE
        for letter in range(long):
            at = column + 14 * letter
            for _ in range(3):
                ends = rng.integers(0, 3, 4)
                _line(pixels, (row + 6 * ends[0], at + 4 * ends[1]), (row + 6 * ends[2], at + 4 * ends[3]), 2)
    # The greys, each a square.
    side = min(60, max(8, (bottom - top) // 4), (right - left) // 10)
    for step, grey in enumerate(GREYS):
        pixels[top + 8:top + 8 + side, left + 30 + step * side:left + 30 + (step + 1) * side] = grey
    for column in (left, right - 3):
        pixels[top:bottom, column:column + 3] = BLACK
    pixels[top:top + 3, left:right] = BLACK
    pixels[bottom - 3:bottom, left:right] = BLACK
    return pixels


@dataclass
class Transmission:
    """A chart sent: its first sample ``start``, where its start's tone
    begins, its SNR in 3 kHz, its speed in lines a minute and its index, the
    white part of its phasing's lines, its carrier's offset, its clock's
    error, its phase, and the parts that it leaves out."""

    pixels: np.ndarray = field(repr=False)
    start: int
    level_db: float
    speed: int = 120
    index: int = 576
    duty: float = 0.05
    offset_hz: float = 0.0
    clock_ppm: float = 0.0
    phase: float = 0.0
    deviation_hz: float = DEVIATION_HZ
    start_s: float = START_S
    phasing_s: float = PHASING_S
    stop_s: float = STOP_S
    after_s: float = AFTER_S
    _runs: tuple[np.ndarray, np.ndarray, np.ndarray] | None = field(default=None, repr=False)

    @property
    def scale(self) -> float:
        """How much longer everything lasts, by its clock."""
        return 1 / (1 + self.clock_ppm / 1e6)

    @property
    def line_s(self) -> float:
        return 60 / self.speed * self.scale

    @property
    def phasing_lines(self) -> int:
        return round(self.phasing_s * self.speed / 60)

    @property
    def first_line_s(self) -> float:
        """When its first line begins, from its start."""
        return self.start_s * self.scale + self.phasing_lines * self.line_s

    @property
    def last_line_s(self) -> float:
        """When its last line ends."""
        return self.first_line_s + len(self.pixels) * self.line_s

    @property
    def duration_s(self) -> float:
        return self.last_line_s + (self.stop_s + self.after_s) * self.scale

    @staticmethod
    def _tone(tone_hz: float, seconds: float) -> tuple[np.ndarray, np.ndarray]:
        halves = 2 * round(tone_hz * seconds)
        return np.full(halves, seconds / max(halves, 1)), np.tile([WHITE, BLACK], halves // 2)

    def _made(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """When each run of one grey begins, its frequency, and the cycles
        before it."""
        if self._runs is None:
            line_s = 60 / self.speed
            phasing = (np.tile([self.duty * line_s, (1 - self.duty) * line_s], self.phasing_lines),
                       np.tile([WHITE, BLACK], self.phasing_lines))
            flat = self.pixels.reshape(-1)
            changes = np.concatenate(([0], np.flatnonzero(np.diff(flat)) + 1, [len(flat)]))
            drawn = np.diff(changes) * line_s / self.pixels.shape[1], flat[changes[:-1]]
            parts = [self._tone(START_HZ[self.index], self.start_s), phasing, drawn,
                     self._tone(STOP_HZ, self.stop_s), (np.array([self.after_s]), np.array([BLACK]))]
            lengths = np.concatenate([each[0] for each in parts]) * self.scale
            greys = np.concatenate([each[1] for each in parts]).astype(np.float64)
            tones = self.offset_hz + self.deviation_hz * (greys / 127.5 - 1)
            begins = np.concatenate(([0.0], np.cumsum(lengths)))[:-1]
            cycles = np.concatenate(([0.0], np.cumsum(lengths * tones)))[:-1]
            self._runs = begins, tones, cycles
        return self._runs

    def forget(self) -> None:
        """Let its runs go, which weigh far more than its pixels."""
        self._runs = None

    def end(self, rate_hz: float) -> int:
        return self.start + math.ceil(self.duration_s * rate_hz)

    def samples(self, first: int, count: int, rate_hz: float) -> np.ndarray:
        """Its samples at its level for the scene's samples ``first`` to
        ``first + count``, zero outside it."""
        return self.at((np.arange(first, first + count) - self.start) / rate_hz)

    def at(self, elapsed: np.ndarray) -> np.ndarray:
        """Its samples at times counted in seconds from its start."""
        begins, tones, cycles = self._made()
        run = np.clip(np.searchsorted(begins, elapsed, "right") - 1, 0, None)
        turns = cycles[run] + tones[run] * (elapsed - begins[run])
        amplitude = math.sqrt(10 ** (self.level_db / 10) * NOISE_DENSITY * NOISE_BANDWIDTH_HZ)
        wave = amplitude * np.exp(1j * (self.phase + 2 * math.pi * (turns % 1.0)))
        wave[(elapsed < 0) | (elapsed >= self.duration_s)] = 0
        return wave.astype(np.complex64)


@dataclass
class Scene:
    """Transmissions, one at a time on a channel, over white noise of
    ``NOISE_DENSITY``, as complex samples at ``rate_hz`` centred on their
    channel; a block's noise comes from ``seed`` and the block's start.
    ``resting`` is a carrier's level in dB and its offset, sent while no
    transmission is."""

    rate_hz: float
    transmissions: list[Transmission]
    seed: int = 0
    end: int = 0
    resting: tuple[float, float] | None = None
    _starts: list[int] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        self.transmissions.sort(key=lambda each: each.start)
        self._starts = [each.start for each in self.transmissions]

    def block(self, start: int, count: int, noise: bool = True) -> np.ndarray:
        """Samples ``start`` to ``start + count``."""
        samples = np.zeros(count, np.complex64)
        for index in range(bisect.bisect_left(self._starts, start + count) - 1, -1, -1):
            each = self.transmissions[index]
            if each.end(self.rate_hz) <= start:
                each.forget()
                break
            samples += each.samples(start, count, self.rate_hz)
        if self.resting is not None:
            level_db, offset_hz = self.resting
            amplitude = math.sqrt(10 ** (level_db / 10) * NOISE_DENSITY * NOISE_BANDWIDTH_HZ)
            carrier = np.exp(2j * np.pi * ((np.arange(start, start + count) * offset_hz / self.rate_hz) % 1.0))
            samples = np.where(samples == 0, amplitude * carrier, samples).astype(np.complex64)
        if noise:
            rng = np.random.default_rng((self.seed, start))
            sigma = math.sqrt(NOISE_DENSITY * self.rate_hz / 2)
            samples += rng.normal(0.0, sigma, count) + 1j * rng.normal(0.0, sigma, count)
        return samples


def _sent(rng: np.random.Generator, kind: tuple[int, int, float], lines: int, start: int,
          level_db: float) -> Transmission:
    speed, index, duty = kind
    return Transmission(chart(rng, lines, index), start, level_db, speed, index, duty,
                        float(rng.uniform(-OFFSET_HZ, OFFSET_HZ)), CLOCK_PPM if rng.random() < 0.5 else -CLOCK_PPM,
                        float(rng.uniform(0, 2 * math.pi)), start_s=float(rng.uniform(5.0, 10.0)))


def framed(rate_hz: float, count: int, seed: int, levels: Sequence[float] = LEVELS_DB) -> Scene:
    """``count`` short charts at each level, of every kind in turn, in a
    random order, one after another, a few seconds apart."""
    rng = np.random.default_rng(seed)
    planned = [(level, KINDS[each % len(KINDS)]) for level in levels for each in range(count)]
    transmissions, time_s = [], 3.0
    for place in rng.permutation(len(planned)).tolist():
        level, kind = planned[place]
        lines = max(60, round(30 * kind[0] / 60))
        sent = _sent(rng, kind, lines, round(time_s * rate_hz), level)
        transmissions.append(sent)
        time_s = sent.end(rate_hz) / rate_hz + float(rng.uniform(1.0, 20.0))
    return Scene(rate_hz, transmissions, seed, round(time_s * rate_hz))


def whole(rate_hz: float, level_db: float, seed: int, lines: int = 1200) -> Scene:
    """One chart at 120 lines a minute, ten minutes by default."""
    rng = np.random.default_rng(seed)
    sent = _sent(rng, KINDS[0], lines, round(2 * rate_hz), level_db)
    return Scene(rate_hz, [sent], seed, sent.end(rate_hz) + round(2 * rate_hz))


def joined(rate_hz: float, count: int, level_db: float, seed: int, seconds: float = 90.0) -> list[Scene]:
    """``count`` charts whose first samples come after their start, each
    with ``seconds`` left of its lines."""
    rng = np.random.default_rng(seed)
    scenes = []
    for _ in range(count):
        lines = round(seconds * 2 + rng.uniform(60, 600))
        sent = _sent(rng, KINDS[0], lines, 0, level_db)
        sent.start = -round((sent.last_line_s - seconds) * rate_hz)
        scenes.append(Scene(rate_hz, [sent], int(rng.integers(1 << 30)), sent.end(rate_hz) + round(2 * rate_hz)))
    return scenes


def resting(rate_hz: float, seconds: float, seed: int, level_db: float, offset_hz: float) -> Scene:
    """A station's carrier alone, at rest between two charts."""
    return Scene(rate_hz, [], seed, round(seconds * rate_hz), (level_db, offset_hz))


def quiet(rate_hz: float, seconds: float, seed: int) -> Scene:
    """Noise alone."""
    return Scene(rate_hz, [], seed, round(seconds * rate_hz))


class Charts:
    """Two short charts, one after another round and round every
    ``period_s``, at ``level_db`` in 3 kHz: 240 lines a minute at the index
    576, then 120 at 288, as the fake rtl_tcp's ``sky`` takes them
    (tests/fakes.py): their ``samples`` alone for a span of time, at a rate
    and an offset, over a noise whose RMS the caller gives."""

    def __init__(self, level_db: float = 25.0, seed: int = 5) -> None:
        rng = np.random.default_rng(seed)
        self.sent: list[tuple[float, Transmission]] = []
        time_s = 1.0
        for speed, index, lines in ((240, 576, 60), (120, 288, 40)):
            each = Transmission(chart(rng, lines, index), 0, level_db, speed, index, 0.05, 12.0, 8.0,
                                start_s=4.0, phasing_s=10.0, stop_s=3.0, after_s=1.0)
            self.sent.append((time_s, each))
            time_s += each.duration_s + 1.0
        self.period_s = time_s

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        out = np.zeros(count, np.complex64)
        times = start_s % self.period_s + np.arange(count) / rate_hz
        for begins_s, each in self.sent:
            for turn in range(math.floor(times[-1] / self.period_s) + 1):
                elapsed = times - turn * self.period_s - begins_s
                if elapsed[-1] >= 0 and elapsed[0] < each.duration_s:
                    out += each.at(elapsed)
        out *= noise_rms / math.sqrt(NOISE_DENSITY * rate_hz)
        if offset_hz:
            turns = (offset_hz * start_s) % 1.0 + offset_hz / rate_hz * np.arange(count)
            out *= np.exp(2j * np.pi * (turns % 1.0)).astype(np.complex64)
        return out
