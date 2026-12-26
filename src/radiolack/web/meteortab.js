/*
 * Meteor-M's tab (docs/design/plugins.md, Meteor-M's tab), layout A,
 * chosen by the owner on clickable mock-ups on 2026-12-19: SSTV's tab
 * carried over, its images the passes, each seen as its composite or one
 * of its channels. imagesview.js draws it; this module says what it shows,
 * pure, for the tests in Node: the views' names, what the plugin does now,
 * a pass being recorded or decoded, the info line for it or for a pass,
 * the pass that the large view shows and in which view, the viewer's
 * words while it shows no pass, the gallery's first item and a pass's
 * caption. Times are in UTC.
 */

import { duration, utcTime } from './imagesview.js';

/** @typedef {import('./stream.js').PluginImage} PluginImage */
/** @typedef {import('./imagesview.js').InfoPart} InfoPart */

/**
 * What the large view shows: the pass chosen in the gallery, the latest,
 * or none.
 * @typedef {{kind: 'chosen' | 'latest', image: PluginImage} | {kind: 'none'}} PassShown
 */

/** The plugins whose images are passes, their tab Meteor-M's. */
export const PASSES_PLUGINS = ['meteor'];

/** The setting Coastlines and borders (meteor.py's LINES), which Borders follows until pressed. */
export const LINES_SETTING = 'lines';

/**
 * What the plugin does now, from what it shows (meteor.py's live fields):
 * a pass recorded, which a decoding of an earlier one may go along with,
 * a recording of the folder read, a pass decoded, or nothing.
 * @typedef {{kind: 'recording', satellite: string, recordedS: number, locked: boolean, lineDb: number | null,
 *   elevationDeg: number | null, short: string | null, decoding: {satellite: string, progress: number} | null}
 *   | {kind: 'reading', recordedS: number, short: string | null}
 *   | {kind: 'decoding', satellite: string, progress: number, queued: number}} Activity
 */

/** Why what is kept of a channel stopped after 20 minutes (meteor.py's TOO_LONG), said in words of its own. */
export const TOO_LONG = 'it lasted longer than 20 minutes';

/**
 * Why what is kept of a channel stopped short, or null.
 * @param {Record<string, unknown>} fields
 */
const shortOf = (fields) => (typeof fields.short === 'string' && fields.short ? fields.short : null);

/** @param {unknown} value */
const finite = (value) => typeof value === 'number' && Number.isFinite(value);

/**
 * A time of day in UTC, to the minute.
 * @param {number} timeS  seconds since 1970
 */
const utcMinute = (timeS) => utcTime(timeS, false);

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/**
 * A pass's time in UTC, to the minute, after its day unless it is today:
 * "09:12", "24 Dec 09:12", and, `withYear`, "24 Dec 2025 09:12" for
 * another year's.
 * @param {number} timeS  seconds since 1970
 * @param {number} nowS
 * @param {boolean} withYear
 */
export function passTime(timeS, nowS, withYear) {
  const at = new Date(timeS * 1000), now = new Date(nowS * 1000);
  if (at.toISOString().slice(0, 10) === now.toISOString().slice(0, 10)) return utcMinute(timeS);
  const year = withYear && at.getUTCFullYear() !== now.getUTCFullYear() ? ` ${at.getUTCFullYear()}` : '';
  return `${at.getUTCDate()} ${MONTHS[at.getUTCMonth()]}${year} ${utcMinute(timeS)}`;
}

/**
 * A view's name as its button says it: the composite's, Colour or
 * Infrared, or a channel's number.
 * @param {string} view  such as "colour", "infrared" or "ch1"
 */
export function viewLabel(view) {
  if (view === 'colour') return 'Colour';
  if (view === 'infrared') return 'Infrared';
  const channel = /^ch(\d)$/.exec(view);
  return channel ? channel[1] : view;
}

/**
 * A view's name in words, for the label over the image and for a screen
 * reader: "Colour", "Infrared", "Channel 2".
 * @param {string} view
 */
export function viewWords(view) {
  const label = viewLabel(view);
  return /^\d$/.test(label) ? `Channel ${label}` : label;
}

/**
 * The satellite's name in short, as the passes' captions give it.
 * @param {string} name  such as "Meteor-M N2-4"
 */
export function shortName(name) {
  return name.replace(/^Meteor-M /, '');
}

/**
 * The decoding under way, from the live fields' `decoding`, or null.
 * @param {unknown} decoding
 * @returns {{satellite: string, progress: number} | null}
 */
function decodingOf(decoding) {
  if (!decoding || typeof decoding !== 'object') return null;
  const d = /** @type {Record<string, unknown>} */ (decoding);
  return { satellite: typeof d.satellite === 'string' ? d.satellite : 'a pass',
    progress: finite(d.progress) ? Math.min(1, Math.max(0, /** @type {number} */ (d.progress))) : 0 };
}

/**
 * What the plugin does now, or null while it waits for a pass.
 * @param {Record<string, unknown>} fields  what the plugin shows
 * @returns {Activity | null}
 */
export function activity(fields) {
  const decoding = decodingOf(fields.decoding);
  if (fields.state === 'recording') {
    return { kind: 'recording', satellite: typeof fields.satellite === 'string' ? fields.satellite : 'a pass',
      recordedS: finite(fields.recorded_s) ? /** @type {number} */ (fields.recorded_s) : 0,
      locked: fields.locked === true, lineDb: finite(fields.line_db) ? /** @type {number} */ (fields.line_db) : null,
      elevationDeg: finite(fields.elevation_deg) ? /** @type {number} */ (fields.elevation_deg) : null,
      short: shortOf(fields), decoding };
  }
  if (fields.state === 'reading') {
    return { kind: 'reading', recordedS: finite(fields.recorded_s) ? /** @type {number} */ (fields.recorded_s) : 0,
      short: shortOf(fields) };
  }
  if (decoding) {
    return { kind: 'decoding', ...decoding, queued: finite(fields.queued) ? /** @type {number} */ (fields.queued) : 0 };
  }
  return null;
}

/** @param {number} share  from 0 to 1 */
const percent = (share) => `${Math.floor(100 * share)}%`;

/**
 * The next pass that the plugin names, in words, or null, one whose rise
 * has gone by included: its engine names another at its next look.
 * @param {Record<string, unknown>} fields
 * @param {number} [nowS]
 */
export function nextPass(fields, nowS = Date.now() / 1000) {
  const next = /** @type {Record<string, unknown> | null} */ (fields.next && typeof fields.next === 'object'
    ? fields.next : null);
  if (!next || typeof next.satellite !== 'string' || !finite(next.rise_s)
    || /** @type {number} */ (next.rise_s) <= nowS) return null;
  return { satellite: next.satellite, time: utcMinute(/** @type {number} */ (next.rise_s)) };
}

/**
 * The info line while the plugin records or decodes a pass, or waits for
 * one (plugins.md, Meteor-M's tab): the lock, the signal, the elevation
 * and the time recorded, "decoded after the set"; or the decoding's
 * progress and the passes waiting; or the next pass.
 * @param {Activity | null} doing
 * @param {Record<string, unknown>} fields
 * @returns {InfoPart[]}
 */
export function activityInfo(doing, fields) {
  /** @type {InfoPart[]} */
  const parts = [];
  if (doing?.kind === 'recording') {
    parts.push({ text: `Recording ${doing.satellite}`, strong: true },
      { text: doing.locked ? 'locked' : 'not locked', warn: !doing.locked });
    if (doing.lineDb !== null) parts.push({ text: `line ${doing.lineDb.toFixed(1)} dB` });
    if (doing.elevationDeg !== null) parts.push({ text: `elevation ${Math.round(doing.elevationDeg)}°` });
    parts.push({ text: `${duration(doing.recordedS)} recorded` });
    if (doing.short) parts.push({ text: `stopped short: ${doing.short}`, warn: true });
    else parts.push({ text: 'decoded after the set' });
    if (doing.decoding) {
      parts.push({ text: `decoding ${doing.decoding.satellite}, ${percent(doing.decoding.progress)}` });
    }
  } else if (doing?.kind === 'reading') {
    parts.push({ text: 'Reading the recording', strong: true }, { text: `${duration(doing.recordedS)} read` },
      { text: 'decoded once read whole' });
    if (doing.short) {
      parts.push({ text: doing.short === TOO_LONG ? 'only its first 20 minutes are kept'
        : `stopped short: ${doing.short}`, warn: true });
    }
  } else if (doing?.kind === 'decoding') {
    parts.push({ text: `Decoding ${doing.satellite}`, strong: true }, { text: percent(doing.progress) });
    if (doing.queued > 0) parts.push({ text: `${doing.queued} more waiting` });
  } else {
    const next = nextPass(fields);
    parts.push({ text: next ? `Next pass: ${next.satellite} at ${next.time} UTC` : 'Waiting for a pass',
      strong: true });
  }
  return parts;
}

/**
 * The info line of a pass decoded (plugins.md, Meteor-M's tab): the
 * satellite, its day and time and highest elevation, the rate, the channels, the
 * lines and those lost, and why it was not saved.
 * @param {PluginImage} image
 * @param {string | null} problem  why it was not saved
 * @param {number} [nowS]
 * @returns {InfoPart[]}
 */
export function passInfo(image, problem, nowS = Date.now() / 1000) {
  const { fields } = image;
  const satellite = typeof fields.satellite === 'string' ? fields.satellite : image.label;
  /** @type {InfoPart[]} */
  const parts = [{ text: satellite, strong: true }, { text: `pass of ${passTime(image.startedS, nowS, true)} UTC` }];
  if (finite(fields.elevation_deg)) parts.push({ text: `max ${Math.round(/** @type {number} */ (fields.elevation_deg))}°` });
  if (typeof fields.mode === 'string') parts.push({ text: fields.mode });
  if (Array.isArray(fields.channels) && fields.channels.length) {
    parts.push({ text: `channels ${fields.channels.join(', ')}` });
  }
  if (finite(fields.lines)) {
    const lines = /** @type {number} */ (fields.lines), lost = finite(fields.lines_lost)
      ? /** @type {number} */ (fields.lines_lost) : 0;
    parts.push({ text: `${lines.toLocaleString('en')} lines` });
    if (lost > 0 && lines > 0) parts.push({ text: `${Math.max(1, Math.round(100 * lost / lines))}% lost`, warn: true });
  }
  const short = shortOf(fields);
  if (short) {
    parts.push({ text: short === TOO_LONG ? 'Only the first 20 minutes decoded' : `Stopped short: ${short}`,
      warn: true });
  }
  if (fields.placed === false && typeof fields.unplaced === 'string') {
    parts.push({ text: `Not placed: ${fields.unplaced}` });
  } else if (finite(fields.elements_days)) {
    parts.push({ text: `Placed roughly: orbital elements ${fields.elements_days} days away`, warn: true });
  }
  if (image.saved) parts.push({ text: 'Saved' });
  if (problem) parts.push({ text: `Not saved: ${problem}`, warn: true });
  return parts;
}

/**
 * The pass that the large view shows: the pass chosen, which stays while
 * another is recorded or decoded; else none while the plugin records,
 * reads or decodes one, the view then saying so; else the latest.
 * @param {number | null} chosen
 * @param {Activity | null} doing
 * @param {PluginImage[]} images  newest first
 * @returns {PassShown}
 */
export function shownPass(chosen, doing, images) {
  const picked = chosen === null ? undefined : images.find((image) => image.number === chosen);
  if (picked) return { kind: 'chosen', image: picked };
  if (!doing && images.length) return { kind: 'latest', image: images[0] };
  return { kind: 'none' };
}

/**
 * The view in which a pass shows: the one chosen where the pass has it,
 * else its first, its composite; empty for an image of one view.
 * @param {PluginImage} image
 * @param {string | null} chosen
 */
export function passView(image, chosen) {
  if (!image.views.length) return '';
  return chosen !== null && image.views.includes(chosen) ? chosen : image.views[0];
}

/**
 * What the button that brings the large view back from a pass chosen
 * says: what the plugin does, or the latest pass; empty where the view
 * would show the same pass.
 * @param {PassShown} shown
 * @param {Activity | null} doing
 * @param {PluginImage[]} images
 */
export function backLabel(shown, doing, images) {
  if (shown.kind !== 'chosen') return '';
  if (doing) return doing.kind === 'decoding' ? 'Decoding' : doing.kind === 'reading' ? 'Reading' : 'Recording';
  return images[0] && images[0].number !== shown.image.number ? 'Latest' : '';
}

/**
 * What the large view says while it shows no pass: the pass being
 * recorded, decoded after its set, the decoding's progress, the next pass,
 * or that none came yet.
 * @param {Activity | null} doing
 * @param {Record<string, unknown>} fields
 */
export function viewerNote(doing, fields) {
  if (doing?.kind === 'recording') return `Recording ${doing.satellite}: its image is decoded after the set.`;
  if (doing?.kind === 'reading') return 'Reading the recording: its image is decoded once read whole.';
  if (doing?.kind === 'decoding') return `Decoding ${doing.satellite}, ${percent(doing.progress)}.`;
  const next = nextPass(fields);
  return next ? `Next pass: ${next.satellite} at ${next.time} UTC.` : 'No pass yet.';
}

/**
 * The gallery's first item, before the passes decoded: the pass being
 * recorded, read or decoded, with its progress, which a press shows, or
 * the next pass, only said; null while the plugin names none. Its tag,
 * red while a pass is recorded, as the mock-up's.
 * @param {Activity | null} doing
 * @param {Record<string, unknown>} fields
 * @returns {{title: string, tag: '' | 'recording' | 'next', next: boolean, progress: number | null, label: string}
 *   | null}
 */
export function pendingItem(doing, fields) {
  if (doing?.kind === 'recording') {
    return { title: 'Recording', tag: 'recording', next: false, progress: null, label: shortName(doing.satellite) };
  }
  if (doing?.kind === 'reading') {
    return { title: 'Reading', tag: '', next: false, progress: null, label: 'a recording' };
  }
  if (doing?.kind === 'decoding') {
    return { title: `Decoding ${percent(doing.progress)}`, tag: '', next: false, progress: doing.progress,
      label: shortName(doing.satellite) };
  }
  const next = nextPass(fields);
  return next ? { title: `Next: ${next.time}`, tag: 'next', next: true, progress: null,
    label: shortName(next.satellite) } : null;
}

/**
 * A pass's caption in the gallery: its day and time, to the minute,
 * without the year, which a thumbnail has no room for, the satellite in
 * short, its highest elevation, and whether lines were lost and whether
 * it was saved.
 * @param {PluginImage} image
 * @param {number} [nowS]
 */
export function passCaption(image, nowS = Date.now() / 1000) {
  const { fields } = image;
  return { time: passTime(image.startedS, nowS, false), label: image.label,
    max: finite(fields.elevation_deg) ? `${Math.round(/** @type {number} */ (fields.elevation_deg))}°` : '',
    incomplete: fields.complete === false, saved: image.saved };
}

/**
 * The label over a pass shown large: its satellite, day and time, and view.
 * @param {PluginImage} image
 * @param {string} view
 * @param {number} [nowS]
 */
export function shownLabel(image, view, nowS = Date.now() / 1000) {
  const satellite = typeof image.fields.satellite === 'string' ? image.fields.satellite : image.label;
  return `${satellite} · ${passTime(image.startedS, nowS, true)} UTC${view ? ` · ${viewWords(view)}` : ''}`;
}
