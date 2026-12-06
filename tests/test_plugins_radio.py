"""The plugins in their radio (radiolack.plugins.host, radio.py, engine.py):
the plugins state, the commands and their refusals, the radio reading for
a plugin without any client, the inputs from a fake source, the results
that the clients follow, the settings saved with each radio, and the
receiver reserved for a plugin: what it tunes, what it refuses meanwhile,
and how it comes back."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from radiolack.demod import FRAME_KIND_AUDIO
from radiolack.engine import Engine, Subscription
from radiolack.store import SETTINGS_FILE, Store
from tests import probe_plugins
from tests.fakes import FAKE_CENTRE_HZ, FAKE_RATE_HZ, FAKE_TONE_BIN, FakeSource
from tests.test_engine import (FakeSources, RecordingCase, SimulatedBandSource, SimulatedBandSources, ThirdSource,
                               eventually, of_type, waiting)

INTERVAL_S = 0.05       # the results' interval in these tests, for speed
FAKE_TONE_HZ = FAKE_CENTRE_HZ + (FAKE_TONE_BIN - 4096) * FAKE_RATE_HZ / 8192
PROBE_DEFAULTS = {"every": 1, "label": "one", "fail": False}


def plugin_entry(state: dict, plugin_id: str) -> dict:
    return next(entry for entry in state["plugins"] if entry["id"] == plugin_id)


async def results_where(subscription: Subscription, wanted: Callable[[dict], bool], timeout: float = 5.0) -> dict:
    """The first plugin results message for ``subscription`` that
    ``wanted`` accepts."""
    async def find() -> dict:
        while True:
            message = await subscription.get()
            if message is None:
                raise AssertionError("the engine stopped")
            if isinstance(message, dict) and message["type"] == "plugin_results" and wanted(message):
                return message
    return await asyncio.wait_for(find(), timeout)


def entity(message: dict, key: str) -> dict | None:
    return next((each for each in message["entities"] if each["key"] == key), None)


class PluginRadioTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(mock.patch("radiolack.plugins.host.RESULTS_INTERVAL_S", INTERVAL_S))
        probe_plugins.RELEASE.set()
        self.source = FakeSource()
        self.engine = Engine(self.source, queue_size=4, plugins=probe_plugins.NAMES)
        self.radio = self.engine.radios[0]
        self.task = asyncio.ensure_future(self.engine.run())

    async def asyncTearDown(self):
        self.engine.close()
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    def state(self, plugin_id: str = "probe") -> dict:
        return plugin_entry(self.radio.plugins_state(), plugin_id)

    async def test_every_plugin_is_off_at_first_with_its_settings(self):
        self.assertEqual(self.radio.plugins_state(), {"type": "plugins", "plugins": [
            {"id": "probe", "state": "off", "why": None, "settings": PROBE_DEFAULTS, "lost_s": 0.0,
             "frequency_hz": None, "input": "receiver", "from_plan": [], "journal": None,
             "journal_stopped": None, "outputs": [], "refused": 0},
            {"id": "probe_channel", "state": "off", "why": None,
             "settings": {"frequency_hz": 144_907_120.0, "width_hz": 10_000.0}, "lost_s": 0.0,
             "frequency_hz": 144_907_120.0, "input": "channel", "from_plan": [], "journal": None,
             "journal_stopped": None, "outputs": [], "refused": 0},
            {"id": "probe_audio", "state": "off", "why": None, "settings": {}, "lost_s": 0.0, "frequency_hz": None,
             "input": "audio", "from_plan": [], "journal": None,
             "journal_stopped": None, "outputs": [], "refused": 0},
            {"id": "probe_held", "state": "off", "why": None, "settings": {"label": "one"}, "lost_s": 0.0,
             "frequency_hz": None, "input": "receiver", "from_plan": [], "journal": None,
             "journal_stopped": None, "outputs": [], "refused": 0},
            {"id": "probe_reserving", "state": "off", "why": None,
             "settings": {"centre_hz": 1_090_000_000.0, "fail": False}, "lost_s": 0.0,
             "frequency_hz": 1_090_000_000.0, "input": "receiver", "from_plan": [], "journal": None,
             "journal_stopped": None, "outputs": [], "refused": 0}], "holder": None})
        await asyncio.sleep(0.05)
        self.assertEqual(self.source.reads, 0)      # nothing runs, nobody listens

    async def test_a_plugin_keeps_the_radio_reading_without_any_client(self):
        self.radio.configure_plugin({"id": "probe", "run": True})
        self.assertEqual(self.state()["state"], "running")
        await eventually(lambda: self.source.reads > 5)
        self.radio.configure_plugin({"id": "probe", "run": False})
        self.assertEqual(self.state()["state"], "off")
        await asyncio.sleep(0.05)       # the block read meanwhile
        reads = self.source.reads
        await asyncio.sleep(0.2)
        self.assertLessEqual(self.source.reads, reads + 1)

    async def test_starting_one_that_runs_and_stopping_one_that_is_off_change_nothing(self):
        self.radio.configure_plugin({"id": "probe", "run": False})
        self.radio.configure_plugin({"id": "probe", "run": True})
        run = self.radio._plugins._runs["probe"]
        self.radio.configure_plugin({"id": "probe", "run": True})
        self.assertIs(self.radio._plugins._runs["probe"], run)

    async def test_every_client_learns_the_state_and_the_follower_alone_the_results(self):
        follower, other = self.engine.subscribe(), self.engine.subscribe()
        for client in (follower, other):
            waiting(client)
        self.radio.configure_plugin({"id": "probe", "settings": {"every": 2}, "run": True}, other)
        for client in (follower, other):
            [state] = of_type(waiting(client), "plugins")
            self.assertEqual(plugin_entry(state, "probe")["state"], "running")
            self.assertEqual(plugin_entry(state, "probe")["settings"]["every"], 2)
        self.radio.configure_plugin({"results": ["probe"]}, follower)
        first = await results_where(follower, lambda message: True)
        self.assertEqual((first["id"], first["reset"]), ("probe", True))
        later = await results_where(follower, lambda message: not message["reset"] and message["messages"])
        fields = entity(later, "receiver")["fields"]
        self.assertEqual((fields["rate_hz"], fields["frequency_hz"], fields["label"]),
                         (FAKE_RATE_HZ, FAKE_CENTRE_HZ, "one"))
        # Messages come once: each after the previous one sent.
        sequences = [message["sequence"] for message in later["messages"]]
        newer = await results_where(follower, lambda message: bool(message["messages"]))
        self.assertGreater(newer["messages"][0]["sequence"], sequences[-1])
        self.assertTrue(all(message["fields"]["block"] % 2 == 0 for message in newer["messages"]))
        self.assertEqual(of_type(waiting(other), "plugin_results"), [])
        # Following nothing more: no more results.
        self.radio.configure_plugin({"results": []}, follower)
        waiting(follower)
        await asyncio.sleep(4 * INTERVAL_S)
        self.assertEqual(of_type(waiting(follower), "plugin_results"), [])

    async def test_stopping_takes_its_results_away_and_a_new_run_starts_afresh(self):
        follower = self.engine.subscribe()
        self.radio.configure_plugin({"id": "probe", "run": True})
        self.radio.configure_plugin({"results": ["probe"]}, follower)
        await results_where(follower, lambda message: bool(message["messages"]))
        self.radio.configure_plugin({"id": "probe", "run": False})
        await results_where(follower, lambda message: message == {
            "type": "plugin_results", "id": "probe", "reset": True, "entities": [], "messages": []})
        self.radio.configure_plugin({"id": "probe", "run": True})
        message = await results_where(follower, lambda message: message["reset"] and message["messages"])
        self.assertEqual(message["messages"][0]["fields"], {"block": 1})

    async def test_settings_change_while_it_runs(self):
        follower = self.engine.subscribe()
        self.radio.configure_plugin({"id": "probe", "run": True})
        self.radio.configure_plugin({"results": ["probe"]}, follower)
        await results_where(follower, lambda message: bool(entity(message, "receiver")))
        self.radio.configure_plugin({"id": "probe", "settings": {"label": "two"}})
        self.assertEqual(self.state()["settings"]["label"], "two")
        await results_where(follower, lambda message: entity(message, "receiver")["fields"]["label"] == "two")

    async def test_refusals_change_nothing(self):
        subscription = self.engine.subscribe()
        before = self.radio.plugins_state()
        for changes, message in (
                ({"id": "nothing", "run": True}, "^unknown plugin: nothing$"),
                ({"run": True}, "^unknown plugin: None$"),
                ({"id": ["probe"], "run": True}, "^unknown plugin: \\['probe'\\]$"),
                ({"id": "probe", "run": "yes"}, "^a plugin's run is true or false$"),
                ({"id": "probe"},
                 "^a plugin command names its run, its reserve, its settings, its journal or its outputs$"),
                ({"id": "probe", "colour": "red"}, "^unknown plugin field: colour$"),
                ({"id": "probe", "run": True, "settings": {"every": 0}}, "^Message every must be from 1 to 100$"),
                ({"id": "probe", "run": True, "settings": {"every": 2, "other": 1}},
                 "^unknown setting of Probe: other$"),
                ({"id": "probe", "settings": "every"}, "^a plugin's settings must be an object$"),
                ({"results": "probe"}, "^the results followed are a list of plugins' ids$"),
                ({"results": ["probe", "nothing"]}, "^unknown plugin: nothing$"),
                ({"results": ["probe"], "id": "probe"}, "^the results followed are asked alone$")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, message):
                self.radio.configure_plugin(changes, subscription)
        self.assertEqual(self.radio.plugins_state(), before)
        self.assertEqual(self.radio._plugins._followers, {})

    async def test_an_error_stops_the_plugin_alone(self):
        subscription = self.engine.subscribe()
        with self.assertLogs("radiolack.plugins.core", "ERROR"):
            self.radio.configure_plugin({"id": "probe", "settings": {"fail": True}, "run": True})
            await eventually(lambda: self.state()["state"] == "stopped")
        self.assertEqual(self.state()["why"], "RuntimeError: the probe was asked to fail")
        self.assertEqual(len([message for message in of_type(waiting(subscription), "plugins")
                              if plugin_entry(message, "probe")["state"] == "stopped"]), 1)
        # The radio goes on for its client, then stops reading without it.
        reads = self.source.reads
        await eventually(lambda: self.source.reads > reads + 3)
        self.engine.unsubscribe(subscription)
        await asyncio.sleep(0.05)
        reads = self.source.reads
        await asyncio.sleep(0.2)
        self.assertLessEqual(self.source.reads, reads + 1)
        # Started again, with another setting, it runs.
        self.radio.configure_plugin({"id": "probe", "settings": {"fail": False}, "run": True})
        await eventually(lambda: self.source.reads > reads + 3)
        self.assertEqual(self.state()["state"], "running")

    async def test_an_audio_plugin_takes_the_vfo_s_audio_without_any_listener(self):
        follower = self.engine.subscribe()
        self.radio.configure_plugin({"id": "probe_audio", "run": True})
        self.radio.configure_plugin({"results": ["probe_audio"]}, follower)
        message = await results_where(follower, lambda message: bool(entity(message, "audio")))
        self.assertEqual(entity(message, "audio")["fields"]["rate_hz"], 12_000.0)
        self.assertEqual(entity(message, "audio")["fields"]["dtype"], "float32")
        self.assertFalse(follower.audio)      # the client did not ask for audio, and gets none
        self.assertFalse(any(isinstance(item, bytes) and item[0] == FRAME_KIND_AUDIO for item in waiting(follower)))

    async def test_a_channel_plugin_takes_its_channel_of_the_span(self):
        follower = self.engine.subscribe()
        self.radio.configure_plugin({"id": "probe_channel", "run": True})
        self.radio.configure_plugin({"results": ["probe_channel"]}, follower)
        message = await results_where(follower, lambda message: bool(entity(message, "channel")))
        self.assertAlmostEqual(entity(message, "channel")["fields"]["strongest_hz"], FAKE_TONE_HZ, delta=20.0)
        # Moved outside the span, it waits.
        self.radio.configure_plugin({"id": "probe_channel", "settings": {"frequency_hz": 146e6}})
        await eventually(lambda: self.state("probe_channel")["state"] == "waiting")
        self.assertEqual(self.state("probe_channel")["why"], "its channel, 146.000000 MHz, lies outside the span")

    async def test_a_plugin_behind_loses_its_oldest_blocks_and_says_so(self):
        probe_plugins.RELEASE.clear()
        self.addCleanup(probe_plugins.RELEASE.set)
        subscription = self.engine.subscribe()
        with self.assertLogs("radiolack.plugins.core", "WARNING"):
            self.radio.configure_plugin({"id": "probe_held", "run": True})
            await eventually(lambda: self.state("probe_held")["lost_s"] > 0)
        state = await results_where_state(subscription, lambda entry: entry["lost_s"] > 0)
        self.assertEqual(state["state"], "running")

    async def test_closing_the_engine_stops_its_plugins(self):
        self.radio.configure_plugin({"id": "probe", "run": True})
        run = self.radio._plugins._runs["probe"]
        self.engine.close()
        self.assertTrue(await asyncio.to_thread(run.join, 5.0))


async def results_where_state(subscription: Subscription, wanted: Callable[[dict], bool],
                              plugin_id: str = "probe_held") -> dict:
    """The entry of ``plugin_id`` in the first plugins state that
    ``wanted`` accepts."""
    async def find() -> dict:
        while True:
            message = await subscription.get()
            if isinstance(message, dict) and message["type"] == "plugins":
                entry = plugin_entry(message, plugin_id)
                if wanted(entry):
                    return entry
    return await asyncio.wait_for(find(), 5.0)


class ReservableSource(FakeSource):
    """A fake receiver that tunes from 24 MHz to 1.766 GHz at
    ``RATES_HZ``, and takes a gain and a correction: each change at once,
    all or none; ``min_bandwidth_hz`` is the one it was asked last."""

    RATES_HZ = (FAKE_RATE_HZ, probe_plugins.RESERVED_RATES_HZ[1])     # not the reservation's first

    def __init__(self) -> None:
        super().__init__()
        self.centre_hz = FAKE_CENTRE_HZ
        self.sample_rate_hz = FAKE_RATE_HZ
        self.gain_db = 20.0
        self.ppm = 0.0
        self.min_bandwidth_hz = 0.0
        self.key = "test"

    def widen_bandwidth(self, minimum_hz: float) -> None:
        self.min_bandwidth_hz = minimum_hz

    @property
    def settings_key(self) -> str:
        return self.key

    def learn(self, key: str) -> None:
        """Learn which receiver it reads, as an RTL-SDR's source does once
        connected."""
        self.key = key
        if self.on_change is not None:
            self.on_change()

    def describe(self) -> dict:
        return {**super().describe(), "range_hz": [24e6, 1766e6], "sample_rates_hz": list(self.RATES_HZ),
                "gain_db": self.gain_db, "ppm": self.ppm,
                "settable": ["centre_hz", "sample_rate_hz", "gain_db", "ppm"]}

    def configure(self, changes) -> None:
        unknown = set(changes) - {"centre_hz", "sample_rate_hz", "gain_db", "ppm"}
        if unknown:
            raise ValueError(f"the fake receiver has no {sorted(unknown)[0]}")
        centre_hz = float(changes.get("centre_hz", self.centre_hz))
        rate_hz = float(changes.get("sample_rate_hz", self.sample_rate_hz))
        if not 24e6 <= centre_hz <= 1766e6:
            raise ValueError("the receiver tunes from 24 to 1766 MHz")
        if rate_hz not in self.RATES_HZ:
            raise ValueError(f"the receiver does not take {rate_hz:g} Hz")
        self.centre_hz, self.sample_rate_hz = centre_hz, rate_hz
        self.gain_db = float(changes.get("gain_db", self.gain_db))
        self.ppm = float(changes.get("ppm", self.ppm))
        if self.on_change is not None:
            self.on_change()


RESERVED_HZ = 1_090_000_000.0
RESERVED_RATE_HZ = probe_plugins.RESERVED_RATES_HZ[1]
MOVED_HZ = 433_920_000.0     # where the holder moves the receiver, away from its home


class ReservedReceiverTest(unittest.IsolatedAsyncioTestCase):
    """A plugin that reserves its receiver."""

    async def asyncSetUp(self):
        self.enterContext(mock.patch("radiolack.plugins.host.RESULTS_INTERVAL_S", INTERVAL_S))
        self.source = ReservableSource()
        self.engine = Engine(self.source, queue_size=4, plugins=probe_plugins.NAMES)
        self.radio = self.engine.radios[0]
        self.home_vfo_hz = self.radio.demod_state()["frequency_hz"]
        self.task = asyncio.ensure_future(self.engine.run())

    async def asyncTearDown(self):
        self.engine.close()
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    def reserve(self) -> None:
        self.radio.configure_plugin({"id": "probe_reserving", "reserve": True})

    def span(self) -> tuple[float, float]:
        return self.source.centre_hz, self.source.sample_rate_hz

    def assert_home(self) -> None:
        self.assertEqual(self.span(), (FAKE_CENTRE_HZ, FAKE_RATE_HZ))
        self.assertEqual(self.source.min_bandwidth_hz, 0.0)
        self.assertEqual(self.radio.demod_state()["frequency_hz"], self.home_vfo_hz)

    async def test_reserving_starts_the_plugin_and_tunes_at_the_first_rate_taken(self):
        client = self.engine.subscribe()
        waiting(client)
        self.reserve()
        self.assertEqual(self.span(), (RESERVED_HZ, RESERVED_RATE_HZ))
        self.assertEqual(self.source.min_bandwidth_hz, probe_plugins.RESERVED_BANDWIDTH_HZ)
        state = self.radio.plugins_state()
        self.assertEqual(state["holder"], "probe_reserving")
        self.assertEqual(plugin_entry(state, "probe_reserving")["state"], "running")
        # The VFO comes into the span, a quarter of it above the centre.
        self.assertEqual(self.radio.demod_state()["frequency_hz"], RESERVED_HZ + RESERVED_RATE_HZ / 4)
        summary = self.radio.summary()
        self.assertEqual((summary["plugins"], summary["reserved"]), (["probe_reserving"], "probe_reserving"))
        messages = waiting(client)
        self.assertEqual(of_type(messages, "plugins")[-1]["holder"], "probe_reserving")
        self.assertEqual(of_type(messages, "radios")[-1]["radios"][0]["reserved"], "probe_reserving")
        self.assertEqual(of_type(messages, "source")[-1]["centre_hz"], RESERVED_HZ)
        # The plugin reads the receiver where it tuned it.
        follower = self.engine.subscribe()
        self.radio.configure_plugin({"results": ["probe_reserving"]}, follower)
        message = await results_where(follower, lambda message: entity(message, "receiver") is not None)
        fields = entity(message, "receiver")["fields"]
        self.assertEqual((fields["frequency_hz"], fields["rate_hz"]), (RESERVED_HZ, RESERVED_RATE_HZ))

    async def test_an_interface_releases_a_radio_s_receiver_by_its_id(self):
        client = self.engine.subscribe()
        self.reserve()
        self.engine.configure_radios({"release": self.radio.id}, client)
        self.assert_home()
        state = self.radio.plugins_state()
        self.assertIsNone(state["holder"])
        self.assertEqual(plugin_entry(state, "probe_reserving")["state"], "running")
        self.assertIsNone(self.radio.summary()["reserved"])
        for refused, message in (({"release": self.radio.id}, "receiver 1 is not reserved"),
                                 ({"release": 9}, "no such receiver"),
                                 ({"release": True}, "whole number"),
                                 ({"release": 1, "id": 1}, "one thing")):
            with self.subTest(refused=refused), self.assertRaisesRegex(ValueError, message):
                self.engine.configure_radios(refused, client)

    async def test_a_vfo_already_within_the_span_stays(self):
        self.radio.configure_plugin({"id": "probe_reserving", "settings": {"centre_hz": FAKE_CENTRE_HZ + 100e3}})
        self.reserve()
        self.assertEqual(self.radio.demod_state()["frequency_hz"], self.home_vfo_hz)

    async def test_while_reserved_nothing_moves_the_receiver(self):
        self.reserve()
        span, vfo_hz = self.span(), self.radio.demod_state()["frequency_hz"]
        refused = [
            lambda: self.radio.configure({"centre_hz": 145e6}),
            lambda: self.radio.configure({"sample_rate_hz": FAKE_RATE_HZ}),
            lambda: self.radio.configure({"gain_db": 30.0, "centre_hz": 145e6}),
            lambda: self.radio.configure({"kind": "test"}),
            lambda: self.radio.configure_demod({"frequency_hz": RESERVED_HZ + RESERVED_RATE_HZ}),
            lambda: self.radio.configure_scanner({"scan": "signals"}),
            lambda: self.radio.configure_scanner({"scan": "sweep"}),
            lambda: self.radio.calibrate({"action": "start"}),
            lambda: self.radio.measure_carrier({"action": "identify"}, self.engine.subscribe()),
        ]
        for refuse in refused:
            with self.assertRaisesRegex(ValueError, "reserved for Reserving probe"):
                refuse()
        self.assertEqual((self.span(), self.radio.demod_state()["frequency_hz"]), (span, vfo_hz))
        # Settings that do not move it are the user's, and the VFO within the
        # span; the plugin's own, while it tunes where it did.
        self.radio.configure_plugin({"id": "probe_reserving", "settings": {"centre_hz": RESERVED_HZ}})
        self.radio.configure({"gain_db": 35.0})
        self.radio.configure({"ppm": 1.5})
        self.radio.configure_demod({"frequency_hz": RESERVED_HZ - 100e3, "mode": "AM"})
        self.assertEqual((self.source.gain_db, self.source.ppm), (35.0, 1.5))
        self.assertEqual(self.radio.demod_state()["frequency_hz"], RESERVED_HZ - 100e3)
        self.assertEqual(self.span(), span)

    async def test_the_holder_s_own_settings_move_the_receiver_in_place(self):
        self.reserve()
        client = self.engine.subscribe()
        waiting(client)
        self.radio.configure_plugin({"id": "probe_reserving", "settings": {"centre_hz": MOVED_HZ}})
        self.assertEqual(self.span(), (MOVED_HZ, RESERVED_RATE_HZ))
        state = self.radio.plugins_state()
        self.assertEqual(state["holder"], "probe_reserving")
        self.assertEqual(plugin_entry(state, "probe_reserving")["frequency_hz"], MOVED_HZ)
        # The VFO, outside the new span, comes a quarter of it above the centre.
        self.assertEqual(self.radio.demod_state()["frequency_hz"], MOVED_HZ + RESERVED_RATE_HZ / 4)
        messages = waiting(client)
        self.assertEqual(of_type(messages, "source")[-1]["centre_hz"], MOVED_HZ)
        self.assertEqual(plugin_entry(of_type(messages, "plugins")[-1], "probe_reserving")["settings"]["centre_hz"],
                         MOVED_HZ)
        # A move that the receiver refuses changes nothing, the plugin holding it still.
        with self.assertRaisesRegex(ValueError, "^Reserving probe cannot reserve the receiver: "
                                                "the receiver tunes from 24 to 1766 MHz$"):
            self.radio.configure_plugin({"id": "probe_reserving", "settings": {"centre_hz": 3e9}})
        self.assertEqual(self.span(), (MOVED_HZ, RESERVED_RATE_HZ))
        self.assertEqual(self.radio.plugins_state()["holder"], "probe_reserving")
        self.assertEqual(plugin_entry(self.radio.plugins_state(), "probe_reserving")["settings"]["centre_hz"], MOVED_HZ)
        # The release brings the receiver back where the first reservation found it.
        self.engine.configure_radios({"release": self.radio.id}, client)
        self.assert_home()

    async def test_a_holder_stopped_or_released_with_new_settings_does_not_move_first(self):
        for command in ({"reserve": False}, {"run": False}):
            with self.subTest(command=command):
                self.reserve()
                with mock.patch.object(self.source, "configure", wraps=self.source.configure) as configure:
                    self.radio.configure_plugin({"id": "probe_reserving", "settings": {"centre_hz": MOVED_HZ},
                                                 **command})
                self.assertNotIn(MOVED_HZ, [call.args[0].get("centre_hz") for call in configure.call_args_list])
                self.assert_home()
                self.assertIsNone(self.radio.plugins_state()["holder"])
                self.radio.configure_plugin({"id": "probe_reserving", "settings": {"centre_hz": RESERVED_HZ}})

    async def test_another_plugin_does_not_take_a_reserved_receiver_and_a_passive_one_reserves_none(self):
        self.reserve()
        with self.assertRaisesRegex(ValueError, "^Probe does not take a receiver of its own$"):
            self.radio.configure_plugin({"id": "probe", "reserve": True})
        self.assertEqual(self.state_of("probe")["state"], "off")
        # Asking again changes nothing.
        self.reserve()
        self.assertEqual(self.radio.plugins_state()["holder"], "probe_reserving")

    def state_of(self, plugin_id: str) -> dict:
        return plugin_entry(self.radio.plugins_state(), plugin_id)

    async def test_releasing_brings_the_receiver_back_and_the_plugin_runs_on(self):
        self.reserve()
        self.radio.configure_plugin({"id": "probe_reserving", "reserve": False})
        self.assert_home()
        self.assertIsNone(self.radio.plugins_state()["holder"])
        self.assertIsNone(self.radio.summary()["reserved"])
        # Passive, it waits while its frequency lies outside the span, and decodes once the span holds it.
        await eventually(lambda: self.state_of("probe_reserving")["state"] == "waiting")
        self.assertEqual(self.state_of("probe_reserving")["why"], "1090.000 MHz lies outside the span")
        self.radio.configure({"centre_hz": RESERVED_HZ + 50e3})       # nothing holds it any more
        await eventually(lambda: self.state_of("probe_reserving")["state"] == "running")
        self.radio.configure({"centre_hz": 146e6})
        # Releasing a receiver it does not hold changes nothing.
        self.radio.configure_plugin({"id": "probe_reserving", "reserve": False})
        self.assertEqual(self.span()[0], 146e6)

    async def test_stopping_the_plugin_releases_the_receiver(self):
        self.reserve()
        self.radio.configure_plugin({"id": "probe_reserving", "run": False})
        self.assert_home()
        self.assertIsNone(self.radio.plugins_state()["holder"])
        self.assertEqual(self.radio.summary()["plugins"], [])

    async def test_a_plugin_stopped_by_an_error_releases_the_receiver(self):
        self.reserve()
        with self.assertLogs("radiolack.plugins.core", "ERROR"):
            self.radio.configure_plugin({"id": "probe_reserving", "settings": {"fail": True}})
            await eventually(lambda: self.state_of("probe_reserving")["state"] == "stopped")
            await eventually(lambda: self.radio.plugins_state()["holder"] is None)
        self.assert_home()

    async def test_closing_the_engine_releases_the_receiver(self):
        self.reserve()
        self.engine.close()
        self.assertEqual(self.span(), (FAKE_CENTRE_HZ, FAKE_RATE_HZ))

    async def test_refused_reservations_change_nothing(self):
        cases = [
            ({"id": "probe_reserving", "settings": {"centre_hz": 3e9}, "reserve": True},
             "^Reserving probe cannot reserve the receiver: the receiver tunes from 24 to 1766 MHz$"),
            ({"id": "probe_reserving", "settings": {"centre_hz": 0.0}, "reserve": True},
             "a reservation needs a centre frequency"),
            ({"id": "probe_reserving", "run": False, "reserve": True}, "a plugin that stops holds no receiver"),
            ({"id": "probe_reserving", "reserve": "yes"}, "a plugin's reserve is true or false"),
        ]
        for changes, refusal in cases:
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError, refusal):
                    self.radio.configure_plugin(changes)
                self.assertEqual(self.state_of("probe_reserving"),
                                 {"id": "probe_reserving", "state": "off", "why": None,
                                  "settings": {"centre_hz": 1_090_000_000.0, "fail": False}, "lost_s": 0.0,
                                  "frequency_hz": 1_090_000_000.0, "input": "receiver", "from_plan": [],
                                  "journal": None, "journal_stopped": None, "outputs": [], "refused": 0})
                self.assertIsNone(self.radio.plugins_state()["holder"])
                self.assert_home()

    async def test_a_scan_or_an_iq_recording_at_another_rate_refuses_the_reservation(self):
        self.radio.configure_scanner({"scan": "signals"})
        with self.assertRaisesRegex(ValueError, "^Reserving probe cannot reserve the receiver: the range scan runs$"):
            self.reserve()
        self.radio.configure_scanner({"scan": None})
        with mock.patch.object(self.radio, "_iq", mock.Mock()):     # a recording, never awaited meanwhile
            with self.assertRaisesRegex(ValueError, "^Reserving probe cannot reserve the receiver: "
                                                    "an I/Q recording runs at another sample rate$"):
                self.reserve()
        self.assertIsNone(self.radio.plugins_state()["holder"])
        self.assert_home()

    async def test_a_receiver_that_does_not_tune_refuses_the_reservation(self):
        engine = Engine(FakeSource(), queue_size=4, plugins=probe_plugins.NAMES)
        self.addCleanup(engine.close)
        with self.assertRaisesRegex(ValueError, "^Reserving probe cannot reserve the receiver: it does not tune$"):
            engine.radios[0].configure_plugin({"id": "probe_reserving", "reserve": True})

    async def test_a_receiver_learnt_once_reserved_takes_its_own_settings_and_stays_reserved(self):
        self.engine.receivers["test:0001"] = {"source": {"centre_hz": 146e6, "gain_db": 30.0},
                                              "demod": {"frequency_hz": 146.1e6, "mode": "AM"}}
        self.reserve()
        self.source.learn("test:0001")
        self.assertEqual(self.radio.plugins_state()["holder"], "probe_reserving")
        self.assertEqual(self.span(), (RESERVED_HZ, RESERVED_RATE_HZ))
        self.assertEqual(self.source.gain_db, 30.0)
        saved = self.radio.receiver_settings()
        self.assertEqual((saved["source"]["centre_hz"], saved["demod"]["frequency_hz"]), (146e6, 146.1e6))
        self.radio.configure_plugin({"id": "probe_reserving", "reserve": False})
        self.assertEqual(self.span(), (146e6, FAKE_RATE_HZ))
        self.assertEqual(self.radio.demod_state()["frequency_hz"], 146.1e6)

    async def test_given_at_start(self):
        self.radio.start_given_plugin("probe_reserving")
        self.assertEqual(self.radio.plugins_state()["holder"], "probe_reserving")
        self.radio.start_given_plugin("probe")      # passive: it runs, the receiver as it is
        self.assertEqual(self.state_of("probe")["state"], "running")
        with self.assertRaisesRegex(ValueError, r"^no plugin is named 'nothing' \(Radiolack offers: probe, "):
            self.radio.start_given_plugin("nothing")

    async def test_the_settings_saved_meanwhile_are_those_of_the_reservation_s_start(self):
        self.radio.configure_demod({"mode": "AM"})
        self.reserve()
        self.radio.configure({"gain_db": 33.0})
        saved = self.radio.receiver_settings()
        self.assertEqual((saved["source"]["centre_hz"], saved["source"]["sample_rate_hz"],
                          saved["source"]["gain_db"]), (FAKE_CENTRE_HZ, FAKE_RATE_HZ, 33.0))
        self.assertEqual((saved["demod"]["frequency_hz"], saved["demod"]["mode"]), (self.home_vfo_hz, "AM"))


class PluginSettingsTest(unittest.IsolatedAsyncioTestCase):
    """Each radio saves its plugins' settings, and starts from them."""

    async def asyncSetUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name) / "radiolack"
        self.sources = FakeSources(third=ThirdSource)
        self.sources.kinds = ("test", "other", "third")

    def engine(self) -> Engine:
        engine = Engine(sources=self.sources, store=Store(self.directory), plugins=probe_plugins.NAMES)

        async def closed() -> None:
            engine.close()
            await asyncio.wait_for(engine.wait_closed(), timeout=5)
        self.addAsyncCleanup(closed)
        return engine

    async def test_each_radio_keeps_its_own(self):
        engine = self.engine()
        engine.add_radio({"kind": "third"})
        engine.radios[0].configure_plugin({"id": "probe", "settings": {"every": 5}})
        engine.radios[1].configure_plugin({"id": "probe", "settings": {"label": "two"}})
        engine.close()
        await asyncio.wait_for(engine.wait_closed(), timeout=5)
        saved = json.loads((self.directory / SETTINGS_FILE).read_text(encoding="utf-8"))
        self.assertEqual(saved["plugins"]["probe"], {"every": 5, "label": "one", "fail": False})
        self.assertEqual(saved["radios"][0]["plugins"]["probe"], {"every": 1, "label": "two", "fail": False})
        again = self.engine()
        self.assertEqual(plugin_entry(again.radios[0].plugins_state(), "probe")["settings"]["every"], 5)
        self.assertEqual(plugin_entry(again.radios[1].plugins_state(), "probe")["settings"]["label"], "two")
        # Saved, nothing runs at start.
        self.assertEqual({entry["state"] for entry in again.radios[0].plugins_state()["plugins"]}, {"off"})

    async def test_a_frequency_that_the_band_plan_gives_follows_it_until_given(self):
        engine = Engine(sources=self.sources, store=Store(self.directory), plugins=("radiolack.plugins.aprs",))
        self.addAsyncCleanup(self.closed, engine)
        radio = engine.radios[0]

        def frequency_hz() -> float:
            return plugin_entry(radio.plugins_state(), "aprs")["settings"]["frequency_hz"]
        engine.configure_band_plan({"plan": "europe"})
        self.assertEqual(frequency_hz(), 144_800_000)
        engine.configure_band_plan({"plan": "americas"})
        self.assertEqual(frequency_hz(), 144_390_000)
        # Given, even at the plan's value, it stays; its default, 0, is the plan's again.
        radio.configure_plugin({"id": "aprs", "settings": {"frequency_hz": 144_390_000}})
        engine.configure_band_plan({"plan": "europe"})
        self.assertEqual(frequency_hz(), 144_390_000)
        self.assertEqual(radio.plugin_settings()["aprs"]["frequency_hz"], 144_390_000)
        self.assertEqual(plugin_entry(radio.plugins_state(), "aprs")["from_plan"], [])
        radio.configure_plugin({"id": "aprs", "settings": {"frequency_hz": 0}})
        self.assertEqual(frequency_hz(), 144_800_000)
        self.assertNotIn("frequency_hz", radio.plugin_settings()["aprs"])
        self.assertEqual(plugin_entry(radio.plugins_state(), "aprs")["from_plan"], ["frequency_hz"])

    async def closed(self, engine: Engine) -> None:
        engine.close()
        await asyncio.wait_for(engine.wait_closed(), timeout=5)

    async def test_saved_settings_that_are_not_valid_keep_their_defaults(self):
        self.directory.mkdir()
        (self.directory / SETTINGS_FILE).write_text(json.dumps({"version": 1, "plugins": {
            "probe": {"every": 1000, "label": "two"}, "gone": {"x": 1}}}), encoding="utf-8")
        with self.assertLogs("radiolack.plugins.core", "WARNING"):
            engine = self.engine()
        self.assertEqual(plugin_entry(engine.radios[0].plugins_state(), "probe")["settings"],
                         {"every": 1, "label": "two", "fail": False})



class JournalTest(RecordingCase):
    """A plugin's saved journal: started and stopped by any client while
    the plugin runs, a line per frame in the recordings folder, listed as
    it grows, stopped with its plugin, by the simulated band and by the
    disk, never on the simulated band, and holding the folder."""

    def engine(self, *args, **options):
        self.enterContext(mock.patch("radiolack.plugins.host.RESULTS_INTERVAL_S", INTERVAL_S))
        return super().engine(*args, plugins=probe_plugins.NAMES, **options)

    @staticmethod
    def journal(radio) -> dict | None:
        return plugin_entry(radio.plugins_state(), "probe")["journal"]

    async def test_saves_a_line_per_frame_until_a_client_stops_it(self):
        engine = self.engine()
        radio = engine.radios[0]
        radio.configure_plugin({"id": "probe", "run": True, "journal": True})
        await eventually(lambda: (self.journal(radio) or {}).get("file") is not None)
        self.assertEqual(radio.summary()["recording"], ["journal"])
        name = self.journal(radio)["file"]
        self.assertRegex(name, r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}Z_probe\.txt$")
        self.assertIn(name, radio.running_files())
        self.assertIsNone(engine.download_folder(name))
        # Its size follows, every second at most.
        await eventually(lambda: self.journal(radio)["bytes"] > 0, timeout=5)
        with self.assertRaisesRegex(ValueError, "^a recording runs, or a journal is saved"):
            radio.configure_recording({"folder": None}, engine.subscribe())
        radio.configure_plugin({"id": "probe", "journal": False})
        self.assertIsNone(self.journal(radio))
        self.assertEqual(radio.summary()["recording"], [])
        self.assertEqual(plugin_entry(radio.plugins_state(), "probe")["state"], "running")     # the plugin goes on
        await self.stopped(engine)
        lines = (self.folder / name).read_text(encoding="utf-8").splitlines()
        self.assertGreater(len(lines), 0)
        for line in lines:
            self.assertRegex(line, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z block \d+$")
        self.assertEqual(engine.download_folder(name), self.folder)

    async def test_stops_with_its_plugin_and_starts_afresh(self):
        engine = self.engine()
        radio = engine.radios[0]
        radio.configure_plugin({"id": "probe", "run": True})
        radio.configure_plugin({"id": "probe", "journal": True})
        await eventually(lambda: (self.journal(radio) or {}).get("file") is not None)
        radio.configure_plugin({"id": "probe", "run": False})
        entry = plugin_entry(radio.plugins_state(), "probe")
        self.assertEqual((entry["journal"], entry["journal_stopped"]), (None, None))
        # An error stops the plugin, and its journal says so.
        radio.configure_plugin({"id": "probe", "run": True, "journal": True})
        with self.assertLogs("radiolack", "WARNING"):
            radio.configure_plugin({"id": "probe", "settings": {"fail": True}})
            # The run's state changes in its thread, its journal on the event loop.
            await eventually(lambda: plugin_entry(radio.plugins_state(), "probe")["journal_stopped"] is not None)
        entry = plugin_entry(radio.plugins_state(), "probe")
        self.assertEqual((entry["state"], entry["journal"], entry["journal_stopped"]),
                         ("stopped", None, {"reason": "plugin", "detail": ""}))

    async def test_refusals_open_nothing(self):
        engine = self.engine()
        radio = engine.radios[0]
        for changes, refusal in (
                ({"id": "probe", "journal": True}, "^Probe does not run: start it to save its journal$"),
                ({"id": "probe", "run": False, "journal": True},
                 "^Probe does not run: start it to save its journal$"),
                ({"id": "probe_channel", "run": True, "journal": True}, "^Channel probe saves no journal$"),
                ({"id": "probe", "run": True, "journal": "yes"},
                 "^a plugin's journal is saved or not: true or false$")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, refusal):
                radio.configure_plugin(changes)
        self.assertEqual(plugin_entry(radio.plugins_state(), "probe")["state"], "off")
        self.assertEqual(plugin_entry(radio.plugins_state(), "probe_channel")["state"], "off")
        radio.configure_plugin({"id": "probe", "journal": False})       # none saved: nothing to stop
        self.assertFalse(self.folder.exists())

    async def test_never_on_the_simulated_band(self):
        engine = self.engine(SimulatedBandSource())
        radio = engine.radios[0]
        with self.assertRaisesRegex(ValueError, "^the simulated band is not recorded$"):
            radio.configure_plugin({"id": "probe", "run": True, "journal": True})
        self.assertEqual(plugin_entry(radio.plugins_state(), "probe")["state"], "off")
        self.assertFalse(self.folder.exists())

    async def test_the_simulated_band_stops_it(self):
        engine = self.engine(sources=SimulatedBandSources())
        radio = engine.radios[0]
        radio.configure_plugin({"id": "probe", "run": True, "journal": True})
        await eventually(lambda: (self.journal(radio) or {}).get("file") is not None)
        with self.assertLogs("radiolack", "WARNING") as logs:
            radio.configure({"kind": "synthetic"})
        entry = plugin_entry(radio.plugins_state(), "probe")
        self.assertEqual((entry["journal"], entry["journal_stopped"]), (None, {"reason": "source", "detail": ""}))
        self.assertIn("probe's saved journal stopped: the simulated band was chosen", logs.output[-1])
        self.assertNotIn(".txt", "".join(logs.output))     # a problem report names no journal

    async def test_stops_when_the_disk_falls_short(self):
        engine = self.engine()
        radio = engine.radios[0]
        radio.configure_plugin({"id": "probe", "run": True, "journal": True})
        await eventually(lambda: (self.journal(radio) or {}).get("file") is not None)
        with mock.patch("radiolack.recordings.MIN_FREE_BYTES", 2 ** 62), self.assertLogs("radiolack", "WARNING"):
            await eventually(lambda: plugin_entry(radio.plugins_state(), "probe")["journal_stopped"] is not None)
        entry = plugin_entry(radio.plugins_state(), "probe")
        self.assertEqual((entry["journal"], entry["journal_stopped"], entry["state"]),
                         (None, {"reason": "space", "detail": ""}, "running"))


if __name__ == "__main__":
    unittest.main()
