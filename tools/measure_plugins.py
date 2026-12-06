#!/usr/bin/env python3
"""Measure the plugins' decoders on synthetic samples: docs/design/plugins.md,
Tests, and spike 11 of scoping.md. ADS-B's decoding core
(radiolack/plugins/mode_s.py) is the first, measured by default; each
plugin's spike adds its own measure, which ``--plugin`` chooses: APRS's
follows ADS-B's below.

The scene is the test modulator's (tests/mode_s_modulator.py, loaded from
its file): a busy sky of ``--frames-per-s`` frames a second on average,
1,000 by default, arriving at random and overlapping as they come:
extended squitters (DF 17, and some DF 18), acquisition squitters (DF 11),
and the surveillance replies that the decoder sets aside (DF 4, 5, 20 and
21), from fictitious aircraft, at 6 to 30 dB over the noise (the pulses'
power over the noise's, at the sample rate), their carriers' phases and
frequencies spread. Each sample is the signal averaged over its time, as a
receiver whose band is its sample rate would give it. The measure answers
the spike's three questions, each against its rule as the owner settled it
on 2026-12-04, after the first measure (scoping.md, spike 11):

1. Processor time. The decoder, a ``FrameFinder`` that corrects one bit
   within the limits its docstring gives, takes the scene in the engine's
   blocks, 1/30 s of samples, at each rate, back to back and then paced,
   one block every 1/30 s as a receiver delivers them, as
   tools/measure_rates.py does: the processor time of this thread
   (``time.thread_time_ns``) per second of signal, as a percentage of one
   core. The rule: back to back at 2.4 MS/s, the work, under 20%; paced,
   what a system monitor shows on a processor that slows down between
   blocks, tells whether each block fits its period.
2. Frames found. Each frame of a format that the decoder accepts, DF 11,
   17 and 18, alone in the air, no other frame overlapping it, counts as
   found when a frame returned carries its bytes and starts within a
   microsecond of it: without correction, and with one bit corrected.
   The rule: at 2.4 MS/s, 95% of those 15 dB above the noise or more;
   12 dB was out of reach there, a half bit spanning 1.2 samples.
   Those that another frame overlaps are counted apart.
3. Frames not sent. No frame returned may carry bytes that no frame sent
   within a microsecond of it carries, over the whole measure.

Back to back, each run decodes a scene of its own, its seed the seed plus
the run's number, over ``--warmup-s`` not timed then ``--seconds`` timed,
and checks every frame returned. Paced, it decodes a second of that scene,
made beforehand, again and again, so that nothing but the decoding runs
between the blocks, and checks nothing: its figures depend on the
processor's governor and the computer's other work, as
tools/measure_rates.py explains, and show whether a block fits its period.

Like Radiolack's own processes, the tool has the allocator keep the memory
its blocks free (radiolack/allocator.py).

``--plugin aprs`` measures APRS's decoding (radiolack/plugins/afsk.py and
ax25.py; docs/design/plugins.md, APRS, Its spike) on the packets of its
test modulator (tests/afsk_modulator.py, loaded from its file):
fictitious stations' packets, one after another with quiet between them,
sent as FM with 3 kHz of peak deviation by transmitters with and without
pre-emphasis, at C/N from 6 to 20 dB in 12.5 kHz, their carriers within
1 kHz of the channel's centre, over white noise, at 48 kS/s, the rate of
Radiolack's NFM channel. Each run, ``--packets`` of them, its seed the
seed plus the run's number, goes three ways, as the plugin may listen: on
its channel, the core's channel filter down to 24 kS/s, then the plugin's
FM discriminator; and through Radiolack's NFM demodulator
(radiolack/demod.py), as the VFO's audio, with the squelch open and with
the automatic squelch, which the measure tells the noise's true density.
The measure answers the spike's four questions, each against the rule
proposed with the design (2026-12-06):

1. Processor time, back to back, as a percentage of one core per second
   of signal: from the VFO's audio, the demodulator alone, under 5%; from
   its channel, the channel's filter on the receiver's samples at 2.4 MS/s
   included, under 10%. ``--seconds`` of the scene, each run.
2. Packets found: at least 95% of those at 12 dB, from either kind of
   transmitter, on its channel and from the VFO with the automatic
   squelch. A packet is found when one returned carries its addresses and
   information. Each run sends as many again at 3.5 kHz off, the ISS's
   Doppler at most, which the measure reports without a rule.
3. Packets not sent: none returned that no packet sent carries, over the
   whole measure and over ``--noise-s`` of noise alone, on its channel
   and from the VFO with the squelch open.
4. The squelch: from the VFO with the automatic squelch, at least 90% of
   what its channel finds at 12 dB.

It needs no receiver and no network, and runs from a checkout of the
repository; the Debian package does not install it.
"""

from __future__ import annotations

import argparse
import bisect
import importlib.util
import math
import os
import platform
import statistics
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import Any, TextIO

import numpy as np

REPOSITORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY / "src"))
from radiolack.allocator import keep_freed_memory  # noqa: E402
from radiolack.demod import CHANNEL_RATE_HZ, SQUELCH_RANGE_DB, Demodulator, DemodSettings  # noqa: E402
from radiolack.plugins import afsk, ax25  # noqa: E402
from radiolack.plugins.core import ChannelInput, _Channel  # noqa: E402
from radiolack.plugins.mode_s import Activity, Frame, FrameFinder  # noqa: E402
from radiolack.radio import FRAME_RATE  # noqa: E402
from radiolack.spectrum import FFT_SIZE  # noqa: E402

MODULATOR = REPOSITORY / "tests" / "mode_s_modulator.py"
AFSK_MODULATOR = REPOSITORY / "tests" / "afsk_modulator.py"
RATES_HZ = (2_000_000.0, 2_400_000.0, 3_200_000.0)
RULE_RATE_HZ = 2_400_000.0
LIMIT_PCT = 20.0            # rule 1: of one core, back to back at 2.4 MS/s
FOUND_PCT = 95.0            # rule 2: of the frames alone in the air,
FOUND_DB = 15.0             # this far above the noise or more
FRAMES_PER_S = 1000.0
MATCH_US = 1.0              # a frame returned is one sent with its bytes, starting this close
DECODED = (11, 17, 18)      # the formats that the decoder accepts
EXIT_DONE = 0
EXIT_FAILED = 1
EXIT_INTERRUPTED = 130


def load_modulator(path: Path = MODULATOR, name: str = "mode_s_modulator") -> ModuleType:
    """A test modulator, from its file, without the tests' package,
    whose start sets up the environment of a test run."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module          # where its dataclasses look themselves up
    spec.loader.exec_module(module)
    return module


modulator = load_modulator()
afsk_modulator = load_modulator(AFSK_MODULATOR, "afsk_modulator")


def block_size(rate_hz: float) -> int:
    """The engine's block at this rate (radio.Radio.run)."""
    return max(FFT_SIZE, round(rate_hz / FRAME_RATE))


def correcting(rate_hz: float) -> FrameFinder:
    """The decoder measured: a finder that corrects one bit."""
    return FrameFinder(rate_hz, correct=True)


@dataclass
class Tally:
    """What the frames returned at one rate tell, over every run: for each
    level, the frames sent in a format that the decoder accepts, alone in
    the air or overlapped, and those found, without correction or with it;
    the frames returned that no frame sent carries, without correction and
    with it; those returned twice; all those returned."""

    alone: Counter = field(default_factory=Counter)
    alone_exact: Counter = field(default_factory=Counter)
    alone_found: Counter = field(default_factory=Counter)
    overlapped: Counter = field(default_factory=Counter)
    overlapped_found: Counter = field(default_factory=Counter)
    not_sent: int = 0
    not_sent_corrected: int = 0
    twice: int = 0
    returned: int = 0
    corrected: int = 0

    def add(self, scene: Any, frames: Sequence[Frame]) -> None:
        """Check the frames returned for a scene against those it sent."""
        rate_hz = scene.rate_hz
        sent = scene.frames
        starts = [each.start for each in sent]
        tolerance = MATCH_US * rate_hz / 1e6
        found: dict[int, Frame] = {}
        for frame in frames:
            self.returned += 1
            self.corrected += frame.corrected
            low = bisect.bisect_left(starts, frame.start - tolerance)
            high = bisect.bisect_right(starts, frame.start + tolerance)
            hit = next((index for index in range(low, high) if sent[index].data == frame.data), None)
            if hit is None:
                self.not_sent_corrected += frame.corrected
                self.not_sent += not frame.corrected
            elif hit in found:
                self.twice += 1
            else:
                found[hit] = frame
        ends = [each.start + each.duration(rate_hz) for each in sent]
        latest_end = -math.inf
        for index, each in enumerate(sent):
            alone = latest_end <= each.start and (index + 1 == len(sent) or starts[index + 1] >= ends[index])
            latest_end = max(latest_end, ends[index])
            if each.downlink_format not in DECODED:
                continue
            frame = found.get(index)
            if alone:
                self.alone[each.level_db] += 1
                self.alone_found[each.level_db] += frame is not None
                self.alone_exact[each.level_db] += frame is not None and not frame.corrected
            else:
                self.overlapped[each.level_db] += 1
                self.overlapped_found[each.level_db] += frame is not None


@dataclass
class Run:
    """A run back to back: at each rate, the timed seconds of signal and
    the processor time over them; the load average at its end."""

    seconds: dict[float, float]
    cpu_ns: dict[float, int]
    load: str

    def percent(self, rate_hz: float) -> float:
        return self.cpu_ns[rate_hz] / 1e9 / self.seconds[rate_hz] * 100


def measure(rates_hz: Sequence[float], seconds: float, warmup_s: float, frames_per_s: float, seed: int,
            tallies: dict[float, Tally], activity: dict[float, list[Activity]],
            progress: Callable[[str], None] = lambda line: None) -> Run:
    """One run back to back at each rate, its frames checked."""
    timed_s: dict[float, float] = {}
    cpu: dict[float, int] = {}
    for rate in rates_hz:
        size = block_size(rate)
        warmup = math.ceil(warmup_s * FRAME_RATE)
        timed = max(1, round(seconds * FRAME_RATE))
        scene = modulator.busy_sky(rate, (warmup + timed) * size / rate, frames_per_s, seed)
        finder = correcting(rate)
        frames: list[Frame] = []
        spent = 0
        for index in range(warmup + timed):
            samples = scene.block(index * size, size)
            started = time.thread_time_ns()
            frames += finder.process(samples)
            if index >= warmup:
                spent += time.thread_time_ns() - started
        timed_s[rate] = timed * size / rate
        cpu[rate] = spent
        tallies[rate].add(scene, frames)
        activity[rate].append(finder.activity)
        progress(f"  {megas(rate)} MS/s back to back: {len(frames)} frames")
    return Run(timed_s, cpu, load())


@dataclass
class Paced:
    """One rate's blocks decoded at a receiver's pace."""

    period_s: float                 # a block's time at the rate
    cpu_ns: int = 0                 # the decoding thread's processor time
    took_s: list[float] = field(default_factory=list)      # each block's time on the wall clock

    def add(self, cpu_ns: int, took_s: float) -> None:
        self.cpu_ns += cpu_ns
        self.took_s.append(took_s)

    @property
    def blocks(self) -> int:
        return len(self.took_s)

    @property
    def percent(self) -> float:
        """The processor time per second of signal, in % of one core."""
        return self.cpu_ns / 1e9 / max(self.blocks * self.period_s, 1e-9) * 100

    @property
    def over(self) -> int:
        """The blocks that took longer than their period."""
        return sum(took > self.period_s for took in self.took_s)


@dataclass
class PacedRun:
    rates: dict[float, Paced]
    load: str                       # the load average at the paced measure's end


def measure_paced(rates_hz: Sequence[float], seconds: float, warmup_s: float, frames_per_s: float, seed: int,
                  clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                  decoder: Callable[[float], Any] = correcting,
                  progress: Callable[[str], None] = lambda line: None) -> PacedRun:
    """Each rate in turn, its blocks decoded one every period, as a
    receiver delivers them: block ``index`` once the receiver has delivered
    it, a period after the one before, or at once when the decoding is
    late. The blocks are a second of the scene, made beforehand and
    decoded again in turn."""
    warmup = math.ceil(warmup_s * FRAME_RATE)
    timed = max(1, round(seconds * FRAME_RATE))
    results: dict[float, Paced] = {}
    for rate in rates_hz:
        size = block_size(rate)
        count = round(FRAME_RATE)
        scene = modulator.busy_sky(rate, count * size / rate, frames_per_s, seed)
        blocks = [scene.block(index * size, size) for index in range(count)]
        finder = decoder(rate)
        paced = Paced(size / rate)
        started = clock()
        for index in range(warmup + timed):
            wait = started + (index + 1) * paced.period_s - clock()
            if wait > 0:
                sleep(wait)
            began = clock()
            cpu_started = time.thread_time_ns()
            finder.process(blocks[index % count])
            spent = time.thread_time_ns() - cpu_started
            took = clock() - began
            if index >= warmup:
                paced.add(spent, took)
        results[rate] = paced
        progress(f"  {megas(rate)} MS/s paced")
    return PacedRun(results, load())


def processor() -> str:
    """The processor's model, as the system names it."""
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as cpuinfo:
            for line in cpuinfo:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def load() -> str:
    try:
        return " ".join(f"{value:.2f}" for value in os.getloadavg())
    except OSError:
        return "unknown"


def spread(values: Sequence[float]) -> str:
    return f"{statistics.median(values):.1f} ({min(values):.1f} to {max(values):.1f})"


def megas(rate_hz: float) -> str:
    return f"{rate_hz / 1e6:g}"


def share(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "none sent"


def verdicts(runs: Sequence[Run], paced_runs: Sequence[PacedRun], tallies: dict[float, Tally]) -> list[str]:
    """Each rule's outcome."""
    lines = []
    if RULE_RATE_HZ in tallies:
        work = statistics.median(run.percent(RULE_RATE_HZ) for run in runs)
        over = sum(run.rates[RULE_RATE_HZ].over for run in paced_runs)
        blocks = sum(run.rates[RULE_RATE_HZ].blocks for run in paced_runs)
        lines.append(f"1. Processor time: back to back at {megas(RULE_RATE_HZ)} MS/s, {work:.1f}% of one core:"
                     f" {'within' if work < LIMIT_PCT else 'over'} the rule's {LIMIT_PCT:g}%; paced, {over} of"
                     f" {blocks} blocks took longer than their period.")
        tally = tallies[RULE_RATE_HZ]
        levels = [level for level in sorted(tally.alone) if level >= FOUND_DB]
        for name, found in (("without correction", tally.alone_exact), ("with one bit corrected", tally.alone_found)):
            lowest = min((100 * found[level] / tally.alone[level] for level in levels), default=0.0)
            passes = bool(levels) and lowest >= FOUND_PCT
            lines.append(f"2. Frames found {name}: at {megas(RULE_RATE_HZ)} MS/s, {lowest:.1f}% at least from"
                         f" {FOUND_DB:g} dB up: {'passes' if passes else 'fails'} the rule's {FOUND_PCT:g}%.")
    else:
        lines.append(f"1 and 2: not measured, the rules read {megas(RULE_RATE_HZ)} MS/s.")
    wrong = sum(tally.not_sent + tally.not_sent_corrected for tally in tallies.values())
    lines.append(f"3. Frames not sent: {wrong} over the whole measure: {'passes' if not wrong else 'fails'}"
                 " the rule, which allows none.")
    return lines


def report(runs: Sequence[Run], paced_runs: Sequence[PacedRun], tallies: dict[float, Tally],
           activity: dict[float, list[Activity]], options: argparse.Namespace, started: datetime,
           first_load: str) -> list[str]:
    """The tables and what they were measured on, in Markdown."""
    rates = options.rates
    kinds = ", ".join(f"{part * 100:g}% {name}" for name, part in modulator.KINDS)
    lines = [
        "# ADS-B's decoding core: processor time and frames found (spike 11)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {len(runs)} runs of {options.seconds:g} s of signal at each"
        f" rate, after {options.warmup_s:g} s not timed; seeds {options.seed} to {options.seed + len(runs) - 1}.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- The scene: {options.frames_per_s:g} frames a second on average, arriving at random and overlapping"
        f" as they come: {kinds}; from {modulator.AIRCRAFT} fictitious aircraft; at"
        f" {', '.join(f'{level:g}' for level in modulator.LEVELS_DB)} dB over the noise, in equal shares;"
        f" carriers within {modulator.OFFSET_HZ / 1e3:g} kHz of the receiver's. Each sample is the signal"
        " averaged over its time.",
        f"- The decoder: FrameFinder, one bit corrected; the engine's blocks, {FRAME_RATE:g} a second.",
        "",
        "## Verdicts",
        "",
        *verdicts(runs, paced_runs, tallies),
        "",
        "## Processor time",
        "",
        "Processor time of the decoding thread per second of signal, in % of one core: the median of the runs,"
        " then the lowest and the highest. Paced: the blocks' mean and longest time on the wall clock, and those"
        f" that took longer than their period, out of {sum(run.rates[rates[0]].blocks for run in paced_runs)}"
        " at each rate.",
        "",
        "| Rate (MS/s) | Back to back | Paced | Paced block, mean / longest (ms) | Over their period |",
        "| --- | --- | --- | --- | --- |",
    ]
    for rate in rates:
        took = [took for run in paced_runs for took in run.rates[rate].took_s]
        lines.append(f"| {megas(rate)} | {spread([run.percent(rate) for run in runs])}"
                     f" | {spread([run.rates[rate].percent for run in paced_runs])}"
                     f" | {statistics.fmean(took) * 1e3:.1f} / {max(took) * 1e3:.1f}"
                     f" | {sum(run.rates[rate].over for run in paced_runs)} |")
    lines += [
        "",
        "## Frames found",
        "",
        f"Frames in the formats that the decoder accepts (DF {', '.join(map(str, DECODED))}), at each level over"
        " the noise: alone in the air, and found without correction or with one bit corrected; then overlapped"
        f" by another frame, and found. A frame is found when one returned carries its bytes, starting within"
        f" {MATCH_US:g} us of it.",
        "",
        "| Rate (MS/s) | Level (dB) | Alone | Found | With correction | Overlapped | Found |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for rate in rates:
        tally = tallies[rate]
        for level in sorted(set(tally.alone) | set(tally.overlapped)):
            lines.append(f"| {megas(rate)} | {level:g} | {tally.alone[level]}"
                         f" | {share(tally.alone_exact[level], tally.alone[level])}"
                         f" | {share(tally.alone_found[level], tally.alone[level])}"
                         f" | {tally.overlapped[level]}"
                         f" | {share(tally.overlapped_found[level], tally.overlapped[level])} |")
    lines += [
        "",
        "## Frames returned",
        "",
        "| Rate (MS/s) | Returned | Corrected | Not sent | Not sent, corrected | Returned twice |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for rate in rates:
        tally = tallies[rate]
        lines.append(f"| {megas(rate)} | {tally.returned} | {tally.corrected} | {tally.not_sent}"
                     f" | {tally.not_sent_corrected} | {tally.twice} |")
    lines += [
        "",
        "## What the decoder did",
        "",
        "Back to back, per second of signal, the warm-up included: the starts that the coarse step kept, the"
        " runs of them placed, the frames whose bits were read, and those returned.",
        "",
        "| Rate (MS/s) | Starts | Runs | Read | Returned |",
        "| --- | --- | --- | --- | --- |",
    ]
    for rate in rates:
        seconds = sum(done.samples for done in activity[rate]) / rate
        lines.append(f"| {megas(rate)} | " + " | ".join(
            f"{sum(getattr(done, name) for done in activity[rate]) / seconds:.0f}"
            for name in ("starts", "runs", "read", "frames")) + " |")
    lines += [
        "",
        "Each run, % of one core, back to back then paced, and the load average at the end of each:",
        "",
        "| Run | " + " | ".join(f"{megas(rate)} MS/s" for rate in rates) + " | Load average |",
        "| --- | " + " | ".join("---" for _ in rates) + " | --- |",
    ]
    for number, (run, paced) in enumerate(zip(runs, paced_runs), 1):
        lines.append(f"| {number} | " + " | ".join(f"{run.percent(rate):.1f}, {paced.rates[rate].percent:.1f}"
                                                   for rate in rates) + f" | {run.load}, then {paced.load} |")
    return lines


# APRS (docs/design/plugins.md, APRS, Its spike) ------------------------------

APRS_RATE_HZ = CHANNEL_RATE_HZ      # the scene's rate: Radiolack's NFM channel's
APRS_BLOCK = round(APRS_RATE_HZ / FRAME_RATE)
CHANNEL_WIDTH_HZ = 12_500.0
WIDE_CHANNEL_HZ = 20_000.0          # a channel wide enough for the ISS's Doppler, measured beside
CHANNEL_SAMPLES_HZ = 24_000.0
RECEIVER_RATE_HZ = 2_400_000.0      # rule 1: the channel filtered from a receiver at this rate
VFO_LIMIT_PCT = 5.0                 # rule 1: of one core, from the VFO's audio
CHANNEL_LIMIT_PCT = 10.0            # and from its channel
PACKETS_FOUND_PCT = 95.0            # rule 2: of the packets
PACKETS_FOUND_DB = 12.0             # at this C/N
SQUELCH_PCT = 90.0                  # rule 4: of what its channel finds
FAR_OFFSET_HZ = 3_500.0
PACKETS = 60
NOISE_S = 3600.0
CHANNEL = "its channel"
WIDE = "its channel, 20 kHz wide"
VFO_OPEN = "the VFO, squelch open"
VFO_AUTOMATIC = "the VFO, automatic squelch"
WAYS = (CHANNEL, WIDE, VFO_OPEN, VFO_AUTOMATIC)


def carried(packet: ax25.Packet) -> tuple[Any, ...]:
    """What a packet carries, by which a packet returned is one sent."""
    return (str(packet.destination), str(packet.source),
            tuple((str(each), each.high) for each in packet.path), packet.information)


class Listener:
    """One way to listen, as the plugin may: on its channel, the core's
    filter, 12.5 kHz or 20 kHz wide, then the plugin's FM discriminator, or
    through Radiolack's NFM demodulator, the VFO on the channel's centre,
    with its squelch open or automatic, told the noise's density."""

    def __init__(self, way: str, rate_hz: float) -> None:
        self.way = way
        self.rate_hz = rate_hz
        self.demodulator = afsk.AfskDemodulator()
        if way in (CHANNEL, WIDE):
            width_hz = CHANNEL_WIDTH_HZ if way == CHANNEL else WIDE_CHANNEL_HZ
            self._channel = _Channel(ChannelInput(0.0, width_hz, CHANNEL_SAMPLES_HZ), 0.0, rate_hz, 1.0)
            self._fm = afsk.FmAudio(self._channel.rate_hz)
        else:
            self._vfo = Demodulator()
            self._settings = DemodSettings(frequency_hz=0.0, mode="NFM", squelch_auto=way == VFO_AUTOMATIC,
                                           squelch_db=SQUELCH_RANGE_DB[0])

    def audio(self, samples: np.ndarray) -> np.ndarray:
        """The audio at 12 kHz that the AFSK demodulator takes."""
        if self.way in (CHANNEL, WIDE):
            return self._fm.process(self._channel.filter.process(samples))
        _, pcm = self._vfo.process(samples, 0.0, self.rate_hz, self._settings, afsk_modulator.NOISE_DENSITY, True)
        assert pcm is not None
        return pcm.astype(np.float32) / 32768.0     # as the core gives a plugin the VFO's audio

    def process(self, samples: np.ndarray) -> list[ax25.Packet]:
        return self.demodulator.process(self.audio(samples))


@dataclass
class PacketTally:
    """What the packets returned one way tell, over every run: at each C/N
    and twist, the packets sent and those found; those returned, those
    that no packet sent carries, and those returned twice."""

    sent: Counter = field(default_factory=Counter)
    found: Counter = field(default_factory=Counter)
    returned: int = 0
    not_sent: int = 0
    twice: int = 0

    def add(self, scene: Any, packets: Sequence[ax25.Packet]) -> None:
        sent = {}
        for each in scene.transmissions:
            packet = ax25.parse(each.data[:-2])
            assert packet is not None, "the modulator sent a frame that is not APRS's"
            sent[carried(packet)] = each
        found = set()
        for packet in packets:
            self.returned += 1
            key = carried(packet)
            if key not in sent:
                self.not_sent += 1
            elif key in found:
                self.twice += 1
            else:
                found.add(key)
        for key, each in sent.items():
            cell = (each.level_db, round(each.twist_db, 1))
            self.sent[cell] += 1
            self.found[cell] += key in found

    def at(self, level_db: float, twist_db: float | None = None) -> tuple[int, int]:
        """The packets found and sent at a C/N, of one twist or of all."""
        cells = [cell for cell in self.sent if cell[0] == level_db and (twist_db is None or cell[1] == twist_db)]
        return sum(self.found[cell] for cell in cells), sum(self.sent[cell] for cell in cells)


def decode_scene(scene: Any, ways: Sequence[str], progress: Callable[[str], None] = lambda line: None,
                 name: str = "") -> dict[str, list[ax25.Packet]]:
    """The packets that each way returns over a whole scene, block after
    block of the engine's size."""
    listeners = {way: Listener(way, scene.rate_hz) for way in ways}
    packets: dict[str, list[ax25.Packet]] = {way: [] for way in ways}
    blocks = 0
    for start in range(0, scene.end, APRS_BLOCK):
        samples = scene.block(start, min(APRS_BLOCK, scene.end - start))
        for way, listener in listeners.items():
            packets[way] += listener.process(samples)
        blocks += 1
        if blocks % round(600 * FRAME_RATE) == 0:
            progress(f"  {name}: {start / scene.rate_hz / 60:.0f} min of signal")
    return packets


@dataclass
class AprsRun:
    """A run's processor time, in % of one core: from the VFO's audio and
    from its channel; the load average at its end."""

    vfo_pct: float
    channel_pct: float
    load: str


def time_vfo(seconds: float, seed: int) -> float:
    """The AFSK demodulator alone on the VFO's audio, the automatic
    squelch's, the audio made beforehand: % of one core."""
    count = round(seconds * APRS_RATE_HZ)
    scene = afsk_modulator.traffic(APRS_RATE_HZ, math.ceil(seconds) + 1, seed)
    listener = Listener(VFO_AUTOMATIC, APRS_RATE_HZ)
    audio = np.concatenate([listener.audio(scene.block(start, min(APRS_BLOCK, count - start)))
                            for start in range(0, count, APRS_BLOCK)])
    demodulator = afsk.AfskDemodulator()
    step = round(afsk.AUDIO_RATE_HZ / FRAME_RATE)
    spent = 0
    for start in range(0, len(audio), step):
        block = audio[start:start + step]
        began = time.thread_time_ns()
        demodulator.process(block)
        spent += time.thread_time_ns() - began
    return spent / 1e9 / (len(audio) / afsk.AUDIO_RATE_HZ) * 100


def time_channel(seconds: float, seed: int) -> float:
    """Its channel from a receiver's samples at 2.4 MS/s: the channel's
    filter, the FM discriminator and the AFSK demodulator, in the engine's
    blocks, the samples made beforehand each block: % of one core."""
    size = block_size(RECEIVER_RATE_HZ)
    blocks = max(1, round(seconds * FRAME_RATE))
    scene = afsk_modulator.traffic(RECEIVER_RATE_HZ, math.ceil(seconds) + 1, seed)
    listener = Listener(CHANNEL, RECEIVER_RATE_HZ)
    spent = 0
    for index in range(blocks):
        samples = scene.block(index * size, size)
        began = time.thread_time_ns()
        listener.process(samples)
        spent += time.thread_time_ns() - began
    return spent / 1e9 / (blocks * size / RECEIVER_RATE_HZ) * 100


@dataclass
class AprsMeasure:
    """Every run's figures, and each way's tallies: the packets near the
    channel's centre, those 3.5 kHz off, and the noise alone."""

    runs: list[AprsRun] = field(default_factory=list)
    near: dict[str, PacketTally] = field(default_factory=lambda: {way: PacketTally() for way in WAYS})
    far: dict[str, PacketTally] = field(default_factory=lambda: {way: PacketTally() for way in WAYS})
    noise: dict[str, PacketTally] = field(default_factory=dict)
    noise_s: float = 0.0


def measure_aprs(options: argparse.Namespace, progress: Callable[[str], None]) -> AprsMeasure:
    result = AprsMeasure()
    for number in range(options.runs):
        seed = options.seed + number
        progress(f"Run {number + 1} of {options.runs}")
        near = afsk_modulator.traffic(APRS_RATE_HZ, options.packets, seed)
        for way, packets in decode_scene(near, WAYS, progress, "near the centre").items():
            result.near[way].add(near, packets)
        far = afsk_modulator.traffic(APRS_RATE_HZ, options.packets, seed + 10_000, offset_hz=FAR_OFFSET_HZ,
                                     at_offset=True)
        for way, packets in decode_scene(far, WAYS, progress, "3.5 kHz off").items():
            result.far[way].add(far, packets)
        progress("  processor time")
        result.runs.append(AprsRun(time_vfo(options.seconds, seed), time_channel(options.seconds, seed), load()))
    progress(f"Noise alone, {options.noise_s:g} s")
    quiet = afsk_modulator.Scene(APRS_RATE_HZ, [], options.seed, round(options.noise_s * APRS_RATE_HZ))
    result.noise_s = quiet.end / APRS_RATE_HZ
    for way, packets in decode_scene(quiet, (CHANNEL, WIDE, VFO_OPEN), progress, "noise alone").items():
        tally = result.noise[way] = PacketTally()
        tally.add(quiet, packets)
    return result


def title(way: str) -> str:
    return way[0].upper() + way[1:]


def aprs_verdicts(result: AprsMeasure) -> list[str]:
    """Each rule's outcome."""
    vfo = statistics.median(run.vfo_pct for run in result.runs)
    channel = statistics.median(run.channel_pct for run in result.runs)
    within = vfo < VFO_LIMIT_PCT and channel < CHANNEL_LIMIT_PCT
    lines = [f"1. Processor time, back to back: {vfo:.2f}% of one core from the VFO's audio, {channel:.2f}% from"
             f" its channel at {megas(RECEIVER_RATE_HZ)} MS/s: {'within' if within else 'over'} the rule's"
             f" {VFO_LIMIT_PCT:g}% and {CHANNEL_LIMIT_PCT:g}%."]
    twists = sorted({cell[1] for tally in result.near.values() for cell in tally.sent})
    shares = []
    for way in (CHANNEL, VFO_AUTOMATIC):
        for twist in twists:
            found, sent = result.near[way].at(PACKETS_FOUND_DB, twist)
            shares.append(100 * found / sent if sent else 0.0)
    lowest = min(shares, default=0.0)
    lines.append(f"2. Packets found at {PACKETS_FOUND_DB:g} dB, on its channel and from the VFO with the automatic"
                 f" squelch, from either transmitter: {lowest:.1f}% at least:"
                 f" {'passes' if shares and lowest >= PACKETS_FOUND_PCT else 'fails'} the rule's"
                 f" {PACKETS_FOUND_PCT:g}%.")
    wrong = sum(tally.not_sent for group in (result.near, result.far, result.noise) for tally in group.values())
    lines.append(f"3. Packets not sent: {wrong} over the whole measure and {result.noise_s:g} s of noise alone:"
                 f" {'passes' if not wrong else 'fails'} the rule, which allows none.")
    channel_found, _ = result.near[CHANNEL].at(PACKETS_FOUND_DB)
    vfo_found, _ = result.near[VFO_AUTOMATIC].at(PACKETS_FOUND_DB)
    ratio = 100 * vfo_found / channel_found if channel_found else 0.0
    lines.append(f"4. The squelch: from the VFO with the automatic squelch, {ratio:.1f}% of what its channel finds at"
                 f" {PACKETS_FOUND_DB:g} dB: {'passes' if channel_found and ratio >= SQUELCH_PCT else 'fails'}"
                 f" the rule's {SQUELCH_PCT:g}%.")
    return lines


def aprs_report(result: AprsMeasure, options: argparse.Namespace, started: datetime, first_load: str) -> list[str]:
    """The tables and what they were measured on, in Markdown."""
    levels = ", ".join(f"{level:g}" for level in afsk_modulator.LEVELS_DB)
    twists = ", ".join(f"{twist:.1f}" for twist in afsk_modulator.TWISTS_DB)
    lines = [
        "# APRS's decoding: processor time and packets found (its spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {len(result.runs)} runs of {options.packets} packets near the"
        f" channel's centre and as many {FAR_OFFSET_HZ / 1e3:g} kHz off; seeds {options.seed} to"
        f" {options.seed + len(result.runs) - 1}; then {result.noise_s:g} s of noise alone.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- The scene: fictitious stations' packets, {afsk_modulator.PREAMBLE_FLAGS} flags before each, sent as FM"
        f" with {afsk_modulator.DEVIATION_HZ / 1e3:g} kHz of peak deviation, one after another with"
        f" {afsk_modulator.GAP_S[0]:g} to {afsk_modulator.GAP_S[1]:g} s of quiet between them; at C/N of"
        f" {levels} dB in {afsk_modulator.NOISE_BANDWIDTH_HZ / 1e3:g} kHz, and with the space tone {twists} dB"
        f" above the mark (a flat transmitter, and one that pre-emphasises), in turn; carriers within"
        f" {afsk_modulator.OFFSET_HZ / 1e3:g} kHz of the channel's centre; {APRS_RATE_HZ / 1e3:g} kS/s.",
        f"- The ways to listen: {CHANNEL}, {CHANNEL_WIDTH_HZ / 1e3:g} kHz at {CHANNEL_SAMPLES_HZ / 1e3:g} kS/s"
        f" then the plugin's FM discriminator, and beside it {WIDE_CHANNEL_HZ / 1e3:g} kHz wide, for the ISS's"
        " Doppler; Radiolack's NFM demodulator, the VFO's audio, with the squelch"
        " open or automatic. The AFSK demodulator at 12 kHz.",
        "",
        "## Verdicts",
        "",
        *aprs_verdicts(result),
        "",
        "## Processor time",
        "",
        f"Back to back, in % of one core per second of signal: the AFSK demodulator on the VFO's audio, and its"
        f" channel from {megas(RECEIVER_RATE_HZ)} MS/s, the channel's filter and the discriminator included;"
        f" {options.seconds:g} s each run.",
        "",
        "| Run | From the VFO's audio | From its channel | Load average |",
        "| --- | --- | --- | --- |",
    ]
    for number, run in enumerate(result.runs, 1):
        lines.append(f"| {number} | {run.vfo_pct:.2f} | {run.channel_pct:.2f} | {run.load} |")
    lines += [
        "",
        "## Packets found",
        "",
        "Near the channel's centre: at each C/N and twist, the packets sent, then those found each way.",
        "",
        "| C/N (dB) | Twist (dB) | Sent | " + " | ".join(title(way) for way in WAYS) + " |",
        "| --- | --- | --- | " + " | ".join("---" for _ in WAYS) + " |",
    ]
    cells = sorted(set().union(*(tally.sent for tally in result.near.values())))
    for level, twist in cells:
        sent = result.near[CHANNEL].sent[(level, twist)]
        lines.append(f"| {level:g} | {twist:.1f} | {sent} | " + " | ".join(
            share(*result.near[way].at(level, twist)) for way in WAYS) + " |")
    lines += [
        "",
        f"{FAR_OFFSET_HZ / 1e3:g} kHz off the channel's centre, either side, both twists together:",
        "",
        "| C/N (dB) | Sent | " + " | ".join(title(way) for way in WAYS) + " |",
        "| --- | --- | " + " | ".join("---" for _ in WAYS) + " |",
    ]
    for level in sorted({cell[0] for cell in result.far[CHANNEL].sent}):
        _, sent = result.far[CHANNEL].at(level)
        lines.append(f"| {level:g} | {sent} | " + " | ".join(share(*result.far[way].at(level)) for way in WAYS)
                     + " |")
    lines += [
        "",
        "## Packets returned",
        "",
        "| Signal | Way | Returned | Not sent | Returned twice |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, group in (("Near the centre", result.near), (f"{FAR_OFFSET_HZ / 1e3:g} kHz off", result.far),
                        (f"Noise alone, {result.noise_s:g} s", result.noise)):
        for way, tally in group.items():
            lines.append(f"| {name} | {title(way)} | {tally.returned} | {tally.not_sent} | {tally.twice} |")
    return lines


def positive(kind: type) -> Callable[[str], object]:
    def parse(text: str) -> object:
        value = kind(text)
        if not value > 0:
            raise argparse.ArgumentTypeError(f"must be positive, not {text}")
        return value
    return parse


def rate_list(text: str) -> tuple[float, ...]:
    """Rates in MS/s, comma-separated, from 2 to 20."""
    try:
        rates = tuple(sorted({float(part) * 1e6 for part in text.split(",") if part.strip()}))
    except ValueError:
        raise argparse.ArgumentTypeError(f"not rates in MS/s: {text}") from None
    if not rates or not all(2_000_000.0 <= rate <= 20_000_000.0 for rate in rates):
        raise argparse.ArgumentTypeError(f"rates from 2 to 20 MS/s, not {text}")
    return rates


ADSB_ONLY = {"warmup_s": 1.0, "rates": RATES_HZ, "frames_per_s": FRAMES_PER_S}      # and their defaults
APRS_ONLY = {"packets": PACKETS, "noise_s": NOISE_S}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Measure a plugin's decoding on synthetic signals. ADS-B's decoding core, on a busy sky:"
                    " the processor time it takes, back to back and paced as a receiver delivers its blocks,"
                    " the frames it finds at each level over the noise, and any frame it returns that was not"
                    " sent. APRS's, on fictitious stations' packets: the processor time, back to back, the"
                    " packets found at each C/N on its channel and from the VFO's audio, any packet returned"
                    " that was not sent, over the noise alone too, and what the squelch loses. No receiver, no"
                    " network.")
    parser.add_argument("--plugin", choices=("adsb", "aprs"), default="adsb",
                        help="the plugin whose decoding is measured (default adsb)")
    parser.add_argument("--runs", type=positive(int), default=5, help="runs, each with fresh state (default 5)")
    parser.add_argument("--seconds", type=positive(float), default=10.0,
                        help="seconds of signal timed at each rate in each run and each measure (default 10)")
    parser.add_argument("--warmup-s", type=positive(float),
                        help="ADS-B: seconds of signal decoded first in each run, not timed (default 1)")
    parser.add_argument("--rates", type=rate_list,
                        help="ADS-B: sample rates in MS/s, comma-separated (default 2,2.4,3.2)")
    parser.add_argument("--frames-per-s", type=positive(float),
                        help="ADS-B: frames a second in the scene, on average (default 1000)")
    parser.add_argument("--packets", type=positive(int),
                        help=f"APRS: packets in each run, near the channel's centre and again off it"
                             f" (default {PACKETS})")
    parser.add_argument("--noise-s", type=positive(float),
                        help=f"APRS: seconds of noise alone decoded after the runs (default {NOISE_S:g})")
    parser.add_argument("--seed", type=int, default=1, help="the first run's seed (default 1)")
    parser.add_argument("--output", type=Path, help="also write the tables to this file")
    return parser


def parse_options(argv: Sequence[str] | None) -> argparse.Namespace:
    """The options, each plugin's own defaults filled in; another plugin's
    refused."""
    parser = build_parser()
    options = parser.parse_args(argv)
    own, other = (ADSB_ONLY, APRS_ONLY) if options.plugin == "adsb" else (APRS_ONLY, ADSB_ONLY)
    for name in other:
        if getattr(options, name) is not None:
            parser.error(f"--{name.replace('_', '-')} does not measure {options.plugin}")
    for name, default in own.items():
        if getattr(options, name) is None:
            setattr(options, name, default)
    return options


def main(argv: Sequence[str] | None = None, out: TextIO = sys.stdout, err: TextIO = sys.stderr,
         clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> int:
    """Run the measures; ``clock`` and ``sleep`` pace ADS-B's paced one."""
    options = parse_options(argv)
    keep_freed_memory()     # as Radiolack's processes do
    started = datetime.now(timezone.utc)
    first_load = load()
    if options.plugin == "aprs":
        return main_aprs(options, out, err, started, first_load)
    runs: list[Run] = []
    paced_runs: list[PacedRun] = []
    tallies = {rate: Tally() for rate in options.rates}
    activity: dict[float, list[Activity]] = {rate: [] for rate in options.rates}

    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        for number in range(options.runs):
            seed = options.seed + number
            progress(f"Run {number + 1} of {options.runs}, back to back")
            runs.append(measure(options.rates, options.seconds, options.warmup_s, options.frames_per_s, seed,
                                tallies, activity, progress))
            progress(f"Run {number + 1} of {options.runs}, paced")
            paced_runs.append(measure_paced(options.rates, options.seconds, options.warmup_s, options.frames_per_s,
                                            seed, clock, sleep, progress=progress))
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    text = "\n".join(report(runs, paced_runs, tallies, activity, options, started, first_load)) + "\n"
    return write_tables(text, options, out, err)


def main_aprs(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """APRS's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_aprs(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(aprs_report(result, options, started, first_load)) + "\n", options, out, err)


def write_tables(text: str, options: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Print the tables, and write them to ``--output`` if given."""
    out.write(text)
    if options.output is not None:
        try:
            options.output.write_text(text, encoding="utf-8")
        except OSError as error:
            print(f"Cannot write {options.output}: {error}", file=err)
            return EXIT_FAILED
    return EXIT_DONE


if __name__ == "__main__":
    sys.exit(main())
