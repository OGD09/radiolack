"""Ford's tyre pressure sensors, a protocol of the tyres' family ported to
Python and the shared chain from rtl_433's src/devices/tpms_ford.c, at
rtl_433's commit 9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13,
after its release 25.12), no public description of the protocol being
known (docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433
is ported, never run; the tests check this port against the test
modulator written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    FSK 8 byte Manchester encoded TPMS with simple checksum.

    Copyright (C) 2017 Christian W. Zuckschwerdt <zany@triq.net>

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: FSK, chips of 52 us, the
preamble 55 55 55 56 in chips, then 64 bits in Manchester: the ID, 32
bits; the pressure in quarters of a psi, its ninth bit in the flags'
0x20; the temperature in degrees Celsius plus 56, none when its top bit
is set; the flags, 0x44 moving, 0x04 at rest, 0x08 learning, their
other bits but the lowest two never set; and the sum of the seven bytes
before it. Flags that the file does not know are refused.
"""

from __future__ import annotations

import numpy as np

from .ism_rtl433_bitbuffer import manchester, pack
from .ism_tyres import TYRES, read_rows
from .pulses import FSK, Nrz, Protocol, Reading, Row

PREAMBLE = (1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 0, 1)    # aa a9: 55 56 in the other tone
BITS = 64
MODES = {0x08: "learn", 0x04: "at rest", 0x44: "moving"}
UNKNOWN = 0x90                  # flags never seen


def _decode(chips: np.ndarray, first: int, start_s: float) -> Reading | None:
    bits, _ = manchester(chips, first, 160)
    if len(bits) < BITS:
        return None
    b = pack(bits[:BITS])
    if sum(b[:7]) & 0xFF != b[7]:
        return None
    mode = MODES.get(b[6] & 0x4C)
    if mode is None or b[6] & UNKNOWN:
        return None
    identifier = b[0] << 24 | b[1] << 16 | b[2] << 8 | b[3]
    fields: dict[str, object] = {"pressure_PSI": ((b[6] & 0x20) << 3 | b[4]) * 0.25}
    if not b[5] & 0x80:
        fields["temperature_C"] = (b[5] & 0x7F) - 56
    fields["state"] = mode
    return Reading("Ford", f"{identifier:08x}", None, fields, b, start_s)


def read_ford(rows: list[Row]) -> list[Reading]:
    # rtl_433 wants 144 chips from the preamble's start: its 16 and the frame's 128.
    return read_rows(rows, PREAMBLE, 128, _decode)


FORD = Protocol("Ford TPMS", TYRES, FSK, Nrz(52e-6, spread=0.3), read_ford,
                "rtl_433's src/devices/tpms_ford.c, commit 9abb1f4")

PROTOCOLS = (FORD,)
