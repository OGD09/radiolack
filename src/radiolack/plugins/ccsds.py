"""CCSDS's channel coding and frames, as LRPT uses them
(docs/design/plugins.md, Meteor-M's decoding), apart from the plugin and
written from the documents: CGMS 04, LRPT/AHRPT Global Specification,
issue 1.0 (1998), for the convolutional code of rate 1/2 and constraint
length 7, G1 = 1111001 and G2 = 1011011, neither inverted; CCSDS
131.0-B-5 for the attached sync marker 1ACFFC1D, the pseudo-randomiser
of x^8 + x^7 + x^5 + x^3 + 1 from all ones, applied after the marker,
and Reed-Solomon (255, 223), E = 16, its field of x^8 + x^7 + x^2 + x
+ 1 and its generator's roots alpha^(11 j), j from 112 to 143, the
first byte the highest degree's coefficient, interleaved by four, with
its dual basis (Annex F); CCSDS 732.0-B (AOS) and 133.0-B for the
virtual channel data units, their M_PDU's first header pointer, and the
space packets. That Meteor-M's Reed-Solomon symbols are in the
conventional basis, where CGMS 04 points to CCSDS's dual one, is
meteor_decode's (MIT) reading, which the owner chose on 2026-12-19; the
decoder takes either (``ReedSolomon``).

``viterbi`` decodes many frames at once on soft bits, the state the six
bits before, the newest the highest, each step's add-compare-select on
every frame's 64 states in NumPy, the decisions packed; ``ReedSolomon``
computes every codeword's syndromes at once, then Berlekamp and Massey,
Chien's search and Forney's values on those with errors, refusing a
codeword whose locator's roots do not all lie within it or whose
syndromes stay after the correction; ``Vcdu`` reads a unit's header and
``Packets`` puts each virtual channel's packets back together across its
units, starting again at the next first header pointer after a unit lost.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

ASM = 0x1ACFFC1D
CADU_BYTES = 1024
CODED_BITS = 16 * CADU_BYTES            # a frame, the marker included, after the convolutional code
CODEBLOCK_BYTES = 1020
VCDU_BYTES = 892
ZONE_BYTES = 882
PARITY_BYTES = 32
INTERLEAVING = 4
NO_HEADER = 0x7FF                       # no packet begins in the unit's zone
IDLE_DATA = 0x7FE                       # and its zone holds idle data alone
IDLE_VCID = 63
G1 = 0b1111001
G2 = 0b1011011
STATES = 64
MARGIN_BITS = 96                        # the trellis decoded past a frame's ends, in information bits


# The convolutional code.

def _parity(value: int) -> int:
    return bin(value).count("1") & 1


def _outputs() -> np.ndarray:
    """Each (state, input)'s two coded bits: the register's seven bits,
    the input then the state's six, the newest first."""
    table = np.zeros((STATES, 2, 2), np.int8)
    for state in range(STATES):
        for bit in range(2):
            register = (bit << 6) | state
            table[state, bit] = (_parity(register & G1), _parity(register & G2))
    return table


OUTPUTS = _outputs()


def encode_bits(bits: np.ndarray, state: int = 0) -> tuple[np.ndarray, int]:
    """The convolutional code of ``bits`` from ``state``, G1's bit first,
    and the state after; for the sync marker's coded form."""
    out = np.empty(2 * len(bits), np.int8)
    for index, bit in enumerate(bits):
        out[2 * index:2 * index + 2] = OUTPUTS[state, bit]
        state = (int(bit) << 5) | (state >> 1)
    return out, state


def marker_bits() -> np.ndarray:
    """The sync marker's coded bits that depend on its own bits alone: the
    first six of its 32 bits' outputs left out, which the frame before
    sets."""
    bits = np.unpackbits(np.frombuffer(ASM.to_bytes(4, "big"), np.uint8))
    coded, _ = encode_bits(bits)
    return coded[12:]


MARKER_BITS = marker_bits()
MARKER_OFFSET = 12                      # where MARKER_BITS start within a frame's coded bits


def _trellis() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For each next state, its two previous states and the index, 2 G1 +
    G2, of the coded bits that each transition gives."""
    previous = np.zeros((STATES, 2), np.int64)
    codes = np.zeros((STATES, 2), np.int64)
    inputs = np.zeros(STATES, np.int64)
    for following in range(STATES):
        bit = following >> 5
        inputs[following] = bit
        for low in range(2):
            state = ((following & 31) << 1) | low
            previous[following, low] = state
            g1, g2 = OUTPUTS[state, bit]
            codes[following, low] = 2 * g1 + g2
    return previous, codes, inputs


PREVIOUS, CODES, INPUTS = _trellis()


def viterbi(soft: np.ndarray, skip: int, keep: int) -> np.ndarray:
    """Every row's information bits from its soft coded bits, a positive
    value a 1: the trellis started with every state equal, its best path
    traced back from the best state at the end, ``keep`` bits returned
    after the first ``skip``. ``soft`` is (rows, 2 n)."""
    rows, length = soft.shape
    steps = length // 2
    y = soft[:, :2 * steps].reshape(rows, steps, 2).astype(np.float32)
    # The branch metrics of the four coded pairs: (g1, g2) = 00, 01, 10, 11, the levels -1 and +1.
    metrics = np.zeros((rows, STATES), np.float32)
    decisions = np.zeros((steps, rows, STATES // 8), np.uint8)
    first, second = PREVIOUS[:, 0], PREVIOUS[:, 1]
    code_first, code_second = CODES[:, 0], CODES[:, 1]
    for step in range(steps):
        a, b = y[:, step, 0], y[:, step, 1]
        branch = np.stack((-a - b, -a + b, a - b, a + b), axis=1)
        one = metrics[:, first] + branch[:, code_first]
        two = metrics[:, second] + branch[:, code_second]
        choice = two > one
        metrics = np.where(choice, two, one)
        metrics -= metrics[:, :1]
        decisions[step] = np.packbits(choice, axis=1)
    state = np.argmax(metrics, axis=1)
    bits = np.zeros((rows, steps), np.uint8)
    every = np.arange(rows)
    for step in range(steps - 1, -1, -1):
        bits[:, step] = state >> 5
        packed = decisions[step, every, state >> 3]
        low = (packed >> (7 - (state & 7))) & 1
        state = ((state & 31) << 1) | low
    return bits[:, skip:skip + keep]


# The pseudo-randomiser.

def randomiser(length: int = CODEBLOCK_BYTES) -> np.ndarray:
    """CCSDS's sequence as bytes, computed byte by byte from the
    register's state, the state's lowest bit out first."""
    out = np.zeros(length, np.uint8)
    state = 0xFF
    for index in range(length):
        value = 0
        for _ in range(8):
            value = (value << 1) | (state & 1)
            feedback = (state ^ (state >> 3) ^ (state >> 5) ^ (state >> 7)) & 1
            state = (state >> 1) | (feedback << 7)
        out[index] = value
    return out


RANDOMISER = randomiser()


# Reed-Solomon.

def _field() -> tuple[np.ndarray, np.ndarray]:
    exp = np.zeros(512, np.int64)
    log = np.zeros(256, np.int64)
    value = 1
    for power in range(255):
        exp[power] = value
        log[value] = power
        value = (value << 1) ^ (0x187 if value & 0x80 else 0)
    exp[255:510] = exp[:255]
    return exp, log


EXP, LOG = _field()


def _multiply(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return int(EXP[LOG[a] + LOG[b]])


def _inverse(a: int) -> int:
    return int(EXP[255 - LOG[a]])


def _dual() -> tuple[np.ndarray, np.ndarray]:
    """Annex F: conventional to dual basis and back, each byte's bits from
    the most significant, [z0 ... z7] = [u7 ... u0] T(alpha to l)."""
    rows = (0b10001101, 0b11101111, 0b11101100, 0b10000110, 0b11111010, 0b10011001, 0b10101111, 0b01111011)
    to_dual = np.zeros(256, np.uint8)
    for value in range(256):
        out = 0
        for bit, row in enumerate(rows):
            if value >> (7 - bit) & 1:
                out ^= row
        to_dual[value] = out
    to_conventional = np.zeros(256, np.uint8)
    to_conventional[to_dual] = np.arange(256, dtype=np.uint8)
    return to_dual, to_conventional


TO_DUAL, TO_CONVENTIONAL = _dual()
ROOTS = np.array([(11 * j) % 255 for j in range(112, 144)])     # the roots' logarithms
FIRST_ROOT = 112
ROOT_STEP = 11
CODEWORDS = 128                         # whose syndromes are computed at once: 8 MiB each time they are held


@dataclass
class Corrected:
    """A codeblock's bytes once corrected, or None, and the bytes
    corrected in each codeword, -1 for one that could not be."""

    data: np.ndarray | None
    errors: tuple[int, ...]


class ReedSolomon:
    """CCSDS's (255, 223) code interleaved by four, in the conventional or
    the dual basis."""

    def __init__(self, dual: bool = False) -> None:
        self.dual = dual
        degree = np.arange(254, -1, -1)
        # The power of each root at each position, for the syndromes: (32, 255).
        self.powers = (ROOTS[:, None] * degree[None, :]) % 255

    def syndromes(self, codewords: np.ndarray) -> np.ndarray:
        """Every codeword's 32 syndromes: (n, 255) bytes in, (n, 32) out."""
        out = np.empty((len(codewords), PARITY_BYTES), np.int64)
        for start in range(0, len(codewords), CODEWORDS):
            some = codewords[start:start + CODEWORDS]
            terms = EXP[(LOG[some][:, None, :] + self.powers[None, :, :]) % 255]
            terms[np.broadcast_to((some == 0)[:, None, :], terms.shape)] = 0
            out[start:start + CODEWORDS] = np.bitwise_xor.reduce(terms, axis=2)
        return out

    def correct(self, blocks: np.ndarray) -> list[Corrected]:
        """Each 1,020-byte codeblock, (n, 1020), its four codewords at
        bytes 4 i + j, corrected where it can be."""
        n = len(blocks)
        codewords = blocks.reshape(n, 255, INTERLEAVING).transpose(0, 2, 1).reshape(-1, 255)
        if self.dual:
            codewords = TO_CONVENTIONAL[codewords]
        codewords = codewords.astype(np.int64)
        found = self.syndromes(codewords)
        errors = np.zeros(len(codewords), np.int64)
        for row in np.flatnonzero(found.any(axis=1)):
            fixed = self._fix(codewords[row], found[row])
            if fixed is None:
                errors[row] = -1
            else:
                errors[row] = int(np.count_nonzero(fixed != codewords[row]))
                codewords[row] = fixed
        if self.dual:
            codewords = TO_DUAL[codewords]
        whole = codewords.reshape(n, INTERLEAVING, 255).transpose(0, 2, 1).reshape(n, CODEBLOCK_BYTES)
        per = errors.reshape(n, INTERLEAVING)
        return [Corrected(None if (per[i] < 0).any() else whole[i].astype(np.uint8), tuple(int(e) for e in per[i]))
                for i in range(n)]

    def _fix(self, codeword: np.ndarray, syndromes: np.ndarray) -> np.ndarray | None:
        """Berlekamp and Massey's locator, Chien's search, Forney's values."""
        s = [int(v) for v in syndromes]
        locator = [1]
        before = [1]
        length = 0
        shift = 1
        last = 1
        for n in range(PARITY_BYTES):
            discrepancy = s[n]
            for i in range(1, length + 1):
                if i < len(locator):
                    discrepancy ^= _multiply(locator[i], s[n - i])
            if discrepancy == 0:
                shift += 1
                continue
            scale = _multiply(discrepancy, _inverse(last))
            updated = locator + [0] * max(0, len(before) + shift - len(locator))
            for i, value in enumerate(before):
                updated[i + shift] ^= _multiply(scale, value)
            if 2 * length <= n:
                before, locator = locator, updated
                length = n + 1 - length
                last = discrepancy
                shift = 1
            else:
                locator = updated
                shift += 1
        locator = locator[:length + 1]
        if length == 0 or length > PARITY_BYTES // 2:
            return None
        # Chien: position p (the coefficient of x^(254 - p)) holds an error when X = alpha^(11 (254 - p))
        # makes the locator zero at 1 / X; the roots of the code are alpha^(11 j), so X = beta^(254 - p).
        degree = np.arange(254, -1, -1)
        x_logs = (ROOT_STEP * degree) % 255
        inverse_logs = (255 - x_logs) % 255
        value = np.zeros(255, np.int64)
        for i, coefficient in enumerate(locator):
            if coefficient:
                value ^= EXP[(LOG[coefficient] + i * inverse_logs) % 255]
        positions = np.flatnonzero(value == 0)
        if len(positions) != length:
            return None
        # Forney, with the syndromes S_n = r(beta^(112 + n)), beta = alpha^11.
        omega = [0] * PARITY_BYTES
        for i in range(PARITY_BYTES):
            for j, coefficient in enumerate(locator):
                if i - j >= 0 and coefficient:
                    omega[i] ^= _multiply(coefficient, s[i - j])
        fixed = codeword.copy()
        for position in positions:
            x_log = int(x_logs[position])
            inverse_log = (255 - x_log) % 255
            numerator = 0
            for i, coefficient in enumerate(omega):
                if coefficient:
                    numerator ^= int(EXP[(LOG[coefficient] + i * inverse_log) % 255])
            denominator = 0
            for i in range(1, len(locator), 2):
                if locator[i]:
                    denominator ^= int(EXP[(LOG[locator[i]] + (i - 1) * inverse_log) % 255])
            if denominator == 0:
                return None
            # X^(1 - b) with b = 112 in beta's powers: X = beta^(254 - p).
            correction_log = (LOG[numerator] - LOG[denominator] + (1 - FIRST_ROOT) * x_log) % 255 \
                if numerator else None
            if correction_log is None:
                return None
            fixed[position] ^= int(EXP[int(correction_log)])
        if self.syndromes(fixed[None, :]).any():
            return None
        return fixed


# The frames and packets.

@dataclass
class Vcdu:
    """A virtual channel data unit's header and its M_PDU's zone."""

    version: int
    spacecraft: int
    vcid: int
    counter: int
    first_header: int
    zone: bytes

    @classmethod
    def read(cls, unit: bytes) -> Vcdu:
        version = unit[0] >> 6
        spacecraft = ((unit[0] & 0x3F) << 2) | (unit[1] >> 6)
        vcid = unit[1] & 0x3F
        counter = int.from_bytes(unit[2:5], "big")
        first_header = ((unit[8] & 0x07) << 8) | unit[9]
        return cls(version, spacecraft, vcid, counter, first_header, bytes(unit[10:10 + ZONE_BYTES]))


@dataclass
class Packet:
    """A space packet: its application identifier, sequence count and
    data field."""

    apid: int
    sequence: int
    data: bytes


class Packets:
    """CCSDS 133.0-B's packets put back together from units in order,
    each virtual channel's apart from the others', as 732.0-B counts its
    units (``_VirtualChannel``)."""

    def __init__(self) -> None:
        self._channels: dict[int, _VirtualChannel] = {}

    def add(self, unit: Vcdu) -> Iterator[Packet]:
        if unit.version != 1 or unit.vcid == IDLE_VCID:
            return iter(())
        return self._channels.setdefault(unit.vcid, _VirtualChannel()).add(unit)


class _VirtualChannel:
    """A virtual channel's packets: a unit lost (its counter skipped)
    drops the packet under way and starts again at the next unit's first
    header pointer; one of idle data alone is passed over, the packet
    under way going on after it."""

    def __init__(self) -> None:
        self.buffer = bytearray()
        self.synchronised = False
        self.expected: int | None = None

    def add(self, unit: Vcdu) -> Iterator[Packet]:
        if self.expected is not None and unit.counter != self.expected:
            self.buffer = bytearray()
            self.synchronised = False
        self.expected = (unit.counter + 1) & 0xFFFFFF
        if unit.first_header == IDLE_DATA:
            return
        zone = unit.zone
        if not self.synchronised:
            if unit.first_header == NO_HEADER or unit.first_header >= ZONE_BYTES:
                return
            zone = zone[unit.first_header:]
            self.synchronised = True
        elif unit.first_header != NO_HEADER and unit.first_header < ZONE_BYTES:
            # A packet under way must end where the next one begins.
            before = len(self.buffer) + unit.first_header
            needed = self._whole_length()
            if needed is not None and needed > before:
                self.buffer = bytearray()
                zone = zone[unit.first_header:]
        self.buffer += zone
        while True:
            needed = self._whole_length()
            if needed is None or needed > len(self.buffer):
                break
            header = self.buffer[:6]
            apid = ((header[0] & 0x07) << 8) | header[1]
            sequence = ((header[2] & 0x3F) << 8) | header[3]
            data = bytes(self.buffer[6:needed])
            del self.buffer[:needed]
            yield Packet(apid, sequence, data)

    def _whole_length(self) -> int | None:
        if len(self.buffer) < 6:
            return None
        return 6 + int.from_bytes(self.buffer[4:6], "big") + 1
