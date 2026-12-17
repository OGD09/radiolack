"""Inland AIS's broadcasts (docs/design/plugins.md, AIS's decoding, pull
requests 6c-1 and 6c-2): message 8's data under DAC 200, the European
harmonised Inland AIS application specific messages, each written from
its table in CESNI's European Standard for River Information Services,
ES-RIS, edition 2027/1, Part II, Chapter 3, and Annex 15:

- the control message (FI 1, Table 15-6, version 1), what a shore
  station asks of the vessels' broadcasts of one application on a
  fairway, to the journal alone;
- the inland ship static and voyage related data (FI 10, Table II-5),
  the sender's own: its unique European vessel identification number
  (ENI), length and beam to the decimetre, inland vessel and convoy type
  (Annex 10), blue cones, draught to the centimetre, loading and its
  sensors' quality, the type also giving the map's look through the
  maritime ship type that Annex 10 pairs with it;
- the convoy (FI 11, Table 15-2, version 0), the sender's own: its
  formation's code, as a number, the XML file that Appendix 1 names
  for its meaning being distributed apart, and its barges, each by its
  ENI, a number of eight digits, with its load;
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
- the geographic notice (FI 42, Tables 15-12 to 15-21, version 0),
  broadcast, drawn on the map as FI 22's area notice is, by its message
  linkage ID, with its action, advisement or directive: its sub-areas
  of 96 bits, positions to the ten-thousandth of a minute, the polylines
  and polygons of points linked one to the next, and the lines between
  points along rhumb lines, as the table's note n) asks; one without a
  start or a duration to the journal alone, as its note c) asks;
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

import math
from typing import Any

from .ais_applications import (CHAIN_POINTS, CIRCLE_POINTS, DATA_START, DURATION_UNDEFINED, EARTH_RADIUS_M,
                               INLAND_DAC, NOTICE_CANCELLED, SCALES, _arc, _position, _start, _within)
from .ais_messages import AREA, SIGNAL, VESSEL, WEATHER, Bits, Fields, Report

CONTROL = (INLAND_DAC, 1)
INLAND_STATIC = (INLAND_DAC, 10)
CONVOY = (INLAND_DAC, 11)
EMMA_WARNING = (INLAND_DAC, 23)
OLDER_WATER_LEVELS = (INLAND_DAC, 24)
BRIDGE_CLEARANCE = (INLAND_DAC, 25)
WATER_LEVELS = (INLAND_DAC, 26)
SIGNAL_STATUS = (INLAND_DAC, 40)
SIGNAL_STATION = (INLAND_DAC, 41)
GEOGRAPHIC_NOTICE = (INLAND_DAC, 42)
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

# FI 11: a convoy's formation code and barges (Table 15-2).
CONVOY_VERSION = 0
CONVOY_BITS = DATA_START + 12
BARGE_BITS = 29
BARGES_MAX = 12                 # those that the message's 424 bits hold
ENI_HIGHEST = 99_999_999
BARGE_LOADS = {1: "loaded", 2: "unloaded", 3: "loaded with dangerous cargo"}

# FI 1: the control message (Table 15-6).
CONTROL_VERSION = 1
CONTROL_BITS = DATA_START + 105
KILOMETRE_HIGHEST = 4000
WHOLE_SECTION = 4095

# FI 42: the geographic notice (Tables 15-12 to 15-21), its descriptions in Radiolack's words.
INLAND_NOTICES = {
    0: "Caution: marine mammals habitat", 1: "Caution: marine mammals, reduce speed",
    2: "Caution: marine mammals, stay clear", 3: "Caution: marine mammals, report sightings",
    4: "Caution: protected habitat, reduce speed", 5: "Caution: protected habitat, stay clear",
    6: "Caution: protected habitat, no fishing or anchoring", 7: "Caution: derelicts drifting",
    8: "Caution: traffic congestion", 9: "Caution: marine event", 10: "Caution: divers down",
    11: "Caution: swim area", 12: "Caution: dredge operations", 13: "Caution: survey operations",
    14: "Caution: underwater operation", 15: "Caution: seaplane operations",
    16: "Caution: fishery, nets in water", 17: "Caution: cluster of fishing vessels",
    18: "Caution: fairway closed", 19: "Caution: harbour closed", 20: "Caution: submerged pipeline or cable",
    21: "Caution: unmanned vehicle operation", 22: "Caution: other", 23: "Environmental caution: storm front",
    24: "Environmental caution: hazardous sea ice", 25: "Environmental caution: storm warning",
    26: "Environmental caution: high wind", 27: "Environmental caution: high waves",
    28: "Environmental caution: restricted visibility", 29: "Environmental caution: strong currents",
    30: "Environmental caution: heavy icing", 31: "Environmental caution: oil or hazardous substance",
    32: "Environmental caution: other", 33: "Restricted: fishing prohibited",
    34: "Restricted: entry approval required", 35: "Restricted: entry prohibited",
    36: "Restricted: active military operating area", 37: "Restricted: firing danger area",
    38: "Restricted: drifting mines", 39: "Restricted: other", 40: "Anchorage open", 41: "Anchorage closed",
    42: "Anchoring prohibited", 43: "Deep draft anchorage", 44: "Shallow draft anchorage",
    45: "Vessel transfer operations", 46: "Anchorage: other", 47: "Ice: ice edge", 48: "Ice: new ice",
    49: "Ice: young ice", 50: "Ice: thin first-year ice", 51: "Ice: medium first-year ice",
    52: "Ice: thick first-year ice", 53: "Ice: old or very thick ice", 54: "Ice: thickness unknown",
    56: "Security alert, level 1", 57: "Security alert, level 2", 58: "Security alert, level 3",
    64: "Distress: vessel disabled and adrift", 65: "Distress: vessel sinking",
    66: "Distress: vessel abandoning ship", 67: "Distress: vessel requests medical assistance",
    68: "Distress: vessel flooding", 69: "Distress: vessel fire or explosion", 70: "Distress: vessel grounding",
    71: "Distress: vessel collision", 72: "Distress: vessel listing or capsizing", 73: "Distress: vessel under assault",
    74: "Distress: person overboard", 75: "Distress: SAR area", 76: "Distress: pollution response area",
    77: "Distress: other", 80: "Instruction: contact VTS here", 81: "Instruction: contact port administration here",
    82: "Instruction: do not proceed beyond here", 83: "Instruction: await instructions here",
    84: "Instruction: proceed here and await instructions", 85: "Instruction: clearance to berth or lock",
    86: "Instruction: other", 88: "Information: pilot boarding position",
    89: "Information: icebreaker waiting area", 90: "Information: places of refuge",
    91: "Information: icebreakers' positions", 92: "Information: response units' location",
    93: "Information: VTS active target", 94: "Information: rogue or suspicious vessel",
    95: "Information: vessel requests non-distress assistance", 96: "Information: other",
    97: "Chart feature: submerged object or sunken vessel", 98: "Chart feature: semi-submerged object",
    99: "Chart feature: shoal", 100: "Chart feature: shoal due north", 101: "Chart feature: shoal due east",
    102: "Chart feature: shoal due south", 103: "Chart feature: shoal due west",
    104: "Chart feature: channel obstruction", 105: "Chart feature: reduced vertical clearance",
    106: "Chart feature: bridge, gate or lock closed", 107: "Chart feature: bridge, gate or lock opening",
    108: "Chart feature: bridge, gate or lock fully open", 109: "Chart feature: bridge, gate or lock closing",
    110: "Chart feature: bridge, gate, lock or aid out of order", 111: "Chart feature: other",
    112: "Report from vessel: icing", 113: "Report from vessel: intended route", 114: "Report from vessel: other",
    120: "Route: recommended", 121: "Route: alternative", 122: "Route: recommended through ice",
    123: "Route: other", 125: "Other"}
NOTICE_VERSION = 0
NOTICE_HEADER_BITS = DATA_START + 64
NOTICE_SUBAREA_BITS = 96
NOTICE_SUBAREAS_MAX = 9
ACTIONS = {0: "Advisement", 1: "Directive"}
CHAIN_KINDS = {1: "line", 2: "area"}     # a link's polyline or polygon, as the chains' shapes 3 and 4
POLE_LIMIT = math.pi / 2 - 1e-9          # a rhumb line's latitude, short of the poles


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


def _convoy(bits: Bits, report: Report) -> None:
    """FI 11, Table 15-2, version 0: the sender's convoy, its formation's
    code and its barges, each by its ENI with its load where known."""
    if bits.length < CONVOY_BITS or bits.unsigned(DATA_START, 3) != CONVOY_VERSION:
        return
    report.family = VESSEL
    report.fields["convoy_formation"] = bits.unsigned(DATA_START + 3, 9)
    barges = []
    for index in range(min(BARGES_MAX, (bits.length - CONVOY_BITS) // BARGE_BITS)):
        at = CONVOY_BITS + index * BARGE_BITS
        eni, load = bits.unsigned(at, 27), bits.unsigned(at + 27, 2)
        if 1 <= eni <= ENI_HIGHEST:
            barges.append(f"{eni:08d}" + (f" {BARGE_LOADS[load]}" if load in BARGE_LOADS else ""))
    report.fields["barges"] = len(barges)
    report.put("barge_list", ", ".join(barges) or None)


def _control(bits: Bits, report: Report) -> None:
    """FI 1, Table 15-6, version 1: what a shore station asks of the
    vessels' broadcasts of one application on a fairway, to the journal
    alone."""
    if bits.length < CONTROL_BITS or bits.unsigned(DATA_START, 3) != CONTROL_VERSION:
        return
    read = Fields(bits, DATA_START + 3)
    report.fields["isrs_code"] = _isrs(bits, read, Report(report.kind, report.mmsi), with_object=False)
    start, end = read.unsigned(12), read.unsigned(12)
    if start == WHOLE_SECTION or end == WHOLE_SECTION:
        report.fields["fairway_km"] = "whole section"
    elif start <= KILOMETRE_HIGHEST and end <= KILOMETRE_HIGHEST:
        report.fields["fairway_km"] = f"km {start} to {end}"
    dac, fi = read.unsigned(10), read.unsigned(6)
    timeout, interval, enable = read.unsigned(11), read.unsigned(8), read.unsigned(1)
    report.fields["control"] = "Enables" if enable else "Disables"
    report.fields["controlled_application"] = f"DAC {dac}, FI {fi}"
    report.put("reporting_interval_min", interval or None)
    report.fields["control_timeout"] = f"for {timeout} min" if timeout else "until disabled"


def _rhumb(origin: list[float], bearing_deg: float, distance_m: float) -> list[float]:
    """The point ``distance_m`` from ``origin``, a latitude and a
    longitude, along the rhumb line of ``bearing_deg``, as ES-RIS asks
    between a notice's points, on a sphere of the Earth's mean radius;
    its longitude within ±180°. An origin on a pole is taken just short
    of it, as the end is, where the projection is finite."""
    latitude = max(-POLE_LIMIT, min(POLE_LIMIT, math.radians(origin[0])))
    longitude = math.radians(origin[1])
    bearing, angle = math.radians(bearing_deg), distance_m / EARTH_RADIUS_M
    north = angle * math.cos(bearing)
    end = max(-POLE_LIMIT, min(POLE_LIMIT, latitude + north))
    stretched = math.log(math.tan(math.pi / 4 + end / 2) / math.tan(math.pi / 4 + latitude / 2))
    ratio = north / stretched if abs(stretched) > 1e-12 else math.cos(latitude)
    east = longitude + angle * math.sin(bearing) / ratio
    return [round(math.degrees(end), 5), round((math.degrees(east) + 540) % 360 - 180, 5)]


def _geographic_notice(bits: Bits, report: Report) -> None:
    """FI 42, Tables 15-12 to 15-21, version 0, broadcast: a notice, its
    action, start, duration, text and sub-areas, drawn as FI 22's. A
    cancellation names the notice that its message linkage ID gives; a
    notice without a start or a duration is to the journal alone, as the
    table's note c) asks."""
    if bits.length < NOTICE_HEADER_BITS or bits.unsigned(DATA_START, 3) != NOTICE_VERSION:
        return
    notice(bits, report)


def notice(bits: Bits, report: Report) -> None:
    """A geographic notice after its version's six bits, ES-RIS's FI 42
    or the US Coast Guard's FI 22 (``ais_regional``), which share their
    layout and their notices' table."""
    report.family = AREA
    read = Fields(bits, DATA_START + 6)
    linkage, code = read.unsigned(10), read.unsigned(7)
    start, duration = _start(read), read.unsigned(18)
    if code == NOTICE_CANCELLED or duration == 0:
        report.cancels = True
        report.station = f"notice {linkage}" if linkage else None
        return
    report.put("name", INLAND_NOTICES.get(code))
    report.fields["notice_action"] = ACTIONS[read.unsigned(1)]
    report.put("start_utc", start)
    report.put("duration_min", duration if duration != DURATION_UNDEFINED else None)
    if start is None or duration == DURATION_UNDEFINED:
        return
    places, texts = _notice_sub_areas(bits, report)
    text = " ".join(each for each in texts if each)
    if text:
        report.text = report.fields["text"] = text
    if places:
        report.fields["latitude"], report.fields["longitude"] = places[0]
        report.station = f"notice {linkage}" if linkage else f"notice {places[0][0]:.5f} {places[0][1]:.5f}"
    if not report.geometry:
        report.absent.append("geometry")


def _notice_sub_areas(bits: Bits, report: Report) -> tuple[list[list[float]], list[str]]:
    """A geographic notice's sub-areas: their outlines onto
    ``report.geometry``, and their places and texts. Points of radius 0
    with a link of 1 or 2 make a polyline or a polygon, the first with a
    link of 0 ending it, and shapes 3 and 4 go on from the point before or
    from the chain that they follow (the table's notes i) to m)); a
    rectangle of no size is a point too, the US Coast Guard's point 0 of
    a polyline."""
    places: list[list[float]] = []
    texts: list[str] = []
    anchor: list[float] | None = None       # a lone point, from which a polyline or a polygon may start
    chain: dict[str, Any] | None = None     # the polyline or the polygon that a sub-area may go on
    chain_shape, linked = -1, False         # its shape, 3 or 4, and whether the latest sub-area's link goes on
    count = min(NOTICE_SUBAREAS_MAX, (bits.length - NOTICE_HEADER_BITS) // NOTICE_SUBAREA_BITS)
    for index in range(count):
        at = NOTICE_HEADER_BITS + index * NOTICE_SUBAREA_BITS
        shape = bits.unsigned(at, 3)
        if shape in (3, 4):
            if chain is None or chain_shape != shape:
                if anchor is None:
                    chain, linked = None, False     # no point 0: ES-RIS allows none
                    continue
                chain, chain_shape = {"kind": CHAIN_KINDS[shape - 2], "points": [anchor]}, shape
                report.geometry.append(chain)
            _rhumb_chain(bits, at, chain)
            linked, anchor = bits.unsigned(at + 89, 2) in CHAIN_KINDS, None
            continue
        place = _notice_sub_area(bits, at, shape, report, texts)
        if shape == 1 and place is not None and bits.unsigned(at + 63, 16) == 0:
            places.append(place)    # a rectangle of no size: a point, from which a polyline may start
            anchor, chain, linked = place, None, False
            continue
        point = shape == 0 and place is not None and bits.unsigned(at + 63, 12) == 0
        if not point:
            anchor, chain, linked = None, None, False
            if place is not None:
                places.append(place)
            continue
        places.append(place)
        link = bits.unsigned(at + 75, 2)
        if chain is not None and linked:
            chain["points"].append(place)
        elif link in CHAIN_KINDS:
            chain, chain_shape = {"kind": CHAIN_KINDS[link], "points": [place]}, link + 2
            report.geometry.append(chain)
        else:
            chain = None
        linked = link in CHAIN_KINDS
        if not linked:
            chain = None
        anchor = place if chain is None else None
    report.geometry = [each for each in report.geometry
                       if len(each["points"]) >= (2 if each["kind"] == "line" else 3)]
    return places, texts


def _rhumb_chain(bits: Bits, at: int, chain: dict[str, Any]) -> None:
    """A polyline's or a polygon's sub-area at ``at`` (Table 15-19): its
    points, each a bearing in half degrees and a distance from the one
    before along a rhumb line, onto ``chain``, until one marked no
    point."""
    scale = SCALES[bits.unsigned(at + 3, 2)]
    for point in range(CHAIN_POINTS):
        angle, distance = bits.unsigned(at + 5 + 21 * point, 10), bits.unsigned(at + 15 + 21 * point, 11)
        if angle >= 720 or distance == 0:
            return
        chain["points"].append(_rhumb(chain["points"][-1], angle / 2, distance * scale))


def _notice_sub_area(bits: Bits, at: int, shape: int, report: Report, texts: list[str]) -> list[float] | None:
    """A circle or point, a rectangle or a sector at ``at`` (Tables 15-16
    to 15-18): its outline onto ``report.geometry`` and its place, its
    centre or its corner; an associated text (Table 15-20) onto
    ``texts``; None for a text, a reserved shape, a place beyond the
    Earth or a rotation that the tables reserve."""
    if shape == 5:
        texts.append(bits.text(at + 3, 15))
        return None
    if shape > 5:
        return None
    read = Fields(bits, at + 3)
    scale = SCALES[read.unsigned(2)]
    longitude, latitude = read.signed(28) / 600_000, read.signed(27) / 600_000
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
        corner = _rhumb(place, orientation + 90, east) if east else place
        if east and north:
            report.geometry.append({"kind": "area", "points": [
                place, corner, _rhumb(corner, orientation, north), _rhumb(place, orientation, north)]})
        elif east or north:
            report.geometry.append({"kind": "line", "points": [place, corner if east else
                                                               _rhumb(place, orientation, north)]})
    else:
        radius, left, right = read.unsigned(12) * scale, read.unsigned(9), read.unsigned(9)
        if left >= 360 or right >= 360:
            return None
        if radius:
            sweep = (right - left) % 360 or 360
            outline = _arc(place, radius, left, sweep)
            report.geometry.append({"kind": "area", "points": outline if sweep == 360 else [place, *outline]})
    return place


_READERS = {INLAND_STATIC: _inland_static, INLAND_PERSONS: _inland_persons, BRIDGE_CLEARANCE: _bridge_clearance,
            WATER_LEVELS: _water_levels, SIGNAL_STATION: _signal_station, SIGNAL_STATUS: _signal_status,
            ISRS_TEXT: _isrs_text, EMMA_WARNING: _emma_warning, CONVOY: _convoy, CONTROL: _control,
            GEOGRAPHIC_NOTICE: _geographic_notice}
