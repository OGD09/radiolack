"""The plugins' core (docs/design/plugins.md, Design): what a plugin
declares, how one runs beside its radio, and the results it gives.

A plugin is a declaration, ``Plugin``: its id and name, its family (open
or private correspondence), its input, the rates its decoder takes, its
settings with their limits, each under a group's heading where it has
one, the views that show its results, with the groups that its table
shows its entities in and whether the user may name them, and how to make
its decoder. A decoder receives blocks and returns results; it never
touches the radio, the source, the files or the network. It is made again
for new settings, but the one that saves the images, which the host
alone reads, and for a new rate; dropped while its plugin runs, it gives
what it still holds through its ``finish``, if it has one (``Decoder``).

Six inputs so far, one per plugin, or one among several that a choice
among its settings names (``Plugin.input_setting``), as APRS's Listen:

- "audio": the VFO's audio, 16-bit samples given as floats from -1 to 1,
  at the audio rate, 12 kHz or 32 kHz in WFM, with the VFO's mode; a
  plugin that names the modes it decodes waits in any other; one that may
  take a channel too, and reserves its receiver for it, takes its channel
  while it holds it, as one of the VFO's channel does;
- "channel": a channel of the span, which a ``dsp.FftFilter`` shifts and
  resamples from the receiver's samples without moving the receiver or the
  VFO; the plugin names its frequency, width and rate from its settings,
  and waits while the channel lies outside the span, or while its
  settings name no frequency; such a plugin may also reserve the receiver,
  tuning it where its channel lies (``Reservation``), as the ISM sensors
  do, then decodes that channel from it as before;
- "channels": several channels of the span at once, each filtered as a
  "channel" plugin's is: the plugin names them from its settings and the
  band plan's known frequencies and unshown channels that name it, each
  frequency with its entry's name (``Plugin.channels``), as FT8 and
  WSPR's dial frequencies; those within the span are decoded, up to
  ``MAX_DECODED``, the first that the plugin names, as each costs
  a share of every block, though their filters share one transform of the
  receiver's samples (``dsp.FilterBank``), and one that costs more than
  another counts for more (``ChannelInput.cost``, ``first_decoded``); one
  block of each is taken in turn by
  one decoder, which tells them apart by ``Block.channel``, and the
  plugin waits while none lies within it. They come at one rate, for
  which the decoder is made, or, for a plugin that says so
  (``Plugin.several_rates``), each at its own, which its blocks give, the
  decoder then made for the receiver's rate. Such a plugin may reserve
  the receiver too, and decodes a recording's channels that its
  stretches hold; its channels are never recorded;
- "vfo": the VFO's channel, a channel of the span filtered as a
  "channel" plugin's is, at the VFO's frequency wherever it moves, the
  filter shifted rather than made again; the plugin names its width and
  rate from its settings (``Plugin.vfo_channel``), and the VFO's mode
  and filter change nothing, so that the user listens while it decodes,
  as the pagers' Listen's "The VFO". A plugin that reserves its receiver
  for its channel takes its channel while it holds it (host.py);
- "receiver": the receiver's samples as the radio reads them, at its rate.
  Such a plugin may take the receiver as it is, passive, or reserve it,
  when it declares where it tunes the receiver (``Reservation``); one that
  may reserve it waits, passive, while that frequency lies outside the
  span. A plugin whose reservation follows the clock (``Plugin.hops``,
  FT8 and WSPR's band hopping) is asked for it again each second while it
  holds the receiver, which moves in place when it changes (host.py);
- "none": no samples, for a plugin that computes rather than decodes, as
  the satellites' predictions: its decoder is called at the lowest of its
  rates, once a second at 1 Hz, with a block that holds no samples, the
  time it is called at, and the radio's context (``Block.context``). Such a
  plugin takes no other input.

A plugin that takes the receiver or a channel may decode an I/Q
recording in place of its radio's samples (``PluginRun``'s
``recording``; docs/design/plugins.md, Inputs): its run reads it in its
thread as fast as its decoder takes it, nothing dropped, each block with
the centre frequency of its stretch and its time, on which its entities
age (``PluginRun.now_s``); read whole, its decoder's ``finish`` gives
what it holds, and it stops, saying so (``RECORDING_ENDED``), its results
kept. A run that takes a channel hands it, while asked, to a writer
(``PluginRun.record_channel``), with the Doppler shift it followed.

A decoder that cannot work for want of something outside its input, such
as the satellites' plugin without the antenna's position, raises
``Waiting``, saying what it needs: the plugin waits, and says why, until a
block's results come again.

A decoder whose work outlasts its input, Meteor-M's, whose pass is decoded
once its satellite has set, the receiver often given back by then, has an
``idle`` (``Decoder``), called about once a second while no block reaches
it, whatever the reason; the plugin waits meanwhile as any other, and the
decoders without one are never called.

A channel follows a satellite's Doppler while the radio's Follow keeps the
VFO on one of that satellite's frequencies (docs/design/plugins.md, Follow):
the radio gives each run its ``shift``, which names, for the channel's
frequency, how far from it the signal arrives, 0 Hz for any other; the
channel's filter moves by it, block after block, without being made again.

``PluginRun`` runs one plugin in a thread of its own, fed through a queue
that holds a second of the blocks the radio hands it at most: the oldest
go when it falls behind, counted and logged at most once a minute
(``rtltcp.Losses``), so that a slow plugin never delays the radio. The
radio hands it the samples as its source returned them, a fresh array that
nobody changes, without copying them; the channel's filter runs in the
plugin's thread. An exception in the decoder stops that plugin alone, which
says why in its state and in the log. A plugin whose input does not fit,
a rate outside those its decoder takes, a channel outside the span or,
for a plugin that may reserve the receiver, its frequency outside the
span, waits, and says why.

Each block says how much of its input the decoder missed before it
(``Block.lost_s``; docs/design/plugins.md, Lost samples), whatever
lost it: the source, which tells the radio (``engine.Source.lost_s``),
the queue, a block that did not reach the decoder while it waited, or a
channel's filter made again. Each loss is told once, to every input that
missed it (``_Missed``), and never on a recording, whose holes show by its
blocks' times.

A setting may take its default from the band plan in use (``Setting.planned``):
the lowest frequency among the plan's entries whose decoder names the
plugin, until the user gives one; the radio's plugins (host.py) follow
the plan and save such a setting only once given.

The interface suggests a plugin where the band plan names it
(docs/design/plugins.md, The suggestion); a press there gives its planned
setting the entry's frequency, and the settings that the plugin declares
for the entry's type (``Plugin.suggested``), as APRS's 20 kHz channel on a
satellite's entry.

Its results (``Results``) are of three kinds so far: entities, kept by a key
with their latest fields, which leave after a time without news, or at
once when the decoder says they are gone, and whose fields leave when the
decoder clears them; messages, in time order,
the latest kept within a limit; and, for a plugin that gives images
(``Plugin.images``; docs/design/plugins.md, SSTV's images), its images:
what it shows as it decodes (``Live``), the image being received among
it, whose rows the results copy as they come, a few times a second to
the interfaces, ``LIVE_BYTES`` at most each time, so that a large image
joined late holds nothing up, and the images that ended, complete or not, each kept as
a PNG file's bytes, the latest ``Plugin.images`` of them, numbered from 1
in each run, which an interface asks for one by one and which the radio
saves into the recordings folder when asked, or as each ends while the
setting that ``Plugin.save_images`` names is on. An image may be seen
several ways (``Picture.views``), a Meteor-M pass's composite and its
channels, each view a PNG file of its own, which an interface asks for by
its name and which are saved together; the images kept weigh
``MAX_IMAGE_BYTES`` at most, the oldest leaving first. An image may carry
an overlay (``Picture.overlay``), a Meteor-M pass's coastlines and
borders: a grey mask of its size, a PNG file of its own that an
interface asks for as the view ``OVERLAY_VIEW`` and draws over every
view in a colour of its own, never saved alone; its first view is saved
with the overlay drawn over it in ``Picture.overlay_rgb`` when the
plugin gives one. An image placed on the Earth, a Meteor-M pass, carries
its mesh (``Picture.mesh``, ``Mesh``): the latitude and longitude of a
grid of its pixels, which an interface's map warps it by, sent with its
first view's file, or alone as the view ``MESH_VIEW``. An image larger
than ``THUMBNAIL_SIDE`` has a thumbnail (``THUMBNAIL_VIEW``), its first
view averaged down in the plugin's thread, for a gallery to show without
the file. An interface takes the files over HTTP, part by part
(``Results.image_part``, server.py), so that none delays its stream.
An image of a plugin that says how (``Plugin.adjust``), a weather chart,
may be shifted and straightened by hand, while it is received and once it
ended (``Results.adjust``): its fields then say by how much (``shift`` and
``slant_ppm``), for every interface to draw it so, its files staying as
received; it is saved so corrected.

A plugin that names its journal's format (``Plugin.journal``), APRS's
TNC2, may save its journal (docs/design/plugins.md, Saved journals): each
block's output gives the journal's lines apart (``Output.journal``), each
with its frame's time, however many come, ADS-B's hundreds a second
included; they are neither kept with the results nor sent to any client.
A plugin whose journal comes in parts (``Plugin.journal_parts``), FT8
and WSPR's a file per mode as WSJT-X writes them, names each line's
part, each part a file of its own, made at its first line.
While its run holds a ``JournalWriter`` (``PluginRun.save``), its thread
hands the writer a block's lines in one batch, and drops them otherwise;
a writer that cannot take more is let go, and the run's state changes,
so that the radio stops it.

A plugin may declare local outputs (``LocalOutput``; docs/design/plugins.md,
Local outputs): standard formats, such as ADS-B's Beast and AVR, that
programs on this computer read on a TCP port of 127.0.0.1. Each block's
output gives its frames apart (``Output.frames``), in the plugin's own
form, which are neither kept with the results nor sent to any client;
while its run has sinks for them (``PluginRun.publish``), its thread writes
them in each output's format that a client listens to, and hands the bytes
to that output's sink in one batch (plugins/outputs.py). What a client
sends goes to the connection that the output's ``connect`` made for it,
one per client, which discards it by default (``Discard``): the KISS
output's hands frames to transmit to ``transmit.request``, the one place
that refuses them while transmission is not enabled. A UDP output
(``UDP``), such as FT8 and WSPR's WSJT-X, sends datagrams to a port of
127.0.0.1 instead, where a program listens: its run hands it a block's
frames themselves, which its session (``DatagramSession``) writes and
sends on the radio's event loop, and that session reads what the program
sends back, WSJT-X's requests to transmit handed to ``transmit.request``
likewise.

A plugin may declare transmit functions (``TransmitFunction``;
docs/design/outputs-and-transmit.md, The interface), those of the design's
inventory that an amateur licence allows, such as APRS's position beacon:
the hello lists them and the interface shows each greyed in the plugin's
settings, off, as Radiolack does not transmit. A declaration is a name
and a line of text alone: it neither builds nor transmits anything.
"""

from __future__ import annotations

import collections
import heapq
import importlib
import json
import logging
import math
import re
import threading
import time
import traceback
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, NamedTuple, Protocol

import numpy as np

from .. import pngfile
from ..dsp import FftFilter, FilterBank, exact_ratio, lowpass, rate_ratio
from ..report import unreported
from ..rtltcp import Losses, finite_number

log = logging.getLogger(__name__)

INPUTS = ("audio", "channel", "channels", "receiver", "vfo", "none")
MAX_CHANNELS = 256      # the channels that a "channels" plugin names at most, across the band plan
MAX_DECODED = 6         # those within the span that it decodes at once, by their costs (``first_decoded``)
MAX_SHARED_DOWN = 4096  # the receiver's samples that their filters' outputs are whole in, to share a transform
MAX_EXACT_DOWN = 8192   # those that a channel's are whole in, for its exact rate: 4,375 from 7 MS/s to 38.4 kS/s
FAMILIES = ("open", "private")      # private correspondence is never suggested nor started by itself
VIEWS = ("table", "journal", "map", "images")  # the shared views: entities, messages, entities with a position, images
SETTING_KINDS = ("bool", "choice", "number", "text")
TEXT_LIMIT = 61440              # bytes of a text setting written in JSON: its command fits a client's message
HINT_LIMIT = 40                 # characters of a setting's hint
OUTPUTS_KEY = "outputs"         # where a plugin's outputs are saved among its settings: no setting takes it
QUEUE_S = 1.0                   # a plugin's queue holds this much of its input at most
IDLE_EVERY_S = 1.0              # a decoder's ``idle``, called this often while no block reaches it
JSON_LINES = "JSON"             # a journal format whose line is a JSON object alone, its time inside (no common head)
NMEA = "NMEA"                   # a journal format whose line is an NMEA sentence led by its tag block (no common head)
WSJTX = "WSJT-X"                # a journal format whose line is WSJT-X's, its time inside (no common head), in .txt
HEADLESS_JOURNALS = (JSON_LINES, NMEA, WSJTX)   # the journal formats saved without the common head
JOURNAL_PART_MAX = 16           # characters of a journal's part's name, in its file's name
LOSSES_REPORT_S = 60.0          # a plugin's losses are logged at most this often
DEFAULT_ENTITY_S = 60.0         # an entity leaves after this long without news, unless the plugin says
DEFAULT_MESSAGES = 1000         # the messages kept, unless the plugin says
ENTITIES_MAX = 5000             # a plugin's entities, at most: those without news the longest leave first
DEFAULT_TRACK_S = 120.0         # the map's tracks: the positions of the latest two minutes, unless the plugin says
DEFAULT_ENTITY_NAMES = ("entity", "entities")       # what its entities are called, one and several
MAX_IMAGES = 200                # the images that a plugin keeps, at most
MAX_IMAGE_BYTES = 256 * 1024 * 1024     # and their PNG files' bytes: the oldest leave first
VIEW_NAME_MAX = 16              # characters of an image's view's name
_VIEW_NAME = re.compile(rf"[a-z][a-z0-9]{{0,{VIEW_NAME_MAX - 1}}}")     # as a file names it (recordings.py)
OVERLAY_VIEW = "overlay"        # the name under which an interface asks for an image's overlay, no view's
FIRST_VIEW = "image"            # its first view, whatever its name or without one
THUMBNAIL_VIEW = "thumbnail"    # its thumbnail
MESH_VIEW = "mesh"              # its mesh alone, without a file
_OWN_VIEWS = (OVERLAY_VIEW, FIRST_VIEW, THUMBNAIL_VIEW, MESH_VIEW)     # no plugin's view takes these names
THUMBNAIL_SIDE = 384            # a thumbnail's longest side, a gallery's item on a phone; a smaller image has none
MESH_POINTS_MAX = 4096          # an image's mesh's points at most
SLANT_MAX_PPM = 100_000.0       # an image is straightened by this much at most, Results.adjust
LIVE_BYTES = 128 * 1024         # of the image being received, sent at once at most: the rest a moment later
CHANNEL_ATTENUATION_DB = 70.0   # a channel's filter, as the VFO's front filter
NO_CHANNELS = "the band plan names none of its channels"    # why a "channels" plugin waits, unless it says
MAX_WHY = 200                   # characters of an error kept in a plugin's state
RECORDING_ENDED = "it decoded the recording to its end"     # a run on a recording, once it read the whole
STATES = ("running", "waiting", "stopped")
GROUP_FIELD = "family"          # the entities' field whose value names their group in the table
NAME_KEY_FIELD = "name_key"     # the entities' field that keys the name the user gives them
NAME_KEY_MAX = 120              # characters in that key
# The entities' field that the map draws under them (docs/design/plugins.md, An entity's geometry): a list of
# shapes, each {"kind": "line" or "area", "points": [[latitude, longitude], ...]}, within these bounds.
GEOMETRY_FIELD = "geometry"
GEOMETRY_KINDS = {"line": 2, "area": 3}     # each kind and the fewest points it takes
GEOMETRY_SHAPES_MAX = 10
GEOMETRY_POINTS_MAX = 64

Value = bool | str | int | float


@dataclass(frozen=True)
class Setting:
    """One of a plugin's settings: ``kind`` "bool", a box, "choice", one of
    ``options`` (value and name), or "number", from ``low`` to ``high``,
    by ``step`` when not 0, a whole number when ``integer``. A ``planned``
    number, a frequency in hertz, takes its default from the band plan
    (module docstring), ``default`` where the plan names none. A setting
    with a ``group`` shows under that heading, with the settings beside it
    that share it, such as the ISM sensors' protocols by family. A
    "text", ``TEXT_LIMIT`` bytes at most once written in JSON, escaped,
    so that the command that carries it fits within a client's message
    (server.py), is what ``check`` makes of
    it, which raises ValueError, saying why, for one it refuses: the ISM
    sensors' described protocols, a JSON text, which an interface shows
    as a form of its own. A number's or a text's ``hint``, a few words, is
    what its field shows while empty, the pagers' "Every address" for
    their Only these addresses; a planned number's says the band plan's."""

    key: str
    name: str
    kind: str
    default: Value
    options: tuple[tuple[str, str], ...] = ()
    low: float = -math.inf
    high: float = math.inf
    step: float = 0.0
    integer: bool = False
    planned: bool = False
    group: str = ""
    check: Callable[[str], str] | None = field(default=None, compare=False)
    hint: str = ""

    def __post_init__(self) -> None:
        if self.group.strip() != self.group:
            raise ValueError(f"setting {self.key}: its group's heading has no space around it")
        if self.kind not in SETTING_KINDS:
            raise ValueError(f"setting {self.key}: unknown kind {self.kind}")
        if self.planned and self.kind != "number":
            raise ValueError(f"setting {self.key}: only a number takes its default from the band plan")
        if self.kind == "number" and not (math.isfinite(self.low) and math.isfinite(self.high)
                                          and self.low <= self.high):
            raise ValueError(f"setting {self.key}: a number needs finite limits, the lowest first")
        if self.kind == "choice" and not self.options:
            raise ValueError(f"setting {self.key}: a choice needs options")
        if (self.kind == "text") != (self.check is not None):
            raise ValueError(f"setting {self.key}: a text, and it alone, is checked by its plugin")
        if self.hint and (self.kind not in ("number", "text") or self.planned or self.hint.strip() != self.hint
                          or not self.hint.isprintable() or len(self.hint) > HINT_LIMIT):
            raise ValueError(f"setting {self.key}: a hint is a few words on one line, for a field that the band"
                             " plan does not fill")
        try:
            default = self.checked(self.default)
        except ValueError:
            default = None
        if default != self.default:
            raise ValueError(f"setting {self.key}: its default is not one of its values")

    def checked(self, value: object) -> Value:
        """``value`` as the setting takes it; raises ValueError, saying why."""
        if self.kind == "bool":
            if not isinstance(value, bool):
                raise ValueError(f"{self.name} must be true or false")
            return value
        if self.kind == "choice":
            values = [option for option, _ in self.options]
            if not isinstance(value, str) or value not in values:
                raise ValueError(f"{self.name} must be one of: {', '.join(values)}")
            return value
        if self.kind == "text":
            if not isinstance(value, str):
                raise ValueError(f"{self.name} must be a text")
            if len(json.dumps(value)) > TEXT_LIMIT:     # escaped as ASCII: never fewer bytes than a client sends
                raise ValueError(f"{self.name} must take {TEXT_LIMIT} bytes at most once sent")
            assert self.check is not None
            return self.check(value)
        number = finite_number(value, self.name)
        if not self.low - 1e-9 <= number <= self.high + 1e-9:
            raise ValueError(f"{self.name} must be from {self.low:g} to {self.high:g}")
        if self.step > 0:
            number = min(self.low + round((number - self.low) / self.step) * self.step, self.high)
        number = min(max(number, self.low), self.high)
        return int(round(number)) if self.integer else float(number)

    def describe(self) -> dict[str, Any]:
        return {"key": self.key, "name": self.name, "type": self.kind, "default": self.default,
                "options": [{"value": value, "name": name} for value, name in self.options],
                "range": [self.low, self.high, self.step] if self.kind == "number" else None,
                "integer": self.integer, "planned": self.planned, "group": self.group, "hint": self.hint}


class Waiting(Exception):
    """Raised by a decoder that waits for something outside its input: its
    text says what, as the plugins state gives it."""


@dataclass(frozen=True)
class ChannelInput:
    """The channel of the span that a "channel" plugin takes: its centre
    frequency, its width and the rate its samples come at, above the
    width; ``label``, for one of a "channels" plugin's, what its decoder
    knows it by, such as "WSPR", and ``cost`` how many of the
    ``MAX_DECODED`` channels decoded at once it counts for.
    ``transition_hz`` is how wide its filter's edges are, half of it on
    either side of the width's: by default the widest that lets nothing
    fold into the width, whose filter is the shortest; a narrower one keeps
    out a neighbour nearer, by a longer filter."""

    frequency_hz: float
    width_hz: float
    rate_hz: float
    label: str = ""
    cost: float = 1.0
    transition_hz: float | None = None

    def __post_init__(self) -> None:
        if not 1 <= self.cost <= MAX_DECODED:
            raise ValueError(f"a channel counts for 1 to {MAX_DECODED} channels")
        if not (math.isfinite(self.frequency_hz) and 0 < self.width_hz < self.rate_hz
                and math.isfinite(self.rate_hz)):
            raise ValueError("a channel needs a frequency, and a rate above its width")
        if self.transition_hz is not None and not 0 < self.transition_hz <= self.widest_transition_hz:
            raise ValueError("a channel's transition is above 0 and at most half of its rate less its width")
        if not (isinstance(self.label, str) and len(self.label) <= 40):
            raise ValueError("a channel's label is a short text")

    @property
    def widest_transition_hz(self) -> float:
        return (self.rate_hz - self.width_hz) / 2


@dataclass(frozen=True)
class Reservation:
    """Where a plugin that reserves its receiver tunes it: the centre
    frequency on the air and the sample rates it takes, the one it prefers
    first, and the narrowest analogue bandwidth its signals need, which a
    receiver that chooses its bandwidth for the rate widens to while the
    plugin holds it (engine.Source.widen_bandwidth); 0 for none.
    ``channels_hz``, for one of several channels, are the centres of those
    that it is to hold, so that the interfaces say which a receiver too
    narrow for them leaves out."""

    centre_hz: float
    rates_hz: tuple[float, ...]
    min_bandwidth_hz: float = 0.0
    label: str = ""     # what it tunes to, for the interfaces, a band's name; "" for none
    channels_hz: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        if not (math.isfinite(self.centre_hz) and self.centre_hz > 0 and self.rates_hz
                and all(math.isfinite(rate) and rate > 0 for rate in self.rates_hz)):
            raise ValueError("a reservation needs a centre frequency and rates above 0")
        if not (math.isfinite(self.min_bandwidth_hz) and self.min_bandwidth_hz >= 0):
            raise ValueError("a reservation's bandwidth is 0 or above")


@dataclass(frozen=True)
class Hop:
    """Where a plugin whose reservation follows the clock (``Plugin.hops``)
    tunes a receiver reserved for it at a time: ``now``, and ``next``,
    the reservation of the slots from ``next_s``, as ``time.time()``, the
    receiver moving there a little before; both None while none follows."""

    now: Reservation
    next: Reservation | None = None
    next_s: float | None = None

    def __post_init__(self) -> None:
        if (self.next is None) != (self.next_s is None) or (self.next_s is not None and not math.isfinite(self.next_s)):
            raise ValueError("a hop's next reservation comes with its time")


@dataclass(frozen=True)
class Block:
    """What a decoder receives: ``samples``, complex for the receiver and a
    channel, floats from -1 to 1 for the audio, at ``rate_hz``;
    ``frequency_hz``, the receiver's centre in use, the channel's centre or
    the VFO's frequency; ``time_s``, when the radio read the last of them, as
    ``time.time()``; ``mode``, the VFO's, for the audio alone; ``context``,
    what the radio gives the plugins that need more than their input, the
    satellites' sky for the satellites' plugin (plugins/satellites.py), or
    None; ``recorded``, true for the blocks of an I/Q recording that it
    decodes in place of its radio's samples, which come as fast as it takes
    them, their time the recording's; ``channel``, for a "channels"
    plugin, the channel that the block comes from, None for the others;
    ``rate_scale``, by which the receiver's clock runs faster than its
    rate says, by the user's frequency correction: ``rate_hz`` times it
    is the rate on the air, for a decoder that must hold a long frame's
    symbols to a share of one, LoRa's; ``keys``, the user's keys, for a
    plugin that declares it takes them (``Plugin.keys``), None for the
    others; ``lost_s``, the seconds of this input that the decoder, or
    the one it carries from (``Decoder``), missed since the previous block
    of it, a "channels" plugin's channel being an input each: 0.0 exactly
    while the samples follow those of that block, for a first block and on
    a recording, above 0 as soon as they do not, however little, and
    without a limit, hours after a long wait. It is exact to a sample where
    Radiolack dropped samples that it had, by the clock elsewhere, as while
    the receiver retuned (docs/design/plugins.md, Lost samples)."""

    samples: np.ndarray
    rate_hz: float
    frequency_hz: float
    time_s: float
    mode: str | None = None
    context: Any = None
    recorded: bool = False
    channel: ChannelInput | None = None
    rate_scale: float = 1.0
    keys: Any = field(default=None, repr=False)
    lost_s: float = 0.0


@dataclass
class Output:
    """What a decoder returns for a block: ``entities``, the fields that
    changed of each entity by its key, ``messages``, each one's fields,
    in time order, and ``gone``, the keys of the entities that leave at
    once, after those changes, as an APRS object killed. ``cleared`` names
    the fields that an entity kept loses, by its key, after the changes,
    as an aircraft's position once too old: no news of the entity, which
    leaves at its time all the same. Fields are JSON
    values, finite numbers alone: anything else stops the plugin, as an
    exception does, and so does an entity's geometry (``GEOMETRY_FIELD``)
    beyond its bounds (``check_geometry``). ``journal`` holds the lines of its saved journal, each
    its frame's time, a finite Unix time, and the line in the plugin's
    format (``Plugin.journal``), without the time that heads it in the
    file, then, for a journal in parts (``Plugin.journal_parts``), its
    part; a malformed one stops the plugin too. A plugin that gives images
    returns what it shows in ``live``, None leaving what it showed, each
    image that ended in ``pictures``, its ``pixels`` whole, and in
    ``amended`` the fields that change of images that ended before, by
    their key, as a call sign heard after its image. A plugin that takes a
    channel may record it by itself, as an interface's Save I/Q does:
    ``record`` True starts its recording, False stops it, None leaves it
    as it is, a Meteor-M pass's I/Q kept from its rise to its set. A plugin
    that takes the user's keys gives in ``learned`` those of them that it
    completed from what it heard, for the engine to keep, LoRaWAN's session
    of a device that joined; never from a recording, which may be older than
    those kept. ``dropped`` counts the messages that their own check made
    it drop since the plugin started, then all those checked, None leaving
    the count as it was: the results carry it (``Results.dropped``), as
    the pagers' FLEX messages'."""

    entities: dict[str, dict[str, Any]] = field(default_factory=dict)
    messages: list[dict[str, Any]] = field(default_factory=list)
    gone: list[str] = field(default_factory=list)
    cleared: dict[str, list[str]] = field(default_factory=dict)
    journal: list[tuple[float, str] | tuple[float, str, str]] = field(default_factory=list)
    frames: list[Any] = field(default_factory=list)
    live: Live | None = None
    pictures: list[Picture] = field(default_factory=list)
    amended: dict[str, dict[str, Any]] = field(default_factory=dict)
    record: bool | None = None
    learned: list[Any] = field(default_factory=list, repr=False)
    dropped: tuple[int, int] | None = None


@dataclass
class Picture:
    """An image that a plugin decodes (module docstring): ``key``, the
    plugin's own, the same while it is received; ``started_s``, when it
    started, as ``time.time()``; ``label``, what names its file after its
    plugin, such as its mode; ``pixels``, its rows so far, RGB from 0 to
    255 (rows, width, 3), or grey (rows, width), and ``height``, its rows
    once whole, or, for an image whose length nothing tells beforehand, a
    weather chart, as many as it has room for, which may grow while it is
    received; ``fields``, JSON values that tell of it, such as its mode, its frequency and
    whether it is complete. An image seen several ways, such as a Meteor-M
    pass's composite and its channels, names its first view, ``pixels``,
    with ``view``, and gives the others in ``views``, by their names, each
    RGB or grey (rows, width), the same size; a view's file is named after
    the label and the view, "n2-4_colour", "n2-4_ch1". ``overlay``, lines
    to draw over every view, grey bytes of its size, 0 where nothing is
    drawn (module docstring), and ``overlay_rgb``, the colour in which its
    first view's file draws them, or None to save it without. ``mesh``,
    where its pixels lie on the Earth, or None."""

    key: str
    started_s: float
    label: str
    pixels: np.ndarray
    height: int
    fields: dict[str, Any] = field(default_factory=dict)
    view: str = ""
    views: dict[str, np.ndarray] = field(default_factory=dict)
    overlay: np.ndarray | None = None
    overlay_rgb: tuple[int, int, int] | None = None
    mesh: Mesh | None = None


@dataclass(frozen=True)
class Mesh:
    """Where an image's pixels lie on the Earth: ``rows`` and
    ``columns``, pixel coordinates, each growing, from the first row or
    column to the last, and ``latitude`` and ``longitude``, in degrees,
    (rows, columns), NaN where a pixel shows no ground;
    ``MESH_POINTS_MAX`` points at most."""

    rows: np.ndarray
    columns: np.ndarray
    latitude: np.ndarray
    longitude: np.ndarray


@dataclass
class Live:
    """What a plugin shows as it decodes, which replaces what it showed:
    ``fields``, JSON values, such as SSTV's tuning spectrum, and
    ``picture``, the image being received, or None."""

    fields: dict[str, Any] = field(default_factory=dict)
    picture: Picture | None = None


class OutputConnection(Protocol):
    """What a local output makes of one client's bytes, from its
    connection to its end: ``receive`` takes each read as it comes, a
    frame of the format possibly cut across reads, and returns False to
    have the client closed, for one that breaks the format or sends too
    much; ``close`` is called once when the client goes, however it goes.
    Both run on the radio's event loop; an exception in ``receive``
    closes the client too."""

    def receive(self, data: bytes) -> bool: ...

    def close(self) -> None: ...


class Discard:
    """A client's connection whose bytes are discarded: a local output's
    by default."""

    def receive(self, data: bytes) -> bool:
        return True

    def close(self) -> None:
        pass


def discard(radio: int) -> OutputConnection:
    """A local output's connection by default, on any radio: ``Discard``."""
    return Discard()


class DatagramSession(Protocol):
    """What a UDP output sends and reads (``LocalOutput``'s ``session``),
    on the radio's event loop, from its opening to its close: ``frames``
    gives the datagrams of a block's frames (``Output.frames``), ``pulse``
    those to send every ``pulse_s`` seconds, ``close`` the last ones, and
    ``receive`` takes a datagram that a program sent back, False for one
    that breaks the format, which the output counts and logs."""

    pulse_s: float

    def frames(self, frames: Sequence[Any]) -> list[bytes]: ...

    def pulse(self) -> list[bytes]: ...

    def close(self) -> list[bytes]: ...

    def receive(self, data: bytes) -> bool: ...


TCP, UDP = "tcp", "udp"         # a local output's kinds: a listener, or datagrams sent to a port of 127.0.0.1


@dataclass(frozen=True)
class LocalOutput:
    """A plugin's local output (module docstring): ``name``, the format's,
    lower-case letters and digits, ``label`` as the interface shows it, the
    ``port`` it takes unless the user chooses another, and its ``kind``.

    A TCP output (``TCP``, the default) listens on its port: ``write``
    gives a block's frames (``Output.frames``) in the format, and
    ``connect``, called with the radio's id as each client connects, gives
    what takes that client's bytes (``OutputConnection``), ``Discard`` by
    default: one per client, so that a format's frames cut across reads are
    read whole, client by client.

    A UDP output (``UDP``) sends datagrams to its port of 127.0.0.1, where
    a program listens, as WSJT-X's network messages go: ``session``, called
    with the radio's id as the output opens, gives what writes its
    datagrams and reads those sent back (``DatagramSession``); it takes
    neither ``write`` nor ``connect``."""

    name: str
    label: str
    port: int
    write: Callable[[Sequence[Any]], bytes] | None = None
    connect: Callable[[int], OutputConnection] = discard
    kind: str = TCP
    session: Callable[[int], DatagramSession] | None = None

    def __post_init__(self) -> None:
        if not (self.name.isascii() and self.name.isalnum() and self.name.islower() and self.name[:1].isalpha()):
            raise ValueError(f"an output's name is lower-case letters and digits: {self.name!r}")
        if not self.label.strip():
            raise ValueError(f"output {self.name}: it needs a label")
        if isinstance(self.port, bool) or not isinstance(self.port, int) or not 1 <= self.port <= 65535:
            raise ValueError(f"output {self.name}: its port is from 1 to 65535")
        if self.kind == TCP:
            if self.write is None or self.session is not None:
                raise ValueError(f"output {self.name}: a TCP output takes a write and no session")
        elif self.kind == UDP:
            if self.session is None or self.write is not None or self.connect is not discard:
                raise ValueError(f"output {self.name}: a UDP output takes a session alone")
        else:
            raise ValueError(f"output {self.name}: its kind is {TCP!r} or {UDP!r}, not {self.kind!r}")

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "label": self.label, "port": self.port, "kind": self.kind}


@dataclass(frozen=True)
class TransmitFunction:
    """One of a plugin's transmit functions (module docstring): ``id``,
    lower-case letters, digits and underscores, ``name`` and ``line``, what
    it does, and ``settings``, its settings' labels and values as text,
    as the interface shows them, greyed."""

    id: str
    name: str
    line: str
    settings: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not (self.id.isascii() and self.id.replace("_", "").isalnum() and self.id.islower()
                and self.id[:1].isalpha()):
            raise ValueError(f"a transmit function's id is lower-case letters, digits and underscores: {self.id!r}")
        if not (self.name.strip() and self.line.strip()):
            raise ValueError(f"transmit function {self.id}: it needs a name and a line")
        if not all(label.strip() for label, _ in self.settings):
            raise ValueError(f"transmit function {self.id}: each setting needs a label")

    def describe(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "line": self.line,
                "settings": [{"label": label, "value": value} for label, value in self.settings]}


@dataclass(frozen=True)
class TransmitPart:
    """What a plugin's transmit functions share, for one that transmits a
    part of what it hears alone, LoRa's: ``note``, which part, before the
    interface's own note, ``why``, a line that Why?'s card adds, and
    ``settings``, the settings of them all, as a function's own."""

    note: str
    why: str
    settings: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not (self.note.strip() and self.why.strip() and all(label.strip() for label, _ in self.settings)):
            raise ValueError("a transmit part needs its note, its line and its settings' labels")

    def describe(self) -> dict[str, Any]:
        return {"note": self.note, "why": self.why,
                "settings": [{"label": label, "value": value} for label, value in self.settings]}


class OutputSink(Protocol):
    """Where a run hands an output's bytes: outputs.OutputListener, which
    says whether a client listens (``wanted``), read from the run's thread,
    and takes a block's bytes on its event loop, which the run's
    ``deliver`` reaches; or outputs.DatagramSender, always wanted while it
    sends, which takes a block's frames themselves, its session writing
    them."""

    wanted: bool

    def put(self, data: Any) -> None: ...


class JournalWriter(Protocol):
    """What saves a plugin's journal: recordings.JournalRecording, which
    takes a block's lines, each its time and its text, and its part for
    a journal in parts, in one batch; False when it can take no more."""

    def write(self, lines: Sequence[tuple[float, str] | tuple[float, str, str]]) -> bool: ...


class RecordingSource(Protocol):
    """An I/Q recording that a run decodes in place of its radio's samples
    (recordings.IQReader): its file's name, rate, samples and the centre
    frequencies its stretches were taken on; its blocks, each with the
    centre frequency its samples were taken on and the time of the last;
    and the samples read so far of all of them."""

    name: str
    rate_hz: float
    samples: int
    read: int

    @property
    def frequencies_hz(self) -> tuple[float, ...]: ...

    def blocks(self) -> Iterator[tuple[np.ndarray, float, float]]: ...

    def close(self) -> None: ...


class ChannelWriter(Protocol):
    """Where a run writes its channel's samples while it records them
    (recordings.IQRecording): at ``rate_hz`` alone; ``write`` returns
    False, taking nothing, when it can take no more."""

    rate_hz: float

    def write(self, data: bytes, centre_hz: float, when_s: float, joined: bool,
              doppler_hz: float | None = None) -> bool: ...


class Decoder(Protocol):
    """A plugin's decoder. One may also have ``finish() -> Output | None``,
    which the core calls when it drops the decoder while its plugin runs:
    settings that it reads changed, the VFO left the plugin's modes, the
    input's rate or frequency left its reach; it returns what the decoder
    still holds, SSTV's image being received ended, cut short. One may
    have ``carry(previous) -> None`` too, which the core calls, in the
    plugin's thread, on the decoder that it makes next while the plugin
    runs, with the one that it dropped, finished, of the same class: it
    takes what outlasts its decoder, the counts of ADS-B's frames, APRS's
    packets, the ISM sensors' frames, AIS's messages and the pagers'
    pages and what they know of each entity, until the plugin stops, and
    what it was receiving, the pagers', where no setting changes that; a
    start begins without. Its blocks' ``lost_s`` go on from the previous
    one's too. One that works in threads of its own, Meteor-M's
    decoding of a pass, may have ``cancel() -> None``, which the core calls
    from any thread once its plugin stops, on the decoder that it holds and
    on the one dropped for the next one's ``carry``: it asks that work to
    end soon, without waiting for it. One whose work outlasts its input may
    have ``idle(time_s, context) -> Output | None``, given the time, that of
    the block that did not reach it, if any, and the radio's context
    (``Block.context``), which the core calls in the plugin's thread every
    ``IDLE_EVERY_S`` once no block has reached it for as long: its channel
    left the span, its input came at another rate, or the receiver gives
    nothing. It is called on the one dropped for the next one's ``carry``
    too, never on a recording; it raises no ``Waiting``, the plugin's state
    staying what its input makes it."""

    def process(self, block: Block) -> Output | None:
        """The results of one block, if any."""


@dataclass(frozen=True)
class Plugin:
    """A plugin's declaration (module docstring). ``make`` gives a new
    decoder for a rate and the settings; ``rates`` are the lowest and the
    highest rates the decoder takes, in hertz. ``input`` is its input, or,
    when ``input_setting`` names a choice among its settings whose values
    are inputs, the input of that choice's default. A plugin that may take
    a channel names it for the settings with ``channel``, None while they
    give it no frequency; one that may take several names them with
    ``channels``, for the settings and the band plan's known frequencies
    that name the plugin, lowest first, then its unshown channels, each its
    frequency and its entry's name, at most ``MAX_CHANNELS``, those to
    decode first, first, none when they give it none, all of one rate
    unless ``several_rates``, their rates then within ``rates`` and
    ``make`` given the receiver's; one that may take the VFO's channel names its
    width and rate with ``vfo_channel``, a ``ChannelInput`` whose
    frequency is its offset from the VFO's, 0 to centre it there; one
    that takes the audio may name the VFO's
    ``modes`` it decodes, any mode when none; a "receiver", "channel" or
    "channels" plugin's ``reserve`` gives where it tunes a receiver reserved for it,
    if it may reserve one, raising ValueError, saying why, when its
    settings give it nowhere to tune; ``reserve_planned``, in its place for
    a "channels" plugin whose reservation follows the band plan's
    frequencies too, LoRa's, is given them as ``channels`` is, and
    ``offered`` then says, by a choice's key, the options that they leave
    to it, LoRa's bands of the plan in use, or, by a box's key, none for
    one that they leave without a use, an ACARS channel's that the plan
    does not name, which the settings then hide; ``hops``, for one whose
    reservation follows the clock, gives it for the settings at a time with
    the next one, ``reserve`` giving it at ``time.time()``. ``entity_s`` and
    ``messages`` bound its results.
    ``entity_names`` says what its entities are called, one and several,
    "station" and "stations", for the interface's words; ``track_s``, how
    long the map's tracks of its entities last. ``journal`` names the
    standard format of its output's journal lines, "TNC2" for APRS, for a
    plugin that may save its journal; None for one that may not. A
    journal in ``JSON_LINES``, the ISM sensors', is saved without the
    common head, each line a JSON object that holds its time, and one in
    ``NMEA``, AIS's, likewise, each line a sentence led by its tag block
    of time, and one in ``WSJTX``, FT8 and WSPR's, likewise, each line
    as WSJT-X's files write it. ``journal_parts`` names the files of a
    journal saved in several, a part each, lower-case letters and digits:
    each of its journal's lines then names its part (``Output.journal``).
    ``outputs`` are its local outputs, each a format of its frames.
    ``transmit`` are its transmit functions, shown greyed, and
    ``transmit_part`` what they share, if anything. ``suggested``
    gives the settings that a press on its suggestion sets, by the band
    plan's type of the entry, "" for any other type. ``images``, above 0
    for a plugin that gives images, whose views name "images", is how many
    of them it keeps; ``save_images`` names its setting, a box, that saves
    each image as it ends. ``groups``, for a table in sections, names each
    section in its order, a value of the entities' ``GROUP_FIELD`` and its
    heading: Weather, Tyres, Meters, Remotes for the ISM sensors.
    ``names``, true for a plugin whose entities the user may name, each by
    its ``NAME_KEY_FIELD``, a text that the plugin chooses so that a name
    follows its entity: the ISM sensor's model and channel, which a
    probe's new identifier after its battery's change keeps. ``notes``
    are lines shown under a heading of its settings' groups, each the
    heading and its line: the ISM sensors' privacy line under their tyres'
    and meters' boxes. ``map_once_placed``, for a plugin whose views name
    "map", shows its map only while one of its entities has a position:
    the ISM sensors', whose described protocols alone give one.
    ``journal_name`` is what its journal's view is called, Journal by
    default, the pagers' Messages. A plugin whose views name its journal
    first, the pagers', shows its journal and its table one at a time, a
    switch between them, its journal first, as a map's plugin shows its
    table or its journal under its map: Messages | Addresses. With a map
    too, ACARS's, its journal stays first under the map, which comes last
    in a phone's switch.
    ``private_errors``, for a plugin of the open family that also hears
    private correspondence, LoRa's, logs and shows an error of its own by
    its type and code lines alone, as the private family's.
    ``unreported``, for one that works at the satellites' passes, theirs
    and Meteor-M's, keeps what is logged of it out of the problem reports
    (report.py). ``keys``, for one that decrypts with the keys that the
    user types, LoRa's (lorakeys.py): its blocks carry them, and its
    settings show their list. ``no_channels`` is why a "channels" plugin
    waits while its settings and the band plan give it none, and a
    "channel" plugin while its settings give it no frequency, its own
    words, the weather fax's, or the core's (``no_channel_why``).
    ``still_shown``, for a plugin whose settings choose what it shows,
    the pagers' Only these addresses, takes the fields of an entity or a
    message kept and the settings, and gives those that these settings
    still show, None for one that they do not: new settings then take the
    others out of the results at once, from every interface. ``adjust``,
    for a plugin whose images may be corrected by hand, the weather fax's,
    gives an image's pixels moved by pixels to the right and straightened
    by parts per million of a line, in an array of its own."""

    id: str
    name: str
    family: str
    input: str
    rates: tuple[float, float]
    make: Callable[[float, Mapping[str, Value]], Decoder]
    settings: tuple[Setting, ...] = ()
    views: tuple[str, ...] = ("table", "journal")
    channel: Callable[[Mapping[str, Value]], ChannelInput | None] | None = None
    channels: Callable[[Mapping[str, Value], Sequence[tuple[int, str]]], Sequence[ChannelInput]] | None = None
    vfo_channel: Callable[[Mapping[str, Value]], ChannelInput] | None = None
    reserve: Callable[[Mapping[str, Value]], Reservation] | None = None
    reserve_planned: Callable[[Mapping[str, Value], Sequence[tuple[int, str]]], Reservation] | None = None
    offered: Callable[[Mapping[str, Value], Sequence[tuple[int, str]]], Mapping[str, Sequence[str]]] | None = None
    hops: Callable[[Mapping[str, Value], float], Hop] | None = None
    entity_s: float = DEFAULT_ENTITY_S
    messages: int = DEFAULT_MESSAGES
    input_setting: str | None = None
    modes: tuple[str, ...] = ()
    entity_names: tuple[str, str] = DEFAULT_ENTITY_NAMES
    track_s: float = DEFAULT_TRACK_S
    journal: str | None = None
    journal_parts: tuple[str, ...] = ()
    suggested: Mapping[str, Mapping[str, Value]] = field(default_factory=dict)
    outputs: tuple[LocalOutput, ...] = ()
    transmit: tuple[TransmitFunction, ...] = ()
    transmit_part: TransmitPart | None = None
    images: int = 0
    save_images: str | None = None
    adjust: Callable[[np.ndarray, int, float], np.ndarray] | None = None
    groups: tuple[tuple[str, str], ...] = ()
    names: bool = False
    notes: tuple[tuple[str, str], ...] = ()
    map_once_placed: bool = False
    journal_name: str = "Journal"
    several_rates: bool = False
    private_errors: bool = False
    unreported: bool = False
    keys: bool = False
    no_channels: str = NO_CHANNELS
    still_shown: Callable[[Mapping[str, Any], Mapping[str, Value]], Mapping[str, Any] | None] | None = None

    def __post_init__(self) -> None:
        if not self.id.isascii() or not self.id.replace("_", "").isalnum() or not self.id[:1].isalpha():
            raise ValueError(f"a plugin's id is letters, digits and underscores: {self.id!r}")
        if self.family not in FAMILIES:
            raise ValueError(f"plugin {self.id}: unknown family {self.family}")
        if self.input not in INPUTS:
            raise ValueError(f"plugin {self.id}: unknown input {self.input}")
        if "none" in self.inputs and self.inputs != ("none",):
            raise ValueError(f"plugin {self.id}: a plugin without input takes no other")
        if self.input_setting is not None:
            chooser = next((setting for setting in self.settings if setting.key == self.input_setting), None)
            if chooser is None or chooser.kind != "choice" or any(value not in INPUTS for value, _ in chooser.options):
                raise ValueError(f"plugin {self.id}: its input is chosen among its settings, by a choice of inputs")
            if chooser.default != self.input:
                raise ValueError(f"plugin {self.id}: its input is its input setting's default")
        low, high = self.rates
        if not 0 < low <= high < math.inf:
            raise ValueError(f"plugin {self.id}: its rates are the lowest then the highest, above 0")
        if (self.channel is None) == ("channel" in self.inputs):
            raise ValueError(f"plugin {self.id}: a plugin that may take a channel alone names its channel")
        if (self.channels is None) == ("channels" in self.inputs):
            raise ValueError(f"plugin {self.id}: a plugin that may take several channels alone names them")
        if self.several_rates and self.inputs != ("channels",):
            raise ValueError(f"plugin {self.id}: a plugin that takes several channels alone takes several rates")
        if (self.vfo_channel is None) == ("vfo" in self.inputs):
            raise ValueError(f"plugin {self.id}: a plugin that may take the VFO's channel alone names it")
        if self.reserve is not None and self.inputs != ("receiver",) and (
                not {"channel", "channels"} & set(self.inputs)
                or not set(self.inputs) <= {"channel", "channels", "vfo", "audio"}):
            raise ValueError(f"plugin {self.id}: a receiver or channel plugin alone reserves its receiver")
        if self.reserve_planned is not None and (self.reserve is not None or self.inputs != ("channels",)):
            raise ValueError(f"plugin {self.id}: a plugin that takes several channels alone reserves its receiver by"
                             " the band plan's frequencies, in one way")
        if self.offered is not None and self.reserve_planned is None:
            raise ValueError(f"plugin {self.id}: a plugin that reserves by the band plan's frequencies alone offers"
                             " its choices by them")
        if self.hops is not None and self.reserve is None:
            raise ValueError(f"plugin {self.id}: a plugin that hops reserves its receiver")
        if self.modes and ("audio" not in self.inputs or not all(isinstance(mode, str) for mode in self.modes)):
            raise ValueError(f"plugin {self.id}: a plugin that may take the audio alone names its modes")
        if any(view not in VIEWS for view in self.views):
            raise ValueError(f"plugin {self.id}: unknown view among {self.views}")
        keys = [setting.key for setting in self.settings]
        if len(set(keys)) != len(keys):
            raise ValueError(f"plugin {self.id}: two settings share a key")
        if OUTPUTS_KEY in keys:
            raise ValueError(f"plugin {self.id}: {OUTPUTS_KEY!r} is where its outputs are saved, not a setting")
        names = [output.name for output in self.outputs]
        if len(set(names)) != len(names):
            raise ValueError(f"plugin {self.id}: two outputs share a name")
        functions = [function.id for function in self.transmit]
        if len(set(functions)) != len(functions):
            raise ValueError(f"plugin {self.id}: two transmit functions share an id")
        if self.transmit_part is not None and not self.transmit:
            raise ValueError(f"plugin {self.id}: a transmit part without a transmit function")
        if not (isinstance(self.images, int) and 0 <= self.images <= MAX_IMAGES) \
                or ("images" in self.views) != (self.images > 0):
            raise ValueError(f"plugin {self.id}: a plugin that gives images keeps 1 to {MAX_IMAGES} of them,"
                             " and shows them")
        if self.save_images is not None and (self.images == 0 or not any(
                setting.key == self.save_images and setting.kind == "bool" for setting in self.settings)):
            raise ValueError(f"plugin {self.id}: its images are saved by a box among its settings")
        if self.adjust is not None and self.images == 0:
            raise ValueError(f"plugin {self.id}: it gives no image to adjust")
        values = [value for value, _ in self.groups]
        if len(set(values)) != len(values) or not all(
                isinstance(value, str) and value and isinstance(heading, str) and heading.strip() == heading
                and heading for value, heading in self.groups):
            raise ValueError(f"plugin {self.id}: each group is a value of its own and a heading")
        if self.groups and "table" not in self.views and "map" not in self.views:
            raise ValueError(f"plugin {self.id}: its groups are its table's")
        if self.names and "table" not in self.views:
            raise ValueError(f"plugin {self.id}: its entities are named in its table")
        if not (isinstance(self.journal_name, str) and self.journal_name.isascii() and self.journal_name.isprintable()
                and self.journal_name.strip() == self.journal_name and 0 < len(self.journal_name) <= 20) \
                or (self.journal_name != "Journal" and "journal" not in self.views):
            raise ValueError(f"plugin {self.id}: its journal's name is a short text, for a journal among its views")
        if self.map_once_placed and "map" not in self.views:
            raise ValueError(f"plugin {self.id}: a map shown once placed is among its views")
        headings = [heading for heading, _ in self.notes]
        if len(set(headings)) != len(headings) or not all(
                heading in {setting.group for setting in self.settings if setting.group}
                and isinstance(text, str) and text.strip() == text and text for heading, text in self.notes):
            raise ValueError(f"plugin {self.id}: each note is a line under one of its settings' headings")
        if not (self.entity_s > 0 and self.messages > 0):
            raise ValueError(f"plugin {self.id}: its results need limits above 0")
        if (len(self.entity_names) != 2
                or not all(isinstance(name, str) and name.strip() == name and name for name in self.entity_names)):
            raise ValueError(f"plugin {self.id}: its entities' names are one and several, neither empty")
        if not 0 < self.track_s < math.inf:
            raise ValueError(f"plugin {self.id}: its tracks need a length above 0")
        if self.journal is not None and (not isinstance(self.journal, str) or not self.journal.strip()):
            raise ValueError(f"plugin {self.id}: its journal's format has a name")
        if self.journal_parts and (
                self.journal is None or len(set(self.journal_parts)) != len(self.journal_parts)
                or not all(isinstance(part, str) and part.isascii() and part.isalnum() and part.islower()
                           and part[:1].isalpha() and len(part) <= JOURNAL_PART_MAX for part in self.journal_parts)):
            raise ValueError(f"plugin {self.id}: its journal's parts are names of their own, lower-case letters "
                             f"and digits, {JOURNAL_PART_MAX} at most, of a journal it may save")
        for kind, settings in self.suggested.items():
            if not isinstance(kind, str):
                raise ValueError(f"plugin {self.id}: its suggested settings go by the band plan's types")
            try:
                self.changed(self.defaults(), dict(settings))
            except (TypeError, ValueError) as error:
                raise ValueError(f"plugin {self.id}: its suggested settings for {kind or 'any type'!r}: {error}") from None

    @property
    def inputs(self) -> tuple[str, ...]:
        """The inputs it may take: its input alone, or its input setting's
        values."""
        for setting in self.settings:
            if setting.key == self.input_setting:
                return tuple(value for value, _ in setting.options)
        return (self.input,)

    def input_for(self, settings: Mapping[str, Value]) -> str:
        """The input that ``settings`` choose."""
        if self.input_setting is None:
            return self.input
        return str(settings.get(self.input_setting, self.input))

    @property
    def own_channels(self) -> str | None:
        """The input of its own channel, "channel", or channels,
        "channels", among those it may take, if any: what a receiver
        reserved for it, or a recording, gives it."""
        return next((taken for taken in ("channel", "channels") if taken in self.inputs), None)

    @property
    def reserves(self) -> bool:
        """Whether it may reserve its receiver."""
        return self.reserve is not None or self.reserve_planned is not None

    def reservation(self, settings: Mapping[str, Value], planned: Sequence[tuple[int, str]]) -> Reservation:
        """Where it tunes a receiver reserved for it with ``settings`` and
        the band plan's frequencies ``planned``; raises ValueError, saying
        why, when they give it nowhere."""
        if self.reserve_planned is not None:
            return self.reserve_planned(settings, planned)
        assert self.reserve is not None
        return self.reserve(settings)

    def channels_for(self, settings: Mapping[str, Value],
                     planned: Sequence[tuple[int, str]]) -> tuple[ChannelInput, ...]:
        """The channels that a "channels" plugin takes with ``settings``
        and the band plan's frequencies ``planned``; raises
        TypeError or ValueError, which stop it, where they break its
        declaration's bounds."""
        assert self.channels is not None
        channels = tuple(self.channels(settings, planned))
        if not all(isinstance(channel, ChannelInput) for channel in channels):
            raise TypeError("a plugin's channels are ChannelInputs")
        if len(channels) > MAX_CHANNELS or len(set(channels)) != len(channels):
            raise ValueError(f"a plugin's channels are {MAX_CHANNELS} at most, each of its own")
        if not self.several_rates and len({channel.rate_hz for channel in channels}) > 1:
            raise ValueError("a plugin's channels come at one rate, unless it takes several")
        low, high = self.rates
        if self.several_rates and not all(low <= channel.rate_hz <= high for channel in channels):
            raise ValueError(f"a plugin's channels come at {_rate(low)} to {_rate(high)}, its rates")
        return channels

    def describe(self) -> dict[str, Any]:
        """What the hello says of the plugin."""
        return {"id": self.id, "name": self.name, "family": self.family, "input": self.input,
                "inputs": list(self.inputs), "modes": list(self.modes), "reserves": self.reserves,
                "views": list(self.views), "entity_names": list(self.entity_names), "track_s": self.track_s,
                "journal": self.journal, "settings": [setting.describe() for setting in self.settings],
                "suggested": {kind: dict(settings) for kind, settings in self.suggested.items()},
                "outputs": [output.describe() for output in self.outputs],
                "transmit": [function.describe() for function in self.transmit],
                "transmit_part": None if self.transmit_part is None else self.transmit_part.describe(),
                "images": self.images,
                "groups": [{"value": value, "name": heading} for value, heading in self.groups],
                "names": self.names, "notes": [{"group": heading, "text": text} for heading, text in self.notes],
                "map_once_placed": self.map_once_placed, "journal_name": self.journal_name,
                "keys": self.keys}

    def defaults(self) -> dict[str, Value]:
        return {setting.key: setting.default for setting in self.settings}

    def changed(self, current: Mapping[str, Value], changes: object) -> dict[str, Value]:
        """``current`` with ``changes`` applied, each checked; raises
        ValueError, saying why, for any that is not one of its values."""
        if not isinstance(changes, dict):
            raise ValueError("a plugin's settings must be an object")
        settings = {setting.key: setting for setting in self.settings}
        result = dict(current)
        for key, value in changes.items():
            setting = settings.get(key)
            if setting is None:
                raise ValueError(f"unknown setting of {self.name}: {str(key)[:40]}")
            result[key] = setting.checked(value)
        return result

    def restored(self, saved: object) -> dict[str, Value]:
        """The settings saved, those that are not among its values left at
        their default."""
        result = self.defaults()
        for setting in self.settings:
            if isinstance(saved, dict) and setting.key in saved:
                try:
                    result[setting.key] = setting.checked(saved[setting.key])
                except ValueError:
                    log.warning("the saved setting %s of %s is not used", setting.key, self.name)
        return result


def load_plugins(names: Sequence[str]) -> dict[str, Plugin]:
    """The plugins that ``names`` name, by their id: each name is a module,
    whose ``PLUGIN`` is the declaration, or ``module:NAME`` for another of
    its names. Raises ValueError for a name that gives no plugin, and for
    two plugins of the same id."""
    plugins: dict[str, Plugin] = {}
    for name in names:
        module_name, _, attribute = name.partition(":")
        try:
            plugin = getattr(importlib.import_module(module_name), attribute or "PLUGIN")
        except (ImportError, AttributeError) as error:
            raise ValueError(f"no plugin in {name}: {error}") from error
        if not isinstance(plugin, Plugin):
            raise ValueError(f"{name} is not a plugin")
        if plugin.id in plugins:
            raise ValueError(f"two plugins are named {plugin.id}")
        plugins[plugin.id] = plugin
    return plugins


@dataclass
class _Received:
    """The image being received as the results keep it: its rows copied
    as they come into an array of its whole size."""

    key: str
    started_s: float
    label: str
    pixels: np.ndarray
    rows: int
    fields: dict[str, Any]


class Results:
    """A plugin's results (module docstring), which its thread adds and the
    radio reads: entities by key, which leave ``entity_s`` after their
    latest news, and the latest ``messages``, each with a sequence number;
    for a plugin that gives images, what it shows (``live``), and the
    latest ``images`` that ended; ``dropped``, the messages that their own
    check made it drop and those checked (``Output.dropped``), None while it
    counts none. ``version`` grows at each change of the entities, the
    messages, that count and the images that ended, ``live_version`` at
    each change of what it shows. ``withdrawn`` is the version of the
    latest ``withdraw`` that took a message out: an interface that heard
    an older one receives them all again, as it adds to those it has."""

    def __init__(self, entity_s: float = DEFAULT_ENTITY_S, messages: int = DEFAULT_MESSAGES,
                 images: int = 0, entities: int = ENTITIES_MAX, name: str = "a plugin") -> None:
        self._entity_s = entity_s
        self._entities_max = entities
        self._name = name
        self._crowded = 0       # entities that left for the bound since the latest line logged
        self._crowded_logged_s: float | None = None
        self._lock = threading.Lock()
        self._entities: dict[str, dict[str, Any]] = {}
        self._messages: collections.deque[dict[str, Any]] = collections.deque(maxlen=messages)
        self._sequence = 0      # the latest message's
        self.dropped: tuple[int, int] | None = None
        self.version = 0
        self.withdrawn = 0
        self._images: collections.deque[dict[str, Any]] = collections.deque(maxlen=max(images, 1))
        self._number = 0        # the latest image's
        self._live_fields: dict[str, Any] = {}
        self._received: _Received | None = None
        self._adjusted: dict[str, dict[str, Any]] = {}      # by hand, by the images' keys: ``adjust``
        self.live_version = 0

    def add(self, output: Output, now_s: float) -> None:
        if output.live is not None or output.pictures or output.amended:
            self._add_images(output)
        if not (output.entities or output.messages or output.gone or output.cleared or output.dropped):
            return
        with self._lock:
            self.dropped = output.dropped or self.dropped
            for key, fields in output.entities.items():
                entity = self._entities.get(key)
                if entity is None:
                    entity = self._entities[key] = {"key": key, "first_s": now_s, "last_s": now_s, "news": 0,
                                                    "fields": {}}
                entity["last_s"] = now_s
                entity["news"] += 1
                entity["fields"].update(fields)
            for key, names in output.cleared.items():
                entity = self._entities.get(key)
                for name in names if entity is not None else ():
                    entity["fields"].pop(name, None)
            for key in output.gone:
                self._entities.pop(key, None)
            for fields in output.messages:
                self._sequence += 1
                self._messages.append({"sequence": self._sequence, "time_s": now_s, "fields": dict(fields)})
            self._bound(now_s)
            self.version += 1

    def _bound(self, now_s: float) -> None:
        """Beyond ``entities``, those without news the longest leave, at most
        once a minute a line saying how many, never which; under the lock."""
        excess = len(self._entities) - self._entities_max
        if excess > 0:
            for key in heapq.nsmallest(excess, self._entities, key=lambda key: self._entities[key]["last_s"]):
                del self._entities[key]
            self._crowded += excess
        if self._crowded and (self._crowded_logged_s is None or now_s - self._crowded_logged_s >= LOSSES_REPORT_S):
            log.warning("%s keeps %d entities at most: %d without news the longest left", self._name,
                        self._entities_max, self._crowded)
            self._crowded, self._crowded_logged_s = 0, now_s

    def expire(self, now_s: float) -> None:
        """The entities without news for ``entity_s`` leave."""
        with self._lock:
            gone = [key for key, entity in self._entities.items() if now_s - entity["last_s"] >= self._entity_s]
            for key in gone:
                del self._entities[key]
            if gone:
                self.version += 1

    def withdraw(self, still_shown: Callable[[Mapping[str, Any]], Mapping[str, Any] | None]) -> None:
        """Keep of the entities and the messages the fields that
        ``still_shown`` gives, those for which it gives None leaving
        (``Plugin.still_shown``)."""
        with self._lock:
            entities = {key: {**entity, "fields": dict(fields)} for key, entity in self._entities.items()
                        if (fields := still_shown(entity["fields"])) is not None}
            messages = [{**message, "fields": dict(fields)} for message in self._messages
                        if (fields := still_shown(message["fields"])) is not None]
            fewer = messages != list(self._messages)
            if not fewer and entities == self._entities:
                return
            self._entities = entities
            self.version += 1
            if fewer:
                self._messages = collections.deque(messages, maxlen=self._messages.maxlen)
                self.withdrawn = self.version

    def since(self, sequence: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
        """Every entity, the messages kept after ``sequence``, and the
        latest message's sequence number."""
        with self._lock:
            entities = [{**entity, "fields": dict(entity["fields"])} for entity in self._entities.values()]
            messages = [message for message in self._messages if message["sequence"] > sequence]
            return entities, messages, self._sequence

    def _add_images(self, output: Output) -> None:
        """Keep what ``output`` shows, copying the image being received's
        new rows, and the images that ended, each as a PNG file's bytes,
        encoded here, in the plugin's thread."""
        ended = []
        for picture in output.pictures:
            pixels = _pixels(picture.pixels, "an image that ended")
            if not len(pixels):
                continue        # not a row came: nothing to show
            views = _views(picture, pixels.shape[:2])
            overlay, colour = _overlay(picture, pixels.shape[:2])
            mesh = _mesh(picture, pixels.shape[:2])
            drawn = overlay is not None and colour is not None and bool(overlay.any())
            if drawn:
                assert overlay is not None and colour is not None
                lined = pixels.copy() if pixels.ndim == 3 else np.repeat(pixels[:, :, None], 3, axis=2)
                lined[overlay > 0] = colour
            small = _thumbnail(pixels)
            ended.append({"key": str(picture.key), "started_s": float(picture.started_s), "label": str(picture.label),
                          "width": pixels.shape[1], "height": pixels.shape[0], "fields": dict(picture.fields),
                          "png": pngfile.encode(pixels), "view": str(picture.view),
                          "views": {name: pngfile.encode(view) for name, view in views.items()},
                          "overlay": None if overlay is None else pngfile.encode(overlay),
                          "png_saved": pngfile.encode(lined) if drawn else None, "mesh": mesh, "saved": False,
                          "thumbnail": None if small is None else pngfile.encode(small)})
        live = output.live
        with self._lock:
            for image in ended:
                self._number += 1
                self._images.append({"number": self._number, **image})
            # Beyond the bytes kept, the oldest leave, the newest staying whatever its size.
            while len(self._images) > 1 and sum(_image_bytes(image) for image in self._images) > MAX_IMAGE_BYTES:
                self._images.popleft()
            amended = False
            for key, fields in output.amended.items():
                for image in self._images:
                    if image["key"] == key:
                        image["fields"].update(fields)
                        amended = True
            if ended or amended:
                self.version += 1
            if live is not None:
                self._live_fields = dict(live.fields)
                self._receive(live.picture)
                self.live_version += 1
            kept = {image["key"] for image in self._images}
            if self._received is not None:
                kept.add(self._received.key)
            self._adjusted = {key: value for key, value in self._adjusted.items() if key in kept}

    def _receive(self, picture: Picture | None) -> None:
        """Copy the image being received's rows that came since the latest
        block, and the one before them, which a mode may finish with the
        next line; another image, or more room for this one, starts a new
        array. Under the lock."""
        if picture is None:
            self._received = None
            return
        pixels = _pixels(picture.pixels, "the image being received")
        height = int(picture.height)
        if not (0 < height <= pngfile.MAX_SIDE and len(pixels) <= height):
            raise ValueError(f"the image being received has 1 to {pngfile.MAX_SIDE} pixels a side, "
                             "its rows within its height")
        received = self._received
        shape = (height, *pixels.shape[1:])
        if received is None or received.key != picture.key or received.pixels.shape != shape:
            received = self._received = _Received(str(picture.key), float(picture.started_s), str(picture.label),
                                                  np.zeros(shape, np.uint8), 0, {})
        first = max(0, min(received.rows, len(pixels)) - 1)
        received.pixels[first:len(pixels)] = pixels[first:]
        received.rows = len(pixels)
        received.fields = dict(picture.fields)

    def live(self, key: str | None, rows: int) -> tuple[dict[str, Any], dict[str, Any] | None, bytes]:
        """What the plugin shows: its fields, and the image being received,
        if any, with the rows to send to an interface that holds ``rows``
        of the image ``key`` (from the one before the latest it holds), or
        from the first for another image, ``LIVE_BYTES`` of them at most, the
        next ones going after them (``live_rows``); their pixels, RGB, or
        grey where the image says so, row after row."""
        with self._lock:
            received = self._received
            if received is None:
                return dict(self._live_fields), None, b""
            pixels = received.pixels
            first = max(0, min(rows, received.rows) - 1) if key == received.key else 0
            last = min(received.rows, first + max(2, LIVE_BYTES // pixels[:1].nbytes))
            image = {"key": received.key, "started_s": received.started_s, "label": received.label,
                     "width": pixels.shape[1], "height": pixels.shape[0],
                     "rows": last, "first_row": first,
                     "fields": {**received.fields, **self._adjusted.get(received.key, {})},
                     **({"grey": True} if pixels.ndim == 2 else {})}
            return dict(self._live_fields), image, pixels[first:last].tobytes()

    @property
    def live_rows(self) -> int:
        """The rows of the image being received so far, 0 without one."""
        with self._lock:
            return 0 if self._received is None else self._received.rows

    def images(self) -> list[dict[str, Any]]:
        """The images kept, the newest first, without their bytes: each
        one's number, key, start, label, size, fields, its PNG's size, whether
        it was saved, an image seen several ways, its views' names, its
        first view's first, and their PNG files' sizes, and its overlay's
        and its thumbnail's, for those that have one, and whether it has
        a mesh."""
        with self._lock:
            return [{"number": image["number"], "key": image["key"], "started_s": image["started_s"],
                     "label": image["label"], "width": image["width"], "height": image["height"],
                     "fields": {**image["fields"], **self._adjusted.get(image["key"], {})},
                     "bytes": len(image["png"]), "saved": image["saved"],
                     **({"views": [image["view"], *image["views"]],
                         "views_bytes": [len(image["png"]), *(len(png) for png in image["views"].values())]}
                        if image["views"] else {}),
                     **({"overlay_bytes": len(image["overlay"])} if image["overlay"] is not None else {}),
                     **({"thumbnail_bytes": len(image["thumbnail"])} if image["thumbnail"] is not None else {}),
                     **({"mesh": True} if image["mesh"] is not None else {})}
                    for image in reversed(self._images)]

    def latest_image(self) -> int:
        """The latest image's number, 0 before the first."""
        with self._lock:
            return self._number

    def image(self, number: int) -> dict[str, Any] | None:
        """The image ``number``, with its PNG's bytes and its other views',
        while it is kept, and how it is adjusted by hand (``adjusted``, the
        shift and the slant), None while it is not."""
        with self._lock:
            return next(({**image, "adjusted": self._adjustment(image["key"])} for image in self._images
                         if image["number"] == number), None)

    def _adjustment(self, key: str) -> tuple[int, float] | None:
        """How the image ``key`` is adjusted, under the lock."""
        by = self._adjusted.get(key)
        return None if by is None else (by["shift"], by["slant_ppm"])

    def adjust(self, key: str, shift: int, slant_ppm: float) -> bool:
        """Adjust the image ``key``, being received or kept, moved
        ``shift`` pixels to the right and straightened by ``slant_ppm``,
        in place of what it was, both 0 leaving it as received. One saved
        otherwise is no longer. Returns False without that image."""
        with self._lock:
            ended = [image for image in self._images if image["key"] == key]
            received = self._received is not None and self._received.key == key
            if not ended and not received:
                return False
            asked = (shift, slant_ppm) if shift or slant_ppm else None
            if asked == self._adjustment(key):
                return True
            if asked is None:
                del self._adjusted[key]
            else:
                self._adjusted[key] = {"shift": shift, "slant_ppm": slant_ppm}
            for image in ended:
                image["saved"] = False
            if ended:
                self.version += 1
            if received:
                self.live_version += 1
            return True

    def image_part(self, number: int, view: str, offset: int, length: int) -> ImagePart | None:
        """``length`` bytes at most from ``offset`` of the image
        ``number``'s file ``view`` (``image_file``), or None without it."""
        image = self.image(number)
        png = None if image is None else image_file(image, view)
        if image is None or png is None:
            return None
        return ImagePart(len(png), image["started_s"], png[offset:offset + length])

    def saved(self, number: int, adjusted: tuple[int, float] | None = None) -> None:
        """The image ``number`` was saved, adjusted so: one adjusted
        otherwise meanwhile is not."""
        with self._lock:
            for image in self._images:
                if image["number"] == number and not image["saved"] and self._adjustment(image["key"]) == adjusted:
                    image["saved"] = True
                    self.version += 1


class ImagePart(NamedTuple):
    """Some of an image's file: the whole file's ``size`` in bytes, when
    the image started, which tells it from another of the same number once
    its plugin started again, and the part's bytes."""

    size: int
    started_s: float
    data: bytes


def image_file(image: Mapping[str, Any], view: str) -> bytes | None:
    """The PNG file ``view`` of an image that ``Results.image`` gave: its
    first view by its name or ``FIRST_VIEW``, another view, its overlay or
    its thumbnail; None for one it has not."""
    if view in (FIRST_VIEW, image["view"]):
        return image["png"]
    if view == OVERLAY_VIEW:
        return image["overlay"]
    if view == THUMBNAIL_VIEW:
        return image["thumbnail"]
    return image["views"].get(view)


class _Channel:
    """A channel plugin's filter, made again when the receiver's centre or
    rate, or the channel, change; ``follow`` moves it by a Doppler shift."""

    def __init__(self, channel: ChannelInput, centre_hz: float, rate_hz: float, rate_scale: float) -> None:
        self.key = (channel, centre_hz, rate_hz, rate_scale)
        up, down = channel_ratio(rate_hz, channel.rate_hz)
        transition_hz = channel.widest_transition_hz if channel.transition_hz is None else channel.transition_hz
        taps = lowpass(channel.width_hz / 2, transition_hz, rate_hz, CHANNEL_ATTENUATION_DB)
        self.filter = FftFilter(taps, rate_hz, up=up, down=down)
        self.rate_hz = self.filter.output_rate_hz
        self.joined_s = 0.0         # the samples that waited in the filters it joined, which it filters too
        self.follow(0.0)

    @property
    def held_s(self) -> float:
        """How long the samples taken go on after those given: those that its
        filter holds until a whole one comes out."""
        return self.filter.held / self.filter.rate_hz

    def follow(self, shift_hz: float) -> None:
        """Take the channel ``shift_hz`` away from its frequency."""
        channel, centre_hz, _, rate_scale = self.key
        # The samples show the channel nearer the centre by the rate's scale, as the VFO's (radio.py).
        self.filter.set_shift((channel.frequency_hz + shift_hz - centre_hz) / rate_scale)


class _Channels:
    """A "channels" plugin's filters, one a channel, sharing one transform
    of the receiver's samples, made again when the channels, or the
    receiver's centre or rate, change: a channel that ``before``, those
    until then, had too goes on in its own filter, nothing of it missed."""

    def __init__(self, channels: Sequence[ChannelInput], centre_hz: float, rate_hz: float, rate_scale: float,
                 before: _Channels | None = None) -> None:
        self.key = (tuple(channels), centre_hz, rate_hz, rate_scale)
        running = {} if before is None else {each.key: each for each in before.channels}
        self.channels = [running.get((channel, centre_hz, rate_hz, rate_scale))
                         or _Channel(channel, centre_hz, rate_hz, rate_scale) for channel in channels]
        filters = [each.filter for each in self.channels]
        # Rates without a common measure would share a transform of many samples: each filter then runs its own.
        shared = math.lcm(*(each.down for each in filters)) <= MAX_SHARED_DOWN
        if shared and not FilterBank.together(filters):
            # They ran apart, and each holds samples of its own: made again, which ``_Missed`` tells.
            self.channels = [_Channel(channel, centre_hz, rate_hz, rate_scale) for channel in channels]
            filters = [each.filter for each in self.channels]
        self._banks = [FilterBank(filters)] if shared else [FilterBank([each]) for each in filters]
        for each in self.channels:
            if each.key not in running:
                each.joined_s = each.held_s

    def process(self, samples: np.ndarray) -> list[np.ndarray]:
        """Each channel's samples, in the channels' order."""
        return [piece for bank in self._banks for piece in bank.process(samples)]


def channel_ratio(rate_hz: float, channel_rate_hz: float) -> tuple[int, int]:
    """(up, down), how a channel asking ``channel_rate_hz`` is resampled
    from samples at ``rate_hz``: exactly at every rate that the receivers
    offer, which a decoder that places its symbols by their count needs,
    otherwise as near as ``dsp.rate_ratio`` comes. Raises ValueError when
    the samples come slower."""
    return exact_ratio(rate_hz, channel_rate_hz, MAX_EXACT_DOWN) or rate_ratio(rate_hz, channel_rate_hz)


def channel_rate(rate_hz: float, channel_rate_hz: float) -> float:
    """The rate that a channel asking ``channel_rate_hz`` comes at from
    samples at ``rate_hz``, as its filter resamples them (``_Channel``).
    Raises ValueError when the samples come slower."""
    up, down = channel_ratio(rate_hz, channel_rate_hz)
    return rate_hz * up / down


def channel_waits(channel: ChannelInput, centre_hz: float, rate_hz: float) -> str | None:
    """Why ``channel`` cannot come from samples at ``centre_hz`` and
    ``rate_hz``, or None."""
    if rate_hz < channel.rate_hz:
        return (f"its channel needs {channel.rate_hz / 1e3:g} kHz of samples: "
                f"the receiver gives {rate_hz / 1e3:g} kHz")
    if abs(channel.frequency_hz - centre_hz) + channel.width_hz / 2 > rate_hz / 2:
        return f"its channel, {mhz_text(channel.frequency_hz)} MHz, lies outside the span"
    return None


def rate_waits(rates: tuple[float, float], taken_input: str, rate_hz: float, source_hz: float) -> str | None:
    """Why a plugin that takes ``rates``, the lowest and the highest, cannot
    decode its input at ``rate_hz``, and what to change, or None: the
    sample rate, ``source_hz``, that the receiver's samples or a channel of
    them come from."""
    low, high = rates
    if low <= rate_hz <= high:
        return None
    needed = " to ".join(dict.fromkeys((_rate(low), _rate(high))))     # one rate, or a range
    if taken_input == "audio":
        return f"it takes {needed}: its input comes at {_rate(rate_hz)}"
    what = "it takes" if taken_input == "receiver" else "its channel needs"
    return f"{what} {needed}: choose another sample rate than {_rate(source_hz)}"


def first_decoded(channels: Iterable[ChannelInput]) -> list[ChannelInput]:
    """Those of a "channels" plugin's ``channels`` within the span that are
    decoded at once: each in turn while its cost still fits within
    ``MAX_DECODED``, one that no longer fits left out alone, so that a
    cheaper one after it is still taken."""
    taken: list[ChannelInput] = []
    left: float = MAX_DECODED
    for channel in channels:
        if channel.cost <= left:
            taken.append(channel)
            left -= channel.cost
    return taken


def held_first(channels: Sequence[ChannelInput], held_hz: Collection[float]) -> tuple[ChannelInput, ...]:
    """A "channels" plugin's ``channels``, those that its receiver was
    reserved for (``Reservation.channels_hz``) first, each part in the
    plugin's order: a channel that the span holds besides never takes the
    place of one that the receiver was tuned for."""
    return tuple(sorted(channels, key=lambda channel: channel.frequency_hz not in held_hz))


def no_channel_why(plugin: Plugin) -> str:
    """Why ``plugin``, of the "channel" input, whose settings give it no
    frequency, waits: in its own words, if it has any."""
    return "its channel's frequency is not set" if plugin.no_channels == NO_CHANNELS else plugin.no_channels


def channels_wait(plugin: Plugin, channels: Sequence[ChannelInput], rate_hz: float) -> str:
    """Why ``plugin``, of the "channels" input, none of whose ``channels``
    lies within samples at ``rate_hz``, cannot decode them."""
    if not channels:
        return plugin.no_channels
    needed_hz = min(channel.rate_hz for channel in channels)
    if rate_hz < needed_hz:
        return (f"its channels need {needed_hz / 1e3:g} kHz of samples: "
                f"the receiver gives {rate_hz / 1e3:g} kHz")
    return "none of its channels lies within the span"


def mhz_text(hz: float) -> str:
    """``hz`` in MHz as the interface writes a frequency (frequency.js,
    formatFrequency): to the hertz, with 3 to 6 decimals, the zeros at the
    end beyond the third dropped: 433.920, 439.9875, 145.12188."""
    whole = round(abs(hz))
    sign = "-" if hz < 0 and whole else ""
    decimals = f"{whole % 1_000_000:06d}"
    decimals = decimals[:3] + decimals[3:].rstrip("0")
    return f"{sign}{whole // 1_000_000}.{decimals}"


def frequency_waits(wanted_hz: float, centre_hz: float, rate_hz: float) -> str | None:
    """Why a receiver plugin that reserves, decoding a span it does not
    hold, cannot decode samples at ``centre_hz`` and ``rate_hz``: its
    frequency lies outside them. None when it lies within."""
    if abs(wanted_hz - centre_hz) > rate_hz / 2:
        return f"{mhz_text(wanted_hz)} MHz lies outside the span"
    return None


@dataclass
class _Queued:
    samples: np.ndarray
    rate_hz: float
    frequency_hz: float     # the receiver's centre in use, or the VFO's frequency for the audio
    rate_scale: float
    time_s: float
    mode: str | None        # the VFO's, for the audio, when the radio gives it
    vfo_hz: float | None = None     # the VFO's frequency, with the receiver's samples, for the VFO's channel
    lost_s: float = 0.0     # the seconds missing before it, those that the queue dropped among them


@dataclass
class _Input:
    """What ``_Missed`` knows of an input: the channel's filter that took
    its latest samples, if any, the seconds missed since its latest block,
    and whether the queue's latest block reached it."""

    made: _Channel | None
    missed_s: float = 0.0
    reached: bool = True


class _Missed:
    """What a run's decoder missed of each of its inputs between two blocks
    of it (``Block.lost_s``): of each channel of a "channels" plugin, by
    its ``ChannelInput``, or, for any other, of its one input, None. The
    seconds missed are added up, rather than taken from the difference of
    two times, so that nothing missed is 0.0 exactly."""

    def __init__(self) -> None:
        self._inputs: dict[ChannelInput | None, _Input] = {}       # those given to the decoder so far
        self._length_s = 0.0        # the latest block's

    def block(self, lost_s: float, length_s: float) -> None:
        """The queue's next block, ``length_s`` long, comes ``lost_s``
        after the one before, which the inputs that it did not reach
        missed whole."""
        for one in self._inputs.values():
            one.missed_s += lost_s if one.reached else lost_s + self._length_s
            one.reached = False
        self._length_s = length_s

    def given(self, channel: ChannelInput | None, made: _Channel | None) -> float:
        """The block reaches the decoder, through the filter ``made`` for a
        channel: what was missed before it."""
        if channel not in self._inputs:
            self._inputs[channel] = _Input(made)
        one = self._reached(self._inputs[channel], made)
        missed_s, one.missed_s = one.missed_s, 0.0
        return missed_s

    def waits(self, channel: ChannelInput | None, made: _Channel | None) -> None:
        """Too short for a sample of this input, the block stays in its
        filter ``made``, which gives it with the next one."""
        if channel in self._inputs:
            self._reached(self._inputs[channel], made)

    def forget(self) -> None:
        """A decoder that carries nothing begins."""
        self._inputs.clear()

    @staticmethod
    def _reached(one: _Input, made: _Channel | None) -> _Input:
        """The block reaches an input through the filter ``made``: one made
        again starts without the samples that the previous one held, one
        missing at least, but with those that waited in the filters it
        joined."""
        if one.made is not None and one.made is not made:
            least_s = 1 / one.made.filter.rate_hz
            one.missed_s += max(one.made.held_s, least_s)
            if made is not None:
                one.missed_s = max(one.missed_s - made.joined_s, least_s)
        one.made, one.reached = made, True
        return one


class PluginRun:
    """One plugin running (module docstring). ``on_change`` is called, from
    the plugin's thread, when its state changes; the radio passes it on to
    its event loop. ``state`` is "running", "waiting" or "stopped", with
    ``why`` for the last two."""

    def __init__(self, plugin: Plugin, settings: Mapping[str, Value], on_change: Callable[[], None],
                 *, clock: Callable[[], float] = time.monotonic, queue_s: float = QUEUE_S,
                 context: Callable[[], Any] = lambda: None, keys: Callable[[], Any] = lambda: None,
                 shift: Callable[[float], float] = lambda frequency_hz: 0.0,
                 wall: Callable[[], float] = time.time, recording: RecordingSource | None = None,
                 plan: Callable[[], Sequence[tuple[int, str]]] = lambda: (),
                 held: Callable[[], Collection[float]] = lambda: ()) -> None:
        """``context`` gives a block's context, read from the plugin's
        thread at each block, and ``keys`` the user's keys, for a plugin
        that takes them; ``shift``, a channel's Doppler shift for its
        frequency, read there too (module docstring); ``plan``, the band
        plan's frequencies that name the plugin, each with its entry's
        name, read there too, for a "channels" plugin; ``held``, the centres
        of those of its channels that its receiver is reserved for, decoded
        first, read there too; ``wall``, the time a
        block without samples is called at; ``recording``, the recording it
        decodes in place of its radio's samples, which it reads in its
        thread as fast as its decoder takes them, then closes."""
        self.plugin = plugin
        self.recording = recording
        self._blocks = None if recording is None else recording.blocks()
        self.ended = False      # it read its recording to its end
        self._clock_s: float | None = None      # the latest block's time, on a recording
        self._channel_iq: ChannelWriter | None = None
        self.channel_iq_stopped: str | None = None     # why its channel's recording was let go: "rate" or "disk"
        # Its decoder's ``Output.record``s in order, until the host takes them: a start and a stop that come
        # before the host's next turn are both kept, and a stop then a start too.
        self.record_asked: collections.deque[bool] = collections.deque()
        self.learned: collections.deque[Any] = collections.deque()      # the keys completed, for the engine to keep
        self._decoder: Decoder | None = None    # the decoder that its thread holds, for ``cancel``
        self._gap = True        # samples were lost, or the channel made again, since the latest written
        self._context = context
        self._keys = keys if plugin.keys else lambda: None
        self._shift = shift
        self._plan = plan
        self._held = held
        self._wall = wall
        self._settings = dict(settings)
        self._on_change = on_change
        self._queue_s = queue_s
        self.results = Results(plugin.entity_s, plugin.messages, plugin.images, name=plugin.name)
        self._clock = clock
        self._reached_s = clock()       # when its decoder was last done with a block, or with its ``idle``
        self.losses = Losses(f"plugin {plugin.id}", LOSSES_REPORT_S, clock, log, behind="the plugin")
        self.lost_s = 0.0       # the input dropped since the start, in seconds
        self._status: tuple[str, str | None] = ("running", None)    # set at once: read from another thread
        self._condition = threading.Condition()
        self._queue: collections.deque[_Queued] = collections.deque()
        self._queued_s = 0.0
        self._stopping = False
        self._settings_changed = False
        self._ticks = 0         # the blocks without samples given so far
        self._dropped: Decoder | None = None    # the decoder dropped that the next one carries from (Decoder)
        self._journal: JournalWriter | None = None
        self.journal_behind = False     # its journal's writer let go, as it could not take more
        self._sinks: dict[str, OutputSink] = {}     # by output's name
        self._deliver: Callable[[OutputSink, Any], None] | None = None
        self._thread = threading.Thread(target=unreported(plugin.unreported)(self._run), name=f"plugin {plugin.id}",
                                        daemon=True)
        self._thread.start()

    @property
    def state(self) -> str:
        return self._status[0]

    @property
    def why(self) -> str | None:
        return self._status[1]

    @property
    def active(self) -> bool:
        """Whether it runs or waits, rather than stopped."""
        return self.state != "stopped"

    def now_s(self, wall_s: float) -> float:
        """The time its entities age on: the wall's, or the latest block's
        on a recording, which it reads faster than it was recorded."""
        if self.recording is None:
            return wall_s
        return wall_s if self._clock_s is None else self._clock_s

    def configure(self, settings: Mapping[str, Value]) -> None:
        """New settings, which a new decoder takes from the next block,
        unless only the one that saves the images changed."""
        with self._condition:
            self._settings = dict(settings)
            self._settings_changed = True

    def withdraw(self, settings: Mapping[str, Value]) -> None:
        """Take out of the results what ``settings`` no longer show
        (``Plugin.still_shown``), whether it runs, waits or stopped."""
        still_shown = self.plugin.still_shown
        if still_shown is not None:
            self.results.withdraw(lambda fields: still_shown(fields, settings))

    def feed(self, samples: np.ndarray, rate_hz: float, frequency_hz: float, time_s: float,
             rate_scale: float = 1.0, mode: str | None = None, vfo_hz: float | None = None,
             lost_s: float = 0.0) -> None:
        """Queue a block, the oldest going when a second waits already; it
        never waits for the plugin. The receiver's samples are complex, with
        the VFO's frequency ``vfo_hz`` for the VFO's channel, the VFO's
        audio real, with the VFO's ``mode``; ``lost_s``, the seconds
        missing between the block fed before and this one. A run on a
        recording takes none."""
        if self.recording is not None:
            return
        length_s = len(samples) / rate_hz
        with self._condition:
            if self._stopping:
                return
            self._queue.append(_Queued(samples, rate_hz, frequency_hz, rate_scale, time_s, mode, vfo_hz, lost_s))
            self._queued_s += length_s
            while self._queued_s > self._queue_s and len(self._queue) > 1:
                dropped = self._queue.popleft()
                dropped_s = len(dropped.samples) / dropped.rate_hz
                self._queued_s -= dropped_s
                self.losses.add(dropped=len(dropped.samples), rate_hz=dropped.rate_hz)
                self.lost_s += dropped_s
                self._queue[0].lost_s += dropped.lost_s + dropped_s     # missing before the next one now
            self._condition.notify()
        with unreported(self.plugin.unreported):
            self.losses.check()

    def save(self, journal: JournalWriter | None) -> None:
        """Hand the frames that come from now on to ``journal``, or to none."""
        with self._condition:
            self._journal = journal
            self.journal_behind = False

    def record_channel(self, writer: ChannelWriter | None) -> None:
        """Hand its channel's samples, as its filter gives them, to
        ``writer`` from the next block, or to none; a writer at another rate
        than the channel's, or that can take no more, is let go, saying why
        (``channel_iq_stopped``), and the run's state changes, so that the
        radio stops it."""
        with self._condition:
            self._channel_iq = writer
            self.channel_iq_stopped = None
            self._gap = True

    def publish(self, sinks: Mapping[str, OutputSink], deliver: Callable[[OutputSink, Any], None]) -> None:
        """Hand the frames that come from now on, written in each output's
        format, to the sinks of those that ``sinks`` name, through
        ``deliver``, which takes them to the sink's event loop; none when
        ``sinks`` is empty."""
        with self._condition:
            self._sinks = dict(sinks)
            self._deliver = deliver

    def stop(self) -> None:
        """Stop after the block it may be decoding; the blocks waiting go;
        its decoders' work in threads of their own is asked to end
        (``Decoder``)."""
        with self._condition:
            self._stopping = True
            self._queue.clear()
            self._queued_s = 0.0
            self._condition.notify()
        self._cancel()

    def _cancel(self) -> None:
        for decoder in (self._decoder, self._dropped):
            cancel = getattr(decoder, "cancel", None)
            if callable(cancel):
                cancel()

    def join(self, timeout_s: float | None = None) -> bool:
        """Wait for its thread to end; returns whether it did."""
        self._thread.join(timeout_s)
        return not self._thread.is_alive()

    def _take(self, wait_s: float | None = None) -> tuple[_Queued | None, Mapping[str, Value], bool] | None:
        """The next block, with the settings and whether they changed since
        the one before; no block once none came within ``wait_s``, as long
        as it takes by default; None once stopped, or its recording read
        whole."""
        with self._condition:
            if self.plugin.input == "none":
                # Called at its rate, without samples, at once as it starts or its settings change.
                self._condition.wait_for(lambda: self._stopping or self._settings_changed,
                                         0.0 if self._ticks == 0 else 1.0 / self.plugin.rates[0])
                self._ticks += 1
                if self._stopping:
                    return None
                changed, self._settings_changed = self._settings_changed, False
                return (_Queued(np.empty(0, dtype=np.float32), self.plugin.rates[0], 0.0, 1.0, self._wall(), None),
                        self._settings, changed)
            if self._blocks is None:
                self._condition.wait_for(lambda: bool(self._queue) or self._stopping, wait_s)
            if self._stopping:
                return None
            if self._blocks is None and not self._queue:
                return None, self._settings, False      # the settings' change stays for the next block
            changed, self._settings_changed = self._settings_changed, False
            settings = self._settings
            if self._blocks is None:
                queued = self._queue.popleft()
                self._queued_s = max(0.0, self._queued_s - len(queued.samples) / queued.rate_hz)
                return queued, settings, changed
        # A recording, read outside the lock, as the disk may be slow.
        assert self.recording is not None
        block = next(self._blocks, None)
        if block is None:
            self.ended = True
            return None
        samples, centre_hz, time_s = block
        self._clock_s = time_s
        return _Queued(samples, self.recording.rate_hz, centre_hz, 1.0, time_s, None), settings, changed

    def _record(self, samples: np.ndarray, rate_hz: float, frequency_hz: float, time_s: float,
                doppler_hz: float | None) -> None:
        """Hand a block of its channel to the writer that records it, if
        any, labelled with ``frequency_hz``: a channel that follows a
        satellite is recorded on its own frequency, the Doppler it followed
        noted beside (recordings.py)."""
        with self._condition:
            writer, joined = self._channel_iq, not self._gap
            self._gap = False
        if writer is None or not len(samples):
            return
        why = None
        if not math.isclose(rate_hz, writer.rate_hz, rel_tol=1e-9):
            why = "rate"
        elif not writer.write(samples.astype("<c8", copy=False).tobytes(), frequency_hz, time_s, joined, doppler_hz):
            why = "disk"
        if why is not None:
            with self._condition:
                if self._channel_iq is writer:
                    self._channel_iq, self.channel_iq_stopped = None, why
            self._on_change()

    def _save(self, output: Output) -> None:
        """Hand the journal's lines of ``output`` to the journal's writer,
        if any, in one batch."""
        with self._condition:
            journal = self._journal
        if journal is None or not output.journal:
            return
        if not journal.write(output.journal):
            with self._condition:
                if self._journal is journal:
                    self._journal, self.journal_behind = None, True
            self._on_change()

    def _publish(self, output: Output) -> None:
        """Write a block's frames in the format of each output that a client
        listens to, and hand them to its sink; a UDP output's sink takes
        the frames themselves, which its session writes on its loop."""
        if not output.frames:
            return
        with self._condition:
            sinks, deliver = self._sinks, self._deliver
        if deliver is None:
            return
        for declared in self.plugin.outputs:
            sink = sinks.get(declared.name)
            if sink is not None and sink.wanted:
                if declared.write is None:
                    deliver(sink, tuple(output.frames))
                    continue
                data = declared.write(output.frames)
                if not isinstance(data, bytes):
                    raise TypeError(f"output {declared.name} wrote {type(data).__name__}, not bytes")
                if data:
                    deliver(sink, data)

    def _keep_output(self, output: Output, time_s: float) -> None:
        """Check ``output``, here, where an error stops this plugin alone,
        not the interfaces' streams, then keep, save and publish it."""
        plugin = self.plugin
        json.dumps([output.entities, output.messages, output.gone, output.cleared,
                    None if output.live is None else output.live.fields,
                    [picture.fields for picture in output.pictures],
                    None if output.live is None or output.live.picture is None
                    else output.live.picture.fields, output.amended], allow_nan=False)
        if (output.live is not None or output.pictures or output.amended) and not plugin.images:
            raise TypeError("a plugin that gives no images returned one")
        _check_journal(output.journal, plugin.journal_parts)
        for fields in output.entities.values():
            if GEOMETRY_FIELD in fields:
                check_geometry(fields[GEOMETRY_FIELD])
        if not isinstance(output.frames, list):
            raise TypeError("an output's frames are a list")
        if output.record is not None and not isinstance(output.record, bool):
            raise TypeError("an output's record is true, false or None")
        if output.dropped is not None:
            _check_dropped(output.dropped)
        if output.learned and not plugin.keys:
            raise TypeError("a plugin that takes no keys returned one")
        self.results.add(output, time_s)
        if self._settings_changed:      # decoded with the settings before those that withdrew the others
            self.withdraw(self._settings)
        self._save(output)
        self._publish(output)
        if output.learned and self.recording is None:
            self.learned.extend(output.learned)
            self._on_change()
        if output.record is not None:
            self.record_asked.append(output.record)
            self._on_change()

    def _drop(self, decoder: Decoder | None, time_s: float) -> None:
        """Drop ``decoder`` while the plugin runs (``Decoder``): deliver
        what its ``finish`` still gives, if it has one, and, for a plugin
        that gives images, show nothing being received until a new one
        decodes; once finished, keep it for the next one's ``carry``, if
        it has one. Always None, the decoder that follows."""
        if decoder is None:
            return None
        finish = getattr(decoder, "finish", None)
        output = finish() if callable(finish) else None
        if output is not None and not isinstance(output, Output):
            raise TypeError(f"a decoder's finish gave {type(output).__name__}, not an Output")
        if callable(getattr(decoder, "carry", None)):
            self._dropped = decoder
        if self.plugin.images:
            output = output or Output()
            output.live = Live({}, None)
        if output is not None:
            self._keep_output(output, time_s)
        return None

    def _idler(self, decoder: Decoder | None) -> Callable[[float, Any], Output | None] | None:
        """The ``idle`` of ``decoder``, or of the one dropped for the next
        one's ``carry``, if it has one (``Decoder``)."""
        if self.recording is not None:
            return None
        idle = getattr(self._dropped if decoder is None else decoder, "idle", None)
        return idle if callable(idle) else None

    def _idle_in_s(self, decoder: Decoder | None) -> float | None:
        """How long until ``_idle`` calls it, unless a block reaches the
        decoder first; None for a decoder without one."""
        if self._idler(decoder) is None:
            return None
        return max(0.0, self._reached_s + IDLE_EVERY_S - self._clock())

    def _idle(self, decoder: Decoder | None, time_s: float) -> None:
        """Call the decoder's ``idle``, if it has one, once no block has
        reached it for ``IDLE_EVERY_S``, and keep what it gives."""
        idle = self._idler(decoder)
        if idle is None or self._clock() - self._reached_s < IDLE_EVERY_S:
            return
        output = idle(time_s, self._context())
        if output is not None:
            self._keep_output(output, time_s)
        self._reached_s = self._clock()

    def _set_state(self, state: str, why: str | None) -> None:
        if (state, why) != self._status:
            self._status = (state, why)
            self._on_change()

    def _run(self) -> None:
        plugin = self.plugin
        decoder: Decoder | None = None
        decoder_rate: float | None = None
        decoder_settings: Mapping[str, Value] = {}
        channel: _Channel | None = None
        filters: _Channels | None = None                # a "channels" plugin's
        missed = _Missed()
        try:
            while (taken := self._take(self._idle_in_s(decoder))) is not None:
                queued, settings, changed = taken
                self._idle(decoder, self._wall() if queued is None else queued.time_s)
                if queued is None:
                    continue
                missed.block(queued.lost_s, len(queued.samples) / queued.rate_hz)
                if queued.lost_s:
                    self._gap = True
                if changed and _decoded(plugin, settings) != _decoded(plugin, decoder_settings):
                    decoder = self._drop(decoder, queued.time_s)    # made again for the new settings
                samples, rate_hz, frequency_hz = queued.samples, queued.rate_hz, queued.frequency_hz
                taken_input = plugin.input_for(settings)
                if taken_input != "none" and (taken_input == "audio") == np.iscomplexobj(samples):
                    continue        # queued before its input changed
                # A "channels" plugin's: each channel's samples, their rate and their frequency, and its filter.
                pieces: list[tuple[np.ndarray, float, float, ChannelInput | None, _Channel | None]] | None = None
                if taken_input != "channels":
                    filters = None
                if taken_input not in ("channel", "vfo"):
                    channel = None
                if taken_input == "channels":
                    wanted_all = held_first(plugin.channels_for(settings, self._plan()), self._held())
                    within = first_decoded(one for one in wanted_all
                                           if channel_waits(one, frequency_hz, rate_hz) is None)
                    if not within:
                        filters = None
                        self._set_state("waiting", channels_wait(plugin, wanted_all, rate_hz))
                        continue
                    if filters is None or filters.key != (tuple(within), frequency_hz, rate_hz, queued.rate_scale):
                        filters = _Channels(within, frequency_hz, rate_hz, queued.rate_scale, filters)
                    for made, one in zip(filters.channels, within):
                        made.follow(self._shift(one.frequency_hz))
                    pieces = [(piece, made.rate_hz, one.frequency_hz, one, made)
                              for piece, made, one in zip(filters.process(samples), filters.channels, within)]
                    if not plugin.several_rates:
                        rate_hz = filters.channels[0].rate_hz
                elif taken_input == "channel":
                    assert plugin.channel is not None
                    wanted = plugin.channel(settings)
                    why = no_channel_why(plugin) if wanted is None else channel_waits(
                        wanted, frequency_hz, rate_hz)
                    if why is not None:
                        channel = None
                        self._set_state("waiting", why)
                        continue
                    assert wanted is not None
                    if channel is None or channel.key != (wanted, frequency_hz, rate_hz, queued.rate_scale):
                        channel, self._gap = _Channel(wanted, frequency_hz, rate_hz, queued.rate_scale), True
                    shift_hz = self._shift(wanted.frequency_hz)
                    channel.follow(shift_hz)
                    samples = channel.filter.process(samples)
                    rate_hz, frequency_hz = channel.rate_hz, wanted.frequency_hz
                    self._record(samples, rate_hz, frequency_hz, queued.time_s - channel.held_s, shift_hz or None)
                elif taken_input == "vfo":
                    # The VFO's channel: the filter made at 0 Hz, then shifted to the VFO wherever it moves.
                    assert plugin.vfo_channel is not None
                    shape = plugin.vfo_channel(settings)
                    vfo_hz = frequency_hz if queued.vfo_hz is None else queued.vfo_hz
                    why = channel_waits(replace(shape, frequency_hz=shape.frequency_hz + vfo_hz), frequency_hz,
                                        rate_hz)
                    if why is not None:
                        channel = None
                        self._set_state("waiting", why.replace("its channel", "the VFO's channel"))
                        continue
                    if channel is None or channel.key != (shape, frequency_hz, rate_hz, queued.rate_scale):
                        channel, self._gap = _Channel(shape, frequency_hz, rate_hz, queued.rate_scale), True
                    channel.follow(vfo_hz)
                    samples = channel.filter.process(samples)
                    rate_hz, frequency_hz = channel.rate_hz, shape.frequency_hz + vfo_hz
                    self._record(samples, rate_hz, frequency_hz, queued.time_s - channel.held_s, None)
                elif taken_input == "audio":
                    if plugin.modes and queued.mode not in plugin.modes:
                        decoder = self._drop(decoder, queued.time_s)
                        modes = ", ".join(plugin.modes[:-1]) + " or " if len(plugin.modes) > 1 else ""
                        self._set_state("waiting", f"it decodes {modes}{plugin.modes[-1]}: "
                                                   f"the VFO is in {queued.mode}")
                        continue
                    samples = samples.astype(np.float32) / 32768.0
                elif plugin.reserve is not None:
                    # Released, or never reserved: it decodes the span while it holds its frequency.
                    try:
                        why = frequency_waits(plugin.reserve(settings).centre_hz, frequency_hz, rate_hz)
                    except ValueError as error:     # its settings give no frequency yet
                        why = str(error)
                    if why is not None:
                        decoder = self._drop(decoder, queued.time_s)
                        self._set_state("waiting", why)
                        continue
                why = None if taken_input == "none" or plugin.several_rates else rate_waits(
                    plugin.rates, taken_input, rate_hz, queued.rate_hz)
                if why is not None:
                    decoder = self._drop(decoder, queued.time_s)
                    self._set_state("waiting", why)
                    continue
                if decoder is not None and rate_hz != decoder_rate:
                    decoder = self._drop(decoder, queued.time_s)
                if decoder is None:
                    decoder, decoder_rate, decoder_settings = plugin.make(rate_hz, settings), rate_hz, settings
                    self._decoder = decoder
                    if self._dropped is not None:
                        decoder.carry(self._dropped)    # type: ignore[attr-defined]  # as the one dropped has
                        self._dropped = None
                    else:
                        missed.forget()
                if pieces is None:
                    if not len(samples) and taken_input != "none":
                        missed.waits(None, channel)
                        self._set_state("running", None)        # nothing to decode in this block
                        continue
                    pieces = [(samples, rate_hz, frequency_hz, None, channel)]
                waits: Waiting | None = None
                outputs: list[Output] = []
                for piece, piece_rate_hz, piece_hz, piece_channel, made in pieces:
                    if not len(piece) and taken_input != "none":
                        missed.waits(piece_channel, made)
                        continue        # nothing of this channel in this block
                    lost_s = missed.given(piece_channel, made)
                    time_s = queued.time_s - (0.0 if made is None else made.held_s)
                    try:
                        output = decoder.process(Block(piece, piece_rate_hz, piece_hz, time_s, queued.mode,
                                                       self._context(), self.recording is not None, piece_channel,
                                                       queued.rate_scale, self._keys(),
                                                       lost_s if self.recording is None else 0.0))
                    except Waiting as waiting:
                        waits = waiting
                        continue
                    if output is not None:
                        outputs.append(output)
                self._set_state(*(("running", None) if waits is None else ("waiting", str(waits)[:MAX_WHY])))
                for output in outputs:
                    self._keep_output(output, queued.time_s)
                self._reached_s = self._clock()
            if self.ended:
                # Its recording read whole: what its decoder still holds, then it stops, its results kept.
                self._drop(decoder, self._clock_s if self._clock_s is not None else self._wall())
                self._set_state("stopped", RECORDING_ENDED)
        except Exception as error:
            # Its message may quote what was received (plugins.md).
            if plugin.family == "private" or plugin.private_errors:
                log.error("plugin %s stopped (%s at %s)", plugin.id, type(error).__name__, _code_lines(error))
                text = type(error).__name__
            else:
                log.exception("plugin %s stopped", plugin.id)
                text = f"{type(error).__name__}: {error}" if str(error) else type(error).__name__
            self._set_state("stopped", text[:MAX_WHY])
        finally:
            self._decoder = decoder
            self._cancel()
            self.losses.check(flush=True)
            if self.recording is not None:
                self.recording.close()


def _decoded(plugin: Plugin, settings: Mapping[str, Value]) -> dict[str, Value]:
    """The settings that a plugin's decoder reads: all but the one that
    saves its images, which the host alone reads."""
    return {key: value for key, value in settings.items() if key != plugin.save_images}


def _code_lines(error: BaseException) -> str:
    """Where ``error`` was raised, the files' names, lines and functions
    alone, without its message or the values in play."""
    frames = traceback.extract_tb(error.__traceback__)
    return ", ".join(f"{frame.filename.rsplit('/', 1)[-1]}:{frame.lineno} in {frame.name}" for frame in frames)


def _pixels(pixels: object, what: str) -> np.ndarray:
    """``pixels`` as rows of RGB bytes (rows, width, 3), or of grey ones
    (rows, width); raises TypeError for anything else."""
    array = np.asarray(pixels)
    if array.ndim not in (2, 3) or array.shape[2:] not in ((), (3,)) or not len(array) <= pngfile.MAX_SIDE \
            or not 0 < array.shape[1] <= pngfile.MAX_SIDE or not (array.dtype == np.uint8 or not len(array)):
        raise TypeError(f"{what}'s pixels are rows of RGB or grey bytes, 1 to {pngfile.MAX_SIDE} a side")
    return array.astype(np.uint8, copy=False)


def _views(picture: Picture, size: tuple[int, int]) -> dict[str, np.ndarray]:
    """A picture's other views, each RGB or grey bytes of its first view's
    ``size``, named apart from it and from each other within
    ``VIEW_NAME_MAX`` characters, a small letter then small letters and digits; raises
    TypeError for anything else."""
    if not isinstance(picture.views, dict) or not isinstance(picture.view, str) \
            or (picture.views and not _VIEW_NAME.fullmatch(picture.view)) or picture.view in _OWN_VIEWS:
        raise TypeError("an image's views are named pixels beside its first view's name")
    views: dict[str, np.ndarray] = {}
    for name, pixels in picture.views.items():
        array = np.asarray(pixels)
        if not (isinstance(name, str) and _VIEW_NAME.fullmatch(name)) or name in (picture.view, *_OWN_VIEWS) \
                or array.dtype != np.uint8 or array.shape[:2] != size or array.ndim not in (2, 3) \
                or (array.ndim == 3 and array.shape[2] != 3):
            raise TypeError("an image's other view is RGB or grey bytes of its size, under a name of its own")
        views[name] = array
    return views


def _overlay(picture: Picture, size: tuple[int, int]) -> tuple[np.ndarray | None, tuple[int, int, int] | None]:
    """A picture's overlay, grey bytes of its first view's ``size``, or
    None, and the colour in which its first view's file draws it, three
    bytes, or None; raises TypeError for anything else."""
    colour = picture.overlay_rgb
    if colour is not None and not (isinstance(colour, tuple) and len(colour) == 3
                                   and all(isinstance(each, int) and not isinstance(each, bool) and 0 <= each <= 255
                                           for each in colour)):
        raise TypeError("an image's overlay's colour is three bytes")
    if picture.overlay is None:
        return None, colour
    array = np.asarray(picture.overlay)
    if array.dtype != np.uint8 or array.ndim != 2 or array.shape != size:
        raise TypeError("an image's overlay is grey bytes of its size")
    return array, colour


def _mesh(picture: Picture, size: tuple[int, int]) -> dict[str, list[float | None]] | None:
    """A picture's mesh as the ``plugin_image`` message gives it, its
    points row after row, each degree rounded to 1e-4 and null where it
    shows no ground, or None without one; raises TypeError for a mesh
    that does not fit the image of ``size``."""
    mesh = picture.mesh
    if mesh is None:
        return None
    if not isinstance(mesh, Mesh):
        raise TypeError("an image's mesh is a Mesh")
    height, width = size
    axes = []
    for values, length in ((mesh.rows, height), (mesh.columns, width)):
        array = np.asarray(values, float)
        if array.ndim != 1 or len(array) < 2 or not np.all(np.isfinite(array)) or array[0] != 0 \
                or array[-1] != length - 1 or np.any(np.diff(array) <= 0):
            raise TypeError("an image's mesh's rows and columns grow from its first to its last")
        axes.append(array)
    rows, columns = axes
    shape = (len(rows), len(columns))
    latitude = np.asarray(mesh.latitude, float)
    longitude = np.asarray(mesh.longitude, float)
    if latitude.size > MESH_POINTS_MAX or latitude.shape != shape or longitude.shape != shape \
            or not np.array_equal(np.isnan(latitude), np.isnan(longitude)) \
            or np.any(np.isinf(latitude)) or np.any(np.isinf(longitude)) \
            or np.nanmax(np.abs(latitude), initial=0) > 90 or np.nanmax(np.abs(longitude), initial=0) > 180:
        raise TypeError("an image's mesh is a latitude and a longitude at each of its points")

    def listed(array: np.ndarray, digits: int) -> list[float | None]:
        return [None if math.isnan(value) else round(value, digits) for value in array.ravel().tolist()]

    return {"rows": listed(rows, 2), "columns": listed(columns, 2),
            "latitude": listed(latitude, 4), "longitude": listed(longitude, 4)}


def _averages(length: int, shorter: int) -> np.ndarray:
    """The weights (shorter, length) that average ``length`` pixels down to
    ``shorter``, each over the stretch that it covers."""
    edges = np.arange(shorter + 1) * (length / shorter)
    pixels = np.arange(length)
    covered = np.minimum(edges[1:, None], pixels + 1) - np.maximum(edges[:-1, None], pixels)
    return (np.clip(covered, 0, None) * (shorter / length)).astype(np.float32)


def _thumbnail(pixels: np.ndarray) -> np.ndarray | None:
    """``pixels``, RGB or grey, averaged down to ``THUMBNAIL_SIDE`` on their
    longest side, or None where they are no larger."""
    height, width = pixels.shape[:2]
    longest = max(height, width)
    if longest <= THUMBNAIL_SIDE:
        return None
    rows, columns = (max(1, round(side * THUMBNAIL_SIDE / longest)) for side in (height, width))
    small = np.empty((rows, *pixels.shape[1:]), np.float32)
    for n, weights in enumerate(_averages(height, rows)):      # a row at a time: the whole in floats would be heavy
        [covered] = np.nonzero(weights)
        small[n] = np.tensordot(weights[covered], pixels[covered[0]:covered[-1] + 1].astype(np.float32), 1)
    across = np.einsum("cw,rw...->rc...", _averages(width, columns), small, optimize=True)
    return np.clip(np.rint(across), 0, 255).astype(np.uint8)


def _image_bytes(image: Mapping[str, Any]) -> int:
    return (len(image["png"]) + sum(len(png) for png in image["views"].values())
            + len(image["overlay"] or b"") + len(image["png_saved"] or b"") + len(image["thumbnail"] or b""))


def _check_journal(lines: object, parts: tuple[str, ...] = ()) -> None:
    """Raise TypeError unless ``lines`` are a journal's: a list of a finite
    time and a text each, and one of ``parts`` for a journal in parts."""
    if not isinstance(lines, list) or not all(
            isinstance(line, tuple) and len(line) == (3 if parts else 2) and isinstance(line[1], str)
            and isinstance(line[0], (int, float)) and not isinstance(line[0], bool) and math.isfinite(line[0])
            and (not parts or line[2] in parts)
            for line in lines):
        raise TypeError("a journal's lines are each a finite time and a text"
                        + (", and one of its parts" if parts else ""))


def _check_dropped(dropped: object) -> None:
    """Raise TypeError unless ``dropped`` is an output's count of the
    messages dropped and of those checked, whole numbers, the first at
    most the second."""
    if (not isinstance(dropped, tuple) or len(dropped) != 2
            or not all(isinstance(count, int) and not isinstance(count, bool) for count in dropped)
            or not 0 <= dropped[0] <= dropped[1]):
        raise TypeError("an output's dropped are the messages dropped and those checked")


def check_geometry(shapes: object) -> None:
    """Raise TypeError unless ``shapes`` are an entity's geometry
    (``GEOMETRY_FIELD``): at most ``GEOMETRY_SHAPES_MAX`` shapes, each a
    kind of ``GEOMETRY_KINDS`` and its points, as many as the kind takes
    and at most ``GEOMETRY_POINTS_MAX``, each a finite latitude within
    ±90° and a finite longitude within ±180°."""
    if not isinstance(shapes, list) or len(shapes) > GEOMETRY_SHAPES_MAX:
        raise TypeError(f"an entity's geometry is a list of {GEOMETRY_SHAPES_MAX} shapes at most")
    for shape in shapes:
        if not isinstance(shape, dict) or set(shape) != {"kind", "points"} or shape["kind"] not in GEOMETRY_KINDS:
            raise TypeError("a shape of an entity's geometry is a kind, line or area, and its points")
        points = shape["points"]
        if (not isinstance(points, list) or not GEOMETRY_KINDS[shape["kind"]] <= len(points) <= GEOMETRY_POINTS_MAX
                or not all(_coordinates(point) for point in points)):
            raise TypeError(f"a shape's points are {GEOMETRY_POINTS_MAX} at most, as many as its kind takes, "
                            "each a latitude and a longitude")


def _coordinates(point: object) -> bool:
    """Whether ``point`` is a finite latitude within ±90° and a finite
    longitude within ±180°."""
    return (isinstance(point, list) and len(point) == 2
            and all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
                    for value in point)
            and abs(point[0]) <= 90 and abs(point[1]) <= 180)


def _rate(rate_hz: float) -> str:
    """A rate as the plugins' states write it."""
    if rate_hz >= 1e6:
        return f"{rate_hz / 1e6:g} MS/s"
    return f"{rate_hz / 1e3:g} kS/s"
