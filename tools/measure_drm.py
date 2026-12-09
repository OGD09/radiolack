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
check tells. Where Debian's ``libfaad_drm.so.2`` (package ``libfaad2``)
loads, the measure hands it each audio frame of the stream that the SDC
names, AAC only, and counts those that it accepts, its CRC passing;
otherwise it says that it counted none. The compiled Viterbi decoder is
the installed radiolack-drm's, or the library that ``RADIOLACK_DRM_LIBRARY``
names (``radiolack.drmlib``).

Broadcasts are other people's works: never commit a recording, nor the
labels that this measure prints.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from radiolack import drmlib, dsp  # noqa: E402
from radiolack.drm import coding  # noqa: E402
from radiolack.drm.receiver import MultiplexFrame, Receiver  # noqa: E402
from radiolack.drm.tables import FS  # noqa: E402

BLOCK_S = 0.1
FORMATS = {"cu8": (np.uint8, 127.5, 127.5), "ci8": (np.int8, 0.0, 128.0), "ci16_le": ("<i2", 0.0, 32768.0),
           "cf32_le": ("<f4", 0.0, 1.0)}
"""Each SigMF datatype that Radiolack writes: its type, offset and full scale."""

AAC_RATES = {1: 12000, 3: 24000}
"""The SDC's audio sampling rate codes that AAC uses here, in Hz."""

FAAD_CHANNELS = {(False, 0): 1, (False, 2): 2, (True, 0): 3, (True, 2): 4, (True, 1): 5}
"""libfaad_drm's channel setting from the SDC's SBR flag and audio mode."""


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


class FrameInfo(ctypes.Structure):
    """The beginning of libfaad's NeAACDecFrameInfo, the rest left as room."""
    _fields_ = [("bytesconsumed", ctypes.c_ulong), ("samples", ctypes.c_ulong), ("channels", ctypes.c_ubyte),
                ("error", ctypes.c_ubyte), ("samplerate", ctypes.c_ulong), ("rest", ctypes.c_ubyte * 256)]


class AacCheck:
    """Counts the AAC frames that libfaad_drm accepts in the multiplex
    frames' audio stream."""

    def __init__(self, library: ctypes.CDLL):
        self._library = library
        library.NeAACDecOpen.restype = ctypes.c_void_p
        library.NeAACDecInitDRM.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_ulong, ctypes.c_ubyte]
        library.NeAACDecDecode.restype = ctypes.c_void_p
        library.NeAACDecDecode.argtypes = [ctypes.c_void_p, ctypes.POINTER(FrameInfo), ctypes.c_char_p,
                                           ctypes.c_ulong]
        library.NeAACDecClose.argtypes = [ctypes.c_void_p]
        self._decoder: ctypes.c_void_p | None = None
        self._setting: tuple[int, int] | None = None
        self.accepted = 0
        self.sent = 0

    def close(self) -> None:
        if self._decoder is not None:
            self._library.NeAACDecClose(self._decoder)
            self._decoder = None

    def take(self, frame: MultiplexFrame) -> None:
        audio = frame.sdc.audio.get(frame.fac.short_id)
        multiplex = frame.sdc.multiplex
        if audio is None or audio.coding != 0 or multiplex is None or audio.stream >= len(frame.streams):
            return
        rate = AAC_RATES.get(audio.rate)
        channels = FAAD_CHANNELS.get((audio.sbr, audio.mode))
        if rate is None or channels is None:
            return
        if self._setting != (rate, channels):
            self.close()
            decoder = ctypes.c_void_p(self._library.NeAACDecOpen())
            if self._library.NeAACDecInitDRM(ctypes.byref(decoder), rate, channels) != 0:
                raise SystemExit("libfaad_drm refused the audio's setting")
            self._decoder, self._setting = decoder, (rate, channels)
        count = 10 if rate == 24000 else 5
        self.sent += count
        for payload in audio_frames(frame.streams[audio.stream], multiplex.streams[audio.stream].bytes_a, count):
            info = FrameInfo()
            self._library.NeAACDecDecode(self._decoder, ctypes.byref(info), payload, len(payload))
            self.accepted += info.error == 0


def audio_frames(data: bytes, bytes_a: int, count: int) -> list[bytes]:
    """An AAC audio superframe's frames, each its CRC byte then its bytes,
    as libfaad_drm takes them (ES 201 980, 5.3.1.1): the frames' borders,
    12 bits each but the last frame's, then each frame's more protected
    bytes and CRC, then the rest of each frame; none when the borders do
    not add up."""
    borders = count - 1
    head = (12 * borders + 4 * (borders % 2)) // 8
    bits = np.unpackbits(np.frombuffer(data[:head], np.uint8))
    ends = [int("".join(map(str, bits[12 * i:12 * i + 12])), 2) for i in range(borders)]
    payload = len(data) - head - count
    lengths = np.diff([0, *ends, payload])
    if payload <= 0 or np.any(lengths <= 0):
        return []
    high = max(0, (bytes_a - head - count) // count) if bytes_a else 0
    position, highs, crcs = head, [], []
    for _ in range(count):
        highs.append(data[position:position + high])
        crcs.append(data[position + high:position + high + 1])
        position += high + 1
    frames = []
    for length, front, crc in zip(lengths, highs, crcs):
        rest = int(length) - high
        if rest < 0:
            return []
        frames.append(crc + front + data[position:position + rest])
        position += rest
    return frames


@dataclass
class Result:
    iterations: int
    multiplex_frames: int
    lost: int
    accepted: int
    sent: int
    cpu: float
    labels: dict[int, str]
    state: str


def measure(samples: np.ndarray, viterbi: coding.Viterbi, iterations: int, faad: ctypes.CDLL | None) -> Result:
    receiver = Receiver(viterbi, iterations=iterations)
    check = AacCheck(faad) if faad is not None else None
    block = int(BLOCK_S * FS)
    frames = 0
    spent = 0.0
    for start in range(0, len(samples), block):
        begun = time.thread_time()
        found = receiver.feed(samples[start:start + block])
        spent += time.thread_time() - begun
        frames += len(found)
        if check is not None:
            for frame in found:
                check.take(frame)
    if check is not None:
        check.close()
    status = receiver.status
    return Result(iterations, frames, status.frames_lost, check.accepted if check else 0, check.sent if check else 0,
                  100 * spent / (len(samples) / FS), dict(status.labels), status.state)


def load_faad() -> ctypes.CDLL | None:
    try:
        return ctypes.CDLL("libfaad_drm.so.2")
    except OSError:
        return None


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
    faad = load_faad()
    lines = [f"Viterbi: {component.path}",
             "AAC check: libfaad_drm.so.2" if faad is not None else "AAC check: none, libfaad_drm.so.2 missing"]
    totals: dict[int, list[float]] = {value: [0, 0, 0, 0.0, 0.0] for value in arguments.iterations}
    for path in arguments.recording:
        samples, station = read(path, arguments.frequency, arguments.seconds)
        lines.append(f"\n{path.with_suffix('').name} at {station / 1e3:g} kHz, {len(samples) / FS:.1f} s")
        lines.append("iterations  multiplex frames  lost  AAC frames accepted  processor  state")
        for iterations in arguments.iterations:
            result = measure(samples, viterbi, iterations, faad)
            aac = f"{result.accepted}/{result.sent}" if faad is not None else "-"
            lines.append(f"{iterations:>10}  {result.multiplex_frames:>16}  {result.lost:>4}  {aac:>19}  "
                         f"{result.cpu:>8.1f}%  {result.state}")
            total = totals[iterations]
            total[0] += result.multiplex_frames
            total[1] += result.accepted
            total[2] += result.sent
            total[3] += result.cpu * len(samples) / FS
            total[4] += len(samples) / FS
    if len(arguments.recording) > 1:
        lines.append("\nAll recordings")
        lines.append("iterations  multiplex frames  AAC frames accepted  processor")
        for iterations, (frames, accepted, sent, cpu_s, seconds) in totals.items():
            aac = f"{int(accepted)}/{int(sent)}" if faad is not None else "-"
            lines.append(f"{iterations:>10}  {int(frames):>16}  {aac:>19}  {cpu_s / seconds:>8.1f}%")
    report = "\n".join(lines)
    print(report)
    if arguments.output is not None:
        arguments.output.write_text(report + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
