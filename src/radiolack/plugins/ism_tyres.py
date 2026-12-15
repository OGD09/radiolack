"""What the ISM sensors' tyre protocols share (docs/design/plugins.md, ISM
sensors, pull request 6): their family's name, and their reading of a
candidate's rows of chips: each row in either tone, as a file seldom says
which tone is a 1, its preamble sought, and the frame after it decoded,
the first that its decoder accepts in each row. The protocols themselves
are ported from rtl_433, each in a module of its own with its notice.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

from .pulses import Reading, Row, find_pattern

TYRES = "tyres"

# A frame's decoder: the chips and where the frame starts among them, after its preamble, and the row's start.
Decode = Callable[[np.ndarray, int, float], "Reading | None"]


def read_rows(rows: Sequence[Row], pattern: Sequence[int], after: int, decode: Decode) -> list[Reading]:
    """Each row's first frame that ``decode`` accepts, the row's chips
    taken in either tone, sought after each place of ``pattern`` that
    leaves ``after`` chips at least."""
    readings = []
    for row in rows:
        reading = None
        for chips in (row.bits, (1 - row.bits).astype(row.bits.dtype)):
            for start in find_pattern(chips, pattern):
                first = start + len(pattern)
                if first + after > len(chips):
                    break
                if (reading := decode(chips, first, row.start_s)) is not None:
                    break
            if reading is not None:
                readings.append(reading)
                break
    return readings
