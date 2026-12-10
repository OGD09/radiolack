#!/usr/bin/env python3
"""Measure DRM's channel decoder on I/Q recordings: the frames that it
decodes against its processor time, for each number of decoding
iterations (docs/design/later-milestones.md, section 6, Decisions: the
number of iterations is set by this measure on the owner's recordings).

Each recording is a SigMF pair that Radiolack's I/Q recording writes,
read whole: its samples are shifted so that ``--frequency``, the
station's, comes to 0 Hz and brought to 48 kHz as the radio's front filter
does (``radiolack.dsp.FftFilter``), then fed to ``radiolack.drm.Receiver``
in blocks of 0.1 s, once per number of iterations. The processor time is
the receiver's alone, this thread's (``time.thread_time``), per second of
signal, as a percentage of one core; the front filter is not counted, the
radio running it in every mode.

A multiplex frame decoded may still carry wrong bits: the audio's own
check tells. Each multiplex frame goes to ``radiolack.drm.audio``'s
decoder, whose audio frames that pass their check are counted against all
those sent: AAC through Debian's ``libfaad_drm.so.2`` (package
``libfaad2``), xHE-AAC through FFmpeg 7.1 or later; where the audio cannot
play, the report says why. The audio's processor time is counted apart.
The compiled Viterbi decoder is the installed radiolack-drm's, or the
library that ``RADIOLACK_DRM_LIBRARY`` names (``radiolack.drmlib``).

Broadcasts are other people's works: never commit a recording, nor the
labels that this measure prints.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from radiolack import drmlib, dsp  # noqa: E402
from radiolack.drm import coding  # noqa: E402
from radiolack.drm.audio import AudioDecoder  # noqa: E402
from radiolack.drm.receiver import Receiver  # noqa: E402
from radiolack.drm.tables import FS  # noqa: E402

BLOCK_S = 0.1
FORMATS = {"cu8": (np.uint8, 127.5, 127.5), "ci8": (np.int8, 0.0, 128.0), "ci16_le": ("<i2", 0.0, 32768.0),
           "cf32_le": ("<f4", 0.0, 1.0)}
"""Each SigMF datatype that Radiolack writes: its type, offset and full scale."""


def read(path: Path, frequency_hz: float | None, seconds: float | None) -> tuple[np.ndarray, float]:
    """The recording's samples at 48 kHz, the station at 0 Hz, and the
    station's frequency."""
    data = path.with_suffix(".sigmf-data")
    meta = json.loads(path.with_suffix(".sigmf-meta").read_text())
    datatype = meta["global"]["core:datatype"]
    if datatype not in FORMATS:
        raise SystemExit(f"{data}: datatype {datatype} is not one that Radiolack writes")
    kind, offset, scale = FORMATS[datatype]
    scale = float(meta["global"].get("radiolack:full_scale", scale))
    rate = float(meta["global"]["core:sample_rate"])
    centre = float(meta["captures"][0]["core:frequency"])
    station = centre if frequency_hz is None else frequency_hz
    raw = np.fromfile(data, dtype=kind)
    if seconds is not None:
        raw = raw[:2 * int(seconds * rate)]
    up, down = dsp.rate_ratio(rate, FS)
    if rate * up / down != FS:
        raise SystemExit(f"{data}: {rate:g} S/s does not come to 48 kHz exactly")
    front = dsp.FftFilter(dsp.lowpass(6000.0, 4000.0, rate), rate, up=up, down=down)
    front.set_shift(station - centre)
    pieces = []
    step = 2 * int(rate)
    for start in range(0, len(raw), step):
        chunk = (raw[start:start + step].astype(np.float32) - offset) / scale
        pieces.append(front.process((chunk[0::2] + 1j * chunk[1::2]).astype(np.complex64)))
    return np.concatenate(pieces), station


@dataclass
class Result:
    iterations: int
    multiplex_frames: int
    lost: int
    audio_frames: int
    audio_bad: int
    unsupported: str | None
    cpu: float
    audio_cpu: float
    state: str


def measure(samples: np.ndarray, viterbi: coding.Viterbi, iterations: int) -> Result:
    receiver = Receiver(viterbi, iterations=iterations)
    audio = AudioDecoder()
    block = int(BLOCK_S * FS)
    frames = 0
    spent = audio_spent = 0.0
    for start in range(0, len(samples), block):
        begun = time.thread_time()
        found = receiver.feed(samples[start:start + block])
        spent += time.thread_time() - begun
        frames += len(found)
        begun = time.thread_time()
        for frame in found:
            audio.take(frame)
        audio_spent += time.thread_time() - begun
    audio.close()
    seconds = len(samples) / FS
    return Result(iterations, frames, receiver.status.frames_lost, audio.status.frames, audio.status.frames_bad,
                  audio.status.unsupported, 100 * spent / seconds, 100 * audio_spent / seconds, receiver.status.state)


def parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("recording", type=Path, nargs="+", help="a SigMF recording's .sigmf-data or .sigmf-meta")
    parser.add_argument("--frequency", type=float, help="the station's frequency in Hz: the recording's centre "
                        "by default")
    parser.add_argument("--iterations", default="0,1,2", help="the numbers of iterations, comma-separated")
    parser.add_argument("--seconds", type=float, help="only the recordings' first seconds")
    parser.add_argument("--output", type=Path, help="also write the report there")
    arguments = parser.parse_args(argv)
    try:
        arguments.iterations = [int(value) for value in arguments.iterations.split(",")]
    except ValueError:
        parser.error("--iterations takes whole numbers, comma-separated")
    if any(value < 0 for value in arguments.iterations):
        parser.error("--iterations cannot be negative")
    if arguments.seconds is not None and arguments.seconds <= 0:
        parser.error("--seconds must be positive")
    return arguments


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)
    try:
        component = drmlib.load()
    except drmlib.Unavailable as error:
        print(f"no Viterbi decoder: {error}", file=sys.stderr)
        return 1
    viterbi = coding.Viterbi(component.library)
    lines = [f"Viterbi: {component.path}"]
    totals: dict[int, list[float]] = {value: [0, 0, 0, 0.0, 0.0] for value in arguments.iterations}
    for path in arguments.recording:
        samples, station = read(path, arguments.frequency, arguments.seconds)
        lines.append(f"\n{path.with_suffix('').name} at {station / 1e3:g} kHz, {len(samples) / FS:.1f} s")
        lines.append("iterations  multiplex frames  lost  audio frames decoded  processor  audio  state")
        reasons = set()
        for iterations in arguments.iterations:
            result = measure(samples, viterbi, iterations)
            if result.unsupported:
                reasons.add(result.unsupported)
            decoded = f"{result.audio_frames}/{result.audio_frames + result.audio_bad}"
            lines.append(f"{iterations:>10}  {result.multiplex_frames:>16}  {result.lost:>4}  {decoded:>20}  "
                         f"{result.cpu:>8.1f}%  {result.audio_cpu:>4.1f}%  {result.state}")
            total = totals[iterations]
            total[0] += result.multiplex_frames
            total[1] += result.audio_frames
            total[2] += result.audio_frames + result.audio_bad
            total[3] += result.cpu * len(samples) / FS
            total[4] += len(samples) / FS
        lines.extend(f"audio: {reason}" for reason in sorted(reasons))
    if len(arguments.recording) > 1:
        lines.append("\nAll recordings")
        lines.append("iterations  multiplex frames  audio frames decoded  processor")
        for iterations, (frames, decoded, sent, cpu_s, seconds) in totals.items():
            lines.append(f"{iterations:>10}  {int(frames):>16}  {f'{int(decoded)}/{int(sent)}':>20}  "
                         f"{cpu_s / seconds:>8.1f}%")
    report = "\n".join(lines)
    print(report)
    if arguments.output is not None:
        arguments.output.write_text(report + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
