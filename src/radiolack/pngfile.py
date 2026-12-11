"""PNG images written with the standard library alone (docs/design/plugins.md,
SSTV's images): an RGB image of 8 bits a colour, its rows unfiltered and
compressed by zlib, as the PNG specification (ISO/IEC 15948) lays them out:
the signature, then the IHDR, IDAT and IEND chunks, each with its CRC-32.
"""

from __future__ import annotations

import struct
import zlib

import numpy as np

SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_SIDE = 4096             # the widest and tallest image written
LEVEL = 6                   # zlib's compression level


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def encode(pixels: np.ndarray) -> bytes:
    """``pixels``, rows of RGB values from 0 to 255 (height, width, 3), as a
    PNG file's bytes. Raises ValueError for another shape, an empty image or
    one wider or taller than MAX_SIDE."""
    image = np.asarray(pixels)
    if image.ndim != 3 or image.shape[2] != 3 or not 0 < image.shape[0] <= MAX_SIDE \
            or not 0 < image.shape[1] <= MAX_SIDE:
        raise ValueError("an RGB image of 1 to 4096 pixels a side")
    height, width = image.shape[:2]
    rows = np.empty((height, 1 + 3 * width), np.uint8)
    rows[:, 0] = 0          # filter type None
    rows[:, 1:] = np.clip(image, 0, 255).astype(np.uint8).reshape(height, 3 * width)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)     # 8 bits, truecolour, no interlace
    return (SIGNATURE + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(rows.tobytes(), LEVEL))
            + _chunk(b"IEND", b""))
