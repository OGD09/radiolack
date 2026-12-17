"""The satellites' orbital elements (docs/design/plugins.md, Satellites, the
third plugin, What it is): the mean elements that SGP4 propagates, read from
a file that this computer's interfaces import or from CelesTrak
(celestrak.py), and kept with the settings, each with where it came from.

A file holds one or more element sets in one of three formats, which
``parse`` tells apart by their first character:

- OMM in JSON, as CelesTrak writes it (``FORMAT=json``): an array of
  objects, or one object, whose keys are OMM's (``NORAD_CAT_ID``,
  ``EPOCH``, ``MEAN_MOTION`` and the others of ``_OMM_FIELDS``), their
  values numbers or numbers written as text, as Space-Track writes them;
- OMM in XML, CCSDS's NDM/XML, as CelesTrak writes it (``FORMAT=xml``):
  every ``omm`` element, namespaces ignored, a document type refused so
  that no entity is ever expanded, read as a stream, an ``omm`` within
  another and elements nested deeper than ``MAX_XML_DEPTH`` refused;
- two-line elements, each pair with its checksums, a name line before it
  or not, catalogue numbers in the Alpha-5 form too. Two-line elements
  cannot write a number above 339,999 (Alpha-5's last), which OMM can.

An element set's epoch is kept to the microsecond, in UTC; its mean motion
is the Kozai mean motion that SGP4 takes, in revolutions a day, and its
derivatives are those that two-line elements and OMM write, the first
divided by two and the second by six, which SGP4 does not use. ``parse``
leaves out the sets that do not hold valid elements and says how many; it
raises ValueError when none is valid.

The engine keeps the latest set of each listed satellite (satellites.py):
``Kept`` holds them with their source, ``file`` or ``celestrak``, and
their saved form, an older epoch never replacing a newer one, a set dated
more than 30 days after this computer's clock (``AHEAD_S``) left out.
"""

from __future__ import annotations

import dataclasses
import datetime
import json
import logging
import math
import xml.etree.ElementTree as ElementTree
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, NamedTuple

MAX_FILE_BYTES = 16 * 1024 * 1024       # CelesTrak's whole active catalogue in JSON is about 7 MiB
MAX_NUMBER = 999_999_999                # OMM's catalogue numbers have up to nine digits
MAX_XML_DEPTH = 16                      # CelesTrak's OMM in XML nests 7 deep
_XML_CHUNK = 1024 * 1024                # the characters handed to the XML parser at a time
SOURCES = ("file", "celestrak")
STALE_S = 7 * 86_400                    # elements older than a week are worth replacing (the table warns)
AHEAD_S = 30 * 86_400                   # a set dated further after this computer's clock is refused
_EARLIEST = datetime.datetime(1957, 1, 1, tzinfo=datetime.timezone.utc)    # Sputnik's year
_LATEST = datetime.datetime(2100, 1, 1, tzinfo=datetime.timezone.utc)
_OMM_FIELDS = {     # OMM's key: the Elements field it gives
    "NORAD_CAT_ID": "number", "EPOCH": "epoch", "MEAN_MOTION": "mean_motion", "ECCENTRICITY": "eccentricity",
    "INCLINATION": "inclination_deg", "RA_OF_ASC_NODE": "raan_deg", "ARG_OF_PERICENTER": "arg_perigee_deg",
    "MEAN_ANOMALY": "mean_anomaly_deg", "BSTAR": "bstar", "MEAN_MOTION_DOT": "mean_motion_dot",
    "MEAN_MOTION_DDOT": "mean_motion_ddot"}
_OPTIONAL = ("BSTAR", "MEAN_MOTION_DOT", "MEAN_MOTION_DDOT")     # zero when a file leaves them out
_ALPHA5 = "ABCDEFGHJKLMNPQRSTUVWXYZ"     # Alpha-5's first character, 10 to 33: no I nor O

log = logging.getLogger(__name__)


@dataclasses.dataclass(frozen=True)
class Elements:
    """One satellite's mean elements at their epoch, as SGP4 takes them."""

    number: int                     # NORAD catalogue number
    epoch: datetime.datetime        # UTC, to the microsecond
    mean_motion: float              # revolutions a day (Kozai)
    eccentricity: float
    inclination_deg: float
    raan_deg: float                 # right ascension of the ascending node
    arg_perigee_deg: float
    mean_anomaly_deg: float
    bstar: float = 0.0              # drag term, per Earth radius
    mean_motion_dot: float = 0.0    # revolutions a day squared, divided by two
    mean_motion_ddot: float = 0.0   # revolutions a day cubed, divided by six

    def __post_init__(self) -> None:
        _check(self)

    @property
    def epoch_s(self) -> float:
        """The epoch in seconds since 1970 (POSIX time)."""
        return self.epoch.timestamp()

    def saved(self) -> dict[str, Any]:
        """As the elements file keeps it."""
        return {"number": self.number, "epoch": epoch_text(self.epoch), "mean_motion": self.mean_motion,
                "eccentricity": self.eccentricity, "inclination_deg": self.inclination_deg,
                "raan_deg": self.raan_deg, "arg_perigee_deg": self.arg_perigee_deg,
                "mean_anomaly_deg": self.mean_anomaly_deg, "bstar": self.bstar,
                "mean_motion_dot": self.mean_motion_dot, "mean_motion_ddot": self.mean_motion_ddot}


class Taken(NamedTuple):
    """What ``Kept.take`` did with a file's or a fetch's sets."""

    imported: int       # the satellites that got newer elements
    unlisted: int       # the sets of satellites not listed
    older: int          # the sets no newer than those kept
    ahead: int          # the sets dated more than AHEAD_S after this computer's clock


@dataclasses.dataclass(frozen=True)
class Parsed:
    """What a file held: its valid element sets, in its order, and how many
    it held that were not."""

    elements: tuple[Elements, ...]
    invalid: int


def epoch_text(epoch: datetime.datetime) -> str:
    """``epoch`` as the elements file and the protocol write it, in UTC to the
    microsecond: ``2026-12-08T11:56:35.123456Z``."""
    return epoch.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse(data: bytes) -> Parsed:
    """The element sets of a file's content ``data``, in OMM's JSON or XML or
    as two-line elements. Raises ValueError when it is none of them, or holds
    no valid set."""
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"the file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MiB")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("the file is not text in UTF-8") from None
    start = text.lstrip()[:1]
    if start in ("[", "{"):
        found, invalid = _from_json(text)
    elif start == "<":
        found, invalid = _from_xml(text)
    else:
        found, invalid = _from_tle(text)
    if not found:
        if invalid:
            raise ValueError(f"the file holds no valid orbital elements ({invalid} not valid)")
        raise ValueError("the file holds no orbital elements: OMM in JSON or XML, or two-line elements")
    return Parsed(tuple(found), invalid)


def from_omm(fields: Mapping[str, object]) -> Elements:
    """The elements of one OMM record, its keys OMM's. Raises ValueError for a
    record without the elements, or with invalid ones."""
    values: dict[str, Any] = {}
    for key, field in _OMM_FIELDS.items():
        value = fields.get(key)
        if value is None or value == "":
            if key in _OPTIONAL:
                continue
            raise ValueError(f"no {key}")
        if field == "epoch":
            values[field] = _omm_epoch(value)
        elif field == "number":
            values[field] = _whole(value, key)
        else:
            values[field] = _number(value, key)
    return Elements(**values)


def from_tle(line1: str, line2: str) -> Elements:
    """The elements of two-line elements, each line checked by its checksum.
    Raises ValueError for lines that are not valid."""
    line1, line2 = line1.rstrip(), line2.rstrip()
    for index, line in ((1, line1), (2, line2)):
        if len(line) < 69 or not line.startswith(f"{index} "):
            raise ValueError(f"line {index} is not a two-line element's")
        if not line[68].isdigit() or _checksum(line) != int(line[68]):
            raise ValueError(f"line {index}'s checksum does not match")
    number = _tle_number(line1[2:7])
    if _tle_number(line2[2:7]) != number:
        raise ValueError("the two lines name different satellites")
    try:
        year = int(line1[18:20])
        day = float(line1[20:32])
    except ValueError:
        raise ValueError("the epoch is not valid") from None
    if not 1 <= day < 367:
        raise ValueError("the epoch's day is not valid")
    epoch = (datetime.datetime(2000 + year if year < 57 else 1900 + year, 1, 1, tzinfo=datetime.timezone.utc)
             + datetime.timedelta(days=day - 1))
    return Elements(
        number=number, epoch=epoch,
        mean_motion=_tle_float(line2[52:63], "mean motion"),
        eccentricity=_tle_float("0." + line2[26:33].strip(), "eccentricity"),
        inclination_deg=_tle_float(line2[8:16], "inclination"),
        raan_deg=_tle_float(line2[17:25], "right ascension of the ascending node"),
        arg_perigee_deg=_tle_float(line2[34:42], "argument of perigee"),
        mean_anomaly_deg=_tle_float(line2[43:51], "mean anomaly"),
        bstar=_tle_exponent(line1[53:61], "drag term"),
        mean_motion_dot=_tle_float(line1[33:43], "mean motion's first derivative"),
        mean_motion_ddot=_tle_exponent(line1[44:52], "mean motion's second derivative"))


def from_saved(saved: object) -> Elements:
    """The elements as the elements file kept them. Raises ValueError for
    anything else."""
    if not isinstance(saved, dict):
        raise ValueError("not a JSON object")
    fields = [field.name for field in dataclasses.fields(Elements)]
    unknown = next((key for key in saved if key not in fields), None)
    if unknown is not None:
        raise ValueError(f"unknown elements field: {str(unknown)[:40]}")
    missing = next((key for key in fields if key not in saved), None)
    if missing is not None:
        raise ValueError(f"no {missing}")
    values: dict[str, Any] = {}
    for key in fields:
        value = saved[key]
        if key == "epoch":
            if not isinstance(value, str):
                raise ValueError("the epoch is not text")
            values[key] = _omm_epoch(value)
        elif key == "number":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError("the catalogue number is not a whole number")
            values[key] = value
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{key} is not a number")
            values[key] = float(value)
    return Elements(**values)


@dataclasses.dataclass(frozen=True)
class KeptElements:
    """A satellite's elements as the engine keeps them: where they came
    from, ``file`` or ``celestrak``."""

    elements: Elements
    source: str

    def describe(self) -> dict[str, Any]:
        """As the satellites message gives them (docs/design/protocol.md)."""
        return {"epoch": epoch_text(self.elements.epoch), "source": self.source}


class Kept:
    """The latest elements of each satellite, by catalogue number."""

    def __init__(self, stored: object = None) -> None:
        """Start from ``stored``, the elements file's list: entries that are
        not valid are left out, which the log says."""
        self._items: dict[int, KeptElements] = {}
        if stored is None:
            return
        if not isinstance(stored, list):
            log.warning("the saved orbital elements are not a list: none is used")
            return
        for entry in stored:
            try:
                if not isinstance(entry, dict) or set(entry) != {"elements", "source"}:
                    raise ValueError("not a JSON object with elements and a source")
                if entry["source"] not in SOURCES:
                    raise ValueError(f"unknown source: {str(entry['source'])[:40]}")
                elements = from_saved(entry["elements"])
                if elements.number in self._items:
                    raise ValueError("a satellite's elements appear twice")      # the log names none
                self._items[elements.number] = KeptElements(elements, entry["source"])
            except ValueError as error:
                log.warning("saved orbital elements are left out: %s", error)

    def __contains__(self, number: object) -> bool:
        return number in self._items

    def __len__(self) -> int:
        return len(self._items)

    def get(self, number: int) -> KeptElements | None:
        """The elements kept for satellite ``number``, if any."""
        return self._items.get(number)

    def numbers(self) -> set[int]:
        """The satellites that have elements."""
        return set(self._items)

    def take(self, found: Iterable[Elements], source: str, listed: Iterable[int], now_s: float) -> Taken:
        """Keep the sets of ``found`` whose satellites ``listed`` names, from
        ``source``, unless a newer or as recent a set is kept; a file's
        latest set of a satellite wins over its others. A set dated more
        than ``AHEAD_S`` after ``now_s``, this computer's clock, is left out,
        and a kept one dated so far ahead keeps no other out, so that a set
        of a wrong date never stops the satellite's next ones; none is
        forgotten for it, as the clock may be the one that is wrong."""
        if source not in SOURCES:
            raise ValueError(f"unknown source of elements: {source}")
        wanted = set(listed)
        latest_s = now_s + AHEAD_S
        latest: dict[int, Elements] = {}
        unlisted = older = ahead = 0
        for elements in found:
            if elements.number not in wanted:
                unlisted += 1
            elif elements.epoch_s > latest_s:
                ahead += 1
            elif elements.number in latest and latest[elements.number].epoch >= elements.epoch:
                older += 1
            else:
                if elements.number in latest:
                    older += 1
                latest[elements.number] = elements
        taken = 0
        for number, elements in latest.items():
            kept = self._items.get(number)
            if kept is not None and kept.elements.epoch >= elements.epoch and kept.elements.epoch_s <= latest_s:
                older += 1
                continue
            self._items[number] = KeptElements(elements, source)
            taken += 1
        return Taken(taken, unlisted, older, ahead)

    def keep_only(self, listed: Iterable[int]) -> bool:
        """Forget the elements of the satellites that ``listed`` leaves out:
        returns whether any were forgotten."""
        wanted = set(listed)
        gone = [number for number in self._items if number not in wanted]
        for number in gone:
            del self._items[number]
        return bool(gone)

    def stored(self) -> list[dict[str, Any]]:
        """As the elements file keeps them, by catalogue number."""
        return [{"elements": kept.elements.saved(), "source": kept.source}
                for _, kept in sorted(self._items.items())]


def _check(elements: Elements) -> None:
    """Raise ValueError unless ``elements`` holds elements that SGP4 can
    take."""
    number = elements.number
    if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= MAX_NUMBER:
        raise ValueError(f"the catalogue number must be a whole number from 1 to {MAX_NUMBER}")
    epoch = elements.epoch
    if not isinstance(epoch, datetime.datetime) or epoch.tzinfo is None:
        raise ValueError("the epoch must be a time in UTC")
    if not _EARLIEST <= epoch < _LATEST:
        raise ValueError("the epoch must lie from 1957 to 2099")
    for name, low, high in (("mean_motion", 0.0, 20.0), ("eccentricity", 0.0, 1.0),
                            ("inclination_deg", 0.0, 180.0), ("raan_deg", 0.0, 360.0),
                            ("arg_perigee_deg", 0.0, 360.0), ("mean_anomaly_deg", 0.0, 360.0)):
        value = getattr(elements, name)
        if not isinstance(value, float) or not math.isfinite(value):
            raise ValueError(f"{name} must be a number")
        # A mean motion above zero and up to 20 a day (an orbit of 72 min,
        # lower than any satellite lasts); an eccentricity under 1, an orbit;
        # an inclination from 0° to 180°; the other angles, any (OMM writes
        # them from 0 to 360, a few files at 360 itself).
        if name == "mean_motion" and not low < value <= high:
            raise ValueError(f"the mean motion must lie above 0 and up to {high:g} revolutions a day")
        if name == "eccentricity" and not low <= value < high:
            raise ValueError("the eccentricity must lie from 0 to under 1")
        if name not in ("mean_motion", "eccentricity") and not low <= value <= high:
            raise ValueError(f"{name} must lie from {low:g} to {high:g} degrees")
    for name in ("bstar", "mean_motion_dot", "mean_motion_ddot"):
        value = getattr(elements, name)
        if not isinstance(value, float) or not math.isfinite(value):
            raise ValueError(f"{name} must be a number")


def _from_json(text: str) -> tuple[list[Elements], int]:
    try:
        records = json.loads(text)
    except (ValueError, RecursionError):
        raise ValueError("the file is not valid JSON") from None
    # The text starts with [ or {: an array, or one object.
    return _gathered(records if isinstance(records, list) else [records])


def _from_xml(text: str) -> tuple[list[Elements], int]:
    # No document type, hence no entity, ever expanded or fetched.
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise ValueError("the file's XML declares a document type, which Radiolack does not read")
    # Read as a stream, each omm's fields taken once it ends and every element
    # let go once read, so that neither the time nor the memory grows faster
    # than the file, however its elements nest.
    parser = ElementTree.XMLPullParser(events=("start", "end"))
    found: list[Elements] = []
    invalid = 0
    depth = 0
    omm_depth = 0       # the depth of the omm being read, 0 outside any
    try:
        for start in range(0, len(text), _XML_CHUNK):
            parser.feed(text[start:start + _XML_CHUNK])
            for event, node in parser.read_events():
                if event == "start":
                    depth += 1
                    if depth > MAX_XML_DEPTH:
                        raise ValueError(f"the file's XML nests deeper than {MAX_XML_DEPTH} elements")
                    if _local(node.tag) == "omm":
                        if omm_depth:
                            raise ValueError("the file's XML holds an OMM within another")
                        omm_depth = depth
                    continue
                if depth == omm_depth:
                    record = {_local(each.tag): (each.text or "").strip() for each in node.iter()}
                    try:
                        found.append(from_omm(record))
                    except ValueError:
                        invalid += 1
                    omm_depth = 0
                if not omm_depth:
                    node.clear()        # read, or outside any omm
                depth -= 1
        parser.close()
    except ElementTree.ParseError:
        raise ValueError("the file is not valid XML") from None
    if not found and not invalid:
        raise ValueError("the file's XML holds no OMM")
    return found, invalid


def _gathered(records: Sequence[object]) -> tuple[list[Elements], int]:
    found: list[Elements] = []
    invalid = 0
    for record in records:
        try:
            if not isinstance(record, dict):
                raise ValueError("not an object")
            found.append(from_omm(record))
        except ValueError:
            invalid += 1
    return found, invalid


def _from_tle(text: str) -> tuple[list[Elements], int]:
    found: list[Elements] = []
    invalid = 0
    lines = [line.rstrip() for line in text.splitlines()]
    index = 0
    while index < len(lines):       # a name line, or any other, is passed over
        line = lines[index]
        if line.startswith("1 ") and index + 1 < len(lines) and lines[index + 1].startswith("2 "):
            try:
                found.append(from_tle(line, lines[index + 1]))
            except ValueError:
                invalid += 1
            index += 2
            continue
        if line.startswith(("1 ", "2 ")):
            invalid += 1
        index += 1
    return found, invalid


def _checksum(line: str) -> int:
    return sum(int(char) if char.isdigit() else 1 if char == "-" else 0 for char in line[:68]) % 10


def _tle_number(field: str) -> int:
    field = field.strip()
    if len(field) == 5 and field[0] in _ALPHA5 and field[1:].isdigit():
        return (10 + _ALPHA5.index(field[0])) * 10_000 + int(field[1:])
    if not field.isdigit():
        raise ValueError("the catalogue number is not valid")
    return int(field)


def _tle_float(field: str, what: str) -> float:
    try:
        return float(field.replace(" ", "") or "0")
    except ValueError:
        raise ValueError(f"the {what} is not valid") from None


def _tle_exponent(field: str, what: str) -> float:
    """A field written with an implied decimal point and an exponent:
    ``-11606-4`` stands for -0.11606e-4."""
    text = field.strip()
    if not text:
        return 0.0
    sign = -1.0 if text[0] == "-" else 1.0
    text = text.lstrip("+-")
    try:
        mantissa, exponent = (text[:-2], text[-2:]) if len(text) > 2 and text[-2] in "+-" else (text, "0")
        return sign * float("0." + mantissa) * 10.0 ** int(exponent)
    except ValueError:
        raise ValueError(f"the {what} is not valid") from None


def _omm_epoch(value: object) -> datetime.datetime:
    """OMM's epoch, ``2026-12-08T11:56:35.123456`` or its day-of-year form
    ``2026-342T11:56:35.123456``, in UTC whether or not it ends with Z."""
    if not isinstance(value, str):
        raise ValueError("the epoch is not text")
    text = value.strip().removesuffix("Z")
    date, _, time = text.partition("T")
    try:
        if date.count("-") == 1:        # year and day of the year
            year, day = date.split("-")
            day_start = datetime.datetime(int(year), 1, 1) + datetime.timedelta(days=int(day) - 1)
            date = day_start.strftime("%Y-%m-%d")
        clock, _, fraction = (time or "00:00:00").partition(".")
        moment = datetime.datetime.strptime(f"{date}T{clock}", "%Y-%m-%dT%H:%M:%S")
        if fraction:
            if not fraction.isdigit():
                raise ValueError
            moment += datetime.timedelta(microseconds=round(float("0." + fraction) * 1e6))
    except (ValueError, OverflowError):
        raise ValueError(f"the epoch is not a time: {text[:40]}") from None
    return moment.replace(tzinfo=datetime.timezone.utc)


def _number(value: object, key: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{key} is not a number")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            pass
    raise ValueError(f"{key} is not a number")


def _whole(value: object, key: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{key} is not a whole number")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    raise ValueError(f"{key} is not a whole number")


def _local(tag: object) -> str:
    return tag.rpartition("}")[2] if isinstance(tag, str) else ""

