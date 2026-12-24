"""WSJT-X's network messages (docs/design/plugins.md, FT8 and WSPR's saved
journal and outputs, pull request 6b): the datagrams that FT8, FT4 and
WSPR's local output WSJT-X (UDP) sends to 127.0.0.1, which GridTracker, JTAlert
and other programs read from WSJT-X, and what it does with those that
they send back.

The layouts are those that WSJT-X's ``Network/NetworkMessage.hpp``
documents, at the commit that ``ft8plugin.WSJTX_COMMIT`` names, read as
facts, none of its code copied: each datagram is big-endian, QDataStream's
serialisation of schema 3, a header of the magic number, the schema and
the message's type, then the sender's Id, a ``utf8`` field (a 32-bit
length and its bytes, 0xFFFFFFFF for a null one), then the message's
fields; a time of day (``QTime``) is a 32-bit count of milliseconds since
midnight, a ``float`` a 64-bit double, a ``bool`` one byte.

What it sends (``Session``): for each mode, as its first message comes,
a Heartbeat and a Status, under an Id of its own, ``Radiolack FT8``,
``Radiolack FT4`` or ``Radiolack WSPR``; a Status again before a message whose dial is not the
one its mode's latest Status gave; each message as WSJT-X's Decode, or
WSPRDecode for WSPR, Off air set for a recording's; every mode's
Heartbeat and Status every ``PULSE_S``, so that a reader that starts
later, or starts again, soon knows the dial and the mode, as WSJT-X's
Status, sent as each decoding begins and ends, tells it; Clear then Close
as the output closes. Its Status says what a receiver says: no call sign,
no grid, never enabled to transmit nor transmitting.

What it reads, as readers send to the port that it sends from: the
header and the message's type, a datagram that is not one, or whose
fields stop short, malformed (``receive`` False), which the output logs at
most once a minute; Reply, Halt Tx and Free Text, which ask WSJT-X to
transmit or to change what it transmits, handed to ``transmit.request``,
which refuses them and counts them for the plugins state's ``refused``,
their content neither kept nor logged; every other message, and every
type that WSJT-X may add later, discarded, as its rule 1 asks, Replay
among them, which asks for the messages decoded before: a reader has
those decoded from then on.
"""

from __future__ import annotations

import math
import struct
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

from .. import __version__, transmit

MAGIC = 0xADBCCBDA              # never changes, NetworkMessage.hpp says
SCHEMA = 3                      # QDataStream's Qt_5_4, the schema that WSJT-X speaks
PULSE_S = 15.0                  # a Heartbeat this often, NetworkMessage::pulse, and a Status with it
NOT_APPLICABLE = 0xFFFFFFFF     # a quint32 that does not apply: Status's Frequency Tolerance and T/R Period
NULL_TEXT = 0xFFFFFFFF          # a utf8 field's length for a null text
ID_PREFIX = "Radiolack"         # each mode's Id: "Radiolack FT8"
ORIGIN = "wsjtx"                # who asks to transmit, for transmit.request

# The message types, by their value (NetworkMessage.hpp's enumeration).
HEARTBEAT, STATUS, DECODE, CLEAR, REPLY, QSO_LOGGED, CLOSE, REPLAY, HALT_TX, FREE_TEXT, WSPR_DECODE = range(11)
TRANSMITTING = (REPLY, HALT_TX, FREE_TEXT)  # what asks WSJT-X to transmit or to change what it transmits
MODE_CHARACTERS = {"FT8": "~", "FT4": "+"}    # Decode's Mode: the band activity's character for the mode


@dataclass(frozen=True)
class Spot:
    """A message decoded, as Decode and WSPRDecode carry it: its ``mode``,
    FT8, FT4 or WSPR, its slot's start ``t0_s`` (Unix time), its dial, its
    signal-to-noise ratio, time offset and audio frequency, its text, and
    for WSPR its call sign, locator, power and drift; ``recorded`` for a
    message of a recording, which WSJT-X marks off air."""

    mode: str
    t0_s: float
    dial_hz: int
    snr_db: int
    dt_s: float
    audio_hz: float
    text: str
    call: str = ""
    locator: str = ""
    dbm: int = 0
    drift_hz: float = 0.0
    recorded: bool = False


class _Writer:
    """A message's fields in QDataStream's big-endian serialisation."""

    def __init__(self, kind: int, ident: str) -> None:
        self._parts: list[bytes] = [struct.pack(">III", MAGIC, SCHEMA, kind)]
        self.utf8(ident)

    def quint8(self, value: int) -> _Writer:
        self._parts.append(struct.pack(">B", value))
        return self

    def quint32(self, value: int) -> _Writer:
        self._parts.append(struct.pack(">I", value))
        return self

    def qint32(self, value: int) -> _Writer:
        self._parts.append(struct.pack(">i", value))
        return self

    def quint64(self, value: int) -> _Writer:
        self._parts.append(struct.pack(">Q", value))
        return self

    def boolean(self, value: bool) -> _Writer:
        return self.quint8(1 if value else 0)

    def double(self, value: float) -> _Writer:
        self._parts.append(struct.pack(">d", value))
        return self

    def utf8(self, text: str) -> _Writer:
        data = text.encode("utf-8", errors="replace")
        self._parts.append(struct.pack(">I", len(data)) + data)
        return self

    def qtime(self, time_s: float) -> _Writer:
        """``time_s``'s time of day in UTC, in milliseconds since midnight."""
        moment = datetime.fromtimestamp(time_s, timezone.utc)
        return self.quint32(((moment.hour * 60 + moment.minute) * 60 + moment.second) * 1000
                            + moment.microsecond // 1000)

    def bytes(self) -> bytes:
        return b"".join(self._parts)


def heartbeat(ident: str) -> bytes:
    """Heartbeat: the Id, the highest schema spoken, the version and the revision."""
    return _Writer(HEARTBEAT, ident).quint32(SCHEMA).utf8(__version__).utf8("").bytes()


def status(ident: str, mode: str, dial_hz: int) -> bytes:
    """Status of a receiver on ``mode`` at ``dial_hz``: no call sign nor
    grid, never enabled to transmit nor transmitting; its Frequency
    Tolerance and T/R Period not applicable, as WSJT-X sends them in FT8,
    FT4 and WSPR, whose T/R period box it hides (mainwindow.cpp's
    statusUpdate and displayWidgets, at ft8plugin.WSJTX_COMMIT)."""
    writer = _Writer(STATUS, ident).quint64(max(0, int(dial_hz))).utf8(mode)
    writer.utf8("").utf8("").utf8(mode)                         # DX call, report, Tx mode
    writer.boolean(False).boolean(False).boolean(False)         # Tx enabled, transmitting, decoding
    writer.quint32(0).quint32(0)                                # Rx DF, Tx DF
    writer.utf8("").utf8("").utf8("")                           # DE call, DE grid, DX grid
    writer.boolean(False).utf8("").boolean(False).quint8(0)     # Tx watchdog, sub-mode, fast mode, special operation
    writer.quint32(NOT_APPLICABLE).quint32(NOT_APPLICABLE)
    return writer.utf8("").utf8("").bytes()                     # configuration name, Tx message


def decode(ident: str, spot: Spot) -> bytes:
    """Decode of an FT8 or FT4 message: new, its slot's time, its SNR, time
    offset, audio frequency, mode character and text, never of low
    confidence, off air for a recording's."""
    return (_Writer(DECODE, ident).boolean(True).qtime(spot.t0_s).qint32(int(spot.snr_db))
            .double(float(spot.dt_s)).quint32(max(0, int(round(spot.audio_hz))))
            .utf8(MODE_CHARACTERS.get(spot.mode, spot.mode)).utf8(spot.text).boolean(False)
            .boolean(spot.recorded).bytes())


def wspr_decode(ident: str, spot: Spot) -> bytes:
    """WSPRDecode of a WSPR spot: new, its even minute, its SNR, time
    offset, frequency on the air in hertz, drift, call sign, grid and
    power, off air for a recording's."""
    return (_Writer(WSPR_DECODE, ident).boolean(True).qtime(spot.t0_s).qint32(int(spot.snr_db))
            .double(float(spot.dt_s)).quint64(max(0, int(round(spot.dial_hz + spot.audio_hz))))
            .qint32(int(round(spot.drift_hz))).utf8(spot.call).utf8(spot.locator).qint32(int(spot.dbm))
            .boolean(spot.recorded).bytes())


def clear(ident: str) -> bytes:
    return _Writer(CLEAR, ident).bytes()


def close(ident: str) -> bytes:
    return _Writer(CLOSE, ident).bytes()


class _Reader:
    """A datagram's fields read in turn; ValueError where they stop short."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._at = 0

    def _take(self, size: int) -> bytes:
        if self._at + size > len(self._data):
            raise ValueError("the datagram stops short")
        part = self._data[self._at:self._at + size]
        self._at += size
        return part

    def quint32(self) -> int:
        return struct.unpack(">I", self._take(4))[0]

    def skip(self, size: int) -> None:
        self._take(size)

    def utf8(self) -> None:
        """Skip a utf8 field, its content never read."""
        size = self.quint32()
        if size != NULL_TEXT:
            self._take(size)


def read_header(data: bytes) -> tuple[int, _Reader]:
    """A datagram's message type, and the reader past its Id; ValueError
    for one that is not WSJT-X's or that stops short."""
    reader = _Reader(data)
    if reader.quint32() != MAGIC:
        raise ValueError("not a WSJT-X message")
    if reader.quint32() < 1:
        raise ValueError("an unknown schema")
    kind = reader.quint32()
    reader.utf8()
    return kind, reader


def _read_transmitting(kind: int, reader: _Reader) -> None:
    """Check that a message that asks to transmit holds its fields,
    reading none of what they say; ValueError where they stop short."""
    if kind == REPLY:      # time, SNR, time offset, frequency, mode, message, low confidence, modifiers
        reader.skip(4 + 4 + 8 + 4)
        reader.utf8()
        reader.utf8()
        reader.skip(1 + 1)
    elif kind == HALT_TX:  # auto Tx only
        reader.skip(1)
    else:                  # Free Text: its text and whether to send it
        reader.utf8()
        reader.skip(1)


class Session:
    """What WSJT-X (UDP) sends and reads for the plugin ``plugin_id`` on
    the radio ``radio`` (module docstring), on its output's event loop:
    ``frames`` gives the datagrams of a block's frames, each with its
    ``spot``, ``pulse`` those of every ``PULSE_S``, ``close`` the last;
    ``receive`` takes a datagram that a reader sent, False for a malformed
    one. ``request`` is ``transmit.request``, which a test may replace with
    a stand-in that counts."""

    pulse_s = PULSE_S

    def __init__(self, radio: int, plugin_id: str,
                 request: Callable[[str, str, int, bytes], str] = transmit.request) -> None:
        self._radio = radio
        self._plugin_id = plugin_id
        self._request = request
        self._dials: dict[str, int] = {}        # each mode announced, and its latest Status's dial

    @staticmethod
    def ident(mode: str) -> str:
        return f"{ID_PREFIX} {mode}"

    def frames(self, frames: Sequence[object]) -> list[bytes]:
        datagrams: list[bytes] = []
        for frame in frames:
            spot = getattr(frame, "spot", None)
            if not isinstance(spot, Spot) or not math.isfinite(spot.t0_s):
                continue
            ident = self.ident(spot.mode)
            if spot.mode not in self._dials:
                datagrams.append(heartbeat(ident))
            if self._dials.get(spot.mode) != spot.dial_hz:
                self._dials[spot.mode] = spot.dial_hz
                datagrams.append(status(ident, spot.mode, spot.dial_hz))
            datagrams.append(decode(ident, spot) if spot.mode in MODE_CHARACTERS else wspr_decode(ident, spot))
        return datagrams

    def pulse(self) -> list[bytes]:
        return [datagram for mode, dial_hz in self._dials.items()
                for datagram in (heartbeat(self.ident(mode)), status(self.ident(mode), mode, dial_hz))]

    def close(self) -> list[bytes]:
        datagrams = [datagram for mode in self._dials
                     for datagram in (clear(self.ident(mode)), close(self.ident(mode)))]
        self._dials.clear()
        return datagrams

    def receive(self, data: bytes) -> bool:
        """Take a datagram that a reader sent: one that asks to transmit
        handed to ``transmit.request``, which refuses it, the rest
        discarded; False, doing nothing, for a malformed one."""
        try:
            kind, reader = read_header(data)
            if kind in TRANSMITTING:
                _read_transmitting(kind, reader)
        except ValueError:
            return False
        if kind in TRANSMITTING:
            self._request(ORIGIN, self._plugin_id, self._radio, data)
        return True
