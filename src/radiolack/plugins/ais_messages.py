"""AIS's messages (docs/design/plugins.md, AIS's decoding): a frame's data
into what its message says, field by field, written from Recommendation
ITU-R M.1371-6 (02/2026), Annex 8: the position reports (messages 1, 2
and 3, Table 46), the base station's report and the UTC response (4 and
11, Table 49), static and voyage related data (5, Table 50), the SAR
aircraft's position (9, Table 57), the broadcast safety text (14, Table
61), class B's positions (18 and 19, Tables 68 and 69), the aid to
navigation's report (21, Table 71), the static data report's two parts
(24, Tables 76 and 77) and the long-range position (27, Table 83); the
binary broadcast's application (8, Table 55) by its DAC and FI, and the
meteorological and hydrographic data (DAC 1, FI 31) written from IMO
SN.1/Circ.289 (2 June 2010), Annex, section 1, Tables 1.1 and 1.2
(``_weather``); the others by their type alone, with their addressee
where they have one.

Each message's fields come in their units, under keys whose end names
the unit where the interface converts it (``speed_kt``, ``altitude_m``):
positions in degrees, rounded to 1/100,000; speeds in knots, courses and
headings in degrees, a rate of turn in degrees a minute; a ship's
length, beam and draught in metres, under keys that end in ``_metres``,
which the interface never converts, as a ship is measured in metres
whatever an aircraft's altitude is shown in. A value that the Recommendation marks "not available" is left out
of ``fields`` and named in ``absent``, so that an entity loses an old
value that its station no longer gives. Texts in six-bit ASCII (Table
45) lose their trailing "@" and spaces.

The addressed messages' content (6 and 12) is never read: their sender,
addressee and type alone, the private correspondence's rule
(plugins.md, AIS's privacy).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# The station's family, by the message that it sends: the table's sections (plugins.md, AIS's results).
VESSEL, BASE, ATON, SAR, WEATHER = "vessel", "base", "aton", "sar", "weather"
CLASS_A, CLASS_B = "A", "B"

SIX_BIT = "@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_ !\"#$%&'()*+,-./0123456789:;<=>?"

NAVIGATIONAL_STATUS = {
    0: "Under way using engine", 1: "At anchor", 2: "Not under command", 3: "Restricted manoeuvrability",
    4: "Constrained by draught", 5: "Moored", 6: "Aground", 7: "Engaged in fishing", 8: "Under way sailing",
    11: "Towing astern", 12: "Pushing ahead or towing alongside", 14: "AIS-SART, MOB or EPIRB active",
}
SHIP_TYPES = {
    1: "Research", 2: "Training", 3: "Government", 4: "Ice breaker", 5: "Buoy tender", 6: "Cable layer",
    7: "Pipe layer", 9: "Special purpose", 11: "FPSO", 12: "Fish factory", 13: "Fish farm support",
    14: "Offshore support", 17: "Construction", 18: "Crew boat", 19: "Support vessel", 30: "Fishing", 31: "Towing",
    32: "Towing, long or wide", 33: "Dredger", 34: "Diving", 35: "Military", 36: "Sailing", 37: "Pleasure craft",
    38: "Trawler", 39: "Patrol", 45: "High-speed craft, passengers", 46: "High-speed craft, Ro-Ro", 50: "Pilot",
    51: "Search and rescue", 52: "Tug", 53: "Port tender", 54: "Anti-pollution", 55: "Law enforcement",
    58: "Medical transport", 59: "Non-combatant", 65: "Cruise ship", 66: "Ferry", 67: "Excursion", 75: "Bulk carrier",
    76: "Container ship", 77: "Ro-Ro cargo", 78: "Landing craft", 85: "Tanker, non-hazardous",
    86: "Integrated tug and barge",
}
# The tens whose other codes the Recommendation names by their category alone.
SHIP_CATEGORIES = {2: "Wing in ground", 4: "High-speed craft", 6: "Passenger", 7: "Cargo", 8: "Tanker", 9: "Other"}
ATON_TYPES = {
    1: "Reference point", 2: "RACON", 3: "Fixed structure", 4: "Emergency wreck marking buoy",
    5: "Light, without sectors", 6: "Light, with sectors", 7: "Leading light front", 8: "Leading light rear",
    9: "Beacon, cardinal N", 10: "Beacon, cardinal E", 11: "Beacon, cardinal S", 12: "Beacon, cardinal W",
    13: "Beacon, port hand", 14: "Beacon, starboard hand", 15: "Beacon, preferred channel port",
    16: "Beacon, preferred channel starboard", 17: "Beacon, isolated danger", 18: "Beacon, safe water",
    19: "Beacon, special mark", 20: "Cardinal mark N", 21: "Cardinal mark E", 22: "Cardinal mark S",
    23: "Cardinal mark W", 24: "Port hand mark", 25: "Starboard hand mark", 26: "Preferred channel port",
    27: "Preferred channel starboard", 28: "Isolated danger", 29: "Safe water", 30: "Special mark",
    31: "Light vessel, LANBY or rig",
}
KINDS = {
    1: "Position report", 2: "Position report", 3: "Position report", 4: "Base station report",
    5: "Static and voyage data", 6: "Addressed binary message", 7: "Binary acknowledgement",
    8: "Binary broadcast message", 9: "SAR aircraft position", 10: "UTC enquiry", 11: "UTC response",
    12: "Addressed safety message", 13: "Safety acknowledgement", 14: "Safety broadcast", 15: "Interrogation",
    16: "Assigned mode command", 17: "DGNSS corrections", 18: "Class B position", 19: "Class B extended position",
    20: "Data link management", 21: "Aid to navigation report", 22: "Channel management", 23: "Group assignment",
    24: "Static data report", 25: "Single slot binary message", 26: "Multiple slot binary message",
    27: "Long-range position",
}
ADDRESSED = (6, 7, 12, 13)      # the messages that carry an addressee's MMSI


@dataclass
class Report:
    """What one message says: its ``kind``, its sender's ``mmsi`` and
    the ``family`` of station that sends it, ``fields`` given, ``absent``
    the keys that it marks not available, ``text`` a safety text,
    ``addressee`` an addressed message's, ``ship_code`` the type of ship
    and cargo's code where ``ship_type`` names it, ``application`` a
    binary broadcast's DAC and FI."""

    kind: int
    mmsi: int
    family: str | None = None
    fields: dict[str, Any] = field(default_factory=dict)
    absent: list[str] = field(default_factory=list)
    text: str | None = None
    addressee: int | None = None
    ship_code: int | None = None
    application: tuple[int, int] | None = None

    def put(self, key: str, value: Any) -> None:
        """``value`` under ``key``, or ``key`` absent where it is None."""
        if value is None:
            self.absent.append(key)
        else:
            self.fields[key] = value


class Bits:
    """A message's data read field by field, bit 0 the first byte's most
    significant; bits beyond its end read as zeros."""

    def __init__(self, data: bytes) -> None:
        self._value = int.from_bytes(data, "big")
        self.length = 8 * len(data)

    def unsigned(self, start: int, width: int) -> int:
        if start >= self.length:
            return 0
        end = min(start + width, self.length)
        value = (self._value >> (self.length - end)) & ((1 << (end - start)) - 1)
        return value << (start + width - end)

    def signed(self, start: int, width: int) -> int:
        value = self.unsigned(start, width)
        return value - (1 << width) if value >> (width - 1) else value

    def text(self, start: int, characters: int) -> str | None:
        """Six-bit ASCII, its trailing "@" and spaces left out; None when
        nothing is left."""
        characters = min(characters, max(0, (self.length - start) // 6))
        text = "".join(SIX_BIT[self.unsigned(start + 6 * index, 6)] for index in range(characters))
        return text.rstrip("@ ") or None


def read(data: bytes) -> Report | None:
    """What ``data`` says, or None for data too short to name its sender."""
    if len(data) < 5:
        return None
    bits = Bits(data)
    report = Report(bits.unsigned(0, 6), bits.unsigned(8, 30))
    reader = _READERS.get(report.kind)
    if reader is not None:
        reader(bits, report)
    elif report.kind in ADDRESSED:
        report.addressee = bits.unsigned(40, 30)
    return report


def ship_type(code: int) -> str | None:
    """The type of ship and cargo that ``code`` names (Table 51), or None
    for 0, not available, and codes the Recommendation leaves reserved."""
    if code in SHIP_TYPES:
        return SHIP_TYPES[code]
    if 20 <= code <= 99 and code // 10 in SHIP_CATEGORIES:
        return SHIP_CATEGORIES[code // 10]
    return None


def _position(bits: Bits, report: Report, longitude_at: int, scale: float = 600_000.0, width: int = 28) -> None:
    """The longitude at ``longitude_at`` then the latitude, one bit
    narrower, in units of ``scale`` a degree; 181° and 91° not available,
    as any value beyond ±180° and ±90°."""
    longitude = bits.signed(longitude_at, width) / scale
    latitude = bits.signed(longitude_at + width, width - 1) / scale
    if abs(longitude) <= 180 and abs(latitude) <= 90:
        report.fields["latitude"] = round(latitude, 5)
        report.fields["longitude"] = round(longitude, 5)


def _course(bits: Bits, report: Report, at: int) -> None:
    value = bits.unsigned(at, 12)
    report.put("course_deg", value / 10 if value < 3600 else None)


def _heading(bits: Bits, report: Report, at: int) -> None:
    value = bits.unsigned(at, 9)
    report.put("heading_deg", value if value < 360 else None)


def _speed(bits: Bits, report: Report, at: int) -> None:
    """Speed over the ground in tenths of a knot, 102.2 kt standing for
    that or more."""
    value = bits.unsigned(at, 10)
    report.put("speed_kt", value / 10 if value < 1023 else None)


def _status(bits: Bits, report: Report, at: int) -> None:
    report.put("status", NAVIGATIONAL_STATUS.get(bits.unsigned(at, 4)))


def _dimensions(bits: Bits, report: Report, at: int) -> None:
    """Figure 38: A and B, 9 bits each, from the reference to the bow and
    to the stern, C and D, 6 bits each, to port and to starboard; 0 not
    available."""
    a, b = bits.unsigned(at, 9), bits.unsigned(at + 9, 9)
    c, d = bits.unsigned(at + 18, 6), bits.unsigned(at + 24, 6)
    report.put("length_metres", a + b if a + b else None)
    report.put("beam_metres", c + d if c + d else None)


def _ship_type(bits: Bits, report: Report, at: int) -> None:
    code = bits.unsigned(at, 8)
    report.put("ship_type", ship_type(code))
    if ship_type(code) is not None:
        report.ship_code = code


def _position_report(bits: Bits, report: Report) -> None:
    """Messages 1, 2 and 3, Table 46."""
    report.family = VESSEL
    report.fields["class"] = CLASS_A
    _status(bits, report, 38)
    rot = bits.signed(42, 8)
    # ROT_AIS = 4.733 √(ROT in °/min), signed; ±127 a turn beyond 5° in 30 s without a turn indicator, -128 none.
    report.put("turn_deg_min", round((rot / 4.733) ** 2 * (1 if rot >= 0 else -1), 1) if abs(rot) <= 126 else None)
    _speed(bits, report, 50)
    _position(bits, report, 61)
    _course(bits, report, 116)
    _heading(bits, report, 128)


def _base_station(bits: Bits, report: Report) -> None:
    """Messages 4 and 11, Table 49: a base station's report, or a mobile
    station's answer to a UTC enquiry, its position alone kept as its
    own."""
    year, month, day = bits.unsigned(38, 14), bits.unsigned(52, 4), bits.unsigned(56, 5)
    hour, minute, second = bits.unsigned(61, 5), bits.unsigned(66, 6), bits.unsigned(72, 6)
    utc = None
    if year and 1 <= month <= 12 and day and hour < 24 and minute < 60 and second < 60:
        utc = f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}:{second:02d}"
    if report.kind == 4:
        report.family = BASE
        report.put("utc", utc)
    _position(bits, report, 79)


def _static_voyage(bits: Bits, report: Report) -> None:
    """Message 5, Table 50: a class A ship's static and voyage data."""
    report.family = VESSEL
    report.fields["class"] = CLASS_A
    imo = bits.unsigned(40, 30)
    report.put("imo", imo if 1_000_000 <= imo <= 9_999_999 else None)
    report.put("call_sign", bits.text(70, 7))
    report.put("name", bits.text(112, 20))
    _ship_type(bits, report, 232)
    _dimensions(bits, report, 240)
    month, day = bits.unsigned(274, 4), bits.unsigned(278, 5)
    hour, minute = bits.unsigned(283, 5), bits.unsigned(288, 6)
    eta = None
    if 1 <= month <= 12 and day:
        eta = f"{month:02d}-{day:02d}" + (f" {hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else "")
    report.put("eta", eta)
    draught = bits.unsigned(294, 8)
    report.put("draught_metres", draught / 10 if draught else None)
    report.put("destination", bits.text(302, 20))


def _sar_aircraft(bits: Bits, report: Report) -> None:
    """Message 9, Table 57: altitude in metres, 4,094 m standing for that
    or more; speed in whole knots, 1,022 kt for that or more."""
    report.family = SAR
    altitude = bits.unsigned(38, 12)
    report.put("altitude_m", altitude if altitude < 4095 else None)
    speed = bits.unsigned(50, 10)
    report.put("speed_kt", speed if speed < 1023 else None)
    _position(bits, report, 61)
    _course(bits, report, 116)


def _safety_broadcast(bits: Bits, report: Report) -> None:
    """Message 14, Table 61: up to 161 characters of text."""
    report.text = bits.text(40, (bits.length - 40) // 6)


def _class_b(bits: Bits, report: Report) -> None:
    """Messages 18 and 19, Tables 68 and 69: the position, and 19's
    static data."""
    report.family = VESSEL
    report.fields["class"] = CLASS_B
    _speed(bits, report, 46)
    _position(bits, report, 57)
    _course(bits, report, 112)
    _heading(bits, report, 124)
    if report.kind == 19:
        report.put("name", bits.text(143, 20))
        _ship_type(bits, report, 263)
        _dimensions(bits, report, 271)


def _aid_to_navigation(bits: Bits, report: Report) -> None:
    """Message 21, Table 71: its type, its name and the name's extension
    that follows, its position, whether it is virtual and, with a time
    stamp, whether it is off its position."""
    report.family = ATON
    report.put("aton_type", ATON_TYPES.get(bits.unsigned(38, 5)))
    name = bits.text(43, 20)
    extension = bits.text(272, (bits.length - 272) // 6) if bits.length > 272 else None
    report.put("name", "".join(part for part in (name, extension) if part) or None)
    _position(bits, report, 164)
    stamp = bits.unsigned(253, 6)
    report.put("off_position", bool(bits.unsigned(259, 1)) if stamp <= 59 else None)
    report.fields["virtual"] = bool(bits.unsigned(269, 1))


def _static_data(bits: Bits, report: Report) -> None:
    """Message 24, Tables 76 and 77: part A the name, part B the type,
    the call sign and the dimensions; the station's family left to its
    other messages, as a SAR aircraft or an aid may send it too."""
    part = bits.unsigned(38, 2)
    if part == 0:
        report.put("name", bits.text(40, 20))
    elif part == 1:
        _ship_type(bits, report, 40)
        report.put("call_sign", bits.text(90, 7))
        _dimensions(bits, report, 132)


def _long_range(bits: Bits, report: Report) -> None:
    """Message 27, Table 83: the position in tenths of a minute, the speed
    in knots, 62 kt for that or more, the course in degrees."""
    report.family = VESSEL
    _status(bits, report, 40)
    _position(bits, report, 44, scale=600.0, width=18)
    speed = bits.unsigned(79, 6)
    report.put("speed_kt", speed if speed < 63 else None)
    course = bits.unsigned(85, 9)
    report.put("course_deg", course if course < 360 else None)


# SN.1/Circ.289's meteorological and hydrographic data (Table 1.1): its application, its length, the
# trends' and precipitation's codes, and the highest value of each field that is not "not available".
WEATHER_APPLICATION = (1, 31)
WEATHER_BITS = 360
TRENDS = {0: "Steady", 1: "Decreasing", 2: "Increasing"}
PRECIPITATION = {1: "Rain", 2: "Thunderstorm", 3: "Freezing rain", 4: "Mixed or ice", 5: "Snow"}


class _Fields:
    """A message's fields read one after another from ``at``."""

    def __init__(self, bits: Bits, at: int) -> None:
        self.bits = bits
        self.at = at

    def unsigned(self, width: int) -> int:
        value = self.bits.unsigned(self.at, width)
        self.at += width
        return value

    def signed(self, width: int) -> int:
        value = self.bits.signed(self.at, width)
        self.at += width
        return value


def _binary_broadcast(bits: Bits, report: Report) -> None:
    """Message 8, Table 55: its application's DAC and FI, and the
    meteorological and hydrographic data's fields."""
    report.application = (bits.unsigned(40, 10), bits.unsigned(50, 6))
    if report.application == WEATHER_APPLICATION and bits.length >= WEATHER_BITS:
        _weather(bits, report)


def _weather(bits: Bits, report: Report) -> None:
    """SN.1/Circ.289, Table 1.1: the station's position and the time of
    its data, then each measure, a value "not available" or reserved left
    out; a value at the top of its range stands for that value or more
    (126 kt, 1201 hPa, 25.1 kn or m, 50.1 per mille), and a pressure of
    799 hPa for 799 or less."""
    report.family = WEATHER
    read = _Fields(bits, 56)
    longitude = read.signed(25) / 60_000
    latitude = read.signed(24) / 60_000
    if abs(longitude) <= 180 and abs(latitude) <= 90:
        report.fields["latitude"] = round(latitude, 5)
        report.fields["longitude"] = round(longitude, 5)
    read.unsigned(1)            # the position's accuracy
    day, hour, minute = read.unsigned(5), read.unsigned(5), read.unsigned(6)
    report.put("utc", f"day {day}, {hour:02d}:{minute:02d}" if day and hour < 24 and minute < 60 else None)

    def within(value: int, highest: int, scale: float = 1.0, lowest: int = 0) -> float | int | None:
        if not lowest <= value <= highest:
            return None
        return value if scale == 1.0 else round(value * scale, 2)

    report.put("wind_speed_kt", within(read.unsigned(7), 126))
    report.put("wind_gust_kt", within(read.unsigned(7), 126))
    report.put("wind_from_deg", within(read.unsigned(9), 359))
    report.put("wind_gust_from_deg", within(read.unsigned(9), 359))
    report.put("air_temperature_c", within(read.signed(11), 600, 0.1, -600))
    report.put("relative_humidity_pct", within(read.unsigned(7), 100))
    report.put("dew_point_c", within(read.signed(10), 500, 0.1, -200))
    pressure = read.unsigned(9)
    report.put("pressure_hpa", 799 + pressure if pressure <= 402 else None)
    report.put("pressure_tendency", TRENDS.get(read.unsigned(2)))
    visibility = read.unsigned(8)
    # The most significant bit: the equipment's range reached, the reading a lower bound.
    report.put("visibility_nm", within(visibility & 0x7F, 126, 0.1))
    report.put("visibility_beyond_range", bool(visibility >> 7) if visibility & 0x7F <= 126 else None)
    level = read.unsigned(12)
    report.put("water_level_metres", round(level / 100 - 10, 2) if level <= 4000 else None)
    report.put("water_level_trend", TRENDS.get(read.unsigned(2)))
    report.put("current_speed_kt", within(read.unsigned(8), 251, 0.1))
    report.put("current_direction_deg", within(read.unsigned(9), 359))
    for number in (2, 3):
        report.put(f"current_{number}_speed_kt", within(read.unsigned(8), 251, 0.1))
        report.put(f"current_{number}_direction_deg", within(read.unsigned(9), 359))
        report.put(f"current_{number}_depth_metres", within(read.unsigned(5), 30))
    for name in ("wave", "swell"):
        report.put(f"{name}_height_metres", within(read.unsigned(8), 251, 0.1))
        report.put(f"{name}_period_s", within(read.unsigned(6), 60))
        report.put(f"{name}_direction_deg", within(read.unsigned(9), 359))
    report.put("sea_state", within(read.unsigned(4), 12))
    report.put("water_temperature_c", within(read.signed(10), 500, 0.1, -100))
    report.put("precipitation", PRECIPITATION.get(read.unsigned(3)))
    report.put("salinity_ppt", within(read.unsigned(9), 501, 0.1))
    ice = read.unsigned(2)
    report.put("ice", bool(ice) if ice <= 1 else None)


_READERS = {1: _position_report, 2: _position_report, 3: _position_report, 4: _base_station,
            5: _static_voyage, 8: _binary_broadcast, 9: _sar_aircraft, 11: _base_station, 14: _safety_broadcast,
            18: _class_b, 19: _class_b, 21: _aid_to_navigation, 24: _static_data, 27: _long_range}
