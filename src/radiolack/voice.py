"""The VFO's voice, behind the transmit gate (docs/design/outputs-and-transmit.md,
Part 3): built, never reached while ``transmit.ENABLED`` is False.

- ``VoiceSettings``, the Voice card's: the shift, Automatic from the band
  plan's repeater outputs, None or typed; the CTCSS tone; push to talk's
  mode and longest time; the receiver to transmit through; and Advanced's
  settings (``modulate.Advanced``). ``VOICE`` holds their defaults.
- ``Identification``, Settings' Transmit part's: the reminder, the
  automatic identification in CW or in the user's own recorded voice, and
  the log of transmissions. ``IDENTIFICATION`` holds their defaults.
  Neither is read from a file nor changed by a client while the gate is
  shut: the protocol's ``voice`` and ``transmit`` commands are refused at
  ``transmit.configure``.
- ``planned``: where and how the voice would transmit, the VFO's
  frequency with the shift and the tone, or a followed satellite's FM
  repeater uplink, corrected for the Doppler, with its tone
  (``satellite_uplink``); ``occupied_hz``, the mode's channel, which
  ``transmit.check_voice`` places within the licence's bands; and
  ``through``, the radio whose device transmits.
- ``Reminder`` and ``AutoIdentification``, the identification's timing on
  a clock of their caller's; ``identification_audio``, CW by
  ``modulate.morse`` or the voice identification's recording, which
  ``read_voice_id`` and ``write_voice_id`` keep, 5 s at most.
- ``Logged`` and ``log_line``, a line of the log of transmissions in text
  or CSV, and ``append_log``, which writes it to the month's file in the
  recordings folder; never the voice, nor a frame's content.
- ``Voice``, one transmitting device's voice: the checks, push to talk
  (``transmit.Ptt``), the chain and the modulator, the identification and
  the log, each block's I/Q handed to ``send``, a parameter, which the
  tests make a list: nothing here reaches a device.
"""

from __future__ import annotations

import csv
import io
import os
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np

from . import modulate, transmit
from .bandplan import BandPlan
from .orbits import uplink_correction_hz
from .satellites import Frequency, Satellite

SHIFTS = ("automatic", "none", "typed")
MAX_SHIFT_HZ = 50_000_000                       # a typed shift's largest, as the band plan's
MAX_RADIOS = 4                                  # the radios that Transmit through may name, as the engine's
BURST_S = 3.0                                   # the 1750 Hz burst's longest
IMAGE_AHEAD_S = 0.5                             # an image's audio modulated ahead of push to talk's clock
IMAGE_SLICE_S = 0.25                            # and at most this much of it at once

REMINDER_INTERVALS_MIN = (5, 10, 15, 30)
REMINDER_FORMS = ("blink", "status", "both")    # the call sign blinking beside TX, a line in the status line
AUTOMATIC = ("off", "cw", "voice")
AUTOMATIC_WHEN = ("end", "interval", "both")
CW_LEVEL_RANGE_DB = (-20.0, 0.0)                # the CW identification's level against the voice's full scale
LOG_FORMATS = ("text", "csv")
LOG_FUNCTIONS = ("voice", "aprs", "sstv", "ft8", "ft4", "wspr")
NAMED = ("ft8", "ft4", "wspr")         # the digital functions whose every message carries the call sign

VOICE_ID_FILE = "voice-id.wav"                  # in Radiolack's settings folder
VOICE_ID_MAX_S = 5.0


@dataclass(frozen=True)
class VoiceSettings:
    """The Voice card's settings (module docstring): ``shift`` one of
    ``SHIFTS``, ``shift_hz`` the typed shift, ``tone_hz`` a CTCSS tone or
    None, ``push`` one of ``transmit.PUSH_MODES``, ``longest_s`` within
    ``transmit.LONGEST_RANGE_S`` in its steps, ``through`` the radio whose
    device transmits, None for the shown one, and ``advanced``."""

    shift: str = "automatic"
    shift_hz: int = 0
    tone_hz: float | None = None
    push: str = transmit.HOLD
    longest_s: float = transmit.LONGEST_S
    through: int | None = None
    advanced: modulate.Advanced = modulate.ADVANCED

    def __post_init__(self) -> None:
        if self.shift not in SHIFTS:
            raise ValueError(f"the shift is one of {', '.join(SHIFTS)}")
        if isinstance(self.shift_hz, bool) or not isinstance(self.shift_hz, int) or abs(self.shift_hz) > MAX_SHIFT_HZ:
            raise ValueError("a typed shift is a whole number of Hz within 50 MHz")
        if self.tone_hz is not None and self.tone_hz not in modulate.CTCSS_TONES_HZ:
            raise ValueError("the tone is one of the standard CTCSS tones")
        if self.push not in transmit.PUSH_MODES:
            raise ValueError(f"push to talk is one of {', '.join(transmit.PUSH_MODES)}")
        low, high = transmit.LONGEST_RANGE_S
        if not low <= self.longest_s <= high or self.longest_s % transmit.LONGEST_STEP_S:
            raise ValueError("the longest transmission lies within 30 s and 10 min, in steps of 30 s")
        if self.through is not None and (isinstance(self.through, bool) or not isinstance(self.through, int)
                                         or not 1 <= self.through <= MAX_RADIOS):
            raise ValueError("Transmit through names a receiver")

    def describe(self) -> dict[str, object]:
        """As the hello gives them (docs/design/protocol.md)."""
        return {"shift": self.shift, "shift_hz": self.shift_hz, "tone_hz": self.tone_hz, "push": self.push,
                "longest_s": self.longest_s, "through": self.through,
                "compression": self.advanced.compression, "bass_db": self.advanced.bass_db,
                "treble_db": self.advanced.treble_db, "deviation_hz": self.advanced.deviation_hz}


VOICE: Final = VoiceSettings()


@dataclass(frozen=True)
class Identification:
    """Settings' Transmit part's identification (module docstring)."""

    reminder: bool = True
    interval_min: int = 10
    form: str = "blink"
    automatic: str = "off"
    when: str = "end"
    cw_speed_wpm: int = 20
    cw_pitch_hz: float = 800.0
    cw_level_db: float = -6.0
    log: bool = True
    log_format: str = "text"

    def __post_init__(self) -> None:
        if self.interval_min not in REMINDER_INTERVALS_MIN:
            raise ValueError("the interval is 5, 10, 15 or 30 minutes")
        if self.form not in REMINDER_FORMS:
            raise ValueError(f"the reminder's form is one of {', '.join(REMINDER_FORMS)}")
        if self.automatic not in AUTOMATIC:
            raise ValueError(f"the automatic identification is one of {', '.join(AUTOMATIC)}")
        if self.when not in AUTOMATIC_WHEN:
            raise ValueError(f"the automatic identification comes at one of {', '.join(AUTOMATIC_WHEN)}")
        low, high = modulate.CW_SPEED_RANGE_WPM
        if isinstance(self.cw_speed_wpm, bool) or not isinstance(self.cw_speed_wpm, int) \
                or not low <= self.cw_speed_wpm <= high:
            raise ValueError("CW's speed lies within 15 and 30 words a minute")
        low_hz, high_hz = modulate.CW_PITCH_RANGE_HZ
        if not low_hz <= self.cw_pitch_hz <= high_hz:
            raise ValueError("CW's pitch lies within 600 and 1000 Hz")
        if not CW_LEVEL_RANGE_DB[0] <= self.cw_level_db <= CW_LEVEL_RANGE_DB[1]:
            raise ValueError("CW's level lies within -20 and 0 dB")
        if self.log_format not in LOG_FORMATS:
            raise ValueError(f"the log's format is one of {', '.join(LOG_FORMATS)}")

    def describe(self) -> dict[str, object]:
        """As the hello gives them (docs/design/protocol.md)."""
        return {"reminder": self.reminder, "interval_min": self.interval_min, "form": self.form,
                "automatic": self.automatic, "when": self.when, "cw_speed_wpm": self.cw_speed_wpm,
                "cw_pitch_hz": self.cw_pitch_hz, "cw_level_db": self.cw_level_db, "log": self.log,
                "log_format": self.log_format}


IDENTIFICATION: Final = Identification()


def choices() -> dict[str, object]:
    """What the voice's settings may be, as the hello gives them."""
    return {"modes": list(modulate.MODES), "shifts": list(SHIFTS), "tones_hz": list(modulate.CTCSS_TONES_HZ),
            "push_modes": list(transmit.PUSH_MODES), "longest_range_s": [*transmit.LONGEST_RANGE_S,
                                                                          transmit.LONGEST_STEP_S],
            "compressions": list(modulate.COMPRESSIONS), "tone_range_db": list(modulate.TONE_RANGE_DB),
            "deviations_hz": list(modulate.DEVIATIONS_HZ), "burst_s": BURST_S,
            "intervals_min": list(REMINDER_INTERVALS_MIN), "forms": list(REMINDER_FORMS),
            "automatic": list(AUTOMATIC), "when": list(AUTOMATIC_WHEN),
            "cw_speed_range_wpm": list(modulate.CW_SPEED_RANGE_WPM),
            "cw_pitch_range_hz": list(modulate.CW_PITCH_RANGE_HZ), "cw_level_range_db": list(CW_LEVEL_RANGE_DB),
            "log_formats": list(LOG_FORMATS), "voice_id_max_s": VOICE_ID_MAX_S}


# Where and how the voice transmits.

@dataclass(frozen=True)
class Planned:
    """Where the voice would transmit: ``frequency_hz``, after the shift or
    the Doppler, the ``shift_hz`` applied, the ``tone_hz``, and the
    ``mode``."""

    frequency_hz: float
    mode: str
    shift_hz: int
    tone_hz: float | None


def satellite_uplink(satellite: Satellite) -> Frequency | None:
    """``satellite``'s FM repeater's uplink, the first NFM uplink for the
    voice or a repeater, or None."""
    for frequency in satellite.frequencies:
        if frequency.direction == "uplink" and frequency.mode == "NFM" and frequency.use in ("repeater", "voice"):
            return frequency
    return None


def planned(vfo_hz: float, mode: str, settings: VoiceSettings, plan: BandPlan,
            uplink: tuple[Frequency, float] | None = None) -> Planned:
    """Where the voice would transmit from the VFO at ``vfo_hz`` in
    ``mode``: during Follow of a satellite whose FM repeater's ``uplink``
    is given with its range rate in km/s, that uplink corrected for the
    Doppler, with its tone; otherwise the VFO's frequency plus the shift,
    the band plan's repeater input under Automatic, with the tone set."""
    if uplink is not None:
        frequency, range_rate_km_s = uplink
        return Planned(round(frequency.frequency_hz + uplink_correction_hz(frequency.frequency_hz, range_rate_km_s)),
                       mode, 0, frequency.tone_hz)
    if settings.shift == "automatic":
        shift_hz = plan.repeater_shift(vfo_hz) or 0
    elif settings.shift == "typed":
        shift_hz = settings.shift_hz
    else:
        shift_hz = 0
    return Planned(vfo_hz + shift_hz, mode, shift_hz, settings.tone_hz)


def occupied_hz(mode: str, advanced: modulate.Advanced = modulate.ADVANCED) -> tuple[float, float]:
    """The channel that ``mode`` takes around its carrier, below and above,
    as ``modulate`` shapes it: FM's by Carson's rule, SSB's and AM's to the
    chain's band and its edge."""
    edge = modulate.BAND_TRANSITION_HZ
    if mode == "NFM":
        half = advanced.deviation_hz + modulate.FM_BAND_HZ[1] + edge
        return -half, half
    top = modulate.VOICE_BAND_HZ[1] + edge
    if mode == "USB":
        return 0.0, top
    if mode == "LSB":
        return -top, 0.0
    if mode == "AM":
        return -top, top
    raise ValueError(f"{mode} does not transmit")


def through(settings: VoiceSettings, shown: int, radios: list[int]) -> int:
    """The radio whose device transmits: the shown one, or the one that
    Transmit through names, among ``radios``; ValueError once gone."""
    if settings.through is None:
        return shown
    if settings.through not in radios:
        raise ValueError("the receiver to transmit through is gone")
    return settings.through


# Identification.

class Reminder:
    """The reminder to say the call sign: ``press`` says whether it shows
    at TX's press, at the first press and at the first once ``interval``
    has passed since it last showed; it sends nothing."""

    def __init__(self, settings: Identification = IDENTIFICATION) -> None:
        self._settings = settings
        self._shown: float | None = None

    def press(self, now: float) -> bool:
        if not self._settings.reminder:
            return False
        if self._shown is not None and now - self._shown < self._settings.interval_min * 60:
            return False
        self._shown = now
        return True


class AutoIdentification:
    """The automatic identification's timing: ``due`` says whether to
    identify while transmitting, every interval since the latest
    identification, the first transmission's start standing for one;
    ``ended`` whether to identify at a transmission's end."""

    def __init__(self, settings: Identification = IDENTIFICATION) -> None:
        self._settings = settings
        self._latest: float | None = None

    def started(self, now: float) -> None:
        if self._latest is None:
            self._latest = now

    def due(self, now: float) -> bool:
        if self._settings.automatic == "off" or self._settings.when == "end" or self._latest is None:
            return False
        if now - self._latest < self._settings.interval_min * 60:
            return False
        self._latest = now
        return True

    def ended(self, now: float) -> bool:
        if self._settings.automatic == "off" or self._settings.when == "interval":
            return False
        self._latest = now
        return True


def identification_audio(settings: Identification, call_sign: str, voice_id: np.ndarray | None) -> np.ndarray:
    """The automatic identification's audio at 12 kHz: the call sign in CW,
    or the voice identification's recording; ValueError without a call
    sign, or without a recording in Voice."""
    if not call_sign:
        raise ValueError("no call sign")
    if settings.automatic == "cw":
        return modulate.morse(call_sign, settings.cw_speed_wpm, settings.cw_pitch_hz,
                              10 ** (settings.cw_level_db / 20))
    if settings.automatic == "voice":
        if voice_id is None or not len(voice_id):
            raise ValueError("no voice identification recorded")
        return voice_id
    raise ValueError("the automatic identification is off")


def read_voice_id(path: Path) -> np.ndarray:
    """The voice identification's recording: a WAV file, mono, 16 bits, at
    12 kHz, 5 s at most, as float samples; ValueError for another."""
    try:
        with wave.open(str(path), "rb") as file:
            if (file.getnchannels(), file.getsampwidth(), file.getframerate()) != (1, 2, int(modulate.AUDIO_RATE_HZ)):
                raise ValueError("the voice identification is mono, 16 bits, at 12 kHz")
            if file.getnframes() > VOICE_ID_MAX_S * modulate.AUDIO_RATE_HZ:
                raise ValueError("the voice identification lasts 5 s at most")
            data = file.readframes(file.getnframes())
    except wave.Error as error:
        raise ValueError(f"the voice identification is not a WAV file: {error}") from None
    return np.frombuffer(data, dtype="<i2").astype(np.float64) / 32768.0


def write_voice_id(path: Path, audio: np.ndarray) -> None:
    """Keep ``audio``, the user's call sign at 12 kHz, 5 s at most, as the
    voice identification, readable by the user alone, whole or not at
    all."""
    if not 0 < len(audio) <= VOICE_ID_MAX_S * modulate.AUDIO_RATE_HZ:
        raise ValueError("the voice identification lasts 5 s at most")
    samples = np.round(np.clip(np.asarray(audio, dtype=np.float64), -1.0, 32767 / 32768) * 32768).astype("<i2")
    temporary = path.with_name(f".{path.name}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as raw, wave.open(raw, "wb") as file:
            file.setnchannels(1)
            file.setsampwidth(2)
            file.setframerate(int(modulate.AUDIO_RATE_HZ))
            file.writeframes(samples.tobytes())
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


# The log of transmissions.

@dataclass(frozen=True)
class Logged:
    """A transmission as the log keeps it: its start, POSIX time, its
    function among ``LOG_FUNCTIONS``, the frequency transmitted on, the
    mode, the shift, the tone, how long, the device that pressed and why
    it ended, a key of ``transmit.ENDS``."""

    start_s: float
    function: str
    frequency_hz: float
    mode: str
    shift_hz: int
    tone_hz: float | None
    duration_s: float
    device: str
    ended: str


CSV_FIELDS = ("start_utc", "function", "frequency_hz", "mode", "shift_hz", "tone_hz", "duration_s", "device",
              "ended")


def _printable(text: str) -> str:
    return "".join(character if character.isprintable() else "?" for character in text)[:64]


def log_name(start_s: float, log_format: str) -> str:
    """The month's file: ``transmissions-YYYY-MM.txt`` or ``.csv``."""
    return time.strftime("transmissions-%Y-%m", time.gmtime(start_s)) + (".csv" if log_format == "csv" else ".txt")


def log_line(entry: Logged, log_format: str) -> str:
    """``entry`` as a line of the log, in text or CSV, ending in a newline."""
    if entry.function not in LOG_FUNCTIONS:
        raise ValueError(f"the log's function is one of {', '.join(LOG_FUNCTIONS)}")
    start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(entry.start_s))
    device = _printable(entry.device)
    if log_format == "csv":
        out = io.StringIO()
        csv.writer(out, lineterminator="\n").writerow(
            [start, entry.function, round(entry.frequency_hz), entry.mode, entry.shift_hz,
             "" if entry.tone_hz is None else entry.tone_hz, f"{entry.duration_s:.1f}", device, entry.ended])
        return out.getvalue()
    shift = f"shift {entry.shift_hz / 1000:+g} kHz" if entry.shift_hz else "simplex"
    tone = "no tone" if entry.tone_hz is None else f"tone {entry.tone_hz:g} Hz"
    return (f"{start} {entry.function} {entry.frequency_hz / 1e6:.6f} MHz {entry.mode} {shift} {tone} "
            f"{entry.duration_s:.1f} s from {device}: {transmit.ENDS.get(entry.ended, entry.ended)}\n")


def append_log(folder: Path, entry: Logged, log_format: str) -> Path:
    """Add ``entry`` to its month's file in the recordings ``folder``, a new
    CSV file starting with its header; returns the file."""
    path = folder / log_name(entry.start_s, log_format)
    line = log_line(entry, log_format)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as file:
        if log_format == "csv" and file.tell() == 0:
            file.write(",".join(CSV_FIELDS) + "\n")
        file.write(line)
    return path


# One transmitting device's voice.

class Voice:
    """The voice's stages for one transmitting device (module docstring):
    ``press`` checks then opens push to talk, ``audio`` hands each block of
    12 kHz audio, through the chain and the modulator, at ``offset_hz``
    from the device's centre at ``rate_hz``, to ``send``; ``tick``, called
    often, ends what push to talk ends; each end, the identification at
    the end included, goes to ``send`` then to ``log`` as a ``Logged``.
    ``clock`` is push to talk's, ``wall`` the log's; both the tests'
    own."""

    def __init__(self, send: Callable[[np.ndarray], None], log: Callable[[Logged], None], rate_hz: float,
                 offset_hz: float = 0.0, settings: VoiceSettings = VOICE,
                 identification: Identification = IDENTIFICATION, voice_id: np.ndarray | None = None,
                 clock: Callable[[], float] = time.monotonic, wall: Callable[[], float] = time.time) -> None:
        self._send, self._log, self._rate_hz, self._offset_hz = send, log, rate_hz, offset_hz
        self._settings, self._identification, self._voice_id = settings, identification, voice_id
        self._clock, self._wall = clock, wall
        self._push = transmit.Ptt(self._ended, settings.push, settings.longest_s)
        self.reminder = Reminder(identification)
        self._automatic = AutoIdentification(identification)
        self._call_sign = ""
        self._planned: Planned | None = None
        self._chain: modulate.Chain | None = None
        self._modulator: modulate.Modulator | None = None
        self._burst = False
        self._function = "voice"            # the log's: the voice's, or an image's
        self._until: float | None = None    # an image's end, on the clock, while one is sent
        self._image: np.ndarray | None = None   # its audio at 12 kHz, sent from ``_image_at``
        self._image_at = 0
        self._image_from = 0.0              # its start, on the clock
        self._started_s = 0.0
        self._pending = np.zeros(0)         # the identification's audio, in place of the voice's

    @property
    def transmitting(self) -> str | None:
        """The device that transmits, if any."""
        session = self._push.session
        return None if session is None else session.device

    def left_s(self) -> float | None:
        return self._push.left_s(self._clock())

    def press(self, device: str, remote: bool, station: transmit.Station, switch: bool, where: Planned,
              plan: BandPlan, burst: bool = False) -> tuple[str | None, bool]:
        """TX, or the 1750 Hz button with ``burst``, pressed on ``device``
        to transmit ``where``: the refusal or None, and whether the
        reminder shows."""
        now = self._clock()
        if self._until is not None:
            return "an image is being sent", False
        if self._push.session is None:
            refusal = self._check(station, switch, remote, where, plan)
            if refusal is None and burst and where.mode != "NFM":
                refusal = "the 1750 Hz burst is FM's"
            if refusal is not None:
                return refusal, False
        refusal = self._push.press(device, now)
        if refusal is not None or self._push.session is None or self._modulator is not None:
            return refusal, False       # refused, or a second press that ended or changed nothing
        self._call_sign, self._planned, self._burst, self._function = station.call_sign, where, burst, "voice"
        self._chain = modulate.Chain(where.mode, self._settings.advanced)
        self._modulator = modulate.modulator(where.mode, self._rate_hz, self._offset_hz, self._settings.advanced,
                                             where.tone_hz if where.mode == "NFM" else None)
        self._started_s = self._wall()
        self._automatic.started(now)
        return None, self.reminder.press(now)

    def image(self, device: str, remote: bool, station: transmit.Station, where: Planned, plan: BandPlan,
              audio: np.ndarray, function: str = "sstv") -> str | None:
        """An image's audio at 12 kHz, SSTV's Send an image, or another
        digital function's, FT8's or FT4's message or WSPR's beacon
        (``function``, ``ft8``, ``ft4`` or ``wspr``), asked
        from ``device`` to transmit ``where``: the refusal or None. Checked
        as the voice is, its function's switch its caller's, it takes push
        to talk's one transmission at a time for as long as it lasts, which
        Longest transmission bounds, and goes through the mode's modulator,
        without the voice's chain, to ``send``, ``IMAGE_SLICE_S`` at most
        at once, each ``tick`` sending it up to ``IMAGE_AHEAD_S`` past the
        clock, so that what it holds stays that small whatever the
        image's length and the device's rate; the ``tick`` after its end
        sends what is left and ends it, then the log names its function.
        A function whose every message carries the call sign (``NAMED``)
        takes no automatic identification."""
        now = self._clock()
        if self._push.session is not None:
            return f"Transmitting from {self._push.session.device}"
        refusal = self._check(station, True, remote, where, plan)
        if refusal is not None:
            return refusal
        duration_s = len(audio) / modulate.AUDIO_RATE_HZ
        if duration_s > self._settings.longest_s:
            what = "the image" if function == "sstv" else "the transmission"
            return f"{what} lasts {duration_s:.0f} s, longer than Longest transmission"
        refusal = self._push.press(device, now)
        if refusal is not None:
            return refusal
        self._call_sign, self._planned, self._burst, self._function = station.call_sign, where, False, function
        self._modulator = modulate.modulator(where.mode, self._rate_hz, self._offset_hz, self._settings.advanced,
                                             where.tone_hz if where.mode == "NFM" else None)
        self._started_s = self._wall()
        if function not in NAMED:
            self._automatic.started(now)
        self._until = now + duration_s
        self._image, self._image_at, self._image_from = np.asarray(audio, dtype=np.float64), 0, now
        self._send_image(now)
        return None

    def _send_image(self, now: float, whole: bool = False) -> None:
        """An image's audio through the modulator to ``send``, a slice at
        a time, up to ``IMAGE_AHEAD_S`` past ``now``, or to its end with
        ``whole``."""
        audio, modulator = self._image, self._modulator
        if audio is None or modulator is None:
            return
        due = len(audio) if whole else min(len(audio), round(
            (now - self._image_from + IMAGE_AHEAD_S) * modulate.AUDIO_RATE_HZ))
        most = round(IMAGE_SLICE_S * modulate.AUDIO_RATE_HZ)
        while self._image_at < due:
            end = min(due, self._image_at + most)
            self._send(modulator.process(audio[self._image_at:end]))
            self._image_at = end

    def _check(self, station: transmit.Station, switch: bool, remote: bool, where: Planned,
               plan: BandPlan) -> str | None:
        """``transmit.check_voice`` on the mode's whole channel; a mode
        that does not transmit is refused by its name."""
        low, high = (occupied_hz(where.mode, self._settings.advanced) if where.mode in transmit.VOICE_MODES
                     else (0.0, 0.0))
        return transmit.check_voice(station, switch, remote, where.mode, where.frequency_hz + low,
                                    where.frequency_hz + high, plan)

    def release(self, device: str) -> None:
        if self._until is not None:
            return                      # an image ends by itself
        self._push.release(device, self._clock())

    def audio(self, device: str, block: np.ndarray) -> bool:
        """A block of ``device``'s audio at 12 kHz: whether it was
        transmitted; dropped otherwise."""
        now = self._clock()
        if not self._push.audio(device, now) or self._chain is None or self._modulator is None:
            return False
        if self._automatic.due(now):
            self._pending = np.concatenate([self._pending, self._identification_audio()])
        audio = self._chain.process(np.asarray(block, dtype=np.float64))
        if len(self._pending):          # the identification takes the voice's place while it lasts
            taken = self._pending[:len(audio)]
            audio = np.concatenate([taken, audio[len(taken):]])
            self._pending = self._pending[len(taken):]
        if isinstance(self._modulator, modulate.FmModulator):
            self._send(self._modulator.process(audio, burst=self._burst))
        else:
            self._send(self._modulator.process(audio))
        return True

    def tick(self) -> None:
        now = self._clock()
        session = self._push.session
        if self._until is not None and session is not None:
            if now >= self._until:
                self._send_image(now, whole=True)
                self._push.stop("sent", now)
            else:
                self._send_image(now)
                self._push.audio(session.device, now)     # its audio goes on: no silence
            return
        if self._burst and self._push.session is not None and now - self._push.session.started >= BURST_S:
            self._push.release(self._push.session.device, now)
            if self._push.session is not None:      # pressed in TOGGLE: the burst still ends
                self._push.stop("stopped", now)
            return
        self._push.tick(now)

    def stop(self, reason: str) -> None:
        """The engine ends the transmission: ``vfo``, ``device`` or ``stopped``."""
        self._push.stop(reason, self._clock())

    def _identification_audio(self) -> np.ndarray:
        try:
            return identification_audio(self._identification, self._call_sign, self._voice_id)
        except ValueError:
            return np.zeros(0)

    def _ended(self, session: transmit.Session, reason: str, now: float) -> None:
        modulator, planned, function = self._modulator, self._planned, self._function
        self._modulator = self._chain = self._planned = self._until = self._image = None
        self._pending = np.zeros(0)
        if modulator is None or planned is None:
            return
        if reason != "device" and function not in NAMED and self._automatic.ended(now):
            identification = self._identification_audio()
            if len(identification):
                self._send(modulator.process(identification))
        self._send(modulator.end())
        if self._identification.log:
            self._log(Logged(self._started_s, function, planned.frequency_hz, planned.mode, planned.shift_hz,
                             planned.tone_hz, max(0.0, now - session.started), session.device, reason))

