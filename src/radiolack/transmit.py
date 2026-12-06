"""Transmission's gate and seam (docs/design/outputs-and-transmit.md,
Safeguards and The seam): Radiolack never transmits.

``ENABLED`` is the one gate, the literal False: only the owner changes it,
in a commit of its own (AGENTS.md, Safety rules); no setting, file, start
option, environment variable, client or test reads into it or changes it.

``request`` is the one function through which anything asks to transmit, a
KISS program's frames included (plugins/aprs.py). Its first statement
refuses while the gate is shut: it counts the request for its plugin's
state, logs at most once a minute what was refused (``Losses``), never a
frame's content, which names stations, and returns the refusal. The checks,
the frames' queue and the keying point come with the transmit path's later
pull requests; this module holds nothing else.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Final

from .rtltcp import REPORT_S, Losses

ENABLED: Final = False

REFUSED = "Radiolack does not transmit"     # what ``request`` returns while the gate is shut
ORIGINS = {"kiss": "KISS programs"}         # who asks to transmit, as the log names them

log = logging.getLogger(__name__)
clock: Callable[[], float] = time.monotonic     # the refusals' log's clock; the tests' own in theirs

_lock = threading.Lock()
_refused: dict[tuple[int, str], int] = {}               # by radio and plugin
_reports: dict[tuple[int, str, str], Losses] = {}       # by radio, plugin and origin


def request(origin: str, plugin: str, radio: int, frame: bytes) -> str:
    """``plugin`` on ``radio`` asks, for ``origin``, one of ``ORIGINS``, to
    transmit ``frame``; returns the refusal."""
    if not ENABLED:
        return _refuse(origin, plugin, radio)
    # Defence in depth, not dead code: the checks, the frames and the queue
    # come here with outputs-and-transmit.md's pull requests 3 and 4; until
    # then a request is refused even past the gate.
    return _refuse(origin, plugin, radio)


def refused(plugin: str, radio: int) -> int:
    """The requests of ``plugin`` on ``radio`` refused, for its state."""
    with _lock:
        return _refused.get((radio, plugin), 0)


def _refuse(origin: str, plugin: str, radio: int) -> str:
    with _lock:
        _refused[(radio, plugin)] = _refused.get((radio, plugin), 0) + 1
        report = _reports.get((radio, plugin, origin))
        if report is None:
            report = Losses(f"plugin {plugin}", REPORT_S, clock, log, refusing=ORIGINS.get(origin, origin))
            _reports[(radio, plugin, origin)] = report
    report.add(refused=1)
    report.check()
    return REFUSED
