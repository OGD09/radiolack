"""The MSU-MR imager's packets into images (docs/design/plugins.md,
Meteor-M's decoding), apart from the plugin.

Written from ITU-T T.81 (JPEG): its Annex K's luminance quantisation
table (K.1) and Huffman tables (K.3, K.5), decoded by Annex F.2.2.3's
procedure through a table of 16-bit prefixes, its zig-zag order and its
inverse DCT, computed as matrices in double precision; and, where no
public document says it, the facts that meteor_decode (MIT, by
dbdexter-dev, https://github.com/dbdexter-dev/meteor_decode, commit
e7ca456ea969dc4834b5544c3789de1dd5d2f663) reads, which the owner chose
on 2026-12-19: after the packet's eight bytes of time (a day count, the
milliseconds of the day, microseconds), a byte giving the first of the
packet's 14 blocks of 8 by 8 pixels within the line of 196 blocks, two
bytes of scan header and three of segment header, the last the quality
factor, then the blocks' Huffman codes, each block's DC predicted from
the one before within the packet, the first from 0, without stuffed
bytes; the quality factor scaling T.81's table as 5000 / Q below 50 and
200 - 2 Q otherwise, rounded to the nearest, at least 1; the image
packets' application identifiers 64 to 69 for the channels 1 to 6; and
43 packets each 8 lines, 14 per channel and one of telemetry, which
places a packet's strip by its sequence count.

``Channels`` gathers the packets of a pass: each channel's strips by
their number since the first, each with the packets that came, so that a
packet lost leaves its 112 by 8 pixels black and is counted, and a gap,
however many turns of the count it hides, its lines.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

WIDTH = 1568
BLOCKS = 14                     # a packet's
BLOCKS_PER_LINE = 196
PACKETS_PER_LINE = BLOCKS_PER_LINE // BLOCKS
IMAGE_APIDS = range(64, 70)
TELEMETRY_APID = 70
PERIOD = 43                     # packets per 8 lines: 14 for each of three channels and one of telemetry
SEQUENCE_MODULO = 1 << 14       # a turn: 381 periods and one packet, 7.6 minutes
MISSED_TURNS = 3                # at most, across a gap: a pass's 20 minutes hold no more
HEADER_BYTES = 14               # time 8, MCU number 1, scan header 2, segment header 3

LUMINANCE = np.array([
    [16, 11, 10, 16, 24, 40, 51, 61],
    [12, 12, 14, 19, 26, 58, 60, 55],
    [14, 13, 16, 24, 40, 57, 69, 56],
    [14, 17, 22, 29, 51, 87, 80, 62],
    [18, 22, 37, 56, 68, 109, 103, 77],
    [24, 35, 55, 64, 81, 104, 113, 92],
    [49, 64, 78, 87, 103, 121, 120, 101],
    [72, 92, 95, 98, 112, 100, 103, 99]], np.float64)
DC_BITS = (0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0)
DC_VALUES = tuple(range(12))
AC_BITS = (0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 0x7D)
AC_VALUES = (
    0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07,
    0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xA1, 0x08, 0x23, 0x42, 0xB1, 0xC1, 0x15, 0x52, 0xD1, 0xF0,
    0x24, 0x33, 0x62, 0x72, 0x82, 0x09, 0x0A, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x25, 0x26, 0x27, 0x28,
    0x29, 0x2A, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49,
    0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69,
    0x6A, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
    0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7,
    0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4, 0xC5,
    0xC6, 0xC7, 0xC8, 0xC9, 0xCA, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xE1, 0xE2,
    0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA, 0xF1, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8,
    0xF9, 0xFA)
PEEK = 16


def prefix_table(bits: tuple[int, ...], values: tuple[int, ...]) -> tuple[np.ndarray, np.ndarray]:
    """Annex F.2.2.3's decoding as a table of every 16-bit prefix: the
    value that its code gives and the code's length, 0 where no code
    begins. The codes are T.81's canonical ones: within a length, the next
    code; from one length to the next, doubled."""
    value_of = np.zeros(1 << PEEK, np.int64)
    length_of = np.zeros(1 << PEEK, np.int64)
    code = 0
    index = 0
    for length, count in enumerate(bits, start=1):
        for _ in range(count):
            low = code << (PEEK - length)
            high = (code + 1) << (PEEK - length)
            value_of[low:high] = values[index]
            length_of[low:high] = length
            code += 1
            index += 1
        code <<= 1
    return value_of, length_of


DC_TABLE = prefix_table(DC_BITS, DC_VALUES)
AC_TABLE = prefix_table(AC_BITS, AC_VALUES)


def _zigzag() -> np.ndarray:
    """The natural index of each zig-zag position, T.81's Figure A.6."""
    order = []
    for total in range(15):
        cells = [(row, total - row) for row in range(8) if 0 <= total - row < 8]
        order += cells if total % 2 else cells[::-1]
    return np.array([row * 8 + column for row, column in order])


ZIGZAG = _zigzag()


def _idct_matrix() -> np.ndarray:
    u = np.arange(8)[None, :]
    x = np.arange(8)[:, None]
    scale = np.where(u == 0, 1 / math.sqrt(2), 1.0)
    return 0.5 * scale * np.cos((2 * x + 1) * u * math.pi / 16)        # f = M F M'


IDCT = _idct_matrix()


def quantisation(quality: int) -> np.ndarray:
    """T.81's table at a packet's quality factor."""
    scale = 5000 // quality if quality < 50 else 200 - 2 * quality
    return np.maximum(1.0, np.floor((np.floor(LUMINANCE * scale / 50) + 1) / 2))


def _extend(value: int, size: int) -> int:
    """T.81's EXTEND: a value's additional bits into its signed value."""
    return value if value >= 1 << (size - 1) else value - (1 << size) + 1


def huffman(payload: bytes) -> np.ndarray | None:
    """A packet's 14 blocks' coefficients in zig-zag order, (14, 64), or
    None when its codes do not read."""
    text = "".join(format(byte, "08b") for byte in payload) + "0" * (PEEK + 16)
    end = 8 * len(payload)
    position = 0
    out = np.zeros((BLOCKS, 64), np.int64)
    dc = 0
    dc_values, dc_lengths = DC_TABLE
    ac_values, ac_lengths = AC_TABLE
    for block in range(BLOCKS):
        prefix = int(text[position:position + PEEK], 2)
        length = int(dc_lengths[prefix])
        if not length:
            return None
        size = int(dc_values[prefix])
        position += length
        if size:
            dc += _extend(int(text[position:position + size], 2), size)
            position += size
        out[block, 0] = dc
        index = 1
        while index < 64:
            if position > end:              # a packet cut short: nothing more to read
                return None
            prefix = int(text[position:position + PEEK], 2)
            length = int(ac_lengths[prefix])
            if not length:
                return None
            symbol = int(ac_values[prefix])
            position += length
            if symbol == 0x00:              # EOB
                break
            run, size = symbol >> 4, symbol & 0x0F
            index += run
            if index > 63:
                return None
            if size:
                out[block, index] = _extend(int(text[position:position + size], 2), size)
                position += size
            index += 1
        if position > end:
            return None
    return out


def pixels(coefficients: np.ndarray, quality: int) -> np.ndarray:
    """Blocks of zig-zag coefficients, (n, 64), into pixels, (n, 8, 8):
    dequantised, the inverse DCT, the level shift, rounded and clipped."""
    natural = np.zeros_like(coefficients, dtype=np.float64)
    natural[:, ZIGZAG] = coefficients
    blocks = natural.reshape(-1, 8, 8) * quantisation(quality)
    spatial = IDCT @ blocks @ IDCT.T + 128.0
    return np.clip(np.rint(spatial), 0, 255).astype(np.uint8)


@dataclass
class Segment:
    """An image packet read: its channel's identifier, sequence count,
    time of day in seconds, first block within the line and quality
    factor, and its 8 rows of 112 pixels."""

    apid: int
    sequence: int
    day: int
    seconds: float
    first_block: int
    quality: int
    rows: np.ndarray


def read_packet(apid: int, sequence: int, data: bytes) -> Segment | None:
    """An image packet's data field into its segment, or None when its
    header or codes do not read."""
    if apid not in IMAGE_APIDS or len(data) < HEADER_BYTES + 1:
        return None
    day = int.from_bytes(data[0:2], "big")
    seconds = int.from_bytes(data[2:6], "big") / 1000 + int.from_bytes(data[6:8], "big") / 1e6
    first_block = data[8]
    quality = data[13]
    if quality == 0 or quality > 100 or first_block % BLOCKS or first_block >= BLOCKS_PER_LINE:
        return None
    coefficients = huffman(data[HEADER_BYTES:])
    if coefficients is None:
        return None
    blocks = pixels(coefficients, quality)
    return Segment(apid, sequence, day, seconds, first_block, quality,
                   blocks.transpose(1, 0, 2).reshape(8, BLOCKS * 8))


@dataclass
class Channel:
    """A channel's strips by their number, each with its packets'
    pixels, which came, and the time of day of its first packet that
    came, in seconds on the satellite's clock."""

    apid: int
    strips: dict[int, np.ndarray] = field(default_factory=dict)
    came: dict[int, np.ndarray] = field(default_factory=dict)
    times: dict[int, float] = field(default_factory=dict)

    def put(self, strip: int, segment: Segment) -> None:
        if strip not in self.strips:
            self.strips[strip] = np.zeros((8, WIDTH), np.uint8)
            self.came[strip] = np.zeros(PACKETS_PER_LINE, bool)
            self.times[strip] = segment.seconds
        column = segment.first_block * 8
        self.strips[strip][:, column:column + BLOCKS * 8] = segment.rows
        self.came[strip][segment.first_block // BLOCKS] = True

    def image(self, first: int, last: int) -> np.ndarray:
        """Strips ``first`` to ``last`` as rows of pixels, black where
        none came."""
        out = np.zeros((8 * (last - first + 1), WIDTH), np.uint8)
        for strip, rows in self.strips.items():
            if first <= strip <= last:
                out[8 * (strip - first):8 * (strip - first) + 8] = rows
        return out

    def whole_lines(self) -> int:
        """The image lines whose every packet came: 8 per whole strip."""
        return 8 * sum(int(came.all()) for came in self.came.values())


class Channels:
    """A pass's image packets placed by their sequence counts: the count
    unwrapped across its 14 bits, each channel's place within the 43
    packets of a period taken from its packets, the period's start after
    the telemetry's packet, or at the earliest channel's without it.
    Another application's packets, which have a count of their own, are
    left aside."""

    def __init__(self) -> None:
        self.segments: list[tuple[int, Segment]] = []
        self.telemetry: list[int] = []
        self.unread = 0
        self.misplaced = 0
        self.origin = 0
        self._last: int | None = None
        self._turns = 0
        self._gap = False
        self._places: dict[int, int] = {}       # each channel's within its period, from its latest packet

    def _unwrap(self, sequence: int) -> int:
        if self._last is not None:
            previous = self._last % SEQUENCE_MODULO
            self._gap |= (sequence - previous) % SEQUENCE_MODULO > PERIOD
            if sequence < previous and previous - sequence > SEQUENCE_MODULO // 2:
                self._turns += 1
        value = self._turns * SEQUENCE_MODULO + sequence
        self._last = value
        return value

    def _across_gap(self, unwrapped: int, segment: Segment) -> int:
        """``unwrapped`` with the turns that a gap hid from ``_unwrap``: a
        turn being a packet more than whole periods, each one missed puts
        the channel's packets a place before their own."""
        place = (unwrapped - segment.first_block // BLOCKS) % PERIOD
        if self._gap:
            self._gap = False
            missed = (self._places.get(segment.apid, place) - place) % PERIOD
            if missed <= MISSED_TURNS:
                self._turns += missed
                unwrapped += missed * SEQUENCE_MODULO
                place = (place + missed) % PERIOD
        self._places[segment.apid] = place
        return unwrapped

    def add(self, apid: int, sequence: int, data: bytes) -> None:
        if apid != TELEMETRY_APID and apid not in IMAGE_APIDS:
            return
        unwrapped = self._unwrap(sequence)
        if apid == TELEMETRY_APID:
            self.telemetry.append(unwrapped)
            return
        segment = read_packet(apid, sequence, data)
        if segment is None:
            self.unread += 1
            return
        self.segments.append((self._across_gap(unwrapped, segment), segment))

    def channels(self) -> dict[int, Channel]:
        """Each channel's strips, numbered from the period that ``origin``,
        an unwrapped sequence count, starts; the packets whose place
        disagrees with their channel's counted as ``misplaced``."""
        self.misplaced = 0
        if not self.segments:
            return {}
        offsets: dict[int, int] = {}
        for apid in {segment.apid for _, segment in self.segments}:
            counts = Counter((value - segment.first_block // BLOCKS) % PERIOD
                             for value, segment in self.segments if segment.apid == apid)
            offsets[apid] = counts.most_common(1)[0][0]
        if self.telemetry:
            start = (Counter(value % PERIOD for value in self.telemetry).most_common(1)[0][0] + 1) % PERIOD
        else:
            start = min(offsets.values())
        origin = min(value for value, _ in self.segments)
        origin -= (origin - start) % PERIOD
        self.origin = origin
        out: dict[int, Channel] = {}
        for value, segment in self.segments:
            packet_start = value - segment.first_block // BLOCKS
            if (packet_start - offsets[segment.apid]) % PERIOD:
                self.misplaced += 1
                continue
            strip = (packet_start - origin) // PERIOD
            out.setdefault(segment.apid, Channel(segment.apid)).put(strip, segment)
        return out
