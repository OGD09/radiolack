"""The plugins in their radio (radiolack.plugins.host, radio.py, engine.py):
the plugins state, the commands and their refusals, the radio reading for
a plugin without any client, the inputs from a fake source, the results
that the clients follow, and the settings saved with each radio."""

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
from tests.test_engine import FakeSources, ThirdSource, eventually, of_type, waiting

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
            {"id": "probe", "state": "off", "why": None, "settings": PROBE_DEFAULTS, "lost_s": 0.0},
            {"id": "probe_channel", "state": "off", "why": None,
             "settings": {"frequency_hz": 144_907_120.0, "width_hz": 10_000.0}, "lost_s": 0.0},
            {"id": "probe_audio", "state": "off", "why": None, "settings": {}, "lost_s": 0.0},
            {"id": "probe_held", "state": "off", "why": None, "settings": {"label": "one"}, "lost_s": 0.0}]})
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
                ({"id": "probe"}, "^a plugin command names its run or its settings$"),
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

    async def test_saved_settings_that_are_not_valid_keep_their_defaults(self):
        self.directory.mkdir()
        (self.directory / SETTINGS_FILE).write_text(json.dumps({"version": 1, "plugins": {
            "probe": {"every": 1000, "label": "two"}, "gone": {"x": 1}}}), encoding="utf-8")
        with self.assertLogs("radiolack.plugins.core", "WARNING"):
            engine = self.engine()
        self.assertEqual(plugin_entry(engine.radios[0].plugins_state(), "probe")["settings"],
                         {"every": 1, "label": "two", "fail": False})


if __name__ == "__main__":
    unittest.main()
