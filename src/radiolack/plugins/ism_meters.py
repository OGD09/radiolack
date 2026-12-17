"""The meters' protocols, Wireless M-Bus's (EN 13757-4), written for
Radiolack from public documents (docs/design/plugins.md, ISM sensors,
The families), each a ``pulses.Protocol``: Texas Instruments'
application notes AN067, "Wireless MBUS Implementation with CC1101 and
MSP430" (SWRA234), and "CC13xx Combined wM-Bus C-Mode and T-Mode"
(SWRA522E, revised October 2018), which give the radio links, and the
Open Metering System's specification, volume 2, "Primary Communication",
issue 5.0.1 of 2023-12, which gives the frames' fields.

The modes, each a meter's link to the other (AN067, tables 2 to 9;
SWRA522E, section 3, figure 1), 2-FSK, 40 to 80 kHz of deviation, the
chips' polarity tried both ways:

- T1 (``WMBUS_T1``), radio link B at 868.95 MHz: 100 kchips a second
  within 10 %; the preamble n x (01), n at least 19, the synchronisation
  word 0000111101, then the frame in 3-of-6 coding, each nibble six
  chips, three of them ones, the high nibble first.
- C1 (``WMBUS_C1``), at 868.95 MHz too: 100 kbit/s without coding; the
  preamble 16 x (01) and the synchronisation word 0x543D54CD for a frame
  of format A, its last 16 chips the T mode's synchronisation word's end
  and the signalling byte, 0x543D543D for format B, whose blocks
  ``ism_rtl433_m_bus`` reads (pull request 7b); then the frame's bytes,
  the most significant bit first.
- S1 (``WMBUS_S1``), radio link A at 868.3 MHz: 32.768 kchips a second,
  Manchester, a bit two chips; the long preamble n x (01), n at least
  279, the synchronisation word 000111011010010110, neither coded; the
  note does not give which half of a bit carries its value, so both are
  tried, the CRCs choosing.

The frame, format A: the L-field, the bytes that follow but for the
CRCs; the first block, C, M (the manufacturer, three letters of five bits
each, little-endian) and A (the meter's identifier, four BCD bytes
little-endian, its version and its device type), then a CRC; then blocks
of 16 bytes, the last shorter, each followed by its CRC: CRC-16,
polynomial 0x3D65, initial value 0, complemented, its high byte first.

What follows, OMS's volume 2 (``transport``): the CI-field (table 1),
after the extended link layer's, short (8Ch) or long (8Eh), where one
comes (5.2.2.2); the transport layer's header, none, short or long by the
CI-field (Annex D), the long one with the application's address, the
meter behind a radio adapter; its access number, status byte and
configuration field, two bytes, little-endian, whose bits 8 to 12 give
the security mode (7.2.4): 0 none, the others encrypted. An encrypted
meter's content is never decrypted, and no setting takes a key
(docs/design/plugins.md, ISM's privacy); its reading keeps the frame's
headers alone (``kept``), as it keeps those of a frame whose transport
layer OMS does not list. The device types are tables 2 to
4's, the reserved codes named by their number.

Since pull request 7b, ported from rtl_433's file (``ism_rtl433_m_bus``):
the extended link layers with a session number, encrypted by their own
security mode, and the authentication and fragmentation layer, a frame
that carries a part of a message keeping its headers alone, said by its
fragment ID; the CI-field 78h without a header, with Qundis's walk-by
frames; and what a frame in the clear says after the CI-fields 72h, 7Ah
and 78h, its data records, never those of an encrypted one. KNX-RF's
frames, which share the meters' frames and synchronisation words, are
left out in every mode and format by their M-field, FF 03, as rtl_433's
file tells them (``KNX_RF``).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from . import ism_rtl433_m_bus as m_bus
from .pulses import FSK, Nrz, Protocol, Reading, Row, crc16, find_pattern, from_three_of_six

METERS = "meters"
MODEL = "Wireless-MBus"
WMBUS_CRC = 0x3D65
T1_SYNC = (0, 1, 0, 1, 0, 1) + (0, 0, 0, 0, 1, 1, 1, 1, 0, 1)
T1_CHIP_S = 1 / 100_000
C1_SYNC_A = tuple(int(bit) for bit in f"{0x543D54CD:032b}")
C1_SYNC_B = tuple(int(bit) for bit in f"{0x543D543D:032b}")
C1_BIT_S = 1 / 100_000
C1_LONGEST = 64                         # bits of one run that a row keeps: eight zero bytes in a row
S1_SYNC = (0, 1, 0, 1) + tuple(int(chip) for chip in "000111011010010110")
S1_CHIP_S = 1 / 32_768
LONGEST_FRAME = 255 + 1 + 2 * 17       # the bytes of the longest format A frame on the air, CRCs included
KNX_RF = bytes((0xFF, 0x03))           # where a meter's M-field lies, KNX-RF's frames as rtl_433's file tells them

# OMS volume 2, table 1: the uplink's CI-fields by their transport layer's header.
NO_HEADER = frozenset((0x66, 0x70, 0x71))
SHORT_HEADER = frozenset((0x67, 0x6E, 0x74, 0x7A, 0x7D, 0x7F, 0x88, 0x8A, 0x9E, 0xC1, 0xC4))
LONG_HEADER = frozenset((0x68, 0x6F, 0x72, 0x75, 0x7C, 0x7E, 0x87, 0x8B, 0x9F, 0xC2, 0xC5))
# 5.2.2.2: the extended link layer's CI-fields and the bytes that follow each.
EXTENDED_LINK = {0x8C: 2, 0x8E: 10}
# 7.2.4.1: the security modes that OMS applies.
SECURITY = {0: "none", 5: "mode 5, symmetric", 7: "mode 7, advanced symmetric",
            10: "mode 10, authenticated", 13: "mode 13, asymmetric"}
# Tables 2, 3 and 4: the device types, those reserved left to their number.
DEVICES = {
    0x00: "Other", 0x01: "Oil meter", 0x02: "Electricity meter", 0x03: "Gas meter", 0x04: "Heat meter",
    0x05: "Steam meter", 0x06: "Warm water meter", 0x07: "Water meter", 0x08: "Heat cost allocator",
    0x09: "Compressed air", 0x0A: "Cooling meter (return)", 0x0B: "Cooling meter (flow)", 0x0C: "Heat meter (flow)",
    0x0D: "Heat and cooling meter", 0x0E: "Bus or system component", 0x0F: "Unknown device",
    0x10: "Irrigation water meter", 0x11: "Water data logger", 0x12: "Gas data logger", 0x13: "Gas converter",
    0x14: "Calorific value", 0x15: "Hot water meter", 0x16: "Cold water meter", 0x17: "Dual register water meter",
    0x18: "Pressure device", 0x19: "A/D converter", 0x1A: "Smoke alarm", 0x1B: "Room sensor", 0x1C: "Gas detector",
    0x1D: "Carbon monoxide alarm", 0x1E: "Heat alarm", 0x1F: "Sensor device", 0x20: "Breaker", 0x21: "Valve",
    0x25: "Customer unit", 0x28: "Waste water meter", 0x29: "Garbage", 0x31: "Communication controller",
    0x32: "Unidirectional repeater", 0x33: "Bidirectional repeater", 0x36: "Radio converter (system side)",
    0x37: "Radio converter (meter side)", 0x38: "Wired adapter"}


def frame_length(length_field: int) -> int:
    """The bytes on the air of a format A frame, CRCs included, from its
    L-field."""
    blocks = 1 + -(-(length_field - 9) // 16) if length_field > 9 else 1
    return length_field + 1 + 2 * blocks


def unblock(data: bytes) -> bytes | None:
    """A format A frame without its CRCs, or None when one fails."""
    blocks = [data[:12]]
    rest = data[12:]
    while rest:
        blocks.append(rest[:18])
        rest = rest[18:]
    out = bytearray()
    for block in blocks:
        body, check = block[:-2], block[-2:]
        if len(body) < 1 or len(check) < 2 or crc16(body, WMBUS_CRC) ^ 0xFFFF != check[0] << 8 | check[1]:
            return None
        out += body
    return bytes(out)


def manufacturer(code: int) -> str:
    """The three letters of an M-field."""
    return "".join(chr(64 + (code >> shift & 0x1F)) for shift in (10, 5, 0))


def identifier(field: bytes) -> str:
    """An A-field's identification number, its eight digits as sent, the
    last byte first."""
    return "".join(f"{byte:02x}" for byte in reversed(field))


def device(code: int) -> str:
    """A device type's name, or its number."""
    return DEVICES.get(code, f"type {code:02X}h")


def transport(frame: bytes) -> dict[str, Any]:
    """The fields of a frame's transport layer, after its link layer's ten
    bytes: the meter behind a radio adapter, from a long header, its access
    number, status, security mode and whether its content is encrypted;
    the fragment ID alone of a frame that carries a part of a message,
    whose content is never read (``m_bus.fragment_of``); no field for a
    CI-field that neither OMS nor rtl_433's file lists."""
    return _transport(frame)[0]


def _transport(frame: bytes) -> tuple[dict[str, Any], int, int | None]:
    """``transport``'s fields, where the content after the headers starts,
    past the frame's end without a transport layer that OMS or rtl_433's
    file lists, and where the transport layer's CI-field lies, None
    where none was read."""
    position = 10
    while position < len(frame):
        if frame[position] in EXTENDED_LINK:
            position += 1 + EXTENDED_LINK[frame[position]]
            continue
        # The layers that OMS's volume 2 leaves out, as rtl_433's file reads them.
        moved, mode, fragment = m_bus.link_layers(frame, position)
        if mode is not None:
            return {"security": f"link layer, mode {mode}", "encrypted": True}, moved, None
        if fragment is not None:
            # A part of a message, its content perhaps encrypted under the first fragment's header: never read.
            return {"fragment": fragment}, moved, None
        if moved == position:
            break
        position = moved
    if position >= len(frame):
        return {}, len(frame), None
    ci = frame[position]
    if ci == m_bus.NO_HEADER:
        walk_by = m_bus.walk_by(frame, position)
        return ({"encrypted": False} if walk_by is None else _header(walk_by)), position + 1, position
    if ci in NO_HEADER:
        return {"encrypted": False}, position + 1, position
    fields: dict[str, Any] = {}
    if ci in SHORT_HEADER:
        start = position + 1
    elif ci in LONG_HEADER:
        start = position + 9
        address = frame[position + 1:start]
        if len(address) < 8:
            return {}, position + 1, None
        if address != frame[4:8] + frame[2:4] + frame[8:10]:
            fields["meter"] = f"{manufacturer(address[4] | address[5] << 8)} {identifier(address[:4])}"
    else:
        return {}, position + 1, None
    header = frame[start:start + 4]
    if len(header) < 4:
        return fields, position + 1, None
    return fields | _header(header), start + 4, position


def kept(frame: bytes) -> bytes:
    """The bytes of a frame that its reading keeps: all of a frame in the
    clear, and only the headers of one whose content is encrypted, unknown
    or a fragment of a message, which no reading, journal or client ever
    holds."""
    fields, content, _ = _transport(frame)
    return frame if fields.get("encrypted") is False else frame[:min(content, len(frame))]


def _header(header: bytes) -> dict[str, Any]:
    """A transport layer header's access number, status and configuration
    field."""
    mode = header[3] & 0x1F
    return {"access_number": header[0], "status": f"{header[1]:02x}",
            "security": SECURITY.get(mode, f"mode {mode}"), "encrypted": mode != 0}


def _reading(frame: bytes, mode: str, start_s: float) -> Reading:
    layer, content, ci = _transport(frame)
    fields: dict[str, Any] = {"manufacturer": manufacturer(frame[2] | frame[3] << 8), "version": frame[8],
                              "device": device(frame[9]), "mode": mode, **layer}
    if layer.get("encrypted") is False and ci is not None and frame[ci] in m_bus.WITH_RECORDS:
        # What a meter in the clear says, as rtl_433's file reads it; never for an encrypted one.
        fields |= m_bus.values(frame, ci, content)
    return Reading(MODEL, identifier(frame[4:8]), None, fields, kept(frame), start_s)


def _format_a(data: bytes) -> bytes | None:
    """A meter's format A frame from its bytes on the air, without its
    CRCs, or None."""
    if len(data) < 12 or data[0] < 9:
        return None
    count = frame_length(data[0])
    return _meter(unblock(data[:count])) if len(data) >= count else None


def _format_b(data: bytes) -> bytes | None:
    """A meter's format B frame from its bytes on the air, without its
    CRCs, or None."""
    return _meter(m_bus.unblock_b(data))


def _meter(frame: bytes | None) -> bytes | None:
    """``frame``, or None for KNX-RF's, which share the meters' frames and
    synchronisation words and carry FF 03 where a meter's M-field lies, no
    manufacturer's letters, as rtl_433's file tells them."""
    return None if frame is None or frame[2:4] == KNX_RF else frame


def read_t1(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        for chips in (row.bits, 1 - row.bits):
            for start in find_pattern(chips, T1_SYNC):
                body = chips[start + len(T1_SYNC):]
                first = from_three_of_six(body[:12])
                if not first or first[0] < 9:
                    continue
                data = from_three_of_six(body[:12 * frame_length(first[0])])
                frame = None if data is None else _format_a(data)
                if frame is None:
                    continue
                readings.append(_reading(frame, "T1", row.start_s))
                break
            else:
                continue
            break
    return readings


def read_c1(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        frame = None
        for bits in (row.bits, 1 - row.bits):
            # Format A, then format B, which rtl_433's file reads (``m_bus.unblock_b``).
            for sync, unblocked in ((C1_SYNC_A, _format_a), (C1_SYNC_B, _format_b)):
                for start in find_pattern(bits, sync):
                    body = bits[start + len(sync):start + len(sync) + 8 * LONGEST_FRAME]
                    frame = unblocked(np.packbits(body[:len(body) // 8 * 8].astype(np.uint8)).tobytes())
                    if frame is not None:
                        readings.append(_reading(frame, "C1", row.start_s))
                        break
                if frame is not None:
                    break
            if frame is not None:
                break
    return readings


def read_s1(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        for chips in (row.bits, 1 - row.bits):
            frame = None
            for start in find_pattern(chips, S1_SYNC):
                body = chips[start + len(S1_SYNC):start + len(S1_SYNC) + 16 * LONGEST_FRAME]
                pairs = body[:len(body) // 2 * 2].reshape(-1, 2)
                if len(pairs) < 8 * 12:
                    continue
                valid = pairs[:, 0] != pairs[:, 1]
                whole = int(np.argmin(valid)) if not valid.all() else len(valid)
                for half in (0, 1):
                    bits = pairs[:whole // 8 * 8, half]
                    frame = _format_a(np.packbits(bits.astype(np.uint8)).tobytes())
                    if frame is not None:
                        break
                if frame is not None:
                    readings.append(_reading(frame, "S1", row.start_s))
                    break
            if frame is not None:
                break
    return readings


SOURCE = ("TI's AN067 (SWRA234) and SWRA522E; OMS specification volume 2, issue 5.0.1; rtl_433's"
          " src/devices/m_bus.c, commit 9abb1f4, for format B and the data records")
# Their chips and wide deviation need the 1 MHz channel.
WMBUS_T1 = Protocol("Wireless M-Bus T1", METERS, FSK, Nrz(T1_CHIP_S), read_t1, SOURCE, least_rate_hz=1e6)
# C mode codes nothing: a frame's zero bytes, its status and configuration field among them, make long runs.
WMBUS_C1 = Protocol("Wireless M-Bus C1", METERS, FSK, Nrz(C1_BIT_S, longest=C1_LONGEST), read_c1, SOURCE,
                    least_rate_hz=1e6)
WMBUS_S1 = Protocol("Wireless M-Bus S1", METERS, FSK, Nrz(S1_CHIP_S), read_s1, SOURCE, least_rate_hz=1e6)

PROTOCOLS = (WMBUS_T1, WMBUS_C1, WMBUS_S1)
