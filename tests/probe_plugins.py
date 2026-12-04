"""Plugins made for the tests, never shipped (docs/design/plugins.md, pull
request 4): they report what reaches them, one for each input, and one
that a test holds back to fill its queue.

- ``PLUGIN`` ("probe") takes the receiver: its entity "receiver" counts
  the blocks and samples, with their rate, frequency and mean power; a
  message every ``every`` blocks; ``fail`` raises at the next block.
- ``CHANNEL`` ("probe_channel") takes a channel of ``width_hz`` at
  ``frequency_hz``, at 25 kHz: its entity "channel" gives the strongest
  frequency there.
- ``AUDIO`` ("probe_audio") takes the VFO's audio: its entity "audio"
  gives the rate and the largest sample.
- ``HELD`` ("probe_held") takes the receiver and waits, at each block,
  until a test sets ``RELEASE``; ``MADE`` counts its decoders.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping

import numpy as np

from radiolack.plugins.core import Block, ChannelInput, Output, Plugin, Setting, Value

RELEASE = threading.Event()
MADE: list[tuple[float, dict[str, Value]]] = []     # each "probe_held" decoder's rate and settings


class _Probe:
    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._settings = dict(settings)
        self._blocks = 0
        self._samples = 0

    def process(self, block: Block) -> Output:
        if self._settings.get("fail"):
            raise RuntimeError("the probe was asked to fail")
        self._blocks += 1
        self._samples += len(block.samples)
        output = Output(entities={"receiver": {
            "blocks": self._blocks, "samples": self._samples, "rate_hz": block.rate_hz,
            "frequency_hz": block.frequency_hz, "power": float(np.mean(np.abs(block.samples) ** 2)),
            "label": self._settings.get("label")}})
        if self._blocks % int(self._settings.get("every", 1)) == 0:
            output.messages.append({"block": self._blocks})
        return output


class _ChannelProbe:
    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._kept = np.zeros(0, np.complex64)

    def process(self, block: Block) -> Output | None:
        self._kept = np.concatenate((self._kept, block.samples))[-4096:]
        if len(self._kept) < 4096:
            return None
        spectrum = np.abs(np.fft.fft(self._kept * np.hanning(len(self._kept)))) ** 2
        offset_hz = float(np.fft.fftfreq(len(self._kept), 1 / block.rate_hz)[int(np.argmax(spectrum))])
        return Output(entities={"channel": {"strongest_hz": block.frequency_hz + offset_hz,
                                            "rate_hz": block.rate_hz}})


class _AudioProbe:
    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        pass

    def process(self, block: Block) -> Output:
        return Output(entities={"audio": {"rate_hz": block.rate_hz, "dtype": str(block.samples.dtype),
                                          "peak": float(np.max(np.abs(block.samples)))}})


class _Held:
    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        MADE.append((rate_hz, dict(settings)))

    def process(self, block: Block) -> Output:
        RELEASE.wait()
        return Output(messages=[{"samples": len(block.samples)}])


PLUGIN = Plugin(
    id="probe", name="Probe", family="open", input="receiver", rates=(1e3, 1e8), make=_Probe,
    settings=(Setting("every", "Message every", "number", 1, low=1, high=100, step=1, integer=True),
              Setting("label", "Label", "choice", "one", options=(("one", "One"), ("two", "Two"))),
              Setting("fail", "Fail", "bool", False)))

CHANNEL = Plugin(
    id="probe_channel", name="Channel probe", family="open", input="channel", rates=(20e3, 30e3),
    make=_ChannelProbe, views=("table",),
    settings=(Setting("frequency_hz", "Frequency", "number", 144_907_120.0, low=0.0, high=10.5e9),
              Setting("width_hz", "Width", "number", 10_000.0, low=1_000.0, high=20_000.0)),
    channel=lambda settings: ChannelInput(float(settings["frequency_hz"]), float(settings["width_hz"]), 25_000.0))

AUDIO = Plugin(id="probe_audio", name="Audio probe", family="private", input="audio", rates=(8e3, 48e3),
               make=_AudioProbe, views=("table",))

HELD = Plugin(id="probe_held", name="Held probe", family="open", input="receiver", rates=(1e3, 1e8), make=_Held,
              views=("journal",), settings=(Setting("label", "Label", "choice", "one",
                                                    options=(("one", "One"), ("two", "Two"))),))

NAMES = ("tests.probe_plugins", "tests.probe_plugins:CHANNEL", "tests.probe_plugins:AUDIO",
         "tests.probe_plugins:HELD")
