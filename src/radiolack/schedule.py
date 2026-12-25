"""The engine's scheduler (docs/design/plugins.md, Scheduling, and
Meteor-M's pull request 7a): the satellites received automatically, their
passes, and the receiver that each pass takes from its rise to its set.

A satellite received automatically (``Auto``) is ticked on a receiver,
by the key that its settings are saved under, as the radios' list names
the device, with a minimum elevation, ``MIN_ELEVATION_DEG`` by default:
every pass whose highest point reaches it is scheduled. A pass may be
skipped, or scheduled by hand, each kept by its rise, a pass whose rise
lies within ``MATCH_S`` of it being that pass, and forgotten ``KEPT_S``
after it, once it has set. A satellite that sends LRPT is an imaging one,
whose pass is Meteor-M's, on its LRPT downlink chosen, the first that
Meteor-M takes without it; for any other, its downlink, the default one by
Follow's order without it (``sky.default_downlink``), and whether its
audio is recorded. ``AUTO_MAX`` satellites at most, saved with the
settings (``stored``, ``restored``).

``plan`` computes the passes of the satellites ticked over
``PLAN_HOURS`` from the sky that the radios share (sky.py), above the
horizon from rise to set, one under way for hours included, in a worker
thread, as SGP4 takes a fraction of a second a satellite. ``settled``
then says of each whether it is scheduled, skipped or left out (below its
minimum), and when it takes its receiver: of two scheduled passes
that overlap on one receiver, the first to rise keeps it, the other
skipped for the overlap, whole, unless scheduled by hand, when it takes
the receiver once the first has set.

``Scheduler`` runs in the engine whether or not an interface is open or
any plugin runs: it plans again when the satellites, their elements, the
antenna's position or the satellites ticked change, every
``PLAN_EVERY_S``, and once the computer's clock goes back; each
``TICK_S`` it gives each pass that rose to the radio that reads its
receiver (``take_pass``), and takes it back at its set, or once skipped,
unticked or moved to another receiver (``end_pass``); a receiver that is
not there skips the pass, which the log says, as it says the passes
skipped for an overlap. A radio whose source tells which receiver it reads
only once open, as for a pass, takes those of the receiver that it may
read (``Radio.may_read``), when alone to, until it tells
(``receiver_learnt``). An RTL-SDR ticked by its serial number that no
radio is known to read is sought once, at each such rise, among those
plugged in (rtldevices.py), none opened: alone there, the radio that opens
the first receiver by its index reads it; with others, nothing tells
which one that index is, and the pass is skipped. What became of each pass on its receiver
(``Outcome``) stays known until it has set: it is given once, one skipped
at its rise stays so unless a client schedules it, and a receiver that did
not take its pass is free for the next one. The clients learn the schedule
(``state``), again when a pass enters or leaves its minute's notice,
``NOTICE_S`` before it takes its receiver; any client ticks, changes,
unticks, skips and schedules (``configure``), remote devices included.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import math
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from .orbits import Pass, PredictionError
from .report import unreported
from .rtldevices import RtlDevice, reads_as_index
from .rtltcp import finite_number
from .satellites import Frequency, Satellite
from .sky import Sky, Tracker, default_downlink, downlinks, followable

log = logging.getLogger(__name__)

AUTO_MAX = 20                   # satellites received automatically, at most
MIN_ELEVATION_DEG = 20.0        # a pass scheduled reaches this by default
MIN_ELEVATION_RANGE = (0.0, 80.0)
RISES_MAX = 50                  # a satellite's passes skipped, and added, kept at most
MATCH_S = 600.0                 # a pass is the one skipped or scheduled by hand whose rise lies this close
KEPT_S = 3600.0                 # and forgotten this long after its rise, once it has set
UP_S = 24 * 3600.0              # the rise of a pass up for over orbits.LOOKBACK_S is searched this far back
PLAN_HOURS = 24.0               # the passes planned ahead
PLAN_EVERY_S = 600.0            # and planned again this often
TICK_S = 1.0                    # the passes taken and given back, at most this late
NOTICE_S = 60.0                 # every interface says so this long before a pass takes its receiver
IMAGING_USE = "lrpt"            # an imaging satellite's downlink, Meteor-M's
METEOR = "meteor"               # the plugin whose journal says an imaging pass skipped
# Why a pass is skipped, as Meteor-M's journal says it.
SKIPPED_WORDS = {"skipped": "skipped from the schedule", "overlap": "another pass holds its receiver",
                 "receiver": "its receiver is not there"}
RECEIVER_MAX = 200              # a receiver's key, at most this long
FIELDS = ("auto", "untick", "pass")
AUTO_FIELDS = ("number", "radio", "min_elevation_deg", "frequency_hz", "record_audio")
PASS_FIELDS = ("number", "rise_s", "on")


def imaging(satellite: Satellite, frequency_hz: int | None = None) -> bool:
    """Whether ``satellite`` sends images, LRPT, whose passes are
    Meteor-M's, on ``frequency_hz`` if given."""
    return any(each.use == IMAGING_USE and frequency_hz in (None, each.frequency_hz) for each in downlinks(satellite))


def downlink_of(satellite: Satellite, frequency_hz: int | None) -> Frequency | None:
    """The downlink that a pass of ``satellite`` follows: ``frequency_hz``'s
    among those that Follow takes, or the default; None without any."""
    found = followable(satellite)
    if not found:
        return None
    if frequency_hz is None:
        return default_downlink(found)
    return next((each for each in found if each.frequency_hz == frequency_hz), None)


@dataclasses.dataclass(frozen=True)
class Auto:
    """A satellite received automatically (module docstring)."""

    number: int
    receiver: str                   # the key that the receiver's settings are saved under
    min_elevation_deg: float = MIN_ELEVATION_DEG
    frequency_hz: int | None = None     # its downlink; None for the default
    record_audio: bool = False
    skipped: tuple[float, ...] = ()     # the rises of its passes skipped
    added: tuple[float, ...] = ()       # and of those scheduled by hand

    def stored(self) -> dict[str, Any]:
        """As the settings keep it."""
        return {"number": self.number, "receiver": self.receiver, "min_elevation_deg": self.min_elevation_deg,
                "frequency_hz": self.frequency_hz, "record_audio": self.record_audio,
                "skipped": list(self.skipped), "added": list(self.added)}

    def forgotten(self, now_s: float, up: Iterable[tuple[int, float]] = ()) -> Auto:
        """Without the passes skipped or scheduled by hand that rose
        ``KEPT_S`` ago, but those among ``up``, by satellite and rise, which
        have not set."""
        keys = list(up)

        def kept(rises: tuple[float, ...]) -> tuple[float, ...]:
            return tuple(rise for rise in rises if rise > now_s - KEPT_S or _among((self.number, rise), keys))

        return dataclasses.replace(self, skipped=kept(self.skipped), added=kept(self.added))


def checked_number(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value < 10 ** 9:
        raise ValueError("a satellite is named by its catalogue number")
    return value


def checked_elevation(value: object) -> float:
    low, high = MIN_ELEVATION_RANGE
    elevation_deg = finite_number(value, "the minimum elevation")
    if not low <= elevation_deg <= high:
        raise ValueError(f"the minimum elevation lies from {low:g}° to {high:g}°")
    return round(elevation_deg, 1)


def checked_rise(value: object) -> float:
    rise_s = finite_number(value, "a pass's rise")
    if rise_s <= 0:
        raise ValueError("a pass is named by its rise, in seconds since 1970")
    return round(rise_s, 3)


def _checked_rises(value: object) -> tuple[float, ...]:
    if not isinstance(value, list) or len(value) > RISES_MAX:
        raise ValueError(f"a satellite's passes skipped or added are a list of {RISES_MAX} rises at most")
    return tuple(checked_rise(each) for each in value)


def restored(saved: object) -> list[Auto]:
    """The satellites received automatically as the settings kept them,
    each entry that does not read left out and logged."""
    entries = saved.get("auto") if isinstance(saved, dict) else None
    if not isinstance(entries, list):
        return []
    autos: list[Auto] = []
    for entry in entries[:AUTO_MAX]:
        try:
            if not isinstance(entry, dict):
                raise ValueError("an entry is an object")
            receiver = entry.get("receiver")
            if not isinstance(receiver, str) or not 0 < len(receiver) <= RECEIVER_MAX:
                raise ValueError("an entry names its receiver")
            frequency_hz = entry.get("frequency_hz")
            if frequency_hz is not None and (isinstance(frequency_hz, bool) or not isinstance(frequency_hz, int)
                                             or frequency_hz <= 0):
                raise ValueError("a downlink is a frequency in Hz")
            record_audio = entry.get("record_audio", False)
            if not isinstance(record_audio, bool):
                raise ValueError("Record the audio is true or false")
            auto = Auto(checked_number(entry.get("number")), receiver,
                        checked_elevation(entry.get("min_elevation_deg", MIN_ELEVATION_DEG)), frequency_hz,
                        record_audio, _checked_rises(entry.get("skipped", [])), _checked_rises(entry.get("added", [])))
        except ValueError as error:
            log.warning("a satellite received automatically was left out of the settings: %s", error)
            continue
        if any(each.number == auto.number for each in autos):
            continue
        autos.append(auto)
    return autos


@dataclasses.dataclass(frozen=True)
class Outcome:
    """What became of a pass that rose, on the receiver that it was planned
    on then: ``why`` it was skipped, as ``Planned.why``, with the radio's
    words when it refused, or None once given to the radio."""

    receiver: str
    why: str | None = None
    refused: str | None = None


@dataclasses.dataclass(frozen=True)
class Planned:
    """A pass of a satellite ticked: its times and directions, what it will
    do and, once ``settled``, whether it is scheduled, skipped and why
    ("skipped" by a client, "overlap" with another on its receiver,
    "receiver", which was not there, or "refused" by its radio, in its
    words), or left out below its minimum ("below")."""

    number: int
    name: str
    receiver: str
    rise_s: float
    set_s: float
    highest_s: float
    highest_deg: float
    rise_azimuth_deg: float
    set_azimuth_deg: float
    imaging: bool
    frequency_hz: int | None        # its downlink; None for the first that Meteor-M takes
    record_audio: bool
    takes_s: float                  # when it takes its receiver: its rise, or the set of the pass that holds it
    state: str = "unscheduled"      # or "scheduled" or "skipped"
    why: str | None = None
    added: bool = False             # by hand alone: below the minimum, or once the pass that overlaps it has set
    refused: str | None = None

    @property
    def key(self) -> tuple[int, float]:
        return (self.number, self.rise_s)

    def taken(self) -> dict[str, Any]:
        """What the radio that takes it needs (``Radio.take_pass``)."""
        return {"number": self.number, "name": self.name, "rise_s": self.rise_s, "set_s": self.set_s,
                "imaging": self.imaging, "frequency_hz": self.frequency_hz, "record_audio": self.record_audio}

    def describe(self, radio: int | None, noticed: bool) -> dict[str, Any]:
        """As the schedule message gives it (docs/design/protocol.md),
        ``noticed`` while its minute's notice runs."""
        return {"number": self.number, "name": self.name, "radio": radio, "rise_s": round(self.rise_s, 1),
                "set_s": round(self.set_s, 1), "takes_s": round(self.takes_s, 1),
                "highest_s": round(self.highest_s, 1), "highest_deg": round(self.highest_deg, 1),
                "rise_azimuth_deg": round(self.rise_azimuth_deg), "set_azimuth_deg": round(self.set_azimuth_deg),
                "imaging": self.imaging, "frequency_hz": self.frequency_hz, "record_audio": self.record_audio,
                "state": self.state, "why": self.why, "added": self.added, "noticed": noticed,
                **({} if self.refused is None else {"refused": self.refused})}


def _near(rise_s: float, rises: Iterable[float]) -> bool:
    return any(abs(rise_s - each) <= MATCH_S for each in rises)


def _same(one: tuple[int, float], other: tuple[int, float]) -> bool:
    """Whether two passes, each by its satellite and rise, are one: its rise
    moves by seconds as new elements come."""
    return one[0] == other[0] and abs(one[1] - other[1]) <= MATCH_S


def _among(key: tuple[int, float], keys: Iterable[tuple[int, float]]) -> bool:
    return any(_same(key, each) for each in keys)


def _held_key(held: Mapping[str, Any]) -> tuple[int, float]:
    """The pass that a radio's summary gives, by its satellite and rise."""
    return (held.get("number") or 0, float(held.get("rise_s") or 0))


def _outcome_of(key: tuple[int, float], receiver: str,
                outcomes: Mapping[tuple[int, float], Outcome]) -> Outcome | None:
    """What became of the pass ``key`` on ``receiver``; None before its rise."""
    return next((one for each, one in outcomes.items() if one.receiver == receiver and _same(each, key)), None)


def plan(autos: Sequence[Auto], sky: Sky, now_s: float, tracker: Tracker,
         hours: float = PLAN_HOURS) -> tuple[list[Planned], dict[int, str]]:
    """The passes of ``autos`` that set after ``now_s`` and rise within
    ``hours``, by rise, not ``settled`` yet, and why a satellite has none
    that it could have, by its number (module docstring)."""
    found: list[Planned] = []
    problems: dict[int, str] = {}
    for auto in autos:
        satellite = sky.satellite(auto.number)
        if satellite is None:
            problems[auto.number] = "it is no longer listed"
            continue
        elements = sky.elements.get(auto.number)
        if sky.observer is None:
            problems[auto.number] = "it needs the antenna's position"
            continue
        if elements is None:
            problems[auto.number] = "it needs its orbital elements"
            continue
        images, frequency_hz = imaging(satellite), auto.frequency_hz
        if images:
            if not imaging(satellite, frequency_hz):
                problems[auto.number] = f"it sends no images on {frequency_hz / 1e6:.3f} MHz"
                continue
        else:
            downlink = downlink_of(satellite, frequency_hz)
            if downlink is None:
                problems[auto.number] = "it has no downlink that Follow takes"
                continue
            frequency_hz = downlink.frequency_hz
        try:
            propagator = tracker.propagator(elements)
            # An hour more: a pass that rises near the end has its set.
            passes: list[Pass] = propagator.passes(sky.observer, now_s, hours + 1, 0.0)
            if passes and passes[0].rise_s is None:
                # Up for longer than the search goes back, on a high orbit: its rise is further back, or never was.
                passes = propagator.passes(sky.observer, now_s - UP_S, hours + 1 + UP_S / 3600, 0.0)
        except (PredictionError, ValueError) as error:
            problems[auto.number] = str(error)
            continue
        for each in passes:
            if each.rise_s is None or each.set_s is None or each.set_s <= now_s or each.rise_s > now_s + hours * 3600:
                continue
            found.append(Planned(auto.number, satellite.name, auto.receiver, each.rise_s, each.set_s, each.highest_s,
                                 each.highest_elevation_deg, each.rise_azimuth_deg or 0.0,
                                 each.set_azimuth_deg or 0.0, images, frequency_hz,
                                 False if images else auto.record_audio, each.rise_s))
    found.sort(key=lambda each: (each.rise_s, each.number))
    return found, problems


def settled(found: Sequence[Planned], autos: Mapping[int, Auto],
            outcomes: Mapping[tuple[int, float], Outcome]) -> list[Planned]:
    """The passes ``found``, by rise, each scheduled, skipped or left out
    as ``autos`` have them now and after what became of those that rose
    (``outcomes``), one at a time on each receiver (module docstring)."""
    wanted: list[tuple[Planned, bool, Outcome | None]] = []
    busy_until: dict[str, float] = {}
    for each in found:
        auto = autos.get(each.number)
        if auto is None:
            continue        # unticked since
        reaches, asked = each.highest_deg >= auto.min_elevation_deg, _near(each.rise_s, auto.added)
        state, why = ("unscheduled", "below") if not reaches and not asked else (
            ("skipped", "skipped") if _near(each.rise_s, auto.skipped) else ("scheduled", None))
        outcome = _outcome_of(each.key, auto.receiver, outcomes)
        if state == "scheduled" and outcome is not None and outcome.why is None:
            # The one that holds the receiver keeps it, whichever rose first.
            busy_until[auto.receiver] = max(each.set_s, busy_until.get(auto.receiver, -math.inf))
        wanted.append((dataclasses.replace(each, receiver=auto.receiver, state=state, why=why,
                                           added=asked and not reaches), asked, outcome))
    resolved: list[Planned] = []
    for each, asked, outcome in wanted:
        busy_s = busy_until.get(each.receiver, -math.inf)
        if each.state != "scheduled" or (outcome is not None and outcome.why is None):
            pass
        elif outcome is not None:
            each = dataclasses.replace(each, state="skipped", why=outcome.why, refused=outcome.refused)
        elif each.rise_s >= busy_s:
            busy_until[each.receiver] = each.set_s
        elif asked and each.set_s > busy_s:
            each = dataclasses.replace(each, takes_s=busy_s, added=True)
            busy_until[each.receiver] = each.set_s
        else:
            each = dataclasses.replace(each, state="skipped", why="overlap")
        resolved.append(each)
    return resolved


class Scheduler:
    """The engine's scheduler (module docstring). ``sky`` gives the sky
    that the radios share, ``radios`` the radios, ``on_change`` tells the
    clients that the schedule changed, and ``on_settings`` saves the
    settings; ``rtl_devices`` lists the RTL-SDR receivers plugged in, None
    where nothing can; ``clock`` gives the time, in seconds since 1970."""

    def __init__(self, saved: object, *, sky: Callable[[], Sky], radios: Callable[[], Sequence[Any]],
                 on_change: Callable[[], None], on_settings: Callable[[], None],
                 rtl_devices: Callable[[], Sequence[RtlDevice] | None] = lambda: None,
                 clock: Callable[[], float] = time.time) -> None:
        self._autos: dict[int, Auto] = {auto.number: auto for auto in restored(saved)}
        self._sky = sky
        self._radios = radios
        self._on_change = on_change
        self._on_settings = on_settings
        self._rtl_devices = rtl_devices
        self._plugged: dict[str, str] = {}      # the key of the radio that reads each receiver found by ``_seek``
        self.clock = clock
        self._tracker = Tracker()       # used by one planning at a time, in its worker thread
        self._found: list[Planned] = []     # as the latest planning gave them
        self.planned: list[Planned] = []    # and settled
        self._problems: dict[int, str] = {}
        self._planned_s = -math.inf     # when the latest planning began
        self._planning: asyncio.Future[None] | None = None
        self._again = False             # plan again once the planning under way ends
        self._generation = 0            # each change of what plans counts one
        self._noticed: frozenset[tuple[int, float]] = frozenset()
        self._outcomes: dict[tuple[int, float], Outcome] = {}       # the passes that rose, by satellite and rise
        self._timer: asyncio.TimerHandle | None = None
        self._closed = False

    # What the settings and the clients learn.

    def stored(self) -> dict[str, Any]:
        return {"auto": [auto.stored() for auto in self._autos.values()]}

    @property
    def ticked(self) -> bool:
        """Whether any satellite is received automatically."""
        return bool(self._autos)

    def _radio_of(self, receiver: str) -> Any:
        """The radio that reads ``receiver``, or else the one that may, if
        it is alone: one whose source does not tell yet which it reads
        (``Radio.may_read``); or else the one that the latest rise found
        to read it (``_seek``)."""
        radios = self._radios()
        for radio in radios:
            if radio.settings_key == receiver:
                return radio
        may_read = [radio for radio in radios if radio.may_read(receiver)]
        if len(may_read) == 1:
            return may_read[0]
        return next((radio for radio in radios if radio.settings_key == self._plugged.get(receiver)), None)

    def _seek(self, receiver: str) -> None:
        """At the rise of a pass whose ``receiver`` no radio is known to
        read: an RTL-SDR ticked by its serial number, the one receiver
        plugged in, is what the radio that opens the first by its index
        reads. The list is read from sysfs, which opens none."""
        kind, _, serial = receiver.partition(" ")
        if kind != "rtl_sdr":
            return
        listed = self._rtl_devices() or ()
        if len(listed) != 1 or listed[0].serial != serial:
            return
        for radio in self._radios():
            kind, _, device = radio.settings_key.partition(" ")
            if kind == "rtl_sdr" and reads_as_index(device, 1):
                self._plugged[receiver] = radio.settings_key

    def state(self) -> dict[str, Any]:
        """The schedule message (docs/design/protocol.md)."""
        sky, noticed = self._sky(), self._noticed_now()
        found = {auto.receiver: self._radio_of(auto.receiver) for auto in self._autos.values()}
        radios = {receiver: radio.id for receiver, radio in found.items() if radio is not None}
        autos = []
        for auto in self._autos.values():
            satellite = sky.satellite(auto.number)
            autos.append({"number": auto.number, "name": None if satellite is None else satellite.name,
                          "radio": radios.get(auto.receiver), "min_elevation_deg": auto.min_elevation_deg,
                          "frequency_hz": auto.frequency_hz, "record_audio": auto.record_audio,
                          "imaging": satellite is not None and imaging(satellite),
                          "problem": self._problems.get(auto.number)})
        return {"type": "schedule", "auto": autos, "notice_s": NOTICE_S,
                "passes": [each.describe(radios.get(each.receiver), each.key in noticed) for each in self.planned]}

    # The clients' commands.

    def configure(self, changes: Mapping[str, object], radio: Callable[[object], Any]) -> None:
        """Tick a satellite on a receiver, or change it (``auto``), untick
        it (``untick``), or skip a pass or schedule it (``pass``), one at a
        time; ``radio`` gives the radio by its id, or raises ValueError.
        Raises ValueError, saying why, changing nothing, when refused."""
        if len(changes) != 1 or next(iter(changes)) not in FIELDS:
            raise ValueError("a schedule command ticks a satellite (auto), unticks it (untick) "
                             "or skips or schedules a pass (pass), alone")
        [(name, value)] = changes.items()
        if name == "untick":
            number = checked_number(value)
            if number not in self._autos:
                raise ValueError(f"satellite {number} is not received automatically")
            del self._autos[number]
            self._forget(lambda key: key[0] == number)      # ticked again, its pass under way is taken again
        elif name == "auto":
            self._autos = self._ticked(value, radio)
        else:
            self._change_pass(self._pass_number(value), value)
        self._settle()
        self._on_settings()
        self._on_change()       # at once, but for the passes of a satellite just ticked, once planned
        self.changed()

    def _ticked(self, value: object, radio: Callable[[object], Any]) -> dict[int, Auto]:
        if not isinstance(value, dict):
            raise ValueError("auto is an object: the satellite, its receiver and its settings")
        for key in value:
            if key not in AUTO_FIELDS:
                raise ValueError(f"unknown auto field: {str(key)[:40]}")
        number = checked_number(value.get("number"))
        satellite = self._sky().satellite(number)
        if satellite is None:
            raise ValueError(f"satellite {number} is not listed")
        current = self._autos.get(number)
        if "radio" in value:
            receiver = radio(value["radio"]).settings_key
        elif current is not None:
            receiver = current.receiver
        else:
            raise ValueError(f"{satellite.name} is received automatically on a receiver: name it")
        min_elevation_deg = (checked_elevation(value["min_elevation_deg"]) if "min_elevation_deg" in value
                             else MIN_ELEVATION_DEG if current is None else current.min_elevation_deg)
        images = imaging(satellite)
        frequency_hz = value.get("frequency_hz", None if current is None else current.frequency_hz)
        record_audio = value.get("record_audio", False if current is None else current.record_audio)
        if not isinstance(record_audio, bool):
            raise ValueError("Record the audio is true or false")
        if frequency_hz is not None and (isinstance(frequency_hz, bool) or not isinstance(frequency_hz, int)):
            raise ValueError("a downlink is a frequency in Hz")
        if images:
            if value.get("record_audio") is True:
                raise ValueError(f"{satellite.name} sends images: Meteor-M takes its passes, without audio")
            if not imaging(satellite, frequency_hz):
                raise ValueError(f"{satellite.name} sends no images on that frequency")
            record_audio = False
        elif downlink_of(satellite, frequency_hz) is None:
            raise ValueError(f"{satellite.name} has no downlink that Follow takes"
                             + (" on that frequency" if frequency_hz is not None and followable(satellite) else ""))
        if current is None and len(self._autos) >= AUTO_MAX:
            raise ValueError(f"{AUTO_MAX} satellites at most are received automatically")
        auto = Auto(number, receiver, min_elevation_deg, frequency_hz, record_audio,
                    () if current is None else current.skipped, () if current is None else current.added)
        return {**self._autos, number: auto}

    def _pass_number(self, value: object) -> int:
        if not isinstance(value, dict) or set(value) != set(PASS_FIELDS):
            raise ValueError("pass names a satellite's pass by its number and rise, and whether it is scheduled (on)")
        number = checked_number(value["number"])
        if number not in self._autos:
            raise ValueError(f"satellite {number} is not received automatically")
        return number

    def _change_pass(self, number: int, value: Any) -> None:
        """Skip a pass of ``number``, or schedule it whatever leaves it out,
        given again unless a radio holds it; raises ValueError, changing
        nothing."""
        auto = self._autos[number]
        rise_s, on = checked_rise(value["rise_s"]), value["on"]
        if not isinstance(on, bool):
            raise ValueError("a pass is scheduled or not: on is true or false")
        found = next((each for each in self.planned if _same(each.key, (number, rise_s))), None)
        if found is None:
            raise ValueError(f"no pass of {self._name(number)} rises then")
        if found.set_s <= self.clock():
            raise ValueError("that pass has set")
        skipped = tuple(rise for rise in auto.skipped if abs(rise - found.rise_s) > MATCH_S)
        added = tuple(rise for rise in auto.added if abs(rise - found.rise_s) > MATCH_S)
        if on:
            added += (found.rise_s,)
        else:
            skipped += (found.rise_s,)
        if len(skipped) > RISES_MAX or len(added) > RISES_MAX:
            raise ValueError(f"{RISES_MAX} passes at most are skipped, or scheduled by hand, for a satellite")
        autos = {**self._autos, number: dataclasses.replace(auto, skipped=skipped, added=added)}
        outcomes = self._outcomes
        if on:
            holds = any(_same(found.key, _held_key(held)) for _, held in self._held())
            outcomes = {key: one for key, one in outcomes.items()
                        if not _same(key, found.key) or (holds and one.why is None)}
        if on and not any(each.state == "scheduled" and _same(each.key, found.key)
                          for each in settled(self._found, autos, outcomes)):
            raise ValueError("another pass holds its receiver until after its set")
        self._autos, self._outcomes = autos, outcomes

    def _held(self) -> list[tuple[Any, dict[str, Any]]]:
        """The radios that hold a satellite's pass, each with it, as its
        summary gives it."""
        held = [(radio, radio.summary().get("pass")) for radio in self._radios()]
        return [(radio, each) for radio, each in held if isinstance(each, dict)]

    def _name(self, number: int) -> str:
        satellite = self._sky().satellite(number)
        return f"satellite {number}" if satellite is None else satellite.name

    # Planning, and the passes taken and given back.

    def start(self) -> None:
        """Start planning and ticking, on the running event loop."""
        if self._timer is None and not self._closed:
            self.changed()
            self._timer = asyncio.get_running_loop().call_later(TICK_S, self._tick)

    def changed(self) -> None:
        """What plans changed, the satellites ticked or the sky: plan again."""
        self._generation += 1
        self._replan()

    def _replan(self) -> None:
        if self._closed:
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return      # while the engine is made: planned once it runs
        if self._planning is not None:
            self._again = True
            return
        self._again = False
        self._planned_s = self.clock()
        autos, sky, generation = list(self._autos.values()), self._sky(), self._generation
        self._planning = asyncio.ensure_future(asyncio.to_thread(plan, autos, sky, self._planned_s, self._tracker))
        self._planning.add_done_callback(lambda done: self._planned(done, generation))

    def _planned(self, done: asyncio.Future[tuple[list[Planned], dict[int, str]]], generation: int) -> None:
        self._planning = None
        if self._closed or done.cancelled():
            return
        error = done.exception()
        if error is not None:
            log.error("the satellites' passes could not be planned: %s", error, exc_info=error)
        elif generation == self._generation:
            self._found, problems = done.result()
            # What became of a pass stays known while it is up, its rise moving; then forgotten.
            up, recent = [each.key for each in self._found], self._planned_s - KEPT_S
            self._forget(lambda key: key[1] <= recent and not _among(key, up))
            changed = self._settle()
            if problems != self._problems:
                self._problems, changed = problems, True
            noticed = self._noticed_now()
            if changed or noticed != self._noticed:
                self._noticed = noticed
                self._on_change()
        if self._again or generation != self._generation:
            self._replan()

    def _settle(self) -> bool:
        """Settle the passes found (``settled``), the log saying which are
        newly skipped for an overlap: whether that changed any."""
        planned = settled(self._found, self._autos, self._outcomes)
        overlapping = [each.key for each in self.planned if each.why == "overlap"]
        for each in planned:
            if each.why == "overlap" and not _among(each.key, overlapping):
                log.info("%s's pass at %s is skipped: another pass holds its receiver", each.name, _utc(each.rise_s))
        # Left out of the schedule while up, then scheduled again, a pass is given again.
        left_out = [each.key for each in planned if each.state == "unscheduled"]
        self._forget(lambda key: _among(key, left_out))
        changed = planned != self.planned
        self.planned = planned
        return changed

    def _forget(self, gone: Callable[[tuple[int, float]], bool]) -> None:
        """Forget what became of the passes that ``gone`` names, by their
        satellite and rise."""
        self._outcomes = {key: one for key, one in self._outcomes.items() if not gone(key)}

    def _outcome(self, each: Planned) -> Outcome | None:
        return _outcome_of(each.key, each.receiver, self._outcomes)

    async def planned_now(self) -> None:
        """Wait until the planning under way, and the one it asked for, end:
        for the tests."""
        while self._planning is not None:
            await asyncio.wait({self._planning})
            await asyncio.sleep(0)

    def _noticed_now(self) -> frozenset[tuple[int, float]]:
        """The passes whose minute's notice runs."""
        now_s = self.clock()
        return frozenset(each.key for each in self.planned if each.state == "scheduled"
                         and now_s < each.takes_s <= now_s + NOTICE_S and self._outcome(each) is None)

    def _tick(self) -> None:
        self._timer = None
        if self._closed:
            return
        self._timer = asyncio.get_running_loop().call_later(TICK_S, self._tick)
        try:
            self.tick()
        except Exception:
            with unreported():
                log.exception("the scheduler's tick failed")

    @unreported()
    def tick(self) -> None:
        """Give each pass that rose to its radio, take back those that set,
        were skipped, moved to another receiver or whose satellite was
        unticked, and tell the clients when the minute's notice begins or
        ends; plan again when due, or once the computer's clock went back.
        What it logs stays out of the problem reports."""
        now_s = self.clock()
        if not 0 <= now_s - self._planned_s < PLAN_EVERY_S:
            up = [each.key for each in self._found]
            forgotten = {number: auto.forgotten(now_s, up) for number, auto in self._autos.items()}
            if forgotten != self._autos:
                self._autos = forgotten
                self._on_settings()
            self.changed()
        # A pass that rises later than its notice was given, or skipped, by a clock then ahead.
        self._forget(lambda key: key[1] > now_s + NOTICE_S)
        for radio, held in self._held():
            if held.get("by_hand") or self._keeps(radio, held, now_s):
                continue        # Meteor-M reserved by a client holds its pass until the set
            self._take_back(radio)
        risen = [each for each in self.planned if each.state == "scheduled" and each.takes_s <= now_s < each.set_s
                 and self._outcome(each) is None]
        for each in risen:
            self._give(each)
        if risen:
            self._settle()      # a receiver that did not take its pass is free for the next
        for each in self.planned:
            if each.state == "skipped" and each.rise_s <= now_s < each.set_s:
                outcome = self._outcome(each)
                if outcome is None or outcome.why != each.why:
                    self._skip(each, str(each.why))
        noticed = self._noticed_now()
        if risen or noticed != self._noticed:
            self._noticed = noticed
            self._on_change()

    def _keeps(self, radio: Any, held: Mapping[str, Any], now_s: float) -> bool:
        """Whether ``radio`` keeps the pass that it holds: up still, by a
        clock that may have gone back since, scheduled still, and on the
        receiver that this radio reads."""
        key = _held_key(held)
        each = next((each for each in self.planned if each.state == "scheduled" and _same(each.key, key)), None)
        if each is None or not key[1] - NOTICE_S <= now_s < each.set_s:
            return False
        reader = self._radio_of(each.receiver)
        return reader is None or reader is radio

    def _take_back(self, radio: Any) -> None:
        try:
            radio.end_pass()
        except ValueError:
            pass        # a radio being removed gives its pass back as it closes

    def _give(self, each: Planned) -> None:
        """Give ``each`` to the radio that reads its receiver, or skip it."""
        self._plugged.pop(each.receiver, None)      # another may be plugged in since
        if self._radio_of(each.receiver) is None:
            self._seek(each.receiver)
        radio = self._radio_of(each.receiver)
        if radio is None:
            self._skip(each, "receiver")
            return
        self._became(each, Outcome(each.receiver))      # once, whatever goes wrong
        try:
            radio.take_pass(each.taken())
        except ValueError as error:
            self._skip(each, "refused", str(error)[:200])

    def refused(self, radio: Any, given: Mapping[str, Any], why: str) -> None:
        """``radio`` did not take the pass that it was given a moment
        before, in a process of its own (radioproxy.py), or did not take it
        again once it knew its receiver: it is skipped, as one refused at
        once, unless the schedule took it back meanwhile."""
        key = (given["number"], given["rise_s"])
        each = next((each for each in self.planned if each.state == "scheduled" and _same(each.key, key)), None)
        outcome = None if each is None else self._outcome(each)
        if each is None or outcome is None or self._radio_of(each.receiver) is not radio:
            return
        self._skip(each, "refused", why[:200])
        self._settle()      # its receiver is free for the next
        self._on_change()

    def receiver_learnt(self, radio: Any, former: str) -> None:
        """``radio`` learnt which receiver it reads, which ``former``, its
        key until then, did not name: the satellites ticked under that key
        are received on that receiver from now on. A pass that it took for
        another receiver, as the one radio that might read it, is taken
        back, then given to the radio that does or skipped."""
        receiver = radio.settings_key
        autos = {number: dataclasses.replace(auto, receiver=receiver) if auto.receiver == former else auto
                 for number, auto in self._autos.items()}
        moved, self._autos = autos != self._autos, autos
        self._outcomes = {key: dataclasses.replace(one, receiver=receiver) if one.receiver == former else one
                          for key, one in self._outcomes.items()}
        for each, held in self._held():
            pass_key = _held_key(held)
            if (each is radio and not held.get("by_hand")
                    and _outcome_of(pass_key, receiver, self._outcomes) is None):
                self._forget(lambda key: _same(key, pass_key))
                self._take_back(radio)
        self._settle()
        if moved:
            self._on_settings()
        self._on_change()

    def _became(self, each: Planned, outcome: Outcome) -> None:
        """Keep what became of ``each``, in place of what was known of it."""
        self._forget(lambda key: _same(key, each.key))
        self._outcomes[each.key] = outcome

    @unreported()
    def _skip(self, each: Planned, why: str, refused: str | None = None) -> None:
        """Keep why ``each`` is skipped at its rise. The log says it of a
        receiver that did not take it, and Meteor-M's journal of an imaging
        satellite's pass, on the radio that reads its receiver, or on every
        radio where Meteor-M runs without it."""
        self._became(each, Outcome(each.receiver, why, refused))
        words = refused or SKIPPED_WORDS[why]
        if why in ("receiver", "refused"):
            log.warning("%s's pass at %s is skipped: %s", each.name, _utc(each.rise_s), words)
        if not each.imaging:
            return
        radio = self._radio_of(each.receiver)
        radios = [radio] if radio is not None else [one for one in self._radios()
                                                   if METEOR in (one.summary().get("plugins") or ())]
        for one in radios:
            try:
                one.pass_skipped({"number": each.number, "name": each.name, "rise_s": each.rise_s, "why": words})
            except ValueError:
                pass        # a radio being removed

    def close(self) -> None:
        """Stop for good; the radios give their passes back as they close."""
        self._closed = True
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if self._planning is not None:
            self._planning.cancel()
            self._planning = None


def _utc(time_s: float) -> str:
    return time.strftime("%H:%M UTC", time.gmtime(time_s))
