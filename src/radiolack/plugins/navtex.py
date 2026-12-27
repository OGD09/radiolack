"""NAVTEX (docs/design/plugins.md, NAVTEX, the eleventh plugin): a
channel's samples into the messages that coast stations send to ships.

Written from Recommendations ITU-R M.476-5 and M.625-4, collective
B-mode, and the IMO's NAVTEX Manual, 2023 edition (MSC.1/Circ.1403/
Rev.2): frequency-shift keying at 100 bauds, 170 Hz between its tones;
signals of seven elements, four of them the higher tone (M.476-5, 1.2,
1.4 and 2); each signal sent twice, in the DX position, then in the RX
position five signals later, the two positions taking turns, phasing
signals 2 and 1 filling them while nothing is sent (M.625-4, 4.2 and
4.4); ``ZCZC``, a space, the station's letter, the subject's, two figures,
the text, ``NNNN`` (the manual's 5.1 and Table 3).

``Receiver`` turns the samples into signals, at 2 kS/s, which it brings
the channel's to: a channel filter that did would cost three times as
much. Each tone's amplitude over an element ends at every sample, for
each of ``OFFSETS_HZ``, the carriers that a station's 10 Hz and an
uncorrected receiver leave. At every one of them and at every timing, the
latest ``PAIRS`` pairs of positions are compared: a signal that comes
back as it was five signals later, or the two phasing signals in their
places, ``SYNC_PAIRS`` times, is a station, which white noise makes once
in three months at most. The signals are then read from the first of
those pairs, so that a station joined in the middle of a message, or
whose phasing signals another covered, loses nothing of what came. The
timing and the carrier are followed while signals come, and kept through
a fade of ten seconds; a station found elsewhere takes the place of one
that no longer comes, or that repeats its signals half as often.

A signal is read from both its copies at once: each element's
log-likelihood ratio for non-coherent tones, from the amplitudes and
from the signal's and the noise's levels around it, summed over the two
copies for each of the signals that exist. The likeliest is kept when it
is ``MARGIN`` more likely than any other, on a logarithmic scale, and is
lost otherwise, copies that disagree included: an element of great
amplitude, a crackle's, weighs no more than a sure one, and a fade is
told lost, where each copy taken alone, as the recommendations have it,
exists one time in four by chance.

``Reader`` turns the signals into messages. A signal lost is ``LOST`` in
the text, never guessed. One lost may have been a shift, which leaves the
rest in the wrong case, ``QW`` for ``12``: the text is read once its
message ends, each part between two signals lost in the case that the
shifts around it agree on, and lost too where nothing tells its case
(``_shown``). ``ZCZC`` and ``NNNN`` may miss one of their letters; an
identity may not miss any, or the message has none."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from ..dsp import lowpass

BAUD = 100
SHIFT_HZ = 170.0
CHANNEL_RATE_HZ = 12_000.0
CHANNEL_WIDTH_HZ = 600.0        # the tones, their sidebands, and the carrier 100 Hz off
RATE_HZ = 2_000.0               # the receiver's, 20 samples an element
DOWN = round(CHANNEL_RATE_HZ / RATE_HZ)
# Whole to 300 Hz, and nothing from 1,700 Hz, what would fold onto it.
TAPS = lowpass(RATE_HZ / 2, 2 * (RATE_HZ / 2 - CHANNEL_WIDTH_HZ / 2), CHANNEL_RATE_HZ, 60.0)
OFFSETS_HZ = tuple(range(-100, 101, 10))

ELEMENTS = 7
ELEMENT = round(RATE_HZ / BAUD)                     # samples
PAIR = 2 * ELEMENTS * ELEMENT                       # a DX and an RX position
REPEAT = 5 * ELEMENTS * ELEMENT                     # from a signal to its repetition
SPAN = REPEAT + (ELEMENTS - 1) * ELEMENT            # from a signal's first element to its repetition's last
PAIRS = 20                                          # compared, 2.8 s
SYNC_PAIRS = 6                                      # of them, a station
KEPT_PAIRS = 3                                      # of the latest, a station still there
AROUND = 28 * ELEMENT                               # samples before a signal that tell its levels
FOLLOWED = 20 * PAIR                                # samples that tell the timing and the carrier
KEEP = (PAIRS + 4) * PAIR + SPAN + AROUND
MARGIN = 5.0                                        # how much likelier the signal kept is, in nepers
CERTAIN = 12.0                                      # an element's log-likelihood ratio at most
STRONG = 1.5                                        # an amplitude above the signal's by this is a crackle's

# M.625-4's Table 1, the higher tone 0 and the lower 1, the first element
# sent the most significant bit.
LETTERS = {
    0x0E: "A", 0x58: "B", 0x23: "C", 0x1A: "D", 0x4A: "E", 0x13: "F", 0x29: "G", 0x34: "H", 0x26: "I", 0x0B: "J",
    0x43: "K", 0x2C: "L", 0x31: "M", 0x32: "N", 0x38: "O", 0x25: "P", 0x45: "Q", 0x2A: "R", 0x16: "S", 0x68: "T",
    0x46: "U", 0x61: "V", 0x0D: "W", 0x51: "X", 0x15: "Y", 0x1C: "Z",
}
FIGURES = {
    "A": "-", "B": "?", "C": ":", "E": "3", "I": "8", "K": "(", "L": ")", "M": ".", "N": ",", "O": "9", "P": "0",
    "Q": "1", "R": "4", "S": "'", "T": "5", "U": "7", "V": "=", "W": "2", "X": "/", "Y": "6", "Z": "+",
}
RETURN, FEED, SPACE, TO_LETTERS, TO_FIGURES, BLANK = 0x70, 0x64, 0x62, 0x52, 0x49, 0x54
ALPHA, BETA = 0x07, 0x19                            # the idle signals; alpha is phasing signal 1 too
REPETITION = 0x4C                                   # phasing signal 2
TRAFFIC = (*LETTERS, RETURN, FEED, SPACE, TO_LETTERS, TO_FIGURES, BLANK)
# What ``Signal.code`` says besides a signal received.
PHASING, NO_SIGNAL, GONE = -1, -2, -3               # a pair of phasing signals, a signal lost, the station itself
LOST = "*"                                          # a signal lost, in a text: no character of the code
DOUBTFUL = 0.05                                     # of a text's signals lost: two shifts in a row may be among them

IDLES = 2                                           # signals alpha that end a transmission (M.625-4, 4.6.7.2)
PHASINGS = 8                                        # pairs that end a message without ``NNNN``: more than its pauses
UNFOLLOWED = 72                                     # pairs without a station before it is gone, 10 s
IDENTITY_MAX = 12                                   # signals after ``ZCZC`` among which its identity is sought
CHARACTERS_MAX = 5_000                              # of a message: ten minutes carry 4,286 signals


@dataclass(frozen=True)
class Signal:
    """A signal of the DX position: when it began, in seconds from the
    stream's start, and its code, or ``PHASING``, ``NO_SIGNAL`` or
    ``GONE``."""

    time_s: float
    code: int


@dataclass(frozen=True)
class Message:
    """A message: when its ``ZCZC`` began, its identity (none when it did
    not come whole), its text, its characters lost and whether its
    ``NNNN`` came; each character of the text as received, with when it
    began; and its identity's characters as they came, those lost
    ``LOST``, whole or not."""

    time_s: float
    station: str | None
    subject: str | None
    number: int | None
    text: str
    complete: bool
    characters: tuple[tuple[float, str], ...] = field(default=(), repr=False)
    heard: str = ""

    @property
    def lost(self) -> int:
        return self.text.count(LOST)


def _signs(code: int) -> list[float]:
    """+1 for each element of the higher tone, -1 for the lower."""
    return [-1.0 if code >> (ELEMENTS - 1 - place) & 1 else 1.0 for place in range(ELEMENTS)]


# What may come in a pair of positions: each signal twice, or the two phasing signals.
_PAIRS_OF_CODES = [(code, code) for code in (*TRAFFIC, ALPHA, BETA)] + [(REPETITION, ALPHA)]
_CODES = [*TRAFFIC, ALPHA, BETA, PHASING]
_SIGNS = np.array([_signs(first) + _signs(second) for first, second in _PAIRS_OF_CODES])
_EXISTS = np.zeros(1 << ELEMENTS, bool)
_EXISTS[list(TRAFFIC)] = True

_TAPS = TAPS.astype(np.float32)
_DELAY_S = (len(TAPS) - 1) / 2 / CHANNEL_RATE_HZ
_STEP_HZ = OFFSETS_HZ[1] - OFFSETS_HZ[0]
_APART = round(SHIFT_HZ / _STEP_HZ)                 # from a carrier's lower tone to its higher one, in filters
_TONES_HZ = np.arange(OFFSETS_HZ[0], OFFSETS_HZ[-1] + SHIFT_HZ + 1, _STEP_HZ) - SHIFT_HZ / 2
_OSCILLATORS = np.exp(-2j * np.pi * _TONES_HZ[:, None] * np.arange(PAIR + ELEMENT - 1) / RATE_HZ)
_IN_SIGNAL = ELEMENT * np.arange(ELEMENTS)          # a signal's elements, from the first
_IN_PAIR = np.concatenate((_IN_SIGNAL, _IN_SIGNAL + REPEAT))


def _log_bessel(values: np.ndarray) -> np.ndarray:
    """The logarithm of the modified Bessel function I0."""
    return np.log(np.i0(np.minimum(values, 500.0, dtype=np.float64)))


class Receiver:
    """The signals of the station heard on a channel at
    ``CHANNEL_RATE_HZ``, centred on its frequency."""

    def __init__(self) -> None:
        self._waiting = np.zeros(0, np.complex64)
        self._tail = np.zeros(ELEMENT - 1, np.complex64)
        self._count = 0                                             # samples taken by the tones' filters
        self._tones = np.zeros((len(_TONES_HZ), KEEP), np.float32)  # each tone's amplitude, the latest last
        self._codes = np.zeros((len(OFFSETS_HZ), PAIR + REPEAT), np.uint8)
        self._matches = np.zeros((PAIRS, len(OFFSETS_HZ), PAIR), bool)
        self._offset: int | None = None                             # the station's carrier, in ``OFFSETS_HZ``
        self._next = 0                                              # the sample that ends its next pair's first element
        self._recent: list[bool] = []                               # whether its latest pairs' signals came
        self._without = 0                                           # its latest pairs without a station
        self.found = 0                                              # stations found, for the measure

    def process(self, samples: np.ndarray) -> list[Signal]:
        """The signals that ``samples`` complete, continuing the previous
        ones; samples that are not numbers are taken as silence."""
        samples = np.asarray(samples, np.complex64)
        waiting = np.concatenate((self._waiting, np.where(np.isfinite(samples), samples, np.complex64(0))))
        signals: list[Signal] = []
        start = 0
        while start + DOWN * PAIR + len(TAPS) - DOWN <= len(waiting):
            windows = np.lib.stride_tricks.sliding_window_view(waiting[start:], len(TAPS))[:DOWN * PAIR:DOWN]
            self._filter(windows @ _TAPS)
            signals += self._read()
            signals += self._search()
            start += DOWN * PAIR
        self._waiting = waiting[start:]
        return signals

    def _index(self, sample: int) -> int:
        """Where a sample stands among the amplitudes kept."""
        return sample - self._count + KEEP

    def _filter(self, samples: np.ndarray) -> None:
        """The tones' amplitudes over the element that ends at each of a
        pair's ``samples``, the signals that they make at every carrier and
        timing, and whether each came as a repetition of its first."""
        joined = np.concatenate((self._tail, samples))
        self._tail = joined[PAIR:]
        sums = np.cumsum(joined * _OSCILLATORS, axis=1)
        sums[:, ELEMENT:] -= sums[:, :-ELEMENT].copy()
        self._tones = np.concatenate((self._tones[:, PAIR:], np.abs(sums[:, ELEMENT - 1:])), axis=1, dtype=np.float32)
        self._count += PAIR
        latest = self._tones[:, -(PAIR + (ELEMENTS - 1) * ELEMENT):]
        lower = latest[_APART:] < latest[:-_APART]
        codes = np.zeros((len(OFFSETS_HZ), PAIR), np.uint8)
        for place in range(ELEMENTS):
            codes = codes << 1 | lower[:, place * ELEMENT:place * ELEMENT + PAIR]
        self._codes = np.concatenate((self._codes[:, PAIR:], codes), axis=1)
        first, between = self._codes[:, :PAIR], self._codes[:, PAIR // 2:PAIR // 2 + PAIR]
        self._matches = np.roll(self._matches, -1, axis=0)
        # The idle signals, all the same, are letters repeated at another timing: a signal that the one after it
        # repeats does not count.
        self._matches[-1] = ((first == codes) & _EXISTS[first] & (first != between)
                             | (first == REPETITION) & (codes == ALPHA))

    # The search.

    def _search(self) -> list[Signal]:
        """Find a station while none comes, or one that repeats its signals
        twice as often as the one followed, and read it from the first of
        the pairs compared: another that begins as the first stops would
        else be read at the first one's timing, where some of its signals
        exist too."""
        counts = self._matches.sum(axis=0, dtype=np.uint8)
        most = int(counts.max())
        if most < SYNC_PAIRS:
            return []
        # A pair's first element ends at its place among the samples of the first pair compared.
        first = self._count - (ELEMENTS - 1) * ELEMENT - PAIR - REPEAT - (PAIRS - 1) * PAIR
        if self._offset is not None and sum(self._recent) >= KEPT_PAIRS:
            near = (self._next - first + np.arange(-ELEMENT // 2, ELEMENT // 2 + 1)) % PAIR
            if most < 2 * int(counts[max(self._offset - 1, 0):self._offset + 2, near].max()):
                return []
        offsets, places = np.nonzero(counts == most)
        starts = first + places
        elements = self._index(starts)[:, None] + ELEMENT * np.arange(2 * ELEMENTS * PAIRS)
        higher, lower = self._tones[offsets[:, None] + _APART, elements], self._tones[offsets[:, None], elements]
        best = int(np.argmax(np.abs(higher - lower).sum(axis=1)))
        offset, start = int(offsets[best]), int(starts[best])
        if self._offset is not None:
            away = (start - self._next + PAIR // 2) % PAIR - PAIR // 2
            if abs(away) <= ELEMENT // 2 and abs(offset - self._offset) <= 1:
                self._recent = [True] * KEPT_PAIRS          # the station followed, come back
                return []
        signals = [self._gone()] if self._offset is not None else []
        self._offset, self._next = offset, start
        self._recent, self._without = [], 0
        self.found += 1
        return signals + self._read()

    def _gone(self) -> Signal:
        self._offset = None
        self._recent = []
        return self._signal(self._next, GONE)

    @staticmethod
    def _signal(start: int, code: int) -> Signal:
        return Signal((start + 1 - ELEMENT) / RATE_HZ + _DELAY_S, code)

    # The station followed.

    def _read(self) -> list[Signal]:
        """The signals of the pairs that have come whole."""
        signals = []
        while self._offset is not None and self._next + SPAN + 1 < self._count:
            code = self._pair(self._offset, self._index(self._next))
            signals.append(self._signal(self._next, code))
            self._recent = [*self._recent[-(PAIRS - 1):], code != NO_SIGNAL]
            coming = sum(self._recent)
            self._without = 0 if coming >= KEPT_PAIRS else self._without + 1
            if 2 * coming >= PAIRS:
                self._follow()
            self._next += PAIR
            if self._without >= UNFOLLOWED:
                signals.append(self._gone())
        return signals

    def _pair(self, offset: int, index: int) -> int:
        """The signal whose first element ends at ``index`` among the
        amplitudes kept, from its two copies."""
        around = slice(index - AROUND, index + SPAN + 1, ELEMENT)
        higher, lower = self._tones[offset + _APART], self._tones[offset]
        present = np.median(np.maximum(higher[around], lower[around])) ** 2
        noise = np.median(np.minimum(higher[around], lower[around])) ** 2 / math.log(2)
        if not noise < present:             # silence
            return NO_SIGNAL
        level = math.sqrt(present - noise)
        noise = max(noise, present * 1e-3)
        higher, lower = higher[index + _IN_PAIR], lower[index + _IN_PAIR]
        weights = np.minimum(1.0, STRONG * level / np.maximum(np.maximum(higher, lower), 1e-30))
        ratios = _log_bessel(2 * level * weights * higher / noise) - _log_bessel(2 * level * weights * lower / noise)
        scores = _SIGNS @ np.clip(ratios, -CERTAIN, CERTAIN) / 2
        second, first = np.argpartition(scores, -2)[-2:]
        return _CODES[first] if scores[first] - scores[second] >= MARGIN else NO_SIGNAL

    def _follow(self) -> None:
        """Move the timing by a sample, and the carrier by a step, where
        the tones have stood out better lately."""
        assert self._offset is not None
        last = self._index(self._next + SPAN)

        def apart(offset: int, end: int) -> float:
            elements = slice(end - FOLLOWED, end + 1, ELEMENT)
            return float(np.abs(self._tones[offset + _APART, elements] - self._tones[offset, elements]).sum())

        timings = [apart(self._offset, last + move) for move in (-1, 0, 1)]
        self._next += int(np.argmax(timings)) - 1
        carriers = [offset for offset in (self._offset, self._offset - 1, self._offset + 1)
                    if 0 <= offset < len(OFFSETS_HZ)]
        self._offset = max(carriers, key=lambda offset: apart(offset, last))


@dataclass
class _Open:
    """A message being read: its first signal's time, the signals of its
    identity until it is known, those of its text, and whether the text
    begins in figures, None where nothing tells."""

    time_s: float
    identity: list[int] | None = field(default_factory=list)
    station: str | None = None
    subject: str | None = None
    number: int | None = None
    text: list[Signal] = field(default_factory=list)
    figures: bool | None = True
    heard: str = ""


def _heard(codes: Sequence[int]) -> str:
    """The identity's characters in the signals after ``ZCZC``, as they
    came: two letters, then figures, whatever shifts were lost."""
    heard = ""
    for code in codes:
        if code in (RETURN, FEED):
            break
        if code == NO_SIGNAL:
            heard += LOST
        elif code in LETTERS:
            letter = LETTERS[code]
            heard += letter if len(heard) < 2 else FIGURES.get(letter, letter)
    return heard


def _identity(codes: Sequence[int]) -> tuple[str, str, int] | None:
    """The station, the subject and the number that the signals after
    ``ZCZC`` say: None unless the four came. The space before them and the
    shift to figures between them may be lost, which takes nothing from
    them; any other signal lost may be one of the four."""
    letters: list[str] = []
    shifts, lost = [], []               # each by the letters before it
    for code in codes:
        if code in LETTERS:
            letters.append(LETTERS[code])
        elif code == TO_FIGURES:
            shifts.append(len(letters))
        elif code == NO_SIGNAL:
            lost.append(len(letters))
    allowed = ([] if SPACE in codes else [0]) + ([] if shifts else [2])
    if len(letters) != 4 or any(place != 2 for place in shifts) or any(place not in allowed for place in lost) \
            or len(set(lost)) != len(lost):
        return None
    number = "".join(FIGURES.get(letter, "") for letter in letters[2:])
    return (letters[0], letters[1], int(number)) if len(number) == 2 and number.isdecimal() else None


def _shown(codes: Sequence[int], figures: bool | None, complete: bool) -> list[str]:
    """The character of each of a text's signals, none for a shift. The
    text begins in figures or not, and a complete one ends in letters, as
    ``NNNN`` does."""
    cases: list[bool | None] = [None] * len(codes)
    doubtful = codes.count(NO_SIGNAL) > DOUBTFUL * len(codes)
    ends = [index for index, code in enumerate(codes) if code in (TO_LETTERS, TO_FIGURES)]
    starts = [0, *(end + 1 for end in ends)]
    before = [figures, *(codes[end] == TO_FIGURES for end in ends)]
    # A shift changes the case, so that it tells the one before it; not from a station that repeats its shifts.
    after: list[bool | None] = [codes[end] == TO_LETTERS for end in ends]
    if any(one is not None and one != other and NO_SIGNAL not in codes[start:end]
           for one, other, start, end in zip(before, after, starts, ends)):
        after = [None] * len(ends)
    for start, end, first, last in zip(starts, [*ends, len(codes)], before, [*after, False if complete else None]):
        cases[start:end] = _cases(codes[start:end], first, last, doubtful)
    return [_character(code, case) for code, case in zip(codes, cases)]


def _cases(codes: Sequence[int], first: bool | None, last: bool | None, doubtful: bool) -> list[bool | None]:
    """Whether each of the signals between two shifts is a figure: known
    before the first one lost, by ``first``, after the last one lost, by
    ``last``, and wherever a letter without a figure stands; between two
    signals lost otherwise, what stands on both sides, where they agree
    and few signals are lost."""
    parts: list[list[int]] = [[]]
    for index, code in enumerate(codes):
        if code == NO_SIGNAL:
            parts.append([])
        else:
            parts[-1].append(index)
    known: list[bool | None] = [
        False if any(code in LETTERS and LETTERS[code] not in FIGURES for code in (codes[index] for index in part))
        else None for part in parts]
    if last is not None and known[-1] is None:
        known[-1] = last
    if first is not None:
        known[0] = first
    cases: list[bool | None] = [None] * len(codes)
    for place, part in enumerate(parts):
        case = known[place]
        if case is None and not doubtful:
            left = next((each for each in reversed(known[:place]) if each is not None), None)
            right = next((each for each in known[place + 1:] if each is not None), None)
            case = left if left == right else None
        for index in part:
            cases[index] = case
    return cases


def _character(code: int, figure: bool | None) -> str:
    """A signal's character, ``figure`` telling its case, None where
    nothing does."""
    if code in LETTERS:
        letter = LETTERS[code]
        return LOST if figure is None else FIGURES.get(letter, LOST) if figure else letter
    return {NO_SIGNAL: LOST, RETURN: "\r", FEED: "\n", SPACE: " "}.get(code, "")


class Reader:
    """The messages that a channel's signals make."""

    def __init__(self) -> None:
        self._open: _Open | None = None
        self._latest: list[Signal] = []         # the latest signals but the shifts, to find ``ZCZC`` and ``NNNN``
        self._idles = self._phasings = 0        # in a row

    def process(self, signals: Sequence[Signal]) -> list[Message]:
        """The messages that ``signals`` end."""
        messages: list[Message] = []
        for signal in signals:
            self._take(signal, messages)
        return messages

    def _take(self, signal: Signal, messages: list[Message]) -> None:
        code = signal.code
        self._idles = self._idles + 1 if code == ALPHA else 0
        self._phasings = self._phasings + 1 if code == PHASING else 0
        if code == GONE or self._idles == IDLES or self._phasings == PHASINGS:
            self._close(messages, False)
            self._latest.clear()
            return
        if code in (ALPHA, BETA, PHASING, BLANK):
            return
        if code not in (TO_LETTERS, TO_FIGURES):
            self._latest = [*self._latest[-3:], signal]
            if self._reads("Z", "C", "Z", "C"):
                self._drop_latest()
                self._close(messages, False)
                self._open = _Open(self._latest[0].time_s)
                self._latest.clear()
                return
        if self._open is None:
            return
        if self._open.identity is not None:
            self._open.identity.append(code)
            if code in (RETURN, FEED) or sum(each in LETTERS for each in self._open.identity) == 4 \
                    or len(self._open.identity) == IDENTITY_MAX:
                found = _identity(self._open.identity)
                self._open.heard = _heard(self._open.identity)
                if found is not None:
                    self._open.station, self._open.subject, self._open.number = found
                elif TO_LETTERS in self._open.identity:         # the text has begun
                    self._open.figures = False
                elif code not in (RETURN, FEED):
                    self._open.figures = None
                self._open.identity = None
            return
        self._open.text.append(signal)
        if code not in (TO_LETTERS, TO_FIGURES) and self._reads("N", "N", "N", "N"):
            self._drop_latest()
            self._close(messages, True)
        elif len(self._open.text) >= CHARACTERS_MAX:
            self._close(messages, False)

    def _reads(self, *letters: str) -> bool:
        """Whether the latest signals are those letters', one lost at
        most."""
        if len(self._latest) < len(letters):
            return False
        came = [LETTERS.get(signal.code) == letter for signal, letter in zip(self._latest, letters)]
        lost = [signal.code == NO_SIGNAL for signal in self._latest]
        return sum(came) >= len(letters) - 1 and all(one or other for one, other in zip(came, lost))

    def _drop_latest(self) -> None:
        """Take the latest signals out of the text."""
        if self._open is not None:
            self._open.text = [each for each in self._open.text if each.time_s < self._latest[0].time_s]

    def _close(self, messages: list[Message], complete: bool) -> None:
        opened, self._open = self._open, None
        if opened is None:
            return
        shown = _shown([each.code for each in opened.text], opened.figures, complete)
        # Without ``NNNN``, what is lost at the end may be ``NNNN`` itself, or come after the station stopped.
        lines = "".join(shown).replace("\r", "").lstrip(" \n").rstrip(" \n" if complete else " \n" + LOST).split("\n")
        heard = opened.heard if opened.identity is None else _heard(opened.identity)
        messages.append(Message(opened.time_s, opened.station, opened.subject, opened.number,
                                "\n".join(line.rstrip(" ") for line in lines), complete,
                                tuple((each.time_s, character) for each, character in zip(opened.text, shown)
                                      if character), heard))
