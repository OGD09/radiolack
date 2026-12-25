/*
 * What FT8, FT4 and WSPR's tab says beyond the other plugins' (docs/design/plugins.md,
 * FT8 and WSPR's tab, layout A, FT4's pull request 9b, and Where FT8 and
 * WSPR's audit stands): the line under its head, each mode's slot of UTC
 * with its share gone and the seconds left, FT4's start to the half second,
 * the computer's clock against the signals' times, amber beyond
 * `CLOCK_WARN_S`, what to do (`advice`) while none of its frequencies lies
 * within the span, while more lie there than it decodes at once or while
 * nothing is decoded, and its band hopping, the band of the receiver it
 * holds, the one skipped and the next (`hopText`); the frequencies it
 * decodes, for the head; and the map's legend, the bands heard in their
 * colours and the modes by their shapes. pane.js draws them; the map, the
 * table and the journal are every plugin's.
 */

import { formatFrequency } from './frequency.js';
import { channelsWithin, firstDecoded } from './plugins.js';
import { COLOURS, colourOf, shapeOf } from './shapes.js';

/** @typedef {import('./stream.js').PluginChannel} PluginChannel */
/** @typedef {import('./stream.js').PluginEntity} PluginEntity */
/** @typedef {import('./stream.js').PluginMessage} PluginMessage */
/** @typedef {import('./stream.js').PluginState} PluginState */

/** FT8, FT4 and WSPR's plugin's id. */
export const FT8_ID = 'ft8';
/** Each mode's slot, s, from the start of each minute of UTC (ft8plugin.SLOTS), in the order the line shows them. */
export const SLOT_S = Object.freeze({ FT8: 15, FT4: 7.5, WSPR: 120 });
/** The settings that tick each mode (ft8plugin.MODE_SETTINGS' keys). */
const MODE_SETTINGS = Object.freeze({ FT8: 'ft8', FT4: 'ft4', WSPR: 'wspr' });
/** The clock's offset is taken from the stations heard over the latest two minutes, three at least (ft8plugin). */
export const CLOCK_WINDOW_S = 120;
export const CLOCK_COUNT = 3;
/** Beyond this offset, s, the line asks to set the computer's time. */
export const CLOCK_WARN_S = 2;
/** How far off the clock may be, s, for each mode's signals to be found (ft8plugin.SLOTS' search_s). */
export const CLOCK_LIMIT_S = Object.freeze({ FT8: 2.5, FT4: 1.25, WSPR: 2.5 });
/** Once the tab has shown no message for this long, s, the line says what may keep them away: two of WSPR's slots
 * whole. */
export const QUIET_S = 300;
/** Not drawn for longer than this, s, the line starts counting again: its tab, which draws it every second, was
 * hidden or gone, and the plugin may have stopped meanwhile. */
export const HIDDEN_S = 5;
/** What the line says while none of its frequencies lies within the span. */
export const NONE_WITHIN = 'No FT8, FT4 or WSPR frequency of the band plan within the span: tune to one, or Listen '
  + 'to the VFO.';
/** What the line says while Follow WSPR's band hopping is on and the plugin holds no receiver. */
export const HOPPING_UNRESERVED = 'Band hopping moves a receiver reserved for it alone: stop, then start it '
  + 'reserved.';
/** The setting that turns the band hopping on (ft8plugin.HOPPING's key). */
const HOPPING_SETTING = 'hopping';
/** The dial below a channel's centre, Hz (ft8plugin.AUDIO_CENTRE_HZ): the frequency that the band plan names. */
export const AUDIO_CENTRE_HZ = 1500;
const MINUS = '−';

/** @typedef {'FT8' | 'FT4' | 'WSPR'} Mode */

/**
 * @typedef {object} Slot
 * @property {Mode} mode
 * @property {string} text   the mode and its slot's start in UTC: "FT8 12:04:45", "FT4 12:04:52.5", "WSPR 12:04"
 * @property {number} share  of the slot gone, from 0 to 1
 * @property {string} left   the seconds left: "6 s"
 */

/**
 * @typedef {object} SlotsLine
 * @property {Slot[]} slots                               each mode decoded, in `SLOT_S`'s order
 * @property {{text: string, warn: boolean} | null} clock  the clock's offset, once enough stations are heard
 * @property {string | null} advice                       what to do while it cannot decode all that it should
 * @property {{text: string, warn: boolean} | null} hop    its band hopping, while Follow WSPR's band hopping is on
 */

/**
 * The slot of a mode under way at a time.
 * @param {Mode} mode
 * @param {number} nowS  Unix time
 * @returns {Slot}
 */
export function slotAt(mode, nowS) {
  const length = SLOT_S[mode];
  const startS = Math.floor(nowS / length) * length;
  const gone = nowS - startS;
  const start = new Date(startS * 1000).toISOString();
  // WSPR's even minute to the minute, FT8's to the second, FT4's to the half second its slots start on.
  const half = mode === 'FT4' && start.slice(20, 23) === '500' ? '.5' : '';
  return { mode, text: `${mode} ${mode === 'WSPR' ? start.slice(11, 16) : start.slice(11, 19) + half}`,
    share: Math.min(1, Math.max(0, gone / length)), left: `${Math.max(0, Math.ceil(length - gone))} s` };
}

/**
 * The computer's clock against the signals' times: the median of each
 * station's latest time offset over the latest `CLOCK_WINDOW_S`, once
 * `CLOCK_COUNT` stations have been heard, as the plugin moves its next
 * slots by it; null before. Messages dated as far after `nowS` count no
 * more than those before: the clock was set back since.
 * @param {PluginMessage[]} messages  the oldest first
 * @param {number} nowS
 * @returns {{offsetS: number, count: number} | null}
 */
export function clockOffset(messages, nowS) {
  /** @type {Map<string, number>} */
  const latest = new Map();
  for (const { timeS, fields } of messages) {
    const { callsign, dt_s: offsetS } = fields;
    if (typeof callsign === 'string' && typeof offsetS === 'number' && Number.isFinite(offsetS)
      && Math.abs(nowS - timeS) < CLOCK_WINDOW_S) latest.set(callsign, offsetS);
  }
  if (latest.size < CLOCK_COUNT) return null;
  const offsets = [...latest.values()].sort((a, b) => a - b);
  const middle = offsets.length >> 1;
  const median = offsets.length % 2 ? [offsets[middle]] : [offsets[middle - 1], offsets[middle]];
  return { offsetS: median.reduce((sum, each) => sum + each, 0) / median.length, count: offsets.length };
}

/**
 * The clock's offset in words: "Clock +0.4 s on 12 stations", or, beyond
 * `CLOCK_WARN_S`, amber: "Clock +2.6 s, corrected · set the computer's time".
 * @param {{offsetS: number, count: number}} offset
 * @returns {{text: string, warn: boolean}}
 */
export function clockText(offset) {
  const value = Math.round(offset.offsetS * 10) / 10;
  const signed = `${value < 0 ? MINUS : '+'}${Math.abs(value).toFixed(1)} s`;
  if (Math.abs(offset.offsetS) > CLOCK_WARN_S) {
    return { text: `Clock ${signed}, corrected · set the computer's time`, warn: true };
  }
  return { text: `Clock ${signed} on ${offset.count} stations`, warn: false };
}

/**
 * Its band hopping in words: the band of the receiver it holds, the one
 * skipped, in amber, and the next with its slots' start in UTC, "Hopping:
 * 40 m, 30 m skipped: outside the receiver's range, 20 m at 12:10"; while
 * it holds none, that it needs one; null while the box is off.
 * @param {PluginState} state
 * @returns {{text: string, warn: boolean} | null}
 */
export function hopText(state) {
  if (state.settings[HOPPING_SETTING] !== true) return null;
  const hop = state.hop;
  if (!hop || hop.band === null) return { text: HOPPING_UNRESERVED, warn: true };
  const parts = [`Hopping: ${hop.band}`];
  if (hop.skipped !== null) parts.push(`${hop.skipped} skipped${hop.why ? `: ${hop.why}` : ''}`);
  if (hop.next !== null && hop.nextS !== null) {
    parts.push(`${hop.next} at ${new Date(hop.nextS * 1000).toISOString().slice(11, 16)}`);
  }
  return { text: parts.join(', '), warn: hop.skipped !== null };
}

/**
 * The modes that the plugin decodes: those of the channels decoded, which
 * the engine names for the modes ticked alone, or, on the VFO, those that
 * its settings tick.
 * @param {PluginState} state
 * @param {PluginChannel[] | null} decoded  its channels decoded, null when it listens to the VFO
 * @returns {Mode[]}
 */
function modesDecoded(state, decoded) {
  return /** @type {Mode[]} */ (Object.keys(SLOT_S)).filter((mode) => decoded === null
    ? state.settings[MODE_SETTINGS[mode]] !== false : decoded.some((channel) => channel.label === mode));
}

/**
 * Those of its channels that the plugin decodes on a receiver, and how
 * many lie within the span: the engine decodes the first alone, as many as
 * their costs allow (plugins.js, firstDecoded).
 * @param {PluginState} state
 * @param {{centreHz: number, rateHz: number} | null} capture
 * @returns {{decoded: PluginChannel[], within: number}}
 */
function channelsDecoded(state, capture) {
  const within = channelsWithin(state.channels ?? [], capture);
  return { decoded: firstDecoded(within), within: within.length };
}

/** Since when the line has shown the plugin running without a message, s, and when it last did; null otherwise. */
let quiet = /** @type {{sinceS: number, drawnS: number} | null} */ (null);

/**
 * How long, s, the line has shown the plugin running without a message: the
 * tab counts it, as the engine gives neither its start nor its silence. It
 * starts again once not drawn for `HIDDEN_S`, or when the clock goes back.
 * @param {boolean} runs  whether it runs without a message now
 * @param {number} nowS
 * @returns {number}
 */
function quietFor(runs, nowS) {
  const before = quiet;
  const goesOn = before !== null && nowS >= before.drawnS && nowS - before.drawnS <= HIDDEN_S;
  quiet = runs ? { sinceS: goesOn ? before.sinceS : nowS, drawnS: nowS } : null;
  return quiet === null ? 0 : nowS - quiet.sinceS;
}

/**
 * The line under the head while the plugin runs or waits: each mode's
 * slot, the clock's offset, and what to do while none of its frequencies
 * lies within the span, once it has shown no message for `QUIET_S`, as a
 * clock too far off finds no signal to measure it by, or while more
 * frequencies lie within the span than it decodes at once; null while it is
 * off or stopped.
 * @param {PluginState | undefined} state
 * @param {PluginMessage[]} messages  its latest messages
 * @param {{centreHz: number, rateHz: number} | null} capture  the receiver shown's span
 * @param {number} nowS
 * @returns {SlotsLine | null}
 */
export function slotsLine(state, messages, capture, nowS) {
  const runs = state?.state === 'running' && !state.recording;
  const quietS = quietFor(runs && !messages.length, nowS);
  if (!state || (state.state !== 'running' && state.state !== 'waiting') || state.recording) return null;
  const { decoded, within } = state.input === 'channels' ? channelsDecoded(state, capture)
    : { decoded: null, within: 0 };
  const modes = modesDecoded(state, decoded);
  const offset = clockOffset(messages, nowS);
  let advice = null;
  if (decoded && !decoded.length) {
    advice = NONE_WITHIN;
  } else if (quietS > QUIET_S && modes.length) {
    advice = quietText(modes);
  } else if (decoded && decoded.length < within) {
    advice = `${decoded.length} of the ${within} frequencies in the span are decoded: untick a mode for the others.`;
  }
  return { slots: modes.map((mode) => slotAt(mode, nowS)), clock: offset && clockText(offset), advice,
    hop: hopText(state) };
}

/**
 * What may keep every message away: a band without a signal, or a clock
 * further off than the modes decoded allow, the largest limit of theirs.
 * @param {Mode[]} modes
 * @returns {string}
 */
function quietText(modes) {
  const limit = Math.max(...modes.map((mode) => CLOCK_LIMIT_S[mode]));
  return `Nothing decoded yet: a quiet band, or the computer's clock more than ${limit} s off.`;
}

/**
 * Where it decodes, for the head: its frequencies decoded, each by its
 * mode, "FT8 14.074 · FT4 14.080 · WSPR 14.0956 MHz"; null while it listens
 * to the VFO or none lies within the span, the head then saying its input.
 * @param {PluginState | undefined} state
 * @param {{centreHz: number, rateHz: number} | null} capture
 * @returns {string | null}
 */
export function headWhere(state, capture) {
  if (!state || state.input !== 'channels') return null;
  const { decoded } = channelsDecoded(state, capture);
  if (!decoded.length) return null;
  return `${decoded.map((channel) => `${channel.label} ${formatFrequency(channel.frequencyHz - AUDIO_CENTRE_HZ)}`)
    .join(' · ')} MHz`;
}

/**
 * @typedef {object} LegendItem
 * @property {'band' | 'mode'} kind
 * @property {string} label   "20 m", "FT8"
 * @property {string} colour  a band's, or the screens' text for a mode
 * @property {string} path    the SVG path of the mode's shape; a band's swatch has none
 */

/**
 * The map's legend: the bands heard among the stations, lowest first, in
 * their colours, then the modes by their shapes.
 * @param {PluginEntity[]} entities
 * @returns {LegendItem[]}
 */
export function legendItems(entities) {
  const order = Object.keys(COLOURS);
  /** @type {Map<string, string>} */
  const bands = new Map();
  /** @type {Set<string>} */
  const modes = new Set();
  for (const entity of entities) {
    const { band, colour, mode, shape } = entity.fields;
    if (typeof band === 'string' && typeof colour === 'string' && Object.hasOwn(COLOURS, colour)) {
      bands.set(colour, band);
    }
    if (typeof mode === 'string' && Object.hasOwn(SLOT_S, mode) && typeof shape === 'string') {
      modes.add(`${mode}\n${shape}`);
    }
  }
  /** @type {LegendItem[]} */
  const items = [...bands].sort(([a], [b]) => order.indexOf(a) - order.indexOf(b))
    .map(([colour, band]) => ({ kind: 'band', label: band, colour: colourOf(colour), path: '' }));
  for (const mode of Object.keys(SLOT_S)) {
    const seen = [...modes].find((one) => one.startsWith(`${mode}\n`));
    if (seen) items.push({ kind: 'mode', label: mode, colour: colourOf(null), path: shapeOf(seen.split('\n')[1]).path });
  }
  return items;
}
