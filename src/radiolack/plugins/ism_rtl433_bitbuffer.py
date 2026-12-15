"""The Manchester decodings that the ISM sensors' ported tyre protocols
share, ported to Python from rtl_433's src/bitbuffer.c, at rtl_433's
commit 9abb1f4334faba1e779d576e0552564a4490edee (2026-12-13, after its
release 25.12): its ``bitbuffer_manchester_decode`` and
``bitbuffer_differential_manchester_decode``, on a row of chips read by
``pulses.Nrz`` as rtl_433's FSK_PULSE_PCM reads them (docs/design/
plugins.md, ISM's decisions, Mixed sources). rtl_433 is ported, never
run; the tests check the protocols that call these against the test
modulator, which codes their chips apart from their descriptions.

The file's notice, kept as rtl_433 gives it (packaging/copyright repeats
it):

    A two-dimensional bit buffer consisting of bytes.

    Copyright (C) 2015 Tommy Vestermark

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

As the "or later" allows, the port is under the GNU General Public
License, version 3 or later, with the rest of Radiolack.
"""

from __future__ import annotations

from collections.abc import Sequence


def manchester(chips: Sequence[int], start: int, most: int) -> tuple[list[int], int]:
    """The bits of ``chips`` from ``start``, each pair's second chip, up to
    ``most`` bits or the first pair of equal chips, and the chip where it
    stopped."""
    end = min(len(chips), start + 2 * most)
    bits: list[int] = []
    position = start
    while position < end:
        first, second = int(chips[position]), int(chips[position + 1]) if position + 1 < len(chips) else 0
        position += 2
        if first == second:
            break
        bits.append(second)
    return bits, position


def differential_manchester(chips: Sequence[int], start: int, most: int) -> tuple[list[int], int]:
    """The bits of ``chips`` from ``start`` in differential Manchester, as
    rtl_433 reads them: the first long pulse sets the clock, a short one
    skipped to get in step; then each bit a change at its start, a 1
    without a change in its middle, a 0 with one; up to ``most`` bits or
    a missing change; and the chip where it stopped."""

    def chip(index: int) -> int:
        return int(chips[index]) if index < len(chips) else 0

    end = min(len(chips), start + 2 * most)
    bits: list[int] = []
    position = start
    previous = 0
    while position < end:
        first, second, third = chip(position), chip(position + 1), chip(position + 2)
        position += 2
        if first != second:
            if second != third:
                bits.append(0)
            else:
                previous = first
                position -= 1
                break
        else:
            previous = 1 - first
            position -= 2
            break
    while position < end:
        first = chip(position)
        position += 1
        if first == previous:
            break           # the clock's change is missing
        previous = chip(position)
        position += 1
        bits.append(1 if first == previous else 0)
    return bits, position


def pack(bits: Sequence[int]) -> bytes:
    """Bits, most significant first, into bytes, the last padded with zeros."""
    padded = list(bits) + [0] * (-len(bits) % 8)
    return bytes(int("".join(map(str, padded[index:index + 8])), 2) for index in range(0, len(padded), 8))
