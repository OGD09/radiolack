"""FT8, FT4 and WSPR, the ninth plugin (docs/design/plugins.md, FT8 and
WSPR, pull request 4a, and FT4's pull request 9b): the weak-signal modes'
messages, FT8's every 15 s, FT4's every 7.5 s and WSPR's beacons every two
minutes, from the dial frequencies that the band plan names, through
``ft8``'s, ``ft4``'s and ``wspr``'s blocks, FT8's and FT4's sharing the
call signs heard by their hashes.

Its input, as Listen chooses: "Its channels", its default, the band plan's
known frequencies that name the plugin (the core's "channels" input), each
a dial frequency whose name says its mode, FT8, FT4 or WSPR
(``mode_of``), those of the modes ticked, a box each; or "The VFO", the
VFO's frequency taken as a dial, every mode ticked decoded there. Each
channel is a USB receiver's audio from its dial: the channel ``WIDTH_HZ``
wide centred ``AUDIO_CENTRE_HZ`` above the dial, at 12 kS/s, turned into
the audio from 100 to 3,100 Hz (``_Stream``).

Each channel's audio is kept against the clock (``_Stream``), each sample
placed in time by its count and the blocks' times, the radio's
``time.time()`` when it read them. The samples that the core says are
missing before a block (``Block.lost_s``), or that a recording's times
show, are replaced with as much silence, up to a few seconds, more
starting again. A late block alone tells no loss: those that waited while
the computer was held up are read one after another, late, and the next
ones on time. So the audio's time follows the earliest blocks: at once one
that comes earlier than the count says, and the other way, as once the
clock was set, by the least lateness of a few seconds of audio alone.

Each slot of UTC, FT8's 15 s, FT4's 7.5 s and WSPR's even minutes, is
decoded once its audio is whole, beginning ``search_s`` before its
signals' start, as the blocks take it; the slots are decoded in a thread
of their own, one after another, at most ``MAX_WAITING`` waiting, the
oldest let go beyond (``_Work``), so that a busy slot holds no block
back, but those of a recording, decoded at once in the plugin's thread,
which waits for them. A message's time offset, ``dt_s``, is its start
against the slot's by the computer's clock as the radio read the
samples, which the tab shows (plugins.md, FT8 and WSPR's tab): their
median over the latest two minutes, once five have been decoded, is the
clock's offset (``Ft8Decoder.offset_s``), by which the next slots are
moved, their signals sought ``search_s`` on either side of the slot's
start so moved, never written to the computer's clock.

Each message decoded gives a message, its line as WSJT-X writes its band
activity for FT8 and FT4 (``ft8_line``) and as wsprd writes its spots for WSPR
(``wspr_line``), with its mode, dial, audio frequency, signal-to-noise
ratio in 2,500 Hz and time offset; and the entity of the station that
sent it, by its call sign, every mode together: its mode, band
(``band_of``), or its dial outside every band, its latest message and
level, a WSPR beacon's power, its count of decodes, counted on through
new settings until the plugin stops (``carry``), and its locator, once a
message carries one, its position at the square's centre, and its
distance and bearing from the antenna, once its position is set, with
the great circle from the antenna to it (``GEOMETRY_FIELD``); its map's
shape, FT8's dot, FT4's square or WSPR's diamond (``SHAPES``), in its band's colour
(``band_colour``). A station leaves after an hour without a message
(``STATION_S``); a message whose sender is a hash not heard in full, or
that names none, free text or telemetry, gives no station.

Its saved journal (plugins.md, FT8 and WSPR's journal and outputs, pull
request 6a) is a file per mode, as WSJT-X keeps them, each line holding
its time, without the common head (the core's ``WSJTX``): FT8's and FT4's
lines as WSJT-X writes its ALL.TXT, together in one file
(``all_txt_line``), and WSPR's as wsprd writes
its ALL_WSPR.TXT, its first seven columns, those that Radiolack's
decoder measures (``all_wspr_line``), each made at its mode's first
message, the layouts read in WSJT-X's sources at the commit that
``WSJTX_COMMIT`` names, as facts, none of its code copied. Its local
output JSON, on port 8438 (``JSON_PORT``), gives a line per message, an
object of the fields that WSJT-X's network messages Decode, FT8's and
FT4's, and WSPRDecode name, in its own names (``json_line``). Its local output
WSJT-X (UDP), pull request 6b, sends those network messages themselves
to port 2237 of 127.0.0.1 (``WSJTX_PORT``), where GridTracker, JTAlert
and other readers of WSJT-X listen (plugins/wsjtx.py), each message
handed to the outputs as a ``Heard``, its JSON line and its ``spot``;
what they send back to transmit is refused.

Its band hopping (plugins.md, FT8 and WSPR's band hopping, pull request
7), Follow WSPR's band hopping, moves a receiver reserved for it, and
that alone: Reserved is refused while the box is off. The receiver
follows WSPR's coordinated schedule, the band of each two minutes of
UTC, among the bands ticked, a box each (``HOPPING_BANDS``, ``hops``):
centred ``RESERVED_OFFSET_HZ`` below the band's WSPR dial, its FT8, FT4
and WSPR channels above it, clear of its DC and image, at the first of
``RESERVED_RATES_HZ`` that it takes. It moves ``HOP_LEAD_S`` before each
even minute, after the WSPR slot that ends and before the slots that
begin, FT8's and FT4's last slots of the two minutes lost: a slot begun on another
band is never decoded. A band unticked, or 60 m, outside the band
plans, keeps the receiver on the band before; one that the receiver
refuses too, which the plugins state says (host.py).

Its transmit functions, QSO (pull request 8a, plugins/ft8send.py), FT8's
or FT4's (9c), and WSPR beacon (8b, plugins/wsprsend.py), are declared
with their settings' defaults and shown greyed: Radiolack does not
transmit. An FT8 or FT4 CQ heard from a standard call sign carries its
sender as ``reply``, so that the journal's Reply opens why it is off.
"""

from __future__ import annotations

import json
import logging
import math
import re
import statistics
import threading
import time
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any

import numpy as np

from . import ft4, ft8, ft8_message, ft8send, maidenhead, wspr, wsjtx, wsprsend
from .core import (GEOMETRY_FIELD, GEOMETRY_POINTS_MAX, UDP, WSJTX, Block, ChannelInput, Hop, LocalOutput, Output,
                   Plugin, Reservation, Setting, TransmitFunction, Value)
from ..sky import Sky

log = logging.getLogger(__name__)

ID = "ft8"
NAME = "FT8, FT4 and WSPR"
FT8, FT4, WSPR = "FT8", "FT4", "WSPR"
MODES = (FT8, FT4, WSPR)
RATE_HZ = 12_000.0
RATE_TOLERANCE = 1e-6           # the channel's rate, as the core computes it, this close to 12 kS/s
AUDIO_CENTRE_HZ = 1_500.0       # the channel's centre above its dial: USB's audio from 100 to 3,100 Hz
WIDTH_HZ = 3_200.0
STATION_S = 3600.0              # a station leaves after an hour without a message
JSON_PORT = 8438                # the JSON output's, beside the pagers' 8436 and 8437
WSJTX_PORT = 2237               # WSJT-X (UDP)'s, where WSJT-X sends and its readers listen by default
# The saved journal's files, by their names: FT8's and FT4's lines in one, as WSJT-X's ALL.TXT, WSPR's in the other.
JOURNAL_PARTS = ("ft8", "wspr")
PARTS = {FT8: "ft8", FT4: "ft8", WSPR: "wspr"}
# The commit of WSJT-X's sources (github.com/WSJTX/wsjtx) whose mainwindow.cpp, write_all, wsprd.c and
# Network/NetworkMessage.hpp give the layouts of ALL.TXT, ALL_WSPR.TXT and its network messages.
WSJTX_COMMIT = "967c85a6119110788b0df3782cf796485b2cee14"

TURN = np.exp(2j * np.pi * AUDIO_CENTRE_HZ / RATE_HZ * np.arange(8))    # the channel's centre into the audio's

# The clock (module docstring): the least lateness of the blocks over this much audio moves a stream's time; a move
# beyond TOLERANCE_S, the clock having been set, finds the slots again.
FOLLOW_S = 2.0
TOLERANCE_S = 0.5
GAP_S = 3.0                     # what is missing is replaced with silence up to this long; more starts again
HOLE_S = 0.02                   # a recording's block later than the count says by more than this follows a hole
LEAD_S = 0.5                    # a slot is decoded when its audio starts this long before its signals at least
STREAM_S = 300.0                # a channel's audio let go after this long without a block
MAX_WAITING = 24                # the slots waiting to be decoded, at most
LOG_EVERY_S = 60.0
OFFSET_S = 120.0                # the clock's offset, the median of the time offsets decoded over this long,
OFFSET_COUNT = 5                # once this many have been,
OFFSETS_MAX = 1_000             # of these latest at most


@dataclass(frozen=True)
class Slot:
    """A mode's slots: their period and their signals' start in each, in
    seconds, the time searched on either side of that start, and the
    audio that a slot's decoding takes, in samples, from ``search_s``
    before it."""

    period_s: float
    start_s: float
    search_s: float
    samples: int

    def first(self, t0_s: float) -> float:
        """The time of the first sample that slot ``t0_s`` takes."""
        return t0_s + self.start_s - self.search_s


SLOTS = {
    FT8: Slot(ft8.SLOT_S, ft8.START_S, ft8.SEARCH_S, ft8.audio_samples()),
    FT4: Slot(ft4.SLOT_S, ft4.START_S, ft4.SEARCH_S, ft4.audio_samples()),
    WSPR: Slot(120.0, wspr.START_S, wspr.SEARCH_S,
               int(round((2 * wspr.SEARCH_S + wspr.SYMBOLS * wspr.SYMBOL_S + 1.0) * RATE_HZ))),
}

# The amateur bands of the dial frequencies, wide enough for every region's: their edges in Hz and names.
BANDS = (
    (1_800_000, 2_000_000, "160 m"), (3_500_000, 4_000_000, "80 m"), (5_250_000, 5_450_000, "60 m"),
    (7_000_000, 7_300_000, "40 m"), (10_100_000, 10_150_000, "30 m"), (14_000_000, 14_350_000, "20 m"),
    (18_068_000, 18_168_000, "17 m"), (21_000_000, 21_450_000, "15 m"), (24_890_000, 24_990_000, "12 m"),
    (28_000_000, 29_700_000, "10 m"), (50_000_000, 54_000_000, "6 m"), (70_000_000, 70_500_000, "4 m"),
    (144_000_000, 148_000_000, "2 m"), (219_000_000, 225_000_000, "1.25 m"), (420_000_000, 450_000_000, "70 cm"),
)


# The map's look of a station (web/shapes.js): FT8's a dot, FT4's a square, WSPR's a diamond, in its band's colour.
SHAPES = {FT8: "point", FT4: "square", WSPR: "diamond"}


def band_colour(band: str) -> str:
    """The colour that the map draws a band's stations in, by its name in
    web/shapes.js: "band-20m" for 20 m."""
    return "band-" + band.replace(" ", "").replace(".", "_")


def mode_of(name: str) -> str | None:
    """The mode that a known frequency's name says, FT8, FT4 or WSPR, as a
    word of it; None for any other."""
    words = set(re.findall(r"[A-Z0-9]+", name.upper()))
    return next((mode for mode in (WSPR, FT4, FT8) if mode in words), None)


def band_of(dial_hz: float) -> str | None:
    """The amateur band that holds ``dial_hz``, by its name, or None."""
    return next((name for low, high, name in BANDS if low <= dial_hz <= high), None)


def ft8_line(t0_s: float, decode: ft8.Decode, mode: str = FT8) -> str:
    """An FT8 or FT4 message as WSJT-X writes it in its band activity: the
    slot's time in UTC, HHMMSS, the SNR, the time offset, tone 0's audio
    frequency, the mode's character, a tilde for FT8 and a plus for FT4,
    and the message, ``120430 -12  0.4 1234 ~  CQ Q1ABC HM73``."""
    stamp = datetime.fromtimestamp(t0_s, timezone.utc).strftime("%H%M%S")
    return f"{stamp} {decode.snr_db:3d} {decode.dt_s:4.1f} {int(round(decode.frequency_hz)):4d} " \
           f"{wsjtx.MODE_CHARACTERS[mode]}  {decode.message.text}"


def wspr_line(t0_s: float, dial_hz: float, decode: wspr.Decode) -> str:
    """A WSPR message as wsprd writes its spots: the even minute in UTC,
    HHMM, the SNR, the time offset, the frequency in MHz, the drift and
    the message, ``1204 -24  0.7  14.097138  -1  Q7WS HJ40 37``."""
    stamp = datetime.fromtimestamp(t0_s, timezone.utc).strftime("%H%M")
    return f"{stamp} {decode.snr_db:3d} {decode.dt_s:4.1f} {(dial_hz + decode.frequency_hz) / 1e6:10.6f} " \
           f"{int(round(decode.drift_hz)):3d}  {decode.message.text}"


def all_txt_line(t0_s: float, dial_hz: float, decode: ft8.Decode, mode: str = FT8) -> str:
    """An FT8 or FT4 message as WSJT-X writes it in its ALL.TXT: the slot's
    start in UTC, YYMMDD_HHMMSS, its seconds whole, the dial in MHz to the
    kilohertz, Rx, the mode padded to six characters, the SNR, the time
    offset, tone 0's audio frequency and the message,
    ``231221_120430    14.074 Rx FT8    -12  0.4 1234 CQ Q1ABC HM73``."""
    stamp = datetime.fromtimestamp(t0_s, timezone.utc).strftime("%y%m%d_%H%M%S")
    return (f"{stamp}{dial_hz / 1e6:10.3f} Rx {mode:<6s} {decode.snr_db:3d} {decode.dt_s:4.1f} "
            f"{int(round(decode.frequency_hz)):4d} {decode.message.text}").strip()


def all_wspr_line(t0_s: float, dial_hz: float, decode: wspr.Decode) -> str:
    """A WSPR message as wsprd writes it in its ALL_WSPR.TXT, its first
    seven columns: the even minute in UTC, YYMMDD HHMM, the SNR, the time
    offset, the frequency in MHz to the decihertz, the message padded to
    22 characters and the drift, ``231221 1204 -24  0.70  14.0971380
    Q7WS HJ40 37           -1``; the decoder's own figures that wsprd
    writes after them, which Radiolack's decoder does not measure, left
    out."""
    stamp = datetime.fromtimestamp(t0_s, timezone.utc).strftime("%y%m%d %H%M")
    return (f"{stamp} {decode.snr_db:3d} {decode.dt_s:5.2f} {(dial_hz + decode.frequency_hz) / 1e6:11.7f}  "
            f"{decode.message.text:<22s} {int(round(decode.drift_hz)):2d}")


def json_line(mode: str, t0_s: float, dial_hz: float, decode: Any) -> str:
    """A message's line of the JSON output: one JSON object, its slot's
    ``time`` first, in UTC, ISO 8601 to the millisecond, its ``mode`` and
    ``dial_hz``, then the fields of WSJT-X's network message, Decode's for
    FT8 and FT4, ``snr``, ``delta_time_s``, ``delta_frequency_hz`` and
    ``message``, or WSPRDecode's for WSPR, ``snr``, ``delta_time_s``,
    ``frequency_hz``, ``drift_hz``, ``callsign``, ``grid`` and
    ``power_dbm``, a field that the message does not carry empty."""
    line: dict[str, Any] = {"time": datetime.fromtimestamp(t0_s, timezone.utc).isoformat(timespec="milliseconds")
                            .replace("+00:00", "Z"), "mode": mode, "dial_hz": int(dial_hz),
                            "snr": int(decode.snr_db), "delta_time_s": round(float(decode.dt_s), 2)}
    if mode != WSPR:
        line.update({"delta_frequency_hz": int(round(decode.frequency_hz)), "message": decode.message.text})
    else:
        line.update({"frequency_hz": int(round(dial_hz + decode.frequency_hz)),
                     "drift_hz": int(round(decode.drift_hz)), "callsign": decode.message.call,
                     "grid": decode.message.locator or "", "power_dbm": int(decode.message.dbm)})
    return json.dumps(line)


@dataclass(frozen=True)
class Heard:
    """A message as the local outputs take it: its JSON output's ``line``
    and its ``spot``, which WSJT-X (UDP) sends as Decode or WSPRDecode."""

    line: str
    spot: wsjtx.Spot


def spot(mode: str, t0_s: float, dial_hz: int, decode: Any, recorded: bool = False) -> wsjtx.Spot:
    """A message's spot for WSJT-X (UDP): its mode, slot, dial and
    figures, and for WSPR its call sign, locator, power and drift."""
    message = decode.message
    if mode != WSPR:
        return wsjtx.Spot(mode, t0_s, int(dial_hz), int(decode.snr_db), float(decode.dt_s),
                          float(decode.frequency_hz), message.text, recorded=recorded)
    return wsjtx.Spot(mode, t0_s, int(dial_hz), int(decode.snr_db), float(decode.dt_s), float(decode.frequency_hz),
                      message.text, call=message.call, locator=message.locator or "", dbm=int(message.dbm),
                      drift_hz=float(decode.drift_hz), recorded=recorded)


def json_lines(frames: Sequence[Heard]) -> bytes:
    """The JSON output's bytes of a block's messages: a line each."""
    return "".join(f"{frame.line}\n" for frame in frames).encode()


def wsjtx_session(radio: int) -> wsjtx.Session:
    """WSJT-X (UDP)'s session on ``radio``: what it sends and reads."""
    return wsjtx.Session(radio, ID)


def sender(call: str) -> str | None:
    """A message's sender's call sign as its station's key, a hash heard in
    full without its angle brackets; None for a hash not heard, a token or
    an empty field."""
    if call.startswith("<") and call.endswith(">"):
        call = call[1:-1]
    if not call or call == "..." or call in ("CQ", "DE", "QRZ") or not re.fullmatch(r"[A-Z0-9/]{3,11}", call):
        return None
    return call


class _Stream:
    """A channel's audio against the clock (module docstring): its
    samples, the time of the first, and each mode's next slot."""

    def __init__(self) -> None:
        self.audio = np.zeros(0, np.float32)
        self.start_s: float | None = None
        self.turn = 0                       # the channel's samples taken so far, modulo the turn's 8
        self.fed_s = -math.inf              # when the latest block came, by its time
        self.missed_s = 0.0                 # the VFO's blocks since, which went to another dial's stream
        self.least_s = math.inf             # the least lateness of the latest blocks,
        self.followed = 0                   # over this many samples
        self.next: dict[str, float] = {}    # each mode's next slot, by its start

    @property
    def end_s(self) -> float:
        assert self.start_s is not None
        return self.start_s + len(self.audio) / RATE_HZ

    def add(self, samples: np.ndarray, end_s: float, lost_s: float = 0.0, recorded: bool = False) -> None:
        """A block's channel, complex at 12 kS/s, whose last sample came at
        ``end_s``, as USB's audio, ``lost_s`` missing before it; a
        ``recorded`` one's time is exact, and tells what is missing."""
        turns = np.resize(np.roll(TURN, -self.turn), len(samples))
        self.turn = (self.turn + len(samples)) % len(TURN)
        audio = (np.asarray(samples, np.complex64) * turns).real.astype(np.float32)
        self.fed_s = end_s
        lost_s, self.missed_s = lost_s + self.missed_s, 0.0
        if recorded and self.start_s is not None:
            late_s = end_s - self.end_s - len(audio) / RATE_HZ
            lost_s = late_s if late_s > HOLE_S else 0.0
        if self.start_s is None or lost_s > GAP_S:
            self._begin(audio, end_s)
            return
        self.audio = np.concatenate([self.audio, np.zeros(round(lost_s * RATE_HZ), np.float32), audio])
        self._follow(audio, end_s)

    def _begin(self, audio: np.ndarray, end_s: float) -> None:
        """Start again from a block's ``audio``, which ends at ``end_s``."""
        self.audio, self.start_s, self.next = audio, end_s - len(audio) / RATE_HZ, {}
        self.least_s, self.followed = math.inf, 0

    def _follow(self, audio: np.ndarray, end_s: float) -> None:
        """The stream's time follows the clock, by the time ``end_s`` of the
        latest block, whose ``audio`` ends the stream's (module docstring)."""
        assert self.start_s is not None
        late_s = end_s - self.end_s
        self.least_s, self.followed = min(self.least_s, late_s), self.followed + len(audio)
        if late_s >= 0 and self.followed < FOLLOW_S * RATE_HZ:
            return
        move_s, self.least_s, self.followed = self.least_s, math.inf, 0
        if move_s > GAP_S:
            self._begin(audio, end_s)       # the clock set forward, or as long without a sample, the computer asleep
            return
        self.start_s += move_s
        if abs(move_s) > TOLERANCE_S:
            self.next = {}

    def slots(self, modes: Sequence[str], offset_s: float = 0.0) -> list[tuple[str, float, np.ndarray]]:
        """The slots of ``modes`` whose audio is whole, each its mode, start
        and audio, their signals sought ``offset_s`` after the slot's start
        by the clock, letting go of the audio that no slot takes any more."""
        assert self.start_s is not None
        ready = []
        for mode in modes:
            slot = SLOTS[mode]
            if mode not in self.next:
                # The first slot whose signals start LEAD_S after the audio at least.
                ahead_s = self.start_s - slot.start_s - offset_s + LEAD_S
                self.next[mode] = math.ceil(ahead_s / slot.period_s) * slot.period_s
            while self.end_s >= (first := slot.first(self.next[mode]) + offset_s) + slot.samples / RATE_HZ:
                at = int(round((first - self.start_s) * RATE_HZ))
                audio = self.audio[max(at, 0):at + slot.samples]
                if at < 0:
                    audio = np.concatenate([np.zeros(-at, np.float32), audio])
                ready.append((mode, self.next[mode], audio))
                self.next[mode] += slot.period_s
        for mode in list(self.next):
            if mode not in modes:
                del self.next[mode]
        kept = min((SLOTS[mode].first(t0) + offset_s for mode, t0 in self.next.items()), default=self.end_s)
        drop = int((kept - self.start_s) * RATE_HZ)
        if drop > 0:
            self.audio = self.audio[drop:]
            self.start_s += drop / RATE_HZ
        return ready


@dataclass
class _Job:
    """A slot to decode: its mode, its channel's dial, its start, its
    audio, the clock's offset by which its signals were sought, and
    whether it comes from a recording."""

    mode: str
    dial_hz: int
    t0_s: float
    audio: np.ndarray
    offset_s: float = 0.0
    recorded: bool = False


@dataclass
class _Done:
    """A slot decoded: its job and its messages."""

    job: _Job
    decodes: list[Any] = field(default_factory=list)


class _Work:
    """The slots decoded one after another in a thread of their own, the
    call signs heard kept by their hashes, FT8's and FT4's together, as
    they share their messages, and WSPR's; what each gives, until taken. ``cancel`` asks it to end soon."""

    def __init__(self, clock: Any = time.monotonic) -> None:
        self._lock = threading.Lock()
        self._decoding = threading.Lock()       # one slot at a time, in the thread or in the plugin's
        self._jobs: deque[_Job] = deque()
        self._done: list[_Done] = []
        self._thread: threading.Thread | None = None
        self._cancelled = threading.Event()
        self._ft8 = ft8.Decoder()
        self._decoders = {FT8: self._ft8, FT4: ft4.Decoder(self._ft8.hashes), WSPR: wspr.Decoder()}
        self._clock = clock
        self.dropped = 0                        # the slots let go since the latest line logged
        self._logged_s = -math.inf

    def add(self, job: _Job) -> None:
        with self._lock:
            if self._cancelled.is_set():
                return
            self._jobs.append(job)
            if len(self._jobs) > MAX_WAITING:
                self._jobs.popleft()
                self.dropped += 1
                if self._clock() - self._logged_s >= LOG_EVERY_S:
                    log.warning("%s: %d slots left undecoded, the processor behind", NAME, self.dropped)
                    self._logged_s, self.dropped = self._clock(), 0
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="ft8-decode", daemon=True)
                self._thread.start()

    def decode(self, job: _Job) -> _Done:
        """A slot's messages, decoded here."""
        with self._decoding:
            return _Done(job, list(self._decoders[job.mode].decode(job.audio)))

    def take(self) -> list[_Done]:
        with self._lock:
            done, self._done = self._done, []
            return done

    def cancel(self) -> None:
        self._cancelled.set()
        with self._lock:
            self._jobs.clear()

    def _run(self) -> None:
        while True:
            with self._lock:
                if not self._jobs or self._cancelled.is_set():
                    self._thread = None
                    return
                job = self._jobs.popleft()
            try:
                done = self.decode(job)
            except Exception:       # one slot lost, the others decoded: logged as the core logs a decoder's
                log.exception("%s: a slot could not be decoded", NAME)
                continue
            with self._lock:
                if not self._cancelled.is_set():
                    self._done.append(done)


class Ft8Decoder:
    """The plugin's decoder (module docstring): each channel's audio, the
    slots decoded and the stations counted while they stay."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        if abs(rate_hz / RATE_HZ - 1) > RATE_TOLERANCE:
            raise ValueError(f"its channels come at {rate_hz:g} Hz rather than {RATE_HZ:g} Hz")
        self._modes = ticked(settings)
        self._streams: dict[tuple[int, tuple[str, ...]], _Stream] = {}    # by dial and modes
        self._work = _Work()
        self._heard: dict[str, tuple[int, float]] = {}      # each station's decodes and its latest's time
        self._done_now: list[_Done] = []                    # a recording's slots, decoded in the block
        self._offsets: deque[tuple[float, float]] = deque(maxlen=OFFSETS_MAX)   # each message's time and dt

    def carry(self, previous: Ft8Decoder) -> None:
        """Go on from ``previous``, which new settings replaced while the
        plugin runs (the core's ``Decoder``): its channels' audio, its slots
        waiting, its stations' counts and the clock's offset."""
        self._streams, self._work, self._heard = previous._streams, previous._work, dict(previous._heard)
        self._offsets = previous._offsets

    def cancel(self) -> None:
        self._work.cancel()

    def finish(self) -> Output | None:
        """The slots decoded since the latest block, without waiting for
        those under way."""
        return self._output(self._work.take(), None, time.time())

    def process(self, block: Block) -> Output | None:
        labelled = block.channel is not None and block.channel.label in MODES
        modes = tuple(mode for mode in self._modes if not labelled or mode == block.channel.label)
        dial_hz = round(block.frequency_hz - AUDIO_CENTRE_HZ)
        stream = self._streams.setdefault((dial_hz, modes), _Stream())
        if block.channel is None:
            for other in self._streams.values():
                if other is not stream:
                    other.missed_s += block.lost_s + len(block.samples) / RATE_HZ
        stream.add(block.samples, block.time_s, block.lost_s, block.recorded)
        offset_s = self.offset_s(block.time_s)
        for mode, t0_s, audio in stream.slots(modes, offset_s):
            job = _Job(mode, dial_hz, t0_s, audio, offset_s, block.recorded)
            if block.recorded:
                # A recording waits for its decoding, which loses none of its slots.
                self._done_now.append(self._work.decode(job))
            else:
                self._work.add(job)
        for key in [key for key, kept in self._streams.items() if kept.fed_s < block.time_s - STREAM_S]:
            del self._streams[key]
        done, self._done_now = self._work.take() + self._done_now, []
        antenna = block.context.position if isinstance(block.context, Sky) else None
        return self._output(done, antenna, block.time_s)

    def offset_s(self, time_s: float) -> float:
        """The clock's offset at ``time_s``: the median of the time
        offsets decoded over the latest ``OFFSET_S``, once ``OFFSET_COUNT``
        have been, else none."""
        while self._offsets and self._offsets[0][0] < time_s - OFFSET_S:
            self._offsets.popleft()
        if len(self._offsets) < OFFSET_COUNT:
            return 0.0
        return statistics.median(dt_s for _, dt_s in self._offsets)

    def _output(self, done: list[_Done], antenna: tuple[float, float] | None, time_s: float) -> Output | None:
        if not done:
            return None
        self._heard = {key: kept for key, kept in self._heard.items() if kept[1] > time_s - STATION_S}
        output = Output()
        for finished in sorted(done, key=lambda each: (each.job.t0_s, each.job.dial_hz)):
            job = finished.job
            for decode in sorted(finished.decodes, key=lambda each: each.frequency_hz):
                self._message(output, job, decode, antenna, time_s)
        return output if output.messages else None

    def _message(self, output: Output, job: _Job, decode: Any, antenna: tuple[float, float] | None,
                 time_s: float) -> None:
        """A decode's message, and its sender's entity."""
        message = decode.message
        # Its time offset against the slot's start by the clock, whatever offset its signals were sought at.
        decode = replace(decode, dt_s=float(decode.dt_s) + job.offset_s)
        self._offsets.append((time_s, decode.dt_s))
        output.frames.append(Heard(json_line(job.mode, job.t0_s, job.dial_hz, decode),
                                   spot(job.mode, job.t0_s, job.dial_hz, decode, job.recorded)))
        fields: dict[str, Any] = {"mode": job.mode, "dial_hz": job.dial_hz,
                                  "audio_hz": round(float(decode.frequency_hz), 1),
                                  "snr_db": int(decode.snr_db), "dt_s": round(float(decode.dt_s), 2),
                                  "message": message.text}
        band = band_of(job.dial_hz)
        if band is not None:
            fields["band"] = band
        if job.mode != WSPR:
            output.journal.append((job.t0_s, all_txt_line(job.t0_s, job.dial_hz, decode, job.mode), PARTS[job.mode]))
            says = ft8_line(job.t0_s, decode, job.mode)
            call = sender(message.de) if message.kind in (ft8_message.STANDARD, ft8_message.NONSTANDARD) else None
            locator = message.locator
        else:
            output.journal.append((job.t0_s, all_wspr_line(job.t0_s, job.dial_hz, decode), PARTS[WSPR]))
            says = wspr_line(job.t0_s, job.dial_hz, decode)
            call, locator = sender(message.call), message.locator
            fields.update({"power_dbm": int(message.dbm), "drift_hz": round(float(decode.drift_hz), 1)})
        if call is not None:
            fields["callsign"] = call
        output.messages.append({"says": says, **fields, **({"reply": call} if _answerable(job.mode, message) else {})})
        if call is None:
            return
        count = self._heard.get(call, (0, time_s))[0] + 1
        self._heard[call] = (count, time_s)
        # The station's latest: its message's own figures, the audio's frequency, time offset and drift, stay in
        # its line. Its band names where it was heard, its dial when no band holds it; a WSPR beacon's power.
        entity: dict[str, Any] = {"callsign": call, "mode": job.mode, "snr_db": fields["snr_db"],
                                  "message": message.text, "decodes": count, "shape": SHAPES[job.mode]}
        if band is not None:
            entity.update({"band": band, "colour": band_colour(band)})
        else:
            entity["dial_hz"] = job.dial_hz
        if job.mode == WSPR:
            entity["power_dbm"] = fields["power_dbm"]
        cleared = output.cleared.setdefault(call, [])
        for name in ("band", "colour", "dial_hz", "power_dbm"):
            if name in entity and name in cleared:
                cleared.remove(name)
            elif name not in entity and name not in cleared:
                cleared.append(name)
        if locator is not None and maidenhead.valid(locator):
            position = maidenhead.position(locator)
            entity.update({"locator": locator, "latitude": round(position[0], 5),
                           "longitude": round(position[1], 5)})
            if antenna is not None:
                entity.update({"distance_km": round(maidenhead.distance_km(antenna, position), 1),
                               "bearing_deg": round(maidenhead.bearing_deg(antenna, position), 1),
                               # The great circle from the antenna, which the map draws in the band's colour.
                               GEOMETRY_FIELD: [{"kind": "line", "points": maidenhead.great_circle(
                                   antenna, position, GEOMETRY_POINTS_MAX)}]})
        output.entities.setdefault(call, {}).update(entity)


def _channels(settings: Mapping[str, Value], planned: Sequence[tuple[int, str]]) -> tuple[ChannelInput, ...]:
    """Its channels, Listen's "Its channels": the band plan's dial
    frequencies that name the plugin, of the modes ticked, each labelled by
    its mode."""
    modes = ticked(settings)
    channels: dict[int, ChannelInput] = {}
    for dial_hz, name in planned:
        mode = mode_of(name)
        if mode in modes and dial_hz not in channels:
            channels[dial_hz] = ChannelInput(dial_hz + AUDIO_CENTRE_HZ, WIDTH_HZ, RATE_HZ, label=mode)
    return tuple(channels.values())


def _vfo_channel(settings: Mapping[str, Value]) -> ChannelInput:
    """The VFO's channel, Listen's "The VFO": the VFO taken as a dial."""
    return ChannelInput(AUDIO_CENTRE_HZ, WIDTH_HZ, RATE_HZ)


LISTEN = Setting("listen", "Listen", "choice", "channels",
                 options=(("channels", "Its channels"), ("vfo", "The VFO")))
FT8_SETTING = Setting("ft8", "FT8", "bool", True)
FT4_SETTING = Setting("ft4", "FT4", "bool", True)
WSPR_SETTING = Setting("wspr", "WSPR", "bool", True)
MODE_SETTINGS = ((FT8, FT8_SETTING), (FT4, FT4_SETTING), (WSPR, WSPR_SETTING))


def ticked(settings: Mapping[str, Value]) -> tuple[str, ...]:
    """The modes whose boxes are ticked, in ``MODES``' order."""
    return tuple(mode for mode, setting in MODE_SETTINGS if bool(settings.get(setting.key, setting.default)))


# WSPR's coordinated band hopping, the band of each two minutes of UTC, (minute mod 20) div 2 among these ten, as
# WSJT-X's WSPR/WsprTxScheduler.cpp (next_hopping_band) and WSPR/WSPRBandHopping.cpp (coordinated_bands) give it at
# WSJTX_COMMIT, a fact; each with its WSPR dial, as the four band plans name it, 60 m none, outside them.
HOPPING_BANDS = (("160 m", 1_836_600), ("80 m", 3_568_600), ("60 m", None), ("40 m", 7_038_600),
                 ("30 m", 10_138_700), ("20 m", 14_095_600), ("17 m", 18_104_600), ("15 m", 21_094_600),
                 ("12 m", 24_924_600), ("10 m", 28_124_600))
HOPPING_S = 120.0
# The receiver moves this long before each even minute: after the WSPR slot that ends, its audio 115.1 s after the
# slot's start, and before the FT8, FT4 and WSPR slots that begin, theirs from 2 s before it at most.
HOP_LEAD_S = 3.5
# The rates of a receiver reserved for it, the lowest it takes first, as AIS's (ais.py): an RTL-SDR's 1.024 MS/s,
# then those that other receivers start at.
RESERVED_RATES_HZ = (1_024_000.0, 1_200_000.0, 1_400_000.0, 1_800_000.0, 2_000_000.0, 2_048_000.0, 2_400_000.0,
                     2_500_000.0, 3_000_000.0, 6_000_000.0)
# How far below the band's WSPR dial the receiver is centred: every FT8, FT4 and WSPR dial of a band in the band
# plans lies from 51 kHz below the WSPR dial to 56 kHz above it, 10 m's FT4, so their channels stand above the DC,
# their images below, within the analogue bandwidth asked, which reaches RESERVED_ABOVE_HZ above the WSPR dial on
# either side of the centre.
RESERVED_OFFSET_HZ = 100_000.0
RESERVED_ABOVE_HZ = 60_000.0
HOPPING = Setting("hopping", "Follow WSPR's band hopping", "bool", False, group="Band hopping")
def _band_key(name: str) -> str:
    """A band's box's key, "hop_20m" for 20 m."""
    return "hop_" + name.replace(" ", "")


BAND_SETTINGS = tuple(Setting(_band_key(name), name, "bool", True, group="Band hopping")
                      for name, dial_hz in HOPPING_BANDS if dial_hz is not None)
NOT_HOPPING = f"{NAME} cannot reserve the receiver: tick {HOPPING.name} first"


def _reservation_of(band: int) -> Reservation:
    """Where a receiver reserved for it tunes for ``HOPPING_BANDS``'s
    ``band``."""
    name, dial_hz = HOPPING_BANDS[band]
    assert dial_hz is not None
    return Reservation(dial_hz - RESERVED_OFFSET_HZ, RESERVED_RATES_HZ, 2 * (RESERVED_OFFSET_HZ + RESERVED_ABOVE_HZ),
                       label=name)


def hops(settings: Mapping[str, Value], now_s: float) -> Hop:
    """Where a receiver reserved for it tunes at ``now_s``, as
    ``time.time()``, and next: the band of the two minutes that begin
    within ``HOP_LEAD_S``, or else the latest band ticked before it, and
    the next band ticked with its slots' start; raises ValueError, saying
    why, while Follow WSPR's band hopping is off or no band is ticked."""
    if not bool(settings.get(HOPPING.key, HOPPING.default)):
        raise ValueError(NOT_HOPPING)
    ticked = {band for band, (name, dial_hz) in enumerate(HOPPING_BANDS) if dial_hz is not None
              and bool(settings.get(_band_key(name), True))}
    if not ticked:
        raise ValueError(f"{NAME} cannot reserve the receiver: tick a band of the band hopping first")
    count = len(HOPPING_BANDS)
    slot = math.floor((now_s + HOP_LEAD_S) / HOPPING_S)
    now = next((slot - back) % count for back in range(count) if (slot - back) % count in ticked)
    ahead = next(ahead for ahead in range(1, count + 1) if (slot + ahead) % count in ticked)
    if (slot + ahead) % count == now:
        return Hop(_reservation_of(now))
    return Hop(_reservation_of(now), _reservation_of((slot + ahead) % count), (slot + ahead) * HOPPING_S)


def _answerable(mode: str, message: Any) -> bool:
    """Whether a message is an FT8 or FT4 CQ from a standard call sign,
    which QSO's Reply would answer, in its mode."""
    if mode == WSPR or message.kind != ft8_message.STANDARD or not message.to.startswith("CQ"):
        return False
    try:
        ft8send.checked_call(message.de)
    except ValueError:
        return False
    return True


QSO = ft8send.SETTINGS
BEACON = wsprsend.SETTINGS
TRANSMIT = (TransmitFunction(
    ft8send.ID, "QSO", "FT8's or FT4's six standard messages: Call CQ, or Reply on a CQ in the journal, "
                       "then Auto Seq",
    settings=(("Mode", QSO.mode),
              ("Messages", "CQ, answer, report, R and report, RR73, 73"),
              ("Audio frequency", f"{QSO.audio_hz:g} Hz"),
              ("Slot", "Even" if QSO.slot == ft8send.EVEN else "Odd"),
              ("Auto Seq", "On" if QSO.auto_seq else "Off"),
              ("Stop after", f"{QSO.stop_after_s / 60:g} min"))),
            TransmitFunction(
    wsprsend.ID, "WSPR beacon", "Your call sign, locator and the power announced, on a share of WSPR's slots",
    settings=(("Power announced", f"{BEACON.dbm} dBm: a figure of the message, which sets no transmitter"),
              ("Share of slots", f"{BEACON.share_pct}%"),
              ("Audio frequency", f"{BEACON.audio_hz:g} Hz"),
              ("On the hopping bands", "On" if BEACON.hopping else "Off"))))


def _reservation(settings: Mapping[str, Value]) -> Reservation:
    """Where a receiver reserved for it tunes now (``hops``)."""
    return hops(settings, time.time()).now

PLUGIN = Plugin(
    id=ID, name=NAME, family="open", input="channels", input_setting=LISTEN.key,
    rates=(RATE_HZ * (1 - RATE_TOLERANCE), RATE_HZ * (1 + RATE_TOLERANCE)),
    make=Ft8Decoder, settings=(FT8_SETTING, FT4_SETTING, WSPR_SETTING, LISTEN, HOPPING, *BAND_SETTINGS),
    views=("map", "table", "journal"), channels=_channels, vfo_channel=_vfo_channel, reserve=_reservation, hops=hops,
    entity_s=STATION_S,
    entity_names=("station", "stations"), journal=WSJTX, journal_parts=JOURNAL_PARTS,
    outputs=(LocalOutput("json", "JSON", JSON_PORT, json_lines),
             LocalOutput("wsjtx", "WSJT-X (UDP)", WSJTX_PORT, kind=UDP, session=wsjtx_session)),
    # Shown greyed: Radiolack does not transmit (plugins.md, FT8 and WSPR's transmission, greyed).
    transmit=TRANSMIT,
    # The suggestion (plugins.md, FT8 and WSPR's band plan and suggestion): its channels, every mode, whatever
    # Listen and the boxes said, so that a press on "Decode FT8, FT4 and WSPR" decodes the entry it was on.
    suggested={"": {LISTEN.key: "channels", **{setting.key: True for _, setting in MODE_SETTINGS}}})
