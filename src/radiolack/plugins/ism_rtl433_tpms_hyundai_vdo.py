"""Hyundai's tyre pressure sensors made by Continental/VDO, a protocol of
the tyres' family ported to Python and the shared chain from rtl_433's
src/devices/tpms_hyundai_vdo.c, at rtl_433's commit
9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its release
25.12), no public description of the protocol being known
(docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433 is
ported, never run; the tests check this port against the test modulator
written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    Hyundai TPMS (VDO) FSK 10 byte Manchester encoded CRC-8 TPMS data.

    Copyright (C) 2020 Todor Uzunov aka teou, TTiges, 2019 Andreas Spiess, 2017 Christian W. Zuckschwerdt <zany@triq.net>

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: FSK, chips of 52 us, the
preamble 55 55 55 56 in chips, then 80 bits in Manchester: a state byte,
the ID, 32 bits, the flags and a repeat counter, a nibble each, the
pressure in steps of 1.375 kPa, the temperature in degrees Celsius plus
50, a byte perhaps the battery's, and the CRC-8 of the nine bytes before
it, polynomial 0x07, initial value 0xAA.
"""

from __future__ import annotations

import numpy as np

from .ism_rtl433_bitbuffer import manchester, pack
from .ism_tyres import TYRES, read_rows
from .pulses import FSK, Nrz, Protocol, Reading, Row, crc8

PREAMBLE = (1, 0, 1, 0, 1, 0, 1, 0) * 3 + (1, 0, 1, 0, 1, 0, 0, 1)    # aa aa aa a9: 55 55 55 56 in the other tone
BITS = 80


def _decode(chips: np.ndarray, first: int, start_s: float) -> Reading | None:
    bits, _ = manchester(chips, first, BITS)
    if len(bits) < BITS:
        return None
    b = pack(bits[:BITS])
    if crc8(b[:9], 0x07, 0xAA) != b[9]:
        return None
    identifier = b[1] << 24 | b[2] << 16 | b[3] << 8 | b[4]
    state = f"state {b[0]:02x}, flags {b[5] >> 4:x}, repeat {b[5] & 0x0F}"
    return Reading("Hyundai-VDO", f"{identifier:08x}", None,
                   {"pressure_kPa": round(b[6] * 1.375, 3), "temperature_C": b[7] - 50, "state": state}, b, start_s)


def read_hyundai_vdo(rows: list[Row]) -> list[Reading]:
    # rtl_433 wants 80 chips from the preamble's start, fewer than the frame's 160, which the decoding checks:
    # it reads a 0 past the row's end, so that a frame whose last chip, a 0, the carrier's end took, is read
    # from 159 chips, as here, the CRC still checked.
    return read_rows(rows, PREAMBLE, 2 * BITS - 1, _decode)


HYUNDAI_VDO = Protocol("Hyundai-VDO TPMS", TYRES, FSK, Nrz(52e-6, spread=0.3), read_hyundai_vdo,
                       "rtl_433's src/devices/tpms_hyundai_vdo.c, commit 9abb1f4")

PROTOCOLS = (HYUNDAI_VDO,)
