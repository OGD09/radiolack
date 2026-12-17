"""Mode S frames made from known content, as a receiver's samples, for the
tests and tools/measure_plugins.py (docs/design/plugins.md, Tests): frames
of fictitious aircraft, their addresses drawn at random, never a recording.

``parity`` computes a frame's parity by long division, bit after bit,
apart from the decoder's tables (radiolack/plugins/mode_s.py), so that the
tests compare two computations; the generator is written here from its
exponents. ``extended_squitter``, ``all_call_reply`` and
``surveillance_reply`` build frames; ``Scene`` lays frames over white
noise at a sample rate, each pulse integrated over each sample (a receiver
whose band is its sample rate), with each frame's phase and frequency
offset; ``busy_sky`` draws a scene's frames, arriving at random.

ADS-B's messages, the 56 bits that an extended squitter carries, are
written here from DO-260B's layouts, apart from the plugin's decoding
(radiolack/plugins/adsb.py), by other means where there are two:
``identification``, ``airborne_position`` with its altitude, in 25 ft
steps or in Gillham's code, and its position in CPR, whose zones come
from their defining formula where the plugin reads them from a table of
their edges, ``surface_position`` with its movement, quantized from
the table's bands, its track and its position in surface CPR, whose
zones divide 90 degrees where the airborne ones divide 360,
``ground_velocity`` and ``air_velocity``. ``Flight`` is a fictitious
aircraft flying straight and level or climbing, or moving on the ground,
and ``Traffic`` the frames that a few of them send, at the rates an
aircraft sends them, as a scene or as samples for any span of time.

It imports only NumPy, so that the measure can load it from its file
without the tests' package.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

GENERATOR_EXPONENTS = (24, 23, 22, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 10, 3, 0)
GENERATOR = sum(1 << exponent for exponent in GENERATOR_EXPONENTS)
PREAMBLE_CHIPS = (1, 0, 1, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0)    # half microseconds
CHIP_S = 0.5e-6
LONGEST_S = (len(PREAMBLE_CHIPS) + 2 * 112) * CHIP_S
NOISE_RMS = 10 ** (-30 / 20)        # the noise's power at -30 dBFS: a frame 30 dB above it reaches full scale

# A busy sky: frames of each kind, as shares of all, the surveillance
# replies those that the spike's decoder sets aside; levels over the noise.
KINDS = (("extended squitter", 0.45), ("extended squitter, DF 18", 0.05), ("all-call reply", 0.25),
         ("surveillance reply", 0.25))
LEVELS_DB = (6.0, 9.0, 12.0, 15.0, 20.0, 30.0)
AIRCRAFT = 200
OFFSET_HZ = 200_000.0           # the transmitters' frequencies, around the receiver's


def parity(message: bytes) -> int:
    """The remainder of ``message`` followed by 24 zeros, divided by the
    generator, bit after bit."""
    register = 0
    for byte in message + bytes(3):
        for shift in range(7, -1, -1):
            register = (register << 1) | ((byte >> shift) & 1)
            if register >> 24:
                register ^= GENERATOR
    return register


def extended_squitter(address: int, message: bytes, downlink_format: int = 17, capability: int = 5) -> bytes:
    """DF 17, or 18, with its 56 bits of message, and its parity."""
    if len(message) != 7:
        raise ValueError("an extended squitter's message has 7 bytes")
    head = bytes([downlink_format << 3 | capability]) + address.to_bytes(3, "big") + message
    return head + parity(head).to_bytes(3, "big")


CPR_BITS = 17
CPR_ZONES = 15                  # NZ: the latitude zones between the equator and a pole


def _bits(*fields: tuple[int, int]) -> int:
    """Fields, each a value and its width in bits, the first leftmost."""
    word = 0
    for value, width in fields:
        if not 0 <= value < 1 << width:
            raise ValueError(f"{value} does not fit in {width} bits")
        word = word << width | value
    return word


def _message(word: int) -> bytes:
    return word.to_bytes(7, "big")


def character_code(character: str) -> int:
    """A call sign's character in ICAO's six-bit code: a letter from 1, a
    digit as in ASCII, a space 32."""
    if "A" <= character <= "Z":
        return ord(character) - ord("A") + 1
    if "0" <= character <= "9" or character == " ":
        return ord(character)
    raise ValueError(f"no call sign character {character!r}")


def identification(callsign: str, category: int = 3, type_code: int = 4) -> bytes:
    """Type codes 1 to 4: the aircraft's category and its call sign, eight
    characters, padded with spaces."""
    if len(callsign) > 8:
        raise ValueError("a call sign has eight characters at most")
    word = _bits((type_code, 5), (category, 3))
    for character in callsign.ljust(8):
        word = word << 6 | character_code(character)
    return _message(word)


def altitude_q(altitude_ft: int) -> int:
    """The 12 bits of an altitude in 25 ft steps from -1,000 ft: the step's
    11 bits around the Q bit, set, the eighth from the left."""
    steps, rest = divmod(altitude_ft + 1000, 25)
    if rest or not 0 <= steps < 1 << 11:
        raise ValueError(f"{altitude_ft} ft is no 25 ft step from -1000 to 50175 ft")
    return (steps >> 4) << 5 | 1 << 4 | steps & 0xF


GRAY_HUNDREDS = {1: 0b001, 2: 0b011, 3: 0b010, 4: 0b110, 5: 0b100}     # C1 C2 C4


def altitude_gillham(altitude_ft: int) -> int:
    """The 12 bits of an altitude in Gillham's code, in 100 ft steps from
    -1,200 ft, the Q bit clear: C1 A1 C2 A2 C4 A4 B1 Q B2 D2 B4 D4, the
    500 ft steps in a reflected binary code over D2 D4 A1 A2 A4 B1 B2 B4,
    the 100 ft steps within them in C1 C2 C4, counted down in odd 500 ft
    steps."""
    if altitude_ft % 100 or not -1200 <= altitude_ft <= 126_700:
        raise ValueError(f"{altitude_ft} ft is no 100 ft step from -1200 to 126700 ft")
    fives, hundreds = divmod(altitude_ft + 1200, 500)
    hundreds = hundreds // 100 + 1
    if fives % 2:
        hundreds = 6 - hundreds
    gray = fives ^ fives >> 1
    d2, d4, a1, a2, a4, b1, b2, b4 = ((gray >> shift) & 1 for shift in range(7, -1, -1))
    c1, c2, c4 = ((GRAY_HUNDREDS[hundreds] >> shift) & 1 for shift in (2, 1, 0))
    return _bits(*((bit, 1) for bit in (c1, a1, c2, a2, c4, a4, b1, 0, b2, d2, b4, d4)))


def longitude_zones(latitude: float) -> int:
    """NL: the longitude zones at a latitude, from their defining formula."""
    if latitude == 0:
        return 59
    if abs(latitude) == 87:
        return 2
    if abs(latitude) > 87:
        return 1
    ratio = (1 - math.cos(math.pi / (2 * CPR_ZONES))) / math.cos(math.pi * latitude / 180) ** 2
    return math.floor(2 * math.pi / math.acos(1 - ratio))


def cpr(latitude: float, longitude: float, odd: bool, surface: bool = False) -> tuple[int, int]:
    """A position's CPR latitude and longitude, 17 bits each, in the even or
    the odd format; on the surface, the zones divide 90 degrees rather than
    360."""
    scale = 1 << CPR_BITS
    span = 90 if surface else 360
    lat_size = span / (4 * CPR_ZONES - odd)
    lat = math.floor(scale * (latitude % lat_size) / lat_size + 0.5)
    rounded = lat_size * (math.floor(latitude / lat_size) + lat / scale)
    lon_size = span / max(longitude_zones(rounded) - odd, 1)
    lon = math.floor(scale * (longitude % lon_size) / lon_size + 0.5)
    return lat % scale, lon % scale


def airborne_position(latitude: float, longitude: float, altitude_ft: int, odd: bool, type_code: int = 11,
                      gillham: bool = False) -> bytes:
    """Type codes 9 to 18: the barometric altitude, and the position in
    CPR, even or odd."""
    altitude = altitude_gillham(altitude_ft) if gillham else altitude_q(altitude_ft)
    lat, lon = cpr(latitude, longitude, odd)
    return _message(_bits((type_code, 5), (0, 2), (0, 1), (altitude, 12), (0, 1), (int(odd), 1),
                          (lat, CPR_BITS), (lon, CPR_BITS)))


def no_position(altitude_ft: int | None) -> bytes:
    """Type code 0: no position, the barometric altitude alone, or none."""
    altitude = 0 if altitude_ft is None else altitude_q(altitude_ft)
    return _message(_bits((0, 5), (0, 2), (0, 1), (altitude, 12), (0, 1), (0, 1), (0, CPR_BITS), (0, CPR_BITS)))


# The surface movement's quantization, as DO-260B's table gives it: each
# band's lowest speed in knots, its step and its first code; slower than
# 0.125 kt is code 1, stopped, and 175 kt or more code 124.
MOVEMENT_TABLE = ((0.125, 0.125, 2), (1.0, 0.25, 9), (2.0, 0.5, 13), (15.0, 1.0, 39), (70.0, 2.0, 94),
                  (100.0, 5.0, 109))
MOVEMENT_FASTEST_KT = 175.0


def movement(speed_kt: float | None) -> int:
    """A speed over the ground as the surface position's 7 bits of
    movement: 0 for none, 1 stopped, the code whose band holds it below
    175 kt, 124 at or above."""
    if speed_kt is None:
        return 0
    if speed_kt >= MOVEMENT_FASTEST_KT:
        return 124
    code = 1
    for lowest, step, first in MOVEMENT_TABLE:
        if speed_kt >= lowest:
            code = first + math.floor((speed_kt - lowest) / step)
    return code


def surface_position(latitude: float, longitude: float, odd: bool, speed_kt: float | None = None,
                     track_deg: float | None = None, type_code: int = 7) -> bytes:
    """Type codes 5 to 8: the movement, the track over the ground, in
    360/128 degree steps, with its status bit set when given, and the
    position in surface CPR, even or odd."""
    if not 5 <= type_code <= 8:
        raise ValueError("a surface position's type code is 5 to 8")
    track = 0 if track_deg is None else round(track_deg % 360 * 128 / 360) % 128
    lat, lon = cpr(latitude, longitude, odd, surface=True)
    return _message(_bits((type_code, 5), (movement(speed_kt), 7), (int(track_deg is not None), 1), (track, 7),
                          (0, 1), (int(odd), 1), (lat, CPR_BITS), (lon, CPR_BITS)))


def _vertical(vertical_fpm: int) -> tuple[int, int]:
    """The vertical rate's sign and its 9 bits, in 64 ft/min steps from 1,
    0 for none."""
    if vertical_fpm % 64 or abs(vertical_fpm) > 510 * 64:
        raise ValueError(f"{vertical_fpm} ft/min is no 64 ft/min step")
    return int(vertical_fpm < 0), abs(vertical_fpm) // 64 + 1


def ground_velocity(east_kt: int, north_kt: int, vertical_fpm: int, supersonic: bool = False) -> bytes:
    """Type code 19, subtypes 1 and 2: the velocity over the ground, east
    and north, in knots (4 kt steps when supersonic), and the vertical
    rate."""
    unit = 4 if supersonic else 1
    if east_kt % unit or north_kt % unit or max(abs(east_kt), abs(north_kt)) // unit > 1022:
        raise ValueError("a velocity out of its range or steps")
    down, rate = _vertical(vertical_fpm)
    return _message(_bits((19, 5), (2 if supersonic else 1, 3), (0, 1), (0, 1), (0, 3),
                          (int(east_kt < 0), 1), (abs(east_kt) // unit + 1, 10),
                          (int(north_kt < 0), 1), (abs(north_kt) // unit + 1, 10),
                          (1, 1), (down, 1), (rate, 9), (0, 2), (0, 1), (0, 7)))


def air_velocity(heading_deg: float, airspeed_kt: int, vertical_fpm: int, true_airspeed: bool = False,
                 supersonic: bool = False) -> bytes:
    """Type code 19, subtypes 3 and 4: the heading, in 360/1024 degree
    steps, and the indicated or true airspeed, in knots (4 kt steps when
    supersonic), and the vertical rate."""
    unit = 4 if supersonic else 1
    if airspeed_kt % unit or not 0 <= airspeed_kt // unit <= 1022:
        raise ValueError("an airspeed out of its range or steps")
    heading = round(heading_deg % 360 * 1024 / 360) % 1024
    down, rate = _vertical(vertical_fpm)
    return _message(_bits((19, 5), (4 if supersonic else 3, 3), (0, 1), (0, 1), (0, 3),
                          (1, 1), (heading, 10), (int(true_airspeed), 1), (airspeed_kt // unit + 1, 10),
                          (0, 1), (down, 1), (rate, 9), (0, 2), (0, 1), (0, 7)))


@dataclass(frozen=True)
class Flight:
    """A fictitious aircraft: its address, call sign, where it is at time
    0, its altitude, its velocity over the ground and its vertical rate,
    and its frames' level over the noise. It sends DF 17, or DF 18 with
    ``df18`` (CF 0: an ICAO address). Its emitter category is the
    identification's type code and category bits: A3, large, by default.
    On the ``ground``, its altitude and vertical rate unused, it sends
    surface positions, its speed and track over the ground with them,
    and no velocity, its DF 17 with capability 4, on the ground."""

    address: int
    callsign: str
    latitude: float
    longitude: float
    altitude_ft: int
    east_kt: int
    north_kt: int
    vertical_fpm: int = 0
    level_db: float = 25.0
    df18: bool = False
    category: tuple[int, int] = (4, 3)
    ground: bool = False

    def position(self, time_s: float) -> tuple[float, float]:
        """Where it is ``time_s`` from time 0, flying straight: a knot is
        a minute of latitude an hour."""
        latitude = self.latitude + self.north_kt * time_s / 3600 / 60
        longitude = self.longitude + self.east_kt * time_s / 3600 / 60 / math.cos(math.radians(self.latitude))
        return latitude, (longitude + 180) % 360 - 180

    def altitude(self, time_s: float) -> int:
        """Its altitude at ``time_s``, to 25 ft."""
        return int(round((self.altitude_ft + self.vertical_fpm * time_s / 60) / 25) * 25)


# What an aircraft sends, as (what, period in seconds, first at): its
# position twice a second, even then odd, its velocity twice a second, its
# identification every five seconds, an acquisition squitter every second.
SCHEDULE = (("position", 0.5, 0.0), ("velocity", 0.5, 0.25), ("identification", 5.0, 0.1),
            ("all-call", 1.0, 0.4))


class Traffic:
    """The frames that ``flights`` send from time 0, each flight's
    schedule shifted by a part of a second of its own."""

    def __init__(self, flights: Sequence[Flight]) -> None:
        self.flights = tuple(flights)

    def frames(self, start_s: float, end_s: float) -> list[tuple[float, Flight, bytes]]:
        """The frames that start from ``start_s`` to before ``end_s``: when,
        from whom and their bytes, in time order."""
        frames = []
        for index, flight in enumerate(self.flights):
            shift = 0.037 * index
            for what, period, first in SCHEDULE:
                count = math.ceil((start_s - first - shift) / period)
                while (at := first + shift + max(count, 0) * period) < end_s:
                    count = max(count, 0) + 1
                    if at >= start_s and not (flight.ground and what == "velocity"):
                        frames.append((at, flight, self._frame(flight, what, at, round((at - first - shift) / period))))
        frames.sort(key=lambda frame: frame[0])
        return frames

    @staticmethod
    def _frame(flight: Flight, what: str, at: float, number: int) -> bytes:
        downlink_format = 18 if flight.df18 else 17
        capability = 0 if flight.df18 else 4 if flight.ground else 5
        if what == "all-call":
            return all_call_reply(flight.address, 4 if flight.ground else 5)
        if what == "position":
            latitude, longitude = flight.position(at)
            if flight.ground:
                speed_kt = math.hypot(flight.east_kt, flight.north_kt)
                track_deg = math.degrees(math.atan2(flight.east_kt, flight.north_kt)) if speed_kt else None
                message = surface_position(latitude, longitude, bool(number % 2), speed_kt, track_deg)
            else:
                message = airborne_position(latitude, longitude, flight.altitude(at), odd=bool(number % 2))
        elif what == "velocity":
            message = ground_velocity(flight.east_kt, flight.north_kt, flight.vertical_fpm)
        else:
            type_code, category = flight.category
            message = identification(flight.callsign, category, type_code)
        return extended_squitter(flight.address, message, downlink_format, capability)

    def scene(self, rate_hz: float, seconds: float, seed: int) -> Scene:
        """The frames of the first ``seconds``, over the scene's noise."""
        return Scene(rate_hz, [Sent(at * rate_hz, data, flight.level_db) for at, flight, data
                               in self.frames(0.0, seconds - LONGEST_S)], seed)

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        """The frames' samples alone, without noise, for ``count`` samples
        from ``start_s``, their carrier ``offset_hz`` from the receiver's
        centre; their levels over ``noise_rms``."""
        samples = np.zeros(count, dtype=np.complex64)
        for at, flight, data in self.frames(start_s - LONGEST_S, start_s + count / rate_hz):
            sent = Sent((at - start_s) * rate_hz, data, flight.level_db, offset_hz=offset_hz)
            first, wave = waveform(sent, rate_hz, noise_rms)
            begin, end = max(first, 0), min(first + wave.size, count)
            if begin < end:
                samples[begin:end] += wave[begin - first:end - first]
        return samples


def all_call_reply(address: int, capability: int = 5) -> bytes:
    """DF 11, as an acquisition squitter: its parity with no
    interrogator's code."""
    head = bytes([11 << 3 | capability]) + address.to_bytes(3, "big")
    return head + parity(head).to_bytes(3, "big")


def surveillance_reply(downlink_format: int, address: int, body: bytes) -> bytes:
    """DF 4 or 5 (3 bytes of body), 20 or 21 (10), the address overlaid on
    the parity."""
    if len(body) != (10 if downlink_format >= 16 else 3):
        raise ValueError(f"DF {downlink_format} takes {10 if downlink_format >= 16 else 3} bytes of body")
    head = bytes([downlink_format << 3]) + body
    return head + (parity(head) ^ address).to_bytes(3, "big")


@dataclass(frozen=True)
class Sent:
    """A frame of a scene: where it starts, in samples from the scene's
    first; its bytes; its pulses' power over the noise's, in dB; its
    carrier's phase and its frequency from the receiver's."""

    start: float
    data: bytes
    level_db: float
    phase: float = 0.0
    offset_hz: float = 0.0

    @property
    def downlink_format(self) -> int:
        return self.data[0] >> 3

    def duration(self, rate_hz: float) -> float:
        """Its length in samples, preamble included."""
        return (len(PREAMBLE_CHIPS) + 16 * len(self.data)) * CHIP_S * rate_hz


def keyed(chips: Sequence[int], start: float, rate_hz: float, amplitude: float, phase: float = 0.0,
          offset_hz: float = 0.0) -> tuple[int, np.ndarray]:
    """A carrier keyed by ``chips``, half microseconds on (1) or off (0),
    from ``start``, in samples, without noise, and the index of its first
    sample: each sample is the signal averaged over the sample's time."""
    chips = np.asarray(chips)
    chip = CHIP_S * rate_hz             # a chip's length, in samples
    first = math.floor(start)
    stop = math.ceil(start + chips.size * chip)
    position = np.clip((np.arange(first, stop + 1) - start) / chip, 0.0, chips.size)
    whole = np.minimum(position.astype(np.intp), chips.size - 1)
    before = np.concatenate(([0], np.cumsum(chips)))         # the chips on before each chip
    on = (before[whole] + chips[whole] * (position - whole)) * chip
    middle = (np.arange(first, stop) + 0.5 - start) / rate_hz
    carrier = np.exp(1j * (phase + 2 * np.pi * offset_hz * middle))
    return first, (amplitude * np.diff(on) * carrier).astype(np.complex64)


def amplitude(level_db: float, noise_rms: float = NOISE_RMS) -> float:
    """The pulses' amplitude ``level_db`` above the noise."""
    return noise_rms * 10 ** (level_db / 20)


def waveform(sent: Sent, rate_hz: float, noise_rms: float = NOISE_RMS) -> tuple[int, np.ndarray]:
    """A frame's samples without noise, and the index of the first."""
    bits = np.unpackbits(np.frombuffer(sent.data, dtype=np.uint8))
    chips = np.concatenate((PREAMBLE_CHIPS, np.column_stack((bits, 1 - bits)).ravel()))
    return keyed(chips, sent.start, rate_hz, amplitude(sent.level_db, noise_rms), sent.phase, sent.offset_hz)


class Scene:
    """Frames over white noise, as a receiver's samples; any block can be
    made on its own, the same for a seed."""

    def __init__(self, rate_hz: float, frames: Sequence[Sent], seed: int, noise_rms: float = NOISE_RMS) -> None:
        self.rate_hz = rate_hz
        self.frames = sorted(frames, key=lambda sent: sent.start)
        self.seed = seed
        self.noise_rms = noise_rms
        self._starts = [sent.start for sent in self.frames]
        self._longest = LONGEST_S * rate_hz + 1

    def block(self, start: int, count: int) -> np.ndarray:
        rng = np.random.default_rng((self.seed, start))
        noise = rng.standard_normal((2, count), dtype=np.float32) * np.float32(self.noise_rms / math.sqrt(2))
        samples = np.empty(count, dtype=np.complex64)
        samples.real, samples.imag = noise
        low = bisect.bisect_left(self._starts, start - self._longest)
        high = bisect.bisect_left(self._starts, start + count)
        for sent in self.frames[low:high]:
            first, wave = waveform(sent, self.rate_hz, self.noise_rms)
            begin, end = max(first, start), min(first + wave.size, start + count)
            if begin < end:
                samples[begin - start:end - start] += wave[begin - first:end - first]
        return samples


def busy_sky(rate_hz: float, seconds: float, frames_per_s: float, seed: int,
             levels_db: Sequence[float] = LEVELS_DB) -> Scene:
    """A scene of ``seconds``, its frames arriving at random,
    ``frames_per_s`` of them a second on average, overlapping as they come,
    of the kinds and levels drawn in their shares, from fictitious
    aircraft; none starts in the last two frames' lengths, which a decoder
    may still hold at the end."""
    rng = np.random.default_rng(seed)
    end = seconds * rate_hz - 2 * LONGEST_S * rate_hz
    count = rng.poisson(frames_per_s * seconds) if end > 0 else 0
    starts = np.sort(rng.uniform(0.0, max(end, 0.0), count))
    addresses = rng.choice((1 << 24) - 1, AIRCRAFT, replace=False) + 1
    kinds = rng.choice(len(KINDS), count, p=[share for _, share in KINDS])
    frames = []
    for start, kind in zip(starts, kinds):
        address = int(rng.choice(addresses))
        name = KINDS[kind][0]
        if name.startswith("extended squitter"):
            data = extended_squitter(address, rng.bytes(7), 18 if "18" in name else 17)
        elif name == "all-call reply":
            data = all_call_reply(address)
        else:
            downlink_format = int(rng.choice((4, 5, 20, 21)))
            data = surveillance_reply(downlink_format, address, rng.bytes(10 if downlink_format >= 16 else 3))
        frames.append(Sent(float(start), data, float(rng.choice(levels_db)), float(rng.uniform(0, 2 * np.pi)),
                           float(rng.uniform(-OFFSET_HZ, OFFSET_HZ))))
    return Scene(rate_hz, frames, seed)
