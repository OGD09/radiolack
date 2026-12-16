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
- the text description (FI 29, Table 14.1), to the journal alone.

Every value that the circular marks "not available" or reserved is left
out and named in ``absent``; a value at the top of its range stands for
that value or more, as the circular says. Each label here is
Radiolack's own short wording of the circular's codes; WMO's code
tables, which the circular names without giving, stay as their codes.
"""

from __future__ import annotations

from .ais_messages import SIGNAL, VESSEL, VTS, WEATHER, Bits, Fields, Report

WEATHER_APPLICATION = (1, 31)
EXTENDED_STATIC = (1, 24)
VTS_TARGETS = (1, 17)
TRAFFIC_SIGNAL = (1, 19)
SHIP_WEATHER = (1, 21)
TEXT_DESCRIPTION = (1, 29)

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


def read(bits: Bits, report: Report) -> None:
    """``report`` given what its application says, where this module
    reads it; nothing more otherwise."""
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
    draught is read in 0.1 m steps, 0 not available, as the field's
    width allows, where the circular's range says 81.9 m."""
    if bits.length < EXTENDED_BITS:
        return
    report.family = VESSEL
    read = Fields(bits, DATA_START)
    read.unsigned(10)           # the message linkage ID
    draught = read.unsigned(13)
    report.put("air_draught_metres", round(draught * 0.1, 1) if draught else None)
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
    """FI 17, Tables 6.1 and 6.2: up to four targets, each with what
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


_READERS = {WEATHER_APPLICATION: _weather, EXTENDED_STATIC: _extended_static, VTS_TARGETS: _vts_targets,
            TRAFFIC_SIGNAL: _traffic_signal, SHIP_WEATHER: _ship_weather, TEXT_DESCRIPTION: _text_description}
