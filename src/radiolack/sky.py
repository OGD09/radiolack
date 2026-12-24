"""The satellites' sky that the radios share, and Follow's computations
(docs/design/plugins.md, Satellites, the third plugin, What it is and
Follow).

``Sky`` is what the engine gives every radio of the satellites, one
snapshot that it replaces as a whole when anything in it changes: the
satellites listed (satellites.py), the shipped ones and the user's, their
latest orbital elements (elements.py) and the antenna's position
(position.py). A radio in a process of its own receives its copy
(``Sky.copy``, ``Sky.from_copy``). The satellites' plugin
(plugins/satellites.py) and Meteor-M (plugins/meteor.py) read it in each
block's context, where it names the satellite whose pass holds their
radio's receiver (``Sky.holding``), and the radio's Follow at each of its
steps.

``Tracker`` keeps SGP4's propagators (orbits.py) by element set, one per
user, as a propagator is not shared across threads.

``Followed`` is a satellite that the radio follows: one of its downlinks,
its mode, the offset that the user added, and its pass's set, after which
Follow ends, searched SET_SEARCH_HOURS ahead, and again each time Follow
reaches the end of a search that did not find it (``search_set``).
Without a downlink named, Follow takes the satellite's first by its use,
in DOWNLINK_USES' order, voice first, and in the file's order
among those of one use (``default_downlink``), as the satellites' table
does. ``start`` checks that it may follow: the satellite listed, its
elements and the antenna's position known, SGP4 at hand, a downlink, and
the satellite above the minimum elevation or rising above it within
NOTICE_S. The VFO's frequency is the downlink's plus its Doppler and the
offset (``target``); a channel at another of the satellite's downlinks
follows its own Doppler and the offset scaled to its frequency
(``shifts``), as an offset that corrects a crystal or stale elements grows
with the frequency.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping
from typing import Any

from .elements import Elements, from_saved
from .orbits import Observer, Pass, PredictionError, Propagator, doppler_hz, propagator
from .rtltcp import finite_number
from .satellites import Frequency, Satellite, checked_satellite

# The uses in the order that Follow's default takes them (plugins.md, Follow's downlink).
DOWNLINK_USES = ("voice", "repeater", "aprs", "sstv", "beacon", "telemetry")
NOTICE_S = 300.0                # the notice comes five minutes before a pass rises
FOLLOW_STEP_S = 0.1             # Follow computes the Doppler ten times a second
MAX_OFFSET_HZ = 50_000.0        # what the wheel or a drag adds during Follow, at most
SET_SEARCH_HOURS = 2.0          # a pass's set is searched this far ahead, again once reached
NO_POSITION = "it needs the antenna's position: set it in the satellites' settings or a map's"
NO_ELEMENTS = "it needs the satellites' orbital elements: import a file of them, or turn on CelesTrak's"


class Sky:
    """The satellites, their elements and the antenna's position, as the
    engine last gave them (module docstring), and ``held``, the number of
    the satellite whose pass holds the receiver, in the one that a radio
    gives its plugins meanwhile (``holding``). Never changed once made."""

    def __init__(self, satellites: Iterable[Satellite] = (), elements: Mapping[int, Elements] | None = None,
                 position: tuple[float, float] | None = None, held: int | None = None) -> None:
        self.satellites = tuple(satellites)
        listed = {satellite.number for satellite in self.satellites}
        self.elements = {number: each for number, each in (elements or {}).items() if number in listed}
        self.position = position
        self.observer = None if position is None else Observer(*position)
        self.held = held
        self._by_number = {satellite.number: satellite for satellite in self.satellites}

    def satellite(self, number: int) -> Satellite | None:
        return self._by_number.get(number)

    def holding(self, number: int) -> Sky:
        """This sky while a pass of the satellite ``number`` holds the
        receiver."""
        return Sky(self.satellites, self.elements, self.position, number)

    def needs(self) -> str | None:
        """What the predictions need that the sky lacks, or None."""
        if self.observer is None:
            return NO_POSITION
        if not self.elements:
            return NO_ELEMENTS
        return None

    def copy(self) -> dict[str, Any]:
        """For a radio's process: JSON values."""
        return {"satellites": [satellite.stored() for satellite in self.satellites],
                "elements": [each.saved() for _, each in sorted(self.elements.items())],
                "position": None if self.position is None else list(self.position)}

    @classmethod
    def from_copy(cls, copied: object) -> Sky:
        """The sky that ``copy`` gave; raises ValueError for anything else."""
        if not isinstance(copied, dict):
            raise ValueError("the sky's copy is an object")
        satellites = [checked_satellite(entry) for entry in copied.get("satellites", [])]
        elements = {each.number: each for each in (from_saved(entry) for entry in copied.get("elements", []))}
        position = copied.get("position")
        if position is not None:
            if not (isinstance(position, list) and len(position) == 2
                    and all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in position)):
                raise ValueError("the sky's position is a latitude and a longitude")
            position = (float(position[0]), float(position[1]))
        return cls(satellites, elements, position)


class Tracker:
    """SGP4's propagators by element set, for one user."""

    def __init__(self) -> None:
        self._propagators: dict[Elements, Propagator] = {}

    def propagator(self, elements: Elements) -> Propagator:
        """SGP4 on ``elements``; raises PredictionError without SGP4."""
        found = self._propagators.get(elements)
        if found is None:
            found = propagator(elements)
            self._propagators[elements] = found
        return found

    def keep(self, kept: Iterable[Elements]) -> None:
        """Forget the propagators of the element sets that ``kept`` leaves out."""
        wanted = set(kept)
        for elements in [each for each in self._propagators if each not in wanted]:
            del self._propagators[elements]


def current_pass(passes: Iterable[Pass], now_s: float) -> Pass | None:
    """The pass under way at ``now_s``, or the next one."""
    for each in passes:
        if each.set_s is None or each.set_s > now_s:
            return each
    return None


def noticed(each: Pass | None, now_s: float) -> bool:
    """Whether ``each`` rises within NOTICE_S of ``now_s``, not yet risen."""
    return each is not None and each.rise_s is not None and now_s < each.rise_s <= now_s + NOTICE_S


def downlinks(satellite: Satellite) -> tuple[Frequency, ...]:
    return tuple(frequency for frequency in satellite.frequencies if frequency.direction == "downlink")


def followable(satellite: Satellite) -> tuple[Frequency, ...]:
    """The downlinks that Follow may take: those of DOWNLINK_USES, which
    leave out LRPT, which no VFO's mode plays (satellites.py)."""
    return tuple(frequency for frequency in downlinks(satellite) if frequency.use in DOWNLINK_USES)


@dataclasses.dataclass
class Followed:
    """A satellite that the radio follows (module docstring)."""

    satellite: Satellite
    downlink: Frequency
    elements: Elements
    observer: Observer
    propagator: Propagator
    set_s: float | None             # its pass's set, after which Follow ends; None beyond the search
    searched_s: float               # how far ahead the set was searched, again once reached while None
    min_elevation_deg: float        # where the pass sets
    offset_hz: float = 0.0

    @property
    def frequency_hz(self) -> float:
        return float(self.downlink.frequency_hz)

    def search_set(self, now_s: float) -> bool:
        """Search the pass's set again over SET_SEARCH_HOURS from ``now_s``,
        the search reached while it had not found it: returns whether the
        pass is still under way. Raises PredictionError where SGP4 cannot
        propagate."""
        passes = self.propagator.passes(self.observer, now_s, SET_SEARCH_HOURS, self.min_elevation_deg)
        under_way = current_pass(passes, now_s)
        if under_way is None or (under_way.rise_s is not None and under_way.rise_s > now_s):
            return False        # it set at the search's end
        self.set_s, self.searched_s = under_way.set_s, now_s + SET_SEARCH_HOURS * 3600
        return True

    def range_rate(self, time_s: float) -> float:
        """How fast it moves away at ``time_s``, km/s; raises
        PredictionError where SGP4 cannot propagate."""
        return self.propagator.look(self.observer, time_s).range_rate_km_s

    def doppler_hz(self, range_rate_km_s: float) -> float:
        return doppler_hz(self.frequency_hz, range_rate_km_s)

    def target_hz(self, range_rate_km_s: float) -> float:
        """Where the VFO goes: the downlink plus its Doppler and the offset, to the hertz."""
        return float(round(self.frequency_hz + self.doppler_hz(range_rate_km_s) + self.offset_hz))

    def shifts(self, range_rate_km_s: float) -> dict[int, float]:
        """How far from each of its downlinks the signal arrives, the offset
        scaled to each one's frequency, by frequency in Hz."""
        return {frequency.frequency_hz: doppler_hz(frequency.frequency_hz, range_rate_km_s)
                + self.offset_hz * frequency.frequency_hz / self.frequency_hz
                for frequency in downlinks(self.satellite)}

    def describe(self, range_rate_km_s: float) -> dict[str, Any]:
        """As the follow message gives it (docs/design/protocol.md)."""
        return {"number": self.satellite.number, "name": self.satellite.name, "frequency_hz": self.downlink.frequency_hz,
                "mode": self.downlink.mode, "doppler_hz": round(self.doppler_hz(range_rate_km_s)),
                "offset_hz": round(self.offset_hz), "set_s": self.set_s}


def checked_offset(value: object) -> float:
    """An offset that the user adds during Follow; raises ValueError."""
    offset_hz = finite_number(value, "Follow's offset")
    if abs(offset_hz) > MAX_OFFSET_HZ:
        raise ValueError(f"Follow's offset lies within ±{MAX_OFFSET_HZ / 1e3:g} kHz")
    return float(round(offset_hz))


def default_downlink(found: tuple[Frequency, ...]) -> Frequency:
    """The downlink that Follow takes when none is named: the first by its
    use, in DOWNLINK_USES' order, which holds every use that Follow takes
    (``followable``), the file's order among those of one use; ``found``
    holds one at least."""
    return min(found, key=lambda each: DOWNLINK_USES.index(each.use))


def start(sky: Sky, tracker: Tracker, number: object, frequency_hz: object,
          min_elevation_deg: float, now_s: float) -> Followed:
    """The satellite ``number`` followed on its downlink ``frequency_hz``, or
    its default downlink for None (``default_downlink``); raises ValueError,
    saying why it cannot be followed (module docstring)."""
    if isinstance(number, bool) or not isinstance(number, int):
        raise ValueError("Follow names a satellite by its catalogue number")
    satellite = sky.satellite(number)
    if satellite is None:
        raise ValueError(f"satellite {number} is not listed")
    found = followable(satellite)
    if not found:
        raise ValueError(f"{satellite.name} has no downlink to follow")
    if frequency_hz is None:
        downlink = default_downlink(found)
    else:
        downlink = next((each for each in found if each.frequency_hz == frequency_hz), None)
        if downlink is None:
            raise ValueError(f"{satellite.name} has no downlink on that frequency")
    if sky.observer is None:
        raise ValueError(f"{satellite.name} cannot be followed: {NO_POSITION}")
    elements = sky.elements.get(number)
    if elements is None:
        raise ValueError(f"{satellite.name} cannot be followed: it has no orbital elements")
    try:
        found_propagator = tracker.propagator(elements)
        passes = found_propagator.passes(sky.observer, now_s, SET_SEARCH_HOURS, min_elevation_deg)
    except PredictionError as error:
        raise ValueError(f"{satellite.name} cannot be followed: {error}") from None
    under_way = current_pass(passes, now_s)
    if under_way is None or not (under_way.rise_s is None or under_way.rise_s <= now_s + NOTICE_S):
        raise ValueError(f"{satellite.name} is not up, and does not rise within {NOTICE_S / 60:g} minutes")
    return Followed(satellite, downlink, elements, sky.observer, found_propagator, under_way.set_s,
                    now_s + SET_SEARCH_HOURS * 3600, min_elevation_deg)
