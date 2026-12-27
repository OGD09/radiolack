"""The plugins in their radio (radiolack.plugins.host, radio.py, engine.py):
the plugins state, the commands and their refusals, the radio reading for
a plugin without any client, the inputs from a fake source, the results
that the clients follow, the settings saved with each radio, and the
receiver reserved for a plugin: what it tunes, what it refuses meanwhile,
and how it comes back."""

from __future__ import annotations

import asyncio
import base64
import dataclasses
import json
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import numpy as np

from radiolack import recordings
from radiolack import pngfile
from radiolack.bandplan import PLAN_FORMAT, BandPlan
from radiolack.demod import FRAME_KIND_AUDIO
from radiolack.engine import Engine, Subscription
from radiolack.plugins import core, ft8plugin
from radiolack.store import SETTINGS_FILE, Store
from tests import probe_plugins
from tests.fakes import FAKE_CENTRE_HZ, FAKE_RATE_HZ, FAKE_TONE_BIN, FakeSource, captured_log
from tests.test_engine import (RECORDINGS_OFF, FakeSources, RecordingCase, SimulatedBandSource,
                               SimulatedBandSources, ThirdSource, eventually, of_type, waiting)
from tests.test_sstv import png_pixels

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
             "frequency_hz": None, "input": "receiver", "channel": None, "channels": None, "from_plan": [], "journal": None,
             "journal_stopped": None, "outputs": [], "refused": 0, "image_problem": None, **RECORDINGS_OFF},
            {"id": "probe_channel", "state": "off", "why": None,
             "settings": {"frequency_hz": 144_907_120.0, "width_hz": 10_000.0}, "lost_s": 0.0,
             "frequency_hz": 144_907_120.0, "input": "channel", "channel": {"width_hz": 10_000.0, "rate_hz": 25_000.0}, "channels": None, "from_plan": [], "journal": None,
             "journal_stopped": None, "outputs": [], "refused": 0, "image_problem": None, **RECORDINGS_OFF},
            {"id": "probe_audio", "state": "off", "why": None, "settings": {}, "lost_s": 0.0, "frequency_hz": None,
             "input": "audio", "channel": None, "channels": None, "from_plan": [], "journal": None,
             "journal_stopped": None, "outputs": [], "refused": 0, "image_problem": None, **RECORDINGS_OFF},
            {"id": "probe_held", "state": "off", "why": None, "settings": {"label": "one"}, "lost_s": 0.0,
             "frequency_hz": None, "input": "receiver", "channel": None, "channels": None, "from_plan": [], "journal": None,
             "journal_stopped": None, "outputs": [], "refused": 0, "image_problem": None, **RECORDINGS_OFF},
            {"id": "probe_reserving", "state": "off", "why": None,
             "settings": {"centre_hz": 1_090_000_000.0, "fail": False}, "lost_s": 0.0,
             "frequency_hz": 1_090_000_000.0, "input": "receiver", "channel": None, "channels": None, "from_plan": [], "journal": None,
             "journal_stopped": None, "outputs": [], "refused": 0, "image_problem": None, **RECORDINGS_OFF}], "holder": None})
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

    async def test_a_plugin_stopped_by_an_error_keeps_its_entities_until_it_starts_again(self):
        self.radio.configure_plugin({"id": "probe", "run": True})
        run = self.radio._plugins._runs["probe"]
        await eventually(lambda: bool(run.results.since(0)[0]))
        with self.assertLogs("radiolack.plugins.core", "ERROR"):
            self.radio.configure_plugin({"id": "probe", "settings": {"fail": True}})
            await eventually(lambda: self.state()["state"] == "stopped")
        later = time.time() + 3600.0
        with mock.patch("radiolack.plugins.host.time.time", lambda: later):
            await asyncio.sleep(INTERVAL_S * 3)
        self.assertEqual([entity["key"] for entity in run.results.since(0)[0]], ["receiver"])

    async def test_a_stopped_plugin_still_decoding_its_block_starts_again_once_it_ends(self):
        probe_plugins.RELEASE.clear()       # "probe_held" decodes its first block until released
        made = len(probe_plugins.MADE)
        self.radio.configure_plugin({"id": "probe_held", "run": True})
        held = self.radio._plugins._runs["probe_held"]
        await eventually(lambda: len(probe_plugins.MADE) > made)
        self.radio.configure_plugin({"id": "probe_held", "run": False})
        with self.assertRaisesRegex(ValueError, "^Held probe has not finished decoding its latest block: "
                                                "it starts once that block ends$"):
            self.radio.configure_plugin({"id": "probe_held", "run": True})
        self.assertEqual(self.state("probe_held")["state"], "off")
        probe_plugins.RELEASE.set()
        self.assertTrue(held.join(5.0))
        self.radio.configure_plugin({"id": "probe_held", "run": True})
        self.assertEqual(self.state("probe_held")["state"], "running")

    async def test_a_follower_behind_loses_no_results(self):
        follower = self.engine.subscribe()
        waiting(follower)
        self.radio.configure_plugin({"id": "probe", "run": True})
        self.radio.configure_plugin({"results": ["probe"]}, follower)

        async def sent_again(times: int) -> None:
            """Wait until results with new messages went to the follower ``times`` times."""
            for _ in range(times):
                sequence = self.radio._plugins._followers[follower]["probe"][1]
                await eventually(lambda: self.radio._plugins._followers[follower]["probe"][1] > sequence)
        # Unread each time, the waiting results merge into one, the first's reset kept.
        await sent_again(10)
        results = of_type(waiting(follower), "plugin_results")
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]["reset"])
        sequences = [message["sequence"] for message in results[0]["messages"]]
        self.assertGreater(len(sequences), 8)
        self.assertEqual(sequences, list(range(sequences[0], sequences[0] + len(sequences))))
        # A stop that waits behind them wins: the client hears the reset.
        await sent_again(1)
        self.radio.configure_plugin({"id": "probe", "run": False})
        [stopped] = of_type(waiting(follower), "plugin_results")
        self.assertEqual((stopped["reset"], stopped["entities"], stopped["messages"]), (True, [], []))

    async def test_the_messages_dropped_by_their_check_come_with_the_results(self):
        follower = self.engine.subscribe()
        self.radio.configure_plugin({"id": "probe", "run": True})
        self.radio.configure_plugin({"results": ["probe"]}, follower)
        await asyncio.sleep(INTERVAL_S * 5)
        for message in of_type(waiting(follower), "plugin_results"):
            self.assertNotIn("dropped", message)
        run = self.radio._plugins._runs["probe"]
        run.results.add(core.Output(dropped=(3, 44)), 1.0)
        await asyncio.sleep(INTERVAL_S * 5)
        self.assertEqual(of_type(waiting(follower), "plugin_results")[-1]["dropped"], {"count": 3, "of": 44})
        # Another client that follows it later has the count at once; the stop takes it away.
        self.radio.configure_plugin({"results": ["probe"]}, other := self.engine.subscribe())
        self.assertEqual(of_type(waiting(other), "plugin_results")[-1]["dropped"], {"count": 3, "of": 44})
        self.radio.configure_plugin({"id": "probe", "run": False})
        self.assertNotIn("dropped", of_type(waiting(other), "plugin_results")[-1])

    def test_the_rows_of_the_image_being_received_that_wait_merge(self):
        client = Subscription({}, frames=4)
        rows = [bytes([row]) * 6 for row in range(5)]      # two pixels a row

        def live(first: int, last: int, key: str = "a") -> dict:
            return {"type": "plugin_live", "id": "imaging", "fields": {"lines": last},
                    "image": {"key": key, "width": 2, "height": 5, "rows": last, "first_row": first,
                              "pixels": base64.b64encode(b"".join(rows[first:last])).decode("ascii")}}
        client.reply(live(0, 2))
        client.reply(live(1, 4))
        client.reply({"type": "error", "command": "plugin", "message": "refused"})
        self.assertEqual(client.get_nowait()["type"], "error")
        merged = client.get_nowait()
        self.assertEqual((merged["fields"], merged["image"]["first_row"], merged["image"]["rows"]),
                         ({"lines": 4}, 0, 4))
        self.assertEqual(base64.b64decode(merged["image"]["pixels"]), b"".join(rows[:4]))
        # A grey one's rows are a third of that; one that grew keeps those that wait.
        for first, last, height in ((0, 2, 3), (1, 4, 6)):
            message = live(0, 1, key="chart")
            message["image"].update(first_row=first, rows=last, height=height, grey=True, pixels=base64.b64encode(
                b"".join(rows[row][:2] for row in range(first, last))).decode("ascii"))
            client.reply(message)
        merged = client.get_nowait()
        self.assertEqual((merged["image"]["first_row"], merged["image"]["height"]), (0, 6))
        self.assertEqual(base64.b64decode(merged["image"]["pixels"]), b"".join(rows[row][:2] for row in range(4)))
        # Another image replaces the one that waits.
        client.reply(live(0, 2))
        client.reply(live(0, 1, key="b"))
        self.assertEqual(client.get_nowait()["image"]["key"], "b")
        with self.assertRaises(asyncio.QueueEmpty):
            client.get_nowait()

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
        stopped = self.radio._plugins._runs["probe"]
        self.radio.configure_plugin({"id": "probe", "run": False})
        await results_where(follower, lambda message: message == {
            "type": "plugin_results", "id": "probe", "reset": True, "entities": [], "messages": []})
        self.assertTrue(stopped.join(5.0))      # one still decoding its block refuses the start
        self.radio.configure_plugin({"id": "probe", "run": True})
        message = await results_where(follower, lambda message: True)
        self.assertTrue(message["reset"])
        if not message["messages"]:     # it may go out before the new run's first block is decoded
            message = await results_where(follower, lambda message: bool(message["messages"]))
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
                ({"id": "probe"}, "^a plugin command names its run, its reserve, its settings, its journal, its "
                                  "channel's recording or its outputs$"),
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
        self.assertEqual(self.state("probe_channel")["why"], "its channel, 146.000 MHz, lies outside the span")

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

    async def test_settings_that_give_no_frequency_leave_it_waiting_and_the_states_whole(self):
        client = self.engine.subscribe()
        waiting(client)
        self.radio.configure_plugin({"id": "probe_reserving", "settings": {"centre_hz": 0.0}})
        self.assertIsNone(self.state_of("probe_reserving")["frequency_hz"])
        self.assertEqual(of_type(waiting(client), "plugins")[0]["holder"], None)
        self.radio.configure_plugin({"id": "probe_reserving", "run": True})     # passive: it waits, saying why
        await eventually(lambda: self.state_of("probe_reserving")["state"] == "waiting")
        self.assertIn("a reservation needs a centre frequency", self.state_of("probe_reserving")["why"])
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
                                  "frequency_hz": 1_090_000_000.0, "input": "receiver", "channel": None, "channels": None, "from_plan": [],
                                  "journal": None, "journal_stopped": None, "outputs": [], "refused": 0, "image_problem": None, **RECORDINGS_OFF})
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


class IsmSource(ReservableSource):
    """A fake receiver that takes the ISM sensors' first reserved rates."""

    RATES_HZ = (FAKE_RATE_HZ, 1_024_000.0, 2_000_000.0)


class AudioReservationTest(unittest.IsolatedAsyncioTestCase):
    """A plugin of the VFO's audio or a channel, the weather fax's, that
    reserves its receiver: it takes its channel while it holds it."""

    async def test_it_takes_its_channel_while_it_holds_the_receiver(self):
        plugin = dataclasses.replace(
            probe_plugins.LISTENING, settings=(dataclasses.replace(probe_plugins.LISTENING.settings[0], default="audio"),
                                               *probe_plugins.LISTENING.settings[1:]), input="audio",
            reserve=lambda settings: core.Reservation(float(settings["frequency_hz"]) + 100e3, (1.024e6,)))
        with mock.patch.object(probe_plugins, "PLUGIN", plugin, create=True):
            source = IsmSource()
            engine = Engine(source, queue_size=4, plugins=("tests.probe_plugins",))
        task = asyncio.ensure_future(engine.run())
        radio = engine.radios[0]
        entry = lambda: plugin_entry(radio.plugins_state(), "probe_listening")
        try:
            radio.configure_plugin({"id": "probe_listening", "run": True, "settings": {"frequency_hz": 433_900_000}})
            self.assertEqual(entry()["settings"]["listen"], "audio")
            radio.configure_plugin({"id": "probe_listening", "reserve": True})
            self.assertEqual((source.centre_hz, entry()["settings"]["listen"]), (434e6, "channel"))
            with self.assertRaisesRegex(ValueError, "release it first"):
                radio.configure_plugin({"id": "probe_listening", "settings": {"listen": "audio"}})
        finally:
            engine.close()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


class ChannelReservationTest(unittest.IsolatedAsyncioTestCase):
    """A plugin of a channel that reserves its receiver, the ISM sensors'
    (plugins.md, What ISM is, Reserved), and AIS's (What AIS is, Reserved)."""

    async def asyncSetUp(self):
        self.source = IsmSource()
        self.engine = Engine(self.source, queue_size=4, plugins=("radiolack.plugins.ism", "radiolack.plugins.ais",
                                                                 "radiolack.plugins.pagers"))
        self.radio = self.engine.radios[0]
        self.task = asyncio.ensure_future(self.engine.run())

    async def asyncTearDown(self):
        self.engine.close()
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    def span(self) -> tuple[float, float]:
        return self.source.centre_hz, self.source.sample_rate_hz

    def ism(self) -> dict:
        return plugin_entry(self.radio.plugins_state(), "ism")

    async def test_a_narrower_filter_takes_the_other_pages_from_every_interface(self):
        # Pagers' Only these addresses, while it waits, its channel outside the span, as once stopped by itself.
        self.enterContext(mock.patch("radiolack.plugins.host.RESULTS_INTERVAL_S", INTERVAL_S))
        followers = [self.engine.subscribe(), self.engine.subscribe()]
        self.radio.configure_plugin({"id": "pagers", "run": True, "settings": {"listen": "channel",
                                                                               "frequency_hz": 868_300_000}})
        for follower in followers:
            self.radio.configure_plugin({"results": ["pagers"]}, follower)
        run = self.radio._plugins._runs["pagers"]

        def page(address: str) -> dict:
            return {"address": address, "message": "TEST", "says": f"{address}, FLEX 1600/2, alphanumeric: TEST"}
        run.results.add(core.Output(
            entities={"1000003": page("1000003"), "FLEX 1200004": page("1200004"), "FLEX 1200005": page("1200005")},
            messages=[page("1000003"), page("1200004, 1200005")]), time.time())
        for follower in followers:
            await results_where(follower, lambda message: len(message["messages"]) == 2)

        def narrow(only: str) -> None:
            self.radio.configure_plugin({"id": "pagers", "settings": {"only": only}})
        narrow("1000003, 1200005")
        for follower in followers:
            left = await results_where(follower, lambda message: message["reset"])
            self.assertEqual([entity["key"] for entity in left["entities"]], ["1000003", "FLEX 1200005"])
            self.assertEqual([each["fields"]["says"] for each in left["messages"]],
                             ["1000003, FLEX 1600/2, alphanumeric: TEST", "1200005, FLEX 1600/2, alphanumeric: TEST"])
        # Widened, or emptied, it takes nothing away, and what comes next adds to what is shown.
        narrow("1000003, 1200000-1200009")
        narrow("")
        run.results.add(core.Output(messages=[page("1000014")]), time.time())
        for follower in followers:
            more = await results_where(follower, lambda message: message["messages"])
            self.assertEqual((more["reset"], [each["fields"]["address"] for each in more["messages"]]),
                             (False, ["1000014"]))
        run.stop()
        run._set_state("stopped", "OSError")
        narrow("1000014")
        left = await results_where(followers[0], lambda message: message["reset"])
        self.assertEqual(([entity["key"] for entity in left["entities"]],
                          [each["fields"]["address"] for each in left["messages"]]), ([], ["1000014"]))
        # One that opens the tab later has what is left alone.
        self.radio.configure_plugin({"results": ["pagers"]}, late := self.engine.subscribe())
        self.assertEqual([each["fields"]["address"] for each in of_type(waiting(late), "plugin_results")[-1]["messages"]],
                         ["1000014"])

    async def test_the_pages_taken_away_leave_a_client_behind_and_touch_no_other_plugin(self):
        self.enterContext(mock.patch("radiolack.plugins.host.RESULTS_INTERVAL_S", INTERVAL_S))
        behind = self.engine.subscribe()
        self.engine.configure_entity_names({"plugin": "pagers", "key": "1000014", "name": "Test pager"})
        for plugin_id in ("pagers", "ais"):
            self.radio.configure_plugin({"id": plugin_id, "run": True})
        self.radio.configure_plugin({"results": ["pagers", "ais"]}, behind)
        runs = self.radio._plugins._runs

        def add(plugin_id: str, address: str) -> None:
            fields = {"address": address, "says": f"{address}, POCSAG 1200, function 3, alphanumeric: TEST"}
            runs[plugin_id].results.add(core.Output(entities={address: fields}, messages=[fields]), time.time())
        for plugin_id in ("pagers", "ais"):
            add(plugin_id, "1000003")
            add(plugin_id, "1000014")
        await results_where(behind, lambda message: message["id"] == "ais" and len(message["messages"]) == 2)
        waiting(behind)
        # Unread: a page that waits to go out, the filter, then a page kept, merge into what is left.
        add("pagers", "1000014")
        add("ais", "1000014")
        await asyncio.sleep(INTERVAL_S * 4)
        self.radio.configure_plugin({"id": "pagers", "settings": {"only": "1000003"}})
        await asyncio.sleep(INTERVAL_S * 4)
        add("pagers", "1000003")
        await asyncio.sleep(INTERVAL_S * 4)
        messages = waiting(behind)
        merged = {message["id"]: message for message in of_type(messages, "plugin_results")}
        self.assertTrue(merged["pagers"]["reset"])
        self.assertEqual([entity["key"] for entity in merged["pagers"]["entities"]], ["1000003"])
        self.assertEqual([each["fields"]["address"] for each in merged["pagers"]["messages"]], ["1000003"] * 2)
        self.assertEqual((merged["ais"]["reset"], [entity["key"] for entity in merged["ais"]["entities"]],
                          [each["fields"]["address"] for each in merged["ais"]["messages"]]),
                         (False, ["1000003", "1000014"], ["1000014"]))
        # The name given to an address no longer shown stays, for when it comes back.
        self.assertEqual(list(self.engine.entity_names.values()), ["Test pager"])

    async def test_reserved_on_its_channel_it_follows_the_band_plan_and_comes_back(self):
        self.engine.configure_band_plan({"plan": "europe"})
        self.radio.configure_plugin({"id": "ism", "reserve": True})
        self.assertEqual(self.span(), (434_120_000.0, 1_024_000.0))
        self.assertEqual(self.source.min_bandwidth_hz, 620_000.0)
        self.assertEqual((self.radio.plugins_state()["holder"], self.ism()["frequency_hz"]), ("ism", 433_920_000.0))
        # Centred 200 kHz above its channel, its DC line off the sensors' frequency (ISM-04). Its own settings
        # move it in place: the meters' width, at a rate that keeps its edges off the span's.
        self.radio.configure_plugin({"id": "ism", "settings": {"width": "1000"}})
        self.assertEqual((self.span(), self.source.min_bandwidth_hz), ((434_120_000.0, 2_000_000.0), 1_280_000.0))
        self.radio.configure_plugin({"id": "ism", "settings": {"width": "250"}})
        self.assertEqual((self.span(), self.source.min_bandwidth_hz), ((434_120_000.0, 1_024_000.0), 620_000.0))
        # The band plan's frequency, which it follows, moves the receiver too.
        self.engine.configure_band_plan({"plan": "americas"})
        self.assertEqual(self.span(), (915_200_000.0, 1_024_000.0))
        # A plan that gives none leaves the receiver where it is, the plugin waiting, saying why.
        with self.assertLogs("radiolack.plugins.host", "INFO") as logs:
            self.engine.configure_band_plan({"plan": "asia-pacific"})
        self.assertIn("its Frequency is not set", logs.output[0])
        self.assertEqual(self.span(), (915_200_000.0, 1_024_000.0))
        self.assertEqual(self.radio.plugins_state()["holder"], "ism")
        # Meanwhile a box changes as ever, and a plan that gives one moves it again.
        self.radio.configure_plugin({"id": "ism", "settings": {"protocol_keeloq": False}})
        self.assertFalse(self.ism()["settings"]["protocol_keeloq"])
        self.engine.configure_band_plan({"plan": "europe"})
        self.assertEqual(self.span(), (434_120_000.0, 1_024_000.0))
        # A Frequency typed moves it; the plan's again, its default, moves it back.
        self.radio.configure_plugin({"id": "ism", "settings": {"frequency_hz": 868_300_000}})
        self.assertEqual(self.span(), (868_500_000.0, 1_024_000.0))
        self.radio.configure_plugin({"id": "ism", "settings": {"frequency_hz": 0}})
        self.assertEqual(self.span(), (434_120_000.0, 1_024_000.0))
        # Released, the receiver comes back and the plugin runs on.
        self.radio.configure_plugin({"id": "ism", "reserve": False})
        self.assertEqual(self.span(), (FAKE_CENTRE_HZ, FAKE_RATE_HZ))
        self.assertIn(self.ism()["state"], ("running", "waiting"))
        # Without a frequency, the reservation is refused, saying why, changing nothing.
        self.engine.configure_band_plan({"plan": "asia-pacific"})
        with self.assertRaisesRegex(ValueError, "its Frequency is not set"):
            self.radio.configure_plugin({"id": "ism", "reserve": True})
        self.assertEqual((self.span(), self.radio.plugins_state()["holder"]), ((FAKE_CENTRE_HZ, FAKE_RATE_HZ), None))

    async def test_given_at_start_it_reserves(self):
        self.engine.configure_band_plan({"plan": "europe"})
        self.radio.start_given_plugin("ism")
        self.assertEqual((self.radio.plugins_state()["holder"], self.span()), ("ism", (434_120_000.0, 1_024_000.0)))

    async def test_ais_given_at_start_reserves_above_its_channel(self):
        self.engine.configure_band_plan({"plan": "americas"})       # its band is the same in the four plans
        self.radio.start_given_plugin("ais")
        self.assertEqual((self.radio.plugins_state()["holder"], self.span()), ("ais", (162_256_000.0, 1_024_000.0)))
        self.assertEqual(plugin_entry(self.radio.plugins_state(), "ais")["input"], "channel")

    async def test_the_pagers_reserved_take_their_channel_whatever_listen_said(self):
        # The pagers listen to the VFO by default; reserved (plugins.md, Where Pagers stands, pull request 4), the
        # receiver is tuned for their channel, which they take while they hold it: Listen goes to "Its channel".
        pagers = lambda: plugin_entry(self.radio.plugins_state(), "pagers")
        self.assertEqual((pagers()["settings"]["listen"], pagers()["input"]), ("vfo", "vfo"))
        self.radio.configure_plugin({"id": "pagers", "settings": {"frequency_hz": 439_987_500}})
        self.radio.start_given_plugin("pagers")
        self.assertEqual((self.radio.plugins_state()["holder"], self.span()), ("pagers", (440_243_500.0, 1_024_000.0)))
        self.assertEqual((pagers()["settings"]["listen"], pagers()["input"]), ("channel", "channel"))
        # While they hold it, the VFO's channel is refused, saying why, changing nothing.
        with self.assertRaisesRegex(ValueError, "^Pagers decodes its channel while it holds the receiver: "
                                                "release it first$"):
            self.radio.configure_plugin({"id": "pagers", "settings": {"listen": "vfo"}})
        self.assertEqual(pagers()["settings"]["listen"], "channel")
        # Released, they run on on their channel, and the VFO's may be chosen again.
        self.radio.configure_plugin({"id": "pagers", "reserve": False})
        self.radio.configure_plugin({"id": "pagers", "settings": {"listen": "vfo"}})
        self.assertEqual((pagers()["input"], pagers()["frequency_hz"], pagers()["channel"]), ("vfo", None, None))

    async def test_a_receiver_learnt_once_reserved_keeps_the_frequency_that_the_band_plan_gives(self):
        self.engine.configure_band_plan({"plan": "europe"})
        for plugin_id, span in (("ism", (434_120_000.0, 1_024_000.0)), ("ais", (162_256_000.0, 1_024_000.0))):
            with self.subTest(plugin=plugin_id):
                self.radio.start_given_plugin(plugin_id)
                serial = f"test:{plugin_id}"
                self.engine.receivers[serial] = {"source": {"centre_hz": 146e6, "gain_db": 30.0},
                                                 "demod": {"frequency_hz": 146.1e6, "mode": "AM"}}
                self.source.learn(serial)
                self.assertEqual((self.radio.plugins_state()["holder"], self.span()), (plugin_id, span))
                self.radio.configure_plugin({"id": plugin_id, "run": False})


class LoraReservationTest(unittest.IsolatedAsyncioTestCase):
    """A plugin of several channels whose reservation follows the band
    plan's frequencies, LoRa's (plugins.md, Where LoRa stands, pull
    request 6)."""

    HOME = (FAKE_CENTRE_HZ, FAKE_RATE_HZ)
    EUROPE = (434_020_000.0, 1_024_000.0)       # 50 kHz above 433.900 MHz's channel
    AMERICAS = (433_895_000.0, 1_024_000.0)     # above 433.775 MHz's

    async def asyncSetUp(self):
        self.source = IsmSource()
        self.engine = Engine(self.source, queue_size=4, plugins=("radiolack.plugins.lora", "radiolack.plugins.ism"))
        self.engine.configure_band_plan({"plan": "europe"})
        self.radio = self.engine.radios[0]
        self.home_vfo_hz = self.radio.demod_state()["frequency_hz"]
        self.task = asyncio.ensure_future(self.engine.run())

    async def asyncTearDown(self):
        self.engine.close()
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    def span(self) -> tuple[float, float]:
        return self.source.centre_hz, self.source.sample_rate_hz

    def lora(self) -> dict:
        return plugin_entry(self.radio.plugins_state(), "lora")

    def change(self, **changes: object) -> None:
        self.radio.configure_plugin({"id": "lora", **changes})

    def assert_home(self) -> None:
        self.assertEqual((self.span(), self.source.min_bandwidth_hz), (self.HOME, 0.0))
        self.assertEqual(self.radio.demod_state()["frequency_hz"], self.home_vfo_hz)

    async def test_reserved_it_moves_with_its_settings_and_the_band_plan_and_comes_back(self):
        self.change(reserve=True)
        self.assertEqual((self.span(), self.radio.plugins_state()["holder"]), (self.EUROPE, "lora"))
        state = self.lora()
        self.assertEqual((state["state"], state["frequency_hz"], state["hop"]), ("running", None, None))
        self.assertEqual(state["reservation"], {"label": "433 MHz", "frequencies_hz": [433_775_000, 433_900_000],
                                                "why": None, "offered": {"band": [
                                                    "automatic", "433", "440", "865", "868", "918", "923"]}})
        # Its Band moves the receiver in place; a band of the plan in use alone, or it stays, saying why.
        self.change(settings={"band": "440"})
        self.assertEqual((self.span(), self.lora()["reservation"]["label"]), ((440_032_500.0, 1_024_000.0), "440 MHz"))
        self.change(settings={"band": "automatic"})
        with self.assertRaisesRegex(ValueError, "no channel to decode: tick a format"):
            self.change(settings={"lora_aprs": False})
        self.assertEqual((self.span(), self.lora()["settings"]["lora_aprs"]), (self.EUROPE, True))
        # Another plan's frequencies move it too, and back.
        self.engine.configure_band_plan({"plan": "americas"})
        self.assertEqual((self.span(), self.lora()["reservation"]["frequencies_hz"]), (self.AMERICAS, [433_775_000]))
        self.assertEqual(self.lora()["reservation"]["offered"],
                         {"band": ["automatic", "433", "868", "903", "907", "912", "918", "920", "923"]})
        self.engine.configure_band_plan({"plan": "europe"})
        self.assertEqual(self.span(), self.EUROPE)
        # A plan without the band chosen leaves the receiver where it is, and the state says where.
        self.change(settings={"band": "440"})
        with self.assertLogs("radiolack.plugins.host", "INFO") as logs:
            self.engine.configure_band_plan({"plan": "americas"})
        self.assertIn("LoRa keeps the receiver where it was: LoRa cannot reserve the receiver: no channel to decode at "
                      "440 MHz", logs.output[0])
        self.assertEqual((self.span()[0], self.lora()["reservation"]["label"]), (440_032_500.0, "440 MHz"))
        # Released, the receiver and the VFO come back, the plugin running on; Start says why it cannot reserve now.
        self.change(reserve=False)
        self.assert_home()
        self.assertIn(self.lora()["state"], ("running", "waiting"))
        self.assertEqual(self.lora()["reservation"]["why"],
                         "no channel to decode at 440 MHz: choose another Band in its settings")

    async def test_reserved_it_decodes_first_what_the_receiver_was_tuned_for(self):
        # The band below's last channels lie within the span too, and come first in the plan.
        self.engine.configure_band_plan({"plan": "americas"})
        self.change(settings={"lora_aprs": False, "lorawan": True, "band": "907"})

        def channels() -> list[float]:
            return [each["frequency_hz"] for each in self.lora()["channels"]]
        planned = channels()
        self.change(reserve=True)
        held = self.lora()["reservation"]["frequencies_hz"]
        self.assertEqual(held, [905_500_000, 905_700_000, 905_900_000, 906_100_000])
        self.assertEqual((channels()[:4], sorted(channels())), (held, sorted(planned)))
        self.assertLess(planned.index(905_300_000), planned.index(905_500_000))
        self.change(reserve=False)
        self.assertEqual(channels(), planned)

    async def test_a_refusal_or_its_stop_leaves_the_receiver_as_it_was(self):
        self.change(settings={"band": "440"})
        self.engine.configure_band_plan({"plan": "asia-pacific"})
        with self.assertRaisesRegex(ValueError, "no channel to decode at 440 MHz"):
            self.change(reserve=True)
        self.assertEqual((self.radio.plugins_state()["holder"], self.lora()["state"]), (None, "off"))
        self.assert_home()
        self.change(settings={"band": "automatic"})
        self.source.RATES_HZ = (FAKE_RATE_HZ,)      # a receiver that takes none of its rates
        with self.assertRaisesRegex(ValueError, "LoRa cannot reserve the receiver"):
            self.change(reserve=True)
        self.assertIsNone(self.radio.plugins_state()["holder"])
        self.assert_home()
        del self.source.RATES_HZ
        self.change(reserve=True)
        self.assertEqual(self.span(), self.AMERICAS)
        self.change(run=False)
        self.assertIsNone(self.radio.plugins_state()["holder"])
        self.assert_home()

    async def test_a_pass_takes_its_receiver_and_gives_it_back(self):
        self.change(reserve=True)
        self.radio._plugins.suspend("a pass")
        self.assertEqual((self.radio.plugins_state()["holder"], self.radio._plugins.suspended), (None, "lora"))
        self.engine.configure_band_plan({"plan": "americas"})       # meanwhile
        self.radio._plugins.resume()
        self.assertEqual((self.radio.plugins_state()["holder"], self.span()), ("lora", self.AMERICAS))
        self.change(reserve=False)
        self.assert_home()

    async def test_given_at_start_it_decodes_the_span_as_it_is(self):
        self.radio.start_given_plugin("lora")
        self.assertIsNone(self.radio.plugins_state()["holder"])
        self.assertIn(self.lora()["state"], ("running", "waiting"))
        self.assert_home()

    async def test_a_receiver_learnt_once_reserved_stays_reserved(self):
        self.change(reserve=True)
        self.engine.receivers["test:lora"] = {"source": {"centre_hz": 146e6, "gain_db": 30.0},
                                              "demod": {"frequency_hz": 146.1e6, "mode": "AM"}}
        self.source.learn("test:lora")
        self.assertEqual((self.radio.plugins_state()["holder"], self.span()), ("lora", self.EUROPE))


def channels_plan(*spots: tuple[int, str]) -> BandPlan:
    """A band plan whose known frequencies ``spots``, each its frequency
    and name, name the probe that takes several channels."""
    return BandPlan.parse({"format": PLAN_FORMAT, "name": "Channels", "wfm_deemphasis_us": 50, "bands": [],
                           "channels": [], "spots": [{"f": frequency_hz, "name": name, "type": "t",
                                                      "decoder": "probe_channels"} for frequency_hz, name in spots]})


class SeveralChannelsTest(unittest.IsolatedAsyncioTestCase):
    """A plugin that takes several channels (core.py, "channels"), as FT8
    and WSPR's dial frequencies: the band plan's known frequencies that
    name it, in the plugins state and as it runs, its receiver reserved,
    and its channels never recorded."""

    async def asyncSetUp(self):
        self.enterContext(mock.patch("radiolack.plugins.host.RESULTS_INTERVAL_S", INTERVAL_S))
        self.source = ReservableSource()
        self.engine = Engine(self.source, queue_size=4, plugins=("tests.probe_plugins:CHANNELS",))
        self.near_hz = round(FAKE_TONE_HZ) - 2_000
        self.engine.plan = channels_plan((self.near_hz, "A"), (round(FAKE_CENTRE_HZ) + 10_000_000, "B"))
        self.radio = self.engine.radios[0]
        self.task = asyncio.ensure_future(self.engine.run())

    async def asyncTearDown(self):
        self.engine.close()
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    def state(self) -> dict:
        return plugin_entry(self.radio.plugins_state(), "probe_channels")

    async def test_its_channels_come_from_the_band_plan_and_follow_it(self):
        state = self.state()
        self.assertEqual(state["channels"], [
            {"frequency_hz": float(self.near_hz), "width_hz": 10_000.0, "rate_hz": 25_000.0, "label": "A",
             "cost": 1.0},
            {"frequency_hz": FAKE_CENTRE_HZ + 10_000_000, "width_hz": 10_000.0, "rate_hz": 25_000.0, "label": "B",
             "cost": 1.0}])
        self.assertEqual((state["input"], state["channel"], state["frequency_hz"]), ("channels", None, 14_100_000.0))
        self.radio.configure_plugin({"id": "probe_channels", "run": True})
        run = self.radio._plugins._runs["probe_channels"]
        await eventually(lambda: [entity["key"] for entity in run.results.since(0)[0]] == ["A"])
        [found] = run.results.since(0)[0]
        self.assertAlmostEqual(found["fields"]["strongest_hz"], FAKE_TONE_HZ, delta=20.0)
        # Another plan, which names none of them: the plugin waits, saying why.
        self.engine.configure_band_plan({"plan": "americas"})
        self.assertEqual(self.state()["channels"], [])
        await eventually(lambda: self.state()["why"] == "the band plan names none of its channels")
        # The VFO's channel instead: no channels then.
        self.radio.configure_plugin({"id": "probe_channels", "settings": {"listen": "vfo"}})
        self.assertIsNone(self.state()["channels"])

    async def test_reserved_it_takes_its_channels_and_none_is_recorded(self):
        centre_hz = FAKE_CENTRE_HZ + 300_000.0
        self.radio.configure_plugin({"id": "probe_channels", "settings": {"listen": "vfo", "centre_hz": centre_hz}})
        self.radio.configure_plugin({"id": "probe_channels", "reserve": True})
        self.assertEqual((self.source.centre_hz, self.source.sample_rate_hz),
                         (centre_hz, probe_plugins.RESERVED_RATES_HZ[1]))
        state = self.state()
        self.assertEqual((self.radio.plugins_state()["holder"], state["settings"]["listen"], state["input"],
                          state["frequency_hz"]), ("probe_channels", "channels", "channels", centre_hz))
        with self.assertRaisesRegex(ValueError, "^Channels probe takes several channels: none is recorded alone$"):
            self.radio.configure_plugin({"id": "probe_channels", "channel_iq": True})
        self.assertIsNone(self.state()["channel_iq"])


class HoppingReservationTest(unittest.IsolatedAsyncioTestCase):
    """A plugin whose reservation follows the clock (core.py's
    ``Plugin.hops``, FT8 and WSPR's band hopping), on the hopping probe's
    own clock."""

    async def asyncSetUp(self):
        self.enterContext(mock.patch("radiolack.plugins.host.RESULTS_INTERVAL_S", INTERVAL_S))
        self.enterContext(mock.patch.object(probe_plugins, "HOP_AT", [0]))
        self.source = ReservableSource()
        self.engine = Engine(self.source, queue_size=4,
                             plugins=probe_plugins.NAMES + ("tests.probe_plugins:HOPPING",))
        self.radio = self.engine.radios[0]
        self.task = asyncio.ensure_future(self.engine.run())

    async def asyncTearDown(self):
        self.engine.close()
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    def hop(self) -> dict:
        return plugin_entry(self.radio.plugins_state(), "probe_hopping")["hop"]

    def hop_to(self, at: int) -> None:
        probe_plugins.HOP_AT[0] = at

    async def ticks(self) -> None:
        """Long enough for several of the host's ticks."""
        await asyncio.sleep(INTERVAL_S * 6)

    async def test_the_reserved_receiver_moves_in_place_as_its_clock_moves_and_comes_back_home(self):
        self.radio.configure_plugin({"id": "probe_hopping", "reserve": True})
        self.assertEqual(self.source.centre_hz, probe_plugins.HOPS[0].centre_hz)
        self.assertEqual({key: self.hop()[key] for key in ("band", "next", "skipped", "why", "reserve_why")},
                         {"band": "first", "next": "second", "skipped": None, "why": None, "reserve_why": None})
        self.hop_to(1)
        await eventually(lambda: self.source.centre_hz == probe_plugins.HOPS[1].centre_hz)
        self.assertEqual((self.radio.plugins_state()["holder"], self.hop()["band"]), ("probe_hopping", "second"))
        # Released, it comes back where the reservation found it, and hops no more.
        self.radio.configure_plugin({"id": "probe_hopping", "reserve": False})
        self.assertEqual((self.source.centre_hz, self.source.sample_rate_hz), (FAKE_CENTRE_HZ, FAKE_RATE_HZ))
        self.hop_to(0)
        await self.ticks()
        self.assertEqual(self.source.centre_hz, FAKE_CENTRE_HZ)
        self.assertIsNone(self.hop()["band"])

    async def test_a_hop_that_the_receiver_refuses_is_skipped_and_said_the_receiver_staying(self):
        self.radio.configure_plugin({"id": "probe_hopping", "reserve": True})
        self.hop_to(2)
        await eventually(lambda: self.hop()["skipped"] == "beyond")
        self.assertEqual(self.source.centre_hz, probe_plugins.HOPS[0].centre_hz)
        self.assertEqual(self.hop()["band"], "first")
        self.assertFalse(self.hop()["why"].startswith("Hopping probe cannot reserve"))
        self.hop_to(1)
        await eventually(lambda: self.source.centre_hz == probe_plugins.HOPS[1].centre_hz)
        self.assertEqual((self.hop()["band"], self.hop()["skipped"], self.hop()["why"]), ("second", None, None))

    async def test_without_a_reservation_it_moves_nothing_and_its_state_says_why_it_reserves_none(self):
        self.radio.configure_plugin({"id": "probe_hopping", "run": True})
        self.hop_to(1)
        await self.ticks()
        self.assertEqual(self.source.centre_hz, FAKE_CENTRE_HZ)
        self.assertEqual((self.hop()["band"], self.hop()["reserve_why"]), (None, None))
        self.radio.configure_plugin({"id": "probe_hopping", "settings": {"hop": False}})
        self.assertEqual(self.hop()["reserve_why"], "tick Hop first")
        with self.assertRaisesRegex(ValueError, "tick Hop first"):
            self.radio.configure_plugin({"id": "probe_hopping", "reserve": True})
        self.assertIsNone(self.radio.plugins_state()["holder"])
        self.assertIsNone(plugin_entry(self.radio.plugins_state(), "probe_reserving")["hop"])

    async def test_a_pass_that_suspends_it_stops_its_hops_and_it_takes_the_current_one_back(self):
        self.radio.configure_plugin({"id": "probe_hopping", "reserve": True})
        self.radio._plugins.suspend("a pass takes the receiver")
        self.hop_to(1)
        await self.ticks()
        self.assertEqual(self.source.centre_hz, probe_plugins.HOPS[0].centre_hz)
        self.radio._plugins.resume()
        self.assertEqual(self.source.centre_hz, probe_plugins.HOPS[1].centre_hz)
        self.assertEqual(self.hop()["band"], "second")

    async def test_a_scan_or_a_calibration_does_not_start_while_it_holds_the_receiver(self):
        self.radio.configure_plugin({"id": "probe_hopping", "reserve": True})
        with self.assertRaisesRegex(ValueError, "reserved for Hopping probe"):
            self.radio.calibrate({"action": "start"})
        self.hop_to(1)
        await eventually(lambda: self.source.centre_hz == probe_plugins.HOPS[1].centre_hz)


class Ft8HoppingTest(unittest.IsolatedAsyncioTestCase):
    """FT8 and WSPR's band hopping on a receiver from 24 MHz up: Reserved
    and ``--decode ft8`` (plugins.md, Where FT8 and WSPR stands, pull
    request 7)."""

    async def asyncSetUp(self):
        self.source = IsmSource()
        self.engine = Engine(self.source, queue_size=4, plugins=("radiolack.plugins.ft8plugin",))
        self.radio = self.engine.radios[0]
        self.task = asyncio.ensure_future(self.engine.run())

    async def asyncTearDown(self):
        self.engine.close()
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    def ft8(self) -> dict:
        return plugin_entry(self.radio.plugins_state(), "ft8")

    async def test_reserved_is_refused_while_it_does_not_hop_and_given_at_start_it_runs_on_its_channels(self):
        with self.assertRaisesRegex(ValueError, "^FT8, FT4 and WSPR cannot reserve the receiver: "
                                                "tick Follow WSPR's band hopping first$"):
            self.radio.configure_plugin({"id": "ft8", "reserve": True})
        self.assertEqual(self.ft8()["hop"]["reserve_why"], "tick Follow WSPR's band hopping first")
        self.radio.start_given_plugin("ft8")
        self.assertEqual((self.radio.plugins_state()["holder"], self.source.centre_hz), (None, FAKE_CENTRE_HZ))
        self.assertIn(self.ft8()["state"], ("running", "waiting"))

    async def test_given_at_start_while_it_hops_it_reserves_the_band_of_the_time(self):
        alone = {setting.key: setting.key == "hop_10m" for setting in ft8plugin.BAND_SETTINGS}
        self.radio.configure_plugin({"id": "ft8", "settings": {"hopping": True, **alone}})
        self.radio.start_given_plugin("ft8")
        self.assertEqual((self.radio.plugins_state()["holder"], self.source.centre_hz, self.source.sample_rate_hz),
                         ("ft8", 28_124_600 - ft8plugin.RESERVED_OFFSET_HZ, 1_024_000.0))
        hop = self.ft8()["hop"]
        self.assertEqual((hop["band"], hop["next"], hop["skipped"], hop["reserve_why"]), ("10 m", None, None, None))
        self.assertEqual(self.ft8()["input"], "channels")

    async def test_reserved_its_hopping_or_last_band_is_not_unticked_before_the_receiver_is_released(self):
        alone = {setting.key: setting.key == "hop_10m" for setting in ft8plugin.BAND_SETTINGS}
        self.radio.configure_plugin({"id": "ft8", "reserve": True, "settings": {"hopping": True, **alone}})
        centre_hz = self.source.centre_hz
        for unticked in ({"hopping": False}, {"hop_10m": False}):
            with self.assertRaisesRegex(ValueError, "^the receiver is reserved for FT8, FT4 and WSPR's band hopping: "
                                                    "release it first$"):
                self.radio.configure_plugin({"id": "ft8", "settings": unticked})
        settings = self.ft8()["settings"]
        self.assertEqual((settings["hopping"], settings["hop_10m"]), (True, True))
        self.assertEqual((self.radio.plugins_state()["holder"], self.source.centre_hz), ("ft8", centre_hz))
        # Released, by the same change or before it, both are the user's.
        self.radio.configure_plugin({"id": "ft8", "reserve": False, "settings": {"hopping": False}})
        self.radio.configure_plugin({"id": "ft8", "settings": {"hop_10m": False}})
        settings = self.ft8()["settings"]
        self.assertEqual((settings["hopping"], settings["hop_10m"]), (False, False))
        self.assertIsNone(self.radio.plugins_state()["holder"])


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

    async def test_what_goes_wrong_with_it_is_reported_unless_its_plugin_works_at_the_satellites_passes(self):
        for unreported in (False, True):
            plugin = dataclasses.replace(probe_plugins.PLUGIN, unreported=unreported)
            with self.subTest(unreported=unreported), mock.patch.object(probe_plugins, "PLUGIN", plugin), \
                    mock.patch.object(recordings.JournalRecording, "_consume", side_effect=RuntimeError("a test")), \
                    captured_log() as log:
                radio = self.engine().radios[0]
                radio.configure_plugin({"id": "probe", "run": True, "journal": True})
                await eventually(lambda: plugin_entry(radio.plugins_state(), "probe")["journal_stopped"] is not None)
                self.assertEqual(log.output, ["the recording stopped on an error",
                                              "probe's saved journal stopped: a disk error "
                                              "(an unexpected error, which Radiolack's error output gives)"])
                self.assertEqual(log.left_out, log.output if unreported else [])


class ImageTest(RecordingCase):
    """A plugin's images: what it shows sent a few times a second to the
    clients that follow it, each receiving the rows it lacks; the images
    that ended in its results, each sent as a PNG to the client that asks
    and saved into the recordings folder by any client, or each as it ends
    while its setting is on; never on the simulated band, and a disk short
    of space said in the plugins state, naming no file."""

    def engine(self, *args, **options):
        self.enterContext(mock.patch("radiolack.plugins.host.RESULTS_INTERVAL_S", INTERVAL_S))
        self.enterContext(mock.patch("radiolack.plugins.host.LIVE_INTERVAL_S", INTERVAL_S))
        return super().engine(*args, plugins=(*probe_plugins.NAMES, "tests.probe_plugins:IMAGING"), **options)

    @staticmethod
    async def message_of(subscription: Subscription, kind: str, wanted: Callable[[dict], bool] = lambda _: True,
                         timeout: float = 5.0) -> dict:
        async def find() -> dict:
            while True:
                message = await subscription.get()
                if message is None:
                    raise AssertionError("the engine stopped")
                if isinstance(message, dict) and message["type"] == kind and wanted(message):
                    return message
        return await asyncio.wait_for(find(), timeout)

    async def test_the_image_being_received_comes_row_by_row(self):
        engine = self.engine()
        radio, follower = engine.radios[0], engine.subscribe()
        radio.configure_plugin({"id": "probe_imaging", "run": True})
        radio.configure_plugin({"results": ["probe_imaging"]}, follower)
        rows: dict[str, bytearray] = {}
        heard: dict[str, int] = {}
        # Until an image comes in several messages up to its last row before it ends.
        row_bytes = probe_plugins.IMAGE_WIDTH * 3
        while not any(len(kept) == (probe_plugins.IMAGE_ROWS - 1) * row_bytes and heard[key] > 1
                      for key, kept in rows.items()):
            live = await self.message_of(follower, "plugin_live", lambda message: message["image"] is not None)
            image = live["image"]
            self.assertEqual((image["width"], image["height"]), (probe_plugins.IMAGE_WIDTH, probe_plugins.IMAGE_ROWS))
            kept = rows.setdefault(image["key"], bytearray())
            heard[image["key"]] = heard.get(image["key"], 0) + 1
            # Each message the rows that this client lacks, from the first it lacks.
            self.assertLessEqual(image["first_row"], len(kept) // row_bytes)
            del kept[image["first_row"] * row_bytes:]
            kept += base64.b64decode(image["pixels"])
            self.assertEqual(len(kept), image["rows"] * row_bytes)
            self.assertEqual(set(kept), {int(image["key"]) % 256})
        # Following nothing more: nothing more.
        radio.configure_plugin({"results": []}, follower)
        waiting(follower)
        await asyncio.sleep(4 * INTERVAL_S)
        self.assertEqual(of_type(waiting(follower), "plugin_live"), [])

    async def test_an_image_joined_late_comes_in_parts_though_nothing_more_happens(self):
        engine = self.engine()
        radio, follower = engine.radios[0], engine.subscribe()
        radio.configure_plugin({"id": "probe_imaging", "run": True})
        run = radio._plugins._runs["probe_imaging"]
        run.stop()
        rows = np.random.default_rng(6).integers(0, 256, (300, 1810), np.uint8)
        self.assertTrue(run.join(5.0))
        run.results.add(core.Output(live=core.Live({}, core.Picture("chart", 1.0, "Chart", rows, 400))), 1.0)
        waiting(follower)
        radio.configure_plugin({"results": ["probe_imaging"]}, follower)
        received = bytearray()
        while len(received) < rows.size:
            image = (await self.message_of(follower, "plugin_live", lambda message: message["image"] is not None))["image"]
            del received[image["first_row"] * 1810:]
            received += base64.b64decode(image["pixels"])
        self.assertEqual(bytes(received), rows.tobytes())
        # Whole, nothing more comes.
        await asyncio.sleep(4 * INTERVAL_S)
        self.assertEqual(of_type(waiting(follower), "plugin_live"), [])

    async def test_a_client_asks_for_an_image_and_saves_it(self):
        engine = self.engine()
        radio, follower, other = engine.radios[0], engine.subscribe(), engine.subscribe()
        radio.configure_plugin({"id": "probe_imaging", "run": True})
        radio.configure_plugin({"results": ["probe_imaging"]}, follower)
        results = await results_where(follower, lambda message: len(message.get("images", [])) >= 1)
        image = results["images"][0]
        self.assertEqual((image["number"], image["label"], image["width"], image["height"], image["saved"]),
                         (1, "Probe 1", probe_plugins.IMAGE_WIDTH, probe_plugins.IMAGE_ROWS, False))
        self.assertEqual(image["fields"], {"number": 1, "rows": probe_plugins.IMAGE_ROWS})
        radio.configure_plugin({"id": "probe_imaging", "image": 1}, other)
        sent = await self.message_of(other, "plugin_image")
        data = base64.b64decode(sent["data"])
        self.assertEqual((sent["id"], sent["number"], len(data)), ("probe_imaging", 1, image["bytes"]))
        self.assertEqual(png_pixels(data), (probe_plugins.IMAGE_WIDTH, probe_plugins.IMAGE_ROWS,
                                            bytes([1]) * (probe_plugins.IMAGE_WIDTH * probe_plugins.IMAGE_ROWS * 3)))
        # Its one view, named as it is, the empty name (Meteor-M's views, 2026-12-19); another refused.
        radio.configure_plugin({"id": "probe_imaging", "image": 1, "view": ""}, other)
        sent = await self.message_of(other, "plugin_image")
        self.assertEqual((sent["view"], base64.b64decode(sent["data"])), ("", data))
        for changes, refusal in (({"id": "probe_imaging", "image": 1, "view": "ch1"},
                                  "^that image of Imaging probe has no such view$"),
                                 ({"id": "probe_imaging", "image": 1, "view": "mesh"},
                                  "^that image of Imaging probe has no such view$"),
                                 ({"id": "probe_imaging", "save": 1, "view": "ch1"},
                                  "^a view is named by its name, for an image asked for$"),
                                 ({"id": "probe_imaging", "image": 1, "view": 1},
                                  "^a view is named by its name, for an image asked for$"),
                                 ({"id": "probe_imaging", "image": 1, "view": "", "run": True},
                                  "^an image is asked for or saved alone$")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, refusal):
                radio.configure_plugin(changes, other)
        # Saved by another client, once, whatever it asks again.
        radio.configure_plugin({"id": "probe_imaging", "save": 1}, other)
        radio.configure_plugin({"id": "probe_imaging", "save": 1}, other)
        await results_where(follower, lambda message: any(each["number"] == 1 and each["saved"]
                                                           for each in message.get("images", [])))
        [saved] = list(self.folder.iterdir())
        self.assertRegex(saved.name, r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}Z_probe_imaging_probe1\.png$")
        self.assertEqual(saved.read_bytes(), data)
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        self.assertEqual(engine.download_folder(saved.name), self.folder)
        # The gallery keeps the latest few: the first goes.
        await results_where(follower, lambda message: min((each["number"] for each in message.get("images", [])),
                                                          default=0) > 1, timeout=10)
        for changes, refusal in (({"id": "probe_imaging", "image": 1}, "^Imaging probe no longer keeps that image$"),
                                 ({"id": "probe_imaging", "save": 0}, "^an image is named by its number, from 1$"),
                                 ({"id": "probe_imaging", "image": True}, "^an image is named by its number, from 1$"),
                                 ({"id": "probe_imaging", "image": 2, "run": False},
                                  "^an image is asked for or saved alone$"),
                                 ({"id": "probe", "image": 1}, "^Probe no longer keeps that image$")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, refusal):
                radio.configure_plugin(changes, other)
        self.assertEqual(plugin_entry(radio.plugins_state(), "probe_imaging")["state"], "running")

    async def test_a_client_adjusts_an_image_for_every_client(self):
        engine = self.engine()
        radio, follower, other = engine.radios[0], engine.subscribe(), engine.subscribe()
        radio.configure_plugin({"id": "probe_imaging", "run": True})
        radio.configure_plugin({"results": ["probe_imaging"]}, follower)
        live = await self.message_of(follower, "plugin_live", lambda message: message["image"] is not None)
        key = live["image"]["key"]
        radio.configure_plugin({"id": "probe_imaging", "adjust": {"key": key, "shift": 77, "slant_ppm": 2.5}}, other)
        live = await self.message_of(follower, "plugin_live", lambda message: message["image"] is not None
                                     and "shift" in message["image"]["fields"])
        self.assertEqual(live["image"]["key"], key)
        self.assertEqual(set(base64.b64decode(live["image"]["pixels"])), {int(key) % 256})     # as received
        results = await results_where(follower, lambda message: any(each["key"] == key
                                                                     for each in message.get("images", [])))
        image = next(each for each in results["images"] if each["key"] == key)
        self.assertEqual((image["fields"]["shift"], image["fields"]["slant_ppm"]), (77, 2.5))
        # Its file stays as received; saved, it is adjusted.
        width, rows = probe_plugins.IMAGE_WIDTH, probe_plugins.IMAGE_ROWS
        radio.configure_plugin({"id": "probe_imaging", "image": image["number"]}, other)
        sent = await self.message_of(other, "plugin_image")
        self.assertEqual(set(png_pixels(base64.b64decode(sent["data"]))[2]), {int(key) % 256})
        radio.configure_plugin({"id": "probe_imaging", "save": image["number"]}, other)
        await results_where(follower, lambda message: any(each["key"] == key and each["saved"]
                                                           for each in message.get("images", [])))
        [saved] = list(self.folder.iterdir())
        self.assertEqual(png_pixels(saved.read_bytes()), (width, rows, bytes([77]) * (width * rows * 3)))
        # Taken back, it is saved as received, to the byte.
        saved.unlink()
        radio.configure_plugin({"id": "probe_imaging", "adjust": {"key": key, "shift": 0, "slant_ppm": 0}}, other)
        await results_where(follower, lambda message: any(
            each["key"] == key and not each["saved"] and "shift" not in each["fields"]
            for each in message.get("images", [])))
        radio.configure_plugin({"id": "probe_imaging", "save": image["number"]}, other)
        await eventually(lambda: list(self.folder.glob("*.png")))
        [saved] = self.folder.glob("*.png")
        await eventually(lambda: saved.read_bytes() == base64.b64decode(sent["data"]))
        limits = "^an image is shifted by 8192 pixels at most and straightened by 100000 parts per million at most$"
        for adjust, refusal in (({"key": key, "shift": 1.5, "slant_ppm": 0}, limits),
                                ({"key": key, "shift": True, "slant_ppm": 0}, limits),
                                ({"key": key, "shift": 8193, "slant_ppm": 0}, limits),
                                ({"key": key, "shift": 0, "slant_ppm": float("nan")}, limits),
                                ({"key": key, "shift": 0, "slant_ppm": "1"}, limits),
                                ({"key": 1, "shift": 0, "slant_ppm": 0}, limits),
                                ({"key": key, "shift": 0}, "^an image is adjusted by its key, its shift and"),
                                (None, "^an image is adjusted by its key, its shift and"),
                                ({"key": "x", "shift": 1, "slant_ppm": 0}, "^Imaging probe no longer keeps that")):
            with self.subTest(adjust=adjust), self.assertRaisesRegex(ValueError, refusal):
                radio.configure_plugin({"id": "probe_imaging", "adjust": adjust}, other)
        right = {"key": key, "shift": 0, "slant_ppm": 0}
        with self.assertRaisesRegex(ValueError, "^an image is adjusted alone$"):
            radio.configure_plugin({"id": "probe_imaging", "adjust": right, "run": True}, other)
        with self.assertRaisesRegex(ValueError, "^Probe's images are not adjusted$"):
            radio.configure_plugin({"id": "probe", "adjust": right}, other)

    async def test_images_corrected_are_saved_one_at_a_time(self):
        # Each takes seconds of a worker thread, which the samples' processing needs too.
        engine = self.engine()
        radio = engine.radios[0]
        running, most = [], []

        def made(number):
            running.append(number)
            most.append(len(running))
            time.sleep(0.02)
            running.remove(number)
            return pngfile.encode(np.full((2, 2), number, np.uint8))

        names = await asyncio.gather(*(radio._save_image("fax", 1_800_000_000.0 + number, "Port", lambda n=number: made(n))
                                       for number in range(5)))
        self.assertEqual((len(set(names)), max(most)), (5, 1))
        radio.close()
        with self.assertRaisesRegex(ValueError, "^Radiolack was closing$"):
            await radio._save_image("fax", 1_800_000_009.0, "Port", lambda: made(9))

    async def test_save_every_image_saves_each_as_it_ends(self):
        engine = self.engine()
        radio = engine.radios[0]
        radio.configure_plugin({"id": "probe_imaging", "run": True, "settings": {"save": True}})
        await eventually(lambda: len(list(self.folder.glob("*.png"))) >= 2)
        names = sorted(path.name for path in self.folder.glob("*.png"))
        self.assertTrue(names[0].endswith("_probe_imaging_probe1.png"))
        self.assertTrue(names[1].endswith("_probe_imaging_probe2.png"))
        # Turned off, it saves no more.
        radio.configure_plugin({"id": "probe_imaging", "settings": {"save": False}})
        await asyncio.sleep(4 * INTERVAL_S)
        count = len(list(self.folder.glob("*.png")))
        await asyncio.sleep(probe_plugins.IMAGE_ROWS * 4 * INTERVAL_S + 0.5)
        self.assertEqual(len(list(self.folder.glob("*.png"))), count)

    async def test_an_image_s_overlay_asked_for_and_saved_over_its_first_view(self):
        engine = self.engine()
        radio, follower = engine.radios[0], engine.subscribe()
        radio.configure_plugin({"results": ["probe_imaging"]}, follower)
        radio.configure_plugin({"id": "probe_imaging", "run": True, "settings": {"lines": True}})
        results = await results_where(follower, lambda message: len(message.get("images", [])) >= 1)
        image = results["images"][0]
        radio.configure_plugin({"id": "probe_imaging", "image": image["number"], "view": "overlay"}, follower)
        sent = await self.message_of(follower, "plugin_image")
        data = base64.b64decode(sent["data"])
        self.assertEqual((sent["view"], len(data)), ("overlay", image["overlay_bytes"]))
        self.assertNotIn("mesh", sent)
        # Its mesh with its first view alone.
        radio.configure_plugin({"id": "probe_imaging", "image": image["number"]}, follower)
        first = await self.message_of(follower, "plugin_image")
        self.assertEqual(first["mesh"], probe_plugins.MESH)
        # Or alone, for an interface that takes the file over HTTP, part by part.
        radio.configure_plugin({"id": "probe_imaging", "image": image["number"], "view": "mesh"}, follower)
        alone = await self.message_of(follower, "plugin_image")
        self.assertEqual(alone, {"type": "plugin_image", "id": "probe_imaging", "number": image["number"],
                                 "view": "mesh", "mesh": probe_plugins.MESH})
        part = await engine.plugin_image(radio.id, "probe_imaging", image["number"], "image", 0, 8)
        self.assertEqual(part, (image["bytes"], image["started_s"], base64.b64decode(first["data"])[:8]))
        for where in ((radio.id + 1, "probe_imaging", image["number"], "image"), (radio.id, "probe", 1, "image"),
                      (radio.id, "nothing", 1, "image"), (radio.id, "probe_imaging", 1000, "image"),
                      (radio.id, "probe_imaging", image["number"], "ch1")):
            with self.subTest(where=where):
                self.assertIsNone(await engine.plugin_image(*where, 0, 8))
        width, rows = probe_plugins.IMAGE_WIDTH, probe_plugins.IMAGE_ROWS
        self.assertEqual(png_pixels(data, colour=0), (width, rows, bytes([255]) * width + bytes(width * (rows - 1))))
        radio.configure_plugin({"id": "probe_imaging", "save": image["number"]}, follower)
        await eventually(lambda: len(list(self.folder.glob("*.png"))) == 1)
        [saved] = list(self.folder.glob("*.png"))
        # Its first row drawn in the overlay's colour, the rest its own.
        level = bytes([image["number"] % 256]) * 3
        self.assertEqual(png_pixels(saved.read_bytes()),
                         (width, rows, bytes(probe_plugins.OVERLAY_RGB) * width + level * (width * (rows - 1))))

    async def test_never_on_the_simulated_band(self):
        engine = self.engine(SimulatedBandSource())
        radio, follower = engine.radios[0], engine.subscribe()
        radio.configure_plugin({"results": ["probe_imaging"]}, follower)
        with self.assertLogs("radiolack.plugins.host", "WARNING") as logs:
            radio.configure_plugin({"id": "probe_imaging", "run": True, "settings": {"save": True}})
            await eventually(lambda: plugin_entry(radio.plugins_state(), "probe_imaging")["image_problem"]
                             is not None)
        self.assertEqual(plugin_entry(radio.plugins_state(), "probe_imaging")["image_problem"],
                         "the simulated band is not recorded")
        self.assertIn("an image of probe_imaging was not saved", logs.output[0])
        # Each image that ends meanwhile is the one not saved, told once in the output.
        first = plugin_entry(radio.plugins_state(), "probe_imaging")["image_problem_number"]
        await eventually(lambda: plugin_entry(radio.plugins_state(), "probe_imaging")["image_problem_number"] > first)
        with self.assertRaisesRegex(ValueError, "^the simulated band is not recorded$"):
            radio.configure_plugin({"id": "probe_imaging", "save": 1}, follower)
        self.assertFalse(self.folder.exists())

    async def test_a_disk_short_of_space_is_said(self):
        engine = self.engine()
        radio, client = engine.radios[0], engine.subscribe()
        radio.configure_plugin({"id": "probe_imaging", "run": True})
        await eventually(lambda: radio._plugins._runs["probe_imaging"].results.latest_image() >= 1)
        with mock.patch("radiolack.recordings.MIN_FREE_BYTES", 2 ** 62), \
                self.assertLogs("radiolack.plugins.host", "WARNING") as logs:
            radio.configure_plugin({"id": "probe_imaging", "save": 1}, client)
            error = await self.message_of(client, "error")
        self.assertEqual(error, {"type": "error", "command": "plugin",
                                 "message": "not saved: less than 2 GiB would stay free on its disk"})
        entry = plugin_entry(radio.plugins_state(), "probe_imaging")
        self.assertEqual((entry["image_problem"], entry["image_problem_number"]),
                         ("less than 2 GiB would stay free on its disk", 1))
        self.assertNotIn(".png", "".join(logs.output))
        self.assertEqual(list(self.folder.glob("*.png")), [])
        # Saved once the disk has room: the problem goes.
        radio.configure_plugin({"id": "probe_imaging", "save": 1}, client)
        await eventually(lambda: plugin_entry(radio.plugins_state(), "probe_imaging")["image_problem"] is None)
        self.assertNotIn("image_problem_number", plugin_entry(radio.plugins_state(), "probe_imaging"))
        self.assertEqual(len(list(self.folder.glob("*.png"))), 1)


if __name__ == "__main__":
    unittest.main()
