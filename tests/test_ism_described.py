"""The ISM sensors' described decoder (radiolack.plugins.ism_described):
the descriptions' checks, and fictitious sensors' frames, written here
from the descriptions, read back through ``pulses``' chain."""

from __future__ import annotations

import ast
import asyncio
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from radiolack.engine import Engine
from radiolack.store import SETTINGS_FILE, Store
from tests.test_engine import FakeSources

from radiolack.plugins import ism, ism_described, pulses
from radiolack.plugins.core import Block
from radiolack.plugins.ism_described import checked, protocols
from tests import ism_modulator as modulator
from tests.test_pulses import SENSORS_HZ, decoded, scene_of

PWM = {"name": "Garden probe", "on": True, "modulation": "ook", "slicer": "pwm", "short_us": 500, "long_us": 1500,
       "gap_us": 6000, "bits": 40, "check": "crc8", "poly": 0x31, "init": 0,
       "fields": [{"name": "sensor", "first": 0, "bits": 8, "role": "id"},
                  {"name": "chan", "first": 8, "bits": 2, "role": "channel"},
                  {"name": "temperature", "first": 10, "bits": 12, "signed": True, "scale": 0.1, "unit": "c"},
                  {"name": "humidity", "first": 22, "bits": 8, "unit": "pct"},
                  {"name": "battery_low", "first": 30, "bits": 1}]}
PPM = {"name": "Pool", "on": True, "modulation": "ook", "slicer": "ppm", "pulse_us": 500, "short_us": 1000,
       "long_us": 2000, "gap_us": 4000, "bits": 24, "check": "none",
       "fields": [{"name": "sensor", "first": 0, "bits": 12, "role": "id"},
                  {"name": "water", "first": 12, "bits": 12, "scale": 0.1, "offset": -20, "unit": "c"}]}
MANCHESTER = {"name": "Tank", "on": True, "modulation": "ook", "slicer": "manchester", "bit_us": 1000,
              "preamble": "1111", "bits": 16, "check": "xor8",
              "fields": [{"name": "level", "first": 0, "bits": 8, "unit": "pct"}]}
TRACKER = modulator.TRACKER


def bits_of(value, count):
    return [int(bit) for bit in format(value & ((1 << count) - 1), f"0{count}b")]


def pwm_runs(bits, repeats=3):
    runs = []
    for _ in range(repeats):
        runs.append((0, 8e-3))
        for bit in bits:
            runs += [(1, 1.5e-3), (0, 0.5e-3)] if bit else [(1, 0.5e-3), (0, 1.5e-3)]
    return tuple(runs)


def ppm_runs(bits, repeats=3):
    runs = []
    for _ in range(repeats):
        for bit in bits:
            runs += [(1, 0.5e-3), (0, 2e-3 if bit else 1e-3)]
        runs += [(1, 0.5e-3), (0, 8e-3)]
    return tuple(runs)


def manchester_runs(bits):
    runs = [(0, 2e-3)]
    for bit in bits:
        runs += [(1, 0.5e-3), (0, 0.5e-3)] if bit else [(0, 0.5e-3), (1, 0.5e-3)]
    runs.append((0, 2e-3))
    return tuple(runs)


def keyed(runs, offset_hz=30_000.0):
    sent = modulator.Sent("described", b"")
    return modulator.Transmission("described", sent, round(0.05 * SENSORS_HZ), 15.0, offset_hz, runs=runs)


def frames_of(descriptions, transmissions):
    found, _ = decoded(scene_of(transmissions, SENSORS_HZ), protocols=protocols(checked(json.dumps(descriptions))))
    return found


class ChecksTest(unittest.TestCase):
    def test_keeps_a_description_written_alike(self):
        text = checked(json.dumps([PWM, PPM]))
        kept = json.loads(text)
        self.assertEqual([each["name"] for each in kept], ["Garden probe", "Pool"])
        # The defaults filled in, the slicer's timings alone.
        self.assertEqual(kept[0]["fields"][0], {"name": "sensor", "first": 0, "bits": 8, "signed": False, "scale": 1,
                                                "offset": 0, "unit": "", "role": "id"})
        self.assertNotIn("bit_us", kept[0])
        self.assertEqual(kept[1]["preamble"], "")
        self.assertEqual(checked(text), text)
        self.assertEqual(checked("[]"), "[]")

    def test_refuses_what_is_not_right(self):
        def wrong(**changes):
            return json.dumps([{**PWM, **changes}])

        def field(**changes):
            return wrong(fields=[{**PWM["fields"][3], **changes}])

        cases = {
            "not JSON": "[",
            "a list": json.dumps(PWM),
            "20 described protocols at most": json.dumps([{**PWM, "name": f"P{index}"} for index in range(21)]),
            "share a name": json.dumps([PWM, {**PPM, "name": "garden PROBE"}]),
            "unknown key": wrong(code="import os"),
            "name is 32": wrong(name="../probe"),
            "ook or fsk": wrong(modulation="am"),
            "slicer is one of": wrong(slicer="pwm2"),
            "short_us is a number": wrong(short_us=5),
            "long_us is a number": wrong(long_us=float("inf")),
            "differ": wrong(long_us=500),
            "longer than its long time": wrong(gap_us=1500),
            "preamble": wrong(preamble="10a"),
            "bits is a whole number": wrong(bits=2000),
            "check is one of": wrong(check="md5"),
            "whole number of bytes": wrong(bits=39),
            "poly is a whole number": wrong(poly=0x131),
            "from 1 to 32 fields": wrong(fields=[]),
            "a field's name": field(name="Humidity"),
            "role is one of": field(role="key"),
            "unit is none": field(unit="furlong"),
            "beyond the frame's 40": field(first=35),
            "first is a whole number": field(first=40),
            "only a value has a unit": wrong(fields=[{**PWM["fields"][0], "unit": "c"}]),
            "is the plugin's own": field(name="model", unit=""),
            "scale is not 0": field(scale=0),
            "two fields share a name": wrong(fields=[PWM["fields"][3], PWM["fields"][3]]),
            "one field at most": wrong(fields=[PWM["fields"][0], {**PWM["fields"][1], "role": "id"}]),
            "go together": wrong(fields=[{**PWM["fields"][3], "role": "latitude", "unit": ""}]),
            "on is true or false": wrong(on="yes"),
            # Past the parser's depth: not JSON where the parser recurses (3.11), else no description (3.15).
            "are not JSON|is an object": "[" * 50_000 + "]" * 50_000,
            "a described protocol is an object": "[1]",
            "long_us is a number from 20 to 100000": wrong(long_us=100_001),
            "bit_us is a number": json.dumps([{**MANCHESTER, "bit_us": 0.5}]),
            "pulse_us is a number": json.dumps([{**PPM, "pulse_us": None}]),
            "preamble is 64 bits": wrong(preamble="1" * 65),
            "bits is a whole number from 8": wrong(bits=7),
            "init is a whole number": wrong(init=256),
            "to 32 fields": wrong(fields=[{**PWM["fields"][3], "name": f"f{index}"} for index in range(33)]),
            "field.*bits is a whole number from 1 to 64": field(bits=65),
            "offset is a number": field(offset=1e10),
            "a field is an object": wrong(fields=["humidity"]),
            "unknown key of a field": field(formula="x * 2"),
        }
        for why, text in cases.items():
            with self.subTest(why=why), self.assertRaisesRegex(ValueError, why):
                checked(text)

    def test_refuses_a_key_that_the_core_or_the_interface_reads_otherwise(self):
        # A field named geometry would stop the whole plugin at its first frame (core.check_geometry); shape,
        # colour, outlined and broadcast_name would never show in the table nor the card, and name is the one that
        # the user gives (web/plugins.js).
        def named(name: str, unit: str = "") -> str:
            return json.dumps([{**PWM, "fields": [{**PWM["fields"][3], "name": name, "unit": unit}]}])

        for name in ("geometry", "shape", "colour", "outlined", "broadcast_name", "name", "name_key"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, f"field {name}: {name} is the plugin's"):
                checked(named(name))
        # With a unit, the key differs and is the user's.
        self.assertEqual(json.loads(checked(named("shape", "m")))[0]["fields"][0]["name"], "shape")

    def test_refuses_a_frame_of_its_check_alone(self):
        # Such a frame passes one value of its check, or only the constant one, which is no frame: it would read
        # nothing, saying nothing. A byte of data before the check is enough.
        field = {"name": "level", "first": 0, "bits": 8}
        for check, bits, extra in (("sum8", 8, {}), ("xor8", 8, {}), ("crc8", 8, {"poly": 0x31}),
                                   ("crc16", 16, {"poly": 0x1021, "init": 0x1D0F})):
            alone = {**MANCHESTER, "check": check, "bits": bits, **extra, "fields": [field]}
            with self.subTest(check=check), self.assertRaisesRegex(ValueError, "holds a byte at least before it"):
                checked(json.dumps([alone]))
            kept = json.loads(checked(json.dumps([{**alone, "bits": bits + 8}])))
            self.assertEqual(kept[0]["bits"], bits + 8)

    def test_the_plugin_s_setting_checks_and_restores_it(self):
        settings = ism.PLUGIN.changed(ism.PLUGIN.defaults(), {"described": json.dumps([PWM])})
        self.assertEqual(json.loads(settings["described"])[0]["name"], "Garden probe")
        with self.assertRaises(ValueError):
            ism.PLUGIN.changed(ism.PLUGIN.defaults(), {"described": "[1]"})
        with self.assertRaisesRegex(ValueError, "61440 bytes at most once sent"):
            ism.PLUGIN.changed(ism.PLUGIN.defaults(), {"described": "[" + " " * 61440 + "]"})
        # Its quotes count as sent, escaped: a text of fewer characters may take too many bytes.
        with self.assertRaisesRegex(ValueError, "61440 bytes at most once sent"):
            ism.PLUGIN.changed(ism.PLUGIN.defaults(), {"described": "[" + '"",' * 12500 + '""]'})
        with self.assertRaisesRegex(ValueError, "must be a text"):
            ism.PLUGIN.changed(ism.PLUGIN.defaults(), {"described": [PWM]})
        # A saved text that is no longer right is left at its default.
        restored = ism.PLUGIN.restored({"described": "[{}]", "width": "250"})
        self.assertEqual((restored["described"], restored["width"]), ("[]", "250"))


class ReadingTest(unittest.TestCase):
    def test_reads_a_pwm_sensor_with_its_crc(self):
        bits = bits_of(0x5A, 8) + bits_of(2, 2) + bits_of(-57, 12) + bits_of(64, 8) + [1, 0]
        data = modulator.pack(bits)
        bits += bits_of(modulator.crc8_bits(data, 0x31, 0), 8)
        found = frames_of([PWM], [keyed(pwm_runs(bits))])
        self.assertEqual(len(found), 1)
        reading = found[0].reading
        self.assertEqual(found[0].protocol.family, ism_described.DESCRIBED)
        self.assertEqual((reading.model, reading.id, reading.channel, reading.checked),
                         ("Garden probe", "90", 2, "CRC"))
        self.assertEqual(reading.fields, {"temperature_c": -5.7, "humidity_pct": 64, "battery_low": 1, "channel": 2})
        # Its box unticked, it is not read; a wrong CRC is no frame.
        self.assertEqual(frames_of([{**PWM, "on": False}], [keyed(pwm_runs(bits))]), [])
        bits[-1] ^= 1
        self.assertEqual(frames_of([PWM], [keyed(pwm_runs(bits))]), [])

    def test_reads_a_ppm_sensor_without_a_check_only_when_repeated(self):
        bits = bits_of(0xABC, 12) + bits_of(415, 12)
        found = frames_of([PPM], [keyed(ppm_runs(bits))])
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0].reading.id, found[0].reading.checked), (str(0xABC), "Repeat"))
        self.assertEqual(found[0].reading.fields, {"water_c": 21.5})
        self.assertEqual(frames_of([PPM], [keyed(ppm_runs(bits, repeats=1))]), [])

    def test_reads_a_manchester_sensor_after_its_preamble(self):
        level = 77
        bits = [1, 1, 1, 1] + bits_of(level, 8) + bits_of(level, 8)     # the XOR of one byte is itself
        found = frames_of([MANCHESTER], [keyed(manchester_runs([0, 0] + bits))])
        self.assertEqual([frame.reading.fields for frame in found], [{"level_pct": 77}])
        self.assertEqual(found[0].reading.id, "")

    def test_reads_an_fsk_sensor_s_position(self):
        sent = tracker()
        found = frames_of([TRACKER], [sent])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].protocol.modulation, pulses.FSK)
        self.assertEqual(found[0].reading.fields, {"latitude": 43.696123, "longitude": -7.265432})
        # A position beyond the Earth's is left out.
        far = {**TRACKER, "fields": [TRACKER["fields"][0], {**TRACKER["fields"][1], "scale": 1e-5},
                                     TRACKER["fields"][2]]}
        self.assertEqual(frames_of([far], [sent])[0].reading.fields, {})

    def test_says_the_values_in_their_units(self):
        self.assertEqual(ism_described.says({"temperature_c": -5.7, "humidity_pct": 64, "wind_km_h": 12,
                                             "battery_low": 1, "channel": 2, "latitude": 43.7}),
                         "temperature -5.7 °C, humidity 64 %, wind {wind_km_h}, battery low 1")


class PluginTest(unittest.TestCase):
    def test_a_described_sensor_is_an_entity_of_its_family_with_its_position(self):
        scene = scene_of([tracker()], SENSORS_HZ)
        settings = ism.PLUGIN.changed(ism.PLUGIN.defaults(), {"described": json.dumps([TRACKER]), "width": "250"})
        decoder = ism.IsmDecoder(SENSORS_HZ, settings)
        entities, messages, lines = {}, [], []
        for start in range(0, scene.end, round(SENSORS_HZ / 30)):
            samples = scene.block(start, min(round(SENSORS_HZ / 30), scene.end - start))
            output = decoder.process(_block(samples, start / SENSORS_HZ))
            if output is None:
                continue
            entities.update(output.entities)
            messages += output.messages
            lines += [line for _, line in output.journal]
        self.assertEqual(list(entities), ["Tracker 7"])
        entity = entities["Tracker 7"]
        self.assertEqual((entity["family"], entity["latitude"], entity["longitude"], entity["name_key"]),
                         ("described", 43.696123, -7.265432, "Tracker 7"))
        # A dot on the map, which shows once a sensor gives its position.
        self.assertEqual(entity["shape"], "point")
        self.assertNotIn("shape", messages[0])
        self.assertEqual(messages[0]["says"], "Tracker 7: a frame")
        record = json.loads(lines[0])
        self.assertEqual([key for key in record if key not in ("time", "freq", "snr")],
                         ["model", "id", "latitude", "longitude"])
        self.assertEqual((record["model"], record["id"]), ("Tracker", "7"))

    def test_a_sensor_without_an_id_is_keyed_by_its_model(self):
        reading = pulses.Reading("Tank", "", None, {"level_pct": 77}, b"", 0.0)
        self.assertEqual((ism.sensor_key(reading), ism.name_key(reading)), ("Tank", "Tank"))
        frame = pulses.Frame(protocols(checked(json.dumps([MANCHESTER])))[0], reading, 0.0, 0.0, 12.0)
        self.assertNotIn("id", json.loads(ism.json_line(frame, 1_700_000_000.0, 433_920_000.0)))


class EngineTest(unittest.IsolatedAsyncioTestCase):
    """The descriptions through the engine: from a remote client too, never
    in the log, saved and read back, an older configuration unchanged."""

    async def asyncSetUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name) / "radiolack"

    def engine(self) -> Engine:
        engine = Engine(sources=FakeSources(), store=Store(self.directory), plugins=("radiolack.plugins.ism",))

        async def closed() -> None:
            engine.close()
            await asyncio.wait_for(engine.wait_closed(), timeout=5)
        self.addAsyncCleanup(closed)
        return engine

    def settings(self, engine: Engine) -> dict:
        return next(entry for entry in engine.radios[0].plugins_state()["plugins"]
                    if entry["id"] == "ism")["settings"]

    async def test_a_remote_client_describes_through_the_same_checks_never_logged(self):
        engine = self.engine()
        phone = engine.subscribe(device="phone")
        radio = engine.radios[0]
        secret = {**PWM, "name": "Secret probe"}
        with self.assertNoLogs("radiolack", "DEBUG"):
            radio.configure_plugin({"id": "ism", "settings": {"described": json.dumps([secret])}}, phone)
            self.assertEqual(json.loads(self.settings(engine)["described"])[0]["name"], "Secret probe")
            # Refused whole, saying why, the plugin's settings unchanged.
            with self.assertRaisesRegex(ValueError, "Secret probe: its short and long times differ"):
                radio.configure_plugin({"id": "ism", "settings": {"described": json.dumps([{**secret, "long_us": 500}]),
                                                                  "width": "1000"}}, phone)
        self.assertEqual(json.loads(self.settings(engine)["described"])[0]["long_us"], 1500)
        self.assertEqual(self.settings(engine)["width"], "automatic")

    async def test_saved_and_read_back_an_older_configuration_unchanged(self):
        self.directory.mkdir()
        older = {"width": "250", "protocol_keeloq": False}
        (self.directory / SETTINGS_FILE).write_text(json.dumps({"version": 1, "plugins": {"ism": older}}),
                                                    encoding="utf-8")
        engine = self.engine()
        settings = self.settings(engine)
        self.assertEqual({key: settings[key] for key in older}, older)
        self.assertEqual(settings["described"], "[]")
        self.assertEqual({key: value for key, value in settings.items() if key not in older and key != "described"},
                         {key: value for key, value in ism.PLUGIN.defaults().items()
                          if key not in older and key != "described"} | {"frequency_hz": settings["frequency_hz"]})
        engine.radios[0].configure_plugin({"id": "ism", "settings": {"described": json.dumps([PPM])}})
        engine.close()
        await asyncio.wait_for(engine.wait_closed(), timeout=5)
        again = self.engine()
        self.assertEqual(json.loads(self.settings(again)["described"])[0]["name"], "Pool")

    async def test_a_saved_text_that_is_not_right_is_left_at_its_default_its_text_not_logged(self):
        self.directory.mkdir()
        wrong = json.dumps([{**PWM, "name": "Secret probe", "check": "md5"}])
        (self.directory / SETTINGS_FILE).write_text(json.dumps({"version": 1, "plugins": {"ism": {
            "described": wrong, "width": "250"}}}), encoding="utf-8")
        with self.assertLogs("radiolack", "WARNING") as logs:
            engine = self.engine()
        self.assertNotIn("Secret", "\n".join(logs.output))
        self.assertEqual((self.settings(engine)["described"], self.settings(engine)["width"]), ("[]", "250"))


class DataOnlyTest(unittest.TestCase):
    def test_a_description_is_read_as_data_never_run(self):
        """No eval, exec, compile or import, and every regular expression
        the module's own."""
        tree = ast.parse(Path(ism_described.__file__).read_text(encoding="utf-8"))
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        self.assertFalse(names & {"eval", "exec", "compile", "__import__", "getattr", "setattr", "globals"})
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in (
                    "compile", "match", "fullmatch", "search", "sub") and isinstance(node.func.value, ast.Name) \
                    and node.func.value.id == "re":
                self.assertIsInstance(node.args[0], ast.Constant)


def tracker():
    """The tracker's frame in FSK, a negative longitude's run of ones beyond eight bits."""
    return modulator.tracker(round(0.05 * SENSORS_HZ))


def _block(samples, time_s):
    return Block(np.asarray(samples, np.complex64), SENSORS_HZ, 433_920_000.0, 1_700_000_000.0 + time_s)


if __name__ == "__main__":
    unittest.main()
