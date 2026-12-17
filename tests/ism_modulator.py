"""The ISM sensors' frames made from known content, as their transmitters
send them, for the tests and tools/measure_plugins.py (docs/design/
plugins.md, ISM's tests): fictitious sensors, their identifiers and
values drawn at random, never a recording nor rtl_433's samples, tables
or expected outputs.

Written apart from the plugin's code (radiolack/plugins/pulses.py and
the protocols' modules), from each protocol's source, by other means
where there are two: the CRCs bit after bit from their polynomials,
where the decoder reads byte tables; the sums nibble after nibble;
Wireless M-Bus's 3-of-6 coding from its table as the standard gives it.

- ``ev1527``: a remote's code, from the EV1527 encoder's datasheet:
  a preamble of one unit on and 31 off, the 24 bits, a 1 three units on
  and one off, a 0 one on and three off, repeated while held.
- ``pt2262`` and ``keeloq`` (``REMOTE_WRITERS``, pull request 5): a
  remote's code words from Princeton Technology's PT2262 datasheet
  (V3.8), its 12 tri-state bits each two pulse cycles of 16 alpha, then
  the sync bit, four words to a frame; and from Microchip's HCS301
  datasheet (DS21143B), its preamble of 12 pulses, its header and 66
  bits least significant first, a 1 one TE on and two off, a 0 two on
  and one off, the hopping code drawn at random as a stand-in for the
  encryption, which nothing here computes.
- ``nexus``: a Nexus probe's 36 bits, as rtl_433's description of the
  protocol gives them, sent 12 times by pulse position.
- ``oregon_v3``: an Oregon Scientific THGR810's message, from Oregon
  Scientific's RF protocol description: Manchester at 1024 Hz, its
  pulses 138 us short, the preamble, sync, nibbles and their sum, the
  channel's nibble its number, as rtl_433's oregon_scientific.c gives
  it.
- ``renault``: a Renault tyre sensor's frame, as rtl_433's description
  gives it: FSK, chips of 52 us, the preamble 55 55 55 56 and 72 bits in
  Manchester with their CRC-8.
- ``wmbus_t1``: a meter's Wireless M-Bus frame in T1 mode, from TI's
  AN067 and OMS's specification: format A, its blocks' CRC-16, 3-of-6
  chips at 100 kchips a second, FSK of 40 to 80 kHz; and pull request
  7a's, ``wmbus_c1``, in C1 mode, from TI's SWRA522E, its bits without
  coding at 100 kbit/s, FSK of 33.75 to 56.25 kHz, and ``wmbus_s1``, in
  S1 mode, Manchester at 32.768 kchips a second (``METER_WRITERS``);
  their transport layer's header short and in the clear, long for a
  radio adapter, or encrypted by security mode 5, from OMS's volume 2
  (``wmbus_frame``), the device types its table's; and pull request
  7b's, C1's format B (``format_b``) and, in a frame in the clear, data
  records by the meter's type, its date, totals, history, power,
  temperatures or units, coded as rtl_433's m_bus.c describes them in
  its comments (``meter_records``), apart from the port.
- ``rubicson``, ``infactory``, ``tx141th``, ``wh2``, ``f007th`` and
  ``acurite_tower`` (``WEATHER_WRITERS``): the weather sensors that pull
  request 3b ported, each as its rtl_433 file's description gives it,
  their CRC-4, CRC-8, LFSR digests, parities and sums computed bit after
  bit, apart from the ports and from rtl_433's code.
- ``wh1080``, ``wh1080_fsk``, ``lacrosse_it``, ``bresser_5in1`` and
  ``bresser_6in1`` (``FSK_WEATHER_WRITERS``): those of pull request 3c,
  likewise, the FSK ones as NRZ chips, the higher tone a 1, at a
  deviation drawn from 20 to 50 kHz, as their files give none.
- ``citroen``, ``ford``, ``toyota``, ``pmv107j``, ``hyundai_vdo``,
  ``kia``, ``nissan``, ``bmw``, ``jeep`` and ``honda`` (``TYRE_WRITERS``)
  and Schrader's ``eg53ma4`` and ``smd3ma4`` (``TYRE_RUN_WRITERS``): the
  tyres that pull request 6 ported, each as its rtl_433 file's
  description gives it, in Manchester or differential Manchester chips,
  their CRCs bit after bit and Nissan's and the SMD3MA4's checks as sums
  of their bits' groups of two, apart from the ports' arithmetic; FSK at
  a deviation drawn likewise, Schrader's by on-off keying.

``Transmission`` is one sensor's transmission: on-off keying as runs of
levels, or FSK as chips, at a carrier offset and a C/N measured in the
channel's width; ``Scene`` lays transmissions over white noise as complex
samples at a rate, block after block; ``alone``, ``pairs`` and ``busy``
draw the measure's scenes: each coding's transmissions one after
another, two sensors at once at different frequencies, and a busy
channel of transmissions arriving at random. ``Probes`` are the fake
rtl_tcp program's fictitious weather probes, sent round and round.

It imports only NumPy, so that the measure can load it from its file
without the tests' package.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

NOISE_DENSITY = 1e-9            # the noise's power per hertz, in full scale's units
SENSORS_WIDTH_HZ = 250_000.0    # the sensors' channel, where their C/N is measured
METERS_WIDTH_HZ = 1_000_000.0   # Wireless M-Bus's
OFFSET_HZ = 100_000.0           # the transmitters' carriers, or tones, within this of the channel's centre
LEVELS_DB = (6.0, 8.0, 10.0, 12.0, 15.0, 20.0)
GAP_S = (0.05, 0.15)            # the quiet between two transmissions that follow each other
OOK_HALF_WIDTH_HZ = 6_000.0     # what an OOK transmitter occupies on either side of its carrier

# Codings, as the measure names them.
OOK_PWM = "OOK, PWM (EV1527)"
OOK_PPM = "OOK, PPM (Nexus)"
OOK_MANCHESTER = "OOK, Manchester (Oregon Scientific v3)"
FSK_MANCHESTER = "FSK, Manchester (Renault TPMS)"
FSK_T1 = "FSK, 3-of-6 (Wireless M-Bus T1)"
SENSOR_CODINGS = (OOK_PWM, OOK_PPM, OOK_MANCHESTER, FSK_MANCHESTER)
METER_CODINGS = (FSK_T1,)
# The meters of pull request 7a, beside T1.
FSK_C1 = "FSK, NRZ (Wireless M-Bus C1)"
FSK_S1 = "FSK, Manchester (Wireless M-Bus S1)"
MBUS_CODINGS = (FSK_T1, FSK_C1, FSK_S1)
# The weather protocols that pull request 3b ported, beside the measure's codings.
RUBICSON = "OOK, PPM (Rubicson)"
INFACTORY = "OOK, PPM (inFactory)"
TX141TH = "OOK, PWM (LaCrosse TX141TH-Bv2)"
WH2 = "OOK, PWM (Fine Offset WH2)"
F007TH = "OOK, Manchester (Ambient Weather F007TH)"
ACURITE_TOWER = "OOK, PWM (Acurite 592TXR)"
WEATHER_CODINGS = (RUBICSON, INFACTORY, TX141TH, WH2, F007TH, ACURITE_TOWER)
# Those of pull request 3c: Fine Offset's WH1080 by on-off keying, and the 868 MHz sensors sent by FSK.
WH1080 = "OOK, PWM (Fine Offset WH1080)"
WH1080_FSK = "FSK, NRZ (Fine Offset WH1080)"
TX29 = "FSK, NRZ (LaCrosse TX29-IT)"
TX35 = "FSK, NRZ (LaCrosse TX35DTH-IT)"
BRESSER_5IN1 = "FSK, NRZ (Bresser 5-in-1)"
BRESSER_6IN1 = "FSK, NRZ (Bresser 6-in-1)"
FSK_WEATHER_CODINGS = (WH1080_FSK, TX29, TX35, BRESSER_5IN1, BRESSER_6IN1)
# The remotes of pull request 5, beside EV1527's.
PT2262 = "OOK, PWM (PT2262)"
KEELOQ = "OOK, PWM (KeeLoq HCS301)"
REMOTE_CODINGS = (PT2262, KEELOQ)
# The tyres of pull request 6, beside Renault's.
CITROEN = "FSK, Manchester (Citroen TPMS)"
FORD = "FSK, Manchester (Ford TPMS)"
TOYOTA = "FSK, differential Manchester (Toyota TPMS)"
PMV107J = "FSK, differential Manchester (PMV-107J TPMS)"
HYUNDAI_VDO = "FSK, Manchester (Hyundai-VDO TPMS)"
KIA = "FSK, Manchester (Kia TPMS)"
SCHRADER_EG53MA4 = "OOK, Manchester (Schrader EG53MA4 TPMS)"
SCHRADER_SMD3MA4 = "OOK, Manchester in chips (Schrader SMD3MA4 TPMS)"
NISSAN = "FSK, Manchester (Nissan TPMS)"
BMW = "FSK, Manchester (BMW TPMS)"
AUDI = "FSK, Manchester (Audi's pressure alert)"
JEEP = "FSK, Manchester (Jeep TPMS)"
HONDA = "FSK, Manchester (Honda-TRW TPMS)"
TYRE_CODINGS = (CITROEN, FORD, TOYOTA, PMV107J, HYUNDAI_VDO, KIA, SCHRADER_EG53MA4, SCHRADER_SMD3MA4, NISSAN, BMW,
                AUDI, JEEP, HONDA)

# Wireless M-Bus's 3-of-6 codes, nibbles 0 to F, as EN 13757-4's table gives them.
THREE_OF_SIX = ("010110", "001101", "001110", "001011", "011100", "011001", "011010", "010011",
                "101100", "100101", "100110", "100011", "110100", "110001", "110010", "101001")


def crc8_bits(data: bytes, polynomial: int, initial: int) -> int:
    """CRC-8 bit after bit, most significant first."""
    register = initial
    for byte in data:
        for shift in range(7, -1, -1):
            top = (register >> 7) ^ ((byte >> shift) & 1)
            register = (register << 1) & 0xFF
            if top:
                register ^= polynomial
    return register


def crc8_of_bits(bits: Sequence[int], polynomial: int, initial: int) -> int:
    """CRC-8 of a run of bits, one after the other, the first first."""
    register = initial
    for bit in bits:
        top = (register >> 7) ^ bit
        register = (register << 1) & 0xFF
        if top:
            register ^= polynomial
    return register


def crc16_bits(data: bytes, polynomial: int, initial: int = 0) -> int:
    """CRC-16 bit after bit, most significant first."""
    register = initial
    for byte in data:
        for shift in range(7, -1, -1):
            top = (register >> 15) ^ ((byte >> shift) & 1)
            register = (register << 1) & 0xFFFF
            if top:
                register ^= polynomial
    return register


def crc4_bits(bits: Sequence[int], polynomial: int) -> int:
    """CRC-4 bit after bit, most significant first, from 0; ``polynomial``
    without its x^4."""
    register = 0
    for bit in bits:
        top = (register >> 3) ^ bit
        register = (register << 1) & 0xF
        if top:
            register ^= polynomial
    return register


def digest8_bits(bits: Sequence[int], generator: int, key: int, reflected: bool = False) -> int:
    """An LFSR digest of 8 bits: the keys that the register takes, one per
    bit, XORed for each bit set; the key rolls right, or left when
    ``reflected``, the generator XORed in when a one drops out."""
    total = 0
    for bit in bits:
        if bit:
            total ^= key
        if reflected:
            dropped, key = key >> 7, (key << 1) & 0xFF
        else:
            dropped, key = key & 1, key >> 1
        if dropped:
            key ^= generator
    return total


def digest16_bits(bits: Sequence[int], generator: int, key: int) -> int:
    """An LFSR digest of 16 bits, as ``digest8_bits`` without reflection."""
    total = 0
    for bit in bits:
        if bit:
            total ^= key
        dropped, key = key & 1, key >> 1
        if dropped:
            key ^= generator
    return total


def bcd(value: int, digits: int) -> list[int]:
    """``value``'s decimal digits, the most significant first."""
    return [int(digit) for digit in f"{value:0{digits}d}"]


def even_parity(seven: int) -> int:
    """A byte of seven bits with its top bit making its ones even."""
    return seven | (bin(seven).count("1") % 2) << 7


def bits_of(data: bytes, count: int | None = None) -> list[int]:
    """The bits of ``data``, most significant first, ``count`` of them."""
    bits = [(byte >> shift) & 1 for byte in data for shift in range(7, -1, -1)]
    return bits if count is None else bits[:count]


def pack(bits: Sequence[int]) -> bytes:
    """Bits, most significant first, into bytes, the last padded with zeros."""
    padded = list(bits) + [0] * (-len(bits) % 8)
    return bytes(int("".join(map(str, padded[index:index + 8])), 2) for index in range(0, len(padded), 8))


@dataclass(frozen=True)
class Sent:
    """What a transmission carries, as the decoder should return it: the
    protocol's name, the frame's bytes, and the sensor's identifier and
    values as drawn, under the keys of the decoder's fields."""

    protocol: str
    data: bytes
    id: str = ""
    values: dict[str, Any] = field(default_factory=dict, compare=False)


@dataclass(frozen=True)
class Transmission:
    """A sensor's transmission, from ``start`` (in samples of its scene),
    at ``level_db`` of C/N in the scene's width, its carrier ``offset_hz``
    from the channel's centre. On-off keying: ``runs``, (level, seconds)
    pairs; FSK: ``chips``, of ``chip_s`` each, the higher tone for 1,
    ``deviation_hz`` either side of the carrier."""

    coding: str
    sent: Sent
    start: int
    level_db: float
    offset_hz: float
    runs: tuple[tuple[int, float], ...] = ()
    chips: tuple[int, ...] = ()
    chip_s: float = 0.0
    deviation_hz: float = 0.0
    phase: float = 0.0
    delay_s: float = 0.0        # the first run's start within the first sample

    @property
    def duration_s(self) -> float:
        if self.runs:
            return self.delay_s + sum(seconds for _, seconds in self.runs)
        return self.delay_s + len(self.chips) * self.chip_s

    def length(self, rate_hz: float) -> int:
        return math.ceil(self.duration_s * rate_hz)

    def end(self, rate_hz: float) -> int:
        return self.start + self.length(rate_hz)

    @property
    def half_width_hz(self) -> float:
        """What it occupies on either side of its carrier."""
        if self.runs:
            return OOK_HALF_WIDTH_HZ
        return self.deviation_hz + 1 / self.chip_s

    def samples(self, rate_hz: float, width_hz: float) -> np.ndarray:
        """Its complex samples."""
        count = self.length(rate_hz)
        times = np.arange(count) / rate_hz - self.delay_s
        amplitude = math.sqrt(10 ** (self.level_db / 10) * NOISE_DENSITY * width_hz)
        if self.runs:
            edges = np.cumsum([seconds for _, seconds in self.runs])
            levels = np.asarray([level for level, _ in self.runs] + [0], np.float64)
            on = levels[np.searchsorted(edges, times, side="right")]
            on[times < 0] = 0.0
            phase = 2 * math.pi * self.offset_hz * times + self.phase
            return (amplitude * on * np.exp(1j * phase)).astype(np.complex64)
        index = np.clip(np.floor(times / self.chip_s).astype(np.int64), 0, len(self.chips) - 1)
        tone = np.where(np.asarray(self.chips, np.int64)[index] == 1, 1.0, -1.0)
        frequency = self.offset_hz + self.deviation_hz * tone
        phase = 2 * math.pi * np.cumsum(frequency) / rate_hz + self.phase
        return (amplitude * np.exp(1j * phase)).astype(np.complex64)


# The protocols' frames ---------------------------------------------------------------


def ev1527(rng: np.random.Generator, repeats: int | None = None) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """A remote's press: a fictitious code and key, its unit drawn."""
    code = int(rng.integers(1, (1 << 20) - 1))
    key = int(rng.integers(1, 16))
    bits = [int(bit) for bit in f"{code:020b}"] + [int(bit) for bit in f"{key:04b}"]
    unit = rng.uniform(250e-6, 700e-6)
    runs: list[tuple[int, float]] = []
    for _ in range(repeats if repeats is not None else int(rng.integers(4, 9))):
        runs += [(1, unit), (0, 31 * unit)]
        for bit in bits:
            runs += [(1, 3 * unit), (0, unit)] if bit else [(1, unit), (0, 3 * unit)]
    return Sent("PT2262/EV1527", pack(bits), f"{code:05x}", {"button": key, "code": "fixed"}), tuple(runs)


def pt2262(rng: np.random.Generator) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """A PT2262 remote's press: 12 tri-state bits drawn, A0 first, its
    oscillator drawn, its frames of four code words, one or two of them."""
    states = "".join(str(rng.choice(["0", "1", "F"])) for _ in range(12))
    alpha = rng.uniform(60e-6, 170e-6)
    short, long = (1, 4 * alpha), (1, 12 * alpha)
    cycles = {"0": [short, short], "1": [long, long], "F": [short, long]}
    word: list[tuple[int, float]] = []
    for state in states:
        for level_on in cycles[state]:
            on = level_on[1]
            word += [(1, on), (0, 16 * alpha - on)]
    word += [(1, 4 * alpha), (0, 124 * alpha)]
    runs = word * (4 * int(rng.integers(1, 3)))
    # Its bits as EV1527's: a short cycle 0, a long one 1, the first 20 the code, the last 4 the data.
    bits = [bit for state in states for bit in {"0": (0, 0), "1": (1, 1), "F": (0, 1)}[state]]
    code = int("".join(map(str, bits[:20])), 2)
    button = int("".join(map(str, bits[20:])), 2)
    return Sent("PT2262/EV1527", pack(bits), f"{code:05x}",
                {"button": button, "tri_state": states, "code": "fixed"}), tuple(runs)


def keeloq(rng: np.random.Generator, hopping_code: int | None = None) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """A KeeLoq remote's press, as an HCS301 sends it: its serial number,
    buttons and battery drawn, its hopping code drawn at random, its TE
    drawn among the three baud rates', two to four code words, the
    repeat bit set after the first; ``hopping_code`` the 32 bits sent in
    place of the drawn ones, for a test that looks for them."""
    serial = int(rng.integers(1, (1 << 28) - 1))
    pressed = [int(bit) for bit in rng.integers(0, 2, 4)]
    if not any(pressed):
        pressed[0] = 1
    s0, s1, s2, s3 = pressed
    low = bool(rng.integers(0, 2))
    te = float(rng.choice([400e-6, 200e-6, 100e-6])) * rng.uniform(0.9, 1.1)
    hopping = [int(bit) for bit in rng.integers(0, 2, 32)] if hopping_code is None \
        else [(hopping_code >> index) & 1 for index in range(32)]
    runs: list[tuple[int, float]] = []
    for word in range(int(rng.integers(2, 5))):
        bits = hopping + [(serial >> index) & 1 for index in range(28)] + [s3, s0, s1, s2, int(low), int(word > 0)]
        runs += [(1, te), (0, te)] * 11 + [(1, te), (0, 10 * te)]
        for bit in bits:
            runs += [(1, te), (0, 2 * te)] if bit else [(1, 2 * te), (0, te)]
        runs += [(0, 39 * te)]
    button = s0 + 2 * s1 + 4 * s2 + 8 * s3
    fixed = [(serial >> index) & 1 for index in range(28)] + [s3, s0, s1, s2, int(low)]
    return Sent("KeeLoq", pack(fixed), f"{serial:07x}",
                {"button": button, "code": "rolling, encrypted", "battery_ok": not low}), tuple(runs)


REMOTE_WRITERS = {PT2262: pt2262, KEELOQ: keeloq}


def nexus(rng: np.random.Generator) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """A Nexus probe's 12 rows: a fictitious ID, its channel and readings."""
    identifier = int(rng.integers(1, 255))
    channel = int(rng.integers(0, 3))
    battery = int(rng.random() < 0.9)
    tenths = int(round(rng.uniform(-20.0, 40.0) * 10))
    humidity = int(rng.integers(20, 96))
    bits = ([int(bit) for bit in f"{identifier:08b}"] + [battery, 0] + [int(bit) for bit in f"{channel:02b}"]
            + [int(bit) for bit in f"{tenths & 0xFFF:012b}"] + [1, 1, 1, 1]
            + [int(bit) for bit in f"{humidity:08b}"])
    scale = rng.uniform(0.92, 1.08)
    pulse, short, long, sync = (seconds * scale for seconds in (500e-6, 1000e-6, 2000e-6, 4000e-6))
    runs: list[tuple[int, float]] = []
    for _ in range(12):
        runs += [(1, pulse), (0, sync)]
        for bit in bits:
            runs += [(1, pulse), (0, long if bit else short)]
    runs.append((1, pulse))
    return Sent("Nexus", pack(bits), str(identifier),
                {"channel": channel + 1, "battery_ok": battery, "temperature_C": tenths / 10,
                 "humidity": humidity}), tuple(runs)


def oregon_nibbles(rng: np.random.Generator, channel: int | None = None,
                   identifier: tuple[int, int, int, int] = (0xF, 0x8, 0x2, 0x4)) \
        -> tuple[list[int], str, dict[str, Any]]:
    """A THGR810's 17 nibbles, the checksum last, as sent, its rolling
    code and its values: its ID, F824 unless given, and its channel's
    nibble, drawn from 1 to 10 unless given, the number of the channel as
    rtl_433's oregon_scientific.c gives it."""
    channel = int(rng.integers(1, 11)) if channel is None else channel
    rolling = int(rng.integers(0, 256))
    flags = 0x4 if rng.random() < 0.1 else 0x0
    tenths = int(round(abs(rng.uniform(-20.0, 40.0)) * 10))
    negative = rng.random() < 0.3
    humidity = int(rng.integers(10, 100))
    values = [*identifier, channel, rolling & 0xF, rolling >> 4, flags,
              tenths % 10, tenths // 10 % 10, tenths // 100 % 10, 0x8 if negative and tenths else 0x0,
              humidity % 10, humidity // 10, 0x0]
    total = 0
    for value in values:
        total = (total + value) % 256
    temperature = -tenths / 10 if negative and tenths else tenths / 10
    return (values + [total % 16, total // 16], f"{rolling:02x}",
            {"channel": channel, "battery_ok": int(not flags), "temperature_C": temperature,
             "humidity": humidity})


def oregon_v3(rng: np.random.Generator) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """A THGR810's message, Manchester at 1024 Hz with its pulses 138 us
    short, two post-amble nibbles after it."""
    values, rolling, readings = oregon_nibbles(rng)
    sent = values + [int(rng.integers(0, 16)), int(rng.integers(0, 16))]
    bits = [1] * 24 + [0, 1, 0, 1]
    for value in sent:
        bits += [(value >> shift) & 1 for shift in range(4)]
    halves = [half for bit in bits for half in (bit, 1 - bit)]
    half_s = 1 / rng.uniform(1023.5, 1024.5) / 2
    runs: list[list[float]] = []
    for half in halves:
        if runs and runs[-1][0] == half:
            runs[-1][1] += half_s
        else:
            runs.append([half, half_s])
    trim = 138e-6
    for index, run in enumerate(runs):
        if run[0] == 1:
            run[1] -= trim
            if index + 1 < len(runs):
                runs[index + 1][1] += trim
    if runs[-1][0] == 0:
        runs.pop()
    return (Sent("Oregon Scientific v3 THGR810", bytes(values), rolling, readings),
            tuple((int(level), seconds) for level, seconds in runs))


def renault(rng: np.random.Generator) -> tuple[Sent, tuple[int, ...]]:
    """A Renault tyre sensor's frame, in chips."""
    identifier = int(rng.integers(1, 1 << 24))
    pressure = int(rng.integers(200, 400))          # 150 to 300 kPa, in steps of 0.75
    flags = int(rng.integers(0, 64))
    temperature = int(rng.integers(-10, 60))
    data = bytes([flags << 2 | pressure >> 8, pressure & 0xFF, temperature + 30,
                  identifier & 0xFF, identifier >> 8 & 0xFF, identifier >> 16, 0xFF, 0xFF])
    data += bytes([crc8_bits(data, 0x07, 0x00)])
    chips = bits_of(bytes([0x55, 0x55, 0x55, 0x56]))
    for bit in bits_of(data):
        chips += [1, 0] if bit else [0, 1]
    return Sent("Renault TPMS", data, f"{identifier:06x}",
                {"pressure_kPa": pressure * 0.75, "temperature_C": temperature, "state": f"flags {flags:02x}"}), \
        tuple(chips)


def manchester_chips(bits: Sequence[int], one: tuple[int, int]) -> list[int]:
    """Manchester's chips: ``one`` for each 1, its opposite for each 0."""
    zero = (one[1], one[0])
    return [chip for bit in bits for chip in (one if bit else zero)]


def differential_chips(bits: Sequence[int], previous: int) -> list[int]:
    """Differential Manchester's chips after a chip at ``previous``: each
    bit a change at its start, a 1 none in its middle, a 0 one."""
    chips = []
    for bit in bits:
        previous = 1 - previous
        chips.append(previous)
        if not bit:
            previous = 1 - previous
        chips.append(previous)
    return chips


VDO_PREAMBLE = bits_of(bytes([0x55, 0x55, 0x55, 0x56]))


def citroen(rng: np.random.Generator) -> tuple[Sent, tuple[int, ...]]:
    """A Citroen tyre sensor's frame, in chips: 55 55 55 56, then 80 bits
    in Manchester, a 1 sent as the higher tone then the lower, the XOR of
    bytes 1 to 9 nothing, and the trailer 01111110."""
    identifier = int(rng.integers(1, 1 << 32))
    state, flags, repeat = int(rng.integers(0, 256)), int(rng.choice([0, 1, 6, 8, 0xB, 0xC])), int(rng.integers(0, 4))
    pressure, temperature = int(rng.integers(110, 220)), int(rng.integers(40, 110))     # 150 to 300 kPa, -10 to 60 C
    data = bytes([state, *identifier.to_bytes(4, "big"), flags << 4 | repeat, pressure, temperature,
                  int(rng.integers(0, 256))])
    check = 0
    for byte in data[1:]:
        check ^= byte
    data += bytes([check])
    chips = VDO_PREAMBLE + manchester_chips(bits_of(data), (1, 0)) + [0, 1, 1, 1, 1, 1, 1, 0]
    return Sent("Citroen TPMS", data, f"{identifier:08x}",
                {"pressure_kPa": pressure * 1.364, "temperature_C": temperature - 50,
                 "state": f"state {state:02x}, flags {flags:x}, repeat {repeat}"}), tuple(chips)


def ford(rng: np.random.Generator) -> tuple[Sent, tuple[int, ...]]:
    """A Ford tyre sensor's frame, in chips: 55 55 55 56, then 64 bits in
    Manchester as Citroen's: the pressure in quarters of a psi, its ninth
    bit among the flags, the temperature plus 56 or a code with its top
    bit set, the flags of a mode, and the bytes' sum."""
    identifier = int(rng.integers(1, 1 << 32))
    quarters = int(rng.integers(80, 400))       # 20 to 100 psi, some above 64 for the ninth bit
    mode, name = [(0x44, "moving"), (0x04, "at rest"), (0x08, "learn")][int(rng.integers(0, 3))]
    flags = mode | (quarters >> 8) << 5 | int(rng.integers(0, 4))
    values: dict[str, Any] = {"pressure_PSI": quarters / 4, "state": name}
    if rng.random() < 0.8:
        temperature = int(rng.integers(-20, 70))
        values["temperature_C"] = temperature
        coded = temperature + 56
    else:
        coded = 0x80 | int(rng.integers(0, 128))       # not a temperature
    data = bytes([*identifier.to_bytes(4, "big"), quarters & 0xFF, coded, flags])
    data += bytes([sum(data) & 0xFF])
    chips = VDO_PREAMBLE + manchester_chips(bits_of(data), (1, 0))
    return Sent("Ford TPMS", data, f"{identifier:08x}", values), tuple(chips)


def toyota(rng: np.random.Generator) -> tuple[Sent, tuple[int, ...]]:
    """A Toyota tyre sensor's frame, in chips: the sync 01010101001111,
    72 bits in differential Manchester, its CRC-8 (0x07 from 0x80), and a
    trailer of three chips."""
    identifier = int(rng.integers(1, 1 << 32))
    pressure = int(rng.integers(100, 200))      # in quarters of a psi from -7: 18 to 43 psi
    temperature = int(rng.integers(30, 110))
    first, rest = int(rng.integers(0, 2)), int(rng.integers(0, 128))
    bits = (bits_of(identifier.to_bytes(4, "big")) + [first] + bits_of(bytes([pressure, temperature]))
            + bits_of(bytes([rest]))[1:] + bits_of(bytes([pressure ^ 0xFF])))
    data = pack(bits)
    data += bytes([crc8_bits(data, 0x07, 0x80)])
    sync = [0, 1, 0, 1, 0, 1, 0, 1, 0, 0, 1, 1, 1, 1]
    frame = differential_chips(bits_of(data), sync[-1])
    trailer = [1 - frame[-1], frame[-1], 1 - frame[-1]]
    return Sent("Toyota TPMS", data, f"{identifier:08x}",
                {"pressure_PSI": pressure / 4 - 7, "temperature_C": temperature - 40,
                 "state": f"status {first << 7 | rest:02x}"}), tuple(sync + frame + trailer)


def pmv107j(rng: np.random.Generator) -> tuple[Sent, tuple[int, ...]]:
    """A PMV-107J tyre sensor's frame, in chips of 100 us: the preamble
    1111110, 66 bits in differential Manchester, the CRC-8 (0x13) of the
    58 before it, and a 67th bit."""
    identifier = int(rng.integers(1, 1 << 28))
    battery_low, counter = int(rng.random() < 0.1), int(rng.integers(1, 4))
    rapid, failed = int(rng.random() < 0.2), int(rng.random() < 0.1)
    pressure, temperature = int(rng.integers(100, 180)), int(rng.integers(30, 110))
    flags = [battery_low, counter >> 1, counter & 1, 0, rapid, failed]
    bits = ([(identifier >> shift) & 1 for shift in range(27, -1, -1)] + flags
            + bits_of(bytes([pressure, pressure ^ 0xFF, temperature])))
    bits += bits_of(bytes([crc8_of_bits(bits, 0x13, 0)]))
    preamble = [1, 1, 1, 1, 1, 1, 0]
    chips = preamble + differential_chips(bits + [0], preamble[-1])
    state = ("self-test failed" if failed else "OK") + (", rapid change" if rapid else "")
    return Sent("PMV-107J TPMS", pack([0] * 6 + bits), f"{identifier:08x}",
                {"pressure_kPa": (pressure - 40) * 2.48, "temperature_C": temperature - 40,
                 "battery_ok": 1 - battery_low, "state": state}), tuple(chips)


def hyundai_vdo(rng: np.random.Generator) -> tuple[Sent, tuple[int, ...]]:
    """A Hyundai tyre sensor of VDO's frame, in chips: 55 55 55 56, then
    80 bits in Manchester as Citroen's, its CRC-8 (0x07 from 0xAA) over
    the nine bytes before it."""
    identifier = int(rng.integers(1, 1 << 32))
    state, repeat = int(rng.integers(0x20, 0x24)), int(rng.integers(0, 11))
    pressure, temperature = int(rng.integers(110, 220)), int(rng.integers(40, 110))
    data = bytes([state, *identifier.to_bytes(4, "big"), repeat, pressure, temperature, int(rng.integers(0, 256))])
    data += bytes([crc8_bits(data, 0x07, 0xAA)])
    chips = VDO_PREAMBLE + manchester_chips(bits_of(data), (1, 0))
    return Sent("Hyundai-VDO TPMS", data, f"{identifier:08x}",
                {"pressure_kPa": pressure * 1.375, "temperature_C": temperature - 50,
                 "state": f"state {state:02x}, flags 0, repeat {repeat}"}), tuple(chips)


def kia(rng: np.random.Generator) -> tuple[Sent, tuple[int, ...]]:
    """A Kia tyre sensor's frame, in chips of 50 us: ED 71, then 69 bits
    in Manchester, each bit its second chip, the CRC-8 (0x07 from 0x76) of
    the eight bytes before it cut to its first five bits."""
    identifier = int(rng.integers(1, 1 << 32))
    pressure, temperature = int(rng.integers(100, 230)), int(rng.integers(40, 110))     # in fifths of a psi
    bits = ([1, 1, 1, 1] + bits_of(bytes([pressure, temperature])) + bits_of(identifier.to_bytes(4, "big"))
            + [int(bit) for bit in f"{int(rng.integers(0, 1 << 12)):012b}"])
    crc = crc8_bits(pack(bits), 0x07, 0x76)
    bits += bits_of(bytes([crc]), 5)
    chips = bits_of(bytes([0xED, 0x71])) + manchester_chips(bits, (0, 1))
    return Sent("Kia TPMS", pack(bits), f"{identifier:08x}",
                {"pressure_PSI": pressure / 5, "temperature_C": temperature - 50}), tuple(chips)


def two_bit_sum(bits: Sequence[int]) -> int:
    """The sum of the bits' groups of two, each a number from 0 to 3, the
    last padded with a 0, modulo 4."""
    padded = list(bits) + [0] * (len(bits) % 2)
    return sum(2 * padded[index] + padded[index + 1] for index in range(0, len(padded), 2)) % 4


def jeep(rng: np.random.Generator) -> tuple[Sent, tuple[int, ...]]:
    """A Jeep tyre sensor's frame: Citroen's, the same chips, its pressure
    read in steps of 2.728 kPa."""
    sent, chips = citroen(rng)
    return Sent("Jeep TPMS", sent.data, sent.id, {**sent.values, "pressure_kPa": sent.data[6] * 2.728}), chips


def nissan(rng: np.random.Generator) -> tuple[Sent, tuple[int, ...]]:
    """A Nissan tyre sensor's frame, in chips of 120 us: f5 55 55 55 e,
    then 37 bits in Manchester, inverted, each bit its second chip: the
    mode, the ID, the pressure in quarters of a psi plus 3, and two bits
    that make the groups of two of a 0 and the 37 bits sum to 3 modulo
    4."""
    identifier, mode = int(rng.integers(1, 1 << 24)), int(rng.integers(0, 8))
    pressure = int(rng.integers(100, 190))      # 22 to 44 psi
    bits = ([(mode >> shift) & 1 for shift in (2, 1, 0)] + [(identifier >> shift) & 1 for shift in range(23, -1, -1)]
            + bits_of(bytes([pressure])))
    last = (3 - two_bit_sum([0] + bits)) % 4
    bits += [last >> 1, last & 1]
    chips = bits_of(bytes([0xF5, 0x55, 0x55, 0x55])) + [1, 1, 1, 0] + manchester_chips(bits, (1, 0))
    return Sent("Nissan TPMS", pack(bits), f"{identifier:06x}",
                {"pressure_PSI": pressure / 4 - 3, "state": f"mode {mode}, unknown {last}"}), tuple(chips)


def bmw(rng: np.random.Generator, alert: bool = False) -> tuple[Sent, tuple[int, ...]]:
    """A BMW tyre sensor's frame, in chips of 25 us: aa 59, then 88 bits
    in Manchester, inverted, each bit its second chip: the brand, the ID,
    the pressure in steps of 2.45 kPa, the temperature plus 52, three
    bytes of flags and the CRC-8 (0x2F from 0xAA) of the ten before it;
    or, ``alert``, Audi's pressure alert, 64 bits, without the flags."""
    identifier = int(rng.integers(1, 1 << 32))
    pressure, temperature = int(rng.integers(80, 130)), int(rng.integers(40, 110))     # 196 to 316 kPa
    if alert:
        brand = int(rng.choice([0x00, 0x88]))
        data = bytes([brand, *identifier.to_bytes(4, "big"), pressure, temperature])
        state = f"brand {brand:02x}, pressure alert"
    else:
        brand = int(rng.choice([0x03, 0x23, 0x80]))
        flags = [int(each) for each in rng.integers(0, 256, 3)]
        data = bytes([brand, *identifier.to_bytes(4, "big"), pressure, temperature, *flags])
        state = f"brand {brand:02x}, flags {flags[0]:02x} {flags[1]:02x} {flags[2]:02x}"
    data += bytes([crc8_bits(data, 0x2F, 0xAA)])
    chips = bits_of(bytes([0xAA, 0x59])) + manchester_chips(bits_of(data), (1, 0))
    return Sent("BMW TPMS", data, f"{identifier:08x}",
                {"pressure_kPa": pressure * 2.45, "temperature_C": temperature - 52, "state": state}), tuple(chips)


def honda(rng: np.random.Generator) -> tuple[Sent, tuple[int, ...]]:
    """A Honda tyre sensor of TRW's frame, in chips of 50 us: the marker da
    e3 54, 23 chips, then 64 bits in Manchester, each bit its second chip:
    the pressure in fifths of a psi, the temperature plus 50, the ID, the
    flags and the CRC-8 (0x07 from 0) of the seven before it."""
    identifier = int(rng.integers(1, 1 << 32))
    pressure, temperature = int(rng.integers(120, 200)), int(rng.integers(40, 110))    # 24 to 40 psi
    flags = int(rng.choice([0xE1, 0xE0, 0x61]))
    data = bytes([pressure, temperature, *identifier.to_bytes(4, "big"), flags])
    data += bytes([crc8_bits(data, 0x07, 0x00)])
    chips = bits_of(bytes([0xDA, 0xE3, 0x54]), 23) + manchester_chips(bits_of(data), (0, 1))
    return Sent("Honda-TRW TPMS", data, f"{identifier:08x}",
                {"pressure_PSI": pressure / 5, "temperature_C": temperature - 50, "state": f"flags {flags:02x}"}), \
        tuple(chips)


def _chip_runs(chips: Sequence[int], chip_s: float) -> tuple[tuple[int, float], ...]:
    """On-off keying's runs of chips of ``chip_s``, the carrier off
    before the first and after the last left out."""
    runs: list[tuple[int, float]] = []
    for chip in chips:
        if runs and runs[-1][0] == chip:
            runs[-1] = (chip, runs[-1][1] + chip_s)
        else:
            runs.append((chip, chip_s))
    while runs and runs[0][0] == 0:
        runs.pop(0)
    while runs and runs[-1][0] == 0:
        runs.pop()
    return tuple(runs)


def eg53ma4(rng: np.random.Generator) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """A Schrader EG53MA4's frame, by on-off keying in Manchester, halves
    of 123 us, a bit the level of its first half: 40 bits of sync, which
    the file leaves unknown, written as 39 zeros and a 1, the first bit
    a 0 as the decoder takes it; the flags, 32 bits, the ID, 24 bits, the
    pressure in steps of 2.5 kPa, the temperature in degrees Fahrenheit,
    and the sum of the nine bytes before it."""
    identifier = int(rng.integers(1, 1 << 24))
    pressure, temperature = int(rng.integers(80, 120)), int(rng.integers(20, 130))  # 200 to 300 kPa, -7 to 54 C
    flags = int(rng.integers(0, 1 << 32))
    data = bytes([*flags.to_bytes(4, "big"), *identifier.to_bytes(3, "big"), pressure, temperature])
    data += bytes([sum(data) % 256])
    half = 123e-6 * rng.uniform(0.98, 1.02)
    bits = [0] * 39 + [1] + bits_of(data)
    return Sent("Schrader EG53MA4 TPMS", data, f"{identifier:06X}",
                {"pressure_kPa": pressure * 2.5, "temperature_F": temperature, "state": f"flags {flags:08x}"}), \
        _chip_runs(manchester_chips(bits, (1, 0)), half)


def smd3ma4(rng: np.random.Generator) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """A Schrader SMD3MA4's frame, by on-off keying in chips of 120 us:
    the preamble f5 55 55 55 e, its last two chips the frame's first bit,
    then 38 bits in Manchester, inverted, each bit its second chip: a 1,
    the flags, the ID, the pressure in fifths of a psi, and two bits that
    make the 38 bits' groups of two sum to 1 modulo 4."""
    identifier = int(rng.integers(1, 1 << 24))
    flags, state = [(0, "learn"), (3, "sudden change"), (5, "wake up"), (7, "driving")][int(rng.integers(0, 4))]
    pressure = int(rng.integers(130, 200))      # 26 to 40 psi
    bits = ([1] + [(flags >> shift) & 1 for shift in (2, 1, 0)]
            + [(identifier >> shift) & 1 for shift in range(23, -1, -1)] + bits_of(bytes([pressure])))
    last = (1 - two_bit_sum(bits)) % 4
    bits += [last >> 1, last & 1]
    chips = bits_of(bytes([0xF5, 0x55, 0x55, 0x55])) + [1, 1] + manchester_chips(bits, (1, 0))
    chip_s = 120e-6 * rng.uniform(0.98, 1.02)
    return Sent("Schrader SMD3MA4 TPMS", pack(bits), f"{identifier:06X}",
                {"pressure_PSI": pressure / 5, "state": state}), _chip_runs(chips, chip_s)


# The tyres sent by FSK: each writer and its chip's length.
TYRE_WRITERS: dict[str, tuple[Callable[[np.random.Generator], tuple[Sent, tuple[int, ...]]], float]] = {
    CITROEN: (citroen, 52e-6), FORD: (ford, 52e-6), TOYOTA: (toyota, 52e-6), PMV107J: (pmv107j, 100e-6),
    HYUNDAI_VDO: (hyundai_vdo, 52e-6), KIA: (kia, 50e-6), NISSAN: (nissan, 120e-6), BMW: (bmw, 25e-6),
    AUDI: (lambda rng: bmw(rng, alert=True), 25e-6), JEEP: (jeep, 52e-6), HONDA: (honda, 50e-6),
}
# The tyres sent by on-off keying, Schrader's.
TYRE_RUN_WRITERS: dict[str, Callable[[np.random.Generator], tuple[Sent, tuple[tuple[int, float], ...]]]] = {
    SCHRADER_EG53MA4: eg53ma4, SCHRADER_SMD3MA4: smd3ma4,
}


def manufacturer_field(letters: str) -> bytes:
    """An M-field, three letters of five bits, little-endian."""
    value = 0
    for letter in letters:
        value = value << 5 | (ord(letter) - 64)
    return value.to_bytes(2, "little")


# OMS's volume 2, table 2: the device types that the fictitious meters take.
METER_DEVICES = {2: "Electricity meter", 3: "Gas meter", 4: "Heat meter", 6: "Warm water meter", 7: "Water meter",
                 8: "Heat cost allocator"}
# The transport layer's headers that the fictitious meters send (OMS volume 2, Annex D).
SHORT, LONG, ENCRYPTED = "short", "long", "encrypted"


def _meter_address(rng: np.random.Generator) -> tuple[bytes, str, int, int]:
    """A fictitious meter's identifier as BCD, the lowest byte first, its
    digits, version and device type."""
    digits = "".join(str(int(digit)) for digit in rng.integers(0, 10, 8))
    identifier = bytes(int(digits[index:index + 2], 16) for index in (6, 4, 2, 0))
    return identifier, digits, int(rng.integers(1, 100)), int(rng.choice(list(METER_DEVICES)))


def wmbus_frame(rng: np.random.Generator, header: str | None = None) -> tuple[bytes, bytes, str, dict[str, Any]]:
    """A meter's format A frame without its CRCs, the bytes of it that a
    reading keeps, its identifier's digits and the fields it says: a
    fictitious meter of a manufacturer code that names none, QQQ; its
    transport layer's header short and in the clear, long, a radio
    adapter's (QQQ) for a meter of the code QQX, or short and encrypted by
    security mode 5, its content random as encryption leaves it, as OMS's
    volume 2 lays them out (Annex D, 7.2.4), drawn among the three when
    ``header`` is None. A reading keeps the whole of a frame in the clear,
    and the headers alone of an encrypted one."""
    identifier, digits, version, kind = _meter_address(rng)
    header = header or str(rng.choice([SHORT, LONG, ENCRYPTED]))
    link = bytes([0x44]) + manufacturer_field("QQQ") + identifier + bytes([version, kind])
    access, status = int(rng.integers(0, 256)), int(rng.choice([0x00, 0x04, 0x08]))
    values: dict[str, Any] = {"manufacturer": "QQQ", "version": version, "device": METER_DEVICES[kind],
                              "access_number": access, "status": f"{status:02x}"}
    if header == ENCRYPTED:
        content = bytes(int(value) for value in rng.integers(0, 256, int(rng.integers(4, 31))))
    else:
        content, records = meter_records(rng, kind)
        values |= records
    if header == LONG:
        meter, meter_digits, meter_version, meter_kind = _meter_address(rng)
        transport = (bytes([0x72]) + meter + manufacturer_field("QQX") + bytes([meter_version, meter_kind, access,
                                                                                status, 0x00, 0x00]))
        values |= {"meter": f"QQX {meter_digits}", "security": "none", "encrypted": False}
    elif header == ENCRYPTED:
        # Configuration field, little-endian: the encrypted blocks in bits 4 to 7, security mode 5 in bits 8 to 12.
        blocks = 1 + len(content) // 16
        transport = bytes([0x7A, access, status, blocks << 4, 0x05])
        values |= {"security": "mode 5, symmetric", "encrypted": True}
    else:
        transport = bytes([0x7A, access, status, 0x00, 0x00])
        values |= {"security": "none", "encrypted": False}
    body = link + transport + content
    frame = bytes([len(body)]) + body
    return frame, frame[:1 + len(link) + len(transport)] if values["encrypted"] else frame, digits, values


def with_crcs(frame: bytes) -> bytes:
    """A format A frame with its blocks' CRCs, the first block ten bytes and
    the others sixteen, each CRC complemented, its high byte first."""
    blocks = [frame[:10]] + [frame[index:index + 16] for index in range(10, len(frame), 16)]
    return b"".join(block + _wmbus_crc(block) for block in blocks)


def _wmbus_crc(block: bytes) -> bytes:
    """A block's CRC, complemented, its high byte first."""
    return (crc16_bits(block, 0x3D65) ^ 0xFFFF).to_bytes(2, "big")


def format_b(frame: bytes) -> bytes:
    """A format A frame without its CRCs laid out in format B, as rtl_433's
    m_bus.c describes it: the L-field counts the CRCs too; the first 126
    bytes at most, the first block's ten and the second's, share a CRC,
    and the rest, a third block, has its own."""
    body = frame[1:]
    crcs = 2 if len(body) <= 125 else 4
    data = bytes([len(body) + crcs]) + body
    first, rest = data[:126], data[126:]
    out = first + _wmbus_crc(first)
    return out + rest + _wmbus_crc(rest) if rest else out


def _type_f(year: int, month: int, day: int, hour: int, minute: int) -> bytes:
    """A date and time of type F, four bytes: the minute, the hour, the day
    with the year's low three bits, the month with its high four."""
    year -= 2000
    return bytes([minute, hour, day | (year & 0x7) << 5, month | (year >> 3) << 4])


def _type_g(year: int, month: int, day: int) -> bytes:
    """A date of type G, two bytes: the day with the year's low three bits,
    the month with its high four."""
    year -= 2000
    return bytes([day | (year & 0x7) << 5, month | (year >> 3) << 4])


def _bcd(value: int, size: int) -> bytes:
    """A value in BCD, ``size`` bytes, the lowest digits first."""
    digits = f"{value:0{2 * size}d}"
    return bytes(int(digits[index:index + 2], 16) for index in range(2 * size - 2, -2, -2))


def meter_records(rng: np.random.Generator, kind: int) -> tuple[bytes, dict[str, Any]]:
    """A meter's data records in the clear and the values they say, coded
    as EN 13757-3 lays them out, DIF, VIF and value, the codings and the
    VIFs that rtl_433's m_bus.c describes in its comments: its date and
    time, its total, now, at the due date and a month ago, for a water,
    warm water or gas meter in 0.001 m3, in 32-bit integers or 8-digit
    BCD, an electricity meter's energy in Wh, a heat meter's in kWh with
    its power and its flow and return temperatures in 0.1 degrees, a heat
    cost allocator's units in 6-digit BCD, and a software version."""
    year, month, day = 2026, int(rng.integers(1, 13)), int(rng.integers(1, 29))
    hour, minute = int(rng.integers(0, 24)), int(rng.integers(0, 60))
    records = bytes([0x04, 0x6D]) + _type_f(year, month, day, hour, minute)
    values: dict[str, Any] = {"date_time": f"{year}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:00"}
    if kind in (3, 6, 7):
        total, due, last = (int(value) for value in sorted(rng.integers(1000, 9_999_999, 3), reverse=True))
        if rng.random() < 0.5:
            records += bytes([0x04, 0x13]) + total.to_bytes(4, "little")
        else:
            records += bytes([0x0C, 0x13]) + _bcd(total, 4)
        # The storage number 1, the due date's, by the DIF's bit 6; 8, a month ago, by a DIFE.
        records += bytes([0x42, 0x6C]) + _type_g(year - 1, 12, 31) + bytes([0x44, 0x13]) + due.to_bytes(4, "little")
        records += bytes([0x84, 0x04, 0x13]) + last.to_bytes(4, "little")
        values |= {"volume_m3": total / 1000, "date_storage_1": f"{year - 1}-12-31",
                   "volume_storage_1_m3": due / 1000, "volume_month_1_m3": last / 1000}
    elif kind == 2:
        energy = int(rng.integers(1, 99_999_999))
        records += bytes([0x04, 0x03]) + energy.to_bytes(4, "little")
        values["energy_kwh"] = energy / 1000
    elif kind == 4:
        energy, power = int(rng.integers(1, 999_999)), int(rng.integers(0, 30_000))
        flow, back = int(rng.integers(300, 900)), int(rng.integers(200, 600))
        records += bytes([0x04, 0x06]) + energy.to_bytes(4, "little")
        records += bytes([0x02, 0x2B]) + power.to_bytes(2, "little")
        records += bytes([0x02, 0x5A]) + flow.to_bytes(2, "little") + bytes([0x02, 0x5E]) + back.to_bytes(2, "little")
        values |= {"energy_kwh": energy, "power_w": power, "flow_temperature_c": flow / 10,
                   "return_temperature_c": back / 10}
    else:
        units = int(rng.integers(0, 999_999))
        records += bytes([0x0B, 0x6E]) + _bcd(units, 3)
        values["hca"] = units
    software = int(rng.integers(1, 100))
    records += bytes([0x01, 0xFD, 0x0F, software])
    values["software_version"] = software
    return records, values


def wmbus_t1(rng: np.random.Generator, header: str | None = None) -> tuple[Sent, tuple[int, ...]]:
    """A meter's frame in T1 mode, in chips (AN067, tables 8 and 9)."""
    frame, kept, digits, values = wmbus_frame(rng, header)
    chips = [0, 1] * int(rng.integers(19, 31)) + [int(chip) for chip in "0000111101"]
    for byte in with_crcs(frame):
        chips += [int(chip) for chip in THREE_OF_SIX[byte >> 4] + THREE_OF_SIX[byte & 0xF]]
    chips += [0, 1] * int(rng.integers(2, 5))
    return Sent("Wireless M-Bus T1", kept, digits, values | {"mode": "T1"}), tuple(chips)


def wmbus_c1(rng: np.random.Generator, header: str | None = None,
             layout: str | None = None) -> tuple[Sent, tuple[int, ...]]:
    """A meter's frame in C1 mode, in bits without coding: the preamble
    16 x (01) and the synchronisation word 54 3D 54 CD for format A, or
    54 3D 54 3D for format B (SWRA522E, figure 1), drawn between them when
    ``layout`` is None."""
    frame, kept, digits, values = wmbus_frame(rng, header)
    layout = layout or str(rng.choice(["A", "B"]))
    if layout == "B":
        sent = format_b(frame)
        # A reading keeps the frame with format B's L-field, without its CRCs.
        kept = sent[:1] + kept[1:]
        chips = [0, 1] * int(rng.integers(16, 25)) + bits_of(bytes.fromhex("543d543d")) + bits_of(sent)
        chips += [0, 1] * int(rng.integers(2, 5))
        return Sent("Wireless M-Bus C1", kept, digits, values | {"mode": "C1"}), tuple(chips)
    chips = [0, 1] * int(rng.integers(16, 25)) + bits_of(bytes.fromhex("543d54cd")) + bits_of(with_crcs(frame))
    chips += [0, 1] * int(rng.integers(2, 5))
    return Sent("Wireless M-Bus C1", kept, digits, values | {"mode": "C1"}), tuple(chips)


def wmbus_s1(rng: np.random.Generator, header: str | None = None) -> tuple[Sent, tuple[int, ...]]:
    """A meter's frame in S1 mode, in chips: the long preamble, n x (01)
    with n at least 279, the synchronisation word 000111011010010110,
    then each bit Manchester, two chips (AN067, tables 8 and 9), which half
    carrying its value drawn as the note does not say."""
    frame, kept, digits, values = wmbus_frame(rng, header)
    first = int(rng.integers(0, 2))
    chips = [0, 1] * int(rng.integers(279, 300)) + [int(chip) for chip in "000111011010010110"]
    for bit in bits_of(with_crcs(frame)):
        chips += [bit, 1 - bit] if first else [1 - bit, bit]
    chips += [0, 1] * int(rng.integers(2, 5))
    return Sent("Wireless M-Bus S1", kept, digits, values | {"mode": "S1"}), tuple(chips)


# Each meter's writer, its chips' rate and how far it strays (AN067, tables 3 and 6; SWRA522E gives no
# rate's tolerance for C mode, drawn within 1 %), and its deviation (AN067, tables 3 and 6; SWRA522E,
# section 4.1, for C mode).
METER_WRITERS: dict[str, tuple[Callable[[np.random.Generator], tuple[Sent, tuple[int, ...]]], float, float,
                               tuple[float, float]]] = {
    FSK_T1: (wmbus_t1, 100e3, 0.08, (40e3, 80e3)),
    FSK_C1: (wmbus_c1, 100e3, 0.01, (33.75e3, 56.25e3)),
    FSK_S1: (wmbus_s1, 32_768.0, 0.015, (40e3, 80e3))}


def _ppm_rows(bits: Sequence[int], pulse: float, short: float, long: float, rows: int, sync: float,
              lead: Sequence[tuple[int, float]] = (), tail: float | None = None) -> tuple[tuple[int, float], ...]:
    """Pulse position: each row after ``lead`` and a pulse and ``sync``,
    each bit a pulse and a gap, the last row's last pulse followed by
    ``tail`` or nothing."""
    runs: list[tuple[int, float]] = []
    for _ in range(rows):
        runs += list(lead) + [(1, pulse), (0, sync)]
        for bit in bits:
            runs += [(1, pulse), (0, long if bit else short)]
    runs.append((1, pulse))
    if tail is not None:
        runs.append((0, tail))
    return tuple(runs)


def rubicson(rng: np.random.Generator) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """A Rubicson sensor's 12 rows of 36 bits: as rtl_433's rubicson.c
    describes them, its CRC-8 (0x31, from 0x6C) over the first 28 bits
    padded to four bytes."""
    identifier = int(rng.integers(1, 255))
    channel = int(rng.integers(0, 3))
    battery = int(rng.random() < 0.9)
    tenths = int(round(rng.uniform(-20.0, 40.0) * 10))
    head = bits_of(bytes([identifier])) + [battery, 0] + bits_of(bytes([channel]))[6:] \
        + bits_of((tenths & 0xFFF).to_bytes(2, "big"))[4:] + [1, 1, 1, 1]
    check = crc8_bits(pack(head + [0, 0, 0, 0]), 0x31, 0x6C)
    bits = head + bits_of(bytes([check]))
    scale = rng.uniform(0.94, 1.06)
    runs = _ppm_rows(bits, 500e-6 * scale, 976e-6 * scale, 1940e-6 * scale, 12, 4000e-6 * scale)
    return Sent("Rubicson", pack(bits), str(identifier),
                {"channel": channel + 1, "battery_ok": battery, "temperature_C": tenths / 10}), runs


def infactory(rng: np.random.Generator) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """An inFactory sensor's six packets of 40 bits: as rtl_433's
    infactory.c describes them, the CRC-4 (CCITT's) over the first 32
    bits with the channel's nibble in its place, XORed with the humidity's
    low digit."""
    identifier = int(rng.integers(1, 255))
    channel = int(rng.integers(1, 4))
    battery_low = int(rng.random() < 0.1)
    raw = int(round((rng.uniform(-4.0, 104.0) + 90.0) * 10))       # tenths of a degree F, plus 90 F
    humidity = int(rng.integers(15, 96))
    flags = battery_low << 2
    tens, units = humidity // 10, humidity % 10
    computed = bits_of(bytes([identifier])) + bits_of(bytes([channel]))[4:] + bits_of(bytes([flags]))[4:] \
        + bits_of(raw.to_bytes(2, "big"))[4:] + bits_of(bytes([tens]))[4:]
    check = crc4_bits(computed, 0x3) ^ units
    bits = bits_of(bytes([identifier])) + bits_of(bytes([check]))[4:] + bits_of(bytes([flags]))[4:] \
        + bits_of(raw.to_bytes(2, "big"))[4:] + bits_of(bytes([tens]))[4:] + bits_of(bytes([units]))[4:] \
        + [0, 0] + bits_of(bytes([channel]))[6:]
    scale = rng.uniform(0.94, 1.06)
    preamble = [(1, 1000e-6 * scale), (0, 1000e-6 * scale)] * 4
    runs = _ppm_rows(bits, 500e-6 * scale, 2000e-6 * scale, 4000e-6 * scale, 6, 8000e-6 * scale,
                     lead=preamble, tail=16000e-6 * scale)
    return Sent("inFactory", pack(bits), str(identifier),
                {"channel": channel, "battery_ok": 1 - battery_low, "temperature_F": round((raw - 900) / 10, 1),
                 "humidity": humidity}), runs


def _pwm_runs(bits: Sequence[int], zero: tuple[float, float], one: tuple[float, float]) -> list[tuple[int, float]]:
    """Each bit a pulse and a gap, (high, low) for a 0 and for a 1."""
    runs: list[tuple[int, float]] = []
    for bit in bits:
        high, low = one if bit else zero
        runs += [(1, high), (0, low)]
    return runs


def tx141th(rng: np.random.Generator) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """A LaCrosse TX141TH-Bv2's 12 rows of 40 bits: as rtl_433's
    lacrosse_tx141x.c describes them, by pulse width of 625 us, four
    pulses of 833 us before each row, the reflected digest (0x31, key
    0xF4) of the first four bytes."""
    identifier = int(rng.integers(1, 256))
    channel = int(rng.integers(0, 3))
    battery_low = int(rng.random() < 0.1)
    raw = int(round(rng.uniform(-20.0, 40.0) * 10)) + 500
    humidity = int(rng.integers(10, 100))
    data = bytes([identifier, battery_low << 7 | channel << 4 | raw >> 8, raw & 0xFF, humidity])
    reflected = [(byte >> shift) & 1 for byte in reversed(data) for shift in range(8)]
    data += bytes([digest8_bits(reflected, 0x31, 0xF4, reflected=True)])
    scale = rng.uniform(0.95, 1.05)
    sync = 833e-6 * scale
    row = _pwm_runs(bits_of(data), (208e-6 * scale, 417e-6 * scale), (417e-6 * scale, 208e-6 * scale))
    runs: list[tuple[int, float]] = []
    for _ in range(12):
        runs += [(1, sync), (0, sync)] * 4 + row
    runs += [(1, sync), (0, sync), (1, sync)]
    return Sent("LaCrosse TX141TH-Bv2", data, f"{identifier:02x}",
                {"channel": channel, "battery_ok": 1 - battery_low, "temperature_C": (raw - 500) / 10,
                 "humidity": humidity}), tuple(runs)


def wh2(rng: np.random.Generator) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """A Fine Offset WH2's two packets of 48 bits: as rtl_433's
    fineoffset.c describes them, a short pulse for a 1 and a long one for
    a 0 before a fixed gap, the preamble 0xFF, the temperature in signed
    magnitude, the CRC-8 (0x31) of the four bytes after the preamble."""
    identifier = int(rng.integers(0, 256))
    tenths = int(round(rng.uniform(-20.0, 40.0) * 10))
    magnitude = abs(tenths) | (0x800 if tenths < 0 else 0)
    humidity = int(rng.integers(10, 100))
    data = bytes([0x40 | identifier >> 4, (identifier & 0x0F) << 4 | magnitude >> 8, magnitude & 0xFF, humidity])
    data += bytes([crc8_bits(data, 0x31, 0x00)])
    scale = rng.uniform(0.95, 1.05)
    gap = 1036e-6 * scale
    packet = _pwm_runs([1] * 8 + bits_of(data), (1524e-6 * scale, gap), (544e-6 * scale, gap))
    packet[-1] = (0, 0.02)
    runs = packet + packet[:-1]
    return Sent("Fine Offset WH2", data, str(identifier),
                {"temperature_C": tenths / 10, "humidity": humidity}), tuple(runs)


def f007th(rng: np.random.Generator) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """An Ambient Weather F007TH's three frames: as rtl_433's
    ambient_weather.c describes them, Manchester with half-bits of 500 us,
    a 0 a rising edge, each frame after the preamble 0x00145, its digest
    (0x98, key 0x3E) XORed with 0x64."""
    identifier = int(rng.integers(0, 256))
    channel = int(rng.integers(0, 8))
    battery_low = int(rng.random() < 0.1)
    raw = int(round(rng.uniform(-4.0, 104.0) * 10)) + 400
    humidity = int(rng.integers(10, 100))
    data = bytes([0x45, identifier, battery_low << 7 | channel << 4 | raw >> 8, raw & 0xFF, humidity])
    data += bytes([digest8_bits(bits_of(data), 0x98, 0x3E) ^ 0x64])
    bits: list[int] = []
    for _ in range(3):
        bits += [0] * 12 + [0, 0, 0, 1] + bits_of(data)
    half_s = rng.uniform(0.98, 1.02) * 500e-6
    runs: list[list[float]] = []
    for half in (half for bit in bits for half in (bit, 1 - bit)):
        if runs and runs[-1][0] == half:
            runs[-1][1] += half_s
        else:
            runs.append([half, half_s])
    if runs[0][0] == 0:
        runs.pop(0)
    if runs[-1][0] == 0:
        runs.pop()
    return Sent("Ambient Weather F007TH", data, str(identifier),
                {"channel": channel + 1, "battery_ok": 1 - battery_low,
                 "temperature_F": round((raw - 400) / 10, 1), "humidity": humidity}), \
        tuple((int(level), seconds) for level, seconds in runs)


def acurite_tower(rng: np.random.Generator) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """An Acurite 592TXR's three rows of 56 bits: as rtl_433's acurite.c
    describes them, by pulse width, four sync pulses of 620 us before each
    row, bytes 2 to 5 of even parity, the sum of the first six last."""
    letter = str(rng.choice(["A", "B", "C"]))
    identifier = int(rng.integers(1, 1 << 14))
    battery = int(rng.random() < 0.9)
    raw = int(round(rng.uniform(-20.0, 40.0) * 10)) + 1000
    humidity = int(rng.integers(10, 100))
    top = {"A": 0b11, "B": 0b10, "C": 0b00}[letter]
    data = bytes([top << 6 | identifier >> 8, identifier & 0xFF, even_parity(battery << 6 | 0x04),
                  even_parity(humidity), even_parity(raw >> 7), even_parity(raw & 0x7F)])
    data += bytes([sum(data) & 0xFF])
    scale = rng.uniform(0.95, 1.05)
    row = _pwm_runs(bits_of(data), (220e-6 * scale, 392e-6 * scale), (408e-6 * scale, 204e-6 * scale))
    runs: list[tuple[int, float]] = []
    for index in range(3):
        runs += [(1, 620e-6 * scale), (0, 596e-6 * scale)] * 4 + row
        if index < 2:
            runs[-1] = (0, 2192e-6 * scale)
    return Sent("Acurite 592TXR", data, str(identifier),
                {"channel": letter, "battery_ok": battery, "temperature_C": (raw - 1000) / 10,
                 "humidity": humidity}), tuple(runs)


WEATHER_WRITERS: dict[str, Callable[[np.random.Generator], tuple[Sent, tuple[tuple[int, float], ...]]]] = {
    RUBICSON: rubicson, INFACTORY: infactory, TX141TH: tx141th, WH2: wh2, F007TH: f007th,
    ACURITE_TOWER: acurite_tower}


def wh1080_bytes(rng: np.random.Generator, fsk: bool) -> tuple[bytes, str, dict]:
    """A Fine Offset WH1080's weather message, as rtl_433's
    fineoffset_wh1080.c describes it: 0xFF, the type 0xA, an 8-bit ID, the
    temperature (plus 40 C in 10 bits by on-off keying, in signed magnitude
    by FSK), the humidity, the wind in steps of 0.34 m/s, the rain in steps
    of 0.3 mm, the battery and direction, and the CRC-8 (0x31, from 0xFF)
    of the ten bytes before it."""
    identifier = int(rng.integers(0, 256))
    tenths = int(round(rng.uniform(-20.0, 40.0) * 10))
    raw = (abs(tenths) | (0x800 if tenths < 0 else 0)) if fsk else tenths + 400
    humidity = int(rng.integers(10, 100))
    speed, gust = int(rng.integers(0, 40)), int(rng.integers(0, 60))
    rain = int(rng.integers(0, 4096))
    battery_low = int(rng.random() < 0.1)
    direction = int(rng.integers(0, 16))
    data = bytes([0xFF, 0xA0 | identifier >> 4, (identifier & 0x0F) << 4 | raw >> 8, raw & 0xFF, humidity,
                  speed, gust, rain >> 8, rain & 0xFF, battery_low << 4 | direction])
    data += bytes([crc8_bits(data, 0x31, 0xFF)])
    values = {"battery_ok": 1 - battery_low, "temperature_C": tenths / 10, "humidity": humidity,
              "wind_dir_deg": (0, 23, 45, 68, 90, 113, 135, 158, 180, 203, 225, 248, 270, 293, 315, 338)[direction],
              "wind_avg_km_h": round(speed * 0.34 * 3.6, 2), "wind_max_km_h": round(gust * 0.34 * 3.6, 2),
              "rain_mm": round(rain * 0.3, 1)}
    return data, str(identifier), values


def wh1080(rng: np.random.Generator) -> tuple[Sent, tuple[tuple[int, float], ...]]:
    """A WH1080 by on-off keying: two packets of 88 bits 31 ms apart, a
    short pulse of 544 us for a 1 and a long one of 1524 us for a 0 before
    a fixed gap of 1036 us."""
    data, identifier, values = wh1080_bytes(rng, fsk=False)
    scale = rng.uniform(0.95, 1.05)
    gap = 1036e-6 * scale
    packet = _pwm_runs(bits_of(data), (1524e-6 * scale, gap), (544e-6 * scale, gap))
    packet[-1] = (0, 0.031)
    return Sent("Fine Offset WH1080", data, identifier, values), tuple(packet + packet[:-1])


def wh1080_fsk(rng: np.random.Generator) -> tuple[Sent, tuple[int, ...]]:
    """A WH1080 by FSK: 0xAA's preamble, the sync word 0x2DD4, the
    message's ten bytes after its 0xFF and a byte drawn after its CRC, as
    rtl_433's fineoffset_wh1080.c needs eleven bytes after the sync
    word."""
    data, identifier, values = wh1080_bytes(rng, fsk=True)
    bits = bits_of(bytes([0xAA, 0xAA, 0xAA, 0x2D, 0xD4]) + data[1:] + bytes([int(rng.integers(0, 256))]))
    return Sent("Fine Offset WH1080 (FSK)", data, identifier, values), tuple(bits)


def lacrosse_it(rng: np.random.Generator, name: str) -> tuple[Sent, tuple[int, ...]]:
    """A LaCrosse IT+ sensor's frame, as rtl_433's lacrosse_tx35.c
    describes it: a preamble of alternate bits, short or long, the sync
    word 0x2DD4, the model nibble 9, a 6-bit ID, the temperature in BCD
    tenths plus 40 C, the low battery and the humidity or 0x6A, and the
    CRC-8 (0x31) of the four bytes before it."""
    identifier = int(rng.integers(0, 64))
    tenths = int(round(rng.uniform(-20.0, 40.0) * 10)) + 400
    battery_low = int(rng.random() < 0.1)
    humidity = int(rng.integers(10, 100)) if rng.random() < 0.8 else 0x6A
    digits = bcd(tenths, 3)
    data = bytes([0x90 | identifier >> 2, (identifier & 0x03) << 6 | digits[0], digits[1] << 4 | digits[2],
                  battery_low << 7 | humidity])
    data += bytes([crc8_bits(data, 0x31, 0x00)])
    preamble = [1, 0] * int(rng.choice([3, 16]))
    bits = preamble + bits_of(bytes([0x2D, 0xD4]) + data) + [0, 1, 0, 1]
    values: dict = {"battery_ok": 1 - battery_low, "temperature_C": (tenths - 400) / 10}
    if humidity != 0x6A:
        values["humidity"] = humidity
    return Sent(name, data, str(identifier), values), tuple(bits)


def bresser_5in1(rng: np.random.Generator) -> tuple[Sent, tuple[int, ...]]:
    """A Bresser 5-in-1's frame, as rtl_433's bresser_5in1.c describes it:
    0xAA's preamble, the sync word 0x2DD4, 13 bytes that invert the 13
    after them: a count of their set bits, the ID, the startup bit and
    type, the gust in binary tenths of m/s, its top nibble beside the
    direction's, the wind in BCD tenths, the temperature in BCD tenths and
    its sign, the humidity and the rain in BCD, and the battery."""
    identifier = int(rng.integers(0, 256))
    gust = int(rng.integers(0, 400))
    wind = int(rng.integers(0, min(gust, 399) + 1))
    direction = int(rng.integers(0, 16))
    tenths = int(round(rng.uniform(-20.0, 40.0) * 10))
    humidity = int(rng.integers(10, 100))
    rain = int(rng.integers(0, 10000))
    battery_low = int(rng.random() < 0.1)
    w, t, h, r = bcd(wind, 3), bcd(abs(tenths), 3), bcd(humidity, 2), bcd(rain, 4)
    body = bytes([identifier, int(rng.integers(0, 2)) << 7, gust & 0xFF, direction << 4 | gust >> 8,
                  w[1] << 4 | w[2], 0x10 | w[0], t[1] << 4 | t[2], t[0], h[0] << 4 | h[1],
                  r[2] << 4 | r[3], r[0] << 4 | r[1], battery_low << 7 | (0x08 if tenths < 0 else 0)])
    body = bytes([sum(bin(byte).count("1") for byte in body) & 0xFF]) + body
    data = bytes(byte ^ 0xFF for byte in body) + body
    bits = bits_of(bytes([0xAA] * 5 + [0x2D, 0xD4]) + data)
    return Sent("Bresser 5-in-1", data, str(identifier),
                {"battery_ok": 1 - battery_low, "temperature_C": tenths / 10, "humidity": humidity,
                 "wind_max_m_s": gust / 10, "wind_avg_m_s": wind / 10, "wind_dir_deg": direction * 22.5,
                 "rain_mm": rain / 10}), tuple(bits)


def bresser_6in1(rng: np.random.Generator) -> tuple[Sent, tuple[int, ...]]:
    """A Bresser 6-in-1's frame, as rtl_433's bresser_6in1.c describes it:
    0xAA's preamble, the sync word 0x2DD4, the LFSR-16 digest (0x8810, key
    0x5412) of the 15 bytes after it, a 32-bit ID, the type, startup bit
    and channel, the wind inverted in BCD tenths of m/s, the direction in
    BCD degrees, either the temperature, battery and humidity or the rain
    inverted in BCD, the UV index inverted in BCD, and a byte that makes
    the 16 bytes from the ID sum to 0xFF."""
    identifier = int(rng.integers(1, 1 << 32))
    channel = int(rng.integers(0, 8))
    gust = int(rng.integers(0, 400))
    wind = int(rng.integers(0, min(gust, 399) + 1))
    direction = int(rng.integers(0, 360))
    g, w, d = bcd(gust, 3), bcd(wind, 3), bcd(direction, 3)
    head = identifier.to_bytes(4, "big") + bytes([0x10 | channel,
                                                   (g[0] << 4 | g[1]) ^ 0xFF, (g[2] << 4 | w[2]) ^ 0xFF,
                                                   (w[0] << 4 | w[1]) ^ 0xFF, d[0] << 4 | d[1], d[2] << 4])
    values: dict = {"channel": channel, "wind_max_m_s": gust / 10, "wind_avg_m_s": wind / 10,
                    "wind_dir_deg": direction}
    if rng.random() < 0.5:          # temperature and humidity, the UV index
        tenths = int(round(rng.uniform(-20.0, 40.0) * 10))
        battery = int(rng.random() < 0.9)
        humidity = int(rng.integers(10, 100))
        uv = int(rng.integers(0, 120))
        t, h, u = bcd(tenths + 1000 if tenths < 0 else tenths, 3), bcd(humidity, 2), bcd(uv, 3)
        tail = bytes([t[0] << 4 | t[1], t[2] << 4 | (tenths < 0) << 3 | battery << 1, h[0] << 4 | h[1],
                      (u[0] << 4 | u[1]) ^ 0xFF, ((u[2] << 4) ^ 0xF0) & 0xF0])
        values.update({"battery_ok": battery, "temperature_C": tenths / 10, "humidity": humidity, "uvi": uv / 10})
    else:                           # the rain, its flag set
        rain = int(rng.integers(0, 1_000_000))
        r = bcd(rain, 6)
        tail = bytes([(r[0] << 4 | r[1]) ^ 0xFF, (r[2] << 4 | r[3]) ^ 0xFF, (r[4] << 4 | r[5]) ^ 0xFF, 0xFF, 0x01])
        values["rain_mm"] = rain / 10
    body = head + tail
    body += bytes([(0xFF - sum(body)) & 0xFF])
    data = digest16_bits(bits_of(body[:15]), 0x8810, 0x5412).to_bytes(2, "big") + body
    bits = bits_of(bytes([0xAA, 0xAA, 0xAA, 0x2D, 0xD4]) + data)
    return Sent("Bresser 6-in-1", data, f"{identifier:08x}", values), tuple(bits)


# The FSK weather sensors: each writer and its bit's length.
FSK_WEATHER_WRITERS: dict[str, tuple[Callable[[np.random.Generator], tuple[Sent, tuple[int, ...]]], float]] = {
    WH1080_FSK: (wh1080_fsk, 58e-6),
    TX29: (lambda rng: lacrosse_it(rng, "LaCrosse TX29-IT"), 55e-6),
    TX35: (lambda rng: lacrosse_it(rng, "LaCrosse TX35DTH-IT"), 105e-6),
    BRESSER_5IN1: (bresser_5in1, 124e-6),
    BRESSER_6IN1: (bresser_6in1, 124e-6),
}


def transmission(coding: str, rng: np.random.Generator, start: int, level_db: float,
                 offset_hz: float | None = None, deviation_hz: float | None = None,
                 reach_hz: float = OFFSET_HZ) -> Transmission:
    """A transmission of ``coding``, its content drawn, its carrier drawn
    so that it, or its tones, lie within ``reach_hz`` of the centre, or
    at ``offset_hz``."""
    phase = rng.uniform(0, 2 * math.pi)
    delay = rng.uniform(0, 1e-6)
    if (coding in (OOK_PWM, OOK_PPM, OOK_MANCHESTER, WH1080) or coding in WEATHER_WRITERS or coding in REMOTE_WRITERS
            or coding in TYRE_RUN_WRITERS):
        maker: Callable[[np.random.Generator], tuple[Sent, tuple[tuple[int, float], ...]]] = \
            {OOK_PWM: ev1527, OOK_PPM: nexus, OOK_MANCHESTER: oregon_v3, WH1080: wh1080, **WEATHER_WRITERS,
             **REMOTE_WRITERS, **TYRE_RUN_WRITERS}[coding]
        sent, runs = maker(rng)
        offset = rng.uniform(-reach_hz, reach_hz) if offset_hz is None else offset_hz
        return Transmission(coding, sent, start, level_db, offset, runs=runs, phase=phase, delay_s=delay)
    if coding == FSK_MANCHESTER:
        sent, chips = renault(rng)
        chip_s = 52e-6 * rng.uniform(0.98, 1.02)
        deviation = rng.uniform(20e3, 40e3) if deviation_hz is None else deviation_hz
    elif coding in FSK_WEATHER_WRITERS or coding in TYRE_WRITERS:
        # The files give no deviation: drawn over a range that fits the sensors' channel.
        writer, bit_s = {**FSK_WEATHER_WRITERS, **TYRE_WRITERS}[coding]
        sent, chips = writer(rng)
        chip_s = bit_s * rng.uniform(0.98, 1.02)
        deviation = rng.uniform(20e3, 50e3) if deviation_hz is None else deviation_hz
    else:
        writer, rate, strays, deviations = METER_WRITERS[coding]
        sent, chips = writer(rng)
        chip_s = 1 / (rate * rng.uniform(1 - strays, 1 + strays))
        deviation = rng.uniform(*deviations) if deviation_hz is None else deviation_hz
    reach = (reach_hz - deviation if coding == FSK_MANCHESTER or coding in FSK_WEATHER_WRITERS or coding in TYRE_WRITERS
             else reach_hz)
    offset = rng.uniform(-reach, reach) if offset_hz is None else offset_hz
    return Transmission(coding, sent, start, level_db, offset, chips=chips, chip_s=chip_s, deviation_hz=deviation,
                        phase=phase, delay_s=delay)


# Scenes --------------------------------------------------------------------------------


@dataclass
class Scene:
    """Transmissions over white noise of ``NOISE_DENSITY``, as complex
    samples at ``rate_hz``, their C/N measured in ``width_hz``; the noise
    of each block comes from ``seed`` and the block's start, so that a
    block is the same whenever it is asked."""

    rate_hz: float
    width_hz: float
    transmissions: list[Transmission]
    seed: int = 0
    end: int = 0
    _cache: dict[int, np.ndarray] = field(default_factory=dict, repr=False)
    _ends: list[int] = field(default_factory=list, repr=False)

    def block(self, start: int, count: int, noise: bool = True) -> np.ndarray:
        """Samples ``start`` to ``start + count``."""
        if noise:
            rng = np.random.default_rng((self.seed, start))
            sigma = math.sqrt(NOISE_DENSITY * self.rate_hz / 2)
            samples = (rng.normal(0.0, sigma, count) + 1j * rng.normal(0.0, sigma, count)).astype(np.complex64)
        else:
            samples = np.zeros(count, np.complex64)
        if len(self._ends) != len(self.transmissions):
            self._ends = [each.end(self.rate_hz) for each in self.transmissions]
        for index, each in enumerate(self.transmissions):
            low, high = each.start, self._ends[index]
            if high <= start or low >= start + count:
                continue
            if index not in self._cache:
                if len(self._cache) > 12:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[index] = each.samples(self.rate_hz, self.width_hz)
            wave = self._cache[index]
            first, last = max(low, start), min(high, start + count)
            samples[first - start:last - start] += wave[first - low:last - low]
        return samples

    def during(self, time_s: float, margin_s: float = 0.05) -> list[Transmission]:
        """The transmissions on the air around ``time_s``."""
        moment = time_s * self.rate_hz
        margin = margin_s * self.rate_hz
        return [each for each in self.transmissions
                if each.start - margin <= moment <= each.end(self.rate_hz) + margin]


def alone(rate_hz: float, width_hz: float, codings: Sequence[str], count: int, seed: int,
          levels: Sequence[float] = LEVELS_DB) -> Scene:
    """``count`` transmissions of each coding at each level, one after
    another, quiet between them, the codings and levels in turn."""
    rng = np.random.default_rng(seed)
    transmissions = []
    start = round(GAP_S[1] * rate_hz)
    for number in range(count * len(levels) * len(codings)):
        coding = codings[number % len(codings)]
        level = levels[(number // len(codings)) % len(levels)]
        each = transmission(coding, rng, start, level)
        transmissions.append(each)
        start = each.end(rate_hz) + round(rng.uniform(*GAP_S) * rate_hz)
    return Scene(rate_hz, width_hz, transmissions, seed, start + round(GAP_S[1] * rate_hz))


def pairs(rate_hz: float, width_hz: float, codings: Sequence[str], count: int, seed: int, level_db: float,
          reach_hz: float = OFFSET_HZ, apart_hz: float = 20_000.0) -> Scene:
    """``count`` pairs of transmissions of two codings drawn from
    ``codings``, the second starting within 20 ms of the first, their
    carriers within ``reach_hz`` of the centre, what they occupy
    ``apart_hz`` apart at least."""
    rng = np.random.default_rng(seed)
    transmissions: list[Transmission] = []
    start = round(GAP_S[1] * rate_hz)
    for _ in range(count):
        first_coding, second_coding = (codings[int(index)] for index in rng.integers(0, len(codings), 2))
        for _attempt in range(200):
            first = transmission(first_coding, rng, start, level_db, reach_hz=reach_hz)
            second = transmission(second_coding, rng, start + round(rng.uniform(0, 0.02) * rate_hz), level_db,
                                  reach_hz=reach_hz)
            distance = abs(first.offset_hz - second.offset_hz)
            within = all(abs(each.offset_hz) + (each.deviation_hz if each.chips else 0) <= reach_hz
                         for each in (first, second))
            if within and distance >= first.half_width_hz + second.half_width_hz + apart_hz:
                break
        else:
            raise ValueError("no two frequencies apart enough in the channel")
        transmissions += [first, second]
        start = max(first.end(rate_hz), second.end(rate_hz)) + round(rng.uniform(*GAP_S) * rate_hz)
    return Scene(rate_hz, width_hz, transmissions, seed, start + round(GAP_S[1] * rate_hz))


def busy(rate_hz: float, width_hz: float, codings: Sequence[str], per_s: float, seconds: float, seed: int,
         levels: Sequence[float] = LEVELS_DB) -> Scene:
    """Transmissions arriving at random, ``per_s`` a second on average,
    their codings, levels and carriers drawn, over ``seconds``."""
    rng = np.random.default_rng(seed)
    transmissions = []
    time = 0.0
    while True:
        time += rng.exponential(1 / per_s)
        if time >= seconds:
            break
        coding = codings[int(rng.integers(0, len(codings)))]
        transmissions.append(transmission(coding, rng, round(time * rate_hz), float(rng.choice(levels))))
    return Scene(rate_hz, width_hz, transmissions, seed, round(seconds * rate_hz))


# A described protocol's sensor ---------------------------------------------------------


# A fictitious tracker that the user describes (radiolack.plugins.ism_described), which
# gives a position at sea: in FSK, NRZ, its frame after a preamble, its CRC-16 last.
TRACKER = {"name": "Tracker", "on": True, "modulation": "fsk", "slicer": "nrz", "bit_us": 100,
           "preamble": "1010101010101010110100111001", "bits": 88, "check": "crc16", "poly": 0x1021, "init": 0xFFFF,
           "fields": [{"name": "sensor", "first": 0, "bits": 8, "role": "id"},
                      {"name": "lat", "first": 8, "bits": 32, "signed": True, "scale": 1e-6, "role": "latitude"},
                      {"name": "lon", "first": 40, "bits": 32, "signed": True, "scale": 1e-6, "role": "longitude"}]}
TRACKER_POSITION = (43.696123, -7.265432)


def tracker(start: int = 0, level_db: float = 15.0, offset_hz: float = -20_000.0) -> Transmission:
    """The tracker's frame, identifier 7 at TRACKER_POSITION, a negative
    longitude's run of ones beyond eight bits, from sample ``start``."""
    def number(value: int, count: int) -> list[int]:
        return [int(bit) for bit in format(value & ((1 << count) - 1), f"0{count}b")]
    latitude, longitude = (round(degrees * 1e6) for degrees in TRACKER_POSITION)
    payload = number(7, 8) + number(latitude, 32) + number(longitude, 32)
    frame = payload + number(crc16_bits(pack(payload), 0x1021, 0xFFFF), 16)
    chips = [int(bit) for bit in TRACKER["preamble"]] + frame + [0, 1, 0, 1]
    return Transmission("described", Sent("described", b""), start, level_db, offset_hz, chips=tuple(chips),
                        chip_s=100e-6, deviation_hz=30_000.0)


# The fake rtl_tcp's sensors -----------------------------------------------------------


# The fake rtl_tcp's probes: each one's coding and carrier offset.
PROBES = ((OOK_PPM, -40_000.0), (OOK_MANCHESTER, 25_000.0), (OOK_PPM, 60_000.0))


class Probes:
    """A few fictitious weather probes, or the transmitters of ``codings``
    at their offsets, or the transmissions ``made``, that send one after
    another, one
    transmission every ``interval_s`` from time 0, round and round, each
    at its carrier offset, at ``level_db`` of C/N in the sensors' channel,
    as the fake rtl_tcp's ``sky`` takes them (tests/fakes.py): their
    ``samples`` alone for a span of time, at a rate and an offset, over a
    noise whose RMS the caller gives. ``sent`` are what each probe sends,
    the same every round, and ``offsets_hz`` its carrier offset."""

    def __init__(self, seed: int = 7, interval_s: float = 1.0, level_db: float = 20.0,
                 codings: Sequence[tuple[str, float]] = PROBES, made: Sequence[Transmission] = ()) -> None:
        rng = np.random.default_rng(seed)
        self._made: list[Transmission] = list(made) or [transmission(coding, rng, 0, level_db, offset_hz=offset_hz)
                                                        for coding, offset_hz in codings]
        self.sent = [each.sent for each in self._made]
        self.offsets_hz = [each.offset_hz for each in self._made]
        self._interval_s = interval_s
        self._level_db = level_db
        self._waves: dict[tuple[int, float, float], np.ndarray] = {}    # each probe's unit wave, the latest few

    def _wave(self, index: int, rate_hz: float, offset_hz: float) -> np.ndarray:
        key = (index, rate_hz, offset_hz)
        if key not in self._waves:
            if len(self._waves) > 6:
                self._waves.clear()
            made = self._made[index]
            # On-off keying's runs or FSK's chips, at the receiver's offset.
            moved = replace(made, start=0, level_db=0.0, offset_hz=made.offset_hz + offset_hz, delay_s=0.0)
            self._waves[key] = moved.samples(rate_hz, 1 / NOISE_DENSITY)     # of amplitude 1
        return self._waves[key]

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        out = np.zeros(count, np.complex64)
        amplitude = math.sqrt(10 ** (self._level_db / 10) * noise_rms ** 2 / rate_hz * SENSORS_WIDTH_HZ)
        end_s = start_s + count / rate_hz
        for number in range(max(0, math.floor(start_s / self._interval_s) - 2),
                            math.floor(end_s / self._interval_s) + 1):
            wave = self._wave(number % len(self._made), rate_hz, offset_hz)
            first = round((number * self._interval_s - start_s) * rate_hz)
            begin, end = max(first, 0), min(first + len(wave), count)
            if begin < end:
                out[begin:end] += amplitude * wave[begin - first:end - first]
        return out
