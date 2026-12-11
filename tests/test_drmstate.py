"""Checks of what the interface shows of DRM's state (drmstate.js), a typed
module, and of the demodulation state's `drm` as stream.js decodes it,
without a browser: Node.js runs a script that imports them from the
interface's folder and prints what they give, as JSON. Skipped where
Node.js is not installed."""

import json
import shutil
import subprocess
import unittest

from radiolack.drm.mode import _describe
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

SCRIPT = """
const t = await import(process.argv[1]);
const stream = await import(process.argv[2]);
const states = JSON.parse(process.argv[3]);
const out = {};
for (const [name, raw] of Object.entries(states)) {
  const drm = t.decodeDrm(raw);
  out[name] = { drm, chip: t.chipText(drm), on: t.chipOn(drm), details: t.details(drm),
                label: t.stationLabel(drm), status: t.statusText(drm), choices: t.serviceChoices(drm),
                data: t.dataText(drm), pages: t.hasPages(drm), slides: t.hasSlides(drm), show: t.showText(drm) };
}
const demod = { type: 'demod', frequency_hz: 5990000, mode: 'DRM', bandwidth_hz: 10000, squelch_db: -80,
                squelch_auto: true, modes: ['AM', 'DRM'], audio_modes: ['AM', 'DRM'], acknowledged: 0 };
out.fromStream = stream.decodeDemod({ ...demod, drm: states.playing }).drm;
out.olderEngine = stream.decodeDemod(demod).drm;
out.malformed = stream.decodeDemod({ ...demod, drm: { state: 'dancing' } }).drm;
console.log(JSON.stringify(out));
"""

PLAYING = {"state": "synchronised", "why": None, "snr_db": 17, "frames_lost": 4, "incomplete": False,
           "label": "Test", "text": "Now  playing:\n a song", "coding": "AAC", "sbr": True,
           "audio_mode": "parametric stereo", "playing": True, "passband_hz": [-5000.0, 15000.0],
           "services": [{"id": 0, "label": "Test"}], "service": 0}

STATES = {
    "playing": PLAYING,
    "starting": {**PLAYING, "playing": False, "text": None},
    "silent": {**PLAYING, "why": "AAC needs libfaad2, which is not installed", "playing": False, "snr_db": 12},
    "unavailable": _describe(None, None, "DRM needs the radiolack-drm package, which is not installed", False),
    "searching": {**_describe(None, None, None, False), "state": "searching", "why": None},
    "am": {**_describe(None, None, None, False), "state": "am", "why": None},
    "unsupported": {**_describe(None, None, None, False), "state": "unsupported",
                    "why": "spectrum occupancy 2 in robustness mode C"},
    "olderPlaying": {key: value for key, value in PLAYING.items() if key != "passband_hz"},
    "badBand": {**PLAYING, "passband_hz": [15000.0, -5000.0]},
    "beforeServices": {key: value for key, value in PLAYING.items() if key not in ("services", "service")},
    "twoServices": {**PLAYING, "label": None, "service": 2,
                    "services": [{"id": 0, "label": "Test"}, {"id": 2, "label": None}]},
    "withData": {**PLAYING, "applications": [{"service": 0, "name": "Journaline", "label": "Test"},
                                             {"service": 0, "name": "Broadcast website", "label": "Test"},
                                             {"service": 1, "name": "Slideshow", "label": None}],
                 "journaline": [{"service": 0, "label": "Test", "entry": 0, "objects": 3, "revision": 5}]},
    "withSlides": {**PLAYING, "applications": [{"service": 0, "name": "Slideshow", "label": "Test"}],
                   "journaline": [], "slideshow": [{"service": 0, "label": "Test", "id": 4, "kind": "png",
                                                    "refused": False}]},
    "refusedSlide": {**PLAYING, "applications": [{"service": 0, "name": "Slideshow", "label": "Test"}],
                     "slideshow": [{"service": 0, "label": "Test", "id": None, "kind": None, "refused": True}]},
    "both": {**PLAYING, "applications": [{"service": 0, "name": "Journaline", "label": "Test"},
                                         {"service": 0, "name": "Slideshow", "label": "Test"}],
             "journaline": [{"service": 0, "label": "Test", "entry": 0, "objects": 3, "revision": 5}],
             "slideshow": [{"service": 0, "label": "Test", "id": 1, "kind": "jpeg"}]},
    "badSlides": {**PLAYING, "slideshow": [{"service": 0, "label": None, "id": 2, "kind": "png"},
                                           {"service": 0, "label": None, "id": 3, "kind": "png"},
                                           {"service": 1, "label": None, "id": 0, "kind": "png"},
                                           {"service": 2, "label": None, "id": 1, "kind": "gif"}, None]},
    "otherData": {**PLAYING, "applications": [{"service": 0, "name": "Broadcast website", "label": "Test"}],
                  "journaline": []},
    "badData": {**PLAYING, "applications": [{"service": 5, "name": "Journaline"}, {"service": 0, "name": ""}, None],
                "journaline": [{"service": 0, "label": None, "entry": 0, "objects": 2, "revision": 1},
                               {"service": 0, "label": None, "entry": 0, "objects": 9, "revision": 1},
                               {"service": 1, "label": None, "entry": 70000, "objects": 1, "revision": 0},
                               {"service": 2, "label": None, "entry": 0, "objects": -1, "revision": 0}]},
    "badServices": {**PLAYING, "service": "0",
                    "services": [{"id": 0, "label": "Test"}, {"id": 0, "label": "Again"}, {"id": 4, "label": "Far"},
                                 {"id": 1.5}, None, {"id": 1, "label": 7}]},
}


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class DrmStateTest(unittest.TestCase):
    """drmstate.js and stream.js's decoding, run in Node.js."""

    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "drmstate.js").as_uri(),
                               (WEB_DIR / "stream.js").as_uri(), json.dumps(STATES)],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_a_station_that_plays(self):
        found = self.found["playing"]
        self.assertEqual((found["chip"], found["on"], found["label"]), ("17 dB", True, "Test"))
        self.assertEqual(found["status"], "Now playing: a song")
        self.assertEqual(found["details"], ["Test", "Signal to noise 17 dB",
                                            "AAC with SBR, parametric stereo, played in mono", "4 frames lost"])
        self.assertEqual(found["drm"]["audioMode"], "parametric stereo")

    def test_before_its_audio_and_without_it(self):
        self.assertEqual((self.found["starting"]["chip"], self.found["starting"]["on"]), ("starting", False))
        silent = self.found["silent"]
        self.assertEqual((silent["chip"], silent["on"], silent["label"]), ("no audio", False, "Test"))
        self.assertEqual(silent["details"][-1], "No audio: AAC needs libfaad2, which is not installed")

    def test_what_it_says_without_a_station(self):
        expected = {
            "unavailable": ("not installed", ["DRM needs the radiolack-drm package, which is not installed."]),
            "searching": ("searching", ["Looking for a DRM signal at the VFO."]),
            "am": ("AM, not DRM", ["An AM broadcast at the VFO, not DRM: AM or SAM plays it."]),
            "unsupported": ("not supported", ["Spectrum occupancy 2 in robustness mode C."]),
        }
        for name, (chip, details) in expected.items():
            found = self.found[name]
            self.assertEqual((found["chip"], found["details"], found["on"]), (chip, details, False), name)
            self.assertIsNone(found["label"], name)
            self.assertEqual(found["status"], "", name)

    def test_the_channel_that_the_filter_follows(self):
        self.assertEqual(self.found["playing"]["drm"]["passband"], [-5000, 15000])
        self.assertEqual(self.found["searching"]["drm"]["passband"], [-5000, 5000])
        # An engine older than pull request 6c, or edges out of order: the
        # setting's width around the VFO.
        self.assertIsNone(self.found["olderPlaying"]["drm"]["passband"])
        self.assertIsNone(self.found["badBand"]["drm"]["passband"])

    def test_the_services_to_choose_among(self):
        # One service: nothing to choose.
        self.assertEqual(self.found["playing"]["drm"]["services"], [{"id": 0, "label": "Test"}])
        self.assertEqual(self.found["playing"]["choices"], [])
        found = self.found["twoServices"]
        self.assertEqual(found["choices"], [{"id": 0, "name": "Test", "playing": False},
                                            {"id": 2, "name": "Service 2", "playing": True}])
        self.assertEqual(found["details"][0], "2 services: Test, Service 2")
        # An engine older than pull request 6e, or malformed entries.
        self.assertEqual((self.found["beforeServices"]["drm"]["services"],
                          self.found["beforeServices"]["drm"]["service"]), ([], None))
        self.assertEqual(self.found["badServices"]["drm"]["services"], [{"id": 0, "label": "Test"},
                                                                         {"id": 1, "label": None}])
        self.assertIsNone(self.found["badServices"]["drm"]["service"])
        self.assertEqual(self.found["badServices"]["choices"][0]["playing"], False)
        # Not while searching.
        self.assertEqual(self.found["searching"]["choices"], [])

    def test_the_data_that_the_station_sends(self):
        found = self.found["withData"]
        self.assertEqual(found["drm"]["journaline"], [{"service": 0, "label": "Test", "entry": 0, "objects": 3,
                                                       "revision": 5}])
        self.assertEqual(found["data"], "Data: Journaline, Slideshow; also Broadcast website, not shown")
        self.assertIn(found["data"], found["details"])
        self.assertTrue(found["pages"])
        self.assertEqual((self.found["otherData"]["data"], self.found["otherData"]["pages"]),
                         ("Data: Broadcast website, not shown", False))
        self.assertEqual((self.found["playing"]["data"], self.found["playing"]["pages"]), ("", False))
        # An engine older than pull request 7a, or malformed entries.
        self.assertEqual((self.found["playing"]["drm"]["applications"], self.found["playing"]["drm"]["journaline"]),
                         ([], []))
        self.assertEqual(self.found["badData"]["drm"]["applications"], [])
        self.assertEqual(self.found["badData"]["drm"]["journaline"], [{"service": 0, "label": None, "entry": 0,
                                                                       "objects": 2, "revision": 1}])
        # Not while searching.
        self.assertFalse(self.found["searching"]["pages"])

    def test_the_slideshow_that_the_station_sends(self):
        found = self.found["withSlides"]
        self.assertEqual(found["drm"]["slideshow"], [{"service": 0, "label": "Test", "id": 4, "kind": "png",
                                                      "refused": False}])
        refused = self.found["refusedSlide"]
        self.assertEqual((refused["data"], refused["slides"], refused["show"]),
                         ("Data: Slideshow (image format not shown)", False, ""))
        self.assertEqual(found["data"], "Data: Slideshow")
        self.assertEqual((found["pages"], found["slides"], found["show"]), (False, True, "Show the slideshow"))
        self.assertEqual(self.found["both"]["data"], "Data: Journaline, Slideshow")
        self.assertEqual(self.found["both"]["show"], "Show the pages and the slideshow")
        self.assertEqual(self.found["withData"]["show"], "Show the pages")
        self.assertEqual(self.found["playing"]["show"], "")
        # An engine older than pull request 7b, or malformed entries.
        self.assertEqual(self.found["playing"]["drm"]["slideshow"], [])
        self.assertEqual(self.found["badSlides"]["drm"]["slideshow"], [{"service": 0, "label": None, "id": 2,
                                                                         "kind": "png", "refused": False}])
        self.assertFalse(self.found["searching"]["slides"])

    def test_stream_decodes_it_and_ignores_what_it_cannot_read(self):
        self.assertEqual(self.found["fromStream"], self.found["playing"]["drm"])
        self.assertEqual(self.found["fromStream"]["snrDb"], 17)
        self.assertIsNone(self.found["olderEngine"])
        self.assertIsNone(self.found["malformed"])


if __name__ == "__main__":
    unittest.main()
