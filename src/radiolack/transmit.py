"""Transmission's gate and seam (docs/design/outputs-and-transmit.md,
Safeguards and The seam): Radiolack never transmits.

``ENABLED`` is the one gate, the literal False: only the owner changes it,
in a commit of its own (AGENTS.md, Safety rules); no setting, file, start
option, environment variable, client or test reads into it or changes it.

``request`` is the one function through which anything asks to transmit, a
KISS program's frames included (plugins/aprs.py). Its first statement
refuses while the gate is shut: it counts the request for its plugin's
state, logs at most once a minute what was refused (``Losses``), never a
frame's content, which names stations, and returns the refusal.
``configure``, the protocol's ``transmit`` command, which would change the
station's or a function's settings, refuses first in the same way,
counting nothing, as no frame was asked for.

Behind the gate, built and never reached while it is shut
(outputs-and-transmit.md, The path, steps 3 and 6), each stage taking the
next as a parameter so that the tests drive it into a collecting sink:

- ``Station``, the station's settings: its call sign, the bands its
  licence allows, by the band plan's short names, and its power above the
  device's lowest gain. ``STATION`` holds their defaults, empty, none and
  the lowest: no setting, file or client changes it, and the store neither
  reads nor writes it.
- ``check``, pure: a transmission's refusal, or None: the station's call
  sign set, the function's switch on, the frame's source the station's
  call sign (identification), its frequency within a band of the licence,
  and its rate (``Rate``).
- ``Channel``, the channel's access for a radio: one transmission at a
  time, a queue of a few frames, CSMA with p-persistence and a slot time
  on a detector of a busy channel, and a transmission no longer than a
  time-out, frames grouped within it; its ``tick`` hands the frames to
  send to the next stage.

APRS's functions, which give the frames to check, are
plugins/aprsfunctions.py's. Nothing runs these stages while the gate is
shut: no plugin builds its functions, which need a call sign, and none
is set; they join the plugin with the enabling.
The keying point comes with the design's pull request 5.
"""

from __future__ import annotations

import collections
import logging
import random
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from .bandplan import BandPlan
from .plugins import ax25
from .rtltcp import REPORT_S, Losses

ENABLED: Final = False

REFUSED = "Radiolack does not transmit"     # what ``request`` returns while the gate is shut
ORIGINS = {"kiss": "KISS programs", "image": "SSTV's Send an image"}  # who asks to transmit, as the log names them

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


def configure(changes: object) -> str:
    """An interface's ``transmit`` command, which would change the
    station's or a function's settings; returns the refusal, the settings
    unchanged."""
    if not ENABLED:
        return REFUSED
    # Defence in depth, as in ``request``: the settings' checks come with
    # the enabling, and until then they stay their defaults.
    return REFUSED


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


# Behind the gate (module docstring).

PERSIST = 63 / 256              # p-persistence: the chance of sending in a free slot, KISS's default
SLOT_S = 0.1                    # the slot time, KISS's default
QUEUE = 8                       # the frames a radio's channel queues at most
TIMEOUT_S = 10.0                # a transmission's longest
RATE_FRAMES = 20                # a radio's frames, at most,
RATE_WINDOW_S = 60.0            # within this


@dataclass(frozen=True)
class Station:
    """The station's settings (module docstring): ``call_sign``, without
    SSID, ``bands``, the band plan's short names of those the licence
    allows, and ``power_db``, the transmit gain above the device's
    lowest."""

    call_sign: str = ""
    bands: tuple[str, ...] = ()
    power_db: float = 0.0


STATION: Final = Station()      # the defaults: empty, none, the lowest; never read from a file


class Rate:
    """The frames of a radio within ``window_s``, at most ``frames``."""

    def __init__(self, frames: int = RATE_FRAMES, window_s: float = RATE_WINDOW_S) -> None:
        self._frames = frames
        self._window_s = window_s
        self._sent: collections.deque[float] = collections.deque()

    def full(self, now: float) -> bool:
        while self._sent and self._sent[0] <= now - self._window_s:
            self._sent.popleft()
        return len(self._sent) >= self._frames

    def count(self, now: float) -> None:
        self._sent.append(now)


def check(station: Station, switch: bool, frame: bytes, frequency_hz: float, plan: BandPlan,
          rate: Rate, now: float) -> str | None:
    """Why the station may not send ``frame``, an AX.25 frame without its
    FCS, at ``frequency_hz``, for a function whose switch is ``switch``;
    None where it may, the frame then counted by ``rate``."""
    if not station.call_sign:
        return "no call sign"
    try:
        ax25.address(station.call_sign)
    except ValueError:
        return "the call sign is not one"
    if not switch:
        return "the function is off"
    packet = ax25.parse(frame)
    if packet is None:
        return "not an AX.25 frame"
    if packet.source.call_sign != station.call_sign:
        return "its source is not the station's call sign"
    bands = [band for band in (plan.amateur_band(short) for short in station.bands) if band is not None]
    if not any(band.from_hz <= frequency_hz < band.to_hz for band in bands):
        return "its frequency lies outside the licence's bands"
    if rate.full(now):
        return "too many frames"
    rate.count(now)
    return None


class Channel:
    """A radio's channel access (module docstring). ``offer`` queues a
    frame, False when the queue is full; ``tick``, called often, hands the
    frames of one transmission to ``send`` once the channel is free and a
    slot's draw allows, ``airtime`` giving how long they take on the air,
    their preamble and tail included. ``busy`` is the plugin's detector of
    a busy channel; ``clock`` and ``draw`` are the tests' own in theirs."""

    def __init__(self, send: Callable[[list[bytes]], None], airtime: Callable[[Sequence[bytes]], float],
                 busy: Callable[[], bool], clock: Callable[[], float] = time.monotonic,
                 draw: Callable[[], float] = random.random, persist: float = PERSIST, slot_s: float = SLOT_S,
                 queue: int = QUEUE, timeout_s: float = TIMEOUT_S) -> None:
        self._send, self._airtime, self._busy, self._clock, self._draw = send, airtime, busy, clock, draw
        self._persist, self._slot_s, self._queue, self._timeout_s = persist, slot_s, queue, timeout_s
        self._frames: collections.deque[bytes] = collections.deque()
        self._on_air_until = -float("inf")
        self._next_slot = -float("inf")

    def offer(self, frame: bytes) -> bool:
        if len(self._frames) >= self._queue or self._airtime([frame]) > self._timeout_s:
            return False
        self._frames.append(frame)
        return True

    @property
    def queued(self) -> int:
        return len(self._frames)

    def tick(self) -> None:
        now = self._clock()
        if not self._frames or now < self._on_air_until or now < self._next_slot:
            return
        self._next_slot = now + self._slot_s
        if self._busy() or self._draw() >= self._persist:
            return
        group = [self._frames.popleft()]
        while self._frames and self._airtime([*group, self._frames[0]]) <= self._timeout_s:
            group.append(self._frames.popleft())
        self._on_air_until = now + self._airtime(group)
        self._send(group)
