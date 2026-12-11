"""The service description channel (ES 201 980, section 6.4): once per
superframe, the multiplex's streams and protection, each service's
label and audio coding, and the data applications."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .coding import CRC16, Viterbi, bits_value, crc
from .fac import mer
from .mlc import sdc_scheme


@dataclass(frozen=True)
class Stream:
    bytes_a: int
    """Bytes of the stream in part A, the more protected, of each multiplex frame."""
    bytes_b: int


@dataclass(frozen=True)
class Multiplex:
    protection_a: int
    protection_b: int
    streams: tuple[Stream, ...]


@dataclass(frozen=True)
class Audio:
    """A service's audio (type 9)."""
    short_id: int
    stream: int
    coding: int
    sbr: bool
    mode: int
    rate: int
    text: bool
    enhancement: bool
    coder_field: int
    config: bytes
    """xHE-AAC's configuration, empty otherwise."""


@dataclass(frozen=True)
class Application:
    """A data application (type 5, 6.4.3.6, and TS 101 968, 4.3): of a
    data service, or carried with an audio service."""
    short_id: int
    stream: int
    packet_mode: bool
    data_units: bool
    """In packet mode: whether the packets form data units."""
    packet_id: int
    packet_length: int
    """In packet mode, each packet's data field in bytes."""
    domain: int
    """0 for DRM, 1 for DAB (TS 101 968, table 2)."""
    user_type: int | None
    """The DAB domain's user application type (TS 101 756, table 16), or
    the DRM domain's user application identifier."""
    data: bytes
    """The application's own data, after its type."""


@dataclass(frozen=True)
class Sdc:
    afs_index: int
    multiplex: Multiplex | None = None
    labels: dict[int, str] = field(default_factory=dict)
    audio: dict[int, Audio] = field(default_factory=dict)
    applications: tuple[Application, ...] = ()
    others: tuple[int, ...] = ()
    """The types of the data entities read but not used yet."""


def parse(bits: np.ndarray) -> Sdc | None:
    """The SDC that a block's bits carry, energy dispersal removed, or None
    when its CRC fails."""
    if len(bits) < 20 or crc(np.concatenate([np.zeros(4, np.uint8), bits[:-16]]), *CRC16) != \
            bits_value(bits[-16:]):
        return None

    def take(start: int, count: int) -> int:
        return bits_value(bits[start:start + count])

    end = len(bits) - 16
    multiplex, labels, audio, applications, others = None, {}, {}, [], []
    position = 4
    while position + 12 <= end:
        length = take(position, 7)
        kind = take(position + 8, 4)
        body = position + 12
        size = 8 * length + 4
        if length == 0 and kind == 0 or body + size > end:
            break
        if kind == 0 and length % 3 == 0:
            streams = tuple(Stream(take(body + 4 + 24 * index, 12), take(body + 16 + 24 * index, 12))
                            for index in range(length // 3))
            multiplex = Multiplex(take(body, 2), take(body + 2, 2), streams)
        elif kind == 1:
            raw = bytes(take(body + 4 + 8 * index, 8) for index in range(length))
            labels[take(body, 2)] = raw.decode("utf-8", "replace").rstrip("\x00")
        elif kind == 9 and length >= 2:
            config = bytes(take(body + 20 + 8 * index, 8) for index in range(length - 2))
            audio[take(body, 2)] = Audio(
                short_id=take(body, 2), stream=take(body + 2, 2), coding=take(body + 4, 2),
                sbr=take(body + 6, 1) == 1, mode=take(body + 7, 2), rate=take(body + 9, 3),
                text=take(body + 12, 1) == 1, enhancement=take(body + 13, 1) == 1,
                coder_field=take(body + 14, 5), config=config)
        elif kind == 5 and length >= 1:
            application = _application(take, body, length)
            if application is not None:
                applications.append(application)
        else:
            others.append(kind)
        position = body + size
    return Sdc(afs_index=take(0, 4), multiplex=multiplex, labels=labels, audio=audio,
               applications=tuple(applications), others=tuple(others))


def _application(take, body: int, length: int) -> Application | None:
    """Type 5's entity, whose body starts at bit ``body``: 4 bits then
    ``length`` bytes; None when too short for what it announces."""
    packet_mode = take(body + 4, 1) == 1
    start = body + 12 + (8 if packet_mode else 0)
    count = length - (2 if packet_mode else 1)
    if count < 0:
        return None
    data = bytes(take(start + 8 * index, 8) for index in range(count))
    domain = take(body + 9, 3)
    user_type = None
    if domain == 0 and len(data) >= 2:
        user_type, data = int.from_bytes(data[:2], "big"), data[2:]
    elif domain == 1 and len(data) >= 2:
        user_type, data = int.from_bytes(data[:2], "big") & 0x7FF, data[2:]
    return Application(
        short_id=take(body, 2), stream=take(body + 2, 2), packet_mode=packet_mode,
        data_units=packet_mode and take(body + 5, 1) == 1, packet_id=take(body + 6, 2) if packet_mode else 0,
        packet_length=take(body + 12, 8) if packet_mode else 0, domain=domain, user_type=user_type, data=data)


def decode(cells: np.ndarray, weights: np.ndarray, qam: int, viterbi: Viterbi,
           iterations: int = 0) -> tuple[Sdc | None, float | None]:
    """A superframe's SDC from its cells, equalised, and their channel
    state, and the cells' modulation error ratio in dB when its CRC holds."""
    scheme = sdc_scheme(qam, len(cells))
    bits, sent = scheme.decode(cells, weights, viterbi, iterations)
    useful = 20 + 8 * ((scheme.bits - 20) // 8)
    sdc = parse(bits[:useful])
    if sdc is None:
        return None, None
    return sdc, mer(cells, scheme.remodulate(sent))
