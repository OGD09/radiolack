"""Nexus's temperature and humidity sensors, a weather family's protocol
ported to Python and the shared chain from rtl_433's src/devices/nexus.c,
at rtl_433's commit 9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13,
after its release 25.12), no public description of the protocol being
known (docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433
is ported, never run; the tests check this port against the test
modulator written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it, without a copyright holder
named (packaging/copyright repeats it):

    Nexus temperature and optional humidity sensor protocol.

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: 36 bits sent 12 times, by pulse
position, a pulse of about 500 us followed by a gap of about 1000 us for
a 0 or 2000 us for a 1, a gap of about 4000 us between the rows. Nine
nibbles: an 8-bit ID, drawn again at each change of the battery; four
flags, the battery (1 good), a test mode and the channel (0 to 2 for
channels 1 to 3); the temperature, 12 bits signed in tenths of a degree;
a constant nibble 1111; the humidity, 8 bits, 0 for a sensor without.
No check: a row is kept when it repeats identically three times within
the transmission, its constant nibble right and its channel one of
three; a row whose last byte is the CRC-8 of the Rubicson family's
identical layout (polynomial 0x31, initial value 0x6C) is left to that
family, and a humidity above 100 % refused. The file's other decoder,
the Nexus sauna sensor's (``nexus_sauna_decode``, "Nexus-Sauna"), is not
ported: its frames, whose channel bits are both set, are refused by the
channel's check above, as rtl_433's Nexus decoder refuses them.
"""

from __future__ import annotations

from .ism_weather import WEATHER
from .pulses import OOK, Ppm, Protocol, Reading, Row, crc8, repeated

NEXUS_BITS = 36
NEXUS_REPEATS = 3


def read_nexus(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in repeated(rows, NEXUS_BITS, NEXUS_REPEATS, NEXUS_BITS + 1):
        b = row.bytes(0, NEXUS_BITS)
        if b[3] & 0xF0 != 0xF0:
            continue
        if (b[0] == 0 and b[2] == 0 and b[3] == 0) or (b[0] == 0xFF and b[2] == 0xFF and b[3] == 0xFF):
            continue
        if b[1] & 0x30 == 0x30:
            continue
        rubicson = bytes((b[0], b[1], b[2], b[3] & 0xF0, (b[3] & 0x0F) << 4 | b[4] >> 4))
        if crc8(rubicson, 0x31, 0x6C) == 0:
            continue
        raw = (b[1] << 12 | b[2] << 4) & 0xFFFF
        if raw & 0x8000:
            raw -= 0x10000
        temperature = (raw >> 4) * 0.1
        humidity = (b[3] & 0x0F) << 4 | b[4] >> 4
        if humidity > 100:
            continue
        channel = ((b[1] & 0x30) >> 4) + 1
        fields = {"channel": channel, "battery_ok": int(bool(b[1] & 0x80)),
                  "temperature_C": round(temperature, 1)}
        if humidity:
            fields["humidity"] = humidity
        if b[1] & 0x40:
            fields["test"] = 1
        readings.append(Reading("Nexus-TH" if humidity else "Nexus-T", str(b[0]), channel, fields, b, row.start_s,
                                "Repeat"))
    return readings


NEXUS = Protocol("Nexus", WEATHER, OOK, Ppm(500e-6, 1000e-6, 2000e-6, 3000e-6), read_nexus,
                 "rtl_433's src/devices/nexus.c, commit 9abb1f4")

PROTOCOLS = (NEXUS,)
