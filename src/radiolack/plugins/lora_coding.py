"""LoRa's coding (docs/design/plugins.md, LoRa's decoding): from the soft
bits of a frame's symbols to its header and payload.

A frame's first eight symbols carry a block of SF - 2 codewords of 4/8:
the explicit header, five nibbles that no whitening covers, then the
payload's first nibbles. The rest goes in blocks of SF codewords, SF - 2
with the low data rate, of 4/5 to 4/8 as the header says. Each codeword is
a nibble, its lowest bit first, and its parity bits; a block's codewords
are interleaved diagonally over its symbols, one bit of each in each
symbol. The payload's bytes, their low nibble first, are XORed with a
whitening sequence; the CRC after them is not.

Ported from gr-lora_sdr, GPL-3.0-or-later (its MANIFEST.yml and
CITATION.cff, its LICENSE file the GNU GPL version 3), by Joachim Tapparel
and the Telecommunication Circuits Laboratory, EPFL, at its commit
862746dd1cf635c9c8a4bfbaa2c3a0ec3a5306c9
(https://github.com/tapparelj/gr-lora_sdr): lib/tables.h's whitening
sequence, lib/deinterleaver_impl.cc, lib/hamming_dec_impl.cc's soft
decoding, lib/header_decoder_impl.cc, lib/dewhitening_impl.cc and
lib/crc_verif_impl.cc, and lib/frame_sync_impl.cc's count of symbols.

What differs from gr-lora_sdr, so that NumPy runs it: a block's codewords
are compared with the sixteen at once by a product of matrices, whose
largest wins as gr-lora_sdr's; and how surely a block decodes is given
(``margin``), the share of its soft bits that agrees with the codewords
chosen, which tells a header from noise that passes its five bits of
checksum by chance.

``codeword`` and ``header_nibbles`` write what the rest reads, for LoRa
APRS's transmit functions (lorasend.py), which reach no device.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

HEADER_SYMBOLS = 8
HEADER_NIBBLES = 5
MAX_PAYLOAD = 255
LOW_RATE_SYMBOL_S = 0.016           # symbols longer than this take the low data rate

# The whitening sequence, one byte per payload byte (lib/tables.h).
WHITENING = bytes.fromhex(
    "fffefcf8f0e1c2850b172f5ebc78f1e3c68d1a3468d0a04080010204081123478e1c3871e2c48912254b972e5cb870e0"
    "c0810306 0c193264c992244993264d9b376edcb972e4c890204182050a152b56ad5bb66ddab56bd6ac59b265cb962c58"
    "b061c3870f1f3e7dfbf6eddbb76fdebd7af5ebd7ae5dba74e8d1a244881021 43860d1b366cd8b163c78f1e3c79f3e7ce"
    "9c3973e6cc983162c58b162d5ab469d2a44891 22458a142952a54a952a54a953a74e9d3b77eeddbb76ecd9b367cf9e3d"
    "7bf7efdfbf7efdfaf4e9d3a64c993366cd9a356ad4a851a3468c183060c183070e1d3a75ead5aa55ab57af5fbe7cf9f2"
    "e5ca942850a14284091327 4f9f3f7f".replace(" ", ""))

# The sixteen codewords, d0 d1 d2 d3 p0 p1 p2 p3, by d0 d1 d2 d3's value,
# and those of 4/5, whose one parity bit covers the four.
_CODEWORDS = (0, 23, 45, 58, 78, 89, 99, 116, 139, 156, 166, 177, 197, 210, 232, 255)
_CODEWORDS_5 = (0, 24, 40, 48, 72, 80, 96, 120, 136, 144, 160, 184, 192, 216, 232, 240)
_NIBBLES = np.array([int(f"{value:04b}"[::-1], 2) for value in range(16)], np.uint8)


def _signs(parity_bits: int) -> np.ndarray:
    """The codewords' bits as +1 and -1, one row each."""
    table = _CODEWORDS_5 if parity_bits == 1 else _CODEWORDS
    length = 4 + parity_bits
    return np.array([[1.0 if word >> (7 - bit) & 1 else -1.0 for bit in range(length)] for word in table])


_SIGNS = {parity_bits: _signs(parity_bits) for parity_bits in (1, 2, 3, 4)}


@dataclass(frozen=True)
class Header:
    """An explicit header: the payload's bytes, the parity bits of its
    codewords, 1 to 4 for 4/5 to 4/8, and whether a CRC follows it."""

    length: int
    parity_bits: int
    with_crc: bool


def low_rate(spreading: int, bandwidth_hz: float) -> bool:
    """Whether a frame's symbols take the low data rate optimisation, as
    the chips' datasheet asks beyond 16 ms."""
    return (1 << spreading) / bandwidth_hz > LOW_RATE_SYMBOL_S


def payload_symbols(header: Header, spreading: int, reduced: bool) -> int:
    """The symbols that follow the header's eight."""
    nibbles = 2 * header.length + (4 if header.with_crc else 0) - (spreading - 2 - HEADER_NIBBLES)
    size = spreading - 2 if reduced else spreading
    return max(0, math.ceil(nibbles / size)) * (4 + header.parity_bits)


def decode_blocks(soft: np.ndarray, parity_bits: int) -> tuple[np.ndarray, float]:
    """The nibbles of whole blocks from their symbols' soft bits, a row per
    symbol, the highest bit first, above 0 for a 1; and their margin, from
    0 to 1."""
    length = 4 + parity_bits
    size = soft.shape[1]
    blocks = soft.reshape(-1, length, size)
    symbol, bit = np.indices((length, size))
    words = np.empty((len(blocks), size, length))
    words[:, (symbol - bit - 1) % size, symbol] = blocks
    words = words.reshape(-1, length)
    scores = words @ _SIGNS[parity_bits].T
    best = scores.argmax(axis=1)
    total = float(np.abs(words).sum())
    margin = float(scores[np.arange(len(best)), best].sum()) / total if total > 0 else 0.0
    return _NIBBLES[best], margin


def codeword(nibble: int, parity_bits: int) -> tuple[int, ...]:
    """A nibble's codeword, its bits in the order that they are sent."""
    table = _CODEWORDS_5 if parity_bits == 1 else _CODEWORDS
    word = table[int(f"{nibble:04b}"[::-1], 2)]
    return tuple(word >> (7 - bit) & 1 for bit in range(4 + parity_bits))


def _header_check(a: int, b: int, c: int) -> int:
    """The checksum, five bits, of a header's first three nibbles."""

    def parity(*bits: int) -> int:
        return sum(bits) & 1

    a3, a2, a1, a0 = a >> 3 & 1, a >> 2 & 1, a >> 1 & 1, a & 1
    b3, b2, b1, b0 = b >> 3 & 1, b >> 2 & 1, b >> 1 & 1, b & 1
    c3, c2, c1, c0 = c >> 3 & 1, c >> 2 & 1, c >> 1 & 1, c & 1
    return (parity(a3, a2, a1, a0) << 4 | parity(a3, b3, b2, b1, c0) << 3 | parity(a2, b3, b0, c3, c1) << 2
            | parity(a1, b2, b0, c2, c1, c0) << 1 | parity(a0, b1, c3, c2, c1, c0))


def header_nibbles(header: Header) -> list[int]:
    """The five nibbles that carry ``header``, its checksum last."""
    fields = (header.length >> 4, header.length & 15, header.parity_bits << 1 | header.with_crc)
    check = _header_check(*fields)
    return [*fields, check >> 4, check & 15]


def read_header(nibbles: np.ndarray) -> Header | None:
    """The header that a frame's first five nibbles carry, or None when its
    checksum, its coding rate or its length is wrong."""
    a, b, c, high, low = (int(nibble) for nibble in nibbles[:HEADER_NIBBLES])
    length, parity_bits = a << 4 | b, c >> 1
    # The checksum's nibble holds one bit alone: the three others are zero.
    if high > 1 or (high << 4 | low) != _header_check(a, b, c) or not 1 <= parity_bits <= 4 or not length:
        return None
    return Header(length, parity_bits, bool(c & 1))


def crc16(data: bytes) -> int:
    """The CRC of x^16 + x^12 + x^5 + 1 from zero, highest bit first."""
    value = 0
    for byte in data:
        value ^= byte << 8
        for _ in range(8):
            value = (value << 1 ^ 0x1021) & 0xFFFF if value & 0x8000 else value << 1
    return value


def read_payload(nibbles: np.ndarray, header: Header) -> tuple[bytes, bool | None]:
    """The payload that the nibbles after the header carry, and whether its
    CRC passes, None without one: the CRC of all but its last two bytes,
    XORed with those two."""
    length = header.length
    pairs = np.asarray(nibbles[:2 * (length + (2 if header.with_crc else 0))], np.uint8).reshape(-1, 2)
    data = bytes((pairs[:, 0] | pairs[:, 1] << 4).tolist())
    payload = bytes(byte ^ white for byte, white in zip(data[:length], WHITENING))
    if not header.with_crc:
        return payload, None
    # A payload of one byte, which gr-lora_sdr does not read, has no last
    # two bytes: nothing published says what its CRC is, so it never passes.
    if length < 2:
        return payload, False
    check = crc16(payload[:-2]) ^ payload[-1] ^ payload[-2] << 8
    return payload, check == int.from_bytes(data[length:length + 2], "little")
