"""The main service channel (ES 201 980, sections 6.2, 7.3 and 7.6): the
cell deinterleaver across multiplex frames, each frame's multilevel
decoding and its streams' bytes."""

from __future__ import annotations

from collections import deque

import numpy as np

from .coding import Viterbi, interleaver
from .fac import mer
from .mlc import Scheme, Unprotectable, msc_scheme
from .sdc import Multiplex
from .tables import CELL_INTERLEAVER_T0

QAM = {0: 64, 3: 16}
"""The FAC's MSC modes -> QAM. Modes 1 and 2, hierarchical modulation in
older versions of ES 201 980, are reserved since its version 4: no
station sends them, and the receiver refuses them by name (the owner,
2026-12-10)."""

RESERVED = "an MSC mode that the standard reserves"
"""Why a reserved MSC mode is refused."""


class Deinterleaver:
    """The cell deinterleaver: a multiplex frame's cells are sent across
    the next D frames, D being 5 for long interleaving and 1 for short."""

    def __init__(self, cells: int, depth: int):
        self.cells = cells
        self.depth = depth
        self.table = interleaver(cells, CELL_INTERLEAVER_T0)
        self.delay = np.arange(cells) % depth
        self._frames: deque[tuple[np.ndarray, np.ndarray]] = deque(maxlen=depth)

    def reset(self) -> None:
        """Forgets the frames received, as after samples lost."""
        self._frames.clear()

    def push(self, cells: np.ndarray, weights: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
        """Takes a received multiplex frame's cells and their channel state;
        returns the oldest whole frame, deinterleaved, once D have come."""
        self._frames.append((cells, weights))
        if len(self._frames) < self.depth:
            return None
        out_cells = np.empty(self.cells, np.complex128)
        out_weights = np.empty(self.cells)
        for delay, (frame_cells, frame_weights) in enumerate(self._frames):
            chosen = self.delay == delay
            out_cells[self.table[chosen]] = frame_cells[chosen]
            out_weights[self.table[chosen]] = frame_weights[chosen]
        return out_cells, out_weights


def scheme(msc_mode: int, multiplex: Multiplex, cells: int) -> Scheme:
    """The multiplex frame's code that the FAC's mode and the SDC's
    multiplex description set."""
    qam = QAM.get(msc_mode)
    if qam is None:
        raise Unprotectable(RESERVED)
    bytes_a = sum(stream.bytes_a for stream in multiplex.streams)
    return msc_scheme(qam, multiplex.protection_a, multiplex.protection_b, bytes_a, cells)


def streams(bits: np.ndarray, multiplex: Multiplex) -> list[bytes] | None:
    """Each stream's bytes, part A's then part B's, from a multiplex frame's
    bits, or None when the description asks for more bits than it holds."""
    total_a = 8 * sum(stream.bytes_a for stream in multiplex.streams)
    need = total_a + 8 * sum(stream.bytes_b for stream in multiplex.streams)
    if need > len(bits):
        return None
    out = []
    high, low = 0, total_a
    for stream in multiplex.streams:
        part = np.concatenate([bits[high:high + 8 * stream.bytes_a], bits[low:low + 8 * stream.bytes_b]])
        out.append(np.packbits(part).tobytes())
        high += 8 * stream.bytes_a
        low += 8 * stream.bytes_b
    return out


def decode(cells: np.ndarray, weights: np.ndarray, code: Scheme, multiplex: Multiplex,
           viterbi: Viterbi, iterations: int) -> tuple[list[bytes] | None, float]:
    """A deinterleaved multiplex frame's streams and the modulation error
    ratio of its cells against the points that its decoding implies, in dB."""
    bits, sent = code.decode(cells, weights, viterbi, iterations)
    return streams(bits, multiplex), mer(cells, code.remodulate(sent))
