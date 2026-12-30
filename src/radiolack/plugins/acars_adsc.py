"""The position reports that aircraft send to air traffic control over ACARS,
ADS-C's (docs/design/plugins.md, ACARS's messages), apart from the plugin
that shows them (``acars``).

A message carries one as text: a ground address of seven or four characters,
".ADS", the aircraft's registration on seven characters, then hexadecimal
digits, groups of bytes that each begin with their number, and a CRC of 16
bits over all that follows the dot. ``enveloped`` opens that envelope, which
the controllers' messages take too (``acars_cpdlc``). ``read`` returns a ``Report`` only where
the CRC passes and every group reads whole: a group that it does not know, or
one cut short, gives nothing, as nothing tells where the next would begin.
The ground's requests lay their groups out otherwise and are not read.

A report gives its time as seconds past the hour, which hour being left out:
``reported_s`` takes the latest such time before the message came.

ARINC 622 and 745, which define all this, are paid documents, not read. The
layout is ported to Python from libacars's arinc.c and adsc.c, at commit
88402846bd0521627503e13c7c69e513f37979a0
(https://github.com/szpajder/libacars), under this licence:

    Copyright (c) 2018-2026 Tomasz Lemiech <szpajder@gmail.com>

    Permission is hereby granted, free of charge, to any person obtaining a
    copy of this software and associated documentation files (the
    "Software"), to deal in the Software without restriction, including
    without limitation the rights to use, copy, modify, merge, publish,
    distribute, sublicense, and/or sell copies of the Software, and to permit
    persons to whom the Software is furnished to do so, subject to the
    following conditions:

    The above copyright notice and this permission notice shall be included
    in all copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
    OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
    MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN
    NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
    DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
    OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE
    USE OR OTHER DEALINGS IN THE SOFTWARE.
"""

from __future__ import annotations

import binascii
import re
from dataclasses import dataclass, replace

HOUR_S = 3600.0
AHEAD_S = 300.0             # a report's time this far after the message came is a clock's error, not the hour before

POSITION_REPORT = "ADS"
_TEXT = re.compile(r"/?([A-Z0-9]{7}|[A-Z0-9]{4})\.(([A-Z0-9]{3})([A-Z0-9.-]{7}))((?:[0-9A-F]{2}){2,})")
_CRC_START, _CRC_GOOD = 0xFFFF, 0x1D0F

# The groups that give a position, by their number: the periodic report's, the emergency's, then the reports that a
# lateral deviation, a vertical rate, an altitude and a waypoint passed set off.
EMERGENCY = 9
POSITIONS = (7, EMERGENCY, 10, 18, 19, 20)
ROUTE, GROUND_VECTOR = 13, 14
# How many bytes follow each group's number; those of 4 and 5 depend on what they hold.
LENGTHS = {3: 1, 6: 0, **dict.fromkeys(POSITIONS, 10), 12: 6, ROUTE: 17, GROUND_VECTOR: 5, 15: 5, 16: 4, 17: 3, 22: 8,
           23: 9}
REFUSED, NOT_COMPLIED = 4, 5
_REFUSED_WITH_MORE = (1, 2, 7)          # the reasons that a byte more explains


@dataclass(frozen=True)
class Envelope:
    """What a message carries: the address of the control centre that it is
    to or from, its kind, the three letters that name it, the registration
    that it names and its bytes, without their CRC."""

    centre: str
    kind: str
    registration: str
    data: bytes


def enveloped(text: str) -> Envelope | None:
    """What a message's ``text`` carries, from the ground's address on, or
    None unless its CRC passes."""
    found = _TEXT.match(text)
    if found is None:
        return None
    centre, named, kind, registration, digits = found.groups()
    data = bytes.fromhex(digits)
    if binascii.crc_hqx(named.encode() + data, _CRC_START) != _CRC_GOOD:
        return None
    return Envelope(centre, kind, registration.strip("."), data[:-2])


@dataclass(frozen=True)
class Point:
    """A place on the aircraft's route, and its altitude there."""

    latitude: float
    longitude: float
    altitude_ft: int

    @property
    def rounded(self) -> Point:
        """To five decimals, about a metre, finer than a report's step."""
        return Point(round(self.latitude, 5), round(self.longitude, 5), self.altitude_ft)


@dataclass(frozen=True)
class Report:
    """A position report: the registration that it names, where the aircraft
    is, the seconds past the hour then, None where they are not such, whether
    it is an emergency's, its track over the ground, from true north, and its
    speed there, None where it does not tell them, and its next two
    waypoints, those that it gives, with how long after the report it is to
    reach the first."""

    registration: str
    position: Point
    past_hour_s: float | None
    emergency: bool
    track_deg: float | None = None
    speed_kt: float | None = None
    route: tuple[Point, ...] = ()
    next_in_s: int | None = None

    def reported_s(self, received_s: float) -> float | None:
        """When the aircraft was there, Unix time, for a message that came at
        ``received_s``."""
        if self.past_hour_s is None:
            return None
        reported_s = received_s // HOUR_S * HOUR_S + self.past_hour_s
        return reported_s - HOUR_S if reported_s > received_s + AHEAD_S else reported_s


class _Bits:
    """A group's bytes, read field after field, the highest bit first."""

    def __init__(self, data: bytes) -> None:
        self._value, self._left = int.from_bytes(data, "big"), 8 * len(data)

    def take(self, bits: int) -> int:
        self._left -= bits
        return self._value >> self._left & (1 << bits) - 1

    def signed(self, bits: int) -> int:
        value = self.take(bits)
        return value - (1 << bits) if value >> bits - 1 else value

    def point(self) -> Point | None:
        """A latitude and a longitude, their highest bit after the sign worth
        90 degrees, and an altitude; None for a latitude that is none, as an
        aircraft without a position sends."""
        latitude, longitude = (self.signed(21) * 90 / (1 << 19) for _ in range(2))
        altitude_ft = self.signed(16) * 4
        return Point(latitude, longitude, altitude_ft) if abs(latitude) <= 90 else None


def _length(number: int, data: bytes) -> int | None:
    """How many bytes a group takes after its number, ``data`` what follows
    it, or None for one that does not read."""
    if number == REFUSED and len(data) >= 2:
        return 3 if data[1] in _REFUSED_WITH_MORE else 2
    if number == NOT_COMPLIED and len(data) >= 2:
        at = 2
        for _ in range(data[1]):            # each group refused, then half a byte for each of its values refused
            if len(data) < at + 2:
                return None
            what = data[at + 1]
            at += 2 + (0 if what & 0xC0 else ((what & 0x0F) + 1) // 2)
        return at
    return LENGTHS.get(number)


def _groups(data: bytes) -> list[tuple[int, bytes]] | None:
    """The groups that ``data`` holds, each its number and its bytes, or
    None unless they all read."""
    groups = []
    while data:
        number, data = data[0], data[1:]
        length = _length(number, data)
        if length is None or length > len(data):
            return None
        groups.append((number, data[:length]))
        data = data[length:]
    return groups


def read(text: str) -> Report | None:
    """The position report that an aircraft's message carries, or None: its
    ``text`` from the ground's address on, without what names a system before
    it."""
    found = enveloped(text)
    if found is None or found.kind != POSITION_REPORT:
        return None
    report = None
    groups = _groups(found.data) or []
    for number, group in groups:
        if number in POSITIONS and report is None:
            bits = _Bits(group)
            position = bits.point()
            past_hour_s, _, accuracy = bits.take(15) / 8, bits.take(3), bits.take(3)
            if position is None or not accuracy:        # none: the aircraft says that it no longer knows where it is
                return None
            report = Report(found.registration, position, past_hour_s if past_hour_s < HOUR_S else None,
                            number == EMERGENCY)
    if report is None:
        return None
    for number, group in groups:
        bits = _Bits(group)
        if number == GROUND_VECTOR:
            unknown, track, speed = bits.take(1), bits.signed(12), bits.take(13)
            report = replace(report, track_deg=None if unknown else track * 90 / (1 << 10) % 360, speed_kt=speed / 2)
        elif number == ROUTE:
            first, next_in_s, second = bits.point(), bits.take(14), bits.point()
            if first is not None:
                report = replace(report, route=(first,) if second is None else (first, second), next_in_s=next_in_s)
    return report
