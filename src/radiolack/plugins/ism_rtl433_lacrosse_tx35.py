"""LaCrosse's "IT+" sensors, TX29-IT and TX35DTH-IT, also TFA Dostmann
30.3159.IT and 30.3155 and the TX25U's probe, a weather family's
protocol ported to Python and the shared chain from rtl_433's
src/devices/lacrosse_tx35.c, at rtl_433's commit
9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its release
25.12), no public description of the protocol being known
(docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433 is
ported, never run; the tests check this port against the test modulator
written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it, without a copyright holder
named (packaging/copyright repeats it):

    LaCrosse/StarMeteo/Conrad TX35 protocol.

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: FSK at 868 MHz, NRZ, bits of
55 us (the TX29, 58 us for the TX34) or 105 us (the TX35), the two
sensors' frames alike otherwise. A preamble of alternate bits, long or
short, ending 1010, the sync word 0x2DD4, then five bytes: the model
nibble, 9; a 6-bit ID drawn at each change of battery, a new battery's
bit and an unused one; the temperature in BCD tenths of a degree plus
40 C; the low battery and the humidity, 0x6A without a sensor of it and
0x7D for the TX25U's second probe, whose ID takes 0x40 more; and a
CRC-8 (polynomial 0x31) of the four bytes before it. The file says
nothing of which tone stands for a 1: both are tried. One leniency, the
CRC always checked: the port tries each place in a row where the
preamble's end, the sync word and the model nibble are found, where the
file reads its first alone. The file's ``newbattery``, the second byte's
new battery bit, is left out.
"""

from __future__ import annotations

from .ism_weather import WEATHER
from .pulses import FSK, Nrz, Protocol, Reading, Row, crc8, find_pattern

SYNC = (1, 0, 1, 0, 0, 0, 1, 0, 1, 1, 0, 1, 1, 1, 0, 1, 0, 1, 0, 0, 1, 0, 0, 1)   # 0xA2DD49: 1010, 2DD4, 9
NO_HUMIDITY = 0x6A
SECOND_PROBE = 0x7D


def _read(row: Row, model: str) -> Reading | None:
    for each in (row, Row(1 - row.bits, row.start_s)):
        for start in find_pattern(each.bits, SYNC):
            if start + 20 + 40 > len(each):
                break
            b = each.bytes(start + 20, 40)
            if crc8(b[:4], 0x31, 0) != b[4]:
                continue
            identifier = (b[0] & 0x0F) << 2 | b[1] >> 6
            temperature = 10 * (b[1] & 0x0F) + (b[2] >> 4) + 0.1 * (b[2] & 0x0F) - 40.0
            humidity = b[3] & 0x7F
            fields: dict[str, object] = {"battery_ok": int(not b[3] >> 7), "temperature_C": round(temperature, 1)}
            if humidity == SECOND_PROBE:
                identifier += 0x40
            elif humidity != NO_HUMIDITY:
                fields["humidity"] = humidity
            return Reading(model, str(identifier), None, fields, b, each.start_s)
    return None


def read_tx29(rows: list[Row]) -> list[Reading]:
    return [reading for row in rows if (reading := _read(row, "LaCrosse-TX29IT")) is not None]


def read_tx35(rows: list[Row]) -> list[Reading]:
    return [reading for row in rows if (reading := _read(row, "LaCrosse-TX35DTHIT")) is not None]


SOURCE = "rtl_433's src/devices/lacrosse_tx35.c, commit 9abb1f4"
# Runs up to rtl_433's reset_limit, 4 ms; each bit's length taken from runs within 30 % of it, so that
# the TX35's slicer does not take a TX29's bits, half as long, for its own.
TX29 = Protocol("LaCrosse TX29-IT", WEATHER, FSK, Nrz(55e-6, longest=72, spread=0.3), read_tx29, SOURCE)
TX35 = Protocol("LaCrosse TX35DTH-IT", WEATHER, FSK, Nrz(105e-6, longest=38, spread=0.3), read_tx35, SOURCE)

PROTOCOLS = (TX29, TX35)
