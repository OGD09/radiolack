"""Checks of Meteor-M's tab (meteortab.js), a typed module, without a
browser: Node.js runs a script that imports it from the interface's folder,
in UTC, and prints what its functions give, as JSON: the views' names,
what the plugin does from its live fields, the info line, the pass shown
and its view, the gallery's first item, a pass's caption and label, and the
name that Download gives a view against the engine's own
(recordings.image_name). Skipped where Node.js is not installed."""

import json
import os
import shutil
import subprocess
import unittest

from radiolack.plugins import meteor
from radiolack.recordings import image_label, image_name
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

STARTED_S = 1_766_135_520.4     # 2025-12-19 09:12:00.4 UTC
RISE_S = 1_766_142_720.0        # 2025-12-19 11:12:00 UTC

SCRIPT = """
const t = await import(process.argv[1]);
const v = await import(process.argv[2]);
const p = await import(process.argv[3]);
const STARTED = STARTED_S, RISE = RISE_S;
Date.now = () => 1000 * (STARTED + 3600);     // an hour after the passes' start, the same day
const pass = (number, fields = {}, more = {}) => ({ number, startedS: STARTED + 60 * number, label: 'N2-4', width: 1568,
  height: 1200, fields: { satellite: 'Meteor-M N2-4', mode: '72k', channels: [1, 2, 3], lines: 1200, lines_lost: 0,
    complete: true, elevation_deg: 61.4, ...fields }, bytes: 1000, saved: false,
  views: ['colour', 'ch1', 'ch2', 'ch3'], viewsBytes: [1000, 300, 300, 300], ...more });
const passes = [pass(3), pass(2), pass(1)];
const recording = { state: 'recording', satellite: 'Meteor-M N2-4', recorded_s: 372.4, line_db: 21.36, locked: true,
  level_db: -31, elevation_deg: 40.6, short: null, queued: 0, next: null };
const decoding = { state: 'decoding', decoding: { satellite: 'Meteor-M N2-3', progress: 0.4672 }, queued: 1,
  next: { satellite: 'Meteor-M N2-4', rise_s: RISE } };
const waiting = { state: 'decoding', queued: 0, next: { satellite: 'Meteor-M N2-4', rise_s: RISE } };
const reading = { state: 'reading', recorded_s: 64.2, line_db: 3, locked: false, level_db: -40 };
const doing = (fields) => t.activity(fields);
const kinds = (shown) => shown.kind === 'none' ? 'none' : `${shown.kind}:${shown.image.number}`;
console.log(JSON.stringify({
  labels: ['colour', 'infrared', 'ch1', 'ch5', 'other'].map((view) => [t.viewLabel(view), t.viewWords(view)]),
  short: [t.shortName('Meteor-M N2-4'), t.shortName('Test weather satellite')],
  activity: [recording, { ...recording, locked: false, line_db: 'x', elevation_deg: null, short: 'the disk is full',
    decoding: { satellite: 'Meteor-M N2-3', progress: 1.5 } }, decoding, waiting, reading, {},
  { state: 'recording' }, { decoding: 'x' }].map(doing),
  info: [recording, { ...recording, locked: false, short: 'the disk is full' }, decoding, waiting, reading, {}]
    .map((fields) => t.activityInfo(doing(fields), fields)),
  passInfo: [t.passInfo(pass(1), null), t.passInfo(pass(1, { lines_lost: 150, complete: false, elevation_deg: null,
    channels: [4, 5] }, { saved: true }), 'the disk is full'), t.passInfo(pass(1, { satellite: 3, mode: null,
    channels: 'x', lines: null }), null), t.passInfo(pass(1, { placed: false,
    unplaced: "its satellite's orbital elements are not known" }), null),
  t.passInfo(pass(1, { placed: true, elements_days: 14 }), null)],
  notes: [recording, decoding, waiting, reading, {}].map((fields) => t.viewerNote(doing(fields), fields)),
  pending: [recording, decoding, waiting, reading, {}].map((fields) => t.pendingItem(doing(fields), fields)),
  shown: [t.shownPass(2, doing(recording), passes), t.shownPass(null, doing(recording), passes),
    t.shownPass(null, null, passes), t.shownPass(9, null, passes), t.shownPass(null, null, [])].map(kinds),
  views: [t.passView(pass(1), null), t.passView(pass(1), 'ch2'), t.passView(pass(1), 'ch6'),
    t.passView(pass(1, {}, { views: [], viewsBytes: [] }), 'ch2')],
  back: [t.backLabel(t.shownPass(2, doing(recording), passes), doing(recording), passes),
    t.backLabel(t.shownPass(2, doing(decoding), passes), doing(decoding), passes),
    t.backLabel(t.shownPass(2, doing(reading), passes), doing(reading), passes),
    t.backLabel(t.shownPass(2, null, passes), null, passes), t.backLabel(t.shownPass(3, null, passes), null, passes),
    t.backLabel(t.shownPass(null, null, passes), null, passes)],
  captions: [t.passCaption(pass(1)), t.passCaption(pass(1, { complete: false, elevation_deg: 'x' }, { saved: true }))],
  shownLabels: [t.shownLabel(pass(1), 'ch2'), t.shownLabel(pass(1), 'colour'), t.shownLabel(pass(1), '')],
  times: [0, 11 * 3600, 16 * 3600, -10 * 3600, 20 * 86400, -360 * 86400].map((after) => [false, true]
    .map((withYear) => t.passTime(STARTED, STARTED + after, withYear))),
  stopped: [t.TOO_LONG, t.activityInfo(doing({ ...reading, short: t.TOO_LONG }), {}),
    t.activityInfo(doing({ ...reading, short: 'the disk is full' }), {}),
    t.passInfo(pass(1, { short: t.TOO_LONG }), null), t.passInfo(pass(1, { short: 'the disk is full' }), null)],
  next: [t.nextPass(waiting, RISE - 1), t.nextPass(waiting, RISE), t.activityInfo(null, { next: { satellite: 'N', rise_s: 5 } })],
  later: [t.passInfo(pass(1), null, STARTED + 86400)[1].text, t.passCaption(pass(1), STARTED + 20 * 86400).time,
    t.shownLabel(pass(1), 'colour', STARTED + 20 * 86400)],
  names: ['colour', 'ch1', ''].map((view) => v.imageName('meteor', pass(0), view)),
  plugins: t.PASSES_PLUGINS,
  lines: [t.LINES_SETTING, v.lineThickness(1), v.lineThickness(0.5), v.lineThickness(0.3), v.lineThickness(0.01),
    v.lineThickness(0), v.lineThickness(2)],
  points: Array.from(v.linePoints(new Uint8ClampedArray([0, 0, 0, 255, 255, 255, 255, 255, 128, 128, 128, 255,
    127, 127, 127, 255]))),
  painted: Array.from(v.paintedLines(3, 3, new Int32Array([4]), 2)),
  amber: p.channels(p.SCREEN.amber),
}));
"""


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class MeteorTabTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        script = SCRIPT.replace("STARTED_S", repr(STARTED_S)).replace("RISE_S", repr(RISE_S))
        done = subprocess.run([NODE, "--input-type=module", "-e", script, (WEB_DIR / "meteortab.js").as_uri(),
                               (WEB_DIR / "imagesview.js").as_uri(), (WEB_DIR / "palette.js").as_uri()], capture_output=True, text=True, timeout=60,
                              check=True, env={**os.environ, "TZ": "UTC"})
        cls.found = json.loads(done.stdout)

    def test_the_views_names(self):
        self.assertEqual(self.found["labels"], [["Colour", "Colour"], ["Infrared", "Infrared"], ["1", "Channel 1"],
                                                ["5", "Channel 5"], ["other", "other"]])
        self.assertEqual(self.found["short"], ["N2-4", "Test weather satellite"])
        self.assertEqual(self.found["plugins"], ["meteor"])

    def test_what_the_plugin_does(self):
        recording, stopped, decoding, waiting, reading, nothing, bare, malformed = self.found["activity"]
        self.assertEqual(recording, {"kind": "recording", "satellite": "Meteor-M N2-4", "recordedS": 372.4,
                                     "locked": True, "lineDb": 21.36, "elevationDeg": 40.6, "short": None,
                                     "decoding": None})
        # Values that are not numbers left out; a decoding under way beside the recording, its progress bounded.
        self.assertEqual((stopped["locked"], stopped["lineDb"], stopped["elevationDeg"], stopped["short"],
                          stopped["decoding"]),
                         (False, None, None, "the disk is full", {"satellite": "Meteor-M N2-3", "progress": 1}))
        self.assertEqual(decoding, {"kind": "decoding", "satellite": "Meteor-M N2-3", "progress": 0.4672, "queued": 1})
        self.assertEqual(reading, {"kind": "reading", "recordedS": 64.2, "short": None})
        self.assertEqual([waiting, nothing, malformed], [None, None, None])
        self.assertEqual(bare, {"kind": "recording", "satellite": "a pass", "recordedS": 0, "locked": False,
                                "lineDb": None, "elevationDeg": None, "short": None, "decoding": None})

    def test_the_info_line_while_it_works(self):
        recording, unlocked, decoding, waiting, reading, nothing = self.found["info"]
        self.assertEqual(recording, [
            {"text": "Recording Meteor-M N2-4", "strong": True}, {"text": "locked", "warn": False},
            {"text": "line 21.4 dB"}, {"text": "elevation 41°"}, {"text": "6 min 12 s recorded"},
            {"text": "decoded after the set"}])
        self.assertEqual(unlocked[1], {"text": "not locked", "warn": True})
        self.assertEqual(unlocked[-1], {"text": "stopped short: the disk is full", "warn": True})
        self.assertEqual(decoding, [{"text": "Decoding Meteor-M N2-3", "strong": True}, {"text": "46%"},
                                    {"text": "1 more waiting"}])
        self.assertEqual(waiting, [{"text": "Next pass: Meteor-M N2-4 at 11:12 UTC", "strong": True}])
        self.assertEqual(reading, [{"text": "Reading the recording", "strong": True}, {"text": "1 min 04 s read"},
                                   {"text": "decoded once read whole"}])
        self.assertEqual(nothing, [{"text": "Waiting for a pass", "strong": True}])

    def test_the_info_line_of_a_pass(self):
        whole, cut, odd, unplaced, rough = self.found["passInfo"]
        self.assertEqual([part["text"] for part in whole], [
            "Meteor-M N2-4", "pass of 09:13 UTC", "max 61°", "72k", "channels 1, 2, 3", "1,200 lines"])
        self.assertEqual(cut[2:], [
            {"text": "72k"}, {"text": "channels 4, 5"}, {"text": "1,200 lines"}, {"text": "13% lost", "warn": True},
            {"text": "Saved"}, {"text": "Not saved: the disk is full", "warn": True}])
        # Fields the engine did not send left out, the label standing for the satellite.
        self.assertEqual([part["text"] for part in odd], ["N2-4", "pass of 09:13 UTC", "max 61°"])
        self.assertEqual(unplaced[-1], {"text": "Not placed: its satellite's orbital elements are not known"})
        self.assertEqual(rough[-1], {"text": "Placed roughly: orbital elements 14 days away", "warn": True})

    def test_what_was_kept_of_a_channel_stopped_short(self):
        too_long, reading, disk, passed, on_disk = self.found["stopped"]
        self.assertEqual(too_long, meteor.TOO_LONG)
        self.assertEqual(reading[-1], {"text": "only its first 20 minutes are kept", "warn": True})
        self.assertEqual(disk[-1], {"text": "stopped short: the disk is full", "warn": True})
        self.assertEqual(passed[-1], {"text": "Only the first 20 minutes decoded", "warn": True})
        self.assertEqual(on_disk[-1], {"text": "Stopped short: the disk is full", "warn": True})

    def test_the_large_view_while_it_shows_no_pass(self):
        self.assertEqual(self.found["notes"], [
            "Recording Meteor-M N2-4: its image is decoded after the set.", "Decoding Meteor-M N2-3, 46%.",
            "Next pass: Meteor-M N2-4 at 11:12 UTC.", "Reading the recording: its image is decoded once read whole.",
            "No pass yet."])

    def test_the_gallery_s_first_item(self):
        recording, decoding, waiting, reading, nothing = self.found["pending"]
        self.assertEqual(recording, {"title": "Recording", "tag": "recording", "next": False, "progress": None,
                                     "label": "N2-4"})
        self.assertEqual(decoding, {"title": "Decoding 46%", "tag": "", "next": False, "progress": 0.4672,
                                    "label": "N2-3"})
        self.assertEqual(waiting, {"title": "Next: 11:12", "tag": "next", "next": True, "progress": None,
                                   "label": "N2-4"})
        self.assertEqual(reading["title"], "Reading")
        self.assertIsNone(nothing)

    def test_the_pass_shown_and_its_view(self):
        # The pass chosen while the gallery keeps it; else none while a pass is recorded or decoded; else the latest.
        self.assertEqual(self.found["shown"], ["chosen:2", "none", "latest:3", "latest:3", "none"])
        # The view chosen where the pass has it, else its composite; none for an image of one view.
        self.assertEqual(self.found["views"], ["colour", "ch2", "colour", ""])
        # The button that brings back what the plugin does, or the latest pass, from a pass chosen.
        self.assertEqual(self.found["back"], ["Recording", "Decoding", "Reading", "Latest", "", ""])

    def test_captions_and_labels(self):
        self.assertEqual(self.found["captions"], [
            {"time": "09:13", "label": "N2-4", "max": "61°", "incomplete": False, "saved": False},
            {"time": "09:13", "label": "N2-4", "max": "", "incomplete": True, "saved": True}])
        self.assertEqual(self.found["shownLabels"], ["Meteor-M N2-4 · 09:13 UTC · Channel 2",
                                                     "Meteor-M N2-4 · 09:13 UTC · Colour", "Meteor-M N2-4 · 09:13 UTC"])

    def test_a_next_pass_gone_by_is_no_longer_named(self):
        self.assertEqual(self.found["next"], [{"satellite": "Meteor-M N2-4", "time": "11:12"}, None,
                                              [{"text": "Waiting for a pass", "strong": True}]])

    def test_a_pass_of_another_day_says_which(self):
        # The same day, the time alone, whichever the hour; else the day, and the year where there is room for it.
        self.assertEqual(self.found["times"], [
            ["09:12", "09:12"], ["09:12", "09:12"], ["19 Dec 09:12", "19 Dec 09:12"], ["19 Dec 09:12", "19 Dec 09:12"],
            ["19 Dec 09:12", "19 Dec 2025 09:12"], ["19 Dec 09:12", "19 Dec 2025 09:12"]])
        self.assertEqual(self.found["later"], ["pass of 19 Dec 09:13 UTC", "19 Dec 09:13",
                                               "Meteor-M N2-4 · 19 Dec 2025 09:13 UTC · Colour"])

    def test_download_gives_each_view_the_name_that_save_writes(self):
        label = image_label("N2-4")
        self.assertEqual(self.found["names"], [image_name(STARTED_S, "meteor", label, view="colour"),
                                               image_name(STARTED_S, "meteor", label, view="ch1"),
                                               image_name(STARTED_S, "meteor", label)])
        self.assertEqual(self.found["names"][1], "2025-12-19_09-12-00Z_meteor_n24-ch1.png")


    def test_the_coastlines_and_borders(self):
        self.assertEqual(self.found["lines"], [meteor.LINES.key, 1, 2, 4, 6, 1, 1])
        # The overlay's pixels brighter than half, painted in the saved composite's colour, a pixel widened.
        self.assertEqual(self.found["points"], [1, 2])
        self.assertEqual(tuple(self.found["amber"]), meteor.LINES_RGB)
        painted = self.found["painted"]
        drawn = [index // 4 for index in range(0, len(painted), 4) if painted[index + 3]]
        self.assertEqual(drawn, [4, 5, 7, 8])         # the centre pixel, widened right and down
        self.assertEqual(painted[16:20], [*meteor.LINES_RGB, 255])


if __name__ == "__main__":
    unittest.main()
