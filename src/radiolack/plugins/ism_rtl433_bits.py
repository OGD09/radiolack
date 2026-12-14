"""The checks that the ISM sensors' ported protocols share, ported to
Python from rtl_433's src/bit_util.c, at rtl_433's commit
9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its release
25.12): a CRC-4, the LFSR digests of 8 bits, forward and reflected, and
of 16 bits, and the parity of a run of bytes (docs/design/plugins.md, ISM's decisions,
Mixed sources). rtl_433 is ported, never run; the tests check the
protocols that call these against the test modulator, which computes
them apart, bit after bit, from their descriptions.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    Various utility functions for use by device drivers.

    Copyright (C) 2015 Tommy Vestermark

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.
"""

from __future__ import annotations


def crc4(message: bytes, polynomial: int, initial: int) -> int:
    """The CRC-4 of whole bytes, most significant bit first."""
    remainder = initial << 4
    poly = polynomial << 4
    for byte in message:
        remainder ^= byte
        for _ in range(8):
            remainder = ((remainder << 1) ^ poly) if remainder & 0x80 else remainder << 1
            remainder &= 0xFF
    return remainder >> 4 & 0x0F


def lfsr_digest8(message: bytes, generator: int, key: int) -> int:
    """The digest of 8 bits by a linear feedback shift register, the
    bytes first to last, each bit most significant first, the key rolled
    right."""
    total = 0
    for byte in message:
        for shift in range(7, -1, -1):
            if byte >> shift & 1:
                total ^= key
            key = (key >> 1) ^ generator if key & 1 else key >> 1
    return total


def lfsr_digest16(message: bytes, generator: int, key: int) -> int:
    """The digest of 16 bits by a linear feedback shift register, the
    bytes first to last, each bit most significant first, the key rolled
    right."""
    total = 0
    for byte in message:
        for shift in range(7, -1, -1):
            if byte >> shift & 1:
                total ^= key
            key = (key >> 1) ^ generator if key & 1 else key >> 1
    return total


def lfsr_digest8_reflect(message: bytes, generator: int, key: int) -> int:
    """The reflected digest: the bytes last to first, each bit least
    significant first, the key rolled left."""
    total = 0
    for byte in reversed(message):
        for shift in range(8):
            if byte >> shift & 1:
                total ^= key
            key = ((key << 1) ^ generator if key & 0x80 else key << 1) & 0xFF
    return total


def parity8(byte: int) -> int:
    """A byte's parity: 1 when it holds an odd number of ones."""
    byte ^= byte >> 4
    byte &= 0x0F
    return (0x6996 >> byte) & 1


def parity_bytes(message: bytes) -> int:
    """The parity of all the bytes' bits together."""
    result = 0
    for byte in message:
        result ^= parity8(byte)
    return result
