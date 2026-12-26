"""Meteor-M, the eighth plugin (docs/design/plugins.md, Meteor-M, the
eighth plugin, pull request 4a): the images that the Meteor-M weather
satellites send in LRPT on 137 MHz, decoded after each pass from its
channel recorded while it went over, through ``lrpt``'s blocks.

Its input is a channel of the span, ``CHANNEL_WIDTH_HZ`` wide at
``CHANNEL_RATE_HZ``, at its Downlink, 137.900 or 137.100 MHz, or the
receiver reserved for it at the first of ``RESERVED_RATES_HZ`` that it
takes, centred ``RESERVED_OFFSET_HZ`` above the channel, as AIS's is, so that its DC and image stay clear,
for a pass alone: the scheduler's (schedule.py), or one under way that a
client reserves the receiver for, the channel then following the pass's
Doppler (radio.py's ``take_pass``).

During a pass of one of the satellites that the satellites' file lists
with an LRPT downlink at that frequency, above the horizon by the
satellites' sky (``Block.context``), its channel is written to a file of
its own (``Spool``), unlinked in Radiolack's cache folder, so that
nothing stays behind whatever ends it, stopped short of
``recordings.MIN_FREE_BYTES`` free on its disk, a sample that is no
number written as silence (``cleaned``), and as much silence as was lost
before a block (``Block.lost_s``), to the sample, ``SILENCE_MAX_S`` at
most: samples closed up over a loss would cost an 80k pass the 18 s that
its interleaver spans; every ``LOOK_EVERY_S`` the line
that its samples to the fourth power show tells whether a signal is
locked (``lrpt_demod.line_db``) and its level. Of two satellites up at
once on the Downlink, the one whose pass holds the receiver, whose Doppler
the channel follows, is recorded alone (``Sky.held``); without one, the
first to rise keeps its pass until its set, whichever is higher
(``_look``). At the set, the pass is decoded from its start in a thread of
its own (``Decoding``), its progress shown, a new pass meanwhile recorded
then decoded in turn; one that goes wrong gives a message that says so,
and the next ones go on (``decode_or_tell``).
Keep the pass's I/Q records the channel into the recordings folder too,
from the rise to the set, as an interface's Save I/Q would
(``Output.record``), or from when it is ticked until it no longer is.
Between passes it waits, naming the next rise.

The receiver has often left the channel by the set, as a scheduled pass
gives it back then: the core's idle calls (``idle``) end the pass and give
its images wherever the receiver is. One that leaves earlier, given back,
moved or lost, leaves the pass open until its set, for its channel may
come back: it is then decoded from what was recorded.

On an I/Q recording of the folder (``Block.recorded``) it writes every
block, then decodes them once the recording is read whole, in its
``finish``: its images come minutes after the read's end, of its first
20 minutes alone (``MAX_PASS_S``), which it says as it reads on and with
its image (``short``).

Each pass decoded is one picture of several views (``core.Picture``):
its composite, chosen by itself from the channels present (``views``):
EUMETSAT's natural colour, red from channel 3, green from 2 and blue
from 1, or 2, 2 and 1 without channel 3, by day; the thermal infrared,
inverted, the coldest clouds brightest, by night; and each channel in
grey, each stretched from its own histogram. Its label names the
satellite, its fields the satellite, the rate, the channels, its lines
and those lost; Save every pass, on by default, saves each as it ends
(plugins/host.py); a message tells each pass, its rise and its end.
A pass that gives no image gives no picture, and saves nothing.

Each pass is placed on the ground (pull request 5, ``swath``) from its
lines' times and its satellite's orbital elements, those of the pass's
start, or, for a recording, those of the listed satellite highest above
the antenna where the recording's signal shows the most, its name then
the pass's: the
image turned to stand north up for a pass going north, and the offline
map's coastlines and borders drawn into its overlay (``Picture.overlay``),
which the interface draws over every view while Borders is on, and
which its composite's file shows, in ``LINES_RGB``, while Coastlines and
borders is on. A pass that cannot be placed, without its satellite's
elements, the antenna's position for a recording or SGP4, or whose
elements are more than ``TOO_OLD_S`` away, stays as it came, without
lines, and its message says why; one whose elements are more than a week
away (``STALE_S``) is placed roughly, and says so (``elements_days``).

Received only: no transmit function.
"""

from __future__ import annotations

import logging
import math
import os
import tempfile
import threading
import time
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .. import orbits, pngfile, recordings
from ..elements import STALE_S, Elements
from ..orbits import PredictionError
from ..report import unreported
from ..sky import Sky, Tracker
from . import lrpt, lrpt_demod, msumr, swath
from .core import Block, ChannelInput, Live, Output, Picture, Plugin, Reservation, Setting, Value, Waiting

log = logging.getLogger(__name__)

CHANNEL_RATE_HZ = 150_000.0     # the spike's channel: OQPSK's 120 kHz with the Doppler's margin
CHANNEL_WIDTH_HZ = 140_000.0
RATE_TOLERANCE = 1e-6           # the channel's rate, as the core computes it, this close to 150 kS/s
DOWNLINKS_HZ = (137_900_000.0, 137_100_000.0)
# The reserved receiver's rates, 1.024 MS/s first: the channel's filter costs half what it does from 2.4 MS/s
# (plugins.md, Meteor-M's spike's result); centred a quarter of it above the channel, its DC and image clear.
RESERVED_RATES_HZ = (1_024_000.0, 1_200_000.0, 1_400_000.0, 1_800_000.0, 2_000_000.0, 2_048_000.0, 2_400_000.0,
                     2_500_000.0, 3_000_000.0, 6_000_000.0)
RESERVED_OFFSET_HZ = 256_000.0
IMAGES = 20                     # the gallery keeps the latest passes
LOOK_EVERY_S = 5.0              # the satellites' elevations, the lock and the level, this often
LOUDEST = 1e6                   # no signal is louder, a receiver's full scale being 1
PASSES_EVERY_S = 600.0          # the next rise searched again this often
PASSES_HOURS = 24.0
MAX_PASS_S = 1200.0             # a pass's channel written, at most: 20 minutes, above the longest pass
TOO_LONG = "it lasted longer than 20 minutes"   # what is written stopped at MAX_PASS_S (meteortab.js's TOO_LONG)
MIN_PASS_S = 5.0                # shorter, nothing is decoded
SILENCE_MAX_S = 18.0            # in the place of samples lost, at most: the 80k mode's interleaver spans 17.9 s
TIMES_MARGIN_S = 60.0           # a pass's lines' times within its recording's, this margin apart
TOO_OLD_S = 21 * 86_400         # orbital elements further than this from a pass do not place it
STRETCH_PERCENT = (0.5, 99.5)   # each channel's levels stretched between these percentiles of its pixels
CHANNEL_NAMES = {apid: index + 1 for index, apid in enumerate(msumr.IMAGE_APIDS)}
DAY_APIDS = (64, 65, 66)        # channels 1, 2 and 3, visible and near infrared
NIGHT_APIDS = (68, 69, 67)      # the thermal infrared, channel 5 first, then 6 and 4
AUTOMATIC = "auto"
LINES_RGB = (0xF2, 0xB3, 0x3D)  # the saved composite's coastlines and borders: palette.js's SCREEN.amber

DOWNLINK = Setting("downlink", "Downlink", "choice", str(int(DOWNLINKS_HZ[0])),
                   options=tuple((str(int(hz)), f"{hz / 1e6:.3f} MHz") for hz in DOWNLINKS_HZ))
RATE = Setting("rate", "Rate", "choice", AUTOMATIC,
               options=((AUTOMATIC, "Automatic"), *((mode, mode) for mode in lrpt.MODES)))
SAVE_ALL = Setting("save_all", "Save every pass", "bool", True)
KEEP_IQ = Setting("keep_iq", "Keep the pass's I/Q", "bool", False)
LINES = Setting("lines", "Coastlines and borders", "bool", True)


DECODES = threading.Lock()      # held by the one decode of the process: a plugin started again waits for its last one's
DECODES_WAIT_S = 0.5            # how often one that waits looks whether its plugin stopped


class Cancelled(Exception):
    """A decode stopped as its plugin stopped."""


def cache_folder(environ: Mapping[str, str] | None = None) -> Path:
    """Where a pass's channel is written while it goes over: Radiolack's
    cache folder's ``meteor``."""
    environ = os.environ if environ is None else environ
    base = environ.get("XDG_CACHE_HOME", "")
    if base and os.path.isabs(base):
        return Path(base) / "radiolack" / "meteor"
    home = environ.get("HOME")
    return (Path(home) if home else Path.home()) / ".cache" / "radiolack" / "meteor"


@dataclass
class Spool:
    """One pass's channel, written as it comes to a file unlinked at once,
    complex64 at ``rate_hz``: its satellite, its start, the end of its
    latest samples written, later than their length says where the channel
    left meanwhile, its highest elevation seen, and its satellite's
    catalogue number and orbital elements, which place its image; of its
    ``count`` samples, ``silent`` stand for samples lost. Its writes stop
    at ``MAX_PASS_S`` or short of ``recordings.MIN_FREE_BYTES`` free
    (``short``); thread-safe."""

    rate_hz: float
    started_s: float
    satellite: str | None = None
    frequency_hz: float = 0.0
    highest_deg: float | None = None
    number: int | None = None
    elements: Elements | None = None
    folder: Path = field(default_factory=cache_folder)
    count: int = 0
    silent: int = 0
    short: str | None = None
    _jumps: list[tuple[int, float]] = field(default_factory=list, repr=False)   # where the time leapt: count, time
    _lost: float = 0.0      # the fraction of a sample that the silence written still owes, or has in excess
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._file: Any = tempfile.TemporaryFile(dir=self.folder)
        self.ended_s = self.started_s

    @property
    def seconds(self) -> float:
        """How long what came lasts, the silence left out."""
        return (self.count - self.silent) / self.rate_hz

    @property
    def middle_s(self) -> float:
        return (self.started_s + self.ended_s) / 2

    def write(self, samples: np.ndarray, time_s: float | None = None, lost_s: float = 0.0) -> None:
        """Write the samples, the last of them read at ``time_s``, or that
        follow those written before, after as much silence as the seconds
        lost between them, ``lost_s``; what was lost before the first ones
        is none of the pass's."""
        with self._lock:
            if self._file is None or self.short is not None:
                return
            silence = 0
            if self.count:
                self._lost += min(lost_s, SILENCE_MAX_S) * self.rate_hz
                silence = round(self._lost)
                self._lost -= silence
            room = max(0, math.floor(MAX_PASS_S * self.rate_hz) - self.count)
            data = np.concatenate((np.zeros(silence, np.complex64), np.asarray(samples, np.complex64)))[:room]
            if len(data) < silence + len(samples):
                self.short = TOO_LONG
            try:
                info = os.fstatvfs(self._file.fileno())     # its folder may be gone, not the file
                if info.f_bavail * info.f_frsize - data.nbytes < recordings.MIN_FREE_BYTES:
                    self.short = "less than 2 GiB is free on its disk"
                    return
                self._file.write(data.tobytes())
            except OSError as error:
                self.short = f"a disk error ({error.strerror or error})"
                return
            if time_s is not None and abs(time_s - self._time_of(self.count + len(data))) > 1.0:
                self._jumps.append((self.count, time_s - len(data) / self.rate_hz))
            self.count += len(data)
            self.silent += min(silence, len(data))
            self.ended_s = self.ended_s + len(data) / self.rate_hz if time_s is None else time_s

    def _time_of(self, index: float) -> float:
        since, time_s = next((jump for jump in reversed(self._jumps) if jump[0] <= index), (0, self.started_s))
        return time_s + (index - since) / self.rate_hz

    def time_of(self, index: float) -> float:
        """When the sample ``index`` was received, whatever left the
        channel before it."""
        with self._lock:
            return self._time_of(index)

    def samples(self) -> np.ndarray:
        """What was written, read back from the disk."""
        with self._lock:
            if self._file is None or not self.count:
                return np.zeros(0, np.complex64)
            self._file.flush()
            return np.memmap(self._file, np.complex64, "r", shape=(self.count,))

    def close(self) -> None:
        with self._lock:
            if self._file is not None:
                self._file.close()
                self._file = None


@dataclass
class Job:
    spool: Spool
    rate: str               # the Rate setting when its pass ended
    lines: bool = True      # and Coastlines and borders


class Decoding:
    """The passes decoded one after another in a thread of their own,
    started while one waits; what each gives, until taken; ``progress``,
    the share of the one under way. ``cancel`` asks it to end soon."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: deque[Job] = deque()
        self._done: list[tuple[Picture | None, dict[str, Any]]] = []
        self._thread: threading.Thread | None = None
        self._cancelled = threading.Event()
        self.current: Job | None = None
        self.progress = 0.0

    def add(self, job: Job) -> None:
        with self._lock:
            if self._cancelled.is_set():
                job.spool.close()
                return
            self._jobs.append(job)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="meteor-decode", daemon=True)
                self._thread.start()

    @property
    def waiting(self) -> int:
        with self._lock:
            return len(self._jobs)

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._thread is not None or bool(self._done)

    def take(self) -> list[tuple[Picture | None, dict[str, Any]]]:
        with self._lock:
            done, self._done = self._done, []
            return done

    def cancel(self) -> None:
        self._cancelled.set()
        with self._lock:
            for job in self._jobs:
                job.spool.close()
            self._jobs.clear()

    def _tell(self, share: float) -> None:
        if self._cancelled.is_set():
            raise Cancelled
        self.progress = share

    def _run(self) -> None:
        while True:
            with self._lock:
                if not self._jobs or self._cancelled.is_set():
                    self._thread, self.current = None, None
                    return
                job = self.current = self._jobs.popleft()
            self.progress = 0.0
            try:
                done = decode_or_tell(job.spool, job.rate, self._tell, job.lines)
            except Cancelled:
                done = None
            finally:
                job.spool.close()
            if done is not None:
                with self._lock:
                    self._done.append(done)
                    self.current = None     # what the plugin shows once it gives them


def decode_or_tell(spool: Spool, rate: str, tell: Any, lines: bool) -> tuple[Picture | None, dict[str, Any]]:
    """``decode_pass``, whatever goes wrong told by the pass's message, so
    that the plugin and the passes after it go on; ``Cancelled`` alone is
    raised. One at a time: a decode whose plugin stopped ends within some
    ten seconds, and the next one waits for it rather than take as much memory
    beside it."""
    while not DECODES.acquire(timeout=DECODES_WAIT_S):
        tell(0.0)
    try:
        return decode_pass(spool, rate, tell, lines)
    except Cancelled:
        raise
    except Exception as error:
        with unreported():
            log.exception("a Meteor-M pass could not be decoded")
        if isinstance(error, MemoryError):
            why = "not enough memory"
        else:
            why = (error.strerror if isinstance(error, OSError) else None) or type(error).__name__
        return None, {"says": f"{spool.satellite or 'LRPT'}: could not be decoded ({why})", **_base(spool)}
    finally:
        DECODES.release()


def _base(spool: Spool) -> dict[str, Any]:
    """What every message of a pass decoded gives."""
    return {"satellite": spool.satellite, "frequency_hz": spool.frequency_hz, "recorded_s": round(spool.seconds, 1),
            "short": spool.short}


def decode_pass(spool: Spool, rate: str, tell: Any = None,
                lines: bool = True) -> tuple[Picture | None, dict[str, Any]]:
    """A pass's channel into its picture, None without an image, and its
    message; its composite's file drawn with the coastlines and borders
    while ``lines``."""
    name = spool.satellite or "LRPT"
    base = _base(spool)
    if spool.seconds < MIN_PASS_S:
        return None, {"says": f"{name}: {spool.seconds:.0f} s recorded, too short to decode", **base}
    decoded = lrpt.decode(spool.samples(), spool.rate_hz, None if rate == AUTOMATIC else rate, progress=tell)
    found = composite(decoded.channels)
    base.update({"mode": decoded.mode, "frames": decoded.linked.corrected, "frames_failed": decoded.linked.failed})
    if found is None:
        return None, {"says": f"{name}: no image, {decoded.linked.corrected} frames corrected", **base,
                      "lines": 0, "lines_lost": 0}
    placed, why = place(found, spool)
    away_s = _elements_away_s(spool)
    rough = round(away_s / 86_400) if placed is not None and away_s > STALE_S else None
    pixels, views, overlay, mesh = found.rgb, found.greys, None, None
    if placed is not None:
        mesh = placed.mesh(turned=placed.northward())
        try:
            drawn = swath.map_lines()
        except (OSError, ValueError) as error:
            with unreported():
                log.warning("Meteor-M's coastlines and borders are not drawn: %s", error)
        else:
            overlay = placed.lines_mask(drawn.latitude, drawn.longitude, drawn.starts)
        if placed.northward():
            pixels = turned(pixels)
            overlay = None if overlay is None else turned(overlay)
            views = {view: turned(grey) for view, grey in views.items()}
    fields = {**base, "channels": found.channels, "lines": found.lines, "lines_lost": found.lost,
              "complete": not (found.lost or decoded.left_out),
              "elevation_deg": None if spool.highest_deg is None else round(spool.highest_deg, 1),
              "coded": decoded.coded, "placed": placed is not None,
              **({"northbound": placed.northward()} if placed is not None else {"unplaced": why}),
              **({} if rough is None else {"elements_days": rough})}
    label = name.removeprefix("Meteor-M ")
    picture = Picture(f"{spool.started_s:.3f}", spool.started_s, label, pixels, len(pixels), fields, found.view,
                      views, overlay, LINES_RGB if lines else None, mesh)
    channel_text = ", ".join(str(number) for number in found.channels)
    message = {"says": f"{name}, {decoded.mode}, channels {channel_text}, {found.lines} lines"
                       + (f", {found.lost} lost" if found.lost else "")
                       + (f", {decoded.left_out} packets left out" if decoded.left_out else "")
                       + ("" if placed is not None else f", not placed: {why}")
                       + ("" if rough is None else f", placed roughly: orbital elements {rough} days away")
                       + (f", stopped short: {spool.short}" if spool.short else ""), **fields}
    return picture, message


def turned(pixels: np.ndarray) -> np.ndarray:
    """An image turned half a turn, to stand north up."""
    return np.ascontiguousarray(pixels[::-1, ::-1])


def _elements_away_s(spool: Spool) -> float:
    """How far a pass is from its satellite's orbital elements, in time,
    either way: SGP4 strays by kilometres a day from their epoch."""
    return 0.0 if spool.elements is None else abs(spool.middle_s - spool.elements.epoch_s)


def place(found: Views, spool: Spool) -> tuple[swath.Swath | None, str | None]:
    """Where a pass's lines lie on the ground, from their times and its
    satellite's elements with their offsets (``swath.OFFSETS``), or None
    and why not, as of elements ``TOO_OLD_S`` away."""
    if spool.elements is None:
        return None, ("its satellite's orbital elements are not known" if spool.satellite
                      else "its satellite is not known")
    away_s = _elements_away_s(spool)
    if away_s > TOO_OLD_S:
        return None, f"its orbital elements are {away_s / 86_400:.0f} days away"
    times = swath.line_times(found.times, found.first, found.last, spool.middle_s)
    if times is None:
        return None, "its lines' times do not read"
    if times[0] < spool.started_s - TIMES_MARGIN_S or times[-1] > spool.ended_s + TIMES_MARGIN_S:
        return None, "its lines' times disagree with its recording's"
    offset_s, roll_deg = swath.OFFSETS.get(spool.number if spool.number is not None else -1, (0.0, 0.0))
    times = times + offset_s
    try:
        r, v, errors = orbits.propagator(spool.elements).teme(times)
    except PredictionError as error:
        return None, str(error)
    if errors.any():
        return None, "SGP4 cannot place its satellite"
    return swath.Swath.of(times, r, v, roll_deg), None


def stretched(rows: np.ndarray, came: np.ndarray) -> np.ndarray:
    """A channel's rows stretched between the percentiles of the pixels
    that came, ``STRETCH_PERCENT``; those that did not stay black."""
    shown = rows[came]
    if not len(shown):
        return rows
    low, high = np.percentile(shown, STRETCH_PERCENT)
    if high <= low:
        return rows
    out = np.clip((rows.astype(np.float32) - low) * (255.0 / (high - low)), 0, 255).astype(np.uint8)
    out[~came] = 0
    return out


@dataclass
class Views:
    """A pass's views (``composite``): the composite's name and RGB
    pixels, each channel in grey by its name, "ch1" to "ch6", the lines,
    those that some channel lacks, the channels' numbers, the strips
    shown, ``first`` to ``last``, and each strip's time of day on the
    satellite's clock, the median of its channels'."""

    view: str
    rgb: np.ndarray
    greys: dict[str, np.ndarray]
    lines: int
    lost: int
    channels: list[int]
    first: int
    last: int
    times: dict[int, float]


def composite(channels: Mapping[int, msumr.Channel]) -> Views | None:
    """A pass's views from its channels (module docstring), None without
    a strip; ``pngfile.MAX_SIDE`` lines at most, the latest."""
    present = {apid: channel for apid, channel in channels.items() if channel.strips}
    if not present:
        return None
    strips = sorted({strip for channel in present.values() for strip in channel.strips})
    first, last = strips[0], strips[-1]
    first = max(first, last - pngfile.MAX_SIDE // 8 + 1)
    whole = np.ones(last - first + 1, bool)
    greys: dict[int, np.ndarray] = {}
    for apid, channel in sorted(present.items()):
        came = np.zeros(8 * (last - first + 1), bool)
        for strip, packets in channel.came.items():
            if first <= strip <= last:
                came[8 * (strip - first):8 * (strip - first) + 8] = packets.all()
        whole &= came[::8]
        greys[apid] = stretched(channel.image(first, last), np.repeat(came[:, None], msumr.WIDTH, axis=1))
    lines = 8 * (last - first + 1)
    lost = lines - 8 * int(whole.sum())
    day = [apid for apid in DAY_APIDS if apid in greys]
    night = [apid for apid in NIGHT_APIDS if apid in greys]
    if len(day) == 3:
        view, rgb = "colour", np.stack([greys[66], greys[65], greys[64]], axis=2)
    elif 64 in greys and 65 in greys:
        view, rgb = "colour", np.stack([greys[65], greys[65], greys[64]], axis=2)
    elif night and not day:
        inverted = 255 - greys[night[0]]
        view, rgb = "infrared", np.repeat(inverted[:, :, None], 3, axis=2)
    else:
        only = greys[(day or sorted(greys))[0]]
        view, rgb = "colour", np.repeat(only[:, :, None], 3, axis=2)
    views = {f"ch{CHANNEL_NAMES[apid]}": grey for apid, grey in greys.items()}
    times = {}
    for strip in strips:
        stamped = [channel.times[strip] for channel in present.values() if strip in channel.times]
        if strip >= first and stamped:
            times[strip] = float(np.median(stamped))
    return Views(view, np.ascontiguousarray(rgb), views, lines, lost, [CHANNEL_NAMES[apid] for apid in sorted(greys)],
                 first, last, times)


def cleaned(samples: np.ndarray) -> np.ndarray:
    """``samples`` as the spool writes them, those that are no number or
    louder than ``LOUDEST`` read as silence: one would end the pass's
    demodulation, or the plugin by its level."""
    with np.errstate(all="ignore"):
        kept = np.asarray(samples, np.complex64)
        sound = np.abs(kept) <= LOUDEST         # not so of what is no number
    return kept if sound.all() else np.where(sound, kept, np.complex64(0))


class MeteorDecoder:
    """The plugin's decoder (module docstring)."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._rate_hz = rate_hz
        self._downlink_hz = float(settings.get(DOWNLINK.key, DOWNLINK.default))
        self._rate = str(settings.get(RATE.key, AUTOMATIC))
        self._keep = bool(settings.get(KEEP_IQ.key, False))
        self._lines = bool(settings.get(LINES.key, True))
        self._decoding = Decoding()
        self._spool: Spool | None = None
        self._tracker = Tracker()
        self._looked_s = -math.inf
        self._up: tuple[str, float, int] | None = None  # the satellite above the horizon, its elevation and number
        self._why: str | None = None                    # why no pass may be recorded
        self._next: tuple[float, tuple[str, float] | None] | None = None    # searched when, the next rise
        self._sky: Any = None
        self._holder: int | None = None     # the satellite on its Downlink whose pass holds the receiver
        self._signal: dict[str, Any] = {}
        self._recorded = False
        self._kept: Spool | None = None     # the pass whose channel's recording was asked for
        self._begun = Output()              # what the next output begins with: a pass ended by ``carry``
        self._told_busy = False             # what the latest live fields said of ``busy``

    def _output(self) -> Output:
        begun, self._begun = self._begun, Output()
        return begun

    def process(self, block: Block) -> Output:
        output = self._output()
        samples = cleaned(block.samples)
        if block.recorded:
            self._recorded = True
            self._sky = block.context
            if self._spool is None:
                self._spool = Spool(self._rate_hz, block.time_s, frequency_hz=block.frequency_hz)
            self._spool.write(samples, block.time_s)
            if self._due(block.time_s):
                self._looked_s = block.time_s
                self._measure(samples)
            output.live = Live({"state": "reading", "recorded_s": round(self._spool.seconds, 1),
                                "short": self._spool.short, **self._signal}, None)
            return output
        if self._due(block.time_s) or block.context is not self._sky:
            self._looked_s = block.time_s
            self._look(block.context, block.time_s)
            self._measure(samples)
        up = self._up
        if up is not None and self._spool is None:
            elements = self._sky.elements.get(up[2]) if isinstance(self._sky, Sky) else None
            self._spool = Spool(self._rate_hz, block.time_s, up[0], block.frequency_hz, number=up[2],
                                elements=elements)
            output.messages.append({"says": f"{up[0]} rose: recording its pass", "satellite": up[0],
                                    "frequency_hz": block.frequency_hz})
        elif self._spool is not None and self._over(self._spool, block.time_s):
            self._end_pass(output, self._ending(self._spool))
        self._keep_channel(output)
        if self._spool is not None:
            self._spool.write(samples, block.time_s, block.lost_s)
            if up is not None:
                self._spool.highest_deg = max(self._spool.highest_deg or -90.0, up[1])
        self._give(output)
        if not self._busy and not self._told_busy and not output.messages and output.record is None:
            raise Waiting(self._waiting_text())
        output.live = Live(self._live(), None)
        return output

    def idle(self, time_s: float, context: Any) -> Output | None:
        """While no block comes (``core.Decoder``): the pass being recorded
        ends at its set and the images decoded are given all the same; no
        pass begins."""
        if not self._busy and not self._told_busy and self._kept is None:
            return None
        output = self._output()
        self._signal = {}
        if self._due(time_s) or context is not self._sky:
            self._looked_s = time_s
            self._look(context, time_s)
        if self._spool is not None and self._over(self._spool, time_s):
            self._end_pass(output, self._ending(self._spool))
        self._keep_channel(output)
        self._give(output)
        output.live = Live(self._live(), None)
        return output

    def finish(self) -> Output:
        """Dropped by the core: a recording read whole is decoded now,
        here; during a pass, its channel and the passes being decoded go
        to the next decoder (``carry``)."""
        output = self._output()
        if self._recorded and self._spool is not None:
            spool, self._spool = self._spool, None
            self._identify(spool)
            try:
                picture, message = decode_or_tell(spool, self._rate, self._decoding._tell, self._lines)
            except Cancelled:
                return output
            finally:
                spool.close()
            if picture is not None:
                output.pictures.append(picture)
            output.messages.append(message)
            return output
        self._give(output)
        return output

    def carry(self, previous: MeteorDecoder) -> None:
        """Take the passes being decoded, and the pass being recorded where
        its Downlink is the same; another one's, as when a scheduled pass
        gives the user's Downlink back, ends and is decoded as it stands."""
        self._decoding = previous._decoding
        if previous._spool is not None and previous._downlink_hz != self._downlink_hz:
            previous._end_pass(self._begun, "'s pass ends")
        self._spool, previous._spool = previous._spool, None
        self._up, self._sky, self._signal = previous._up, previous._sky, previous._signal
        self._kept = previous._kept

    def cancel(self) -> None:
        """Its plugin stopped: the decodes end, and the pass being recorded
        is let go."""
        self._decoding.cancel()
        spool = self._spool
        if spool is not None:
            spool.close()

    def _over(self, spool: Spool, now_s: float) -> bool:
        """Whether the pass that ``spool`` records is over: its satellite is
        no longer up, or another's pass took the receiver, or nothing came
        for longer than a pass lasts, as on a computer that slept, its
        satellite being on a later pass."""
        return self._up is None or self._up[2] != spool.number or now_s - spool.ended_s > MAX_PASS_S

    def _ending(self, spool: Spool) -> str:
        """What to say of the pass that ``spool`` records, now over: its
        satellite set, unless another's pass took the receiver."""
        return " set" if self._holder in (None, spool.number) else "'s pass ends"

    def _end_pass(self, output: Output, ending: str) -> None:
        """End the pass being recorded and decode it, as ``output`` tells:
        its satellite's name, then ``ending``."""
        spool, self._spool = self._spool, None
        assert spool is not None
        self._decoding.add(Job(spool, self._rate, self._lines))
        output.messages.append({"says": f"{spool.satellite or 'LRPT'}{ending}: {spool.seconds:.0f} s recorded, decoding"
                                        + (f" (stopped short: {spool.short})" if spool.short else ""),
                                "satellite": spool.satellite, "recorded_s": round(spool.seconds, 1)})

    def _keep_channel(self, output: Output) -> None:
        """Keep the pass's I/Q: the channel's recording asked for while the
        box is ticked and a pass under way, a recording per pass, and ended
        once either is not, the box unticked during the pass included."""
        wanted = self._spool if self._keep else None
        if self._kept is None and wanted is not None:
            self._kept, output.record = wanted, True
        elif self._kept is not None and self._kept is not wanted:
            self._kept, output.record = None, False

    def _give(self, output: Output) -> None:
        for picture, message in self._decoding.take():
            if picture is not None:
                output.pictures.append(picture)
            output.messages.append(message)

    def _due(self, now_s: float) -> bool:
        """Whether to look again: ``LOOK_EVERY_S`` after the latest look, or
        before it, the computer's clock set back."""
        return abs(now_s - self._looked_s) >= LOOK_EVERY_S

    def _measure(self, samples: np.ndarray) -> None:
        if len(samples) < lrpt_demod.LINE_SAMPLES:
            return
        line = lrpt_demod.line_db(samples, self._rate_hz)
        power = float(np.mean(np.abs(samples[:lrpt_demod.LINE_SAMPLES].astype(np.complex128)) ** 2))
        self._signal = {"line_db": line, "locked": line >= lrpt_demod.LOCK_DB,
                        "level_db": round(10 * math.log10(power), 1) if power > 0 else None}

    def _look(self, sky: Any, now_s: float) -> None:
        """Which satellite is above the horizon on its Downlink, and why
        none may be received, from ``sky``: the one whose pass holds the
        receiver alone, if any; else the one whose pass is under way, which
        keeps it until its set, or the highest."""
        if sky is not self._sky:
            self._next = None       # other satellites, elements or position: the next rise is another
        self._sky, self._up, self._why, self._holder = sky, None, None, None
        if not isinstance(sky, Sky):
            self._why = "the satellites are not known yet"
            return
        listed = self._listed(sky)
        if not listed:
            self._why = f"no satellite listed sends LRPT on {self._downlink_hz / 1e6:.3f} MHz"
            return
        self._why = sky.needs()
        if self._why is not None:
            return
        assert sky.observer is not None
        if not any(satellite.number in sky.elements for satellite in listed):
            self._why = f"it needs {listed[0].name}'s orbital elements: import a file of them, or turn on CelesTrak's"
            return
        holders = [satellite for satellite in listed if satellite.number == sky.held]
        self._holder = sky.held if holders else None
        under_way = None if self._spool is None else self._spool.number
        first: tuple[bool, float] | None = None
        placed, failed = False, None
        for satellite in holders or listed:
            elements = sky.elements.get(satellite.number)
            if elements is None:
                continue
            try:
                look = self._tracker.propagator(elements).look(sky.observer, now_s)
            except PredictionError as error:
                failed = str(error)
                continue
            placed = True
            if look.elevation_deg < 0:
                continue
            order = (satellite.number == under_way, look.elevation_deg)
            if first is None or order > first:
                first, self._up = order, (satellite.name, look.elevation_deg, satellite.number)
        self._tracker.keep(sky.elements.values())
        if not placed:
            self._why = failed
        elif self._up is None and (self._next is None or abs(now_s - self._next[0]) >= PASSES_EVERY_S
                                   or (self._next[1] is not None and self._next[1][1] <= now_s)):
            self._next = (now_s, self._next_rise(sky, listed, now_s))

    def _listed(self, sky: Sky) -> list[Any]:
        """The satellites listed with an LRPT downlink on the Downlink."""
        return [satellite for satellite in sky.satellites
                if any(each.use == "lrpt" and each.direction == "downlink" and each.frequency_hz == self._downlink_hz
                       for each in satellite.frequencies)]

    def _identify(self, spool: Spool) -> None:
        """A recording's satellite, for its name and its image's place: the
        listed one highest above the antenna where its signal shows the
        most (``lrpt.strongest``), if any: at its middle, a recording begun
        long before the pass would have none, or another."""
        sky = self._sky
        if spool.elements is not None or not isinstance(sky, Sky) or sky.observer is None:
            return
        samples = spool.samples()
        shown = lrpt.strongest(samples, spool.rate_hz)
        shown_s = spool.time_of((shown + min(len(samples), shown + lrpt.DETECT_S * spool.rate_hz)) / 2)
        best: tuple[float, Any, Elements] | None = None
        for satellite in self._listed(sky):
            elements = sky.elements.get(satellite.number)
            if elements is None:
                continue
            try:
                look = self._tracker.propagator(elements).look(sky.observer, shown_s)
            except PredictionError:
                continue
            if look.elevation_deg >= 0 and (best is None or look.elevation_deg > best[0]):
                best = (look.elevation_deg, satellite, elements)
        if best is not None:
            spool.satellite, spool.number, spool.elements = best[1].name, best[1].number, best[2]

    def _next_rise(self, sky: Sky, listed: list[Any], now_s: float) -> tuple[str, float] | None:
        assert sky.observer is not None
        found: tuple[str, float] | None = None
        for satellite in listed:
            elements = sky.elements.get(satellite.number)
            if elements is None:
                continue
            try:
                passes = self._tracker.propagator(elements).passes(sky.observer, now_s, PASSES_HOURS, 0.0)
            except PredictionError:
                continue
            for each in passes:
                if each.rise_s is not None and each.rise_s > now_s and (found is None or each.rise_s < found[1]):
                    found = (satellite.name, each.rise_s)
                    break
        return found

    def _waiting_text(self) -> str:
        if self._why is not None:
            return self._why
        upcoming = None if self._next is None else self._next[1]
        if upcoming is None:
            return f"no pass within {PASSES_HOURS:.0f} hours"
        return f"next pass: {upcoming[0]} at {time.strftime('%H:%M', time.gmtime(upcoming[1]))} UTC"

    @property
    def _busy(self) -> bool:
        """Whether a pass is being recorded or decoded, or its image not
        given yet."""
        return self._spool is not None or self._decoding.busy

    def _live(self) -> dict[str, Any]:
        self._told_busy = self._busy        # told once more when it ends: a pass's receiver closes on it (host.py)
        fields: dict[str, Any] = {**self._signal, "busy": self._told_busy}
        if self._spool is not None:
            fields.update({"state": "recording", "satellite": self._spool.satellite,
                           "recorded_s": round(self._spool.seconds, 1), "short": self._spool.short,
                           "elevation_deg": None if self._up is None else round(self._up[1], 1)})
        else:
            fields["state"] = "decoding"
        current = self._decoding.current
        if current is not None:
            fields["decoding"] = {"satellite": current.spool.satellite, "progress": round(self._decoding.progress, 3)}
        fields["queued"] = self._decoding.waiting
        upcoming = None if self._next is None else self._next[1]
        fields["next"] = None if upcoming is None else {"satellite": upcoming[0], "rise_s": upcoming[1]}
        return fields


def _channel(settings: Mapping[str, Value]) -> ChannelInput:
    return ChannelInput(float(settings.get(DOWNLINK.key, DOWNLINK.default)), CHANNEL_WIDTH_HZ, CHANNEL_RATE_HZ)


def _reservation(settings: Mapping[str, Value]) -> Reservation:
    """Where the receiver reserved for Meteor-M tunes: centred
    ``RESERVED_OFFSET_HZ`` above its Downlink, at the lowest of
    ``RESERVED_RATES_HZ`` that it takes, its analogue bandwidth reaching
    the channel's far edge on either side."""
    channel = _channel(settings)
    return Reservation(channel.frequency_hz + RESERVED_OFFSET_HZ, RESERVED_RATES_HZ,
                       2 * (RESERVED_OFFSET_HZ + channel.width_hz / 2))


PLUGIN = Plugin(
    id="meteor", name="Meteor-M", family="open", input="channel",
    rates=(CHANNEL_RATE_HZ * (1 - RATE_TOLERANCE), CHANNEL_RATE_HZ * (1 + RATE_TOLERANCE)),
    make=MeteorDecoder, settings=(DOWNLINK, RATE, SAVE_ALL, KEEP_IQ, LINES), views=("images", "map", "journal"),
    channel=_channel, reserve=_reservation, entity_names=("pass", "passes"), images=IMAGES,
    save_images=SAVE_ALL.key, unreported=True)
