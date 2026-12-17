"""Schrader's tyre pressure sensors EG53MA4 (Opel's, Vauxhall's, Saab's
and GM's) and SMD3MA4 (Subaru's), two protocols of the tyres' family
ported to Python and the shared chain from rtl_433's
src/devices/schraeder.c, at rtl_433's commit
9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its release
25.12), no public description of the protocols being known
(docs/design/plugins.md, ISM's decisions, Mixed sources). The file's
three other decoders, Schrader's first, the NIS315G3, which reads
SMD3MA4's frames at another pressure's scale, and BMW's MRXBC5A4, are
left out, as the owner chose twelve sensors (2026-12-15). rtl_433 is
ported, never run; the tests check this port against the test modulator
written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    Schrader TPMS protocol.

    Copyright (C) 2016 Benjamin Larsson
    and 2017 Christian W. Zuckschwerdt <zany@triq.net>

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocols, as the file describes them:

- EG53MA4: OOK in Manchester, halves of 123 us, a bit the level of its
  first half, the frame's first bit taken as 0; rows of 120 bits: 40 of
  sync, then the flags, 32 bits, the ID, 24 bits, the pressure in steps
  of 2.5 kPa, the temperature in degrees Fahrenheit, and the sum of the
  nine bytes before it; a frame whose ID, flags', pressure and
  temperature bytes are all 0 is refused.
- SMD3MA4: OOK in chips of 120 us, rows of 94 to 119 chips, 90 to 115
  here, as rtl_433 counts 4 zeros after the last pulse that the port does
  not: the preamble f5 55 55 55 e, its last two chips starting the
  frame, then 38 bits in Manchester, each bit its second chip, all of them inverted: a
  1, the flags, 3 bits, 0 when learning, 3 after a sudden change, 5 on
  waking, 7 while driving, the ID, 24 bits, the pressure in fifths of a
  psi, and 2 bits of check, the sum of the frame's 2-bit groups being 1
  modulo 4; no temperature; a frame whose first 32 bits are 0 is
  refused.
"""

from __future__ import annotations

from .ism_rtl433_bitbuffer import manchester, pack
from .ism_tyres import TYRES
from .pulses import OOK, Manchester, Nrz, Protocol, Reading, Row, add_bytes, find_pattern

EG53MA4_BITS = 120
SMD3MA4_TAIL = (0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 1, 1, 1, 0)    # 55 5e, the preamble's last 16 chips
SMD3MA4_BITS = 38
# The file's window on a row's length, 94 to 120 chips excluded, less the 4 zeros that rtl_433's PCM
# slicer adds after a row's last pulse (its reset limit over the chip, 480 / 120), which Nrz does not:
# the same frames, a preamble cut by 16 to 19 chips included, are read as rtl_433 reads them.
SMD3MA4_TRAILING = 4
# Half the preamble at least and the frame; the whole preamble, the frame and a byte more, excluded.
SMD3MA4_SHORTEST = 36 // 2 + 2 * SMD3MA4_BITS - SMD3MA4_TRAILING
SMD3MA4_LONGEST = 36 + 2 * SMD3MA4_BITS + 8 - SMD3MA4_TRAILING
SMD3MA4_STATES = {0: "learn", 3: "sudden change", 5: "wake up", 7: "driving"}


def read_eg53ma4(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        if len(row) != EG53MA4_BITS:
            continue
        b = row.bytes(40, 80)
        if not (b[1] or b[2] or b[4] or b[5] or b[7] or b[8]):
            continue
        if add_bytes(b[:9]) != b[9]:
            continue
        identifier = b[4] << 16 | b[5] << 8 | b[6]
        flags = b[0] << 24 | b[1] << 16 | b[2] << 8 | b[3]
        readings.append(Reading("Schrader-EG53MA4", f"{identifier:06X}", None,
                                {"pressure_kPa": b[7] * 2.5, "temperature_F": b[8], "state": f"flags {flags:08x}"},
                                b, row.start_s))
    return readings


def read_smd3ma4(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        if not SMD3MA4_SHORTEST <= len(row) < SMD3MA4_LONGEST:
            continue
        places = find_pattern(row.bits, SMD3MA4_TAIL)
        if not places:
            continue
        first = places[0] + len(SMD3MA4_TAIL) - 2
        # The frame's last chip may be a 0 that the gap after it took: it is read as one.
        bits, _ = manchester(row.bits, first, SMD3MA4_BITS)
        if len(bits) < SMD3MA4_BITS:
            continue
        b = pack([1 - bit for bit in bits])
        if not (b[0] or b[1] or b[2] or b[3]):
            continue
        if sum(byte >> shift & 0x03 for byte in b for shift in (0, 2, 4, 6)) & 0x03 != 1:
            continue
        flags = (b[0] & 0x70) >> 4
        identifier = (b[0] & 0x0F) << 20 | b[1] << 12 | b[2] << 4 | b[3] >> 4
        pressure = (b[3] & 0x0F) << 4 | b[4] >> 4
        readings.append(Reading("Schrader-SMD3MA4", f"{identifier:06X}", None,
                                {"pressure_PSI": pressure / 5, "state": SMD3MA4_STATES.get(flags, f"flags {flags}")},
                                b, row.start_s))
    return readings


EG53MA4 = Protocol("Schrader EG53MA4 TPMS", TYRES, OOK, Manchester(123e-6), read_eg53ma4,
                   "rtl_433's src/devices/schraeder.c, commit 9abb1f4")
SMD3MA4 = Protocol("Schrader SMD3MA4 TPMS", TYRES, OOK, Nrz(120e-6), read_smd3ma4,
                   "rtl_433's src/devices/schraeder.c, commit 9abb1f4")

PROTOCOLS = (EG53MA4, SMD3MA4)
