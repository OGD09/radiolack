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

``Joiner`` is a device whose AppKey the user typed, by its identifier. Its
session keys come from a join heard whole: its request, whose MIC passes
under the AppKey and which gives a number, and the network's answer within
``ACCEPT_S``, whose MIC passes too and which gives the rest (``session``).
They are given back to be kept (``Told.learned``) once a frame has passed
under them, never before: a request missed between the two would make wrong
ones. The latest kept are tried beside those of a join just heard, and an
AppKey removed, or typed again, takes its session with it
(``forget_sessions``).

An uplink comes with plain chirps, a downlink with inverted ones and without
a CRC: a frame that says otherwise, a relay's among them, is no frame of
LoRaWAN's to read. LoRaWAN 1.1's keys are not taken.

``Devices`` keeps what is known of each device. A frame whose counter goes
back says so: it was sent again after others, by its device or another
sender, or its device started again. Nothing here is logged.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator, Sequence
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
# A network answers a join request 5 or 6 s after its end, for 2 s at most: a device asks again no sooner.
ACCEPT_S = 10.0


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
    that knows it and its own, and the request's number, with the frame as
    its MIC covers it, and that MIC."""

    join_eui: int
    dev_eui: int
    nonce: int
    covered: bytes
    mic: bytes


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


@dataclass(frozen=True, repr=False)
class Joiner:
    """A device that joins under the AppKey typed, with the name that the
    user gives it, its identifier and the session of its latest join heard,
    if any; its keys never shown when printed."""

    name: str
    dev_eui: int
    app_key: bytes
    session: Device | None = None

    def __repr__(self) -> str:
        return "Joiner(...)"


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
                           int.from_bytes(payload[17:19], "little"), payload[:-MIC_SIZE], payload[-MIC_SIZE:])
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


def _code(key: bytes, covered: bytes) -> bytes:
    """The MIC of ``covered`` under ``key``."""
    from cryptography.hazmat.primitives.ciphers import algorithms
    from cryptography.hazmat.primitives.cmac import CMAC

    code = CMAC(algorithms.AES(key))
    code.update(covered)
    return code.finalize()[:MIC_SIZE]


def asked(request: JoinRequest, joiner: Joiner) -> bool:
    """Whether a join request is ``joiner``'s: its identifier, and its MIC
    under the AppKey. Raises ImportError without python3-cryptography."""
    return request.dev_eui == joiner.dev_eui and _code(joiner.app_key, request.covered) == request.mic


def session(accept: JoinAccept, joiner: Joiner, nonce: int) -> Device | None:
    """The session that a network's answer opens for ``joiner``, whose
    request had the number ``nonce``; None where its MIC does not pass under
    the AppKey. Raises ImportError without python3-cryptography."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    # Block by block, the electronic codebook: the network seals its answer by AES's decryption, so that a device
    # needs its encryption alone.
    cipher = Cipher(algorithms.AES(joiner.app_key), modes.ECB())
    clear = cipher.encryptor().update(accept.sealed)
    fields, mic = clear[:-MIC_SIZE], clear[-MIC_SIZE:]
    if _code(joiner.app_key, bytes([JOIN_ACCEPT << 5]) + fields) != mic:
        return None
    tail = fields[:6] + nonce.to_bytes(2, "little") + bytes(7)       # its number, the network's and the request's
    network_key, application_key = (cipher.encryptor().update(bytes([first]) + tail) for first in (0x01, 0x02))
    return Device(joiner.name, int.from_bytes(fields[6:10], "little"), network_key, application_key)


def opened(frame: Data, device: Device, high: int | None = None) -> tuple[int, bytes] | None:
    """A frame's whole counter and its content in the clear, where its MIC
    passes under the device's keys, None where it does not. ``high`` is the
    high half of the counter that the device was last heard with, tried
    first with the next one. Raises ImportError without
    python3-cryptography."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    if frame.address != device.address:
        return None
    first = () if high is None else (high, (high + 1) & 0xFFFF)
    for half in (*first, *(each for each in range(HIGH_TRIED) if each not in first)):
        counter = half << 16 | frame.counter
        if _code(device.network_key, _block(0x49, frame, counter, len(frame.covered)) + frame.covered) != frame.mic:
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


@dataclass(frozen=True)
class Told:
    """What a frame told of a device: the key that the device goes by, its
    fields, what the frame says, whether it was sent ``again`` as it was,
    which a key given since does not read, and the key under which it was
    heard before its keys read it, if any; ``learned``, the device with the session of
    its latest join, to keep."""

    key: str
    fields: dict[str, Any]
    says: str
    again: bool = False
    unread: str | None = None
    learned: Joiner | None = dataclasses.field(default=None, repr=False)


class Devices:
    """The devices heard (module docstring), each under a key of its own:
    one that joins by its identifier, one whose session keys are typed by
    its name, any other by its address."""

    def __init__(self) -> None:
        self._known: dict[str, _Known] = {}                             # the latest heard last
        self._latest: dict[tuple[int, bool], tuple[bytes, bool]] = {}   # an address' latest frame each way, its read
        self._counters: dict[tuple[str, int, bool], int] = {}           # a named device's latest, by address, each way
        self._asked: dict[int, tuple[int, float]] = {}                  # a joiner's latest request, its number and time
        self._sessions: dict[tuple[int, bytes], Device] = {}            # a joiner's, by its identifier and AppKey

    def forget(self, now_s: float, after_s: float) -> None:
        """Let go of the devices heard long ago, up to the first heard
        since."""
        while self._known and now_s - next(iter(self._known.values())).heard_s > after_s:
            del self._known[next(iter(self._known))]
        while len(self._latest) > DEVICES_MAX:
            del self._latest[next(iter(self._latest))]

    def forget_sessions(self, before: Sequence[Joiner], joiners: Sequence[Joiner]) -> None:
        """Forget the sessions heard under the AppKeys of ``before`` that
        ``joiners`` has no more, or that their user typed again since, which
        leaves them without the session kept beside them."""
        kept = {(each.dev_eui, each.app_key): each.session for each in joiners}
        for each in before:
            key = each.dev_eui, each.app_key
            if key not in kept or (each.session is not None and kept[key] is None):
                self._sessions.pop(key, None)

    def _heard(self, key: str, now_s: float) -> dict[str, Any]:
        known = self._known.pop(key, None) or _Known({"frames": 0})
        self._known[key] = known
        known.heard_s = now_s
        known.fields["frames"] += 1
        while len(self._known) > DEVICES_MAX:
            del self._known[next(iter(self._known))]
        return known.fields

    def join(self, request: JoinRequest, joiners: Sequence[Joiner], now_s: float) -> Told:
        """Take a join request, in the clear, its device named where its
        AppKey was typed."""
        eui, named = eui_text(request.dev_eui), None
        try:
            named = next((each for each in joiners if asked(request, each)), None)
        except ImportError:
            pass        # it shows by its identifier, as any other's
        fields = self._heard(eui, now_s)
        fields["join_eui"] = eui_text(request.join_eui)
        if named is None:
            fields.setdefault("address", eui)
        else:
            self._asked[named.dev_eui] = request.nonce, now_s
            fields.update({"name": named.name, "dev_eui": eui})
        return Told(eui, dict(fields), f"DevEUI {eui}, JoinEUI {fields['join_eui']}")

    def accept(self, answer: JoinAccept, joiners: Sequence[Joiner], now_s: float) -> Told | str:
        """Take a network's answer to a join: the device that it lets in,
        where its AppKey was typed, else what the frame says, as it names
        nobody in the clear: of several devices that share an AppKey, the
        latest whose request was heard, and none of them without one."""

        def asked_s(joiner: Joiner) -> float:
            """When its request was heard, if this may answer it."""
            when_s = self._asked.get(joiner.dev_eui, (0, float("-inf")))[1]
            return when_s if 0 <= now_s - when_s <= ACCEPT_S else float("-inf")

        try:
            for joiner in sorted(joiners, key=asked_s, reverse=True):
                found = session(answer, joiner, self._asked.get(joiner.dev_eui, (0, 0.0))[0])
                if found is not None:
                    break
            else:
                return "Join accept, encrypted"
        except ImportError:
            return f"Join accept, encrypted ({NO_MODULE})"
        heard = asked_s(joiner) > float("-inf")
        if heard:
            self._sessions[joiner.dev_eui, joiner.app_key] = found
            for counted in [each for each in self._counters if each[0] == joiner.name]:
                del self._counters[counted]     # they begin again, at the same address or another
        elif sum(other.app_key == joiner.app_key for other in joiners) > 1:
            return f"Join accept, address {address_text(found.address)}, its request not heard"
        eui, address = eui_text(joiner.dev_eui), address_text(found.address)
        fields = self._heard(eui, now_s)
        fields.update({"name": joiner.name, "dev_eui": eui, "address": address})
        return Told(eui, dict(fields), f"Join accept, address {address}{'' if heard else ', its request not heard'}")

    def _candidates(self, frame: Data, devices: Sequence[Device],
                    joiners: Sequence[Joiner]) -> Iterator[tuple[Device, Joiner | None]]:
        """The keys to try on a frame: the devices typed, then each joiner's
        latest session, heard here or kept."""
        for device in devices:
            yield device, None
        for joiner in joiners:
            heard = self._sessions.get((joiner.dev_eui, joiner.app_key))
            for each in dict.fromkeys((heard, joiner.session)):
                if each is not None:
                    yield dataclasses.replace(each, name=joiner.name), joiner

    def read(self, frame: Data, devices: Sequence[Device], now_s: float, joiners: Sequence[Joiner] = ()) -> Told:
        """Take a data frame."""
        address, found, name, why = address_text(frame.address), None, None, ""
        joined, learned, latest = None, None, None
        try:
            for device, joiner in self._candidates(frame, devices, joiners):
                counted = device.name, device.address, frame.downlink
                latest = self._counters.get(counted)
                found = opened(frame, device, None if latest is None else latest >> 16)
                if found is not None:
                    name, joined = device.name, joiner
                    self._counters[counted] = found[0]
                    if joiner is not None and device != (
                            joiner.session and dataclasses.replace(joiner.session, name=joiner.name)):
                        learned = dataclasses.replace(joiner, session=device)
                    break
        except ImportError:
            why = f" ({NO_MODULE})"
        way = frame.address, frame.downlink
        sent, was_read = self._latest.pop(way, (b"", False))
        again = sent == frame.covered + frame.mic
        self._latest[way] = frame.covered + frame.mic, found is not None or (again and was_read)
        eui = None if joined is None else eui_text(joined.dev_eui)
        key = eui or (address if name is None else f"{address} {name}")
        fields = self._heard(key, now_s)
        unread = None
        if name is not None and (fields.get("address") != address or "counter" not in fields):
            self._known.pop(address, None)      # it was heard under its address alone until now
            unread = address
        counter = frame.counter if found is None else found[0]
        fields.update({"address": address, "encrypted": found is None, "counter": counter,
                       "size_bytes": len(frame.content)})
        if name is not None:
            fields["name"] = name
        if eui is not None:
            fields["dev_eui"] = eui
        if frame.port is not None:
            fields["port"] = frame.port
        way_text = ("Confirmed " if frame.confirmed else "") + ("downlink" if frame.downlink else "uplink")
        says = way_text[0].upper() + way_text[1:] + f" {counter}"
        if found is not None and latest is not None and counter < latest:
            says += f", counter back from {latest}"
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
        return Told(key, dict(fields), says, again and (was_read or found is None), unread, learned)
