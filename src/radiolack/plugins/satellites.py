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
is up or noticed. A satellite whose elements SGP4 cannot propagate now,
a decayed one for instance, or that leaves the list, leaves the results.

Its one setting is the minimum elevation, 5° by default, above which a
satellite is up and its passes are counted. The passes of a satellite are
computed again when its elements, the antenna's position or that setting
change, once its first pass has set, and every PASSES_REFRESH_S, so that
the 24 hours move on.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..elements import Elements
from ..orbits import Observer, Pass, PredictionError, doppler_hz
from ..sky import NOTICE_S, Sky, Tracker, current_pass, downlinks, noticed
from .core import Block, Output, Plugin, Setting, Value, Waiting

PASSES_HOURS = 24.0
PASSES_REFRESH_S = 3600.0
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


class SatellitesDecoder:
    """The plugin's decoder (module docstring), one per run and per
    setting."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._min_elevation_deg = float(settings.get("min_elevation_deg", MIN_ELEVATION.default))
        self._tracker = Tracker()
        # Each satellite's passes: what they were computed for, when, and the passes.
        self._passes: dict[int, tuple[tuple[Elements, Observer], float, list[Pass]]] = {}
        self._shown: set[str] = set()      # the entities that the latest block gave

    def process(self, block: Block) -> Output:
        sky = block.context
        if not isinstance(sky, Sky):
            raise Waiting("the satellites are not known yet")
        why = sky.needs()
        if why is not None:
            raise Waiting(why)
        assert sky.observer is not None
        now_s = block.time_s
        entities: dict[str, dict[str, Any]] = {}
        for satellite in sky.satellites:
            elements = sky.elements.get(satellite.number)
            if elements is None:
                continue
            try:
                found = self._tracker.propagator(elements)
                look = found.looks(sky.observer, [now_s])[0]
                passes = self._passes_of(satellite.number, elements, sky.observer, now_s)
            except PredictionError as error:
                raise Waiting(str(error)) from None
            if look is None:
                continue        # SGP4 cannot place it now: no figures to give
            under_way = current_pass(passes, now_s)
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
                "notice": notice, "followable": up or notice, "elements_s": elements.epoch_s}
        self._tracker.keep(sky.elements.values())
        for number in [number for number in self._passes if str(number) not in entities]:
            del self._passes[number]
        gone = sorted(self._shown - set(entities))
        self._shown = set(entities)
        return Output(entities=entities, gone=gone)

    def _passes_of(self, number: int, elements: Elements, observer: Observer, now_s: float) -> list[Pass]:
        """A satellite's passes over the next 24 hours, computed again when
        needed (module docstring)."""
        key = (elements, observer)
        kept = self._passes.get(number)
        if kept is not None:
            kept_key, computed_s, passes = kept
            first = passes[0] if passes else None
            stale = (now_s - computed_s >= PASSES_REFRESH_S or now_s < computed_s
                     or (first is not None and first.set_s is not None and first.set_s <= now_s))
            if kept_key == key and not stale:
                return passes
        passes = self._tracker.propagator(elements).passes(observer, now_s, PASSES_HOURS, self._min_elevation_deg)
        self._passes[number] = (key, now_s, passes)
        return passes


def _tenth(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


PLUGIN = Plugin(
    id="satellites", name="Satellites", family="open", input="none", rates=(1.0, 1.0),
    make=SatellitesDecoder, settings=(MIN_ELEVATION,), views=("table",), entity_s=ENTITY_S,
    entity_names=("satellite", "satellites"))
