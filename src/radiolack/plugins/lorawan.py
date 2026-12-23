"""LoRaWAN's frames, LoRa's third format (docs/design/plugins.md, LoRa's
decoding, LoRa's keys): what a frame of sync word 0x34 says.

The facts come from the LoRa Alliance's TS001-1.0.4, LoRaWAN L2 1.0.4
Specification (its sections 4 and 6.2), and RP002-1.0.5, LoRaWAN Regional
Parameters (its section 5.1), read on 2026-12-23. Octets are little endian;
an address and an identifier are shown as networks show them, the most
significant octet first.

A frame (``frame_of``) is a header of one octet, its content and a message
integrity code (MIC) of four. A data frame (``Data``) gives in the clear its
device's address, the low 16 bits of its counter, its port and its size, and
hides its content, encrypted by AES in counter mode under the device's
AppSKey, or NwkSKey for the network's commands on port 0. A join request
(``JoinRequest``) is in the clear; its answer (``JoinAccept``) is sealed
under the device's AppKey.

``Device`` is a device whose session keys the user typed (lorakeys.py). A
data frame is its own only where its MIC passes under its NwkSKey
(``opened``), which proves its address, its counter and its whole content;
the counter's high 16 bits, which no frame carries, are those that make it
pass. Nothing is ever tried but the keys typed for that address. An AppSKey
mistyped cannot be told: the content is then wrong, though the MIC passes.

An uplink comes with plain chirps, a downlink with inverted ones and without
a CRC: a frame that says otherwise, a relay's among them, is no frame of
LoRaWAN's to read. LoRaWAN 1.1's keys are not taken.

``Devices`` keeps what is known of each device. Nothing here is logged.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

SYNC_WORD = 0x34            # the public networks'
BANDWIDTH_HZ = 125_000.0
NO_MODULE = "python3-cryptography is missing"
JOIN_REQUEST, JOIN_ACCEPT, UPLINK, DOWNLINK, CONFIRMED_UPLINK, CONFIRMED_DOWNLINK = range(6)      # the frames' types
MIC_SIZE = 4
LEAST_DATA = 12             # a data frame's octets at least: its header, its address, control and counter, its MIC
JOIN_REQUEST_SIZE = 23
JOIN_ACCEPT_SIZES = (17, 33)        # without and with its list of frequencies
HIGH_TRIED = 256            # the values of the counter's high 16 bits tried on a device not yet heard
TEXT_LEAST = 3              # the characters that make a content a text, at least
DEVICES_MAX = 2_000


@dataclass(frozen=True)
class Data:
    """A data frame: its direction, whether its receiver must acknowledge
    it, its device's address, whether it acknowledges one, its counter's low
    16 bits, its port, None without one, its content, encrypted, and the
    frame as its MIC covers it, with that MIC."""

    downlink: bool
    confirmed: bool
    address: int
    acknowledges: bool
    counter: int
    port: int | None
    content: bytes
    covered: bytes
    mic: bytes


@dataclass(frozen=True)
class JoinRequest:
    """A device's request to join a network: the identifiers of the server
    that knows it and its own, and the request's number."""

    join_eui: int
    dev_eui: int
    nonce: int


@dataclass(frozen=True)
class JoinAccept:
    """A network's answer to a join request, sealed."""

    sealed: bytes


@dataclass(frozen=True, repr=False)
class Device:
    """A device under the name that the user gives it, its address and its
    session keys, never shown when printed."""

    name: str
    address: int
    network_key: bytes
    application_key: bytes

    def __repr__(self) -> str:
        return "Device(...)"


def address_text(address: int) -> str:
    return f"{address:08X}"


def eui_text(eui: int) -> str:
    return "-".join(f"{octet:02X}" for octet in eui.to_bytes(8, "big"))


def frame_of(payload: bytes, inverted: bool, has_crc: bool) -> Data | JoinRequest | JoinAccept | None:
    """The frame of a payload, or None where it is none that this module
    reads: another version, a reserved or proprietary type, fields that do
    not fit, or a direction that its chirps and its CRC deny."""
    if not payload or payload[0] & 0x1F:        # reserved bits and the major version, all zero
        return None
    kind = payload[0] >> 5
    if inverted == has_crc or inverted != (kind in (JOIN_ACCEPT, DOWNLINK, CONFIRMED_DOWNLINK)):
        return None
    if kind == JOIN_REQUEST:
        if len(payload) != JOIN_REQUEST_SIZE:
            return None
        return JoinRequest(int.from_bytes(payload[1:9], "little"), int.from_bytes(payload[9:17], "little"),
                           int.from_bytes(payload[17:19], "little"))
    if kind == JOIN_ACCEPT:
        return JoinAccept(payload[1:]) if len(payload) in JOIN_ACCEPT_SIZES else None
    if kind > CONFIRMED_DOWNLINK or len(payload) < LEAST_DATA:
        return None
    covered, mic = payload[:-MIC_SIZE], payload[-MIC_SIZE:]
    control = covered[5]
    rest = covered[8:]
    options = control & 0x0F
    if options > len(rest):
        return None
    port = rest[options] if len(rest) > options else None
    if port == 0 and options:       # the network's commands in both places, which the specification forbids
        return None
    return Data(inverted, kind in (CONFIRMED_UPLINK, CONFIRMED_DOWNLINK), int.from_bytes(covered[1:5], "little"),
                bool(control & 0x20), int.from_bytes(covered[6:8], "little"), port, rest[options + 1:], covered, mic)


def _block(first: int, frame: Data, counter: int, last: int) -> bytes:
    """The block that begins the MIC's data (first 0x49) or the content's
    encryption (0x01)."""
    return (bytes([first, 0, 0, 0, 0, frame.downlink]) + frame.address.to_bytes(4, "little")
            + counter.to_bytes(4, "little") + bytes([0, last]))


def opened(frame: Data, device: Device, high: int | None = None) -> tuple[int, bytes] | None:
    """A frame's whole counter and its content in the clear, where its MIC
    passes under the device's keys, None where it does not. ``high`` is the
    high half of the counter that the device was last heard with, tried
    first with the next one. Raises ImportError without
    python3-cryptography."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.cmac import CMAC

    if frame.address != device.address:
        return None
    first = () if high is None else (high, (high + 1) & 0xFFFF)
    for half in (*first, *(each for each in range(HIGH_TRIED) if each not in first)):
        counter = half << 16 | frame.counter
        code = CMAC(algorithms.AES(device.network_key))
        code.update(_block(0x49, frame, counter, len(frame.covered)) + frame.covered)
        if code.finalize()[:MIC_SIZE] != frame.mic:
            continue
        key = device.application_key if frame.port else device.network_key
        # Counter mode from the specification's first block: 255 octets never carry beyond its last one.
        cipher = Cipher(algorithms.AES(key), modes.CTR(_block(0x01, frame, counter, 1)))
        return counter, cipher.encryptor().update(frame.content)
    return None


def content_text(content: bytes) -> str:
    """A content as shown: its octets, then its text where it is one."""
    shown = content.hex(" ").upper()
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return shown
    return f'{shown} "{text}"' if len(text) >= TEXT_LEAST and text.isprintable() else shown


def _size(count: int) -> str:
    return f"{count} byte{'' if count == 1 else 's'}"


@dataclass
class _Known:
    """What is known of a device, and when it was last heard."""

    fields: dict[str, Any]
    heard_s: float = 0.0


class Devices:
    """The devices heard (module docstring), each under a key of its own:
    one whose keys are known by its name, any other by its address or, in a
    join request, its identifier."""

    def __init__(self) -> None:
        self._known: dict[str, _Known] = {}                             # the latest heard last
        self._latest: dict[tuple[int, bool], tuple[bytes, bool]] = {}   # an address' latest frame each way, its read
        self._high: dict[tuple[str, bool], int] = {}                    # a named device's counter's high half

    def forget(self, now_s: float, after_s: float) -> None:
        """Let go of the devices heard long ago."""
        for key in [key for key, known in self._known.items() if now_s - known.heard_s > after_s]:
            del self._known[key]
        while len(self._latest) > DEVICES_MAX:
            del self._latest[next(iter(self._latest))]

    def _heard(self, key: str, now_s: float) -> dict[str, Any]:
        known = self._known.pop(key, None) or _Known({"frames": 0})
        self._known[key] = known
        known.heard_s = now_s
        known.fields["frames"] += 1
        while len(self._known) > DEVICES_MAX:
            del self._known[next(iter(self._known))]
        return known.fields

    def join(self, request: JoinRequest, now_s: float) -> tuple[str, dict[str, Any], str]:
        """Take a join request: its device's key, its fields and what it says."""
        name = eui_text(request.dev_eui)
        fields = self._heard(name, now_s)
        fields.update({"address": name, "join_eui": eui_text(request.join_eui)})
        return name, dict(fields), f"DevEUI {name}, JoinEUI {fields['join_eui']}"

    def read(self, frame: Data, devices: Sequence[Device], now_s: float) -> tuple[str, dict[str, Any], str]:
        """Take a data frame: its device's key, its fields and what it says,
        "" for one sent again as it was, unless a key given since reads it."""
        address, found, name, why = address_text(frame.address), None, None, ""
        try:
            for device in devices:
                found = opened(frame, device, self._high.get((device.name, frame.downlink)))
                if found is not None:
                    name = device.name
                    self._high[name, frame.downlink] = found[0] >> 16
                    break
        except ImportError:
            why = f" ({NO_MODULE})"
        way = frame.address, frame.downlink
        sent, was_read = self._latest.pop(way, (b"", False))
        again = sent == frame.covered + frame.mic
        self._latest[way] = frame.covered + frame.mic, found is not None or (again and was_read)
        key = address if name is None else f"{address} {name}"
        if name is not None and key not in self._known:
            self._known.pop(address, None)      # it was heard under its address alone until now
        fields = self._heard(key, now_s)
        counter = frame.counter if found is None else found[0]
        fields.update({"address": address, "encrypted": found is None, "counter": counter,
                       "size_bytes": len(frame.content)})
        if name is not None:
            fields["name"] = name
        if frame.port is not None:
            fields["port"] = frame.port
        way_text = ("Confirmed " if frame.confirmed else "") + ("downlink" if frame.downlink else "uplink")
        says = way_text[0].upper() + way_text[1:] + f" {counter}"
        if frame.port is not None:
            says += f", port {frame.port}"
        if frame.acknowledges:
            says += ", acknowledges"
        if not frame.content:
            says += ", no content"
        elif found is None:
            says += f", {_size(len(frame.content))}, encrypted{why}"
        else:
            says += f"{', network commands' if frame.port == 0 else ''}: {content_text(found[1])}"
        return key, dict(fields), "" if again and (was_read or found is None) else says
