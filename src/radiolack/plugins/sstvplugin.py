"""SSTV, the fourth plugin (docs/design/plugins.md, SSTV, the fourth plugin,
pull request 4): the VFO's audio at 12 kHz in NFM, AM, SAM, USB or LSB
into images, through ``sstv``'s blocks.

What it shows as it decodes (``core.Live``): the audio's spectrum from 1000
to 2500 Hz, for the tuning indicator, a few times a second, and the image
being received, its rows as they come, with its mode, how it was found
(its VIS or its sync pulses), its rows and lines, the time it has left,
the tuning's error and the clock's that the decoder corrects, its silent
audio, which NFM's squelch cuts, and its lost audio (``core.Block.lost_s``),
which the decoder hears as silence so that the image goes on after it;
its key and start, fixed at its first sight, which the decoder's fit
would move. Each image that ends,
complete or cut short, by its ``finish`` too, goes to the gallery, with
its mode, its frequency and the VFO's mode, and the call sign of its FSK
ID, which comes after it at times (``Output.amended``); a message tells
each, the journal's line. Its settings: Mode, Automatic or one mode imposed, and Save every
image, off by default, which saves each image into the recordings folder
as it ends (plugins/host.py); and its transmit function, Send an image
(sstvsend.py), shown greyed.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping

import numpy as np

from . import sstv, sstvsend
from .core import Block, Live, Output, Picture, Plugin, Setting, TransmitFunction, Value

RATE_HZ = sstv.AUDIO_RATE_HZ
MODES = ("NFM", "AM", "SAM", "USB", "LSB")     # the VFO's modes that carry SSTV's audio
AUTOMATIC = "auto"
IMAGES = 50                     # the gallery keeps the latest images
SPECTRUM_HZ = (1000.0, 2500.0)  # the tuning indicator's span
SPECTRUM_SIZE = 1024            # samples in its FFT: 11.7 Hz a bin at 12 kHz
SPECTRUM_EVERY_S = 0.2          # computed again after this much audio
SPECTRUM_FLOOR_DB = -120.0      # the lowest level it gives
LOST_MAX_S = sstv.KEEP_S        # lost audio heard as silence, at most: nothing heard before it counts beyond
_KEYS = itertools.count(1)      # the images' keys, never given twice in a process

MODE = Setting("mode", "Mode", "choice", AUTOMATIC,
               options=((AUTOMATIC, "Automatic"), *((mode.name, mode.name) for mode in sstv.MODES)))
SAVE_ALL = Setting("save_all", "Save every image", "bool", False)


class SstvPlugin:
    """The plugin's decoder (module docstring): ``sstv.SstvDecoder`` on the
    blocks of audio, their samples counted so that each image's start is
    a time."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        chosen = settings.get("mode", AUTOMATIC)
        self._decoder = sstv.SstvDecoder(rate_hz, None if chosen == AUTOMATIC else str(chosen))
        self._rate_hz = rate_hz
        self._samples = 0           # the audio's samples so far, the silence in place of lost ones among them
        self._recent = np.zeros(SPECTRUM_SIZE, np.float32)
        self._since_spectrum = SPECTRUM_SIZE
        self._spectrum: list[float] = []
        self._window = np.hanning(SPECTRUM_SIZE).astype(np.float32)
        frequencies = np.fft.rfftfreq(SPECTRUM_SIZE, 1 / rate_hz)
        self._bins = np.flatnonzero((frequencies >= SPECTRUM_HZ[0]) & (frequencies <= SPECTRUM_HZ[1]))
        # The image being received, its key and its start, a time, fixed at
        # its first sight: the decoder's fit moves its start in the samples
        # at every pulse; and the latest that ended, which its FSK ID amends.
        self._current: tuple[sstv.Image, str, float] | None = None
        self._ended: tuple[sstv.Image, str] | None = None
        self._latest: tuple[float, float, str | None] = (0.0, 0.0, None)  # the latest block's end, frequency, mode

    def process(self, block: Block) -> Output:
        audio = np.asarray(block.samples, np.float32)
        # One sample at least: the clock may tell almost nothing of a short loss.
        lost = math.ceil(min(block.lost_s, LOST_MAX_S) * self._rate_hz)
        self._samples += lost + len(audio)
        ended = self._decoder.process(audio, lost)
        self._keep(audio)
        self._latest = (block.time_s, block.frequency_hz, block.mode)
        output = Output()
        self._give(ended, output)
        for image in self._decoder.identified:
            if self._ended is not None and self._ended[0] is image:
                output.amended[self._ended[1]] = {"fsk_id": image.fsk_id}
            output.messages.append({"says": f"FSK ID {image.fsk_id}, after {image.mode.name}",
                                    "mode": image.mode.name, "fsk_id": image.fsk_id})
        receiving = self._decoder.receiving
        output.live = Live({"spectrum_hz": list(SPECTRUM_HZ), "spectrum": self._spectrum,
                            "mode": None if self._decoder.forced is None else self._decoder.forced.name},
                           None if receiving is None else self._picture(receiving, block.time_s, whole=False))
        return output

    def finish(self) -> Output:
        """The core drops the decoder (``core.Decoder``): the image being
        received ends, cut short, and goes to the gallery."""
        output = Output()
        self._give(self._decoder.finish(), output)
        return output

    def _give(self, ended: list[sstv.Image], output: Output) -> None:
        """The images that ended into ``output``, each with a message."""
        end_s, frequency_hz, _ = self._latest
        for image in ended:
            picture = self._picture(image, end_s, whole=True)
            picture.fields["frequency_hz"] = frequency_hz
            output.pictures.append(picture)
            output.messages.append({"says": _line(image), "mode": image.mode.name, "found": image.found,
                                    "complete": image.complete, "frequency_hz": frequency_hz,
                                    "fsk_id": image.fsk_id})
            self._current, self._ended = None, (image, picture.key)

    def _picture(self, image: sstv.Image, end_s: float, whole: bool) -> Picture:
        """``image`` as the core keeps it, its start a time: ``whole`` once
        it ended, its rows decoded alone."""
        if self._current is None or self._current[0] is not image:
            self._current = (image, str(next(_KEYS)), end_s - (self._samples - image.start) / self._rate_hz)
        _, key, started = self._current
        mode = image.mode
        period_s = mode.line_ms / 1000 * (1 + image.clock_error)
        lines_left = (mode.height - image.rows) / mode.rows_per_line
        fields = {"mode": mode.name, "found": image.found, "rows": image.rows, "lines": mode.lines,
                  "line": image.rows // mode.rows_per_line, "complete": image.complete,
                  "tuning_hz": round(image.tuning_hz, 1), "clock_error": round(image.clock_error, 6) + 0.0,
                  "fsk_id": image.fsk_id, "muted_s": round(image.muted_s, 1), "lost_s": round(image.lost_s, 1),
                  "vfo_mode": self._latest[2]}
        if not whole:
            fields["left_s"] = round(max(0.0, lines_left * period_s), 1)
        rows = image.rows if whole else min(image.rows, mode.height)
        return Picture(key, started, mode.name, image.pixels[:rows], mode.height, fields)

    def _keep(self, audio: np.ndarray) -> None:
        """Keep the latest audio, and compute the tuning indicator's
        spectrum again once SPECTRUM_EVERY_S of it came."""
        if len(audio) >= SPECTRUM_SIZE:
            self._recent[:] = audio[-SPECTRUM_SIZE:]
        elif len(audio):
            self._recent = np.roll(self._recent, -len(audio))
            self._recent[-len(audio):] = audio
        self._since_spectrum += len(audio)
        if self._since_spectrum < SPECTRUM_EVERY_S * self._rate_hz:
            return
        self._since_spectrum = 0
        power = np.abs(np.fft.rfft(self._recent * self._window)[self._bins]) ** 2
        levels = 10 * np.log10(np.maximum(power / (SPECTRUM_SIZE / 2) ** 2, 1e-30))
        self._spectrum = [round(float(level), 1) for level in np.maximum(levels, SPECTRUM_FLOOR_DB)]


def _line(image: sstv.Image) -> str:
    """The journal's line of an image that ended."""
    parts = [image.mode.name, "by its VIS" if image.found == "VIS" else "by its sync pulses",
             "complete" if image.complete else f"incomplete, {image.rows} of {image.mode.height} rows"]
    if image.fsk_id:
        parts.append(f"FSK ID {image.fsk_id}")
    return ", ".join(parts)


PLUGIN = Plugin(
    id="sstv", name="SSTV", family="open", input="audio", rates=(RATE_HZ, RATE_HZ),
    make=SstvPlugin, settings=(MODE, SAVE_ALL), views=("images", "journal"), modes=MODES,
    entity_names=("image", "images"), images=IMAGES, save_images=SAVE_ALL.key,
    # Shown greyed: Radiolack does not transmit (plugins.md, Sending an image, greyed).
    transmit=(TransmitFunction(sstvsend.ID, "Send an image", "An image with your call sign over it and in its FSK ID",
                               settings=(("Mode", sstvsend.SETTINGS.mode), ("Image", "None chosen"))),))
