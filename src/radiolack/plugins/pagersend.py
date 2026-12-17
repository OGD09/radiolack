"""The pagers' transmit function, Send a page (docs/design/plugins.md,
Sending a page, greyed; outputs-and-transmit.md, Inventory), built behind
the gate and never reached while it is shut: Radiolack does not transmit.

``encode`` writes POCSAG's bits from ITU-R M.584-2: the preamble of 576
reversals, then batches of the synchronisation codeword and eight frames
of two codewords; each page's address codeword in the frame that its
address's three low bits name, the first of its two codewords free, its
message's codewords after it, across
frames and batches, and idle codewords to fill, ending on one; each
codeword's BCH(31,21) check bits by the generator polynomial's division
(``check_bits``) and its even parity. A numeric message is four bits a
character from Table 3, an alphanumeric one seven bits a character, each
character's first bit its least significant, then End of Transmission;
an empty message makes a tone-only page. ``iq`` sends the bits as direct
2-FSK, NRZ, a binary 1 a shift of -4.5 kHz and a 0 of +4.5 kHz, through
FM without pre-emphasis (``modulate.fm``), as I/Q at a device's rate and
an offset.

``send`` builds the page that its settings write and the identification
page, an alphanumeric page to the same address that carries the
station's call sign, in one transmission, and hands their bits to
``transmit.request``, which refuses them; it refuses first itself while
the function is off, without the station's call sign, without an
address or a frequency, or where the channel would lie outside the
licence's bands (``licensed``, the band plan's amateur bands that the
station names, as ``transmit.check`` reads them). The frequency is the
one typed, else the band plan's amateur paging frequency
(``paging_frequency``), 439.9875 MHz in Europe's and France's plans,
none in the others'. Nothing calls it: the interface shows the function
greyed, and the protocol's ``transmit`` command, which would turn it on,
is refused (``transmit.configure``). Never a DAPNET transmitter, which
would need the network and an account, and never a page outside the
amateur bands.

Its settings (``Settings``) keep their defaults, which ship without
anything personal: the function off, no address, function 0, a numeric
message, empty, at 1200 bauds, on the band plan's frequency; no setting,
file or client changes them while transmission is off, and the store
neither reads nor writes them.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np

from .. import modulate, transmit
from ..bandplan import BandPlan
from . import pocsag

ID = "page"                     # the function's id, in the plugin's declaration
PLUGIN_ID = "pagers"
PREAMBLE_BITS = 576             # M.584-2's preamble: reversals, 1010...
DEVIATION_HZ = 4_500.0          # 2-FSK's shift
ADDRESS_MAX = (1 << 21) - 1     # 21-bit addresses (RIC)
MESSAGE_MAX = 80                # a message's characters, at most
NUMERIC = "numeric"
ALPHANUMERIC = "alphanumeric"
KINDS = (NUMERIC, ALPHANUMERIC)
EOT = 0x04                      # End of Transmission, which ends an alphanumeric message
IDENTIFICATION_FUNCTION = 3     # the identification page's function: alphanumeric, as networks use it
CALL_SIGN = re.compile(r"(?=.*\d)[A-Z0-9/]{3,10}")
NUMERIC_TEXT = re.compile(r"[0-9U \-\[\]]*")    # Table 3's characters, the spare one left out


def check_message(kind: str, message: str) -> None:
    """Raises ValueError unless ``message`` is ``kind``'s: Table 3's
    digits, U, space, hyphen and brackets for numeric, printable ASCII for
    alphanumeric, ``MESSAGE_MAX`` characters at most."""
    if len(message) > MESSAGE_MAX:
        raise ValueError(f"a message is {MESSAGE_MAX} characters at most")
    if kind == NUMERIC and NUMERIC_TEXT.fullmatch(message) is None:
        raise ValueError("a numeric message holds digits, U, spaces, hyphens and brackets")
    if kind == ALPHANUMERIC and not all(" " <= character <= "~" for character in message):
        raise ValueError("an alphanumeric message holds printable ASCII characters")


@dataclass(frozen=True)
class Settings:
    """The function's settings (module docstring): its switch, the
    address and function, the message's kind and text, the rate in bauds,
    and the frequency typed, None for the band plan's."""

    on: bool = False
    address: int | None = None
    function: int = 0
    kind: str = NUMERIC
    message: str = ""
    baud: int = 1200
    frequency_hz: float | None = None

    def __post_init__(self) -> None:
        if self.address is not None and not (isinstance(self.address, int) and 0 <= self.address <= ADDRESS_MAX):
            raise ValueError(f"an address is from 0 to {ADDRESS_MAX}")
        if self.function not in range(4):
            raise ValueError("a function is from 0 to 3")
        if self.kind not in KINDS:
            raise ValueError(f"a message is {' or '.join(KINDS)}")
        check_message(self.kind, self.message)
        if self.baud not in pocsag.BAUDS:
            raise ValueError(f"a rate is one of {', '.join(map(str, pocsag.BAUDS))} bauds")
        if self.frequency_hz is not None and not (math.isfinite(self.frequency_hz) and self.frequency_hz > 0):
            raise ValueError("a frequency is a positive number of hertz")


SETTINGS = Settings()           # the defaults: nothing personal; never read from a file


def check_bits(data: int) -> int:
    """The ten BCH(31,21) check bits of a codeword's 21 data bits, the
    remainder of their division by the generator polynomial."""
    remainder = data << 10
    for shift in range(30, 9, -1):
        if remainder >> shift & 1:
            remainder ^= pocsag.GENERATOR << (shift - 10)
    return remainder


def codeword(data: int) -> int:
    """A codeword of 21 data bits: its check bits, then its even parity."""
    word = data << 10 | check_bits(data)
    return word << 1 | bin(word).count("1") & 1


def address_codeword(address: int, function: int) -> int:
    """An address codeword: flag 0, the address's 18 high bits, the
    function's two bits."""
    return codeword((address >> 3) << 2 | function)


def message_words(kind: str, message: str) -> list[int]:
    """A message's 20-bit words, its characters each first bit least
    significant; numeric filled with spaces, alphanumeric ended by End of
    Transmission and filled with zeros."""
    check_message(kind, message)
    if not message:
        return []
    if kind == NUMERIC:
        nibbles = [pocsag.NUMERIC.index(character) for character in message]
        nibbles += [pocsag.NUMERIC.index(" ")] * (-len(nibbles) % 5)
        bits = "".join(f"{value:04b}"[::-1] for value in nibbles)
    else:
        bits = "".join(f"{code:07b}"[::-1] for code in [*map(ord, message), EOT])
        bits += "0" * (-len(bits) % 20)
    return [int(bits[start:start + 20], 2) for start in range(0, len(bits), 20)]


def encode(pages: list[tuple[int, int, str, str]]) -> np.ndarray:
    """The bits of one transmission of ``pages``, each its address,
    function, kind and message (module docstring)."""
    if not pages:
        raise ValueError("a transmission holds a page at least")
    codewords: list[int] = []
    for address, function, kind, message in pages:
        if not 0 <= address <= ADDRESS_MAX or function not in range(4):
            raise ValueError("an address is 21 bits and a function two")
        frame = address & 7
        # Idle codewords up to the address's frame, either of its two codewords, in this batch or the next.
        while len(codewords) % pocsag.BATCH_CODEWORDS not in (2 * frame, 2 * frame + 1):
            codewords.append(pocsag.IDLE)
        codewords.append(address_codeword(address, function))
        codewords += [codeword(1 << 20 | word) for word in message_words(kind, message)]
    # Idle codewords to the batch's end, one at least, which ends the last page.
    codewords.append(pocsag.IDLE)
    codewords += [pocsag.IDLE] * (-len(codewords) % pocsag.BATCH_CODEWORDS)
    words: list[int] = []
    preamble = np.tile(np.array([1, 0], np.int8), PREAMBLE_BITS // 2)
    for start in range(0, len(codewords), pocsag.BATCH_CODEWORDS):
        words += [pocsag.SYNC, *codewords[start:start + pocsag.BATCH_CODEWORDS]]
    bits = np.array([(word >> (31 - index)) & 1 for word in words for index in range(32)], np.int8)
    return np.concatenate((preamble, bits))


def iq(bits: np.ndarray, baud: int, rate_hz: float, offset_hz: float = 0.0) -> np.ndarray:
    """``bits`` as 2-FSK's I/Q at ``rate_hz``, ``offset_hz`` from the
    centre: NRZ, a binary 1 at -4.5 kHz and a 0 at +4.5 kHz."""
    count = math.ceil(len(bits) * rate_hz / baud)
    levels = 1.0 - 2.0 * np.asarray(bits, np.float64)[np.minimum(
        (np.arange(count) * baud / rate_hz).astype(np.int64), len(bits) - 1)]
    return modulate.fm(levels, rate_hz, offset_hz, DEVIATION_HZ)


def paging_frequency(plan: BandPlan) -> int | None:
    """The band plan's amateur paging frequency: its pagers' frequency
    where it lies within one of the plan's amateur bands, else None."""
    frequency = plan.decoder_frequency(PLUGIN_ID)
    if frequency is None or not any(band.from_hz <= frequency < band.to_hz for band in plan.amateur):
        return None
    return frequency


def occupied_hz(baud: int) -> float:
    """The channel's half width: the shift and half the rate."""
    return DEVIATION_HZ + baud / 2


def licensed(station: transmit.Station, low_hz: float, high_hz: float, plan: BandPlan) -> bool:
    """Whether ``low_hz`` to ``high_hz``, a channel, lies within one of the
    station's bands."""
    bands = [band for band in (plan.amateur_band(short) for short in station.bands) if band is not None]
    return any(band.from_hz <= low_hz and high_hz <= band.to_hz for band in bands)


def transmission(settings: Settings, call_sign: str) -> np.ndarray:
    """The bits of the page that ``settings`` write and of the
    identification page that carries ``call_sign``, to the same address."""
    if settings.address is None:
        raise ValueError("no address")
    return encode([(settings.address, settings.function, settings.kind, settings.message),
                   (settings.address, IDENTIFICATION_FUNCTION, ALPHANUMERIC, call_sign)])


def send(radio: int, plan: BandPlan, station: transmit.Station = transmit.STATION,
         settings: Settings = SETTINGS) -> str:
    """Asks to send the page that ``settings`` write from ``radio``
    (module docstring); returns why it may not: the function's own
    refusal, or ``transmit.request``'s."""
    if not settings.on:
        return "the function is off"
    if not station.call_sign:
        return "no call sign"
    if CALL_SIGN.fullmatch(station.call_sign) is None:
        return "the call sign is not one"
    if settings.address is None:
        return "no address"
    frequency_hz = settings.frequency_hz if settings.frequency_hz is not None else paging_frequency(plan)
    if frequency_hz is None:
        return "no frequency: the band plan names no amateur paging frequency"
    half = occupied_hz(settings.baud)
    if not licensed(station, frequency_hz - half, frequency_hz + half, plan):
        return "its channel lies outside the licence's bands"
    bits = transmission(settings, station.call_sign)
    return transmit.request(ID, PLUGIN_ID, radio, np.packbits(bits).tobytes())
