"""The engine's scheduler (docs/design/plugins.md, Scheduling, and
Meteor-M's pull request 7a): the satellites received automatically, their
passes, and the receiver that each pass takes from its rise to its set.

A satellite received automatically (``Auto``) is ticked on a receiver,
by the key that its settings are saved under, as the radios' list names
the device, with a minimum elevation, ``MIN_ELEVATION_DEG`` by default:
every pass whose highest point reaches it is scheduled. A pass may be
skipped, or one below the minimum scheduled by hand, each kept by its
rise, a pass whose rise lies within ``MATCH_S`` of it being that pass,
and forgotten ``KEPT_S`` after it. A satellite that sends LRPT is an
imaging one, whose pass is Meteor-M's; for any other, its downlink, the
default one by Follow's order without it (``sky.default_downlink``), and
whether its audio is recorded. ``AUTO_MAX`` satellites at most, saved
with the settings (``stored``, ``restored``).

``plan`` computes the passes of the satellites ticked over
``PLAN_HOURS`` from the sky that the radios share (sky.py), above the
horizon from rise to set, each scheduled, skipped or left out (below its
minimum); of two scheduled passes that overlap on one receiver, the
first to rise keeps it, the other skipped for the overlap. It runs in a
worker thread, as SGP4 takes a fraction of a second a satellite.

``Scheduler`` runs in the engine whether or not an interface is open or
any plugin runs: it plans again when the satellites, their elements, the
antenna's position or the satellites ticked change, and every
``PLAN_EVERY_S``; each ``TICK_S`` it gives each pass that rose to the
radio that reads its receiver (``take_pass``), and takes it back at its
set, or once skipped or unticked (``end_pass``); a receiver that is not
there skips the pass, which the log says, as it says the passes skipped
for an overlap. The clients learn the schedule (``state``), again when a
pass enters or leaves its minute's notice, ``NOTICE_S`` before its rise;
any client ticks, changes, unticks, skips and schedules (``configure``),
remote devices included.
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
from .satellites import Frequency, Satellite
from .sky import Sky, Tracker, default_downlink, downlinks, followable

log = logging.getLogger(__name__)

AUTO_MAX = 20                   # satellites received automatically, at most
MIN_ELEVATION_DEG = 20.0        # a pass scheduled reaches this by default
MIN_ELEVATION_RANGE = (0.0, 80.0)
RISES_MAX = 50                  # a satellite's passes skipped, and added, kept at most
MATCH_S = 600.0                 # a pass is the one skipped or added whose rise lies this close
KEPT_S = 3600.0                 # a pass skipped or added is forgotten this long after its rise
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


def imaging(satellite: Satellite) -> bool:
    """Whether ``satellite`` sends images, LRPT, whose passes are Meteor-M's."""
    return any(each.use == IMAGING_USE for each in downlinks(satellite))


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
    frequency_hz: int | None = None     # its downlink, a satellite without images; None for the default
    record_audio: bool = False
    skipped: tuple[float, ...] = ()     # the rises of its passes skipped
    added: tuple[float, ...] = ()       # and of those below the minimum scheduled by hand

    def stored(self) -> dict[str, Any]:
        """As the settings keep it."""
        return {"number": self.number, "receiver": self.receiver, "min_elevation_deg": self.min_elevation_deg,
                "frequency_hz": self.frequency_hz, "record_audio": self.record_audio,
                "skipped": list(self.skipped), "added": list(self.added)}

    def forgotten(self, now_s: float) -> Auto:
        """Without the passes skipped or added that rose ``KEPT_S`` ago."""
        return dataclasses.replace(self, skipped=tuple(rise for rise in self.skipped if rise > now_s - KEPT_S),
                                   added=tuple(rise for rise in self.added if rise > now_s - KEPT_S))


def checked_number(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value < 10 ** 9:
        raise ValueError("a satellite is named by its catalogue number")
    return value


def checked_elevation(value: object) -> float:
    low, high = MIN_ELEVATION_RANGE
    if (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
            or not low <= value <= high):
        raise ValueError(f"the minimum elevation lies from {low:g}° to {high:g}°")
    return float(round(value, 1))


def checked_rise(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError("a pass is named by its rise, in seconds since 1970")
    return float(round(value, 3))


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
class Planned:
    """A pass of a satellite ticked: its times and directions, whether it
    is scheduled, skipped and why ("skipped" by a client, "overlap" with
    another on its receiver), or left out below its minimum ("below"), and
    what it will do."""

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
    frequency_hz: int | None        # the downlink that Follow takes, a satellite without images
    record_audio: bool
    state: str                      # "scheduled", "skipped" or "unscheduled"
    why: str | None = None
    added: bool = False

    @property
    def key(self) -> tuple[int, float]:
        return (self.number, self.rise_s)

    def taken(self) -> dict[str, Any]:
        """What the radio that takes it needs (``Radio.take_pass``)."""
        return {"number": self.number, "name": self.name, "rise_s": self.rise_s, "set_s": self.set_s,
                "imaging": self.imaging, "frequency_hz": self.frequency_hz, "record_audio": self.record_audio}

    def describe(self, radio: int | None, now_s: float) -> dict[str, Any]:
        """As the schedule message gives it (docs/design/protocol.md)."""
        return {"number": self.number, "name": self.name, "radio": radio, "rise_s": round(self.rise_s, 1),
                "set_s": round(self.set_s, 1), "highest_s": round(self.highest_s, 1),
                "highest_deg": round(self.highest_deg, 1), "rise_azimuth_deg": round(self.rise_azimuth_deg),
                "set_azimuth_deg": round(self.set_azimuth_deg), "imaging": self.imaging,
                "frequency_hz": self.frequency_hz, "record_audio": self.record_audio, "state": self.state,
                "why": self.why, "added": self.added,
                "noticed": self.state == "scheduled" and now_s < self.rise_s <= now_s + NOTICE_S}


def _near(rise_s: float, rises: Iterable[float]) -> bool:
    return any(abs(rise_s - each) <= MATCH_S for each in rises)


def _among(key: tuple[int, float], keys: Iterable[tuple[int, float]]) -> bool:
    """Whether a pass, by its satellite and rise, is one of ``keys``: its
    rise moves by seconds as new elements come."""
    number, rise_s = key
    return any(each[0] == number and abs(each[1] - rise_s) <= MATCH_S for each in keys)


def plan(autos: Sequence[Auto], sky: Sky, now_s: float, tracker: Tracker,
         hours: float = PLAN_HOURS) -> tuple[list[Planned], dict[int, str]]:
    """The passes of ``autos`` that set after ``now_s`` and rise within
    ``hours`` (module docstring), by rise, and why a satellite has none
    that it could have, by its number."""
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
        images = imaging(satellite)
        downlink = None if images else downlink_of(satellite, auto.frequency_hz)
        if not images and downlink is None:
            problems[auto.number] = "it has no downlink that Follow takes"
            continue
        try:
            # An hour more: a pass that rises near the end has its set.
            passes: list[Pass] = tracker.propagator(elements).passes(sky.observer, now_s, hours + 1, 0.0)
        except (PredictionError, ValueError) as error:
            problems[auto.number] = str(error)
            continue
        for each in passes:
            if each.rise_s is None or each.set_s is None or each.set_s <= now_s or each.rise_s > now_s + hours * 3600:
                continue
            reaches = each.highest_elevation_deg >= auto.min_elevation_deg
            added = not reaches and _near(each.rise_s, auto.added)
            if (reaches or added) and _near(each.rise_s, auto.skipped):
                state, why = "skipped", "skipped"
            elif reaches or added:
                state, why = "scheduled", None
            else:
                state, why = "unscheduled", "below"
            found.append(Planned(auto.number, satellite.name, auto.receiver, each.rise_s, each.set_s, each.highest_s,
                                 each.highest_elevation_deg, each.rise_azimuth_deg or 0.0,
                                 each.set_azimuth_deg or 0.0, images,
                                 None if downlink is None else downlink.frequency_hz,
                                 False if images else auto.record_audio, state, why, added))
    found.sort(key=lambda each: (each.rise_s, each.number))
    # One receiver, one pass at a time: the first to rise keeps it.
    busy_until: dict[str, float] = {}
    resolved: list[Planned] = []
    for each in found:
        if each.state == "scheduled":
            if each.rise_s < busy_until.get(each.receiver, -math.inf):
                each = dataclasses.replace(each, state="skipped", why="overlap")
            else:
                busy_until[each.receiver] = each.set_s
        resolved.append(each)
    return resolved, problems


class Scheduler:
    """The engine's scheduler (module docstring). ``sky`` gives the sky
    that the radios share, ``radios`` the radios, ``on_change`` tells the
    clients that the schedule changed, and ``on_settings`` saves the
    settings; ``clock`` gives the time, in seconds since 1970."""

    def __init__(self, saved: object, *, sky: Callable[[], Sky], radios: Callable[[], Sequence[Any]],
                 on_change: Callable[[], None], on_settings: Callable[[], None],
                 clock: Callable[[], float] = time.time) -> None:
        self._autos: dict[int, Auto] = {auto.number: auto for auto in restored(saved)}
        self._sky = sky
        self._radios = radios
        self._on_change = on_change
        self._on_settings = on_settings
        self.clock = clock
        self._tracker = Tracker()       # used by one planning at a time, in its worker thread
        self.planned: list[Planned] = []
        self._problems: dict[int, str] = {}
        self._planned_s = -math.inf     # when the latest planning began
        self._planning: asyncio.Future[None] | None = None
        self._again = False             # plan again once the planning under way ends
        self._generation = 0            # each change of what plans counts one
        self._noticed: frozenset[tuple[int, float]] = frozenset()
        self._tried: set[tuple[int, float]] = set()     # the passes given to a radio, or skipped at their rise
        self._missing: set[tuple[int, float]] = set()   # those whose receiver was not there
        self._refused: dict[tuple[int, float], str] = {}    # those that their radio refused, and why
        self._said: set[tuple[int, float]] = set()      # the imaging passes skipped that Meteor-M's journal told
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
        return next((radio for radio in self._radios() if radio.source.settings_key == receiver), None)

    def state(self) -> dict[str, Any]:
        """The schedule message (docs/design/protocol.md)."""
        now_s = self.clock()
        sky = self._sky()
        radios = {radio.source.settings_key: radio.id for radio in self._radios()}
        autos = []
        for auto in self._autos.values():
            satellite = sky.satellite(auto.number)
            autos.append({"number": auto.number, "name": None if satellite is None else satellite.name,
                          "radio": radios.get(auto.receiver), "min_elevation_deg": auto.min_elevation_deg,
                          "frequency_hz": auto.frequency_hz, "record_audio": auto.record_audio,
                          "imaging": satellite is not None and imaging(satellite),
                          "problem": self._problems.get(auto.number)})
        passes = []
        for each in self.planned:
            described = each.describe(radios.get(each.receiver), now_s)
            refused = next((why for key, why in self._refused.items() if _among(key, [each.key])), None)
            if _among(each.key, self._missing):
                described.update(state="skipped", why="receiver")
            elif refused is not None:
                described.update(state="skipped", why="refused", refused=refused)
            passes.append(described)
        return {"type": "schedule", "auto": autos, "passes": passes, "notice_s": NOTICE_S}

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
        now_s = self.clock()
        if name == "untick":
            number = checked_number(value)
            if number not in self._autos:
                raise ValueError(f"satellite {number} is not received automatically")
            del self._autos[number]
        elif name == "auto":
            self._autos = self._ticked(value, radio)
        else:
            number = self._pass_number(value)
            self._autos[number] = self._pass_changed(value, now_s)
        self._on_settings()
        self._on_change()       # the satellites ticked at once, their passes once planned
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
            receiver = radio(value["radio"]).source.settings_key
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
        if images:
            if value.get("frequency_hz") is not None or value.get("record_audio") is True:
                raise ValueError(f"{satellite.name} sends images: Meteor-M takes its passes, "
                                 "without a downlink to follow nor audio")
            frequency_hz, record_audio = None, False
        else:
            if frequency_hz is not None and (isinstance(frequency_hz, bool) or not isinstance(frequency_hz, int)):
                raise ValueError("a downlink is a frequency in Hz")
            if downlink_of(satellite, frequency_hz) is None:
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

    def _pass_changed(self, value: Any, now_s: float) -> Auto:
        auto = self._autos[value["number"]]
        rise_s, on = checked_rise(value["rise_s"]), value["on"]
        if not isinstance(on, bool):
            raise ValueError("a pass is scheduled or not: on is true or false")
        found = next((each for each in self.planned if each.number == auto.number
                      and abs(each.rise_s - rise_s) <= MATCH_S), None)
        if found is None:
            raise ValueError(f"no pass of {self._name(auto.number)} rises then")
        if found.set_s <= now_s:
            raise ValueError("that pass has set")
        skipped = tuple(rise for rise in auto.skipped if abs(rise - found.rise_s) > MATCH_S)
        added = tuple(rise for rise in auto.added if abs(rise - found.rise_s) > MATCH_S)
        if not on:
            skipped += (found.rise_s,)
        elif found.state == "unscheduled" or found.added:
            added += (found.rise_s,)
        if len(skipped) > RISES_MAX or len(added) > RISES_MAX:
            raise ValueError(f"{RISES_MAX} passes at most are skipped, or scheduled by hand, for a satellite")
        if on:
            # Scheduled again: its receiver tried anew, should it have refused it or been missing.
            self._tried = {key for key in self._tried if not _among(key, [found.key])}
            self._missing = {key for key in self._missing if not _among(key, [found.key])}
            self._refused = {key: why for key, why in self._refused.items() if not _among(key, [found.key])}
        return dataclasses.replace(auto, skipped=skipped, added=added)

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
            planned, problems = done.result()
            for each in planned:
                if each.why == "overlap" and not any(old.why == "overlap" and _among(old.key, [each.key])
                                                     for old in self.planned):
                    log.info("%s's pass at %s is skipped: another pass holds its receiver", each.name,
                             _utc(each.rise_s))
            changed = (planned, problems) != (self.planned, self._problems)
            self.planned, self._problems = planned, problems
            # The passes tried stay tried, as their rise moves; forgotten once long past.
            recent = self._planned_s - KEPT_S
            self._tried = {key for key in self._tried if key[1] > recent}
            self._missing = {key for key in self._missing if key[1] > recent}
            self._refused = {key: why for key, why in self._refused.items() if key[1] > recent}
            self._said = {key for key in self._said if key[1] > recent}
            noticed = self._noticed_now()
            if changed or noticed != self._noticed:
                self._noticed = noticed
                self._on_change()
        if self._again or generation != self._generation:
            self._replan()

    async def planned_now(self) -> None:
        """Wait until the planning under way, and the one it asked for, end:
        for the tests."""
        while self._planning is not None:
            await asyncio.wait({self._planning})
            await asyncio.sleep(0)

    def _noticed_now(self) -> frozenset[tuple[int, float]]:
        now_s = self.clock()
        return frozenset(each.key for each in self.planned
                         if each.state == "scheduled" and now_s < each.rise_s <= now_s + NOTICE_S
                         and not _among(each.key, self._tried))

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
        were skipped or whose satellite was unticked, and tell the clients
        when the minute's notice begins or ends; plan again when due. What
        it logs stays out of the problem reports."""
        now_s = self.clock()
        if now_s - self._planned_s >= PLAN_EVERY_S:
            forgotten = {number: auto.forgotten(now_s) for number, auto in self._autos.items()}
            if forgotten != self._autos:
                self._autos = forgotten
                self._on_settings()
            self.changed()
        scheduled = {each.key: each for each in self.planned if each.state == "scheduled"}
        changed = False
        for radio in self._radios():
            taken = radio.summary().get("pass")
            if not isinstance(taken, dict) or taken.get("by_hand"):
                continue        # Meteor-M reserved by a client holds its pass until the set
            key = (taken.get("number"), float(taken.get("rise_s") or 0))
            if now_s >= float(taken.get("set_s") or 0) or not _among(key, scheduled):
                try:
                    radio.end_pass()
                except ValueError:
                    pass        # a radio being removed gives its pass back as it closes
        for key, each in scheduled.items():
            if _among(key, self._tried) or not each.rise_s <= now_s < each.set_s:
                continue
            self._tried.add(key)
            changed = True
            radio = self._radio_of(each.receiver)
            if radio is None:
                self._missing.add(key)
                log.warning("%s's pass at %s is skipped: its receiver is not there", each.name, _utc(each.rise_s))
                continue
            try:
                radio.take_pass(each.taken())
            except ValueError as error:
                self._refused[key] = str(error)[:200]
                log.warning("%s's pass at %s is skipped: %s", each.name, _utc(each.rise_s), error)
        self._tell_skipped(now_s)
        noticed = self._noticed_now()
        if changed or noticed != self._noticed:
            self._noticed = noticed
            self._on_change()

    def _tell_skipped(self, now_s: float) -> None:
        """At its rise, an imaging satellite's pass skipped, whatever skipped
        it, said once in Meteor-M's journal on the radio that reads its
        receiver, or on every radio where Meteor-M runs without it."""
        for each in self.planned:
            if not each.imaging or not each.rise_s <= now_s < each.set_s or _among(each.key, self._said):
                continue
            refused = next((why for key, why in self._refused.items() if _among(key, [each.key])), None)
            if _among(each.key, self._missing):
                why = SKIPPED_WORDS["receiver"]
            elif refused is not None:
                why = refused
            elif each.state == "skipped" and each.why in SKIPPED_WORDS:
                why = SKIPPED_WORDS[each.why]
            else:
                continue
            self._said.add(each.key)
            radio = self._radio_of(each.receiver)
            radios = [radio] if radio is not None else [one for one in self._radios()
                                                       if METEOR in (one.summary().get("plugins") or ())]
            for one in radios:
                try:
                    one.pass_skipped({"number": each.number, "name": each.name, "rise_s": each.rise_s, "why": why})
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
