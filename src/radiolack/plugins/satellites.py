"""The satellites' plugin (docs/design/plugins.md, Satellites, the third
plugin): where each listed satellite stands, seen from the antenna, its
Doppler and its passes over the next 24 hours.

It reads no samples: its input is "none" (core.py), and its decoder runs
once a second on the radio's context, the satellites' sky (sky.py), which
the engine gives every radio. Without the antenna's position, without any
satellite's orbital elements, or without SGP4 (orbits.py), it waits and
says what it needs.

Each satellite with elements is an entity, keyed by its catalogue number
(docs/design/protocol.md, the satellites' entities): its name, whether it
is up, above the minimum elevation, its azimuth, elevation, range and range
rate, the point under it, each downlink with its mode, use and Doppler, the
pass under way or the next one, with its rise, highest point and set, each
with its azimuth, every pass of the next 24 hours, whether its notice is
on, from NOTICE_S before it rises, and whether Follow may start, while it
is up or noticed. For the tab's views (docs/design/plugins.md, Where the
satellites' views stand), the pass under way or the next one is seen from
the antenna along its way, ``path``, for the sky plot, and the point under
the satellite along one orbit, from half an orbit before to half an orbit
after, ``ground_track``, for the map. A satellite whose elements SGP4 cannot propagate now,
a decayed one for instance, or that leaves the list, leaves the results, and its passes are not
searched while SGP4 cannot place it; one whose passes or track SGP4 cannot propagate leaves them
too, the others staying.

Its transmit function, the APRS uplink, shows greyed below its settings:
APRS's functions through the satellite followed (aprsfunctions.py),
built behind the gate and never reached while it is shut.

Its one setting is the minimum elevation, 5° by default, above which a
satellite is up and its passes are counted. The passes of a satellite are
computed again when its elements, the antenna's position or that setting
change, once its first pass has set, and every PASSES_REFRESH_S, so that
the 24 hours move on: a few satellites a call, within REFRESH_BUDGET_S,
the others keeping their passes until a next call, but all at once for
another antenna position.
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping
from typing import Any

import numpy as np

from ..elements import Elements
from ..orbits import Observer, Pass, PredictionError, doppler_hz, geodetic, teme_to_ecef
from ..sky import NOTICE_S, Sky, Tracker, current_pass, downlinks, followable, noticed
from .core import Block, Output, Plugin, Setting, TransmitFunction, Value, Waiting

PASSES_HOURS = 24.0
PASSES_REFRESH_S = 3600.0
# A call searches the passes that it lacks, then searches again those that are due until this long
# went by, the others keeping theirs until a next call: the satellites, their passes all found at
# the same second, do not all search again in one call each hour, nor after new elements.
REFRESH_BUDGET_S = 0.2
PATH_POINTS = 40        # a pass's way across the sky: at most this many steps from its rise to its set
PATH_STEP_S = 10.0      # and steps of this long at least
TRACK_POINTS = 120      # one orbit's ground track: at most this many steps
TRACK_STEP_S = 90.0     # and steps this long at least, on a grid of whole steps, so that it changes once a step
ENTITY_S = 30.0         # a satellite left without news, its decoder waiting, leaves the table after this
MIN_ELEVATION = Setting("min_elevation_deg", "Minimum elevation", "number", 5, low=0, high=60, step=1,
                        integer=True)


def pass_fields(each: Pass | None) -> dict[str, Any]:
    """A pass as an entity's fields give it, its times in POSIX seconds and
    its angles in degrees, to a tenth; None's fields all null."""
    if each is None:
        return {"rise_s": None, "rise_azimuth_deg": None, "highest_s": None, "highest_azimuth_deg": None,
                "highest_elevation_deg": None, "set_s": None, "set_azimuth_deg": None}
    return {"rise_s": each.rise_s, "rise_azimuth_deg": _tenth(each.rise_azimuth_deg), "highest_s": each.highest_s,
            "highest_azimuth_deg": _tenth(each.highest_azimuth_deg),
            "highest_elevation_deg": _tenth(each.highest_elevation_deg), "set_s": each.set_s,
            "set_azimuth_deg": _tenth(each.set_azimuth_deg)}


def path_times(each: Pass, now_s: float) -> np.ndarray:
    """The times at which a pass's way across the sky is seen: from its rise,
    or from now for a pass under way since before the search, to its set, or
    to as long after its highest point as it rose before, in PATH_POINTS
    steps of PATH_STEP_S at least, its ends included."""
    start_s = each.rise_s if each.rise_s is not None else min(now_s, each.highest_s)
    end_s = each.set_s if each.set_s is not None else each.highest_s + (each.highest_s - start_s)
    if end_s <= start_s:
        return np.array([start_s])
    steps = max(1, min(PATH_POINTS, math.ceil((end_s - start_s) / PATH_STEP_S)))
    return np.linspace(start_s, end_s, steps + 1)


def track_times(period_s: float, now_s: float) -> np.ndarray:
    """The times of one orbit's ground track, from half an orbit before
    ``now_s`` to half an orbit after, on a grid of whole steps of
    TRACK_STEP_S at least and TRACK_POINTS steps at most, so that the track
    stays the same within a step."""
    step_s = max(TRACK_STEP_S, period_s / TRACK_POINTS)
    first = math.floor((now_s - period_s / 2) / step_s)
    last = math.ceil((now_s + period_s / 2) / step_s)
    return np.arange(first, last + 1) * step_s


class SatellitesDecoder:
    """The plugin's decoder (module docstring), one per run and per
    setting."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._min_elevation_deg = float(settings.get("min_elevation_deg", MIN_ELEVATION.default))
        self._tracker = Tracker()
        # Each satellite's passes: what they were computed for, when, and the passes.
        self._passes: dict[int, tuple[tuple[Elements, Observer], float, list[Pass]]] = {}
        self._refreshed = False            # whether this call searched again passes that were due
        self._shown: set[str] = set()      # the entities that the latest block gave
        # Each satellite's pass's way and ground track, with what they were computed for.
        self._paths: dict[int, tuple[tuple[Elements, Observer, float | None, float], list[list[float]]]] = {}
        self._tracks: dict[int, tuple[tuple[Elements, float], list[list[float]]]] = {}

    def process(self, block: Block) -> Output:
        sky = block.context
        if not isinstance(sky, Sky):
            raise Waiting("the satellites are not known yet")
        why = sky.needs()
        if why is not None:
            raise Waiting(why)
        assert sky.observer is not None
        now_s = block.time_s
        deadline = time.perf_counter() + REFRESH_BUDGET_S
        self._refreshed = False
        entities: dict[str, dict[str, Any]] = {}
        predicted: set[int] = set()
        for satellite in sky.satellites:
            elements = sky.elements.get(satellite.number)
            if elements is None:
                continue
            predicted.add(satellite.number)
            try:
                found = self._tracker.propagator(elements)
            except PredictionError as error:
                raise Waiting(str(error)) from None     # without SGP4, no satellite can be predicted
            try:
                look = found.looks(sky.observer, [now_s])[0]
                if look is None:
                    continue        # SGP4 cannot place it now: no figures to give, nor passes to search
                passes = self._passes_of(satellite.number, elements, sky.observer, now_s, deadline)
                under_way = current_pass(passes, now_s)
                path = self._path_of(satellite.number, elements, sky.observer, under_way, now_s)
                ground_track = self._track_of(satellite.number, elements, now_s)
            except PredictionError:
                continue            # SGP4 failed along its passes or its track: this satellite alone leaves
            up = look.elevation_deg > self._min_elevation_deg
            notice = noticed(under_way, now_s)
            entities[str(satellite.number)] = {
                "name": satellite.name, "up": up,
                "azimuth_deg": _tenth(look.azimuth_deg), "elevation_deg": _tenth(look.elevation_deg),
                "range_km": _tenth(look.range_km), "range_rate_km_s": round(look.range_rate_km_s, 4),
                "latitude": round(look.latitude_deg, 4), "longitude": round(look.longitude_deg, 4),
                "altitude_km": _tenth(look.altitude_km),
                "downlinks": [{"frequency_hz": each.frequency_hz, "mode": each.mode, "use": each.use,
                               "doppler_hz": round(doppler_hz(each.frequency_hz, look.range_rate_km_s))}
                              for each in downlinks(satellite)],
                **pass_fields(under_way),
                "passes": [pass_fields(each) for each in passes if each.set_s is None or each.set_s > now_s],
                "notice": notice, "followable": (up or notice) and bool(followable(satellite)), "elements_s": elements.epoch_s,
                "path": path, "ground_track": ground_track}
        self._tracker.keep(sky.elements.values())
        # Kept while the satellite is listed with elements, even while SGP4 cannot place it, so that
        # nothing is searched again each second.
        for kept in (self._passes, self._paths, self._tracks):
            for number in [number for number in kept if number not in predicted]:
                del kept[number]
        gone = sorted(self._shown - set(entities))
        self._shown = set(entities)
        return Output(entities=entities, gone=gone)

    def _passes_of(self, number: int, elements: Elements, observer: Observer, now_s: float,
                   deadline: float) -> list[Pass]:
        """A satellite's passes over the next 24 hours, computed again when
        needed (module docstring); those it had meanwhile once this call's
        searches went past ``deadline`` (``time.perf_counter``'s)."""
        key = (elements, observer)
        kept = self._passes.get(number)
        if kept is not None:
            kept_key, computed_s, passes = kept
            first = passes[0] if passes else None
            stale = (kept_key != key or now_s - computed_s >= PASSES_REFRESH_S or now_s < computed_s
                     or (first is not None and first.set_s is not None and first.set_s <= now_s))
            if not stale:
                return passes
            # Those of older elements stay near enough until a next call; another position's never do.
            if kept_key[1] == observer and self._refreshed and time.perf_counter() >= deadline:
                return passes
            self._refreshed = True      # one each call at least, whatever the time
        passes = self._tracker.propagator(elements).passes(observer, now_s, PASSES_HOURS, self._min_elevation_deg)
        self._passes[number] = (key, now_s, passes)
        return passes


    def _path_of(self, number: int, elements: Elements, observer: Observer, each: Pass | None,
                 now_s: float) -> list[list[float]]:
        """The way of the pass under way or the next one across the sky, as
        azimuth and elevation in degrees, to a tenth, computed once a pass;
        empty without a pass."""
        if each is None:
            self._paths.pop(number, None)
            return []
        key = (elements, observer, each.rise_s, each.highest_s)
        kept = self._paths.get(number)
        if kept is not None and kept[0] == key:
            return kept[1]
        looks = self._tracker.propagator(elements).looks(observer, path_times(each, now_s))
        path = [[round(look.azimuth_deg, 1), round(look.elevation_deg, 1)] for look in looks if look is not None]
        self._paths[number] = (key, path)
        return path

    def _track_of(self, number: int, elements: Elements, now_s: float) -> list[list[float]]:
        """The point under the satellite along one orbit around now, as
        latitude and longitude in degrees, to a hundredth (track_times),
        computed again once a step."""
        times = track_times(86_400.0 / elements.mean_motion, now_s)
        key = (elements, float(times[0]))
        kept = self._tracks.get(number)
        if kept is not None and kept[0] == key:
            return kept[1]
        r, _, errors = self._tracker.propagator(elements).teme(times)
        latitude, longitude, _ = geodetic(teme_to_ecef(times, r, np.zeros_like(r))[0])
        track = [[round(float(latitude[i]), 2), round(float(longitude[i]), 2)]
                 for i in range(len(times)) if not errors[i]]
        self._tracks[number] = (key, track)
        return track


def _tenth(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


PLUGIN = Plugin(
    id="satellites", name="Satellites", family="open", input="none", rates=(1.0, 1.0),
    make=SatellitesDecoder, settings=(MIN_ELEVATION,), views=("table", "map"), entity_s=ENTITY_S,
    entity_names=("satellite", "satellites"), unreported=True,
    # Shown greyed, below its settings: Radiolack does not transmit (plugins.md, The uplinks, greyed;
    # aprsfunctions.py, the satellites' APRS uplink).
    transmit=(TransmitFunction("aprs_uplink", "APRS uplink",
                               "APRS's beacon, messages and KISS frames through the satellite followed",
                               settings=(("Satellite", "The one followed"),
                                         ("Uplink", "Its APRS uplink, corrected for the Doppler"),
                                         ("Path", "Its operators' (ARISS for the ISS)"))),))
