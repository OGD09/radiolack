"""Checks of the plugins as the interface shows them (plugins.js), and of the
plugins' messages as stream.js decodes them: the hello's entries with their
settings, the plugins state with the input its settings choose, and a
plugin's results, typed modules without a
browser. Node.js runs a script that imports them from the interface's
folder and prints what they give, as JSON. Skipped where Node.js is not
installed; GitHub's runners and the type check's job have it."""

import json
import shutil
import subprocess
import unittest

from radiolack.devicenames import NAME_MAX
from radiolack.plugins import PLUGINS, adsb, aprs, ism, pagers
from radiolack.plugins.core import MAX_DECODED, ChannelInput, channel_waits, first_decoded, load_plugins
from radiolack.server import WEB_DIR

NODE = shutil.which("node")

# The hello's entries for ADS-B and APRS, as the engine describes them.
ADSB_ENTRY = json.dumps(adsb.PLUGIN.describe())
APRS_ENTRY = json.dumps(aprs.PLUGIN.describe())
ISM_ENTRY = json.dumps(ism.PLUGIN.describe())
PAGERS_ENTRY = json.dumps(pagers.PLUGIN.describe())

DECODE_SCRIPT = """
const s = await import(process.argv[1]);
const adsb = ADSB_ENTRY;
const aprs = APRS_ENTRY;
const ism = ISM_ENTRY;
const pagers = PAGERS_ENTRY;
const setting = (fields) => ({ key: 'k', name: 'K', type: 'number', default: 1, options: [], range: [0, 10, 1],
  integer: true, ...fields });
const state = (fields) => ({ type: 'plugins', holder: null, plugins: [{ id: 'adsb', state: 'running', why: null,
  settings: { correct: true, rate: '2.4' }, lost_s: 0.5, frequency_hz: 1090000000, ...fields }] });
const results = (fields) => ({ type: 'plugin_results', id: 'adsb', reset: true,
  entities: [{ key: 'abc', first_s: 1, last_s: 2, news: 3, fields: { callsign: 'TEST1' } }],
  messages: [{ sequence: 1, time_s: 2, fields: { text: 'hi' } }], ...fields });
const image = (fields) => ({ number: 2, started_s: 1765000000.5, label: 'Robot 36', width: 320, height: 240,
  fields: { mode: 'Robot 36', complete: true }, bytes: 1234, saved: false, ...fields });
const bytes = (...values) => btoa(String.fromCharCode(...values));
const rows = { key: 'k1', started_s: 10, label: 'Martin 1', width: 1, height: 2, rows: 2, first_row: 0,
  fields: { line: 2 }, pixels: bytes(1, 2, 3, 4, 5, 6) };
const live = (fields) => ({ type: 'plugin_live', id: 'sstv', fields: { mode: null, spectrum: [1, 2] }, image: rows,
  ...fields });
const MESH = { rows: [0, 99], columns: [0, 1567], latitude: [10, 10, 9, 9], longitude: [20, 21, 20, 21] };
const PNG = bytes(0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 1, 2, 3, 4);
console.log(JSON.stringify({
  hello: s.decodePlugins([adsb, { ...adsb, id: 'more', family: 'private', input: 'later', inputs: ['later', 2, 'x'],
    views: [1, 'journal'], modes: ['NFM', 4], entity_names: ['one'], track_s: -1,
    settings: [setting({}), setting({ type: 'number', range: [10, 0, 1] }), setting({ type: 'bool', default: 1 }),
      setting({ type: 'choice', default: 'b', options: [{ value: 'a', name: 'A' }] }), setting({ type: 'text' })] }]),
  aprs: s.decodePlugins([aprs])[0],
  ism: s.decodePlugins([ism])[0],
  pagers: s.decodePlugins([pagers])[0],
  hints: [setting({ hint: 'Automatic' }), setting({ hint: 3 }), setting({ planned: true, hint: 'x' }),
    setting({ type: 'text', default: '', hint: 'Every address' }), setting({ type: 'bool', default: true, hint: 'x' }),
    setting({})].map((one) => s.decodePlugins([{ ...adsb, settings: [one] }])[0].settings[0].hint),
  describedValue: s.decodePluginsState({ type: 'plugins', holder: null, plugins: [{ id: 'ism', state: 'off', why: null,
    settings: { width: 'automatic', described: '[{"name":"Pool"}]' }, lost_s: 0 }] })?.plugins[0].settings.described,
  groups: [[{ value: 'weather', name: 'Weather' }, { value: '', name: 'X' }, { value: 'y', name: 3 }, null], 'x',
    undefined].map((groups) => s.decodePlugins([{ ...ism, groups }])[0].groups),
  names: [true, 1, undefined].map((names) => s.decodePlugins([{ ...ism, names }])[0].names),
  notes: [[{ group: 'Tyres protocols', text: 'A line.' }, { group: '', text: 'X' }, { group: 'G', text: 3 }, null],
    'x', undefined].map((notes) => s.decodePlugins([{ ...ism, notes }])[0].notes),
  entityNames: [{ names: { 'ism:Nexus-TH ch 3': 'Garden', 'ism:Odd 5': 3, 'ism:Empty 1': '' } }, { names: [] },
    { names: null }, {}].map((fields) => s.decodeEntityNames({ type: 'entity_names', ...fields }) ?? 'malformed'),
  settingGroups: [3, undefined, 'Weather protocols']
    .map((group) => s.decodePlugins([{ ...adsb, settings: [setting({ group })] }])[0].settings[0].group),
  suggested: [{ '': { listen: 'channel', n: 2, on: true, bad: [], none: null }, x: 3, y: [], z: {} }, undefined, []]
    .map((suggested) => s.decodePlugins([{ ...aprs, suggested }])[0].suggested),
  taken: [state({ input: 'audio' }), state({ input: 3 })].map((message) => s.decodePluginsState(message)
    ?.plugins[0].input),
  states: [state({}), state({ frequency_hz: undefined }), state({ state: 'gone' }), state({ lost_s: '1' }),
    state({ settings: { correct: [] } }), { type: 'plugins', plugins: [], holder: 3 }].map(s.decodePluginsState),
  fromPlan: [state({ from_plan: ['frequency_hz', 3] }), state({ from_plan: 'x' })]
    .map((message) => s.decodePluginsState(message)?.plugins[0].fromPlan),
  saved: [state({ journal: { file: 'f.txt', started: 5, bytes: 120 }, journal_stopped: { reason: 'disk',
    detail: 'full' } }), state({ journal: { file: null, started: 5, bytes: 0 } }),
  state({ journal: { file: 3, started: 5, bytes: 0 }, journal_stopped: { reason: 'disk' } }),
  state({ journal: { file: 'f.txt', started: 5, bytes: -1 }, journal_stopped: 'disk' }),
  state({ journal: { file: 'a.txt', started: 5, bytes: 9, files: ['a.txt', 'b.txt'] } }),
  state({ journal: { file: 'a.txt', started: 5, bytes: 9, files: ['a.txt', 3] } })]
    .map((message) => s.decodePluginsState(message)?.plugins[0])
    .map((plugin) => [plugin?.journal, plugin?.journalStopped]),
  recordings: [{ kind: 'journal', frequency_hz: null }, { kind: 'image', frequency_hz: null },
    { kind: 'audio', frequency_hz: null }]
    .map((fields) => s.decodeRecordings({ type: 'recordings', more: 0, free_bytes: null, problem: '', files: [{
      name: 'n.txt', started: 5, mode: 'aprs', bytes: 27, seconds: null, running: true, ...fields }] })),
  journals: [s.decodePlugins([aprs])[0].journal, s.decodePlugins([{ ...aprs, journal: '' }])[0].journal,
    s.decodePlugins([{ ...aprs, journal: 3 }])[0].journal],
  antenna: [{ latitude: 48.85837, longitude: 2.29448 }, { latitude: null, longitude: null },
    { latitude: 91, longitude: 0 }, { latitude: 0, longitude: -181 }, { latitude: null, longitude: 2 },
    { latitude: '1', longitude: 2 }, {}].map((fields) => s.decodeAntennaPosition({ type: 'antenna_position',
    ...fields }) ?? 'malformed'),
  outputs: [state({ outputs: [{ name: 'beast', on: true, port: 30005, listening: 30005, clients: 2, why: null },
    { name: 'avr', on: true, port: 0, listening: null, clients: 0, why: 'port 0 is refused' },
    { name: 'x', on: 'yes', port: 1, listening: null, clients: 0, why: null },
    { name: 'y', on: true, port: 70000, listening: null, clients: 0, why: null },
    { name: 'z', on: true, port: 1, listening: 1.5, clients: 0, why: null },
    { name: 'w', on: true, port: 1, listening: null, clients: -1, why: null }, 'v'] }),
  state({ outputs: 'x' }), state({})].map((message) => s.decodePluginsState(message)?.plugins[0].outputs),
  refused: [state({ refused: 3 }), state({ refused: -1 }), state({ refused: 1.5 }), state({ refused: '2' }), state({})]
    .map((message) => s.decodePluginsState(message)?.plugins[0].refused),
  declared: [[{ name: 'beast', label: 'Beast', port: 30005 }, { name: 'wsjtx', label: 'W', port: 2237, kind: 'udp' },
    { name: 'later', label: 'L', port: 2, kind: 'sctp' }, { name: '', label: 'X', port: 1 },
    { name: 'x', label: 'X', port: 65536 }, { name: 'y', label: 3, port: 1 }, null], 'x', undefined]
    .map((outputs) => s.decodePlugins([{ ...adsb, outputs }])[0].outputs),
  transmit: [[{ id: 'beacon', name: 'Position beacon', line: 'Your position' }, { id: '', name: 'X', line: 'x' },
    { id: 'x', name: 3, line: 'x' }, { id: 'y', name: 'Y', line: '' }, null], 'x', undefined]
    .map((transmit) => s.decodePlugins([{ ...aprs, transmit }])[0].transmit),
  transmitSettings: [[{ label: 'Interval', value: '30 min' }, { label: 'Comment', value: '' }, { label: '', value: 'x' },
    { label: 'Path', value: 3 }, null], 'x', undefined]
    .map((settings) => s.decodePlugins([{ ...aprs, transmit: [{ id: 'beacon', name: 'B', line: 'b', settings }] }])[0]
      .transmit[0].settings),
  dropped: [{ count: 3, of: 44 }, { count: 5, of: 4 }, { count: -1, of: 4 }, { count: 1.5, of: 4 }, 'x', null]
    .map((dropped) => s.decodePluginResults(results({ dropped })).dropped),
  results: [results({}), results({ reset: 1 }), results({ entities: [{ key: 'abc', fields: {} }] }),
    results({ messages: [{ sequence: 1, time_s: 2, fields: [] }] })].map(s.decodePluginResults),
  images: [results({ images: [image({})] }), results({ images: [] }), results({ images: 'x' }),
    results({ images: [image({ number: 0 })] }), results({ images: [image({ width: 2.5 })] }),
    results({ images: [image({ saved: 1 })] }), results({ images: [image({ fields: [] })] })]
    .map((message) => s.decodePluginResults(message)?.images),
  views: [{ views: ['colour', 'ch1', 'ch2'], views_bytes: [300, 100, 100] }, { views: [], views_bytes: [] },
    { views: ['colour', 'ch1'], views_bytes: [300] }, { views: ['colour', 'Ch1'], views_bytes: [1, 1] },
    { views: ['ch1', 'ch1'], views_bytes: [1, 1] }, { views: ['colour'], views_bytes: [-1] }, { views: 'colour' }]
    .map((views) => s.decodePluginResults(results({ images: [{ ...image({}), ...views }] }))?.images)
    .map((images) => images && [images[0].views, images[0].viewsBytes]),
  overlays: [{ overlay_bytes: 480 }, {}, { overlay_bytes: -1 }, { overlay_bytes: 'x' },
    { views: ['colour', 'overlay'], views_bytes: [1, 1] }, { overlay_bytes: 480, thumbnail_bytes: 93000, mesh: true }]
    .map((more) => s.decodePluginResults(results({ images: [{ ...image({}), ...more }] }))?.images)
    .map((images) => images && [images[0].overlayBytes, images[0].thumbnailBytes, images[0].placed]),
  problems: [state({ image_problem: 'the disk is full' }), state({ image_problem: '' }), state({ image_problem: 3 }),
    state({})].map((message) => s.decodePluginsState(message)?.plugins[0].imageProblem),
  problemNumbers: [state({ image_problem: 'x', image_problem_number: 7 }), state({ image_problem: 'x' }),
    state({ image_problem: 'x', image_problem_number: 'x' })]
    .map((message) => s.decodePluginsState(message)?.plugins[0].imageProblemNumber),
  decoded: [state({ recording: { name: 'r.sigmf-data', seconds: 720.5, read: 0.25, ended: false } }),
    state({ recording: { name: 'r.sigmf-data', seconds: 720.5, read: 1.5, ended: true } }),
    state({ recording: { name: '', seconds: 1, read: 0, ended: false } }), state({ recording: 'r' }), state({})]
    .map((message) => s.decodePluginsState(message)?.plugins[0].recording),
  channelIq: [state({ channel_iq: { file: 'c.sigmf-data', started: 5, bytes: 80 },
    channel_iq_stopped: { reason: 'rate', detail: '' } }), state({ channel_iq: { file: 3, started: 5, bytes: 0 } }),
  state({})].map((message) => s.decodePluginsState(message)?.plugins[0])
    .map((plugin) => [plugin?.channelIq, plugin?.channelIqStopped]),
  hops: [state({ hop: { band: '40 m', next: '20 m', next_s: 1800000600, skipped: '30 m', why: 'outside its reach',
    reserve_why: 'ignored while held' } }),
  state({ hop: { band: null, next: null, next_s: null, skipped: null, why: null, reserve_why: 'tick it first' } }),
  state({ hop: { band: '40 m', next: '20 m', next_s: 'x', skipped: '', why: 3 } }), state({ hop: 'x' }), state({})]
    .map((message) => s.decodePluginsState(message)?.plugins[0].hop),
  reservations: [state({ reservation: { label: '433 MHz', frequencies_hz: [433775000, 'x'], why: null,
    offered: { band: ['automatic', 433, '433'], other: 3 } } }),
  state({ reservation: { label: null, frequencies_hz: [], why: 'no channel', offered: {} } }),
  state({ reservation: { label: 3 } }), state({ reservation: 'x' }), state({})]
    .map((message) => s.decodePluginsState(message)?.plugins[0].reservation),
  channels: [state({ channel: { width_hz: 220000, rate_hz: 250000 } }), state({ channel: null }),
    state({ channel: { width_hz: 0, rate_hz: 250000 } }), state({ channel: { width_hz: 220000 } }),
    state({ channel: 3 }), state({})].map((message) => s.decodePluginsState(message)?.plugins[0].channel),
  several: [state({ channels: [{ frequency_hz: 50314500, width_hz: 3200, rate_hz: 12000, label: 'FT8' },
    { frequency_hz: 50294500, width_hz: 0, rate_hz: 12000, label: 'WSPR' }, { frequency_hz: 1, width_hz: 1, rate_hz: 1 }, 3] }),
    state({ channels: [] }), state({ channels: null }), state({ channels: 3 }), state({})]
    .map((message) => s.decodePluginsState(message)?.plugins[0].channels),
  live: [live({}), live({ image: null }), live({ image: { ...rows, first_row: 1, pixels: bytes(1, 2, 3) } }),
    live({ image: { ...rows, pixels: bytes(1, 2, 3) } }), live({ image: { ...rows, rows: 3 } }),
    live({ image: { ...rows, first_row: 3 } }), live({ image: { ...rows, pixels: 'not base64!' } }),
    live({ image: { ...rows, width: 5000 } }), live({ fields: [] }), live({ id: 3 }),
    live({ image: { ...rows, grey: true, pixels: bytes(1, 2) } }), live({ image: { ...rows, grey: true } })]
    .map((message) => { const got = s.decodePluginLive(message);
      return got && { ...got, image: got.image && { ...got.image, pixels: Array.from(got.image.pixels) } }; }),
  pngs: [{ id: 'sstv', number: 4, data: PNG }, { id: 'sstv', number: 0, data: PNG },
    { id: 'sstv', number: 4, data: btoa('GIF89a') }, { id: 'sstv', number: 4, data: '%%' },
    { id: 'meteor', number: 2, view: 'ch1', data: PNG }, { id: 'meteor', number: 2, view: 3, data: PNG },
    { id: 'meteor', number: 2, view: 'Channel 1', data: PNG }]
    .map((message) => { const got = s.decodePluginImage(message); return got && { ...got, png: got.png.length }; }),
  meshAlone: [{ view: 'mesh', mesh: MESH }, { view: 'mesh' }, { view: 'ch1', mesh: MESH }, { mesh: MESH }]
    .map((fields) => { const got = s.decodePluginImage({ id: 'meteor', number: 2, ...fields });
      return got && [got.view, got.png, got.mesh.rows]; }),
  meshes: [{ rows: [0, 99], columns: [0, 1567], latitude: [10, 10.5, null, 9], longitude: [20, 21, null, 21] },
    { rows: [0, 99], columns: [0, 1567], latitude: [10, 10.5, 9], longitude: [20, 21, 21] },
    { rows: [99, 0], columns: [0, 1567], latitude: [10, 10, 9, 9], longitude: [20, 21, 20, 21] },
    { rows: [0, 99], columns: [0, 1567], latitude: [10, 91, 9, 9], longitude: [20, 21, 20, 21] },
    { rows: [0, 99], columns: [0, 1567], latitude: [10, null, 9, 9], longitude: [20, 21, 20, 21] },
    { rows: [0, 99], columns: [0, 1567], latitude: [10, '10', 9, 9], longitude: [20, 21, 20, 21] },
    { rows: Array.from({ length: 65 }, (_, n) => n), columns: Array.from({ length: 64 }, (_, n) => n),
      latitude: new Array(65 * 64).fill(0), longitude: new Array(65 * 64).fill(0) }, 'x']
    .map((mesh) => { const got = s.decodePluginImage({ id: 'meteor', number: 2, data: PNG, mesh });
      return got && got.mesh && [got.mesh.rows, got.mesh.columns, Array.from(got.mesh.latitude, (v) => Number.isNaN(v)
        ? null : v), Array.from(got.mesh.longitude, (v) => Number.isNaN(v) ? null : v)]; }),
}));
""".replace("ADSB_ENTRY", ADSB_ENTRY).replace("APRS_ENTRY", APRS_ENTRY).replace("ISM_ENTRY", ISM_ENTRY) \
    .replace("PAGERS_ENTRY", PAGERS_ENTRY)

VIEW_SCRIPT = """
const v = await import(process.argv[1]);
const entry = (fields) => ({ id: 'adsb', name: 'ADS-B', family: 'open', input: 'receiver', inputs: ['receiver'],
  modes: [], reserves: true, views: ['table'], entityNames: { one: 'aircraft', several: 'aircraft' }, trackS: 120,
  journal: null, settings: [], outputs: [], ...fields });
const state = (fields) => ({ id: 'adsb', state: 'running', why: null, settings: {}, lostS: 0,
  frequencyHz: 1090000000, input: null, fromPlan: [], journal: null, journalStopped: null, outputs: [], refused: 0,
  ...fields });
const output = (fields) => ({ name: 'beast', on: true, port: 30005, listening: null, clients: 0, why: null,
  ...fields });
const frequency = { key: 'frequency_hz', name: 'Frequency', type: 'number', default: 0, options: [],
  range: [0, 3000000000, 1], integer: true, planned: true };
const radio = (id, fields) => ({ id, kind: 'rtl_sdr', device: String(id), tuner: null, status: 'streaming',
  scan: null, recording: [], centreHz: null, plugins: [], reserved: null, ...fields });
const label = (r) => `Receiver ${r.id}`;
const plugins = [entry({}), entry({ id: 'aprs', name: 'APRS', input: 'audio', reserves: false })];
const kept = new Map();
const entity = (key, fields, lastS = 100) => ({ key, firstS: 1, lastS, news: 1, fields });
v.keepResults(kept, { id: 'adsb', reset: true, entities: [entity('a', {})], messages: [
  { sequence: 1, timeS: 0, fields: { n: 1 } }] });
const added = v.keepResults(kept, { id: 'adsb', reset: false, entities: [entity('a', {}), entity('b', {})],
  messages: [{ sequence: 2, timeS: 0, fields: { n: 2 } }] });
const picture = (number) => ({ number, startedS: 1, label: 'L', width: 1, height: 1, fields: {}, bytes: 1,
  saved: false });
const pictures = v.keepResults(new Map(), { id: 'sstv', reset: true, entities: [], messages: [
  { sequence: 1, timeS: 0, fields: {} }], images: [picture(3), picture(2)] });
const many = v.keepResults(new Map(), { id: 'j', reset: true, entities: [],
  messages: Array.from({ length: v.JOURNAL_LIMIT + 5 }, (_, i) => ({ sequence: i, timeS: 0, fields: {} })) });
const METRIC = { distance: 'km', altitude: 'm', speed: 'km_h', verticalRate: 'm_s' };
const sky = [entity('b', { address: 'B', frames: 3, altitude_ft: 32000, callsign: 'TWO', shape: 'large' }, 90),
  entity('a', { address: 'A', speed_kt: 245, level_dbfs: -8.5 }, 99), entity('c', { address: 'C', altitude_ft: 900 })];
console.log(JSON.stringify({
  inputs: [v.inputText(entry({}), state({})), v.inputText(entry({}), undefined),
    v.inputText(entry({ input: 'audio' }), state({ frequencyHz: null })),
    v.inputText(entry({ input: 'channel' }), state({ frequencyHz: 433920000 })), v.inputText(entry({ input: 'x' })),
    v.inputText(entry({ input: 'channel' }), state({ frequencyHz: null, input: 'audio' })),
    v.inputText(entry({ input: 'channel' }), state({ frequencyHz: 144800000, input: null })),
    v.inputText(entry({ input: 'audio', modes: ['NFM'] }), undefined),
    v.inputText(entry({ input: 'vfo', inputs: ['vfo', 'channel'] }), state({ frequencyHz: null, input: 'vfo' })),
    v.inputText(entry({ input: 'channels' }), state({ channels: [{ label: 'FT8' }, { label: 'WSPR' }, { label: 'FT8' }] })),
    v.inputText(entry({ input: 'channels' }), state({ channels: [] })),
    v.inputText(entry({ input: 'channels' }), state({ channels: [{ label: 'A' }, { label: 'B' }, { label: 'C' }] })),
    v.inputText(entry({ id: 'lora', input: 'channels' }), state({ channels: [{ label: 'Free' }] }))],
  ownChannelsChoice: v.startChoices(entry({ id: 'lora', input: 'channels', reserves: false }),
    state({ state: 'off', channels: [{ label: 'Free' }] }), [], true, plugins, label)[0].text,
  channelsChoice: v.startChoices(entry({ input: 'channels', reserves: false }),
    state({ state: 'off', channels: [{ label: 'FT8' }, { label: 'WSPR' }] }), [], true, plugins, label)[0].text,
  hopChoices: [
    { band: null, next: null, nextS: null, skipped: null, why: null, reserveWhy: null },
    { band: null, next: null, nextS: null, skipped: null, why: null, reserveWhy: "tick Follow WSPR's band hopping first" },
  ].map((hop) => v.startChoices(entry({ input: 'channels', inputs: ['channels', 'vfo'], reserves: true }),
    state({ state: 'off', channels: [{ label: 'FT8' }], hop }), [], true, plugins, label)
    .map((choice) => [choice.label, choice.action, choice.text])),
  plannedChoices: [{ label: '433 MHz', frequenciesHz: [433775000], why: null, offered: {} },
    { label: null, frequenciesHz: [], why: 'no channel to decode at 440 MHz', offered: {} },
  ].map((reservation) => v.startChoices(entry({ id: 'lora', input: 'channels', reserves: true }),
    state({ state: 'off', channels: [{ label: 'LoRa APRS' }], reservation }), [], true, plugins, label)
    .map((choice) => [choice.label, choice.action, choice.text])),
  states: [v.stateText(undefined, null, false), v.stateText(state({}), 2, true), v.stateText(state({}), null, false),
    v.stateText(state({ state: 'waiting', why: '1090.000 MHz lies outside the span' }), null, false),
    v.stateText(state({ state: 'stopped', why: 'boom' }), 1, false)],
  choices: [
    v.startChoices(entry({}), state({ state: 'off' }), [], true, plugins, label),
    v.startChoices(entry({}), state({ state: 'off' }), [], false, plugins, label),
    v.startChoices(entry({}), state({}), [], true, plugins, label),
    v.startChoices(entry({}), state({ state: 'off' }), [radio(1, { reserved: 'aprs' }),
      radio(2, { kind: 'synthetic', device: null }), radio(3, { plugins: ['adsb'] }), radio(4)], true, plugins, label),
    v.startChoices(plugins[1], state({ state: 'off', frequencyHz: null }), [], true, plugins, label),
    v.startChoices(entry({ input: 'channel', reserves: false }), state({ state: 'off', frequencyHz: 433920000 }), [],
      true, plugins, label),
    v.startChoices(entry({ input: 'channel', reserves: false }), state({ state: 'off', frequencyHz: null,
      input: 'audio' }), [], true, plugins, label),
    v.startChoices(entry({ input: 'channel', reserves: true }), state({ state: 'off', frequencyHz: 433920000 }), [],
      true, plugins, label),
    v.startChoices(entry({ input: 'channel', reserves: true }), state({ state: 'off', frequencyHz: 433920000 }),
      [radio(1, { reserved: 'aprs' }), radio(2, { kind: 'synthetic', device: null }), radio(3, { plugins: ['adsb'] })],
      true, plugins, label),
    v.startChoices(entry({ input: 'audio', reserves: false, modes: ['NFM', 'AM'] }), state({ state: 'off' }), [],
      true, plugins, label),
    v.startChoices(entry({ input: 'audio', inputs: ['channel', 'audio'], reserves: true, modes: ['USB'] }),
      state({ state: 'off', input: 'audio', frequencyHz: null }), [], true, plugins, label),
    v.startChoices(entry({ input: 'vfo', inputs: ['vfo', 'channel'], reserves: true, settings: [
      { key: 'frequency_hz', type: 'number', planned: true }] }), state({ state: 'off', frequencyHz: null, input: 'vfo',
      settings: { frequency_hz: 439987500 } }), [], true, plugins, label),
    v.startChoices(entry({ input: 'vfo', inputs: ['vfo', 'channel'], reserves: true, settings: [
      { key: 'frequency_hz', type: 'number', planned: true }] }), state({ state: 'off', frequencyHz: null, input: 'vfo',
      settings: { frequency_hz: 0 } }), [], true, plugins, label)],
  kept: [added.entities.map((e) => e.key), added.messages.map((m) => m.sequence), many.messages.length,
    many.messages[0].sequence],
  counts: [v.resultsCount(entry({}), added), v.resultsCount(entry({ views: ['journal'] }), added),
    v.resultsCount(entry({}), undefined), v.resultsCount(entry({ views: ['images', 'journal'] }), pictures)],
  pictures: [pictures.images.map((i) => i.number), added.images],
  names: ['altitude_ft', 'vertical_rate_ft_min', 'callsign', 'level_dbfs', 'speed_type', 'frequency_hz', 'on_ground',
    'tri_state', 'presses']
    .map(v.columnName),
  cells: [['altitude_ft', 32000], ['track_deg', 211.5], ['vertical_rate_ft_min', -1280], ['level_dbfs', -8.5],
    ['frequency_hz', 433920000], ['callsign', 'AFR1'], ['flag', true], ['x', null], ['x', NaN], ['x', [1]]]
    .map(([k, value]) => v.cellText(k, value)),
  meters: [['volume_m3', 123.456], ['volume_month_1_m3', 1.5], ['energy_kwh', 12], ['energy_mj', 7],
    ['max_power_w', 900], ['volume_flow_m3_h', 0.25], ['volume_flow_m3_min', 1], ['volume_flow_l_s', 0.007],
    ['mass_kg', 3], ['mass_flow_kg_h', 4], ['power_j_h', 7000], ['temperature_difference_k', 2.5],
    ['on_time_h', 3], ['operating_time_d', 4], ['on_time_min', 5], ['pressure_bar', 2], ['hca', 9],
    ['date_time', '2026-07-15T14:30:00']]
    .map(([k, value]) => [v.columnName(k), v.cellText(k, value)]),
  columns: v.columns(sky),
  stations: (() => {
    // FT8 and WSPR's stations, as the plugin gives them, a beacon and an FT8 station heard outside every band.
    const ft8 = [entity('Q4WS', { callsign: 'Q4WS', mode: 'WSPR', snr_db: -20, message: 'Q4WS JD84 23', decodes: 2,
      shape: 'diamond', band: '6 m', colour: 'band-6m', power_dbm: 23, locator: 'JD84', latitude: -55.5, longitude: 17,
      distance_km: 812.4, bearing_deg: 120.5, geometry: [] }),
    entity('Q1FT', { callsign: 'Q1FT', mode: 'FT8', snr_db: -3, message: 'CQ Q1FT', decodes: 1, shape: 'point',
      dial_hz: 50_350_000 })];
    const keys = v.tableColumns([], ft8);
    return { keys, cells: [['power_dbm', 23], ['snr_db', -3], ['dial_hz', 50_350_000]]
      .map(([k, value]) => [v.columnName(k), v.cellText(k, value)]) };
  })(),
  sections: (() => {
    const groups = [{ value: 'weather', name: 'Weather' }, { value: 'tyres', name: 'Tyres' },
      { value: 'remotes', name: 'Remotes' }];
    const sensors = [entity('w1', { model: 'Nexus-TH', family: 'weather', temperature_c: 20 }),
      entity('r1', { model: 'PT2262/EV1527', family: 'remotes', presses: 3, button: 2, tri_state: '0F0F01FF0F00' }),
      entity('w2', { model: 'Rubicson', family: 'weather', humidity_pct: 40 }),
      entity('x1', { model: 'Odd', family: 'later' }), entity('n1', { model: 'None' })];
    const shape = (sections) => sections.map((one) => [one.name, one.entities.map((e) => e.key), one.keys]);
    return [shape(v.tableSections(groups, sensors)), shape(v.tableSections([], sensors.slice(0, 2))),
      shape(v.tableSections(groups, []))];
  })(),
  arrivals: (() => {
    // Two weather sensors as the ISM sensors' plugin gives them, each with its fields in its protocol's order,
    // and a meter whose records the other lacks: the columns whichever came first.
    const groups = [{ value: 'weather', name: 'Weather' }, { value: 'meters', name: 'Meters' }];
    const sensor = (key, model, values) => entity(key, { model, identifier: key, channel: 1, family: values.family,
      name_key: `${model} ch 1`, ...values, frequency_hz: 433920000, level_db: 12.5, frames: 3 });
    const sensors = [
      sensor('a', 'Nexus-TH', { family: 'weather', battery: 'OK', temperature_c: 20 }),
      sensor('b', 'Rubicson', { family: 'weather', temperature_c: 18, humidity_pct: 40, battery: 'Low' }),
      sensor('c', 'Meter', { family: 'meters', device: 'Water meter', mode: 'C1', volume_m3: 1.5 }),
      sensor('d', 'Meter', { family: 'meters', device: 'Heat meter', mode: 'T1', energy_kwh: 3, encrypted: false })];
    const keys = (list) => v.tableSections(groups, list).map((section) => section.keys);
    return [keys(sensors), keys([...sensors].reverse()), keys([sensors[1], sensors[0], sensors[3], sensors[2]])];
  })(),
  plain: (() => {
    // APRS's stations as its plugin gives them, each with the fields its packets gave, in no group: the columns
    // whichever came first (APRS-03).
    const station = (key, values) => entity(key, { callsign: key, ...values, path: 'WIDE1-1', packets: 2 });
    const stations = [
      station('QX0AA-9', { symbol: 'Car', latitude: -1, longitude: -30, speed_km_h: 40, course_deg: 90,
        mic_e: 'En route' }),
      station('QX0BB', { symbol: 'Weather station', latitude: -2, longitude: -31, temperature_c: 12, wind_speed_km_h: 9,
        humidity_pct: 80 }),
      station('QX0CC', { symbol: 'House', status: 'On air', comment: 'Testing' })];
    const keys = (list) => v.tableSections([], list)[0].keys;
    return [keys(stations), keys([...stations].reverse()), keys([stations[1], stations[2], stations[0]])];
  })(),
  pagers: (() => {
    // The pagers' addresses as their plugin gives them (plugins/pagers.py), POCSAG's with a function, FLEX's
    // without: their columns whichever came first, the message, which may be long, right after its address.
    const pocsag = entity('1000003', { address: '1000003', protocol: 'POCSAG 1200', function: 3, type: 'alphanumeric',
      message: 'TEST PAGE', pages: 2, name_key: '1000003' });
    const flex = entity('FLEX 1200001', { address: '1200001', protocol: 'FLEX 3200/4', type: 'numeric',
      message: '042', pages: 1, name_key: 'FLEX 1200001' });
    const keys = (list) => v.tableSections([], list)[0].keys;
    return { keys: [keys([pocsag, flex]), keys([flex, pocsag])], seenAt: [v.seenAt(keys([pocsag, flex])),
      v.seenAt(['callsign', 'packets']), v.seenAt([]), v.seenAt(keys([entity('QX0AA', { mode: 'FT8', message: 'CQ' })]))],
      card: v.cardDetails(pocsag, 130.4), ft8: v.cardDetails(entity('QX0AA', { mode: 'FT8', message: 'CQ' }), 130.4),
      long: [v.isLongText('message', ['address', 'message']), v.isLongText('message', ['mode', 'message']),
        v.isLongText('type', ['address', 'type'])],
      dropped: [null, { count: 3, of: 44 }, { count: 22, of: 44 }, { count: 23, of: 44 }, { count: 1, of: 1 },
        { count: 0, of: 44 }].map((dropped) => v.droppedLine(v.keepResults(new Map(), { id: 'pagers', reset: false,
        entities: [], messages: [], images: null, dropped }))),
      none: v.droppedLine(undefined) };
  })(),
  ais: (() => {
    // AIS's stations as its plugin gives them (plugins/ais.py): a section per family, the values in their order.
    const groups = [{ value: 'vessel', name: 'Vessels' }, { value: 'base', name: 'Base stations' },
      { value: 'aton', name: 'Aids to navigation' }, { value: 'sar', name: 'SAR aircraft' },
      { value: 'weather', name: 'Weather' }, { value: 'vts', name: 'VTS targets' },
      { value: 'signal', name: 'Traffic signals' }, { value: 'area', name: 'Area notices' },
      { value: 'route', name: 'Routes' }];
    const station = (key, values) => entity(key, { mmsi: key, name_key: key, ...values, ais_channel: 'AIS 1',
      messages: 2, level_dbfs: -31.5 });
    const stations = [
      station('200000102', { class: 'B', speed_kt: 5.4, latitude: -30.52, longitude: -120.21, course_deg: 210,
        heading_deg: 211, family: 'vessel', name: 'TEST PETREL', ship_type: 'Sailing', call_sign: 'QTEST2',
        length_metres: 11, beam_metres: 3 }),
      station('200000101', { class: 'A', status: 'Under way using engine', turn_deg_min: 0, speed_kt: 12.3,
        latitude: -30.5, longitude: -120.25, course_deg: 45, heading_deg: 46, family: 'vessel', imo: 9000001,
        call_sign: 'QTEST1', name: 'TEST ALBATROSS', ship_type: 'Container ship', length_metres: 150,
        beam_metres: 22, eta: '12-24 18:30', draught_metres: 8.4, destination: 'NOWHERE AT SEA',
        cargo_quantity: 12.5, cargo_class_code: 9, cargo_report_code: 3 }),
      station('002000103', { utc: '2026-12-15 12:00:00', latitude: -30.4, longitude: -120.3, family: 'base' }),
      station('970000104', { name: 'TEST' }),
      // A meteorological and hydrographic station, its fields as the plugin gives them (plugins/ais_messages.py).
      { ...station('002000103 -30.60000 -120.30000', { latitude: -30.6, longitude: -120.3, utc: 'day 15, 14:30',
        salinity_ppt: 38.5, wind_from_deg: 240, ice: false, relative_humidity_pct: 70, wind_speed_kt: 23,
        family: 'weather', pressure_hpa: 1013, sea_state: 4, current_speed_kt: 1.2, air_temperature_c: 14.2 }) },
      // A traffic signal and a VTS target (plugins/ais_applications.py).
      station('002000302 41.20000 -29.80000', { next_shift: '15:45', signal: 'IALA 3: proceed, one-way traffic',
        latitude: 41.2, longitude: -29.8, name: 'TEST SIGNAL', service: 'Regular', family: 'signal' }),
      station('002000301 target MMSI 200000201', { second: 15, speed_kt: 12, target_identifier_type: 'MMSI',
        target_identifier: '200000201', latitude: 40.5, longitude: -30.25, course_deg: 270, family: 'vts' }),
      // An area notice and a route, their outline for the map alone.
      station('002000401 notice 7', { name: 'Caution: divers down', start_utc: '12-24 06:00', duration_min: 120,
        text: 'TEST DIVING AREA', latitude: 40.5, longitude: -30.25, family: 'area', shape: 'obstacle',
        geometry: [{ kind: 'area', points: [[40.5, -30.25], [40.6, -30.25], [40.6, -30.1]] }] }),
      station('002000402 route 9', { name: 'Recommended route', sender_class: 'Authority', waypoints: 2,
        latitude: 40.5, longitude: -30.25, family: 'route',
        geometry: [{ kind: 'line', points: [[40.5, -30.25], [40.6, -30.1]] }] })];
    return {
      sections: v.tableSections(groups, stations).map((one) => [one.name, one.entities.map((e) => e.key), one.keys]),
      names: ['mmsi', 'imo', 'eta', 'utc', 'ship_type', 'aton_type', 'turn_deg_min', 'ais_channel', 'length_metres',
        'draught_metres', 'off_position', 'call_sign', 'wind_from_deg', 'sea_state', 'current_speed_kt',
        'current_2_depth_metres', 'relative_humidity_pct', 'salinity_ppt', 'lloyds_type', 'vhf_channel',
        'equipment_operational', 'shaft_power_hp', 'bunker_tonnes', 'ice_deposit_cm', 'present_weather_code',
        'visibility_km', 'start_utc', 'duration_min', 'sender_class', 'conductivity_sm', 'water_pressure_dbar',
        'wind_forecast_valid', 'cargo_identifier_code', 'cargo_quantity', 'eni', 'un_country', 'gauge_id',
        'measured_utc', 'signal_impact', 'bridge_clearance_metres', 'shipboard_personnel_on_board',
        'convoy_formation', 'barges', 'barge_list', 'notice_action', 'supply_volts', 'analogue_1_volts', 'racon',
        'aton_health', 'inputs_on', 'lockage_order', 'water_flow_m3_s', 'waterway_vessels', 'locode_place',
        'vessels_waiting_up', 'waiting_up_min', 'lockage_min', 'upper_pool_change_metres', 'conditions',
        'stoppage_from_utc', 'waypoint_eta', 'unexpected_version'].map(v.columnName),
      cells: [['turn_deg_min', 19.7], ['length_metres', 150], ['draught_metres', 8.4], ['altitude_m', 450],
        ['speed_kt', 12.3], ['salinity_ppt', 38.5], ['visibility_nm', 5], ['pressure_hpa', 1013],
        ['water_level_metres', 0.35], ['shaft_power_hp', 12000], ['bunker_tonnes', 1500], ['ice_deposit_cm', 3],
        ['visibility_km', 5.23], ['duration_min', 120], ['conductivity_sm', 4.25], ['water_pressure_dbar', 12.5],
        ['supply_volts', 12.5], ['water_flow_m3_s', 7120], ['waiting_up_min', 45], ['upper_pool_change_metres', -0.5]]
        .map(([k, value]) => v.cellText(k, value)),
    };
  })(),
  sorted: [v.sortEntities(sky, null, true), v.sortEntities(sky, 'altitude_ft', false),
    v.sortEntities(sky, 'altitude_ft', true), v.sortEntities(sky, 'seen', false)]
    .map((list) => list.map((e) => e.key)),
  seen: [v.seenText(100, 101), v.seenText(100, 130.4), v.seenText(100, 250), v.seenText(100, 99)],
  journal: v.journalLine({ sequence: 1, timeS: 0, fields: { altitude_ft: 100, text: 'hi' } }).text,
  says: [{ says: 'QA1AA: Status', frame: 'QA1AA>APRS:>Status' }, { says: 7, frame: 'F' }, { text: 'hi', frame: 3 }]
    .map((fields) => v.journalLine({ sequence: 1, timeS: 0, fields })).map((line) => [line.text, line.frame]),
  replies: [{ says: 'Message to QA1BB: Hi', reply: 'QA1AA-9' }, { says: 'Status' }, { text: 'hi', reply: 'QA1AA' },
    { says: 'x', reply: 3 }].map((fields, sequence) => v.journalLine({ sequence, timeS: 0, fields }))
    .map((line) => [line.sequence, line.reply, line.text]),
  frequencies: [v.isFrequency(frequency), v.isFrequency({ ...frequency, key: 'width' }),
    v.isFrequency({ ...frequency, type: 'text' }),
    v.settingText(frequency, 144800000, state({})), v.settingText(frequency, 0, state({ fromPlan: ['frequency_hz'] })),
    v.settingText({ ...frequency, key: 'n' }, 5, state({})),
    ...['144.8', ' 144.390 ', '', '5000', 'x'].map((text) => v.settingValue(frequency, text)),
    v.settingValue({ ...frequency, planned: false }, '')],
  hinted: ['free_hz', 'n'].map((key) => ({ ...frequency, key, planned: false, hint: 'Off' })).flatMap((off) => [
    v.settingText(off, 0, state({})), v.settingText(off, 144800000, state({})), v.settingValue(off, '')]),
  values: [
    v.settingValue({ key: 'c', name: 'Correct', type: 'bool', default: true, options: [], range: null,
      integer: false }, false),
    v.settingValue({ key: 'r', name: 'Rate', type: 'choice', default: 'a', options: [{ value: 'a', name: 'A' }],
      range: null, integer: false }, 'b'),
    ...['5', '5.5', '11', '', 'x'].map((text) => v.settingValue({ key: 'n', name: 'Count', type: 'number',
      default: 1, options: [], range: [0, 10, 1], integer: true }, text))],
  chips: [v.chips(plugins, null), v.chips(plugins, { holder: 'adsb', plugins: [state({}),
    state({ id: 'aprs', state: 'off' })] }), v.chips(plugins, { holder: null, plugins: [state({ state: 'waiting' }),
    state({ id: 'aprs', state: 'stopped' })] })],
  holds: [v.holdsText('ADS-B', 1, 1090000000, 2400000), v.holdsText('ADS-B', null, null, null)],
  aircraft: v.mapAircraft([
    entity('a', { latitude: 50.2, longitude: -30.4, track_deg: 119.4, heading_deg: 7, callsign: 'TEST101',
      address: '3C6DD5', altitude_ft: 34000, category: 'Heavy', shape: 'heavy', colour: 'cargo' }),
    entity('b', { latitude: -33.86, longitude: 151.2, heading_deg: 270, name: 'Ship', address: 'B', shape: 7,
      colour: 7 }),
    entity('c', { latitude: 1, longitude: 2, address: 'C', track_deg: 'x' }),
    entity('d', { latitude: 1, longitude: 2, callsign: '' }),
    entity('e', { latitude: 91, longitude: 2 }), entity('f', { latitude: 1, longitude: -181 }),
    entity('g', { latitude: '1', longitude: 2 }), entity('h', { latitude: NaN, longitude: 2 }),
    entity('i', { altitude_ft: 100 }),
    entity('j', { latitude: 1, longitude: 2, course_deg: 90, altitude_m: 1200, outlined: true, shape: 'house' }),
    entity('k', { latitude: 1, longitude: 2, heading_deg: 10, course_deg: 90, altitude_m: 'x', outlined: 1 }),
    entity('l', { latitude: 1, longitude: 2, track_deg: 36.6, callsign: 'TEST404', on_ground: true }),
    entity('m', { latitude: 1, longitude: 2, altitude_ft: 1500, on_ground: false }),
    entity('n', { latitude: 1, longitude: 2, on_ground: 'yes' }),
    entity('o', { latitude: -41, longitude: 179, name: 'Caution: divers down', shape: 'obstacle', colour: 'default',
      geometry: [{ kind: 'line', points: [[-41, 179], [-41, -179]] }] }),
    entity('p', { latitude: 1, longitude: 2, name: 'Boat', outlined: true, position_within_km: 3.6,
      geometry: [{ kind: 'area', points: [[0, 1], [0, 3], [2, 3], [2, 1]] }] })]),
  names_of: [entity('a', { callsign: 'TWO', address: 'B' }), entity('b', { name: 'Ship', address: 'B' }),
    entity('c', { callsign: '', address: 'C' }), entity('d', { address: 7 })].map(v.entityName),
  details: v.entityDetails(sky[0], v.columns(sky), 130.4),
  named: (() => {
    const sensors = [entity('Nexus-TH 147 ch 3', { model: 'Nexus-TH', name_key: 'Nexus-TH ch 3', family: 'weather',
      temperature_c: -2 }), entity('Odd 5', { model: 'Odd' }), entity('X 5', { model: 'X', name_key: 'X 5' })];
    const named = v.namedEntities('ism', sensors, { 'ism:Nexus-TH ch 3': 'Garden', 'adsb:X 5': 'Not this one' });
    return [named.map((e) => e.fields.name ?? null), v.columns(named), sensors.map((e) => v.nameKey('ism', e)),
      v.cardDetails(named[0], 130.4), Object.keys(sensors[0].fields)[0], v.NAME_MAX];
  })(),
  // An AIS vessel's own name, which the one given replaces, first, kept for its card alone; the vessel
  // itself unchanged; a name given that is the one sent, or a sensor without one, keeps none.
  namedOver: (() => {
    const vessel = entity('200000101', { mmsi: '200000101', name: 'TEST ALBATROSS', name_key: '200000101' });
    const [named] = v.namedEntities('ais', [vessel], { 'ais:200000101': 'Mine' });
    const [same] = v.namedEntities('ais', [vessel], { 'ais:200000101': 'TEST ALBATROSS' });
    const [sensor] = v.namedEntities('ism', [entity('s', { model: 'M', name_key: 's' })], { 'ism:s': 'Garden' });
    return [Object.entries(named.fields)[0], v.columns([named]), vessel.fields.name,
      v.cardDetails(named, 130.4).slice(0, 2), v.BROADCAST_NAME_FIELD in same.fields,
      v.BROADCAST_NAME_FIELD in sensor.fields, v.BROADCAST_NAME_FIELD];
  })(),
  metric: [['altitude_ft', 32000], ['vertical_rate_ft_min', -1280], ['vertical_rate_ft_min', -5], ['speed_kt', 450],
    ['distance_nm', 12.34], ['track_deg', 211.5]].map(([k, value]) => v.cellText(k, value, METRIC)),
  imperial: [['speed_kt', 450], ['distance_nm', 12.34], ['distance_km', 10]]
    .map(([k, value]) => v.cellText(k, value, { ...METRIC, speed: 'mph', distance: 'mi' })),
  metricJournal: v.journalLine({ sequence: 1, timeS: 0, fields: { altitude_ft: 100, text: 'hi' } }, METRIC).text,
  saysUnits: [undefined, METRIC].map((units) => [
    { says: 'Position -30.50000, -120.00000, {speed_km_h}, {altitude_m}', speed_km_h: 77.8, altitude_m: 376 },
    { says: 'Weather 20 °C, wind {wind_speed_km_h}, gusts {wind_gust_km_h}', wind_speed_km_h: 16.1,
      wind_gust_km_h: 24.1 },
    { says: 'Status: {speed_km_h} and {altitude_m}' },
    { says: 'Odd {speed_km_h} {altitude_m} {constructor} {frame}', speed_km_h: '5', altitude_m: NaN, frame: 'F' },
  ].map((fields) => v.journalLine({ sequence: 1, timeS: 0, fields }, units).text)),
  showsMap: [entry({}), entry({ views: ['map', 'table'] }), entry({ views: ['map'], mapOncePlaced: true })]
    .flatMap((e) => [v.showsMap(e, []), v.showsMap(e, [entity('s', { latitude: 43.7, longitude: -7.3 })]),
      v.showsMap(e, [entity('t', { latitude: 95, longitude: 0 })])]),
  metricAircraft: v.mapAircraft([entity('a', { latitude: 50.2, longitude: -30.4, altitude_ft: 34000 })], METRIC)
    .map((a) => a.detail),
  metricDetails: v.entityDetails(sky[0], v.columns(sky), 130.4, METRIC).map((d) => d.value),
  possessives: ['ADS-B', 'APRS', 'Satellites', 'SSTV'].map(v.possessive),
  decodedAtOnce: (() => {
    const channel = ([frequencyHz, widthHz, rateHz, cost]) => ({ frequencyHz, widthHz, rateHz, label: 'L', cost });
    return { most: v.MAX_DECODED, none: v.channelsWithin([channel([1, 1, 1, 1])], null),
      taken: JSON.parse(process.argv[2] ?? '[]').map(([channels, centreHz, rateHz]) => {
        const within = v.channelsWithin(channels.map(channel), { centreHz, rateHz });
        return [within, v.firstDecoded(within)].map((some) => some.map((one) => one.frequencyHz));
      }) };
  })(),
  recordings: (() => {
    // The recordings list's files: I/Q at 2.4 MS/s around 145 MHz, APRS's channel at 24 kS/s, AIS's at 144 kS/s,
    // one at 1.024 MS/s on 433.92 MHz, one that runs, an audio recording and a journal.
    const file = (name, kind, frequencyHz, rateHz, fields) => ({ name, kind, startedS: 1797685380,
      frequencyHz, mode: kind === 'iq' ? 'I/Q' : 'NFM', rateHz, meta: null, bytes: 230686720, seconds: 12.2,
      running: false, ...fields });
    const files = [
      file('a.sigmf-data', 'iq', 145000000, 2400000),
      file('b.sigmf-data', 'iq', 144800000, 24000, { bytes: 7680000, seconds: 40 }),
      file('c.sigmf-data', 'iq', 162000000, 144000),
      file('d.sigmf-data', 'iq', 433920000, 1024000, { bytes: null, seconds: null }),
      file('e.sigmf-data', 'iq', 144800000, 2400000, { running: true }),
      file('f.wav', 'audio', 144800000, null), file('g.txt', 'journal', null, null)];
    const aprsEntry = entry({ id: 'aprs', name: 'APRS', input: 'channel', inputs: ['channel', 'audio'],
      reserves: false, settings: [frequency] });
    const held = (e, st) => { const out = v.recordingsHeld(e, st, files); return out && { ...out,
      files: out.files.map((f) => f.name) }; };
    const ft8Entry = entry({ id: 'ft8', name: 'FT8, FT4 and WSPR', input: 'channels', inputs: ['channels', 'vfo'],
      reserves: true, settings: [] });
    const ft8Channel = (frequencyHz) => ({ frequencyHz, widthHz: 3200, rateHz: 12000, label: 'FT8', cost: 1 });
    return {
      // Its channel, 12.5 kHz wide at 24 kS/s: within 2.4 MS/s around 145 MHz and at 24 kS/s on its frequency.
      channel: held(aprsEntry, state({ id: 'aprs', frequencyHz: 144800000, input: 'channel',
        channel: { widthHz: 12500, rateHz: 24000 } })),
      // A channel wider than a recording's rate: not held.
      wide: held(aprsEntry, state({ id: 'aprs', frequencyHz: 144800000, input: 'channel',
        channel: { widthHz: 30000, rateHz: 48000 } })),
      // Set to the VFO's audio, it takes its channel at its planned frequency.
      audio: held(aprsEntry, state({ id: 'aprs', frequencyHz: null, input: 'audio',
        settings: { frequency_hz: 144800000 } })),
      unset: held(aprsEntry, state({ id: 'aprs', frequencyHz: null, input: 'audio', settings: {} })),
      // A receiver's plugin that reserves: the recordings whose span holds its frequency; one that does not: any.
      reserving: held(entry({}), state({ frequencyHz: 145100000 })),
      anySpan: held(entry({ reserves: false }), state({ frequencyHz: null })),
      // Several channels: the recordings whose span holds one of them, whole, at its rate; every one while the
      // plugin listens to the VFO, as its state gives no channel then; none while it names no channel. Where a
      // reserved receiver would be tuned does not count.
      several: held(ft8Entry, state({ id: 'ft8', frequencyHz: 434000000, input: 'channels', channels: [
        ft8Channel(144175500), ft8Channel(433921500)] })),
      severalEdge: held(ft8Entry, state({ id: 'ft8', frequencyHz: null, input: 'channels', channels: [
        ft8Channel(146199000), { ...ft8Channel(162000000), rateHz: 250000 }] })),
      severalVfo: held(ft8Entry, state({ id: 'ft8', frequencyHz: null, input: 'vfo', channels: null })),
      severalNone: held(ft8Entry, state({ id: 'ft8', frequencyHz: null, input: 'channels', channels: [] })),
      // The VFO's audio alone, or no samples: none.
      none: [held(entry({ input: 'audio', inputs: ['audio'] }), undefined),
        held(entry({ input: 'none', inputs: ['none'] }), undefined)],
      inputs: [v.recordingInput(aprsEntry, state({ input: 'audio' })),
        v.recordingInput(entry({ input: 'vfo', inputs: ['vfo', 'channel'] }), state({ input: 'vfo' })),
        v.recordingInput(entry({}), undefined), v.recordingInput(entry({ input: 'audio', inputs: ['audio'] })),
        v.recordingInput(ft8Entry, undefined), v.recordingInput(ft8Entry, state({ input: 'vfo' })),
        v.recordingInput(entry({ input: 'channel', inputs: ['channel', 'channels'] }), state({ input: 'channels' }))],
      rows: [v.recordingRow(files[0]), v.recordingRow(files[1]), v.recordingRow(files[3])],
      named: [v.recordingNamed('2026-12-19_13-03-00Z_145.000000MHz_2.400000MSps.sigmf-data'),
        v.recordingNamed('2026-12-19_13-03-00Z_145.000000MHz_0.024000MSps-2.sigmf-data'),
        v.recordingNamed('2026-12-19_13-03-00Z_145.000000MHz_2.400000MSps.sigmf-meta'), v.recordingNamed('x')],
      decoded: [
        v.decodedText({ name: '2026-12-19_13-03-00Z_145.000000MHz_2.400000MSps.sigmf-data', seconds: 44.2,
          read: 0.385, ended: false }),
        v.decodedText({ name: '2026-12-19_13-03-00Z_145.000000MHz_2.400000MSps.sigmf-data', seconds: 44.2,
          read: 0.999, ended: true }),
        v.decodedText({ name: 'other.sigmf-data', seconds: 3, read: 0, ended: false })],
      states: [
        v.stateText(state({ recording: { name: 'a', seconds: 44, read: 0.386, ended: false } }), null, false),
        v.stateText(state({ recording: { name: 'a', seconds: 44, read: 0.386, ended: false } }), 2, false),
        v.stateText(state({ state: 'stopped', why: 'it decoded the recording to its end',
          recording: { name: 'a', seconds: 44, read: 1, ended: true } }), null, false),
        v.stateText(state({ state: 'stopped', why: 'boom', recording: { name: 'a', seconds: 44, read: 0.5,
          ended: false } }), null, false)],
      clocks: [v.resultsClock(kept.get('adsb'), true, 5000), v.resultsClock(kept.get('adsb'), false, 5000),
        v.resultsClock(undefined, true, 5000), v.resultsClock({ entities: [], messages: [], images: [] }, true, 5000),
        v.resultsClock({ entities: [entity('x', {}, 40)], messages: [{ sequence: 1, timeS: 70, fields: {} }],
          images: [] }, true, 5000)],
      rates: [2400000, 1024000, 24000, 38400, 144000].map(v.rateText),
    };
  })(),
  iqs: (() => {
    const aprsEntry = entry({ id: 'aprs', name: 'APRS', input: 'channel', inputs: ['channel', 'audio'],
      reserves: false, journal: 'TNC2' });
    const live = (fields) => state({ id: 'aprs', input: 'channel', channel: { widthHz: 12500, rateHz: 24000 },
      recording: null, channelIq: null, channelIqStopped: null, ...fields });
    return {
      buttons: [v.iqButton(aprsEntry, live({})), v.iqButton(aprsEntry, live({ channelIq: { file: null, startedS: 5,
        bytes: 0 } })), v.iqButton(aprsEntry, live({ channelIq: { file: 'f.sigmf-data', startedS: 5,
        bytes: 3 * 1024 ** 2 } })), v.iqButton(aprsEntry, live({ input: 'vfo', channel: null })),
        v.iqButton(aprsEntry, live({ input: 'audio' })), v.iqButton(aprsEntry, live({ state: 'stopped' })),
        v.iqButton(aprsEntry, live({ recording: { name: 'a', seconds: 1, read: 0, ended: false } })),
        v.iqButton(aprsEntry, undefined)],
      journal: [v.saveButton(aprsEntry, live({})).text, v.saveButton(aprsEntry, live({ input: 'audio' })).text,
        v.saveButton(aprsEntry, live({ recording: { name: 'a', seconds: 1, read: 0, ended: false } })).text],
      stops: [v.iqStopText(live({ channelIqStopped: { reason: 'rate', detail: '' } })),
        v.iqStopText(live({ channelIqStopped: { reason: 'disk', detail: 'No space' } })),
        v.iqStopText(live({ channelIqStopped: { reason: 'plugin', detail: '' } })),
        v.iqStopText(live({ channelIq: { file: null, startedS: 1, bytes: 0 },
          channelIqStopped: { reason: 'space', detail: '' } })),
        v.journalStopText(live({ journalStopped: { reason: 'space', detail: '' } }))],
    };
  })(),
  saves: [v.saveButton(entry({}), state({})), v.saveButton(entry({ journal: 'TNC2' }), undefined),
    v.saveButton(entry({ journal: 'TNC2' }), state({ state: 'off', journal: null })),
    v.saveButton(entry({ journal: 'TNC2' }), state({ state: 'stopped', journal: null })),
    v.saveButton(entry({ name: 'APRS', journal: 'TNC2' }), state({ journal: null })),
    v.saveButton(entry({ name: 'APRS', journal: 'TNC2' }), state({ state: 'waiting',
      journal: { file: null, startedS: 5, bytes: 0, files: [] } })),
    v.saveButton(entry({ name: 'APRS', journal: 'TNC2' }), state({ journal: { file: 'f.txt', startedS: 5,
      bytes: 1536, files: ['f.txt'] } })),
    v.saveButton(entry({ name: 'FT8 and WSPR', journal: 'WSJT-X' }), state({ journal: { file: 'a.txt',
      startedS: 5, bytes: 2048, files: ['a.txt', 'b.txt'] } }))],
  stops: [v.journalStopText(undefined), v.journalStopText(state({ journal: null, journalStopped: null })),
    v.journalStopText(state({ journal: null, journalStopped: { reason: 'plugin', detail: '' } })),
    v.journalStopText(state({ journal: null, journalStopped: { reason: 'space', detail: '' } })),
    v.journalStopText(state({ journal: null, journalStopped: { reason: 'disk', detail: 'No space' } })),
    v.journalStopText(state({ journal: null, journalStopped: { reason: 'later', detail: '' } })),
    v.journalStopText(state({ journal: { file: null, startedS: 1, bytes: 0, files: [] },
      journalStopped: { reason: 'disk', detail: '' } }))],
  bytes: [0, 1023, 1024, 1536, 10 * 1024, 5 * 1024 ** 2, 3.5 * 1024 ** 3, 2 * 1024 ** 5].map(v.bytesText),
  outputTexts: [undefined, output({ on: false, listening: 30005 }), output({ listening: 30005 }),
    output({ listening: 40005, clients: 1 }), output({ listening: 30005, clients: 3 }),
    output({ why: 'port 30005 is in use by another program: decoding goes on without this output' }), output({})]
    .map((one) => v.outputText(entry({}), one)),
  udpTexts: [output({ name: 'wsjtx', listening: 2237 }), output({ name: 'wsjtx' }),
    output({ name: 'wsjtx', why: 'port 0 names no program: choose the port that the program listens on' })]
    .map((one) => v.outputText(entry({ name: 'FT8 and WSPR',
      outputs: [{ name: 'wsjtx', label: 'WSJT-X (UDP)', port: 2237, kind: 'udp' }] }), one)),
  ports: ['30005', ' 40002 ', '1', '65535', '0', '65536', '', '3e4', '30005.5', '-1', 'x'].map(v.outputPort),
  refusedTexts: [undefined, state({}), state({ refused: 1 }), state({ refused: 12 })].map(v.refusedText),
  elsewhere: [v.elsewhereTabs([], null, plugins, label),
    v.elsewhereTabs([radio(1, { plugins: ['adsb'] })], 1, plugins, label),
    v.elsewhereTabs([radio(1, { plugins: ['aprs'] }), radio(2, { plugins: ['aprs', 'adsb', 'gone'] }),
      radio(3, {}), radio(4, { plugins: ['adsb'] })], 1, plugins, label)],
  tabs: (() => {
    const two = [radio(1, { plugins: ['adsb'] }), radio(2, { plugins: ['aprs'] })];
    const opened = v.tabOrder([], v.runningTabs(two, ['adsb'], plugins));
    // Receiver 2 shown: the radios' list says the same, and the order stays.
    const switched = v.tabOrder(opened, v.runningTabs(two, ['aprs'], plugins));
    const started = v.tabOrder(switched, v.runningTabs([radio(1, { plugins: ['adsb', 'aprs'] }), two[1]],
      ['adsb', 'aprs'], plugins));
    const stopped = v.tabOrder(started, v.runningTabs([radio(1, { plugins: ['aprs'] }), two[1]], ['aprs'], plugins));
    const again = v.tabOrder(stopped, v.runningTabs([radio(1, { plugins: ['aprs', 'adsb'] }), two[1]],
      ['adsb', 'aprs'], plugins));
    return { keys: [v.tabKey(null, 'adsb'), v.tabKey(3, 'aprs')],
      alone: v.runningTabs(null, ['adsb', 'aprs'], plugins), opened, switched, started, stopped, again,
      next: [v.nextTab(['1:adsb', '2:aprs', '1:aprs'], '2:aprs'), v.nextTab(['1:adsb', '2:aprs'], '2:aprs'),
        v.nextTab(['1:adsb'], '1:adsb'), v.nextTab(['1:adsb'], '2:aprs'), v.nextTab([], '1:adsb')] };
  })(),
}));
"""


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class PluginsViewTest(unittest.TestCase):
    """plugins.js and the plugins' messages, run in Node.js."""

    @staticmethod
    def run_script(script: str, module: str, *arguments: str):
        done = subprocess.run([NODE, "--input-type=module", "-e", script, (WEB_DIR / module).as_uri(), *arguments],
                              capture_output=True, text=True, timeout=60, check=True)
        return json.loads(done.stdout)

    def test_decodes_the_hello_s_plugins_with_their_settings(self):
        out = self.run_script(DECODE_SCRIPT, "stream.js")["hello"]
        self.assertEqual(out[0], {"id": "adsb", "name": "ADS-B", "family": "open", "input": "receiver",
                                  "inputs": ["receiver"], "modes": [], "reserves": True, "views": ["map", "table"],
                                  "entityNames": {"one": "aircraft", "several": "aircraft"}, "trackS": 120,
                                  "journal": "AVR", "settings": [
                                      {"key": "correct", "name": "Correct one bit", "type": "bool",
                                       "default": True, "options": [], "range": None, "integer": False,
                                       "planned": False, "group": "", "hint": ""},
                                      {"key": "rate", "name": "Sample rate when reserved", "type": "choice",
                                       "default": "2.4", "options": [
                                           {"value": "2.4", "name": "2.4 MS/s"},
                                           {"value": "3.2", "name": "3.2 MS/s, or 2.4 MS/s where refused"}],
                                       "range": None, "integer": False, "planned": False, "group": "",
                                       "hint": ""}],
                                  "suggested": {}, "outputs": [{"name": "beast", "label": "Beast", "port": 30005,
                                                                "kind": "tcp"},
                                                               {"name": "avr", "label": "AVR", "port": 30002,
                                                                "kind": "tcp"},
                                                               {"name": "sbs", "label": "SBS", "port": 30003,
                                                                "kind": "tcp"}],
                                  "transmit": [], "groups": [], "names": False, "notes": [],
                                  "mapOncePlaced": False, "journalName": "Journal", "keys": False,
                                  "transmitPart": None})
        # A newer engine's input and family pass; a malformed setting is left out, the others kept.
        self.assertEqual((out[1]["family"], out[1]["input"], out[1]["inputs"], out[1]["views"], out[1]["modes"]),
                         ("private", "later", ["later", "x"], ["journal"], ["NFM"]))
        # Names that are not one and several, and a length that is not above 0: the core's own.
        self.assertEqual((out[1]["entityNames"], out[1]["trackS"]), ({"one": "entity", "several": "entities"}, 120))
        self.assertEqual(out[1]["settings"], [{"key": "k", "name": "K", "type": "number", "default": 1,
                                               "options": [], "range": [0, 10, 1], "integer": True,
                                               "planned": False, "group": "", "hint": ""}])

    def test_decodes_a_field_s_hint_and_the_pagers_settings(self):
        out = self.run_script(DECODE_SCRIPT, "stream.js")
        # A number's or a text's hint, shown while its field is empty; none for a field that the band plan fills,
        # a box, a malformed one, or from an engine older than them.
        self.assertEqual(out["hints"], ["Automatic", "", "", "Every address", "", ""])
        # The pagers: of private correspondence, their Only these addresses under the family's heading, with the
        # line on the law (plugins.md, What Pagers is).
        entry = out["pagers"]
        self.assertEqual((entry["family"], entry["reserves"]), ("private", True))
        self.assertEqual(entry["settings"][-1], {"key": "only", "name": "Only these addresses", "type": "text",
                                                  "default": "", "options": [], "range": None, "integer": False,
                                                  "planned": False, "group": "Private correspondence",
                                                  "hint": "Every address"})
        self.assertEqual(entry["notes"], [{"group": "Private correspondence", "text": pagers.LAW}])
        # Messages | Addresses, the messages first, the addresses named (pull request 6).
        self.assertEqual((entry["views"], entry["journalName"], entry["names"]), (["journal", "table"], "Messages", True))

    def test_decodes_the_groups_of_a_plugin_s_settings_and_table(self):
        out = self.run_script(DECODE_SCRIPT, "stream.js")
        # The ISM sensors' protocols, a box each under their family's heading, and the table's sections.
        boxes = [setting for setting in out["ism"]["settings"] if setting["group"] and setting["type"] == "bool"]
        self.assertEqual({(box["type"], box["group"]) for box in boxes},
                         {("bool", "Weather protocols"), ("bool", "Tyres protocols"), ("bool", "Meters protocols"),
                          ("bool", "Remotes protocols")})
        # The tyres' and meters' line under their heading; a malformed note left out, none from an engine older
        # than them.
        self.assertEqual(out["ism"]["notes"], [{"group": "Tyres protocols", "text": ism.PRIVATE},
                                               {"group": "Meters protocols", "text": ism.PRIVATE}])
        self.assertEqual(out["notes"], [[{"group": "Tyres protocols", "text": "A line."}], [], []])
        self.assertEqual(len(boxes), len(ism.PROTOCOLS))
        # The described protocols, a setting of type text (9a), which the form of 9b shows; its value, a string,
        # in the plugins state.
        self.assertEqual(out["ism"]["settings"][-1], {"key": "described", "name": "Described protocols",
                                                      "type": "text", "default": "[]", "options": [],
                                                      "range": None, "integer": False, "planned": False,
                                                      "group": "Described protocols", "hint": ""})
        self.assertEqual(len(out["ism"]["settings"]), len(ism.PLUGIN.settings))
        self.assertEqual(out["describedValue"], '[{"name":"Pool"}]')
        # Their map shows once a sensor gives its position.
        self.assertEqual((out["ism"]["views"], out["ism"]["mapOncePlaced"]), (["map", "table", "journal"], True))
        self.assertEqual(out["ism"]["groups"], [{"value": "weather", "name": "Weather"},
                                                {"value": "tyres", "name": "Tyres"},
                                                {"value": "meters", "name": "Meters"},
                                                {"value": "remotes", "name": "Remotes"},
                                                {"value": "described", "name": "Described"}])
        # A malformed group left out; none from an engine older than them.
        self.assertEqual(out["groups"], [[{"value": "weather", "name": "Weather"}], [], []])
        self.assertEqual(out["settingGroups"], ["", "", "Weather protocols"])

    def test_decodes_the_names_of_the_entities(self):
        out = self.run_script(DECODE_SCRIPT, "stream.js")
        # The ISM sensors take names; a plugin from an engine older than the names takes none.
        self.assertEqual(out["names"], [True, False, False])
        # The names that are texts, by their plugin and key; a message without them is dropped.
        self.assertEqual(out["entityNames"], [{"ism:Nexus-TH ch 3": "Garden"}, "malformed", "malformed",
                                              "malformed"])

    def test_decodes_a_plugin_that_a_setting_gives_its_input_and_the_plan_its_frequency(self):
        out = self.run_script(DECODE_SCRIPT, "stream.js")
        self.assertEqual((out["aprs"]["input"], out["aprs"]["inputs"]), ("channel", ["channel", "audio"]))
        frequency = next(setting for setting in out["aprs"]["settings"] if setting["key"] == "frequency_hz")
        self.assertEqual((frequency["default"], frequency["planned"]), (0, True))
        self.assertEqual((out["aprs"]["modes"], out["aprs"]["entityNames"], out["aprs"]["trackS"]),
                         (["NFM"], {"one": "station", "several": "stations"}, 3600))
        # The input that its settings choose; none from a malformed field.
        self.assertEqual(out["taken"], ["audio", None])
        # What its suggestion sets by the plan's types; what is not a setting's value left out, and none from an
        # engine older than the field.
        self.assertEqual(out["aprs"]["suggested"], {"": {"listen": "channel", "width": "12.5"},
                                                    "satellite": {"listen": "channel", "width": "20"}})
        self.assertEqual(out["suggested"], [{"": {"listen": "channel", "n": 2, "on": True}, "z": {}}, {}, {}])

    def test_decodes_the_plugins_state_and_the_results(self):
        out = self.run_script(DECODE_SCRIPT, "stream.js")
        self.assertEqual(out["states"][0], {"plugins": [{"id": "adsb", "state": "running", "why": None,
                                                         "settings": {"correct": True, "rate": "2.4"},
                                                         "lostS": 0.5, "frequencyHz": 1090000000,
                                                         "input": None, "channel": None, "channels": None,
                                                         "fromPlan": [],
                                                         "journal": None,
                                                         "journalStopped": None, "outputs": [],
                                                         "refused": 0, "imageProblem": None, "imageProblemNumber": None,
                                                         "recording": None, "channelIq": None,
                                                         "channelIqStopped": None, "hop": None, "reservation": None}],
                                            "holder": None})
        # An engine older than frequency_hz; then the malformed states.
        self.assertIsNone(out["states"][1]["plugins"][0]["frequencyHz"])
        self.assertEqual(out["states"][2:], [None, None, None, None])
        # The keys that the band plan gives; none from a malformed field.
        self.assertEqual(out["fromPlan"], [["frequency_hz"], []])
        self.assertEqual(out["results"][0], {"id": "adsb", "reset": True, "entities": [
            {"key": "abc", "firstS": 1, "lastS": 2, "news": 3, "fields": {"callsign": "TEST1"}}],
            "messages": [{"sequence": 1, "timeS": 2, "fields": {"text": "hi"}}], "images": None,
            "dropped": None})
        self.assertEqual(out["dropped"], [{"count": 3, "of": 44}, None, None, None, None, None])
        self.assertEqual(out["results"][1:], [None, None, None])

    def test_decodes_a_plugin_s_images(self):
        out = self.run_script(DECODE_SCRIPT, "stream.js")
        # The images that ended, from a plugin that gives them; none from one that gives none (above), and no
        # results from a malformed list or image.
        self.assertEqual(out["images"], [
            [{"number": 2, "key": "", "startedS": 1765000000.5, "label": "Robot 36", "width": 320, "height": 240,
              "fields": {"mode": "Robot 36", "complete": True}, "bytes": 1234, "saved": False, "views": [],
              "viewsBytes": [], "overlayBytes": 0, "thumbnailBytes": 0, "placed": False}],
            [], None, None, None, None, None])
        # A Meteor-M pass's views, the first the one that its size describes, with their bytes; none from an
        # older engine; no results from views and bytes that do not match, a name the engine never gives, the
        # same name twice or a count that is not one.
        self.assertEqual(out["views"], [[["colour", "ch1", "ch2"], [300, 100, 100]], [[], []], None, None, None,
                                        None, None])
        # Its overlay's size, none from an older engine, and no results from a malformed size or a view named as
        # the overlay is asked for.
        # The last from an engine that gives its images over HTTP: read as before without knowing its fields.
        # Its thumbnail's size and whether it has a mesh, neither from an engine older than them.
        self.assertEqual(out["overlays"], [[480, 0, False], [0, 0, False], None, None, None, [480, 93000, True]])
        # Its mesh alone, without a file: none without the mesh, nor another view without its file.
        self.assertEqual(out["meshAlone"], [["mesh", None, [0, 99]], None, None, None])
        # Why its latest image was not saved; none from an empty or malformed field, or an older engine.
        self.assertEqual(out["problems"], ["the disk is full", None, None, None])
        self.assertEqual(out["problemNumbers"], [7, None, None])
        # The recording it decodes and its channel's recording; none from a malformed field or an older engine.
        self.assertEqual(out["decoded"], [{"name": "r.sigmf-data", "seconds": 720.5, "read": 0.25, "ended": False},
                                          None, None, None, None])
        self.assertEqual(out["channelIq"], [[{"file": "c.sigmf-data", "startedS": 5, "bytes": 80,
                                              "files": ["c.sigmf-data"]},
                                             {"reason": "rate", "detail": ""}], [None, None], [None, None]])
        # The channel that its settings choose, for the suggestion's reach; none for another input, from an older
        # engine or from a malformed field.
        self.assertEqual(out["channels"], [{"widthHz": 220_000, "rateHz": 250_000}, None, None, None, None, None])
        # A plugin's band hopping: where it tuned the receiver it holds, or why it cannot reserve one; a malformed
        # field's parts left out, none for another plugin or from an older engine.
        # A reservation that follows the band plan's frequencies, LoRa's.
        self.assertEqual(out["reservations"], [
            {"label": "433 MHz", "why": None, "offered": {"band": ["automatic", "433"]}, "frequenciesHz": [433775000]},
            {"label": None, "why": "no channel", "offered": {}, "frequenciesHz": []},
            {"label": None, "why": None, "offered": {}, "frequenciesHz": []}, None, None])
        self.assertEqual(out["hops"], [
            {"band": "40 m", "next": "20 m", "nextS": 1_800_000_600, "skipped": "30 m", "why": "outside its reach",
             "reserveWhy": None},
            {"band": None, "next": None, "nextS": None, "skipped": None, "why": None, "reserveWhy": "tick it first"},
            {"band": "40 m", "next": "20 m", "nextS": None, "skipped": None, "why": None, "reserveWhy": None},
            None, None])
        # A plugin's several channels, each with what it knows it by; a malformed one left out, and none for another
        # input or from an engine older than the field.
        self.assertEqual(out["several"], [[{"frequencyHz": 50_314_500, "widthHz": 3200, "rateHz": 12_000, "label": "FT8",
                                            "cost": 1}],
                                          [], None, None, None])
        # What it shows: the image being received with the rows that came, RGB, or none; nothing from pixels that
        # are not the rows they say, rows beyond the image or before the first, or a malformed message.
        received = {"key": "k1", "startedS": 10, "label": "Martin 1", "width": 1, "height": 2, "rows": 2,
                    "firstRow": 0, "fields": {"line": 2}, "grey": False, "pixels": [1, 2, 3, 4, 5, 6]}
        fields = {"mode": None, "spectrum": [1, 2]}
        self.assertEqual(out["live"], [
            {"id": "sstv", "fields": fields, "image": received},
            {"id": "sstv", "fields": fields, "image": None},
            {"id": "sstv", "fields": fields, "image": {**received, "firstRow": 1, "pixels": [1, 2, 3]}},
            None, None, None, None, None, None, None,
            # In grey, a byte a point.
            {"id": "sstv", "fields": fields, "image": {**received, "grey": True, "pixels": [1, 2]}}, None])
        # One of its images, a PNG file, which this interface asked for; nothing from another kind of file.
        self.assertEqual(out["pngs"], [{"id": "sstv", "number": 4, "view": None, "png": 12, "mesh": None}, None, None,
                                       None, {"id": "meteor", "number": 2, "view": "ch1", "png": 12, "mesh": None},
                                       None, None])
        # A pass's mesh, a point off the ground null; none from a mesh whose points do not fill its grid, whose rows
        # do not grow, with a degree beyond its range, half a point, a degree that is no number, too many points or
        # no object.
        self.assertEqual(out["meshes"], [[[0, 99], [0, 1567], [10, 10.5, None, 9], [20, 21, None, 21]],
                                         None, None, None, None, None, None, None])

    def test_decodes_a_plugin_s_saved_journal(self):
        out = self.run_script(DECODE_SCRIPT, "stream.js")
        # The journal's format, or none from an empty or malformed one.
        self.assertEqual(out["journals"], ["TNC2", None, None])
        self.assertEqual(out["saved"], [
            # An engine older than the journals in parts: its one file, if made.
            [{"file": "f.txt", "startedS": 5, "bytes": 120, "files": ["f.txt"]}, {"reason": "disk", "detail": "full"}],
            [{"file": None, "startedS": 5, "bytes": 0, "files": []}, None],
            # Malformed journals and stops are none.
            [None, None], [None, None],
            # A journal in parts, FT8 and WSPR's, a file per part; malformed files, its first alone.
            [{"file": "a.txt", "startedS": 5, "bytes": 9, "files": ["a.txt", "b.txt"]}, None],
            [{"file": "a.txt", "startedS": 5, "bytes": 9, "files": ["a.txt"]}, None]])
        # A journal and an image in the recordings' list, without a frequency, which an audio recording needs.
        self.assertEqual(out["recordings"], [
            {"files": [{"name": "n.txt", "kind": kind, "startedS": 5, "frequencyHz": None, "mode": "aprs",
                        "rateHz": None, "meta": None, "bytes": 27, "seconds": None, "running": True}],
             "more": 0, "freeBytes": None, "problem": ""} for kind in ("journal", "image")] + [None])

    def test_decodes_a_plugin_s_local_outputs(self):
        out = self.run_script(DECODE_SCRIPT, "stream.js")
        # Each output's state, a malformed one left out; none from a malformed field or an older engine.
        self.assertEqual(out["outputs"], [
            [{"name": "beast", "on": True, "port": 30005, "listening": 30005, "clients": 2, "why": None},
             {"name": "avr", "on": True, "port": 0, "listening": None, "clients": 0, "why": "port 0 is refused"}],
            [], []])
        # The hello's outputs, the same.
        self.assertEqual(out["declared"], [[{"name": "beast", "label": "Beast", "port": 30005, "kind": "tcp"},
                                            {"name": "wsjtx", "label": "W", "port": 2237, "kind": "udp"},
                                            {"name": "later", "label": "L", "port": 2, "kind": "tcp"}], [], []])
        # The frames to transmit refused since it started; 0 from a malformed field or an older engine.
        self.assertEqual(out["refused"], [3, 0, 0, 0, 0])

    def test_decodes_a_plugin_s_transmit_functions(self):
        out = self.run_script(DECODE_SCRIPT, "stream.js")
        # APRS's five, in the engine's order (outputs-and-transmit.md, The interface).
        self.assertEqual([function["name"] for function in out["aprs"]["transmit"]],
                         ["Position beacon", "Acknowledgements", "Messages", "Digipeating", "Frames from KISS"])
        # A malformed function left out; none from a malformed field or an engine older than them.
        self.assertEqual(out["transmit"], [[{"id": "beacon", "name": "Position beacon", "line": "Your position",
                                             "settings": []}], [], []])
        # The beacon's and the messages' settings, greyed under them; a malformed one left out.
        self.assertEqual([[one["label"] for one in function["settings"]] for function in out["aprs"]["transmit"]],
                         [["Interval", "Symbol", "Comment", "Path"], [], ["Path"], [], []])
        self.assertEqual(out["transmitSettings"], [[{"label": "Interval", "value": "30 min"},
                                                    {"label": "Comment", "value": ""}], [], []])

    def test_decodes_the_antenna_position(self):
        # A position, then none set, then the malformed messages, which are dropped.
        self.assertEqual(self.run_script(DECODE_SCRIPT, "stream.js")["antenna"], [
            {"latitude": 48.85837, "longitude": 2.29448}, "malformed", "malformed", "malformed", "malformed",
            "malformed", "malformed"])

    def test_decode_s_lines(self):
        out = self.run_script(VIEW_SCRIPT, "plugins.js")
        # The input that the state names before the hello's.
        self.assertEqual(out["inputs"], ["A whole receiver · 1090.000 MHz", "A whole receiver", "The VFO's audio",
                                         "The 433.920 MHz channel of the span", "Its own input", "The VFO's audio",
                                         "The 144.800 MHz channel of the span", "The VFO's audio in NFM",
                                         "The VFO's channel",
                                         "The band plan's FT8 and WSPR frequencies within the span",
                                         "The band plan's frequencies within the span",
                                         "The band plan's A, B and C frequencies within the span",
                                         # LoRa's, some of which its settings give.
                                         "Its channels within the span"])
        self.assertEqual(out["ownChannelsChoice"], "Decodes its channels within the span, waiting while none lies "
                                                   "there.")
        self.assertEqual(out["channelsChoice"], "Decodes the band plan's FT8 and WSPR frequencies within the span, "
                                                "waiting while none lies there.")
        # A plugin of several channels whose reservation follows the clock, FT8 and WSPR's band hopping: its
        # channels of the span, then the receiver reserved, which its settings may refuse, saying why.
        channels = ["This receiver", "run", "Decodes the band plan's FT8 frequencies within the span, waiting while "
                                            "none lies there."]
        self.assertEqual(out["hopChoices"], [
            [channels, ["This receiver, reserved", "reserve", "Reserved, following its band hopping."]],
            [channels, ["This receiver, reserved", None, "Tick Follow WSPR's band hopping first."]]])
        # One whose reservation follows the band plan's frequencies, LoRa's, likewise.
        self.assertEqual([choices[1] for choices in out["plannedChoices"]], [
            ["This receiver, reserved", "reserve", "Reserved and set to its channels at 433 MHz."],
            ["This receiver, reserved", None, "No channel to decode at 440 MHz."]])
        self.assertEqual(out["states"], [
            {"text": "Off", "kind": "off"}, {"text": "Running on receiver 2, reserved", "kind": "ok"},
            {"text": "Running", "kind": "ok"},
            {"text": "Waiting: 1090.000 MHz lies outside the span", "kind": "wait"},
            {"text": "Stopped by an error on receiver 1: boom", "kind": "error"}])

    def test_start_says_what_happens_to_each_receiver(self):
        (alone, fixed, running, several, audio, channel, chosen, reserving, reserving_several, modes, heard, vfo,
         unset) = self.run_script(VIEW_SCRIPT, "plugins.js")["choices"]
        self.assertEqual(alone, [{"radio": None, "label": "This receiver", "action": "reserve",
                                  "text": "Reserved and set to 1090.000 MHz."}])
        self.assertEqual(fixed[0]["action"], "run")
        self.assertEqual(fixed[0]["text"], "Decodes its span, waiting while 1090.000 MHz lies outside.")
        self.assertEqual((running[0]["action"], running[0]["text"]), (None, "It runs there already."))
        self.assertEqual([(choice["radio"], choice["label"], choice["action"], choice["text"]) for choice in several], [
            (1, "Receiver 1", None, "Reserved for APRS: release it first."),
            (2, "Receiver 2", "run", "Decodes its span, waiting while 1090.000 MHz lies outside."),
            (3, "Receiver 3", None, "It runs there already."),
            (4, "Receiver 4", "reserve", "Reserved and set to 1090.000 MHz.")])
        self.assertEqual(audio[0]["text"], "Decodes its VFO's audio, wherever the VFO is.")
        self.assertEqual(channel[0]["text"],
                         "Decodes the channel at 433.920 MHz, waiting while it lies outside the span.")
        # A channel's plugin set to the VFO's audio decodes it.
        self.assertEqual(chosen[0]["text"], "Decodes its VFO's audio, wherever the VFO is.")
        # A channel's plugin that may reserve its receiver, the ISM sensors': its channel, then the receiver
        # reserved, on each receiver; the simulated band says that it does not tune, one that runs it says so once.
        self.assertEqual(reserving, [
            {"radio": None, "label": "This receiver", "action": "run",
             "text": "Decodes the channel at 433.920 MHz, waiting while it lies outside the span."},
            {"radio": None, "label": "This receiver, reserved", "action": "reserve",
             "text": "Reserved and set to 433.920 MHz."}])
        self.assertEqual([(choice["radio"], choice["label"], choice["action"], choice["text"])
                          for choice in reserving_several], [
            (1, "Receiver 1", "run", "Decodes the channel at 433.920 MHz, waiting while it lies outside the span."),
            (1, "Receiver 1, reserved", None, "Reserved for APRS: release it first."),
            (2, "Receiver 2", "run", "Decodes the channel at 433.920 MHz, waiting while it lies outside the span."),
            (2, "Receiver 2, reserved", None, "This receiver does not tune."),
            (3, "Receiver 3", None, "It runs there already.")])
        # The VFO's modes that it decodes.
        self.assertEqual(modes[0]["text"], "Decodes its VFO's audio in NFM or AM, wherever the VFO is.")
        # The VFO's audio, a plugin with a channel too, the weather fax's: reserved, the receiver is tuned for it.
        self.assertEqual([(choice["action"], choice["text"]) for choice in heard], [
            ("run", "Decodes its VFO's audio in USB, wherever the VFO is."),
            ("reserve", "Reserved and set to its frequency.")])
        # The VFO's channel, the pagers' Listen's default: reserved, the receiver is tuned for its own channel.
        self.assertEqual(vfo, [
            {"radio": None, "label": "This receiver", "action": "run",
             "text": "Decodes the VFO's channel, wherever the VFO is, in any mode."},
            {"radio": None, "label": "This receiver, reserved", "action": "reserve",
             "text": "Reserved and set to 439.9875 MHz."}])
        self.assertEqual(unset[1]["text"], "Reserved and set to its frequency.")

    def test_the_results_kept_and_counted(self):
        out = self.run_script(VIEW_SCRIPT, "plugins.js")
        self.assertEqual(out["kept"], [["a", "b"], [1, 2], 1000, 5])
        # A plugin that gives images counts them, and keeps them as its results give them, newest first; none
        # kept from results without images.
        self.assertEqual(out["counts"], [2, 2, 0, 2])
        self.assertEqual(out["pictures"], [[3, 2], []])

    def test_the_flex_messages_dropped_are_said_in_amber_beyond_half(self):
        out = self.run_script(VIEW_SCRIPT, "plugins.js")["pagers"]
        line = lambda text, warn: {"text": f"FLEX: {text} check failed", "warn": warn}      # noqa: E731
        self.assertEqual(out["dropped"], [
            None, line("3 of 44 messages dropped, their", False), line("22 of 44 messages dropped, their", False),
            line("23 of 44 messages dropped, their", True), line("1 of 1 message dropped, its", True),
            None])
        self.assertIsNone(out["none"])

    def test_the_table(self):
        out = self.run_script(VIEW_SCRIPT, "plugins.js")
        self.assertEqual(out["names"], ["Altitude", "Vertical rate", "Call sign", "Signal", "Speed type",
                                        "Frequency", "On ground", "Tri-state", "Presses"])
        self.assertEqual(out["cells"], ["32,000 ft", "211.5°", "-1,280 ft/min", "-8.5 dBFS", "433.920 MHz",
                                        "AFR1", "yes", "—", "—", "[1]"])
        # The meters' values in the clear (ISM's pull request 7b), each unit by its key's end.
        self.assertEqual(out["meters"], [
            ["Volume", "123.456 m³"], ["Volume month 1", "1.5 m³"], ["Energy", "12 kWh"], ["Energy", "7 MJ"],
            ["Max power", "900 W"], ["Volume flow", "0.25 m³/h"], ["Volume flow", "1 m³/min"],
            ["Volume flow", "0.007 l/s"], ["Mass", "3 kg"], ["Mass flow", "4 kg/h"], ["Power", "7,000 J/h"],
            ["Temperature difference", "2.5 K"], ["On time", "3 h"], ["Operating time", "4 d"], ["On time", "5 min"],
            ["Pressure", "200 kPa"], ["HCA units", "9"], ["Date and time", "2026-07-15T14:30:00"]])
        self.assertEqual(out["columns"], ["callsign", "address", "altitude_ft", "speed_kt", "level_dbfs", "frames"])
        # FT8 and WSPR's: the call sign, the mode and where it was heard, then the locator and what follows from it, the
        # signal, a beacon's power and the decodes; the latitude and longitude left to the map, the locator saying where,
        # and the map's own fields left out; the message after Seen.
        self.assertEqual(out["stations"]["keys"], ["callsign", "mode", "band", "dial_hz", "locator", "distance_km",
                                                   "bearing_deg", "snr_db", "power_dbm", "decodes", "message"])
        self.assertEqual(out["stations"]["cells"], [["Power", "23 dBm"], ["SNR", "-3 dB"], ["Dial", "50.350 MHz"]])
        # A table per group that has an entity, in the order declared, each with its own columns, the group's
        # field left out, then Other; one table without groups or without entities.
        grouped, whole, empty = out["sections"]
        self.assertEqual(grouped, [["Weather", ["w1", "w2"], ["model", "temperature_c", "humidity_pct"]],
                                   ["Remotes", ["r1"], ["model", "button", "tri_state", "presses"]],
                                   ["Other", ["x1", "n1"], ["model"]]])
        self.assertEqual(whole, [["", ["w1", "r1"], ["model", "temperature_c", "button", "family", "tri_state",
                                                      "presses"]]])
        self.assertEqual(empty, [["", [], []]])
        # A group's columns whatever order its entities came in (acceptance on 0.44.0, 2026-12-15): what names
        # the sensor first, then the values known in a fixed order, the others by name, the battery, and the
        # frequency, signal and frames last.
        first, *others = out["arrivals"]
        self.assertEqual(first, [
            ["model", "identifier", "channel", "temperature_c", "humidity_pct", "battery", "frequency_hz",
             "level_db", "frames"],
            ["model", "identifier", "channel", "device", "mode", "encrypted", "energy_kwh", "volume_m3",
             "frequency_hz", "level_db", "frames"]])
        for keys in others:
            self.assertEqual(keys, first)
        # A table without groups too, APRS's: its columns whichever station came first.
        # The pagers' (plugins.md, Where Pagers' audit stands): the message right after its address, Seen last; FT8's
        # message stays last, after Seen.
        self.assertEqual(out["pagers"]["keys"], 2 * [["address", "message", "protocol", "function", "type", "pages"]])
        self.assertEqual(out["pagers"]["seenAt"], [6, 2, 0, 1])
        self.assertEqual(out["pagers"]["long"], [True, False, False])
        # The card shows it whole, last; FT8's as any other field.
        self.assertEqual([detail["name"] for detail in out["pagers"]["card"]],
                         ["Address", "Protocol", "Function", "Type", "Pages", "Seen", "Message"])
        self.assertEqual(out["pagers"]["card"][-1], {"name": "Message", "value": "TEST PAGE", "long": True})
        self.assertEqual([detail["name"] for detail in out["pagers"]["ft8"]], ["Mode", "Message", "Seen"])
        first, *others = out["plain"]
        self.assertEqual(first, ["callsign", "symbol", "latitude", "longitude", "speed_km_h", "course_deg", "mic_e",
                                 "comment", "status", "wind_speed_km_h", "temperature_c", "humidity_pct", "path",
                                 "packets"])
        for keys in others:
            self.assertEqual(keys, first)
        # AIS's stations (its pull request 4): a section per family, the station's name, then its MMSI and values
        # in their order, its position, and its channel, level and messages last; a station of no family under
        # Other; a ship's sizes in metres, never converted.
        self.assertEqual(out["ais"]["sections"], [
            ["Vessels", ["200000102", "200000101"],
             ["name", "mmsi", "call_sign", "imo", "ship_type", "class", "status", "speed_kt", "course_deg",
              "heading_deg", "turn_deg_min", "length_metres", "beam_metres", "draught_metres", "destination", "eta",
              "cargo_report_code", "cargo_class_code", "cargo_quantity", "latitude", "longitude", "ais_channel",
              "level_dbfs", "messages"]],
            ["Base stations", ["002000103"],
             ["mmsi", "utc", "latitude", "longitude", "ais_channel", "level_dbfs", "messages"]],
            ["Weather", ["002000103 -30.60000 -120.30000"],
             ["mmsi", "utc", "wind_speed_kt", "wind_from_deg", "air_temperature_c", "relative_humidity_pct",
              "pressure_hpa", "current_speed_kt", "sea_state", "salinity_ppt", "ice", "latitude", "longitude",
              "ais_channel", "level_dbfs", "messages"]],
            ["VTS targets", ["002000301 target MMSI 200000201"],
             ["mmsi", "speed_kt", "course_deg", "target_identifier", "target_identifier_type", "second", "latitude",
              "longitude", "ais_channel", "level_dbfs", "messages"]],
            ["Traffic signals", ["002000302 41.20000 -29.80000"],
             ["name", "mmsi", "service", "signal", "next_shift", "latitude", "longitude", "ais_channel", "level_dbfs",
              "messages"]],
            # An area notice's and a route's outline is the map's alone, never a column.
            ["Area notices", ["002000401 notice 7"],
             ["name", "mmsi", "start_utc", "duration_min", "text", "latitude", "longitude", "ais_channel",
              "level_dbfs", "messages"]],
            ["Routes", ["002000402 route 9"],
             ["name", "mmsi", "sender_class", "waypoints", "latitude", "longitude", "ais_channel", "level_dbfs",
              "messages"]],
            ["Other", ["970000104"], ["name", "mmsi", "ais_channel", "level_dbfs", "messages"]]])
        self.assertEqual(out["ais"]["names"], ["MMSI", "IMO", "ETA", "UTC", "Type", "Type", "Rate of turn", "Channel",
                                               "Length", "Draught", "Off position", "Call sign", "Wind from",
                                               "Sea state (Beaufort)", "Surface current speed", "Current 2 depth",
                                               "Relative humidity", "Salinity", "Lloyd's ship type",
                                               "VHF working channel", "Equipment working", "Shaft power", "Bunker",
                                               "Ice deposit", "Present weather code", "Visibility", "Start (UTC)",
                                               "Duration", "Sent by", "Conductivity", "Water pressure",
                                               "Wind forecast valid", "Cargo identifier code", "Cargo quantity",
                                               "ENI", "UN country", "Gauge ID", "Measured (UTC)",
                                               "Direction of impact", "Bridge clearance",
                                               "Shipboard personnel on board", "Convoy formation", "Barges",
                                               "Barges by ENI", "Action", "Supply voltage", "Analogue input 1",
                                               "RACON", "Health", "Digital inputs on", "Lockage order",
                                               "Water flow", "Vessels", "UN/LOCODE place", "Vessels waiting upbound",
                                               "Wait upbound", "Average lockage time", "Upper pool, change over 24 h",
                                               "Weather", "Stoppage from (UTC)", "Next waypoint ETA (UTC)",
                                               "Unexpected version"])
        # The units that the circular's applications add, a visibility in kilometres converted as a distance.
        self.assertEqual(out["ais"]["cells"], ["19.7°/min", "150 m", "8.4 m", "1,476 ft", "12.3 kt", "38.5 ‰",
                                               "5 NM", "1,013 hPa", "0.35 m", "12,000 hp", "1,500 t", "3 cm",
                                               "2.8 NM", "120 min", "4.25 S/m", "12.5 dbar", "12.5 V",
                                               "7,120 m³/s", "45 min", "-0.5 m"])
        # By key; by altitude, those without it last either way; by the latest news.
        self.assertEqual(out["sorted"], [["a", "b", "c"], ["b", "c", "a"], ["c", "b", "a"], ["c", "a", "b"]])
        self.assertEqual(out["seen"], ["now", "30 s", "2 min", "now"])
        self.assertEqual(out["journal"], "Altitude: 100 ft · Text: hi")
        # A plugin's own line and its frame; a line that is not a text gives the fields, a frame that is not
        # a text stays among them.
        self.assertEqual(out["says"], [["QA1AA: Status", "QA1AA>APRS:>Status"], ["Says: 7", "F"],
                                       ["Text: hi · Frame: 3", ""]])
        # A message's sender, whom its Reply, greyed, would answer; the field left out of a line without says.
        self.assertEqual(out["replies"], [[0, "QA1AA-9", "Message to QA1BB: Hi"], [1, "", "Status"],
                                          [2, "QA1AA", "Text: hi"], [3, "", "x"]])

    def test_the_units_chosen(self):
        out = self.run_script(VIEW_SCRIPT, "plugins.js")
        # Converted and rounded to the unit's decimals, a speed under 10 to a tenth; a rounded zero without
        # its sign; a unit that converts none kept.
        self.assertEqual(out["metric"], ["9,754 m", "-6.5 m/s", "0 m/s", "833 km/h", "22.9 km", "211.5°"])
        self.assertEqual(out["imperial"], ["518 mph", "14.2 mi", "6.2 mi"])
        self.assertEqual(out["metricJournal"], "Altitude: 30 m · Text: hi")
        # A line's values between braces, in the units chosen: aviation's, then metric's as they came.
        self.assertEqual(out["saysUnits"], [
            ["Position -30.50000, -120.00000, 42 kt, 1,234 ft", "Weather 20 °C, wind 8.7 kt, gusts 13 kt",
             "Status: {speed_km_h} and {altitude_m}", "Odd {speed_km_h} {altitude_m} {constructor} {frame}"],
            ["Position -30.50000, -120.00000, 77.8 km/h, 376 m", "Weather 20 °C, wind 16.1 km/h, gusts 24.1 km/h",
             "Status: {speed_km_h} and {altitude_m}", "Odd {speed_km_h} {altitude_m} {constructor} {frame}"]])
        self.assertEqual(out["metricAircraft"], ["10,363 m"])
        # A map always, never, or for the ISM sensors once one of them is placed, within the globe.
        self.assertEqual(out["showsMap"], [False, False, False, True, True, True, False, True, False])
        self.assertEqual(out["metricDetails"], ["TWO", "B", "9,754 m", "3", "40 s"])

    def test_a_setting_s_value_as_typed(self):
        self.assertEqual(self.run_script(VIEW_SCRIPT, "plugins.js")["values"], [
            {"value": False}, {"error": "Rate: not one of its choices"}, {"value": 5},
            {"error": "Count: a whole number"}, {"error": "Count: from 0 to 10"}, {"error": "Count: not a number"},
            {"error": "Count: not a number"}])

    def test_a_frequency_setting(self):
        out = self.run_script(VIEW_SCRIPT, "plugins.js")
        found = out["frequencies"]
        # A number whose key ends with _hz alone.
        self.assertEqual(found[:3], [True, False, False])
        # In MHz; empty while the band plan gives it; another number as it is.
        self.assertEqual(found[3:6], ["144.800", "", "5"])
        # At its default, a field with a hint is empty, LoRa's free channel's "Off", and emptied, back to it.
        self.assertEqual(out["hinted"], ["", "144.800", {"value": 0}, "", "144800000", {"value": 0}])
        # Typed in MHz; empty, the band plan's (its default) for a planned one alone; out of its range or not
        # a frequency refused.
        self.assertEqual(found[6:], [{"value": 144800000}, {"value": 144390000}, {"value": 0},
                                     {"error": "Frequency: not a frequency"}, {"error": "Frequency: not a frequency"},
                                     {"error": "Frequency: not a frequency"}])

    def test_the_chips_and_the_lock_s_card(self):
        out = self.run_script(VIEW_SCRIPT, "plugins.js")
        self.assertEqual(out["chips"], [[], [
            {"id": "adsb", "name": "ADS-B", "lock": True,
             "title": "ADS-B holds this receiver: what it holds, Show or Release"}], [
            {"id": "adsb", "name": "ADS-B", "lock": False, "title": "Show ADS-B"},
            {"id": "aprs", "name": "APRS", "lock": False, "title": "Show APRS"}]])
        self.assertEqual(out["holds"], [
            "ADS-B holds receiver 1 at 1090.000 MHz, 2.4 MS/s: its centre frequency, its sample rate, the device "
            "and the scans wait for its release. The gain, the antenna and the correction stay yours, and the VFO "
            "tunes within the span.",
            "ADS-B holds this receiver: its centre frequency, its sample rate, the device and the scans wait for "
            "its release. The gain, the antenna and the correction stay yours, and the VFO tunes within the span."])

    def test_the_map_s_aircraft(self):
        # Those with a position alone; the track first, then the heading; a colour named by a text alone; the
        # call sign, the name, the address, then the key as the label; the altitude as the table writes it.
        self.assertEqual(self.run_script(VIEW_SCRIPT, "plugins.js")["aircraft"], [
            {"key": "a", "latitude": 50.2, "longitude": -30.4, "directionDeg": 119.4, "label": "TEST101",
             "detail": "34,000 ft", "shape": "heavy", "colour": "cargo", "outlined": False, "dimmed": False,
             "shapes": []},
            {"key": "b", "latitude": -33.86, "longitude": 151.2, "directionDeg": 270, "label": "Ship",
             "detail": "", "shape": None, "colour": None, "outlined": False, "dimmed": False, "shapes": []},
            {"key": "c", "latitude": 1, "longitude": 2, "directionDeg": None, "label": "C", "detail": "",
             "shape": None, "colour": None, "outlined": False, "dimmed": False, "shapes": []},
            {"key": "d", "latitude": 1, "longitude": 2, "directionDeg": None, "label": "d", "detail": "",
             "shape": None, "colour": None, "outlined": False, "dimmed": False, "shapes": []},
            # The course after the heading, the altitude in metres, an object drawn hollow.
            {"key": "j", "latitude": 1, "longitude": 2, "directionDeg": 90, "label": "j", "detail": "3,937 ft",
             "shape": "house", "colour": None, "outlined": True, "dimmed": False, "shapes": []},
            {"key": "k", "latitude": 1, "longitude": 2, "directionDeg": 10, "label": "k", "detail": "",
             "shape": None, "colour": None, "outlined": False, "dimmed": False, "shapes": []},
            # On the ground: "ground" where the altitude would be, drawn dimmed; on_ground true alone.
            {"key": "l", "latitude": 1, "longitude": 2, "directionDeg": 36.6, "label": "TEST404", "detail": "ground",
             "shape": None, "colour": None, "outlined": False, "dimmed": True, "shapes": []},
            {"key": "m", "latitude": 1, "longitude": 2, "directionDeg": None, "label": "m", "detail": "1,500 ft",
             "shape": None, "colour": None, "outlined": False, "dimmed": False, "shapes": []},
            {"key": "n", "latitude": 1, "longitude": 2, "directionDeg": None, "label": "n", "detail": "",
             "shape": None, "colour": None, "outlined": False, "dimmed": False, "shapes": []},
            # An AIS area notice's outline across the antimeridian, and its copy at the map's other edge.
            {"key": "o", "latitude": -41, "longitude": 179, "directionDeg": None, "label": "Caution: divers down",
             "detail": "", "shape": "obstacle", "colour": "default", "outlined": False, "dimmed": False,
             "shapes": [{"kind": "line", "points": [[-41, 179], [-41, 181]]},
                        {"kind": "line", "points": [[-41, -181], [-41, -179]]}]},
            # A rounded position, LoRa's Meshtastic nodes': its cell while it is selected alone.
            {"key": "p", "latitude": 1, "longitude": 2, "directionDeg": None, "label": "Boat", "detail": "",
             "shape": None, "colour": None, "outlined": True, "dimmed": False, "shapesWhenSelected": True,
             "shapes": [{"kind": "area", "points": [[0, 1], [0, 3], [2, 3], [2, 1]]}]}])

    def test_a_plugin_s_possessive(self):
        # A name ending in a lowercase s takes the apostrophe alone; an acronym keeps 's.
        out = self.run_script(VIEW_SCRIPT, "plugins.js")
        self.assertEqual(out["possessives"], ["ADS-B's", "APRS's", "Satellites'", "SSTV's"])

    def test_the_save_button_and_why_a_journal_stopped(self):
        out = self.run_script(VIEW_SCRIPT, "plugins.js")
        # None for a plugin that saves no journal, or does not run.
        self.assertEqual(out["saves"][:4], [None, None, None, None])
        self.assertEqual(out["saves"][4:], [
            {"text": "Save", "pressed": False, "size": "", "label": "Save APRS's journal",
             "title": "Saves each frame into the recordings folder, as TNC2 lines"},
            {"text": "Save", "pressed": True, "size": "starting", "label": "Stop saving APRS's journal",
             "title": "Saving APRS's journal"},
            {"text": "Save", "pressed": True, "size": "1.5 KiB", "label": "Stop saving APRS's journal",
             "title": "f.txt"},
            # A journal in parts: every file, the size of all together.
            {"text": "Save", "pressed": True, "size": "2.0 KiB", "label": "Stop saving FT8 and WSPR's journal",
             "title": "a.txt\nb.txt"}])
        # Nothing while saving, nor for a journal stopped with its plugin.
        self.assertEqual(out["stops"], [
            "", "", "", "Saving stopped: less than 2 GiB is free on its disk",
            "Saving stopped: a disk error (No space)", "Saving stopped: an unknown reason", ""])
        self.assertEqual(out["bytes"], ["0 B", "1023 B", "1.0 KiB", "1.5 KiB", "10 KiB", "5.0 MiB", "3.5 GiB",
                                        "2048 TiB"])

    def test_the_recordings_that_a_decoder_may_decode(self):
        out = self.run_script(VIEW_SCRIPT, "plugins.js")["recordings"]
        # The I/Q recordings alone, not one that runs, those that hold the channel, newest first as listed.
        self.assertEqual(out["channel"], {"files": ["a.sigmf-data", "b.sigmf-data"], "others": 2,
                                          "frequencyHz": 144800000})
        self.assertEqual(out["wide"], {"files": ["a.sigmf-data"], "others": 3, "frequencyHz": 144800000})
        self.assertEqual(out["audio"], {"files": ["a.sigmf-data", "b.sigmf-data"], "others": 2,
                                        "frequencyHz": 144800000})
        self.assertEqual(out["unset"], {"files": [], "others": 4, "frequencyHz": None})
        self.assertEqual(out["reserving"], {"files": ["a.sigmf-data"], "others": 3, "frequencyHz": 145100000})
        self.assertEqual(out["anySpan"]["files"], ["a.sigmf-data", "b.sigmf-data", "c.sigmf-data", "d.sigmf-data"])
        self.assertEqual(out["none"], [None, None])
        self.assertEqual(out["inputs"], ["channel", "channel", "receiver", None, "channels", "channels", "channels"])

    def test_the_recordings_that_a_decoder_of_several_channels_may_decode(self):
        out = self.run_script(VIEW_SCRIPT, "plugins.js")["recordings"]
        # One of its channels within the span is enough, whole and at its rate; the list's heading names none.
        self.assertEqual(out["several"], {"files": ["a.sigmf-data", "d.sigmf-data"], "others": 2, "frequencyHz": None})
        self.assertEqual(out["severalEdge"], {"files": [], "others": 4, "frequencyHz": None})
        # On the VFO, the engine takes its channels, which the state does not give: the engine says why it refuses.
        self.assertEqual(out["severalVfo"], {"files": ["a.sigmf-data", "b.sigmf-data", "c.sigmf-data", "d.sigmf-data"],
                                             "others": 0, "frequencyHz": None})
        self.assertEqual(out["severalNone"], {"files": [], "others": 4, "frequencyHz": None})

    def test_the_channels_decoded_are_those_that_the_engine_takes(self):
        # Centre, width, rate and cost: a costly one left out alone, one that needs a higher rate, those at the
        # span's edges.
        apart = [(433_100_000 + 200_000 * index, 125_000, 250_000, 1) for index in range(9)]
        cases = [
            (apart, 433_900_000, 2_400_000), (apart, 433_900_000, 1_000_000), (apart, 433_900_000, 249_999),
            ([*apart[:5], (434_000_000, 250_000, 500_000, 2), *apart[5:]], 433_900_000, 2_400_000),
            ([(433_900_000, 250_000, 500_000, 2), (433_775_000, 125_000, 250_000, 1)], 433_875_000, 325_000),
            ([*[(1_000_000, 100_000, 100_001, 2.5)] * 4, (1_000_000, 90_000, 100_001, 1)], 1_000_000, 200_000),
            ([(1_050_000, 100_000, 100_001, 6), (950_000, 100_000, 100_001, 1), (949_999, 100_000, 100_001, 1),
              (1_050_001, 100_000, 100_001, 1)], 1_000_000, 200_000),
            # A recording of that channel alone, at the rate that it needs.
            ([(433_900_000, 250_000, 500_000, 2)], 433_900_000, 500_000)]
        out = self.run_script(VIEW_SCRIPT, "plugins.js", json.dumps(cases))["decodedAtOnce"]
        self.assertEqual((out["most"], out["none"]), (MAX_DECODED, []))
        expected = []
        for channels, centre_hz, rate_hz in cases:
            within = [one for one in (ChannelInput(hz, width, rate, cost=cost) for hz, width, rate, cost in channels)
                      if channel_waits(one, centre_hz, rate_hz) is None]
            expected.append([[one.frequency_hz for one in some] for some in (within, first_decoded(within))])
        self.assertEqual(out["taken"], expected)
        self.assertEqual([len(taken) for _, taken in expected], [6, 5, 0, 6, 1, 3, 1, 1])

    def test_a_recording_as_its_row_and_the_head_say_it(self):
        out = self.run_script(VIEW_SCRIPT, "plugins.js")["recordings"]
        # Local time, as the Record menu writes it: the start alone is checked for its form.
        self.assertRegex(out["rows"][0]["when"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
        self.assertEqual([row["what"] for row in out["rows"]], [
            "145.000 MHz · 2.400 MS/s · 0:12 · 220 MiB", "144.800 MHz · 24 kS/s · 0:40 · 7.3 MiB",
            "433.920 MHz · 1.024 MS/s"])
        self.assertEqual(out["named"], [
            {"startedS": 1797685380, "frequencyHz": 145000000, "rateHz": 2400000},
            {"startedS": 1797685380, "frequencyHz": 145000000, "rateHz": 24000}, None, None])
        running, ended, other = out["decoded"]
        self.assertRegex(running["what"], r"^Recording of \d{4}-\d{2}-\d{2} \d{2}:\d{2} · 145.000 MHz · 2.400 MS/s$")
        self.assertEqual((running["read"], ended["read"]), ("17 of 44 s", "44 of 44 s"))
        self.assertEqual(other, {"what": "Recording other.sigmf-data", "read": "0 of 3 s"})
        self.assertEqual(out["states"], [
            {"text": "Decoding a recording · 38%", "kind": "ok"},
            {"text": "Decoding a recording on receiver 2 · 38%", "kind": "ok"},
            {"text": "Decoded to its end", "kind": "done"},
            {"text": "Stopped by an error: boom", "kind": "error"}])
        self.assertEqual(out["rates"], ["2.400 MS/s", "1.024 MS/s", "24 kS/s", "38.4 kS/s", "144 kS/s"])

    def test_the_results_clock_while_a_recording_is_decoded(self):
        # The latest entity or message on a recording's clock; the wall clock otherwise, or with nothing yet.
        self.assertEqual(self.run_script(VIEW_SCRIPT, "plugins.js")["recordings"]["clocks"],
                         [100, 5000, 5000, 5000, 70])

    def test_save_i_q_beside_save_journal(self):
        out = self.run_script(VIEW_SCRIPT, "plugins.js")["iqs"]
        idle, starting, saving, vfo, audio, stopped, recorded, missing = out["buttons"]
        self.assertEqual(idle, {"text": "Save I/Q", "pressed": False, "size": "",
                                "label": "Save APRS's channel as I/Q",
                                "title": "Saves the channel's I/Q into the recordings folder, 24 kS/s in 32-bit "
                                         "floats, about 11 MiB a minute"})
        self.assertEqual((starting["pressed"], starting["size"], starting["label"]),
                         (True, "starting", "Stop saving APRS's channel"))
        self.assertEqual((saving["size"], saving["title"]), ("3.0 MiB", "f.sigmf-data"))
        # The VFO's channel: its rate is not told.
        self.assertEqual(vfo["title"], "Saves the channel's I/Q into the recordings folder, in 32-bit floats")
        # No channel, not running, or on a recording: none.
        self.assertEqual([audio, stopped, recorded, missing], [None, None, None, None])
        self.assertEqual(out["journal"], ["Save journal", "Save", "Save"])
        self.assertEqual(out["stops"], [
            "I/Q saving stopped: its channel's rate changed", "I/Q saving stopped: a disk error (No space)", "", "",
            "Journal saving stopped: less than 2 GiB is free on its disk"])

    def test_the_other_receivers_tabs(self):
        # Beside the tabs of the receiver shown, one per plugin that runs on another receiver, in the
        # receivers' order and the hello's; none with one receiver, nor for a plugin the hello does not offer.
        none, alone, others = self.run_script(VIEW_SCRIPT, "plugins.js")["elsewhere"]
        self.assertEqual((none, alone), ([], []))
        self.assertEqual(others, [
            {"id": "adsb", "radio": 2, "name": "ADS-B", "where": "Receiver 2"},
            {"id": "aprs", "radio": 2, "name": "APRS", "where": "Receiver 2"},
            {"id": "adsb", "radio": 4, "name": "ADS-B", "where": "Receiver 4"}])

    def test_decode_lists_the_private_family_last(self):
        # Decode's heading of private correspondence comes before the private family's plugins alone: those
        # come last, the others in the hello's order, Meteor-M among them though it follows the pagers there.
        entries = json.dumps([plugin.describe() for plugin in load_plugins(PLUGINS).values()])
        script = ("const s = await import(process.argv[1]);\n"
                  "const stream = await import(new URL('stream.js', process.argv[1]).href);\n"
                  f"const entries = stream.decodePlugins({entries});\n"
                  "console.log(JSON.stringify([entries.map((e) => e.id),"
                  " s.decodeOrder(entries).map((e) => [e.id, e.family])]));")
        hello, ordered = self.run_script(script, "plugins.js")
        self.assertLess(hello.index("pagers"), hello.index("meteor"))      # the case that the order mends
        families = [family for _, family in ordered]
        self.assertEqual(families, sorted(families))                      # 'open' before 'private'
        self.assertEqual([one for one, family in ordered if family == "private"], ["pagers", "acars"])
        self.assertEqual([one for one, family in ordered if family == "open"],
                         [one for one in hello if one not in ("pagers", "acars")])

    def test_the_tabs_keep_their_place(self):
        # As a browser's: a tab keeps its place whichever receiver is shown, a stopped one goes, a started one
        # comes at the end, a restarted one too (plugins.md, Where the tabs' order stands).
        out = self.run_script(VIEW_SCRIPT, "plugins.js")["tabs"]
        self.assertEqual(out["keys"], [":adsb", "3:aprs"])
        self.assertEqual(out["alone"], [":adsb", ":aprs"])
        self.assertEqual(out["opened"], ["1:adsb", "2:aprs"])
        self.assertEqual(out["switched"], ["1:adsb", "2:aprs"])
        self.assertEqual(out["started"], ["1:adsb", "2:aprs", "1:aprs"])
        self.assertEqual(out["stopped"], ["2:aprs", "1:aprs"])
        self.assertEqual(out["again"], ["2:aprs", "1:aprs", "1:adsb"])
        # Stop shows the next tab, or the one before for the last, or none.
        self.assertEqual(out["next"], ["1:aprs", "1:adsb", None, None, None])

    def test_a_local_output_s_status_and_port(self):
        out = self.run_script(VIEW_SCRIPT, "plugins.js")
        self.assertEqual(out["outputTexts"], [
            "Off", "Off", "Serves 127.0.0.1:30005 · no program connected",
            "Serves 127.0.0.1:40005 · 1 program connected", "Serves 127.0.0.1:30005 · 3 programs connected",
            "Port 30005 is in use by another program: decoding goes on without this output",
            "Listens while ADS-B runs"])
        # A UDP output sends to its port, where a program listens.
        self.assertEqual(out["udpTexts"], ["Sends to 127.0.0.1:2237", "Sends while FT8 and WSPR runs",
                                           "Port 0 names no program: choose the port that the program listens on"])
        refused = {"error": "Port: a whole number from 1 to 65535"}
        self.assertEqual(out["ports"], [{"value": 30005}, {"value": 40002}, {"value": 1}, {"value": 65535},
                                        refused, refused, refused, refused, refused, refused, refused])
        self.assertEqual(out["refusedTexts"], ["", "", "Frames to transmit refused: 1 · Radiolack does not transmit",
                                               "Frames to transmit refused: 12 · Radiolack does not transmit"])

    def test_an_entity_s_name_and_details(self):
        found = self.run_script(VIEW_SCRIPT, "plugins.js")
        # The call sign, the name, the address, then the key.
        self.assertEqual(found["names_of"], ["TWO", "Ship", "C", "d"])
        # The names that the user gave a plugin's entities, by their plugin and key: a Name column first, the
        # key never a column; a card's details without the name, which its field gives, nor the group.
        names, columns, keys, card, first, most = found["named"]
        self.assertEqual(names, ["Garden", None, None])
        self.assertEqual(columns, ["name", "model", "family", "temperature_c"])
        self.assertEqual(keys, ["ism:Nexus-TH ch 3", None, "ism:X 5"])
        self.assertEqual(card, [{"name": "Model", "value": "Nexus-TH"}, {"name": "Temperature", "value": "-2 °C"},
                                {"name": "Seen", "value": "30 s"}])
        self.assertEqual(first, "model")        # the entity itself unchanged
        self.assertEqual(most, NAME_MAX)
        self.assertEqual(found["namedOver"], [
            ["name", "Mine"], ["name", "mmsi"], "TEST ALBATROSS",
            [{"name": "Broadcast name", "value": "TEST ALBATROSS"}, {"name": "MMSI", "value": "200000101"}],
            False, False, "broadcast_name"])
        # The table's columns that it has, in the table's order and words, then when it was seen.
        self.assertEqual(found["details"], [
            {"name": "Call sign", "value": "TWO"}, {"name": "Address", "value": "B"},
            {"name": "Altitude", "value": "32,000 ft"}, {"name": "Frames", "value": "3"},
            {"name": "Seen", "value": "40 s"}])


if __name__ == "__main__":
    unittest.main()
