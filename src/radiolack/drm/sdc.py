"""The service description channel (ES 201 980, section 6.4): once per
superframe, the multiplex's streams and protection, and each service's
label and audio coding."""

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
class Sdc:
    afs_index: int
    multiplex: Multiplex | None = None
    labels: dict[int, str] = field(default_factory=dict)
    audio: dict[int, Audio] = field(default_factory=dict)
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
    multiplex, labels, audio, others = None, {}, {}, []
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
        else:
            others.append(kind)
        position = body + size
    return Sdc(afs_index=take(0, 4), multiplex=multiplex, labels=labels, audio=audio, others=tuple(others))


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
