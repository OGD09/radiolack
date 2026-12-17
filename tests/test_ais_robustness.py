"""Tests that no frame stops AIS (radiolack.plugins.ais): the area
notices' shapes at the poles, through the great circles of IMO's FI 22
and the rhumb lines of Inland AIS's FI 42 and the US Coast Guard's
FI 22; and random data of every message type and every application that
the readers read, through the reader, the plugin's decoder, its journal
line and its JSON line, each checked as the plugins' core checks them
(JSON without NaN, the geometry's bounds, the journal's lines), the
addressed messages' content never read. The random data come from a
fixed seed, a few seconds' worth."""

from __future__ import annotations

import json
import random
import unittest

from radiolack.plugins import ais, ais_link, ais_messages, aivdm, core
from tests import ais_modulator as modulator

SENDER = 200_000_001
TIME_S = 1_797_345_000.0
# The applications that message 8 carries and that the readers read, by DAC and FI, and a few that they do not.
APPLICATIONS = ([(1, fi) for fi in (0, 5, 11, 16, 17, 19, 21, 22, 24, 25, 26, 27, 29, 31, 63)]
                + [(200, fi) for fi in (1, 10, 11, 23, 24, 25, 26, 40, 41, 42, 44, 55)]
                + [(dac, fi) for dac in (316, 366) for fi in (1, 2, 32)]
                + [(235, 10), (250, 10), (366, 10), (210, 0), (248, 0), (353, 0), (367, 22), (367, 29),
                   (367, 33), (367, 35), (366, 19), (367, 19), (219, 1), (265, 1)])


def read(bits):
    return ais_messages.read(modulator.payload(bits))


class PolesTest(unittest.TestCase):
    """A shape that reaches a pole is drawn within the Earth's range."""

    def assertDrawn(self, report):
        self.assertTrue(report.geometry)
        core.check_geometry(report.geometry)

    def test_a_great_circle_s_point_on_a_pole(self):
        # 4,420 m from 89.96025° lands on the pole, where rounding once took the arcsine out of its domain.
        for latitude in (89.96025, -89.96025):
            with self.subTest(latitude=latitude):
                self.assertDrawn(read(modulator.area_notice(SENDER, 7, 1, [
                    modulator.circle(latitude, 10.0, 442, 1)])))
                self.assertDrawn(read(modulator.geographic_notice(SENDER, 7, 1, [
                    modulator.inland_circle(latitude, 10.0, 442, 1)])))
                self.assertDrawn(read(modulator.uscg_notice(SENDER, 9, 1, [
                    modulator.inland_circle(latitude, 10.0, 442, 1)])))

    def test_a_rhumb_line_from_a_pole(self):
        for latitude in (-90.0, 90.0):
            with self.subTest(latitude=latitude):
                self.assertDrawn(read(modulator.geographic_notice(SENDER, 7, 1, [
                    modulator.inland_rectangle(latitude, 10.0, 5, 5)])))
                self.assertDrawn(read(modulator.geographic_notice(SENDER, 7, 1, [
                    modulator.inland_circle(latitude, 10.0, 0), modulator.inland_chain([(90, 100)])])))
                self.assertDrawn(read(modulator.uscg_notice(SENDER, 9, 1, [
                    modulator.inland_rectangle(latitude, 10.0, 5, 5)])))


class RandomFramesTest(unittest.TestCase):
    """Random data, as a frame that passed its FCS may carry, never raise."""

    def setUp(self):
        self.rng = random.Random(17)
        self.decoder = ais.AisDecoder(ais_link.CHANNEL_RATE_HZ, {})

    def data(self, kind: int, nbits: int) -> bytes:
        nbytes = max(5, nbits // 8)
        value = self.rng.getrandbits(8 * nbytes) & ((1 << (8 * nbytes - 6)) - 1)
        return (value | kind << (8 * nbytes - 6)).to_bytes(nbytes, "big")

    def application(self, dac: int, fi: int, nbits: int) -> bytes:
        nbytes = nbits // 8
        total = 8 * nbytes
        head = (8 << 50) | (self.rng.randrange(1, 1 << 30) << 18) | (dac << 6) | fi
        value = (self.rng.getrandbits(total) & ((1 << (total - 56)) - 1)) | (head << (total - 56))
        if total > 62 and self.rng.random() < 0.5:     # a version or subtype of zero or a small one, as readers ask
            value = (value & ~(0x3F << (total - 62))) | (self.rng.randrange(4) << (total - 62))
        return value.to_bytes(nbytes, "big")

    def check(self, data: bytes) -> None:
        frame = ais_link.Frame(data, self.rng.choice("AB"), 0.0, "coherent", 0, -40.0)
        core._check_journal([(TIME_S, aivdm.tagged(sentence, TIME_S))
                             for sentence in aivdm.Sentences().write(data, frame.channel)])
        report = ais_messages.read(data)
        if report is None:
            return
        if report.kind in ais_messages.ADDRESSED:
            self.assertEqual((report.fields, report.text), ({}, None))
        output = core.Output()
        self.decoder._read(report, frame, TIME_S, output)
        json.dumps([output.entities, output.messages, output.gone, output.cleared], allow_nan=False)
        for fields in output.entities.values():
            if core.GEOMETRY_FIELD in fields:
                core.check_geometry(fields[core.GEOMETRY_FIELD])
        json.loads(ais.json_line(report, frame, TIME_S))

    def test_every_message_type(self):
        for _ in range(40):
            for kind in range(64):
                allowed = ais_link.LENGTHS.get(kind)
                if isinstance(allowed, tuple):
                    lengths = [8 * self.rng.randrange((allowed[0] + 7) // 8, allowed[1] // 8 + 1)]
                else:
                    lengths = [each + (-each % 8) for each in allowed or ()]
                for nbits in [*lengths, 8 * self.rng.randrange(5, 140)]:
                    with self.subTest(kind=kind, nbits=nbits):
                        self.check(self.data(kind, nbits))

    def test_every_application(self):
        low, high = ais_link.LENGTHS[8]
        for _ in range(40):
            for dac, fi in APPLICATIONS:
                for nbits in (8 * self.rng.randrange((low + 7) // 8, high // 8 + 1), 8 * self.rng.randrange(7, 140)):
                    with self.subTest(dac=dac, fi=fi, nbits=nbits):
                        self.check(self.application(dac, fi, nbits))


if __name__ == "__main__":
    unittest.main()
