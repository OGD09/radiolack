"""Checks of what the interface says of the schedule (schedule.js): the
schedule message and the radios' pass as stream.js decodes them, the
engine's own message among them, a pass of the timeline matched with the
schedule's, its kind and its card, the minute's notice, the pass that
holds a receiver, its Follow stopped or not, the satellites received automatically as their settings
show them, the minimum elevation typed and the commands sent; and the
timeline's press that hands over its pass. Node.js runs a script that
imports the modules from the interface's folder, in UTC, and prints what
they give, as JSON. Skipped where Node.js is not installed."""

import json
import os
import shutil
import subprocess
import time
import unittest

from radiolack import schedule
from radiolack.schedule import Auto, plan, settled
from radiolack.server import WEB_DIR
from radiolack.sky import Tracker
from tests import satellite_sky
from tests.test_satellites_plugin import needs_sgp4
from tests.test_schedule import a_sky

NODE = shutil.which("node")
NOW_S = 1_800_000_000      # 2027-01-15T08:00:00Z

SCRIPT = """
const stream = await import(process.argv[1]);
const s = await import(process.argv[2]);
const v = await import(process.argv[3]);
const engine = JSON.parse(process.argv[4]);
const NOW = NOW_S;
const wire = (rise, fields) => ({ number: 7, name: 'Wx 1', radio: 1, rise_s: rise, set_s: rise + 840, takes_s: rise,
  highest_s: rise + 420, highest_deg: 54, rise_azimuth_deg: 40, set_azimuth_deg: 220, imaging: true,
  frequency_hz: null, record_audio: false, state: 'scheduled', why: null, added: false, noticed: false, ...fields });
const message = { type: 'schedule', notice_s: 60,
  auto: [{ number: 7, name: 'Wx 1', radio: 1, min_elevation_deg: 20, frequency_hz: null, record_audio: false,
           imaging: true, problem: null },
         { number: 9, name: null, radio: null, min_elevation_deg: 15, frequency_hz: 145800000, record_audio: true,
           imaging: false, problem: "it needs its orbital elements" },
         { number: 11, name: 'Wx 2', radio: 1, min_elevation_deg: 20, frequency_hz: 137100000, record_audio: false,
           imaging: true, problem: null },
         { number: 0, min_elevation_deg: 20 }, 'x'],
  passes: [wire(NOW + 58, { noticed: true }), wire(NOW + 6000, { state: 'skipped', why: 'skipped' }),
           wire(NOW + 12000, { state: 'unscheduled', why: 'below', highest_deg: 12 }),
           wire(NOW + 18000, { state: 'skipped', why: 'overlap' }),
           wire(NOW + 24000, { state: 'skipped', why: 'refused', refused: 'a plugin holds the receiver' }),
           wire(NOW + 30000, { added: true }), wire(NOW + 36000, { state: 'later' }),
           wire(NOW + 40000, { set_s: NOW + 39000 }), wire(NOW + 42000, { takes_s: null }),
           wire(NOW + 48000, { radio: 2, takes_s: NOW + 48300, added: true })] };
const schedule = stream.decodeSchedule(message);
const [notice, skipped, below, overlap, refused, added, second] = schedule.passes;
// The satellites' plugin's own pass of the first, its rise a few seconds off.
const own = { riseS: NOW + 70, riseAzimuthDeg: 41, highestS: NOW + 480, highestElevationDeg: 54.2, setS: NOW + 900,
  setAzimuthDeg: 219 };
const auto = s.autoOf(schedule, 7);
const card = (pass) => s.passCard('Wx 1', own, auto, pass, NOW);
const satellites = [{ number: 9, name: 'Voice', own: false, frequencies: [
  { direction: 'downlink', frequencyHz: 437800000, mode: 'FM', use: 'telemetry' },
  { direction: 'downlink', frequencyHz: 145800000, mode: 'FM', use: 'voice' },
  { direction: 'uplink', frequencyHz: 145990000, mode: 'FM', use: 'voice' },
  { direction: 'downlink', frequencyHz: 137100000, mode: 'OQPSK', use: 'lrpt' }] },
  { number: 11, name: 'Wx 2', own: false, frequencies: [
    { direction: 'downlink', frequencyHz: 137900000, mode: 'OQPSK', use: 'lrpt' },
    { direction: 'downlink', frequencyHz: 137100000, mode: 'OQPSK', use: 'lrpt' },
    { direction: 'downlink', frequencyHz: 435000000, mode: 'CW', use: 'beacon' }] }];
const radio = { id: 1, kind: 'rtl_sdr', device: '00000001', tuner: null, status: 'streaming', scan: null,
  recording: [] };
const radios = stream.decodeRadios({ type: 'radios', shown: 1, max: 4, radios: [
  { ...radio, pass: { number: 7, name: 'Wx 1', rise_s: NOW - 60, set_s: NOW + 780, by_hand: false } },
  { ...radio, id: 2, device: '00000002', pass: { number: 'x' } }] });
const blocks = [{ key: '7', pass: own, x0: 10, x1: 20, y0: 4, y1: 14, rowY0: 2, rowY1: 20 }];
console.log(JSON.stringify({
  empty: stream.NO_SCHEDULE,
  refusedMessage: [stream.decodeSchedule({ auto: [] }), stream.decodeSchedule({ auto: 1, passes: [], notice_s: 60 })],
  auto: schedule.auto,
  passes: schedule.passes.map((one) => [one.riseS - NOW, one.state, one.why, one.refused, one.added]),
  engine: stream.decodeSchedule(engine),
  radiosPass: radios ? radios.radios.map((one) => one.pass) : null,
  matched: [s.scheduledPass(schedule, 7, NOW + 70)?.riseS - NOW, s.scheduledPass(schedule, 7, NOW + 700),
    s.scheduledPass(schedule, 8, NOW + 70), s.scheduledPass(schedule, 7, null)],
  kinds: [notice, skipped, below, overlap, null].map(s.passKind),
  cards: [card(notice), card(skipped), card(below), card(overlap), card(refused), card(added), card(second),
    card({ ...overlap, setS: NOW - 1 }),
    card({ ...refused, setS: NOW - 1 }), card({ ...refused, why: 'receiver' }),
    ...[19.6, 19.97, 20.4].map((highestDeg) => card({ ...below, highestDeg })),
    s.passCard('Wx 1', own, { ...auto, minElevationDeg: 20.5 }, { ...below, highestDeg: 20.4 }, NOW),
    s.passCard('Wx 1', own, null, null, NOW), s.passCard('Wx 1', own, s.autoOf(schedule, 9), null, NOW),
    s.passCard('Wx 1', own, auto, { ...notice, setS: NOW - 1 }, NOW),
    s.passCard('Wx 1', { ...own, riseS: null, riseAzimuthDeg: null }, null, null, NOW)],
  noticed: [s.noticedPass(schedule, 1)?.riseS - NOW, s.noticedPass(schedule, 2), s.noticedPass(schedule, null)],
  noticeText: s.noticeText(notice, NOW),
  lateText: s.noticeText(notice, NOW + 90),
  bannerText: s.bannerText(notice, NOW),
  // Scheduled by hand though another pass holds the receiver at its rise.
  firstNoticed: s.noticedPass({ ...schedule, passes: [{ ...second, noticed: true, radio: 1 }, notice] }, 1)?.riseS - NOW,
  secondTexts: [s.noticeText(second, NOW + 48270), s.bannerText(second, NOW + 48270)],
  held: radios ? [s.heldText(radios.radios[0].pass), s.upText(radios.radios[0].pass, 1, true),
    s.upText(radios.radios[0].pass, 1, false), s.unfollowedText(radios.radios[0].pass, 1)] : null,
  rows: s.autoRows(schedule, satellites),
  elevations: ['20', ' 35.5° ', '20,5', '80', '81', '-1', '', 'x', '1e1'].map(s.readElevation),
  commands: [s.autoCommand(7, true, 2), s.autoCommand(7, false, 2), s.passCommand(notice, false),
    s.passCommand(below, true)],
  hit: [v.timelineBlockHit(blocks, 15, 8)?.key, v.timelineBlockHit(blocks, 30, 8), v.timelineHit(blocks, 22, 8)],
  passId: v.passId('7', own),
}));
""".replace("NOW_S", str(NOW_S))


def run(engine: dict) -> dict:
    done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "stream.js").as_uri(),
                           (WEB_DIR / "schedule.js").as_uri(), (WEB_DIR / "satelliteviews.js").as_uri(),
                           json.dumps(engine)], capture_output=True, text=True, timeout=60, check=True,
                          env={**os.environ, "TZ": "UTC"})
    return json.loads(done.stdout)


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class ScheduleViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = run({"type": "schedule", "auto": [], "passes": [], "notice_s": schedule.NOTICE_S})

    def test_the_schedule_message_decoded_its_malformed_entries_left_out(self):
        found = self.found
        self.assertEqual(found["empty"], {"auto": [], "passes": []})
        self.assertEqual(found["refusedMessage"], [None, None])
        self.assertEqual(found["auto"], [
            {"number": 7, "name": "Wx 1", "radio": 1, "minElevationDeg": 20, "frequencyHz": None,
             "recordAudio": False, "imaging": True, "problem": None},
            {"number": 9, "name": None, "radio": None, "minElevationDeg": 15, "frequencyHz": 145800000,
             "recordAudio": True, "imaging": False, "problem": "it needs its orbital elements"},
            {"number": 11, "name": "Wx 2", "radio": 1, "minElevationDeg": 20, "frequencyHz": 137100000,
             "recordAudio": False, "imaging": True, "problem": None}])
        self.assertEqual(found["passes"], [
            [58, "scheduled", None, None, False], [6000, "skipped", "skipped", None, False],
            [12000, "unscheduled", "below", None, False], [18000, "skipped", "overlap", None, False],
            [24000, "skipped", "refused", "a plugin holds the receiver", False],
            [30000, "scheduled", None, None, True], [48000, "scheduled", None, None, True]])

    def test_the_radios_pass_decoded(self):
        self.assertEqual(self.found["radiosPass"], [
            {"number": 7, "name": "Wx 1", "riseS": NOW_S - 60, "setS": NOW_S + 780, "byHand": False}, None])

    def test_a_pass_of_the_timeline_is_the_schedule_s_whose_rise_lies_within_ten_minutes(self):
        self.assertEqual(self.found["matched"], [58, None, None, None])

    def test_a_pass_s_kind_on_the_timeline(self):
        self.assertEqual(self.found["kinds"], ["scheduled", "skipped", "other", "skipped", "other"])

    def test_a_pass_s_card_says_what_will_happen_and_offers_skip_or_schedule(self):
        when = "08:01 to 08:15, max 54°, NE to SW"
        cards = [(card["title"], card["when"], card["words"], card["action"]) for card in self.found["cards"]]
        self.assertEqual(cards, [
            ("Wx 1", "08:00 to 08:14, max 54°, NE to SW", "Scheduled on Receiver 1: Meteor-M decodes it.", "skip"),
            ("Wx 1", "09:40 to 09:54, max 54°, NE to SW", "Skipped: the receiver stays as it is.", "schedule"),
            ("Wx 1", "11:20 to 11:34, max 12°, NE to SW", "Below the minimum elevation of 20°.", "schedule"),
            ("Wx 1", "13:00 to 13:14, max 54°, NE to SW", "Skipped: another pass holds Receiver 1 first.",
             "schedule"),
            ("Wx 1", "14:40 to 14:54, max 54°, NE to SW", "Skipped: a plugin holds the receiver.",
             "schedule"),
            ("Wx 1", "16:20 to 16:34, max 54°, NE to SW", "Scheduled by hand on Receiver 1: Meteor-M decodes it.",
             "skip"),
            # Scheduled by hand though another pass overlaps it, then one so overlapped that has set.
            ("Wx 1", "21:20 to 21:34, max 54°, NE to SW", "Scheduled by hand on Receiver 2, from 21:25, once the other "
             "pass has set: Meteor-M decodes it.", "skip"),
            ("Wx 1", "13:00 to 07:59, max 54°, NE to SW", "Skipped: another pass holds Receiver 1 first.", None),
            # Refused, then set; its receiver not there: scheduled by hand while it lasts.
            ("Wx 1", "14:40 to 07:59, max 54°, NE to SW", "Skipped: a plugin holds the receiver.", None),
            ("Wx 1", "14:40 to 14:54, max 54°, NE to SW", "Skipped: its receiver was not there at its rise.",
             "schedule"),
            # Below the minimum by less than a degree: never "max 20°" under a minimum of 20°.
            ("Wx 1", "11:20 to 11:34, max 19.6°, NE to SW", "Below the minimum elevation of 20°.", "schedule"),
            ("Wx 1", "11:20 to 11:34, max 19.9°, NE to SW", "Below the minimum elevation of 20°.", "schedule"),
            ("Wx 1", "11:20 to 11:34, max 20.4°, NE to SW", "Below the minimum elevation of 20°.", "schedule"),
            ("Wx 1", "11:20 to 11:34, max 20°, NE to SW", "Below the minimum elevation of 20.5°.", "schedule"),
            ("Wx 1", when, "Not received automatically: tick Auto on its row.", None),
            ("Wx 1", when, "Not scheduled: it needs its orbital elements.", None),
            # A pass that set: nothing left to change.
            ("Wx 1", "08:00 to 07:59, max 54°, NE to SW", "Scheduled on Receiver 1: Meteor-M decodes it.", None),
            ("Wx 1", "until 08:15, max 54°", "Not received automatically: tick Auto on its row.", None)])

    def test_the_minute_s_notice_on_the_receiver_that_the_pass_takes(self):
        found = self.found
        self.assertEqual(found["noticed"], [58, None, None])
        # By the engine's clock alone: on a device whose clock is ahead, still said, no longer than its seconds.
        self.assertEqual(found["lateText"], "Wx 1 takes Receiver 1 in 0 s, until 08:14")
        self.assertEqual(found["noticeText"], "Wx 1 takes Receiver 1 in 58 s, until 08:14")
        self.assertEqual(found["bannerText"], "Wx 1 rises in 58 s, NE, max 54°: Receiver 1 is taken until 08:14")

    def test_the_notice_of_a_pass_that_takes_the_receiver_once_another_has_set(self):
        self.assertEqual(self.found["firstNoticed"], 58)      # of two, the first to take the receiver
        self.assertEqual(self.found["secondTexts"], ["Wx 1 takes Receiver 2 in 30 s, until 21:34"] * 2)

    def test_the_pass_that_holds_a_receiver(self):
        self.assertEqual(self.found["held"], [
            "Wx 1's pass until 08:13", "Wx 1 is up: Meteor-M records it on Receiver 1 until 08:13",
            "Wx 1 is up: Follow takes its downlink on Receiver 1 until 08:13",
            "Follow stopped: Wx 1's pass holds Receiver 1 until 08:13"])

    def test_the_satellites_received_automatically_as_their_settings_show_them(self):
        self.assertEqual(self.found["rows"], [
            {"number": 9, "name": "Voice", "radio": None, "minElevationDeg": 15, "imaging": False,
             "downlinks": [{"frequencyHz": 145800000, "text": "Voice 145.800 FM"},
                           {"frequencyHz": 437800000, "text": "Telemetry 437.800 FM"}],
             "frequencyHz": 145800000, "recordAudio": True, "problem": "it needs its orbital elements"},
            {"number": 7, "name": "Wx 1", "radio": 1, "minElevationDeg": 20, "imaging": True, "downlinks": [],
             "frequencyHz": None, "recordAudio": False, "problem": ""},
            # An imaging satellite's: its LRPT ones alone, the one chosen.
            {"number": 11, "name": "Wx 2", "radio": 1, "minElevationDeg": 20, "imaging": True,
             "downlinks": [{"frequencyHz": 137900000, "text": "LRPT 137.900 OQPSK"},
                           {"frequencyHz": 137100000, "text": "LRPT 137.100 OQPSK"}],
             "frequencyHz": 137100000, "recordAudio": False, "problem": ""}])

    def test_a_minimum_elevation_typed(self):
        self.assertEqual(self.found["elevations"], [20, 35.5, 20.5, 80, None, None, None, None, None])

    def test_the_commands_sent(self):
        self.assertEqual(self.found["commands"], [
            {"auto": {"number": 7, "radio": 2}}, {"untick": 7},
            {"pass": {"number": 7, "rise_s": NOW_S + 58, "on": False}},
            {"pass": {"number": 7, "rise_s": NOW_S + 12000, "on": True}}])

    def test_a_press_on_the_timeline_hands_over_its_pass(self):
        self.assertEqual(self.found["hit"], ["7", None, "7"])
        self.assertEqual(self.found["passId"], f"7@{NOW_S + 480}")


@needs_sgp4
@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class EngineScheduleTest(unittest.TestCase):
    def test_the_engine_s_schedule_message_decodes_whole(self):
        highest_s = round(time.time()) + 3600
        auto = Auto(satellite_sky.NUMBER, "rtl_sdr:00000001")
        found, _ = plan([auto], a_sky(highest_s, weather=True), highest_s - 1800, Tracker())
        found = settled(found, {auto.number: auto}, {})
        message = {"type": "schedule", "notice_s": schedule.NOTICE_S,
                   "auto": [{"number": satellite_sky.NUMBER, "name": satellite_sky.WEATHER_NAME, "radio": 1,
                             "min_elevation_deg": 20.0, "frequency_hz": None, "record_audio": False,
                             "imaging": True, "problem": None}],
                   "passes": [each.describe(1, False) for each in found]}
        decoded = run(message)["engine"]
        self.assertEqual(len(decoded["passes"]), len(found))
        self.assertEqual([one["state"] for one in decoded["passes"]], [each.state for each in found])
        self.assertTrue(all(one["imaging"] and one["radio"] == 1 for one in decoded["passes"]))
