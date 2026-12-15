"""Nissan's tyre pressure sensors, a protocol of the tyres' family ported
to Python and the shared chain from rtl_433's src/devices/tpms_nissan.c,
at rtl_433's commit 9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13,
after its release 25.12), no public description of the protocol being
known (docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433
is ported, never run; the tests check this port against the test
modulator written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    Nissan FSK 37 bit Manchester encoded checksummed TPMS data.
    Reference issue: https://github.com/merbanan/rtl_433/issues/1024

    Copyright (C) 2021 Alex Wilson <alex.david.wilson@gmail.com>

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: FSK, chips of 120 us, the
preamble f5 55 55 55 e, 36 chips, then 37 bits in Manchester, each bit
its second chip, all of them inverted: the mode, 3 bits; the ID, 24
bits; the pressure, 8 bits, in quarters of a psi plus 3 psi; and 2 bits
not understood; a checksum over them, the sum of each byte shifted
right by 7, 5, 3 and 1 and left by 1, the last byte's by 7, 5 and 3
alone, its complement's two low bits nothing.
"""

from __future__ import annotations

import numpy as np

from .ism_rtl433_bitbuffer import manchester, pack
from .ism_tyres import TYRES, read_rows
from .pulses import FSK, Nrz, Protocol, Reading, Row

PREAMBLE = (1, 1, 1, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1,
            1, 1, 1, 0)     # f5 55 55 55 e
BITS = 37


def checksum(b: bytes) -> int:
    """tpms_nissan.c's sum over the frame's five bytes, 0 for a frame
    whose check holds."""
    total = 0
    for byte in b[:4]:
        total = (total + (byte >> 7) + (byte >> 5) + (byte >> 3) + (byte >> 1) + ((byte << 1) & 0xFF)) & 0xFF
    total = (total + (b[4] >> 7) + (b[4] >> 5) + (b[4] >> 3)) & 0xFF
    return ~total & 0x03


def _decode(chips: np.ndarray, first: int, start_s: float) -> Reading | None:
    bits, _ = manchester(chips, first, 113)
    if len(bits) < BITS:
        return None
    # The bits inverted, the last byte's unused ones staying 0, as bitbuffer_invert leaves them.
    b = pack([1 - bit for bit in bits[:BITS]])
    if checksum(b) != 0:
        return None
    mode = b[0] >> 5
    identifier = (b[0] & 0x1F) << 19 | b[1] << 11 | b[2] << 3 | b[3] >> 5
    pressure = (b[3] & 0x1F) << 3 | b[4] >> 5
    unknown = (b[4] & 0x1F) >> 3
    return Reading("Nissan", f"{identifier:06x}", None,
                   {"pressure_PSI": pressure / 4 - 3, "state": f"mode {mode}, unknown {unknown}"}, b, start_s)


def read_nissan(rows: list[Row]) -> list[Reading]:
    # rtl_433 wants 77 chips from the preamble's start: its 36 and 41 of the frame.
    return read_rows(rows, PREAMBLE, 41, _decode)


NISSAN = Protocol("Nissan TPMS", TYRES, FSK, Nrz(120e-6, spread=0.3), read_nissan,
                  "rtl_433's src/devices/tpms_nissan.c, commit 9abb1f4")

PROTOCOLS = (NISSAN,)
