"""A DRM transmitter for the tests (docs/design/later-milestones.md, section 6):
broadcasts are other people's works, so the tests make their signals.

It writes, from ETSI ES 201 980 and apart from the decoder's code and
tables (src/radiolack/drm/), DRM30 in any robustness mode, A to D, at
any spectrum occupancy that the mode takes, 4.5 to 20 kHz: the FAC, an SDC in 4-QAM or 16-QAM and an MSC in 16-QAM or
64-QAM with equal or unequal protection, long or short interleaving, the
streams' bytes given, at 48 kHz around 0 Hz. The convolutional encoder
runs bit after bit through its shift register; the tables are typed again
in the standard's own notation. `Channel` then adds what a receiver meets:
a frequency offset, a sample clock off by some ppm, an echo, noise, and
samples lost.

Its audio part writes what a stream carries (5.3, 5.4 and 6.5): AAC
audio super frames, under equal or unequal protection, of silent ER AAC
frames written field by field, which libfaad decodes to silence, since no
AAC encoder is at hand; xHE-AAC audio super frames of the access units
given, the frames running on from one super frame to the next, with
delayed borders; and the text message's pieces.

Its data part writes, from ES 201 980 (6.4.3.6 and 6.6), TS 101 968,
EN 300 401 (5.3.3) and TS 102 979, a data application's SDC entity, the
packets of a data stream in packet mode with data units, the MSC data
groups they carry, and Journaline's objects of made-up pages, their CRCs
bit after bit (`DataApplication`, `PacketStream`, `msc_data_group`,
`jml_object`), and, from EN 301 234 and TS 101 499, the slideshow's MOT
objects in MOT header mode and their made-up PNG images (`mot_header`,
`mot_object`, `png_image`).

It imports NumPy alone, and zlib for Journaline's deflated objects and
the PNG images.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
import zlib

import numpy as np

FS = 48000


@dataclass(frozen=True)
class Mode:
    """One robustness mode, in the standard's notation."""
    tu: int
    tg: int
    symbols: int
    """Symbols per frame."""
    sdc_symbols: int
    """The SDC's symbols at the start of a superframe."""
    carriers: dict[int, tuple[int, int]]
    """Table 84: by spectrum occupancy, the lowest and highest carriers."""
    unused: list[int]
    """The carriers that carry nothing, the centre's and, in mode A, its
    neighbours, a gain reference that falls there left out."""
    frequency_references: list[tuple[int, int]]
    """Table 87: carrier and phase index, in 1/1024 turns."""
    time_references: list[tuple[int, int]]
    """8.4.3: the time references, carrier and phase index."""
    gain_x: int
    gain_y: int
    gain_k0: int
    gain_w: list[list[int]]
    gain_z: list[list[int]]
    gain_q: int
    """8.4.4.3: the gain references' x, y, k0 and the W, Z, Q matrices."""
    boosted: dict[int, list[int]]
    """8.4.4: by spectrum occupancy, the boosted gain references."""
    fac_cells: dict[int, list[int]]
    """8.5: the FAC cells, by symbol."""


ROBUSTNESS = {
    "A": Mode(
        tu=1152, tg=128, symbols=15, sdc_symbols=2, carriers={0: (2, 102), 1: (2, 114), 2: (-102, 102), 3: (-114, 114), 4: (-98, 314), 5: (-110, 350)},
        unused=[-1, 0, 1],
        frequency_references=[(18, 205), (54, 836), (72, 215)],
        time_references=[(17, 973), (18, 205), (19, 717), (21, 264), (28, 357), (29, 357), (32, 952), (33, 440),
                         (39, 856), (40, 88), (41, 88), (53, 68), (54, 836), (55, 836), (56, 836), (60, 1008),
                         (61, 1008), (63, 752), (71, 215), (72, 215), (73, 727)],
        gain_x=4, gain_y=5, gain_k0=2,
        gain_w=[[228, 341, 455], [455, 569, 683], [683, 796, 910], [910, 0, 114], [114, 228, 341]],
        gain_z=[[0, 81, 248], [18, 106, 106], [122, 116, 31], [129, 129, 39], [33, 32, 111]],
        gain_q=36,
        boosted={0: [2, 6, 98, 102], 1: [2, 6, 110, 114], 2: [-102, -98, 98, 102], 3: [-114, -110, 110, 114],
                 4: [-98, -94, 310, 314], 5: [-110, -106, 346, 350]},
        fac_cells={
            2: [26, 46, 66, 86], 3: [10, 30, 50, 70, 90], 4: [14, 22, 34, 62, 74, 94], 5: [26, 38, 58, 66, 78],
            6: [22, 30, 42, 62, 70, 82], 7: [26, 34, 46, 66, 74, 86], 8: [10, 30, 38, 50, 58, 70, 78, 90],
            9: [14, 22, 34, 42, 62, 74, 82, 94], 10: [26, 38, 46, 66, 86], 11: [10, 30, 50, 70, 90],
            12: [14, 34, 74, 94], 13: [38, 58, 78],
        }),
    "B": Mode(
        tu=1024, tg=256, symbols=15, sdc_symbols=2, carriers={0: (1, 91), 1: (1, 103), 2: (-91, 91), 3: (-103, 103), 4: (-87, 279), 5: (-99, 311)},
        unused=[0],
        frequency_references=[(16, 331), (48, 651), (64, 555)],
        time_references=[(14, 304), (16, 331), (18, 108), (20, 620), (24, 192), (26, 704), (32, 44), (36, 432),
                         (42, 588), (44, 844), (48, 651), (49, 651), (50, 651), (54, 460), (56, 460), (62, 944),
                         (64, 555), (66, 940), (68, 428)],
        gain_x=2, gain_y=3, gain_k0=1,
        gain_w=[[512, 0, 512, 0, 512], [0, 512, 0, 512, 0], [512, 0, 512, 0, 512]],
        gain_z=[[0, 57, 164, 64, 12], [168, 255, 161, 106, 118], [25, 232, 132, 233, 38]],
        gain_q=12,
        boosted={0: [1, 3, 89, 91], 1: [1, 3, 101, 103], 2: [-91, -89, 89, 91], 3: [-103, -101, 101, 103],
                 4: [-87, -85, 277, 279], 5: [-99, -97, 309, 311]},
        fac_cells={
            2: [13, 25, 43, 55, 67], 3: [15, 27, 45, 57, 69], 4: [17, 29, 47, 59, 71], 5: [19, 31, 49, 61, 73],
            6: [9, 21, 33, 51, 63, 75], 7: [11, 23, 35, 53, 65, 77], 8: [13, 25, 37, 55, 67, 79],
            9: [15, 27, 39, 57, 69, 81], 10: [17, 29, 41, 59, 71, 83], 11: [19, 31, 43, 61, 73],
            12: [21, 33, 45, 63, 75], 13: [23, 35, 47, 65, 77],
        }),
    "C": Mode(
        tu=704, tg=256, symbols=20, sdc_symbols=3, carriers={3: (-69, 69), 5: (-67, 213)}, unused=[0],
        frequency_references=[(11, 214), (33, 392), (44, 242)],
        time_references=[(8, 722), (10, 466), (11, 214), (12, 214), (14, 479), (16, 516), (18, 260), (22, 577),
                         (24, 662), (28, 3), (30, 771), (32, 392), (33, 392), (36, 37), (38, 37), (42, 474),
                         (44, 242), (45, 242), (46, 754)],
        gain_x=2, gain_y=2, gain_k0=1,
        gain_w=[[465, 372, 279, 186, 93, 0, 931, 838, 745, 652], [931, 838, 745, 652, 559, 465, 372, 279, 186, 93]],
        gain_z=[[0, 76, 29, 76, 9, 190, 161, 248, 33, 108], [179, 178, 83, 253, 127, 105, 101, 198, 250, 145]],
        gain_q=12,
        boosted={3: [-69, -67, 67, 69], 5: [-67, -65, 211, 213]},
        fac_cells={
            3: [9, 21, 45, 57], 4: [23, 35, 47], 5: [13, 25, 37, 49], 6: [15, 27, 39, 51],
            7: [5, 17, 29, 41, 53], 8: [7, 19, 31, 43, 55], 9: [9, 21, 45, 57], 10: [23, 35, 47],
            11: [13, 25, 37, 49], 12: [15, 27, 39, 51], 13: [5, 17, 29, 41, 53], 14: [7, 19, 31, 43, 55],
            15: [9, 21, 45, 57], 16: [23, 35, 47], 17: [13, 25, 37, 49], 18: [15, 27, 39, 51],
        }),
    "D": Mode(
        tu=448, tg=352, symbols=24, sdc_symbols=3, carriers={3: (-44, 44), 5: (-43, 135)}, unused=[0],
        frequency_references=[(7, 788), (21, 1014), (28, 332)],
        time_references=[(5, 636), (6, 124), (7, 788), (8, 788), (9, 200), (11, 688), (12, 152), (14, 920),
                         (15, 920), (17, 644), (18, 388), (20, 652), (21, 1014), (23, 176), (24, 176), (26, 752),
                         (27, 496), (28, 332), (29, 432), (30, 964), (32, 452)],
        gain_x=1, gain_y=3, gain_k0=1,
        gain_w=[[366, 439, 512, 585, 658, 731, 805, 878], [731, 805, 878, 951, 0, 73, 146, 219],
                [73, 146, 219, 293, 366, 439, 512, 585]],
        gain_z=[[0, 240, 17, 60, 220, 38, 151, 101], [110, 7, 78, 82, 175, 150, 106, 25],
                [165, 7, 252, 124, 253, 177, 197, 142]],
        gain_q=14,
        boosted={3: [-44, -43, 43, 44], 5: [-43, -42, 134, 135]},
        fac_cells={
            3: [9, 18, 27], 4: [10, 19], 5: [11, 20, 29], 6: [12, 30], 7: [13, 22, 31], 8: [5, 14, 23, 32],
            9: [6, 15, 24, 33], 10: [16, 25, 34], 11: [8, 17, 26, 35], 12: [9, 18, 27, 36], 13: [10, 19, 37],
            14: [11, 20, 29], 15: [12, 30], 16: [13, 22, 31], 17: [5, 14, 23, 32], 18: [6, 15, 24, 33],
            19: [16, 25, 34], 20: [8, 17, 26, 35], 21: [9, 18, 27, 36], 22: [10, 19, 37],
        }),
}

# Table 67: puncturing patterns, by code rate, each row B0 to B3.
PUNCTURING = {
    "1/4": ["1", "1", "1", "1"], "3/10": ["111", "111", "111", "100"], "1/3": ["1", "1", "1", "0"],
    "4/11": ["1111", "1111", "1110", "0000"], "1/2": ["1", "1", "0", "0"],
    "4/7": ["1111", "1010", "0100", "0000"], "3/5": ["111", "101", "000", "000"],
    "2/3": ["11", "10", "00", "00"], "8/11": ["11111111", "10010010", "00000000", "00000000"],
    "3/4": ["111", "100", "000", "000"], "4/5": ["1111", "1000", "0000", "0000"],
    "7/8": ["1111111", "1000000", "0000000", "0000000"], "8/9": ["11111111", "10000000", "00000000", "00000000"],
}
# Table 68: the tail's puncturing by r_p, each row B0 to B3 over the six tail bits.
TAIL_PUNCTURING = [
    ["111111", "111111", "000000", "000000"], ["111111", "111111", "100000", "000000"],
    ["111111", "111111", "100100", "000000"], ["111111", "111111", "110100", "000000"],
    ["111111", "111111", "110110", "000000"], ["111111", "111111", "111110", "000000"],
    ["111111", "111111", "111111", "000000"], ["111111", "111111", "111111", "100000"],
    ["111111", "111111", "111111", "100100"], ["111111", "111111", "111111", "110100"],
    ["111111", "111111", "111111", "110101"], ["111111", "111111", "111111", "111101"],
]
# Tables 69 and 70: the MSC's code rates by protection level, then RY_lcm.
MSC_RATES = {
    16: [(["1/3", "2/3"], 3), (["1/2", "3/4"], 4)],
    64: [(["1/4", "1/2", "3/4"], 4), (["1/3", "2/3", "4/5"], 15), (["1/2", "3/4", "7/8"], 8),
         (["2/3", "4/5", "8/9"], 45)],
}
SDC_RATES = {16: ["1/3", "2/3"], 4: ["1/2"]}


def prbs(count: int) -> np.ndarray:
    """7.2.2: x^9 + x^5 + 1, the register all ones at the start."""
    register = [1] * 9
    out = np.empty(count, np.uint8)
    for i in range(count):
        bit = register[4] ^ register[8]
        out[i] = bit
        register = [bit] + register[:8]
    return out


def crc_bits(bits, degree: int, taps: list[int]) -> list[int]:
    """Annex D: the register of ones, the polynomial's terms below its
    degree, the result inverted, highest bit first."""
    register = [1] * degree
    for bit in bits:
        feedback = register[degree - 1] ^ int(bit)
        register = [0] + register[:-1]
        if feedback:
            for tap in taps:
                register[tap] ^= 1
    return [1 - bit for bit in reversed(register)]


def to_bits(value: int, count: int) -> list[int]:
    return [(value >> (count - 1 - i)) & 1 for i in range(count)]


def convolve(bits: list[int]) -> list[list[int]]:
    """7.3.3: the mother code's four outputs b0 to b3 for each bit, from a
    zeroed register, the tail of six zeros included in `bits`."""
    register = [0] * 6        # a(i-1) ... a(i-6)
    out = []
    for a in bits:
        r = [a] + register    # r[d] = a(i-d)
        out.append([
            r[0] ^ r[2] ^ r[3] ^ r[5] ^ r[6],
            r[0] ^ r[1] ^ r[2] ^ r[3] ^ r[6],
            r[0] ^ r[1] ^ r[4] ^ r[6],
            r[0] ^ r[2] ^ r[3] ^ r[5] ^ r[6],
        ])
        register = r[:6]
    return out


def rate_size(rate: str) -> tuple[int, int]:
    """(RX, RY): a pattern's information bits and the bits it sends."""
    rows = PUNCTURING[rate]
    return len(rows[0]), sum(row.count("1") for row in rows)


def punctured_code(parts: list[tuple[str, int]], tail_rate: str, sent_b: int | None,
                   cyclic_tail: bool = False) -> list[int]:
    """Encodes a level: `parts` are (code rate, information bits) in order,
    the last being part B, then the tail, punctured by table 68 from
    part B's sent bits, or cyclically when the tail follows part B's
    pattern, as the FAC's does."""
    bits = [bit for _, data in parts for bit in data] + [0] * 6
    coded = convolve(bits)
    out = []
    position = 0
    for rate, data in parts:
        rows = PUNCTURING[rate]
        for i in range(len(data)):
            column = i % len(rows[0])
            out.extend(coded[position][j] for j in range(4) if rows[j][column] == "1")
            position += 1
    if cyclic_tail:
        rate, data = parts[-1]
        rows = PUNCTURING[rate]
        for i in range(len(data), len(data) + 6):
            column = i % len(rows[0])
            out.extend(coded[position][j] for j in range(4) if rows[j][column] == "1")
            position += 1
        return out
    rx, ry = rate_size(tail_rate)
    r = (sent_b - 12) - ry * ((sent_b - 12) // ry)
    rows = TAIL_PUNCTURING[r]
    for column in range(6):
        out.extend(coded[position][j] for j in range(4) if rows[j][column] == "1")
        position += 1
    return out


def interleave(bits: list, t0: int) -> list:
    """7.3.4: position i sends the bit that the permutation names."""
    size = len(bits)
    s = 1
    while s < size:
        s *= 2
    q = s // 4 - 1
    pi = [0]
    while len(pi) < size:
        value = (t0 * pi[-1] + q) % s
        while value >= size:
            value = (t0 * value + q) % s
        pi.append(value)
    return [bits[p] for p in pi]


def axis(qam: int, levels: list[int]) -> float:
    """7.4: one axis's value from its levels' bits, y0 first."""
    levels = [int(bit) for bit in levels]
    if qam == 4:
        return (1 - 2 * levels[0]) / np.sqrt(2)
    if qam == 16:
        y0, y1 = levels
        return {(0, 0): 3, (0, 1): -1, (1, 0): 1, (1, 1): -3}[(y0, y1)] / np.sqrt(10)
    y0, y1, y2 = levels
    return {(0, 0, 0): 7, (0, 0, 1): -1, (0, 1, 0): 3, (0, 1, 1): -5, (1, 0, 0): 5, (1, 0, 1): -3,
            (1, 1, 0): 1, (1, 1, 1): -7}[(y0, y1, y2)] / np.sqrt(42)


@dataclass
class Multilevel:
    """One channel's multilevel code over n1 + n2 cells (7.3.1)."""
    qam: int
    rates_a: list[str]
    rates_b: list[str]
    n1: int
    n2: int
    cyclic_tail: bool = False

    def sizes(self) -> list[tuple[int, int]]:
        """Each level's information bits in parts A and B."""
        out = []
        for rate_a, rate_b in zip(self.rates_a, self.rates_b):
            rx_a, ry_a = rate_size(rate_a)
            rx_b, ry_b = rate_size(rate_b)
            m1 = 2 * self.n1 * rx_a // ry_a
            if self.cyclic_tail:
                m2 = 2 * self.n2 * rx_b // ry_b - 6
            else:
                m2 = rx_b * ((2 * self.n2 - 12) // ry_b)
            out.append((m1, m2))
        return out

    @property
    def bits_a(self) -> int:
        return sum(m1 for m1, _ in self.sizes())

    @property
    def bits(self) -> int:
        return sum(m1 + m2 for m1, m2 in self.sizes())

    def cells(self, data: np.ndarray) -> np.ndarray:
        """The cells of the information bits, energy dispersal included."""
        data = np.asarray(data, np.uint8) ^ prbs(self.bits)
        sizes = self.sizes()
        position, level_a = 0, []
        for m1, _ in sizes:
            level_a.append(list(data[position:position + m1]))
            position += m1
        level_b = []
        for _, m2 in sizes:
            level_b.append(list(data[position:position + m2]))
            position += m2
        interleavers = {4: [21], 16: [13, 21], 64: [None, 13, 21]}[self.qam]
        streams = []
        for level, (rate_a, rate_b) in enumerate(zip(self.rates_a, self.rates_b)):
            parts = ([(rate_a, level_a[level])] if self.n1 else []) + [(rate_b, level_b[level])]
            coded = punctured_code(parts, rate_b, 2 * self.n2, self.cyclic_tail)
            assert len(coded) == 2 * (self.n1 + self.n2), (len(coded), self.n1, self.n2)
            t0 = interleavers[level]
            if t0 is not None:
                coded = (interleave(coded[:2 * self.n1], t0) if self.n1 else []) + \
                    interleave(coded[2 * self.n1:], t0)
            streams.append(coded)
        values = [axis(self.qam, [stream[i] for stream in streams]) for i in range(2 * (self.n1 + self.n2))]
        return np.array(values[0::2]) + 1j * np.array(values[1::2])


def msc_code(qam: int, protection_a: int, protection_b: int, bytes_a: int, cells: int) -> Multilevel:
    """The MSC's code: part A's cells from its bytes (7.3.1.1)."""
    rates_a, lcm = MSC_RATES[qam][protection_a]
    rates_b, _ = MSC_RATES[qam][protection_b]
    total = sum(rx / ry for rx, ry in map(rate_size, rates_a))
    n1 = int(np.ceil(8 * bytes_a / (2 * lcm * total))) * lcm if bytes_a else 0
    return Multilevel(qam, rates_a, rates_b, n1, cells - n1)


def scattered(mode: Mode, occupancy: int, symbol: int) -> dict[int, complex]:
    """8.4.4: the gain references of one symbol of a frame."""
    n, m = symbol % mode.gain_y, symbol // mode.gain_y
    kmin, kmax = mode.carriers[occupancy]
    out = {}
    for k in range(kmin, kmax + 1):
        p = (k - mode.gain_k0 - mode.gain_x * n) / (mode.gain_x * mode.gain_y)
        if p == int(p) and k not in mode.unused:
            p = int(p)
            phase = (4 * mode.gain_z[n][m] + p * mode.gain_w[n][m] + p * p * (1 + symbol) * mode.gain_q) % 1024
            amplitude = 2.0 if k in mode.boosted[occupancy] else np.sqrt(2)
            out[k] = amplitude * np.exp(2j * np.pi * phase / 1024)
    return out


@dataclass
class Frame:
    """Where a mode's cells lie in a superframe at one spectrum occupancy."""
    kmin: int
    kmax: int
    pilots: list[dict[int, complex]]
    """Each symbol's pilots, scattered first, then time, then frequency
    references, a later one's value taking a shared cell."""
    sdc_cells: list[tuple[int, int]]
    msc_cells: list[tuple[int, int, int]]
    n_mux: int


@cache
def frame_map(name: str, occupancy: int = 3) -> Frame:
    mode = ROBUSTNESS[name]
    kmin, kmax = mode.carriers[occupancy]

    def reference(k: int, phase: int) -> dict[int, complex]:
        return {k: np.sqrt(2) * np.exp(2j * np.pi * phase / 1024)} if kmin <= k <= kmax else {}

    pilots = []
    for s in range(mode.symbols):
        symbol = scattered(mode, occupancy, s)
        if s == 0:
            for k, phase in mode.time_references:
                symbol.update(reference(k, phase))
        for k, phase in mode.frequency_references:
            symbol.update(reference(k, phase))
        pilots.append(symbol)
    # A frame's cells that are neither pilots, FAC nor unused, in order: symbol, then carrier.
    data = [(s, k) for s in range(mode.symbols) for k in range(kmin, kmax + 1)
            if k not in mode.unused and k not in pilots[s] and k not in mode.fac_cells.get(s, [])]
    msc = [(f, s, k) for f in range(3) for s, k in data if f > 0 or s >= mode.sdc_symbols]
    return Frame(kmin, kmax, pilots, [(s, k) for s, k in data if s < mode.sdc_symbols], msc, len(msc) // 3)


# Mode B's at 10 kHz, which most tests use.
PILOTS = frame_map("B").pilots
SDC_CELLS = frame_map("B").sdc_cells
MSC_CELLS = frame_map("B").msc_cells
N_MUX = frame_map("B").n_mux


@dataclass
class Service:
    """What the transmitter sends: one audio service in one stream, or
    more streams beside it."""
    robustness: str = "B"
    occupancy: int = 3
    msc_qam: int = 64
    msc_mode: int | None = None
    """The FAC's MSC mode as sent, for a reserved one; msc_qam's by default."""
    sdc_qam: int = 16
    protection_a: int = 0
    protection_b: int = 1
    streams: list[tuple[int, int]] = field(default_factory=lambda: [(0, 1048)])
    """Each stream's bytes in parts A and B."""
    long_interleaving: bool = True
    label: str = "Test"
    service_id: int = 0xE0F001
    seed: int = 1
    audio: AudioEntity = field(default_factory=lambda: AudioEntity())
    source: Callable[[], list[bytes]] | None = None
    """Each multiplex frame's streams, random bytes when None."""
    others: list[OtherService] = field(default_factory=list)
    """The multiplex's other audio services, short ids 1 on."""
    applications: list[DataApplication] = field(default_factory=list)
    """The data applications that the SDC announces."""
    packet_streams: dict[int, PacketStream] = field(default_factory=dict)
    """The streams, by index, whose bytes a packet stream writes when
    ``source`` is None."""


@dataclass
class OtherService:
    """Another audio service of the multiplex, in a stream of its own."""
    label: str
    stream: int
    audio: AudioEntity = field(default_factory=lambda: AudioEntity())


@dataclass
class AudioEntity:
    """6.4.3.10: the SDC's audio entity of the one service, by default
    AAC with SBR, parametric stereo, a 24 kHz core and a text message."""
    coding: int = 0
    sbr: bool = True
    mode: int = 1
    rate: int = 3
    text: bool = True
    config: bytes = b""


FAC_SERVICES = {1: 4, 2: 8, 3: 12, 4: 0}
"""6.3.4: the FAC's code for that many audio services and no data service."""


def sdc_entities(service: Service) -> list[int]:
    """6.4: the SDC's data entities: the multiplex, then each audio
    service's label and audio, short id 0 the first, in stream 0."""
    bits: list[int] = []

    def entity(kind: int, body: list[int], length: int):
        bits.extend(to_bits(length, 7) + [0] + to_bits(kind, 4) + body)

    body = to_bits(service.protection_a, 2) + to_bits(service.protection_b, 2)
    for bytes_a, bytes_b in service.streams:
        body += to_bits(bytes_a, 12) + to_bits(bytes_b, 12)
    entity(0, body, len(service.streams) * 3)
    services = [(service.label, 0, service.audio)] + [(other.label, other.stream, other.audio)
                                                      for other in service.others]
    for short_id, (name, _, _) in enumerate(services):
        label = name.encode()
        entity(1, to_bits(short_id, 2) + [0, 0] + [bit for byte in label for bit in to_bits(byte, 8)], len(label))
    for short_id, (_, stream, audio) in enumerate(services):
        entity(9, to_bits(short_id, 2) + to_bits(stream, 2) + to_bits(audio.coding, 2) + [int(audio.sbr)]
               + to_bits(audio.mode, 2) + to_bits(audio.rate, 3) + [int(audio.text), 0] + to_bits(0, 5) + [0]
               + [bit for byte in audio.config for bit in to_bits(byte, 8)], 2 + len(audio.config))
    for application in service.applications:
        # Packet mode, data units, enhancement off, the DAB domain (TS 101 968, 4.3).
        entity(5, to_bits(application.short_id, 2) + to_bits(application.stream, 2) + [1, 1]
               + to_bits(application.packet_id, 2) + [0] + to_bits(1, 3) + to_bits(application.packet_length, 8)
               + to_bits(0, 5) + to_bits(application.user_type, 11) + bytes_bits(application.data),
               4 + len(application.data))
    return bits


class Transmitter:
    """DRM30 in the service's robustness mode at 10 kHz, frame after frame."""

    def __init__(self, service: Service):
        self.service = service
        self.mode = ROBUSTNESS[service.robustness]
        self.frame = frame_map(service.robustness, service.occupancy)
        sdc_rates = SDC_RATES[service.sdc_qam]
        self.sdc_code = Multilevel(service.sdc_qam, sdc_rates, sdc_rates, 0, len(self.frame.sdc_cells))
        self.msc_code = msc_code(service.msc_qam, service.protection_a, service.protection_b,
                                 sum(a for a, _ in service.streams), self.frame.n_mux)
        self.fac_code = Multilevel(4, ["3/5"], ["3/5"], 0, 65, cyclic_tail=True)
        self.depth = 5 if service.long_interleaving else 1
        self.rng = np.random.default_rng(service.seed)
        self.sent: list[list[bytes]] = []
        """Each multiplex frame's streams, in the order sent."""
        self._interleaved: list[np.ndarray] = []
        self.frame_count = 0

    def fac_bits(self, identity: int) -> list[int]:
        service = self.service
        bits = [0] + to_bits(identity, 2) + [0] + to_bits(service.occupancy, 3)
        bits += [0 if service.long_interleaving else 1]
        msc_mode = service.msc_mode if service.msc_mode is not None else 0 if service.msc_qam == 64 else 3
        bits += to_bits(msc_mode, 2) + [0 if service.sdc_qam == 16 else 1]
        bits += to_bits(FAC_SERVICES[1 + len(service.others)], 4) + to_bits(0, 3) + [0, 0]
        # Each frame describes one service in turn (6.3.4).
        short_id = identity % (1 + len(service.others))
        bits += to_bits(service.service_id + short_id, 24) + to_bits(short_id, 2) + [0] + to_bits(0, 4) + [0] \
            + to_bits(0, 5)
        bits += [0] * 7
        return bits + crc_bits(bits, 8, [2, 3, 4, 0])

    def sdc_bits(self) -> np.ndarray:
        total = self.sdc_code.bits
        useful = (total - 20) // 8
        entities = sdc_entities(self.service)
        data = [0, 0, 0, 0] + entities
        data += [0] * (4 + 8 * useful - len(data))
        crc = crc_bits([0, 0, 0, 0] + data, 16, [5, 12, 0])
        return np.array(data + crc + [0] * (total - len(data) - 16), np.uint8)

    def multiplex_frame(self) -> np.ndarray:
        """The next multiplex frame's bits from fresh streams."""
        if self.service.source is not None:
            streams = self.service.source()
            assert [len(stream) for stream in streams] == [a + b for a, b in self.service.streams]
        else:
            streams = [self.service.packet_streams[index].frame(a + b) if index in self.service.packet_streams
                       else bytes(self.rng.integers(0, 256, a + b, dtype=np.uint8))
                       for index, (a, b) in enumerate(self.service.streams)]
        self.sent.append(streams)
        high = [s[:a] for s, (a, _) in zip(streams, self.service.streams)]
        low = [s[a:] for s, (a, _) in zip(streams, self.service.streams)]
        data = b"".join(high) + b"".join(low)
        bits = np.unpackbits(np.frombuffer(data, np.uint8))
        return np.concatenate([bits, np.zeros(self.msc_code.bits - len(bits), np.uint8)])

    def _cell_interleaved(self) -> np.ndarray:
        """7.6: the next multiplex frame's cells after the cell interleaver."""
        cells = self.msc_code.cells(self.multiplex_frame())
        self._interleaved.append(cells)
        if len(self._interleaved) > self.depth:
            self._interleaved.pop(0)
        n_mux = self.frame.n_mux
        permutation = interleave(list(range(n_mux)), 5)
        out = np.empty(n_mux, complex)
        for i in range(n_mux):
            age = i % self.depth
            frames = self._interleaved
            source = frames[-1 - age] if age < len(frames) else np.zeros(n_mux)
            out[i] = source[permutation[i]]
        return out

    def superframe(self) -> list[np.ndarray]:
        """Three frames, each (symbols, carriers kmin..kmax)."""
        mode, layout = self.mode, self.frame
        msc = np.concatenate([self._cell_interleaved() for _ in range(3)])
        dummy = len(layout.msc_cells) - 3 * layout.n_mux
        scale = np.sqrt(42) if self.service.msc_qam == 64 else np.sqrt(10)
        msc = np.concatenate([msc, np.array([(1 + 1j) if i % 2 == 0 else (1 - 1j) for i in range(dummy)]) / scale])
        sdc = self.sdc_code.cells(self.sdc_bits())
        frames = []
        msc_position = 0
        for f in range(3):
            grid = np.zeros((mode.symbols, layout.kmax - layout.kmin + 1), complex)
            for s in range(mode.symbols):
                for k, value in layout.pilots[s].items():
                    grid[s, k - layout.kmin] = value
            fac = self.fac_code.cells(np.array(self.fac_bits(f), np.uint8)[:self.fac_code.bits])
            fac_cells = [(s, k) for s in sorted(mode.fac_cells) for k in mode.fac_cells[s]]
            for (s, k), value in zip(fac_cells, fac):
                grid[s, k - layout.kmin] = value
            if f == 0:
                for (s, k), value in zip(layout.sdc_cells, sdc):
                    grid[s, k - layout.kmin] = value
            for frame, s, k in layout.msc_cells:
                if frame == f:
                    grid[s, k - layout.kmin] = msc[msc_position]
                    msc_position += 1
            frames.append(grid)
            self.frame_count += 1
        return frames

    def samples(self, superframes: int) -> np.ndarray:
        """The signal of whole superframes at 48 kHz, its power near 1."""
        mode, layout = self.mode, self.frame
        out = []
        for _ in range(superframes):
            for grid in self.superframe():
                for row in grid:
                    spectrum = np.zeros(mode.tu, complex)
                    spectrum[np.arange(layout.kmin, layout.kmax + 1) % mode.tu] = row
                    symbol = np.fft.ifft(spectrum) * mode.tu / np.sqrt(layout.kmax - layout.kmin)
                    out.append(np.concatenate([symbol[-mode.tg:], symbol]))
        return np.concatenate(out)


@dataclass
class Channel:
    """What lies between the transmitter and the receiver's channel."""
    snr_db: float | None = None
    """Over the signal's band; None for none."""
    frequency_hz: float = 0.0
    clock_ppm: float = 0.0
    echo: tuple[float, float, float] | None = None
    """(delay in samples, relative amplitude, Doppler in Hz)."""
    lost: tuple[int, int] | None = None
    """(sample, count): samples removed."""
    seed: int = 2
    robustness: str = "B"
    occupancy: int = 3
    """The signal's robustness mode and spectrum occupancy, whose band the
    signal-to-noise ratio is over."""

    def apply(self, samples: np.ndarray) -> np.ndarray:
        rng = np.random.default_rng(self.seed)
        out = samples.astype(complex)
        if self.echo is not None:
            delay, amplitude, doppler = self.echo
            whole = int(delay)
            delayed = np.concatenate([np.zeros(whole, complex), out[:len(out) - whole]])
            n = np.arange(len(out))
            out = out + amplitude * delayed * np.exp(2j * np.pi * doppler * n / FS)
        if self.clock_ppm:
            # The receiver's clock runs faster by clock_ppm: it reads the
            # signal at times n (1 - ppm) in the transmitter's samples.
            t = np.arange(int(len(out) / (1 + self.clock_ppm * 1e-6)) - 2) * (1 + self.clock_ppm * 1e-6)
            out = np.interp(t, np.arange(len(out)), out.real) + 1j * np.interp(t, np.arange(len(out)), out.imag)
        if self.frequency_hz:
            out = out * np.exp(2j * np.pi * self.frequency_hz * np.arange(len(out)) / FS)
        if self.lost is not None:
            at, count = self.lost
            out = np.concatenate([out[:at], out[at + count:]])
        if self.snr_db is not None:
            # The signal's power lies within its channel of the 48 kHz.
            layout = frame_map(self.robustness, self.occupancy)
            band = (layout.kmax - layout.kmin + 1) / ROBUSTNESS[self.robustness].tu
            noise_power = np.mean(np.abs(out) ** 2) / band * 10 ** (-self.snr_db / 10)
            noise = rng.normal(size=len(out)) + 1j * rng.normal(size=len(out))
            out = out + noise * np.sqrt(noise_power / 2)
        return out


def ofdm_noise(tu: int, tg: int, symbols: int, seed: int = 3) -> np.ndarray:
    """Random OFDM symbols of a robustness mode's timing without DRM's
    pilots, which only the guard interval's structure makes recognisable."""
    rng = np.random.default_rng(seed)
    out = []
    width = int(10000 / FS * tu)
    for _ in range(symbols):
        spectrum = np.zeros(tu, complex)
        carriers = np.arange(-width // 2, width // 2 + 1) % tu
        spectrum[carriers] = (rng.choice([-1, 1], len(carriers)) + 1j * rng.choice([-1, 1], len(carriers)))
        symbol = np.fft.ifft(spectrum) * tu / np.sqrt(len(carriers) * 2)
        out.append(np.concatenate([symbol[-tg:], symbol]))
    return np.concatenate(out)


def am_carrier(seconds: float, offset_hz: float = 0.0, seed: int = 4) -> np.ndarray:
    """An AM broadcast: a carrier ``offset_hz`` from the centre, modulated
    at 50% by low-passed noise, whose two sidebands match."""
    n = np.arange(int(seconds * FS))
    rng = np.random.default_rng(seed)
    audio = np.convolve(rng.normal(size=len(n)), np.ones(12) / 12, "same")
    envelope = 1 + 0.5 * audio / np.max(np.abs(audio))
    return envelope * np.exp(2j * np.pi * offset_hz / FS * n)


# Audio ----------------------------------------------------------------------

CRC8_TAPS = [2, 3, 4, 0]        # x^8 + x^4 + x^3 + x^2 + 1
CRC16_TAPS = [5, 12, 0]         # x^16 + x^12 + x^5 + 1


def bytes_bits(data: bytes) -> list[int]:
    return [bit for byte in data for bit in to_bits(byte, 8)]


def bits_bytes(bits: list[int]) -> bytes:
    bits = bits + [0] * (-len(bits) % 8)
    return bytes(sum(bit << (7 - i) for i, bit in enumerate(bits[n:n + 8])) for n in range(0, len(bits), 8))


def silent_aac_frame(stereo: bool = False, gain: int = 100) -> bytes:
    """An ER AAC scalable frame of silence as DRM sends it: its CRC byte,
    then a long window with no scale factor band (max_sfb 0), each
    channel's global gain, no TNS, no long-term prediction, no section,
    and empty reordered spectral data. The CRC covers every bit before the
    spectral data (5.4.2)."""
    bits = [0] + to_bits(0, 2) + [0] + to_bits(0, 6)   # reserved, ONLY_LONG, sine window, max_sfb
    if stereo:
        bits += to_bits(0, 2)                           # ms_mask_present
    channel = [0, 0] + to_bits(gain, 8) + to_bits(0, 14) + to_bits(0, 6)
    bits += channel * (2 if stereo else 1)
    return bits_bytes(crc_bits(bits, 8, CRC8_TAPS)) + bits_bytes(bits)


def aac_superframe(frames: list[bytes], length: int, bytes_a: int = 0) -> bytes:
    """5.4.1: an AAC audio super frame of `length` bytes from frames given
    as their CRC byte then their bytes, each padded with zeros to share the
    payload; under unequal protection, the header and each frame's first
    bytes and CRC in part A's `bytes_a`, as broadcasts send them."""
    count = len(frames)
    header_bits = 12 * (count - 1)
    header_bits += -header_bits % 8
    head = header_bits // 8
    payload = length - head - count
    lengths = [payload // count] * (count - 1) + [payload - payload // count * (count - 1)]
    bodies = [frame[1:] + bytes(size - len(frame) + 1) for frame, size in zip(frames, lengths)]
    assert all(len(body) == size for body, size in zip(bodies, lengths))
    borders, total = [], 0
    for size in lengths[:-1]:
        total += size
        borders += to_bits(total % 4096, 12)
    header = bits_bytes(borders + [0] * (header_bits - len(borders)))
    high = (bytes_a - head - count) // count if bytes_a else 0
    out = header
    for frame, body in zip(frames, bodies):
        out += body[:high] + frame[:1]
    for body in bodies:
        out += body[high:]
    assert len(out) == length
    return out


def text_pieces(message: str, toggle: int = 0) -> list[bytes]:
    """6.5: a text message's four-byte pieces, segment after segment, each
    behind four bytes of 0xFF."""
    data = message.encode()
    chunks = [data[n:n + 16] for n in range(0, len(data), 16)] or [b""]
    assert len(chunks) <= 8 and data
    pieces = []
    for number, chunk in enumerate(chunks):
        first, last = number == 0, number == len(chunks) - 1
        header = [toggle, int(first), int(last), 0] + to_bits(len(chunk) - 1, 4)
        header += to_bits(0b1111, 4) if first else [0] + to_bits(number, 3)
        header += to_bits(0, 4)
        bits = header + bytes_bits(chunk)
        segment = bits_bytes(bits + crc_bits(bits, 16, CRC16_TAPS))
        segment += bytes(-len(segment) % 4)
        pieces.append(b"\xff" * 4)
        pieces += [segment[n:n + 4] for n in range(0, len(segment), 4)]
    return pieces


def xheaac_frame(unit: bytes) -> bytes:
    """5.3.1.2: an access unit and its CRC-16."""
    return unit + bits_bytes(crc_bits(bytes_bits(unit), 16, CRC16_TAPS))


class XheaacSuperframes:
    """5.3.1: xHE-AAC audio super frames of `length` bytes from a
    continuous sequence of audio frames, a border that leaves no room for
    its frame's first byte and its directory element sent in the next
    super frame (0xFFE or 0xFFF)."""

    def __init__(self, length: int):
        self.length = length
        self._bytes = bytearray()
        self._starts: list[int] = []
        """Positions in `_bytes` where frames start."""
        self._delayed: int | None = None

    def add(self, frame: bytes) -> None:
        self._starts.append(len(self._bytes))
        self._bytes += frame

    def next(self) -> bytes:
        """The next super frame; the frames added must fill it."""
        room = self.length - 2
        elements = [] if self._delayed is None else [self._delayed]
        self._delayed = None
        size = 0
        while size < room - 2 * len(elements):
            assert size < len(self._bytes), "not enough frames added"
            if self._starts and self._starts[0] == size:
                left = room - 2 * len(elements) - size
                if left < 3:
                    self._delayed = 0x1000 - left        # 0xFFF: the last byte, 0xFFE: the one before
                    self._starts.pop(0)
                    size += left
                    break
                elements.append(size)
                self._starts.pop(0)
            size += 1
        payload = bytes(self._bytes[:size])
        del self._bytes[:size]
        self._starts = [start - size for start in self._starts]
        count = len(elements)
        header = to_bits(count, 4) + to_bits(0, 4)
        directory = b"".join(bits_bytes(to_bits(index, 12) + to_bits(count, 4)) for index in reversed(elements))
        out = bits_bytes(header + crc_bits(header, 8, CRC8_TAPS)) + payload + directory
        assert len(out) == self.length
        return out


@dataclass
class DataApplication:
    """6.4.3.6: a data application in packet mode with data units, of the
    DAB domain, Journaline's by default (TS 101 756, table 16), its user
    application data the version and an extended header of 0 bytes
    (TS 102 979, 8.1.2)."""
    short_id: int = 0
    stream: int = 1
    packet_id: int = 0
    packet_length: int = 45
    user_type: int = 0x44A
    data: bytes = bytes([0, 0])


def crc16(data: bytes) -> bytes:
    """Annex D's CRC of x^16 + x^12 + x^5 + 1 over whole bytes."""
    return bits_bytes(crc_bits(bytes_bits(data), 16, [5, 12, 0]))


def msc_data_group(data: bytes, kind: int = 0, continuity: int = 0) -> bytes:
    """EN 300 401, 5.3.3: a data group of the type ``kind`` with a CRC,
    and neither extension, session header nor user access field, as
    Journaline lays it out (TS 102 979, 8.1.1)."""
    group = bytes([0x40 | kind, (continuity & 15) << 4]) + data
    return group + crc16(group)


def jml_object(object_id: int, kind: str, title: str, *, items: list[tuple[int, str]] = (),
               body: str | None = None, rows: list[list[str]] = (), static: bool = False, revision: int = 0,
               compress: bool = False, before: bytes = b"") -> bytes:
    """TS 102 979, 5: a JML object of the kind ``menu``, ``text``,
    ``title`` or ``list``, ``before`` put ahead of its title (escape
    sequences, such as a timeout's data section), its content deflated
    with a window of 4,096 bytes when ``compress``."""
    kinds = {"menu": 1, "text": 2, "title": 3, "list": 4}
    content = before + b"\x01" + title.encode()
    for target, text in items:
        content += b"\x02" + target.to_bytes(2, "big") + text.encode()
    if body is not None:        # a line break as the escape sequence 0x10
        content += b"\x03" + body.replace("\n", "\x10").encode()
    for row in rows:
        content += b"\x04" + b"\x05".join(column.encode() for column in row)
    content += b"\x00"
    description = kinds[kind] << 5 | int(static) << 4 | int(compress) << 3 | revision & 7
    if compress:
        deflater = zlib.compressobj(9, zlib.DEFLATED, -12)
        content = b"\x08" + deflater.compress(content) + deflater.flush()
    return object_id.to_bytes(2, "big") + bytes([description]) + content


def mot_time(when: float | str) -> bytes:
    """EN 301 234, 6.2.4.1: a time parameter, ``"now"`` (its validity flag
    0) or a Unix time in the long form, whole seconds."""
    if when == "now":
        return bytes(4)
    seconds = int(when)
    days, rest = divmod(seconds, 86_400)
    mjd = days + 40_587
    hours, rest = divmod(rest, 3_600)
    minutes, seconds = divmod(rest, 60)
    value = 1 << 31 | mjd << 14 | 1 << 11 | hours << 6 | minutes
    return value.to_bytes(4, "big") + bytes([seconds << 2, 0])


def mot_parameter(parameter: int, data: bytes) -> bytes:
    """EN 301 234, 6.2: a header extension's parameter, with the longest
    length indicator, PLI 11, as a field of any length may use."""
    if len(data) < 0x80:
        return bytes([0xC0 | parameter, len(data)]) + data
    return bytes([0xC0 | parameter, 0x80 | len(data) >> 8, len(data) & 0xFF]) + data


def mot_header(body_size: int, content_type: int, content_subtype: int, name: str, *,
               trigger: float | str | None = None, expire: float | None = None, extra: bytes = b"") -> bytes:
    """EN 301 234, 6.1 and 6.2: an MOT header, its ContentName in ISO
    Latin-1 (character set 0b0100, TS 101 756, table 19), and its
    TriggerTime and ExpireTime when given."""
    extension = mot_parameter(0x0C, bytes([0x40]) + name.encode("latin-1"))
    if trigger is not None:
        extension += mot_parameter(0x05, mot_time(trigger))
    if expire is not None:
        extension += mot_parameter(0x04, mot_time(expire))
    extension += extra
    size = 7 + len(extension)
    core = body_size << 28 | size << 15 | content_type << 9 | content_subtype
    return core.to_bytes(7, "big") + extension


def mot_group(kind: int, transport_id: int, number: int, last: bool, data: bytes, repetition: int = 0,
              continuity: int = 0) -> bytes:
    """EN 300 401, 5.3.3, and EN 301 234, 5.1: an MOT segment in a data
    group of the type ``kind`` with a CRC, a session header, its segment
    number and its TransportId, and the segmentation header."""
    payload = ((repetition & 7) << 13 | len(data)).to_bytes(2, "big") + data
    session = ((last << 15) | number).to_bytes(2, "big") + bytes([0x12]) + transport_id.to_bytes(2, "big")
    group = bytes([0x40 | 0x20 | 0x10 | kind, (continuity & 15) << 4]) + session + payload
    return group + crc16(group)


def mot_object(transport_id: int, header: bytes, body: bytes, segment_size: int = 1_000) -> list[bytes]:
    """An MOT object in MOT header mode (EN 301 234, 7.1): its header in
    one data group of type 3, then its body's segments in data groups of
    type 4."""
    groups = [mot_group(3, transport_id, 0, True, header)]
    pieces = [body[n:n + segment_size] for n in range(0, len(body), segment_size)] or [b""]
    groups += [mot_group(4, transport_id, index, index == len(pieces) - 1, piece, continuity=index)
               for index, piece in enumerate(pieces)]
    return groups


def png_image(width: int, height: int, seed: int = 0) -> bytes:
    """A made-up PNG image (ISO/IEC 15948): stripes of grey, 8 bits a
    pixel, as the test transmitter's slides."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return len(data).to_bytes(4, "big") + kind + data + zlib.crc32(kind + data).to_bytes(4, "big")
    rows = b"".join(b"\x00" + bytes((x * 7 + y * 3 + seed * 40) & 0xFF for x in range(width)) for y in range(height))
    header = width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes([8, 0, 0, 0, 0])
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


class PacketStream:
    """A data stream in packet mode (ES 201 980, 6.6): the data units
    queued, by packet id, cut into packets of ``length`` bytes of data,
    the last padded, frame after frame; empty packets of an unused packet
    id fill what remains."""

    def __init__(self, length: int, spare_id: int = 3):
        self.length = length
        self.spare_id = spare_id
        self._queue: list[tuple[int, bytes]] = []
        self._continuity = [0] * 4

    def send(self, packet_id: int, unit: bytes) -> None:
        """Queue a data unit's packets."""
        size = self.length
        pieces = [unit[n:n + size] for n in range(0, len(unit), size)] or [b""]
        for index, piece in enumerate(pieces):
            self._queue.append(self._packet(packet_id, index == 0, index == len(pieces) - 1, piece))

    def _packet(self, packet_id: int, first: bool, last: bool, data: bytes) -> tuple[int, bytes]:
        padded = len(data) < self.length
        field_ = bytes([len(data)]) + data + bytes(self.length - len(data) - 1) if padded else data
        return packet_id, bytes([first << 7 | last << 6 | packet_id << 4 | padded << 3]) + field_

    def frame(self, size: int) -> bytes:
        """The next ``size`` bytes of the stream, whole packets."""
        count = size // (self.length + 3)
        assert count * (self.length + 3) == size, "a packet stream's frame holds whole packets"
        out = b""
        for _ in range(count):
            if self._queue:
                packet_id, packet = self._queue.pop(0)
            else:
                packet_id, packet = self._packet(self.spare_id, True, True, b"")
            header = packet[0] | self._continuity[packet_id]
            self._continuity[packet_id] = (self._continuity[packet_id] + 1) % 8
            whole = bytes([header]) + packet[1:]
            out += whole + crc16(whole)
        return out

    @property
    def waiting(self) -> int:
        return len(self._queue)
