"""WSPR's transmit function, its beacon (docs/design/plugins.md, FT8 and
WSPR's transmission, greyed; outputs-and-transmit.md, Inventory), built
behind the gate and never reached while it is shut: Radiolack does not
transmit.

The beacon's standard message, written from G4JNT's "The WSPR Coding
Process", as plugins/wspr.py reads it: the station's call sign of 28
bits, a standard one alone, one or two characters with a letter among
them, a digit, then one to three letters; its locator of four
characters, 15 bits; and the power that it announces, 7 bits, in dBm
from 0 to 60 ending in 0, 3 or 7 (``pack``). The 50 bits and 31 zeros
through the convolutional code of constraint length 32
(``wspr.POLYNOMIALS``), interleaved by bit reversal
(``wspr.INTERLEAVE``), each symbol twice its data bit plus the sync
vector's bit (``wspr.SYNC``) (``symbols``); its 162 symbols as four
tones 1.4648 Hz apart about the audio frequency, the phase continuous,
as audio at 12 kHz, 110.6 s (``audio``).

The power announced is a figure of the message: it never sets the
transmitter, whose gain, were it ever set, would be the station's Power
(``transmit.Station.power_db``), at its lowest by default.

``Beacon`` chooses the slots, on its caller's clock and its caller's
random generator: WSJT-X's rule for a share of 25% or less
(``WSPR/WsprTxScheduler.cpp``'s ``create_tx_schedule`` and
``next_tx_state``, read at ``ft8plugin.WSJTX_COMMIT`` as facts, none of
its code copied), which the owner kept as the whole range: each two
hours of UTC, sixty slots of two minutes, the first never taken, the
next after the latest taken coming 1 + int(100/share - 2 + 3x) slots
later, x drawn from 0 to 0.99 in hundredths, a new table at each two
hours and each change of the share. A share above 25% is refused.

``send`` refuses first itself: while the function is off, without the
station's call sign or locator, or with ones that are not standard, in a
slot that the beacon did not draw, off the band that WSPR's band hopping
gives while On the hopping bands is on, or where the signal at the dial
plus the audio frequency would lie outside the licence's bands
(``ft8send.licensed``); then it hands the audio to ``transmit.request``, which
refuses it. Past the request, which refuses even past the gate until the
enabling, the audio, at ``LEVEL``, would go to the radio's
``voice.Voice`` (``Voice.image``, its log naming it ``wspr``), USB at
the dial, without the voice's chain nor the automatic identification,
as the message carries the call sign. Nothing calls it: the interface
shows the function greyed, and the protocol's ``transmit`` command, which
would turn it on, is refused (``transmit.configure``).

Its settings (``Settings``) keep their defaults, which ship without
anything personal: the function off, 0 dBm, 20% of the slots, 1500 Hz
and On the hopping bands off; no setting, file or client changes them
while transmission is off, and the store neither reads nor writes them.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np

from .. import transmit, voice
from ..bandplan import BandPlan
from . import ft8send, maidenhead, wspr

ID = "wspr_beacon"              # the function's id, in the plugin's declaration
PLUGIN_ID = "ft8"
LEVEL = 0.4                     # the audio's level into the modulator, of its full scale
SLOT_S = 120.0
TABLE_SLOTS = 60                # a table's two hours
SHARE_MAX = 25                  # the shares that WSJT-X's rule for 25% or less draws
WIDTH_HZ = 4 * wspr.TONE_HZ     # the signal's four tones
AUDIO_LOW_HZ = wspr.CENTRE_HZ - wspr.WINDOW_HZ / 2 + WIDTH_HZ
AUDIO_HIGH_HZ = wspr.CENTRE_HZ + wspr.WINDOW_HZ / 2 - WIDTH_HZ
STANDARD_CALL = re.compile(r"[A-Z0-9]?[A-Z0-9][0-9][A-Z]{1,3}")
CALL_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ "


def check_power(dbm: int) -> None:
    """Raises ValueError unless ``dbm`` is a power that WSPR announces."""
    if not (isinstance(dbm, int) and 0 <= dbm <= 60 and dbm % 10 in (0, 3, 7)):
        raise ValueError("the power is from 0 to 60 dBm, ending in 0, 3 or 7")


def check_locator(locator: str) -> None:
    """Raises ValueError unless ``locator`` is a locator of four
    characters, upper case."""
    if not (isinstance(locator, str) and len(locator) == 4 and locator == locator.upper()
            and maidenhead.valid(locator)):
        raise ValueError("a locator is four characters, such as JN33")


@dataclass(frozen=True)
class Settings:
    """The function's settings (module docstring): its switch, the power
    announced, the share of slots in percent, the audio frequency of the
    signal's centre, and whether it keeps to WSPR's band hopping."""

    on: bool = False
    dbm: int = 0
    share_pct: int = 20
    audio_hz: float = wspr.CENTRE_HZ
    hopping: bool = False

    def __post_init__(self) -> None:
        check_power(self.dbm)
        if not (isinstance(self.share_pct, int) and 0 <= self.share_pct <= SHARE_MAX):
            raise ValueError(f"the share of slots is from 0 to {SHARE_MAX}%")
        if not (math.isfinite(self.audio_hz) and AUDIO_LOW_HZ <= self.audio_hz <= AUDIO_HIGH_HZ):
            raise ValueError(f"the audio frequency is from {AUDIO_LOW_HZ:.0f} to {AUDIO_HIGH_HZ:.0f} Hz")


SETTINGS = Settings()           # the defaults: nothing personal; never read from a file


def pack_call(call: str) -> int:
    """A standard call sign's 28 bits (module docstring)."""
    if not isinstance(call, str) or STANDARD_CALL.fullmatch(call) is None:
        raise ValueError("a call sign is a standard one: one or two characters, a digit, up to three letters")
    six = (call if call[2:3].isdigit() else " " + call).ljust(6)
    if not any(char.isalpha() for char in six[:2]) or not six[2].isdigit():
        raise ValueError("a call sign is a standard one: one or two characters, a digit, up to three letters")
    n = CALL_CHARS.index(six[0])
    n = n * 36 + CALL_CHARS.index(six[1])
    n = n * 10 + int(six[2])
    for char in six[3:]:
        n = n * 27 + CALL_CHARS.index(char) - 10
    return n


def pack(call: str, locator: str, dbm: int) -> list[int]:
    """A beacon's 50 bits, the first sent first."""
    check_locator(locator)
    check_power(dbm)
    l1, l2 = ord(locator[0]) - ord("A"), ord(locator[1]) - ord("A")
    m1 = (179 - 10 * l1 - int(locator[2])) * 180 + 10 * l2 + int(locator[3])
    value = pack_call(call) << 22 | m1 << 7 | dbm + 64
    return [value >> (49 - index) & 1 for index in range(wspr.MESSAGE_BITS)]


def symbols(bits: list[int]) -> tuple[int, ...]:
    """A beacon's 162 symbols, 0 to 3."""
    register = 0
    coded: list[int] = []
    for bit in [*bits, *[0] * wspr.TAIL_BITS]:
        register = (register << 1 | bit) & 0xFFFF_FFFF
        coded += [(register & polynomial).bit_count() & 1 for polynomial in wspr.POLYNOMIALS]
    sent = [0] * wspr.SYMBOLS
    for index, symbol in enumerate(wspr.INTERLEAVE):
        sent[symbol] = coded[index]
    return tuple(sync + 2 * data for sync, data in zip(wspr.SYNC, sent))


def audio(sent: tuple[int, ...], audio_hz: float) -> np.ndarray:
    """The 4-FSK audio of a beacon's symbols at 12 kHz, centred on
    ``audio_hz``, of unit amplitude, the phase continuous."""
    tones = np.repeat(np.asarray(sent, dtype=np.float64) - 1.5, wspr.SYMBOL_SAMPLES)
    steps = 2 * math.pi * (audio_hz + tones * wspr.TONE_HZ) / wspr.RATE_HZ
    return np.sin(np.cumsum(steps) - steps[0])


def table(share_pct: int, rng: np.random.Generator) -> np.ndarray:
    """Two hours' slots, True where the beacon transmits (module
    docstring)."""
    slots = np.zeros(TABLE_SLOTS, dtype=bool)
    if share_pct <= 0:
        return slots
    average = 100.0 / share_pct - 1.0
    index = 0
    while True:
        index += int(average + 3.0 * int(rng.integers(0, 100)) / 100.0 - 1.0) + 1
        if index >= TABLE_SLOTS:
            return slots
        slots[index] = True


class Beacon:
    """The slots that the beacon transmits in, on its caller's clock and
    random generator (module docstring)."""

    def __init__(self, rng: np.random.Generator, settings: Settings = SETTINGS) -> None:
        self.settings = settings
        self._rng = rng
        self._table: tuple[int, int, np.ndarray] | None = None     # its two hours, share and slots

    def due(self, t0_s: float) -> bool:
        """Whether the beacon transmits in the slot of two minutes of UTC
        that begins at ``t0_s``."""
        slot = int(t0_s // SLOT_S)
        block, share = slot // TABLE_SLOTS, self.settings.share_pct
        if self._table is None or self._table[:2] != (block, share):
            self._table = (block, share, table(share, self._rng))
        return bool(self._table[2][slot % TABLE_SLOTS])


def send(radio: int, dial_hz: float, plan: BandPlan, beacon: Beacon, t0_s: float,
         station: transmit.Station = transmit.STATION, settings: Settings = SETTINGS, *,
         hopping_dial_hz: float | None = None, sender: voice.Voice | None = None, device: str = "",
         remote: bool = False) -> str | None:
    """Asks to send the beacon from ``radio`` at the WSPR dial ``dial_hz``
    in the slot that begins at ``t0_s`` (module docstring), the band
    hopping giving ``hopping_dial_hz``, None where it does not follow it;
    returns why it may not: the function's own refusal,
    ``transmit.request``'s, or past it ``sender``'s."""
    if not settings.on:
        return "the function is off"
    if not station.call_sign:
        return "no call sign"
    try:
        pack_call(station.call_sign)
    except ValueError:
        return "the call sign is not a standard one"
    if not station.locator:
        return "no locator"
    try:
        check_locator(station.locator)
    except ValueError:
        return "the locator is not one"
    if not beacon.due(t0_s):
        return "not one of the slots drawn"
    if settings.hopping and hopping_dial_hz is None:
        return "On the hopping bands: the receiver does not follow WSPR's band hopping"
    if settings.hopping and hopping_dial_hz != dial_hz:
        return "On the hopping bands: not the band that the hopping gives"
    centre = dial_hz + settings.audio_hz
    if not ft8send.licensed(station, centre - WIDTH_HZ / 2, centre + WIDTH_HZ / 2, plan):
        return "its signal lies outside the licence's bands"
    sound = audio(symbols(pack(station.call_sign, station.locator, settings.dbm)), settings.audio_hz)
    where = voice.Planned(dial_hz, "USB", 0, None)
    refusal = transmit.request(ID, PLUGIN_ID, radio, sound.tobytes())
    if refusal or sender is None:       # always refused while Radiolack does not transmit
        return refusal
    return sender.image(device, remote, station, where, plan, LEVEL * sound, function="wspr")
