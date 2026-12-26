"""LoRa frames made from known payloads, as a transmitter's chip would send
them, for the tests and tools/measure_plugins.py (docs/design/plugins.md,
LoRa's tests): fictitious senders, call signs under the Q prefix, which no
country has, and positions far out at sea, never a recording.

Written apart from the decoder (radiolack/plugins/lora_coding.py and
lora_phy.py) and from gr-lora_sdr, whose code the decoder ports, from
J. Tapparel's "Complete reverse engineering of LoRa PHY" (EPFL, 2019) and
Semtech's SX1276 datasheet and AN1200.22, by other means where there are
two, so that the tests compare two computations: the whitening sequence
from a shift register, bit after bit, where the decoder holds a table;
the Hamming code by the report's generator matrix (its section 2.3.4) and
the header's checksum by its matrix (its equation 2.15), where the decoder
compares codewords and computes each bit; the interleaver by the report's
equation 2.4, one bit at a time; the CRC of 16 bits by long division.

``symbols`` gives a payload's symbols, each from 0 to 2^SF - 1: the header
in the first block, at a coding rate of 4/8 and SF - 2 bits a symbol, then
the payload, each byte's low nibble first, whitened, then its CRC, not
whitened. A symbol of fewer bits, the header's or the low data rate's,
takes multiples of 4, so that an error of a bin or two costs nothing.

``Transmission`` is one frame on the air: its preamble of plain up-chirps,
the sync word's two symbols, two down-chirps and a quarter, then its
symbols, each chirp's phase computed at every sample's time from its
formula, so that the sender's clock may be off by any part per million, its
carrier by the same crystal, and the samples taken at any rate.
``Scene`` lays transmissions over white noise block after block, each at
its SNR in its own bandwidth, as the datasheet gives the demodulator's
limits; ``alone``, ``busy`` and ``quiet`` make the measure's scenes, whose
payloads are LoRa APRS's packets (``packet``). ``Band`` sends ``band``'s
few frames round and round, LoRa APRS's of three stations and one of a
format that nobody knows beside them, as the fake rtl_tcp's ``sky`` takes
them.

It imports only NumPy, so that the measure can load it from its file
without the tests' package.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace

import numpy as np

BANDWIDTH_HZ = 125_000.0
SPREADING_FACTORS = (7, 8, 9, 10, 11, 12)
APRS_SYNC_WORD = 0x12
APRS_PREFIX = b"<\xff\x01"
CARRIER_HZ = 433_775_000.0
LOW_RATE_SYMBOL_S = 0.016               # symbols longer than this take the low data rate

# The report's section 2.3.4: d3 d2 d1 d0 times this gives d0 d1 d2 d3 p0 p1 p2 p3.
GENERATOR = ((0, 0, 0, 1, 0, 1, 1, 1),
             (0, 0, 1, 0, 1, 1, 0, 1),
             (0, 1, 0, 0, 1, 1, 1, 0),
             (1, 0, 0, 0, 1, 0, 1, 1))
# Its equation 2.15: the header's 12 bits, first to last, times this.
HEADER_CHECK = ((1, 1, 0, 0, 0), (1, 0, 1, 0, 0), (1, 0, 0, 1, 0), (1, 0, 0, 0, 1),
                (0, 1, 1, 0, 0), (0, 1, 0, 1, 0), (0, 1, 0, 0, 1), (0, 0, 1, 1, 0),
                (0, 0, 1, 0, 1), (0, 0, 0, 1, 1), (0, 0, 1, 1, 1), (0, 1, 0, 1, 1))


def low_rate(spreading: int, bandwidth_hz: float = BANDWIDTH_HZ) -> bool:
    """Whether a frame's payload takes the low data rate optimisation."""
    return 2 ** spreading / bandwidth_hz > LOW_RATE_SYMBOL_S


def whitening(count: int) -> list[int]:
    """The whitening sequence's first bytes, from a register of 8 bits that
    starts at ones and takes in, last, the parity of its bits 7, 5, 4 and 3."""
    register, sequence = 0xFF, []
    for _ in range(count):
        sequence.append(register)
        bit = (register >> 7 ^ register >> 5 ^ register >> 4 ^ register >> 3) & 1
        register = (register << 1 | bit) & 0xFF
    return sequence


def crc(payload: bytes) -> int:
    """The payload's CRC: the remainder of all but its last two bytes by
    x^16 + x^12 + x^5 + 1, those two XORed with it, the last one low."""
    if len(payload) < 2:
        raise ValueError("a payload of two bytes at least carries a CRC here")
    value = int.from_bytes(payload[:-2] + b"\0\0", "big")
    for shift in range(value.bit_length() - 17, -1, -1):
        if value >> (shift + 16) & 1:
            value ^= 0x11021 << shift
    return value ^ (payload[-2] << 8 | payload[-1])


def codeword(nibble: int, parity_bits: int) -> list[int]:
    """A nibble's codeword of 4 + ``parity_bits`` bits, d0 first."""
    data = [nibble >> bit & 1 for bit in (3, 2, 1, 0)]
    if parity_bits == 1:
        return [*data[::-1], sum(data) % 2]
    return [sum(d * row[column] for d, row in zip(data, GENERATOR)) % 2 for column in range(4 + parity_bits)]


def header(length: int, rate: int, with_crc: bool) -> list[int]:
    """The explicit header's five nibbles: the length, the coding rate and
    the CRC's flag, then the checksum."""
    fields = [length >> 4, length & 15, rate << 1 | with_crc]
    bits = [nibble >> bit & 1 for nibble in fields for bit in (3, 2, 1, 0)]
    check = [sum(b * row[column] for b, row in zip(bits, HEADER_CHECK)) % 2 for column in range(5)]
    return [*fields, check[0], int("".join(map(str, check[1:])), 2)]


def _block(nibbles: Sequence[int], spreading: int, parity_bits: int, reduced: bool) -> list[int]:
    """An interleaver's block: one symbol per bit of its codewords."""
    size = spreading - 2 if reduced else spreading
    words = [codeword(nibble, parity_bits) for nibble in nibbles]
    out = []
    for i in range(4 + parity_bits):
        value = 0
        for j in range(size):
            value = value << 1 | words[(i - (j + 1)) % size][i]
        number = 0                      # the number whose Gray code is ``value``
        while value:
            number ^= value
            value >>= 1
        out.append(((number * 4 if reduced else number) + 1) % 2 ** spreading)
    return out


def symbols(payload: bytes, spreading: int, *, rate: int = 1, with_crc: bool = True,
            low_data_rate: bool = False) -> list[int]:
    """The symbols of a frame, its header's block first."""
    if not 1 <= len(payload) <= 255:
        raise ValueError("a payload has 1 to 255 bytes")
    data = [byte ^ white for byte, white in zip(payload, whitening(len(payload)))]
    if with_crc:
        data += list(crc(payload).to_bytes(2, "little"))
    nibbles = header(len(payload), rate, with_crc)
    for byte in data:
        nibbles += [byte & 15, byte >> 4]
    first = spreading - 2
    out = _block(nibbles[:first] + [0] * (first - len(nibbles[:first])), spreading, 4, True)
    size = spreading - 2 if low_data_rate else spreading
    for start in range(first, len(nibbles), size):
        part = nibbles[start:start + size]
        out += _block(part + [0] * (size - len(part)), spreading, rate, low_data_rate)
    return out


def _chirp(chips: np.ndarray, symbol: np.ndarray, count: int) -> np.ndarray:
    """An up-chirp's phase in cycles at ``chips``, times from 0 to
    ``count`` chips after its start: its frequency starts at ``symbol``
    bins above the band's lower edge and folds at its upper edge."""
    phase = chips * chips / (2 * count) + (symbol / count - 0.5) * chips
    return phase - np.where(chips >= count - symbol, chips - (count - symbol), 0.0)


@dataclass(frozen=True)
class Transmission:
    """One frame: its payload and settings, its start in seconds, its
    carrier's offset from the channel's centre by its crystal's error,
    ``ppm``, of ``carrier_hz``, and ``shift_hz`` more, its SNR in its
    bandwidth; ``inverted`` for a gateway's, sent with I and Q swapped."""

    payload: bytes
    spreading: int
    start_s: float
    snr_db: float
    bandwidth_hz: float = BANDWIDTH_HZ
    rate: int = 1
    sync_word: int = APRS_SYNC_WORD
    preamble: int = 8
    with_crc: bool = True
    inverted: bool = False
    ppm: float = 0.0
    carrier_hz: float = CARRIER_HZ
    shift_hz: float = 0.0
    phase: float = 0.0
    values: tuple[int, ...] = field(init=False, repr=False, default=())

    def __post_init__(self) -> None:
        low = low_rate(self.spreading, self.bandwidth_hz)
        object.__setattr__(self, "values", tuple(symbols(
            self.payload, self.spreading, rate=self.rate, with_crc=self.with_crc, low_data_rate=low)))

    @property
    def symbol_s(self) -> float:
        """A symbol's length on the air, by the sender's clock."""
        return 2 ** self.spreading / self.bandwidth_hz / (1 + self.ppm * 1e-6)

    @property
    def seconds(self) -> float:
        return (self.preamble + 4.25 + len(self.values)) * self.symbol_s

    @property
    def end_s(self) -> float:
        return self.start_s + self.seconds

    @property
    def offset_hz(self) -> float:
        return self.ppm * 1e-6 * self.carrier_hz + self.shift_hz

    def samples(self, times_s: np.ndarray) -> np.ndarray:
        """Its samples of unit power at these times, zero outside it."""
        count = 2 ** self.spreading
        place = (times_s - self.start_s) / self.symbol_s
        on = (place >= 0) & (place < self.preamble + 4.25 + len(self.values))
        place = place[on]
        # The payload's symbols start after a quarter of a down-chirp.
        late = place >= self.preamble + 4.25
        place = np.where(late, place + 0.75, place)
        number = np.floor(place).astype(np.int64)
        chips = (place - number) * count
        sync = [(self.sync_word >> 4) * 8, (self.sync_word & 15) * 8]
        table = np.array([0] * self.preamble + sync + [0, 0, 0] + list(self.values))
        phase = _chirp(chips, table[number], count)
        down = ~late & (number >= self.preamble + 2)
        phase = np.where(down, -phase, phase)
        if self.inverted:
            phase = -phase
        phase = phase + self.offset_hz * (times_s[on] - self.start_s) + self.phase
        out = np.zeros(len(times_s), np.complex128)
        out[on] = np.exp(2j * np.pi * (phase % 1.0))
        return out


@dataclass(frozen=True)
class Scene:
    """Transmissions over white noise at ``rate_hz``, the noise's power 1
    over the whole of it, ``centres_hz`` each one's channel from the
    samples' centre, 0 for all by default."""

    transmissions: tuple[Transmission, ...]
    seconds: float
    seed: int
    rate_hz: float
    centres_hz: tuple[float, ...] = ()

    def blocks(self, size: int) -> Iterator[np.ndarray]:
        rng = np.random.default_rng(self.seed)
        count = round(self.seconds * self.rate_hz)
        centres = self.centres_hz or (0.0,) * len(self.transmissions)
        for first in range(0, count, size):
            length = min(size, count - first)
            block = (rng.standard_normal(length) + 1j * rng.standard_normal(length)) * math.sqrt(0.5)
            times = (first + np.arange(length)) / self.rate_hz
            for each, centre in zip(self.transmissions, centres):
                if each.start_s < times[-1] and each.end_s > times[0]:
                    level = math.sqrt(10 ** (each.snr_db / 10) * each.bandwidth_hz / self.rate_hz)
                    part = each.samples(times)
                    if centre:
                        part = part * np.exp(2j * np.pi * (centre * times % 1.0))
                    block += level * part
            yield block.astype(np.complex64)


SENDERS = ("Q0AAA-7", "Q1BCD-9", "Q2XYZ", "Q3LMN-10", "Q4PQR-5", "Q5STU-12")


def packet(rng: np.random.Generator, number: int) -> bytes:
    """A fictitious station's LoRa APRS packet, its position in the South
    Pacific, numbered so that no two are alike."""
    sender = SENDERS[int(rng.integers(len(SENDERS)))]
    south, west = 45 + rng.random() * 3, 120 + rng.random() * 5

    def degrees(value: float, width: int) -> str:
        whole = int(value)
        return f"{whole:0{width}d}{(value - whole) * 60:05.2f}"

    text = f"{sender}>APLRT1,WIDE1-1:!{degrees(south, 2)}S/{degrees(west, 3)}W>{number:05d}"
    return APRS_PREFIX + text.encode("ascii")


def _drawn(rng: np.random.Generator, number: int, spreading: int, start_s: float, snr_db: float,
           ppm: float) -> Transmission:
    return Transmission(packet(rng, number), spreading, start_s, snr_db, rate=int(rng.integers(1, 5)),
                        ppm=float(rng.choice((-ppm, ppm))), phase=float(rng.random()))


def alone(spreading: int, snr_db: float, count: int, seed: int, rate_hz: float, *, ppm: float = 10.0,
          rate: int | None = None, carrier_hz: float = CARRIER_HZ) -> Scene:
    """``count`` frames one after another at one spreading factor and SNR,
    their senders ``ppm`` off, above or below, the coding rate drawn unless
    given."""
    rng = np.random.default_rng(seed)
    sent, at = [], 0.0
    for number in range(count):
        gap = (2 + 4 * rng.random()) * 2 ** spreading / BANDWIDTH_HZ
        each = _drawn(rng, number, spreading, at + gap, snr_db, ppm)
        each = replace(each, carrier_hz=carrier_hz, rate=each.rate if rate is None else rate)
        sent.append(each)
        at = each.end_s
    return Scene(tuple(sent), at + 0.2 + 4 * 2 ** spreading / BANDWIDTH_HZ, seed, rate_hz)


def busy(seconds: float, seed: int, rate_hz: float, *, spreading: Sequence[int] = SPREADING_FACTORS,
         bandwidth_hz: float = BANDWIDTH_HZ, load: float = 0.5, carrier_hz: float = CARRIER_HZ) -> Scene:
    """A busy channel: frames that start at random, whatever the others do,
    at spreading factors drawn from ``spreading``, from 0 to 20 dB, ``load``
    of them on the air at once on average: senders that do not listen first
    get the most through at a half."""
    rng = np.random.default_rng(seed)
    sent, on_air = [], 0.0
    while True:
        drawn = _drawn(rng, len(sent), int(rng.choice(spreading)), 0.0, float(rng.uniform(0, 20)), 10.0 * rng.random())
        each = replace(drawn, bandwidth_hz=bandwidth_hz, carrier_hz=carrier_hz)
        on_air += each.seconds
        if on_air > load * seconds and sent:
            break
        sent.append(replace(each, start_s=float(rng.uniform(0, max(0.1, seconds - each.seconds - 0.2)))))
    return Scene(tuple(sorted(sent, key=lambda each: each.start_s)), seconds, seed, rate_hz)


def quiet(seconds: float, seed: int, rate_hz: float) -> Scene:
    """Noise alone."""
    return Scene((), seconds, seed, rate_hz)


BAND_HZ = CARRIER_HZ                # where the band's LoRa APRS stations send
BAND_RAW_SHIFT_HZ = 200_000.0       # and how far above them the frame of an unknown format
BAND_RAW = bytes(range(0x20, 0x2C))
BAND_GAP_S = 0.4


def band() -> list[Transmission]:
    """The band's frames, in the order sent: a car's position at SF 12, as
    most LoRa APRS stations send, a gateway's at SF 9, a buoy's weather,
    a message between two of them, and an unknown format's at SF 8, each
    from a crystal a few parts per million off."""
    texts = ((12, 1, -4.0, "Q0AAA-7>APLRT1,WIDE1-1:!4630.00S/12215.00W>088/036/A=000131"),
             (9, 1, 6.0, "Q3LMN-10>APLRG1:!4612.00SL12148.00W&LoRa iGate"),
             (10, 3, 3.0, "Q5STU-12>APLRT1:!4648.00S/12254.00W_220/004g005t057h50b10150"),
             (9, 1, 6.0, "Q3LMN-10>APLRG1::Q0AAA-7  :Calm sea{12"))
    sent = [Transmission(APRS_PREFIX + text.encode("ascii"), spreading, 0.0, 0.0, rate=rate, ppm=ppm)
            for spreading, rate, ppm, text in texts]
    return [*sent, Transmission(BAND_RAW, 8, 0.0, 0.0, rate=4, sync_word=0x57, ppm=2.0, shift_hz=BAND_RAW_SHIFT_HZ)]


# Meshtastic's packets of fictitious nodes, laid out from its firmware's facts apart from the plugin's reader
# (radiolack/plugins/meshtastic.py); AES from python3-cryptography, imported when a packet is encrypted, as the
# measure loads this file with NumPy alone.
MESH_HZ = 433_875_000.0
MESH_SYNC_WORD = 0x2B
MESH_ALL = 0xFFFFFFFF
MESH_KEY = bytes(range(0xA0, 0xB0))     # made up
MESH_PUBLISHED_KEY = bytes((0xD4, 0xF1, 0xBB, 0x3A, 0x20, 0x29, 0x07, 0x59, 0xF0, 0xBC, 0xFF, 0xAB, 0xCF, 0x4E, 0x69, 1))


def number_field(number: int, value: int) -> bytes:
    """A Protocol Buffers field of a whole number, a negative one on 64
    bits."""
    return _groups(number * 8) + _groups(value % (1 << 64))


def _groups(value: int) -> bytes:
    """A number by groups of seven bits, the lowest first."""
    out = []
    while value > 127:
        out.append(value % 128 + 128)
        value //= 128
    return bytes([*out, value])


def bytes_field(number: int, value: bytes) -> bytes:
    """A field of bytes, 127 at most, a text or a message within."""
    assert len(value) < 128
    return bytes([number * 8 + 2, len(value)]) + value


def fixed_field(number: int, value: int | float) -> bytes:
    """A field on 32 bits, a signed number or a float."""
    return bytes([number * 8 + 5]) + (value.to_bytes(4, "little", signed=True) if isinstance(value, int)
                                      else np.array([value], "<f4").tobytes())


def mesh_content(port: int, payload: bytes) -> bytes:
    """A packet's content in the clear: its port and its payload."""
    return number_field(1, port) + bytes_field(2, payload)


def mesh_position(latitude: float, longitude: float, altitude_m: int = 0, speed: int = 0, track: int = 0,
                  precision: int = 0) -> bytes:
    """A position; for a ``precision`` under 32 bits, the middle of the cell
    that keeps as many of each coordinate."""
    places = [round(latitude * 1e7), round(longitude * 1e7)]
    if 0 < precision < 32:
        size = 2 ** (32 - precision)
        places = [math.floor(place / size) * size + size // 2 for place in places]
    return (fixed_field(1, places[0]) + fixed_field(2, places[1]) + number_field(3, altitude_m)
            + number_field(15, speed) + number_field(16, track * 100_000)
            + (number_field(23, precision) if precision else b""))


def mesh_packet(sender: int, packet_id: int, content: bytes, *, to: int = MESH_ALL, hops_left: int = 3,
                hops_first: int = 3, channel: str = "LongFast", key: bytes = MESH_PUBLISHED_KEY,
                authenticated: bool = False, via_internet: bool = False) -> bytes:
    """A packet: its header, then ``content`` under the channel's key, in
    counter mode or authenticated by CCM, or in the clear for no key."""
    channel_hash = 0xAE if authenticated else 0
    for byte in channel.encode() + key:
        channel_hash ^= byte
    header = (to.to_bytes(4, "little") + sender.to_bytes(4, "little") + packet_id.to_bytes(4, "little")
              + bytes([hops_left + 16 * via_internet + hops_first * 32, channel_hash, 0, 0]))
    if key:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from cryptography.hazmat.primitives.ciphers.aead import AESCCM

        nonce = packet_id.to_bytes(8, "little") + sender.to_bytes(4, "little") + bytes(4)
        if authenticated:
            content = AESCCM(key, tag_length=12).encrypt(nonce[:13], content, header[4:8] + header[:4])
        else:
            content = Cipher(algorithms.AES(key), modes.CTR(nonce)).encryptor().update(content)
    return header + content


BUOY, BOAT, HIDDEN, HARBOUR = 0x0BADF00D, 0x0C0FFEE1, 0x0DEC0DE5, 0x0B5E55ED        # the nodes' numbers
HARBOUR_NAME = b"Harbour at the far end of the long bays"     # as long as the firmware lets one be


def mesh() -> list[Transmission]:
    """A mesh's packets on ``MESH_HZ``, in the order sent, in the default
    preset: a buoy's name, its position at sea, rounded to 13 bits, its
    battery and a text to all on the default channel, another node's packet
    on a channel of its own, and a harbour's name and position, which came
    through the internet."""
    sent = [mesh_packet(BUOY, 1, mesh_content(4, bytes_field(2, b"Buoy north") + bytes_field(3, b"BN"))),
            mesh_packet(BUOY, 2, mesh_content(3, mesh_position(-46.35, -123.1, 2, precision=13))),
            mesh_packet(BUOY, 3, mesh_content(67, fixed_field(1, 0) + bytes_field(2, number_field(1, 81)))),
            mesh_packet(BUOY, 4, mesh_content(1, b"Sea calm, all well")),
            mesh_packet(BOAT, 5, mesh_content(1, b"Made up"), channel="Boats", key=MESH_KEY),
            mesh_packet(HARBOUR, 6, mesh_content(4, bytes_field(2, HARBOUR_NAME)), via_internet=True),
            mesh_packet(HARBOUR, 7, mesh_content(3, mesh_position(-30.2, -110.4, 5)), via_internet=True)]
    return [Transmission(payload, 11, 0.0, 0.0, bandwidth_hz=250_000.0, sync_word=MESH_SYNC_WORD, ppm=ppm,
                         carrier_hz=MESH_HZ) for payload, ppm in zip(sent, (3.0, 3.0, 3.0, 3.0, -5.0, 1.0, 1.0))]


WAN_SYNC_WORD, WAN_HZ = 0x34, 868_100_000.0
WAN_ADDRESS, WAN_STRANGER = 0x0BADF00D, 0x00C0FFEE       # the devices' addresses
WAN_NETWORK_KEY, WAN_APPLICATION_KEY = bytes(range(0x20, 0x30)), bytes(range(0x60, 0x70))     # made up
WAN_JOIN_EUI, WAN_DEV_EUI = 0x00000000DEADBEE5, 0x000000000000002A
WAN_APP_KEY = bytes(range(0xC0, 0xD0))      # made up too
WAN_ANSWER = b"\x05\x04\x03\x01\x00\x00"        # an answer's number and its network's, as they are sent
UPLINK, DOWNLINK, CONFIRMED_UPLINK, CONFIRMED_DOWNLINK = 2, 3, 4, 5


def aes_block(key: bytes, block: bytes, backwards: bool = False) -> bytes:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    cipher = Cipher(algorithms.AES(key), modes.ECB())
    return (cipher.decryptor() if backwards else cipher.encryptor()).update(block)


def cmac(key: bytes, message: bytes) -> bytes:
    """AES-CMAC by RFC 4493's steps, apart from the module's that the decoder uses."""
    def doubled(value: int) -> int:
        return (value << 1 & (1 << 128) - 1) ^ (0x87 if value >> 127 else 0)

    first = doubled(int.from_bytes(aes_block(key, bytes(16)), "big"))
    whole = bool(message) and len(message) % 16 == 0
    padded = message if whole else message + b"\x80" + bytes(-(len(message) + 1) % 16)
    padded = padded[:-16] + (int.from_bytes(padded[-16:], "big") ^ (first if whole else doubled(first))).to_bytes(16, "big")
    state = bytes(16)
    for at in range(0, len(padded), 16):
        state = aes_block(key, bytes(a ^ b for a, b in zip(state, padded[at:at + 16])))
    return state


def wan_frame(counter: int, content: bytes = b"", port: int | None = 1, *, kind: int = UPLINK,
              address: int = WAN_ADDRESS, network_key: bytes = WAN_NETWORK_KEY,
              application_key: bytes = WAN_APPLICATION_KEY, control: int = 0, options: bytes = b"") -> bytes:
    """A LoRaWAN data frame, laid out from TS001-1.0.4's section 4 apart
    from the reader: its content encrypted block after block, then its MIC."""
    way = bytes([0, 0, 0, 0, kind % 2]) + address.to_bytes(4, "little") + counter.to_bytes(4, "little") + bytes(1)
    key = application_key if port else network_key
    hidden = b"".join(bytes(a ^ b for a, b in zip(content[16 * index:16 * index + 16],
                                                  aes_block(key, b"\x01" + way + bytes([index + 1]))))
                      for index in range(-(-len(content) // 16)))
    message = (bytes([kind << 5]) + address.to_bytes(4, "little") + bytes([control | len(options)])
               + (counter & 0xFFFF).to_bytes(2, "little") + options)
    if port is not None:
        message += bytes([port]) + hidden
    return message + cmac(network_key, b"\x49" + way + bytes([len(message)]) + message)[:4]


def wan_join_request(nonce: int, key: bytes = WAN_APP_KEY, dev_eui: int = WAN_DEV_EUI) -> bytes:
    message = b"\x00" + WAN_JOIN_EUI.to_bytes(8, "little") + dev_eui.to_bytes(8, "little") + nonce.to_bytes(2, "little")
    return message + cmac(key, message)[:4]


def wan_join_accept(address: int = WAN_ADDRESS, key: bytes = WAN_APP_KEY, channels: bytes = b"") -> bytes:
    """A network's answer to a join request, by section 6.2.3: its number,
    the network's, the device's address, two settings and, given, a list of
    ``channels``, with their MIC, sealed by AES's decryption."""
    fields = WAN_ANSWER + address.to_bytes(4, "little") + b"\x00\x01" + channels
    clear = fields + cmac(key, b"\x20" + fields)[:4]
    return b"\x20" + b"".join(aes_block(key, clear[at:at + 16], backwards=True) for at in range(0, len(clear), 16))


def wan_session_keys(nonce: int, key: bytes = WAN_APP_KEY) -> tuple[bytes, bytes]:
    """The NwkSKey and the AppSKey of the session that an answer to the
    request of number ``nonce`` opens."""
    tail = WAN_ANSWER + nonce.to_bytes(2, "little") + bytes(7)
    return aes_block(key, b"\x01" + tail), aes_block(key, b"\x02" + tail)


def wan_joined() -> list[Transmission]:
    """A device's request to join on ``WAN_HZ``, its network's answer and
    its first reading, under the keys of the session that they open."""
    network_key, application_key = wan_session_keys(7)
    sent = (wan_join_request(7), wan_join_accept(),
            wan_frame(1, b"Joined 0.9 m", 2, network_key=network_key, application_key=application_key))
    return [Transmission(payload, 7, 0.0, 0.0, sync_word=WAN_SYNC_WORD, ppm=4.0, carrier_hz=WAN_HZ,
                         inverted=index == 1, with_crc=index != 1) for index, payload in enumerate(sent)]


def wan() -> list[Transmission]:
    """A LoRaWAN network's frames on ``WAN_HZ``, in the order sent: a
    device's readings in text and in octets, a network's answer with the
    chirps inverted and no CRC, another device's frame and a request to
    join."""
    sent = [(wan_frame(0x1_0007, b"Tide 1.4 m", 2), 7, 3.0), (wan_frame(0x1_0008, bytes([0x01, 0x67, 0xE1]), 2), 9, 3.0),
            (wan_frame(41, b"", None, kind=DOWNLINK, control=0x20), 9, 0.5),
            (wan_frame(5, b"Made up", 10, address=WAN_STRANGER, network_key=bytes(16), application_key=bytes(16)), 8, -5.0),
            (wan_join_request(3), 7, 2.0)]
    return [Transmission(payload, spreading, 0.0, 0.0, sync_word=WAN_SYNC_WORD, ppm=ppm, carrier_hz=WAN_HZ,
                         inverted=index == 2, with_crc=index != 2) for index, (payload, spreading, ppm) in enumerate(sent)]


class Band:
    """``sent``'s frames, ``band``'s by default, sent one after another from time 0, ``BAND_GAP_S``
    apart, round and round, each at ``snr_db`` in its bandwidth, as the
    fake rtl_tcp's ``sky`` takes them (tests/fakes.py): their ``samples``
    alone for a span of time, at a rate and an offset of ``BAND_HZ``, over
    a noise whose RMS the caller gives."""

    def __init__(self, snr_db: float = 12.0, sent: Sequence[Transmission] = ()) -> None:
        self.sent: list[Transmission] = []
        at = BAND_GAP_S
        for each in sent or band():
            self.sent.append(replace(each, start_s=at))
            at = self.sent[-1].end_s + BAND_GAP_S
        self.period_s = at
        self._snr_db = snr_db
        self._waves: dict[tuple[int, float], np.ndarray] = {}   # each frame's, at a rate, around BAND_HZ

    def _wave(self, index: int, rate_hz: float) -> np.ndarray:
        key = (index, rate_hz)
        if key not in self._waves:
            each = self.sent[index]
            times = each.start_s + np.arange(math.ceil(each.seconds * rate_hz) + 1) / rate_hz
            self._waves[key] = each.samples(times).astype(np.complex64)
        return self._waves[key]

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        out = np.zeros(count, np.complex64)
        end_s = start_s + count / rate_hz
        for turn in range(max(0, math.floor(start_s / self.period_s)), math.floor(end_s / self.period_s) + 1):
            for index, each in enumerate(self.sent):
                begins_s = turn * self.period_s + each.start_s
                if begins_s >= end_s or begins_s + each.seconds <= start_s:
                    continue
                wave = self._wave(index, rate_hz)
                first = round((begins_s - start_s) * rate_hz)
                low, high = max(first, 0), min(first + len(wave), count)
                level = noise_rms * math.sqrt(10 ** (self._snr_db / 10) * each.bandwidth_hz / rate_hz)
                if low < high:
                    out[low:high] += level * wave[low - first:high - first]
        if offset_hz:
            turns = (offset_hz * start_s) % 1.0 + offset_hz / rate_hz * np.arange(count)
            out *= np.exp(2j * np.pi * (turns % 1.0)).astype(np.complex64)
        return out
