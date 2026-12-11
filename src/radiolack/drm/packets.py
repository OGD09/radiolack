"""DRM's packet mode and DAB's MSC data groups (docs/design/later-milestones.md,
section 6, pull request 7a): a data stream's packets (ES 201 980, 6.6),
gathered by packet id into data units, each an MSC data group (TS 101 968,
5.1.3 and 5.2; EN 300 401, 5.3.3), its CRC checked.

`DataStreams` follows the multiplex's data applications in packet mode
frame after frame, and hands each application's data groups to whoever
decodes it. A packet whose CRC fails, or one missing by its continuity
index, drops the data unit that it belongs to; the next one starts with
the next first packet. The packets that FEC adds (6.6.5), on packet id 3
when the SDC's type 14 announces them, are left out with the other ids.
"""

from __future__ import annotations

from dataclasses import dataclass

from .coding import CRC16, crc_bytes
from .sdc import Application, Sdc

MAX_DATA_UNIT = 8_215
"""6.6.0: the longest data unit, in bytes."""


@dataclass(frozen=True)
class Packet:
    first: bool
    last: bool
    packet_id: int
    continuity: int
    data: bytes
    """The useful bytes, without padding."""


def packets(stream: bytes, length: int) -> list[Packet | None]:
    """A multiplex frame's packets in a data stream whose packets carry
    ``length`` bytes of data each, None for one whose CRC fails or whose
    padding announces more bytes than it holds."""
    size = length + 3
    out: list[Packet | None] = []
    for start in range(0, len(stream) - size + 1, size):
        packet = stream[start:start + size]
        if crc_bytes(packet[:-2], *CRC16) != int.from_bytes(packet[-2:], "big"):
            out.append(None)
            continue
        header, data = packet[0], packet[1:-2]
        if header & 0x08:       # padded: the first byte counts the useful bytes
            if data[0] > len(data) - 1:
                out.append(None)
                continue
            data = data[1:1 + data[0]]
        out.append(Packet(first=bool(header & 0x80), last=bool(header & 0x40), packet_id=(header >> 4) & 3,
                          continuity=header & 7, data=bytes(data)))
    return out


class DataUnits:
    """The data units of one packet id, gathered from its packets."""

    def __init__(self) -> None:
        self._parts: list[bytes] | None = None
        self._size = 0
        self._continuity: int | None = None

    def lose(self) -> None:
        """A packet that may have been this id's is lost: the unit under
        way goes."""
        self._parts = None
        self._continuity = None

    def take(self, packet: Packet) -> bytes | None:
        """The data unit that ``packet`` completes, if any."""
        expected = None if self._continuity is None else (self._continuity + 1) % 8
        self._continuity = packet.continuity
        if packet.first:
            self._parts, self._size = [], 0
        elif self._parts is None or packet.continuity != expected:
            self._parts = None
            return None
        if packet.first and packet.last and not packet.data:
            self._parts = None      # an empty packet, which fills the frame
            return None
        self._parts.append(packet.data)
        self._size += len(packet.data)
        if self._size > MAX_DATA_UNIT:
            self._parts = None
            return None
        if not packet.last:
            return None
        unit, self._parts = b"".join(self._parts), None
        return unit


@dataclass(frozen=True)
class DataGroup:
    """An MSC data group (EN 300 401, 5.3.3) whose CRC, when it has one,
    holds."""
    kind: int
    """The data group type."""
    continuity: int
    repetition: int
    extension: bool
    crc: bool
    segment: tuple[bool, int] | None
    """The session header's last flag and segment number, if present."""
    transport_id: int | None
    user_access: bool
    data: bytes


def data_group(unit: bytes) -> DataGroup | None:
    """The MSC data group that a data unit carries, or None when it is cut
    short or its CRC fails."""
    if len(unit) < 2:
        return None
    first = unit[0]
    extension, has_crc, has_segment, has_access = (bool(first & bit) for bit in (0x80, 0x40, 0x20, 0x10))
    if has_crc:
        if len(unit) < 4 or crc_bytes(unit[:-2], *CRC16) != int.from_bytes(unit[-2:], "big"):
            return None
        unit = unit[:-2]
    position = 4 if extension else 2
    segment = None
    if has_segment:
        if len(unit) < position + 2:
            return None
        value = int.from_bytes(unit[position:position + 2], "big")
        segment, position = (bool(value & 0x8000), value & 0x7FFF), position + 2
    transport_id = None
    if has_access:
        if len(unit) < position + 1:
            return None
        access = unit[position]
        count = access & 0x0F
        if len(unit) < position + 1 + count:
            return None
        if access & 0x10 and count >= 2:
            transport_id = int.from_bytes(unit[position + 1:position + 3], "big")
        position += 1 + count
    if len(unit) < position:
        return None
    return DataGroup(kind=first & 0x0F, continuity=unit[1] >> 4, repetition=unit[1] & 0x0F, extension=extension,
                     crc=has_crc, segment=segment, transport_id=transport_id, user_access=has_access,
                     data=bytes(unit[position:]))


class DataStreams:
    """The data groups of the multiplex's data applications in packet mode
    with data units, frame after frame."""

    def __init__(self) -> None:
        self._units: dict[tuple[int, int], DataUnits] = {}
        self._layout: tuple | None = None

    def take(self, streams: list[bytes], sdc: Sdc | None) -> list[tuple[Application, DataGroup]]:
        """Each data group that a multiplex frame's streams complete, with
        the application that it belongs to."""
        if sdc is None:
            return []
        followed = [application for application in sdc.applications
                    if application.packet_mode and application.data_units and application.packet_length
                    and application.stream < len(streams)]
        layout = tuple((application.stream, application.packet_id, application.packet_length)
                       for application in followed)
        if layout != self._layout:      # another multiplex: start again
            self._layout, self._units = layout, {}
        out = []
        for stream, length in sorted({(application.stream, application.packet_length) for application in followed}):
            ids = {application.packet_id: application for application in followed
                   if application.stream == stream}
            for packet in packets(streams[stream], length):
                if packet is None:
                    for packet_id in ids:
                        self._units_of(stream, packet_id).lose()
                    continue
                application = ids.get(packet.packet_id)
                if application is None:
                    continue
                unit = self._units_of(stream, packet.packet_id).take(packet)
                group = data_group(unit) if unit is not None else None
                if group is not None:
                    out.append((application, group))
        return out

    def lose(self) -> None:
        """Multiplex frames lost: every data unit under way goes."""
        for units in self._units.values():
            units.lose()

    def _units_of(self, stream: int, packet_id: int) -> DataUnits:
        return self._units.setdefault((stream, packet_id), DataUnits())
