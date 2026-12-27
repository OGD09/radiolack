/*
 * A plugin's images in its tab, SSTV's (docs/design/plugins.md, SSTV's
 * tab), layout A, chosen by the owner on a clickable mock-up on
 * 2026-12-08: the image being received, large, its rows drawn as they
 * come, with Live; once it ends, the latest image stays there with Save
 * and Download; a press on an image of the gallery shows it there instead,
 * and it stays there while a new image comes, the owner's choice of
 * 2026-12-11, Live bringing the image being received back. Under it the
 * info line and the tuning indicator, the audio's spectrum from 1000 to
 * 2500 Hz with the sync's 1200 Hz marked, black's 1500 Hz and white's
 * 2300 Hz dashed; at the tab's foot, Gallery | Journal, the owner's choice
 * of 2026-12-11, the gallery a strip of thumbnails, newest first, the
 * image being received first with its progress. Over the whole window, the
 * image, the info line and the indicator at the left, the gallery a grid
 * at the right over the journal. Meteor-M's tab is the same view (plugins.md,
 * Meteor-M's tab), its images passes, each seen in the view chosen under
 * it, without the tuning indicator, its words meteortab.js's. The weather
 * fax's too (plugins.md, The fax's tab), its images charts, whose length
 * nothing tells beforehand: the chart being received has no room under it
 * nor progress, Fit | Full size shows it whole or at its own size, moved
 * by hand, and Adjust shows Shift and Straighten, the chart drawn here
 * corrected, its files as received (faxtab.js). The functions
 * apart from the view are pure, for the tests in Node; pane.js holds the
 * images' PNG files and asks for them, by HTTP (imagefiles.js) or, for a
 * small image or from an older engine, through the stream.
 */

import { SCREEN, channels, font, rgba } from './palette.js';
import { OVERLAY_VIEW } from './stream.js';
import {
  FAX_ID, FAX_MARKS, FAX_SPAN, STRAIGHTEN_MAX, adjustmentOf, chartInfo, corrected, scaled, slantAcross, slantFor,
} from './faxtab.js';
import {
  activity, activityInfo, backLabel, passCaption, passInfo, passView, pendingItem, shownLabel, shownPass, viewLabel,
  viewWords, viewerNote,
} from './meteortab.js';

/** @typedef {import('./stream.js').PluginImage} PluginImage */
/** @typedef {import('./stream.js').LiveRows} LiveRows */
/** @typedef {import('./faxtab.js').Adjustment} Adjustment */

/**
 * The image being received as this interface holds it: its rows so far,
 * RGBA as a canvas takes them, black below them.
 * @typedef {object} LiveImage
 * @property {string} key
 * @property {number} startedS
 * @property {string} label
 * @property {number} width
 * @property {number} height
 * @property {number} rows
 * @property {Record<string, unknown>} fields
 * @property {Uint8ClampedArray<ArrayBuffer>} rgba
 */

/**
 * What the large image shows: the image chosen in the gallery, the image
 * being received, the latest that ended, or nothing yet.
 * @typedef {{kind: 'chosen' | 'latest', image: PluginImage} | {kind: 'live', image: LiveImage} | {kind: 'none'}} Shown
 */

/**
 * A piece of the info line: its text, and whether it stands out, as the
 * image's mode, or warns, as an image cut short.
 * @typedef {{text: string, strong?: boolean, warn?: boolean}} InfoPart
 */

/** The images whose PNG files the interface asks for at once through the stream, at most. */
export const ASKED_AT_ONCE = 2;
/** An image asked for that has not come after this long is asked again. */
export const ASK_AGAIN_MS = 10_000;
/** The tuning indicator's marks: SSTV's sync, black and white. */
export const MARKS = [
  { hz: 1200, label: '1200 sync', sync: true },
  { hz: 1500, label: '1500 black', sync: false },
  { hz: 2300, label: '2300 white', sync: false },
];
/** The tuning indicator's span, SSTV's. */
const SSTV_SPAN = [1000, 2500];
/** A correction by hand that the engine has not sent back after this long is let go. */
const HAND_MS = 3000;
/** The tuning indicator's range, in dB under the spectrum's highest. */
const TUNE_RANGE_DB = 40;

/**
 * The image being received with the rows that the `plugin_live` message
 * brings: `held` filled in place, or a new image for another key or size,
 * which keeps the rows held when the same image has more room. Null while
 * none is being received.
 * @param {LiveImage | null} held
 * @param {LiveRows | null} rows
 * @returns {LiveImage | null}
 */
export function receive(held, rows) {
  if (!rows) return null;
  let image = held;
  if (!image || image.key !== rows.key || image.width !== rows.width || image.height !== rows.height) {
    const rgba = new Uint8ClampedArray(rows.width * rows.height * 4);
    for (let n = 3; n < rgba.length; n += 4) rgba[n] = 255;
    if (image && image.key === rows.key && image.width === rows.width) {
      rgba.set(image.rgba.subarray(0, Math.min(image.rows, rows.height) * rows.width * 4));
    }
    image = { key: rows.key, startedS: rows.startedS, label: rows.label, width: rows.width, height: rows.height,
      rows: 0, fields: {}, rgba };
  }
  const { pixels, firstRow, grey } = rows;
  const each = grey ? 1 : 3;
  let at = firstRow * rows.width * 4;
  for (let n = 0; n + each <= pixels.length; n += each, at += 4) {
    image.rgba[at] = pixels[n];
    image.rgba[at + 1] = pixels[grey ? n : n + 1];
    image.rgba[at + 2] = pixels[grey ? n : n + 2];
  }
  image.rows = rows.rows;
  image.label = rows.label;
  image.fields = rows.fields;
  return image;
}

/**
 * The image chosen in the gallery, while the plugin keeps it: null for an
 * image that left the gallery.
 * @param {number | null} chosen
 * @param {PluginImage[]} images
 * @returns {number | null}
 */
export function keepChosen(chosen, images) {
  return chosen !== null && images.some((image) => image.number === chosen) ? chosen : null;
}

/**
 * What the large image shows: the image chosen, which stays while another
 * comes, else the image being received, else the latest.
 * @param {number | null} chosen
 * @param {LiveImage | null} live
 * @param {PluginImage[]} images  newest first
 * @returns {Shown}
 */
export function shownImage(chosen, live, images) {
  const picked = chosen === null ? undefined : images.find((image) => image.number === chosen);
  if (picked) return { kind: 'chosen', image: picked };
  if (live) return { kind: 'live', image: live };
  if (images.length) return { kind: 'latest', image: images[0] };
  return { kind: 'none' };
}

/** @param {number} n */
const two = (n) => String(n).padStart(2, '0');

/**
 * A time of day in UTC, to the second or to the minute.
 * @param {number} timeS  seconds since 1970
 * @param {boolean} [seconds]
 */
export function utcTime(timeS, seconds = true) {
  const d = new Date(Math.floor(timeS) * 1000);
  const text = `${two(d.getUTCHours())}:${two(d.getUTCMinutes())}`;
  return seconds ? `${text}:${two(d.getUTCSeconds())}` : text;
}

/**
 * A duration as the info line says it: "42 s", "1 min 05 s".
 * @param {number} seconds
 */
export function duration(seconds) {
  const s = Math.max(0, Math.round(seconds));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${two(s % 60)} s`;
}

/** @param {unknown} value */
const finite = (value) => typeof value === 'number' && Number.isFinite(value);

/**
 * How SSTV found an image's mode, in words.
 * @param {unknown} found
 */
function foundText(found) {
  return found === 'VIS' ? 'by its VIS' : found === 'sync' ? 'by its sync pulses' : '';
}

/**
 * The info line under the large image (plugins.md, SSTV's tab): for the
 * image being received, its mode and how it was found, its line and lines,
 * the time left, the tuning's error and the slant corrected; for an image
 * that ended, its mode, size, time, frequency, FSK ID and whether it was
 * cut short; for both, the silent audio during the image, which NFM's
 * squelch cuts, and the audio lost; while none comes, what the plugin
 * waits for and its Mode; and why it was not saved, if it was not.
 * @param {Shown} shown
 * @param {Record<string, unknown>} liveFields  what the plugin shows, its Mode imposed among them
 * @param {string | null} problem  why it was not saved
 * @returns {InfoPart[]}
 */
export function infoParts(shown, liveFields, problem) {
  /** @type {InfoPart[]} */
  const parts = [];
  if (shown.kind === 'live') {
    const { fields, label } = shown.image;
    const found = foundText(fields.found);
    parts.push({ text: `Receiving ${label}${found ? `, ${found}` : ''}`, strong: true });
    if (finite(fields.line) && finite(fields.lines)) parts.push({ text: `line ${fields.line} of ${fields.lines}` });
    if (finite(fields.left_s)) parts.push({ text: `${duration(/** @type {number} */ (fields.left_s))} left` });
    const tuning = /** @type {number} */ (fields.tuning_hz);
    if (finite(tuning) && Math.abs(tuning) >= 1) {
      parts.push({ text: `tuning ${tuning > 0 ? '+' : '−'}${Math.round(Math.abs(tuning))} Hz, corrected` });
    }
    const clock = /** @type {number} */ (fields.clock_error);
    if (finite(clock) && Math.abs(clock) >= 5e-5) parts.push({ text: 'slant corrected' });
    pushSilence(parts, fields);
  } else if (shown.kind === 'none') {
    const sstv = 'mode' in liveFields;
    parts.push({ text: sstv ? 'Waiting for an image: VIS or sync' : 'Waiting for an image', strong: true });
    if (sstv) parts.push({ text: `Mode: ${typeof liveFields.mode === 'string' ? liveFields.mode : 'Automatic'}` });
  } else {
    const { fields, label, width, height, startedS } = shown.image;
    parts.push({ text: label, strong: true }, { text: `${width} × ${height}` },
      { text: `${utcTime(startedS)} UTC` });
    if (finite(fields.frequency_hz)) {
      const mhz = (/** @type {number} */ (fields.frequency_hz) / 1e6).toFixed(3);
      parts.push({ text: typeof fields.vfo_mode === 'string' ? `${mhz} MHz ${fields.vfo_mode}` : `${mhz} MHz` });
    }
    if (typeof fields.found === 'string') parts.push({ text: foundText(fields.found) || fields.found });
    if (typeof fields.fsk_id === 'string' && fields.fsk_id) parts.push({ text: `FSK ID ${fields.fsk_id}` });
    if (fields.complete === false) {
      parts.push({ text: finite(fields.line) && finite(fields.lines)
        ? `incomplete, ${fields.line} of ${fields.lines} lines` : 'incomplete', warn: true });
    }
    pushSilence(parts, fields);
  }
  if (problem) parts.push({ text: `Not saved: ${problem}`, warn: true });
  return parts;
}

/**
 * Why the image shown was not saved, if it was not: said of that image
 * alone, or whatever shows by an engine that does not tell which.
 * @param {{problem: string | null, problemNumber: number | null}} model
 * @param {{number: number} | null} image  the image shown, or null
 */
export function problemOf(model, image) {
  return model.problemNumber === null || image?.number === model.problemNumber ? model.problem : null;
}

/**
 * What left white rows in an image, if a tenth of a second or more: the
 * silent audio, in NFM the squelch that cut it, and the audio lost
 * (plugins.md, SSTV's tab).
 * @param {InfoPart[]} parts
 * @param {Record<string, unknown>} fields
 */
function pushSilence(parts, fields) {
  const [muted, lost] = [fields.muted_s, fields.lost_s].map((value) => (finite(value) ? Number(value) : 0));
  if (muted >= 0.1) {
    const seconds = `${muted.toFixed(1)} s`;
    parts.push({ text: fields.vfo_mode === 'NFM' ? `squelch cut the audio for ${seconds}`
      : `audio silent for ${seconds}`, warn: true });
  }
  if (lost >= 0.1) parts.push({ text: `${lost.toFixed(1)} s of audio lost`, warn: true });
}

/**
 * A thumbnail's caption: the time, to the minute, the label, and whether
 * the image was cut short and whether it was saved.
 * @param {PluginImage} image
 */
export function caption(image) {
  return { time: utcTime(image.startedS, false), label: image.label, incomplete: image.fields.complete === false,
    saved: image.saved };
}

/**
 * An image's label in its file's name, as the engine writes it
 * (recordings.image_label): lower-case letters and digits alone, 32 at
 * most, "image" when none is left.
 * @param {string} text
 */
export function imageLabel(text) {
  return text.toLowerCase().replace(/[^a-z0-9]/g, '').slice(0, 32) || 'image';
}

/**
 * The name under which Download gives an image, the one that Save writes
 * in the recordings folder (recordings.image_name): its start in UTC, the
 * plugin and its label, such as "2026-12-08_14-30-00Z_sstv_pd120.png", and
 * the view, for an image seen several ways, such as a Meteor-M pass's
 * "…_meteor_n24-ch1.png".
 * @param {string} pluginId
 * @param {PluginImage} image
 * @param {string} [view]
 */
export function imageName(pluginId, image, view = '') {
  const d = new Date(Math.floor(image.startedS) * 1000);
  const stamp = `${d.getUTCFullYear()}-${two(d.getUTCMonth() + 1)}-${two(d.getUTCDate())}_`
    + `${two(d.getUTCHours())}-${two(d.getUTCMinutes())}-${two(d.getUTCSeconds())}Z`;
  return `${stamp}_${pluginId}_${imageLabel(image.label)}${view ? `-${view}` : ''}.png`;
}

/**
 * The tuning indicator's drawing (plugins.md, SSTV's tab), in pixels of a
 * `width` by `height` area: a bar per level of the audio's spectrum, the
 * highest at the top and 40 dB under it at the bottom, and the marks within
 * its range. Null without a spectrum.
 * @param {Record<string, unknown>} fields  what the plugin shows: `spectrum` and `spectrum_hz`
 * @param {number} width
 * @param {number} height
 * @param {{hz: number, label: string, sync: boolean}[]} [among]  the marks, SSTV's by default
 * @returns {{bars: {x: number, w: number, h: number}[], marks: {x: number, label: string, sync: boolean}[]} | null}
 */
export function tuneScene(fields, width, height, among = MARKS) {
  const levels = fields.spectrum, span = fields.spectrum_hz;
  if (!Array.isArray(levels) || !levels.length || !levels.every(finite) || !Array.isArray(span)
    || span.length !== 2 || !finite(span[0]) || !finite(span[1]) || !(span[1] > span[0])) return null;
  const top = Math.max(...levels);
  const w = width / levels.length;
  const bars = levels.map((db, n) => ({ x: n * w, w,
    h: height * Math.min(1, Math.max(0, (db - (top - TUNE_RANGE_DB)) / TUNE_RANGE_DB)) }));
  const [low, high] = span;
  const marks = among.filter((mark) => mark.hz >= low && mark.hz <= high)
    .map((mark) => ({ x: (mark.hz - low) / (high - low) * width, label: mark.label, sync: mark.sync }));
  return { bars, marks };
}

/**
 * The images whose PNG files to ask for now through the stream, newest first: those neither
 * held nor asked for, while fewer than `ASKED_AT_ONCE` are on their way.
 * @param {PluginImage[]} images
 * @param {Set<number>} held
 * @param {Set<number>} asked  those on their way
 * @returns {number[]}
 */
export function toAsk(images, held, asked) {
  const room = ASKED_AT_ONCE - asked.size;
  if (room <= 0) return [];
  return images.filter((image) => !held.has(image.number) && !asked.has(image.number))
    .slice(0, room).map((image) => image.number);
}

/**
 * Everything the view draws.
 * @typedef {object} ImagesModel
 * @property {string} pluginId
 * @property {PluginImage[]} images  newest first
 * @property {LiveImage | null} live
 * @property {Record<string, unknown>} liveFields
 * @property {number | null} chosen
 * @property {Map<number, string>} urls  the images' PNG files held, as object URLs
 * @property {Map<number, string>} thumbnails  their thumbnails held, for the gallery, a small image's file its own
 * @property {string | null} problem  why an image was not saved
 * @property {number | null} problemNumber  that image's number, null from an older engine
 * @property {'gallery' | 'journal'} foot
 * @property {HTMLElement} journal
 * @property {boolean} passes  Meteor-M's tab: its images are passes
 * @property {string | null} view  the view chosen, for a pass
 * @property {Map<string, string>} viewUrls  the shown pass's other views' PNG files held, by view, and its overlay's
 * @property {boolean} borders  a pass's coastlines and borders drawn over it
 * @property {HTMLElement | null} map  the plugin's map, with the pass laid on it, for passes
 * @property {boolean} full  the whole window, the map beside the image
 * @property {'image' | 'map'} shows  Image | Map, which shows, while the map is not beside it
 */

/**
 * The file that shows an image in the gallery: its thumbnail, or its own
 * while it has none; empty until one came.
 * @param {ImagesModel} model
 * @param {PluginImage} image
 */
const galleryUrl = (model, image) => model.thumbnails.get(image.number) ?? model.urls.get(image.number) ?? '';

/**
 * What the view tells its owner: an image chosen in the gallery, or null
 * for Live; Save pressed; Gallery or Journal chosen; a pass's view chosen.
 * @typedef {object} ImagesActions
 * @property {(number: number | null) => void} choose
 * @property {(number: number) => void} save
 * @property {(foot: 'gallery' | 'journal') => void} foot
 * @property {(view: string) => void} view
 * @property {() => void} borders  Borders pressed
 * @property {(key: string, by: Adjustment) => void} adjust  a chart shifted or straightened by hand
 * @property {(shows: 'image' | 'map') => void} shows  Image or Map chosen
 */

/**
 * @param {string} tag
 * @param {string} [className]
 * @param {string} [text]
 */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/**
 * @param {string} text
 * @param {Record<string, string>} data
 * @param {string} [className]
 */
function button(text, data, className = 'btn') {
  const b = el('button', className, text);
  /** @type {HTMLButtonElement} */ (b).type = 'button';
  Object.assign(b.dataset, data);
  return b;
}

/**
 * The pixels where an overlay draws, by their index, from its RGBA data:
 * those brighter than half.
 * @param {Uint8ClampedArray} rgba
 * @returns {Int32Array}
 */
export function linePoints(rgba) {
  let count = 0;
  for (let at = 0; at < rgba.length; at += 4) if (rgba[at] > 127) count += 1;
  const points = new Int32Array(count);
  for (let at = 0, next = 0; at < rgba.length; at += 4) if (rgba[at] > 127) points[next++] = at / 4;
  return points;
}

/**
 * How many of the image's pixels a line takes, so that it stands a pixel
 * of the screen thick at least, shown `scale` times its size: 1 to 6.
 * @param {number} scale
 * @returns {number}
 */
export function lineThickness(scale) {
  return scale > 0 && Number.isFinite(scale) ? Math.min(6, Math.max(1, Math.ceil(1 / scale - 0.01))) : 1;
}

/**
 * The lines in the screens' amber over transparency, each pixel widened
 * to `thickness` square, as RGBA rows of `width` by `height`.
 * @param {number} width
 * @param {number} height
 * @param {Int32Array} points
 * @param {number} thickness
 * @returns {Uint8ClampedArray<ArrayBuffer>}
 */
export function paintedLines(width, height, points, thickness) {
  const out = new Uint8ClampedArray(width * height * 4);
  const [red, green, blue] = channels(SCREEN.amber);
  const before = Math.floor((thickness - 1) / 2);
  for (const point of points) {
    const x0 = point % width - before, y0 = Math.floor(point / width) - before;
    for (let y = Math.max(0, y0); y < Math.min(height, y0 + thickness); y += 1) {
      for (let x = Math.max(0, x0); x < Math.min(width, x0 + thickness); x += 1) {
        const at = (y * width + x) * 4;
        out[at] = red; out[at + 1] = green; out[at + 2] = blue; out[at + 3] = 255;
      }
    }
  }
  return out;
}

/**
 * Copy an image's pixels onto a canvas of its size, corrected by hand if
 * it is.
 * @param {HTMLCanvasElement} canvas
 * @param {{width: number, height: number, rgba: Uint8ClampedArray<ArrayBuffer>}} image
 * @param {Adjustment | null} [by]
 */
function paint(canvas, image, by = null) {
  if (canvas.width !== image.width) canvas.width = image.width;
  if (canvas.height !== image.height) canvas.height = image.height;
  const { rgba } = image;
  const pixels = by && (by.shift || by.slantPpm) ? new Uint8ClampedArray(corrected(
    new Uint32Array(rgba.buffer, rgba.byteOffset, image.width * image.height), image.width, by).buffer)
    : rgba.subarray(0, image.width * image.height * 4);
  canvas.getContext('2d')?.putImageData(new ImageData(pixels, image.width, image.height), 0, 0);
}

/**
 * The chart being received without the room under its lines.
 * @param {LiveImage} image
 */
const received = (image) => ({ width: image.width, height: Math.max(1, image.rows), rgba: image.rgba });

/**
 * A number with its sign, as Shift and Straighten show it.
 * @param {number} n
 */
const signed = (n) => (n > 0 ? `+${n}` : n < 0 ? `−${-n}` : '0');

/**
 * An image file's pixels, once it has loaded, or null when it has none.
 * @param {HTMLImageElement} file
 * @returns {{width: number, height: number, rgba: Uint8ClampedArray<ArrayBuffer>} | null}
 */
function pixelsOf(file) {
  const { naturalWidth: width, naturalHeight: height } = file;
  const reader = document.createElement('canvas');
  reader.width = width;
  reader.height = height;
  const context = reader.getContext('2d', { willReadFrequently: true });
  if (!context || !width || !height) return null;
  context.drawImage(file, 0, 0);
  return { width, height, rgba: context.getImageData(0, 0, width, height).data };
}

/**
 * The tab of a plugin that gives images, made once and kept: each part
 * written again only when what it shows changed, the image being received
 * painted at each of its rows' arrival.
 */
export class ImagesView {
  element = el('div', 'images-tab');
  #main = el('div', 'images-main');
  #viewer = el('div', 'images-viewer');
  #frame = el('div', 'images-frame');           // what shows the image, which scrolls at full size
  #canvas = /** @type {HTMLCanvasElement} */ (el('canvas', 'images-live'));
  #picture = /** @type {HTMLImageElement} */ (el('img', 'images-picture'));
  #empty = el('p', 'note images-empty');
  #label = el('span', 'images-label');
  #tools = el('div', 'images-tools');
  #views = el('div', 'segmented images-views');
  #overlay = /** @type {HTMLCanvasElement} */ (el('canvas', 'images-overlay'));
  #bordersButton = button('Borders', { act: 'borders' });
  #bottom = el('div', 'images-bottom');
  #top = el('div', 'segmented images-top');
  #mapSlot = el('div', 'images-map');           // the map in place of the image, Map chosen
  #sideMap = el('div', 'images-map images-side-map');      // the map beside the image, over the whole window
  #info = el('div', 'images-info');
  #zoom = el('div', 'segmented images-views');          // Fit | Full size, a chart's
  #fullSize = false;
  #adjust = el('div', 'images-adjust');         // Shift and Straighten
  #adjustOpen = false;
  /** @type {Record<'shift' | 'straighten', {slider: HTMLInputElement, text: HTMLElement}>} */
  #rows;
  #reset = /** @type {HTMLButtonElement} */ (button('Reset', { act: 'reset' }));
  /** @type {{key: string, by: Adjustment, sentMs: number | null} | null} */
  #hand = null;         // a chart's correction by hand until the engine sends it back, sent once released
  /** @type {{key: string, width: number, lines: number, by: Adjustment} | null} */
  #chart = null;        // the chart shown, as the strip corrects it
  /** @type {{url: string, image: {width: number, height: number, rgba: Uint8ClampedArray<ArrayBuffer>} | null}} */
  #file = { url: '', image: null };     // the pixels of the chart shown, once corrected, as received
  /** @type {ImagesModel | null} */
  #model = null;
  #tune = /** @type {HTMLCanvasElement} */ (el('canvas', 'images-tune'));
  #side = el('div', 'images-side');
  #switch = el('div', 'segmented images-switch');
  #galleryTitle = el('div', 'images-title', 'Gallery');
  #gallery = el('div', 'images-gallery');
  #journalTitle = el('div', 'images-title', 'Journal');
  #journalSlot = el('div', 'images-journal');
  #thumb = /** @type {HTMLCanvasElement} */ (el('canvas'));    // the image being received, in the gallery
  #keys = { viewer: '', info: '', tune: '', gallery: '', foot: '' };
  #painted = '';    // the image being received as painted: its key and rows
  /** @type {Record<string, unknown> | null} */
  #tuneFields = null;
  #overlayUrl = '';     // the overlay drawn, or on its way
  /** @type {{width: number, height: number, points: Int32Array, thickness: number} | null} */
  #lines = null;        // its lines' pixels, and the thickness at which they were drawn

  /** @param {ImagesActions} actions */
  constructor(actions) {
    this.#canvas.setAttribute('role', 'img');
    this.#canvas.setAttribute('aria-label', 'The image being received');
    this.#views.setAttribute('role', 'group');
    this.#views.setAttribute('aria-label', 'View');
    this.#overlay.setAttribute('aria-hidden', 'true');
    this.#overlay.hidden = true;
    this.#bordersButton.title = 'Draw the coastlines and borders over the image';
    this.#bottom.append(this.#views, this.#bordersButton);
    this.#frame.append(this.#canvas, this.#picture, this.#overlay);
    this.#zoom.setAttribute('role', 'group');
    this.#zoom.setAttribute('aria-label', 'Size');
    this.#zoom.append(button('Fit', { act: 'fit' }, ''), button('Full size', { act: 'full' }, ''));
    this.#viewer.append(this.#frame, this.#empty, this.#label, this.#tools, this.#bottom, this.#zoom);
    this.#rows = this.#makeAdjust(actions);
    this.#tune.setAttribute('role', 'img');
    this.#tune.setAttribute('aria-label', 'Tuning: the audio\'s spectrum from 1000 to 2500 Hz');
    this.#top.setAttribute('role', 'group');
    this.#top.setAttribute('aria-label', 'Image or map');
    this.#top.append(button('Image', { act: 'shows', shows: 'image' }, ''), button('Map', { act: 'shows', shows: 'map' }, ''));
    this.#top.hidden = true;
    this.#mapSlot.hidden = true;
    this.#sideMap.hidden = true;
    this.#main.append(this.#top, this.#viewer, this.#mapSlot, this.#info, this.#adjust, this.#tune);
    this.#switch.setAttribute('role', 'group');
    this.#switch.setAttribute('aria-label', 'Show');
    this.#gallery.setAttribute('aria-label', 'Images, the newest first');
    this.#side.append(this.#sideMap, this.#switch, this.#galleryTitle, this.#gallery, this.#journalTitle, this.#journalSlot);
    this.element.append(this.#main, this.#side);
    this.element.addEventListener('click', (event) => {
      const target = /** @type {HTMLElement | null} */ (/** @type {Element} */ (event.target).closest('[data-act]'));
      if (!target) return;
      const { act, number } = target.dataset;
      if (act === 'choose') actions.choose(number ? Number(number) : null);
      else if (act === 'save' && number) actions.save(Number(number));
      else if (act === 'foot') actions.foot(target.dataset.foot === 'journal' ? 'journal' : 'gallery');
      else if (act === 'view' && target.dataset.view) actions.view(target.dataset.view);
      else if (act === 'borders') actions.borders();
      else if (act === 'shows') actions.shows(target.dataset.shows === 'map' ? 'map' : 'image');
      else if (act === 'fit' || act === 'full') this.#setFullSize(act === 'full');
      else if (act === 'adjust') {
        this.#adjustOpen = !this.#adjustOpen;
        this.#again();
      } else if (act === 'download') this.#download(target);
    });
    this.#dragged();
    new ResizeObserver(() => { this.#keys.tune = ''; this.#drawTune(); }).observe(this.#tune);
    new ResizeObserver(() => this.#paintLines()).observe(this.#viewer);
  }

  /** @param {ImagesModel} model */
  update(model) {
    this.#model = model;
    const fax = model.pluginId === FAX_ID;
    this.element.classList.toggle('fax', fax);
    if (!fax) {
      this.#chart = null;
      this.#frame.classList.remove('full-size');
      for (const part of [this.#adjust, this.#zoom]) if (!part.hidden) part.hidden = true;
    }
    if (model.passes) {
      const doing = activity(model.liveFields);
      const shown = shownPass(model.chosen, doing, model.images);
      this.#drawPassViewer(model, shown, doing);
      const image = shown.kind === 'none' ? null : shown.image;
      const problem = problemOf(model, image);
      const parts = image ? passInfo(image, problem) : activityInfo(doing, model.liveFields);
      if (!image && problem) parts.push({ text: `Not saved: ${problem}`, warn: true });
      this.#drawParts(parts);
      if (!this.#tune.hidden) this.#tune.hidden = true;
      this.#placeMap(model.map, model.full, model.shows);
      this.#drawPasses(model, doing);
    } else {
      const shown = shownImage(model.chosen, model.live, model.images);
      if (fax) this.#drawChart(shown);
      this.#drawViewer(model, shown);
      this.#drawInfo(model, shown);
      if (this.#tune.hidden) this.#tune.hidden = false;
      if (!this.#bottom.hidden) this.#bottom.hidden = true;
      this.#setLines('');
      this.#placeMap(null, false, 'image');
      this.#tuneFields = model.liveFields;
      this.#drawTune();
      this.#drawGallery(model);
    }
    this.#drawFoot(model);
  }

  /**
   * The plugin's map, with the pass laid on it: beside the image over the
   * whole window, else in its place while Map is chosen; none for SSTV.
   * @param {HTMLElement | null} map
   * @param {boolean} full
   * @param {'image' | 'map'} shows
   */
  #placeMap(map, full, shows) {
    const switched = map !== null && !full;
    if (this.#top.hidden === switched) this.#top.hidden = !switched;
    for (const b of this.#top.querySelectorAll('button')) {
      const pressed = String(b.dataset.shows === shows);
      if (b.getAttribute('aria-pressed') !== pressed) b.setAttribute('aria-pressed', pressed);
    }
    this.element.classList.toggle('side-map', map !== null && full);
    const slot = !map ? null : full ? this.#sideMap : this.#mapSlot;
    if (map && slot && map.parentElement !== slot) slot.replaceChildren(map);
    if (map && map.hidden) map.hidden = false;
    for (const [one, shown] of /** @type {[HTMLElement, boolean][]} */ ([
      [this.#sideMap, map !== null && full], [this.#mapSlot, switched && shows === 'map'],
      [this.#viewer, !switched || shows === 'image']])) {
      if (one.hidden === shown) one.hidden = !shown;
    }
  }

  /**
   * The large view of Meteor-M's tab: the pass shown in the view chosen,
   * its label, Save and Download, and its views under it; while it shows
   * none, what the plugin does.
   * @param {ImagesModel} model
   * @param {import('./meteortab.js').PassShown} shown
   * @param {import('./meteortab.js').Activity | null} doing
   */
  #drawPassViewer(model, shown, doing) {
    const image = shown.kind === 'none' ? null : shown.image;
    const view = image ? passView(image, model.view) : '';
    const url = !image ? '' : (view && view !== image.views[0] ? model.viewUrls.get(view)
      : model.urls.get(image.number)) ?? '';
    const back = backLabel(shown, doing, model.images);
    const lined = Boolean(image && image.overlayBytes > 0);
    const lines = url && lined && model.borders ? model.viewUrls.get(OVERLAY_VIEW) ?? '' : '';
    const key = JSON.stringify(['passes', image && [image.number, image.saved, image.views], view, url, back,
      image ? shownLabel(image, view) : viewerNote(doing, model.liveFields), lined && model.borders, lines]);
    if (key === this.#keys.viewer) return;
    this.#keys.viewer = key;
    this.#painted = '';
    this.#canvas.hidden = true;
    this.#picture.hidden = !url;
    if (url && this.#picture.getAttribute('src') !== url) this.#picture.setAttribute('src', url);
    if (image) this.#picture.alt = shownLabel(image, view);
    this.#empty.hidden = Boolean(url);
    this.#empty.textContent = image ? 'Asking for the image…' : viewerNote(doing, model.liveFields);
    this.#label.className = 'images-label';
    this.#label.textContent = image ? shownLabel(image, view) : '';
    this.#label.hidden = !image;
    /** @type {HTMLElement[]} */
    const tools = [];
    if (back) tools.push(button(back, { act: 'choose' }));
    if (image) {
      if (image.saved) tools.push(el('span', 'tag saved', 'Saved'));
      else {
        const save = button('Save', { act: 'save', number: String(image.number) });
        save.title = 'Save the pass, every view, in the recordings folder';
        tools.push(save);
      }
      if (url) {
        const download = el('a', 'btn', 'Download');
        download.setAttribute('href', url);
        download.setAttribute('download', imageName(model.pluginId, image, view));
        download.title = 'Download this view to this device';
        tools.push(download);
      }
    }
    this.#tools.replaceChildren(...tools);
    const views = image && image.views.length > 1 ? image.views : [];
    this.#views.hidden = !views.length;
    this.#views.replaceChildren(...views.map((name) => {
      const b = button(viewLabel(name), { act: 'view', view: name }, '');
      b.setAttribute('aria-pressed', String(name === view));
      b.setAttribute('aria-label', viewWords(name));
      return b;
    }));
    this.#bordersButton.hidden = !lined;
    this.#bordersButton.setAttribute('aria-pressed', String(model.borders));
    this.#bottom.hidden = !views.length && !lined;
    this.#setLines(lines);
  }

  /**
   * The coastlines and borders of the pass shown, from its overlay's PNG
   * file, or none for an empty `url`: the pixels where the overlay draws,
   * read once from the file, then painted.
   * @param {string} url
   */
  #setLines(url) {
    if (url === this.#overlayUrl) return;
    this.#overlayUrl = url;
    this.#lines = null;
    this.#overlay.hidden = true;
    if (!url) return;
    const file = new Image();
    file.onload = () => {
      if (this.#overlayUrl !== url) return;
      const pixels = pixelsOf(file);
      if (!pixels) return;
      const { width, height, rgba: data } = pixels;
      this.#lines = { width, height, points: linePoints(data), thickness: 0 };
      this.#paintLines();
    };
    file.src = url;
  }

  /**
   * The lines painted over the image, at the image's size, as thick as a
   * pixel of the screen at least, again only when that thickness changes.
   */
  #paintLines() {
    const lines = this.#lines;
    if (!lines) return;
    const scale = Math.min((this.#viewer.clientWidth - 16) / lines.width, (this.#viewer.clientHeight - 16) / lines.height);
    const thickness = lineThickness(scale);
    if (thickness === lines.thickness) return;
    lines.thickness = thickness;
    if (this.#overlay.width !== lines.width) this.#overlay.width = lines.width;
    if (this.#overlay.height !== lines.height) this.#overlay.height = lines.height;
    const context = this.#overlay.getContext('2d');
    if (!context) return;
    context.putImageData(new ImageData(paintedLines(lines.width, lines.height, lines.points, thickness),
      lines.width, lines.height), 0, 0);
    this.#overlay.hidden = false;
  }

  /**
   * The gallery of Meteor-M's tab: the pass being recorded or decoded, or
   * the next one, then the passes decoded, newest first.
   * @param {ImagesModel} model
   * @param {import('./meteortab.js').Activity | null} doing
   */
  #drawPasses(model, doing) {
    const pending = pendingItem(doing, model.liveFields);
    const progress = pending?.progress == null ? '' : `${(100 * pending.progress).toFixed(1)}%`;
    const key = JSON.stringify(['passes', pending && [pending.title, pending.tag, pending.label],
      model.chosen, model.images.map((image) => [image.number, passCaption(image), galleryUrl(model, image)])]);
    if (key === this.#keys.gallery) {
      const bar = /** @type {HTMLElement | null} */ (this.#gallery.querySelector('.images-progress i'));
      if (bar && bar.style.width !== progress) bar.style.width = progress;
      return;
    }
    this.#keys.gallery = key;
    /** @type {HTMLElement[]} */
    const items = [];
    if (pending) {
      // The pass under way shows in the large view at a press; the next pass is only said.
      const item = pending.next ? el('div', 'images-item next')
        : button('', { act: 'choose' }, 'images-item receiving');
      if (!pending.next) item.setAttribute('aria-label', `Show the pass under way, ${pending.label}`);
      item.append(el('div', 'images-pending', pending.title));
      const words = el('div', 'images-caption');
      if (pending.tag) words.append(el('span', pending.tag === 'recording' ? 'tag live' : 'tag', pending.tag));
      words.append(el('span', '', pending.label));
      item.append(words);
      if (pending.progress !== null) {
        const bar = el('i');
        bar.style.width = progress;
        const progressBar = el('div', 'images-progress');
        progressBar.append(bar);
        item.append(progressBar);
      }
      items.push(item);
    }
    for (const image of model.images) {
      const { time, label, max, incomplete, saved } = passCaption(image);
      const item = button('', { act: 'choose', number: String(image.number) }, 'images-item');
      item.setAttribute('aria-pressed', String(image.number === model.chosen));
      item.setAttribute('aria-label', `${label}, ${time} UTC${max ? `, max ${max}` : ''}`
        + `${incomplete ? ', incomplete' : ''}${saved ? ', saved' : ''}`);
      const url = galleryUrl(model, image);
      if (url) {
        const picture = el('img');
        picture.setAttribute('src', url);
        picture.setAttribute('alt', '');
        item.append(picture);
      } else item.append(el('span', 'images-pending'));
      const words = el('div', 'images-caption');
      words.append(el('span', 'time', time), el('span', '', label));
      if (max) words.append(el('span', '', max));
      if (incomplete) words.append(el('span', 'tag', 'incomplete'));
      if (saved) words.append(el('span', 'tag saved', 'Saved'));
      item.append(words);
      items.push(item);
    }
    if (!items.length) items.push(el('p', 'note empty', 'No pass yet.'));
    this.#gallery.replaceChildren(...items);
  }

  /**
   * @param {ImagesModel} model
   * @param {Shown} shown
   */
  #drawViewer(model, shown) {
    const live = shown.kind === 'live' ? shown.image : null;
    const chart = this.#chart;
    if (live) {
      const painted = `${live.key}:${live.rows}:${chart ? JSON.stringify(chart.by) : ''}`;
      if (painted !== this.#painted) {
        this.#painted = painted;
        this.#keepingFoot(() => paint(this.#canvas, chart ? received(live) : live, chart?.by));
      }
    }
    const ended = shown.kind === 'chosen' || shown.kind === 'latest' ? shown.image : null;
    const url = ended ? model.urls.get(ended.number) ?? '' : '';
    // A chart corrected by hand shows on the canvas, once its file's pixels are read.
    const redrawn = Boolean(url && chart && (chart.by.shift || chart.by.slantPpm)) && this.#paintFile(url);
    const key = JSON.stringify([shown.kind, ended && [ended.number, ended.saved], url, live?.key,
      model.live !== null, model.images[0]?.number, redrawn, chart && this.#adjustOpen]);
    if (key === this.#keys.viewer) return;
    this.#keys.viewer = key;
    this.#canvas.hidden = !live && !redrawn;
    this.#canvas.setAttribute('aria-label', ended ? `${ended.label}, received at ${utcTime(ended.startedS)} UTC`
      : 'The image being received');
    this.#picture.hidden = !url || redrawn;
    if (url && this.#picture.getAttribute('src') !== url) this.#picture.setAttribute('src', url);
    if (ended) this.#picture.alt = `${ended.label}, received at ${utcTime(ended.startedS)} UTC`;
    this.#empty.hidden = Boolean(live || url);
    const what = chart || model.pluginId === FAX_ID ? 'chart' : 'image';
    this.#empty.textContent = ended ? `Asking for the ${what}…` : `No ${what} yet.`;
    this.#label.className = `images-label${live ? ' live' : ''}`;
    this.#label.textContent = live ? 'Live' : !ended ? ''
      : shown.kind === 'latest' ? `Latest, ${utcTime(ended.startedS)} UTC` : `${utcTime(ended.startedS)} UTC`;
    this.#label.hidden = !this.#label.textContent;
    /** @type {HTMLElement[]} */
    const tools = [];
    if (chart) {
      const adjust = button('Adjust', { act: 'adjust' });
      adjust.setAttribute('aria-pressed', String(this.#adjustOpen));
      adjust.title = 'Shift and straighten the chart';
      tools.push(adjust);
    }
    if (shown.kind === 'chosen') {
      if (model.live) tools.push(button('Live', { act: 'choose' }));
      else if (model.images[0] && model.images[0].number !== shown.image.number) {
        tools.push(button('Latest', { act: 'choose' }));
      }
    }
    if (ended) {
      if (ended.saved) tools.push(el('span', 'tag saved', 'Saved'));
      else {
        const save = button('Save', { act: 'save', number: String(ended.number) });
        save.title = `Save the ${what} in the recordings folder`;
        tools.push(save);
      }
      if (redrawn) {
        const download = button('Download', { act: 'download' });
        download.title = `Download the ${what} to this device`;
        tools.push(download);
      } else if (url) {
        const download = el('a', 'btn', 'Download');
        download.setAttribute('href', url);
        download.setAttribute('download', imageName(model.pluginId, ended));
        download.title = `Download the ${what} to this device`;
        tools.push(download);
      }
    }
    this.#tools.replaceChildren(...tools);
  }

  /** The view drawn again as it is, for what changed here alone. */
  #again() {
    if (this.#model) this.update(this.#model);
  }

  /**
   * Shift and Straighten under a chart: a slider each, − and + a pixel at a
   * time, and Reset. A slider corrects the chart here as it moves, and for
   * every interface once released.
   * @param {ImagesActions} actions
   */
  #makeAdjust(actions) {
    /**
     * Correct the chart shown, and once `done` tell the engine.
     * @param {Partial<Adjustment>} by
     * @param {boolean} done
     */
    const correct = (by, done) => {
      const chart = this.#chart;
      // Another chart came to show under the hand: the one that it corrects is not this one.
      if (!chart || (this.#hand && this.#hand.sentMs === null && this.#hand.key !== chart.key)) return;
      this.#hand = { key: chart.key, by: { ...chart.by, ...by }, sentMs: done ? Date.now() : null };
      if (done) actions.adjust(chart.key, this.#hand.by);
      this.#again();
    };
    /** The slider let go: the engine is told of the chart that it moved, unless it was. */
    const released = () => {
      const hand = this.#hand;
      if (!hand || hand.sentMs !== null) return false;
      hand.sentMs = Date.now();
      actions.adjust(hand.key, hand.by);
      this.#again();
      return true;
    };
    const half = () => Math.floor((this.#chart?.width ?? 0) / 2);
    const set = {
      /** @param {number} value @param {boolean} done */
      shift: (value, done) => correct({ shift: Math.min(half(), Math.max(-half(), value)) }, done),
      /** @param {number} value @param {boolean} done */
      straighten: (value, done) => {
        const { width, lines } = this.#chart ?? { width: 0, lines: 0 };
        correct({ slantPpm: slantFor(value, width, lines) }, done);
      },
    };
    const now = {
      shift: () => this.#chart?.by.shift ?? 0,
      straighten: () => (this.#chart ? slantAcross(this.#chart.by.slantPpm, this.#chart.width, this.#chart.lines) : 0),
    };
    /** @param {'shift' | 'straighten'} name @param {string} words @param {string} less @param {string} more */
    const row = (name, words, less, more) => {
      const slider = /** @type {HTMLInputElement} */ (el('input'));
      slider.type = 'range';
      slider.step = '1';
      slider.setAttribute('aria-label', words);
      slider.addEventListener('input', () => set[name](Number(slider.value), false));
      slider.addEventListener('change', () => { if (!released()) set[name](Number(slider.value), true); });
      // Brought back to where it was, a slider lets go without a change.
      for (const end of ['pointerup', 'pointercancel', 'blur']) slider.addEventListener(end, () => setTimeout(released));
      /** @param {string} text @param {string} title @param {number} by */
      const step = (text, title, by) => {
        const b = button(text, {});
        b.title = title;
        b.setAttribute('aria-label', `${words}: ${title.toLowerCase()}`);
        b.addEventListener('click', () => set[name](now[name]() + by, true));
        return b;
      };
      const track = el('span', 'adjust-slider');
      track.append(slider);
      const text = el('output');
      const line = el('div', 'adjust-row');
      line.append(el('span', 'adjust-name', words), step('−', less, -1), track, step('+', more, 1), text);
      this.#adjust.append(line);
      return { slider, text };
    };
    this.#adjust.setAttribute('role', 'group');
    this.#adjust.setAttribute('aria-label', 'Adjust the chart');
    const rows = { shift: row('shift', 'Shift', 'To the left', 'To the right'),
      straighten: row('straighten', 'Straighten', 'Its foot to the left', 'Its foot to the right') };
    this.#reset.addEventListener('click', () => correct({ shift: 0, slantPpm: 0 }, true));
    const foot = el('div', 'adjust-foot');
    foot.append(el('p', 'note', 'Kept with the chart, on every device. The lines stay as received.'), this.#reset);
    this.#adjust.append(foot);
    return rows;
  }

  /**
   * The weather fax's own around the chart shown: how it is corrected, by
   * the hand that corrects it here or as the engine says, the strip, and
   * Fit | Full size.
   * @param {Shown} shown
   */
  #drawChart(shown) {
    const image = shown.kind === 'none' ? null : shown.image;
    if (image) {
      const told = adjustmentOf(image.fields);
      const hand = this.#hand;
      if (hand && hand.sentMs !== null && (hand.key !== image.key || Date.now() - hand.sentMs > HAND_MS
        || (told.shift === hand.by.shift && Math.abs(told.slantPpm - hand.by.slantPpm) < 1e-6))) this.#hand = null;
      this.#chart = { key: image.key, width: image.width, lines: 'rows' in image ? image.rows : image.height,
        by: this.#hand?.key === image.key ? this.#hand.by : told };
    } else this.#chart = null;
    const chart = this.#chart;
    this.#frame.classList.toggle('received', shown.kind === 'live');
    this.#frame.classList.toggle('full-size', this.#fullSize);
    // A pixel of the chart a pixel of the screen.
    if (chart) this.#frame.style.setProperty('--chart-width', `${chart.width / (window.devicePixelRatio || 1)}px`);
    if (this.#zoom.hidden === Boolean(chart)) this.#zoom.hidden = !chart;
    this.#zoom.querySelectorAll('button').forEach((b) => {
      const pressed = String((b.dataset.act === 'full') === this.#fullSize);
      if (b.getAttribute('aria-pressed') !== pressed) b.setAttribute('aria-pressed', pressed);
    });
    const open = Boolean(chart) && this.#adjustOpen;
    if (this.#adjust.hidden === open) this.#adjust.hidden = !open;
    if (!chart || !open) return;
    const { shift, straighten } = this.#rows;
    for (const [{ slider, text }, reach, value] of /** @type {const} */ ([
      [shift, Math.floor(chart.width / 2), chart.by.shift],
      [straighten, STRAIGHTEN_MAX, slantAcross(chart.by.slantPpm, chart.width, chart.lines)]])) {
      if (slider.max !== String(reach)) { slider.min = String(-reach); slider.max = String(reach); }
      const at = String(Math.min(reach, Math.max(-reach, value)));
      if (slider.value !== at) slider.value = at;
      if (text.textContent !== signed(value)) text.textContent = signed(value);
    }
    const plain = !chart.by.shift && !chart.by.slantPpm;
    if (this.#reset.disabled !== plain) this.#reset.disabled = plain;
  }

  /**
   * The chart shown corrected on the canvas, from its file's pixels, read
   * once: false until they are.
   * @param {string} url
   */
  #paintFile(url) {
    if (this.#file.url !== url) {
      this.#file = { url, image: null };
      const file = new Image();
      file.onload = () => {
        if (this.#file.url !== url) return;
        this.#file.image = pixelsOf(file);
        this.#again();
      };
      file.src = url;
    }
    const { image } = this.#file, by = this.#chart?.by;
    if (!image || !by) return false;
    const painted = `${url}:${JSON.stringify(by)}`;
    if (painted !== this.#painted) { this.#painted = painted; paint(this.#canvas, image, by); }
    return true;
  }

  /**
   * Download the chart as corrected, a PNG file made here.
   * @param {HTMLElement} from  Download, pressed
   */
  #download(from) {
    const model = this.#model;
    const image = model?.images.find((one) => one.key === this.#chart?.key);
    if (!model || !image) return;
    this.#canvas.toBlob((png) => {
      if (!png) return;
      const link = /** @type {HTMLAnchorElement} */ (el('a'));
      link.href = URL.createObjectURL(png);
      link.download = imageName(model.pluginId, image);
      from.after(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
    }, 'image/png');
  }

  /** @param {boolean} full */
  #setFullSize(full) {
    if (this.#fullSize === full) return;
    this.#fullSize = full;
    this.#again();
    this.#frame.scrollTo(0, full && this.#frame.classList.contains('received') ? this.#frame.scrollHeight : 0);
  }

  /**
   * Paint a chart that grows: seen at its own size at its latest line, it
   * stays there.
   * @param {() => void} painting
   */
  #keepingFoot(painting) {
    const frame = this.#frame;
    const follows = this.#fullSize && frame.scrollHeight - frame.scrollTop - frame.clientHeight < 4;
    painting();
    if (follows) frame.scrollTop = frame.scrollHeight;
  }

  /** A chart at its own size moved by the mouse, as a finger scrolls it. */
  #dragged() {
    /** @type {{id: number, x: number, y: number, left: number, top: number} | null} */
    let from = null;
    const frame = this.#frame;
    frame.addEventListener('pointerdown', (event) => {
      const { left, top } = frame.getBoundingClientRect();
      if (!frame.classList.contains('full-size') || event.pointerType !== 'mouse' || event.button !== 0
        // Its scroll bars.
        || event.clientX - left >= frame.clientWidth || event.clientY - top >= frame.clientHeight) return;
      from = { id: event.pointerId, x: event.clientX, y: event.clientY, left: frame.scrollLeft, top: frame.scrollTop };
      frame.setPointerCapture(event.pointerId);
      event.preventDefault();
    });
    frame.addEventListener('pointermove', (event) => {
      if (!from || event.pointerId !== from.id) return;
      frame.scrollLeft = from.left + from.x - event.clientX;
      frame.scrollTop = from.top + from.y - event.clientY;
    });
    // The browser would carry the image itself away.
    frame.addEventListener('dragstart', (event) => {
      if (frame.classList.contains('full-size')) event.preventDefault();
    });
    for (const end of ['pointerup', 'pointercancel']) frame.addEventListener(end, () => { from = null; });
  }

  /**
   * @param {ImagesModel} model
   * @param {Shown} shown
   */
  #drawInfo(model, shown) {
    const image = shown.kind === 'chosen' || shown.kind === 'latest' ? shown.image : null;
    const problem = problemOf(model, image);
    this.#drawParts(model.pluginId === FAX_ID ? chartInfo(shown, problem) : infoParts(shown, model.liveFields, problem));
  }

  /** @param {InfoPart[]} parts */
  #drawParts(parts) {
    const key = JSON.stringify(parts);
    if (key === this.#keys.info) return;
    this.#keys.info = key;
    // Spaces between the parts, which the line's flex layout does not draw, for whoever reads its text.
    this.#info.replaceChildren(...parts.flatMap((part, n) => [...(n ? [' '] : []),
      el(part.strong ? 'b' : 'span', part.warn ? 'warn' : '', part.text)]));
  }

  #drawTune() {
    const canvas = this.#tune;
    const ratio = window.devicePixelRatio || 1;
    const width = Math.round(canvas.clientWidth * ratio), height = Math.round(canvas.clientHeight * ratio);
    const fields = this.#tuneFields ?? {};
    const fax = this.#model?.pluginId === FAX_ID;
    const [usual, among] = fax ? [FAX_SPAN, FAX_MARKS] : [SSTV_SPAN, MARKS];
    const key = JSON.stringify([width, height, fax, fields.spectrum, fields.spectrum_hz]);
    if (key === this.#keys.tune || !width || !height) return;
    this.#keys.tune = key;
    canvas.setAttribute('aria-label', `Tuning: the audio's spectrum from ${usual[0]} to ${usual[1]} Hz`);
    canvas.width = width;
    canvas.height = height;
    const g = canvas.getContext('2d');
    if (!g) return;
    const labelPx = 12 * ratio;
    const area = height - labelPx;
    g.clearRect(0, 0, width, height);
    g.fillStyle = rgba(SCREEN.white, 0.03);
    g.fillRect(0, 0, width, area);
    const span = Array.isArray(fields.spectrum_hz) ? fields.spectrum_hz : usual;
    const scene = tuneScene({ ...fields, spectrum_hz: span }, width, area, among)
      ?? tuneScene({ spectrum: [0], spectrum_hz: usual }, width, area, among);
    if (!scene) return;
    g.fillStyle = SCREEN.blue;
    if (Array.isArray(fields.spectrum)) {
      for (const bar of scene.bars) g.fillRect(bar.x, area - bar.h, Math.max(1, bar.w - ratio), bar.h);
    }
    g.font = font(10 * ratio);
    g.textAlign = 'center';
    g.textBaseline = 'bottom';
    g.lineWidth = ratio;
    for (const mark of scene.marks) {
      const colour = mark.sync ? SCREEN.green : SCREEN.muted;
      g.strokeStyle = colour;
      g.setLineDash(mark.sync ? [] : [3 * ratio, 3 * ratio]);
      g.beginPath();
      g.moveTo(mark.x, 0);
      g.lineTo(mark.x, area);
      g.stroke();
      g.setLineDash([]);
      g.fillStyle = colour;
      const half = g.measureText(mark.label).width / 2;
      g.fillText(mark.label, Math.min(width - half, Math.max(half, mark.x)), height);
    }
  }

  /** @param {ImagesModel} model */
  #drawGallery(model) {
    const live = model.live, fax = model.pluginId === FAX_ID;
    if (live) {
      const by = fax ? adjustmentOf(live.fields) : null;
      const painted = `${live.key}:${live.rows}:${by ? JSON.stringify(by) : ''}`;
      if (this.#thumb.dataset.painted !== painted) {
        this.#thumb.dataset.painted = painted;
        paint(this.#thumb, fax ? received(live) : live, by);
      }
    }
    const progress = live ? `${(100 * live.rows / live.height).toFixed(1)}%` : '';
    const key = JSON.stringify([fax, live && [live.key, live.label], model.chosen,
      model.images.map((image) => [image.number, caption(image), galleryUrl(model, image),
        fax ? adjustmentOf(image.fields) : null])]);
    if (key === this.#keys.gallery) {
      const bar = /** @type {HTMLElement | null} */ (this.#gallery.querySelector('.images-progress i'));
      if (bar && bar.style.width !== progress) bar.style.width = progress;
      return;
    }
    this.#keys.gallery = key;
    /** @type {HTMLElement[]} */
    const items = [];
    if (live) {
      const item = button('', { act: 'choose' }, 'images-item receiving');
      item.setAttribute('aria-label', `Show the image being received, ${live.label}`);
      const bar = el('i');
      bar.style.width = progress;
      const progressBar = el('div', 'images-progress');
      progressBar.append(bar);
      const words = el('div', 'images-caption');
      words.append(el('span', 'tag live', 'receiving'), el('span', '', live.label));
      item.append(this.#thumb, words, ...(fax ? [] : [progressBar]));      // nothing tells a chart's length
      items.push(item);
    }
    for (const image of model.images) {
      const { time, label, incomplete, saved } = caption(image);
      const item = button('', { act: 'choose', number: String(image.number) }, 'images-item');
      item.setAttribute('aria-pressed', String(image.number === model.chosen));
      item.setAttribute('aria-label', `${label}, ${time} UTC${incomplete ? ', incomplete' : ''}${saved ? ', saved' : ''}`);
      const url = galleryUrl(model, image);
      const by = fax ? adjustmentOf(image.fields) : null;
      if (url) {
        const picture = /** @type {HTMLImageElement} */ (el('img'));
        picture.alt = '';
        if (by && (by.shift || by.slantPpm)) picture.onload = () => {
          const canvas = /** @type {HTMLCanvasElement} */ (el('canvas'));
          const pixels = pixelsOf(picture);
          if (!pixels) return;
          paint(canvas, pixels, scaled(by, image, pixels));
          picture.replaceWith(canvas);
        };
        picture.src = url;
        item.append(picture);
      } else item.append(el('span', 'images-pending'));
      const words = el('div', 'images-caption');
      words.append(el('span', 'time', time), el('span', '', label));
      if (incomplete) words.append(el('span', 'tag', 'incomplete'));
      if (saved) words.append(el('span', 'tag saved', 'Saved'));
      item.append(words);
      items.push(item);
    }
    if (!items.length) items.push(el('p', 'note empty', fax ? 'No chart yet.' : 'No image yet.'));
    this.#gallery.replaceChildren(...items);
  }

  /** @param {ImagesModel} model */
  #drawFoot(model) {
    if (this.#journalSlot.firstChild !== model.journal) this.#journalSlot.replaceChildren(model.journal);
    const key = JSON.stringify([model.foot, model.images.length, model.pluginId]);
    if (key === this.#keys.foot) return;
    this.#keys.foot = key;
    this.element.dataset.foot = model.foot;
    const gallery = model.passes ? 'Passes' : 'Gallery';
    this.#galleryTitle.textContent = gallery;
    this.#gallery.setAttribute('aria-label', `${model.passes ? 'Passes' : model.pluginId === FAX_ID ? 'Charts'
      : 'Images'}, the newest first`);
    const views = /** @type {const} */ ([['gallery', `${gallery} (${model.images.length})`], ['journal', 'Journal']]);
    this.#switch.replaceChildren(...views.map(([view, text]) => {
      const b = button(text, { act: 'foot', foot: view }, '');
      b.setAttribute('aria-pressed', String(view === model.foot));
      return b;
    }));
  }
}
