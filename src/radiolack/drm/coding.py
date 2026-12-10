"""DRM's channel coding (ES 201 980, sections 7.2 and 7.3): the
convolutional code and its puncturing, the bit and cell interleavers' tables,
the energy dispersal and the CRCs.

Decoding calls the Viterbi decoder of radiolack-drm's library
(`radiolack.drmlib`); encoding, which the multilevel decoder's iterations
need, is NumPy's.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .tables import CODE_RATES, GENERATORS, TAIL_BITS, TAIL_PATTERNS


def _mask(outputs: tuple[int, ...]) -> int:
    return sum(1 << output for output in outputs)


@lru_cache(maxsize=None)
def interleaver(size: int, t0: int) -> np.ndarray:
    """The interleaver's permutation (7.3.4 and 7.6): position i sends
    element table[i]."""
    s = 1
    while s < size:
        s <<= 1
    q = s // 4 - 1
    table = np.empty(size, np.int64)
    table[0] = value = 0
    for i in range(1, size):
        value = (t0 * value + q) % s
        while value >= size:
            value = (t0 * value + q) % s
        table[i] = value
    table.setflags(write=False)
    return table


@lru_cache(maxsize=None)
def prbs(length: int) -> np.ndarray:
    """The energy dispersal's sequence (7.2.2): x^9 + x^5 + 1 from all ones."""
    out = np.empty(length, np.uint8)
    register = 0x1FF
    for i in range(length):
        bit = ((register >> 4) ^ (register >> 8)) & 1
        register = ((register << 1) | bit) & 0x1FF
        out[i] = bit
    out.setflags(write=False)
    return out


def crc(bits, degree: int, polynomial: int) -> int:
    """The CRC of the standard's annex D: a register of `degree` ones, the
    polynomial without its highest term, the result inverted."""
    full = (1 << degree) - 1
    register = full
    for bit in bits:
        feedback = ((register >> (degree - 1)) & 1) ^ int(bit)
        register = (register << 1) & full
        if feedback:
            register ^= polynomial
    return register ^ full


def _crc_table(degree: int, polynomial: int) -> list[int]:
    """Each byte's effect on the register, for `crc_bytes`."""
    full = (1 << degree) - 1
    table = []
    for byte in range(256):
        register = byte << (degree - 8)
        for _ in range(8):
            register = ((register << 1) ^ (polynomial if register >> (degree - 1) & 1 else 0)) & full
        table.append(register)
    return table


_CRC_TABLES: dict[tuple[int, int], list[int]] = {}


def crc_bytes(data: bytes, degree: int, polynomial: int) -> int:
    """`crc` over whole bytes, a byte at a time, for degrees of 8 and more."""
    table = _CRC_TABLES.get((degree, polynomial))
    if table is None:
        table = _CRC_TABLES[(degree, polynomial)] = _crc_table(degree, polynomial)
    full = (1 << degree) - 1
    register = full
    for byte in data:
        register = ((register << 8) & full) ^ table[((register >> (degree - 8)) ^ byte) & 0xFF]
    return register ^ full


CRC8 = (8, 0x1D)        # x^8 + x^4 + x^3 + x^2 + 1
CRC16 = (16, 0x1021)    # x^16 + x^12 + x^5 + 1


def bits_value(bits) -> int:
    """The unsigned integer that bits write, the first the highest."""
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return value


_TAPS = np.array([[(generator >> (6 - delay)) & 1 for delay in range(7)] for generator in GENERATORS],
                 np.uint8)


def encode(bits: np.ndarray) -> np.ndarray:
    """The mother code's four outputs for each bit, from state zero:
    (len(bits), 4)."""
    bits = np.asarray(bits, np.uint8)
    out = np.empty((len(bits), 4), np.uint8)
    for output, taps in enumerate(_TAPS):
        out[:, output] = np.convolve(bits, taps)[:len(bits)] & 1
    return out


@dataclass(frozen=True, eq=False)
class Punctured:
    """One level's punctured code over a block: which outputs each step
    sends, and the information bits of its parts A and B."""

    masks: np.ndarray
    """uint8, one per step, the tail's included: bit j for output j."""
    info_a: int
    info_b: int

    @property
    def info(self) -> int:
        return self.info_a + self.info_b

    @property
    def sent(self) -> int:
        return int(self.selection.sum())

    @property
    def selection(self) -> np.ndarray:
        """(steps, 4) booleans: the outputs sent."""
        return ((self.masks[:, None] >> np.arange(4)[None, :]) & 1).astype(bool)

    def encode(self, info: np.ndarray) -> np.ndarray:
        """The bits that the information bits send, the tail added."""
        bits = np.concatenate([np.asarray(info, np.uint8), np.zeros(TAIL_BITS, np.uint8)])
        return encode(bits)[self.selection]


@lru_cache(maxsize=None)
def punctured(rate_a: int, steps_a: int, rate_b: int, sent_b: int, cyclic_tail: bool = False) -> Punctured:
    """A level's code (7.3.3): `steps_a` information bits at the code rate
    `rate_a`, then as many at `rate_b` as `sent_b` bits allow with the tail
    after them, whose puncturing table 68 gives. With `cyclic_tail`, as for
    the FAC, the tail follows part B's pattern instead and part B takes
    `sent_b` bits exactly."""
    pattern_a, pattern_b = CODE_RATES[rate_a], CODE_RATES[rate_b]
    rx = len(pattern_b)
    ry = sum(len(outputs) for outputs in pattern_b)
    masks = [_mask(pattern_a[i % len(pattern_a)]) for i in range(steps_a)]
    if cyclic_tail:
        steps = sent_b * rx // ry
        if steps * ry != sent_b * rx:
            raise ValueError(f"{sent_b} bits do not fill whole patterns")
        info_b = steps - TAIL_BITS
        masks += [_mask(pattern_b[i % rx]) for i in range(steps)]
    else:
        info_b = rx * ((sent_b - 12) // ry)
        r = (sent_b - 12) - ry * ((sent_b - 12) // ry)
        masks += [_mask(pattern_b[i % rx]) for i in range(info_b)]
        masks += [_mask(outputs) for outputs in TAIL_PATTERNS[r]]
    code = Punctured(np.array(masks, np.uint8), steps_a, info_b)
    code.masks.setflags(write=False)
    return code


class Viterbi:
    """The compiled Viterbi decoder of a loaded radiolack-drm library."""

    def __init__(self, library: ctypes.CDLL):
        function = library.radiolack_drm_viterbi
        function.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        function.restype = ctypes.c_int
        self._function = function

    def __call__(self, metrics: np.ndarray, code: Punctured) -> np.ndarray:
        """The information bits of a block from its bits' soft values,
        positive for 0, in the order sent."""
        metrics = np.ascontiguousarray(metrics, np.float32)
        masks = code.masks
        bits = np.empty(len(masks), np.uint8)
        status = self._function(metrics.ctypes.data, len(metrics), masks.ctypes.data, len(masks),
                                bits.ctypes.data)
        if status != 0:
            raise ValueError(f"the Viterbi decoder refused the block ({status})")
        return bits[:code.info]
