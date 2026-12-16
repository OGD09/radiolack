"""AIS's regional broadcasts (docs/design/plugins.md, AIS's decoding, pull
requests 6d-1 and 6d-2): message 8's data under a region's or a country's DAC,
each written from its table in IALA's collection of application specific
messages (www.iala.int/asm), which registers these as message 6 alone;
stations broadcast them in message 8 too, as gpsd's AIVDM page (1.58)
and AIS-catcher read them, and this module reads that broadcast alone,
an addressed message's content never read:

- the Saint Lawrence Seaway's messages, DAC 316 (Canada) or 366 (the
  United States), from its AIS Data Messaging Formats and
  Specifications as IALA's collection gives them: FI 1's weather
  station, wind, water level and water flow reports, each station an
  entity of its own under Weather by its seven characters' ID, its
  position on the map; FI 2's lockage order, the lock an entity under
  Traffic signals with the vessels that it will take, and its estimated
  lock times for one vessel, to the journal alone; FI 32's version, to
  the journal alone;
- the aids to navigation's monitoring data of the General Lighthouse
  Authorities of the United Kingdom and Ireland, DAC 235 and 250, FI 10,
  on the sending aid's own entity: its supply and analogue voltages,
  its RACON's, light's and health's states, its digital inputs and
  whether it is off position; DAC 366's FI 10, which IALA's collection
  does not list, read alike, as AIS-catcher reads it;
- a broadcast text under DAC 210, 248 and 353, FI 0, which no public
  table describes, read as IMO's FI 0, as AIS-catcher reads it;
- the US Coast Guard's messages, DAC 367 (6d-2), each from its own
  document in IALA's collection: the Geographic Notice (FI 22, version
  2), ES-RIS's FI 42 after a version of six bits, read and drawn by
  ``ais_inland`` with the same notices' table, a rectangle of no size
  the point 0 of a polyline; the Linked Text (FI 29, version 1), to the
  journal alone with the message linkage ID that it completes; the
  Environmental Message (FI 33, version 3), IMO's FI 26 with its own
  site location, 3D and horizontal currents, weather and air gap, and a
  second wind report; the Waterways Management message (FI 35), a
  lock's, gate's, bridge's or narrows' place and name and the vessels
  waiting there, by its message linkage ID, under Traffic signals, a
  vessel's name for its number to the journal alone; and the Lock
  Status Report (FI 19, version 0), under DAC 366 while in testing and
  367 once final, a lock or a chamber by its navigation unit ID under
  Traffic signals, the table's alone, as it sends no position;
- Denmark's intended route, DAC 219, FI 1, from its table in IALA's
  collection: the sender's route, its next waypoint's ETA and up to 16
  waypoints, drawn as FI 27's route is, none cancelling it.

The US Coast Guard's messages name their version: another is named in
the journal (``unexpected_version``) and left unread, as their usage
notes ask, a site location of another version alone among an
Environmental Message's reports.

Its fields and codes are the tables' facts, its labels Radiolack's own
short wording; every value that they mark not available is left out and
named in ``absent``. DAC 366's FI 10, the national texts' DACs and
which DACs carry each layout in message 8: the bits' layout taken from
AIS-catcher v0.71, commit 4257b45251e007bec56b2ec930ec997c8dc42c1e
(``JSONAIS.cpp``): the fields' widths, order and scales alone, no code
ported. The Seaway's tables give a wind speed of 1022 as
102.2 kn or more, a visibility of 254 as 25.4 km or more
(``visibility_beyond_range``) and the temperatures' ends likewise.
"""

from __future__ import annotations

from . import ais_inland
from .ais_applications import (DATA_START, DATA_TIMEOUTS, LEVEL_TYPES, SENSOR_OWNERS, SENSOR_PRECIPITATION, TRENDS,
                               _SENSOR_READERS, _air_gap, _current_speed, _day_time, _description, _environmental,
                               _level, _offset, _position, _start, _text_telegram, _water_temperature, _waypoints,
                               _within)
from .ais_messages import AREA, ROUTE, SIGNAL, WEATHER, Bits, Fields, Report

SEAWAY_DACS = (316, 366)
SEAWAY_STATIONS = frozenset((dac, 1) for dac in SEAWAY_DACS)
SEAWAY_LOCKS = frozenset((dac, 2) for dac in SEAWAY_DACS)
SEAWAY_VERSION = frozenset((dac, 32) for dac in SEAWAY_DACS)
ATON_MONITORING = frozenset((dac, 10) for dac in (235, 250, 366))
NATIONAL_TEXTS = frozenset((dac, 0) for dac in (210, 248, 353))
USCG_DAC = 367
USCG_NOTICE = (USCG_DAC, 22)
LINKED_TEXT = (USCG_DAC, 29)
USCG_ENVIRONMENTAL = (USCG_DAC, 33)
WATERWAYS = (USCG_DAC, 35)
LOCK_STATUS = frozenset((dac, 19) for dac in (366, USCG_DAC))  # 366 while in testing, 367 once final
INTENDED_ROUTE = (219, 1)
DACS = frozenset(dac for dac, _ in SEAWAY_STATIONS | SEAWAY_LOCKS | ATON_MONITORING | NATIONAL_TEXTS | LOCK_STATUS
                 | {USCG_NOTICE, LINKED_TEXT, USCG_ENVIRONMENTAL, WATERWAYS, INTENDED_ROUTE})

# The Seaway's messages: two reserved bits and the message's identifier, then its reports.
SEAWAY_REPORTS_AT = DATA_START + 8
WEATHER_STATION, WIND, WATER_LEVEL, WATER_FLOW = 1, 2, 3, 6
REPORT_BITS = {WEATHER_STATION: 192, WIND: 144, WATER_LEVEL: 144, WATER_FLOW: 144}
REPORTS_MAX = {WEATHER_STATION: 4, WIND: 6, WATER_LEVEL: 6, WATER_FLOW: 6}
SEAWAY_DATUMS = {0: "MLLW", 1: "IGLD-85"}
WIND_HIGHEST = 1022             # 102.2 kn or more
TEMPERATURE_UNKNOWN = -512
VISIBILITY_BEYOND = 254         # 25.4 km or more
LOCKAGE_ORDER, LOCK_TIMES = 1, 2
LOCK_BITS = DATA_START + 8 + 120
SCHEDULE_BITS = 120
SCHEDULES_MAX = 6
LOCK_TIMES_BITS = DATA_START + 8 + 342
DIRECTIONS = {0: "down", 1: "up"}
VERSION_BITS = DATA_START + 8 + 16

# GLA's monitoring data: the voltages in 0.05 V steps, 0 not used, and the states of message 21's status bits.
MONITORING_BITS = DATA_START + 44
VOLT_STEP = 0.05
RACONS = {0: "Not installed", 1: "Not monitored", 2: "Operational", 3: "Error"}
LIGHTS = {0: "None or not monitored", 1: "On", 2: "Off", 3: "Error"}
HEALTH = {0: "Good", 1: "Alarm"}

# The US Coast Guard's: each message's version that its table gives, its others named and left unread.
NOTICE_VERSION = 2
LINKED_TEXT_VERSION = 1
SITE_VERSION = 3
PLACE_VERSION = 2
LOCK_STATUS_VERSION = 0
# The Linked Text's characters at most, after its version and message linkage ID.
LINKED_TEXT_AT = DATA_START + 16
LINKED_TEXT_CHARACTERS = 160
# The Environmental Message's codes where they differ from IMO's FI 26, and its wind's forecast time (Table 18).
USCG_OWNERS = {**SENSOR_OWNERS, 5: "State or port authority", 7: "Navy", 8: "Energy or environmental agency",
               9: "Transport agency", 10: "Academic or research", 11: "Private or commercial",
               12: "Marine exchange or port service", 13: "Geological survey", 14: "Other"}
USCG_TIMEOUTS = {**DATA_TIMEOUTS, 6: "5 min"}
USCG_PRECIPITATION = {**SENSOR_PRECIPITATION, 3: "None"}
DEW_POINT_BEYOND = {702: -20.0, 703: 50.0}     # below -20 °C, above 50 °C
AVERAGING_LONGEST = 61                          # more than 60 min
# The Waterways Management message: its header, types, subtypes and vessels (Release 2c).
WATERWAY_HEADER_BITS = DATA_START + 16
WATERWAY_TYPES = {0: "Lock", 1: "Gate", 2: "Narrows", 3: "Bridge", 4: "Restricted channel",
                  5: "Estimated arrival times", 6: "Assigned arrival times", 7: "Traffic advisory",
                  8: "Cleared to proceed", 9: "Not cleared to proceed", 10: "Proceed to berth", 11: "Proceed to",
                  12: "Vessels awaiting lockage", 13: "Ice convoy"}
VESSEL_LIST, WATERWAY_PLACE, VESSEL_NAME = 0, 1, 2
WATERWAY_VESSEL_BITS = 56
WATERWAY_VESSELS_MAX = 7
PLACE_BITS = WATERWAY_HEADER_BITS + 73
PLACE_CHARACTERS = 35
VESSEL_NAME_BITS = WATERWAY_HEADER_BITS + 13
VESSEL_NAME_CHARACTERS = 35
UNKNOWN_MMSI = 1_000_000_000    # beyond MMSIs: an entry that is no vessel's, or a vessel by its number
MMSI_ENTRIES = {UNKNOWN_MMSI: "additional lockage", UNKNOWN_MMSI + 1: "vessel without AIS",
                UNKNOWN_MMSI + 2: "ice or debris"}
VESSEL_NUMBERS = range(3, 1024)
LOCKAGE_STATES = {0: "in the lock", 1: "at the check-in point"}
LOCKAGE_DIRECTIONS = {0: "up", 1: "down"}
LOCKAGE_TYPES = {1: "open pass", 2: "fast double", 3: "jackknife", 4: "knockout", 5: "navigable pass",
                 6: "straight", 7: "barge transfer", 8: "setover", 9: "other"}
VESSEL_DESCRIPTORS = {0: "Name", 1: "IMO number", 2: "State number", 7: "Other"}
# The Lock Status Report (version 0): its length and codes.
LOCK_STATUS_BITS = DATA_START + 216
LOCK_STATES = {1: "Operating normally", 2: "Limited operation", 3: "Closed"}
STOPPAGES = {1: "Weather", 2: "Accident or grounding", 3: "Operations", 4: "Environmental",
             5: "Equipment or maintenance", 6: "Low water", 7: "Ice in the lock", 8: "River current or outdraft",
             9: "Flood", 10: "Tow malfunction or interference", 11: "Debris in the lock",
             12: "Bridge or other structure", 13: "Long-term maintenance", 14: "Other"}
LOCKING_INSTRUCTIONS = {1: "None", 2: "Report to the lockmaster", 3: "Navigable pass", 4: "Open pass"}
LOCK_WEATHER = {1: "Blowing snow or dust", 2: "Cloudy", 3: "Drizzle", 4: "Fair", 5: "Fog or haze",
                6: "Partly cloudy", 7: "Rain", 8: "Showers", 9: "Snow", 10: "Thunderstorms"}
# Denmark's intended route: its ETA, duration and number of waypoints before them.
INTENDED_ROUTE_BITS = DATA_START + 43


def read(bits: Bits, report: Report) -> None:
    """``report`` given what its regional application says, where this
    module reads it; nothing more otherwise."""
    application = report.application
    if application in SEAWAY_STATIONS:
        _seaway_stations(bits, report)
    elif application in SEAWAY_LOCKS:
        _seaway_locks(bits, report)
    elif application in SEAWAY_VERSION:
        _seaway_version(bits, report)
    elif application in ATON_MONITORING:
        _aton_monitoring(bits, report)
    elif application in NATIONAL_TEXTS:
        _text_telegram(bits, report)
    elif application == USCG_NOTICE:
        _uscg_notice(bits, report)
    elif application == LINKED_TEXT:
        _linked_text(bits, report)
    elif application == USCG_ENVIRONMENTAL:
        _environmental(bits, report, USCG_SENSOR_READERS)
    elif application == WATERWAYS:
        _waterways(bits, report)
    elif application in LOCK_STATUS:
        _lock_status(bits, report)
    elif application == INTENDED_ROUTE:
        _intended_route(bits, report)


def _versioned(read: Fields, width: int, expected: int, report: Report) -> bool:
    """Whether the version that ``read`` reads next, ``width`` bits, is
    the one that its table gives; another named as
    ``unexpected_version``, and what follows it left unread, as the US
    Coast Guard's usage notes ask."""
    version = read.unsigned(width)
    if version != expected:
        report.fields["unexpected_version"] = version
    return version == expected


def _seaway_kind(bits: Bits) -> int:
    """A Seaway message's identifier, after its two reserved bits."""
    return bits.unsigned(DATA_START + 2, 6) if bits.length >= DATA_START + 8 else 0


def _temperature(code: int) -> float | None:
    """A temperature in 0.1 °C steps, -512 not available."""
    return round(code * 0.1, 1) if code != TEMPERATURE_UNKNOWN else None


def _seaway_stations(bits: Bits, report: Report) -> None:
    """FI 1: the weather station (1), wind (2), water level (3) or water
    flow (6) reports, each onto its station's report among
    ``report.targets``; another identifier left unread."""
    kind = _seaway_kind(bits)
    size = REPORT_BITS.get(kind)
    count = min(REPORTS_MAX[kind], (bits.length - SEAWAY_REPORTS_AT) // size) if size else 0
    if count <= 0:
        return
    report.family = WEATHER
    for index in range(count):
        read = Fields(bits, SEAWAY_REPORTS_AT + index * size)
        target = Report(report.kind, report.mmsi, WEATHER)
        target.put("utc", _start(read))
        station = bits.text(read.at, 7)
        read.at += 42
        _position(target, read.signed(25), read.signed(24), 60_000)
        if station is None and "latitude" not in target.fields:
            continue
        target.station = f"seaway {station}" if station else \
            f"seaway {target.fields['latitude']:.5f} {target.fields['longitude']:.5f}"
        target.put("name", station)
        if kind == WEATHER_STATION:
            _wind(read, target)
            target.put("pressure_hpa", _within(read.unsigned(14), 16_382, 0.1))
            target.put("air_temperature_c", _temperature(read.signed(10)))
            target.put("dew_point_c", _temperature(read.signed(10)))
            visibility = read.unsigned(8)
            target.put("visibility_km", _within(visibility, VISIBILITY_BEYOND, 0.1))
            if visibility == VISIBILITY_BEYOND:
                target.fields["visibility_beyond_range"] = True
            target.put("water_temperature_c", _temperature(read.signed(10)))
        elif kind == WIND:
            _wind(read, target)
        elif kind == WATER_LEVEL:
            target.put("water_level_type", LEVEL_TYPES[read.unsigned(1)])
            target.put("water_level_metres", _level(read.signed(16)))
            target.put("vertical_datum", SEAWAY_DATUMS.get(read.unsigned(2)))
        else:
            target.put("water_flow_m3_s", _within(read.unsigned(14), 16_382))
        report.targets.append(target)
    report.fields["stations"] = len(report.targets)


def _wind(read: Fields, target: Report) -> None:
    """A Seaway report's wind: its mean speed and gusts in 0.1 kt steps,
    and the direction that it comes from."""
    target.put("wind_speed_kt", _within(read.unsigned(10), WIND_HIGHEST, 0.1))
    target.put("wind_gust_kt", _within(read.unsigned(10), WIND_HIGHEST, 0.1))
    target.put("wind_from_deg", _within(read.unsigned(9), 359))


def _seaway_locks(bits: Bits, report: Report) -> None:
    """FI 2: a lock's lockage order (1), the lock by its ID and position
    with up to six vessels, each its direction and ETA; or one vessel's
    estimated lock times (2), to the journal alone."""
    kind = _seaway_kind(bits)
    if kind == LOCKAGE_ORDER and bits.length >= LOCK_BITS:
        read = Fields(bits, DATA_START + 8)
        report.family = SIGNAL
        report.put("utc", _start(read))
        lock = bits.text(read.at, 7)
        read.at += 42
        _position(report, read.signed(25), read.signed(24), 60_000)
        if lock is None:
            return
        report.station = f"lock {lock}"
        report.fields["name"] = f"Lock {lock}"
        order = []
        for index in range(min(SCHEDULES_MAX, (bits.length - LOCK_BITS) // SCHEDULE_BITS)):
            at = LOCK_BITS + index * SCHEDULE_BITS
            vessel = bits.text(at, 15)
            if vessel is None:
                continue
            eta = _start(Fields(bits, at + 91))
            order.append(" ".join(part for part in (vessel, DIRECTIONS[bits.unsigned(at + 90, 1)], eta) if part))
        report.put("lockage_order", "; ".join(order) or None)
    elif kind == LOCK_TIMES and bits.length >= LOCK_TIMES_BITS:
        read = Fields(bits, DATA_START + 8)
        report.put("utc", _start(read))
        for key, eta_key in (("vessel", None), ("last_location", "last_ata_utc"), ("first_lock", "first_lock_eta_utc"),
                             ("second_lock", "second_lock_eta_utc"), ("delayed_at", None)):
            report.put(key, bits.text(read.at, 15 if key == "vessel" else 7))
            read.at += 90 if key == "vessel" else 42
            if eta_key is not None:
                report.put(eta_key, _start(read))


def _seaway_version(bits: Bits, report: Report) -> None:
    """FI 32: the version of the Seaway's messages, to the journal
    alone."""
    if _seaway_kind(bits) == 1 and bits.length >= VERSION_BITS:
        report.fields["seaway_version"] = f"{bits.unsigned(DATA_START + 8, 8)}.{bits.unsigned(DATA_START + 16, 8)}"


def _aton_monitoring(bits: Bits, report: Report) -> None:
    """FI 10: an aid to navigation's monitoring data, its own: the
    voltages, its RACON's, light's and health's states, the digital
    inputs that are on and whether it is off position."""
    if bits.length < MONITORING_BITS:
        return
    read = Fields(bits, DATA_START)
    for key in ("supply_volts", "analogue_1_volts", "analogue_2_volts"):
        code = read.unsigned(10)
        report.put(key, round(code * VOLT_STEP, 2) if code else None)
    report.fields["racon"] = RACONS[read.unsigned(2)]
    report.fields["light"] = LIGHTS[read.unsigned(2)]
    report.fields["aton_health"] = HEALTH[read.unsigned(1)]
    inputs = read.unsigned(8)
    report.fields["inputs_on"] = ", ".join(str(bit) for bit in range(8) if inputs >> bit & 1) or "None"
    report.fields["off_position"] = bool(read.unsigned(1))


def _uscg_notice(bits: Bits, report: Report) -> None:
    """The Geographic Notice (FI 22, version 2): ES-RIS's FI 42 after a
    version of six bits, read and drawn as that one is."""
    if bits.length < ais_inland.NOTICE_HEADER_BITS:
        return
    report.family = AREA
    if _versioned(Fields(bits, DATA_START), 6, NOTICE_VERSION, report):
        ais_inland.notice(bits, report)


def _linked_text(bits: Bits, report: Report) -> None:
    """The Linked Text (FI 29, version 1): up to 160 characters that
    another of the sender's messages, by its message linkage ID, calls
    for, to the journal alone."""
    read = Fields(bits, DATA_START)
    if bits.length < LINKED_TEXT_AT or not _versioned(read, 6, LINKED_TEXT_VERSION, report):
        return
    report.put("linkage_id", read.unsigned(10) or None)
    report.text = bits.text(LINKED_TEXT_AT, LINKED_TEXT_CHARACTERS)


def _uscg_site(read: Fields, target: Report) -> None:
    """Table 5: the site's position, the sensor's altitude, from 200 m
    below to 200 m above, its owner and data timeout, after the
    message's version."""
    if not _versioned(read, 6, SITE_VERSION, target):
        return
    _position(target, read.signed(28), read.signed(27), 600_000)
    read.unsigned(3)            # the precision
    target.put("sensor_altitude_metres", _within(read.signed(12), 2001, 0.1, -2000))
    target.put("sensor_owner", USCG_OWNERS.get(read.unsigned(4)))
    target.put("data_timeout", USCG_TIMEOUTS.get(read.unsigned(3)))


def _uscg_current_3d(read: Fields, target: Report) -> None:
    """Table 11: two currents' north, east and up components, signed, in
    0.1 kt steps, and their depth."""
    for prefix in ("current", "current_2"):
        for part in ("north", "east", "up"):
            target.put(f"{prefix}_{part}_kt", _within(read.signed(9), 251, 0.1, -251))
        target.put(f"{prefix}_depth_metres", _within(read.unsigned(9), 361))
    _description(target, "current_data", read.unsigned(3))


def _uscg_horizontal_current(read: Fields, target: Report) -> None:
    """Table 12: one bearing from the sensor, then two currents' distance
    along it, speed, direction and depth."""
    target.put("current_bearing_deg", _within(read.unsigned(9), 359))
    for prefix in ("current", "current_2"):
        target.put(f"{prefix}_distance_metres", _within(read.unsigned(9), 361))
        target.put(f"{prefix}_speed_kt", _current_speed(read.unsigned(8)))
        target.put(f"{prefix}_direction_deg", _within(read.unsigned(9), 359))
        target.put(f"{prefix}_depth_metres", _within(read.unsigned(9), 361))
    _description(target, "current_data", read.unsigned(3))


def _uscg_weather(read: Fields, target: Report) -> None:
    """Table 16: IMO's weather report, but for no precipitation's code
    and the dew point in tenths above -20 °C, unsigned, its ends standing
    for below and above."""
    target.put("air_temperature_c", _within(read.signed(11), 600, 0.1, -600))
    _description(target, "air_temperature_data", read.unsigned(3))
    target.put("precipitation", USCG_PRECIPITATION[read.unsigned(2)])
    target.put("visibility_nm", _within(read.unsigned(8), 241, 0.1))
    dew_point = read.unsigned(10)
    target.put("dew_point_c", DEW_POINT_BEYOND.get(dew_point, _offset(dew_point, 700, -20)))
    _description(target, "dew_point_data", read.unsigned(3))
    pressure = read.unsigned(9)
    target.put("pressure_hpa", 800 if pressure == 0 else 799 + pressure if pressure <= 402 else None)
    target.put("pressure_tendency", TRENDS.get(read.unsigned(2)))
    _description(target, "pressure_data", read.unsigned(3))
    target.put("salinity_ppt", _within(read.unsigned(9), 501, 0.1))


def _uscg_air_gap(read: Fields, target: Report) -> None:
    """Table 17: IMO's air gap report and its data's description."""
    _air_gap(read, target)
    _description(target, "air_gap_data", read.unsigned(3))


def _uscg_wind(read: Fields, target: Report) -> None:
    """Table 18, the wind's second version: the wind, its averaging time
    and its forecast, valid at an hour and minute."""
    target.put("wind_speed_kt", _within(read.unsigned(7), 121))
    target.put("wind_gust_kt", _within(read.unsigned(7), 121))
    target.put("wind_from_deg", _within(read.unsigned(9), 359))
    target.put("wind_averaging_min", _within(read.unsigned(6), AVERAGING_LONGEST, lowest=1))
    _description(target, "wind_data", read.unsigned(3))
    target.put("wind_forecast_speed_kt", _within(read.unsigned(7), 121))
    target.put("wind_forecast_gust_kt", _within(read.unsigned(7), 121))
    target.put("wind_forecast_from_deg", _within(read.unsigned(9), 359))
    hour, minute = read.unsigned(5), read.unsigned(6)
    target.put("wind_forecast_valid", f"{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else None)
    target.put("wind_forecast_duration_min", read.unsigned(8) or None)


# The Environmental Message's (FI 33, version 3) readers: IMO's FI 26's where its tables are the same.
USCG_SENSOR_READERS = {**_SENSOR_READERS, 0: _uscg_site, 5: _uscg_current_3d, 6: _uscg_horizontal_current,
                       9: _uscg_weather, 10: _uscg_air_gap, 11: _uscg_wind}


def _waterways(bits: Bits, report: Report) -> None:
    """The Waterways Management message (FI 35): by its message linkage
    ID, a place's position and name (subtype 1, version 2) and the
    vessels at a lock, a bridge or a narrows (subtype 0), the same entity
    under Traffic signals; a vessel's name for its number (subtype 2) to
    the journal alone."""
    if bits.length < WATERWAY_HEADER_BITS:
        return
    report.family = SIGNAL
    read = Fields(bits, DATA_START)
    linkage, kind, subtype = read.unsigned(10), read.unsigned(4), read.unsigned(2)
    report.put("waterway", WATERWAY_TYPES.get(kind))
    if subtype == WATERWAY_PLACE:
        if bits.length < PLACE_BITS or not _versioned(read, 6, PLACE_VERSION, report):
            return
        _position(report, read.signed(28), read.signed(27), 600_000)
        read.at += 12           # the precision and the orientation
        report.put("name", bits.text(read.at, PLACE_CHARACTERS))
        if "latitude" in report.fields:
            report.station = f"waterway {linkage}" if linkage else \
                f"waterway {report.fields['latitude']:.5f} {report.fields['longitude']:.5f}"
    elif subtype == VESSEL_LIST:
        count = min(WATERWAY_VESSELS_MAX, (bits.length - WATERWAY_HEADER_BITS) // WATERWAY_VESSEL_BITS)
        vessels = [_waterway_vessel(Fields(bits, WATERWAY_HEADER_BITS + index * WATERWAY_VESSEL_BITS))
                   for index in range(count)]
        report.put("waterway_vessels", "; ".join(each for each in vessels if each) or None)
        if linkage:
            report.station = f"waterway {linkage}"
    elif subtype == VESSEL_NAME and bits.length >= VESSEL_NAME_BITS:
        report.put("waterway_vessel", read.unsigned(10))
        report.put("vessel_descriptor", VESSEL_DESCRIPTORS.get(read.unsigned(3)))
        report.put("vessel", bits.text(read.at, VESSEL_NAME_CHARACTERS))


def _waterway_vessel(read: Fields) -> str | None:
    """One vessel of a waterway's list: its MMSI, or what stands in its
    place, its direction, state, chamber, lockage and time; None where
    the list says that no vessel is."""
    mmsi = read.unsigned(30)
    time = _day_time(read.unsigned(5), read.unsigned(5), read.unsigned(6))
    state, chamber = read.unsigned(2), read.unsigned(3)
    direction, lockage = read.unsigned(1), read.unsigned(4)
    if mmsi == 0:
        return None
    if mmsi in MMSI_ENTRIES:
        who = MMSI_ENTRIES[mmsi]
    elif mmsi - UNKNOWN_MMSI in VESSEL_NUMBERS:
        who = f"vessel {mmsi - UNKNOWN_MMSI}"
    else:
        who = f"{mmsi:09d}"
    parts = [f"{who} {LOCKAGE_DIRECTIONS[direction]}", LOCKAGE_STATES.get(state),
             f"chamber {chamber}" if chamber else None, LOCKAGE_TYPES.get(lockage), time]
    return ", ".join(part for part in parts if part)


def _lock_status(bits: Bits, report: Report) -> None:
    """The Lock Status Report (FI 19, version 0): a lock or chamber by
    its navigation unit ID, without a position, under Traffic signals:
    its state, stoppage, instructions, queues and waits, pools, weather,
    and the stoppage planned and its end. Its pools' 24-hour changes
    read in 0.1 m steps, as their range in metres says, where the table's
    text also names feet."""
    if bits.length < LOCK_STATUS_BITS:
        return
    report.family = SIGNAL
    read = Fields(bits, DATA_START)
    if not _versioned(read, 3, LOCK_STATUS_VERSION, report):
        return
    read.at += 10               # the message linkage ID, which links the lock to a Waterways Management message
    place, unit = bits.text(read.at, 3), bits.text(read.at + 18, 4)
    read.at += 42
    if unit is None:
        return
    report.station = f"lock {unit}"
    report.fields["name"] = f"Lock {unit}"
    report.put("locode_place", place)
    hour, minute = read.unsigned(5), read.unsigned(6)
    report.put("utc", f"{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else None)
    report.put("lock_status", LOCK_STATES.get(read.unsigned(3)))
    report.put("stoppage", STOPPAGES.get(read.unsigned(4)))
    report.put("locking_instructions", LOCKING_INSTRUCTIONS.get(read.unsigned(6)))
    for direction in ("up", "down"):
        report.put(f"vessels_waiting_{direction}", _within(read.unsigned(4), 14))
        report.put(f"waiting_{direction}_min", _within(read.unsigned(8), 241))
    report.put("lockage_min", _within(read.unsigned(8), 240))
    for pool in ("upper", "lower"):
        report.put(f"{pool}_pool_metres", _within(read.unsigned(12), 4091, 0.1, 1))
        report.put(f"{pool}_pool_change_metres", _within(read.signed(8), 126, 0.1, -126))
    report.put("air_temperature_c", _within(read.signed(11), 600, 0.1, -600))
    report.put("water_temperature_c", _water_temperature(read.unsigned(10)))
    report.put("conditions", LOCK_WEATHER.get(read.unsigned(4)))
    report.put("stoppage_from_utc", _start(read))
    report.put("full_operation_utc", _start(read))


def _intended_route(bits: Bits, report: Report) -> None:
    """Denmark's intended route (DAC 219, FI 1): the sender's own route,
    its ETA at its next waypoint, its duration and up to 16 waypoints,
    drawn as a line; none cancelling it."""
    if bits.length < INTENDED_ROUTE_BITS:
        return
    report.family = ROUTE
    read = Fields(bits, DATA_START)
    eta, duration, count = _start(read), read.unsigned(18), read.unsigned(5)
    if count == 0:
        report.cancels = True
        report.station = "intended route"
        return
    report.fields["name"] = "Intended route"
    report.put("waypoint_eta", eta)
    report.put("duration_min", duration or None)
    _waypoints(bits, INTENDED_ROUTE_BITS, count, report, "intended route")
