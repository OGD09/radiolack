"""ACARS, the thirteenth plugin (docs/design/plugins.md, ACARS): the messages
that aircraft and their airlines exchange by radio, over two links (``Link``),
classic ACARS and VDL Mode 2, on the channels that the band plan names and on
one more frequency that the user types, heard both ways. Received only.

Each channel within the span (the core's ``channels``) comes at its link's
rate, read by a receiver of its own, ``acars_link``'s or ``vdl2_link``'s
(``_Listening``), which goes on when a setting changes; a loss ends the block
under way. VDL Mode 2's frames give an aircraft's ICAO address too; those
without an ACARS block are left out. The receiver may be reserved for one of
the links, as Band chooses (``_reservation``), its channels held together, as
the two lie some 5 MHz apart.

A block names its aircraft, and its direction by its identifier, a digit from
the aircraft, a letter from the ground; without an aircraft, it is a ground
station's own broadcast. The same block again within ``REPEATED_S`` is a
retransmission, counted and not shown. The blocks of a message are joined
(``_join``): an aircraft's by the message's number and the letter that counts
its blocks, so that a block that never came is known, the ground's by their
identifiers, which must follow each other, as nothing else ties them. A
message that lacks a block shows ``JOINED_S`` after its latest one, marked
incomplete, ``MISSING`` in the place of what never came: nothing tells that
the first blocks of the ground's message were missed.

The time-outs, the sublabels and the characters that begin an aircraft's
text are facts read in libacars's acars.c (MIT, nothing of it copied); the
labels' names come from public documents alone (``KINDS``), any other shows
as it is, "Label 5Z".

An aircraft's reports of leaving the gate, taking off, landing and reaching
the gate, "out", "off", "on" and "in", are read further (``Message.report``)
under four labels alone (``REPORTS``), the only ones that two open decoders,
acarsdec (GPL-2.0-only) and acars-decoder-typescript (MIT), lay out alike,
read as facts, nothing of them copied: no public document gives the layout.
The other labels said to carry such times stay text. A time is as sent:
nothing read says that it is UTC. An aircraft's row keeps those of its
flight (``_Leg``).

An aircraft's position reports to air traffic control, ADS-C's, are read by
``acars_adsc`` (``Message.position``): its entity takes the latest one's
place, with its way to its next two waypoints (``_place``).

An aircraft's entity keeps what its reports told long after them: its
``report``, one of ``EVENTS`` or ``POSITION``, says that its latest message
is itself that report, and leaves with the next message.

The messages that controllers and pilots exchange, CPDLC's, are read by
``acars_cpdlc`` (``Message.exchange``), and one that answers another names it
where it came (``AcarsDecoder._exchanged``).

The second plugin of private correspondence (docs/design/plugins.md, Private
correspondence, ACARS's privacy): never suggested nor started by itself, its
results in memory and to Radiolack's own clients alone, never in the log or
a problem report, the line on the law under its settings' heading. Only these
aircraft (``registrations``) drops the others where they are decoded.

An aircraft is an entity by its registration, kept an hour after its latest
message, named by the user. Its saved journal has a line per message
(``journal_line``), its local output, JSON, an object per message
(``json_line``) on port 8441 (``JSON_PORT``), both without the names given.
"""

from __future__ import annotations

import json
import math
import re
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from . import acars_adsc, acars_cpdlc, acars_link, vdl2_link
from .core import (ENTITIES_MAX, GEOMETRY_FIELD, NAME_KEY_FIELD, Block, ChannelInput, LocalOutput, Output, Plugin,
                   Reservation, Setting, Value, Waiting, first_decoded, mhz_text, rate_waits)
from .pagers import LAW, PRIVATE, shown

ID = "acars"
NAME = "ACARS"
RATE_TOLERANCE = 1e-6           # a channel's rate, as the core computes it, this close to its link's
HOLE = 0.5                      # samples: a recording's block this late or early does not follow the latest

JSON_PORT = 8441                # the JSON output's, beside NAVTEX's 8440
AIRCRAFT_S = 3600.0             # an aircraft leaves after an hour without a message
JOINED_S = {"aircraft": 660.0, "ground": 90.0}  # a message's next block waited for, by who sends it
REPEATED_S = 660.0              # the same block again within this long is a retransmission,
ANSWERED_S = 90.0               # or within this long without a text, as its identifier soon comes round again
BLOCKS_KEPT = 5_000             # blocks remembered, and messages waiting, at most
SAYING = ("phrases", "urgent", "answers")       # a message's fields that say what a controller or a pilot says
GROUND_IDS = "ABCDEFGHIJKLMNOPQRSTUVW"          # the identifiers that follow each other from the ground, in a ring
MISSING = "[part missing]"

AIRCRAFT, GROUND = "aircraft", "ground"

# The labels that a public document names: Eurocontrol, Datalink Performance and Capacity Analysis, 2024 report,
# 2.5.5.4; WAVECOM's help on ACARS for the ground stations' own; libacars's sources for the last five.
KINDS = {
    "_\x7f": "General response", "Q0": "Link test", "A9": "Airport information", "B9": "Airport information request",
    "C1": "Cabin printer", "RA": "Command response", "5U": "Weather request", "42": "User defined",
    "H1": "Aircraft systems", "SQ": "Ground station", ":;": "Frequency change",
    "SA": "Media advisory", "AA": "Controllers' message", "BA": "Pilots' message",
    "A6": "Position report request", "B6": "Position report",
    "QP": "Out", "QQ": "Off", "QR": "On", "QS": "In",       # REPORTS
}
# H1's sublabels, the system that sends or receives, from the same report.
SYSTEMS = {"DF": "flight data unit", "CF": "central fault display", "M1": "flight management computer"}

# The reports of a flight's times, by label: the departure and the destination, four letters each, then the hour and
# the minute (module docstring); what follows, the fuel, stays in the text alone.
REPORTS = {"QP": "out", "QQ": "off", "QR": "on", "QS": "in"}
EVENTS = ("out", "off", "on", "in")     # in a flight's order
POSITION = "position"                   # an aircraft's ``report`` while its latest message gives its position
POSITION_LABELS = ("B6", "H1")          # those that carry an aircraft's position reports
EXCHANGE_LABELS = ("AA", "BA", "H1")    # those that carry what controllers and pilots say
_REPORT = re.compile(r"([A-Z]{4})([A-Z]{4})([01][0-9]|2[0-3])([0-5][0-9])")


@dataclass(frozen=True)
class Link:
    """A way that the messages are sent: its name, which labels its channels,
    their width and rate, and what receives one."""

    name: str
    width_hz: float
    rate_hz: float
    receiver: Callable[[], acars_link.Receiver | vdl2_link.Receiver]

    def channel(self, frequency_hz: int) -> ChannelInput:
        return ChannelInput(float(frequency_hz), self.width_hz, self.rate_hz, label=self.name)


CLASSIC = Link("ACARS", acars_link.CHANNEL_WIDTH_HZ, acars_link.CHANNEL_RATE_HZ, acars_link.Receiver)
VDL2 = Link("VDL Mode 2", vdl2_link.CHANNEL_WIDTH_HZ, vdl2_link.CHANNEL_RATE_HZ, vdl2_link.Receiver)
LINKS = {link.name: link for link in (CLASSIC, VDL2)}

# A box per channel that a band plan names, VDL Mode 2's from the top, in the order that they are decoded: more lie
# within a span than are decoded at once, so that the first of them alone are ticked, 136.975 MHz, the whole world's
# common signalling channel, among them.
CLASSIC_HZ = (128_800_000, 131_450_000, 131_525_000, 131_550_000, 131_725_000, 131_825_000, 131_850_000)
VDL2_STEP_HZ = 25_000
VDL2_HZ = tuple(range(136_975_000, 136_675_000 - 1, -VDL2_STEP_HZ))
TICKED = 6
BOXES = tuple((link, hz, Setting(f"f{hz // 1000}", f"{mhz_text(hz)} MHz", "bool", link is CLASSIC or place < TICKED,
                                 group=f"{link.name} channels"))
              for link, frequencies in ((CLASSIC, CLASSIC_HZ), (VDL2, VDL2_HZ)) for place, hz in enumerate(frequencies))
FREE = Setting("free_hz", "Frequency", "number", 0, low=0, high=137_000_000, integer=True, group="Another channel",
               hint="Off")
BANDS = {"131": CLASSIC, "136": VDL2}
BAND = Setting("band", "Band", "choice", "131", group="Reserved receiver",
               options=tuple((value, f"{value} MHz, {link.name}") for value, link in BANDS.items()))
NOTES = ((f"{VDL2.name} channels", "Six are decoded at once at most, from the top."),
         (FREE.group, f"Decoded as {CLASSIC.name} and as {VDL2.name}."), (PRIVATE, LAW))
NO_CHANNELS = "no channel to decode: tick one of the band plan's, or type another frequency, in its settings"

# A receiver reserved for it: at one of AIS's rates, the first that it takes, centred above the channels held, so
# that their images and the DC lie clear of them. From 50 kHz above, 1.024 MS/s holds 131.450 to 131.850 MHz, and all
# of VDL Mode 2's.
RESERVED_RATES_HZ = (1_024_000.0, 1_200_000.0, 1_400_000.0, 1_800_000.0, 2_000_000.0, 2_048_000.0, 2_400_000.0,
                     2_500_000.0, 3_000_000.0, 6_000_000.0)
RESERVED_OFFSET_HZ = 50_000.0
RESERVED_SHARE = 0.9            # of half the span, where the channels held lie: within the receiver's own filter

_REGISTRATION = re.compile(r"[A-Z0-9-]{1,7}")


# ------------------------------------------------------------ The channels

def _channels(settings: Mapping[str, Value], planned: Sequence[tuple[int, str]]) -> tuple[ChannelInput, ...]:
    """Its channels, those to decode first, first: the frequency typed, over
    both links, then the band plan's that name it whose box is ticked."""
    named = {frequency_hz for frequency_hz, _ in planned}
    free_hz = int(settings.get(FREE.key, FREE.default))
    channels = [link.channel(free_hz) for link in LINKS.values()] if free_hz > 0 else []
    channels += [link.channel(frequency_hz) for link, frequency_hz, setting in BOXES
                 if frequency_hz in named and settings.get(setting.key, setting.default)]
    return tuple(dict.fromkeys(channels))       # the frequency typed may be a box's


def _offered(settings: Mapping[str, Value], planned: Sequence[tuple[int, str]]) -> dict[str, tuple[str, ...]]:
    """Nothing for the box of a channel that the band plan in use does not
    name, which the settings then leave out."""
    named = {frequency_hz for frequency_hz, _ in planned}
    return {setting.key: () for _, frequency_hz, setting in BOXES if frequency_hz not in named}


def _listed(frequencies_hz: Sequence[float]) -> str:
    """Channels, the lowest first, as one says them, more than two next to
    each other by the first and the last: "136.850 and 136.900 to 136.975
    MHz"."""
    runs: list[list[float]] = []
    for each in frequencies_hz:
        if runs and each - runs[-1][-1] == VDL2_STEP_HZ:
            runs[-1].append(each)
        else:
            runs.append([each])
    texts = [text for run in runs for text in
             ((f"{mhz_text(run[0])} to {mhz_text(run[-1])}",) if len(run) > 2 else map(mhz_text, run))]
    return f"{' and '.join((', '.join(texts[:-1]), texts[-1])) if len(texts) > 1 else texts[0]} MHz"


def _reservation(settings: Mapping[str, Value], planned: Sequence[tuple[int, str]]) -> Reservation:
    """Where a receiver reserved for it tunes: above the most channels of the
    link that Band chooses that the lowest of its rates holds together, the
    lowest ones among as many, but for those that are not decoded at once.
    Raises ValueError, saying why, while its settings give it none."""
    channels = _channels(settings, planned)
    if not channels:
        raise ValueError(f"{NAME} cannot reserve the receiver: {NO_CHANNELS}")
    band = str(settings.get(BAND.key, BAND.default))
    frequencies = sorted(each.frequency_hz for each in channels if each.label == BANDS[band].name)
    if not frequencies:
        raise ValueError(f"{NAME} cannot reserve the receiver: no channel to decode at {dict(BAND.options)[band]}: "
                         "choose another Band in its settings")
    half_hz = max(link.width_hz for link in LINKS.values()) / 2     # the frequency typed is heard both ways
    reach_hz = RESERVED_SHARE * RESERVED_RATES_HZ[0] / 2 - RESERVED_OFFSET_HZ - half_hz
    together = max(([each for each in frequencies if first <= each <= first + reach_hz] for first in frequencies),
                   key=len)
    held = sorted({each.frequency_hz for each in first_decoded(
        each for each in channels if each.frequency_hz in together)})
    centre_hz = held[-1] + RESERVED_OFFSET_HZ
    return Reservation(centre_hz, RESERVED_RATES_HZ, 2 * (centre_hz - held[0] + half_hz), label=_listed(held),
                       channels_hz=tuple(held))


# ------------------------------------------------------- Only these aircraft

def _plain(registration: str) -> str:
    """A registration as it is compared: some aircraft leave its hyphen
    out."""
    return registration.replace("-", "").upper()


@lru_cache(maxsize=8)       # read for each result shown as new settings come (still_shown)
def registrations(text: str) -> frozenset[str]:
    """The aircraft that Only these aircraft keeps, none for every one.
    Raises ValueError, saying why, for a text that lists anything else."""
    return frozenset(_plain(each) for each in registrations_text(text).split(", ") if each)


def registrations_text(text: str) -> str:
    """Only these aircraft as the setting keeps it: its registrations in
    capitals, a comma and a space between them. Raises ValueError, saying
    why, as ``registrations`` does."""
    listed = [each.strip().lstrip(".").upper() for each in text.split(",")]
    for each in filter(None, listed):
        if not _REGISTRATION.fullmatch(each) or not _plain(each):
            raise ValueError(f"Only these aircraft: {each[:24]!r} is not a registration: 7 letters, digits and "
                             "hyphens at most")
    return ", ".join(dict.fromkeys(filter(None, listed)))


def kept(registration: str, only: frozenset[str]) -> bool:
    """Whether Only these aircraft keeps a message of ``registration``, a
    ground station's own broadcast naming none."""
    return not only or _plain(registration) in only


def still_shown(fields: Mapping[str, Any], settings: Mapping[str, Value]) -> Mapping[str, Any] | None:
    """What new settings leave of a message or an aircraft shown
    (``Plugin.still_shown``)."""
    only = registrations(str(settings.get(ONLY.key, ONLY.default)))
    return fields if kept(str(fields.get("registration", "")), only) else None


# ------------------------------------------------------------- The messages

@dataclass(frozen=True)
class Report:
    """What an aircraft's report says: one of ``EVENTS``, when, "12:02" as
    sent, and the flight's departure and destination."""

    event: str
    time: str
    departure: str
    destination: str


@dataclass(frozen=True)
class Message:
    """A message: when its first block that came began (Unix time), its
    channel, that block's level, who sent it, its aircraft, "" for a
    ground station's own broadcast, its flight and its number, from an
    aircraft alone, its label, acknowledgement and text, how many blocks
    came, whether they are all there, its link's name, and its aircraft's
    ICAO address, six hexadecimal digits, "" where its link gives none."""

    time_s: float
    frequency_hz: int
    level_db: float
    sender: str
    registration: str
    flight: str
    number: str
    label: str
    acknowledgement: str
    text: str
    blocks: int = 1
    complete: bool = True
    link: str = CLASSIC.name
    icao_address: str = ""

    @property
    def kind(self) -> str:
        """Its type in words, with the system for one of the aircraft's
        systems."""
        name = KINDS.get(self.label)
        if name is None:
            return f"Label {shown(self.label)}"
        system = SYSTEMS.get(self.sublabel)
        return f"{name}, {system}" if system else name

    @property
    def sublabel(self) -> str:
        """The system that an H1 message names: ``#M1B`` from the aircraft,
        ``- #M1`` from the ground."""
        if self.label != "H1":
            return ""
        found = re.match(r"#(..)B" if self.sender == AIRCRAFT else r"- #(..)", self.text)
        return found.group(1) if found else ""

    @property
    def report(self) -> Report | None:
        """The report that it is, None for any other message and for one
        that is not laid out as expected."""
        event = REPORTS.get(self.label)
        found = _REPORT.match(self.text) if event and self.sender == AIRCRAFT and self.complete else None
        if event is None or found is None:
            return None
        departure, destination, hour, minute = found.groups()
        return Report(event, f"{hour}:{minute}", departure, destination)

    @property
    def position(self) -> acars_adsc.Report | None:
        """The position report that it carries, None for any other message
        and for one that names another aircraft than its own."""
        if self.sender != AIRCRAFT or not self.complete or self.label not in POSITION_LABELS:
            return None
        found = acars_adsc.read(self._application_text)
        return found if found is not None and found.registration == self.registration else None

    @property
    def exchange(self) -> acars_cpdlc.Message | None:
        """What a controller or a pilot says in it, None for any other
        message and for one that names another aircraft than its own."""
        if not self.complete or self.label not in EXCHANGE_LABELS:
            return None
        found = acars_cpdlc.read(self._application_text, uplink=self.sender == GROUND)
        return found if found is not None and found.registration == self.registration else None

    @property
    def _application_text(self) -> str:
        """Its text without what names a system before it, in an H1
        message."""
        if self.label != "H1":
            return self.text
        return re.sub(r"^#..B(/.. )?" if self.sender == AIRCRAFT else r"^- #..(/.. )?", "", self.text)

    @property
    def shown_text(self) -> str:
        """Its text, its line ends as line feeds, its other control
        characters by their names."""
        lines = re.sub(r"\r\n|\n\r|\r", "\n", self.text).split("\n")
        return "\n".join(map(shown, lines))

    def says(self) -> str:
        """Its line: its aircraft and flight, or that a ground station sent
        it to none, its type, what a controller or a pilot says in it and its
        text on one line."""
        whose = ", ".join(filter(None, (self.registration or "No aircraft", self.flight)))
        direction = "from the aircraft" if self.sender == AIRCRAFT else "from the ground"
        head = f"{whose}, {direction}, {self.kind}{'' if self.complete else ', incomplete'}"
        exchange = self.exchange
        if exchange is not None:
            head = f"{head}, {shown(exchange.says)}"
        return f"{head}: {shown(self.text)}" if self.text else head


def journal_line(message: Message) -> str:
    """A message's line of the saved journal, after its time: ``131.725 MHz,
    QQ-TST, XX0123, from the aircraft, Link test: text``, VDL Mode 2 named
    after the frequency, its control characters by their names."""
    link = "" if message.link == CLASSIC.name else f"{message.link}, "
    return f"{mhz_text(message.frequency_hz)} MHz, {link}{message.says()}"


def json_line(message: Message) -> str:
    """A message's line of the JSON output: its ``time`` in UTC, ISO 8601 to
    the millisecond, ``frequency_hz``, ``link``, "ACARS" or "VDL Mode 2",
    ``level_db``, its ``sender``, "aircraft" or "ground", the aircraft's
    ``registration``, ``icao_address``, which VDL Mode 2 alone gives, and
    ``flight``, null where it names none, its ``number``, ``label``,
    ``sublabel``, ``type`` in words and ``acknowledgement``, null where there
    is none, the ``blocks`` that came, whether it is ``complete``, its
    ``text`` as received, and what a report says (``Message.report``), null
    for any other message: its ``event``, its ``event_time``, "12:02" as sent, its
    ``departure`` and its ``destination``, and its ``position``
    (``Message.position``), null for any other message: the aircraft's
    ``latitude``, ``longitude``, ``altitude_ft``, ``time`` there, true
    ``track_deg`` and ``speed_kt`` over the ground, whether it is an
    ``emergency``'s, its ``next_time`` at its next waypoint, and its
    ``route``, the one or two waypoints that it gives; and its ``cpdlc``
    (``Message.exchange``), null for any other message: its ``kind``, as its
    text names it, "AT1" for a message, "CR1" for a connection's request,
    "CC1" for its confirmation and "DR1" for its end, its ``number``, the
    number of the one that it ``answers`` and its ``time``, null for what it
    does not give, and its ``phrases``, each its ``number``, "uM20" from the
    ground or "dM0" from the aircraft, and its ``words``."""
    report, position, exchange = message.report, message.position, message.exchange
    placed = None
    if position is not None:
        reported_s, next_s = _times(message, position)
        placed = {**asdict(position.position.rounded), "time": reported_s and _utc(reported_s),
                  "track_deg": position.track_deg, "speed_kt": position.speed_kt, "emergency": position.emergency,
                  "next_time": next_s and _utc(next_s), "route": [asdict(point.rounded) for point in position.route]}
    return json.dumps({
        "time": _utc(message.time_s), "frequency_hz": message.frequency_hz, "link": message.link,
        "level_db": message.level_db, "sender": message.sender, "registration": message.registration or None,
        "icao_address": message.icao_address or None, "flight": message.flight or None,
        "number": message.number or None, "label": message.label, "sublabel": message.sublabel or None,
        "type": message.kind, "acknowledgement": message.acknowledgement or None, "blocks": message.blocks,
        "complete": message.complete, "text": message.text, "event": report and report.event,
        "event_time": report and report.time, "departure": report and report.departure,
        "destination": report and report.destination, "position": placed,
        "cpdlc": exchange and {
            "kind": exchange.kind, "number": exchange.number, "answers": exchange.answers, "time": exchange.time,
            "phrases": [{"number": number, "words": words} for number, words in exchange.phrases]}})


def _utc(time_s: float) -> str:
    """A Unix time in UTC, ISO 8601 to the millisecond."""
    return datetime.fromtimestamp(time_s, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _times(message: Message, position: acars_adsc.Report) -> tuple[float | None, float | None]:
    """When a message's aircraft was at its position, and when it is to reach
    its next waypoint, Unix times, None for one that it does not tell."""
    reported_s = position.reported_s(message.time_s)
    if reported_s is None or position.next_in_s is None:
        return reported_s, None
    return reported_s, reported_s + position.next_in_s


def position_fields(message: Message, position: acars_adsc.Report) -> dict[str, Any]:
    """A position report's fields, on its message and its aircraft."""
    reported_s, next_s = _times(message, position)
    here, following = position.position.rounded, position.route[0].rounded if position.route else None
    fields = {
        "latitude": here.latitude, "longitude": here.longitude, "altitude_ft": here.altitude_ft,
        "position_s": reported_s, "track_deg": None if position.track_deg is None else round(position.track_deg, 1),
        "speed_kt": position.speed_kt, "emergency": position.emergency or None,
        "next_latitude": following and following.latitude, "next_longitude": following and following.longitude,
        "next_s": next_s}
    return {name: value for name, value in fields.items() if value is not None}


def json_lines(frames: Sequence[str]) -> bytes:
    """The JSON output's bytes of a block's messages: a line each."""
    return "".join(f"{frame}\n" for frame in frames).encode()


@dataclass
class _Joining:
    """A message whose blocks are coming: the first that came, when the
    latest one did and its identifier, their texts by their place, and the
    last one's place once it came."""

    first: Message
    latest_s: float
    latest_id: str
    texts: dict[int, str] = field(default_factory=dict)
    last: int | None = None

    def message(self) -> Message:
        """What came of it, ``MISSING`` where a block, or several in a row,
        did not."""
        parts: list[str] = []
        for place in range(max(self.texts) + 1 if self.last is None else self.last + 1):
            text = self.texts.get(place)
            if text is not None:
                parts.append(text)
            elif not parts or parts[-1] is not MISSING:
                parts.append(MISSING)
        if self.last is None:
            parts.append(MISSING)
        return replace(self.first, text="".join(parts), blocks=len(self.texts),
                       complete=all(part is not MISSING for part in parts))

    @property
    def whole(self) -> bool:
        return self.last is not None and all(place in self.texts for place in range(self.last + 1))


@dataclass
class _Leg:
    """An aircraft's flight, as its reports tell it: its number, departure
    and destination, its times by event, and when the latest report was
    sent."""

    flight: tuple[str, str, str]
    times: dict[str, str]
    latest_s: float

    def take(self, message: Message, report: Report) -> None:
        """A report sent after the latest one: those of another flight go,
        as do the events that follow it, but when it repeats one known."""
        flight = (message.flight, report.departure, report.destination)
        leaving = report.event in ("out", "off")
        self.latest_s = message.time_s
        if flight == self.flight and self.times.get(report.event) == report.time:
            return
        if flight != self.flight or leaving and not self.times.keys().isdisjoint(("on", "in")):
            self.flight, self.times = flight, {}
        before = EVENTS[:EVENTS.index(report.event)]
        self.times = {event: time for event, time in self.times.items() if event in before}
        self.times[report.event] = report.time

    def fields(self) -> dict[str, str]:
        """Its aircraft's fields."""
        return {"departure": self.flight[1], "destination": self.flight[2],
                **{f"{event}_time": time for event, time in self.times.items()}}


def _next_id(block_id: str) -> str:
    """The identifier that follows a ground's block's."""
    return GROUND_IDS[(GROUND_IDS.index(block_id) + 1) % len(GROUND_IDS)]


def _icao_address(frame: vdl2_link.Frame) -> str:
    """The address of the aircraft that a frame is from or to, "" where
    neither end is one."""
    ends = (frame.source, frame.destination)
    return next((f"{end.address:06X}" for end in ends if end.kind == vdl2_link.AIRCRAFT), "")


class _Listening:
    """A channel's receiver, its link's, and how its samples stand against
    the clock."""

    def __init__(self, link: Link) -> None:
        self._rate_hz = link.rate_hz
        self._receiver = link.receiver()
        self._count = 0                 # the samples given, those lost included
        self.end_s = 0.0                # when the latest of them was read, as ``time.time()``

    def take(self, block: Block) -> list[tuple[float, acars_link.Block, str]]:
        """The blocks that ``block``'s samples complete, each with when it
        began and its aircraft's ICAO address, "" where its link gives
        none."""
        if self._count:
            missing_s = block.lost_s
            if block.recorded:          # its times alone tell its holes
                late_s = block.time_s - len(block.samples) / self._rate_hz - self.end_s
                missing_s = late_s if abs(late_s) > HOLE / self._rate_hz else 0.0
            if missing_s:
                missing = max(0, round(missing_s * self._rate_hz))
                self._receiver.restart(missing)
                self._count += missing
        self._count += len(block.samples)
        self.end_s = block.time_s
        began_s = block.time_s - self._count / self._rate_hz
        found = []
        for each in self._receiver.process(block.samples):
            if isinstance(each, acars_link.Block):
                found.append((began_s + each.time_s, each, ""))
            elif each.acars is not None:
                found.append((began_s + each.time_s, each.acars, _icao_address(each)))
        return found


class AcarsDecoder:
    """The plugin's decoder (module docstring), on blocks of its channels
    in turn."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._source_hz = rate_hz       # the receiver's, or the recording's
        self._only = registrations(str(settings.get(ONLY.key, ONLY.default)))
        self._listening: dict[tuple[int, str], _Listening] = {}         # by frequency and link
        self._blocks: OrderedDict[tuple[str, ...], float] = OrderedDict()       # each one's latest time
        self._joining: OrderedDict[tuple[str, ...], _Joining] = OrderedDict()
        # Each aircraft's messages and retransmissions counted, when it was last heard, that one at the end, and when
        # the message that its entity shows began.
        self._heard: OrderedDict[str, tuple[int, int, float, float]] = OrderedDict()
        self._legs: dict[str, _Leg] = {}        # the flight that each aircraft's reports tell, among those heard
        # When each aircraft's latest position report came, and its fields.
        self._placed: dict[str, tuple[float, dict[str, Any]]] = {}
        # What controllers and pilots said, by aircraft, then by control centre, sender and number, and the fields that
        # say what each aircraft's latest message says or reports.
        self._said: dict[str, dict[tuple[str, str, int | None], str]] = {}
        self._saying: dict[str, dict[str, Any]] = {}
        self._recorded = False

    def carry(self, previous: AcarsDecoder) -> None:
        """Go on from ``previous``, which new settings replaced while the
        plugin runs: its receivers, the messages under way and the counts,
        but those of the aircraft that Only these aircraft no longer
        keeps."""
        self._listening, self._blocks, self._recorded = previous._listening, previous._blocks, previous._recorded
        self._joining = OrderedDict((key, each) for key, each in previous._joining.items()
                                    if kept(each.first.registration, self._only))
        self._heard = OrderedDict((key, each) for key, each in previous._heard.items() if kept(key, self._only))
        self._legs = {key: each for key, each in previous._legs.items() if key in self._heard}
        self._placed = {key: each for key, each in previous._placed.items() if key in self._heard}
        self._said = {key: each for key, each in previous._said.items() if key in self._heard}
        self._saying = {key: each for key, each in previous._saying.items() if key in self._heard}

    def process(self, block: Block) -> Output | None:
        assert block.channel is not None
        channel, link = block.channel, LINKS[block.channel.label]
        rates = (link.rate_hz * (1 - RATE_TOLERANCE), link.rate_hz * (1 + RATE_TOLERANCE))
        why = rate_waits(rates, "channels", block.rate_hz, self._source_hz)
        if why is not None:             # a recording's, at a rate without an exact ratio
            raise Waiting(why)
        key = round(channel.frequency_hz), link.name
        if key not in self._listening:
            self._listening[key] = _Listening(link)
        self._recorded = block.recorded
        output = Output()
        for began_s, each, icao_address in self._listening[key].take(block):
            self._take(key, began_s, each, icao_address, block.time_s, output)
        return self._given(block.time_s, output)

    def idle(self, time_s: float, context: Any) -> Output | None:
        """No block comes any more: the messages under way end in their
        time."""
        return self._given(time_s, Output())

    def finish(self) -> Output | None:
        """What a recording, read whole, leaves incomplete; a receiver's
        messages go on (``carry``)."""
        output = Output()
        if self._recorded:
            while self._joining:
                _, joining = self._joining.popitem(last=False)
                self._tell(joining.message(), joining.latest_s, output)
        return output if output.messages else None

    def _given(self, time_s: float, output: Output) -> Output | None:
        """``output``, with the messages that waited long enough, or None
        for nothing."""
        for key, joining in list(self._joining.items()):
            excess = len(self._joining) > BLOCKS_KEPT
            if excess or time_s - joining.latest_s > JOINED_S[joining.first.sender]:
                del self._joining[key]
                self._tell(joining.message(), time_s, output)
        while self._blocks and (len(self._blocks) > BLOCKS_KEPT
                                or time_s - next(iter(self._blocks.values())) > REPEATED_S):
            self._blocks.popitem(last=False)
        while self._heard and (len(self._heard) > ENTITIES_MAX
                               or time_s - next(iter(self._heard.values()))[2] >= AIRCRAFT_S):
            registration, _ = self._heard.popitem(last=False)
            for kept_of_it in (self._legs, self._placed, self._said, self._saying):
                kept_of_it.pop(registration, None)
        return output if output.entities or output.messages else None

    def _take(self, channel: tuple[int, str], began_s: float, block: acars_link.Block, icao_address: str,
              time_s: float, output: Output) -> None:
        """A block received on a channel, its frequency and link: a
        retransmission counted, or its message once whole."""
        sender = AIRCRAFT if block.block_id.isdigit() else GROUND
        registration = shown(block.registration.strip(". \0"))
        if not kept(registration, self._only):
            return
        alike = (block.registration, block.block_id, block.label, block.text,
                 "" if block.text else block.acknowledgement)
        latest_s = self._blocks.pop(alike, None)
        self._blocks[alike] = time_s
        if latest_s is not None and time_s - latest_s <= (REPEATED_S if block.text else ANSWERED_S):
            if registration:
                self._count(registration, output, time_s, repeated=True)
            return
        text, number, flight = block.text, "", ""
        if sender == AIRCRAFT and len(text) >= 10 and "A" <= text[3] <= "Z":
            number, flight, text = shown(text[:4]), shown(text[4:10].strip()), text[10:]
        frequency_hz, link = channel
        message = Message(began_s, frequency_hz, round(block.level_db, 1), sender, registration, flight, number,
                          block.label, "" if block.acknowledgement in "\x15\0" else shown(block.acknowledgement), text,
                          link=link, icao_address=icao_address)
        self._join(message, block, time_s, output)

    def _join(self, message: Message, block: acars_link.Block, time_s: float, output: Output) -> None:
        """Join a block to its message, told once whole."""
        if message.number:
            key = (block.registration, block.label, block.text[:3])
            place = ord(block.text[3]) - ord("A")
            joining = self._joining.get(key)
        elif block.block_id and block.block_id in GROUND_IDS:
            key, place = (block.registration, block.label), 0
            joining = self._joining.get(key)
            if joining is not None and block.block_id == _next_id(joining.latest_id):
                place = max(joining.texts) + 1
            elif joining is not None:           # another message, or what follows a block that never came
                del self._joining[key]
                self._tell(joining.message(), time_s, output)
                joining = None
        else:                                   # nothing ties it to another
            if block.more:
                message = replace(message, text=message.text + MISSING, complete=False)
            self._tell(message, time_s, output)
            return
        if joining is None:
            joining = self._joining[key] = _Joining(message, time_s, block.block_id)
        joining.texts[place] = message.text
        joining.latest_s, joining.latest_id = time_s, block.block_id
        if not block.more:
            joining.last = place
        if joining.whole:
            del self._joining[key]
            self._tell(joining.message(), time_s, output)

    def _tell(self, message: Message, time_s: float, output: Output) -> None:
        """A message, its aircraft, its journal's line and its JSON
        object."""
        fields: dict[str, Any] = {
            "sender": message.sender, "kind": message.kind, "label": shown(message.label),
            "frequency_hz": message.frequency_hz, "link": message.link, "level_db": message.level_db,
            "complete": message.complete, "text": message.shown_text, "received_s": round(message.time_s, 1),
            **{name: value for name, value in (("flight", message.flight), ("icao_address", message.icao_address))
               if value}}
        if message.registration:
            fields.update({"registration": message.registration, NAME_KEY_FIELD: message.registration})
            self._count(message.registration, output, time_s, fields)
        exchange = message.exchange
        if exchange is not None:
            fields.update(self._exchanged(message, exchange))
        report, position = message.report, message.position
        if message.registration and fields["received_s"] == self._heard[message.registration][3]:   # its latest
            saying = {name: fields[name] for name in SAYING if name in fields}
            if report is not None or position is not None:
                saying["report"] = POSITION if report is None else report.event
            self._show(message.registration, self._saying.get(message.registration, {}), saying, output)
            self._saying[message.registration] = saying
        if report is not None:
            fields.update({"event": report.event, "event_time": report.time, "departure": report.departure,
                           "destination": report.destination})
            if message.registration:
                self._follow(message, report, output)
        if position is not None:
            fields.update(position_fields(message, position))
            self._place(message, position, output)
        output.messages.append({"says": message.says(), **fields})
        output.journal.append((message.time_s, journal_line(message)))
        output.frames.append(json_line(message))

    def _exchanged(self, message: Message, exchange: acars_cpdlc.Message) -> dict[str, Any]:
        """What a controller or a pilot says, a message's fields ``SAYING``:
        its phrases, those by which the pilots call for help, and the words of
        the message that it answers, where that one came. Each control centre
        numbers its own, from the connection on."""
        said = self._said.setdefault(message.registration, {})
        if exchange.kind != acars_cpdlc.MESSAGE:    # a connection that begins or ends
            for key in [key for key in said if key[0] == exchange.centre]:
                del said[key]
        fields: dict[str, Any] = {"phrases": [shown(words) for _, words in exchange.phrases] or [exchange.says]}
        if exchange.urgent:
            fields["urgent"] = exchange.urgent
        answered = said.get((exchange.centre, GROUND if message.sender == AIRCRAFT else AIRCRAFT, exchange.answers))
        if answered is not None:
            fields["answers"] = answered
        if exchange.number is not None:         # a number comes round again: its latest message is the one answered
            said[exchange.centre, message.sender, exchange.number] = " / ".join(fields["phrases"])
        return fields

    def _follow(self, message: Message, report: Report, output: Output) -> None:
        """A report's flight on its aircraft's entity: its route and its
        times, those of the flight before cleared."""
        leg = self._legs.setdefault(message.registration, _Leg(("", "", ""), {}, -math.inf))
        if message.time_s < leg.latest_s:       # told late
            return
        before = leg.fields()
        leg.take(message, report)
        self._show(message.registration, before, leg.fields(), output)

    def _place(self, message: Message, position: acars_adsc.Report, output: Output) -> None:
        """A position report on its aircraft's entity, with its way to its
        next waypoints for the map, the report before cleared."""
        latest_s, before = self._placed.get(message.registration, (-math.inf, {}))
        if message.time_s < latest_s:           # told late
            return
        after = {**position_fields(message, position), "shape": "large"}
        if position.route:
            way = (point.rounded for point in (position.position, *position.route))
            after[GEOMETRY_FIELD] = [{"kind": "line", "points": [[point.latitude, point.longitude] for point in way]}]
        self._placed[message.registration] = message.time_s, after
        self._show(message.registration, before, after, output)

    @staticmethod
    def _show(registration: str, before: Mapping[str, Any], after: Mapping[str, Any], output: Output) -> None:
        """``after``'s fields on an aircraft's entity, those of ``before``
        that it no longer has cleared."""
        entity = output.entities[registration]
        gone = [name for name in before if name not in after]
        for name in gone:                       # told by this same output
            entity.pop(name, None)
        entity.update(after)
        cleared = dict.fromkeys([*output.cleared.pop(registration, []), *gone])
        cleared = [name for name in cleared if name not in after]
        if cleared:
            output.cleared[registration] = cleared

    def _count(self, registration: str, output: Output, time_s: float, fields: Mapping[str, Any] | None = None,
               repeated: bool = False) -> None:
        """An aircraft's entity, its messages and retransmissions counted,
        and its latest message: one that began before the one there, told
        late for its blocks, gives its flight and its address alone."""
        messages, repeats, _, latest_s = self._heard.pop(registration, (0, 0, 0.0, -math.inf))
        messages, repeats = messages + (not repeated), repeats + repeated
        if fields is not None and fields["received_s"] < latest_s:
            fields = {name: fields[name] for name in ("flight", "icao_address") if name in fields}
        elif fields is not None:
            latest_s = fields["received_s"]
        self._heard[registration] = messages, repeats, time_s, latest_s
        output.entities.setdefault(registration, {}).update({
            "registration": registration, NAME_KEY_FIELD: registration, **(fields or {}),
            "messages": messages, "retransmissions": repeats})


ONLY = Setting("only", "Only these aircraft", "text", "", group=PRIVATE, check=registrations_text,
               hint="Every aircraft")

PLUGIN = Plugin(
    id=ID, name=NAME, family="private", input="channels", several_rates=True, rates=(CLASSIC.rate_hz, VDL2.rate_hz),
    make=AcarsDecoder, settings=(*(setting for _, _, setting in BOXES), FREE, BAND, ONLY), channels=_channels,
    reserve_planned=_reservation, offered=_offered, still_shown=still_shown, entity_s=AIRCRAFT_S,
    track_s=AIRCRAFT_S,
    entity_names=("aircraft", "aircraft"), notes=NOTES, names=True,
    views=("journal", "table", "map"), map_once_placed=True, journal_name="Messages", journal=NAME,
    no_channels=NO_CHANNELS,
    outputs=(LocalOutput("json", "JSON", JSON_PORT, json_lines),))
