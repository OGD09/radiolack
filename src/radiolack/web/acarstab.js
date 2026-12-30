// @ts-check
/*
 * What ACARS's tab says beyond the other plugins' (docs/design/plugins.md,
 * ACARS's tab): the line under its head, the channels that it decodes and
 * those outside the span; its messages in the order that they were sent,
 * each with its aircraft, its type, what a report of a flight's times says
 * and its text line for line (`acarsLine`); its table, a row per aircraft
 * (`acarsRow`); and an aircraft's card, with its flight's times
 * (`acarsDetails`). pane.js draws them.
 */

import { NAME_KEY_FIELD, decodedLine, listText } from './plugins.js';

/** @typedef {import('./stream.js').PluginChannel} PluginChannel */
/** @typedef {import('./stream.js').PluginEntity} PluginEntity */
/** @typedef {import('./stream.js').PluginMessage} PluginMessage */
/** @typedef {import('./stream.js').PluginState} PluginState */

/** ACARS's plugin's id. */
export const ACARS_ID = 'acars';
/** What stands in a text for a block that never came (acars.MISSING). */
const MISSING = '[part missing]';
/** The type of a ground station's own broadcast (acars.KINDS), which its sender's name says already. */
const STATION_KIND = 'Ground station';

/** What each report of a flight's times says, in a flight's order (acars.EVENTS). */
const REPORTS = { out: 'Left the gate', off: 'Took off', on: 'Landed', in: 'Reached the gate' };

/** The table's columns, and those that one view keeps, Seen before the message in both. */
const COLUMNS = ['aircraft', 'flight', 'messages', 'message'];
const ONE_VIEW_COLUMNS = ['aircraft', 'message'];

/**
 * The table's columns.
 * @param {boolean} oneView  one view at a time, a phone's
 * @returns {string[]}
 */
export const acarsColumns = (oneView) => (oneView ? ONE_VIEW_COLUMNS : COLUMNS);

/**
 * A channel in megahertz, to the kilohertz: "131.725".
 * @param {number} hz
 * @returns {string}
 */
export const mhzText = (hz) => (hz / 1e6).toFixed(3);

/**
 * Channels as one says them: "131.525 and 131.725 MHz".
 * @param {PluginChannel[]} channels
 * @returns {string}
 */
const listed = (channels) => `${listText(channels.map((channel) => mhzText(channel.frequencyHz)))} MHz`;

/**
 * The line under the head, its channels (plugins.js, `decodedLine`).
 * @param {PluginState | undefined} state
 * @param {{centreHz: number, rateHz: number} | null} capture  the receiver shown's span
 * @returns {{text: string, warn: boolean} | null}
 */
export function acarsChannelsLine(state, capture) {
  const first = mhzText(state?.channels?.[0]?.frequencyHz ?? 0);
  return decodedLine(state, capture, listed,
    `None of its channels within the span: tune near one, such as ${first} MHz.`);
}

/**
 * When a message's first block came, or, for an aircraft of which only a
 * message under way is known, when it was heard.
 * @param {{fields: Record<string, unknown>}} told
 * @param {number} otherwiseS
 * @returns {number}
 */
const receivedS = ({ fields }, otherwiseS) => (typeof fields.received_s === 'number' ? fields.received_s : otherwiseS);

/**
 * Messages in the order that they were sent, the latest first: one that
 * lacks a block is told minutes after those that followed it.
 * @param {PluginMessage[]} messages  the latest told first
 * @returns {PluginMessage[]}
 */
export const latestSent = (messages) =>
  [...messages].sort((one, other) => receivedS(other, other.timeS) - receivedS(one, one.timeS));

/**
 * A text in pieces, what never came apart from the rest.
 * @param {string} text
 * @returns {{text: string, missing: boolean}[]}
 */
export function missingParts(text) {
  return text.split(/(\[part missing\])/).filter(Boolean).map((part) => ({ text: part, missing: part === MISSING }));
}

/**
 * A message as the journal shows it.
 * @typedef {object} AcarsLine
 * @property {number} timeS  when it was sent
 * @property {boolean} to  sent to the aircraft, by the ground
 * @property {string} who  the aircraft, by the name that the user gave it, or a ground station
 * @property {string} flight  "" without one
 * @property {string} kind  its type in words, "" where `who` says it
 * @property {string} says  what a report of a flight's times says, "" for any other message
 * @property {{text: string, missing: boolean}[]} parts  its text, none for a message without one
 */

/**
 * A flight's route: "ZZAA to ZZBB".
 * @param {Record<string, unknown>} fields
 * @returns {string}
 */
const route = (fields) => `${fields.departure} to ${fields.destination}`;

/**
 * What a report of a flight's times says: "Took off at 12:14 · ZZAA to ZZBB".
 * @param {Record<string, unknown>} fields  a message's
 * @returns {string}
 */
function reportSays(fields) {
  const event = Object.entries(REPORTS).find(([name]) => name === fields.event);
  return event ? `${event[1]} at ${fields.event_time} · ${route(fields)}` : '';
}

/**
 * @param {PluginMessage} message
 * @param {Record<string, string>} names  those that the user gave, by plugin and name's key
 * @returns {AcarsLine}
 */
export function acarsLine(message, names) {
  const { fields } = message;
  const { registration, [NAME_KEY_FIELD]: key } = fields;
  const aircraft = typeof registration === 'string' && registration !== '';
  return { timeS: receivedS(message, message.timeS), to: aircraft && fields.sender === 'ground',
    who: aircraft ? names[`${ACARS_ID}:${key}`] || registration : STATION_KIND,
    flight: typeof fields.flight === 'string' ? fields.flight : '',
    kind: !aircraft && fields.kind === STATION_KIND ? '' : String(fields.kind ?? ''),
    says: reportSays(fields), parts: missingParts(String(fields.text ?? '')) };
}

/**
 * An aircraft as the table shows it: its name, or its registration, and its
 * latest message on one line, its type first.
 * @param {PluginEntity} entity
 * @returns {PluginEntity}
 */
export function acarsRow(entity) {
  const { fields } = entity;
  const text = String(fields.text ?? '').split(/\s+/).join(' ').trim();
  return { ...entity, lastS: receivedS(entity, entity.lastS), fields: { aircraft: fields.name || fields.registration,
    flight: fields.flight, messages: fields.messages, message: [fields.kind, text].filter(Boolean).join(': ') } };
}

/**
 * An aircraft's card: what is counted of it, its flight's route and times
 * that its reports told, and its latest message whole, once one came.
 * @param {PluginEntity} entity
 * @returns {{name: string, value: string, long?: boolean}[]}
 */
export function acarsDetails(entity) {
  const { fields } = entity;
  const again = Number(fields.retransmissions);
  const details = [
    { name: 'Registration', value: String(fields.registration) },
    { name: 'Flight', value: String(fields.flight || '—') },
    { name: 'Messages', value: `${fields.messages}${again ? `, ${again} sent again` : ''}` },
  ];
  if (fields.departure) details.push({ name: 'Route', value: route(fields) });
  for (const [event, name] of Object.entries(REPORTS)) {
    const time = fields[`${event}_time`];
    if (time) details.push({ name, value: String(time) });
  }
  if (fields.kind === undefined) return details;
  const at = new Date(receivedS(entity, entity.lastS) * 1000).toISOString().slice(11, 19);
  const kind = String(fields.kind), label = `Label ${fields.label}`;
  return [...details,
    { name: 'Latest', value: `${at} UTC` },
    { name: 'Sent by', value: fields.sender === 'ground' ? 'The ground' : 'The aircraft' },
    { name: 'Type', value: kind === label ? kind : `${kind} (${fields.label})` },
    { name: 'Received on', value: `${mhzText(Number(fields.frequency_hz))} MHz` },
    { name: 'Text', value: String(fields.text || 'Without a text'), long: true },
  ];
}
