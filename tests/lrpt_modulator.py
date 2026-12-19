"""LRPT's transmissions made from known pictures, as a Meteor-M satellite
sends them, for the tests and tools/measure_plugins.py
(docs/design/plugins.md, Meteor-M's tests): pictures of fictitious ground
and clouds, made up here, never a recording.

Written apart from the decoder (radiolack/plugins/lrpt_demod.py,
lrpt.py, ccsds.py and msumr.py) and from meteor_demod and meteor_decode,
by other means where there are two, so that the tests compare two
computations. The documents: CGMS 04, LRPT/AHRPT Global Specification,
issue 1.0 (1998), for the frame, the randomiser, the convolutional code
without inversion, the 80k mode's interleaver of 36 branches of 2048 bits
and the root-raised-cosine of roll-off 0.6; CCSDS 131.0-B-5 for the
Reed-Solomon code (255, 223) and its dual basis (Annex F), the attached
sync marker and the pseudo-randomiser; CCSDS 732.0-B (AOS) and 133.0-B for the
virtual channel data units and the space packets; ITU-T T.81 for the
image's compression, its Annex K's tables; and, where no document says
it, the facts that meteor_decode (MIT) reads, which the owner chose on
2026-12-19: the image packet's header (an MCU number, two bytes of scan
header, three of segment header ending in the quality factor), 14 blocks
of 8 by 8 pixels a packet and 196 a line, the quality factor's scaling
of T.81's luminance table, the 80k mode's marker 0x27 before every 72
bits, the N2-x satellites' OQPSK and their differential coding, and the
Reed-Solomon symbols in the conventional basis.

The chain, by its own means: ``picture`` draws smooth fields of land,
sea and clouds per channel; ``encode_packet`` compresses a packet's 14
blocks by a floating-point DCT as matrices, T.81's quantisation and its
Huffman codes built by Annex C's procedure; ``reconstruct`` decodes them
back by the same matrices, as a receiver should show them; ``Pass``
puts the packets of each 8-line strip, the three channels' then the
telemetry's, into virtual channel data units of 882 bytes of zone with
their first header pointers, encodes Reed-Solomon by an LFSR's
division, four codewords interleaved, randomises by the LFSR of
x^8 + x^7 + x^5 + x^3 + 1, puts the sync marker in front and encodes
the convolutional code by XORs of delayed copies of the bits; then the
differential coding and the 80k mode's interleaver with its markers;
``Pass.samples`` sends the bits as OQPSK, Q half a symbol after I, each
symbol a root-raised-cosine pulse evaluated at each sample's time from
the closed form, at a pass's Doppler, a carrier offset and a clock off,
at a C/N measured in 150 kHz over white noise; ``Broadcast`` sends a
pass round and round, without the noise, at any rate and offset, as the
fake rtl_tcp program's ``meteor`` device serves it.

It imports only NumPy, so that the measure can load it from its file
without the tests' package.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

SYMBOL_RATES_HZ = {"72k": 72_000.0, "80k": 80_000.0}
ROLL_OFF = 0.6
CHANNEL_RATE_HZ = 150_000.0
NOISE_BANDWIDTH_HZ = 150_000.0          # where a C/N is measured
NOISE_DENSITY = 1e-9                    # the noise's power per hertz, in full scale's units
PULSE_SPAN = 8                          # symbols on each side of a pulse's centre
DOWNLINK_HZ = 137_900_000.0
LIGHT_M_S = 299_792_458.0
CLOSEST_M = 830_000.0                   # a pass overhead: the closest range
SPEED_M_S = 7_400.0
CLOCK_PPM = 50.0
WIDTH = 1568
BLOCKS_PER_PACKET = 14
PACKETS_PER_LINE = 14
APIDS = (64, 65, 66)                    # the MSU-MR's channels 1, 2 and 3
TELEMETRY_APID = 70
TELEMETRY_BYTES = 114
ASM = 0x1ACFFC1D
ZONE_BYTES = 882
VCDU_BYTES = 892
CADU_BYTES = 1024
VCID = 5
SPACECRAFT = 0x2A                       # fictitious
NO_HEADER = 0x7FF
QUALITY = 80
STRIP_MS = 1200                         # a strip's time stamps step by this
DAY = 10_000                            # fictitious
MARKER = 0x27
MARKER_GROUP = 72
BRANCHES = 36
BRANCH_BITS = 2048

# T.81, Annex K: the luminance quantisation table (K.1) and the Huffman
# tables of the luminance DC differences (K.3) and AC coefficients (K.5).
LUMINANCE = np.array([
    [16, 11, 10, 16, 24, 40, 51, 61],
    [12, 12, 14, 19, 26, 58, 60, 55],
    [14, 13, 16, 24, 40, 57, 69, 56],
    [14, 17, 22, 29, 51, 87, 80, 62],
    [18, 22, 37, 56, 68, 109, 103, 77],
    [24, 35, 55, 64, 81, 104, 113, 92],
    [49, 64, 78, 87, 103, 121, 120, 101],
    [72, 92, 95, 98, 112, 100, 103, 99]])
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
# CCSDS 131.0-B-5, Annex F: the rows of T(alpha to l), the dual basis's
# representations of alpha^7 down to alpha^0.
DUAL_ROWS = (0x8D, 0xEF, 0xEC, 0x86, 0xFA, 0x99, 0xAF, 0x7B)
LEVELS_DB = (2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0)


# The image's compression.

def huffman_codes(bits: Sequence[int], values: Sequence[int]) -> dict[int, tuple[int, int]]:
    """T.81, Annex C: each value's code and length, from the counts of
    codes of each length and the values in order."""
    codes = {}
    code = 0
    index = 0
    for length, count in enumerate(bits, start=1):
        for _ in range(count):
            codes[values[index]] = (code, length)
            code += 1
            index += 1
        code <<= 1
    return codes


DC_CODES = huffman_codes(DC_BITS, DC_VALUES)
AC_CODES = huffman_codes(AC_BITS, AC_VALUES)


def zigzag_order() -> list[tuple[int, int]]:
    """T.81's zig-zag sequence as (row, column), walking the diagonals."""
    order = []
    for total in range(15):
        cells = [(row, total - row) for row in range(8) if 0 <= total - row < 8]
        order += cells if total % 2 else cells[::-1]
    return order


ZIGZAG = zigzag_order()


def quantisation(quality: int) -> np.ndarray:
    """T.81's luminance table scaled by a packet's quality factor, as
    meteor_decode reads it: 5000 / Q below 50, 200 - 2Q otherwise, each
    step rounded to the nearest and at least 1."""
    scale = 5000 // quality if quality < 50 else 200 - 2 * quality
    return np.maximum(1, (LUMINANCE * scale + 50) // 100)


def dct_matrix() -> np.ndarray:
    """T.81's DCT as a matrix: F = T f T', T[u, x] = C(u) / 2 cos((2x + 1) u pi / 16)."""
    u = np.arange(8)[:, None]
    x = np.arange(8)[None, :]
    matrix = 0.5 * np.cos((2 * x + 1) * u * math.pi / 16)
    matrix[0] /= math.sqrt(2)
    return matrix


DCT = dct_matrix()


def quantised_blocks(pixels: np.ndarray, quality: int) -> np.ndarray:
    """A strip's 8 rows of pixels as quantised coefficients, (blocks, 8, 8)."""
    blocks = pixels.reshape(8, -1, 8).transpose(1, 0, 2).astype(np.float64) - 128.0
    coefficients = DCT @ blocks @ DCT.T
    return np.rint(coefficients / quantisation(quality)).astype(np.int64)


def reconstruct(quantised: np.ndarray, quality: int) -> np.ndarray:
    """Quantised blocks back into a strip's 8 rows of pixels, rounded
    and clipped as a receiver should show them."""
    blocks = DCT.T @ (quantised * quantisation(quality)) @ DCT + 128.0
    pixels = np.clip(np.rint(blocks), 0, 255).astype(np.uint8)
    return pixels.transpose(1, 0, 2).reshape(8, -1)


def _magnitude_bits(value: int) -> tuple[int, int]:
    """T.81's category of a value and its additional bits."""
    size = abs(value).bit_length()
    return size, (value if value >= 0 else value + (1 << size) - 1)


def encode_packet(quantised: np.ndarray) -> bytes:
    """A packet's blocks into T.81's Huffman code, each DC predicted from
    the block before within the packet, the first from 0, the bits padded
    with ones to a byte."""
    bits: list[str] = []

    def put(code: int, length: int) -> None:
        if length:
            bits.append(format(code, f"0{length}b"))

    previous = 0
    for block in quantised:
        size, extra = _magnitude_bits(int(block[0, 0]) - previous)
        previous = int(block[0, 0])
        put(*DC_CODES[size])
        put(extra, size)
        run = 0
        coefficients = [int(block[row, column]) for row, column in ZIGZAG[1:]]
        last = max((index for index, value in enumerate(coefficients) if value), default=-1)
        for value in coefficients[:last + 1]:
            if value == 0:
                run += 1
                continue
            while run > 15:
                put(*AC_CODES[0xF0])
                run -= 16
            size, extra = _magnitude_bits(value)
            put(*AC_CODES[(run << 4) | size])
            put(extra, size)
            run = 0
        if last < 62:
            put(*AC_CODES[0x00])
    text = "".join(bits)
    text += "1" * (-len(text) % 8)
    return int(text, 2).to_bytes(len(text) // 8, "big") if text else b""


# The pictures.

def _smooth(rng: np.random.Generator, rows: int, columns: int, cells: int) -> np.ndarray:
    """A smooth random field on [0, 1], interpolated from a coarse grid."""
    coarse = rng.random((cells + 2, cells + 2))
    ys = np.linspace(0, cells, rows)
    xs = np.linspace(0, cells, columns)
    across = np.array([np.interp(xs, np.arange(cells + 2), line) for line in coarse])
    return np.array([np.interp(ys, np.arange(cells + 2), column) for column in across.T]).T


def picture(rows: int, seed: int) -> dict[int, np.ndarray]:
    """Three channels of fictitious ground and clouds, ``rows`` rows of
    ``WIDTH`` pixels each: sea dark, land brighter in the near infrared,
    clouds bright in all three, with fine texture."""
    rng = np.random.default_rng(seed)
    land = _smooth(rng, rows, WIDTH, 6) > 0.55
    clouds = np.clip(1.6 * _smooth(rng, rows, WIDTH, 12) - 0.6, 0, 1)
    texture = _smooth(rng, rows, WIDTH, 120) - 0.5
    channels = {}
    for apid, (sea, ground) in zip(APIDS, ((30, 90), (20, 140), (15, 110))):
        surface = np.where(land, ground, sea) + 25 * texture
        level = surface * (1 - clouds) + 235 * clouds
        channels[apid] = np.clip(np.rint(level), 0, 255).astype(np.uint8)
    return channels


@dataclass
class Picture:
    """A picture's strips compressed once, sent again and again: each
    channel's strip's 14 packets' Huffman data, and what a receiver
    should show of each strip."""

    channels: dict[int, np.ndarray]
    quality: int = QUALITY
    data: dict[tuple[int, int, int], bytes] = field(default_factory=dict, repr=False)
    shown: dict[tuple[int, int], np.ndarray] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        for apid, pixels in self.channels.items():
            for strip in range(self.strips):
                quantised = quantised_blocks(pixels[8 * strip:8 * strip + 8], self.quality)
                self.shown[(apid, strip)] = reconstruct(quantised, self.quality)
                for packet in range(PACKETS_PER_LINE):
                    blocks = quantised[BLOCKS_PER_PACKET * packet:BLOCKS_PER_PACKET * (packet + 1)]
                    self.data[(apid, strip, packet)] = encode_packet(blocks)

    @property
    def strips(self) -> int:
        return next(iter(self.channels.values())).shape[0] // 8


# The packets and frames.

def space_packet(apid: int, sequence: int, data: bytes) -> bytes:
    """CCSDS 133.0-B's packet: version 0, telemetry, a secondary header,
    unsegmented, its sequence count and its data's length less one."""
    first = (1 << 11) | apid
    second = (0b11 << 14) | (sequence & 0x3FFF)
    return first.to_bytes(2, "big") + second.to_bytes(2, "big") + (len(data) - 1).to_bytes(2, "big") + data


def time_stamp(milliseconds: int) -> bytes:
    """The packet's time: a day count, the milliseconds of the day and
    microseconds."""
    return DAY.to_bytes(2, "big") + (milliseconds % 86_400_000).to_bytes(4, "big") + bytes(2)


def image_packet(apid: int, sequence: int, milliseconds: int, packet: int, quality: int, data: bytes) -> bytes:
    header = bytes((BLOCKS_PER_PACKET * packet, 0, 0, 0xFF, 0xF0, quality))
    return space_packet(apid, sequence, time_stamp(milliseconds) + header + data)


@dataclass
class Sent:
    """A strip sent: its number from the pass's start, the picture's
    strip it carries and the first packet's sequence count."""

    strip: int
    shown: int
    sequence: int


def packet_stream(picture: Picture, strips: int, first_ms: int = 36_000_000) -> tuple[bytes, list[int], list[Sent]]:
    """Every strip's packets, the three channels' 14 each then the
    telemetry's, one sequence count across them: the bytes, each
    packet's start and the strips sent."""
    stream = bytearray()
    starts = []
    sent = []
    sequence = 0
    for strip in range(strips):
        shown = strip % picture.strips
        milliseconds = first_ms + strip * STRIP_MS
        sent.append(Sent(strip, shown, sequence))
        for apid in picture.channels:
            for packet in range(PACKETS_PER_LINE):
                starts.append(len(stream))
                stream += image_packet(apid, sequence, milliseconds, packet, picture.quality,
                                       picture.data[(apid, shown, packet)])
                sequence += 1
        starts.append(len(stream))
        stream += space_packet(TELEMETRY_APID, sequence, time_stamp(milliseconds) + bytes(TELEMETRY_BYTES))
        sequence += 1
    return bytes(stream), starts, sent


def vcdus(stream: bytes, starts: Sequence[int], count: int) -> np.ndarray:
    """``count`` virtual channel data units of the packets' bytes, each
    with its primary header, insert zone and M_PDU header; the stream
    sent round again if it runs short."""
    units = np.zeros((count, VCDU_BYTES - 0), np.uint8)
    starts_array = np.asarray(starts)
    for index in range(count):
        offset = (index * ZONE_BYTES) % len(stream)
        zone = (stream[offset:] + stream)[:ZONE_BYTES]
        inside = starts_array[(starts_array >= offset) & (starts_array < offset + ZONE_BYTES)]
        if offset + ZONE_BYTES > len(stream):
            inside = np.concatenate((inside, starts_array[starts_array < offset + ZONE_BYTES - len(stream)]
                                     + len(stream)))
        pointer = int(inside[0] - offset) if len(inside) else NO_HEADER
        header = bytes(((0b01 << 6) | (SPACECRAFT >> 2), ((SPACECRAFT & 3) << 6) | VCID)) \
            + (index & 0xFFFFFF).to_bytes(3, "big") + bytes(1)
        units[index] = np.frombuffer(header + bytes(2) + pointer.to_bytes(2, "big") + zone, np.uint8)
    return units


def _gf_tables() -> tuple[np.ndarray, np.ndarray]:
    """GF(256) of x^8 + x^7 + x^2 + x + 1: powers of alpha and their logarithms."""
    powers = np.zeros(510, np.int64)
    logs = np.zeros(256, np.int64)
    value = 1
    for exponent in range(255):
        powers[exponent] = value
        logs[value] = exponent
        value <<= 1
        if value & 0x100:
            value ^= 0x187
    powers[255:] = powers[:255]
    return powers, logs


POWERS, LOGS = _gf_tables()


def gf_multiply(a: np.ndarray | int, b: np.ndarray | int) -> np.ndarray:
    a, b = np.asarray(a), np.asarray(b)
    product = POWERS[LOGS[a] + LOGS[b]]
    return np.where((a == 0) | (b == 0), 0, product)


def generator() -> list[int]:
    """CCSDS's g(x), the product of (x - alpha^(11 j)) for j from 112 to
    143, its coefficients from x^32 down."""
    coefficients = [1]
    for j in range(112, 144):
        root = int(POWERS[(11 * j) % 255])
        coefficients = [a ^ int(gf_multiply(b, root)) for a, b in zip(coefficients + [0], [0] + coefficients)]
    return coefficients


GENERATOR = np.array(generator()[1:])


def reed_solomon(units: np.ndarray, dual: bool = False) -> np.ndarray:
    """Each unit's 892 bytes with its 128 check bytes: four codewords
    interleaved, byte i of codeword j at 4 i + j, the remainder of the
    division by g(x) by an LFSR, for every codeword at once; in the dual
    basis, the bytes are taken from it and the codeword written back."""
    codewords = units.reshape(len(units), 223, 4).transpose(0, 2, 1).reshape(-1, 223).astype(np.int64)
    if dual:
        codewords = TO_CONVENTIONAL[codewords]
    register = np.zeros((len(codewords), 32), np.int64)
    for column in range(223):
        feedback = codewords[:, column] ^ register[:, 0]
        register = np.concatenate((register[:, 1:], np.zeros((len(codewords), 1), np.int64)), axis=1)
        register ^= gf_multiply(feedback[:, None], GENERATOR[None, :])
    whole = np.concatenate((codewords, register), axis=1)
    if dual:
        whole = TO_DUAL[whole]
    return whole.reshape(len(units), 4, 255).transpose(0, 2, 1).reshape(len(units), 1020).astype(np.uint8)


def _dual_tables() -> tuple[np.ndarray, np.ndarray]:
    """Annex F's [z0 ... z7] = [u7 ... u0] T, each byte's bits from the
    most significant."""
    to_dual = np.zeros(256, np.int64)
    for value in range(256):
        for bit in range(8):
            if value & (0x80 >> bit):
                to_dual[value] ^= DUAL_ROWS[bit]
    to_conventional = np.zeros(256, np.int64)
    to_conventional[to_dual] = np.arange(256)
    return to_dual, to_conventional


TO_DUAL, TO_CONVENTIONAL = _dual_tables()


def randomiser(length: int = 1020) -> np.ndarray:
    """CCSDS's pseudo-random sequence, x^8 + x^7 + x^5 + x^3 + 1 from all
    ones, as bytes: FF 48 0E C0 9A ..."""
    state = [1] * 8
    bits = []
    for _ in range(8 * length):
        bits.append(state[0])
        feedback = state[0] ^ state[3] ^ state[5] ^ state[7]
        state = state[1:] + [feedback]
    return np.packbits(np.array(bits, np.uint8))


def convolutional(bits: np.ndarray, previous: np.ndarray | None = None) -> np.ndarray:
    """Rate 1/2, constraint length 7, G1 = 1111001 and G2 = 1011011 with
    the newest bit first, neither inverted, G1's bit sent first; the
    encoder's six bits before from ``previous``."""
    history = np.zeros(6, np.uint8) if previous is None else previous[-6:]
    padded = np.concatenate((history, bits))
    n = len(bits)

    def delayed(by: int) -> np.ndarray:
        return padded[6 - by:6 - by + n]

    g1 = delayed(0) ^ delayed(1) ^ delayed(2) ^ delayed(3) ^ delayed(6)
    g2 = delayed(0) ^ delayed(2) ^ delayed(3) ^ delayed(5) ^ delayed(6)
    return np.stack((g1, g2), axis=1).reshape(-1)


def differential(levels: np.ndarray) -> np.ndarray:
    """The N2-x satellites' differential coding on symbols of +1 and -1,
    I and Q apart, as meteor_decode's decoding undoes it: I(k) = d(k)
    I(k-1) and Q(k) = -d(k) Q(k-1), from +1."""
    pairs = levels.reshape(-1, 2).astype(np.int64)
    coded = np.empty_like(pairs)
    coded[:, 0] = np.cumprod(pairs[:, 0])
    signs = -pairs[:, 1]
    coded[:, 1] = np.cumprod(signs)
    return coded.reshape(-1).astype(np.int8)


def interleaved(levels: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """The 80k mode: branch j of 36 delayed by j times 36 x 2048 bits,
    then the marker 0x27 before every 72 bits; the bits before the start
    drawn at random."""
    n = len(levels) - len(levels) % MARKER_GROUP
    index = np.arange(n)
    source = index - (index % BRANCHES) * BRANCHES * BRANCH_BITS
    fill = (2 * rng.integers(0, 2, n) - 1).astype(np.int8)
    data = np.where(source >= 0, levels[np.maximum(source, 0)], fill).reshape(-1, MARKER_GROUP)
    marker = np.array([1 if MARKER & (0x80 >> bit) else -1 for bit in range(8)], np.int8)
    return np.concatenate((np.tile(marker, (len(data), 1)), data), axis=1).reshape(-1)


def rrc(t: np.ndarray) -> np.ndarray:
    """The root-raised-cosine pulse of ``ROLL_OFF`` at ``t`` in symbols,
    from its closed form, its energy one symbol."""
    a = ROLL_OFF
    t = np.asarray(t, np.float64)
    out = np.empty_like(t)
    centre = np.abs(t) < 1e-9
    edge = np.abs(np.abs(4 * a * t) - 1) < 1e-9
    other = ~(centre | edge)
    x = t[other]
    out[other] = (np.sin(math.pi * x * (1 - a)) + 4 * a * x * np.cos(math.pi * x * (1 + a))) \
        / (math.pi * x * (1 - (4 * a * x) ** 2))
    out[centre] = 1 - a + 4 * a / math.pi
    out[edge] = a / math.sqrt(2) * ((1 + 2 / math.pi) * math.sin(math.pi / (4 * a))
                                    + (1 - 2 / math.pi) * math.cos(math.pi / (4 * a)))
    return out


PULSE_STEPS = 1024                       # the pulse's table: steps a symbol, read linearly between them
PULSE_TABLE = rrc(np.arange(-(PULSE_SPAN + 2) * PULSE_STEPS, (PULSE_SPAN + 2) * PULSE_STEPS + 1) / PULSE_STEPS)


def pulse(t: np.ndarray) -> np.ndarray:
    """``rrc`` read from its table, within ``PULSE_SPAN + 1`` symbols of
    its centre."""
    place = (t + PULSE_SPAN + 2) * PULSE_STEPS
    low = np.floor(place).astype(np.int64)
    fraction = place - low
    return PULSE_TABLE[low] * (1 - fraction) + PULSE_TABLE[low + 1] * fraction


@dataclass
class Pass:
    """A pass's transmission: ``seconds`` of a picture's strips sent
    round and round in ``mode``, 72k or 80k, differentially coded or not,
    over white noise at ``level_db`` of C/N in 150 kHz, as complex samples
    at ``rate_hz`` centred on the downlink's frequency; its Doppler that
    of a pass whose closest approach comes at ``closest_s`` from its
    start, ``offset_hz`` off, its clock ``clock_ppm`` off. ``bits``,
    ``frames`` and ``sent`` give what it carries; the noise of each block
    comes from ``seed`` and the block's start."""

    seconds: float
    level_db: float
    mode: str = "72k"
    differential: bool = True
    dual_basis: bool = False
    rate_hz: float = CHANNEL_RATE_HZ
    offset_hz: float = 0.0
    clock_ppm: float = 0.0
    closest_s: float | None = None
    doppler: bool = True
    phase: float = 0.0
    seed: int = 0
    picture_rows: int = 64
    picture_seed: int = 1
    signal: bool = True
    noise: bool = True
    picture: Picture = field(init=False, repr=False)
    frames: np.ndarray = field(init=False, repr=False)
    sent: list[Sent] = field(init=False, repr=False)
    levels: np.ndarray = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.picture = Picture(picture(self.picture_rows, self.picture_seed))
        coded_bits_s = 2 * SYMBOL_RATES_HZ["72k"] * (1 + self.clock_ppm * 1e-6)
        count = math.ceil(self.seconds * coded_bits_s / (16 * CADU_BYTES)) + 2
        bytes_needed = count * ZONE_BYTES
        stream, starts, sent = packet_stream(self.picture, 1)
        strip_bytes = len(stream)
        stream, starts, self.sent = packet_stream(self.picture, bytes_needed // strip_bytes + 2)
        units = vcdus(stream, starts, count)
        coded = reed_solomon(units, self.dual_basis) ^ randomiser()[None, :]
        cadus = np.concatenate((np.tile(np.frombuffer(ASM.to_bytes(4, "big"), np.uint8), (count, 1)), coded),
                               axis=1)
        self.frames = units
        bits = np.unpackbits(cadus.reshape(-1))
        levels = (2 * convolutional(bits).astype(np.int8) - 1).astype(np.int8)
        if self.differential:
            levels = differential(levels)
        if self.mode == "80k":
            levels = interleaved(levels, np.random.default_rng((self.seed, 80)))
        self.levels = levels
        if self.closest_s is None:
            self.closest_s = self.seconds / 2

    @property
    def symbol_s(self) -> float:
        return 1.0 / (SYMBOL_RATES_HZ[self.mode] * (1 + self.clock_ppm * 1e-6))

    def cycles(self, t: np.ndarray) -> np.ndarray:
        """The carrier's phase in cycles at ``t`` seconds: the offset and
        the Doppler of the range's change, -f0 / c times the range."""
        cycles = self.offset_hz * t
        if self.doppler:
            assert self.closest_s is not None
            reach = np.sqrt(CLOSEST_M ** 2 + (SPEED_M_S * (t - self.closest_s)) ** 2)
            cycles = cycles - DOWNLINK_HZ / LIGHT_M_S * (reach - CLOSEST_M)
        return cycles

    def doppler_hz(self, t: float) -> float:
        """The carrier's offset at ``t``, for the tests' checks."""
        return float((self.cycles(np.array([t + 1e-3])) - self.cycles(np.array([t - 1e-3])))[0] / 2e-3)

    def amplitude(self) -> float:
        """Each branch's amplitude for the C/N: the pulses' power, two
        branches of unit symbols, is 2 times the amplitude squared."""
        return math.sqrt(10 ** (self.level_db / 10) * NOISE_DENSITY * NOISE_BANDWIDTH_HZ / 2)

    def length(self) -> int:
        return math.floor(self.seconds * self.rate_hz)

    def samples(self, start: int, count: int) -> np.ndarray:
        """Samples ``start`` to ``start + count``: OQPSK, I on the even
        bits and Q on the odd ones half a symbol later."""
        t = (np.arange(start, start + count) / self.rate_hz)
        noise = noise_samples(self.rate_hz, start, count, self.seed) if self.noise else np.zeros(count, np.complex128)
        if not self.signal:
            return noise.astype(np.complex64)
        position = t / self.symbol_s
        pad = PULSE_SPAN + 1
        i_bits = np.pad(self.levels[0::2].astype(np.float64), pad)
        q_bits = np.pad(self.levels[1::2].astype(np.float64), pad)
        symbols = len(i_bits) - 2 * pad
        nearest = np.floor(position).astype(np.int64)
        inside = (nearest >= -pad) & (nearest < symbols + pad)
        nearest = np.clip(nearest, -pad, symbols + pad - 1)
        # pulse(position - k) for k = nearest + offset, read from the table: the place's whole steps and
        # fraction once, each offset a whole number of symbols away, Q's half a symbol more.
        place = (position - nearest + PULSE_SPAN + 2) * PULSE_STEPS
        low = np.floor(place).astype(np.int64)
        fraction = place - low
        wave = np.zeros(count, np.complex128)
        for offset in range(-PULSE_SPAN, PULSE_SPAN + 1):
            k = np.clip(nearest + offset + pad, 0, len(i_bits) - 1)
            at = low - offset * PULSE_STEPS
            wave.real += i_bits[k] * (PULSE_TABLE[at] * (1 - fraction) + PULSE_TABLE[at + 1] * fraction)
            at -= PULSE_STEPS // 2
            wave.imag += q_bits[k] * (PULSE_TABLE[at] * (1 - fraction) + PULSE_TABLE[at + 1] * fraction)
        wave[~inside] = 0
        carrier = np.exp(1j * (self.phase + 2 * math.pi * self.cycles(t)))
        return (self.amplitude() * wave * carrier + noise).astype(np.complex64)


BROADCAST_RATE_HZ = 300_000.0          # the broadcast's pass made at this rate, then read linearly between samples
BROADCAST_PIECE_S = 1.0                 # and made a second at a time, as it is asked for


class Broadcast:
    """A pass of ``seconds`` sent round and round in ``mode``, without its
    Doppler, at ``level_db`` of C/N in 150 kHz over the noise of the fake
    rtl_tcp's ``sky`` (tests/fakes.py), which asks for its samples at any
    rate and offset: made at BROADCAST_RATE_HZ, a piece at a time, kept,
    and read linearly between its samples, whose images lie beyond
    150 kHz of the channel."""

    def __init__(self, seconds: float = 20.0, level_db: float = 15.0, mode: str = "72k") -> None:
        self._pass = Pass(seconds, level_db, mode=mode, rate_hz=BROADCAST_RATE_HZ, doppler=False, noise=False)
        self._length = self._pass.length()
        self._piece = round(BROADCAST_PIECE_S * BROADCAST_RATE_HZ)
        self._pieces: dict[int, np.ndarray] = {}

    def _at(self, indices: np.ndarray) -> np.ndarray:
        """The pass's samples at whole ``indices``, round and round."""
        indices = indices % self._length
        out = np.empty(len(indices), np.complex64)
        for piece in np.unique(indices // self._piece):
            made = self._pieces.get(int(piece))
            if made is None:
                first = int(piece) * self._piece
                made = self._pieces[int(piece)] = self._pass.samples(first, min(self._piece, self._length - first))
            inside = indices // self._piece == piece
            out[inside] = made[indices[inside] - int(piece) * self._piece]
        return out

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        times = start_s + np.arange(count) / rate_hz
        place = times * BROADCAST_RATE_HZ
        low = np.floor(place).astype(np.int64)
        fraction = (place - low).astype(np.float32)
        wave = self._at(low) * (1 - fraction) + self._at(low + 1) * fraction
        # The pass's power in its own noise density's units, then in the fake's: its C/N kept.
        scale = math.sqrt(noise_rms ** 2 / rate_hz / NOISE_DENSITY)
        return (scale * wave * np.exp(2j * np.pi * offset_hz * times)).astype(np.complex64)


def noise_samples(rate_hz: float, start: int, count: int, seed: int) -> np.ndarray:
    """White noise alone, samples ``start`` to ``start + count``, at the
    density of every pass's noise."""
    rng = np.random.default_rng((seed, start))
    sigma = math.sqrt(NOISE_DENSITY * rate_hz / 2)
    return rng.normal(0.0, sigma, count) + 1j * rng.normal(0.0, sigma, count)


def frames_carried(passing: Pass) -> int:
    """The frames whose every coded bit the pass's samples carry: in the
    80k mode, those that the deinterleaver gives whole, its 35 branches'
    delays taken from the end."""
    bits = passing.seconds * 2 * SYMBOL_RATES_HZ["72k"] * (1 + passing.clock_ppm * 1e-6)
    if passing.mode == "80k":
        bits -= (BRANCHES - 1) * BRANCHES * BRANCH_BITS
    return max(0, math.floor(bits / (16 * CADU_BYTES)))


def expected_strip(passing: Pass, strip: int, apid: int) -> np.ndarray:
    """What a receiver should show of a strip sent, 8 rows of 1568 pixels."""
    return passing.picture.shown[(apid, passing.sent[strip].shown)]


def strips_carried(passing: Pass) -> int:
    """The strips, from the first, whose every packet the frames carried
    hold whole."""
    stream, starts, sent = packet_stream(passing.picture, len(passing.sent))
    carried = frames_carried(passing) * ZONE_BYTES
    per_strip = len(APIDS) * PACKETS_PER_LINE + 1
    whole = 0
    for index in range(len(sent)):
        last = (index + 1) * per_strip
        end = starts[last] if last < len(starts) else len(stream)
        if end > carried:
            break
        whole += 1
    return whole
