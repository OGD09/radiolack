"""Acurite's 592TXR tower sensors, temperature and humidity, also 592TX,
06002RM and 6044M, a weather family's protocol ported to Python and the
shared chain from rtl_433's src/devices/acurite.c, at rtl_433's commit
9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its release
25.12), no public description of the protocol being known
(docs/design/plugins.md, ISM's decisions, Mixed sources): its tower
sensor's message alone, the file's other sensors left out. rtl_433 is
ported, never run; the tests check this port against the test modulator
written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    Acurite weather stations and temperature / humidity sensors.

    Copyright (c) 2015, Jens Jenson, Helge Weissig, David Ray Thompson, Robert Terzi
    Enhanced Acurite-606TX by Boing <dhs.mobil@gmail.com>

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: by pulse width, about 408 us
high and 204 us low for a 1 and 220 us high and 392 us low for a 0,
each row after sync pulses of 620 us, three rows. Seven bytes: the
channel, A, B or C (11, 10 and 00, 01 refused), and a 14-bit ID; a
parity bit, the battery (1 good) and the message type, 0x04; a parity
bit and the humidity, 7 bits, 127 for none; the temperature, 14 bits
in two bytes after their parity bits, in tenths of a degree plus
100 C; and the sum of the six bytes before it. The bytes from the third
to the sixth hold an even number of ones together. A humidity above
100 % but 127 and a temperature outside -40 to 70 C are refused.
"""

from __future__ import annotations

from .ism_rtl433_bits import parity_bytes
from .ism_weather import WEATHER
from .pulses import OOK, Protocol, Pwm, Reading, Row, add_bytes

TOWER_TYPE = 0x04
TOWER_BYTES = 7
CHANNELS = ("C", "E", "B", "A")         # by the first byte's top two bits, E an error


def read_tower(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        length = len(row) // 8
        if not TOWER_BYTES <= length <= 10:
            continue
        b = row.bytes(0, length * 8)
        if b[0] == 0 and b[1] == 0 and b[2] == 0 and b[length - 1] == 0:
            continue
        if b[2] & 0x3F != TOWER_TYPE:
            continue
        if add_bytes(b[:TOWER_BYTES - 1]) & 0xFF != b[TOWER_BYTES - 1] or parity_bytes(b[2:TOWER_BYTES - 1]):
            continue
        channel = CHANNELS[(b[0] & 0xC0) >> 6]
        if channel == "E":
            continue
        humidity = b[3] & 0x7F
        temperature = (((b[4] & 0x7F) << 7 | (b[5] & 0x7F)) - 1000) * 0.1
        if (humidity > 100 and humidity != 127) or not -40.0 <= temperature <= 70.0:
            continue
        fields: dict[str, object] = {"channel": channel, "battery_ok": int(bool(b[2] & 0x40)),
                                     "temperature_C": round(temperature, 1)}
        if humidity != 127:
            fields["humidity"] = humidity
        readings.append(Reading("Acurite-Tower", str((b[0] & 0x3F) << 8 | b[1]), channel, fields,
                                b[:TOWER_BYTES], row.start_s, "Checksum"))
    return readings


TOWER = Protocol("Acurite 592TXR", WEATHER, OOK, Pwm(220e-6, 408e-6, 500e-6, tolerance=0.25), read_tower,
                 "rtl_433's src/devices/acurite.c, commit 9abb1f4")

PROTOCOLS = (TOWER,)
