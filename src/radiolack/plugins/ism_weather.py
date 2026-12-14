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
(1 << (channel - 1)), its rolling code (2), its flags (0x4 for a low
battery), its data in BCD least significant digit first, the 8-bit sum
of the nibbles before it, and a post-amble of two nibbles. The
temperature and humidity sensor THGR810, ID F824 in the order sent:
the temperature in nibbles 10 to 8 in tenths of a degree, its sign in
nibble 11, the humidity in nibbles 13 and 12, 17 nibbles with the
checksum.
"""

from __future__ import annotations

import numpy as np

from .pulses import OOK, Manchester, Protocol, Reading, Row, find_pattern

WEATHER = "weather"
OREGON_HALF_S = 1 / 1024 / 2
OREGON_TRIM_S = 138e-6
OREGON_SYNC = (1,) * 16 + (0, 1, 0, 1)      # the preamble's last 16 bits and the sync nibble
THGR810_ID = (0xF, 0x8, 0x2, 0x4)
THGR810_NIBBLES = 17                        # with the checksum, before the post-amble
CHANNELS = {1: 1, 2: 2, 4: 3}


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
            if len(values) < THGR810_NIBBLES or tuple(values[:4]) != THGR810_ID:
                continue
            reading = _thgr810(values, row.start_s)
            if reading is not None:
                readings.append(reading)
    return readings


def _thgr810(values: list[int], start_s: float) -> Reading | None:
    if sum(values[:15]) & 0xFF != values[15] | values[16] << 4:
        return None
    digits = values[8:11] + values[12:14]
    if any(digit > 9 for digit in digits) or values[4] not in CHANNELS:
        return None
    temperature = (values[10] * 100 + values[9] * 10 + values[8]) / 10
    if values[11]:
        temperature = -temperature
    humidity = values[13] * 10 + values[12]
    rolling = values[6] << 4 | values[5]
    channel = CHANNELS[values[4]]
    return Reading("Oregon-THGR810", f"{rolling:02x}", channel,
                   {"channel": channel, "battery_ok": int(not values[7] & 0x4),
                    "temperature_C": temperature, "humidity": humidity},
                   bytes(values[:THGR810_NIBBLES]), start_s, "Sum")


OREGON_V3 = Protocol("Oregon Scientific v3 THGR810", WEATHER, OOK,
                     Manchester(OREGON_HALF_S, trim_s=OREGON_TRIM_S), read_oregon_v3,
                     "Oregon Scientific RF Protocol Description, June 2011")

PROTOCOLS = (OREGON_V3,)
