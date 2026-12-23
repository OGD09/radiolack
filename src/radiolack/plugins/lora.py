"""LoRa, the tenth plugin (docs/design/plugins.md, LoRa): the frames that
LoRa's chirps carry, on the known channels of the formats ticked and on one
free channel whose frequency, bandwidth and spreading factor the user
types.

Each channel within the span comes at twice its bandwidth (the core's
``channels``, each at its own rate), and ``lora_phy.Receiver`` finds its
frames, every spreading factor from 7 to 12 on a known channel, the one
typed on the free channel; a payload whose CRC fails is dropped there. The
frame's format shows in its sync word and its first bytes
(``format_of``):

- LoRa APRS, 0x12 and the bytes ``<``, 0xFF, 0x01: the packet as TNC2
  writes it, read (``packet_of``) into an ``ax25.Packet``, which APRS's
  reader reads (``aprs.Stations``), without starting APRS: one entity per
  station, object or item, as APRS's tab shows them, and a message per
  packet;
- Meshtastic, 0x2B, and LoRaWAN, 0x34, known here by their sync words
  alone so far;
- anything else, or a LoRa APRS frame that does not read, raw: one entity
  per channel, settings and sync word, its frames counted, and a message
  per frame, its bytes in hexadecimal.

A frame of a format that is not ticked shows raw on the free channel alone:
elsewhere it is left out. One without a CRC, which may carry wrong bytes,
is kept only with a known sync word, and its message says so.

The band plan names the known channels (``decoder: "lora"``), an entry's
name saying its format. The channels are decoded in this order, up to the
core's bound: LoRa APRS's, then the free one.

The receiver may be reserved for it (``_reservation``): Band chooses
which band's channels it tunes to, among those where the band plan in use
names LoRa or where the free channel lies.

An error of the plugin is logged and shown by its type and code lines
alone, as the private family's (``Plugin.private_errors``), and nothing
that it receives goes in the log.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from . import aprs, ax25
from .core import Block, ChannelInput, Output, Plugin, Reservation, Setting, Value, mhz_text
from .lora_phy import OVERSAMPLING, SPREADING_FACTORS, Frame, Receiver

ID = "lora"
LORA_APRS, OTHER = "lora_aprs", "other"     # the formats, the table's groups
GROUPS = ((LORA_APRS, "LoRa APRS"), (OTHER, "Other"))
FORMAT_NAMES = dict(GROUPS)

APRS_SYNC_WORD = 0x12
APRS_PREFIX = b"<\xff\x01"
KNOWN_SYNC_WORDS = {APRS_SYNC_WORD: "LoRa APRS", 0x2B: "Meshtastic", 0x34: "LoRaWAN"}
FOREIGN_SYNC_WORDS = frozenset({0x2B, 0x34})        # other formats', left out of LoRa APRS's channels

APRS_BANDWIDTH_HZ = 125_000.0
CHANNEL_WIDTH = 1.12            # a channel's width over its bandwidth: the carriers' offsets, and the filter's edge
LOWEST_BANDWIDTH_HZ, HIGHEST_BANDWIDTH_HZ = 62_500.0, 500_000.0
HIGHEST_HZ = 10_500_000_000     # the band plan's end
FREE_LABEL = "Free"
NO_CHANNELS = "no channel to decode: tick LoRa APRS, or type the free channel's Frequency, in its settings"

STATION_S = 3600.0              # a station leaves an hour after its latest frame
MESSAGES = 1_000
KEPT_RAW = 1_000                # the raw frames' settings whose counts it keeps, at most
IDLE_S = 10.0                   # a channel without samples for this long starts again
MAX_ADDRESSES = 10              # a packet's, as AX.25's: a destination, a source and eight digipeaters
_ADDRESS = re.compile(r"([A-Z0-9]{1,9}(?:-[A-Z0-9]{1,2})?)(\*?)")
_SSID = re.compile(r"([A-Z0-9]+)-([1-9]|1[0-5])")

APRS = Setting(LORA_APRS, "LoRa APRS", "bool", True, group="Formats")
FREE_FREQUENCY = Setting("free_hz", "Frequency", "number", 0, low=0, high=HIGHEST_HZ, integer=True,
                         group="Free channel", hint="Off")
FREE_BANDWIDTH = Setting("free_bandwidth", "Bandwidth", "choice", "125", group="Free channel",
                         options=(("62.5", "62.5 kHz"), ("125", "125 kHz"), ("250", "250 kHz"), ("500", "500 kHz")))
FREE_SPREADING = Setting("free_spreading", "Spreading factor", "choice", "12", group="Free channel",
                         options=tuple((str(each), str(each)) for each in SPREADING_FACTORS))
# The bands where a reserved receiver may be tuned, their edges in hertz around the frequencies that LoRa takes
# there in any region: every LoRa entry of every band plan lies in one (tests/test_lora.py). Band offers those of the
# plan in use.
BANDS = (("433", "433 MHz", 432_000_000, 436_000_000), ("440", "440 MHz", 438_000_000, 440_000_000))
AUTOMATIC = "automatic"
BAND = Setting("band", "Band", "choice", AUTOMATIC, group="Reserved receiver",
               options=((AUTOMATIC, "Automatic"), *((value, name) for value, name, _, _ in BANDS)))
SETTINGS = (APRS, FREE_FREQUENCY, FREE_BANDWIDTH, FREE_SPREADING, BAND)

# The rates of a reserved receiver, AIS's: an RTL-SDR's 1.024 MS/s, then those that other receivers start at. The
# channels lie within RESERVED_SHARE of half the span, out of the receiver's own filter at its edges, and
# RESERVED_GUARD_HZ at least from its centre, whose DC line would otherwise fall in one.
RESERVED_RATES_HZ = (1_024_000.0, 1_200_000.0, 1_400_000.0, 1_800_000.0, 2_000_000.0, 2_048_000.0, 2_400_000.0,
                     2_500_000.0, 3_000_000.0, 6_000_000.0)
RESERVED_SHARE = 0.65
RESERVED_GUARD_HZ = 50_000.0


def channel(frequency_hz: float, bandwidth_hz: float, label: str) -> ChannelInput:
    """A LoRa channel as the core filters it."""
    return ChannelInput(float(frequency_hz), CHANNEL_WIDTH * bandwidth_hz, OVERSAMPLING * bandwidth_hz, label=label)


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
    if settings.get(APRS.key, APRS.default):
        for frequency_hz, name in planned:
            if "APRS" in name:
                channels.setdefault((frequency_hz, APRS_BANDWIDTH_HZ),
                                    channel(frequency_hz, APRS_BANDWIDTH_HZ, FORMAT_NAMES[LORA_APRS]))
    free = free_channel(settings)
    if free is not None:
        frequency_hz, bandwidth_hz, _ = free
        channels.setdefault((frequency_hz, bandwidth_hz), channel(frequency_hz, bandwidth_hz, FREE_LABEL))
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
    wherever that reach is the shortest."""
    edges = sorted((each.frequency_hz - each.width_hz / 2, each.frequency_hz + each.width_hz / 2) for each in channels)
    lowest, highest = edges[0][0], max(high for _, high in edges)
    centres = [highest + RESERVED_GUARD_HZ, lowest - RESERVED_GUARD_HZ]
    reached = edges[0][1]
    for low, high in edges[1:]:
        if low - reached >= 2 * RESERVED_GUARD_HZ:
            # Within the gap, as near the middle of them all as the guard lets it.
            centres.append(min(max((lowest + highest) / 2, reached + RESERVED_GUARD_HZ), low - RESERVED_GUARD_HZ))
        reached = max(reached, high)
    return min(((centre, max(highest - centre, centre - lowest)) for centre in centres), key=lambda one: one[1])


def _reservation(settings: Mapping[str, Value], planned: Sequence[tuple[int, str]]) -> Reservation:
    """Where a receiver reserved for it tunes: the channels of the band
    that Band chooses, Automatic taking its first channel's, LoRa APRS's
    while it is ticked, else the free channel's, alone where no band of
    ``BANDS`` holds it; centred clear of its DC (``_centre``), at the
    lowest of ``RESERVED_RATES_HZ`` that holds them, or else the highest
    that the receiver takes, the tab then saying how many lie beyond it.
    Raises ValueError, saying why, while its settings and the band plan
    give it no channel there."""
    channels = _channels(settings, planned)
    if not channels:
        raise ValueError(f"LoRa cannot reserve the receiver: {NO_CHANNELS}")
    chosen = str(settings.get(BAND.key, BAND.default))
    band = _band_of(channels[0].frequency_hz) if chosen == AUTOMATIC else chosen
    if band is None:
        held, label = channels[:1], f"{mhz_text(channels[0].frequency_hz)} MHz"
    else:
        held = tuple(each for each in channels if _band_of(each.frequency_hz) == band)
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
    does not. A call sign that AX.25 cannot carry, longer or with letters in
    its SSID, stays whole in its address's call sign; a digipeater before
    the latest one marked has repeated the packet too."""
    head, colon, information = text.partition(b":")
    source, arrow, rest = head.decode("ascii", errors="replace").partition(">")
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


def _raw_key(place_hz: float, frame: Frame) -> str:
    """A raw entity's key, with spaces and longer than an APRS object's or
    item's, ten characters at most: never one of theirs."""
    return f"{place_hz / 1e6:.6f} MHz SF{frame.spreading} {frame.bandwidth_hz / 1e3:g} kHz 0x{frame.sync_word:02X}"


class _Listening:
    """A channel's receiver and when its latest samples came."""

    def __init__(self, receiver: Receiver) -> None:
        self.receiver = receiver
        self.last_s = 0.0


class LoraDecoder:
    """LoRa's decoder (module docstring), for its settings, on blocks of
    several channels in turn, each at its own rate."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._aprs = bool(settings.get(APRS.key, APRS.default))
        self._free = free_channel(settings)
        self._listening: dict[tuple[Any, ...], _Listening] = {}
        self._stations = aprs.Stations()
        self._raw: dict[str, int] = {}          # the raw entities' frames, the latest heard last
        self._last_s = 0.0

    def carry(self, previous: LoraDecoder) -> None:
        """Keep what ``previous``, the decoder that new settings or a new
        rate replaced while the plugin runs, knew of the stations and of
        the raw frames' counts."""
        self._stations = previous._stations
        self._raw = previous._raw

    def process(self, block: Block) -> Output | None:
        assert block.channel is not None
        self._last_s = block.time_s
        frames = self._listen(block.channel, block.rate_hz * block.rate_scale, block.time_s).process(block.samples)
        output = Output()
        for frame in frames:
            self._read(block.channel, frame, block.time_s, output)
        self._stations.forget(block.time_s)
        return output if frames else None

    def finish(self) -> Output | None:
        """The frames that its receivers still hold, whole."""
        output, found = Output(), False
        for (channel_input, *_), listening in self._listening.items():
            for frame in listening.receiver.finish():
                self._read(channel_input, frame, self._last_s, output)
                found = True
        self._listening.clear()
        return output if found else None

    def _listen(self, taken: ChannelInput, rate_hz: float, now_s: float) -> Receiver:
        """The channel's receiver, made again after a rest, its samples
        then apart from those it holds; the others at rest let go."""
        bandwidth_hz = taken.rate_hz / OVERSAMPLING
        key = (taken, rate_hz)
        for each, listening in list(self._listening.items()):
            if now_s - listening.last_s > IDLE_S or (each[0] == taken and each != key):
                del self._listening[each]
        if key not in self._listening:
            spreading: Sequence[int] = SPREADING_FACTORS
            if taken.label == FREE_LABEL and self._free is not None:
                spreading = (self._free[2],)
            self._listening[key] = _Listening(Receiver(bandwidth_hz, taken.frequency_hz, spreading=spreading,
                                                       rate_hz=rate_hz))
        listening = self._listening[key]
        listening.last_s = now_s
        return listening.receiver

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
        packet = None
        if frame.sync_word == APRS_SYNC_WORD and frame.payload.startswith(APRS_PREFIX):
            if self._aprs:
                packet = packet_of(frame.payload[len(APRS_PREFIX):])
        elif frame.sync_word in FOREIGN_SYNC_WORDS and not self._is_free(taken, frame):
            return
        if packet is None:
            self._read_raw(taken, frame, heard, output)
        else:
            self._read_aprs(packet, heard, now_s, output)
        if frame.crc_passed is None:
            output.messages[-1]["says"] += " (no CRC)"

    def _read_aprs(self, packet: ax25.Packet, heard: dict[str, Any], now_s: float, output: Output) -> None:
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

    def _read_raw(self, taken: ChannelInput, frame: Frame, heard: dict[str, Any], output: Output) -> None:
        key = _raw_key(taken.frequency_hz, frame)
        count = self._raw.pop(key, 0) + 1
        self._raw[key] = count
        while len(self._raw) > KEPT_RAW:
            del self._raw[next(iter(self._raw))]
        size, word = len(frame.payload), f"0x{frame.sync_word:02X}"
        output.entities[key] = {"family": OTHER, **heard, "sync_word": word, "size_bytes": size, "frames": count}
        output.messages.append({
            "says": f"SF {frame.spreading}, {frame.bandwidth_hz / 1e3:g} kHz, sync word {word}, "
                    f"{size} byte{'' if size == 1 else 's'}{': ' if size else ''}{frame.payload.hex(' ').upper()}",
            "format": FORMAT_NAMES[OTHER], **heard})


PLUGIN = Plugin(
    id=ID, name="LoRa", family="open", input="channels", several_rates=True,
    rates=(OVERSAMPLING * LOWEST_BANDWIDTH_HZ, OVERSAMPLING * HIGHEST_BANDWIDTH_HZ),
    make=LoraDecoder, settings=SETTINGS, views=("map", "table", "journal"), channels=_channels,
    reserve_planned=_reservation, offered=_offered,
    entity_s=STATION_S, messages=MESSAGES, entity_names=("station", "stations"), track_s=STATION_S,
    groups=GROUPS, map_once_placed=True, private_errors=True, no_channels=NO_CHANNELS,
    suggested={"": {APRS.key: True}})
