"""Weather fax, the twelfth plugin (docs/design/plugins.md, Weather fax): the
weather charts that stations send on shortwave, through ``fax``'s blocks.
Received only.

Listen takes one station's channel, the receiver's samples of 3 kHz around
the signal's middle, the VFO free, or the audio that the VFO plays in USB,
which it brings to the same place (``CENTRE_HZ``). The station is one
of ``web/fax-stations.json``'s, a public list whose name and date it gives,
which says whether a frequency is the signal's middle or a receiver's dial
in USB, ``CENTRE_HZ`` below (``Station``); or another frequency typed, the
middle. None is chosen at first: the plugin waits. The receiver may be
reserved for the station (``_reservation``).

What it shows as it decodes (``core.Live``): the signal's spectrum from 1000
to 2800 Hz as a receiver in USB plays it, for the tuning indicator, a few
times a second; the station, whether a signal is heard and the stage, a
chart's start, its phasing or its lines; and the chart being received, in
grey, its lines as they come, its room growing by ``ROOM`` lines as nothing
tells its length beforehand. Each chart that ends, by its tone or cut short,
goes to the gallery, with a message, the journal's line.

The samples that its input lost are heard as silence, up to the minute
that ends a chart, as a recording's holes are, told by its blocks' times
(``FaxPlugin._missing``); a chart ends likewise once nothing has come for as
long (``idle``). Each line's length follows the receiver's frequency
correction (``core.Block.rate_scale``).

Its settings: Listen, Station, Another frequency, Speed and Index of
cooperation, automatic or imposed, and Save every chart, off by default,
which saves each into the recordings folder as it ends (plugins/host.py).

A chart is shifted and straightened by hand (``fax.corrected``, the core's
``Plugin.adjust``), its lines staying as received.
"""

from __future__ import annotations

import functools
import itertools
import json
import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from . import fax
from .core import Block, ChannelInput, Live, Output, Picture, Plugin, Reservation, Setting, Value

log = logging.getLogger(__name__)

ID = "fax"
NAME = "Weather fax"
RATE_HZ = fax.CHANNEL_RATE_HZ
RATE_TOLERANCE = 0.005          # the VFO's audio, at the nearest rate to 12 kHz that a receiver's gives
CENTRE_HZ = 1_900.0             # the signal's middle, as a receiver in USB plays it on a station's dial
STATIONS_FILE = Path(__file__).parents[1] / "web" / "fax-stations.json"

IMAGES = 50                     # the gallery keeps the latest charts
ROOM = 512                      # lines, by which the chart being received grows
HOLE_S = 0.02                   # a recording's block this far from the previous one's end follows a hole
SPECTRUM_HZ = (1_000.0, 2_800.0)        # the tuning indicator's span
SPECTRUM_SIZE = 1_024           # samples in its FFT: 11.7 Hz a bin
SPECTRUM_EVERY_S = 0.2          # computed again after this much signal
SPECTRUM_FLOOR_DB = -120.0      # the lowest level it gives
_KEYS = itertools.count(1)      # the charts' keys, never given twice in a process

# A receiver reserved for it: at one of AIS's rates, the first that it takes, centred above the station, whose signal
# is then off the receiver's own at its centre; no lower than an RTL-SDR in direct sampling tunes, half its rate, while
# the lowest of these rates still holds the station, 148 kHz among them.
RESERVED_RATES_HZ = (1_024_000.0, 1_200_000.0, 1_400_000.0, 1_800_000.0, 2_000_000.0, 2_048_000.0, 2_400_000.0,
                     2_500_000.0, 3_000_000.0, 6_000_000.0)
RESERVED_OFFSET_HZ = 94_000.0
RESERVED_LOWEST_HZ = 600_000.0
RESERVED_SHARE = 0.9            # of half the span, within the receiver's own filter

CHANNEL, AUDIO = "channel", "audio"     # Listen's: the core's inputs
AUTOMATIC, NONE = "auto", "none"
NO_CHANNEL = "no station to receive: choose one, or type another frequency, in its settings"


@dataclass(frozen=True)
class Station:
    """A station of the list, on one frequency: its ``name`` and
    ``country``, and its signal's middle."""

    id: str
    name: str
    country: str
    frequency_hz: float

    @property
    def value(self) -> str:
        """What the Station setting keeps: two stations may share a
        frequency."""
        return f"{self.id}:{self.frequency_hz:.0f}"


def khz_text(frequency_hz: float) -> str:
    """A frequency in kilohertz, to the hertz: "13882.5"."""
    return f"{frequency_hz / 1e3:.3f}".rstrip("0").rstrip(".")


@functools.lru_cache(maxsize=1)
def stations() -> tuple[Station, ...]:
    """The stations that Radiolack ships, a frequency each, none when their
    file does not read, which the output says."""
    try:
        listed = json.loads(STATIONS_FILE.read_text(encoding="utf-8"))["stations"]
        above = {"middle": 0.0, "dial": CENTRE_HZ}
        return tuple(Station(each["id"], each["name"], each["country"], frequency_hz + above[each["given"]])
                     for each in listed for frequency_hz in each["frequencies_hz"])
    except (OSError, ValueError, TypeError, KeyError) as error:
        log.warning("the weather fax's list of stations does not read: %s", error)
        return ()


LISTEN = Setting("listen", "Listen", "choice", CHANNEL,
                 options=((CHANNEL, "A station, the VFO free"), (AUDIO, "The VFO's audio in USB")))
STATION = Setting("station", "Station", "choice", NONE, options=(
    (NONE, "None chosen"), *((each.value, f"{each.name}, {khz_text(each.frequency_hz)} kHz") for each in stations())))
OTHER = Setting("other_hz", "Another frequency", "number", 0, low=0, high=30_000_000, integer=True, hint="Off")
SPEED = Setting("speed", "Speed", "choice", AUTOMATIC, options=(
    (AUTOMATIC, "Automatic"), *((str(each), f"{each} lines a minute") for each in fax.SPEEDS)))
INDEX = Setting("index", "Index of cooperation", "choice", AUTOMATIC, options=(
    (AUTOMATIC, "Automatic"), *((str(each), str(each)) for each in fax.INDEXES)))
SAVE_ALL = Setting("save_all", "Save every chart", "bool", False)
SETTINGS = (LISTEN, STATION, OTHER, SPEED, INDEX, SAVE_ALL)


def station_of(settings: Mapping[str, Value]) -> Station | None:
    """The station chosen, None while another frequency is typed."""
    if settings.get(OTHER.key, OTHER.default):
        return None
    chosen = settings.get(STATION.key, NONE)
    return next((each for each in stations() if each.value == chosen), None)


def _channel(settings: Mapping[str, Value]) -> ChannelInput | None:
    """Its channel: around the frequency typed, else the station's."""
    station = station_of(settings)
    frequency_hz = float(settings.get(OTHER.key, OTHER.default)) if station is None else station.frequency_hz
    if not frequency_hz > 0:
        return None
    return ChannelInput(frequency_hz, fax.CHANNEL_WIDTH_HZ, RATE_HZ, transition_hz=fax.TRANSITION_HZ)


def _reservation(settings: Mapping[str, Value]) -> Reservation:
    """Where a receiver reserved for it tunes. Raises ValueError, saying
    why, while its settings give no station."""
    channel = _channel(settings)
    if channel is None:
        raise ValueError(f"{NAME} cannot reserve the receiver: {NO_CHANNEL}")
    lowest_hz = min(RESERVED_LOWEST_HZ,
                    channel.frequency_hz + RESERVED_SHARE * RESERVED_RATES_HZ[0] / 2 - channel.width_hz / 2)
    centre_hz = max(channel.frequency_hz + RESERVED_OFFSET_HZ, lowest_hz)
    return Reservation(centre_hz, RESERVED_RATES_HZ, 2 * (centre_hz - channel.frequency_hz) + channel.width_hz)


class FaxPlugin:
    """The plugin's decoder (module docstring), on blocks of its channel or
    of the VFO's audio."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        def imposed(setting: Setting) -> int | None:
            chosen = settings.get(setting.key, AUTOMATIC)
            return None if chosen == AUTOMATIC else int(chosen)

        self._decoder = fax.FaxDecoder(imposed(SPEED), imposed(INDEX))
        self._station = station_of(settings) if settings.get(LISTEN.key, LISTEN.default) == CHANNEL else None
        self._frequency_hz = 0.0            # the signal's middle
        self._turns = 0.0                   # of the VFO's audio brought down to its middle, so far
        self._end_s = 0.0                   # when the latest sample was read, as ``time.time()``
        self._current: tuple[fax.Chart, str, float] | None = None       # the chart being received, its key and start
        self._recent = np.zeros(SPECTRUM_SIZE, np.complex64)
        self._since_spectrum = SPECTRUM_SIZE
        self._spectrum: list[float] = []
        self._window = np.hanning(SPECTRUM_SIZE).astype(np.float32)
        frequencies = np.fft.fftshift(np.fft.fftfreq(SPECTRUM_SIZE, 1 / rate_hz)) + CENTRE_HZ
        self._bins = np.flatnonzero((frequencies >= SPECTRUM_HZ[0]) & (frequencies <= SPECTRUM_HZ[1]))

    def process(self, block: Block) -> Output:
        samples, self._frequency_hz = block.samples, block.frequency_hz
        if not np.iscomplexobj(samples):
            samples = self._brought_down(samples, block.rate_hz)
            self._frequency_hz += CENTRE_HZ
        lost_s = self._missing(block)
        self._decoder.clock = block.rate_hz / RATE_HZ * block.rate_scale
        self._end_s = block.time_s
        output = Output()
        self._give(self._decoder.process(samples, lost_s), output)
        self._keep(samples, block.rate_hz)
        output.live = self._live()
        return output

    def idle(self, time_s: float, context: Any) -> Output | None:
        """Nothing comes any more, its station out of the span or the
        receiver silent: the chart being received ends as one whose signal
        went."""
        if self._decoder.receiving is None or time_s - self._end_s <= fax.QUIET_S:
            return None
        output = self.finish()
        output.live = self._live()
        return output

    def finish(self) -> Output:
        """The core drops the decoder, or its recording ends: the chart
        being received goes to the gallery, cut short."""
        output = Output()
        self._give(self._decoder.finish(), output)
        return output

    def _brought_down(self, audio: np.ndarray, rate_hz: float) -> np.ndarray:
        """The VFO's audio as its channel gives it: its middle at 0 Hz. What
        a real signal has below 0 Hz falls outside the decoder's filter."""
        turns = self._turns + np.arange(len(audio)) * (CENTRE_HZ / rate_hz)
        self._turns = (self._turns + len(audio) * CENTRE_HZ / rate_hz) % 1.0
        return (audio * np.exp(-2j * np.pi * turns)).astype(np.complex64)

    def _missing(self, block: Block) -> float:
        """The seconds missing before ``block``. On a recording, its times
        alone tell them, one that goes back being another stretch."""
        if not block.recorded:
            return block.lost_s
        if not self._end_s:
            return 0.0
        hole_s = block.time_s - len(block.samples) / block.rate_hz - self._end_s
        return 0.0 if abs(hole_s) <= HOLE_S else hole_s if hole_s > 0 else 2 * fax.QUIET_S

    @property
    def _name(self) -> str:
        """What names its charts: the station, else its frequency."""
        return f"{khz_text(self._frequency_hz)} kHz" if self._station is None else self._station.name

    def _live(self) -> Live:
        receiving = self._decoder.receiving
        picture = None
        if receiving is None:
            self._current = None
        elif receiving.lines:
            picture = self._picture(receiving, min(ROOM * (receiving.lines // ROOM + 1), fax.LINES_MAX))
        return Live({"spectrum_hz": list(SPECTRUM_HZ), "spectrum": self._spectrum,
                     "station": None if self._station is None else self._station.name,
                     "frequency_hz": round(self._frequency_hz), "dial_hz": round(self._frequency_hz - CENTRE_HZ),
                     "signal": self._decoder.signal, "stage": self._decoder.stage}, picture)

    def _give(self, ended: list[fax.Chart], output: Output) -> None:
        """The charts that ended into ``output``, each with a message."""
        for chart in ended:
            picture = self._picture(chart, chart.lines)
            output.pictures.append(picture)
            output.messages.append({
                "says": _line(self._name, chart), **{key: picture.fields[key] for key in (
                    "station", "frequency_hz", "lines", "speed", "index", "found", "complete", "ended")}})
            self._current = None

    def _picture(self, chart: fax.Chart, height: int) -> Picture:
        """``chart`` as the core keeps it, its key and its start, a time,
        fixed at its first sight."""
        if self._current is None or self._current[0] is not chart:
            self._current = (chart, str(next(_KEYS)), self._end_s - (self._decoder.now_s - chart.start_s))
        _, key, started_s = self._current
        fields: dict[str, Any] = {
            "station": None if self._station is None else self._station.name,
            "frequency_hz": round(self._frequency_hz), "speed": chart.speed, "index": chart.index,
            "lines": chart.lines, "seconds": round(chart.lines * 60 / chart.speed, 1), "found": chart.found,
            "framed": chart.framed, "tuning_hz": round(chart.tuning_hz, 1), "lost_s": round(chart.lost_s, 1)}
        if chart.ended is not None:
            fields.update(complete=chart.complete, ended=chart.ended)
        return Picture(key, started_s, self._name, chart.pixels, height, fields)

    def _keep(self, samples: np.ndarray, rate_hz: float) -> None:
        """Keep the latest samples, and compute the tuning indicator's
        spectrum again once SPECTRUM_EVERY_S of them came."""
        self._recent = np.concatenate((self._recent, samples[-SPECTRUM_SIZE:]))[-SPECTRUM_SIZE:]
        self._since_spectrum += len(samples)
        if self._since_spectrum < SPECTRUM_EVERY_S * rate_hz:
            return
        self._since_spectrum = 0
        power = np.abs(np.fft.fftshift(np.fft.fft(self._recent * self._window))[self._bins]) ** 2
        levels = 10 * np.log10(np.maximum(power / (SPECTRUM_SIZE / 2) ** 2, 1e-30))
        self._spectrum = [round(float(level), 1) for level in np.maximum(levels, SPECTRUM_FLOOR_DB)]


def _line(name: str, chart: fax.Chart) -> str:
    """The journal's line of a chart that ended: "Port Alder, joined late,
    922 lines, incomplete"."""
    return ", ".join([name, *([] if chart.framed else ["joined late"]),
                      f"{chart.lines} line{'' if chart.lines == 1 else 's'}",
                      "complete" if chart.complete else "incomplete"])


PLUGIN = Plugin(
    id=ID, name=NAME, family="open", input=CHANNEL,
    rates=(RATE_HZ * (1 - RATE_TOLERANCE), RATE_HZ * (1 + RATE_TOLERANCE)),
    make=FaxPlugin, settings=SETTINGS, views=("images", "journal"), input_setting=LISTEN.key, modes=("USB",),
    channel=_channel, reserve=_reservation, no_channels=NO_CHANNEL,
    entity_names=("chart", "charts"), images=IMAGES, save_images=SAVE_ALL.key, adjust=fax.corrected)
