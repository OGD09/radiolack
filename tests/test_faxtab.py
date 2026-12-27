"""Checks of what the weather fax's tab says and does beyond SSTV's
(faxtab.js), a typed module, without a browser: Node.js runs a script that
imports it from the interface's folder and prints what it gives, as JSON;
a chart corrected by hand against the engine's own correction, and its
constants against the plugin's. Skipped where Node.js is not installed;
GitHub's runners and the type check's job have it."""

import json
import shutil
import subprocess
import unittest

import numpy as np

from radiolack.plugins import fax, faxplugin
from radiolack.plugins.core import SLANT_MAX_PPM
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

# A chart small enough to write out, each pixel its own number.
CHART = np.arange(12 * 40, dtype=np.uint32).reshape(12, 40)
# Shifts and slants, in ppm of a line: none, each alone, both, half pixels, and beyond a line.
HANDS = [(0, 0.0), (7, 0.0), (-20, 0.0), (0, 30_000.0), (0, -12_500.0), (5, 12_500.0), (-3, 37_500.0),
         (20, -100_000.0), (-20, 100_000.0)]

SCRIPT = """
const t = await import(process.argv[1]);
const chart = Uint32Array.from({ length: 12 * 40 }, (_, at) => at);
const live = (fields) => ({ frequency_hz: 7880000, dial_hz: 7878100, station: 'Port Alder', signal: true,
  stage: 'waiting', ...fields });
const NOON = Date.UTC(2026, 11, 27, 12, 0, 5) / 1000;
const FIELDS = { speed: 120, index: 576, lines: 743, seconds: 372, framed: true, frequency_hz: 7880000,
  station: 'Port Alder', tuning_hz: 12.4, lost_s: 0 };
const received = (fields = {}) => ({ kind: 'live', image: { key: 'a', startedS: NOON, label: 'Port Alder', width: 1810,
  height: 1024, rows: 743, fields: { ...FIELDS, ...fields } } });
const ended = (fields = {}) => ({ kind: 'chosen', image: { number: 1, key: 'a', startedS: NOON, label: 'Port Alder',
  width: 1810, height: 922, bytes: 1, saved: false, fields: { ...FIELDS, complete: true, ...fields } } });
const said = (parts) => parts.map(({ text, warn }) => (warn ? `! ${text}` : text));
const ENTRY = { id: 'fax', settings: [{ key: 'station', options: OPTIONS }] };
console.log(JSON.stringify({
  id: t.FAX_ID, station: t.STATION_KEY, centre: t.CENTRE_HZ, near: t.NEAR_HZ, span: t.FAX_SPAN,
  marks: t.FAX_MARKS.map(({ hz }) => hz),
  corrected: HANDS.map(([shift, slantPpm]) => Array.from(t.corrected(chart, 40, { shift, slantPpm }))),
  lines: [t.stationLine(live({})), t.stationLine(live({ signal: false, station: undefined, frequency_hz: 13882500,
      dial_hz: 13880600 })), t.stationLine(live({ stage: 'phasing' })), t.stationLine(live({ stage: 'tone' })),
    t.stationLine({})],
  adjustment: [{}, { shift: 12, slant_ppm: -3.5 }, { shift: 'x', slant_ppm: null }].map(t.adjustmentOf),
  across: [0, 267, -400].map((value) => t.slantAcross(t.slantFor(value, 1810, 922), 1810, 922)),
  noLine: t.slantFor(20, 1810, 0), steepest: [t.slantFor(400, 1810, 1), t.slantFor(-400, 1810, 1)],
  scaled: t.scaled({ shift: 400, slantPpm: 100 }, { width: 1810, height: 1000 }, { width: 181, height: 100 }),
  info: [t.chartInfo({ kind: 'none' }, null), t.chartInfo(received(), null),
    t.chartInfo(received({ framed: false, tuning_hz: 0.2, lost_s: 1.25 }), null), t.chartInfo(ended(), null),
    t.chartInfo(ended({ complete: false, framed: false }), null),
    t.chartInfo(ended({ complete: false, framed: false, shift: 3 }), 'the disk is full'),
    t.chartInfo(ended({ complete: false }), null)].map(said),
  groups: t.stationGroups(OPTIONS).map(({ station, options }) => [station, options.length]),
  nearest: [7880000, 7878100, 7876200, 7882900, 7875000, 7884000].map((vfo) => t.stationNear(ENTRY, vfo)),
  noList: t.stationNear({ id: 'fax', settings: [] }, 7880000),
}));
"""


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class FaxTabTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.options = next(setting["options"] for setting in faxplugin.PLUGIN.describe()["settings"]
                           if setting["key"] == faxplugin.STATION.key)
        script = SCRIPT.replace("OPTIONS", json.dumps(cls.options)).replace("HANDS", json.dumps(HANDS))
        done = subprocess.run([NODE, "--input-type=module", "-e", script, (WEB_DIR / "faxtab.js").as_uri()],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.out = json.loads(done.stdout)

    def test_the_constants_are_the_plugin_s(self):
        self.assertEqual((self.out["id"], self.out["station"], self.out["centre"]),
                         (faxplugin.PLUGIN.id, faxplugin.STATION.key, faxplugin.CENTRE_HZ))
        self.assertEqual(self.out["marks"], [faxplugin.CENTRE_HZ - fax.DEVIATION_HZ,
                                             faxplugin.CENTRE_HZ + fax.DEVIATION_HZ])
        self.assertEqual(self.out["span"], [1000, 2800])

    def test_a_chart_is_drawn_corrected_as_the_engine_saves_it(self):
        for (shift, slant), drawn in zip(HANDS, self.out["corrected"], strict=True):
            with self.subTest(shift=shift, slant_ppm=slant):
                self.assertEqual(drawn, fax.corrected(CHART, shift, slant).reshape(-1).tolist())

    def test_the_line_under_the_head_says_the_station_and_whether_it_is_heard(self):
        self.assertEqual([line and line["text"] for line in self.out["lines"]], [
            "Port Alder, 7880 kHz (USB dial 7878.1) \u00b7 station heard",
            "13882.5 kHz (USB dial 13880.6) \u00b7 nothing heard",
            "Port Alder, 7880 kHz (USB dial 7878.1) \u00b7 a chart starts",
            "Port Alder, 7880 kHz (USB dial 7878.1) \u00b7 a chart starts", None])

    def test_a_correction_is_read_from_the_fields_and_straighten_s_value_back_from_it(self):
        self.assertEqual(self.out["adjustment"], [{"shift": 0, "slantPpm": 0}, {"shift": 12, "slantPpm": -3.5},
                                                  {"shift": 0, "slantPpm": 0}])
        self.assertEqual(self.out["across"], [0, 267, -400])
        self.assertEqual(self.out["noLine"], 0)
        self.assertEqual(self.out["steepest"], [-SLANT_MAX_PPM, SLANT_MAX_PPM])
        self.assertEqual(self.out["scaled"], {"shift": 40, "slantPpm": 1000})

    def test_the_info_line(self):
        sent, when = "120 lines a minute, index 576", ["7880 kHz", "922 lines", "12:00 UTC"]
        self.assertEqual(self.out["info"], [
            ["Waiting for a chart"],
            ["Receiving", "line 743, 6 min 12 s", sent, "tuning +12 Hz, corrected"],
            ["Receiving", "line 743, 6 min 12 s", sent, "! joined late: Adjust frames it",
             "! 1.3 s of signal lost"],
            ["Port Alder", sent, *when],
            ["Port Alder", sent, *when, "! incomplete, joined late: Adjust frames it"],
            ["Port Alder", sent, *when, "! incomplete, joined late", "adjusted", "! Not saved: the disk is full"],
            ["Port Alder", sent, *when, "! incomplete"]])

    def test_the_stations_group_their_frequencies(self):
        groups = self.out["groups"]
        self.assertEqual(sum(count for _, count in groups), len(self.options))
        self.assertEqual(len([station for station, _ in groups if station]),
                         len({each.name for each in faxplugin.stations()}))
        self.assertEqual(groups[0], [None, 1])      # no station chosen

    def test_the_station_near_the_vfo_on_its_middle_or_its_dial(self):
        near = {"frequencyHz": 7_880_000,
                "settings": {"listen": "channel", "station": "hamburg:7880000", "other_hz": 0}}
        self.assertEqual(self.out["nearest"], [near, near, near, near, None, None])
        self.assertIsNone(self.out["noList"])
        settings = {setting.key: setting for setting in faxplugin.PLUGIN.settings}
        for key, value in near["settings"].items():
            self.assertEqual(settings[key].checked(value), value)


if __name__ == "__main__":
    unittest.main()
