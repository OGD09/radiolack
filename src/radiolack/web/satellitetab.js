/*
 * What the satellites' tab, Follow's chip and the status line say
 * (docs/design/plugins.md, The satellites' interface): the table's rows,
 * one per satellite with its next pass, its look while up, the downlink
 * that Follow takes and its Doppler, and Follow, enabled while the
 * satellite is up or noticed; the downlink that Follow takes by default,
 * the first by its use, voice first, and the one chosen for a satellite,
 * which this interface keeps with its preferences, in one text; the line above it, with the satellites, how
 * many are up and the elements' age; the notice of a rise within five
 * minutes; Follow's chip, its status and why it ended; and the step of the
 * offset that the wheel, a drag and the arrow keys add while it follows.
 * pane.js and main.js draw them.
 */

import { formatFrequency } from './frequency.js';

/** @typedef {import('./stream.js').FollowState} FollowState */
/** @typedef {import('./stream.js').Satellite} Satellite */
/** @typedef {import('./stream.js').PluginEntity} PluginEntity */

/** The satellites' plugin's id. */
export const SATELLITES_ID = 'satellites';
/** The engine's offset's bounds, Hz (sky.py). */
export const MAX_OFFSET_HZ = 50_000;
/** Elements older than this are worth replacing, s (protocol.md, the satellites message). */
export const STALE_ELEMENTS_S = 7 * 86400;
/** The uses in the order that Follow's default takes them, as the engine's (sky.py, DOWNLINK_USES). */
export const DOWNLINK_USES = ['voice', 'repeater', 'aprs', 'sstv', 'beacon', 'telemetry'];
/** The preference that keeps the downlinks chosen, one text (preferences.py). */
export const DOWNLINKS_PREFERENCE = 'downlinks';
// The longest text that a preference holds (preferences.py, MAX_TEXT).
const MAX_PREFERENCE_TEXT = 100;
/** @type {Record<string, string>} */
const USE_NAMES = { voice: 'Voice', repeater: 'Repeater', aprs: 'APRS', sstv: 'SSTV', beacon: 'Beacon',
  telemetry: 'Telemetry', lrpt: 'LRPT' };
const MINUS = '−';
const POINTS = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];

/**
 * A downlink as the satellites' entities give it.
 * @typedef {object} Downlink
 * @property {number} frequencyHz
 * @property {string} mode
 * @property {string} use
 * @property {number} dopplerHz
 */

/**
 * One of a row's downlinks, as its list offers it.
 * @typedef {object} DownlinkChoice
 * @property {number} frequencyHz
 * @property {string} text          "Voice 145.800 NFM"
 */

/**
 * A row of the satellites' table.
 * @typedef {object} SatelliteRow
 * @property {string} key           the entity's key, its catalogue number
 * @property {number} number
 * @property {string} name
 * @property {boolean} up
 * @property {string} when          the rise's time, or "up, sets HH:MM"; empty without a pass
 * @property {string} until         how long until the rise, "in 12 min"; empty while up or without a pass
 * @property {string} highest       the pass's highest elevation, "52°"
 * @property {string} look          the azimuth and the elevation while up, "245° 31°"
 * @property {string} downlink      the downlink that Follow takes, its use and mode, "Voice 145.800 NFM"
 * @property {number | null} downlinkHz
 * @property {DownlinkChoice[]} downlinks  the satellite's downlinks, voice first, when it has several; empty otherwise
 * @property {string} doppler       that downlink's Doppler while up, "+2.15 kHz"
 * @property {'follow' | 'following' | 'off'} follow   Follow's button: enabled, pressed, or disabled
 * @property {string} followTitle   why Follow is disabled, its tooltip; empty otherwise
 */

/** Why Follow is disabled, for a satellite that it may follow. */
export const FOLLOW_WAITS = 'While the satellite is up, or within five minutes of its rise';
/** Why Follow is disabled, for a satellite whose LRPT is its one downlink of a use that the table knows. */
export const FOLLOW_LRPT = 'Meteor-M decodes its LRPT downlink: Follow takes none';

/**
 * @param {unknown} value
 * @returns {number | null}
 */
const num = (value) => (typeof value === 'number' && Number.isFinite(value) ? value : null);

/**
 * A time of day, local, as HH:MM.
 * @param {number} s  seconds since 1970
 * @returns {string}
 */
export function clockText(s) {
  const date = new Date(s * 1000);
  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
}

/**
 * How long until a time: "45 s", "4 min 30 s" under ten minutes, "12 min",
 * "2 h 05".
 * @param {number} s
 * @returns {string}
 */
export function durationText(s) {
  const whole = Math.max(0, Math.round(s));
  if (whole < 60) return `${whole} s`;
  if (whole < 600) return `${Math.floor(whole / 60)} min ${String(whole % 60).padStart(2, '0')} s`;
  if (whole < 3600) return `${Math.floor(whole / 60)} min`;
  return `${Math.floor(whole / 3600)} h ${String(Math.floor((whole % 3600) / 60)).padStart(2, '0')}`;
}

/**
 * How old something is: "5 min", "3 h", "2 days".
 * @param {number} s
 * @returns {string}
 */
export function ageText(s) {
  const whole = Math.max(0, s);
  if (whole < 3600) return `${Math.max(1, Math.round(whole / 60))} min`;
  if (whole < 86400) return `${Math.round(whole / 3600)} h`;
  const days = Math.round(whole / 86400);
  return days === 1 ? '1 day' : `${days} days`;
}

/**
 * How old elements are, "5 min old", or "dated ahead" when their epoch
 * lies after this computer's clock.
 * @param {number} s  this computer's clock less their epoch
 * @returns {string}
 */
export function elementsAgeText(s) {
  return s < 0 ? 'dated ahead' : `${ageText(s)} old`;
}

/**
 * The compass point nearest an azimuth.
 * @param {number} azimuthDeg
 * @returns {string}
 */
export function compassPoint(azimuthDeg) {
  return POINTS[((Math.round(azimuthDeg / 45) % 8) + 8) % 8];
}

/**
 * A shift in kHz with its sign: "+2.15", "−0.60", "0.00".
 * @param {number} hz
 * @returns {string}
 */
export function signedKhz(hz) {
  const text = (Math.abs(hz) / 1000).toFixed(2);
  if (text === '0.00') return text;
  return `${hz < 0 ? MINUS : '+'}${text}`;
}

/**
 * An entity's downlinks, those malformed left out.
 * @param {PluginEntity} entity
 * @returns {Downlink[]}
 */
export function downlinksOf(entity) {
  const list = entity.fields.downlinks;
  if (!Array.isArray(list)) return [];
  return list.flatMap((/** @type {any} */ one) => {
    const frequencyHz = num(one?.frequency_hz), dopplerHz = num(one?.doppler_hz);
    return frequencyHz !== null && dopplerHz !== null && typeof one.mode === 'string'
      ? [{ frequencyHz, mode: one.mode, use: typeof one.use === 'string' ? one.use : '', dopplerHz }] : [];
  });
}

/**
 * Downlinks by their use, in DOWNLINK_USES' order, those of one use in the
 * file's order, an unknown use last.
 * @param {Downlink[]} downlinks
 * @returns {Downlink[]}
 */
export function byUse(downlinks) {
  const rank = (/** @type {Downlink} */ one) => {
    const index = DOWNLINK_USES.indexOf(one.use);
    return index < 0 ? DOWNLINK_USES.length : index;
  };
  return downlinks.map((one, index) => ({ one, index }))
    .sort((a, b) => rank(a.one) - rank(b.one) || a.index - b.index)
    .map(({ one }) => one);
}

/**
 * The downlink that Follow takes: the one followed, or else the one chosen
 * for the satellite while it still lists it, or else the first by its use,
 * as the engine takes by default.
 * @param {Downlink[]} downlinks
 * @param {number | null} pickedHz    the frequency chosen for this satellite, if any
 * @param {number | null} followedHz  the frequency followed on this satellite, if any
 * @returns {Downlink | null}
 */
export function chosenDownlink(downlinks, pickedHz, followedHz) {
  return downlinks.find((one) => one.frequencyHz === followedHz)
    ?? downlinks.find((one) => one.frequencyHz === pickedHz)
    ?? byUse(downlinks)[0] ?? null;
}

/**
 * A downlink as the table names it: its use, frequency and mode.
 * @param {Downlink} downlink
 * @returns {string}  "Voice 145.800 NFM"
 */
export function downlinkText(downlink) {
  const use = USE_NAMES[downlink.use];
  return `${use ? `${use} ` : ''}${formatFrequency(downlink.frequencyHz)} ${downlink.mode}`;
}

/**
 * The downlinks chosen, by satellite, from their preference's text:
 * "NUMBER:HZ" pairs, the latest first, a malformed or repeated one left out.
 * @param {unknown} text
 * @returns {Map<number, number>}
 */
export function readDownlinkPicks(text) {
  /** @type {Map<number, number>} */
  const picks = new Map();
  if (typeof text !== 'string') return picks;
  for (const pair of text.split(' ')) {
    const found = /^(\d{1,9}):(\d{1,11})$/.exec(pair);
    if (!found) continue;
    const number = Number(found[1]), hz = Number(found[2]);
    if (!picks.has(number)) picks.set(number, hz);
  }
  return picks;
}

/**
 * The preference's text of the downlinks chosen, in their order, the last
 * left out beyond the text's length.
 * @param {Map<number, number>} picks
 * @returns {string}
 */
export function writeDownlinkPicks(picks) {
  let kept = '';
  for (const [number, hz] of picks) {
    const longer = `${kept ? `${kept} ` : ''}${number}:${Math.round(hz)}`;
    if (longer.length > MAX_PREFERENCE_TEXT) break;
    kept = longer;
  }
  return kept;
}

/**
 * The preference's text with a satellite's choice, the latest first, or
 * without it for null, the oldest left out beyond the text's length.
 * @param {unknown} text
 * @param {number} number
 * @param {number | null} hz  null: the satellite's default again
 * @returns {string}
 */
export function withDownlinkPick(text, number, hz) {
  const picks = readDownlinkPicks(text);
  picks.delete(number);
  /** @type {Map<number, number>} */
  const latest = new Map(hz === null ? [] : [[number, hz]]);
  for (const [one, oneHz] of picks) latest.set(one, oneHz);
  return writeDownlinkPicks(latest);
}

/**
 * The table's rows: the satellites up first, by their set, then by their
 * next rise, those without a pass last, by name.
 * @param {PluginEntity[]} entities
 * @param {Map<number, number>} picks  the downlinks chosen, by satellite (readDownlinkPicks)
 * @param {FollowState} follow
 * @param {number} nowS
 * @param {boolean} running   the plugin runs, so that Follow may start
 * @returns {SatelliteRow[]}
 */
export function satelliteRows(entities, picks, follow, nowS, running = true) {
  const rows = entities.map((entity) => {
    const f = entity.fields;
    const number = Number(entity.key);
    const up = f.up === true;
    const riseS = num(f.rise_s), setS = num(f.set_s), highest = num(f.highest_elevation_deg);
    const following = follow.number !== null && follow.number === number;
    const downlinks = downlinksOf(entity);
    const downlink = chosenDownlink(downlinks, picks.get(number) ?? null, following ? follow.frequencyHz : null);
    const azimuth = num(f.azimuth_deg), elevation = num(f.elevation_deg);
    /** @type {SatelliteRow['follow']} */
    const press = following ? 'following' : running && f.followable === true && downlink ? 'follow' : 'off';
    // LRPT, which no VFO's mode plays, is left out of DOWNLINK_USES, as the engine's followable leaves it out.
    const lrptOnly = downlinks.some((one) => one.use === 'lrpt')
      && !downlinks.some((one) => DOWNLINK_USES.includes(one.use));
    return {
      row: {
        key: entity.key, number, name: typeof f.name === 'string' ? f.name : entity.key, up,
        when: up ? (setS === null ? 'up' : `up, sets ${clockText(setS)}`) : riseS === null ? '' : clockText(riseS),
        until: !up && riseS !== null && riseS > nowS ? `in ${durationText(riseS - nowS)}` : '',
        highest: highest === null ? '' : `${Math.round(highest)}°`,
        look: up && azimuth !== null && elevation !== null ? `${Math.round(azimuth)}° ${Math.round(elevation)}°` : '',
        downlink: downlink ? downlinkText(downlink) : '',
        downlinkHz: downlink ? downlink.frequencyHz : null,
        downlinks: downlinks.length > 1
          ? byUse(downlinks).map((one) => ({ frequencyHz: one.frequencyHz, text: downlinkText(one) })) : [],
        doppler: up && downlink ? `${signedKhz(downlink.dopplerHz)} kHz` : '',
        follow: press,
        followTitle: press !== 'off' ? '' : lrptOnly ? FOLLOW_LRPT : FOLLOW_WAITS,
      },
      order: [up ? 0 : riseS === null ? 2 : 1, up ? (setS ?? Infinity) : (riseS ?? Infinity)],
    };
  });
  rows.sort((a, b) => a.order[0] - b.order[0] || a.order[1] - b.order[1]
    || a.row.name.localeCompare(b.row.name));
  return rows.map((one) => one.row);
}

/**
 * The line above the table: how many satellites are listed, how many are
 * up, how many lack elements, and the oldest elements' age.
 * @param {Satellite[] | null} satellites  the satellites message's, null before it
 * @param {PluginEntity[]} entities
 * @param {number} nowS
 * @returns {string}
 */
export function headText(satellites, entities, nowS) {
  const listed = satellites ? satellites.length : entities.length;
  const up = entities.filter((entity) => entity.fields.up === true).length;
  const parts = [`${listed} ${listed === 1 ? 'satellite' : 'satellites'}`, `${up} up`];
  if (satellites) {
    const without = satellites.filter((one) => one.elements === null).length;
    if (without) parts.push(`${without} without elements`);
  }
  const epochs = satellites
    ? satellites.flatMap((one) => (one.elements ? [one.elements.epochS] : []))
    : entities.flatMap((entity) => { const s = num(entity.fields.elements_s); return s === null ? [] : [s]; });
  if (epochs.length) {
    const age = nowS - Math.min(...epochs);
    parts.push(`${epochs.length > 1 ? 'oldest elements' : 'elements'} ${elementsAgeText(age)}`
      + (age > STALE_ELEMENTS_S ? ', worth replacing' : ''));
  }
  return parts.join(', ');
}

/**
 * The notice: the satellite noticed whose rise comes first, while none is
 * followed, with what to say of it; null when none is noticed.
 * @param {PluginEntity[]} entities
 * @param {FollowState} follow
 * @param {number} nowS
 * @returns {{number: number, name: string, text: string} | null}
 */
export function noticeOf(entities, follow, nowS) {
  if (follow.number !== null) return null;
  let best = null;
  for (const entity of entities) {
    const f = entity.fields, riseS = num(f.rise_s);
    if (f.notice !== true || f.up === true || riseS === null) continue;
    if (!best || riseS < /** @type {number} */ (num(best.fields.rise_s))) best = entity;
  }
  if (!best) return null;
  const f = best.fields, riseS = /** @type {number} */ (num(f.rise_s));
  const azimuth = num(f.rise_azimuth_deg), highest = num(f.highest_elevation_deg);
  const name = typeof f.name === 'string' ? f.name : best.key;
  const parts = [riseS > nowS ? `${name} rises in ${durationText(riseS - nowS)}` : `${name} rises now`];
  if (azimuth !== null) parts.push(compassPoint(azimuth));
  if (highest !== null) parts.push(`max ${Math.round(highest)}°`);
  return { number: Number(best.key), name, text: parts.join(', ') };
}

/**
 * Follow's chip: the Doppler, and the offset once the user added one.
 * @param {FollowState} follow
 * @returns {string}  empty while none is followed
 */
export function chipText(follow) {
  if (follow.number === null) return '';
  const offset = Math.round(follow.offsetHz) ? `, offset ${signedKhz(follow.offsetHz)} kHz` : '';
  return `Doppler ${signedKhz(follow.dopplerHz)} kHz${offset}`;
}

/**
 * What the status line says while a satellite is followed.
 * @param {FollowState} follow
 * @returns {string}  empty while none is followed
 */
export function followStatus(follow) {
  if (follow.number === null) return '';
  return `Following ${follow.name}${follow.setS === null ? '' : ` until it sets at ${clockText(follow.setS)}`}`;
}

/**
 * Why a Follow ended, as the status line says it for a while; empty when
 * the user stopped it, which needs no word.
 * @param {FollowState['ended']} ended
 * @returns {string}
 */
export function endedText(ended) {
  switch (ended) {
    case 'set': return 'Follow ended: the pass set';
    case 'plugin': return "Follow ended: the satellites' plugin stopped";
    case 'satellite':
      return 'Follow ended: the satellite, its downlink, its elements or the antenna\'s position changed';
    case 'receiver': return 'Follow ended: the receiver moved';
    case 'tuned': return 'Follow ended: the VFO was tuned';
    case 'scan': return 'Follow ended: a scan started';
    case 'pass': return 'Follow ended: a scheduled pass took the receiver';
    default: return '';
  }
}

/**
 * The offset's step for the wheel and the arrow keys while a satellite is
 * followed: the tuning step when it is fixed, otherwise 100 Hz in NFM and
 * 10 Hz in the other modes, which the channel's narrower filter needs.
 * @param {string} mode
 * @param {number | null} fixedStepHz  the tuning step when fixed; null: Automatic
 * @returns {number}
 */
export function offsetStep(mode, fixedStepHz) {
  if (fixedStepHz !== null && fixedStepHz > 0) return fixedStepHz;
  return mode === 'NFM' ? 100 : 10;
}

/**
 * An offset kept within the engine's bounds, a whole number of Hz.
 * @param {number} hz
 * @returns {number}
 */
export function clampOffset(hz) {
  return Math.max(-MAX_OFFSET_HZ, Math.min(MAX_OFFSET_HZ, Math.round(hz)));
}
