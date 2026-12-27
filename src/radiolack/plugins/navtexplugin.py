"""NAVTEX, the eleventh plugin (docs/design/plugins.md, NAVTEX): the safety
messages that coast stations send to ships as text, navigational warnings,
weather, search and rescue, on 518, 490 and 4209.5 kHz and on one more
frequency that the user types. Received only.

Each frequency within the span comes as a channel at 12 kS/s (the core's
``channels``), read by a ``navtex.Receiver`` and a ``navtex.Reader`` of its
own (``_Listening``), which go on when a setting changes. The samples that
its input lost are replaced with silence, so that the station followed
keeps its timing and what was missed shows as lost; ``SILENCE_S`` of it is
as long as a station and its message last without a signal, so that no more
is ever given, and a channel without samples for as long, or a recording's
end, ends them too.

A message is an entity, by its frequency and its identity, ``B1B2B3B4``:
the station's letter, the type and the number. It stays ``KEPT_S``, three
days, from its latest reception, whatever else is told of it meanwhile, so
that the decoder says itself when it leaves. Another reception updates
it: the receptions are counted and the best
copy kept whole, the one that misses the fewest characters, a later one
among equals; two copies are never mixed. A number that comes back with a
text that plainly differs (``plainly_differs``) starts an entity of its own.
One whose identity did not come whole goes to the journal alone, with its
text.

``web/navtex-stations.json`` lists the stations, from an IMO circular whose
name and date it gives: the nearest to the antenna among those of a
message's letter on its frequency is its probable station, which the user
may rename, by frequency and letter (``name_key``). Without the antenna's
position, the letter alone tells it.

The receiver may be reserved for it (``_reservation``), 518 and 490 kHz held
together.

Its saved journal has a line per reception (``journal_line``), and its local
output, JSON, an object per reception (``json_line``) on port 8440
(``JSON_PORT``), a message whose identity did not come whole included in
both.
"""

from __future__ import annotations

import difflib
import functools
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from ..sky import Sky
from . import maidenhead, navtex
from .core import NAME_KEY_FIELD, Block, ChannelInput, LocalOutput, Output, Plugin, Reservation, Setting, Value
from .navtex import LOST, Message, Reader, Receiver

log = logging.getLogger(__name__)

ID = "navtex"
NAME = "NAVTEX"
RATE_HZ = navtex.CHANNEL_RATE_HZ
RATE_TOLERANCE = 1e-6           # the channel's rate, as the core computes it, this close to 12 kS/s
STATIONS_FILE = Path(__file__).parents[1] / "web" / "navtex-stations.json"

JSON_PORT = 8440                # the JSON output's, beside LoRa's 8439

KEPT_S = 72 * 3600.0            # a message leaves this long after its latest reception: the IMO manual's 72 hours
KEPT_MAX = 500                  # the messages kept at most, those received the longest ago leaving first
SILENCE_S = 16.0                # the silence that ends a station (``navtex.UNFOLLOWED``) and its message
HOLE_S = 0.02                   # a recording's block this far from the previous one's end follows a hole
SIGNAL_S = navtex.ELEMENTS / navtex.BAUD         # a character's
DIFFERENT_WORDS = 2             # two copies of one message differ by as many words at most,
DIFFERENT_SHARE = 0.1           # or by this share of those compared

RESCUE, WARNINGS, WEATHER, FORECASTS, OTHER = "rescue", "warnings", "weather", "forecasts", "other"
GROUPS = ((RESCUE, "Search and rescue"), (WARNINGS, "Navigational warnings"), (WEATHER, "Weather warnings"),
          (FORECASTS, "Forecasts"), (OTHER, "Other messages"))
# The types, ``B2``, from the NAVTEX Manual's Table 1 (MSC.1/Circ.1403/Rev.2): each one's group and name.
KINDS = {
    "A": (WARNINGS, "Navigational warning"), "B": (WEATHER, "Weather warning"), "C": (OTHER, "Ice report"),
    "D": (RESCUE, "Search and rescue"), "E": (FORECASTS, "Forecast"), "F": (OTHER, "Pilot and traffic services"),
    "G": (OTHER, "AIS service"), "H": (OTHER, "LORAN"), "J": (OTHER, "Satellite navigation"),
    "K": (OTHER, "Other navigation aids"), "L": (WARNINGS, "Navigational warning"), "V": (OTHER, "Special service"),
    "W": (OTHER, "Special service"), "X": (OTHER, "Special service"), "Y": (OTHER, "Special service"),
    "Z": (OTHER, "No message on hand"),
}

FREQUENCIES = "Frequencies"
NOT_FOR_NAVIGATION = "Not for navigation: it does not replace a ship's approved receiver."
BOXES = ((518_000, Setting("f518", "518 kHz, international", "bool", True, group=FREQUENCIES)),
         (490_000, Setting("f490", "490 kHz, national", "bool", True, group=FREQUENCIES)),
         (4_209_500, Setting("f4209", "4209.5 kHz, national, shortwave", "bool", True, group=FREQUENCIES)))
FREE = Setting("free_hz", "Another frequency", "number", 0, low=0, high=30_000_000, integer=True, group=FREQUENCIES,
               hint="Off")
SETTINGS = (*(setting for _, setting in BOXES), FREE)
NO_CHANNELS = "no frequency to decode: tick one, or type another, in its settings"

# A receiver reserved for it: at one of AIS's rates, the first that it takes, above the frequencies that it holds, as
# an RTL-SDR in direct sampling tunes no lower than half its rate, 512 kHz. 94 kHz above 518 kHz, the images of 518
# and 490 kHz, 706 and 734 kHz, fall between medium wave's channels, 9 kHz apart or 10 kHz, never on a carrier.
RESERVED_RATES_HZ = (1_024_000.0, 1_200_000.0, 1_400_000.0, 1_800_000.0, 2_000_000.0, 2_048_000.0, 2_400_000.0,
                     2_500_000.0, 3_000_000.0, 6_000_000.0)
RESERVED_OFFSET_HZ = 94_000.0
RESERVED_SHARE = 0.9            # of half the span, where the channels held lie: within the receiver's own filter


def khz_text(frequency_hz: float) -> str:
    """A frequency in kilohertz, to the hertz: "4209.5"."""
    return f"{frequency_hz / 1e3:.3f}".rstrip("0").rstrip(".")


def _listed(frequencies_hz: Sequence[float]) -> str:
    """Frequencies as one says them: "518 and 490 kHz"."""
    texts = [khz_text(each) for each in frequencies_hz]
    return f"{' and '.join((', '.join(texts[:-1]), texts[-1])) if len(texts) > 1 else texts[0]} kHz"


def _channels(settings: Mapping[str, Value], planned: Sequence[tuple[int, str]]) -> tuple[ChannelInput, ...]:
    """Its channels: the band plan's frequencies that name it whose box is
    ticked, then the one typed."""
    named = {frequency_hz for frequency_hz, _ in planned}
    frequencies = [frequency_hz for frequency_hz, setting in BOXES
                   if frequency_hz in named and settings.get(setting.key, setting.default)]
    free_hz = int(settings.get(FREE.key, FREE.default))
    if free_hz > 0 and free_hz not in frequencies:
        frequencies.append(free_hz)
    return tuple(ChannelInput(float(each), navtex.CHANNEL_WIDTH_HZ, RATE_HZ, label=f"{khz_text(each)} kHz")
                 for each in frequencies)


def _reservation(settings: Mapping[str, Value], planned: Sequence[tuple[int, str]]) -> Reservation:
    """Where a receiver reserved for it tunes: its first frequency, 518 kHz
    while it is ticked, and each other one that the lowest of its rates
    holds beside it: 490 kHz, never 4209.5 kHz. Raises ValueError, saying
    why, while its settings give it none."""
    channels = _channels(settings, planned)
    if not channels:
        raise ValueError(f"{NAME} cannot reserve the receiver: {NO_CHANNELS}")

    def placed(frequencies_hz: Sequence[float]) -> tuple[float, float]:
        centre_hz = max(frequencies_hz) + RESERVED_OFFSET_HZ
        return centre_hz, centre_hz - min(frequencies_hz) + navtex.CHANNEL_WIDTH_HZ / 2

    held = [channels[0].frequency_hz]
    for each in channels[1:]:
        if placed([*held, each.frequency_hz])[1] <= RESERVED_SHARE * RESERVED_RATES_HZ[0] / 2:
            held.append(each.frequency_hz)
    centre_hz, reach_hz = placed(held)
    return Reservation(centre_hz, RESERVED_RATES_HZ, 2 * reach_hz, label=_listed(held), channels_hz=tuple(held))


@dataclass(frozen=True)
class Station:
    """A station of the list: what it sends on one frequency."""

    frequency_hz: int
    letter: str
    name: str
    country: str
    latitude: float
    longitude: float
    language: str


@functools.lru_cache(maxsize=1)
def stations() -> tuple[Station, ...]:
    """The stations that Radiolack ships, none when their file does not
    read, which the output says."""
    try:
        return tuple(Station(**each) for each in json.loads(STATIONS_FILE.read_text(encoding="utf-8"))["stations"])
    except (OSError, ValueError, TypeError, KeyError) as error:
        log.warning("NAVTEX's list of stations does not read: %s", error)
        return ()


def probable_station(frequency_hz: int, letter: str, antenna: tuple[float, float] | None) -> Station | None:
    """The nearest station to the antenna among those of a letter on a
    frequency, None without the antenna's position or any such station."""
    if antenna is None:
        return None
    return min((each for each in stations() if (each.frequency_hz, each.letter) == (frequency_hz, letter)),
               key=lambda each: maidenhead.distance_km(antenna, (each.latitude, each.longitude)), default=None)


def plainly_differs(one: Message, other: Message) -> bool:
    """Whether two receptions under one identity are two messages: more
    than ``DIFFERENT_WORDS`` words, and than ``DIFFERENT_SHARE`` of those
    compared, came whole in both and differ. Where a character was lost,
    and beyond where a copy was cut short, nothing tells."""
    texts = []
    for each in (one, other):
        words = each.text.split()
        texts.append(words if each.complete else words[:-1])        # cut within its last word, perhaps
    same = different = 0
    for step, start, end, other_start, other_end in difflib.SequenceMatcher(None, *texts, autojunk=False).get_opcodes():
        if step == "equal":
            same += end - start
            continue
        parts = texts[0][start:end], texts[1][other_start:other_end]
        if any(LOST in word for part in parts for word in part):
            continue
        lengths = [len(part) for part in parts]
        for index, (each, until) in enumerate(((one, end), (other, other_end))):
            if not each.complete and until == len(texts[index]):
                lengths[1 - index] = min(lengths)       # the other goes on where this one was cut
        different += max(lengths)
    return different > max(DIFFERENT_WORDS, DIFFERENT_SHARE * (same + different))


def better(one: Message, other: Message) -> bool:
    """Whether ``one`` is as good a copy of a message as ``other``, or
    better: the characters that it misses, those after it was cut short
    counted by the other's length, are no more."""
    def missing(copy: Message, beside: Message) -> tuple[int, bool]:
        after = 0 if copy.complete else max(len(beside.text) - len(copy.text), 0)
        return copy.lost + after, not copy.complete
    return missing(one, other) <= missing(other, one)


def _ordinal(count: int) -> str:
    ending = "th" if count % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(count % 10, "th")
    return f"{count}{ending}"


def _identity(message: Message) -> str:
    """A message's identity, which came whole: "SA45"."""
    return f"{message.station}{message.subject}{message.number:02d}"


def _received(message: Message) -> str:
    """How a reception came: "whole", "4 characters lost, cut short"."""
    lost = f"{message.lost} character{'' if message.lost == 1 else 's'} lost" if message.lost else ""
    return ", ".join(filter(None, (lost, "" if message.complete else "cut short"))) or "whole"


def journal_line(frequency_hz: int, message: Message, receptions: int, station: Station | None) -> str:
    """A reception's line of the saved journal, after its time: ``518 kHz,
    SA45, Port Alder (probable), Navigational warning, 2nd reception, 4
    characters lost: text``, or, its identity not whole, ``518 kHz, identity
    not received whole (*A8*), whole: text``."""
    if message.station is None or message.subject is None or message.number is None:
        heard = f" ({message.heard})" if message.heard else ""
        said = [f"identity not received whole{heard}"]
    else:
        said = [_identity(message), *([] if station is None else [f"{station.name} (probable)"]),
                kind_of(message.subject)[1], f"{_ordinal(receptions)} reception"]
    return f"{', '.join([f'{khz_text(frequency_hz)} kHz', *said, _received(message)])}: {message.text}"


def json_line(received_s: float, frequency_hz: int, message: Message, receptions: int, station: Station | None) -> str:
    """A reception's line of the JSON output: its ``time`` in UTC, ISO 8601
    to the millisecond, ``frequency_hz``, its ``identity``, with the
    station's ``letter``, the ``type``'s, its ``kind`` and the ``number``, or
    null and what was ``heard`` of it, the ``probable_station``'s name and
    country where one is known, its ``reception``, counted from 1, the
    characters ``lost``, whether it is ``complete``, and its ``text``, a
    character lost as ``*``."""
    utc = datetime.fromtimestamp(received_s, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    told: dict[str, Any] = {"time": utc, "frequency_hz": frequency_hz}
    if message.station is None or message.subject is None or message.number is None:
        told.update(identity=None, heard=message.heard)
    else:
        told.update(identity=_identity(message), letter=message.station, type=message.subject,
                    kind=kind_of(message.subject)[1], number=message.number)
        if station is not None:
            told["probable_station"] = {"name": station.name, "country": station.country}
        told["reception"] = receptions
    return json.dumps({**told, "lost": message.lost, "complete": message.complete, "text": message.text})


def json_lines(frames: Sequence[str]) -> bytes:
    """The JSON output's bytes of a block's receptions: a line each."""
    return "".join(f"{frame}\n" for frame in frames).encode()


class _Listening:
    """A channel's receiver and reader, and how their samples stand
    against the clock."""

    def __init__(self) -> None:
        self._receiver, self._reader = Receiver(), Reader()
        self._count = 0                 # the samples given, silence included
        self.end_s = 0.0                # when the latest of them was read, as ``time.time()``
        self.recorded = False

    def take(self, block: Block) -> list[tuple[float, Message]]:
        """The messages that ``block``'s samples end, after what was lost
        before them, each with when it ended."""
        begun_s = block.time_s - len(block.samples) / RATE_HZ
        lost_s = block.lost_s
        if block.recorded and self._count and abs(begun_s - self.end_s) > HOLE_S:   # its times alone tell its holes
            lost_s = begun_s - self.end_s if begun_s > self.end_s else SILENCE_S
        ended = self._silence(lost_s) if self._count and lost_s > 0 else []
        self.recorded = block.recorded
        return ended + self._give(block.samples, block.time_s)

    def end(self) -> list[tuple[float, Message]]:
        """The message being received ended, nothing more coming."""
        return self._silence(SILENCE_S)

    def _silence(self, lost_s: float) -> list[tuple[float, Message]]:
        count = round(min(lost_s, SILENCE_S) * RATE_HZ)
        return self._give(np.zeros(count, np.complex64), self.end_s + count / RATE_HZ)

    def _give(self, samples: np.ndarray, end_s: float) -> list[tuple[float, Message]]:
        self._count += len(samples)
        self.end_s = end_s
        begun_s = end_s - self._count / RATE_HZ
        return [(begun_s + _ended_s(each), each) for each in self._reader.process(self._receiver.process(samples))]


def _ended_s(message: Message) -> float:
    """When the last character that came of a message ended, on its
    receiver's time."""
    return SIGNAL_S + max((time_s for time_s, character in message.characters if character != LOST),
                          default=message.time_s)


@dataclass
class _Kept:
    """A message kept: its frequency, its best copy, its receptions, when
    the latest ended, and its probable station."""

    frequency_hz: int
    copy: Message
    received_s: float
    receptions: int = 1
    station: Station | None = field(default=None)


class NavtexDecoder:
    """The plugin's decoder (module docstring), on blocks of its channels
    in turn."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        if abs(rate_hz / RATE_HZ - 1) > RATE_TOLERANCE:
            raise ValueError(f"its channels come at {rate_hz:g} Hz rather than {RATE_HZ:g} Hz")
        self._listening: dict[int, _Listening] = {}     # by frequency
        self._kept: dict[str, _Kept] = {}               # by the entity's key
        self._antenna: tuple[float, float] | None = None

    def carry(self, previous: NavtexDecoder) -> None:
        """Go on from ``previous``, which new settings replaced while the
        plugin runs, with its messages, those under way included."""
        self._listening, self._kept, self._antenna = previous._listening, previous._kept, previous._antenna

    def process(self, block: Block) -> Output | None:
        assert block.channel is not None
        frequency_hz = round(block.channel.frequency_hz)
        output = Output()
        self._note(block.context, output)
        self._end_rested(block.time_s, output, but=frequency_hz)
        for received_s, message in self._listening.setdefault(frequency_hz, _Listening()).take(block):
            self._read(frequency_hz, received_s, message, output)
        return self._given(block.time_s, output)

    def idle(self, time_s: float, context: Any) -> Output | None:
        """No block comes any more: what was being received ends, and the
        messages leave in their time."""
        output = Output()
        self._note(context, output)
        self._end_rested(time_s, output)
        return self._given(time_s, output)

    def finish(self) -> Output | None:
        """What a recording, read whole, was still sending; a receiver's
        channels go on (``carry``)."""
        output = Output()
        for frequency_hz, listening in list(self._listening.items()):
            if listening.recorded:
                self._end(frequency_hz, output)
        return output if output.messages else None

    def _given(self, time_s: float, output: Output) -> Output | None:
        """``output``, with the messages that leave, or None for nothing."""
        latest = sorted(self._kept, key=lambda key: self._kept[key].received_s)
        excess = len(latest) - KEPT_MAX
        for place, key in enumerate(latest):
            if place < excess or time_s - self._kept[key].received_s >= KEPT_S:
                del self._kept[key]
                output.gone.append(key)
        return output if output.entities or output.messages or output.gone else None

    def _end_rested(self, time_s: float, output: Output, but: int | None = None) -> None:
        """End the channels without samples for ``SILENCE_S``: unticked,
        out of the span, or the receiver silent."""
        for frequency_hz, listening in list(self._listening.items()):
            if frequency_hz != but and time_s - listening.end_s > SILENCE_S:
                self._end(frequency_hz, output)

    def _end(self, frequency_hz: int, output: Output) -> None:
        for received_s, message in self._listening.pop(frequency_hz).end():
            self._read(frequency_hz, received_s, message, output)

    def _note(self, context: Any, output: Output) -> None:
        """Take the antenna's position, and place the messages' stations
        again once it changes."""
        antenna = context.position if isinstance(context, Sky) else None
        if antenna == self._antenna:
            return
        self._antenna = antenna
        for key, kept in self._kept.items():
            station = self._station(kept.frequency_hz, kept.copy)
            if station != kept.station:
                kept.station = station
                self._tell(key, output)

    def _station(self, frequency_hz: int, message: Message) -> Station | None:
        assert message.station is not None
        return probable_station(frequency_hz, message.station, self._antenna)

    def _read(self, frequency_hz: int, received_s: float, message: Message, output: Output) -> None:
        """A message received: its entity and its journal's line."""
        if message.station is None or message.subject is None or message.number is None:
            if message.text or message.heard:
                heard = f": {message.heard}" if message.heard else ""
                output.messages.append({"says": f"Identity not received whole{heard}, kept here alone",
                                        "frequency_hz": frequency_hz, "frame": message.text})
                self._save(frequency_hz, received_s, message, output)
            return
        identity = _identity(message)
        first = f"{khz_text(frequency_hz)} {identity}"
        alike = sorted((key for key in self._kept if key == first or key.startswith(f"{first} ")),
                       key=lambda key: self._kept[key].received_s, reverse=True)
        key = next((key for key in alike if not plainly_differs(message, self._kept[key].copy)), None)
        if key is None:
            # Another message under the same number: a key that no message kept has.
            numbers = [int(key.rpartition(" ")[2]) if key != first else 1 for key in alike]
            key = f"{first} {max(numbers) + 1}" if alike else first
            self._kept[key] = _Kept(frequency_hz, message, received_s, station=self._station(frequency_hz, message))
        else:
            kept = self._kept[key]
            kept.receptions += 1
            kept.received_s = received_s
            if better(message, kept.copy):
                kept.copy = message
        self._tell(key, output)
        kept = self._kept[key]
        output.messages.append({
            "says": f"{kind_of(message.subject)[1]}, {_ordinal(kept.receptions)} reception, {_received(message)}",
            "frequency_hz": frequency_hz, "identity": identity, "letter": message.station,
            NAME_KEY_FIELD: name_key(frequency_hz, message.station),
            **({} if kept.station is None else {"station": kept.station.name})})
        self._save(frequency_hz, received_s, message, output, kept)

    @staticmethod
    def _save(frequency_hz: int, received_s: float, message: Message, output: Output,
              kept: _Kept | None = None) -> None:
        """A reception, as it came rather than the best copy, for the saved
        journal and the JSON output."""
        receptions, station = (1, None) if kept is None else (kept.receptions, kept.station)
        output.journal.append((received_s, journal_line(frequency_hz, message, receptions, station)))
        output.frames.append(json_line(received_s, frequency_hz, message, receptions, station))

    def _tell(self, key: str, output: Output) -> None:
        """A message kept, as its entity."""
        kept = self._kept[key]
        copy, station = kept.copy, kept.station
        assert copy.station is not None and copy.subject is not None and copy.number is not None
        family, kind = kind_of(copy.subject)
        output.entities[key] = {
            "family": family, "identity": _identity(copy), "letter": copy.station,
            "kind": kind, "number": f"{copy.number:02d}", "frequency_hz": kept.frequency_hz, "lost": copy.lost,
            "complete": copy.complete, "receptions": kept.receptions, "received_s": round(kept.received_s, 1),
            "text": copy.text, NAME_KEY_FIELD: name_key(kept.frequency_hz, copy.station)}
        if station is None:
            output.cleared[key] = ["station", "latitude", "longitude"]
        else:
            output.entities[key].update({"station": station.name, "latitude": station.latitude,
                                         "longitude": station.longitude})
            output.cleared.pop(key, None)


def kind_of(subject: str) -> tuple[str, str]:
    """A type's group and name, those that the manual leaves unused said
    by their letter."""
    return KINDS.get(subject, (OTHER, f"Type {subject}"))


def name_key(frequency_hz: int, letter: str) -> str:
    """What keys the name that the user gives a station: "518 kHz R"."""
    return f"{khz_text(frequency_hz)} kHz {letter}"


PLUGIN = Plugin(
    id=ID, name=NAME, family="open", input="channels",
    rates=(RATE_HZ * (1 - RATE_TOLERANCE), RATE_HZ * (1 + RATE_TOLERANCE)),
    make=NavtexDecoder, settings=SETTINGS, views=("map", "table", "journal"), channels=_channels,
    reserve_planned=_reservation,
    # The decoder says when a message leaves, KEPT_S after its latest reception: this only follows it.
    entity_s=KEPT_S + 3600.0, entity_names=("message", "messages"), groups=GROUPS, names=True, map_once_placed=True,
    journal=NAME, outputs=(LocalOutput("json", "JSON", JSON_PORT, json_lines),),
    notes=((FREQUENCIES, NOT_FOR_NAVIGATION),), no_channels=NO_CHANNELS,
    # A press on "Decode NAVTEX" decodes the entry it was on, whatever the boxes said.
    suggested={"": {setting.key: True for _, setting in BOXES}})
