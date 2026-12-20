"""WSPR's decoding (docs/design/plugins.md, FT8 and WSPR's decoding): two
minutes of audio at 12 kS/s, a USB receiver's from its dial frequency,
into the beacons' messages in the 200 Hz centred 1,500 Hz above it.

Written for Radiolack from G4JNT's "The WSPR Coding Process" (2009),
the second message from the facts that WSJT-X's lib/wsprcode/wsprcode.f90
and wspr_old_subs.f90 encode (read for their facts, none of their code
copied), and the textbook's sequential decoding: 162 symbols of
8192/12000 s, each one of 4 tones 12000/8192 Hz apart, the first starting
1 s into an even minute of UTC; a symbol's tone the synchronisation
vector's bit plus twice a data bit (``SYNC``); the data bits a message's
50, the call sign's 28 and the locator's and power's 22, followed by 31
zeros, through a convolutional code of constraint length 32 and rate
1/2, whose polynomials are 0xF2D05351 and 0xE4613C47, a bit entering the
register's lowest place and the first polynomial's parity sent first
(``POLYNOMIALS``), then interleaved by the reversal of each 8-bit index
below 162 (``INTERLEAVE``). A call sign of six characters, its third a
digit, each 0 to 9, A to Z or a space, packed in base 37, 36, 10, 27, 27
and 27; a locator of four characters as (179 - 10 L1 - L3) 180 +
10 L2 + L4, and the power in dBm, 0 to 60 and ending in 0, 3 or 7, 64
above it (``unpack``). A second message, its call sign by its hash, its
locator of six characters in the call sign's place, the first character
last, and its power as 63 less the dBm in the power's place, below 64,
the hash of 15 bits above it (WSJT-X's WSPR 2.0 user's guide names the
message). The hash is Bob Jenkins's lookup3,
``hashlittle``, public domain, its seed 146 and its 15 lowest bits
(``call_hash``). The messages with a prefix or a suffix are not read.

The audio is taken to 375 S/s around 1,500 Hz through its spectrum, a
symbol 256 samples. Candidates are sought by the synchronisation
vector's correlation with each symbol's tones every quarter symbol and
half tone, with drifts of up to ``MAX_DRIFT_HZ`` over the message, the
correlation's peaks above ``MIN_SYNC``; each is refined to an eighth of a
tone and a sixteenth of a symbol, and its soft bits are the difference
between the magnitudes of the two tones that each symbol's
synchronisation bit leaves; they are deinterleaved and decoded by Fano's
algorithm, as Lin and Costello's "Error Control Coding" gives it, within
``MAX_STEPS`` steps, its metric from each bit's log-likelihood ratio. A
message whose 31 last bits are not zeros is never found, as the decoder
walks only zeros there; one whose call sign, locator or power does not
parse is dropped, as no CRC guards it.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np

RATE_HZ = 12_000
SYMBOL_SAMPLES = 8192
SYMBOL_S = SYMBOL_SAMPLES / RATE_HZ
TONE_HZ = RATE_HZ / SYMBOL_SAMPLES     # 1.4648 Hz
SYMBOLS = 162
START_S = 1.0                          # the first symbol's start after the even minute
CENTRE_HZ = 1_500.0
WINDOW_HZ = 200.0
SEARCH_S = 2.5
MESSAGE_BITS = 50
TAIL_BITS = 31
POLYNOMIALS = (0xF2D05351, 0xE4613C47)
NBASE = 37 * 36 * 10 * 27 ** 3
HASH_SEED = 146
HASHES_MAX = 2_000

DECIMATION = 32
BASE_RATE_HZ = RATE_HZ / DECIMATION    # 375 S/s
BASE_SYMBOL = SYMBOL_SAMPLES // DECIMATION   # 256
HOP = BASE_SYMBOL // 4
FINE_HOP = BASE_SYMBOL // 16
ZOOM = 8                               # the refined spectra's bins a tone
MAX_DRIFT_HZ = 2.0
MIN_SYNC = 0.1
MAX_CANDIDATES = 60
FANO_DELTA = 2.0
MAX_STEPS = 20_000
SNR_BANDWIDTH_HZ = 2_500.0
NOISE_GUARD_HZ = 3.0                     # the noise's bins this far from a signal decoded at least
SNR_LOWEST_DB = -35

SYNC = tuple(int(c) for c in (
    "11000000100011100010"
    "01011110000000100101"
    "00000010110011010001"
    "10100001101010101001"
    "00101100011010100010"
    "00001001001110110011"
    "01000111000001010011"
    "00000001101011000110"
    "00"))


def _interleave() -> tuple[int, ...]:
    order = []
    for index in range(256):
        reversed_index = int(f"{index:08b}"[::-1], 2)
        if reversed_index < SYMBOLS:
            order.append(reversed_index)
    return tuple(order)


INTERLEAVE = _interleave()      # the k-th coded bit is sent as symbol INTERLEAVE[k]


@dataclass(frozen=True)
class Message:
    """A beacon's message: its text as WSJT-X shows it, its call sign
    (between angle brackets when given by its hash), locator and power."""

    text: str
    call: str
    locator: str
    dbm: int
    hashed: bool = False


@dataclass(frozen=True)
class Decode:
    """A message decoded: what it says, its centre's audio frequency, its
    start against the minute's 1 s, its signal-to-noise ratio in 2,500 Hz
    and its drift over the message in Hz."""

    message: Message
    frequency_hz: float
    dt_s: float
    snr_db: int
    drift_hz: float


def _rot(value: int, shift: int) -> int:
    return ((value << shift) | (value >> (32 - shift))) & 0xFFFFFFFF


def hashlittle(data: bytes, seed: int) -> int:
    """Bob Jenkins's lookup3 ``hashlittle`` of ``data``, read in little-endian
    words of four bytes, with ``seed`` as its initial value."""
    mask = 0xFFFFFFFF
    a = b = c = (0xDEADBEEF + len(data) + seed) & mask
    rest = data
    while len(rest) > 12:
        a = (a + int.from_bytes(rest[0:4], "little")) & mask
        b = (b + int.from_bytes(rest[4:8], "little")) & mask
        c = (c + int.from_bytes(rest[8:12], "little")) & mask
        a = (a - c) & mask; a ^= _rot(c, 4); c = (c + b) & mask
        b = (b - a) & mask; b ^= _rot(a, 6); a = (a + c) & mask
        c = (c - b) & mask; c ^= _rot(b, 8); b = (b + a) & mask
        a = (a - c) & mask; a ^= _rot(c, 16); c = (c + b) & mask
        b = (b - a) & mask; b ^= _rot(a, 19); a = (a + c) & mask
        c = (c - b) & mask; c ^= _rot(b, 4); b = (b + a) & mask
        rest = rest[12:]
    if not rest:
        return c
    tail = rest + bytes(12 - len(rest))
    a = (a + int.from_bytes(tail[0:4], "little")) & mask
    b = (b + int.from_bytes(tail[4:8], "little")) & mask
    c = (c + int.from_bytes(tail[8:12], "little")) & mask
    c ^= b; c = (c - _rot(b, 14)) & mask
    a ^= c; a = (a - _rot(c, 11)) & mask
    b ^= a; b = (b - _rot(a, 25)) & mask
    c ^= b; c = (c - _rot(b, 16)) & mask
    a ^= c; a = (a - _rot(c, 4)) & mask
    b ^= a; b = (b - _rot(a, 14)) & mask
    c ^= b; c = (c - _rot(b, 24)) & mask
    return c


def call_hash(call: str) -> int:
    """A call sign's hash of 15 bits, as the second message carries it."""
    return hashlittle(call.encode("ascii"), HASH_SEED) & 0x7FFF


class Hashes:
    """The call signs heard in full, by their hashes of 15 bits."""

    def __init__(self, limit: int = HASHES_MAX) -> None:
        self._limit = limit
        self._calls: OrderedDict[str, int] = OrderedDict()
        self._by_hash: dict[int, str] = {}

    def __len__(self) -> int:
        return len(self._calls)

    def add(self, call: str) -> None:
        value = call_hash(call)
        if call in self._calls:
            self._calls.move_to_end(call)
        else:
            self._calls[call] = value
            while len(self._calls) > self._limit:
                old, old_hash = self._calls.popitem(last=False)
                if self._by_hash.get(old_hash) == old:
                    del self._by_hash[old_hash]
        self._by_hash[value] = call

    def lookup(self, value: int) -> str:
        call = self._by_hash.get(value)
        return f"<{call}>" if call is not None else "<...>"


_CALL_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ "
_SUFFIX_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ "


def _call_field(n: int) -> str | None:
    """The six characters of a call sign's 28 bits, or None beyond them."""
    if n >= NBASE:
        return None
    c6 = n % 27
    n //= 27
    c5 = n % 27
    n //= 27
    c4 = n % 27
    n //= 27
    c3 = n % 10
    n //= 10
    c2 = n % 36
    c1 = n // 36
    return (_CALL_CHARS[c1] + _CALL_CHARS[c2] + _CALL_CHARS[c3]
            + _SUFFIX_CHARS[c4] + _SUFFIX_CHARS[c5] + _SUFFIX_CHARS[c6])


def _standard_call(field: str) -> str | None:
    """A call sign from its six characters: a prefix of one or two
    characters with a letter among them, the digit, then one to three
    letters; spaces only before the prefix and after the letters."""
    prefix, suffix = field[0:2].lstrip(" "), field[3:6].rstrip(" ")
    if (not prefix or " " in prefix or not any(char.isalpha() for char in prefix)
            or not suffix or " " in suffix):
        return None
    return prefix + field[2] + suffix


def _locator4(m1: int) -> str | None:
    if m1 > 32_399:
        return None
    q, r = divmod(m1, 180)
    l1, l3 = divmod(179 - q, 10)
    l2, l4 = divmod(r, 10)
    if not (0 <= l1 < 18 and 0 <= l2 < 18):
        return None
    return chr(ord("A") + l1) + chr(ord("A") + l2) + str(l3) + str(l4)


def _valid_power(dbm: int) -> bool:
    return 0 <= dbm <= 60 and dbm % 10 in (0, 3, 7)


def unpack(bits: list[int], hashes: Hashes) -> Message | None:
    """A message's 50 bits into what it says, or None for one that does
    not parse or of a kind not read."""
    value = 0
    for bit in bits[:MESSAGE_BITS]:
        value = (value << 1) | int(bit)
    n = value >> 22
    m = value & ((1 << 22) - 1)
    field = _call_field(n)
    if field is None:
        return None
    ntype = (m & 127) - 64
    ng = m >> 7
    if ntype >= 0:
        if not _valid_power(ntype):
            return None             # a prefix's or suffix's message, or noise
        call = _standard_call(field)
        locator = _locator4(ng)
        if call is None or locator is None:
            return None
        hashes.add(call)
        return Message(f"{call} {locator} {ntype}", call, locator, ntype)
    dbm = -(ntype + 1)
    if not _valid_power(dbm):
        return None
    locator = field[5] + field[0:5]
    if not (all("A" <= c <= "R" for c in locator[0:2]) and locator[2:4].isdigit()
            and all("A" <= c <= "X" for c in locator[4:6])):
        return None
    call = hashes.lookup(ng)
    return Message(f"{call} {locator} {dbm}", call, locator, dbm, hashed=True)


def _parity(value: int) -> int:
    return value.bit_count() & 1


def _branch_symbols(state: int, bit: int) -> tuple[int, int]:
    register = ((state << 1) | bit) & 0xFFFFFFFF
    return register, (_parity(register & POLYNOMIALS[0]) << 1) | _parity(register & POLYNOMIALS[1])


def fano(metrics: np.ndarray, delta: float = FANO_DELTA, max_steps: int = MAX_STEPS) -> list[int] | None:
    """Fano's sequential decoding of the 81 bits of a message and its tail,
    from ``metrics``, (81, 4): each depth's metric for each pair of coded
    bits, the first polynomial's the higher. The tail's bits are zeros.
    Returns the 50 bits of the message, or None within ``max_steps``."""
    depth = metrics.shape[0]
    table = metrics.tolist()
    states = [0] * (depth + 1)
    path = [0.0] * (depth + 1)
    options: list[list[tuple[float, int, int]]] = [[] for _ in range(depth)]
    choice = [0] * depth
    bits = [0] * depth

    def branches(d: int) -> list[tuple[float, int, int]]:
        found = []
        for bit in ((0,) if d >= depth - TAIL_BITS else (0, 1)):
            register, symbol = _branch_symbols(states[d], bit)
            found.append((table[d][symbol], bit, register))
        found.sort(key=lambda option: -option[0])
        return found

    threshold = 0.0
    d = 0
    options[0] = branches(0)
    for _ in range(max_steps):
        metric, bit, register = options[d][choice[d]]
        if path[d] + metric >= threshold:
            first_visit = path[d] < threshold + delta
            bits[d] = bit
            states[d + 1] = register
            path[d + 1] = path[d] + metric
            d += 1
            if d == depth:
                return bits[:MESSAGE_BITS]
            if first_visit:
                while path[d] >= threshold + delta:
                    threshold += delta
            options[d] = branches(d)
            choice[d] = 0
            continue
        # Look back.
        while True:
            if d == 0 or path[d - 1] < threshold:
                threshold -= delta
                choice[d] = 0
                break
            d -= 1
            if choice[d] + 1 < len(options[d]):
                choice[d] += 1
                break
    return None


def bit_metrics(llrs: np.ndarray) -> np.ndarray:
    """Fano's metric of each pair of coded bits at each depth, from the
    coded bits' log-likelihood ratios, positive for a 1, in order: each
    bit's log2 of twice its probability, less the rate."""
    llrs = np.clip(llrs, -30.0, 30.0)
    one = 1.0 - np.log2(1.0 + np.exp(-llrs)) - 0.5
    zero = 1.0 - np.log2(1.0 + np.exp(llrs)) - 0.5
    first_one, second_one = one[0::2], one[1::2]
    first_zero, second_zero = zero[0::2], zero[1::2]
    return np.stack([first_zero + second_zero, first_zero + second_one,
                     first_one + second_zero, first_one + second_one], axis=1)


def baseband(audio: np.ndarray) -> np.ndarray:
    """The audio's band around 1,500 Hz, ±187.5 Hz, as complex samples at
    375 S/s, through its spectrum."""
    audio = np.asarray(audio, dtype=np.float64)
    count = len(audio) // DECIMATION
    spectrum = np.fft.rfft(audio[:count * DECIMATION])
    bin_hz = RATE_HZ / (count * DECIMATION)
    centre = int(round(CENTRE_HZ / bin_hz))
    half = count // 2
    band = np.zeros(count, dtype=np.complex128)
    band[:half] = spectrum[centre:centre + half]
    band[count - half:] = spectrum[centre - half:centre]
    return np.fft.ifft(band) * (count / (count * DECIMATION))


class Decoder:
    """Decodes WSPR's two minutes, keeping the call signs heard by their
    hashes."""

    def __init__(self, hashes: Hashes | None = None, *, search_s: float = SEARCH_S,
                 min_sync: float = MIN_SYNC, max_candidates: int = MAX_CANDIDATES,
                 max_steps: int = MAX_STEPS, delta: float = FANO_DELTA) -> None:
        self.hashes = hashes if hashes is not None else Hashes()
        self.search_s = search_s
        self.min_sync = min_sync
        self.max_candidates = max_candidates
        self.max_steps = max_steps
        self.delta = delta

    def candidates(self, x: np.ndarray) -> list[tuple[float, int, float, float]]:
        """The positions where the synchronisation vector stands out: its
        correlation, the start in samples at 375 S/s, tone 0's frequency
        from the centre in Hz, and the drift over the message in Hz."""
        size = 2 * BASE_SYMBOL
        bin_hz = BASE_RATE_HZ / size              # half a tone
        starts = int(round(2 * self.search_s * BASE_RATE_HZ / HOP)) + 1
        hops = starts + (SYMBOLS - 1) * 4 + 1
        frames = np.lib.stride_tricks.sliding_window_view(
            np.concatenate([x, np.zeros(BASE_SYMBOL + hops * HOP)]), BASE_SYMBOL)[::HOP][:hops]
        spectra = np.fft.fftshift(np.fft.fft(frames, size, axis=1), axes=1)
        magnitude = np.abs(spectra)
        low = int(round((-WINDOW_HZ / 2 - 3 * TONE_HZ) / bin_hz)) + size // 2
        high = int(round((WINDOW_HZ / 2) / bin_hz)) + size // 2
        drift_bins = int(round(MAX_DRIFT_HZ / bin_hz))
        width = high - low
        best = np.full((starts, width), -np.inf)
        best_drift = np.zeros((starts, width))
        sync = np.array(SYNC) * 2 - 1
        for drift in range(-drift_bins, drift_bins + 1):
            signed = np.zeros((starts, width))
            total = np.zeros((starts, width))
            for i in range(SYMBOLS):
                shift = int(round(drift * (i - (SYMBOLS - 1) / 2) / (SYMBOLS - 1)))
                row = magnitude[4 * i:4 * i + starts]
                base = low + shift
                t0 = row[:, base:base + width]
                t1 = row[:, base + 2:base + 2 + width]
                t2 = row[:, base + 4:base + 4 + width]
                t3 = row[:, base + 6:base + 6 + width]
                signed += sync[i] * ((t1 + t3) - (t0 + t2))
                total += t0 + t1 + t2 + t3
            metric = signed / np.maximum(total, 1e-30)
            better = metric > best
            best[better] = metric[better]
            best_drift[better] = drift * bin_hz
        padded = np.pad(best, 2, constant_values=-np.inf)
        peak = best >= self.min_sync
        for dt in range(-2, 3):
            for df in range(-2, 3):
                if dt or df:
                    peak &= best >= padded[2 + dt:2 + dt + starts, 2 + df:2 + df + width]
        at_t, at_f = np.nonzero(peak)
        values = best[at_t, at_f]
        order = np.argsort(-values, kind="stable")[:self.max_candidates]
        return [(float(values[i]), int(at_t[i]) * HOP, (int(at_f[i]) + low - size // 2) * bin_hz,
                 float(best_drift[at_t[i], at_f[i]])) for i in order]

    @staticmethod
    def _spectra(x: np.ndarray, start: int) -> np.ndarray:
        """The 162 symbols' spectra from ``start``, (162, ``ZOOM`` times
        256), an eighth of a tone apart, zeros beyond ``x``."""
        index = start + np.arange(SYMBOLS)[:, None] * BASE_SYMBOL + np.arange(BASE_SYMBOL)[None, :]
        valid = (index >= 0) & (index < len(x))
        symbols = np.where(valid, x[np.clip(index, 0, len(x) - 1)], 0)
        return np.fft.fft(symbols, ZOOM * BASE_SYMBOL, axis=1) / BASE_SYMBOL

    @staticmethod
    def _tones(spectra: np.ndarray, offsets_hz: np.ndarray) -> np.ndarray:
        """Each symbol's four tones' amplitudes, (C, 162, 4), for each of C
        rows of tone 0's frequency at each symbol, (C, 162), to the nearest
        eighth of a tone."""
        size = spectra.shape[1]
        first = np.rint(offsets_hz / (BASE_RATE_HZ / size)).astype(np.intp)
        bins = (first[:, :, None] + ZOOM * np.arange(4)[None, None, :]) % size
        return spectra[np.arange(SYMBOLS)[None, :, None], bins]

    @staticmethod
    def _offsets(f0_hz: np.ndarray, drift_hz: np.ndarray) -> np.ndarray:
        position = (np.arange(SYMBOLS) - (SYMBOLS - 1) / 2) / (SYMBOLS - 1)
        return f0_hz[:, None] + drift_hz[:, None] * position[None, :]

    @staticmethod
    def _sync_quality(tones: np.ndarray) -> np.ndarray:
        magnitude = np.abs(tones)
        sync = np.array(SYNC) * 2 - 1
        signed = (sync * ((magnitude[..., 1] + magnitude[..., 3])
                          - (magnitude[..., 0] + magnitude[..., 2]))).sum(axis=-1)
        return signed / np.maximum(magnitude.sum(axis=(-1, -2)), 1e-30)

    def _refine(self, x: np.ndarray, start: int, f0: float, drift: float) -> tuple[int, float, float, np.ndarray]:
        """The start, frequency and drift around a candidate's where the
        synchronisation vector correlates best, and its symbols' tones."""
        grid_f, grid_d = np.meshgrid(f0 + np.array([-0.5, -0.25, 0.0, 0.25, 0.5]) * TONE_HZ / 2,
                                     drift + np.array([-0.5, 0.0, 0.5]), indexing="ij")
        grid_f, grid_d = grid_f.ravel(), grid_d.ravel()
        offsets = self._offsets(grid_f, grid_d)
        best = (-np.inf, start, f0, drift, None)
        for s in [start + ds * FINE_HOP * 2 for ds in range(-2, 3)]:
            tones = self._tones(self._spectra(x, s), offsets)
            quality = self._sync_quality(tones)
            i = int(np.argmax(quality))
            if quality[i] > best[0]:
                best = (float(quality[i]), s, float(grid_f[i]), float(grid_d[i]), tones[i])
        _, s, f, d, _ = best
        offsets = self._offsets(np.array([f]), np.array([d]))
        for fine in (s - FINE_HOP, s + FINE_HOP):
            tones = self._tones(self._spectra(x, fine), offsets)[0]
            quality = float(self._sync_quality(tones))
            if quality > best[0]:
                best = (quality, fine, f, d, tones)
        return best[1], best[2], best[3], best[4]

    def decode(self, audio: np.ndarray) -> list[Decode]:
        """Two minutes' audio, beginning ``search_s`` before the signals'
        start, 1 s after the even minute, into its messages, each once."""
        x = baseband(audio)
        found = self.candidates(x)
        decodes: list[Decode] = []
        powers: list[float] = []
        seen: set[str] = set()
        for _, start, f0, drift in found:
            if any(abs(f0 - (d.frequency_hz - CENTRE_HZ - 1.5 * TONE_HZ)) < TONE_HZ for d in decodes):
                continue
            start, f0, drift, tones = self._refine(x, start, f0, drift)
            magnitude = np.abs(tones)
            sync = np.array(SYNC)
            rows = np.arange(SYMBOLS)
            soft = magnitude[rows, sync + 2] - magnitude[rows, sync]
            mu = np.abs(soft).mean()
            var = max(float((soft ** 2).mean() - mu ** 2), 1e-30)
            llrs_sent = 2.0 * mu * soft / var
            coded = llrs_sent[list(INTERLEAVE)]
            bits = fano(bit_metrics(coded), self.delta, self.max_steps)
            if bits is None:
                continue
            message = unpack(bits, self.hashes)
            if message is None or message.text in seen:
                continue
            seen.add(message.text)
            powers.append(float((magnitude[rows, sync + 2 * np.array(self._data_bits(bits))] ** 2).mean()))
            decodes.append(Decode(
                message=message,
                frequency_hz=round(CENTRE_HZ + f0 + 1.5 * TONE_HZ, 1),
                dt_s=round(start / BASE_RATE_HZ - self.search_s, 1),
                snr_db=SNR_LOWEST_DB,
                drift_hz=round(drift, 1),
            ))
        noise = self._noise(x, [(d.frequency_hz - CENTRE_HZ, d.drift_hz) for d in decodes])
        return [replace(d, snr_db=self._snr(power, noise)) for d, power in zip(decodes, powers)]

    @staticmethod
    def _data_bits(bits: list[int]) -> list[int]:
        """The 162 data bits sent, in the order of the symbols."""
        state = 0
        coded = []
        for bit in list(bits) + [0] * TAIL_BITS:
            state, symbol = _branch_symbols(state, bit)
            coded.extend(((symbol >> 1) & 1, symbol & 1))
        sent = [0] * SYMBOLS
        for k, position in enumerate(INTERLEAVE):
            sent[position] = coded[k]
        return sent

    @staticmethod
    def _noise(x: np.ndarray, decoded: Sequence[tuple[float, float]]) -> float:
        """The noise's power per complex sample, from the median of the
        band's symbol-long spectra through a Hann window, whose low
        sidelobes keep a strong signal's power near it, the bins within
        ``NOISE_GUARD_HZ`` of each signal decoded, its centre's offset
        and its drift, left out."""
        frames = x[:len(x) // BASE_SYMBOL * BASE_SYMBOL].reshape(-1, BASE_SYMBOL)
        if frames.size == 0:
            return 0.0
        window = np.hanning(BASE_SYMBOL + 1)[:BASE_SYMBOL]
        power = np.abs(np.fft.fft(frames * window, axis=1)) ** 2 / (window ** 2).sum()
        bins = np.fft.fftfreq(BASE_SYMBOL, 1 / BASE_RATE_HZ)
        kept = np.ones(BASE_SYMBOL, dtype=bool)
        for centre, drift in decoded:
            reach = 2 * TONE_HZ + abs(drift) / 2 + NOISE_GUARD_HZ
            kept &= np.abs(bins - centre) > reach
        if kept.sum() < BASE_SYMBOL // 4:
            kept[:] = True
        return float(np.median(power[:, kept]) / math.log(2))

    @staticmethod
    def _snr(power: float, noise: float) -> int:
        if noise <= 0:
            return SNR_LOWEST_DB
        excess = power - noise / BASE_SYMBOL
        if excess <= 0:
            return SNR_LOWEST_DB
        snr = 10 * math.log10(excess / (noise / BASE_RATE_HZ * SNR_BANDWIDTH_HZ))
        return max(SNR_LOWEST_DB, int(round(snr)))
