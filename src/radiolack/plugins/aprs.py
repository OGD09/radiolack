"""APRS, the second plugin (docs/design/plugins.md, APRS): the stations
within reach, from the AX.25 frames that ``afsk.AfskDemodulator`` finds in
a channel of the span or in the VFO's audio.

It listens one of two ways, its Listen setting: "Its channel", the
default, a channel of the span at its Frequency, 12.5 or 20 kHz wide
(Width), whose FM it demodulates itself (``afsk.FmAudio``), whatever the
VFO does; or "The VFO", the VFO's audio in NFM. Its Frequency is the band
plan's until the user gives one: the lowest entry whose decoder names
APRS (core.py, ``Setting.planned``), 0 standing for it.

Each frame's information field is read after the APRS Protocol Reference
1.0.1 and its 1.1 and 1.2 addenda:

- positions: uncompressed (``!``, ``=``, ``/`` and ``@``, the last two after
  a timestamp), with their ambiguity, the position at its box's centre,
  and the DAO extension's extra digits; compressed, in base 91; and Mic-E
  (`` ` ``, ``'``, 0x1c and 0x1d), whose latitude the destination carries,
  with its standard or custom message; course and speed, and the
  altitude (``/A=`` or Mic-E's), the rest of the comment kept as text;
- objects (``;``) and items (``)``), each an entity of its own, keyed by
  its name after an asterisk, which a kill removes at once;
- messages (``:``), their acknowledgements and rejections, bulletins and
  announcements, in the journal alone, a message from one station to
  another carrying its sender as ``reply``, the station that the
  journal's Reply, greyed, would answer; and the telemetry's names, units,
  equations and bits that a station sends to itself (``PARM.``,
  ``UNIT.``, ``EQNS.``, ``BITS.``), kept with that station;
- status (``>``);
- weather, alone (``_``) or after a position with the weather symbol;
- telemetry: ``T#`` reports, and the base-91 telemetry of a comment
  (``|...|``);
- anything else, raw NMEA, queries, user-defined formats, a third-party
  packet's content, and what does not parse, kept as text: no packet
  stops the plugin.

Each station is an entity keyed by its call sign and SSID, whose fields
change as its packets come: ``callsign``, ``symbol``, the symbol's name,
``shape``, the shape the map draws it with (``SHAPES``, shapes.js's
names, and ``outlined`` for an object or an item), ``latitude``,
``longitude``, ``altitude_m``, ``speed_km_h``, ``course_deg``,
``comment``, ``status``, ``mic_e``, the Mic-E message, the weather's
fields, ``telemetry``, its values named and scaled as one line of text,
``path``, the latest packet's digipeaters, and ``packets``, those heard
since it was first. Objects and items have ``name``, ``kind``, "object"
or "item", and ``by``, the station that sent them, rather than the call
sign and the counts. Metric units throughout: APRS's knots, feet, miles
an hour, degrees Fahrenheit and hundredths of an inch are converted. A
station leaves after an hour without a packet.

Each packet is a message, the journal's line: ``frame``, the packet as
TNC2 writes it, and ``says``, what it says in a line, its speeds and
altitude by their keys between braces, ``{speed_km_h}``, the message
carrying their values under those keys (``JOURNAL_UNITS``), which the
interface shows in the units chosen. Every copy that
digipeaters repeat is a line of its own. Its saved journal's lines
(``Output.journal``) are the TNC2 lines with the information's bytes as
they came, Mic-E's 0x1C to 0x1F included, which APRS's programs read.

Its local output, KISS (plugins.md, Local outputs), serves each frame
heard, every digipeated copy included, as a KISS TNC over TCP would, on
127.0.0.1 and port 8001 unless chosen, as Direwolf does, to APRS's
programs such as YAAC, Xastir and aprx (``kiss``, from each block's
``frames``, the frames as received); and hands whatever they send it to
``transmit.request``, which refuses it (``KissClient``, one per
connection): Radiolack does not transmit.

Its writers go the other way, for the transmit path
(docs/design/outputs-and-transmit.md, The path, step 4), built without
transmitting: ``position_field``, an uncompressed position, with or
without messaging, its symbol and comment; ``message_field``, a message
to an addressee, numbered when it asks for an acknowledgement; and
``ack_field``, the acknowledgement of a message's number. Each checks what
the APRS Protocol Reference allows and gives the information field's
bytes, which the readers above read back.
"""

from __future__ import annotations

import math
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .. import transmit
from . import ax25
from .afsk import AUDIO_RATE_HZ, AfskDemodulator, FmAudio
from .core import Block, ChannelInput, LocalOutput, Output, Plugin, Setting, TransmitFunction, Value

CHANNEL_RATE_HZ = 24_000.0      # its channel's samples, twice the AFSK demodulator's audio
RATE_TOLERANCE = 0.01           # a channel this close to its rate is taken at it: AFSK holds 1% easily
WIDTHS_HZ = {"12.5": 12_500.0, "20": 20_000.0}     # 20 kHz for a satellite's Doppler
HIGHEST_HZ = 10_500_000_000     # the band plan's end
STATION_S = 3600.0              # a station leaves after this long without a packet
KEPT_STATIONS = 5000            # the stations whose counts and telemetry's names it keeps, at most

KNOT_KM_H = 1.852
MPH_KM_H = 1.609344
FOOT_M = 0.3048
HUNDREDTH_INCH_MM = 0.254
# A pressure outside these bounds, such as the b00000 of a station without a barometer, is left out:
# 1,083.8 hPa is the highest on record at sea level, and Ham::APRS::FAP, aprs.fi's parser, leaves
# out a Peet Bros pressure under 1 hPa; a balloon's station pressure stays within them.
PRESSURE_HPA = (1.0, 1100.0)
# The fields that a journal's line shows in the units an interface chooses, by their key between braces.
JOURNAL_UNITS = ("speed_km_h", "altitude_m", "wind_speed_km_h", "wind_gust_km_h")
KISS_PORT = 8001                # where Direwolf serves KISS over TCP, and APRS's programs look for it
KISS_PENDING_LIMIT = 64 * 1024  # a KISS client's bytes since its latest FEND, at most (outputs-and-transmit.md)
KISS_FRAMES_PER_S = 100         # a KISS client's frames within a second, at most: 1200 bauds carry fewer than 10

LISTEN = Setting("listen", "Listen", "choice", "channel", options=(("channel", "Its channel"), ("audio", "The VFO")))
FREQUENCY = Setting("frequency_hz", "Frequency", "number", 0, low=0, high=HIGHEST_HZ, integer=True, planned=True)
WIDTH = Setting("width", "Width", "choice", "12.5", options=(("12.5", "12.5 kHz"), ("20", "20 kHz")))

# The shapes the map draws the symbols with, by families (plugins.md, The
# map's stations): shapes.js's names, the aircraft's own among them.
SHAPES = ("vehicle", "house", "weather", "digipeater", "balloon", "space", "light", "small", "large", "rotorcraft",
          "glider", "boat", "person", "emergency", "point")

# The symbols' names, written for Radiolack from the APRS symbol tables:
# the primary table's ("/") and the alternate's ("\\"), with each one's
# shape; a symbol missing here is a point named by its two characters.
SYMBOLS: dict[str, tuple[str, str]] = {
    "/!": ("Police station", "point"), "/#": ("Digipeater", "digipeater"), "/$": ("Phone", "point"),
    "/%": ("DX cluster", "point"), "/&": ("HF gateway", "digipeater"), "/'": ("Small aircraft", "light"),
    "/(": ("Mobile satellite station", "point"), "/)": ("Wheelchair", "person"), "/*": ("Snowmobile", "vehicle"),
    "/+": ("Red Cross", "point"), "/,": ("Scouts", "point"), "/-": ("House", "house"), "/.": ("Cross", "point"),
    "//": ("Red dot", "point"), "/:": ("Fire", "point"), "/;": ("Campground", "point"),
    "/<": ("Motorcycle", "vehicle"), "/=": ("Railway engine", "vehicle"), "/>": ("Car", "vehicle"),
    "/?": ("File server", "point"), "/@": ("Hurricane forecast", "point"), "/A": ("Aid station", "point"),
    "/B": ("Bulletin board", "point"), "/C": ("Canoe", "boat"), "/E": ("Eyeball", "point"),
    "/F": ("Farm vehicle", "vehicle"), "/G": ("Grid square", "point"), "/H": ("Hotel", "point"),
    "/I": ("Internet station", "digipeater"), "/K": ("School", "point"), "/L": ("Computer", "point"),
    "/M": ("MacAPRS", "point"), "/N": ("NTS station", "point"), "/O": ("Balloon", "balloon"),
    "/P": ("Police", "vehicle"), "/R": ("Recreational vehicle", "vehicle"), "/S": ("Space shuttle", "point"),
    "/T": ("SSTV", "point"), "/U": ("Bus", "vehicle"), "/V": ("ATV", "point"),
    "/W": ("Weather service site", "weather"), "/X": ("Helicopter", "rotorcraft"), "/Y": ("Sailing boat", "boat"),
    "/Z": ("WinAPRS", "point"), "/[": ("Person", "person"), "/\\": ("Direction finding", "point"),
    "/]": ("Post office", "point"), "/^": ("Large aircraft", "large"), "/_": ("Weather station", "weather"),
    "/`": ("Dish antenna", "point"), "/a": ("Ambulance", "vehicle"), "/b": ("Bicycle", "vehicle"),
    "/c": ("Incident command post", "point"), "/d": ("Fire station", "point"), "/e": ("Horse", "person"),
    "/f": ("Fire engine", "vehicle"), "/g": ("Glider", "glider"), "/h": ("Hospital", "point"),
    "/i": ("Island", "point"), "/j": ("Jeep", "vehicle"), "/k": ("Truck", "vehicle"), "/l": ("Laptop", "point"),
    "/m": ("Mic-E repeater", "digipeater"), "/n": ("Node", "digipeater"), "/o": ("Emergency operations centre", "point"),
    "/p": ("Rover", "vehicle"), "/q": ("Grid square", "point"), "/r": ("Repeater", "digipeater"),
    "/s": ("Motor boat", "boat"), "/t": ("Truck stop", "point"), "/u": ("Lorry", "vehicle"), "/v": ("Van", "vehicle"),
    "/w": ("Water station", "point"), "/x": ("X-APRS", "point"), "/y": ("House with a Yagi", "house"),
    "\\!": ("Emergency", "emergency"), "\\#": ("Digipeater", "digipeater"), "\\$": ("Bank", "point"),
    "\\%": ("Power plant", "point"), "\\&": ("Gateway", "digipeater"), "\\'": ("Crash site", "emergency"),
    "\\(": ("Cloudy", "point"), "\\+": ("Church", "point"), "\\,": ("Scouts", "point"),
    "\\-": ("House, HF", "house"), "\\.": ("Unknown position", "point"), "\\/": ("Waypoint", "point"),
    "\\0": ("Circle", "point"), "\\8": ("Network node", "digipeater"), "\\9": ("Fuel station", "point"),
    "\\;": ("Park", "point"), "\\<": ("Weather advisory", "point"), "\\>": ("Vehicle", "vehicle"),
    "\\?": ("Information kiosk", "point"), "\\@": ("Hurricane", "point"), "\\A": ("Box", "point"),
    "\\C": ("Coastguard", "point"), "\\D": ("Depot", "point"), "\\E": ("Smoke", "point"), "\\H": ("Haze", "point"),
    "\\I": ("Rain shower", "point"), "\\K": ("Handheld radio", "point"), "\\L": ("Lighthouse", "point"),
    "\\M": ("MARS", "point"), "\\N": ("Buoy", "point"), "\\O": ("Rocket", "space"), "\\P": ("Parking", "point"),
    "\\Q": ("Earthquake", "point"), "\\R": ("Restaurant", "point"), "\\S": ("Satellite", "point"),
    "\\T": ("Thunderstorm", "point"), "\\U": ("Sunny", "point"), "\\V": ("VORTAC", "point"),
    "\\W": ("Weather service site", "weather"), "\\X": ("Pharmacy", "point"), "\\Y": ("Radio", "point"),
    "\\[": ("Wall cloud", "point"), "\\\\": ("GPS", "point"), "\\^": ("Aircraft", "small"),
    "\\_": ("Weather station", "weather"), "\\`": ("Rain", "point"), "\\a": ("Emergency network", "point"),
    "\\c": ("Civil defence", "point"), "\\d": ("DX spot", "point"), "\\e": ("Sleet", "point"),
    "\\f": ("Funnel cloud", "point"), "\\g": ("Gale", "point"), "\\h": ("Shop", "point"), "\\i": ("Point of interest", "point"),
    "\\j": ("Work zone", "point"), "\\k": ("Special vehicle", "vehicle"), "\\l": ("Area", "point"),
    "\\m": ("Value sign", "point"), "\\n": ("Triangle", "point"), "\\o": ("Small circle", "point"),
    "\\r": ("Toilets", "point"), "\\s": ("Ship", "boat"), "\\t": ("Tornado", "point"), "\\u": ("Lorry", "vehicle"),
    "\\v": ("Van", "vehicle"), "\\w": ("Flooding", "point"), "\\x": ("Obstruction", "point"),
    "\\y": ("Skywarn", "point"), "\\z": ("Shelter", "point"),
}
WEATHER_SYMBOLS = frozenset({"/_", "\\_"})

MIC_E_STANDARD = ("Emergency", "Priority", "Special", "Committed", "Returning", "In service", "En route", "Off duty")
MIC_E_TYPES = frozenset("`'\x1c\x1d")
COMPRESSED_TABLES = frozenset("/\\ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij")
OVERLAYS = frozenset("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ")

# The weather's fields in a report: the letter, its width, and its field and conversion,
# which gives None for a value that no weather has.
WEATHER_FIELDS: dict[str, tuple[int, str | None, Any]] = {
    "c": (3, "wind_direction_deg", lambda v: v % 360),
    "s": (3, "wind_speed_km_h", lambda v: v * MPH_KM_H),
    "g": (3, "wind_gust_km_h", lambda v: v * MPH_KM_H),
    "t": (3, "temperature_c", lambda v: (v - 32) * 5 / 9),
    "r": (3, "rain_1h_mm", lambda v: v * HUNDREDTH_INCH_MM),
    "p": (3, "rain_24h_mm", lambda v: v * HUNDREDTH_INCH_MM),
    "P": (3, "rain_midnight_mm", lambda v: v * HUNDREDTH_INCH_MM),
    "h": (2, "humidity_pct", lambda v: 100 if v == 0 else v),
    "b": (5, "pressure_hpa", lambda v: v / 10 if PRESSURE_HPA[0] <= v / 10 <= PRESSURE_HPA[1] else None),
    "L": (3, "luminosity_w_m2", lambda v: v),
    "l": (3, "luminosity_w_m2", lambda v: v + 1000),
    "#": (3, None, None),       # the raw rain counter, left out
}

ALTITUDE = re.compile(r"/A=(-\d{5}|\d{6})")
DAO = re.compile(r"!([A-Za-z])(.)(.)!")
BASE91_TELEMETRY = re.compile(r"\|((?:[!-{]{2}){2,7})\|")
COURSE_SPEED = re.compile(r"(\d{3})/(\d{3})")
TELEMETRY_VALUE = re.compile(r"-?(?:\d+\.?\d*|\.\d+)")
WEATHER_VALUE = re.compile(r" *-?\d+(?:\.\d*)?")     # a weather field's digits: never nan, inf nor an exponent


class Unreadable(ValueError):
    """An information field that does not read as its type says."""


@dataclass
class Report:
    """What a packet says: the fields of the station that sent it, or of
    the object or item it names (``key``), whether that object was killed,
    and the journal's line."""

    says: str
    key: str | None = None              # an object's or item's, None for the station's own
    fields: dict[str, Any] = field(default_factory=dict)
    killed: bool = False
    telemetry_names: tuple[str, str, list[str]] | None = None     # station, kind, values
    reply: bool = False                 # a message from one station to another, which a station may answer


@dataclass
class _Station:
    """What it keeps of a station beyond the core's entity: its packets
    and its telemetry's names, units, equations and bits."""

    last_s: float
    packets: int = 0
    names: list[str] = field(default_factory=list)
    units: list[str] = field(default_factory=list)
    equations: list[float] = field(default_factory=list)
    bits: str = ""


# Reading.


def text_of(value: str) -> str:
    """A field's bytes, read as Latin-1, as text: UTF-8 where they hold it,
    control characters left out, spaces trimmed."""
    decoded = value.encode("latin-1").decode("utf-8", errors="replace")
    return "".join(character for character in decoded if character >= " " and character != "\x7f").strip()


def symbol(table: str, code: str) -> tuple[str, str]:
    """A symbol's name and the shape the map draws it with: an overlay
    character in the table's place stands on the alternate table. One of no
    table is named by its two characters, by their code where they do not
    show."""
    overlaid = table in OVERLAYS
    found = SYMBOLS.get(("\\" if overlaid else table) + code)
    if found is None:
        shown = "".join(each if "!" <= each <= "~" else f"0x{ord(each):02X}" for each in table + code)
        return f"Symbol {shown}", "point"
    name, shape = found
    return (f"{name} ({table})" if overlaid else name), shape


BASE91_FIRST, BASE91_LAST = "!", "{"     # the digits 0 and 90 of base 91


def base91(characters: str) -> int:
    value = 0
    for character in characters:
        digit = ord(character) - ord(BASE91_FIRST)
        if not 0 <= digit <= 90:
            raise Unreadable("not base 91")
        value = value * 91 + digit
    return value


def _centred(minutes: float, ambiguity: int) -> float:
    """Minutes at their box's centre for ``ambiguity`` digits left out."""
    if ambiguity == 0:
        return minutes
    box = (0.0, 0.1, 1.0, 10.0, 60.0)[ambiguity]
    return math.floor(minutes / box + 1e-9) * box + box / 2


def uncompressed(text: str) -> tuple[float, float, str, str, int, str]:
    """``DDMM.hhN`` + table + ``DDDMM.hhE`` + code: the latitude and
    longitude, the symbol's table and code, the ambiguity and the rest."""
    if len(text) < 19 or text[4] != "." or text[14] != ".":
        raise Unreadable("not a position")
    latitude, longitude = text[:8], text[9:18]
    hemisphere, side = latitude[7], longitude[8]
    if hemisphere not in "NSns" or side not in "EWew":
        raise Unreadable("not a position")
    ambiguity = sum(character == " " for character in latitude[2:7])
    digits = latitude[:7].replace(" ", "0")
    if not (digits[:4] + digits[5:]).isdigit():
        raise Unreadable("not a position")
    lon_digits = longitude[:8].replace(" ", "0")
    if not (lon_digits[:5] + lon_digits[6:]).isdigit():
        raise Unreadable("not a position")
    lat_minutes, lon_minutes = float(digits[2:]), float(lon_digits[3:])
    if lat_minutes >= 60 or lon_minutes >= 60:
        raise Unreadable("minutes beyond 59")
    lat = int(digits[:2]) + _centred(lat_minutes, ambiguity) / 60
    lon = int(lon_digits[:3]) + _centred(lon_minutes, ambiguity) / 60
    lat, lon = (-lat if hemisphere in "Ss" else lat), (-lon if side in "Ww" else lon)
    _check_position(lat, lon)
    return lat, lon, text[8], text[18], ambiguity, text[19:]


def _check_position(latitude: float, longitude: float) -> None:
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise Unreadable("a position off the Earth")


def compressed(text: str) -> tuple[float, float, str, str, dict[str, float], str]:
    """The 13 characters of a compressed position: the latitude and
    longitude, the table and code, the course and speed, range or
    altitude, and the rest."""
    if len(text) < 13 or text[0] not in COMPRESSED_TABLES:
        raise Unreadable("not a compressed position")
    table = text[0]
    if "a" <= table <= "j":
        table = chr(ord(table) - ord("a") + ord("0"))      # a to j stand for the overlays 0 to 9
    lat = 90 - base91(text[1:5]) / 380926
    lon = -180 + base91(text[5:9]) / 190463
    _check_position(lat, lon)
    code, c, s, kind = text[9], text[10], text[11], text[12]
    extra: dict[str, float] = {}
    if c != " ":
        c_value, s_value = ord(c) - 33, ord(s) - 33
        if not (0 <= c_value <= 90 and 0 <= s_value <= 90):
            raise Unreadable("not base 91")
        if ((ord(kind) - 33) & 0x18) == 0x10:       # from a GGA sentence: the altitude
            extra["altitude_ft"] = 1.002 ** (c_value * 91 + s_value)
        elif c_value <= 89:
            extra["course_deg"] = (c_value * 4) % 360
            extra["speed_kt"] = 1.08 ** s_value - 1
    return lat, lon, table, code, extra, text[13:]


def with_dao(lat: float, lon: float, comment: str) -> tuple[float, float, str]:
    """The DAO extension's extra digits added, and taken out of the comment;
    a DAO whose digits are neither digits nor base 91 adds nothing."""
    found = DAO.search(comment)
    if found is None:
        return lat, lon, comment
    datum, a, o = found.groups()
    comment = comment[:found.start()] + comment[found.end():]
    if datum.isupper() and a.isdigit() and o.isdigit():
        extra_lat, extra_lon = int(a) * 0.001, int(o) * 0.001         # thousandths of a minute
    elif datum.islower() and all(BASE91_FIRST <= character <= BASE91_LAST for character in a + o):
        extra_lat, extra_lon = (base91(a) / 91 * 0.01), (base91(o) / 91 * 0.01)    # up to a hundredth
    else:
        return lat, lon, comment
    lat += math.copysign(extra_lat / 60, lat)
    lon += math.copysign(extra_lon / 60, lon)
    return lat, lon, comment


def altitude(comment: str) -> tuple[float | None, str]:
    """``/A=`` in feet, in metres, and the comment without it."""
    found = ALTITUDE.search(comment)
    if found is None:
        return None, comment
    return int(found.group(1)) * FOOT_M, comment[:found.start()] + comment[found.end():]


def weather(text: str, wind_given: bool) -> tuple[dict[str, float], str]:
    """A weather report's fields, in metric units, read until a letter it
    does not know, and the rest. ``s`` is the wind's speed only right
    after ``c`` in a report without a position; after a position's wind,
    or anywhere else, it is the snowfall, which is left out."""
    fields: dict[str, float] = {}
    index = 0
    previous = ""
    while index < len(text):
        letter = text[index]
        if letter == "s" and (wind_given or previous != "c"):
            width, key, convert = 3, None, None
        elif letter in WEATHER_FIELDS:
            width, key, convert = WEATHER_FIELDS[letter]
        else:
            break
        value = text[index + 1:index + 1 + width]
        if len(value) < width:
            break
        if key is not None and not set(value) <= {".", " "}:      # else unknown, or left out
            if not WEATHER_VALUE.fullmatch(value):
                break
            converted = convert(float(value))
            if converted is not None:
                fields[key] = round(converted, 1)
        previous = letter
        index += 1 + width
    return fields, text[index:]


def comment_telemetry(comment: str) -> tuple[list[float], int | None, int | None, str]:
    """The base-91 telemetry of a comment: its values, sequence and bits,
    and the comment without it."""
    found = BASE91_TELEMETRY.search(comment)
    if found is None:
        return [], None, None, comment
    pairs = [base91(found.group(1)[index:index + 2]) for index in range(0, len(found.group(1)), 2)]
    sequence, values = pairs[0], pairs[1:]
    bits = None
    if len(values) == 6:
        values, bits = values[:5], values[5] & 0xFF
    return [float(value) for value in values], sequence, bits, comment[:found.start()] + comment[found.end():]


def mic_e(destination: str, information: str) -> tuple[dict[str, Any], str, str, str]:
    """A Mic-E packet: its fields, the symbol's table and code, and its
    comment, the radio's prefix and suffix taken out."""
    if len(destination) != 6 or len(information) < 9:
        raise Unreadable("not a Mic-E packet")
    digits, bits, custom = "", [], False
    north = west = offset = False
    ambiguity = 0
    for index, character in enumerate(destination):
        if "0" <= character <= "9":
            digit, bit = character, 0
        elif "A" <= character <= "K" and index < 3:
            digit, bit, custom = (" " if character == "K" else str(ord(character) - ord("A"))), 1, True
        elif character == "L":
            digit, bit = " ", 0
        elif "P" <= character <= "Z":
            digit, bit = (" " if character == "Z" else str(ord(character) - ord("P"))), 1
        else:
            raise Unreadable("not a Mic-E destination")
        if digit == " ":
            ambiguity += 1
        elif ambiguity and index < 6:
            raise Unreadable("an ambiguous digit before a known one")
        digits += digit
        if index < 3:
            bits.append(bit)
        upper = "P" <= character <= "Z"
        if index == 3:
            north = upper
        elif index == 4:
            offset = upper
        elif index == 5:
            west = upper
    if ambiguity > 4:
        raise Unreadable("too ambiguous")
    padded = digits.replace(" ", "0")
    lat = int(padded[:2]) + _centred(int(padded[2:4]) + int(padded[4:]) / 100, ambiguity) / 60
    degrees = ord(information[1]) - 28 + (100 if offset else 0)
    if 180 <= degrees <= 189:
        degrees -= 80
    elif 190 <= degrees <= 199:
        degrees -= 190
    minutes = ord(information[2]) - 28
    if minutes >= 60:
        minutes -= 60
    hundredths = ord(information[3]) - 28
    if not (0 <= degrees <= 179 and 0 <= minutes <= 59 and 0 <= hundredths <= 99):
        raise Unreadable("not a Mic-E longitude")
    lon = degrees + _centred(minutes + hundredths / 100, ambiguity) / 60
    lat, lon = (lat if north else -lat), (-lon if west else lon)
    _check_position(lat, lon)
    speed = (ord(information[4]) - 28) * 10 + (ord(information[5]) - 28) // 10
    course = ((ord(information[5]) - 28) % 10) * 100 + ord(information[6]) - 28
    if speed >= 800:
        speed -= 800
    if course >= 400:
        course -= 400
    if not (0 <= speed < 800 and 0 <= course <= 360):
        raise Unreadable("not a Mic-E speed and course")
    fields: dict[str, Any] = {"latitude": round(lat, 7), "longitude": round(lon, 7),
                              "speed_km_h": round(speed * KNOT_KM_H, 1)}
    if course:
        fields["course_deg"] = course % 360
    index = 4 * bits[0] + 2 * bits[1] + bits[2]
    if index == 0:
        fields["mic_e"] = "Emergency"
    elif custom and any(bit and "P" <= destination[position] <= "Z" for position, bit in enumerate(bits)):
        fields["mic_e"] = "Unknown"
    elif custom:
        fields["mic_e"] = f"Custom-{7 - index}"
    else:
        fields["mic_e"] = MIC_E_STANDARD[index]
    code, table = information[7], information[8]
    comment = information[9:]
    # The radio's type: a prefix, and for some a suffix at the end (APRS 1.2).
    if comment[:1] in (">", "]", "`", "'"):
        prefix, comment = comment[0], comment[1:]
        if prefix == ">" and comment[-1:] in ("=", "^", "&"):
            comment = comment[:-1]
        elif prefix == "]" and comment[-1:] == "=":
            comment = comment[:-1]
        elif prefix in ("`", "'") and len(comment) >= 2 and comment[-2] in "_|":
            comment = comment[:-2]
    # The altitude, three base-91 characters and "}", first after the type.
    if len(comment) >= 4 and comment[3] == "}":
        try:
            fields["altitude_m"] = round(base91(comment[:3]) - 10000.0)
            comment = comment[4:]
        except Unreadable:
            pass
    return fields, table, code, comment


# Packets.


def position_fields(lat: float, lon: float, table: str, code: str, comment: str, *,
                    extra: Mapping[str, float] | None = None, precise: bool = True) -> tuple[dict[str, Any], str]:
    """A position's fields: the place, the symbol, course and speed or the
    weather, the altitude and telemetry; and the comment left."""
    fields: dict[str, Any] = {}
    name, shape = symbol(table, code)
    fields["symbol"], fields["shape"] = name, shape
    is_weather = table + code in WEATHER_SYMBOLS
    extra = dict(extra or {})
    wind = False
    if is_weather:
        if "course_deg" in extra:
            fields["wind_direction_deg"] = round(extra.pop("course_deg"))
            fields["wind_speed_km_h"] = round(extra.pop("speed_kt") * KNOT_KM_H, 1)
            wind = True
        found = COURSE_SPEED.match(comment)
        if found is not None:
            direction, speed = int(found.group(1)), int(found.group(2))
            fields["wind_direction_deg"] = direction % 360
            fields["wind_speed_km_h"] = round(speed * MPH_KM_H, 1)
            comment, wind = comment[7:], True
        elif comment[:7] in ("   /   ", ".../..."):
            comment, wind = comment[7:], True
        read, comment = weather(comment, wind)
        fields.update(read)
    else:
        if "course_deg" in extra:
            fields["course_deg"] = round(extra.pop("course_deg")) % 360
            fields["speed_km_h"] = round(extra.pop("speed_kt") * KNOT_KM_H, 1)
        found = COURSE_SPEED.match(comment)
        if found is not None:
            course, speed = int(found.group(1)), int(found.group(2))
            if 0 < course <= 360:
                fields["course_deg"] = course % 360
            fields["speed_km_h"] = round(speed * KNOT_KM_H, 1)
            comment = comment[7:]
    if "altitude_ft" in extra:
        fields["altitude_m"] = round(extra["altitude_ft"] * FOOT_M)
    feet_m, comment = altitude(comment)
    if feet_m is not None:
        fields["altitude_m"] = round(feet_m)
    if precise:
        lat, lon, comment = with_dao(lat, lon, comment)
    else:
        comment = DAO.sub("", comment, count=1)
    fields["latitude"], fields["longitude"] = round(lat, 7), round(lon, 7)
    return fields, comment


def _shown(key: str) -> str:
    """Where a journal's line shows a field in the units an interface
    chooses: the field's key between braces, which the message carries
    beside it (``JOURNAL_UNITS``)."""
    return "{" + key + "}"


def _place_says(fields: Mapping[str, Any]) -> str:
    """A position's line in the journal."""
    said = f"{fields['latitude']:.5f}, {fields['longitude']:.5f}"
    if "speed_km_h" in fields:
        said += f", {_shown('speed_km_h')}"
    if "altitude_m" in fields:
        said += f", {_shown('altitude_m')}"
    return ", ".join([said, *_weather_said(fields)])


def _weather_says(fields: Mapping[str, Any]) -> str:
    """A weather report's line in the journal."""
    return ", ".join(_weather_said(fields)) or "without a value"


def _weather_said(fields: Mapping[str, Any]) -> list[str]:
    """What a journal's line says of the weather, a weather report's or
    a weather station's position's, object's or item's."""
    said = []
    if "temperature_c" in fields:
        said.append(f"{fields['temperature_c']:g} °C")
    if "wind_speed_km_h" in fields:
        direction = fields.get("wind_direction_deg")
        said.append(f"wind {_shown('wind_speed_km_h')}" + ("" if direction is None else f" from {direction:g}°"))
    if "wind_gust_km_h" in fields:
        said.append(f"gusts {_shown('wind_gust_km_h')}")
    if "humidity_pct" in fields:
        said.append(f"{fields['humidity_pct']:g}%")
    if "pressure_hpa" in fields:
        said.append(f"{fields['pressure_hpa']:g} hPa")
    if "rain_1h_mm" in fields:
        said.append(f"rain {fields['rain_1h_mm']:g} mm in the hour")
    return said


def _journal_values(report: Report) -> dict[str, float]:
    """The values that ``report``'s line shows between braces, which the
    message carries under their keys for an interface to convert. A line
    that a station's text alone made, a status or a message, carries none:
    braces in it stay as they came."""
    return {key: report.fields[key] for key in JOURNAL_UNITS
            if key in report.fields and _shown(key) in report.says
            and isinstance(report.fields[key], (int, float)) and math.isfinite(report.fields[key])}


def _skip_timestamp(text: str) -> str:
    """A 7-character timestamp, DDHHMMz, DDHHMM/ or HHMMSSh, taken off."""
    if len(text) < 7 or not text[:6].isdigit() or text[6] not in "zh/":
        raise Unreadable("not a timestamp")
    return text[7:]


def _position(text: str) -> tuple[dict[str, Any], str]:
    """An uncompressed or compressed position and its extensions."""
    if text[:1].isdigit():
        lat, lon, table, code, ambiguity, rest = uncompressed(text)
        return position_fields(lat, lon, table, code, rest, precise=ambiguity == 0)
    lat, lon, table, code, extra, rest = compressed(text)
    return position_fields(lat, lon, table, code, rest, extra=extra, precise=False)


def _finish(fields: dict[str, Any], comment: str) -> tuple[dict[str, Any], list[float], int | None, int | None]:
    """The comment's base-91 telemetry taken out, and the comment kept."""
    values, sequence, bits, comment = comment_telemetry(comment)
    comment = text_of(comment)
    if comment:
        fields["comment"] = comment
    return fields, values, sequence, bits


def read(packet: ax25.Packet) -> Report:
    """What ``packet`` says (module docstring). Raises Unreadable, or
    another ValueError, for an information field that does not read as its
    type says, which the caller keeps as text."""
    information = packet.information.decode("latin-1")
    if not information:
        raise Unreadable("no information")
    kind, body = information[0], information[1:]
    if kind in "!=":
        fields, comment = _position(body)
        return _station_position(fields, comment)
    if kind in "/@":
        fields, comment = _position(_skip_timestamp(body))
        return _station_position(fields, comment)
    if kind in MIC_E_TYPES:
        fields, table, code, comment = mic_e(packet.destination.call_sign, information)
        name, shape = symbol(table, code)
        fields["symbol"], fields["shape"] = name, shape
        feet_m, comment = altitude(comment)
        if feet_m is not None:
            fields["altitude_m"] = round(feet_m)
        fields["latitude"], fields["longitude"], comment = with_dao(fields["latitude"], fields["longitude"], comment)
        fields["latitude"], fields["longitude"] = round(fields["latitude"], 7), round(fields["longitude"], 7)
        report = _station_position(fields, comment)
        report.says = f"{report.says} · {fields['mic_e']}"
        return report
    if kind == ";":
        return _object(body)
    if kind == ")":
        return _item(body)
    if kind == ":":
        return _message(body)
    if kind == ">":
        status = body
        if len(status) >= 7 and status[:6].isdigit() and status[6] == "z":
            status = status[7:]
        status = text_of(status)
        return Report(f"Status: {status}", fields={"status": status})
    if kind == "_":
        if len(body) < 8 or not body[:8].isdigit():
            raise Unreadable("not a weather report")
        fields, _ = weather(body[8:], False)
        if not fields:
            raise Unreadable("no weather")
        return Report(f"Weather {_weather_says(fields)}", fields=fields)
    if kind == "T" and body[:1] == "#":
        return _telemetry(body[1:])
    if kind == "}":
        return Report(f"Third-party packet: {text_of(body)}")
    raise Unreadable("kept as text")


def _station_position(fields: dict[str, Any], comment: str) -> Report:
    fields, values, _, bits = _finish(fields, comment)
    if values:
        fields["_telemetry"] = (values, bits)
    return Report(f"Position {_place_says(fields)}", fields=fields)


def _object(body: str) -> Report:
    if len(body) < 10 + 7 or body[9] not in "*_":
        raise Unreadable("not an object")
    name = text_of(body[:9])
    if not name:
        raise Unreadable("an object without a name")
    key = "*" + name
    if body[9] == "_":
        return Report(f"Object {name} killed", key=key, killed=True)
    fields, comment = _position(_skip_timestamp(body[10:]))
    fields, _, _, _ = _finish(fields, comment)
    fields.update(name=name, kind="object", outlined=True)
    return Report(f"Object {name} at {_place_says(fields)}", key=key, fields=fields)


def _item(body: str) -> Report:
    end = next((index for index in range(3, min(len(body), 10)) if body[index] in "!_"), None)
    if end is None:
        raise Unreadable("not an item")
    name = text_of(body[:end])
    if not name:
        raise Unreadable("an item without a name")
    key = "*" + name
    if body[end] == "_":
        return Report(f"Item {name} killed", key=key, killed=True)
    fields, comment = _position(body[end + 1:])
    fields, _, _, _ = _finish(fields, comment)
    fields.update(name=name, kind="item", outlined=True)
    return Report(f"Item {name} at {_place_says(fields)}", key=key, fields=fields)


def _message(body: str) -> Report:
    if len(body) < 10 or body[9] != ":":
        raise Unreadable("not a message")
    addressee, text = body[:9].strip(), body[10:]
    if not addressee:
        raise Unreadable("a message without an addressee")
    for kind in ("PARM.", "UNIT.", "EQNS.", "BITS."):
        if text.startswith(kind):
            values = [text_of(value) for value in text[len(kind):].split(",")]
            report = Report(f"Telemetry {kind[:-1].lower()} for {addressee}")
            report.telemetry_names = (addressee, kind[:-1], values)
            return report
    number = None
    if "{" in text:
        text, number = text.split("{", 1)
        number = text_of(number) or None
    text = text_of(text)
    for word, said in (("ack", "Acknowledgement"), ("rej", "Rejection")):
        if text.startswith(word) and 1 <= len(text) - 3 <= 5 and text[3:].isalnum():
            return Report(f"{said} to {addressee} of {text[3:]}")
    if addressee.startswith("BLN") and len(addressee) >= 4:
        which = addressee[3]
        kind = "Bulletin" if which.isdigit() else "Announcement"
        group = addressee[4:]
        return Report(f"{kind} {which}{f' to {group}' if group else ''}: {text}")
    return Report(f"Message to {addressee}: {text}" + (f" (number {number})" if number else ""), reply=True)


def _telemetry(body: str) -> Report:
    """``T#``, then the sequence, up to five values and, after five, the
    eight bits, the first bit B1."""
    parts = body.split(",")
    if parts[0].startswith("MIC"):         # "T#MIC199,...": the sequence's comma left out
        sequence, rest = "MIC", ([parts[0][3:]] if parts[0][3:] else []) + parts[1:]
    else:
        sequence, rest = text_of(parts[0]), parts[1:]
    values: list[float] = []
    for part in rest[:5]:
        if TELEMETRY_VALUE.fullmatch(part.strip()) is None:
            break
        values.append(float(part))
    if not values:
        raise Unreadable("telemetry without a value")
    bits = None
    if len(values) == 5 and len(rest) > 5 and len(rest[5]) >= 8 and set(rest[5][:8]) <= {"0", "1"}:
        bits = int(rest[5][:8][::-1], 2)
    return Report(f"Telemetry {sequence}", fields={"_telemetry": (values, bits)})


# The writers (module docstring).

BEACON_S = 30 * 60.0            # the position beacon's interval by default,
BEACON_LEAST_S = 10 * 60.0      # and at least


@dataclass(frozen=True)
class Settings:
    """The transmit functions' settings (aprsfunctions.py), their defaults
    without anything personal: the beacon's interval, symbol (its table and
    code), comment and path, and the path of the station's messages and
    acknowledgements. Shown greyed under their functions; no setting, file
    or client changes them while transmission is off."""

    interval_s: float = BEACON_S
    table: str = "/"
    code: str = "-"
    comment: str = ""
    path: tuple[str, ...] = ("WIDE1-1",)
    message_path: tuple[str, ...] = ("WIDE1-1",)

    def __post_init__(self) -> None:
        if not self.interval_s >= BEACON_LEAST_S:
            raise ValueError(f"a beacon's interval is {BEACON_LEAST_S / 60:g} minutes at least")


SETTINGS = Settings()

COMMENT_LENGTH = 43             # a position's comment, at most, without a timestamp
MESSAGE_LENGTH = 67             # a message's text, at most
ADDRESSEE_LENGTH = 9
MESSAGE_NUMBER_LENGTH = 5
UNSENT = frozenset("|~")        # reserved in any field APRS sends
UNSENT_IN_MESSAGES = UNSENT | {"{"}


def _sendable(text: str, limit: int, unsent: frozenset[str], what: str) -> str:
    if len(text) > limit:
        raise ValueError(f"{what} holds {limit} characters at most, not {len(text)}")
    if not text.isascii() or any(character < " " or character == "\x7f" or character in unsent
                                 for character in text):
        raise ValueError(f"{what} holds printable ASCII alone, without {' '.join(sorted(unsent))}")
    return text


def _hundredths(value: float, degree_digits: int) -> str:
    """``DDMM.hh`` or ``DDDMM.hh``, the minutes to the hundredth, rounded."""
    hundredths = round(abs(value) * 6000)
    degrees, hundredths = divmod(hundredths, 6000)
    return f"{degrees:0{degree_digits}d}{hundredths // 100:02d}.{hundredths % 100:02d}"


def position_field(latitude: float, longitude: float, table: str, code: str, comment: str = "",
                   messaging: bool = True) -> bytes:
    """An uncompressed position, ``=`` for a station that takes messages,
    ``!`` for one that does not, at the hundredth of a minute, about 18 m,
    with its symbol, ``table`` the primary (``/``), the alternate (``\\``)
    or an overlay on it, and ``comment``."""
    if not (math.isfinite(latitude) and math.isfinite(longitude) and -90 <= latitude <= 90
            and -180 <= longitude <= 180):
        raise ValueError("a position's latitude is within ±90° and its longitude within ±180°")
    if not (len(table) == 1 and (table in "/\\" or table in OVERLAYS)):
        raise ValueError(f"a symbol's table is /, \\ or an overlay, not {table!r}")
    if not (len(code) == 1 and "!" <= code <= "~"):
        raise ValueError(f"a symbol's code is a printable character, not {code!r}")
    _sendable(comment, COMMENT_LENGTH, UNSENT, "A position's comment")
    lat = _hundredths(latitude, 2) + ("N" if latitude >= 0 else "S")
    lon = _hundredths(longitude, 3) + ("E" if longitude >= 0 else "W")
    return f"{'=' if messaging else '!'}{lat}{table}{lon}{code}{comment}".encode("ascii")


def _addressee(addressee: str) -> str:
    if not addressee.strip() or addressee != addressee.strip():
        raise ValueError("a message's addressee is named, without spaces around it")
    return _sendable(addressee, ADDRESSEE_LENGTH, UNSENT | {":"}, "An addressee").ljust(ADDRESSEE_LENGTH)


def _number(number: str) -> str:
    if not (1 <= len(number) <= MESSAGE_NUMBER_LENGTH and number.isascii() and number.isalnum()):
        raise ValueError(f"a message's number is 1 to {MESSAGE_NUMBER_LENGTH} letters and digits, not {number!r}")
    return number


def message_field(addressee: str, text: str, number: str | None = None) -> bytes:
    """A message to ``addressee``, a call sign or a group, up to nine
    characters; ``number``, when given, asks for its acknowledgement."""
    body = _sendable(text, MESSAGE_LENGTH, UNSENT_IN_MESSAGES, "A message's text")
    suffix = "" if number is None else "{" + _number(number)
    return f":{_addressee(addressee)}:{body}{suffix}".encode("ascii")


def ack_field(addressee: str, number: str) -> bytes:
    """The acknowledgement to ``addressee`` of its message ``number``."""
    return f":{_addressee(addressee)}:ack{_number(number)}".encode("ascii")


# The plugin.


def _finite(fields: dict[str, Any]) -> dict[str, Any]:
    """The fields, those that are not finite numbers left out."""
    return {key: value for key, value in fields.items()
            if not (isinstance(value, float) and not math.isfinite(value))}


class AprsDecoder:
    """APRS's decoder (module docstring), for a channel at its rate or the
    VFO's audio at 12 kHz, as its settings say."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._fm: FmAudio | None = None
        if settings.get("listen", "channel") == "channel":
            if abs(rate_hz - CHANNEL_RATE_HZ) > CHANNEL_RATE_HZ * RATE_TOLERANCE:
                raise ValueError(f"its channel comes at {rate_hz:g} Hz, not {CHANNEL_RATE_HZ:g}")
            self._fm = FmAudio(CHANNEL_RATE_HZ)
        elif rate_hz != AUDIO_RATE_HZ:
            raise ValueError(f"the VFO's audio comes at {rate_hz:g} Hz, not {AUDIO_RATE_HZ:g}")
        self._demodulator = AfskDemodulator()
        self.stations = Stations()

    def carry(self, previous: AprsDecoder) -> None:
        """Keep what ``previous``, the decoder that new settings or a new
        rate replaced while the plugin runs (the core's ``Decoder``), knew
        of the stations: their counts of packets, which restart only with
        the plugin, and their telemetry's names, units, equations and bits."""
        self.stations = previous.stations

    def process(self, block: Block) -> Output | None:
        if self._fm is not None:
            audio = self._fm.process(np.asarray(block.samples, np.complex64))
        else:
            audio = np.asarray(block.samples, np.float64)
        packets = self._demodulator.process(audio)
        if not packets:
            return None
        output = Output()
        for packet in packets:
            self.stations.read(packet, block.time_s, output)
        self.stations.forget(block.time_s)
        return output


class Stations:
    """What it knows of the stations heard, and what each packet of theirs
    gives an ``Output``: APRS's, or LoRa APRS's (plugins/lora.py), whose
    packets another modulation carries."""

    def __init__(self) -> None:
        self._stations: dict[str, _Station] = {}

    def read(self, packet: ax25.Packet, now_s: float, output: Output) -> None:
        """Put in ``output`` what ``packet``, heard at ``now_s``, says: its
        station's entity, its object's or item's, its message, its line of
        the saved journal and its frame."""
        source = str(packet.source)
        frame = packet.tnc2()
        try:
            report = read(packet)
        except (ValueError, IndexError, KeyError, OverflowError, ZeroDivisionError):
            report = Report(text_of(packet.information.decode("latin-1")) or "Empty")
        station = self._station(source, now_s)
        station.packets += 1
        path = ",".join(frame.split(":", 1)[0].split(",")[1:])
        heard: dict[str, Any] = {"callsign": source, "path": path, "packets": station.packets}
        if report.telemetry_names is not None:
            self._name_telemetry(*report.telemetry_names, now_s)
        fields = dict(report.fields)
        telemetry = fields.pop("_telemetry", None)
        if telemetry is not None:
            fields["telemetry"] = self._telemetry_text(station, *telemetry)
        if report.key is None:
            heard.update(fields)
        elif report.killed:
            output.entities.pop(report.key, None)
            if report.key not in output.gone:
                output.gone.append(report.key)
        else:
            if report.key in output.gone:
                output.gone.remove(report.key)
            output.entities.setdefault(report.key, {}).update(_finite({**fields, "by": source}))
        output.entities.setdefault(source, {}).update(_finite(heard))
        output.messages.append({"frame": frame, "says": report.says, **_journal_values(report),
                                **({"reply": source} if report.reply else {})})
        output.journal.append((now_s, packet.tnc2(raw=True)))
        output.frames.append(packet.frame)

    def _station(self, key: str, now_s: float) -> _Station:
        station = self._stations.pop(key, None) or _Station(now_s)
        station.last_s = now_s
        self._stations[key] = station       # the latest heard last
        return station

    def forget(self, now_s: float) -> None:
        """The stations unheard for an hour, and the oldest beyond
        KEPT_STATIONS, leave."""
        for key in list(self._stations):
            if now_s - self._stations[key].last_s < STATION_S and len(self._stations) <= KEPT_STATIONS:
                break
            del self._stations[key]

    def _name_telemetry(self, addressee: str, kind: str, values: list[str], now_s: float) -> None:
        station = self._station(addressee, now_s)
        if kind == "PARM":
            station.names = values[:13]
        elif kind == "UNIT":
            station.units = values[:13]
        elif kind == "EQNS":
            coefficients = []
            for value in values[:15]:
                try:
                    number = float(value)
                except ValueError:
                    number = math.nan
                coefficients.append(number if math.isfinite(number) else math.nan)
            station.equations = coefficients
        elif kind == "BITS":
            # Eight bits' senses, or none: anything else leaves the default.
            sense = values[0][:8] if values else ""
            station.bits = sense if len(sense) == 8 and set(sense) <= {"0", "1"} else ""

    @staticmethod
    def _telemetry_text(station: _Station, values: list[float], bits: int | None) -> str:
        """The values named, scaled and in their units, as its station's
        definitions say, and the bits that are on."""
        said = []
        for index, raw in enumerate(values[:5]):
            name = station.names[index] if index < len(station.names) and station.names[index] else f"A{index + 1}"
            unit = station.units[index] if index < len(station.units) else ""
            value = raw
            coefficients = station.equations[3 * index:3 * index + 3]
            if len(coefficients) == 3 and all(math.isfinite(coefficient) for coefficient in coefficients):
                a, b, c = coefficients
                scaled = a * raw * raw + b * raw + c
                if math.isfinite(scaled):
                    value = scaled
            said.append(f"{name} {value:.4g}{f' {unit}' if unit else ''}")
        if bits is not None:
            # A bit is on where it equals its sense, 1 unless BITS. says;
            # where the station named some bits, those alone are told.
            sense = station.bits or "11111111"
            named = station.names[5:13]
            on = []
            for index in range(8):
                name = named[index] if index < len(named) else ""
                if ((bits >> index) & 1) == int(sense[index]) and (name or not any(named)):
                    on.append(name or f"B{index + 1}")
            said.append("on: " + (", ".join(on) if on else "none"))
        return ", ".join(said)


class KissClient:
    """One client of the KISS output on ``radio``, from its connection to
    its close (``core.OutputConnection``): its bytes read as KISS frames
    (``ax25.KissDecoder``), each frame completed, data or a TNC's
    parameter, handed to ``transmit.request``, which refuses it while
    Radiolack does not transmit, counts it for APRS's state and logs it at
    most once a minute; none is transmitted nor queued here. A client that
    keeps to KISS stays connected, whatever it asks; one that sends a frame
    beyond ``ax25.KISS_LIMIT``, more than ``KISS_PENDING_LIMIT`` bytes
    without an FEND, or more than ``KISS_FRAMES_PER_S`` frames within a
    second, is to be dropped: the core hands every read here at once, on
    the radio's event loop, and holds none, so these are the client's
    bounds, the last one keeping a flood of frames from holding that loop.
    ``plugin`` is the one that serves the output, APRS or LoRa, which
    counts them; ``clock`` gives the time in seconds, the tests' own."""

    def __init__(self, radio: int, plugin: str = "aprs", *, clock: Callable[[], float] = time.monotonic) -> None:
        self._radio = radio
        self._plugin = plugin
        self._clock = clock
        self._decoder: ax25.KissDecoder | None = ax25.KissDecoder()
        self._pending = 0           # bytes since the latest FEND, kept or dropped
        self._second_s = -math.inf  # when the latest second of frames began
        self._frames = 0            # the frames completed within it

    def receive(self, data: bytes) -> bool:
        """The client's bytes as they came; False once it is to be
        dropped, and then nothing more read."""
        if self._decoder is None:
            return False
        now_s = self._clock()
        if now_s - self._second_s >= 1.0:
            self._second_s, self._frames = now_s, 0
        end = data.rfind(ax25.FEND)
        self._pending = self._pending + len(data) if end < 0 else len(data) - end - 1
        allowed = KISS_FRAMES_PER_S - self._frames
        frames = self._decoder.push(data, most=allowed)
        self._frames += len(frames)
        for frame in frames[:allowed]:
            transmit.request("kiss", self._plugin, self._radio, frame)
        if self._decoder.too_long or self._pending > KISS_PENDING_LIMIT or self._frames > KISS_FRAMES_PER_S:
            self._decoder = None
            return False
        return True

    def close(self) -> None:
        """The client went: a frame it left unfinished is dropped."""
        self._decoder = None


def kiss(frames: Sequence[bytes]) -> bytes:
    """Frames as received, each a KISS data frame on port 0."""
    return b"".join(ax25.kiss_frame(frame) for frame in frames)


def _channel(settings: Mapping[str, Value]) -> ChannelInput | None:
    frequency_hz = float(settings.get("frequency_hz", 0))
    if frequency_hz <= 0:
        return None
    return ChannelInput(frequency_hz, WIDTHS_HZ.get(str(settings.get("width")), WIDTHS_HZ["12.5"]), CHANNEL_RATE_HZ)


PLUGIN = Plugin(
    id="aprs", name="APRS", family="open", input="channel",
    rates=(AUDIO_RATE_HZ, CHANNEL_RATE_HZ * (1 + RATE_TOLERANCE)),
    make=AprsDecoder, settings=(LISTEN, FREQUENCY, WIDTH), views=("map", "table", "journal"),
    channel=_channel, entity_s=STATION_S, input_setting="listen", modes=("NFM",),
    entity_names=("station", "stations"), track_s=STATION_S, journal="TNC2",
    outputs=(LocalOutput("kiss", "KISS", KISS_PORT, kiss, KissClient),),
    # Shown greyed: Radiolack does not transmit (outputs-and-transmit.md, Inventory and The interface).
    transmit=(TransmitFunction("beacon", "Position beacon", f"Your position every {SETTINGS.interval_s / 60:g} min",
                               settings=(("Interval", f"{SETTINGS.interval_s / 60:g} min"),
                                         ("Symbol", symbol(SETTINGS.table, SETTINGS.code)[0]),
                                         ("Comment", SETTINGS.comment), ("Path", ",".join(SETTINGS.path)))),
              TransmitFunction("acks", "Acknowledgements", "Answer messages sent to you"),
              TransmitFunction("messages", "Messages", "Send and reply from the journal",
                               settings=(("Path", ",".join(SETTINGS.message_path)),)),
              TransmitFunction("digipeating", "Digipeating", "Repeat frames that ask for it"),
              TransmitFunction("kiss", "Frames from KISS", "Transmit what KISS programs send")),
    # The suggestion starts its channel, wider on a satellite's entry for its Doppler (plugins.md, APRS).
    suggested={"": {"listen": "channel", "width": "12.5"}, "satellite": {"listen": "channel", "width": "20"}})
