// @ts-check
/*
 * What NAVTEX's tab says beyond the other plugins' (docs/design/plugins.md,
 * NAVTEX's tab): the line under its head, the frequencies that it decodes
 * and those outside the span; its table, one set of columns for every type
 * of message (`navtexRow`); the stations that its map draws, a mast each,
 * made from its messages, whose positions are the engine's probable
 * stations' (`navtexStations`); a message's card (`navtexDetails`); and
 * what comes before each line of its journal. pane.js draws them.
 */

import { GROUP_FIELD, NAME_KEY_FIELD, cellText, channelsWithin, firstDecoded, seenText } from './plugins.js';

/** @typedef {import('./stream.js').PluginChannel} PluginChannel */
/** @typedef {import('./stream.js').PluginEntity} PluginEntity */
/** @typedef {import('./stream.js').PluginMessage} PluginMessage */
/** @typedef {import('./stream.js').PluginState} PluginState */

/** NAVTEX's plugin's id. */
export const NAVTEX_ID = 'navtex';
/** What the line says while none of its frequencies lies within the span. */
export const NONE_WITHIN = 'None of its frequencies within the span: tune near one, such as 518 kHz.';
/** What a character lost shows as (navtex.LOST). */
const LOST = '*';
/** The mast that draws a station (shapes.js). */
const MAST = 'tower';
/** Seen in hours from this long ago, in seconds: a station comes back every four hours. */
const HOURS_FROM_S = 90 * 60;

/** The table's columns, and those that one view keeps, Seen before the message in both. */
const COLUMNS = ['station', 'identity', 'khz', 'copy', 'message'];
const ONE_VIEW_COLUMNS = ['station', 'message'];

/**
 * The table's columns.
 * @param {boolean} oneView  one view at a time, a phone's
 * @returns {string[]}
 */
export const navtexColumns = (oneView) => (oneView ? ONE_VIEW_COLUMNS : COLUMNS);

/**
 * A frequency in kilohertz, to the hertz: "4209.5".
 * @param {number} hz
 * @returns {string}
 */
export const khzText = (hz) => String(Math.round(hz) / 1000);

/**
 * Frequencies as one says them: "518 and 490 kHz".
 * @param {PluginChannel[]} channels
 * @returns {string}
 */
function listed(channels) {
  const texts = channels.map((channel) => khzText(channel.frequencyHz));
  const last = texts.pop();
  return `${texts.length ? `${texts.join(', ')} and ` : ''}${last} kHz`;
}

/**
 * The line under the head while the plugin runs or waits: the frequencies
 * decoded, then those that the span leaves out, or, in amber, that it holds
 * none; null while it is stopped, reads a recording or has no frequency at
 * all, which its state says.
 * @param {PluginState | undefined} state
 * @param {{centreHz: number, rateHz: number} | null} capture  the receiver shown's span
 * @returns {{text: string, warn: boolean} | null}
 */
export function frequenciesLine(state, capture) {
  if (!state || (state.state !== 'running' && state.state !== 'waiting') || state.recording || !capture) return null;
  if (!state.channels?.length) return null;
  const decoded = firstDecoded(channelsWithin(state.channels, capture));
  if (!decoded.length) return { text: NONE_WITHIN, warn: true };
  const left = state.channels.filter((channel) => !decoded.includes(channel));
  return { text: `${listed(decoded)} decoded${left.length ? ` · ${listed(left)} outside the span` : ''}`, warn: false };
}

/**
 * How a copy of a message came: "Whole", "4 lost", "23 lost, cut short".
 * @param {number} lost
 * @param {boolean} complete
 * @returns {string}
 */
export function copyText(lost, complete) {
  const said = [lost ? `${lost} lost` : '', complete ? '' : 'cut short'].filter(Boolean).join(', ') || 'whole';
  return said.charAt(0).toUpperCase() + said.slice(1);
}

/**
 * A message's station, or its journal's line's: the name that the user gave
 * it, or its probable name, or else its letter.
 * @param {Record<string, unknown>} fields
 * @returns {string}
 */
export function stationName(fields) {
  const name = [fields.name, fields.station].find((value) => typeof value === 'string' && value);
  return typeof name === 'string' ? name : `Letter ${fields.letter}`;
}

/**
 * What tells a message's station from the others on the map: its place, as
 * one station sends on several frequencies under a letter of each; without
 * one, its frequency and letter.
 * @param {PluginEntity} entity
 * @returns {string}
 */
export function stationKey({ fields }) {
  return typeof fields.latitude === 'number' && typeof fields.longitude === 'number'
    ? `${fields.latitude},${fields.longitude}` : String(fields[NAME_KEY_FIELD]);
}

/**
 * The stations of the messages, each an entity of the map: its name, or its
 * names where the user gave one to one of its letters alone, its letters
 * with their frequencies, its messages counted, and its mast.
 * @param {PluginEntity[]} entities  the messages, with the names given
 * @returns {PluginEntity[]}
 */
export function navtexStations(entities) {
  /** @type {Map<string, PluginEntity[]>} */
  const byStation = new Map();
  for (const entity of entities) {
    const key = stationKey(entity);
    byStation.set(key, [...byStation.get(key) ?? [], entity]);
  }
  return [...byStation].map(([key, messages]) => {
    const each = (/** @type {(fields: Record<string, unknown>) => string} */ text) =>
      [...new Set(messages.map(({ fields }) => text(fields)))].sort().join(', ');
    const { latitude, longitude } = messages[0].fields;
    return { key, firstS: Math.min(...messages.map((one) => one.firstS)), lastS: Math.max(...messages.map(receivedS)),
      news: messages[0].news, fields: { name: each(stationName),
        letter: each((fields) => `${fields.letter} on ${khzText(Number(fields.frequency_hz))} kHz`),
        messages: messages.length, latitude, longitude, shape: MAST } };
  });
}

/** The fields of a station that the map's foot shows on one view. */
export const STATION_KEYS = ['letter', 'messages'];

/**
 * When a message was last received: its entity may be told again since, as
 * the antenna moves.
 * @param {PluginEntity} entity
 * @returns {number}
 */
const receivedS = ({ fields, lastS }) => (typeof fields.received_s === 'number' ? fields.received_s : lastS);

/**
 * A message as the table shows it, its cells sorted by their value: its
 * copy by the characters lost, one cut short after a whole one that lost as
 * many (`navtexCell`).
 * @param {PluginEntity} entity
 * @returns {PluginEntity}
 */
export function navtexRow(entity) {
  const { fields } = entity;
  return { ...entity, lastS: receivedS(entity), fields: { station: stationName(fields), identity: fields.identity,
    khz: fields.frequency_hz, copy: Number(fields.lost) + (fields.complete ? 0 : 0.5),
    message: String(fields.text).split(/\s+/).join(' ').trim(), [GROUP_FIELD]: fields[GROUP_FIELD] } };
}

/**
 * A cell of the table.
 * @param {string} key
 * @param {unknown} value
 * @returns {string}
 */
export function navtexCell(key, value) {
  if (typeof value === 'number' && key === 'khz') return khzText(value);
  if (typeof value === 'number' && key === 'copy') return copyText(Math.floor(value), Number.isInteger(value));
  return cellText(key, value);
}

/**
 * How long ago a message was received, in hours beyond 90 minutes.
 * @param {number} lastS
 * @param {number} nowS
 * @returns {string}
 */
export function navtexSeen(lastS, nowS) {
  return nowS - lastS > HOURS_FROM_S ? `${Math.round((nowS - lastS) / 3600)} h` : seenText(lastS, nowS);
}

/**
 * A reception's time in UTC, its day before it once 12 hours have passed,
 * as a message stays for three days.
 * @param {number} seconds
 * @param {number} nowS
 * @returns {string}
 */
function utcText(seconds, nowS) {
  const at = new Date(seconds * 1000);
  const day = nowS - seconds > 12 * 3600
    ? `${at.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })} ` : '';
  return `${day}${at.toISOString().slice(11, 16)} UTC`;
}

/**
 * A message's card: what it is, how it was received, and its text whole.
 * @param {PluginEntity} entity
 * @param {number} nowS
 * @returns {{name: string, value: string, long?: boolean}[]}
 */
export function navtexDetails(entity, nowS) {
  const { fields } = entity;
  const receptions = Number(fields.receptions);
  const at = utcText(receivedS(entity), nowS);
  const probable = typeof fields.station === 'string' && !fields.name;
  return [
    { name: 'Type', value: String(fields.kind) }, { name: 'Number', value: String(fields.number) },
    { name: 'Frequency', value: `${khzText(Number(fields.frequency_hz))} kHz` },
    { name: 'Station', value: `Letter ${fields.letter}${probable ? ', probable' : ''}` },
    { name: 'Received', value: receptions > 1 ? `${receptions === 2 ? 'twice' : `${receptions} times`}, last ${at}`
      : `once, ${at}` },
    { name: 'Best copy', value: copyText(Number(fields.lost), fields.complete === true) },
    { name: 'Text', value: String(fields.text), long: true },
  ];
}

/**
 * A text in pieces, the characters lost apart from the others.
 * @param {string} text
 * @returns {{text: string, lost: boolean}[]}
 */
export function lostParts(text) {
  return text.split(/(\*+)/).filter(Boolean).map((part) => ({ text: part, lost: part.startsWith(LOST) }));
}

/**
 * What the card's field names: "Name of 518 kHz's station R".
 * @param {Record<string, unknown>} fields
 * @returns {string}
 */
export const nameLabel = (fields) => `Name of ${khzText(Number(fields.frequency_hz))} kHz's station ${fields.letter}`;

/**
 * What comes before a line of the journal: its frequency, and the message
 * and its station, nothing for one whose identity did not come whole.
 * @param {PluginMessage} message
 * @param {Record<string, string>} names  those that the user gave, by plugin and name's key
 * @returns {{format: string, who: string}}
 */
export function navtexHead({ fields }, names) {
  const { identity, [NAME_KEY_FIELD]: key } = fields;
  const named = names[`${NAVTEX_ID}:${key}`] || fields.station;
  return { format: typeof fields.frequency_hz === 'number' ? khzText(fields.frequency_hz) : '',
    who: typeof identity !== 'string' ? '' : typeof named === 'string' ? `${identity} ${named}` : identity };
}
