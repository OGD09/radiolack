"""FT8's and FT4's transmit function, QSO (docs/design/plugins.md, FT8
and WSPR's transmission, greyed, and FT4's pull request 9c;
outputs-and-transmit.md, Inventory), built behind the gate and never
reached while it is shut: Radiolack does not transmit. Its Mode, FT8 or
FT4, is Call CQ's; a Reply answers in the mode of the CQ heard.

The six standard messages, from the station's call sign and locator
(``messages``): Tx1, the CQ, ``CQ CALL LOC``; Tx2, the answer to a CQ,
``THEM CALL LOC``; Tx3, the report, ``THEM CALL -10``; Tx4, ``R`` and the
report, ``THEM CALL R-10``; Tx5, ``THEM CALL RR73``; Tx6, ``THEM CALL 73``.
The report is the signal-to-noise ratio at which the other station's
message was decoded, from -30 to +49 dB. Call signs are standard ones
alone: one or two characters, a digit, then up to three letters, as
``CQ``, ``DE`` and ``QRZ`` are the tokens; a prefix or a suffix, a
nonstandard or hashed call sign is refused, saying so.

The encoder, written from "The FT4 and FT8 Communication Protocols"
(QEX, July and August 2020): the standard message's 77 bits by Table 1
(``pack``), two call fields of 28 bits and their suffix bits, the R bit,
the locator or report of 15 bits and i3 = 1, the call signs packed as
ft8_message.py unpacks them; the CRC of 14 bits (``ft8_ldpc.crc14``); the
(174, 91) code's 83 parity bits, the generator found from the
parity-check matrix that ft8_ldpc.py keeps, ``PARITY_COLUMNS``, by
Gaussian elimination over GF(2) (``generator``); the 79 tones with their
Costas arrays and Gray code (``ft8.tones_of``); and their GFSK, BT 2.0,
the tone spacing 6.25 Hz, the phase continuous, the first and last
eighth of a symbol ramped (``audio``), as audio at 12 kHz, tone 0 at
the audio frequency. FT4's (``Layout``), from the same paper: the 77
bits XORed with its pseudo-random sequence before the CRC, as
ft4.py's decoder undoes it, the same code, the 105 tones with its four
Costas arrays, two bits a symbol and a ramp symbol at each end
(``ft4.tones_of``), and their GFSK, BT 1.0, the tone spacing 20.833 Hz,
the ramp symbols ramped over their whole length; its slots of 7.5 s.

``Qso`` keeps the QSO on its caller's clock, deciding what to send and
when, never sending anything itself: Call CQ arms Tx1; Reply on a CQ of
the journal reads its sender's call sign alone, checked by packing it and
reading it back through ft8_message.py, nothing else of the message
received entering a message sent, and arms Tx2 in the other parity's
slots, the report the SNR of the CQ heard; Auto Seq moves on as the
other station's messages come, and only while armed: a report at once in
answer to a CQ, without the locator, takes Tx4; Tx5 goes once, and again
only when the other station repeats its report, not having heard it; its
73 ends the QSO wherever it stands. Halt disarms it; Stop after, the
watchdog, 6 minutes by default after the last Call CQ or Reply, disarms
it and stops Auto Seq with it. Each transmission is ``send``'s.

``send`` refuses first itself: while the function is off, without the
station's call sign or locator, or with ones that are not standard,
outside a slot that the QSO arms, or where the signal, FT8's 50 Hz or
FT4's 83 Hz, at the dial plus the audio frequency would lie outside the
licence's bands
(``licensed``, the band plan's amateur bands that the station names);
then it hands the audio to ``transmit.request``, which refuses it. Past
the request, which refuses even past the gate until the enabling, the
audio, at ``LEVEL``, would go to the radio's ``voice.Voice``
(``Voice.image``, its log naming it ``ft8`` or ``ft4``): push to talk's one
transmission at a time and the USB modulator at the dial, without the
voice's chain. Nothing calls it: the interface shows the function
greyed, and the protocol's ``transmit`` command, which would turn it on,
is refused (``transmit.configure``).

Its settings (``Settings``) keep their defaults, which ship without
anything personal: the function off, FT8, 1500 Hz, the even slots,
Auto Seq on and the watchdog at 6 minutes; no setting, file or client changes them
while transmission is off, and the store neither reads nor writes them.
The station's locator, like its call sign, is ``transmit.Station``'s, and
never logged.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np

from .. import transmit, voice
from ..bandplan import BandPlan
from . import ft4, ft8, ft8_ldpc, ft8_message, maidenhead

ID = "qso"                      # the function's id, in the plugin's declaration
PLUGIN_ID = "ft8"
LEVEL = 0.4                     # the audio's level into the modulator, of its full scale
FT8, FT4 = "FT8", "FT4"
MODES = (FT8, FT4)


@dataclass(frozen=True)
class Layout:
    """A mode's signal as the encoder writes it: its symbols' layout, its
    slot, its tone spacing, its Gaussian filter's bandwidth-time product
    and the samples ramped at each end."""

    protocol: ft8.Protocol
    slot_s: float
    tone_hz: float
    bt: float
    ramp: int

    @property
    def width_hz(self) -> float:
        """The signal's tones together."""
        return self.protocol.tones * self.tone_hz


LAYOUTS = {FT8: Layout(ft8.FT8, ft8.SLOT_S, ft8.TONE_HZ, 2.0, ft8.SYMBOL_SAMPLES // 8),
           FT4: Layout(ft4.PROTOCOL, ft4.SLOT_S, ft4.TONE_HZ, 1.0, ft4.SYMBOL_SAMPLES)}
WIDTH_HZ = LAYOUTS[FT8].width_hz    # FT8's eight tones
AUDIO_LOW_HZ = 200.0            # the audio frequencies where tone 0 may stand, as WSJT-X's
AUDIO_TOP_HZ = 3_000.0          # where the signal's last tone may end


def audio_high_hz(mode: str = FT8) -> float:
    """The highest audio frequency of tone 0 in ``mode``."""
    return AUDIO_TOP_HZ - LAYOUTS[mode].width_hz


AUDIO_HIGH_HZ = audio_high_hz(FT8)
STOP_AFTER_S = 360.0            # the watchdog, WSJT-X's default
REPORT_LOW, REPORT_HIGH = -30, 49
EVEN, ODD = "even", "odd"
SLOTS = (EVEN, ODD)
TOKENS = ("DE", "QRZ", "CQ")    # 0, 1 and 2 of a call field
ENDINGS = ("RRR", "RR73", "73")  # 2, 3 and 4 above the locators
STANDARD_CALL = re.compile(r"[A-Z0-9]{1,2}[0-9][A-Z]{1,3}")
HALTED, ENDED, WATCHDOG = "halted", "ended", "watchdog"


@dataclass(frozen=True)
class Settings:
    """The function's settings (module docstring): its switch, Call CQ's
    mode, tone 0's audio frequency, the slots that it sends in, Auto Seq
    and the watchdog."""

    on: bool = False
    mode: str = FT8
    audio_hz: float = 1_500.0
    slot: str = EVEN
    auto_seq: bool = True
    stop_after_s: float = STOP_AFTER_S

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise ValueError(f"a mode is {' or '.join(MODES)}")
        high = audio_high_hz(self.mode)
        if not (math.isfinite(self.audio_hz) and AUDIO_LOW_HZ <= self.audio_hz <= high):
            raise ValueError(f"the audio frequency is from {AUDIO_LOW_HZ:g} to {high:.0f} Hz")
        if self.slot not in SLOTS:
            raise ValueError(f"a slot is {' or '.join(SLOTS)}")
        if not (math.isfinite(self.stop_after_s) and 60.0 <= self.stop_after_s <= 3_600.0):
            raise ValueError("Stop after is from 1 to 60 minutes")


SETTINGS = Settings()           # the defaults: nothing personal; never read from a file


def _base(call: str) -> str:
    """A standard call sign, six characters, its digit the third."""
    # Its digit the third character, as is, or the second, after a space.
    six = (" " + call if len(call) > 2 and not call[2].isdigit() and call[1].isdigit() else call).ljust(6)
    if (STANDARD_CALL.fullmatch(call) is None or len(six) != 6 or six[2] not in ft8_message.DIGITS
            or any(char not in ft8_message.LETTERS_SPACE for char in six[3:])):
        raise ValueError("a call sign is a standard one: one or two characters, a digit, up to three letters")
    return six


def pack_call(call: str) -> int:
    """A call field's 28 bits: a token, or a standard call sign as the
    paper's Table 1 and ft8_message.py's ``_unpack28`` read it."""
    if call in TOKENS:
        return TOKENS.index(call)
    six = _base(call)
    if six[0] == "Q" and six[1].isalpha():
        raise ValueError("a Q and a letter are how 3X's call signs are packed, which are not sent")
    n = ft8_message.ALPHANUM_SPACE.index(six[0])
    n = n * 36 + ft8_message.ALPHANUM.index(six[1])
    n = n * 10 + ft8_message.DIGITS.index(six[2])
    for char in six[3:]:
        n = n * 27 + ft8_message.LETTERS_SPACE.index(char)
    return ft8_message.NTOKENS + ft8_message.MAX22 + n


def checked_call(call: str) -> str:
    """``call`` where it is a standard call sign that reads back the same
    through ft8_message.py; raises ValueError otherwise."""
    if not isinstance(call, str) or call in TOKENS:
        raise ValueError("not a call sign")
    bits = pack(call, "DE")
    message = ft8_message.unpack(bits, ft8_message.Hashes())
    if message is None or message.to != call:
        raise ValueError("a call sign that does not read back")
    return call


def check_locator(locator: str) -> None:
    """Raises ValueError unless ``locator`` is a locator of four
    characters, upper case."""
    if not (isinstance(locator, str) and len(locator) == 4 and locator == locator.upper()
            and maidenhead.valid(locator)):
        raise ValueError("a locator is four characters, such as JN33")


def _extra(extra: str) -> tuple[int, int]:
    """The R bit and 15 bits of a standard message's last field."""
    if extra == "":
        return 0, ft8_message.MAXGRID4 + 1
    if extra in ENDINGS:
        return 0, ft8_message.MAXGRID4 + 2 + ENDINGS.index(extra)
    if re.fullmatch(r"[A-R]{2}[0-9]{2}", extra):
        value = ((ord(extra[0]) - 65) * 18 + ord(extra[1]) - 65) * 100 + int(extra[2:])
        return 0, value
    match = re.fullmatch(r"(R?)([+-][0-9]{2})", extra)
    if match is not None:
        report = int(match.group(2))
        if REPORT_LOW <= report <= REPORT_HIGH:
            return int(bool(match.group(1))), ft8_message.MAXGRID4 + 35 + report
    raise ValueError(f"not a standard message's field: {extra!r}")


def pack(to: str, de: str, extra: str = "") -> list[int]:
    """A standard message's 77 bits (i3 = 1), the first sent first."""
    ir, igrid = _extra(extra)
    value = pack_call(to) << 1
    value = (value << 28 | pack_call(de)) << 1
    value = (value << 1 | ir) << 15 | igrid
    value = value << 3 | 1
    return [value >> (76 - index) & 1 for index in range(77)]


def generator() -> np.ndarray:
    """The 83 parity bits' rows over the 91 bits that they follow:
    B^-1 A over GF(2), the parity-check matrix being [A | B]."""
    checks = np.zeros((ft8_ldpc.M, ft8_ldpc.N), dtype=np.uint8)
    for column, rows in enumerate(ft8_ldpc.PARITY_COLUMNS):
        checks[np.array(rows) - 1, column] = 1
    work = np.concatenate([checks[:, ft8_ldpc.K:], checks[:, :ft8_ldpc.K]], axis=1)
    for column in range(ft8_ldpc.M):
        pivot = column + int(np.flatnonzero(work[column:, column])[0])
        work[[column, pivot]] = work[[pivot, column]]
        others = np.flatnonzero(work[:, column])
        others = others[others != column]
        work[others] ^= work[column]
    return work[:, ft8_ldpc.M:]


_GENERATOR = generator()


def codeword(bits: list[int], mode: str = FT8) -> np.ndarray:
    """A message's 174 bits: its 77, XORed with FT4's sequence in FT4, the
    CRC's 14, the 83 parity bits."""
    xor = LAYOUTS[mode].protocol.xor
    if xor:
        bits = [bit ^ x for bit, x in zip(bits, xor)]
    crc = ft8_ldpc.crc14(np.array(bits))
    systematic = np.array([*bits, *(crc >> (13 - index) & 1 for index in range(14))], dtype=np.uint8)
    parity = (_GENERATOR.astype(np.int64) @ systematic) % 2
    return np.concatenate([systematic, parity.astype(np.uint8)])


def tones(to: str, de: str, extra: str = "", mode: str = FT8) -> tuple[int, ...]:
    """A standard message's tones: FT8's 79, FT4's 105."""
    return ft8.symbols_of(codeword(pack(to, de, extra), mode), LAYOUTS[mode].protocol)


def _pulse(layout: Layout) -> np.ndarray:
    """The Gaussian frequency pulse over three symbols, centred on the
    second."""
    n = layout.protocol.symbol_samples
    scale = math.pi * math.sqrt(2 / math.log(2)) * layout.bt
    times = (np.arange(3 * n) + 0.5) / n - 1.5
    return np.array([(math.erf(scale * (t + 0.5)) - math.erf(scale * (t - 0.5))) / 2 for t in times])


_PULSES = {mode: _pulse(layout) for mode, layout in LAYOUTS.items()}


def audio(symbols: tuple[int, ...], audio_hz: float, mode: str = FT8) -> np.ndarray:
    """The GFSK audio of a mode's tones at 12 kHz, tone 0 at ``audio_hz``,
    of unit amplitude, its ends ramped: FT8's over an eighth of a symbol,
    FT4's over its ramp symbols."""
    layout, pulse = LAYOUTS[mode], _PULSES[mode]
    n, count = layout.protocol.symbol_samples, len(symbols)
    unit = 2 * math.pi * layout.tone_hz / ft8.RATE_HZ
    steps = np.zeros((count + 2) * n)
    for index, tone in enumerate(symbols):
        steps[index * n:(index + 3) * n] += unit * tone * pulse
    # The first and last tones held a symbol beyond each end, so that no step leaps.
    steps[:2 * n] += unit * symbols[0] * pulse[n:]
    steps[count * n:(count + 2) * n] += unit * symbols[-1] * pulse[:2 * n]
    steps = steps[n:(count + 1) * n] + 2 * math.pi * audio_hz / ft8.RATE_HZ
    sound = np.sin(np.cumsum(steps) - steps[0])
    ramp = layout.ramp
    shape = (1 - np.cos(np.pi * np.arange(ramp) / ramp)) / 2
    sound[:ramp] *= shape
    sound[-ramp:] *= shape[::-1]
    return sound


def messages(call: str, locator: str, them: str | None,
             report_db: int | None) -> tuple[tuple[str, str, str], ...]:
    """The six messages' fields, to, from and the last, for the station's
    ``call`` and ``locator``, the other station's call sign, ``them``,
    and the report sent; ``THEM`` and 0 dB stand for what is not known
    yet."""
    other = them or "THEM"
    sent = f"{_report(report_db):+03d}"
    return (("CQ", call, locator), (other, call, locator), (other, call, sent),
            (other, call, "R" + sent), (other, call, "RR73"), (other, call, "73"))


def _report(snr_db: float | None) -> int:
    """A report: the SNR heard, rounded, within the messages' range."""
    if snr_db is None or not math.isfinite(snr_db):
        return 0
    return int(min(REPORT_HIGH, max(REPORT_LOW, round(snr_db))))


def slot_of(t0_s: float, mode: str = FT8) -> str:
    """The parity of the slot that begins at ``t0_s``, a multiple of the
    mode's slot of UTC, 15 s in FT8, 7.5 s in FT4."""
    return SLOTS[int(round(t0_s / LAYOUTS[mode].slot_s)) % 2]


class Qso:
    """A QSO on its caller's clock (module docstring): its mode, the next
    message and the slots it goes in, armed by Call CQ and Reply alone,
    moved on by Auto Seq, stopped by Halt, the watchdog or its end. It
    sends nothing itself."""

    def __init__(self, settings: Settings = SETTINGS) -> None:
        self.settings = settings
        self.mode = settings.mode
        self.slot = settings.slot
        self.them: str | None = None
        self.report_db: int | None = None       # the report that it sends
        self.heard_db: int | None = None        # the report that the other station sent
        self.next: int | None = None            # the message to send, 1 to 6
        self.waits = False                      # Tx5 sent: not again unless the other station asks for it
        self.armed_s: float | None = None       # the last Call CQ or Reply, for the watchdog
        self.stopped: str | None = None         # why it stopped: halted, ended or the watchdog

    @property
    def armed(self) -> bool:
        return self.next is not None and self.armed_s is not None

    def call_cq(self, now_s: float) -> None:
        """Call CQ: Tx1 in the settings' mode, in the slots of their
        parity."""
        self.them = self.report_db = self.heard_db = None
        self.mode, self.slot = self.settings.mode, self.settings.slot
        self._arm(1, now_s)

    def reply(self, message: ft8_message.Message, snr_db: float, t0_s: float, now_s: float,
              mode: str = FT8) -> None:
        """Reply on a CQ heard in ``mode`` in the slot that began at
        ``t0_s``: its sender's call sign alone, checked; Tx2 in that mode,
        whatever the settings' Mode, in the other parity's slots. Raises
        ValueError, changing nothing, for any other message."""
        if mode not in MODES:
            raise ValueError(f"a mode is {' or '.join(MODES)}")
        if message.kind != ft8_message.STANDARD or not ft8_message.calls_cq(message.to):
            raise ValueError("Reply answers a CQ")
        them = checked_call(message.de)
        self.them, self.report_db, self.heard_db = them, _report(snr_db), None
        self.mode, self.slot = mode, SLOTS[1 - SLOTS.index(slot_of(t0_s, mode))]
        self._arm(2, now_s)

    def halt(self) -> None:
        """Halt: nothing more is sent until Call CQ or Reply."""
        self._stop(HALTED)

    def _arm(self, number: int, now_s: float) -> None:
        self.next, self.waits, self.armed_s, self.stopped = number, False, now_s, None

    def _stop(self, why: str) -> None:
        self.next, self.waits, self.armed_s, self.stopped = None, False, None, why

    def heard(self, message: ft8_message.Message, snr_db: float, call: str, now_s: float,
              mode: str = FT8) -> None:
        """Auto Seq on a message heard in ``mode``, for the station's
        ``call``: the next message as the other station answers in the
        QSO's mode, only while armed and before the watchdog."""
        self._watch(now_s)
        if not (self.settings.auto_seq and self.armed) or message.kind != ft8_message.STANDARD:
            return
        if mode != self.mode:
            return
        if message.to != call:
            return
        try:
            sender = checked_call(message.de)
        except ValueError:
            return
        extra = message.extra
        roger = message.report is not None and extra.startswith("R")
        report = message.report is not None and not roger
        if self.next == 1:
            if message.locator is not None or report:       # its report at once, its locator left out
                self.them, self.report_db = sender, _report(snr_db)
                self.heard_db, self.next = message.report, 4 if report else 3
            return
        if sender != self.them:
            return
        if extra == "73":
            self._stop(ENDED)
        elif self.next == 2 and report:
            self.heard_db, self.next = message.report, 4
        elif self.next in (3, 5) and roger:                 # its report again: it did not hear Tx5
            self.heard_db, self.next, self.waits = message.report, 5, False
        elif self.next == 4 and extra in ("RRR", "RR73"):
            self.next = 6

    def _watch(self, now_s: float) -> None:
        if self.armed_s is not None and now_s - self.armed_s > self.settings.stop_after_s:
            self._stop(ENDED if self.waits else WATCHDOG)

    def due(self, t0_s: float, now_s: float) -> int | None:
        """The message to send in the slot that begins at ``t0_s``, or
        None: disarmed, stopped by the watchdog, Tx5 sent, or a slot of
        the other parity."""
        self._watch(now_s)
        if not self.armed or self.waits or slot_of(t0_s, self.mode) != self.slot:
            return None
        return self.next

    def sent(self, number: int) -> None:
        """A message sent: Tx6 ends the QSO, and Tx5 all but ends it, sent
        again only if the other station asks (``heard``)."""
        if number == 6:
            self._stop(ENDED)
        elif number == 5:
            self.waits = True


def licensed(station: transmit.Station, low_hz: float, high_hz: float, plan: BandPlan) -> bool:
    """Whether ``low_hz`` to ``high_hz`` lies within one of the station's
    bands."""
    bands = [band for band in (plan.amateur_band(short) for short in station.bands) if band is not None]
    return any(band.from_hz <= low_hz and high_hz <= band.to_hz for band in bands)


def send(radio: int, dial_hz: float, plan: BandPlan, qso: Qso, t0_s: float, now_s: float,
         station: transmit.Station = transmit.STATION, settings: Settings = SETTINGS, *,
         sender: voice.Voice | None = None, device: str = "", remote: bool = False) -> str | None:
    """Asks to send, from ``radio`` at the dial ``dial_hz`` of the QSO's
    mode, the message that ``qso`` gives the slot beginning at ``t0_s``
    (module docstring); returns why it may not: the function's own
    refusal, ``transmit.request``'s, or past it ``sender``'s."""
    if not settings.on:
        return "the function is off"
    if not station.call_sign:
        return "no call sign"
    try:
        checked_call(station.call_sign)
    except ValueError:
        return "the call sign is not a standard one"
    if not station.locator:
        return "no locator"
    try:
        check_locator(station.locator)
    except ValueError:
        return "the locator is not one"
    number = qso.due(t0_s, now_s)
    if number is None:
        return "stopped by Stop after" if qso.stopped == WATCHDOG else "nothing to send in this slot"
    if settings.audio_hz > audio_high_hz(qso.mode):
        return f"the audio frequency is above {audio_high_hz(qso.mode):.0f} Hz in {qso.mode}"
    low = dial_hz + settings.audio_hz
    if not licensed(station, low, low + LAYOUTS[qso.mode].width_hz, plan):
        return "its signal lies outside the licence's bands"
    fields = messages(station.call_sign, station.locator, qso.them, qso.report_db)[number - 1]
    sound = audio(tones(*fields, mode=qso.mode), settings.audio_hz, qso.mode)
    where = voice.Planned(dial_hz, "USB", 0, None)
    refusal = transmit.request(ID, PLUGIN_ID, radio, sound.tobytes())
    if refusal or sender is None:       # always refused while Radiolack does not transmit
        return refusal
    result = sender.image(device, remote, station, where, plan, LEVEL * sound, function=qso.mode.lower())
    if result is None:
        qso.sent(number)
    return result
