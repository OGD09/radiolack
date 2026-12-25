"""LRPT's link, from the demodulator's soft bits to the virtual channel
data units (docs/design/plugins.md, Meteor-M's decoding), apart from the
plugin: Meteor-M's own layers, then CCSDS's (radiolack/plugins/ccsds.py).

Meteor-M's own, which no public document describes and which the owner
chose on 2026-12-19 to take from meteor_decode (MIT, by dbdexter-dev,
https://github.com/dbdexter-dev/meteor_decode, commit
e7ca456ea969dc4834b5544c3789de1dd5d2f663), its facts read and this code
written for Radiolack: the 80k mode's marker 0x27 before every 72 bits
and its interleaver, CGMS 04's 36 branches of 2048 bits, deinterleaved
as ``out[k] = in[k + (k mod 36) x 36 x 2048]`` from a marker
(``deinterleave``); and the N2-x satellites' differential coding, I and
Q apart, each bit the product of its symbol and the one before, Q's
negated (``differential``).

The demodulator's stream keeps an ambiguity: where its bits start, and
the signs of its even and odd bits. Each layer seeks what it needs under
the four sign patterns at every offset: the 80k markers over each block
of ``MARKER_BLOCK`` bits (``markers``), the count of their groups kept
over a fade or a few bits lost, on which the interleaver rests, and the
sync marker's coded bits that its own bits alone set, 52 of the 64,
wherever they stand out of the stream (``frames``), each frame found
apart from the others, so that a bit lost or gained costs only the frames
that it cuts. Each frame is decoded by Viterbi with ``ccsds.MARGIN_BITS``
on each side, derandomised and corrected by Reed-Solomon, in the
conventional basis, or the dual one where it corrects more of the first
frames (``decode_frames``, ``link``).
The stream is read ``SLICE_BITS`` at a time, or a block or a batch of
frames, so that the memory taken beyond the stream itself, a byte a bit,
does not grow with the pass.
``decode`` takes a recording's channel into images, its mode and coding
chosen first when not given (``choose``), on the ``DETECT_S`` where its
signal shows the most (``strongest``).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from . import ccsds, lrpt_demod, msumr

MODES = {"72k": (72_000.0, False), "80k": (80_000.0, True)}     # symbol rate, interleaved
MARKER = 0x27
GROUP_BITS = 80
DATA_BITS = 72
BRANCHES = 36
BRANCH_DELAY = BRANCHES * 2048
MARKER_BLOCK = 80 * 1024                 # the 80k markers sought again over each such block, half a second
MARKER_SHARE = 0.75                      # a block's markers agreeing at least this much
FRAME_THRESHOLD = 38                     # of the sync marker's 52 bits, agreeing at least
VITERBI_ROWS = 256
BASIS_FRAMES = 24                        # the frames that settle the Reed-Solomon basis, among the first VITERBI_ROWS
SLICE_BITS = 1 << 20                     # of the stream, at once; even, as I and Q alternate


def _signs(pattern: int) -> np.ndarray:
    """A pattern's signs of the even and odd bits: bit 0 flips the even,
    bit 1 the odd."""
    return np.array([-1 if pattern & 1 else 1, -1 if pattern & 2 else 1], np.int8)


def patterned(bits: np.ndarray, pattern: int, first: int = 0) -> np.ndarray:
    """``bits``, the first of which has index ``first`` in its stream,
    their signs as ``pattern`` says."""
    if pattern == 0:
        return bits
    signs = _signs(pattern)
    out = bits.astype(np.int16) * signs[(first + np.arange(len(bits))) % 2]
    return np.clip(out, -127, 127).astype(np.int8)


def differential(bits: np.ndarray) -> np.ndarray:
    """The N2-x satellites' differential coding undone on soft bits: each
    bit the product of itself and the bit two before, the odd ones
    negated, its magnitude the product's square root."""
    out = np.zeros(len(bits), np.int8)
    for start in range(2, len(bits), SLICE_BITS):
        wide = bits[start - 2:start + SLICE_BITS].astype(np.int32)
        product = wide[2:] * wide[:-2]
        product[1::2] = -product[1::2]
        out[start:start + SLICE_BITS] = np.sign(product) * np.sqrt(np.abs(product))
    return out


def _marker_levels() -> np.ndarray:
    return np.array([1 if MARKER & (0x80 >> bit) else -1 for bit in range(8)], np.int8)


@dataclass
class Deinterleaved:
    """The 80k mode's data bits, the markers out, and the blocks whose
    markers were not found."""

    bits: np.ndarray
    lost_blocks: int


def markers(hard: np.ndarray) -> tuple[int, int, float]:
    """Where the markers stand in ``hard`` bits (+1 and -1): the offset
    within a group, the sign pattern and the share of markers' bits that
    agree."""
    groups = len(hard) // GROUP_BITS - 1
    if groups <= 0:
        return 0, 0, 0.0
    template = _marker_levels().astype(np.int32)
    best = (0, 0, -1.0)
    for offset in range(GROUP_BITS):
        cells = hard[offset:offset + groups * GROUP_BITS].reshape(groups, GROUP_BITS)[:, :8].astype(np.int32)
        sums = (cells * template).sum(axis=0)
        even, odd = sums[(offset + np.arange(8)) % 2 == 0].sum(), sums[(offset + np.arange(8)) % 2 == 1].sum()
        for pattern in range(4):
            signs = _signs(pattern)
            agreement = (signs[0] * even + signs[1] * odd) / (8 * groups)
            if agreement > best[2]:
                best = (offset, pattern, float(agreement))
    return best


def deinterleave(bits: np.ndarray) -> Deinterleaved:
    """The 80k mode's stream into its data bits, deinterleaved: each block
    of ``MARKER_BLOCK`` bits cut at its markers and its signs set, its
    data bits put back in order, as they come, from their branches'
    delays, bit j to ``j - (j mod 36) x 36 x 2048``. These count
    groups, so that one group too few or too many would mix the bits of
    18 s: a block without markers keeps its groups, silent, and markers a
    few bits early or late, where some were lost, are the next group's."""
    out = np.empty(len(bits), np.int8)      # nine bits in ten, less the interleaver's span
    count = lost = 0
    position = 0
    while position + 2 * GROUP_BITS <= len(bits):
        end = min(len(bits), position + MARKER_BLOCK)
        offset, pattern, share = markers(np.where(bits[position:end] < 0, -1, 1).astype(np.int8))
        found = share >= MARKER_SHARE
        if not found:
            offset = 0
        elif count and offset > GROUP_BITS // 2:
            offset -= GROUP_BITS
        start = position + offset
        groups = (end - start) // GROUP_BITS
        if found:
            # The pattern is the block's: its parity counted from the block's start.
            cells = patterned(bits[start:start + groups * GROUP_BITS], pattern, offset)
            data = cells.reshape(groups, GROUP_BITS)[:, 8:].reshape(-1)
        else:
            lost += 1
            data = np.zeros(groups * DATA_BITS, np.int8)
        index = np.arange(count, count + len(data))
        index -= index % BRANCHES * BRANCH_DELAY
        kept = index >= 0
        out[index[kept]] = data[kept]
        count += len(data)
        position = start + groups * GROUP_BITS
    return Deinterleaved(out[:max(0, count - (BRANCHES - 1) * BRANCH_DELAY)], lost)


@dataclass
class Found:
    """A frame's start in the stream, its sign pattern and how many of
    the sync marker's bits agreed."""

    position: int
    pattern: int
    score: int


def _correlate(hard: np.ndarray, template: np.ndarray) -> np.ndarray:
    """``out[x] = sum_j template[j] hard[x + j]`` over the template's
    nonzero terms, in 16-bit sums: a few dozen passes over the stream."""
    m = len(template)
    out = np.zeros(max(0, len(hard) - m + 1), np.int16)
    for j in np.flatnonzero(template):
        piece = hard[j:j + len(out)]
        if template[j] > 0:
            out += piece
        else:
            out -= piece
    return out


def frames(bits: np.ndarray, threshold: int = FRAME_THRESHOLD) -> list[Found]:
    """Every frame whose sync marker stands out of ``bits``, under any of
    the four patterns, the best one within each half frame kept."""
    template = 2 * ccsds.MARKER_BITS.astype(np.int8) - 1
    even_template = np.where(np.arange(len(template)) % 2 == 0, template, 0)
    odd_template = np.where(np.arange(len(template)) % 2 == 1, template, 0)
    candidates = []
    for start in range(0, len(bits) - len(template) + 1, SLICE_BITS):
        hard = np.where(bits[start:start + SLICE_BITS + len(template) - 1] < 0, -1, 1).astype(np.int8)
        a = _correlate(hard, even_template)      # the bits at even j
        b = _correlate(hard, odd_template)
        # out[x] covers the bits x + j: the frame starts MARKER_OFFSET before, and bit x + j has x's parity at
        # even j.
        even = np.arange(len(a)) % 2 == 0
        for pattern in range(4):
            signs = _signs(pattern)
            # Bit x + j has the parity of x + j: even j share x's parity.
            score = np.where(even, signs[0], signs[1]) * a + np.where(even, signs[1], signs[0]) * b
            for index in np.flatnonzero(score >= threshold):
                candidates.append((int(score[index]), start + int(index) - ccsds.MARKER_OFFSET, pattern))
    candidates.sort(reverse=True)
    kept: list[Found] = []
    taken: list[int] = []
    half = ccsds.CODED_BITS // 2
    for score, position, pattern in candidates:
        if any(abs(position - other) < half for other in taken):
            continue
        taken.append(position)
        kept.append(Found(position, pattern, score))
    kept.sort(key=lambda each: each.position)
    return kept


@dataclass
class Frame:
    """A frame found: where, its Viterbi's bytes, and its virtual channel
    data unit once Reed-Solomon corrected it, else None."""

    found: Found
    unit: ccsds.Vcdu | None
    errors: tuple[int, ...]


@dataclass
class Linked:
    """What the link gave: the frames found, the units in their order,
    and the counts."""

    frames: list[Frame] = field(default_factory=list)
    dual_basis: bool = False
    lost_marker_blocks: int = 0

    @property
    def units(self) -> list[ccsds.Vcdu]:
        return [frame.unit for frame in self.frames if frame.unit is not None]

    @property
    def corrected(self) -> int:
        return sum(1 for frame in self.frames if frame.unit is not None)

    @property
    def failed(self) -> int:
        return sum(1 for frame in self.frames if frame.unit is None)


def _soft_frames(bits: np.ndarray, found: list[Found]) -> np.ndarray:
    """Each frame's soft coded bits with the margins, as their pattern
    sets them, zeros where the stream ends."""
    margin = 2 * ccsds.MARGIN_BITS
    width = ccsds.CODED_BITS + 2 * margin
    rows = np.zeros((len(found), width), np.int8)
    for row, each in enumerate(found):
        low = each.position - margin
        high = low + width
        begin, end = max(0, low), min(len(bits), high)
        if end > begin:
            rows[row, begin - low:end - low] = patterned(bits[begin:end], each.pattern, begin)
    return rows


def decode_frames(bits: np.ndarray, found: list[Found], dual: bool | None = None,
                  progress: Callable[[float], None] | None = None) -> Linked:
    """Each frame found decoded, ``VITERBI_ROWS`` at a time: Viterbi, the
    randomiser undone, Reed-Solomon in the basis given, or chosen on the
    first frames; ``progress`` told the share done after each batch, which
    may raise to stop."""
    result = Linked()
    for start in range(0, len(found), VITERBI_ROWS):
        batch = found[start:start + VITERBI_ROWS]
        decoded = ccsds.viterbi(_soft_frames(bits, batch), ccsds.MARGIN_BITS, 8 * ccsds.CADU_BYTES)
        blocks = np.packbits(decoded, axis=1)[:, 4:] ^ ccsds.RANDOMISER[None, :]
        if dual is None:
            dual = _dual_basis(blocks[:BASIS_FRAMES])
        for each, fixed in zip(batch, ccsds.ReedSolomon(dual).correct(blocks)):
            unit = ccsds.Vcdu.read(bytes(fixed.data[:ccsds.VCDU_BYTES])) if fixed.data is not None else None
            result.frames.append(Frame(each, unit, fixed.errors))
        result.dual_basis = dual
        if progress is not None:
            progress((start + len(batch)) / len(found))
    return result


def _dual_basis(blocks: np.ndarray) -> bool:
    """The dual basis only when it corrects more of the first frames than
    the conventional one, which meteor_decode reads."""
    if not len(blocks):
        return False
    conventional = sum(each.data is not None for each in ccsds.ReedSolomon(False).correct(blocks))
    if conventional == len(blocks):
        return False
    dual = sum(each.data is not None for each in ccsds.ReedSolomon(True).correct(blocks))
    return dual > conventional


def link(bits: np.ndarray, mode: str, coded: bool, dual: bool | None = None,
         progress: Callable[[float], None] | None = None) -> Linked:
    """The demodulator's soft bits through Meteor-M's layers and CCSDS's,
    in ``mode``, differentially ``coded`` or not; ``progress`` told the
    share done now and then, which may raise to stop."""
    tell = progress or (lambda share: None)
    lost = 0
    if MODES[mode][1]:
        deinterleaved = deinterleave(bits)
        bits, lost = deinterleaved.bits, deinterleaved.lost_blocks
        tell(FOUND_SHARE / 3)
    if coded:
        bits = differential(bits)
        tell(FOUND_SHARE * 2 / 3)
    found = frames(bits)
    tell(FOUND_SHARE)
    result = decode_frames(bits, found, dual, lambda share: tell(FOUND_SHARE + (1 - FOUND_SHARE) * share))
    result.lost_marker_blocks = lost
    return result


def symbol_rate(mode: str) -> float:
    return MODES[mode][0]


def coded_bits_per_s() -> float:
    """The convolutional code's bits a second, the same in both modes."""
    return 2 * MODES["72k"][0]


DETECT_S = 30.0                          # what chooses a recording's mode and coding
LOOK_S = 1.0                             # its signal looked for this often, to find them
CHOSEN_SHARE = 0.1                       # a decode's progress once its mode is chosen, as a pass's takes
DEMODULATED_SHARE = 0.9                  # and once demodulated
LINKED_SHARE = 0.98                      # and once through the link, its images left to place
FOUND_SHARE = 0.1                        # the link's once the frames are found


@dataclass
class Decoded:
    """A recording decoded: its mode and coding, the link's frames, the
    channels' images, and the image packets that came but do not read or
    have no place."""

    mode: str
    coded: bool
    linked: Linked
    channels: dict[int, msumr.Channel]
    origin: int
    locked: float
    left_out: int


def strongest(samples: np.ndarray, rate_hz: float) -> int:
    """Where the ``DETECT_S`` that choose a recording's mode and coding
    begin: those where a signal shows the most often, looked for every
    ``LOOK_S``, the nearest to its middle, where a pass is highest, of
    several alike."""
    count, step = round(DETECT_S * rate_hz), round(LOOK_S * rate_hz)
    middle = max(0, (len(samples) - count) // 2)
    first = middle % step
    looks = [lrpt_demod.line_db(samples[start:], rate_hz) >= lrpt_demod.LOCK_DB
             for start in range(first, len(samples) - lrpt_demod.LINE_SAMPLES + 1, step)]
    shown = np.concatenate(([0], np.cumsum(looks)))
    within = math.ceil(count / step)
    starts = range(first, max(first, len(samples) - count) + 1, step)
    return max(starts, key=lambda start: (shown[min((start - first) // step + within, len(looks))]
                                          - shown[(start - first) // step], -abs(start - middle)))


def _between(tell: Callable[[float], None], first: float, last: float) -> Callable[[float], None]:
    """A step's ``progress``, its share between ``first`` and ``last`` of
    what ``tell`` is told."""
    return lambda share: tell(first + (last - first) * share)


def choose(samples: np.ndarray, rate_hz: float, progress: Callable[[float], None] | None = None) -> tuple[str, bool]:
    """The mode and coding of a recording from its ``strongest``
    ``DETECT_S``: 80k when its demodulator's bits carry the markers, 72k
    otherwise, and the coding (``_coding``); ``progress`` told the share
    done now and then, which may raise to stop."""
    tell = progress or (lambda share: None)
    start = strongest(samples, rate_hz)
    part = samples[start:start + round(DETECT_S * rate_hz)]
    bits = lrpt_demod.demodulate(part, rate_hz, symbol_rate("80k"), progress=_between(tell, 0.0, 0.4)).bits
    mode = "80k" if marked(bits) else "72k"
    if mode == "72k":
        bits = lrpt_demod.demodulate(part, rate_hz, symbol_rate(mode), progress=_between(tell, 0.4, 0.8)).bits
    return mode, _coding(bits, mode, _between(tell, 0.8, 1.0))


def marked(bits: np.ndarray) -> bool:
    """Whether the 80k mode's markers stand in one ``MARKER_BLOCK`` of
    ``bits`` at least, looked for every half block: a fade, or samples
    lost, hides them in others."""
    hard = np.where(bits < 0, -1, 1).astype(np.int8)
    return any(markers(hard[start:start + MARKER_BLOCK])[2] >= MARKER_SHARE
               for start in range(0, max(1, len(hard) - MARKER_BLOCK + 1), MARKER_BLOCK // 2))


def _coding(bits: np.ndarray, mode: str, tell: Callable[[float], None]) -> bool:
    """The coding of a mode's ``bits``: the differential one unless none
    corrects more frames."""
    plain = link(bits, mode, False, progress=_between(tell, 0.0, 0.5)).corrected
    return plain <= link(bits, mode, True, progress=_between(tell, 0.5, 1.0)).corrected


def decode(samples: np.ndarray, rate_hz: float, mode: str | None = None, coded: bool | None = None,
           dual: bool | None = None, chunk_s: float | None = None, warmup_s: float | None = None,
           progress: Callable[[float], None] | None = None) -> Decoded:
    """A recording's channel, centred, at ``rate_hz``, into images: its
    mode and coding chosen when not given (``choose``), the coding alone
    from the same stretch's bits when the mode is; the demodulator's chunks
    as ``lrpt_demod.demodulate`` takes them; ``progress`` told the share done
    every few seconds, ``CHOSEN_SHARE`` once the mode is chosen,
    ``DEMODULATED_SHARE`` once demodulated and ``LINKED_SHARE`` once its
    images are read, which may raise to stop."""
    tell = progress or (lambda share: None)
    tell(0.0)
    if mode is None:
        mode, chosen_coded = choose(samples, rate_hz, _between(tell, 0.0, CHOSEN_SHARE))
        coded = chosen_coded if coded is None else coded
    tell(CHOSEN_SHARE)
    demodulated = lrpt_demod.demodulate(samples, rate_hz, symbol_rate(mode), chunk_s, warmup_s,
                                        progress=_between(tell, CHOSEN_SHARE, DEMODULATED_SHARE))
    if coded is None:
        first = 2 * round(strongest(samples, rate_hz) / rate_hz * symbol_rate(mode))
        coded = _coding(demodulated.bits[first:first + 2 * round(DETECT_S * symbol_rate(mode))], mode,
                        lambda share: tell(DEMODULATED_SHARE))
    linked = link(demodulated.bits, mode, coded, dual, _between(tell, DEMODULATED_SHARE, LINKED_SHARE))
    packets = ccsds.Packets()
    gathered = msumr.Channels()
    for unit in linked.units:
        for packet in packets.add(unit):
            gathered.add(packet.apid, packet.sequence, packet.data)
    channels = gathered.channels()
    return Decoded(mode, coded, linked, channels, gathered.origin, demodulated.locked,
                   gathered.unread + gathered.misplaced)
