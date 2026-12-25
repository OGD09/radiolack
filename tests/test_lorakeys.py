"""Tests for the keys typed for LoRa (radiolack/plugins/lorakeys.py):
their checks, their file, and where they never go. Made-up keys, a
Meshtastic channel's and a LoRaWAN device's, are looked for, as typed, in base64 and in hexadecimal, in every message to
every interface, the log, a problem report, the processes' arguments and
environment, the settings and the prints of tools/watch_plugin.py."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import dataclasses
import io
import json
import logging
import os
import re
import stat
import sys
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path

import numpy as np

from radiolack.engine import Engine
from radiolack.plugins import PLUGINS, core, lorawan, meshtastic
from radiolack.plugins.host import PluginHost
from radiolack.plugins.lorakeys import LIMIT, Keys, LoraKeys, from_joined_copy, joined_copy
from radiolack.radioproxy import RadioProcess
from radiolack.report import RecentMessages
from radiolack.sources import Sources
from radiolack.store import KEYS_FILE, SETTINGS_FILE, Store
from tests import lora_modulator, probe_plugins
from tests.fakes import FAKE_RTL_TCP, FakeRtlTcpRuns, FakeSource
from tests.lora_modulator import (MESH_KEY, WAN_ADDRESS, WAN_APP_KEY, WAN_APPLICATION_KEY, WAN_DEV_EUI, WAN_NETWORK_KEY,
                                  wan_session_keys)
from tests.test_radioproc import WAIT_S, message_where, state, until
from tests.test_watch_plugin import tool as watch_plugin

TYPED = "0x" + MESH_KEY.hex().upper()       # as typed, which is neither of its other forms
BASE64 = base64.b64encode(MESH_KEY).decode()
BOATS = {"kind": "meshtastic", "name": "Boats", "key": TYPED}
TIDE = {"kind": "lorawan_session", "name": "Tide", "address": "0bad-f00d", "network_key": WAN_NETWORK_KEY.hex(":"),
        "application_key": WAN_APPLICATION_KEY.hex("-").upper()}
DEVICE = lorawan.Device("Tide", WAN_ADDRESS, WAN_NETWORK_KEY, WAN_APPLICATION_KEY)
JOINING = {"kind": "lorawan_join", "name": "Tide", "dev_eui": f"{WAN_DEV_EUI:016x}", "app_key": WAN_APP_KEY.hex("-")}
JOINED = lorawan.Joiner("Tide", WAN_DEV_EUI, WAN_APP_KEY,
                        lorawan.Device("Tide", WAN_ADDRESS, *wan_session_keys(7)))
OUTPUTS = ("kiss", "json")
SECRETS = (MESH_KEY, WAN_NETWORK_KEY, WAN_APPLICATION_KEY, WAN_APP_KEY, *wan_session_keys(7))
FORMS = (TYPED, TIDE["network_key"], TIDE["application_key"], JOINING["app_key"],
         *(form for key in SECRETS for form in (
             base64.b64encode(key).decode(), base64.b64encode(key).decode().rstrip("="), key.hex(), key.hex().upper(),
             key.hex(" "), repr(key)[2:-1])))


def found_in(text: str) -> list[str]:
    """The keys' forms that ``text`` holds."""
    return [form for form in FORMS if form in text]


class ChannelKeyTest(unittest.TestCase):
    def test_reads_the_forms_that_meshtastic_shows(self) -> None:
        for typed in (TYPED, BASE64, f" {BASE64}\n", BASE64.rstrip("="), MESH_KEY.hex()):
            with self.subTest(typed=typed):
                self.assertEqual(meshtastic.channel_key(typed), MESH_KEY)
        long = bytes(range(0xE0, 0x100))
        self.assertEqual(meshtastic.channel_key(base64.b64encode(long).decode()), long)
        self.assertEqual(meshtastic.channel_key(base64.urlsafe_b64encode(long).decode()), long)
        self.assertEqual(meshtastic.channel_key(long.hex()), long)

    def test_a_short_form_moves_the_published_key_s_last_byte(self) -> None:
        self.assertEqual(meshtastic.channel_key("AQ=="), lora_modulator.MESH_PUBLISHED_KEY)
        self.assertEqual(meshtastic.channel_key("Ag=="), lora_modulator.MESH_PUBLISHED_KEY[:-1] + b"\x02")

    def test_refuses_another_text_without_repeating_it(self) -> None:
        for typed in ("", "AA==", "secret!", BASE64[:-4], BASE64 + "AAAA", MESH_KEY.hex()[:-1], "é" * 32, "0x", "Ag"):
            with self.subTest(typed=typed), self.assertRaises(ValueError) as refused:
                meshtastic.channel_key(typed)
            if typed:
                self.assertNotIn(typed, str(refused.exception))
            self.assertIsNone(refused.exception.__context__)


class LoraKeysTest(unittest.TestCase):
    def test_adds_replaces_and_removes_showing_names_alone(self) -> None:
        keys = LoraKeys()
        keys.apply({"add": BOATS})
        keys.apply({"add": {**BOATS, "name": " LongFast ", "key": "AQ=="}})
        self.assertEqual(keys.describe(), [{"id": 1, "name": "Boats", "kind": "meshtastic"},
                                           {"id": 2, "name": "LongFast", "kind": "meshtastic"}])
        self.assertEqual(keys.keys().channels[0], meshtastic.Channel("Boats", MESH_KEY))
        keys.apply({"replace": 1, "with": {**BOATS, "key": "Ag=="}})
        self.assertEqual(keys.describe()[0], {"id": 1, "name": "Boats", "kind": "meshtastic"})
        self.assertNotEqual(keys.keys().channels[0].key, MESH_KEY)
        keys.apply({"remove": 1})
        keys.apply({"add": BOATS})
        self.assertEqual([each["id"] for each in keys.describe()], [2, 3])      # an id never comes back

    def test_a_lorawan_device_s_session_keys(self) -> None:
        keys = LoraKeys()
        for command in ({"add": TIDE}, {"add": BOATS}):
            keys.apply(command)
        self.assertEqual(keys.describe(), [{"id": 1, "name": "Tide", "kind": "lorawan_session"},
                                           {"id": 2, "name": "Boats", "kind": "meshtastic"}])
        self.assertEqual(keys.keys(), Keys((meshtastic.Channel("Boats", MESH_KEY),), (DEVICE,)))
        before = keys.stored()
        for wrong in ({"address": "0bad"}, {"address": "0badf00g"}, {"network_key": TIDE["network_key"] + "00"},
                      {"application_key": ""}, {"application_key": "\u0661" * 32}, {"name": "Boats"}, {"name": " "},
                      {"key": TYPED}, {"address": 7}):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError) as refused:
                keys.apply({"replace": 1, "with": {**TIDE, **wrong}})
            self.assertEqual(found_in(str(refused.exception)), [])
            self.assertIsNone(refused.exception.__context__)
            self.assertEqual(keys.stored(), before)

    def test_a_lorawan_device_s_appkey_and_the_session_of_its_join(self) -> None:
        keys = LoraKeys()
        keys.apply({"add": JOINING})
        alone = dataclasses.replace(JOINED, session=None)
        listed = [{"id": 1, "name": "Tide", "kind": "lorawan_join"}]
        self.assertEqual((keys.describe(), keys.keys()), (listed, Keys(joiners=(alone,))))
        for wrong in ({"dev_eui": "2a"}, {"app_key": JOINING["app_key"] + "0"}, {"name": ""},
                      {name: TIDE[name] for name in ("address", "network_key", "application_key")}):     # kept, never typed
            with self.subTest(wrong=wrong), self.assertRaises(ValueError) as refused:
                keys.apply({"replace": 1, "with": {**JOINING, **wrong}})
            self.assertEqual(found_in(str(refused.exception)), [])
        # Another device's session, or none, changes nothing; its own is kept once, under the name typed.
        for other in (alone, dataclasses.replace(JOINED, dev_eui=1), dataclasses.replace(JOINED, app_key=bytes(16))):
            self.assertFalse(keys.learn(other))
        self.assertTrue(keys.learn(from_joined_copy(json.loads(json.dumps(joined_copy(JOINED))))))
        self.assertFalse(keys.learn(JOINED))
        self.assertEqual((keys.describe(), keys.keys()), (listed, Keys(joiners=(JOINED,))))
        stored = json.loads(json.dumps(keys.stored()))
        self.assertEqual((LoraKeys(stored).keys(), Keys.from_copy(stored)), (keys.keys(), keys.keys()))
        self.assertEqual(LoraKeys([{**stored[0], "address": ""}]).describe(), [])
        self.assertEqual([from_joined_copy(each) for each in (None, TIDE, {}, TYPED)], [None] * 4)
        self.assertEqual(found_in(f"{JOINED!r} {keys!r} {keys.keys()!r} {core.Output(learned=[JOINED])!r}"), [])
        keys.apply({"replace": 1, "with": JOINING})     # typed again: its session is forgotten
        self.assertEqual(keys.keys(), Keys(joiners=(alone,)))

    def test_refuses_changing_and_repeating_nothing(self) -> None:
        keys = LoraKeys()
        keys.apply({"add": BOATS})
        before = keys.stored()
        for command in ({}, {"add": BOATS}, {"add": {**BOATS, "name": "Other", "key": TYPED + "00"}},
                        {"add": {**BOATS, "name": ""}}, {"add": {**BOATS, "name": "a" * 33}},
                        {"add": {**BOATS, "name": "a\nb"}}, {"add": {**BOATS, "name": 3}},
                        {"add": {**BOATS, "name": "Other", "key": None}}, {"add": {**BOATS, "kind": TYPED}},
                        {"add": {**BOATS, "name": "Other", TYPED: 1}}, {"add": TYPED}, {TYPED: 1}, {"remove": 9},
                        {"remove": True}, {"remove": TYPED}, {"remove": 1, "add": BOATS}, {"replace": 1},
                        {"replace": 2, "with": BOATS}, {"replace": 1, "with": TYPED}):
            with self.subTest(command=command), self.assertRaises(ValueError) as refused:
                keys.apply(command)
            self.assertEqual(found_in(str(refused.exception)), [])
            self.assertEqual(keys.stored(), before)

    def test_holds_a_bounded_number(self) -> None:
        keys = LoraKeys()
        for number in range(LIMIT):
            keys.apply({"add": {**BOATS, "name": f"Boat {number}"}})
        with self.assertRaisesRegex(ValueError, "50 keys at most"):
            keys.apply({"add": BOATS})

    def test_reads_back_what_it_stores_and_leaves_out_the_rest(self) -> None:
        keys = LoraKeys()
        keys.apply({"add": BOATS})
        keys.apply({"add": TIDE})
        stored = json.loads(json.dumps(keys.stored()))
        self.assertEqual(LoraKeys(stored).keys(), keys.keys())
        self.assertEqual(Keys.from_copy(stored), keys.keys())
        for saved in (None, "keys", {}, [None, 3, {}, {**stored[0], "key": "zz"}, {**stored[0], "key": "00"},
                                         {**stored[0], "name": ""}, {**stored[0], "kind": "other"},
                                         {**stored[1], "address": ""}, {**stored[1], "kind": "meshtastic"}]):
            with self.subTest(saved=saved):
                self.assertEqual(LoraKeys(saved).describe(), [])
                self.assertEqual(Keys.from_copy(saved), Keys())

    def test_what_does_not_read_stays_for_its_file_alone(self) -> None:
        keys = LoraKeys()
        keys.apply({"add": BOATS})
        boats, = json.loads(json.dumps(keys.stored()))
        later = {"kind": "meshtastic_pair", "name": "Later", "keys": [TYPED, None, 1.5]}
        named, wider = {**boats, "key": "02" * 16}, {**boats, "name": "Wide", "rounds": "14"}
        crowd = [{**boats, "name": f"Boat {number}"} for number in range(LIMIT)]
        for saved, names, unread in (
                ([later, boats], ["Boats"], [later]),                       # a kind of a later Radiolack's
                ([boats, named], ["Boats"], [named]),                       # a name twice
                ([wider, boats, None], ["Boats"], [wider, None]),           # a field, or an entry, that is not one
                ([*crowd, boats], [each["name"] for each in crowd], [boats]),
                ({"Boats": boats}, [], [{"Boats": boats}]), ([boats, boats], ["Boats"], [])):
            with self.subTest(unread=len(unread), names=len(names)):
                keys = LoraKeys(json.loads(json.dumps(saved)))
                self.assertEqual(([each["name"] for each in keys.describe()], keys.left_out), (names, len(unread)))
                self.assertEqual(keys.stored(), [*keys.copy(), *unread])
                self.assertEqual(keys.copy(), [each for each in crowd + [boats] if each["name"] in names])
                self.assertEqual(LoraKeys(keys.stored()).stored(), keys.stored())
                self.assertEqual(found_in(f"{keys!r} {keys!s}"), [])
        # Half a surrogate pair, which no Radiolack writes and no file of its own takes, does not stop the saving.
        keys = LoraKeys(json.loads('[{"kind": "other", "name": "\\ud800"}]'))
        self.assertEqual((keys.left_out, keys.stored()), (1, []))

    def test_never_shows_a_key_when_printed(self) -> None:
        keys = LoraKeys()
        keys.apply({"add": BOATS})
        keys.apply({"add": TIDE})
        block = core.Block(samples=None, rate_hz=1.0, frequency_hz=1.0, time_s=0.0,      # type: ignore[arg-type]
                           keys=keys.keys())
        for shown in (keys, keys.keys(), keys.keys().channels, keys.keys().devices, keys._held.values(), block):
            self.assertEqual(found_in(f"{shown!r} {shown!s}"), [])


class KeysFileTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name) / "radiolack"
        self.store = Store(self.directory)

    @unittest.skipUnless(os.name == "posix", "POSIX file modes")
    def test_the_user_alone_reads_it_from_its_first_byte(self) -> None:
        modes = []
        real = os.replace

        def replace(source: str, target: Path) -> None:
            modes.append(stat.S_IMODE(os.stat(source).st_mode))
            real(source, target)
        before = os.umask(0)        # the most open that a user may have
        self.addCleanup(os.umask, before)
        opened = []
        make = tempfile.mkstemp

        def mkstemp(**options):
            descriptor, name = make(**options)
            opened.append((stat.S_IMODE(os.fstat(descriptor).st_mode), os.fstat(descriptor).st_size))
            return descriptor, name
        with unittest.mock.patch("radiolack.store.os.replace", replace), \
                unittest.mock.patch("radiolack.store.tempfile.mkstemp", mkstemp):
            self.assertTrue(self.store.save(KEYS_FILE, {"keys": []}))
        self.assertEqual((opened, modes), ([(0o600, 0)], [0o600]))
        self.assertEqual(stat.S_IMODE((self.directory / KEYS_FILE).stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)

    def test_an_unreadable_one_is_set_aside_without_a_word_of_it(self) -> None:
        self.directory.mkdir()
        for content in (f'{{"version": 1, "keys": [{{"key": "{TYPED}"', f'"{BASE64}"',
                        b'{"version": 1, "x": "\xff"}'):
            with self.subTest(content=content):
                (self.directory / KEYS_FILE).write_bytes(content if isinstance(content, bytes) else content.encode())
                store = Store(self.directory)
                with self.assertLogs("radiolack.store", "WARNING") as logged:
                    self.assertEqual(store.load(KEYS_FILE), {})
                self.assertIn("not a file that Radiolack wrote", store.problem)
                for text in (*logged.output, store.problem):
                    self.assertEqual(found_in(text), [])
                    self.assertNotIn("0xff", text)
                self.assertFalse((self.directory / KEYS_FILE).exists())
        self.assertEqual(len(list(self.directory.glob(f"{KEYS_FILE}.invalid-*"))), 3)


class LeftOutTest(unittest.IsolatedAsyncioTestCase):
    """Saved keys that this version does not read: counted in the log, and
    still in their file once another key changes."""

    async def test_they_are_counted_and_stay_in_their_file(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name) / "radiolack"
        later = [{"kind": "meshtastic_pair", "name": "Later", "key": TYPED}, {**TIDE, "relay": BASE64}]
        Store(directory).save(KEYS_FILE, {"keys": later})
        for command, before, after in (({"add": BOATS}, [], ["Boats"]), ({"remove": 1}, ["Boats"], [])):
            with self.subTest(command=list(command)):
                with self.assertLogs("radiolack", "WARNING") as logged:
                    engine = Engine(FakeSource(), store=Store(directory))
                self.assertEqual(logged.output, ["WARNING:radiolack.engine:saved LoRa keys left out, which do not read "
                                                 "and stay in lora-keys.json: 2"])
                self.assertEqual([each["name"] for each in engine.lora_keys_state()["keys"]], before)
                engine.configure_lora_keys(command)
                engine.close()
                await asyncio.wait_for(engine.wait_closed(), WAIT_S)
                saved = Store(directory).load(KEYS_FILE)["keys"]
                self.assertEqual([each["name"] for each in saved[:-2]], after)
                self.assertEqual(saved[-2:], later)


class KeptAtTheStopTest(unittest.IsolatedAsyncioTestCase):
    """A session completed in the block that a plugin decodes as a client
    stops it: kept, whether or not the plugin starts again meanwhile."""

    async def test_the_latest_block_s_session_is_kept(self) -> None:
        for again in (False, True):
            with self.subTest(again=again):
                decoding, release, kept = threading.Event(), threading.Event(), []

                class Joining:
                    def __init__(self, rate_hz: float, settings: object) -> None:
                        pass

                    def process(self, block: core.Block) -> core.Output:
                        decoding.set()
                        release.wait(WAIT_S)
                        return core.Output(learned=[JOINED])
                plugin = dataclasses.replace(probe_plugins.HELD, make=Joining, keys=True)
                ignored = unittest.mock.Mock()
                host = PluginHost({plugin.id: plugin}, None, on_state=ignored, on_settings=ignored, reserve=ignored,
                                  release=ignored, learned=kept.append)
                self.addCleanup(host.close)
                self.addCleanup(release.set)
                host.configure({"id": plugin.id, "run": True}, None)
                host.feed_samples(np.zeros(1_000, np.complex64), 0.0, 100_000.0, 1.0, 1.0)
                self.assertTrue(await asyncio.to_thread(decoding.wait, WAIT_S))
                host.configure({"id": plugin.id, "run": False}, None)
                self.assertEqual(kept, [])
                release.set()
                if again:       # before the event loop hears of the block
                    host.configure({"id": plugin.id, "run": True}, None)
                await until(lambda: kept, WAIT_S)
                self.assertEqual(kept, [JOINED])


class NeverGivenBackTest(unittest.IsolatedAsyncioTestCase):
    """A key typed while a radio in a process of its own hears the
    fictitious mesh, or LoRaWAN's fictitious network: it reads the text
    there, and shows nowhere."""

    async def asyncSetUp(self) -> None:
        self.runs = FakeRtlTcpRuns(self)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.store = Store(self.root / "config")
        self.recent = RecentMessages()      # what a problem report tells
        self.enterContext(unittest.mock.patch("radiolack.report._recent", self.recent))
        self.log = io.StringIO()
        handler = logging.StreamHandler(self.log)
        handler.setLevel(logging.DEBUG)
        logger = logging.getLogger()
        level = logger.level
        logger.setLevel(logging.DEBUG)
        self.addCleanup(logger.setLevel, level)
        for each in (handler, self.recent):
            logger.addHandler(each)
            self.addCleanup(logger.removeHandler, each)
        self.engine = Engine(FakeSource(), sources=Sources(rtl_tcp_program=FAKE_RTL_TCP,
                                                           usb_devices=self.root / "usb"),
                             store=self.store, recordings=self.root / "recordings", radio_processes=True,
                             save_delay_s=0.05, plugins=PLUGINS)
        task = asyncio.ensure_future(self.engine.run())

        async def stop() -> None:
            self.engine.close()
            await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
            await asyncio.wait_for(task, WAIT_S)
        self.addAsyncCleanup(stop)

    def commands_and_environments(self, radio: RadioProcess) -> str:
        """The arguments and environments of this process, of the radio's
        and of those that it started."""
        shown = []
        for process in Path("/proc").iterdir():
            if not process.name.isdigit():
                continue
            with contextlib.suppress(OSError):
                parent = int((process / "stat").read_text().rpartition(")")[2].split()[1])
                if int(process.name) in (os.getpid(), radio._process.pid) or parent == radio._process.pid:
                    shown += [(process / name).read_bytes().decode("utf-8", "replace")
                              for name in ("cmdline", "environ")]
        self.assertGreaterEqual(len(shown), 6)      # this one, the radio's and its rtl_tcp
        return "\n".join((*shown, *sys.argv, *(f"{name}={value}" for name, value in os.environ.items())))

    @unittest.skipUnless(sys.platform == "linux", "reads /proc")
    async def test_reads_the_mesh_and_shows_nowhere(self) -> None:
        await self.read_and_look("lora-mesh", 434_100_000, "meshtastic", BOATS, {**BOATS, "key": TYPED + "00"}, "Made up",
                                 Keys((meshtastic.Channel("Boats", MESH_KEY),)), [MESH_KEY])

    @unittest.skipUnless(sys.platform == "linux", "reads /proc")
    async def test_reads_the_network_and_shows_nowhere(self) -> None:
        await self.read_and_look("lora-wan", 868_350_000, "lorawan", TIDE,
                                 {**TIDE, "network_key": TIDE["network_key"] + "00"}, "Tide 1.4 m",
                                 Keys(devices=(DEVICE,)), [WAN_NETWORK_KEY, WAN_APPLICATION_KEY])

    @unittest.skipUnless(sys.platform == "linux", "reads /proc")
    async def test_reads_a_device_that_joins_keeps_its_session_and_shows_nowhere(self) -> None:
        # The radio's process hears the join: Radiolack's keeps the session, for the next start.
        await self.read_and_look("lora-wan-join", 868_350_000, "lorawan", JOINING,
                                 {**JOINING, "app_key": JOINING["app_key"] + "00"}, "Joined 0.9 m",
                                 Keys(joiners=(JOINED,)), [WAN_APP_KEY, *wan_session_keys(7)])

    async def read_and_look(self, device: str, centre_hz: int, ticked: str, typed: dict, wrong: dict, text: str,
                            keys: Keys, secrets: list[bytes]) -> None:
        here, away = self.engine.subscribe(), self.engine.subscribe(device="5f0c2a91")
        radio = self.engine.add_radio({"kind": "rtl_sdr", "device": device})
        assert isinstance(radio, RadioProcess)
        given: list[object] = []
        told: list[str] = []

        def heard(message: object) -> None:
            given.append(message)
            if isinstance(message, dict) and message.get("type") == "plugin_results":
                told.extend(str(each["fields"].get("says")) for each in message["messages"])

        async def listen(subscription) -> None:
            while (message := await subscription.get()) is not None:
                if not isinstance(message, bytes):
                    heard(message)
        self.engine.configure_radios({"id": radio.id}, away)
        self.engine.configure_radios({"id": radio.id}, here)
        await message_where(here, state("source", lambda message: message["kind"] == "rtl_sdr"
                                        and message["status"] == "streaming"))
        listeners = [asyncio.ensure_future(listen(each)) for each in (here, away)]
        radio.configure({"centre_hz": centre_hz, "sample_rate_hz": 1_024_000})
        # Its journal saved and both its outputs read, by programs of this computer: more places to look in.
        radio.configure_plugin({"id": "lora", "run": True, "settings": {"lora_aprs": False, ticked: True},
                                "journal": True, "outputs": {name: {"on": True, "port": 0} for name in OUTPUTS}}, here)
        served: dict[str, bytearray] = {name: bytearray() for name in OUTPUTS}

        def ports() -> dict[str, int]:
            state = next((each for each in reversed(given) if isinstance(each, dict) and each["type"] == "plugins"), None)
            entry = next((each for each in state["plugins"] if each["id"] == "lora"), None) if state else None
            return {each["name"]: each["listening"] for each in entry["outputs"] if each["listening"]} if entry else {}
        await until(lambda: set(ports()) == set(OUTPUTS), WAIT_S)

        async def read_output(name: str) -> None:
            reader, writer = await asyncio.open_connection("127.0.0.1", ports()[name])
            try:
                while data := await reader.read(65_536):
                    served[name] += data
            except ConnectionError:
                pass
            finally:
                writer.close()
        listeners += [asyncio.ensure_future(read_output(name)) for name in OUTPUTS]
        for subscription in (here, away):
            radio.configure_plugin({"results": ["lora"]}, subscription)
        await until(lambda: any("encrypted" in says for says in told), 60)
        self.assertFalse(any(text in says for says in told))
        # Typed once with a mistake, which is refused, then as it is, while the plugin runs.
        with self.assertRaises(ValueError):
            self.engine.configure_lora_keys({"add": wrong})
        self.engine.configure_lora_keys({"add": typed})
        await until(lambda: any(text in says for says in told), 60)
        await until(lambda: (self.store.directory / KEYS_FILE).exists())
        await until(lambda: self.engine.keys == keys)
        radio.report({}, here)
        await until(lambda: any(isinstance(each, dict) and each["type"] == "report" for each in given))
        listed = [each["keys"] for each in given if isinstance(each, dict) and each["type"] == "lora_keys"]
        # Each interface.
        self.assertGreaterEqual(listed.count([{"id": 1, "name": typed["name"], "kind": typed["kind"]}]), 2)

        printed = io.StringIO()
        watch = watch_plugin.Watch(watch_plugin.build_parser().parse_args(["1", "lora", "--no-clear"]), printed)
        for message in given:
            if isinstance(message, dict) and message["type"] == "plugin_results":
                watch.entities = message["entities"]
                watch.show()
        self.assertIn(typed["name"], printed.getvalue())

        commands = self.commands_and_environments(radio)
        self.engine.close()
        await asyncio.wait_for(self.engine.wait_closed(), WAIT_S)
        await asyncio.gather(*listeners)
        held = {"messages": json.dumps(given, ensure_ascii=False), "log": self.log.getvalue(),
                "recent messages": "\n".join(self.recent.lines()), "watch_plugin": printed.getvalue(),
                "processes": commands, **{name: data.decode("latin-1") for name, data in served.items()}}
        for path in self.root.rglob("*"):
            if path.is_file() and path.name != KEYS_FILE:
                held[str(path.relative_to(self.root))] = path.read_bytes().decode("utf-8", "replace")
        self.assertIn(f"config/{SETTINGS_FILE}", held)
        # What the key decrypts is in the clear in the journal and in JSON, as the settings say; KISS has LoRa APRS alone.
        journal, = (content for name, content in held.items() if re.fullmatch(r"recordings/.*_lora\.txt", name))
        self.assertIn(text, journal)
        self.assertTrue(any(text in json.loads(line)["text"] for line in held["json"].splitlines()))
        self.assertEqual(held["kiss"], "")
        for where, content in held.items():
            with self.subTest(where=where):
                self.assertEqual(found_in(content), [])
        # Its one place, where the next Radiolack finds it.
        self.assertEqual(found_in((self.store.directory / KEYS_FILE).read_text()), [key.hex() for key in secrets])
        self.assertEqual(LoraKeys(Store(self.store.directory).load(KEYS_FILE)["keys"]).keys(), keys)
        # An output added joins the places looked in.
        self.assertEqual([each.name for each in self.engine.plugins["lora"].outputs], list(OUTPUTS))
