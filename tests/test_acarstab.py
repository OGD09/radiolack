"""Checks of what ACARS's tab says beyond the other plugins' (acarstab.js),
a typed module, without a browser: Node.js runs a script that imports it from
the interface's folder and prints what it gives, as JSON; its constants
against the engine's. Skipped where Node.js is not installed; GitHub's
runners and the type check's job have it."""

import json
import re
import shutil
import subprocess
import unittest

from radiolack.plugins import acars, core
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

SCRIPT = """
const t = await import(process.argv[1]);
const { DEFAULT_UNITS } = await import(new URL('units.js', process.argv[1]));
const channel = (frequencyHz) => ({ label: 'ACARS', frequencyHz, widthHz: 10000, rateHz: 12000, cost: 1 });
const vdl2 = (frequencyHz) => ({ label: 'VDL Mode 2', frequencyHz, widthHz: 19000, rateHz: 42000, cost: 1 });
const EUROPE = [131525000, 131725000, 131825000].map(channel);
const BOTH = [...EUROPE, ...[0, 1, 2, 3, 4, 5].map((place) => vdl2(136975000 - 25000 * place))];
const HELD = { centreHz: 131875000, rateHz: 1024000 };
const HELD_136 = { centreHz: 137025000, rateHz: 1024000 };
const state = (fields) => ({ id: 'acars', state: 'running', recording: null, channels: EUROPE, ...fields });
const NOW = Date.UTC(2026, 11, 30, 10, 40) / 1000;
const entity = (fields, lastS = NOW) => ({ key: fields.registration, firstS: NOW - 900, lastS, news: 1, fields });
const said = { registration: 'QQ-TST', name_key: 'QQ-TST', flight: 'XX0123', sender: 'aircraft',
  kind: 'Weather request', label: '5U', frequency_hz: 131725000, level_db: 20, complete: true,
  text: 'TEST WIND\\n  270/45', received_s: NOW - 60 };
const PLACED = Date.UTC(2026, 11, 30, 10, 22, 7) / 1000;
const placed = { latitude: 45.62003, longitude: -34.35, altitude_ft: 37000, position_s: PLACED, track_deg: 287,
  speed_kt: 468, next_latitude: 46.5, next_longitude: -40, next_s: PLACED + 1740 };
const metric = { ...DEFAULT_UNITS, altitude: 'm', speed: 'km_h' };
const climb = { kind: "Controllers' message", label: 'AA', sender: 'ground', text: '/ZZZZCAA.AT1.QQ-TST00',
  phrases: ['CLIMB TO AND MAINTAIN FL370', 'REPORT LEVEL FL370'] };
const mayday = { kind: "Pilots' message", label: 'BA', text: '/ZZZZCAA.AT1.QQ-TST01', urgent: ['MAYDAY MAYDAY MAYDAY'],
  phrases: ['MAYDAY MAYDAY MAYDAY', 'DESCENDING TO FL100'] };
const counted = { messages: 3, retransmissions: 0 };
const heard = [{ ...said, ...counted }, { ...said, ...counted, name: 'The mail', retransmissions: 2 },
  { ...said, ...counted, sender: 'ground', kind: 'Label 5Z', label: '5Z', text: '', flight: undefined },
  { registration: 'QQ-ABC', name_key: 'QQ-ABC', messages: 0, retransmissions: 1 },
  { ...said, ...counted, departure: 'ZZAA', destination: 'ZZBB', on_time: '13:52', out_time: '12:02' },
  { ...said, ...counted, ...placed, departure: 'ZZAA', destination: 'ZZBB' },
  { ...said, ...counted, latitude: 45, longitude: -30, altitude_ft: 37000, emergency: true },
  { ...said, ...counted, ...climb, answers: 'REQUEST CLIMB TO FL370' }, { ...said, ...counted, ...mayday },
].map((fields) => entity(fields));
const report = { ...said, ...counted, ...placed, kind: 'Position report', text: '/ZZZZCAA.ADS.QQ-TST07',
  departure: 'ZZAA', destination: 'ZZBB', out_time: '12:02', off_time: '12:14', report: 'position' };
const line = (fields, sequence = 1) => ({ sequence, timeS: NOW, fields: { ...said, ...fields } });
const ground = { registration: undefined, name_key: undefined, flight: undefined, sender: 'ground' };
console.log(JSON.stringify({
  id: t.ACARS_ID,
  lines: [t.acarsChannelsLine(state({}), HELD),
    t.acarsChannelsLine(state({ channels: [channel(128800000), ...EUROPE] }), HELD),
    t.acarsChannelsLine(state({ state: 'waiting' }), { centreHz: 145e6, rateHz: 2.4e6 })],
  links: [[BOTH, HELD], [BOTH, HELD_136], [BOTH, { centreHz: 145e6, rateHz: 2.4e6 }],
    // Two next to each other, a seventh ticked, one more frequency heard both ways, and everything at 8 MS/s.
    [[vdl2(136975000), vdl2(136950000), vdl2(136900000)], HELD_136], [[...BOTH, vdl2(136725000)], HELD_136],
    [[channel(136650000), vdl2(136650000), ...BOTH], HELD_136],
    [[channel(136650000), vdl2(136650000), ...BOTH], { centreHz: 145e6, rateHz: 2.4e6 }],
    [BOTH, { centreHz: 134.2e6, rateHz: 8e6 }]]
    .map(([channels, capture]) => t.acarsChannelsLine(state({ channels }), capture)),
  silent: [t.acarsChannelsLine(undefined, HELD), t.acarsChannelsLine(state({ state: 'off' }), HELD),
    t.acarsChannelsLine(state({ channels: [] }), HELD), t.acarsChannelsLine(state({}), null),
    t.acarsChannelsLine(state({ recording: { name: 'r' } }), HELD)],
  columns: [t.acarsColumns(false), t.acarsColumns(true)],
  rows: heard.map((one) => t.acarsRow(one)).map(({ lastS, fields }) => [lastS - NOW, ...t.acarsColumns(false)
    .map((key) => fields[key] ?? null)]),
  reported: [[{}], [{ emergency: true, position_s: undefined }], [{}, metric], [{ kind: 'Off', report: 'off' }],
    // The next message, which reports nothing, on a row that keeps what the reports told.
    [{ kind: 'Cabin printer', text: 'TEST WIND', report: undefined }]]
    .map(([fields, units]) => t.acarsRow(entity({ ...report, ...fields }), units).fields.message),
  details: heard.map((one) => Object.fromEntries(t.acarsDetails(one).map(({ name, value }) => [name, value]))),
  exchanges: [line({ ...climb, answers: 'REQUEST CLIMB TO FL370' }), line(mayday), line({})]
    .map((one) => t.acarsLine(one, {})).map(({ says, phrases, answers, parts }) =>
      [says, phrases, answers, parts.length]),
  wide: heard.map((one) => t.acarsDetails(one).filter(({ wide }) => wide)
    .map(({ name, value }) => [name, value])),
  long: t.acarsDetails(heard[0]).filter(({ long }) => long).map(({ name }) => name),
  linked: [{ link: 'ACARS' }, { link: 'VDL Mode 2', icao_address: 'F01B44', frequency_hz: 136925000 }]
    .map((fields) => t.acarsDetails(entity({ ...said, ...counted, ...fields }))
      .filter(({ name }) => ['Registration', 'ICAO address', 'Flight', 'Received on'].includes(name))),
  order: t.latestSent([line({ received_s: NOW - 660 }, 3), line({}, 2), line({ received_s: NOW - 90 }, 1)])
    .map(({ sequence }) => sequence),
  messages: [line({}), line({ sender: 'ground', flight: undefined, text: '' }),
    line({ text: 'ONE [part missing]END' }), line({ ...ground, kind: 'Ground station', text: 'TEST STATION' }),
    line({ ...ground, kind: 'Label 5Z', text: 'A' })].map((one) => t.acarsLine(one, { 'acars:QQ-ABC': 'Another' })),
  reports: ['out', 'off', 'on', 'in', 'constructor'].map((event) => t.acarsLine(line({ event, event_time: '12:14',
    departure: 'ZZAA', destination: 'ZZBB' }), {}).says),
  positions: [placed, { ...placed, emergency: true, next_s: undefined },
    { latitude: -45, longitude: 170, altitude_ft: -40 }]
    .map((fields) => t.acarsLine(line({ ...fields, kind: 'Position report' }), {}).says),
  metric: [t.acarsLine(line(placed), {}, metric).says,
    t.acarsDetails(heard[5], metric).filter(({ name }) => ['Altitude', 'Speed'].includes(name))
      .map(({ value }) => value)],
  foot: [heard[2], heard[5]].map((one) => t.acarsFlight(one).map(({ name, long }) => [name, Boolean(long)])),
  named: t.acarsLine(line({}), { 'acars:QQ-TST': 'The mail' }).who,
}));
"""


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class AcarsTabTest(unittest.TestCase):
    """acarstab.js, run in Node.js."""

    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "acarstab.js").as_uri()],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_its_constants_are_the_engine_s(self):
        text = (WEB_DIR / "acarstab.js").read_text()
        self.assertEqual(self.found["id"], acars.ID)
        self.assertIn(f"const MISSING = '{acars.MISSING}'", text)
        self.assertIn(f"const VDL2 = '{acars.VDL2.name}'", text)
        self.assertIn(f"const STEP_HZ = {acars.VDL2_STEP_HZ:_};", text)
        self.assertIn(f"const STATION_KIND = '{acars.KINDS['SQ']}'", text)
        reports = re.search(r"const REPORTS = \{(.*)\}", text).group(1)
        self.assertEqual(tuple(re.findall(r"(\w+): '", reports)), acars.EVENTS)
        self.assertIn(f"const POSITION = '{acars.POSITION}'", text)

    def test_the_line_names_the_channels_decoded_and_those_outside_the_span(self):
        self.assertEqual(self.found["lines"], [
            {"text": "131.525, 131.725 and 131.825 MHz decoded", "warn": False},
            {"text": "131.525, 131.725 and 131.825 MHz decoded · 128.800 MHz outside the span", "warn": False},
            {"text": "None of its channels within the span: tune near one, such as 131.525 MHz.", "warn": True}])

    def test_the_line_names_vdl_mode_2_s_channels_by_their_ends_and_those_left_out_in_amber(self):
        classic, top = "131.525, 131.725 and 131.825 MHz", "136.850 to 136.975 MHz"
        self.assertEqual([(line["text"], line["warn"]) for line in self.found["links"]], [
            (f"{classic} decoded · {top} outside the span", False),
            (f"{top} decoded · {classic} outside the span", False),
            ("None of its channels within the span: tune near one, such as 131.525 or 136.975 MHz.", True),
            ("136.900, 136.950 and 136.975 MHz decoded", False),
            (f"{top} decoded · 136.725 MHz left out, six at once at most · {classic} outside the span", True),
            ("136.650 and 136.900 to 136.975 MHz decoded · 136.850 and 136.875 MHz left out, six at once at most · "
             f"{classic} outside the span", True),
            ("None of its channels within the span: tune near one, such as 136.650 MHz.", True),
            ("131.525, 131.725, 131.825 and 136.925 to 136.975 MHz decoded · 136.850 to 136.900 MHz left out, six at "
             "once at most", True)])
        self.assertEqual(core.MAX_DECODED, 6)       # the six that the line, and the settings' note, say

    def test_no_line_while_stopped_without_a_channel_or_a_receiver_or_on_a_recording(self):
        self.assertEqual(self.found["silent"], [None] * 5)

    def test_a_row_per_aircraft_its_latest_message_on_one_line(self):
        self.assertEqual(self.found["columns"], [["aircraft", "flight", "messages", "message"],
                                                 ["aircraft", "message"]])
        self.assertEqual(self.found["rows"], [
            [-60, "QQ-TST", "XX0123", 3, "Weather request: TEST WIND 270/45"],
            [-60, "The mail", "XX0123", 3, "Weather request: TEST WIND 270/45"],
            [-60, "QQ-TST", None, 3, "Label 5Z"],
            # Known by the blocks of a message still under way alone.
            [0, "QQ-ABC", None, 0, ""],
            *[[-60, "QQ-TST", "XX0123", 3, "Weather request: TEST WIND 270/45"]] * 3,
            [-60, "QQ-TST", "XX0123", 3,
             "Controllers' message: CLIMB TO AND MAINTAIN FL370 / REPORT LEVEL FL370"],
            [-60, "QQ-TST", "XX0123", 3, "Pilots' message: MAYDAY MAYDAY MAYDAY / DESCENDING TO FL100"]])

    def test_a_row_says_in_words_what_its_latest_message_reports_and_no_report_before_it(self):
        self.assertEqual(self.found["reported"], [
            "Position report: 45.6200, -34.3500 · 37,000 ft at 10:22:07 UTC",
            "Position report: Emergency · 45.6200, -34.3500 · 37,000 ft",
            "Position report: 45.6200, -34.3500 · 11,278 m at 10:22:07 UTC",
            "Off: Took off at 12:14 · ZZAA to ZZBB",
            "Cabin printer: TEST WIND"])

    def test_an_aircraft_s_card(self):
        plain, named, ground, under_way, flown, placed, emergency, climb, _ = self.found["details"]
        self.assertEqual(plain, {"Registration": "QQ-TST", "Flight": "XX0123", "Messages": "3",
                                 "Latest": "10:39:00 UTC", "Sent by": "The aircraft", "Type": "Weather request (5U)",
                                 "Received on": "131.725 MHz", "Text": "TEST WIND\n  270/45"})
        self.assertEqual((named["Registration"], named["Messages"]), ("QQ-TST", "3, 2 sent again"))
        self.assertEqual((ground["Flight"], ground["Sent by"], ground["Type"], ground["Text"]),
                         ("—", "The ground", "Label 5Z", "Without a text"))
        self.assertEqual(under_way, {"Registration": "QQ-ABC", "Flight": "—", "Messages": "0, 1 sent again"})
        self.assertEqual(list(flown.items())[2:7], [
            ("Messages", "3"), ("Route", "ZZAA to ZZBB"), ("Left the gate", "12:02"), ("Landed", "13:52"),
            ("Latest", "10:39:00 UTC")])
        self.assertEqual(list(placed.items())[3:11], [
            ("Route", "ZZAA to ZZBB"), ("Position", "45.6200, -34.3500"), ("Reported at", "10:22:07 UTC"),
            ("Altitude", "37,000 ft"), ("Speed", "468 kt"), ("Track", "287°"),
            ("Next point", "46.5000, -40.0000 at 10:51 UTC"), ("Latest", "10:39:00 UTC")])
        self.assertEqual(list(emergency.items())[3:7], [
            ("Report", "Emergency"), ("Position", "45.0000, -30.0000"), ("Altitude", "37,000 ft"),
            ("Latest", "10:39:00 UTC")])
        self.assertEqual(self.found["long"], ["Text"])
        # What a controller or a pilot says, across the card, before the text as received.
        self.assertEqual(list(climb)[-4:], ["Received on", "Says", "Answers", "Text"])
        self.assertEqual(self.found["wide"], [
            *[[]] * 7,
            [["Says", "CLIMB TO AND MAINTAIN FL370\nREPORT LEVEL FL370"], ["Answers", "REQUEST CLIMB TO FL370"]],
            [["Says", "MAYDAY MAYDAY MAYDAY\nDESCENDING TO FL100"]]])

    def test_a_card_says_vdl_mode_2_and_the_address_that_it_gives(self):
        classic, digital = self.found["linked"]
        self.assertEqual(classic, [{"name": "Registration", "value": "QQ-TST"}, {"name": "Flight", "value": "XX0123"},
                                   {"name": "Received on", "value": "131.725 MHz"}])
        self.assertEqual(digital, [{"name": "Registration", "value": "QQ-TST"},
                                   {"name": "ICAO address", "value": "F01B44"}, {"name": "Flight", "value": "XX0123"},
                                   {"name": "Received on", "value": "136.925 MHz, VDL Mode 2", "wide": True}])

    def test_what_controllers_and_pilots_say_a_call_for_help_apart(self):
        self.assertEqual(self.found["exchanges"], [
            ["", [{"text": "CLIMB TO AND MAINTAIN FL370", "urgent": False},
                  {"text": "REPORT LEVEL FL370", "urgent": False}], "REQUEST CLIMB TO FL370", 1],
            ["", [{"text": "MAYDAY MAYDAY MAYDAY", "urgent": True},
                  {"text": "DESCENDING TO FL100", "urgent": False}], "", 1],
            ["", [], "", 1]])

    def test_the_map_s_foot_says_where_the_aircraft_selected_is(self):
        unplaced, placed = self.found["foot"]
        self.assertEqual(unplaced, [["Flight", False]])
        self.assertEqual([name for name, _ in placed], [
            "Flight", "Route", "Position", "Reported at", "Altitude", "Speed", "Track", "Next point"])
        self.assertEqual([name for name, long in placed if long], ["Next point"])

    def test_the_messages_come_in_the_order_that_they_were_sent(self):
        self.assertEqual(self.found["order"], [2, 1, 3])

    def test_a_message_s_line(self):
        whole, bare, part, station, other = self.found["messages"]
        self.assertEqual((whole["who"], whole["to"], whole["flight"], whole["kind"]),
                         ("QQ-TST", False, "XX0123", "Weather request"))
        self.assertEqual(whole["parts"], [{"text": "TEST WIND\n  270/45", "missing": False}])
        self.assertEqual((bare["to"], bare["flight"], bare["parts"]), (True, "", []))
        self.assertEqual([(each["text"], each["missing"]) for each in part["parts"]],
                         [("ONE ", False), (acars.MISSING, True), ("END", False)])
        self.assertEqual((station["who"], station["to"], station["kind"]), ("Ground station", False, ""))
        self.assertEqual((other["who"], other["kind"]), ("Ground station", "Label 5Z"))
        self.assertEqual(whole["says"], "")
        self.assertEqual(self.found["named"], "The mail")

    def test_a_report_says_its_event_its_time_and_its_route(self):
        self.assertEqual(self.found["reports"], [
            f"{says} at 12:14 · ZZAA to ZZBB" for says in ("Left the gate", "Took off", "Landed", "Reached the gate")]
            + [""])

    def test_a_position_report_says_where_the_aircraft_is_and_goes(self):
        self.assertEqual(self.found["positions"], [
            "45.6200, -34.3500 · 37,000 ft at 10:22:07 UTC · next 46.5000, -40.0000 at 10:51 UTC",
            "Emergency · 45.6200, -34.3500 · 37,000 ft at 10:22:07 UTC · next 46.5000, -40.0000",
            "-45.0000, 170.0000 · -40 ft"])

    def test_altitudes_and_speeds_follow_the_units_chosen(self):
        says, card = self.found["metric"]
        self.assertIn(" · 11,278 m at ", says)
        self.assertEqual(card, ["11,278 m", "867 km/h"])


if __name__ == "__main__":
    unittest.main()
