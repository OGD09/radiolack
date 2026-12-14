"""LaCrosse's TX141TH-Bv2 temperature and humidity sensors, also TFA
30.3221.02 and 30.3249.02, a weather family's protocol ported to Python
and the shared chain from rtl_433's src/devices/lacrosse_tx141x.c, at
rtl_433's commit 9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13,
after its release 25.12), no public description of the protocol being
known (docs/design/plugins.md, ISM's decisions, Mixed sources): its
TX141TH-Bv2 alone, the file's other sensors left out. rtl_433 is ported,
never run; the tests check this port against the test modulator written
apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    LaCrosse TX141-Bv2, TX141TH-Bv2, TX141-Bv3, TX145wsdth sensor.

    Changes done by Andrew Rivett <veggiefrog@gmail.com>. Copyright is
    retained by Robert Fraczkiewicz.

    Copyright (C) 2017 Robert Fraczkiewicz <aromring@gmail.com>

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: 40 bits by pulse width, a period
of 625 us, 417 us high for a 1 and 208 us for a 0, each row after four
pulses of 833 us, twelve rows one after another. Five bytes: an 8-bit
ID, drawn at each start; the low battery, a test button and the channel,
0 to 2, given as it comes; the temperature, 12 bits in tenths of a
degree plus 50 C; the humidity; and an LFSR digest of 8 bits, reflected
(generator 0x31, key 0xF4), of the four bytes before it. A row is kept
when its digest is right, an ID of 0, a humidity of 0 or above 100 % and
a temperature outside -40 to 140 C refused.
"""

from __future__ import annotations

from .ism_rtl433_bits import lfsr_digest8_reflect
from .ism_weather import WEATHER
from .pulses import OOK, Protocol, Pwm, Reading, Row

TX141TH_LENGTHS = (40, 41)


def read_tx141th(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        if len(row) not in TX141TH_LENGTHS:
            continue
        b = row.bytes(0, 40)
        if lfsr_digest8_reflect(b[:4], 0x31, 0xF4) != b[4]:
            continue
        channel = (b[1] & 0x30) >> 4
        temperature = (((b[1] & 0x0F) << 8 | b[2]) - 500) * 0.1
        humidity = b[3]
        if b[0] == 0 or humidity == 0 or humidity > 100 or not -40.0 <= temperature <= 140.0:
            continue
        fields = {"channel": channel, "battery_ok": int(not b[1] >> 7), "temperature_C": round(temperature, 1),
                  "humidity": humidity}
        if b[1] & 0x40:
            fields["test"] = 1
        readings.append(Reading("LaCrosse-TX141THBv2", f"{b[0]:02x}", channel, fields, b, row.start_s))
    return readings


TX141TH = Protocol("LaCrosse TX141TH-Bv2", WEATHER, OOK, Pwm(208e-6, 417e-6, 625e-6, tolerance=0.3),
                   read_tx141th, "rtl_433's src/devices/lacrosse_tx141x.c, commit 9abb1f4")

PROTOCOLS = (TX141TH,)
