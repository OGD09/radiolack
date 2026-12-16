"""AIS's regional broadcasts (docs/design/plugins.md, AIS's decoding, pull
request 6d-1): message 8's data under a region's or a country's DAC,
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
  table describes, read as IMO's FI 0, as AIS-catcher reads it.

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

from .ais_applications import DATA_START, LEVEL_TYPES, _level, _position, _start, _text_telegram, _within
from .ais_messages import SIGNAL, WEATHER, Bits, Fields, Report

SEAWAY_DACS = (316, 366)
SEAWAY_STATIONS = frozenset((dac, 1) for dac in SEAWAY_DACS)
SEAWAY_LOCKS = frozenset((dac, 2) for dac in SEAWAY_DACS)
SEAWAY_VERSION = frozenset((dac, 32) for dac in SEAWAY_DACS)
ATON_MONITORING = frozenset((dac, 10) for dac in (235, 250, 366))
NATIONAL_TEXTS = frozenset((dac, 0) for dac in (210, 248, 353))
DACS = frozenset(dac for dac, _ in SEAWAY_STATIONS | SEAWAY_LOCKS | ATON_MONITORING | NATIONAL_TEXTS)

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
