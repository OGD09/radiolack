"""Honda's tyre pressure sensors of TRW (PPA-GF33), a protocol of the
tyres' family ported to Python and the shared chain from rtl_433's
src/devices/tpms_honda.c, at rtl_433's commit
9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its release
25.12), no public description of the protocol being known
(docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433 is
ported, never run; the tests check this port against the test modulator
written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    Honda (TRW PPA-GF33) TPMS sensor.

    Copyright (C) 2026 Benjamin Larsson

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: FSK, chips of 50 us, a marker of
23 chips, da e3 54, its last pair two equal chips that no Manchester
bit makes, then 64 bits in Manchester, each bit its second chip: the
pressure in fifths of a psi, the temperature in degrees Celsius plus 50,
the ID, 32 bits, the flags, and the CRC-8 of the seven bytes before it,
polynomial 0x07, initial value 0. A pressure of 1 to 49, below 10 psi,
is refused: another TRW sensor's frames read so. rtl_433 wants the
marker at the row's start; the chain's rows may begin before a frame,
so it is sought anywhere in the row.
"""

from __future__ import annotations

import numpy as np

from .ism_rtl433_bitbuffer import manchester, pack
from .ism_tyres import TYRES, read_rows
from .pulses import FSK, Nrz, Protocol, Reading, Row, crc8

MARKER = (1, 1, 0, 1, 1, 0, 1, 0, 1, 1, 1, 0, 0, 0, 1, 1, 0, 1, 0, 1, 0, 1, 0)     # da e3 54, 23 chips
BITS = 64


def _decode(chips: np.ndarray, first: int, start_s: float) -> Reading | None:
    bits, _ = manchester(chips, first, BITS)
    if len(bits) < BITS:
        return None
    b = pack(bits)
    if crc8(b[:7], 0x07, 0x00) != b[7]:
        return None
    if 0 < b[0] < 50:
        return None
    identifier = b[2] << 24 | b[3] << 16 | b[4] << 8 | b[5]
    return Reading("Honda-TRW", f"{identifier:08x}", None,
                   {"pressure_PSI": b[0] / 5, "temperature_C": b[1] - 50, "state": f"flags {b[6]:02x}"},
                   b, start_s)


def read_honda(rows: list[Row]) -> list[Reading]:
    # rtl_433 wants the frame's 128 chips after the marker.
    return read_rows(rows, MARKER, 2 * BITS, _decode)


HONDA = Protocol("Honda-TRW TPMS", TYRES, FSK, Nrz(50e-6, spread=0.3), read_honda,
                 "rtl_433's src/devices/tpms_honda.c, commit 9abb1f4")

PROTOCOLS = (HONDA,)
