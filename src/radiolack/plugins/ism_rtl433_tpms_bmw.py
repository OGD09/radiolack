"""BMW's tyre pressure sensors of the fourth and fifth generations, and
Audi's pressure alert, a protocol of the tyres' family ported to Python
and the shared chain from rtl_433's src/devices/tpms_bmw.c, at rtl_433's
commit 9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its
release 25.12), no public description of the protocol being known
(docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433 is
ported, never run; the tests check this port against the test modulator
written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    BMW Gen4 Gen5 TPMS and Audi TPMS Pressure Alert sensor.

    Copyright (C) 2024 Bruno OCTAU (ProfBoc75), \\@petrjac, \\@Gucioo, Christian W. Zuckschwerdt <christian@zuckschwerdt.org>

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: FSK, chips of 25 us, the
preamble aa 59, then bits in Manchester, each bit its second chip, all
of them inverted: 88 of them for BMW's frame, or 64 to 87 for Audi's
pressure alert, read on its first 64; the brand, the ID, 32 bits, the
pressure in steps of 2.45 kPa, the temperature in degrees Celsius plus
52, BMW's three bytes of flags, and the CRC-8 of the bytes before it,
polynomial 0x2F, initial value 0xAA, the CRC over the whole frame
nothing.
"""

from __future__ import annotations

import numpy as np

from .ism_rtl433_bitbuffer import manchester, pack
from .ism_tyres import TYRES, read_rows
from .pulses import FSK, Nrz, Protocol, Reading, Row, crc8

PREAMBLE = (1, 0, 1, 0, 1, 0, 1, 0, 0, 1, 0, 1, 1, 0, 0, 1)    # aa 59
BITS = 88           # BMW's frame
ALERT_BITS = 64     # Audi's pressure alert


def _decode(chips: np.ndarray, first: int, start_s: float) -> Reading | None:
    bits, _ = manchester(chips, first, BITS)
    if len(bits) < ALERT_BITS:
        return None
    length = BITS if len(bits) >= BITS else ALERT_BITS
    b = pack([1 - bit for bit in bits[:length]])
    if crc8(b, 0x2F, 0xAA) != 0:
        return None
    if length == BITS:
        model, state = "BMW-GEN5", f"brand {b[0]:02x}, flags {b[7]:02x} {b[8]:02x} {b[9]:02x}"
    else:
        model, state = "Audi-PressureAlert", f"brand {b[0]:02x}, pressure alert"
    identifier = b[1] << 24 | b[2] << 16 | b[3] << 8 | b[4]
    return Reading(model, f"{identifier:08x}", None,
                   {"pressure_kPa": round(b[5] * 2.45, 2), "temperature_C": b[6] - 52, "state": state}, b, start_s)


def read_bmw(rows: list[Row]) -> list[Reading]:
    # rtl_433 wants the alert's 64 bits at least after the preamble.
    return read_rows(rows, PREAMBLE, 2 * ALERT_BITS, _decode)


# Its chips' length measured within 5 % of 25 us: wider, Wireless M-Bus S1's chips of 30.5 us passed for its own, and
# a meter's Manchester frame gave a tyre now and then.
BMW = Protocol("BMW TPMS", TYRES, FSK, Nrz(25e-6, spread=0.05), read_bmw,
               "rtl_433's src/devices/tpms_bmw.c, commit 9abb1f4")

PROTOCOLS = (BMW,)
