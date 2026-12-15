"""Toyota's tyre pressure sensors, Pacific Industries' PMV-C210, a
protocol of the tyres' family ported to Python and the shared chain from
rtl_433's src/devices/tpms_toyota.c, at rtl_433's commit
9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its release
25.12), no public description of the protocol being known
(docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433 is
ported, never run; the tests check this port against the test modulator
written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    FSK 9-byte Differential Manchester encoded TPMS data with CRC-8.

    Copyright (C) 2017 Christian W. Zuckschwerdt <zany@triq.net>

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: FSK, chips of 52 us, a sync of
14 chips, 01010101001111, then 72 bits in differential Manchester and a
trailer: the ID, 32 bits; a state bit; the pressure, 8 bits, in quarters
of a psi from -7 psi; the temperature, 8 bits, in degrees Celsius plus
40; 7 more state bits; the pressure again, inverted; and the CRC-8 of
the eight bytes before it, polynomial 0x07, initial value 0x80.
"""

from __future__ import annotations

import numpy as np

from .ism_rtl433_bitbuffer import differential_manchester, pack
from .ism_tyres import TYRES, read_rows
from .pulses import FSK, Nrz, Protocol, Reading, Row, crc8

PREAMBLE = (1, 0, 1, 0, 1, 0, 0, 1, 1, 1, 1, 0)    # a9 e, the sync's end and the frame's first chip
BITS = 72


def _decode(chips: np.ndarray, first: int, start_s: float) -> Reading | None:
    first -= 1          # the pattern's last chip is the frame's first
    bits, end = differential_manchester(chips, first, 80)
    if end - first < 2 * BITS or len(bits) < BITS:
        return None
    b = pack(bits[:BITS])
    if crc8(b[:8], 0x07, 0x80) != b[8]:
        return None
    pressure = (b[4] & 0x7F) << 1 | b[5] >> 7
    if pressure != b[7] ^ 0xFF:
        return None
    identifier = b[0] << 24 | b[1] << 16 | b[2] << 8 | b[3]
    temperature = (b[5] & 0x7F) << 1 | b[6] >> 7
    status = (b[4] & 0x80) | (b[6] & 0x7F)
    return Reading("Toyota", f"{identifier:08x}", None,
                   {"pressure_PSI": pressure * 0.25 - 7.0, "temperature_C": temperature - 40,
                    "state": f"status {status:02x}"}, b, start_s)


def read_toyota(rows: list[Row]) -> list[Reading]:
    # rtl_433 wants 156 chips from the pattern's start: its 12 and 144 after it.
    return read_rows(rows, PREAMBLE, 144, _decode)


TOYOTA = Protocol("Toyota TPMS", TYRES, FSK, Nrz(52e-6, spread=0.3), read_toyota,
                  "rtl_433's src/devices/tpms_toyota.c, commit 9abb1f4")

PROTOCOLS = (TOYOTA,)
