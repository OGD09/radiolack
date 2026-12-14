"""Checks of the voice in the interface (voicecapture.js, voice.js and
stream.js's hello, docs/design/outputs-and-transmit.md, Part 3, The voice's
interface and The voice's safeguards, 1 and 2): the capture refuses first
while the hello's ``transmit`` is false and never asks a stand-in for the
browser's media devices for the microphone; past the gate, on that
stand-in alone, it would ask for audio without video and send blocks of
12 kHz as the protocol's kind 4; only voicecapture.js names the browser's
microphone call; TX's note, the line of where it would transmit, against
the engine's ``voice.planned`` on the shipped band plans, and the greyed
values. Node.js runs scripts that import the interface's modules and print
what they give, as JSON; no real microphone opens. Skipped where Node.js
is not installed."""

import json
import shutil
import subprocess
import unittest

from radiolack import bandplan, voice
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

CAPTURE = """
const web = process.argv[1];
const capture = await import(new URL('voicecapture.js', web));
const calls = { media: [], connect: 0, sent: [], stopped: 0, levels: [] };
const devices = { getUserMedia: async (constraints) => {
  calls.media.push(constraints);
  return { getTracks: () => [{ stop: () => { calls.stopped += 1; } }] };
} };
let deliver = null;
const host = (transmit) => ({
  transmit: () => transmit, devices: () => devices,
  connect: async (stream, onBlock) => { calls.connect += 1; deliver = onBlock; return () => {}; },
  send: (frame) => calls.sent.push(Array.from(new Uint8Array(frame))),
  level: (db) => calls.levels.push(db),
});
const shut = new capture.VoiceCapture(host(false));
const refused = await shut.start();
const shutOpen = shut.open;
const before = { media: calls.media.length, connect: calls.connect };
// Past the gate, on the stand-in alone.
const open = new capture.VoiceCapture(host(true));
const opened = await open.start();
const rate = 48000;
const tone = (hz, count, start) => Float32Array.from({ length: count }, (_, i) => 0.5 * Math.sin(2 * Math.PI * hz * (start + i) / rate));
for (let block = 0; block < 10; block++) deliver(tone(1000, 960, block * 960), rate);
open.stop();
const frames = calls.sent.map((bytes) => {
  const view = new DataView(Uint8Array.from(bytes).buffer);
  return { kind: view.getUint8(0), version: view.getUint8(1), reserved: view.getUint16(2, true),
    position: view.getUint32(4, true), count: (bytes.length - 8) / 2 };
});
const level = (hz, inputRate) => {
  const down = new capture.Downsampler(inputRate);
  const input = Float32Array.from({ length: inputRate }, (_, i) => Math.sin(2 * Math.PI * hz * i / inputRate));
  const out = down.process(input);
  let peak = 0;
  for (let i = 2000; i < out.length; i++) peak = Math.max(peak, Math.abs(out[i]));
  return { peak, count: out.length };
};
console.log(JSON.stringify({
  refused, shutOpen, before, opened, media: calls.media, connect: calls.connect, stopped: calls.stopped,
  frames, levels: calls.levels.slice(-1).map(String),
  passband: level(1000, 48000), stop44: level(7000, 44100), pass44: level(2500, 44100), stop48: level(9000, 48000),
  frame: Array.from(new Uint8Array(capture.voiceFrame([0, 0.5, -1, 1], 2 ** 32 + 7))),
  low: (() => { try { new capture.Downsampler(8000); return 'built'; } catch (error) { return error.name; } })(),
}));
"""

VIEW = """
const { readFileSync } = await import('node:fs');
const web = process.argv[1];
const { parseBandPlan } = await import(new URL('bandplan.js', web));
const view = await import(new URL('voice.js', web));
const { decodeVoice } = await import(new URL('stream.js', web));
const MODES = ['NFM', 'AM', 'SAM', 'USB', 'LSB', 'CW', 'WFM', 'DRM'];
const input = JSON.parse(process.argv[2]);
const defaults = decodeVoice(input.voice);
const lines = input.cases.map(([plan, hz, settings]) => view.transmitLine(hz,
  { ...defaults.settings, ...settings }, parseBandPlan(JSON.parse(readFileSync(new URL(`bandplan-${plan}.json`, web), 'utf8')), MODES)));
console.log(JSON.stringify({
  defaults, lines,
  notes: ['NFM', 'WFM'].map(view.txNote),
  values: input.values.map(([key, value]) => view.valueText(key, value)),
  malformed: [null, 3, {}, { settings: {}, identification: {}, choices: [] }].map(decodeVoice),
  dropped: decodeVoice({ settings: { a: 1, b: [1], c: NaN }, identification: {}, choices: { x: [1, 'a', null], y: 2, z: 'no' } }),
}));
"""


def megahertz(hz: float) -> str:
    """As frequency.js's formatFrequency writes it."""
    whole = round(hz)
    decimals = f"{whole % 1_000_000:06d}"
    for _ in range(3):
        if decimals.endswith("0") and len(decimals) > 3:
            decimals = decimals[:-1]
    return f"{whole // 1_000_000}.{decimals}"


def node(script: str, *args: str) -> dict:
    result = subprocess.run([NODE, "--input-type=module", "-e", script, WEB_DIR.as_uri() + "/", *args],
                            capture_output=True, text=True, timeout=60, check=True)
    return json.loads(result.stdout)


@unittest.skipUnless(NODE, "Node.js is not installed")
class CaptureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = node(CAPTURE)

    def test_it_refuses_first_and_asks_for_nothing_while_the_gate_is_shut(self):
        self.assertEqual(self.out["refused"], "Radiolack does not transmit")
        self.assertFalse(self.out["shutOpen"])
        self.assertEqual(self.out["before"], {"media": 0, "connect": 0})

    def test_past_the_gate_it_asks_for_audio_alone_and_closes_it(self):
        self.assertIsNone(self.out["opened"])
        (constraints,) = self.out["media"]
        self.assertIs(constraints["video"], False)
        self.assertEqual(constraints["audio"]["channelCount"], 1)
        self.assertEqual((self.out["connect"], self.out["stopped"]), (1, 1))
        self.assertEqual(self.out["levels"], ["-Infinity"])      # the meter empty once closed

    def test_its_frames_are_the_protocol_s_kind_4_at_12_khz(self):
        frames = self.out["frames"]
        self.assertTrue(frames)
        self.assertEqual({(frame["kind"], frame["version"], frame["reserved"]) for frame in frames}, {(4, 1, 0)})
        positions = [frame["position"] for frame in frames]
        self.assertEqual(positions, [sum(frame["count"] for frame in frames[:i]) for i in range(len(frames))])
        self.assertAlmostEqual(sum(frame["count"] for frame in frames), 2400, delta=20)   # 0.2 s at 12 kHz
        self.assertEqual(self.out["frame"], [4, 1, 0, 0, 7, 0, 0, 0, 0, 0, 0, 64, 0, 128, 255, 127])

    def test_the_downsampler_keeps_the_voice_and_takes_what_would_fold(self):
        self.assertAlmostEqual(self.out["passband"]["peak"], 1.0, delta=0.02)
        self.assertAlmostEqual(self.out["passband"]["count"], 12_000, delta=20)
        self.assertAlmostEqual(self.out["pass44"]["peak"], 1.0, delta=0.02)
        self.assertLess(self.out["stop44"]["peak"], 0.02)
        self.assertLess(self.out["stop48"]["peak"], 0.02)
        self.assertEqual(self.out["low"], "RangeError")


class OnlyTheCaptureNamesTheMicrophoneTest(unittest.TestCase):
    def test_only_voicecapture_names_it(self):
        named = sorted(path.name for path in WEB_DIR.rglob("*") if path.is_file()
                       and path.suffix in (".js", ".html") and "getUserMedia" in path.read_text(encoding="utf-8"))
        self.assertEqual(named, ["voicecapture.js"])

    def test_its_start_refuses_first(self):
        text = (WEB_DIR / "voicecapture.js").read_text(encoding="utf-8")
        body = text[text.index("  async start() {"):]
        self.assertTrue(body.splitlines()[1].strip() == "if (!this.#host.transmit()) return REFUSED;")


@unittest.skipUnless(NODE, "Node.js is not installed")
class ViewTest(unittest.TestCase):
    HELLO = {"settings": voice.VOICE.describe(), "identification": voice.IDENTIFICATION.describe(),
             "choices": voice.choices()}
    CASES = [("europe", 145_612_500, {}), ("france", 438_700_000, {}), ("americas", 146_700_000, {}),
             ("europe", 145_500_000, {}), ("asia-pacific", 29_640_000, {}),
             ("europe", 145_612_500, {"shift": "none"}), ("europe", 433_000_000, {"shift": "typed", "shift_hz": 1_600_000})]
    VALUES = [["longest_s", 180.0], ["longest_s", 90.0], ["tone_hz", None], ["tone_hz", 88.5], ["through", None],
              ["deviation_hz", 2500.0], ["shift", "automatic"], ["push", "toggle"], ["interval_min", 10],
              ["form", "blink"], ["when", "end"], ["cw_level_db", -6.0], ["log_format", "csv"], ["reminder", True]]

    @classmethod
    def setUpClass(cls):
        cls.out = node(VIEW, json.dumps({"voice": cls.HELLO, "cases": cls.CASES, "values": cls.VALUES}))

    def test_the_hello_s_voice_reads_as_sent(self):
        self.assertEqual(self.out["defaults"], json.loads(json.dumps(self.HELLO)))
        self.assertEqual(self.out["malformed"], [None, None, None, None])
        self.assertEqual(self.out["dropped"], {"settings": {"a": 1}, "identification": {},
                                               "choices": {"x": [1, "a"], "y": 2}})

    def test_the_line_says_where_the_engine_would_transmit(self):
        for (plan, hz, settings), line in zip(self.CASES, self.out["lines"]):
            with self.subTest(plan=plan, hz=hz, settings=settings):
                planned = voice.planned(hz, "NFM", voice.VoiceSettings(**settings), bandplan.load_plan(plan))
                self.assertTrue(line.startswith(f"TX {megahertz(planned.frequency_hz)} MHz"), line)
        self.assertEqual(self.out["lines"], [
            "TX 145.0125 MHz: the repeater's input, \u2212600 kHz",
            "TX 431.100 MHz: the repeater's input, \u22127.6 MHz",
            "TX 146.100 MHz: the repeater's input, \u2212600 kHz",
            "TX 145.500 MHz, simplex",
            "TX 29.640 MHz: the band plan gives no shift for this repeater output, simplex",
            "TX 145.6125 MHz, simplex",
            "TX 434.600 MHz, +1.6 MHz"])

    def test_the_note_and_the_values(self):
        self.assertEqual(self.out["notes"], ["Off: Radiolack does not transmit.",
                                             "Off: Radiolack does not transmit. WFM does not transmit: NFM, USB, "
                                             "LSB and AM do."])
        self.assertEqual(self.out["values"], ["3 min", "1 min 30 s", "None", "88.5 Hz", "The receiver shown",
                                              "2.5 kHz", "Automatic", "Toggle", "10 min",
                                              "Call sign blinking beside TX", "At the end of each transmission",
                                              "-6 dB", "CSV", "On"])


if __name__ == "__main__":
    unittest.main()
