"""Tests for a radio in a process of its own (radioproc.py, radioproxy.py;
later-milestones.md, section 5, Processes): the messages' framing, and an
engine whose radios after the first run in processes of their own, on the
simulated band or the fake rtl_tcp program, never a receiver."""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import json
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from radiolack import radioproc
from radiolack.demod import FRAME_KIND_AUDIO
from radiolack.engine import Engine, Subscription
from radiolack.keptscans import KeptScans
from radiolack.plugins import PLUGINS, ax25, ism
from radiolack.plugins.meteor import MIN_PASS_S
from radiolack.radioproc import FRAME, STUCK_EXIT, Channel
from radiolack.radioproxy import CLOSE_S, RadioProcess
from radiolack.recordings import WAV_HEADER
from radiolack.report import unreported
from radiolack.schedule import Auto
from radiolack.server import _apply_command
from radiolack.sources import Sources
from radiolack.spectrum import FRAME_HEADER, FRAME_KIND_SPECTRUM
from radiolack.store import SETTINGS_FILE, Store
from tests import (acars_modulator, afsk_modulator, ais_modulator, fake_rtl_tcp, flex_modulator, ft8_modulator,
                   ism_modulator, pocsag_modulator, probe_plugins, satellite_sky, test_aivdm)
from tests.test_adsb import beast_frames
from tests.test_engine import ready_messages
from tests.test_satellites_plugin import needs_sgp4
from tests.fakes import (FAKE_RTL_TCP, STAND_IN_SOAPYSDR, CapturedLog, FakeRtlTcpRuns, FakeSource, captured_log,
                         plug_usb_device, stand_in_soapysdr, watch_report)

WAIT_S = 20.0       # for a radio's process to start and answer, on a busy computer


async def message_where(subscription: Subscription, wanted: Callable[[object], bool],
                        timeout: float = WAIT_S) -> object:
    """The first message for ``subscription`` that ``wanted`` accepts."""
    deadline = time.monotonic() + timeout
    while True:
        message = await asyncio.wait_for(subscription.get(), max(0.01, deadline - time.monotonic()))
        if message is None:
            raise AssertionError("the engine stopped")
        if wanted(message):
            return message


def state(kind: str, test: Callable[[dict], bool] = lambda _: True) -> Callable[[object], bool]:
    return lambda message: isinstance(message, dict) and message.get("type") == kind and test(message)


async def until(condition: Callable[[], bool], timeout: float = WAIT_S) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("not reached in time")
        await asyncio.sleep(0.05)


class ChannelTest(unittest.IsolatedAsyncioTestCase):
    async def connected(self) -> tuple[Channel, Channel]:
        ours, theirs = socket.socketpair()
        one = Channel(*await asyncio.open_connection(sock=ours))
        other = Channel(*await asyncio.open_connection(sock=theirs))
        self.addCleanup(one.close)
        self.addCleanup(other.close)
        return one, other

    async def test_messages_cross_with_their_data_in_order(self):
        one, other = await self.connected()
        one.post({"op": "states", "states": {}})
        one.post({"op": "data", "kind": "frame", "clients": [1]}, b"\x01\x02\x03")
        self.assertEqual(await other.receive(), ({"op": "states", "states": {}}, b""))
        self.assertEqual(await other.receive(), ({"op": "data", "kind": "frame", "clients": [1]}, b"\x01\x02\x03"))
        one.close()
        self.assertIsNone(await other.receive())

    async def test_a_message_that_breaks_the_framing_is_refused(self):
        one, other = await self.connected()
        one._writer.write(FRAME.pack(1 << 30, 0))
        with self.assertRaises(ValueError):
            await other.receive()
        one, other = await self.connected()
        text = b'["no operation"]'
        one._writer.write(FRAME.pack(len(text), 0) + text)
        with self.assertRaises(ValueError):
            await other.receive()


class FollowTest(unittest.TestCase):
    """The parent's copy of a scan that a radio's process runs."""

    def entry(self, **changes) -> dict:
        scan = KeptScans().start("Far", 1000.0, 144e6, 146e6, False, None)
        return {**scan.stored(), "id": 7, **changes}

    def test_a_followed_scan_joins_under_an_id_of_its_own_and_keeps_its_name(self):
        kept = KeptScans()
        kept.start("Here", 500.0, 430e6, 440e6, False, None)

        def far() -> dict:
            return next(summary for summary in kept.summaries() if summary["id"] == 2)
        self.assertTrue(kept.follow((2, 7), self.entry()))
        self.assertEqual((far()["name"], far()["ended"]), ("Far", None))
        kept.rename(2, "Renamed")
        channels = [{"frequency_hz": 145_000_000, "first_s": 1001, "last_s": 1002, "searches": 2,
                     "margin_db": 12.0, "open_s": 0.0}]
        self.assertTrue(kept.follow((2, 7), self.entry(passes=1, channels=channels)))
        self.assertEqual((far()["name"], far()["passes"], far()["channels"]), ("Renamed", 1, 1))
        self.assertTrue(kept.follow((2, 7), self.entry(ended="stopped", end_s=1010)))
        self.assertEqual(far()["ended"], "stopped")
        self.assertEqual([scan.name for scan in kept.running], ["Here"])
        # Once ended it is no longer followed: a later message starts nothing.
        self.assertFalse(kept.follow((2, 7), self.entry(ended="stopped", end_s=1010)))
        self.assertEqual(len(kept), 2)

    def test_an_entry_that_is_not_valid_changes_nothing(self):
        kept = KeptScans()
        with self.assertLogs("radiolack.keptscans", "WARNING"):
            self.assertFalse(kept.follow((2, 7), {"id": 7}))
        self.assertEqual(len(kept), 0)


class RadioProcessTest(unittest.IsolatedAsyncioTestCase):
    """An engine whose first radio reads a fake source, and whose other
    radios run in processes of their own."""

    async def asyncSetUp(self):
        watch_report(self)
        self.runs = FakeRtlTcpRuns(self)    # also where a radio's process imports from
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = Store(self.root / "config")
        self.engine = self.started()

    def started(self, given: bool = True, plugins: tuple[str, ...] = ()) -> Engine:
        """An engine whose first radio reads a fake source, or without
        ``given`` the source used last, offering ``plugins``."""
        engine = Engine(FakeSource() if given else None, sources=Sources(rtl_tcp_program=FAKE_RTL_TCP, usb_devices=self.root / "usb"),
                        store=self.store, recordings=self.root / "recordings", radio_processes=True,
                        save_delay_s=0.05, plugins=plugins)
        task = asyncio.ensure_future(engine.run())

        async def stop() -> None:
            engine.close()
            await asyncio.wait_for(engine.wait_closed(), WAIT_S)
            await asyncio.wait_for(task, WAIT_S)
        self.addAsyncCleanup(stop)
        return engine

    async def shown(self, described: dict) -> tuple[RadioProcess, Subscription]:
        subscription = self.engine.subscribe()
        radio = self.engine.add_radio(described)
        self.assertIsInstance(radio, RadioProcess)
        self.engine.configure_radios({"id": radio.id}, subscription)
        await message_where(subscription, state("source", lambda message: message["kind"] == described["kind"]
                                                and message["status"] == "streaming"))
        return radio, subscription

    async def test_an_added_radio_runs_in_its_process_and_sends_its_states_frames_and_audio(self):
        radio, subscription = await self.shown({"kind": "synthetic"})
        self.assertNotEqual(radio._process.pid, os.getpid())
        frame = await message_where(subscription, lambda message: isinstance(message, bytes)
                                    and message[0] == FRAME_KIND_SPECTRUM)
        source = radio.state()
        self.assertEqual(FRAME_HEADER.unpack_from(frame)[4], source["centre_in_use_hz"])
        radio.set_audio(subscription, True)
        await message_where(subscription, lambda message: isinstance(message, bytes) and message[0] == FRAME_KIND_AUDIO)
        # A change acknowledged with its new settings, and a refusal to the interface that asked.
        radio.configure_demod({"mode": "AM"}, subscription, 5)
        demod = await message_where(subscription, state("demod", lambda message: message["acknowledged"] == 5))
        self.assertEqual(demod["mode"], "AM")
        radio.configure_demod({"mode": "no such mode"}, subscription, 6)
        error = await message_where(subscription, state("error"))
        self.assertEqual(error["command"], "demod")
        # The radios' list names it, with what it reads.
        self.assertEqual([(entry["id"], entry["kind"], entry["status"])
                          for entry in self.engine.radios_state()["radios"]],
                         [(1, "test", "streaming"), (2, "synthetic", "streaming")])

    async def test_a_refusal_reaches_the_interface_that_asked_whatever_it_asked(self):
        radio, subscription = await self.shown({"kind": "synthetic"})
        first, another = self.engine.subscribe(), self.engine.subscribe()
        self.engine.configure_radios({"id": radio.id}, another)
        for kind in ("source", "demod", "scanner", "recording", "carrier", "calibration", "devices", "rtl_devices",
                     "plugin", "follow", "drm"):
            with self.subTest(command=kind):
                text = json.dumps({"type": kind, **({"kind": "nothing"} if kind == "source" else {"nothing": 1})})
                # At once on the first radio, and with the same reason, a moment later, on one in its process.
                _, why = _apply_command(self.engine, first, mock.Mock(), text)
                self.assertIsNotNone(why)
                self.assertEqual(_apply_command(self.engine, subscription, mock.Mock(), text), (kind, None))
                error = await message_where(subscription, state("error"), timeout=5.0)
                self.assertEqual((error["command"], error["message"]), (kind, why))
        self.assertFalse([message for message in ready_messages(another) if state("error")(message)])

    async def test_its_plugins_run_in_its_process_with_their_settings_saved_here(self):
        self.engine.close()
        self.engine = self.started(plugins=probe_plugins.NAMES)
        radio, subscription = await self.shown({"kind": "synthetic"})

        def probe(message: dict) -> dict:
            return next(entry for entry in message["plugins"] if entry["id"] == "probe")
        radio.configure_plugin({"id": "probe", "settings": {"every": 3}, "run": True}, subscription)
        await message_where(subscription, state("plugins", lambda message: probe(message)["state"] == "running"))
        radio.configure_plugin({"results": ["probe"]}, subscription)
        results = await message_where(subscription, state("plugin_results", lambda message: bool(message["messages"])))
        self.assertEqual(results["id"], "probe")
        self.assertTrue(all(message["fields"]["block"] % 3 == 0 for message in results["messages"]))
        [receiver] = results["entities"]
        self.assertEqual(receiver["fields"]["rate_hz"], radio.state()["sample_rate_hz"])
        # Its geometry crosses the process intact.
        self.assertEqual(receiver["fields"]["geometry"], probe_plugins.GEOMETRY)
        # A refusal reaches the interface that asked.
        radio.configure_plugin({"id": "nothing", "run": True}, subscription)
        error = await message_where(subscription, state("error"))
        self.assertEqual((error["command"], error["message"]), ("plugin", "unknown plugin: nothing"))
        self.engine.close()
        await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
        saved = self.store.load(SETTINGS_FILE)
        self.assertEqual(saved["radios"][0]["plugins"]["probe"], {"every": 3, "label": "one", "fail": False})

    async def test_a_plugin_of_several_channels_runs_in_its_process_on_its_band_plan(self):
        # Several channels for one plugin (plugins.md, FT8 and WSPR's pull request 3): the process reads the band
        # plan that it was sent, which names none of the probe's, and its plugins state carries them.
        self.engine.close()
        self.engine = self.started(plugins=("tests.probe_plugins:CHANNELS",))
        radio, subscription = await self.shown({"kind": "synthetic"})
        radio.configure_plugin({"id": "probe_channels", "run": True}, subscription)
        message = await message_where(subscription, state("plugins", lambda message: message["plugins"][0]["why"]
                                                          == "the band plan names none of its channels"))
        self.assertEqual((message["plugins"][0]["input"], message["plugins"][0]["channels"]), ("channels", []))

    async def test_a_plugin_reserves_its_receiver_in_its_process(self):
        self.engine.close()
        self.engine = self.started(plugins=probe_plugins.NAMES)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "0"})
        home = radio.state()["centre_hz"], radio.state()["sample_rate_hz"]
        radio.configure_plugin({"id": "probe_reserving", "reserve": True}, subscription)
        # The radios' list says which plugin holds it, once tuned for it.
        await until(lambda: radio.summary()["reserved"] == "probe_reserving")
        self.assertEqual(radio.plugins_state()["holder"], "probe_reserving")
        self.assertEqual(radio.summary()["plugins"], ["probe_reserving"])
        self.assertEqual(radio.state()["centre_hz"], 1.09e9)
        self.assertIn(radio.state()["sample_rate_hz"], probe_plugins.RESERVED_RATES_HZ)
        self.assertEqual(self.engine.radios_state()["radios"][1]["reserved"], "probe_reserving")
        # The settings kept here are those of the reservation's start.
        saved = radio.receiver_settings()["source"]
        self.assertEqual((saved["centre_hz"], saved["sample_rate_hz"]), home)
        # A refusal from the parent's command names the plugin.
        radio.configure_demod({"frequency_hz": 145e6}, subscription, 1)
        error = await message_where(subscription, state("error"))
        self.assertEqual((error["command"], error["message"]),
                         ("demod", "the receiver is reserved for Reserving probe: the VFO tunes within its span"))
        # Released from an interface that shows the first radio, the receiver comes back.
        self.engine.configure_radios({"release": radio.id}, self.engine.subscribe())
        await until(lambda: radio.summary()["reserved"] is None)
        self.assertEqual((radio.state()["centre_hz"], radio.state()["sample_rate_hz"]), home)
        self.assertEqual(radio.summary()["plugins"], ["probe_reserving"])

    async def test_a_plugin_records_its_channel_and_decodes_it_again_in_its_process(self):
        self.engine.close()
        self.engine = self.started(plugins=probe_plugins.NAMES)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "0"})
        frequency_hz = radio.state()["centre_hz"] + 50_000.0

        def channel(message: dict) -> dict:
            return next(entry for entry in message["plugins"] if entry["id"] == "probe_channel")
        radio.configure_plugin({"id": "probe_channel", "run": True, "channel_iq": True,
                                "settings": {"frequency_hz": frequency_hz}}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message: (
            channel(message)["channel_iq"] or {}).get("bytes", 0) > 100_000))
        name = channel(plugins)["channel_iq"]["file"]
        self.assertEqual(self.engine.radios_state()["radios"][1]["recording"], ["channel"])
        with self.assertRaisesRegex(ValueError, "^this recording runs"):
            self.engine.configure_recordings({"delete": name}, subscription)
        radio.configure_plugin({"id": "probe_channel", "run": False}, subscription)
        await message_where(subscription, state("plugins", lambda message: channel(message)["state"] == "off"
                                                and channel(message)["channel_iq"] is None))
        # Decoded again from the recordings folder, in the radio's process, to its end.
        radio.configure_plugin({"id": "probe_channel", "run": True, "recording": name}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message: (
            channel(message)["recording"] or {}).get("ended")))
        entry = channel(plugins)
        self.assertEqual((entry["state"], entry["why"], entry["recording"]["name"], entry["recording"]["read"]),
                         ("stopped", "it decoded the recording to its end", name, 1.0))
        # A remote device starts none.
        remote = self.engine.subscribe(device="phone")
        self.engine.configure_radios({"id": radio.id}, remote)
        radio.configure_plugin({"id": "probe_channel", "run": True, "recording": name}, remote)
        error = await message_where(remote, state("error"))
        self.assertEqual((error["command"], error["message"]),
                         ("plugin", "a recording is decoded from this computer alone"))

    async def test_ads_b_shows_the_aircraft_of_the_fake_sky(self):
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "adsb"})
        radio.configure_plugin({"id": "adsb", "reserve": True}, subscription)
        radio.configure_plugin({"results": ["adsb"]}, subscription)
        seen: dict[str, dict] = {}

        def all_placed(message: object) -> bool:
            if isinstance(message, dict) and message.get("type") == "plugin_results":
                for entity in message["entities"]:
                    seen[entity["key"]] = entity["fields"]
            return all({"callsign", "latitude"} <= seen.get(f"{flight.address:06x}", {}).keys()
                       for flight in fake_rtl_tcp.FLIGHTS)
        await message_where(subscription, all_placed, timeout=60)
        self.assertEqual(radio.state()["centre_hz"], fake_rtl_tcp.ADSB_HZ)
        for flight in fake_rtl_tcp.FLIGHTS:
            fields = seen[f"{flight.address:06x}"]
            self.assertEqual(fields["callsign"], flight.callsign)
            # Near where it started: the fake sends a few seconds at most.
            self.assertLess(abs(fields["latitude"] - flight.latitude), 0.05)
            self.assertLess(abs(fields["longitude"] - flight.longitude), 0.05)
        self.assertEqual(set(seen), {f"{flight.address:06x}" for flight in fake_rtl_tcp.FLIGHTS})

    async def test_ads_b_serves_its_frames_in_beast_from_its_process(self):
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "adsb"})
        radio.configure_plugin({"id": "adsb", "reserve": True,
                                "outputs": {"beast": {"on": True, "port": 0}}}, subscription)

        def beast_listening(message: object) -> bool:
            return state("plugins")(message) and any(
                output["name"] == "beast" and output["listening"] is not None
                for entry in message["plugins"] if entry["id"] == "adsb"     # type: ignore[index]
                for output in entry["outputs"])
        plugins = await message_where(subscription, beast_listening)
        adsb_state = next(entry for entry in plugins["plugins"] if entry["id"] == "adsb")   # type: ignore[index]
        port = next(output["listening"] for output in adsb_state["outputs"] if output["name"] == "beast")
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            received = b""
            wanted = {flight.address for flight in fake_rtl_tcp.FLIGHTS}
            deadline = time.monotonic() + 60
            while not wanted <= {int.from_bytes(data[1:4], "big")
                                 for _, _, data in beast_frames(received, partial=True)}:
                self.assertLess(time.monotonic(), deadline, "not every aircraft in time")
                received += await asyncio.wait_for(reader.read(65536), WAIT_S)
        finally:
            writer.close()
        # Every frame a Mode S frame, a short one or a long one.
        self.assertTrue(all(len(data) in (7, 14) for _, _, data in beast_frames(received, partial=True)))

    async def aprs_stations(self, radio: RadioProcess, subscription: Subscription) -> dict[str, dict]:
        """The stations that APRS finds on the "aprs" device, once each
        of its four stations has come with what it sends."""
        radio.configure_plugin({"results": ["aprs"]}, subscription)
        seen: dict[str, dict] = {}

        def all_heard(message: object) -> bool:
            if isinstance(message, dict) and message.get("type") == "plugin_results":
                for entity in message["entities"]:
                    seen[entity["key"]] = entity["fields"]
            return ("latitude" in seen.get("QX0MOB-9", {}) and "temperature_c" in seen.get("QX0WX", {})
                    and "telemetry" in seen.get("QX0TLM", {}) and "latitude" in seen.get("QX0HOM", {}))
        await message_where(subscription, all_heard, timeout=60)
        return seen

    async def test_aprs_decodes_its_channel_of_the_fake_band(self):
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "aprs"})
        radio.configure({"centre_hz": 145_000_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))
        # Its frequency, the band plan's: 144.800 MHz in Europe's.
        radio.configure_plugin({"id": "aprs", "run": True}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message: any(
            entry["id"] == "aprs" and entry["state"] == "running" for entry in message["plugins"])))
        aprs_state = next(entry for entry in plugins["plugins"] if entry["id"] == "aprs")
        self.assertEqual((aprs_state["frequency_hz"], aprs_state["input"]), (144_800_000.0, "channel"))
        seen = await self.aprs_stations(radio, subscription)
        self.assertAlmostEqual(seen["QX0MOB-9"]["latitude"], -31.5, delta=1e-4)
        self.assertEqual(seen["QX0MOB-9"]["mic_e"], "En route")
        self.assertEqual(seen["QX0TLM"]["telemetry"], "Battery 13.2 V, Temp 22 C, A3 0, A4 0, A5 0, on: none")
        # The settings that the band plan gives are not saved.
        self.engine.close()
        await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
        self.assertEqual(self.store.load(SETTINGS_FILE)["radios"][0]["plugins"]["aprs"],
                         {"listen": "channel", "width": "12.5"})

    async def test_ism_decodes_the_fake_band_s_probes_on_its_channel(self):
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "ism"})
        radio.configure({"centre_hz": 434_000_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 434_000_000))
        # Its frequency, the band plan's: 433.920 MHz in Europe's.
        radio.configure_plugin({"id": "ism", "run": True}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message: any(
            entry["id"] == "ism" and entry["state"] == "running" for entry in message["plugins"])))
        ism_state = next(entry for entry in plugins["plugins"] if entry["id"] == "ism")
        self.assertEqual((ism_state["frequency_hz"], ism_state["input"]), (433_920_000.0, "channel"))
        radio.configure_plugin({"results": ["ism"]}, subscription)
        expected = {}
        for sent in ism_modulator.Probes().sent:
            model = {"Nexus": "Nexus-TH", "Oregon Scientific v3 THGR810": "Oregon-THGR810"}[sent.protocol]
            expected[f"{model} {sent.id} ch {sent.values['channel']}"] = sent
        seen: dict[str, dict] = {}

        def all_heard(message: object) -> bool:
            if isinstance(message, dict) and message.get("type") == "plugin_results":
                for entity in message["entities"]:
                    seen[entity["key"]] = entity["fields"]
            return set(expected) <= set(seen)
        await message_where(subscription, all_heard, timeout=60)
        self.assertEqual(set(seen), set(expected))
        for key, sent in expected.items():
            self.assertEqual((seen[key]["temperature_c"], seen[key]["humidity_pct"]),
                             (sent.values["temperature_C"], sent.values["humidity"]))
        # The settings that the band plan gives are not saved; the protocols' boxes are.
        self.engine.close()
        await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
        self.assertEqual(self.store.load(SETTINGS_FILE)["radios"][0]["plugins"]["ism"],
                         {"width": "automatic", **{setting.key: setting.default for setting in ism.PROTOCOL_SETTINGS},
                          "described": "[]"})

    async def test_ais_decodes_the_fake_band_s_stations_on_its_channel(self):
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "ais"})
        radio.configure({"centre_hz": 162_300_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 162_300_000))
        # Its frequency, the band plan's: 162.000 MHz, between AIS 1 and AIS 2.
        radio.configure_plugin({"id": "ais", "run": True}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message: any(
            entry["id"] == "ais" and entry["state"] == "running" for entry in message["plugins"])))
        ais_state = next(entry for entry in plugins["plugins"] if entry["id"] == "ais")
        self.assertEqual((ais_state["frequency_hz"], ais_state["input"]), (162_000_000.0, "channel"))
        radio.configure_plugin({"results": ["ais"]}, subscription)
        expected = {"200000101", "200000102", "002000103", "992000104", "111200105", "002000103 notice 1"}
        seen: dict[str, dict] = {}

        def all_named(message: object) -> bool:
            if isinstance(message, dict) and message.get("type") == "plugin_results":
                for entity in message["entities"]:
                    seen[entity["key"]] = entity["fields"]
            return (expected <= set(seen) and {"name", "latitude"} <= seen["200000101"].keys()
                    and "name" in seen["200000102"] and "family" in seen["111200105"])
        await message_where(subscription, all_named, timeout=60)
        self.assertEqual(set(seen), expected)
        self.assertEqual((seen["200000101"]["name"], seen["200000101"]["latitude"]), ("TEST ALBATROSS", -30.5))
        self.assertEqual(seen["200000102"]["name"], "TEST PETREL")
        self.assertEqual(seen["111200105"]["family"], "sar")
        # The settings that the band plan gives are not saved.
        self.engine.close()
        await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
        self.assertEqual(self.store.load(SETTINGS_FILE)["radios"][0]["plugins"]["ais"], {})

    async def test_ism_reserves_the_receiver_on_its_channel_then_releases_it(self):
        # From Start…'s second choice or --decode ism (plugins.md, What ISM is, Reserved): the receiver centred
        # 200 kHz above its Frequency at 1.024 MS/s, the channel taken from it as before, then brought back at the
        # release.
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "ism"})
        radio.configure({"centre_hz": 145_000_000})
        source = await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))
        home_rate_hz = source["sample_rate_hz"]
        radio.configure_plugin({"id": "ism", "reserve": True}, subscription)
        reserved = await message_where(subscription, state("source", lambda message: (
            message["centre_hz"], message["sample_rate_hz"]) == (434_120_000, 1_024_000)))
        self.assertEqual(reserved["centre_hz"], 433_920_000 + ism.RESERVED_OFFSET_HZ)
        plugins = await message_where(subscription, state("plugins", lambda message: message["holder"] == "ism" and any(
            entry["id"] == "ism" and entry["state"] == "running" for entry in message["plugins"])))
        ism_state = next(entry for entry in plugins["plugins"] if entry["id"] == "ism")
        self.assertEqual((ism_state["frequency_hz"], ism_state["input"]), (433_920_000.0, "channel"))
        radio.configure_plugin({"results": ["ism"]}, subscription)
        await message_where(subscription, lambda message: isinstance(message, dict)
                            and message.get("type") == "plugin_results"
                            and any(entity["key"].startswith("Nexus-TH ") for entity in message["entities"]),
                            timeout=60)
        radio.configure_plugin({"id": "ism", "reserve": False}, subscription)
        await message_where(subscription, state("source", lambda message: (
            message["centre_hz"], message["sample_rate_hz"]) == (145_000_000, home_rate_hz)))
        # It runs on, waiting while its channel lies outside the span.
        await message_where(subscription, state("plugins", lambda message: message["holder"] is None and any(
            entry["id"] == "ism" and entry["state"] == "waiting" for entry in message["plugins"])))

    async def test_sstv_receives_saves_and_gives_an_image_of_the_fake_band(self):
        self.enterContext(mock.patch.dict(os.environ, {"FAKE_RTL_TCP_SSTV_MODE": "Robot B&W 8"}))
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "sstv"})
        # A rate at which the fake keeps pace with the wall clock, so that the decoder hears the first image whole.
        radio.configure({"centre_hz": 145_500_000, "sample_rate_hz": 1_024_000})
        radio.configure_demod({"mode": "NFM", "frequency_hz": fake_rtl_tcp.SSTV_HZ}, subscription, 1)
        await message_where(subscription, state("demod", lambda message: message["acknowledged"] == 1))
        radio.configure_plugin({"id": "sstv", "run": True}, subscription)
        radio.configure_plugin({"results": ["sstv"]}, subscription)
        # The image being received, its rows as they come, then the image ended.
        await message_where(subscription, lambda message: isinstance(message, dict)
                            and message.get("type") == "plugin_live" and message["image"] is not None
                            and message["image"]["rows"] > 0, timeout=40)
        results = await message_where(subscription, lambda message: isinstance(message, dict)
                                      and message.get("type") == "plugin_results"
                                      and any(image["fields"]["complete"] for image in message.get("images", [])),
                                      timeout=40)
        image = next(image for image in results["images"] if image["fields"]["complete"])
        self.assertEqual((image["fields"]["mode"], image["width"], image["height"]), ("Robot B&W 8", 160, 120))
        radio.configure_plugin({"id": "sstv", "image": image["number"]}, subscription)
        sent = await message_where(subscription, lambda message: isinstance(message, dict)
                                   and message.get("type") == "plugin_image")
        self.assertTrue(base64.b64decode(sent["data"]).startswith(b"\x89PNG\r\n\x1a\n"))
        # A view, Meteor-M's passes' (2026-12-19), asked through the process: SSTV's images have none but the first.
        radio.configure_plugin({"id": "sstv", "image": image["number"], "view": "ch1"}, subscription)
        refused = await message_where(subscription, lambda message: isinstance(message, dict)
                                      and message.get("type") == "error")
        self.assertIn("has no such view", refused["message"])
        radio.configure_plugin({"id": "sstv", "save": image["number"]}, subscription)
        await message_where(subscription, lambda message: isinstance(message, dict)
                            and message.get("type") == "plugin_results"
                            and any(each["number"] == image["number"] and each["saved"]
                                    for each in message.get("images", [])))
        saved = list((self.root / "recordings").glob("*_sstv_robotbw8.png"))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_bytes(), base64.b64decode(sent["data"]))

    async def test_an_image_s_file_crosses_from_its_process_in_parts(self):
        self.engine.close()
        self.engine = self.started(plugins=("tests.probe_plugins:IMAGING",))
        radio, subscription = await self.shown({"kind": "synthetic"})
        radio.configure_plugin({"id": "probe_imaging", "run": True}, subscription)
        radio.configure_plugin({"results": ["probe_imaging"]}, subscription)
        results = await message_where(subscription, lambda message: isinstance(message, dict)
                                      and message.get("type") == "plugin_results" and bool(message.get("images")))
        image = results["images"][0]
        where = radio.id, "probe_imaging", image["number"], "image"
        radio.configure_plugin({"id": "probe_imaging", "image": image["number"]}, subscription)
        parts = await asyncio.gather(*(self.engine.plugin_image(*where, offset, 20)
                                       for offset in range(0, image["bytes"], 20)))
        sent = await message_where(subscription, state("plugin_image"))
        self.assertEqual({part[:2] for part in parts}, {(image["bytes"], image["started_s"])})
        self.assertEqual(b"".join(part.data for part in parts), base64.b64decode(sent["data"]))
        self.assertIsNone(await self.engine.plugin_image(radio.id, "probe_imaging", 1000, "image", 0, 20))
        # Its process ending while a part is awaited: none, without waiting for it.
        os.kill(radio._process.pid, signal.SIGSTOP)
        asked = asyncio.ensure_future(self.engine.plugin_image(*where, 0, 20))
        await asyncio.sleep(0)
        self.assertEqual(len(radio._parts), 1)
        with captured_log():
            radio._process.kill()
            self.assertIsNone(await asyncio.wait_for(asked, 5))
            self.assertIsNone(await self.engine.plugin_image(*where, 0, 20))
        self.assertEqual(radio._parts, {})

    async def test_an_image_beyond_the_channel_s_bound_crosses_in_parts_and_is_refused_in_one_message(self):
        self.engine.close()
        self.engine = self.started(plugins=("tests.probe_plugins:LARGE",))
        radio, subscription = await self.shown({"kind": "synthetic"})
        radio.configure_plugin({"id": "probe_large", "run": True}, subscription)
        radio.configure_plugin({"results": ["probe_large"]}, subscription)
        results = await message_where(subscription, lambda message: isinstance(message, dict)
                                      and message.get("type") == "plugin_results" and bool(message.get("images")))
        [image] = results["images"]
        self.assertGreater(image["bytes"], radioproc.MAX_HEADER)
        file, size = b"", 1 << 18
        while len(file) < image["bytes"]:
            part = await self.engine.plugin_image(radio.id, "probe_large", image["number"], "image", len(file), size)
            self.assertEqual((part.size, len(part.data)), (image["bytes"], min(size, image["bytes"] - len(file))))
            file += part.data
        self.assertEqual((file[:8], file[-8:-4]), (b"\x89PNG\r\n\x1a\n", b"IEND"))
        # Asked for through the stream, as an older interface does: an error, rather than nothing.
        with captured_log():
            radio.configure_plugin({"id": "probe_large", "image": image["number"]}, subscription)
            error = await message_where(subscription, state("error"))
        self.assertEqual((error["command"], "too large" in error["message"]), ("plugin", True))

    @needs_sgp4
    async def test_meteor_m_records_the_fake_pass_on_its_reserved_receiver(self):
        # Reserved by hand for the pass under way: the receiver 256 kHz above 137.900 MHz at 1.024 MS/s, the
        # weather satellite up by its elements, its pass recorded and its signal locked.
        elements = satellite_sky.overhead(time.time() + 120)
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        self.engine.edit_satellites({"action": "add", **satellite_sky.weather_entry()})
        path = self.root / "elements.json"
        path.write_bytes(satellite_sky.omm(elements))
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "meteor"})
        self.engine.configure_satellite_elements({"path": str(path)}, subscription)
        self.engine.configure_antenna_position({"latitude": satellite_sky.POSITION[0],
                                                "longitude": satellite_sky.POSITION[1]})
        await until(lambda: satellite_sky.NUMBER in self.engine.sky.elements)     # imported in a worker thread
        radio.configure_plugin({"id": "meteor", "reserve": True}, subscription)
        await message_where(subscription, state("source", lambda message: (
            message["centre_hz"], message["sample_rate_hz"]) == (138_156_000, 1_024_000)))
        radio.configure_plugin({"results": ["meteor"]}, subscription)
        live = await message_where(subscription, lambda message: isinstance(message, dict)
                                   and message.get("type") == "plugin_live" and message["id"] == "meteor"
                                   and message["fields"].get("state") == "recording"
                                   and message["fields"].get("locked"), timeout=60)
        self.assertEqual(live["fields"]["satellite"], satellite_sky.WEATHER_NAME)
        self.assertIsNone(live["image"])
        results = await message_where(subscription, state("plugin_results", lambda message: any(
            each["fields"].get("says") == f"{satellite_sky.WEATHER_NAME} rose: recording its pass"
            for each in message["messages"])))
        self.assertEqual(results["id"], "meteor")
        radio.configure_plugin({"id": "meteor", "run": False}, subscription)

    @needs_sgp4
    async def test_the_satellites_follow_the_fake_satellite_from_its_process(self):
        highest_s = time.time() + 90
        self.enterContext(mock.patch.dict(os.environ, {"FAKE_RTL_TCP_SATELLITE_S": repr(highest_s)}))
        elements = satellite_sky.overhead(highest_s)       # those the fake's downlink follows
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        # The sky that the radio's process gets: the satellite, its elements and the antenna's position.
        self.engine.edit_satellites({"action": "add", **satellite_sky.satellite_entry()})
        path = self.root / "elements.json"
        path.write_bytes(satellite_sky.omm(elements))
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "satellite"})
        self.engine.configure_satellite_elements({"path": str(path)}, subscription)
        self.engine.configure_antenna_position({"latitude": satellite_sky.POSITION[0],
                                                "longitude": satellite_sky.POSITION[1]})
        radio.configure({"centre_hz": 145_500_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_500_000))
        radio.configure_plugin({"id": "satellites", "run": True}, subscription)
        radio.configure_plugin({"results": ["satellites"]}, subscription)
        key = str(satellite_sky.NUMBER)
        results = await message_where(subscription, state("plugin_results", lambda message: any(
            entity["key"] == key for entity in message["entities"])))
        fields = next(entity["fields"] for entity in results["entities"] if entity["key"] == key)
        self.assertEqual(fields["name"], satellite_sky.NAME)
        self.assertTrue(fields["followable"])
        radio.configure_follow({"number": satellite_sky.NUMBER})
        follow = await message_where(subscription, state("follow", lambda message: message["number"] is not None))
        self.assertEqual((follow["frequency_hz"], follow["mode"]), (satellite_sky.DOWNLINK_HZ, "NFM"))
        downlink = satellite_sky.Downlink(elements)
        demod = await message_where(subscription, state("demod"))
        self.assertAlmostEqual(demod["frequency_hz"], satellite_sky.DOWNLINK_HZ + downlink.doppler_hz(time.time()),
                               delta=50.0)
        radio.configure_follow({"number": None})
        await message_where(subscription, state("follow", lambda message: message["ended"] == "stopped"))

    async def satellite_radio(self, **changes: object) -> tuple[RadioProcess, Subscription]:
        """A radio on the fake band's satellite, whose pass is under way,
        its entry's ``changes`` made; the satellite ticks on it once its
        elements are read."""
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "satellite"})
        await self.satellite_up(subscription, **changes)
        return radio, subscription

    async def satellite_up(self, subscription: Subscription, **changes: object) -> None:
        """The fake band's satellite listed, its entry's ``changes`` made,
        its elements read, which have its pass under way."""
        self.engine.edit_satellites({"action": "add", **satellite_sky.satellite_entry(), **changes})
        path = self.root / "elements.json"
        path.write_bytes(satellite_sky.omm(satellite_sky.overhead(time.time() + 90)))
        self.engine.configure_satellite_elements({"path": str(path)}, subscription)
        self.engine.configure_antenna_position({"latitude": satellite_sky.POSITION[0],
                                                "longitude": satellite_sky.POSITION[1]})
        await until(lambda: satellite_sky.NUMBER in self.engine.sky.elements)

    @needs_sgp4
    async def test_the_scheduler_gives_a_pass_to_a_radio_in_its_process_and_takes_it_back(self):
        radio, subscription = await self.satellite_radio()
        radio.configure({"centre_hz": 144_000_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 144_000_000))
        self.engine.configure_schedule({"auto": {"number": satellite_sky.NUMBER, "radio": radio.id,
                                                 "min_elevation_deg": 0}})
        await self.engine.scheduler.planned_now()
        first = self.engine.scheduler.state()["passes"][0]
        self.assertEqual((first["radio"], first["state"]), (radio.id, "scheduled"))

        def held(where: Callable[[object], bool]) -> Callable[[object], bool]:
            return state("radios", lambda message: any(each["id"] == radio.id and where(each["pass"])
                                                        for each in message["radios"]))
        # Its rise passed: the radio's process takes it, Follow tuning the receiver, a recording stopped, which its
        # process logs, out of the problem reports of Radiolack's.
        radio.configure_recording({"audio": True}, subscription)
        await message_where(subscription, state("recording", lambda message: message["audio"] is not None))
        with captured_log() as log:
            self.engine.scheduler.tick()
            await message_where(subscription, held(lambda taken: taken is not None
                                                   and taken["number"] == satellite_sky.NUMBER))
            await until(lambda: log.left_out)
        self.assertEqual(log.left_out, ["radio 2: the audio recording stopped: a satellite's pass took the receiver"])
        await message_where(subscription, state("follow", lambda message: message["number"] == satellite_sky.NUMBER))
        await until(lambda: radio.state()["centre_hz"]
                    == satellite_sky.DOWNLINK_HZ - radio.state()["sample_rate_hz"] / 4)
        # Skipped: given back, the receiver where it was.
        self.engine.configure_schedule({"pass": {"number": satellite_sky.NUMBER, "rise_s": first["rise_s"],
                                                 "on": False}})
        await self.engine.scheduler.planned_now()
        self.engine.scheduler.tick()
        await message_where(subscription, held(lambda taken: taken is None))
        await until(lambda: radio.state()["centre_hz"] == 144_000_000)

    @needs_sgp4
    async def test_a_radio_that_no_interface_shows_closes_its_receiver_after_a_pass_in_its_process(self):
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        self.engine.edit_satellites({"action": "add", **satellite_sky.weather_entry()})
        radio = self.engine.add_radio({"kind": "rtl_sdr", "device": "meteor"})
        path = self.root / "elements.json"
        sets_s = time.time() + 12
        path.write_bytes(satellite_sky.omm(satellite_sky.overhead(sets_s - satellite_sky.SETS_AFTER_S)))
        self.engine.configure_satellite_elements({"path": str(path)}, self.engine.subscribe())  # which shows radio 1
        self.engine.configure_antenna_position({"latitude": satellite_sky.POSITION[0],
                                                "longitude": satellite_sky.POSITION[1]})
        await until(lambda: satellite_sky.NUMBER in self.engine.sky.elements)
        # Ticked so close to its set that the pass is too short to decode, whatever the computer's speed: decoding
        # the shortest one takes a minute or more, during which the receiver stays open.
        left_s = MIN_PASS_S - 1
        await asyncio.sleep(max(0.0, sets_s - left_s - time.time()))
        self.engine.configure_schedule({"auto": {"number": satellite_sky.NUMBER, "radio": radio.id,
                                                 "min_elevation_deg": 0}})
        await self.engine.scheduler.planned_now()
        self.engine.scheduler.tick()
        # Its rtl_tcp runs for the pass, then stops, once Meteor-M is done with it.
        await until(lambda: len(self.runs.started()) == 1)
        self.assertEqual(self.runs.stopping(), set())
        await until(lambda: radio.summary()["pass"] is None)
        await until(lambda: self.runs.stopping() == {self.runs.started()[0][0]})
        # Meteor-M still runs, holding nothing: an interface that opens finds what it gave.
        subscription = self.engine.subscribe()
        self.engine.configure_radios({"id": radio.id}, subscription)
        radio.configure_plugin({"results": ["meteor"]}, subscription)
        await message_where(subscription, state("plugin_results", lambda message: any(
            "'s pass takes the receiver until" in each["fields"].get("says", "") for each in message["messages"])))
        await until(lambda: len(self.runs.started()) == 2)

    @needs_sgp4
    async def test_a_pass_that_a_radio_refuses_from_its_process_is_skipped_saying_why(self):
        radio, subscription = await self.satellite_radio(frequencies=[
            {"frequency_hz": 2_400_100_000, "direction": "downlink", "mode": "NFM", "use": "voice"}])
        self.engine.configure_schedule({"auto": {"number": satellite_sky.NUMBER, "radio": radio.id,
                                                 "min_elevation_deg": 0}})
        await self.engine.scheduler.planned_now()
        with captured_log() as log:
            self.engine.scheduler.tick()
            schedule = await message_where(subscription, state("schedule", lambda message: any(
                each["why"] == "refused" for each in message["passes"])))
        first = schedule["passes"][0]
        self.assertEqual((first["state"], first["why"], first["refused"]),
                         ("skipped", "refused", "the receiver tunes from 24 to 1766 MHz"))
        # Said once, out of the problem reports, and the radio reads on.
        self.assertEqual(len(log.left_out), 1)
        self.assertRegex(log.left_out[0], f"^{satellite_sky.NAME}'s pass at .* is skipped: the receiver tunes from")
        self.assertIsNone(radio.summary()["pass"])

    @needs_sgp4
    async def test_the_first_receiver_takes_the_passes_ticked_on_it_by_its_serial_number(self):
        self.engine.close()
        await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
        self.store.save(SETTINGS_FILE, {"schedule": {"auto": [
            Auto(satellite_sky.NUMBER, "rtl_sdr 00000042", 0.0).stored()]}})
        plug_usb_device(self.root / "usb", "1-1", serial="00000042")
        self.engine = self.started(plugins=PLUGINS)
        radio = self.engine.add_radio({"kind": "rtl_sdr", "device": "0"})       # as --rtl-sdr alone
        await self.satellite_up(self.engine.subscribe())
        await self.engine.scheduler.planned_now()
        self.assertIsNone(self.engine.scheduler.state()["auto"][0]["radio"])
        self.engine.scheduler.tick()
        await until(lambda: (radio.summary()["pass"] or {}).get("number") == satellite_sky.NUMBER)
        self.assertEqual(self.engine.scheduler.state()["auto"][0]["radio"], radio.id)

    @needs_sgp4
    async def test_a_device_that_its_process_opens_for_a_pass_tells_its_receiver_then(self):
        self.enterContext(stand_in_soapysdr())
        self.enterContext(mock.patch.dict(os.environ, {"SOAPYSDR_STAND_IN_DEVICES": json.dumps(
            [{"driver": "test", "serial": "0001", "rates_hz": [2_400_000], "formats": ["CS8", "CF32"]}])}))
        self.engine.close()
        await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
        self.store.save(SETTINGS_FILE, {"schedule": {"auto": [
            Auto(satellite_sky.NUMBER, "soapy test 0001", 0.0, record_audio=True).stored()]}})
        self.engine = self.started(plugins=PLUGINS)
        radio = self.engine.add_radio({"kind": "soapy", "args": "driver=test"})     # which no interface shows
        await self.satellite_up(self.engine.subscribe())
        await self.engine.scheduler.planned_now()
        self.engine.configure_schedule({"auto": {"number": 25544, "radio": radio.id}})

        def ticked() -> list[tuple[str, int | None]]:
            return [(auto["receiver"], shown["radio"]) for auto, shown in zip(
                self.engine.scheduler.stored()["auto"], self.engine.scheduler.state()["auto"], strict=True)]
        self.assertEqual(ticked(), [("soapy test 0001", radio.id), ("soapy driver=test", radio.id)])
        self.engine.scheduler.tick()
        await until(lambda: ticked() == [("soapy test 0001", radio.id)] * 2)
        await until(lambda: any(each.stat().st_size > WAV_HEADER.size
                                for each in (self.root / "recordings").glob("*.wav")))
        self.engine.scheduler.tick()        # which leaves it the pass
        self.assertEqual(radio.summary()["pass"]["number"], satellite_sky.NUMBER)

    @needs_sgp4
    async def test_a_process_that_ends_during_a_pass_drops_it_and_its_next_rise_is_skipped(self):
        radio, subscription = await self.satellite_radio()
        self.engine.configure_schedule({"auto": {"number": satellite_sky.NUMBER, "radio": radio.id,
                                                 "min_elevation_deg": 0}})
        await self.engine.scheduler.planned_now()
        first, following = self.engine.scheduler.state()["passes"][:2]
        self.engine.scheduler.tick()
        await message_where(subscription, state("radios", lambda message: any(
            each["id"] == radio.id and each["pass"] is not None for each in message["radios"])))
        # Its process ends unasked: the radio goes, its receiver released, the pass with it.
        with self.assertLogs("radiolack.radioproxy", "ERROR"):
            radio._process.send_signal(signal.SIGKILL)
            await message_where(subscription, state("error"))
        self.assertEqual([entry["id"] for entry in self.engine.radios_state()["radios"]], [1])
        self.engine.scheduler.tick()
        self.assertEqual([each["radio"] for each in self.engine.scheduler.state()["passes"][:2]], [None, None])
        # Its next rise finds no receiver: skipped, saying so.
        self.engine.scheduler.clock = lambda: following["rise_s"] + 1
        with captured_log() as log:
            self.engine.scheduler.tick()
        self.assertRegex(log.left_out[0], "is skipped: its receiver is not there$")
        self.assertEqual(len(log.left_out), 1)
        later = next(each for each in self.engine.scheduler.state()["passes"]
                     if abs(each["rise_s"] - following["rise_s"]) < 600)
        self.assertEqual((later["state"], later["why"]), ("skipped", "receiver"))
        self.assertNotEqual(first["rise_s"], following["rise_s"])

    async def test_aprs_serves_kiss_and_refuses_what_its_clients_send_from_its_process(self):
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "aprs"})
        radio.configure({"centre_hz": 145_000_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))
        radio.configure_plugin({"id": "aprs", "run": True, "outputs": {"kiss": {"on": True, "port": 0}}},
                               subscription)

        def aprs_state(where: Callable[[dict], bool]) -> Callable[[object], bool]:
            return state("plugins", lambda message: any(
                entry["id"] == "aprs" and where(entry) for entry in message["plugins"]))
        plugins = await message_where(subscription, aprs_state(
            lambda entry: any(output["name"] == "kiss" and output["listening"] for output in entry["outputs"])))
        entry = next(entry for entry in plugins["plugins"] if entry["id"] == "aprs")   # type: ignore[index]
        self.assertEqual(entry["refused"], 0)
        port = next(output["listening"] for output in entry["outputs"] if output["name"] == "kiss")
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            decoder, sources = ax25.KissDecoder(), set()
            wanted = {source for source, _, _, _ in afsk_modulator.stations()}
            deadline = time.monotonic() + 60
            while not wanted <= sources:
                self.assertLess(time.monotonic(), deadline, "not every station in time")
                for frame in decoder.push(await asyncio.wait_for(reader.read(65536), WAIT_S)):
                    self.assertEqual(frame[0], ax25.KISS_DATA)
                    packet = ax25.parse(frame[1:])
                    self.assertIsNotNone(packet)
                    sources.add(str(packet.source))      # type: ignore[union-attr]
            # A beacon and TXDELAY, refused, counted in its state; the client still served.
            beacon = afsk_modulator.frame("APRS", "QX0AA", b"!0000.00S/00000.00W-")[:-2]
            with self.assertLogs("radiolack", logging.WARNING) as logged:
                writer.write(ax25.kiss_frame(beacon) + b"\xc0\x01\x32\xc0")
                await writer.drain()
                await message_where(subscription, aprs_state(lambda entry: entry["refused"] == 2), timeout=10)
            # The first logged at once, the next within the minute's line.
            self.assertTrue(any("KISS programs sent 1 frames to transmit; Radiolack does not transmit" in line
                                for line in logged.output), logged.output)
            served: list[bytes] = []
            while not served:
                self.assertLess(time.monotonic(), deadline + 30, "no frame served after the refusal")
                served = decoder.push(await asyncio.wait_for(reader.read(65536), WAIT_S))
        finally:
            writer.close()

    async def test_aprs_saves_its_tnc2_journal_from_its_process(self):
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "aprs"})
        radio.configure({"centre_hz": 145_000_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))

        def journal(message: dict) -> dict | None:
            return next(entry for entry in message["plugins"] if entry["id"] == "aprs")["journal"]
        radio.configure_plugin({"id": "aprs", "run": True, "journal": True}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message: (journal(message) or {})
                                                          .get("bytes", 0) > 0))
        name = journal(plugins)["file"]
        self.assertRegex(name, r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}Z_aprs\.txt$")
        # The radios' list says it saves, and the file that grows is neither deleted nor downloaded.
        self.assertEqual(self.engine.radios_state()["radios"][1]["recording"], ["journal"])
        with self.assertRaisesRegex(ValueError, "^this recording runs"):
            self.engine.configure_recordings({"delete": name}, subscription)
        self.assertIsNone(self.engine.download_folder(name))
        radio.configure_plugin({"id": "aprs", "journal": False}, subscription)
        await message_where(subscription, state("plugins", lambda message: journal(message) is None))
        self.engine.close()
        await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
        # Lines end at a line feed alone: Mic-E's bytes 0x1C to 0x1E are no line breaks.
        lines = (self.root / "recordings" / name).read_bytes().split(b"\n")[:-1]
        self.assertTrue(lines)
        self.assertTrue(all(re.fullmatch(rb"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z Q[A-Z0-9-]+>\S+:.*", line,
                                         re.DOTALL) for line in lines), lines)

    async def test_ism_saves_its_journal_in_json_lines_from_its_process(self):
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "ism"})
        radio.configure({"centre_hz": 434_000_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 434_000_000))

        def journal(message: dict) -> dict | None:
            return next(entry for entry in message["plugins"] if entry["id"] == "ism")["journal"]
        radio.configure_plugin({"id": "ism", "run": True, "journal": True}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message: (journal(message) or {})
                                                          .get("bytes", 0) > 0), timeout=60)
        name = journal(plugins)["file"]
        self.assertRegex(name, r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}Z_ism\.jsonl$")
        radio.configure_plugin({"id": "ism", "journal": False}, subscription)
        await message_where(subscription, state("plugins", lambda message: journal(message) is None))
        self.engine.close()
        await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
        # Each line a JSON object alone, its time inside, the probes' identifiers as sent.
        objects = [json.loads(line) for line in (self.root / "recordings" / name).read_text().splitlines()]
        self.assertTrue(objects)
        sent = {each.id for each in ism_modulator.Probes().sent}
        for found in objects:
            self.assertRegex(found["time"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")
            self.assertIn(found["id"], sent)
            self.assertIn("temperature_C", found)

    async def test_ais_reserves_the_receiver_on_its_channel_then_releases_it(self):
        # From Start…'s second choice or --decode ais (plugins.md, What AIS is, Reserved): the receiver centred
        # 256 kHz above the channel at 162.000 MHz, at 1.024 MS/s, the channel taken from it as before, then
        # brought back at the release.
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "ais"})
        radio.configure({"centre_hz": 145_000_000})
        source = await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))
        home_rate_hz = source["sample_rate_hz"]
        radio.configure_plugin({"id": "ais", "reserve": True}, subscription)
        await message_where(subscription, state("source", lambda message: (
            message["centre_hz"], message["sample_rate_hz"]) == (162_256_000, 1_024_000)))
        plugins = await message_where(subscription, state("plugins", lambda message: message["holder"] == "ais" and any(
            entry["id"] == "ais" and entry["state"] == "running" for entry in message["plugins"])))
        ais_state = next(entry for entry in plugins["plugins"] if entry["id"] == "ais")
        self.assertEqual((ais_state["frequency_hz"], ais_state["input"]), (162_000_000.0, "channel"))
        radio.configure_plugin({"results": ["ais"]}, subscription)
        await message_where(subscription, lambda message: isinstance(message, dict)
                            and message.get("type") == "plugin_results"
                            and {"200000101", "200000102"} <= {entity["key"] for entity in message["entities"]},
                            timeout=60)
        radio.configure_plugin({"id": "ais", "reserve": False}, subscription)
        await message_where(subscription, state("source", lambda message: (
            message["centre_hz"], message["sample_rate_hz"]) == (145_000_000, home_rate_hz)))
        # It runs on, waiting while its channel lies outside the span.
        await message_where(subscription, state("plugins", lambda message: message["holder"] is None and any(
            entry["id"] == "ais" and entry["state"] == "waiting" for entry in message["plugins"])))

    async def test_pagers_decode_the_fake_band_s_pages_on_their_channel(self):
        # Pagers on its channel at the Frequency typed (plugins.md, Where Pagers stands): an entity per address,
        # POCSAG's and FLEX's capcodes', with its latest page, and Only these addresses, which drops the others where
        # they are decoded.
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "pagers"})
        radio.configure({"centre_hz": 440_100_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 440_100_000))
        radio.configure_plugin({"id": "pagers", "run": True,
                                "settings": {"listen": "channel", "frequency_hz": fake_rtl_tcp.PAGERS_HZ}}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message: any(
            entry["id"] == "pagers" and entry["state"] == "running" for entry in message["plugins"])))
        pagers_state = next(entry for entry in plugins["plugins"] if entry["id"] == "pagers")
        self.assertEqual((pagers_state["frequency_hz"], pagers_state["input"]), (439_987_500.0, "channel"))
        radio.configure_plugin({"results": ["pagers"]}, subscription)
        sent = {str(page.address) for _, page in pocsag_modulator.Pagers().sent}
        sent |= {f"FLEX {capcode}" for message in flex_modulator.Pagers().sent for capcode in message.capcodes}
        seen: dict[str, dict] = {}

        def all_heard(message: object) -> bool:
            if isinstance(message, dict) and message.get("type") == "plugin_results" and message["id"] == "pagers":
                for entity in message["entities"]:
                    seen[entity["key"]] = entity["fields"]
            return set(sent) <= set(seen)
        await message_where(subscription, all_heard, timeout=90)
        self.assertEqual(set(seen), sent)
        self.assertEqual((seen["FLEX 1200004"]["protocol"], seen["FLEX 1200004"]["message"]),
                         ("FLEX 3200/4", "FLEX GROUP TEST"))
        self.assertEqual((seen["1000003"]["type"], seen["1000003"]["message"]), ("alphanumeric",
                                                                                 "TEST PAGE AT 1200 BAUDS"))
        self.assertEqual((seen["1000014"]["protocol"], seen["1000014"]["message"]), ("POCSAG 512", "0123456789"))
        # Only these addresses: one address kept, the others' pages dropped, and those shown leave at once.
        radio.configure_plugin({"id": "pagers", "settings": {"only": " 1000014 "}}, subscription)
        await message_where(subscription, state("plugins", lambda message: any(
            entry["id"] == "pagers" and entry["settings"]["only"] == "1000014" for entry in message["plugins"])))
        left = await message_where(subscription, lambda message: isinstance(message, dict)
                                   and message.get("type") == "plugin_results" and message["reset"])
        self.assertEqual([entity["key"] for entity in left["entities"]], ["1000014"])
        self.assertEqual({each["fields"]["address"] for each in left["messages"]}, {"1000014"})
        after: list[str] = []      # two rounds of the fake band, POCSAG's and FLEX's, take about 43 s

        def two_pages_of_1000014(message: object) -> bool:
            if isinstance(message, dict) and message.get("type") == "plugin_results" and message["id"] == "pagers":
                after.extend(each["fields"]["address"] for each in message["messages"])
            return after.count("1000014") >= 2
        await message_where(subscription, two_pages_of_1000014, timeout=90)
        self.assertEqual(set(after), {"1000014"})
        # The settings given are saved with the radio.
        self.engine.close()
        await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
        self.assertEqual(self.store.load(SETTINGS_FILE)["radios"][0]["plugins"]["pagers"],
                         {"listen": "channel", "frequency_hz": 439_987_500, "read_as": "automatic",
                          "only": "1000014"})

    async def test_ft8_decodes_the_fake_band_s_stations_on_its_channels(self):
        # FT8, FT4 and WSPR (plugins.md, FT8 and WSPR, pull requests 4a, 5, 6a and 9b): its channels at the band
        # plan's dials, a channel each 1,500 Hz above its dial; it decodes the fake band's FT8 and FT4 stations on
        # those within the span, 6 m's, in the slots of UTC, the fake's samples paced on the clock, and saves its
        # journal, FT8's and FT4's file as WSJT-X's ALL.TXT, made at its first line.
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "ft8"})
        radio.configure({"centre_hz": 50_200_000, "sample_rate_hz": 1_024_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 50_200_000
                                                and message["sample_rate_hz"] == 1_024_000))
        radio.configure_plugin({"id": "ft8", "run": True, "journal": True}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message: any(
            entry["id"] == "ft8" and entry["state"] == "running" for entry in message["plugins"])))
        ft8_state = next(entry for entry in plugins["plugins"] if entry["id"] == "ft8")
        self.assertEqual(ft8_state["input"], "channels")
        # The plan's thirty dials, FT8's and WSPR's from 160 m to 6 m and FT4's from 80 m to 2 m, the span
        # holding 6 m's three.
        named = [(channel["frequency_hz"], channel["label"]) for channel in ft8_state["channels"]]
        self.assertEqual(len(named), 30)
        self.assertEqual(named[-4:], [(ft8_modulator.BAND_WSPR_DIAL_HZ + 1_500, "WSPR"),
                                      (ft8_modulator.BAND_FT8_DIAL_HZ + 1_500, "FT8"),
                                      (ft8_modulator.BAND_FT4_DIAL_HZ + 1_500, "FT4"), (144_171_500, "FT4")])
        radio.configure_plugin({"results": ["ft8"]}, subscription)
        sent = {"Q1FT", "Q2WX", "Q3SEA", "Q6FF", "Q7FG"}
        seen: dict[str, dict] = {}
        offsets: list[float] = []
        dials: set[int] = set()

        def all_heard(message: object) -> bool:
            if isinstance(message, dict) and message.get("type") == "plugin_results" and message["id"] == "ft8":
                for entity in message["entities"]:
                    seen[entity["key"]] = entity["fields"]
                offsets.extend(each["fields"]["dt_s"] for each in message["messages"]
                               if each["fields"].get("callsign") == "Q3SEA")
                dials.update(each["fields"]["dial_hz"] for each in message["messages"]
                             if each["fields"].get("callsign") == "Q3SEA")
            return sent <= set(seen)
        # The next slot whole, at most 31 s away, then its decoding and the results' second.
        await message_where(subscription, all_heard, timeout=60)
        self.assertEqual((seen["Q3SEA"]["locator"], seen["Q3SEA"]["mode"], seen["Q3SEA"]["band"]),
                         ("JD84", "FT8", "6 m"))
        self.assertEqual((seen["Q6FF"]["locator"], seen["Q6FF"]["mode"], seen["Q6FF"]["shape"]),
                         ("HD27", "FT4", "square"))
        self.assertAlmostEqual(offsets[0], ft8_modulator.BAND_DT_S, delta=0.3)
        self.assertEqual(dials, {ft8_modulator.BAND_FT8_DIAL_HZ})

        def journal(message: dict) -> dict | None:
            return next(entry for entry in message["plugins"] if entry["id"] == "ft8")["journal"]
        plugins = await message_where(subscription, state("plugins", lambda message: bool(
            (journal(message) or {}).get("files"))))
        # Its first file is FT8's, the file that an older interface reads, the state's size of every file.
        saved = journal(plugins)
        self.assertRegex(saved["file"], r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}Z_ft8-ft8\.txt$")
        self.assertEqual(saved["files"][0], saved["file"])
        self.assertEqual(self.engine.radios_state()["radios"][1]["recording"], ["journal"])
        with self.assertRaisesRegex(ValueError, "^this recording runs"):
            self.engine.configure_recordings({"delete": saved["file"]}, subscription)
        radio.configure_plugin({"id": "ft8", "journal": False}, subscription)
        await message_where(subscription, state("plugins", lambda message: journal(message) is None))
        self.engine.close()
        await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
        lines = (self.root / "recordings" / saved["file"]).read_text().splitlines()
        self.assertTrue(lines)
        # FT8's and FT4's lines together, FT4's slots of 7.5 s at their whole second as WSJT-X writes them.
        for line in lines:
            self.assertRegex(line, r"^\d{6}_\d{4}((00|15|30|45) {4}50\.313 Rx FT8|(00|07|15|22|30|37|45|52) {4}50\.318 "
                                   r"Rx FT4) {4} *-?\d+ +-?\d+\.\d +\d+ \S")
        self.assertTrue(any(line.endswith(" CQ Q3SEA JD84") for line in lines), lines)
        self.assertTrue(any(" Rx FT4 " in line and line.endswith(" CQ Q6FF HD27") for line in lines), lines)

    async def test_lora_decodes_the_fake_band_s_stations_on_its_known_channels(self):
        # LoRa (plugins.md, LoRa, pull requests 4a and 5), as --decode lora starts it: LoRa APRS's packets on the
        # band plan's channels, whatever their spreading factor, without tuning or reserving the receiver; then,
        # LoRa APRS unticked and no free channel typed, it waits, saying what to do, until one is.
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "lora"})
        radio.configure({"centre_hz": 434_000_000, "sample_rate_hz": 1_024_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 434_000_000
                                                and message["sample_rate_hz"] == 1_024_000))

        def lora_state(message: dict) -> dict:
            return next(entry for entry in message["plugins"] if entry["id"] == "lora")
        radio.configure_plugin({"id": "lora", "run": True}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message:
                                                          lora_state(message)["state"] == "running"))
        self.assertEqual([(each["frequency_hz"], each["label"]) for each in lora_state(plugins)["channels"]],
                         [(frequency_hz, "LoRa APRS") for frequency_hz in (fake_rtl_tcp.LORA_HZ, 433_900_000,
                                                                          439_912_500)])
        radio.configure_plugin({"results": ["lora"]}, subscription)
        seen: dict[str, dict] = {}

        def heard(message: object) -> bool:
            if isinstance(message, dict) and message.get("type") == "plugin_results" and message["id"] == "lora":
                seen.update({entity["key"]: entity["fields"] for entity in message["entities"]})
            return "Q3LMN-10" in seen
        await message_where(subscription, heard, timeout=30)
        self.assertEqual((seen["Q3LMN-10"]["family"], seen["Q3LMN-10"]["spreading_factor"]), ("lora_aprs", 9))
        self.assertAlmostEqual(seen["Q3LMN-10"]["latitude"], -46.2)
        radio.configure_plugin({"id": "lora", "settings": {"lora_aprs": False}}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message:
                                                          lora_state(message)["state"] == "waiting"))
        self.assertEqual((lora_state(plugins)["channels"], lora_state(plugins)["why"]),
                         ([], "no channel to decode: tick a format, or type the free channel's Frequency, "
                              "in its settings"))
        radio.configure_plugin({"id": "lora", "settings": {"free_hz": fake_rtl_tcp.LORA_HZ, "free_spreading": "9"}},
                               subscription)
        plugins = await message_where(subscription, state("plugins", lambda message:
                                                          lora_state(message)["state"] == "running"))
        self.assertEqual([(each["frequency_hz"], each["label"]) for each in lora_state(plugins)["channels"]],
                         [(fake_rtl_tcp.LORA_HZ, "Free")])

    async def test_navtex_decodes_the_fake_stations_reserving_the_receiver(self):
        # NAVTEX (plugins.md, Where NAVTEX stands), from Start…'s second choice: the receiver in direct sampling, 518
        # and 490 kHz held together, then brought back at the release.
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "navtex"})
        radio.configure({"centre_hz": 145_000_000, "hf_input": "q"})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))
        radio.configure_plugin({"id": "navtex", "reserve": True}, subscription)
        await message_where(subscription, state("source", lambda message: (
            message["centre_hz"], message["sample_rate_hz"]) == (612_000, 1_024_000)))
        await message_where(subscription, state("plugins", lambda message: message["holder"] == "navtex" and any(
            entry["id"] == "navtex" and entry["state"] == "running" for entry in message["plugins"])))
        radio.configure_plugin({"results": ["navtex"]}, subscription)
        seen: dict[str, dict] = {}

        def heard(message: object) -> bool:
            if isinstance(message, dict) and message.get("type") == "plugin_results" and message["id"] == "navtex":
                seen.update({entity["key"]: entity["fields"] for entity in message["entities"]})
            return {"518 SA12", "518 SE05", "518 UD07", "490 TB03"} <= set(seen)
        await message_where(subscription, heard, timeout=120)
        self.assertEqual({(fields["lost"], fields["complete"]) for fields in seen.values()}, {(0, True)})
        self.assertEqual(seen["518 SA12"]["text"], "TEST BUOY UNLIT\n45-12.3S 120-04.5W.")
        radio.configure_plugin({"id": "navtex", "run": False}, subscription)
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))

    async def test_acars_decodes_the_fake_aircraft_reserving_the_receiver(self):
        # ACARS (plugins.md, Where ACARS stands), from Start…'s second choice: the region's channels held together, a
        # message joined from its two blocks, a retransmission counted, then the receiver brought back.
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "acars"})
        radio.configure({"centre_hz": 145_000_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))
        radio.configure_plugin({"id": "acars", "reserve": True}, subscription)
        await message_where(subscription, state("source", lambda message: (
            message["centre_hz"], message["sample_rate_hz"]) == (131_875_000, 1_024_000)))
        radio.configure_plugin({"results": ["acars"]}, subscription)
        sent = {"", "TEST WEATHER REQUEST", "#DFBTEST REPORT PART ONE\nTEST REPORT PART TWO",
                "TEST WIND 270/45\nGATE 12", "TEST STATION", "ZZAAZZBB12140268", acars_modulator.POSITION,
                *acars_modulator.SAID}
        texts: set[str] = set()
        seen: dict[str, dict] = {}

        def heard(message: object) -> bool:
            if isinstance(message, dict) and message.get("type") == "plugin_results" and message["id"] == "acars":
                seen.update({entity["key"]: entity["fields"] for entity in message["entities"]})
                texts.update(each["fields"]["text"] for each in message["messages"])
            return texts >= sent and seen.get("QQ-TST", {}).get("retransmissions", 0) > 0
        await message_where(subscription, heard, timeout=60)
        self.assertEqual(texts, sent)
        self.assertEqual(set(seen), {"QQ-TST", "QQ-ABC", "QQ-XYZ"})
        self.assertEqual(seen["QQ-ABC"]["altitude_ft"], 37_000)
        radio.configure_plugin({"id": "acars", "run": False}, subscription)
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))

    async def test_acars_decodes_vdl_mode_2_reserving_the_receiver_on_its_band(self):
        # Its second link (plugins.md, Where ACARS stands), Band on 136 MHz: the six channels decoded at once held
        # together, the aircraft's addresses beside their registrations, then the receiver brought back.
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "acars-vdl2"})
        radio.configure({"centre_hz": 145_000_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))
        radio.configure_plugin({"id": "acars", "settings": {"band": "136"}, "reserve": True}, subscription)
        await message_where(subscription, state("source", lambda message: (
            message["centre_hz"], message["sample_rate_hz"]) == (137_025_000, 1_024_000)))
        radio.configure_plugin({"results": ["acars"]}, subscription)
        texts: set[str] = set()
        seen: dict[str, dict] = {}

        def heard(message: object) -> bool:
            if isinstance(message, dict) and message.get("type") == "plugin_results" and message["id"] == "acars":
                seen.update({entity["key"]: entity["fields"] for entity in message["entities"]})
                texts.update(each["fields"]["text"] for each in message["messages"])
            return len(texts) == 3 and seen["QQ-TST"]["retransmissions"] > 0
        await message_where(subscription, heard, timeout=60)
        self.assertEqual(texts, {"TEST WEATHER REQUEST", "TEST WIND 270/45\nGATE 12",
                                 "#DFBTEST REPORT PART ONE\nTEST REPORT PART TWO"})
        self.assertEqual({key: (fields["link"], fields["icao_address"]) for key, fields in seen.items()},
                         {"QQ-TST": ("VDL Mode 2", "F00001"), "QQ-ABC": ("VDL Mode 2", "F01B44")})
        radio.configure_plugin({"id": "acars", "run": False}, subscription)
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))

    async def test_the_weather_fax_draws_the_fake_station_s_chart_reserving_the_receiver(self):
        # The weather fax (plugins.md, Where the fax stands), as --decode fax starts it: refused without a station,
        # then the receiver held clear of the one chosen, the chart shown as it comes, kept, saved, and the receiver
        # brought back.
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "fax"})
        radio.configure({"centre_hz": 145_000_000, "hf_input": "q"})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))
        radio.configure_plugin({"id": "fax", "reserve": True}, subscription)
        refused = await message_where(subscription, state("error", lambda message: True))
        self.assertIn("no station to receive: choose one", refused["message"])
        radio.configure_plugin({"id": "fax", "settings": {"station": f"hamburg:{fake_rtl_tcp.FAX_HZ}",
                                                          "save_all": True}}, subscription)
        radio.configure_plugin({"id": "fax", "reserve": True}, subscription)
        await message_where(subscription, state("source", lambda message: (
            message["centre_hz"], message["sample_rate_hz"]) == (fake_rtl_tcp.FAX_HZ + 94_000, 1_024_000)))
        radio.configure_plugin({"results": ["fax"]}, subscription)
        live = await message_where(subscription, state("plugin_live", lambda message: message["id"] == "fax"
                                                       and message["image"] is not None), timeout=60)
        self.assertEqual((live["image"]["label"], live["image"]["width"], live["image"]["height"],
                          live["image"]["grey"]), ("Hamburg", 1810, 512, True))
        results = await message_where(subscription, state("plugin_results", lambda message: message["id"] == "fax"
                                                          and message.get("images")), timeout=60)
        [image] = results["images"]
        # The end's tone places the last line within one of 240 a minute.
        self.assertIn(image["height"], (59, 60))
        self.assertEqual((image["fields"]["complete"], image["fields"]["speed"]), (True, 240))
        self.assertEqual(results["messages"][-1]["fields"]["says"],
                         f"Hamburg, {image['height']} lines, complete")
        radio.configure_plugin({"id": "fax", "run": False}, subscription)
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))
        self.assertEqual(len(list((self.root / "recordings").glob("*_fax_hamburg.png"))), 1)

    async def test_pagers_decode_the_vfo_s_channel_whatever_its_mode(self):
        # Listen's default, "The VFO" (plugins.md, Where Pagers stands, pull request 4): the channel at the VFO's
        # frequency, in AM as in any mode, without a Frequency typed.
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "pagers"})
        radio.configure({"centre_hz": 440_100_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 440_100_000))
        radio.configure_demod({"frequency_hz": fake_rtl_tcp.PAGERS_HZ, "mode": "AM"}, subscription, 1)
        radio.configure_plugin({"id": "pagers", "run": True}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message: any(
            entry["id"] == "pagers" and entry["state"] == "running" for entry in message["plugins"])))
        pagers_state = next(entry for entry in plugins["plugins"] if entry["id"] == "pagers")
        self.assertEqual((pagers_state["frequency_hz"], pagers_state["input"]), (None, "vfo"))
        radio.configure_plugin({"results": ["pagers"]}, subscription)
        sent = {str(page.address) for _, page in pocsag_modulator.Pagers().sent}
        seen: set[str] = set()

        def all_heard(message: object) -> bool:
            if isinstance(message, dict) and message.get("type") == "plugin_results" and message["id"] == "pagers":
                seen.update(entity["key"] for entity in message["entities"])
            return sent <= seen
        await message_where(subscription, all_heard, timeout=60)

    async def test_pagers_reserve_the_receiver_on_their_channel_then_release_it(self):
        # From Start…'s second choice or --decode pagers (plugins.md, What Pagers is, Reserved): the receiver centred
        # 256 kHz above the channel at 1.024 MS/s, the channel taken from it, then brought back at the release.
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "pagers"})
        radio.configure({"centre_hz": 145_000_000})
        source = await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))
        home_rate_hz = source["sample_rate_hz"]
        radio.configure_plugin({"id": "pagers", "settings": {"frequency_hz": fake_rtl_tcp.PAGERS_HZ}}, subscription)
        radio.configure_plugin({"id": "pagers", "reserve": True}, subscription)
        await message_where(subscription, state("source", lambda message: (
            message["centre_hz"], message["sample_rate_hz"]) == (440_243_500, 1_024_000)))
        await message_where(subscription, state("plugins", lambda message: message["holder"] == "pagers" and any(
            entry["id"] == "pagers" and entry["state"] == "running" for entry in message["plugins"])))
        radio.configure_plugin({"results": ["pagers"]}, subscription)
        await message_where(subscription, lambda message: isinstance(message, dict)
                            and message.get("type") == "plugin_results" and message["id"] == "pagers"
                            and {"1000003", "1000014"} <= {entity["key"] for entity in message["entities"]},
                            timeout=60)
        radio.configure_plugin({"id": "pagers", "reserve": False}, subscription)
        await message_where(subscription, state("source", lambda message: (
            message["centre_hz"], message["sample_rate_hz"]) == (145_000_000, home_rate_hz)))
        # It runs on, waiting while its channel lies outside the span.
        await message_where(subscription, state("plugins", lambda message: message["holder"] is None and any(
            entry["id"] == "pagers" and entry["state"] == "waiting" for entry in message["plugins"])))

    async def test_ais_saves_its_journal_in_nmea_from_its_process(self):
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "ais"})
        radio.configure({"centre_hz": 162_300_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 162_300_000))

        def journal(message: dict) -> dict | None:
            return next(entry for entry in message["plugins"] if entry["id"] == "ais")["journal"]
        radio.configure_plugin({"id": "ais", "run": True, "journal": True}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message: (journal(message) or {})
                                                          .get("bytes", 0) > 0), timeout=60)
        name = journal(plugins)["file"]
        self.assertRegex(name, r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}Z_ais\.nmea$")
        radio.configure_plugin({"id": "ais", "journal": False}, subscription)
        await message_where(subscription, state("plugins", lambda message: journal(message) is None))
        self.engine.close()
        await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
        # Each line a sentence led by its tag block, without the common head, as sent by the fleet.
        lines = (self.root / "recordings" / name).read_text().splitlines()
        self.assertTrue(lines)
        sent = {test_aivdm.frame_bits(data) for _, data in ais_modulator.Fleet().sent}
        for line in lines:
            match = test_aivdm.TAGGED.fullmatch(line)
            self.assertIsNotNone(match, line)
            self.assertEqual(match["checksum"], test_aivdm.nmea_checksum(f"c:{match['time']}"))
            sentence = test_aivdm.SENTENCE.fullmatch(match["sentence"])
            self.assertIsNotNone(sentence, line)
            if sentence["count"] == "1":
                self.assertIn(test_aivdm.unarmoured(sentence["payload"], int(sentence["fill"])), sent)

    async def test_ism_serves_its_json_lines_from_its_process_without_the_names_given(self):
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "ism"})
        radio.configure({"centre_hz": 434_000_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 434_000_000))
        # Each probe named: the names stay with the engine, never in a line.
        probes = ism_modulator.Probes().sent
        models = {"Nexus": "Nexus-TH", "Oregon Scientific v3 THGR810": "Oregon-THGR810"}
        for sent in probes:
            self.engine.configure_entity_names({"plugin": "ism", "name": "Garden QX7",
                                                "key": f"{models[sent.protocol]} ch {sent.values['channel']}"})

        def json_output(message: dict) -> dict:
            entry = next(entry for entry in message["plugins"] if entry["id"] == "ism")
            return next(output for output in entry["outputs"] if output["name"] == "json")
        # Off at first, on its default port.
        first = radio.plugins_state()
        assert first is not None
        self.assertEqual((json_output(first)["on"], json_output(first)["port"]), (False, 8434))
        radio.configure_plugin({"id": "ism", "run": True, "outputs": {"json": {"on": True, "port": 0}}}, subscription)
        plugins = await message_where(subscription, state("plugins", lambda message: json_output(message)["listening"]))
        reader, writer = await asyncio.open_connection("127.0.0.1", json_output(plugins)["listening"])
        try:
            received = b""
            deadline = time.monotonic() + 60
            while received.count(b"\n") < len(probes):
                self.assertLess(time.monotonic(), deadline, "not every probe in time")
                received += await asyncio.wait_for(reader.read(65536), WAIT_S)
        finally:
            writer.close()
        objects = [json.loads(line) for line in received.split(b"\n")[:-1]]
        self.assertEqual({found["id"] for found in objects}, {sent.id for sent in probes})
        self.assertNotIn(b"Garden", received)
        self.assertNotIn(b"name", received)

    async def test_aprs_decodes_the_vfo_s_audio_in_nfm(self):
        self.engine.close()
        self.engine = self.started(plugins=PLUGINS)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "aprs"})
        radio.configure({"centre_hz": 145_000_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))
        radio.configure_demod({"frequency_hz": 144_800_000, "mode": "USB"}, subscription, 1)
        radio.configure_plugin({"id": "aprs", "settings": {"listen": "audio"}, "run": True}, subscription)
        waiting = await message_where(subscription, state("plugins", lambda message: any(
            entry["id"] == "aprs" and entry["state"] == "waiting" for entry in message["plugins"])))
        self.assertEqual(next(entry for entry in waiting["plugins"] if entry["id"] == "aprs")["why"],
                         "it decodes NFM: the VFO is in USB")
        radio.configure_demod({"mode": "NFM", "squelch_db": -150}, subscription, 2)
        seen = await self.aprs_stations(radio, subscription)
        self.assertEqual(seen["QX0WX"]["temperature_c"], 20.0)

    async def test_its_audio_recording_stops_at_once_in_a_mode_of_another_audio_rate(self):
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "aprs"})
        radio.configure_recording({"audio": True}, subscription)
        await message_where(subscription, state("recording", lambda message: (message["audio"] or {}).get("file")))
        # DRM without a station gives no block at its rate: the change of mode stops it all the same.
        said = "radio 2: the audio recording stopped: the audio rate changed, into or out of WFM or DRM"
        with captured_log() as log:
            radio.configure_demod({"mode": "DRM"}, subscription, 1)
            stopped = await message_where(subscription, state("recording", lambda message: message["audio"] is None))
            await until(lambda: said in log.reported)       # no satellite's pass stopped it
        self.assertEqual(stopped["stopped"], {"kind": "audio", "reason": "rate", "detail": ""})

    async def test_a_drm_page_is_asked_of_its_process(self):
        radio, subscription = await self.shown({"kind": "synthetic"})
        radio.configure_drm({"service": 0, "page": 0}, subscription)
        error = await message_where(subscription, state("error"))
        self.assertEqual((error["command"], error["message"]), ("drm", "a DRM page is read in DRM alone"))

    async def test_it_watches_the_bookmarks(self):
        radio, subscription = await self.shown({"kind": "synthetic"})
        centre_hz = radio.state()["centre_hz"]
        self.engine.edit_bookmarks({"action": "add", "frequency_hz": centre_hz + 100_000, "name": "Within",
                                    "mode": "NFM", "scan": True})
        radio.configure_scanner({"scan": "memory"})
        scanner = await message_where(subscription, state("scanner", lambda message: message["scan"] == "memory"))
        self.assertEqual(len(scanner["memory"]["watched"]), 1)

    async def test_its_range_scan_and_the_signals_it_finds_are_kept_here(self):
        # The fake rtl_tcp program's carrier: the simulated band's signals are kept nowhere.
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "carrier"})
        radio.configure({"centre_hz": 145_000_000})
        await message_where(subscription, state("source", lambda message: message["centre_hz"] == 145_000_000))
        radio.configure_scanner({"scan": "signals"})
        await until(lambda: len(self.engine.kept.running) == 1)
        await until(lambda: bool(self.engine.observations.describe()))
        await until(lambda: self.engine.kept.summaries()[-1]["channels"] > 0)
        radio.configure_scanner({"scan": None})
        await until(lambda: not self.engine.kept.running)
        self.assertEqual(self.engine.kept.summaries()[-1]["ended"], "stopped")

    async def test_removed_it_releases_its_receiver_and_its_settings_are_saved(self):
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "0"})
        [(pid, _)] = self.runs.started()
        frequency_hz = radio.state()["centre_hz"] + 123_000
        radio.configure_demod({"frequency_hz": frequency_hz}, subscription, 1)
        await message_where(subscription, state("demod", lambda message: message["acknowledged"] == 1))
        process = radio._process
        self.engine.configure_radios({"remove": radio.id}, subscription)
        self.assertIs(subscription.radio, self.engine.radios[0])
        await asyncio.wait_for(radio.wait_closed(), WAIT_S)
        self.assertEqual(process.returncode, 0)
        self.assertIn(pid, self.runs.stopping())
        self.assertEqual(self.engine.receivers[radio.source.settings_key]["demod"]["frequency_hz"], frequency_hz)

    async def test_a_process_that_ends_unasked_takes_its_radio_away(self):
        radio, subscription = await self.shown({"kind": "synthetic"})
        with self.assertLogs("radiolack.radioproxy", "ERROR"):
            radio._process.send_signal(signal.SIGKILL)
            error = await message_where(subscription, state("error"))
        self.assertEqual(error["command"], "radio")
        self.assertIn("receiver 2 stopped", error["message"])
        self.assertEqual([entry["id"] for entry in self.engine.radios_state()["radios"]], [1])
        self.assertIs(subscription.radio, self.engine.radios[0])

    async def test_its_log_records_reach_radiolack_s_logger_with_its_number(self):
        radio, _ = await self.shown({"kind": "synthetic"})
        with self.assertLogs("radiolack.radio", "WARNING") as logs:
            radio._handle({"op": "log", "level": logging.WARNING, "name": "radiolack.radio", "message": "a test"}, b"")
        self.assertEqual(logs.records[0].getMessage(), "radio 2: a test")

    async def test_what_its_process_logs_of_its_calls_reaches_radiolack_s_logger(self):
        radio, _ = await self.shown({"kind": "synthetic"})
        with self.assertLogs("radiolack.radioproc", "WARNING") as logs:
            radio._post({"op": "call", "method": "no such method", "args": []})
            await until(lambda: logs.records)
        self.assertEqual(logs.records[0].getMessage(), "radio 2: an unknown call from Radiolack: no such method")

    async def test_a_number_beyond_any_float_is_refused_and_its_radio_stays(self):
        radio, subscription = await self.shown({"kind": "synthetic"})
        radio.configure_follow({"number": satellite_sky.NUMBER, "offset_hz": 10 ** 400}, subscription)
        error = await message_where(subscription, state("error"))
        self.assertEqual((error["command"], error["message"]), ("follow", "Follow's offset must be a number"))
        radio.configure_demod({"mode": "AM"}, subscription, 5)
        await message_where(subscription, state("demod", lambda message: message["acknowledged"] == 5))
        self.assertEqual([entry["id"] for entry in self.engine.radios_state()["radios"]], [1, 2])

    async def test_a_restart_brings_it_back(self):
        self.engine.close()     # one that starts from the sources used last, the simulated band the first time
        self.engine = self.started(given=False)
        radio, subscription = await self.shown({"kind": "rtl_sdr", "device": "0"})
        frequency_hz = radio.state()["centre_hz"] + 123_000
        radio.configure_demod({"frequency_hz": frequency_hz}, subscription, 1)
        await message_where(subscription, state("demod", lambda message: message["acknowledged"] == 1))
        self.engine.close()
        await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
        saved = self.store.load(SETTINGS_FILE)
        self.assertEqual(saved["radios"][0]["source"], {"kind": "rtl_sdr", "device": "0"})
        # Its receiver's settings as they stood, which it starts from again.
        self.assertEqual(saved["receivers"][radio.source.settings_key]["demod"]["frequency_hz"], frequency_hz)
        self.engine = self.started(given=False)
        self.assertEqual([(radio.id, radio.source.kind) for radio in self.engine.radios],
                         [(1, "synthetic"), (2, "rtl_sdr")])
        self.assertIsInstance(self.engine.radios[1], RadioProcess)

    async def test_it_ends_with_radiolack_s_process_even_with_its_receiver_stuck(self):
        # A SoapySDR module stuck opening the device, as one stuck in its C
        # code: Radiolack's process ends, which closes the socket and
        # nothing more, and the radio's process ends all the same, its
        # source giving up waiting for the device (test_soapy).
        self.enterContext(stand_in_soapysdr())
        self.assertEqual(sys.path[0], str(STAND_IN_SOAPYSDR))   # the radio's process imports the stand-in alone
        note = self.root / "opening"
        self.enterContext(mock.patch.dict(os.environ, {"SOAPYSDR_STAND_IN_DEVICES": json.dumps(
            [{"driver": "stuck", "open_waits": True, "open_note": str(note)}])}))
        radio = self.engine.add_radio({"kind": "soapy", "args": "driver=stuck"})
        self.assertIsInstance(radio, RadioProcess)
        self.engine.configure_radios({"id": radio.id}, self.engine.subscribe())
        await until(note.exists)
        process = radio._process
        with self.assertLogs("radiolack.radioproxy", "ERROR"):
            radio._channel.close()
            await asyncio.wait_for(process.wait(), CLOSE_S + WAIT_S)
            await until(lambda: len(self.engine.radios) == 1)      # it took its radio away
        self.assertEqual(process.returncode, 0)



class CallTest(unittest.TestCase):
    """Radiolack's calls, in a radio's process."""

    def answers(self, method: str, args: list, error: Exception) -> tuple[list[dict], CapturedLog]:
        """What the process sends back when the radio's ``method`` raises
        ``error``, and what it logs."""
        radio, channel = mock.Mock(**{f"{method}.side_effect": error}), mock.Mock()
        engine = mock.Mock(scheduler=radioproc.FollowedScheduler(channel))
        header = {"op": "call", "method": method, "command": "scanner", "args": args, "client": 7}
        with captured_log() as log:
            radioproc._call(radio, engine, {}, header, channel)
        return [call.args[0] for call in channel.post.call_args_list], log

    def test_a_call_that_fails_is_answered_and_logged(self):
        sent, log = self.answers("configure_scanner", [{}], OverflowError("a test"))
        self.assertEqual(sent, [{"op": "error", "client": 7, "command": "scanner", "message": "the command failed"}])
        self.assertEqual((log.output, log.left_out), (["a command from the interface failed"], []))

    def test_a_refusal_is_answered_alone(self):
        sent, log = self.answers("configure_scanner", [{}], ValueError("a test"))
        self.assertEqual(sent, [{"op": "error", "client": 7, "command": "scanner", "message": "a test"}])
        self.assertEqual(log.output, [])

    def test_a_pass_that_does_not_take_the_receiver_is_told_to_the_scheduler(self):
        given = {"number": satellite_sky.NUMBER, "rise_s": 1.5}
        for error, why, logged in ((ValueError("a test"), "a test", []),
                                   (OverflowError("a test"), "the command failed",
                                    ["a command from the interface failed"])):
            with self.subTest(error=error):
                sent, log = self.answers("take_pass", [given], error)
                self.assertEqual(sent, [{"op": "pass_refused", "pass": given, "why": why}])
                self.assertEqual((log.output, log.left_out), (logged, logged))


class ForwardTest(unittest.TestCase):
    """The log records that a radio's process sends to Radiolack's."""

    def setUp(self):
        self.written: list[tuple[int, str, bool]] = []      # each with the thread that wrote it
        self.channel = mock.Mock()
        self.channel.post.side_effect = lambda header: self.written.append(
            (threading.get_ident(), header["message"], header["unreported"]))
        self.logger = logging.getLogger("radiolack.tests.forward")
        self.logger.propagate = False
        self.addCleanup(setattr, self.logger, "propagate", True)

    def forward(self) -> None:
        handler = radioproc._Forward(self.channel)
        self.logger.addHandler(handler)
        self.addCleanup(self.logger.removeHandler, handler)

    def on_another_thread(self) -> None:
        with unreported():
            self.logger.warning("on another thread")

    def test_the_event_loop_alone_writes_them_whatever_thread_logs(self):
        async def log() -> None:
            self.forward()
            self.logger.warning("on the event loop")
            await asyncio.to_thread(self.on_another_thread)
            await asyncio.sleep(0)

        asyncio.run(log())
        here = threading.get_ident()
        self.assertEqual(self.written, [(here, "on the event loop", False), (here, "on another thread", True)])

    def test_one_logged_once_the_loop_has_closed_is_dropped(self):
        async def begin() -> None:
            self.forward()

        asyncio.run(begin())
        thread = threading.Thread(target=self.on_another_thread)
        with mock.patch.object(logging.Handler, "handleError") as failed:
            thread.start()
            thread.join(WAIT_S)
        self.assertEqual((self.written, failed.call_count), ([], 0))


class DeadlineTest(unittest.TestCase):
    def test_its_deadline_ends_it_whatever_waits(self):
        # What no source bounds, such as an event loop that waits without
        # end: the deadline ends the process, from a thread of its own.
        ended = subprocess.run(
            [sys.executable, "-c", "import time; from radiolack.radioproc import _Deadline; "
             "_Deadline(7, 0.2).start(); time.sleep(60)"],
            env={**os.environ, "PYTHONPATH": os.pathsep.join(path for path in sys.path if path)},
            capture_output=True, text=True, timeout=WAIT_S)
        self.assertEqual(ended.returncode, STUCK_EXIT)
        self.assertEqual(ended.stderr, "radiolack: radio 7's receiver did not release within 0.2 s: "
                                       "its process ends\n")


class MainTest(unittest.TestCase):
    """The radio's process as it starts, without running a radio: the
    stand-ins leave this process's signals and its event loop alone."""

    def test_it_has_the_allocator_keep_the_memory_freed_before_the_radio_runs(self):
        order: list[str] = []
        radio = mock.Mock(side_effect=lambda fd: order.append(f"radio {fd}"))      # in place of the coroutine
        with mock.patch.object(radioproc.signal, "signal"), \
                mock.patch.object(radioproc, "keep_freed_memory", side_effect=lambda: order.append("allocator")), \
                mock.patch.object(radioproc, "_run", new=radio), \
                mock.patch.object(radioproc.asyncio, "run", return_value=0):
            self.assertEqual(radioproc.main(["7"]), 0)
        self.assertEqual(order, ["allocator", "radio 7"])


if __name__ == "__main__":
    unittest.main()


class ShareTest(unittest.TestCase):
    """What a radio's process does with the copies the engine sends."""

    def test_the_band_plan_alone_makes_the_plugins_follow_it(self):
        class Radio:
            calls = 0

            def plan_changed(self):
                self.calls += 1

        child = radioproc.ChildEngine.__new__(radioproc.ChildEngine)
        child.radio = Radio()
        child.receivers = {}
        child.share({"band_plan": "americas"})
        self.assertEqual(child.radio.calls, 1)
        child.share({"sky": {"satellites": [], "elements": [], "position": None}})
        self.assertEqual(child.radio.calls, 1)      # the sky gives no plugin's setting
