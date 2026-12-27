"""Plugins made for the tests, never shipped (docs/design/plugins.md, pull
requests 4 and 5): they report what reaches them, one for each input, one
that a test holds back to fill its queue, and one that reserves its
receiver.

- ``PLUGIN`` ("probe") takes the receiver: its entity "receiver" counts
  the blocks and samples, with their rate, frequency and mean power, and
  carries ``GEOMETRY``, a line and an area across the antimeridian; a
  message every ``every`` blocks, and its journal's line, "block N";
  ``fail`` raises at the next block.
- ``CHANNEL`` ("probe_channel") takes a channel of ``width_hz`` at
  ``frequency_hz``, at 25 kHz: its entity "channel" gives the strongest
  frequency there.
- ``AUDIO`` ("probe_audio") takes the VFO's audio: its entity "audio"
  gives the rate and the largest sample.
- ``HELD`` ("probe_held") takes the receiver and waits, at each block,
  until a test sets ``RELEASE``; ``MADE`` counts its decoders.
- ``RESERVING`` ("probe_reserving") takes the receiver as ``PLUGIN``
  does, and reserves it at ``centre_hz``, at ``RESERVED_RATES_HZ``, the
  first rate first.
- ``LISTENING`` ("probe_listening") takes a channel or the VFO's audio in
  NFM, as its ``listen`` setting chooses, its channel at ``frequency_hz``,
  which the band plan gives (``planned``), none at 0: its entity "heard"
  gives what reaches it, the rate, the mode and the samples' kind, and a
  block whose time is not above 0 says "gone" and removes it. ``NAMES`` leaves it
  out: the tests that take it name it.
- ``TUNED`` ("probe_tuned") takes the VFO's channel, 10 kHz at 25 kHz, or
  its channel at ``frequency_hz``, as its ``listen`` setting chooses, the
  VFO's by default, and reserves its receiver 100 kHz above that channel:
  its entity "channel" gives the strongest frequency there, as
  ``CHANNEL``'s. ``NAMES`` leaves it out too.
- ``CHANNELS`` ("probe_channels") takes several channels, 10 kHz at
  25 kHz each, one on each of the band plan's known frequencies that
  name it, labelled with its name, or the VFO's channel, as its
  ``listen`` setting chooses, its channels by default, and reserves its
  receiver at ``centre_hz``: its entity per channel, keyed by its label,
  "vfo" for the VFO's, gives the strongest frequency there and the
  blocks it took. ``NAMES`` leaves it out too.
- ``RATES`` ("probe_rates") takes several channels too, each at its own
  rate, as LoRa's: on each of the band plan's frequencies that name it,
  10 kHz at 25 kHz, or 40 kHz at 100 kHz for an entry named "wide", those
  first; its entities are ``CHANNELS``', and ``RATES_MADE`` keeps the rate
  that each decoder was made for. ``NAMES`` leaves it out too.
- ``JOURNALING`` ("probe_journaling") takes the receiver and gives
  ``lines`` journal lines a block, "line N", a millisecond apart from the
  block's time, as ADS-B's busy sky would, and no other result; with
  ``bad``, a malformed line. ``NAMES`` leaves it out too.
- ``OUTPUTTING`` ("probe_outputs") takes the receiver and gives one frame
  a block, its number, and no other result; its local outputs write them,
  "text" as "block N" lines, on port 30101 unless chosen, and "upper" as
  "BLOCK N" lines, on 30102, whose clients' bytes go to ``INBOUND``, the
  radio of each of their connections to ``CONNECTED``.
  ``BAD_OUTPUT`` ("probe_bad_output") writes a text rather than bytes.
  ``SENDING`` ("probe_sending") gives the same frames to a UDP output,
  "datagrams", on 30104 unless chosen, whose session (``Datagrams``)
  sends "block N" a frame, a pulse and a last datagram, and keeps what
  comes back in ``DATAGRAMS_IN``. ``NAMES`` leaves them out too. Tests
  choose port 0 for every TCP output, and for a UDP output the ephemeral
  port of a socket of their own, never the declared ports.
- ``LARGE`` ("probe_large") takes the receiver and gives one image, of
  noise, whose PNG file weighs more than a message between a radio's
  process and Radiolack's may (``radioproc.MAX_HEADER``), and which
  no test runs but the one of that crossing.
- ``IMAGING`` ("probe_imaging") takes the receiver and gives images,
  ``IMAGE_ROWS`` rows of ``IMAGE_WIDTH`` pixels each, a row every
  ``ROW_S`` by the clock, each pixel its image's number, which ends
  at its last row, labelled "Probe
  1" and so on; it keeps ``IMAGES`` of them, and its ``save`` setting
  saves each as it ends; its ``lines`` setting gives each an overlay, its
  first row, saved over it in ``OVERLAY_RGB``, and its mesh, ``MESH``;
  adjusted, its pixels take the shift's value.
  ``NAMES`` leaves it out
  too.
- ``SELF_RECORDING`` ("probe_self_recording") takes a channel at
  ``frequency_hz``, 10 kHz at 25 kHz, and records it by itself
  (``Output.record``) from its first block to its ``blocks``-th, a
  message each time. ``NAMES`` leaves it out too.
- ``HOPPING`` ("probe_hopping") takes several channels as ``CHANNELS``
  does, and its reservation follows a clock of its own, which a test
  moves: ``HOPS[HOP_AT[0]]``, the next one after it, a minute later, its
  ``hop`` setting off refusing the reservation, as FT8 and WSPR's band
  hopping. ``NAMES`` leaves it out too.
- ``NUMBERED`` ("probe_numbered") takes the receiver, whose samples are
  those that ``tests.fakes.FakeRtlTcp`` numbers: its entity "numbers"
  gives the blocks, those with samples missing before them (``losses``)
  and the seconds missing (``lost_s``), as ``Block.lost_s`` tells them,
  and by how many samples at most the numbers belie it (``astray``).
  ``NAMES`` leaves it out too.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping, Sequence

import numpy as np

from radiolack.plugins.core import (Block, ChannelInput, Hop, Live, LocalOutput, Mesh, Output, Picture, Plugin,
                                    Reservation, Setting, UDP, Value)
from tests.fakes import NUMBERS, sample_numbers

RELEASE = threading.Event()
INBOUND: list[bytes] = []       # what "probe_outputs"'s "upper" clients sent
CONNECTED: list[int] = []       # the radio of each of their connections


class _Collect:
    """A client's connection that keeps what it sends in ``INBOUND``, and
    its radio in ``CONNECTED``."""

    def __init__(self, radio: int) -> None:
        CONNECTED.append(radio)

    def receive(self, data: bytes) -> bool:
        INBOUND.append(data)
        return True

    def close(self) -> None:
        pass
MADE: list[tuple[float, dict[str, Value]]] = []     # each "probe_held" decoder's rate and settings
# The "probe" receiver entity's geometry, a line and an area across the antimeridian, at sea.
GEOMETRY = [{"kind": "line", "points": [[-40.0, 179.5], [-40.5, -179.5]]},
            {"kind": "area", "points": [[-41.0, 179.0], [-41.0, -179.0], [-42.0, -179.0], [-42.0, 179.0]]}]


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
            "label": self._settings.get("label"), "geometry": GEOMETRY}})
        if self._blocks % int(self._settings.get("every", 1)) == 0:
            output.messages.append({"block": self._blocks})
            output.journal.append((block.time_s, f"block {self._blocks}"))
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


class _Listening:
    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        pass

    def process(self, block: Block) -> Output:
        if block.time_s <= 0:
            return Output(gone=["heard"], messages=[{"gone": True}])
        return Output(entities={"heard": {"rate_hz": block.rate_hz, "mode": block.mode,
                                          "complex": bool(np.iscomplexobj(block.samples)),
                                          "frequency_hz": block.frequency_hz}})


class _Held:
    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        MADE.append((rate_hz, dict(settings)))

    def process(self, block: Block) -> Output:
        RELEASE.wait()
        return Output(messages=[{"samples": len(block.samples)}])


PLUGIN = Plugin(
    id="probe", name="Probe", family="open", input="receiver", rates=(1e3, 1e8), make=_Probe, journal="probe",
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

RESERVED_RATES_HZ = (983_040.0, 491_520.0)     # four and two times the fake sources' rate
RESERVED_BANDWIDTH_HZ = 400_000.0

RESERVING = Plugin(
    id="probe_reserving", name="Reserving probe", family="open", input="receiver", rates=(1e3, 1e8), make=_Probe,
    settings=(Setting("centre_hz", "Centre frequency", "number", 1_090_000_000.0, low=0.0, high=10.5e9),
              Setting("fail", "Fail", "bool", False)),
    reserve=lambda settings: Reservation(float(settings["centre_hz"]), RESERVED_RATES_HZ, RESERVED_BANDWIDTH_HZ))

LISTENING = Plugin(
    id="probe_listening", name="Listening probe", family="open", input="channel", rates=(8e3, 30e3),
    make=_Listening, views=("table",), input_setting="listen", modes=("NFM",),
    settings=(Setting("listen", "Listen", "choice", "channel", options=(("channel", "Its channel"),
                                                                         ("audio", "The VFO"))),
              Setting("frequency_hz", "Frequency", "number", 0, low=0, high=10.5e9, integer=True, planned=True)),
    channel=lambda settings: (ChannelInput(float(settings["frequency_hz"]), 10_000.0, 25_000.0)
                              if settings["frequency_hz"] else None))

TUNED = Plugin(
    id="probe_tuned", name="Tuned probe", family="open", input="vfo", rates=(20e3, 30e3),
    make=_ChannelProbe, views=("table",), input_setting="listen",
    settings=(Setting("listen", "Listen", "choice", "vfo", options=(("vfo", "The VFO"), ("channel", "Its channel"))),
              Setting("frequency_hz", "Frequency", "number", 145_050_000.0, low=0.0, high=10.5e9)),
    channel=lambda settings: ChannelInput(float(settings["frequency_hz"]), 10_000.0, 25_000.0),
    vfo_channel=lambda settings: ChannelInput(0.0, 10_000.0, 25_000.0),
    reserve=lambda settings: Reservation(float(settings["frequency_hz"]) + 100_000.0, RESERVED_RATES_HZ,
                                         RESERVED_BANDWIDTH_HZ))


class _ChannelsProbe:
    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._kept: dict[str, np.ndarray] = {}
        self._blocks: dict[str, int] = {}

    def process(self, block: Block) -> Output | None:
        key = "vfo" if block.channel is None else block.channel.label
        kept = self._kept[key] = np.concatenate((self._kept.get(key, np.zeros(0, np.complex64)),
                                                 block.samples))[-4096:]
        self._blocks[key] = self._blocks.get(key, 0) + 1
        if len(kept) < 4096:
            return None
        spectrum = np.abs(np.fft.fft(kept * np.hanning(len(kept)))) ** 2
        offset_hz = float(np.fft.fftfreq(len(kept), 1 / block.rate_hz)[int(np.argmax(spectrum))])
        return Output(entities={key: {"strongest_hz": block.frequency_hz + offset_hz, "rate_hz": block.rate_hz,
                                      "blocks": self._blocks[key]}})


CHANNELS = Plugin(
    id="probe_channels", name="Channels probe", family="open", input="channels", rates=(20e3, 30e3),
    make=_ChannelsProbe, views=("table",), input_setting="listen",
    settings=(Setting("listen", "Listen", "choice", "channels",
                      options=(("channels", "Its channels"), ("vfo", "The VFO"))),
              Setting("centre_hz", "Centre frequency", "number", 14_100_000.0, low=0.0, high=10.5e9)),
    channels=lambda settings, planned: tuple(ChannelInput(float(frequency_hz), 10_000.0, 25_000.0, label=name)
                                             for frequency_hz, name in planned),
    vfo_channel=lambda settings: ChannelInput(0.0, 10_000.0, 25_000.0),
    reserve=lambda settings: Reservation(float(settings["centre_hz"]), RESERVED_RATES_HZ))

RATES_MADE: list[float] = []


def _rates_probe(rate_hz: float, settings: Mapping[str, Value]) -> _ChannelsProbe:
    RATES_MADE.append(rate_hz)
    return _ChannelsProbe(rate_hz, settings)


def _rates_channels(settings: Mapping[str, Value], planned: Sequence[tuple[int, str]]) -> list[ChannelInput]:
    return [ChannelInput(float(frequency_hz), *((40_000.0, 100_000.0) if name == "wide" else (10_000.0, 25_000.0)),
                         label=name)
            for frequency_hz, name in sorted(planned, key=lambda entry: entry[1] != "wide")]


RATES = Plugin(
    id="probe_rates", name="Rates probe", family="open", input="channels", rates=(20e3, 120e3), several_rates=True,
    make=_rates_probe, views=("table",), channels=_rates_channels)

# Where the hopping probe's clock puts it, an index into HOPS that a test moves, and the places: the second away
# from the first, the third beyond the reservable source's reach.
HOP_AT = [0]
HOPS = (Reservation(1_090_000_000.0, RESERVED_RATES_HZ, label="first"),
        Reservation(433_920_000.0, RESERVED_RATES_HZ, label="second"),
        Reservation(3_000_000_000.0, RESERVED_RATES_HZ, label="beyond"))


def _hops(settings: Mapping[str, Value], now_s: float) -> Hop:
    if not settings["hop"]:
        raise ValueError("Hopping probe cannot reserve the receiver: tick Hop first")
    at = HOP_AT[0]
    return Hop(HOPS[at], HOPS[(at + 1) % len(HOPS)], now_s + 60.0)


HOPPING = Plugin(
    id="probe_hopping", name="Hopping probe", family="open", input="channels", rates=(20e3, 30e3),
    make=_ChannelsProbe, views=("table",), settings=(Setting("hop", "Hop", "bool", True),),
    channels=lambda settings, planned: tuple(ChannelInput(float(frequency_hz), 10_000.0, 25_000.0, label=name)
                                             for frequency_hz, name in planned),
    reserve=lambda settings: _hops(settings, time.time()).now, hops=_hops)


class _Journaling:
    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._settings = dict(settings)

    def process(self, block: Block) -> Output:
        lines = [(block.time_s + index * 1e-3, f"line {index}") for index in range(int(self._settings["lines"]))]
        if self._settings["bad"]:
            lines.append((block.time_s, b"not a text"))     # type: ignore[arg-type]
        return Output(journal=lines)


JOURNALING = Plugin(
    id="probe_journaling", name="Journaling probe", family="open", input="receiver", rates=(1e3, 1e8),
    make=_Journaling, views=("journal",), journal="lines",
    settings=(Setting("lines", "Lines a block", "number", 1, low=0, high=10_000, step=1, integer=True),
              Setting("bad", "Malformed", "bool", False)))

class _Outputting:
    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._blocks = 0

    def process(self, block: Block) -> Output:
        self._blocks += 1
        return Output(frames=[self._blocks])


def _text(frames) -> bytes:
    return "".join(f"block {frame}\n" for frame in frames).encode()


OUTPUTTING = Plugin(
    id="probe_outputs", name="Outputting probe", family="open", input="receiver", rates=(1e3, 1e8),
    make=_Outputting, views=("table",),
    outputs=(LocalOutput("text", "Text", 30101, _text),
             LocalOutput("upper", "Upper", 30102, lambda frames: _text(frames).upper(), _Collect)))

DATAGRAMS_IN: list[bytes] = []  # what "probe_sending"'s program sent back


class Datagrams:
    """A UDP output's session of the tests' own: "block N" a frame,
    "pulse" every ``pulse_s``, "bye" at its close; what comes back kept
    in ``DATAGRAMS_IN``, "bad" refused."""

    pulse_s = 0.05

    def __init__(self, radio: int) -> None:
        self.radio = radio

    def frames(self, frames) -> list[bytes]:
        return [f"block {frame}".encode() for frame in frames]

    def pulse(self) -> list[bytes]:
        return [b"pulse"]

    def close(self) -> list[bytes]:
        return [b"bye"]

    def receive(self, data: bytes) -> bool:
        DATAGRAMS_IN.append(data)
        return data != b"bad"


SENDING = Plugin(
    id="probe_sending", name="Sending probe", family="open", input="receiver", rates=(1e3, 1e8),
    make=_Outputting, views=("table",),
    outputs=(LocalOutput("datagrams", "Datagrams", 30104, kind=UDP, session=Datagrams),))

BAD_OUTPUT = Plugin(
    id="probe_bad_output", name="Bad output probe", family="open", input="receiver", rates=(1e3, 1e8),
    make=_Outputting, views=("table",),
    outputs=(LocalOutput("text", "Text", 30103,
                         lambda frames: "not bytes"),))     # type: ignore[arg-type, return-value]

class _Imaging:
    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._number = 1
        self._rows = 0
        self._row_s: float | None = None    # when the latest row came
        self._lines = bool(settings.get("lines", False))

    def process(self, block: Block) -> Output:
        now_s = time.monotonic()        # the fake sources' blocks come faster than their time
        if self._row_s is not None and now_s - self._row_s < ROW_S:
            return Output()
        self._row_s = now_s
        self._rows += 1
        pixels = np.full((self._rows, IMAGE_WIDTH, 3), self._number % 256, np.uint8)
        picture = Picture(str(self._number), block.time_s, f"Probe {self._number}", pixels, IMAGE_ROWS,
                          {"number": self._number, "rows": self._rows})
        if self._rows < IMAGE_ROWS:
            return Output(live=Live({"blocks": self._rows}, picture))
        self._number, self._rows = self._number + 1, 0
        if self._lines:
            picture.overlay = np.zeros((IMAGE_ROWS, IMAGE_WIDTH), np.uint8)
            picture.overlay[0] = 255
            picture.overlay_rgb = OVERLAY_RGB
            picture.mesh = Mesh(np.array([0.0, IMAGE_ROWS - 1]), np.array([0.0, IMAGE_WIDTH - 1]),
                                np.array([[10.0, 10.0], [9.0, 9.0]]), np.array([[20.0, 21.0], [20.0, 21.0]]))
        return Output(live=Live({"blocks": IMAGE_ROWS}, None), pictures=[picture],
                      messages=[{"says": f"image {picture.key}"}])


IMAGE_ROWS, IMAGE_WIDTH, IMAGES, ROW_S = 4, 3, 3, 0.1
MESH = {"rows": [0.0, IMAGE_ROWS - 1.0], "columns": [0.0, IMAGE_WIDTH - 1.0], "latitude": [10.0, 10.0, 9.0, 9.0],
        "longitude": [20.0, 21.0, 20.0, 21.0]}       # its mesh as the plugin_image message gives it
OVERLAY_RGB = (9, 8, 7)
IMAGING = Plugin(
    id="probe_imaging", name="Imaging probe", family="open", input="receiver", rates=(1e3, 1e8),
    make=_Imaging, views=("images", "journal"), images=IMAGES, save_images="save",
    settings=(Setting("save", "Save every image", "bool", False), Setting("lines", "Lines", "bool", False)),
    adjust=lambda pixels, shift, slant_ppm: np.full_like(pixels, shift))


class _Large:
    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._given = False

    def process(self, block: Block) -> Output:
        if self._given:
            return Output()
        self._given = True
        pixels = np.random.default_rng(1).integers(0, 256, (2500, 2400, 3), np.uint8)
        return Output(pictures=[Picture("large", block.time_s, "Large", pixels, len(pixels))])


LARGE = Plugin(id="probe_large", name="Large image probe", family="open", input="receiver", rates=(1e3, 1e8),
               make=_Large, views=("images", "journal"), images=1)


class _SelfRecording:
    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._last = int(settings["blocks"])
        self._blocks = 0

    def process(self, block: Block) -> Output | None:
        self._blocks += 1
        if self._blocks == 1:
            return Output(messages=[{"record": True}], record=True)
        if self._blocks == self._last:
            return Output(messages=[{"record": False}], record=False)
        return None


SELF_RECORDING = Plugin(
    id="probe_self_recording", name="Self-recording probe", family="open", input="channel", rates=(20e3, 30e3),
    make=_SelfRecording, views=("table",),
    settings=(Setting("frequency_hz", "Frequency", "number", 145_050_000.0, low=0.0, high=10.5e9),
              Setting("blocks", "Blocks", "number", 30, low=2, high=100_000, integer=True)),
    channel=lambda settings: ChannelInput(float(settings["frequency_hz"]), 10_000.0, 25_000.0))


class _Numbered:
    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        self._latest: int | None = None     # the number of the latest sample
        self._blocks = self._losses = self._astray = 0
        self._lost_s = 0.0

    def process(self, block: Block) -> Output:
        numbers = sample_numbers(block.samples)
        steps = np.diff(numbers) - 1        # none missing within the block, whose numbers start again after NUMBERS
        if self._latest is not None:
            steps = np.append(steps, numbers[0] - self._latest - 1 - round(block.lost_s * block.rate_hz))
        astray = (steps + NUMBERS // 2) % NUMBERS - NUMBERS // 2
        self._latest = int(numbers[-1])
        self._blocks += 1
        self._losses += block.lost_s > 0
        self._lost_s += block.lost_s
        self._astray = max(self._astray, int(np.abs(astray).max()))
        return Output(entities={"numbers": {"rate_hz": block.rate_hz, "blocks": self._blocks, "losses": self._losses,
                                            "lost_s": self._lost_s, "astray": self._astray}})


NUMBERED = Plugin(id="probe_numbered", name="Numbered probe", family="open", input="receiver", rates=(1e3, 1e8),
                  make=_Numbered, views=("table",))

NAMES = ("tests.probe_plugins", "tests.probe_plugins:CHANNEL", "tests.probe_plugins:AUDIO",
         "tests.probe_plugins:HELD", "tests.probe_plugins:RESERVING")
