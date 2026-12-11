"""DRM's audio: the multiplex frames' audio stream into samples
(docs/design/later-milestones.md, section 6, pull request 4).

A multiplex carries up to four services; the decoder plays one audio
service, the first unless another is chosen (pull request 6e), whose
SDC audio entity (6.4.3.10) says which stream holds it and how it is
coded. The stream's last four bytes carry the text message when the
entity says so (6.5, `radiolack.drm.text`); the rest is an audio super
frame (5.2):

- AAC (5.4): the frames' borders, 12 bits each but the last frame's, each
  frame's CRC, then the frames; under unequal protection, each frame's
  share of part A and its CRC come first, as broadcasts send them. Five
  frames of 960 samples at 12 kHz, ten at 24 kHz, decoded by libfaad
  (`radiolack.drm.aac`).
- xHE-AAC (5.3): a header with the number of frame borders and its CRC,
  the payload, where frames run on from one super frame to the next, and
  the borders' directory at the end, last border first; each frame a USAC
  access unit and its CRC-16, decoded by FFmpeg (`radiolack.drm.usac`).

A frame that fails its check is concealed as the standard suggests
(5.4.4.2): the last good frame fades out in its place, silence follows,
and the next good frame fades in.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np

from . import aac, usac
from .coding import CRC8, CRC16, crc_bytes
from .receiver import MultiplexFrame
from .sdc import Audio, Sdc
from .text import TextMessage

AAC, XHE_AAC = 0, 3
"""The SDC's audio codings that DRM defines; 1 and 2 are reserved."""

AAC_SAMPLES = 960
"""Samples of an AAC frame at the core's rate."""

TEXT_BYTES = 4

XHE_AAC_LONGEST = 2 * 6144 // 8 + 2
"""The longest xHE-AAC frame in bytes, its CRC included: the bit
reservoir's 6,144 bits per channel, two channels at most (5.3.1.3)."""

FRAME_S = 0.4
"""A multiplex frame's length in robustness modes A to D, which an audio
super frame fills."""


@dataclass(frozen=True)
class Pcm:
    samples: np.ndarray
    """float32, shape (samples, 2): mono in both channels."""
    rate: int


def playing(sdc: Sdc, service: int | None) -> int:
    """The short id of the audio service that plays: ``service`` when the
    SDC names it among its audio services, the first otherwise. The SDC
    must name one."""
    return service if service in sdc.audio else min(sdc.audio)


@dataclass
class AudioStatus:
    coding: str | None = None
    """"AAC" or "xHE-AAC", once the SDC names one."""
    unsupported: str | None = None
    """Why the audio cannot play, when it cannot."""
    rate: int | None = None
    """The samples' rate."""
    frames: int = 0
    """Audio frames decoded since the coding was set."""
    frames_bad: int = 0
    """Audio frames concealed since then."""
    text: str | None = None
    """The latest text message, "" once cleared."""


def aac_frames(data: bytes, bytes_a: int, count: int) -> list[bytes] | None:
    """An AAC audio super frame's frames, each its CRC byte then its bytes,
    as libfaad takes them; None when the borders do not add up. A border
    beyond 4,095 bytes is sent as its 12 low bits (5.4.1, table 11)."""
    borders = count - 1
    head = (12 * borders + 7) // 8
    payload = len(data) - head - count
    if payload <= 0:
        return None
    value = int.from_bytes(data[:head], "big") >> (8 * head - 12 * borders)
    ends, previous = [], 0
    for n in range(borders):
        border = value >> (12 * (borders - 1 - n)) & 0xFFF
        border += (previous - border + 0xFFF) // 0x1000 * 0x1000     # the 12 low bits of a larger border
        ends.append(border)
        previous = border
    lengths = np.diff([0, *ends, payload])
    if np.any(lengths <= 0):
        return None
    high = max(0, (bytes_a - head - count) // count) if bytes_a else 0
    position, highs, crcs = head, [], []
    for _ in range(count):
        highs.append(data[position:position + high])
        crcs.append(data[position + high:position + high + 1])
        position += high + 1
    frames = []
    for length, front, crc in zip(lengths, highs, crcs):
        rest = int(length) - high
        if rest < 0:
            return None
        frames.append(crc + front + data[position:position + rest])
        position += rest
    return frames


class XheaacFrames:
    """Gathers xHE-AAC's frames across audio super frames (5.3.1)."""

    def __init__(self) -> None:
        self._current: bytes | None = None
        """The bytes since the latest border, None until a border is seen."""

    def reset(self) -> None:
        self._current = None

    def take(self, data: bytes) -> list[bytes | None]:
        """The frames that a super frame completes: each access unit whose
        CRC holds, None for one whose CRC fails or that a broken super
        frame cut."""
        borders = self._borders(data)
        if borders is None:
            lost = [None] if self._current is not None else []
            self._current = None
            return lost
        count, indexes = borders
        payload = data[2:len(data) - 2 * count]
        if self._current is None:
            # A delayed border points into a payload that was not kept.
            starts = sorted(index for index in indexes if index >= 0)
            if not starts:
                return []
            combined, synced = payload, False
        else:
            held = len(self._current)
            combined = self._current + payload
            starts = sorted(held + index for index in indexes)
            synced = True
        if starts and (starts[0] < 0 or starts[-1] >= len(combined) or len(set(starts)) != len(starts)):
            self._current = None
            return [None] if synced else []
        if not starts:
            if len(combined) > XHE_AAC_LONGEST:
                self._current = None        # no border for longer than a frame can last
                return [None]
            self._current = combined
            return []
        pieces = [combined[a:b] for a, b in zip(starts, starts[1:])]
        if synced:
            pieces.insert(0, combined[:starts[0]])
        self._current = combined[starts[-1]:]
        return [self._checked(piece) for piece in pieces]

    @staticmethod
    def _borders(data: bytes) -> tuple[int, list[int]] | None:
        """The number of borders and their indexes in the payload, a
        delayed border's negative (-2 or -1, at the previous payload's end);
        None when the super frame does not hold together."""
        if len(data) < 2:
            return None
        count = data[0] >> 4
        if crc_bytes(data[:1], *CRC8) != data[1]:
            if len(data) < 4:
                return None
            count = data[-1] & 0xF      # each directory element repeats the count
        if 2 + 2 * count > len(data):
            return None
        payload = len(data) - 2 - 2 * count
        indexes = []
        for n in range(count):
            element = int.from_bytes(data[len(data) - 2 * (n + 1):len(data) - 2 * n], "big")
            index, repeated = element >> 4, element & 0xF
            if repeated != count:
                return None
            if index >= 0xFFE:
                index -= 0x1000     # 0xFFE and 0xFFF: two and one bytes before this payload
            elif index >= payload:
                return None
            indexes.append(index)
        return count, indexes

    @staticmethod
    def _checked(frame: bytes) -> bytes | None:
        if len(frame) < 3 or crc_bytes(frame[:-2], *CRC16) != int.from_bytes(frame[-2:], "big"):
            return None
        return frame[:-2]


class Concealment:
    """Fades the last good frame out in place of a bad one, then silence,
    and fades the next good frame in (5.4.4.2)."""

    def __init__(self) -> None:
        self._last: np.ndarray | None = None
        self._faded = True

    def good(self, samples: np.ndarray) -> np.ndarray:
        if self._faded and len(samples):
            samples = samples * np.linspace(0.0, 1.0, len(samples), dtype=np.float32)[:, None]
            self._faded = False
        if len(samples):
            self._last = samples
        return samples

    def bad(self, length: int | None) -> np.ndarray:
        """In place of a bad frame of ``length`` samples, or of the last
        good frame's length when not known."""
        last = self._last
        if length is None:
            length = 0 if last is None else len(last)
        if self._faded or last is None:
            self._faded = True
            return np.zeros((length, 2), np.float32)
        self._faded = True
        out = np.zeros((length, 2), np.float32)
        shown = min(length, len(last))
        out[:shown] = last[:shown] * np.linspace(1.0, 0.0, shown, dtype=np.float32)[:, None]
        return out


@dataclass(frozen=True)
class _Setting:
    audio: Audio
    bytes_a: int


class AudioDecoder:
    """The audio of one service, multiplex frame after multiplex frame."""

    def __init__(self, load_aac: Callable = aac.load, load_usac: Callable = usac.load):
        self._load_aac = load_aac
        self._load_usac = load_usac
        self.status = AudioStatus()
        self._setting: _Setting | None = None
        self._decoder: aac.Decoder | usac.Decoder | None = None
        self._xhe = XheaacFrames()
        self._concealment = Concealment()
        self._text = TextMessage()

    def close(self) -> None:
        if self._decoder is not None:
            self._decoder.close()
            self._decoder = None

    def lost(self, frames: int) -> Pcm | None:
        """In place of multiplex frames that the receiver lost, which its
        `frames_lost` counts: their length of concealment, the frames and
        the text under way dropped; None while the audio cannot play."""
        self._xhe.reset()
        self._text.reset()
        if self._decoder is None or self.status.rate is None or frames <= 0:
            return None
        return Pcm(self._concealment.bad(round(frames * FRAME_S * self.status.rate)), self.status.rate)

    def take(self, frame: MultiplexFrame, service: int | None = None) -> Pcm | None:
        """A multiplex frame's audio, concealment included, of the audio
        service whose short id is ``service``, or of the first when it is
        None or the SDC names no such audio service; None while it cannot
        play, as `status.unsupported` says."""
        sdc, multiplex = frame.sdc, frame.sdc.multiplex
        if not sdc.audio or multiplex is None:
            return None
        audio = sdc.audio[playing(sdc, service)]
        if audio.stream >= len(frame.streams) or audio.stream >= len(multiplex.streams):
            return None
        setting = _Setting(audio, multiplex.streams[audio.stream].bytes_a)
        if setting != self._setting:
            self._configure(setting)
        if self._decoder is None:
            return None
        data = frame.streams[audio.stream]
        if audio.text:
            if len(data) < TEXT_BYTES:
                return None
            self._text.take(data[-TEXT_BYTES:])
            self.status.text = self._text.message
            data = data[:-TEXT_BYTES]
        if isinstance(self._decoder, aac.Decoder):
            pieces = self._aac(data, setting.bytes_a)
        else:
            pieces = self._usac(data)
        if not pieces:
            return Pcm(np.zeros((0, 2), np.float32), self.status.rate)
        return Pcm(np.concatenate(pieces), self.status.rate)

    def _configure(self, setting: _Setting) -> None:
        same_service = self._setting is not None and self._setting.audio.short_id == setting.audio.short_id
        self.close()
        self._setting = setting
        self._xhe.reset()
        self._concealment = Concealment()
        audio = setting.audio
        if not same_service:
            # Another service's text message is not this one's.
            self._text = TextMessage()
        self.status = replace(AudioStatus(), text=self.status.text if same_service else None)
        try:
            if audio.coding == AAC:
                self.status.coding = "AAC"
                if audio.rate not in aac.RATES:
                    raise ValueError("AAC at this sampling rate belongs to robustness mode E, not supported")
                if (audio.sbr, audio.mode) not in aac.CHANNELS:
                    raise ValueError("this AAC audio mode is reserved")
                decoder_setting = aac.Setting(aac.RATES[audio.rate], audio.sbr, audio.mode)
                self._decoder = aac.Decoder(self._load_aac(), decoder_setting)
                self.status.rate = decoder_setting.output_rate
            elif audio.coding == XHE_AAC:
                self.status.coding = "xHE-AAC"
                config = usac.audio_specific_config(audio.config, audio.rate, audio.mode)
                self._decoder = usac.Decoder(self._load_usac(), config)
                self.status.rate = config.rate
            else:
                self.status.unsupported = "audio coding not supported"
        except (aac.Unavailable, usac.Unsupported, ValueError) as error:
            self._decoder = None
            self.status.unsupported = str(error)

    def _aac(self, data: bytes, bytes_a: int) -> list[np.ndarray]:
        decoder = self._decoder
        assert isinstance(decoder, aac.Decoder)
        count = aac.FRAMES[decoder.setting.rate]
        length = AAC_SAMPLES * decoder.setting.output_rate // decoder.setting.rate
        frames = aac_frames(data, bytes_a, count)
        pieces = []
        for n in range(count):
            samples = decoder.decode(frames[n]) if frames is not None else None
            pieces.append(self._account(samples, length))
        return pieces

    def _usac(self, data: bytes) -> list[np.ndarray]:
        decoder = self._decoder
        assert isinstance(decoder, usac.Decoder)
        pieces = []
        for unit in self._xhe.take(data):
            samples = decoder.decode(unit) if unit is not None else None
            pieces.append(self._account(samples, None))
        return pieces

    def _account(self, samples: np.ndarray | None, length: int | None) -> np.ndarray:
        if samples is None:
            self.status.frames_bad += 1
            return self._concealment.bad(length)
        self.status.frames += 1
        return self._concealment.good(samples)
