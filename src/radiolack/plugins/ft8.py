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
bins' median power while it is off the air, both on the steps whose
whole window has audio (``sounding``): the silence that the plugin puts
in place of audio that never came is no noise.

FT4's decoder (radiolack/plugins/ft4.py) is this one on FT4's layout:
each mode's symbols, synchronisation, data symbols and Gray code are a
``Protocol``, which the waterfall, the candidates, the soft bits and the
SNR read, ``FT8`` by default.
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

BIN_HZ = RATE_HZ / (2 * SYMBOL_SAMPLES)   # the waterfall's bin, half a tone, 3.125 Hz
SEARCH_S = 2.5
LOW_HZ = 100.0
HIGH_HZ = 3_100.0
MIN_SCORE_DB = 2.5
MAX_CANDIDATES = 200
SNR_BANDWIDTH_HZ = 2_500.0
WINDOW_ENBW = 1.5                      # a Hann window's noise bandwidth, in its own bins, half a tone
SYMBOL_SHARE = 0.5 + 1 / math.pi       # a symbol's share of the window's weights, centred in it
SNR_LOWEST_DB = -30
QUIET_STEPS = 10                       # the steps off the air that give a signal's noise


@dataclass(frozen=True)
class Protocol:
    """A mode's layout: its symbol's samples at 12 kS/s, its symbols, its
    Costas arrays, each its first symbol and its tones, its data symbols
    in the codeword's order, its Gray code (a symbol's bits' value to its
    tone), the 77 bits XORed with the message (FT4's), or none, the time
    searched on either side of its signals' start, and the waterfall's
    steps a symbol and bins a tone."""

    name: str
    symbol_samples: int
    symbols: int
    sync: tuple[tuple[int, tuple[int, ...]], ...]
    data_symbols: tuple[int, ...]
    gray: tuple[int, ...]
    xor: tuple[int, ...] = ()
    search_s: float = SEARCH_S
    time_osr: int = 2
    freq_osr: int = 2

    @property
    def tones(self) -> int:
        return len(self.gray)

    @property
    def bits(self) -> int:
        """The bits that a symbol carries."""
        return self.tones.bit_length() - 1

    @property
    def step(self) -> int:
        """The waterfall's step, a share of a symbol."""
        return self.symbol_samples // self.time_osr

    @property
    def bin_hz(self) -> float:
        """The waterfall's bin, a share of a tone."""
        return RATE_HZ / (self.freq_osr * self.symbol_samples)


FT8 = Protocol("FT8", SYMBOL_SAMPLES, SYMBOLS, tuple((at, COSTAS) for at in COSTAS_AT), DATA_SYMBOLS, GRAY)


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


def audio_samples(search_s: float | None = None, protocol: Protocol = FT8) -> int:
    """The samples of audio that a slot needs, from ``search_s``, the
    protocol's by default, before its signals' start, 0.5 s into the slot,
    to the end of a signal that starts ``search_s`` late."""
    search_s = protocol.search_s if search_s is None else search_s
    return int(round(2 * search_s * RATE_HZ)) + protocol.symbols * protocol.symbol_samples + protocol.step


def waterfall(audio: np.ndarray, protocol: Protocol = FT8) -> np.ndarray:
    """The power of each bin, a share of a tone, at every step, a share of
    a symbol, linear, through a Hann window two symbols long; step s
    centred on the symbol that starts at sample ``s`` times the step."""
    step, frame = protocol.step, 2 * protocol.symbol_samples
    size = protocol.freq_osr * protocol.symbol_samples
    audio = np.asarray(audio, dtype=np.float64)
    half = protocol.symbol_samples // 2         # a frame begins half a symbol before its symbol
    padded = np.concatenate([np.zeros(half), audio, np.zeros(frame)])
    steps = max(0, (len(audio) + half) // step)
    frames = np.lib.stride_tricks.sliding_window_view(padded, frame)[::step][:steps]
    window = np.hanning(frame + 1)[:frame]
    spectra = np.fft.rfft(frames * window, n=size, axis=1)
    return spectra.real ** 2 + spectra.imag ** 2


def sounding(audio: np.ndarray, protocol: Protocol = FT8) -> np.ndarray:
    """Whether each step of ``waterfall`` has audio throughout its window,
    none of it beyond the audio's ends nor silent: a receiver's audio is
    never zero, the silence put in place of what is missing is."""
    audio = np.asarray(audio)
    step, half = protocol.step, protocol.symbol_samples // 2
    first = np.arange(max(0, (len(audio) + half) // step)) * step - half
    last = first + 2 * protocol.symbol_samples
    heard = np.concatenate([[0], np.cumsum(audio != 0)])
    return heard[np.clip(last, 0, len(audio))] - heard[np.clip(first, 0, len(audio))] == last - first


def symbols_of(bits: np.ndarray, protocol: Protocol) -> tuple[int, ...]:
    """A codeword's 174 bits into a protocol's tones, its ramp symbols
    tone 0."""
    tones = [0] * protocol.symbols
    for at, costas in protocol.sync:
        for k, tone in enumerate(costas):
            tones[at + k] = tone
    width = protocol.bits
    for k, symbol in enumerate(protocol.data_symbols):
        value = 0
        for bit in bits[width * k:width * (k + 1)]:
            value = value * 2 + int(bit)
        tones[symbol] = protocol.gray[value]
    return tuple(tones)


def tones_of(bits: np.ndarray) -> tuple[int, ...]:
    """A codeword's 174 bits into FT8's 79 tones."""
    return symbols_of(bits, FT8)


def _bit_tones(protocol: Protocol) -> tuple[tuple[tuple[int, ...], tuple[int, ...]], ...]:
    """For each of a symbol's bits, the first sent first, the tones whose
    Gray code gives it 1 and those that give it 0."""
    out = []
    for bit in range(protocol.bits):
        shift = protocol.bits - 1 - bit
        ones = tuple(tone for value, tone in enumerate(protocol.gray) if value >> shift & 1)
        zeros = tuple(tone for value, tone in enumerate(protocol.gray) if not value >> shift & 1)
        out.append((ones, zeros))
    return tuple(out)


class Decoder:
    """Decodes a protocol's slots, FT8's by default, keeping the call signs
    heard by their hashes."""

    def __init__(self, hashes: Hashes | None = None, *, search_s: float | None = None,
                 low_hz: float = LOW_HZ, high_hz: float = HIGH_HZ,
                 min_score_db: float = MIN_SCORE_DB, max_candidates: int = MAX_CANDIDATES,
                 iterations: int = ft8_ldpc.ITERATIONS, protocol: Protocol = FT8) -> None:
        self.protocol = protocol
        self.hashes = hashes if hashes is not None else Hashes()
        self.search_s = protocol.search_s if search_s is None else search_s
        self.low_hz = low_hz
        self.high_hz = high_hz
        self.min_score_db = min_score_db
        self.max_candidates = max_candidates
        self.iterations = iterations

    def candidates(self, power_db: np.ndarray) -> list[tuple[float, int, int]]:
        """The positions, step and bin of tone 0, whose Costas arrays stand
        out most, best first, with their scores in dB."""
        protocol = self.protocol
        ts, fs = protocol.time_osr, protocol.freq_osr
        steps, bins = power_db.shape
        last_start = int(round(2 * self.search_s / (protocol.step / RATE_HZ)))
        span = ts * (protocol.symbols - 1)
        starts = min(last_start + 1, steps - span - ts)
        low = max(1, int(math.ceil(self.low_hz / protocol.bin_hz)))
        high = min(bins - fs * (protocol.tones - 1) - fs, int(self.high_hz / protocol.bin_hz))
        if starts < 1 or high <= low:
            return []
        total = np.zeros((starts, high - low))
        count = 0
        for at, costas in protocol.sync:
            for k, tone in enumerate(costas):
                s = ts * (at + k)
                f = fs * tone
                here = power_db[s:s + starts, low + f:high + f]
                if tone > 0:
                    total += here - power_db[s:s + starts, low + f - fs:high + f - fs]
                    count += 1
                if tone < protocol.tones - 1:
                    total += here - power_db[s:s + starts, low + f + fs:high + f + fs]
                    count += 1
                if k > 0 and s >= ts:
                    total += here - power_db[s - ts:s - ts + starts, low + f:high + f]
                    count += 1
                if k < len(costas) - 1:
                    total += here - power_db[s + ts:s + ts + starts, low + f:high + f]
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
        protocol = self.protocol
        power = waterfall(audio, protocol)
        if power.shape[0] < protocol.time_osr * protocol.symbols:
            return []
        power_db = 10 * np.log10(power + 1e-30)
        found = self.candidates(power_db)
        if not found:
            return []
        steps = np.array([s for _, s, _ in found])
        firsts = np.array([f for _, _, f in found])
        data = len(protocol.data_symbols)
        rows = steps[:, None] + protocol.time_osr * np.array(protocol.data_symbols)[None, :]   # (n, data)
        cols = firsts[:, None, None] + protocol.freq_osr * np.arange(protocol.tones)[None, None, :]
        tones = np.sqrt(power)[rows[:, :, None], cols]                           # (n, data, tones), amplitudes
        llrs = np.empty((len(found), data, protocol.bits))
        for bit, (ones, zeros) in enumerate(_bit_tones(protocol)):
            llrs[:, :, bit] = tones[:, :, list(ones)].max(axis=2) - tones[:, :, list(zeros)].max(axis=2)
        llrs = llrs.reshape(len(found), ft8_ldpc.N)
        variance = llrs.var(axis=1)
        llrs *= np.sqrt(24.0 / np.maximum(variance, 1e-12))[:, None]
        bits, ok = ft8_ldpc.decode(llrs, self.iterations)
        heard = sounding(audio, protocol)
        decodes: list[Decode] = []
        seen: set[bytes] = set()
        for index in np.nonzero(ok)[0]:
            word = bits[index]
            if not ft8_ldpc.crc_matches(word):
                continue
            bits77 = word[:ft8_ldpc.MESSAGE_BITS]
            if protocol.xor:
                bits77 = bits77 ^ np.array(protocol.xor, dtype=bits77.dtype)
            payload = bits77.tobytes()
            if payload in seen:
                continue
            message = unpack(list(bits77), self.hashes)
            if message is None:
                continue
            seen.add(payload)
            score, step, first = found[index]
            symbol_tones = symbols_of(word, protocol)
            decodes.append(Decode(
                message=message,
                frequency_hz=first * protocol.bin_hz,
                dt_s=round(step * protocol.step / RATE_HZ - self.search_s, 2),
                snr_db=self._snr(power, heard, step, first, symbol_tones, protocol),
                score_db=round(score, 1),
                tones=symbol_tones,
            ))
        return decodes

    @staticmethod
    def _snr(power: np.ndarray, heard: np.ndarray, step: int, first: int, tones: tuple[int, ...],
             protocol: Protocol) -> int:
        """The SNR in 2,500 Hz of the signal whose symbols start at ``step``
        on ``first``'s tones: its tones' power over the noise of its bins
        while it is off the air, before its start and after its end, or
        throughout the slot when too little of it is off the air; both on
        the steps that have audio alone, ``heard`` (``sounding``)."""
        ts, fs = protocol.time_osr, protocol.freq_osr
        rows = step + ts * np.arange(protocol.symbols)
        cols = first + fs * np.array(tones)
        on, off = heard[rows], heard.copy()
        off[max(0, step - ts):step + ts * protocol.symbols + ts] = False
        noise = off if np.count_nonzero(off) >= QUIET_STEPS else heard
        if not on.any() or not noise.any():
            return SNR_LOWEST_DB
        signal = power[rows[on], cols[on]].mean() / SYMBOL_SHARE ** 2
        floor = float(np.median(power[noise, first:first + fs * (protocol.tones - 1) + 1])) / math.log(2)
        excess = signal - floor
        if excess <= 0 or floor <= 0:
            return SNR_LOWEST_DB
        window_hz = WINDOW_ENBW * RATE_HZ / (2 * protocol.symbol_samples)    # the window's noise bandwidth
        snr = 10 * math.log10(excess / (floor * SNR_BANDWIDTH_HZ / window_hz))
        return max(SNR_LOWEST_DB, int(round(snr)))
