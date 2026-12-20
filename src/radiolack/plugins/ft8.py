"""FT8's decoding (docs/design/plugins.md, FT8 and WSPR's decoding): a
slot's audio at 12 kS/s, a USB receiver's from its dial frequency, into
the messages that it carries.

FT8, as "The FT4 and FT8 Communication Protocols" (QEX, July and August
2020) describes it: 79 symbols of 0.16 s, each one of 8 tones 6.25 Hz
apart, the first starting 0.5 s into each 15 s slot of UTC; three Costas
arrays of 7 symbols, at symbols 0, 36 and 72, and 58 data symbols of 3
bits each, Gray-coded, carrying a codeword of the (174, 91) code
(radiolack/plugins/ft8_ldpc.py), whose first 77 bits are the message
(radiolack/plugins/ft8_message.py).

Ported from ft8_lib, MIT, by Kārlis Goba, at its commit
9fec6ca39886edbf96f4f5e71edc76da5074e871 of 2025-08-23
(https://github.com/kgoba/ft8_lib), whose notice
radiolack/plugins/ft8_ldpc.py keeps: common/monitor.c's waterfall, the
power of each frequency in dB through a Hann window two symbols long,
every half symbol and every half tone; ft8/decode.c's candidates, scored
by how far each Costas array's tone stands above its neighbours in
frequency and time (``ft8_sync_score``), its soft bits, the largest
level among the tones whose Gray code gives a bit 1 less the largest
among those that give a 0, normalised to a variance of 24
(``ft8_extract_likelihood``, ``ftx_normalize_logl``), then belief
propagation and the CRC.

What differs from ft8_lib, so that NumPy runs it: the waterfall is one
array of steps of half a symbol by bins of half a tone, a step's frame
centred on a symbol that starts at that step; the scores of every
position are computed at once, and a candidate is a position whose score
stands highest among its eight neighbours, so that a strong signal takes
one place among the candidates where ft8_lib keeps every position; every
candidate is decoded at once (``ft8_ldpc.decode``); the time searched is
``search_s`` on either side of the signals' start, the audio given
beginning that long before it; the soft bits take the tones' amplitudes
where ft8_lib takes their power in dB, which finds a few more messages
near the threshold on the test modulator's; and the signal-to-noise
ratio, which
ft8_lib leaves out, is estimated in 2,500 Hz as WSJT-X reports it, the
decoded tones' power, over the symbol's share of the window, against its
bins' median power while it is off the air.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import ft8_ldpc
from .ft8_message import Hashes, Message, unpack

RATE_HZ = 12_000
SYMBOL_SAMPLES = 1920                  # 0.16 s
SYMBOL_S = SYMBOL_SAMPLES / RATE_HZ
TONE_HZ = RATE_HZ / SYMBOL_SAMPLES     # 6.25 Hz
SLOT_S = 15.0
START_S = 0.5                          # the first symbol's start in its slot
SYMBOLS = 79
COSTAS = (3, 1, 4, 0, 6, 5, 2)
COSTAS_AT = (0, 36, 72)
GRAY = (0, 1, 3, 2, 5, 6, 4, 7)        # three bits' value to its tone
DATA_SYMBOLS = tuple(k + 7 if k < 29 else k + 14 for k in range(58))

STEP = SYMBOL_SAMPLES // 2             # half a symbol
FRAME = 2 * SYMBOL_SAMPLES             # the Hann window, two symbols
BIN_HZ = RATE_HZ / FRAME               # half a tone, 3.125 Hz
SEARCH_S = 2.5
LOW_HZ = 100.0
HIGH_HZ = 3_100.0
MIN_SCORE_DB = 2.5
MAX_CANDIDATES = 200
SNR_BANDWIDTH_HZ = 2_500.0
WINDOW_ENBW = 1.5                      # a Hann window's noise bandwidth, in bins
SYMBOL_SHARE = 0.5 + 1 / math.pi       # a symbol's share of the window's weights, centred in it
SNR_LOWEST_DB = -30
QUIET_STEPS = 10                       # the steps off the air that give a signal's noise


@dataclass(frozen=True)
class Decode:
    """A message decoded: what it says, its tone 0's audio frequency, its
    start against the slot's 0.5 s, its signal-to-noise ratio in 2,500 Hz,
    its candidate's score and its 79 tones."""

    message: Message
    frequency_hz: float
    dt_s: float
    snr_db: int
    score_db: float
    tones: tuple[int, ...]


def audio_samples(search_s: float = SEARCH_S) -> int:
    """The samples of audio that a slot needs, from ``search_s`` before its
    signals' start, 0.5 s into the slot, to the end of a signal that starts
    ``search_s`` late."""
    return int(round(2 * search_s * RATE_HZ)) + SYMBOLS * SYMBOL_SAMPLES + STEP


def waterfall(audio: np.ndarray) -> np.ndarray:
    """The power of each 3.125 Hz bin at every half symbol, linear; step s
    centred on the symbol that starts at sample ``s * STEP``."""
    audio = np.asarray(audio, dtype=np.float64)
    padded = np.concatenate([np.zeros(STEP), audio, np.zeros(FRAME)])
    steps = max(0, (len(audio) + STEP) // STEP)
    frames = np.lib.stride_tricks.sliding_window_view(padded, FRAME)[::STEP][:steps]
    window = np.hanning(FRAME + 1)[:FRAME]
    spectra = np.fft.rfft(frames * window, axis=1)
    return spectra.real ** 2 + spectra.imag ** 2


def tones_of(bits: np.ndarray) -> tuple[int, ...]:
    """A codeword's 174 bits into its 79 tones."""
    tones = [0] * SYMBOLS
    for at in COSTAS_AT:
        for k, tone in enumerate(COSTAS):
            tones[at + k] = tone
    for k, symbol in enumerate(DATA_SYMBOLS):
        value = int(bits[3 * k]) * 4 + int(bits[3 * k + 1]) * 2 + int(bits[3 * k + 2])
        tones[symbol] = GRAY[value]
    return tuple(tones)


class Decoder:
    """Decodes FT8's slots, keeping the call signs heard by their hashes."""

    def __init__(self, hashes: Hashes | None = None, *, search_s: float = SEARCH_S,
                 low_hz: float = LOW_HZ, high_hz: float = HIGH_HZ,
                 min_score_db: float = MIN_SCORE_DB, max_candidates: int = MAX_CANDIDATES,
                 iterations: int = ft8_ldpc.ITERATIONS) -> None:
        self.hashes = hashes if hashes is not None else Hashes()
        self.search_s = search_s
        self.low_hz = low_hz
        self.high_hz = high_hz
        self.min_score_db = min_score_db
        self.max_candidates = max_candidates
        self.iterations = iterations

    def candidates(self, power_db: np.ndarray) -> list[tuple[float, int, int]]:
        """The positions, step and bin of tone 0, whose Costas arrays stand
        out most, best first, with their scores in dB."""
        steps, bins = power_db.shape
        last_start = int(round(2 * self.search_s / (STEP / RATE_HZ)))
        span = 2 * (SYMBOLS - 1)
        starts = min(last_start + 1, steps - span - 2)
        low = max(1, int(math.ceil(self.low_hz / BIN_HZ)))
        high = min(bins - 2 * 7 - 2, int(self.high_hz / BIN_HZ))
        if starts < 1 or high <= low:
            return []
        total = np.zeros((starts, high - low))
        count = 0
        for at in COSTAS_AT:
            for k, tone in enumerate(COSTAS):
                s = 2 * (at + k)
                f = 2 * tone
                here = power_db[s:s + starts, low + f:high + f]
                if tone > 0:
                    total += here - power_db[s:s + starts, low + f - 2:high + f - 2]
                    count += 1
                if tone < 7:
                    total += here - power_db[s:s + starts, low + f + 2:high + f + 2]
                    count += 1
                if k > 0 and s >= 2:
                    total += here - power_db[s - 2:s - 2 + starts, low + f:high + f]
                    count += 1
                if k < 6:
                    total += here - power_db[s + 2:s + 2 + starts, low + f:high + f]
                    count += 1
        score = total / count
        padded = np.pad(score, 1, constant_values=-np.inf)
        peak = np.ones(score.shape, dtype=bool)
        for ds in (-1, 0, 1):
            for df in (-1, 0, 1):
                if ds or df:
                    neighbour = padded[1 + ds:1 + ds + score.shape[0], 1 + df:1 + df + score.shape[1]]
                    peak &= score >= neighbour
        peak &= score >= self.min_score_db
        at_s, at_f = np.nonzero(peak)
        values = score[at_s, at_f]
        order = np.argsort(-values, kind="stable")[:self.max_candidates]
        return [(float(values[i]), int(at_s[i]), int(at_f[i]) + low) for i in order]

    def decode(self, audio: np.ndarray) -> list[Decode]:
        """A slot's audio, beginning ``search_s`` before its signals' start,
        0.5 s into the slot, into its messages, each once, the best
        candidate's."""
        power = waterfall(audio)
        if power.shape[0] < 2 * SYMBOLS:
            return []
        power_db = 10 * np.log10(power + 1e-30)
        found = self.candidates(power_db)
        if not found:
            return []
        steps = np.array([s for _, s, _ in found])
        firsts = np.array([f for _, _, f in found])
        rows = steps[:, None] + 2 * np.array(DATA_SYMBOLS)[None, :]              # (n, 58)
        cols = firsts[:, None, None] + 2 * np.array(GRAY)[None, None, :]         # (n, 1, 8)
        tones = np.sqrt(power)[rows[:, :, None], cols]                           # (n, 58, 8), amplitudes
        llrs = np.empty((len(found), 58, 3))
        llrs[:, :, 0] = tones[:, :, 4:].max(axis=2) - tones[:, :, :4].max(axis=2)
        llrs[:, :, 1] = (tones[:, :, [2, 3, 6, 7]].max(axis=2)
                         - tones[:, :, [0, 1, 4, 5]].max(axis=2))
        llrs[:, :, 2] = (tones[:, :, [1, 3, 5, 7]].max(axis=2)
                         - tones[:, :, [0, 2, 4, 6]].max(axis=2))
        llrs = llrs.reshape(len(found), ft8_ldpc.N)
        variance = llrs.var(axis=1)
        llrs *= np.sqrt(24.0 / np.maximum(variance, 1e-12))[:, None]
        bits, ok = ft8_ldpc.decode(llrs, self.iterations)
        decodes: list[Decode] = []
        seen: set[bytes] = set()
        for index in np.nonzero(ok)[0]:
            word = bits[index]
            if not ft8_ldpc.crc_matches(word):
                continue
            payload = word[:ft8_ldpc.MESSAGE_BITS].tobytes()
            if payload in seen:
                continue
            message = unpack(list(word[:ft8_ldpc.MESSAGE_BITS]), self.hashes)
            if message is None:
                continue
            seen.add(payload)
            score, step, first = found[index]
            symbol_tones = tones_of(word)
            decodes.append(Decode(
                message=message,
                frequency_hz=first * BIN_HZ,
                dt_s=round(step * STEP / RATE_HZ - self.search_s, 2),
                snr_db=self._snr(power, step, first, symbol_tones),
                score_db=round(score, 1),
                tones=symbol_tones,
            ))
        return decodes

    @staticmethod
    def _snr(power: np.ndarray, step: int, first: int, tones: tuple[int, ...]) -> int:
        """The SNR in 2,500 Hz of the signal whose symbols start at ``step``
        on ``first``'s tones: its tones' power over the noise of its bins
        while it is off the air, before its start and after its end, or
        throughout the slot when too little of it is off the air."""
        rows = step + 2 * np.arange(SYMBOLS)
        cols = first + 2 * np.array(tones)
        signal = power[rows, cols].mean() / SYMBOL_SHARE ** 2
        band = power[:, first:first + 15]
        quiet = np.concatenate([band[:max(0, step - 2)], band[step + 2 * SYMBOLS + 2:]])
        floor = float(np.median(quiet if len(quiet) >= QUIET_STEPS else band)) / math.log(2)
        excess = signal - floor
        if excess <= 0 or floor <= 0:
            return SNR_LOWEST_DB
        snr = 10 * math.log10(excess / (floor * SNR_BANDWIDTH_HZ / (BIN_HZ * WINDOW_ENBW)))
        return max(SNR_LOWEST_DB, int(round(snr)))
