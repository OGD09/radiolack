"""Checks of DRM's slideshow in the interface (slideshow.js), a typed
module, without a browser: Node.js runs a script that imports it from the
interface's folder and prints what it gives, as JSON, on the engine's
answers for the test transmitter's made-up image, read from its standard
input. Skipped where Node.js is not installed."""

import base64
import json
import shutil
import subprocess
import unittest

from radiolack.server import WEB_DIR
from tests import drm_modulator as modulator

NODE = shutil.which("node")

SCRIPT = """
const t = await import(process.argv[1]);
let given = '';
for await (const chunk of process.stdin) given += chunk;
const answers = JSON.parse(given);
const out = {
  decoded: answers.map((answer) => {
    const slide = t.decodeDrmSlide(answer);
    return slide && { ...slide, bytes: Buffer.from(slide.bytes).toString('base64') };
  }),
  views: [t.drmViews(true, false), t.drmViews(false, true), t.drmViews(true, true), t.drmViews(false, false)],
  names: [t.slideName('jpeg', new Date(Date.UTC(2026, 11, 11, 9, 5, 7)), 5990000),
          t.slideName('png', new Date(Date.UTC(2027, 0, 2, 23, 59, 0)), 15785000.4)],
  mime: t.MIME,
};
console.log(JSON.stringify(out));
"""

IMAGE = modulator.png_image(16, 12)
DATA = base64.b64encode(IMAGE).decode("ascii")
JPEG = base64.b64encode(b"\xff\xd8\xff\xe0" + bytes(20)).decode("ascii")
GIF = base64.b64encode(b"GIF89a" + bytes(20)).decode("ascii")
SVG = base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'/>").decode("ascii")


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class SlideshowViewTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        good = {"type": "drm_slide", "service": 1, "id": 3, "kind": "png", "data": DATA}
        answers = [
            good,
            {**good, "kind": "jpeg", "data": JPEG},
            {**good, "kind": "jpeg"},                                  # PNG's bytes named JPEG: a PNG
            {**good, "id": None, "kind": None, "data": None},          # nothing shown any more
            {**good, "data": GIF},
            {**good, "kind": "jpeg", "data": SVG},
            {**good, "data": "not base64!"},
            {**good, "service": 4},
            {**good, "id": 0},
            {**good, "data": "A" * 700_000},                           # beyond the image's limit
            None,
        ]
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "slideshow.js").as_uri()],
                              input=json.dumps(answers), capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_the_engine_s_images_are_read(self):
        png, jpeg, named = self.found["decoded"][:3]
        self.assertEqual(png, {"service": 1, "id": 3, "kind": "png", "bytes": DATA})
        self.assertEqual((jpeg["kind"], jpeg["bytes"]), ("jpeg", JPEG))
        self.assertEqual(named["kind"], "png")      # the bytes', whatever the message names

    def test_what_is_left_out(self):
        self.assertEqual(self.found["decoded"][3:], [None] * 8)

    def test_the_views_and_a_saved_image_s_name(self):
        self.assertEqual(self.found["views"], [["pages"], ["slideshow"], ["pages", "slideshow"], []])
        self.assertEqual(self.found["names"], ["2026-12-11_09-05-07Z_5.990000MHz_DRM-slide.jpg",
                                               "2027-01-02_23-59-00Z_15.785000MHz_DRM-slide.png"])
        self.assertEqual(self.found["mime"], {"jpeg": "image/jpeg", "png": "image/png"})


if __name__ == "__main__":
    unittest.main()
