// @ts-check
/*
 * What ACARS's tab says beyond the other plugins' (docs/design/plugins.md,
 * ACARS's tab): the line under its head, the channels that it decodes and
 * those outside the span; its messages in the order that they were sent,
 * each with its aircraft, its type, what a report of a flight's times or of
 * its position says, what a controller or a pilot says and its text line for
 * line (`acarsLine`); its table, a row per aircraft, a report that its latest
 * message is in the same words (`acarsRow`); an aircraft's card, with its
 * flight's times and its latest position (`acarsDetails`); and what the map's
 * foot says of the one selected (`acarsFlight`). pane.js draws them.
 */

import { NAME_KEY_FIELD, cellText, decodedLine, listText } from './plugins.js';
import { DEFAULT_UNITS } from './units.js';

/** @typedef {import('./stream.js').PluginChannel} PluginChannel */
/** @typedef {import('./stream.js').PluginEntity} PluginEntity */
/** @typedef {import('./stream.js').PluginMessage} PluginMessage */
/** @typedef {import('./stream.js').PluginState} PluginState */
/** @typedef {import('./units.js').Units} Units */

/** ACARS's plugin's id. */
export const ACARS_ID = 'acars';
/** The link that a card names, the other being classic ACARS (acars.VDL2). */
const VDL2 = 'VDL Mode 2';
/** How far apart VDL Mode 2's channels lie, in hertz (acars.VDL2_STEP_HZ). */
const STEP_HZ = 25_000;
/** What stands in a text for a block that never came (acars.MISSING). */
const MISSING = '[part missing]';
/** The type of a ground station's own broadcast (acars.KINDS), which its sender's name says already. */
const STATION_KIND = 'Ground station';

/** What each report of a flight's times says, in a flight's order (acars.EVENTS). */
const REPORTS = { out: 'Left the gate', off: 'Took off', on: 'Landed', in: 'Reached the gate' };

/** What an aircraft's `report` says of a latest message that gives its position (acars.POSITION). */
const POSITION = 'position';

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
 * Channels as one says them, each frequency once, the lowest first, more
 * than two that follow each other by their ends: "131.525 and 136.850 to
 * 136.975 MHz" (acars._listed).
 * @param {PluginChannel[]} channels
 * @returns {string}
 */
function listed(channels) {
  /** @type {number[][]} */
  const runs = [];
  for (const hz of [...new Set(channels.map((channel) => channel.frequencyHz))].sort((one, other) => one - other)) {
    const run = runs[runs.length - 1];
    if (run && hz - run[run.length - 1] === STEP_HZ) run.push(hz);
    else runs.push([hz]);
  }
  return `${listText(runs.flatMap((run) => (run.length > 2
    ? [`${mhzText(run[0])} to ${mhzText(run[run.length - 1])}`] : run.map(mhzText))))} MHz`;
}

/**
 * The line under the head, its channels (plugins.js, `decodedLine`).
 * @param {PluginState | undefined} state
 * @param {{centreHz: number, rateHz: number} | null} capture  the receiver shown's span
 * @returns {{text: string, warn: boolean} | null}
 */
export function acarsChannelsLine(state, capture) {
  // The first of each link's, megahertz apart.
  /** @type {Map<string | null, string>} */
  const firsts = new Map();
  for (const { label, frequencyHz } of state?.channels ?? []) {
    if (!firsts.has(label)) firsts.set(label, mhzText(frequencyHz));
  }
  return decodedLine(state, capture, listed,
    `None of its channels within the span: tune near one, such as ${[...new Set(firsts.values())].join(' or ')} MHz.`);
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
 * @property {string} says  what a report of a flight's times or of its position says, "" for any other message
 * @property {{text: string, urgent: boolean}[]} phrases  what a controller or a pilot says, none for any other message;
 *   a call for help urgent
 * @property {string} answers  the words of the message that it answers, "" where none is known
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
 * A place, to four decimals, about ten metres: "45.6200, -34.3500".
 * @param {unknown} latitude
 * @param {unknown} longitude
 * @returns {string}
 */
const placeText = (latitude, longitude) => `${Number(latitude).toFixed(4)}, ${Number(longitude).toFixed(4)}`;

/**
 * A moment's time in UTC: "11:52:07 UTC", or "11:52 UTC".
 * @param {number} timeS
 * @param {boolean} [seconds]
 * @returns {string}
 */
const utcText = (timeS, seconds = true) =>
  `${new Date(timeS * 1000).toISOString().slice(11, seconds ? 19 : 16)} UTC`;

/**
 * An aircraft's next waypoint, and when it is to reach it, "" without one:
 * "46.5000, -40.0000 at 12:21 UTC".
 * @param {Record<string, unknown>} fields
 * @returns {string}
 */
function nextText(fields) {
  if (typeof fields.next_latitude !== 'number') return '';
  const at = typeof fields.next_s === 'number' ? ` at ${utcText(fields.next_s, false)}` : '';
  return placeText(fields.next_latitude, fields.next_longitude) + at;
}

/**
 * Where a position report puts the aircraft: "45.6200, -34.3500 · 37,000 ft
 * at 11:52:07 UTC", "Emergency" first for an emergency's.
 * @param {Record<string, unknown>} fields  a message's, or an aircraft's
 * @param {Units} units
 * @returns {string}
 */
function hereSays(fields, units) {
  if (typeof fields.latitude !== 'number') return '';
  const at = typeof fields.position_s === 'number' ? ` at ${utcText(fields.position_s)}` : '';
  return [fields.emergency === true ? 'Emergency' : '', placeText(fields.latitude, fields.longitude),
    cellText('altitude_ft', fields.altitude_ft, units) + at].filter(Boolean).join(' · ');
}

/**
 * What a position report says: where the aircraft is, then "next 46.5000,
 * -40.0000 at 12:21 UTC".
 * @param {Record<string, unknown>} fields  a message's
 * @param {Units} units
 * @returns {string}
 */
function positionSays(fields, units) {
  const next = nextText(fields);
  return [hereSays(fields, units), next && `next ${next}`].filter(Boolean).join(' · ');
}

/**
 * What an aircraft's latest message reports, "" for any other message: its
 * fields keep what its reports told before it.
 * @param {Record<string, unknown>} fields  an entity's
 * @param {Units} units
 * @returns {string}
 */
function latestReport(fields, units) {
  const { report } = fields;
  return report === POSITION ? hereSays(fields, units)
    : reportSays({ ...fields, event: report, event_time: fields[`${report}_time`] });
}

/**
 * What a controller or a pilot says in a message, or in an aircraft's
 * latest one, phrase by phrase (acars.SAYING).
 * @param {Record<string, unknown>} fields
 * @returns {string[]}
 */
const phrasesOf = ({ phrases }) => (Array.isArray(phrases) ? phrases.map(String) : []);

/**
 * @param {PluginMessage} message
 * @param {Record<string, string>} names  those that the user gave, by plugin and name's key
 * @param {Units} [units]
 * @returns {AcarsLine}
 */
export function acarsLine(message, names, units = DEFAULT_UNITS) {
  const { fields } = message;
  const { registration, [NAME_KEY_FIELD]: key } = fields;
  const aircraft = typeof registration === 'string' && registration !== '';
  const urgent = Array.isArray(fields.urgent) ? fields.urgent : [];
  return { timeS: receivedS(message, message.timeS), to: aircraft && fields.sender === 'ground',
    who: aircraft ? names[`${ACARS_ID}:${key}`] || registration : STATION_KIND,
    flight: typeof fields.flight === 'string' ? fields.flight : '',
    kind: !aircraft && fields.kind === STATION_KIND ? '' : String(fields.kind ?? ''),
    says: reportSays(fields) || positionSays(fields, units),
    phrases: phrasesOf(fields).map((text) => ({ text, urgent: urgent.includes(text) })),
    answers: String(fields.answers ?? ''), parts: missingParts(String(fields.text ?? '')) };
}

/**
 * An aircraft as the table shows it: its name, or its registration, and its
 * latest message on one line, its type first, then what it reports, what a
 * controller or a pilot says in it, or its text.
 * @param {PluginEntity} entity
 * @param {Units} [units]
 * @returns {PluginEntity}
 */
export function acarsRow(entity, units = DEFAULT_UNITS) {
  const { fields } = entity;
  const text = (latestReport(fields, units) || phrasesOf(fields).join(' / ') || String(fields.text ?? ''))
    .split(/\s+/).join(' ').trim();
  return { ...entity, lastS: receivedS(entity, entity.lastS), fields: { aircraft: fields.name || fields.registration,
    flight: fields.flight, messages: fields.messages, message: [fields.kind, text].filter(Boolean).join(': ') } };
}

/**
 * What an aircraft's reports told of its flight, its route and times, then
 * its latest position.
 * @param {Record<string, unknown>} fields  an entity's
 * @param {Units} units
 * @returns {{name: string, value: string}[]}
 */
function told(fields, units) {
  const details = [];
  if (fields.departure) details.push({ name: 'Route', value: route(fields) });
  for (const [event, name] of Object.entries(REPORTS)) {
    const time = fields[`${event}_time`];
    if (time) details.push({ name, value: String(time) });
  }
  if (typeof fields.latitude !== 'number') return details;
  if (fields.emergency === true) details.push({ name: 'Report', value: 'Emergency' });
  details.push({ name: 'Position', value: placeText(fields.latitude, fields.longitude) });
  if (typeof fields.position_s === 'number') details.push({ name: 'Reported at', value: utcText(fields.position_s) });
  for (const [key, name] of [['altitude_ft', 'Altitude'], ['speed_kt', 'Speed'], ['track_deg', 'Track']]) {
    if (typeof fields[key] === 'number') details.push({ name, value: cellText(key, fields[key], units) });
  }
  const next = nextText(fields);
  if (next) details.push({ name: 'Next point', value: next });
  return details;
}

/**
 * What the map's foot says of the aircraft selected, its next point on a
 * line of its own.
 * @param {PluginEntity} entity
 * @param {Units} [units]
 * @returns {{name: string, value: string, long?: boolean}[]}
 */
export const acarsFlight = ({ fields }, units = DEFAULT_UNITS) =>
  [{ name: 'Flight', value: String(fields.flight || '—') }, ...told(fields, units)]
    .map((detail) => (detail.name === 'Next point' ? { ...detail, long: true } : detail));

/**
 * An aircraft's card: its ICAO address, which VDL Mode 2 alone gives, what
 * is counted of it, what its reports told of its flight and its position,
 * and its latest message whole, once one came, what a controller or a pilot
 * says in it across the card.
 * @param {PluginEntity} entity
 * @param {Units} [units]
 * @returns {{name: string, value: string, long?: boolean, wide?: boolean}[]}
 */
export function acarsDetails(entity, units = DEFAULT_UNITS) {
  const { fields } = entity;
  const again = Number(fields.retransmissions);
  const details = [
    { name: 'Registration', value: String(fields.registration) },
    ...(fields.icao_address ? [{ name: 'ICAO address', value: String(fields.icao_address) }] : []),
    { name: 'Flight', value: String(fields.flight || '—') },
    { name: 'Messages', value: `${fields.messages}${again ? `, ${again} sent again` : ''}` },
    ...told(fields, units),
  ];
  if (fields.kind === undefined) return details;
  const says = phrasesOf(fields).join('\n'), answers = String(fields.answers ?? '');
  const kind = String(fields.kind), label = `Label ${fields.label}`;
  const channel = `${mhzText(Number(fields.frequency_hz))} MHz`;
  return [...details,
    { name: 'Latest', value: utcText(receivedS(entity, entity.lastS)) },
    { name: 'Sent by', value: fields.sender === 'ground' ? 'The ground' : 'The aircraft' },
    { name: 'Type', value: kind === label ? kind : `${kind} (${fields.label})` },
    fields.link === VDL2 ? { name: 'Received on', value: `${channel}, ${VDL2}`, wide: true }
      : { name: 'Received on', value: channel },
    ...(says ? [{ name: 'Says', value: says, wide: true }] : []),
    ...(answers ? [{ name: 'Answers', value: answers, wide: true }] : []),
    { name: 'Text', value: String(fields.text || 'Without a text'), long: true },
  ];
}
