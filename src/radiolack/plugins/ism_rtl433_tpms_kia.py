"""Kia's tyre pressure sensors, the Rio III's and some Hyundais', a
protocol of the tyres' family ported to Python and the shared chain from
rtl_433's src/devices/tpms_kia.c, at rtl_433's commit
9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its release
25.12), no public description of the protocol being known
(docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433 is
ported, never run; the tests check this port against the test modulator
written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    Kia Rio UB III (UB) 2011-2017 TPMS sensor and some Hyundai models too.

    Copyright (C) 2022 Lasse Mikkel Reinhold, Todor Uzunov aka teou, TTiges, 2019 Andreas
    Spiess, 2017 Christian W. Zuckschwerdt <zany@triq.net>

    This program is free software; you can redistribute it and/or modify it under the terms of
    the GNU General Public License as published by the Free Software Foundation; either version
    2 of the License, or (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: FSK, chips of 50 us, a preamble
of 16 chips, ED 71, then 69 bits in Manchester: 4 unknown bits; the
pressure, 8 bits, in fifths of a psi; the temperature, 8 bits, in degrees
Celsius plus 50; the ID, 32 bits; 12 bits that change from frame to
frame; and the first 5 bits of the CRC-8 of the eight bytes before them,
polynomial 0x07, initial value 0x76.

The port follows the file's description of the check, not its code. The
description says that the frame carries the CRC's first 5 bits, to which
000 is appended; the code clears the last 3 bits of the byte received
and compares it with the whole CRC computed, so that it refuses every
frame whose CRC does not end in 000, 7 in 8 of those that a sensor
sending its CRC's first 5 bits would send. The port compares the CRC's
first 5 bits alone, as the description says, which lets 1 random frame
in 32 through rather than 1 in 256. Which of the two real sensors follow
is not known without their frames: none was at hand.
"""

from __future__ import annotations

import numpy as np

from .ism_rtl433_bitbuffer import manchester, pack
from .ism_tyres import TYRES, read_rows
from .pulses import FSK, Nrz, Protocol, Reading, Row, crc8

PREAMBLE = (1, 1, 1, 0, 1, 1, 0, 1, 0, 1, 1, 1, 0, 0, 0, 1)    # ed 71
BITS = 69


def _decode(chips: np.ndarray, first: int, start_s: float) -> Reading | None:
    bits, end = manchester(chips, first, 2 * BITS)
    # As rtl_433, the 69th pair counted even when its chips are equal, its bit then a 0: a frame whose last
    # chip what follows it took is read, the CRC still checked.
    if end - first < 2 * BITS:
        return None
    b = pack(bits[:BITS])
    if crc8(b[:8], 0x07, 0x76) & 0xF8 != b[8]:
        return None
    pressure = (b[0] << 4 | b[1] >> 4) & 0xFF
    temperature = (b[1] << 4 | b[2] >> 4) & 0xFF
    identifier = (b[2] << 28 | b[3] << 20 | b[4] << 12 | b[5] << 4 | b[6] >> 4) & 0xFFFFFFFF
    return Reading("Kia", f"{identifier:08x}", None,
                   {"pressure_PSI": pressure / 5, "temperature_C": temperature - 50}, b, start_s)


def read_kia(rows: list[Row]) -> list[Reading]:
    # rtl_433 wants 154 chips from the preamble's start: its 16 and the frame's 138.
    return read_rows(rows, PREAMBLE, 2 * BITS, _decode)


KIA = Protocol("Kia TPMS", TYRES, FSK, Nrz(50e-6, spread=0.3), read_kia,
               "rtl_433's src/devices/tpms_kia.c, commit 9abb1f4")

PROTOCOLS = (KIA,)
