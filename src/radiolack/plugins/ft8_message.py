"""FT8's messages (docs/design/plugins.md, FT8 and WSPR's decoding): a
message's 77 bits into the text that it says, its call signs, locator and
report, and the call signs heard in full kept by their hashes, so that a
message that names one by its hash shows it.

Ported from ft8_lib, MIT, by Kārlis Goba, at its commit
9fec6ca39886edbf96f4f5e71edc76da5074e871 of 2025-08-23
(https://github.com/kgoba/ft8_lib), whose notice
radiolack/plugins/ft8_ldpc.py keeps: ft8/message.c's unpacking of the
standard message (i3 1 and 2), the message with a nonstandard call sign
(i3 4), free text (i3.n3 0.0) and telemetry (0.5), with its tokens, its
call signs of 28 and 58 bits, its locators and reports, and its hashes of
22, 12 and 10 bits; ft8/text.c's character tables. The layout is the
paper's, "The FT4 and FT8 Communication Protocols" (QEX, July and August
2020), Table 1. The other messages, the contests' and DXpeditions', are
not read, as ft8_lib reads none of them: ``unpack`` returns None for
them, and for a call sign or token that does not parse.

What differs from ft8_lib: a message is read from its bits as integers,
where ft8_lib shifts bytes; ``Hashes`` keeps at most ``HASHES_MAX`` call
signs, the oldest heard let go first; and what no station sends, noise
that passed the CRC, is refused as WSJT-X refuses it (its
lib/77bit/packjt77.f90, unpack77 and unpack28, at the commit that
``ft8plugin.WSJTX_COMMIT`` names, read as facts, none of its code
copied): a call sign with a blank inside, a CQ from a call sign given by
its hash or followed by anything but a locator, a locator beyond RR99,
an empty free text. So is a report beyond those that the field may
carry, which WSJT-X shows. A report from -50 to -31 dB, which the field
holds as 51 to 70, reads as itself, as WSJT-X's. The call signs of a
message refused are not kept.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass

NTOKENS = 2_063_592
MAX22 = 4_194_304
MAXGRID4 = 32_400
HASHES_MAX = 2_000

# ft8/text.c's tables.
FULL = " 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ+-./?"
ALPHANUM_SPACE_SLASH = " 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ/"
ALPHANUM_SPACE = " 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ALPHANUM = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
LETTERS_SPACE = " ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"

STANDARD = "standard"
NONSTANDARD = "nonstandard"
FREE_TEXT = "free text"
TELEMETRY = "telemetry"
UNKNOWN_CALL = "<...>"
REPORT_HIGHEST = 50             # a report's field above it holds one from -50 dB up, less 101, to -31 dB
REPORT_WRAP = 101
REPORT_WRAPPED_HIGHEST = -31


@dataclass(frozen=True)
class Message:
    """A message as read: its text as WSJT-X shows it, its kind, its two
    call fields (the first a token such as CQ, DE or QRZ, or a call sign;
    the second the sender's), what follows them, and the locator and
    report that it carries, if any."""

    text: str
    kind: str
    to: str = ""
    de: str = ""
    extra: str = ""
    locator: str | None = None
    report: int | None = None


def calls_cq(to: str) -> bool:
    """Whether a message whose first field is ``to`` calls CQ: CQ alone or
    with whom it calls, ``CQ DX``, but no call sign such as CQ7ABC."""
    return to == "CQ" or to.startswith("CQ ")


def call_hash(call: str) -> int:
    """A call sign's hash of 22 bits (ft8/message.c's ``save_callsign``):
    its first 11 characters, padded with spaces, as a number in base 38,
    multiplied by 47055833459 modulo 2^64, its 22 highest bits."""
    value = 0
    for char in (call[:11] + " " * 11)[:11]:
        index = ALPHANUM_SPACE_SLASH.find(char)
        if index < 0:
            raise ValueError(f"not a call sign's character: {char!r}")
        value = value * 38 + index
    return ((47_055_833_459 * value) & 0xFFFF_FFFF_FFFF_FFFF) >> (64 - 22)


class Hashes:
    """The call signs heard in full, by their hashes of 22, 12 and 10 bits."""

    def __init__(self, limit: int = HASHES_MAX) -> None:
        self._limit = limit
        self._calls: OrderedDict[str, int] = OrderedDict()
        self._by22: dict[int, str] = {}
        self._by12: dict[int, str] = {}
        self._by10: dict[int, str] = {}

    def __len__(self) -> int:
        return len(self._calls)

    def add(self, call: str) -> None:
        """Keeps a call sign heard in full."""
        try:
            n22 = call_hash(call)
        except ValueError:
            return
        if call in self._calls:
            self._calls.move_to_end(call)
        else:
            self._calls[call] = n22
            while len(self._calls) > self._limit:
                old, old22 = self._calls.popitem(last=False)
                for table, key in ((self._by22, old22), (self._by12, old22 >> 10),
                                   (self._by10, old22 >> 12)):
                    if table.get(key) == old:
                        del table[key]
        self._by22[n22] = call
        self._by12[n22 >> 10] = call
        self._by10[n22 >> 12] = call

    def lookup(self, bits: int, value: int) -> str:
        """The call sign of a hash of 22, 12 or 10 bits, between angle
        brackets, or ``<...>`` when none heard has it."""
        table = {22: self._by22, 12: self._by12, 10: self._by10}[bits]
        call = table.get(value)
        return f"<{call}>" if call is not None else UNKNOWN_CALL


def _field(bits: list[int], start: int, length: int) -> int:
    value = 0
    for bit in bits[start:start + length]:
        value = (value << 1) | bit
    return value


def _digits(value: int, base: int, count: int) -> list[int]:
    out = []
    for _ in range(count):
        out.append(value % base)
        value //= base
    return out[::-1]


def _unpack28(n28: int, ip: int, i3: int, hashes: Hashes, heard: list[str]) -> str | None:
    """A call field of 28 bits and its suffix bit (``unpack28``), a call
    sign given in full added to ``heard``."""
    if n28 < NTOKENS:
        if n28 <= 2:
            return ("DE", "QRZ", "CQ")[n28]
        if n28 <= 1002:
            return f"CQ {n28 - 3:03d}"
        if n28 <= 532_443:
            letters = "".join(LETTERS_SPACE[d] for d in _digits(n28 - 1003, 27, 4))
            return "CQ " + letters.lstrip(" ")
        return None
    n28 -= NTOKENS
    if n28 < MAX22:
        return hashes.lookup(22, n28)
    n = n28 - MAX22
    c5 = n % 27
    n //= 27
    c4 = n % 27
    n //= 27
    c3 = n % 27
    n //= 27
    c2 = n % 10
    n //= 10
    c1 = n % 36
    n //= 36
    c0 = n % 37
    raw = (ALPHANUM_SPACE[c0] + ALPHANUM[c1] + DIGITS[c2] + LETTERS_SPACE[c3]
           + LETTERS_SPACE[c4] + LETTERS_SPACE[c5])
    if raw.startswith("3D0") and raw[3] != " ":
        call = "3DA0" + raw[3:].strip()
    elif raw[0] == "Q" and raw[1].isalpha():
        call = "3X" + raw[1:].strip()
    else:
        call = raw.strip()
    if len(call) < 3 or " " in call:
        return None
    if ip:
        if i3 == 1:
            call += "/R"
        elif i3 == 2:
            call += "/P"
        else:
            return None
    heard.append(call)
    return call


def _unpack_grid(igrid4: int, ir: int) -> tuple[str, str | None, int | None] | None:
    """The field after the call signs, a locator, a report or a token, or
    None for one that is none of them."""
    if igrid4 == MAXGRID4:
        return None
    if igrid4 < MAXGRID4:
        n = igrid4
        d3 = n % 10
        n //= 10
        d2 = n % 10
        n //= 10
        l1 = n % 18
        n //= 18
        l0 = n % 18
        grid = chr(ord("A") + l0) + chr(ord("A") + l1) + str(d2) + str(d3)
        return ("R " + grid if ir else grid), grid, None
    irpt = igrid4 - MAXGRID4
    if irpt == 1:
        return "", None, None
    if irpt == 2:
        return "RRR", None, None
    if irpt == 3:
        return "RR73", None, None
    if irpt == 4:
        return "73", None, None
    report = irpt - 35
    if report > REPORT_HIGHEST:
        report -= REPORT_WRAP
        if report > REPORT_WRAPPED_HIGHEST:
            return None
    text = f"{report:+03d}"
    return ("R" + text if ir else text), None, report


def _join(*fields: str) -> str:
    return " ".join(field for field in fields if field)


def unpack(bits: list[int], hashes: Hashes) -> Message | None:
    """A message's 77 bits, the first sent first, into what it says, or
    None for a message of a kind not read or that does not parse."""
    bits = [int(b) for b in bits[:77]]
    i3 = _field(bits, 74, 3)
    heard: list[str] = []
    if i3 in (1, 2):
        n29a = _field(bits, 0, 29)
        n29b = _field(bits, 29, 29)
        ir = bits[58]
        igrid4 = _field(bits, 59, 15)
        to = _unpack28(n29a >> 1, n29a & 1, i3, hashes, heard)
        de = _unpack28(n29b >> 1, n29b & 1, i3, hashes, heard)
        rest = _unpack_grid(igrid4, ir)
        if to is None or de is None or rest is None:
            return None
        extra, locator, report = rest
        if calls_cq(to) and (de.startswith("<") or extra != (locator or "")):
            return None
        for call in heard:
            hashes.add(call)
        return Message(_join(to, de, extra), STANDARD, to, de, extra, locator, report)
    if i3 == 4:
        n12 = _field(bits, 0, 12)
        n58 = _field(bits, 12, 58)
        iflip = bits[70]
        nrpt = _field(bits, 71, 2)
        icq = bits[73]
        plain = "".join(ALPHANUM_SPACE_SLASH[d] for d in _digits(n58, 38, 11)).strip()
        if len(plain) < 3 or " " in plain or (icq and iflip):
            return None
        hashes.add(plain)
        hashed = hashes.lookup(12, n12)
        first, second = (plain, hashed) if iflip else (hashed, plain)
        if icq:
            to, extra = "CQ", ""
        else:
            to, extra = first, ("", "RRR", "RR73", "73")[nrpt]
        return Message(_join(to, second, extra), NONSTANDARD, to, second, extra)
    if i3 == 0:
        n3 = _field(bits, 71, 3)
        b71 = _field(bits, 0, 71)
        if n3 == 0:
            text = "".join(FULL[d] for d in _digits(b71, 42, 13)).strip()
            return Message(text, FREE_TEXT) if text else None
        if n3 == 5:
            return Message(f"{b71:018X}", TELEMETRY)
    return None
