"""DRM's AAC through libfaad2's DRM build, `libfaad_drm.so.2`, loaded with
ctypes (docs/design/later-milestones.md, section 6, pull request 4).

DRM sends AAC as ER AAC scalable frames of 960 samples (ES 201 980, 5.4),
each with a CRC over its side information that the library checks itself:
a frame reaches it as its CRC byte followed by its bytes. The library
always gives two channels of 16-bit samples, a mono broadcast in both;
with SBR, at twice the core's rate. Its first frame after opening gives no
sample, the decoder's delay.

The radiolack-drm package depends on libfaad2, which ships the library on
the four supported systems; without it, `Unavailable` names the package.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass

import numpy as np

LIBRARY = "libfaad_drm.so.2"
PACKAGE = "libfaad2"

RATES = {1: 12000, 3: 24000}
"""The SDC's AAC sampling rate codes that robustness modes A to D use, in
Hz (6.4.3.10); 48 kHz belongs to mode E."""

FRAMES = {12000: 5, 24000: 10}
"""AAC frames per audio super frame at each core rate, modes A to D (5.4.1)."""

CHANNELS = {(False, 0): 1, (False, 2): 2, (True, 0): 3, (True, 2): 4, (True, 1): 5}
"""libfaad's DRM channel setting (DRMCH_MONO, DRMCH_STEREO, DRMCH_SBR_MONO,
DRMCH_SBR_STEREO, DRMCH_SBR_PS_STEREO) from the SDC's SBR flag and audio
mode: parametric stereo exists only with SBR."""


class Unavailable(Exception):
    """libfaad_drm cannot serve: the message says why, for the state."""


class _FrameInfo(ctypes.Structure):
    """NeAACDecFrameInfo's first fields, the rest left as room for it."""
    _fields_ = [("bytesconsumed", ctypes.c_ulong), ("samples", ctypes.c_ulong), ("channels", ctypes.c_ubyte),
                ("error", ctypes.c_ubyte), ("samplerate", ctypes.c_ulong), ("rest", ctypes.c_ubyte * 256)]


def load(name: str = LIBRARY) -> ctypes.CDLL:
    """The library, its functions typed; Unavailable without it."""
    try:
        library = ctypes.CDLL(name)
        library.NeAACDecOpen.restype = ctypes.c_void_p
        library.NeAACDecOpen.argtypes = []
        library.NeAACDecInitDRM.restype = ctypes.c_byte
        library.NeAACDecInitDRM.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_ulong, ctypes.c_ubyte]
        library.NeAACDecDecode.restype = ctypes.c_void_p
        library.NeAACDecDecode.argtypes = [ctypes.c_void_p, ctypes.POINTER(_FrameInfo), ctypes.c_char_p,
                                           ctypes.c_ulong]
        library.NeAACDecClose.restype = None
        library.NeAACDecClose.argtypes = [ctypes.c_void_p]
    except (OSError, AttributeError):
        raise Unavailable(f"DRM's AAC audio needs the {PACKAGE} package") from None
    return library


@dataclass(frozen=True)
class Setting:
    """What an AAC stream needs of the decoder, from the SDC."""
    rate: int
    """The core's sampling rate in Hz."""
    sbr: bool
    mode: int
    """The SDC's audio mode: 0 mono, 1 parametric stereo, 2 stereo."""

    @property
    def output_rate(self) -> int:
        return 2 * self.rate if self.sbr else self.rate


class Decoder:
    """One libfaad DRM decoder, open for one setting."""

    def __init__(self, library: ctypes.CDLL, setting: Setting):
        channels = CHANNELS.get((setting.sbr, setting.mode))
        if channels is None or setting.rate not in FRAMES:
            raise ValueError(f"no AAC decoder for {setting}")
        self._library = library
        self.setting = setting
        handle = ctypes.c_void_p(library.NeAACDecOpen())
        if not handle.value:
            raise MemoryError("libfaad could not open a decoder")
        if library.NeAACDecInitDRM(ctypes.byref(handle), setting.rate, channels) != 0:
            library.NeAACDecClose(handle)
            raise ValueError(f"libfaad refused {setting}")
        self._handle: ctypes.c_void_p | None = handle

    def close(self) -> None:
        if self._handle is not None:
            self._library.NeAACDecClose(self._handle)
            self._handle = None

    def decode(self, frame: bytes) -> np.ndarray | None:
        """One frame, its CRC byte first: its samples as float32 in
        [-1, 1), shape (samples, 2), empty for the decoder's first frame,
        or None when the library rejects it, its CRC failing or its bits
        not adding up."""
        if self._handle is None:
            raise ValueError("the decoder is closed")
        info = _FrameInfo()
        pointer = self._library.NeAACDecDecode(self._handle, ctypes.byref(info), frame, len(frame))
        if info.error != 0:
            return None
        if not pointer or info.samples == 0 or info.channels == 0:
            return np.zeros((0, 2), np.float32)
        samples = np.ctypeslib.as_array(ctypes.cast(pointer, ctypes.POINTER(ctypes.c_int16)), (info.samples,))
        samples = samples.reshape(-1, info.channels).astype(np.float32) / 32768.0
        if samples.shape[1] == 1:
            samples = np.repeat(samples, 2, axis=1)
        return samples[:, :2]
