"""AFSK at 1200 bauds (Bell 202), a block that the plugins share
(docs/design/plugins.md, APRS, Decoding): the tones of 1200 Hz (mark) and
2200 Hz (space) that a station's audio carries, turned into AX.25's
packets.

``AfskDemodulator`` takes audio at 12 kHz, ten samples a bit, block after
block, and returns the packets that ``ax25.HdlcDecoder`` accepts from its
decisions:

1. Each tone's amplitude: the audio mixed down by the tone's frequency and
   summed over 12 samples, 1.2 bits, whose response falls to nothing
   1000 Hz away, at the other tone.
2. Each amplitude divided by its own highest over the latest eight bits,
   longer than the seven bit periods that a flag holds one tone, so that
   their difference holds whatever the twist between the tones: a
   transmitter with or without pre-emphasis, heard through the VFO's
   de-emphasis or a flat discriminator, gives one tone up to 9 dB above
   the other. The difference, mark less space, is positive on a mark.
3. The bit clock, a digital phase-locked loop over the samples: each sign
   change of the difference, placed between its two samples, pulls the
   bit's phase towards a bit's edge by a share of its error; the tone is
   decided once a bit, at its middle.

``FmAudio`` makes that audio from a channel's samples, for a plugin that
takes a channel rather than the VFO's audio: the phase's step from one
sample to the next, then a band-pass filter down to 12 kHz, which keeps
the tones and takes away the offset that a carrier off the channel's
centre leaves, as the Doppler of a satellite; no de-emphasis and no
squelch. NumPy does steps 1 and 2 and the discriminator; Python
runs the loop of step 3, 12,000 turns a second, and the decisions' 1,200.

The modulator goes the other way, for the transmit path
(docs/design/outputs-and-transmit.md, The path, step 5), which Radiolack
builds without transmitting: ``modulate`` gives the audio of frames, a
preamble of flags (TXDELAY), the frames and a tail of flags (TXTAIL), the
tones at equal levels and the phase continuous across bits, at any rate;
``fm`` gives that audio as FM's I/Q, 3 kHz of peak deviation, at an
offset from the centre, at the rate the audio has, through the voice's
modulators' frequency modulation (radiolack/modulate.py), without their
pre-emphasis and filters. Both are pure: their
output reaches no device, only the tests that read it back through
``AfskDemodulator`` and APRS's channel. The tests' own modulator
(tests/afsk_modulator.py) stays apart, to check this one.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from ..modulate import fm as frequency_modulation
from ..dsp import FftFilter, shaped
from .ax25 import HdlcDecoder, Packet, hdlc_bits, nrzi

MARK_HZ = 1200.0
SPACE_HZ = 2200.0
BAUD = 1200.0
AUDIO_RATE_HZ = 12_000.0
SUMMED = 12                 # samples each tone is summed over: nothing left of the other tone
NORMAL_BITS = 8             # each tone's amplitude divided by its highest over this many bits
LOOP_GAIN = 0.25            # the share of a sign change's error that the bit clock takes
AUDIO_BAND_HZ = (600.0, 3_000.0)    # FmAudio's filter: the tones kept, the offset taken away,
AUDIO_TRANSITION_HZ = 400.0         # each edge spread over this
AUDIO_ATTENUATION_DB = 50.0
DEVIATION_HZ = 3_000.0              # FM's peak deviation, for APRS's 12.5 kHz channels
TXDELAY_S = 0.3                     # the flags before the frames, while the receivers open their squelch
TXTAIL_S = 0.1                      # the flags after them
FLAG_S = 8 / BAUD                   # a flag's time on the air


class AfskDemodulator:
    """Packets from audio at 12 kHz (module docstring). ``process`` takes
    the audio, floats about -1 to 1, continuing the previous blocks, and
    returns the packets that end within it, each with where it ended, in
    samples since the first block."""

    def __init__(self, rate_hz: float = AUDIO_RATE_HZ, loop_gain: float = LOOP_GAIN) -> None:
        if rate_hz != AUDIO_RATE_HZ:
            raise ValueError(f"AFSK is demodulated at {AUDIO_RATE_HZ:g} Hz, not {rate_hz:g}")
        self.rate_hz = rate_hz
        self._loop_gain = loop_gain
        self._step = BAUD / rate_hz
        # The mixers' turns: a whole number of each tone's cycles fits 60 samples.
        period = 60
        turns = np.arange(period) / rate_hz
        self._mark_turn = np.exp(-2j * math.pi * MARK_HZ * turns)
        self._space_turn = np.exp(-2j * math.pi * SPACE_HZ * turns)
        self._period = period
        self._window = round(NORMAL_BITS * rate_hz / BAUD)
        self._mixed = np.zeros((2, SUMMED - 1), np.complex128)     # the latest mixed samples, for the sums
        self._amplitudes = np.zeros((2, self._window - 1))          # the latest amplitudes, for the highest
        self._samples = 0           # samples taken since the start
        self._previous = 0.0        # the latest difference
        self._phase = 0.0           # the bit's phase: 0 at its edge, 0.5 at its middle
        self._decided = False       # whether this bit's tone is decided
        self._hdlc = HdlcDecoder()

    def process(self, audio: np.ndarray) -> list[Packet]:
        audio = np.asarray(audio, np.float64)
        if not len(audio):
            return []
        difference = self._difference(audio)
        packets = []
        push = self._hdlc.push
        phase, previous, decided = self._phase, self._previous, self._decided
        step, gain, first = self._step, self._loop_gain, self._samples
        for index, value in enumerate(difference.tolist()):
            phase += step
            if (value >= 0) != (previous >= 0):
                # The sign changed between the two samples: there, a bit's edge.
                at = phase - step * value / (value - previous)
                phase -= gain * (at - round(at))
            if not decided and phase >= 0.5:
                decided = True
                packet = push(value >= 0, first + index)
                if packet is not None:
                    packets.append(packet)
            if phase >= 1.0:
                phase -= 1.0
                decided = False
            previous = value
        self._phase, self._previous, self._decided = phase, previous, decided
        self._samples += len(audio)
        return packets

    def _difference(self, audio: np.ndarray) -> np.ndarray:
        """Mark's amplitude less space's, each over its own highest."""
        turn = (self._samples + np.arange(len(audio))) % self._period
        mixed = np.stack((audio * self._mark_turn[turn], audio * self._space_turn[turn]))
        joined = np.concatenate((self._mixed, mixed), axis=1)
        self._mixed = joined[:, -(SUMMED - 1):]
        sums = np.cumsum(np.concatenate((np.zeros((2, 1)), joined), axis=1), axis=1)
        amplitudes = np.abs(sums[:, SUMMED:] - sums[:, :-SUMMED])
        joined = np.concatenate((self._amplitudes, amplitudes), axis=1)
        self._amplitudes = joined[:, -(self._window - 1):]
        highest = sliding_window_view(joined, self._window, axis=1).max(axis=2)
        normal = amplitudes / np.maximum(highest, 1e-12)
        return normal[0] - normal[1]


class FmAudio:
    """A channel's FM, demodulated into audio at 12 kHz (module
    docstring): ``rate_hz`` must be a whole multiple of it."""

    def __init__(self, rate_hz: float) -> None:
        down = rate_hz / AUDIO_RATE_HZ
        if down != int(down) or down < 1:
            raise ValueError(f"a channel at {rate_hz:g} Hz does not come down to {AUDIO_RATE_HZ:g} Hz")
        self.rate_hz = rate_hz
        low, high = AUDIO_BAND_HZ
        taps = shaped(lambda frequency: ((frequency >= low) & (frequency <= high)).astype(np.float64),
                      AUDIO_TRANSITION_HZ, rate_hz, AUDIO_ATTENUATION_DB)
        self._filter = FftFilter(taps, rate_hz, down=int(down))
        self._latest = np.complex64(0)

    def process(self, channel: np.ndarray) -> np.ndarray:
        """The audio of ``channel``'s samples, continuing the previous ones:
        the phase's step in radians a sample, filtered."""
        if not len(channel):
            return np.zeros(0)
        channel = np.asarray(channel, np.complex64)
        previous = np.concatenate(([self._latest], channel[:-1]))
        self._latest = channel[-1]
        steps = np.angle(channel * np.conj(previous)).astype(np.float32)
        return self._filter.process(steps).real.astype(np.float64)


def _bits(frames: Sequence[bytes], txdelay_s: float, txtail_s: float) -> np.ndarray:
    """The HDLC bits of ``frames`` with a preamble of ``txdelay_s`` and a
    tail of ``txtail_s``, a flag each at least."""
    return hdlc_bits(frames, max(1, math.ceil(txdelay_s / FLAG_S)), max(1, math.ceil(txtail_s / FLAG_S)))


def airtime(frames: Sequence[bytes], txdelay_s: float = TXDELAY_S, txtail_s: float = TXTAIL_S) -> float:
    """How long ``modulate`` keeps ``frames`` on the air, in seconds: the
    channel access's measure of a transmission (transmit.Channel)."""
    return len(_bits(frames, txdelay_s, txtail_s)) / BAUD


def modulate(frames: Sequence[bytes], rate_hz: float, txdelay_s: float = TXDELAY_S,
             txtail_s: float = TXTAIL_S) -> np.ndarray:
    """The AFSK audio of ``frames``, each without its FCS, at ``rate_hz``
    (module docstring): from -1 to 1, the preamble and the tail at least a
    flag each, the first bit from the first sample."""
    if not frames:
        raise ValueError("nothing to modulate")
    if rate_hz < 2 * SPACE_HZ:
        raise ValueError(f"AFSK's space tone needs more than {2 * SPACE_HZ:g} Hz, not {rate_hz:g}")
    tones = nrzi(_bits(frames, txdelay_s, txtail_s))
    count = math.ceil(len(tones) * rate_hz / BAUD)
    bit = np.minimum((np.arange(count) * BAUD / rate_hz).astype(np.int64), len(tones) - 1)
    frequency = np.where(tones[bit], MARK_HZ, SPACE_HZ)
    phase = 2 * math.pi * (np.cumsum(frequency) - frequency[0]) / rate_hz
    return np.sin(phase)


def fm(audio: np.ndarray, rate_hz: float, offset_hz: float = 0.0,
       deviation_hz: float = DEVIATION_HZ) -> np.ndarray:
    """``audio``, from -1 to 1, as FM's complex samples at ``rate_hz``,
    ``offset_hz`` from the centre, its peak ``deviation_hz``; unit
    amplitude, the transmitter's level being its gain's."""
    if abs(offset_hz) + deviation_hz + SPACE_HZ >= rate_hz / 2:
        raise ValueError(f"FM at {offset_hz:g} Hz does not fit within {rate_hz:g} Hz")
    return frequency_modulation(audio, rate_hz, offset_hz, deviation_hz)
