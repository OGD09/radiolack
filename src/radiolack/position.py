"""The antenna's position (docs/design/plugins.md, Results): where the maps
centre and draw their range rings. Typed by hand on this computer's
interfaces and kept in its settings; never in a problem report, on the
network or in the repository.

A position is a latitude from -90 to 90 and a longitude from -180 to 180,
in degrees, rounded to ``DECIMALS`` decimals (about a metre), or none.
"""

from __future__ import annotations

import logging
import math
from typing import Any

log = logging.getLogger("radiolack")

DECIMALS = 5


def checked_position(latitude: object, longitude: object) -> tuple[float, float] | None:
    """The position that ``latitude`` and ``longitude`` give, rounded, or
    None when both are None. Raises ValueError for anything else."""
    if latitude is None and longitude is None:
        return None
    values = []
    for name, value, limit in (("latitude", latitude, 90.0), ("longitude", longitude, 180.0)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"the antenna's {name} must be a number of degrees")
        if not -limit <= value <= limit:
            raise ValueError(f"the antenna's {name} must lie from {-limit:g} to {limit:g} degrees")
        values.append(round(float(value), DECIMALS) + 0.0)     # + 0.0: no -0.0
    return values[0], values[1]


def saved_position(saved: object) -> tuple[float, float] | None:
    """The position as the settings file kept it: none when it kept none or
    something else, which the log says."""
    if saved is None:
        return None
    try:
        if not isinstance(saved, dict):
            raise ValueError("not an object")
        return checked_position(saved.get("latitude"), saved.get("longitude"))
    except ValueError as error:
        log.warning("the saved antenna position is not used: %s", error)
        return None


def stored_position(position: tuple[float, float] | None) -> dict[str, Any]:
    """What the settings file keeps of ``position``."""
    if position is None:
        return {"latitude": None, "longitude": None}
    return {"latitude": position[0], "longitude": position[1]}
