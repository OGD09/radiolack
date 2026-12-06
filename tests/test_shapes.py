"""Checks of the maps' shapes (shapes.js), a typed module, without a
browser: Node.js runs a script that imports it from the interface's folder
and prints what it gives, as JSON; every shape that ADS-B names must be
one of them. Skipped where Node.js is not installed; GitHub's runners and
the type check's job have it."""

import json
import re
import shutil
import subprocess
import unittest

from radiolack.plugins import adsb
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

SCRIPT = """
const s = await import(process.argv[1]);
console.log(JSON.stringify({
  shapes: s.SHAPES,
  fallback: s.DEFAULT_SHAPE,
  of: ['heavy', 'nothing', 7, null, 'toString'].map((name) => s.shapeOf(name) === s.SHAPES[name] ? name
    : s.shapeOf(name) === s.SHAPES[s.DEFAULT_SHAPE] ? 'default' : 'other'),
}));
"""

# The commands that the shapes' paths use, and the numbers between them.
COMMAND = re.compile(r"[MLAZ]")
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class ShapesTest(unittest.TestCase):
    """shapes.js, run in Node.js."""

    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "shapes.js").as_uri()],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_every_category_of_adsb_has_its_shape(self):
        shapes = self.found["shapes"]
        for name, shape in adsb.CATEGORIES.values():
            self.assertIn(shape, shapes, name)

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
