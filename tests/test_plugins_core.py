"""The plugins' core (radiolack.plugins.core): the declarations, their
settings, the results, and a plugin running in its thread with its queue,
on synthetic blocks."""

from __future__ import annotations

import dataclasses
import math
import threading
import time
import unittest
from unittest import mock

import numpy as np

from radiolack import pngfile
from radiolack.plugins import PLUGINS, acars, adsb, aprs, core, ism, pagers
from radiolack.plugins.core import (ChannelInput, Live, Mesh, Output, Picture, Plugin, PluginRun, Reservation, Results,
                                    Setting, TransmitFunction, _Channel, channel_waits, load_plugins, rate_waits)
from tests import probe_plugins
from tests.fakes import captured_log
from tests.test_sstv import png_pixels

RATE_HZ = 245_760.0
CENTRE_HZ = 145_000_000.0


def eventually(condition, timeout_s: float = 5.0) -> None:
    """Wait until ``condition()`` holds; fail after ``timeout_s``."""
    deadline = time.monotonic() + timeout_s
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("the condition never held")
        time.sleep(0.005)


def tone(count: int, offset_hz: float, rate_hz: float = RATE_HZ) -> np.ndarray:
    return (0.1 * np.exp(2j * np.pi * offset_hz * np.arange(count) / rate_hz)).astype(np.complex64)


def gain(taken: _Channel, frequency_hz: float) -> float:
    """What a channel's filter does to a tone, in dB, once it is full."""
    heard = taken.filter.process(tone(round(RATE_HZ), frequency_hz))
    return 20 * math.log10(np.sqrt(np.mean(np.abs(heard[len(heard) // 2:]) ** 2)) / 0.1)


class Changes:
    """Counts the state changes a run reports, from its thread."""

    def __init__(self) -> None:
        self.count = 0
        self._lock = threading.Lock()

    def __call__(self) -> None:
        with self._lock:
            self.count += 1


class Journal:
    """A journal's writer that keeps the batches of lines, and takes
    ``takes`` batches at most."""

    def __init__(self, takes: int | None = None) -> None:
        self.batches: list[list[tuple[float, str]]] = []
        self._takes = takes

    def write(self, lines) -> bool:
        if self._takes is not None and len(self.batches) >= self._takes:
            return False
        self.batches.append(list(lines))
        return True

    @property
    def lines(self) -> list[tuple[float, str]]:
        return [line for batch in self.batches for line in batch]


class SettingTest(unittest.TestCase):
    def test_checks_each_kind(self) -> None:
        box = Setting("on", "On", "bool", False)
        self.assertIs(box.checked(True), True)
        with self.assertRaisesRegex(ValueError, "On must be true or false"):
            box.checked(1)
        choice = Setting("mode", "Mode", "choice", "a", options=(("a", "A"), ("b", "B")))
        self.assertEqual(choice.checked("b"), "b")
        with self.assertRaisesRegex(ValueError, "Mode must be one of: a, b"):
            choice.checked("c")
        number = Setting("gain", "Gain", "number", 2, low=0, high=10, step=2, integer=True)
        self.assertEqual(number.checked(5.2), 6)
        self.assertIsInstance(number.checked(5.2), int)
        self.assertEqual(number.checked(10), 10)
        for wrong in (11, -1, True, "3", float("nan"), None):
            with self.assertRaises(ValueError):
                number.checked(wrong)

    def test_refuses_a_wrong_declaration(self) -> None:
        with self.assertRaisesRegex(ValueError, "unknown kind"):
            Setting("x", "X", "list", "")
        with self.assertRaisesRegex(ValueError, "checked by its plugin"):
            Setting("x", "X", "text", "")
        with self.assertRaisesRegex(ValueError, "checked by its plugin"):
            Setting("x", "X", "bool", True, check=str.strip)
        with self.assertRaisesRegex(ValueError, "its default"):
            Setting("x", "X", "text", " a", check=str.strip)

    def test_checks_a_text_through_its_plugin(self) -> None:
        def check(text: str) -> str:
            if "!" in text:
                raise ValueError("no exclamation")
            return text.strip()

        text = Setting("notes", "Notes", "text", "", check=check)
        self.assertEqual(text.checked(" a "), "a")
        with self.assertRaisesRegex(ValueError, "no exclamation"):
            text.checked("a!")
        for wrong in (1, None, True, ["a"]):
            with self.assertRaisesRegex(ValueError, "Notes must be a text"):
                text.checked(wrong)
        # Bounded in bytes as sent: its two quotes and each escape count.
        self.assertEqual(len(text.checked("a" * 61438)), 61438)
        for long in ("a" * 61439, "\\" * 30720, "\u00e9" * 10240):
            with self.subTest(length=len(long)), self.assertRaisesRegex(ValueError, "^Notes must take 61440 bytes "
                                                                                     "at most once sent$"):
                text.checked(long)
        self.assertEqual(text.describe()["type"], "text")
        with self.assertRaisesRegex(ValueError, "finite limits"):
            Setting("x", "X", "number", 0)
        with self.assertRaisesRegex(ValueError, "needs options"):
            Setting("x", "X", "choice", "a")
        with self.assertRaisesRegex(ValueError, "its default"):
            Setting("x", "X", "number", 20, low=0, high=10)

    def test_describes_itself(self) -> None:
        number = Setting("gain", "Gain", "number", 2.0, low=0, high=10, step=0.5)
        self.assertEqual(number.describe(), {"key": "gain", "name": "Gain", "type": "number", "default": 2.0,
                                             "options": [], "range": [0, 10, 0.5], "integer": False,
                                             "planned": False, "group": "", "hint": ""})
        choice = Setting("mode", "Mode", "choice", "a", options=(("a", "A"),))
        self.assertEqual(choice.describe()["options"], [{"value": "a", "name": "A"}])
        self.assertIsNone(choice.describe()["range"])

    def test_a_number_s_or_a_text_s_field_may_show_a_hint_while_empty(self) -> None:
        # The pagers' Only these addresses: "Every address" while empty (plugins.md, Where Pagers stands).
        text = Setting("only", "Only", "text", "", check=str, hint="Every address")
        self.assertEqual(text.describe()["hint"], "Every address")
        self.assertEqual(Setting("gain", "Gain", "number", 2, low=0, high=10, hint="Automatic").describe()["hint"],
                         "Automatic")
        # Not a box's nor a list's, nor a field that the band plan fills, which says so; a few words on one line.
        for kind, extra in (("bool", {}), ("choice", {"options": (("a", "A"),)})):
            with self.assertRaisesRegex(ValueError, "a hint is a few words on one line"):
                Setting("x", "X", kind, True if kind == "bool" else "a", hint="Hint", **extra)
        with self.assertRaisesRegex(ValueError, "a hint is a few words on one line"):
            Setting("frequency_hz", "Frequency", "number", 0, low=0, high=10, planned=True, hint="Hint")
        for hint in (" Hint", "Two\nlines", "x" * 41):
            with self.subTest(hint=hint), self.assertRaisesRegex(ValueError, "a hint is a few words on one line"):
                Setting("only", "Only", "text", "", check=str, hint=hint)

    def test_a_setting_may_show_under_its_group_s_heading(self) -> None:
        box = Setting("protocol_nexus", "Nexus", "bool", True, group="Weather protocols")
        self.assertEqual(box.describe()["group"], "Weather protocols")
        with self.assertRaisesRegex(ValueError, "no space around it"):
            Setting("protocol_nexus", "Nexus", "bool", True, group=" Weather")

    def test_a_note_goes_under_one_of_its_settings_headings(self) -> None:
        def make(rate_hz, settings):
            return None

        box = Setting("protocol_nexus", "Nexus", "bool", True, group="Weather protocols")
        plain = {"id": "x", "name": "X", "family": "open", "input": "receiver", "rates": (1.0, 2.0), "make": make,
                 "settings": (box,)}
        plugin = Plugin(**plain, notes=(("Weather protocols", "A line."),))
        self.assertEqual(plugin.describe()["notes"], [{"group": "Weather protocols", "text": "A line."}])
        for notes in ((("Other", "A line."),), (("Weather protocols", ""),), (("Weather protocols", " A"),),
                      (("Weather protocols", "A"), ("Weather protocols", "B"))):
            with self.subTest(notes=notes), self.assertRaisesRegex(ValueError, "each note"):
                Plugin(**plain, notes=notes)

    def test_only_a_number_takes_the_band_plan_s(self) -> None:
        self.assertTrue(Setting("f", "F", "number", 0, low=0, high=1e9, planned=True).describe()["planned"])
        with self.assertRaisesRegex(ValueError, "only a number"):
            Setting("f", "F", "choice", "a", options=(("a", "A"),), planned=True)


class PluginTest(unittest.TestCase):
    def test_refuses_a_wrong_declaration(self) -> None:
        def make(rate_hz, settings):
            return None

        good = {"id": "x", "name": "X", "family": "open", "input": "receiver", "rates": (1.0, 2.0), "make": make}
        Plugin(**good)
        choice = Setting("listen", "Listen", "choice", "a", options=(("a", "A"),))
        listen = Setting("listen", "Listen", "choice", "audio", options=(("audio", "VFO"), ("receiver", "All")))
        for wrong, message in (({"id": "1x"}, "id"), ({"id": "a-b"}, "id"), ({"family": "secret"}, "family"),
                               ({"input": "recording"}, "input"), ({"rates": (2.0, 1.0)}, "rates"),
                               ({"rates": (0.0, 1.0)}, "rates"), ({"views": ("gallery",)}, "view"),
                               ({"input": "channel"}, "channel"), ({"messages": 0}, "limits"),
                               ({"input": "channels"}, "several channels alone names them"),
                               ({"channels": lambda settings, planned: ()}, "several channels alone names them"),
                               ({"input": "vfo"}, "the VFO's channel alone names it"),
                               ({"vfo_channel": lambda settings: ChannelInput(0.0, 1e4, 2.5e4)},
                                "the VFO's channel alone names it"),
                               ({"input": "vfo", "vfo_channel": lambda settings: ChannelInput(0.0, 1e4, 2.5e4),
                                 "reserve": lambda settings: Reservation(1e6, (1e6,))},
                                "a receiver or channel plugin alone reserves its receiver"),
                               ({"settings": (Setting("a", "A", "bool", False),) * 2}, "share a key"),
                               ({"input": "audio", "reserve": lambda settings: Reservation(1e6, (1e6,))},
                                "a receiver or channel plugin alone reserves its receiver"),
                               ({"modes": ("NFM",)}, "names its modes"),
                               ({"input_setting": "listen"}, "chosen among its settings"),
                               ({"input_setting": "listen", "settings": (choice,)}, "chosen among its settings"),
                               ({"input_setting": "listen", "settings": (listen,)}, "its input setting's default"),
                               ({"entity_names": ("station",)}, "entities' names"),
                               ({"entity_names": ("station", "")}, "entities' names"),
                               ({"entity_names": (" station", "stations")}, "entities' names"),
                               ({"track_s": 0.0}, "tracks"), ({"track_s": float("inf")}, "tracks"),
                               ({"journal": ""}, "journal's format"), ({"journal": " "}, "journal's format"),
                               ({"journal": 3}, "journal's format"),
                               ({"journal_parts": ("a",)}, "journal's parts"),
                               ({"journal": "WSJT-X", "journal_parts": ("a", "a")}, "journal's parts"),
                               ({"journal": "WSJT-X", "journal_parts": ("A",)}, "journal's parts"),
                               ({"journal": "WSJT-X", "journal_parts": ("2a",)}, "journal's parts"),
                               ({"journal": "WSJT-X", "journal_parts": ("a-b",)}, "journal's parts"),
                               ({"journal": "WSJT-X", "journal_parts": ("a" * 17,)}, "journal's parts"),
                               ({"suggested": {"": {"colour": "red"}}}, "suggested settings for 'any type'"),
                               ({"suggested": {"satellite": {"listen": "x"}}, "settings": (choice,)},
                                "suggested settings for 'satellite'"),
                               ({"suggested": {"": ["listen"]}}, "suggested settings"),
                               ({"suggested": {3: {}}}, "suggested settings go by the band plan's types"),
                               ({"transmit": (TransmitFunction("beacon", "Beacon", "Beacons"),) * 2},
                                "two transmit functions share an id"),
                               ({"groups": (("weather", "Weather"), ("weather", "Tyres"))}, "each group"),
                               ({"groups": (("", "Weather"),)}, "each group"),
                               ({"groups": (("weather", " Weather"),)}, "each group"),
                               ({"groups": (("weather", "Weather"),), "views": ("journal",)},
                                "its groups are its table's"),
                               ({"names": True, "views": ("journal",)}, "its entities are named in its table"),
                               ({"map_once_placed": True, "views": ("table",)}, "a map shown once placed"),
                               ({"journal_name": "Messages", "views": ("table",)}, "its journal's name"),
                               ({"journal_name": " Messages"}, "its journal's name"),
                               ({"journal_name": ""}, "its journal's name"),
                               ({"journal_name": "M" * 21}, "its journal's name")):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(ValueError, message):
                Plugin(**{**good, **wrong})

    def test_changes_and_restores_its_settings(self) -> None:
        plugin = probe_plugins.PLUGIN
        self.assertEqual(plugin.defaults(), {"every": 1, "label": "one", "fail": False})
        self.assertEqual(plugin.changed(plugin.defaults(), {"every": 3.4}),
                         {"every": 3, "label": "one", "fail": False})
        with self.assertRaisesRegex(ValueError, "unknown setting of Probe: colour"):
            plugin.changed(plugin.defaults(), {"colour": "red"})
        with self.assertRaisesRegex(ValueError, "must be an object"):
            plugin.changed(plugin.defaults(), ["every"])
        with self.assertLogs("radiolack.plugins.core", "WARNING"):
            restored = plugin.restored({"every": 500, "label": "two", "other": 1})
        self.assertEqual(restored, {"every": 1, "label": "two", "fail": False})
        self.assertEqual(plugin.restored("not saved"), plugin.defaults())

    def test_describes_itself_for_the_hello(self) -> None:
        described = probe_plugins.AUDIO.describe()
        self.assertEqual(described, {"id": "probe_audio", "name": "Audio probe", "family": "private",
                                     "input": "audio", "inputs": ["audio"], "modes": [], "reserves": False,
                                     "views": ["table"], "entity_names": ["entity", "entities"], "track_s": 120.0,
                                     "journal": None, "settings": [], "suggested": {}, "outputs": [],
                                     "transmit": [], "images": 0, "groups": [], "names": False, "notes": [],
                                     "map_once_placed": False, "journal_name": "Journal", "keys": False,
                                     "transmit_part": None})
        self.assertTrue(probe_plugins.RESERVING.describe()["reserves"])
        # The ISM sensors take names, in their table.
        self.assertTrue(ism.PLUGIN.describe()["names"])
        # Their map shows once a sensor gives its position.
        self.assertEqual((ism.PLUGIN.describe()["views"], ism.PLUGIN.describe()["map_once_placed"]),
                         (["map", "table", "journal"], True))
        # ACARS's too, its messages first.
        self.assertEqual((acars.PLUGIN.describe()["views"], acars.PLUGIN.describe()["map_once_placed"]),
                         (["journal", "table", "map"], True))
        # The pagers' messages come first too, without a map.
        self.assertEqual((pagers.PLUGIN.describe()["views"], pagers.PLUGIN.describe()["map_once_placed"]),
                         (["journal", "table"], False))

    def test_declares_its_transmit_functions_for_the_hello(self) -> None:
        # APRS's five, shown greyed (outputs-and-transmit.md, Inventory and The interface); ADS-B has none.
        self.assertEqual([function["id"] for function in aprs.PLUGIN.describe()["transmit"]],
                         ["beacon", "acks", "messages", "digipeating", "kiss"])
        transmit = aprs.PLUGIN.describe()["transmit"]
        # The settings' defaults, nothing personal, as the interface shows them greyed.
        self.assertEqual(transmit[0], {"id": "beacon", "name": "Position beacon", "line": "Your position every 30 min",
                                       "settings": [{"label": "Interval", "value": "30 min"},
                                                    {"label": "Symbol", "value": "House"},
                                                    {"label": "Comment", "value": ""},
                                                    {"label": "Path", "value": "WIDE1-1"}]})
        self.assertEqual([(function["id"], function["settings"]) for function in transmit[1:]],
                         [("acks", []), ("messages", [{"label": "Path", "value": "WIDE1-1"}]), ("digipeating", []),
                          ("kiss", [])])
        self.assertEqual(adsb.PLUGIN.describe()["transmit"], [])
        with self.assertRaisesRegex(ValueError, "each setting needs a label"):
            TransmitFunction("beacon", "Beacon", "Beacons", settings=((" ", "30 min"),))
        for wrong, message in ((("Beacon", "Beacon", "Beacons"), "id"), (("a-b", "Beacon", "Beacons"), "id"),
                               (("1a", "Beacon", "Beacons"), "id"), (("beacon", " ", "Beacons"), "a name and a line"),
                               (("beacon", "Beacon", ""), "a name and a line")):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(ValueError, message):
                TransmitFunction(*wrong)

    def test_declares_what_its_suggestion_sets_by_the_plan_s_types(self) -> None:
        # APRS's channel, wider on a satellite's entry (plugins.md, The band plan and the suggestion).
        self.assertEqual(aprs.PLUGIN.describe()["suggested"],
                         {"": {"listen": "channel", "width": "12.5"}, "satellite": {"listen": "channel", "width": "20"}})
        self.assertEqual(adsb.PLUGIN.describe()["suggested"], {})       # its suggestion opens a card

    def test_its_settings_may_choose_its_input(self) -> None:
        plugin = probe_plugins.LISTENING
        self.assertEqual(plugin.inputs, ("channel", "audio"))
        self.assertEqual(plugin.describe()["inputs"], ["channel", "audio"])
        self.assertEqual(plugin.input_for(plugin.defaults()), "channel")
        self.assertEqual(plugin.input_for({**plugin.defaults(), "listen": "audio"}), "audio")
        self.assertEqual(probe_plugins.AUDIO.input_for({}), "audio")

    def test_a_reservation_names_a_frequency_rates_and_a_bandwidth(self) -> None:
        self.assertEqual(probe_plugins.RESERVING.reserve({"centre_hz": 2e6, "fail": False}),
                         Reservation(2e6, probe_plugins.RESERVED_RATES_HZ, probe_plugins.RESERVED_BANDWIDTH_HZ))
        self.assertEqual(Reservation(2e6, (1e6,)).min_bandwidth_hz, 0.0)
        for centre_hz, rates_hz in ((0.0, (1e6,)), (float("nan"), (1e6,)), (1e6, ()), (1e6, (1e6, -1.0)),
                                    (1e6, (float("inf"),))):
            with self.subTest(centre_hz=centre_hz, rates_hz=rates_hz), \
                    self.assertRaisesRegex(ValueError, "a reservation needs a centre frequency and rates above 0"):
                Reservation(centre_hz, rates_hz)
        for bandwidth_hz in (-1.0, float("nan"), float("inf")):
            with self.subTest(bandwidth_hz=bandwidth_hz), \
                    self.assertRaisesRegex(ValueError, "a reservation's bandwidth is 0 or above"):
                Reservation(1e6, (1e6,), bandwidth_hz)


class LoadTest(unittest.TestCase):
    def test_loads_a_module_and_its_other_names(self) -> None:
        plugins = load_plugins(probe_plugins.NAMES)
        self.assertEqual(list(plugins), ["probe", "probe_channel", "probe_audio", "probe_held",
                                         "probe_reserving"])
        self.assertIs(plugins["probe_channel"], probe_plugins.CHANNEL)

    def test_refuses_what_gives_no_plugin(self) -> None:
        for names, message in ((["tests.no_such_module"], "no plugin"), (["tests.probe_plugins:NOTHING"], "no plugin"),
                               (["tests.probe_plugins:RELEASE"], "not a plugin"),
                               (["tests.probe_plugins", "tests.probe_plugins"], "two plugins")):
            with self.subTest(names=names), self.assertRaisesRegex(ValueError, message):
                load_plugins(names)

    def test_the_package_ships_ads_b_aprs_the_satellites_sstv_ism_ais_the_pagers_meteor_m_ft8_lora_navtex_the_fax_and_acars(self) -> None:
        from radiolack.plugins import (PLUGINS, acars, adsb, ais, aprs, faxplugin, ft8plugin, ism, lora, meteor, navtexplugin,
                                       pagers, satellites, sstvplugin)
        self.assertEqual(load_plugins(PLUGINS), {"adsb": adsb.PLUGIN, "aprs": aprs.PLUGIN,
                                                 "satellites": satellites.PLUGIN, "sstv": sstvplugin.PLUGIN,
                                                 "ism": ism.PLUGIN, "ais": ais.PLUGIN, "pagers": pagers.PLUGIN,
                                                 "meteor": meteor.PLUGIN, "ft8": ft8plugin.PLUGIN, "lora": lora.PLUGIN,
                                                 "navtex": navtexplugin.PLUGIN, "fax": faxplugin.PLUGIN,
                                                 "acars": acars.PLUGIN})


class ImagesTest(unittest.TestCase):
    """A plugin's images (SSTV's pull request 4): what it shows, the image
    being received copied row by row, and the images that ended, as PNG
    files, the latest few."""

    @staticmethod
    def picture(key: str, rows: int, value: int = 7, height: int = 4, fields: dict | None = None) -> Picture:
        return Picture(key, 100.0, f"Test {key}", np.full((rows, 3, 3), value, np.uint8), height, fields or {})

    def test_the_image_being_received_goes_by_the_rows_a_client_lacks(self) -> None:
        results = Results(images=2)
        self.assertEqual(results.live(None, 0), ({}, None, b""))
        results.add(Output(live=Live({"state": "receiving"}, self.picture("a", 2))), 1.0)
        fields, image, pixels = results.live(None, 0)
        self.assertEqual(fields, {"state": "receiving"})
        self.assertEqual(image, {"key": "a", "started_s": 100.0, "label": "Test a", "width": 3, "height": 4,
                                 "rows": 2, "first_row": 0, "fields": {}})
        self.assertEqual(pixels, bytes([7]) * 18)
        version = results.live_version
        # The next rows, and the one before them, which a mode may finish later.
        results.add(Output(live=Live({}, self.picture("a", 3, value=9))), 2.0)
        self.assertGreater(results.live_version, version)
        _, image, pixels = results.live("a", 2)
        self.assertEqual((image["rows"], image["first_row"]), (3, 1))
        self.assertEqual(pixels, bytes([9]) * 18)
        # The rows kept before stay as they came.
        self.assertEqual(results.live("b", 0)[2], bytes([7]) * 9 + bytes([9]) * 18)
        # Another image starts afresh; none shown, none sent.
        results.add(Output(live=Live({}, self.picture("b", 1, value=3))), 3.0)
        self.assertEqual(results.live("a", 3)[1:], ({"key": "b", "started_s": 100.0, "label": "Test b", "width": 3,
                                                     "height": 4, "rows": 1, "first_row": 0, "fields": {}},
                                                    bytes([3]) * 9))
        results.add(Output(live=Live({"state": "waiting"})), 4.0)
        self.assertEqual(results.live("b", 1), ({"state": "waiting"}, None, b""))
        # A block without live leaves what it showed.
        version = results.live_version
        results.add(Output(messages=[{"n": 1}]), 5.0)
        self.assertEqual(results.live_version, version)

    def test_a_grey_image_that_grows(self) -> None:
        # A weather chart: grey, and nothing tells its length beforehand.
        results = Results(images=2)
        rows = np.arange(24, dtype=np.uint8).reshape(6, 4)
        results.add(Output(live=Live({}, Picture("c", 1.0, "chart", rows[:2], 4))), 1.0)
        _, image, pixels = results.live(None, 0)
        self.assertEqual((image["width"], image["height"], image["rows"], image["grey"]), (4, 4, 2, True))
        self.assertEqual(pixels, rows[:2].tobytes())
        # More room for it: a client keeps the rows it holds and receives the next ones alone.
        results.add(Output(live=Live({}, Picture("c", 1.0, "chart", rows[:5], 8))), 2.0)
        _, image, pixels = results.live("c", 2)
        self.assertEqual((image["height"], image["rows"], image["first_row"]), (8, 5, 1))
        self.assertEqual(pixels, rows[1:5].tobytes())
        self.assertEqual(results.live(None, 0)[2], rows[:5].tobytes())
        # Ended, a grey file, and one of its thumbnail; its overlay drawn in its colour.
        chart = np.full((600, 500), 200, np.uint8)
        overlay = np.zeros_like(chart)
        overlay[7, 9] = 255
        results.add(Output(pictures=[Picture("c", 1.0, "chart", chart, 600, overlay=overlay, overlay_rgb=(1, 2, 3))]),
                    3.0)
        kept = results.image(1)
        assert kept is not None
        self.assertEqual(png_pixels(kept["png"], colour=0), (500, 600, chart.tobytes()))
        self.assertEqual(png_pixels(kept["thumbnail"], colour=0), (320, 384, bytes([200]) * 320 * 384))
        width, _, lined = png_pixels(kept["png_saved"])
        at = 3 * (7 * width + 9)
        self.assertEqual((lined[at:at + 3], lined[:3]), (bytes((1, 2, 3)), bytes([200] * 3)))

    def test_a_large_image_joined_late_goes_a_part_at_a_time(self) -> None:
        results = Results(images=2)
        rows = np.random.default_rng(5).integers(0, 256, (400, 1810), np.uint8)
        results.add(Output(live=Live({}, Picture("c", 1.0, "chart", rows, 500))), 1.0)
        held, received = 0, bytearray()
        for part in range(1, 20):
            _, image, pixels = results.live("c" if held else None, held)
            self.assertLessEqual(len(pixels), core.LIVE_BYTES)
            del received[image["first_row"] * 1810:]
            received += pixels
            self.assertGreater(image["rows"], held)
            held = image["rows"]
            if held == results.live_rows:
                break
        self.assertEqual((bytes(received), part), (rows.tobytes(), 6))
        # However wide its rows, two at least, so that it goes on.
        results.add(Output(live=Live({}, Picture("w", 1.0, "wide", np.zeros((4, 8192, 3), np.uint8), 4))), 2.0)
        with mock.patch.object(core, "LIVE_BYTES", 1000):
            self.assertEqual([results.live("w", rows)[1]["rows"] for rows in (0, 2, 3)], [2, 3, 4])
        results.add(Output(live=Live({})), 3.0)
        self.assertEqual(results.live_rows, 0)

    def test_keeps_the_latest_images_as_png_files(self) -> None:
        results = Results(images=2)
        version = results.version
        for number in range(3):
            results.add(Output(pictures=[self.picture(str(number), 4, value=number, fields={"n": number})]), 1.0)
        self.assertGreater(results.version, version)
        self.assertEqual(results.latest_image(), 3)
        listed = results.images()
        self.assertEqual([(image["number"], image["label"], image["fields"], image["saved"]) for image in listed],
                         [(3, "Test 2", {"n": 2}, False), (2, "Test 1", {"n": 1}, False)])
        self.assertIsNone(results.image(1))
        image = results.image(3)
        self.assertEqual(len(image["png"]), listed[0]["bytes"])
        self.assertEqual(image["png"], pngfile.encode(np.full((4, 3, 3), 2, np.uint8)))
        # Saved, its results change once.
        version = results.version
        results.saved(3)
        results.saved(3)
        self.assertEqual(results.version, version + 1)
        self.assertTrue(results.images()[0]["saved"])
        # A field that came after the image, its call sign.
        results.add(Output(amended={"1": {"call": "QX0AA"}, "9": {"call": "QX0BB"}}), 2.0)
        self.assertEqual(results.images()[1]["fields"], {"n": 1, "call": "QX0AA"})
        # An image that ended without a row is left out.
        results.add(Output(pictures=[self.picture("4", 0)]), 3.0)
        self.assertEqual(results.latest_image(), 3)

    def test_an_image_adjusted_by_hand_from_its_first_rows_on(self) -> None:
        results = Results(images=1)
        self.assertFalse(results.adjust("a", 3, 0.0))
        results.add(Output(live=Live({}, self.picture("a", 2, height=4, fields={"n": 1}))), 1.0)
        version, live_version = results.version, results.live_version
        self.assertTrue(results.adjust("a", 3, -12.5))
        self.assertEqual((results.version, results.live_version), (version, live_version + 1))
        self.assertTrue(results.adjust("a", 3, -12.5))        # as it is: nothing changes
        self.assertEqual(results.live_version, live_version + 1)
        # Its rows come on, as received, and it ends so adjusted.
        results.add(Output(live=Live({}, self.picture("a", 3, height=4, fields={"n": 2}))), 2.0)
        fields, image, pixels = results.live(None, 0)
        self.assertEqual((image["fields"], len(pixels)), ({"n": 2, "shift": 3, "slant_ppm": -12.5}, 3 * 3 * 3))
        results.add(Output(live=Live({}), pictures=[self.picture("a", 4, fields={"n": 3})]), 3.0)
        [listed] = results.images()
        self.assertEqual((listed["key"], listed["fields"]), ("a", {"n": 3, "shift": 3, "slant_ppm": -12.5}))
        self.assertEqual(results.image(1)["adjusted"], (3, -12.5))
        # Saved so; adjusted otherwise while it was being saved, it is not.
        results.saved(1)
        self.assertFalse(results.images()[0]["saved"])
        results.saved(1, (3, -12.5))
        self.assertTrue(results.images()[0]["saved"])
        # Taken back, it is as received, no longer the one saved.
        version = results.version
        self.assertTrue(results.adjust("a", 0, 0.0))
        [listed] = results.images()
        self.assertEqual((listed["fields"], listed["saved"], results.version), ({"n": 3}, False, version + 1))
        self.assertIsNone(results.image(1)["adjusted"])
        # Gone from the gallery, it takes its adjustment with it.
        results.adjust("a", 1, 0.0)
        results.add(Output(live=Live({}), pictures=[self.picture("b", 4)]), 4.0)
        self.assertFalse(results.adjust("a", 2, 0.0))
        self.assertEqual(results._adjusted, {})

    def test_a_png_file_reads_back_as_written_and_no_other(self) -> None:
        noise = np.random.default_rng(2).integers(0, 256, (5, 7, 3), np.uint8)
        for pixels in (noise, noise[:, :, 0]):
            np.testing.assert_array_equal(pngfile.decode(pngfile.encode(pixels)), pixels)
        data = pngfile.encode(noise)
        at = data.index(b"IHDR") + 12
        for wrong in (b"", b"GIF89a", data[:20], data[:60], data[:at] + b"\x10" + data[at + 1:],
                      data[:at + 1] + b"\x06" + data[at + 2:]):
            with self.subTest(wrong=wrong[:30]), self.assertRaises(ValueError):
                pngfile.decode(wrong)

    def test_refuses_images_it_cannot_keep(self) -> None:
        results = Results(images=2)
        for output in (Output(pictures=[Picture("a", 1.0, "x", np.zeros(6, np.uint8), 2)]),
                       Output(pictures=[Picture("a", 1.0, "x", np.zeros((2, 3, 4), np.uint8), 2)]),
                       Output(pictures=[Picture("a", 1.0, "x", np.zeros((2, 3, 3), np.float32), 2)]),
                       Output(live=Live({}, self.picture("a", 5, height=4))),
                       Output(live=Live({}, self.picture("a", 1, height=pngfile.MAX_SIDE + 1)))):
            with self.subTest(output=output), self.assertRaises((TypeError, ValueError)):
                results.add(output, 1.0)

    def test_an_image_seen_several_ways_keeps_each_view(self) -> None:
        results = Results(images=2)
        colour = np.full((3, 4, 3), 200, np.uint8)
        grey = np.full((3, 4), 50, np.uint8)
        results.add(Output(pictures=[Picture("p", 1.0, "n24", colour, 3, {"lines": 3}, "colour",
                                             {"ch1": grey, "ch2": grey})]), 1.0)
        [listed] = results.images()
        self.assertEqual(listed["views"], ["colour", "ch1", "ch2"])
        image = results.image(1)
        assert image is not None
        self.assertEqual(image["view"], "colour")
        self.assertEqual(png_pixels(image["views"]["ch1"], colour=0), (4, 3, grey.tobytes()))
        self.assertEqual(listed["views_bytes"], [len(image["png"]), len(image["views"]["ch1"]),
                                                 len(image["views"]["ch2"])])
        # An image of one view says none.
        results.add(Output(pictures=[self.picture("q", 2)]), 2.0)
        self.assertNotIn("views", results.images()[0])
        for views, view in (({"CH1": grey}, "colour"), ({"ch1": grey}, ""), ({"colour": grey}, "colour"),
                            ({"ch1": grey[:2]}, "colour"), ({"ch1": grey.astype(np.int16)}, "colour"),
                            ({"ch1": np.zeros((3, 4, 4), np.uint8)}, "colour"), ({"1ch": grey}, "colour")):
            with self.subTest(views=list(views), view=view), self.assertRaises(TypeError):
                results.add(Output(pictures=[Picture("r", 3.0, "x", colour, 3, {}, view, views)]), 3.0)

    def test_an_image_s_overlay(self) -> None:
        results = Results(images=2)
        colour = np.full((3, 4, 3), 200, np.uint8)
        grey = np.full((3, 4), 50, np.uint8)
        overlay = np.zeros((3, 4), np.uint8)
        overlay[1, 2] = 255
        results.add(Output(pictures=[Picture("p", 1.0, "n24", colour, 3, {}, "colour", {"ch1": grey}, overlay,
                                             (9, 8, 7))]), 1.0)
        image = results.image(1)
        assert image is not None
        [listed] = results.images()
        self.assertEqual(listed["overlay_bytes"], len(image["overlay"]))
        self.assertNotIn("overlay", listed["views"])
        self.assertEqual(png_pixels(image["overlay"], colour=0), (4, 3, overlay.tobytes()))
        # The first view's file draws it in its colour; the view itself stays as it came.
        lined = colour.copy()
        lined[1, 2] = (9, 8, 7)
        self.assertEqual(png_pixels(image["png_saved"]), (4, 3, lined.tobytes()))
        self.assertEqual(png_pixels(image["png"]), (4, 3, colour.tobytes()))
        # Without a colour, or with nothing to draw, the first view's file is the view's.
        for colour_rgb, drawn in (((9, 8, 7), np.zeros((3, 4), np.uint8)), (None, overlay)):
            results.add(Output(pictures=[Picture("q", 1.0, "x", colour, 3, {}, overlay=drawn,
                                                 overlay_rgb=colour_rgb)]), 2.0)
            latest = results.image(results.latest_image())
            assert latest is not None
            self.assertIsNone(latest["png_saved"])
            self.assertIn("overlay_bytes", results.images()[0])
        results.add(Output(pictures=[self.picture("r", 2)]), 2.0)
        self.assertNotIn("overlay_bytes", results.images()[0])
        for overlay_given, colour_rgb, views in ((overlay[:2], None, {}), (overlay.astype(np.int16), None, {}),
                                                 (np.zeros((3, 4, 3), np.uint8), None, {}), (None, (1, 2), {}),
                                                 (None, (1, 2, 256), {}), (None, (True, 2, 3), {}),
                                                 (None, None, {"overlay": grey})):
            with self.subTest(colour=colour_rgb, views=list(views)), self.assertRaises(TypeError):
                results.add(Output(pictures=[Picture("s", 3.0, "x", colour, 3, {}, "colour", views, overlay_given,
                                                     colour_rgb)]), 3.0)
        with self.assertRaises(TypeError):
            results.add(Output(pictures=[Picture("t", 3.0, "x", colour, 3, {}, "overlay", {"ch1": grey})]), 3.0)

    def test_an_image_s_mesh(self) -> None:
        results = Results(images=2)
        colour = np.full((3, 4, 3), 200, np.uint8)
        latitude = np.array([[10.0, 10.5], [np.nan, 11.123456]])
        longitude = np.array([[179.5, -179.5], [np.nan, 20.0]])
        mesh = Mesh(np.array([0.0, 2.0]), np.array([0.0, 3.0]), latitude, longitude)
        results.add(Output(pictures=[Picture("p", 1.0, "x", colour, 3, mesh=mesh)]), 1.0)
        image = results.image(1)
        assert image is not None
        # Row after row, a point that shows no ground null.
        self.assertEqual(image["mesh"], {"rows": [0.0, 2.0], "columns": [0.0, 3.0],
                                         "latitude": [10.0, 10.5, None, 11.1235],
                                         "longitude": [179.5, -179.5, None, 20.0]})
        results.add(Output(pictures=[self.picture("q", 2)]), 2.0)
        latest = results.image(2)
        assert latest is not None
        self.assertIsNone(latest["mesh"])
        self.assertEqual([listed.get("mesh") for listed in results.images()], [None, True])
        two = np.zeros((2, 2))
        for bad in (Mesh(np.array([0.0, 1.0]), np.array([0.0, 3.0]), two, two),          # short of the last row
                    Mesh(np.array([0.0, 2.0]), np.array([3.0, 0.0]), two, two),          # not growing
                    Mesh(np.array([0.0, 2.0]), np.array([0.0, 3.0]), np.zeros((2, 3)), two),
                    Mesh(np.array([0.0, 2.0]), np.array([0.0, 3.0]), np.full((2, 2), 91.0), two),
                    Mesh(np.array([0.0, 2.0]), np.array([0.0, 3.0]), two, np.full((2, 2), np.inf)),
                    Mesh(np.array([0.0, 2.0]), np.array([0.0, 3.0]), np.array([[np.nan, 0], [0, 0]]), two),
                    {"rows": [0, 2]}):
            with self.subTest(mesh=bad), self.assertRaises(TypeError):
                results.add(Output(pictures=[Picture("s", 3.0, "x", colour, 3, mesh=bad)]), 3.0)
        many = np.linspace(0, 2, 65)
        with self.assertRaises(TypeError):        # beyond MESH_POINTS_MAX
            results.add(Output(pictures=[Picture("t", 3.0, "x", np.zeros((3, 64, 3), np.uint8), 3,
                                                 mesh=Mesh(many, np.linspace(0, 63, 64), np.zeros((65, 64)),
                                                           np.zeros((65, 64))))]), 3.0)

    def test_a_large_image_has_a_thumbnail(self) -> None:
        results = Results(images=3)
        # Left half dark, right half light, a bright band over its first quarter: 1000 x 400 pixels, 384 x 154 small.
        pixels = np.zeros((1000, 400, 3), np.uint8)
        pixels[:, 200:] = (200, 100, 50)
        pixels[:250] = 255
        results.add(Output(pictures=[Picture("p", 1.0, "x", pixels, 1000)]), 1.0)
        image = results.image(1)
        assert image is not None
        self.assertEqual(results.images()[0]["thumbnail_bytes"], len(image["thumbnail"]))
        width, height, data = png_pixels(image["thumbnail"])
        self.assertEqual((width, height), (154, core.THUMBNAIL_SIDE))
        small = np.frombuffer(data, np.uint8).reshape(height, width, 3)
        self.assertEqual((small[:95] == 255).all(), True)
        self.assertEqual(small[200, 10].tolist(), [0, 0, 0])
        self.assertEqual(small[200, 140].tolist(), [200, 100, 50])
        self.assertLess(np.abs(small.mean((0, 1)) - pixels.mean((0, 1))).max(), 1.0)     # its light kept
        # An image that a gallery shows as it is has none.
        side = core.THUMBNAIL_SIDE
        results.add(Output(pictures=[Picture("q", 1.0, "x", np.zeros((side, side, 3), np.uint8), side)]), 1.0)
        self.assertNotIn("thumbnail_bytes", results.images()[0])
        # Long and narrow: a pixel wide at least.
        results.add(Output(pictures=[Picture("r", 1.0, "x", np.full((4000, 2, 3), 9, np.uint8), 4000)]), 1.0)
        latest = results.image(3)
        assert latest is not None
        self.assertEqual(png_pixels(latest["thumbnail"]), (1, side, bytes([9]) * (3 * side)))

    def test_an_image_s_file_comes_in_parts(self) -> None:
        results = Results(images=2)
        colour = np.random.default_rng(1).integers(0, 256, (400, 40, 3), dtype=np.uint8)
        grey, overlay = colour[..., 0], np.zeros((400, 40), np.uint8)
        results.add(Output(pictures=[Picture("p", 7.5, "x", colour, 400, {}, "colour", {"ch1": grey}, overlay)]), 1.0)
        image = results.image(1)
        assert image is not None
        for view, png in (("image", image["png"]), ("colour", image["png"]), ("ch1", image["views"]["ch1"]),
                          ("overlay", image["overlay"]), ("thumbnail", image["thumbnail"])):
            with self.subTest(view=view):
                first = results.image_part(1, view, 0, 50)
                assert first is not None
                rest = results.image_part(1, view, 50, len(png))
                assert rest is not None
                self.assertEqual((first.size, first.started_s, first.data + rest.data), (len(png), 7.5, png))
                self.assertEqual(results.image_part(1, view, len(png), 50), (len(png), 7.5, b""))
        for number, view in ((2, "image"), (1, "ch2"), (1, "mesh"), (1, "")):
            with self.subTest(number=number, view=view):
                self.assertIsNone(results.image_part(number, view, 0, 50))

    def test_no_view_takes_a_name_of_the_core_s(self) -> None:
        colour, grey = np.full((3, 4, 3), 200, np.uint8), np.full((3, 4), 50, np.uint8)
        for name in ("overlay", "image", "thumbnail", "mesh"):
            for view, views in (("colour", {name: grey}), (name, {"ch1": grey})):
                with self.subTest(name=name, view=view), self.assertRaises(TypeError):
                    Results(images=1).add(Output(pictures=[Picture("p", 1.0, "x", colour, 3, {}, view, views)]), 1.0)

    def test_the_images_kept_weigh_a_bound_at_most(self) -> None:
        results = Results(images=10)
        noise = np.random.default_rng(3).integers(0, 256, (200, 300, 3), dtype=np.uint8)
        with mock.patch.object(core, "MAX_IMAGE_BYTES", 3 * len(pngfile.encode(noise)) + 10):
            for number in range(5):
                results.add(Output(pictures=[Picture(str(number), 1.0, "x", noise, 200)]), 1.0)
            self.assertEqual([image["number"] for image in results.images()], [5, 4, 3])
            # The newest stays, whatever its size.
            results.add(Output(pictures=[Picture("big", 1.0, "x", np.concatenate([noise] * 4), 800)]), 1.0)
            self.assertEqual([image["number"] for image in results.images()], [6])
        # Their thumbnails weigh too.
        results = Results(images=10)
        large = np.concatenate([noise] * 2)
        thumbnail = core._thumbnail(large)
        assert thumbnail is not None
        with mock.patch.object(core, "MAX_IMAGE_BYTES", 2 * len(pngfile.encode(large)) + len(pngfile.encode(thumbnail))):
            for number in range(2):
                results.add(Output(pictures=[Picture(str(number), 1.0, "x", large, 400)]), 1.0)
            self.assertEqual([image["number"] for image in results.images()], [2])

    def test_a_plugin_that_gives_images_shows_and_saves_them_by_a_box(self) -> None:
        make = probe_plugins.IMAGING.make
        for changes, refusal in (({"images": 1, "views": ("table",)}, "keeps 1 to 200 of them"),
                                 ({"images": 0, "views": ("images",), "save_images": None}, "keeps 1 to 200"),
                                 ({"images": 201}, "keeps 1 to 200"),
                                 ({"save_images": "nothing"}, "saved by a box"),
                                 ({"images": 0, "views": ("table",)}, "saved by a box")):
            fields = {"id": "x", "name": "X", "family": "open", "input": "receiver", "rates": (1e3, 1e8),
                      "make": make, "views": ("images",), "images": 3, "save_images": "save",
                      "settings": (Setting("save", "Save", "bool", False),), **changes}
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, refusal):
                Plugin(**fields)
        self.assertEqual(probe_plugins.IMAGING.describe()["images"], probe_plugins.IMAGES)

    def test_a_plugin_without_images_returns_none(self) -> None:
        run = PluginRun(probe_plugins.AUDIO, probe_plugins.AUDIO.defaults(), lambda: None)
        self.addCleanup(run.stop)
        with mock.patch.object(probe_plugins._AudioProbe, "process",
                               lambda self, block: Output(live=Live({"x": 1}))), \
                self.assertLogs("radiolack.plugins.core", "ERROR"):
            run.feed(np.zeros(800, np.float32), 8000.0, 145e6, time.time())
            deadline = time.monotonic() + 5
            while run.state != "stopped" and time.monotonic() < deadline:
                time.sleep(0.01)
        self.assertEqual(run.state, "stopped")


class ResultsTest(unittest.TestCase):
    def test_keeps_entities_by_key_with_their_latest_fields(self) -> None:
        results = Results(entity_s=60.0, messages=3)
        results.add(Output(entities={"a": {"x": 1, "y": 2}}), 100.0)
        results.add(Output(entities={"a": {"y": 3}, "b": {"x": 4}}), 101.0)
        entities, messages, latest = results.since(0)
        self.assertEqual(entities, [{"key": "a", "first_s": 100.0, "last_s": 101.0, "news": 2,
                                     "fields": {"x": 1, "y": 3}},
                                    {"key": "b", "first_s": 101.0, "last_s": 101.0, "news": 1, "fields": {"x": 4}}])
        self.assertEqual((messages, latest), ([], 0))
        version = results.version
        results.expire(160.0)       # "a" is 59 s old
        self.assertEqual(results.version, version)
        results.expire(161.0)
        self.assertEqual([entity["key"] for entity in results.since(0)[0]], [])
        self.assertGreater(results.version, version)

    def test_keeps_the_latest_messages(self) -> None:
        results = Results(entity_s=60.0, messages=3)
        for number in range(5):
            results.add(Output(messages=[{"n": number}]), 100.0 + number)
        _, messages, latest = results.since(0)
        self.assertEqual([message["fields"]["n"] for message in messages], [2, 3, 4])
        self.assertEqual([message["sequence"] for message in messages], [3, 4, 5])
        self.assertEqual(latest, 5)
        self.assertEqual([message["fields"]["n"] for message in results.since(4)[1]], [4])

    def test_withdraws_what_is_no_longer_shown(self) -> None:
        results = Results(entity_s=60.0, messages=3)
        results.add(Output(entities={"a": {"x": 1}, "b": {"x": 2}}, messages=[{"x": 1}, {"x": 2}]), 100.0)
        version = results.version
        results.withdraw(lambda fields: fields)
        self.assertEqual((results.version, results.withdrawn), (version, 0))       # nothing left: nothing to tell
        results.withdraw(lambda fields: fields if fields["x"] == 2 else None)
        entities, messages, latest = results.since(0)
        self.assertEqual([entity["key"] for entity in entities], ["b"])
        self.assertEqual([(each["sequence"], each["fields"]) for each in messages], [(2, {"x": 2})])
        self.assertEqual((latest, results.version, results.withdrawn), (2, version + 1, version + 1))
        # The messages go on after it, its bound of messages kept; fields changed are told too.
        results.add(Output(messages=[{"x": 2}] * 3), 101.0)
        self.assertEqual([each["sequence"] for each in results.since(0)[1]], [3, 4, 5])
        results.withdraw(lambda fields: {"x": 3})
        self.assertEqual([each["fields"] for each in results.since(0)[1]], [{"x": 3}] * 3)
        self.assertEqual(results.withdrawn, results.version)

    def test_an_entity_alone_withdrawn_leaves_the_messages_as_they_were_told(self) -> None:
        results = Results(entity_s=60.0, messages=3)
        results.add(Output(entities={"a": {"x": 1}}), 100.0)
        version = results.version
        results.withdraw(lambda fields: None)
        self.assertEqual((results.since(0)[0], results.version, results.withdrawn), ([], version + 1, 0))

    def test_keeps_its_bound_of_entities_those_without_news_the_longest_leaving(self) -> None:
        results = Results(entity_s=3600.0, entities=3, name="Probe")
        results.add(Output(entities={"a": {}, "b": {}, "c": {}}), 1.0)
        results.add(Output(entities={"a": {"x": 1}}), 2.0)      # "b" and "c" are without news the longest
        with self.assertLogs("radiolack.plugins.core", "WARNING") as logs:
            results.add(Output(entities={"d": {}, "e": {}}), 3.0)
        self.assertEqual(sorted(entity["key"] for entity in results.since(0)[0]), ["a", "d", "e"])
        self.assertEqual(logs.output, ["WARNING:radiolack.plugins.core:Probe keeps 3 entities at most: "
                                       "2 without news the longest left"])
        # At most once a minute: the next ones counted and logged once the minute passed.
        with self.assertNoLogs("radiolack.plugins.core", "WARNING"):
            results.add(Output(entities={"f": {}}), 30.0)
        with self.assertLogs("radiolack.plugins.core", "WARNING") as logs:
            results.add(Output(entities={"g": {}}), 63.0)
        self.assertIn(": 2 without news", logs.output[0])
        self.assertEqual(len(results.since(0)[0]), 3)

    def test_an_entity_leaves_at_once_when_gone(self) -> None:
        results = Results()
        results.add(Output(entities={"a": {"x": 1}, "b": {"x": 2}}), 1.0)
        version = results.version
        results.add(Output(gone=["a", "never"]), 2.0)
        self.assertEqual([entity["key"] for entity in results.since(0)[0]], ["b"])
        self.assertGreater(results.version, version)
        results.add(Output(entities={"a": {"x": 3}}, gone=["a"]), 3.0)     # the changes first, then gone
        self.assertEqual([entity["key"] for entity in results.since(0)[0]], ["b"])

    def test_an_entity_s_fields_cleared(self) -> None:
        results = Results(entity_s=60.0)
        results.add(Output(entities={"a": {"x": 1, "y": 2, "z": 3}}), 1.0)
        version = results.version
        # No news: its time and count stay, and a key unknown changes nothing.
        results.add(Output(cleared={"a": ["x", "never"], "b": ["x"]}), 30.0)
        [entity] = results.since(0)[0]
        self.assertEqual(entity["fields"], {"y": 2, "z": 3})
        self.assertEqual((entity["last_s"], entity["news"]), (1.0, 1))
        self.assertGreater(results.version, version)
        results.expire(61.0)
        self.assertEqual(results.since(0)[0], [])
        results.add(Output(entities={"a": {"x": 1, "y": 2}}, cleared={"a": ["y"]}), 70.0)    # the changes first
        self.assertEqual(results.since(0)[0][0]["fields"], {"x": 1})

    def test_an_empty_output_changes_nothing(self) -> None:
        results = Results()
        results.add(Output(), 1.0)
        self.assertEqual(results.version, 0)

    def test_returns_copies(self) -> None:
        results = Results()
        results.add(Output(entities={"a": {"x": 1}}), 1.0)
        results.since(0)[0][0]["fields"]["x"] = 2
        self.assertEqual(results.since(0)[0][0]["fields"], {"x": 1})


class DroppedTest(unittest.TestCase):
    def test_the_results_keep_the_messages_dropped_by_their_check(self) -> None:
        results = Results()
        results.add(Output(), 1.0)
        self.assertEqual((results.dropped, results.version), (None, 0))
        results.add(Output(dropped=(3, 44)), 2.0)
        self.assertEqual((results.dropped, results.version), ((3, 44), 1))
        results.add(Output(messages=[{"n": 1}]), 3.0)
        self.assertEqual((results.dropped, results.version), ((3, 44), 2))
        core._check_dropped((0, 0))
        for bad in (3, [3, 44], (3,), (5, 4), (-1, 4), (True, 4), (1.0, 4), ("1", 4)):
            with self.subTest(bad=bad), self.assertRaises(TypeError):
                core._check_dropped(bad)


class ChannelTest(unittest.TestCase):
    def test_waits_outside_the_span_or_below_its_rate(self) -> None:
        channel = ChannelInput(145_100_000.0, 10_000.0, 25_000.0)
        self.assertIsNone(channel_waits(channel, CENTRE_HZ, RATE_HZ))
        self.assertIn("outside the span", channel_waits(channel, CENTRE_HZ - 100_000.0, RATE_HZ))
        self.assertIn("needs 25 kHz", channel_waits(channel, 145_100_000.0, 20_000.0))

    def test_a_rate_that_a_plugin_does_not_take_says_what_to_change(self) -> None:
        one, several = (38_399.99, 38_400.01), (2.4e6, 3.2e6)
        self.assertIsNone(rate_waits(one, "vfo", 38_400.0, 2_345_678.0))
        self.assertIsNone(rate_waits(several, "receiver", 2.4e6, 2.4e6))
        for taken_input in ("channel", "channels", "vfo"):
            self.assertEqual(rate_waits(one, taken_input, 38_265.3, 2_345_678.0),
                             "its channel needs 38.4 kS/s: choose another sample rate than 2.34568 MS/s")
        self.assertEqual(rate_waits(several, "receiver", 1.024e6, 1.024e6),
                         "it takes 2.4 MS/s to 3.2 MS/s: choose another sample rate than 1.024 MS/s")
        self.assertEqual(rate_waits((8e3, 48e3), "audio", 4e3, 4e3),
                         "it takes 8 kS/s to 48 kS/s: its input comes at 4 kS/s")

    def test_needs_a_rate_above_its_width(self) -> None:
        with self.assertRaises(ValueError):
            ChannelInput(1e6, 25_000.0, 25_000.0)
        with self.assertRaisesRegex(ValueError, "short text"):
            ChannelInput(1e6, 10_000.0, 25_000.0, label="x" * 41)

    def test_a_channel_s_filter_takes_its_transition(self) -> None:
        # Half gain at the width's edge, nothing half the transition beyond it; the widest by default.
        for transition_hz, whole_hz, nothing_hz in ((None, 1_200.0, 8_800.0), (2_000.0, 3_900.0, 6_100.0)):
            taken = _Channel(ChannelInput(0.0, 10_000.0, 25_000.0, transition_hz=transition_hz), 0.0, RATE_HZ, 1.0)
            for frequency_hz, gain_db, within_db in ((whole_hz, 0.0, 0.1), (5_000.0, -6.0, 0.2)):
                with self.subTest(transition_hz=transition_hz, frequency_hz=frequency_hz):
                    self.assertAlmostEqual(gain(taken, frequency_hz), gain_db, delta=within_db)
            self.assertLess(gain(taken, nothing_hz), -65.0)
        for wrong_hz in (0.0, -1.0, 7_500.1, math.nan):
            with self.subTest(wrong_hz=wrong_hz), self.assertRaisesRegex(ValueError, "transition"):
                ChannelInput(1e6, 10_000.0, 25_000.0, transition_hz=wrong_hz)

    def test_a_plugin_s_several_channels_keep_its_bounds(self) -> None:
        plugin = probe_plugins.CHANNELS
        settings = plugin.defaults()
        self.assertEqual(plugin.own_channels, "channels")
        self.assertEqual(probe_plugins.TUNED.own_channels, "channel")
        self.assertIsNone(probe_plugins.PLUGIN.own_channels)
        self.assertEqual(plugin.channels_for(settings, [(14_074_000, "FT8"), (14_095_600, "WSPR")]),
                         (ChannelInput(14_074_000.0, 10_000.0, 25_000.0, "FT8"),
                          ChannelInput(14_095_600.0, 10_000.0, 25_000.0, "WSPR")))
        self.assertEqual(plugin.channels_for(settings, []), ())
        with self.assertRaisesRegex(ValueError, "each of its own"):
            plugin.channels_for(settings, [(14_074_000, "FT8")] * 2)
        with self.assertRaisesRegex(ValueError, f"{core.MAX_CHANNELS} at most"):
            plugin.channels_for(settings, [(14_000_000 + index, "X") for index in range(core.MAX_CHANNELS + 1)])
        mixed = dataclasses.replace(plugin, channels=lambda settings, planned: tuple(
            ChannelInput(1e6 * index, 1e4, rate) for index, rate in enumerate((2.5e4, 3e4), 1)))
        with self.assertRaisesRegex(ValueError, "at one rate, unless"):
            mixed.channels_for(settings, [])
        for wrong, error in (((ChannelInput(1e6, 1e4, 2.5e4), ChannelInput(2e6, 1e4, 3e4)), ValueError),
                             ((1e6,), TypeError)):
            mixed = dataclasses.replace(plugin, channels=lambda settings, planned, wrong=wrong: wrong)
            with self.subTest(wrong=wrong), self.assertRaises(error):
                mixed.channels_for(settings, [])
        self.assertEqual(core.channels_wait(plugin, (), RATE_HZ), "the band plan names none of its channels")
        self.assertEqual(core.channels_wait(dataclasses.replace(plugin, no_channels="none typed"), (), RATE_HZ),
                         "none typed")
        one = (ChannelInput(1e6, 1e4, 2.5e4),)
        self.assertEqual(core.channels_wait(plugin, one, 20_000.0),
                         "its channels need 25 kHz of samples: the receiver gives 20 kHz")
        self.assertEqual(core.channels_wait(plugin, one, RATE_HZ), "none of its channels lies within the span")
        # The narrowest channel is what a receiver may be too slow for, wherever the plugin puts it.
        two = (ChannelInput(1e6, 4e4, 1e5), *one)
        self.assertEqual(core.channels_wait(plugin, two, 50_000.0), "none of its channels lies within the span")
        self.assertIn("need 25 kHz", core.channels_wait(plugin, two, 20_000.0))

    def test_a_plugin_may_take_channels_of_several_rates(self) -> None:
        plugin = probe_plugins.RATES
        taken = plugin.channels_for({}, [(1_000_000, "narrow"), (2_000_000, "wide")])
        self.assertEqual([(channel.label, channel.rate_hz) for channel in taken], [("wide", 1e5), ("narrow", 2.5e4)])
        beyond = dataclasses.replace(plugin, channels=lambda settings, planned: (ChannelInput(1e6, 1e4, 2e5),))
        with self.assertRaisesRegex(ValueError, "20 kS/s to 120 kS/s"):
            beyond.channels_for({}, [])
        with self.assertRaisesRegex(ValueError, "alone takes several rates"):
            dataclasses.replace(probe_plugins.CHANNELS, several_rates=True)     # it may take the VFO's channel


class RunTest(unittest.TestCase):
    def setUp(self) -> None:
        self.runs: list[PluginRun] = []
        probe_plugins.RELEASE.clear()
        probe_plugins.MADE.clear()

    def tearDown(self) -> None:
        probe_plugins.RELEASE.set()
        for run in self.runs:
            run.stop()
            self.assertTrue(run.join(5.0))

    def start(self, plugin: Plugin, settings=None, **options) -> tuple[PluginRun, Changes]:
        changes = Changes()
        run = PluginRun(plugin, settings if settings is not None else plugin.defaults(), changes, **options)
        self.runs.append(run)
        return run, changes

    def entity(self, run: PluginRun, key: str) -> dict:
        eventually(lambda: any(entity["key"] == key for entity in run.results.since(0)[0]))
        return next(entity for entity in run.results.since(0)[0] if entity["key"] == key)

    def test_what_was_decoded_with_the_settings_before_leaves_with_the_others(self) -> None:
        # Held in its block by the test, its decoder returns what the settings given meanwhile no longer show.
        plugin = dataclasses.replace(probe_plugins.HELD, still_shown=lambda fields, settings: None)
        run, _ = self.start(plugin)
        run.feed(tone(8192, 1000.0), RATE_HZ, CENTRE_HZ, 1000.0)
        eventually(lambda: probe_plugins.MADE)
        run.configure({"changed": True})
        run.withdraw({"changed": True})
        probe_plugins.RELEASE.set()
        eventually(lambda: run.results.withdrawn)       # added, then withdrawn
        self.assertEqual(run.results.since(0)[1], [])

    def test_decodes_the_receiver_s_blocks(self) -> None:
        run, _ = self.start(probe_plugins.PLUGIN, {"every": 2, "label": "two", "fail": False})
        for _ in range(4):
            run.feed(tone(8192, 1000.0), RATE_HZ, CENTRE_HZ, 1000.0)
        eventually(lambda: run.results.since(0)[0] and run.results.since(0)[0][0]["fields"]["blocks"] == 4)
        fields = self.entity(run, "receiver")["fields"]
        self.assertEqual(fields["samples"], 4 * 8192)
        self.assertEqual((fields["rate_hz"], fields["frequency_hz"], fields["label"]), (RATE_HZ, CENTRE_HZ, "two"))
        self.assertAlmostEqual(fields["power"], 0.01, places=4)
        self.assertEqual([message["fields"] for message in run.results.since(0)[1]], [{"block": 2}, {"block": 4}])
        self.assertEqual(self.entity(run, "receiver")["last_s"], 1000.0)
        self.assertEqual((run.state, run.why, run.lost_s), ("running", None, 0.0))

    def test_hands_each_frame_to_its_journal_from_the_samples_time(self) -> None:
        run, _ = self.start(probe_plugins.PLUGIN)
        journal = Journal()
        run.feed(tone(8192, 1000.0), RATE_HZ, CENTRE_HZ, 1000.0)
        eventually(lambda: run.results.since(0)[1])
        run.save(journal)
        run.feed(tone(8192, 1000.0), RATE_HZ, CENTRE_HZ, 1001.0)
        run.feed(tone(8192, 1000.0), RATE_HZ, CENTRE_HZ, 1002.0)
        eventually(lambda: len(journal.lines) == 2)
        self.assertEqual(journal.batches, [[(1001.0, "block 2")], [(1002.0, "block 3")]])
        # Neither kept with the results nor among the messages.
        self.assertEqual([message["fields"] for message in run.results.since(0)[1]],
                         [{"block": 1}, {"block": 2}, {"block": 3}])
        run.save(None)
        run.feed(tone(8192, 1000.0), RATE_HZ, CENTRE_HZ, 1003.0)
        eventually(lambda: len(run.results.since(0)[1]) == 4)
        self.assertEqual(len(journal.lines), 2)

    def test_a_block_s_lines_go_in_one_batch_and_malformed_ones_stop_it(self) -> None:
        run, _ = self.start(probe_plugins.JOURNALING, {"lines": 300, "bad": False})
        journal = Journal()
        run.save(journal)
        run.feed(tone(8192, 1000.0), RATE_HZ, CENTRE_HZ, 1000.0)
        eventually(lambda: journal.batches)
        [batch] = journal.batches
        self.assertEqual((len(batch), batch[0], batch[-1]), (300, (1000.0, "line 0"), (1000.0 + 299e-3, "line 299")))
        # A busy sky's lines never reach the results: no version, nothing for the clients to send.
        self.assertEqual((run.results.since(0), run.results.version), (([], [], 0), 0))
        for bad in ([(1.0, 2)], [(float("nan"), "x")], [(True, "x")], [("1", "x")], [(1.0,)], ([1.0, "x"],)):
            with self.subTest(bad=bad):
                with self.assertRaises(TypeError):
                    core._check_journal(list(bad) if isinstance(bad, tuple) else bad)
        # A journal in parts names each line's part, one of its own.
        core._check_journal([(1.0, "x", "ft8"), (2.0, "y", "wspr")], ("ft8", "wspr"))
        for bad in ([(1.0, "x")], [(1.0, "x", "ft4")], [(1.0, "x", 3)]):
            with self.subTest(bad=bad), self.assertRaises(TypeError):
                core._check_journal(bad, ("ft8", "wspr"))
        with self.assertRaises(TypeError):
            core._check_journal([(1.0, "x", "ft8")])
        run.configure({"lines": 1, "bad": True})
        with self.assertLogs("radiolack", "ERROR"):
            run.feed(tone(8192, 1000.0), RATE_HZ, CENTRE_HZ, 1001.0)
            eventually(lambda: run.state == "stopped")
        self.assertIn("TypeError", run.why)

    def test_lets_go_a_journal_that_cannot_take_more(self) -> None:
        run, changes = self.start(probe_plugins.PLUGIN)
        journal = Journal(takes=1)
        run.save(journal)
        for time_s in (1000.0, 1001.0, 1002.0):
            run.feed(tone(8192, 1000.0), RATE_HZ, CENTRE_HZ, time_s)
        eventually(lambda: run.journal_behind)
        self.assertEqual(journal.lines, [(1000.0, "block 1")])
        self.assertGreater(changes.count, 0)
        eventually(lambda: len(run.results.since(0)[1]) == 3)
        self.assertEqual(len(journal.lines), 1)
        run.save(Journal())             # a new journal starts afresh
        self.assertFalse(run.journal_behind)

    def test_waits_for_a_rate_it_takes(self) -> None:
        run, changes = self.start(probe_plugins.AUDIO)
        run.feed(np.zeros(100, np.int16), 4_000.0, CENTRE_HZ, 1.0)
        eventually(lambda: run.state == "waiting")
        self.assertEqual(run.why, "it takes 8 kS/s to 48 kS/s: its input comes at 4 kS/s")
        run.feed(np.full(120, 16384, np.int16), 12_000.0, CENTRE_HZ, 2.0)
        eventually(lambda: run.state == "running")
        self.assertIsNone(run.why)
        self.assertEqual(changes.count, 2)
        fields = self.entity(run, "audio")["fields"]
        self.assertEqual(fields, {"rate_hz": 12_000.0, "dtype": "float32", "peak": 0.5})

    def test_takes_a_channel_of_the_span(self) -> None:
        run, _ = self.start(probe_plugins.CHANNEL, {"frequency_hz": 145_050_000.0, "width_hz": 10_000.0})
        # A tone 52 kHz above the centre: 2 kHz above the channel's frequency.
        for _ in range(12):
            run.feed(tone(8192, 52_000.0), RATE_HZ, CENTRE_HZ, 1.0)
        fields = self.entity(run, "channel")["fields"]
        self.assertAlmostEqual(fields["strongest_hz"], 145_052_000.0, delta=20.0)
        self.assertAlmostEqual(fields["rate_hz"], 25_000.0, delta=100.0)

    def test_a_channel_follows_the_correction_s_scale(self) -> None:
        run, _ = self.start(probe_plugins.CHANNEL, {"frequency_hz": 145_050_000.0, "width_hz": 10_000.0})
        # Samples 1.01 times faster than labelled show the channel nearer the centre.
        for _ in range(12):
            run.feed(tone(8192, 52_000.0 / 1.01), RATE_HZ, CENTRE_HZ, 1.0, rate_scale=1.01)
        fields = self.entity(run, "channel")["fields"]
        self.assertAlmostEqual(fields["strongest_hz"], 145_050_000.0 + 2_000.0 / 1.01, delta=20.0)

    def test_a_channel_outside_the_span_waits(self) -> None:
        run, _ = self.start(probe_plugins.CHANNEL, {"frequency_hz": 146_000_000.0, "width_hz": 10_000.0})
        run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: run.state == "waiting")
        self.assertEqual(run.why, "its channel, 146.000 MHz, lies outside the span")
        run.feed(tone(8192, 0.0), RATE_HZ, 146_000_000.0, 1.0)
        eventually(lambda: run.state == "running")

    def test_a_channel_that_the_receiver_s_rate_does_not_give_exactly_waits(self) -> None:
        run, _ = self.start(dataclasses.replace(probe_plugins.CHANNEL, rates=(25_000.0, 25_000.0)),
                            {"frequency_hz": 145_050_000.0, "width_hz": 10_000.0})
        run.feed(np.zeros(8192, np.complex64), 2_345_678.0, CENTRE_HZ, 1.0)
        eventually(lambda: run.state == "waiting")
        self.assertEqual(run.why, "its channel needs 25 kS/s: choose another sample rate than 2.34568 MS/s")
        run.feed(np.zeros(8192, np.complex64), 2_400_000.0, CENTRE_HZ, 2.0)
        eventually(lambda: run.state == "running")

    def test_takes_several_channels_of_the_span_from_the_band_plan(self) -> None:
        # FT8 and WSPR's input (plugins.md): a channel on each of the plan's frequencies within the span, each block
        # of each handed to one decoder, which tells them apart by the block's channel.
        planned = [(144_950_000, "B"), (145_050_000, "A"), (146_000_000, "C")]
        run, _ = self.start(probe_plugins.CHANNELS, plan=lambda: planned)
        both = tone(8192, 52_000.0) + tone(8192, -48_000.0)
        for _ in range(12):
            run.feed(both, RATE_HZ, CENTRE_HZ, 1.0)
        self.assertAlmostEqual(self.entity(run, "A")["fields"]["strongest_hz"], 145_052_000.0, delta=20.0)
        fields = self.entity(run, "B")["fields"]
        self.assertAlmostEqual(fields["strongest_hz"], 144_952_000.0, delta=20.0)
        self.assertAlmostEqual(fields["rate_hz"], 25_000.0, delta=100.0)
        self.assertEqual(run.state, "running")
        # C lies outside the span: never decoded. The plan, read at each block, may bring it.
        self.assertNotIn("C", [entity["key"] for entity in run.results.since(0)[0]])
        planned[2] = (145_000_000, "C")
        for _ in range(12):
            run.feed(tone(8192, 3_000.0), RATE_HZ, CENTRE_HZ, 2.0)
        self.assertAlmostEqual(self.entity(run, "C")["fields"]["strongest_hz"], 145_003_000.0, delta=20.0)
        # The VFO's channel instead, as Listen chooses.
        run.configure({"listen": "vfo", "centre_hz": 14_100_000.0})
        for _ in range(12):
            run.feed(tone(8192, 52_000.0), RATE_HZ, CENTRE_HZ, 3.0, vfo_hz=145_050_000.0)
        # The blocks queued before the change, as the VFO's, may come first.
        eventually(lambda: abs(self.entity(run, "vfo")["fields"]["strongest_hz"] - 145_052_000.0) < 20.0)

    def test_decodes_a_bounded_number_of_channels_at_once_the_lowest_first(self) -> None:
        planned = [(CENTRE_HZ + 15_000.0 * index - 60_000.0, f"C{index}") for index in range(core.MAX_DECODED + 2)]
        run, _ = self.start(probe_plugins.CHANNELS, plan=lambda: planned)
        for _ in range(12):
            run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: len(run.results.since(0)[0]) == core.MAX_DECODED)
        time.sleep(0.1)
        self.assertEqual(sorted(entity["key"] for entity in run.results.since(0)[0]),
                         [f"C{index}" for index in range(core.MAX_DECODED)])

    def test_a_channel_that_costs_more_counts_for_more(self) -> None:
        def decoded(*costs: float) -> list[int]:
            channels = [core.ChannelInput(1e6 * index, 10_000.0, 25_000.0, cost=cost) for index, cost in enumerate(costs)]
            return [round(each.frequency_hz / 1e6) for each in core.first_decoded(channels)]
        self.assertEqual(decoded(*[1] * 8), [0, 1, 2, 3, 4, 5])
        self.assertEqual(decoded(*[2] * 5), [0, 1, 2])
        self.assertEqual(decoded(1.5, 1.5, 1.5, 1.5, 1), [0, 1, 2, 3])
        # One that no longer fits is left out, those after it taken while they do.
        self.assertEqual(decoded(1, 2, 2, 2, 1, 1), [0, 1, 2, 4])
        self.assertEqual(decoded(), [])
        for cost in (0.5, 0, core.MAX_DECODED + 1, float("nan")):
            with self.subTest(cost=cost), self.assertRaises(ValueError):
                core.ChannelInput(1e6, 10_000.0, 25_000.0, cost=cost)

    def test_decodes_first_the_channels_that_the_plugin_names_first(self) -> None:
        planned = [(CENTRE_HZ + 15_000 * index - 75_000, f"C{index}") for index in range(core.MAX_DECODED + 2)]
        planned.append((CENTRE_HZ + 60_000, "wide"))
        run, _ = self.start(probe_plugins.RATES, plan=lambda: planned)
        for _ in range(12):
            run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: len(run.results.since(0)[0]) == core.MAX_DECODED)
        time.sleep(0.1)
        self.assertEqual(sorted(entity["key"] for entity in run.results.since(0)[0]),
                         [*(f"C{index}" for index in range(core.MAX_DECODED - 1)), "wide"])

    def test_decodes_first_the_channels_that_its_receiver_is_reserved_for(self) -> None:
        planned = [(CENTRE_HZ + 15_000 * index - 60_000, f"C{index}") for index in range(core.MAX_DECODED + 2)]
        run, _ = self.start(probe_plugins.CHANNELS, plan=lambda: planned, held=lambda: {planned[7][0], planned[6][0]})
        for _ in range(12):
            run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: len(run.results.since(0)[0]) == core.MAX_DECODED)
        time.sleep(0.1)
        self.assertEqual(sorted(entity["key"] for entity in run.results.since(0)[0]), ["C0", "C1", "C2", "C3", "C6", "C7"])

    def test_takes_channels_of_several_rates_at_once(self) -> None:
        # LoRa's input (plugins.md): each channel's blocks at its own rate, the decoder made for the receiver's.
        probe_plugins.RATES_MADE.clear()
        planned = [(144_950_000, "narrow"), (145_050_000, "wide")]
        run, _ = self.start(probe_plugins.RATES, plan=lambda: planned)
        both = tone(8192, 62_000.0) + tone(8192, -48_000.0)
        for _ in range(12):
            run.feed(both, RATE_HZ, CENTRE_HZ, 1.0)
        wide, narrow = (self.entity(run, key)["fields"] for key in ("wide", "narrow"))
        self.assertAlmostEqual(wide["strongest_hz"], 145_062_000.0, delta=60.0)
        self.assertAlmostEqual(wide["rate_hz"], 100_000.0, delta=100.0)
        self.assertAlmostEqual(narrow["strongest_hz"], 144_952_000.0, delta=20.0)
        self.assertAlmostEqual(narrow["rate_hz"], 25_000.0, delta=100.0)
        # One channel leaves: the decoder stays, what it holds of the other with it.
        planned.pop(0)
        run.feed(both, RATE_HZ, CENTRE_HZ, 2.0)
        eventually(lambda: self.entity(run, "wide")["fields"]["blocks"] > 12)
        self.assertEqual(probe_plugins.RATES_MADE, [RATE_HZ])
        # Another rate of the receiver: made again.
        run.feed(tone(8192, 0.0), 2 * RATE_HZ, CENTRE_HZ, 3.0)
        eventually(lambda: probe_plugins.RATES_MADE == [RATE_HZ, 2 * RATE_HZ])

    def test_channels_whose_rates_have_no_common_measure_filter_apart(self) -> None:
        channels = [ChannelInput(145_050_000.0, 10_000.0, 25_013.0), ChannelInput(144_950_000.0, 10_000.0, 24_917.0)]
        together = core._Channels(channels, CENTRE_HZ, RATE_HZ, 1.0)
        self.assertGreater(math.lcm(*(each.filter.down for each in together.channels)), core.MAX_SHARED_DOWN)
        samples = tone(65_536, 52_000.0) + tone(65_536, -48_000.0)
        for piece, channel in zip(together.process(samples), channels):
            alone = core._Channel(channel, CENTRE_HZ, RATE_HZ, 1.0)
            np.testing.assert_array_equal(piece, alone.filter.process(samples))

    def test_several_channels_wait_while_none_lies_within_the_span(self) -> None:
        planned: list[tuple[int, str]] = []
        run, _ = self.start(probe_plugins.CHANNELS, plan=lambda: planned)
        run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: run.state == "waiting")
        self.assertEqual(run.why, "the band plan names none of its channels")
        planned.append((146_000_000, "A"))
        run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 2.0)
        eventually(lambda: run.why == "none of its channels lies within the span")
        run.feed(tone(2048, 0.0), 20_000.0, 146_000_000.0, 3.0)
        eventually(lambda: run.why == "its channels need 25 kHz of samples: the receiver gives 20 kHz")
        run.feed(tone(8192, 0.0), RATE_HZ, 146_000_000.0, 4.0)
        eventually(lambda: run.state == "running")

    def test_several_channels_beyond_its_bounds_stop_it(self) -> None:
        run, _ = self.start(probe_plugins.CHANNELS, plan=lambda: [(145_050_000, "A")] * 2)
        with self.assertLogs("radiolack", "ERROR"):
            run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 1.0)
            eventually(lambda: run.state == "stopped")
        self.assertIn("each of its own", run.why)

    def test_the_vfo_s_channel_follows_the_vfo_whatever_its_mode(self) -> None:
        # The pagers' Listen's "The VFO" (plugins.md, Where Pagers stands, pull request 4): a tone 2 kHz above the
        # VFO, wherever it moves, the filter shifted rather than made again.
        run, _ = self.start(probe_plugins.TUNED)
        for _ in range(12):
            run.feed(tone(8192, 52_000.0), RATE_HZ, CENTRE_HZ, 1.0, vfo_hz=145_050_000.0)
        fields = self.entity(run, "channel")["fields"]
        self.assertAlmostEqual(fields["strongest_hz"], 145_052_000.0, delta=20.0)
        self.assertAlmostEqual(fields["rate_hz"], 25_000.0, delta=100.0)
        for _ in range(12):
            run.feed(tone(8192, -31_000.0), RATE_HZ, CENTRE_HZ, 2.0, vfo_hz=144_970_000.0)
        eventually(lambda: abs(self.entity(run, "channel")["fields"]["strongest_hz"] - 144_969_000.0) < 20.0)
        # Its channel instead, at its Frequency, whatever the VFO.
        run.configure({"listen": "channel", "frequency_hz": 145_050_000.0})
        for _ in range(12):
            run.feed(tone(8192, 52_000.0), RATE_HZ, CENTRE_HZ, 3.0, vfo_hz=144_970_000.0)
        eventually(lambda: abs(self.entity(run, "channel")["fields"]["strongest_hz"] - 145_052_000.0) < 20.0)

    def test_the_vfo_s_channel_at_the_span_s_edge_waits(self) -> None:
        run, _ = self.start(probe_plugins.TUNED)
        run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 1.0, vfo_hz=CENTRE_HZ + RATE_HZ / 2 - 1_000.0)
        eventually(lambda: run.state == "waiting")
        self.assertEqual(run.why, "the VFO's channel, 145.12188 MHz, lies outside the span")
        run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 2.0, vfo_hz=CENTRE_HZ)
        eventually(lambda: run.state == "running")

    def test_its_settings_choose_its_input(self) -> None:
        plugin = probe_plugins.LISTENING
        run, _ = self.start(plugin, {"listen": "channel", "frequency_hz": 145_050_000})
        run.feed(np.full(1200, 1000, np.int16), 12_000.0, CENTRE_HZ, 1.0, mode="NFM")     # not its input: left
        run.feed(tone(8192, 52_000.0), RATE_HZ, CENTRE_HZ, 1.0)
        fields = self.entity(run, "heard")["fields"]
        self.assertEqual((fields["complex"], fields["mode"], fields["frequency_hz"]), (True, None, 145_050_000.0))
        run.configure({"listen": "audio", "frequency_hz": 145_050_000})
        run.feed(tone(8192, 52_000.0), RATE_HZ, CENTRE_HZ, 2.0)      # no longer its input: left
        run.feed(np.full(1200, 1000, np.int16), 12_000.0, 145_500_000.0, 3.0, mode="NFM")
        eventually(lambda: self.entity(run, "heard")["fields"]["complex"] is False)
        fields = self.entity(run, "heard")["fields"]
        self.assertEqual((fields["rate_hz"], fields["mode"], fields["frequency_hz"]), (12_000.0, "NFM", 145_500_000.0))
        self.assertEqual(run.state, "running")

    def test_the_audio_waits_for_a_mode_it_decodes(self) -> None:
        run, _ = self.start(probe_plugins.LISTENING, {"listen": "audio", "frequency_hz": 0})
        run.feed(np.full(1200, 1000, np.int16), 12_000.0, CENTRE_HZ, 1.0, mode="USB")
        eventually(lambda: run.state == "waiting")
        self.assertEqual(run.why, "it decodes NFM: the VFO is in USB")
        run.feed(np.full(1200, 1000, np.int16), 12_000.0, CENTRE_HZ, 2.0, mode="NFM")
        eventually(lambda: run.state == "running")

    def test_a_channel_without_a_frequency_waits(self) -> None:
        run, _ = self.start(probe_plugins.LISTENING, {"listen": "channel", "frequency_hz": 0})
        run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: run.state == "waiting")
        self.assertEqual(run.why, "its channel's frequency is not set")

    def test_a_decoder_removes_an_entity(self) -> None:
        run, _ = self.start(probe_plugins.LISTENING, {"listen": "channel", "frequency_hz": 145_050_000})
        run.feed(tone(8192, 52_000.0), RATE_HZ, CENTRE_HZ, 1.0)
        self.entity(run, "heard")
        run.feed(tone(8192, 52_000.0), RATE_HZ, CENTRE_HZ, 0.0)
        eventually(lambda: not run.results.since(0)[0])
        self.assertEqual(run.results.since(0)[1][-1]["fields"], {"gone": True})

    def test_an_exception_stops_it_alone(self) -> None:
        run, changes = self.start(probe_plugins.PLUGIN, {"every": 1, "label": "one", "fail": True})
        with self.assertLogs("radiolack.plugins.core", "ERROR") as logged:
            run.feed(tone(1000, 0.0), RATE_HZ, CENTRE_HZ, 1.0)
            eventually(lambda: run.state == "stopped")
        self.assertEqual(run.why, "RuntimeError: the probe was asked to fail")
        self.assertFalse(run.active)
        self.assertIn("plugin probe stopped", logged.output[0])
        self.assertTrue(run.join(5.0))
        self.assertEqual(changes.count, 1)
        run.feed(tone(1000, 0.0), RATE_HZ, CENTRE_HZ, 1.0)      # ignored: nothing decodes it

    def test_a_private_plugin_s_exception_keeps_its_message_out_of_the_log_and_the_state(self) -> None:
        private = dataclasses.replace(probe_plugins.PLUGIN, family="private")
        run, _ = self.start(private, {"every": 1, "label": "one", "fail": True})
        with self.assertLogs("radiolack.plugins.core", "ERROR") as logged:
            run.feed(tone(1000, 0.0), RATE_HZ, CENTRE_HZ, 1.0)
            eventually(lambda: run.state == "stopped")
        self.assertEqual(run.why, "RuntimeError")
        [record] = logged.records
        self.assertIsNone(record.exc_info)
        self.assertRegex(record.getMessage(), r"^plugin probe stopped \(RuntimeError at core\.py:\d+ in _run, "
                                              r"probe_plugins\.py:\d+ in process\)$")
        self.assertNotIn("asked to fail", record.getMessage())

    def test_results_that_are_not_json_stop_it_alone(self) -> None:
        class NumPyNumber:
            def __init__(self, rate_hz, settings) -> None:
                pass

            def process(self, block):
                return Output(entities={"a": {"level": np.float32(0.5)}})

        class NotFinite(NumPyNumber):
            def process(self, block):
                return Output(messages=[{"level": float("nan")}])

        for decoder, why in ((NumPyNumber, "^TypeError: Object of type float32 is not JSON serializable$"),
                             (NotFinite, "^ValueError: Out of range float values are not JSON compliant")):
            with self.subTest(decoder=decoder.__name__):
                run, _ = self.start(Plugin(id="wrong", name="Wrong", family="open", input="receiver",
                                           rates=(1.0, 1e9), make=decoder))
                with self.assertLogs("radiolack.plugins.core", "ERROR"):
                    run.feed(np.zeros(10, np.complex64), RATE_HZ, CENTRE_HZ, 1.0)
                    eventually(lambda: run.state == "stopped")
                self.assertRegex(run.why, why)
                self.assertEqual(run.results.version, 0)

    def test_a_geometry_within_its_bounds_is_kept_and_one_beyond_stops_it(self) -> None:
        line = {"kind": "line", "points": [[10.0, -30.0], [10.5, -29.5]]}
        area = {"kind": "area", "points": [[10.0, -30.0], [10.5, -29.5], [10.0, -29.0]]}
        core.check_geometry([])
        core.check_geometry([line, area] * 5)
        core.check_geometry([{"kind": "area", "points": [[89.9, 179.9]] * core.GEOMETRY_POINTS_MAX}])
        bad = (
            None, {"kind": "line"}, [line] * 11, [{"kind": "circle", "points": line["points"]}],
            [{"kind": "line", "points": [[10.0, -30.0]]}], [{"kind": "area", "points": line["points"]}],
            [{"kind": "line", "points": [[0.0, 0.0]] * 65}], [{**line, "colour": "red"}],
            [{"kind": "line", "points": [[91.0, 0.0], [0.0, 0.0]]}],
            [{"kind": "line", "points": [[0.0, 180.5], [0, 0]]}],
            [{"kind": "line", "points": [[float("inf"), 0.0], [0.0, 0.0]]}],
            [{"kind": "line", "points": [[True, 0.0], [0.0, 0.0]]}], [{"kind": "line", "points": [[0.0], [0.0, 0.0]]}],
            [{"kind": "line", "points": [["1", 0.0], [0.0, 0.0]]}], [{"kind": "line", "points": [(0.0, 0.0), [0, 0]]}])
        for shapes in bad:
            with self.subTest(shapes=shapes):
                with self.assertRaises(TypeError):
                    core.check_geometry(shapes)

        class Drawn:
            def __init__(self, rate_hz, settings) -> None:
                self.shapes = [line]

            def process(self, block):
                output = Output(entities={"a": {"latitude": 10.0, "longitude": -30.0, "geometry": self.shapes}})
                self.shapes = [line] * 11
                return output

        run, _ = self.start(Plugin(id="drawn", name="Drawn", family="open", input="receiver", rates=(1.0, 1e9),
                                   make=Drawn))
        run.feed(np.zeros(10, np.complex64), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: run.results.version == 1)
        self.assertEqual(run.results.since(0)[0][0]["fields"]["geometry"], [line])
        # A plugin that gives a geometry beyond the bounds stops, the results kept as they were.
        with self.assertLogs("radiolack.plugins.core", "ERROR"):
            run.feed(np.zeros(10, np.complex64), RATE_HZ, CENTRE_HZ, 2.0)
            eventually(lambda: run.state == "stopped")
        self.assertRegex(run.why, "^TypeError: an entity's geometry is a list of 10 shapes at most$")
        self.assertEqual(run.results.version, 1)

    def test_drops_the_oldest_beyond_a_second(self) -> None:
        clock = [0.0]
        run, _ = self.start(probe_plugins.HELD, clock=lambda: clock[0])
        block = np.zeros(int(RATE_HZ / 10), np.complex64)       # 0.1 s
        run.feed(block, RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: len(probe_plugins.MADE) == 1)        # the first block is taken, and held
        with self.assertLogs("radiolack.plugins.core", "WARNING") as logged:
            for _ in range(15):     # 1.5 s wait: 0.5 s of them go
                run.feed(block, RATE_HZ, CENTRE_HZ, 1.0)
        self.assertAlmostEqual(run.lost_s, 0.5, places=6)
        # The first loss at once, the others within the minute that follows.
        self.assertEqual(len(logged.output), 1)
        self.assertIn("plugin probe_held: 24576 samples dropped (0.1 s), the plugin behind", logged.output[0])
        probe_plugins.RELEASE.set()
        eventually(lambda: len(run.results.since(0)[1]) == 11)     # the one held, then the second that waited

    def test_what_is_logged_of_a_plugin_at_the_satellites_passes_stays_out_of_the_problem_reports(self) -> None:
        self.assertEqual({plugin.id for plugin in load_plugins(PLUGINS).values() if plugin.unreported},
                         {"meteor", "satellites"})
        block = np.zeros(int(RATE_HZ / 10), np.complex64)       # 0.1 s
        for unreported in (False, True):
            with self.subTest(unreported=unreported), captured_log() as log:
                failing = dataclasses.replace(probe_plugins.PLUGIN, unreported=unreported)
                run, _ = self.start(failing, {"every": 1, "label": "one", "fail": True})
                run.feed(block, RATE_HZ, CENTRE_HZ, 1.0)
                eventually(lambda: run.state == "stopped")
                self.assertTrue(run.join(5.0))
                # Its losses too, logged by the radio that feeds it, then by its thread as it stops.
                probe_plugins.RELEASE.clear()
                run, _ = self.start(dataclasses.replace(probe_plugins.HELD, unreported=unreported), clock=lambda: 0.0)
                for _ in range(16):     # 1.6 s, more than its queue holds whatever it took
                    run.feed(block, RATE_HZ, CENTRE_HZ, 1.0)
                probe_plugins.RELEASE.set()
                run.stop()
                self.assertTrue(run.join(5.0))
                self.assertEqual(log.output[0], "plugin probe stopped")
                self.assertGreater(len(log.output), 1)
                self.assertTrue(all("the plugin behind" in line for line in log.output[1:]), log.output)
                self.assertEqual(log.left_out, log.output if unreported else [])

    def test_takes_new_settings_with_a_new_decoder(self) -> None:
        probe_plugins.RELEASE.set()
        run, _ = self.start(probe_plugins.HELD)
        run.feed(np.zeros(100, np.complex64), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: len(run.results.since(0)[1]) == 1)
        run.configure({"label": "two"})
        run.feed(np.zeros(100, np.complex64), RATE_HZ, CENTRE_HZ, 1.0)
        run.feed(np.zeros(100, np.complex64), 2 * RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: len(run.results.since(0)[1]) == 3)
        self.assertEqual(probe_plugins.MADE, [(RATE_HZ, {"label": "one"}), (RATE_HZ, {"label": "two"}),
                                              (2 * RATE_HZ, {"label": "two"})])

    def test_a_decoder_dropped_while_it_runs_finishes_what_it_holds(self) -> None:
        made: list[dict] = []

        class Finishing:
            """Shows a row of an image at each block; its finish ends it."""

            def __init__(self, rate_hz: float, settings) -> None:
                made.append(dict(settings))
                self.rows = 0

            def process(self, block) -> Output:
                self.rows += 1
                return Output(live=Live({"seen": self.rows},
                                        Picture("one", 1.0, "Probe", np.zeros((self.rows, 2, 3), np.uint8), 4)))

            def finish(self) -> Output:
                return Output(pictures=[Picture("one", 1.0, "Probe", np.zeros((self.rows, 2, 3), np.uint8), 4)],
                              messages=[{"says": f"cut short at {self.rows} rows"}])

        plugin = Plugin(id="probe_finishing", name="Finishing probe", family="open", input="audio",
                        rates=(1e3, 1e5), make=Finishing, modes=("USB",), views=("images",), images=4,
                        save_images="save", settings=(Setting("save", "Save every image", "bool", False),
                                                      Setting("label", "Label", "choice", "one",
                                                              options=(("one", "One"), ("two", "Two")))))
        run, _ = self.start(plugin)
        audio = np.zeros(100, np.int16)
        says = lambda: [message["fields"]["says"] for message in run.results.since(0)[1]]  # noqa: E731
        run.feed(audio, 12e3, CENTRE_HZ, 1.0, mode="USB")
        eventually(lambda: run.results.live(None, 0)[1] is not None)
        # The setting that the host alone reads keeps the decoder and its image.
        run.configure({"save": True, "label": "one"})
        run.feed(audio, 12e3, CENTRE_HZ, 1.0, mode="USB")
        eventually(lambda: run.results.live(None, 0)[0] == {"seen": 2})
        self.assertEqual((len(made), says()), (1, []))
        # Another finishes it: its image kept, nothing shown being received.
        run.configure({"save": True, "label": "two"})
        run.feed(audio, 12e3, CENTRE_HZ, 1.0, mode="USB")
        eventually(lambda: says() == ["cut short at 2 rows"])
        eventually(lambda: run.results.live(None, 0)[0] == {"seen": 1})
        self.assertEqual([image["height"] for image in run.results.images()], [2])
        # The VFO out of its modes likewise, the image being received cleared while it waits.
        run.feed(audio, 12e3, CENTRE_HZ, 1.0, mode="WFM")
        eventually(lambda: says() == ["cut short at 2 rows", "cut short at 1 rows"])
        self.assertEqual(run.results.live(None, 0)[:2], ({}, None))
        self.assertEqual(run.state, "waiting")
        self.assertEqual(len(made), 2)

    def test_a_decoder_made_again_carries_from_the_one_dropped_until_the_plugin_stops(self) -> None:
        events: list[str] = []

        class Counting:
            """Counts its blocks."""

            def __init__(self, rate_hz: float, settings) -> None:
                self.blocks = 0

            def process(self, block) -> Output:
                self.blocks += 1
                return Output(entities={"count": {"blocks": self.blocks}})

            def finish(self) -> None:
                events.append(f"finish at {self.blocks}")

        class Carrying(Counting):
            def carry(self, previous: Carrying) -> None:
                events.append(f"carry from {previous.blocks}")
                self.blocks = previous.blocks

        settings = (Setting("label", "Label", "choice", "one", options=(("one", "One"), ("two", "Two"))),)
        for decoder, counts in ((Carrying, [1, 2, 3, 4]), (Counting, [1, 1, 1, 2])):
            with self.subTest(decoder=decoder.__name__):
                events.clear()
                plugin = Plugin(id="probe_counting", name="Counting probe", family="open", input="receiver",
                                rates=(1.0, 1e9), make=decoder, settings=settings)
                run, _ = self.start(plugin)
                blocks = lambda: self.entity(run, "count")["fields"]["blocks"]  # noqa: E731
                feed = lambda rate_hz: run.feed(np.zeros(100, np.complex64), rate_hz, CENTRE_HZ, 1.0)  # noqa: E731
                feed(RATE_HZ)
                eventually(lambda: blocks() == counts[0])
                # New settings, then a new rate: each a new decoder, which counts on when it carries.
                run.configure({"label": "two"})
                feed(RATE_HZ)
                eventually(lambda: run.results.version == 2)
                self.assertEqual(blocks(), counts[1])
                feed(2 * RATE_HZ)
                eventually(lambda: run.results.version == 3)
                self.assertEqual(blocks(), counts[2])
                feed(2 * RATE_HZ)       # the same decoder
                eventually(lambda: run.results.version == 4)
                self.assertEqual(blocks(), counts[3])
                # Carried once finished, from the decoder dropped; never without a carry of its own.
                self.assertEqual(events, ["finish at 1", "carry from 1", "finish at 2", "carry from 2"]
                                 if decoder is Carrying else ["finish at 1", "finish at 1"])
                self.assertIsNone(run._dropped)
                # A start begins without: another run counts from its first block.
                run.stop()
                self.assertTrue(run.join(5.0))
                again, _ = self.start(plugin)
                again.feed(np.zeros(100, np.complex64), RATE_HZ, CENTRE_HZ, 1.0)
                eventually(lambda: self.entity(again, "count")["fields"]["blocks"] == 1)

    def test_a_decoder_asks_to_record_and_its_threads_end_with_the_plugin(self) -> None:
        cancelled: list[str] = []

        class Recording:
            def __init__(self, rate_hz: float, settings) -> None:
                self.label = str(settings["label"])
                self.blocks = 0

            def process(self, block) -> Output:
                self.blocks += 1
                return Output(record=self.blocks == 1)

            def cancel(self) -> None:
                cancelled.append(self.label)

            def carry(self, previous) -> None:
                pass

        settings = (Setting("label", "Label", "choice", "one", options=(("one", "One"), ("two", "Two"))),)
        plugin = Plugin(id="probe_recording", name="Recording probe", family="open", input="receiver",
                        rates=(1.0, 1e9), make=Recording, settings=settings)
        run, changes = self.start(plugin)
        run.feed(np.zeros(100, np.complex64), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: list(run.record_asked) == [True])
        seen = changes.count
        # A stop before the host takes the start: both kept, in order.
        run.feed(np.zeros(100, np.complex64), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: list(run.record_asked) == [True, False])
        self.assertGreater(changes.count, seen)
        # Made again for new settings: both the one held and the one dropped are cancelled at the stop.
        run.record_asked.clear()        # taken by the host
        run.configure({"label": "two"})
        run.feed(np.zeros(100, np.complex64), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: list(run.record_asked) == [True])        # the new decoder's first block
        run.stop()
        self.assertTrue(run.join(5.0))
        self.assertIn("two", cancelled)
        bad = Plugin(id="probe_recording", name="Recording probe", family="open", input="receiver",
                     rates=(1.0, 1e9), make=lambda rate_hz, settings: type("Bad", (), {
                         "process": lambda self, block: Output(record="yes")})())
        run, _ = self.start(bad)
        run.feed(np.zeros(100, np.complex64), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: run.state == "stopped")
        self.assertEqual(run.why, "TypeError: an output's record is true, false or None")

    def idling(self, **changes) -> tuple[Plugin, list[tuple[float, object]]]:
        """A channel plugin whose decoder says each block it takes, and each
        of its idle calls, listed with what they were given."""
        calls: list[tuple[float, object]] = []

        class Idling:
            def __init__(self, rate_hz: float, settings) -> None:
                self.label = str(settings["label"])

            def process(self, block) -> Output:
                return Output(messages=[{"says": f"{self.label} block"}])

            def idle(self, time_s: float, context) -> Output | None:
                calls.append((time_s, context))
                return Output(messages=[{"says": f"{self.label} idle"}]) if len(calls) % 2 else None

            def carry(self, previous) -> None:
                pass

        settings = (Setting("label", "Label", "choice", "one", options=(("one", "One"), ("two", "Two"))),)
        return Plugin(**{"id": "probe_idling", "name": "Idling probe", "family": "open", "input": "channel",
                         "rates": (1e3, 1e6), "make": Idling, "settings": settings,
                         "channel": lambda settings: ChannelInput(145_050_000.0, 10_000.0, 25_000.0), **changes}), calls

    def says(self, run: PluginRun) -> list[str]:
        return [message["fields"]["says"] for message in run.results.since(0)[1]]

    def test_a_decoder_idles_once_a_second_at_most_while_its_channel_is_away(self) -> None:
        plugin, calls = self.idling()
        clock = [0.0]
        run, _ = self.start(plugin, clock=lambda: clock[0], context=lambda: "the sky")
        away = "its channel, 145.050 MHz, lies outside the span"
        slow = "its channel needs 25 kHz of samples: the receiver gives 20 kHz"

        def fed(at_s: float, rate_hz: float, centre_hz: float, why: str | None) -> None:
            clock[0] = at_s
            blocks = self.says(run).count("one block") + (why is None)
            run.feed(np.zeros(8192, np.complex64), rate_hz, centre_hz, 1000.0 + at_s)
            eventually(lambda: run.why == why and self.says(run).count("one block") == blocks)

        fed(0.0, RATE_HZ, 146_000_000.0, away)      # no decoder yet: nothing to call
        fed(5.0, RATE_HZ, CENTRE_HZ, None)
        # Its channel leaves, whatever the reason: called a second after its latest block, then every second.
        fed(5.9, RATE_HZ, 146_000_000.0, away)
        fed(5.95, 20_000.0, 145_050_000.0, slow)
        self.assertEqual(calls, [])
        fed(6.0, RATE_HZ, 146_000_000.0, away)
        self.assertEqual(calls, [(1006.0, "the sky")])
        fed(6.9, 20_000.0, 145_050_000.0, slow)
        fed(6.95, RATE_HZ, 146_000_000.0, away)
        self.assertEqual(len(calls), 1)
        fed(7.0, 20_000.0, 145_050_000.0, slow)
        self.assertEqual(len(calls), 2)
        # What it gives is kept, at the time of the block left out, the plugin waiting on.
        self.assertEqual(self.says(run), ["one block", "one idle"])
        self.assertEqual(run.results.since(0)[1][-1]["time_s"], 1006.0)
        self.assertEqual(run.state, "waiting")
        # Its channel back, its blocks reach it: no longer called.
        fed(7.5, RATE_HZ, CENTRE_HZ, None)
        for at_s in (8.4, 9.3, 10.2):
            fed(at_s, RATE_HZ, CENTRE_HZ, None)
        self.assertEqual(len(calls), 2)

    def test_a_decoder_idles_while_its_receiver_gives_nothing(self) -> None:
        self.enterContext(mock.patch.object(core, "IDLE_EVERY_S", 0.02))
        plugin, calls = self.idling()
        run, _ = self.start(plugin, wall=lambda: 1234.5)
        run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: len(calls) >= 3)
        self.assertEqual({time_s for time_s, _ in calls}, {1234.5})
        self.assertEqual(run.state, "running")
        # New settings meanwhile wait for the next block, as ever, which a new decoder takes.
        run.configure({"label": "two"})
        seen = len(calls)
        eventually(lambda: len(calls) >= seen + 3)
        self.assertNotIn("two idle", self.says(run))
        run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 2.0)
        eventually(lambda: "two block" in self.says(run))
        run.stop()
        self.assertTrue(run.join(5.0))      # its wait ends with it

    def test_the_decoder_dropped_for_the_next_one_idles_until_it_is_made(self) -> None:
        self.enterContext(mock.patch.object(core, "IDLE_EVERY_S", 0.02))
        plugin, calls = self.idling(input="receiver", channel=None)
        run, _ = self.start(plugin)
        run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 1.0)
        run.feed(np.zeros(100, np.complex64), 8e6, CENTRE_HZ, 2.0)      # a rate that it does not take
        eventually(lambda: run.state == "waiting")
        self.assertIsNotNone(run._dropped)
        seen = len(calls)
        eventually(lambda: len(calls) >= seen + 3)

    def test_an_exception_while_it_idles_stops_it_alone(self) -> None:
        self.enterContext(mock.patch.object(core, "IDLE_EVERY_S", 0.02))

        class Failing:
            def process(self, block) -> None:
                return None

            def idle(self, time_s: float, context) -> None:
                raise RuntimeError("nothing to do")

        plugin, _ = self.idling(make=lambda rate_hz, settings: Failing())
        run, _ = self.start(plugin)
        with self.assertLogs("radiolack.plugins.core", "ERROR"):
            run.feed(tone(8192, 0.0), RATE_HZ, CENTRE_HZ, 1.0)
            eventually(lambda: run.state == "stopped")
        self.assertEqual(run.why, "RuntimeError: nothing to do")

    def test_stops_with_blocks_waiting(self) -> None:
        run, _ = self.start(probe_plugins.HELD)
        for _ in range(3):
            run.feed(np.zeros(100, np.complex64), RATE_HZ, CENTRE_HZ, 1.0)
        eventually(lambda: len(probe_plugins.MADE) == 1)
        run.stop()
        probe_plugins.RELEASE.set()
        self.assertTrue(run.join(5.0))
        self.assertEqual(len(run.results.since(0)[1]), 1)       # the block it held, not those that waited
        self.assertEqual(run.state, "running")      # stopped by the radio: the radio forgets it


if __name__ == "__main__":
    unittest.main()
