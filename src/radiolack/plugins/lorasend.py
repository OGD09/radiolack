"""LoRa APRS's transmit functions (docs/design/plugins.md, LoRa APRS's
transmission, greyed; outputs-and-transmit.md, Inventory), built behind the
gate and never reached while it is shut: Radiolack does not transmit.

They are APRS's five: the position beacon, the acknowledgements, the
messages, the digipeating and the frames from KISS programs. Their AX.25
frames come from ``aprsfunctions.Functions``, as APRS's do, or from the
KISS output's clients. ``payload`` writes such a frame as LoRa APRS's text,
the format's three bytes then the packet as TNC2 writes it, and ``iq``
sends it as LoRa's chirps, as I/Q at a device's rate and an offset.

LoRa's coding is what ``lora_coding`` and ``lora_phy``, ported from
gr-lora_sdr, undo: the explicit header with its checksum, the payload
XORed with the whitening sequence and its CRC, a nibble a codeword, the
codewords interleaved diagonally over their block's symbols, each symbol
the number whose Gray code its bits are, plus one; the header's block at
SF - 2 and 4/8. Before them come eight up-chirps, the sync word's two and
two down-chirps and a quarter. Each chirp ends on a whole number of cycles,
so that the phase never jumps from one to the next.

``send`` asks to send one frame of a function. It refuses first itself
where the whole 125 kHz channel does not lie within the licence's bands,
then as ``transmit.check`` does: no call sign, the function off, a source
that is not the station's call sign, too many frames; then it hands the
frame to ``transmit.request``, which refuses it. Nothing calls it: the
interface shows the functions greyed, and the protocol's ``transmit``
command, which would turn them on, is refused (``transmit.configure``).

LoRa APRS alone, in the clear and on the amateur bands: a frame that is not
APRS's in AX.25's layout is refused, and nothing here writes a Meshtastic or
a LoRaWAN frame, encrypts anything or sends again a frame received in
another format than LoRa APRS's.

Its settings (``Settings``) keep their defaults, which ship without
anything personal: every function off, the band plan's first LoRa APRS
frequency (``aprs_frequency``), spreading factor 12 and coding rate 4/5, as
LoRa APRS's stations send; the beacon's and the path's are
``aprs.SETTINGS``. No setting, file or client changes them while
transmission is off, and the store neither reads nor writes them.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

from .. import transmit
from ..bandplan import BandPlan
from . import ax25, lora_coding
from .ft8send import licensed

PLUGIN_ID = "lora"
FUNCTIONS = ("beacon", "acks", "messages", "digipeating", "kiss")   # their ids, as APRS's
BANDWIDTH_HZ = 125_000.0
SYNC_WORD = 0x12
PREFIX = b"<\xff\x01"           # what LoRa APRS puts before its text
PREAMBLE = 8                    # up-chirps before the sync word
START_SYMBOLS = PREAMBLE + 2 + 2.25     # and the sync word's two, and the down-chirps
SPREADING_FACTORS = range(7, 13)
BLOCK = 1 << 16                 # the samples of I/Q made at once, at most


@dataclass(frozen=True)
class Settings:
    """The functions' settings (module docstring): the ids of those turned
    on, the frequency typed, None for the band plan's, the spreading factor
    and the parity bits of the coding rate, 1 to 4 for 4/5 to 4/8."""

    on: frozenset[str] = frozenset()
    frequency_hz: float | None = None
    spreading: int = 12
    parity_bits: int = 1

    def __post_init__(self) -> None:
        if not self.on <= set(FUNCTIONS):
            raise ValueError(f"LoRa APRS's functions are {', '.join(FUNCTIONS)}")
        if self.frequency_hz is not None and not (math.isfinite(self.frequency_hz) and self.frequency_hz > 0):
            raise ValueError("a frequency is a positive number of hertz")
        if self.spreading not in SPREADING_FACTORS:
            raise ValueError("a spreading factor is from 7 to 12")
        if self.parity_bits not in range(1, 5):
            raise ValueError("a coding rate is from 4/5 to 4/8")


SETTINGS = Settings()           # the defaults: nothing personal; never read from a file


def aprs_frequency(plan: BandPlan) -> int | None:
    """The band plan's lowest known LoRa APRS frequency within one of its
    amateur bands, or None."""
    return min((frequency_hz for frequency_hz, name in plan.decoder_frequencies(PLUGIN_ID)
                if "APRS" in name and any(band.from_hz <= frequency_hz < band.to_hz for band in plan.amateur)),
               default=None)


def payload(frame: bytes) -> bytes:
    """An AX.25 frame, its FCS left out, as LoRa APRS's payload; ValueError
    for one that is not APRS's or that LoRa cannot carry."""
    packet = ax25.parse(frame)
    if packet is None:
        raise ValueError("not an AX.25 frame")
    text = PREFIX + packet.tnc2(raw=True).encode("utf-8", errors="surrogateescape")
    if len(text) > lora_coding.MAX_PAYLOAD:
        raise ValueError(f"a LoRa frame carries {lora_coding.MAX_PAYLOAD} bytes at most")
    return text


def _block(nibbles: list[int], spreading: int, parity_bits: int, reduced: bool) -> list[int]:
    """The symbols of one interleaver's block, from its codewords'
    nibbles, filled with zeros."""
    size = spreading - 2 if reduced else spreading
    words = [lora_coding.codeword(nibble, parity_bits) for nibble in nibbles + [0] * (size - len(nibbles))]
    symbols = []
    for symbol in range(4 + parity_bits):
        code = 0
        for bit in range(size):
            code = code << 1 | words[(symbol - bit - 1) % size][symbol]
        number = code                   # the number whose Gray code is ``code``
        for shift in range(1, size):
            number ^= code >> shift
        symbols.append(((number << 2 if reduced else number) + 1) % (1 << spreading))
    return symbols


def symbols(data: bytes, spreading: int, parity_bits: int = 1) -> list[int]:
    """The symbols of a frame that carries ``data``, with its explicit
    header and its CRC."""
    if not 2 <= len(data) <= lora_coding.MAX_PAYLOAD:
        raise ValueError(f"a payload has 2 to {lora_coding.MAX_PAYLOAD} bytes")
    check = lora_coding.crc16(data[:-2]) ^ data[-1] ^ data[-2] << 8
    coded = bytes(byte ^ white for byte, white in zip(data, lora_coding.WHITENING)) + check.to_bytes(2, "little")
    nibbles = lora_coding.header_nibbles(lora_coding.Header(len(data), parity_bits, True))
    nibbles += [nibble for byte in coded for nibble in (byte & 15, byte >> 4)]
    first = spreading - 2               # the header's block, always with two bits less and 4/8
    found = _block(nibbles[:first], spreading, 4, True)
    reduced = lora_coding.low_rate(spreading, BANDWIDTH_HZ)
    size = spreading - 2 if reduced else spreading
    for start in range(first, len(nibbles), size):
        found += _block(nibbles[start:start + size], spreading, parity_bits, reduced)
    return found


def airtime(data: bytes, spreading: int, parity_bits: int = 1) -> float:
    """How long a frame that carries ``data`` lasts, in seconds."""
    return (START_SYMBOLS + len(symbols(data, spreading, parity_bits))) * (1 << spreading) / BANDWIDTH_HZ


def iq(data: bytes, spreading: int, rate_hz: float, offset_hz: float = 0.0,
       parity_bits: int = 1) -> Iterator[np.ndarray]:
    """A frame that carries ``data`` as I/Q of unit amplitude at
    ``rate_hz``, ``offset_hz`` from the centre, ``BLOCK`` samples at most
    at a time, as a frame at SF 12 lasts seconds."""
    if not abs(offset_hz) + BANDWIDTH_HZ / 2 <= rate_hz / 2:
        raise ValueError("the channel does not fit in the rate")
    chips = 1 << spreading
    values = np.array([*[0] * PREAMBLE, *(nibble * 8 for nibble in (SYNC_WORD >> 4, SYNC_WORD & 15)),
                       0, 0, 0, *symbols(data, spreading, parity_bits)])
    seconds = (START_SYMBOLS + len(values) - PREAMBLE - 5) * chips / BANDWIDTH_HZ
    count = math.ceil(seconds * rate_hz)
    for start in range(0, count, BLOCK):
        numbers = np.arange(start, min(start + BLOCK, count))
        place = numbers * (BANDWIDTH_HZ / rate_hz)              # in chips since the frame's start
        # The payload follows a quarter of the third down-chirp: the rest of that one is skipped.
        place = np.where(place >= START_SYMBOLS * chips, place + 0.75 * chips, place)
        index = np.minimum((place // chips).astype(np.int64), len(values) - 1)
        within = place - index * chips
        value = values[index]
        # An up-chirp from ``value`` bins above the band's lower edge, folded at its upper one.
        cycles = within * within / (2 * chips) + (value / chips - 0.5) * within
        cycles = cycles - np.where(within >= chips - value, within, 0.0)
        down = (index >= PREAMBLE + 2) & (index < PREAMBLE + 5)
        cycles = np.where(down, -cycles, cycles) + numbers * (offset_hz / rate_hz)
        yield np.exp(2j * np.pi * (cycles % 1.0)).astype(np.complex64)


def send(function: str, frame: bytes, radio: int, plan: BandPlan, rate: transmit.Rate, now: float,
         station: transmit.Station = transmit.STATION, settings: Settings = SETTINGS) -> str:
    """Asks to send ``frame``, an AX.25 frame of ``function``, from
    ``radio`` (module docstring); returns why it may not: the function's
    own refusal, or ``transmit.request``'s."""
    if function not in FUNCTIONS:
        raise ValueError(f"LoRa APRS's functions are {', '.join(FUNCTIONS)}")
    switch = function in settings.on
    frequency_hz = settings.frequency_hz if settings.frequency_hz is not None else aprs_frequency(plan)
    if frequency_hz is None:
        return "no frequency: the band plan names no LoRa APRS frequency on the amateur bands"
    half = BANDWIDTH_HZ / 2
    if station.call_sign and switch and not licensed(station, frequency_hz - half, frequency_hz + half, plan):
        return "its channel lies outside the licence's bands"
    try:
        data = payload(frame)
    except ValueError as error:
        return str(error)
    refusal = transmit.check(station, switch, frame, frequency_hz, plan, rate, now)
    if refusal is not None:
        return refusal
    return transmit.request(function, PLUGIN_ID, radio, data)
