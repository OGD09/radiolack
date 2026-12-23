"""Transmission's gate and seam (docs/design/outputs-and-transmit.md,
Safeguards and The seam): Radiolack never transmits.

``ENABLED`` is the one gate, the literal False: only the owner changes it,
in a commit of its own (AGENTS.md, Safety rules); no setting, file, start
option, environment variable, client or test reads into it or changes it.

``request`` is the one function through which anything asks to transmit, a
KISS program's frames (plugins/aprs.py) and the replies of WSJT-X's
readers (plugins/wsjtx.py) included. Its first statement
refuses while the gate is shut: it counts the request for its plugin's
state, logs at most once a minute what was refused (``Losses``), never a
frame's content, which names stations, and returns the refusal.
``configure``, the protocol's ``transmit`` command, which would change the
station's or a function's settings, refuses first in the same way,
counting nothing, as no frame was asked for; so does the protocol's
``voice`` command, the voice's settings (outputs-and-transmit.md, Part 3).
The voice's press of TX, the protocol's ``ptt`` command, is a ``request``
of its own, from ``VOICE_ORIGIN`` for ``VFO``, with an empty frame, and
``voice_audio``, each block of the voice's audio that an interface sends,
refuses first likewise: dropped, counted and logged as a request.

Behind the gate, built and never reached while it is shut
(outputs-and-transmit.md, The path, steps 3 and 6), each stage taking the
next as a parameter so that the tests drive it into a collecting sink:

- ``Station``, the station's settings: its call sign, its locator, for
  FT8's messages (plugins/ft8send.py), the bands its licence allows, by
  the band plan's short names, and its power above the device's lowest
  gain. ``STATION`` holds their defaults, empty, empty, none and the
  lowest: no setting, file or client changes it, and the store neither
  reads nor writes it. The locator says where the station is, as the
  antenna's position does: never logged, nor in a problem report.
- ``check``, pure: a transmission's refusal, or None: the station's call
  sign set, the function's switch on, the frame's source the station's
  call sign (identification), its frequency within a band of the licence,
  and its rate (``Rate``). ``check_voice``, pure too, the voice's: the call
  sign, the voice's switch, a paired device allowed to transmit
  (``Station.allow_paired``), the VFO's mode among ``VOICE_MODES``, and
  the whole channel transmitted within a band of the licence.
- ``Ptt``, the voice's push to talk for a transmitting device: one session
  at a time, held or pressed twice (``PUSH_MODES``), ended by the release,
  by half a second without the audio's blocks, by its longest time, a held
  TX then pressed again only once released, or by the engine (the VFO
  changed, the device lost, Stop on this computer), on a clock of its
  caller's; each end handed to ``on_end`` with its reason (``ENDS``).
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
ORIGINS = {"kiss": "KISS programs", "image": "SSTV's Send an image",   # who asks to transmit, as the log names them
           "page": "the pagers' Send a page", "qso": "FT8 and FT4's QSO",
           "wspr_beacon": "WSPR's beacon",
           "beacon": "Position beacon", "acks": "Acknowledgements", "messages": "Messages",
           "digipeating": "Digipeating",
           "voice": "the voice's TX", "voice_audio": "the voice's audio",
           "wsjtx": "WSJT-X's readers"}
VFO = "vfo"                     # what asks for the voice, in place of a plugin
VOICE_ORIGIN = "voice"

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


def voice_audio(radio: int, block: bytes) -> str:
    """A block of the voice's audio that an interface sent for ``radio``
    (docs/design/protocol.md, the voice's audio): dropped, without a
    transmission open, and counted; returns the refusal. Never kept nor
    written."""
    if not ENABLED:
        return _refuse("voice_audio", VFO, radio)
    # Defence in depth, as in ``request``: the blocks reach ``Ptt`` and the
    # modulators with the enabling; until then each one is dropped.
    return _refuse("voice_audio", VFO, radio)


def refused(plugin: str, radio: int) -> int:
    """The requests of ``plugin`` on ``radio`` refused, for its state."""
    with _lock:
        return _refused.get((radio, plugin), 0)


def _refuse(origin: str, plugin: str, radio: int) -> str:
    with _lock:
        _refused[(radio, plugin)] = _refused.get((radio, plugin), 0) + 1
        report = _reports.get((radio, plugin, origin))
        if report is None:
            name = "the VFO" if plugin == VFO else f"plugin {plugin}"
            report = Losses(name, REPORT_S, clock, log, refusing=ORIGINS.get(origin, origin))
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
    lowest, and ``allow_paired``, whether paired devices may transmit the
    voice (outputs-and-transmit.md, Part 3, decision 6), and ``locator``,
    four characters, for FT8's messages."""

    call_sign: str = ""
    bands: tuple[str, ...] = ()
    power_db: float = 0.0
    allow_paired: bool = False
    locator: str = ""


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


VOICE_MODES = ("NFM", "USB", "LSB", "AM")       # the VFO's modes that transmit, modulate.MODES


def check_voice(station: Station, switch: bool, remote: bool, mode: str, low_hz: float, high_hz: float,
                plan: BandPlan) -> str | None:
    """Why the station may not transmit the voice in ``mode`` over
    ``low_hz`` to ``high_hz``, the whole channel, from this computer or a
    paired device (``remote``), the voice's switch being ``switch``; None
    where it may."""
    if not station.call_sign:
        return "no call sign"
    try:
        ax25.address(station.call_sign)
    except ValueError:
        return "the call sign is not one"
    if not switch:
        return "the voice is off"
    if remote and not station.allow_paired:
        return "paired devices may not transmit"
    if mode not in VOICE_MODES:
        return f"{mode} does not transmit: {', '.join(VOICE_MODES)} do"
    bands = [band for band in (plan.amateur_band(short) for short in station.bands) if band is not None]
    if not any(band.from_hz <= low_hz and high_hz <= band.to_hz for band in bands):
        return "its channel lies outside the licence's bands"
    return None


HOLD = "hold"                   # TX held while transmitting
TOGGLE = "toggle"               # TX pressed to start and again to stop
PUSH_MODES = (HOLD, TOGGLE)
LONGEST_S = 180.0               # a transmission's longest, by default,
LONGEST_RANGE_S = (30.0, 600.0)   # within these,
LONGEST_STEP_S = 30.0           # in these steps
SILENCE_S = 0.5                 # the engine ends a transmission that no audio reaches for this long
ENDS = {                        # why a transmission ended, as the log says it
    "released": "TX released",
    "pressed": "TX pressed again",
    "silence": "no audio for half a second",
    "longest": "the longest transmission reached",
    "vfo": "the VFO's frequency, mode or receiver changed",
    "device": "the device lost",
    "stopped": "Stop pressed on this computer",
    "sent": "the image sent",
}


@dataclass(frozen=True)
class Session:
    """A transmission under way: the device that pressed TX, by the name
    that remote access gives it, and when, on ``Ptt``'s clock."""

    device: str
    started: float


class Ptt:
    """Push to talk for a transmitting device (module docstring): ``mode``
    one of ``PUSH_MODES``, ``longest_s`` a transmission's longest, within
    ``LONGEST_RANGE_S``. ``press`` and ``release`` are TX's, ``audio`` each
    block of the voice's audio, ``tick`` called often, ``stop`` the
    engine's end; ``on_end`` gets the session, the reason's key among
    ``ENDS`` and when."""

    def __init__(self, on_end: Callable[[Session, str, float], None], mode: str = HOLD,
                 longest_s: float = LONGEST_S, silence_s: float = SILENCE_S) -> None:
        if mode not in PUSH_MODES:
            raise ValueError(f"push to talk is one of {', '.join(PUSH_MODES)}")
        if not LONGEST_RANGE_S[0] <= longest_s <= LONGEST_RANGE_S[1]:
            raise ValueError("the longest transmission lies within 30 s and 10 min")
        self._on_end, self.mode, self.longest_s, self._silence_s = on_end, mode, longest_s, silence_s
        self.session: Session | None = None
        self._heard = 0.0               # the latest block of audio
        self._held_out: set[str] = set()    # held past the longest time: released first

    def press(self, device: str, now: float) -> str | None:
        """TX pressed on ``device``: the refusal, or None, the session
        started, or in TOGGLE ended by the same device's second press."""
        if self.session is not None:
            if self.session.device != device:
                return f"Transmitting from {self.session.device}"
            if self.mode == TOGGLE:
                self._end("pressed", now)
            return None
        if device in self._held_out:
            return "release TX before pressing it again"
        self.session = Session(device, now)
        self._heard = now
        return None

    def release(self, device: str, now: float) -> None:
        """TX released on ``device``, which ends its session in HOLD."""
        self._held_out.discard(device)
        if self.mode == HOLD and self.session is not None and self.session.device == device:
            self._end("released", now)

    def audio(self, device: str, now: float) -> bool:
        """A block of ``device``'s audio: whether its transmission is open,
        the block to transmit; dropped otherwise."""
        if self.session is None or self.session.device != device:
            return False
        self._heard = now
        return True

    def tick(self, now: float) -> None:
        if self.session is None:
            return
        if now - self._heard >= self._silence_s:
            self._end("silence", now)
        elif now - self.session.started >= self.longest_s:
            if self.mode == HOLD:
                self._held_out.add(self.session.device)
            self._end("longest", now)

    def stop(self, reason: str, now: float) -> None:
        """The engine ends the transmission, if any: ``reason`` is ``vfo``,
        ``device``, ``stopped`` or ``sent``, an image's end."""
        if reason not in ("vfo", "device", "stopped", "sent"):
            raise ValueError(f"the engine does not end a transmission for {reason}")
        if self.session is not None:
            self._end(reason, now)

    def left_s(self, now: float) -> float | None:
        """The time left before the longest time ends the session, if any."""
        return None if self.session is None else max(0.0, self.session.started + self.longest_s - now)

    def _end(self, reason: str, now: float) -> None:
        session, self.session = self.session, None
        assert session is not None
        self._on_end(session, reason, now)
