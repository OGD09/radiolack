"""The ISM sensors, the fifth plugin (docs/design/plugins.md, ISM sensors,
the fifth plugin, pull requests 3a and 3b): a channel of the span,
250 kHz or 1 MHz wide, at the band plan's frequency until the user types
one, read by ``pulses``' chain with the weather stations' and probes'
protocols: Oregon Scientific's v3, and Nexus, Rubicson, inFactory,
LaCrosse's TX141TH-Bv2, Fine Offset's WH2, Ambient Weather's F007TH and
Acurite's 592TXR, ported from rtl_433; and the remote controls' and
doorbells' (pull request 5): PT2262's and EV1527's fixed codes, one
protocol, and KeeLoq's rolling codes, their encrypted part never read
(``ism_remotes``); the tyres' pressure sensors (pull request 6),
ported from rtl_433, their pressure given in kPa; and the meters'
Wireless M-Bus in modes T1, C1 and S1 (pull request 7a, ``ism_meters``),
their link and transport layers' headers, an encrypted meter's content
never decrypted, and since pull request 7b what one in the clear says,
its values under keys of their units (``ism_rtl433_m_bus``). Width's Automatic, its default, takes the 1 MHz channel
while a ticked protocol needs it, the meters', and the 250 kHz one
otherwise. Or the receiver reserved, from Start… or ``--decode ism``
(pull request 10, ``_reservation``), centred ``RESERVED_OFFSET_HZ``,
200 kHz, above the channel, so that its DC line leaves the sensors'
nominal frequency, at 1.024 MS/s for 250 kHz and 2 MS/s for 1 MHz on an
RTL-SDR, the channel then filtered from it alike.

Each frame accepted becomes its sensor's news, one entity per sensor,
keyed by its model, its identifier and its channel where it has one
("Nexus-TH 90 ch 2"), with its latest values, its frequency, its level
over the noise and its frames, gone after an hour without a frame; and a
message, the journal's line, that says them ("22.4 °C, 61 %, battery
OK"). A protocol's fields carry rtl_433's names where they exist
(``temperature_C``, ``humidity``, ``battery_ok``), for the JSON lines;
the results rename them with the units' ends that the interface
reads (``temperature_c``, ``humidity_pct``), a temperature in Fahrenheit
(``temperature_F``) given in Celsius, and say the battery in words.

Its saved journal and its local output, JSON, on port 8434 of 127.0.0.1
(pull request 8), give each frame as a JSON object on a line of its own
(``json_line``), as rtl_433's programs read them: the journal in JSON
lines (``core.JSON_LINES``), each line the object alone, its time inside,
and the output the same lines, off by default, what a client sends
discarded. Radiolack connects to no broker.

The settings list the protocols by family, each with a box, ticked by
default (pull request 4) but the tyres' and meters', which identify
vehicles and homes, under a line that says so (ISM's privacy); none
ticked, the plugin waits. The table shows
the sensors in a section per family, Weather first, a family without a
sensor hidden.

A remote's count is its presses: a key held counts once however long,
as the chain gives a frame read again within ``pulses.SAME_FRAME_S`` of
its latest reading once, and a held key's frames follow each other
closer than that; its message says its button ("button 2").

The user may name a sensor (pull request 4b): its name follows the key
that each entity carries (``name_key``), the model and the channel for a
sensor with a channel switch, so that the name follows the new identifier
that a probe draws when its battery changes, the model and the
identifier otherwise. The engine keeps the names, never the plugin.

Received only: the plugin declares no transmit function, and no ISM
transmission is built or shown (AGENTS.md, Safety rules).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

import numpy as np

from . import (ism_described, ism_meters, ism_remotes, ism_rtl433_acurite, ism_rtl433_ambient_weather,
               ism_rtl433_bresser, ism_rtl433_fineoffset, ism_rtl433_fineoffset_wh1080, ism_rtl433_infactory,
               ism_rtl433_lacrosse_tx35, ism_rtl433_lacrosse_tx141x, ism_rtl433_nexus, ism_rtl433_rubicson,
               ism_rtl433_tpms_bmw, ism_rtl433_tpms_citroen, ism_rtl433_tpms_ford, ism_rtl433_tpms_honda,
               ism_rtl433_tpms_hyundai_vdo, ism_rtl433_tpms_jeep, ism_rtl433_tpms_kia, ism_rtl433_tpms_nissan,
               ism_rtl433_tpms_pmv107j, ism_rtl433_tpms_renault, ism_rtl433_tpms_schrader, ism_rtl433_tpms_toyota,
               ism_tyres, ism_weather, pulses)
from .core import (JSON_LINES, NAME_KEY_FIELD, Block, ChannelInput, LocalOutput, Output, Plugin, Reservation,
                   Setting, Value, Waiting)

HIGHEST_HZ = 10_500_000_000     # the band plan's end
# Each width: the channel's rate and its filter's passband within it, as ISM's spike measured them.
WIDTHS = {"250": (250_000.0, 220_000.0), "1000": (1_000_000.0, 880_000.0)}
RATE_TOLERANCE = 0.01           # a channel this close to its rate is taken at it
# The rates of a receiver reserved for the sensors, the lowest it takes first: an RTL-SDR's 1.024 MS/s, then
# those that other receivers start at, an Airspy's among them (2.5, 3 and 6 MS/s). The channel's far edge stays
# within RESERVED_SHARE of half the span, kept out of the receiver's own decimating filter and aliasing at the
# span's edges: the sensors' 220 kHz, RESERVED_OFFSET_HZ off, from 1.024 MS/s, the meters' 880 kHz from 2 MS/s.
RESERVED_RATES_HZ = (1_024_000.0, 1_200_000.0, 1_400_000.0, 1_800_000.0, 2_000_000.0, 2_048_000.0, 2_400_000.0,
                     2_500_000.0, 3_000_000.0, 6_000_000.0)
RESERVED_SHARE = 0.65
# How far above the channel a reserved receiver is centred: centred on the channel, the receiver's DC line
# would lie on its centre, the nominal frequency of most sensors, and lose the weak ones within a few kHz of
# it (plugins.md, Where ISM stands). Here the 250 kHz channel's DC and IQ image fall in its filter's stopband,
# from 125 kHz off its centre, which takes 117.5 kHz at least, and the channel stays at 1.024 MS/s, which
# takes 222.8 kHz at most, 200 + 110 kHz within 65% of 512 kHz. The 1 MHz channel, 880 kHz, then needs
# 2 MS/s, its DC 200 kHz from its centre, within it but off the frequency that its sensors, the meters, use:
# taking the DC off that channel would need another offset, and 2.9 MS/s at least.
RESERVED_OFFSET_HZ = 200_000.0
SENSOR_S = 3600.0               # a sensor leaves after this long without a frame
JSON_PORT = 8434                # the JSON output's, rtl_433's HTTP server keeping its 8433
PROTOCOLS: tuple[pulses.Protocol, ...] = (
    ism_weather.PROTOCOLS + ism_rtl433_nexus.PROTOCOLS + ism_rtl433_rubicson.PROTOCOLS
    + ism_rtl433_infactory.PROTOCOLS + ism_rtl433_lacrosse_tx141x.PROTOCOLS + ism_rtl433_fineoffset.PROTOCOLS
    + ism_rtl433_ambient_weather.PROTOCOLS + ism_rtl433_acurite.PROTOCOLS
    + ism_rtl433_fineoffset_wh1080.PROTOCOLS + ism_rtl433_lacrosse_tx35.PROTOCOLS + ism_rtl433_bresser.PROTOCOLS
    + ism_rtl433_tpms_renault.PROTOCOLS + ism_rtl433_tpms_citroen.PROTOCOLS + ism_rtl433_tpms_ford.PROTOCOLS
    + ism_rtl433_tpms_toyota.PROTOCOLS + ism_rtl433_tpms_pmv107j.PROTOCOLS + ism_rtl433_tpms_hyundai_vdo.PROTOCOLS
    + ism_rtl433_tpms_kia.PROTOCOLS + ism_rtl433_tpms_schrader.PROTOCOLS + ism_rtl433_tpms_nissan.PROTOCOLS
    + ism_rtl433_tpms_bmw.PROTOCOLS + ism_rtl433_tpms_jeep.PROTOCOLS + ism_rtl433_tpms_honda.PROTOCOLS
    + ism_meters.PROTOCOLS + ism_remotes.PROTOCOLS)

# The families, in the table's order, each a protocol's family and its heading.
FAMILIES = (("weather", "Weather"), ("tyres", "Tyres"), ("meters", "Meters"), ("remotes", "Remotes"),
            (ism_described.DESCRIBED, "Described"))
# The families unticked until the user ticks them, and the line beside their boxes (ISM's privacy).
UNTICKED = (ism_tyres.TYRES, "meters")
PRIVATE = "They identify vehicles and homes: personal data in many countries."


def protocol_key(protocol: pulses.Protocol) -> str:
    """The key of the setting, a box, that ticks ``protocol``: "protocol_"
    and its name's letters and digits, "protocol_bresser_5_in_1"."""
    return "protocol_" + re.sub(r"[^a-z0-9]+", "_", protocol.name.lower()).strip("_")


def _protocol_settings() -> tuple[Setting, ...]:
    """A box per protocol, by family in the table's order, each under its
    family's heading, ticked but the tyres' and the meters'."""
    headings = dict(FAMILIES)
    if any(protocol.family not in headings for protocol in PROTOCOLS):
        raise ValueError("an ISM protocol's family has no heading")
    ordered = sorted(PROTOCOLS, key=lambda protocol: [family for family, _ in FAMILIES].index(protocol.family))
    settings = tuple(Setting(protocol_key(protocol), protocol.name, "bool", protocol.family not in UNTICKED,
                             group=group_of(protocol.family)) for protocol in ordered)
    if len({setting.key for setting in settings}) != len(settings):
        raise ValueError("two ISM protocols share a setting's key")
    return settings


def group_of(family: str) -> str:
    """The heading of a family's boxes: "Tyres protocols"."""
    return f"{dict(FAMILIES)[family]} protocols"


PROTOCOL_SETTINGS = _protocol_settings()
# The protocols that the user describes (pull request 9a): their JSON text, which an interface shows as a form.
DESCRIBED = Setting(ism_described.DESCRIBED, "Described protocols", "text", "[]",
                    group=group_of(ism_described.DESCRIBED), check=ism_described.checked)
TICKED = {setting.key: setting.default for setting in PROTOCOL_SETTINGS}
FREQUENCY = Setting("frequency_hz", "Frequency", "number", 0, low=0, high=HIGHEST_HZ, integer=True, planned=True)
# Automatic: the 1 MHz channel while a ticked protocol needs it, Wireless M-Bus's, the 250 kHz one otherwise (the
# owner's choice, 2026-12-15).
AUTOMATIC = "automatic"
WIDTH = Setting("width", "Width", "choice", AUTOMATIC,
                options=((AUTOMATIC, "Automatic"), ("250", "250 kHz"), ("1000", "1 MHz")))

# A protocol's field (rtl_433's name) and the results' key, whose end names its unit for the interface.
RENAMED = {"temperature_C": "temperature_c", "humidity": "humidity_pct", "moisture": "moisture_pct",
           "wind_dir_deg": "wind_direction_deg", "wind_avg_km_h": "wind_speed_km_h", "wind_max_km_h": "wind_gust_km_h",
           "rain_mm": "rain_total_mm", "uvi": "uv_index", "pressure_kPa": "pressure_kpa"}
PSI_KPA = 6.894757293168361
# Fields that the results give in another unit: their key there, the factor and the decimals kept.
CONVERTED = {"wind_avg_m_s": ("wind_speed_km_h", 3.6, 1), "wind_max_m_s": ("wind_gust_km_h", 3.6, 1),
             "pressure_PSI": ("pressure_kpa", PSI_KPA, 2)}
LEFT_OUT = ("channel", "battery_ok")   # in the key and in words
# A meter's current totals, the first found said in its line, with their units.
METER_TOTALS = (("volume_m3", "m³"), ("energy_kwh", "kWh"), ("energy_mj", "MJ"), ("hca", "units"))


class IsmDecoder:
    """The plugin's decoder (module docstring): the chain on the channel's
    samples, and each sensor's frames counted while it stays."""

    def __init__(self, rate_hz: float, settings: Mapping[str, Value]) -> None:
        low, high = WIDTHS["250"][0], WIDTHS["1000"][0]
        if not low * (1 - RATE_TOLERANCE) <= rate_hz <= high * (1 + RATE_TOLERANCE):
            raise ValueError(f"its channel comes at {rate_hz:g} Hz, outside {low:g} to {high:g}")
        ticked = ticked_protocols(settings)
        ticked += ism_described.protocols(str(settings.get(DESCRIBED.key, DESCRIBED.default)))
        self._chain = pulses.Chain(rate_hz, ticked) if ticked else None
        self._rate_hz = rate_hz
        self._read_s = 0.0      # the samples that the chain took before the block, in seconds
        self._frames: dict[str, tuple[int, float]] = {}     # each sensor's frames and its latest's block time

    def carry(self, previous: IsmDecoder) -> None:
        """Count on from ``previous``, the decoder that new settings or a
        new rate replaced while the plugin runs (the core's ``Decoder``):
        the counts restart only with the plugin."""
        self._frames = previous._frames

    def process(self, block: Block) -> Output | None:
        if self._chain is None:
            raise Waiting("no protocol is ticked in its settings")
        before_s = self._read_s
        self._read_s += len(block.samples) / self._rate_hz
        frames = self._chain.process(np.asarray(block.samples, np.complex64))
        if not frames:
            return None
        # The counts of the sensors that the results let go, after their hour without a frame.
        self._frames = {key: kept for key, kept in self._frames.items() if kept[1] > block.time_s - SENSOR_S}
        output = Output()
        for frame in frames:
            self._read(frame, block.time_s, block.frequency_hz, output)
            # The frame's time: the block's, moved by where the frame lies among the chain's samples.
            time_s = block.time_s + frame.time_s - before_s
            line = json_line(frame, time_s, block.frequency_hz)
            output.journal.append((time_s, line))
            output.frames.append(line)
        return output

    def _read(self, frame: pulses.Frame, now_s: float, centre_hz: float, output: Output) -> None:
        reading = frame.reading
        key = sensor_key(reading)
        count = self._frames.get(key, (0, now_s))[0] + 1
        self._frames[key] = (count, now_s)
        values = values_of(reading.fields)
        fields: dict[str, Any] = {"model": reading.model, "identifier": reading.id, "channel": reading.channel,
                                  "family": frame.protocol.family, NAME_KEY_FIELD: name_key(reading), **values,
                                  "frequency_hz": round(centre_hz + frame.offset_hz, -3),
                                  "level_db": round(frame.level_db, 1), counted(frame.protocol.family): count}
        if "latitude" in values:
            # A sensor that gives its position, a described one: a dot on the map.
            fields["shape"] = "point"
        output.entities[key] = fields
        said = (ism_described.says(values) if frame.protocol.family == ism_described.DESCRIBED else says(values))
        output.messages.append({"says": f"{key}: {said or 'a frame'}", "model": reading.model,
                                "identifier": reading.id, "channel": reading.channel,
                                "protocol": frame.protocol.name, **values})


def json_line(frame: pulses.Frame, time_s: float, centre_hz: float) -> str:
    """A frame's line of the saved journal and of the JSON output: one
    JSON object, its ``time`` first, in UTC, ISO 8601 to the millisecond,
    then ``model``, ``id`` and ``channel``, where it has them, and its
    protocol's fields under rtl_433's names where they exist, as it read
    them, units and all, then ``freq``, its frequency in MHz, and ``snr``,
    its level over the noise in dB, as rtl_433's ``-M level`` adds them;
    never a name that the user gave the sensor."""
    reading = frame.reading
    record: dict[str, Any] = {"time": _utc(time_s), "model": reading.model}
    if reading.id:
        record["id"] = reading.id
    if reading.channel is not None:
        record["channel"] = reading.channel
    record.update((key, value) for key, value in reading.fields.items() if key != "channel")
    record["freq"] = round((centre_hz + frame.offset_hz) / 1e6, 3)
    record["snr"] = round(frame.level_db, 1)
    return json.dumps(record, allow_nan=False)


def _utc(time_s: float) -> str:
    """``time_s`` (Unix time) in UTC, ISO 8601 to the millisecond."""
    return datetime.fromtimestamp(time_s, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def json_lines(lines: Sequence[str]) -> bytes:
    """The JSON output's bytes of a block's lines: each with its line feed."""
    return "".join(f"{line}\n" for line in lines).encode()


def sensor_key(reading: pulses.Reading) -> str:
    """A sensor's key: its model, identifier and channel where it has one
    (a described sensor may have neither)."""
    key = f"{reading.model} {reading.id}" if reading.id else reading.model
    return key if reading.channel is None else f"{key} ch {reading.channel}"


def counted(family: str) -> str:
    """What a sensor's count counts: a remote's presses, the others' frames."""
    return "presses" if family == ism_remotes.REMOTES else "frames"


def name_key(reading: pulses.Reading) -> str:
    """The key of the name that the user gives a sensor: its model and
    channel where it has one, which a probe keeps when its battery's change
    draws a new identifier, or else its model and identifier."""
    if reading.channel is not None:
        return f"{reading.model} ch {reading.channel}"
    return f"{reading.model} {reading.id}" if reading.id else reading.model


def values_of(fields: Mapping[str, Any]) -> dict[str, Any]:
    """A reading's values as the results give them: their keys' ends naming
    their units, a temperature in Fahrenheit in Celsius, the wind in
    km/h, the battery in words, the channel left to the key."""
    values: dict[str, Any] = {}
    for key, value in fields.items():
        if key in LEFT_OUT:
            continue
        if key == "temperature_F":
            # A sensor that sends Fahrenheit: the results keep one unit.
            values["temperature_c"] = round((value - 32) * 5 / 9, 1)
            continue
        if key in CONVERTED:
            # Wind in m/s and pressures in psi: the results give km/h, as APRS's, and kPa, which the
            # interface converts.
            converted, factor, decimals = CONVERTED[key]
            values[converted] = round(value * factor, decimals)
            continue
        values[RENAMED.get(key, key)] = value
    if "battery_ok" in fields:
        values["battery"] = "OK" if fields["battery_ok"] else "Low"
    return values


def says(values: Mapping[str, Any]) -> str:
    """What a frame says, in one line: "22.4 °C, 61 %, battery OK", a
    meter's "Water meter, T1, encrypted" or "Water meter, C1, in the
    clear, 123.456 m³", the
    wind's speeds by their keys between braces, which the message carries
    beside them and the interface shows in the units chosen, as APRS's, and
    a tyre's pressure likewise."""
    parts = []
    if "device" in values:
        parts.append(f"{values['device']}, {values['mode']}")
    if "meter" in values:
        parts.append(f"for {values['meter']}")
    if "encrypted" in values:
        parts.append("encrypted" if values["encrypted"] else "in the clear")
    for key, unit in METER_TOTALS:
        if key in values:
            # A meter in the clear: its current total, the first that it sends.
            parts.append(f"{values[key]} {unit}")
            break
    if "pressure_kpa" in values:
        parts.append("{pressure_kpa}")
    if "temperature_c" in values:
        parts.append(f"{values['temperature_c']:g} °C")
    if "humidity_pct" in values:
        parts.append(f"{values['humidity_pct']:g} %")
    if "moisture_pct" in values:
        parts.append(f"moisture {values['moisture_pct']:g} %")
    if "wind_speed_km_h" in values:
        direction = values.get("wind_direction_deg")
        parts.append("wind {wind_speed_km_h}" + ("" if direction is None else f" from {direction:g}°"))
    if "wind_gust_km_h" in values:
        parts.append("gusts {wind_gust_km_h}")
    if "rain_total_mm" in values:
        parts.append(f"rain total {values['rain_total_mm']:g} mm")
    if "uv_index" in values:
        parts.append(f"UV {values['uv_index']:g}")
    if "button" in values:
        parts.append(f"button {values['button']}")
    if values.get("code") == ism_remotes.ROLLING:
        parts.append("rolling code")
    if "state" in values:
        parts.append(str(values["state"]))
    if "battery" in values:
        parts.append(f"battery {values['battery']}")
    if values.get("test"):
        parts.append("test")
    return ", ".join(parts) or "a frame"


def ticked_protocols(settings: Mapping[str, Value]) -> tuple[pulses.Protocol, ...]:
    """The protocols whose box ``settings`` tick, or that are ticked by
    default."""
    return tuple(protocol for protocol in PROTOCOLS
                 if settings.get(protocol_key(protocol), TICKED[protocol_key(protocol)]) is True)


def width_of(settings: Mapping[str, Value]) -> str:
    """The channel's width that ``settings`` give: the one chosen, or with
    Automatic, an older Radiolack's unknown value included, 1 MHz while a
    ticked protocol needs a faster channel than 250 kHz, 250 kHz
    otherwise."""
    width = str(settings.get("width", AUTOMATIC))
    if width in WIDTHS:
        return width
    needs = max((protocol.least_rate_hz for protocol in ticked_protocols(settings)), default=0.0)
    return "1000" if needs > WIDTHS["250"][0] else "250"


def _channel(settings: Mapping[str, Value]) -> ChannelInput | None:
    frequency_hz = float(settings.get("frequency_hz", 0))
    if frequency_hz <= 0:
        return None
    rate_hz, passband_hz = WIDTHS[width_of(settings)]
    return ChannelInput(frequency_hz, passband_hz, rate_hz)


def _reservation(settings: Mapping[str, Value]) -> Reservation:
    """Where the receiver reserved for the sensors tunes: centred
    ``RESERVED_OFFSET_HZ`` above the channel's Frequency, its DC line and
    IQ image off the channel's centre, at its lowest rate of 1 MS/s or
    above that it takes and where the channel's far edge lies within
    ``RESERVED_SHARE`` of half the span, 1.024 MS/s for 250 kHz, 2 MS/s
    for 1 MHz, its analogue bandwidth reaching that edge on either side.
    The channel is then filtered from it at its Frequency, as from any
    span."""
    channel = _channel(settings)
    if channel is None:
        raise ValueError("ISM sensors cannot reserve the receiver: its Frequency is not set")
    reach_hz = RESERVED_OFFSET_HZ + channel.width_hz / 2
    rates = tuple(rate_hz for rate_hz in RESERVED_RATES_HZ if reach_hz <= RESERVED_SHARE * rate_hz / 2)
    return Reservation(channel.frequency_hz + RESERVED_OFFSET_HZ, rates, 2 * reach_hz)


PLUGIN = Plugin(
    id="ism", name="ISM sensors", family="open", input="channel",
    rates=(WIDTHS["250"][0] * (1 - RATE_TOLERANCE), WIDTHS["1000"][0] * (1 + RATE_TOLERANCE)),
    make=IsmDecoder, settings=(FREQUENCY, WIDTH, *PROTOCOL_SETTINGS, DESCRIBED), views=("map", "table", "journal"),
    channel=_channel, reserve=_reservation, entity_s=SENSOR_S, entity_names=("sensor", "sensors"), track_s=SENSOR_S,
    groups=FAMILIES, names=True, notes=tuple((group_of(family), PRIVATE) for family in UNTICKED
                                             if any(protocol.family == family for protocol in PROTOCOLS)),
    journal=JSON_LINES, outputs=(LocalOutput("json", "JSON", JSON_PORT, json_lines),), map_once_placed=True)
