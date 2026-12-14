"""The meters' protocols, Wireless M-Bus's (EN 13757-4), written for
Radiolack from public documents (docs/design/plugins.md, ISM sensors,
The families), each a ``pulses.Protocol``: Texas Instruments'
application note AN067, "Wireless MBUS Implementation with CC1101 and
MSP430" (SWRA234), and the Open Metering System's specification, volume
2, "Primary Communication", issue 5.0.1 of 2023-12, which name the
standard's radio links and frames.

T1 mode (``WMBUS_T1``), the meter's radio link B: 2-FSK at 868.95 MHz,
40 to 80 kHz of deviation, 100 kchips a second within 10 %; the preamble
n x (01), n at least 19, the synchronisation word 0000111101, then the
frame in 3-of-6 coding, each nibble six chips, three of them ones, the
high nibble first; the post-amble n x (01). The frame, format A: the
L-field, the bytes that follow but for the CRCs; the first block, C, M
(the manufacturer, three letters of five bits each, little-endian) and
A (the meter's identifier, four BCD bytes little-endian, its version and
its device type), then a CRC; then blocks of 16 bytes, the last shorter,
each followed by its CRC: CRC-16, polynomial 0x3D65, initial value 0,
complemented, its high byte first. The chips' polarity is tried both
ways. What follows the CI field is left to the plugin's pull request on
meters; an encrypted meter's content is never decrypted.
"""

from __future__ import annotations

from .pulses import FSK, Nrz, Protocol, Reading, Row, crc16, find_pattern, from_three_of_six

METERS = "meters"
WMBUS_CRC = 0x3D65
T1_SYNC = (0, 1, 0, 1, 0, 1) + (0, 0, 0, 0, 1, 1, 1, 1, 0, 1)
T1_CHIP_S = 1 / 100_000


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
        if len(body) < 1 or crc16(body, WMBUS_CRC) ^ 0xFFFF != check[0] << 8 | check[1]:
            return None
        out += body
    return bytes(out)


def manufacturer(code: int) -> str:
    """The three letters of an M-field."""
    return "".join(chr(64 + (code >> shift & 0x1F)) for shift in (10, 5, 0))


def read_t1(rows: list[Row]) -> list[Reading]:
    readings = []
    for row in rows:
        for chips in (row.bits, 1 - row.bits):
            for start in find_pattern(chips, T1_SYNC):
                body = chips[start + len(T1_SYNC):]
                first = from_three_of_six(body[:12])
                if not first or first[0] < 9:
                    continue
                count = frame_length(first[0])
                data = from_three_of_six(body[:12 * count])
                if data is None or len(data) < count:
                    continue
                frame = unblock(data)
                if frame is None:
                    continue
                readings.append(_header(frame, row.start_s))
                break
            else:
                continue
            break
    return readings


def _header(frame: bytes, start_s: float) -> Reading:
    m_field = frame[2] | frame[3] << 8
    identifier = "".join(f"{byte:02x}" for byte in reversed(frame[4:8]))
    fields = {"manufacturer": manufacturer(m_field), "version": frame[8], "type": frame[9], "c_field": frame[1]}
    if len(frame) > 10:
        fields["ci_field"] = frame[10]
    return Reading("Wireless-MBus", identifier, None, fields, frame, start_s)


WMBUS_T1 = Protocol("Wireless M-Bus T1", METERS, FSK, Nrz(T1_CHIP_S), read_t1,
                    "TI's AN067 (SWRA234); OMS specification volume 2, issue 5.0.1",
                    least_rate_hz=1e6)     # its 100 kcps and wide deviation need the 1 MHz channel

PROTOCOLS = (WMBUS_T1,)
