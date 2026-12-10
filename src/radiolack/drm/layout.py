"""Where the cells of a DRM superframe lie (ES 201 980, sections 7.5 and 8.4).

A `Layout` holds, for one robustness mode and spectrum occupancy, the
pilots' values of a transmission frame, the FAC's, SDC's and MSC's cells
and the multiplex frames' length, N_MUX. Carriers are counted from the
lowest, `kmin`, so that a symbol's cells are an array's columns.
"""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .tables import MODES, FRAMES_PER_SUPERFRAME, Robustness


class Unsupported(ValueError):
    """A robustness mode or a spectrum occupancy that the decoder does not read yet."""


SDC_SYMBOLS = {"A": 2, "B": 2, "C": 3, "D": 3}
"""The SDC's symbols at the start of a superframe, by robustness mode."""


def _polar(amplitude: float, phase: int) -> complex:
    return amplitude * np.exp(2j * np.pi * phase / 1024)


@dataclass(frozen=True, eq=False)
class Layout:
    mode: Robustness
    occupancy: int
    kmin: int
    kmax: int
    pilots: np.ndarray
    """(symbols, carriers): each pilot's value, 0 elsewhere."""
    is_pilot: np.ndarray
    """(symbols, carriers): True on a pilot."""
    fac: tuple[np.ndarray, np.ndarray]
    """The FAC's cells in a frame: (symbols, carrier columns)."""
    sdc: tuple[np.ndarray, np.ndarray]
    """The SDC's cells in a superframe's first frame."""
    msc: tuple[np.ndarray, np.ndarray, np.ndarray]
    """A superframe's MSC cells, dummy cells left out: (frames, symbols, columns)."""
    n_mux: int
    """Cells per multiplex frame."""

    @property
    def carriers(self) -> int:
        return self.kmax - self.kmin + 1

    def column(self, k: int) -> int:
        return k - self.kmin


def scattered_pilots(mode: Robustness, kmin: int, kmax: int, symbol: int) -> dict[int, int]:
    """The gain references of one symbol of a frame: carrier -> phase
    (8.4.4); none on an unused carrier, mode D's centre."""
    x, y, k0 = mode.scattered_x, mode.scattered_y, mode.scattered_k0
    n, m = symbol % y, symbol // y
    out = {}
    for k in range(kmin, kmax + 1):
        if (k - k0 - x * n) % (x * y) == 0 and k not in mode.unused:
            p = (k - k0 - n * x) // (x * y)
            out[k] = (4 * mode.scattered_z[n][m] + p * mode.scattered_w[n][m]
                      + p * p * (1 + symbol) * mode.scattered_q) % 1024
    return out


@lru_cache(maxsize=None)
def layout(mode_name: str, occupancy: int) -> Layout:
    """The layout of one robustness mode at one spectrum occupancy."""
    mode = MODES.get(mode_name)
    if mode is None:
        raise Unsupported(f"robustness mode {mode_name}")
    if occupancy not in mode.occupancies:
        raise Unsupported(f"spectrum occupancy {occupancy} in robustness mode {mode_name}")
    kmin, kmax = mode.occupancies[occupancy]
    width = kmax - kmin + 1
    pilots = np.zeros((mode.symbols, width), np.complex128)
    is_pilot = np.zeros((mode.symbols, width), bool)
    boosted = set(mode.boosted[occupancy])
    for s in range(mode.symbols):
        # Scattered first, then time, then frequency references: a later
        # one's value replaces an earlier one's on a cell that both name.
        for k, phase in scattered_pilots(mode, kmin, kmax, s).items():
            pilots[s, k - kmin] = _polar(2.0 if k in boosted else 2 ** 0.5, phase)
            is_pilot[s, k - kmin] = True
        if s == 0:
            for k, phase in mode.time_pilots.items():
                if kmin <= k <= kmax:
                    pilots[s, k - kmin] = _polar(2 ** 0.5, phase)
                    is_pilot[s, k - kmin] = True
        for k, phase in mode.frequency_pilots.items():
            if kmin <= k <= kmax:
                pilots[s, k - kmin] = _polar(2 ** 0.5, phase)
                is_pilot[s, k - kmin] = True
    unused = np.zeros(width, bool)
    for k in mode.unused:
        if kmin <= k <= kmax:
            unused[k - kmin] = True
    fac = np.zeros((mode.symbols, width), bool)
    for s, k in mode.fac_cells:
        fac[s, k - kmin] = True
    fac_cells = (np.array([s for s, _ in mode.fac_cells]), np.array([k - kmin for _, k in mode.fac_cells]))
    data = ~is_pilot & ~unused[None, :]
    sdc_symbols = SDC_SYMBOLS[mode.name]
    sdc_mask = np.zeros_like(data)
    sdc_mask[:sdc_symbols] = data[:sdc_symbols] & ~fac[:sdc_symbols]
    sdc = np.nonzero(sdc_mask)
    frames, symbols, columns = [], [], []
    for frame in range(FRAMES_PER_SUPERFRAME):
        msc_mask = data & ~fac
        if frame == 0:
            msc_mask &= ~sdc_mask
        s, c = np.nonzero(msc_mask)
        frames.append(np.full(len(s), frame))
        symbols.append(s)
        columns.append(c)
    cells = len(np.concatenate(symbols))
    n_mux = cells // FRAMES_PER_SUPERFRAME
    keep = FRAMES_PER_SUPERFRAME * n_mux
    msc = tuple(np.concatenate(a)[:keep] for a in (frames, symbols, columns))
    for array in (pilots, is_pilot):
        array.setflags(write=False)
    return Layout(mode=mode, occupancy=occupancy, kmin=kmin, kmax=kmax, pilots=pilots,
                  is_pilot=is_pilot, fac=fac_cells, sdc=sdc, msc=msc, n_mux=n_mux)
