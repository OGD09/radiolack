// @ts-check
/*
 * What LoRa's tab says beyond the other plugins' (docs/design/plugins.md,
 * LoRa's tab, layout A): the line under its head, the channels that it
 * decodes, or what to do while none lies within the span; its table, one
 * set of columns for every format (`loraRow`), as a frame's own fields
 * differ from one format to the next and its card shows them all
 * (`loraDetails`); the format and the sender before each line of its
 * journal; and its map's legend, a colour per format. pane.js draws them.
 */

import { formatFrequency } from './frequency.js';
import {
  GROUP_FIELD, cardDetails, cellText, channelsWithin, entityName, firstDecoded, inSpan, rateText,
} from './plugins.js';
import { COLOURS, colourOf } from './shapes.js';
import { DEFAULT_UNITS } from './units.js';

/** @typedef {import('./stream.js').PluginChannel} PluginChannel */
/** @typedef {import('./stream.js').PluginEntity} PluginEntity */
/** @typedef {import('./stream.js').PluginMessage} PluginMessage */
/** @typedef {import('./stream.js').PluginState} PluginState */
/** @typedef {import('./units.js').Units} Units */

/** LoRa's plugin's id. */
export const LORA_ID = 'lora';
/** What the line says while none of its channels lies within the span. */
export const NONE_WITHIN = "No LoRa channel within the span: tune to one, or type a free channel's frequency.";
/** The free channel's label (lora.FREE_LABEL), written in lower case among the formats. */
const FREE_LABEL = 'Free';

/** Meshtastic's nodes' group (lora.MESHTASTIC). */
const MESHTASTIC = 'meshtastic';
/** LoRaWAN's devices' group (lora.LORAWAN). */
const LORAWAN = 'lorawan';

/** The table's columns, those that the whole window adds and those that one view keeps. */
const COLUMNS = ['name', 'what', 'mhz', 'sf', 'snr', 'latest'];
const FULL_COLUMNS = ['name', 'what', 'mhz', 'sf', 'snr', 'frames', 'latest'];
const ONE_VIEW_COLUMNS = ['name', 'what', 'snr'];

/**
 * The table's columns.
 * @param {boolean} full     the pane over the whole window
 * @param {boolean} oneView  one view at a time, a phone's
 * @returns {string[]}
 */
export function loraColumns(full, oneView) {
  return oneView ? ONE_VIEW_COLUMNS : full ? FULL_COLUMNS : COLUMNS;
}

/**
 * The line under the head while the plugin runs or waits: its channels
 * within the span, each format's together, those left out counted, in
 * amber, with the sample rate that they need where the receiver's is too
 * low, or what to do while none is decoded; while it holds the receiver,
 * how many of the channels that it was reserved for lie beyond its span,
 * where it takes no rate that holds them all; null while it is stopped,
 * reads a recording or has no channel at all, which its state says.
 * @param {PluginState | undefined} state
 * @param {{centreHz: number, rateHz: number} | null} capture  the receiver shown's span
 * @param {boolean} holds  it holds that receiver
 * @returns {{text: string, warn: boolean} | null}
 */
export function channelsLine(state, capture, holds) {
  if (!state || (state.state !== 'running' && state.state !== 'waiting') || state.recording || !capture) return null;
  if (!state.channels?.length) return null;
  const spanned = state.channels.filter((channel) => inSpan(channel, capture));
  if (!spanned.length) return { text: NONE_WITHIN, warn: true };
  const within = channelsWithin(spanned, capture);
  const slow = spanned.filter((channel) => !within.includes(channel)).map((channel) => channel.rateHz);
  if (!within.length) {
    return { text: `Its channels in the span need a sample rate of ${rateText(Math.min(...slow))} at least.`,
      warn: true };
  }
  const decoded = firstDecoded(within);
  /** @type {Map<string, string[]>} */
  const byLabel = new Map();
  for (const channel of decoded) {
    const label = channel.label === FREE_LABEL ? 'free' : channel.label ?? '';
    byLabel.set(label, [...byLabel.get(label) ?? [], formatFrequency(channel.frequencyHz)]);
  }
  const listed = [...byLabel].map(([label, places]) => `${label} ${places.join(', ')}`.trim()).join(' · ');
  const reserved = holds ? state.reservation : null;
  const wanted = reserved ? reserved.frequenciesHz.length : 0;
  const beyond = reserved ? reserved.frequenciesHz.filter((hz) => !spanned.some((one) => one.frequencyHz === hz)).length : 0;
  const left = reserved && beyond
    ? ` · ${beyond} of its ${wanted} at ${reserved.label} lie${beyond === 1 ? 's' : ''} beyond this receiver's span` : '';
  if (decoded.length < spanned.length) {
    const faster = slow.length
      ? ` · ${slow.length} need${slow.length === 1 ? 's' : ''} ${rateText(Math.max(...slow))}` : '';
    return { text: `${decoded.length} of the ${spanned.length} channels in the span `
      + `${decoded.length === 1 ? 'is' : 'are'} decoded: ${listed}${faster}${left}`, warn: true };
  }
  return { text: `${spanned.length} channel${spanned.length === 1 ? '' : 's'}: ${listed}${left}`, warn: beyond > 0 };
}

/**
 * What an entity is: an APRS station's symbol, a Meshtastic node's number
 * beside its name, or that nothing that it sent was read, or that all of it
 * came through the internet (its `heard` field), a LoRaWAN device's
 * address likewise, or that it asked to join, or a raw frame's settings.
 * @param {Record<string, unknown>} fields
 * @returns {string}
 */
function whatOf(fields) {
  if (typeof fields.sync_word === 'string') return `SF ${fields.spreading_factor}, ${fields.bandwidth}`;
  if (fields[GROUP_FIELD] === MESHTASTIC) {
    if (fields.encrypted === true) return 'encrypted';
    return typeof fields.heard === 'string' ? fields.heard : fields.name ? String(fields.address) : '';
  }
  if (fields[GROUP_FIELD] === LORAWAN) {
    if (typeof fields.counter !== 'number') return 'join request';     // nothing but its join heard
    return fields.encrypted === true ? 'encrypted' : String(fields.address);
  }
  const said = [fields.symbol, fields.kind].find((value) => typeof value === 'string' && value);
  return typeof said === 'string' ? said : '';
}

/**
 * The latest that an entity said, in one short text: how it moves and its
 * altitude, or else its comment, its status, its battery, its weather or its
 * altitude; the channel of a Meshtastic node that says none; a LoRaWAN
 * device's latest port and size; a raw frame's sync word and size.
 * @param {Record<string, unknown>} fields
 * @param {Units} units
 * @returns {string}
 */
function latestOf(fields, units) {
  if (typeof fields.sync_word === 'string') {
    return `sync word ${fields.sync_word}, ${fields.size_bytes} byte${fields.size_bytes === 1 ? '' : 's'}`;
  }
  if (fields[GROUP_FIELD] === LORAWAN) {
    if (typeof fields.size_bytes !== 'number') return '';
    const port = typeof fields.port === 'number' ? `port ${fields.port}, ` : '';
    return `${port}${fields.size_bytes} byte${fields.size_bytes === 1 ? '' : 's'}`;
  }
  /** @param {string[]} keys */
  const values = (keys) => keys.filter((key) => typeof fields[key] === 'number')
    .map((key) => cellText(key, fields[key], units)).join(', ');
  if (typeof fields.speed_km_h === 'number' && fields.speed_km_h > 0) return values(['speed_km_h', 'altitude_m']);
  const text = [fields.comment, fields.status].find((value) => typeof value === 'string' && value);
  return typeof text === 'string' ? text
    : (typeof fields.battery === 'string' ? `battery ${fields.battery}` : '')
      || values(['temperature_c', 'humidity_pct']) || values(['altitude_m'])
      || (fields[GROUP_FIELD] === MESHTASTIC ? `channel ${fields.channel}` : '');
}

/**
 * An entity as the table shows it, its cells sorted as they read, the
 * frequency and the figures by their value.
 * @param {PluginEntity} entity
 * @param {Units} [units]
 * @returns {PluginEntity}
 */
export function loraRow(entity, units = DEFAULT_UNITS) {
  const { fields } = entity;
  const raw = typeof fields.sync_word === 'string';
  /** @type {Record<string, unknown>} */
  const row = {
    name: raw ? `${formatFrequency(Number(fields.frequency_hz))} MHz` : entityName(entity), what: whatOf(fields),
    mhz: fields.frequency_hz, sf: fields.spreading_factor,
    snr: typeof fields.snr_db === 'number' ? Math.round(fields.snr_db) : undefined,
    frames: fields.frames ?? fields.packets, latest: latestOf(fields, units), [GROUP_FIELD]: fields[GROUP_FIELD],
  };
  return { ...entity, fields: row };
}

/**
 * A cell of the table: its frequency in MHz without its unit, which its
 * heading gives, the others as every table's.
 * @param {string} key
 * @param {unknown} value
 * @returns {string}
 */
export function loraCell(key, value) {
  return key === 'mhz' && typeof value === 'number' ? formatFrequency(value) : cellText(key, value);
}

/**
 * An entity's card: its format, then all its fields.
 * @param {PluginEntity} entity
 * @param {{value: string, name: string}[]} groups  the plugin's, its formats
 * @param {number} nowS
 * @param {Units} [units]
 * @returns {{name: string, value: string}[]}
 */
export function loraDetails(entity, groups, nowS, units = DEFAULT_UNITS) {
  const format = groups.find((group) => group.value === entity.fields[GROUP_FIELD]);
  return [...(format ? [{ name: 'Format', value: format.name }] : []), ...cardDetails(entity, nowS, units)];
}

/**
 * What comes before a line of the journal: its format, and who sent it, an
 * APRS packet's source from its TNC2 line, a Meshtastic packet's or a
 * LoRaWAN frame's sender, or a raw frame's frequency.
 * @param {PluginMessage} message
 * @returns {{format: string, who: string}}
 */
export function lineHead(message) {
  const { format, frame, sender, frequency_hz: hz } = message.fields;
  const source = typeof frame === 'string' && frame.includes('>') ? frame.slice(0, frame.indexOf('>'))
    : typeof sender === 'string' ? sender : '';
  return { format: typeof format === 'string' ? format : '',
    who: source || (typeof hz === 'number' ? `${formatFrequency(hz)} MHz` : '') };
}

/**
 * The map's legend: the formats of the entities placed, in the table's
 * order, each in its colour.
 * @param {{value: string, name: string}[]} groups
 * @param {PluginEntity[]} entities
 * @returns {import('./ft8tab.js').LegendItem[]}
 */
export function formatLegend(groups, entities) {
  const placed = new Set(entities.filter(({ fields }) => typeof fields.latitude === 'number'
    && typeof fields.longitude === 'number').map(({ fields }) => fields[GROUP_FIELD]));
  return groups.filter((group) => placed.has(group.value) && Object.hasOwn(COLOURS, group.value))
    .map((group) => ({ kind: 'band', label: group.name, colour: colourOf(group.value), path: '' }));
}
