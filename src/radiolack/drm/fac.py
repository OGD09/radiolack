"""The fast access channel (ES 201 980, section 6.3): each transmission
frame's 72 bits, which say how the rest is sent."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .coding import CRC8, Viterbi, bits_value, crc
from .mlc import fac_scheme
from .tables import SERVICES

BITS = 72


@dataclass(frozen=True)
class Fac:
    identity: int
    """0 to 2: the frame's place in its superframe; 3: the first, its SDC's
    alternative frequency signalling not valid."""
    occupancy: int
    long_interleaving: bool
    msc_mode: int
    """0: 64-QAM, 3: 16-QAM; 1 and 2 reserved (hierarchical modulation
    before ES 201 980's version 4)."""
    sdc_qam: int
    services: tuple[int, int] | None
    """(audio, data) services, or None for a reserved code."""
    reconfiguration: int
    service_id: int
    short_id: int
    access_control: bool
    language: int
    data_service: bool
    descriptor: int

    @property
    def frame(self) -> int:
        """The frame's place in its superframe, 0 to 2."""
        return 0 if self.identity == 3 else self.identity


def parse(bits: np.ndarray) -> Fac | None:
    """The FAC that 72 bits, energy dispersal removed, carry, or None when
    its CRC fails."""
    if len(bits) != BITS or crc(bits[:64], *CRC8) != bits_value(bits[64:72]):
        return None

    def take(start: int, count: int) -> int:
        return bits_value(bits[start:start + count])

    return Fac(
        identity=take(1, 2),
        occupancy=take(3, 4),
        long_interleaving=take(7, 1) == 0,
        msc_mode=take(8, 2),
        sdc_qam=4 if take(10, 1) else 16,
        services=SERVICES.get(take(11, 4)),
        reconfiguration=take(15, 3),
        service_id=take(20, 24),
        short_id=take(44, 2),
        access_control=take(46, 1) == 1,
        language=take(47, 4),
        data_service=take(51, 1) == 1,
        descriptor=take(52, 5),
    )


def decode(cells: np.ndarray, weights: np.ndarray, viterbi: Viterbi) -> tuple[Fac | None, float | None]:
    """A frame's FAC from its cells, equalised, and their channel state, and
    the cells' modulation error ratio in dB when its CRC holds."""
    scheme = fac_scheme(len(cells))
    bits, sent = scheme.decode(cells, weights, viterbi)
    fac = parse(bits)
    if fac is None:
        return None, None
    return fac, mer(cells, scheme.remodulate(sent))


def mer(cells: np.ndarray, reference: np.ndarray) -> float:
    """The modulation error ratio of cells against the points sent, in dB."""
    error = float(np.mean(np.abs(cells - reference) ** 2))
    power = float(np.mean(np.abs(reference) ** 2))
    return 10 * np.log10(power / max(error, 1e-12))
