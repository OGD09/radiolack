"""Journaline (docs/design/later-milestones.md, section 6, pull request 7a),
written from ETSI TS 102 979 V1.1.1 alone: a station's pages of text,
menus and messages, each a JML object carried whole in one MSC data group
(8.1.1 and 8.2).

`parse` reads an object: its header (5.2), its content section, deflated
or not, into blocks by the JML codes (5.3.1), the escape sequences read
for their length, line breaks kept, the timeouts' data sections read and
the rest left out (5.3.2). `Journaline` keeps a service's objects, the
latest of each, until their timeout or a cap, and gives each as a page
for the interface. The management data's table of contents (section 6),
optional for a receiver, is left out.
"""

from __future__ import annotations

import calendar
import zlib
from dataclasses import dataclass
from typing import Any

from .packets import DataGroup

USER_TYPE = 0x44A
"""TS 101 756, table 16: Journaline's user application type."""

MAX_OBJECT = 4_092
"""5.1: an object's bytes at most, its content uncompressed."""

MAX_OBJECTS = 2_048
"""The objects kept, the oldest received going first beyond."""

KINDS = {1: "menu", 2: "text", 3: "title", 4: "list"}
"""5.2: the object types."""

_EPOCH_2000 = calendar.timegm((2000, 1, 1, 0, 0, 0))


@dataclass(frozen=True)
class Item:
    """A menu's link item: the object that it opens and its text."""
    target: int
    text: str


@dataclass(frozen=True)
class JmlObject:
    object_id: int
    kind: str
    static: bool
    revision: int
    title: str
    body: str | None = None
    items: tuple[Item, ...] = ()
    rows: tuple[tuple[str, ...], ...] = ()
    relative_s: float | None = None
    """The relative timeout, from each reception (DS type 2)."""
    absolute_s: float | None = None
    """The absolute timeout, as a Unix time (DS type 1)."""


def _content(data: bytes) -> tuple[list[tuple[int, bytearray, int | None]], float | None, float | None] | None:
    """The content section's blocks, each its JML code, its text's bytes,
    with a list item's columns split by 0x05 and line breaks as newlines,
    and a link item's target, then the relative and absolute timeouts;
    None when an escape sequence runs past the end."""
    blocks: list[tuple[int, bytearray, int | None]] = []
    current: tuple[int, bytearray, int | None] | None = None
    relative = absolute = None
    position = 0
    while position < len(data):
        byte = data[position]
        position += 1
        if byte in (1, 3, 4):
            current = (byte, bytearray(), None)
            blocks.append(current)
        elif byte == 2:
            if position + 2 > len(data):
                return None
            current = (byte, bytearray(), int.from_bytes(data[position:position + 2], "big"))
            blocks.append(current)
            position += 2
        elif byte == 0:
            current = None
        elif byte == 5:
            if current is not None:
                current[1].append(5)
        elif byte < 0x10:
            pass                        # a JML code unknown: the block goes on
        elif byte == 0x10:
            if current is not None:
                current[1].extend(b"\n")
        elif byte in (0x1A, 0x1B):
            if position >= len(data):
                return None
            size = data[position] + 1
            payload = data[position + 1:position + 1 + size]
            if len(payload) < size:
                return None
            position += 1 + size
            if byte == 0x1A and len(payload) >= 1:
                kind, value = payload[0], payload[1:]
                if kind == 1 and len(value) >= 3:
                    absolute = _EPOCH_2000 + int.from_bytes(value[:3], "big") * 900.0
                elif kind == 2 and len(value) >= 2:
                    relative = int.from_bytes(value[:2], "big") * 60.0
        elif byte in (0x1C, 0x1D):
            position += 1               # an extended code, none defined
        elif byte < 0x20:
            pass                        # word breaks, highlights and the reserved codes
        elif current is not None:
            current[1].append(byte)
    return blocks, relative, absolute


def _text(raw: bytes) -> str:
    return raw.replace(b"\x05", b" ").decode("utf-8", "replace").strip()


def parse(data: bytes, extended: int = 0) -> JmlObject | None:
    """The JML object that a data group's data field carries, whose
    extended header has ``extended`` bytes; None when it is not one that
    may be shown: too short or long, of an unknown type, compressed
    otherwise than by deflate, or without a title."""
    if len(data) < 3 + extended or len(data) > MAX_OBJECT:
        return None
    object_id = int.from_bytes(data[:2], "big")
    description = data[2]
    kind = KINDS.get(description >> 5)
    if kind is None:
        return None
    content = data[3 + extended:]
    if description & 0x08:
        if not content or content[0] != 0x08:
            return None
        inflater = zlib.decompressobj(-12)
        try:
            content = inflater.decompress(content[1:], MAX_OBJECT + 1)
        except zlib.error:
            return None
        if len(content) + 3 + extended > MAX_OBJECT or inflater.unconsumed_tail:
            return None
    read = _content(content)
    if read is None:
        return None
    blocks, relative, absolute = read
    if not blocks or blocks[0][0] != 1 or not _text(blocks[0][1]):
        return None
    title = _text(blocks[0][1])
    body = None
    items: list[Item] = []
    rows: list[tuple[str, ...]] = []
    for code, raw, target in blocks[1:]:
        if code == 2 and kind == "menu" and target is not None:
            items.append(Item(target, _text(raw)))
        elif code == 3 and kind == "text" and body is None:
            body = raw.replace(b"\x05", b" ").decode("utf-8", "replace").strip()
        elif code == 4 and kind == "list":
            rows.append(tuple(_text(bytes(column)) for column in raw.split(b"\x05")))
    return JmlObject(object_id=object_id, kind=kind, static=bool(description & 0x10), revision=description & 7,
                     title=title, body=body, items=tuple(items), rows=tuple(rows), relative_s=relative,
                     absolute_s=absolute)


class Journaline:
    """A Journaline service's objects, as they come."""

    def __init__(self, data: bytes = b""):
        self.signalling = data
        """The user application data that the SDC gave."""
        # 8.1.2: the version, the extended header's length and the point of entry.
        self.extended = data[1] if len(data) >= 2 else 0
        self.entry = int.from_bytes(data[2:4], "big") if len(data) >= 4 else 0
        self._objects: dict[int, tuple[bytes, JmlObject, float | None]] = {}
        self.revision = 0
        """Counts the changes of the objects kept."""

    def take(self, group: DataGroup, now: float) -> bool:
        """Keep the object that ``group`` carries, received at the Unix
        time ``now``; whether the objects kept changed. A data group
        otherwise than 8.1.1 lays it out is left out, as is the
        management data."""
        if group.extension or not group.crc or group.segment is not None or group.user_access or group.kind != 0:
            return False
        jml = parse(group.data, self.extended)
        if jml is None:
            return False
        expiry = None
        if jml.absolute_s is not None:
            expiry = jml.absolute_s
        elif jml.relative_s is not None:
            expiry = now + jml.relative_s
        kept = self._objects.pop(jml.object_id, None)
        self._objects[jml.object_id] = (group.data, jml, expiry)
        if kept is not None and kept[0] == group.data:
            return False
        while len(self._objects) > MAX_OBJECTS:
            del self._objects[next(iter(self._objects))]
        self.revision += 1
        return True

    def __len__(self) -> int:
        return len(self._objects)

    def _present(self, object_id: int, now: float) -> JmlObject | None:
        kept = self._objects.get(object_id)
        if kept is None or kept[2] is not None and now >= kept[2]:
            return None
        return kept[1]

    def page(self, object_id: int, now: float) -> dict[str, Any] | None:
        """The object ``object_id`` as the interface shows it
        (docs/design/protocol.md, the ``drm_page`` message), or None when
        it has not come or has timed out."""
        jml = self._present(object_id, now)
        if jml is None:
            return None
        return {"id": jml.object_id, "kind": jml.kind, "title": jml.title, "body": jml.body,
                "items": [{"id": item.target, "text": item.text,
                           "received": self._present(item.target, now) is not None} for item in jml.items],
                "rows": [list(row) for row in jml.rows], "revision": jml.revision}
