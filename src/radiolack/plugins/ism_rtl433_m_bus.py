"""What a Wireless M-Bus meter in the clear says, and the layers and the
format that the public documents of ``ism_meters`` leave out, ported to
Python from rtl_433's src/devices/m_bus.c, at rtl_433's commit
9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its release
25.12), EN 13757-3, which codes a meter's data records, not being public
(docs/design/plugins.md, ISM sensors, Pull request 7). rtl_433 is
ported, never run; the tests check this port against the test modulator
written apart, never against rtl_433's data.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    Wireless M-Bus (EN 13757-4).

    Copyright (C) 2018 Tommy Vestermark

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.

What it ports, everything that the file reads of a meter (the owner's
choice, 2026-12-15):

- Format B, mode C's other format (``unblock_b``): the L-field counts
  every byte after it, the CRCs included; the first block's ten bytes
  and the second block's, 118 bytes at most, share one CRC at the second
  block's end, and a third block, beyond, has its own.
- The extended link layers that carry a session number, 8Dh and 8Fh,
  whose bits 29 to 31 give their security mode, encrypted unless 0, and
  the authentication and fragmentation layer, 90h, skipped by its length
  (``link_layers``); the CI-field 78h, a frame without a transport
  layer's header (``NO_HEADER``), and Qundis's walk-by frames under it,
  their header at their own places (``walk_by``).
- The data records of a frame in the clear (``records``): each a DIF,
  its DIFEs, a VIF and its VIFEs, then the value in the DIF's coding,
  integers, BCD, a float, a date or a variable length; the quantities of
  the primary VIF's table, the humidity of the FBh table and the
  versions, switch and counters of the FDh table, each under a key that
  names its function (the maximum, the minimum, the value during an
  error), its storage number, the previous months' volumes among them,
  and its unit, and Qundis's walk-by records at their places.

What it changes, each said where it lies: a mass in kg, which the file
gives as an energy in J; a volume flow in m3/s counted in l/s, which the
file gives a thousand times larger; a value of variable length skipped
whole, its length byte included, where the file counts its BCD digits as
bytes; a record without data, or of variable length, gives no value,
where the file gives 0; a record that runs past the frame ends the
records, which the file reads beyond. The years of a date count from
2000, as the file's two digits leave them. The units: energy in kWh or
MJ, rather than the file's prefix chosen by the size; the reserved VIFs
say nothing, where the file says "unknown". KNX-RF's frames, which the
file reads under the same synchronisation word, and the R and F modes,
at other frequencies, are not meters of this plugin's channels and stay
out.
"""

from __future__ import annotations

import math
import struct
from typing import Any

from .pulses import crc16

CRC_POLY = 0x3D65
# Format B: the most bytes of the first two blocks, their CRC included.
BLOCKS12_B = 128
# The extended link layers with a session number, the bytes that follow their CI-field and where the number lies.
SESSION_LINK = {0x8D: (8, 3), 0x8F: (16, 11)}
AFL = 0x90
NO_HEADER = 0x78
# The CI-fields after which rtl_433 reads the data records: a long header, a short one, none.
WITH_RECORDS = (0x72, 0x7A, NO_HEADER)
WALK_BY = bytes((0x0D, 0xFF, 0x5F, 0x35))

FUNCTIONS = ("", "max_", "min_", "error_")       # the DIF's function: instantaneous, maximum, minimum, during error
TIMES = ("s", "min", "h", "d")
# The FBh table's humidity, by function and storage number.
HUMIDITY = (("humidity", "average_humidity_1h", "average_humidity_24h", "humidity_error_04"),
            ("maximum_humidity_1h", "maximum_humidity_24h", "humidity_error_13", "humidity_error_14"),
            ("minimum_humidity_1h", "minimum_humidity_24h", "humidity_error_23", "humidity_error_24"),
            ("humidity_error_31", "humidity_error_32", "humidity_error_33", "humidity_error_34"))
VERSIONS = {0x0C: "model_version", 0x0D: "hardware_version", 0x0E: "firmware_version", 0x0F: "software_version"}
# The primary VIF's linear quantities: its mask and code, the key, its unit, and the exponent to that unit of
# the VIF's own n, its last bits.
LINEAR = (
    (0xF8, 0x00, "energy", "kwh", -6),          # 10^(n-3) Wh
    (0xF8, 0x08, "energy", "mj", -6),           # 10^n J
    (0xF8, 0x18, "mass", "kg", -3),             # 10^(n-3) kg; the file gives an energy in J
    (0xF8, 0x28, "power", "w", -3),             # 10^(n-3) W
    (0xF8, 0x30, "power", "j_h", 0),            # 10^n J/h
    (0xF8, 0x38, "volume_flow", "m3_h", -6),    # 10^(n-6) m3/h
    (0xF8, 0x40, "volume_flow", "m3_min", -7),  # 10^(n-7) m3/min
    (0xF8, 0x48, "volume_flow", "l_s", -6),     # 10^(n-9) m3/s; the file counts 10^(n-3) l/s
    (0xF8, 0x50, "mass_flow", "kg_h", -3),      # 10^(n-3) kg/h
    (0xFC, 0x58, "flow_temperature", "c", -3),
    (0xFC, 0x5C, "return_temperature", "c", -3),
    (0xFC, 0x60, "temperature_difference", "k", -3),
    (0xFC, 0x64, "external_temperature", "c", -3),
    (0xFC, 0x68, "pressure", "bar", -3),
)


def unblock_b(data: bytes) -> bytes | None:
    """A format B frame without its CRCs, its L-field as sent, or None
    when a CRC fails or the frame is cut short."""
    if len(data) < 1:
        return None
    length = data[0]
    if length < 12 or len(data) < length + 1:
        return None
    first = min(length - 1, BLOCKS12_B - 2)
    if not _crc_valid(data, 0, first):
        return None
    frame = data[:first]
    if length > BLOCKS12_B + 1:
        third = length - (BLOCKS12_B - 1) - 2
        if not _crc_valid(data, BLOCKS12_B, third):
            return None
        frame += data[BLOCKS12_B:BLOCKS12_B + third]
    return bytes(frame)


def _crc_valid(data: bytes, start: int, count: int) -> bool:
    """Whether the CRC after ``count`` bytes from ``start`` checks them:
    CRC-16, polynomial 0x3D65, complemented, its high byte first."""
    check = data[start + count:start + count + 2]
    return len(check) == 2 and crc16(data[start:start + count], CRC_POLY) ^ 0xFFFF == check[0] << 8 | check[1]


def link_layers(frame: bytes, position: int) -> tuple[int, int | None]:
    """Past the extended link layers with a session number and the
    authentication and fragmentation layer from ``position``: where the
    next CI-field lies, and an extended link layer's security mode when
    it is not 0, the content after it encrypted; past the frame's end when
    a layer is cut short."""
    while position < len(frame):
        ci = frame[position]
        if ci in SESSION_LINK:
            length, at = SESSION_LINK[ci]
            session = frame[position + at:position + at + 4]
            if len(frame) < position + 1 + length or len(session) < 4:
                return len(frame), None
            mode = int.from_bytes(session, "little") >> 29 & 0x7
            position += 1 + length
            if mode:
                return position, mode
        elif ci == AFL:
            if position + 1 >= len(frame) or position + 2 + frame[position + 1] > len(frame):
                return len(frame), None
            position += 2 + frame[position + 1]
        else:
            break
    return position, None


def walk_by(frame: bytes, position: int) -> bytes | None:
    """The access number, status and configuration field of Qundis's
    walk-by frame, at its own places after the CI-field 78h at
    ``position``, as a short header's four bytes; None for another
    frame."""
    if frame[position:position + 1] != bytes((NO_HEADER,)) or frame[position + 1:position + 5] != WALK_BY:
        return None
    header = frame[position + 5:position + 10]
    return bytes((header[2], header[0], header[3], header[4])) if len(header) == 5 else None


def values(frame: bytes, position: int, content: int) -> dict[str, Any]:
    """What a frame in the clear says: Qundis's walk-by records for a warm
    water meter or a heat cost allocator, then the data records from
    ``content``, after the CI-field at ``position``."""
    fields: dict[str, Any] = {}
    if walk_by(frame, position) is not None:
        fields |= _walk_by_records(frame[position:], frame[9])
    return fields | records(frame[content:])


def _walk_by_records(block: bytes, device_type: int) -> dict[str, Any]:
    """Qundis's walk-by values at their places: the total, the due date's
    and the 17th storage's date and value, a volume in m3 for a warm water
    meter or a heat cost allocator's units."""
    quantity = {6: 0x13, 8: 0x6E}.get(device_type)
    fields: dict[str, Any] = {}
    if quantity is None or len(block) < 33:
        return fields
    for at, coding, vif, storage in ((17, 12, quantity, 0), (21, 2, 0x6C, 1), (23, 12, quantity, 1),
                                     (27, 2, 0x6C, 17), (29, 12, quantity, 17)):
        _record(fields, block[at:], coding, 0, vif, 0, storage, 0, 0)
    return fields


def records(payload: bytes) -> dict[str, Any]:
    """The data records' values by their keys, until a special function,
    an unknown coding or the payload's end."""
    fields: dict[str, Any] = {}
    position = 0
    for _ in range(2):                  # two idle fillers may come first
        if payload[position:position + 1] == b"\x2f":
            position += 1
    while position < len(payload):
        dif = payload[position]
        difes = []
        while payload[position] & 0x80:
            position += 1
            if position >= len(payload) or len(difes) >= 10:
                return fields
            difes.append(payload[position])
        position += 1
        first = difes[0] if difes else 0
        storage = (first & 0x0F) << 1 | (dif & 0x40) >> 6       # only the first DIFE, as the file reads it
        subunit = (first & 0x40) >> 6
        if position >= len(payload):
            return fields
        vif = payload[position]
        vifes = []
        while payload[position] & 0x80:
            position += 1
            if position >= len(payload) or len(vifes) >= 10:
                return fields
            vifes.append(payload[position] & 0x7F)
        position += 1
        extension = vifes[0] if vifes else 0
        if vif in (0xFB, 0xFD, 0xFF):
            table, quantity, combinable = vif & 0x7F, extension, 0
        else:
            table, quantity, combinable = 0, vif & 0x7F, extension
        consumed = _record(fields, payload[position:], dif & 0x0F, table, quantity, combinable, storage,
                           (dif & 0x30) >> 4, subunit)
        if consumed is None:
            return fields
        position += consumed
    return fields


def value_of(data: bytes, coding: int) -> tuple[int | None, int] | None:
    """A record's value in a DIF's coding and the bytes it takes, its value
    None for no data or a variable length; None for a special function,
    a selection for readout, a reserved length or a value cut short."""
    sizes = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 4, 6: 6, 7: 8, 9: 1, 10: 2, 11: 3, 12: 4, 14: 6}
    if coding == 13:
        if not data or data[0] > 0xFA:
            return None
        length = data[0] if data[0] <= 0xBF else data[0] & 0x0F if data[0] <= 0xEF else data[0] - 0xF0
        return (None, 1 + length) if len(data) >= 1 + length else None
    if coding not in sizes or len(data) < sizes[coding]:
        return None
    size = sizes[coding]
    raw = data[:size]
    if coding == 0:
        return None, 0
    if coding == 5:
        # A float, rounded to an integer as the file does, the VIF's exponent scaling it.
        number = struct.unpack("<f", raw)[0]
        return (round(number) if math.isfinite(number) else None), 4
    if coding >= 9:
        value = 0
        for byte in reversed(raw):
            value = value * 100 + (byte >> 4) * 10 + (byte & 0x0F)
        return value, size
    return int.from_bytes(raw, "little", signed=True), size


def _record(fields: dict[str, Any], data: bytes, coding: int, table: int, quantity: int, combinable: int,
            storage: int, function: int, subunit: int) -> int | None:
    """One record's value into ``fields``, under its key; the bytes it
    took, or None to end the records."""
    decoded = value_of(data, coding)
    if decoded is None:
        return None
    value, consumed = decoded
    if table == 0:
        _primary(fields, data, coding, value, quantity, combinable, storage, function)
    elif table == 0x7B and quantity >> 1 == 0x0D and value is not None:
        factor = 1.0 if quantity & 1 else 0.1
        fields[f"{HUMIDITY[function][storage & 0x3]}_pct"] = round(value * factor, 1)
    elif table == 0x7D and quantity in VERSIONS and value is not None:
        fields[VERSIONS[quantity]] = value
    elif table == 0x7D and quantity == 0x1B and data:
        # Tamper sets bits 0 and 4; open sets bits 2 and 6, closed clears them.
        fields["switch"] = "open" if data[0] & 0x44 == 0x44 else "closed"
    elif table == 0x7D and quantity == 0x3A and len(data) >= 4:
        fields[f"counter_{subunit}"] = int.from_bytes(data[:4], "little")      # 32 bits of the 48
    return consumed


def _primary(fields: dict[str, Any], data: bytes, coding: int, value: int | None, quantity: int,
             combinable: int, storage: int, function: int) -> None:
    """A record of the primary VIF's table into ``fields``."""
    n = quantity & 0x07
    if quantity & 0x7E == 0x6C:
        # A time point: a date, or a date and a time, the start of a period for the combinable VIFE 39h.
        text = time_point(data, coding)
        if text is not None:
            base = "date" if quantity & 1 == 0 else "start_date_time" if combinable == 0x39 else "date_time"
            fields[_key(base, function, storage, "")] = text
        return
    if value is None:
        return
    if quantity & 0xF8 == 0x10:
        # A volume, 10^(n-6) m3: the storage numbers 8 to 19 the previous months'.
        if storage < 8:
            fields[_key("volume", function, storage, "m3")] = scaled(value, n - 6)
        elif storage <= 19:
            fields[f"{FUNCTIONS[function]}volume_month_{storage - 7}_m3"] = scaled(value, n - 6)
        return
    if quantity & 0xFC in (0x20, 0x24):
        # On time and operating time, in seconds, minutes, hours or days.
        base = "on_time" if quantity & 0xFC == 0x20 else "operating_time"
        fields[_key(base, function, storage, TIMES[quantity & 0x3])] = value
        return
    if quantity == 0x6E:
        fields[_key("hca", function, storage, "")] = value
        return
    for mask, code, base, unit, offset in LINEAR:
        if quantity & mask == code:
            low = quantity & (0x07 if mask == 0xF8 else 0x03)
            fields[_key(base, function, storage, unit)] = scaled(value, low + offset)
            return


def _key(base: str, function: int, storage: int, unit: str) -> str:
    """A record's key: its function, its quantity, its storage number when
    not 0, and its unit last, for the interface."""
    key = FUNCTIONS[function] + base + (f"_storage_{storage}" if storage else "")
    return f"{key}_{unit}" if unit else key


def scaled(value: int, exponent: int) -> int | float:
    """``value`` times 10 to ``exponent``, with the decimals it implies."""
    return value * 10 ** exponent if exponent >= 0 else round(value * 10.0 ** exponent, -exponent)


def time_point(data: bytes, coding: int) -> str | None:
    """A date (type G, two bytes), or a date and time (type F, four bytes,
    or type I, six), "invalid" where the meter marks it so; None for
    another length."""
    if coding == 2 and len(data) >= 2:
        if data[1] & 0x0F > 12:
            return "invalid"
        return f"{2000 + _year(data[0], data[1]):04d}-{data[1] & 0x0F:02d}-{data[0] & 0x1F:02d}"
    if coding == 4 and len(data) >= 4:
        if data[0] & 0x80:
            return "invalid"
        return (f"{2000 + _year(data[2], data[3]):04d}-{data[3] & 0x0F:02d}-{data[2] & 0x1F:02d}"
                f"T{data[1] & 0x1F:02d}:{data[0] & 0x3F:02d}:00")
    if coding == 6 and len(data) >= 6:
        if data[1] & 0x80:
            return "invalid"
        return (f"{2000 + _year(data[3], data[4]):04d}-{data[4] & 0x0F:02d}-{data[3] & 0x1F:02d}"
                f"T{data[2] & 0x1F:02d}:{data[1] & 0x3F:02d}:{data[0] & 0x3F:02d}")
    return None


def _year(day_byte: int, month_byte: int) -> int:
    return (day_byte & 0xE0) >> 5 | (month_byte & 0xF0) >> 1
