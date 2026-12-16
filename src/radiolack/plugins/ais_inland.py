"""Inland AIS's broadcasts (docs/design/plugins.md, AIS's decoding, pull
request 6c-1): message 8's data under DAC 200, the European harmonised
Inland AIS application specific messages, each written from its table in
CESNI's European Standard for River Information Services, ES-RIS,
edition 2027/1, Part II, Chapter 3, and Annex 15:

- the inland ship static and voyage related data (FI 10, Table II-5),
  the sender's own: its unique European vessel identification number
  (ENI), length and beam to the decimetre, inland vessel and convoy type
  (Annex 10), blue cones, draught to the centimetre, loading and its
  sensors' quality, the type also giving the map's look through the
  maritime ship type that Annex 10 pairs with it;
- the number of persons on board (FI 55, Table II-6), which Table 15-1
  allows broadcast besides addressed: in message 8 alone, crew,
  passengers and shipboard personnel, the sender's own, the addressed
  message 6's content never read;
- the present bridge clearance (FI 25, Table 15-9, version 2), a
  bridge opening's clearance, the time of its measure and its accuracy;
- the water levels (FI 26, Table 15-10, version 0), up to three gauges,
  each an entity of its own (``Report.targets``) under Weather;
- the signal station (FI 41, Table 15-11, version 1), its type,
  number, signal form, orientation, direction of impact and nine
  lights' states;
- the ISRS text (FI 44, Table 15-22, version 1), to the journal alone,
  "@@" in its first two characters saying that it is withdrawn.

A bridge, a gauge and a signal station are told by their place in the
ISRS Location Code, which the messages send without its UN location and
without a latitude or longitude: each is an entity of the table that the
map does not place (the owner, 2026-12-16), bridges and signal stations
under Traffic signals. A message of another version than its table's is
named in the journal, nothing read.

And the older messages of the Vessel Tracking and Tracing Standard 1.2,
which ES-RIS no longer describes but stations may still send, as gpsd's
AIVDM page (1.58) lays them out:

- the signal status (FI 40), which FI 41 replaced, a signal station by
  its position on the map, its nine lights a decimal number of nine
  digits, each a light's state;
- the EMMA warning (FI 23), a weather warning's type, period, start and
  end positions, intensity and wind direction, to the journal alone; its
  minimum and maximum values left out, their coding and meaning open
  questions on that page.

The water levels of FI 24 are left unread, named alone: gpsd's page and
AIS-catcher code the level's sign differently, and the standard that
settles it could not be read.

Every value that the tables mark unknown or not available is left out
and named in ``absent``; each label here is Radiolack's own short
wording of the tables' codes.
"""

from __future__ import annotations

from .ais_applications import DATA_START, INLAND_DAC, _position, _within
from .ais_messages import SIGNAL, VESSEL, WEATHER, Bits, Fields, Report

INLAND_STATIC = (INLAND_DAC, 10)
EMMA_WARNING = (INLAND_DAC, 23)
OLDER_WATER_LEVELS = (INLAND_DAC, 24)
BRIDGE_CLEARANCE = (INLAND_DAC, 25)
WATER_LEVELS = (INLAND_DAC, 26)
SIGNAL_STATUS = (INLAND_DAC, 40)
SIGNAL_STATION = (INLAND_DAC, 41)
ISRS_TEXT = (INLAND_DAC, 44)
INLAND_PERSONS = (INLAND_DAC, 55)

# ES-RIS 2027, Annex 10: each inland vessel and convoy type, its name in Radiolack's words and the maritime type
# of ship (ITU-R M.1371, Table 53) that the annex pairs with it.
INLAND_TYPES = {
    8000: ("Vessel, type unknown", 99), 8010: ("Motor freighter", 79), 8020: ("Motor tanker", 89),
    8021: ("Motor tanker, liquid cargo, type N", 80), 8022: ("Motor tanker, liquid cargo, type C", 80),
    8023: ("Motor tanker, dry cargo carried as liquid", 89), 8030: ("Container vessel", 79),
    8040: ("Gas tanker", 80), 8050: ("Motor freighter, tug", 79), 8060: ("Motor tanker, tug", 89),
    8070: ("Motor freighter with vessels alongside", 79), 8080: ("Motor freighter with tanker", 89),
    8090: ("Motor freighter pushing freighters", 79), 8100: ("Motor freighter pushing a tank vessel", 89),
    8110: ("Tug, freighter", 79), 8120: ("Tug, tanker", 89), 8130: ("Tug, freighter, coupled", 31),
    8140: ("Tug, freighter or tanker, coupled", 31), 8150: ("Freight barge", 99), 8160: ("Tank barge", 99),
    8161: ("Tank barge, liquid cargo, type N", 90), 8162: ("Tank barge, liquid cargo, type C", 90),
    8163: ("Tank barge, dry cargo carried as liquid", 99), 8170: ("Freight barge with containers", 89),
    8180: ("Tank barge, gas", 90), 8210: ("Pushed convoy, one cargo barge", 79),
    8220: ("Pushed convoy, two cargo barges", 79), 8230: ("Pushed convoy, three cargo barges", 79),
    8240: ("Pushed convoy, four cargo barges", 79), 8250: ("Pushed convoy, five cargo barges", 79),
    8260: ("Pushed convoy, six cargo barges", 79), 8270: ("Pushed convoy, seven cargo barges", 79),
    8280: ("Pushed convoy, eight cargo barges", 79), 8290: ("Pushed convoy, nine or more barges", 79),
    8310: ("Pushed convoy, one tank or gas barge", 80),
    8320: ("Pushed convoy, two barges, a tank or gas barge among them", 80),
    8330: ("Pushed convoy, three barges, a tank or gas barge among them", 80),
    8340: ("Pushed convoy, four barges, a tank or gas barge among them", 80),
    8350: ("Pushed convoy, five barges, a tank or gas barge among them", 80),
    8360: ("Pushed convoy, six barges, a tank or gas barge among them", 80),
    8370: ("Pushed convoy, seven barges, a tank or gas barge among them", 80),
    8380: ("Pushed convoy, eight barges, a tank or gas barge among them", 80),
    8390: ("Pushed convoy, nine or more barges, a tank or gas barge among them", 80),
    8400: ("Tug, alone", 52), 8410: ("Tug with tows", 31), 8420: ("Tug assisting a vessel or convoy", 31),
    8430: ("Pushboat, alone", 99), 8440: ("Passenger vessel, ferry, red cross or cruise vessel", 69),
    8441: ("Ferry", 69), 8442: ("Red cross vessel", 58), 8443: ("Cruise vessel", 69),
    8444: ("Passenger vessel without accommodation", 69), 8445: ("Day-trip high-speed vessel", 69),
    8446: ("Day-trip hydrofoil", 69), 8447: ("Sailing cruise vessel", 69),
    8448: ("Sailing passenger vessel without accommodation", 69),
    8450: ("Service vessel, police patrol or port service", 99), 8451: ("Service vessel", 99),
    8452: ("Police patrol vessel", 55), 8453: ("Port service vessel", 99),
    8454: ("Navigation surveillance vessel", 99),
    8460: ("Work or maintenance craft, floating derrick, cable, buoy or dredging vessel", 33),
    8470: ("Towed object", 99), 8480: ("Fishing boat", 30), 8490: ("Bunker vessel", 99),
    8500: ("Chemical tank barge", 80), 8510: ("Object", 99), 1500: ("Seagoing general cargo vessel", 79),
    1510: ("Seagoing unit carrier", 79), 1520: ("Seagoing bulk carrier", 79), 1530: ("Seagoing tanker", 80),
    1540: ("Seagoing liquefied gas tanker", 80), 1850: ("Pleasure craft over 20 m", 37),
    1900: ("Fast vessel", 49), 1910: ("Hydrofoil", 49), 1920: ("Fast catamaran", 49),
}
BLUE_CONES = {0: "None", 1: "1 blue cone", 2: "2 blue cones", 3: "3 blue cones", 4: "B flag"}
LOADING = {1: "Loaded", 2: "Unloaded"}
QUALITY = {0: "Low", 1: "High"}
STATIC_BITS = DATA_START + 104
PERSONS_BITS = DATA_START + 29

ISRS_BITS = 89                  # the UN country code, the fairway section, the object and the hectometre
BRIDGE_VERSION = 2
BRIDGE_BITS = DATA_START + 3 + ISRS_BITS + 30
WATER_LEVEL_VERSION = 0
GAUGES = 3
GAUGE_BITS = 31
WATER_LEVEL_BITS = DATA_START + 15 + GAUGES * GAUGE_BITS
LEVEL_UNKNOWN = -65_536
REFERENCES = {0: "Gauge's own value", 1: "RIS Index reference 1", 2: "RIS Index reference 2",
              3: "RIS Index reference 3", 4: "RIS Index zero point"}
SIGNAL_STATION_VERSION = 1
SIGNAL_STATION_BITS = DATA_START + 112
STATION_TYPES = {1: "Bridge", 2: "Lock", 3: "Traffic", 4: "Port"}
IMPACTS = {1: "Upstream", 2: "Downstream", 3: "Towards the left bank", 4: "Towards the right bank"}
LIGHTS = {1: "no light", 2: "white", 3: "yellow", 4: "green", 5: "red", 6: "white flashing",
          7: "yellow flashing"}
LIGHTS_COUNT = 9
SIGNAL_STATUS_BITS = DATA_START + 101
ISRS_TEXT_VERSION = 1
ISRS_TEXT_CHARACTERS = 72

EMMA_BITS = DATA_START + 194
EMMA_TYPES = {1: "Wind", 2: "Rain", 3: "Snow and ice", 4: "Thunderstorm", 5: "Fog", 6: "Low temperature",
              7: "High temperature", 8: "Flood", 9: "Forest fire"}
INTENSITIES = {1: "Slight", 2: "Medium", 3: "Strong"}
WIND_DIRECTIONS = {1: "N", 2: "NE", 3: "E", 4: "SE", 5: "S", 6: "SW", 7: "W", 8: "NW"}


def read(bits: Bits, report: Report) -> None:
    """``report`` given what its DAC 200 application says, where this
    module reads it; nothing more otherwise."""
    reader = _READERS.get(report.application) if report.application else None
    if reader is not None:
        reader(bits, report)


def _inland_static(bits: Bits, report: Report) -> None:
    """FI 10, Table II-5: the sender's ENI, dimensions, type, blue cones,
    draught, loading and its sensors' quality."""
    if bits.length < STATIC_BITS:
        return
    report.family = VESSEL
    read = Fields(bits, DATA_START)
    eni = bits.text(read.at, 8)
    read.at += 48
    report.put("eni", eni if eni and eni.strip("0") else None)
    report.put("length_metres", _within(read.unsigned(13), 8000, 0.1, 1))
    report.put("beam_metres", _within(read.unsigned(10), 1000, 0.1, 1))
    code = read.unsigned(14)
    known = INLAND_TYPES.get(code)
    report.put("inland_type", known[0] if known else (f"Code {code}" if code else None))
    if known is not None:
        report.ship_code = known[1]
    report.put("dangerous_cargo_signal", BLUE_CONES.get(read.unsigned(3)))
    report.put("draught_metres", _within(read.unsigned(11), 2000, 0.01, 1))
    report.put("loading", LOADING.get(read.unsigned(2)))
    for key in ("speed_quality", "course_quality", "heading_quality"):
        report.fields[key] = QUALITY[read.unsigned(1)]


def _inland_persons(bits: Bits, report: Report) -> None:
    """FI 55, Table II-6, broadcast: the crew, passengers and shipboard
    personnel on board, the sender's own."""
    if bits.length < PERSONS_BITS:
        return
    report.family = VESSEL
    read = Fields(bits, DATA_START)
    report.put("crew_on_board", _within(read.unsigned(8), 254))
    report.put("passengers_on_board", _within(read.unsigned(13), 8190))
    report.put("shipboard_personnel_on_board", _within(read.unsigned(8), 254))


def _isrs(bits: Bits, read: Fields, report: Report, with_object: bool = True) -> str:
    """A place's ISRS Location Code as these messages send it, its UN
    country code, fairway section, object reference (where
    ``with_object``) and fairway hectometre, put into ``report``; the
    code returned, its unknown parts as question marks."""
    country = _code(bits.text(read.at, 2))
    read.at += 12
    section = _code(bits.text(read.at, 5))
    read.at += 30
    report.put("un_country", country)
    report.put("fairway_section", section)
    parts = [country or "??", section or "?????"]
    if with_object:
        reference = _code(bits.text(read.at, 5))
        read.at += 30
        report.put("object_code", reference)
        parts.append(reference or "?????")
        hectometre = read.unsigned(17)
        report.put("fairway_hectometre", _within(hectometre, 99_999, lowest=1))
        parts.append(f"{hectometre:05d}")
    return " ".join(parts)


def _code(text: str | None) -> str | None:
    """A code's characters, None where they are all "0", unknown."""
    return text if text and text.strip("0") else None


def _bridge_clearance(bits: Bits, report: Report) -> None:
    """FI 25, Table 15-9, version 2: a bridge opening's clearance in
    metres, the time of its measure, UTC, and its accuracy."""
    if bits.length < BRIDGE_BITS or bits.unsigned(DATA_START, 3) != BRIDGE_VERSION:
        return
    report.family = SIGNAL
    read = Fields(bits, DATA_START + 3)
    code = _isrs(bits, read, report)
    report.station = f"bridge {code}"
    report.fields["name"] = f"Bridge {code}"
    report.put("bridge_clearance_metres", _within(read.unsigned(14), 9999, 0.01, 1))
    minutes = read.unsigned(11)
    report.put("measured_utc", f"{minutes // 60:02d}:{minutes % 60:02d}" if minutes < 1440 else None)
    accuracy = read.unsigned(5)
    report.put("clearance_accuracy",
               f"within {accuracy} cm" if 1 <= accuracy <= 30 else "worse than 30 cm" if accuracy == 31 else None)


def _water_levels(bits: Bits, report: Report) -> None:
    """FI 26, Table 15-10, version 0: up to three gauges, each with its
    level in metres and the reference that it is given from; a gauge
    unknown or without its level left out."""
    if bits.length < WATER_LEVEL_BITS or bits.unsigned(DATA_START, 3) != WATER_LEVEL_VERSION:
        return
    report.family = WEATHER
    read = Fields(bits, DATA_START + 3)
    country = _code(bits.text(read.at, 2))
    read.at += 12
    for _ in range(GAUGES):
        gauge, reference, level = read.unsigned(11), read.unsigned(3), read.signed(17)
        if gauge == 0 or level == LEVEL_UNKNOWN:
            continue
        target = Report(report.kind, report.mmsi, WEATHER, station=f"gauge {country or '??'} {gauge}")
        target.fields["name"] = f"Gauge {country or '??'} {gauge}"
        target.put("un_country", country)
        target.fields["gauge_id"] = gauge
        target.fields["water_level_metres"] = round(level / 100, 2)
        target.put("water_level_reference", REFERENCES.get(reference))
        report.targets.append(target)
    report.fields["gauges"] = len(report.targets)


def _lights(digits: list[int]) -> str | None:
    """The lights' states from light 1 on, up to the last that is known,
    or None where none is."""
    while digits and digits[-1] == 0:
        digits.pop()
    if not digits:
        return None
    text = ", ".join(LIGHTS.get(digit, "unknown") for digit in digits)
    return text[0].upper() + text[1:]


def _signal(read: Fields, report: Report) -> None:
    """A signal's form, orientation, direction of impact."""
    form = read.unsigned(4)
    report.put("signal_form", form if 1 <= form <= 14 else None)
    report.put("orientation_deg", _within(read.unsigned(9), 359))
    report.put("signal_impact", IMPACTS.get(read.unsigned(3)))


def _signal_station(bits: Bits, report: Report) -> None:
    """FI 41, Table 15-11, version 1: a signal station told by its
    place, its type and number, its signal and its nine lights."""
    if bits.length < SIGNAL_STATION_BITS or bits.unsigned(DATA_START, 3) != SIGNAL_STATION_VERSION:
        return
    report.family = SIGNAL
    read = Fields(bits, DATA_START + 3)
    place = _isrs(bits, read, report, with_object=False)
    kind, number = STATION_TYPES.get(read.unsigned(3)), read.unsigned(4)
    hectometre = read.unsigned(17)
    report.put("fairway_hectometre", _within(hectometre, 99_999, lowest=1))
    name = " ".join(part for part in (kind, "signal station", str(number) if number <= 9 else None) if part)
    report.fields["name"] = name[0].upper() + name[1:]
    report.station = f"signal {place} {kind or '?'} {number} {hectometre:05d}"
    _signal(read, report)
    report.put("lights", _lights([read.unsigned(3) for _ in range(LIGHTS_COUNT)]))


def _signal_status(bits: Bits, report: Report) -> None:
    """FI 40, VTT 1.2 as gpsd's page lays it out: a signal station by its
    position, its signal and its nine lights, a decimal number whose
    digits are their states from light 1 on."""
    if bits.length < SIGNAL_STATUS_BITS:
        return
    report.family = SIGNAL
    read = Fields(bits, DATA_START)
    longitude, latitude = read.signed(28), read.signed(27)
    _position(report, longitude, latitude, 600_000)
    if "latitude" in report.fields:
        report.station = f"{report.fields['latitude']:.5f} {report.fields['longitude']:.5f}"
    _signal(read, report)
    status = read.unsigned(30)
    digits = [int(digit) for digit in f"{status:09d}"] if status <= 999_999_999 else []
    report.put("lights", _lights(digits))


def _isrs_text(bits: Bits, report: Report) -> None:
    """FI 44, Table 15-22, version 1: a text about a place, to the
    journal alone, "@@" first withdrawing it."""
    if bits.length < DATA_START + 3 + ISRS_BITS or bits.unsigned(DATA_START, 3) != ISRS_TEXT_VERSION:
        return
    read = Fields(bits, DATA_START + 3)
    report.fields["isrs_code"] = _isrs(bits, read, Report(report.kind, report.mmsi))
    if bits.length >= read.at + 12 and bits.unsigned(read.at, 12) == 0:
        report.fields["withdrawn"] = True
        return
    report.text = bits.text(read.at, min(ISRS_TEXT_CHARACTERS, (bits.length - read.at) // 6))


def _emma_warning(bits: Bits, report: Report) -> None:
    """FI 23, VTT 1.2 as gpsd's page lays it out: a weather warning's
    type, period in UTC, start and end positions, intensity and wind
    direction, to the journal alone."""
    if bits.length < EMMA_BITS:
        return
    read = Fields(bits, DATA_START)
    dates = [(read.unsigned(8), read.unsigned(4), read.unsigned(5)) for _ in range(2)]
    times = [(read.unsigned(5), read.unsigned(6)) for _ in range(2)]
    for key, (year, month, day), (hour, minute) in zip(("from_utc", "until_utc"), dates, times, strict=True):
        when = f"{2000 + year}-{month:02d}-{day:02d}" if 1 <= year and 1 <= month <= 12 and 1 <= day <= 31 else ""
        if hour < 24 and minute < 60:
            when = f"{when} {hour:02d}:{minute:02d}".strip()
        report.put(key, when or None)
    for key in ("from_position", "to_position"):
        place = Report(report.kind, report.mmsi)
        longitude, latitude = read.signed(28), read.signed(27)
        _position(place, longitude, latitude, 600_000)
        report.put(key, f"{place.fields['latitude']:.5f}, {place.fields['longitude']:.5f}"
                   if place.fields else None)
    report.put("emma_type", EMMA_TYPES.get(read.unsigned(4)))
    read.at += 18               # the minimum and maximum values, left out
    report.put("emma_intensity", INTENSITIES.get(read.unsigned(2)))
    report.put("wind_from", WIND_DIRECTIONS.get(read.unsigned(4)))


_READERS = {INLAND_STATIC: _inland_static, INLAND_PERSONS: _inland_persons, BRIDGE_CLEARANCE: _bridge_clearance,
            WATER_LEVELS: _water_levels, SIGNAL_STATION: _signal_station, SIGNAL_STATUS: _signal_status,
            ISRS_TEXT: _isrs_text, EMMA_WARNING: _emma_warning}
