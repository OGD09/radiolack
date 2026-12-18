"""Pagers, the seventh plugin (docs/design/plugins.md, Pagers, the seventh
plugin, pull requests 3 to 8, and FLEX in Pagers): the pages that paging
networks send to pagers, POCSAG's (``pocsag``), at 512, 1200 and 2400
bauds at once, and FLEX's (``flex``), at 1600 and 3200 symbols a second
in two or four levels, all of them searched at once, in either polarity,
on a channel of the span 20 kHz wide at 38.4 kS/s, as
Listen chooses: "The VFO", its default, the channel at the VFO's
frequency wherever it moves, whatever the VFO's mode (``_vfo_channel``,
the core's "vfo" input), or "Its channel", at its Frequency, which the
band plan gives until the user types one; or the receiver reserved, from
Start… or ``--decode pagers``, centred ``RESERVED_OFFSET_HZ`` above that
channel at its lowest rate of 1 MS/s or above (``_reservation``), the
channel then filtered from it alike, Listen set to "Its channel" while
it holds the receiver (host.py).

The first plugin of private correspondence (docs/design/plugins.md,
Private correspondence, Pagers' privacy): never suggested nor started by
itself, its results kept in memory and sent to Radiolack's own clients
alone, never in the log or a problem report; its settings repeat the line
on the law under their heading (``LAW``, ``PRIVATE``), as Decode does
under the family's.

Each page that passes its checks is read whole: a tone-only page, an
address without a message, or its message's words read as Read messages
as says (``reading``): Numeric or Alphanumeric imposes one; Automatic,
its default, keeps the reading whose characters make text, the function
bits breaking a tie, function 0 numeric and the others alphanumeric, as
networks use them most. An alphanumeric message's control characters are
written by their names between angle brackets, ``<LF>``, so that a page
stays one line (``shown``). Only these addresses (``address_ranges``)
keeps the pages of the addresses that it lists, a range written with a
hyphen, every address while empty: the others are dropped where they are
decoded, never shown, kept, saved nor served.

A page gives a message, its time, address, protocol and rate, "POCSAG
1200" (``protocol``, FLEX's pull request 4), function, type and content
in its ``says`` and its fields, and its address's entity, keyed
by the address (RIC), with its latest page and its count of pages,
counted on through new settings until the plugin stops (``carry``), gone
after an hour without one (``ADDRESS_S``), named by the user by its
address (``NAME_KEY_FIELD``). A FLEX message, which ``flex`` returns
whole, its fragments put back together, gives a message likewise, its
capcodes, its protocol and mode, "FLEX 3200/4", its type, read from its vector, and its
content (``flex_reading``), without a function, and an entity for each
of its capcodes, a group's message one for each, keyed and named apart
from POCSAG's addresses (``flex_key``); Only these addresses keeps its
capcodes that it lists, and drops it when it keeps none. Its tab shows
Messages | Addresses, the messages first (the core's ``journal_name``).

Its saved journal holds multimon-ng's lines (``multimon_line``, and
``flex_multimon_lines`` since FLEX's pull request 5), each led by the
common head, as pager programs such as PagerMon and BOSWatch
read them once the head is cut; its local outputs give the same lines
without the head, multimon-ng's, on port 8437 (``MULTIMON_PORT``), and a
JSON object per page or FLEX message (``json_line``, ``flex_json_line``),
on port 8436 (``JSON_PORT``), beside the ISM
sensors' 8434 and AIS's 8435 (pull request 7). Neither holds a name that
the user gave an address, nor a page that Only these addresses drops.

Its transmit function, Send a page (``pagersend``), is declared and
shown greyed: Radiolack does not transmit (pull request 8).

The plugin logs nothing: neither an address nor a content.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any

import numpy as np

from . import flex, pagersend, pocsag
from .core import (NAME_KEY_FIELD, Block, ChannelInput, LocalOutput, Output, Plugin, Reservation, Setting,
                   TransmitFunction, Value)

HIGHEST_HZ = 10_500_000_000     # the band plan's end
ADDRESS_S = 3600.0              # an address leaves after an hour without a page
MULTIMON_PORT = 8437            # the multimon-ng output's
JSON_PORT = 8436                # the JSON output's, beside the ISM sensors' 8434 and AIS's 8435
HIGHEST_ADDRESS = (1 << 21) - 1     # 21 bits
RATE_TOLERANCE = 1e-6           # the channel's rate, as the core computes it, this close to 38.4 kS/s
# The rates of a receiver reserved for the pagers, the lowest it takes first: an RTL-SDR's 1.024 MS/s, then those
# that other receivers start at; and how far above the channel it is centred, so that the channel, its image and
# the DC lie apart, as AIS's (docs/design/plugins.md, What AIS is).
RESERVED_RATES_HZ = (1_024_000.0, 1_200_000.0, 1_400_000.0, 1_800_000.0, 2_000_000.0, 2_048_000.0, 2_400_000.0)
RESERVED_OFFSET_HZ = 256_000.0
AUTOMATIC, NUMERIC, ALPHANUMERIC = "automatic", "numeric", "alphanumeric"
TONE_ONLY = "tone only"
BINARY = "binary"
PRIVATE = "Private correspondence"      # the settings' heading, as Decode's for the family
LAW = "Intercepting, using or disclosing private correspondence is an offence in many countries."
# International Alphabet No. 5's control characters, by code, and DEL.
CONTROL_NAMES = {**dict(enumerate((
    "NUL", "SOH", "STX", "ETX", "EOT", "ENQ", "ACK", "BEL", "BS", "HT", "LF", "VT", "FF", "CR", "SO", "SI",
    "DLE", "DC1", "DC2", "DC3", "DC4", "NAK", "SYN", "ETB", "CAN", "EM", "SUB", "ESC", "FS", "GS", "RS", "US"))),
    0x7F: "DEL"}
TEXT = frozenset(map(chr, range(0x20, 0x7F))) | {"\n", "\r"}     # what an alphanumeric message that reads holds
NUMBERS = frozenset("0123456789 -U")    # what a numeric one holds, U first alone; Table 3's brackets seldom


def address_ranges(text: str) -> tuple[tuple[int, int], ...]:
    """The addresses that Only these addresses keeps, as ranges from the
    lowest to the highest, none for every address: addresses from 0 to
    2,097,151 separated by commas, a range written with a hyphen. Raises
    ValueError, saying why, for anything else."""
    ranges = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        low, hyphen, high = (each.strip() for each in part.partition("-"))
        if not hyphen:
            high = low
        if not all(each.isascii() and each.isdigit() and int(each) <= HIGHEST_ADDRESS for each in (low, high)):
            raise ValueError(f"Only these addresses: {part[:24]!r} is not an address from 0 to {HIGHEST_ADDRESS}, "
                             "nor two joined by a hyphen")
        if int(low) > int(high):
            raise ValueError(f"Only these addresses: {int(low)}-{int(high)} runs backwards")
        ranges.append((int(low), int(high)))
    return tuple(ranges)


def addresses_text(text: str) -> str:
    """Only these addresses as the setting keeps it: its addresses and
    ranges, a comma and a space between them, empty for every address.
    Raises ValueError, saying why, as ``address_ranges`` does."""
    return ", ".join(str(low) if low == high else f"{low}-{high}" for low, high in address_ranges(text))


def shown(text: str) -> str:
    """An alphanumeric message's characters, each control character by
    its name between angle brackets."""
    return "".join(f"<{CONTROL_NAMES[ord(character)]}>" if ord(character) in CONTROL_NAMES else character
                   for character in text)


def reading(page: pocsag.Page, read_as: str) -> tuple[str, str]:
    """A page's type and content: tone only without words; else numeric or
    alphanumeric, as ``read_as`` imposes, or, Automatic, the reading whose
    characters make text, the function bits breaking a tie, function 0
    numeric and the others alphanumeric."""
    if page.tone_only:
        return TONE_ONLY, ""
    if read_as == AUTOMATIC:
        alphanumeric = pocsag.alphanumeric(page.words)
        numeric = pocsag.numeric(page.words)
        reads_alphanumeric = bool(alphanumeric) and set(alphanumeric) <= TEXT
        reads_numeric = bool(numeric) and set(numeric) <= NUMBERS and "U" not in numeric[1:]
        if reads_alphanumeric != reads_numeric:
            read_as = ALPHANUMERIC if reads_alphanumeric else NUMERIC
        else:
            read_as = NUMERIC if page.function == 0 else ALPHANUMERIC
    if read_as == NUMERIC:
        return NUMERIC, pocsag.numeric(page.words)
    return ALPHANUMERIC, shown(pocsag.alphanumeric(page.words))


def says(address: str, page: pocsag.Page, kind: str, content: str) -> str:
    """A message's line: the address, the protocol and rate, the function,
    the type and the content."""
    head = f"{address}, {protocol(page)}, function {page.function}"
    if kind == TONE_ONLY:
        return f"{head}: tone only"
    return f"{head}, {kind}: {content}" if content else f"{head}, {kind}, empty"


def protocol(heard: pocsag.Page | flex.Message) -> str:
    """The protocol field: a page's protocol and rate, "POCSAG 1200", or a
    FLEX message's protocol and mode, "FLEX 3200/4"."""
    return f"FLEX {heard.mode}" if isinstance(heard, flex.Message) else f"POCSAG {heard.baud}"


def flex_key(capcode: int) -> str:
    """A FLEX capcode's entity key and name key, apart from POCSAG's
    addresses, which a capcode's number may share."""
    return f"FLEX {capcode}"


def flex_reading(message: flex.Message) -> tuple[str, str]:
    """A FLEX message's type and content, as its vector names them: a
    short message's three digits as numeric, a tone alone as tone only, a
    binary message's words in hexadecimal, an alphanumeric message's
    control characters by their names."""
    if message.kind == "tone":
        return (NUMERIC, message.text) if message.text else (TONE_ONLY, "")
    if message.kind == "alphanumeric":
        return ALPHANUMERIC, shown(message.text)
    return (BINARY if message.kind == "binary" else NUMERIC), message.text


def flex_says(capcodes: str, message: flex.Message, kind: str, content: str) -> str:
    """A FLEX message's line: its capcodes, its mode, its type and its
    content."""
    head = f"{capcodes}, {protocol(message)}"
    if kind == TONE_ONLY:
        return f"{head}: tone only"
    return f"{head}, {kind}: {content}" if content else f"{head}, {kind}, empty"


def multimon_line(page: pocsag.Page, kind: str, content: str) -> str:
    """A page as multimon-ng's POCSAG decoder prints it (its ``pocsag.c``):
    ``POCSAG1200: Address: 1000003  Function: 3  Alpha:   TEST PAGE``, the
    address right-aligned on seven characters, ``Numeric:`` for a
    numeric message, and a single space after the function for a
    tone-only page; control characters by their names, as ``shown``
    writes them, as multimon-ng does."""
    head = f"POCSAG{page.baud}: Address: {page.address:7d}  Function: {page.function}"
    if kind == TONE_ONLY:
        return f"{head} "
    if kind == NUMERIC:
        return f"{head}  Numeric: {content}"
    return f"{head}  Alpha:   {content}"


def json_line(page: pocsag.Page, kind: str, content: str, time_s: float) -> str:
    """A page's line of the JSON output: one JSON object, its ``time``
    first, in UTC, ISO 8601 to the millisecond, then ``protocol``,
    ``rate`` in bauds, ``address``, ``function``, ``type`` and
    ``message``; never a name that the user gave the address."""
    return json.dumps({"time": _utc(time_s), "protocol": "POCSAG", "rate": page.baud, "address": page.address,
                       "function": page.function, "type": kind, "message": content})


def flex_multimon_lines(message: flex.Message, kind: str, content: str, time_s: float) -> list[str]:
    """A FLEX message as multimon-ng's FLEX decoder prints it by default
    (its ``demod_flex.c``, at the commit that ``flex`` names), its time in
    UTC to the second: an alphanumeric message on one line,
    ``FLEX|2026-12-18 10:30:00|1600/2/K/A|00.005|001200001|ALN|TEXT``, a
    group's capcodes one after another, separated by spaces; a numeric,
    short, tone or binary message in the older form that multimon-ng keeps
    for them, ``FLEX: 2026-12-18 10:30:00 1600/2/A 00.005 [001200002] NUM
    0123``, ``TON`` for a short message or a tone, ``UNK`` for a binary
    message's words, a line per capcode, a single space after the word
    for a tone alone, as multimon-ng writes it. The message comes whole: its
    fragment flag is always ``K``, complete, and a group's line names its
    capcodes alone, without the temporary address that multimon-ng prints
    first; control characters by their names, as ``shown`` writes them."""
    stamp = datetime.fromtimestamp(time_s, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    frame = f"{message.cycle:02d}.{message.frame:03d}"
    if kind == ALPHANUMERIC:
        capcodes = " ".join(f"{capcode:09d}" for capcode in message.capcodes)
        return [f"FLEX|{stamp}|{message.mode}/K/{message.phase}|{frame}|{capcodes}|ALN|{content}"]
    word = "NUM" if message.kind == "numeric" else "UNK" if kind == BINARY else "TON"
    return [f"FLEX: {stamp} {message.mode}/{message.phase} {frame} [{capcode:09d}] {word} {content}"
            for capcode in message.capcodes]


def flex_json_line(message: flex.Message, kind: str, content: str, time_s: float) -> str:
    """A FLEX message's line of the JSON output: ``time`` first, as
    POCSAG's, then ``protocol``, ``mode``, multimon-ng's "3200/4",
    ``phase``, ``cycle``, ``frame``, ``capcodes``, several for a group's
    message, ``type`` and ``message``; never a name that the user gave a
    capcode."""
    return json.dumps({"time": _utc(time_s), "protocol": "FLEX", "mode": message.mode, "phase": message.phase,
                       "cycle": message.cycle, "frame": message.frame, "capcodes": list(message.capcodes),
                       "type": kind, "message": content})


def _utc(time_s: float) -> str:
    """``time_s`` (Unix time) in UTC, ISO 8601 to the millisecond."""
    return datetime.fromtimestamp(time_s, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class Heard:
    """A page or a FLEX message as the local outputs take it
    (``Output.frames``): its multimon-ng lines, one or more joined by line
    feeds, and its JSON line."""

    line: str
    json: str


def multimon_lines(frames: Sequence[Heard]) -> bytes:
    """The multimon-ng output's bytes of a block's pages: a line each."""
    return "".join(f"{frame.line}\n" for frame in frames).encode()


def json_lines(frames: Sequence[Heard]) -> bytes:
    """The JSON output's bytes of a block's pages: a line each."""
    return "".join(f"{frame.json}\n" for frame in frames).encode()


class PagersDecoder:
    """The plugin's decoder (module docstring): POCSAG's and FLEX's
    receivers on the channel's samples, each address's pages counted
    while it stays."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        if abs(rate_hz / pocsag.CHANNEL_RATE_HZ - 1) > RATE_TOLERANCE:
            raise ValueError(f"its channel comes at {rate_hz:g} Hz rather than {pocsag.CHANNEL_RATE_HZ:g} Hz")
        self._receiver = pocsag.Receiver(pocsag.CHANNEL_RATE_HZ)
        self._flex = flex.Receiver(pocsag.CHANNEL_RATE_HZ)
        self._rate_hz = rate_hz
        self._read_s = 0.0      # the samples that the receiver took before the block, in seconds
        self._read_as = str(settings.get(READ_AS.key, READ_AS.default))
        self._only = address_ranges(str(settings.get(ONLY.key, ONLY.default)))
        self._heard: dict[str, tuple[int, float]] = {}     # each address's pages and its latest's time

    def carry(self, previous: PagersDecoder) -> None:
        """Count on from ``previous``, the decoder that new settings or a
        new rate replaced while the plugin runs (the core's ``Decoder``):
        the counts restart only with the plugin."""
        self._heard = dict(previous._heard)

    def process(self, block: Block) -> Output | None:
        before_s = self._read_s
        self._read_s += len(block.samples) / self._rate_hz
        samples = np.asarray(block.samples, np.complex64)
        pages = [page for page in self._receiver.process(samples) if self._kept(page.address)]
        messages = []
        for message in self._flex.process(samples):
            capcodes = tuple(capcode for capcode in message.capcodes if self._kept(capcode))
            if capcodes:
                messages.append(replace(message, capcodes=capcodes))
        if not pages and not messages:
            return None
        # The counts of the addresses that the results let go, after their time without a page.
        self._heard = {key: kept for key, kept in self._heard.items() if kept[1] > block.time_s - ADDRESS_S}
        output = Output()
        heard: list[tuple[float, pocsag.Page | flex.Message]] = [(page.time_s, page) for page in pages]
        heard += [(message.time_s, message) for message in messages]
        for read_s, each in sorted(heard, key=lambda pair: pair[0]):
            time_s = block.time_s + read_s - before_s
            if isinstance(each, flex.Message):
                self._flex_message(output, each, time_s)
                continue
            address = str(each.address)
            kind, content = reading(each, self._read_as)
            fields: dict[str, Any] = {"address": address, "protocol": protocol(each), "function": each.function,
                                      "type": kind, "message": content}
            output.messages.append({"says": says(address, each, kind, content), **fields})
            line = multimon_line(each, kind, content)
            output.journal.append((time_s, line))
            output.frames.append(Heard(line, json_line(each, kind, content, time_s)))
            # Named by its address, which the user's name follows (pull request 6).
            self._count(output, address, fields, time_s)
        return output

    def _flex_message(self, output: Output, message: flex.Message, time_s: float) -> None:
        """A FLEX message's message, its journal lines and frame, and an
        entity for each of its capcodes."""
        kind, content = flex_reading(message)
        capcodes = ", ".join(map(str, message.capcodes))
        fields: dict[str, Any] = {"address": capcodes, "protocol": protocol(message), "type": kind,
                                  "message": content}
        output.messages.append({"says": flex_says(capcodes, message, kind, content), **fields})
        lines = flex_multimon_lines(message, kind, content, time_s)
        output.journal.extend((time_s, line) for line in lines)
        output.frames.append(Heard("\n".join(lines), flex_json_line(message, kind, content, time_s)))
        for capcode in message.capcodes:
            self._count(output, flex_key(capcode), {**fields, "address": str(capcode)}, time_s)

    def _count(self, output: Output, key: str, fields: dict[str, Any], time_s: float) -> None:
        """An address's entity, keyed and named by ``key``, its pages
        counted."""
        count = self._heard.get(key, (0, time_s))[0] + 1
        self._heard[key] = (count, time_s)
        output.entities.setdefault(key, {}).update({**fields, "pages": count, NAME_KEY_FIELD: key})

    def _kept(self, address: int) -> bool:
        """Whether Only these addresses keeps a page to ``address``."""
        return not self._only or any(low <= address <= high for low, high in self._only)


def _vfo_channel(settings: Mapping[str, Value]) -> ChannelInput:
    """The VFO's channel, Listen's "The VFO": the channel's width and rate,
    centred on the VFO wherever it moves."""
    return ChannelInput(0.0, pocsag.CHANNEL_WIDTH_HZ, pocsag.CHANNEL_RATE_HZ)


def _channel(settings: Mapping[str, Value]) -> ChannelInput | None:
    """Its channel, Listen's "Its channel", at its Frequency; None while
    none is set."""
    frequency_hz = float(settings.get(FREQUENCY.key, 0))
    if frequency_hz <= 0:
        return None
    return ChannelInput(frequency_hz, pocsag.CHANNEL_WIDTH_HZ, pocsag.CHANNEL_RATE_HZ)


def _reservation(settings: Mapping[str, Value]) -> Reservation:
    """Where the receiver reserved for the pagers tunes: centred
    ``RESERVED_OFFSET_HZ`` above the channel's Frequency, at the lowest of
    ``RESERVED_RATES_HZ`` that it takes, its analogue bandwidth reaching
    the channel's far edge on either side."""
    channel = _channel(settings)
    if channel is None:
        raise ValueError("Pagers cannot reserve the receiver: its Frequency is not set")
    return Reservation(channel.frequency_hz + RESERVED_OFFSET_HZ, RESERVED_RATES_HZ,
                       2 * (RESERVED_OFFSET_HZ + channel.width_hz / 2))


LISTEN = Setting("listen", "Listen", "choice", "vfo", options=(("vfo", "The VFO"), ("channel", "Its channel")))
FREQUENCY = Setting("frequency_hz", "Frequency", "number", 0, low=0, high=HIGHEST_HZ, integer=True, planned=True)
READ_AS = Setting("read_as", "Read messages as", "choice", AUTOMATIC,
                  options=((AUTOMATIC, "Automatic"), (NUMERIC, "Numeric"), (ALPHANUMERIC, "Alphanumeric")))
ONLY = Setting("only", "Only these addresses", "text", "", group=PRIVATE, check=addresses_text,
               hint="Every address")

PLUGIN = Plugin(
    id="pagers", name="Pagers", family="private", input="vfo", input_setting=LISTEN.key,
    rates=(pocsag.CHANNEL_RATE_HZ * (1 - RATE_TOLERANCE), pocsag.CHANNEL_RATE_HZ * (1 + RATE_TOLERANCE)),
    make=PagersDecoder, settings=(LISTEN, FREQUENCY, READ_AS, ONLY), channel=_channel, vfo_channel=_vfo_channel,
    reserve=_reservation, entity_s=ADDRESS_S, entity_names=("address", "addresses"), notes=((PRIVATE, LAW),),
    views=("journal", "table"), journal_name="Messages", names=True, journal="multimon-ng",
    outputs=(LocalOutput("multimonng", "multimon-ng", MULTIMON_PORT, multimon_lines),
             LocalOutput("json", "JSON", JSON_PORT, json_lines)),
    transmit=(TransmitFunction(pagersend.ID, "Send a page", "A page to a pager on the amateur paging frequency, "
                               "with your call sign in an identification page",
                               settings=(("Address", "None"), ("Function", str(pagersend.SETTINGS.function)),
                                         ("Message", "Numeric, empty"),
                                         ("Rate", f"{pagersend.SETTINGS.baud} bauds"),
                                         ("Frequency", "The band plan's amateur paging frequency"))),))
