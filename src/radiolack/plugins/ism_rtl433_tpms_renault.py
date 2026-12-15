"""Renault's tyre pressure sensors, a protocol of the tyres' family ported
to Python and the shared chain from rtl_433's src/devices/tpms_renault.c,
at rtl_433's commit 9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13,
after its release 25.12), no public description of the protocol being
known (docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433
is ported, never run; the tests check this port against the test
modulator written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    FSK 9 byte Manchester encoded TPMS with CRC.

    Copyright (C) 2017 Christian W. Zuckschwerdt <zany@triq.net>

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: FSK, chips of 52 us, the
preamble 55 55 55 56 in chips (the higher tone 1), then 72 bits in
Manchester, each bit its first chip; nine bytes: six flags and the
pressure's top two bits, its low byte, 10 bits in steps of 0.75 kPa; the
temperature in degrees Celsius plus 30; the ID, 24 bits little-endian;
two bytes not understood; the CRC-8 of the eight before it, polynomial
0x07, initial value 0.
"""

from __future__ import annotations

from .ism_tyres import TYRES
from .pulses import FSK, Manchester, Protocol, Reading, Row, crc8, find_pattern

RENAULT_PREAMBLE = (0, 0, 0, 0, 0, 0, 0, 1)    # the preamble's last two bytes, 55 56, as Manchester bits
RENAULT_BITS = 72


def read_renault(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        for start in find_pattern(row.bits, RENAULT_PREAMBLE):
            first = start + len(RENAULT_PREAMBLE)
            if len(row.bits) - first < RENAULT_BITS:
                break
            b = row.bytes(first, RENAULT_BITS)
            if crc8(b[:8], 0x07, 0x00) != b[8]:
                continue
            identifier = b[5] << 16 | b[4] << 8 | b[3]
            pressure = ((b[0] & 0x03) << 8 | b[1]) * 0.75
            readings.append(Reading("Renault", f"{identifier:06x}", None,
                                    {"pressure_kPa": pressure, "temperature_C": b[2] - 30,
                                     "state": f"flags {b[0] >> 2:02x}"},
                                    b, row.start_s))
            break
    return readings


RENAULT = Protocol("Renault TPMS", TYRES, FSK, Manchester(52e-6), read_renault,
                   "rtl_433's src/devices/tpms_renault.c, commit 9abb1f4")

PROTOCOLS = (RENAULT,)
