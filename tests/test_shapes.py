"""Checks of the maps' shapes (shapes.js), a typed module, without a
browser: Node.js runs a script that imports it from the interface's folder
and prints what it gives, as JSON; every shape that ADS-B and AIS name
must be one of them, every colour that AIS and FT8 and WSPR name too, each at least 3:1
against the map's halo, palette.js's, over any background. Skipped where
Node.js is not installed; GitHub's runners and the type check's job have
it."""

import json
import re
import shutil
import subprocess
import unittest

from radiolack.plugins import adsb, ais, ft8plugin
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

SCRIPT = """
const s = await import(process.argv[1]);
const palette = await import(process.argv[2]);
console.log(JSON.stringify({
  halo: palette.HALO,
  screenText: palette.SCREEN.text,
  shapes: s.SHAPES,
  fallback: s.DEFAULT_SHAPE,
  colours: s.COLOURS,
  defaultColour: s.DEFAULT_COLOUR,
  colourOf: ['cargo', 'nothing', 7, null, 'toString'].map((name) => s.colourOf(name)),
  of: ['heavy', 'nothing', 7, null, 'toString'].map((name) => s.shapeOf(name) === s.SHAPES[name] ? name
    : s.shapeOf(name) === s.SHAPES[s.DEFAULT_SHAPE] ? 'default' : 'other'),
}));
"""

# The commands that the shapes' paths use, and the numbers between them.
COMMAND = re.compile(r"[MLAZ]")
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
# The halo that outlines every shape, palette.js's, which mapview.js draws, and the backgrounds that bound any
# other: white and black.
HALO = re.compile(r"rgba\((\d+), (\d+), (\d+), ([\d.]+)\)")
BACKGROUNDS = ((255, 255, 255), (0, 0, 0))


def luminance(rgb):
    """WCAG 2's relative luminance of an sRGB colour of 0 to 255."""
    def linear(value):
        value /= 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
    red, green, blue = (linear(each) for each in rgb)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first, second):
    lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class ShapesTest(unittest.TestCase):
    """shapes.js, run in Node.js."""

    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "shapes.js").as_uri(),
                               (WEB_DIR / "palette.js").as_uri()],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_every_category_of_adsb_has_its_shape(self):
        shapes = self.found["shapes"]
        for name, shape in adsb.CATEGORIES.values():
            self.assertIn(shape, shapes, name)

    def test_every_look_of_ais_has_its_shape_and_colour(self):
        looks = {ais.look(code) for code in range(256)} | set(ais.FAMILY_LOOKS.values())
        for shape, colour in looks:
            with self.subTest(shape=shape, colour=colour):
                self.assertIn(shape, self.found["shapes"])
                self.assertIn(colour, self.found["colours"])

    def test_every_look_of_ft8_ft4_and_wspr_has_its_shape_and_colour(self):
        for shape in ft8plugin.SHAPES.values():
            self.assertIn(shape, self.found["shapes"])
        colours = [ft8plugin.band_colour(band) for _, _, band in ft8plugin.BANDS]
        for colour in colours:
            self.assertIn(colour, self.found["colours"])
        # Neighbouring bands apart.
        values = [self.found["colours"][colour] for colour in colours]
        self.assertEqual(len(set(values)), len(values))

    def test_an_unknown_colour_draws_the_default_one(self):
        # The default, the colour that every entity took before the colours, the screens' text, so that another
        # plugin's entity without a colour, or with one unknown here, is drawn as it was.
        colours = self.found["colours"]
        self.assertEqual(colours[self.found["defaultColour"]], "#d7dde5")
        self.assertEqual(self.found["screenText"], "#d7dde5")
        self.assertEqual(self.found["colourOf"], [colours["cargo"]] + [colours[self.found["defaultColour"]]] * 4)

    def test_each_colour_stands_out_of_its_halo_over_any_background(self):
        # WCAG 1.4.11, 3:1 for graphics: the halo as mapview.js draws it, composited over the lightest and the
        # darkest background. Natural Earth's dark background, OpenStreetMap's light tiles and the satellite's
        # lie between them, and the halo over any of them is darker than every colour, so these two bound the
        # contrast over each.
        self.assertIn("halo: HALO,", (WEB_DIR / "mapview.js").read_text())
        halo = HALO.fullmatch(self.found["halo"])
        self.assertIsNotNone(halo)
        *rgb, alpha = (float(each) for each in halo.groups())
        for name, colour in self.found["colours"].items():
            fill = tuple(int(colour[index:index + 2], 16) for index in (1, 3, 5))
            for background in BACKGROUNDS:
                behind = tuple(alpha * each + (1 - alpha) * under for each, under in zip(rgb, background))
                with self.subTest(colour=name, background=background):
                    self.assertLess(luminance(behind), luminance(fill))
                    self.assertGreaterEqual(contrast(fill, behind), 3.0)

    def test_an_unknown_shape_draws_the_default_one(self):
        self.assertIn(self.found["fallback"], self.found["shapes"])
        self.assertEqual(self.found["of"], ["heavy", "default", "default", "default", "default"])

    def test_each_shape_s_path_within_its_box(self):
        for name, shape in self.found["shapes"].items():
            with self.subTest(shape=name):
                path = shape["path"]
                self.assertTrue(path.startswith("M") and path.endswith("Z"))
                self.assertEqual(re.sub(r"[MLAZ\s\d.-]", "", path), "")       # those commands alone
                self.assertTrue(COMMAND.search(path))
                for number in NUMBER.findall(path):
                    self.assertLessEqual(abs(float(number)), 12)
                self.assertIsInstance(shape["turns"], bool)
                self.assertGreater(shape["scale"], 0)
                self.assertLessEqual(shape["scale"], 1.25)


if __name__ == "__main__":
    unittest.main()
