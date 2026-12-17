"""Bresser's weather centres' outdoor sensors, the 5-in-1 and the 6-in-1,
also the new 5-in-1, the 7-in-1's indoor sensor, Froggit WH6000, Ventus
C8488A, SENCOR SWS 9898, Bresser's 3-in-1 wind gauge, soil, pool and
seven-channel thermo-hygro sensors and Ambient Weather TX-3110B, weather
family's protocols ported to Python and the shared chain from rtl_433's
src/devices/bresser_5in1.c and src/devices/bresser_6in1.c, at rtl_433's
commit 9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its
release 25.12), no public description of the protocols being known
(docs/design/plugins.md, ISM's decisions, Mixed sources). rtl_433 is
ported, never run; the tests check this port against the test modulator
written apart, never against rtl_433's data.

The files' notices, kept as rtl_433 gives them (packaging/copyright
repeats them):

    Decoder for Bresser Weather Center 5-in-1.

    Copyright (C) 2018 Daniel Krueger
    Copyright (C) 2019 Christian W. Zuckschwerdt <zany@triq.net>

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

    Decoder for Bresser Weather Center 6-in-1.

    Copyright (C) 2019 Christian W. Zuckschwerdt <zany@triq.net>

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

The protocols, as the files describe them: FSK at 868.3 MHz, NRZ, bits of
124 us, after the preamble 0xAA and the sync word 0x2DD4. The 5-in-1's
26 bytes, of which 203 bits are sent: 13 bytes that are the 13 after them inverted, then a count of
set bits, the station's ID, a sensor type (0x39 to 0x3B for the
Professional Rain Gauge, whose rain counts 2.5 times as much), the gust
in tenths of m/s, binary, its top nibble out of order, the wind's
direction in 16 steps, the mean wind in BCD tenths of m/s, the
temperature in BCD tenths of a degree, its sign apart, the humidity in
BCD, the rain in BCD tenths of a millimetre and the low battery. The
6-in-1's 18 bytes: an LFSR digest of 16 bits (generator 0x8810, key
0x5412) of the 15 bytes after it, a 32-bit ID, the sensor type, a
startup bit and the channel, the gust and the mean wind inverted, in
BCD tenths of m/s, the direction in BCD degrees, then either the
temperature in BCD tenths of a degree, its sign, the battery and the
humidity in BCD (moisture's index from 1 to 16 for the soil sensor), or
the rain in inverted BCD tenths of a millimetre, a flag telling which;
an inverted BCD UV index, and a byte that makes the sum of the 16 bytes
from the ID 0xFF. The files say nothing of which tone stands for a 1:
both are tried. A row is read as the files read theirs, 248 to 440 bits
long for the 5-in-1 and 160 to 440 for the 6-in-1, each row of the
chain's slicer, where the files read a transmission of one row alone.
One change from rtl_433: where the 6-in-1's flag says that the bytes
hold the rain, they give no temperature, humidity or moisture, which
rtl_433 reads from them whenever they look like BCD. The 6-in-1's
``sensor_type``, ``startup`` and ``flags``, the sensor type, the startup
bit and the last byte's low nibble, are left out.
"""

from __future__ import annotations

from .ism_rtl433_bits import lfsr_digest16
from .ism_weather import WEATHER
from .pulses import FSK, Nrz, Protocol, Reading, Row, add_bytes, find_pattern

BIT_S = 124e-6
SYNC_5IN1 = tuple(int(bit) for byte in (0xAA, 0xAA, 0xAA, 0x2D, 0xD4) for bit in f"{byte:08b}")
SYNC_6IN1 = tuple(int(bit) for byte in (0xAA, 0xAA, 0x2D, 0xD4) for bit in f"{byte:08b}")
BYTES_5IN1 = 26
LEAST_BITS_5IN1 = 201       # its frame is 203 bits long: rtl_433 takes those that fill 26 bytes but 7 bits
ROW_BITS_5IN1 = range(248, 441)
BYTES_6IN1 = 18
ROW_BITS_6IN1 = range(160, 441)
RAIN_GAUGE_TYPES = range(0x39, 0x3C)
MOISTURE = (0, 7, 13, 20, 27, 33, 40, 47, 53, 60, 67, 73, 80, 87, 93, 99)   # the soil sensor's index, 1 to 16


def _frames(row: Row, sync: tuple[int, ...], count: int, least_bits: int):
    """Each polarity's ``count`` bytes after its first sync word, when
    ``least_bits`` follow it at least, the missing bits zeros."""
    for each in (row, Row(1 - row.bits, row.start_s)):
        found = find_pattern(each.bits, sync)
        if found and found[0] + len(sync) + least_bits <= len(each):
            yield each.bytes(found[0] + len(sync), count * 8).ljust(count, b"\0")


def _bcd(*nibbles: int) -> int:
    value = 0
    for nibble in nibbles:
        value = value * 10 + nibble
    return value


def _decode_5in1(m: bytes, start_s: float) -> Reading | None:
    if any(m[index] ^ m[index + 13] != 0xFF for index in range(13)):
        return None
    temperature = _bcd(m[21] & 0x0F, m[20] >> 4, m[20] & 0x0F) * 0.1
    if m[25] & 0x0F:
        temperature = -temperature
    rain = _bcd(m[24] >> 4, m[24] & 0x0F, m[23] >> 4, m[23] & 0x0F) * 0.1
    fields: dict[str, object] = {"battery_ok": int(not m[25] & 0x80)}
    if m[20] & 0x0F <= 9:
        fields["temperature_C"] = round(temperature, 1)
    if m[15] & 0x7F in RAIN_GAUGE_TYPES:
        fields["rain_mm"] = round(rain * 2.5, 1)
        return Reading("Bresser-ProRainGauge", str(m[14]), None, fields, m, start_s, "Inverted copy")
    if m[22] & 0x0F <= 9:
        fields["humidity"] = _bcd(m[22] >> 4, m[22] & 0x0F)
    fields["wind_max_m_s"] = round(((m[17] & 0x0F) << 8 | m[16]) * 0.1, 1)
    fields["wind_avg_m_s"] = round(_bcd(m[19] & 0x0F, m[18] >> 4, m[18] & 0x0F) * 0.1, 1)
    fields["wind_dir_deg"] = (m[17] >> 4) * 22.5
    fields["rain_mm"] = round(rain, 1)
    return Reading("Bresser-5in1", str(m[14]), None, fields, m, start_s, "Inverted copy")


def read_5in1(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        if len(row) not in ROW_BITS_5IN1:
            continue
        for m in _frames(row, SYNC_5IN1, BYTES_5IN1, LEAST_BITS_5IN1):
            if (reading := _decode_5in1(m, row.start_s)) is not None:
                readings.append(reading)
                break
    return readings


def _decode_6in1(m: bytes, start_s: float) -> Reading | None:
    if lfsr_digest16(m[2:17], 0x8810, 0x5412) != (m[0] << 8 | m[1]) or add_bytes(m[2:18]) & 0xFF != 0xFF:
        return None
    sensor_type, channel = m[6] >> 4, m[6] & 0x07
    rain_shown = m[16] & 1
    fields: dict[str, object] = {"channel": channel}
    if not rain_shown:
        fields["battery_ok"] = m[13] >> 1 & 1
    temperature_ok = m[12] <= 0x99 and m[13] & 0xF0 <= 0x90
    raw = _bcd(m[12] >> 4, m[12] & 0x0F, m[13] >> 4)
    temperature = (raw - 1000) * 0.1 if m[13] >> 3 & 1 else raw * 0.1
    if temperature < -50.0:     # the 3-in-1 wind gauge's
        temperature = -raw * 0.1
    humidity = _bcd(m[14] >> 4, m[14] & 0x0F)
    moisture = MOISTURE[humidity - 1] if sensor_type == 4 and temperature_ok and 1 <= humidity <= 16 else None
    if temperature_ok and not rain_shown:
        fields["temperature_C"] = round(temperature, 1)
        if moisture is None:
            fields["humidity"] = humidity
    if moisture is not None and not rain_shown:
        fields["moisture"] = moisture
    gust, both, mean = m[7] ^ 0xFF, m[8] ^ 0xFF, m[9] ^ 0xFF
    if gust <= 0x99 and both <= 0x99 and mean <= 0x99 and sensor_type not in (2, 4):
        fields["wind_max_m_s"] = round(_bcd(gust >> 4, gust & 0x0F, both >> 4) * 0.1, 1)
        fields["wind_avg_m_s"] = round(_bcd(mean >> 4, mean & 0x0F, both & 0x0F) * 0.1, 1)
        fields["wind_dir_deg"] = _bcd(m[10] >> 4, m[10] & 0x0F, m[11] >> 4)
    if rain_shown:
        r = (m[12] ^ 0xFF, m[13] ^ 0xFF, m[14] ^ 0xFF)
        fields["rain_mm"] = round(_bcd(r[0] >> 4, r[0] & 0x0F, r[1] >> 4, r[1] & 0x0F, r[2] >> 4, r[2] & 0x0F) * 0.1, 1)
    uv_high, uv_low = m[15] ^ 0xFF, m[16] ^ 0xFF
    if m[16] & 0x0F == 0 and uv_high <= 0x99 and uv_low & 0xF0 <= 0x90 and sensor_type not in (2, 4):
        fields["uvi"] = round(_bcd(uv_high >> 4, uv_high & 0x0F, uv_low >> 4) * 0.1, 1)
    identifier = f"{m[2] << 24 | m[3] << 16 | m[4] << 8 | m[5]:08x}"
    return Reading("Bresser-6in1", identifier, channel, fields, m, start_s)


def read_6in1(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        if len(row) not in ROW_BITS_6IN1:
            continue
        for m in _frames(row, SYNC_6IN1, BYTES_6IN1, BYTES_6IN1 * 8):
            if (reading := _decode_6in1(m, row.start_s)) is not None:
                readings.append(reading)
                break
    return readings


# Runs up to rtl_433's reset_limit, 25 ms, as whole bytes of 0x00 and 0xFF come.
SLICER = Nrz(BIT_S, longest=201)
BRESSER_5IN1 = Protocol("Bresser 5-in-1", WEATHER, FSK, SLICER, read_5in1,
                        "rtl_433's src/devices/bresser_5in1.c, commit 9abb1f4")
BRESSER_6IN1 = Protocol("Bresser 6-in-1", WEATHER, FSK, SLICER, read_6in1,
                        "rtl_433's src/devices/bresser_6in1.c, commit 9abb1f4")

PROTOCOLS = (BRESSER_5IN1, BRESSER_6IN1)
