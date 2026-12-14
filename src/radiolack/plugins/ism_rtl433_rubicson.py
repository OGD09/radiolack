"""Rubicson's temperature sensors, also older TFA 30.3197 and inFactory's
ZX-7382-675, ZX-7614-675 and PT-310, a weather family's protocol ported
to Python and the shared chain from rtl_433's src/devices/rubicson.c, at
rtl_433's commit 9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13,
after its release 25.12), no public description of the protocol being
known (docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433
is ported, never run; the tests check this port against the test
modulator written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it, without a copyright holder
named (packaging/copyright repeats it):

    Rubicson or InFactory PT-310 temperature sensor.

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: 36 bits sent 12 times by pulse
position, as Nexus's (a pulse of about 500 us, a gap of about 1000 us
for a 0 and 2000 us for a 1, 4000 us between the rows), the PT-310's
rows 37 or 38 bits long. Nine nibbles: an 8-bit ID, drawn again at each
change of the battery; the battery (1 good), an unused bit and the
channel (0 to 2 for channels 1 to 3); the temperature, 12 bits signed in
tenths of a degree; a constant nibble 1111; a CRC-8 (polynomial 0x31,
initial value 0x6C) over the nibbles before it. A row is kept when it
repeats three times within the transmission.
"""

from __future__ import annotations

from .ism_weather import WEATHER
from .pulses import OOK, Ppm, Protocol, Reading, Row, crc8, repeated

RUBICSON_BITS = 36
RUBICSON_LONGEST = 38
RUBICSON_REPEATS = 3


def read_rubicson(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in repeated(rows, RUBICSON_BITS, RUBICSON_REPEATS, RUBICSON_LONGEST):
        b = row.bytes(0, RUBICSON_BITS)
        if b[3] & 0xF0 != 0xF0:
            continue
        checked = bytes((b[0], b[1], b[2], b[3] & 0xF0, (b[3] & 0x0F) << 4 | b[4] >> 4))
        if crc8(checked, 0x31, 0x6C):
            continue
        raw = (b[1] << 12 | b[2] << 4) & 0xFFFF
        if raw & 0x8000:
            raw -= 0x10000
        channel = ((b[1] & 0x30) >> 4) + 1
        fields = {"channel": channel, "battery_ok": int(bool(b[1] & 0x80)),
                  "temperature_C": round((raw >> 4) * 0.1, 1)}
        readings.append(Reading("Rubicson-Temperature", str(b[0]), channel, fields, b, row.start_s))
    return readings


RUBICSON = Protocol("Rubicson", WEATHER, OOK, Ppm(500e-6, 1000e-6, 2000e-6, 3000e-6), read_rubicson,
                    "rtl_433's src/devices/rubicson.c, commit 9abb1f4")

PROTOCOLS = (RUBICSON,)
