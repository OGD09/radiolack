"""FLEX, the pagers' second protocol (docs/design/plugins.md, FLEX in
Pagers): a channel's samples into the messages they carry, at 1600 and
3200 symbols a second, in two- or four-level FSK, in either polarity.

Recommendation ITU-R M.584-2 (11/1997), Annex 2, describes FLEX's
frames: 15 cycles an hour, 128 frames a cycle, a frame of 1.875 s, its
synchronisation and Frame Information Word at 1600 bit/s (90 ms), a
second synchronisation of 25 ms at the frame's rate, then 11 blocks of
160 ms (1.1); its codewords those of Annex 1, a BCH (31,21) code whose
generator is x^10 + x^9 + x^8 + x^6 + x^5 + x^3 + 1 and a bit of even
parity, the information's least significant bit sent first (1.4); a
block's codewords of each phase sent bit after bit across the eight
(1.3). FLEX's specification, Motorola's, is not public; the rest is
ported from multimon-ng's FLEX decoder
(https://github.com/EliasOenal/multimon-ng, demod_flex.c at commit
1885e754688b7190d89250369c2585a7adee9bf4, 2026-09-27), adapted from GNU
Radio's, rewritten for NumPy's arrays:

    Copyright 2004,2006,2010 Free Software Foundation, Inc.
    Copyright (C) 2015 Craig Shelley (craig@microtron.org.uk)
    Copyright (C) 2024 Jason Lingohr (jason@lucid.net.au)

    GNU Radio is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 3, or (at your option)
    any later version.

What it takes from there: the synchronisation's rate words (``MODES``)
and its fixed marker, each with fewer than four bits wrong; a frame's
layout, the Frame Information Word read from the synchronisation's 81st
bit with its checksum, the second synchronisation skipped and the data
read for 1760 ms; the symbols' bits, phase A from a symbol's sign and
phase B from its level, inner or outer, the outer three times the inner,
and at 3200 symbols a second phases A and B, then C and D, on
alternating symbols; a phase's block of 256 bits taken eight codewords
at a time, each codeword's bits least significant first; a phase's Block
Information Word, its address and vector fields, a vector for each
address, and the vector's type, message start and length; the short
addresses, an address word less 32,768 its capcode; the alphanumeric
message's header, its fragment and continuation, its first fragment's
signature left out and three seven-bit characters a word, End of Text
left out; the numeric message's digits, four bits each across its
words, after two bits or a numbered one's ten, the fill left out; the
short message's three digits or a tone alone; any other type's words in
hexadecimal; and the short instruction that assigns a temporary
address, by which a group's message reaches several capcodes in a later
frame. Where multimon-ng reads every sample in turn, this module sums
the discriminator over each symbol at every sample, as ``pocsag`` does,
seeks the synchronisation at every timing at once, follows the timing
block after block, keeps a phase's other pages when one's codewords
fail, checks the checksums that the Recommendation gives the Block
Information Word and the vectors too (1.4.1), and those that Texas
Instruments' SPRA193 gives an alphanumeric or secure message's fragment
(2.4.1, 2.5.1) and a numeric message (2.2.2), whose message is dropped
whole when its own fails and counted (``Receiver.refused``, of ``Receiver.checked``), a binary
one's 12 bits (2.3.1) unread, leaves out a page whose
vector gives its message no word, takes a group's message only in the
frame that its instructions named, as sixteen temporary addresses serve
every group, and puts a message's fragments back together before it
returns it, whole or not at all (``Assembler``). Long addresses, which
multimon-ng does not read either, are left out.

The code does not tell samples lost, nor does it fail on an idle block's
codewords, all 0 or all 1, wherever they are read:
``Receiver.restart`` tells of samples missing before the next. The frame
being read ends there, its pages that had arrived whole kept, and the
next one is found by its synchronisation.

The polarity: the synchronisation's words as multimon-ng compares them
read a binary 1 at the lower frequency, and the data at the higher, a
convention that McCulley (Virginia Tech, 1997, 2.2) and Texas
Instruments' SPRA193 (Table 3-7) give for the data; US patent 6,396,411
(Figure 2) gives the synchronisation's 16 bits after its first rate
word, alternating from 0, which are the marker's last 16 read that way.
``MARKER`` is the marker as the air carries it with a 1 at the higher
frequency.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from radiolack.plugins import pocsag

CHANNEL_RATE_HZ = pocsag.CHANNEL_RATE_HZ        # 24 and 12 samples a symbol
SYNC_BAUD = 1_600
BAUDS = (1_600, 3_200)
# The rate words as multimon-ng compares them, a 1 at the lower frequency: symbols a second, levels.
MODES = {0x870C: (1600, 2), 0xB068: (1600, 4), 0x7B18: (3200, 2), 0xDEA0: (3200, 4), 0x4C7C: (3200, 4)}
MARKER = 0xA6C6AAAA ^ 0xFFFFFFFF                # 0x59395555, a 1 at the higher frequency
SYNC_ERRORS = 3                                 # bits wrong at most in the marker and each rate word
MARKER_BITS = 32
MARKER_FIRST = 16                               # the marker's first bit after the first rate word's
FIW_FIRST = 80                                  # the Frame Information Word's first bit
SYNC_BITS = FIW_FIRST + 32                      # the 1600 bit/s part from the first rate word on
SYNC2_S = 0.025
BLOCK_S = 0.160
BLOCKS = 11
BLOCK_WORDS = 8
PHASE_WORDS = BLOCKS * BLOCK_WORDS              # 88
PHASES = "ABCD"
SLICE = 2.0 / 3.0                               # between the inner and outer levels, in the outer's units
FRAMES_PER_CYCLE = 128
CYCLES = 15
FRAMES_KEPT = CYCLES * FRAMES_PER_CYCLE         # a frame's number within the hour
SHORT_ADDRESSES = range(0x008001, 0x1E0001)
ADDRESS_OFFSET = 0x8000                         # a short address word less this, its capcode
TEMPORARY_ADDRESSES = range(0x1F7800, 0x1F7810)  # a group's, assigned by a short instruction
NUMERIC = "0123456789 U -]["                    # by value; 0xC, the space, fills
NUMERIC_FILL = 0xC
ETX = 0x03
CORRECTIONS = pocsag.CORRECTIONS                # a codeword's bits corrected, its parity counted
MAX_CORRECTIONS = pocsag.MAX_CORRECTIONS
SEARCH_CHUNK = 8_192                            # timings searched at a time
FRAGMENTS_KEPT_S = 240.0                        # a message's fragments wait this long for the next
FRAGMENTS_MAX = 1_000                           # the messages that wait for one
MESSAGE_WORDS_MAX = pocsag.MESSAGE_WORDS_MAX    # a message's, every fragment's together: 6,000 characters
GROUP_CAPCODES_MAX = 1_000
GROUPS_KEPT_S = 480.0                           # a group's assignment waits this long for its message

# A vector's types.
SECURE, INSTRUCTION, SHORT, NUMERIC_STANDARD, NUMERIC_SPECIAL, ALPHANUMERIC, BINARY, NUMERIC_NUMBERED = range(8)
NUMERIC_TYPES = frozenset({NUMERIC_STANDARD, NUMERIC_SPECIAL, NUMERIC_NUMBERED})
KINDS = {SECURE: "alphanumeric", ALPHANUMERIC: "alphanumeric", NUMERIC_STANDARD: "numeric",
         NUMERIC_SPECIAL: "numeric", NUMERIC_NUMBERED: "numeric", SHORT: "tone", BINARY: "binary"}

_REVERSE_BYTE = bytes(int(f"{value:08b}"[::-1], 2) for value in range(256))


def reverse32(word: int) -> int:
    """A 32-bit word's bits in the opposite order."""
    return int.from_bytes(word.to_bytes(4, "little").translate(_REVERSE_BYTE), "big")


def correct(word: int, most: int = CORRECTIONS) -> tuple[int, int] | None:
    """A codeword as received, its first bit on the air its least
    significant, corrected, and the bits corrected, its parity counted:
    POCSAG's code, whose first bit on the air is its most significant.
    None when it needs more than ``most``."""
    corrected = pocsag.correct(reverse32(word), most)
    if corrected is None:
        return None
    return reverse32(corrected[0]), corrected[1]


def checksum_ok(information: int) -> bool:
    """The checksum of a Frame Information Word, a Block Information Word
    or a vector: its 4-bit groups and its last bit sum to 15, modulo 16,
    which an idle block's words, all 0 or all 1, do not."""
    total = sum(information >> shift & 0xF for shift in range(0, 20, 4)) + (information >> 20 & 1)
    return total & 0xF == 0xF


def message_ok(vector_type: int, vector: int, words: tuple[int, ...]) -> bool:
    """A message's own check, from its vector and its 21-bit words, a
    fragment's by itself: the sum of its words' bits 0 to 7, 8 to 15 and 16
    to 20, its check's bits taken as 0, complemented, the ten lowest bits
    of an alphanumeric or secure one's in its first word; a numeric one's
    shortened to eight bits, whose two highest are added to the six others,
    its four lowest bits in the vector and two in its first word. True for
    the other types."""
    if vector_type in (SECURE, ALPHANUMERIC):
        sent, first = words[0] & 0x3FF, words[0] & ~0x3FF
    elif vector_type in NUMERIC_TYPES:
        sent, first = vector >> 17 & 0xF | (words[0] & 0x3) << 4, words[0] & ~0x3
    else:
        return True
    total = sum((word & 0xFF) + (word >> 8 & 0xFF) + (word >> 16) for word in (first, *words[1:]))
    if vector_type in NUMERIC_TYPES:
        return sent == ~((total >> 6 & 0x3) + (total & 0x3F)) & 0x3F
    return sent == ~total & 0x3FF


@dataclass(frozen=True)
class Page:
    """One address's page in a frame, as the frame carries it: its
    vector's type, the vector word, its message's 21-bit words (none for
    a short message or an instruction, whose content is the vector's),
    and the bits corrected in them."""

    time_s: float
    baud: int
    levels: int
    phase: str
    cycle: int
    frame: int
    address: int
    vector_type: int
    vector: int
    words: tuple[int, ...]
    corrected: int

    @property
    def capcode(self) -> int:
        return self.address - ADDRESS_OFFSET

    @property
    def temporary(self) -> bool:
        return self.address in TEMPORARY_ADDRESSES

    @property
    def hour_frame(self) -> int:
        """Its frame's number within the hour."""
        return self.cycle * FRAMES_PER_CYCLE + self.frame


@dataclass(frozen=True)
class Message:
    """A message whole, to ``capcodes`` (several for a group's), of
    ``kind``, alphanumeric, numeric, tone or binary: its text (a short
    message's digits, a binary one's words in hexadecimal, nothing for a
    tone alone), its last fragment's frame, and the bits corrected in
    all of them."""

    time_s: float
    baud: int
    levels: int
    phase: str
    cycle: int
    frame: int
    capcodes: tuple[int, ...]
    kind: str
    text: str
    corrected: int
    fragments: int = 1

    @property
    def mode(self) -> str:
        """multimon-ng's name of its mode: symbols a second and levels."""
        return f"{self.baud}/{self.levels}"


# A frame's content.

def phase_pages(words: list[int | None], counts: list[int], time_s: float, baud: int, levels: int,
                phase: str, cycle: int, frame: int) -> list[Page]:
    """The pages that a phase's 88 codewords carry, each codeword's
    information or None where it failed: a page whose address, vector or
    message codewords failed is left out, as is one whose vector fails
    its checksum, or places its message's words outside their field or
    gives it none."""
    biw = words[0]
    if biw is None or not checksum_ok(biw):
        return []
    vectors = biw >> 10 & 0x3F
    addresses = (biw >> 8 & 0x3) + 1
    messages = 2 * vectors - addresses             # the message field's first codeword
    if vectors < addresses or messages > PHASE_WORDS:
        return []
    pages = []
    for place in range(addresses, vectors):
        address = words[place]
        vector = words[vectors + place - addresses]
        if address is None or vector is None or not checksum_ok(vector):
            continue
        if address not in SHORT_ADDRESSES and address not in TEMPORARY_ADDRESSES:
            continue                                # a long address, or another kind
        kind = vector >> 4 & 0x7
        start = vector >> 7 & 0x7F
        if kind in (SHORT, INSTRUCTION):
            end = start = 0
        else:
            end = start + ((vector >> 14 & 0x7) + 1 if kind in NUMERIC_TYPES else vector >> 14 & 0x7F)
            if not messages <= start < end <= PHASE_WORDS:
                continue
        message = words[start:end]
        if any(word is None for word in message):
            continue
        used = [place, vectors + place - addresses, *range(start, end)]
        pages.append(Page(time_s, baud, levels, phase, cycle, frame, address, kind, vector,
                          tuple(word for word in message if word is not None),
                          sum(counts[index] for index in used)))
    return pages


def numeric_text(words: tuple[int, ...], skip: int) -> str:
    """A numeric message's digits, four bits each, least significant
    first, across its 21-bit words after ``skip`` bits; the fill left
    out."""
    bits = [word >> place & 1 for word in words for place in range(21)][skip:]
    digits = []
    for start in range(0, len(bits) - 3, 4):
        value = bits[start] | bits[start + 1] << 1 | bits[start + 2] << 2 | bits[start + 3] << 3
        if value != NUMERIC_FILL:
            digits.append(NUMERIC[value])
    return "".join(digits)


def short_text(vector: int) -> str:
    """A short message's three digits, or nothing for a tone alone."""
    if vector >> 7 & 0x3:
        return ""
    return "".join(NUMERIC[vector >> shift & 0xF] for shift in (9, 13, 17))


def characters(words: tuple[int, ...], first: bool) -> str:
    """An alphanumeric fragment's text: three seven-bit characters a word
    after the header word, the first fragment's signature left out, End
    of Text left out."""
    codes = []
    for index, word in enumerate(words[1:]):
        for place, shift in enumerate((0, 7, 14)):
            if first and index == 0 and place == 0:
                continue                            # the signature
            code = word >> shift & 0x7F
            if code != ETX:
                codes.append(code)
    return "".join(map(chr, codes))


def binary_text(words: tuple[int, ...]) -> str:
    return " ".join(f"{word:06x}" for word in words)


@dataclass
class _Fragments:
    capcodes: tuple[int, ...]
    texts: list[str]
    words: int
    corrected: int
    count: int
    last_s: float


class Assembler:
    """The messages that pages make: an alphanumeric message's fragments
    put back together, a message returned only whole, and a group's
    message returned once, for the capcodes that short instructions
    assigned to its temporary address in its frame."""

    def __init__(self) -> None:
        self._fragments: dict[tuple[int, int], _Fragments] = {}     # by address and message number
        # By temporary address and frame within the hour, the capcodes assigned and the latest instruction's time.
        self._groups: dict[tuple[int, int], tuple[list[int], float]] = {}
        self.refused = 0                            # messages dropped by their own check
        self.checked = 0                            # those and the whole ones whose check passed

    def pages(self, pages: list[Page]) -> list[Message]:
        """The messages that a frame's ``pages`` complete."""
        messages = []
        if pages:
            self._expire(pages[0])
        for page in pages:
            if page.vector_type == INSTRUCTION:
                self._assign(page)
                continue
            capcodes: tuple[int, ...] = (page.capcode,)
            if page.temporary:
                group = self._groups.pop((page.address, page.hour_frame), None)
                capcodes = tuple(group[0]) if group is not None else ()
            message = self._message(page, capcodes)
            if message is not None:
                messages.append(message)
        return messages

    def forget_fragments(self) -> None:
        """Drop the messages that wait for a fragment."""
        self._fragments.clear()

    def _assign(self, page: Page) -> None:
        """A short instruction: a temporary address for this capcode,
        whose message comes in the frame that it names."""
        if page.temporary or page.vector >> 7 & 0x7:
            return                                  # an instruction of another kind
        target = page.vector >> 10 & 0x7F
        temporary = TEMPORARY_ADDRESSES[page.vector >> 17 & 0xF]
        cycle = page.cycle if target > page.frame else (page.cycle + 1) % CYCLES
        key = temporary, cycle * FRAMES_PER_CYCLE + target
        capcodes = self._groups[key][0] if key in self._groups else []
        if len(capcodes) < GROUP_CAPCODES_MAX and page.capcode not in capcodes:
            capcodes.append(page.capcode)
        self._groups[key] = capcodes, page.time_s

    def _expire(self, page: Page) -> None:
        """Drop what ``page``'s frame finds too late: the groups whose
        message's frame has gone by, and the messages whose next fragment
        did not come."""
        for key, (_, since_s) in list(self._groups.items()):
            behind = (page.hour_frame - key[1]) % FRAMES_KEPT
            if 0 < behind < FRAMES_KEPT // 2 or page.time_s - since_s > GROUPS_KEPT_S:
                del self._groups[key]
        for key, waiting in list(self._fragments.items()):
            if page.time_s - waiting.last_s > FRAGMENTS_KEPT_S:
                del self._fragments[key]

    def _message(self, page: Page, capcodes: tuple[int, ...]) -> Message | None:
        kind = KINDS.get(page.vector_type)
        if kind is None:
            return None
        if kind != "alphanumeric":
            if not capcodes:
                return None                         # a group's message whose assignment was missed
            if not message_ok(page.vector_type, page.vector, page.words):
                self._refuse()
                return None
            self.checked += kind == "numeric"       # the others have no check that is read
            if kind == "numeric":
                text = numeric_text(page.words, 10 if page.vector_type == NUMERIC_NUMBERED else 2)
            elif kind == "tone":
                text = short_text(page.vector)
            else:
                text = binary_text(page.words)
            return self._whole(page, capcodes, kind, text, page.corrected, 1)
        header = page.words[0]
        continued = bool(header >> 10 & 1)
        number = header >> 11 & 0x3
        key = (page.address, header >> 13 & 0x3F)
        if not message_ok(page.vector_type, page.vector, page.words):
            # Once a message: a fragment whose start was missed, or is to a group not assigned, had none to drop.
            if (number == 3 and capcodes) or key in self._fragments:
                self._refuse()
            self._fragments.pop(key, None)
            return None
        if number == 3:                             # a first fragment
            self._fragments.pop(key, None)
            if not capcodes:
                return None
            text = characters(page.words, True)
            if not continued:
                self.checked += 1
                return self._whole(page, capcodes, kind, text, page.corrected, 1)
            if len(self._fragments) < FRAGMENTS_MAX:
                self._fragments[key] = _Fragments(capcodes, [text], len(page.words), page.corrected, 1, page.time_s)
            return None
        waiting = self._fragments.get(key)
        if waiting is None or number != (waiting.count - 1) % 3:
            self._fragments.pop(key, None)
            return None                             # its start, or a fragment between, missed
        waiting.texts.append(characters(page.words, False))
        waiting.words += len(page.words)
        waiting.corrected += page.corrected
        waiting.count += 1
        waiting.last_s = page.time_s
        if waiting.words > MESSAGE_WORDS_MAX:
            del self._fragments[key]
            return None                             # longer than any message: a transmitter that no longer stops
        if continued:
            return None
        del self._fragments[key]
        self.checked += 1
        return self._whole(page, waiting.capcodes, kind, "".join(waiting.texts), waiting.corrected, waiting.count)

    def _refuse(self) -> None:
        """Count a message dropped by its own check."""
        self.refused += 1
        self.checked += 1

    @staticmethod
    def _whole(page: Page, capcodes: tuple[int, ...], kind: str, text: str, corrected: int,
               fragments: int) -> Message:
        return Message(page.time_s, page.baud, page.levels, page.phase, page.cycle, page.frame, capcodes, kind,
                       text, corrected, fragments)


# The signal.

MARKER_PATTERN = np.array([MARKER >> (MARKER_BITS - 1 - place) & 1 for place in range(MARKER_BITS)], bool)
MARKER_SIGNS = np.where(MARKER_PATTERN, 1.0, -1.0)


@dataclass
class _Frame:
    sync: int               # the sample where the first rate word's first bit's sum ends
    inverted: bool
    baud: int
    levels: int
    offset: float           # the carrier's offset, in radians a sample
    outer: float            # the outer level's distance from it, likewise
    cycle: int
    frame: int


class Receiver:
    """FLEX's messages from a channel's samples at ``rate_hz``, each
    codeword corrected up to ``corrections`` bits."""

    def __init__(self, rate_hz: float = CHANNEL_RATE_HZ, corrections: int = CORRECTIONS) -> None:
        if any(rate_hz % baud for baud in BAUDS):
            raise ValueError(f"{rate_hz:g} Hz is not a whole number of samples a symbol")
        if corrections not in range(MAX_CORRECTIONS + 1):
            raise ValueError(f"the code corrects 0 to {MAX_CORRECTIONS} bits, not {corrections}")
        self.rate_hz = rate_hz
        self.corrections = corrections
        self.n = round(rate_hz / SYNC_BAUD)
        self._data_start = SYNC_BITS * self.n + round(SYNC2_S * rate_hz)
        self._block_samples = round(BLOCK_S * rate_hz)
        self._frame_samples = self._data_start + BLOCKS * self._block_samples
        self._keep = 2 * self._frame_samples
        self._steps = np.zeros(0)                   # the discriminator, from ``_base`` on
        self._sums = np.zeros(0)                    # its sums over a 1600 bit/s bit, ending at each sample
        self._base = 0
        self._count = 0
        self._latest = np.complex64(0)
        self._searched = 0
        self._pending: _Frame | None = None
        self._assembler = Assembler()
        self.candidates = 0                         # markers found by the search, for the measure
        self.frames = 0                             # frames whose Frame Information Word passed
        self.pages: list[Page] = []                 # every page read, for the measure and the tests
        self.keep_pages = False

    @property
    def read_s(self) -> float:
        """The stream's length so far, in seconds, on which its messages'
        times are counted, the samples missing included."""
        return self._count / self.rate_hz

    @property
    def refused(self) -> int:
        """Messages dropped so far because their own check failed, their
        codewords passing."""
        return self._assembler.refused

    @property
    def checked(self) -> int:
        """Messages whose own check was read so far: those dropped and
        the alphanumeric and numeric ones returned."""
        return self._assembler.checked

    def restart(self, missing: int) -> list[Message]:
        """``missing`` samples were lost before the next ones: the messages
        that the blocks arrived of the frame being read complete, then
        begin again after the loss (module docstring). The groups'
        instructions are kept, as they name their message's frame, and the
        messages that wait for a fragment unless a frame or more is
        missing: the fragments' numbers go round by three, and three gone,
        which so long a loss may cut, would leave no trace."""
        messages: list[Message] = []
        if self._pending is not None:
            messages = self._read(self._pending, max(0, self._arrived(self._pending)))
        self._count += missing
        self._latest = np.complex64(0)
        self._steps, self._sums = np.zeros(0), np.zeros(0)
        self._searched = self._count
        self._pending = None
        if missing >= self._frame_samples:
            self._assembler.forget_fragments()
        return messages

    def process(self, samples: np.ndarray) -> list[Message]:
        """The messages that ``samples`` complete, continuing the previous
        ones, in time order."""
        samples = np.asarray(samples, np.complex64)
        messages: list[Message] = []
        for start in range(0, len(samples), self._frame_samples):   # within the samples that ``_extend`` keeps
            messages += self._chunk(samples[start:start + self._frame_samples])
        return messages

    def _chunk(self, samples: np.ndarray) -> list[Message]:
        previous = np.concatenate(([self._latest], samples[:-1]))
        self._latest = samples[-1]
        self._extend(np.angle(samples * np.conj(previous)).astype(np.float64))
        messages: list[Message] = []
        while True:
            if self._pending is not None:
                if not self._read_pending(messages):
                    break
            elif not self._search():
                break
        return messages

    # The samples kept.

    def _extend(self, steps: np.ndarray) -> None:
        n = self.n
        tail = self._steps[len(self._steps) - (n - 1):] if len(self._steps) >= n - 1 else np.zeros(n - 1)
        joined = np.concatenate((tail, steps))
        totals = np.concatenate(([0.0], np.cumsum(joined)))
        if not len(self._steps):
            self._base = self._count
        self._steps = np.concatenate((self._steps, steps))
        self._sums = np.concatenate((self._sums, totals[n:] - totals[:-n]))
        self._count += len(steps)
        drop = len(self._steps) - self._keep
        if drop > 0:
            self._steps = self._steps[drop:]
            self._sums = self._sums[drop:]
            self._base += drop

    def _bits(self, start: int, count: int) -> np.ndarray:
        """``count`` 1600 bit/s sums one bit apart, the first ending at
        sample ``start``."""
        index = start - self._base
        return self._sums[index:index + (count - 1) * self.n + 1:self.n]

    # The synchronisation.

    def _search(self) -> bool:
        """Seek the marker from ``_searched``, at most ``SEARCH_CHUNK``
        timings at a time: True when a frame's synchronisation is found,
        pending until its data arrives, or when more remains to search."""
        n = self.n
        first = max(self._searched, self._base + n)
        # The Frame Information Word's samples arrived, and a bit's timings beyond, to choose among.
        high = self._count - 1 - SYNC_BITS * n
        count = min(high - first + 1, SEARCH_CHUNK)
        if count <= 0:
            return False
        total = count + n
        view = self._sums[first + MARKER_FIRST * n - self._base:]
        stride = view.strides[0]
        rows = np.lib.stride_tricks.as_strided(view, (total, MARKER_BITS), (stride, n * stride), writeable=False)
        soft = rows - rows.mean(axis=1, keepdims=True)
        wrong = np.count_nonzero((soft > 0) != MARKER_PATTERN, axis=1)
        near = np.minimum(wrong, MARKER_BITS - wrong) <= SYNC_ERRORS
        skip = 0
        for index in np.flatnonzero(near[:count]).tolist():
            if index < skip:
                continue
            span = index + np.flatnonzero(near[index:index + n])
            correlation = soft[span] @ MARKER_SIGNS
            chosen = int(span[np.argmax(np.abs(correlation))])
            skip = index + n
            self.candidates += 1
            frame = self._frame(first + chosen, bool(soft[chosen] @ MARKER_SIGNS < 0))
            if frame is not None:
                self._pending = frame
                self._searched = frame.sync + self._frame_samples - 4 * n
                return True
        self._searched = first + max(count, skip)
        return True

    def _frame(self, sync: int, inverted: bool) -> _Frame | None:
        """The frame whose first rate word's first bit's sum ends at
        ``sync``, if its rate words and its Frame Information Word pass."""
        values = self._bits(sync, SYNC_BITS)
        if inverted:
            values = -values
        middle = float(values[:64].mean())
        bits = (values > middle).tolist()
        received = sum(bit << (15 - place) for place, bit in enumerate(bits[:16])) ^ 0xFFFF   # as multimon-ng
        complement = sum(bit << (15 - place) for place, bit in enumerate(bits[48:64]))
        if bin(received ^ complement).count("1") > SYNC_ERRORS:
            return None
        mode = next((each for code, each in MODES.items() if bin(code ^ received).count("1") <= SYNC_ERRORS), None)
        if mode is None:
            return None
        word = sum(bit << place for place, bit in enumerate(bits[FIW_FIRST:FIW_FIRST + 32]))
        corrected = correct(word, self.corrections)
        if corrected is None or not checksum_ok(corrected[0] & 0x1FFFFF):
            return None
        information = corrected[0] & 0x1FFFFF
        self.frames += 1
        offset = (-middle if inverted else middle) / self.n
        outer = float(np.abs(values[:64] - middle).mean()) / self.n
        return _Frame(sync, inverted, *mode, offset, outer, information >> 4 & 0xF, information >> 8 & 0x7F)

    # The data.

    def _read_pending(self, messages: list[Message]) -> bool:
        """Read the pending frame once its data has arrived: False while it
        has not."""
        frame = self._pending
        assert frame is not None
        if self._arrived(frame) < BLOCKS:
            return False
        self._pending = None
        messages += self._read(frame, BLOCKS)
        return True

    def _arrived(self, frame: _Frame) -> int:
        """How many of the frame's blocks have arrived, with a symbol after
        them, within which their timing may move; below 0 before its
        data."""
        n = round(self.rate_hz / frame.baud)
        return (self._count - n - self._data(frame)) // self._block_samples

    def _data(self, frame: _Frame) -> int:
        """The frame's first data sample."""
        return frame.sync - self.n + 1 + self._data_start

    def _read(self, frame: _Frame, blocks: int) -> list[Message]:
        """The messages that the frame's first ``blocks`` blocks
        complete."""
        n = round(self.rate_hz / frame.baud)
        start = self._data(frame)
        if start - n < self._base:
            return []
        soft = self._symbols(start, n, blocks, frame)
        time_s = (frame.sync - self.n + 1) / self.rate_hz
        pages: list[Page] = []
        for phase, stream in self._phases(soft, frame).items():
            words, counts = self._words(stream)
            pages += phase_pages(words, counts, time_s, frame.baud, frame.levels, phase, frame.cycle, frame.frame)
        if self.keep_pages:
            self.pages += pages
        return self._assembler.pages(pages)

    def _symbols(self, start: int, n: int, blocks: int, frame: _Frame) -> np.ndarray:
        """Each symbol's sum over its samples, less the carrier's offset,
        in units of the outer level, in the first ``blocks`` blocks, the
        timing followed block after block within a sample on either
        side."""
        per_block = self._block_samples // n
        steps = self._steps[start - n - self._base:start + (blocks * per_block + 1) * n - self._base] - frame.offset
        totals = np.concatenate(([0.0], np.cumsum(steps)))
        sums = totals[n:] - totals[:-n]             # sums[k] starts at sample start - n + k
        out = np.empty(blocks * per_block)
        shift = 0
        for block in range(blocks):
            best: tuple[float, int, np.ndarray] | None = None
            for trial in (shift - 1, shift, shift + 1):
                if not -n < trial < n:
                    continue
                first = n + trial + block * per_block * n
                values = sums[first:first + (per_block - 1) * n + 1:n]
                energy = float(np.abs(values).sum())
                if best is None or energy > best[0]:
                    best = (energy, trial, values)
            assert best is not None
            _, shift, values = best
            out[block * per_block:(block + 1) * per_block] = values
        if frame.inverted:
            out = -out
        return out / (frame.outer * n)

    @staticmethod
    def _phases(soft: np.ndarray, frame: _Frame) -> dict[str, np.ndarray]:
        """Each phase's bits from the symbols."""
        high = soft > 0
        inner = np.abs(soft) < SLICE
        if frame.baud == SYNC_BAUD:
            phases = {"A": high}
            if frame.levels == 4:
                phases["B"] = inner
            return phases
        phases = {"A": high[0::2], "C": high[1::2]}
        if frame.levels == 4:
            phases["B"], phases["D"] = inner[0::2], inner[1::2]
        return {phase: phases[phase] for phase in PHASES if phase in phases}

    def _words(self, stream: np.ndarray) -> tuple[list[int | None], list[int]]:
        """A phase's 88 codewords from its blocks' bits, each one's
        information or None where it fails, or is of a block not given, and
        the bits corrected."""
        bits = stream.astype(np.uint64).reshape(-1, 32, BLOCK_WORDS)
        received = (bits.transpose(0, 2, 1) << np.arange(32, dtype=np.uint64)).sum(axis=2).reshape(-1)
        words: list[int | None] = []
        counts = []
        for word in received.tolist():
            corrected = correct(int(word), self.corrections)
            words.append(None if corrected is None else corrected[0] & 0x1FFFFF)
            counts.append(0 if corrected is None else corrected[1])
        absent = PHASE_WORDS - len(words)
        return words + [None] * absent, counts + [0] * absent
