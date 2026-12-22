"""FT8's and WSPR's transmissions made from known messages, as a station's
USB audio sends them, for the tests and tools/measure_plugins.py
(docs/design/plugins.md, FT8 and WSPR's tests): fictitious stations, call
signs under the Q prefix, which no country has, and locators at sea,
never a recording.

Written apart from the decoders (radiolack/plugins/ft8*.py and
wspr.py) and from ft8_lib, by other means where there are two, so that
the tests compare two computations.

FT8, from "The FT4 and FT8 Communication Protocols" (QEX, July and August
2020): ``standard``, ``nonstandard`` and ``free_text`` pack a message's 77
bits as its Table 1 lays them out, a call sign of 28 bits after the 2,063,592
tokens and the 4,194,304 hashes, a locator or report of 15, a hash of 22
or 12 bits from the multiplication by 47055833459 of the call sign's
characters in base 38; ``crc14`` divides the 77 bits, five zeros and 14
more by the polynomial 0x6757 with its x^14 term, where the decoder
shifts a remainder; ``generator`` computes the code's generator from the
parity-check matrix of ft4_ft8_public/parity.dat, held here in its own
copy, by Gaussian elimination over GF(2), where the decoder propagates
beliefs on the matrix; ``tones`` lays out the Costas arrays and the
Gray-coded data; ``ft8_audio`` sends them in GFSK, the frequency's steps
smoothed by a Gaussian of BT 2.0, the amplitude ramped over an eighth of
a symbol at each end.

FT4, from the same paper, apart from radiolack/plugins/ft4.py and
ft8_lib: ``ft4_codeword`` XORs the 77 bits with the paper's
pseudo-random sequence (``FT4_XOR``) before the CRC and the parity bits;
``ft4_tones`` lays out the ramp symbols, the four Costas arrays of four
and the 87 data symbols of two bits, Gray-coded by its Table 3;
``ft4_audio`` sends them in GFSK of BT 1.0, 48 ms a symbol, 20.833 Hz
between tones, the amplitude ramped by a raised cosine over the whole of
each ramp symbol.

WSPR, from G4JNT's "The WSPR Coding Process", the second message from
the facts that WSJT-X's wsprcode.f90 encodes: ``wspr_standard`` packs a
call sign, a locator of four characters and the power; ``wspr_hashed``
the second message, a call sign by its hash, Bob Jenkins's lookup3 written
again here, with a locator of six characters; ``wspr_symbols`` encodes the
50 bits and 31 zeros by the convolutional code bit after bit, interleaves
them by bit reversal and adds the synchronisation vector; ``wspr_audio``
sends the four tones with a continuous phase and a linear drift.

``Station``, ``Ft4Station`` and ``Beacon`` hold a transmission's message, audio frequency,
time offset, SNR in 2,500 Hz as WSJT-X reports it and drift; ``slot_audio``
lays them over white noise as a slot's audio, beginning ``search_s``
before the signals' start, as the decoders take it; ``ft8_stations``,
``wspr_beacons``, ``busy_slot`` and ``busy_wspr`` make the measure's
scenes, and ``ft4_stations`` and ``busy_ft4`` FT4's.

``Band`` sends a band's FT8 stations in every slot of UTC and WSPR beacons
every even minute, by the clock, at their dial frequencies, as the fake
rtl_tcp's sky (tests/fakes.py), whose ``ft8`` device serves 6 m's
(``BAND_FT8_DIAL_HZ``, ``BAND_WSPR_DIAL_HZ``): each layer's slot made once
as complex audio, its band's positive frequencies alone
(``ft8_audio``'s and ``wspr_audio``'s ``analytic``), and read at any rate
and offset.

It imports only NumPy, so that the measure can load it from its file
without the tests' package.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

RATE_HZ = 12_000
FT8_SYMBOL = 1920
FT8_TONE_HZ = 6.25
FT8_SYMBOLS = 79
FT8_BT = 2.0
FT4_SYMBOL = 576
FT4_TONE_HZ = RATE_HZ / FT4_SYMBOL
FT4_BT = 1.0
FT4_COSTAS = ((0, 1, 3, 2), (1, 0, 2, 3), (2, 3, 1, 0), (3, 2, 0, 1))
FT4_GRAY = {0: 0, 1: 1, 2: 3, 3: 2}
FT4_XOR = tuple(int(c) for c in "0100101001011110100010" "0110110100101100001000"
                "1010011110010101010110" "11111000101")      # the paper's, 77 bits
COSTAS = (3, 1, 4, 0, 6, 5, 2)
GRAY = {0: 0, 1: 1, 2: 3, 3: 2, 4: 5, 5: 6, 6: 4, 7: 7}
TOKENS = 2_063_592
HASHES22 = 4_194_304
GRID_LIMIT = 32_400

WSPR_SYMBOL = 8192
WSPR_TONE_HZ = RATE_HZ / WSPR_SYMBOL
WSPR_SYMBOLS = 162
WSPR_POLYNOMIALS = (0xF2D05351, 0xE4613C47)
WSPR_SEED = 146
WSPR_SYNC = (
    "11000000100011100010"
    "01011110000000100101"
    "00000010110011010001"
    "10100001101010101001"
    "00101100011010100010"
    "00001001001110110011"
    "01000111000001010011"
    "00000001101011000110"
    "00"
)

# ft4_ft8_public/parity.dat: each codeword bit's three checks, from 1.
PARITY = """
16 45 73, 25 51 62, 33 58 78, 1 44 45, 2 7 61, 3 6 54, 4 35 48, 5 13 21
8 56 79, 9 64 69, 10 19 66, 11 36 60, 12 37 58, 14 32 43, 15 63 80, 17 28 77
18 74 83, 22 53 81, 23 30 34, 24 31 40, 26 41 76, 27 57 70, 29 49 65, 3 38 78
5 39 82, 46 50 73, 51 52 74, 55 71 72, 44 67 72, 43 68 78, 1 32 59, 2 6 71
4 16 54, 7 65 67, 8 30 42, 9 22 31, 10 18 76, 11 23 82, 12 28 61, 13 52 79
14 50 51, 15 81 83, 17 29 60, 19 33 64, 20 26 73, 21 34 40, 24 27 77, 25 55 58
35 53 66, 36 48 68, 37 46 75, 38 45 47, 39 57 69, 41 56 62, 20 49 53, 46 52 63
45 70 75, 27 35 80, 1 15 30, 2 68 80, 3 36 51, 4 28 51, 5 31 56, 6 20 37
7 40 82, 8 60 69, 9 10 49, 11 44 57, 12 39 59, 13 24 55, 14 21 65, 16 71 78
17 30 76, 18 25 80, 19 61 83, 22 38 77, 23 41 50, 7 26 58, 29 32 81, 33 40 73
18 34 48, 13 42 64, 5 26 43, 47 69 72, 54 55 70, 45 62 68, 10 63 67, 14 66 72
22 60 74, 35 39 79, 1 46 64, 1 24 66, 2 5 70, 3 31 65, 4 49 58, 1 4 5
6 60 67, 7 32 75, 8 48 82, 9 35 41, 10 39 62, 11 14 61, 12 71 74, 13 23 78
11 35 55, 15 16 79, 7 9 16, 17 54 63, 18 50 57, 19 30 47, 20 64 80, 21 28 69
22 25 43, 13 22 37, 2 47 51, 23 54 74, 26 34 72, 27 36 37, 21 36 63, 29 40 44
19 26 57, 3 46 82, 14 15 58, 33 52 53, 30 43 52, 6 9 52, 27 33 65, 25 69 73
38 55 83, 20 39 77, 18 29 56, 32 48 71, 42 51 59, 28 44 79, 34 60 62, 31 45 61
46 68 77, 6 24 76, 8 10 78, 40 41 70, 17 50 53, 42 66 68, 4 22 72, 36 64 81
13 29 47, 2 8 81, 56 67 73, 5 38 50, 12 38 64, 59 72 80, 3 26 79, 45 76 81
1 65 74, 7 18 77, 11 56 59, 14 39 54, 16 37 66, 10 28 55, 15 60 70, 17 25 82
20 30 31, 12 67 68, 23 75 80, 27 32 62, 24 69 75, 19 21 71, 34 53 61, 35 46 47
33 59 76, 40 43 83, 41 42 63, 49 75 83, 20 44 48, 42 49 57
"""

# Fields of open sea, far from any land: the North and South Pacific, the
# South and North Atlantic, the Southern Ocean.
SEA_FIELDS = ("AN", "BE", "FE", "GM", "JD", "LD")


def _bits(value: int, width: int) -> list[int]:
    return [(value >> (width - 1 - i)) & 1 for i in range(width)]


def _value(bits: Sequence[int]) -> int:
    out = 0
    for bit in bits:
        out = out * 2 + int(bit)
    return out


# ---------------------------------------------------------------- FT8's messages

_A37 = " 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_A36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_L27 = " ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_A38 = " 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ/"
_F42 = " 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ+-./?"


def hash22(call: str) -> int:
    """A call sign's hash of 22 bits: its 11 characters, padded with spaces
    after it, in base 38, times 47055833459, the 22 highest of 64 bits."""
    n = 0
    for char in call.ljust(11)[:11]:
        n = 38 * n + _A38.index(char)
    return (47_055_833_459 * n) % (1 << 64) // (1 << 42)


def _call28(call: str) -> int:
    if call == "DE":
        return 0
    if call == "QRZ":
        return 1
    if call == "CQ":
        return 2
    base = call[:-2] if call.endswith(("/R", "/P")) else call
    if len(base) >= 3 and base[2].isdigit():
        six = base.ljust(6)
    elif len(base) >= 2 and base[1].isdigit():
        six = (" " + base).ljust(6)
    else:
        raise ValueError(f"not a standard call sign: {call}")
    if len(six) != 6:
        raise ValueError(f"not a standard call sign: {call}")
    n = _A37.index(six[0])
    n = n * 36 + _A36.index(six[1])
    n = n * 10 + int(six[2])
    for char in six[3:]:
        n = n * 27 + _L27.index(char)
    return TOKENS + HASHES22 + n


def _grid15(extra: str) -> tuple[int, int]:
    """The 15 bits after the call signs, and the bit that marks R."""
    if extra == "":
        return GRID_LIMIT + 1, 0
    if extra == "RRR":
        return GRID_LIMIT + 2, 0
    if extra == "RR73":
        return GRID_LIMIT + 3, 0
    if extra == "73":
        return GRID_LIMIT + 4, 0
    roger = 0
    if extra.startswith("R ") and len(extra) == 6:
        roger, extra = 1, extra[2:]
    if len(extra) == 4 and extra[:2].isalpha() and extra[2:].isdigit():
        value = (ord(extra[0]) - 65) * 18 + (ord(extra[1]) - 65)
        return (value * 10 + int(extra[2])) * 10 + int(extra[3]), roger
    if extra.startswith("R"):
        roger, extra = 1, extra[1:]
    report = int(extra)
    if not -30 <= report <= 49:
        raise ValueError(f"report out of range: {report}")
    return GRID_LIMIT + 35 + report, roger


def standard(to: str, de: str, extra: str = "") -> list[int]:
    """A standard message's 77 bits (i3 1, or 2 with a call sign in /P)."""
    i3 = 2 if to.endswith("/P") or de.endswith("/P") else 1
    grid, roger = _grid15(extra)
    bits = _bits(_call28(to), 28) + [int(to.endswith(("/R", "/P")))]
    bits += _bits(_call28(de), 28) + [int(de.endswith(("/R", "/P")))]
    bits += [roger] + _bits(grid, 15) + _bits(i3, 3)
    return bits


def nonstandard(plain: str, hashed: str, extra: str = "", *, cq: bool = False,
                plain_first: bool = False) -> list[int]:
    """A message with a nonstandard call sign, in full, and another by its
    hash of 12 bits (i3 4)."""
    n58 = 0
    for char in plain.rjust(11):
        n58 = 38 * n58 + _A38.index(char)
    h12 = 0 if cq else hash22(hashed) >> 10
    report = {"": 0, "RRR": 1, "RR73": 2, "73": 3}[extra]
    return (_bits(h12, 12) + _bits(n58, 58) + [int(plain_first)] + _bits(report, 2)
            + [int(cq)] + _bits(4, 3))


def free_text(text: str) -> list[int]:
    """Free text of 13 characters at most (i3.n3 0.0)."""
    n = 0
    for char in text.ljust(13):
        n = 42 * n + _F42.index(char)
    return _bits(n, 71) + _bits(0, 3) + _bits(0, 3)


def crc14(message: Sequence[int]) -> list[int]:
    """The CRC's 14 bits: the 77 bits and five zeros, followed by 14 zeros,
    divided by x^14 + x^13 + x^10 + x^9 + x^8 + x^6 + x^4 + x^2 + x + 1."""
    poly = [int(c) for c in f"{0x6757:015b}"]
    work = [int(b) for b in message[:77]] + [0] * 5 + [0] * 14
    for i in range(82):
        if work[i]:
            for j in range(15):
                work[i + j] ^= poly[j]
    return work[82:]


def _parity_matrix() -> np.ndarray:
    columns = [[int(x) for x in triple.split()] for triple in PARITY.replace("\n", ",").split(",")
               if triple.strip()]
    matrix = np.zeros((83, 174), dtype=np.uint8)
    for column, rows in enumerate(columns):
        for row in rows:
            matrix[row - 1, column] = 1
    return matrix


def generator() -> np.ndarray:
    """The parity bits' rows, (83, 91): B^-1 A over GF(2), where the
    parity-check matrix is [A | B], the message bits then the parity bits."""
    h = _parity_matrix()
    a, b = h[:, :91].copy(), h[:, 91:].copy()
    augmented = np.concatenate([b, a], axis=1)
    rows = augmented.shape[0]
    for col in range(rows):
        pivot = next(r for r in range(col, rows) if augmented[r, col])
        augmented[[col, pivot]] = augmented[[pivot, col]]
        for r in range(rows):
            if r != col and augmented[r, col]:
                augmented[r] ^= augmented[col]
    return augmented[:, rows:]


_GENERATOR: np.ndarray | None = None


def codeword(message: Sequence[int]) -> list[int]:
    """A message's 174 bits: the 77, the CRC's 14 and the 83 parity bits."""
    global _GENERATOR
    if _GENERATOR is None:
        _GENERATOR = generator()
    systematic = [int(b) for b in message[:77]] + crc14(message)
    parity = (_GENERATOR.astype(np.int64) @ np.array(systematic)) % 2
    return systematic + [int(p) for p in parity]


def tones(bits: Sequence[int]) -> list[int]:
    """A codeword's 79 tones: a Costas array, 29 data symbols, a Costas
    array, 29, a Costas array; three bits a symbol, Gray-coded."""
    data = [GRAY[_value(bits[3 * k:3 * k + 3])] for k in range(58)]
    return list(COSTAS) + data[:29] + list(COSTAS) + data[29:] + list(COSTAS)


_PULSES: dict[tuple[int, float], np.ndarray] = {}


def _pulse(symbol: int = FT8_SYMBOL, bt: float = FT8_BT) -> np.ndarray:
    """The Gaussian-smoothed frequency pulse over three symbols, unit area
    a symbol (the paper's Equation 3)."""
    if (symbol, bt) not in _PULSES:
        t = (np.arange(3 * symbol) - 1.5 * symbol + 0.5) / symbol
        c = math.pi * math.sqrt(2 / math.log(2)) * bt
        _PULSES[symbol, bt] = np.array([0.5 * (math.erf(c * (x + 0.5)) - math.erf(c * (x - 0.5))) for x in t])
    return _PULSES[symbol, bt]


def _gfsk(symbols: Sequence[int], frequency_hz: float, symbol: int, tone_hz: float, bt: float, ramp: int,
          drift_hz_s: float, phase: float, analytic: bool) -> np.ndarray:
    """GFSK's audio of ``symbols``, tone 0 at ``frequency_hz``, unit
    amplitude, a linear drift, its ends ramped over ``ramp`` samples by a
    raised cosine; ``analytic``, as complex samples whose real part is
    that audio, its positive frequencies alone."""
    n = len(symbols)
    pulse = _pulse(symbol, bt)
    unit = 2 * math.pi * tone_hz / RATE_HZ
    steps = np.zeros((n + 2) * symbol)
    for j, tone in enumerate(symbols):
        steps[j * symbol:(j + 3) * symbol] += unit * tone * pulse
    steps[:2 * symbol] += unit * symbols[0] * pulse[symbol:]
    steps[n * symbol:(n + 2) * symbol] += unit * symbols[-1] * pulse[:2 * symbol]
    steps = steps[symbol:(n + 1) * symbol]
    time = np.arange(len(steps)) / RATE_HZ
    carrier = 2 * math.pi * (frequency_hz + drift_hz_s * time) / RATE_HZ
    angle = phase + np.cumsum(steps + carrier)
    audio = np.exp(1j * (angle - math.pi / 2)) if analytic else np.sin(angle)
    shape = 0.5 * (1 - np.cos(np.pi * np.arange(ramp) / ramp))
    audio[:ramp] *= shape
    audio[-ramp:] *= shape[::-1]
    return audio


def ft8_audio(symbols: Sequence[int], frequency_hz: float, *, drift_hz_s: float = 0.0,
              phase: float = 0.0, analytic: bool = False) -> np.ndarray:
    """The GFSK audio of 79 tones, BT 2.0, ramped over an eighth of a
    symbol (``_gfsk``)."""
    return _gfsk(symbols, frequency_hz, FT8_SYMBOL, FT8_TONE_HZ, FT8_BT, FT8_SYMBOL // 8,
                 drift_hz_s, phase, analytic)


# ---------------------------------------------------------------- FT4's transmission

def ft4_codeword(message: Sequence[int]) -> list[int]:
    """FT4's 174 bits: the 77 XORed with ``FT4_XOR``, then FT8's CRC and
    parity bits on them."""
    return codeword([int(bit) ^ x for bit, x in zip(message[:77], FT4_XOR)])


def ft4_tones(bits: Sequence[int]) -> list[int]:
    """A codeword's 105 tones: R, S1, 29 data, S2, 29, S3, 29, S4, R;
    two bits a symbol, Gray-coded."""
    data = [FT4_GRAY[_value(bits[2 * k:2 * k + 2])] for k in range(87)]
    s1, s2, s3, s4 = (list(costas) for costas in FT4_COSTAS)
    return [0] + s1 + data[:29] + s2 + data[29:58] + s3 + data[58:] + s4 + [0]


def ft4_audio(symbols: Sequence[int], frequency_hz: float, *, drift_hz_s: float = 0.0,
              phase: float = 0.0, analytic: bool = False) -> np.ndarray:
    """The GFSK audio of 105 tones, BT 1.0, ramped over the whole of each
    ramp symbol (``_gfsk``)."""
    return _gfsk(symbols, frequency_hz, FT4_SYMBOL, FT4_TONE_HZ, FT4_BT, FT4_SYMBOL,
                 drift_hz_s, phase, analytic)


# ---------------------------------------------------------------- WSPR's messages

def _wspr_call28(call: str) -> int:
    if len(call) >= 3 and call[2].isdigit():
        six = call.ljust(6)
    elif len(call) >= 2 and call[1].isdigit():
        six = (" " + call).ljust(6)
    else:
        raise ValueError(f"not a WSPR call sign: {call}")
    values = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ "
    n = values.index(six[0])
    n = n * 36 + values.index(six[1])
    n = n * 10 + values.index(six[2])
    for char in six[3:]:
        n = n * 27 + values.index(char) - 10
    return n


def wspr_standard(call: str, locator: str, dbm: int) -> list[int]:
    """A beacon's 50 bits: its call sign, locator of four and power."""
    if dbm % 10 not in (0, 3, 7) or not 0 <= dbm <= 60:
        raise ValueError(f"not a WSPR power: {dbm}")
    l1, l2 = ord(locator[0]) - 65, ord(locator[1]) - 65
    m1 = (179 - 10 * l1 - int(locator[2])) * 180 + 10 * l2 + int(locator[3])
    return _bits(_wspr_call28(call), 28) + _bits(m1 * 128 + dbm + 64, 22)


def lookup3(data: bytes, seed: int) -> int:
    """Bob Jenkins's lookup3 hashlittle, from its description, words read
    in little-endian order."""
    mask = 0xFFFFFFFF

    def rot(x: int, k: int) -> int:
        return ((x << k) | (x >> (32 - k))) & mask

    a = b = c = (0xDEADBEEF + len(data) + seed) & mask
    while len(data) > 12:
        a = (a + int.from_bytes(data[:4], "little")) & mask
        b = (b + int.from_bytes(data[4:8], "little")) & mask
        c = (c + int.from_bytes(data[8:12], "little")) & mask
        for x, y, z, k in ((0, 2, 1, 4), (1, 0, 2, 6), (2, 1, 0, 8), (0, 2, 1, 16), (1, 0, 2, 19), (2, 1, 0, 4)):
            v = [a, b, c]
            v[x] = (v[x] - v[y]) & mask
            v[x] ^= rot(v[y], k)
            v[y] = (v[y] + v[z]) & mask
            a, b, c = v
        data = data[12:]
    if not data:
        return c
    data = data + bytes(12 - len(data))
    a = (a + int.from_bytes(data[:4], "little")) & mask
    b = (b + int.from_bytes(data[4:8], "little")) & mask
    c = (c + int.from_bytes(data[8:12], "little")) & mask
    for x, y, k in ((2, 1, 14), (0, 2, 11), (1, 0, 25), (2, 1, 16), (0, 2, 4), (1, 0, 14), (2, 1, 24)):
        v = [a, b, c]
        v[x] ^= v[y]
        v[x] = (v[x] - rot(v[y], k)) & mask
        a, b, c = v
    return c


def wspr_hashed(call: str, locator6: str, dbm: int) -> list[int]:
    """The second message: the call sign's hash of 15 bits, a locator of
    six characters in the call sign's place, its first character last."""
    if dbm % 10 not in (0, 3, 7) or not 0 <= dbm <= 60:
        raise ValueError(f"not a WSPR power: {dbm}")
    rotated = locator6[1:] + locator6[0]
    h = lookup3(call.encode("ascii"), WSPR_SEED) & 0x7FFF
    return _bits(_wspr_call28(rotated), 28) + _bits(h * 128 + (63 - dbm), 22)


def wspr_symbols(bits: Sequence[int]) -> list[int]:
    """The 162 symbols: the 50 bits and 31 zeros convolutionally coded,
    interleaved by bit reversal, each twice its data bit plus its sync bit."""
    register = 0
    coded: list[int] = []
    for bit in list(bits) + [0] * 31:
        register = ((register << 1) | int(bit)) & 0xFFFFFFFF
        for poly in WSPR_POLYNOMIALS:
            coded.append(bin(register & poly).count("1") % 2)
    sent = [0] * WSPR_SYMBOLS
    k = 0
    for i in range(256):
        j = int(f"{i:08b}"[::-1], 2)
        if j < WSPR_SYMBOLS:
            sent[j] = coded[k]
            k += 1
    return [int(s) + 2 * d for s, d in zip(WSPR_SYNC, sent)]


def wspr_audio(symbols: Sequence[int], centre_hz: float, *, drift_hz: float = 0.0,
               phase: float = 0.0, analytic: bool = False) -> np.ndarray:
    """The 4-FSK audio of 162 symbols centred on ``centre_hz``, unit
    amplitude, drifting by ``drift_hz`` over the message; ``analytic``, as
    ``ft8_audio``'s."""
    tone = np.repeat(np.array(symbols, dtype=np.float64) - 1.5, WSPR_SYMBOL)
    time = np.arange(len(tone)) / RATE_HZ
    total = len(symbols) * WSPR_SYMBOL / RATE_HZ
    frequency = centre_hz + drift_hz * (time / total - 0.5) + tone * WSPR_TONE_HZ
    angle = phase + np.cumsum(2 * math.pi * frequency / RATE_HZ)
    return np.exp(1j * (angle - math.pi / 2)) if analytic else np.sin(angle)


# ---------------------------------------------------------------- scenes

@dataclass(frozen=True)
class Station:
    """An FT8 transmission: its message's text and bits, tone 0's audio
    frequency, its start against the slot's 0.5 s, SNR and drift."""

    text: str
    bits: tuple[int, ...]
    frequency_hz: float
    dt_s: float
    snr_db: float
    drift_hz_s: float = 0.0

    def audio(self, rng: np.random.Generator) -> np.ndarray:
        return ft8_audio(tones(codeword(self.bits)), self.frequency_hz, drift_hz_s=self.drift_hz_s,
                         phase=float(rng.uniform(0, 2 * math.pi)))


@dataclass(frozen=True)
class Ft4Station(Station):
    """An FT4 transmission, as ``Station`` holds it, its start against
    the slot's 0.5 s."""

    def audio(self, rng: np.random.Generator) -> np.ndarray:
        return ft4_audio(ft4_tones(ft4_codeword(self.bits)), self.frequency_hz, drift_hz_s=self.drift_hz_s,
                         phase=float(rng.uniform(0, 2 * math.pi)))


@dataclass(frozen=True)
class Beacon:
    """A WSPR transmission: its message's text and bits, centre audio
    frequency, start against the minute's 1 s, SNR and drift."""

    text: str
    bits: tuple[int, ...]
    frequency_hz: float
    dt_s: float
    snr_db: float
    drift_hz: float = 0.0

    def audio(self, rng: np.random.Generator) -> np.ndarray:
        return wspr_audio(wspr_symbols(self.bits), self.frequency_hz, drift_hz=self.drift_hz,
                          phase=float(rng.uniform(0, 2 * math.pi)))


def amplitude(snr_db: float, noise_rms: float = 1.0) -> float:
    """A sine's amplitude for an SNR in 2,500 Hz over white noise of
    ``noise_rms`` across the audio's 6 kHz."""
    return math.sqrt(2 * 10 ** (snr_db / 10) * noise_rms ** 2 * 2500 / (RATE_HZ / 2))


def slot_audio(transmissions: Sequence[Station | Ft4Station | Beacon], seconds: float, search_s: float,
               rng: np.random.Generator, noise_rms: float = 1.0) -> np.ndarray:
    """A slot's audio, beginning ``search_s`` before its signals' start:
    the transmissions over white noise, float32."""
    count = int(round(seconds * RATE_HZ))
    audio = rng.normal(0.0, noise_rms, count)
    for transmission in transmissions:
        wave = transmission.audio(rng) * amplitude(transmission.snr_db, noise_rms)
        start = int(round((search_s + transmission.dt_s) * RATE_HZ))
        end = min(count, start + len(wave))
        if start < end:
            audio[max(0, start):end] += wave[max(0, -start):end - start]
    return audio.astype(np.float32)


def call(rng: np.random.Generator) -> str:
    """A fictitious call sign under the Q prefix: Q, a digit, two or three
    letters (a letter after the Q would read as Guinea's 3X)."""
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    suffix = "".join(rng.choice(list(letters), size=int(rng.integers(2, 4))))
    return f"Q{int(rng.integers(0, 10))}{suffix}"


def sea_locator(rng: np.random.Generator, length: int = 4) -> str:
    """A locator in one of ``SEA_FIELDS``."""
    out = str(rng.choice(SEA_FIELDS)) + f"{int(rng.integers(0, 10))}{int(rng.integers(0, 10))}"
    if length == 6:
        out += chr(65 + int(rng.integers(0, 24))) + chr(65 + int(rng.integers(0, 24)))
    return out


def ft8_message(rng: np.random.Generator) -> tuple[str, list[int]]:
    """A message as a QSO's turns send them: a CQ with its locator, a
    call with a locator or report, a roger, RR73, 73, or free text."""
    one, other = call(rng), call(rng)
    kind = int(rng.integers(0, 7))
    if kind == 0:
        grid = sea_locator(rng)
        return f"CQ {one} {grid}", standard("CQ", one, grid)
    if kind == 1:
        grid = sea_locator(rng)
        return f"{one} {other} {grid}", standard(one, other, grid)
    report = int(rng.integers(-24, 20))
    if kind == 2:
        return f"{one} {other} {report:+03d}", standard(one, other, f"{report:+03d}")
    if kind == 3:
        return f"{one} {other} R{report:+03d}", standard(one, other, f"R{report:+03d}")
    if kind == 4:
        return f"{one} {other} RR73", standard(one, other, "RR73")
    if kind == 5:
        return f"{one} {other} 73", standard(one, other, "73")
    text = f"TNX {int(rng.integers(0, 1000)):03d} QSO"
    return text, free_text(text)


def _frequencies(rng: np.random.Generator, count: int, low_hz: float, high_hz: float,
                 spacing_hz: float) -> list[float]:
    """``count`` frequencies from ``low_hz`` to ``high_hz``, at least
    ``spacing_hz`` apart: distinct places of a grid of one and a half
    times that, each moved by up to half of it."""
    places = np.arange(low_hz, high_hz - spacing_hz / 2, 1.5 * spacing_hz)
    if count > len(places):
        raise ValueError(f"{count} transmissions do not fit {spacing_hz} Hz apart")
    chosen = rng.choice(len(places), size=count, replace=False)
    return [float(places[i] + rng.uniform(0, spacing_hz / 2)) for i in chosen]


def ft8_stations(rng: np.random.Generator, count: int, snr_db: float | tuple[float, float],
                 dt_s: float | tuple[float, float], low_hz: float = 200.0, high_hz: float = 2950.0,
                 spacing_hz: float = 60.0) -> list[Station]:
    """``count`` stations at distinct frequencies at least ``spacing_hz``
    apart where they fit, at an SNR and time offset, each fixed or drawn
    within its bounds."""
    stations: list[Station] = []
    for frequency in _frequencies(rng, count, low_hz, high_hz, spacing_hz):
        text, bits = ft8_message(rng)
        snr = float(rng.uniform(*snr_db)) if isinstance(snr_db, tuple) else float(snr_db)
        dt = float(rng.uniform(*dt_s)) if isinstance(dt_s, tuple) else float(dt_s)
        stations.append(Station(text, tuple(bits), round(frequency, 1), dt, snr,
                                float(rng.uniform(-0.1, 0.1))))
    return stations


def busy_slot(rng: np.random.Generator, count: int = 50) -> list[Station]:
    """A busy band's slot: ``count`` stations across 200 to 2,950 Hz, from
    -20 to +10 dB, their clocks within half a second, some overlapping."""
    return ft8_stations(rng, count, (-20.0, 10.0), (-0.5, 0.5), spacing_hz=30.0)


def ft4_stations(rng: np.random.Generator, count: int, snr_db: float | tuple[float, float],
                 dt_s: float | tuple[float, float], low_hz: float = 200.0, high_hz: float = 2900.0,
                 spacing_hz: float = 100.0) -> list[Ft4Station]:
    """FT4's stations as ``ft8_stations`` makes FT8's, their signals
    83 Hz wide."""
    return [Ft4Station(one.text, one.bits, one.frequency_hz, one.dt_s, one.snr_db, one.drift_hz_s)
            for one in ft8_stations(rng, count, snr_db, dt_s, low_hz, high_hz, spacing_hz)]


def busy_ft4(rng: np.random.Generator, count: int = 50) -> list[Ft4Station]:
    """A busy contest's slot: ``count`` stations across 200 to 2,900 Hz,
    from -15 to +10 dB, their clocks within a quarter second, overlapping
    as 50 cannot fit apart."""
    return ft4_stations(rng, count, (-15.0, 10.0), (-0.25, 0.25), spacing_hz=35.0)


def wspr_beacons(rng: np.random.Generator, count: int, snr_db: float | tuple[float, float],
                 dt_s: float | tuple[float, float], spacing_hz: float = 8.0,
                 hashed_share: float = 0.0) -> list[Beacon]:
    """``count`` beacons at least ``spacing_hz`` apart within the 200 Hz
    around 1,500 Hz, some sending the second message."""
    beacons: list[Beacon] = []
    for frequency in _frequencies(rng, count, 1405.0, 1595.0, spacing_hz):
        name = call(rng)
        dbm = int(rng.choice([0, 3, 7, 10, 13, 17, 20, 23, 27, 30, 33, 37]))
        if rng.random() < hashed_share:
            grid = sea_locator(rng, 6)
            text, bits = f"<{name}> {grid} {dbm}", wspr_hashed(name, grid, dbm)
        else:
            grid = sea_locator(rng)
            text, bits = f"{name} {grid} {dbm}", wspr_standard(name, grid, dbm)
        snr = float(rng.uniform(*snr_db)) if isinstance(snr_db, tuple) else float(snr_db)
        dt = float(rng.uniform(*dt_s)) if isinstance(dt_s, tuple) else float(dt_s)
        beacons.append(Beacon(text, tuple(bits), round(frequency, 1), dt, snr,
                              float(rng.uniform(-1.0, 1.0))))
    return beacons


def busy_wspr(rng: np.random.Generator, count: int = 20) -> list[Beacon]:
    """A busy band's two minutes: ``count`` beacons from -28 to +5 dB."""
    return wspr_beacons(rng, count, (-28.0, 5.0), (-0.5, 0.5), spacing_hz=6.0)


# ---------------------------------------------------------------- the fake rtl_tcp's band

# The "ft8" device's band (tests/fake_rtl_tcp.py): 6 m's FT8 and WSPR dial frequencies, as WSJT-X's own list
# gives them, and their fictitious stations, each its message's fields and audio frequency.
BAND_FT8_DIAL_HZ = 50_313_000
BAND_WSPR_DIAL_HZ = 50_293_000
BAND_FT4_DIAL_HZ = 50_318_000   # FT4's 6 m dial ("The FT4 Protocol for Digital Contesting", 2019)
BAND_STATIONS = (("CQ", "Q1FT", "BE14", 600.0), ("Q1FT", "Q2WX", "FE52", 1_200.0), ("CQ", "Q3SEA", "JD84", 1_800.0))
BAND_BEACONS = (("Q4WS", "GM25", 23, 1_450.0), ("Q5WP", "LD60", 30, 1_550.0))
BAND_FT4_STATIONS = (("CQ", "Q6FF", "HD27", 900.0), ("Q6FF", "Q7FG", "FD43", 1_500.0))
BAND_DT_S = 0.2                 # their clocks this far behind UTC's
BAND_SNR_DB = 0.0
AUDIO_CENTRE_HZ = 1_500.0       # a USB channel's centre above its dial
FT8_START_S = 0.5               # the first symbol's start in its slot


class Band:
    """A band's FT8 stations, every slot of UTC, FT4 stations, every 7.5 s,
    and WSPR beacons, every even minute, by ``clock``'s time, at their
    dial frequencies, as the
    fake rtl_tcp's ``sky`` takes them (tests/fakes.py), whose frequency is
    FT8's dial: their ``samples`` alone for a span of time, at a rate and
    the dial's offset, over a noise whose RMS the caller gives, at
    ``snr_db`` in 2,500 Hz. The span's start is placed on the clock at the
    first call and counted from there, as a paced stream's samples are."""

    def __init__(self, ft8_dial_hz: float = BAND_FT8_DIAL_HZ, wspr_dial_hz: float = BAND_WSPR_DIAL_HZ,
                 stations: Sequence[tuple[str, str, str, float]] = BAND_STATIONS,
                 beacons: Sequence[tuple[str, str, int, float]] = BAND_BEACONS, snr_db: float = BAND_SNR_DB,
                 dt_s: float = BAND_DT_S, clock: Callable[[], float] = time.time,
                 ft4_dial_hz: float = BAND_FT4_DIAL_HZ,
                 ft4_stations: Sequence[tuple[str, str, str, float]] = BAND_FT4_STATIONS) -> None:
        self._clock = clock
        self._ft8 = [Station(f"{to} {de} {extra}", tuple(standard(to, de, extra)), frequency, dt_s, snr_db)
                     for to, de, extra, frequency in stations]
        self._ft4 = [Ft4Station(f"{to} {de} {extra}", tuple(standard(to, de, extra)), frequency, dt_s, snr_db)
                     for to, de, extra, frequency in ft4_stations]
        self._wspr = [Beacon(f"{call} {grid} {dbm}", tuple(wspr_standard(call, grid, dbm)), frequency, dt_s, snr_db)
                      for call, grid, dbm, frequency in beacons]
        self._layers = ((0.0, 15.0, FT8_START_S, self._ft8), (ft4_dial_hz - ft8_dial_hz, 7.5, 0.5, self._ft4),
                        (wspr_dial_hz - ft8_dial_hz, 120.0, 1.0, self._wspr))
        self._epoch_s: float | None = None
        self._made: dict[float, np.ndarray] = {}    # each layer's slot, at 12 kS/s, the same every slot

    def texts(self) -> list[str]:
        """What the band's stations and beacons say."""
        return [one.text for one in self._ft8 + self._ft4 + self._wspr]

    def _slot(self, period_s: float, start_s: float, sent: Sequence[Station | Beacon]) -> np.ndarray:
        """A layer's slot as complex samples at 12 kS/s from its start, the
        band shifted down by AUDIO_CENTRE_HZ."""
        key = period_s
        if key not in self._made:
            out = np.zeros(int(period_s * RATE_HZ), np.complex128)
            for one in sent:
                if isinstance(one, Ft4Station):
                    wave = ft4_audio(ft4_tones(ft4_codeword(one.bits)), one.frequency_hz - AUDIO_CENTRE_HZ,
                                     analytic=True)
                elif isinstance(one, Station):
                    wave = ft8_audio(tones(codeword(one.bits)), one.frequency_hz - AUDIO_CENTRE_HZ, analytic=True)
                else:
                    wave = wspr_audio(wspr_symbols(one.bits), one.frequency_hz - AUDIO_CENTRE_HZ, analytic=True)
                at = int(round((start_s + one.dt_s) * RATE_HZ))
                end = min(len(out), at + len(wave))
                out[at:end] += 10 ** (one.snr_db / 20) * wave[:end - at]
            self._made[key] = out
        return self._made[key]

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        if self._epoch_s is None:
            self._epoch_s = self._clock() - start_s
        steps = start_s + np.arange(count) / rate_hz
        times = self._epoch_s + steps      # on the clock
        density = noise_rms ** 2 / rate_hz
        unit = math.sqrt(density * 2_500.0)        # a complex tone at 0 dB in 2,500 Hz
        out = np.zeros(count, np.complex128)
        for shift_hz, period_s, signals_s, sent in self._layers:
            if not sent:
                continue
            first, last = math.floor(times[0] / period_s), math.floor(times[-1] / period_s)
            for t0_s in (index * period_s for index in range(first, last + 1)):
                inside = (times >= t0_s) & (times < t0_s + period_s)
                if not inside.any():
                    continue
                slot = self._slot(period_s, signals_s, sent)
                # Within the slot, from the epoch's distance to it, so that the large times lose no precision.
                within = (self._epoch_s - t0_s) + steps[inside]
                at = within * RATE_HZ
                index = np.minimum(at.astype(np.int64), len(slot) - 2)
                share = at - index
                band = slot[index] * (1.0 - share) + slot[index + 1] * share     # linearly between its samples
                turn = np.exp(2j * np.pi * (offset_hz + shift_hz + AUDIO_CENTRE_HZ) * within)
                out[inside] += unit * band * turn
        return out.astype(np.complex64)
