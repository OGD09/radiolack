"""FT8's forward error correction (docs/design/plugins.md, FT8 and WSPR's
decoding): the CRC of 14 bits over a message's 77 and the (174, 91)
low-density parity-check code, decoded by belief propagation for many
candidates at once.

The parity-check matrix, ``PARITY_COLUMNS``, is the list of
ft4_ft8_public/parity.dat, the public description of the code that K1JT
published with "The FT4 and FT8 Communication Protocols" (QEX, July and
August 2020) and that ft8_lib distributes: for each of the codeword's
174 bits, the three of its 83 checks, counted from 1, that include it.
A codeword is the message's 77 bits, the CRC's 14, then the 83 parity
bits, sent in that order.

The CRC is the paper's: polynomial 0x2757 with its x^14 term, computed
over the 77 bits followed by five zeros, as ft8_lib's ft8/crc.c computes
it (``crc14``).

``decode`` is ported from ft8_lib, MIT, by Kārlis Goba, at its commit
9fec6ca39886edbf96f4f5e71edc76da5074e871 of 2025-08-23
(https://github.com/kgoba/ft8_lib): ft8/ldpc.c's ``bp_decode``, the
sum-product algorithm on log-likelihood ratios, a bit's ratio positive
for a 1, with a hard decision and the checks counted before each
iteration, an all-zero word refused, and success only once every check
passes. Its notice::

    Copyright (c) 2018 Kārlis Goba

    Permission is hereby granted, free of charge, to any person obtaining
    a copy of this software and associated documentation files (the
    "Software"), to deal in the Software without restriction, including
    without limitation the rights to use, copy, modify, merge, publish,
    distribute, sublicense, and/or sell copies of the Software, and to
    permit persons to whom the Software is furnished to do so, subject to
    the following conditions:

    The above copyright notice and this permission notice shall be
    included in all copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
    EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
    MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
    IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY
    CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT,
    TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE
    SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

What differs from ft8_lib, so that NumPy runs it: every candidate of a
slot is decoded at once, the messages between bits and checks held in
arrays, a check's product leaving each bit out by the products before
and after it; NumPy's tanh and atanh stand for ft8_lib's rational
approximations, the products bounded short of ±1.
"""

from __future__ import annotations

import numpy as np

N = 174                 # bits in a codeword
K = 91                  # the message's 77 bits and the CRC's 14
M = N - K               # checks
MESSAGE_BITS = 77
CRC_BITS = 14
CRC_POLYNOMIAL = 0x2757  # without its x^14 term
ITERATIONS = 25

PARITY_COLUMNS = (
    (16, 45, 73), (25, 51, 62), (33, 58, 78), (1, 44, 45), (2, 7, 61), (3, 6, 54),
    (4, 35, 48), (5, 13, 21), (8, 56, 79), (9, 64, 69), (10, 19, 66), (11, 36, 60),
    (12, 37, 58), (14, 32, 43), (15, 63, 80), (17, 28, 77), (18, 74, 83), (22, 53, 81),
    (23, 30, 34), (24, 31, 40), (26, 41, 76), (27, 57, 70), (29, 49, 65), (3, 38, 78),
    (5, 39, 82), (46, 50, 73), (51, 52, 74), (55, 71, 72), (44, 67, 72), (43, 68, 78),
    (1, 32, 59), (2, 6, 71), (4, 16, 54), (7, 65, 67), (8, 30, 42), (9, 22, 31),
    (10, 18, 76), (11, 23, 82), (12, 28, 61), (13, 52, 79), (14, 50, 51), (15, 81, 83),
    (17, 29, 60), (19, 33, 64), (20, 26, 73), (21, 34, 40), (24, 27, 77), (25, 55, 58),
    (35, 53, 66), (36, 48, 68), (37, 46, 75), (38, 45, 47), (39, 57, 69), (41, 56, 62),
    (20, 49, 53), (46, 52, 63), (45, 70, 75), (27, 35, 80), (1, 15, 30), (2, 68, 80),
    (3, 36, 51), (4, 28, 51), (5, 31, 56), (6, 20, 37), (7, 40, 82), (8, 60, 69),
    (9, 10, 49), (11, 44, 57), (12, 39, 59), (13, 24, 55), (14, 21, 65), (16, 71, 78),
    (17, 30, 76), (18, 25, 80), (19, 61, 83), (22, 38, 77), (23, 41, 50), (7, 26, 58),
    (29, 32, 81), (33, 40, 73), (18, 34, 48), (13, 42, 64), (5, 26, 43), (47, 69, 72),
    (54, 55, 70), (45, 62, 68), (10, 63, 67), (14, 66, 72), (22, 60, 74), (35, 39, 79),
    (1, 46, 64), (1, 24, 66), (2, 5, 70), (3, 31, 65), (4, 49, 58), (1, 4, 5),
    (6, 60, 67), (7, 32, 75), (8, 48, 82), (9, 35, 41), (10, 39, 62), (11, 14, 61),
    (12, 71, 74), (13, 23, 78), (11, 35, 55), (15, 16, 79), (7, 9, 16), (17, 54, 63),
    (18, 50, 57), (19, 30, 47), (20, 64, 80), (21, 28, 69), (22, 25, 43), (13, 22, 37),
    (2, 47, 51), (23, 54, 74), (26, 34, 72), (27, 36, 37), (21, 36, 63), (29, 40, 44),
    (19, 26, 57), (3, 46, 82), (14, 15, 58), (33, 52, 53), (30, 43, 52), (6, 9, 52),
    (27, 33, 65), (25, 69, 73), (38, 55, 83), (20, 39, 77), (18, 29, 56), (32, 48, 71),
    (42, 51, 59), (28, 44, 79), (34, 60, 62), (31, 45, 61), (46, 68, 77), (6, 24, 76),
    (8, 10, 78), (40, 41, 70), (17, 50, 53), (42, 66, 68), (4, 22, 72), (36, 64, 81),
    (13, 29, 47), (2, 8, 81), (56, 67, 73), (5, 38, 50), (12, 38, 64), (59, 72, 80),
    (3, 26, 79), (45, 76, 81), (1, 65, 74), (7, 18, 77), (11, 56, 59), (14, 39, 54),
    (16, 37, 66), (10, 28, 55), (15, 60, 70), (17, 25, 82), (20, 30, 31), (12, 67, 68),
    (23, 75, 80), (27, 32, 62), (24, 69, 75), (19, 21, 71), (34, 53, 61), (35, 46, 47),
    (33, 59, 76), (40, 43, 83), (41, 42, 63), (49, 75, 83), (20, 44, 48), (42, 49, 57),
)

_BOUND = 1.0 - 1e-7     # a product's bound short of ±1, where atanh is infinite


def _tables() -> tuple[np.ndarray, ...]:
    """The code's graph as arrays: each check's bits, padded to seven by the
    codeword's length, and where each bit stands among its checks' bits."""
    rows: list[list[int]] = [[] for _ in range(M)]
    for bit, checks in enumerate(PARITY_COLUMNS):
        for check in checks:
            rows[check - 1].append(bit)
    width = max(len(row) for row in rows)
    check_bits = np.full((M, width), N, dtype=np.intp)
    for check, row in enumerate(rows):
        check_bits[check, :len(row)] = row
    bit_checks = np.array(PARITY_COLUMNS, dtype=np.intp) - 1          # (N, 3)
    # For each check's place, which of its bit's three checks it is.
    place_in_bit = np.zeros((M, width), dtype=np.intp)
    for check, row in enumerate(rows):
        for place, bit in enumerate(row):
            place_in_bit[check, place] = list(bit_checks[bit]).index(check)
    # For each bit's check, where the bit stands in that check's row.
    place_in_check = np.zeros((N, 3), dtype=np.intp)
    for bit in range(N):
        for k, check in enumerate(bit_checks[bit]):
            place_in_check[bit, k] = rows[check].index(bit)
    return check_bits, bit_checks, place_in_bit, place_in_check


CHECK_BITS, BIT_CHECKS, PLACE_IN_BIT, PLACE_IN_CHECK = _tables()
_REAL = CHECK_BITS < N


def syndromes(words: np.ndarray) -> np.ndarray:
    """The number of checks that each of the words, rows of 174 bits of 0
    and 1, fails."""
    padded = np.concatenate([words, np.zeros((words.shape[0], 1), dtype=words.dtype)], axis=1)
    return (padded[:, CHECK_BITS].sum(axis=2) & 1).sum(axis=1)


def decode(llrs: np.ndarray, iterations: int = ITERATIONS) -> tuple[np.ndarray, np.ndarray]:
    """Decodes rows of 174 log-likelihood ratios, positive for a 1.

    Returns each row's bits and whether every check passed: a row that
    found no codeword, or only the word of zeros, is not ``ok``.
    """
    llrs = np.asarray(llrs, dtype=np.float64)
    count = llrs.shape[0]
    to_bits = np.zeros((count, N, 3))
    bits = np.zeros((count, N), dtype=np.uint8)
    ok = np.zeros(count, dtype=bool)
    best = np.full(count, M + 1)
    active = np.arange(count)
    for _ in range(iterations):
        if active.size == 0:
            break
        incoming = to_bits[active]
        totals = llrs[active] + incoming.sum(axis=2)
        hard = (totals > 0).astype(np.uint8)
        errors = syndromes(hard)
        better = errors < best[active]
        best[active[better]] = errors[better]
        bits[active[better]] = hard[better]
        found = (errors == 0) & (hard.sum(axis=1) > 0)
        ok[active[found]] = True
        zeros = hard.sum(axis=1) == 0
        keep = ~(found | zeros)
        active = active[keep]
        incoming = incoming[keep]
        totals = totals[keep]
        if active.size == 0:
            break
        # Bits to checks: a bit's total less what that check told it.
        padded_totals = np.concatenate([totals, np.zeros((active.size, 1))], axis=1)
        padded_in = np.concatenate([incoming, np.zeros((active.size, 1, 3))], axis=1)
        own = padded_in[:, CHECK_BITS, PLACE_IN_BIT]                  # (n, M, 7)
        to_checks = np.tanh(-(padded_totals[:, CHECK_BITS] - own) / 2)
        to_checks[:, ~_REAL] = 1.0
        # Checks to bits: the product of the others, by prefixes and suffixes.
        before = np.ones_like(to_checks)
        after = np.ones_like(to_checks)
        before[:, :, 1:] = np.cumprod(to_checks[:, :, :-1], axis=2)
        after[:, :, :-1] = np.cumprod(to_checks[:, :, :0:-1], axis=2)[:, :, ::-1]
        others = np.clip(before * after, -_BOUND, _BOUND)
        to_bits[active] = -2.0 * np.arctanh(others[:, BIT_CHECKS, PLACE_IN_CHECK])
    return bits, ok


def crc14(message_bits: np.ndarray) -> int:
    """The CRC of a message's 77 bits followed by five zeros."""
    remainder = 0
    top = 1 << (CRC_BITS - 1)
    for bit in list(message_bits[:MESSAGE_BITS]) + [0] * 5:
        remainder ^= int(bit) << (CRC_BITS - 1)
        if remainder & top:
            remainder = ((remainder << 1) ^ CRC_POLYNOMIAL) & ((1 << CRC_BITS) - 1)
        else:
            remainder = (remainder << 1) & ((1 << CRC_BITS) - 1)
    return remainder


def crc_matches(bits: np.ndarray) -> bool:
    """Whether a codeword's 14 CRC bits are those of its 77 message bits."""
    sent = 0
    for bit in bits[MESSAGE_BITS:K]:
        sent = (sent << 1) | int(bit)
    return sent == crc14(bits)
