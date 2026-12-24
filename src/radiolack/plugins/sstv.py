"""SSTV's decoding blocks (docs/design/plugins.md, SSTV, the fourth plugin;
its spike, pull request 2, and pull request 3, the other modes and the
FSK ID): images from the VFO's audio at 12 kHz, each mode from its
published timing. The plugin comes with pull request 4.

The modes (``MODES``), from Martin Bruchanov's "Image Communication on
Short Waves" (chapters 3 to 5, in their version of 2025-11-13) and JL
Barber's "Proposal for SSTV Mode Specifications" (Dayton, 2000): Martin 1
to 4 and Scottie 1 to 4 and DX (RGB), Robot 12, 24, 36 and 72 (YCbCr), PD
50 to 290 (YCbCr), Wraase SC-2 30 to 180 and Pasokon P3, P5 and P7 (RGB),
MMSSTV's MP, MR and ML (YCbCr, their VIS of 16 bits) and Robot's black and
white 8, 12, 24 and 36. Where the sources are incomplete or disagree, the
gaps are deduced, on the owner's word of 2026-12-11, and the mode says so
(``Mode.deduced``): Robot 12, the handbook's table 4.3 as it reads, without
a porch; Robot 24, Robot 72's line in 200 ms, one line for two rows; Wraase
SC-2 30, 60 and 120, the Dayton paper's SC2-180 sync and porch, the
handbook's scans and line rate, the rest of the line after blue; the
black-and-white 8's line, from its line rate, and 24's and 36's sync, 9 ms
and a porch of 3 ms, as the colour modes'. MMSSTV's narrow modes (MP-N
and MC-N), whose sync and video tones no source gives whole, are left out.

``SstvDecoder`` takes the audio block after block and returns the images
that end within it; ``receiving`` is the image being received, its rows
decoded so far. Audio lost before a block is heard as silence, so that
what follows keeps its place:

1. The audio's instantaneous frequency: a complex band-pass filter from 950
   to 2550 Hz gives its analytic signal, and the phase's step from one
   sample to the next its frequency, held between 800 and 2800 Hz so that
   the phase's slips in the noise weigh little; silence, the squelch
   closed, reads 2700 Hz, which no SSTV tone is. Its running sum gives
   the mean frequency over any span, to a fraction of a sample, the phase
   noise cancelling between the span's ends.
2. The VIS code, tried every millisecond: 300 ms of leader, whose mean
   gives the tuning's error, the start bit, seven bits least significant
   first, 1100 Hz for a one and 1300 Hz for a zero, an even parity bit
   and the stop bit, 30 ms each, each slot's mean within 70 Hz of its tone
   once the error is taken away, and a code that names a mode here; the
   best of the positions that pass within 15 ms. MMSSTV's code has two
   bytes between its start and stop bits, 0x23 first, each of seven bits
   and an odd parity bit; it is read where its first byte was, once its
   second is heard. A black-and-white mode has a code for each colour,
   which it sent alone in turn; each names the mode.
3. The sync pulses at 1200 Hz: how far each sample lies below 1475 Hz
   over 250 Hz, from 0 to 1, summed over the pulse's length, a mode's own;
   a pulse is where that sum's peak passes one half, and its mean
   frequency within 150 Hz of 1200 Hz (80 Hz, the error known, during an
   image). It is placed by its trailing edge, which the porch at 1500 Hz
   always follows: the sum of how sync-like the samples are over 2 ms on
   each side, 1 before the edge and 0 after, is the edge's place, whatever
   the filter's smoothing; a pulse that follows a VIS's stop bit at the
   same tone is placed so too. Without an image,
   the pulses of each length are kept for 14 s, and a chain of 8 of them
   one mode's line apart, a pulse missed at most, within 0.4% of it or
   2 ms, its period fitted within 0.5% of the mode's, its pulses within
   1.5 ms of the fitted line, root mean square, its pulses' tones
   within 20 Hz of their median but one, and no pulses within most of
   its lines at their half or third, which a shorter line's are, names
   the mode: the pulses'
   period, where the VIS was missed (noise's chance pulses, dozens a
   second through an open squelch, line up at times, never in tone).
   Pulses up to 15% longer than another mode's are sought at its length,
   then placed at their own. A mode that another one's line shares (Martin
   3 and 4, Scottie 3 and 4 and Wraase SC-2 30, which differ from Martin
   1 and 2, Scottie 1 and 2 and SC-2 60 by their height alone, and the
   black-and-white 12, 24 and 36, whose lines Robot 12's and 36's are) is
   named by its VIS alone (``SHARED``: what its pulses name).
4. The slant and the tuning: the line's period and the image's start
   fitted by least squares to the pulses found, those further than 1.5 ms
   from the fit set aside, its period within 1% of the mode's, and until
   three pulses are found the mode's period and the start their median
   gives; each line's pulse sought within 6 ms, or 1% of a line, of where
   the fit puts it, then within 3 ms, or 0.2%, once three are found, and
   placed by its trailing edge; the tuning's error, the median of the latest 24
   pulses' mean frequencies less 1200 Hz, the VIS's leader's at first.
   After lost audio, whose length the clock may have told some tens of
   milliseconds off, a pulse is sought within 50 ms, or a third of a line;
   once two lie as far from the fit, within 1.5 ms, the pulses before the
   loss move by as much, and the fit goes on.
5. Each line, once the next line's pulse was sought, placed by the fit:
   each pixel the mean frequency over its time, the line's times scaled
   by the period fitted, the error taken away, as 0 to 255 from 1500 to
   2300 Hz; RGB in Martin, Scottie, Wraase and Pasokon, ITU-R BT.601's
   YCbCr in Robot, PD and MMSSTV's, turned into RGB by its published
   coefficients, and grey in the black-and-white modes. Robot 12's and
   36's lines carry R-Y or B-Y, as their separator's tone says (1500 or
   2300 Hz), each row taking the other from its neighbour; a PD or MP line
   gives two rows, a Robot 24 line the same row twice.
6. The end: the image's last line; a new VIS, which starts the next; or
   8 lines in a row without their pulse, those lost with their audio
   among them, the rows after the latest pulse then left out. An image
   that ends before its last line is incomplete;
   one that was found by its pulses lacks the lines before them too.
7. The FSK ID, the call sign that a station may send after its image, in
   MMSSTV's format, which no standard fixes and which its author's
   fskid.txt describes: 100 ms at 2100 Hz, a start bit at 1900 Hz, then
   symbols of six bits, 22 ms each, 1900 Hz for a one and 2100 Hz for a
   zero, B0 first as MMSSTV, QSSTV and slowrx send and read them (B5
   first, as that text lists them, read too: the start marker tells),
   0x2A, the call sign's characters, each its ASCII less 0x20, 0x01 and
   their exclusive or.
   Sought as the VIS is, the guard's mean giving the tuning's error, each
   bit's mean within 70 Hz of its tone; read whole and its checksum right,
   it names the image being received, or else the latest that ended, if
   it ended at most 10 s before (``Image.fsk_id``; ``identified``, the
   images ended before whose call sign the latest block gave).

The writer (pull request 7, Send an image, built behind the gate):
``encode`` turns an image into SSTV's audio at any rate, the calibration
header (300 ms at 1900 Hz, 10 ms at 1200 Hz, 300 ms at 1900 Hz), the VIS
code, Scottie's first sync pulse, the lines laid out from ``Mode``, the
porches at 1500 Hz and Robot's separators, each followed by its porch as
the Dayton paper gives them, and the FSK ID after the image, its bits
the least significant first, as MMSSTV's code sends them (its
``CSSTVMOD::WriteFSK``) and QSSTV's and slowrx's read them; continuous
in phase, each sample's phase the integral of the frequency up to its
time.
plugins/sstvsend.py sends it, or would: the transmit gate refuses.

``Mode`` keeps where each mode's scans lie in its line; the tests'
modulator (tests/sstv_modulator.py) lays the lines out apart from it and
from the writer.
NumPy does the filter, the frequency, the searches' sums and the pixels;
Python runs the slots, the chains and the lines, a few times a second.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from ..dsp import FftFilter, lowpass

AUDIO_RATE_HZ = 12_000.0
BLACK_HZ = 1500.0
WHITE_HZ = 2300.0
SYNC_HZ = 1200.0
LEADER_HZ = 1900.0
ONE_HZ = 1100.0
ZERO_HZ = 1300.0
BAND_CENTRE_HZ = 1750.0             # the analytic signal's band: 950 to 2550 Hz at full gain
BAND_HALF_HZ = 950.0
BAND_TRANSITION_HZ = 300.0
BAND_ATTENUATION_DB = 60.0
FLOOR_HZ, CEILING_HZ = 800.0, 2800.0
SILENT_HZ = 2700.0                  # what silence reads
SILENT_LEVEL = 1e-4                 # the analytic signal's magnitude under which the audio is silent
SYNC_EDGE_HZ = 1475.0               # how sync-like a sample is: (edge - f) / span, from 0 to 1
SYNC_SPAN_HZ = 250.0
SYNC_PEAK = 0.5                     # a pulse's sum, over its length, at least this
PLATEAU = 0.02                      # a peak's plateau: the sums this close to its highest
EDGE_MS = 2.0                       # a pulse's trailing edge, placed within this on each side
FREE_TONE_HZ = 150.0                # a pulse's mean frequency, without an image: this close to 1200 Hz
SYNC_TONE_HZ = 80.0                 # during an image, the error known
TUNING_LIMIT_HZ = 250.0             # the largest tuning's error read
VIS_SLOT_MS = 30.0
VIS_EDGE_MS = 3.0                   # each slot's mean leaves this out at each end
VIS_LEADER_MS = (-280.0, -10.0)     # the leader's span before the start bit, in nine parts
VIS_LEADER_PARTS = 9
VIS_LEADER_SPREAD_HZ = 50.0         # each part's mean this close to the leader's
VIS_TONE_HZ = 70.0                  # each slot's mean this close to its tone
VIS_STEP_MS = 1.0
VIS_BEST_MS = 15.0                  # the best position among those that pass within this
VIS_MS = 300.0                      # from the start bit to the end of the stop bit
VIS_LONG_MS = 540.0                 # MMSSTV's 16-bit code's
VIS_SHORT_SLOTS, VIS_LONG_SLOTS = 10, 18
KEEP_S = 14.0                       # the frequency kept: a chain of the longest lines
CHAIN_SYNCS = 8
GROUP = 0.15                        # pulses this much longer than the shortest sought with it, at most
CHAIN_MISSES = 1
CHAIN_TOLERANCE = 0.004             # of a line, or CHAIN_TOLERANCE_MS
CHAIN_TOLERANCE_MS = 2.0
CHAIN_PERIOD = 0.005                # the chain's period fitted, this close to the mode's
CHAIN_TONE_HZ = 20.0                # all a chain's pulses' tones but CHAIN_MISSES this close to their median
SHORTER_PARTS = (2, 3)              # a chain's line split so: a shorter line's pulses sought within it
SEARCH_FIRST_MS, SEARCH_FIRST = 6.0, 0.01       # a pulse sought within this, or this share of a line
SEARCH_MS, SEARCH = 3.0, 0.002                  # once SEARCH_LOCKED pulses were found
SEARCH_LOCKED = 3
OUTLIER_MS = 1.5
FIT_PERIOD = 0.01                   # the period fitted, this close to the mode's
TUNING_SYNCS = 24
MISSED_LINES = 8
LOST_MS, LOST = 50.0, 1 / 3         # after lost audio, a pulse sought within this, or this share of a line if less
LOST_STEP_S = 1.0                   # lost audio heard so much at a time, well under KEEP_S
SEARCH_EVERY_S = 0.1                # the VIS and the pulses without an image sought this often
FSK_BIT_MS = 22.0                   # the FSK ID's bit: 45.45 bauds
FSK_ONE_HZ, FSK_ZERO_HZ = 1900.0, 2100.0
FSK_GUARD_MS = (-95.0, -5.0)        # the guard's span before the start bit, in five parts
FSK_GUARD_PARTS = 5
FSK_SPREAD_HZ = 50.0                # each part's mean this close to the guard's
FSK_TONE_HZ = 70.0                  # each bit's mean this close to its tone
FSK_EDGE_MS = 3.0                   # each bit's mean leaves this out at each end
FSK_BEST_MS = 8.0                   # the best position among those that pass within this
FSK_START, FSK_END = 0x2A, 0x01
FSK_LONGEST = 20                    # the characters of an FSK ID, at most
FSK_WITHIN_S = 10.0                 # an FSK ID names the image that ended this long before it, at most


@dataclass(frozen=True)
class Scan:
    """A part of a line read into pixels: its component (R, G, B, Y, the
    second row's luminance Y1, Cr, Cb, or C, Robot 36's chrominance, which
    its separator names), where it starts in the line and how long it
    lasts, in ms."""

    component: str
    offset_ms: float
    duration_ms: float


@dataclass(frozen=True)
class Mode:
    """A mode as the decoder reads it: its name, VIS code, family, colours
    (``rgb``, ``ycbcr`` or ``grey``), the picture's size, the lines it
    sends, its sync pulse's length and where it starts in the line, the
    line's length, its scans, the time between the VIS and the first
    line, the separator that names a line's chrominance (Robot 12's and
    36's) and how long it lasts, the other VIS codes that name it (the
    black-and-white modes', one per colour), and whether its timing was
    deduced where its sources are incomplete or disagree (module
    docstring, The modes)."""

    name: str
    vis: int
    family: str
    colours: str
    width: int
    height: int
    lines: int
    sync_ms: float
    sync_at_ms: float
    line_ms: float
    scans: tuple[Scan, ...]
    lead_ms: float = 0.0
    separator_ms: float | None = None
    separator_len_ms: float = 4.5
    other_vis: tuple[int, ...] = ()
    deduced: bool = False

    @property
    def rows_per_line(self) -> int:
        return self.height // self.lines


def _martin(name: str, vis: int, scan_ms: float, height: int) -> Mode:
    start = 4.862 + 0.572
    scans = tuple(Scan(component, start + index * (scan_ms + 0.572), scan_ms)
                  for index, component in enumerate("GBR"))
    return Mode(name, vis, "Martin and Scottie", "rgb", 320, height, height, 4.862, 0.0,
                start + 3 * (scan_ms + 0.572), scans)


def _scottie(name: str, vis: int, scan_ms: float, height: int) -> Mode:
    scans = (Scan("G", 1.5, scan_ms), Scan("B", 3.0 + scan_ms, scan_ms), Scan("R", 13.5 + 2 * scan_ms, scan_ms))
    return Mode(name, vis, "Martin and Scottie", "rgb", 320, height, height, 9.0, 3.0 + 2 * scan_ms,
                13.5 + 3 * scan_ms, scans, lead_ms=9.0)


def _pd(name: str, vis: int, width: int, height: int, pixel_ms: float) -> Mode:
    scan_ms = width * pixel_ms
    scans = tuple(Scan(component, 22.08 + index * scan_ms, scan_ms) for index, component in
                  enumerate(("Y", "Cr", "Cb", "Y1")))
    return Mode(name, vis, "PD", "ycbcr", width, height, height // 2, 20.0, 0.0, 22.08 + 4 * scan_ms, scans)


def _wraase(name: str, vis: int, red_ms: float, green_ms: float, blue_ms: float, height: int,
            line_ms: float | None = None) -> Mode:
    """Wraase SC-2: the Dayton paper's SC2-180 sync and porch, then red,
    green and blue without gaps; the shorter modes' line from the
    handbook's line rate, the time after blue deduced."""
    start = 5.5225 + 0.5
    scans = (Scan("R", start, red_ms), Scan("G", start + red_ms, green_ms),
             Scan("B", start + red_ms + green_ms, blue_ms))
    line = line_ms if line_ms is not None else start + red_ms + green_ms + blue_ms
    return Mode(name, vis, "Wraase SC-2", "rgb", 320, height, height, 5.5225, 0.0, line, scans,
                deduced=line_ms is not None)


def _pasokon(name: str, vis: int, unit_ms: float) -> Mode:
    """Pasokon: in units of its pixel clock, a sync of 25, a porch of 5,
    then red, green and blue of 640 each, each followed by a porch."""
    sync, porch, scan = 25 * unit_ms, 5 * unit_ms, 640 * unit_ms
    scans = tuple(Scan(component, sync + porch + index * (scan + porch), scan)
                  for index, component in enumerate("RGB"))
    return Mode(name, vis, "Pasokon", "rgb", 640, 496, 496, sync, 0.0, sync + 4 * porch + 3 * scan, scans)


def _mp(name: str, vis: int, scan_ms: float) -> Mode:
    """MMSSTV's MP: a sync of 9 ms, 1 ms at 1500 Hz, then as PD."""
    scans = tuple(Scan(component, 10.0 + index * scan_ms, scan_ms) for index, component in
                  enumerate(("Y", "Cr", "Cb", "Y1")))
    return Mode(name, vis, "MMSSTV", "ycbcr", 320, 256, 128, 9.0, 0.0, 10.0 + 4 * scan_ms, scans)


def _mr(name: str, vis: int, luminance_ms: float, width: int, height: int) -> Mode:
    """MMSSTV's MR and ML: a sync of 9 ms, 1 ms at 1500 Hz, then Y, R-Y
    and B-Y, the chrominance half as long, each followed by 0.1 ms."""
    chroma_ms = luminance_ms / 2
    scans = (Scan("Y", 10.0, luminance_ms), Scan("Cr", 10.1 + luminance_ms, chroma_ms),
             Scan("Cb", 10.2 + luminance_ms + chroma_ms, chroma_ms))
    return Mode(name, vis, "MMSSTV", "ycbcr", width, height, height, 9.0, 0.0, 10.3 + luminance_ms + 2 * chroma_ms,
                scans)


def _black_and_white(name: str, codes: tuple[int, int, int], width: int, height: int, sync_ms: float,
                     porch_ms: float, scan_ms: float, line_ms: float, deduced: bool) -> Mode:
    """Robot's black-and-white modes: a sync, a porch where there is one,
    the luminance in full scale; a VIS code for each colour."""
    return Mode(name, codes[0], "Robot B&W", "grey", width, height, height, sync_ms, 0.0, line_ms,
                (Scan("L", sync_ms + porch_ms, scan_ms),), other_vis=codes[1:], deduced=deduced)


# The order matters where two modes share a line: the first is the one the
# pulses name.
MODES: tuple[Mode, ...] = (
    _martin("Martin 1", 44, 146.432, 256),
    _martin("Martin 2", 40, 73.216, 256),
    _martin("Martin 3", 36, 146.432, 128),
    _martin("Martin 4", 32, 73.216, 128),
    _scottie("Scottie 1", 60, 138.240, 256),
    _scottie("Scottie 2", 56, 88.064, 256),
    _scottie("Scottie 3", 52, 138.240, 128),
    _scottie("Scottie 4", 48, 88.064, 128),
    _scottie("Scottie DX", 76, 345.600, 256),
    Mode("Robot 36", 8, "Robot", "ycbcr", 320, 240, 240, 9.0, 0.0, 150.0,
         (Scan("Y", 12.0, 88.0), Scan("C", 106.0, 44.0)), separator_ms=100.0),
    Mode("Robot 72", 12, "Robot", "ycbcr", 320, 240, 240, 9.0, 0.0, 300.0,
         (Scan("Y", 12.0, 138.0), Scan("Cr", 156.0, 69.0), Scan("Cb", 231.0, 69.0))),
    _pd("PD 50", 93, 320, 256, 0.286),
    _pd("PD 90", 99, 320, 256, 0.532),
    _pd("PD 120", 95, 640, 496, 0.190),
    _pd("PD 160", 98, 512, 400, 0.382),
    _pd("PD 180", 96, 640, 496, 0.286),
    _pd("PD 240", 97, 640, 496, 0.382),
    _pd("PD 290", 94, 800, 616, 0.286),
    # Deduced: the handbook's table 4.3 taken as it reads, no porch.
    Mode("Robot 12", 0, "Robot", "ycbcr", 160, 120, 120, 7.0, 0.0, 100.0,
         (Scan("Y", 7.0, 60.0), Scan("C", 70.0, 30.0)), separator_ms=67.0, separator_len_ms=3.0, deduced=True),
    # Deduced: Robot 72's line in half the time, 120 lines, each drawn twice.
    Mode("Robot 24", 4, "Robot", "ycbcr", 320, 240, 120, 9.0, 0.0, 200.0,
         (Scan("Y", 12.0, 88.0), Scan("Cr", 106.0, 44.0), Scan("Cb", 156.0, 44.0)), deduced=True),
    _wraase("Wraase SC-2 180", 55, 235.0, 235.0, 235.0, 256),
    _wraase("Wraase SC-2 120", 63, 117.0, 235.0, 117.0, 256, 60_000 / 126.175),
    _wraase("Wraase SC-2 60", 59, 58.0, 117.0, 58.0, 256, 60_000 / 249.6),
    _wraase("Wraase SC-2 30", 51, 58.0, 117.0, 58.0, 128, 60_000 / 249.6),
    _pasokon("Pasokon P3", 113, 1000 / 4800),
    _pasokon("Pasokon P5", 114, 1000 / 3200),
    _pasokon("Pasokon P7", 115, 1000 / 2400),
    _mp("MP73", 0x2523, 140.0),
    _mp("MP115", 0x2923, 223.0),
    _mp("MP140", 0x2A23, 270.0),
    _mp("MP175", 0x2C23, 340.0),
    _mr("MR73", 0x4523, 138.0, 320, 256),
    _mr("MR90", 0x4623, 171.0, 320, 256),
    _mr("MR115", 0x4923, 220.0, 320, 256),
    _mr("MR140", 0x4A23, 269.0, 320, 256),
    _mr("MR175", 0x4C23, 337.0, 320, 256),
    _mr("ML180", 0x8523, 176.5, 640, 496),
    _mr("ML240", 0x8623, 236.5, 640, 496),
    _mr("ML280", 0x8923, 277.5, 640, 496),
    _mr("ML320", 0x8A23, 317.5, 640, 496),
    _black_and_white("Robot B&W 8", (2, 1, 3), 160, 120, 10.0, 0.0, 56.0, 60_000 / 900, True),
    _black_and_white("Robot B&W 12", (6, 5, 7), 160, 120, 7.0, 0.0, 93.0, 100.0, False),
    _black_and_white("Robot B&W 24", (10, 9, 11), 320, 240, 9.0, 3.0, 88.0, 100.0, True),
    _black_and_white("Robot B&W 36", (14, 13, 15), 320, 240, 9.0, 3.0, 138.0, 150.0, True),
)
BY_NAME = {mode.name: mode for mode in MODES}
BY_VIS = {code: mode for mode in MODES for code in (mode.vis, *mode.other_vis)}
# The modes that another one's line shares, named by their VIS alone: what
# their pulses name.
SHARED = {"Martin 3": "Martin 1", "Martin 4": "Martin 2", "Scottie 3": "Scottie 1", "Scottie 4": "Scottie 2",
          "Wraase SC-2 30": "Wraase SC-2 60", "Robot B&W 12": "Robot 12", "Robot B&W 24": "Robot 12",
          "Robot B&W 36": "Robot 36"}
MMSSTV_LOW = 0x23                   # the first byte of MMSSTV's 16-bit VIS codes


@dataclass
class Image:
    """An image received: its mode, how it was found (``VIS`` or
    ``sync``), its pixels (rows, columns, RGB), the rows decoded, whether
    it was received to its last line, where it started (the audio's sample
    where its first line began), the tuning's error corrected, in Hz, and
    the clock's, the line's period fitted over the mode's, less one, the
    call sign that its FSK ID gave, if any, and the seconds of silent
    audio during it, the VFO's squelch closed, and those of lost audio,
    both read as white."""

    mode: Mode
    found: str
    pixels: np.ndarray = field(repr=False)
    rows: int = 0
    complete: bool = False
    start: float = 0.0
    tuning_hz: float = 0.0
    clock_error: float = 0.0
    fsk_id: str | None = None
    muted_s: float = 0.0
    lost_s: float = 0.0


def ycbcr_to_rgb(y: np.ndarray, cb: np.ndarray, cr: np.ndarray) -> np.ndarray:
    """ITU-R BT.601's YCbCr, Y from 16 to 235, into RGB from 0 to 255, by
    its published coefficients."""
    y = 1.164 * (y - 16.0)
    cb = cb - 128.0
    cr = cr - 128.0
    rgb = np.stack((y + 1.596 * cr, y - 0.392 * cb - 0.813 * cr, y + 2.017 * cb), axis=-1)
    return np.clip(np.round(rgb), 0, 255).astype(np.uint8)


class FrequencyTrack:
    """The audio's instantaneous frequency (module docstring, step 1),
    kept for ``keep_s`` behind the latest sample, and its running sum.
    Positions are the frequency's samples since the start, which lag the
    audio's by ``delay`` samples."""

    def __init__(self, rate_hz: float = AUDIO_RATE_HZ, keep_s: float = KEEP_S) -> None:
        self.rate_hz = rate_hz
        taps = lowpass(BAND_HALF_HZ, BAND_TRANSITION_HZ, rate_hz, BAND_ATTENUATION_DB)
        turns = np.exp(2j * math.pi * BAND_CENTRE_HZ * (np.arange(len(taps)) - (len(taps) - 1) / 2) / rate_hz)
        self._filter = FftFilter(taps * turns, rate_hz)
        self.delay = (len(taps) - 1) // 2
        self._keep = round(keep_s * rate_hz)
        self._latest = np.complex64(0)
        self.base = 0                               # the position of the first kept
        # The frequencies kept and, one longer, the sums before each, in
        # arrays twice as long, moved back to their start once full.
        self._values = np.zeros(2 * self._keep)
        self._sums = np.zeros(2 * self._keep + 1)
        self._first = 0                             # where the first kept lies in them
        self._count = 0
        self._lost: deque[tuple[int, int]] = deque()    # where silence stands for lost audio, from and to

    @property
    def end(self) -> int:
        """The position after the latest."""
        return self.base + self._count

    @property
    def values(self) -> np.ndarray:
        """The frequencies kept, the first at ``base``."""
        return self._values[self._first:self._first + self._count]

    def add(self, audio: np.ndarray) -> None:
        analytic = self._filter.process(np.asarray(audio, np.float32).astype(np.complex64))
        if not len(analytic):
            return
        previous = np.concatenate(([self._latest], analytic[:-1]))
        self._latest = analytic[-1]
        frequency = np.angle(analytic * np.conj(previous)).astype(np.float64) * (self.rate_hz / (2 * math.pi))
        np.clip(frequency, FLOOR_HZ, CEILING_HZ, out=frequency)
        silent = (np.abs(analytic) < SILENT_LEVEL) | (np.abs(previous) < SILENT_LEVEL)
        frequency[silent] = SILENT_HZ
        for start in range(0, len(frequency), self._keep):
            self._append(frequency[start:start + self._keep])

    def lose(self, count: int) -> None:
        """Silence in place of ``count`` samples of the audio that were
        lost."""
        start = self.end + self.delay
        self._lost.append((start, start + count))
        self.add(np.zeros(count, np.float32))

    def lost(self, first: float, last: float) -> float:
        """How much of the audio from ``first`` to ``last`` was lost, in
        samples."""
        return sum(max(0.0, min(last, end) - max(first, start)) for start, end in self._lost)

    def _append(self, frequency: np.ndarray) -> None:
        count = len(frequency)
        if self._first + self._count + count > len(self._values):
            self._values[:self._count] = self.values
            self._sums[:self._count + 1] = self._sums[self._first:self._first + self._count + 1]
            self._first = 0
        at = self._first + self._count
        self._values[at:at + count] = frequency
        np.cumsum(frequency, out=self._sums[at + 1:at + 1 + count])
        self._sums[at + 1:at + 1 + count] += self._sums[at]
        self._count += count
        drop = max(0, self._count - self._keep)
        self._first += drop
        self._count -= drop
        self.base += drop
        while self._lost and self._lost[0][1] <= self.base:
            self._lost.popleft()

    def integral(self, positions: np.ndarray | float) -> np.ndarray:
        """The sum of the frequencies from a constant origin to each
        position, a fraction of a sample taking that share of it."""
        relative = np.asarray(positions, np.float64) - self.base
        if relative.min(initial=0.0) < 0 or relative.max(initial=0.0) > self._count:
            raise ValueError("a position outside the frequencies kept")
        whole = np.minimum(relative.astype(np.int64), max(self._count - 1, 0))
        sums = self._sums[self._first + whole]
        return sums + (relative - whole) * self._values[self._first + whole] if self._count else sums

    def mean(self, starts: np.ndarray | float, ends: np.ndarray | float) -> np.ndarray:
        """The mean frequency from each start to its end."""
        starts = np.asarray(starts, np.float64)
        ends = np.asarray(ends, np.float64)
        return (self.integral(ends) - self.integral(starts)) / np.maximum(ends - starts, 1e-9)

    def span(self, first: int, last: int) -> np.ndarray:
        """The frequencies from ``first`` to ``last``."""
        return self.values[first - self.base:last - self.base]


def sync_sums(frequencies: np.ndarray, length: int, tuning_hz: float) -> np.ndarray:
    """How sync-like ``frequencies`` are, as means over ``length``
    samples: the mean from each sample on, as many as fit."""
    sync_like = np.clip((SYNC_EDGE_HZ + tuning_hz - frequencies) / SYNC_SPAN_HZ, 0.0, 1.0)
    sums = np.concatenate(([0.0], np.cumsum(sync_like)))
    return (sums[length:] - sums[:-length]) / length


def peak_end(means: np.ndarray, index: int) -> float:
    """Where the peak at ``index`` ends: the last of its plateau, or the
    peak itself placed by a parabola."""
    top = means[index]
    last = index
    while last + 1 < len(means) and means[last + 1] >= top - PLATEAU:
        last += 1
    if last != index or index == 0 or index + 1 >= len(means):
        return float(last)
    left, right = means[index - 1], means[index + 1]
    curvature = left - 2 * top + right
    return index + (0.5 * (left - right) / curvature if curvature < 0 else 0.0)


def pulse_start(track: FrequencyTrack, rough: float, length: int, tuning_hz: float) -> float:
    """Where a pulse found near ``rough`` starts: its trailing edge, which
    the porch at 1500 Hz always follows, less its length. The samples
    around the edge are as sync-like as 1 before it and 0 after, so that
    their sum over a window is the edge's place in it; twice, the second
    window centred on the first's edge."""
    half = min(length // 2, round(EDGE_MS * track.rate_hz / 1000))
    edge = rough + length
    for _ in range(2):
        low = round(edge) - half
        if low < track.base or low + 2 * half > track.end:
            break
        frequencies = track.span(low, low + 2 * half)
        edge = low + float(np.clip((SYNC_EDGE_HZ + tuning_hz - frequencies) / SYNC_SPAN_HZ, 0.0, 1.0).sum())
    return edge - length


class VisReader:
    """The VIS code (module docstring, step 2): ``read`` tries the positions
    of a start bit from ``next`` on, as far as the frequencies reach, and
    returns the best that passes, its mode, the tuning's error and how
    long the code lasts, from its start bit to the end of its stop bit."""

    def __init__(self, rate_hz: float) -> None:
        self.rate_hz = rate_hz
        ms = rate_hz / 1000.0
        self._step = max(1, round(VIS_STEP_MS * ms))
        self._best = round(VIS_BEST_MS * ms)
        low, high = VIS_LEADER_MS
        edges = np.linspace(low, high, VIS_LEADER_PARTS + 1) * ms
        self._leader = (edges[:-1], edges[1:])
        slots = np.arange(VIS_LONG_SLOTS) * VIS_SLOT_MS
        self._slots = ((slots + VIS_EDGE_MS) * ms, (slots + VIS_SLOT_MS - VIS_EDGE_MS) * ms)
        self.before = math.ceil(-low * ms)
        self.after = math.ceil(VIS_MS * ms)
        self.after_long = math.ceil(VIS_LONG_MS * ms)
        self.next = 0

    def read(self, track: FrequencyTrack) -> tuple[int, Mode, float, float] | None:
        first = max(self.next, track.base + self.before)
        last = track.end - self.after             # the last position whose short code's slots are all kept
        if last < first:
            return None
        positions = np.arange(first, last + 1, self._step, dtype=np.float64)
        scores, codes, tunings, waiting = self._try(track, positions, track.end - self.after_long)
        passing = np.flatnonzero(np.isfinite(scores))
        if not len(passing):
            # A long code whose first byte was read waits for its second.
            self.next = int(positions[waiting[0]]) if len(waiting) else int(positions[-1]) + self._step
            return None
        found = passing[0]
        long = codes[found] > 0xFF
        if positions[found] + self._best > (track.end - self.after_long if long else last) \
                or (len(waiting) and positions[waiting[0]] < positions[found]):
            self.next = int(min(positions[found], positions[waiting[0]] if len(waiting) else np.inf))
            return None
        near = passing[positions[passing] <= positions[found] + self._best]
        best = near[np.argmin(scores[near])]
        position = int(positions[best])
        long = codes[best] > 0xFF
        self.next = position + (self.after_long if long else self.after)
        return position, BY_VIS[int(codes[best])], float(tunings[best]), VIS_LONG_MS if long else VIS_MS

    def _try(self, track: FrequencyTrack, positions: np.ndarray,
             last_long: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Each position's score (the slots' mean squared error, infinite
        where any fails), code and tuning's error, and the positions whose
        long code waits for its second byte: a short code of seven bits and
        an even parity, or MMSSTV's of two bytes, each seven bits and an
        odd parity, read where its first byte is MMSSTV's."""
        at = positions[:, np.newaxis]
        parts = track.mean(at + self._leader[0], at + self._leader[1])
        leader = parts.mean(axis=1)
        tuning = leader - LEADER_HZ
        short = VIS_SHORT_SLOTS
        slots = track.mean(at + self._slots[0][:short], at + self._slots[1][:short]) - tuning[:, np.newaxis]
        ok = (np.abs(tuning) <= TUNING_LIMIT_HZ) & (np.max(np.abs(parts - leader[:, np.newaxis]), axis=1)
                                                    <= VIS_LEADER_SPREAD_HZ)
        leader_error = np.sum((parts - leader[:, np.newaxis]) ** 2, axis=1)
        short_score, codes = self._code(slots, 7)
        scores = np.where(ok & np.isfinite(short_score), (short_score + leader_error) / (short + VIS_LEADER_PARTS),
                          np.inf)
        # MMSSTV's first byte: the start bit, then 0x23's bits, each on its tone.
        bits = slots[:, 1:9]
        ones = bits < SYNC_HZ
        candidates = ok & (np.abs(slots[:, 0] - SYNC_HZ) <= VIS_TONE_HZ) \
            & np.all(np.abs(bits - np.where(ones, ONE_HZ, ZERO_HZ)) <= VIS_TONE_HZ, axis=1) \
            & ((ones * (1 << np.arange(8))).sum(axis=1) == MMSSTV_LOW)
        kept = candidates & (positions <= last_long)
        if kept.any():
            near = at[kept]
            rest = track.mean(near + self._slots[0][short:], near + self._slots[1][short:]) - tuning[kept, np.newaxis]
            long_score, long_codes = self._code(np.concatenate((slots[kept], rest), axis=1), 16)
            index = np.flatnonzero(kept)
            passed = np.isfinite(long_score)
            scores[index[passed]] = (long_score[passed] + leader_error[index[passed]]) \
                / (VIS_LONG_SLOTS + VIS_LEADER_PARTS)
            codes[index[passed]] = long_codes[passed]
        return scores, codes, tuning, np.flatnonzero(candidates & ~kept)

    @staticmethod
    def _code(slots: np.ndarray, bits: int) -> tuple[np.ndarray, np.ndarray]:
        """The squared error and code of ``slots``, the start bit, the
        bits, least significant first, and the stop bit, infinite where a
        slot is off its tone, a parity fails or the code names no mode:
        seven bits and an even parity bit, or two bytes, each holding its
        odd parity as its eighth bit, the first MMSSTV's."""
        framing = slots[:, [0, -1]]
        bits_hz = slots[:, 1:-1]
        ones = bits_hz < SYNC_HZ
        expected = np.where(ones, ONE_HZ, ZERO_HZ)
        ok = np.all(np.abs(framing - SYNC_HZ) <= VIS_TONE_HZ, axis=1)
        ok &= np.all(np.abs(bits_hz - expected) <= VIS_TONE_HZ, axis=1)
        if bits == 7:
            ok &= ones.sum(axis=1) % 2 == 0
            codes = (ones[:, :7] * (1 << np.arange(7))).sum(axis=1)
        else:
            ok &= (ones[:, :8].sum(axis=1) % 2 == 1) & (ones[:, 8:].sum(axis=1) % 2 == 1)
            codes = (ones * (1 << np.arange(16))).sum(axis=1)
            ok &= (codes & 0xFF) == MMSSTV_LOW
        ok &= np.isin(codes, list(BY_VIS))
        error = np.sum((bits_hz - expected) ** 2, axis=1) + np.sum((framing - SYNC_HZ) ** 2, axis=1)
        return np.where(ok, error, np.inf), codes


class SyncFinder:
    """The sync pulses of each length found without an image (module
    docstring, step 3), kept for ``KEEP_S``, and the chains of a mode's
    lines among them."""

    def __init__(self, rate_hz: float, modes: Sequence[Mode]) -> None:
        self.rate_hz = rate_hz
        self.modes = list(modes)
        # Pulses within ``GROUP`` of the shortest among them are sought at its length.
        self.lengths: list[int] = []
        self.sought: dict[int, int] = {}            # a pulse's length: the length it is sought at
        for length in sorted({self.length(mode) for mode in self.modes}):
            if not self.lengths or length > self.lengths[-1] * (1 + GROUP):
                self.lengths.append(length)
            self.sought[length] = self.lengths[-1]
        self.found: dict[int, deque[tuple[float, float]]] = {length: deque() for length in self.lengths}
        self._next = {length: 0 for length in self.lengths}

    def length(self, mode: Mode) -> int:
        """A mode's pulse's length, in samples."""
        return round(mode.sync_ms * self.rate_hz / 1000)

    def clear(self, before: float) -> None:
        """Forget the pulses before ``before``, and seek none there."""
        for length in self.lengths:
            pulses = self.found[length]
            while pulses and pulses[0][0] < before:
                pulses.popleft()
            self._next[length] = max(self._next[length], math.ceil(before))

    def update(self, track: FrequencyTrack) -> list[tuple[Mode, list[tuple[int, float]], float, float]]:
        """Seek pulses in the frequencies not yet searched; each chain
        found: its mode, its pulses (line, position), period fitted in
        samples and tuning's error."""
        chains = []
        for length in self.lengths:
            first = max(self._next[length], track.base)
            last = track.end
            if last - first < length + 2:
                continue
            means = sync_sums(track.span(first, last), length, 0.0)
            above = means >= SYNC_PEAK
            # Runs above the threshold; one that reaches the end waits.
            edges = np.flatnonzero(np.diff(np.concatenate(([False], above, [False])).astype(np.int8)))
            starts, ends = edges[::2], edges[1::2]
            resume = first + len(means)
            new = []
            for start, end in zip(starts, ends):
                if end >= len(means):
                    resume = first + int(start)
                    break
                top = start + int(np.argmax(means[start:end]))
                # The sum at ``i`` covers samples ``i`` to ``i + length``: the
                # plateau's end is where the pulse starts.
                position = pulse_start(track, first + peak_end(means, top), length, 0.0)
                if position < track.base or position + length > track.end:
                    continue                # cut by the frequencies' start, as when listening begins in one
                tone = float(track.mean(position + 0.2 * length, position + 0.8 * length))
                if abs(tone - SYNC_HZ) <= FREE_TONE_HZ:
                    pulses = self.found[length]
                    if not pulses or position - pulses[-1][0] >= length:
                        pulses.append((position, tone))
                        new.append(position)
            self._next[length] = resume
            keep = track.end - KEEP_S * self.rate_hz
            pulses = self.found[length]
            while pulses and pulses[0][0] < keep:
                pulses.popleft()
            for position in new:
                chain = self._chain(length, position)
                if chain is not None:
                    chains.append(chain)
        return chains

    def _chain(self, length: int, latest: float) -> tuple[Mode, list[tuple[int, float]], float, float] | None:
        pulses = self.found[length]
        positions = [each[0] for each in pulses]
        tones = {each[0]: each[1] for each in pulses}
        for mode in self.modes:
            own = self.length(mode)
            if self.sought[own] != length or mode.name in SHARED:
                continue
            period = mode.line_ms * self.rate_hz / 1000
            tolerance = max(CHAIN_TOLERANCE * period, CHAIN_TOLERANCE_MS * self.rate_hz / 1000)
            chain = [(0, latest)]
            misses = 0
            at, line = latest, 0
            while len(chain) < CHAIN_SYNCS:
                step = None
                for lines in range(1, 2 + CHAIN_MISSES - misses):
                    target = at - lines * period
                    low = bisect_left(positions, target - tolerance)
                    high = bisect_right(positions, target + tolerance)
                    if low < high:
                        nearest = min(range(low, high), key=lambda index: abs(positions[index] - target))
                        step = (lines, positions[nearest])
                        break
                if step is None:
                    break
                misses += step[0] - 1
                line -= step[0]
                at = step[1]
                chain.append((line, at))
            if len(chain) < CHAIN_SYNCS:
                continue
            chain.reverse()
            lines = np.array([each[0] for each in chain], np.float64)
            times = np.array([each[1] for each in chain])
            slope, intercept = np.polyfit(lines, times, 1)
            if abs(slope / period - 1) > CHAIN_PERIOD:
                continue
            # A transmitter's pulses lie on its line; chance ones wander within the tolerance.
            residuals = (times - (intercept + slope * lines)) / self.rate_hz * 1000
            if math.sqrt(float(np.mean(residuals ** 2))) > OUTLIER_MS:
                continue
            # A transmitter's pulses share one tone; noise's chance ones do not.
            heard = np.array([tones[each[1]] for each in chain])
            middle = float(np.median(heard))
            if np.count_nonzero(np.abs(heard - middle) > CHAIN_TONE_HZ) > CHAIN_MISSES:
                continue
            if self._shorter(positions, times, slope, tolerance):
                continue
            first = chain[0][0]
            # Placed by their trailing edge, sought at ``length``: they start ``length - own`` later.
            return mode, [(each[0] - first, each[1] + length - own) for each in chain], float(slope), \
                middle - SYNC_HZ
        return None


    @staticmethod
    def _shorter(positions: list[int], times: np.ndarray, period: float, tolerance: float) -> bool:
        """Whether the chain's pulses are every second or third of a shorter
        line's (Robot 24's line is three of the black-and-white 8's, two of
        Robot 12's): pulses within most of its lines at a half or a third
        of them, where its own mode has none."""
        for parts in SHORTER_PARTS:
            held = sought = 0
            for start in times[:-1]:
                for part in range(1, parts):
                    target = start + part * period / parts
                    sought += 1
                    if bisect_left(positions, target - tolerance) < bisect_right(positions, target + tolerance):
                        held += 1
            if held > sought / 2:
                return True
        return False


class Reception:
    """An image being received (module docstring, steps 4 to 6): its
    pulses, the fit of its lines, its tuning's error and its rows."""

    def __init__(self, mode: Mode, found: str, rate_hz: float, tuning_hz: float, first_sync: float,
                 syncs: Sequence[tuple[int, float]] = (), period: float | None = None, delay: int = 0) -> None:
        self.mode = mode
        self.delay = delay                        # the frequencies' lag behind the audio
        self.rate_hz = rate_hz
        self.ms = rate_hz / 1000
        self.nominal = mode.line_ms * self.ms
        self.length = round(mode.sync_ms * self.ms)
        self.image = Image(mode, found, np.zeros((mode.height, mode.width, 3), np.uint8), tuning_hz=tuning_hz)
        self._predicted = first_sync              # where line 0's pulse is expected without any found
        self._syncs: list[tuple[int, float]] = list(syncs)
        self._tones: deque[float] = deque(maxlen=TUNING_SYNCS)
        self._tuning = tuning_hz
        self._period = period or self.nominal
        self._start = first_sync
        self._fit()
        self.next_sync = (self._syncs[-1][0] + 1) if self._syncs else 0
        self.next_line = 0
        self.missed = 0
        self.last_with_sync = self._syncs[-1][0] if self._syncs else -1
        self._off: float | None = None            # how far off the fit a lone pulse after lost audio was
        self._chroma: list[tuple[np.ndarray, np.ndarray | None, str | None]] = []     # Robot 36: Y, C, kind
        self.done = False

    # The fit of the pulses.

    def _fit(self) -> None:
        """The line's period and the image's start: with fewer than
        ``SEARCH_LOCKED`` pulses, the period known so far and the start
        that the pulses give at their median; then the least squares, the
        pulses too far from it set aside, a period off by more than
        ``FIT_PERIOD`` refused."""
        self._fit_lines()
        self.image.start = self.origin(0) - self.delay

    def _fit_lines(self) -> None:
        if not self._syncs:
            self._start = self._predicted
            return
        lines = np.array([each[0] for each in self._syncs], np.float64)
        times = np.array([each[1] for each in self._syncs])
        if len(self._syncs) >= SEARCH_LOCKED:
            slope, intercept = np.polyfit(lines, times, 1)
            kept = np.abs(times - (intercept + slope * lines)) <= OUTLIER_MS * self.ms
            if SEARCH_LOCKED <= kept.sum() < len(kept):
                slope, intercept = np.polyfit(lines[kept], times[kept], 1)
            if kept.sum() >= SEARCH_LOCKED and abs(slope / self.nominal - 1) <= FIT_PERIOD:
                self._period, self._start = float(slope), float(intercept)
                return
        self._start = float(np.median(times - lines * self._period))

    def sync_at(self, line: int) -> float:
        """Where the fit puts line ``line``'s pulse."""
        return self._start + line * self._period

    def origin(self, line: int) -> float:
        """Where line ``line`` starts."""
        return self.sync_at(line) - self.mode.sync_at_ms * self.ms * self._period / self.nominal

    def _window(self) -> int:
        if len(self._syncs) >= SEARCH_LOCKED:
            return round(max(SEARCH_MS * self.ms, SEARCH * self.nominal))
        return round(max(SEARCH_FIRST_MS * self.ms, SEARCH_FIRST * self.nominal))

    # Each step, as far as the frequencies reach.

    def step(self, track: FrequencyTrack) -> bool:
        """Seek a pulse or decode a line, if the frequencies reach it;
        whether anything was done."""
        if self.done:
            return False
        if self.next_sync < self.mode.lines and self.next_line >= self.next_sync - 1:
            window = self._window()
            centre = round(self.sync_at(self.next_sync))
            latest = self.sync_at(self.last_with_sync) if self._syncs else self.origin(0)
            lost = track.lost(latest, centre) > 0
            if lost:
                window = max(window, round(min(LOST_MS * self.ms, LOST * self.nominal)))
            low, high = centre - window, centre + window + self.length + 2
            if high > track.end:
                return False
            if low >= track.base:
                self._seek(track, low, high, lost)
            self.next_sync += 1
            return True
        if self.next_line < self.mode.lines:
            end = self.origin(self.next_line) + self._period + 2
            if self.next_line < self.next_sync - 1 or end <= track.end:
                origin = self.origin(self.next_line)
                if origin >= track.base:
                    self._decode(track, self.next_line)
                    # The line's silent audio, which reads exactly SILENT_HZ, but what was lost.
                    first, last = round(origin), min(round(origin + self._period), track.end)
                    lost = track.lost(first, last)
                    silent = np.count_nonzero(track.span(first, last) == SILENT_HZ)
                    self.image.lost_s += lost / self.rate_hz
                    self.image.muted_s += max(0.0, silent - lost) / self.rate_hz
                self.next_line += 1
                if self.next_line == self.mode.lines:
                    self._finish(True)
                return True
        return False

    def _seek(self, track: FrequencyTrack, low: int, high: int, lost: bool) -> None:
        """Seek line ``next_sync``'s pulse from ``low`` to ``high``. After
        ``lost`` audio, whose length the clock may have told, some tens of
        milliseconds off, two must lie as far from the fit: the pulses
        before the loss then move by as much, and the fit goes on."""
        line = self.next_sync
        pulse = self._pulse(track, low, high)
        if pulse is not None and lost:
            off = pulse[0] - self.sync_at(line)
            before, self._off = self._off, off
            if before is None:
                return                          # the next one tells
            if abs(off - before) > OUTLIER_MS * self.ms:
                pulse = None
            else:
                self._off = None
                move = (off + before) / 2
                self._syncs = [(each, position + move) for each, position in self._syncs]
        if pulse is not None:
            position, tone = pulse
            self._syncs.append((line, position))
            self._tones.append(tone - SYNC_HZ)
            self._tuning = float(np.median(self._tones))
            self._fit()
            self.missed = 0
            self.last_with_sync = line
            return
        self.missed += 1
        if self.missed >= MISSED_LINES:
            self._finish(False)

    def _pulse(self, track: FrequencyTrack, low: int, high: int) -> tuple[float, float] | None:
        """The pulse from ``low`` to ``high``, if any: where it starts and
        its mean frequency."""
        means = sync_sums(track.span(low, high), self.length, self._tuning)
        top = int(np.argmax(means))
        if means[top] < SYNC_PEAK:
            return None
        position = pulse_start(track, low + peak_end(means, top), self.length, self._tuning)
        tone = float(track.mean(position + 0.2 * self.length, position + 0.8 * self.length))
        return (position, tone) if abs(tone - SYNC_HZ - self._tuning) <= SYNC_TONE_HZ else None

    def _finish(self, complete: bool) -> None:
        self.done = True
        self.image.complete = complete
        if not complete:
            rows = (self.last_with_sync + 1) * self.mode.rows_per_line
            self.image.rows = min(self.image.rows, max(rows, 0))
        self.image.tuning_hz = self._tuning
        self.image.clock_error = self._period / self.nominal - 1

    # The lines.

    def _values(self, track: FrequencyTrack, origin: float, scan: Scan, width: int) -> np.ndarray:
        scale = self._period / self.nominal * self.ms
        edges = origin + (scan.offset_ms + scan.duration_ms * np.arange(width + 1) / width) * scale
        means = np.diff(track.integral(edges)) / np.diff(edges)
        return (means - BLACK_HZ - self._tuning) * (255.0 / (WHITE_HZ - BLACK_HZ))

    def _decode(self, track: FrequencyTrack, line: int) -> None:
        mode = self.mode
        origin = self.origin(line)
        values = {scan.component: self._values(track, origin, scan, mode.width) for scan in mode.scans}
        pixels = self.image.pixels
        rows = mode.rows_per_line
        if "Y1" in values:
            pixels[2 * line] = ycbcr_to_rgb(values["Y"], values["Cb"], values["Cr"])
            pixels[2 * line + 1] = ycbcr_to_rgb(values["Y1"], values["Cb"], values["Cr"])
            self.image.rows = 2 * line + 2
        elif mode.separator_ms is not None:
            scale = self._period / self.nominal * self.ms
            separator = float(track.mean(origin + (mode.separator_ms + 0.5) * scale,
                                         origin + (mode.separator_ms + mode.separator_len_ms - 0.5) * scale))
            kind = "Cr" if separator - self._tuning < LEADER_HZ else "Cb"
            while len(self._chroma) < line:
                self._chroma.append((np.full(mode.width, 16.0), None, None))     # a line missed
            self._chroma.append((values["Y"], values["C"], kind))
            self._robot36_row(line - 1)
            self._robot36_row(line)
        else:
            if mode.colours == "rgb":
                row = np.clip(np.round(np.stack((values["R"], values["G"], values["B"]), axis=-1)), 0, 255)
            elif mode.colours == "grey":
                row = np.repeat(np.clip(np.round(values["L"]), 0, 255)[:, np.newaxis], 3, axis=1)
            else:
                row = ycbcr_to_rgb(values["Y"], values["Cb"], values["Cr"])
            # A line drawn on as many rows as it stands for (Robot 24's two).
            pixels[rows * line:rows * (line + 1)] = row.astype(np.uint8)
            self.image.rows = rows * (line + 1)

    def _robot36_row(self, row: int) -> None:
        """Robot 12's or 36's row ``row``: its own chrominance and the other kind
        from the neighbour that carries it, the next one first."""
        if row < 0 or row >= len(self._chroma):
            return
        luminance, own, kind = self._chroma[row]
        chroma = {"Cr": np.full(self.mode.width, 128.0), "Cb": np.full(self.mode.width, 128.0)}
        for neighbour in (row - 1, row + 1, row):
            if 0 <= neighbour < len(self._chroma):
                _, values, which = self._chroma[neighbour]
                if which is not None and values is not None:
                    chroma[which] = values
        if kind is not None and own is not None:
            chroma[kind] = own
        self.image.pixels[row] = ycbcr_to_rgb(luminance, chroma["Cb"], chroma["Cr"])
        self.image.rows = max(self.image.rows, row + 1)

    def last_pulse_end(self) -> float:
        """Where the image's latest pulse ends, or its last line once
        complete: the pulses before belong to it."""
        if self.image.complete:
            return self.origin(self.mode.lines)
        return self.sync_at(max(self.last_with_sync, 0)) + self.length

    def end(self) -> None:
        """End the image before its last line: a new one starts."""
        if not self.done:
            self._finish(False)


class FskReader:
    """The FSK ID (module docstring, step 7): ``read`` tries the positions
    of a start bit from ``next`` on, as far as the frequencies reach, and
    returns the first call sign read whole, with its start bit's
    position."""

    WAIT = object()

    def __init__(self, rate_hz: float) -> None:
        self.rate_hz = rate_hz
        ms = rate_hz / 1000.0
        self._ms = ms
        self._step = max(1, round(VIS_STEP_MS * ms))
        self._best = round(FSK_BEST_MS * ms)
        self._bit = FSK_BIT_MS * ms
        low, high = FSK_GUARD_MS
        edges = np.linspace(low, high, FSK_GUARD_PARTS + 1) * ms
        self._guard = (edges[:-1], edges[1:])
        slots = np.arange(7) * FSK_BIT_MS
        self._head = ((slots + FSK_EDGE_MS) * ms, (slots + FSK_BIT_MS - FSK_EDGE_MS) * ms)
        self.before = math.ceil(-low * ms)
        self.after = math.ceil(7 * self._bit)
        self.next = 0

    def read(self, track: FrequencyTrack) -> tuple[int, str] | None:
        first = max(self.next, track.base + self.before)
        last = track.end - self.after             # the last position whose start and first symbol are kept
        if last < first:
            return None
        positions = np.arange(first, last + 1, self._step, dtype=np.float64)
        scores, tunings, lsb_first = self._try(track, positions)
        passing = np.flatnonzero(np.isfinite(scores))
        if not len(passing):
            self.next = int(positions[-1]) + self._step
            return None
        found = passing[0]
        if positions[found] + self._best > last:
            self.next = int(positions[found])
            return None
        near = passing[positions[passing] <= positions[found] + self._best]
        best = near[np.argmin(scores[near])]
        position = int(positions[best])
        message = self._message(track, position, float(tunings[best]), bool(lsb_first[best]))
        if message is self.WAIT:
            self.next = int(positions[found])
            return None
        if message is None:
            self.next = position + self._step
            return None
        text, symbols = message
        self.next = position + math.ceil((1 + 6 * symbols) * self._bit)
        return position, text

    def _try(self, track: FrequencyTrack, positions: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Each position's score (the guard's and the first symbol's mean
        squared error, infinite where any fails), tuning's error and the
        bits' order that reads the first symbol as the start marker."""
        scores = np.full(len(positions), np.inf)
        tuning = np.zeros(len(positions))
        lsb_first = np.zeros(len(positions), bool)
        # First the guard's mean and the start bit's, which noise seldom passes.
        guard = track.mean(positions + self._guard[0][0], positions + self._guard[1][-1])
        start = track.mean(positions + self._head[0][0], positions + self._head[1][0])
        near = np.flatnonzero((np.abs(guard - FSK_ZERO_HZ) <= TUNING_LIMIT_HZ)
                              & (np.abs(start - guard + FSK_ZERO_HZ - FSK_ONE_HZ) <= FSK_TONE_HZ))
        if not len(near):
            return scores, tuning, lsb_first
        at = positions[near, np.newaxis]
        parts = track.mean(at + self._guard[0], at + self._guard[1])
        guard = parts.mean(axis=1)
        heard = guard - FSK_ZERO_HZ
        slots = track.mean(at + self._head[0], at + self._head[1]) - heard[:, np.newaxis]
        ok = (np.abs(heard) <= TUNING_LIMIT_HZ) & (np.max(np.abs(parts - guard[:, np.newaxis]), axis=1)
                                                   <= FSK_SPREAD_HZ)
        ok &= np.abs(slots[:, 0] - FSK_ONE_HZ) <= FSK_TONE_HZ
        bits = slots[:, 1:]
        ones = bits < (FSK_ONE_HZ + FSK_ZERO_HZ) / 2
        expected = np.where(ones, FSK_ONE_HZ, FSK_ZERO_HZ)
        ok &= np.all(np.abs(bits - expected) <= FSK_TONE_HZ, axis=1)
        msb = (ones * (1 << np.arange(5, -1, -1))).sum(axis=1)
        lsb = (ones * (1 << np.arange(6))).sum(axis=1)
        ok &= (msb == FSK_START) | (lsb == FSK_START)
        error = (np.sum((bits - expected) ** 2, axis=1) + (slots[:, 0] - FSK_ONE_HZ) ** 2
                 + np.sum((parts - guard[:, np.newaxis]) ** 2, axis=1))
        scores[near] = np.where(ok, error, np.inf)
        tuning[near] = heard
        lsb_first[near] = msb != FSK_START
        return scores, tuning, lsb_first

    def _message(self, track: FrequencyTrack, position: int, tuning: float, lsb_first: bool) -> object:
        """The call sign after the start marker and the symbols it took:
        characters until the end marker, then their checksum; None where a
        bit is off its tone, the checksum fails or the call sign runs
        too long, ``WAIT`` where the frequencies do not reach it yet."""
        weights = 1 << (np.arange(6) if lsb_first else np.arange(5, -1, -1))
        characters: list[int] = []
        symbol = 1
        while True:
            first = position + (1 + 6 * symbol) * self._bit
            if first + 6 * self._bit > track.end:
                return self.WAIT
            starts = first + np.arange(6) * self._bit
            bits = track.mean(starts + FSK_EDGE_MS * self._ms, starts + self._bit - FSK_EDGE_MS * self._ms) - tuning
            ones = bits < (FSK_ONE_HZ + FSK_ZERO_HZ) / 2
            if np.any(np.abs(bits - np.where(ones, FSK_ONE_HZ, FSK_ZERO_HZ)) > FSK_TONE_HZ):
                return None
            value = int((ones * weights).sum())
            symbol += 1
            if characters and characters[-1] == FSK_END:
                checksum = 0
                for character in characters[:-1]:
                    checksum ^= character
                text = "".join(chr(character + 0x20) for character in characters[:-1]).strip()
                return (text, symbol) if checksum == value and text else None
            characters.append(value)
            if len(characters) > FSK_LONGEST + 1:
                return None


class SstvDecoder:
    """Images from the VFO's audio at 12 kHz, and their FSK IDs (module
    docstring). ``mode``,
    a mode's name, imposes it: a VIS then starts an image in that mode
    whatever its code says, and the pulses seek that mode alone."""

    def __init__(self, rate_hz: float = AUDIO_RATE_HZ, mode: str | None = None) -> None:
        if rate_hz != AUDIO_RATE_HZ:
            raise ValueError(f"SSTV is decoded at {AUDIO_RATE_HZ:g} Hz, not {rate_hz:g}")
        if mode is not None and mode not in BY_NAME:
            raise ValueError(f"no SSTV mode {mode}")
        self.rate_hz = rate_hz
        self.forced = BY_NAME[mode] if mode is not None else None
        self.track = FrequencyTrack(rate_hz)
        self._vis = VisReader(rate_hz)
        self._syncs = SyncFinder(rate_hz, [self.forced] if self.forced else MODES)
        self._fsk = FskReader(rate_hz)
        self._reception: Reception | None = None
        self._latest: Image | None = None   # the latest image ended
        self._latest_end = 0.0
        self._searched = 0                  # where the VIS and the pulses were last sought
        self.identified: list[Image] = []   # the images ended before, whose FSK ID the latest block gave

    @property
    def receiving(self) -> Image | None:
        """The image being received, if any."""
        return self._reception.image if self._reception is not None else None

    def process(self, audio: np.ndarray, lost: int = 0) -> list[Image]:
        """The images that ended within ``audio``, continuing the previous
        blocks; their positions in the audio's samples since the start.
        ``lost`` samples missing before it count among them: silence is
        heard in their place, so that the lines after them keep theirs."""
        ended: list[Image] = []
        self.identified = []
        step = round(LOST_STEP_S * self.rate_hz)
        for start in range(0, lost, step):
            self.track.lose(min(step, lost - start))
            self._hear(ended)
        self.track.add(audio)
        self._hear(ended)
        return ended

    def _hear(self, ended: list[Image]) -> None:
        """Decode as far as the frequencies reach, the images that end added
        to ``ended``."""
        if self.track.end - self._searched < SEARCH_EVERY_S * self.rate_hz:
            self._run(ended)
            return
        self._searched = self.track.end
        while True:
            vis = self._vis.read(self.track)
            if vis is None:
                break
            position, mode, tuning, vis_ms = vis
            # The frequencies before the VIS are decoded first.
            self._run(ended, until=position)
            self._close(ended)
            mode = self.forced or mode
            ms = self.rate_hz / 1000
            first_sync = position + (vis_ms + mode.lead_ms + mode.sync_at_ms) * ms
            self._reception = Reception(mode, "VIS", self.rate_hz, tuning, first_sync, delay=self.track.delay)
            self._syncs.clear(position + vis_ms * ms)
        self._run(ended)
        chains = self._syncs.update(self.track)
        if self._reception is None and chains:
            mode, pulses, period, tuning = chains[0]
            self._reception = Reception(mode, "sync", self.rate_hz, tuning, pulses[0][1], pulses, period,
                                        self.track.delay)
            self._run(ended)
        while (heard := self._fsk.read(self.track)) is not None:
            self._identify(*heard, ended)

    def finish(self) -> list[Image]:
        """End the image being received, if any, cut short: the audio
        stops here. The image that ended, if a row came."""
        ended: list[Image] = []
        self._close(ended)
        return ended

    def _identify(self, position: int, call_sign: str, ended: list[Image]) -> None:
        """An FSK ID read: the image being received takes it, or else the
        latest that ended, if it ended at most ``FSK_WITHIN_S`` before."""
        if self._reception is not None:
            self._reception.image.fsk_id = call_sign
            return
        image = self._latest
        if image is None or not 0 <= position - self._latest_end <= FSK_WITHIN_S * self.rate_hz:
            return
        image.fsk_id = call_sign
        if all(image is not each for each in ended):
            self.identified.append(image)

    def _run(self, ended: list[Image], until: float | None = None) -> None:
        reception = self._reception
        while reception is not None and reception.step(self.track):
            if until is not None and reception.next_line < reception.mode.lines \
                    and reception.origin(reception.next_line) >= until:
                break
        if reception is not None and reception.done:
            self._close(ended)

    def _close(self, ended: list[Image]) -> None:
        reception = self._reception
        if reception is None:
            return
        reception.end()
        self._reception = None
        if reception.image.rows:
            ended.append(reception.image)
            self._latest, self._latest_end = reception.image, reception.last_pulse_end()
        self._syncs.clear(reception.last_pulse_end())


# The writer (module docstring, The writer): an image into SSTV's audio.

HEADER_LEADER_MS = 300.0            # the calibration header: a leader, a break and a leader, before the VIS
HEADER_BREAK_MS = 10.0
SEPARATOR_HZ = (BLACK_HZ, WHITE_HZ)  # Robot's separators: R-Y's line, B-Y's
ROBOT_PORCH_HZ = 1900.0             # Robot's porch after a separator
FSK_GUARD_SENT_MS = 100.0           # the FSK ID's guard, before its start bit


def rgb_to_ycbcr(rgb: np.ndarray) -> np.ndarray:
    """RGB from 0 to 255 into ITU-R BT.601's YCbCr, Y from 16 to 235 and
    Cb and Cr from 16 to 240, by its published coefficients, the inverse
    of ``ycbcr_to_rgb``; the last axis holds Y, Cb and Cr."""
    weights = np.array([[65.738, 129.057, 25.064], [-37.945, -74.494, 112.439], [112.439, -94.154, -18.285]])
    return np.asarray(rgb, np.float64) @ weights.T / 256.0 + np.array([16.0, 128.0, 128.0])


class _Tones:
    """The audio's tones, each a frequency held for a time, in order."""

    def __init__(self) -> None:
        self._hz: list[np.ndarray] = []
        self._ms: list[np.ndarray] = []

    def add(self, hz: float | np.ndarray, ms: float | np.ndarray) -> None:
        hz, ms = np.broadcast_arrays(np.asarray(hz, np.float64), np.asarray(ms, np.float64))
        self._hz.append(hz.ravel())
        self._ms.append(ms.ravel())

    def audio(self, rate_hz: float) -> np.ndarray:
        """The tones as audio at ``rate_hz``, continuous in phase: each
        sample's phase is the integral of the frequency up to its time,
        whatever the tones' edges between samples."""
        hz = np.concatenate(self._hz)
        seconds = np.concatenate(self._ms) / 1000.0
        edges = np.concatenate(([0.0], np.cumsum(seconds)))
        cycles = np.concatenate(([0.0], np.cumsum(hz * seconds)))
        times = np.arange(math.floor(edges[-1] * rate_hz)) / rate_hz
        tone = np.clip(np.searchsorted(edges, times, side="right") - 1, 0, len(hz) - 1)
        phase = cycles[tone] + hz[tone] * (times - edges[tone])
        return np.sin(2 * np.pi * np.mod(phase, 1.0)).astype(np.float32)


def _vis(code: int, tones: _Tones) -> None:
    """The calibration header and the VIS code: seven bits and an even
    parity bit, or MMSSTV's two bytes, each holding its parity, least
    significant bit first, between the start and stop bits."""
    tones.add(LEADER_HZ, HEADER_LEADER_MS)
    tones.add(SYNC_HZ, HEADER_BREAK_MS)
    tones.add(LEADER_HZ, HEADER_LEADER_MS)
    if code > 0xFF:
        bits = [(code >> bit) & 1 for bit in range(16)]
    else:
        bits = [(code >> bit) & 1 for bit in range(7)]
        bits.append(sum(bits) % 2)
    tones.add(SYNC_HZ, VIS_SLOT_MS)
    tones.add([ONE_HZ if bit else ZERO_HZ for bit in bits], VIS_SLOT_MS)
    tones.add(SYNC_HZ, VIS_SLOT_MS)


def _level_hz(values: np.ndarray) -> np.ndarray:
    return BLACK_HZ + (WHITE_HZ - BLACK_HZ) * np.clip(values, 0.0, 255.0) / 255.0


def _components(mode: Mode, pixels: np.ndarray, line: int) -> dict[str, np.ndarray]:
    """The values that ``line`` sends of each of its scans' components, a
    row each, from 0 to 255: RGB's, the luminance (L) of the
    black-and-white modes, or YCbCr's: a mode of two rows a line sends
    their chrominance's mean, and Y for its first and Y1 for its second,
    Robot 24 their mean; Robot 12 and 36 its row pair's R-Y on even lines
    and B-Y on odd ones (C); the others, each row's own."""
    components = {scan.component for scan in mode.scans}
    if mode.colours == "rgb":
        row = pixels[line].astype(np.float64)
        return {"R": row[:, 0], "G": row[:, 1], "B": row[:, 2]}
    if mode.colours == "grey":
        return {"L": pixels[line].astype(np.float64) @ np.array([0.299, 0.587, 0.114])}
    if mode.rows_per_line == 2:
        pair = rgb_to_ycbcr(pixels[2 * line:2 * line + 2])
        mean = pair.mean(axis=0)
        if "Y1" in components:
            return {"Y": pair[0, :, 0], "Cr": mean[:, 2], "Cb": mean[:, 1], "Y1": pair[1, :, 0]}
        return {"Y": mean[:, 0], "Cr": mean[:, 2], "Cb": mean[:, 1]}
    row = rgb_to_ycbcr(pixels[line])
    if "C" in components:
        first = line // 2 * 2
        mean = rgb_to_ycbcr(pixels[first:first + 2]).mean(axis=0)
        return {"Y": row[:, 0], "C": mean[:, 2] if line % 2 == 0 else mean[:, 1]}
    return {"Y": row[:, 0], "Cr": row[:, 2], "Cb": row[:, 1]}


def _line(mode: Mode, pixels: np.ndarray, line: int, tones: _Tones) -> None:
    """One line: its sync pulse, its scans and, between them, the porches
    at 1500 Hz, or Robot's separators, 1500 Hz before R-Y and 2300 Hz
    before B-Y, each followed by its porch, filling the line to its
    length."""
    values = _components(mode, pixels, line)
    parts: list[tuple[float, float, float | np.ndarray]] = [(mode.sync_at_ms, mode.sync_ms, SYNC_HZ)]
    parts += [(scan.offset_ms, scan.duration_ms, _level_hz(values[scan.component])) for scan in mode.scans]
    parts.sort(key=lambda part: part[0])
    separators = 0
    at = 0.0
    for offset, duration, hz in [*parts, (mode.line_ms, 0.0, 0.0)]:
        gap = offset - at
        if gap < -1e-9:
            raise ValueError(f"{mode.name}: its line's parts overlap at {offset} ms")
        if gap > 1e-9:
            if mode.family == "Robot" and at > mode.sync_ms and duration:
                # Between two scans: the separator, then its porch.
                kind = line % 2 if mode.separator_ms is not None else separators
                separator = min(mode.separator_len_ms, gap)
                tones.add(SEPARATOR_HZ[kind], separator)
                if gap > separator:
                    tones.add(ROBOT_PORCH_HZ if mode.separator_ms is not None or kind == 0 else BLACK_HZ,
                              gap - separator)
                separators += 1
            else:
                tones.add(BLACK_HZ, gap)
        if duration:
            if isinstance(hz, np.ndarray):
                tones.add(hz, duration / len(hz))
            else:
                tones.add(hz, duration)
        at = offset + duration


def fsk_id_tones(call_sign: str, tones: _Tones) -> None:
    """MMSSTV's FSK ID (module docstring, step 7): the guard, the start
    bit, then the start marker, the call sign's characters, the end marker
    and their checksum, six bits each, the least significant first as
    MMSSTV sends them."""
    check_fsk_id(call_sign)
    characters = [ord(character) - 0x20 for character in call_sign]
    checksum = 0
    for character in characters:
        checksum ^= character
    tones.add(FSK_ZERO_HZ, FSK_GUARD_SENT_MS)
    tones.add(FSK_ONE_HZ, FSK_BIT_MS)
    for symbol in (FSK_START, *characters, FSK_END, checksum):
        tones.add([FSK_ONE_HZ if symbol >> bit & 1 else FSK_ZERO_HZ for bit in range(6)], FSK_BIT_MS)


def check_fsk_id(call_sign: str) -> None:
    """Raises ValueError unless ``call_sign`` is what an FSK ID carries: 1
    to ``FSK_LONGEST`` characters from space to underscore, ASCII's upper
    case, not all spaces."""
    if not (0 < len(call_sign) <= FSK_LONGEST and call_sign.strip()
            and all(0x20 <= ord(character) < 0x60 for character in call_sign)):
        raise ValueError(f"an FSK ID holds 1 to {FSK_LONGEST} characters of ASCII's upper case")


def encode(pixels: np.ndarray, mode: Mode, fsk_id: str | None = None,
           rate_hz: float = AUDIO_RATE_HZ) -> np.ndarray:
    """``pixels``, the mode's rows and columns in RGB from 0 to 255, as
    SSTV's audio at ``rate_hz``: the calibration header and the VIS code,
    Scottie's first sync pulse, the lines and, after them, ``fsk_id`` as
    an FSK ID, continuous in phase and at full scale."""
    pixels = np.asarray(pixels)
    if pixels.shape != (mode.height, mode.width, 3):
        raise ValueError(f"{mode.name} sends {mode.width} by {mode.height} pixels, not {pixels.shape}")
    if fsk_id is not None:
        check_fsk_id(fsk_id)
    tones = _Tones()
    _vis(mode.vis, tones)
    if mode.lead_ms:
        tones.add(SYNC_HZ, mode.lead_ms)
    for line in range(mode.lines):
        _line(mode, pixels, line, tones)
    if fsk_id is not None:
        fsk_id_tones(fsk_id, tones)
    return tones.audio(rate_hz)
