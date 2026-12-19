"""The satellites that Radiolack predicts (docs/design/plugins.md,
Satellites, the third plugin, What it is): the shipped file's and the
user's.

``web/satellites.json`` ships the satellites and their frequencies, each
from a primary document read (docs/design/band-plan.md, The satellites'
file), updated with Radiolack's versions. The user adds satellites of their
own, kept in the settings folder by the store and changed from any client,
as bookmarks are: a user's satellite that carries a shipped one's catalogue
number replaces it, so that a frequency that changed is fixed before a
release brings it, and removing it brings the shipped one back.

A satellite is its NORAD catalogue number, its name, 1 to MAX_NAME_CHARS
characters on one line, and its frequencies, 1 to MAX_FREQUENCIES: each a
whole number of Hz, a ``downlink`` or an ``uplink``, its mode (MODES), its
use (USES), and for an uplink a CTCSS tone, and for APRS's uplink the path
that the satellite's operators give. A weather satellite's LRPT
(docs/design/plugins.md, Meteor-M) is a downlink in OQPSK, the one use of
that mode, which no VFO's mode plays: Follow never takes it (sky.py). Clients change the user's
satellites with commands (docs/design/protocol.md):
``{"action": "add", "number", "name", "frequencies"}``,
``{"action": "change", "number", ...the fields that change}`` and
``{"action": "remove", "number"}``.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import math
import re
import unicodedata
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .elements import MAX_NUMBER, Kept

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).with_name("web")
SHIPPED_FILE = WEB_DIR / "satellites.json"
FILE_FORMAT = 1
MAX_OWN = 50                    # the user's satellites: a few dozen at most
MAX_FREQUENCIES = 16            # a few each
MAX_NAME_CHARS = 40
FREQUENCY_RANGE_HZ = (1, 100_000_000_000)    # as the VFO's
DIRECTIONS = ("downlink", "uplink")
MODES = ("NFM", "USB", "LSB", "CW", "OQPSK")
USES = ("voice", "aprs", "repeater", "beacon", "telemetry", "sstv", "lrpt")
TONE_RANGE_HZ = (67.0, 254.1)   # CTCSS's tones
MAX_PATH_CHARS = 40
# APRS's path, such as ARISS or WIDE2-1: eight hops at most, each as AX.25 writes an
# address (ax25.address), one to six capitals and digits and an SSID from 0 to 15.
_HOP = r"[A-Z0-9]{1,6}(-([0-9]|1[0-5]))?"
_PATH = re.compile(rf"{_HOP}(,{_HOP}){{0,7}}")
_FREQUENCY_FIELDS = ("frequency_hz", "direction", "mode", "use", "tone_hz", "path")
_FIELDS = ("number", "name", "frequencies")


@dataclasses.dataclass(frozen=True)
class Frequency:
    frequency_hz: int
    direction: str
    mode: str
    use: str
    tone_hz: float | None = None    # an uplink's CTCSS tone
    path: str | None = None         # APRS's uplink: the path its operators give

    def describe(self) -> dict[str, Any]:
        """As the satellites message and the user's file give it."""
        return {"frequency_hz": self.frequency_hz, "direction": self.direction, "mode": self.mode,
                "use": self.use, "tone_hz": self.tone_hz, "path": self.path}


@dataclasses.dataclass(frozen=True)
class Satellite:
    number: int
    name: str
    frequencies: tuple[Frequency, ...]

    def stored(self) -> dict[str, Any]:
        """As the user's file keeps it."""
        return {"number": self.number, "name": self.name,
                "frequencies": [frequency.describe() for frequency in self.frequencies]}


def checked_satellite(entry: object) -> Satellite:
    """The satellite that ``entry`` describes, in the shipped file's form.
    Raises ValueError for anything else."""
    if not isinstance(entry, dict):
        raise ValueError("a satellite must be a JSON object")
    unknown = next((name for name in entry if name not in _FIELDS), None)
    if unknown is not None:
        raise ValueError(f"unknown satellite field: {str(unknown)[:40]}")
    missing = next((name for name in _FIELDS if name not in entry), None)
    if missing is not None:
        raise ValueError(f"a satellite needs its {missing}")
    return Satellite(_number(entry["number"]), _name(entry["name"]), _frequencies(entry["frequencies"]))


def load_shipped(path: Path = SHIPPED_FILE) -> tuple[Satellite, ...]:
    """The shipped file's satellites: none when it cannot be read, which the
    log says."""
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(content, dict) or content.get("format") != FILE_FORMAT:
            raise ValueError(f"not a satellites file of format {FILE_FORMAT}")
        if set(content) != {"format", "satellites"} or not isinstance(content["satellites"], list):
            raise ValueError("a satellites file holds its format and its satellites alone")
        satellites = tuple(checked_satellite(entry) for entry in content["satellites"])
        if len({satellite.number for satellite in satellites}) != len(satellites):
            raise ValueError("a catalogue number appears twice")
    except (OSError, ValueError, RecursionError) as error:
        log.warning("the satellites' file %s cannot be read: %s", path.name, error)
        return ()
    return satellites


class Satellites:
    """The shipped satellites and the user's, by catalogue number."""

    def __init__(self, shipped: Iterable[Satellite], stored: object = None) -> None:
        """Start from the ``shipped`` satellites and ``stored``, the user's
        file's list: entries that are not valid are left out, which the log
        says."""
        self._shipped = {satellite.number: satellite for satellite in shipped}
        self._own: dict[int, Satellite] = {}
        if stored is None:
            return
        if not isinstance(stored, list):
            log.warning("the saved satellites are not a list: none is used")
            return
        for entry in stored:
            try:
                if len(self._own) >= MAX_OWN:
                    raise ValueError(f"more than {MAX_OWN} satellites")
                satellite = checked_satellite(entry)
                if satellite.number in self._own:
                    raise ValueError("a satellite appears twice")       # the log names none
                self._own[satellite.number] = satellite
            except ValueError as error:
                log.warning("a saved satellite is left out: %s", error)

    def numbers(self) -> set[int]:
        """The catalogue numbers of the satellites listed."""
        return set(self._shipped) | set(self._own)

    def get(self, number: int) -> Satellite | None:
        """The satellite listed under ``number``: the user's, if any."""
        return self._own.get(number, self._shipped.get(number))

    def apply(self, command: Mapping[str, object]) -> None:
        """Add, change or remove one of the user's satellites. Raises
        ValueError, changing nothing, when the command is refused."""
        fields = dict(command)
        action = fields.pop("action", None)
        if action not in ("add", "change", "remove"):
            raise ValueError("a satellite's action is add, change or remove")
        if "number" not in fields:
            raise ValueError("a satellite's command names its catalogue number")
        number = _number(fields["number"])
        if action == "remove":
            if set(fields) != {"number"}:
                raise ValueError("removing a satellite takes its catalogue number alone")
            if number not in self._own:
                raise ValueError(f"satellite {number} is not one of yours")
            del self._own[number]
            return
        if action == "add":
            if number in self._own:
                raise ValueError(f"satellite {number} is already one of yours: change it")
            if len(self._own) >= MAX_OWN:
                raise ValueError(f"there are already {MAX_OWN} satellites of yours, the most Radiolack keeps")
            self._own[number] = checked_satellite(fields)
            return
        current = self._own.get(number)
        if current is None:
            raise ValueError(f"satellite {number} is not one of yours")
        unknown = next((name for name in fields if name not in _FIELDS), None)
        if unknown is not None:
            raise ValueError(f"unknown satellite field: {str(unknown)[:40]}")
        if set(fields) == {"number"}:
            raise ValueError("a change of a satellite sets its name or its frequencies")
        self._own[number] = dataclasses.replace(
            current,
            name=_name(fields["name"]) if "name" in fields else current.name,
            frequencies=_frequencies(fields["frequencies"]) if "frequencies" in fields else current.frequencies)

    def describe(self, elements: Kept) -> list[dict[str, Any]]:
        """The satellites as the satellites message gives them, by name,
        ignoring case, then by number, each with its kept ``elements``."""
        listed = [self.get(number) for number in self.numbers()]
        described = []
        for satellite in sorted(listed, key=lambda each: (each.name.casefold(), each.number)):
            kept = elements.get(satellite.number)
            described.append({**satellite.stored(), "own": satellite.number in self._own,
                              "shipped": satellite.number in self._shipped,
                              "elements": None if kept is None else kept.describe()})
        return described

    def stored(self) -> list[dict[str, Any]]:
        """The user's satellites as their file keeps them, by number."""
        return [satellite.stored() for _, satellite in sorted(self._own.items())]


def _number(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_NUMBER:
        raise ValueError(f"a satellite's catalogue number is a whole number from 1 to {MAX_NUMBER}")
    return value


def _name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("a satellite's name must be text")
    name = " ".join(value.split())
    if not name:
        raise ValueError("a satellite's name cannot be empty")
    if len(name) > MAX_NAME_CHARS:
        raise ValueError(f"a satellite's name is at most {MAX_NAME_CHARS} characters")
    if any(unicodedata.category(char) in ("Cc", "Cf", "Cs") for char in name):
        raise ValueError("a satellite's name cannot hold control characters")
    return name


def _frequencies(value: object) -> tuple[Frequency, ...]:
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_FREQUENCIES:
        raise ValueError(f"a satellite has 1 to {MAX_FREQUENCIES} frequencies")
    found = tuple(_frequency(entry) for entry in value)
    if len(set(found)) != len(found):
        raise ValueError("a satellite's frequency appears twice")
    return found


def _frequency(entry: object) -> Frequency:
    if not isinstance(entry, dict):
        raise ValueError("a satellite's frequency must be a JSON object")
    unknown = next((name for name in entry if name not in _FREQUENCY_FIELDS), None)
    if unknown is not None:
        raise ValueError(f"unknown frequency field: {str(unknown)[:40]}")
    hz = entry.get("frequency_hz")
    if isinstance(hz, bool) or not isinstance(hz, int) or not FREQUENCY_RANGE_HZ[0] <= hz <= FREQUENCY_RANGE_HZ[1]:
        raise ValueError("a satellite's frequency is a whole number of Hz, from 1 Hz to 100 GHz")
    direction, mode, use = entry.get("direction"), entry.get("mode"), entry.get("use")
    if direction not in DIRECTIONS:
        raise ValueError(f"a frequency's direction is one of {', '.join(DIRECTIONS)}")
    if mode not in MODES:
        raise ValueError(f"a satellite's mode is one of {', '.join(MODES)}")
    if use not in USES:
        raise ValueError(f"a frequency's use is one of {', '.join(USES)}")
    if (mode == "OQPSK") != (use == "lrpt") or (use == "lrpt" and direction != "downlink"):
        raise ValueError("LRPT is a downlink in OQPSK, and OQPSK is LRPT's alone")
    tone = entry.get("tone_hz")
    if tone is not None:
        if direction != "uplink":
            raise ValueError("only an uplink has a tone")
        if (isinstance(tone, bool) or not isinstance(tone, (int, float)) or not math.isfinite(tone)
                or not TONE_RANGE_HZ[0] <= tone <= TONE_RANGE_HZ[1]):
            raise ValueError(f"a tone lies from {TONE_RANGE_HZ[0]:g} to {TONE_RANGE_HZ[1]:g} Hz")
        tone = round(float(tone), 1)
    path = entry.get("path")
    if path is not None:
        if direction != "uplink" or use != "aprs":
            raise ValueError("only APRS's uplink has a path")
        if not isinstance(path, str) or len(path) > MAX_PATH_CHARS or not _PATH.fullmatch(path):
            raise ValueError("an APRS path is up to eight call signs or aliases separated by commas, such as "
                             "ARISS, each with an SSID from 0 to 15 or none")
    return Frequency(hz, direction, mode, use, tone, path)
