"""Checks of what FT8, FT4 and WSPR's tab says beyond the other plugins'
(ft8tab.js), a typed module, without a browser: Node.js runs a script that
imports it from the interface's folder and prints what it gives, as JSON;
its slots, clock and channels against the plugin's. Skipped where Node.js
is not installed; GitHub's runners and the type check's job have it."""

import json
import shutil
import subprocess
import unittest

from radiolack.plugins import ft8plugin
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

SCRIPT = """
const t = await import(process.argv[1]);
const shapes = await import(process.argv[2]);
const NOW = Date.UTC(2026, 11, 21, 12, 4, 49) / 1000;
const channel = (label, dialHz) => ({ frequencyHz: dialHz + 1500, widthHz: 3200, rateHz: 12000, label, cost: 1 });
const CHANNELS = [channel('WSPR', 50293000), channel('FT8', 50313000), channel('FT4', 50318000),
  channel('FT8', 14074000)];
const SPAN = { centreHz: 50200000, rateHz: 1024000 };
// 160, 80 and 40 m within 6 MS/s, as the band plans name them: eight frequencies, six decoded.
const WIDE = [channel('WSPR', 1836600), channel('FT8', 1840000), channel('WSPR', 3568600), channel('FT8', 3573000),
  channel('FT4', 3575000), channel('WSPR', 7038600), channel('FT4', 7047500), channel('FT8', 7074000)];
const WIDE_SPAN = { centreHz: 4080000, rateHz: 6000000 };
const state = (fields) => ({ id: 'ft8', state: 'running', why: null, settings: { listen: 'channels', ft8: true,
  wspr: true }, lostS: 0, frequencyHz: null, input: 'channels', channel: null, channels: CHANNELS, fromPlan: [],
  journal: null, journalStopped: null, outputs: [], refused: 0, imageProblem: null, recording: null, channelIq: null,
  channelIqStopped: null, hop: null, ...fields });
const hopping = { listen: 'channels', ft8: true, wspr: true, hopping: true };
const held = (fields) => ({ band: '40 m', next: '20 m', nextS: Date.UTC(2026, 11, 21, 12, 10) / 1000, skipped: null,
  why: null, reserveWhy: null, ...fields });
const message = (timeS, dt, callsign) => ({ sequence: 0, timeS, fields: { dt_s: dt, callsign } });
const signals = [9, 0.6, 0.2, 0.4, 0.3, 0.5].map((dt, i) => message(NOW - 15 + i, dt, `Q${i}AB`));
const entity = (key, fields) => ({ key, firstS: 1, lastS: 2, news: 1, fields });
console.log(JSON.stringify({
  constants: { id: t.FT8_ID, slots: t.SLOT_S, window: t.CLOCK_WINDOW_S, count: t.CLOCK_COUNT,
    centre: t.AUDIO_CENTRE_HZ, limits: t.CLOCK_LIMIT_S, quiet: t.QUIET_S, hidden: t.HIDDEN_S },
  slots: [t.slotAt('FT8', NOW), t.slotAt('WSPR', NOW), t.slotAt('FT8', NOW - 4), t.slotAt('FT4', NOW),
    t.slotAt('FT4', NOW + 4)],
  offsets: [t.clockOffset(signals, NOW), t.clockOffset(signals.slice(4), NOW),
    t.clockOffset([message(NOW - 200, 0.1, 'Q7OLD'), ...signals.slice(4), message(NOW, 0.1, 'Q4AB'),
      message(NOW, 0.1), message(NOW, NaN, 'Q8NO'), { sequence: 0, timeS: NOW, fields: { callsign: 'Q9NO' } },
      message(NOW + 3600, 0.1, 'Q6SET')], NOW),
    t.clockOffset([message(NOW - 30, 5, 'Q5AB'), message(NOW - 20, 5, 'Q5AB'), ...signals.slice(3)], NOW)],
  clocks: [{ offsetS: 0.4, count: 12 }, { offsetS: -0.36, count: 5 }, { offsetS: 2.6, count: 9 },
    { offsetS: -2.04, count: 9 }, { offsetS: 2, count: 3 }].map(t.clockText),
  wide: [t.slotsLine(state({ channels: WIDE }), signals, WIDE_SPAN, NOW), t.headWhere(state({ channels: WIDE }), WIDE_SPAN),
    // Those left out are of a mode that no other channel decodes: its slot does not show.
    t.slotsLine(state({ channels: [...WIDE.filter((one) => one.label !== 'FT4'), channel('FT4', 7047500)] }), signals,
      WIDE_SPAN, NOW).slots.map((slot) => slot.mode)],
  // The line drawn every second, `shown` for so many seconds after a time before NOW: each advice, with the second it
  // came at. A pause leaves it undrawn.
  quiet: [
    [[301, state({})], [1, state({}), signals.slice(0, 1)], [302, state({})]],
    [[600, state({ state: 'waiting' })], [302, state({})], [1, state({ state: 'waiting' })], [300, state({})]],
    // Stopped, off or on a recording, then running again.
    [[300, state({})], [1, undefined], [300, state({})], [1, state({ state: 'stopped' })], [300, state({})],
      [1, state({ recording: { name: 'r', seconds: 1, read: 0, ended: false } })], [302, state({})]],
    // Five seconds between two drawings, then six, and the clock set back an hour.
    [[200, state({})], { pause: 4 }, [98, state({})], { pause: 5 }, [300, state({})], { pause: -3600 }, [302, state({})]],
    [[302, state({ channels: [channel('FT4', 50318000)] })]],
    [[302, state({ input: 'vfo', settings: { ft8: true, ft4: true, wspr: false } })],
      [1, state({ input: 'vfo', settings: { ft8: false, ft4: false, wspr: false } })],
      [1, state({ channels: [channel('FT8', 14074000)] })], [1, state({ channels: WIDE }), [], WIDE_SPAN]],
  ].map((steps) => {
    t.slotsLine(undefined, [], null, NOW);
    let nowS = NOW, drawn = 0, last = null;
    const advices = [];
    for (const step of steps) {
      if (!Array.isArray(step)) { nowS += step.pause; continue; }
      const [seconds, shown, messages, span] = step;
      for (let second = 0; second < seconds; second += 1, nowS += 1, drawn += 1) {
        const advice = t.slotsLine(shown, messages ?? [], span ?? SPAN, nowS)?.advice ?? null;
        if (advice !== last) advices.push([drawn, advice]);
        last = advice;
      }
    }
    return advices;
  }),
  lines: [
    t.slotsLine(state({}), signals, SPAN, NOW),
    t.slotsLine(state({ state: 'waiting', why: 'none of its channels lies within the span' }), [],
      { centreHz: 145e6, rateHz: 2.4e6 }, NOW),
    t.slotsLine(state({ input: 'vfo', settings: { listen: 'vfo', ft8: true, ft4: false, wspr: false } }), [], null,
      NOW),
    t.slotsLine(state({ settings: { listen: 'channels', ft8: false, ft4: true, wspr: true },
      channels: CHANNELS.filter((one) => one.label !== 'FT8') }), [], SPAN, NOW),
    t.slotsLine(state({ state: 'off' }), [], SPAN, NOW), t.slotsLine(undefined, [], SPAN, NOW),
    t.slotsLine(state({ recording: { name: 'r', seconds: 1, read: 0, ended: false } }), [], SPAN, NOW)],
  hops: [
    t.hopText(state({ settings: hopping, hop: held({}) })),
    t.hopText(state({ settings: hopping, hop: held({ skipped: '30 m', why: "outside the receiver's range" }) })),
    t.hopText(state({ settings: hopping, hop: held({ next: null, nextS: null }) })),
    t.hopText(state({ settings: hopping, hop: held({ band: null, next: null, nextS: null }) })),
    t.hopText(state({ settings: hopping })), t.hopText(state({ hop: held({}) }))],
  hopLine: t.slotsLine(state({ settings: hopping, hop: held({}) }), [], SPAN, NOW).hop,
  heads: [t.headWhere(state({}), SPAN), t.headWhere(state({ channels: CHANNELS.slice(0, 1) }), SPAN),
    t.headWhere(state({}), null), t.headWhere(state({ input: 'vfo' }), SPAN), t.headWhere(undefined, SPAN)],
  legend: t.legendItems([
    entity('A', { mode: 'FT8', shape: 'point', band: '6 m', colour: 'band-6m' }),
    entity('B', { mode: 'WSPR', shape: 'diamond', band: '20 m', colour: 'band-20m' }),
    entity('C', { mode: 'FT8', shape: 'point', band: '6 m', colour: 'band-6m' }),
    entity('D', { mode: 'FT8', shape: 'point', dial_hz: 1 }), entity('E', { band: '3 m', colour: 'nothing' }),
    entity('F', { mode: 'FT4', shape: 'square', band: '6 m', colour: 'band-6m' })]),
  empty: t.legendItems([]),
  shapes: { point: shapes.SHAPES.point.path, square: shapes.SHAPES.square.path, diamond: shapes.SHAPES.diamond.path,
    text: shapes.COLOURS.default,
    '6m': shapes.COLOURS['band-6m'], '20m': shapes.COLOURS['band-20m'] },
}));
"""


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class Ft8TabTest(unittest.TestCase):
    """ft8tab.js, run in Node.js."""

    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "ft8tab.js").as_uri(),
                               (WEB_DIR / "shapes.js").as_uri()],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_its_constants_are_the_plugin_s(self):
        constants = self.found["constants"]
        self.assertEqual(constants["id"], ft8plugin.ID)
        self.assertEqual(constants["slots"], {mode: slot.period_s for mode, slot in ft8plugin.SLOTS.items()})
        self.assertEqual((constants["window"], constants["count"], constants["centre"]),
                         (ft8plugin.OFFSET_S, ft8plugin.OFFSET_COUNT, ft8plugin.AUDIO_CENTRE_HZ))
        self.assertEqual(constants["limits"], {mode: slot.search_s for mode, slot in ft8plugin.SLOTS.items()})
        # Long enough for two slots of every mode, whole, wherever in one the plugin starts.
        self.assertGreaterEqual(constants["quiet"], 2.5 * max(slot.period_s for slot in ft8plugin.SLOTS.values()))
        # pane.js draws the line every second: a late second or two is no pause.
        self.assertRegex((WEB_DIR / "pane.js").read_text(), r"setInterval\(.*#drawHead\(\).*, 1000\);")
        self.assertGreaterEqual(constants["hidden"], 3)

    def test_each_mode_s_slot_of_utc(self):
        # 12:04:49 UTC: FT8's slot of 12:04:45, 4 s gone of 15; WSPR's of 12:04, 49 s gone of 120; FT4's of
        # 12:04:45, 4 s gone of 7.5, then at 12:04:53, its slot of 12:04:52.5, named to the half second.
        self.assertEqual(self.found["slots"], [
            {"mode": "FT8", "text": "FT8 12:04:45", "share": 4 / 15, "left": "11 s"},
            {"mode": "WSPR", "text": "WSPR 12:04", "share": 49 / 120, "left": "71 s"},
            {"mode": "FT8", "text": "FT8 12:04:45", "share": 0, "left": "15 s"},
            {"mode": "FT4", "text": "FT4 12:04:45", "share": 4 / 7.5, "left": "4 s"},
            {"mode": "FT4", "text": "FT4 12:04:52.5", "share": 0.5 / 7.5, "left": "7 s"}])

    def test_the_clock_s_offset_is_the_median_of_the_stations_latest(self):
        offsets = self.found["offsets"]
        # Six stations: the median of the two in the middle, the one far off weighing no more than another.
        self.assertAlmostEqual(offsets[0]["offsetS"], 0.45)
        self.assertEqual(offsets[0]["count"], 6)
        # Two stations, however many messages they sent: none. An old one, one without a call sign or a time
        # offset, and one dated an hour after now, before the clock was set, add nothing.
        self.assertEqual(offsets[1:3], [None, None])
        # Three stations, one heard three times: its latest alone.
        self.assertEqual(offsets[3], {"offsetS": 0.4, "count": 3})

    def test_the_clock_in_words_amber_beyond_two_seconds(self):
        self.assertEqual(self.found["clocks"], [
            {"text": "Clock +0.4 s on 12 stations", "warn": False},
            {"text": "Clock −0.4 s on 5 stations", "warn": False},
            {"text": "Clock +2.6 s, corrected · set the computer's time", "warn": True},
            {"text": "Clock −2.0 s, corrected · set the computer's time", "warn": True},
            {"text": "Clock +2.0 s on 3 stations", "warn": False}])

    def test_more_frequencies_within_the_span_than_it_decodes_at_once(self):
        line, head, modes = self.found["wide"]
        self.assertEqual(line["advice"], "6 of the 8 frequencies in the span are decoded: untick a mode for the others.")
        self.assertEqual([slot["mode"] for slot in line["slots"]], ["FT8", "FT4", "WSPR"])
        # The head names those decoded alone, the first of the plugins state's.
        self.assertEqual(head, "WSPR 1.8366 · FT8 1.840 · WSPR 3.5686 · FT8 3.573 · FT4 3.575 · WSPR 7.0386 MHz")
        self.assertEqual(modes, ["FT8", "WSPR"])

    def test_nothing_decoded_for_long_says_what_may_keep_it_away(self):
        quiet = "Nothing decoded yet: a quiet band, or the computer's clock more than {} s off."
        far, half = quiet.format(2.5), quiet.format(1.25)
        messages, waiting, again, hidden, ft4, vfo = self.found["quiet"]
        # Beyond five minutes without a message, not at five; one heard, then none, as after a start: from there.
        self.assertEqual(messages, [[603, far]])
        # From the first line that shows it running, not while it waits.
        self.assertEqual(waiting, [[901, far], [902, None]])
        # A stop, seen or not, or a recording starts the count again.
        self.assertEqual(again, [[1204, far]])
        # Not drawn for more than five seconds, its tab hidden or the plugin stopped, it starts again, as it does
        # when the clock goes back.
        self.assertEqual(hidden, [[297, far], [298, None], [899, far]])
        self.assertEqual(ft4, [[301, half]])            # FT4 alone allows half as much
        self.assertEqual(vfo, [
            [301, far],
            [302, None],        # no mode ticked on the VFO: nothing to decode, which its boxes show
            # None of its frequencies within the span: what to do about that alone.
            [303, "No FT8, FT4 or WSPR frequency of the band plan within the span: tune to one, or Listen to the VFO."],
            [304, far]])        # more frequencies than it decodes too: what keeps every message away comes first

    def test_the_line_under_the_head(self):
        lines = self.found["lines"]
        # Every mode within the span, and the clock once enough stations are heard.
        self.assertEqual([slot["text"] for slot in lines[0]["slots"]], ["FT8 12:04:45", "FT4 12:04:45", "WSPR 12:04"])
        self.assertEqual((lines[0]["clock"], lines[0]["advice"]),
                         ({"text": "Clock +0.5 s on 6 stations", "warn": False}, None))
        # None of its frequencies within the span: what to do instead.
        self.assertEqual(lines[1], {"slots": [], "clock": None, "hop": None, "advice": (
            "No FT8, FT4 or WSPR frequency of the band plan within the span: tune to one, or Listen to the VFO.")})
        # On the VFO, the modes ticked, wherever it is; on its channels, those of the channels within the span,
        # which the engine names for the modes ticked alone.
        self.assertEqual([slot["mode"] for slot in lines[2]["slots"]], ["FT8"])
        self.assertIsNone(lines[2]["advice"])
        self.assertEqual([slot["mode"] for slot in lines[3]["slots"]], ["FT4", "WSPR"])
        # Off, unknown, or on a recording, whose slots are not the clock's: no line.
        self.assertEqual(lines[4:], [None, None, None])

    def test_the_band_hopping_in_words(self):
        unreserved = {"text": "Band hopping moves a receiver reserved for it alone: stop, then start it reserved.",
                      "warn": True}
        self.assertEqual(self.found["hops"], [
            {"text": "Hopping: 40 m, 20 m at 12:10", "warn": False},
            # A band that the receiver refused, in amber, the receiver staying on the band before.
            {"text": "Hopping: 40 m, 30 m skipped: outside the receiver's range, 20 m at 12:10", "warn": True},
            # A band ticked alone: nothing follows.
            {"text": "Hopping: 40 m", "warn": False},
            # Without a reserved receiver, the box moves nothing: the line says so.
            unreserved, unreserved,
            # The box off: no words.
            None])
        self.assertEqual(self.found["hopLine"], {"text": "Hopping: 40 m, 20 m at 12:10", "warn": False})

    def test_the_head_names_the_frequencies_within_the_span(self):
        self.assertEqual(self.found["heads"], ["WSPR 50.293 · FT8 50.313 · FT4 50.318 MHz", "WSPR 50.293 MHz", None,
                                               None, None])

    def test_the_legend_names_the_bands_heard_then_the_modes(self):
        shapes = self.found["shapes"]
        self.assertEqual(self.found["legend"], [
            {"kind": "band", "label": "20 m", "colour": shapes["20m"], "path": ""},
            {"kind": "band", "label": "6 m", "colour": shapes["6m"], "path": ""},
            {"kind": "mode", "label": "FT8", "colour": shapes["text"], "path": shapes["point"]},
            {"kind": "mode", "label": "FT4", "colour": shapes["text"], "path": shapes["square"]},
            {"kind": "mode", "label": "WSPR", "colour": shapes["text"], "path": shapes["diamond"]}])
        self.assertEqual(self.found["empty"], [])


if __name__ == "__main__":
    unittest.main()
