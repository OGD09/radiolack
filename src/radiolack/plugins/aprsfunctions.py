"""APRS's transmit functions (docs/design/outputs-and-transmit.md,
Inventory and The path, step 1), built behind the gate and never reached
while it is shut: Radiolack does not transmit.

``Functions`` gives the frames that a station's functions would send,
each with its function's id, without sending any: the caller checks each
(transmit.check, which refuses a function switched off, a frame whose
source is not the station's call sign and a frequency outside the
licence's bands) and queues it (transmit.Channel), which the tests drive
into a collecting sink. Its settings (``Settings``) keep their defaults,
which ship without anything personal: no setting, file or client changes
them while transmission is off, and the store neither reads nor writes
them.

- The position beacon (``beacon``): the station's position, the
  antenna's, every ``interval_s``, 30 minutes by default and 10 at least,
  with its symbol, a house by default, its comment, empty, and its path,
  ``WIDE1-1``; the first as soon as it is due, none without a position.
- Acknowledgements (``heard``): an ``ack`` to every copy of a numbered
  message addressed to the station's call sign, its SSID 0, as the APRS
  reference asks; a reply-ack's number (``{MM}AA``) acknowledged as its
  first part.
- Messages (``message``): a numbered message to an addressee, sent again
  until acknowledged, 30 s after, then twice as long each time, five
  times in all (``due``); an acknowledgement heard ends it.
- Digipeating (``heard``): the frames whose next digipeater is the
  station's call sign or ``WIDE1-1``, as ax25.digipeated gives them, each
  once within 30 s, a copy heard again then left alone, as Direwolf does.
- Frames from KISS programs go to the seam as they are (aprs.KissClient).

Every frame's source is the station's call sign, its destination
``TOCALL``, APRS's experimental prefix ``APZ`` until a software's own is
registered.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from . import ax25
from .aprs import ack_field, message_field, position_field

TOCALL = "APZRLK"               # APZ: experimental, in the APRS reference's destinations
BEACON_S = 30 * 60.0
BEACON_LEAST_S = 10 * 60.0
RETRY_S = 30.0                  # a message's first retry; each next twice as long
SENDS = 5                       # a message's sends, at most
DUPLICATE_S = 30.0              # a frame digipeated is left alone this long after
NUMBERS = 100_000               # messages are numbered 1 to 99999, round and round

Frame = tuple[str, bytes]       # a function's id, as plugins/aprs.py's PLUGIN declares it, and its frame


@dataclass(frozen=True)
class Settings:
    """The functions' settings, their defaults (module docstring): the
    beacon's interval, symbol (its table and code), comment and path, and
    the path of the station's messages and acknowledgements."""

    interval_s: float = BEACON_S
    table: str = "/"
    code: str = "-"
    comment: str = ""
    path: tuple[str, ...] = ("WIDE1-1",)
    message_path: tuple[str, ...] = ("WIDE1-1",)

    def __post_init__(self) -> None:
        if not self.interval_s >= BEACON_LEAST_S:
            raise ValueError(f"a beacon's interval is {BEACON_LEAST_S / 60:g} minutes at least")


SETTINGS = Settings()


@dataclass
class _Pending:
    frame: bytes
    sends: int
    next_s: float


class Functions:
    """A station's APRS functions (module docstring), for ``call_sign``,
    without SSID; ``position`` gives the antenna's, latitude and longitude,
    or None while it is not set."""

    def __init__(self, call_sign: str, position: Callable[[], tuple[float, float] | None],
                 settings: Settings = SETTINGS) -> None:
        ax25.address(call_sign)
        self._call_sign = call_sign
        self._position = position
        self._settings = settings
        self._beacon_s: float | None = None
        self._number = 0
        self._pending: dict[tuple[str, str], _Pending] = {}       # by addressee and number
        self._repeated: dict[bytes, float] = {}                   # a digipeated frame's content: when

    def _frame(self, path: tuple[str, ...], information: bytes) -> bytes:
        return ax25.ui_frame(TOCALL, self._call_sign, path, information)

    def beacon(self, now: float) -> Frame | None:
        """The position beacon, once due and while the position is set."""
        if self._beacon_s is not None and now < self._beacon_s + self._settings.interval_s:
            return None
        position = self._position()
        if position is None:
            return None
        self._beacon_s = now
        settings = self._settings
        information = position_field(*position, settings.table, settings.code, settings.comment)
        return "beacon", self._frame(settings.path, information)

    def message(self, addressee: str, text: str, now: float) -> Frame:
        """A numbered message to ``addressee``, sent again until
        acknowledged (``due``)."""
        self._number = self._number % (NUMBERS - 1) + 1
        number = str(self._number)
        frame = self._frame(self._settings.message_path, message_field(addressee, text, number))
        self._pending[(addressee, number)] = _Pending(frame, 1, now + RETRY_S)
        return "messages", frame

    def due(self, now: float) -> list[Frame]:
        """The beacon and the messages' retries due at ``now``."""
        frames: list[Frame] = []
        beacon = self.beacon(now)
        if beacon is not None:
            frames.append(beacon)
        for key, pending in list(self._pending.items()):
            if now < pending.next_s:
                continue
            frames.append(("messages", pending.frame))
            pending.sends += 1
            pending.next_s = now + RETRY_S * 2 ** (pending.sends - 1)
            if pending.sends >= SENDS:
                del self._pending[key]
        return frames

    def heard(self, packet: ax25.Packet, now: float) -> list[Frame]:
        """What the station answers to ``packet``: an acknowledgement, a
        digipeated copy; an acknowledgement of one of its messages ends
        that message's retries."""
        frames: list[Frame] = []
        source = str(packet.source)
        if packet.source.call_sign != self._call_sign:
            addressed = _addressed(packet.information)
            if addressed is not None:
                addressee, text = addressed
                if addressee == self._call_sign:
                    body, _, number = text.partition("{")
                    if body.startswith("ack") and not number:
                        self._pending.pop((source, body[3:].partition("}")[0].strip()), None)
                    elif number and not body.startswith("rej"):
                        try:
                            frames.append(("acks", self._frame(self._settings.message_path,
                                                               ack_field(source, number.partition("}")[0].strip()))))
                        except ValueError:
                            pass        # a number that APRS's acknowledgement cannot carry
        repeated = ax25.digipeated(packet, self._call_sign)
        if repeated is not None:
            content = repeated[:7 * 2] + packet.information
            self._repeated = {key: at for key, at in self._repeated.items() if at > now - DUPLICATE_S}
            if content not in self._repeated:
                self._repeated[content] = now
                frames.append(("digipeating", repeated))
        return frames


def _addressed(information: bytes) -> tuple[str, str] | None:
    """A message's addressee and text, or None for any other packet."""
    if len(information) < 11 or information[:1] != b":" or information[10:11] != b":":
        return None
    try:
        text = information.decode("ascii")
    except UnicodeDecodeError:
        return None
    return text[1:10].strip(), text[11:]
