"""Checks of the ISM sensors' described protocols in the interface
(described.js, pull request 9b), a typed module run in Node.js without a
browser: the setting's text read, a form read back into a description,
which the engine's own checks (plugins/ism_described.py) keep as it is,
the texts that a box, Save and Remove send, and the lists of choices
against the engine's. Skipped where Node.js is not installed."""

import json
import shutil
import subprocess
import unittest

from radiolack.plugins import ism_described
from radiolack.plugins.core import TEXT_LIMIT
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

SCRIPT = """
const d = await import(process.argv[1]);
const kept = JSON.parse(process.argv[2]);
const form = d.formOf(null);
form.name = '  Garden probe ';
form.fields.push({ ...d.blankField(d.nextBit(form.fields)), name: 'temperature', bits: '12', signed: true,
  scale: '0.1', unit: 'c' });
form.check = 'crc8';
form.poly = '0x31';
const tracker = d.formOf(null);
Object.assign(tracker, { name: 'Tracker', modulation: 'fsk', slicer: 'nrz', preamble: '1010 1010', bits: '88',
  check: 'crc16', poly: '0x1021', init: '0xFFFF' });
tracker.timings.bit_us = '100';
tracker.fields = [{ ...d.blankField(0) }, { ...d.blankField(8), name: 'lat', bits: '32', signed: true,
  scale: '0.000001', role: 'latitude', unit: 'c' }, { ...d.blankField(40), name: 'lon', bits: '32', signed: true,
  scale: '0.000001', role: 'longitude' }];
const wrong = (changes, fieldChanges) => {
  const f = { ...d.formOf(null), name: 'X', ...changes };
  if (fieldChanges) f.fields = [{ ...f.fields[0], ...fieldChanges }];
  const out = d.described(f, ['Pool']);
  return 'error' in out ? out.error : 'accepted';
};
const garden = d.described(form, []).value;
console.log(JSON.stringify({
  garden,
  tracker: d.described(tracker, []).value,
  refusals: [
    wrong({ name: '' }), wrong({ name: '../x' }), wrong({ name: 'x'.repeat(33) }), wrong({ name: 'POOL' }),
    wrong({ modulation: 'am' }), wrong({ slicer: 'x' }), wrong({ timings: { ...form.timings, short_us: 'a' } }),
    wrong({ preamble: '10a' }), wrong({ bits: '4.5' }), wrong({ check: 'crc16', poly: '' }),
    wrong({ check: 'crc8', poly: '0x31', init: '-1' }), wrong({ fields: [] }),
    wrong({}, { name: 'Temp' }), wrong({}, { bits: '65' }), wrong({}, { first: '38', bits: '8' }),
    wrong({}, { scale: '0' }), wrong({}, { offset: 'x' }), wrong({}, { role: 'key' }), wrong({}, { unit: 'x' }),
    wrong({ bits: '8', check: 'sum8' }, { bits: '8' }), wrong({ bits: '16', check: 'crc16', poly: '0x1021' },
      { bits: '8' }),
  ],
  // A byte of data before its check is enough.
  smallest: [wrong({ bits: '16', check: 'xor8' }, { bits: '8' }),
    wrong({ bits: '24', check: 'crc16', poly: '0x1021' }, { bits: '8' })],
  // The new form's text, the form of a kept description given back as it was.
  roundTrip: d.described(d.formOf(kept[0]), []).value,
  read: [d.readDescriptions(JSON.stringify(kept)).length, d.readDescriptions('{').length,
    d.readDescriptions('{}').length, d.readDescriptions('[1, {"name": "x"}, {"name": "y", "fields": []}]').length, d.readDescriptions(3).length],
  added: d.changedText(kept, garden, null),
  replaced: d.changedText(kept, garden, kept[0].name),
  removed: d.changedText(kept, null, kept[0].name),
  ticked: d.tickedText(kept, kept[0].name, false),
  same: [d.sameDescription(kept[0], JSON.parse(JSON.stringify(kept[0]))), d.sameDescription(kept[0], garden)],
  summary: d.summary(garden),
  tooLong: [d.tooLong('[]'), d.tooLong('['.padEnd(d.TEXT_BYTES - 3, ' ') + ']'),
    d.tooLong('['.padEnd(d.TEXT_BYTES - 2, ' ') + ']'), d.tooLong('[' + '"",'.repeat(12500) + '""]')],
  textBytes: d.TEXT_BYTES,
  lists: { checks: d.CHECKS.map(([v]) => v), units: d.UNITS.map(([v]) => v), roles: d.ROLES.map(([v]) => v),
    slicers: Object.fromEntries(Object.entries(d.SLICERS).map(([k, v]) => [k, v.timings])),
    modulations: d.MODULATIONS.map(([v]) => v), limit: d.LIMIT, fields: d.FIELDS, nameMax: d.NAME_MAX,
    checkBytes: d.CHECK_BYTES },
}));
"""

KEPT = [{"name": "Pool", "on": True, "modulation": "ook", "slicer": "ppm", "pulse_us": 500, "short_us": 1000,
         "long_us": 2000, "gap_us": 4000, "bits": 24, "check": "none",
         "fields": [{"name": "sensor", "first": 0, "bits": 12, "role": "id"},
                    {"name": "water", "first": 12, "bits": 12, "scale": 0.1, "offset": -20, "unit": "c"}]}]


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class DescribedModuleTest(unittest.TestCase):
    def test_a_text_too_long_to_send_is_told_before_it_goes(self):
        self.assertEqual(self.out["textBytes"], TEXT_LIMIT)
        refused = "Too long to send: remove a protocol or some of its fields"
        self.assertEqual(self.out["tooLong"], [None, None, refused, refused])

    def setUp(self):
        kept = ism_described.checked(json.dumps(KEPT))
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "described.js").as_uri(), kept],
                              capture_output=True, text=True, timeout=60, check=True)
        self.out = json.loads(done.stdout)
        self.kept = json.loads(kept)

    def test_a_form_gives_what_the_engine_keeps_as_it_is(self):
        for key in ("garden", "tracker", "roundTrip"):
            with self.subTest(key=key):
                text = json.dumps([self.out[key]])
                self.assertEqual(json.loads(ism_described.checked(text)), [self.out[key]])
        garden = self.out["garden"]
        self.assertEqual(garden["name"], "Garden probe")
        self.assertEqual((garden["poly"], garden["init"]), (0x31, 0))
        self.assertEqual(garden["fields"][1], {"name": "temperature", "first": 8, "bits": 12, "signed": True,
                                               "scale": 0.1, "offset": 0, "unit": "c", "role": "value"})
        tracker = self.out["tracker"]
        self.assertEqual((tracker["preamble"], tracker["bit_us"], tracker["init"]), ("10101010", 100, 0xFFFF))
        self.assertNotIn("short_us", tracker)
        # A position's field takes no unit.
        self.assertEqual(tracker["fields"][1]["unit"], "")
        self.assertEqual(self.out["roundTrip"], self.kept[0])

    def test_refuses_what_the_form_can_tell_saying_where(self):
        self.assertEqual(self.out["refusals"], [
            "Name: give the sensors' model",
            "Name: letters, digits, spaces, dots, dashes or underscores, a letter or digit first",
            "Name: 32 characters at most",
            "Name: another described protocol is called POOL",
            "Modulation: OOK or FSK",
            "Slicer: one of its choices",
            "Short pulse (µs): a number of microseconds",
            "Preamble: bits, 0 and 1",
            "Frame: a number of bits",
            "Polynomial: a whole number, such as 0x31",
            "Initial value: a whole number, such as 0x00",
            "Fields: one at least",
            "Field 1: a name of lower-case letters, digits or underscores, a letter first",
            "Field 1: from 1 to 64 bits",
            "Field 1: its bits lie beyond the frame's 40",
            "Field 1: a scale, not 0",
            "Field 1: an offset",
            "Field 1: a role among its choices",
            "Field 1: a unit among its choices",
            "Frame: a byte at least before its check",
            "Frame: a byte at least before its check",
        ])
        self.assertEqual(self.out["smallest"], ["accepted", "accepted"])

    def test_the_texts_that_a_box_save_and_remove_send(self):
        garden = self.out["garden"]
        self.assertEqual(json.loads(self.out["added"]), [*self.kept, garden])
        self.assertEqual(json.loads(self.out["replaced"]), [garden])
        self.assertEqual(json.loads(self.out["removed"]), [])
        self.assertEqual(json.loads(self.out["ticked"]), [{**self.kept[0], "on": False}])
        for text in (self.out["added"], self.out["ticked"]):
            ism_described.checked(text)
        self.assertEqual(self.out["read"], [1, 0, 0, 1, 0])
        self.assertEqual(self.out["same"], [True, False])
        self.assertEqual(self.out["summary"], "OOK, PWM, 40 bits, check: CRC-8")

    def test_its_choices_are_the_engine_s(self):
        lists = self.out["lists"]
        self.assertEqual(lists["checks"], list(ism_described.CHECKS))
        self.assertEqual(lists["checkBytes"], ism_described.CHECKS)
        self.assertEqual(lists["units"], list(ism_described.UNITS))
        self.assertEqual(lists["roles"], list(ism_described.ROLES))
        self.assertEqual({key: tuple(value) for key, value in lists["slicers"].items()}, ism_described.SLICERS)
        self.assertEqual(lists["modulations"], list(ism_described.MODULATIONS))
        self.assertEqual((lists["limit"], lists["fields"], lists["nameMax"]),
                         (ism_described.LIMIT, ism_described.FIELDS, ism_described.NAME_MAX))


if __name__ == "__main__":
    unittest.main()
