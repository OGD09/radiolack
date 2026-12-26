"""The ISM sensors' plugin (radiolack/plugins/ism.py, docs/design/plugins.md,
ISM sensors, the fifth plugin): its channel, its decoder on the test
modulator's fictitious probes, as the receiver's samples through the
core's channel filter, and its results' fields and lines."""

from __future__ import annotations

import json
import unittest

import numpy as np

from radiolack.plugins import ism, ism_meters
from radiolack.plugins.core import Block, ChannelInput, Output, Reservation, Waiting, _Channel, channel_waits
from radiolack.plugins.pulses import Frame, Reading
from tests import ism_modulator as modulator

RECEIVER_RATE_HZ = 2_048_000.0
CENTRE_HZ = 434_000_000.0
FREQUENCY_HZ = 433_920_000.0
BLOCK = 68_266          # about 1/30 s at the receiver's rate, as the engine's blocks


def decoded(probes: modulator.Probes, seconds: float, width: str = "250", ticked: dict | None = None,
            centre_hz: float = CENTRE_HZ, rate_hz: float = RECEIVER_RATE_HZ, dc_db: float | None = None,
            block_s: float = BLOCK / RECEIVER_RATE_HZ) -> list:
    """The outputs of the plugin's decoder on ``probes`` sending at
    FREQUENCY_HZ, read by a receiver centred at ``centre_hz`` at
    ``rate_hz``, over noise, with the protocols' boxes of ``ticked``, the
    others ticked; with ``dc_db``, a receiver's DC line at its centre, that
    much above the noise in the sensors' 250 kHz. It comes ``block_s`` at a
    time, each block timed at its last sample, as the core's."""
    channel_input = ism._channel({"frequency_hz": FREQUENCY_HZ, "width": width, **(ticked or {})})
    assert channel_input is not None
    channel = _Channel(channel_input, centre_hz, rate_hz, 1.0)
    decoder = ism.IsmDecoder(channel.rate_hz, ticked or {})
    rng = np.random.default_rng(5)
    noise_rms = 0.05
    dc = 0j if dc_db is None else np.sqrt(10 ** (dc_db / 10) * noise_rms ** 2 / rate_hz
                                          * modulator.SENSORS_WIDTH_HZ) * np.exp(0.4j)
    block = round(block_s * rate_hz)
    outputs = []
    for start in range(0, int(seconds * rate_hz), block):
        start_s = start / rate_hz
        samples = (rng.normal(0, noise_rms / np.sqrt(2), block) + 1j * rng.normal(0, noise_rms / np.sqrt(2), block))
        samples = (samples + dc).astype(np.complex64) + probes.samples(start_s, rate_hz, block, noise_rms,
                                                                       FREQUENCY_HZ - centre_hz)
        output = decoder.process(Block(channel.filter.process(samples), channel.rate_hz, FREQUENCY_HZ,
                                       1_800_000_000.0 + (start + block) / rate_hz - channel.held_s))
        if output is not None:
            outputs.append(output)
    return outputs


class DecoderTest(unittest.TestCase):
    def check(self, outputs: list, probes: modulator.Probes, rounds: int) -> None:
        entities: dict[str, dict] = {}
        for output in outputs:
            entities.update(output.entities)
        expected = {}
        for sent in probes.sent:
            model = {"Nexus": "Nexus-TH", "Oregon Scientific v3 THGR810": "Oregon-THGR810"}[sent.protocol]
            expected[f"{model} {sent.id} ch {sent.values['channel']}"] = sent
        self.assertEqual(set(entities), set(expected))
        for key, sent in expected.items():
            with self.subTest(sensor=key):
                fields = entities[key]
                self.assertEqual(fields["temperature_c"], sent.values["temperature_C"])
                self.assertEqual(fields["humidity_pct"], sent.values["humidity"])
                self.assertEqual(fields["battery"], "OK" if sent.values["battery_ok"] else "Low")
                self.assertEqual((fields["identifier"], fields["channel"], fields["family"]),
                                 (sent.id, sent.values["channel"], "weather"))
                # The name follows the model and channel, whatever identifier the probe draws; the name itself
                # stays with the engine and the interfaces, never in the results nor the journal's lines.
                self.assertEqual(fields["name_key"], f"{key.split()[0]} ch {sent.values['channel']}")
                self.assertNotIn("name", fields)
                self.assertEqual(fields["frames"], rounds)
                self.assertGreater(fields["level_db"], 10.0)
        for output in outputs:
            for message in output.messages:
                self.assertNotIn("name", message)
                self.assertNotIn("name_key", message)
        # Each sensor's frequency, to the kHz, near the offset it was sent at.
        for key, sent in expected.items():
            offset_hz = probes.offsets_hz[probes.sent.index(sent)]
            self.assertAlmostEqual(entities[key]["frequency_hz"] - FREQUENCY_HZ, offset_hz, delta=5_000.0, msg=key)

    def test_its_channel_s_probes_become_its_sensors(self):
        probes = modulator.Probes(interval_s=1.0)
        # Two rounds of the three probes, each read once a round.
        outputs = decoded(probes, 6.2)
        self.check(outputs, probes, 2)
        messages = [message for output in outputs for message in output.messages]
        self.assertEqual(len(messages), 6)
        first = probes.sent[0]
        self.assertEqual(messages[0]["says"],
                         f"Nexus-TH {first.id} ch {first.values['channel']}: "
                         f"{first.values['temperature_C']:g} °C, {first.values['humidity']} %, battery OK")
        self.assertEqual(messages[0]["protocol"], "Nexus")
        # Each frame's JSON line, the saved journal's and the JSON output's alike, at the frame's time, the probes
        # sending one a second from the scene's start, rtl_433's fields as the protocol read them.
        lines = [line for output in outputs for line in output.journal]
        self.assertEqual([line for _, line in lines], [frame for output in outputs for frame in output.frames])
        self.assertEqual(len(lines), 6)
        # The frequency that each frame's entity shows, to the kHz.
        shown = [output.entities[f"{message['model']} {message['identifier']} ch {message['channel']}"]["frequency_hz"]
                 for output in outputs for message in output.messages]
        for number, (time_s, line) in enumerate(lines):
            self.assertAlmostEqual(time_s, 1_800_000_000.0 + number, delta=0.1)
            sent = probes.sent[number % 3]
            found = json.loads(line)
            self.assertEqual(list(found)[:3], ["time", "model", "id"])
            self.assertFalse({"name", "name_key"} & set(found))     # the names given stay with the engine
            self.assertEqual(found["time"][:20], f"2027-01-15T08:00:0{number}.")
            self.assertRegex(found["time"], r"^2027-01-15T08:00:0\d\.\d{3}Z$")
            self.assertEqual(found["id"], sent.id)
            self.assertEqual({key: found[key] for key in sent.values}, sent.values)
            self.assertAlmostEqual(found["freq"], shown[number] / 1e6, delta=0.0011)
            self.assertGreater(found["snr"], 10)
        self.assertEqual(json.loads(lines[0][1])["temperature_C"], first.values["temperature_C"])
        self.assertEqual(ism.json_lines([lines[0][1], lines[1][1]]), f"{lines[0][1]}\n{lines[1][1]}\n".encode())

    def test_a_frame_s_time_is_its_signal_s_whatever_the_blocks(self):
        # The probes send one a second from the scene's start.
        for block_s in (BLOCK / RECEIVER_RATE_HZ, 0.1):
            with self.subTest(block_s=block_s):
                times = [time_s for output in decoded(modulator.Probes(interval_s=1.0), 3.2, block_s=block_s)
                         for time_s, _ in output.journal]
                self.assertEqual(len(times), 3)
                for number, time_s in enumerate(times):
                    self.assertAlmostEqual(time_s, 1_800_000_000.0 + number, delta=0.005)

    def test_the_wider_channel_too(self):
        probes = modulator.Probes(interval_s=1.0)
        self.check(decoded(probes, 3.2, width="1000"), probes, 1)

    def test_an_unticked_protocol_is_not_read(self):
        probes = modulator.Probes(interval_s=1.0)
        entities = {}
        for output in decoded(probes, 3.2, ticked={"protocol_nexus": False}):
            entities.update(output.entities)
        self.assertTrue(entities)
        self.assertEqual({fields["model"] for fields in entities.values()}, {"Oregon-THGR810"})

    def test_the_tyres_are_read_once_ticked(self):
        cars = modulator.Probes(interval_s=1.0, codings=((modulator.FORD, -40_000.0), (modulator.TOYOTA, 30_000.0)))
        # Unticked by default (ISM's privacy): nothing.
        self.assertEqual(decoded(cars, 2.2), [])
        outputs = decoded(cars, 2.2, ticked={"protocol_ford_tpms": True, "protocol_toyota_tpms": True})
        entities: dict[str, dict] = {}
        for output in outputs:
            entities.update(output.entities)
        ford, toyota = cars.sent
        found = entities[f"Ford {ford.id}"]
        # Sent at 0 and 2 s, each car in turn every second.
        self.assertEqual((found["family"], found["state"], found["frames"]), ("tyres", ford.values["state"], 2))
        self.assertAlmostEqual(found["pressure_kpa"], ford.values["pressure_PSI"] * ism.PSI_KPA, places=2)
        self.assertEqual(found["name_key"], f"Ford {ford.id}")
        self.assertIn(f"Toyota {toyota.id}", entities)
        says = [message["says"] for output in outputs for message in output.messages]
        self.assertTrue(any(line.startswith(f"Ford {ford.id}: {{pressure_kpa}}") for line in says), says)

    def test_jeep_s_frames_are_citroen_s_read_by_each_box_ticked(self):
        car = modulator.Probes(interval_s=1.0, codings=((modulator.JEEP, 20_000.0),))
        sent = car.sent[0]
        models = {}
        for ticked in ({"protocol_jeep_tpms": True}, {"protocol_jeep_tpms": True, "protocol_citroen_tpms": True}):
            entities: dict[str, dict] = {}
            for output in decoded(car, 1.2, ticked=ticked):
                entities.update(output.entities)
            models[len(ticked)] = {fields["model"]: fields["pressure_kpa"] for fields in entities.values()}
        # Jeep's box alone gives Jeep's sensor; with Citroen's, a sensor of each, Jeep's pressure twice Citroen's.
        self.assertEqual(set(models[1]), {"Jeep"})
        self.assertAlmostEqual(models[1]["Jeep"], sent.values["pressure_kPa"], places=6)
        self.assertEqual(set(models[2]), {"Jeep", "Citroen"})
        self.assertAlmostEqual(models[2]["Jeep"], 2 * models[2]["Citroen"], places=2)

    def test_the_meters_are_read_once_ticked_on_the_automatic_channel(self):
        meters = modulator.Probes(interval_s=1.0, codings=((modulator.FSK_T1, -200_000.0), (modulator.FSK_C1, 0.0),
                                                           (modulator.FSK_S1, 200_000.0)))
        ticked = {ism.protocol_key(protocol): True for protocol in ism_meters.PROTOCOLS}
        # Unticked by default (ISM's privacy), and the 250 kHz channel cannot hold them anyway.
        self.assertEqual(decoded(meters, 2.9, width=ism.AUTOMATIC), [])
        outputs = decoded(meters, 2.9, width=ism.AUTOMATIC, ticked=ticked)
        entities: dict[str, dict] = {}
        for output in outputs:
            entities.update(output.entities)
        self.assertEqual(set(entities), {f"Wireless-MBus {sent.id}" for sent in meters.sent})
        says = [message["says"] for output in outputs for message in output.messages]
        for sent in meters.sent:
            with self.subTest(mode=sent.values["mode"]):
                found = entities[f"Wireless-MBus {sent.id}"]
                self.assertEqual(found["family"], "meters")
                self.assertEqual({key: found[key] for key in sent.values}, sent.values)
                self.assertEqual(found["frames"], 1)
                line = f"Wireless-MBus {sent.id}: {sent.values['device']}, {sent.values['mode']}"
                self.assertTrue(any(each.startswith(line) for each in says), says)
        # What an encrypted meter says stays its header: its content is never read.
        encrypted = [sent for sent in meters.sent if sent.values["encrypted"]]
        for sent in encrypted:
            self.assertTrue(any(each.startswith(f"Wireless-MBus {sent.id}") and each.endswith("encrypted")
                                for each in says), says)
        # Its JSON line, the saved journal's and the output's, likewise: the header, no value of its content.
        objects = [json.loads(line) for output in outputs for line in output.frames]
        self.assertEqual(objects, [json.loads(line) for output in outputs for _, line in output.journal])
        for sent in encrypted:
            [found] = [each for each in objects if each["id"] == sent.id]
            self.assertEqual(set(found), {"time", "model", "id", "manufacturer", "version", "device", "mode",
                                          "access_number", "status", "security", "encrypted", "freq", "snr"})

    def test_it_waits_while_no_protocol_is_ticked(self):
        decoder = ism.IsmDecoder(250_000.0, {setting.key: False for setting in ism.PROTOCOL_SETTINGS})
        block = Block(np.zeros(8192, np.complex64), 250_000.0, FREQUENCY_HZ, 0.0)
        with self.assertRaisesRegex(Waiting, "no protocol is ticked"):
            decoder.process(block)

    def test_a_remote_s_presses_and_button(self):
        remotes = modulator.Probes(interval_s=1.0, codings=((modulator.PT2262, -30_000.0),
                                                            (modulator.KEELOQ, 40_000.0)))
        # Each remote presses every two seconds: three presses of the first, two of the second.
        outputs = decoded(remotes, 5.2)
        entities: dict[str, dict] = {}
        for output in outputs:
            entities.update(output.entities)
        pt2262, keeloq = remotes.sent
        fixed = entities[f"PT2262/EV1527 {pt2262.id}"]
        self.assertEqual((fixed["family"], fixed["button"], fixed["tri_state"], fixed["code"], fixed["presses"]),
                         ("remotes", pt2262.values["button"], pt2262.values["tri_state"], "fixed", 3))
        self.assertNotIn("frames", fixed)
        self.assertEqual(fixed["name_key"], f"PT2262/EV1527 {pt2262.id}")
        rolling = entities[f"KeeLoq {keeloq.id}"]
        self.assertEqual((rolling["button"], rolling["code"], rolling["presses"]),
                         (keeloq.values["button"], "rolling, encrypted", 2))
        self.assertEqual(rolling["battery"], "OK" if keeloq.values["battery_ok"] else "Low")
        says = [message["says"] for output in outputs for message in output.messages]
        self.assertIn(f"PT2262/EV1527 {pt2262.id}: button {pt2262.values['button']}", says)
        self.assertIn(f"KeeLoq {keeloq.id}: button {keeloq.values['button']}, rolling code, battery "
                      f"{rolling['battery']}", says)

    def test_a_rolling_code_s_encrypted_part_never_leaves_the_decoder(self):
        hopping = 0xA5C3_3C5A       # a pattern sought in every form that the plugin might give it
        sent, runs = modulator.keeloq(np.random.default_rng(3), hopping_code=hopping)
        made = modulator.Transmission(modulator.KEELOQ, sent, 0, 20.0, 40_000.0, runs=runs)
        outputs = decoded(modulator.Probes(made=[made], interval_s=2.0), 4.2)
        self.assertTrue(outputs)
        reversed_bits = int(f"{hopping:032b}"[::-1], 2)
        forms = [form for value in (hopping, reversed_bits)
                 for form in (f"{value:08x}", f"{value:08X}", str(value), f"{value:032b}",
                              value.to_bytes(4, "big").hex(), value.to_bytes(4, "little").hex())]
        for output in outputs:
            self.assertEqual((output.gone, output.amended), ([], {}))
            # The entities' keys, fields and name keys, the messages, the journal's lines and the JSON output's.
            self.assertTrue(output.journal and output.frames)
            produced = repr((output.entities, list(output.entities), output.messages, output.cleared,
                             output.journal, output.frames, ism.json_lines(output.frames)))
            for form in forms:
                self.assertNotIn(form, produced)
            for value in (hopping, reversed_bits):
                for order in ("big", "little"):
                    self.assertNotIn(value.to_bytes(4, order), produced.encode())
        entity = outputs[0].entities[f"KeeLoq {sent.id}"]
        self.assertEqual(entity["code"], "rolling, encrypted")

    def test_noise_alone_gives_nothing(self):
        self.assertEqual(decoded(modulator.Probes(level_db=-100.0), 3.0), [])

    def test_a_rate_outside_its_channels_is_refused(self):
        for rate_hz in (200_000.0, 1_100_000.0):
            with self.subTest(rate_hz=rate_hz), self.assertRaises(ValueError):
                ism.IsmDecoder(rate_hz, {})


class ResultsTest(unittest.TestCase):
    def test_a_sensor_s_key_names_its_channel_where_it_has_one(self):
        with_channel = Reading("Nexus-TH", "90", 2, {}, b"", 0.0)
        without = Reading("Model", "a1", None, {}, b"", 0.0)
        self.assertEqual(ism.sensor_key(with_channel), "Nexus-TH 90 ch 2")
        self.assertEqual(ism.sensor_key(without), "Model a1")

    def test_a_name_follows_the_model_and_channel_where_it_has_one(self):
        # A probe's battery changed: a new identifier, the same name.
        before = Reading("Nexus-TH", "90", 2, {}, b"", 0.0)
        after = Reading("Nexus-TH", "147", 2, {}, b"", 0.0)
        self.assertEqual((ism.name_key(before), ism.name_key(after)), ("Nexus-TH ch 2", "Nexus-TH ch 2"))
        # Without a channel switch, its model and identifier.
        self.assertEqual(ism.name_key(Reading("Model", "a1", None, {}, b"", 0.0)), "Model a1")
        self.assertEqual(ism.name_key(Reading("Acurite-Tower", "1234", "A", {}, b"", 0.0)), "Acurite-Tower ch A")

    def test_its_values_carry_their_units_and_the_battery_in_words(self):
        values = ism.values_of({"channel": 2, "battery_ok": 0, "temperature_C": -3.5, "humidity": 61, "test": 1})
        self.assertEqual(values, {"temperature_c": -3.5, "humidity_pct": 61, "test": 1, "battery": "Low"})
        self.assertEqual(ism.says(values), "-3.5 °C, 61 %, battery Low, test")
        self.assertEqual(ism.says({}), "a frame")

    def test_a_temperature_in_fahrenheit_comes_in_celsius(self):
        values = ism.values_of({"channel": 1, "battery_ok": 1, "temperature_F": 72.5, "humidity": 40})
        self.assertEqual(values, {"temperature_c": 22.5, "humidity_pct": 40, "battery": "OK"})
        self.assertEqual(ism.values_of({"temperature_F": -40.0}), {"temperature_c": -40.0})

    def test_the_wind_comes_in_km_h_and_the_line_names_it_between_braces(self):
        values = ism.values_of({"wind_max_m_s": 5.75, "wind_avg_m_s": 4.7, "wind_dir_deg": 337.5,
                                "rain_mm": 423.3, "uvi": 7.7, "moisture": 40})
        self.assertEqual(values, {"wind_gust_km_h": 20.7, "wind_speed_km_h": 16.9, "wind_direction_deg": 337.5,
                                  "rain_total_mm": 423.3, "uv_index": 7.7, "moisture_pct": 40})
        self.assertEqual(ism.says(values), "moisture 40 %, wind {wind_speed_km_h} from 337.5°, "
                                           "gusts {wind_gust_km_h}, rain total 423.3 mm, UV 7.7")
        in_km_h = ism.values_of({"wind_avg_km_h": 8.57, "wind_max_km_h": 22.03, "wind_dir_deg": 135})
        self.assertEqual(in_km_h, {"wind_speed_km_h": 8.57, "wind_gust_km_h": 22.03, "wind_direction_deg": 135})

    def test_a_decoder_made_again_counts_on_until_the_plugin_stops(self):
        # A decoder made again for new settings, as the core makes it: the sensor's frames counted on.
        protocol = next(each for each in ism.PROTOCOLS if each.family == "weather")
        frame = Frame(protocol, Reading("Nexus-TH", "90", 2, {}, b"", 0.0), 0.0, 0.0, 12.0)

        def frames(decoder: ism.IsmDecoder, *times_s: float) -> int:
            output = Output()
            for time_s in times_s:
                decoder._read(frame, time_s, FREQUENCY_HZ, output)
            return output.entities["Nexus-TH 90 ch 2"]["frames"]

        first = ism.IsmDecoder(250_000.0, {})
        self.assertEqual(frames(first, 1.0, 2.0), 2)
        carried = ism.IsmDecoder(1_000_000.0, {"width": "1000"})
        carried.carry(first)
        self.assertEqual(frames(carried, 3.0), 3)
        self.assertEqual(frames(ism.IsmDecoder(250_000.0, {}), 4.0), 1)     # a start begins without

    def test_a_remote_counts_its_presses(self):
        self.assertEqual((ism.counted("remotes"), ism.counted("weather")), ("presses", "frames"))
        self.assertEqual(ism.says(ism.values_of({"button": 4, "tri_state": "0F01", "code": "fixed"})), "button 4")

    def test_a_channel_may_be_a_letter(self):
        self.assertEqual(ism.sensor_key(Reading("Acurite-Tower", "1234", "A", {}, b"", 0.0)), "Acurite-Tower 1234 ch A")

    def test_it_decodes_the_ported_weather_sensors(self):
        names = [protocol.name for protocol in ism.PROTOCOLS]
        self.assertEqual(names, ["Oregon Scientific v3 THGR810", "Nexus", "Rubicson", "inFactory",
                                 "LaCrosse TX141TH-Bv2", "Fine Offset WH2", "Ambient Weather F007TH",
                                 "Acurite 592TXR", "Fine Offset WH1080", "Fine Offset WH1080 (FSK)",
                                 "LaCrosse TX29-IT", "LaCrosse TX35DTH-IT", "Bresser 5-in-1", "Bresser 6-in-1",
                                 "Renault TPMS", "Citroen TPMS", "Ford TPMS", "Toyota TPMS", "PMV-107J TPMS",
                                 "Hyundai-VDO TPMS", "Kia TPMS", "Schrader EG53MA4 TPMS", "Schrader SMD3MA4 TPMS",
                                 "Nissan TPMS", "BMW TPMS", "Jeep TPMS", "Honda-TRW TPMS", "Wireless M-Bus T1",
                                 "Wireless M-Bus C1", "Wireless M-Bus S1", "PT2262/EV1527", "KeeLoq"])
        self.assertEqual({protocol.family for protocol in ism.PROTOCOLS}, {"weather", "tyres", "meters", "remotes"})

    def test_a_tyre_s_pressure_comes_in_kpa_and_the_line_names_it_between_braces(self):
        in_psi = ism.values_of({"pressure_PSI": 32.25, "temperature_C": 21, "state": "moving"})
        self.assertEqual(in_psi, {"pressure_kpa": 222.36, "temperature_c": 21, "state": "moving"})
        self.assertEqual(ism.says(in_psi), "{pressure_kpa}, 21 °C, moving")
        self.assertEqual(ism.values_of({"pressure_kPa": 231.75, "battery_ok": 0}),
                         {"pressure_kpa": 231.75, "battery": "Low"})
        # Schrader's EG53MA4 sends Fahrenheit.
        self.assertEqual(ism.values_of({"pressure_kPa": 250.0, "temperature_F": 68, "state": "flags 00000000"}),
                         {"pressure_kpa": 250.0, "temperature_c": 20.0, "state": "flags 00000000"})


    def test_a_meter_s_line_names_its_device_its_mode_and_whether_it_is_encrypted(self):
        fields = {"manufacturer": "QQQ", "version": 3, "device": "Water meter", "mode": "C1", "access_number": 7,
                  "status": "00", "security": "mode 5, symmetric", "encrypted": True}
        self.assertEqual(ism.values_of(fields), fields)
        self.assertEqual(ism.says(ism.values_of(fields)), "Water meter, C1, encrypted")
        adapter = fields | {"device": "Radio converter (meter side)", "meter": "QQX 12345678", "security": "none",
                            "encrypted": False}
        self.assertEqual(ism.says(adapter), "Radio converter (meter side), C1, for QQX 12345678, in the clear")
        # A meter in the clear says its total, the first that it sends (pull request 7b).
        self.assertEqual(ism.says(adapter | {"device": "Heat meter", "energy_kwh": 1234, "power_w": 900}),
                         "Heat meter, C1, for QQX 12345678, in the clear, 1234 kWh")
        self.assertEqual(ism.says(adapter | {"device": "Water meter", "volume_m3": 12.345, "energy_kwh": 1}),
                         "Water meter, C1, for QQX 12345678, in the clear, 12.345 m³")


class PluginTest(unittest.TestCase):
    def test_its_channel_follows_its_settings(self):
        self.assertIsNone(ism._channel({"frequency_hz": 0, "width": "250"}))
        self.assertEqual(ism._channel({"frequency_hz": 433_920_000, "width": "250"}),
                         ChannelInput(433_920_000.0, 220_000.0, 250_000.0))
        self.assertEqual(ism._channel({"frequency_hz": 868_300_000, "width": "1000"}),
                         ChannelInput(868_300_000.0, 880_000.0, 1_000_000.0))

    def test_automatic_takes_the_wider_channel_while_a_meter_is_ticked(self):
        narrow = ChannelInput(868_950_000.0, 220_000.0, 250_000.0)
        wide = ChannelInput(868_950_000.0, 880_000.0, 1_000_000.0)
        meter = {ism.protocol_key(ism_meters.WMBUS_C1): True}
        # Automatic is the default, and an older Radiolack's unknown value counts as it.
        for width in ({}, {"width": ism.AUTOMATIC}, {"width": "500"}):
            with self.subTest(width=width):
                self.assertEqual(ism._channel({"frequency_hz": 868_950_000, **width}), narrow)
                self.assertEqual(ism._channel({"frequency_hz": 868_950_000, **width, **meter}), wide)
        # A width saved before Automatic came reads back unchanged, and stays, whatever is ticked.
        self.assertEqual([ism.WIDTH.checked(width) for width in ("250", "1000")], ["250", "1000"])
        self.assertEqual(ism._channel({"frequency_hz": 868_950_000, "width": "250", **meter}), narrow)
        self.assertEqual(ism._channel({"frequency_hz": 868_950_000, "width": "1000"}), wide)

    def test_its_reservation_centres_the_receiver_above_its_channel(self):
        # 200 kHz above the channel, its DC line off the sensors' nominal frequency, at the lowest rate of 1 MS/s or
        # above that the receiver takes, an RTL-SDR's 1.024 MS/s first for the sensors' 250 kHz; the meters' 1 MHz
        # from 2 MS/s, its 880 kHz kept off the span's edges, where the receiver's own filter attenuates and
        # aliases; the analogue bandwidth reaching the channel's far edge on either side.
        self.assertEqual(ism.RESERVED_OFFSET_HZ, 200_000.0)
        self.assertEqual(ism._reservation({"frequency_hz": 433_920_000, "width": "250"}),
                         Reservation(434_120_000.0, ism.RESERVED_RATES_HZ, 620_000.0))
        wide = ism._reservation({"frequency_hz": 868_950_000, "width": "1000"})
        self.assertEqual(wide, Reservation(869_150_000.0, (2_000_000.0, 2_048_000.0, 2_400_000.0, 2_500_000.0,
                                                           3_000_000.0, 6_000_000.0), 1_280_000.0))
        # Automatic is 1 MHz while a meter is ticked.
        meter = {ism.protocol_key(ism_meters.WMBUS_C1): True}
        self.assertEqual(ism._reservation({"frequency_hz": 868_950_000, **meter}), wide)
        self.assertEqual(ism.RESERVED_RATES_HZ, tuple(sorted(ism.RESERVED_RATES_HZ)))
        self.assertGreaterEqual(ism.RESERVED_RATES_HZ[0], 1e6)
        self.assertLessEqual(ism.RESERVED_RATES_HZ[-1], 8e6)        # a SoapySDR source's highest
        for width in ("250", "1000"):
            reservation = ism._reservation({"frequency_hz": 433_920_000, "width": width})
            channel = ism._channel({"frequency_hz": 433_920_000, "width": width})
            far_hz = reservation.centre_hz - channel.frequency_hz + channel.width_hz / 2
            self.assertEqual(reservation.min_bandwidth_hz, 2 * far_hz)
            for rate_hz in reservation.rates_hz:
                self.assertLessEqual(far_hz / (rate_hz / 2), ism.RESERVED_SHARE)
                self.assertIsNone(channel_waits(channel, reservation.centre_hz, rate_hz))
            # The rates left out are those that would bring the channel's far edge nearer the span's.
            for rate_hz in set(ism.RESERVED_RATES_HZ) - set(reservation.rates_hz):
                self.assertGreater(far_hz / (rate_hz / 2), ism.RESERVED_SHARE)
        # The sensors' channel keeps its DC and IQ image in its filter's stopband, from 125 kHz off its centre.
        channel = ism._channel({"frequency_hz": 433_920_000, "width": "250"})
        self.assertGreaterEqual(ism.RESERVED_OFFSET_HZ, channel.rate_hz / 2)
        self.assertGreaterEqual(2 * ism.RESERVED_OFFSET_HZ - channel.width_hz / 2, channel.rate_hz / 2)
        with self.assertRaisesRegex(ValueError, "^ISM sensors cannot reserve the receiver: its Frequency is not set$"):
            ism._reservation({"frequency_hz": 0, "width": "250"})

    def test_a_reserved_receiver_s_dc_line_spares_a_weak_sensor_at_the_nominal_frequency(self):
        # A weak probe on the channel's Frequency, 12 dB over the noise, beside a DC line 30 dB over it at the
        # reserved receiver's centre, as some receivers show: centred on the channel, the line lost every frame
        # (plugins.md, Where ISM stands); 200 kHz away, each frame comes, in either width.
        for width, seconds, frames in (("250", 6.2, 3), ("1000", 4.2, 2)):
            with self.subTest(width=width):
                reservation = ism._reservation({"frequency_hz": FREQUENCY_HZ, "width": width})
                probe = modulator.Probes(interval_s=2.0, level_db=12.0, codings=((modulator.OOK_PPM, 0.0),))
                outputs = decoded(probe, seconds, width=width, centre_hz=reservation.centre_hz,
                                  rate_hz=reservation.rates_hz[0], dc_db=30.0)
                messages = [message for output in outputs for message in output.messages]
                self.assertEqual([message["identifier"] for message in messages], [probe.sent[0].id] * frames)
                self.assertAlmostEqual(outputs[-1].entities[messages[0]["model"] + f" {probe.sent[0].id} ch "
                                                            f"{probe.sent[0].values['channel']}"]["frequency_hz"],
                                       FREQUENCY_HZ, delta=5_000.0)

    def test_its_declaration(self):
        described = ism.PLUGIN.describe()
        self.assertEqual((described["id"], described["family"], described["input"]), ("ism", "open", "channel"))
        # Its channel, or the receiver reserved, from Start… or --decode ism.
        self.assertTrue(described["reserves"])
        self.assertEqual(described["entity_names"], ["sensor", "sensors"])
        self.assertEqual([setting["key"] for setting in described["settings"][:2]], ["frequency_hz", "width"])
        self.assertTrue(described["settings"][0]["planned"])
        self.assertEqual(described["settings"][1]["default"], "automatic")
        self.assertEqual([option["value"] for option in described["settings"][1]["options"]],
                         ["automatic", "250", "1000"])
        # A box per protocol, by family under its heading, each ticked but the tyres' and the meters'.
        boxes = described["settings"][2:-1]
        self.assertEqual([box["name"] for box in boxes], [protocol.name for protocol in ism.PROTOCOLS])
        self.assertEqual(boxes[0]["key"], "protocol_oregon_scientific_v3_thgr810")
        self.assertEqual([box["key"] for box in boxes[-5:]],
                         ["protocol_wireless_m_bus_t1", "protocol_wireless_m_bus_c1", "protocol_wireless_m_bus_s1",
                          "protocol_pt2262_ev1527", "protocol_keeloq"])
        self.assertEqual({(box["type"], box["default"], box["group"]) for box in boxes},
                         {("bool", True, "Weather protocols"), ("bool", False, "Tyres protocols"),
                          ("bool", False, "Meters protocols"), ("bool", True, "Remotes protocols")})
        # The tyres' and the meters' line beside their boxes (ISM's privacy).
        line = "They identify vehicles and homes: personal data in many countries."
        self.assertEqual(described["notes"], [{"group": "Tyres protocols", "text": line},
                                              {"group": "Meters protocols", "text": line}])
        # Its table's sections, in their order.
        self.assertEqual([group["name"] for group in described["groups"]],
                         ["Weather", "Tyres", "Meters", "Remotes", "Described"])
        # Last, the protocols that the user describes, a JSON text that an interface shows as a form (9a).
        self.assertEqual({key: described["settings"][-1][key] for key in ("key", "name", "type", "default", "group")},
                         {"key": "described", "name": "Described protocols", "type": "text", "default": "[]",
                          "group": "Described protocols"})
        # Received only: no ISM transmission is built or shown (AGENTS.md, Safety rules).
        self.assertEqual(described["transmit"], [])
        # Its saved journal in JSON lines, and the same lines on a local output, port 8434 (pull request 8).
        self.assertEqual(described["journal"], "JSON")
        self.assertEqual(described["outputs"], [{"name": "json", "label": "JSON", "port": 8434, "kind": "tcp"}])


if __name__ == "__main__":
    unittest.main()
