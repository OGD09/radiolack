"""Fine Offset Electronics' WH2 temperature and humidity sensors and the
sensors that share their frame, WH2A, WH5, Telldus's and TFA 30.3225.10,
also Agimex Rosenborg 66796, ClimeMET CM9088 and TFA 30.3157, a weather
family's protocol ported to Python and the shared chain from rtl_433's
src/devices/fineoffset.c, at rtl_433's commit
9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its release
25.12), no public description of the protocol being known
(docs/design/plugins.md, ISM's decisions, Mixed sources): its WH2
decoder alone, the file's other sensors left out. rtl_433 is ported,
never run; the tests check this port against the test modulator written
apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    Fine Offset Electronics sensor protocol.

    Copyright (C) 2017 Tommy Vestermark
    Enhanced (C) 2019 Christian W. Zuckschwerdt <zany@triq.net>
    Added WH51 Soil Moisture Sensor (C) 2019 Marco Di Leo

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: 48 bits by pulse width, a short
pulse of about 500 us for a 1 and a long one of about 1500 us for a 0,
a fixed gap of about 1000 us, sent twice. Six bytes: the preamble 0xFF;
the type, 4, and an 8-bit ID, drawn at each start; the temperature, 12
bits in tenths of a degree, its sign apart (signed magnitude); the
humidity; a CRC-8 (polynomial 0x31) of the four bytes before it. WH2A's
and TFA 30.3225.10's rows are 55 bits after a preamble of 7 ones, with
a sum of the five bytes after the CRC, WH5's 47 bits, Telldus's 49 bits
after 9 ones; WH5's and TFA 30.3225.10's temperatures are unsigned with
40 C added, TFA 30.3225.10's top bit its low battery and its humidity
byte 0xFF.
"""

from __future__ import annotations

from .ism_weather import WEATHER
from .pulses import OOK, Protocol, Pwm, Reading, Row, add_bytes, crc8

WH2, WH2A, WH5, TELLDUS, TFA_303225 = "Fineoffset-WH2", "Fineoffset-WH2A", "Fineoffset-WH5", \
    "Fineoffset-TelldusProove", "TFA-303225"


def _layout(row: Row) -> tuple[str, bytes] | None:
    """The model that a row's length and preamble name, and its bytes
    after the preamble."""
    b = row.bytes()
    if len(row) == 48 and b[0] == 0xFF:
        return WH2, row.bytes(8, 40)
    if len(row) == 55 and b[0] == 0xFE:
        data = row.bytes(7, 48)
        return (TFA_303225 if data[3] == 0xFF else WH2A), data
    if len(row) == 47 and b[0] == 0xFE:
        return WH5, row.bytes(7, 40)
    if len(row) == 49 and b[0] == 0xFF and b[1] & 0x80:
        return TELLDUS, row.bytes(9, 40)
    return None


def read_wh2(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        layout = _layout(row)
        if layout is None:
            continue
        model, b = layout
        if b[4] != crc8(b[:4], 0x31, 0):
            continue
        if model == TFA_303225 and add_bytes(b[:5]) & 0xFF != b[5]:
            continue
        if b[0] >> 4 != 4:
            continue
        identifier = (b[0] & 0x0F) << 4 | b[1] >> 4
        raw = (b[1] & 0x0F) << 8 | b[2]
        fields: dict[str, object] = {}
        if model == TFA_303225:
            fields["battery_ok"] = int(not raw & 0x800)
            raw = (raw & 0x7FF) - 400
        elif model == WH5:
            raw -= 400
        elif raw & 0x800:
            raw = -(raw & 0x7FF)
        temperature = raw * 0.1
        if model == WH5 and not -40.0 <= temperature <= 60.0:
            continue
        fields["temperature_C"] = round(temperature, 1)
        if b[3] != 0xFF:
            fields["humidity"] = b[3]
        readings.append(Reading(model, str(identifier), None, fields, b, row.start_s))
    return readings


FINEOFFSET_WH2 = Protocol("Fine Offset WH2", WEATHER, OOK, Pwm(500e-6, 1500e-6, 1200e-6, long_is_one=False),
                          read_wh2, "rtl_433's src/devices/fineoffset.c, commit 9abb1f4")

PROTOCOLS = (FINEOFFSET_WH2,)
