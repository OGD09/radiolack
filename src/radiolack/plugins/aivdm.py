"""AIS's NMEA sentences (docs/design/plugins.md, AIS's decoding, The NMEA
sentences, pull request 7): a frame's data as the ``!AIVDM`` sentences
that IEC 61162-1 and ITU-R M.1371's receivers give, which gpsd, OpenCPN,
pyais and AIS-catcher read.

A frame's bits, first bit first, are armoured six at a time into
characters (``armour``), the last group padded with zeros, its fill bits
named; a payload longer than ``PAYLOAD_MAX`` characters is cut into
sentences, each with the count, its number, a sequential message ID of
0 to 9 shared by its sentences (``Sentences``) and the AIS channel, A or
B, the fill bits on the last alone, so that no sentence exceeds the 82
characters that NMEA allows, its line ending included. Each sentence
ends with its checksum, the exclusive or of its characters between the
``!`` and the ``*``.

The saved journal leads each sentence with NMEA 4.10's tag block of its
time (``tagged``), ``\\c:1797345000*hh\\``, the Unix time in whole
seconds, which gpsd, pyais and AIS-catcher read; the NMEA output gives
the sentences bare, as NMEA over IP does.

Written from the standards' layout; no code ported.
"""

from __future__ import annotations

from collections.abc import Sequence

PAYLOAD_MAX = 60            # characters of a sentence's payload: 82 with the head, fill, checksum and line ending
SEQUENCES = 10              # the sequential message IDs, 0 to 9
TALKER = "!AIVDM"           # another station's message, as received


def armour(data: bytes) -> tuple[str, int]:
    """``data``'s bits, the first byte's highest first, armoured six at a
    time (IEC 61162-1's six-bit ASCII of AIS), and the fill bits that
    pad the last character."""
    bits = 8 * len(data)
    fill = -bits % 6
    value = int.from_bytes(data, "big") << fill
    characters = []
    for shift in range(bits + fill - 6, -1, -6):
        code = (value >> shift) & 0x3F
        characters.append(chr(code + 48 if code < 40 else code + 56))
    return "".join(characters), fill


def checksum(body: str) -> str:
    """NMEA's checksum of ``body``, the characters between the start and
    the ``*``: their exclusive or, in two upper-case hexadecimal digits."""
    value = 0
    for character in body.encode("ascii"):
        value ^= character
    return f"{value:02X}"


def tagged(sentence: str, time_s: float) -> str:
    """``sentence`` led by NMEA 4.10's tag block of its time: ``c``, the
    Unix time in whole seconds."""
    tag = f"c:{int(time_s)}"
    return f"\\{tag}*{checksum(tag)}\\{sentence}"


class Sentences:
    """Writes frames as sentences, keeping the sequential message ID that
    the sentences of a frame cut in several share, from 0 to 9 then over
    again."""

    def __init__(self) -> None:
        self._sequence = 0

    def write(self, data: bytes, channel: str) -> list[str]:
        """The sentences of a frame's ``data`` on AIS ``channel``, "A" or
        "B", without their line ending. Raises ValueError for another
        channel or no data."""
        if channel not in ("A", "B"):
            raise ValueError(f"an AIS channel is A or B, not {channel!r}")
        if not data:
            raise ValueError("a frame has data")
        payload, fill = armour(data)
        parts = [payload[at:at + PAYLOAD_MAX] for at in range(0, len(payload), PAYLOAD_MAX)]
        sequence = ""
        if len(parts) > 1:
            sequence = str(self._sequence)
            self._sequence = (self._sequence + 1) % SEQUENCES
        return [_sentence(f"{TALKER[1:]},{len(parts)},{number},{sequence},{channel},{part},"
                          f"{fill if number == len(parts) else 0}")
                for number, part in enumerate(parts, 1)]


def _sentence(body: str) -> str:
    return f"!{body}*{checksum(body)}"


def lines(sentences: Sequence[str]) -> bytes:
    """The NMEA output's bytes of a block's sentences: each ended by a
    carriage return and a line feed, as NMEA's are."""
    return "".join(f"{sentence}\r\n" for sentence in sentences).encode("ascii")
