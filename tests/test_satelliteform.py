"""Checks of the satellites' settings' form (satelliteform.js): its checks
agree with the engine's (satellites.py) on the same satellites, the command
that saves it, and what the list, CelesTrak's option and an import say.
Node.js runs a script that imports the module from the interface's folder
and prints what it gives, as JSON. Skipped where Node.js is not installed;
GitHub's runners and the type check's job have it."""

import json
import shutil
import subprocess
import unittest

from radiolack import satellites
from radiolack.plugins import ax25
from radiolack.server import WEB_DIR

NODE = shutil.which("node")
NOW_S = 1_800_000_000

# Forms as typed, each with whether the engine takes the satellite it saves.
FREQUENCY = {"mhz": "145.800", "direction": "downlink", "mode": "NFM", "use": "voice", "tone": "", "path": ""}
FORMS = [
    {"number": "25544", "name": "  ISS   (ZARYA) ", "frequencies": [FREQUENCY]},
    {"number": "90001", "name": "Test", "frequencies": [
        FREQUENCY, {**FREQUENCY, "mhz": "145825 kHz", "direction": "uplink", "use": "aprs", "path": "ariss"},
        {**FREQUENCY, "mhz": "145.99", "direction": "uplink", "use": "repeater", "tone": "67,05"}]},
    {"number": "0", "name": "Zero", "frequencies": [FREQUENCY]},
    {"number": "1000000000", "name": "Big", "frequencies": [FREQUENCY]},
    {"number": "12a", "name": "Letters", "frequencies": [FREQUENCY]},
    {"number": "7", "name": "   ", "frequencies": [FREQUENCY]},
    {"number": "7", "name": "x" * 41, "frequencies": [FREQUENCY]},
    {"number": "7", "name": "Tab\u0007bell", "frequencies": [FREQUENCY]},
    {"number": "7", "name": "None", "frequencies": []},
    {"number": "7", "name": "Many", "frequencies": [{**FREQUENCY, "mhz": f"{145 + n / 100:.2f}"} for n in range(17)]},
    {"number": "7", "name": "Twice", "frequencies": [FREQUENCY, FREQUENCY]},
    {"number": "7", "name": "Unit", "frequencies": [{**FREQUENCY, "mhz": "145.8 lightyears"}]},
    {"number": "7", "name": "Tone", "frequencies": [{**FREQUENCY, "tone": "67"}]},
    {"number": "7", "name": "Low tone", "frequencies": [{**FREQUENCY, "direction": "uplink", "tone": "66.9"}]},
    {"number": "7", "name": "Path", "frequencies": [{**FREQUENCY, "direction": "uplink", "path": "ARISS"}]},
    {"number": "7", "name": "Bad path", "frequencies": [
        {**FREQUENCY, "direction": "uplink", "use": "aprs", "path": "WIDE2-1,"}]},
    {"number": "7", "name": "Mode", "frequencies": [{**FREQUENCY, "mode": "AM"}]},
    {"number": "7", "name": "LRPT in NFM", "frequencies": [{**FREQUENCY, "use": "lrpt"}]},
    {"number": "7", "name": "Voice in OQPSK", "frequencies": [{**FREQUENCY, "mode": "OQPSK"}]},
    {"number": "7", "name": "LRPT up", "frequencies": [
        {**FREQUENCY, "mhz": "137.9", "direction": "uplink", "mode": "OQPSK", "use": "lrpt"}]},
    {"number": "90002", "name": "Weather", "frequencies": [
        {**FREQUENCY, "mhz": "137.900", "mode": "OQPSK", "use": "lrpt"}]},
]
# APRS paths that AX.25 writes or refuses (ax25.address, eight digipeaters at most).
PATHS = ["ARISS", "WIDE2-1", "ARISS,WIDE2-2", "N0CALL-15", "N0CALL-0", "N0CALL-16", "N0CALL-05", "N0CALL-",
         "TOOLONG", ",".join(["WIDE"] * 8), ",".join(["WIDE"] * 9), "A-1,B-2,C-3,D-4,E-5,F-6,G-7,H-15"]

SCRIPT = """
const f = await import(process.argv[1]);
const forms = FORMS;
const shipped = (number, own) => ({ number, name: `S${number}`, own, shipped: !own, frequencies: [], elements: null });
const iss = { number: 25544, name: 'ISS', own: false, shipped: true, elements: { epochS: NOW - 2 * 86400,
  source: 'celestrak' }, frequencies: [{ frequencyHz: 145800000, direction: 'downlink', mode: 'NFM', use: 'voice',
  toneHz: null, path: null }, { frequencyHz: 145990000, direction: 'uplink', mode: 'NFM', use: 'repeater',
  toneHz: 67, path: null }] };
const own50 = Array.from({ length: 50 }, (_, i) => shipped(i + 1, true));
console.log(JSON.stringify({
  checked: forms.map(f.checkedSatellite),
  paths: PATHS.map((path) => f.checkedSatellite({ number: '7', name: 'P', frequencies: [{ mhz: '145.825',
    direction: 'uplink', mode: 'NFM', use: 'aprs', tone: '', path }] })),
  add: f.satelliteCommand(forms[1], [iss], null),
  copy: f.satelliteCommand(forms[0], [iss], null),
  change: f.satelliteCommand(forms[1], [shipped(90001, true)], 90001),
  renumbered: f.satelliteCommand(forms[1], [shipped(90001, true)], 5),
  already: f.satelliteCommand(forms[1], [shipped(90001, true)], null),
  full: f.satelliteCommand(forms[1], own50, null),
  form: [f.formOf(iss), f.formOf(null)],
  notes: [f.satelliteNote(iss, NOW), f.satelliteNote({ ...iss, own: true }, NOW),
    f.satelliteNote({ ...iss, own: true, shipped: false, elements: null }, NOW)],
  celestrak: [f.celestrakText({ celestrak: true, celestrakS: null, celestrakProblem: null, satellites: [] }, NOW),
    f.celestrakText({ celestrak: true, celestrakS: NOW - 7200, celestrakProblem: 'CelesTrak answered 403.',
      satellites: [] }, NOW)],
  removeWords: [false, true].flatMap((confirming) => [{ ...iss, own: true }, { ...iss, own: true, shipped: false }]
    .map((one) => f.removeWords(one, confirming))),
  imports: [{ imported: 1, unlisted: 0, older: 0, invalid: 0 }, { imported: 3, unlisted: 120, older: 2, invalid: 1 },
    { imported: 0, unlisted: 0, older: 0, ahead: 2, invalid: 0 }]
    .map(f.importText),
}));
""".replace("FORMS", json.dumps(FORMS)).replace("PATHS", json.dumps(PATHS)).replace("NOW", str(NOW_S))


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class SatelliteFormTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "satelliteform.js").as_uri()],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_the_form_s_checks_agree_with_the_engine_s(self):
        for form, checked in zip(FORMS, self.found["checked"]):
            with self.subTest(name=form["name"]):
                if "error" in checked:
                    # The form says why; the engine refuses what the form would send, as typed.
                    self.assertTrue(checked["error"])
                    continue
                engine = satellites.checked_satellite(checked["value"])
                self.assertEqual(engine.stored(), {**checked["value"], "frequencies": [
                    {"tone_hz": None, "path": None, **one} for one in checked["value"]["frequencies"]]})

    def test_what_it_accepts_and_refuses(self):
        found = self.found["checked"]
        self.assertEqual(found[0]["value"]["name"], "ISS (ZARYA)")
        self.assertEqual(found[1]["value"]["frequencies"][1:], [
            {"frequency_hz": 145825000, "direction": "uplink", "mode": "NFM", "use": "aprs", "path": "ARISS"},
            {"frequency_hz": 145990000, "direction": "uplink", "mode": "NFM", "use": "repeater", "tone_hz": 67.1}])
        errors = [one.get("error") for one in found[2:]]
        self.assertEqual(errors, [
            "The catalogue number is a whole number from 1 to 999999999",
            "The catalogue number is a whole number from 1 to 999999999",
            "The catalogue number is a whole number from 1 to 999999999",
            "Give the satellite a name", "A name is at most 40 characters",
            "A name cannot hold control characters", "A satellite has 1 to 16 frequencies",
            "A satellite has 1 to 16 frequencies", "Frequency 2 appears twice",
            "Frequency 1: type it in MHz, such as 145.800", "Frequency 1: only an uplink has a tone",
            "Frequency 1: a tone lies from 67 to 254.1 Hz", "Frequency 1: only APRS's uplink has a path",
            "Frequency 1: a path is up to eight call signs or aliases separated by commas, such as ARISS, "
            "each with an SSID from 0 to 15 or none",
            "Frequency 1: choose its direction, mode and use",
            "Frequency 1: LRPT is a downlink in OQPSK, and OQPSK is LRPT's alone",
            "Frequency 1: LRPT is a downlink in OQPSK, and OQPSK is LRPT's alone",
            "Frequency 1: LRPT is a downlink in OQPSK, and OQPSK is LRPT's alone", None])

    def test_an_aprs_path_as_ax25_writes_it(self):
        for path, checked in zip(PATHS, self.found["paths"]):
            with self.subTest(path=path):
                hops = path.split(",")
                try:
                    for hop in hops:
                        ax25.address(hop)
                    written = len(hops) <= ax25.MAX_ADDRESSES - ax25.MIN_ADDRESSES
                except ValueError:
                    written = False
                try:
                    satellites.checked_satellite({"number": 7, "name": "P", "frequencies": [{
                        "frequency_hz": 145_825_000, "direction": "uplink", "mode": "NFM", "use": "aprs",
                        "path": path}]})
                    engine = True
                except ValueError:
                    engine = False
                self.assertEqual(("error" not in checked, engine), (written, written))
        self.assertEqual(sum("error" not in one for one in self.found["paths"]), 7)

    def test_the_command_that_saves_it(self):
        self.assertEqual(self.found["add"]["command"]["action"], "add")
        self.assertEqual(self.found["copy"]["command"]["action"], "add")       # a shipped one's copy
        self.assertEqual(self.found["change"]["command"]["action"], "change")
        self.assertEqual(self.found["renumbered"], {"error": "The catalogue number of a satellite of yours stays as it is"})
        self.assertEqual(self.found["already"], {"error": "Satellite 90001 is already one of yours: change it"})
        self.assertEqual(self.found["full"], {"error": "You have 50 satellites already, the most Radiolack keeps"})

    def test_the_form_of_a_satellite_listed(self):
        iss, empty = self.found["form"]
        self.assertEqual(iss, {"number": "25544", "name": "ISS", "frequencies": [
            {"mhz": "145.800", "direction": "downlink", "mode": "NFM", "use": "voice", "tone": "", "path": ""},
            {"mhz": "145.990", "direction": "uplink", "mode": "NFM", "use": "repeater", "tone": "67", "path": ""}]})
        self.assertEqual(empty["number"], "")
        self.assertEqual(len(empty["frequencies"]), 1)

    def test_what_the_list_celestrak_and_an_import_say(self):
        self.assertEqual(self.found["notes"], [
            "25544 · shipped · elements 2 days old, from CelesTrak",
            "25544 · yours, in place of the shipped one · elements 2 days old, from CelesTrak",
            "25544 · yours · no elements"])
        self.assertEqual(self.found["celestrak"], [
            "No fetch yet.", "Latest fetch 2 h ago. CelesTrak answered 403."])
        self.assertEqual(self.found["imports"], [
            "1 satellite got newer elements.",
            "3 satellites got newer elements, 2 no newer than those kept, 120 for satellites not listed, 1 not valid.",
            "0 satellites got newer elements, 2 dated more than 30 days after this computer's clock."])

    def test_remove_and_restore_say_what_their_second_press_does(self):
        self.assertEqual(self.found["removeWords"], [
            {"text": "Restore", "label": "Restore the shipped ISS"},
            {"text": "Remove", "label": "Remove ISS"},
            {"text": "Restore it", "label": "Press again to restore the shipped ISS"},
            {"text": "Remove it", "label": "Press again to remove ISS"}])

    def test_the_form_s_limits_are_the_engine_s(self):
        script = ("const f = await import(process.argv[1]); console.log(JSON.stringify([f.MAX_OWN, f.MAX_FREQUENCIES,"
                  " f.MAX_NAME_CHARS, f.MAX_NUMBER, f.TONE_RANGE_HZ, f.MAX_PATH_CHARS, f.MODES.map((m) => m[0]),"
                  " f.USES.map((u) => u[0]), f.DIRECTIONS.map((d) => d[0])]));")
        done = subprocess.run([NODE, "--input-type=module", "-e", script, (WEB_DIR / "satelliteform.js").as_uri()],
                              capture_output=True, text=True, timeout=60, check=True)
        from radiolack.elements import MAX_NUMBER
        self.assertEqual(json.loads(done.stdout), [
            satellites.MAX_OWN, satellites.MAX_FREQUENCIES, satellites.MAX_NAME_CHARS, MAX_NUMBER,
            list(satellites.TONE_RANGE_HZ), satellites.MAX_PATH_CHARS, list(satellites.MODES),
            list(satellites.USES), list(satellites.DIRECTIONS)])


if __name__ == "__main__":
    unittest.main()
