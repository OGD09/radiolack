"""APRS's packets made from known content, as a station sends them, for the
tests and tools/measure_plugins.py (docs/design/plugins.md, APRS, Its
tests): fictitious stations, their call signs under the Q prefix, which
the ITU gives no country, never a recording.

Written apart from the plugin's code (radiolack/plugins/ax25.py and
afsk.py), by other means where there are two, so that the tests compare
two computations: ``fcs`` computes the frame check sequence bit after bit
from its polynomial, where the decoder reads a table; ``frame`` lays out
an AX.25 UI frame's addresses, control and protocol bytes; ``hdlc_bits``
sends it least significant bit first, flags before and after, a zero
stuffed after five ones; ``tones`` writes the bits in NRZI; ``afsk``
makes the tones' audio at any rate, the phase continuous across bits, the
space tone ``twist_db`` above the mark (a transmitter's pre-emphasis gives
about 5 dB); ``Transmission`` is a packet sent as FM with 3 kHz of peak
deviation, at a carrier offset; ``Scene`` lays transmissions over white
noise, each at a C/N measured in 12.5 kHz, as complex samples at a rate,
block after block; ``traffic`` draws a scene's packets.

APRS's information fields are written from the APRS specification, in
the direction the stations write them, where the plugin reads them
(radiolack/plugins/aprs.py): ``uncompressed`` and ``compressed``
positions, ``mic_e``'s destination and information from its encoding's
formulas, ``base91`` and ``weather``; ``stations`` are fictitious
stations' packets, which ``Beacons`` sends round and round as the fake
rtl_tcp's ``sky`` takes them, for its program's ``aprs`` device.

It imports only NumPy, so that the measure can load it from its file
without the tests' package.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

POLYNOMIAL = 0x8408             # x^16 + x^12 + x^5 + 1, bit-reversed
MARK_HZ = 1200.0
SPACE_HZ = 2200.0
BAUD = 1200.0
DEVIATION_HZ = 3_000.0          # the louder tone's peak deviation
NOISE_BANDWIDTH_HZ = 12_500.0   # where a C/N is measured
NOISE_DENSITY = 1e-9            # the noise's power per hertz, in full scale's units
PREAMBLE_FLAGS = 30             # 200 ms of flags before a frame, as a transmitter's TX delay
TAIL_FLAGS = 3
PRE_EMPHASIS_DB = 20 * math.log10(SPACE_HZ / MARK_HZ)  # 6 dB an octave between the tones: 5.3 dB
LEVELS_DB = (6.0, 8.0, 10.0, 12.0, 15.0, 20.0)
TWISTS_DB = (0.0, PRE_EMPHASIS_DB)       # a flat transmitter, and one that pre-emphasises
OFFSET_HZ = 1_000.0             # the transmitters' carriers, within this of the channel's centre
GAP_S = (0.3, 0.8)              # the quiet between two transmissions, drawn within
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def fcs(data: bytes) -> bytes:
    """The FCS of ``data``, bit after bit, its low byte first."""
    register = 0xFFFF
    for byte in data:
        for shift in range(8):
            bit = (byte >> shift) & 1
            if (register ^ bit) & 1:
                register = (register >> 1) ^ POLYNOMIAL
            else:
                register >>= 1
    return (register ^ 0xFFFF).to_bytes(2, "little")


def address(call_sign: str, ssid: int = 0, last: bool = False, high: bool = False) -> bytes:
    """An address's seven bytes: the call sign padded with spaces, each
    character shifted left by a bit, then the SSID's byte, its reserved
    bits set, the extension bit on the last."""
    if not (1 <= len(call_sign) <= 6 and 0 <= ssid <= 15):
        raise ValueError(f"not an address: {call_sign}-{ssid}")
    characters = bytes(ord(character) << 1 for character in call_sign.ljust(6))
    return characters + bytes([(0x80 if high else 0) | 0x60 | ssid << 1 | (1 if last else 0)])


def frame(destination: str, source: str, information: bytes, path: Sequence[str] = ()) -> bytes:
    """A UI frame, its FCS included; each address ``CALL`` or ``CALL-SSID``,
    a digipeater's ending in ``*`` once it repeated the frame."""
    names = [destination, source, *path]
    body = b""
    for index, name in enumerate(names):
        repeated = name.endswith("*")
        call_sign, _, ssid = name.rstrip("*").partition("-")
        body += address(call_sign, int(ssid or 0), index == len(names) - 1, repeated)
    body += bytes([0x03, 0xF0]) + information
    return body + fcs(body)


def hdlc_bits(data: bytes, before: int = PREAMBLE_FLAGS, after: int = TAIL_FLAGS) -> list[int]:
    """``data`` on the air: flags, its bits least significant first with a
    zero after any five ones, flags."""
    flag = [0, 1, 1, 1, 1, 1, 1, 0]
    bits = flag * before
    ones = 0
    for byte in data:
        for shift in range(8):
            bit = (byte >> shift) & 1
            bits.append(bit)
            ones = ones + 1 if bit else 0
            if ones == 5:
                bits.append(0)
                ones = 0
    return bits + flag * after


def tones(bits: Sequence[int], tone: int = 1) -> list[int]:
    """``bits`` in NRZI after ``tone``: a zero changes the tone, a one keeps
    it; 1 for mark, 0 for space."""
    sent = []
    for bit in bits:
        if bit == 0:
            tone = 1 - tone
        sent.append(tone)
    return sent


def afsk(sent: Sequence[int], rate_hz: float, twist_db: float = 0.0, delay_s: float = 0.0) -> np.ndarray:
    """The audio of ``sent`` tones at ``rate_hz``, the louder tone at 1, the
    first bit starting ``delay_s`` after the first sample: each sample's
    tone is the bit it falls in, the phase running on across bits."""
    count = math.ceil((delay_s + len(sent) / BAUD) * rate_hz)
    times = np.arange(count) / rate_hz - delay_s
    index = np.clip(np.floor(times * BAUD).astype(np.int64), 0, len(sent) - 1)
    mark = np.asarray(sent, np.int64)[index] == 1
    frequency = np.where(mark, MARK_HZ, SPACE_HZ)
    phase = 2 * math.pi * np.cumsum(frequency) / rate_hz
    space_gain = 10 ** (twist_db / 20)
    gains = np.where(mark, 1.0, space_gain) / max(1.0, space_gain)
    return gains * np.sin(phase)


@dataclass(frozen=True)
class Transmission:
    """A packet sent: its frame, FCS included, from ``start`` (in samples
    of its scene), at ``level_db`` of C/N, ``offset_hz`` from the channel's
    centre, with the space tone ``twist_db`` above the mark."""

    data: bytes
    start: int
    level_db: float
    offset_hz: float
    twist_db: float
    delay_s: float = 0.0        # the first bit's start within the first sample

    def length(self, rate_hz: float) -> int:
        """Its samples, flags included."""
        bits = len(hdlc_bits(self.data))
        return math.ceil((self.delay_s + bits / BAUD) * rate_hz)

    def end(self, rate_hz: float) -> int:
        return self.start + self.length(rate_hz)

    def samples(self, rate_hz: float) -> np.ndarray:
        """Its complex samples, FM of 3 kHz peak deviation at its level and
        offset, the carrier's phase starting at 0."""
        audio = afsk(tones(hdlc_bits(self.data)), rate_hz, self.twist_db, self.delay_s)
        amplitude = math.sqrt(10 ** (self.level_db / 10) * NOISE_DENSITY * NOISE_BANDWIDTH_HZ)
        frequency = self.offset_hz + DEVIATION_HZ * audio
        phase = 2 * math.pi * np.cumsum(frequency) / rate_hz
        return (amplitude * np.exp(1j * phase)).astype(np.complex64)


@dataclass
class Scene:
    """Transmissions over white noise of ``NOISE_DENSITY``, as complex
    samples at ``rate_hz``; the noise of each block comes from ``seed`` and
    the block's start, so that a block is the same whenever it is asked."""

    rate_hz: float
    transmissions: list[Transmission]
    seed: int = 0
    end: int = 0                # where the scene ends, after the quiet that follows the last
    _cache: dict[int, np.ndarray] = field(default_factory=dict, repr=False)

    def block(self, start: int, count: int, noise: bool = True) -> np.ndarray:
        """Samples ``start`` to ``start + count``."""
        rng = np.random.default_rng((self.seed, start))
        if noise:
            sigma = math.sqrt(NOISE_DENSITY * self.rate_hz / 2)
            samples = (rng.normal(0.0, sigma, count) + 1j * rng.normal(0.0, sigma, count)).astype(np.complex64)
        else:
            samples = np.zeros(count, np.complex64)
        for index, each in enumerate(self.transmissions):
            low, high = each.start, each.end(self.rate_hz)
            if high <= start or low >= start + count:
                continue
            if index not in self._cache:
                if len(self._cache) > 4:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[index] = each.samples(self.rate_hz)
            wave = self._cache[index]
            first, last = max(low, start), min(high, start + count)
            samples[first - start:last - start] += wave[first - low:last - low]
        return samples


def call_sign(rng: np.random.Generator) -> str:
    """A fictitious call sign: Q, a letter, a digit and two or three letters."""
    letters = "".join(rng.choice(list(LETTERS), int(rng.integers(2, 4))))
    return f"Q{rng.choice(list(LETTERS))}{int(rng.integers(10))}{letters}"


def information(rng: np.random.Generator) -> bytes:
    """An information field of APRS's look, from 20 to 100 bytes: a
    position far out at sea and a comment."""
    latitude = f"{int(rng.integers(10, 40)):02d}{rng.uniform(0, 59.99):05.2f}S"
    longitude = f"{int(rng.integers(100, 140)):03d}{rng.uniform(0, 59.99):05.2f}W"
    comment = "".join(rng.choice(list(LETTERS + "0123456789 "), int(rng.integers(0, 80))))
    return f"!{latitude}/{longitude}-{comment}".encode("ascii")


def packet(rng: np.random.Generator) -> bytes:
    """A frame of a fictitious station, to APRS's generic destination,
    through no digipeater, one or two."""
    source = f"{call_sign(rng)}-{int(rng.integers(16))}"
    path = [["WIDE1-1"], ["WIDE1-1", "WIDE2-1"], [f"{call_sign(rng)}*", "WIDE2-1"], []][int(rng.integers(4))]
    return frame("APRS", source, information(rng), path)


def traffic(rate_hz: float, count: int, seed: int, levels: Sequence[float] = LEVELS_DB,
            twists: Sequence[float] = TWISTS_DB, offset_hz: float = OFFSET_HZ, at_offset: bool = False) -> Scene:
    """``count`` packets one after another, each level and twist in turn,
    a quiet gap drawn before each; the carriers drawn within ``offset_hz``
    of the centre, or at it exactly, on either side, with ``at_offset``."""
    rng = np.random.default_rng(seed)
    transmissions = []
    start = 0
    for number in range(count):
        start += round(rng.uniform(*GAP_S) * rate_hz)
        offset = (offset_hz * (1 if rng.random() < 0.5 else -1) if at_offset
                  else rng.uniform(-offset_hz, offset_hz))
        each = Transmission(packet(rng), start, levels[number % len(levels)], offset,
                            twists[(number // len(levels)) % len(twists)], rng.uniform(0, 1 / rate_hz))
        transmissions.append(each)
        start = each.end(rate_hz)
    return Scene(rate_hz, transmissions, seed, start + round(GAP_S[1] * rate_hz))


# APRS's information fields, as stations write them.


def base91(value: int, width: int) -> str:
    """``value`` in ``width`` base-91 characters, the most significant first."""
    characters = []
    for _ in range(width):
        value, digit = divmod(value, 91)
        characters.append(chr(33 + digit))
    if value:
        raise ValueError("too large for its width")
    return "".join(reversed(characters))


def _degrees_minutes(value: float, degree_digits: int) -> str:
    """``DDMM.hh`` or ``DDDMM.hh``, the minutes to the hundredth."""
    hundredths = round(abs(value) * 6000)
    degrees, hundredths = divmod(hundredths, 6000)
    return f"{degrees:0{degree_digits}d}{hundredths // 100:02d}.{hundredths % 100:02d}"


def uncompressed(latitude: float, longitude: float, symbol: str = "/>", ambiguity: int = 0) -> str:
    """A position as ``DDMM.hhN/DDDMM.hhW>``, its last ``ambiguity``
    digits of each written as spaces."""
    lat = _degrees_minutes(latitude, 2) + ("N" if latitude >= 0 else "S")
    lon = _degrees_minutes(longitude, 3) + ("E" if longitude >= 0 else "W")
    for _ in range(ambiguity):      # the last digits, the point skipped
        lat = _blank_last_digit(lat)
        lon = _blank_last_digit(lon)
    return f"{lat}{symbol[0]}{lon}{symbol[1]}"


def _blank_last_digit(text: str) -> str:
    index = max(position for position, character in enumerate(text) if character.isdigit())
    return text[:index] + " " + text[index + 1:]


def compressed(latitude: float, longitude: float, symbol: str = "/>", course_deg: float | None = None,
               speed_kt: float | None = None, altitude_ft: float | None = None) -> str:
    """A compressed position: the table, YYYY and XXXX in base 91, the
    code, then the course and speed, or the altitude from a GGA sentence,
    or neither."""
    y = base91(round(380926 * (90 - latitude)), 4)
    x = base91(round(190463 * (180 + longitude)), 4)
    if altitude_ft is not None:
        cs = base91(round(math.log(altitude_ft) / math.log(1.002)), 2)
        kind = chr(33 + 0b00110010)         # current fix, a GGA sentence, software
    elif course_deg is not None and speed_kt is not None:
        cs = chr(33 + round(course_deg / 4) % 90) + chr(33 + round(math.log(speed_kt + 1) / math.log(1.08)))
        kind = chr(33 + 0b00111010)         # current fix, an RMC sentence, software
    else:
        cs, kind = "  ", " "
    return f"{symbol[0]}{y}{x}{symbol[1]}{cs}{kind}"


MIC_E_MESSAGES = {"Off duty": 7, "En route": 6, "In service": 5, "Returning": 4, "Committed": 3, "Special": 2,
                  "Priority": 1, "Emergency": 0}


def mic_e(latitude: float, longitude: float, speed_kt: int, course_deg: int, symbol: str = "/>",
          message: int = 7, custom: bool = False, status: str = "", altitude_m: int | None = None,
          ambiguity: int = 0) -> tuple[str, bytes]:
    """A Mic-E packet's destination and information field: the
    latitude's digits, the message's three bits, north, the longitude's
    offset and west in the destination; the longitude, speed, course and
    symbol in the information, each byte its value plus 28."""
    lat_hundredths = round(abs(latitude) * 6000)
    lat_degrees, lat_hundredths = divmod(lat_hundredths, 6000)
    digits = f"{lat_degrees:02d}{lat_hundredths:04d}"
    lon_hundredths = round(abs(longitude) * 6000)
    lon_degrees, lon_hundredths = divmod(lon_hundredths, 6000)
    minutes, hundredths = divmod(lon_hundredths, 100)
    # The degrees' byte and the offset: 0-9 as 90-99 with the offset, 10-99
    # as they are, 100-109 as 80-89 and 110-179 as 10-79 with the offset.
    if lon_degrees <= 9:
        d, offset = lon_degrees + 90, True
    elif lon_degrees <= 99:
        d, offset = lon_degrees, False
    elif lon_degrees <= 109:
        d, offset = lon_degrees - 20, True
    else:
        d, offset = lon_degrees - 100, True
    bits = ((message >> 2) & 1, (message >> 1) & 1, message & 1)
    destination = ""
    for index, digit in enumerate(digits):
        value = int(digit)
        blank = index >= 6 - ambiguity
        if index < 3:
            set_ = bits[index]
            if blank:
                character = ("K" if custom else "Z") if set_ else "L"
            else:
                character = chr((ord("A") if custom else ord("P")) + value) if set_ else digit
        else:
            set_ = (latitude >= 0, offset, longitude < 0)[index - 3]
            character = ("Z" if set_ else "L") if blank else (chr(ord("P") + value) if set_ else digit)
        destination += character
    m = minutes if minutes >= 10 else minutes + 60
    sp, dc, se = speed_kt // 10 + 80, (speed_kt % 10) * 10 + course_deg // 100 + 4, course_deg % 100
    information = bytes([ord("`"), d + 28, m + 28, hundredths + 28, sp + 28, dc + 28, se + 28,
                         ord(symbol[1]), ord(symbol[0])])
    text = status
    if altitude_m is not None:
        text = base91(altitude_m + 10000, 3) + "}" + text
    return destination, information + text.encode("latin-1")


def weather(direction_deg: int, speed_mph: int, gust_mph: int, temperature_f: int, rain_hour: int,
            humidity: int, pressure_tenths: int) -> str:
    """The weather's fields after the wind: gust, temperature, rain in the
    hour, humidity (00 for 100%) and pressure."""
    return (f"{direction_deg:03d}/{speed_mph:03d}g{gust_mph:03d}t{temperature_f:03d}r{rain_hour:03d}"
            f"h{humidity % 100:02d}b{pressure_tenths:05d}")


def stations() -> list[tuple[str, str, bytes, tuple[str, ...]]]:
    """A few fictitious stations' packets far out at sea, each its source,
    destination, information and path: a mobile with Mic-E, a fixed
    station, a weather station, telemetry with its names, an object that
    is then killed, and a message."""
    destination, information = mic_e(-31.5, -121.25, 42, 270, "/>", message=6, status=">Mobile")
    buoy = uncompressed(-30.5, -120.0, "\\N")        # a backslash: kept out of the f-strings for Python 3.11
    return [
        ("QX0MOB-9", destination, information, ("WIDE1-1",)),
        ("QX0HOM", "APRS", f"!{uncompressed(-30.25, -120.5, '/-')}Fixed station".encode(), ()),
        ("QX0WX", "APRS", f"!{uncompressed(-30.75, -119.75, '/_')}{weather(180, 10, 15, 68, 2, 80, 10132)}".encode(),
         ("WIDE2-1",)),
        ("QX0TLM", "APRS", b":QX0TLM   :PARM.Battery,Temp", ()),
        ("QX0TLM", "APRS", b":QX0TLM   :UNIT.V,C", ()),
        ("QX0TLM", "APRS", b":QX0TLM   :EQNS.0,0.1,0,0,1,-40", ()),
        ("QX0TLM", "APRS", b"T#001,132,62,0,0,0,00000000", ()),
        ("QX0HOM", "APRS", f";BUOY 1   *010000z{buoy}Drifting".encode(), ()),
        ("QX0HOM", "APRS", f";BUOY 1   _010000z{buoy}".encode(), ()),
        ("QX0MOB-9", "APRS", b":QX0HOM   :Hello{7", ("WIDE1-1",)),
    ]


class Beacons:
    """Packets sent one after another, one every ``interval_s`` from time
    0, round and round, at ``level_db`` of C/N, as FM of 3 kHz' peak
    deviation, as the fake rtl_tcp's ``sky`` takes them (tests/fakes.py):
    their ``samples`` alone for a span of time, at a rate and a carrier
    offset, over a noise whose RMS the caller gives."""

    def __init__(self, frames: Sequence[bytes], interval_s: float = 0.8, level_db: float = 20.0) -> None:
        self._frames = list(frames)
        self._interval_s = interval_s
        self._level_db = level_db
        self._made: dict[tuple[int, float, float], np.ndarray] = {}     # each frame's unit wave, the latest few

    def _wave(self, index: int, rate_hz: float, offset_hz: float) -> np.ndarray:
        key = (index, rate_hz, offset_hz)
        if key not in self._made:
            if len(self._made) > 4:
                self._made.clear()
            audio = afsk(tones(hdlc_bits(self._frames[index])), rate_hz)
            phase = 2 * math.pi * np.cumsum(offset_hz + DEVIATION_HZ * audio) / rate_hz
            self._made[key] = np.exp(1j * phase).astype(np.complex64)
        return self._made[key]

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        out = np.zeros(count, np.complex64)
        density = noise_rms ** 2 / rate_hz
        amplitude = math.sqrt(10 ** (self._level_db / 10) * density * NOISE_BANDWIDTH_HZ)
        end_s = start_s + count / rate_hz
        for number in range(max(0, math.floor(start_s / self._interval_s) - 1),
                            math.floor(end_s / self._interval_s) + 1):
            wave = self._wave(number % len(self._frames), rate_hz, offset_hz)
            first = round((number * self._interval_s - start_s) * rate_hz)
            begin, end = max(first, 0), min(first + len(wave), count)
            if begin < end:
                out[begin:end] += amplitude * wave[begin - first:end - first]
        return out
