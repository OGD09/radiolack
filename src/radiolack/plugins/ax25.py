"""HDLC's frames and AX.25's, a block that the plugins share
(docs/design/plugins.md, APRS, Decoding): APRS's first, AIS's later.

A station sends its frames as HDLC lays them out on the air: a flag,
0x7E, between frames and before the first, the frame's bytes, each least
significant bit first, with a zero stuffed after any five ones in a row so
that no flag shows within, then its frame check sequence (FCS), the CRC-16
that HDLC uses: the reflected polynomial x^16 + x^12 + x^5 + 1 (0x8408),
starting from 0xFFFF, the result inverted, sent low byte first. Over 1200
bauds' AFSK the bits travel in NRZI: a zero changes the tone, a one keeps
it.

``HdlcDecoder`` takes the tones that a demodulator decides, one bit period
after another, and returns the frames whose FCS holds and whose layout is
AX.25's for a UI frame, the only kind APRS sends: two to ten addresses of
six characters, capitals, digits and spaces, each shifted left by a bit,
the spaces only after the call sign, then an SSID byte whose least
significant bit, the extension bit, is set on the last address alone; the
control byte 0x03 and the protocol identifier 0xF0; then the information
field, 256 bytes at most. Noise brings candidates between flags every few
seconds, one in 65,536 of which passes the FCS: the layout's checks keep
them out. A frame that fails any check is dropped silently.

``Packet`` is a frame so accepted: its addresses, source, destination and
digipeaters, and its information field; ``tnc2`` writes it as TNC2 does,
the line that APRS's programs read and that a saved journal holds.
"""

from __future__ import annotations

from dataclasses import dataclass

FLAG = 0x7E
UI_CONTROL = 0x03
NO_LAYER_3 = 0xF0               # the protocol identifier: no layer 3, as APRS sends
FCS_GOOD = 0xF0B8               # the CRC of a frame followed by its own FCS
ADDRESS_BYTES = 7
MIN_ADDRESSES = 2               # a destination and a source
MAX_ADDRESSES = 10              # and up to eight digipeaters
MAX_INFORMATION = 256
MIN_FRAME = MIN_ADDRESSES * ADDRESS_BYTES + 2 + 2      # addresses, control and protocol, FCS
MAX_FRAME = MAX_ADDRESSES * ADDRESS_BYTES + 2 + MAX_INFORMATION + 2
CALL_SIGN_CHARACTERS = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")


def _table() -> tuple[int, ...]:
    table = []
    for byte in range(256):
        crc = byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
        table.append(crc)
    return tuple(table)


_CRC_TABLE = _table()


def crc(data: bytes, start: int = 0xFFFF) -> int:
    """The running CRC of ``data``, not yet inverted: a frame's FCS is
    ``crc(frame) ^ 0xFFFF``, and a frame followed by its FCS gives
    ``FCS_GOOD``."""
    for byte in data:
        start = (start >> 8) ^ _CRC_TABLE[(start ^ byte) & 0xFF]
    return start


def fcs(data: bytes) -> bytes:
    """The FCS that follows ``data`` on the air, its low byte first."""
    return (crc(data) ^ 0xFFFF).to_bytes(2, "little")


@dataclass(frozen=True)
class Address:
    """An address of a frame: its call sign, its SSID, 0 to 15, and its
    high bit: for a digipeater, that it has repeated the frame; for the
    destination and the source, AX.25's command and response bits."""

    call_sign: str
    ssid: int
    high: bool

    def __str__(self) -> str:
        return self.call_sign if self.ssid == 0 else f"{self.call_sign}-{self.ssid}"


@dataclass(frozen=True)
class Packet:
    """A UI frame accepted (module docstring): ``destination``, ``source``,
    the digipeaters in ``path``, the ``information`` field, and ``end``,
    where its closing flag ended, in the demodulator's samples since it
    began."""

    destination: Address
    source: Address
    path: tuple[Address, ...]
    information: bytes
    end: int = 0

    def tnc2(self, raw: bool = False) -> str:
        """The packet as TNC2 writes it: ``SOURCE>DESTINATION,PATH:INFO``,
        a digipeater that repeated it marked by an asterisk after the
        latest such, and the information's bytes outside printable ASCII
        written ``<0xNN>``, for the eye; or, ``raw``, the information's
        bytes as they came, for APRS's programs, such as Mic-E's 0x1C to
        0x1F, read as UTF-8 and those that are not UTF-8 kept as Python's
        surrogate escapes, which a file written with them gives back."""
        head = f"{self.source}>{self.destination}"
        repeated = max((index for index, digipeater in enumerate(self.path) if digipeater.high), default=-1)
        for index, digipeater in enumerate(self.path):
            head += f",{digipeater}" + ("*" if index == repeated else "")
        information = (self.information.decode("utf-8", errors="surrogateescape") if raw
                       else printable(self.information))
        return f"{head}:{information}"


def printable(data: bytes) -> str:
    """``data`` as text, its bytes outside printable ASCII written ``<0xNN>``."""
    return "".join(chr(byte) if 0x20 <= byte <= 0x7E else f"<0x{byte:02x}>" for byte in data)


def _address(field: bytes) -> Address | None:
    """An address's seven bytes read, or None where they break its layout."""
    characters = bytes(byte >> 1 for byte in field[:6])
    if any(byte & 1 for byte in field[:6]):
        return None
    call_sign = characters.rstrip(b" ")
    if not call_sign or any(character not in CALL_SIGN_CHARACTERS for character in call_sign):
        return None
    last = field[6]
    return Address(call_sign.decode("ascii"), (last >> 1) & 0x0F, bool(last & 0x80))


def parse(frame: bytes, end: int = 0) -> Packet | None:
    """The packet that ``frame``, its FCS left out, carries, or None where
    it is not an AX.25 UI frame of APRS's kind."""
    addresses: list[Address] = []
    offset = 0
    while True:
        if offset + ADDRESS_BYTES > len(frame) or len(addresses) == MAX_ADDRESSES:
            return None
        field = frame[offset:offset + ADDRESS_BYTES]
        address = _address(field)
        if address is None:
            return None
        addresses.append(address)
        offset += ADDRESS_BYTES
        if field[6] & 1:
            break
    if len(addresses) < MIN_ADDRESSES or offset + 2 > len(frame):
        return None
    if frame[offset] != UI_CONTROL or frame[offset + 1] != NO_LAYER_3:
        return None
    information = frame[offset + 2:]
    if len(information) > MAX_INFORMATION:
        return None
    return Packet(addresses[0], addresses[1], tuple(addresses[2:]), bytes(information), end)


class HdlcDecoder:
    """Frames from tones decided one bit period after another (module
    docstring). ``push`` takes each decision, the tone (mark True) and the
    sample it was decided at, and returns the packet that a closing flag
    completes, if any."""

    def __init__(self) -> None:
        self._tone = False
        self._pattern = 0           # the latest eight bits, the newest highest
        self._octet = 0             # the bits of the byte being read, least significant first
        self._bits = 0              # how many of them
        self._frame = bytearray()
        self._open = False          # a flag came, and no abort since

    def push(self, tone: bool, sample: int) -> Packet | None:
        bit = 1 if tone == self._tone else 0
        self._tone = tone
        self._pattern = (self._pattern >> 1) | (bit << 7)
        if self._pattern == FLAG:
            packet = None
            # The flag's first seven bits went into the octet: a frame ends on a byte's edge.
            if self._open and self._bits == 7 and MIN_FRAME <= len(self._frame) <= MAX_FRAME:
                packet = self._accept(sample)
            self._open = True
            self._frame.clear()
            self._octet = self._bits = 0
            return packet
        if self._pattern & 0xFE == 0xFE:
            # Seven ones: an abort, or noise. Wait for the next flag.
            self._open = False
            return None
        if self._pattern & 0xFC == 0x7C:
            return None             # a zero stuffed after five ones
        if not self._open:
            return None
        self._octet = (self._octet >> 1) | (bit << 7)
        self._bits += 1
        if self._bits == 8:
            if len(self._frame) == MAX_FRAME:
                self._open = False
                return None
            self._frame.append(self._octet)
            self._octet = self._bits = 0
        return None

    def _accept(self, sample: int) -> Packet | None:
        frame = bytes(self._frame)
        if crc(frame) != FCS_GOOD:
            return None
        return parse(frame[:-2], sample)

