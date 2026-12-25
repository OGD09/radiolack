"""A satellite's pass that takes a receiver (radio.py's take_pass and
end_pass, schedule.py): on the fake rtl_tcp, the fictitious satellite's
pass under way, Follow by itself and its audio, a scan and a recording
stopped, a reserving plugin's wait, LoRa's too, the refusals that
name the pass, one that the receiver does not tune to stopping nothing,
the VFO as the pass found it saved meanwhile, Follow taken up again on
the pass once it ended, an imaging pass for Meteor-M with its Doppler, the
one that it records whichever satellite is higher, on the Downlink chosen
for its satellite, the user's saved meanwhile and back after it, decoded
after its set with the receiver back home,
its receiver then closed while no interface is open and nothing of the
user's runs, Meteor-M reserved by hand for a pass under way alone, which
the scheduler leaves it, the set told by the clock, and the engine's scheduler taking
the pass and giving it back, saved with the settings; no problem report
says anything of a pass. No real receiver, no network."""

from __future__ import annotations

import asyncio
import dataclasses
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from radiolack import orbits, recordings, schedule
from radiolack.engine import Engine, Source, Subscription
from radiolack.plugins import PLUGINS, core, host, meteor
from radiolack.radio import may_read
from radiolack.rtltcp import RtlTcpSource
from radiolack.schedule import Auto, plan
from radiolack.sky import Tracker
from radiolack.soapy import SoapySource
from radiolack.store import SETTINGS_FILE, Store
from tests import probe_plugins, satellite_sky
from tests.fakes import LOOPBACK, FakeRtlTcp, captured_log, stand_in_soapysdr, watch_report
from tests.test_engine import eventually
from tests.test_radioproc import message_where, state
from tests.test_satellites_plugin import needs_sgp4

CENTRE_HZ = 144_000_000
VFO_HZ = 144_200_000
RATE_HZ = 1_024_000
FAR_HZ = 2_400_100_000      # beyond the tuner of the fake receiver
BOTH_HZ = (137_900_000, 137_100_000)    # Meteor-M's Downlinks
NO_SPACE = "less than 2 GiB is free on its disk"


@needs_sgp4
class PassCase(unittest.IsolatedAsyncioTestCase):
    """An engine on the fake rtl_tcp at 144 MHz, its sky holding the
    fictitious satellite, highest over the antenna HIGHEST_IN_S after the
    start: its pass is under way."""

    WEATHER = False
    HIGHEST_IN_S = 60.0
    # The engine's scheduler takes back within a second a pass that it did not give, as those that these tests give
    # the radio themselves: it ticks by itself in SetPassCase alone, elsewhere when a test calls its ``tick``.
    TICK_S = 3600.0

    async def asyncSetUp(self):
        watch_report(self)
        self.enterContext(mock.patch("radiolack.schedule.TICK_S", self.TICK_S))
        self.enterContext(mock.patch("radiolack.plugins.host.RESULTS_INTERVAL_S", 0.05))
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004)
        await self.fake.__aenter__()
        self.addAsyncCleanup(self.fake.__aexit__, None, None, None)
        self.store = Store(self.folder / "config")
        self.engine = self.started(self.store)
        self.radio = self.engine.radios[0]
        self.subscription = self.client()
        self.engine.edit_satellites({"action": "add", **(satellite_sky.weather_entry() if self.WEATHER
                                                         else satellite_sky.satellite_entry())})
        self.set_elements(time.time() + self.HIGHEST_IN_S)
        self.engine.configure_antenna_position({"latitude": satellite_sky.POSITION[0],
                                                "longitude": satellite_sky.POSITION[1]})
        self.radio.configure_demod({"frequency_hz": VFO_HZ, "mode": "AM"})

    def client(self) -> Subscription:
        """The interface that gives the engine the satellite's elements:
        open, it has the receiver read."""
        return self.engine.subscribe()

    def source(self) -> Source:
        return RtlTcpSource(LOOPBACK, self.fake.port, centre_hz=CENTRE_HZ, sample_rate_hz=RATE_HZ, settle_s=0.1)

    def started(self, store: Store) -> Engine:
        engine = Engine(self.source(), queue_size=64, recordings=self.folder / "recordings", store=store,
                        plugins=(*PLUGINS, "tests.probe_plugins:RESERVING"))
        task = asyncio.ensure_future(engine.run())

        async def stop() -> None:
            engine.close()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await engine.wait_closed()

        self.addAsyncCleanup(stop)
        return engine

    def set_elements(self, highest_s: float) -> None:
        path = self.folder / f"elements-{highest_s:.0f}.json"
        path.write_bytes(satellite_sky.omm(satellite_sky.overhead(highest_s)))
        self.engine.configure_satellite_elements({"path": str(path)}, self.subscription)

    async def elements_in(self) -> None:
        await eventually(lambda: satellite_sky.NUMBER in self.engine.sky.elements)

    async def receiver_gone(self) -> None:
        """The receiver answers no more, as one unplugged."""
        await self.receiver_known()
        await self.fake.__aexit__()
        await eventually(lambda: self.radio.state()["detail"] == "connection refused")

    async def receiver_known(self) -> None:
        """The receiver answered: the radio knows what it tunes to."""
        await eventually(lambda: self.radio.source.tuner is not None)

    async def taken(self, **changes: object) -> dict:
        """The pass under way as the scheduler gives it."""
        await self.elements_in()
        found, _ = plan([Auto(satellite_sky.NUMBER, self.radio.source.settings_key, 0.0)], self.engine.sky,
                        time.time(), Tracker())
        described = {**found[0].taken(), **changes}
        self.assertLess(described["rise_s"], time.time())
        return described

    def span(self) -> tuple[float, float]:
        state = self.radio.state()
        return state["centre_hz"], state["sample_rate_hz"]

    def assert_home(self) -> None:
        """The receiver and the VFO where the test's start left them."""
        demod = self.radio.demod_state()
        self.assertEqual((self.span(), demod["frequency_hz"], demod["mode"]), ((CENTRE_HZ, RATE_HZ), VFO_HZ, "AM"))

    def says(self, plugin_id: str) -> list[str]:
        """What a plugin's journal says, the latest last."""
        _, messages, _ = self.radio._plugins._runs[plugin_id].results.since(0)
        return [message["fields"]["says"] for message in messages]

    def plugin(self, plugin_id: str) -> dict:
        return next(entry for entry in self.radio.plugins_state()["plugins"] if entry["id"] == plugin_id)


class FollowedPassTest(PassCase):
    async def test_a_pass_follows_its_satellite_and_gives_the_receiver_back(self):
        described = await self.taken()
        self.radio.take_pass(described)
        # The satellites' plugin started, the receiver tuned once, Follow on the pass's downlink.
        self.assertIn("satellites", self.radio.summary()["plugins"])
        self.assertEqual(self.span(), (satellite_sky.DOWNLINK_HZ - RATE_HZ / 4, RATE_HZ))
        follow = self.radio.follow_state()
        self.assertEqual((follow["number"], follow["frequency_hz"], follow["mode"], follow["set_s"]),
                         (satellite_sky.NUMBER, satellite_sky.DOWNLINK_HZ, "NFM", described["set_s"]))
        self.assertEqual(self.radio.summary()["pass"], {
            "number": satellite_sky.NUMBER, "name": satellite_sky.NAME, "rise_s": described["rise_s"],
            "set_s": described["set_s"], "by_hand": False})
        # Nobody moves the receiver, naming the pass.
        taken = f"the receiver is taken by {satellite_sky.NAME}'s pass until "
        for refused in (lambda: self.radio.configure({"centre_hz": CENTRE_HZ}),
                        lambda: self.radio.configure_demod({"frequency_hz": 150_000_000}),
                        lambda: self.radio.configure_follow({"number": satellite_sky.NUMBER + 1}),
                        lambda: self.radio.configure_scanner({"scan": "signals"}),
                        lambda: self.radio.configure_plugin({"id": "probe_reserving", "reserve": True})):
            with self.assertRaisesRegex(ValueError, taken):
                refused()
        # Its gain changes, as a reservation's does.
        self.radio.configure({"gain_db": 20.0})
        # Asked again by the scheduler: nothing changes.
        self.radio.take_pass(described)
        self.radio.end_pass()
        # The receiver and the VFO back, Follow stopped before the set, the satellites' plugin running on.
        self.assert_home()
        self.assertEqual(self.radio.follow_state(), {"type": "follow", "number": None, "ended": "stopped"})
        self.assertIn("satellites", self.radio.summary()["plugins"])
        self.assertIsNone(self.radio.summary()["pass"])
        self.radio.configure({"centre_hz": CENTRE_HZ + 100_000})
        self.radio.end_pass()       # nothing to give back

    async def test_at_the_set_follow_says_that_the_pass_set(self):
        self.radio.take_pass(await self.taken(set_s=time.time() + 0.3))
        self.assertEqual(self.radio.follow_state()["number"], satellite_sky.NUMBER)
        await eventually(lambda: self.radio.summary()["pass"] is None)
        self.assertEqual(self.radio.follow_state()["ended"], "set")
        self.assert_home()

    async def test_follow_ended_during_the_pass_starts_again_on_it(self):
        described = await self.taken(frequency_hz=satellite_sky.DOWNLINKS[1])
        on_the_pass = (satellite_sky.DOWNLINKS[1] - RATE_HZ / 4, RATE_HZ)
        self.radio.take_pass(described)
        for ended, stop in (("stopped", {"number": None}), ("tuned", None)):
            with self.subTest(ended=ended):
                if stop is None:
                    self.radio.configure_demod({"frequency_hz": satellite_sky.DOWNLINKS[1] + 50_000, "mode": "USB"})
                else:
                    self.radio.configure_follow(stop)
                self.assertEqual(self.radio.follow_state()["ended"], ended)
                # The pass still holds the receiver, its own satellite's Follow alone starting again.
                with self.assertRaisesRegex(ValueError, f"taken by {satellite_sky.NAME}'s pass until "):
                    self.radio.configure_follow({"number": satellite_sky.NUMBER + 1})
                self.radio.configure_follow({"number": satellite_sky.NUMBER, "offset_hz": 500})
                follow = self.radio.follow_state()
                self.assertEqual((follow["frequency_hz"], follow["mode"], follow["offset_hz"], follow["set_s"]),
                                 (satellite_sky.DOWNLINKS[1], "NFM", 500, described["set_s"]))
                self.assertEqual(self.span(), on_the_pass)
        # On another of its downlinks, the receiver tuning once more; on none of them, nothing changes.
        self.radio.configure_follow({"number": satellite_sky.NUMBER, "frequency_hz": satellite_sky.DOWNLINK_HZ})
        self.assertEqual(self.span(), (satellite_sky.DOWNLINK_HZ - RATE_HZ / 4, RATE_HZ))
        with self.assertRaises(ValueError):
            self.radio.configure_follow({"number": satellite_sky.NUMBER, "frequency_hz": 150_000_000})
        self.assertEqual(self.radio.follow_state()["frequency_hz"], satellite_sky.DOWNLINK_HZ)
        self.assertEqual(self.radio.summary()["pass"]["set_s"], described["set_s"])
        self.radio.end_pass()
        self.assertEqual(self.radio.follow_state(), {"type": "follow", "number": None, "ended": "stopped"})
        self.assert_home()

    async def test_follow_started_again_during_a_low_pass_ends_at_its_set(self):
        # A pass scheduled by hand, below the satellites' Minimum elevation, which refuses it to Follow by hand.
        latitude, longitude = satellite_sky.POSITION
        self.engine.configure_antenna_position({"latitude": latitude + 8, "longitude": longitude})
        self.radio.configure_plugin({"id": "satellites", "run": True, "settings": {"min_elevation_deg": 60}})
        described = await self.taken()
        with self.assertRaisesRegex(ValueError, "is not up"):
            self.radio.configure_follow({"number": satellite_sky.NUMBER})
        self.radio.take_pass({**described, "set_s": time.time() + 0.5})
        self.radio.configure_follow({"number": None})
        self.radio.configure_follow({"number": satellite_sky.NUMBER})
        self.assertEqual(self.radio.follow_state()["number"], satellite_sky.NUMBER)
        await eventually(lambda: self.radio.summary()["pass"] is None)
        self.assertEqual(self.radio.follow_state()["ended"], "set")
        self.assert_home()

    async def test_a_pass_that_the_receiver_does_not_tune_to_stops_nothing(self):
        await self.receiver_known()
        self.engine.edit_satellites({"action": "change", "number": satellite_sky.NUMBER, "frequencies": [
            {"frequency_hz": FAR_HZ, "direction": "downlink", "mode": "NFM", "use": "voice"}]})
        described = await self.taken()
        self.radio.configure_scanner({"scan": "signals"})
        self.radio.configure_recording({"audio": True})
        self.radio.configure_recording({"iq": True})
        with self.assertRaisesRegex(ValueError, "^the receiver tunes from 24 to 1766 MHz$"):
            self.radio.take_pass(described)
        recording = self.radio.recording_state()
        self.assertEqual((self.radio.scanner_state()["scan"], self.radio.scanner_state()["stopped"]), ("sweep", None))
        self.assertIsNotNone(recording["audio"])
        self.assertIsNotNone(recording["iq"])
        self.assertIsNone(recording["stopped"])
        self.assertEqual((self.radio.summary()["pass"], self.radio.summary()["plugins"]), (None, []))
        self.assert_home()

    async def refused_once_begun(self) -> None:
        described = await self.taken()
        with mock.patch.object(self.radio, "_start_follow", side_effect=ValueError("a test")):
            with self.assertRaisesRegex(ValueError, "^a test$"):
                self.radio.take_pass(described)
        self.assertIsNone(self.radio.summary()["pass"])
        self.assert_home()

    async def test_a_pass_refused_once_begun_stops_the_plugin_that_it_started(self):
        await self.refused_once_begun()
        self.assertEqual(self.radio.summary()["plugins"], [])

    async def test_a_pass_refused_once_begun_leaves_the_plugin_that_the_user_started(self):
        self.radio.configure_plugin({"id": "satellites", "run": True})
        await self.refused_once_begun()
        self.assertEqual(self.radio.summary()["plugins"], ["satellites"])

    async def test_radiolack_closed_during_the_pass_saves_the_vfo_as_the_pass_found_it(self):
        def vfo(settings: dict) -> tuple:
            demod = settings["demod"]
            return settings["source"]["centre_hz"], demod["frequency_hz"], demod["mode"], demod["bandwidth_hz"]

        self.radio.configure_demod({"bandwidth_hz": 8_000})
        home = (CENTRE_HZ, VFO_HZ, "AM", 8_000)
        self.radio.take_pass(await self.taken())
        self.assertEqual(self.radio.demod_state()["mode"], "NFM")
        self.assertEqual(vfo(self.radio.receiver_settings()), home)
        self.engine.close()
        await self.engine.wait_closed()
        self.assertEqual(vfo(self.store.load(SETTINGS_FILE)["receivers"][self.radio.settings_key]), home)

    async def test_a_recorded_pass_whose_receiver_gives_nothing_says_so_at_its_set(self):
        await self.receiver_gone()
        with captured_log() as log:
            for record_audio in (False, True):      # nothing waits for the samples of the first
                self.radio.take_pass(await self.taken(set_s=time.time() + 0.3, record_audio=record_audio))
                await eventually(lambda: self.radio.summary()["pass"] is None)
        self.assertEqual(log.left_out, [f"{satellite_sky.NAME}'s pass brought nothing: its receiver gave no samples "
                                        "(connection refused)"])

    async def test_a_scan_and_a_recording_stop_and_the_recording_is_kept(self):
        self.radio.configure_scanner({"scan": "signals"})
        self.radio.configure_recording({"audio": True})
        self.assertIsNotNone(self.radio.recording_state(self.subscription)["audio"])
        await eventually(lambda: list((self.folder / "recordings").glob("*.wav")))     # its file made
        close = recordings.AudioRecording._close

        def closed(recording: recordings.AudioRecording) -> str:
            close(recording)
            return "a test"

        with mock.patch.object(recordings.AudioRecording, "_close", closed), captured_log() as log:
            self.radio.take_pass(await self.taken())
            await eventually(lambda: len(log.left_out) > 1)
        self.assertEqual(log.left_out, ["the audio recording stopped: a satellite's pass took the receiver",
                                        "the audio recording may be incomplete: a disk error (a test)"])
        self.assertEqual((self.radio.scanner_state()["scan"], self.radio.scanner_state()["stopped"]), (None, "pass"))
        recording = self.radio.recording_state(self.subscription)
        self.assertEqual((recording["audio"], recording["stopped"]["reason"]), (None, "pass"))
        await eventually(lambda: list((self.folder / "recordings").glob("*.wav")))

    async def test_the_pass_records_the_vfo_s_audio_when_asked(self):
        self.radio.take_pass(await self.taken(record_audio=True))
        self.assertIsNotNone(self.radio.recording_state(self.subscription)["audio"])
        await eventually(lambda: list((self.folder / "recordings").glob("*.wav")))     # its file made
        self.radio.end_pass()
        self.assertIsNone(self.radio.recording_state(self.subscription)["audio"])
        await eventually(lambda: list((self.folder / "recordings").glob("*.wav")))

    async def test_a_recording_that_the_user_starts_during_the_pass_goes_on_after_it(self):
        self.radio.take_pass(await self.taken(record_audio=True))
        self.radio.configure_recording({"audio": False})
        self.radio.configure_recording({"audio": True})
        started = self.radio._audio
        self.assertIsNotNone(started)
        self.radio.end_pass()
        self.assertIs(self.radio._audio, started)
        self.assertIsNone(self.radio.recording_state()["stopped"])

    async def test_what_the_pass_s_audio_logs_stays_out_of_the_problem_reports(self):
        stopped = f"the audio recording stopped: {NO_SPACE}"
        with mock.patch.object(recordings, "MIN_FREE_BYTES", 2 ** 62), captured_log() as log:
            self.radio.take_pass(await self.taken(record_audio=True))
            await eventually(lambda: stopped in log.output)
            self.radio.end_pass()
            with mock.patch.object(self.radio, "_start_audio", side_effect=ValueError("a test")):
                self.radio.take_pass(await self.taken(record_audio=True))
            self.radio.end_pass()
            self.assertEqual(log.left_out, [stopped, f"{satellite_sky.NAME}'s pass is not recorded: a test"])
            # A recording that the user starts, no pass under way, is reported.
            self.radio.configure_recording({"audio": True})
            await eventually(lambda: stopped in log.reported)

    async def test_a_receiver_that_does_not_come_back_from_a_pass_stays_out_of_the_problem_reports(self):
        self.radio.take_pass(await self.taken())
        with mock.patch.object(self.radio, "_configure", side_effect=ValueError("a test")), captured_log() as log:
            self.radio.end_pass()
        self.assertEqual(log.left_out, ["the receiver did not come back after its reservation: a test"])
        self.assertIsNone(self.radio.summary()["pass"])

    async def test_a_plugin_that_held_the_receiver_waits_and_takes_it_back(self):
        self.radio.configure_plugin({"id": "probe_reserving", "reserve": True, "settings": {"centre_hz": 433e6}})
        self.assertEqual(self.span(), (433e6, probe_plugins.RESERVED_RATES_HZ[0]))
        self.radio.configure_demod({"mode": "USB"})     # chosen while it holds the receiver
        described = await self.taken()
        self.radio.take_pass(described)
        self.assertIsNone(self.radio.summary()["reserved"])
        await eventually(lambda: self.plugin("probe_reserving")["state"] == "waiting")
        self.assertTrue(self.plugin("probe_reserving")["why"].startswith(
            f"{satellite_sky.NAME}'s pass takes the receiver until "))
        # Saved meanwhile: the receiver's settings of the reservation's start, and the VFO's mode of the pass's.
        saved = self.radio.receiver_settings()
        self.assertEqual((saved["source"]["centre_hz"], saved["demod"]["frequency_hz"], saved["demod"]["mode"]),
                         (CENTRE_HZ, VFO_HZ, "USB"))
        self.radio.end_pass()
        self.assertEqual(self.radio.summary()["reserved"], "probe_reserving")
        self.assertEqual(self.span(), (433e6, probe_plugins.RESERVED_RATES_HZ[0]))
        self.assertEqual(self.radio.demod_state()["mode"], "USB")
        self.radio.configure_plugin({"id": "probe_reserving", "reserve": False})
        self.assertEqual(self.span(), (CENTRE_HZ, RATE_HZ))

    async def test_a_plugin_released_during_the_pass_does_not_take_it_back(self):
        self.radio.configure_plugin({"id": "probe_reserving", "reserve": True, "settings": {"centre_hz": 433e6}})
        self.radio.take_pass(await self.taken())
        self.radio.configure_plugin({"id": "probe_reserving", "reserve": False})
        self.radio.end_pass()
        self.assertIsNone(self.radio.summary()["reserved"])
        self.assertEqual(self.span(), (CENTRE_HZ, RATE_HZ))

    async def lora_reserved(self) -> None:
        """LoRa holding the receiver on Europe's LoRa APRS channels."""
        self.engine.configure_band_plan({"plan": "europe"})
        self.radio.configure_plugin({"id": "lora", "reserve": True})
        self.assertEqual(self.span(), (434_020_000, RATE_HZ))

    async def test_lora_takes_its_receiver_back_on_its_band_after_the_pass(self):
        # Its reservation follows the band plan's frequencies (Plugin.reserve_planned): through the engine's own
        # scheduler, from the pass's rise to its set, on the scheduler's clock, then released.
        await self.lora_reserved()
        rise_s = (await self.taken())["rise_s"]
        scheduler = self.engine.scheduler
        scheduler.clock = lambda: rise_s - 5        # before its own loop may take the pass
        self.engine.configure_schedule({"auto": {"number": satellite_sky.NUMBER, "radio": self.radio.id,
                                                 "min_elevation_deg": 0}})
        await scheduler.planned_now()
        first = scheduler.planned[0]        # its times whole, which the state rounds
        scheduler.clock = lambda: first.rise_s - 1
        scheduler.tick()
        self.assertEqual((self.radio.summary()["pass"], self.radio.summary()["reserved"]), (None, "lora"))
        scheduler.clock = lambda: first.rise_s + 1
        scheduler.tick()
        self.assertEqual(self.radio.summary()["pass"]["number"], satellite_sky.NUMBER)
        self.assertEqual((self.radio.summary()["reserved"], self.span()),
                         (None, (satellite_sky.DOWNLINK_HZ - RATE_HZ / 4, RATE_HZ)))
        await eventually(lambda: self.plugin("lora")["state"] == "waiting")
        self.assertTrue(self.plugin("lora")["why"].startswith(f"{satellite_sky.NAME}'s pass takes the receiver until "))
        self.assertEqual(self.radio.receiver_settings()["source"]["centre_hz"], CENTRE_HZ)
        # Its settings change meanwhile, never the receiver, which the pass holds.
        self.radio.configure_plugin({"id": "lora", "settings": {"band": "440"}})
        self.assertEqual(self.span(), (satellite_sky.DOWNLINK_HZ - RATE_HZ / 4, RATE_HZ))
        scheduler.clock = lambda: first.set_s - 1
        scheduler.tick()
        self.assertIsNone(self.radio.summary()["reserved"])
        scheduler.clock = lambda: first.set_s
        scheduler.tick()
        self.assertIsNone(self.radio.summary()["pass"])
        self.assertEqual((self.radio.summary()["reserved"], self.span()), ("lora", (440_032_500, RATE_HZ)))
        await eventually(lambda: self.plugin("lora")["state"] == "running")
        self.radio.configure_plugin({"id": "lora", "reserve": False})
        self.assert_home()

    async def test_a_band_plan_changed_during_the_pass_gives_lora_its_own_channels_after_it(self):
        await self.lora_reserved()
        self.radio.take_pass(await self.taken())
        during = self.span()
        self.engine.configure_band_plan({"plan": "americas"})
        self.assertEqual((self.span(), self.radio.summary()["reserved"]), (during, None))
        self.assertEqual(self.radio.follow_state()["number"], satellite_sky.NUMBER)
        self.radio.end_pass()
        self.assertEqual((self.radio.summary()["reserved"], self.span()), ("lora", (433_895_000, RATE_HZ)))
        self.radio.configure_plugin({"id": "lora", "run": False})
        self.assert_home()

    async def test_a_band_plan_without_lora_s_band_leaves_the_receiver_free_after_the_pass(self):
        await self.lora_reserved()
        self.radio.configure_plugin({"id": "lora", "settings": {"band": "440"}})
        self.radio.take_pass(await self.taken())
        self.engine.configure_band_plan({"plan": "americas"})
        with captured_log() as log:
            self.radio.end_pass()
        self.assertRegex(log.left_out[0], "^LoRa did not take its receiver back after the pass: ")
        self.assertEqual(len(log.left_out), 1)
        self.assertIsNone(self.radio.summary()["reserved"])
        self.assertIn("lora", self.radio.summary()["plugins"])      # it runs on, waiting for its channels
        self.assert_home()

    async def test_the_engine_s_scheduler_takes_the_pass_and_skip_gives_it_back(self):
        await self.elements_in()
        self.engine.configure_schedule({"auto": {"number": satellite_sky.NUMBER, "radio": self.radio.id,
                                                 "min_elevation_deg": 0}})
        await self.engine.scheduler.planned_now()
        first = self.engine.scheduler.state()["passes"][0]
        self.assertEqual((first["radio"], first["state"]), (self.radio.id, "scheduled"))
        self.engine.scheduler.tick()
        self.assertEqual(self.radio.summary()["pass"]["number"], satellite_sky.NUMBER)
        self.engine.configure_schedule({"pass": {"number": satellite_sky.NUMBER, "rise_s": first["rise_s"],
                                                 "on": False}})
        await self.engine.scheduler.planned_now()
        self.engine.scheduler.tick()
        self.assertIsNone(self.radio.summary()["pass"])
        self.assertEqual(self.span(), (CENTRE_HZ, RATE_HZ))
        with self.assertRaisesRegex(ValueError, "no such receiver"):
            self.engine.configure_schedule({"auto": {"number": satellite_sky.NUMBER, "radio": 7}})

    async def test_the_satellites_received_automatically_are_saved_with_the_settings(self):
        store = Store(self.folder / "settings")
        engine = self.started(store)
        engine.edit_satellites({"action": "add", **satellite_sky.satellite_entry()})
        engine.configure_schedule({"auto": {"number": satellite_sky.NUMBER, "radio": engine.radios[0].id,
                                            "min_elevation_deg": 30, "record_audio": True}})
        engine.close()
        await engine.wait_closed()
        saved = store.load(SETTINGS_FILE)["schedule"]["auto"]
        self.assertEqual(saved, [{"number": satellite_sky.NUMBER, "receiver": engine.radios[0].source.settings_key,
                                  "min_elevation_deg": 30.0, "frequency_hz": None, "record_audio": True,
                                  "skipped": [], "added": []}])
        again = self.started(store)
        self.assertEqual(again.scheduler.stored()["auto"], saved)


class ImagingPassTest(PassCase):
    WEATHER = True
    SECOND, SECOND_NAME = satellite_sky.NUMBER + 1, "Fictitious second"

    async def second_up(self, highest_in_s: float) -> None:
        """Another satellite, listed after, on the same downlink, highest
        ``highest_in_s`` from now."""
        await self.elements_in()
        self.engine.edit_satellites({"action": "add", **satellite_sky.weather_entry(), "number": self.SECOND,
                                     "name": self.SECOND_NAME})
        path = self.folder / "second.json"
        path.write_bytes(satellite_sky.omm(dataclasses.replace(
            satellite_sky.overhead(time.time() + highest_in_s), number=self.SECOND)))
        self.engine.configure_satellite_elements({"path": str(path)}, self.subscription)
        await eventually(lambda: self.SECOND in self.engine.sky.elements)

    async def recorded(self) -> list[str]:
        """The satellites whose passes Meteor-M recorded, once it records one."""
        await eventually(lambda: any("rose: recording" in each for each in self.says("meteor")))
        return [each.split(" rose: ")[0] for each in self.says("meteor") if "rose: recording" in each]

    async def test_the_pass_scheduled_is_the_one_that_meteor_m_records(self):
        # The first satellite, up since before, is by far the higher.
        await self.second_up(270.0)
        found, _ = plan([Auto(self.SECOND, self.radio.source.settings_key, 0.0)], self.engine.sky, time.time(),
                        Tracker())
        self.radio.take_pass(found[0].taken())
        self.assertEqual(await self.recorded(), [self.SECOND_NAME])
        # The plugins get one sky until it or the pass changes, as each new one has the satellites looked for again.
        held = self.radio._plugins_sky()
        self.assertEqual((held.held, held.copy()), (self.SECOND, self.engine.sky.copy()))
        self.assertIs(self.radio._plugins_sky(), held)
        self.engine.configure_antenna_position({"latitude": satellite_sky.POSITION[0] + 0.01,
                                                "longitude": satellite_sky.POSITION[1]})
        self.assertEqual((self.radio._plugins_sky().held, self.radio._plugins_sky().copy()),
                         (self.SECOND, self.engine.sky.copy()))
        self.radio.end_pass()
        self.assertIs(self.radio._plugins_sky(), self.engine.sky)
        self.radio.take_pass(await self.taken())
        self.assertEqual(self.radio._plugins_sky().held, satellite_sky.NUMBER)

    async def test_a_client_s_reservation_is_for_the_first_to_rise(self):
        await self.second_up(-200.0)
        for lookback_s in (3600.0, 400.0):      # its rise, 529 s ago, known or not
            with self.subTest(lookback_s=lookback_s), mock.patch("radiolack.orbits.LOOKBACK_S", lookback_s):
                self.radio.configure_plugin({"id": "meteor", "reserve": True})
                self.assertEqual(self.radio.summary()["pass"]["number"], self.SECOND)
                self.assertEqual(await self.recorded(), [self.SECOND_NAME])
                self.radio.configure_plugin({"id": "meteor", "run": False})

    async def test_an_imaging_pass_reserves_the_receiver_for_meteor_m_on_its_doppler(self):
        self.radio.take_pass(await self.taken())
        self.assertEqual(self.radio.summary()["reserved"], "meteor")
        self.assertEqual(self.span(), (satellite_sky.WEATHER_DOWNLINK_HZ + 256_000, 1_024_000))
        await eventually(lambda: self.radio._follow_shifts.get(satellite_sky.WEATHER_DOWNLINK_HZ, 0.0) != 0.0)
        self.assertRegex(self.says("meteor")[0], f"^{satellite_sky.WEATHER_NAME}'s pass takes the receiver until "
                                                 r"\d\d:\d\d UTC, as scheduled$")
        # Its downlink is the pass's.
        for refused in (lambda: self.radio.configure_plugin({"id": "meteor", "settings": {"downlink": "137100000"}}),
                        lambda: self.radio.configure_follow({"number": satellite_sky.NUMBER})):
            with self.assertRaisesRegex(ValueError, "taken by .*'s pass"):
                refused()
        self.radio.end_pass()
        self.assertIsNone(self.radio.summary()["reserved"])
        self.assertIn("meteor", self.radio.summary()["plugins"])
        self.assertEqual(self.radio._follow_shifts, {})
        self.assertEqual(self.span(), (CENTRE_HZ, RATE_HZ))

    def downlink(self) -> str:
        """Meteor-M's Downlink, as its settings show it."""
        return self.plugin("meteor")["settings"]["downlink"]

    async def on_another_downlink(self) -> dict:
        """The pass under way of the satellite, sending on both of
        Meteor-M's Downlinks, taken on the one that the user left."""
        self.engine.edit_satellites({"action": "change", "number": satellite_sky.NUMBER, "frequencies": [
            {"frequency_hz": each, "direction": "downlink", "mode": "OQPSK", "use": "lrpt"} for each in BOTH_HZ]})
        self.assertEqual(self.downlink(), str(BOTH_HZ[0]))
        described = await self.taken(frequency_hz=BOTH_HZ[1])
        self.radio.take_pass(described)
        self.assertEqual((self.downlink(), self.span()), (str(BOTH_HZ[1]), (BOTH_HZ[1] + 256_000, 1_024_000)))
        # The settings saved meanwhile hold the user's.
        self.assertEqual(self.radio.plugin_settings()["meteor"]["downlink"], str(BOTH_HZ[0]))
        await eventually(lambda: self.radio._follow_shifts.get(BOTH_HZ[1], 0.0) != 0.0)
        return described

    async def test_an_imaging_pass_on_its_own_downlink_gives_the_user_s_back(self):
        described = await self.on_another_downlink()
        self.radio.end_pass()
        self.assertEqual(self.downlink(), str(BOTH_HZ[0]))
        self.assertEqual(self.radio.plugin_settings()["meteor"]["downlink"], str(BOTH_HZ[0]))
        self.assert_home()
        # Given back once: what the user then chooses stays.
        self.radio.configure_plugin({"id": "meteor", "settings": {"downlink": str(BOTH_HZ[1])}})
        self.radio.take_pass(described)
        self.radio.end_pass()
        self.assertEqual(self.downlink(), str(BOTH_HZ[1]))
        # Without one of its own, the satellite's first; on one that it does not have, refused.
        self.radio.take_pass({**described, "frequency_hz": None})
        self.assertEqual(self.downlink(), str(BOTH_HZ[0]))
        self.radio.end_pass()
        self.assertEqual(self.downlink(), str(BOTH_HZ[1]))
        with self.assertRaisesRegex(ValueError, f"does not receive {satellite_sky.WEATHER_NAME}'s images"):
            self.radio.take_pass({**described, "frequency_hz": 137_500_000})
        self.assertEqual((self.downlink(), self.radio.summary()["pass"]), (str(BOTH_HZ[1]), None))

    async def test_meteor_m_stopped_during_a_pass_on_its_own_downlink_gives_the_user_s_back(self):
        await self.on_another_downlink()
        self.radio.configure_plugin({"id": "meteor", "run": False})
        self.assertIsNone(self.radio.summary()["pass"])
        self.assertEqual((self.downlink(), self.plugin("meteor")["state"]), (str(BOTH_HZ[0]), "off"))
        self.assert_home()

    async def test_an_imaging_pass_refused_once_begun_gives_the_user_s_downlink_back(self):
        with mock.patch.object(self.radio._plugins, "_start", side_effect=ValueError("a test")):
            with self.assertRaisesRegex(ValueError, "^a test$"):
                await self.on_another_downlink()
        self.assertEqual((self.downlink(), self.radio.summary()["reserved"]), (str(BOTH_HZ[0]), None))
        self.assert_home()

    async def test_radiolack_closed_during_an_imaging_pass_saves_the_user_s_downlink(self):
        await self.on_another_downlink()
        self.engine.close()
        await self.engine.wait_closed()
        self.assertEqual(self.store.load(SETTINGS_FILE)["plugins"]["meteor"]["downlink"], str(BOTH_HZ[0]))

    async def test_a_pass_skipped_is_said_in_meteor_m_s_journal_while_it_runs(self):
        self.radio.pass_skipped({"number": satellite_sky.NUMBER, "name": "Unseen", "rise_s": 0.0, "why": "nothing"})
        self.radio.configure_plugin({"id": "meteor", "run": True})
        self.radio.pass_skipped({"number": satellite_sky.NUMBER, "name": satellite_sky.WEATHER_NAME,
                                 "rise_s": 1_800_000_000.0, "why": "another pass holds its receiver"})
        self.assertIn(f"{satellite_sky.WEATHER_NAME}'s pass of 08:00 UTC is skipped: another pass holds its receiver",
                      self.says("meteor"))
        self.assertFalse(any("Unseen" in each for each in self.says("meteor")))
        with self.assertRaisesRegex(ValueError, "names its satellite"):
            self.radio.pass_skipped({"name": 3, "rise_s": 0.0, "why": ""})

    async def test_a_pass_whose_receiver_gives_nothing_says_so_at_its_set(self):
        nothing = (f"{satellite_sky.WEATHER_NAME}'s pass brought nothing: its receiver gave no samples "
                   "(connection refused)")
        with captured_log() as log:
            self.radio.take_pass(await self.taken(set_s=time.time() + 0.5))     # its receiver there
            await eventually(lambda: self.radio.summary()["pass"] is None)
            await self.receiver_gone()
            self.radio.take_pass(await self.taken())
            self.radio.end_pass()                                               # skipped before its set
            self.assertNotIn(nothing, self.says("meteor"))
            self.radio.take_pass(await self.taken(set_s=time.time() + 0.3))
            await eventually(lambda: self.radio.summary()["pass"] is None)
        self.assertEqual(self.says("meteor").count(nothing), 1)
        self.assertEqual(log.left_out, [nothing])

    async def test_a_pass_taken_back_at_a_set_planned_again_a_little_sooner_has_set(self):
        # Planned at another moment, a set moves within EDGE_S: the scheduler may take the pass back just before.
        await self.receiver_gone()
        described = await self.taken()
        for before_s, said in ((orbits.EDGE_S * 2, 0), (orbits.EDGE_S / 2, 1)):
            with self.subTest(before_s=before_s):
                self.radio.take_pass(described)
                with mock.patch("time.time", lambda: described["set_s"] - before_s):
                    self.radio.end_pass()
                self.assertEqual(sum("brought nothing" in each for each in self.says("meteor")), said)

    async def test_meteor_m_stopped_during_its_pass_gives_the_receiver_back(self):
        self.radio.take_pass(await self.taken())
        self.radio.configure_demod({"mode": "USB"})     # within the pass's span
        self.radio.configure_plugin({"id": "meteor", "run": False})
        self.assertIsNone(self.radio.summary()["pass"])
        self.assert_home()

    async def test_an_imaging_pass_that_the_receiver_does_not_tune_to_leaves_it_to_its_plugin(self):
        # Behind a satellite's LNB, the receiver tunes above its oscillator alone.
        await self.receiver_known()
        self.radio.configure({"converter": "down", "converter_lo_hz": 9.75e9})
        self.radio.configure_plugin({"id": "probe_reserving", "reserve": True, "settings": {"centre_hz": 10.2e9}})
        self.radio.configure_recording({"audio": True})
        with self.assertRaisesRegex(ValueError, "^Meteor-M cannot reserve the receiver: the receiver tunes from 9774"):
            self.radio.take_pass(await self.taken())
        self.assertIsNotNone(self.radio.recording_state()["audio"])
        summary = self.radio.summary()
        self.assertEqual((summary["reserved"], summary["plugins"], summary["pass"]),
                         ("probe_reserving", ["probe_reserving"], None))
        self.assertEqual(self.span(), (10.2e9, probe_plugins.RESERVED_RATES_HZ[0]))

    async def test_meteor_m_s_end_during_its_pass_stays_out_of_the_problem_reports(self):
        # Stopped by the user, its receiver refusing to come back, for the plugin that held it too, then by an
        # error of its own.
        self.radio.configure_plugin({"id": "probe_reserving", "reserve": True, "settings": {"centre_hz": 433e6}})
        with captured_log() as log:
            self.radio.take_pass(await self.taken())
            with mock.patch.object(self.radio, "_configure", side_effect=ValueError("a test")):
                self.radio.configure_plugin({"id": "meteor", "run": False})
            self.assertIsNone(self.radio.summary()["pass"])
            with mock.patch.object(meteor.MeteorDecoder, "process", side_effect=RuntimeError("a test")):
                self.radio.take_pass(await self.taken())
                await eventually(lambda: self.radio.summary()["pass"] is None)
        self.assertEqual(log.left_out, ["the receiver did not come back after its reservation: a test",
                                        "Reserving probe did not take its receiver back after the pass: "
                                        "Reserving probe cannot reserve the receiver: a test",
                                        "plugin meteor stopped"])
        self.assertEqual(self.plugin("meteor")["why"], "RuntimeError: a test")

    async def test_what_goes_wrong_with_meteor_m_during_its_pass_stays_out_of_the_problem_reports(self):
        # Its channel's recording fails, then the receiver, known at last, refuses a client's reservation.
        await self.elements_in()
        with captured_log() as log:
            with mock.patch.object(recordings.ChannelRecording, "_consume", side_effect=RuntimeError("a test")):
                self.radio.configure_plugin({"id": "meteor", "reserve": True, "settings": {"keep_iq": True}})
                await eventually(lambda: self.plugin("meteor")["channel_iq_stopped"] is not None)
            self.engine.receivers[self.radio.source.settings_key] = self.radio.receiver_settings()
            self.radio._settings_key = "unknown"        # as before a receiver tells which it is
            with mock.patch.object(self.radio, "_reserve_receiver", side_effect=ValueError("a test")):
                self.radio._identified()
        self.assertEqual(log.left_out, ["the recording stopped on an error",
                                        "meteor's channel's recording stopped: a disk error "
                                        "(an unexpected error, which Radiolack's error output gives)",
                                        "the receiver is no longer reserved: a test"])
        self.assertIsNone(self.radio.summary()["pass"])

    async def test_meteor_m_reserves_the_receiver_by_hand_for_a_pass_under_way_alone(self):
        await self.elements_in()
        self.radio.configure_plugin({"id": "meteor", "reserve": True})
        held = self.radio.summary()["pass"]
        self.assertEqual((held["number"], held["by_hand"]), (satellite_sky.NUMBER, True))
        self.assertGreater(held["set_s"], time.time())
        with self.assertRaisesRegex(ValueError, "taken by .*'s pass"):
            self.radio.configure_plugin({"id": "meteor", "settings": {"downlink": "137100000"}})
        # The scheduler leaves it until its set.
        self.engine.scheduler.tick()
        self.assertIsNotNone(self.radio.summary()["pass"])
        self.radio.configure_plugin({"id": "meteor", "reserve": False})
        self.assertEqual(self.span(), (CENTRE_HZ, RATE_HZ))
        # Its satellite below the horizon: refused, the scheduler taking the passes to come.
        self.set_elements(time.time() + 3 * 3600)
        await eventually(lambda: self.engine.sky.elements[satellite_sky.NUMBER].epoch.timestamp()
                         > time.time() + 3600)
        with self.assertRaisesRegex(ValueError, "during a pass under way alone"):
            self.radio.configure_plugin({"id": "meteor", "reserve": True})
        self.assertIsNone(self.radio.summary()["reserved"])

    async def test_a_pass_received_by_hand_already_is_not_skipped_once_its_satellite_is_ticked(self):
        await self.elements_in()
        self.radio.configure_plugin({"id": "meteor", "reserve": True})
        self.engine.configure_schedule({"auto": {"number": satellite_sky.NUMBER, "radio": self.radio.id,
                                                 "min_elevation_deg": 0}})
        await self.engine.scheduler.planned_now()
        self.engine.scheduler.tick()
        first = self.engine.scheduler.state()["passes"][0]
        self.assertEqual((first["state"], first["why"]), ("scheduled", None))
        self.assertTrue(self.radio.summary()["pass"]["by_hand"])
        self.assertFalse([each for each in self.says("meteor") if "skipped" in each])
        # Its user's still, who gives the receiver back when they like.
        self.radio.configure_plugin({"id": "meteor", "reserve": False})
        self.engine.scheduler.tick()
        self.assertIsNone(self.radio.summary()["pass"])
        self.assert_home()

    async def test_a_computer_that_slept_through_the_set_gives_the_receiver_back_as_it_wakes(self):
        # By hand: no scheduler looks at the clock for it.
        await self.elements_in()
        with mock.patch("radiolack.radio.PASS_CHECK_S", 0.05):
            self.radio.configure_plugin({"id": "meteor", "reserve": True})
            await asyncio.sleep(0.2)
            clock, slept_s = time.time, self.radio.summary()["pass"]["set_s"] - time.time() + 60
            self.assertGreater(slept_s, 120)        # its timers stood still meanwhile
            with mock.patch("time.time", lambda: clock() + slept_s):
                await eventually(lambda: self.radio.summary()["pass"] is None)
        self.assertIsNone(self.radio.summary()["reserved"])
        self.assert_home()

    async def test_given_at_start_meteor_m_waits_for_the_passes_holding_no_receiver(self):
        self.radio.start_given_plugin("meteor")
        self.assertIn("meteor", self.radio.summary()["plugins"])
        self.assertIsNone(self.radio.summary()["reserved"])


class SetPassCase(PassCase):
    """Imaging passes that the engine's scheduler takes and that set seconds
    later, the receiver then back at 144 MHz, Meteor-M's channel out of its
    span."""

    WEATHER = True
    HIGHEST_IN_S = -3600.0      # long over: older elements never replace those of the passes that follow
    SETS_IN_S = 4.0
    TICK_S = schedule.TICK_S

    async def asyncSetUp(self):
        self.enterContext(mock.patch.object(core, "IDLE_EVERY_S", 0.1))
        self.enterContext(mock.patch.object(meteor, "LOOK_EVERY_S", 0.1))
        self.enterContext(mock.patch.object(meteor, "decode_pass", self.decoded))
        self.began: list[float] = []        # when each pass decoded began, by its recording
        await super().asyncSetUp()

    def decoded(self, spool, rate, tell, lines):
        """An image of the pass, whose signal the fake receiver does not send."""
        self.began.append(spool.started_s)
        return (core.Picture(f"{spool.started_s:.3f}", spool.started_s, "Test", np.full((8, 4, 3), 90, np.uint8), 8),
                {"says": f"{spool.satellite}, an image"})

    async def pass_begins(self) -> dict:
        """The scheduler gives the radio a pass that sets SETS_IN_S later."""
        await self.elements_in()
        before = self.engine.sky.elements[satellite_sky.NUMBER]
        self.set_elements(time.time() + self.SETS_IN_S - satellite_sky.SETS_AFTER_S)
        await eventually(lambda: self.engine.sky.elements[satellite_sky.NUMBER] is not before)
        await self.engine.scheduler.planned_now()
        # Scheduled again, for the scheduler: a rise so close to the pass before is that pass.
        self.engine.configure_schedule({"pass": {"number": satellite_sky.NUMBER, "on": True,
                                                 "rise_s": self.engine.scheduler.planned[0].rise_s}})
        self.engine.scheduler.tick()
        self.assertEqual(self.radio.summary()["reserved"], "meteor")
        return self.radio.summary()["pass"]

    def files(self, pattern: str) -> list[Path]:
        return sorted((self.folder / "recordings").glob(pattern))


class SetPassTest(SetPassCase):
    """While an interface is open."""

    async def test_each_pass_gives_its_image_after_its_set_with_the_receiver_back_home(self):
        self.engine.configure_schedule({"auto": {"number": satellite_sky.NUMBER, "radio": self.radio.id,
                                                 "min_elevation_deg": 0}})
        self.radio.configure_plugin({"id": "meteor", "settings": {"keep_iq": True}})
        first = await self.pass_begins()
        await eventually(lambda: self.plugin("meteor")["channel_iq"] is not None)
        await eventually(lambda: self.radio.summary()["pass"] is None)
        self.assertGreaterEqual(time.time(), first["set_s"] - orbits.EDGE_S)    # planned again since, to that much
        self.assertEqual(self.span(), (CENTRE_HZ, RATE_HZ))
        # Nothing asked for, no interface open: its image is written, and its channel's recording ends.
        await eventually(lambda: len(self.files("*_meteor_*.png")) == 1)
        entry = self.plugin("meteor")
        self.assertEqual((entry["state"], entry["channel_iq"]), ("waiting", None))
        self.assertRegex(entry["why"], "lies outside the span$")
        run = self.radio._plugins._runs["meteor"]
        [image] = run.results.images()
        await eventually(lambda: run.results.images()[0]["saved"])
        self.assertNotIn("decoding", run.results.live(None, 0)[0])
        self.assertEqual(self.says("meteor")[-1], f"{satellite_sky.WEATHER_NAME}, an image")
        self.assertEqual(len(self.files("*.sigmf-data")), 1)
        kept = self.files("*.sigmf-data")[0].stat().st_size
        # The same satellite's next pass starts its own, decoded too though its receiver stops before its set.
        second = await self.pass_begins()
        await eventually(lambda: len(self.files("*.sigmf-data")) == 2)
        self.fake.sending = False
        await eventually(lambda: self.radio.summary()["pass"] is None)
        await eventually(lambda: len(self.files("*_meteor_*.png")) == 2)
        self.assertIsNone(self.plugin("meteor")["channel_iq"])
        self.assertEqual(self.files("*.sigmf-data")[0].stat().st_size, kept)
        [first_s, second_s] = self.began
        self.assertEqual(first_s, image["started_s"])
        self.assertLess(first_s, first["set_s"])
        self.assertTrue(first["set_s"] < second_s < second["set_s"])

    async def test_a_pass_that_the_disk_has_no_room_for_stays_out_of_the_problem_reports(self):
        self.engine.configure_schedule({"auto": {"number": satellite_sky.NUMBER, "radio": self.radio.id,
                                                 "min_elevation_deg": 0}})
        self.radio.configure_plugin({"id": "meteor", "settings": {"keep_iq": True}})
        with mock.patch.object(recordings, "MIN_FREE_BYTES", 2 ** 62), captured_log() as log:
            await self.pass_begins()
            await eventually(lambda: self.plugin("meteor")["channel_iq_stopped"] is not None)
            await eventually(lambda: self.radio.summary()["pass"] is None)
            await eventually(lambda: self.plugin("meteor")["image_problem"] is not None)
        self.assertEqual(log.left_out, [f"meteor's channel's recording stopped: {NO_SPACE}",
                                        "an image of meteor was not saved: "
                                        "less than 2 GiB would stay free on its disk"])
        self.assertEqual(self.files("*"), [])


class ClosedReceiverTest(SetPassCase):
    """Imaging passes while no interface is open: the receiver opened for
    each, then closed once its image is decoded and saved."""

    async def asyncSetUp(self):
        self.enterContext(mock.patch.object(host, "REST_AFTER_S", 0.3))
        self.decodes = threading.Event()        # what a pass's decoding waits for
        self.addCleanup(self.decodes.set)
        await super().asyncSetUp()
        await self.elements_in()
        self.engine.configure_schedule({"auto": {"number": satellite_sky.NUMBER, "radio": self.radio.id,
                                                 "min_elevation_deg": 0}})
        self.engine.unsubscribe(self.subscription)
        await self.closed()

    def source(self) -> Source:
        return RtlTcpSource(LOOPBACK, self.fake.port, centre_hz=CENTRE_HZ, sample_rate_hz=RATE_HZ, settle_s=0.1,
                            idle_s=0.3)

    def decoded(self, spool, rate, tell, lines):
        self.decodes.wait(20)
        return super().decoded(spool, rate, tell, lines)

    async def closed(self) -> None:
        await eventually(lambda: self.fake.open_connections == 0)

    async def stays_open(self) -> None:
        """Longer than the plugin's rest and the source's wait together."""
        await eventually(lambda: self.fake.open_connections == 1)
        connections = self.fake.connections
        for _ in range(30):
            await asyncio.sleep(0.05)
            self.assertEqual((self.fake.open_connections, self.fake.connections), (1, connections))

    async def pass_over(self) -> None:
        await self.pass_begins()
        await eventually(lambda: self.fake.open_connections == 1)
        await eventually(lambda: self.radio.summary()["pass"] is None)

    def images(self) -> list[dict]:
        return self.radio._plugins._runs["meteor"].results.images()

    async def test_the_receiver_closes_once_the_image_is_saved_and_the_next_pass_opens_it(self):
        await self.pass_over()
        await eventually(lambda: self.says("meteor")[-1].endswith("decoding"))
        await self.stays_open()         # while the image is being decoded
        self.assertEqual(self.files("*_meteor_*.png"), [])
        self.decodes.set()
        await self.closed()
        self.assertEqual([image["saved"] for image in self.images()], [True])
        self.assertEqual(len(self.files("*_meteor_*.png")), 1)
        self.assertEqual(self.span(), (CENTRE_HZ, RATE_HZ))
        # An interface opened since finds the image in Meteor-M's tab, and closes the receiver again as it goes.
        interface = self.engine.subscribe()
        self.radio.configure_plugin({"results": ["meteor"]}, interface)
        results = await message_where(interface, state("plugin_results", lambda message: message.get("images")))
        self.assertEqual([image["number"] for image in results["images"]], [self.images()[0]["number"]])
        self.radio.configure_plugin({"id": "meteor", "image": results["images"][0]["number"]}, interface)
        image = await message_where(interface, state("plugin_image"))
        self.assertTrue(image["data"])
        await self.stays_open()
        self.engine.unsubscribe(interface)
        await self.closed()
        # The next pass opens it by itself, at its rise, decoded and saved too, then it closes.
        self.assertFalse(self.radio._plugins.running)
        await self.pass_begins()
        self.assertTrue(self.radio._plugins.running)
        await eventually(lambda: self.radio.summary()["pass"] is None)
        await self.closed()
        self.assertEqual([image["saved"] for image in self.images()], [True, True])
        self.assertEqual(len(self.files("*_meteor_*.png")), 2)

    async def test_the_receiver_stays_open_while_the_image_is_being_saved(self):
        self.decodes.set()
        save, written = self.radio._plugins._save_image, asyncio.Event()

        async def slowly(*args: object) -> None:
            await written.wait()
            await save(*args)

        with mock.patch.object(self.radio._plugins, "_save_image",
                               lambda *args: asyncio.ensure_future(slowly(*args))):
            await self.pass_over()
            await eventually(self.images)
            await self.stays_open()
            self.assertEqual([image["saved"] for image in self.images()], [False])
            written.set()
            await self.closed()
        self.assertEqual([image["saved"] for image in self.images()], [True])

    async def test_an_image_not_saved_closes_the_receiver_too(self):
        self.decodes.set()
        self.radio.configure_plugin({"id": "meteor", "settings": {"save_all": False}})
        await self.pass_over()
        await self.closed()
        self.assertEqual([image["saved"] for image in self.images()], [False])

    async def test_what_the_user_runs_keeps_the_receiver_open_after_the_pass(self):
        self.decodes.set()
        await self.pass_over()
        await self.closed()
        for name, turn in (
                ("a plugin", lambda on: self.radio.configure_plugin({"id": "probe_reserving", "run": on})),
                ("a scan", lambda on: self.radio.configure_scanner({"scan": "signals" if on else None})),
                ("a recording", lambda on: self.radio.configure_recording({"audio": on})),
                ("Meteor-M", lambda on: self.radio.configure_plugin({"id": "meteor", "run": on}))):
            with self.subTest(name=name):
                turn(True)
                await self.stays_open()
                turn(False)
                await self.closed()

    async def test_meteor_m_started_by_the_user_before_the_pass_keeps_it_open(self):
        self.decodes.set()
        self.radio.configure_plugin({"id": "meteor", "run": True})
        await self.pass_over()
        await eventually(lambda: [image["saved"] for image in self.images()] == [True])
        await self.stays_open()


class MayReadTest(unittest.TestCase):
    """The receivers that a source may read until it tells which it does."""

    def test_a_device_given_without_its_serial_number_may_be_any_of_its_driver(self):
        for args, receiver, may in (("driver=test", "soapy test 0001", True),
                                    ("driver=test,index=1", "soapy test 0001", True),
                                    ("driver=test", "soapy tests 0001", False),
                                    ("driver=test,serial=0002", "soapy test 0001", False),
                                    ("driver=rtlsdr", "rtl_sdr 0001", False)):
            with self.subTest(args=args, receiver=receiver):
                self.assertIs(may_read({"kind": "soapy", "args": args}, receiver), may)

    def test_the_other_sources_tell_theirs(self):
        self.assertFalse(may_read({"kind": "rtl_sdr", "device": "0"}, "rtl_sdr 0001"))
        self.assertFalse(may_read({"kind": "synthetic"}, "soapy test 0001"))


class UnnamedReceiverCase(PassCase):
    """A SoapySDR device that Radiolack was given by its driver alone, as
    the service's command gives it, no interface open: it opens for the
    pass of the satellite ticked on it, and tells its serial number then."""

    KEY = "soapy test 0001"
    SERIAL = "0001"             # of the device plugged in

    async def asyncSetUp(self):
        self.soapy = self.enterContext(stand_in_soapysdr())
        self.soapy.add("test", serial=self.SERIAL, rates_hz=(RATE_HZ, 2_400_000.0), formats=("CS8", "CF32"))
        await super().asyncSetUp()
        await self.elements_in()
        await self.engine.scheduler.planned_now()

    def client(self) -> Subscription:
        return Subscription({}, 1)      # which no radio serves

    def source(self) -> Source:
        # What Radiolack saved while an interface was open, before it started again.
        self.store.save(SETTINGS_FILE, {
            "receivers": {self.KEY: {
                "source": {"centre_hz": CENTRE_HZ, "sample_rate_hz": RATE_HZ, "ppm": 2.5},
                "demod": {"frequency_hz": VFO_HZ, "mode": "AM"}}},
            "schedule": {"auto": [Auto(satellite_sky.NUMBER, self.KEY, 0.0, record_audio=not self.WEATHER).stored()]}})
        return SoapySource("driver=test", settle_s=0.0, retry_s=(0.01, 0.05))

    async def opened(self) -> None:
        """The scheduler gives the radio the pass, for which it opens the
        device, which tells its serial number."""
        self.assertEqual(self.radio.source.settings_key, "soapy driver=test")
        self.assertEqual(self.engine.scheduler.state()["auto"][0]["radio"], self.radio.id)
        self.engine.scheduler.tick()
        self.assertEqual(self.radio.summary()["pass"]["number"], satellite_sky.NUMBER)
        await eventually(lambda: self.radio.settings_key == f"soapy test {self.SERIAL}")


class UnnamedReceiverTest(UnnamedReceiverCase):
    async def test_the_pass_that_opens_it_goes_on_with_its_own_settings(self):
        await self.opened()
        await eventually(lambda: self.radio._pass["heard"])
        self.assertEqual(self.radio.state()["ppm"], 2.5)
        for _ in range(2):
            held = self.radio.summary()["pass"]
            self.assertEqual((held["number"], held["by_hand"]), (satellite_sky.NUMBER, False))
            self.assertEqual(self.radio.follow_state()["number"], satellite_sky.NUMBER)
            self.assertEqual(self.span(), (satellite_sky.DOWNLINK_HZ - RATE_HZ / 4, RATE_HZ))
            self.engine.scheduler.tick()        # which leaves it the pass
        # One recording, of the audio that came once it was known.
        await eventually(lambda: self.radio.recording_state()["audio"]["seconds"] > 0)
        self.radio.end_pass()
        self.assert_home()
        await eventually(lambda: [each.suffix for each in (self.folder / "recordings").glob("*")] == [".wav"])


class UnnamedReceiverImagesTest(UnnamedReceiverCase):
    WEATHER = True

    async def test_the_imaging_pass_that_opens_it_goes_on_with_its_own_settings(self):
        await self.opened()
        await eventually(lambda: self.radio._pass["heard"])
        self.assertEqual(self.radio.state()["ppm"], 2.5)
        self.engine.scheduler.tick()
        summary = self.radio.summary()
        self.assertEqual((summary["reserved"], summary["pass"]["by_hand"]), ("meteor", False))
        self.assertEqual(self.span(), (satellite_sky.WEATHER_DOWNLINK_HZ + 256_000, RATE_HZ))
        await eventually(lambda: any("rose: recording" in each for each in self.says("meteor")))
        said = self.says("meteor")
        self.assertEqual([len([each for each in said if words in each])
                          for words in ("takes the receiver until", "rose: recording")], [1, 1])
        self.radio.end_pass()
        self.assert_home()

    async def test_the_imaging_pass_that_opens_it_is_skipped_where_its_own_settings_refuse_it(self):
        # As behind a converter that they name, out of the pass's reach.
        why = "Meteor-M cannot reserve the receiver: a test"
        with captured_log() as log, mock.patch.object(self.radio, "_check_tunes",
                                                      side_effect=[None, ValueError("a test")]):
            await self.opened()
            self.engine.scheduler.tick()
        self.assertIsNone(self.radio.summary()["pass"])
        self.assert_home()
        first = self.engine.scheduler.state()["passes"][0]
        self.assertEqual((first["state"], first["why"], first["refused"]), ("skipped", "refused", why))
        self.assertEqual((len(log.left_out), log.reported), (1, []))
        self.assertRegex(log.left_out[0], f"is skipped: {why}$")
        self.assertRegex(self.says("meteor")[-1], f"is skipped: {why}$")


class UnnamedReceiverDownlinkTest(UnnamedReceiverCase):
    WEATHER = True

    async def test_the_user_s_downlink_comes_back_after_the_pass_that_opens_it(self):
        self.engine.edit_satellites({"action": "change", "number": satellite_sky.NUMBER, "frequencies": [
            {"frequency_hz": each, "direction": "downlink", "mode": "OQPSK", "use": "lrpt"} for each in BOTH_HZ]})
        self.engine.configure_schedule({"auto": {"number": satellite_sky.NUMBER, "frequency_hz": BOTH_HZ[1]}})
        await self.engine.scheduler.planned_now()
        await self.opened()
        await eventually(lambda: self.radio._pass["heard"])
        meteor = self.plugin("meteor")
        self.assertEqual((meteor["settings"]["downlink"], self.radio.summary()["pass"]["number"]),
                         (str(BOTH_HZ[1]), satellite_sky.NUMBER))
        self.assertEqual(self.radio.plugin_settings()["meteor"]["downlink"], str(BOTH_HZ[0]))
        self.assertEqual(self.span(), (BOTH_HZ[1] + 256_000, RATE_HZ))
        self.radio.end_pass()
        self.assertEqual(self.plugin("meteor")["settings"]["downlink"], str(BOTH_HZ[0]))
        self.assert_home()


class AnotherReceiverTest(UnnamedReceiverCase):
    SERIAL = "0002"

    async def test_one_that_is_not_the_satellite_s_gives_the_pass_back(self):
        with captured_log() as log:
            await self.opened()
            self.engine.scheduler.tick()
        self.assertIsNone(self.radio.summary()["pass"])
        first = self.engine.scheduler.state()["passes"][0]
        self.assertEqual((first["state"], first["why"], first["radio"]), ("skipped", "receiver", None))
        self.assertEqual(len(log.left_out), 1)
        self.assertRegex(log.left_out[0], "is skipped: its receiver is not there$")


if __name__ == "__main__":
    unittest.main()
