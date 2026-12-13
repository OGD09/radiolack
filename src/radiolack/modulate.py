"""The modulators (docs/design/outputs-and-transmit.md, Part 3, The
modulators), built behind the transmit gate: Radiolack does not transmit.
Their output reaches no device, only the tests that read it back through
Radiolack's own demodulators (demod.py).

Audio at 12 kHz, floats from -1 to 1, into complex samples at a device's
rate, ``offset_hz`` from its centre, the level left to the transmitter's
gain, block after block, each modulator keeping its filters, phases and
level from one block to the next; ``end`` gives what its filters still
hold, and ``transmission`` a whole recording at once:

- ``Chain``, the voice's fixed chain before the modulators: a band-pass
  from 300 Hz to 2700 Hz, 3000 Hz in FM, with Advanced's bass and
  treble (``Advanced``); an automatic level, slow to rise and quick to
  fall, whose compression Advanced chooses; and a peak limiter. SSTV's
  images and the CW identification go to the modulators without it.
- ``FmModulator``: a pre-emphasis of 750 µs, unit gain at 1 kHz as the
  receiver's de-emphasis has, then a clipper and a filter that keep the
  deviation within its peak, 2.5 kHz by default or 5 kHz, and the audio
  within 3 kHz; a CTCSS tone added after them at 10% of the deviation,
  the audio taking the rest; and the 1750 Hz burst, which takes the
  audio's place while asked. ``fm``, the frequency modulation itself, of
  a signal at the device's rate, is what APRS's ``afsk.fm`` calls.
- ``SsbModulator``: the upper or lower sideband, from the audio's
  analytic signal, which a complex band-pass filter from 300 Hz to
  2700 Hz gives, a Hilbert transformer's FIR form, the other sideband
  suppressed by the filter's 70 dB; the envelope limited and filtered
  again, twice, under full scale by the filter's overshoot, so that the
  other sideband stays suppressed however loud the audio.
- ``AmModulator``: the carrier and both sidebands, modulated at 90% at
  most, the audio clipped and filtered again within 2.7 kHz, twice, under
  full scale by the filter's overshoot.
- ``morse``, the CW identification's audio: a call sign in Morse as a
  keyed tone at the pitch and speed set, each edge shaped over 5 ms, sent
  through the voice's modulator.

The modulators work at 12 kHz, then ``_Upsampler`` brings the audio, or
SSB's and AM's complex baseband, to the device's rate in two steps: to
192 kHz, fifteen zeros after each sample and a low-pass filter
(dsp.FftFilter) that keeps 3.5 kHz and removes the images from 8.5 kHz;
then to any rate by a straight line between two samples, which costs a
few operations a sample, its droop within 3.5 kHz a hundredth of a
decibel and its images, about the multiples of 192 kHz, 70 dB down for
a signal 3.5 kHz wide. FM integrates its phase at 192 kHz, where its
channel fits, before the second step, and keeps its envelope constant
after it; SSB's and AM's baseband takes both steps; each is then moved
to its offset (``_Mixer``). What lies beyond 25 kHz of the offset stays
60 dB under the whole, which the tests measure at 2.4 MS/s.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

import numpy as np

from .dsp import FftFilter, lowpass, shaped

AUDIO_RATE_HZ = 12_000.0
MODES = ("NFM", "USB", "LSB", "AM")             # the VFO's modes that transmit
VOICE_BAND_HZ = (300.0, 2_700.0)                # the chain's band-pass, SSB's and AM's
FM_BAND_HZ = (300.0, 3_000.0)                   # the chain's band-pass in FM, and FM's audio
BAND_TRANSITION_HZ = 200.0                      # each edge of those spread over this
BAND_ATTENUATION_DB = 50.0
# Advanced's settings (Part 3, The voice's settings).
COMPRESSIONS = ("Off", "Light", "Strong")
COMPRESSION_RATIOS = {"Off": 1.0, "Light": 2.0, "Strong": 4.0}
TONE_RANGE_DB = (-6.0, 6.0)                     # Bass and Treble
BASS_HZ = 500.0                                 # the bass shelf's corner, its full gain below
TREBLE_HZ = 2_000.0                             # the treble shelf's corner, its full gain above
DEVIATIONS_HZ = (2_500.0, 5_000.0)              # FM's peak deviation: 12.5 kHz and 25 kHz channels
# The automatic level.
LEVEL_FRAME = 12                                # samples, a millisecond, of which each peak is taken
TARGET_DB = -6.0                                # the level that compression brings the voice's peaks towards
FLOOR_DB = -40.0                                # quieter than this is not raised further: noise, a pause
MAX_GAIN_DB = 20.0
MIN_GAIN_DB = -30.0
ATTACK_S = 0.002                                # the gain falls this quickly on a louder voice
RELEASE_S = 0.5                                 # and rises this slowly after it
# FM.
PREEMPHASIS_S = 750e-6                          # NFM's, as demod.DEEMPHASIS_S takes it away
PREEMPHASIS_REFERENCE_HZ = 1_000.0              # unit gain there
TONE_SHARE = 0.1                                # the CTCSS tone's share of the deviation
TONE_RANGE_HZ = (67.0, 254.1)                   # CTCSS's tones, as the satellites' file reads them
# The 50 standard CTCSS tones (EIA/TIA-603), which the Voice card offers.
CTCSS_TONES_HZ: Final = (
    67.0, 69.3, 71.9, 74.4, 77.0, 79.7, 82.5, 85.4, 88.5, 91.5,
    94.8, 97.4, 100.0, 103.5, 107.2, 110.9, 114.8, 118.8, 123.0, 127.3,
    131.8, 136.5, 141.3, 146.2, 151.4, 156.7, 159.8, 162.2, 165.5, 167.9,
    171.3, 173.8, 177.3, 179.9, 183.5, 186.2, 189.9, 192.8, 196.6, 199.5,
    203.5, 206.5, 210.7, 218.1, 225.7, 229.1, 233.6, 241.8, 250.3, 254.1,
)
BURST_HZ = 1_750.0
BURST_SHARE = 0.8                               # the burst's peak, of the deviation, after the pre-emphasis
# SSB.
SSB_LIMIT = 0.75                                # the envelope's limit before each filter, under full scale by
SSB_PASSES = 2                                  # the filters' overshoot, these many times limited and filtered
# AM.
AM_DEPTH = 0.9                                  # the modulation's deepest
AM_LIMIT = 0.8                                  # the audio's clipping before each filter, under full scale by
AM_PASSES = 2                                   # the filters' overshoot, these many times clipped and filtered
# The step up to the device's rate.
UPSAMPLE_FACTOR = 16                            # 12 kHz to 192 kHz first, filtered,
UPSAMPLE_CUTOFF_HZ = 6_000.0                    # half gain there: flat to 3.5 kHz,
UPSAMPLE_TRANSITION_HZ = 5_000.0                # nothing from 8.5 kHz, where the first image begins
UPSAMPLE_ATTENUATION_DB = 70.0                  # then linearly to the device's rate
MIN_RATE_HZ = 24_000.0
# CW identification (Part 3, Identification).
CW_SPEED_RANGE_WPM = (15, 30)
CW_PITCH_RANGE_HZ = (600.0, 1_000.0)
CW_EDGE_S = 0.005
# International Morse code (ITU-R M.1677-1): the characters of a call sign.
MORSE: Final = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....",
    "I": "..", "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.",
    "Q": "--.-", "R": ".-.", "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
    "Y": "-.--", "Z": "--..", "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-",
    "5": ".....", "6": "-....", "7": "--...", "8": "---..", "9": "----.", "/": "-..-.",
}


@dataclass(frozen=True)
class Advanced:
    """The Voice card's Advanced settings that the chain and FM take:
    ``compression``, one of ``COMPRESSIONS``, ``bass_db`` and
    ``treble_db`` within ``TONE_RANGE_DB``, and FM's ``deviation_hz``, one
    of ``DEVIATIONS_HZ``. Their defaults are the fixed chain's."""

    compression: str = "Light"
    bass_db: float = 0.0
    treble_db: float = 0.0
    deviation_hz: float = DEVIATIONS_HZ[0]

    def __post_init__(self) -> None:
        if self.compression not in COMPRESSIONS:
            raise ValueError(f"the compression must be one of {', '.join(COMPRESSIONS)}")
        low, high = TONE_RANGE_DB
        for name, value in (("bass", self.bass_db), ("treble", self.treble_db)):
            if not isinstance(value, (int, float)) or not low <= value <= high:
                raise ValueError(f"the {name} must lie between {low:g} and {high:g} dB")
        if self.deviation_hz not in DEVIATIONS_HZ:
            raise ValueError(f"FM's deviation must be one of {', '.join(f'{one:g}' for one in DEVIATIONS_HZ)} Hz")


ADVANCED: Final = Advanced()


def _band(band_hz: tuple[float, float]) -> Callable[[np.ndarray], np.ndarray]:
    low, high = band_hz
    return lambda frequency: ((frequency >= low) & (frequency <= high)).astype(np.float64)


def _preemphasis(frequency: np.ndarray | float) -> np.ndarray:
    """The pre-emphasis's gain, unit at its reference: the inverse of
    demod's NFM de-emphasis."""
    corner = 1 / (2 * math.pi * PREEMPHASIS_S)
    return np.sqrt((1 + (np.asarray(frequency) / corner) ** 2) / (1 + (PREEMPHASIS_REFERENCE_HZ / corner) ** 2))


def _taps(response: Callable[[np.ndarray], np.ndarray]) -> np.ndarray:
    return shaped(response, BAND_TRANSITION_HZ, AUDIO_RATE_HZ, BAND_ATTENUATION_DB)


def _audio(audio: np.ndarray) -> np.ndarray:
    """``audio`` as floats, refused unless one-dimensional and finite."""
    audio = np.asarray(audio, np.float64)
    if audio.ndim != 1:
        raise ValueError("audio is one channel of samples")
    if not np.all(np.isfinite(audio)):
        raise ValueError("audio holds a sample that is not a number")
    return audio


class Chain:
    """The voice's fixed chain (module docstring), for ``mode``, one of
    ``MODES``, with ``advanced``'s settings: ``process`` takes the
    microphone's audio at 12 kHz and returns as many samples, from -1 to
    1, its filter's delay behind."""

    def __init__(self, mode: str, advanced: Advanced = ADVANCED) -> None:
        if mode not in MODES:
            raise ValueError(f"the voice is transmitted in {', '.join(MODES)}, not {mode}")
        band = _band(FM_BAND_HZ if mode == "NFM" else VOICE_BAND_HZ)

        def response(frequency: np.ndarray) -> np.ndarray:
            low = 1 / (1 + (frequency / BASS_HZ) ** 2)
            high = 1 - 1 / (1 + (frequency / TREBLE_HZ) ** 2)
            return band(frequency) * 10 ** ((advanced.bass_db * low + advanced.treble_db * high) / 20)

        taps = _taps(response)
        self._filter = FftFilter(taps, AUDIO_RATE_HZ)
        self.delay = (len(taps) - 1) // 2
        self._slope = 1 - 1 / COMPRESSION_RATIOS[advanced.compression]
        self._attack = 1 - math.exp(-LEVEL_FRAME / AUDIO_RATE_HZ / ATTACK_S)
        self._release = 1 - math.exp(-LEVEL_FRAME / AUDIO_RATE_HZ / RELEASE_S)
        self._envelope = 10 ** (FLOOR_DB / 20)
        self._gain_db = 0.0

    def process(self, audio: np.ndarray) -> np.ndarray:
        audio = np.clip(_audio(audio), -1.0, 1.0)
        if not len(audio):
            return np.zeros(0)
        filtered = self._filter.process(audio).real.astype(np.float64)
        frames = math.ceil(len(filtered) / LEVEL_FRAME)
        padded = np.zeros(frames * LEVEL_FRAME)
        padded[:len(filtered)] = np.abs(filtered)
        peaks = padded.reshape(frames, LEVEL_FRAME).max(axis=1).tolist()
        floor = 10 ** (FLOOR_DB / 20)
        envelope, gains = self._envelope, []
        for peak in peaks:
            envelope += (peak - envelope) * (self._attack if peak > envelope else self._release)
            level_db = 20 * math.log10(max(envelope, floor))
            gains.append(min(max((TARGET_DB - level_db) * self._slope, MIN_GAIN_DB), MAX_GAIN_DB))
        # Each frame's gain reached at its end, from the previous one's, in a straight line.
        ends = np.minimum(np.arange(1, frames + 1) * LEVEL_FRAME, len(filtered)) - 1
        gain_db = np.interp(np.arange(len(filtered)), np.concatenate(([-1], ends)),
                            np.concatenate(([self._gain_db], gains)))
        self._envelope, self._gain_db = envelope, gains[-1]
        return np.clip(filtered * 10 ** (gain_db / 20), -1.0, 1.0)


class _Upsampler:
    """Audio, or a complex baseband, at 12 kHz to ``rate_hz`` (module
    docstring), in its two steps, ``raised`` then ``spread``, their delay
    ``delay`` samples of 12 kHz at most."""

    def __init__(self, rate_hz: float) -> None:
        if not rate_hz >= MIN_RATE_HZ or not math.isfinite(rate_hz):
            raise ValueError(f"a device's rate is {MIN_RATE_HZ:g} Hz at least, not {rate_hz:g}")
        intermediate_hz = AUDIO_RATE_HZ * UPSAMPLE_FACTOR
        taps = lowpass(UPSAMPLE_CUTOFF_HZ, UPSAMPLE_TRANSITION_HZ, intermediate_hz,
                       UPSAMPLE_ATTENUATION_DB) * UPSAMPLE_FACTOR
        self._filter = FftFilter(taps, intermediate_hz)
        self._step = intermediate_hz / rate_hz      # intermediate samples between two of the device's
        self._position = 0.0        # the next output's, from the latest intermediate sample of the previous block
        self._latest: np.complex128 | None = None      # none before the first block
        self.delay = math.ceil(len(taps) / UPSAMPLE_FACTOR) + 1

    def raised(self, values: np.ndarray) -> np.ndarray:
        """``values`` at 12 kHz at the first step's 192 kHz, filtered."""
        stuffed = np.zeros(len(values) * UPSAMPLE_FACTOR, np.complex64)
        stuffed[::UPSAMPLE_FACTOR] = values
        return self._filter.process(stuffed).astype(np.complex128)

    def spread(self, values: np.ndarray) -> np.ndarray:
        """``values`` at 192 kHz at the device's rate: a straight line
        between each two, continuing the previous ones."""
        joined = values if self._latest is None else np.concatenate(([self._latest], values))
        last = len(joined) - 1
        if last < 1:
            return np.zeros(0, np.complex64)
        count = math.floor((last - self._position) / self._step) + 1 if self._position < last else 0
        positions = self._position + np.arange(count) * self._step
        below = np.minimum(positions.astype(np.int64), last - 1)
        fraction = positions - below
        output = joined[below] * (1 - fraction) + joined[below + 1] * fraction
        self._position += count * self._step - last
        self._latest = joined[-1]
        return output.astype(np.complex64)


class _Mixer:
    """Moves samples at ``rate_hz`` up by ``offset_hz``, its phase carried
    from one block to the next: a table of a few thousand turns, each
    repeated after the turn of its row's start, which costs a product a
    sample rather than an exponential."""

    ROW = 4096

    def __init__(self, rate_hz: float, offset_hz: float) -> None:
        self._step = offset_hz / rate_hz                    # cycles a sample
        self._table = np.exp(2j * np.pi * self._step * np.arange(self.ROW))
        self._cycles = 0.0

    def process(self, samples: np.ndarray) -> np.ndarray:
        count = len(samples)
        rows = -(-count // self.ROW)
        starts = (self._cycles + self._step * self.ROW * np.arange(rows)) % 1.0
        turns = (np.exp(2j * np.pi * starts)[:, np.newaxis] * self._table).reshape(-1)[:count]
        self._cycles = (self._cycles + self._step * count) % 1.0
        return (samples * turns).astype(np.complex64)


def _fm(modulating: np.ndarray, rate_hz: float, offset_hz: float, deviation_hz: float,
        phase: float) -> tuple[np.ndarray, float]:
    """``fm``'s samples, and the phase that the next ones start from."""
    steps = 2 * math.pi * (offset_hz + deviation_hz * np.asarray(modulating, np.float64)) / rate_hz
    phases = phase + np.cumsum(steps)
    end = float(phases[-1]) % (2 * math.pi) if len(phases) else phase
    return np.exp(1j * phases).astype(np.complex64), end


def fm(modulating: np.ndarray, rate_hz: float, offset_hz: float, deviation_hz: float) -> np.ndarray:
    """``modulating``, from -1 to 1 at ``rate_hz``, as FM's complex samples
    at that rate, ``offset_hz`` from the centre and ``deviation_hz`` at
    full scale; unit amplitude, the transmitter's level being its gain's."""
    return _fm(modulating, rate_hz, offset_hz, deviation_hz, 0.0)[0]


class _Modulator:
    """What the modulators share: the step up to ``rate_hz`` and the shift
    to ``offset_hz``, refused where the channel, ``half_hz`` on each side
    of the offset, would not fit within the device's band."""

    mode = ""

    def __init__(self, rate_hz: float, offset_hz: float, half_hz: float) -> None:
        if not math.isfinite(offset_hz) or abs(offset_hz) + half_hz >= rate_hz / 2:
            raise ValueError(f"{self.mode} at {offset_hz:g} Hz does not fit within {rate_hz:g} Hz")
        self.rate_hz, self.offset_hz = float(rate_hz), float(offset_hz)
        self._up = _Upsampler(rate_hz)
        self._mixer = _Mixer(rate_hz, offset_hz)
        self._held = 0              # samples of 12 kHz that the filters hold before the device's rate

    def end(self) -> np.ndarray:
        """What the filters still hold, once the audio has ended: silence
        pushed through them."""
        return self.process(np.zeros(self._held + self._up.delay))

    def process(self, audio: np.ndarray) -> np.ndarray:
        raise NotImplementedError

    def _shifted(self, baseband: np.ndarray) -> np.ndarray:
        """A complex baseband at 12 kHz, at the device's rate and offset."""
        return self._mixer.process(self._up.spread(self._up.raised(baseband)))


class FmModulator(_Modulator):
    """FM (module docstring) at ``rate_hz``, ``offset_hz`` from the
    centre, its peak ``deviation_hz``, with the CTCSS tone ``tone_hz`` or
    none."""

    mode = "NFM"

    def __init__(self, rate_hz: float, offset_hz: float = 0.0, deviation_hz: float = DEVIATIONS_HZ[0],
                 tone_hz: float | None = None) -> None:
        if deviation_hz not in DEVIATIONS_HZ:
            raise ValueError(f"FM's deviation must be one of {', '.join(f'{one:g}' for one in DEVIATIONS_HZ)} Hz")
        if tone_hz is not None and not TONE_RANGE_HZ[0] <= tone_hz <= TONE_RANGE_HZ[1]:
            raise ValueError(f"a CTCSS tone lies between {TONE_RANGE_HZ[0]:g} and {TONE_RANGE_HZ[1]:g} Hz")
        super().__init__(rate_hz, offset_hz, deviation_hz + FM_BAND_HZ[1])
        self.deviation_hz, self.tone_hz = float(deviation_hz), tone_hz
        emphasis = _taps(lambda frequency: _band(FM_BAND_HZ)(frequency) * _preemphasis(frequency))
        splatter = _taps(_band(FM_BAND_HZ))
        self._emphasis = FftFilter(emphasis, AUDIO_RATE_HZ)
        self._splatter = FftFilter(splatter, AUDIO_RATE_HZ)
        self._held = (len(emphasis) + len(splatter)) // 2
        self._tone_phase = 0.0          # cycles
        self._burst_phase = 0.0         # cycles
        self._fm_phase = 0.0            # radians
        self._burst_level = BURST_SHARE / float(_preemphasis(BURST_HZ))

    def process(self, audio: np.ndarray, burst: bool = False) -> np.ndarray:
        """The samples of ``audio`` at 12 kHz, or with ``burst`` of the
        1750 Hz burst in its place, as long."""
        audio = np.clip(_audio(audio), -1.0, 1.0)
        count = len(audio)
        if not count:
            return np.zeros(0, np.complex64)
        if burst:
            cycles = self._burst_phase + np.arange(count) * BURST_HZ / AUDIO_RATE_HZ
            audio = self._burst_level * np.sin(2 * np.pi * cycles)
        self._burst_phase = (self._burst_phase + count * BURST_HZ / AUDIO_RATE_HZ) % 1.0
        emphasised = np.clip(self._emphasis.process(audio).real, -1.0, 1.0)
        voice = np.clip(self._splatter.process(emphasised).real.astype(np.float64), -1.0, 1.0)
        if self.tone_hz is not None:
            cycles = self._tone_phase + np.arange(count) * self.tone_hz / AUDIO_RATE_HZ
            self._tone_phase = (self._tone_phase + count * self.tone_hz / AUDIO_RATE_HZ) % 1.0
            voice = (1 - TONE_SHARE) * voice + TONE_SHARE * np.sin(2 * np.pi * cycles)
        # The frequency modulated at 192 kHz, where its channel fits, then brought to the device's rate.
        modulating = np.clip(self._up.raised(voice).real, -1.0, 1.0)
        baseband, self._fm_phase = _fm(modulating, AUDIO_RATE_HZ * UPSAMPLE_FACTOR, 0.0, self.deviation_hz,
                                       self._fm_phase)
        spread = self._up.spread(baseband)
        # A straight line between two points of the unit circle passes inside it: FM's envelope is constant.
        return self._mixer.process(spread / np.maximum(np.abs(spread), 1e-12))


class SsbModulator(_Modulator):
    """The upper sideband, or with ``lower`` the lower one (module
    docstring), at ``rate_hz``, its suppressed carrier ``offset_hz`` from
    the centre."""

    def __init__(self, rate_hz: float, offset_hz: float = 0.0, lower: bool = False) -> None:
        self.mode = "LSB" if lower else "USB"
        super().__init__(rate_hz, offset_hz, VOICE_BAND_HZ[1] + BAND_TRANSITION_HZ)
        low, high = VOICE_BAND_HZ
        # A low-pass as wide as the band, moved to its centre: complex taps that keep the positive side alone.
        taps = lowpass((high - low) / 2, BAND_TRANSITION_HZ, AUDIO_RATE_HZ, UPSAMPLE_ATTENUATION_DB)
        times = np.arange(len(taps)) - (len(taps) - 1) / 2
        analytic = taps * np.exp(2j * np.pi * (low + high) / 2 / AUDIO_RATE_HZ * times)
        self._lower = lower
        self._analytic = FftFilter(2 * analytic, AUDIO_RATE_HZ)     # twice: a real tone's whole amplitude
        self._splatters = [FftFilter(analytic, AUDIO_RATE_HZ) for _ in range(SSB_PASSES)]
        self._held = (1 + SSB_PASSES) * len(taps) // 2

    def process(self, audio: np.ndarray) -> np.ndarray:
        audio = np.clip(_audio(audio), -1.0, 1.0)
        if not len(audio):
            return np.zeros(0, np.complex64)
        sideband = self._analytic.process(audio)
        for splatter in self._splatters:
            sideband = splatter.process(_limited(sideband, SSB_LIMIT))
        sideband = _limited(sideband, 1.0)          # a guard: the filters' overshoot stays under it
        return self._shifted(np.conj(sideband) if self._lower else sideband)


def _limited(values: np.ndarray, limit: float) -> np.ndarray:
    """Complex ``values``, each no larger than ``limit``, its phase kept."""
    magnitude = np.abs(values)
    return values * (limit / np.maximum(magnitude, limit))


class AmModulator(_Modulator):
    """AM (module docstring) at ``rate_hz``, its carrier ``offset_hz``
    from the centre; full scale at the modulation's peaks."""

    mode = "AM"

    def __init__(self, rate_hz: float, offset_hz: float = 0.0) -> None:
        super().__init__(rate_hz, offset_hz, VOICE_BAND_HZ[1] + BAND_TRANSITION_HZ)
        taps = _taps(_band(VOICE_BAND_HZ))
        self._band = FftFilter(taps, AUDIO_RATE_HZ)
        self._splatters = [FftFilter(taps, AUDIO_RATE_HZ) for _ in range(AM_PASSES)]
        self._held = (1 + AM_PASSES) * len(taps) // 2

    def process(self, audio: np.ndarray) -> np.ndarray:
        audio = np.clip(_audio(audio), -1.0, 1.0)
        if not len(audio):
            return np.zeros(0, np.complex64)
        smooth = self._band.process(audio).real.astype(np.float64)
        for splatter in self._splatters:
            smooth = splatter.process(np.clip(smooth, -AM_LIMIT, AM_LIMIT)).real.astype(np.float64)
        envelope = (1 + AM_DEPTH * np.clip(smooth, -1.0, 1.0)) / (1 + AM_DEPTH)
        samples = self._shifted(envelope.astype(np.complex64))
        return samples / np.maximum(np.abs(samples), 1.0)      # a guard: the overshoot stays under it


Modulator = FmModulator | SsbModulator | AmModulator


def modulator(mode: str, rate_hz: float, offset_hz: float = 0.0, advanced: Advanced = ADVANCED,
              tone_hz: float | None = None) -> Modulator:
    """The modulator of ``mode``, one of ``MODES``, at ``rate_hz`` and
    ``offset_hz``; FM with ``advanced``'s deviation and the CTCSS tone
    ``tone_hz``, which no other mode takes."""
    if mode not in MODES:
        raise ValueError(f"the voice is transmitted in {', '.join(MODES)}, not {mode}")
    if tone_hz is not None and mode != "NFM":
        raise ValueError("a CTCSS tone goes with FM alone")
    if mode == "NFM":
        return FmModulator(rate_hz, offset_hz, advanced.deviation_hz, tone_hz)
    if mode == "AM":
        return AmModulator(rate_hz, offset_hz)
    return SsbModulator(rate_hz, offset_hz, lower=mode == "LSB")


def transmission(audio: np.ndarray, mode: str, rate_hz: float, offset_hz: float = 0.0,
                 advanced: Advanced = ADVANCED, tone_hz: float | None = None) -> np.ndarray:
    """A whole recording, ``audio`` at 12 kHz, as ``modulator``'s samples,
    what its filters hold at the end included."""
    one = modulator(mode, rate_hz, offset_hz, advanced, tone_hz)
    return np.concatenate((one.process(audio), one.end()))


def morse(call_sign: str, speed_wpm: int = 20, pitch_hz: float = 800.0, level: float = 0.5) -> np.ndarray:
    """``call_sign`` in Morse (module docstring), at 12 kHz: a dot of
    1.2 / ``speed_wpm`` seconds, PARIS's, a dash three, a dot's silence
    within a character and three between characters, a tone of
    ``pitch_hz`` at ``level`` of full scale, each edge a raised cosine of
    5 ms about the element's start and end, which keep their times; it
    starts and ends with half an edge's silence."""
    if not call_sign or any(character not in MORSE for character in call_sign):
        raise ValueError("a call sign in Morse holds upper-case letters, digits and slashes")
    low, high = CW_SPEED_RANGE_WPM
    if not isinstance(speed_wpm, int) or not low <= speed_wpm <= high:
        raise ValueError(f"CW's speed lies between {low} and {high} words a minute")
    if not CW_PITCH_RANGE_HZ[0] <= pitch_hz <= CW_PITCH_RANGE_HZ[1]:
        raise ValueError(f"CW's pitch lies between {CW_PITCH_RANGE_HZ[0]:g} and {CW_PITCH_RANGE_HZ[1]:g} Hz")
    if not 0 < level <= 1:
        raise ValueError("CW's level lies above 0 and at most 1")
    dot = round(1.2 / speed_wpm * AUDIO_RATE_HZ)
    keyed: list[np.ndarray] = []
    for index, character in enumerate(call_sign):
        if index:
            keyed.append(np.zeros(3 * dot))
        for element, sign in enumerate(MORSE[character]):
            if element:
                keyed.append(np.zeros(dot))
            keyed.append(np.ones(dot if sign == "." else 3 * dot))
    edge = round(CW_EDGE_S * AUDIO_RATE_HZ)
    kernel = np.hanning(edge + 2)[1:-1]
    envelope = np.convolve(np.concatenate(keyed), kernel / kernel.sum())   # each edge centred on its time
    times = np.arange(len(envelope)) / AUDIO_RATE_HZ
    return level * envelope * np.sin(2 * np.pi * pitch_hz * times)
