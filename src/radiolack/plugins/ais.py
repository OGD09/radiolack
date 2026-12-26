"""AIS, the sixth plugin (docs/design/plugins.md, AIS, the sixth plugin,
pull request 3): a channel of the span, 80 kHz at 144 kS/s, centred
between AIS 1 and AIS 2, at the band plan's frequency until the user
types one, both AIS channels decoded at once by ``ais_link`` with both
demodulations, as AIS's spike kept them, each frame's message read by
``ais_messages``; or the receiver reserved, from Start… or ``--decode
ais``, centred ``RESERVED_OFFSET_HZ`` above that channel at its lowest
rate of 1 MS/s or above (pull request 8, ``_reservation``), the channel
then filtered from it alike.

Each message is its station's news, one entity per MMSI, keyed by it,
with the fields that its messages give (a ship's position, speed,
course, heading and status, its name, call sign, type, dimensions and
voyage; a base station's time; an aid to navigation's type and name;
a SAR aircraft's altitude), the family of station that sends it, read
from its message, else from its MMSI's digits (``family_of``), which
puts it in a section of the table (``GROUPS``), the AIS channel and the
level of its latest message and the messages heard, gone after 30
minutes without one; a field that a later message marks not available
is cleared. The user may name a station, the name following its MMSI
(``NAME_KEY_FIELD``). A station that its sender speaks for is an
entity of its own, keyed by its sender and what ``ais_applications``
tells it by (``Report.station``): a meteorological and hydrographic
station (8, DAC 1, FI 31, or FI 11, its older format) or a traffic
signal (FI 19) by its position, a ship's weather observations (FI 21)
as its observation, each under its section, one without a position
giving its message alone; and each VTS target (FI 17, or FI 16
broadcast) by its identifier, else its place in the message,
hollow on the map; each environmental sensor site (FI 26) by its site
ID; each area notice (FI 22) and route (FI 27) by its message linkage
ID, a notice without one by its first place, Inland AIS's geographic
notices (DAC 200, FI 42) likewise, its outline on the map
(the core's ``GEOMETRY_FIELD``), a cancellation removing it at once,
``DRAWN_MAX`` of them kept, the one heard longest ago leaving first.
A ship's extended static data (FI 24) and its dangerous cargo's raw
codes (FI 25 broadcast) join its own entity, as do Inland AIS's static
data, convoy and persons on board (DAC 200, FI 10, 11 and 55,
``ais_inland``).
Inland AIS's gauges (FI 26), each an entity under Weather, and its
bridges (FI 25) and signal stations (FI 41), under Traffic signals, are
told by their place on the waterway, without a position: the table's
alone. Its signal status (FI 40) is placed as FI 19's; its waterway
texts (FI 44), weather warnings (FI 23) and control messages (FI 1) go
to the journal alone
(``JOURNAL_ONLY``), their sender heard. The regional broadcasts
(``ais_regional``): the Saint Lawrence Seaway's stations, each an entity
under Weather by its ID, its locks under Traffic signals with their
lockage order, its lock times and version to the journal alone; the
GLA's monitoring data on the sending aid's own entity; the US Coast
Guard's geographic notices drawn as Inland AIS's, its environmental
sites as FI 26's, its waterways' places and vessels and its locks'
status under Traffic signals, a lock without a position, and its linked
texts to the journal alone; Denmark's intended routes as FI 27's. The map
draws each station with the shape and the colour of its type
(``look``, ``FAMILY_LOOKS``), shapes.js's names, a virtual aid to
navigation and a VTS target hollow. A message, the journal's line,
names its MMSI and its AIS channel, then says what it carries: a
position with its speed between braces, in the units chosen, static
data, a safety text or a broadcast text (FI 0, FI 29); an addressed
message (6, 12) its addressee alone, its content never read
(plugins.md, AIS's privacy).

Its saved journal holds every frame's ``!AIVDM`` sentences as received
(``aivdm``), each led by its tag block of time, in the core's ``NMEA``
format, an addressed message's included, as AIS programs read them.
Its local outputs (``Heard``, a frame's sentences and JSON line): NMEA,
the bare sentences, on port 10110, and JSON, a line per message that
reads (``json_line``), gpsd's names for its fields where it has them,
on port 8435; both discard what their clients send.

Received only: the plugin declares no transmit function, and no AIS
transmission is built or shown (AGENTS.md, Safety rules).
"""

from __future__ import annotations

import heapq
import json
import logging
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import numpy as np

from . import ais_applications, ais_inland, ais_link, ais_messages, ais_regional, aivdm
from .core import (ENTITIES_MAX, GEOMETRY_FIELD, NAME_KEY_FIELD, NMEA, Block, ChannelInput, LocalOutput, Output,
                   Plugin, Reservation, Setting, Value)

log = logging.getLogger(__name__)

HIGHEST_HZ = 10_500_000_000     # the band plan's end
STATION_S = 1800.0              # a station leaves after this long without a message
STATIONS_MAX = ENTITIES_MAX      # the stations kept at most, as the results keep them
TRACK_S = 3600.0
UNREAD_LOG_S = 60.0             # a line at most this often for the frames that no reader could read
FREQUENCY = Setting("frequency_hz", "Frequency", "number", 0, low=0, high=HIGHEST_HZ, integer=True, planned=True)
CHANNEL_NAMES = {"A": "AIS 1", "B": "AIS 2"}
# The rates of a receiver reserved for AIS, the lowest it takes first: an RTL-SDR's 1.024 MS/s, then those that
# other receivers start at, an Airspy's among them (2.5, 3 and 6 MS/s), each of which brings the channel to
# 144 kS/s exactly; beyond 8 MS/s a SoapySDR source refuses.
RESERVED_RATES_HZ = (1_024_000.0, 1_200_000.0, 1_400_000.0, 1_800_000.0, 2_000_000.0, 2_048_000.0, 2_400_000.0,
                     2_500_000.0, 3_000_000.0, 6_000_000.0)
# How far above the channel a reserved receiver is centred, a quarter of 1.024 MS/s: centred on the channel, a
# receiver's IQ image would put each AIS channel on the other, a strong ship masking the weak ones there, and its DC
# between them; here the channel, its image and the DC lie apart, the channel within 65% of the narrowest span
# (the owner's choice, 2026-12-17, plugins.md, What AIS is).
RESERVED_OFFSET_HZ = 256_000.0
# The table's sections, by the family that ``family_of`` and the messages give (plugins.md, AIS's results).
GROUPS = ((ais_messages.VESSEL, "Vessels"), (ais_messages.BASE, "Base stations"),
          (ais_messages.ATON, "Aids to navigation"), (ais_messages.SAR, "SAR aircraft"),
          (ais_messages.WEATHER, "Weather"), (ais_messages.VTS, "VTS targets"),
          (ais_messages.SIGNAL, "Traffic signals"), (ais_messages.AREA, "Area notices"),
          (ais_messages.ROUTE, "Routes"))
# The map's shape and colour of each family of station, a vessel's until its type is known (plugins.md, AIS's map).
FAMILY_LOOKS = {ais_messages.VESSEL: ("vessel", "default"), ais_messages.BASE: ("tower", "default"),
                ais_messages.ATON: ("aton", "default"), ais_messages.SAR: ("light", "default"),
                ais_messages.WEATHER: ("weather", "default"), ais_messages.VTS: ("vessel", "default"),
                ais_messages.SIGNAL: ("signal", "default"), ais_messages.AREA: ("obstacle", "default"),
                ais_messages.ROUTE: ("point", "default")}
# The families of the stations that a sender speaks for, which give no entity without their position.
SPOKEN_FOR = frozenset({ais_messages.WEATHER, ais_messages.SIGNAL, ais_messages.AREA, ais_messages.ROUTE})
# The applications whose fields speak of something else than their sender, to the journal alone.
JOURNAL_ONLY = frozenset({ais_inland.ISRS_TEXT, ais_inland.EMMA_WARNING, ais_inland.CONTROL,
                          *ais_regional.SEAWAY_LOCKS, *ais_regional.SEAWAY_VERSION, ais_regional.LINKED_TEXT})
# The area notices and routes kept at most, each drawn on the map, those heard longest ago leaving first.
DRAWN_MAX = 100
# The types of ship whose code their tens do not class (Table 51): fishing, and tugs, pilots and service vessels.
FISHING_CODES = frozenset({12, 13, 30, 38})
SERVICE_CODES = frozenset({*range(1, 20), 31, 32, 33, 34, 35, 39, 50, 51, 52, 53, 54, 55, 58, 59, 86})
# The others by their tens: wing in ground and high-speed craft, passenger ships, cargo ships, tankers.
TENS_LOOKS = {2: ("high-speed", "high-speed"), 4: ("high-speed", "high-speed"), 6: ("passenger", "passenger"),
              7: ("ship", "cargo"), 8: ("tanker", "tanker")}
RATE_TOLERANCE = 1e-6           # the channel's rate, as the core computes it, this close to 144 kS/s
NMEA_PORT = 10110               # the NMEA output's, NMEA over IP's
JSON_PORT = 8435                # the JSON output's, beside the ISM sensors' 8434
# The JSON output's names for the messages' fields, gpsd's where it has one (plugins.md, AIS's outputs).
GPSD_NAMES = {"latitude": "lat", "longitude": "lon", "speed_kt": "speed", "course_deg": "course",
              "heading_deg": "heading", "turn_deg_min": "turn", "status": "status_text", "name": "shipname",
              "call_sign": "callsign", "ship_type": "shiptype_text", "draught_metres": "draught",
              "altitude_m": "alt", "aton_type": "aid_type_text", "virtual": "virtual_aid"}


@dataclass(frozen=True)
class Heard:
    """A frame as the local outputs take it (``Output.frames``): its NMEA
    sentences and its JSON line, None where its message does not read."""

    sentences: tuple[str, ...]
    json: str | None


class AisDecoder:
    """The plugin's decoder (module docstring): the link layer on the
    channel's samples, each station's messages counted while it stays."""

    def __init__(self, rate_hz: float, _settings: Mapping[str, Value]) -> None:
        if not ais_link.rate_holds(rate_hz):
            raise ValueError(f"its channel comes at {rate_hz:g} Hz, which does not bring AIS 1 and AIS 2"
                             " to 48 kHz")
        self._receiver = ais_link.Receiver(rate_hz)
        self._rate_hz = rate_hz
        self._read_s = 0.0      # the samples that the receiver took, in seconds
        self._heard: dict[str, tuple[int, float]] = {}     # each station's messages and its latest's block time
        self._looks: dict[str, tuple[str, str]] = {}       # each station's shape and colour on the map
        self._drawn: dict[str, None] = {}   # the area notices and routes, the one heard longest ago first
        self._sentences = aivdm.Sentences()
        self._unread = 0                    # frames whose message raised in its reader, since the latest line
        self._unread_logged_s = -math.inf

    def carry(self, previous: AisDecoder) -> None:
        """Keep what ``previous``, the decoder that new settings or a new
        rate replaced while the plugin runs (the core's ``Decoder``), knew
        of the stations: their counts, which restart only with the plugin,
        their looks and the area notices and routes drawn."""
        self._heard, self._looks, self._drawn = previous._heard, previous._looks, previous._drawn

    def process(self, block: Block) -> Output | None:
        self._read_s += len(block.samples) / self._rate_hz
        frames = self._receiver.process(np.asarray(block.samples, np.complex128))
        if not frames:
            return None
        # The counts of the stations that the results let go, after their time without a message.
        self._heard = {key: kept for key, kept in self._heard.items() if kept[1] > block.time_s - STATION_S}
        self._looks = {key: kept for key, kept in self._looks.items() if key in self._heard}
        self._drawn = {key: None for key in self._drawn if key in self._heard}
        output = Output()
        for frame in frames:
            # The block's time is its last sample's: the frame's lies that far before it.
            time_s = block.time_s - (self._read_s - frame.time_s)
            sentences = tuple(self._sentences.write(frame.data, frame.channel))
            output.journal.extend((time_s, aivdm.tagged(sentence, time_s)) for sentence in sentences)
            report = self._report(frame.data, block.time_s)
            if report is not None:
                self._read(report, frame, time_s, output)
            output.frames.append(Heard(sentences, None if report is None else json_line(report, frame, time_s)))
        if len(self._heard) > STATIONS_MAX:     # as the results keep them, whatever a sender makes up
            self._heard = dict(heapq.nlargest(STATIONS_MAX, self._heard.items(), key=lambda item: item[1][1]))
            self._looks = {key: kept for key, kept in self._looks.items() if key in self._heard}
            self._drawn = {key: None for key in self._drawn if key in self._heard}
        return output

    def _report(self, data: bytes, time_s: float) -> ais_messages.Report | None:
        """A frame's message, or None where it does not read. A reader that
        raises on a frame that passed its FCS, a sender's fault or a reader's,
        leaves that frame unread rather than stopping the plugin: its
        sentences still go to the journal and the outputs, and the frames
        left so are logged at most every ``UNREAD_LOG_S``, by the exception's
        type alone, never their content."""
        try:
            return ais_messages.read(data)
        except Exception as error:  # noqa: BLE001 - one frame never stops the plugin
            self._unread += 1
            if time_s - self._unread_logged_s >= UNREAD_LOG_S:
                log.warning("AIS left %d frame(s) unread since its previous line: %s", self._unread,
                            type(error).__name__)
                self._unread, self._unread_logged_s = 0, time_s
            return None

    def _read(self, report: ais_messages.Report, frame: ais_link.Frame, time_s: float, output: Output) -> None:
        mmsi = f"{report.mmsi:09d}"
        channel = CHANNEL_NAMES[frame.channel]
        output.messages.append({"says": f"{mmsi}, {channel}: {says(report)}", "mmsi": mmsi, "kind": report.kind,
                                "ais_channel": channel, **report.fields})
        if report.cancels:
            if report.station is not None:
                self._forget(f"{mmsi} {report.station}", output)
        elif report.targets:
            for target in report.targets:
                self._entity(f"{mmsi} {target.station}", mmsi, target, frame, time_s, output)
        elif report.station is not None:
            self._entity(f"{mmsi} {report.station}", mmsi, report, frame, time_s, output)
        elif report.application in JOURNAL_ONLY:
            self._entity(mmsi, mmsi, ais_messages.Report(report.kind, report.mmsi), frame, time_s, output)
        elif report.family not in SPOKEN_FOR:
            self._entity(mmsi, mmsi, report, frame, time_s, output)

    def _entity(self, key: str, mmsi: str, report: ais_messages.Report, frame: ais_link.Frame, time_s: float,
                output: Output) -> None:
        """The entity ``key`` given what ``report`` says of it."""
        if key in output.gone:
            output.gone.remove(key)         # cancelled earlier in the block, then announced again
        channel = CHANNEL_NAMES[frame.channel]
        count = self._heard.get(key, (0, time_s))[0] + 1
        self._heard[key] = (count, time_s)
        fields: dict[str, Any] = {"mmsi": mmsi, NAME_KEY_FIELD: key, **report.fields, "ais_channel": channel,
                                  "messages": count}
        if frame.level_dbfs is not None:
            fields["level_dbfs"] = frame.level_dbfs
        family = report.family or family_of(mmsi)
        if family is not None:
            fields["family"] = family
        # The type of ship given, else a family that the message names, else the latest look, else the MMSI's.
        kept = self._looks.get(key)
        if report.ship_code is not None:
            kept = look(report.ship_code)
        elif report.family is not None and report.family != ais_messages.VESSEL:
            kept = FAMILY_LOOKS[report.family]
        elif kept is None and family is not None:
            kept = FAMILY_LOOKS[family]
        if kept is not None:
            self._looks[key] = kept
            fields["shape"], fields["colour"] = kept
        if "virtual" in report.fields:
            fields["outlined"] = report.fields["virtual"]
        if report.family == ais_messages.VTS:
            fields["outlined"] = True       # a synthetic target, which no AIS station sends
        if report.family in (ais_messages.AREA, ais_messages.ROUTE):
            self._draw(key, output)
        if report.geometry:
            fields[GEOMETRY_FIELD] = report.geometry
        entity = output.entities.setdefault(key, {})
        entity.update(fields)
        for each in report.absent:
            entity.pop(each, None)
        # The fields that the block's latest messages mark not available, which an earlier one may have given.
        cleared = [each for each in output.cleared.get(key, []) if each not in fields]
        cleared += [each for each in report.absent if each not in cleared]
        if cleared:
            output.cleared[key] = cleared
        else:
            output.cleared.pop(key, None)

    def _draw(self, key: str, output: Output) -> None:
        """``key``, an area notice or a route, heard last; the one heard
        longest ago gone beyond ``DRAWN_MAX``."""
        self._drawn.pop(key, None)
        self._drawn[key] = None
        if len(self._drawn) > DRAWN_MAX:
            self._forget(next(iter(self._drawn)), output)

    def _forget(self, key: str, output: Output) -> None:
        """``key`` gone at once, with what the block gave of it."""
        for kept in (self._heard, self._looks, self._drawn, output.entities, output.cleared):
            kept.pop(key, None)
        if key not in output.gone:
            output.gone.append(key)


def look(code: int) -> tuple[str, str]:
    """The map's shape and colour of a vessel whose type of ship and cargo
    is ``code`` (Table 51), shapes.js's names: those of a vessel of no
    known type for a code that names no type or the tens 9, Other."""
    if code in FISHING_CODES:
        return "fishing", "fishing"
    if code in SERVICE_CODES:
        return "tug", "service"
    if code == 36:
        return "sailing", "pleasure"
    if code == 37:
        return "pleasure", "pleasure"
    if ais_messages.ship_type(code) is not None and code // 10 in TENS_LOOKS:
        return TENS_LOOKS[code // 10]
    return FAMILY_LOOKS[ais_messages.VESSEL]


def family_of(mmsi: str) -> str | None:
    """The family of station that a nine-digit MMSI names by its first
    digits (Recommendation ITU-R M.585-9, Annex 1): a coast or base
    station's 00, an aid to navigation's 99, a SAR aircraft's 111, a
    ship's MID first, 2 to 7; None for the others, such as a group's 0,
    a handheld's 8 or an AIS-SART's 970."""
    if mmsi.startswith("00"):
        return ais_messages.BASE
    if mmsi.startswith("99"):
        return ais_messages.ATON
    if mmsi.startswith("111"):
        return ais_messages.SAR
    if mmsi[0] in "234567":
        return ais_messages.VESSEL
    return None


# The binary broadcasts' names that ``ais_applications`` reads, which their lines start with.
APPLICATION_NAMES = {
    ais_applications.WEATHER_APPLICATION: "Meteorological and hydrographic data",
    ais_applications.EXTENDED_STATIC: "Extended static and voyage data",
    ais_applications.VTS_TARGETS: "VTS targets", ais_applications.TRAFFIC_SIGNAL: "Traffic signal",
    ais_applications.SHIP_WEATHER: "Weather observation", ais_applications.TEXT_DESCRIPTION: "Text description",
    ais_applications.AREA_NOTICE: "Area notice", ais_applications.ROUTE_INFORMATION: "Route",
    ais_applications.ENVIRONMENTAL: "Environmental data", ais_applications.TEXT_TELEGRAM: "Text",
    ais_applications.LEGACY_WEATHER: "Meteorological and hydrographic data, older format",
    ais_applications.LEGACY_VTS_TARGETS: "VTS targets, older format",
    ais_applications.DANGEROUS_CARGO: "Dangerous cargo", ais_inland.INLAND_STATIC: "Inland static and voyage data",
    ais_inland.INLAND_PERSONS: "Persons on board", ais_inland.BRIDGE_CLEARANCE: "Bridge clearance",
    ais_inland.WATER_LEVELS: "Water levels", ais_inland.OLDER_WATER_LEVELS: "Water levels, older format",
    ais_inland.SIGNAL_STATION: "Signal station", ais_inland.SIGNAL_STATUS: "Signal status",
    ais_inland.ISRS_TEXT: "Waterway text", ais_inland.EMMA_WARNING: "Weather warning",
    ais_inland.CONVOY: "Convoy", ais_inland.CONTROL: "Control message",
    ais_inland.GEOGRAPHIC_NOTICE: "Geographic notice",
    **dict.fromkeys(ais_regional.SEAWAY_STATIONS, "Seaway weather and water"),
    **dict.fromkeys(ais_regional.SEAWAY_LOCKS, "Seaway locks"),
    **dict.fromkeys(ais_regional.SEAWAY_VERSION, "Seaway version"),
    **dict.fromkeys(ais_regional.ATON_MONITORING, "Aid to navigation monitoring"),
    **dict.fromkeys(ais_regional.NATIONAL_TEXTS, "Text"),
    ais_regional.USCG_NOTICE: "Geographic notice", ais_regional.LINKED_TEXT: "Linked text",
    ais_regional.USCG_ENVIRONMENTAL: "Environmental data", ais_regional.WATERWAYS: "Waterways management",
    **dict.fromkeys(ais_regional.LOCK_STATUS, "Lock status"), ais_regional.INTENDED_ROUTE: "Route"}
# What an application's line says of its main values, in this order, speeds by their keys between braces.
APPLICATION_SAYS = (
    ("unexpected_version", "version {unexpected_version}, not read"), ("linkage_id", "for message {linkage_id}"),
    ("notice_action", "{notice_action}"), ("start_utc", "from {start_utc} UTC"),
    ("duration_min", "for {duration_min} min"), ("waypoint_eta", "next waypoint at {waypoint_eta} UTC"),
    ("waypoints", "{waypoints} waypoints"),
    ("waterway", "{waterway}"), ("waterway_vessel", "vessel {waterway_vessel}"),
    ("waterway_vessels", "vessels: {waterway_vessels}"), ("lock_status", "{lock_status}"),
    ("stoppage", "stoppage: {stoppage}"),
    ("location", "{location}"), ("present_weather", "{present_weather}"), ("signal", "signal: {signal}"),
    ("next_signal", "next: {next_signal}"), ("next_shift", "at {next_shift} UTC"),
    ("next_port", "next port {next_port}"), ("air_draught_metres", "air draught {air_draught_metres:g} m"),
    ("persons_on_board", "{persons_on_board} on board"),
    ("eni", "ENI {eni}"), ("inland_type", "{inland_type}"), ("crew_on_board", "crew {crew_on_board}"),
    ("passengers_on_board", "{passengers_on_board} passengers"),
    ("shipboard_personnel_on_board", "{shipboard_personnel_on_board} shipboard personnel"),
    ("convoy_formation", "formation {convoy_formation}"), ("barge_list", "barges {barge_list}"),
    ("isrs_code", "at {isrs_code}"), ("withdrawn", "withdrawn"), ("fairway_km", "{fairway_km}"),
    ("controlled_application", "{control} {controlled_application}"),
    ("reporting_interval_min", "every {reporting_interval_min} min"), ("control_timeout", "{control_timeout}"),
    ("bridge_clearance_metres", "clearance {bridge_clearance_metres:g} m"), ("measured_utc", "at {measured_utc} UTC"),
    ("lights", "lights: {lights}"),
    ("seaway_version", "version {seaway_version}"), ("lockage_order", "order: {lockage_order}"),
    ("vessel", "{vessel}"), ("last_location", "last at {last_location}"), ("last_ata_utc", "{last_ata_utc} UTC"),
    ("first_lock", "first lock {first_lock}"), ("first_lock_eta_utc", "ETA {first_lock_eta_utc} UTC"),
    ("second_lock", "second lock {second_lock}"), ("second_lock_eta_utc", "ETA {second_lock_eta_utc} UTC"),
    ("delayed_at", "delay at {delayed_at}"), ("supply_volts", "supply {supply_volts:g} V"),
    ("racon", "RACON: {racon}"), ("light", "light: {light}"), ("aton_health", "health: {aton_health}"),
    ("emma_type", "{emma_type}"), ("emma_intensity", "{emma_intensity}"), ("from_utc", "from {from_utc} UTC"),
    ("until_utc", "until {until_utc} UTC"), ("from_position", "from {from_position}"),
    ("to_position", "to {to_position}"), ("wind_from", "wind from {wind_from}"),
    ("wind_speed_kt", "wind {{wind_speed_kt}}"), ("wind_from_deg", "from {wind_from_deg}°"),
                ("wind_gust_kt", "gusts {{wind_gust_kt}}"), ("air_temperature_c", "air {air_temperature_c:g} °C"),
                ("pressure_hpa", "{pressure_hpa} hPa"), ("visibility_nm", "visibility {{visibility_nm}}"),
                ("water_level_metres", "water level {water_level_metres:g} m"),
                ("water_temperature_c", "water {water_temperature_c:g} °C"),
                ("wave_height_metres", "waves {wave_height_metres:g} m"))


def says(report: ais_messages.Report) -> str:
    """What a message says, in one line: its kind, then what it carries,
    a speed by its key between braces, which the message carries beside
    it and the interface shows in the units chosen."""
    values = report.fields
    parts = [ais_messages.KINDS.get(report.kind, f"Message {report.kind}")]
    if report.application in APPLICATION_NAMES:
        parts = [APPLICATION_NAMES[report.application]]
    elif report.application is not None:
        parts.append(f"DAC {report.application[0]}, FI {report.application[1]}")
    if report.addressee is not None:
        parts.append(f"to {report.addressee:09d}")
    for key in ("name", "call_sign", "ship_type", "aton_type", "status"):
        if key in values:
            parts.append(str(values[key]))
    if "latitude" in values:
        parts.append(f"{values['latitude']:.5f}, {values['longitude']:.5f}")
    if "speed_kt" in values:
        parts.append("{speed_kt}")
    if "course_deg" in values:
        parts.append(f"course {values['course_deg']:g}°")
    if "heading_deg" in values:
        parts.append(f"heading {values['heading_deg']}°")
    if "altitude_m" in values:
        parts.append("{altitude_m}")
    if "destination" in values:
        parts.append(f"to {values['destination']}" + (f", ETA {values['eta']}" if "eta" in values else ""))
    if "utc" in values:
        parts.append(f"{values['utc']} UTC")
    parts += [text.format(**values) for key, text in APPLICATION_SAYS if key in values]
    if report.application in (ais_applications.VTS_TARGETS, ais_applications.LEGACY_VTS_TARGETS):
        parts.append(f"{len(report.targets)} target" + ("" if len(report.targets) == 1 else "s"))
    if report.application in (ais_applications.ENVIRONMENTAL, ais_regional.USCG_ENVIRONMENTAL) and report.targets:
        parts.append(", ".join(target.station or "" for target in report.targets))
    if report.application in ais_regional.SEAWAY_STATIONS:
        parts += [target.fields.get("name") or target.station or "" for target in report.targets]
    if report.application == ais_inland.WATER_LEVELS:
        parts += [f"{target.fields['name']} {target.fields['water_level_metres']:g} m" for target in report.targets]
    if report.cancels:
        parts.append(f"cancels {report.station}" if report.station is not None else "cancellation")
    if report.text:
        parts.append(f'"{report.text}"')
    return ", ".join(parts)


def json_line(report: ais_messages.Report, frame: ais_link.Frame, time_s: float) -> str:
    """A message's line of the JSON output: one JSON object, its ``time``
    first, in UTC, ISO 8601 to the millisecond, then gpsd's ``type``,
    ``mmsi`` and ``channel``, then its fields under gpsd's names where it
    has them (``GPSD_NAMES``), Radiolack's keys otherwise, units and all,
    an addressed message's addressee (``dest_mmsi``) alone, a binary
    broadcast's ``dac`` and ``fi``, the stations that it speaks for
    (``targets``), its shapes (``geometry``) and its text, then
    ``level_dbfs``, its level; never a name that the user gave the
    station."""
    record: dict[str, Any] = {"time": _utc(time_s), "type": report.kind, "mmsi": report.mmsi,
                              "channel": frame.channel}
    if report.ship_code is not None:
        record["shiptype"] = report.ship_code
    record.update(_named(report.fields))
    if report.addressee is not None:
        record["dest_mmsi"] = report.addressee
    if report.application is not None:
        record["dac"], record["fi"] = report.application
    if report.station is not None:
        record["station"] = report.station
    if report.cancels:
        record["cancels"] = True
    if report.targets:
        record["targets"] = [{"station": target.station, **_named(target.fields)} for target in report.targets]
    if report.geometry:
        record["geometry"] = _plain(report.geometry)
    if report.text:
        record["text"] = report.text
    if frame.level_dbfs is not None and math.isfinite(frame.level_dbfs):
        record["level_dbfs"] = round(frame.level_dbfs, 1)
    return json.dumps(record, allow_nan=False)


def _named(fields: Mapping[str, Any]) -> dict[str, Any]:
    """``fields`` under gpsd's names where it has them, each value JSON's."""
    return {GPSD_NAMES.get(key, key): _plain(value) for key, value in fields.items()}


def _plain(value: Any) -> Any:
    """``value`` as JSON writes it: a number that is not finite as null,
    a tuple as a list, anything else that JSON has no form for as text."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _plain(each) for key, each in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(each) for each in value]
    return str(value)


def _utc(time_s: float) -> str:
    """``time_s`` (Unix time) in UTC, ISO 8601 to the millisecond."""
    return datetime.fromtimestamp(time_s, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def nmea(frames: Sequence[Heard]) -> bytes:
    """The NMEA output's bytes of a block's frames: their bare sentences."""
    return aivdm.lines([sentence for frame in frames for sentence in frame.sentences])


def json_lines(frames: Sequence[Heard]) -> bytes:
    """The JSON output's bytes of a block's frames: a line per message
    that reads, each with its line feed."""
    return "".join(f"{frame.json}\n" for frame in frames if frame.json is not None).encode()


def _channel(settings: Mapping[str, Value]) -> ChannelInput | None:
    frequency_hz = float(settings.get("frequency_hz", 0))
    if frequency_hz <= 0:
        return None
    return ChannelInput(frequency_hz, ais_link.CHANNEL_WIDTH_HZ, ais_link.CHANNEL_RATE_HZ)


def _reservation(settings: Mapping[str, Value]) -> Reservation:
    """Where the receiver reserved for AIS tunes: centred
    ``RESERVED_OFFSET_HZ`` above the channel's Frequency, at the lowest of
    ``RESERVED_RATES_HZ`` that it takes, its analogue bandwidth reaching
    the channel's far edge on either side."""
    channel = _channel(settings)
    if channel is None:
        raise ValueError("AIS cannot reserve the receiver: its Frequency is not set")
    return Reservation(channel.frequency_hz + RESERVED_OFFSET_HZ, RESERVED_RATES_HZ,
                       2 * (RESERVED_OFFSET_HZ + channel.width_hz / 2))


PLUGIN = Plugin(
    id="ais", name="AIS", family="open", input="channel",
    rates=(ais_link.CHANNEL_RATE_HZ * (1 - RATE_TOLERANCE), ais_link.CHANNEL_RATE_HZ * (1 + RATE_TOLERANCE)),
    make=AisDecoder, settings=(FREQUENCY,), views=("map", "table", "journal"), channel=_channel, reserve=_reservation,
    entity_s=STATION_S, entity_names=("station", "stations"), track_s=TRACK_S, groups=GROUPS,
    names=True, journal=NMEA,
    outputs=(LocalOutput("nmea", "NMEA", NMEA_PORT, nmea), LocalOutput("json", "JSON", JSON_PORT, json_lines)))
