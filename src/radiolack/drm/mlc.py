"""Multilevel coding and its decoding (ES 201 980, section 7.3).

A `Scheme` holds one channel's code over one block of cells: its QAM, the
cells of its parts A and B, each level's punctured code and bit
interleaver. Its decoding reads each level in turn with a max-log metric
on each axis that knows the levels already decoded, then, for each
iteration, reads them all again knowing the others, re-encoded and
interleaved again: the iterations recover frames near the threshold, at
the processor time of the Viterbi decoder's runs (docs/design/
later-milestones.md, section 6, Where the spike stands).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .coding import Punctured, Viterbi, interleaver, prbs, punctured
from .tables import (CODE_RATES, FAC_RATE, INTERLEAVERS, MSC_16QAM_RATES, MSC_64QAM_RATES,
                     QAM_AXES, SDC_16QAM_RATES, SDC_4QAM_RATE)

_FAR = 1e30


def _rate(index: int) -> tuple[int, int]:
    """(RX, RY): the information bits and the bits sent of a code rate's pattern."""
    pattern = CODE_RATES[index]
    return len(pattern), sum(len(outputs) for outputs in pattern)


@dataclass(frozen=True, eq=False)
class Scheme:
    qam: int
    n1: int
    """Part A's cells."""
    n2: int
    """Part B's cells."""
    codes: tuple[Punctured, ...]
    tables: tuple[np.ndarray | None, ...]
    """Each level's bit interleaver over its 2 (n1 + n2) bits, or None."""

    @property
    def levels(self) -> int:
        return len(self.codes)

    @property
    def cells(self) -> int:
        return self.n1 + self.n2

    @property
    def bits_a(self) -> int:
        return sum(code.info_a for code in self.codes)

    @property
    def bits(self) -> int:
        """The information bits of a block, parts A and B."""
        return sum(code.info for code in self.codes)

    def _axis_bits(self):
        index = np.arange(len(QAM_AXES[self.qam]))
        return [(index >> (self.levels - 1 - level)) & 1 for level in range(self.levels)]

    def decode(self, cells: np.ndarray, weights: np.ndarray, viterbi: Viterbi,
               iterations: int = 0) -> tuple[np.ndarray, list[np.ndarray]]:
        """The block's information bits in the multiplex's order, part A's
        levels then part B's, energy dispersal removed, and each level's bits
        as sent, for the error ratio. `weights` is each cell's channel state,
        its gain's power over the noise."""
        z = np.empty(2 * self.cells)
        z[0::2], z[1::2] = cells.real, cells.imag
        w = np.repeat(np.asarray(weights, float), 2)
        points = np.asarray(QAM_AXES[self.qam])
        distance = (z[:, None] - points[None, :]) ** 2
        axis_bits = self._axis_bits()
        sent: list[np.ndarray | None] = [None] * self.levels
        info: list[np.ndarray | None] = [None] * self.levels
        for _ in range(1 + iterations):
            for level, (code, table) in enumerate(zip(self.codes, self.tables)):
                allowed = np.ones_like(distance, bool)
                for other in range(self.levels):
                    if other != level and sent[other] is not None:
                        allowed &= axis_bits[other][None, :] == sent[other][:, None]
                zero = np.where(allowed & (axis_bits[level] == 0)[None, :], distance, _FAR).min(axis=1)
                one = np.where(allowed & (axis_bits[level] == 1)[None, :], distance, _FAR).min(axis=1)
                metric = (one - zero) * w
                if table is not None:
                    ordered = np.empty_like(metric)
                    ordered[table] = metric
                    metric = ordered
                bits = viterbi(metric, code)
                coded = code.encode(bits)
                sent[level] = coded[table] if table is not None else coded
                info[level] = bits
        parts = [bits[:code.info_a] for bits, code in zip(info, self.codes)]
        parts += [bits[code.info_a:] for bits, code in zip(info, self.codes)]
        data = np.concatenate(parts) ^ prbs(self.bits)
        return data, sent

    def remodulate(self, sent: list[np.ndarray]) -> np.ndarray:
        """The cells that each level's bits as sent make."""
        index = np.zeros(2 * self.cells, np.int64)
        for level, bits in enumerate(sent):
            index |= bits.astype(np.int64) << (self.levels - 1 - level)
        axis = np.asarray(QAM_AXES[self.qam])[index]
        return axis[0::2] + 1j * axis[1::2]


def _tables(qam: int, n1: int, n2: int) -> tuple[np.ndarray | None, ...]:
    tables = []
    for t0 in INTERLEAVERS[qam]:
        if t0 is None:
            tables.append(None)
            continue
        parts = [interleaver(2 * n1, t0)] if n1 else []
        parts.append(interleaver(2 * n2, t0) + 2 * n1)
        table = np.concatenate(parts)
        table.setflags(write=False)
        tables.append(table)
    return tuple(tables)


@lru_cache(maxsize=None)
def fac_scheme(cells: int) -> Scheme:
    """The FAC: 4-QAM, one level at rate 3/5, its tail punctured as its bits."""
    code = punctured(FAC_RATE, 0, FAC_RATE, 2 * cells, cyclic_tail=True)
    return Scheme(4, 0, cells, (code,), _tables(4, 0, cells))


@lru_cache(maxsize=None)
def sdc_scheme(qam: int, cells: int) -> Scheme:
    """The SDC: 16-QAM on two levels or 4-QAM on one, equal protection."""
    rates = SDC_16QAM_RATES if qam == 16 else (SDC_4QAM_RATE,)
    codes = tuple(punctured(rate, 0, rate, 2 * cells) for rate in rates)
    return Scheme(qam, 0, cells, codes, _tables(qam, 0, cells))


class Unprotectable(ValueError):
    """Stream lengths or protection levels that no multiplex frame can hold."""


@lru_cache(maxsize=None)
def msc_scheme(qam: int, protection_a: int, protection_b: int, bytes_a: int, cells: int) -> Scheme:
    """The MSC's multiplex frame in standard mapping (7.3.1): part A, its
    `bytes_a` bytes at `protection_a`, then part B at `protection_b`."""
    table = {16: MSC_16QAM_RATES, 64: MSC_64QAM_RATES}.get(qam)
    if table is None:
        raise Unprotectable(f"{qam}-QAM in the MSC")
    if not (0 <= protection_a < len(table) and 0 <= protection_b < len(table)):
        raise Unprotectable(f"protection levels {protection_a} and {protection_b} in {qam}-QAM")
    levels = len(table[0]) - 1
    rates_a, rates_b = table[protection_a][:levels], table[protection_b][:levels]
    lcm = table[protection_a][levels]
    total_rate = sum(rx / ry for rx, ry in map(_rate, rates_a))
    n1 = math.ceil(8 * bytes_a / (2 * lcm * total_rate)) * lcm if bytes_a else 0
    if n1 > cells:
        raise Unprotectable(f"{bytes_a} bytes in part A exceed the multiplex frame")
    n2 = cells - n1
    codes = []
    for rate_a, rate_b in zip(rates_a, rates_b):
        rx, ry = _rate(rate_a)
        steps_a = 2 * n1 * rx // ry
        codes.append(punctured(rate_a, steps_a, rate_b, 2 * n2))
    for code in codes:
        if code.sent != 2 * (n1 + n2):
            raise Unprotectable(f"a level sends {code.sent} bits in {cells} cells")
    return Scheme(qam, n1, n2, tuple(codes), _tables(qam, n1, n2))
