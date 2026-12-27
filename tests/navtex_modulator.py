"""NAVTEX's messages made from known content, as a coast station sends
them, for the tests and tools/measure_plugins.py (docs/design/plugins.md,
NAVTEX, the eleventh plugin): fictitious messages, their positions at
sea, never a recording.

Written from Recommendations ITU-R M.476-5 and M.625-4, collective
B-mode, and the IMO's NAVTEX Manual (MSC.1/Circ.1403/Rev.2), apart from
the plugin's code (radiolack/plugins/navtex.py): ``LETTERS``, ``FIGURES``
and ``CONTROLS`` give each combination of M.476-5's Table 1 as the seven
elements it prints, B the higher tone and Y the lower, the first sent
first, where the decoder holds them as numbers. ``signals`` lays a
broadcast out one signal after another: at least sixteen pairs of phasing
signals before each message (M.625-4, 4.4.2), carriage return and line
feed (4.6.1), ``ZCZC``, a space, the identity, the text, ``NNNN`` (the
manual's Table 3), then two seconds of idle signals alpha (4.6.7.1).
``elements`` sends each signal twice, in the DX position, then in the RX
position five signals later (4.2), the phasing signals 2 and 1 taking the
two positions while nothing is sent.

``Transmission`` sends the elements at 100 bauds by frequency-shift
keying, 170 Hz between its tones (M.476-5, 1.2 and 1.4), its frequency
stepping at each element's edge, at a carrier offset and with a clock off
by ``clock_ppm``, at an SNR measured in 500 Hz as the IMO's circulars give
it; its phase is computed at each sample's time, not summed. ``Scene``
lays transmissions one after another over white noise, block after
block; ``Broadcasts`` sends those of fictitious stations on 518 and
490 kHz round and round."""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

BAUD = 100.0
SHIFT_HZ = 170.0
NOISE_BANDWIDTH_HZ = 500.0
NOISE_DENSITY = 1.0             # the scenes' noise power per hertz
OFFSET_HZ = 50.0                # the carrier's, at most
CLOCK_PPM = 30.0                # M.476-5, 1.2
PHASING_PAIRS = 16              # M.625-4, 4.4.2, at least
IDLE_SIGNALS = 15               # two seconds of alpha, in the DX position
LEVELS_DB = (-2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 6.0, 10.0)

LETTERS = {
    "A": "BBBYYYB", "B": "YBYYBBB", "C": "BYBBBYY", "D": "BBYYBYB", "E": "YBBYBYB", "F": "BBYBBYY", "G": "BYBYBBY",
    "H": "BYYBYBB", "I": "BYBBYYB", "J": "BBBYBYY", "K": "YBBBBYY", "L": "BYBYYBB", "M": "BYYBBBY", "N": "BYYBBYB",
    "O": "BYYYBBB", "P": "BYBBYBY", "Q": "YBBBYBY", "R": "BYBYBYB", "S": "BBYBYYB", "T": "YYBYBBB", "U": "YBBBYYB",
    "V": "YYBBBBY", "W": "BBBYYBY", "X": "YBYBBBY", "Y": "BBYBYBY", "Z": "BBYYYBB",
}
FIGURES = {"-": "A", "?": "B", ":": "C", "3": "E", "8": "I", "(": "K", ")": "L", ".": "M", ",": "N", "9": "O",
           "0": "P", "1": "Q", "4": "R", "'": "S", "5": "T", "7": "U", "=": "V", "2": "W", "/": "X", "6": "Y",
           "+": "Z"}
RETURN, FEED, TO_LETTERS, TO_FIGURES, SPACE = "YYYBBBB", "YYBBYBB", "YBYBBYB", "YBBYBBY", "YYBBBYB"
CONTROLS = {"\r": RETURN, "\n": FEED, " ": SPACE}
ALPHA = "BBBBYYY"               # idle signal alpha, and phasing signal 1
REPETITION = "YBBYYBB"          # phasing signal 2
PHASING = None                  # in ``signals``: phasing signal 2 in the DX position, 1 in the RX

TEXT_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
WORDS = ("TEST", "SHOAL", "BUOY", "UNLIT", "DRIFTING", "GALE", "SEA", "ROUGH", "VISIBILITY", "MODERATE", "WIND",
         "NORTHWEST", "AREA", "KEEP", "CLEAR", "CABLE", "WORK", "LIGHT", "EXERCISE", "VESSEL", "MILES", "OFF")


@dataclass(frozen=True)
class Message:
    """A message as sent: its identity's station, subject and number, and
    its text, lines ended by carriage return and line feed."""

    station: str
    subject: str
    number: int
    text: str

    @property
    def identity(self) -> str:
        return f"{self.station}{self.subject}{self.number:02d}"


def encode(text: str, figures: bool | None = None) -> tuple[list[str], bool | None]:
    """A text's signals, a shift sent where the case changes, or before
    the first letter or figure when the case is not known; and the case
    after it."""
    signals = []
    for character in text:
        if character in CONTROLS:
            signals.append(CONTROLS[character])
            continue
        wanted = character in FIGURES
        if figures is not wanted:
            signals.append(TO_FIGURES if wanted else TO_LETTERS)
            figures = wanted
        signals.append(LETTERS[FIGURES[character] if wanted else character])
    return signals, figures


def signals(messages: Sequence[Message], pairs: int = PHASING_PAIRS, end: bool = True) -> list[str | None]:
    """A broadcast's signals in the DX position, ``PHASING`` for a pair of
    phasing signals. ``end`` False stops at once, no ``NNNN`` for its last
    message nor idle signals after it."""
    sent: list[str | None] = []
    for index, message in enumerate(messages):
        last = index == len(messages) - 1
        sent += [PHASING] * pairs
        ending = "" if last and not end else "\r\nNNNN\r\n\n"
        sent += encode(f"\r\nZCZC {message.identity}\r\n{message.text}{ending}")[0]
    if end:
        sent += [PHASING] * 2 + [ALPHA] * IDLE_SIGNALS
    return sent


def elements(sent: Sequence[str | None]) -> str:
    """The signals on the air: each in its DX position, and again five
    signals later in the RX position, phasing signal 1 there before the
    first."""
    slots = [ALPHA] * (2 * len(sent) + 5)
    for index, signal in enumerate(sent):
        slots[2 * index] = REPETITION if signal is PHASING else signal
        slots[2 * index + 5] = ALPHA if signal is PHASING else signal
    # The DX positions left while the last signals are repeated.
    return "".join(slots)


@dataclass
class Transmission:
    """A station's broadcast in a scene: its first sample ``start``, its
    SNR in 500 Hz, its carrier's offset, its clock's error and its phase."""

    messages: list[Message]
    start: int
    level_db: float
    offset_hz: float = 0.0
    clock_ppm: float = 0.0
    phase: float = 0.0
    pairs: int = PHASING_PAIRS
    ended: bool = True
    _shifts: np.ndarray | None = field(default=None, repr=False)
    _edges: np.ndarray | None = field(default=None, repr=False)

    @property
    def element_s(self) -> float:
        return 1 / (BAUD * (1 + self.clock_ppm / 1e6))

    @property
    def signals(self) -> list[str | None]:
        return signals(self.messages, self.pairs, self.ended)

    def _made(self) -> tuple[np.ndarray, np.ndarray]:
        if self._shifts is None:
            self._shifts = np.array([1.0 if each == "B" else -1.0 for each in elements(self.signals)])
            self._edges = np.concatenate(([0.0], np.cumsum(self._shifts) * self.element_s))
        assert self._edges is not None
        return self._shifts, self._edges

    def end(self, rate_hz: float) -> int:
        return self.start + math.ceil(len(self._made()[0]) * self.element_s * rate_hz)

    def samples(self, first: int, count: int, rate_hz: float) -> np.ndarray:
        """Its samples at its level for the scene's samples ``first`` to
        ``first + count``, zero outside it."""
        return self.at((np.arange(first, first + count) - self.start) / rate_hz)

    def at(self, elapsed: np.ndarray) -> np.ndarray:
        """Its samples at times counted in seconds from its start."""
        shifts, edges = self._made()
        index = np.clip(np.floor(elapsed / self.element_s).astype(np.int64), 0, len(shifts) - 1)
        within_s = elapsed - index * self.element_s
        cycles = self.offset_hz * elapsed + SHIFT_HZ / 2 * (edges[index] + shifts[index] * within_s)
        amplitude = math.sqrt(10 ** (self.level_db / 10) * NOISE_DENSITY * NOISE_BANDWIDTH_HZ)
        wave = amplitude * np.exp(1j * (self.phase + 2 * math.pi * cycles))
        wave[(elapsed < 0) | (elapsed >= len(shifts) * self.element_s)] = 0
        return wave.astype(np.complex64)


@dataclass
class Scene:
    """Transmissions, one at a time on a channel, over white noise of
    ``NOISE_DENSITY``, as complex samples at ``rate_hz`` centred on their
    channel; a block's noise comes from ``seed`` and the block's start."""

    rate_hz: float
    transmissions: list[Transmission]
    seed: int = 0
    end: int = 0
    _starts: list[int] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        self.transmissions.sort(key=lambda each: each.start)
        self._starts = [each.start for each in self.transmissions]

    def block(self, start: int, count: int, noise: bool = True) -> np.ndarray:
        """Samples ``start`` to ``start + count``."""
        samples = np.zeros(count, np.complex64)
        if noise:
            rng = np.random.default_rng((self.seed, start))
            sigma = math.sqrt(NOISE_DENSITY * self.rate_hz / 2)
            samples += rng.normal(0.0, sigma, count) + 1j * rng.normal(0.0, sigma, count)
        for index in range(bisect.bisect_left(self._starts, start + count) - 1, -1, -1):
            each = self.transmissions[index]
            if each.end(self.rate_hz) <= start:
                break
            samples += each.samples(start, count, self.rate_hz)
        return samples


def message(rng: np.random.Generator, words: tuple[int, int] = (6, 30)) -> Message:
    """A fictitious message: words drawn at random, and positions far out
    at sea."""
    lines, line = [], ""
    for _ in range(int(rng.integers(*words))):
        if rng.random() < 0.2:
            word = (f"{rng.integers(40, 50)}-{rng.integers(0, 60):02d}.{rng.integers(0, 10)}S"
                    f" {rng.integers(100, 130)}-{rng.integers(0, 60):02d}.{rng.integers(0, 10)}W")
        else:
            word = str(rng.choice(WORDS))
        if len(line) + len(word) > 38:
            lines.append(line)
            line = ""
        line = f"{line} {word}".strip()
    lines.append(line + ".")
    return Message(str(rng.choice(list("ABCDEFGHIJKLMNOPQRSTUVWX"))), str(rng.choice(list("ABCDEFGHJKLZ"))),
                   int(rng.integers(1, 100)), "\r\n".join(lines))


def _sent(rng: np.random.Generator, messages: list[Message], start: int, level_db: float,
          offset_hz: float) -> Transmission:
    return Transmission(messages, start, level_db, float(rng.uniform(-offset_hz, offset_hz)),
                        CLOCK_PPM if rng.random() < 0.5 else -CLOCK_PPM, float(rng.uniform(0, 2 * math.pi)))


def alone(rate_hz: float, count: int, seed: int, levels: Sequence[float] = LEVELS_DB,
          offset_hz: float = OFFSET_HZ) -> Scene:
    """``count`` messages at each level, one to three in each broadcast,
    the broadcasts in a random order one after another, one to five
    seconds apart, each at a carrier offset within ``offset_hz`` and with
    its clock ``CLOCK_PPM`` off, early or late."""
    rng = np.random.default_rng(seed)
    planned = []
    for level in levels:
        left = count
        while left:
            size = min(left, int(rng.integers(1, 4)))
            planned.append((level, [message(rng) for _ in range(size)]))
            left -= size
    transmissions = []
    time_s = 1.0
    for index in rng.permutation(len(planned)).tolist():
        level, messages = planned[index]
        sent = _sent(rng, messages, round(time_s * rate_hz), level, offset_hz)
        transmissions.append(sent)
        time_s = sent.end(rate_hz) / rate_hz + float(rng.uniform(1.0, 5.0))
    return Scene(rate_hz, transmissions, seed, round(time_s * rate_hz))


def busy(rate_hz: float, seconds: float, seed: int, level_db: float = 10.0,
         centres_hz: Sequence[float] = (0.0,)) -> Scene:
    """Channels centred on ``centres_hz`` that never rest for ``seconds``:
    one broadcast on each, of as many messages as it takes."""
    rng = np.random.default_rng(seed)
    transmissions = []
    for centre_hz in centres_hz:
        messages: list[Message] = []
        while len(elements(signals(messages, end=False))) < seconds * BAUD:
            messages.append(message(rng, (20, 60)))
        sent = _sent(rng, messages, 0, level_db, OFFSET_HZ)
        sent.offset_hz += centre_hz
        transmissions.append(sent)
    return Scene(rate_hz, transmissions, seed, round(seconds * rate_hz))


def quiet(rate_hz: float, seconds: float, seed: int) -> Scene:
    """Noise alone."""
    return Scene(rate_hz, [], seed, round(seconds * rate_hz))


NAVTEX_HZ = 518_000             # where ``Broadcasts`` counts its offsets from
SENT = (
    (0, 1.0, (Message("S", "A", 12, "TEST BUOY UNLIT\r\n45-12.3S 120-04.5W."),
              Message("S", "E", 5, "TEST SEA MODERATE\r\nWIND 25."))),
    (0, 26.0, (Message("U", "D", 7, "TEST LIFEBOAT DRIFTING\r\n46-01.0S 121-10.0W."),)),
    (490_000 - NAVTEX_HZ, 4.0, (Message("T", "B", 3, "TEST GALE\r\nSEA ROUGH."),)),
)
BROADCASTS_S = 42.0


class Broadcasts:
    """``SENT``'s broadcasts, each a channel's offset from ``NAVTEX_HZ``, its
    start and its messages, every ``BROADCASTS_S``, at ``level_db`` in
    500 Hz, as the fake rtl_tcp's ``sky`` takes them (tests/fakes.py): their
    ``samples`` alone for a span of time, at a rate and an offset, over a
    noise whose RMS the caller gives."""

    period_s = BROADCASTS_S

    def __init__(self, level_db: float = 20.0) -> None:
        self.sent = [(start_s, Transmission(list(messages), 0, level_db, float(offset_hz) + 6.0, 12.0))
                     for offset_hz, start_s, messages in SENT]
        assert all(start_s + each.end(1000.0) / 1000 < BROADCASTS_S for start_s, each in self.sent)

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        out = np.zeros(count, np.complex64)
        times = start_s % self.period_s + np.arange(count) / rate_hz
        for begins_s, each in self.sent:
            for turn in range(math.floor(times[-1] / self.period_s) + 1):
                elapsed = times - turn * self.period_s - begins_s
                if elapsed[-1] >= 0 and elapsed[0] < each.end(1000.0) / 1000:
                    out += each.at(elapsed)
        out *= noise_rms / math.sqrt(NOISE_DENSITY * rate_hz)
        if offset_hz:
            turns = (offset_hz * start_s) % 1.0 + offset_hz / rate_hz * np.arange(count)
            out *= np.exp(2j * np.pi * (turns % 1.0)).astype(np.complex64)
        return out
