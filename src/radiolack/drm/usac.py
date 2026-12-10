"""DRM's xHE-AAC through FFmpeg's decoder, libavcodec 61.19 (FFmpeg 7.1)
or later, loaded with ctypes (docs/design/later-milestones.md, section 6,
pull request 4). No xHE-AAC broadcast has been received to check it: the
configuration's conversion is checked against FFmpeg's reading of it, the
audio against nothing.

xHE-AAC is MPEG-D USAC (ISO/IEC 23003-3). DRM sends its static
configuration in the SDC's audio entity as an xHEAACStaticConfig (ES 201
980, 5.3.2), a UsacConfig without what DRM fixes; `audio_specific_config`
writes the AudioSpecificConfig, object type 42, that FFmpeg takes:

- the sampling rate always as the 24-bit escape, DRM's rates 9.6, 19.2
  and 38.4 kHz having no index that FFmpeg reads;
- coreSbrFrameLengthIndex, DRM's plus one;
- one core element, a single channel for mono and a channel pair for
  stereo, with tw_mdct off, then DRM's extension elements and
  configuration extension as they come;
- MPS212's configuration with bsTempShapeConfig 3 for DRM's TSD flag and
  bsDecorrConfig 0, as DRM fixes it.

FFmpeg 7.1 decodes SBR at the 2:1 ratio alone, refusing the others and
the enhanced SBR's tools at the configuration, and reads MPS212
(parametric stereo) without decoding it: such a stream configures, and
its frames fail. Its log is silenced, as it would write each broken frame
on the error output.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass

import numpy as np

RATES = {0: 9600, 1: 12000, 2: 16000, 3: 19200, 4: 24000, 5: 32000, 6: 38400, 7: 48000}
"""The SDC's xHE-AAC sampling rate codes, in Hz (6.4.3.10)."""

MPEG4_RATES = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350)
"""MPEG-4's sampling frequency indexes, for the AudioSpecificConfig's own."""

MINIMUM_VERSION = (61, 19)
"""libavcodec's version from which FFmpeg's AAC decoder reads USAC: FFmpeg 7.1."""

SONAMES = (63, 62, 61)
"""The libavcodec sonames tried, newest first."""

CODEC_AAC = 0x15002
MEDIA_AUDIO = 1
EAGAIN = -11
PADDING = 64            # AV_INPUT_BUFFER_PADDING_SIZE
LOG_QUIET = -8
SAMPLE_FORMATS = {1: (np.int16, False), 3: (np.float32, False), 6: (np.int16, True), 8: (np.float32, True)}
"""FFmpeg's sample formats that the decoder may give: S16, FLT, S16P, FLTP,
by (type, planar)."""

SCE, CPE, EXT = 0, 1, 3
"""USAC's element types."""


class Unsupported(Exception):
    """xHE-AAC cannot play: the message says why, for the state."""


class _Bits:
    """Reads bits, the first the highest, from bytes."""

    def __init__(self, data: bytes):
        self._data = data
        self._position = 0

    def read(self, count: int) -> int:
        value = 0
        for _ in range(count):
            byte = self._position >> 3
            if byte >= len(self._data):
                raise Unsupported("the SDC's xHE-AAC configuration ends too early")
            value = value << 1 | (self._data[byte] >> (7 - (self._position & 7)) & 1)
            self._position += 1
        return value


class _Writer:
    """Writes bits, the first the highest, into bytes padded with zeros."""

    def __init__(self) -> None:
        self._bits: list[int] = []

    def write(self, value: int, count: int) -> None:
        self._bits.extend(value >> shift & 1 for shift in range(count - 1, -1, -1))

    def copy(self, source: _Bits, count: int) -> int:
        value = source.read(count)
        self.write(value, count)
        return value

    def copy_escaped(self, source: _Bits, widths: tuple[int, int, int]) -> int:
        """ISO/IEC 23003-3's escapedValue, copied as it is coded."""
        first, second, third = widths
        value = self.copy(source, first)
        if value == (1 << first) - 1:
            more = self.copy(source, second)
            value += more
            if third and more == (1 << second) - 1:
                value += self.copy(source, third)
        return value

    def escaped(self, value: int, widths: tuple[int, int, int]) -> None:
        first, second, third = widths
        if value < (1 << first) - 1:
            self.write(value, first)
            return
        self.write((1 << first) - 1, first)
        value -= (1 << first) - 1
        if not third or value < (1 << second) - 1:
            self.write(value, second)
            return
        self.write((1 << second) - 1, second)
        self.write(value - ((1 << second) - 1), third)

    def extend(self, other: _Writer) -> None:
        self._bits.extend(other._bits)

    def bytes(self) -> bytes:
        bits = self._bits + [0] * (-len(self._bits) % 8)
        return bytes(int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8))


def _sbr_config(source: _Bits, out: _Writer) -> None:
    """SbrConfig, copied: the enhanced SBR's flags and SbrDfltHeader."""
    out.copy(source, 3)                     # harmonicSBR, bs_interTes, bs_pvc
    out.copy(source, 8)                     # dflt_start_freq, dflt_stop_freq
    extra1 = out.copy(source, 1)
    extra2 = out.copy(source, 1)
    if extra1:
        out.copy(source, 5)                 # dflt_freq_scale, dflt_alter_scale, dflt_noise_bands
    if extra2:
        out.copy(source, 6)                 # dflt_limiter_bands, dflt_limiter_gains, dflt_interpol_freq,
        #                                     dflt_smoothing_mode


def _mps212_config(source: _Bits, out: _Writer, stereo_config_index: int) -> None:
    """DRM's xHEAACMps212Config written as USAC's Mps212Config."""
    out.copy(source, 6)                     # bsFreqRes, bsFixedGainDMX
    out.write(3 if source.read(1) else 0, 2)    # bsTempShapeConfig from bsTempShapeConfigDrm
    out.write(0, 2)                         # bsDecorrConfig, always 0 in DRM
    out.copy(source, 2)                     # bsHighRateMode, bsPhaseCoding
    if out.copy(source, 1):                 # bsOttBandsPhasePresent
        out.copy(source, 5)                 # bsOttBandsPhase
    if stereo_config_index >= 2:            # bsResidualCoding
        out.copy(source, 6)                 # bsResidualBands, bsPseudoLr


def _ext_element_config(source: _Bits, out: _Writer) -> None:
    """UsacExtElementConfig, copied."""
    out.copy_escaped(source, (4, 8, 16))    # usacExtElementType
    length = out.copy_escaped(source, (4, 8, 16))
    if out.copy(source, 1):                 # usacExtElementDefaultLengthPresent
        out.copy_escaped(source, (8, 16, 0))
    out.copy(source, 1)                     # usacExtElementPayloadFrag
    for _ in range(length):
        out.copy(source, 8)


def _config_extension(source: _Bits, out: _Writer) -> None:
    """UsacConfigExtension, copied."""
    count = out.copy_escaped(source, (2, 4, 8)) + 1
    for _ in range(count):
        out.copy_escaped(source, (4, 8, 16))    # usacConfigExtType
        length = out.copy_escaped(source, (4, 8, 16))
        for _ in range(length):
            out.copy(source, 8)


@dataclass(frozen=True)
class Config:
    """An xHE-AAC stream's configuration, as FFmpeg takes it."""
    audio_specific_config: bytes
    rate: int
    """The output's sampling rate."""
    stereo: bool
    parametric: bool
    """Whether stereo comes from MPS212, which FFmpeg 7.1 does not decode."""


def audio_specific_config(static: bytes, rate_code: int, mode: int) -> Config:
    """The AudioSpecificConfig for an SDC audio entity's xHE-AAC fields:
    its static configuration, sampling rate code and audio mode."""
    if rate_code not in RATES:
        raise Unsupported(f"xHE-AAC's sampling rate code {rate_code} is not one DRM defines")
    if mode not in (0, 2):
        raise Unsupported(f"xHE-AAC's audio mode {mode} is reserved")
    rate = RATES[rate_code]
    stereo = mode == 2
    source = _Bits(static)
    out = _Writer()
    out.write(31, 5)                        # audioObjectType: escape, then 42 - 32
    out.write(42 - 32, 6)
    out.write(min(range(len(MPEG4_RATES)), key=lambda index: abs(MPEG4_RATES[index] - rate)), 4)
    out.write(2 if stereo else 1, 4)        # channelConfiguration
    out.write(0x1F, 5)                      # usacSamplingFrequencyIndex: escape
    out.write(rate, 24)
    frame_length_index = source.read(2) + 1
    out.write(frame_length_index, 3)
    sbr = frame_length_index >= 2           # 8:3, 2:1 or 4:1
    out.write(2 if stereo else 1, 5)        # channelConfigurationIndex
    core = _Writer()
    core.write(0, 1)                        # tw_mdct
    core.copy(source, 1)                    # noiseFilling
    stereo_config_index = 0
    if sbr:
        _sbr_config(source, core)
        if stereo:
            stereo_config_index = core.copy(source, 2)
    if stereo_config_index:
        _mps212_config(source, core, stereo_config_index)
    extensions = []
    count = _Writer().copy_escaped(source, (2, 4, 8))
    for _ in range(count):
        extension = _Writer()
        _ext_element_config(source, extension)
        extensions.append(extension)
    out.escaped(count, (4, 8, 16))          # numElements - 1
    out.write(CPE if stereo else SCE, 2)
    out.extend(core)
    for extension in extensions:
        out.write(EXT, 2)
        out.extend(extension)
    if out.copy(source, 1):                 # usacConfigExtensionPresent
        _config_extension(source, out)
    return Config(out.bytes(), rate, stereo, stereo_config_index > 0)


def _version(library: ctypes.CDLL) -> tuple[int, int]:
    value = library.avcodec_version()
    return value >> 16, value >> 8 & 0xFF


def load() -> ctypes.CDLL:
    """libavcodec, its functions and libavutil's typed, when it reads USAC;
    Unsupported otherwise. libavutil's functions come through libavcodec,
    loaded globally."""
    library = None
    for soname in SONAMES:
        try:
            library = ctypes.CDLL(f"libavcodec.so.{soname}", mode=ctypes.RTLD_GLOBAL)
            break
        except OSError:
            continue
    if library is None:
        raise Unsupported("xHE-AAC needs FFmpeg 7.1 or later, whose libavcodec is not installed")
    library.avcodec_version.restype = ctypes.c_uint
    library.avcodec_version.argtypes = []
    if _version(library) < MINIMUM_VERSION:
        raise Unsupported("xHE-AAC needs FFmpeg 7.1 or later")
    utility = ctypes.CDLL(None)
    pointer = ctypes.c_void_p
    for function, result, arguments in (
            (library.avcodec_find_decoder, pointer, [ctypes.c_int]),
            (library.avcodec_alloc_context3, pointer, [pointer]),
            (library.avcodec_free_context, None, [ctypes.POINTER(pointer)]),
            (library.avcodec_parameters_alloc, pointer, []),
            (library.avcodec_parameters_free, None, [ctypes.POINTER(pointer)]),
            (library.avcodec_parameters_to_context, ctypes.c_int, [pointer, pointer]),
            (library.avcodec_open2, ctypes.c_int, [pointer, pointer, pointer]),
            (library.avcodec_send_packet, ctypes.c_int, [pointer, pointer]),
            (library.avcodec_receive_frame, ctypes.c_int, [pointer, pointer]),
            (library.av_packet_alloc, pointer, []),
            (library.av_packet_free, None, [ctypes.POINTER(pointer)]),
            (library.av_new_packet, ctypes.c_int, [pointer, ctypes.c_int]),
            (utility.av_frame_alloc, pointer, []),
            (utility.av_frame_free, None, [ctypes.POINTER(pointer)]),
            (utility.av_frame_unref, None, [pointer]),
            (utility.av_mallocz, pointer, [ctypes.c_size_t]),
            (utility.av_log_set_level, None, [ctypes.c_int])):
        function.restype, function.argtypes = result, arguments
    utility.av_log_set_level(LOG_QUIET)    # FFmpeg would write each broken frame on the error output
    library.utility = utility
    return library


class _Parameters(ctypes.Structure):
    """AVCodecParameters' first fields, stable since FFmpeg 4."""
    _fields_ = [("codec_type", ctypes.c_int), ("codec_id", ctypes.c_int), ("codec_tag", ctypes.c_uint32),
                ("extradata", ctypes.c_void_p), ("extradata_size", ctypes.c_int)]


class _Packet(ctypes.Structure):
    """AVPacket's first fields."""
    _fields_ = [("buf", ctypes.c_void_p), ("pts", ctypes.c_int64), ("dts", ctypes.c_int64),
                ("data", ctypes.c_void_p), ("size", ctypes.c_int)]


class _Frame(ctypes.Structure):
    """AVFrame's first fields."""
    _fields_ = [("data", ctypes.c_void_p * 8), ("linesize", ctypes.c_int * 8), ("extended_data", ctypes.c_void_p),
                ("width", ctypes.c_int), ("height", ctypes.c_int), ("nb_samples", ctypes.c_int),
                ("format", ctypes.c_int)]


class Decoder:
    """FFmpeg's AAC decoder, open for one xHE-AAC configuration."""

    def __init__(self, library: ctypes.CDLL, config: Config):
        self._library = library
        self.config = config
        codec = library.avcodec_find_decoder(CODEC_AAC)
        if not codec:
            raise Unsupported("this FFmpeg has no AAC decoder")
        self._context = ctypes.c_void_p(library.avcodec_alloc_context3(codec))
        self._frame = ctypes.c_void_p(library.utility.av_frame_alloc())
        if not self._context.value or not self._frame.value:
            self.close()
            raise MemoryError("FFmpeg could not allocate a decoder")
        parameters = ctypes.c_void_p(library.avcodec_parameters_alloc())
        try:
            fields = ctypes.cast(parameters, ctypes.POINTER(_Parameters)).contents
            data = config.audio_specific_config
            extradata = library.utility.av_mallocz(len(data) + PADDING)
            ctypes.memmove(extradata, data, len(data))
            fields.codec_type, fields.codec_id = MEDIA_AUDIO, CODEC_AAC
            fields.extradata, fields.extradata_size = extradata, len(data)
            status = library.avcodec_parameters_to_context(self._context, parameters)
        finally:
            library.avcodec_parameters_free(ctypes.byref(parameters))
        if status < 0 or library.avcodec_open2(self._context, codec, None) < 0:
            self.close()
            raise Unsupported("this FFmpeg cannot decode this xHE-AAC configuration")

    def close(self) -> None:
        if getattr(self, "_frame", None) and self._frame.value:
            self._library.utility.av_frame_free(ctypes.byref(self._frame))
        if getattr(self, "_context", None) and self._context.value:
            self._library.avcodec_free_context(ctypes.byref(self._context))

    def decode(self, access_unit: bytes) -> np.ndarray | None:
        """One USAC access unit: its samples as float32, shape (samples,
        2), possibly empty, or None when FFmpeg rejects it."""
        library = self._library
        packet = ctypes.c_void_p(library.av_packet_alloc())
        if not packet.value:
            raise MemoryError("FFmpeg could not allocate a packet")
        try:
            if library.av_new_packet(packet, len(access_unit)) < 0:
                raise MemoryError("FFmpeg could not allocate a packet")
            ctypes.memmove(ctypes.cast(packet, ctypes.POINTER(_Packet)).contents.data, access_unit, len(access_unit))
            if library.avcodec_send_packet(self._context, packet) < 0:
                return None
        finally:
            library.av_packet_free(ctypes.byref(packet))
        pieces = []
        while True:
            status = library.avcodec_receive_frame(self._context, self._frame)
            if status == EAGAIN:
                break
            if status < 0:
                return None
            try:
                pieces.append(self._samples())
            finally:
                library.utility.av_frame_unref(self._frame)
        if not pieces:
            return np.zeros((0, 2), np.float32)
        return np.concatenate(pieces)

    def _samples(self) -> np.ndarray:
        frame = ctypes.cast(self._frame, ctypes.POINTER(_Frame)).contents
        kind = SAMPLE_FORMATS.get(frame.format)
        if kind is None:
            raise Unsupported(f"FFmpeg gave sample format {frame.format}")
        sample_type, planar = kind
        channels = 2 if self.config.stereo else 1
        count = frame.nb_samples
        size = np.dtype(sample_type).itemsize
        if planar:
            planes = [np.frombuffer(ctypes.string_at(frame.data[c] or frame.data[0], count * size), sample_type)
                      for c in range(channels)]
            samples = np.stack(planes, axis=1)
        else:
            samples = np.frombuffer(ctypes.string_at(frame.data[0], count * channels * size),
                                    sample_type).reshape(count, channels)
        samples = samples.astype(np.float32)
        if sample_type == np.int16:
            samples /= 32768.0
        return samples if channels == 2 else np.repeat(samples, 2, axis=1)
