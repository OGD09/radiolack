"""The messages that controllers and pilots exchange over ACARS, CPDLC's in
FANS-1/A (docs/design/plugins.md, ACARS's messages), apart from the plugin
that shows them (``acars``).

A message carries one as text, in ADS-C's envelope (``acars_adsc.enveloped``),
its bytes a stream of bits packed by ASN.1's unaligned PER: a number, the
number of the message that it answers and its time, where it has them, then
one to five phrases, each by its number among the ground's (``UPLINKS``) or
the aircraft's (``DOWNLINKS``) and followed by its values, in the order in
which its words name them. ``read`` returns a ``Message`` only where the CRC
passes and every bit reads: a phrase that no list names, a value outside its
range or bits left over give nothing, as a clearance read in part misleads.

Its words are those of the phrases, its values written as they were sent, in
their own units: a clearance is never converted.

The phrases and their numbers are those of ICAO's Global Operational Data Link
Document, second edition, 26 April 2013, Appendix A, which ICAO publishes, but
for fifteen that it leaves undefined, which libacars alone gives: uM13 to
uM18, uM33, uM40 to uM45, uM175 and dM72. The packing is ITU-T X.691's.
ARINC 622 and RTCA DO-219, which define the types, are paid documents, not
read. The types, their ranges and their units are ported to Python from
libacars's arinc.c, cpdlc.c, asn1-format-cpdlc-text.c and asn1/FANS*.c, at
commit 88402846bd0521627503e13c7c69e513f37979a0
(https://github.com/szpajder/libacars): its author publishes this C code, but
not the definitions that it was made from. Nothing comes from asn1c, the
compiler that made it. libacars is under this licence:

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

import re
from collections.abc import Callable
from dataclasses import dataclass

from . import acars_adsc

MESSAGE, REQUEST, CONFIRM, DISCONNECT = "AT1", "CR1", "CC1", "DR1"
# What one says without a phrase, by what its envelope names.
WITHOUT_PHRASES = {REQUEST: "CONNECTION REQUEST", CONFIRM: "CONNECTION CONFIRMED",
                   DISCONNECT: "DISCONNECTION REQUEST"}
URGENT = ("dM55", "dM56")       # PAN PAN PAN and MAYDAY MAYDAY MAYDAY


@dataclass(frozen=True)
class Message:
    """A message: the address of the control centre that it is to or from,
    the registration that it names, what its envelope says that it is
    (``MESSAGE`` and the others), its number, the number of the one that it
    answers and its time, "12:02:30" in UTC, None for what it does not give,
    and its phrases, each its number, "uM20" from the ground or "dM0" from
    the aircraft, and its words."""

    centre: str
    registration: str
    kind: str
    number: int | None = None
    answers: int | None = None
    time: str | None = None
    phrases: tuple[tuple[str, str], ...] = ()

    @property
    def says(self) -> str:
        """Its words, a phrase after another."""
        return " / ".join(words for _, words in self.phrases) or WITHOUT_PHRASES[self.kind]

    @property
    def urgent(self) -> list[str]:
        """The phrases by which the pilots call for help, PAN PAN PAN or
        MAYDAY MAYDAY MAYDAY."""
        return [words for number, words in self.phrases if number in URGENT]


class _Unread(ValueError):
    """Bits that are not such a message."""


class _Bits:
    """A message's bits, read value after value, the highest bit first."""

    def __init__(self, data: bytes) -> None:
        self._value, self.left = int.from_bytes(data, "big"), 8 * len(data)

    def take(self, bits: int) -> int:
        self.left -= bits
        if self.left < 0:
            raise _Unread("cut short")
        return self._value >> self.left & (1 << bits) - 1

    def number(self, low: int, high: int) -> int:
        """A whole number from ``low`` to ``high``, on as many bits as their
        difference needs."""
        value = low + self.take((high - low).bit_length())
        if value > high:
            raise _Unread("out of range")
        return value

    def text(self, low: int, high: int) -> str:
        """Characters of 7 bits, ``low`` to ``high`` of them."""
        return "".join(chr(self.take(7)) for _ in range(self.number(low, high)))

    def given(self, count: int) -> list[bool]:
        """Which of the next ``count`` values that may be left out are
        there, one bit each, ahead of the values."""
        return [bool(self.take(1)) for _ in range(count)]


Reader = Callable[[_Bits], str]


# -------------------------------------------------------------- The values

def _one(*readers: Reader) -> Reader:
    """A value written one way or another, which its first bits choose."""
    return lambda bits: readers[bits.number(0, len(readers) - 1)](bits)


def _named(*names: str) -> Reader:
    """One of several words."""
    return lambda bits: names[bits.number(0, len(names) - 1)]


def _figure(low: int, high: int, unit: str, step: float = 1, decimals: int = 0) -> Reader:
    """A number of ``step``, with its unit."""
    return lambda bits: f"{bits.number(low, high) * step:,.{decimals}f}{unit}"


def _list(low: int, high: int, reader: Reader, between: str = " ") -> Reader:
    """``low`` to ``high`` values alike."""
    return lambda bits: between.join([reader(bits) for _ in range(bits.number(low, high))])


def _fields(*fields: tuple[str, Reader, bool], between: str = ", ") -> Reader:
    """Several values, each what its words say of it, "{}" where it goes,
    how it reads and whether it may be left out."""
    def read(bits: _Bits) -> str:
        there = iter(bits.given(sum(optional for _, _, optional in fields)))
        return between.join([words.format(reader(bits)) for words, reader, optional in fields
                             if not optional or next(there)])
    return read


def _time(bits: _Bits) -> str:
    return f"{bits.number(0, 23):02}:{bits.number(0, 59):02} UTC"


def _duration(bits: _Bits) -> str:
    return f"{bits.number(0, 23)} h {bits.number(0, 59):02} min"


def _angle(limit: int, sides: str) -> Reader:
    """A latitude or a longitude: "45°37.2'N", or "45°N"."""
    def read(bits: _Bits) -> str:
        there, = bits.given(1)
        degrees = f"{bits.number(0, limit):0{len(str(limit))}}°"
        minutes = f"{bits.number(0, 599) / 10:04.1f}'" if there else ""
        return degrees + minutes + sides[bits.take(1)]
    return read


def _name(low: int, high: int) -> Reader:
    return lambda bits: bits.text(low, high)


_AIRPORT = _name(4, 4)
_LATITUDE, _LONGITUDE = _angle(90, "NS"), _angle(180, "EW")


def _place(bits: _Bits) -> str:
    return f"{_LATITUDE(bits)} {_LONGITUDE(bits)}"


_ALTITUDE = _one(
    _figure(0, 2_500, " ft", 10), _figure(0, 16_000, " m"), _figure(0, 2_100, " ft QFE", 10),
    _figure(0, 7_000, " m QFE"), _figure(0, 150_000, " ft GNSS"), _figure(0, 50_000, " m GNSS"),
    lambda bits: f"FL{bits.number(30, 600):03}", lambda bits: f"FL {bits.number(100, 2_000) * 10:,} m")
_GROUND_SPEED = _figure(7, 70, " kt GROUND SPEED", 10)
_MACH = tuple((lambda bits, low=low, high=high: f"M{bits.number(low, high) / 100:.2f}")
              for low, high in ((61, 92), (93, 604)))
_SPEED = _one(
    _figure(7, 38, " kt", 10), _figure(10, 137, " km/h", 10), _figure(7, 70, " kt TRUE", 10),
    _figure(10, 137, " km/h TRUE", 10), _GROUND_SPEED, _figure(10, 265, " km/h GROUND SPEED", 10), *_MACH)
_DEGREES = _one(lambda bits: f"{bits.number(1, 360):03}°", lambda bits: f"{bits.number(1, 360):03}° TRUE")
_DISTANCE = _one(_figure(0, 9_999, " NM", 0.1, 1), _figure(1, 1_024, " km"))
_OFFSET = _one(_figure(1, 128, " NM"), _figure(1, 256, " km"))
_DIRECTION = _named("LEFT", "RIGHT", "EITHER SIDE", "NORTH", "SOUTH", "EAST", "WEST", "NORTH EAST", "NORTH WEST",
                    "SOUTH EAST", "SOUTH WEST")
_LEG = _one(_one(_figure(1, 999, " NM LEGS", 0.1, 1), _figure(1, 128, " km LEGS")),
            _figure(1, 99, " min LEGS", 0.1, 1))
_VERTICAL_RATE = _one(_figure(0, 60, " ft/min", 100), _figure(0, 200, " m/min", 10))

_FIX = _fields(("{}", _name(1, 5), False), ("({})", _place, True), between=" ")
_BEARING = _fields(("{}", _name(1, 5), False), ("({})", _place, True), ("BEARING {}", _DEGREES, False), between=" ")
_BEARING_DISTANCE = _fields(("{}", _name(1, 5), False), ("({})", _place, True), ("BEARING {}", _DEGREES, False),
                            ("{}", _DISTANCE, False), between=" ")


def _bearings(bits: _Bits) -> str:
    """Where two bearings meet."""
    return f"{_BEARING(bits)} AND {_BEARING(bits)}"


_POSITION = _one(_name(1, 5), _name(1, 4), _AIRPORT, _place, _BEARING_DISTANCE)

_VHF = _figure(117_000, 138_000, " MHz", 0.001, 3)


def _satellite(bits: _Bits) -> str:
    """A satellite telephone's number, 12 characters of 4 bits, a space or a
    digit."""
    return "SATCOM " + "".join(" 0123456789"[bits.number(0, 10)] for _ in range(12)).strip()


_FREQUENCY = _one(_figure(2_850, 28_000, " kHz"), _VHF, _figure(225_000, 399_975, " MHz", 0.001, 3), _satellite)
_UNIT = _fields(
    ("{}", _one(_AIRPORT, _name(3, 18)), False),
    ("{}", _named("CENTER", "APPROACH", "TOWER", "FINAL", "GROUND CONTROL", "CLEARANCE DELIVERY", "DEPARTURE",
                  "CONTROL"), False), between=" ")


def _squawk(bits: _Bits) -> str:
    return "".join(str(bits.take(3)) for _ in range(4))


# ------------------------------------------------------ Routes and reports

_PROCEDURE = _fields(("{}", _named("ARRIVAL", "APPROACH", "DEPARTURE"), False), ("{}", _name(1, 6), False),
                     ("TRANSITION {}", _name(1, 5), True), between=" ")
_RUNWAY = _fields(("{:0>2}", _figure(1, 36, ""), False), ("{}", _named("L", "R", "C", ""), False), between="")
_WITHIN = _named("AT", "AT OR ABOVE", "AT OR BELOW")
_ALTITUDES = _list(1, 2, _fields(("{}", _WITHIN, False), ("{}", _ALTITUDE, False), between=" "), " AND ")
_ALONG = _fields(("{}", _POSITION, False), ("{}", _fields(("{}", _named("PLUS", "MINUS"), False),
                                                         ("{}", _DISTANCE, False), between=" "), False),
                 ("AT {}", _SPEED, True), ("{}", _ALTITUDES, True), between=" ")
_REPORTING = _fields(
    ("{}", _one(_fields(("LATITUDE {}", _named("NORTH", "SOUTH"), False), ("{}", _figure(0, 90, "°"), False),
                        between=" "),
                _fields(("LONGITUDE {}", _named("EAST", "WEST"), False), ("{}", _figure(0, 180, "°"), False),
                        between=" ")), False),
    ("EVERY {}", _figure(1, 20, "°"), True), between=" ")
_INTERCEPT = _fields(("{}", _one(_FIX, _place, _bearings, _BEARING_DISTANCE), False), ("COURSE {}", _DEGREES, False),
                     between=" ")
_HOLD = _fields(
    ("{}", _POSITION, False), ("FROM {}", _SPEED, True),
    ("{}", _fields(("{}", _WITHIN, False), ("{}", _ALTITUDE, False), between=" "), True), ("UP TO {}", _SPEED, True),
    ("{} TURNS", _DIRECTION, True), ("INBOUND TRACK {}", _DEGREES, True), ("FURTHER CLEARANCE AT {}", _time, True),
    ("{}", _LEG, True), between=" ")
_WAYPOINT = _fields(("{}", _POSITION, False), ("AT {}", _SPEED, True), ("{}", _ALTITUDES, True), between=" ")
_ARRIVAL = _fields(
    ("{}", _POSITION, False),
    ("{}", lambda bits: "{1} {0}".format(_time(bits), _named("AT", "AT OR AFTER", "AT OR BEFORE")(bits)), False),
    ("WITHIN {}", _figure(1, 150, " min", 0.1, 1), True), between=" ")
_ROUTE_MORE = _fields(
    ("ALONG THE TRACK {}", _list(1, 8, _ALONG, "; "), True), ("REPORTING POINTS {}", _REPORTING, True),
    ("INTERCEPT {}", _list(1, 4, _INTERCEPT, "; "), True), ("HOLD AT {}", _list(1, 8, _HOLD, "; "), True),
    ("CROSS {}", _list(1, 32, _WAYPOINT, "; "), True), ("REQUIRED ARRIVAL {}", _list(1, 32, _ARRIVAL, "; "), True))
_ROUTE = _fields(
    ("FROM {}", _AIRPORT, True), ("TO {}", _AIRPORT, True), ("DEPARTURE RUNWAY {}", _RUNWAY, True),
    ("{}", _PROCEDURE, True), ("ARRIVAL RUNWAY {}", _RUNWAY, True), ("{}", _PROCEDURE, True), ("{}", _PROCEDURE, True),
    ("AIRWAY INTERCEPT {}", _name(1, 5), True),
    ("ROUTE {}", _list(1, 128, _one(
        _FIX, _place, _bearings, _BEARING_DISTANCE, _name(1, 5),
        _fields(("TRACK {}", _name(3, 6), False), ("{}", _list(1, 128, _place), False), between=" "))), True),
    ("{}", _ROUTE_MORE, True))
_REPORT = _fields(
    ("{}", _POSITION, False), ("AT {}", _time, False), ("{}", _ALTITUDE, False), ("NEXT {}", _POSITION, True),
    ("AT {}", _time, True), ("THEN {}", _POSITION, True), ("DESTINATION AT {}", _time, True),
    ("FUEL {}", _duration, True), ("TEMPERATURE {}", _one(_figure(-80, 47, " °C"), _figure(-105, 150, " °F")), True),
    ("WIND {}", _fields(("{}", _figure(1, 360, "°"), False),
                        ("{}", _one(_figure(0, 255, " kt"), _figure(0, 511, " km/h")), False), between=" "), True),
    ("TURBULENCE {}", _named("LIGHT", "MODERATE", "SEVERE"), True),
    ("ICING {}", _named("TRACE", "LIGHT", "MODERATE", "SEVERE"), True), ("{}", _SPEED, True),
    ("{}", _GROUND_SPEED, True),
    ("{}", _fields(("{}", _named("UP", "DOWN"), False), ("{}", _VERTICAL_RATE, False), between=" "), True),
    ("TRACK {}", _DEGREES, True), ("HEADING {}", _DEGREES, True), ("DISTANCE {}", _DISTANCE, True),
    ("{}", _name(1, 256), True), ("REPORTED WAYPOINT {}", _POSITION, True), ("AT {}", _time, True),
    ("{}", _ALTITUDE, True))
_EQUIPMENT = _fields(
    ("APPROACH EQUIPMENT {}", _named("NO", "YES"), False),
    ("{}", _list(1, 16, _named("LORAN A", "LORAN C", "DME", "DECCA", "ADF", "GNSS", "HF", "INERTIAL", "ILS", "OMEGA",
                               "VOR", "DOPPLER", "RNAV", "TACAN", "UHF", "VHF")), True),
    ("TRANSPONDER {}", _named("NONE", "MODE A", "MODES A AND C", "MODE S", "MODE S WITH ALTITUDE",
                              "MODE S WITH IDENTIFICATION", "MODE S WITH ALTITUDE AND IDENTIFICATION"), False))
_DEPARTURE = _fields(
    ("{}", _name(2, 7), False), ("{}", _name(2, 5), True), ("{}", _EQUIPMENT, True), ("DEPARTURE AT {}", _time, False),
    ("CLEARED {}", _ROUTE, False), ("ALTITUDE {}", _ALTITUDE, True), ("DEPARTURE FREQUENCY {}", _VHF, False),
    ("SQUAWK {}", _squawk, False), ("REVISION {}", _figure(1, 16, ""), False))


# ------------------------------------------------------------- The phrases

READERS: dict[str, Reader] = {
    "altitude": _ALTITUDE, "speed": _SPEED, "position": _POSITION, "time": _time, "degrees": _DEGREES,
    "direction": _DIRECTION, "distance": _DISTANCE, "distanceoffset": _OFFSET, "verticalrate": _VERTICAL_RATE,
    "legtype": _LEG, "tofrom": _named("TO", "FROM"), "procedurename": _PROCEDURE, "routeclearance": _ROUTE,
    "predepartureclearance": _DEPARTURE, "positionreport": _REPORT, "frequency": _FREQUENCY, "icaounitname": _UNIT,
    "icaofacilitydesignation": _AIRPORT, "tp4table": _named("LABEL A", "LABEL B"), "beaconcode": _squawk,
    "atiscode": _name(1, 1), "altimeter": _one(_figure(2_200, 3_200, " inHg", 0.01, 2),
                                               _figure(7_500, 12_500, " hPa", 0.1, 1)),
    "freetext": _name(1, 256), "remainingfuel": _duration, "remainingsouls": _figure(1, 1_024, ""),
    "versionnumber": _figure(0, 15, ""),
    "errorinformation": _named(
        "APPLICATION ERROR", "DUPLICATE MESSAGE NUMBER", "UNKNOWN REFERENCE NUMBER",
        "SERVICE ENDED WITH MESSAGES PENDING", "SERVICE ENDED WITHOUT A VALID RESPONSE", "MESSAGE STORAGE FULL",
        "NO MESSAGE NUMBER AVAILABLE", "TERMINATED ON COMMAND", "INSUFFICIENT DATA", "UNEXPECTED DATA",
        "INVALID DATA", *(f"RESERVED {number}" for number in range(1, 7))),
}


def _phrases(text: str) -> tuple[str | None, ...]:
    """The phrases by their number, one a line, their values between
    brackets as ``READERS`` names them; None for one withdrawn."""
    found = [line.partition(" ") for line in text.strip().splitlines()]
    assert [number for number, _, _ in found] == [str(number) for number in range(len(found))]
    return tuple(None if words == "-" else words for _, _, words in found)


UPLINKS = _phrases("""
0 UNABLE
1 STANDBY
2 REQUEST DEFERRED
3 ROGER
4 AFFIRM
5 NEGATIVE
6 EXPECT [altitude]
7 EXPECT CLIMB AT [time]
8 EXPECT CLIMB AT [position]
9 EXPECT DESCENT AT [time]
10 EXPECT DESCENT AT [position]
11 EXPECT CRUISE CLIMB AT [time]
12 EXPECT CRUISE CLIMB AT [position]
13 AT [time] EXPECT CLIMB TO [altitude]
14 AT [position] EXPECT CLIMB TO [altitude]
15 AT [time] EXPECT DESCENT TO [altitude]
16 AT [position] EXPECT DESCENT TO [altitude]
17 AT [time] EXPECT CRUISE CLIMB TO [altitude]
18 AT [position] EXPECT CRUISE CLIMB TO [altitude]
19 MAINTAIN [altitude]
20 CLIMB TO AND MAINTAIN [altitude]
21 AT [time] CLIMB TO AND MAINTAIN [altitude]
22 AT [position] CLIMB TO AND MAINTAIN [altitude]
23 DESCEND TO AND MAINTAIN [altitude]
24 AT [time] DESCEND TO AND MAINTAIN [altitude]
25 AT [position] DESCEND TO AND MAINTAIN [altitude]
26 CLIMB TO REACH [altitude] BY [time]
27 CLIMB TO REACH [altitude] BY [position]
28 DESCEND TO REACH [altitude] BY [time]
29 DESCEND TO REACH [altitude] BY [position]
30 MAINTAIN BLOCK [altitude] TO [altitude]
31 CLIMB TO AND MAINTAIN BLOCK [altitude] TO [altitude]
32 DESCEND TO AND MAINTAIN BLOCK [altitude] TO [altitude]
33 CRUISE [altitude]
34 CRUISE CLIMB TO [altitude]
35 CRUISE CLIMB ABOVE [altitude]
36 EXPEDITE CLIMB TO [altitude]
37 EXPEDITE DESCENT TO [altitude]
38 IMMEDIATELY CLIMB TO [altitude]
39 IMMEDIATELY DESCEND TO [altitude]
40 IMMEDIATELY STOP CLIMB AT [altitude]
41 IMMEDIATELY STOP DESCENT AT [altitude]
42 EXPECT TO CROSS [position] AT [altitude]
43 EXPECT TO CROSS [position] AT OR ABOVE [altitude]
44 EXPECT TO CROSS [position] AT OR BELOW [altitude]
45 EXPECT TO CROSS [position] AT AND MAINTAIN [altitude]
46 CROSS [position] AT [altitude]
47 CROSS [position] AT OR ABOVE [altitude]
48 CROSS [position] AT OR BELOW [altitude]
49 CROSS [position] AT AND MAINTAIN [altitude]
50 CROSS [position] BETWEEN [altitude] AND [altitude]
51 CROSS [position] AT [time]
52 CROSS [position] AT OR BEFORE [time]
53 CROSS [position] AT OR AFTER [time]
54 CROSS [position] BETWEEN [time] AND [time]
55 CROSS [position] AT [speed]
56 CROSS [position] AT OR LESS THAN [speed]
57 CROSS [position] AT OR GREATER THAN [speed]
58 CROSS [position] AT [time] AT [altitude]
59 CROSS [position] AT OR BEFORE [time] AT [altitude]
60 CROSS [position] AT OR AFTER [time] AT [altitude]
61 CROSS [position] AT AND MAINTAIN [altitude] AT [speed]
62 AT [time] CROSS [position] AT AND MAINTAIN [altitude]
63 AT [time] CROSS [position] AT AND MAINTAIN [altitude] AT [speed]
64 OFFSET [distanceoffset] [direction] OF ROUTE
65 AT [position] OFFSET [distanceoffset] [direction] OF ROUTE
66 AT [time] OFFSET [distanceoffset] [direction] OF ROUTE
67 PROCEED BACK ON ROUTE
68 REJOIN ROUTE BY [position]
69 REJOIN ROUTE BY [time]
70 EXPECT BACK ON ROUTE BY [position]
71 EXPECT BACK ON ROUTE BY [time]
72 RESUME OWN NAVIGATION
73 [predepartureclearance]
74 PROCEED DIRECT TO [position]
75 WHEN ABLE PROCEED DIRECT TO [position]
76 AT [time] PROCEED DIRECT TO [position]
77 AT [position] PROCEED DIRECT TO [position]
78 AT [altitude] PROCEED DIRECT TO [position]
79 CLEARED TO [position] VIA [routeclearance]
80 CLEARED [routeclearance]
81 CLEARED [procedurename]
82 CLEARED TO DEVIATE UP TO [distanceoffset] [direction] OF ROUTE
83 AT [position] CLEARED [routeclearance]
84 AT [position] CLEARED [procedurename]
85 EXPECT [routeclearance]
86 AT [position] EXPECT [routeclearance]
87 EXPECT DIRECT TO [position]
88 AT [position] EXPECT DIRECT TO [position]
89 AT [time] EXPECT DIRECT TO [position]
90 AT [altitude] EXPECT DIRECT TO [position]
91 HOLD AT [position] MAINTAIN [altitude] INBOUND TRACK [degrees] [direction] TURNS [legtype]
92 HOLD AT [position] AS PUBLISHED MAINTAIN [altitude]
93 EXPECT FURTHER CLEARANCE AT [time]
94 TURN [direction] HEADING [degrees]
95 TURN [direction] GROUND TRACK [degrees]
96 FLY PRESENT HEADING
97 AT [position] FLY HEADING [degrees]
98 IMMEDIATELY TURN [direction] HEADING [degrees]
99 EXPECT [procedurename]
100 AT [time] EXPECT [speed]
101 AT [position] EXPECT [speed]
102 AT [altitude] EXPECT [speed]
103 AT [time] EXPECT [speed] TO [speed]
104 AT [position] EXPECT [speed] TO [speed]
105 AT [altitude] EXPECT [speed] TO [speed]
106 MAINTAIN [speed]
107 MAINTAIN PRESENT SPEED
108 MAINTAIN [speed] OR GREATER
109 MAINTAIN [speed] OR LESS
110 MAINTAIN [speed] TO [speed]
111 INCREASE SPEED TO [speed]
112 INCREASE SPEED TO [speed] OR GREATER
113 REDUCE SPEED TO [speed]
114 REDUCE SPEED TO [speed] OR LESS
115 DO NOT EXCEED [speed]
116 RESUME NORMAL SPEED
117 CONTACT [icaounitname] [frequency]
118 AT [position] CONTACT [icaounitname] [frequency]
119 AT [time] CONTACT [icaounitname] [frequency]
120 MONITOR [icaounitname] [frequency]
121 AT [position] MONITOR [icaounitname] [frequency]
122 AT [time] MONITOR [icaounitname] [frequency]
123 SQUAWK [beaconcode]
124 STOP SQUAWK
125 SQUAWK ALTITUDE
126 STOP ALTITUDE SQUAWK
127 REPORT BACK ON ROUTE
128 REPORT LEAVING [altitude]
129 REPORT LEVEL [altitude]
130 REPORT PASSING [position]
131 REPORT REMAINING FUEL AND SOULS ON BOARD
132 CONFIRM POSITION
133 CONFIRM ALTITUDE
134 CONFIRM SPEED
135 CONFIRM ASSIGNED ALTITUDE
136 CONFIRM ASSIGNED SPEED
137 CONFIRM ASSIGNED ROUTE
138 CONFIRM TIME OVER REPORTED WAYPOINT
139 CONFIRM REPORTED WAYPOINT
140 CONFIRM NEXT WAYPOINT
141 CONFIRM NEXT WAYPOINT ETA
142 CONFIRM ENSUING WAYPOINT
143 CONFIRM REQUEST
144 CONFIRM SQUAWK
145 CONFIRM HEADING
146 CONFIRM GROUND TRACK
147 REQUEST POSITION REPORT
148 WHEN CAN YOU ACCEPT [altitude]
149 CAN YOU ACCEPT [altitude] AT [position]
150 CAN YOU ACCEPT [altitude] AT [time]
151 WHEN CAN YOU ACCEPT [speed]
152 WHEN CAN YOU ACCEPT [distanceoffset] [direction] OFFSET
153 ALTIMETER [altimeter]
154 RADAR SERVICES TERMINATED
155 RADAR CONTACT [position]
156 RADAR CONTACT LOST
157 CHECK STUCK MICROPHONE [frequency]
158 ATIS [atiscode]
159 ERROR [errorinformation]
160 NEXT DATA AUTHORITY [icaofacilitydesignation]
161 END SERVICE
162 SERVICE UNAVAILABLE
163 [icaofacilitydesignation] [tp4table]
164 WHEN READY
165 THEN
166 DUE TO TRAFFIC
167 DUE TO AIRSPACE RESTRICTION
168 DISREGARD
169 [freetext]
170 [freetext]
171 CLIMB AT [verticalrate] MINIMUM
172 CLIMB AT [verticalrate] MAXIMUM
173 DESCEND AT [verticalrate] MINIMUM
174 DESCEND AT [verticalrate] MAXIMUM
175 REPORT REACHING [altitude]
176 MAINTAIN OWN SEPARATION AND VMC
177 AT PILOTS DISCRETION
178 -
179 SQUAWK IDENT
180 REPORT REACHING BLOCK [altitude] TO [altitude]
181 REPORT DISTANCE [tofrom] [position]
182 CONFIRM ATIS CODE
""")

DOWNLINKS = _phrases("""
0 WILCO
1 UNABLE
2 STANDBY
3 ROGER
4 AFFIRM
5 NEGATIVE
6 REQUEST [altitude]
7 REQUEST BLOCK [altitude] TO [altitude]
8 REQUEST CRUISE CLIMB TO [altitude]
9 REQUEST CLIMB TO [altitude]
10 REQUEST DESCENT TO [altitude]
11 AT [position] REQUEST CLIMB TO [altitude]
12 AT [position] REQUEST DESCENT TO [altitude]
13 AT [time] REQUEST CLIMB TO [altitude]
14 AT [time] REQUEST DESCENT TO [altitude]
15 REQUEST OFFSET [distanceoffset] [direction] OF ROUTE
16 AT [position] REQUEST OFFSET [distanceoffset] [direction] OF ROUTE
17 AT [time] REQUEST OFFSET [distanceoffset] [direction] OF ROUTE
18 REQUEST [speed]
19 REQUEST [speed] TO [speed]
20 REQUEST VOICE CONTACT
21 REQUEST VOICE CONTACT [frequency]
22 REQUEST DIRECT TO [position]
23 REQUEST [procedurename]
24 REQUEST [routeclearance]
25 REQUEST CLEARANCE
26 REQUEST WEATHER DEVIATION TO [position] VIA [routeclearance]
27 REQUEST WEATHER DEVIATION UP TO [distanceoffset] [direction] OF ROUTE
28 LEAVING [altitude]
29 CLIMBING TO [altitude]
30 DESCENDING TO [altitude]
31 PASSING [position]
32 PRESENT ALTITUDE [altitude]
33 PRESENT POSITION [position]
34 PRESENT SPEED [speed]
35 PRESENT HEADING [degrees]
36 PRESENT GROUND TRACK [degrees]
37 LEVEL [altitude]
38 ASSIGNED ALTITUDE [altitude]
39 ASSIGNED SPEED [speed]
40 ASSIGNED ROUTE [routeclearance]
41 BACK ON ROUTE
42 NEXT WAYPOINT [position]
43 NEXT WAYPOINT ETA [time]
44 ENSUING WAYPOINT [position]
45 REPORTED WAYPOINT [position]
46 REPORTED WAYPOINT [time]
47 SQUAWKING [beaconcode]
48 POSITION REPORT [positionreport]
49 WHEN CAN WE EXPECT [speed]
50 WHEN CAN WE EXPECT [speed] TO [speed]
51 WHEN CAN WE EXPECT BACK ON ROUTE
52 WHEN CAN WE EXPECT LOWER ALTITUDE
53 WHEN CAN WE EXPECT HIGHER ALTITUDE
54 WHEN CAN WE EXPECT CRUISE CLIMB TO [altitude]
55 PAN PAN PAN
56 MAYDAY MAYDAY MAYDAY
57 [remainingfuel] OF FUEL REMAINING AND [remainingsouls] SOULS ON BOARD
58 CANCEL EMERGENCY
59 DIVERTING TO [position] VIA [routeclearance]
60 OFFSETTING [distanceoffset] [direction] OF ROUTE
61 DESCENDING TO [altitude]
62 ERROR [errorinformation]
63 NOT CURRENT DATA AUTHORITY
64 [icaofacilitydesignation]
65 DUE TO WEATHER
66 DUE TO AIRCRAFT PERFORMANCE
67 [freetext]
68 [freetext]
69 REQUEST VMC DESCENT
70 REQUEST HEADING [degrees]
71 REQUEST GROUND TRACK [degrees]
72 REACHING [altitude]
73 [versionnumber]
74 MAINTAIN OWN SEPARATION AND VMC
75 AT PILOTS DISCRETION
76 REACHING BLOCK [altitude] TO [altitude]
77 ASSIGNED BLOCK [altitude] TO [altitude]
78 AT [time] [distance] [tofrom] [position]
79 ATIS [atiscode]
80 DEVIATING [distanceoffset] [direction] OF ROUTE
""")

_VALUE = re.compile(r"\[(\w+)\]")
_HOLD_AT = 91                       # the one phrase whose last value may be left out, told ahead of its values


def _phrase(bits: _Bits, uplink: bool) -> tuple[str, str]:
    """A phrase, its number and its words. The number takes 8 bits both
    ways."""
    number = bits.take(8)
    phrases = UPLINKS if uplink else DOWNLINKS
    words = phrases[number] if number < len(phrases) else None
    if words is None:
        raise _Unread("no such phrase")
    if uplink and number == _HOLD_AT and not bits.take(1):
        words = words.removesuffix(" [legtype]")
    return f"{'u' if uplink else 'd'}M{number}", _VALUE.sub(lambda value: READERS[value[1]](bits), words)


def read(text: str, uplink: bool) -> Message | None:
    """The message that an ACARS message carries, from the ground
    (``uplink``) or from an aircraft, or None: its ``text`` from the ground's
    address on, without what names a system before it."""
    found = acars_adsc.enveloped(text)
    if found is None or found.kind not in (MESSAGE, *WITHOUT_PHRASES):
        return None
    if not found.data:
        return Message(found.centre, found.registration, found.kind) if found.kind in WITHOUT_PHRASES else None
    bits = _Bits(found.data)
    try:
        more, = bits.given(1)
        answering, timed = bits.given(2)
        number = bits.number(0, 63)
        answers = bits.number(0, 63) if answering else None
        time = ":".join(f"{bits.number(0, last):02}" for last in (23, 59, 59)) if timed else None
        phrases = [_phrase(bits, uplink)]
        if more:
            phrases += [_phrase(bits, uplink) for _ in range(bits.number(1, 4))]
    except _Unread:
        return None
    if bits.left >= 8:
        return None
    return Message(found.centre, found.registration, found.kind, number, answers, time, tuple(phrases))
