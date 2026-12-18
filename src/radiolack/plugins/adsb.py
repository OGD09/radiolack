"""ADS-B, the first plugin (docs/design/plugins.md, ADS-B): the aircraft
within reach, from the Mode S frames that ``mode_s.FrameFinder`` finds in
the whole receiver's samples at 1090 MHz.

Its messages are read as DO-260B lays them out, in the 56 bits that an
extended squitter carries after its address:

- DF 17, and DF 18 with CF 0 (an ICAO address) or CF 1 (another
  address, its key starting with "~"); DF 18's other formats, TIS-B and
  ADS-R, which a ground station sends of others, are left out. DF 11,
  the acquisition squitter, tells an address heard.
- Type codes 1 to 4, the call sign: eight characters of ICAO's six-bit
  code, read from its table; one outside it, the message is left out.
  And the emitter category, which the type code's set (4 for A, 3 for B,
  2 for C) and the message's three bits name: its name, and the shape
  that the map draws it with; none for "no information" and the
  reserved ones, set D's included.
- 9 to 18, the airborne position with the barometric altitude, and 20 to
  22, with the GNSS height, whose position alone is read: the altitude
  in 25 ft steps where its Q bit is set, in Gillham's code otherwise;
  the position in CPR. An even and an odd frame within ten seconds of
  each other place the aircraft wherever it is (global decoding); then
  each frame alone, near its latest position, within a minute (local
  decoding). A position farther from the latest than the aircraft could
  fly meanwhile, at 1,000 kt and two nautical miles more, is left out,
  and global decoding starts again. A position placed a minute ago
  (``LOCAL_S``) or longer is stale, as readsb and tar1090 hold it: the
  aircraft loses its ``latitude`` and ``longitude`` (``Output.cleared``),
  leaving the map, until a frame places it again, and keeps its other
  fields.
- 5 to 8, the surface position: the aircraft on the ground
  (``on_ground``, which an airborne position sets back to false), its
  speed over the ground from the movement's table, stopped as 0 kt, 175
  kt for "175 kt or more", and its track when its status bit says it is
  valid; the position in surface CPR, whose zones are a quarter of the
  airborne ones, so that a frame's position is ambiguous by 90 degrees
  of longitude and between the hemispheres. Each frame alone places it
  near the aircraft's latest position within a minute, as an airborne
  frame; otherwise an even and an odd frame within 25 s, or 50 s at 25
  kt or less or an unknown speed, as DO-260B allows, place it near a
  reference: the antenna's position, where the user set it, else the
  latest position that the decoder placed of any aircraft, which this
  receiver heard and lies within the 45 degrees that the ambiguity
  needs; without either, the aircraft has no position. Its first
  surface position clears its altitude and vertical rate
  (``Output.cleared``), those of its approach.
- 19, the airborne velocity: over the ground, east and north (subtypes
  1 and 2), giving the speed and the track, or through the air, the
  heading and the indicated or true airspeed (3 and 4); supersonic
  subtypes in 4 kt steps; the vertical rate.

- 0, no position: the barometric altitude alone, read as readsb reads
  it, unless the aircraft is on the ground.

The single frame placed near the antenna, Comm-B and the other type
codes come later.

Each aircraft is an entity, keyed by its address in six hexadecimal
digits, whose fields change as frames come: ``address``, ``callsign``,
``category`` with ``shape``, ``altitude_ft``, ``speed_kt`` with
``speed_type`` ("ground", "indicated" or "true"), ``track_deg`` over the
ground or ``heading_deg``,
``vertical_rate_ft_min``, ``on_ground``, ``latitude`` and ``longitude``, ``level_dbfs``,
the latest frame's pulses in decibels below the receiver's full scale,
and ``frames``, those heard since it was first. The position and each
of ``EXPIRING``'s fields are cleared ``LOCAL_S`` after the latest
message that told them, and a velocity of one kind clears the other
kind's direction, a track over the ground or a heading, at once. An
aircraft leaves after 60 s without a frame. The plugin sends no message: a busy sky brings
hundreds of frames a second. Its views are the map and the table.

Its saved journal (plugins.md, Saved journals) holds every frame that
the finder accepts, of whatever format, those that the table leaves out
included, corrected ones with their bit corrected: a block's frames in
its output's ``journal``, each placed in time from the block's own and
its start among the samples, and written as AVR does (``avr_line``),
which Mode S decoders read.

Its local outputs (plugins.md, Local outputs) serve the same frames on
127.0.0.1 to the programs that read them there, such as the feeders of
the sites that gather ADS-B: Beast's binary frames, by default on port
30005, with each frame's time and signal level, and AVR's lines, by
default on 30002, as dump1090 and readsb serve them, and BaseStation's
SBS lines, by default on 30003, as readsb writes them (``sbs_line``). A
block's frames reach them in its output's ``frames``, each a ``Heard``:
the frame, its time in Beast's ticks, a 12 MHz count of the samples
that the decoder took (``ticks``), steady from frame to frame but tied
to no clock, which multilateration (MLAT) cannot use, and, for SBS, when
it was heard and what it told of its aircraft. SBS writes a line for
each message that the decoder reads, of the transmission type that
readsb gives it, its last field, on the ground, as readsb writes it
(``sbs_ground``): MSG,1 the identification, the call sign; MSG,2 the
surface position, its speed and track over the ground and its position
once placed, on the ground; MSG,3 the airborne position with the
barometric altitude, type codes 9 to 18, its altitude, and its position
once placed; MSG,4 the airborne velocity, its speed and track over the
ground and its vertical rate, an airspeed and a heading left out as
readsb leaves them; MSG,8 DF 11's all-call reply. The types of the
formats it does not read, surveillance replies (MSG,5 and MSG,6) and
air-to-air ones (MSG,7), are not written; nor are the frames that the
table leaves out, TIS-B's and ADS-R's.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any, NamedTuple

from ..sky import Sky
from .core import Block, LocalOutput, Output, Plugin, Reservation, Setting, Value
from .mode_s import ALL_CALL_REPLY, LONG_BITS, SHORT_BITS, Frame, FrameFinder

FREQUENCY_HZ = 1_090_000_000.0
RATES = {"2.4": (2_400_000.0,), "3.2": (3_200_000.0, 2_400_000.0)}   # what the receiver is asked, the first first
LOWEST_RATE_HZ = 2_400_000.0
HIGHEST_RATE_HZ = 3_200_000.0
# The analogue bandwidth that Mode S's half-microsecond pulses need: an
# SDRplay's 1.536 MHz, its choice for 2.4 MS/s, decoded fewer than half the
# frames that its 5 MHz did, on an aircraft, alternated every 2.5 s.
BANDWIDTH_HZ = 2_000_000.0
AIRCRAFT_S = 60.0               # an aircraft leaves after this long without a frame
PAIR_S = 10.0                   # an even and an odd frame this close place an aircraft
SURFACE_PAIR_S = 25.0           # on the ground,
SLOW_PAIR_S = 50.0              # or this at SLOW_KT or less, or an unknown speed
SLOW_KT = 25.0
LOCAL_S = 60.0                  # a position this recent places the next frame alone; older, it is stale
POSITION_FIELDS = ("latitude", "longitude")
# The fields that a message tells and that, LOCAL_S after the latest that
# told them, are stale and cleared as the position is.
EXPIRING = ("altitude_ft", "vertical_rate_ft_min", "speed_kt", "speed_type", "track_deg", "heading_deg")
GROUND_CLEARED = ("altitude_ft", "vertical_rate_ft_min")   # what an aircraft's first surface position clears
FASTEST_KT = 1000.0             # a position farther than this allows is left out
MARGIN_NM = 2.0
CPR_ZONES = 15                  # NZ
CPR_SCALE = 1 << 17
AIRBORNE_SPAN = 360.0           # the degrees that CPR's zones divide, in the air
SURFACE_SPAN = 90.0             # and on the ground
TRACK_STEPS = 128               # a surface position's track, in 360/128 degree steps

# The surface movement's bands, as DO-260B lays them out: the first code
# of each, the speed it stands for, in knots, and the step of each code
# after it; code 1 is stopped, 124 is 175 kt or more, 0 and 125 to 127
# tell none.
MOVEMENT_BANDS = ((1, 0.0, 0.0), (2, 0.125, 0.125), (9, 1.0, 0.25), (13, 2.0, 0.5), (39, 15.0, 1.0),
                  (94, 70.0, 2.0), (109, 100.0, 5.0), (124, 175.0, 0.0))
LAST_MOVEMENT = 124
EARTH_NM = 3440.065             # the Earth's mean radius, in nautical miles
BEAST_PORT = 30005              # where dump1090 and readsb serve Beast, and the feeders read it
AVR_PORT = 30002                # where they serve AVR's lines
SBS_PORT = 30003                # where they serve BaseStation's SBS lines
BEAST_HZ = 12_000_000           # Beast's ticks, those of its 12 MHz clock
BEAST_ESCAPE = 0x1A             # starts a Beast frame, doubled within one
BEAST_TYPES = {7: b"2", 14: b"3"}   # a short and a long Mode S frame's type

CHARACTERS = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ##### ###############0123456789######"     # ICAO's six-bit code

# The emitter categories, by type code and category bits, as DO-260B names
# them, each with the shape of the map's that draws it (web/shapes.js).
CATEGORIES: dict[tuple[int, int], tuple[str, str]] = {
    (4, 1): ("Light", "light"),                     # under 15,500 lb
    (4, 2): ("Small", "small"),                     # 15,500 to 75,000 lb
    (4, 3): ("Large", "large"),                     # 75,000 to 300,000 lb
    (4, 4): ("High vortex large", "large"),         # such as the B757
    (4, 5): ("Heavy", "heavy"),                     # over 300,000 lb
    (4, 6): ("High performance", "fast"),           # over 5 g and 400 kt
    (4, 7): ("Rotorcraft", "rotorcraft"),
    (3, 1): ("Glider", "glider"),
    (3, 2): ("Lighter than air", "balloon"),
    (3, 3): ("Parachutist", "parachutist"),
    (3, 4): ("Ultralight", "light"),
    (3, 6): ("Drone", "drone"),
    (3, 7): ("Space vehicle", "space"),
    (2, 1): ("Emergency vehicle", "vehicle"),       # on the surface
    (2, 2): ("Service vehicle", "vehicle"),
    (2, 3): ("Point obstacle", "obstacle"),
    (2, 4): ("Cluster obstacle", "obstacle"),
    (2, 5): ("Line obstacle", "obstacle"),
}


def _zone_edges() -> tuple[float, ...]:
    """The latitudes where NL, the longitude zones, steps down from 59 to
    2: the edge between NL zones and NL - 1, for NL from 59 down."""
    edges = []
    for zones in range(59, 1, -1):
        ratio = (1 - math.cos(math.pi / (2 * CPR_ZONES))) / (1 - math.cos(2 * math.pi / zones))
        edges.append(math.degrees(math.acos(math.sqrt(ratio))))
    return tuple(edges)


ZONE_EDGES = _zone_edges()


def longitude_zones(latitude: float) -> int:
    """NL, from the table of its edges; 2 at 87 degrees exactly, as
    DO-260B sets it, where the last edge falls."""
    latitude = abs(latitude)
    if latitude == 87:
        return 2
    zones = 59
    for edge in ZONE_EDGES:
        if latitude < edge:
            return zones
        zones -= 1
    return 1


def altitude_ft(field_12: int) -> int | None:
    """An airborne position's 12 bits of altitude, or None when it gives
    none or cannot be read."""
    if field_12 == 0:
        return None
    if field_12 & 0x10:         # the Q bit: 25 ft steps
        steps = (field_12 >> 5) << 4 | field_12 & 0xF
        return steps * 25 - 1000
    return _gillham(field_12)


def _gillham(field_12: int) -> int | None:
    """Gillham's code, C1 A1 C2 A2 C4 A4 B1 Q B2 D2 B4 D4."""
    c1, a1, c2, a2, c4, a4, b1, _, b2, d2, b4, d4 = ((field_12 >> shift) & 1 for shift in range(11, -1, -1))
    gray = 0
    for bit in (d2, d4, a1, a2, a4, b1, b2, b4):
        gray = gray << 1 | bit
    fives = 0
    while gray:                 # from the reflected binary code
        fives ^= gray
        gray >>= 1
    hundreds = 0
    for bit in (c1, c2, c4):
        hundreds = hundreds << 1 | bit
    hundreds ^= hundreds >> 1 ^ hundreds >> 2
    if hundreds in (0, 5, 6):
        return None
    if hundreds == 7:
        hundreds = 5
    if fives % 2:
        hundreds = 6 - hundreds
    return fives * 500 + hundreds * 100 - 1300


def callsign(message: int) -> str | None:
    """Type codes 1 to 4: the call sign, without its padding, or None
    when a character lies outside the code."""
    characters = "".join(CHARACTERS[(message >> shift) & 0x3F] for shift in range(42, -1, -6))
    if "#" in characters:
        return None
    return characters.rstrip() or None


def category(message: int) -> tuple[str, str] | None:
    """Type codes 1 to 4: the emitter category's name and shape, or None
    for no information or a reserved category."""
    return CATEGORIES.get((message >> 51, (message >> 48) & 0x7))


def _pair_latitudes(even: tuple[int, int], odd: tuple[int, int], span: float) -> tuple[float, float]:
    """An even and an odd frame's latitudes, from 0 to ``span``."""
    j = math.floor((59 * even[0] - 60 * odd[0]) / CPR_SCALE + 0.5)
    return (span / (4 * CPR_ZONES) * (j % 60 + even[0] / CPR_SCALE),
            span / (4 * CPR_ZONES - 1) * (j % 59 + odd[0] / CPR_SCALE))


def _pair_position(even: tuple[int, int], odd: tuple[int, int], odd_latest: bool, latitude_even: float,
                   latitude_odd: float, span: float) -> tuple[float, float] | None:
    """The latest's latitude and its longitude from 0 to ``span``, or None
    when the two latitudes lie in different longitude zones."""
    if abs(latitude_even) > 90 or abs(latitude_odd) > 90:
        return None
    zones = longitude_zones(latitude_even)
    if zones != longitude_zones(latitude_odd):
        return None
    lon_zones = max(zones - odd_latest, 1)
    m = math.floor((even[1] * (zones - 1) - odd[1] * zones) / CPR_SCALE + 0.5)
    lon = odd[1] if odd_latest else even[1]
    longitude = span / lon_zones * (m % lon_zones + lon / CPR_SCALE)
    return (latitude_odd if odd_latest else latitude_even), longitude


def global_position(even: tuple[int, int], odd: tuple[int, int], odd_latest: bool) -> tuple[float, float] | None:
    """Where an even and an odd airborne frame's CPR place an aircraft,
    from the latest's, or None when they lie in different zones."""
    latitude_even, latitude_odd = _pair_latitudes(even, odd, AIRBORNE_SPAN)
    if latitude_even >= 270:
        latitude_even -= 360
    if latitude_odd >= 270:
        latitude_odd -= 360
    found = _pair_position(even, odd, odd_latest, latitude_even, latitude_odd, AIRBORNE_SPAN)
    if found is None:
        return None
    return found[0], (found[1] + 180) % 360 - 180


def _nearest_longitude(longitude: float, reference: float, choices: int) -> float:
    """Of ``longitude`` and those ``360 / choices`` degrees apart, the one
    nearest ``reference``, from -180 to 180."""
    candidates = ((longitude + 360 / choices * k + 180) % 360 - 180 for k in range(choices))
    return min(candidates, key=lambda candidate: abs((candidate - reference + 180) % 360 - 180))


def surface_position(even: tuple[int, int], odd: tuple[int, int], odd_latest: bool,
                     reference: tuple[float, float]) -> tuple[float, float] | None:
    """Where an even and an odd surface frame's CPR place an aircraft, from
    the latest's: of the hemispheres and the four longitudes 90 degrees
    apart that they allow, those nearest ``reference``; None when they lie
    in different zones."""
    latitude_even, latitude_odd = _pair_latitudes(even, odd, SURFACE_SPAN)
    latest = latitude_odd if odd_latest else latitude_even
    if abs(latest - 90 - reference[0]) < abs(latest - reference[0]):
        latitude_even, latitude_odd = latitude_even - 90, latitude_odd - 90       # the southern hemisphere
    found = _pair_position(even, odd, odd_latest, latitude_even, latitude_odd, SURFACE_SPAN)
    if found is None:
        return None
    return found[0], _nearest_longitude(found[1], reference[1], 4)


def local_position(cpr: tuple[int, int], odd: bool, reference: tuple[float, float],
                   span: float = AIRBORNE_SPAN) -> tuple[float, float]:
    """Where one frame's CPR places an aircraft near ``reference``, in the
    air, or on the ground with ``SURFACE_SPAN``."""
    lat_size = span / (4 * CPR_ZONES - odd)
    lat_ref, lon_ref = reference
    j = math.floor(lat_ref / lat_size) + math.floor(0.5 + (lat_ref % lat_size) / lat_size - cpr[0] / CPR_SCALE)
    latitude = lat_size * (j + cpr[0] / CPR_SCALE)
    lon_size = span / max(longitude_zones(latitude) - odd, 1)
    m = math.floor(lon_ref / lon_size) + math.floor(0.5 + (lon_ref % lon_size) / lon_size - cpr[1] / CPR_SCALE)
    longitude = lon_size * (m + cpr[1] / CPR_SCALE)
    return latitude, (longitude + 180) % 360 - 180


def movement_kt(code: int) -> float | None:
    """A surface position's movement: the speed over the ground that its
    code stands for, the lower edge of its band, or None for none."""
    if not 1 <= code <= LAST_MOVEMENT:
        return None
    first, speed, step = max(band for band in MOVEMENT_BANDS if band[0] <= code)
    return speed + (code - first) * step


def distance_nm(one: tuple[float, float], other: tuple[float, float]) -> float:
    """The great-circle distance between two positions."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*one, *other))
    half = (math.sin((lat2 - lat1) / 2) ** 2
            + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * EARTH_NM * math.asin(min(1.0, math.sqrt(half)))


@dataclass
class _Aircraft:
    """What the decoder keeps of an aircraft between frames."""

    last_s: float
    frames: int = 0
    # (surface, odd): CPR and time, a surface frame never paired with an airborne one
    cpr: dict[tuple[bool, bool], tuple[tuple[int, int], float]] = field(default_factory=dict)
    position: tuple[float, float] | None = None
    position_s: float = 0.0     # when the latest position was placed
    shown: bool = False         # whether its entity carries that position
    on_ground: bool = False     # whether its latest position frame was a surface one
    told: dict[str, float] = field(default_factory=dict)   # EXPIRING's fields on its entity: when last told


class Heard(NamedTuple):
    """A frame as the local outputs take it (module docstring): its time in
    Beast's ``ticks``, the ``frame``, when it was heard and when its block
    was read, in Unix time, and, for a frame whose message the decoder
    reads, its SBS transmission type (``sbs``, 0 for none), its aircraft's
    key and the fields that it told of it."""

    ticks: int
    frame: Frame
    time_s: float = 0.0
    read_s: float = 0.0
    sbs: int = 0
    key: str = ""
    values: Mapping[str, Any] = MappingProxyType({})


class AdsbDecoder:
    """The decoder for one rate and the settings (module docstring)."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._finder = FrameFinder(rate_hz, correct=bool(settings.get("correct", True)))
        self._rate_hz = rate_hz
        self._aircraft: dict[str, _Aircraft] = {}
        self._samples = 0                       # those taken, the latest block's included
        self._antenna: tuple[float, float] | None = None    # the antenna's position, from the block's sky
        self._latest: tuple[float, float] | None = None     # the latest position placed, of any aircraft

    def carry(self, previous: AdsbDecoder) -> None:
        """Keep what ``previous``, the decoder that new settings or a new
        rate replaced while the plugin runs (the core's ``Decoder``), knew
        of the aircraft: their counts of frames, which restart only with
        the plugin, their positions, frames to pair and fields to clear,
        and the latest position placed."""
        self._aircraft, self._latest = previous._aircraft, previous._latest

    def process(self, block: Block) -> Output | None:
        found = self._finder.process(block.samples)
        self._samples += len(block.samples)
        self._antenna = block.context.position if isinstance(block.context, Sky) else None
        # ``time_s`` is when the radio read the block, which its last
        # sample ends: each frame is that many samples before it.
        times = [block.time_s - (self._samples - frame.start) / self._rate_hz for frame in found]
        journal = [(time_s, avr_line(frame.data)) for time_s, frame in zip(times, found)]
        changed, reads, cleared = self._read_frames(found, block.time_s)
        for key, names in self._stale(block.time_s).items():
            cleared.setdefault(key, []).extend(names)
        frames = [Heard(ticks(frame.start, self._rate_hz), frame, time_s, block.time_s, *read)
                  for frame, time_s, read in zip(found, times, reads)]
        if not (changed or journal or cleared):
            return None
        return Output(entities=changed, cleared=cleared, journal=journal, frames=frames)

    def _stale(self, now_s: float) -> dict[str, list[str]]:
        """The fields that the aircraft's entities lose, by key: a
        position placed ``LOCAL_S`` or longer before ``now_s``, and each
        of ``EXPIRING``'s told that long before it."""
        cleared: dict[str, list[str]] = {}
        for key, aircraft in self._aircraft.items():
            names = [name for name, told_s in aircraft.told.items() if now_s - told_s >= LOCAL_S]
            for name in names:
                del aircraft.told[name]
            if aircraft.shown and now_s - aircraft.position_s >= LOCAL_S:
                aircraft.shown = False
                names += POSITION_FIELDS
            if names:
                cleared[key] = names
        return cleared

    def _read_frames(self, frames: list[Frame], now_s: float) -> tuple[dict[str, dict[str, Any]],
                                                                         list[tuple[int, str, dict[str, Any]]],
                                                                         dict[str, list[str]]]:
        """The fields that ``frames``, read at ``now_s``, change, by
        aircraft, each frame's SBS type, key and fields (``Heard``), 0 and
        none for a frame that tells nothing to keep, and the fields that
        the aircraft lose, those of their approach as they reach the
        ground and a direction that another kind of velocity replaces, by
        aircraft, those that a later frame gives again left; then the
        aircraft without a frame for a minute leave."""
        changed: dict[str, dict[str, Any]] = {}
        reads: list[tuple[int, str, dict[str, Any]]] = []
        cleared: dict[str, list[str]] = {}
        for frame in frames:
            read = self._read(frame, now_s)
            if read is None:
                reads.append((0, "", {}))
                continue
            _, key, values = read
            lost = values.pop(_CLEARS, ())
            names = [name for name in cleared.get(key, ()) if name not in values]
            cleared[key] = names + [name for name in lost if name not in names]
            told = self._aircraft[key].told
            for name in lost:
                told.pop(name, None)
            told.update((name, now_s) for name in EXPIRING if name in values)
            changed.setdefault(key, {}).update(values)
            reads.append(read)
        self._aircraft = {key: aircraft for key, aircraft in self._aircraft.items()
                          if now_s - aircraft.last_s < AIRCRAFT_S}
        return changed, reads, {key: names for key, names in cleared.items() if names}

    def _read(self, frame: Frame, now_s: float) -> tuple[int, str, dict[str, Any]] | None:
        """The SBS type of ``frame``'s message, 0 for none, its aircraft's
        key and the fields that it gives, or None for a frame that tells
        nothing to keep."""
        data = frame.data
        downlink_format = frame.downlink_format
        address = f"{frame.address:06x}"
        if downlink_format == 18:
            control = data[0] & 0x7
            if control not in (0, 1):
                return None             # TIS-B and ADS-R: of others
            key = address if control == 0 else "~" + address
        elif downlink_format in (17, ALL_CALL_REPLY):
            key = address
        else:
            return None
        aircraft = self._aircraft.get(key)
        if aircraft is None:
            aircraft = self._aircraft[key] = _Aircraft(now_s)
        aircraft.last_s = now_s
        aircraft.frames += 1
        values: dict[str, Any] = {"address": address.upper(), "frames": aircraft.frames}
        if frame.amplitude > 0:
            values["level_dbfs"] = round(20 * math.log10(frame.amplitude), 1)
        if downlink_format == ALL_CALL_REPLY:
            return 8, key, values
        message = int.from_bytes(data[4:11], "big")
        values.update(self._message(aircraft, message, now_s))
        return sbs_type(message >> 51), key, values

    def _message(self, aircraft: _Aircraft, message: int, now_s: float) -> dict[str, Any]:
        type_code = message >> 51
        if 1 <= type_code <= 4:
            name = callsign(message)
            if name is None:
                return {}
            values = {"callsign": name}
            kind = category(message)
            if kind is not None:
                values["category"], values["shape"] = kind
            return values
        if 5 <= type_code <= 8:
            return self._surface(aircraft, message, now_s)
        if type_code == 0:
            # No position: the barometric altitude alone, if any, which
            # readsb reads too, unless the aircraft is on the ground.
            altitude = None if aircraft.on_ground else altitude_ft((message >> 36) & 0xFFF)
            return {} if altitude is None else {"altitude_ft": altitude}
        if 9 <= type_code <= 18 or 20 <= type_code <= 22:
            values = {"on_ground": False}
            aircraft.on_ground = False
            if type_code <= 18:
                altitude = altitude_ft((message >> 36) & 0xFFF)
                if altitude is not None:
                    values["altitude_ft"] = altitude
            odd = bool((message >> 34) & 1)
            cpr = ((message >> 17) & 0x1FFFF, message & 0x1FFFF)
            self._show(aircraft, values, self._place(aircraft, cpr, odd, now_s))
            return values
        if type_code == 19:
            values = _velocity(message)
            # The other kind's direction, a track over the ground or a
            # heading, no longer stands beside this one.
            kind = values.get("speed_type")
            if kind is not None:
                values[_CLEARS] = ("heading_deg",) if kind == "ground" else ("track_deg",)
            return values
        return {}

    def _surface(self, aircraft: _Aircraft, message: int, now_s: float) -> dict[str, Any]:
        """Type codes 5 to 8: the aircraft on the ground, its movement, its
        track when valid and its position, if placed; and, at its first,
        what it loses (``_CLEARS``)."""
        values: dict[str, Any] = {"on_ground": True}
        if not aircraft.on_ground:
            aircraft.on_ground = True
            values[_CLEARS] = GROUND_CLEARED
        speed = movement_kt((message >> 44) & 0x7F)
        if speed is not None:
            values["speed_kt"], values["speed_type"] = speed, "ground"
        if (message >> 43) & 1:
            values["track_deg"] = round(((message >> 36) & 0x7F) * 360 / TRACK_STEPS, 1)
        odd = bool((message >> 34) & 1)
        cpr = ((message >> 17) & 0x1FFFF, message & 0x1FFFF)
        pair_s = SURFACE_PAIR_S if speed is not None and speed > SLOW_KT else SLOW_PAIR_S
        self._show(aircraft, values, self._place(aircraft, cpr, odd, now_s, surface=True, pair_s=pair_s))
        return values

    @staticmethod
    def _show(aircraft: _Aircraft, values: dict[str, Any], position: tuple[float, float] | None) -> None:
        if position is not None:
            values["latitude"], values["longitude"] = round(position[0], 5), round(position[1], 5)
            aircraft.shown = True

    def _place(self, aircraft: _Aircraft, cpr: tuple[int, int], odd: bool, now_s: float,
               surface: bool = False, pair_s: float = PAIR_S) -> tuple[float, float] | None:
        """Where a position frame places the aircraft, if it does, kept as
        its latest position and the decoder's latest."""
        aircraft.cpr[surface, odd] = (cpr, now_s)
        span = SURFACE_SPAN if surface else AIRBORNE_SPAN
        position = None
        if aircraft.position is not None and now_s - aircraft.position_s < LOCAL_S:
            position = local_position(cpr, odd, aircraft.position, span)
        else:
            other = aircraft.cpr.get((surface, not odd))
            if other is not None and now_s - other[1] <= pair_s:
                even_cpr, odd_cpr = (other[0], cpr) if odd else (cpr, other[0])
                if not surface:
                    position = global_position(even_cpr, odd_cpr, odd)
                else:
                    reference = self._antenna or self._latest
                    if reference is not None:
                        position = surface_position(even_cpr, odd_cpr, odd, reference)
        if position is None:
            return None
        if aircraft.position is not None:
            allowed = MARGIN_NM + FASTEST_KT * max(now_s - aircraft.position_s, 0.0) / 3600
            if distance_nm(aircraft.position, position) > allowed:
                # One of the two is wrong: start again from a pair. The
                # entity keeps the latest until it is stale (``_stale``).
                aircraft.position = None
                aircraft.cpr = {(surface, odd): (cpr, now_s)}
                return None
        aircraft.position, aircraft.position_s = position, now_s
        self._latest = position
        return position


_CLEARS = "_clears"     # among a message's values: the fields that its aircraft's entity loses


def avr_line(data: bytes) -> str:
    """A frame as AVR writes it, its bytes in upper-case hexadecimal
    between an asterisk and a semicolon: ``*8D4840D6202CC371C32CE0576098;``."""
    if len(data) not in (SHORT_BITS // 8, LONG_BITS // 8):
        raise ValueError(f"a Mode S frame has 7 or 14 bytes, not {len(data)}")
    return f"*{data.hex().upper()};"


def ticks(start: float, rate_hz: float) -> int:
    """A frame's time in Beast's ticks, from its start among the samples
    that the decoder took, within Beast's six bytes."""
    return round(start * BEAST_HZ / rate_hz) % (1 << 48)


def signal_level(amplitude: float) -> int:
    """A frame's signal level as Beast's byte gives it: its pulses'
    amplitude, 255 at the receiver's full scale, as readsb reads it back
    (its square, the power)."""
    if not math.isfinite(amplitude) or amplitude <= 0:
        return 0
    return min(255, round(amplitude * 255))


def sbs_type(type_code: int) -> int:
    """The SBS transmission type of an extended squitter's type code, as
    readsb gives it, of those that the decoder reads: 0 for the others."""
    if 1 <= type_code <= 4:
        return 1
    if 5 <= type_code <= 8:
        return 2
    if 9 <= type_code <= 18:
        return 3
    if type_code == 19:
        return 4
    return 0


def _sbs_time(time_s: float) -> str:
    """A date and a time as SBS writes them, in UTC, as readsb does:
    ``2026/12/06,14:30:05.123``."""
    moment = datetime.fromtimestamp(time_s, UTC)
    return f"{moment:%Y/%m/%d},{moment:%H:%M:%S}.{moment.microsecond // 1000:03d}"


def sbs_line(heard: Heard) -> str | None:
    """A frame's SBS line, as readsb writes it, its 22 fields without the
    line's end: the transmission type, ``1,1``, the address, ``~`` before
    one that is not ICAO's, ``1``, when it was heard and when its block was
    read, then the call sign, the altitude in feet, the speed over the
    ground in knots, the track, the latitude, the longitude, the vertical
    rate in feet per minute, the squawk, the alert, emergency and ident
    flags, which no message read gives, and on the ground (``sbs_ground``);
    None for a frame of no SBS type, or an identification without a call
    sign."""
    values = heard.values
    if not heard.sbs or (heard.sbs == 1 and "callsign" not in values):
        return None

    def number(key: str) -> str:
        value = values.get(key)
        return "" if value is None else f"{value:.0f}"

    kind = heard.sbs
    position = kind in (2, 3) and "latitude" in values and "longitude" in values
    ground = kind in (2, 4) and values.get("speed_type") == "ground"
    fields = [
        "MSG", str(kind), "1", "1", heard.key.upper(), "1", _sbs_time(heard.time_s), _sbs_time(heard.read_s),
        values.get("callsign", "") if kind == 1 else "",
        number("altitude_ft") if kind == 3 else "",
        number("speed_kt") if ground else "",
        number("track_deg") if ground else "",
        f"{values['latitude']:.5f}" if position else "",
        f"{values['longitude']:.5f}" if position else "",
        number("vertical_rate_ft_min") if kind == 4 else "",
        "", "", "", "",
        sbs_ground(heard),
    ]
    return ",".join(fields)


def sbs_ground(heard: Heard) -> str:
    """SBS's on the ground, as readsb writes it: -1 for a surface
    message, else from DF 11's and DF 17's capability, -1 for 4, on the
    ground, 0 for 5, airborne, and empty for the others and DF 18,
    which say neither."""
    if heard.sbs == 2:
        return "-1"
    if heard.frame.downlink_format in (17, ALL_CALL_REPLY):
        return {4: "-1", 5: "0"}.get(heard.frame.data[0] & 0x7, "")
    return ""


def sbs(frames: Sequence[Heard]) -> bytes:
    """Frames as BaseStation's SBS lines, each ended by a carriage return
    and a line feed, as readsb serves them; those of no SBS type left
    out."""
    lines = (sbs_line(heard) for heard in frames)
    return "".join(line + "\r\n" for line in lines if line is not None).encode("ascii")


def beast(frames: Sequence[Heard]) -> bytes:
    """Frames as Beast's binary output gives them, each its escape, its
    type, its six bytes of ticks, its signal level and its bytes, every
    escape byte after the type doubled."""
    written = bytearray()
    for heard in frames:
        frame = heard.frame
        kind = BEAST_TYPES.get(len(frame.data))
        if kind is None:
            raise ValueError(f"a Mode S frame has 7 or 14 bytes, not {len(frame.data)}")
        body = heard.ticks.to_bytes(6, "big") + bytes((signal_level(frame.amplitude),)) + frame.data
        written += bytes((BEAST_ESCAPE,)) + kind + body.replace(b"\x1a", b"\x1a\x1a")
    return bytes(written)


def avr(frames: Sequence[Heard]) -> bytes:
    """Frames as AVR's lines, each ended by a line feed, as dump1090 and
    readsb serve them."""
    return "".join(avr_line(heard.frame.data) + "\n" for heard in frames).encode("ascii")


def _velocity(message: int) -> dict[str, Any]:
    """Type code 19: the speed, its direction and the vertical rate."""
    subtype = (message >> 48) & 0x7
    if not 1 <= subtype <= 4:
        return {}
    unit = 4 if subtype in (2, 4) else 1
    values: dict[str, Any] = {}
    if subtype <= 2:
        east, north = (message >> 32) & 0x3FF, (message >> 21) & 0x3FF
        if east and north:
            east_kt = (east - 1) * unit * (-1 if (message >> 42) & 1 else 1)
            north_kt = (north - 1) * unit * (-1 if (message >> 31) & 1 else 1)
            values["speed_kt"] = round(math.hypot(east_kt, north_kt))
            values["speed_type"] = "ground"
            values["track_deg"] = round(math.degrees(math.atan2(east_kt, north_kt)) % 360, 1)
    else:
        if (message >> 42) & 1:
            values["heading_deg"] = round(((message >> 32) & 0x3FF) * 360 / 1024, 1)
        airspeed = (message >> 21) & 0x3FF
        if airspeed:
            values["speed_kt"] = (airspeed - 1) * unit
            values["speed_type"] = "true" if (message >> 31) & 1 else "indicated"
    rate = (message >> 10) & 0x1FF
    if rate:
        values["vertical_rate_ft_min"] = (rate - 1) * 64 * (-1 if (message >> 19) & 1 else 1)
    return values


def _reservation(settings: Mapping[str, Value]) -> Reservation:
    return Reservation(FREQUENCY_HZ, RATES[str(settings.get("rate", "2.4"))], BANDWIDTH_HZ)


PLUGIN = Plugin(
    id="adsb", name="ADS-B", family="open", input="receiver", rates=(LOWEST_RATE_HZ, HIGHEST_RATE_HZ),
    make=AdsbDecoder, views=("map", "table"), entity_s=AIRCRAFT_S, reserve=_reservation,
    entity_names=("aircraft", "aircraft"), journal="AVR",
    outputs=(LocalOutput("beast", "Beast", BEAST_PORT, beast), LocalOutput("avr", "AVR", AVR_PORT, avr),
             LocalOutput("sbs", "SBS", SBS_PORT, sbs)),
    settings=(Setting("correct", "Correct one bit", "bool", True),
              Setting("rate", "Sample rate when reserved", "choice", "2.4",
                      options=(("2.4", "2.4 MS/s"), ("3.2", "3.2 MS/s, or 2.4 MS/s where refused")))))
