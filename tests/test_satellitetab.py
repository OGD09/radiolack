"""Checks of what the satellites' tab, Follow's chip and the status line
say (satellitetab.js), and of the follow state, the satellites message and
an import's outcome as stream.js decodes them, typed modules without a
browser. Node.js runs a script that imports them from the interface's
folder, in UTC, and prints what they give, as JSON. Skipped where Node.js
is not installed; GitHub's runners and the type check's job have it."""

import json
import os
import shutil
import subprocess
import unittest

from radiolack.server import WEB_DIR
from radiolack.sky import DOWNLINK_USES

NODE = shutil.which("node")
NOW_S = 1_800_000_000      # 2027-01-15T08:00:00Z

SCRIPT = """
const t = await import(process.argv[1]);
const s = await import(process.argv[2]);
const NOW = NOW_S;
const entity = (key, fields) => ({ key, firstS: NOW - 5, lastS: NOW, news: 3, fields: { name: `Sat ${key}`,
  downlinks: [], followable: false, notice: false, up: false, ...fields } });
const up = entity('25544', { name: 'ISS', up: true, azimuth_deg: 245.4, elevation_deg: 31.2, rise_s: NOW - 120,
  set_s: NOW + 360, highest_elevation_deg: 52.4, followable: true, elements_s: NOW - 2 * 86400,
  downlinks: [{ frequency_hz: 437800000, mode: 'NFM', use: 'repeater', doppler_hz: 6460 },
    { frequency_hz: 145800000, mode: 'NFM', use: 'voice', doppler_hz: 2150 }] });
const noticed = entity('27607', { name: 'SO-50', rise_s: NOW + 270, rise_azimuth_deg: 318, set_s: NOW + 900,
  highest_elevation_deg: 34.6, notice: true, followable: true, elements_s: NOW - 3600,
  downlinks: [{ frequency_hz: 436795000, mode: 'NFM', use: 'repeater', doppler_hz: -8120 }] });
const later = entity('61781', { rise_s: NOW + 7500, set_s: NOW + 8100, highest_elevation_deg: 12,
  downlinks: [{ frequency_hz: 435640000, mode: 'USB', use: 'voice', doppler_hz: 0 }] });
const none = entity('101101', {});
const entities = [none, later, noticed, up];
const following = { ...s.NO_FOLLOW, number: 25544, name: 'ISS', frequencyHz: 437800000, mode: 'NFM',
  dopplerHz: -6460, offsetHz: 600, setS: NOW + 360 };
const iss = [['repeater', 437800000], ['aprs', 437825000], ['sstv', 437550000], ['voice', 145800000]]
  .map(([use, hz]) => ({ frequencyHz: hz, mode: 'NFM', use, dopplerHz: 0 }));
const picks = new Map([[25544, 437800000]]);
const listed = (number, epochS) => ({ number, name: `N${number}`, own: false, shipped: true, frequencies: [],
  elements: epochS === null ? null : { epochS, source: 'file' } });
console.log(JSON.stringify({
  rows: t.satelliteRows(entities, new Map(), s.NO_FOLLOW, NOW),
  stopped: t.satelliteRows(entities, new Map(), s.NO_FOLLOW, NOW, false).map((row) => row.follow),
  followed: t.satelliteRows(entities, new Map([[25544, 145800000]]), following, NOW)
    .filter((row) => row.number === 25544),
  // A weather satellite up, its LRPT its one downlink: Follow greyed, saying why; beside a voice downlink,
  // Follow waits as for any other satellite.
  lrpt: [[{ frequency_hz: 137900000, mode: 'OQPSK', use: 'lrpt', doppler_hz: 0 }],
    [{ frequency_hz: 137900000, mode: 'OQPSK', use: 'lrpt', doppler_hz: 0 },
      { frequency_hz: 145800000, mode: 'NFM', use: 'voice', doppler_hz: 0 }]]
    .map((downlinks) => t.satelliteRows([entity('57166', { up: true, downlinks })], new Map(), s.NO_FOLLOW, NOW)[0])
    .map((row) => [row.follow, row.followTitle]),
  titles: [t.FOLLOW_WAITS, t.FOLLOW_LRPT],
  picked: t.satelliteRows(entities, picks, s.NO_FOLLOW, NOW).filter((row) => row.number === 25544)
    .map((row) => [row.downlink, row.downlinkHz, row.doppler]),
  chosen: [[null, null], [437550000, null], [437550000, 437825000], [145000000, null]]
    .map(([picked, followed]) => t.chosenDownlink(iss, picked, followed)?.frequencyHz),
  byUse: t.byUse([...iss, { frequencyHz: 1, mode: 'CW', use: 'other', dopplerHz: 0 },
    { frequencyHz: 437900000, mode: 'NFM', use: 'repeater', dopplerHz: 0 }]).map((one) => one.frequencyHz),
  none: t.chosenDownlink([], 145800000, null),
  uses: t.DOWNLINK_USES,
  texts: [t.downlinkText(iss[1]), t.downlinkText({ ...iss[0], use: 'other', mode: 'USB' })],
  read: ['25544:437550000 7530:145960000 25544:145800000 x:1 12:3:4  99:1e9', null, 12]
    .map((text) => [...t.readDownlinkPicks(text)]),
  written: [t.withDownlinkPick('7530:145960000', 25544, 437550000),
    t.withDownlinkPick('25544:437550000 7530:145960000', 25544, null),
    t.withDownlinkPick('7530:145960000 25544:437550000', 25544, 437800000.4),
    t.withDownlinkPick(Array.from({ length: 8 }, (_, i) => `${100000 + i}:1234567890`).join(' '), 25544, 145800000),
    t.writeDownlinkPicks(new Map([[1, 2]]))],
  head: [t.headText([listed(1, NOW - 86400), listed(2, NOW - 10 * 86400), listed(3, null)], entities, NOW),
    t.headText(null, [up], NOW), t.headText([listed(1, NOW - 600)], [], NOW)],
  notice: [t.noticeOf(entities, s.NO_FOLLOW, NOW), t.noticeOf(entities, following, NOW),
    t.noticeOf([up], s.NO_FOLLOW, NOW)],
  chip: [t.chipText(following), t.chipText({ ...following, offsetHz: 0, dopplerHz: 3 }), t.chipText(s.NO_FOLLOW)],
  status: [t.followStatus(following), t.followStatus({ ...following, setS: null }), t.followStatus(s.NO_FOLLOW)],
  ended: ['stopped', 'set', 'plugin', 'satellite', 'receiver', 'tuned', 'scan', null].map(t.endedText),
  steps: [t.offsetStep('NFM', null), t.offsetStep('USB', null), t.offsetStep('CW', null), t.offsetStep('NFM', 500)],
  clamped: [t.clampOffset(60000), t.clampOffset(-60000), t.clampOffset(123.4)],
  durations: [0, 45, 270, 599, 600, 3599, 7500].map(t.durationText),
  ages: [30, 600, 7200, 86400, 9 * 86400].map(t.ageText),
  elementsAges: [-3600, -1, 0, 600].map(t.elementsAgeText),
  points: [0, 22, 23, 318, 359, -45].map(t.compassPoint),
  signed: [2150, -600, 0, 4].map(t.signedKhz),
  follow: [{ type: 'follow', number: 25544, name: 'ISS', frequency_hz: 145800000, mode: 'NFM', doppler_hz: -2150,
    offset_hz: 0, set_s: 1796567890.5, ended: null }, { type: 'follow', number: null, ended: 'set' },
  { type: 'follow', number: null, ended: 'other' }, { type: 'follow', number: 25544, name: 'ISS',
    frequency_hz: 145800000, mode: 'NFM', doppler_hz: '1', offset_hz: 0 }, { type: 'follow', number: 0 }]
    .map((message) => s.decodeFollow(message)),
  satellites: [{ type: 'satellites', celestrak: true, celestrak_s: 1796500000, celestrak_problem: 'CelesTrak answered 403',
    satellites: [{ number: 25544, name: 'ISS', own: false, shipped: true, frequencies: [
      { frequency_hz: 145800000, direction: 'downlink', mode: 'NFM', use: 'voice', tone_hz: null, path: null },
      { frequency_hz: 145825000, direction: 'uplink', mode: 'NFM', use: 'aprs', tone_hz: null, path: 'ARISS' },
      { frequency_hz: 0, direction: 'downlink', mode: 'NFM', use: 'voice' }],
      elements: { epoch: '2026-12-08T11:56:35.123456Z', source: 'celestrak' } },
    { number: 90001, name: 'Mine', own: true, shipped: false, frequencies: [], elements: null },
    { number: 'x', name: 'Bad', frequencies: [] }] },
  { type: 'satellites', celestrak: false, satellites: [] }, { type: 'satellites', satellites: [] }]
    .map((message) => s.decodeSatellites(message)),
  imported: [{ imported: 3, unlisted: 120, older: 0, invalid: 1 }, { imported: -1, unlisted: 0, older: 0, invalid: 0 },
    { imported: 0, unlisted: 0, older: 0, ahead: 2, invalid: 0 },
    { imported: 0, unlisted: 0, older: 0, ahead: -1, invalid: 0 }]
    .map((message) => s.decodeElementsImport({ type: 'satellite_elements', ...message })),
}));
""".replace("NOW_S", str(NOW_S))


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class SatelliteTabTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "satellitetab.js").as_uri(),
                               (WEB_DIR / "stream.js").as_uri()], capture_output=True, text=True, timeout=60,
                              check=True, env={**os.environ, "TZ": "UTC"})
        cls.found = json.loads(done.stdout)

    def test_the_rows_put_the_satellites_up_first_then_by_their_rise(self):
        rows = self.found["rows"]
        self.assertEqual([row["name"] for row in rows], ["ISS", "SO-50", "Sat 61781", "Sat 101101"])
        iss, so50, later, none = rows
        self.assertEqual(iss, {"key": "25544", "number": 25544, "name": "ISS", "up": True, "when": "up, sets 08:06",
                               "until": "", "highest": "52°", "look": "245° 31°",
                               "downlink": "Voice 145.800 NFM", "downlinkHz": 145800000,
                               "downlinks": [{"frequencyHz": 145800000, "text": "Voice 145.800 NFM"},
                                             {"frequencyHz": 437800000, "text": "Repeater 437.800 NFM"}],
                               "doppler": "+2.15 kHz", "follow": "follow", "followTitle": ""})
        self.assertEqual((so50["when"], so50["until"], so50["look"], so50["doppler"], so50["follow"]),
                         ("08:04", "in 4 min 30 s", "", "", "follow"))
        self.assertEqual((later["when"], later["until"], later["downlink"], later["follow"]),
                         ("10:05", "in 2 h 05", "Voice 435.640 USB", "off"))
        self.assertEqual((so50["downlink"], so50["downlinks"], later["downlinks"]), ("Repeater 436.795 NFM", [], []))
        self.assertEqual((none["when"], none["highest"], none["downlink"], none["downlinkHz"], none["follow"]),
                         ("", "", "", None, "off"))

    def test_follow_s_tooltip_says_why_it_is_greyed(self):
        waits, lrpt = self.found["titles"]
        self.assertEqual(waits, "While the satellite is up, or within five minutes of its rise")
        self.assertEqual(lrpt, "Meteor-M decodes its LRPT downlink: Follow takes none")
        rows = {row["name"]: row for row in self.found["rows"]}
        self.assertEqual(rows["Sat 61781"]["followTitle"], waits)
        self.assertEqual(rows["SO-50"]["followTitle"], "")
        # The engine leaves LRPT out of what Follow takes (sky.followable), whatever the satellite's look.
        self.assertEqual(self.found["lrpt"], [["off", lrpt], ["off", waits]])

    def test_follow_waits_for_the_plugin_to_run(self):
        self.assertEqual(self.found["stopped"], ["off", "off", "off", "off"])

    def test_the_satellite_followed_shows_its_downlink_and_following(self):
        [row] = self.found["followed"]
        # The downlink followed, whatever the one chosen for its next Follow.
        self.assertEqual((row["downlink"], row["downlinkHz"], row["doppler"], row["follow"]),
                         ("Repeater 437.800 NFM", 437800000, "+6.46 kHz", "following"))

    def test_follow_takes_the_downlink_chosen_or_the_first_by_its_use(self):
        self.assertEqual(self.found["picked"], [["Repeater 437.800 NFM", 437800000, "+6.46 kHz"]])
        # By default voice first, whatever the file's order; the one chosen while listed; the one followed first.
        self.assertEqual(self.found["chosen"], [145800000, 437550000, 437825000, 145800000])
        self.assertEqual(self.found["byUse"], [145800000, 437800000, 437900000, 437825000, 437550000, 1])
        self.assertIsNone(self.found["none"])
        self.assertEqual(self.found["uses"], list(DOWNLINK_USES))       # the engine's default agrees
        self.assertEqual(self.found["texts"], ["APRS 437.825 NFM", "437.800 USB"])

    def test_the_downlinks_chosen_as_a_preference_s_text(self):
        self.assertEqual(self.found["read"], [[[25544, 437550000], [7530, 145960000]], [], []])
        written = self.found["written"]
        self.assertEqual(written[:3], ["25544:437550000 7530:145960000", "7530:145960000",
                                       "25544:437800000 7530:145960000"])
        # The latest first, the oldest left out beyond a preference's 100 characters.
        self.assertEqual(written[3].split(" "), ["25544:145800000"]
                         + [f"{100000 + i}:1234567890" for i in range(4)])
        self.assertLessEqual(len(written[3]), 100)
        self.assertEqual(written[4], "1:2")

    def test_the_line_above_the_table(self):
        self.assertEqual(self.found["head"], [
            "3 satellites, 1 up, 1 without elements, oldest elements 10 days old, worth replacing",
            "1 satellite, 1 up, elements 2 days old", "1 satellite, 0 up, elements 10 min old"])

    def test_the_notice_names_the_rise_while_none_is_followed(self):
        self.assertEqual(self.found["notice"], [
            {"number": 27607, "name": "SO-50", "text": "SO-50 rises in 4 min 30 s, NW, max 35°"}, None, None])

    def test_follow_s_chip_status_and_endings(self):
        self.assertEqual(self.found["chip"], ["Doppler −6.46 kHz, offset +0.60 kHz", "Doppler 0.00 kHz", ""])
        self.assertEqual(self.found["status"], ["Following ISS until it sets at 08:06", "Following ISS", ""])
        self.assertEqual(self.found["ended"], [
            "", "Follow ended: the pass set", "Follow ended: the satellites' plugin stopped",
            "Follow ended: the satellite, its downlink, its elements or the antenna's position changed",
            "Follow ended: the receiver moved", "Follow ended: the VFO was tuned", "Follow ended: a scan started", ""])

    def test_the_offset_s_step_and_bounds(self):
        self.assertEqual(self.found["steps"], [100, 10, 10, 500])
        self.assertEqual(self.found["clamped"], [50000, -50000, 123])

    def test_times_ages_points_and_signs(self):
        self.assertEqual(self.found["durations"],
                         ["0 s", "45 s", "4 min 30 s", "9 min 59 s", "10 min", "59 min", "2 h 05"])
        self.assertEqual(self.found["ages"], ["1 min", "10 min", "2 h", "1 day", "9 days"])
        self.assertEqual(self.found["elementsAges"], ["dated ahead", "dated ahead", "1 min old", "10 min old"])
        self.assertEqual(self.found["points"], ["N", "N", "NE", "NW", "N", "NW"])
        self.assertEqual(self.found["signed"], ["+2.15", "−0.60", "0.00", "0.00"])

    def test_decodes_the_follow_state(self):
        running, ended, unknown, malformed, bad = self.found["follow"]
        self.assertEqual(running, {"number": 25544, "name": "ISS", "frequencyHz": 145800000, "mode": "NFM",
                                   "dopplerHz": -2150, "offsetHz": 0, "setS": 1796567890.5, "ended": None})
        self.assertEqual((ended["number"], ended["ended"]), (None, "set"))
        self.assertEqual((unknown["number"], unknown["ended"]), (None, None))
        self.assertEqual((malformed, bad), (None, None))

    def test_decodes_the_satellites_and_an_import_s_outcome(self):
        state, empty, malformed = self.found["satellites"]
        self.assertEqual((state["celestrak"], state["celestrakS"], state["celestrakProblem"]),
                         (True, 1796500000, "CelesTrak answered 403"))
        iss, mine = state["satellites"]
        self.assertEqual(iss["frequencies"], [
            {"frequencyHz": 145800000, "direction": "downlink", "mode": "NFM", "use": "voice", "toneHz": None,
             "path": None},
            {"frequencyHz": 145825000, "direction": "uplink", "mode": "NFM", "use": "aprs", "toneHz": None,
             "path": "ARISS"}])
        self.assertEqual(iss["elements"], {"epochS": 1796730995.123, "source": "celestrak"})
        self.assertEqual((mine["own"], mine["shipped"], mine["elements"]), (True, False, None))
        self.assertEqual(empty, {"celestrak": False, "celestrakS": None, "celestrakProblem": None, "satellites": []})
        self.assertIsNone(malformed)
        self.assertEqual(self.found["imported"], [
            {"imported": 3, "unlisted": 120, "older": 0, "ahead": 0, "invalid": 1}, None,
            {"imported": 0, "unlisted": 0, "older": 0, "ahead": 2, "invalid": 0}, None])


if __name__ == "__main__":
    unittest.main()
