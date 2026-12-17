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
(generator 0x31, key 0xF4), of the four bytes before it.

One row is read from a transmission, chosen by the file's rule, as a
row whose digest passes with four bits wrong would otherwise show a
sensor that does not exist: the first row of 32 bits at least that
repeats identically, its length included, 5 times when the transmission
holds more than 5 rows, 3 times otherwise; else the first of 64 bits at
least that repeats twice, the file's TX141W, not ported; else, in a
transmission of 4 rows at most, the first of 40 or 41 bits whose digest
is right. A row of 41 bits in a transmission of more than 12 rows is
refused, as the file refuses it to tell a GT-WT03 apart, and a row of
another length is the file's other sensors', refused. The rows are
those that the chain's slicer gives, those shorter than 8 bits left out,
where rtl_433 counts every row of its bit buffer. The row is then kept
when its digest is right, an ID of 0, a humidity of 0 or above 100 % and
a temperature outside -40 to 140 C refused.
"""

from __future__ import annotations

from .ism_rtl433_bits import lfsr_digest8_reflect
from .ism_weather import WEATHER
from .pulses import OOK, Protocol, Pwm, Reading, Row

TX141TH_LENGTHS = (40, 41)
MANY_ROWS = 5           # beyond this many rows, a row must repeat MANY_REPEATS times, else FEW_REPEATS times
MANY_REPEATS = 5
FEW_REPEATS = 3
SHORTEST_REPEATED = 32
LONG_ROW = 64           # the TX141W's rows, which need two repeats alone
LONG_REPEATS = 2
LONE_ROWS = 4           # a transmission of this many rows at most may give a row alone, its digest right
MOST_ROWS_41 = 12       # a row of 41 bits refused in a transmission of more rows


def _first_repeated(rows: list[Row], count: int, shortest: int) -> Row | None:
    """The first row of ``shortest`` bits at least that ``count`` rows,
    itself included, repeat identically, their lengths included, as
    rtl_433's bitbuffer_find_repeated_row finds it."""
    counts: dict[bytes, int] = {}
    keys = [len(row).to_bytes(4, "big") + row.bits.tobytes() for row in rows]
    for key in keys:
        counts[key] = counts.get(key, 0) + 1
    return next((row for row, key in zip(rows, keys) if len(row) >= shortest and counts[key] >= count), None)


def _digest_right(row: Row) -> bool:
    b = row.bytes(0, 40)
    return lfsr_digest8_reflect(b[:4], 0x31, 0xF4) == b[4]


def read_tx141th(rows: list[Row]) -> list[Reading]:
    row = _first_repeated(rows, MANY_REPEATS if len(rows) > MANY_ROWS else FEW_REPEATS, SHORTEST_REPEATED)
    if row is None:
        row = _first_repeated(rows, LONG_REPEATS, LONG_ROW)
    if row is None and len(rows) <= LONE_ROWS:
        row = next((each for each in rows if len(each) in TX141TH_LENGTHS and _digest_right(each)), None)
    if row is None or len(row) not in TX141TH_LENGTHS or (len(row) == 41 and len(rows) > MOST_ROWS_41):
        return []
    b = row.bytes(0, 40)
    channel = (b[1] & 0x30) >> 4
    temperature = (((b[1] & 0x0F) << 8 | b[2]) - 500) * 0.1
    humidity = b[3]
    if b[0] == 0 or humidity == 0 or humidity > 100 or not -40.0 <= temperature <= 140.0 or not _digest_right(row):
        return []
    fields = {"channel": channel, "battery_ok": int(not b[1] >> 7), "temperature_C": round(temperature, 1),
              "humidity": humidity}
    if b[1] & 0x40:
        fields["test"] = 1
    return [Reading("LaCrosse-TX141THBv2", f"{b[0]:02x}", channel, fields, b, row.start_s)]


TX141TH = Protocol("LaCrosse TX141TH-Bv2", WEATHER, OOK, Pwm(208e-6, 417e-6, 625e-6, tolerance=0.3),
                   read_tx141th, "rtl_433's src/devices/lacrosse_tx141x.c, commit 9abb1f4")

PROTOCOLS = (TX141TH,)
