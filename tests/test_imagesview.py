"""Checks of a plugin's images in its tab (imagesview.js), SSTV's, a typed
module, without a browser: Node.js runs a script that imports it from the
interface's folder and prints what its functions give, as JSON: the image
being received from its rows, the image that the large view shows, the
info line, the captions, the name that Download gives against the engine's
own (recordings.image_name), the tuning indicator and the PNG files asked
for. Skipped where Node.js is not installed."""

import json
import shutil
import subprocess
import unittest

from radiolack.recordings import image_label, image_name
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

STARTED_S = 1_765_461_045.75    # 2025-12-11 13:50:45.75 UTC
LABELS = ["Robot 36", "PD 120", "Scottie DX", "Wraase SC-2 180", "MMSSTV MP115", "Martin 1 / ünïcode", "+++",
          "A" * 40]

SCRIPT = """
const v = await import(process.argv[1]);
const STARTED = STARTED_S;
const LABELS = LABELS_JSON;
const rows = (fields) => ({ key: 'a', startedS: 5, label: 'Robot 36', width: 2, height: 3, rows: 1, firstRow: 0,
  fields: { line: 1 }, pixels: new Uint8Array([1, 2, 3, 4, 5, 6]), ...fields });
const first = v.receive(null, rows({}));
const firstRgba = Array.from(first.rgba);
const second = v.receive(first, rows({ rows: 3, firstRow: 1, label: 'Robot 36', fields: { line: 3 },
  pixels: new Uint8Array([7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]) }));
const other = v.receive(second, rows({ key: 'b' }));
const chart = v.receive(null, rows({ key: 'c', grey: true, pixels: new Uint8Array([9, 8]) }));
const grown = v.receive(chart, rows({ key: 'c', grey: true, height: 5, rows: 2, firstRow: 1,
  pixels: new Uint8Array([7, 6]) }));
const image = (number, fields = {}) => ({ number, startedS: STARTED + number, label: 'Robot 36', width: 320,
  height: 240, fields: { found: 'VIS', complete: true, ...fields }, bytes: 1000, saved: false });
const images = [image(3), image(2), image(1)];
const live = { key: 'k', startedS: STARTED, label: 'Martin 1', width: 320, height: 256, rows: 40,
  fields: { found: 'sync', line: 20, lines: 128, left_s: 65.4, tuning_hz: -42.6, clock_error: 0.0004 },
  rgba: new Uint8ClampedArray(4) };
const kinds = (shown) => shown.kind === 'none' ? 'none' : `${shown.kind}:${shown.image.number ?? shown.image.key}`;
console.log(JSON.stringify({
  received: { first: firstRgba, second: Array.from(second.rgba), same: second === first, rows: second.rows,
    fields: second.fields, other: [other !== second, other.key, other.rows, Array.from(other.rgba.slice(0, 8))],
    grown: [grown.height, grown.rows, Array.from(grown.rgba.slice(0, 20)), grown.rgba.length],
    none: v.receive(second, null) },
  kept: [v.keepChosen(2, images), v.keepChosen(9, images), v.keepChosen(null, images)],
  shown: [v.shownImage(2, live, images), v.shownImage(null, live, images), v.shownImage(null, null, images),
    v.shownImage(9, null, images), v.shownImage(null, null, [])].map(kinds),
  times: [v.utcTime(STARTED), v.utcTime(STARTED, false)],
  durations: [0, 9.4, 59.6, 65, 3600].map(v.duration),
  info: {
    live: v.infoParts({ kind: 'live', image: live }, { mode: null }, null),
    still: v.infoParts({ kind: 'live', image: { ...live, fields: { found: 'VIS', tuning_hz: 0.4, clock_error: 0 } } },
      {}, null),
    waiting: v.infoParts({ kind: 'none' }, { mode: null, spectrum: [] }, null),
    imposed: v.infoParts({ kind: 'none' }, { mode: 'PD 120' }, null),
    problems: [[7, 7], [7, 8], [7, null], [null, 8], [null, null]].map(([failed, shown]) => v.problemOf(
      { problem: 'the disk is full', problemNumber: failed }, shown === null ? null : { number: shown })),
    stopped: v.infoParts({ kind: 'none' }, {}, 'the disk is full'),
    ended: v.infoParts({ kind: 'latest', image: image(1, { frequency_hz: 14230000, vfo_mode: 'USB',
      fsk_id: 'QX0AB' }) }, {}, null),
    cut: v.infoParts({ kind: 'chosen', image: image(1, { found: 'sync', complete: false, line: 148, lines: 256,
      frequency_hz: 145800000 }) }, {}, 'the recordings folder is missing'),
    squelch: v.infoParts({ kind: 'live', image: { ...live, fields: { found: 'VIS', muted_s: 0.6, vfo_mode: 'NFM' } } },
      {}, null),
    silent: v.infoParts({ kind: 'latest', image: image(1, { muted_s: 2, vfo_mode: 'USB' }) }, {}, null),
    unheard: v.infoParts({ kind: 'latest', image: image(1, { muted_s: 0.04, lost_s: 0.04, vfo_mode: 'NFM' }) }, {},
      null),
    lost: v.infoParts({ kind: 'latest', image: image(1, { muted_s: 0, lost_s: 0.5, vfo_mode: 'NFM' }) }, {}, null),
    both: v.infoParts({ kind: 'latest', image: image(1, { muted_s: 0.3, lost_s: 1.2, vfo_mode: 'NFM' }) }, {}, null),
  },
  captions: [v.caption(image(1)), v.caption({ ...image(2, { complete: false }), saved: true })],
  labels: LABELS.map(v.imageLabel),
  names: LABELS.map((label) => v.imageName('sstv', { ...image(0), label })),
  marked: v.tuneScene({ spectrum: [1], spectrum_hz: [1000, 2800] }, 100, 10,
    [{ hz: 1900, label: 'middle', sync: false }, { hz: 3000, label: 'beyond', sync: false }]).marks,
  tune: [v.tuneScene({ spectrum: [-50, -20, -40, -100], spectrum_hz: [1000, 2500] }, 400, 50),
    v.tuneScene({ spectrum: [-60], spectrum_hz: [1300, 2000] }, 100, 10),
    v.tuneScene({ spectrum: [], spectrum_hz: [1000, 2500] }, 100, 10),
    v.tuneScene({ spectrum: [1, 'x'], spectrum_hz: [1000, 2500] }, 100, 10),
    v.tuneScene({ spectrum: [1] }, 100, 10), v.tuneScene({ spectrum: [1], spectrum_hz: [2500, 1000] }, 100, 10)],
  asked: [v.toAsk(images, new Set(), new Set()), v.toAsk(images, new Set([3]), new Set()),
    v.toAsk(images, new Set(), new Set([3])), v.toAsk(images, new Set(), new Set([3, 2])),
    v.toAsk(images, new Set([1, 2, 3]), new Set())],
  limits: [v.ASKED_AT_ONCE, v.ASK_AGAIN_MS],
}));
"""


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class ImagesViewTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        script = SCRIPT.replace("STARTED_S", repr(STARTED_S)).replace("LABELS_JSON", json.dumps(LABELS))
        done = subprocess.run([NODE, "--input-type=module", "-e", script, (WEB_DIR / "imagesview.js").as_uri()],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_the_image_being_received_takes_its_rows(self):
        received = self.found["received"]
        # Its first row RGBA, the rest black and opaque; then its other rows in place, from the first that came.
        self.assertEqual(received["first"], [1, 2, 3, 255, 4, 5, 6, 255] + [0, 0, 0, 255] * 4)
        self.assertEqual(received["second"], [1, 2, 3, 255, 4, 5, 6, 255, 7, 8, 9, 255, 10, 11, 12, 255,
                                              13, 14, 15, 255, 16, 17, 18, 255])
        self.assertEqual((received["same"], received["rows"], received["fields"]), (True, 3, {"line": 3}))
        # Another image starts again; none while none is received.
        self.assertEqual(received["other"], [True, "b", 1, [1, 2, 3, 255, 4, 5, 6, 255]])
        # A grey one, a byte a point; with more room, the rows held stay.
        self.assertEqual(received["grown"], [5, 2, [9, 9, 9, 255, 8, 8, 8, 255, 7, 7, 7, 255, 6, 6, 6, 255,
                                                    0, 0, 0, 255], 40])
        self.assertIsNone(received["none"])

    def test_the_image_chosen_stays_while_another_comes(self):
        # The image chosen while the gallery keeps it, else the image being received, else the latest.
        self.assertEqual(self.found["kept"], [2, None, None])
        self.assertEqual(self.found["shown"], ["chosen:2", "live:k", "latest:3", "latest:3", "none"])

    def test_the_info_line(self):
        info = self.found["info"]
        self.assertEqual(info["live"], [
            {"text": "Receiving Martin 1, by its sync pulses", "strong": True}, {"text": "line 20 of 128"},
            {"text": "1 min 05 s left"}, {"text": "tuning −43 Hz, corrected"}, {"text": "slant corrected"}])
        # Neither the tuning nor the slant said when there was none to correct.
        self.assertEqual(info["still"], [{"text": "Receiving Martin 1, by its VIS", "strong": True}])
        self.assertEqual(info["waiting"], [{"text": "Waiting for an image: VIS or sync", "strong": True},
                                           {"text": "Mode: Automatic"}])
        self.assertEqual(info["imposed"][1], {"text": "Mode: PD 120"})
        # Why an image was not saved, said of that image alone; of whatever shows by an older engine.
        self.assertEqual(info["problems"], ["the disk is full", None, None, "the disk is full", "the disk is full"])
        self.assertEqual(info["stopped"], [{"text": "Waiting for an image", "strong": True},
                                           {"text": "Not saved: the disk is full", "warn": True}])
        self.assertEqual([part["text"] for part in info["ended"]], [
            "Robot 36", "320 × 240", "13:50:46 UTC", "14.230 MHz USB", "by its VIS", "FSK ID QX0AB"])
        self.assertEqual(info["cut"][3:], [
            {"text": "145.800 MHz"}, {"text": "by its sync pulses"},
            {"text": "incomplete, 148 of 256 lines", "warn": True},
            {"text": "Not saved: the recordings folder is missing", "warn": True}])
        # The silent audio during an image: NFM's squelch, which cut it, or silence in another mode.
        self.assertEqual(info["squelch"], [{"text": "Receiving Martin 1, by its VIS", "strong": True},
                                           {"text": "squelch cut the audio for 0.6 s", "warn": True}])
        self.assertEqual(info["silent"][-1], {"text": "audio silent for 2.0 s", "warn": True})
        self.assertNotIn("warn", info["unheard"][-1])
        # The audio lost during it, apart from the squelch's cut.
        self.assertEqual([part["text"] for part in info["lost"] if "warn" in part], ["0.5 s of audio lost"])
        self.assertEqual([part["text"] for part in info["both"] if "warn" in part],
                         ["squelch cut the audio for 0.3 s", "1.2 s of audio lost"])

    def test_times_durations_and_captions(self):
        self.assertEqual(self.found["times"], ["13:50:45", "13:50"])
        self.assertEqual(self.found["durations"], ["0 s", "9 s", "1 min 00 s", "1 min 05 s", "60 min 00 s"])
        self.assertEqual(self.found["captions"], [
            {"time": "13:50", "label": "Robot 36", "incomplete": False, "saved": False},
            {"time": "13:50", "label": "Robot 36", "incomplete": True, "saved": True}])

    def test_download_gives_the_name_that_save_writes(self):
        self.assertEqual(self.found["labels"], [image_label(label) for label in LABELS])
        self.assertEqual(self.found["names"], [image_name(STARTED_S, "sstv", image_label(label)) for label in LABELS])
        self.assertEqual(self.found["names"][0], "2025-12-11_13-50-45Z_sstv_robot36.png")

    def test_the_tuning_indicator(self):
        # Another plugin's marks, those within the span.
        self.assertEqual([mark["label"] for mark in self.found["marked"]], ["middle"])
        full, narrow, *none = self.found["tune"]
        # The highest level at the top, 40 dB under it at the bottom, lower clipped; the marks where they fall.
        self.assertEqual(full["bars"], [{"x": 0, "w": 100, "h": 12.5}, {"x": 100, "w": 100, "h": 50},
                                        {"x": 200, "w": 100, "h": 25}, {"x": 300, "w": 100, "h": 0}])
        self.assertEqual([(mark["label"], mark["sync"]) for mark in full["marks"]],
                         [("1200 sync", True), ("1500 black", False), ("2300 white", False)])
        for mark, hz in zip(full["marks"], (1200, 1500, 2300)):
            self.assertAlmostEqual(mark["x"], 400 * (hz - 1000) / 1500)
        # The marks outside its range left out; none without a spectrum or its range.
        self.assertEqual([mark["label"] for mark in narrow["marks"]], ["1500 black"])
        self.assertEqual(none, [None, None, None, None])

    def test_the_png_files_asked_for(self):
        # Newest first, a few at a time, none that is held or on its way.
        self.assertEqual(self.found["asked"], [[3, 2], [2, 1], [2], [], []])
        self.assertEqual(self.found["limits"], [2, 10_000])


if __name__ == "__main__":
    unittest.main()
