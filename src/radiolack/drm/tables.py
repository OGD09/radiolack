"""The tables of ETSI ES 201 980 that the channel decoder reads.

The four robustness modes, A to D, at each spectrum occupancy that the
standard gives them, from 4.5 to 20 kHz (docs/design/later-milestones.md,
section 6, pull request 6c). Phases are in 1/1024 of a turn,
as the standard writes them. Dream (GPL-2.0-or-later) served as the
reference for the standard's conventions; the values are the standard's.
"""

from dataclasses import dataclass

FS = 48000
"""The sample rate at which the decoder reads the channel."""

FRAMES_PER_SUPERFRAME = 3
"""Transmission frames per superframe."""


@dataclass(frozen=True)
class Robustness:
    """One robustness mode's OFDM parameters and pilots at 48 kHz."""

    name: str
    tu: int
    """Useful part of a symbol, in samples."""
    tg: int
    """Guard interval, in samples."""
    symbols: int
    """Symbols per transmission frame."""
    unused: tuple[int, ...]
    """Carriers that carry nothing."""
    frequency_pilots: dict[int, int]
    """Carrier -> phase, in every symbol."""
    time_pilots: dict[int, int]
    """Carrier -> phase, in a frame's first symbol."""
    scattered_x: int
    scattered_y: int
    scattered_k0: int
    scattered_w: tuple[tuple[int, ...], ...]
    scattered_z: tuple[tuple[int, ...], ...]
    scattered_q: int
    occupancies: dict[int, tuple[int, int]]
    """Spectrum occupancy -> (lowest carrier, highest carrier): 0 to 5 in
    modes A and B, 3 and 5 alone in modes C and D."""
    boosted: dict[int, tuple[int, ...]]
    """Spectrum occupancy -> carriers whose scattered pilots are boosted."""
    fac_cells: tuple[tuple[int, int], ...]
    """The FAC's cells, (symbol, carrier), in the order of their bits."""

    @property
    def ts(self) -> int:
        """A symbol's length with its guard interval, in samples."""
        return self.tu + self.tg


MODE_B = Robustness(
    name="B",
    tu=1024,
    tg=256,
    symbols=15,
    unused=(0,),
    frequency_pilots={16: 331, 48: 651, 64: 555},
    time_pilots={14: 304, 16: 331, 18: 108, 20: 620, 24: 192, 26: 704, 32: 44, 36: 432,
                 42: 588, 44: 844, 48: 651, 49: 651, 50: 651, 54: 460, 56: 460, 62: 944,
                 64: 555, 66: 940, 68: 428},
    scattered_x=2,
    scattered_y=3,
    scattered_k0=1,
    scattered_w=((512, 0, 512, 0, 512), (0, 512, 0, 512, 0), (512, 0, 512, 0, 512)),
    scattered_z=((0, 57, 164, 64, 12), (168, 255, 161, 106, 118), (25, 232, 132, 233, 38)),
    scattered_q=12,
    occupancies={0: (1, 91), 1: (1, 103), 2: (-91, 91), 3: (-103, 103), 4: (-87, 279), 5: (-99, 311)},
    boosted={0: (1, 3, 89, 91), 1: (1, 3, 101, 103), 2: (-91, -89, 89, 91), 3: (-103, -101, 101, 103),
             4: (-87, -85, 277, 279), 5: (-99, -97, 309, 311)},
    fac_cells=(
        (2, 13), (2, 25), (2, 43), (2, 55), (2, 67),
        (3, 15), (3, 27), (3, 45), (3, 57), (3, 69),
        (4, 17), (4, 29), (4, 47), (4, 59), (4, 71),
        (5, 19), (5, 31), (5, 49), (5, 61), (5, 73),
        (6, 9), (6, 21), (6, 33), (6, 51), (6, 63), (6, 75),
        (7, 11), (7, 23), (7, 35), (7, 53), (7, 65), (7, 77),
        (8, 13), (8, 25), (8, 37), (8, 55), (8, 67), (8, 79),
        (9, 15), (9, 27), (9, 39), (9, 57), (9, 69), (9, 81),
        (10, 17), (10, 29), (10, 41), (10, 59), (10, 71), (10, 83),
        (11, 19), (11, 31), (11, 43), (11, 61), (11, 73),
        (12, 21), (12, 33), (12, 45), (12, 63), (12, 75),
        (13, 23), (13, 35), (13, 47), (13, 65), (13, 77)),
)

MODE_A = Robustness(
    name="A",
    tu=1152,
    tg=128,
    symbols=15,
    unused=(-1, 0, 1),
    frequency_pilots={18: 205, 54: 836, 72: 215},
    time_pilots={17: 973, 18: 205, 19: 717, 21: 264, 28: 357, 29: 357, 32: 952, 33: 440,
                 39: 856, 40: 88, 41: 88, 53: 68, 54: 836, 55: 836, 56: 836, 60: 1008,
                 61: 1008, 63: 752, 71: 215, 72: 215, 73: 727},
    scattered_x=4,
    scattered_y=5,
    scattered_k0=2,
    scattered_w=((228, 341, 455), (455, 569, 683), (683, 796, 910), (910, 0, 114), (114, 228, 341)),
    scattered_z=((0, 81, 248), (18, 106, 106), (122, 116, 31), (129, 129, 39), (33, 32, 111)),
    scattered_q=36,
    occupancies={0: (2, 102), 1: (2, 114), 2: (-102, 102), 3: (-114, 114), 4: (-98, 314), 5: (-110, 350)},
    boosted={0: (2, 6, 98, 102), 1: (2, 6, 110, 114), 2: (-102, -98, 98, 102), 3: (-114, -110, 110, 114),
             4: (-98, -94, 310, 314), 5: (-110, -106, 346, 350)},
    fac_cells=(
        (2, 26), (2, 46), (2, 66), (2, 86),
        (3, 10), (3, 30), (3, 50), (3, 70), (3, 90),
        (4, 14), (4, 22), (4, 34), (4, 62), (4, 74), (4, 94),
        (5, 26), (5, 38), (5, 58), (5, 66), (5, 78),
        (6, 22), (6, 30), (6, 42), (6, 62), (6, 70), (6, 82),
        (7, 26), (7, 34), (7, 46), (7, 66), (7, 74), (7, 86),
        (8, 10), (8, 30), (8, 38), (8, 50), (8, 58), (8, 70), (8, 78), (8, 90),
        (9, 14), (9, 22), (9, 34), (9, 42), (9, 62), (9, 74), (9, 82), (9, 94),
        (10, 26), (10, 38), (10, 46), (10, 66), (10, 86),
        (11, 10), (11, 30), (11, 50), (11, 70), (11, 90),
        (12, 14), (12, 34), (12, 74), (12, 94),
        (13, 38), (13, 58), (13, 78)),
)

MODE_C = Robustness(
    name="C",
    tu=704,
    tg=256,
    symbols=20,
    unused=(0,),
    frequency_pilots={11: 214, 33: 392, 44: 242},
    time_pilots={8: 722, 10: 466, 11: 214, 12: 214, 14: 479, 16: 516, 18: 260, 22: 577,
                 24: 662, 28: 3, 30: 771, 32: 392, 33: 392, 36: 37, 38: 37, 42: 474,
                 44: 242, 45: 242, 46: 754},
    scattered_x=2,
    scattered_y=2,
    scattered_k0=1,
    scattered_w=((465, 372, 279, 186, 93, 0, 931, 838, 745, 652),
                 (931, 838, 745, 652, 559, 465, 372, 279, 186, 93)),
    scattered_z=((0, 76, 29, 76, 9, 190, 161, 248, 33, 108),
                 (179, 178, 83, 253, 127, 105, 101, 198, 250, 145)),
    scattered_q=12,
    occupancies={3: (-69, 69), 5: (-67, 213)},
    boosted={3: (-69, -67, 67, 69), 5: (-67, -65, 211, 213)},
    fac_cells=(
        (3, 9), (3, 21), (3, 45), (3, 57),
        (4, 23), (4, 35), (4, 47),
        (5, 13), (5, 25), (5, 37), (5, 49),
        (6, 15), (6, 27), (6, 39), (6, 51),
        (7, 5), (7, 17), (7, 29), (7, 41), (7, 53),
        (8, 7), (8, 19), (8, 31), (8, 43), (8, 55),
        (9, 9), (9, 21), (9, 45), (9, 57),
        (10, 23), (10, 35), (10, 47),
        (11, 13), (11, 25), (11, 37), (11, 49),
        (12, 15), (12, 27), (12, 39), (12, 51),
        (13, 5), (13, 17), (13, 29), (13, 41), (13, 53),
        (14, 7), (14, 19), (14, 31), (14, 43), (14, 55),
        (15, 9), (15, 21), (15, 45), (15, 57),
        (16, 23), (16, 35), (16, 47),
        (17, 13), (17, 25), (17, 37), (17, 49),
        (18, 15), (18, 27), (18, 39), (18, 51)),
)

MODE_D = Robustness(
    name="D",
    tu=448,
    tg=352,
    symbols=24,
    unused=(0,),
    frequency_pilots={7: 788, 21: 1014, 28: 332},
    time_pilots={5: 636, 6: 124, 7: 788, 8: 788, 9: 200, 11: 688, 12: 152, 14: 920,
                 15: 920, 17: 644, 18: 388, 20: 652, 21: 1014, 23: 176, 24: 176, 26: 752,
                 27: 496, 28: 332, 29: 432, 30: 964, 32: 452},
    scattered_x=1,
    scattered_y=3,
    scattered_k0=1,
    scattered_w=((366, 439, 512, 585, 658, 731, 805, 878),
                 (731, 805, 878, 951, 0, 73, 146, 219),
                 (73, 146, 219, 293, 366, 439, 512, 585)),
    scattered_z=((0, 240, 17, 60, 220, 38, 151, 101),
                 (110, 7, 78, 82, 175, 150, 106, 25),
                 (165, 7, 252, 124, 253, 177, 197, 142)),
    scattered_q=14,
    occupancies={3: (-44, 44), 5: (-43, 135)},
    boosted={3: (-44, -43, 43, 44), 5: (-43, -42, 134, 135)},
    fac_cells=(
        (3, 9), (3, 18), (3, 27),
        (4, 10), (4, 19),
        (5, 11), (5, 20), (5, 29),
        (6, 12), (6, 30),
        (7, 13), (7, 22), (7, 31),
        (8, 5), (8, 14), (8, 23), (8, 32),
        (9, 6), (9, 15), (9, 24), (9, 33),
        (10, 16), (10, 25), (10, 34),
        (11, 8), (11, 17), (11, 26), (11, 35),
        (12, 9), (12, 18), (12, 27), (12, 36),
        (13, 10), (13, 19), (13, 37),
        (14, 11), (14, 20), (14, 29),
        (15, 12), (15, 30),
        (16, 13), (16, 22), (16, 31),
        (17, 5), (17, 14), (17, 23), (17, 32),
        (18, 6), (18, 15), (18, 24), (18, 33),
        (19, 16), (19, 25), (19, 34),
        (20, 8), (20, 17), (20, 26), (20, 35),
        (21, 9), (21, 18), (21, 27), (21, 36),
        (22, 10), (22, 19), (22, 37)),
)

MODES = {"A": MODE_A, "B": MODE_B, "C": MODE_C, "D": MODE_D}
"""The robustness modes, by name: DRM30's four, which the decoder reads."""

# The convolutional code: a mother code of rate 1/4 and constraint length 7,
# its four outputs' generators in the standard's octal form, the current bit
# being the highest of the seven.
GENERATORS = (0o133, 0o171, 0o145, 0o133)
CONSTRAINT = 7
TAIL_BITS = CONSTRAINT - 1

# Puncturing patterns (ES 201 980, table 67), in table 67's order, each a
# sequence of the mother code's outputs that a step sends.
CODE_RATES: tuple[tuple[tuple[int, ...], ...], ...] = (
    ((0, 1, 2, 3),),                                             # 0: 1/4
    ((0, 1, 2, 3), (0, 1, 2), (0, 1, 2)),                        # 1: 3/10
    ((0, 1, 2),),                                                # 2: 1/3
    ((0, 1, 2), (0, 1, 2), (0, 1, 2), (0, 1)),                   # 3: 4/11
    ((0, 1),),                                                   # 4: 1/2
    ((0, 1), (0, 2), (0, 1), (0,)),                              # 5: 4/7
    ((0, 1), (0,), (0, 1)),                                      # 6: 3/5
    ((0, 1), (0,)),                                              # 7: 2/3
    ((0, 1), (0,), (0,), (0, 1), (0,), (0,), (0, 1), (0,)),      # 8: 8/11
    ((0, 1), (0,), (0,)),                                        # 9: 3/4
    ((0, 1), (0,), (0,), (0,)),                                  # 10: 4/5
    ((0, 1), (0,), (0,), (0,), (0,), (0,), (0,)),                # 11: 7/8
    ((0, 1), (0,), (0,), (0,), (0,), (0,), (0,), (0,)),          # 12: 8/9
)

# The tail's puncturing (table 68), by r = (2 N - 12) - RY floor((2 N - 12) / RY):
# the six tail steps' outputs.
_P3, _P2, _P4 = (0, 1), (0, 1, 2), (0, 1, 2, 3)
TAIL_PATTERNS: tuple[tuple[tuple[int, ...], ...], ...] = (
    (_P3, _P3, _P3, _P3, _P3, _P3),
    (_P2, _P3, _P3, _P3, _P3, _P3),
    (_P2, _P3, _P3, _P2, _P3, _P3),
    (_P2, _P2, _P3, _P2, _P3, _P3),
    (_P2, _P2, _P3, _P2, _P2, _P3),
    (_P2, _P2, _P2, _P2, _P2, _P3),
    (_P2, _P2, _P2, _P2, _P2, _P2),
    (_P4, _P2, _P2, _P2, _P2, _P2),
    (_P4, _P2, _P2, _P4, _P2, _P2),
    (_P4, _P4, _P2, _P4, _P2, _P2),
    (_P4, _P4, _P2, _P4, _P2, _P4),
    (_P4, _P4, _P4, _P4, _P2, _P4),
)

# Code rates by protection level (tables 69 to 71): each level's code
# rate, then RY_lcm.
MSC_16QAM_RATES = ((2, 7, 3), (4, 9, 4))
MSC_64QAM_RATES = ((0, 4, 9, 4), (2, 7, 10, 15), (4, 9, 11, 8), (7, 10, 12, 45))
SDC_16QAM_RATES = (2, 7)
SDC_4QAM_RATE = 4
FAC_RATE = 6

# Bit interleavers by level: their t0, or None for none.
INTERLEAVERS = {
    4: (21,),
    16: (13, 21),
    64: (None, 13, 21),
}

OCCUPANCY_BANDS_HZ = {0: (0.0, 4_500.0), 1: (0.0, 5_000.0), 2: (-4_500.0, 4_500.0), 3: (-5_000.0, 5_000.0),
                     4: (-4_500.0, 13_500.0), 5: (-5_000.0, 15_000.0)}
"""Each spectrum occupancy's channel, from the DRM frequency that the
schedules give: 4.5 and 5 kHz above it, 9 and 10 kHz around it, 18 and
20 kHz from 4.5 or 5 kHz below it."""

CELL_INTERLEAVER_T0 = 5
LONG_INTERLEAVING_FRAMES = 5
"""D, the cell interleaver's depth in multiplex frames when it is long."""

# The QAM points along each axis (section 7.4), indexed by the levels' bits,
# 2 y0 + y1 and 4 y0 + 2 y1 + y2: the level 0 bit separates neighbours.
QAM_AXES = {
    4: (1 / 2 ** 0.5, -1 / 2 ** 0.5),
    16: tuple(v / 10 ** 0.5 for v in (3, -1, 1, -3)),
    64: tuple(v / 42 ** 0.5 for v in (7, -1, 3, -5, 5, -3, 1, -7)),
}

# The FAC's number of services (6.3.4): code -> (audio services, data services).
SERVICES = {
    0: (4, 0), 1: (0, 1), 2: (0, 2), 3: (0, 3), 4: (1, 0), 5: (1, 1), 6: (1, 2),
    7: (1, 3), 8: (2, 0), 9: (2, 1), 10: (2, 2), 12: (3, 0), 13: (3, 1), 15: (0, 4),
}
