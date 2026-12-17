"""The ISM sensors' described decoder (docs/design/plugins.md, ISM
sensors, The described decoder, pull request 9a): protocols that the user
describes in the plugin's settings, as data, never code, read by
``pulses``' chain beside the shipped ones.

A description, one of ``LIMIT`` at most, gives:

- ``name``, the sensors' model, and ``on``, its box;
- ``modulation``, ``ook`` or ``fsk``, and ``slicer`` with its timings in
  microseconds: ``pwm`` (``short_us`` and ``long_us`` pulses, a 0 and a
  1, a gap beyond ``gap_us`` ending a row), ``ppm`` (``pulse_us`` pulses,
  ``short_us`` and ``long_us`` gaps, ``gap_us`` ending a row),
  ``manchester`` or ``nrz`` (``bit_us`` a bit); ``invert``, the bits read
  the other way round;
- ``preamble``, the bits, 0 and 1, after which the frame starts, or none,
  the frame starting at its row's first bit, and ``bits``, the frame's
  length after it;
- ``check``: ``none``, a frame then kept only when it comes twice in the
  transmission, as the chain's protocols without a check, or one of the
  chain's on the frame's last byte or bytes, over the bytes before them:
  ``sum8``, ``xor8``, ``crc8`` and ``crc16`` with their ``poly`` and
  ``init``, the frame then a whole number of bytes, a byte at least
  before its check;
- ``fields``, ``FIELDS`` at most, each its ``name``, its ``first`` bit
  in the frame and its ``bits``, most significant first, ``signed`` in
  two's complement or not, then multiplied by ``scale`` and added
  ``offset``, its ``unit`` among ``UNITS``, which ends its key as the
  interface reads it (``temperature`` in ``c``, ``temperature_c``), and
  its ``role``: a ``value``, the sensor's ``id`` or ``channel``, both as
  read, or its ``latitude`` or ``longitude`` in degrees, the two
  together, which give the sensor a position; a value's key is never
  one that the plugin, the core or the interface reads otherwise
  (``RESERVED``), such as ``geometry``, ``shape`` or ``name``.

``checked`` makes of a description's JSON text the setting's value, the
same text written alike, or refuses it, saying why; ``protocols`` gives
the chain's protocols of those whose box is ticked. A frame of all zeros
or all ones is no frame. The readings carry the description's name as
their model, the id as text, the channel and the fields by their keys.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Mapping
from typing import Any

import numpy as np

from .core import GEOMETRY_FIELD, NAME_KEY_FIELD
from .pulses import (FSK, OOK, Manchester, Nrz, Ppm, Protocol, Pwm, Reading, Row, add_bytes, crc8, crc16,
                     find_pattern, xor_bytes)

DESCRIBED = "described"         # their family
LIMIT = 20                      # descriptions at most
FIELDS = 32                     # fields of a description at most
NAME_MAX = 32                   # characters of a description's name
FIELD_NAME = re.compile(r"[a-z][a-z0-9_]{0,23}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]*")
MODULATIONS = {"ook": OOK, "fsk": FSK}
SLICERS = {"pwm": ("short_us", "long_us", "gap_us"), "ppm": ("pulse_us", "short_us", "long_us", "gap_us"),
           "manchester": ("bit_us",), "nrz": ("bit_us",)}
TIMINGS = ("pulse_us", "short_us", "long_us", "gap_us", "bit_us")
SHORTEST_US, LONGEST_US = 20.0, 100_000.0
CHECKS = {"none": 0, "sum8": 1, "xor8": 1, "crc8": 1, "crc16": 2}     # each check's bytes
CHECKED = {"none": "Repeat", "sum8": "Sum", "xor8": "XOR", "crc8": "CRC", "crc16": "CRC"}
FRAME_BITS = (8, 1024)
PREAMBLE_MAX = 64
FIELD_BITS = 64
ROLES = ("value", "id", "channel", "latitude", "longitude")
# The units that a value's key may end with, as the interface shows them (web/plugins.js, web/units.js).
UNITS = ("", "c", "pct", "hpa", "kpa", "bar", "psi", "mm", "km_h", "deg", "m", "s", "w", "kwh", "m3", "db")
CONVERTED = ("kpa", "bar", "psi", "km_h", "m")      # those that the interface converts to the units chosen
UNIT_TEXT = {"c": " °C", "pct": " %", "hpa": " hPa", "mm": " mm", "deg": "°", "s": " s", "w": " W", "kwh": " kWh",
             "m3": " m³", "db": " dB"}
# The keys that the plugin gives its entities itself, or that its results read otherwise: the core's
# geometry, which it checks and would stop the plugin for (core.GEOMETRY_FIELD), the map's shape, colour and
# outline, and the name that an entity sends, which the table and card leave out (web/plugins.js, MAP_ONLY,
# LEFT_OUT), and the name that the user gives, which takes the entity's ``name`` field (namedEntities).
RESERVED = frozenset({"model", "identifier", "channel", "family", NAME_KEY_FIELD, "frequency_hz", "level_db", "frames",
                      "presses", "battery", "latitude", "longitude", "id", "time", "freq", "snr",
                      "says", "protocol", GEOMETRY_FIELD, "shape", "colour", "outlined", "broadcast_name", "name"})
KEYS = {"name", "on", "modulation", "slicer", *TIMINGS, "invert", "preamble", "bits", "check", "poly", "init",
        "fields"}
FIELD_KEYS = {"name", "first", "bits", "signed", "scale", "offset", "unit", "role"}
REPEATS = 2                     # a frame without a check comes this often in its transmission
NRZ_LONGEST = 32                # an NRZ run of more bits ends a row: a field of zeros or ones takes up to 32


def checked(text: str) -> str:
    """The described protocols of ``text``, a JSON list, written as the
    setting keeps them; raises ValueError, saying why, refusing them all
    for one that is not right."""
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):     # a list nested past the parser's depth: no description either
        raise ValueError("the described protocols are not JSON") from None
    if not isinstance(value, list):
        raise ValueError("the described protocols are a list")
    if len(value) > LIMIT:
        raise ValueError(f"{LIMIT} described protocols at most")
    descriptions = [description(each) for each in value]
    names = [each["name"].casefold() for each in descriptions]
    if len(set(names)) != len(names):
        raise ValueError("two described protocols share a name")
    return json.dumps(descriptions, separators=(",", ":"))


def description(value: object) -> dict[str, Any]:
    """One description, as the setting keeps it: its keys in their order,
    the timings of its slicer alone; raises ValueError, saying why."""
    if not isinstance(value, dict):
        raise ValueError("a described protocol is an object")
    unknown = set(value) - KEYS
    if unknown:
        raise ValueError(f"unknown key of a described protocol: {sorted(unknown)[0][:40]}")
    name = value.get("name")
    if not isinstance(name, str) or not NAME.fullmatch(name) or len(name) > NAME_MAX or name != name.strip():
        raise ValueError(f"a described protocol's name is {NAME_MAX} letters, digits, spaces, dots, dashes or "
                         "underscores at most, a letter or digit first")
    where = f"described protocol {name}"
    result: dict[str, Any] = {"name": name, "on": _bool(value.get("on"), f"{where}: on")}
    modulation, slicer = value.get("modulation"), value.get("slicer")
    if modulation not in MODULATIONS:
        raise ValueError(f"{where}: its modulation is ook or fsk")
    if slicer not in SLICERS:
        raise ValueError(f"{where}: its slicer is one of {', '.join(SLICERS)}")
    result.update(modulation=modulation, slicer=slicer)
    for key in SLICERS[slicer]:
        result[key] = _number(value.get(key), f"{where}: {key}", SHORTEST_US, LONGEST_US)
    if slicer in ("pwm", "ppm"):
        if result["short_us"] == result["long_us"]:
            raise ValueError(f"{where}: its short and long times differ")
        if result["gap_us"] <= max(result["short_us"], result["long_us"]):
            raise ValueError(f"{where}: the gap that ends a row is longer than its long time")
    result["invert"] = _bool(value.get("invert", False), f"{where}: invert")
    preamble = value.get("preamble", "")
    if not isinstance(preamble, str) or len(preamble) > PREAMBLE_MAX or set(preamble) - {"0", "1"}:
        raise ValueError(f"{where}: its preamble is {PREAMBLE_MAX} bits at most, 0 and 1")
    result["preamble"] = preamble
    bits = _integer(value.get("bits"), f"{where}: bits", *FRAME_BITS)
    result["bits"] = bits
    check = value.get("check")
    if check not in CHECKS:
        raise ValueError(f"{where}: its check is one of {', '.join(CHECKS)}")
    result["check"] = check
    if CHECKS[check] and bits % 8:
        raise ValueError(f"{where}: a frame with a check is a whole number of bytes")
    if CHECKS[check] and bits <= 8 * CHECKS[check]:
        # A frame of its check alone passes one value, or none that is not constant: it would read nothing.
        raise ValueError(f"{where}: a frame with a check holds a byte at least before it")
    if check in ("crc8", "crc16"):
        top = 0xFF if check == "crc8" else 0xFFFF
        result["poly"] = _integer(value.get("poly"), f"{where}: poly", 1, top)
        result["init"] = _integer(value.get("init", 0), f"{where}: init", 0, top)
    fields = value.get("fields")
    if not isinstance(fields, list) or not 1 <= len(fields) <= FIELDS:
        raise ValueError(f"{where}: from 1 to {FIELDS} fields")
    result["fields"] = [_field(each, bits, where) for each in fields]
    names = [each["name"] for each in result["fields"]]
    if len(set(names)) != len(names):
        raise ValueError(f"{where}: two fields share a name")
    roles = [each["role"] for each in result["fields"] if each["role"] != "value"]
    if len(set(roles)) != len(roles):
        raise ValueError(f"{where}: one field at most for its id, its channel, its latitude and its longitude")
    if ("latitude" in roles) != ("longitude" in roles):
        raise ValueError(f"{where}: a latitude and a longitude go together")
    return result


def _field(value: object, frame_bits: int, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{where}: a field is an object")
    unknown = set(value) - FIELD_KEYS
    if unknown:
        raise ValueError(f"{where}: unknown key of a field: {sorted(unknown)[0][:40]}")
    name = value.get("name")
    if not isinstance(name, str) or not FIELD_NAME.fullmatch(name):
        raise ValueError(f"{where}: a field's name is 24 lower-case letters, digits or underscores at most, "
                         "a letter first")
    where = f"{where}, field {name}"
    role = value.get("role", "value")
    if role not in ROLES:
        raise ValueError(f"{where}: its role is one of {', '.join(ROLES)}")
    unit = value.get("unit", "")
    if unit not in UNITS:
        raise ValueError(f"{where}: its unit is none or one of {', '.join(UNITS[1:])}")
    if role != "value" and unit:
        raise ValueError(f"{where}: only a value has a unit")
    if role == "value" and _key(name, unit) in RESERVED:
        raise ValueError(f"{where}: {_key(name, unit)} is the plugin's own")
    first = _integer(value.get("first"), f"{where}: first", 0, frame_bits - 1)
    bits = _integer(value.get("bits"), f"{where}: bits", 1, FIELD_BITS)
    if first + bits > frame_bits:
        raise ValueError(f"{where}: its bits lie beyond the frame's {frame_bits}")
    return {"name": name, "first": first, "bits": bits, "signed": _bool(value.get("signed", False), f"{where}: signed"),
            "scale": _scale(value.get("scale", 1), f"{where}: scale"),
            "offset": _number(value.get("offset", 0), f"{where}: offset", -1e9, 1e9), "unit": unit, "role": role}


def _key(name: str, unit: str) -> str:
    """A value's key: its name, then its unit."""
    return f"{name}_{unit}" if unit else name


def _bool(value: object, where: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{where} is true or false")
    return value


def _number(value: object, where: str, low: float, high: float) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
            or not low <= value <= high:
        raise ValueError(f"{where} is a number from {low:g} to {high:g}")
    return value


def _integer(value: object, where: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{where} is a whole number from {low} to {high}")
    return value


def _scale(value: object, where: str) -> float | int:
    number = _number(value, where, -1e6, 1e6)
    if number == 0:
        raise ValueError(f"{where} is not 0")
    return number


# Reading --------------------------------------------------------------------------------


def protocols(text: str) -> tuple[Protocol, ...]:
    """The chain's protocols of the descriptions of ``text``, the setting's
    value, whose box is ticked."""
    return tuple(protocol(each) for each in json.loads(text) if each["on"])


def protocol(described: Mapping[str, Any]) -> Protocol:
    """The chain's protocol of a description, as ``description`` gives it."""
    return Protocol(f"Described {described['name']}", DESCRIBED, MODULATIONS[described["modulation"]],
                    _slicer(described), _reader(described), "described by the user")


def _slicer(described: Mapping[str, Any]) -> Pwm | Ppm | Manchester | Nrz:
    seconds = {key: described[key] * 1e-6 for key in TIMINGS if key in described}
    slicer = described["slicer"]
    if slicer == "pwm":
        return Pwm(seconds["short_us"], seconds["long_us"], seconds["gap_us"],
                   long_is_one=described["long_us"] > described["short_us"])
    if slicer == "ppm":
        return Ppm(seconds["pulse_us"], seconds["short_us"], seconds["long_us"], seconds["gap_us"])
    if slicer == "manchester":
        return Manchester(seconds["bit_us"] / 2)
    return Nrz(seconds["bit_us"], longest=NRZ_LONGEST)


def _reader(described: Mapping[str, Any]) -> Callable[[list[Row]], list[Reading]]:
    preamble = [int(bit) for bit in described["preamble"]]
    length, check = described["bits"], described["check"]

    def read(rows: list[Row]) -> list[Reading]:
        frames: dict[bytes, tuple[np.ndarray, float, int]] = {}     # each frame, its first start and its count
        for row in rows:
            bits = 1 - row.bits if described["invert"] else row.bits
            starts = [index + len(preamble) for index in find_pattern(bits, preamble)] if preamble else [0]
            for start in starts:
                frame = bits[start:start + length]
                if len(frame) < length or frame.min() == frame.max():
                    continue
                key = frame.tobytes()
                first = frames.get(key)
                frames[key] = (frame, row.start_s, 1) if first is None else (first[0], first[1], first[2] + 1)
        readings = []
        for frame, start_s, count in frames.values():
            data = np.packbits(frame.astype(np.uint8)).tobytes()
            if not (count >= REPEATS if check == "none" else _passes(data, described)):
                continue
            reading = _reading(described, frame, data, start_s)
            if reading is not None:
                readings.append(reading)
        return readings

    return read


def _passes(data: bytes, described: Mapping[str, Any]) -> bool:
    check = described["check"]
    if check == "sum8":
        return add_bytes(data[:-1]) == data[-1]
    if check == "xor8":
        return xor_bytes(data[:-1]) == data[-1]
    if check == "crc8":
        return crc8(data[:-1], described["poly"], described["init"]) == data[-1]
    return crc16(data[:-2], described["poly"], described["init"]) == int.from_bytes(data[-2:], "big")


def _reading(described: Mapping[str, Any], frame: np.ndarray, data: bytes, start_s: float) -> Reading | None:
    identifier, channel = "", None
    fields: dict[str, Any] = {}
    position: dict[str, float] = {}
    for field in described["fields"]:
        raw = int("".join(map(str, frame[field["first"]:field["first"] + field["bits"]].tolist())), 2)
        if field["signed"] and raw >> (field["bits"] - 1):
            raw -= 1 << field["bits"]
        role = field["role"]
        if role == "id":
            identifier = str(raw)
        elif role == "channel":
            channel = raw
        else:
            value = round(raw * field["scale"] + field["offset"], 6)
            if role == "value":
                fields[_key(field["name"], field["unit"])] = int(value) if float(value).is_integer() else value
            else:
                position[role] = value
    if position and abs(position["latitude"]) <= 90 and abs(position["longitude"]) <= 180:
        fields.update(latitude=position["latitude"], longitude=position["longitude"])
    if channel is not None:
        fields["channel"] = channel
    return Reading(described["name"], identifier, channel, fields, data, start_s, CHECKED[described["check"]])


def says(fields: Mapping[str, Any]) -> str:
    """What a described sensor's frame says: each value by its name, with
    its unit, or by its key between braces where the interface converts
    it to the unit chosen ("temperature 21.5 °C, wind {wind_km_h}")."""
    parts = []
    for key, value in fields.items():
        if key in RESERVED or isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        unit = next((unit for unit in sorted(UNITS, key=len, reverse=True) if unit and key.endswith(f"_{unit}")), "")
        name = (key[:-len(unit) - 1] if unit else key).replace("_", " ")
        if unit in CONVERTED:
            parts.append(f"{name} {{{key}}}")
        else:
            parts.append(f"{name} {value:g}{UNIT_TEXT.get(unit, '')}")
    return ", ".join(parts)
