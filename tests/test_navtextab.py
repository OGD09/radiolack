"""Checks of what NAVTEX's tab says beyond the other plugins' (navtextab.js),
a typed module, without a browser: Node.js runs a script that imports it from
the interface's folder and prints what it gives, as JSON; its constants
against the engine's. Skipped where Node.js is not installed; GitHub's
runners and the type check's job have it."""

import json
import shutil
import subprocess
import unittest

from radiolack.plugins import navtex, navtexplugin
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

SCRIPT = """
const t = await import(process.argv[1]);
const channel = (frequencyHz) => ({ label: 'NAVTEX', frequencyHz, widthHz: 600, rateHz: 12000, cost: 1 });
const THREE = [channel(518000), channel(490000), channel(4209500)];   // the settings' order
const HELD = { centreHz: 612000, rateHz: 1024000 };
const state = (fields) => ({ id: 'navtex', state: 'running', recording: null, channels: THREE, ...fields });
const NOW = Date.UTC(2026, 11, 27, 10, 40) / 1000;
const entity = (key, fields, lastS = NOW) => ({ key, firstS: NOW - 9000, lastS, news: 1, fields });
const buoy = entity('518 SA45', { family: 'warnings', identity: 'SA45', letter: 'S', kind: 'Navigational warning',
  number: '45', frequency_hz: 518000, lost: 4, complete: true, receptions: 2, received_s: NOW - 180,
  text: 'TEST B**Y\\n  UNLIT **', name_key: '518 kHz S', station: 'Port Alder', latitude: -46.5, longitude: -120.5 });
const change = (from, key, fields) => entity(key, { ...from.fields, ...fields });
const gale = change(buoy, '518 SB02', { family: 'weather', identity: 'SB02', receptions: 1, received_s: NOW - 7300,
  lost: 0, text: 'GALE' });
const national = change(buoy, '490 TA03', { identity: 'TA03', letter: 'T', frequency_hz: 490000, name_key: '490 kHz T',
  lost: 23, complete: false, receptions: 3, received_s: NOW - 86400 });
const far = change(buoy, '4209.5 KA01', { identity: 'KA01', letter: 'K', frequency_hz: 4209500, station: undefined,
  latitude: undefined, longitude: undefined, name_key: '4209.5 kHz K', lost: 0, complete: false });
const renamed = change(buoy, '518 SA45', { name: 'The cape' });
const line = (fields) => ({ sequence: 1, timeS: NOW, fields });
const said = { frequency_hz: 518000, identity: 'SA45', letter: 'S', station: 'Port Alder', name_key: '518 kHz S' };
const values = (details) => Object.fromEntries(details.map(({ name, value }) => [name, value]));
console.log(JSON.stringify({
  id: t.NAVTEX_ID, none: t.NONE_WITHIN,
  lines: [t.frequenciesLine(state({}), HELD), t.frequenciesLine(state({ channels: THREE.slice(0, 2) }), HELD),
    t.frequenciesLine(state({ state: 'waiting' }), { centreHz: 145e6, rateHz: 2.4e6 }),
    t.frequenciesLine(state({ channels: [...THREE, channel(424000)] }), { centreHz: 1e6, rateHz: 8e6 })],
  silent: [t.frequenciesLine(undefined, HELD), t.frequenciesLine(state({ state: 'off' }), HELD),
    t.frequenciesLine(state({ channels: [] }), HELD), t.frequenciesLine(state({}), null),
    t.frequenciesLine(state({ recording: { name: 'r' } }), HELD)],
  columns: [t.navtexColumns(false), t.navtexColumns(true)],
  rows: [buoy, renamed, national, far].map((one) => t.navtexRow(one).fields)
    .map((fields) => t.navtexColumns(false).map((key) => t.navtexCell(key, fields[key]))),
  received: [t.navtexRow(buoy).lastS - NOW, t.navtexRow(entity('x', { ...buoy.fields, received_s: undefined })).lastS - NOW],
  copies: [[0, true], [4, true], [0, false], [23, false]].map(([lost, complete]) => t.copyText(lost, complete)),
  seen: [30, 720, 5400, 5401, 7200, 86400].map((ago) => t.navtexSeen(NOW - ago, NOW)),
  stations: t.navtexStations([buoy, gale, national, far]).map(({ key, lastS, fields }) => [key, lastS - NOW, fields]),
  named: t.navtexStations([renamed, national]).map(({ fields }) => fields.name),
  stationKeys: [t.stationKey(buoy) === t.stationKey(national), t.stationKey(far)],
  details: [buoy, renamed, national, far].map((one) => values(t.navtexDetails(one, NOW))),
  long: t.navtexDetails(buoy, NOW).filter(({ long }) => long).map(({ name }) => name),
  parts: t.lostParts(buoy.fields.text), whole: t.lostParts('GALE'),
  label: [t.nameLabel(buoy.fields), t.nameLabel(far.fields)],
  heads: [t.navtexHead(line(said), {}), t.navtexHead(line(said), { 'navtex:518 kHz S': 'The cape' }),
    t.navtexHead(line({ ...said, station: undefined }), {}),
    t.navtexHead(line({ frequency_hz: 4209500, says: 'Identity not received whole' }), {})],
}));
"""


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class NavtexTabTest(unittest.TestCase):
    """navtextab.js, run in Node.js."""

    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "navtextab.js").as_uri()],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_its_constants_are_the_engine_s(self):
        self.assertEqual(self.found["id"], navtexplugin.ID)
        self.assertIn(f"const LOST = '{navtex.LOST}'", (WEB_DIR / "navtextab.js").read_text())
        self.assertEqual(self.found["stationKeys"][1], navtexplugin.name_key(4_209_500, "K"))

    def test_the_line_names_the_frequencies_decoded_and_those_outside_the_span(self):
        self.assertEqual(self.found["lines"], [
            {"text": "518 and 490 kHz decoded · 4209.5 kHz outside the span", "warn": False},
            {"text": "518 and 490 kHz decoded", "warn": False}, {"text": self.found["none"], "warn": True},
            {"text": "518, 490, 4209.5 and 424 kHz decoded", "warn": False}])

    def test_no_line_while_stopped_without_a_frequency_or_a_receiver_or_on_a_recording(self):
        self.assertEqual(self.found["silent"], [None] * 5)

    def test_the_table_s_rows(self):
        self.assertEqual(self.found["columns"], [["station", "identity", "khz", "copy", "message"], ["station", "message"]])
        self.assertEqual(self.found["rows"], [
            ["Port Alder", "SA45", "518", "4 lost", "TEST B**Y UNLIT **"],
            ["The cape", "SA45", "518", "4 lost", "TEST B**Y UNLIT **"],
            ["Port Alder", "TA03", "490", "23 lost, cut short", "TEST B**Y UNLIT **"],
            ["Letter K", "KA01", "4209.5", "Cut short", "TEST B**Y UNLIT **"]])
        # The reception's time, not that of the news that told its station's place again.
        self.assertEqual(self.found["received"], [-180, 0])

    def test_how_a_copy_came_and_how_long_ago(self):
        self.assertEqual(self.found["copies"], ["Whole", "4 lost", "Cut short", "23 lost, cut short"])
        self.assertEqual(self.found["seen"], ["30 s", "12 min", "90 min", "2 h", "2 h", "24 h"])

    def test_a_station_is_one_mast_whatever_its_messages_and_frequencies(self):
        placed, unplaced = self.found["stations"]
        self.assertEqual(placed, ["-46.5,-120.5", -180, {
            "name": "Port Alder", "letter": "S on 518 kHz, T on 490 kHz", "messages": 3, "latitude": -46.5,
            "longitude": -120.5, "shape": "tower"}])
        self.assertEqual((unplaced[0], unplaced[2]["name"]), ("4209.5 kHz K", "Letter K"))
        self.assertTrue(self.found["stationKeys"][0])
        # A name given to one of its letters stands beside the other's.
        self.assertEqual(self.found["named"], ["Port Alder, The cape"])

    def test_a_message_s_card(self):
        buoy, renamed, national, far = self.found["details"]
        self.assertEqual(buoy, {"Type": "Navigational warning", "Number": "45", "Frequency": "518 kHz",
                                "Station": "Letter S, probable", "Received": "twice, last 10:37 UTC",
                                "Best copy": "4 lost", "Text": "TEST B**Y\n  UNLIT **"})
        self.assertEqual(renamed["Station"], "Letter S")
        self.assertEqual((national["Received"], national["Best copy"]),
                         ("3 times, last 26 Dec 10:40 UTC", "23 lost, cut short"))
        self.assertEqual(far["Station"], "Letter K")
        self.assertEqual(self.found["long"], ["Text"])
        self.assertEqual(self.found["label"], ["Name of 518 kHz's station S", "Name of 4209.5 kHz's station K"])

    def test_the_characters_lost_apart_from_the_text(self):
        self.assertEqual("".join(part["text"] for part in self.found["parts"]), "TEST B**Y\n  UNLIT **")
        self.assertEqual([part["text"] for part in self.found["parts"] if part["lost"]], ["**", "**"])
        self.assertEqual(self.found["whole"], [{"text": "GALE", "lost": False}])

    def test_what_comes_before_a_line_of_the_journal(self):
        self.assertEqual(self.found["heads"], [
            {"format": "518", "who": "SA45 Port Alder"}, {"format": "518", "who": "SA45 The cape"},
            {"format": "518", "who": "SA45"}, {"format": "4209.5", "who": ""}])


if __name__ == "__main__":
    unittest.main()
