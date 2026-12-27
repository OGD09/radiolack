// @ts-check
/*
 * What the weather fax's tab says and does beyond SSTV's (docs/design/
 * plugins.md, The fax's tab): the line under its head, the station and
 * whether it is heard; the info line of a chart; its tuning indicator's
 * marks; Shift and Straighten, by which a chart is corrected by hand, for
 * every interface, its lines staying as the engine received them, so that
 * each interface draws them corrected (`corrected`, as the engine's
 * fax.corrected does for the file it saves); and its stations, as its
 * settings group them and as its suggestion finds one near the VFO. No
 * DOM: imagesview.js, pane.js and suggestions.js use them.
 */

import { duration, utcTime } from './imagesview.js';

/** @typedef {import('./imagesview.js').InfoPart} InfoPart */
/** @typedef {import('./imagesview.js').Shown} Shown */
/** @typedef {import('./stream.js').PluginEntry} PluginEntry */

/** The weather fax's plugin's id. */
export const FAX_ID = 'fax';
/** Its setting that chooses the station, and the one that types another frequency (faxplugin.py). */
export const STATION_KEY = 'station';
const OTHER_KEY = 'other_hz', LISTEN_KEY = 'listen', CHANNEL = 'channel';
/** The signal's middle above a receiver's dial in USB (faxplugin.py's CENTRE_HZ). */
export const CENTRE_HZ = 1900;
/** The suggestion shows within this much of a station's middle or dial. */
export const NEAR_HZ = 3000;
/** Straighten's slider's reach, in pixels across the chart's whole length. */
export const STRAIGHTEN_MAX = 400;
/** The steepest slant that the engine takes, in parts per million of a line (core.py's SLANT_MAX_PPM). */
const SLANT_MAX_PPM = 100_000;
/** The tuning indicator's marks: black and white, no sync. */
export const FAX_MARKS = [
  { hz: 1500, label: '1500 black', sync: false },
  { hz: 2300, label: '2300 white', sync: false },
];
/** The tuning indicator's span. */
export const FAX_SPAN = [1000, 2800];

/**
 * How a chart is corrected by hand: moved by pixels to the right, and
 * straightened by parts per million of a line.
 * @typedef {{shift: number, slantPpm: number}} Adjustment
 */

/** @param {unknown} value @returns {value is number} */
const finite = (value) => typeof value === 'number' && Number.isFinite(value);

/**
 * A frequency in kilohertz, to the hertz: "13882.5".
 * @param {number} hz
 */
export const khz = (hz) => String(Number((hz / 1e3).toFixed(3)));

/**
 * The line under the tab's head: "Port Alder, 7880 kHz (USB dial 7878.1) ·
 * station heard", or null before the plugin says where it listens.
 * @param {Record<string, unknown>} fields  what the plugin shows
 * @returns {{text: string, warn: boolean} | null}
 */
export function stationLine(fields) {
  if (!finite(fields.frequency_hz) || !finite(fields.dial_hz) || fields.frequency_hz <= 0) return null;
  const at = `${khz(fields.frequency_hz)} kHz (USB dial ${khz(fields.dial_hz)})`;
  const heard = fields.stage === 'tone' || fields.stage === 'phasing' ? 'a chart starts'
    : fields.signal === true ? 'station heard' : 'nothing heard';
  return { text: `${typeof fields.station === 'string' ? `${fields.station}, ` : ''}${at} · ${heard}`, warn: false };
}

/**
 * How a chart is corrected, from its fields: by nothing when they say none.
 * @param {Record<string, unknown>} fields
 * @returns {Adjustment}
 */
export function adjustmentOf(fields) {
  return { shift: finite(fields.shift) ? Math.round(fields.shift) : 0,
    slantPpm: finite(fields.slant_ppm) ? fields.slant_ppm : 0 };
}

/**
 * Straighten's value for a slant: the pixels by which the chart's last line
 * moves, to the right, against its first.
 * @param {number} slantPpm
 * @param {number} width
 * @param {number} lines
 */
export const slantAcross = (slantPpm, width, lines) => Math.round(-slantPpm * 1e-6 * width * lines) || 0;

/**
 * The slant for Straighten's value (`slantAcross`), 0 for a chart without
 * a line, the engine's steepest at most for one of a few lines.
 * @param {number} across
 * @param {number} width
 * @param {number} lines
 */
export const slantFor = (across, width, lines) => (width * lines > 0 && across
  ? Math.min(SLANT_MAX_PPM, Math.max(-SLANT_MAX_PPM, -across * 1e6 / (width * lines))) : 0);

/**
 * A chart's lines corrected, as the engine's fax.corrected does: a chart
 * is one long line, wrapped, so that what leaves a line on one side is the
 * next one's or the one before's, the first and the last lines taking
 * their own other side. `lines` holds a pixel per element, row after row.
 * @param {Uint32Array} lines
 * @param {number} width
 * @param {Adjustment} by
 * @returns {Uint32Array<ArrayBuffer>}
 */
export function corrected(lines, width, by) {
  const out = new Uint32Array(lines.length);
  const rows = Math.floor(lines.length / width);
  for (let row = 0; row < rows; row += 1) {
    const from = row * width + roundHalfEven(by.slantPpm * 1e-6 * width * row) - by.shift;
    if (from >= 0 && from + width <= lines.length) {
      out.set(lines.subarray(from, from + width), row * width);
      continue;
    }
    for (let x = 0; x < width; x += 1) {
      let at = from + x;
      if (at < 0) at = (at % width + width) % width;
      else if (at >= rows * width) at = (rows - 1) * width + at % width;
      out[row * width + x] = lines[at];
    }
  }
  return out;
}

/**
 * The nearest whole number, a half to the even one, as NumPy rounds.
 * @param {number} value
 */
function roundHalfEven(value) {
  const near = Math.round(value);
  return near - value === 0.5 && near % 2 !== 0 ? near - 1 : near;
}

/**
 * A correction of a chart for a smaller image of it, its thumbnail.
 * @param {Adjustment} by
 * @param {{width: number, height: number}} chart
 * @param {{width: number, height: number}} small
 * @returns {Adjustment}
 */
export function scaled(by, chart, small) {
  // The same turns of a line over the whole chart, on fewer lines.
  return { shift: Math.round(by.shift * small.width / chart.width),
    slantPpm: by.slantPpm * chart.height / small.height };
}

/**
 * The info line under a chart: being received, its line, how long it has
 * come for, its speed and index and the tuning's error; ended, its
 * station, frequency, lines and time, and in amber a chart cut short or
 * joined late, which Adjust frames; the signal lost, and why it was not
 * saved, if it was not.
 * @param {Shown} shown
 * @param {string | null} problem
 * @returns {InfoPart[]}
 */
export function chartInfo(shown, problem) {
  /** @type {InfoPart[]} */
  const parts = [];
  if (shown.kind === 'none') parts.push({ text: 'Waiting for a chart', strong: true });
  else {
    const { fields } = shown.image;
    const live = shown.kind === 'live';
    const adjusted = Boolean(fields.shift || fields.slant_ppm);
    const sent = finite(fields.speed) && finite(fields.index)
      ? [{ text: `${fields.speed} lines a minute, index ${fields.index}` }] : [];
    if (live) {
      parts.push({ text: 'Receiving', strong: true });
      if (finite(fields.lines)) {
        parts.push({ text: `line ${fields.lines}${finite(fields.seconds) ? `, ${duration(fields.seconds)}` : ''}` });
      }
      parts.push(...sent);
      const tuning = fields.tuning_hz;
      if (finite(tuning) && Math.abs(tuning) >= 1) {
        parts.push({ text: `tuning ${tuning > 0 ? '+' : '−'}${Math.round(Math.abs(tuning))} Hz, corrected` });
      }
    } else {
      const { image } = shown;
      parts.push({ text: image.label, strong: true }, ...sent);
      if (finite(fields.frequency_hz) && typeof fields.station === 'string') {
        parts.push({ text: `${khz(fields.frequency_hz)} kHz` });
      }
      parts.push({ text: `${image.height} lines` }, { text: `${utcTime(image.startedS, false)} UTC` });
    }
    const late = fields.framed === false;
    const words = [!live && fields.complete === false ? 'incomplete' : '', late ? 'joined late' : ''].filter(Boolean);
    if (words.length) parts.push({ text: `${words.join(', ')}${late && !adjusted ? ': Adjust frames it' : ''}`, warn: true });
    if (finite(fields.lost_s) && fields.lost_s >= 0.1) {
      parts.push({ text: `${fields.lost_s.toFixed(1)} s of signal lost`, warn: true });
    }
    if (adjusted) parts.push({ text: 'adjusted' });
  }
  if (problem) parts.push({ text: `Not saved: ${problem}`, warn: true });
  return parts;
}

/**
 * The Station setting's choices by station, for its list: each station's
 * frequencies together under its name, those of no station alone.
 * @param {{value: string, name: string}[]} options
 * @returns {{station: string | null, options: {value: string, name: string}[]}[]}
 */
export function stationGroups(options) {
  /** @type {{station: string | null, options: {value: string, name: string}[]}[]} */
  const groups = [];
  for (const option of options) {
    const station = option.value.includes(':') ? option.name.slice(0, option.name.lastIndexOf(', ')) : null;
    const last = groups.at(-1);
    if (last && last.station === station) last.options.push(option);
    else groups.push({ station, options: [option] });
  }
  return groups;
}

/**
 * The station near the VFO, for the suggestion: the nearest one whose
 * signal's middle or dial in USB lies within `NEAR_HZ` of it, with what a
 * press sets; null without one.
 * @param {PluginEntry} entry
 * @param {number} vfoHz
 * @returns {{frequencyHz: number, settings: Record<string, boolean | string | number>} | null}
 */
export function stationNear(entry, vfoHz) {
  const stations = entry.settings.find((setting) => setting.key === STATION_KEY)?.options ?? [];
  let best = null, bestAway = NEAR_HZ;
  for (const { value } of stations) {
    const frequencyHz = Number(value.split(':')[1]);
    if (!(frequencyHz > 0)) continue;
    const away = Math.min(Math.abs(vfoHz - frequencyHz), Math.abs(vfoHz - (frequencyHz - CENTRE_HZ)));
    if (away < bestAway || (away === bestAway && !best)) { best = { value, frequencyHz }; bestAway = away; }
  }
  return best && { frequencyHz: best.frequencyHz,
    settings: { [LISTEN_KEY]: CHANNEL, [STATION_KEY]: best.value, [OTHER_KEY]: 0 } };
}
