"""The weather stations' and probes' protocols written for Radiolack from a
public description (docs/design/plugins.md, ISM sensors, The families),
each a ``pulses.Protocol``.

Oregon Scientific's version 3.0 (``OREGON_V3``), from "Oregon Scientific
RF Protocol Description (Versions 1.0, 2.1, 3.0)", June 2011, published
with the wmrx00 project (wmrx00.sourceforge.net): on-off keying at
433.92 MHz, Manchester at 1024 bits a second, each bit the RF state
before the transition in its middle (on for 1), the pulses about 138 us
shorter than their halves; a preamble of 24 ones, the sync nibble 0101 in
the order of transmission, then nibbles sent least significant bit
first: the sensor's ID (4 nibbles, in the order sent), its channel
(1 nibble), its rolling code (2), its flags (0x4 for a low battery), its
data in BCD least significant digit first, the 8-bit sum of the nibbles
before it, and a post-amble of two nibbles. The temperature and humidity
sensor THGR810, ID F824 in the order sent, or F8B4, which the
description also names THGR810: the temperature in nibbles 10 to 8 in
tenths of a degree, its sign in nibble 11, the humidity in nibbles 13
and 12, 17 nibbles with the checksum.

Three facts from rtl_433's src/devices/oregon_scientific.c, at its commit
9abb1f4334faba1e779d576e0552564a4490edee, as the description leaves
them open, its code not taken. The channel: the description says that
some sensors code it as 1 << (channel - 1), channels 1 to 3 coming as
1, 2 and 4, a coding that a nibble holds for four channels at most, and
rtl_433's file says as much of the THGR810's channels 1 to 3, yet gives
the nibble as it comes for this sensor; so does Radiolack, refusing
none, so that the two show the same channel: a sensor that sends its
channel 3 as 4 shows as channel 4 in both, and one that sends each
channel's number, 1 to 10 for instance, shows its own.
The ID: rtl_433 reads as a THGR810 every ID whose nibbles 0, 2 and 3
are F, 2 and 4, whatever its second nibble, as rebranded sensors send
F024, F224 and FA24, and F8B4, which it calls unconfirmed; so does
Radiolack. rtl_433 also gives the second nibble's lowest bit as a
button, which Radiolack leaves out.
The temperature: the description says that nibble 11 is not zero for
negative values, 8 in its example; rtl_433 reads the sign in its bit 3
alone, its other bits as hundreds of degrees, which a thermometer of
another model sends, then refuses a THGR810 below -50 or above 70
degrees Celsius, so that any of those bits refuses the frame; so does
Radiolack.
"""

from __future__ import annotations

import numpy as np

from .pulses import OOK, Manchester, Protocol, Reading, Row, find_pattern

WEATHER = "weather"
OREGON_HALF_S = 1 / 1024 / 2
OREGON_TRIM_S = 138e-6
OREGON_SYNC = (1,) * 16 + (0, 1, 0, 1)      # the preamble's last 16 bits and the sync nibble
THGR810_NIBBLES = 17                        # with the checksum, before the post-amble
THGR810_RANGE_C = (-50.0, 70.0)


def is_thgr810(values: list[int]) -> bool:
    """Whether the ID's nibbles, in the order sent, are a THGR810's:
    F?24, any second nibble, or F8B4, as rtl_433 reads them."""
    return (values[0], values[2], values[3]) == (0xF, 0x2, 0x4) or tuple(values[:4]) == (0xF, 0x8, 0xB, 0x4)


def nibbles(bits: np.ndarray) -> list[int]:
    """Nibbles of bits sent least significant first."""
    count = len(bits) // 4
    return [int(bits[4 * index] | bits[4 * index + 1] << 1 | bits[4 * index + 2] << 2 | bits[4 * index + 3] << 3)
            for index in range(count)]


def read_oregon_v3(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        for start in find_pattern(row.bits, OREGON_SYNC):
            body = row.bits[start + len(OREGON_SYNC):]
            values = nibbles(body[:4 * THGR810_NIBBLES])
            if len(values) < THGR810_NIBBLES or not is_thgr810(values):
                continue
            reading = _thgr810(values, row.start_s)
            if reading is not None:
                readings.append(reading)
    return readings


def _thgr810(values: list[int], start_s: float) -> Reading | None:
    if sum(values[:15]) & 0xFF != values[15] | values[16] << 4:
        return None
    digits = values[8:11] + values[12:14]
    if any(digit > 9 for digit in digits):
        return None
    temperature = (values[11] & 0x7) * 100 + (values[10] * 100 + values[9] * 10 + values[8]) / 10
    if values[11] & 0x8:
        temperature = -temperature
    if not THGR810_RANGE_C[0] <= temperature <= THGR810_RANGE_C[1]:
        return None
    humidity = values[13] * 10 + values[12]
    rolling = values[6] << 4 | values[5]
    channel = values[4]
    return Reading("Oregon-THGR810", f"{rolling:02x}", channel,
                   {"channel": channel, "battery_ok": int(not values[7] & 0x4),
                    "temperature_C": temperature, "humidity": humidity},
                   bytes(values[:THGR810_NIBBLES]), start_s, "Sum")


OREGON_V3 = Protocol("Oregon Scientific v3 THGR810", WEATHER, OOK,
                     Manchester(OREGON_HALF_S, trim_s=OREGON_TRIM_S), read_oregon_v3,
                     "Oregon Scientific RF Protocol Description, June 2011")

PROTOCOLS = (OREGON_V3,)
