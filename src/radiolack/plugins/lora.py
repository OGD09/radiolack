"""LoRa, the tenth plugin (docs/design/plugins.md, LoRa): the frames that
LoRa's chirps carry, on the known channels of the formats ticked and on one
free channel whose frequency, bandwidth and spreading factor the user
types.

Each channel within the span comes at twice its bandwidth (the core's
``channels``, each at its own rate), and ``lora_phy.Receiver`` finds its
frames, every spreading factor from 7 to 12 on a known channel, the one
typed on the free channel; a payload whose CRC fails is dropped there, and a
frame without one that lost samples cut (``Block.lost_s``). The receivers go
on when a setting changes, with the frames under way. The
frame's format shows in its sync word and its first bytes
(``format_of``):

- LoRa APRS, 0x12 and the bytes ``<``, 0xFF, 0x01: the packet as TNC2
  writes it, read (``packet_of``) into an ``ax25.Packet``, which APRS's
  reader reads (``aprs.Stations``), without starting APRS: one entity per
  station, object or item, as APRS's tab shows them, and a message per
  packet;
- Meshtastic, 0x2B, while its box is ticked: its header in the clear and,
  under its default channel's published key while that box is ticked too,
  what it says (``meshtastic``): an entity per node, by its number, and a
  message per packet, "encrypted" where no key reads it, one that other
  nodes repeat told once, its frames counted;
- LoRaWAN, 0x34, while its box is ticked (``lorawan``): an entity per
  device, by its address or, once its keys read it, by the name that the
  user gave it, and a message per frame, "encrypted" where no key reads it;
  its networks' downlinks, whose chirps are inverted, are sought too then,
  on its channels and the free one;
- anything else, or a LoRa APRS frame that does not read, raw: one entity
  per channel, settings and sync word, its frames counted, and a message
  per frame, its bytes in hexadecimal.

A frame of Meshtastic or LoRaWAN, while its format is not ticked, shows raw
on the free channel alone: elsewhere it is left out. One without a CRC,
which may carry wrong bytes, is kept only with a known sync word, and its
message says so.

The band plan names the known channels (``decoder: "lora"``), an entry's
name saying its format. The channels are decoded in this order, up to the
core's bound: LoRa APRS's, the free one, Meshtastic's, a national use's
after the others of its format, then LoRaWAN's in the band plan's order.

The receiver may be reserved for it (``_reservation``): Band chooses
which band's channels it tunes to, among those where the band plan in use
names LoRa or where the free channel lies.

Its saved journal has a line per frame, the repeats included
(``journal_line``): its format, frequency, settings and SNR, then its sender
and what it says, or LoRa APRS's raw TNC2 line. Its local outputs are KISS,
LoRa APRS's frames alone, those without a CRC left out, as AX.25's for the
programs that read APRS's (``kiss``), whose own frames ``transmit.request``
refuses, and JSON, an object per frame of every format (``json_line``). What
a key decrypts is in the clear in the journal and in JSON.

An error of the plugin is logged and shown by its type and code lines
alone, as the private family's (``Plugin.private_errors``), and nothing
that it receives goes in the log: a frame that KISS cannot carry is counted
there, no more.
"""

from __future__ import annotations

import json
import logging
import math
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any

from . import aprs, ax25, lorasend, lorawan, meshtastic
from .core import (Block, ChannelInput, LocalOutput, Output, Plugin, Reservation, Setting, TransmitFunction,
                   TransmitPart, Value, first_decoded, mhz_text)
from .lora_phy import OVERSAMPLING, SPREADING_FACTORS, Frame, Receiver
from .lorakeys import Keys
from .pagers import LAW, PRIVATE

log = logging.getLogger(__name__)

ID = "lora"
LORA_APRS, MESHTASTIC, LORAWAN, OTHER = "lora_aprs", "meshtastic", "lorawan", "other"      # the formats: the groups
GROUPS = ((LORA_APRS, "LoRa APRS"), (MESHTASTIC, "Meshtastic"), (LORAWAN, "LoRaWAN"), (OTHER, "Other"))
FORMAT_NAMES = dict(GROUPS)

APRS_SYNC_WORD = 0x12
APRS_PREFIX = b"<\xff\x01"
KNOWN_SYNC_WORDS = frozenset({APRS_SYNC_WORD, meshtastic.SYNC_WORD, lorawan.SYNC_WORD})
# The private formats', left out of the known channels while their format is not ticked.
PRIVATE_SYNC_WORDS = frozenset({meshtastic.SYNC_WORD, lorawan.SYNC_WORD})

APRS_BANDWIDTH_HZ = 125_000.0
CHANNEL_WIDTH = 1.12            # a channel's width over its bandwidth: the carriers' offsets, and the filter's edge
LOWEST_BANDWIDTH_HZ, HIGHEST_BANDWIDTH_HZ = 62_500.0, 500_000.0
HIGHEST_HZ = 10_500_000_000     # the band plan's end
FREE_LABEL = "Free"
NATIONAL_USE = "national use"   # what the band plans' entries say of a country's own frequency
NO_CHANNELS = "no channel to decode: tick a format, or type the free channel's Frequency, in its settings"

KISS_PORT, JSON_PORT = 8002, 8439
LOG_EVERY_S = 60.0              # what KISS leaves out, logged at most this often

MESH_SHAPE = "square"           # a node's on the map (web/shapes.js)
# What a node may no longer have: a rounded position's fields, once it sends a finer one, and that it came through the
# internet alone, once the antenna hears it.
MESH_PASSING = (*meshtastic.ROUNDED, "outlined", "heard")
STATION_S = 3600.0              # a station leaves an hour after its latest frame
MESSAGES = 1_000
KEPT_RAW = 1_000                # the raw frames' settings whose counts it keeps, at most
IDLE_S = 10.0                   # a channel without samples for this long starts again
EXACT_S = 1e-3                  # a recording's block farther than this from the previous one's end follows a hole
MAX_ADDRESSES = 10              # a packet's, as AX.25's: a destination, a source and eight digipeaters
_ADDRESS = re.compile(r"([A-Z0-9]{1,9}(?:-[A-Z0-9]{1,2})?)(\*?)")
_SSID = re.compile(r"([A-Z0-9]+)-([1-9]|1[0-5])")

APRS = Setting(LORA_APRS, "LoRa APRS", "bool", True, group="Formats")
MESH = Setting(MESHTASTIC, "Meshtastic", "bool", False, group=PRIVATE)
MESH_DEFAULT = Setting("meshtastic_default", "Its default channel, whose key is public", "bool", False, group=PRIVATE)
WAN = Setting(LORAWAN, "LoRaWAN", "bool", False, group=PRIVATE)
FREE_FREQUENCY = Setting("free_hz", "Frequency", "number", 0, low=0, high=HIGHEST_HZ, integer=True,
                         group="Free channel", hint="Off")
FREE_BANDWIDTH = Setting("free_bandwidth", "Bandwidth", "choice", "125", group="Free channel",
                         options=(("62.5", "62.5 kHz"), ("125", "125 kHz"), ("250", "250 kHz"), ("500", "500 kHz")))
FREE_SPREADING = Setting("free_spreading", "Spreading factor", "choice", "12", group="Free channel",
                         options=tuple((str(each), str(each)) for each in SPREADING_FACTORS))
# The bands where a reserved receiver may be tuned, their edges in hertz around the frequencies that LoRa takes
# there in any region: every LoRa entry of every band plan lies in one (tests/test_lora.py). Band offers those of the
# plan in use. From 902 to 928 MHz they are narrow, so that an RTL-SDR holds the first channels of any: countries share
# neither their frequencies nor their edges there, and one receiver hears one country's. No edge parts the eight
# uplinks that a LoRaWAN network uses, nor a pair of AS923's.
BANDS = (("433", "433 MHz", 432_000_000, 436_000_000), ("440", "440 MHz", 438_000_000, 440_000_000),
         ("470", "470 MHz", 470_000_000, 483_000_000), ("486", "486 MHz", 483_000_001, 510_000_000),
         ("865", "865 MHz", 864_000_000, 867_500_000),
         ("868", "868 MHz", 867_500_001, 870_000_000), ("903", "903 MHz", 902_000_000, 905_400_000),
         ("907", "907 MHz", 905_400_001, 909_000_000), ("912", "912 MHz", 909_000_001, 916_500_000),
         ("918", "918 MHz", 916_500_001, 918_900_000), ("920", "920 MHz", 918_900_001, 921_700_000),
         ("923", "923 MHz", 921_700_001, 928_000_000))
AUTOMATIC = "automatic"
BAND = Setting("band", "Band", "choice", AUTOMATIC, group="Reserved receiver",
               options=((AUTOMATIC, "Automatic"), *((value, name) for value, name, _, _ in BANDS)))
SETTINGS = (APRS, MESH, MESH_DEFAULT, WAN, FREE_FREQUENCY, FREE_BANDWIDTH, FREE_SPREADING, BAND)

# The rates of a reserved receiver, AIS's: an RTL-SDR's 1.024 MS/s, then those that other receivers start at. The
# channels lie within RESERVED_SHARE of half the span, out of the receiver's own filter at its edges, and
# RESERVED_GUARD_HZ at least from its centre, whose DC line would otherwise fall in one; LEAST_GUARD_HZ between two
# neighbours too near for more, LoRaWAN's, 200 kHz apart.
RESERVED_RATES_HZ = (1_024_000.0, 1_200_000.0, 1_400_000.0, 1_800_000.0, 2_000_000.0, 2_048_000.0, 2_400_000.0,
                     2_500_000.0, 3_000_000.0, 6_000_000.0)
RESERVED_SHARE = 0.65
RESERVED_GUARD_HZ = 50_000.0
LEAST_GUARD_HZ = 25_000.0
# How many of the six channels decoded at once each counts for, LoRa APRS's, 125 kHz wide at every spreading factor,
# for one: set so that the costliest sets let in, as measured, take under half a core at 8 MS/s
# (docs/design/plugins.md, LoRa's spike's result). Meshtastic's is twice as wide, and LoRaWAN's is heard both ways:
# Meshtastic's and three of LoRaWAN's, 868 MHz's default ones, fit, five of LoRaWAN's do not. The free channel seeks
# one spreading factor alone, and costs no more than LoRa APRS's up to 250 kHz, both ways included.
COSTS = {FORMAT_NAMES[MESHTASTIC]: 2.0, FORMAT_NAMES[LORAWAN]: 1.3}
FREE_WIDE_HZ, FREE_WIDE_COST = 250_000.0, 2.0
WAN_REACH_HZ = 1_100_000.0      # LoRaWAN's many channels held no farther from the centre: an RTL-SDR's 2.4 MS/s


def channel(frequency_hz: float, bandwidth_hz: float, label: str) -> ChannelInput:
    """A LoRa channel as the core filters it, counted among those decoded
    at once by what it costs (``COSTS``)."""
    cost = FREE_WIDE_COST if label == FREE_LABEL and bandwidth_hz > FREE_WIDE_HZ else COSTS.get(label, 1.0)
    return ChannelInput(float(frequency_hz), CHANNEL_WIDTH * bandwidth_hz, OVERSAMPLING * bandwidth_hz, label=label,
                        cost=cost)


def free_channel(settings: Mapping[str, Value]) -> tuple[float, float, int] | None:
    """The free channel's frequency, bandwidth and spreading factor, None
    while no frequency is typed."""
    frequency_hz = float(settings.get(FREE_FREQUENCY.key, 0))
    if frequency_hz <= 0:
        return None
    return (frequency_hz, 1e3 * float(settings.get(FREE_BANDWIDTH.key, FREE_BANDWIDTH.default)),
            int(settings.get(FREE_SPREADING.key, FREE_SPREADING.default)))


def _channels(settings: Mapping[str, Value], planned: Sequence[tuple[int, str]]) -> tuple[ChannelInput, ...]:
    """Its channels, those to decode first, first (module docstring). The
    free channel on a known one, at its bandwidth, is that one, which
    seeks every spreading factor."""
    channels: dict[tuple[float, float], ChannelInput] = {}

    def add(ticked: Setting, named: str, bandwidth_hz: float) -> None:
        if settings.get(ticked.key, ticked.default):
            for frequency_hz, name in sorted(planned, key=lambda one: NATIONAL_USE in one[1]):
                if named in name:
                    channels[frequency_hz, bandwidth_hz] = channel(frequency_hz, bandwidth_hz, FORMAT_NAMES[ticked.key])

    add(APRS, "APRS", APRS_BANDWIDTH_HZ)
    free = free_channel(settings)
    if free is not None:
        frequency_hz, bandwidth_hz, _ = free
        channels.setdefault((frequency_hz, bandwidth_hz), channel(frequency_hz, bandwidth_hz, FREE_LABEL))
    add(MESH, FORMAT_NAMES[MESHTASTIC], meshtastic.BANDWIDTH_HZ)
    add(WAN, FORMAT_NAMES[LORAWAN], lorawan.BANDWIDTH_HZ)
    if free is not None and settings.get(WAN.key, WAN.default):
        taken = channels[free[:2]]
        if taken.label not in (FREE_LABEL, FORMAT_NAMES[LORAWAN]):      # heard both ways then (``_listen``)
            channels[free[:2]] = replace(taken, cost=taken.cost * COSTS[FORMAT_NAMES[LORAWAN]])
    return tuple(channels.values())


def _band_of(frequency_hz: float) -> str | None:
    """The band of ``BANDS`` where a frequency lies, or None."""
    return next((value for value, _, low, high in BANDS if low <= frequency_hz <= high), None)


def _offered(settings: Mapping[str, Value], planned: Sequence[tuple[int, str]]) -> dict[str, tuple[str, ...]]:
    """The bands that Band offers: those where the band plan in use names a
    LoRa frequency, its format ticked or not, or where the free channel
    lies."""
    free = free_channel(settings)
    held = {_band_of(frequency_hz) for frequency_hz in
            (*(frequency_hz for frequency_hz, _ in planned), *(() if free is None else (free[0],)))}
    return {BAND.key: (AUTOMATIC, *(value for value, _, _, _ in BANDS if value in held))}


def _centre(channels: Sequence[ChannelInput]) -> tuple[float, float]:
    """Where a receiver that holds ``channels`` is centred, and how far
    from there their farthest edge lies: above them all, between two or
    below them all, ``RESERVED_GUARD_HZ`` at least from each one's edges,
    or in the middle of a gap that leaves ``LEAST_GUARD_HZ``, wherever that
    reach is the shortest."""
    edges = sorted((each.frequency_hz - each.width_hz / 2, each.frequency_hz + each.width_hz / 2) for each in channels)
    lowest, highest = edges[0][0], max(high for _, high in edges)
    centres = [highest + RESERVED_GUARD_HZ, lowest - RESERVED_GUARD_HZ]
    reached = edges[0][1]
    for low, high in edges[1:]:
        guard_hz = min(RESERVED_GUARD_HZ, (low - reached) / 2)
        if guard_hz >= LEAST_GUARD_HZ:
            # Within the gap, as near the middle of them all as the guard lets it.
            centres.append(min(max((lowest + highest) / 2, reached + guard_hz), low - guard_hz))
        reached = max(reached, high)
    return min(((centre, max(highest - centre, centre - lowest)) for centre in centres), key=lambda one: one[1])


def _held(channels: Sequence[ChannelInput]) -> tuple[ChannelInput, ...]:
    """Those of a band's channels that a receiver is reserved for: the
    first that are decoded at once (``core.first_decoded``), leaving out
    LoRaWAN's that would take the farthest edge beyond ``WAN_REACH_HZ``, as
    other countries' lie nearer."""
    held: tuple[ChannelInput, ...] = ()
    for each in channels:
        if held and each.label == FORMAT_NAMES[LORAWAN] and _centre((*held, each))[1] > WAN_REACH_HZ:
            continue
        held = tuple(first_decoded((*held, each)))
    return held


def _reservation(settings: Mapping[str, Value], planned: Sequence[tuple[int, str]]) -> Reservation:
    """Where a receiver reserved for it tunes: the channels of the band
    that Band chooses, Automatic taking its first channel's, LoRa APRS's
    while it is ticked, else the free channel's, else Meshtastic's, else
    LoRaWAN's, alone where no band of ``BANDS`` holds it (``_held``);
    centred clear of its DC (``_centre``), at the lowest of
    ``RESERVED_RATES_HZ`` that holds them, or else the highest that the
    receiver takes, the tab then saying how many lie beyond it. Raises
    ValueError, saying why, while its settings and the band plan give it no
    channel there."""
    channels = _channels(settings, planned)
    if not channels:
        raise ValueError(f"LoRa cannot reserve the receiver: {NO_CHANNELS}")
    chosen = str(settings.get(BAND.key, BAND.default))
    band = _band_of(channels[0].frequency_hz) if chosen == AUTOMATIC else chosen
    if band is None:
        held, label = channels[:1], f"{mhz_text(channels[0].frequency_hz)} MHz"
    else:
        held = _held([each for each in channels if _band_of(each.frequency_hz) == band])
        label = dict(BAND.options)[band]
        if not held:
            raise ValueError(f"LoRa cannot reserve the receiver: no channel to decode at {label}: choose another Band "
                             "in its settings")
    centre_hz, reach_hz = _centre(held)
    needed_hz = 2 * reach_hz / RESERVED_SHARE
    rates = (*(rate_hz for rate_hz in RESERVED_RATES_HZ if rate_hz >= needed_hz),
             *(rate_hz for rate_hz in reversed(RESERVED_RATES_HZ) if rate_hz < needed_hz))
    return Reservation(centre_hz, rates, 2 * reach_hz, label=label, channels_hz=tuple(each.frequency_hz for each in held))


def packet_of(text: bytes) -> ax25.Packet | None:
    """The packet that LoRa APRS's ``text``, its prefix left out, writes as
    TNC2 does, ``SOURCE>DESTINATION,PATH:INFORMATION``, or None where it
    does not. An address in small letters reads as in capitals; a call sign
    that AX.25 cannot carry, longer or with letters in its SSID, stays whole
    in its address's call sign; a digipeater before the latest one marked
    has repeated the packet too."""
    head, colon, information = text.partition(b":")
    source, arrow, rest = head.decode("ascii", errors="replace").upper().partition(">")
    fields = [source, *rest.split(",")]
    if not colon or not arrow or len(fields) > MAX_ADDRESSES:
        return None
    found = [_ADDRESS.fullmatch(each) for each in fields]
    if not all(found) or found[0][2] or found[1][2]:
        return None
    repeated = max((index for index, each in enumerate(found) if each[2]), default=0)
    addresses = []
    for index, each in enumerate(found):
        ssid = _SSID.fullmatch(each[1])
        call_sign, number = (ssid[1], int(ssid[2])) if ssid else (each[1], 0)
        addresses.append(ax25.Address(call_sign, number, 2 <= index <= repeated))
    return ax25.Packet(addresses[1], addresses[0], tuple(addresses[2:]), information)


@dataclass(frozen=True)
class Heard:
    """A frame as the local outputs take it: its JSON output's ``line``,
    whether it is a LoRa APRS packet, and its AX.25 ``frame`` then, None
    where KISS leaves it out."""

    line: str
    packet: bool = False
    frame: bytes | None = None


def journal_line(frame: Frame, heard: Mapping[str, Any], name: str, text: str) -> str:
    """A frame's line of the saved journal, after its time: ``LoRa APRS,
    433.775 MHz, SF 12, 125 kHz, SNR -5.0 dB: text``."""
    crc = ", no CRC" if frame.crc_passed is None else ""
    return (f"{name}, {mhz_text(heard['frequency_hz'])} MHz, SF {frame.spreading}, {heard['bandwidth']}, "
            f"SNR {heard['snr_db']:.1f} dB{crc}: {text}")


def json_line(time_s: float, frame: Frame, heard: Mapping[str, Any], name: str, told: Mapping[str, Any]) -> str:
    """A frame's line of the JSON output: its ``time`` in UTC, ISO 8601 to
    the millisecond, its ``format``, its place and settings, ``crc`` false
    for one sent without, what ``told`` gives, its ``sender``, ``encrypted``
    where its format encrypts, ``repeat`` for one already heard, and its
    ``text``, then its ``payload`` as received, in hexadecimal."""
    utc = datetime.fromtimestamp(time_s, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return json.dumps({"time": utc, "format": name, "frequency_hz": heard["frequency_hz"],
                       "spreading_factor": frame.spreading, "bandwidth_hz": int(frame.bandwidth_hz),
                       "coding": heard["coding"], "sync_word": frame.sync_word, "snr_db": heard["snr_db"],
                       "level_dbfs": heard["level_dbfs"], "crc": frame.crc_passed is not None, **told,
                       "payload": frame.payload.hex()})


def json_lines(frames: Sequence[Heard]) -> bytes:
    """The JSON output's bytes of a block's frames: a line each."""
    return "".join(f"{frame.line}\n" for frame in frames).encode()


class LeftOut:
    """The packets that KISS left out, counted, logged at most once every
    ``LOG_EVERY_S``, nothing of them but their number."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()       # every radio's plugin of this process counts here
        self._count = 0
        self._logged_s = -math.inf

    def add(self, count: int) -> None:
        with self._lock:
            self._count += count
            now_s = self._clock()
            if not self._count or now_s - self._logged_s < LOG_EVERY_S:
                return
            count, self._count, self._logged_s = self._count, 0, now_s
        log.warning("plugin %s: %d LoRa APRS packet%s left out of KISS, sent without a CRC or that AX.25 does not "
                    "carry", ID, count, "" if count == 1 else "s")


_left_out = LeftOut()


def kiss(frames: Sequence[Heard]) -> bytes:
    """The KISS output's bytes of a block's frames: LoRa APRS's packets,
    each a data frame, but those that AX.25 does not carry, and those sent
    without a CRC: its programs take every frame for one whose check
    passed, and nothing there would tell them otherwise."""
    packets = [frame.frame for frame in frames if frame.packet]
    _left_out.add(packets.count(None))
    return aprs.kiss([frame for frame in packets if frame is not None])


def kiss_client(radio: int) -> aprs.KissClient:
    """A client of the KISS output, whose frames are refused."""
    return aprs.KissClient(radio, ID)


def _filled(says: str, values: Mapping[str, Any]) -> str:
    """What a message says, its values between braces written in their own
    units, for a file or a program."""
    for key, unit in (("speed_km_h", "km/h"), ("altitude_m", "m"), ("position_within_km", "km")):
        if key in values:
            says = says.replace(f"{{{key}}}", f"{values[key]:g} {unit}")
    return says


def _ax25_frame(packet: ax25.Packet) -> bytes | None:
    try:
        return ax25.packet_frame(packet)
    except ValueError:      # a call sign too long, a letter in its SSID, or too much information
        return None


def _raw_key(place_hz: float, frame: Frame) -> str:
    """A raw entity's key, with spaces and longer than an APRS object's or
    item's, ten characters at most: never one of theirs."""
    return f"{place_hz / 1e6:.6f} MHz SF{frame.spreading} {frame.bandwidth_hz / 1e3:g} kHz 0x{frame.sync_word:02X}"


@dataclass
class _Listening:
    """A channel's receiver and when its latest samples came."""

    receiver: Receiver
    last_s: float


class LoraDecoder:
    """LoRa's decoder (module docstring), for its settings, on blocks of
    several channels in turn, each at its own rate."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._aprs = bool(settings.get(APRS.key, APRS.default))
        self._mesh = bool(settings.get(MESH.key, MESH.default))
        self._mesh_default = bool(settings.get(MESH_DEFAULT.key, MESH_DEFAULT.default))
        self._free = free_channel(settings)
        self._listening: dict[tuple[Any, ...], _Listening] = {}
        self._stations = aprs.Stations()
        self._wan = bool(settings.get(WAN.key, WAN.default))
        self._nodes = meshtastic.Nodes()
        self._devices = lorawan.Devices()
        self._keys = Keys()                     # the user's, as the latest block gave them
        self._raw: dict[str, int] = {}          # the raw entities' frames, the latest heard last
        self._last_s = 0.0

    def carry(self, previous: LoraDecoder) -> None:
        """Keep what ``previous``, the decoder that new settings or a new
        rate replaced while the plugin runs, knew of the stations, of
        Meshtastic's nodes, of LoRaWAN's devices and of the raw frames'
        counts, and its channels' receivers, with the frames under way:
        those that the new settings do not change go on (``_listen``)."""
        self._listening = previous._listening
        self._stations = previous._stations
        self._nodes = previous._nodes
        self._devices, self._keys = previous._devices, previous._keys
        self._raw = previous._raw

    def process(self, block: Block) -> Output | None:
        assert block.channel is not None
        self._last_s = block.time_s
        if isinstance(block.keys, Keys) and block.keys is not self._keys:
            self._devices.forget_sessions(self._keys.joiners, block.keys.joiners)
            self._keys = block.keys
        begun_s = block.time_s - len(block.samples) / block.rate_hz
        listening = self._listen(block.channel, block.rate_hz * block.rate_scale, begun_s)
        lost_s = block.lost_s
        if block.recorded and abs(begun_s - listening.last_s) > EXACT_S:        # its times alone tell its holes
            lost_s = max(begun_s - listening.last_s, EXACT_S)
        listening.last_s = block.time_s
        frames = listening.receiver.process(block.samples, lost_s)
        output = Output()
        for frame in frames:
            self._read(block.channel, frame, block.time_s, output)
        self._stations.forget(block.time_s)
        self._nodes.forget(block.time_s, STATION_S)
        self._devices.forget(block.time_s, STATION_S)
        return output if frames else None

    def finish(self) -> Output | None:
        """The frames received whole that its receivers still hold; they
        go on with the others in the decoder that carries them."""
        output, found = Output(), False
        for (channel_input, *_), listening in self._listening.items():
            for frame in listening.receiver.finish():
                self._read(channel_input, frame, self._last_s, output)
                found = True
        return output if found else None

    def _listen(self, taken: ChannelInput, rate_hz: float, now_s: float) -> _Listening:
        """The channel's receiver, made again after a rest, its samples
        then apart from those it holds, and where another is needed; the
        others at rest let go."""
        spreading: Sequence[int] = SPREADING_FACTORS
        if taken.label == FREE_LABEL and self._free is not None:
            spreading = (self._free[2],)
        place = taken.frequency_hz, taken.rate_hz / OVERSAMPLING
        inverted = self._wan and (taken.label in (FORMAT_NAMES[LORAWAN], FREE_LABEL)
                                  or self._free is not None and self._free[:2] == place)
        key = (taken, rate_hz, spreading, inverted)
        for each, listening in list(self._listening.items()):
            if now_s - listening.last_s > IDLE_S or (each[0] == taken and each != key):
                del self._listening[each]
        if key not in self._listening:
            self._listening[key] = _Listening(Receiver(
                taken.rate_hz / OVERSAMPLING, taken.frequency_hz, spreading=spreading, inverted=inverted,
                rate_hz=rate_hz), now_s)
        return self._listening[key]

    def _is_free(self, taken: ChannelInput, frame: Frame) -> bool:
        """Whether a frame came on the free channel, a known one's place
        included."""
        return self._free == (taken.frequency_hz, frame.bandwidth_hz, frame.spreading)

    def _read(self, taken: ChannelInput, frame: Frame, now_s: float, output: Output) -> None:
        """Put a frame's entities and message in ``output``, or leave it
        out (module docstring)."""
        if frame.crc_passed is None and frame.sync_word not in KNOWN_SYNC_WORDS:
            return
        heard = {"frequency_hz": int(round(taken.frequency_hz)), "spreading_factor": frame.spreading,
                 "bandwidth": f"{frame.bandwidth_hz / 1e3:g} kHz", "coding": f"4/{4 + frame.parity_bits}",
                 "snr_db": round(frame.snr_db, 1), "level_dbfs": round(frame.level_dbfs, 1)}
        packet, mesh, wan = None, None, None
        if frame.sync_word == APRS_SYNC_WORD and frame.payload.startswith(APRS_PREFIX):
            if self._aprs:
                packet = packet_of(frame.payload[len(APRS_PREFIX):])
        elif frame.sync_word == meshtastic.SYNC_WORD and self._mesh:
            mesh = meshtastic.packet_of(frame.payload)
        elif frame.sync_word == lorawan.SYNC_WORD and self._wan:
            wan = lorawan.frame_of(frame.payload, frame.inverted, frame.crc_passed is not None)
        elif frame.sync_word in PRIVATE_SYNC_WORDS and not self._is_free(taken, frame):
            return
        shown = len(output.messages)
        if packet is not None:
            name, told = LORA_APRS, self._read_aprs(packet, heard, now_s, output)
        elif mesh is not None:
            name, told = MESHTASTIC, self._read_mesh(mesh, frame, heard, now_s, output)
        elif wan is not None:
            name, told = LORAWAN, self._read_wan(wan, heard, now_s, output)
        else:
            name, told = OTHER, self._read_raw(taken, frame, heard, output)
        if frame.crc_passed is None and len(output.messages) > shown:
            output.messages[-1]["says"] += " (no CRC)"
        name, sender = FORMAT_NAMES[name], told.get("sender")
        if packet is not None:
            line = packet.tnc2(raw=True)        # APRS's programs read the information's bytes as they came
        else:
            line = f"{sender}: {told['text']}" if sender else told["text"]
        output.journal.append((now_s, journal_line(frame, heard, name, line)))
        output.frames.append(Heard(json_line(now_s, frame, heard, name, told), packet is not None,
                                   None if packet is None or frame.crc_passed is None else _ax25_frame(packet)))

    # Each reader below puts its format's entities and message in ``output``, and returns what the frame told, for
    # the journal and JSON.

    def _read_aprs(self, packet: ax25.Packet, heard: dict[str, Any], now_s: float, output: Output) -> dict[str, Any]:
        said = Output()
        self._stations.read(packet, now_s, said)
        source = str(packet.source)
        for key in said.gone:
            output.entities.pop(key, None)
            if key not in output.gone:
                output.gone.append(key)
        for key, fields in said.entities.items():
            if key in output.gone:
                output.gone.remove(key)
            output.entities.setdefault(key, {}).update(
                {**fields, "family": LORA_APRS, "colour": LORA_APRS, **(heard if key == source else {})})
        output.messages.extend({**message, "format": FORMAT_NAMES[LORA_APRS], **heard} for message in said.messages)
        return {"sender": source, "text": packet.tnc2()}

    def _read_mesh(self, packet: meshtastic.Packet, frame: Frame, heard: dict[str, Any], now_s: float,
                   output: Output) -> dict[str, Any]:
        channels = self._keys.channels
        if self._mesh_default:
            channels = *channels, *meshtastic.default_channels(frame.spreading, frame.bandwidth_hz)
        # The values that the line shows between braces, for an interface to convert, as APRS's.
        fields, name, says, repeated, encrypted, values, precision = self._nodes.read(packet, channels, now_s)
        number = meshtastic.node_name(packet.sender)
        if "position_within_km" in fields:
            fields["outlined"] = True
        key = f"{FORMAT_NAMES[MESHTASTIC]} {number}"
        output.entities[key] = {
            "address": number, **fields, "family": MESHTASTIC, "colour": MESHTASTIC, "shape": MESH_SHAPE, **heard}
        output.cleared[key] = [each for each in MESH_PASSING if each not in fields]
        if not repeated:
            output.messages.append({"says": says, "sender": name, **values, "format": FORMAT_NAMES[MESHTASTIC], **heard})
        return {"sender": name, "address": number, "encrypted": encrypted, "repeat": repeated,
                "via_mqtt": packet.via_mqtt, **({} if precision is None else {"precision_bits": precision}),
                "text": _filled(says, values)}

    def _read_wan(self, frame: lorawan.Data | lorawan.JoinRequest | lorawan.JoinAccept, heard: dict[str, Any],
                  now_s: float, output: Output) -> dict[str, Any]:
        told = {"format": FORMAT_NAMES[LORAWAN], **heard}
        joiners = self._keys.joiners
        if isinstance(frame, lorawan.JoinRequest):
            found: lorawan.Told | str = self._devices.join(frame, joiners, now_s)
        elif isinstance(frame, lorawan.JoinAccept):
            found = self._devices.accept(frame, joiners, now_s)
        else:
            found = self._devices.read(frame, self._keys.devices, now_s, joiners)
        if isinstance(found, str):
            output.messages.append({"says": found, **told})
            return {"sender": None, "address": None, "encrypted": True, "repeat": False, "text": found}
        fields = found.fields
        sender = fields.get("name", "Join request" if isinstance(frame, lorawan.JoinRequest) else fields.get("address"))
        if found.unread is not None:
            unread = f"{FORMAT_NAMES[LORAWAN]} {found.unread}"
            output.entities.pop(unread, None)
            output.gone.append(unread)
        if found.learned is not None:
            output.learned.append(found.learned)
        output.entities[f"{FORMAT_NAMES[LORAWAN]} {found.key}"] = {**fields, "family": LORAWAN, **heard}
        if not found.again:
            output.messages.append({"says": found.says, "sender": sender, **told})
        encrypted = isinstance(frame, lorawan.Data) and fields["encrypted"]
        return {"sender": sender, "address": fields.get("address"), "encrypted": encrypted, "repeat": found.again,
                "text": found.says}

    def _read_raw(self, taken: ChannelInput, frame: Frame, heard: dict[str, Any], output: Output) -> dict[str, Any]:
        key = _raw_key(taken.frequency_hz, frame)
        count = self._raw.pop(key, 0) + 1
        self._raw[key] = count
        while len(self._raw) > KEPT_RAW:
            del self._raw[next(iter(self._raw))]
        size, word = len(frame.payload), f"0x{frame.sync_word:02X}"
        output.entities[key] = {"family": OTHER, **heard, "sync_word": word, "size_bytes": size, "frames": count}
        text = (f"sync word {word}, {size} byte{'' if size == 1 else 's'}{': ' if size else ''}"
                f"{frame.payload.hex(' ').upper()}")
        output.messages.append({"says": f"SF {frame.spreading}, {heard['bandwidth']}, {text}",
                                "format": FORMAT_NAMES[OTHER], **heard})
        return {"text": text}


PLUGIN = Plugin(
    id=ID, name="LoRa", family="open", input="channels", several_rates=True,
    rates=(OVERSAMPLING * LOWEST_BANDWIDTH_HZ, OVERSAMPLING * HIGHEST_BANDWIDTH_HZ),
    make=LoraDecoder, settings=SETTINGS, views=("map", "table", "journal"), channels=_channels,
    reserve_planned=_reservation, offered=_offered,
    entity_s=STATION_S, messages=MESSAGES, entity_names=("station", "stations"), track_s=STATION_S,
    groups=GROUPS, map_once_placed=True, private_errors=True, keys=True, no_channels=NO_CHANNELS, notes=((PRIVATE, LAW),),
    journal="LoRa", outputs=(LocalOutput("kiss", "KISS, LoRa APRS alone", KISS_PORT, kiss, kiss_client),
                             LocalOutput("json", "JSON, every frame", JSON_PORT, json_lines)),
    # Shown greyed: Radiolack does not transmit (outputs-and-transmit.md, Inventory; lorasend.py). LoRa APRS alone.
    transmit=(TransmitFunction("beacon", "Position beacon", f"Your position every {aprs.SETTINGS.interval_s / 60:g} min",
                               settings=(("Interval", f"{aprs.SETTINGS.interval_s / 60:g} min"),
                                         ("Symbol", aprs.symbol(aprs.SETTINGS.table, aprs.SETTINGS.code)[0]),
                                         ("Comment", aprs.SETTINGS.comment))),
              TransmitFunction("acks", "Acknowledgements", "Answer messages sent to you"),
              TransmitFunction("messages", "Messages", "Send and reply from the journal"),
              TransmitFunction("digipeating", "Digipeating", "Repeat frames that ask for it"),
              TransmitFunction("kiss", "Frames from KISS", "Transmit what KISS programs send")),
    transmit_part=TransmitPart("LoRa APRS alone.", "Meshtastic and LoRaWAN are received only.",
                               settings=(("Frequency", "433.775 MHz"),
                                         ("Spreading factor", f"{lorasend.SETTINGS.spreading}, "
                                                              f"4/{4 + lorasend.SETTINGS.parity_bits}"))),
    # On LoRa APRS's frequencies alone: private correspondence is never suggested.
    suggested={"amateur-digital": {APRS.key: True}})
