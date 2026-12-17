"""SSTV's images made from known content, as a station sends them, for the
tests and tools/measure_plugins.py (docs/design/plugins.md, SSTV's tests):
pictures of its own drawing, fictitious call signs under the Q prefix,
which the ITU gives no country, never a recording.

Written apart from the plugin's decoder (radiolack/plugins/sstv.py) and
from its encoder, from the modes' published timing (Martin Bruchanov's
"Image Communication on Short Waves", chapters 3 to 5, read on
2026-12-10 and again, in their version of 2025-11-13, on 2026-12-11; JL
Barber's "Proposal for SSTV Mode Specifications", Dayton, 2000, read on
2026-12-11), so that the tests compare two readings of it: ``MODES`` lays
out each mode's lines as tones, where the decoder keeps where its scans
lie; ``ycbcr`` writes ITU-R BT.601's formulas from its weights, where the
decoder inverts them by their published coefficients.

- ``vis``: the VIS header, 300 ms of 1900 Hz, a break of 10 ms at 1200 Hz,
  300 ms of 1900 Hz, a start bit of 30 ms at 1200 Hz, the code's seven
  bits least significant first, 1100 Hz for a one and 1300 Hz for a zero,
  30 ms each, an even parity bit and a stop bit of 30 ms at 1200 Hz.
  MMSSTV's codes have two bytes, 0x23 first, each of seven bits and an
  odd parity bit, sixteen bits between the start and stop bits (the
  handbook's figure 4.10).
- Martin 1 to 4: a sync of 4.862 ms at 1200 Hz and a porch of 0.572 ms at
  1500 Hz, then green, blue and red, each followed by 0.572 ms at 1500 Hz.
  The handbook's chapter 4 gives 160 columns to Martin 2 and 4, its
  chapter 5 and the programs on the air 320, which this module sends.
- Scottie 1 to 4 and DX: a sync of 9 ms at 1200 Hz once after the VIS,
  then each line 1.5 ms at 1500 Hz, green, 1.5 ms at 1500 Hz, blue, the
  sync of 9 ms at 1200 Hz, 1.5 ms at 1500 Hz and red; 320 columns, as
  for Martin 2.
- Robot 36: a sync of 9 ms at 1200 Hz, 3 ms at 1500 Hz, the luminance in
  88 ms, a separator of 4.5 ms, 1500 Hz before R-Y on the even lines and
  2300 Hz before B-Y on the odd ones, a porch of 1.5 ms and the
  chrominance in 44 ms, each the mean of the line pair's. Robot 72: the
  sync, 3 ms at 1500 Hz, the luminance in 138 ms, 4.5 ms at 1500 Hz, a
  porch of 1.5 ms, R-Y in 69 ms, 4.5 ms at 2300 Hz, a porch of 1.5 ms and
  B-Y in 69 ms. The porches' tone, which sources give as 1900 or 1500 Hz,
  is 1900 Hz here; no decoder reads it.
- PD 50 to 290: a sync of 20 ms at 1200 Hz, 2.08 ms at 1500 Hz, then the
  even row's luminance, R-Y and B-Y, the means of the pair's, and the odd
  row's luminance, each the width times the mode's pixel time.
- MMSSTV's MP: a sync of 9 ms at 1200 Hz, 1 ms at 1500 Hz, then as PD;
  MP73's scans, which the handbook's table 4.10 leaves out, from its line
  rate in chapter 5. MR and ML: the sync, 1 ms at 1500 Hz, the luminance,
  R-Y and B-Y in half its time, each followed by 0.1 ms holding its last
  tone.
- Wraase SC-2 180: the Dayton paper's sync of 5.5225 ms at 1200 Hz and
  porch of 0.5 ms at 1500 Hz, then red, green and blue of 235 ms each.
  SC-2 30, 60 and 120: the same sync and porch, the handbook's scans
  (58, 117 and 58 ms; 117, 235 and 117 ms) and line rate, the rest of
  the line at 1500 Hz, deduced; 320 columns, as for SC-2 180.
- Pasokon P3, P5 and P7: in units of 1/4800, 1/3200 and 1/2400 s, a sync
  of 25 at 1200 Hz, 5 at 1500 Hz, then red, green and blue of 640 units,
  each followed by 5 at 1500 Hz.
- Robot 12, deduced from the handbook's table 4.3 as it reads: a sync of
  7 ms, the luminance in 60 ms, a separator of 3 ms (as Robot 36's tones)
  and the chrominance in 30 ms. Robot 24, deduced: Robot 72's line in 200
  ms, its scans 88, 44 and 44 ms, one line for each row pair, their mean.
- Robot's black and white: the luminance in full scale, after a sync of
  10 ms (8), 7 ms (12) or 9 ms and 3 ms at 1500 Hz (24 and 36, deduced),
  in 56, 93, 88 (deduced) and 138 ms, the line's rest at 1500 Hz (8,
  deduced); the green colour's VIS code.
- ``fsk_id``: the call sign after an image, as MMSSTV's author describes
  it in its fskid.txt, the format being no standard.

A value from 0 to 255 is sent at 1500 + 800 * value / 255 Hz; Martin's and
Scottie's, Wraase's and Pasokon's are the picture's RGB, Robot's, PD's and
MMSSTV's its Y, Cb and Cr. ``expected`` is what a receiver should show.

``Transmission`` is an image sent, at a level, with the transmitter's clock
off by ``clock_error`` (its times longer by that share and its tones lower
by it) and, as SSB's audio, its tones ``tuning_hz`` off; its tones are
continuous in phase, each held until the next. ``Scene`` lays
transmissions over white noise as complex samples at a rate: as SSB, the
upper sideband's I/Q of the audio, at a S/N measured in 3 kHz, or as FM
of 3 kHz' peak deviation at a C/N measured in 12.5 kHz, as APRS's
modulator measures it (tests/afsk_modulator.py). ``audio`` gives an image's
audio alone at 12 kHz, with white noise at a S/N in 3 kHz, for the
decoder's blocks. ``picture`` draws a test picture with a call sign.

It imports only NumPy, so that the measure can load it from its file
without the tests' package.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

BLACK_HZ = 1500.0
WHITE_HZ = 2300.0
SYNC_HZ = 1200.0
LEADER_HZ = 1900.0
ONE_HZ = 1100.0
ZERO_HZ = 1300.0
SSB_BANDWIDTH_HZ = 3_000.0      # where SSB's S/N is measured
FM_BANDWIDTH_HZ = 12_500.0      # where FM's C/N is measured
DEVIATION_HZ = 3_000.0          # FM's peak deviation
NOISE_DENSITY = 1e-9            # FM: the noise's power per hertz, in full scale's units
AUDIO_NOISE = 0.01              # SSB's audio: the noise's RMS
GAP_S = (2.0, 4.0)              # the quiet between two images, drawn within
AUDIO_RATE_HZ = 12_000.0
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


@dataclass(frozen=True)
class Mode:
    """A mode as the modulator sends it: its name, VIS code, the picture's
    size, its family, kind and timing in milliseconds: its colour scans'
    duration and, by kind, the rest (``timing``: Wraase SC-2's red, green
    and blue scans and line, Pasokon's pixel clock, the black-and-white
    modes' sync, porch, scan and line)."""

    name: str
    vis: int
    width: int
    height: int
    family: str
    kind: str           # martin, scottie, robot12, robot24, robot36, robot72, pd, sc2, pasokon, mp, mr, bw
    scan_ms: float      # a colour scan (Martin, Scottie, PD, MP) or the luminance (Robot, MR)
    timing: tuple[float, ...] = ()


def _sc2(name: str, vis: int, height: int, red: float, green: float, blue: float, lpm: float | None = None) -> Mode:
    line = 60_000 / lpm if lpm else 5.5225 + 0.5 + red + green + blue
    return Mode(name, vis, 320, height, "Wraase SC-2", "sc2", green, (red, green, blue, line))


MODES = {mode.name: mode for mode in (
    Mode("Martin 1", 44, 320, 256, "Martin and Scottie", "martin", 146.432),
    Mode("Martin 2", 40, 320, 256, "Martin and Scottie", "martin", 73.216),
    Mode("Martin 3", 36, 320, 128, "Martin and Scottie", "martin", 146.432),
    Mode("Martin 4", 32, 320, 128, "Martin and Scottie", "martin", 73.216),
    Mode("Scottie 1", 60, 320, 256, "Martin and Scottie", "scottie", 138.240),
    Mode("Scottie 2", 56, 320, 256, "Martin and Scottie", "scottie", 88.064),
    Mode("Scottie 3", 52, 320, 128, "Martin and Scottie", "scottie", 138.240),
    Mode("Scottie 4", 48, 320, 128, "Martin and Scottie", "scottie", 88.064),
    Mode("Scottie DX", 76, 320, 256, "Martin and Scottie", "scottie", 345.600),
    Mode("Robot 36", 8, 320, 240, "Robot", "robot36", 88.0),
    Mode("Robot 72", 12, 320, 240, "Robot", "robot72", 138.0),
    Mode("PD 50", 93, 320, 256, "PD", "pd", 320 * 0.286),
    Mode("PD 90", 99, 320, 256, "PD", "pd", 320 * 0.532),
    Mode("PD 120", 95, 640, 496, "PD", "pd", 640 * 0.190),
    Mode("PD 160", 98, 512, 400, "PD", "pd", 512 * 0.382),
    Mode("PD 180", 96, 640, 496, "PD", "pd", 640 * 0.286),
    Mode("PD 240", 97, 640, 496, "PD", "pd", 640 * 0.382),
    Mode("PD 290", 94, 800, 616, "PD", "pd", 800 * 0.286),
    Mode("Robot 12", 0, 160, 120, "Robot", "robot12", 60.0),
    Mode("Robot 24", 4, 320, 240, "Robot", "robot24", 88.0),
    _sc2("Wraase SC-2 180", 55, 256, 235.0, 235.0, 235.0),
    _sc2("Wraase SC-2 120", 63, 256, 117.0, 235.0, 117.0, 126.175),
    _sc2("Wraase SC-2 60", 59, 256, 58.0, 117.0, 58.0, 249.6),
    _sc2("Wraase SC-2 30", 51, 128, 58.0, 117.0, 58.0, 249.6),
    Mode("Pasokon P3", 113, 640, 496, "Pasokon", "pasokon", 640 / 4.8, (1 / 4.8,)),
    Mode("Pasokon P5", 114, 640, 496, "Pasokon", "pasokon", 640 / 3.2, (1 / 3.2,)),
    Mode("Pasokon P7", 115, 640, 496, "Pasokon", "pasokon", 640 / 2.4, (1 / 2.4,)),
    Mode("MP73", 0x2523, 320, 256, "MMSSTV", "mp", 140.0),
    Mode("MP115", 0x2923, 320, 256, "MMSSTV", "mp", 223.0),
    Mode("MP140", 0x2A23, 320, 256, "MMSSTV", "mp", 270.0),
    Mode("MP175", 0x2C23, 320, 256, "MMSSTV", "mp", 340.0),
    Mode("MR73", 0x4523, 320, 256, "MMSSTV", "mr", 138.0),
    Mode("MR90", 0x4623, 320, 256, "MMSSTV", "mr", 171.0),
    Mode("MR115", 0x4923, 320, 256, "MMSSTV", "mr", 220.0),
    Mode("MR140", 0x4A23, 320, 256, "MMSSTV", "mr", 269.0),
    Mode("MR175", 0x4C23, 320, 256, "MMSSTV", "mr", 337.0),
    Mode("ML180", 0x8523, 640, 496, "MMSSTV", "mr", 176.5),
    Mode("ML240", 0x8623, 640, 496, "MMSSTV", "mr", 236.5),
    Mode("ML280", 0x8923, 640, 496, "MMSSTV", "mr", 277.5),
    Mode("ML320", 0x8A23, 640, 496, "MMSSTV", "mr", 317.5),
    Mode("Robot B&W 8", 2, 160, 120, "Robot B&W", "bw", 56.0, (10.0, 0.0, 56.0, 60_000 / 900)),
    Mode("Robot B&W 12", 6, 160, 120, "Robot B&W", "bw", 93.0, (7.0, 0.0, 93.0, 100.0)),
    Mode("Robot B&W 24", 10, 320, 240, "Robot B&W", "bw", 88.0, (9.0, 3.0, 88.0, 100.0)),
    Mode("Robot B&W 36", 14, 320, 240, "Robot B&W", "bw", 138.0, (9.0, 3.0, 138.0, 150.0)),
)}
FAMILIES = ("Martin and Scottie", "Robot", "PD", "Wraase SC-2", "Pasokon", "MMSSTV", "Robot B&W")
# The black-and-white modes' other codes, one per colour: the green one is sent.
BLACK_AND_WHITE_CODES = {"Robot B&W 8": (1, 2, 3), "Robot B&W 12": (5, 6, 7), "Robot B&W 24": (9, 10, 11),
                         "Robot B&W 36": (13, 14, 15)}
FSK_ONE_HZ, FSK_ZERO_HZ = 1900.0, 2100.0


def tone(value: np.ndarray | float) -> np.ndarray:
    """The frequency of values from 0 to 255."""
    return BLACK_HZ + (WHITE_HZ - BLACK_HZ) * np.asarray(value, np.float64) / 255.0


def ycbcr(rgb: np.ndarray) -> np.ndarray:
    """ITU-R BT.601's Y, Cb and Cr of RGB values from 0 to 255, from its
    weights: Y from 16 to 235, Cb and Cr from 16 to 240 around 128."""
    e = np.asarray(rgb, np.float64) / 255.0
    ey = 0.299 * e[..., 0] + 0.587 * e[..., 1] + 0.114 * e[..., 2]
    y = 16 + 219 * ey
    cb = 128 + 224 * (e[..., 2] - ey) / (2 * (1 - 0.114))
    cr = 128 + 224 * (e[..., 0] - ey) / (2 * (1 - 0.299))
    return np.stack((y, cb, cr), axis=-1)


def vis(code: int) -> list[tuple[float, float]]:
    """The VIS header of ``code``: (duration in ms, frequency) each. A code
    above 255 is MMSSTV's, its two bytes sent least significant first,
    each holding its own odd parity, without a parity bit after them."""
    if code > 0xFF:
        bits = [(code >> shift) & 1 for shift in range(16)]
    else:
        bits = [(code >> shift) & 1 for shift in range(7)]
        bits.append(sum(bits) % 2)          # even parity
    return ([(300.0, LEADER_HZ), (10.0, SYNC_HZ), (300.0, LEADER_HZ), (30.0, SYNC_HZ)]
            + [(30.0, ONE_HZ if bit else ZERO_HZ) for bit in bits] + [(30.0, SYNC_HZ)])


def fsk_id(call_sign: str, msb_first: bool = False, lead: bool = True) -> list[tuple[float, float]]:
    """MMSSTV's FSK ID of ``call_sign``, as its author's fskid.txt describes
    it: 300 ms at 1500 Hz unless ``lead`` is False, 100 ms at 2100 Hz, a
    start bit of 22 ms at 1900 Hz, then symbols of six bits, 22 ms each,
    1900 Hz for a one and 2100 Hz for a zero, B0 first as MMSSTV sends
    them (or B5 first, as fskid.txt lists them, ``msb_first``): 0x2A, each character's ASCII code less 0x20, 0x01 and
    the characters' exclusive or."""
    characters = [ord(each) - 0x20 for each in call_sign.upper()]
    if any(not 0 <= each < 0x40 for each in characters):
        raise ValueError(f"an FSK ID carries ASCII from 0x20 to 0x5F, not {call_sign!r}")
    checksum = 0
    for each in characters:
        checksum ^= each
    tones = ([(300.0, BLACK_HZ)] if lead else []) + [(100.0, FSK_ZERO_HZ), (22.0, FSK_ONE_HZ)]
    for symbol in [0x2A, *characters, 0x01, checksum]:
        order = range(5, -1, -1) if msb_first else range(6)
        tones += [(22.0, FSK_ONE_HZ if (symbol >> bit) & 1 else FSK_ZERO_HZ) for bit in order]
    return tones


class _Layout:
    """Tones laid one after another: durations in ms and frequencies,
    a scan's pixels each its share of the scan's time."""

    def __init__(self) -> None:
        self.durations: list[np.ndarray] = []
        self.frequencies: list[np.ndarray] = []
        self.total_ms = 0.0

    def hold(self, ms: float, hz: float) -> None:
        self.durations.append(np.array([ms]))
        self.frequencies.append(np.array([hz]))
        self.total_ms += ms

    def scan(self, ms: float, values: np.ndarray) -> None:
        self.durations.append(np.full(len(values), ms / len(values)))
        self.frequencies.append(tone(values))
        self.total_ms += ms

    def hold_last(self, ms: float) -> None:
        """The latest tone held ``ms`` longer, as MMSSTV's gaps are."""
        self.hold(ms, float(self.frequencies[-1][-1]))

    def fill(self, line_ms: float, since: float) -> None:
        """Black until the line's end, ``since`` the line's start in the
        durations laid."""
        left = line_ms - (self.total_ms - since)
        if left > 1e-9:
            self.hold(left, BLACK_HZ)

    def arrays(self) -> tuple[np.ndarray, np.ndarray]:
        return np.concatenate(self.durations), np.concatenate(self.frequencies)


def lines_of(mode: Mode) -> int:
    """The lines a mode sends: the picture's rows, or their pairs in PD,
    MP and Robot 24."""
    return mode.height // 2 if mode.kind in ("pd", "mp", "robot24") else mode.height


def grey(rgb: np.ndarray) -> np.ndarray:
    """The black-and-white modes' luminance, from 0 to 255 in full scale."""
    return np.asarray(rgb, np.float64) @ np.array([0.299, 0.587, 0.114])


def expected(mode: Mode, image: np.ndarray) -> np.ndarray:
    """What a receiver should show of ``image`` sent in ``mode``: the
    picture, in grey for the black-and-white modes, each row pair's mean
    in Robot 24, which sends one line for two rows."""
    picture = np.asarray(image, np.float64)
    if mode.kind == "bw":
        picture = np.repeat(grey(picture)[..., np.newaxis], 3, axis=-1)
    elif mode.kind == "robot24":
        picture = np.repeat(picture.reshape(mode.height // 2, 2, mode.width, 3).mean(axis=1), 2, axis=0)
    return np.clip(np.round(picture), 0, 255).astype(np.uint8)


def layout(mode: Mode, image: np.ndarray, with_vis: bool = True, first: int = 0,
           count: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    """The tones of ``image`` (its rows, its columns, RGB from 0 to 255,
    the mode's size) sent in ``mode``: lines ``first`` to ``first +
    count``, after the VIS header ``with_vis``; durations in ms and
    frequencies in Hz."""
    if image.shape != (mode.height, mode.width, 3):
        raise ValueError(f"{mode.name} sends {mode.width}x{mode.height}, not {image.shape}")
    total = lines_of(mode)
    last = total if count is None else min(total, first + count)
    out = _Layout()
    if with_vis:
        for ms, hz in vis(mode.vis):
            out.hold(ms, hz)
    if mode.kind == "scottie" and first == 0:
        out.hold(9.0, SYNC_HZ)                  # the starting sync, once
    picture = np.asarray(image, np.float64)
    colours = ycbcr(picture) if mode.kind in ("robot12", "robot24", "robot36", "robot72", "pd", "mp", "mr") else None
    for line in range(first, last):
        start = out.total_ms
        if mode.kind == "martin":
            red, green, blue = picture[line, :, 0], picture[line, :, 1], picture[line, :, 2]
            out.hold(4.862, SYNC_HZ)
            out.hold(0.572, BLACK_HZ)
            for values in (green, blue, red):
                out.scan(mode.scan_ms, values)
                out.hold(0.572, BLACK_HZ)
        elif mode.kind == "scottie":
            red, green, blue = picture[line, :, 0], picture[line, :, 1], picture[line, :, 2]
            out.hold(1.5, BLACK_HZ)
            out.scan(mode.scan_ms, green)
            out.hold(1.5, BLACK_HZ)
            out.scan(mode.scan_ms, blue)
            out.hold(9.0, SYNC_HZ)
            out.hold(1.5, BLACK_HZ)
            out.scan(mode.scan_ms, red)
        elif mode.kind == "robot36":
            assert colours is not None
            pair = line - line % 2
            mean = colours[pair:pair + 2].mean(axis=0)
            out.hold(9.0, SYNC_HZ)
            out.hold(3.0, BLACK_HZ)
            out.scan(88.0, colours[line, :, 0])
            if line % 2 == 0:
                out.hold(4.5, BLACK_HZ)
                out.hold(1.5, LEADER_HZ)
                out.scan(44.0, mean[:, 2])     # R-Y
            else:
                out.hold(4.5, WHITE_HZ)
                out.hold(1.5, LEADER_HZ)
                out.scan(44.0, mean[:, 1])     # B-Y
        elif mode.kind == "robot72":
            assert colours is not None
            out.hold(9.0, SYNC_HZ)
            out.hold(3.0, BLACK_HZ)
            out.scan(138.0, colours[line, :, 0])
            out.hold(4.5, BLACK_HZ)
            out.hold(1.5, LEADER_HZ)
            out.scan(69.0, colours[line, :, 2])
            out.hold(4.5, WHITE_HZ)
            out.hold(1.5, LEADER_HZ)
            out.scan(69.0, colours[line, :, 1])
        elif mode.kind in ("pd", "mp"):
            assert colours is not None
            mean = colours[2 * line:2 * line + 2].mean(axis=0)
            if mode.kind == "pd":
                out.hold(20.0, SYNC_HZ)
                out.hold(2.08, BLACK_HZ)
            else:
                out.hold(9.0, SYNC_HZ)
                out.hold(1.0, BLACK_HZ)
            out.scan(mode.scan_ms, colours[2 * line, :, 0])
            out.scan(mode.scan_ms, mean[:, 2])
            out.scan(mode.scan_ms, mean[:, 1])
            out.scan(mode.scan_ms, colours[2 * line + 1, :, 0])
        elif mode.kind == "robot12":
            assert colours is not None
            pair = line - line % 2
            mean = colours[pair:pair + 2].mean(axis=0)
            out.hold(7.0, SYNC_HZ)
            out.scan(60.0, colours[line, :, 0])
            out.hold(3.0, BLACK_HZ if line % 2 == 0 else WHITE_HZ)
            out.scan(30.0, mean[:, 2] if line % 2 == 0 else mean[:, 1])
        elif mode.kind == "robot24":
            assert colours is not None
            mean = colours[2 * line:2 * line + 2].mean(axis=0)
            out.hold(9.0, SYNC_HZ)
            out.hold(3.0, BLACK_HZ)
            out.scan(88.0, mean[:, 0])
            out.hold(4.5, BLACK_HZ)
            out.hold(1.5, LEADER_HZ)
            out.scan(44.0, mean[:, 2])
            out.hold(4.5, WHITE_HZ)
            out.hold(1.5, LEADER_HZ)
            out.scan(44.0, mean[:, 1])
        elif mode.kind == "mr":
            assert colours is not None
            out.hold(9.0, SYNC_HZ)
            out.hold(1.0, BLACK_HZ)
            out.scan(mode.scan_ms, colours[line, :, 0])
            out.hold_last(0.1)
            out.scan(mode.scan_ms / 2, colours[line, :, 2])
            out.hold_last(0.1)
            out.scan(mode.scan_ms / 2, colours[line, :, 1])
            out.hold_last(0.1)
        elif mode.kind == "sc2":
            red_ms, green_ms, blue_ms, line_ms = mode.timing
            out.hold(5.5225, SYNC_HZ)
            out.hold(0.5, BLACK_HZ)
            out.scan(red_ms, picture[line, :, 0])
            out.scan(green_ms, picture[line, :, 1])
            out.scan(blue_ms, picture[line, :, 2])
            out.fill(line_ms, start)
        elif mode.kind == "pasokon":
            unit = mode.timing[0]
            out.hold(25 * unit, SYNC_HZ)
            out.hold(5 * unit, BLACK_HZ)
            for colour in range(3):
                out.scan(640 * unit, picture[line, :, colour])
                out.hold(5 * unit, BLACK_HZ)
        elif mode.kind == "bw":
            sync_ms, porch_ms, scan_ms, line_ms = mode.timing
            out.hold(sync_ms, SYNC_HZ)
            if porch_ms:
                out.hold(porch_ms, BLACK_HZ)
            out.scan(scan_ms, grey(picture[line]))
            out.fill(line_ms, start)
        else:
            raise ValueError(f"no layout for {mode.kind}")
    return out.arrays()


class Tones:
    """Tones held one after another, the phase continuous: the audio's
    phase and the integral of its sine at any time, in closed form, so that
    any span of samples is made alone."""

    def __init__(self, durations_ms: np.ndarray, frequencies_hz: np.ndarray, clock_error: float = 0.0,
                 tuning_hz: float = 0.0) -> None:
        scale = 1.0 + clock_error
        self.durations = np.asarray(durations_ms, np.float64) / 1000.0 * scale
        self.frequencies = np.asarray(frequencies_hz, np.float64) / scale + tuning_hz
        if np.any(self.frequencies <= 0):
            raise ValueError("tones must stay above 0 Hz")
        self.starts = np.concatenate(([0.0], np.cumsum(self.durations)))
        cycles = self.frequencies * self.durations
        self.phases = np.concatenate(([0.0], np.cumsum(cycles))) % 1.0     # cycles at each start
        # The integral of sin(2 pi phase) over each tone, then before each.
        cosines = np.cos(2 * math.pi * self.phases)
        each = (cosines[:-1] - cosines[1:]) / (2 * math.pi * self.frequencies)
        self.integrals = np.concatenate(([0.0], np.cumsum(each)))

    @property
    def duration_s(self) -> float:
        return float(self.starts[-1])

    def _at(self, times: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        index = np.clip(np.searchsorted(self.starts, times, side="right") - 1, 0, len(self.durations) - 1)
        return index, times - self.starts[index]

    def phase(self, times: np.ndarray) -> np.ndarray:
        """The audio's phase, in radians, at ``times`` from the start."""
        index, since = self._at(times)
        return 2 * math.pi * (self.phases[index] + self.frequencies[index] * since)

    def integral(self, times: np.ndarray) -> np.ndarray:
        """The integral of the audio, sin(phase), from the start to
        ``times``, in seconds."""
        index, _ = self._at(times)
        phase = self.phase(times)
        return (self.integrals[index]
                + (np.cos(2 * math.pi * self.phases[index]) - np.cos(phase)) / (2 * math.pi * self.frequencies[index]))


@dataclass(frozen=True)
class Transmission:
    """An image sent: ``mode``'s name, the picture, from ``start`` (in
    samples of its scene), at ``level_db`` of S/N or C/N, the transmitter's
    clock off by ``clock_error``, its tones ``tuning_hz`` off as SSB's
    audio (FM's carrier ``tuning_hz`` off), with its VIS header or not,
    lines ``first`` to ``first + count``."""

    mode: str
    picture: np.ndarray = field(repr=False)
    start: int
    level_db: float
    clock_error: float = 0.0
    tuning_hz: float = 0.0
    with_vis: bool = True
    first: int = 0
    count: int | None = None
    delay_s: float = 0.0        # the first tone's start within the first sample

    def tones(self, fm: bool = False) -> Tones:
        durations, frequencies = layout(MODES[self.mode], self.picture, self.with_vis, self.first, self.count)
        return Tones(durations, frequencies, self.clock_error, 0.0 if fm else self.tuning_hz)

    def length(self, rate_hz: float) -> int:
        durations, _ = layout(MODES[self.mode], self.picture, self.with_vis, self.first, self.count)
        return math.ceil((self.delay_s + durations.sum() / 1000.0 * (1 + self.clock_error)) * rate_hz)


@dataclass
class Scene:
    """Transmissions over white noise, block after block: ``way`` ``ssb``,
    the audio itself at ``rate_hz``, real, over noise of ``AUDIO_NOISE``
    RMS, each image at its S/N in 3 kHz; or ``fm``, complex samples at
    ``rate_hz`` over noise of ``NOISE_DENSITY``, each image at its C/N in
    12.5 kHz. The noise of each block comes from ``seed`` and the block's
    start, so that a block is the same whenever it is asked."""

    rate_hz: float
    way: str
    transmissions: list[Transmission]
    seed: int = 0
    end: int = 0
    _ends: list[int] = field(init=False, repr=False)
    _cache: dict[int, Tones] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if self.way not in ("ssb", "fm"):
            raise ValueError(f"a scene is ssb or fm, not {self.way}")
        self._ends = [each.start + each.length(self.rate_hz) for each in self.transmissions]

    def ends(self, index: int) -> int:
        """Where transmission ``index`` ends, in samples."""
        return self._ends[index]

    def _tones(self, index: int) -> Tones:
        if index not in self._cache:
            if len(self._cache) > 2:
                self._cache.pop(next(iter(self._cache)))
            self._cache[index] = self.transmissions[index].tones(self.way == "fm")
        return self._cache[index]

    def block(self, start: int, count: int, noise: bool = True) -> np.ndarray:
        """Samples ``start`` to ``start + count``."""
        rng = np.random.default_rng((self.seed, start))
        if self.way == "ssb":
            samples = rng.normal(0.0, AUDIO_NOISE, count) if noise else np.zeros(count)
        elif noise:
            sigma = math.sqrt(NOISE_DENSITY * self.rate_hz / 2)
            samples = (rng.normal(0.0, sigma, count) + 1j * rng.normal(0.0, sigma, count)).astype(np.complex64)
        else:
            samples = np.zeros(count, np.complex64)
        for index, each in enumerate(self.transmissions):
            if each.start >= start + count or self._ends[index] <= start:
                continue
            tones = self._tones(index)
            first, last = max(each.start, start), min(self._ends[index], start + count)
            times = np.maximum((np.arange(first, last) - each.start) / self.rate_hz - each.delay_s, 0.0)
            if self.way == "ssb":
                # The sine's power, A^2 / 2, over the noise's in 3 kHz.
                in_band = AUDIO_NOISE ** 2 * SSB_BANDWIDTH_HZ / (self.rate_hz / 2)
                amplitude = math.sqrt(2 * 10 ** (each.level_db / 10) * in_band)
                samples[first - start:last - start] += amplitude * np.sin(tones.phase(times))
            else:
                amplitude = math.sqrt(10 ** (each.level_db / 10) * NOISE_DENSITY * FM_BANDWIDTH_HZ)
                wave = np.exp(2j * math.pi * (each.tuning_hz * times + DEVIATION_HZ * tones.integral(times)))
                samples[first - start:last - start] += (amplitude * wave).astype(np.complex64)
        return samples


@dataclass(frozen=True)
class Sent:
    """An image that ``traffic`` sends: its mode, level, clock's and
    tuning's errors, with its VIS or not, from line ``first``, its lines
    for ``seconds`` at most, or all of them."""

    mode: str
    level_db: float
    clock_error: float = 0.0
    tuning_hz: float = 0.0
    with_vis: bool = True
    first: int = 0
    seconds: float | None = None


def line_s(mode: Mode) -> float:
    """A line's time, in seconds."""
    durations, _ = layout(mode, np.zeros((mode.height, mode.width, 3)), with_vis=False, first=1, count=1)
    return float(durations.sum()) / 1000.0


def traffic(rate_hz: float, way: str, sent: Sequence[Sent], seed: int, gaps: Sequence[float] = GAP_S) -> Scene:
    """The images ``sent`` one after another, each a picture of its own
    with a call sign drawn, a quiet gap drawn before each and after the
    last."""
    rng = np.random.default_rng(seed)
    transmissions = []
    start = round(rng.uniform(*gaps) * rate_hz)
    for each in sent:
        mode = MODES[each.mode]
        count = None if each.seconds is None else max(1, math.ceil(each.seconds / line_s(mode)))
        image = picture(mode.width, mode.height, call_sign(rng), int(rng.integers(2 ** 31)))
        transmission = Transmission(each.mode, image, start, each.level_db, each.clock_error, each.tuning_hz,
                                    each.with_vis, each.first, count, float(rng.uniform(0, 1 / rate_hz)))
        transmissions.append(transmission)
        start += transmission.length(rate_hz) + round(rng.uniform(*gaps) * rate_hz)
    return Scene(rate_hz, way, transmissions, seed, start)


def audio(mode: str, picture: np.ndarray, snr_db: float | None = None, seed: int = 0, clock_error: float = 0.0,
          tuning_hz: float = 0.0, with_vis: bool = True, first: int = 0, count: int | None = None,
          before_s: float = 0.5, after_s: float = 0.5, rate_hz: float = AUDIO_RATE_HZ,
          after: Sequence[tuple[float, float]] = ()) -> np.ndarray:
    """An image's audio at ``rate_hz``, amplitude 1, between ``before_s``
    and ``after_s`` of silence, with white noise at ``snr_db`` of S/N in
    3 kHz unless None; ``after``'s tones (an FSK ID's) right after the
    image."""
    durations, frequencies = layout(MODES[mode], picture, with_vis, first, count)
    if after:
        extra_ms, extra_hz = zip(*after)
        durations = np.concatenate((durations, extra_ms))
        frequencies = np.concatenate((frequencies, extra_hz))
    tones = Tones(durations, frequencies, clock_error, tuning_hz)
    before = round(before_s * rate_hz)
    total = before + math.ceil(tones.duration_s * rate_hz) + round(after_s * rate_hz)
    times = (np.arange(total) - before) / rate_hz
    inside = (times >= 0) & (times < tones.duration_s)
    out = np.zeros(total)
    out[inside] = np.sin(tones.phase(times[inside]))
    if snr_db is not None:
        # The sine's power, 1/2, over the noise's in 3 kHz of the 6 kHz it spans.
        sigma = math.sqrt(0.5 / 10 ** (snr_db / 10) * (rate_hz / 2) / SSB_BANDWIDTH_HZ)
        out += np.random.default_rng(seed).normal(0.0, sigma, total)
    return out


class Pictures:
    """An image and its FSK ID sent round and round, each after ``gap_s``
    of silence, the carrier off, from time 0, so that a decoder started
    within that gap hears the first image whole, at ``level_db`` of C/N in
    12.5 kHz, as FM of 3 kHz' peak deviation, as the fake rtl_tcp's
    ``sky`` takes them (tests/fakes.py): their ``samples`` alone for a span
    of time, at a rate and a carrier offset, over a noise whose RMS the
    caller gives. A test picture with a fictitious call sign by default."""

    def __init__(self, mode: str = "Robot 36", sign: str = "QX0SSTV", gap_s: float = 4.0,
                 level_db: float = 25.0) -> None:
        chosen = MODES[mode]
        durations, frequencies = layout(chosen, picture(chosen.width, chosen.height, sign))
        extra_ms, extra_hz = zip(*fsk_id(sign))
        self._tones = Tones(np.concatenate((durations, extra_ms)), np.concatenate((frequencies, extra_hz)))
        self.period_s = self._tones.duration_s + gap_s
        self._gap_s = gap_s
        self._level_db = level_db

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        times = start_s + np.arange(count) / rate_hz
        within = np.mod(times, self.period_s) - self._gap_s       # the silence first
        on = within >= 0
        out = np.zeros(count, np.complex64)
        if np.any(on):
            # The noise's power per hertz from its RMS over the rate's span, as the scene's C/N reads it.
            amplitude = math.sqrt(10 ** (self._level_db / 10) * noise_rms ** 2 / rate_hz * FM_BANDWIDTH_HZ)
            phase = 2 * math.pi * (offset_hz * times[on] + DEVIATION_HZ * self._tones.integral(within[on]))
            out[on] = (amplitude * np.exp(1j * phase)).astype(np.complex64)
        return out


def call_sign(rng: np.random.Generator) -> str:
    """A fictitious call sign: Q, a letter, a digit and two or three letters."""
    letters = "".join(rng.choice(list(LETTERS), int(rng.integers(2, 4))))
    return f"Q{rng.choice(list(LETTERS))}{int(rng.integers(10))}{letters}"


# A font of 5 by 7 dots, drawn for these pictures.
FONT = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "10101", "01010"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11111", "00010", "00100", "00010", "00001", "10001", "01110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
}


def picture(width: int, height: int, sign: str, seed: int = 0) -> np.ndarray:
    """A test picture, RGB from 0 to 255: smooth colours that change across
    and down, colour bars, a grey ramp, faint vertical lines every tenth of
    the width, by which a slant shows, and ``sign`` in white on a dark
    box; its bands start on even rows, so that Robot's and PD's line pairs
    share their colours."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:height, 0:width] / np.array([height, width])[:, None, None]
    shift = rng.uniform(0, 2 * math.pi, 3)
    image = np.stack([128 + 80 * np.sin(2 * math.pi * x + shift[0]),
                      128 + 80 * np.sin(2 * math.pi * y + shift[1]),
                      128 + 80 * np.sin(2 * math.pi * (x + y) / 2 + shift[2])], axis=-1)
    band = max(2, height // 16 // 2 * 2)
    bars = np.array([[235, 235, 235], [235, 235, 16], [16, 235, 235], [16, 235, 16],
                     [235, 16, 235], [235, 16, 16], [16, 16, 235], [16, 16, 16]], np.float64)
    columns = np.minimum((np.arange(width) * 8) // width, 7)
    image[2 * band:4 * band] = bars[columns]
    image[5 * band:6 * band] = (16 + 219 * np.arange(width) / max(width - 1, 1))[:, None]
    step = width // 10
    lines = (np.arange(width) % step) < max(1, width // 320) * 2
    image[:, lines] += 50
    # The call sign, its dots scaled to the picture.
    scale = max(1, width // 160) * 2
    top = 8 * band
    box_width = min(width, (6 * len(sign) + 1) * scale)
    image[top - scale:top + 8 * scale, :box_width] = 40
    for number, character in enumerate(sign):
        for row, dots in enumerate(FONT[character]):
            for column, dot in enumerate(dots):
                if dot == "1":
                    left = (number * 6 + column + 1) * scale
                    image[top + row * scale:top + (row + 1) * scale, left:left + scale] = 235
    return np.clip(np.round(image), 0, 255).astype(np.uint8)


# The checks of an image received against the picture sent.


def luminance(rgb: np.ndarray) -> np.ndarray:
    return np.asarray(rgb, np.float64) @ np.array([0.299, 0.587, 0.114])


def row_shifts(received: np.ndarray, sent: np.ndarray, reach: int = 6, margin: float = 0.1) -> np.ndarray:
    """How far each row received lies to the right of the row sent, in
    pixels: the shift that best matches their luminance's columns away
    from the edges (``margin`` of the width on each side), placed between
    whole pixels by a parabola; NaN for a row without detail."""
    width = received.shape[1]
    low, high = round(margin * width), width - round(margin * width)
    shifts = np.full(len(received), np.nan)
    for row in range(len(received)):
        got = luminance(received[row])
        want = luminance(sent[row])[low:high]
        want = want - want.mean()
        if not np.any(np.abs(want) > 1.0):
            continue
        scores = []
        for shift in range(-reach, reach + 1):
            part = got[low + shift:high + shift]
            scores.append(float(np.dot(part - part.mean(), want)))
        best = int(np.argmax(scores))
        offset = 0.0
        if 0 < best < 2 * reach:
            left, top, right = scores[best - 1:best + 2]
            curvature = left - 2 * top + right
            offset = 0.5 * (left - right) / curvature if curvature < 0 else 0.0
        shifts[row] = best - reach + offset
    return shifts


def slant(shifts: np.ndarray, rows: int = 16) -> float:
    """How far from straight an image is, in pixels: the spread of its
    rows' shifts, each the median of ``rows`` rows, so that the noise of
    one row weighs little."""
    medians = [np.nanmedian(shifts[start:start + rows]) for start in range(0, len(shifts), rows)
               if np.any(np.isfinite(shifts[start:start + rows]))]
    return float(max(medians) - min(medians)) if medians else math.nan


def colour_error(received: np.ndarray, sent: np.ndarray) -> tuple[float, float]:
    """The colours' error, in % of the full scale: the mean of the
    absolute errors over every pixel and colour, and the mean error of
    each colour, its absolute value averaged over the three, a cast."""
    difference = np.asarray(received, np.float64) - np.asarray(sent, np.float64)
    absolute = float(np.abs(difference).mean()) / 255 * 100
    cast = float(np.abs(difference.reshape(-1, 3).mean(axis=0)).mean()) / 255 * 100
    return absolute, cast
