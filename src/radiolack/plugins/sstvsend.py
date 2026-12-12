"""SSTV's transmit function, Send an image (docs/design/plugins.md, Sending
an image, greyed; outputs-and-transmit.md, Inventory), built behind the
gate and never reached while it is shut: Radiolack does not transmit.

``send`` makes an image's audio, the station's call sign over the image
(``caption``) and in its FSK ID, in the mode that its settings name
(``sstv.encode``), and hands it to ``transmit.request``, which refuses it;
it refuses first itself while the function is off, without the station's
call sign, or at a frequency outside the licence's bands
(``licensed``, the band plan's amateur bands that the station names, as
``transmit.check`` reads them). The audio's way to a transmitter, an SSB or FM
modulator, comes with the VFO's voice transmission. Nothing calls it: the
interface shows the function greyed, and the protocol's ``transmit``
command, which would turn it on, is refused (``transmit.configure``).

Its settings (``Settings``) keep their defaults, which ship without
anything personal: the function off and Robot 36, the ISS's mode; no
setting, file or client changes them while transmission is off, and the
store neither reads nor writes them. The image chosen is fitted to the
mode's picture, its centre kept (``fit``).

The call sign is drawn in a font of this module's own, five pixels by
seven, upper-case letters, digits, the slash and the hyphen (``FONT``),
each glyph drawn here for Radiolack, none copied from an existing font
or another program, white on a black box in the picture's top left
corner, as large as the picture's height allows.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .. import transmit
from ..bandplan import BandPlan
from . import sstv

ID = "image"                    # the function's id, in the plugin's declaration
PLUGIN_ID = "sstv"
TEXT_HEIGHT = 1 / 9             # the call sign's height, of the picture's, at most

FONT = {
    "0": (".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."),
    "1": ("..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."),
    "2": (".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"),
    "3": ("####.", "....#", "....#", ".###.", "....#", "....#", "####."),
    "4": ("...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."),
    "5": ("#####", "#....", "####.", "....#", "....#", "#...#", ".###."),
    "6": ("..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."),
    "7": ("#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."),
    "8": (".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."),
    "9": (".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."),
    "A": ("..#..", ".#.#.", "#...#", "#...#", "#####", "#...#", "#...#"),
    "B": ("####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."),
    "C": (".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."),
    "D": ("###..", "#..#.", "#...#", "#...#", "#...#", "#..#.", "###.."),
    "E": ("#####", "#....", "#....", "####.", "#....", "#....", "#####"),
    "F": ("#####", "#....", "#....", "####.", "#....", "#....", "#...."),
    "G": (".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".####"),
    "H": ("#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "I": (".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."),
    "J": ("..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."),
    "K": ("#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"),
    "L": ("#....", "#....", "#....", "#....", "#....", "#....", "#####"),
    "M": ("#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"),
    "N": ("#...#", "#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#"),
    "O": (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "P": ("####.", "#...#", "#...#", "####.", "#....", "#....", "#...."),
    "Q": (".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"),
    "R": ("####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"),
    "S": (".####", "#....", "#....", ".###.", "....#", "....#", "####."),
    "T": ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    "U": ("#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "V": ("#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."),
    "W": ("#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"),
    "X": ("#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"),
    "Y": ("#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."),
    "Z": ("#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"),
    "/": ("....#", "....#", "...#.", "..#..", ".#...", "#....", "#...."),
    "-": (".....", ".....", ".....", "#####", ".....", ".....", "....."),
}
GLYPH_WIDTH, GLYPH_HEIGHT = 5, 7


@dataclass(frozen=True)
class Settings:
    """The function's settings (module docstring): its switch and the
    mode that it sends in."""

    on: bool = False
    mode: str = "Robot 36"

    def __post_init__(self) -> None:
        if self.mode not in sstv.BY_NAME:
            raise ValueError(f"no SSTV mode {self.mode}")


SETTINGS = Settings()           # the defaults: off and Robot 36; never read from a file


def check_call_sign(call_sign: str) -> None:
    """Raises ValueError unless ``call_sign`` is drawn by ``FONT`` and
    fits an FSK ID."""
    sstv.check_fsk_id(call_sign)
    if not all(character in FONT for character in call_sign):
        raise ValueError("a call sign holds upper-case letters, digits, slashes and hyphens")


def fit(pixels: np.ndarray, width: int, height: int) -> np.ndarray:
    """``pixels``, rows and columns in RGB, scaled to cover ``width`` by
    ``height`` pixels, each the mean of those it covers or the nearest
    where it enlarges, and cut to them about its centre."""
    pixels = np.asarray(pixels)
    if pixels.ndim != 3 or pixels.shape[2] != 3 or not pixels.shape[0] or not pixels.shape[1]:
        raise ValueError("an image is rows and columns of RGB pixels")
    rows, columns = pixels.shape[:2]
    scale = max(width / columns, height / rows)
    covered_rows, covered_columns = min(rows, round(height / scale)), min(columns, round(width / scale))
    top, left = (rows - covered_rows) // 2, (columns - covered_columns) // 2
    picture = pixels[top:top + covered_rows, left:left + covered_columns].astype(np.float64)
    return np.clip(np.round(_resample(_resample(picture, height, 0), width, 1)), 0, 255).astype(np.uint8)


def _resample(values: np.ndarray, size: int, axis: int) -> np.ndarray:
    """``values`` along ``axis`` as ``size`` cells, each the mean of the
    values it covers, or the nearest one's where they are fewer."""
    count = values.shape[axis]
    if count <= size:
        nearest = np.minimum(((np.arange(size) + 0.5) * count / size).astype(int), count - 1)
        return np.take(values, nearest, axis=axis)
    edges = np.round(np.arange(size + 1) * count / size).astype(int)
    sums = np.add.reduceat(values, edges[:-1], axis=axis)
    shape = [1] * values.ndim
    shape[axis] = size
    return sums / np.diff(edges).reshape(shape)


def caption(pixels: np.ndarray, call_sign: str) -> np.ndarray:
    """A copy of ``pixels`` with ``call_sign`` in white on a black box in
    its top left corner, each of the font's pixels a square as large as
    ``TEXT_HEIGHT`` of the picture and its width allow."""
    check_call_sign(call_sign)
    picture = np.array(pixels, np.uint8)
    height, width = picture.shape[:2]
    columns = len(call_sign) * (GLYPH_WIDTH + 1) + 1        # a pixel of box between letters and at each end
    size = max(1, min(round(height * TEXT_HEIGHT) // (GLYPH_HEIGHT + 2), (width - 2) // columns))
    margin = size
    box_height, box_width = (GLYPH_HEIGHT + 2) * size, columns * size
    picture[margin:margin + box_height, margin:margin + box_width] = 0
    for index, character in enumerate(call_sign):
        glyph = np.array([[cell == "#" for cell in row] for row in FONT[character]])
        cells = np.kron(glyph, np.ones((size, size), bool))
        top, left = margin + size, margin + (1 + index * (GLYPH_WIDTH + 1)) * size
        picture[top:top + cells.shape[0], left:left + cells.shape[1]][cells] = 255
    return picture


def audio(pixels: np.ndarray, call_sign: str, settings: Settings = SETTINGS) -> np.ndarray:
    """The image's audio at 12 kHz: ``pixels`` fitted to the settings'
    mode, ``call_sign`` over it and in its FSK ID."""
    mode = sstv.BY_NAME[settings.mode]
    return sstv.encode(caption(fit(pixels, mode.width, mode.height), call_sign), mode, fsk_id=call_sign)


def licensed(station: transmit.Station, frequency_hz: float, plan: BandPlan) -> bool:
    """Whether ``frequency_hz`` lies within one of the station's bands."""
    bands = [band for band in (plan.amateur_band(short) for short in station.bands) if band is not None]
    return any(band.from_hz <= frequency_hz < band.to_hz for band in bands)


def send(radio: int, pixels: np.ndarray, frequency_hz: float, plan: BandPlan,
         station: transmit.Station = transmit.STATION, settings: Settings = SETTINGS) -> str:
    """Asks to send ``pixels`` from ``radio`` at ``frequency_hz`` (module
    docstring); returns why it may not: the function's own refusal, or
    ``transmit.request``'s."""
    if not settings.on:
        return "the function is off"
    if not station.call_sign:
        return "no call sign"
    try:
        check_call_sign(station.call_sign)
    except ValueError:
        return "the call sign is not one"
    if not licensed(station, frequency_hz, plan):
        return "its frequency lies outside the licence's bands"
    return transmit.request(ID, PLUGIN_ID, radio, audio(pixels, station.call_sign, settings).tobytes())
