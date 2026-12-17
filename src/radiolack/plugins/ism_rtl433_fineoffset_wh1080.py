"""Fine Offset Electronics' WH1080 and WH3080 weather stations' outdoor
sensors, also Watson W-8681, Digitech XC0348, PCE-FWS 20, Elecsa
AstroTouch 6975 and Froggit WH1080, a weather family's protocols ported
to Python and the shared chain from rtl_433's
src/devices/fineoffset_wh1080.c, at rtl_433's commit
9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its release
25.12), no public description of the protocol being known
(docs/design/plugins.md, ISM's decisions, Mixed sources): their weather
message alone, sent by on-off keying or by FSK, the time and the
WH3080's UV and light messages left out. rtl_433 is ported, never run;
the tests check this port against the test modulator written apart,
never against rtl_433's data.

The file's notice, kept as rtl_433 gives it, without a copyright holder
named (packaging/copyright repeats it):

    Fine Offset WH1080/WH3080 Weather Station.

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocol, as the file describes it: at 433, 868.3 or 915 MHz, every
48 s, either by pulse width (a short pulse of about 544 us for a 1, a
long one of about 1524 us for a 0, a fixed gap of about 1036 us, 88
bits, or 87 for a newer sensor's preamble of 7 ones) or by FSK, NRZ,
bits of 58 us, after 0xAA and the sync word 0x2DD4. Eleven bytes: the
preamble 0xFF; the message type, 0xA for the weather, and an 8-bit ID;
the temperature, 10 bits in tenths of a degree plus 40 C by on-off
keying, 12 bits in signed magnitude by FSK; the humidity; the mean wind
and the gust in steps of 0.34 m/s; the rain, 12 bits in steps of
0.3 mm; the low battery and the wind's direction in 16 steps; and a
CRC-8 (polynomial 0x31) that makes the eleven bytes' CRC, from 0xFF, 0.
The file says nothing of which tone stands for a 1 in FSK: both are
tried. One leniency in FSK, the checks all made: the port needs the 80
bits up to the CRC after the sync word, where the file needs 88, eight
more that it never reads, as the slicer may lose the last bits before
the carrier stops.
"""

from __future__ import annotations

import numpy as np

from .ism_weather import WEATHER
from .pulses import FSK, OOK, Nrz, Protocol, Pwm, Reading, Row, crc8, find_pattern

WEATHER_TYPE = 0x0A
DIRECTIONS_DEG = (0, 23, 45, 68, 90, 113, 135, 158, 180, 203, 225, 248, 270, 293, 315, 338)
FSK_SYNC = tuple(int(bit) for byte in (0xAA, 0x2D, 0xD4) for bit in f"{byte:08b}")
MODEL = "Fineoffset-WHx080"


def _decode(b: bytes, fsk: bool, start_s: float) -> Reading | None:
    if b[0] != 0xFF or crc8(b, 0x31, 0xFF) or b[1] >> 4 != WEATHER_TYPE:
        return None
    if fsk:
        raw = (b[2] & 0x0F) << 8 | b[3]
        temperature = -(raw & 0x7FF) * 0.1 if raw & 0x800 else raw * 0.1
    else:
        temperature = (((b[2] & 0x03) << 8 | b[3]) - 400) * 0.1
    fields = {"battery_ok": int(b[9] >> 4 != 1), "temperature_C": round(temperature, 1), "humidity": b[4],
              "wind_dir_deg": DIRECTIONS_DEG[b[9] & 0x0F],
              "wind_avg_km_h": round(b[5] * 0.34 * 3.6, 2), "wind_max_km_h": round(b[6] * 0.34 * 3.6, 2),
              "rain_mm": round(((b[7] & 0x0F) << 8 | b[8]) * 0.3, 1)}
    return Reading(MODEL, str((b[1] << 4 & 0xF0) | b[2] >> 4), None, fields, b, start_s)


def read_ook(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        if len(row) == 87:          # a preamble of 7 ones: the eighth put back
            bits = np.concatenate(([1], row.bits)).astype(np.uint8)
        elif 88 <= len(row) < 100:
            bits = row.bits
        else:
            continue
        reading = _decode(Row(bits, row.start_s).bytes(0, 88), False, row.start_s)
        if reading is not None:
            readings.append(reading)
    return readings


def read_fsk(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        for each in (row, Row(1 - row.bits, row.start_s)):
            found = find_pattern(each.bits, FSK_SYNC)
            if not found or found[0] + len(FSK_SYNC) + 80 > len(each):
                continue
            reading = _decode(b"\xff" + each.bytes(found[0] + len(FSK_SYNC), 80), True, row.start_s)
            if reading is not None:
                readings.append(reading)
                break
    return readings


SOURCE = "rtl_433's src/devices/fineoffset_wh1080.c, commit 9abb1f4"
WH1080 = Protocol("Fine Offset WH1080", WEATHER, OOK, Pwm(544e-6, 1524e-6, 2800e-6, long_is_one=False), read_ook,
                  SOURCE)
# Runs up to rtl_433's reset_limit, 5.8 ms, as whole bytes of 0x00 and 0xFF come.
WH1080_FSK = Protocol("Fine Offset WH1080 (FSK)", WEATHER, FSK, Nrz(58e-6, longest=100), read_fsk, SOURCE)

PROTOCOLS = (WH1080, WH1080_FSK)
