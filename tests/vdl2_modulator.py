"""VDL Mode 2's bursts made from known content, as an aircraft or a ground
station sends them, for the tests and tools/measure_plugins.py
(docs/design/plugins.md, ACARS, the thirteenth plugin): fictitious
messages, never a recording. The registrations begin with ``QQ``, which no
country has, as ITU leaves the Q prefixes out, the flights with ``XX``, and
the aircraft's addresses with ``F0``, a block that no State has and ICAO
keeps for temporary ones.

Written from ICAO's Annex 10, Volume III, Part I, 6.4.2 and 6.4.3, apart
from the plugin's code (radiolack/plugins/vdl2_link.py): ``frame_bits`` lays
a frame of the link layer out, its check divided bit after bit, its zeros
stuffed; ``octets`` closes the bits of a burst's frames between flags and
adds Reed-Solomon's check octets, computed by the generator polynomial's
division, and the interleaving; ``burst_bits`` puts the header before them,
its parity by the Annex's matrix, and scrambles both. The frame's own layout
and the way ACARS stands in it, which the Annex leaves to a manual, are
facts read in dumpvdl2 and libacars.

``Transmission`` sends a burst: the ramp-up, the unique word, then each three
bits as a change of phase, 10,500 a second, through the whole raised cosine
of 0.6 that the Annex gives the transmitter, computed at each sample's time,
with the carrier off by ``offset_hz``, the symbols' clock by ``clock_ppm``,
at a C/N of the burst's mean power in the channel's 25 kHz. ``Scene`` lays
transmissions over white noise, block after block. ``Traffic`` sends a few
fictitious aircraft's messages on three channels round and round, as the fake
rtl_tcp's ``sky`` takes them."""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

SYMBOLS_PER_S = 10_500.0
ROLL_OFF = 0.6
NOISE_BANDWIDTH_HZ = 25_000.0
NOISE_DENSITY = 1.0             # the scenes' noise power per hertz
OFFSET_HZ = 1_000.0             # the carrier's, at most: an aircraft's 5 ppm, and the receiver's own error
CLOCK_PPM = 50.0
TEXT_MAX = 220
LEVELS_DB = (10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0, 18.0, 20.0)

UNIQUE_WORD = "000 010 011 110 000 001 101 110 001 100 011 111 101 111 100 010"
RAMP = (0.2, 0.7, 1.0, 1.0, 1.0)        # the five symbols before it, their amplitudes
PULSE_SYMBOLS = 6                       # either side of its centre, that a symbol's pulse lasts
TURNS = {"000": 0, "001": 1, "011": 2, "010": 3, "110": 4, "111": 5, "101": 6, "100": 7}    # eighths, Table 6-1
PARITY = ("00000000111111111111",       # over the reserved symbol and the length
          "00111111000011111111",
          "11000111001100001111",
          "11011011010100110011",
          "01101001111001010101")
SCRAMBLER = "110100101011001"
FLAG = "01111110"

AIRCRAFT, GROUND, EVERYONE = 1, 4, 7    # an address's type
SOH, STX, ETX, ETB, NAK, DEL = "\x01", "\x02", "\x03", "\x17", "\x15", "\x7f"
LABELS = ("H1", "Q0", "5U", "10", "80", "SA", "B9", "_\x7f")
WORDS = ("TEST", "ETA", "FUEL", "GATE", "WIND", "REPORT", "POSITION", "CABIN", "CREW", "DELAY", "REQUEST", "CHECK",
         "ENGINE", "TEMP", "FLIGHT", "LEVEL", "PLEASE", "CONFIRM", "/", "-", "#", "0", "25", "1013", "270/45")


# ---------------------------------------------------------------- The link layer

def remainder_bits(sent: str, register: int) -> str:
    """CCITT's sixteen check bits of ``sent``, from ``register`` on, the
    polynomial x16 + x12 + x5 + 1 divided bit after bit."""
    for bit in sent:
        top = register >> 15 ^ int(bit)
        register = (register << 1 ^ (0x1021 if top else 0)) & 0xFFFF
    return f"{register:016b}"


def octet_bits(data: bytes) -> str:
    """Each octet's bits, the lowest first."""
    return "".join(f"{octet:08b}"[::-1] for octet in data)


@dataclass(frozen=True)
class Block:
    """An ACARS block as sent, its fields as long as they must be."""

    mode: str = "2"
    registration: str = ".QQ-TST"
    acknowledgement: str = NAK
    label: str = "H1"
    block_id: str = "1"
    text: str = ""
    more: bool = False

    def data(self) -> bytes:
        """The block as a frame carries it: what names ACARS, the block,
        each character with its odd parity, its check and ``DEL``."""
        text = (self.mode + self.registration + self.acknowledgement + self.label + self.block_id
                + (STX + self.text if self.text else "") + (ETB if self.more else ETX))
        sent = bytes(value | (value.bit_count() + 1 & 1) << 7 for value in text.encode("ascii"))
        check = remainder_bits(octet_bits(sent), 0)
        return b"\xff\xff\x01" + sent + bytes(int(check[at:at + 8][::-1], 2) for at in (0, 8)) + b"\x7f"


@dataclass(frozen=True)
class Frame:
    """A frame of the link layer: each address its type and its 24 bits, its
    first bit beside them, the control octet and what it carries."""

    source: tuple[int, int] = (AIRCRAFT, 0xF00001)
    destination: tuple[int, int] = (GROUND, 0x10ABCD)
    control: int = 0x00
    data: bytes = b""
    on_ground: bool = False             # the sending aircraft
    response: bool = False


def frame_bits(frame: Frame) -> str:
    """A frame, its zeros stuffed, without its flags."""
    sent = ""
    for first, (kind, address), last in ((frame.on_ground, frame.destination, False),
                                         (frame.response, frame.source, True)):
        address_bits = f"{int(first)}{kind:03b}{address:024b}"
        for at in range(0, 28, 7):
            sent += str(int(last and at == 21)) + address_bits[at:at + 7]
    sent += octet_bits(bytes([frame.control]) + frame.data)
    sent += "".join("10"[int(bit)] for bit in remainder_bits(sent, 0xFFFF))
    stuffed, ones = "", 0
    for bit in sent:
        stuffed += bit
        ones = ones + 1 if bit == "1" else 0
        if ones == 5:
            stuffed, ones = stuffed + "0", 0
    return stuffed


# ---------------------------------------------------------------- The burst

def _times(a: int, b: int) -> int:
    """The product in the field of x8 + x7 + x2 + x + 1."""
    product = 0
    while b:
        if b & 1:
            product ^= a
        a, b = a << 1 ^ (0x187 if a & 0x80 else 0), b >> 1
    return product


def _generator() -> list[int]:
    """The product of x - 2^i for i from 120 to 125, its highest power
    first."""
    root = 1
    for _ in range(120):
        root = _times(root, 2)
    product = [1]
    for _ in range(6):
        product = [a ^ _times(root, b) for a, b in zip(product + [0], [0] + product)]
        root = _times(root, 2)
    return product


GENERATOR = _generator()


def check_octets(row: bytes) -> bytes:
    """The octets sent after a row of 249 at most, zeros in place of those
    that it lacks: none, two, four or six."""
    left = list(row.ljust(249, b"\0")) + [0] * 6
    for at in range(249):
        factor = left[at]
        if factor:
            for place, term in enumerate(GENERATOR):
                left[at + place] ^= _times(factor, term)
    return bytes(left[249:])[:0 if len(row) < 3 else 2 if len(row) < 31 else 4 if len(row) < 68 else 6]


def data_bits(frames: Sequence[Frame]) -> str:
    """The frames, a flag before each and one at the end."""
    return "".join(FLAG + frame_bits(each) for each in frames) + FLAG


def octets(sent: str) -> bytes:
    """The octets that carry ``sent``, with their check octets, column after
    column."""
    padded = sent + "0" * (-len(sent) % 8)
    data = bytes(int(padded[at:at + 8][::-1], 2) for at in range(0, len(padded), 8))
    rows = [data[at:at + 249] for at in range(0, len(data), 249)]
    checks = [check_octets(row) for row in rows]
    return bytes(part[column] for parts, width in ((rows, 249), (checks, 6)) for column in range(width)
                 for part in parts if column < len(part))


def burst_bits(sent: str) -> str:
    """What follows the unique word: the header and the octets, scrambled,
    then zeros up to a whole symbol."""
    header = "000" + f"{len(sent):017b}"[::-1]
    header += "".join(str(sum(int(a) & int(b) for a, b in zip(row, header)) % 2) for row in PARITY)
    clear = header + octet_bits(octets(sent))
    register = [int(bit) for bit in SCRAMBLER]
    scrambled = ""
    for bit in clear:
        added = register[0] ^ register[14]
        register = [added] + register[:14]
        scrambled += str(int(bit) ^ added)
    return scrambled + "0" * (-len(scrambled) % 3)


def raised_cosine(symbols: np.ndarray) -> np.ndarray:
    """The pulse, at times counted in symbols from its centre."""
    below = 1 - (2 * ROLL_OFF * symbols) ** 2
    singular = np.abs(below) < 1e-9
    return np.where(singular, math.pi / 4 * np.sinc(1 / (2 * ROLL_OFF)),
                    np.sinc(symbols) * np.cos(math.pi * ROLL_OFF * symbols) / np.where(singular, 1, below))


@dataclass
class Transmission:
    """A burst in a scene: its ramp-up's first sample ``start``, its C/N in
    25 kHz, its carrier's offset and its clock's error."""

    frames: Sequence[Frame]
    start: int
    level_db: float
    offset_hz: float = 0.0
    clock_ppm: float = 0.0
    phase: float = 0.0
    bits: str | None = None             # what follows its unique word, if not its frames' own
    _symbols: np.ndarray | None = field(default=None, repr=False)

    @property
    def symbol_s(self) -> float:
        return 1 / (SYMBOLS_PER_S * (1 + self.clock_ppm / 1e6))

    @property
    def word_s(self) -> float:
        """When its unique word's first symbol is centred, from its
        start."""
        return (PULSE_SYMBOLS + len(RAMP)) * self.symbol_s

    def symbols(self) -> np.ndarray:
        if self._symbols is None:
            sent = UNIQUE_WORD.replace(" ", "") + (self.bits if self.bits is not None
                                                   else burst_bits(data_bits(self.frames)))
            turns = [0] * len(RAMP) + [TURNS[sent[at:at + 3]] for at in range(0, len(sent), 3)]
            symbols = np.exp(1j * math.pi / 4 * np.cumsum(turns))
            symbols[:len(RAMP)] *= RAMP
            self._symbols = symbols
        return self._symbols

    @property
    def length_s(self) -> float:
        return (len(self.symbols()) - 1 + 2 * PULSE_SYMBOLS) * self.symbol_s

    def end(self, rate_hz: float) -> int:
        return self.start + math.ceil(self.length_s * rate_hz)

    def at(self, elapsed: np.ndarray) -> np.ndarray:
        """Its samples at times counted in seconds from its start."""
        padded = np.concatenate((np.zeros(2 * PULSE_SYMBOLS), self.symbols(), np.zeros(2 * PULSE_SYMBOLS + 1)))
        places = elapsed / self.symbol_s - PULSE_SYMBOLS
        whole = np.floor(places).astype(np.int64)
        wave = np.zeros(len(elapsed), np.complex128)
        for near in range(1 - PULSE_SYMBOLS, PULSE_SYMBOLS + 1):
            index = np.clip(whole + near + 2 * PULSE_SYMBOLS, 0, len(padded) - 1)
            wave += padded[index] * raised_cosine(places - whole - near)
        # The raised cosine leaves 1 - ROLL_OFF / 4 of the symbols' power.
        power = 10 ** (self.level_db / 10) * NOISE_DENSITY * NOISE_BANDWIDTH_HZ / (1 - ROLL_OFF / 4)
        return (math.sqrt(power) * wave
                * np.exp(1j * (self.phase + 2 * math.pi * self.offset_hz * elapsed))).astype(np.complex64)

    def samples(self, first: int, count: int, rate_hz: float) -> np.ndarray:
        """Its samples for the scene's samples ``first`` to ``first +
        count``, zero outside it."""
        out = np.zeros(count, np.complex64)
        begins, ends = max(first, self.start), min(first + count, self.end(rate_hz))
        if begins < ends:
            out[begins - first:ends - first] = self.at((np.arange(begins, ends) - self.start) / rate_hz)
        return out


@dataclass
class Scene:
    """Transmissions over white noise of ``NOISE_DENSITY``, as complex
    samples at ``rate_hz`` centred on their channel; a block's noise comes
    from ``seed`` and the block's start."""

    rate_hz: float
    transmissions: list[Transmission]
    seed: int = 0
    end: int = 0
    _starts: list[int] = field(default_factory=list, repr=False)
    _longest: int = field(default=0, repr=False)

    def __post_init__(self) -> None:
        self.transmissions.sort(key=lambda each: each.start)
        self._starts = [each.start for each in self.transmissions]
        self._longest = max((each.end(self.rate_hz) - each.start for each in self.transmissions), default=0)

    def block(self, start: int, count: int, noise: bool = True) -> np.ndarray:
        """Samples ``start`` to ``start + count``."""
        samples = np.zeros(count, np.complex64)
        if noise:
            rng = np.random.default_rng((self.seed, start))
            sigma = math.sqrt(NOISE_DENSITY * self.rate_hz / 2)
            samples += rng.normal(0.0, sigma, count) + 1j * rng.normal(0.0, sigma, count)
        first = bisect.bisect_left(self._starts, start - self._longest)
        for each in self.transmissions[first:bisect.bisect_left(self._starts, start + count)]:
            samples += each.samples(start, count, self.rate_hz)
        return samples


# ---------------------------------------------------------------- The measure's scenes

def message(rng: np.random.Generator, length: int | None = None) -> Frame:
    """A frame that carries a fictitious ACARS block, from an aircraft or to
    one, its text as long as ``length``, or drawn from none to the
    longest."""
    length = int(rng.integers(0, TEXT_MAX + 1)) if length is None else length
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    down = rng.random() < 0.6
    text = (f"M{rng.integers(0, 100):02d}AXX{rng.integers(0, 10_000):04d}" if down else "")
    while len(text) < length:
        text += str(rng.choice(WORDS)) + ("\r\n" if rng.random() < 0.1 else " ")
    block = Block("2", ".QQ-" + "".join(rng.choice(list(letters), 3)),
                  NAK if rng.random() < 0.7 else str(rng.choice(list(letters if down else "0123456789"))),
                  str(rng.choice(LABELS)), str(rng.choice(list("0123456789" if down else letters))), text[:length],
                  bool(rng.random() < 0.2))
    ends = ((AIRCRAFT, 0xF00000 | int(rng.integers(0, 0x8000))), (GROUND, 0x100000 | int(rng.integers(0, 0x10000))))
    source, destination = ends if down else ends[::-1]
    control = int(rng.integers(0, 8)) << 5 | int(rng.integers(0, 8)) << 1       # an information frame's two numbers
    return Frame(source, destination, control, block.data())


def _sent(rng: np.random.Generator, frames: Sequence[Frame], start: int, level_db: float) -> Transmission:
    return Transmission(frames, start, level_db, float(rng.uniform(-OFFSET_HZ, OFFSET_HZ)),
                        float(rng.uniform(-CLOCK_PPM, CLOCK_PPM)), float(rng.uniform(0, 2 * math.pi)))


def alone(rate_hz: float, count: int, seed: int, levels: Sequence[float] = LEVELS_DB) -> Scene:
    """``count`` messages at each level, a burst each, in a random order one
    after another, 0.02 to 0.1 s apart."""
    rng = np.random.default_rng(seed)
    transmissions = []
    time_s = 0.1
    for level in rng.permutation(np.repeat(levels, count)).tolist():
        sent = _sent(rng, [message(rng)], round(time_s * rate_hz), level)
        transmissions.append(sent)
        time_s = sent.end(rate_hz) / rate_hz + float(rng.uniform(0.02, 0.1))
    return Scene(rate_hz, transmissions, seed, round((time_s + 0.1) * rate_hz))


def busy(rate_hz: float, seconds: float, seed: int, level_db: float = 20.0,
         centres_hz: Sequence[float] = (0.0,)) -> Scene:
    """Channels centred on ``centres_hz`` that hardly rest for ``seconds``:
    bursts of one to three long messages, 0.02 s apart."""
    rng = np.random.default_rng(seed)
    transmissions = []
    for centre_hz in centres_hz:
        time_s = 0.0
        while time_s < seconds:
            frames = [message(rng, TEXT_MAX) for _ in range(int(rng.integers(1, 4)))]
            sent = _sent(rng, frames, round(time_s * rate_hz), level_db)
            sent.offset_hz += centre_hz
            transmissions.append(sent)
            time_s += sent.length_s + 0.02
    return Scene(rate_hz, transmissions, seed, round(seconds * rate_hz))


def quiet(rate_hz: float, seconds: float, seed: int) -> Scene:
    """Noise alone."""
    return Scene(rate_hz, [], seed, round(seconds * rate_hz))


# ---------------------------------------------------------------- The fake rtl_tcp's sky

def carried(block: Block, address: int) -> Frame:
    """The frame that carries ``block``, between a ground station and the
    aircraft at ``address``."""
    ends = (AIRCRAFT, address), (GROUND, 0x10ABCD)
    source, destination = ends if block.block_id.isdigit() else ends[::-1]
    return Frame(source, destination, data=block.data())


VDL2_HZ = 136_925_000           # Traffic's middle channel
TRAFFIC_S = 3.0                 # its messages come back this often
# Each burst's channel, in hertz from VDL2_HZ, its start and its frames: a request, on the common signalling channel, one
# from the ground, and a message in two blocks, the second after a frame without one.
SENT = (
    (50_000, 0.1, [carried(Block(registration=".QQ-TST", label="5U", block_id="2",
                                 text="M02AXX0123TEST WEATHER REQUEST"), 0xF00001)]),
    (0, 0.6, [carried(Block(registration=".QQ-ABC", acknowledgement="7", label="C1", block_id="K",
                            text="TEST WIND 270/45\r\nGATE 12"), 0xF01B44)]),
    (-50_000, 1.1, [carried(Block(registration=".QQ-ABC", label="H1", block_id="4", more=True,
                                  text="D07AXX0456#DFBTEST REPORT PART ONE\r\n"), 0xF01B44)]),
    (-50_000, 1.6, [Frame((AIRCRAFT, 0xF01B44), control=0x21, response=True),
                    carried(Block(registration=".QQ-ABC", label="H1", block_id="5",
                                  text="D07BXX0456TEST REPORT PART TWO"), 0xF01B44)]),
)


class Traffic:
    """``SENT``'s bursts, every ``TRAFFIC_S``, at ``level_db`` in 25 kHz, as
    the fake rtl_tcp's ``sky`` takes them (tests/fakes.py): their
    ``samples`` alone for a span of time, at a rate and an offset, over a
    noise whose RMS the caller gives."""

    def __init__(self, level_db: float = 24.0) -> None:
        self.sent = [(start_s, Transmission(frames, 0, level_db, float(offset_hz) + 300.0, 20.0))
                     for offset_hz, start_s, frames in SENT]
        assert all(start_s + each.length_s < TRAFFIC_S for start_s, each in self.sent)

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        out = np.zeros(count, np.complex64)
        times = start_s % TRAFFIC_S + np.arange(count) / rate_hz
        for begins_s, each in self.sent:
            for again in range(math.floor(times[-1] / TRAFFIC_S) + 1):
                elapsed = times - again * TRAFFIC_S - begins_s
                during = slice(*np.searchsorted(elapsed, (0.0, each.length_s)))
                out[during] += each.at(elapsed[during])
        out *= noise_rms / math.sqrt(NOISE_DENSITY * rate_hz)
        if offset_hz:
            turns = (offset_hz * start_s) % 1.0 + offset_hz / rate_hz * np.arange(count)
            out *= np.exp(2j * np.pi * (turns % 1.0)).astype(np.complex64)
        return out
