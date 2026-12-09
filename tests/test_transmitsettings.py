"""Checks of the Settings menu's Transmit part (transmitsettings.js,
docs/design/outputs-and-transmit.md, Settings): the bands it shows, the
shipped band plans' amateur bands as bandplan.js reads them, are those that
the engine's band check names (bandplan.py, ``BandPlan.amateur``). Node.js
runs a script that imports the interface's modules and prints what they
give, as JSON. Skipped where Node.js is not installed; GitHub's runners and
the type check's job have it."""

import json
import shutil
import subprocess
import unittest

from radiolack import bandplan
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

SCRIPT = """
const { readFileSync } = await import('node:fs');
const web = process.argv[1];
const { parseBandPlan } = await import(new URL('bandplan.js', web));
const { amateurBands } = await import(new URL('transmitsettings.js', web));
const MODES = ['NFM', 'AM', 'SAM', 'USB', 'LSB', 'CW', 'WFM'];
const plan = (id) => parseBandPlan(JSON.parse(readFileSync(new URL(`bandplan-${id}.json`, web), 'utf8')), MODES);
const own = parseBandPlan({ format: 2, name: 'T', types: { amateur: '#123456', fixed: '#654321' }, bands: [
  { from: 1, to: 10, name: 'Low band', type: 'amateur' }, { from: 10, to: 20, name: 'Fixed', type: 'fixed' },
  { from: 20, to: 30, name: 'High band', short: 'High', type: 'amateur' }], channels: [], spots: [] }, MODES);
console.log(JSON.stringify({
  plans: Object.fromEntries(JSON.parse(process.argv[2]).map((id) => [id, amateurBands(plan(id))])),
  own: amateurBands(own),
  empty: amateurBands({ name: '', ranges: [], bands: [], channels: [], spots: [] }),
}));
"""


@unittest.skipUnless(NODE, "Node.js is not installed")
class AmateurBandsTest(unittest.TestCase):
    def setUp(self):
        result = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, WEB_DIR.as_uri() + "/",
                                 json.dumps(bandplan.PLANS)], capture_output=True, text=True, timeout=60, check=True)
        self.out = json.loads(result.stdout)

    def test_the_interface_shows_the_bands_that_the_engine_checks(self):
        for plan in bandplan.PLANS:
            with self.subTest(plan=plan):
                engine = [band.short for band in bandplan.load_plan(plan).amateur]
                self.assertTrue(engine)
                self.assertEqual(self.out["plans"][plan], engine)

    def test_a_band_without_a_short_name_shows_its_name(self):
        self.assertEqual(self.out["own"], ["Low band", "High"])
        self.assertEqual(self.out["empty"], [])


if __name__ == "__main__":
    unittest.main()
