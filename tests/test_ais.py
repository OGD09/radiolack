"""Tests for the AIS plugin (radiolack/plugins/ais.py) on its channel of
the span, on the test modulator's fictitious stations
(tests/ais_modulator.py's ``Fleet``): an entity per MMSI with what its
messages say, a message per frame, the fields marked not available
cleared, and the declaration."""

from __future__ import annotations

import json
import unittest
from unittest import mock

import numpy as np

from radiolack.plugins import ais, ais_link, ais_messages, core
from radiolack.plugins.core import Block, Output, _Channel
from tests import ais_modulator as modulator
from tests import test_aivdm

RECEIVER_RATE_HZ = 2_400_000.0
FREQUENCY_HZ = 162_000_000.0
CENTRE_HZ = 162_300_000.0
BLOCK = 80_000


def decoded(seconds: float, block: int = BLOCK) -> list[Output]:
    """The outputs of the plugin's decoder on the fleet sending at
    FREQUENCY_HZ, read by a receiver centred at CENTRE_HZ, over noise,
    ``block`` samples at a time, each block timed at its last sample, as
    the core's."""
    channel_input = ais._channel({"frequency_hz": FREQUENCY_HZ})
    assert channel_input is not None
    channel = _Channel(channel_input, CENTRE_HZ, RECEIVER_RATE_HZ, 1.0)
    decoder = ais.AisDecoder(channel.rate_hz, {})
    fleet = modulator.Fleet()
    rng = np.random.default_rng(5)
    noise_rms = 0.05
    outputs = []
    for start in range(0, int(seconds * RECEIVER_RATE_HZ), block):
        start_s = start / RECEIVER_RATE_HZ
        samples = (rng.normal(0, noise_rms / np.sqrt(2), block) + 1j * rng.normal(0, noise_rms / np.sqrt(2), block))
        samples = samples.astype(np.complex64) + fleet.samples(start_s, RECEIVER_RATE_HZ, block, noise_rms,
                                                               FREQUENCY_HZ - CENTRE_HZ)
        output = decoder.process(Block(channel.filter.process(samples), channel.rate_hz, FREQUENCY_HZ,
                                       1_800_000_000.0 + (start + block) / RECEIVER_RATE_HZ - channel.held_s))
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
        # Two rounds of the fleet's nine messages, one every 0.4 s, the third round's first left out.
        cls.outputs = decoded((2 * len(modulator.fleet()) - 0.25) * modulator.FLEET_INTERVAL_S)
        cls.entities = merged(cls.outputs)
        cls.messages = [message for output in cls.outputs for message in output.messages]

    def test_every_message_is_heard_on_its_channel(self):
        heard = sorted((message["ais_channel"], message["kind"], message["mmsi"]) for message in self.messages)
        sent = sorted((ais.CHANNEL_NAMES[channel], data[0] >> 2, f"{ais_messages.read(data).mmsi:09d}")
                      for channel, data in modulator.Fleet().sent)
        self.assertEqual(heard, sorted(sent * 2))

    def test_each_station_is_an_entity(self):
        self.assertEqual(sorted(self.entities), ["002000103", "002000103 notice 1", "111200105", "200000101",
                                                 "200000102", "992000104"])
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

    def test_each_station_s_shape_and_colour_on_the_map(self):
        # The type of ship once its static data came, else its family's; an aid to navigation drawn solid.
        looks = {key: (entity["shape"], entity["colour"]) for key, entity in self.entities.items()}
        self.assertEqual(looks, {"200000101": ("ship", "cargo"), "200000102": ("sailing", "pleasure"),
                                 "002000103": ("tower", "default"), "992000104": ("aton", "default"),
                                 "111200105": ("light", "default"), "002000103 notice 1": ("obstacle", "default")})
        self.assertIs(self.entities["992000104"]["outlined"], False)

    def test_a_class_b_yacht_joins_its_static_data_s_parts(self):
        yacht = self.entities["200000102"]
        keys = ("family", "class", "name", "call_sign", "ship_type", "length_metres")
        self.assertEqual({key: yacht[key] for key in keys},
                         {"family": "vessel", "class": "B", "name": "TEST PETREL", "call_sign": "QTEST2",
                          "ship_type": "Sailing", "length_metres": 11})

    def test_the_other_families(self):
        self.assertEqual(self.entities["002000103"]["family"], "base")
        self.assertEqual(self.entities["992000104"]["name"], "TEST BUOY")
        self.assertEqual(self.entities["111200105"]["altitude_m"], 450)
        # The base station's area notice, a circle of 3 km about its centre, which the core accepts.
        notice = self.entities["002000103 notice 1"]
        self.assertEqual((notice["family"], notice["name"], notice["latitude"], notice["longitude"]),
                         ("area", "Caution: divers down", -30.48, -120.18))
        [shape] = notice["geometry"]
        self.assertEqual((shape["kind"], len(shape["points"])), ("area", 36))
        core.check_geometry(notice["geometry"])

    def test_a_message_says_what_it_carries(self):
        position = next(message for message in self.messages if message["kind"] == 1)
        self.assertEqual(position["says"], "200000101, AIS 1: Position report, Under way using engine, -30.50000, "
                                           "-120.25000, {speed_kt}, course 45°, heading 46°")
        self.assertEqual(position["speed_kt"], 12.3)

    def test_the_journal_holds_each_frame_s_sentences_led_by_their_time(self):
        lines = [line for output in self.outputs for line in output.journal]
        sent = sorted((channel, data) for channel, data in modulator.Fleet().sent)
        read = []
        for time_s, line in lines:
            match = test_aivdm.TAGGED.fullmatch(line)
            self.assertIsNotNone(match, line)
            self.assertEqual(int(match["time"]), int(time_s))
            self.assertGreaterEqual(time_s, 1_800_000_000.0)
            read.append(match["sentence"])
        frames = [frame.sentences for output in self.outputs for frame in output.frames]
        self.assertEqual(read, [sentence for sentences in frames for sentence in sentences])
        heard = sorted((test_aivdm.read_back(list(sentences))[0], test_aivdm.read_back(list(sentences))[1])
                       for sentences in frames)
        self.assertEqual(heard, sorted((channel, test_aivdm.frame_bits(data)) for channel, data in sent * 2))

    def test_a_frame_s_time_is_its_signal_s_whatever_the_blocks(self):
        # Of its first data bit, after the ramp, the training sequence and the start flag, 40 bits: the fleet
        # sends a message every 0.4 s from the scene's start.
        for block in (BLOCK, 3 * BLOCK):
            with self.subTest(block=block):
                outputs = self.outputs if block == BLOCK else decoded(1.3, block)
                times = sorted({time_s for output in outputs for time_s, _ in output.journal})
                self.assertGreaterEqual(len(times), 3)
                for number, time_s in enumerate(times):
                    self.assertAlmostEqual(time_s - 1_800_000_000.0,
                                           number * modulator.FLEET_INTERVAL_S + 40 / modulator.BAUD, delta=0.001)

    def test_the_nmea_output_gives_the_bare_sentences(self):
        output = self.outputs[0]
        data = ais.nmea(output.frames)
        self.assertTrue(data.endswith(b"\r\n"))
        self.assertEqual(data.decode("ascii").split("\r\n")[:-1],
                         [sentence for frame in output.frames for sentence in frame.sentences])

    def test_the_json_output_gives_a_line_per_message(self):
        lines = ais.json_lines([frame for output in self.outputs for frame in output.frames]).decode().splitlines()
        records = [json.loads(line) for line in lines]
        self.assertEqual(len(records), len(self.messages))
        albatross = next(record for record in records if record["mmsi"] == 200_000_101 and record["type"] == 1)
        self.assertEqual(list(albatross)[:4], ["time", "type", "mmsi", "channel"])
        self.assertRegex(albatross["time"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")
        self.assertIn(albatross["channel"], ("A", "B"))
        for key in ("lat", "lon", "speed", "course", "heading", "status_text", "level_dbfs"):
            self.assertIn(key, albatross)
        static = next(record for record in records if record["mmsi"] == 200_000_101 and record["type"] == 5)
        self.assertEqual((static["shipname"], static["callsign"], static["shiptype"]), ("TEST ALBATROSS", "QTEST1", 70))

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

    def test_a_position_not_available_takes_the_station_off_the_map(self):
        decoder = ais.AisDecoder(144_000.0, {})
        placed = modulator.position_report(200_000_204, -30.0, -120.0)
        lost = modulator.position_report(200_000_204, 91.0, 181.0)
        output = Output()
        for bits in (placed, lost):
            decoder._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0, output)
        self.assertLessEqual({"latitude", "longitude"}, set(output.cleared["200000204"]))
        self.assertNotIn("latitude", output.entities["200000204"])

    def test_a_frame_whose_reader_raises_is_left_unread_and_logged_once_a_minute(self):
        decoder = ais.AisDecoder(144_000.0, {})
        data = modulator.payload(modulator.position_report(200_000_205, -30.0, -120.0))
        with mock.patch.object(ais_messages, "read", side_effect=ValueError("math domain error")):
            with self.assertLogs("radiolack.plugins.ais", "WARNING") as logged:
                self.assertIsNone(decoder._report(data, 100.0))
                self.assertIsNone(decoder._report(data, 130.0))     # counted, not logged
                self.assertIsNone(decoder._report(data, 160.0))
        self.assertEqual(len(logged.output), 2)
        self.assertIn("2 frame(s) unread", logged.output[1])
        self.assertNotIn(data.hex(), " ".join(logged.output))
        self.assertIsNotNone(decoder._report(data, 200.0))

    def test_a_decoder_made_again_keeps_the_stations_counts_and_looks_until_the_plugin_stops(self):
        # A tanker's type from its static data, then a decoder made again for new settings, as the core
        # makes it: its count goes on and its position keeps the tanker's look, not a vessel's.
        static = modulator.static_voyage(200_000_206, "QX TANKER", "QX0TK", "NOWHERE", ship_type=80)
        position = modulator.position_report(200_000_206, -30.0, -120.0)

        def read(decoder: ais.AisDecoder, *messages: list[int]) -> dict:
            output = Output()
            for bits in messages:
                decoder._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0, output)
            return output.entities["200000206"]

        first = ais.AisDecoder(144_000.0, {})
        before = read(first, static, position)
        self.assertEqual(before["messages"], 2)
        carried = ais.AisDecoder(144_000.0, {"frequency_hz": 161_975_000})
        carried.carry(first)
        after = read(carried, position)
        self.assertEqual((after["messages"], after["shape"], after["colour"]),
                         (3, before["shape"], before["colour"]))
        # A start begins without: a vessel's look from its MMSI alone.
        anew = read(ais.AisDecoder(144_000.0, {}), position)
        self.assertEqual(anew["messages"], 1)
        self.assertNotEqual((anew["shape"], anew["colour"]), (before["shape"], before["colour"]))

    def test_the_stations_kept_are_bounded_as_the_results_are(self):
        decoder = ais.AisDecoder(144_000.0, {})
        frames = [ais_link.Frame(modulator.payload(modulator.position_report(200_000_300 + index, -30.0, -120.0)),
                                 "A", index / 100, "coherent", 0) for index in range(5)]
        decoder._receiver = mock.Mock(process=mock.Mock(return_value=frames))
        with mock.patch.object(ais, "STATIONS_MAX", 3):
            decoder.process(Block(np.zeros(10, np.complex64), 144_000.0, FREQUENCY_HZ, 1.0))
            decoder.process(Block(np.zeros(10, np.complex64), 144_000.0, FREQUENCY_HZ, 2.0))
        self.assertEqual(len(decoder._heard), 3)
        self.assertEqual(ais.STATIONS_MAX, core.ENTITIES_MAX)
        # A decoder made again keeps the stations within the same bound and lets them go after their time.
        carried = ais.AisDecoder(144_000.0, {})
        carried.carry(decoder)
        others = [ais_link.Frame(modulator.payload(modulator.position_report(200_000_400 + index, -30.0, -120.0)),
                                 "A", index / 100, "coherent", 0) for index in range(2)]
        carried._receiver = mock.Mock(process=mock.Mock(return_value=others))
        with mock.patch.object(ais, "STATIONS_MAX", 3):
            carried.process(Block(np.zeros(10, np.complex64), 144_000.0, FREQUENCY_HZ, 3.0))
        self.assertEqual(len(carried._heard), 3)
        self.assertLessEqual({"200000400", "200000401"}, set(carried._heard))
        carried.process(Block(np.zeros(10, np.complex64), 144_000.0, FREQUENCY_HZ, 4.0 + ais.STATION_S))
        self.assertEqual(set(carried._heard), {"200000400", "200000401"})

    def test_an_addressed_message_names_its_addressee_alone(self):
        bits = (modulator.field_bits(12, 6) + modulator.field_bits(0, 2) + modulator.field_bits(200_000_202, 30)
                + modulator.field_bits(0, 2) + modulator.field_bits(200_000_203, 30) + modulator.field_bits(0, 2)
                + modulator.text_bits("PRIVATE", 7))
        output = Output()
        ais.AisDecoder(144_000.0, {})._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0, output)
        self.assertEqual(output.messages[0]["says"], "200000202, AIS 1: Addressed safety message, to 200000203")
        self.assertNotIn("PRIVATE", repr(output))

    def test_an_addressed_message_s_json_names_its_addressee_alone(self):
        bits = (modulator.field_bits(12, 6) + modulator.field_bits(0, 2) + modulator.field_bits(200_000_202, 30)
                + modulator.field_bits(0, 2) + modulator.field_bits(200_000_203, 30) + modulator.field_bits(0, 2)
                + modulator.text_bits("PRIVATE", 7))
        record = json.loads(ais.json_line(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0))
        self.assertEqual(record, {"time": "1970-01-01T00:00:01.000Z", "type": 12, "mmsi": 200_000_202, "channel": "A",
                                  "dest_mmsi": 200_000_203})

    def test_a_json_line_never_carries_a_name_that_the_user_gave(self):
        bits = modulator.position_report(200_000_201, -30.0, -120.0)
        line = ais.json_line(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0)
        self.assertNotIn(core.NAME_KEY_FIELD, json.loads(line))

    def test_a_json_value_that_json_cannot_write_is_written_plainly(self):
        self.assertEqual(ais._plain({"a": (1.0, float("nan")), 2: {"b": float("inf")}, "c": b"x"}),
                         {"a": [1.0, None], "2": {"b": None}, "c": "b'x'"})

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

    def read_all(self, *messages):
        decoder = ais.AisDecoder(144_000.0, {})
        output = Output()
        for bits in messages:
            decoder._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0, output)
        return output

    def test_a_weather_station_is_an_entity_of_its_own_by_its_sender_and_position(self):
        # A base station that sends two stations' data besides its own report: three entities.
        output = self.read_all(modulator.base_station(2_000_107, -30.4, -120.3, (2026, 12, 15, 12, 0, 0)),
                               modulator.weather(2_000_107, -30.6, -120.3, wind_speed=23, wind_direction=240,
                                                 air_temperature=142, pressure=214),
                               modulator.weather(2_000_107, -30.7, -120.4, water_level=1035))
        self.assertEqual(sorted(output.entities), ["002000107", "002000107 -30.60000 -120.30000",
                                                   "002000107 -30.70000 -120.40000"])
        station = output.entities["002000107 -30.60000 -120.30000"]
        self.assertEqual({key: station[key] for key in ("mmsi", "name_key", "family", "shape", "colour",
                                                        "wind_speed_kt", "air_temperature_c", "pressure_hpa")},
                         {"mmsi": "002000107", "name_key": "002000107 -30.60000 -120.30000", "family": "weather",
                          "shape": "weather", "colour": "default", "wind_speed_kt": 23, "air_temperature_c": 14.2,
                          "pressure_hpa": 1013})
        self.assertEqual(output.entities["002000107"]["family"], "base")
        # Its line: the message's name, the position, the time and the main values, a speed by its key.
        self.assertEqual(output.messages[1]["says"],
                         "002000107, AIS 1: Meteorological and hydrographic data, -30.60000, -120.30000, "
                         "day 15, 14:30 UTC, wind {wind_speed_kt}, from 240°, air 14.2 °C, 1013 hPa")
        self.assertEqual(output.messages[1]["wind_speed_kt"], 23)

    def test_a_weather_station_without_a_position_gives_its_line_alone(self):
        output = self.read_all(modulator.weather(2_000_107, None, None, wind_speed=10))
        self.assertEqual(output.entities, {})
        self.assertEqual(output.messages[0]["says"],
                         "002000107, AIS 1: Meteorological and hydrographic data, day 15, 14:30 UTC, "
                         "wind {wind_speed_kt}")

    def test_another_binary_broadcast_names_its_dac_and_fi(self):
        bits = (modulator.field_bits(8, 6) + modulator.field_bits(0, 2) + modulator.field_bits(200_000_108, 30)
                + modulator.field_bits(0, 2) + modulator.field_bits(265, 10) + modulator.field_bits(1, 6)
                + [1, 0] * 40)
        output = self.read_all(bits)
        self.assertEqual(output.messages[0]["says"], "200000108, AIS 1: Binary broadcast message, DAC 265, FI 1")
        self.assertEqual(output.entities["200000108"]["family"], "vessel")

    def test_vts_targets_are_entities_of_their_own_drawn_hollow(self):
        output = self.read_all(modulator.vts_targets(2_000_301, [
            (0, 200_000_201, 40.5, -30.25, 270, 15, 12), (3, "@@@@@@@", 40.7, -30.4, 90, 5, 3)]))
        self.assertEqual(sorted(output.entities), ["002000301 target 2", "002000301 target MMSI 200000201"])
        target = output.entities["002000301 target MMSI 200000201"]
        self.assertEqual({key: target[key] for key in ("mmsi", "family", "shape", "outlined", "speed_kt",
                                                       "target_identifier")},
                         {"mmsi": "002000301", "family": "vts", "shape": "vessel", "outlined": True,
                          "speed_kt": 12, "target_identifier": "200000201"})
        self.assertEqual(output.messages[0]["says"], "002000301, AIS 1: VTS targets, 2 targets")

    def test_spoken_for_stations_and_targets_never_take_a_vessel_s_key(self):
        # A target that names a vessel heard, a traffic signal and an observation beside it: four entities, each
        # named by a key of its own, none a vessel's nine digits but the vessel's; the shore station that speaks
        # for the target and the signal gives none of its own.
        output = self.read_all(modulator.position_report(200_000_201, 40.5, -30.25),
                               modulator.vts_targets(2_000_301, [(0, 200_000_201, 40.5, -30.25, 270, 15, 12)]),
                               modulator.traffic_signal(2_000_301, "TEST SIGNAL", 40.5, -30.25),
                               modulator.ship_weather(200_000_201, "TEST GROUND", 40.5, -30.25))
        self.assertEqual(sorted(output.entities), [
            "002000301 40.50000 -30.25000", "002000301 target MMSI 200000201", "200000201",
            "200000201 observation"])
        for key, entity in output.entities.items():
            self.assertEqual(entity["name_key"], key)
        self.assertEqual(output.entities["200000201"]["family"], "vessel")
        # Each leaves after the same 30 minutes without news as a station.
        self.assertEqual(ais.PLUGIN.entity_s, ais.STATION_S)

    def test_a_traffic_signal_is_an_entity_by_its_position(self):
        output = self.read_all(modulator.traffic_signal(2_000_302, "TEST SIGNAL", 41.2, -29.8, signal=3, hour=15,
                                                        minute=45, next_signal=4),
                               modulator.traffic_signal(2_000_302, "TEST SIGNAL", None, None))
        self.assertEqual(list(output.entities), ["002000302 41.20000 -29.80000"])
        signal = output.entities["002000302 41.20000 -29.80000"]
        self.assertEqual((signal["family"], signal["shape"], signal["name"]), ("signal", "signal", "TEST SIGNAL"))
        self.assertEqual(output.messages[0]["says"],
                         "002000302, AIS 1: Traffic signal, TEST SIGNAL, 41.20000, -29.80000, "
                         "signal: IALA 3: proceed, one-way traffic, next: IALA 4: proceed, two-way traffic, "
                         "at 15:45 UTC")
        self.assertEqual(len(output.messages), 2)

    def test_a_ship_s_observation_is_a_weather_entity_beside_the_ship(self):
        output = self.read_all(modulator.position_report(200_000_101, 42.0, -31.5),
                               modulator.ship_weather(200_000_101, "TEST GROUND", 42.0, -31.5, wind_speed=18,
                                                      present_weather=2))
        self.assertEqual(sorted(output.entities), ["200000101", "200000101 observation"])
        self.assertEqual(output.entities["200000101 observation"]["family"], "weather")
        self.assertEqual(output.messages[1]["says"],
                         "200000101, AIS 1: Weather observation, 42.00000, -31.50000, day 15, 14:30 UTC, "
                         "TEST GROUND, Rain, wind {wind_speed_kt}")

    def test_extended_static_data_joins_the_vessel(self):
        output = self.read_all(modulator.position_report(200_000_101, 42.0, -31.5),
                               modulator.extended_static(200_000_101, air_draught_cm=4_550,
                                                         ports=("ZZAAA", "ZZBBB", ""), persons=24))
        self.assertEqual(list(output.entities), ["200000101"])
        vessel = output.entities["200000101"]
        self.assertEqual((vessel["air_draught_metres"], vessel["next_port"], vessel["persons_on_board"],
                          vessel["speed_kt"]), (45.5, "ZZBBB", 24, 12.3))
        self.assertEqual(output.messages[1]["says"], "200000101, AIS 1: Extended static and voyage data, "
                                                     "next port ZZBBB, air draught 45.5 m, 24 on board")

    def test_a_text_description_goes_to_the_journal(self):
        output = self.read_all(modulator.text_description(200_000_101, "TEST NOTICE"))
        self.assertEqual(output.messages[0]["says"], '200000101, AIS 1: Text description, "TEST NOTICE"')

    def test_the_older_international_broadcasts(self):
        # FI 0's text to the journal alone; FI 11's station the same entity as FI 31's from the same place; FI 16's
        # targets as FI 17's; FI 25's raw codes on the ship's own entity.
        output = self.read_all(
            modulator.text_telegram(2_000_103, "TEST BROADCAST TEXT", sequence=5),
            modulator.weather(2_000_103, -30.6, -120.3, wind_speed=20, pressure=214),
            modulator.legacy_weather(2_000_103, -30.6, -120.3, wind_speed=23, air_temperature=742, pressure=213),
            modulator.vts_targets(2_000_301, [(0, 200_000_201, 40.5, -30.25, 270, 15, 12)], fi=16),
            modulator.position_report(200_000_101, -30.5, -120.25),
            modulator.dangerous_cargo(200_000_101, 3, 9, 2, 1_203, 125))
        # The text's sender heard, as any station; the targets' sender speaks for them alone.
        self.assertEqual(sorted(output.entities), ["002000103", "002000103 -30.60000 -120.30000",
                                                   "002000301 target MMSI 200000201", "200000101"])
        self.assertNotIn("text", output.entities["002000103"])
        station = output.entities["002000103 -30.60000 -120.30000"]
        self.assertEqual((station["family"], station["wind_speed_kt"], station["air_temperature_c"],
                          station["pressure_hpa"]), ("weather", 23, 14.2, 1013))
        self.assertEqual(output.entities["002000301 target MMSI 200000201"]["family"], "vts")
        ship = output.entities["200000101"]
        self.assertEqual({key: ship[key] for key in ("cargo_report_code", "cargo_class_code", "cargo_category_code",
                                                     "cargo_identifier_code", "cargo_quantity", "family")},
                         {"cargo_report_code": 3, "cargo_class_code": 9, "cargo_category_code": 2,
                          "cargo_identifier_code": 1_203, "cargo_quantity": 12.5, "family": "vessel"})
        self.assertEqual([message["says"] for message in output.messages], [
            '002000103, AIS 1: Text, "TEST BROADCAST TEXT"',
            "002000103, AIS 1: Meteorological and hydrographic data, -30.60000, -120.30000, day 15, 14:30 UTC, "
            "wind {wind_speed_kt}, 1013 hPa",
            "002000103, AIS 1: Meteorological and hydrographic data, older format, -30.60000, -120.30000, "
            "day 15, 14:30 UTC, wind {wind_speed_kt}, air 14.2 °C, 1013 hPa",
            "002000301, AIS 1: VTS targets, older format, 1 target",
            "200000101, AIS 1: Position report, Under way using engine, -30.50000, -120.25000, {speed_kt}, "
            "course 87.5°, heading 88°",
            "200000101, AIS 1: Dangerous cargo"])

    def test_inland_ais(self):
        # The ship's inland data on its own entity; gauges, a bridge and signal stations, without a position, the
        # table's entities; the older signal status placed; a waterway text and a weather warning in the journal.
        output = self.read_all(
            modulator.position_report(200_000_301, 40.5, -30.25),
            modulator.inland_static(200_000_301, eni="09912345", length_dm=1105, kind=8030, loaded=1),
            modulator.inland_persons(200_000_301, crew=4, passengers=0, personnel=1),
            modulator.water_levels(2_000_401, "ZZ", [(1501, 0, 352), (1502, 4, -48)]),
            modulator.bridge_clearance(2_000_401, "ZZ", "ZZ001", "BR001", 1234, 712, minutes=605),
            modulator.signal_station(2_000_401, "ZZ", "ZZ001", 2, 3, 987, 6, (5, 4)),
            modulator.signal_status(2_000_401, 40.6, -30.3, 6, 544_400_000),
            modulator.isrs_text(2_000_401, "ZZ", "ZZ001", "TX001", 55, "TEST WATERWAY NOTICE"),
            modulator.emma_warning(2_000_401, (26, 12, 16, 8, 0), (26, 12, 17, 18, 30), (40.5, -30.25),
                                   (40.6, -30.1), kind=5, intensity=2, wind=0))
        self.assertEqual(sorted(output.entities), [
            "002000401", "002000401 40.60000 -30.30000", "002000401 bridge ZZ ZZ001 BR001 01234",
            "002000401 gauge ZZ 1501", "002000401 gauge ZZ 1502", "002000401 signal ZZ ZZ001 Lock 3 00987",
            "200000301"])
        ship = output.entities["200000301"]
        self.assertEqual({key: ship[key] for key in ("eni", "inland_type", "length_metres", "crew_on_board",
                                                     "passengers_on_board", "shape", "colour", "family")},
                         {"eni": "09912345", "inland_type": "Container vessel", "length_metres": 110.5,
                          "crew_on_board": 4, "passengers_on_board": 0, "shape": "ship", "colour": "cargo",
                          "family": "vessel"})
        gauge = output.entities["002000401 gauge ZZ 1501"]
        self.assertEqual((gauge["family"], gauge["water_level_metres"], "latitude" in gauge), ("weather", 3.52, False))
        self.assertEqual(output.entities["002000401 bridge ZZ ZZ001 BR001 01234"]["family"], "signal")
        self.assertEqual(output.entities["002000401 40.60000 -30.30000"]["lights"], "Red, green, green, green")
        # The text's and the warning's sender heard, none of their fields on it.
        self.assertNotIn("isrs_code", output.entities["002000401"])
        self.assertNotIn("emma_type", output.entities["002000401"])
        self.assertEqual([message["says"] for message in output.messages], [
            "200000301, AIS 1: Position report, Under way using engine, 40.50000, -30.25000, {speed_kt}, "
            "course 87.5°, heading 88°",
            "200000301, AIS 1: Inland static and voyage data, ENI 09912345, Container vessel",
            "200000301, AIS 1: Persons on board, crew 4, 0 passengers, 1 shipboard personnel",
            "002000401, AIS 1: Water levels, Gauge ZZ 1501 3.52 m, Gauge ZZ 1502 -0.48 m",
            "002000401, AIS 1: Bridge clearance, Bridge ZZ ZZ001 BR001 01234, clearance 7.12 m, at 10:05 UTC",
            "002000401, AIS 1: Signal station, Lock signal station 3, lights: Red, green",
            "002000401, AIS 1: Signal status, 40.60000, -30.30000, lights: Red, green, green, green",
            '002000401, AIS 1: Waterway text, at ZZ ZZ001 TX001 00055, "TEST WATERWAY NOTICE"',
            "002000401, AIS 1: Weather warning, Fog, Medium, from 2026-12-16 08:00 UTC, until 2026-12-17 18:30 UTC, "
            "from 40.50000, -30.25000, to 40.60000, -30.10000"])

    def test_inland_convoy_control_and_geographic_notice(self):
        # The convoy on the ship's own entity; the control message to the journal alone; the geographic notice drawn
        # as an area notice is, and cancelled likewise.
        output = self.read_all(
            modulator.position_report(200_000_301, 40.5, -30.25),
            modulator.convoy(200_000_301, 37, [(2_345_678, 1), (12_345_678, 3)]),
            modulator.control_message(2_000_401, "ZZ", "ZZ001", 12, 34, 200, 11, interval=6),
            modulator.geographic_notice(2_000_401, 8, 18, [modulator.inland_circle(40.5, -30.25, 300, scale=1),
                                                           modulator.inland_text("TEST CLOSURE")], action=1))
        self.assertEqual(sorted(output.entities), ["002000401", "002000401 notice 8", "200000301"])
        ship = output.entities["200000301"]
        self.assertEqual({key: ship[key] for key in ("convoy_formation", "barges", "barge_list", "family")},
                         {"convoy_formation": 37, "barges": 2,
                          "barge_list": "02345678 loaded, 12345678 loaded with dangerous cargo", "family": "vessel"})
        self.assertNotIn("controlled_application", output.entities["002000401"])
        notice = output.entities["002000401 notice 8"]
        self.assertEqual({key: notice[key] for key in ("family", "shape", "name", "notice_action", "text")},
                         {"family": "area", "shape": "obstacle", "name": "Caution: fairway closed",
                          "notice_action": "Directive", "text": "TEST CLOSURE"})
        core.check_geometry(notice["geometry"])
        self.assertEqual([message["says"] for message in output.messages][1:], [
            "200000301, AIS 1: Convoy, formation 37, barges 02345678 loaded, 12345678 loaded with dangerous cargo",
            "002000401, AIS 1: Control message, at ZZ ZZ001, km 12 to 34, Enables DAC 200, FI 11, every 6 min, "
            "for 120 min",
            "002000401, AIS 1: Geographic notice, Caution: fairway closed, 40.50000, -30.25000, Directive, "
            'from 12-24 06:00 UTC, for 120 min, "TEST CLOSURE"'])
        cancelled = self.read_all(
            modulator.geographic_notice(2_000_401, 8, 18, [modulator.inland_circle(40.5, -30.25, 300)]),
            modulator.geographic_notice(2_000_401, 8, 126, [], duration=0))
        self.assertEqual((list(cancelled.entities), cancelled.gone), ([], ["002000401 notice 8"]))

    def test_regional_stations_locks_and_monitoring(self):
        # The Seaway's stations each an entity under Weather, its lock under Traffic signals, its lock times to the
        # journal alone; the GLA's monitoring data on the aid's own entity.
        output = self.read_all(
            modulator.seaway(2_000_401, 1, [modulator.seaway_weather("ZZTEST1", 40.5, -30.25, wind=123, air=-35)]),
            modulator.lockage_order(2_000_401, "ZZLOCK1", 40.6, -30.3, [("TEST VESSEL ONE", 1, (12, 24, 7, 30))]),
            modulator.lock_times(2_000_401, "TEST VESSEL ONE", "ZZPLACE", (12, 24, 5, 10), "ZZLOCK1",
                                 (12, 24, 7, 30), "ZZLOCK2", (12, 24, 9, 0), "ZZLOCK2"),
            modulator.aton_monitoring(992_000_101, 250, racon=2, light=1))
        self.assertEqual(sorted(output.entities), ["002000401", "002000401 lock ZZLOCK1", "002000401 seaway ZZTEST1",
                                                   "992000101"])
        station = output.entities["002000401 seaway ZZTEST1"]
        self.assertEqual({key: station[key] for key in ("family", "name", "wind_speed_kt", "air_temperature_c",
                                                        "latitude")},
                         {"family": "weather", "name": "ZZTEST1", "wind_speed_kt": 12.3, "air_temperature_c": -3.5,
                          "latitude": 40.5})
        lock = output.entities["002000401 lock ZZLOCK1"]
        self.assertEqual({key: lock[key] for key in ("family", "name", "lockage_order")},
                         {"family": "signal", "name": "Lock ZZLOCK1",
                          "lockage_order": "TEST VESSEL ONE up 12-24 07:30"})
        self.assertNotIn("vessel", output.entities["002000401"])
        aid = output.entities["992000101"]
        self.assertEqual({key: aid[key] for key in ("family", "supply_volts", "racon", "light", "off_position")},
                         {"family": "aton", "supply_volts": 12.5, "racon": "Operational", "light": "On",
                          "off_position": False})
        self.assertEqual([message["says"] for message in output.messages], [
            "002000401, AIS 1: Seaway weather and water, ZZTEST1",
            "002000401, AIS 1: Seaway locks, Lock ZZLOCK1, 40.60000, -30.30000, 12-24 06:00 UTC, "
            "order: TEST VESSEL ONE up 12-24 07:30",
            "002000401, AIS 1: Seaway locks, 12-24 06:00 UTC, TEST VESSEL ONE, last at ZZPLACE, 12-24 05:10 UTC, "
            "first lock ZZLOCK1, ETA 12-24 07:30 UTC, second lock ZZLOCK2, ETA 12-24 09:00 UTC, delay at ZZLOCK2",
            "992000101, AIS 1: Aid to navigation monitoring, supply 12.5 V, RACON: Operational, light: On, "
            "health: Good"])

    def test_the_us_coast_guard_s_and_denmark_s_broadcasts(self):
        # A notice drawn as Inland AIS's, a linked text to the journal alone, an environmental site, a waterway's
        # place and vessels on one entity, a lock without a position and an intended route drawn as a line.
        output = self.read_all(
            modulator.uscg_notice(2_000_401, 7, 47, [modulator.inland_circle(40.5, -30.25, 250)]),
            modulator.linked_text(2_000_401, 7, "TEST LINKED TEXT"),
            modulator.uscg_environmental(2_000_401, [modulator.uscg_site_location(3, 40.6, -30.3),
                                                     modulator.uscg_sensor_report(11, 3, speed=12, direction=270)]),
            modulator.waterway_place(2_000_401, 12, 0, 40.7, -30.35, "ZZ TEST LOCK"),
            modulator.waterway_vessels(2_000_401, 12, 0, [(200_000_301, (24, 6, 30), 0, 1, 0, 6)]),
            modulator.lock_status(2_000_401, "ZZ01", "ZZT", hour=6, minute=30, status=1),
            modulator.intended_route(2_000_401, [(40.5, -30.25), (40.6, -30.1)]))
        self.assertEqual(sorted(output.entities), [
            "002000401", "002000401 intended route", "002000401 lock ZZ01", "002000401 notice 7",
            "002000401 site 3", "002000401 waterway 12"])
        self.assertEqual(output.entities["002000401 notice 7"]["geometry"][0]["kind"], "area")
        self.assertNotIn("linkage_id", output.entities["002000401"])
        site = output.entities["002000401 site 3"]
        self.assertEqual({key: site[key] for key in ("family", "latitude", "wind_speed_kt", "wind_from_deg")},
                         {"family": "weather", "latitude": 40.6, "wind_speed_kt": 12, "wind_from_deg": 270})
        waterway = output.entities["002000401 waterway 12"]
        self.assertEqual({key: waterway[key] for key in ("family", "name", "waterway", "latitude", "waterway_vessels")},
                         {"family": "signal", "name": "ZZ TEST LOCK", "waterway": "Lock", "latitude": 40.7,
                          "waterway_vessels": "200000301 up, in the lock, chamber 1, straight, day 24, 06:30"})
        lock = output.entities["002000401 lock ZZ01"]
        self.assertEqual({key: lock[key] for key in ("family", "name", "lock_status")},
                         {"family": "signal", "name": "Lock ZZ01", "lock_status": "Operating normally"})
        self.assertNotIn("latitude", lock)
        route = output.entities["002000401 intended route"]
        self.assertEqual((route["family"], route["geometry"][0]["kind"]), ("route", "line"))
        self.assertEqual([message["says"] for message in output.messages], [
            "002000401, AIS 1: Geographic notice, Ice: ice edge, 40.50000, -30.25000, Advisement, "
            "from 12-24 06:00 UTC, for 120 min",
            '002000401, AIS 1: Linked text, for message 7, "TEST LINKED TEXT"',
            "002000401, AIS 1: Environmental data, site 3",
            "002000401, AIS 1: Waterways management, ZZ TEST LOCK, 40.70000, -30.35000, Lock",
            "002000401, AIS 1: Waterways management, Lock, "
            "vessels: 200000301 up, in the lock, chamber 1, straight, day 24, 06:30",
            "002000401, AIS 1: Lock status, Lock ZZ01, 06:30 UTC, Operating normally",
            "002000401, AIS 1: Route, Intended route, 40.50000, -30.25000, for 120 min, "
            "next waypoint at 12-24 06:00 UTC, 2 waypoints"])

    def test_another_version_of_a_us_coast_guard_s_message_is_named_in_the_journal(self):
        output = self.read_all(modulator.uscg_notice(2_000_401, 7, 47, [], version=1))
        self.assertEqual(list(output.entities), [])
        self.assertEqual(output.messages[0]["says"], "002000401, AIS 1: Geographic notice, version 1, not read")

    NOTICE = "002000401 notice 7"

    def notice(self, linkage=7, notice=10, duration=120):
        return modulator.area_notice(2_000_401, linkage, notice, [modulator.circle(40.5, -30.25, 50, scale=2)],
                                     duration=duration)

    def test_an_area_notice_is_an_entity_drawn_on_the_map(self):
        output = self.read_all(self.notice())
        self.assertEqual(list(output.entities), [self.NOTICE])
        notice = output.entities[self.NOTICE]
        self.assertEqual({key: notice[key] for key in ("mmsi", "name_key", "family", "shape", "colour", "name",
                                                       "latitude")},
                         {"mmsi": "002000401", "name_key": self.NOTICE, "family": "area", "shape": "obstacle",
                          "colour": "default", "name": "Caution: divers down", "latitude": 40.5})
        [circle] = notice["geometry"]
        self.assertEqual((circle["kind"], len(circle["points"])), ("area", 36))
        core.check_geometry(notice["geometry"])
        self.assertEqual(output.messages[0]["says"],
                         "002000401, AIS 1: Area notice, Caution: divers down, 40.50000, -30.25000, "
                         "from 12-24 06:00 UTC, for 120 min")
        self.assertNotIn("geometry", output.messages[0])

    def test_a_cancellation_removes_the_notice_at_once(self):
        decoder = ais.AisDecoder(144_000.0, {})
        first, later = Output(), Output()
        decoder._read(ais_messages.read(modulator.payload(self.notice())), self.frame(self.notice()), 1.0, first)
        cancellation = self.notice(notice=126)
        decoder._read(ais_messages.read(modulator.payload(cancellation)), self.frame(cancellation), 2.0, later)
        self.assertEqual((later.entities, later.gone), ({}, [self.NOTICE]))
        self.assertEqual(later.messages[0]["says"], "002000401, AIS 1: Area notice, cancels notice 7")
        # Cancelled, then announced again, within one block: it stays.
        output = self.read_all(self.notice(), self.notice(duration=0), self.notice())
        self.assertEqual((list(output.entities), output.gone), ([self.NOTICE], []))

    def test_a_hundred_notices_and_routes_at_most_the_one_heard_longest_ago_leaving_first(self):
        decoder = ais.AisDecoder(144_000.0, {})
        output = Output()
        for linkage in range(1, ais.DRAWN_MAX + 1):
            bits = self.notice(linkage=linkage)
            decoder._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0, output)
        bits = self.notice(linkage=1)       # the first heard again: the second is now the oldest
        decoder._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0, output)
        bits = modulator.route(2_000_401, 9, [(40.5, -30.25), (40.6, -30.1)])
        decoder._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0, output)
        self.assertEqual(output.gone, ["002000401 notice 2"])
        self.assertEqual(len(output.entities), ais.DRAWN_MAX)
        self.assertIn("002000401 route 9", output.entities)

    def test_a_route_is_an_entity_drawn_as_a_line(self):
        output = self.read_all(modulator.route(2_000_402, 9, [(40.5, -30.25), (40.6, -30.1), (40.8, -30.0)]))
        route = output.entities["002000402 route 9"]
        self.assertEqual((route["family"], route["shape"], route["name"], route["waypoints"]),
                         ("route", "point", "Recommended route", 3))
        self.assertEqual(route["geometry"][0]["kind"], "line")
        self.assertEqual(output.messages[0]["says"],
                         "002000402, AIS 1: Route, Recommended route, 40.50000, -30.25000, from 12-24 06:00 UTC, "
                         "for 600 min, 3 waypoints")
        # A later message that gives one waypoint clears the line.
        output = self.read_all(modulator.route(2_000_402, 9, [(40.5, -30.25), (40.6, -30.1)]),
                               modulator.route(2_000_402, 9, [(40.5, -30.25)]))
        self.assertEqual(output.cleared, {"002000402 route 9": ["geometry"]})
        self.assertNotIn("geometry", output.entities["002000402 route 9"])

    def test_each_environmental_site_is_a_weather_entity_of_its_own(self):
        output = self.read_all(modulator.environmental(2_000_403, [
            modulator.site_location(3, 40.5, -30.25), modulator.station_id(3, "TEST GAUGE"),
            modulator.sensor_report(9, 4, air_temperature=125)]))
        self.assertEqual(sorted(output.entities), ["002000403 site 3", "002000403 site 4"])
        gauge = output.entities["002000403 site 3"]
        self.assertEqual((gauge["family"], gauge["shape"], gauge["name"], gauge["latitude"]),
                         ("weather", "weather", "TEST GAUGE", 40.5))
        self.assertEqual(output.entities["002000403 site 4"]["air_temperature_c"], 12.5)
        self.assertEqual(output.messages[0]["says"], "002000403, AIS 1: Environmental data, site 3, site 4")

    def test_a_vessel_keeps_its_type_s_look_between_its_static_data(self):
        decoder = ais.AisDecoder(144_000.0, {})
        looks = []
        for bits in (modulator.position_report(200_000_210, -30.0, -120.0),
                     modulator.static_voyage(200_000_210, "TEST TANKER", "QTEST3", "NOWHERE", ship_type=80),
                     modulator.position_report(200_000_210, -30.0, -120.0)):
            output = Output()
            decoder._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0, output)
            entity = output.entities["200000210"]
            looks.append((entity["shape"], entity["colour"]))
        self.assertEqual(looks, [("vessel", "default"), ("tanker", "tanker"), ("tanker", "tanker")])

    def test_a_virtual_aid_to_navigation_is_drawn_hollow(self):
        bits = modulator.aid_to_navigation(992_000_211, -30.0, -120.0, "TEST MARK", virtual=True)
        output = Output()
        ais.AisDecoder(144_000.0, {})._read(ais_messages.read(modulator.payload(bits)), self.frame(bits), 1.0, output)
        self.assertEqual({key: output.entities["992000211"][key] for key in ("shape", "colour", "outlined")},
                         {"shape": "aton", "colour": "default", "outlined": True})

    def test_each_type_of_ship_s_look(self):
        # Table 51's codes by group; a reserved code, 0, and Other (the tens 9) as a vessel of no known type.
        for codes, expected in (((30, 38, 12, 13), ("fishing", "fishing")),
                                ((31, 32, 52, 86, 50, 51, 1, 19, 35, 59), ("tug", "service")),
                                ((36,), ("sailing", "pleasure")), ((37,), ("pleasure", "pleasure")),
                                ((20, 29, 40, 45, 49), ("high-speed", "high-speed")),
                                ((60, 65, 69), ("passenger", "passenger")), ((70, 76, 79), ("ship", "cargo")),
                                ((80, 85, 89), ("tanker", "tanker")), ((0, 90, 99, 100, 255), ("vessel", "default"))):
            for code in codes:
                with self.subTest(code=code):
                    self.assertEqual(ais.look(code), expected)


class PluginTest(unittest.TestCase):
    def test_its_channel_follows_its_frequency(self):
        self.assertIsNone(ais._channel({}))
        self.assertIsNone(ais._channel({"frequency_hz": 0}))
        channel = ais._channel({"frequency_hz": FREQUENCY_HZ})
        self.assertEqual((channel.frequency_hz, channel.width_hz, channel.rate_hz),
                         (FREQUENCY_HZ, 80_000.0, 144_000.0))

    def test_each_reserved_rate_brings_its_channel_to_144_kS_s(self):
        self.assertEqual(ais.RESERVED_RATES_HZ, tuple(sorted(ais.RESERVED_RATES_HZ)))
        self.assertLessEqual(ais.RESERVED_RATES_HZ[-1], 8e6)        # a SoapySDR source's highest
        channel = ais._channel({"frequency_hz": FREQUENCY_HZ})
        for rate_hz in ais.RESERVED_RATES_HZ:
            with self.subTest(rate_hz=rate_hz):
                taken = _Channel(channel, FREQUENCY_HZ + ais.RESERVED_OFFSET_HZ, rate_hz, 1.0)
                self.assertEqual(taken.rate_hz, 144_000.0)

    def test_its_declaration(self):
        plugin = ais.PLUGIN
        self.assertEqual((plugin.id, plugin.name, plugin.input, plugin.family), ("ais", "AIS", "channel", "open"))
        self.assertEqual([setting.key for setting in plugin.settings], ["frequency_hz"])
        self.assertTrue(plugin.settings[0].planned)
        self.assertEqual((plugin.entity_s, plugin.track_s), (1800.0, 3600.0))
        # Its table's sections, and its stations named by their MMSI.
        self.assertEqual(plugin.groups, (("vessel", "Vessels"), ("base", "Base stations"),
                                         ("aton", "Aids to navigation"), ("sar", "SAR aircraft"),
                                         ("weather", "Weather"), ("vts", "VTS targets"),
                                         ("signal", "Traffic signals"), ("area", "Area notices"),
                                         ("route", "Routes")))
        self.assertTrue(plugin.names)
        # Received only (AGENTS.md, Safety rules).
        self.assertEqual(plugin.transmit, ())
        # Its saved journal in NMEA, and its local outputs, off by default, whose clients' bytes are discarded.
        self.assertEqual(plugin.journal, core.NMEA)
        self.assertEqual([(output.name, output.label, output.port) for output in plugin.outputs],
                         [("nmea", "NMEA", 10110), ("json", "JSON", 8435)])
        self.assertTrue(all(output.connect is core.discard for output in plugin.outputs))

    def test_it_reserves_its_receiver_with_the_channel_its_image_and_the_dc_apart(self):
        # 256 kHz above the channel, at an RTL-SDR's 1.024 MS/s first (plugins.md, What AIS is: Reserved): the
        # channel, 80 kHz, within 65% of the narrowest span, as the ISM sensors' share, its IQ image, mirrored
        # about the centre, clear of it, and the DC beyond its edge by more than AIS's channel filter's own
        # band and transition, 8.5 and 5 kHz.
        reservation = ais.PLUGIN.reserve({"frequency_hz": 162_000_000})
        self.assertEqual((reservation.centre_hz, reservation.rates_hz[0]), (162_256_000.0, 1_024_000.0))
        self.assertEqual(list(reservation.rates_hz), sorted(reservation.rates_hz))
        self.assertTrue(all(rate >= 1_000_000 for rate in reservation.rates_hz))
        low, high = 162_000_000 - 40_000 - reservation.centre_hz, 162_000_000 + 40_000 - reservation.centre_hz
        self.assertLessEqual(-low, 0.65 * reservation.rates_hz[0] / 2)          # within the narrowest span
        self.assertLess(high, 0)        # all below the centre: its image, from -high to -low, lies apart
        self.assertGreater(-high, 8_500 + 5_000)                                # the DC beyond its edge
        # The analogue bandwidth reaches the channel's far edge on either side of the centre.
        self.assertEqual(reservation.min_bandwidth_hz, 2 * -low)
        # It follows the Frequency.
        self.assertEqual(ais.PLUGIN.reserve({"frequency_hz": 161_000_000}).centre_hz, 161_256_000.0)
        self.assertTrue(ais.PLUGIN.describe()["reserves"])
        with self.assertRaisesRegex(ValueError, "^AIS cannot reserve the receiver: its Frequency is not set$"):
            ais.PLUGIN.reserve({"frequency_hz": 0})

if __name__ == "__main__":
    unittest.main()
