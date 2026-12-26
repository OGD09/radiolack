"""Checks of the plugins' images taken by HTTP (imagefiles.js), a typed
module, without a browser: Node.js runs a script that imports it from the
interface's folder, with a stand-in for `fetch` and for the timers, and
prints what it asked for and when, as JSON: the thumbnails first, the image
shown large once and alone, the downloads that a closed tab or another pass
ends, those that fail asked for again, and the images from an older engine
left to the stream. Skipped where Node.js is not installed."""

import json
import shutil
import subprocess
import unittest

from radiolack.plugins import core
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

SCRIPT = """
const f = await import(process.argv[1]);
const image = (number, fields = {}) => ({ number, views: ['colour', 'ch1'], overlayBytes: 400, thumbnailBytes: 9000,
  ...fields });
const images = [image(3), image(2), image(1)];
const none = () => false;
const names = (files) => files.map((file) => `${file.number}/${file.view}`);
const shown = (fields) => ({ image: images[0], view: 'colour', lines: false, map: false, ...fields });
const old = [image(2, { thumbnailBytes: 0 }), image(1, { thumbnailBytes: 0 })];

const timers = [];
globalThis.setTimeout = (run, ms) => { timers.push({ run, ms }); return timers.length; };
globalThis.clearTimeout = (id) => { timers[id - 1].run = () => {}; };
const turn = async () => { for (let n = 0; n < 20; n++) await Promise.resolve(); };
/** The files as `ImageFiles` asks for them, each answered when the test says. */
const downloads = () => {
  const asked = [], ended = [], received = [], waiting = new Map();
  const files = new f.ImageFiles((file, png) => received.push(`${file.number}/${file.view}:${png}`),
    (path, { signal }) => new Promise((resolve, reject) => {
      asked.push(path);
      waiting.set(path, (status) => (status ? resolve({ ok: status === 200, blob: async () => 'png' })
        : reject(new Error('cut'))));
      signal.addEventListener('abort', () => { ended.push(path); reject(new Error('aborted')); });
    }));
  const want = (...list) => files.want(list.map((one) => { const [number, view] = one.split('/');
    return { radio: 2, plugin: 'meteor', number: Number(number), view }; }));
  const answer = async (name, status = 200) => { waiting.get(`plugin-images/2/meteor/${name}`)(status); await turn(); };
  return { files, asked, ended, received, want, answer };
};

const order = downloads();
order.want('3/thumbnail', '2/thumbnail', '1/thumbnail', '3/image', '3/overlay');
const first = order.asked.slice();
await order.answer('3/thumbnail');
await order.answer('2/thumbnail');
const afterTwo = order.asked.slice(2);
await order.answer('1/thumbnail');
const alone = order.asked.length;                    // the overlay waits for the image
order.want('4/thumbnail', '3/image', '3/overlay');   // a new pass's thumbnail comes beside it
const beside = order.asked.slice(4);
await order.answer('3/image');
const last = order.asked.slice(5);
await order.answer('3/overlay');
await order.answer('4/thumbnail');
order.want();

const closed = downloads();
closed.want('3/image', '3/overlay');
closed.files.stop();
await turn();
const other = downloads();
other.want('3/image');
other.want('2/image');
other.want('2/image');
await turn();
await other.answer('2/image');

const failing = downloads();
failing.want('3/thumbnail', '3/image');
await failing.answer('3/thumbnail', 404);
await failing.answer('3/image', 0);
const afterFailure = [failing.asked.length, timers.map(({ ms }) => ms)];
failing.want('3/thumbnail', '3/image');              // the tab drawn again meanwhile asks nothing more
const drawnAgain = failing.asked.length;
for (const { run } of timers.slice()) run();
const askedAgain = failing.asked.slice(2);
failing.files.stop();

console.log(JSON.stringify({
  constants: [f.FIRST_VIEW, f.THUMBNAIL_VIEW],
  wanted: [f.wantedFiles(images, null, none), f.wantedFiles(images, shown({}), none),
    f.wantedFiles(images, shown({ view: 'ch1', lines: true, map: true }), none),
    f.wantedFiles(images, shown({ map: true }), none),
    f.wantedFiles(images, shown({ image: image(3, { overlayBytes: 0 }), lines: true }), none),
    f.wantedFiles(images, shown({ lines: true }), (number, view) => view === 'thumbnail' || view === 'image'),
    f.wantedFiles([image(1, { views: [] })], { image: image(1, { views: [] }), view: '', lines: false, map: false },
      none)].map(names),
  old: [f.wantedFiles(old, { image: old[0], view: 'ch1', lines: true, map: true }, none), old.map(f.byHttp),
    images.map(f.byHttp)],
  first, afterTwo, alone, beside, last, received: order.received,
  closed: [closed.asked, closed.ended, closed.received], other: [other.asked, other.ended, other.received],
  afterFailure, drawnAgain, askedAgain, failed: failing.received,
}));
"""


@unittest.skipUnless(NODE, "Node.js is not installed")
class ImageFilesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "imagefiles.js").as_uri()],
                              capture_output=True, text=True, timeout=30)
        if done.returncode:
            raise AssertionError(done.stderr)
        cls.out = json.loads(done.stdout)

    def test_the_views_names_are_the_engine_s(self):
        self.assertEqual(self.out["constants"], [core.FIRST_VIEW, core.THUMBNAIL_VIEW])

    def test_the_thumbnails_and_the_image_shown_alone_are_wanted(self):
        thumbnails = ["3/thumbnail", "2/thumbnail", "1/thumbnail"]
        self.assertEqual(self.out["wanted"], [
            thumbnails,                                                     # none shown large
            [*thumbnails, "3/image"],
            [*thumbnails, "3/ch1", "3/overlay", "3/image"],                 # its composite for the map alone
            [*thumbnails, "3/image"],                                       # the same file for both
            [*thumbnails, "3/image"],                                       # no lines to draw
            ["3/overlay"],                                                  # what is held is not asked for again
            ["1/thumbnail", "1/image"]])

    def test_an_older_engine_s_images_are_left_to_the_stream(self):
        self.assertEqual(self.out["old"], [[], [False, False], [True, True, True]])

    def test_the_thumbnails_come_first_and_one_large_file_at_a_time(self):
        root = "plugin-images/2/meteor"
        self.assertEqual(self.out["first"], [f"{root}/3/thumbnail", f"{root}/2/thumbnail"])
        self.assertEqual(self.out["afterTwo"], [f"{root}/1/thumbnail", f"{root}/3/image"])
        self.assertEqual(self.out["alone"], 4)
        self.assertEqual(self.out["beside"], [f"{root}/4/thumbnail"])
        self.assertEqual(self.out["last"], [f"{root}/3/overlay"])
        self.assertEqual(self.out["received"], ["3/thumbnail:png", "2/thumbnail:png", "1/thumbnail:png", "3/image:png",
                                                "3/overlay:png", "4/thumbnail:png"])

    def test_a_tab_closed_or_another_pass_ends_the_download(self):
        root = "plugin-images/2/meteor"
        self.assertEqual(self.out["closed"], [[f"{root}/3/image"], [f"{root}/3/image"], []])
        # The other pass's asked for once, though the tab is drawn again.
        self.assertEqual(self.out["other"], [[f"{root}/3/image", f"{root}/2/image"], [f"{root}/3/image"],
                                             ["2/image:png"]])

    def test_a_file_that_did_not_come_is_asked_for_again_after_a_while(self):
        root = "plugin-images/2/meteor"
        self.assertEqual(self.out["afterFailure"], [2, [10_000, 10_000]])
        self.assertEqual(self.out["drawnAgain"], 2)
        self.assertEqual(self.out["askedAgain"], [f"{root}/3/thumbnail", f"{root}/3/image"])
        self.assertEqual(self.out["failed"], [])


if __name__ == "__main__":
    unittest.main()
