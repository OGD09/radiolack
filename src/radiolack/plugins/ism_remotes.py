"""The remote controls' and doorbells' protocols written for Radiolack from
their encoders' datasheets (docs/design/plugins.md, ISM sensors, The
families), each a ``pulses.Protocol``.

PT2262 and EV1527 (``PT2262_EV1527``), one protocol, as both encoders
send the same pulses and a frame cannot say which sent it (the owner's
choice on 2026-12-14: one box, both readings):

- EV1527, from Silvan Chip Electronics' "EV1527 OTP Encoder" datasheet
  and Shenzhen Lingxing Microelectronics' EV1527 datasheet
  (EV1527-AX-YK-C001, 2023-02-C1): a preamble, a pulse of one unit then
  a gap of 31, then the 20 bits of the code burnt into the chip, C0 to
  C19, and the four data bits of the keys pressed, D0 to D3, each bit
  four units, a 1 a pulse of three units then a gap of one, a 0 a pulse
  of one then a gap of three; the unit set by the oscillator's resistor,
  about 230 us to 1 ms.
- PT2262, from Princeton Technology's "PT2262 Remote Control Encoder"
  datasheet (V3.8, September 2008): a code word of 12 tri-state bits, A0
  first, then a sync bit, a pulse of 4 alpha and a gap of 124; each bit
  32 alpha, two pulse cycles of 16, a "0" two cycles of 4 alpha on and
  12 off, a "1" two of 12 on and 4 off, an "f" (floating) one of each,
  4 on first. In EV1527's units of 4 alpha, a PT2262 bit is two of
  EV1527's: "0" is 00, "1" is 11 and "f" is 01; 10 is none.

Each frame gives the 20-bit code as the remote's identifier, the four
data bits as its button, and, when its 12 pairs of bits are each a
tri-state bit, its PT2262 code (``tri_state``, "01F01F01F01F" for an
invented one). The frame
is sent again while a key is held, four code words at least for PT2262.
No check: a code is kept when it repeats identically three times within
the transmission.

KeeLoq (``KEELOQ``), from Microchip's "HCS301 KeeLoq Code Hopping
Encoder" datasheet (DS21143B, 2001), whose code word the HCS200, HCS300
and their copies share: a preamble of 12 pulses of one basic element, TE,
each followed by a gap of one (23 TE, Figure 8-4), a header of 10 TE
off, then 66 bits sent least significant first, each 3 TE, a 1 a pulse of
one TE then a gap of two, a 0 a pulse of two then a gap of one (Figure
4-1), then a guard time of 39 TE; TE from 65 to 660 us by the baud rate
chosen (Table 8-4). Bits 0 to 31 are the hopping code, encrypted; bits 32
to 59 the 28-bit serial number; 60 to 63 the buttons S3, S0, S1 and S2;
64 VLOW, the battery low; 65 the repeat bit (Figure 8-5). The hopping
code is never read, kept, shown nor saved: the reading's bytes are the
serial number, the buttons and VLOW alone, and its fields say only that
the code is rolling and encrypted (docs/design/plugins.md, The families:
"their encrypted part never read"). No check without the key: a code
word is kept when its 66 bits follow a row of its preamble's pulses.
"""

from __future__ import annotations

from .pulses import OOK, Protocol, Pwm, Reading, Row, repeated

REMOTES = "remotes"
EV1527_BITS = 24
EV1527_REPEATS = 3
TRI_STATE = {(0, 0): "0", (1, 1): "1", (0, 1): "F"}     # PT2262's bits as EV1527's pairs; (1, 0) is none
FIXED = "fixed"
ROLLING = "rolling, encrypted"

KEELOQ_BITS = 66
HOPPING_BITS = 32                       # the encrypted part, never read
SERIAL_BITS = 28
BUTTONS = ((60, 8), (61, 1), (62, 2), (63, 4))     # each button's bit, S3, S0, S1, S2, and its value
VLOW_BIT = 64
PREAMBLE_PULSES = (10, 12)              # its preamble's row: 12 pulses, two of which a signal's start may lose


def tri_state(bits) -> str | None:
    """A 24-bit frame's PT2262 code, A0 first, or None where a pair of bits
    is no tri-state bit."""
    states = ""
    for index in range(0, EV1527_BITS, 2):
        state = TRI_STATE.get((int(bits[index]), int(bits[index + 1])))
        if state is None:
            return None
        states += state
    return states


def read_pt2262_ev1527(rows: list[Row]) -> list[Reading]:
    readings = []
    # A row ends with the next frame's preamble pulse, or PT2262's sync pulse, a 25th bit, but for the last.
    for row in repeated(rows, EV1527_BITS, EV1527_REPEATS, EV1527_BITS + 1):
        code = int("".join(map(str, row.bits[:20])), 2)
        button = int("".join(map(str, row.bits[20:24])), 2)
        if code in (0, 0xFFFFF):
            continue
        fields: dict[str, object] = {"button": button}
        tri = tri_state(row.bits)
        if tri is not None:
            fields["tri_state"] = tri
        fields["code"] = FIXED
        readings.append(Reading("PT2262/EV1527", f"{code:05x}", None, fields,
                                row.bytes(0, EV1527_BITS), row.start_s, "Repeat"))
    return readings


def _number(bits) -> int:
    """Bits sent least significant first, as a number."""
    return sum(int(bit) << index for index, bit in enumerate(bits))


def read_keeloq(rows: list[Row]) -> list[Reading]:
    readings = []
    for before, row in zip(rows, rows[1:]):
        if len(row) != KEELOQ_BITS:
            continue
        # The preamble's pulses, each of one TE, read as 1s, then the header's gap ends their row.
        if not PREAMBLE_PULSES[0] <= len(before) <= PREAMBLE_PULSES[1] or not before.bits.all():
            continue
        serial = _number(row.bits[HOPPING_BITS:HOPPING_BITS + SERIAL_BITS])
        if serial in (0, (1 << SERIAL_BITS) - 1):
            continue
        button = sum(value for bit, value in BUTTONS if row.bits[bit])
        fields = {"button": button, "code": ROLLING, "battery_ok": not row.bits[VLOW_BIT]}
        # Its bytes: the fixed part alone, the repeat bit aside, never the hopping code.
        readings.append(Reading("KeeLoq", f"{serial:07x}", None, fields,
                                row.bytes(HOPPING_BITS, VLOW_BIT + 1 - HOPPING_BITS), row.start_s, "Preamble"))
    return readings


PT2262_EV1527 = Protocol("PT2262/EV1527", REMOTES, OOK,
                         Pwm(None, None, None, short_range_s=(150e-6, 1.2e-3), ratio=3.0, reset_units=8.0),
                         read_pt2262_ev1527,
                         "Silvan Chip's EV1527 OTP Encoder and Princeton Technology's PT2262 (V3.8) datasheets")
KEELOQ = Protocol("KeeLoq", REMOTES, OOK,
                  Pwm(None, None, None, tolerance=0.3, long_is_one=False, ratio=2.0,
                      short_range_s=(50e-6, 800e-6), reset_units=6.0),
                  read_keeloq, "Microchip's HCS301 KeeLoq Code Hopping Encoder datasheet (DS21143B)")

PROTOCOLS = (PT2262_EV1527, KEELOQ)
