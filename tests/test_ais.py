"""Tests for the AIS plugin (radiolack/plugins/ais.py) on its channel of
the span, on the test modulator's fictitious stations
(tests/ais_modulator.py's ``Fleet``): an entity per MMSI with what its
messages say, a message per frame, the fields marked not available
cleared, and the declaration."""

from __future__ import annotations

import unittest

import numpy as np

from radiolack.plugins import ais, ais_messages
from radiolack.plugins.core import Block, Output, _Channel
from tests import ais_modulator as modulator

RECEIVER_RATE_HZ = 2_400_000.0
FREQUENCY_HZ = 162_000_000.0
CENTRE_HZ = 162_300_000.0
BLOCK = 80_000


def decoded(seconds: float) -> list[Output]:
    """The outputs of the plugin's decoder on the fleet sending at
    FREQUENCY_HZ, read by a receiver centred at CENTRE_HZ, over noise."""
    channel_input = ais._channel({"frequency_hz": FREQUENCY_HZ})
    assert channel_input is not None
    channel = _Channel(channel_input, CENTRE_HZ, RECEIVER_RATE_HZ, 1.0)
    decoder = ais.AisDecoder(channel.rate_hz, {})
    fleet = modulator.Fleet()
    rng = np.random.default_rng(5)
    noise_rms = 0.05
    outputs = []
    for start in range(0, int(seconds * RECEIVER_RATE_HZ), BLOCK):
        start_s = start / RECEIVER_RATE_HZ
        samples = (rng.normal(0, noise_rms / np.sqrt(2), BLOCK) + 1j * rng.normal(0, noise_rms / np.sqrt(2), BLOCK))
        samples = samples.astype(np.complex64) + fleet.samples(start_s, RECEIVER_RATE_HZ, BLOCK, noise_rms,
                                                               FREQUENCY_HZ - CENTRE_HZ)
        output = decoder.process(Block(channel.filter.process(samples), channel.rate_hz, FREQUENCY_HZ,
                                       1_800_000_000.0 + start_s))
        if output is not None:
            outputs.append(output)
    return outputs


def merged(outputs: list[Output]) -> dict[str, dict]:
    """The entities as the core keeps them: each output's fields over the
    earlier ones, its cleared fields then removed."""
    entities: dict[str, dict] = {}
    for output in outputs:
        for key, fields in output.entities.items():
            entities.setdefault(key, {}).update(fields)
        for key, cleared in output.cleared.items():
            for each in cleared:
                entities.get(key, {}).pop(each, None)
    return entities


class DecoderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Two rounds of the fleet's eight messages, one every 0.4 s, the third round's first left out.
        cls.outputs = decoded((2 * 8 - 0.25) * modulator.FLEET_INTERVAL_S)
        cls.entities = merged(cls.outputs)
        cls.messages = [message for output in cls.outputs for message in output.messages]

    def test_every_message_is_heard_on_its_channel(self):
        heard = sorted((message["ais_channel"], message["kind"], message["mmsi"]) for message in self.messages)
        sent = sorted((ais.CHANNEL_NAMES[channel], data[0] >> 2, f"{ais_messages.read(data).mmsi:09d}")
                      for channel, data in modulator.Fleet().sent)
        self.assertEqual(heard, sorted(sent * 2))

    def test_each_station_is_an_entity(self):
        self.assertEqual(sorted(self.entities), ["002000103", "111200105", "200000101", "200000102", "992000104"])
        ship = self.entities["200000101"]
        self.assertEqual({key: ship[key] for key in ("family", "class", "name", "call_sign", "destination",
                                                    "speed_kt", "heading_deg", "latitude", "longitude",
                                                    "messages")},
                         {"family": "vessel", "class": "A", "name": "TEST ALBATROSS", "call_sign": "QTEST1",
                          "destination": "NOWHERE AT SEA", "speed_kt": 12.3, "heading_deg": 46, "latitude": -30.5,
                          "longitude": -120.25, "messages": 4})

    def test_each_station_carries_its_name_s_key_channel_and_level(self):
        # The fleet sends at 20 dB of C/N in 25 kHz over the receiver's noise (decoded's).
        for key, entity in self.entities.items():
            with self.subTest(key=key):
                self.assertEqual(entity["name_key"], key)
                self.assertIn(entity["ais_channel"], ("AIS 1", "AIS 2"))
                self.assertLess(entity["level_dbfs"], -20.0)
                self.assertGreater(entity["level_dbfs"], -60.0)

    def test_a_class_b_yacht_joins_its_static_data_s_parts(self):
        yacht = self.entities["200000102"]
        self.assertEqual({key: yacht[key] for key in ("family", "class", "name", "call_sign", "ship_type", "length_metres")},
                         {"family": "vessel", "class": "B", "name": "TEST PETREL", "call_sign": "QTEST2",
                          "ship_type": "Sailing", "length_metres": 11})

    def test_the_other_families(self):
        self.assertEqual(self.entities["002000103"]["family"], "base")
        self.assertEqual(self.entities["992000104"]["name"], "TEST BUOY")
        self.assertEqual(self.entities["111200105"]["altitude_m"], 450)

    def test_a_message_says_what_it_carries(self):
        position = next(message for message in self.messages if message["kind"] == 1)
        self.assertEqual(position["says"], "200000101, AIS 1: Position report, Under way using engine, -30.50000, "
                                           "-120.25000, {speed_kt}, course 45°, heading 46°")
        self.assertEqual(position["speed_kt"], 12.3)

    def test_noise_alone_gives_nothing(self):
        channel = _Channel(ais._channel({"frequency_hz": FREQUENCY_HZ}), CENTRE_HZ, RECEIVER_RATE_HZ, 1.0)
        decoder = ais.AisDecoder(channel.rate_hz, {})
        rng = np.random.default_rng(6)
        for start in range(0, int(3 * RECEIVER_RATE_HZ), BLOCK):
            samples = (rng.normal(0, 0.05, BLOCK) + 1j * rng.normal(0, 0.05, BLOCK)).astype(np.complex64)
            self.assertIsNone(decoder.process(Block(channel.filter.process(samples), channel.rate_hz, FREQUENCY_HZ,
                                                    1_800_000_000.0 + start / RECEIVER_RATE_HZ)))

    def test_a_rate_that_does_not_bring_the_channels_to_48_khz_is_refused(self):
        with self.assertRaises(ValueError):
            ais.AisDecoder(100_003.0, {})


class ResultsTest(unittest.TestCase):
    def frame(self, bits, channel="A"):
        from radiolack.plugins.ais_link import Frame
        return Frame(modulator.payload(bits), channel, 1.0, "coherent", 0)

    def test_a_field_marked_not_available_is_cleared_unless_a_later_message_gives_it(self):
        decoder = ais.AisDecoder(144_000.0, {})
        known = modulator.position_report(200_000_201, -30.0, -120.0, heading_deg=90)
        unknown = modulator.position_report(200_000_201, -30.0, -120.0, heading_deg=511)
        output = Output()
        for bits in (known, unknown):
            decoder._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0, output)
        self.assertEqual(output.cleared, {"200000201": ["heading_deg"]})
        self.assertNotIn("heading_deg", output.entities["200000201"])
        output = Output()
        for bits in (unknown, known):
            decoder._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0, output)
        self.assertEqual(output.cleared, {})
        self.assertEqual(output.entities["200000201"]["heading_deg"], 90)

    def test_an_addressed_message_names_its_addressee_alone(self):
        bits = (modulator.field_bits(12, 6) + modulator.field_bits(0, 2) + modulator.field_bits(200_000_202, 30)
                + modulator.field_bits(0, 2) + modulator.field_bits(200_000_203, 30) + modulator.field_bits(0, 2)
                + modulator.text_bits("PRIVATE", 7))
        output = Output()
        ais.AisDecoder(144_000.0, {})._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0, output)
        self.assertEqual(output.messages[0]["says"], "200000202, AIS 1: Addressed safety message, to 200000203")
        self.assertNotIn("PRIVATE", repr(output))

    def test_a_safety_broadcast_s_text(self):
        bits = modulator.safety_broadcast(200_000_204, "TEST, NO DANGER")
        output = Output()
        ais.AisDecoder(144_000.0, {})._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0, output)
        self.assertEqual(output.messages[0]["says"], '200000204, AIS 1: Safety broadcast, "TEST, NO DANGER"')

    def test_a_station_s_family_comes_from_its_message_else_its_mmsi(self):
        # Part A of message 24 names no family: a ship's MID gives it; an AIS-SART's 970 none.
        for mmsi, family in ((200_000_205, "vessel"), (992_000_206, "aton"), (2_000_207, "base"),
                             (111_200_208, "sar"), (970_000_209, None)):
            bits = modulator.static_data_a(mmsi, "TEST")
            output = Output()
            ais.AisDecoder(144_000.0, {})._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0,
                                                output)
            with self.subTest(mmsi=mmsi):
                self.assertEqual(output.entities[f"{mmsi:09d}"].get("family"), family)


class PluginTest(unittest.TestCase):
    def test_its_channel_follows_its_frequency(self):
        self.assertIsNone(ais._channel({}))
        self.assertIsNone(ais._channel({"frequency_hz": 0}))
        channel = ais._channel({"frequency_hz": FREQUENCY_HZ})
        self.assertEqual((channel.frequency_hz, channel.width_hz, channel.rate_hz),
                         (FREQUENCY_HZ, 80_000.0, 144_000.0))

    def test_its_declaration(self):
        plugin = ais.PLUGIN
        self.assertEqual((plugin.id, plugin.name, plugin.input, plugin.family), ("ais", "AIS", "channel", "open"))
        self.assertEqual([setting.key for setting in plugin.settings], ["frequency_hz"])
        self.assertTrue(plugin.settings[0].planned)
        self.assertEqual((plugin.entity_s, plugin.track_s), (1800.0, 3600.0))
        # Its table's sections, and its stations named by their MMSI.
        self.assertEqual(plugin.groups, (("vessel", "Vessels"), ("base", "Base stations"),
                                         ("aton", "Aids to navigation"), ("sar", "SAR aircraft")))
        self.assertTrue(plugin.names)
        # Received only (AGENTS.md, Safety rules).
        self.assertEqual(plugin.transmit, ())
        self.assertEqual(plugin.outputs, ())


if __name__ == "__main__":
    unittest.main()
