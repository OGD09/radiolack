"""Checks of DRM's Journaline pages in the interface (journaline.js), a
typed module, without a browser: Node.js runs a script that imports it
from the interface's folder and prints what it gives, as JSON, on pages
that the engine's own Journaline (drm/journaline.py) writes from the test
transmitter's made-up objects. Skipped where Node.js is not installed."""

import json
import shutil
import subprocess
import unittest

from radiolack.drm.journaline import Journaline
from radiolack.drm.packets import DataGroup
from radiolack.server import WEB_DIR
from tests import drm_modulator as modulator

NODE = shutil.which("node")

SCRIPT = """
const t = await import(process.argv[1]);
const given = JSON.parse(process.argv[2]);
const out = { decoded: given.answers.map((answer) => t.decodeDrmPage(answer)) };
let path = [0];
const steps = [];
for (const id of [1, 4, 1, 0, 2]) { path = t.follow(path, id); steps.push(path); }
path = [];
for (let id = 1; id <= 25; id++) path = t.follow(path, id);
out.steps = steps;
out.long = path;
out.backs = [t.back([0, 3, 5], 0), t.back([5], 7), t.back([], 7)];
out.columns = [t.columnCount([['a'], ['b', 'c', 'd'], []]), t.columnCount([])];
out.names = [t.serviceName({ service: 2, label: null }), t.serviceName({ service: 0, label: 'Test' })];
out.tab = t.DRM_TAB;
console.log(JSON.stringify(out));
"""


def engine_pages() -> list[dict]:
    """The engine's answers for made-up objects of each kind."""
    kept = Journaline()
    objects = [modulator.jml_object(0, "menu", "Main", items=[(1, "News"), (5, "Later")]),
               modulator.jml_object(1, "text", "Headline", body="One.\nTwo.", compress=True),
               modulator.jml_object(2, "list", "Scores", rows=[["Alpha", "2:1"], ["Beta"]]),
               modulator.jml_object(3, "title", "Ticker")]
    for data in objects:
        kept.take(DataGroup(kind=0, continuity=0, repetition=0, extension=False, crc=True, segment=None,
                            transport_id=None, user_access=False, data=data), 0.0)
    return [{"type": "drm_page", "service": 1, "id": n, "page": kept.page(n, 0.0)} for n in (0, 1, 2, 3, 5)]


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class JournalineViewTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        answers = engine_pages()
        good = answers[0]["page"]
        answers += [
            {**answers[0], "id": 1},                                       # another page than asked for
            {**answers[0], "service": 4},
            {**answers[0], "page": {**good, "kind": "poem"}},
            {**answers[0], "page": {**good, "items": [{"id": 70000, "text": "Far"}]}},
            {**answers[0], "page": {**good, "rows": [["a", 1]]}},
            {**answers[0], "page": {**good, "title": None}},
            None,
        ]
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "journaline.js").as_uri(),
                               json.dumps({"answers": answers})], capture_output=True, text=True, timeout=60,
                              check=True)
        cls.found = json.loads(done.stdout)

    def test_the_engine_s_pages_are_read(self):
        menu, text, listed, title, missing = self.found["decoded"][:5]
        self.assertEqual(menu, {"service": 1, "id": 0, "page": {
            "id": 0, "kind": "menu", "title": "Main", "body": None, "rows": [],
            "items": [{"id": 1, "text": "News", "received": True}, {"id": 5, "text": "Later", "received": False}]}})
        self.assertEqual(text["page"]["body"], "One.\nTwo.")
        self.assertEqual(listed["page"]["rows"], [["Alpha", "2:1"], ["Beta"]])
        self.assertEqual(title["page"]["kind"], "title")
        self.assertEqual(missing, {"service": 1, "id": 5, "page": None})

    def test_malformed_answers_are_left_out(self):
        self.assertEqual(self.found["decoded"][5:], [None] * 7)

    def test_the_path_through_the_pages(self):
        # A link to a page already on the path goes back to it (TS 102 979, 4.3).
        self.assertEqual(self.found["steps"], [[0, 1], [0, 1, 4], [0, 1], [0], [0, 2]])
        self.assertEqual(self.found["long"], list(range(6, 26)))
        self.assertEqual(self.found["backs"], [[0, 3], [7], [7]])

    def test_what_the_tab_shows(self):
        self.assertEqual(self.found["columns"], [3, 0])
        self.assertEqual(self.found["names"], ["Service 3", "Test"])
        self.assertEqual(self.found["tab"], "drm")


if __name__ == "__main__":
    unittest.main()
