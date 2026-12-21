"""Tests for WSPR's beacon, greyed (radiolack/plugins/wsprsend.py;
docs/design/plugins.md, FT8 and WSPR's transmission, greyed): the
encoder's bits and symbols against the tests' modulator's
(tests/ft8_modulator.py), read back by plugins/wspr.py, its audio by the
plugin's own decoder; the slots drawn on the tests' clock and a seeded
random generator; the function's defaults ship empty, and its request is
refused by ``transmit.request``. Fictitious call signs under the Q
prefix, a digit after it, and locators at sea. Nothing here reaches a
device nor ``transmit.Key``."""

import ast
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from radiolack import bandplan, demod, transmit, voice
from radiolack.plugins import ft8plugin, wspr, wsprsend
from tests import ft8_modulator as modulator

STATION = transmit.Station("Q9ST", ("20 m", "30 m"), 0.0, locator="AN15")
PLAN = bandplan.load_plan("europe")
DIAL_HZ = 14_095_600
T0 = 1_797_163_200.0            # an even minute of UTC, the first of a table's two hours


def decode(sound: np.ndarray, snr_db: float, seed: int = 0) -> list[wspr.Decode]:
    """``sound`` at ``snr_db`` in 2,500 Hz in two minutes' audio, as the
    plugin's decoder takes it."""
    rng = np.random.default_rng(seed)
    audio = rng.normal(0.0, 1.0, round((2 * wspr.SEARCH_S + wspr.SYMBOLS * wspr.SYMBOL_S + 1.0) * wspr.RATE_HZ))
    start = round(wspr.SEARCH_S * wspr.RATE_HZ)
    audio[start:start + len(sound)] += modulator.amplitude(snr_db) * sound[:len(audio) - start]
    return wspr.Decoder().decode(audio.astype(np.float32))


def drawn(share_pct: int, seed: int, tables: int = 1) -> list[int]:
    """The slots that a beacon draws over ``tables`` two hours."""
    beacon = wsprsend.Beacon(np.random.default_rng(seed), wsprsend.Settings(share_pct=share_pct))
    return [slot for slot in range(wsprsend.TABLE_SLOTS * tables) if beacon.due(T0 + slot * wsprsend.SLOT_S)]


class EncoderTest(unittest.TestCase):
    def test_its_bits_and_symbols_are_the_modulator_s_and_read_back(self):
        for call, locator, dbm in (("Q9ST", "AN15", 0), ("QA1BC", "LD60", 37), ("Q4WS", "GM25", 23),
                                   ("Q1A", "BE14", 60)):
            with self.subTest(call=call):
                bits = wsprsend.pack(call, locator, dbm)
                self.assertEqual(bits, modulator.wspr_standard(call, locator, dbm))
                self.assertEqual(list(wsprsend.symbols(bits)), modulator.wspr_symbols(bits))
                self.assertEqual(wspr.unpack(bits, wspr.Hashes()).text, f"{call} {locator} {dbm}")

    def test_what_it_does_not_send(self):
        for call in ("Q9ST/P", "F/Q9ST", "<Q9ST>", "19ST", "Q9", "Q9STUV", "q9st", ""):
            with self.subTest(call=call), self.assertRaises(ValueError):
                wsprsend.pack(call, "AN15", 0)
        for locator in ("AN1", "an15", "AN15XX", "SS15"):
            with self.subTest(locator=locator), self.assertRaises(ValueError):
                wsprsend.pack("Q9ST", locator, 0)
        for dbm in (-3, 1, 61, 63):
            with self.subTest(dbm=dbm), self.assertRaises(ValueError):
                wsprsend.pack("Q9ST", "AN15", dbm)

    def test_its_audio_read_back_by_the_plugin_s_decoder(self):
        for audio_hz, snr_db in ((wsprsend.AUDIO_LOW_HZ, -20.0), (1_523.4, -26.0)):
            with self.subTest(audio_hz=audio_hz):
                sound = wsprsend.audio(wsprsend.symbols(wsprsend.pack("Q9ST", "AN15", 23)), audio_hz)
                self.assertEqual(len(sound), wspr.SYMBOLS * wspr.SYMBOL_SAMPLES)
                self.assertLessEqual(np.max(np.abs(np.diff(sound))),
                                     2 * np.pi * (audio_hz + 1.5 * wspr.TONE_HZ) / wspr.RATE_HZ)
                (found,) = decode(sound, snr_db)
                self.assertEqual(found.message.text, "Q9ST AN15 23")
                self.assertAlmostEqual(found.frequency_hz, audio_hz, delta=1.0)

    def test_its_settings_checks(self):
        for kwargs in ({"dbm": 5}, {"share_pct": 26}, {"share_pct": -1}, {"audio_hz": 1_400.0},
                       {"audio_hz": 1_600.0}, {"audio_hz": float("nan")}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                wsprsend.Settings(**kwargs)


class BeaconTest(unittest.TestCase):
    """The slots drawn on the tests' clock and a seeded generator."""

    def test_a_share_of_the_slots_never_the_first_never_two_in_a_row(self):
        for share in (5, 10, 20, 25):
            with self.subTest(share=share):
                slots = drawn(share, seed=share, tables=24)
                self.assertAlmostEqual(len(slots) / (24 * wsprsend.TABLE_SLOTS), share / 100, delta=0.03)
                self.assertFalse(any(slot % wsprsend.TABLE_SLOTS == 0 for slot in slots))
                self.assertGreaterEqual(min(np.diff(slots)), 3)

    def test_the_gaps_as_k1jt_s_rule_draws_them(self):
        # 20%: an average of 4 slots heard between two, 1 + int(4 + 3x - 1) later, x from 0 to 0.99: 4 to 6.
        slots = drawn(20, seed=7)
        self.assertTrue(set(np.diff([0, *slots])) <= {4, 5, 6})
        self.assertEqual(drawn(20, seed=7), slots)          # the same generator, the same slots
        self.assertEqual(drawn(0, seed=7), [])

    def test_a_new_table_each_two_hours_and_each_share(self):
        rng = mock.Mock(wraps=np.random.default_rng(3))
        beacon = wsprsend.Beacon(rng)
        for slot in range(wsprsend.TABLE_SLOTS):
            beacon.due(T0 + slot * wsprsend.SLOT_S)
        first = rng.integers.call_count
        beacon.due(T0 + 7_200.0)
        self.assertGreater(rng.integers.call_count, first)
        second = rng.integers.call_count
        beacon.settings = wsprsend.Settings(share_pct=10)
        beacon.due(T0 + 7_200.0)
        self.assertGreater(rng.integers.call_count, second)


class FunctionTest(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch.dict(transmit._refused, clear=True), mock.patch.dict(transmit._reports, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.beacon = wsprsend.Beacon(np.random.default_rng(1))
        # The first slot that self.beacon draws: its generator's first table.
        self.t0 = T0 + wsprsend.SLOT_S * int(np.flatnonzero(wsprsend.table(20, np.random.default_rng(1)))[0])

    def test_nothing_personal_ships(self):
        self.assertEqual(wsprsend.SETTINGS, wsprsend.Settings(on=False, dbm=0, share_pct=20, audio_hz=1_500.0,
                                                              hopping=False))
        _, declared = ft8plugin.PLUGIN.describe()["transmit"]
        self.assertEqual(declared, {
            "id": "wspr_beacon", "name": "WSPR beacon",
            "line": "Your call sign, locator and the power announced, on a share of WSPR's slots",
            "settings": [{"label": "Power announced", "value": "0 dBm: a figure of the message, which sets no transmitter"},
                         {"label": "Share of slots", "value": "20%"},
                         {"label": "Audio frequency", "value": "1500 Hz"},
                         {"label": "On the hopping bands", "value": "Off"}]})

    def test_refused_by_the_function_first(self):
        on = wsprsend.Settings(on=True)
        hopping = wsprsend.Settings(on=True, hopping=True)
        outside = "its signal lies outside the licence's bands"
        t0 = self.t0
        for station, settings, dial_hz, at, hop, why in (
                (STATION, wsprsend.SETTINGS, DIAL_HZ, t0, None, "the function is off"),
                (transmit.STATION, on, DIAL_HZ, t0, None, "no call sign"),
                (transmit.Station("Q9ST/P", ("20 m",), locator="AN15"), on, DIAL_HZ, t0, None,
                 "the call sign is not a standard one"),
                (transmit.Station("Q9ST", ("20 m",)), on, DIAL_HZ, t0, None, "no locator"),
                (transmit.Station("Q9ST", ("20 m",), locator="AN1"), on, DIAL_HZ, t0, None, "the locator is not one"),
                (STATION, on, DIAL_HZ, T0, None, "not one of the slots drawn"),
                (STATION, hopping, DIAL_HZ, t0, None,
                 "On the hopping bands: the receiver does not follow WSPR's band hopping"),
                (STATION, hopping, DIAL_HZ, t0, 10_138_700, "On the hopping bands: not the band that the hopping gives"),
                (STATION, on, 7_038_600, t0, None, outside),
                (STATION, on, 14_349_000, t0, None, outside)):          # past the band's top
            with self.subTest(why=why, dial_hz=dial_hz):
                self.assertEqual(wsprsend.send(1, dial_hz, PLAN, self.beacon, at, station, settings,
                                               hopping_dial_hz=hop), why)
        self.assertEqual(transmit._refused, {})

    def test_then_by_the_seam(self):
        sent, entries = [], []
        sender = voice.Voice(sent.append, entries.append, wspr.RATE_HZ * 4)
        with mock.patch.object(wsprsend, "audio", wraps=wsprsend.audio) as made, \
                self.assertLogs(transmit.log, "WARNING") as logged:
            refusal = wsprsend.send(2, DIAL_HZ, PLAN, self.beacon, self.t0, STATION,
                                    wsprsend.Settings(on=True, hopping=True), hopping_dial_hz=DIAL_HZ,
                                    sender=sender, device="roamer")
        self.assertEqual(refusal, transmit.REFUSED)
        made.assert_called_once()
        self.assertEqual((sent, entries, sender.transmitting), ([], [], None))
        self.assertEqual([transmit.refused("ft8", 2), transmit.refused("ft8", 1)], [1, 0])
        self.assertEqual(logged.output, ["WARNING:radiolack.transmit:plugin ft8: WSPR's beacon sent 1 frames to "
                                         "transmit; Radiolack does not transmit"])
        self.assertNotIn("Q9ST", logged.output[0])
        self.assertNotIn("AN15", logged.output[0])

    def test_the_voice_comes_only_past_the_seam(self):
        tree = ast.parse(Path(wsprsend.__file__).read_text(encoding="utf-8"))
        (function,) = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "send"]
        self.assertEqual([ast.unparse(statement) for statement in function.body[-3:]], [
            "refusal = transmit.request(ID, PLUGIN_ID, radio, sound.tobytes())",
            "if refusal or sender is None:\n    return refusal",
            "return sender.image(device, remote, station, where, plan, LEVEL * sound, function='wspr')"])
        calls = [ast.unparse(node.func) for node in ast.walk(function) if isinstance(node, ast.Call)]
        self.assertEqual(calls.count("sender.image"), 1)


DEVICE_HZ = 48_000.0
OFFSET_HZ = 10_000.0
START_S = 1_797_160_000.0


class Clock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class ThroughTheModulatorTest(unittest.TestCase):
    """The beacon through the voice's push to talk, USB modulator and log
    (outputs-and-transmit.md, Part 3), driven on the tests' clock into a
    list, read back through demod's USB and the plugin's decoder; never
    through the seam nor a device."""

    def test_usb_at_the_dial_reads_back_and_logs_wspr_without_identification(self):
        clock, wall, sent, logged = Clock(100.0), Clock(START_S), [], []
        sender = voice.Voice(sent.append, logged.append, DEVICE_HZ, OFFSET_HZ, clock=clock, wall=wall,
                             identification=voice.Identification(automatic="cw"))
        sound = wsprsend.LEVEL * wsprsend.audio(wsprsend.symbols(wsprsend.pack("Q9ST", "AN15", 0)), 1_500.0)
        where = voice.Planned(DIAL_HZ, "USB", 0, None)
        self.assertIsNone(sender.image("roamer", False, STATION, where, PLAN, sound, function="wspr"))
        while sender.transmitting is not None:
            clock.now += 1.0
            sender.tick()
        samples = np.concatenate([*sent, np.zeros(round(DEVICE_HZ / 2), np.complex64)])
        self.assertLessEqual(np.max(np.abs(samples)), 1.0 + 1e-6)
        settings = demod.DemodSettings(DIAL_HZ, "USB", 2_800.0, squelch_db=-160.0, squelch_auto=False)
        demodulator = demod.Demodulator()
        block = 48_000
        audio = np.concatenate([demodulator.process(samples[start:start + block], DIAL_HZ - OFFSET_HZ, DEVICE_HZ,
                                                    settings, None, True, None)[1]
                                for start in range(0, len(samples), block)]).astype(np.float64) / 32768
        two = np.zeros(round((2 * wspr.SEARCH_S + wspr.SYMBOLS * wspr.SYMBOL_S + 1.0) * wspr.RATE_HZ))
        start = round((wspr.SEARCH_S - 0.2) * wspr.RATE_HZ)
        two[start:start + len(audio)] = audio[:len(two) - start]
        (found,) = wspr.Decoder().decode(two.astype(np.float32))
        self.assertEqual(found.message.text, "Q9ST AN15 0")
        self.assertAlmostEqual(found.frequency_hz, 1_500.0, delta=1.0)
        # The message carries its call sign: no CW identification after it, whatever Identification says.
        (entry,) = logged
        self.assertEqual((entry.function, entry.frequency_hz, entry.mode, entry.ended),
                         ("wspr", DIAL_HZ, "USB", "sent"))
        self.assertAlmostEqual(entry.duration_s, len(sound) / wspr.RATE_HZ, delta=1.0)


if __name__ == "__main__":
    unittest.main()
