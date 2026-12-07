"""Checks of the readout's backdrop (veil.js), a typed module, without a
browser: Node.js runs a script that imports it from the interface's folder
and prints what it gives, as JSON. Skipped where Node.js is not installed;
GitHub's runners and the type check's job have it."""

import json
import shutil
import subprocess
import unittest

from radiolack.server import WEB_DIR

NODE = shutil.which("node")

# The boxes that a readout's content draws, CSS px: the frequency and the
# antenna's icon on one line, the line under it in three pieces, an empty box
# (a hidden chip), the S-meter's bar and text, and a suggestion on a line of
# its own, given out of order.
BOXES = [
    {"x": 500, "y": 69, "w": 150, "h": 4},          # the S-meter's bar
    {"x": 552, "y": 6, "w": 176, "h": 32},          # the frequency
    {"x": 734, "y": 15, "w": 15, "h": 15},          # the antenna's icon
    {"x": 432, "y": 40, "w": 60, "h": 17},          # the mode
    {"x": 600, "y": 38, "w": 0, "h": 0},            # hidden
    {"x": 500, "y": 41, "w": 200, "h": 15},         # the band's name
    {"x": 700, "y": 39, "w": 140.5, "h": 19},       # a chip
    {"x": 658, "y": 64, "w": 92, "h": 13},          # the S-meter's text, beside its bar
    {"x": 520, "y": 84, "w": 146, "h": 28},         # a suggestion under the S-meter
    {"x": 1, "y": 2, "w": float("nan"), "h": 3},    # not a box
]

SCRIPT = """
const t = await import(process.argv[1]);
const boxes = JSON.parse(process.argv[2]).map((b) => ({ ...b, w: b.w ?? NaN }));
const lines = t.veilLines(boxes);
const shapes = t.veilShapes(lines);
console.log(JSON.stringify({
  constants: [t.VEIL_PAD_X, t.VEIL_PAD_Y, t.VEIL_RADIUS, t.VEIL_BLUR, t.VEIL_DARKNESS, t.VEIL_FEATHER],
  lines, shapes, bounds: t.veilBounds(shapes), none: [t.veilLines([]), t.veilBounds([])],
  key: t.veilKey(shapes), same: t.veilKey(t.veilShapes(t.veilLines([...boxes].reverse()))),
}));
"""


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class VeilTest(unittest.TestCase):
    """veil.js, run in Node.js."""

    def setUp(self):
        boxes = [{**b, "w": None} if b["w"] != b["w"] else b for b in BOXES]     # JSON has no NaN
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "veil.js").as_uri(),
                               json.dumps(boxes)], capture_output=True, text=True, timeout=60, check=True)
        self.found = json.loads(done.stdout)

    def test_the_owners_settings(self):
        # The silhouette's base, as the owner chose it: darker by a tenth (0.65 x 1.1), the blur as it was.
        self.assertEqual(self.found["constants"], [14, 4, 10, 8, 0.715, 16])

    def test_the_boxes_make_lines_top_to_bottom_as_wide_as_they_reach(self):
        self.assertEqual(self.found["lines"], [
            {"x": 552, "y": 6, "w": 197, "h": 32},          # the frequency and the antenna's icon
            {"x": 432, "y": 39, "w": 408.5, "h": 19},       # the line under it
            {"x": 500, "y": 64, "w": 250, "h": 13},         # the S-meter: its bar and its text
            {"x": 520, "y": 84, "w": 146, "h": 28},         # the suggestion's own line
        ])

    def test_each_shape_is_its_line_with_margins_in_whole_px(self):
        self.assertEqual(self.found["shapes"], [
            {"x": 538, "y": 2, "w": 225, "h": 40},
            {"x": 418, "y": 35, "w": 437, "h": 27},
            {"x": 486, "y": 60, "w": 278, "h": 21},
            {"x": 506, "y": 80, "w": 174, "h": 36},
        ])

    def test_the_dark_layer_holds_every_shape_and_its_blurred_edge(self):
        self.assertEqual(self.found["bounds"], {"x": 394, "y": -22, "w": 485, "h": 162})
        self.assertEqual(self.found["none"], [[], None])

    def test_the_key_changes_with_the_shapes_alone(self):
        self.assertEqual(self.found["key"], "538,2,225,40 418,35,437,27 486,60,278,21 506,80,174,36")
        self.assertEqual(self.found["same"], self.found["key"])     # whatever the boxes' order


if __name__ == "__main__":
    unittest.main()
