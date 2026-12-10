"""DRM's text message (ES 201 980, 6.5): the station's short text, carried
four bytes per frame at the end of the audio stream.

Four bytes of 0xFF start a segment: a 16-bit header, up to 16 bytes of
UTF-8 and a CRC-16 over both, cut into four-byte pieces, the last padded
with zeros. Up to eight segments make a message, the toggle bit changing
with the message; a command segment may clear it. A message is shown once
every segment between its first and its last came through whole.
"""

from __future__ import annotations

from .coding import CRC16, crc_bytes

START = b"\xff\xff\xff\xff"
CLEAR = 0b0001
"""The command that clears the display."""


class TextMessage:
    """Gathers a stream's four-byte pieces into its current message."""

    def __init__(self) -> None:
        self.message: str | None = None
        """The latest whole message, "" once cleared, None before any."""
        self._segment: bytearray | None = None
        self._toggle: int | None = None
        self._segments: dict[int, bytes] = {}
        self._last: int | None = None

    def reset(self) -> None:
        """Forgets the pieces under way, as when frames were lost."""
        self._segment = None

    def take(self, piece: bytes) -> None:
        """One frame's four bytes."""
        if len(piece) != 4:
            raise ValueError("a text message piece is four bytes")
        if piece == START:
            self._segment = bytearray()
            return
        if self._segment is None:
            return
        self._segment += piece
        if len(self._segment) < 2:
            return
        header = self._segment[0] << 8 | self._segment[1]
        command = header >> 12 & 1
        length = 0 if command else (header >> 8 & 0xF) + 1
        if command and header >> 8 & 0xF != CLEAR:
            length = None       # another command, such as DL Plus: its body's length is not known here
        if length is None:
            self._segment = None
            return
        whole = 2 + length + 2
        if len(self._segment) < whole:
            return
        segment = bytes(self._segment[:whole])
        self._segment = None
        if crc_bytes(segment[:-2], *CRC16) != int.from_bytes(segment[-2:], "big"):
            return
        self._accept(header, segment[2:-2])

    def _accept(self, header: int, body: bytes) -> None:
        toggle, first, last, command = header >> 15 & 1, header >> 14 & 1, header >> 13 & 1, header >> 12 & 1
        if command:
            self.message = ""
            self._segments = {}
            return
        number = 0 if first else header >> 4 & 0x7
        if not first and number == 0:
            return          # reserved
        if toggle != self._toggle:
            self._toggle = toggle
            self._segments = {}
            self._last = None
        self._segments[number] = body
        if last:
            self._last = number
        if self._last is not None and all(n in self._segments for n in range(self._last + 1)):
            text = b"".join(self._segments[n] for n in range(self._last + 1))
            self.message = text.decode("utf-8", errors="replace")
