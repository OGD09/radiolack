"""AIS's binary broadcasts' applications (docs/design/plugins.md, AIS's
decoding): message 8's data after its DAC and FI, for the applications
that IMO SN.1/Circ.289 (2 June 2010) lays out for broadcast, each
written from its table in the circular's Annex:

- the meteorological and hydrographic data (DAC 1, FI 31, Table 1.1),
  a station's measures, its sender speaking for it (``WEATHER``);
- the extended ship static and voyage related data (FI 24, Table 4.1),
  the sender's own;
- the VTS-generated or synthetic targets (FI 17, Tables 6.1 and 6.2),
  up to four targets that a shore station places (``VTS``);
- the marine traffic signal (FI 19, Tables 8.1 and 8.2), a signal
  station and the signal that it shows (``SIGNAL``);
- the weather observation report from a ship (FI 21, Tables 10.1 and
  10.2), its own variant and WMO's, the latter's position read as an
  offset in hundredths of a degree, as its integer ranges say, where
  the circular's latitude formula misprints its offset;
- the text description (FI 29, Table 14.1), to the journal alone;
- the area notice (FI 22, Tables 11.1 to 11.11), its notice, start,
  duration, text and sub-areas, each circle, rectangle and sector
  computed here as the points of its outline, polylines and polygons
  from their point 0 or the sub-area that they go on from, the map
  drawing lines and areas alone (``AREA``);
- the environmental data (FI 26, Tables 12.1 to 12.16), up to eight
  sensor reports, each site an entity of its own (``Report.targets``),
  water levels and air gaps read in 0.01 m steps, as their ranges, a
  16-bit level within ±327.67 m and a 13-bit gap up to 81.91 m, say,
  where the circular's text says 0.1 m;
- the route (FI 27, Tables 13.1 to 13.3), its type, start, duration
  and waypoints, drawn as a line (``ROUTE``).

And the international applications that the circular gives no broadcast
table for, in message 8 alone, a message 6's content never read
(pull request 6b-3):

- the text using 6-bit ASCII (FI 0), ITU-R M.1371's, its sequence
  number and up to 154 characters, to the journal alone;
- the meteorological and hydrographic data of SN/Circ.236 (FI 11), which
  FI 31 replaced, read as gpsd's AIVDM page (1.58) and AIS-catcher lay
  it out, latitude before longitude, under the same station as FI 31's;
- the VTS targets broadcast under FI 16, which FI 17 replaced, read as
  FI 17's, as AIS-catcher reads them (FI 16 in a message 6 is a ship's
  persons on board, addressed and never read);
- the dangerous cargo broadcast under FI 25, which the circular and
  gpsd give only addressed: its 40 bits as AIS-catcher reads them, the
  only source of that layout, its values kept as raw codes,
  uninterpreted, as no public table names them (the owner,
  2026-12-16).

Inland AIS's applications, DAC 200, are ``ais_inland``'s (pull requests
6c-1 and 6c-2), and the regional ones ``ais_regional``'s (6d-1 and
6d-2), which reuses the environmental reports' readers here.

FI 0's, FI 16's and FI 25's bits' layout taken from AIS-catcher v0.71,
commit 4257b45251e007bec56b2ec930ec997c8dc42c1e (``JSONAIS.cpp``), and
FI 11's from gpsd's AIVDM page, which AIS-catcher agrees with: the
fields' widths, order and scales alone, no code ported.

Every value that the circular marks "not available" or reserved is left
out and named in ``absent``; a value at the top of its range stands for
that value or more, as the circular says. Each label here is
Radiolack's own short wording of the circular's codes; WMO's code
tables, which the circular names without giving, stay as their codes.
A message cut short, whose fixed part or announced waypoints its length
does not hold, or that places nothing, gives its line in the journal
alone; an area notice's sub-area that the circular does not allow there,
a reserved shape or a polyline without its point 0, is left out. The
shapes stay within the plugins' core's bounds (``GEOMETRY_SHAPES_MAX``,
``GEOMETRY_POINTS_MAX``): ten sub-areas at most, each 38 points at most.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from .ais_messages import AREA, ROUTE, SIGNAL, VESSEL, VTS, WEATHER, Bits, Fields, Report

SensorReader = Callable[[Fields, Report], None]     # a sensor report's data onto its site's report

WEATHER_APPLICATION = (1, 31)
EXTENDED_STATIC = (1, 24)
VTS_TARGETS = (1, 17)
TRAFFIC_SIGNAL = (1, 19)
SHIP_WEATHER = (1, 21)
TEXT_DESCRIPTION = (1, 29)
AREA_NOTICE = (1, 22)
ENVIRONMENTAL = (1, 26)
ROUTE_INFORMATION = (1, 27)
TEXT_TELEGRAM = (1, 0)
LEGACY_WEATHER = (1, 11)
LEGACY_VTS_TARGETS = (1, 16)
DANGEROUS_CARGO = (1, 25)
INLAND_DAC = 200                # Inland AIS's applications, which ``ais_inland`` reads
REGIONAL_DACS = frozenset({210, 219, 235, 248, 250, 316, 353, 366, 367})   # those that ``ais_regional`` reads

# Where an application's data begins, after the header and the DAC and FI.
DATA_START = 56

# FI 31's trends and precipitation, and the station's least length.
WEATHER_BITS = 360
TRENDS = {0: "Steady", 1: "Decreasing", 2: "Increasing"}
PRECIPITATION = {1: "Rain", 2: "Thunderstorm", 3: "Freezing rain", 4: "Mixed or ice", 5: "Snow"}

# FI 24: the SOLAS equipment, two bits each in this order, then the ice classes and the bunkers' answers.
SOLAS_EQUIPMENT = (
    "AIS class A", "ATA", "BNWAS", "ECDIS back-up", "ECDIS or paper charts", "Echo sounder",
    "Electronic plotting aid", "Emergency steering gear", "Position fixing system", "Gyro compass", "LRIT",
    "Magnetic compass", "NAVTEX", "Radar (ARPA)", "Radar (S-band)", "Radar (X-band)", "HF radio",
    "Inmarsat radio", "MF radio", "VHF radio", "Speed log (over ground)", "Speed log (through water)", "THD",
    "Track control", "VDR or S-VDR")
SOLAS_BITS = 52
ICE_CLASSES = {0: "Not classified", 1: "IACS PC 1", 2: "IACS PC 2", 3: "IACS PC 3", 4: "IACS PC 4",
               5: "IACS PC 5", 6: "IACS PC 6, FSICR IA Super, RS Arc5", 7: "IACS PC 7, FSICR IA, RS Arc4",
               8: "FSICR IB, RS Ice3", 9: "FSICR IC, RS Ice2", 10: "RS Ice1"}
LOADING = {1: "Laden", 2: "Ballast"}
EXTENDED_BITS = 360

# FI 17: what a target's identifier is, and a target's length.
TARGET_IDENTIFIERS = {0: "MMSI", 1: "IMO", 2: "Call sign", 3: "Other"}
TARGET_BITS = 120
TARGETS_MAX = 4

# FI 19: the signal station's services and the signals (Table 8.2), in Radiolack's words.
SIGNAL_SERVICE = {1: "Regular", 2: "Irregular"}
SIGNALS = {
    1: "IALA 1: all vessels stop or divert", 2: "IALA 2: do not proceed", 3: "IALA 3: proceed, one-way traffic",
    4: "IALA 4: proceed, two-way traffic", 5: "IALA 5: proceed on specific orders only",
    6: "IALA 2a: do not proceed, outside the main channel excepted",
    7: "IALA 5a: proceed on specific orders only, outside the main channel excepted",
    8: "Japan I: inbound only", 9: "Japan O: outbound only", 10: "Japan F: inbound and outbound",
    11: "Japan XI: shifting to I", 12: "Japan XO: shifting to O",
    13: "Japan X: do not proceed without the authority's direction"}
SIGNAL_BITS = 258

# FI 21: the ship's own variant's present weather, and both variants' least length.
PRESENT_WEATHER = {0: "Clear", 1: "Cloudy", 2: "Rain", 3: "Fog", 4: "Snow", 5: "Typhoon or hurricane",
                   6: "Monsoon", 7: "Thunderstorm"}
SHIP_WEATHER_BITS = 357
KNOTS_PER_M_S = 3600 / 1852
KELVIN = 273.15

TEXT_CHARACTERS = 161

# FI 22: the notice descriptions (Table 11.11), in Radiolack's words, and the message's parts.
NOTICES = {
    0: "Caution: marine mammals habitat", 1: "Caution: marine mammals, reduce speed",
    2: "Caution: marine mammals, stay clear", 3: "Caution: marine mammals, report sightings",
    4: "Caution: protected habitat, reduce speed", 5: "Caution: protected habitat, stay clear",
    6: "Caution: protected habitat, no fishing or anchoring", 7: "Caution: derelicts drifting",
    8: "Caution: traffic congestion", 9: "Caution: marine event", 10: "Caution: divers down",
    11: "Caution: swim area", 12: "Caution: dredge operations", 13: "Caution: survey operations",
    14: "Caution: underwater operation", 15: "Caution: seaplane operations",
    16: "Caution: fishery, nets in water", 17: "Caution: cluster of fishing vessels",
    18: "Caution: fairway closed", 19: "Caution: harbour closed", 20: "Caution: risk",
    21: "Caution: underwater vehicle operation", 23: "Environmental caution: storm front",
    24: "Environmental caution: hazardous sea ice", 25: "Environmental caution: storm warning",
    26: "Environmental caution: high wind", 27: "Environmental caution: high waves",
    28: "Environmental caution: restricted visibility", 29: "Environmental caution: strong currents",
    30: "Environmental caution: heavy icing", 32: "Restricted: fishing prohibited",
    33: "Restricted: no anchoring", 34: "Restricted: entry approval required",
    35: "Restricted: entry prohibited", 36: "Restricted: active military operating area",
    37: "Restricted: firing danger area", 38: "Restricted: drifting mines", 40: "Anchorage open",
    41: "Anchorage closed", 42: "Anchoring prohibited", 43: "Deep draft anchorage", 44: "Shallow draft anchorage",
    45: "Vessel transfer operations", 56: "Security alert, level 1", 57: "Security alert, level 2",
    58: "Security alert, level 3", 64: "Distress: vessel disabled and adrift", 65: "Distress: vessel sinking",
    66: "Distress: vessel abandoning ship", 67: "Distress: vessel requests medical assistance",
    68: "Distress: vessel flooding", 69: "Distress: vessel fire or explosion", 70: "Distress: vessel grounding",
    71: "Distress: vessel collision", 72: "Distress: vessel listing or capsizing", 73: "Distress: vessel under assault",
    74: "Distress: person overboard", 75: "Distress: SAR area", 76: "Distress: pollution response area",
    80: "Instruction: contact VTS here", 81: "Instruction: contact port administration here",
    82: "Instruction: do not proceed beyond here", 83: "Instruction: await instructions here",
    84: "Instruction: proceed here and await instructions", 85: "Instruction: clearance to berth",
    88: "Information: pilot boarding position", 89: "Information: icebreaker waiting area",
    90: "Information: places of refuge", 91: "Information: icebreakers' positions",
    92: "Information: response units' location", 93: "VTS active target", 94: "Rogue or suspicious vessel",
    95: "Vessel requests non-distress assistance", 96: "Chart feature: sunken vessel",
    97: "Chart feature: submerged object", 98: "Chart feature: semi-submerged object", 99: "Chart feature: shoal",
    100: "Chart feature: shoal due north", 101: "Chart feature: shoal due east", 102: "Chart feature: shoal due south",
    103: "Chart feature: shoal due west", 104: "Chart feature: channel obstruction",
    105: "Chart feature: reduced vertical clearance", 106: "Chart feature: bridge closed",
    107: "Chart feature: bridge partially open", 108: "Chart feature: bridge fully open",
    112: "Report from ship: icing", 114: "Report from ship: miscellaneous", 120: "Route: recommended",
    121: "Route: alternative", 122: "Route: recommended through ice", 125: "Other"}
NOTICE_CANCELLED = 126
AREA_HEADER_BITS = DATA_START + 55
SUBAREA_BITS = 87
SUBAREAS_MAX = 10
DURATION_UNDEFINED = 262_143
SCALES = (1, 10, 100, 1000)
CIRCLE_POINTS = 36
SECTOR_STEP_DEG = 10
CHAIN_POINTS = 4                # a polyline's or a polygon's points in one sub-area
EARTH_RADIUS_M = 6_371_008.8    # the mean radius, on which the outlines are computed

# FI 27: the senders, the routes' types (Table 13.1), and the message's parts.
ROUTE_SENDERS = {0: "Ship", 1: "Authority"}
ROUTE_TYPES = {1: "Mandatory route", 2: "Recommended route", 3: "Alternative route",
               4: "Recommended route through ice", 5: "Ship route plan"}
ROUTE_CANCELLED = 31
ROUTE_HEADER_BITS = DATA_START + 61
WAYPOINT_BITS = 55
WAYPOINTS_MAX = 16

# FI 26: the sensor reports' length and number, then their codes (Tables 12.5 to 12.16).
SENSOR_BITS = 112
SENSOR_REPORTS_MAX = 8
SENSOR_OWNERS = {0: "Unknown", 1: "Hydrographic office", 2: "Inland waterway authority", 3: "Coastal directorate",
                 4: "Meteorological service", 5: "Port authority", 6: "Coast guard"}
DATA_TIMEOUTS = {0: "None", 1: "10 min", 2: "1 h", 3: "6 h", 4: "12 h", 5: "24 h"}
SENSOR_DATA = {1: "Raw, real time", 2: "Real time, quality controlled", 3: "Predicted", 4: "Forecast",
               5: "Nowcast"}
LEVEL_TYPES = {0: "Relative to datum", 1: "Water depth"}
LEVEL_TRENDS = {0: "Increasing", 1: "Decreasing", 2: "Steady"}
DATUMS = {0: "MLLW", 1: "IGLD-85", 2: "Local river datum", 3: "Station datum", 4: "MHHW", 5: "MHW", 6: "MSL",
          7: "MLW", 8: "NGVD-29", 9: "NAVD-88", 10: "WGS 84", 11: "LAT", 12: "Pool", 13: "Gauge"}
SALINITY_TYPES = {0: "Measured", 1: "Calculated (PSS-78)", 2: "Calculated (other method)"}
SENSOR_PRECIPITATION = {0: "Rain", 1: "Snow", 2: "Rain and snow", 3: "Other"}
AIR_GAP_TRENDS = {0: "Steady", 1: "Rising", 2: "Falling"}

# FI 0: the acknowledgement's flag and the sequence number before the text, and the text's characters at most.
TELEGRAM_HEADER_BITS = 12
TELEGRAM_CHARACTERS = 154
# FI 11: the fields' end, its spare bits left to the sender.
LEGACY_WEATHER_BITS = DATA_START + 290
# FI 25 broadcast: its fields' end.
CARGO_BITS = DATA_START + 39


def read(bits: Bits, report: Report) -> None:
    """``report`` given what its application says, where this module,
    ``ais_inland`` for DAC 200 or ``ais_regional`` for a region's DAC,
    reads it; nothing more otherwise."""
    if report.application and report.application[0] == INLAND_DAC:
        from . import ais_inland     # imported here as it imports this module

        ais_inland.read(bits, report)
        return
    if report.application and report.application[0] in REGIONAL_DACS:
        from . import ais_regional   # imported here as it imports this module

        ais_regional.read(bits, report)
        return
    reader = _READERS.get(report.application) if report.application else None
    if reader is not None:
        reader(bits, report)


def _within(value: int, highest: int, scale: float = 1.0, lowest: int = 0) -> float | int | None:
    """``value`` times ``scale``, or None outside ``lowest`` to ``highest``."""
    if not lowest <= value <= highest:
        return None
    return value if scale == 1.0 else round(value * scale, 2)


def _position(report: Report, longitude: int, latitude: int, per_degree: float) -> None:
    """A position in units of ``per_degree``, kept only when both lie
    within the Earth's range, rounded as the other messages' positions."""
    longitude_deg, latitude_deg = longitude / per_degree, latitude / per_degree
    if abs(longitude_deg) <= 180 and abs(latitude_deg) <= 90:
        report.fields["latitude"] = round(latitude_deg, 5)
        report.fields["longitude"] = round(longitude_deg, 5)


def _day_time(day: int, hour: int, minute: int) -> str | None:
    """A day of the month and a time, or None where any is not available."""
    return f"day {day}, {hour:02d}:{minute:02d}" if 1 <= day <= 31 and hour < 24 and minute < 60 else None


def _weather(bits: Bits, report: Report) -> None:
    """FI 31, Table 1.1: the station's position and the time of its data,
    then each measure; a pressure of 799 hPa stands for 799 or less, and
    the visibility's most significant bit says that the equipment's
    range was reached, the reading a lower bound."""
    if bits.length < WEATHER_BITS:
        return
    report.family = WEATHER
    read = Fields(bits, DATA_START)
    longitude, latitude = read.signed(25), read.signed(24)
    _position(report, longitude, latitude, 60_000)
    if "latitude" in report.fields:
        report.station = f"{report.fields['latitude']:.5f} {report.fields['longitude']:.5f}"
    read.unsigned(1)            # the position's accuracy
    report.put("utc", _day_time(read.unsigned(5), read.unsigned(5), read.unsigned(6)))
    report.put("wind_speed_kt", _within(read.unsigned(7), 126))
    report.put("wind_gust_kt", _within(read.unsigned(7), 126))
    report.put("wind_from_deg", _within(read.unsigned(9), 359))
    report.put("wind_gust_from_deg", _within(read.unsigned(9), 359))
    report.put("air_temperature_c", _within(read.signed(11), 600, 0.1, -600))
    report.put("relative_humidity_pct", _within(read.unsigned(7), 100))
    report.put("dew_point_c", _within(read.signed(10), 500, 0.1, -200))
    pressure = read.unsigned(9)
    report.put("pressure_hpa", 799 + pressure if pressure <= 402 else None)
    report.put("pressure_tendency", TRENDS.get(read.unsigned(2)))
    _visibility(report, read.unsigned(8))
    level = read.unsigned(12)
    report.put("water_level_metres", round(level / 100 - 10, 2) if level <= 4000 else None)
    report.put("water_level_trend", TRENDS.get(read.unsigned(2)))
    report.put("current_speed_kt", _within(read.unsigned(8), 251, 0.1))
    report.put("current_direction_deg", _within(read.unsigned(9), 359))
    for number in (2, 3):
        report.put(f"current_{number}_speed_kt", _within(read.unsigned(8), 251, 0.1))
        report.put(f"current_{number}_direction_deg", _within(read.unsigned(9), 359))
        report.put(f"current_{number}_depth_metres", _within(read.unsigned(5), 30))
    for name in ("wave", "swell"):
        report.put(f"{name}_height_metres", _within(read.unsigned(8), 251, 0.1))
        report.put(f"{name}_period_s", _within(read.unsigned(6), 60))
        report.put(f"{name}_direction_deg", _within(read.unsigned(9), 359))
    report.put("sea_state", _within(read.unsigned(4), 12))
    report.put("water_temperature_c", _within(read.signed(10), 500, 0.1, -100))
    report.put("precipitation", PRECIPITATION.get(read.unsigned(3)))
    report.put("salinity_ppt", _within(read.unsigned(9), 501, 0.1))
    ice = read.unsigned(2)
    report.put("ice", bool(ice) if ice <= 1 else None)


def _visibility(report: Report, code: int) -> None:
    """A visibility in tenths of a nautical mile, its most significant
    bit the equipment's range reached; 127 not available."""
    report.put("visibility_nm", _within(code & 0x7F, 126, 0.1))
    report.put("visibility_beyond_range", bool(code >> 7) if code & 0x7F <= 126 else None)


def _extended_static(bits: Bits, report: Report) -> None:
    """FI 24, Table 4.1: the sender's air draught, ports of call, SOLAS
    equipment, ice class, power, VHF working channel, Lloyd's ship type,
    gross tonnage, loading, bunkers and persons on board. The air
    draught is read in 0.01 m steps, 0 not available, 81.91 m standing
    for that or more, as its 13 bits, the circular's range and FI 26's
    air draught say, where the circular's unit says 0.1 m (the owner's
    choice, 2026-12-17, as gpsd reads it)."""
    if bits.length < EXTENDED_BITS:
        return
    report.family = VESSEL
    read = Fields(bits, DATA_START)
    read.unsigned(10)           # the message linkage ID
    draught = read.unsigned(13)
    report.put("air_draught_metres", _centimetres(draught))
    for key in ("last_port", "next_port", "second_port"):
        report.put(key, bits.text(read.at, 5))
        read.at += 30
    statuses = [read.unsigned(2) for _ in SOLAS_EQUIPMENT]
    read.at += SOLAS_BITS - 2 * len(SOLAS_EQUIPMENT)
    for key, code in (("equipment_operational", 1), ("equipment_not_operational", 2)):
        names = [name for name, status in zip(SOLAS_EQUIPMENT, statuses, strict=True) if status == code]
        report.put(key, ", ".join(names) or None)
    report.put("ice_class", ICE_CLASSES.get(read.unsigned(4)))
    report.put("shaft_power_hp", _within(read.unsigned(18), 262_142))
    channel = read.unsigned(12)
    report.put("vhf_channel", channel or None)
    report.put("lloyds_type", bits.text(read.at, 7))
    read.at += 42
    report.put("gross_tonnage", _within(read.unsigned(18), 262_142))
    report.put("loading", LOADING.get(read.unsigned(2)))
    for key in ("heavy_fuel_oil", "light_fuel_oil", "diesel"):
        answer = read.unsigned(2)
        report.put(key, answer == 2 if answer in (1, 2) else None)
    report.put("bunker_tonnes", _within(read.unsigned(14), 16_382))
    persons = read.unsigned(13)
    report.put("persons_on_board", persons or None)


def _vts_targets(bits: Bits, report: Report) -> None:
    """FI 17, Tables 6.1 and 6.2, and FI 16 broadcast, laid out alike:
    up to four targets, each with what
    identifies it, its position, course, second of its report and speed;
    a target without a position left out, as the circular sends none."""
    count = min(TARGETS_MAX, (bits.length - DATA_START) // TARGET_BITS)
    for index in range(count):
        read = Fields(bits, DATA_START + index * TARGET_BITS)
        kind = read.unsigned(2)
        start = read.at
        read.at += 42
        identifier: int | str | None
        if kind in (0, 1):
            identifier = bits.unsigned(start, 42) or None
        else:
            identifier = bits.text(start, 7)
        read.unsigned(4)                    # spare
        target = Report(report.kind, report.mmsi)
        target.family = VTS
        latitude, longitude = read.signed(24), read.signed(25)
        _position(target, longitude, latitude, 60_000)
        if "latitude" not in target.fields:
            continue
        if kind in TARGET_IDENTIFIERS and identifier is not None:
            target.fields["target_identifier"] = (f"{identifier:09d}" if kind == 0 else str(identifier))
            target.fields["target_identifier_type"] = TARGET_IDENTIFIERS[kind]
            target.station = f"target {TARGET_IDENTIFIERS[kind]} {target.fields['target_identifier']}"
        else:
            target.station = f"target {index + 1}"
        target.put("course_deg", _within(read.unsigned(9), 359))
        target.put("second", _within(read.unsigned(6), 59))
        target.put("speed_kt", _within(read.unsigned(8), 254))
        report.targets.append(target)
    report.fields["targets"] = len(report.targets)


def _traffic_signal(bits: Bits, report: Report) -> None:
    """FI 19, Tables 8.1 and 8.2: the signal station's name and position,
    its service, the signal in service, and the next one with its time."""
    if bits.length < SIGNAL_BITS:
        return
    report.family = SIGNAL
    read = Fields(bits, DATA_START)
    read.unsigned(10)           # the message linkage ID
    report.put("name", bits.text(read.at, 20))
    read.at += 120
    longitude, latitude = read.signed(25), read.signed(24)
    _position(report, longitude, latitude, 60_000)
    if "latitude" in report.fields:
        report.station = f"{report.fields['latitude']:.5f} {report.fields['longitude']:.5f}"
    report.put("service", SIGNAL_SERVICE.get(read.unsigned(2)))
    report.put("signal", SIGNALS.get(read.unsigned(5)))
    hour, minute = read.unsigned(5), read.unsigned(6)
    report.put("next_shift", f"{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else None)
    report.put("next_signal", SIGNALS.get(read.unsigned(5)))


def _ship_weather(bits: Bits, report: Report) -> None:
    """FI 21, Tables 10.1 and 10.2: a ship's weather observation, in its
    own variant or WMO's, the station named after its sender."""
    if bits.length < SHIP_WEATHER_BITS:
        return
    report.family = WEATHER
    report.station = "observation"
    if bits.unsigned(DATA_START, 1) == 0:
        _ship_observation(bits, report)
    else:
        _wmo_observation(bits, report)


def _ship_observation(bits: Bits, report: Report) -> None:
    """Table 10.1: the place's name, position and time, then the present
    weather and the measures; a pressure of 799 hPa stands for 799 or
    less, and WMO's pressure tendency stays as its code (0 to 8)."""
    read = Fields(bits, DATA_START + 1)
    report.put("location", bits.text(read.at, 20))
    read.at += 120
    longitude, latitude = read.signed(25), read.signed(24)
    _position(report, longitude, latitude, 60_000)
    report.put("utc", _day_time(read.unsigned(5), read.unsigned(5), read.unsigned(6)))
    report.put("present_weather", PRESENT_WEATHER.get(read.unsigned(4)))
    _visibility(report, read.unsigned(8))
    report.put("relative_humidity_pct", _within(read.unsigned(7), 100))
    report.put("wind_speed_kt", _within(read.unsigned(7), 126))
    report.put("wind_from_deg", _within(read.unsigned(9), 359))
    pressure = read.unsigned(9)
    report.put("pressure_hpa", 799 + pressure if pressure <= 402 else None)
    report.put("pressure_tendency_code", _within(read.unsigned(4), 8))
    report.put("air_temperature_c", _within(read.signed(11), 600, 0.1, -600))
    report.put("water_temperature_c", _within(read.signed(10), 500, 0.1, -100))
    report.put("wave_period_s", _within(read.unsigned(6), 60))
    report.put("wave_height_metres", _within(read.unsigned(8), 251, 0.1))
    report.put("wave_direction_deg", _within(read.unsigned(9), 359))
    report.put("swell_height_metres", _within(read.unsigned(8), 251, 0.1))
    report.put("swell_direction_deg", _within(read.unsigned(9), 359))
    report.put("swell_period_s", _within(read.unsigned(6), 60))


def _knots(code: int, not_available: int, highest: int) -> float | None:
    """A speed in half metres a second, in knots, or None."""
    if code == not_available or code > highest:
        return None
    return round(code * 0.5 * KNOTS_PER_M_S, 1)


def _five_degrees(code: int) -> int | None:
    """A direction in five-degree steps, 1 to 72; 0, calm, and the
    others, not available, give None."""
    return code * 5 if 1 <= code <= 72 else None


def _wmo_observation(bits: Bits, report: Report) -> None:
    """Table 10.2, WMO's variant: its BUFR quantities in Radiolack's
    units (knots, degrees Celsius, kilometres, metres), WMO's code
    tables' values as their codes."""
    read = Fields(bits, DATA_START + 1)
    longitude, latitude = read.unsigned(16), read.unsigned(15)
    if longitude <= 36_000 and latitude <= 18_000:
        report.fields["latitude"] = round(latitude / 100 - 90, 5)
        report.fields["longitude"] = round(longitude / 100 - 180, 5)
    month, day, hour, minute = read.unsigned(4), read.unsigned(6), read.unsigned(5), read.unsigned(3)
    valid = 1 <= month <= 12 and 1 <= day <= 31 and hour <= 23 and minute <= 5
    report.put("utc", f"{month:02d}-{day:02d} {hour:02d}:{minute * 10:02d}" if valid else None)
    report.put("ship_course_deg", _five_degrees(read.unsigned(7)))      # 0, stopped, gives none
    report.put("ship_speed_kt", _knots(read.unsigned(5), 31, 30))
    report.put("ship_heading_deg", _five_degrees(read.unsigned(7)))
    pressure = read.unsigned(11)
    report.put("pressure_hpa", round(900 + pressure / 10, 1) if pressure <= 2000 else None)
    change = read.unsigned(10)
    report.put("pressure_change_hpa", round(change / 10 - 50, 1) if change <= 1000 else None)
    report.put("pressure_tendency_code", _within(read.unsigned(4), 8))
    report.put("wind_from_deg", _five_degrees(read.unsigned(7)))
    report.put("wind_speed_kt", _knots(read.unsigned(8), 255, 254))
    report.put("relative_wind_from_deg", _five_degrees(read.unsigned(7)))
    report.put("relative_wind_speed_kt", _knots(read.unsigned(8), 255, 254))
    report.put("wind_gust_kt", _knots(read.unsigned(8), 255, 254))
    report.put("wind_gust_from_deg", _five_degrees(read.unsigned(7)))
    temperature = read.unsigned(10)
    report.put("air_temperature_c", round(temperature / 10 + 223 - KELVIN, 2) if temperature <= 1000 else None)
    report.put("relative_humidity_pct", _within(read.unsigned(7), 100))
    sea = read.unsigned(9)
    report.put("water_temperature_c", round(sea / 10 + 268 - KELVIN, 2) if sea <= 500 else None)
    visibility = read.unsigned(6)
    report.put("visibility_km", round(visibility ** 2 * 13.073 / 1000, 2) if visibility <= 62 else None)
    report.put("present_weather_code", _within(read.unsigned(9), 510))
    report.put("past_weather_1_code", _within(read.unsigned(5), 30))
    report.put("past_weather_2_code", _within(read.unsigned(5), 30))
    cover = read.unsigned(4)
    report.put("cloud_cover_pct", cover * 10 if cover <= 10 else None)
    report.put("low_cloud_amount_code", _within(read.unsigned(4), 14))
    for layer in ("low", "middle", "high"):
        report.put(f"{layer}_cloud_type_code", _within(read.unsigned(6), 62))
    base = read.unsigned(7)
    report.put("cloud_base_metres", round(base ** 2 * 0.16) if base <= 125 else (2500 if base == 126 else None))
    report.put("wave_period_s", _within(read.unsigned(5), 30))
    report.put("wave_height_metres", _within(read.unsigned(6), 60, 0.5))
    for number, prefix in ((1, "swell"), (2, "swell_2")):
        direction = read.unsigned(6)
        report.put(f"{prefix}_direction_deg", direction * 10 if 1 <= direction <= 36 else None)
        report.put(f"{prefix}_period_s", _within(read.unsigned(5), 30))
        report.put(f"{prefix}_height_metres", _within(read.unsigned(6), 60, 0.5))
    report.put("ice_deposit_cm", _within(read.unsigned(7), 126))
    report.put("ice_accretion_rate_code", _within(read.unsigned(3), 6))
    report.put("ice_accretion_cause_code", _within(read.unsigned(3), 6))
    report.put("sea_ice_concentration_code", _within(read.unsigned(5), 30))
    report.put("ice_amount_code", _within(read.unsigned(4), 14))
    report.put("ice_situation_code", _within(read.unsigned(5), 30))
    report.put("ice_development_code", _within(read.unsigned(5), 30))
    bearing = read.unsigned(4)
    report.put("ice_edge_bearing_deg", bearing * 45 if 1 <= bearing <= 8 else None)


def _text_description(bits: Bits, report: Report) -> None:
    """FI 29, Table 14.1: up to 161 characters of text, after the message
    linkage ID, to the journal."""
    report.text = bits.text(DATA_START + 10, min(TEXT_CHARACTERS, (bits.length - DATA_START - 10) // 6))


def _text_telegram(bits: Bits, report: Report) -> None:
    """FI 0: the acknowledgement's flag, the sequence number, then up to
    154 characters of text, to the journal."""
    start = DATA_START + TELEGRAM_HEADER_BITS
    if bits.length < start:
        return
    report.text = bits.text(start, min(TELEGRAM_CHARACTERS, (bits.length - start) // 6))


def _offset(code: int, highest: int, lowest_value: float) -> float | None:
    """A code in tenths above ``lowest_value``, or None beyond ``highest``."""
    return round(code * 0.1 + lowest_value, 1) if code <= highest else None


def _legacy_weather(bits: Bits, report: Report) -> None:
    """FI 11: FI 31's measures in SN/Circ.236's older layout, its latitude
    first, its temperatures, dew point and water level as tenths above
    their lowest value, its pressure above 800 hPa."""
    if bits.length < LEGACY_WEATHER_BITS:
        return
    report.family = WEATHER
    read = Fields(bits, DATA_START)
    latitude, longitude = read.signed(24), read.signed(25)
    _position(report, longitude, latitude, 60_000)
    if "latitude" in report.fields:
        report.station = f"{report.fields['latitude']:.5f} {report.fields['longitude']:.5f}"
    report.put("utc", _day_time(read.unsigned(5), read.unsigned(5), read.unsigned(6)))
    report.put("wind_speed_kt", _within(read.unsigned(7), 126))
    report.put("wind_gust_kt", _within(read.unsigned(7), 126))
    report.put("wind_from_deg", _within(read.unsigned(9), 359))
    report.put("wind_gust_from_deg", _within(read.unsigned(9), 359))
    report.put("air_temperature_c", _offset(read.unsigned(11), 1200, -60))
    report.put("relative_humidity_pct", _within(read.unsigned(7), 100))
    report.put("dew_point_c", _offset(read.unsigned(10), 700, -20))
    pressure = read.unsigned(9)
    report.put("pressure_hpa", 800 + pressure if pressure <= 400 else None)
    report.put("pressure_tendency", TRENDS.get(read.unsigned(2)))
    report.put("visibility_nm", _within(read.unsigned(8), 250, 0.1))
    report.put("water_level_metres", _offset(read.unsigned(9), 400, -10))
    report.put("water_level_trend", TRENDS.get(read.unsigned(2)))
    report.put("current_speed_kt", _within(read.unsigned(8), 250, 0.1))
    report.put("current_direction_deg", _within(read.unsigned(9), 359))
    for number in (2, 3):
        report.put(f"current_{number}_speed_kt", _within(read.unsigned(8), 250, 0.1))
        report.put(f"current_{number}_direction_deg", _within(read.unsigned(9), 359))
        report.put(f"current_{number}_depth_metres", _within(read.unsigned(5), 30))
    for name in ("wave", "swell"):
        report.put(f"{name}_height_metres", _within(read.unsigned(8), 250, 0.1))
        report.put(f"{name}_period_s", _within(read.unsigned(6), 60))
        report.put(f"{name}_direction_deg", _within(read.unsigned(9), 359))
    report.put("sea_state", _within(read.unsigned(4), 12))
    report.put("water_temperature_c", _offset(read.unsigned(10), 600, -10))
    report.put("precipitation", PRECIPITATION.get(read.unsigned(3)))
    report.put("salinity_ppt", _within(read.unsigned(9), 500, 0.1))
    ice = read.unsigned(2)
    report.put("ice", bool(ice) if ice <= 1 else None)


def _dangerous_cargo(bits: Bits, report: Report) -> None:
    """FI 25 broadcast, as AIS-catcher reads it: a report's type, a class,
    a category and an identifier, each a raw code, and a quantity in
    tenths without its unit; an identifier or a quantity of 0 not
    available."""
    if bits.length < CARGO_BITS:
        return
    read = Fields(bits, DATA_START)
    report.put("cargo_report_code", read.unsigned(8))
    report.put("cargo_class_code", read.unsigned(4))
    report.put("cargo_category_code", read.unsigned(4))
    report.put("cargo_identifier_code", read.unsigned(13) or None)
    quantity = read.unsigned(10)
    report.put("cargo_quantity", round(quantity * 0.1, 1) if quantity else None)


def _start(read: Fields) -> str | None:
    """A month, day, hour and minute, read in that order, as a start's
    time, or None where any is not available."""
    month, day, hour, minute = read.unsigned(4), read.unsigned(5), read.unsigned(5), read.unsigned(6)
    if 1 <= month <= 12 and 1 <= day <= 31 and hour < 24 and minute < 60:
        return f"{month:02d}-{day:02d} {hour:02d}:{minute:02d}"
    return None


def _duration(code: int) -> int | None:
    """A duration in minutes, None where it is undefined."""
    return code if code != DURATION_UNDEFINED else None


def _destination(origin: list[float], bearing_deg: float, distance_m: float) -> list[float]:
    """The point ``distance_m`` from ``origin``, a latitude and a
    longitude, on the great circle that leaves it at ``bearing_deg``, on
    a sphere of the Earth's mean radius; its longitude within ±180°. A
    point that lands on a pole stays there, rounding kept within the
    arcsine's domain."""
    latitude, longitude = math.radians(origin[0]), math.radians(origin[1])
    bearing, angle = math.radians(bearing_deg), distance_m / EARTH_RADIUS_M
    sine = math.sin(latitude) * math.cos(angle) + math.cos(latitude) * math.sin(angle) * math.cos(bearing)
    end = math.asin(max(-1.0, min(1.0, sine)))
    east = longitude + math.atan2(math.sin(bearing) * math.sin(angle) * math.cos(latitude),
                                  math.cos(angle) - math.sin(latitude) * math.sin(end))
    return [round(math.degrees(end), 5), round((math.degrees(east) + 540) % 360 - 180, 5)]


def _arc(centre: list[float], radius_m: float, from_deg: int, sweep_deg: int) -> list[list[float]]:
    """The points of an arc around ``centre``, clockwise from
    ``from_deg`` over ``sweep_deg``, every ``SECTOR_STEP_DEG`` and at its
    ends."""
    steps = max(1, math.ceil(sweep_deg / SECTOR_STEP_DEG))
    return [_destination(centre, from_deg + sweep_deg * step / steps, radius_m) for step in range(steps + 1)]


def _area_notice(bits: Bits, report: Report) -> None:
    """FI 22, Tables 11.1 to 11.11: a notice, its start, duration, text
    and sub-areas. A cancellation names the notice that its message
    linkage ID gives; a notice without one is told by its first place."""
    if bits.length < AREA_HEADER_BITS:
        return
    report.family = AREA
    read = Fields(bits, DATA_START)
    linkage, code = read.unsigned(10), read.unsigned(7)
    start, duration = _start(read), read.unsigned(18)
    if code == NOTICE_CANCELLED or duration == 0:
        report.cancels = True
        report.station = f"notice {linkage}" if linkage else None
        return
    report.put("name", NOTICES.get(code))
    report.put("start_utc", start)
    report.put("duration_min", _duration(duration))
    count = min(SUBAREAS_MAX, (bits.length - AREA_HEADER_BITS) // SUBAREA_BITS)
    places: list[list[float]] = []
    texts: list[str] = []
    anchor: list[float] | None = None       # the point 0 of a polyline or a polygon that follows
    chain: dict[str, Any] | None = None     # the polyline or the polygon that a sub-area may go on
    chain_shape = -1
    for index in range(count):
        at = AREA_HEADER_BITS + index * SUBAREA_BITS
        shape = bits.unsigned(at, 3)
        if shape in (3, 4):
            if chain is None or chain_shape != shape:
                if anchor is None:
                    chain = None            # no point 0: the circular allows none
                    continue
                chain, chain_shape = {"kind": "line" if shape == 3 else "area", "points": [anchor]}, shape
                report.geometry.append(chain)
            _chain(bits, at, chain)
            anchor = None
            continue
        anchor = chain = None
        if shape == 5:
            texts.append(bits.text(at + 3, 14))
            continue
        if shape > 5:
            continue
        place = _sub_area(bits, at, shape, report)
        if place is not None:
            places.append(place)
            anchor = place if shape == 0 else None
    report.geometry = [each for each in report.geometry
                       if len(each["points"]) >= (2 if each["kind"] == "line" else 3)]
    text = " ".join(each for each in texts if each)
    if text:
        report.text = report.fields["text"] = text
    if places:
        report.fields["latitude"], report.fields["longitude"] = places[0]
        report.station = f"notice {linkage}" if linkage else f"notice {places[0][0]:.5f} {places[0][1]:.5f}"
    if not report.geometry:
        report.absent.append("geometry")


def _chain(bits: Bits, at: int, chain: dict[str, Any]) -> None:
    """A polyline's or a polygon's sub-area at ``at``: its points, each
    a bearing in half degrees and a distance from the one before, onto
    ``chain``, until one that the circular marks no point."""
    scale = SCALES[bits.unsigned(at + 3, 2)]
    for point in range(CHAIN_POINTS):
        angle, distance = bits.unsigned(at + 5 + 20 * point, 10), bits.unsigned(at + 15 + 20 * point, 10)
        if angle >= 720 or distance == 0:
            return
        chain["points"].append(_destination(chain["points"][-1], angle / 2, distance * scale))


def _sub_area(bits: Bits, at: int, shape: int, report: Report) -> list[float] | None:
    """A circle or point, a rectangle or a sector at ``at``: its outline
    onto ``report.geometry``, and its place, its centre or its south-west
    corner; None for a place beyond the Earth or a rotation that the
    circular reserves."""
    read = Fields(bits, at + 3)
    scale = SCALES[read.unsigned(2)]
    longitude, latitude = read.signed(25) / 60_000, read.signed(24) / 60_000
    if abs(longitude) > 180 or abs(latitude) > 90:
        return None
    place = [round(latitude, 5), round(longitude, 5)]
    read.unsigned(3)            # the precision
    if shape == 0:
        radius = read.unsigned(12) * scale
        if radius:
            report.geometry.append({"kind": "area", "points": _arc(place, radius, 0, 360)[:CIRCLE_POINTS]})
    elif shape == 1:
        east, north, orientation = read.unsigned(8) * scale, read.unsigned(8) * scale, read.unsigned(9)
        if orientation >= 360:
            return None
        corner = _destination(place, orientation + 90, east) if east else place
        if east and north:
            report.geometry.append({"kind": "area", "points": [
                place, corner, _destination(corner, orientation, north), _destination(place, orientation, north)]})
        elif east or north:
            report.geometry.append({"kind": "line", "points": [place, corner if east else
                                                               _destination(place, orientation, north)]})
    else:
        radius, left, right = read.unsigned(12) * scale, read.unsigned(9), read.unsigned(9)
        if left >= 360 or right >= 360:
            return None
        if radius:
            sweep = (right - left) % 360 or 360
            outline = _arc(place, radius, left, sweep)
            report.geometry.append({"kind": "area", "points": outline if sweep == 360 else [place, *outline]})
    return place


def _route(bits: Bits, report: Report) -> None:
    """FI 27, Tables 13.1 to 13.3: a route's sender, type, start,
    duration and waypoints. A cancellation names the route that its
    message linkage ID gives; a route without one is its sender's."""
    if bits.length < ROUTE_HEADER_BITS:
        return
    report.family = ROUTE
    read = Fields(bits, DATA_START)
    linkage, sender, kind = read.unsigned(10), read.unsigned(3), read.unsigned(5)
    start, duration, count = _start(read), read.unsigned(18), read.unsigned(5)
    station = f"route {linkage}" if linkage else "route"
    if kind == ROUTE_CANCELLED or duration == 0:
        report.cancels = True
        report.station = station
        return
    report.put("name", ROUTE_TYPES.get(kind))
    report.put("sender_class", ROUTE_SENDERS.get(sender))
    report.put("start_utc", start)
    report.put("duration_min", _duration(duration))
    _waypoints(bits, ROUTE_HEADER_BITS, count, report, station)


def _waypoints(bits: Bits, at: int, count: int, report: Report, station: str) -> None:
    """A route's ``count`` waypoints from ``at``, each a longitude and a
    latitude in ten-thousandths of a minute, drawn as a line, the route
    told as ``station``; nothing where none is, more than 16 are or the
    message is cut short."""
    if not 1 <= count <= WAYPOINTS_MAX or bits.length < at + count * WAYPOINT_BITS:
        return
    points = []
    for index in range(count):
        waypoint = Fields(bits, at + index * WAYPOINT_BITS)
        longitude, latitude = waypoint.signed(28) / 600_000, waypoint.signed(27) / 600_000
        if abs(longitude) <= 180 and abs(latitude) <= 90:
            points.append([round(latitude, 5), round(longitude, 5)])
    if not points:
        return
    report.fields["latitude"], report.fields["longitude"] = points[0]
    report.fields["waypoints"] = len(points)
    report.station = station
    if len(points) >= 2:
        report.geometry.append({"kind": "line", "points": points})
    else:
        report.absent.append("geometry")


def _environmental(bits: Bits, report: Report, readers: dict[int, SensorReader] | None = None) -> None:
    """FI 26, Tables 12.1 to 12.16: up to eight sensor reports, each read
    onto its site's report among ``report.targets`` by its type's reader
    among ``readers``, IMO's by default, a reserved type of report left
    out."""
    readers = _SENSOR_READERS if readers is None else readers
    report.family = WEATHER
    sites: dict[int, Report] = {}
    for index in range(min(SENSOR_REPORTS_MAX, (bits.length - DATA_START) // SENSOR_BITS)):
        read = Fields(bits, DATA_START + index * SENSOR_BITS)
        kind = read.unsigned(4)
        time = _day_time(read.unsigned(5), read.unsigned(5), read.unsigned(6))
        site = read.unsigned(7)
        reader = readers.get(kind)
        if reader is None:
            continue
        target = sites.get(site)
        if target is None:
            target = sites[site] = Report(report.kind, report.mmsi, WEATHER, station=f"site {site}")
            report.targets.append(target)
        target.put("utc", time)
        reader(read, target)
    report.fields["sites"] = len(sites)


def _description(target: Report, key: str, code: int) -> None:
    """A sensor's data description (Table 12.16) under ``key``, none
    where it gives no data or the sensor is not available."""
    target.put(key, SENSOR_DATA.get(code))


def _site_location(read: Fields, target: Report) -> None:
    """Table 12.5: the site's position, the sensor's altitude, owner and
    data timeout."""
    longitude, latitude = read.signed(28), read.signed(27)
    _position(target, longitude, latitude, 600_000)
    altitude = read.unsigned(11)
    target.put("sensor_altitude_metres", _within(altitude, 2001, 0.1))
    target.put("sensor_owner", SENSOR_OWNERS.get(read.unsigned(4)))
    target.put("data_timeout", DATA_TIMEOUTS.get(read.unsigned(3)))


def _station_id(read: Fields, target: Report) -> None:
    """Table 12.6: the station's name, its agency's reference."""
    target.put("name", read.bits.text(read.at, 14))


def _forecast_valid(read: Fields, target: Report, key: str) -> None:
    """A forecast's valid day and time under ``key``."""
    target.put(key, _day_time(read.unsigned(5), read.unsigned(5), read.unsigned(6)))


def _wind(read: Fields, target: Report) -> None:
    """Table 12.7: the wind and its forecast, in knots and degrees."""
    target.put("wind_speed_kt", _within(read.unsigned(7), 121))
    target.put("wind_gust_kt", _within(read.unsigned(7), 121))
    target.put("wind_from_deg", _within(read.unsigned(9), 359))
    target.put("wind_gust_from_deg", _within(read.unsigned(9), 359))
    _description(target, "wind_data", read.unsigned(3))
    target.put("wind_forecast_speed_kt", _within(read.unsigned(7), 121))
    target.put("wind_forecast_gust_kt", _within(read.unsigned(7), 121))
    target.put("wind_forecast_from_deg", _within(read.unsigned(9), 359))
    _forecast_valid(read, target, "wind_forecast_valid")
    target.put("wind_forecast_duration_min", read.unsigned(8) or None)


def _level(code: int) -> float | None:
    """A water level in 0.01 m steps, -32,768 not available."""
    return round(code / 100, 2) if code != -32_768 else None


def _water_level(read: Fields, target: Report) -> None:
    """Table 12.8: the water level, its trend and datum, and its forecast."""
    target.put("water_level_type", LEVEL_TYPES[read.unsigned(1)])
    target.put("water_level_metres", _level(read.signed(16)))
    target.put("water_level_trend", LEVEL_TRENDS.get(read.unsigned(2)))
    target.put("vertical_datum", DATUMS.get(read.unsigned(5)))
    _description(target, "water_level_data", read.unsigned(3))
    target.put("water_level_forecast_type", LEVEL_TYPES[read.unsigned(1)])
    target.put("water_level_forecast_metres", _level(read.signed(16)))
    _forecast_valid(read, target, "water_level_forecast_valid")
    target.put("water_level_forecast_duration_min", read.unsigned(8) or None)


def _current_speed(code: int) -> float | None:
    """A current's speed in 0.1 kt steps, 24.6 kt or more at 246."""
    return _within(code, 246, 0.1)


def _current_2d(read: Fields, target: Report) -> None:
    """Table 12.9: three currents' speed, direction and depth."""
    for prefix in ("current", "current_2", "current_3"):
        target.put(f"{prefix}_speed_kt", _current_speed(read.unsigned(8)))
        target.put(f"{prefix}_direction_deg", _within(read.unsigned(9), 359))
        target.put(f"{prefix}_depth_metres", _within(read.unsigned(9), 361))
    _description(target, "current_data", read.unsigned(3))


def _current_3d(read: Fields, target: Report) -> None:
    """Table 12.10: two currents' north, east and up components, and
    their depth."""
    for prefix in ("current", "current_2"):
        for part in ("north", "east", "up"):
            target.put(f"{prefix}_{part}_kt", _current_speed(read.unsigned(8)))
        target.put(f"{prefix}_depth_metres", _within(read.unsigned(9), 361))
    _description(target, "current_data", read.unsigned(3))


def _horizontal_current(read: Fields, target: Report) -> None:
    """Table 12.11: two currents read away from the sensor, their
    bearing and distance from it, speed, direction and depth."""
    for prefix in ("current", "current_2"):
        target.put(f"{prefix}_bearing_deg", _within(read.unsigned(9), 359))
        target.put(f"{prefix}_distance_metres", _within(read.unsigned(7), 121))
        target.put(f"{prefix}_speed_kt", _current_speed(read.unsigned(8)))
        target.put(f"{prefix}_direction_deg", _within(read.unsigned(9), 359))
        target.put(f"{prefix}_depth_metres", _within(read.unsigned(9), 361))


def _water_temperature(code: int, highest: int = 600) -> float | None:
    """A water temperature, its code over ten less ten degrees."""
    return round(code / 10 - 10, 1) if code <= highest else None


def _sea_state(read: Fields, target: Report) -> None:
    """Table 12.12: the swell, the sea state, the water's temperature,
    the waves and the salinity."""
    target.put("swell_height_metres", _within(read.unsigned(8), 246, 0.1))
    target.put("swell_period_s", _within(read.unsigned(6), 60))
    target.put("swell_direction_deg", _within(read.unsigned(9), 359))
    target.put("sea_state", _within(read.unsigned(4), 12))
    _description(target, "swell_data", read.unsigned(3))
    target.put("water_temperature_c", _water_temperature(read.unsigned(10)))
    target.put("water_temperature_depth_metres", _within(read.unsigned(7), 121, 0.1))
    _description(target, "water_temperature_data", read.unsigned(3))
    target.put("wave_height_metres", _within(read.unsigned(8), 246, 0.1))
    target.put("wave_period_s", _within(read.unsigned(6), 60))
    target.put("wave_direction_deg", _within(read.unsigned(9), 359))
    _description(target, "wave_data", read.unsigned(3))
    target.put("salinity_ppt", _within(read.unsigned(9), 501, 0.1))


def _salinity(read: Fields, target: Report) -> None:
    """Table 12.13: the water's temperature, conductivity, pressure and
    salinity."""
    target.put("water_temperature_c", _water_temperature(read.unsigned(10)))
    target.put("conductivity_sm", _within(read.unsigned(10), 701, 0.01))
    target.put("water_pressure_dbar", _within(read.unsigned(16), 60_001, 0.1))
    target.put("salinity_ppt", _within(read.unsigned(9), 501, 0.1))
    target.put("salinity_type", SALINITY_TYPES.get(read.unsigned(2)))
    _description(target, "salinity_data", read.unsigned(3))


def _sensor_weather(read: Fields, target: Report) -> None:
    """Table 12.14: the air's temperature, the precipitation, the
    visibility, the dew point, the pressure and the salinity; a pressure
    of 800 hPa stands for 800 or less, 1,201 for 1,201 or more."""
    target.put("air_temperature_c", _within(read.signed(11), 600, 0.1, -600))
    _description(target, "air_temperature_data", read.unsigned(3))
    target.put("precipitation", SENSOR_PRECIPITATION[read.unsigned(2)])
    target.put("visibility_nm", _within(read.unsigned(8), 241, 0.1))
    target.put("dew_point_c", _within(read.signed(10), 500, 0.1, -200))
    _description(target, "dew_point_data", read.unsigned(3))
    pressure = read.unsigned(9)
    target.put("pressure_hpa", 800 if pressure == 0 else 799 + pressure if pressure <= 402 else None)
    target.put("pressure_tendency", TRENDS.get(read.unsigned(2)))
    _description(target, "pressure_data", read.unsigned(3))
    target.put("salinity_ppt", _within(read.unsigned(9), 501, 0.1))


def _air_gap(read: Fields, target: Report) -> None:
    """Table 12.15: the air draught, the air gap, its trend and forecast,
    in 0.01 m steps."""
    target.put("air_draught_metres", _centimetres(read.unsigned(13)))
    target.put("air_gap_metres", _centimetres(read.unsigned(13)))
    target.put("air_gap_trend", AIR_GAP_TRENDS.get(read.unsigned(2)))
    target.put("air_gap_forecast_metres", _centimetres(read.unsigned(13)))
    _forecast_valid(read, target, "air_gap_forecast_valid")


def _centimetres(code: int) -> float | None:
    """A height in 0.01 m steps, 0 not available."""
    return round(code / 100, 2) if code else None


_SENSOR_READERS = {0: _site_location, 1: _station_id, 2: _wind, 3: _water_level, 4: _current_2d, 5: _current_3d,
                   6: _horizontal_current, 7: _sea_state, 8: _salinity, 9: _sensor_weather, 10: _air_gap}

_READERS = {WEATHER_APPLICATION: _weather, EXTENDED_STATIC: _extended_static, VTS_TARGETS: _vts_targets,
            TRAFFIC_SIGNAL: _traffic_signal, SHIP_WEATHER: _ship_weather, TEXT_DESCRIPTION: _text_description,
            AREA_NOTICE: _area_notice, ROUTE_INFORMATION: _route, ENVIRONMENTAL: _environmental,
            TEXT_TELEGRAM: _text_telegram, LEGACY_WEATHER: _legacy_weather, LEGACY_VTS_TARGETS: _vts_targets,
            DANGEROUS_CARGO: _dangerous_cargo}
