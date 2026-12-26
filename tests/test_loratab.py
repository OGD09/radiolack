"""Checks of what LoRa's tab says beyond the other plugins' (loratab.js), a
typed module, without a browser: Node.js runs a script that imports it from
the interface's folder and prints what it gives, as JSON; its constants, its
formats and its table on the entities and messages that the plugin gives.
Skipped where Node.js is not installed; GitHub's runners and the type
check's job have it."""

import json
import shutil
import subprocess
import unittest

from radiolack.bandplan import load_plan
from radiolack.plugins import lora
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

SCRIPT = """
const t = await import(process.argv[1]);
const shapes = await import(process.argv[2]);
const GROUPS = [{ value: 'lora_aprs', name: 'LoRa APRS' }, { value: 'meshtastic', name: 'Meshtastic' },
  { value: 'other', name: 'Other' }];
const channel = (label, frequencyHz, cost = 1, rateHz = 250000) =>
  ({ label, frequencyHz, widthHz: 140000, rateHz, cost });
const APRS = channel('LoRa APRS', 433775000), FREE = channel('Free', 434100000), FAR = channel('Free', 868100000);
const SPAN = { centreHz: 434000000, rateHz: 2048000 };
const many = Array.from({ length: 8 }, (_, index) => channel('LoRa APRS', 433400000 + 150000 * index));
const PLANNED = JSON.parse(process.argv[3]);
const state = (fields) => ({ id: 'lora', state: 'running', recording: null, channels: [APRS], ...fields });
const entity = (key, fields) => ({ key, firstS: 1, lastS: 2, news: 1, fields });
const heard = { frequency_hz: 433775000, spreading_factor: 12, bandwidth: '125 kHz', coding: '4/5', snr_db: -13.6 };
const car = entity('Q0AAA-7', { callsign: 'Q0AAA-7', family: 'lora_aprs', colour: 'lora_aprs', symbol: 'Car',
  latitude: -46.5, longitude: -122.25, speed_km_h: 62, altitude_m: 40, comment: 'On the way', packets: 9, ...heard });
const raw = entity('raw', { family: 'other', ...heard, frequency_hz: 868950000, spreading_factor: 8, sync_word: '0x57',
  size_bytes: 12, frames: 31 });
const node = (fields) => entity('Meshtastic !0badf00d', { address: '!0badf00d', family: 'meshtastic', channel: '0x5E',
  encrypted: true, frames: 5, ...heard, ...fields });
const buoy = node({ name: 'Buoy north', encrypted: false, battery: '81%', latitude: -46.35, longitude: -123.1 });
const device = (fields) => entity('LoRaWAN 0BADF00D', { address: '0BADF00D', family: 'lorawan', encrypted: true,
  counter: 7, size_bytes: 12, port: 10, frames: 2, ...heard, ...fields });
const joining = entity('LoRaWAN join', { address: '00-2A', join_eui: '00-05', family: 'lorawan', frames: 1, ...heard });
const joined = device({ name: 'Tide', encrypted: false, join_eui: '00-05', dev_eui: '00-2A' });
const METRIC = { distance: 'km', altitude: 'm', speed: 'km_h', verticalRate: 'm_s', pressure: 'kpa' };
const said = (fields) => t.loraRow(entity('Q0AAA', { family: 'lora_aprs', ...fields }), METRIC).fields.latest;
console.log(JSON.stringify({
  id: t.LORA_ID, none: t.NONE_WITHIN,
  lines: [t.channelsLine(state({}), SPAN), t.channelsLine(state({ channels: [APRS, FREE, FAR] }), SPAN),
    t.channelsLine(state({ channels: many }), SPAN), t.channelsLine(state({ state: 'waiting', channels: [FAR] }), SPAN)],
  held: [[433775000, 434100000], [433775000, 435500000], [433775000, 435500000, 435700000]].map((frequenciesHz) =>
    t.channelsLine(state({ reservation: { label: '433 MHz', frequenciesHz, why: null, offered: {} },
      channels: frequenciesHz.map((hz) => channel('LoRa APRS', hz)) }), SPAN, true)),
  slow: [
    [[channel('LoRa APRS', 433900000), channel('Meshtastic', 433875000, 2, 500000)], 433875000, 300000],
    [[channel('LoRa APRS', 433900000), channel('Meshtastic', 433875000, 2, 500000),
      channel('Free', 433850000, 2, 500000)], 433875000, 300000],
    [[APRS, channel('Meshtastic', 433800000, 2, 500000)], 433800000, 240000],
    [[APRS], 434000000, 240000],
    // Two too fast for the receiver, one too many for the engine.
    [[...many.slice(0, 7), channel('Meshtastic', 433875000, 2, 1500000)], 433800000, 1200000],
    // Two that need different rates: the higher one decodes both.
    [[APRS, channel('Meshtastic', 433800000, 2, 1000000), channel('Free', 433850000, 2, 500000)], 433800000, 400000],
  ].map(([channels, centreHz, rateHz]) => t.channelsLine(state({ channels }), { centreHz, rateHz })),
  heldSlow: t.channelsLine(state({ reservation: { label: '433 MHz', frequenciesHz: [433775000, 433800000], why: null,
    offered: {} }, channels: [APRS, channel('Meshtastic', 433800000, 2, 500000)] }),
    { centreHz: 433800000, rateHz: 300000 }, true),
  planned: PLANNED.map(([channels, centreHz, rateHz]) => t.channelsLine(state({ channels }), { centreHz, rateHz })),
  silent: [t.channelsLine(undefined, SPAN), t.channelsLine(state({ state: 'off' }), SPAN),
    t.channelsLine(state({ channels: [] }), SPAN), t.channelsLine(state({}), null),
    t.channelsLine(state({ recording: { name: 'r' } }), SPAN)],
  columns: [t.loraColumns(false, false), t.loraColumns(true, false), t.loraColumns(true, true)],
  rows: [t.loraRow(car, METRIC).fields, t.loraRow(raw).fields],
  nodes: [buoy, node({}), node({ encrypted: false }),
    node({ name: 'Harbour', encrypted: false, heard: 'via the internet' }), node({ heard: 'via the internet' })]
    .map((one) => t.loraRow(one, METRIC).fields)
    .map(({ name, what, frames, latest }) => [name, what, frames, latest]),
  devices: [device({}), device({ name: 'Tide', encrypted: false, size_bytes: 1 }),
    device({ port: undefined, size_bytes: 0 }), joining, joined].map((one) => t.loraRow(one, METRIC).fields)
    .map(({ name, what, frames, latest }) => [name, what, frames, latest]),
  keys: [t.loraRow(car).key, t.loraRow(raw).lastS],
  latest: [said({ comment: 'LoRa iGate', altitude_m: 3 }), said({ status: 'Calm' }), said({ speed_km_h: 0 }),
    said({ altitude_m: 12 }), said({ temperature_c: 14, humidity_pct: 50 }), said({})],
  cells: [t.loraCell('mhz', 868100000), t.loraCell('snr', -14), t.loraCell('mhz', undefined), t.loraCell('latest', '')],
  details: t.loraDetails(raw, GROUPS, 2),
  heads: [{ format: 'LoRa APRS', frame: 'Q0AAA-7>APLRT1:!x>y', frequency_hz: 433775000 },
    { format: 'Meshtastic', sender: 'Buoy north', frequency_hz: 869525000 },
    { format: 'Other', frequency_hz: 868950000 }, {}].map((fields) => t.lineHead({ sequence: 0, timeS: 0, fields })),
  legend: [t.formatLegend(GROUPS, [car, raw]), t.formatLegend(GROUPS, [raw]), t.formatLegend(GROUPS, [buoy]), t.formatLegend(GROUPS, [])],
  colours: shapes.COLOURS,
}));
"""


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class LoraTabTest(unittest.TestCase):
    """loratab.js, run in Node.js."""

    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "loratab.js").as_uri(),
                               (WEB_DIR / "shapes.js").as_uri(), json.dumps(cls.planned())],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    @staticmethod
    def planned():
        """What a receiver holds of a busy band, as the plugins state gives it: Asia-Pacific's five channels of
        Meshtastic's, LoRaWAN's uplinks of the Americas', and every format at 868 and 433 MHz."""
        given = []
        for plan, ticked, centre_hz, rate_hz in (
                ("asia-pacific", ("meshtastic",), 920_800_000, 8e6), ("americas", ("lorawan",), 904_600_000, 8e6),
                ("france", ("meshtastic", "lorawan"), 868_900_000, 2.4e6),
                ("europe", ("meshtastic", "lorawan"), 868_900_000, 2.4e6),
                ("europe", ("meshtastic", "lorawan"), 433_600_000, 2.4e6)):
            channels = lora.PLUGIN.channels_for({**lora.PLUGIN.defaults(), **dict.fromkeys(ticked, True)},
                                                load_plan(plan).decoder_frequencies(lora.ID))
            given.append(([{"label": each.label, "frequencyHz": each.frequency_hz, "widthHz": each.width_hz,
                            "rateHz": each.rate_hz, "cost": each.cost} for each in channels], centre_hz, rate_hz))
        return given

    def test_the_line_names_what_a_busy_band_leaves_to_decode(self):
        mesh, wan, france, europe, busy = self.found["planned"]
        self.assertEqual(mesh, {"text": "3 of the 5 channels in the span are decoded: Meshtastic 917.875, 919.875, 922.875",
                                "warn": True})
        self.assertRegex(wan["text"], "^4 of the [0-9]+ channels in the span are decoded: "
                                      "LoRaWAN 903.900, 904.100, 904.300, 904.500$")
        named = "Meshtastic 869.525 · LoRaWAN 868.100, 868.300, 868.500"
        self.assertEqual(france, {"text": f"4 channels: {named}", "warn": False})
        self.assertEqual(europe, {"text": f"4 of the 6 channels in the span are decoded: {named}", "warn": True})
        self.assertEqual(busy, {"text": "4 of the 6 channels in the span are decoded: LoRa APRS 433.775, 433.900 · "
                                        "Meshtastic 433.875 · LoRaWAN 433.175", "warn": True})

    def test_its_constants_are_the_engine_s(self):
        self.assertEqual(self.found["id"], lora.ID)
        self.assertIn(f"FREE_LABEL = '{lora.FREE_LABEL}'", (WEB_DIR / "loratab.js").read_text())
        # Every format placed on the map has its colour: raw frames give no position.
        self.assertIn(lora.LORA_APRS, self.found["colours"])
        self.assertIn(lora.MESHTASTIC, self.found["colours"])
        self.assertIn(f"MESHTASTIC = '{lora.MESHTASTIC}'", (WEB_DIR / "loratab.js").read_text())

    def test_the_line_names_the_sample_rate_that_a_channel_needs(self):
        one, two, none, outside, both, mixed = self.found["slow"]
        self.assertEqual(one, {"text": "1 of the 2 channels in the span is decoded: LoRa APRS 433.900 · 1 needs "
                                       "500 kS/s", "warn": True})
        self.assertEqual(two["text"], "1 of the 3 channels in the span is decoded: LoRa APRS 433.900 · 2 need 500 kS/s")
        # None fast enough: the lowest rate that decodes one.
        self.assertEqual(none, {"text": "Its channels in the span need a sample rate of 250 kS/s at least.",
                                "warn": True})
        self.assertEqual(outside["text"], self.found["none"])
        self.assertEqual(mixed["text"], "1 of the 3 channels in the span is decoded: LoRa APRS 433.775 · "
                                        "2 need 1.000 MS/s")
        self.assertEqual(both["text"], "6 of the 8 channels in the span are decoded: LoRa APRS 433.400, 433.550, "
                                       "433.700, 433.850, 434.000, 434.150 · 1 needs 1.500 MS/s")
        # A reserved receiver's channel that needs a higher rate lies within the span: not said beyond it.
        self.assertEqual(self.found["heldSlow"]["text"], "1 of the 2 channels in the span is decoded: LoRa APRS "
                                                         "433.775 · 1 needs 500 kS/s")

    def test_the_line_says_what_a_reserved_receiver_leaves_out(self):
        self.assertEqual(self.found["held"], [
            {"text": "2 channels: LoRa APRS 433.775, 434.100", "warn": False},
            {"text": "1 channel: LoRa APRS 433.775 · 1 of its 2 at 433 MHz lies beyond this receiver's span", "warn": True},
            {"text": "1 channel: LoRa APRS 433.775 · 2 of its 3 at 433 MHz lie beyond this receiver's span", "warn": True}])

    def test_the_line_names_the_channels_decoded(self):
        self.assertEqual(self.found["lines"], [
            {"text": "1 channel: LoRa APRS 433.775", "warn": False},
            {"text": "2 channels: LoRa APRS 433.775 · free 434.100", "warn": False},
            {"text": "6 of the 8 channels in the span are decoded: LoRa APRS 433.400, 433.550, 433.700, 433.850, "
                     "434.000, 434.150", "warn": True},
            {"text": self.found["none"], "warn": True}])

    def test_no_line_while_stopped_without_a_channel_or_a_receiver_or_on_a_recording(self):
        self.assertEqual(self.found["silent"], [None] * 5)

    def test_the_table_s_columns_by_the_room(self):
        pane, full, phone = self.found["columns"]
        self.assertEqual(pane, ["name", "what", "mhz", "sf", "snr", "latest"])
        self.assertEqual(sorted(full), sorted([*pane, "frames"]))
        self.assertEqual(phone, ["name", "what", "snr"])

    def test_a_station_and_a_raw_frame_share_the_table_s_columns(self):
        car, raw = self.found["rows"]
        self.assertEqual(car, {"name": "Q0AAA-7", "what": "Car", "mhz": 433_775_000, "sf": 12, "snr": -14, "frames": 9,
                               "latest": "62 km/h, 40 m", "family": "lora_aprs"})
        self.assertEqual(raw, {"name": "868.950 MHz", "what": "SF 8, 125 kHz", "mhz": 868_950_000, "sf": 8, "snr": -14,
                               "frames": 31, "latest": "sync word 0x57, 12 bytes", "family": "other"})
        self.assertEqual(self.found["keys"], ["Q0AAA-7", 2])
        self.assertEqual(self.found["cells"], ["868.100", "-14", "—", "—"])

    def test_a_lorawan_device_by_its_name_or_its_address(self):
        self.assertIn(f"LORAWAN = '{lora.LORAWAN}'", (WEB_DIR / "loratab.js").read_text())
        self.assertEqual(self.found["devices"], [["0BADF00D", "encrypted", 2, "port 10, 12 bytes"],
                                                 ["Tide", "0BADF00D", 2, "port 10, 1 byte"],
                                                 ["0BADF00D", "encrypted", 2, "0 bytes"],
                                                 ["00-2A", "join request", 1, ""],
                                                 ["Tide", "0BADF00D", 2, "port 10, 12 bytes"]])

    def test_a_meshtastic_node_by_its_name_or_its_number(self):
        self.assertEqual(self.found["nodes"], [["Buoy north", "!0badf00d", 5, "battery 81%"],
                                               ["!0badf00d", "encrypted", 5, "channel 0x5E"],
                                               ["!0badf00d", "", 5, "channel 0x5E"],
                                               ["Harbour", "via the internet", 5, "channel 0x5E"],
                                               ["!0badf00d", "encrypted", 5, "channel 0x5E"]])

    def test_the_latest_that_a_station_said(self):
        self.assertEqual(self.found["latest"], ["LoRa iGate", "Calm", "", "12 m", "14 °C, 50%", ""])

    def test_the_card_gives_the_format_then_every_field(self):
        details = {each["name"]: each["value"] for each in self.found["details"]}
        self.assertEqual(self.found["details"][0], {"name": "Format", "value": "Other"})
        self.assertEqual((details["Coding"], details["Sync word"], details["SNR"], details["Seen"]),
                         ("4/5", "0x57", "-13.6 dB", "now"))

    def test_a_journal_s_line_begins_with_its_format_and_its_sender(self):
        self.assertEqual(self.found["heads"], [{"format": "LoRa APRS", "who": "Q0AAA-7"},
                                               {"format": "Meshtastic", "who": "Buoy north"},
                                               {"format": "Other", "who": "868.950 MHz"}, {"format": "", "who": ""}])

    def test_the_legend_names_the_formats_on_the_map(self):
        self.assertEqual(self.found["legend"], [
            [{"kind": "band", "label": "LoRa APRS", "colour": self.found["colours"]["lora_aprs"], "path": ""}], [],
            [{"kind": "band", "label": "Meshtastic", "colour": self.found["colours"]["meshtastic"], "path": ""}], []])


if __name__ == "__main__":
    unittest.main()
