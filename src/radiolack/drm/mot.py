"""The slideshow (docs/design/later-milestones.md, section 6, pull request
7b), written from ETSI EN 301 234 V2.1.1 (MOT) and TS 101 499 V3.2.1 (the
slideshow) alone: a station's images, each an MOT object in MOT header
mode.

`header` reads an MOT header's core and extension (EN 301 234, 6.1 and
6.2), `Reassembly` gathers an MOT entity's segments (5.1), and
`Slideshow` keeps one service's images as TS 101 499's simple profile
does in its normal mode (5.2, 9.1): the latest image received held, shown
at its TriggerTime, at once for "NOW", once a header update sets one
(6.3), until its ExpireTime. Only JPEG and PNG images are kept, their
kind told by their first bytes and never by the type that the station
declares (6.2.3); another image is refused, which the state says. An
object that stops coming is let go after `STALE_S`. The MOT directory
(data groups 6 and 7), scrambled bodies (5), compressed objects and the
URLs (ClickThroughURL, AlternativeLocationURL) are left out: Radiolack
never follows a broadcast's link.
"""

from __future__ import annotations

from dataclasses import dataclass

from .packets import DataGroup

USER_TYPE = 0x002
"""TS 101 756, table 16: the slideshow's user application type."""

MAX_IMAGE = 460_800
"""TS 101 499, 9.2.2: an image's bytes that a receiver decodes at most;
larger ones are left out."""

HEADER, BODY = 3, 4
"""EN 301 234, 5.1.2 and 5.1.4: the data group types of an MOT header and
of an unscrambled MOT body."""

IMAGE, MOT_TRANSPORT = 2, 5
"""TS 101 756, table 17: the content types of images and of MOT's own."""

SIGNATURES = {"jpeg": b"\xff\xd8\xff", "png": b"\x89PNG\r\n\x1a\n"}
"""How the images that the slideshow shows begin, JPEG's and PNG's (TS
101 499, 6.2.3): their bytes alone tell their kind."""

STALE_S = 600.0
"""How long an object's segments wait for the next before they are let
go: a slideshow's image may take minutes at DRM's data rates."""

HEADER_UPDATE = 0
"""TS 101 756, table 17: MOT transport's header update subtype."""

EXPIRE_TIME, TRIGGER_TIME, CONTENT_NAME, COMPRESSION_TYPE, CA_INFO = 0x04, 0x05, 0x0C, 0x11, 0x23
"""EN 301 234, table 2, and TS 101 499, table 3: the parameters read."""

_MJD_UNIX = 40_587
"""The Modified Julian Date of 1970-01-01."""

NOW = "now"
"""A TriggerTime whose validity flag is 0 (EN 301 234, 6.2.4.1)."""


@dataclass(frozen=True)
class Header:
    """An MOT header's core (EN 301 234, 6.1) and the parameters that the
    slideshow reads (TS 101 499, 6.2)."""
    body_size: int
    content_type: int
    content_subtype: int
    name: bytes | None
    trigger: float | str | None
    """The TriggerTime: a Unix time, `NOW`, or None when absent."""
    expire: float | None
    """The ExpireTime, a Unix time, or None."""
    transformed: bool
    """Whether the body is compressed or scrambled, which the slideshow
    leaves out."""


def _time(field: bytes) -> float | str | None:
    """A time parameter (EN 301 234, 6.2.4.1): `NOW`, a Unix time, or
    None when cut short."""
    if len(field) < 4:
        return None
    if not field[0] & 0x80:
        return NOW
    value = int.from_bytes(field[:4], "big")
    mjd = value >> 14 & 0x1FFFF
    long = bool(value >> 11 & 1)
    hours, minutes = value >> 6 & 0x1F, value & 0x3F
    seconds = 0
    if long:
        if len(field) < 6:
            return None
        seconds = field[4] >> 2
    if hours > 23 or minutes > 59 or seconds > 59:
        return None
    return (mjd - _MJD_UNIX) * 86_400.0 + hours * 3_600 + minutes * 60 + seconds


def header(data: bytes) -> Header | None:
    """The MOT header that ``data`` holds whole, or None when it is
    malformed: a size that disagrees, a parameter cut short."""
    if len(data) < 7:
        return None
    core = int.from_bytes(data[:7], "big")
    body_size, header_size = core >> 28, core >> 15 & 0x1FFF
    content_type, content_subtype = core >> 9 & 0x3F, core & 0x1FF
    if header_size != len(data):
        return None
    name = trigger = expire = None
    transformed = False
    position = 7
    while position < len(data):
        first = data[position]
        pli, parameter = first >> 6, first & 0x3F
        position += 1
        if pli == 0:
            length = 0
        elif pli == 1:
            length = 1
        elif pli == 2:
            length = 4
        else:
            if position >= len(data):
                return None
            length = data[position] & 0x7F
            position += 1
            if data[position - 1] & 0x80:
                if position >= len(data):
                    return None
                length = length << 8 | data[position]
                position += 1
        field = data[position:position + length]
        if len(field) < length:
            return None
        position += length
        if parameter == CONTENT_NAME and len(field) >= 2:
            name = field[1:]
        elif parameter == TRIGGER_TIME:
            trigger = _time(field)
        elif parameter == EXPIRE_TIME:
            expired = _time(field)
            expire = expired if isinstance(expired, float) else None
        elif parameter in (COMPRESSION_TYPE, CA_INFO):
            transformed = True
    return Header(body_size, content_type, content_subtype, name, trigger, expire, transformed)


class Reassembly:
    """An MOT entity's segments (EN 301 234, 5.1), gathered by their
    numbers under one TransportId, the entity whole once its last segment
    and every one before it came."""

    def __init__(self, transport_id: int, limit: int, now: float) -> None:
        self.transport_id = transport_id
        self.last_s = now
        """When its latest segment came."""
        self._limit = limit
        self._segments: dict[int, bytes] = {}
        self._last: int | None = None
        self._size = 0

    def take(self, number: int, last: bool, segment: bytes, now: float) -> bytes | None:
        """Keep a segment; the entity once whole, else None. Segments
        beyond the limit's bytes leave the entity out."""
        self.last_s = now
        if number in self._segments or self._last is not None and number > self._last:
            return None
        self._size += len(segment)
        if self._size > self._limit:
            self._segments.clear()
            self._last = -1         # nothing more is kept under this TransportId
            return None
        self._segments[number] = segment
        if last:
            self._last = number
        if self._last is None or len(self._segments) != self._last + 1:
            return None
        return b"".join(self._segments[n] for n in range(self._last + 1))


def kind(body: bytes) -> str | None:
    """``jpeg`` or ``png`` as ``body``'s first bytes tell, or None."""
    return next((name for name, signature in SIGNATURES.items() if body.startswith(signature)), None)


def segment(group: DataGroup) -> tuple[int, bool, int, bytes] | None:
    """An MOT segment's TransportId, last flag, number and bytes, from a
    data group laid out as EN 301 234, 5.1, has it, or None."""
    if group.segment is None or group.transport_id is None or len(group.data) < 2:
        return None
    size = int.from_bytes(group.data[:2], "big") & 0x1FFF
    data = group.data[2:]
    if size != len(data):
        return None
    last, number = group.segment
    return group.transport_id, last, number, data


@dataclass(frozen=True)
class Slide:
    """An image of the slideshow."""
    name: bytes
    kind: str
    data: bytes
    expire: float | None


class Slideshow:
    """One service's slideshow: the image held, the one shown, and a count
    of those shown, which names each for the interface."""

    def __init__(self) -> None:
        self._header: Reassembly | None = None
        self._body: Reassembly | None = None
        self._headers: dict[int, Header] = {}       # the latest header received, by TransportId
        self._bodies: dict[int, bytes] = {}         # a body whole before its header, by TransportId
        self._held: Slide | None = None
        self._due: float | None = None              # when the image held shows, if it is to
        self.shown: Slide | None = None
        self.count = 0
        """The slides shown since the start, the latest's id."""
        self.refused = False
        """Whether the latest image whole was of a format not shown."""

    def take(self, group: DataGroup, now: float) -> bool:
        """Read a data group received at the Unix time ``now``; whether
        the slide shown changed."""
        found = segment(group) if group.kind in (HEADER, BODY) else None
        if found is None:
            return self.tick(now)
        transport_id, last, number, data = found
        if group.kind == HEADER:
            if self._header is None or self._header.transport_id != transport_id:
                self._header = Reassembly(transport_id, 0x1FFF, now)
            whole = self._header.take(number, last, data, now)
            if whole is not None:
                parsed = header(whole)
                if parsed is not None:
                    if parsed.content_type == MOT_TRANSPORT and parsed.content_subtype == HEADER_UPDATE:
                        self._update(parsed, now)
                    else:
                        self._headers = {transport_id: parsed}
                        if transport_id in self._bodies:
                            self._complete(parsed, self._bodies.pop(transport_id), now)
        else:
            if self._body is None or self._body.transport_id != transport_id:
                # A new object: the one under way is left out (7.1).
                self._body = Reassembly(transport_id, MAX_IMAGE, now)
                self._bodies.clear()
            whole = self._body.take(number, last, data, now)
            if whole is not None:
                parsed = self._headers.get(transport_id)
                if parsed is None:
                    self._bodies = {transport_id: whole}
                else:
                    self._complete(parsed, whole, now)
        return self.tick(now)

    def _complete(self, parsed: Header, body: bytes, now: float) -> None:
        """An object whole: held when it is an image that the slideshow
        takes (TS 101 499, 9.1.2), replacing the one held. An object
        repeated as it was changes nothing."""
        if parsed.content_type != IMAGE or parsed.transformed or parsed.name is None \
                or len(body) != parsed.body_size:
            return
        found = kind(body)
        self.refused = found is None
        if found is None:
            return
        slide = Slide(parsed.name, found, body, parsed.expire)
        if slide == self._held and parsed.trigger != NOW:
            return
        self._held = slide
        self._trigger(parsed.trigger, now)

    def _update(self, parsed: Header, now: float) -> None:
        """A header update (EN 301 234, 7.1.3; TS 101 499, 6.3): a new
        TriggerTime for the image held, matched by its ContentName."""
        if self._held is not None and parsed.name == self._held.name and parsed.trigger is not None:
            self._trigger(parsed.trigger, now)

    def _trigger(self, trigger: float | str | None, now: float) -> None:
        """TS 101 499, table 2: "NOW" shows the image held at once, a time
        to come at that time, within the second; a time past, or none,
        holds it without showing it."""
        if trigger == NOW:
            self._due = now
        elif isinstance(trigger, float) and trigger > now - 1.0:
            self._due = trigger
        else:
            self._due = None

    def tick(self, now: float) -> bool:
        """Show the image held once it is due, and drop the one shown past
        its ExpireTime (5.3.4); whether the slide shown changed."""
        changed = False
        if self._header is not None and now - self._header.last_s > STALE_S:
            self._header = None
        if self._body is not None and now - self._body.last_s > STALE_S:
            self._body = None
            self._bodies.clear()
        if self._held is not None and self._due is not None and self._due <= now:
            self._due = None
            if self._held != self.shown:     # a repetition of the slide shown changes nothing
                self.shown = self._held
                self.count += 1
                changed = True
        if self.shown is not None and self.shown.expire is not None and now >= self.shown.expire:
            self.shown = None
            self._held = None
            changed = True
        return changed
