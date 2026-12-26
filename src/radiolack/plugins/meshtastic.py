"""Meshtastic's packets, LoRa's second format (docs/design/plugins.md,
LoRa's decoding, LoRa's keys): what a frame of sync word 0x2B says.

The facts come from Meshtastic's firmware, github.com/meshtastic/firmware
at commit 069a8b4 (RadioInterface.h, CryptoEngine.cpp, Channels.cpp,
MeshRadio.h, DisplayFormatters.cpp, GPS.cpp), and its message definitions
(mesh.proto, portnums.proto, telemetry.proto), read on 2026-12-23: nothing
is copied from them.

A packet begins with a header in the clear (``Packet``): the addressee,
the sender, the packet's id, its hops, whether it came through the internet
before a gateway sent it (``via_mqtt``), and a hash of its channel, one byte.
The rest is its content, encrypted by its channel's key: AES in counter
mode, or CCM on a channel that authenticates its packets, whose tag then
proves the key, the nonce made of the packet's id and its sender.

``Channel`` is a channel's name and key. ``default_channels`` gives the one
that a Meshtastic radio starts on, under the key that the firmware publishes
(``DEFAULT_KEY``), the only one that Radiolack ships: it is named after the
radio's modem preset, which the frame's settings tell, or ``CUSTOM`` where
its user typed them. The user types the others' keys (``channel_key``,
lorakeys.py). Radiolack tries a channel on a packet when their hashes agree
alone, never a list of keys. A hash of one byte agrees by chance once in
256, and counter mode proves
nothing: a content is read only where it parses whole as a message of a
known port, its fields in the order that the firmware writes them
(``message_of``, ``read``), otherwise it stays encrypted. A content that
parses so as it came, a payload within, was sent in the clear.
Direct messages encrypted for their addressee's own key are never read.

``Nodes`` keeps what is known of each node, by its number: its names, its
position, its telemetry and its frames, a packet that other nodes repeat
told once and counted. Nothing here is logged.
"""

from __future__ import annotations

import base64
import math
import re
import string
import struct
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, NamedTuple

from .maidenhead import distance_km

SYNC_WORD = 0x2B
BANDWIDTH_HZ = 250_000.0        # the default preset's, LongFast, and most others'
HEADER = struct.Struct("<IIIBBBB")
BROADCAST = 0xFFFFFFFF
VIA_MQTT = 0x10                 # the header's flag of a packet that came through the internet
# The key of the channel that every device powers up on, published in the firmware's Channels.h (defaultpsk).
DEFAULT_KEY = bytes.fromhex("d4f1bb3a20290759f0bcffabcf4e6901")
AUTHENTICATED = 0xAE            # what a channel that authenticates its packets adds to its hash
TAG_BYTES = 12
NO_MODULE = "python3-cryptography is missing"

# A channel's name while its user gives none: its radio's modem preset's, by spreading factor and bandwidth, or CUSTOM
# on a radio whose user typed them, whatever they are (Channels.cpp, getName).
CUSTOM = "Custom"
PRESETS = {(7, 500_000.0): "ShortTurbo", (7, 250_000.0): "ShortFast", (8, 250_000.0): "ShortSlow",
           (9, 500_000.0): "MediumTurbo", (9, 250_000.0): "MediumFast", (10, 250_000.0): "MediumSlow",
           (11, 500_000.0): "LongTurbo", (11, 250_000.0): "LongFast", (11, 125_000.0): "LongMod",
           (12, 125_000.0): "LongSlow", (9, 125_000.0): "LiteFast", (10, 125_000.0): "LiteSlow",
           (7, 62_500.0): "NarrowFast", (8, 62_500.0): "NarrowSlow"}

TEXT, POSITION, NODE, WAYPOINT, DETECTION, ALERT, TELEMETRY = 1, 3, 4, 8, 10, 11, 67
# The ports whose name alone shows, in Radiolack's words.
OTHER_PORTS = {2: "Remote hardware", 5: "Routing", 6: "Administration", 7: "Compressed text", 9: "Audio",
               12: "Key verification", 13: "Remote shell", 32: "Reply", 33: "IP tunnel", 34: "People counter",
               35: "Store and forward", 36: "Node status", 37: "Mesh beacon", 38: "Paging", 64: "Serial",
               65: "Store and forward", 66: "Range test", 68: "Positioning", 69: "Simulator", 70: "Traceroute",
               71: "Neighbours", 72: "ATAK", 73: "Map report", 74: "Power stress", 75: "LoRaWAN bridge",
               76: "Reticulum tunnel", 77: "Cayenne", 78: "ATAK", 79: "Firmware update", 112: "Group alarm",
               256: "Private application", 257: "ATAK forwarder"}

NODES_MAX = 5_000               # the nodes kept, at most, the core's bound on a plugin's entities
REPEATS_S = 600.0               # a packet heard again within this long is a repeat
REPEATS_MAX = 5_000
NAME_BYTES, SHORT_NAME_BYTES = 39, 4            # a node's names, at most, as the firmware bounds them
WHOLE_BITS = 32                 # a coordinate's: a position that keeps them all is as its node has it
# What a position's line names between braces, for the units chosen.
SHOWN_VALUES = ("position_within_km", "speed_km_h", "altitude_m")
WITHIN_LEAST_KM = 0.1           # a position rounded by less is shown as its node sent it
CELL_BITS_LEAST = 4             # a cell of fewer bits, more than 45° wide, is not drawn
ROUNDED = ("position_within_km", "geometry")    # what a rounded position alone gives its node
VIA_THE_INTERNET = "via the internet"

# What a line of text shows as spaces: control characters, line and paragraph separators, and the embeddings, overrides
# and isolates that would turn the reading order of what follows. Everything else shows as sent, an emoji that this
# Python's Unicode does not know yet included.
_AS_SPACES = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]")

VARINT, FIXED64, BYTES, FIXED32 = 0, 1, 2, 5
# The fields of a content (Data), by their wire type: a later firmware may add others.
DATA = {1: VARINT, 2: BYTES, 3: VARINT, 4: FIXED32, 5: FIXED32, 6: FIXED32, 7: FIXED32, 8: FIXED32, 9: VARINT, 10: BYTES}
Fields = dict[int, list[tuple[int, Any]]]


@dataclass(frozen=True)
class Packet:
    """A packet's header, and its content as it came."""

    to: int
    sender: int
    packet_id: int
    hop_limit: int
    hop_start: int      # 0 from a firmware that does not say
    channel_hash: int
    content: bytes
    via_mqtt: bool = False      # it came through the internet, its sender perhaps far beyond radio's reach

    @property
    def hops(self) -> int | None:
        """How many nodes repeated it before it was heard, None where it
        does not say."""
        return self.hop_start - self.hop_limit if self.hop_start >= self.hop_limit and self.hop_start else None


@dataclass(frozen=True, repr=False)
class Channel:
    """A channel's name and key; it never shows its key."""

    name: str
    key: bytes

    def __repr__(self) -> str:
        return "Channel(...)"

    def hash(self) -> int:
        """The byte that its packets' headers carry."""
        value = 0
        for byte in self.name.encode("utf-8") + self.key:
            value ^= byte
        return value


@dataclass(frozen=True)
class Message:
    """A content read: its port, its payload and the channel that read it,
    None for one sent in the clear."""

    port: int
    payload: bytes
    channel: str | None


def channel_key(typed: str) -> bytes:
    """A channel's key from its text: 16 or 32 bytes in base64, as
    Meshtastic's applications show it, or in hexadecimal; or its short form,
    one byte in base64, which stands for the published key with its last
    byte moved, as the firmware makes it (Channels.cpp). Raises ValueError,
    without repeating the text."""
    text = "".join(typed.split())
    try:
        digits = text.removeprefix("0x")
        if len(digits) in (32, 64) and all(digit in string.hexdigits for digit in digits):
            key = bytes.fromhex(digits)
        else:
            whole = text.replace("-", "+").replace("_", "/").rstrip("=")
            key = base64.b64decode(whole + "=" * (-len(whole) % 4), validate=True)
    except ValueError:      # raised again below, outside, so that no traceback holds the text
        key = b""
    if len(key) == 1 and key[0] and text.endswith("=="):     # whole: two letters alone are a mistake
        return DEFAULT_KEY[:-1] + bytes([(DEFAULT_KEY[-1] + key[0] - 1) & 0xFF])
    if len(key) not in (16, 32):
        raise ValueError("the key is 16 or 32 bytes in base64, as Meshtastic's application shows it, or its short "
                         "form, such as AQ==")
    return key


def packet_of(payload: bytes) -> Packet | None:
    """A frame's packet, or None where it is too short or names no sender."""
    if len(payload) < HEADER.size:
        return None
    to, sender, packet_id, flags, channel_hash, _, _ = HEADER.unpack_from(payload)
    if sender in (0, BROADCAST):
        return None
    return Packet(to, sender, packet_id, flags & 7, flags >> 5, channel_hash, payload[HEADER.size:],
                  bool(flags & VIA_MQTT))


def node_name(number: int) -> str:
    """A node's number as Meshtastic writes it."""
    return f"!{number:08x}"


def default_channels(spreading: int, bandwidth_hz: float) -> tuple[Channel, ...]:
    """The default channel of a radio that sends with these settings, under
    the names that it may have: its preset's, if they are one's, and the one
    of settings typed."""
    preset = PRESETS.get((spreading, bandwidth_hz))
    return tuple(Channel(name, DEFAULT_KEY) for name in (preset, CUSTOM) if name is not None)


def _decrypted(packet: Packet, channel: Channel, authenticated: bool) -> bytes | None:
    """The content under a channel's key, None where its tag refuses it.
    Raises ImportError without python3-cryptography."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.ciphers.aead import AESCCM

    nonce = struct.pack("<QII", packet.packet_id, packet.sender, 0)
    if not authenticated:
        return Cipher(algorithms.AES(channel.key), modes.CTR(nonce)).decryptor().update(packet.content)
    if len(packet.content) <= TAG_BYTES:
        return None
    try:
        return AESCCM(channel.key, tag_length=TAG_BYTES).decrypt(
            nonce[:13], packet.content, struct.pack("<II", packet.sender, packet.to))
    except InvalidTag:
        return None


def message_of(packet: Packet, channels: Sequence[Channel]) -> Message | None:
    """The packet's message, sent in the clear or under one of ``channels``
    whose hash is its own, or None where none reads it whole (module
    docstring). Raises ImportError where python3-cryptography, which it
    needs then, is missing."""
    clear = _parsed(packet.content, None)
    if clear is not None and clear.payload:
        return clear
    for channel in channels:
        for authenticated in (False, True):
            if packet.channel_hash != channel.hash() ^ (AUTHENTICATED if authenticated else 0):
                continue
            content = _decrypted(packet, channel, authenticated)
            found = None if content is None else _parsed(content, channel.name)
            if found is not None:
                return found
    return None


def _parsed(content: bytes, channel: str | None) -> Message | None:
    """The message that a content carries, its port first and its fields in
    order, each once, as the firmware writes them, or None where it is not
    one that reads whole."""
    fields = parse(content)
    if not fields or list(fields) != sorted(fields) or any(len(values) != 1 for values in fields.values()):
        return None
    if any(fields[number][0][0] != wire for number, wire in DATA.items() if number in fields):
        return None
    port, payload = _one(fields, 1, VARINT), _one(fields, 2, BYTES) or b""
    if port is None:
        return None
    if port not in OTHER_PORTS and (port not in READERS or READERS[port](payload) is None):
        return None
    return Message(port, payload, channel)


# Protocol Buffers' wire format, read whole.

def parse(data: bytes) -> Fields | None:
    """A message's fields by their number, each with its wire type and its
    value as the wire gives it, or None where ``data`` is not a whole
    message."""
    fields: Fields = {}
    at = 0
    while at < len(data):
        found = _varint(data, at)
        if found is None:
            return None
        tag, at = found
        number, wire = tag >> 3, tag & 7
        if number == 0 or tag >= 1 << 32:
            return None
        if wire == VARINT:
            found = _varint(data, at)
            if found is None:
                return None
            value, at = found
        else:
            if wire == BYTES:
                found = _varint(data, at)
                if found is None:
                    return None
                size, at = found
            elif wire in (FIXED32, FIXED64):
                size = 4 if wire == FIXED32 else 8
            else:
                return None
            if at + size > len(data):
                return None
            value, at = data[at:at + size], at + size
        fields.setdefault(number, []).append((wire, value))
    return fields


def _varint(data: bytes, at: int) -> tuple[int, int] | None:
    value = 0
    for index, byte in enumerate(data[at:at + 10]):
        value |= (byte & 0x7F) << 7 * index
        if not byte & 0x80:
            return (value, at + index + 1) if value < 1 << 64 else None
    return None


def _one(fields: Fields, number: int, wire: int) -> Any:
    """A field's latest value, None where it is absent or of another type."""
    found = [value for each, value in fields.get(number, ()) if each == wire]
    return found[-1] if found else None


def _signed(value: int) -> int:
    return value - (1 << 64) if value >= 1 << 63 else value


def _float(fields: Fields, number: int) -> float | None:
    found = _one(fields, number, FIXED32)
    value = None if found is None else struct.unpack("<f", found)[0]
    return value if value is not None and math.isfinite(value) else None


def _text(data: bytes | None) -> str | None:
    """A text on one line, as sent but for ``_AS_SPACES``, empty where
    nothing of it would show, or None where it is not UTF-8."""
    if data is None:
        return None
    try:
        text = _AS_SPACES.sub(" ", data.decode("utf-8")).strip()
    except UnicodeDecodeError:
        return None
    return text if any(unicodedata.category(each) not in ("Cf", "Mn", "Zs") for each in text) else ""


# What a port's payload says: a line, and the fields that it gives its sender.

Said = tuple[str, dict[str, Any]]


def _read_text(name: str, payload: bytes) -> Said | None:
    text = _text(payload) if payload else None
    return None if text is None else (f'{name}: "{text}"' if text else f"{name}, empty", {})


def _read_position(payload: bytes) -> Said | None:
    fields = parse(payload)
    if fields is None:
        return None
    latitude, longitude = _one(fields, 1, FIXED32), _one(fields, 2, FIXED32)
    if latitude is None or longitude is None:
        return "Position, without one", {}
    found = {"latitude": struct.unpack("<i", latitude)[0] / 1e7, "longitude": struct.unpack("<i", longitude)[0] / 1e7}
    if abs(found["latitude"]) > 90 or abs(found["longitude"]) > 180:
        return None
    said = f"Position {found['latitude']:.5f}, {found['longitude']:.5f}"
    bits = _bits(fields)
    if bits is not None and bits < WHOLE_BITS:
        within_km, corners = _cell([struct.unpack("<i", each)[0] for each in (latitude, longitude)], bits)
        if within_km >= WITHIN_LEAST_KM:
            found["position_within_km"] = math.ceil(within_km * 10) / 10
            said += ", within {position_within_km}"
            if bits >= CELL_BITS_LEAST:
                found["geometry"] = [{"kind": "area", "points": corners}]
    speed, course, altitude = _one(fields, 15, VARINT), _one(fields, 16, VARINT), _one(fields, 3, VARINT)
    # In km/h, and the course in 1e-5 degrees, as the firmware's GPS.cpp writes it, whatever mesh.proto says.
    if speed is not None and speed < 2_000:
        found["speed_km_h"] = speed
        said += ", {speed_km_h}"
        if speed and course is not None and course <= 36_000_000:
            found["course_deg"] = round(course / 1e5) % 360
    if altitude is not None and abs(_signed(altitude)) < 100_000:
        found["altitude_m"] = _signed(altitude)
        said += ", {altitude_m}"
    return said, found


def _bits(fields: Fields) -> int | None:
    """The bits of each coordinate that a position's node kept, 1 to
    ``WHOLE_BITS``: it cuts both to as many, and sends the middle of the
    cell that is left (PositionPrecision.cpp). None where it does not
    say."""
    bits = _one(fields, 23, VARINT)
    return min(bits, WHOLE_BITS) if bits else None


def _cell(place: Sequence[int], bits: int) -> tuple[float, list[list[float]]]:
    """The cell of ``bits`` bits that holds a position sent, its latitude
    and longitude in 1e-7 degrees: how far from that position the node may
    be, in km, and its corners, within the coordinates' bounds."""
    size = 1 << WHOLE_BITS - bits
    south, west = (value // size * size for value in place)
    sides = [max(-90.0, south / 1e7), min(90.0, (south + size) / 1e7)]
    edges = [west / 1e7, (west + size) / 1e7]
    corners = [(sides[0], edges[0]), (sides[0], edges[1]), (sides[1], edges[1]), (sides[1], edges[0])]
    far_km = max(distance_km((place[0] / 1e7, place[1] / 1e7), corner) for corner in corners)
    return far_km, [[latitude, round((longitude + 180) % 360 - 180, 7)] for latitude, longitude in corners]


def precision_bits(message: Message) -> int | None:
    """The bits that a position kept (``_bits``), None for another message
    or a position without one."""
    fields = parse(message.payload) if message.port == POSITION else None
    if not fields or any(_one(fields, number, FIXED32) is None for number in (1, 2)):
        return None
    return _bits(fields)


def _bounded(data: bytes | None, most: int) -> bytes | None:
    """A text in UTF-8 cut to ``most`` bytes, between two characters."""
    if data is None or len(data) <= most:
        return data
    while data[most] & 0xC0 == 0x80 and most:       # within a character
        most -= 1
    return data[:most]


def _read_node(payload: bytes) -> Said | None:
    fields = parse(payload)
    if fields is None:
        return None
    found = {key: text for key, number, most in (("name", 2, NAME_BYTES), ("short_name", 3, SHORT_NAME_BYTES))
             if (text := _text(_bounded(_one(fields, number, BYTES), most)))}
    return ("Its name" + (f": {', '.join(found.values())}" if found else ", without one")), found


def _read_waypoint(payload: bytes) -> Said | None:
    fields = parse(payload)
    if fields is None:
        return None
    name = _text(_one(fields, 6, BYTES))
    return (f'Waypoint: "{name}"' if name else "Waypoint"), {}


def _read_telemetry(payload: bytes) -> Said | None:
    fields = parse(payload)
    if fields is None:
        return None
    found: dict[str, Any] = {}
    said = []
    device, weather = _one(fields, 2, BYTES), _one(fields, 3, BYTES)
    if device is not None:
        inner = parse(device)
        if inner is None:
            return None
        battery, volts = _one(inner, 1, VARINT), _float(inner, 2)
        if battery is not None and battery <= 101:      # 101 while it is powered
            found["battery"] = "powered" if battery > 100 else f"{battery}%"
            said.append(f"battery {found['battery']}")
        if volts is not None and 0 < volts < 100:
            found["battery_volts"] = round(volts, 2)
            said.append(f"{volts:.2f} V")
    if weather is not None:
        inner = parse(weather)
        if inner is None:
            return None
        for number, key, low, high, unit in ((1, "temperature_c", -100, 200, " °C"), (2, "humidity_pct", 0, 100, "%"),
                                             (3, "pressure_hpa", 100, 2_000, " hPa")):
            value = _float(inner, number)
            if value is not None and low <= value <= high:
                found[key] = round(value, 1)
                said.append(f"{found[key]:g}{unit}")
    return "Telemetry" + (f": {', '.join(said)}" if said else ""), found


READERS = {TEXT: lambda payload: _read_text("Text", payload), POSITION: _read_position, NODE: _read_node,
           WAYPOINT: _read_waypoint, DETECTION: lambda payload: _read_text("Detection", payload),
           ALERT: lambda payload: _read_text("Alert", payload), TELEMETRY: _read_telemetry}


def read(message: Message) -> Said:
    """What a message says, its speeds and altitudes by their keys between
    braces, and the fields that it gives its sender."""
    reader = READERS.get(message.port)
    said = None if reader is None else reader(message.payload)
    return said if said is not None else (OTHER_PORTS.get(message.port, "Message"), {})


class Told(NamedTuple):
    """What a packet told: its sender's fields and name, what it says,
    whether it repeats a packet already told, which a key given since does
    not read, whether its content stays encrypted, the values of the
    keys that ``says`` holds between braces in Radiolack's own words: a text
    may hold some too, which show as sent, and the bits that its position
    kept (``precision_bits``)."""

    fields: dict[str, Any]
    name: str
    says: str
    repeated: bool
    encrypted: bool
    values: dict[str, Any]
    precision_bits: int | None


class Nodes:
    """The nodes heard, by their number (module docstring). A node of which
    every packet came through the internet says so (``heard``), and a
    position that came so is told and never placed: the antenna did not hear
    it, and one that it heard stays."""

    def __init__(self) -> None:
        self._nodes: dict[int, dict[str, Any]] = {}     # the latest heard last
        self._heard_s: dict[int, float] = {}            # in the same order
        # Each packet's latest time, and whether it was read, the latest heard last.
        self._repeats: dict[tuple[int, int], tuple[float, bool]] = {}

    def forget(self, now_s: float, after_s: float) -> None:
        """Let go of the nodes and the packets heard long ago, up to the
        first heard since."""
        while self._heard_s and now_s - next(iter(self._heard_s.values())) > after_s:
            number = next(iter(self._heard_s))
            del self._heard_s[number], self._nodes[number]
        while self._repeats and now_s - next(iter(self._repeats.values()))[0] > REPEATS_S:
            del self._repeats[next(iter(self._repeats))]

    def _name(self, number: int) -> str:
        return str(self._nodes.get(number, {}).get("name") or node_name(number))

    def read(self, packet: Packet, channels: Sequence[Channel], now_s: float) -> Told:
        """Take a packet."""
        repeat = (packet.sender, packet.packet_id)
        earlier_s, was_read = self._repeats.pop(repeat, (-math.inf, False))
        self._repeats[repeat] = now_s, was_read
        node = self._nodes.pop(packet.sender, None) or {"frames": 0, "heard": VIA_THE_INTERNET}
        if not packet.via_mqtt:
            node.pop("heard", None)         # by radio, once at least
        self._heard_s.pop(packet.sender, None)
        self._nodes[packet.sender], self._heard_s[packet.sender] = node, now_s
        for kept, most in ((self._repeats, REPEATS_MAX), (self._nodes, NODES_MAX)):
            while len(kept) > most:
                oldest = next(iter(kept))
                del kept[oldest]
                if kept is self._nodes:
                    del self._heard_s[oldest]
        node["frames"] += 1
        node["channel"] = f"0x{packet.channel_hash:02X}"
        if packet.hops is not None:
            node["hops"] = packet.hops
        why = ""
        try:
            message = message_of(packet, channels)
        except ImportError:
            message, why = None, f" ({NO_MODULE})"
        repeated = now_s - earlier_s <= REPEATS_S and (was_read or message is None)
        self._repeats[repeat] = now_s, was_read or message is not None
        to = "all" if packet.to == BROADCAST else self._name(packet.to)
        given: dict[str, Any] = {}
        if message is None:
            node.setdefault("encrypted", True)
            left = f", {packet.hop_limit} hop{'' if packet.hop_limit == 1 else 's'} left"
            says = f"To {to}{left}, encrypted{why}"
        else:
            says, given = read(message)
            if message.port == TEXT:
                says = f"Text to {to}{says.removeprefix('Text')}"
            elif packet.to != BROADCAST:
                says += f", to {to}"
            if message.port != POSITION or not packet.via_mqtt:
                if "latitude" in given:
                    for key in ROUNDED:
                        node.pop(key, None)
                node.update(given)
            node["encrypted"] = False
            node["channel"] = message.channel or "in the clear"
        if packet.via_mqtt:
            says += f", {VIA_THE_INTERNET}"
        return Told(dict(node), self._name(packet.sender), says, repeated, message is None,
                    {key: given[key] for key in SHOWN_VALUES if key in given},
                    None if message is None else precision_bits(message))

