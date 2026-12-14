"""The remote controls' and doorbells' protocols written for Radiolack from
their encoders' datasheets (docs/design/plugins.md, ISM sensors, The
families), each a ``pulses.Protocol``.

EV1527 (``EV1527``), from Silvan Chip Electronics' "EV1527 OTP Encoder"
datasheet and Shenzhen Lingxing Microelectronics' EV1527 datasheet
(EV1527-AX-YK-C001, 2023-02-C1): a preamble, a pulse of one unit then a
gap of 31, then the 20 bits of the code burnt into the chip, C0 to C19,
and the four data bits of the keys pressed, D0 to D3, each bit four
units, a 1 a pulse of three units then a gap of one, a 0 a pulse of one
then a gap of three; the unit set by the oscillator's resistor, about
230 us to 1 ms. The frame is sent again while a key is held. No check: a
code is kept when it repeats identically three times within the transmission.
"""

from __future__ import annotations

from .pulses import OOK, Protocol, Pwm, Reading, Row, repeated

REMOTES = "remotes"
EV1527_BITS = 24
EV1527_REPEATS = 3


def read_ev1527(rows: list[Row]) -> list[Reading]:
    readings = []
    # A row ends with the next frame's preamble pulse, a 25th bit, but for the last.
    for row in repeated(rows, EV1527_BITS, EV1527_REPEATS, EV1527_BITS + 1):
        code = int("".join(map(str, row.bits[:20])), 2)
        button = int("".join(map(str, row.bits[20:24])), 2)
        if code in (0, 0xFFFFF):
            continue
        readings.append(Reading("EV1527", f"{code:05x}", None, {"code": f"{code:05x}", "button": button},
                                row.bytes(0, EV1527_BITS), row.start_s, "Repeat"))
    return readings


EV1527 = Protocol("EV1527", REMOTES, OOK,
                  Pwm(None, None, None, short_range_s=(150e-6, 1.2e-3), ratio=3.0, reset_units=8.0),
                  read_ev1527, "Silvan Chip's EV1527 OTP Encoder datasheet")

PROTOCOLS = (EV1527,)
