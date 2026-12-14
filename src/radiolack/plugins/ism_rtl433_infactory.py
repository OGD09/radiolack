"""inFactory's outdoor temperature and humidity sensors, also nor-tec,
DAY and FreeTec NC-3982-913, a weather family's protocol ported to
Python and the shared chain from rtl_433's src/devices/infactory.c, at
rtl_433's commit 9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13,
after its release 25.12), no public description of the protocol being
known (docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433
is ported, never run; the tests check this port against the test
modulator written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    inFactory outdoor temperature and humidity sensor.

    Copyright (C) 2017 Sirius Weiß <siriuz@gmx.net>
    Copyright (C) 2017 Christian W. Zuckschwerdt <zany@triq.net>
    Copyright (C) 2020 Hagen Patzke <hpatzke@gmx.net>

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: 40 bits sent six times by pulse
position, a pulse of about 500 us followed by a gap of about 2000 us for
a 0 or 4000 us for a 1, after a preamble of four pulses of 1000 us and a
gap of 8000 us. The bits: an 8-bit ID, drawn again at each change of the
battery; a CRC-4 (CCITT's, polynomial 0x3) computed with the channel's
nibble in its place, the last nibble XORed after it; the button and
the low battery; the temperature, 12 bits in tenths of a degree
Fahrenheit plus 90 F; the humidity in BCD, A0 for 100 %; the channel,
1 to 3, in the last two bits. Some rows carry one or two bits more.
"""

from __future__ import annotations

from .ism_rtl433_bits import crc4
from .ism_weather import WEATHER
from .pulses import OOK, Ppm, Protocol, Reading, Row

INFACTORY_LENGTHS = (40, 41, 42)


def crc_ok(b: bytes) -> bool:
    message = bytearray(b[:5])
    sent = message[1] >> 4
    # The channel's bits stand in the CRC's place while it is computed.
    message[1] = (message[1] & 0x0F) | (message[4] & 0x0F) << 4
    return crc4(bytes(message[:4]), 0x13, 0) ^ (message[4] >> 4) == sent


def read_infactory(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        if len(row) not in INFACTORY_LENGTHS:
            continue
        b = row.bytes(0, 40)
        channel = b[4] & 0x03
        if not channel or not crc_ok(b):
            continue
        temperature_f = ((b[2] << 4 | b[3] >> 4) - 900) * 0.1
        high, low = b[3] & 0x0F, b[4] >> 4
        humidity = high * 10 + low
        if low > 9 or not 10 <= humidity <= 100 or not -40.0 <= temperature_f <= 158.0:
            continue
        fields = {"channel": channel, "battery_ok": int(not b[1] >> 2 & 1), "temperature_F": round(temperature_f, 1),
                  "humidity": humidity}
        if b[1] >> 3 & 1:
            fields["test"] = 1          # rtl_433's button: a transmission forced by a press, as others' test
        readings.append(Reading("inFactory-TH", str(b[0]), channel, fields, b, row.start_s))
    return readings


INFACTORY = Protocol("inFactory", WEATHER, OOK, Ppm(500e-6, 2000e-6, 4000e-6, 5000e-6), read_infactory,
                     "rtl_433's src/devices/infactory.c, commit 9abb1f4")

PROTOCOLS = (INFACTORY,)
