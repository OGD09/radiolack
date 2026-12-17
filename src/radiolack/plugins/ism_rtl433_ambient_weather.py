"""Ambient Weather's F007TH and F012TH thermo-hygrometers, also TFA
30.3208.02, SwitchDoc Labs' F016TH and Suomen Lämpömittari 7411, a
weather family's protocol ported to Python and the shared chain from
rtl_433's src/devices/ambient_weather.c, at rtl_433's commit
9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its release
25.12), no public description of the protocol being known
(docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433 is
ported, never run; the tests check this port against the test modulator
written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    Ambient Weather F007TH Thermo-Hygrometer.

    contributed by David Ediger
    discovered by Ron C. Lewis

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: Manchester at about 1 kbit/s,
half-bits of 500 us, a rising edge a 0, three frames without a gap, each
after the preamble 0x145 (12 bits), which reads 0xFD45 the other way
round. Six bytes from the preamble's last nibble: an unknown nibble and
the model, 5; an 8-bit ID, drawn at each start; the low battery, the
channel, 0 to 7 for channels 1 to 8, and the temperature, 12 bits in
tenths of a degree Fahrenheit plus 40 F; the humidity; and an LFSR
digest of 8 bits (generator 0x98, key 0x3E) of the five bytes before it,
XORed with 0x64. A humidity above 100 % and a temperature outside -40 to
344 F are refused. One leniency, the checks all made: the port tries
each place where the preamble is found, where the file, after a frame
that fails, searches again 16 bits further (15 for the preamble the
other way round), so that a preamble found within them is not tried.
"""

from __future__ import annotations

from .ism_rtl433_bits import lfsr_digest8
from .ism_weather import WEATHER
from .pulses import OOK, Manchester, Protocol, Reading, Row, find_pattern

PREAMBLE = (0, 0, 0, 0, 0, 0, 0, 1, 0, 1, 0, 0)            # 0x01 0x4, 12 bits
PREAMBLE_INVERTED = (1, 1, 1, 1, 1, 1, 0, 1, 0, 1, 0, 0)   # 0xFD 0x4
FRAME_BITS = 48


def _decode(row: Row, start: int) -> Reading | None:
    b = row.bytes(start, FRAME_BITS)
    if lfsr_digest8(b[:5], 0x98, 0x3E) ^ 0x64 != b[5]:
        return None
    humidity = b[4]
    temperature_f = (((b[2] & 0x0F) << 8 | b[3]) - 400) * 0.1
    if humidity > 100 or not -40.0 <= temperature_f < 344.0:
        return None
    channel = ((b[2] & 0x70) >> 4) + 1
    fields = {"channel": channel, "battery_ok": int(not b[2] & 0x80), "temperature_F": round(temperature_f, 1),
              "humidity": humidity}
    return Reading("Ambientweather-F007TH", str(b[1]), channel, fields, b, row.start_s)


def read_f007th(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        for pattern in (PREAMBLE, PREAMBLE_INVERTED):
            starts = [start + 8 for start in find_pattern(row.bits, pattern)
                      if start + 8 + FRAME_BITS <= len(row)]
            found = next((reading for start in starts if (reading := _decode(row, start)) is not None), None)
            if found is not None:
                readings.append(found)
                break
    return readings


F007TH = Protocol("Ambient Weather F007TH", WEATHER, OOK, Manchester(500e-6), read_f007th,
                  "rtl_433's src/devices/ambient_weather.c, commit 9abb1f4")

PROTOCOLS = (F007TH,)
