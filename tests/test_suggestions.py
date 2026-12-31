"""Checks of the suggestion (suggestions.js, docs/design/plugins.md, The
suggestion) on the shipped band plans and the shipped plugins' hello: which
plugins it offers for a span and a VFO, on which entry, what a press sets,
and the card of a plugin that takes the whole receiver; and the band plan's
`decoder` as bandplan.js reads it. Node.js runs a script that imports the
interface's modules and prints what they give, as JSON. Skipped where
Node.js is not installed; GitHub's runners and the type check's job have
it."""

import json
import shutil
import subprocess
import unittest

from radiolack.bandplan import load_plan
from radiolack.plugins import adsb, ais, aprs, faxplugin, ft8plugin, ism, lora, navtexplugin, pagers, sstvplugin
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

# FT8's and WSPR's dials, in Hz, in frequency order (QST, October 2017, Table 1).
FT8_DIALS = sorted([1_840_000, 3_573_000, 7_074_000, 10_136_000, 14_074_000, 18_100_000, 21_074_000, 24_915_000,
                    28_074_000, 50_313_000, 1_836_600, 3_568_600, 7_038_600, 10_138_700, 14_095_600, 18_104_600,
                    21_094_600, 24_924_600, 28_124_600, 50_293_000])
# FT4's dials ("The FT4 Protocol for Digital Contesting", 2019), but 80, 40 and 20 m's, WSJT-X's (band-plan.md).
FT4_DIALS = [3_575_000, 7_047_500, 10_140_000, 14_080_000, 18_104_000, 21_140_000, 24_919_000, 28_180_000,
             50_318_000, 144_170_000]
WEAK_DIALS = sorted(FT8_DIALS + FT4_DIALS)

# The ISM sensors' channel as the plugins state gives it, 250 kHz, then 1 MHz for the meters.
ISM_CHANNEL = {"widthHz": 220_000.0, "rateHz": 250_000.0}
ISM_WIDE = {"widthHz": 880_000.0, "rateHz": 1_000_000.0}

# LoRa's channels as the plugins state gives them, by default.
LORA_CHANNELS = [{"frequencyHz": each.frequency_hz, "widthHz": each.width_hz, "rateHz": each.rate_hz,
                  "label": each.label} for each in lora.PLUGIN.channels(
                      {setting.key: setting.default for setting in lora.SETTINGS},
                      load_plan("europe").decoder_frequencies("lora"))]

# NAVTEX's too.
NAVTEX_CHANNELS = [{"frequencyHz": each.frequency_hz, "widthHz": each.width_hz, "rateHz": each.rate_hz,
                    "label": each.label} for each in navtexplugin.PLUGIN.channels(
                        navtexplugin.PLUGIN.defaults(), load_plan("europe").decoder_frequencies("navtex"))]

SCRIPT = """
const { readFileSync } = await import('node:fs');
const web = process.argv[1];
const { parseBandPlan } = await import(new URL('bandplan.js', web));
const { decodePlugins } = await import(new URL('stream.js', web));
const g = await import(new URL('suggestions.js', web));
const MODES = ['NFM', 'AM', 'SAM', 'USB', 'LSB', 'CW', 'WFM'];
const plan = (id) => parseBandPlan(JSON.parse(readFileSync(new URL(`bandplan-${id}.json`, web), 'utf8')), MODES);
const plugins = decodePlugins([ADSB_ENTRY, APRS_ENTRY]);
const sstv = decodePlugins([SSTV_ENTRY])[0];
const ism = decodePlugins([ISM_ENTRY])[0];
const ais = decodePlugins([AIS_ENTRY])[0];
const pagers = decodePlugins([PAGERS_ENTRY])[0];
const ft8 = decodePlugins([FT8_ENTRY])[0];
const lora = decodePlugins([LORA_ENTRY])[0];
const navtex = decodePlugins([NAVTEX_ENTRY])[0];
const fax = decodePlugins([FAX_ENTRY])[0];
const one = (id, fields = {}) => ({ id, state: 'off', why: null, settings: {}, lostS: 0, frequencyHz: null,
  input: null, fromPlan: [], journal: null, journalStopped: null, ...fields });
const state = (fields = {}, holder = null) => ({ holder, plugins: [one('adsb', fields.adsb),
  one('aprs', { settings: { listen: 'channel', frequency_hz: 144800000, width: '12.5' }, ...fields.aprs })] });
const reach = (centreHz, vfoHz = centreHz, rateHz = 2400000) => ({ centreHz, rateHz, vfoHz });
const europe = g.decodedEntries(plan('europe'));
const asia = g.decodedEntries(plan('asia-pacific'));
const ids = (list) => list.map((s) => [s.id, s.press, s.frequencyHz]);
const throws = (decoder) => {
  try {
    parseBandPlan({ format: 2, name: 'T', types: { a: '#123456' },
      bands: [{ from: 1, to: 10, name: 'B', type: 'a', decoder }], channels: [], spots: [] }, MODES);
    return false;
  } catch { return true; }
};
// The satellites listed: the ISS's SSTV and voice downlinks.
const downlink = (frequencyHz, use) => ({ frequencyHz, direction: 'downlink', mode: 'NFM', use, toneHz: null,
  path: null });
const sky = { celestrak: false, celestrakS: null, celestrakProblem: null, satellites: [{ number: 25544, name: 'ISS',
  own: false, shipped: true, frequencies: [downlink(145800000, 'voice'), downlink(437550000, 'sstv'),
    { ...downlink(437550000, 'sstv'), direction: 'uplink' }], elements: null }] };
// A plugin of the VFO's audio, the first: a test's own, on entries of its own.
const audio = { ...plugins[1], id: 'audio', name: 'Audio', input: 'audio', inputs: ['audio'], suggested: {},
  settings: [] };
const decodedAudio = [...europe, { decoder: 'audio', from: 144850000, to: 144850000, f: 144850000, type: '' }];
console.log(JSON.stringify({
  entries: europe.map((d) => [d.decoder, d.from, d.to, d.f, d.type]),
  wrongDecoders: ['', '9a', 'a-b', 3].map(throws).concat([throws(undefined), throws('aprs')]),
  within: g.suggestions(europe, plugins, state(), reach(145000000, 145500000)),
  edges: [144800000 + 1200000 - 12500, 144800000 + 1200000 - 12499, 144800000 - 1200000 + 12500]
    .map((centre) => ids(g.suggestions(europe, plugins, state(), reach(centre)))),
  running: ['running', 'waiting', 'stopped'].map((s) => ids(g.suggestions(europe, plugins,
    state({ aprs: { state: s } }), reach(145000000)))),
  audioListen: ids(g.suggestions(europe, plugins, state({ aprs: { settings: { listen: 'audio' } } }),
    reach(145000000))),
  private: ids(g.suggestions(europe, [{ ...plugins[1], family: 'private' }], state(), reach(145000000))),
  none: [ids(g.suggestions(europe, plugins, null, reach(145000000))),
    ids(g.suggestions(europe, plugins, state(), null)), ids(g.suggestions(europe, plugins, state(), reach(1, 1, 0)))],
  satellite: [145000000, 145700000].map((vfo) => g.suggestions(asia, plugins, state(), reach(145300000, vfo))
    .map((s) => [s.frequencyHz, s.settings.width])),
  adsb: [1090000000, 1086500001, 1086500000, 1093499999, 1093500000].map((centre) => g.suggestions(europe, plugins,
    state(), reach(centre)).map((s) => [s.id, s.press, s.frequencyHz, s.settings, s.label, s.title])),
  audio: [144850000, 144850050, 144850051].map((vfo) => ids(g.suggestions(decodedAudio, [...plugins, audio],
    { ...state(), plugins: [...state().plugins, one('audio')] }, reach(145000000, vfo)))),
  sstvEntries: ['europe', 'france', 'americas', 'asia-pacific'].map((id) => g.decodedEntries(plan(id))
    .filter((d) => d.decoder === 'sstv').map((d) => d.f)),
  sstv: [14230000, 14230050, 14230051, 144500000].map((vfo) => g.suggestions(europe, [...plugins, sstv],
    { ...state(), plugins: [...state().plugins, one('sstv')] }, reach(14200000, vfo, 2048000))
    .map((s) => [s.id, s.press, s.frequencyHz, s.settings, s.label, s.title])),
  followed: [[25544, 437550000], [25544, 145800000], [null, 437550000], [99999, 437550000]].map(([number, f]) => {
    const follow = { number, name: 'ISS', frequencyHz: f, mode: 'NFM', dopplerHz: 9000, offsetHz: 0, setS: null,
      ended: null };
    const entries = [...europe, ...g.followedEntries(follow, sky)];
    return g.suggestions(entries, [...plugins, sstv], { ...state(), plugins: [...state().plugins, one('sstv')] },
      reach(437500000, 437550000 + 9000, 2048000)).map((s) => [s.id, s.press, s.frequencyHz, s.label, s.title]);
  }),
  noSky: g.followedEntries({ number: 25544, name: 'ISS', frequencyHz: 437550000, mode: 'NFM', dopplerHz: 0,
    offsetHz: 0, setS: null, ended: null }, null),
  ism: [[ISM_CHANNEL, 433920000 + 402000, 1024000], [ISM_CHANNEL, 433920000 + 402001, 1024000],
    [ISM_CHANNEL, 433920000, 245760], [ISM_WIDE, 433920000 + 72000, 1024000], [ISM_WIDE, 433920000 + 72001, 1024000],
    [null, 433920000 + 499500, 1024000]].map(([channel, centre, rate]) => g.suggestions(europe, [...plugins, ism],
    { ...state(), plugins: [...state().plugins, one('ism', { channel })] }, reach(centre, centre, rate))
    .map((s) => [s.id, s.press, s.frequencyHz, s.label])),
  ais: [[162000000, 2400000], [162300000, 1024000], [162000000 + 1200000 - 40000, 2400000],
    [162000000 + 1200000 - 39999, 2400000], [162000000, 128000], [145000000, 2400000]]
    .map(([centre, rate]) => g.suggestions(europe, [...plugins, ais],
      { ...state(), plugins: [...state().plugins, one('ais', { channel: { widthHz: 80000, rateHz: 144000 } })] },
      reach(centre, centre, rate)).filter((s) => s.id === 'ais')
      .map((s) => [s.id, s.press, s.frequencyHz, s.settings, s.label, s.title])),
  pagersEntries: ['europe', 'france', 'americas', 'asia-pacific'].map((id) => g.decodedEntries(plan(id))
    .filter((d) => d.decoder === 'pagers').map((d) => [d.from, d.to])),
  pagers: [439987500, 931500000].map((vfo) => ids(g.suggestions([...europe, ...g.decodedEntries(plan('americas'))],
    [...plugins, pagers], { ...state(), plugins: [...state().plugins, one('pagers')] }, reach(vfo)))),
  ft8Entries: ['europe', 'france', 'americas', 'asia-pacific'].map((id) => g.decodedEntries(plan(id))
    .filter((d) => d.decoder === 'ft8').map((d) => d.f)),
  // 20 m's FT8 and WSPR within one span, the VFO elsewhere; the span's high edge 12.5 kHz above
  // 160 m's WSPR dial, the lowest; Listen on the VFO; running; no dial within.
  ft8: [[14100000, 14200000, {}], [1836600 + 12500 - 1200000, 1800000, {}],
    [1836600 + 12499 - 1200000, 1800000, {}], [14100000, 14200000, { settings: { listen: 'vfo', wspr: false } }],
    [14100000, 14200000, { state: 'running' }], [12000000, 12000000, {}]]
    .map(([centre, vfo, fields]) => g.suggestions(europe, [...plugins, ft8],
      { ...state(), plugins: [...state().plugins, one('ft8', fields)] }, reach(centre, vfo))
      .filter((s) => s.id === 'ft8').map((s) => [s.press, s.frequencyHz, s.settings, s.label, s.title])),
  // LoRa's channel at 433.775 MHz, 140 kHz wide: whole at the span's low edge, 1 Hz beyond it with 433.900 MHz's
  // within, neither, a rate under its own, and while it runs.
  lora: [[433705000 + 1200000, 2400000, {}], [433705001 + 1200000, 2400000, {}], [436000000, 2400000, {}],
    [433775000, 240000, {}], [434000000, 2400000, { state: 'running' }]]
    .map(([centre, rate, fields]) => g.suggestions(europe, [...plugins, lora],
      { ...state(), plugins: [...state().plugins, one('lora', { channels: LORA_CHANNELS, ...fields })] },
      reach(centre, centre, rate)).filter((s) => s.id === 'lora')
      .map((s) => [s.press, s.frequencyHz, s.settings, s.label, s.title])),
  // The ISM sensors' and LoRa's together, their channels overlapping at 433.9 MHz, the VFO on either's.
  ismBeside: [433920000, 433900000].map((vfo) => g.suggestions(europe, [...plugins, ism, lora],
    { ...state(), plugins: [...state().plugins, one('ism', { channel: ISM_CHANNEL }),
      one('lora', { channels: LORA_CHANNELS })] }, reach(434000000, vfo)).filter((s) => s.id !== 'aprs')
    .map((s) => [s.id, s.frequencyHz, s.label, s.settings])),
  meshAlone: [[869525000, {}], [869525000, { settings: { lora_aprs: true, meshtastic: true } }]].map(([hz, fields]) =>
    g.suggestions(europe, [lora], { ...state(), plugins: [one('lora', { channels: LORA_CHANNELS, ...fields })] },
      reach(hz))),
  loraEdge: g.suggestions(europe.filter((d) => d.f === 433775000), [...plugins, lora],
    { ...state(), plugins: [...state().plugins, one('lora', { channels: LORA_CHANNELS })] }, reach(433705001 + 1200000)),
  // 518 kHz within a span in direct sampling, 4209.5 kHz within another, none.
  navtex: [[612000, 1024000], [4500000, 1024000], [7000000, 2400000]].map(([centre, rate]) => g.suggestions(europe,
    [...plugins, navtex], { ...state(), plugins: [...state().plugins, one('navtex', { channels: NAVTEX_CHANNELS })] },
    reach(centre, centre, rate)).map((s) => [s.id, s.press, s.frequencyHz, s.settings, s.label])),
  // The VFO on a station's dial, on its middle, over 3 kHz off, its channel cut by the span's edge, and the fax running.
  fax: [[7974000, 7878100], [7974000, 7880000], [7974000, 7883100], [8391000, 7880000]].map(([centre, vfo]) =>
    g.suggestions(europe, [...plugins, fax], { ...state(), plugins: [...state().plugins, one('fax')] },
      reach(centre, vfo, 1024000)).map((s) => [s.id, s.press, s.frequencyHz, s.settings, s.label, s.title])),
  faxRuns: g.suggestions(europe, [...plugins, fax], { ...state(), plugins: [...state().plugins,
    one('fax', { state: 'running' })] }, reach(7974000, 7880000, 1024000)).length,
  cards: [[1090000000, true, null], [null, true, null], [1090000000, true, 'APRS'], [1090000000, false, null]]
    .map(([f, tunes, holder]) => g.cardChoices(plugins[0], f, tunes, holder)),
}));
""".replace("ADSB_ENTRY", json.dumps(adsb.PLUGIN.describe())).replace("APRS_ENTRY", json.dumps(aprs.PLUGIN.describe())) \
    .replace("SSTV_ENTRY", json.dumps(sstvplugin.PLUGIN.describe())) \
    .replace("ISM_ENTRY", json.dumps(ism.PLUGIN.describe())) \
    .replace("AIS_ENTRY", json.dumps(ais.PLUGIN.describe())) \
    .replace("PAGERS_ENTRY", json.dumps(pagers.PLUGIN.describe())) \
    .replace("FT8_ENTRY", json.dumps(ft8plugin.PLUGIN.describe())) \
    .replace("LORA_ENTRY", json.dumps(lora.PLUGIN.describe())).replace("LORA_CHANNELS", json.dumps(LORA_CHANNELS)) \
    .replace("NAVTEX_ENTRY", json.dumps(navtexplugin.PLUGIN.describe())) \
    .replace("FAX_ENTRY", json.dumps(faxplugin.PLUGIN.describe())) \
    .replace("NAVTEX_CHANNELS", json.dumps(NAVTEX_CHANNELS)) \
    .replace("ISM_CHANNEL", json.dumps(ISM_CHANNEL)).replace("ISM_WIDE", json.dumps(ISM_WIDE))


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class SuggestionsTest(unittest.TestCase):
    """suggestions.js on the shipped plans and plugins, run in Node.js."""

    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, WEB_DIR.as_uri() + "/"],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.out = json.loads(done.stdout)

    def test_the_plan_s_entries_that_name_a_plugin(self):
        image = [["sstv", f, f, f, "amateur-ssb"] for f in (3_735_000, 7_165_000, 14_230_000, 21_340_000, 28_680_000,
                                                            144_500_000)]
        weak = [["ft8", f, f, f, "amateur-digital"] for f in WEAK_DIALS]
        ships = [["navtex", f, f, f, "maritime"] for f in (490_000, 518_000, 4_209_500)]
        aircraft = [["acars", f, f, f, "aeronautical"] for f in (131_525_000, 131_725_000, 131_825_000,
                                                                 *range(136_675_000, 136_975_001, 25_000))]
        self.assertEqual(self.out["entries"], sorted(image + weak + ships + aircraft, key=lambda entry: entry[1]) + [
            ["aprs", 144_800_000, 144_800_000, 144_800_000, "amateur-digital"],
            ["aprs", 432_500_000, 432_500_000, 432_500_000, "amateur-digital"],
            ["lora", 433_775_000, 433_775_000, 433_775_000, "amateur-digital"],
            ["lora", 433_875_000, 433_875_000, 433_875_000, "licence-free"],
            ["lora", 433_900_000, 433_900_000, 433_900_000, "amateur-digital"],
            ["ism", 433_920_000, 433_920_000, 433_920_000, "licence-free"],
            ["lora", 439_912_500, 439_912_500, 439_912_500, "amateur-digital"],
            ["pagers", 439_987_500, 439_987_500, 439_987_500, "amateur-digital"],
            ["ism", 868_300_000, 868_300_000, 868_300_000, "licence-free"],
            ["ism", 868_950_000, 868_950_000, 868_950_000, "licence-free"],
            ["lora", 869_525_000, 869_525_000, 869_525_000, "licence-free"],
            ["sstv", 1_296_500_000, 1_296_500_000, 1_296_500_000, "amateur-ssb"],
            ["ais", 161_962_500, 162_037_500, None, ""],
            ["adsb", 1_087_700_000, 1_092_300_000, None, ""]])
        # bandplan.js refuses what the engine refuses (bandplan.py).
        self.assertEqual(self.out["wrongDecoders"], [True, True, True, True, False, False])

    def test_a_press_starts_aprs_on_its_channel_of_the_span(self):
        self.assertEqual(self.out["within"], [{
            "id": "aprs", "name": "APRS", "press": "start", "frequencyHz": 144_800_000,
            "settings": {"listen": "channel", "width": "12.5", "frequency_hz": 144_800_000},
            "label": "Decode APRS 144.800", "title": "Start APRS on its channel at 144.800 MHz"}])

    def test_aprs_shows_while_its_channel_fits_in_the_span(self):
        # 12.5 kHz within the span's edges, as the engine's channel_waits asks of the widest channel.
        self.assertEqual(self.out["edges"], [[["aprs", "start", 144_800_000]], [], [["aprs", "start", 144_800_000]]])

    def test_ism_shows_while_its_wider_channel_fits_in_the_span(self):
        # Half the channel that the plugins state gives within the span's edges, and a rate that takes it, as the
        # engine's channel_waits asks: 220 kHz, then the meters' 880 kHz at 1 MS/s; a press starts it at once.
        start = [["ism", "start", 433_920_000, "Decode ISM sensors 433.920"]]
        # Without the field, from an older engine, the shared margin of 12.5 kHz.
        self.assertEqual(self.out["ism"], [start, [], [], start, [], start])

    def test_ais_s_band_brings_its_channel_at_its_centre_while_the_span_holds_it(self):
        # A channel plugin on a range takes the range's centre, 162.000 MHz, the engine's planned frequency, while
        # half its 80 kHz lies within the span's edges at a rate that takes 144 kS/s; a press starts it there, the
        # VFO and the receiver untouched (plugins.md, AIS's band plan and suggestion).
        start = [["ais", "start", 162_000_000, {"frequency_hz": 162_000_000}, "Decode AIS 162.000",
                  "Start AIS on its channel at 162.000 MHz"]]
        self.assertEqual(self.out["ais"], [start, start, start, [], [], []])

    def test_a_plugin_that_runs_waits_or_stopped_shows_its_chip_instead(self):
        self.assertEqual(self.out["running"], [[], [], []])

    def test_listening_to_the_vfo_still_suggests_its_channel(self):
        # The press gives Listen its channel back (plugins.md, APRS: the suggestion starts its channel).
        self.assertEqual(self.out["audioListen"], [["aprs", "start", 144_800_000]])

    def test_never_private_correspondence_nor_before_the_receiver_is_known(self):
        self.assertEqual(self.out["private"], [])
        # The pagers' entries (plugins.md, Where Pagers stands, pull request 5) give their Frequency alone.
        self.assertEqual(self.out["pagers"], [[], []])

    def test_the_pagers_entries_of_each_plan(self):
        # IARU Region 1's national usage note, in Europe's and France's plans; the FCC's paging channels and
        # segment in the Americas'; none in Asia-Pacific's, whose sources name none.
        amateur = [[439_987_500, 439_987_500]]
        self.assertEqual(self.out["pagersEntries"], [amateur, amateur, [
            [152_240_000, 152_240_000], [152_840_000, 152_840_000], [158_100_000, 158_100_000],
            [158_700_000, 158_700_000], [929_037_500, 929_037_500], [929_062_500, 929_062_500],
            [929_087_500, 929_087_500], [929_162_500, 929_162_500], [929_262_500, 929_262_500],
            [931_000_000, 932_000_000]], []])
        self.assertEqual(self.out["none"], [[], [], []])

    def test_the_entry_nearest_the_vfo_and_a_satellite_s_wider_channel(self):
        # Asia-Pacific's 144.800 and 145.825 MHz within one span: one button, on the entry nearest the VFO.
        self.assertEqual(self.out["satellite"], [[[144_800_000, "12.5"]], [[145_825_000, "20"]]])

    def test_ads_b_opens_its_card_while_the_span_overlaps_its_segment(self):
        card = ["adsb", "card", None, {}, "Decode ADS-B", "Decode ADS-B: while listening, or reserving the receiver"]
        self.assertEqual(self.out["adsb"], [[card], [card], [], [card], []])

    def test_a_plugin_of_the_vfo_s_audio_shows_first_while_the_vfo_is_on_its_entry(self):
        aprs_ = ["aprs", "start", 144_800_000]
        self.assertEqual(self.out["audio"], [[["audio", "start", 144_850_000], aprs_],
                                             [["audio", "start", 144_850_000], aprs_], [aprs_]])

    def test_sstv_on_the_plans_image_modes_centres(self):
        # plugins.md, SSTV's band plan and suggestion: the image modes' centres of activity that the IARU's plans
        # give (band-plan.md, Sources), in each plan.
        hf = [3_735_000, 7_165_000, 14_230_000, 21_340_000, 28_680_000]
        self.assertEqual(self.out["sstvEntries"], [
            hf + [144_500_000, 1_296_500_000], hf + [144_500_000, 1_296_500_000],
            sorted(hf + [3_845_000]), sorted(hf + [3_845_000])])

    def test_sstv_shows_while_the_vfo_is_on_its_entry(self):
        press = ["sstv", "start", 14_230_000, {}, "Decode SSTV 14.230", "Start SSTV from the VFO"]
        # Within 50 Hz of the entry, whatever the span: the audio is the VFO's.
        self.assertEqual(self.out["sstv"], [[press], [press], [], [
            ["sstv", "start", 144_500_000, {}, "Decode SSTV 144.500", "Start SSTV from the VFO"]]])

    def test_sstv_shows_while_follow_holds_the_vfo_on_an_sstv_downlink(self):
        # An ISS event's SSTV, wherever the Doppler puts the VFO; not on its voice downlink, nor without Follow,
        # nor for a satellite that is not listed.
        self.assertEqual(self.out["followed"], [
            [["sstv", "start", 437_550_000, "Decode SSTV 437.550", "Start SSTV from the VFO"]], [], [], []])
        self.assertEqual(self.out["noSky"], [])

    def test_ft8_and_wspr_s_dials_in_each_plan(self):
        # plugins.md, FT8 and WSPR's band plan and suggestion: the conventional dial frequencies that QST's
        # "Work the World with WSJT-X" gives the world over (band-plan.md, Sources), in each plan.
        self.assertEqual(self.out["ft8Entries"], [WEAK_DIALS] * 4)

    def test_ft8_and_wspr_show_while_one_of_their_dials_lies_within_the_span(self):
        # One button for both modes, naming no frequency, as a press decodes every dial within the span on its
        # channels, both modes ticked, whatever Listen said; the dial within the channels' margin of the edge.
        press = ["start", None, {"listen": "channels", "ft8": True, "ft4": True, "wspr": True},
                 "Decode FT8, FT4 and WSPR", "Start FT8, FT4 and WSPR on the band plan's frequencies within the span"]
        self.assertEqual(self.out["ft8"], [[press], [press], [], [press], [], []])

    def test_lora_shows_while_one_of_its_channels_fits_in_the_span(self):
        # By its own channel's width, not FT8's margin, so that a press never starts it waiting; it ticks LoRa APRS.
        press = ["start", None, {"lora_aprs": True}, "Decode LoRa",
                 "Start LoRa on the band plan's frequencies within the span"]
        self.assertEqual(self.out["lora"], [[press], [press], [], [], []])
        self.assertEqual(self.out["loraEdge"], [])

    def test_lora_is_never_suggested_on_meshtastic_s_frequencies(self):
        # Private correspondence (plugins.md, LoRa's privacy), its box ticked or not.
        self.assertEqual(self.out["meshAlone"], [[], []])

    def test_navtex_shows_while_one_of_its_frequencies_lies_within_the_span(self):
        press = [["navtex", "start", None, {"f518": True, "f490": True, "f4209": True}, "Decode NAVTEX"]]
        self.assertEqual(self.out["navtex"], [press, press, []])

    def test_the_weather_fax_shows_near_a_station_of_its_list(self):
        # The band plans name none (plugins.md, The fax's tab).
        press = [["fax", "start", 7_880_000, {"listen": "channel", "station": "hamburg:7880000", "other_hz": 0},
                  "Decode Weather fax 7880", "Start Weather fax on its station at 7880 kHz"]]
        self.assertEqual(self.out["fax"], [press, press, [], []])
        self.assertEqual(self.out["faxRuns"], 0)

    def test_the_ism_sensors_suggestion_stays_as_it_is_beside_lora_s(self):
        # 433.900 MHz's channel, 140 kHz wide, overlaps the sensors' at 433.920 MHz: each keeps its button.
        ism_button = ["ism", 433_920_000, "Decode ISM sensors 433.920", {**ism.PLUGIN.suggested.get("", {}),
                                                                       "frequency_hz": 433_920_000}]
        lora_button = ["lora", None, "Decode LoRa", {"lora_aprs": True}]
        self.assertEqual(self.out["ismBeside"], [[ism_button, lora_button], [lora_button, ism_button]])

    def test_the_card_offers_what_start_offers_on_the_receiver_shown(self):
        listening = {"how": "run", "label": "Decode while listening", "enabled": True,
                     "text": "Takes nothing, waiting while 1090.000 MHz lies outside the span."}
        reserve = {"how": "reserve", "label": "Reserve the receiver", "enabled": True,
                   "text": "Sets it to 1090.000 MHz; nobody moves it until Release."}
        self.assertEqual(self.out["cards"][0], [listening, reserve])
        self.assertEqual(self.out["cards"][1][0]["text"], "Takes nothing, waiting while its frequency lies outside the span.")
        self.assertEqual(self.out["cards"][2][1], {"how": "reserve", "label": "Reserve the receiver", "enabled": False,
                                                   "text": "Reserved for APRS: release it first."})
        self.assertEqual(self.out["cards"][3], [listening])     # a receiver that does not tune


if __name__ == "__main__":
    unittest.main()
