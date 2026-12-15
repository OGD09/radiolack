"""Pacific Industries' PMV-107J tyre pressure sensors, Toyota's in the
Americas, at 315 MHz, a protocol of the tyres' family ported to Python
and the shared chain from rtl_433's src/devices/tpms_pmv107j.c, at
rtl_433's commit 9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13,
after its release 25.12), no public description of the protocol being
known (docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433
is ported, never run; the tests check this port against the test
modulator written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    FSK 8-byte Differential Manchester encoded TPMS data with CRC-8.

    Copyright (C) 2017 Christian W. Zuckschwerdt <zany@triq.net>

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: FSK, chips of 100 us, a
preamble of seven chips, 1111110, then 66 bits in differential
Manchester and a 67th that rtl_433 waits for: the ID, 28 bits; six flags,
the battery low, a repeat counter of two bits, one unknown, a rapid
change of pressure and a failed self-test; the pressure, 8 bits, in steps
of 2.48 kPa from 40; the pressure again, inverted; the temperature in
degrees Celsius plus 40; and the CRC-8 of the 58 bits before it,
polynomial 0x13, initial value 0.
"""

from __future__ import annotations

import numpy as np

from .ism_rtl433_bitbuffer import differential_manchester, pack
from .ism_tyres import TYRES, read_rows
from .pulses import FSK, Nrz, Protocol, Reading, Row, crc8

PREAMBLE = (1, 1, 1, 1, 1, 0)
BITS = 66


def _decode(chips: np.ndarray, first: int, start_s: float) -> Reading | None:
    bits, end = differential_manchester(chips, first, 70)
    if end - first < 2 * (BITS + 1) or len(bits) < BITS:
        return None
    # Six zeros before the frame, so that its CRC's eight bytes are whole.
    b = pack([0] * 6 + bits[:BITS])
    if crc8(b[:8], 0x13, 0x00) != b[8]:
        return None
    pressure = b[5]
    if pressure != b[6] ^ 0xFF:
        return None
    identifier = b[0] << 26 | b[1] << 18 | b[2] << 10 | b[3] << 2 | b[4] >> 6
    flags = b[4] & 0x3F
    state = "self-test failed" if flags & 0x01 else "OK"
    if flags & 0x02:
        state += ", rapid change"
    return Reading("PMV-107J", f"{identifier:08x}", None,
                   {"pressure_kPa": round((pressure - 40) * 2.48, 2), "temperature_C": b[7] - 40,
                    "battery_ok": int(not flags & 0x20), "state": state}, b, start_s)


def read_pmv107j(rows: list[Row]) -> list[Reading]:
    # rtl_433 wants 134 chips after the pattern's start, 67 bits' worth: 128 after the pattern.
    return read_rows(rows, PREAMBLE, 128, _decode)


PMV107J = Protocol("PMV-107J TPMS", TYRES, FSK, Nrz(100e-6, spread=0.3), read_pmv107j,
                   "rtl_433's src/devices/tpms_pmv107j.c, commit 9abb1f4")

PROTOCOLS = (PMV107J,)
