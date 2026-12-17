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

As rtl_433 reads it, from FSK_PULSE_PCM's chips of 52 us, the preamble
is sought anywhere among the chips, and the frame decoded in Manchester
after it: a few chips before the preamble that no Manchester pair
explains, the carrier's settling for instance, cost nothing, where a
Manchester slicer's row would end at them. A tone held after the frame
for longer than ``Nrz`` takes a run, which ends its row without it,
takes the frame's last chip with it when that chip has its tone, where
rtl_433's slicer keeps the chip: a row one chip short of the frame is
read with its last pair completed, the only valid pair that its first
chip leaves, the CRC checking the bit.
"""

from __future__ import annotations

import numpy as np

from .ism_rtl433_bitbuffer import manchester, pack
from .ism_tyres import TYRES, read_rows
from .pulses import FSK, Nrz, Protocol, Reading, Row, crc8

PREAMBLE = (1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 0, 1)    # aa a9: 55 56 in the other tone
BITS = 72


def _decode(chips: np.ndarray, first: int, start_s: float) -> Reading | None:
    if len(chips) == first + 2 * BITS - 1:
        chips = np.append(chips, 1 - chips[-1]).astype(chips.dtype)
    bits, _ = manchester(chips, first, 160)
    if len(bits) < BITS:
        return None
    b = pack(bits[:BITS])
    if crc8(b[:8], 0x07, 0x00) != b[8]:
        return None
    identifier = b[5] << 16 | b[4] << 8 | b[3]
    pressure = ((b[0] & 0x03) << 8 | b[1]) * 0.75
    return Reading("Renault", f"{identifier:06x}", None,
                   {"pressure_kPa": pressure, "temperature_C": b[2] - 30, "state": f"flags {b[0] >> 2:02x}"},
                   b, start_s)


def read_renault(rows: list[Row]) -> list[Reading]:
    # rtl_433 wants 160 chips from the preamble's start: its 16 and the frame's 144, the last one that its slicer
    # keeps completed here.
    return read_rows(rows, PREAMBLE, 2 * BITS - 1, _decode)


RENAULT = Protocol("Renault TPMS", TYRES, FSK, Nrz(52e-6, spread=0.3), read_renault,
                   "rtl_433's src/devices/tpms_renault.c, commit 9abb1f4")

PROTOCOLS = (RENAULT,)
