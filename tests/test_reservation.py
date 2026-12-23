"""Checks of a reserved receiver as the interface shows it (reservation.js),
and of the hello's plugins as stream.js decodes them, typed modules without
a browser: Node.js runs a script that imports them from the interface's
folder and prints what they give, as JSON. Skipped where Node.js is not
installed; GitHub's runners and the type check's job have it."""

import json
import shutil
import subprocess
import unittest

from radiolack.radio import RESERVATION_KEEPS
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

RESERVATION_SCRIPT = """
const r = await import(process.argv[1]);
const plugins = [{ id: 'adsb', name: 'ADS-B', reserves: true }];
const radio = (id, reserved) => ({ id, kind: 'rtl_sdr', device: String(id), tuner: null, status: 'streaming',
  scan: null, recording: [], centreHz: null, plugins: reserved ? [reserved] : [], reserved });
const state = (shown) => ({ radios: [radio(1, null), radio(2, 'adsb'), radio(3, 'other')], shown, max: 4, names: {},
  naming: true });
const held = r.shownHolder(state(2), plugins);
const settable = ['centre_hz', 'sample_rate_hz', 'gain_db', 'ppm', 'converter', 'hf_input', 'dc_removal', 'antenna',
  'device_settings', 'bias_tee', 'stage_gains_db', 'rtl_agc', 'driver_pll', 'address'];
const out = {
  keeps: r.RESERVATION_KEEPS,
  holders: [held, r.shownHolder(state(1), plugins), r.shownHolder(state(3), plugins), r.shownHolder(null, plugins)],
  settable: [r.reservedSettable(settable, held), r.reservedSettable(settable, null)],
  texts: [r.reservedTip(held), r.reservedStatus(held), r.refusal(held, r.outsideSpan(145500000)),
    r.refusal(held, r.spanEnds(1091200000)), r.releaseFirst(held, 'scan')],
  refusals: ['the receiver is reserved for ADS-B', 'the receiver is reserved for ADS-B: the VFO tunes within its span',
    'no such receiver: it may have been removed', 'The receiver is reserved'].map(r.isReservationRefusal),
};
console.log(JSON.stringify(out));
"""

DECODE_SCRIPT = """
const s = await import(process.argv[1]);
const adsb = { id: 'adsb', name: 'ADS-B', family: 'open', input: 'receiver', reserves: true, views: ['table'],
  settings: [] };
console.log(JSON.stringify([
  s.decodePlugins([adsb, { ...adsb, id: 'probe', reserves: undefined }, { ...adsb, id: '' }, { ...adsb, name: 3 },
    null, 'adsb']),
  s.decodePlugins(undefined), s.decodePlugins({}),
]));
"""


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class ReservationModuleTest(unittest.TestCase):
    """reservation.js and the hello's plugins, run in Node.js."""

    @staticmethod
    def run_script(script: str, module: str):
        done = subprocess.run([NODE, "--input-type=module", "-e", script, (WEB_DIR / module).as_uri()],
                              capture_output=True, text=True, timeout=60, check=True)
        return json.loads(done.stdout)

    def test_the_settings_left_to_the_user_are_the_engine_s(self):
        out = self.run_script(RESERVATION_SCRIPT, "reservation.js")
        self.assertEqual(out["keeps"], list(RESERVATION_KEEPS))
        self.assertEqual(out["settable"], [
            ["gain_db", "ppm", "dc_removal", "antenna", "device_settings", "bias_tee", "stage_gains_db", "rtl_agc"],
            ["centre_hz", "sample_rate_hz", "gain_db", "ppm", "converter", "hf_input", "dc_removal", "antenna",
             "device_settings", "bias_tee", "stage_gains_db", "rtl_agc", "driver_pll", "address"]])

    def test_the_holder_of_the_receiver_shown_and_what_is_said_of_it(self):
        out = self.run_script(RESERVATION_SCRIPT, "reservation.js")
        # A plugin that the hello does not list goes by its id.
        self.assertEqual(out["holders"], [{"radio": 2, "id": "adsb", "name": "ADS-B"}, None,
                                          {"radio": 3, "id": "other", "name": "other"}, None])
        self.assertEqual(out["texts"], [
            "Reserved for ADS-B: a click tunes nothing", "reserved for ADS-B",
            "Refused: receiver 2 is reserved for ADS-B; 145.500 MHz lies outside its span",
            "Refused: receiver 2 is reserved for ADS-B; its span ends at 1091.200 MHz",
            "Receiver 2 is reserved for ADS-B: release it to scan."])
        self.assertEqual(out["refusals"], [True, True, False, False])

    def test_decodes_the_hello_s_plugins(self):
        out = self.run_script(DECODE_SCRIPT, "stream.js")
        adsb = {"id": "adsb", "name": "ADS-B", "family": "open", "input": "receiver", "inputs": ["receiver"],
                "modes": [], "reserves": True, "views": ["table"],
                "entityNames": {"one": "entity", "several": "entities"}, "trackS": 120, "journal": None,
                "settings": [], "suggested": {}, "outputs": [], "transmit": [], "groups": [], "names": False,
                "notes": [], "mapOncePlaced": False, "journalName": "Journal", "keys": False,
                "transmitPart": None}
        self.assertEqual(out, [[adsb, {**adsb, "id": "probe", "reserves": False}], [], []])


if __name__ == "__main__":
    unittest.main()
