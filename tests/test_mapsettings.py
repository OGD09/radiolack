"""Checks of the maps' preferences that mapsettings.js reads and writes,
each plugin's map a text of its own in this interface's preferences,
`map.ID` (docs/design/map-settings.md, Where each setting is kept), without
a browser: Node.js runs a script that imports the module from the
interface's folder and prints what it gives, as JSON. Skipped where Node.js
is not installed; GitHub's runners and the type check's job have it."""

import json

# A map's settings at first: today's rings, colour, dimming, labels and tracks.
DEFAULTS = {"rings": "auto", "colour": "blue", "dim": "strong", "labels": "name", "tracks": "full"}
import shutil
import subprocess
import unittest

from radiolack.preferences import MAX_NAME, MAX_TEXT
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

SCRIPT = """
const m = await import(process.argv[1]);
const OLD = { rings: '25', colour: 'red' };
const LONG = 'x'.repeat(90);
console.log(JSON.stringify({
  defaults: m.DEFAULT_MAP_PREFERENCES,
  names: ['adsb', 'aprs', 'ADSB', '', '1adsb', 'a-b', 'a'.repeat(36), 'a'.repeat(37)].map(m.mapPreferenceName),
  plugins: ['map.adsb', 'map.aprs', 'map.', 'map.A', 'maps.adsb', 'rings', 'map.' + 'a'.repeat(37)]
    .map(m.mapPreferencePlugin),
  read: [
    m.readMapPreferences(undefined, OLD),
    m.readMapPreferences(undefined, { rings: 'often', colour: 'purple' }),
    m.readMapPreferences('rings=50;colour=green', OLD),
    m.readMapPreferences('colour=white', OLD),
    m.readMapPreferences('rings=7;colour=;dim=strong', OLD),
    m.readMapPreferences('', OLD),
    m.readMapPreferences('garbage', OLD),
    m.readMapPreferences(3, OLD),
    m.readMapPreferences('rings=none;rings=10', OLD),
  ],
  three: [
    m.readMapPreferences('dim=light;labels=altitude;tracks=quarter', OLD),
    m.readMapPreferences('dim=dark;labels=all;tracks=long', OLD),
  ],
  written: [
    m.writeMapPreferences(undefined, m.DEFAULT_MAP_PREFERENCES),
    m.writeMapPreferences('rings=10;dim=light;colour=red;later=x;labels=none',
      { ...m.DEFAULT_MAP_PREFERENCES, rings: '50', colour: 'black', dim: 'none' }),
    m.writeMapPreferences('rings=10;future=' + LONG, { ...m.DEFAULT_MAP_PREFERENCES, rings: '100', colour: 'yellow' }),
    m.writeMapPreferences('junk;=x;dim=none', { ...m.DEFAULT_MAP_PREFERENCES, rings: 'none', colour: 'orange' }),
  ],
  durations: [120, 30, 3600, 900, 45, 5400].map(m.durationText),
  trackSeconds: [['full', 120], ['quarter', 120], ['none', 120], ['quarter', 3600]]
    .map(([tracks, s]) => m.trackSeconds(tracks, s)),
  dimming: m.DIMMING,
}));
"""


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class MapSettingsTest(unittest.TestCase):
    """mapsettings.js's preferences, run in Node.js."""

    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "mapsettings.js").as_uri()],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_a_map_s_defaults(self):
        self.assertEqual(self.found["defaults"], DEFAULTS)

    def test_a_plugin_s_map_has_a_preference_of_its_own(self):
        # Its name holds the plugin's id, within the preferences' names' limit.
        self.assertEqual(self.found["names"], [
            "map.adsb", "map.aprs", None, None, None, None, f"map.{'a' * 36}", None])
        self.assertEqual(len(f"map.{'a' * 36}"), MAX_NAME)
        self.assertEqual(self.found["plugins"], ["adsb", "aprs", None, None, None, None, None])

    def test_a_map_without_its_own_takes_the_interface_s_rings_from_before(self):
        # Then the defaults, for values that the fields do not take.
        read = self.found["read"]
        self.assertEqual(read[0], {**DEFAULTS, "rings": "25", "colour": "red"})
        self.assertEqual(read[1], DEFAULTS)

    def test_a_map_s_own_text_each_field_or_its_default(self):
        read = self.found["read"]
        self.assertEqual(read[2], {**DEFAULTS, "rings": "50", "colour": "green"})
        self.assertEqual(read[3], {**DEFAULTS, "colour": "white"})
        self.assertEqual(read[4], DEFAULTS)
        self.assertEqual(read[5], DEFAULTS)
        self.assertEqual(read[6], DEFAULTS)
        self.assertEqual(read[7], {**DEFAULTS, "rings": "25", "colour": "red"})    # not a text: none of its own
        self.assertEqual(read[8], {**DEFAULTS, "rings": "10"})                     # the last of a field given twice

    def test_the_three_settings_each_or_its_default(self):
        self.assertEqual(self.found["three"], [{**DEFAULTS, "dim": "light", "labels": "altitude", "tracks": "quarter"},
                                               DEFAULTS])
        self.assertEqual(self.found["dimming"], {"strong": 0.45, "light": 0.2, "none": 0})

    def test_the_tracks_lengths_and_their_names(self):
        self.assertEqual(self.found["durations"], ["2 min", "30 s", "1 h", "15 min", "45 s", "1.5 h"])
        # Never longer than the plugin keeps them.
        self.assertEqual(self.found["trackSeconds"], [120, 30, 0, 900])

    def test_a_change_writes_the_map_s_text_keeping_the_fields_it_does_not_know(self):
        written = self.found["written"]
        self.assertEqual(written[0], "rings=auto;colour=blue;dim=strong;labels=name;tracks=full")
        self.assertEqual(written[1], "rings=50;colour=black;dim=none;labels=name;tracks=full;later=x")
        # A text that would pass a preference's limit keeps this interface's fields alone.
        self.assertEqual(written[2], "rings=100;colour=yellow;dim=strong;labels=name;tracks=full")
        self.assertEqual(written[3], "rings=none;colour=orange;dim=strong;labels=name;tracks=full")
        self.assertTrue(all(len(text) <= MAX_TEXT for text in written))


if __name__ == "__main__":
    unittest.main()
