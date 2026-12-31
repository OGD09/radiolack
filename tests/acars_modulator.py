"""ACARS's blocks made from known content, as an aircraft or a ground
station sends them, for the tests and tools/measure_plugins.py
(docs/design/plugins.md, ACARS, the thirteenth plugin): fictitious
messages, never a recording. The registrations begin with ``QQ``, which no
country has, as ITU leaves the Q prefixes out, and the flights with ``XX``.

Written from WAVECOM's public description of ACARS, apart from the
plugin's code (radiolack/plugins/acars_link.py): ``bits`` lays a block out
one bit after another, sixteen characters of ones, ``+*``, two ``SYN``,
``SOH``, the block, its check, ``DEL``, each character's seven bits the
lowest first, then its odd parity; ``check_bits`` divides the block by the
polynomial in a register of sixteen bits, bit after bit.

``Transmission`` sends them at 2400 bits a second by keying the audio of an
AM carrier: a bit equal to the one before is a whole period of 2400 Hz, one
that changes half a period of 1200 Hz, the wave crossing zero between two
bits, its phase computed at each sample's time, not summed. The carrier
stands alone a moment before the block and after it, at an offset, with the
sender's clock off by ``clock_ppm``, at a modulation ``depth`` and at a C/N
of the carrier alone in the channel's 25 kHz. ``Scene`` lays transmissions
one after another over white noise, block after block. ``Traffic`` sends a
few fictitious aircraft's messages on three channels round and round, as the
fake rtl_tcp's ``sky`` takes them."""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

BAUD = 2400.0
NOISE_BANDWIDTH_HZ = 25_000.0
NOISE_DENSITY = 1.0             # the scenes' noise power per hertz
OFFSET_HZ = 1_000.0             # the carrier's, at most
CLOCK_PPM = 100.0
DEPTHS = (0.6, 0.9)
TEXT_MAX = 220
LEVELS_DB = (2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 10.0, 12.0, 16.0)

PRE_KEY = 16                    # characters of ones, without parity
SOH, STX, ETX, ETB, SYN, DEL = "\x01", "\x02", "\x03", "\x17", "\x16", "\x7f"
NAK = "\x15"

LABELS = ("H1", "Q0", "5U", "10", "80", "SA", "B9", "_\x7f")
WORDS = ("TEST", "ETA", "FUEL", "GATE", "WIND", "REPORT", "POSITION", "CABIN", "CREW", "DELAY", "REQUEST", "CHECK",
         "ENGINE", "TEMP", "FLIGHT", "LEVEL", "PLEASE", "CONFIRM", "/", "-", "#", "0", "25", "1013", "270/45")


@dataclass(frozen=True)
class Block:
    """A block as sent: its fields, each as long as it must be."""

    mode: str = "2"
    registration: str = ".QQ-TST"
    acknowledgement: str = NAK
    label: str = "H1"
    block_id: str = "1"
    text: str = ""
    more: bool = False

    @property
    def characters(self) -> str:
        assert len(self.registration) == 7 and len(self.label) == 2 and len(self.text) <= TEXT_MAX
        text = STX + self.text if self.text else ""
        return (self.mode + self.registration + self.acknowledgement + self.label + self.block_id + text
                + (ETB if self.more else ETX))


def character_bits(character: str) -> list[int]:
    seven = [ord(character) >> place & 1 for place in range(7)]
    return [*seven, 1 - sum(seven) % 2]


def check_bits(sent: Sequence[int]) -> list[int]:
    """The remainder of the bits, each divided as it comes by
    x^16 + x^12 + x^5 + 1, the highest power first."""
    register = [0] * 16                 # the powers 0 to 15
    for bit in sent:
        out = register[15] ^ bit
        register = [out, *register[:15]]
        register[5] ^= out
        register[12] ^= out
    return register[::-1]


def bits(block: Block) -> list[int]:
    sent = [bit for character in block.characters for bit in character_bits(character)]
    before = [bit for character in "+*" + SYN * 2 + SOH for bit in character_bits(character)]
    return [1] * (8 * PRE_KEY) + before + sent + check_bits(sent) + character_bits(DEL)


@dataclass
class Transmission:
    """A block in a scene: its carrier's first sample ``start``, its C/N in
    25 kHz, its carrier's offset, its clock's error, its modulation depth,
    how long the carrier stands alone before and after it, and whether its
    audio is the other way up."""

    block: Block
    start: int
    level_db: float
    offset_hz: float = 0.0
    clock_ppm: float = 0.0
    depth: float = 0.8
    phase: float = 0.0
    before_s: float = 0.03
    after_s: float = 0.01
    inverted: bool = False
    sent: list[int] | None = None       # its bits, if not the block's own
    _cycles: np.ndarray | None = field(default=None, repr=False)
    _edges: np.ndarray | None = field(default=None, repr=False)

    @property
    def bit_s(self) -> float:
        return 1 / (BAUD * (1 + self.clock_ppm / 1e6))

    def _made(self) -> tuple[np.ndarray, np.ndarray]:
        """The periods that each bit lasts, and those since the first bit's
        start at each bit's."""
        if self._cycles is None:
            sent = np.array(self.sent if self.sent is not None else bits(self.block))
            self._cycles = np.where(np.diff(sent, prepend=1) == 0, 1.0, 0.5)
            self._edges = np.concatenate(([0.0], np.cumsum(self._cycles)))
        assert self._edges is not None
        return self._cycles, self._edges

    @property
    def length_s(self) -> float:
        return self.before_s + len(self._made()[0]) * self.bit_s + self.after_s

    def end(self, rate_hz: float) -> int:
        return self.start + math.ceil(self.length_s * rate_hz)

    def audio(self, elapsed: np.ndarray) -> np.ndarray:
        """The keyed audio, between -1 and 1, at times counted in seconds
        from the first bit's start."""
        cycles, edges = self._made()
        index = np.clip(np.floor(elapsed / self.bit_s).astype(np.int64), 0, len(cycles) - 1)
        wave = np.sin(2 * math.pi * (edges[index] + cycles[index] * (elapsed / self.bit_s - index)))
        wave[(elapsed < 0) | (elapsed >= len(cycles) * self.bit_s)] = 0
        return -wave if self.inverted else wave

    def at(self, elapsed: np.ndarray) -> np.ndarray:
        """Its samples at times counted in seconds from its carrier's
        start."""
        amplitude = math.sqrt(10 ** (self.level_db / 10) * NOISE_DENSITY * NOISE_BANDWIDTH_HZ)
        wave = (amplitude * (1 + self.depth * self.audio(elapsed - self.before_s))
                * np.exp(1j * (self.phase + 2 * math.pi * self.offset_hz * elapsed)))
        wave[(elapsed < 0) | (elapsed >= self.length_s)] = 0
        return wave.astype(np.complex64)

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


def block(rng: np.random.Generator, length: int | None = None) -> Block:
    """A fictitious block, from an aircraft or to one, its text as long as
    ``length``, or drawn from none to the longest."""
    length = int(rng.integers(0, TEXT_MAX + 1)) if length is None else length
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    registration = ".QQ-" + "".join(rng.choice(list(letters), 3))
    down = rng.random() < 0.6
    text = (f"M{rng.integers(0, 100):02d}AXX{rng.integers(0, 10_000):04d}" if down else "")
    while len(text) < length:
        text += str(rng.choice(WORDS)) + ("\r\n" if rng.random() < 0.1 else " ")
    return Block(str(rng.choice(list("2EFGX"))), registration,
                 NAK if rng.random() < 0.7 else str(rng.choice(list(letters if down else "0123456789"))),
                 str(rng.choice(LABELS)), str(rng.choice(list("0123456789" if down else letters))),
                 text[:length], bool(rng.random() < 0.2))


def _sent(rng: np.random.Generator, sent: Block, start: int, level_db: float) -> Transmission:
    return Transmission(sent, start, level_db, float(rng.uniform(-OFFSET_HZ, OFFSET_HZ)),
                        float(rng.uniform(-CLOCK_PPM, CLOCK_PPM)), float(rng.uniform(*DEPTHS)),
                        float(rng.uniform(0, 2 * math.pi)), float(rng.uniform(0.005, 0.1)),
                        float(rng.uniform(0.0, 0.02)), bool(rng.random() < 0.5))


def alone(rate_hz: float, count: int, seed: int, levels: Sequence[float] = LEVELS_DB) -> Scene:
    """``count`` blocks at each level, in a random order one after another,
    0.05 to 0.5 s apart."""
    rng = np.random.default_rng(seed)
    transmissions = []
    time_s = 0.5
    for level in rng.permutation(np.repeat(levels, count)).tolist():
        sent = _sent(rng, block(rng), round(time_s * rate_hz), level)
        transmissions.append(sent)
        time_s = sent.end(rate_hz) / rate_hz + float(rng.uniform(0.05, 0.5))
    return Scene(rate_hz, transmissions, seed, round((time_s + 0.5) * rate_hz))


def busy(rate_hz: float, seconds: float, seed: int, level_db: float = 12.0,
         centres_hz: Sequence[float] = (0.0,)) -> Scene:
    """Channels centred on ``centres_hz`` that hardly rest for ``seconds``:
    long blocks one after another, 0.05 s apart."""
    rng = np.random.default_rng(seed)
    transmissions = []
    for centre_hz in centres_hz:
        time_s = 0.0
        while time_s < seconds:
            sent = _sent(rng, block(rng, TEXT_MAX), round(time_s * rate_hz), level_db)
            sent.offset_hz += centre_hz
            transmissions.append(sent)
            time_s += sent.length_s + 0.05
    return Scene(rate_hz, transmissions, seed, round(seconds * rate_hz))


def quiet(rate_hz: float, seconds: float, seed: int) -> Scene:
    """Noise alone."""
    return Scene(rate_hz, [], seed, round(seconds * rate_hz))


ACARS_HZ = 131_725_000          # Traffic's middle channel
TRAFFIC_S = 6.0                 # its messages come back this often


def position_report(registration: str, groups: Sequence[str], ground: str = "ZZZZCAA", kind: str = "ADS") -> str:
    """The text of an ADS-C message, as ``acars_adsc`` reads it, or of
    another ``kind`` in the same envelope: a ground address that no centre
    has, then the ``groups``, each written as bits, and their CRC, bit after
    bit."""
    named = kind + registration.rjust(7, ".")
    bits = "".join(groups)
    register = 0xFFFF
    for bit in "".join(f"{ord(each):08b}" for each in named) + bits:
        register ^= int(bit) << 15
        register = (register << 1 ^ 0x1021) & 0xFFFF if register & 0x8000 else register << 1
    data = f"{int(bits, 2):0{len(bits) // 4}X}" if bits else ""
    return f"/{ground}.{named}{data}{register ^ 0xFFFF:04X}"


def _signed(value: float, step: float, bits: int) -> str:
    return f"{round(value / step) % (1 << bits):0{bits}b}"


def _place(latitude: float, longitude: float, altitude_ft: int) -> str:
    step = 180 / (1 << 20)
    return _signed(latitude, step, 21) + _signed(longitude, step, 21) + _signed(altitude_ft, 4, 16)


def position_group(latitude: float, longitude: float, altitude_ft: int, past_hour_s: float, number: int = 7,
                   accuracy: int = 6) -> str:
    """Where the aircraft is, and when."""
    return (f"{number:08b}" + _place(latitude, longitude, altitude_ft) + f"{round(past_hour_s * 8):015b}"
            + f"001{accuracy:03b}1")


def route_group(first: tuple[float, float, int], next_in_s: int, second: tuple[float, float, int]) -> str:
    """The next two waypoints, and how long until the first."""
    return f"{13:08b}" + _place(*first) + f"{next_in_s:014b}" + _place(*second) + "000000"


def vector_group(track_deg: float, speed_kt: float, climb_ft_min: int = 0, unknown: bool = False) -> str:
    """The track and speed over the ground, the track perhaps unknown."""
    return (f"{14:08b}" + str(int(unknown)) + _signed(track_deg, 180 / 2048, 12) + f"{round(speed_kt * 2):013b}"
            + _signed(climb_ft_min, 16, 12) + "00")


def cpdlc(registration: str, phrases: Sequence[tuple[int, str]], number: int = 0, answers: int | None = None,
          time: tuple[int, int, int] | None = None, kind: str = "AT1", ground: str = "ZZZZCAA") -> str:
    """The text of a controller's or a pilot's message, as ``acars_cpdlc``
    reads it: its ``phrases``, five at most, each its number and its values
    as bits, none for an envelope alone."""
    if not phrases:
        return position_report(registration, [], ground, kind)
    bits = f"{len(phrases) > 1:b}{answers is not None:b}{time is not None:b}{number:06b}"
    if answers is not None:
        bits += f"{answers:06b}"
    if time is not None:
        bits += "{:05b}{:06b}{:06b}".format(*time)
    first, *others = [f"{each:08b}{values}" for each, values in phrases]
    bits += first + (f"{len(others) - 1:02b}" if others else "") + "".join(others)
    return position_report(registration, [bits + "0" * (-len(bits) % 8)], ground, kind)


def words(text: str, low: int, high: int) -> str:
    """Characters of 7 bits, after how many they are, ``low`` to ``high``."""
    size = f"{len(text) - low:0{(high - low).bit_length()}b}" if high > low else ""
    return size + "".join(f"{ord(each):07b}" for each in text)


def level(flight_level: int) -> str:
    return f"110{flight_level - 30:010b}"


def clock(hour: int, minute: int) -> str:
    return f"{hour:05b}{minute:06b}"


def fix(name: str) -> str:
    """A position by its name."""
    return "000" + words(name, 1, 5)


# QQ-ABC's, far out at sea, with its way.
POSITION = position_report("QQ-ABC", [
    position_group(45.62, -34.35, 37_000, 1327.5), vector_group(287, 468),
    route_group((46.5, -40.0, 37_000), 1740, (47.0, -50.0, 38_000))])
# Each block's channel, in hertz from ACARS_HZ, its start and itself: a link test, a message in two blocks, on two
# channels, one sent again, one from the ground, its answer, a ground station's own broadcast, a take-off, and a pilot's
# call for help.
SENT = (
    (0, 0.2, Block(registration=".QQ-TST", label="Q0", block_id="1", text="S01AXX0123")),
    (100_000, 0.4, Block(registration=".QQ-ABC", label="H1", block_id="4", more=True,
                         text="D07AXX0456#DFBTEST REPORT PART ONE\r\n")),
    (-200_000, 0.6, Block(registration=".QQ-ABC", acknowledgement="7", label="C1", block_id="K",
                          text="TEST WIND 270/45\r\nGATE 12")),
    (-200_000, 1.4, Block(registration=".QQ-ABC", label="B6", block_id="6", text="L01AXX0456" + POSITION)),
    (0, 1.6, Block(registration=".QQ-TST", label="5U", block_id="2", text="M02AXX0123TEST WEATHER REQUEST")),
    (100_000, 2.2, Block(registration=".QQ-ABC", label="H1", block_id="5", text="D07BXX0456TEST REPORT PART TWO")),
    (0, 3.0, Block(registration=".QQ-TST", label="5U", block_id="2", text="M02AXX0123TEST WEATHER REQUEST")),
    (-200_000, 3.4, Block(registration="\0" * 7, label="SQ", block_id="\0", text="TEST STATION")),
    (0, 4.2, Block(registration=".QQ-TST", acknowledgement="2", label="_\x7f", block_id="X")),
    (-200_000, 4.8, Block(registration=".QQ-TST", label="QQ", block_id="3", text="M03AXX0123ZZAAZZBB12140268")),
    (100_000, 5.0, Block(registration=".QQ-XYZ", label="BA", block_id="9", text="L09AXX0789" + cpdlc(
        "QQ-XYZ", [(55, ""), (61, level(100))], 9))),
)


def _exchange(turn: int) -> tuple[tuple[int, float, Block], ...]:
    """What a controller asks QQ-XYZ and its pilots' answer, as ``SENT``
    gives its blocks, others at each turn of two: whoever begins to listen
    between the two still hears the next ones whole."""
    asked = cpdlc("QQ-XYZ", [(20, level(350 + 20 * turn)), (129, level(350 + 20 * turn))], 12 + turn)
    answered = cpdlc("QQ-XYZ", [(0, "")], 3 + turn, answers=12 + turn)
    return ((100_000, 3.0, Block(registration=".QQ-XYZ", label="AA", block_id="PQ"[turn], text=asked)),
            (100_000, 4.0, Block(registration=".QQ-XYZ", label="BA", block_id=str(3 + turn),
                                 text=f"L{3 + turn:02}AXX0789{answered}")))


# The texts of what its controllers and pilots say, without what comes before them in a message from an aircraft.
SAID = tuple(each.text[each.text.index("/"):] for each in (SENT[-1][2], *(block for turn in range(2)
                                                                         for _, _, block in _exchange(turn))))


class Traffic:
    """``SENT``'s blocks, every ``TRAFFIC_S``, and ``_exchange``'s, one turn
    then the other, their carriers at ``level_db`` in 25 kHz, as the fake rtl_tcp's ``sky`` takes them (tests/fakes.py):
    their ``samples`` alone for a span of time, at a rate and an offset, over
    a noise whose RMS the caller gives."""

    def __init__(self, level_db: float = 20.0) -> None:
        self.sent = [(turn * TRAFFIC_S + start_s, Transmission(each, 0, level_db, float(offset_hz) + 300.0, 20.0))
                     for turn in range(2) for offset_hz, start_s, each in SENT + _exchange(turn)]
        assert all(start_s % TRAFFIC_S + each.length_s < TRAFFIC_S for start_s, each in self.sent)

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        out = np.zeros(count, np.complex64)
        times = start_s % (2 * TRAFFIC_S) + np.arange(count) / rate_hz
        for begins_s, each in self.sent:
            for again in range(math.floor(times[-1] / (2 * TRAFFIC_S)) + 1):
                elapsed = times - again * 2 * TRAFFIC_S - begins_s
                if elapsed[-1] >= 0 and elapsed[0] < each.length_s:
                    out += each.at(elapsed)
        out *= noise_rms / math.sqrt(NOISE_DENSITY * rate_hz)
        if offset_hz:
            turns = (offset_hz * start_s) % 1.0 + offset_hz / rate_hz * np.arange(count)
            out *= np.exp(2j * np.pi * (turns % 1.0)).astype(np.complex64)
        return out
