/*
 * The plugins as the interface shows them (docs/design/plugins.md,
 * Interface): what Decode's lines say of each plugin and the receivers
 * that a decoder's switch offers, the results kept for the pane, the table's columns
 * and cells, the journal's lines, a setting's value as shown and as typed,
 * a frequency in MHz, the chip under the frequency and its card, the
 * entities that a map draws, the Save button of a plugin's journal
 * (docs/design/plugins.md, Saved journals), with its size and why it
 * stopped, and what the settings say of its local outputs, the port
 * typed for one and the frames to transmit that their programs sent, all
 * refused (docs/design/plugins.md, Local outputs). No DOM: pane.js draws
 * them.
 */

import { formatFrequency, parseFrequency } from './frequency.js';
import { shapeCopies } from './map.js';
import { DEFAULT_UNITS, fieldUnit, quantityText } from './units.js';

/**
 * A plugin's name as a possessive, wherever the interface writes one: "APRS's", "ADS-B's", "Satellites'".
 * @param {string} name
 * @returns {string}
 */
export function possessive(name) {
  return name.endsWith('s') ? `${name}'` : `${name}'s`;
}

/** @typedef {import('./stream.js').PluginEntry} PluginEntry */
/** @typedef {import('./stream.js').PluginSetting} PluginSetting */
/** @typedef {import('./stream.js').PluginState} PluginState */
/** @typedef {import('./stream.js').PluginsState} PluginsState */
/** @typedef {import('./stream.js').PluginChannel} PluginChannel */
/** @typedef {import('./stream.js').PluginEntity} PluginEntity */
/** @typedef {import('./stream.js').PluginMessage} PluginMessage */
/** @typedef {import('./stream.js').PluginResults} PluginResults */
/** @typedef {import('./stream.js').Radio} Radio */
/** @typedef {import('./stream.js').LocalOutput} LocalOutput */
/** @typedef {import('./stream.js').OutputState} OutputState */
/** @typedef {import('./stream.js').RecordingFile} RecordingFile */
/** @typedef {import('./stream.js').DecodedRecording} DecodedRecording */
/** @typedef {import('./units.js').Units} Units */

/** The messages a journal keeps, the engine's own limit unless a plugin sets another. */
export const JOURNAL_LIMIT = 1000;

/**
 * Whether a plugin has a tab: it runs, waits or stopped after an error.
 * @param {PluginState | undefined} state
 * @returns {boolean}
 */
export const isActive = (state) => state !== undefined && state.state !== 'off';

/**
 * The input a plugin takes: the one its settings choose, as the plugins
 * state says, or the hello's.
 * @param {PluginEntry} entry
 * @param {PluginState | undefined} state
 * @returns {string}
 */
export const takenInput = (entry, state) => state?.input ?? entry.input;

/**
 * The VFO's modes that a plugin decodes, in words: " in NFM", or nothing
 * for any mode.
 * @param {PluginEntry} entry
 * @returns {string}
 */
const inModes = (entry) => (entry.modes.length ? ` in ${entry.modes.join(' or ')}` : '');

/**
 * What a plugin decodes, for Decode's line and its tab's head: the whole
 * receiver, the VFO's audio, in the modes it decodes, or its channel of
 * the span, and where, when the plugins state says.
 * @param {PluginEntry} entry
 * @param {PluginState | undefined} state
 * @returns {string}
 */
export function inputText(entry, state) {
  const at = state && state.frequencyHz !== null ? formatFrequency(state.frequencyHz) : null;
  const input = takenInput(entry, state);
  if (input === 'receiver') return `A whole receiver${at === null ? '' : ` · ${at} MHz`}`;
  if (input === 'audio') return `The VFO's audio${inModes(entry)}`;
  if (input === 'channel') return at === null ? 'A channel of the span' : `The ${at} MHz channel of the span`;
  if (input === 'vfo') return "The VFO's channel";
  if (input === 'channels') return `${channelsText(entry, state)} within the span`;
  if (input === 'none') return 'Predictions, no samples';
  return 'Its own input';
}

/** The plugins of several channels whose settings give some too, not the band plan alone: LoRa and ACARS. */
const OWN_CHANNELS = ['lora', 'acars'];

/**
 * The channels that a plugin of several takes, for a sentence's start.
 * @param {PluginEntry} entry
 * @param {PluginState | undefined} state
 * @returns {string}
 */
function channelsText(entry, state) {
  return OWN_CHANNELS.includes(entry.id) ? 'Its channels' : `The band plan's ${channelLabels(state)}frequencies`;
}

/**
 * What a plugin that takes several channels knows them by, each once, in
 * their order, and a space after: "FT8 and WSPR ", or nothing while it
 * names none.
 * @param {PluginState | undefined} state
 * @returns {string}
 */
function channelLabels(state) {
  const labels = [...new Set((state?.channels ?? []).map((channel) => channel.label).filter(Boolean))];
  if (!labels.length) return '';
  return `${labels.length > 1 ? `${labels.slice(0, -1).join(', ')} and ${labels[labels.length - 1]}` : labels[0]} `;
}

/**
 * A plugin's state in words, for Decode's line and its tab's head, and the
 * kind of its dot: `off`, `ok` (running), `wait`, `error`, or `done`, a
 * recording decoded to its end, its results kept. A plugin that decodes a
 * recording says so, with the share read.
 * @param {PluginState | undefined} state
 * @param {number | null} radio  the receiver it runs on, null with one receiver
 * @param {boolean} holds        it holds that receiver
 * @returns {{text: string, kind: 'off' | 'ok' | 'wait' | 'error' | 'done'}}
 */
export function stateText(state, radio, holds) {
  if (!state || state.state === 'off') return { text: 'Off', kind: 'off' };
  const on = radio === null ? '' : ` on receiver ${radio}`;
  const reserved = holds ? ', reserved' : '';
  const recording = state.recording;
  if (recording && state.state === 'stopped' && recording.ended) return { text: 'Decoded to its end', kind: 'done' };
  if (recording && state.state === 'running') {
    return { text: `Decoding a recording${on} · ${Math.floor(recording.read * 100)}%`, kind: 'ok' };
  }
  if (state.state === 'running') return { text: `Running${on}${reserved}`, kind: 'ok' };
  if (state.state === 'waiting') return { text: `Waiting${on}${reserved}: ${state.why ?? ''}`, kind: 'wait' };
  return { text: `Stopped by an error${on}: ${state.why ?? ''}`, kind: 'error' };
}

/**
 * Where a plugin's own channel lies, for the reservation of one that
 * listens to the VFO, its channel or its audio: its planned frequency setting's value in MHz, or
 * "its frequency" while none is set.
 * @param {PluginEntry} entry
 * @param {PluginState | undefined} state
 * @returns {string}
 */
function channelAt(entry, state) {
  const setting = entry.settings.find((one) => one.type === 'number' && one.planned);
  const value = setting && state ? state.settings[setting.key] : undefined;
  return typeof value === 'number' && value > 0 ? `${formatFrequency(value)} MHz` : 'its frequency';
}

/**
 * Where a plugin may start, one choice per receiver, and what happens to
 * each: a decoder's switch shows them before anything changes, unless one
 * alone is open on the receiver shown. A plugin of a channel
 * that may reserve its receiver, the ISM sensors', has two per receiver:
 * its channel of the span as it is, then the receiver reserved.
 * @typedef {object} StartChoice
 * @property {number | null} radio  null with an engine of one receiver
 * @property {string} label         "Receiver 2 · RTL-SDR", or "This receiver"
 * @property {'reserve' | 'run' | null} action  null when it cannot start there
 * @property {string} text          what happens to the receiver, or why not
 */

/**
 * @param {PluginEntry} entry
 * @param {PluginState | undefined} state  the plugin on the receiver shown
 * @param {Radio[]} radios                 none with an engine of one receiver
 * @param {boolean} shownTunes            the receiver shown tunes, for an engine of one receiver
 * @param {PluginEntry[]} plugins          the hello's, for the names of plugins that hold a receiver
 * @param {(radio: Radio) => string} label how a receiver is named
 * @returns {StartChoice[]}
 */
export function startChoices(entry, state, radios, shownTunes, plugins, label) {
  const input = takenInput(entry, state);
  const at = state && state.frequencyHz !== null ? `${formatFrequency(state.frequencyHz)} MHz`
    : input === 'vfo' || input === 'audio' ? channelAt(entry, state) : 'its frequency';
  /**
   * The receiver reserved: refused while another plugin holds it.
   * @param {boolean} tunes  the receiver tunes, which the simulated band does not
   * @param {string | null} holder  the plugin that holds it
   * @returns {{action: 'reserve' | 'run' | null, text: string} | null}  null where it does not tune
   */
  const reserving = (tunes, holder) => {
    if (holder !== null) {
      const name = plugins.find((plugin) => plugin.id === holder)?.name ?? holder;
      return { action: null, text: `Reserved for ${name}: release it first.` };
    }
    if (!tunes) return null;
    const hop = state?.hop;
    if (hop) {
      // Its reservation follows the clock (FT8 and WSPR's band hopping), refused while its settings give none.
      return hop.reserveWhy ? { action: null, text: `${hop.reserveWhy[0].toUpperCase()}${hop.reserveWhy.slice(1)}.` }
        : { action: 'reserve', text: 'Reserved, following its band hopping.' };
    }
    const reservation = state?.reservation;
    if (reservation) {
      // It follows the band plan's frequencies (LoRa's), refused while its settings and the plan give none.
      if (reservation.why || !reservation.label) {
        const why = reservation.why ?? 'no channel to decode';
        return { action: null, text: `${why[0].toUpperCase()}${why.slice(1)}.` };
      }
      return { action: 'reserve', text: `Reserved and set to its channels at ${reservation.label}.` };
    }
    return { action: 'reserve', text: `Reserved and set to ${at}.` };
  };
  /**
   * @param {boolean} tunes  the receiver tunes, which the simulated band does not
   * @param {string | null} holder  the plugin that holds it
   * @param {boolean} runs  this plugin runs or waits there already
   * @returns {{action: 'reserve' | 'run' | null, text: string}}
   */
  const what = (tunes, holder, runs) => {
    if (runs) return { action: null, text: 'It runs there already.' };
    if (input === 'receiver' && entry.reserves) {
      return reserving(tunes, holder) ?? { action: 'run', text: `Decodes its span, waiting while ${at} lies outside.` };
    }
    if (input === 'receiver') return { action: 'run', text: 'Decodes its span as it is.' };
    if (input === 'audio') {
      return { action: 'run', text: `Decodes its VFO's audio${inModes(entry)}, wherever the VFO is.` };
    }
    if (input === 'channel') {
      return { action: 'run', text: `Decodes the channel at ${at}, waiting while it lies outside the span.` };
    }
    if (input === 'vfo') return { action: 'run', text: "Decodes the VFO's channel, wherever the VFO is, in any mode." };
    if (input === 'channels') {
      const text = channelsText(entry, state);
      return { action: 'run', text: `Decodes ${text[0].toLowerCase()}${text.slice(1)} within the span, `
        + 'waiting while none lies there.' };
    }
    return { action: 'run', text: 'Decodes its input.' };
  };
  /**
   * A receiver's choices: what `what` says, then, for a channel that may be reserved, the reservation.
   * @param {number | null} radio
   * @param {string} name
   * @param {boolean} tunes
   * @param {string | null} holder
   * @param {boolean} runs
   * @returns {StartChoice[]}
   */
  const on = (radio, name, tunes, holder, runs) => {
    const first = { radio, label: name, ...what(tunes, holder, runs) };
    // Listening to the VFO, the reservation tunes for its channel, which it then takes (the pagers'), or its
    // channels (FT8 and WSPR's).
    const own = input === 'channel' || input === 'channels'
      || ((input === 'vfo' || input === 'audio') && (entry.inputs.includes('channel') || entry.inputs.includes('channels')));
    if (!own || !entry.reserves || runs) {
      return [first];
    }
    // The simulated band does not tune: its choice says so rather than leave the reservation out unexplained.
    const reserved = reserving(tunes, holder) ?? { action: null, text: 'This receiver does not tune.' };
    return [first, { radio, label: `${name}, reserved`, ...reserved }];
  };
  if (!radios.length) return on(null, 'This receiver', shownTunes, null, isActive(state));
  return radios.flatMap((radio) => on(radio.id, label(radio), radio.kind !== 'synthetic', radio.reserved,
    radio.plugins.includes(entry.id)));
}

/** What the channels that a plugin of several decodes at once may cost together (core.MAX_DECODED). */
export const MAX_DECODED = 6;
/** The same as the lines under the heads say it. */
const AT_MOST = 'six at once at most';

/**
 * Samples as they come: a receiver's, or a recording's.
 * @typedef {object} Capture
 * @property {number} centreHz
 * @property {number} rateHz
 */

/**
 * Whether a channel lies within the samples' span, whole, whatever the
 * rate that it needs.
 * @param {PluginChannel} channel
 * @param {Capture} capture
 * @returns {boolean}
 */
export const inSpan = (channel, capture) =>
  Math.abs(channel.frequencyHz - capture.centreHz) + channel.widthHz / 2 <= capture.rateHz / 2;

/**
 * Those of a plugin's channels that samples give, as the engine takes them
 * (plugins/core.py, channel_waits): each within their span, whole, and
 * needing no more samples than come.
 * @param {PluginChannel[]} channels
 * @param {Capture | null} capture  null without a receiver
 * @returns {PluginChannel[]}
 */
export function channelsWithin(channels, capture) {
  if (!capture) return [];
  return channels.filter((channel) => capture.rateHz >= channel.rateHz && inSpan(channel, capture));
}

/**
 * Those of the channels within the span that are decoded at once: each in
 * turn while its cost still fits within `MAX_DECODED`, as the engine's
 * (plugins/core.py, first_decoded).
 * @param {PluginChannel[]} within
 * @returns {PluginChannel[]}
 */
export function firstDecoded(within) {
  const decoded = [];
  let room = MAX_DECODED;
  for (const channel of within) {
    if (channel.cost > room) continue;
    decoded.push(channel);
    room -= channel.cost;
  }
  return decoded;
}

/**
 * The line under the head of a plugin of several channels while it runs or
 * waits, NAVTEX's and ACARS's: the frequencies decoded, those of the span
 * left out, in amber, as it holds more than are decoded at once, then those
 * outside it, or, in amber, that it holds none; null while it is stopped,
 * reads a recording or has no frequency at all, which its state says.
 * @param {PluginState | undefined} state
 * @param {Capture | null} capture  the receiver shown's span
 * @param {(channels: PluginChannel[]) => string} listed  the frequencies as one says them, with their unit
 * @param {string} none  what it says while none lies within the span
 * @returns {{text: string, warn: boolean} | null}
 */
export function decodedLine(state, capture, listed, none) {
  if (!state || (state.state !== 'running' && state.state !== 'waiting') || state.recording || !capture) return null;
  if (!state.channels?.length) return null;
  const within = channelsWithin(state.channels, capture);
  const decoded = firstDecoded(within);
  if (!decoded.length) return { text: none, warn: true };
  const left = within.filter((channel) => !decoded.includes(channel));
  const outside = state.channels.filter((channel) => !within.includes(channel));
  return { text: [`${listed(decoded)} decoded`, left.length ? `${listed(left)} left out, ${AT_MOST}` : '',
    outside.length ? `${listed(outside)} outside the span` : ''].filter(Boolean).join(' · '), warn: left.length > 0 };
}

/**
 * Texts as one says them: "518, 490 and 4209.5".
 * @param {string[]} texts
 * @returns {string}
 */
export function listText(texts) {
  const last = texts[texts.length - 1];
  return texts.length > 1 ? `${texts.slice(0, -1).join(', ')} and ${last}` : last ?? '';
}

/**
 * The input that a plugin takes on an I/Q recording, as the engine gives
 * it (plugins.md, Inputs): the receiver's samples, its channel or its
 * several channels, as its settings choose, or its channel or channels for
 * one whose settings choose the VFO's channel or audio and that has them;
 * null for one that decodes no recording, which takes the VFO's audio alone
 * or no samples.
 * @param {PluginEntry} entry
 * @param {PluginState | undefined} state
 * @returns {'receiver' | 'channel' | 'channels' | null}
 */
export function recordingInput(entry, state) {
  const input = takenInput(entry, state);
  if (input === 'receiver' || input === 'channel' || input === 'channels') return input;
  return entry.inputs.includes('channel') ? 'channel' : entry.inputs.includes('channels') ? 'channels' : null;
}

/**
 * Where a plugin decodes on a recording: where the plugins state says, or,
 * for one that listens to the VFO, its planned frequency setting's value;
 * null while neither gives one.
 * @param {PluginEntry} entry
 * @param {PluginState | undefined} state
 * @returns {number | null}
 */
function recordingFrequency(entry, state) {
  if (state && state.frequencyHz !== null) return state.frequencyHz;
  const setting = entry.settings.find((one) => one.type === 'number' && one.planned);
  const value = setting && state ? state.settings[setting.key] : undefined;
  return typeof value === 'number' && value > 0 ? value : null;
}

/**
 * The I/Q recordings of the folder that a plugin may decode (plugins.md,
 * Where decoding a recording stands): those whose centre and rate, which
 * their name gives, hold its channel, one of its several channels, or the
 * frequency of the receiver that it reserves, newest first as the list
 * gives them, and how many other I/Q recordings the list holds; every one
 * for a plugin of several channels that listens to the VFO, whose channels
 * the plugins state does not give then. The engine checks again, every
 * stretch of the recording included, and says why it refuses one.
 * @typedef {object} RecordingsHeld
 * @property {RecordingFile[]} files
 * @property {number} others
 * @property {number | null} frequencyHz  where it decodes, which the list's heading names; null where it is not set,
 *   for a plugin of several channels or for one that decodes any span
 */

/**
 * @param {PluginEntry} entry
 * @param {PluginState | undefined} state
 * @param {RecordingFile[]} files  the recordings list's
 * @returns {RecordingsHeld | null}  null for a plugin that decodes no recording
 */
export function recordingsHeld(entry, state, files) {
  const input = recordingInput(entry, state);
  if (input === null) return null;
  const at = input !== 'channels' && (input === 'channel' || entry.reserves) ? recordingFrequency(entry, state) : null;
  // The channel's width and rate, or the several channels, which the plugins state gives while the plugin takes them.
  const channel = state?.input === 'channel' ? state.channel : null;
  const channels = state?.input === 'channels' ? state.channels : null;
  /** @param {number} centre @param {number} rate */
  const holds = (centre, rate) => {
    if (input === 'channels') {
      return channels === null || channelsWithin(channels, { centreHz: centre, rateHz: rate }).length > 0;
    }
    if (input === 'channel') {
      if (at === null) return false;
      const width = channel ? channel.widthHz : 0;
      return (!channel || rate >= channel.rateHz) && Math.abs(at - centre) + width / 2 <= rate / 2;
    }
    if (!entry.reserves) return true;
    return at !== null && Math.abs(at - centre) <= rate / 2;
  };
  const iq = files.filter((file) => file.kind === 'iq' && !file.running);
  const held = iq.filter((file) => file.frequencyHz !== null && file.rateHz !== null
    && holds(file.frequencyHz, file.rateHz));
  return { files: held, others: iq.length - held.length, frequencyHz: at };
}

/** An I/Q recording's name, as the engine writes it: its start in UTC, its centre, its rate and its count. */
const IQ_NAME = /^(\d{4})-(\d\d)-(\d\d)_(\d\d)-(\d\d)-(\d\d)Z_(\d{1,5}\.\d{6})MHz_(\d{1,3}\.\d{6})MSps(?:-[1-9]\d{0,2})?\.sigmf-data$/;

/**
 * What an I/Q recording's name tells: its start, in Unix time, its centre
 * and its rate; null for a name that the engine does not write.
 * @param {string} name
 * @returns {{startedS: number, frequencyHz: number, rateHz: number} | null}
 */
export function recordingNamed(name) {
  const match = IQ_NAME.exec(name);
  if (!match) return null;
  const [year, month, day, hour, minute, second] = match.slice(1, 7).map(Number);
  return { startedS: Date.UTC(year, month - 1, day, hour, minute, second) / 1000,
    frequencyHz: Math.round(Number(match[7]) * 1e6), rateHz: Math.round(Number(match[8]) * 1e6) };
}

/**
 * A sample rate in words: "2.400 MS/s", or "24 kS/s" below one.
 * @param {number} hz
 * @returns {string}
 */
export function rateText(hz) {
  return hz >= 1e6 ? `${(hz / 1e6).toFixed(3)} MS/s` : `${Number((hz / 1e3).toFixed(1))} kS/s`;
}

/** @param {number} n */
const two = (n) => String(n).padStart(2, '0');

/**
 * A time in this computer's zone, as the Record menu writes a recording's
 * start: "2026-12-19 14:03".
 * @param {number} seconds  Unix time
 * @returns {string}
 */
function dateText(seconds) {
  const d = new Date(seconds * 1000);
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}`;
}

/**
 * A length in seconds as m:ss, or h:mm:ss from an hour on, as the Record menu writes it.
 * @param {number} seconds
 * @returns {string}
 */
function lengthText(seconds) {
  const s = Math.floor(seconds), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h ? `${h}:${two(m)}:${two(s % 60)}` : `${m}:${two(s % 60)}`;
}

/**
 * An I/Q recording's row among those that a plugin may decode: its start,
 * then its centre, rate, length and size, those it knows.
 * @param {RecordingFile} file
 * @returns {{when: string, what: string}}
 */
export function recordingRow(file) {
  const what = [file.frequencyHz === null ? null : `${formatFrequency(file.frequencyHz)} MHz`,
    file.rateHz === null ? null : rateText(file.rateHz),
    file.seconds === null ? null : lengthText(file.seconds),
    file.bytes === null ? null : bytesText(file.bytes)].filter(Boolean).join(' · ');
  return { when: dateText(file.startedS), what };
}

/**
 * What a tab's head says of the recording that its plugin decodes: the
 * recording, by its start, centre and rate, which its name gives, and how
 * far it was read, "17 of 44 s".
 * @param {DecodedRecording} recording
 * @returns {{what: string, read: string}}
 */
export function decodedText(recording) {
  const named = recordingNamed(recording.name);
  const what = named ? `Recording of ${dateText(named.startedS)} · ${formatFrequency(named.frequencyHz)} MHz · `
    + `${rateText(named.rateHz)}` : `Recording ${recording.name}`;
  const total = Math.round(recording.seconds);
  const read = recording.ended ? total : Math.min(total, Math.floor(recording.read * recording.seconds));
  return { what, read: `${read} of ${total} s` };
}

/**
 * The clock of a plugin's results: the wall clock, or, while it decodes a
 * recording, the time of the latest entity or message that it gave, on
 * which its entities' Seen and its map's tracks are counted.
 * @param {KeptResults | undefined} kept
 * @param {boolean} recorded  it decodes a recording
 * @param {number} wallS      the wall clock, in Unix time
 * @returns {number}
 */
export function resultsClock(kept, recorded, wallS) {
  if (!recorded || !kept) return wallS;
  let latest = -Infinity;
  for (const entity of kept.entities) latest = Math.max(latest, entity.lastS);
  for (const message of kept.messages) latest = Math.max(latest, message.timeS);
  return Number.isFinite(latest) ? latest : wallS;
}

/**
 * A tab for a plugin that runs on another receiver than the one shown:
 * a press shows that receiver and the plugin's tab, as Decode's Show does.
 * @typedef {object} ElsewhereTab
 * @property {string} id      the plugin's
 * @property {number} radio   the receiver that runs it
 * @property {string} name    the plugin's
 * @property {string} where   the receiver, as `label` names it
 */

/**
 * The plugins that run on the other receivers, from the radios' list, in
 * the receivers' order and then the hello's, beside the tabs of the
 * receiver shown (plugins.md, Where the other receivers' tabs stand).
 * @param {Radio[]} radios                 none with an engine of one receiver
 * @param {number | null} shown            the receiver shown
 * @param {PluginEntry[]} plugins          the hello's
 * @param {(radio: Radio) => string} label how a receiver is named
 * @returns {ElsewhereTab[]}
 */
export function elsewhereTabs(radios, shown, plugins, label) {
  return radios.filter((radio) => radio.id !== shown).flatMap((radio) => plugins
    .filter((entry) => radio.plugins.includes(entry.id))
    .map((entry) => ({ id: entry.id, radio: radio.id, name: entry.name, where: label(radio) })));
}

/**
 * A pane's tab's key: the receiver that runs the plugin, or none with an
 * engine of one receiver, and the plugin.
 * @param {number | null} radio
 * @param {string} id
 * @returns {string}
 */
export function tabKey(radio, id) {
  return `${radio === null ? '' : radio}:${id}`;
}

/**
 * The tabs that run, by key, from the radios' list, in the receivers' order
 * and then the hello's, or the plugins that run on the one receiver.
 * @param {Radio[] | null} radios  null with an engine of one receiver
 * @param {string[]} active        the plugins that run on the receiver shown, in the hello's order
 * @param {PluginEntry[]} plugins  the hello's
 * @returns {string[]}
 */
export function runningTabs(radios, active, plugins) {
  if (!radios) return active.map((id) => tabKey(null, id));
  return radios.flatMap((radio) => plugins.filter((entry) => radio.plugins.includes(entry.id))
    .map((entry) => tabKey(radio.id, entry.id)));
}

/**
 * The tabs' order, kept as a browser keeps its own (plugins.md, Where the
 * tabs' order stands): the tabs that still run in their place, whichever is
 * shown, those that stopped gone and those that started at the end, in
 * `running`'s order.
 * @param {string[]} kept     the order so far
 * @param {string[]} running  the tabs that run now
 * @returns {string[]}
 */
export function tabOrder(kept, running) {
  const now = new Set(running);
  const old = new Set(kept);
  return kept.filter((key) => now.has(key)).concat(running.filter((key) => !old.has(key)));
}

/**
 * The tab that a Stop shows in place of the one it stops: the next, or the
 * one before for the last, or none for the only one.
 * @param {string[]} tabs  the tabs as drawn
 * @param {string} key     the tab stopped
 * @returns {string | null}
 */
export function nextTab(tabs, key) {
  const at = tabs.indexOf(key);
  if (at < 0) return null;
  return tabs[at + 1] ?? tabs[at - 1] ?? null;
}

/**
 * The results the interface keeps of each plugin, by its id.
 * @typedef {object} KeptResults
 * @property {PluginEntity[]} entities
 * @property {PluginMessage[]} messages  oldest first
 * @property {import('./stream.js').PluginImage[]} images  newest first, for a plugin that gives images
 * @property {{count: number, of: number} | null} dropped  the messages that their own check made it drop
 */

/**
 * Keep a plugin's results: those that `reset` replace what was kept, the
 * others bring every entity and the messages since; the journal keeps its
 * latest `JOURNAL_LIMIT`.
 * @param {Map<string, KeptResults>} kept
 * @param {PluginResults} results
 * @returns {KeptResults}
 */
export function keepResults(kept, results) {
  const before = results.reset ? undefined : kept.get(results.id);
  const messages = (before ? before.messages.concat(results.messages) : results.messages.slice()).slice(-JOURNAL_LIMIT);
  const now = { entities: results.entities.slice(), messages, images: results.images ? results.images.slice() : [],
    dropped: results.dropped };
  kept.set(results.id, now);
  return now;
}

/**
 * The line under the pagers' head (plugins.md, FLEX in Pagers): the FLEX
 * messages dropped because their own check failed, of those checked since
 * the plugin started, in amber beyond half, as when Radiolack misreads
 * the check of a network's messages; null while none was dropped.
 * @param {KeptResults | undefined} kept
 * @returns {{text: string, warn: boolean} | null}
 */
export function droppedLine(kept) {
  if (!kept?.dropped?.count) return null;
  const { count, of } = kept.dropped;
  return { text: `FLEX: ${count} of ${of} message${of === 1 ? '' : 's'} dropped, ${count === 1 ? 'its' : 'their'} `
    + 'check failed', warn: count * 2 > of };
}

/**
 * How many results a plugin's tab counts: its images for a plugin that
 * gives images, its entities, or its messages for a plugin whose only
 * view is the journal.
 * @param {PluginEntry} entry
 * @param {KeptResults | undefined} kept
 * @returns {number}
 */
export function resultsCount(entry, kept) {
  if (!kept) return 0;
  if (entry.views.includes('images')) return kept.images.length;
  return entry.views.includes('table') || !entry.views.includes('journal') ? kept.entities.length
    : kept.messages.length;
}

/**
 * The units that a field's key ends with, and how its values read, apart
 * from those that the interface converts to the units chosen (units.js).
 */
const UNITS = [
  // AIS's rate of turn, before the minutes and degrees that it ends with, and a ship's sizes, never converted.
  ['_deg_min', '°/min'], ['_metres', ' m'],
  // The meters' (the ISM sensors' plugin), the longer ends before those that they end with.
  ['_m3_min', ' m³/min'], ['_m3_h', ' m³/h'], ['_kg_h', ' kg/h'], ['_j_h', ' J/h'], ['_l_s', ' l/s'],
  // AIS's regional broadcasts: a water flow and an aid to navigation's voltages.
  ['_m3_s', ' m³/s'], ['_volts', ' V'],
  // FT8 and WSPR's beacons' power, before the decibels that it ends like.
  ['_dbm', ' dBm'],
  ['_kwh', ' kWh'], ['_mj', ' MJ'], ['_m3', ' m³'], ['_kg', ' kg'], ['_min', ' min'],
  ['_deg', '°'], ['_dbfs', ' dBFS'], ['_db', ' dB'], ['_hz', ' MHz'], ['_c', ' °C'], ['_pct', '%'], ['_s', ' s'],
  ['_mm', ' mm'], ['_hpa', ' hPa'], ['_w_m2', ' W/m²'], ['_ppt', ' ‰'], ['_cm', ' cm'], ['_hp', ' hp'],
  ['_tonnes', ' t'], ['_sm', ' S/m'], ['_dbar', ' dbar'],
  ['_w', ' W'], ['_k', ' K'], ['_h', ' h'], ['_d', ' d'],
];

/** Names that the words of a key do not give. */
const NAMES = /** @type {Record<string, string>} */ ({
  callsign: 'Call sign', level: 'Signal', mhz: 'MHz', khz: 'kHz', mic_e: 'Mic-E', rain_midnight: 'Rain since midnight', snr: 'SNR',
  tri_state: 'Tri-state', uv_index: 'UV index', hca: 'HCA units', date_time: 'Date and time',
  start_date_time: 'Start date and time',
  mmsi: 'MMSI', mothership_mmsi: 'Mothership MMSI', imo: 'IMO', eta: 'ETA', utc: 'UTC', ship_type: 'Type', aton_type: 'Type', turn: 'Rate of turn',
  ais_channel: 'Channel', sea_state: 'Sea state (Beaufort)', current_speed: 'Surface current speed',
  current_direction: 'Surface current direction', lloyds_type: "Lloyd's ship type", vhf_channel: 'VHF working channel',
  equipment_operational: 'Equipment working', equipment_not_operational: 'Equipment out of order',
  start_utc: 'Start (UTC)', sender_class: 'Sent by',
  eni: 'ENI', un_country: 'UN country', gauge_id: 'Gauge ID', measured_utc: 'Measured (UTC)',
  signal_impact: 'Direction of impact', barge_list: 'Barges by ENI', notice_action: 'Action',
  supply: 'Supply voltage', analogue_1: 'Analogue input 1', analogue_2: 'Analogue input 2',
  racon: 'RACON', sf: 'SF', aton_health: 'Health', inputs_on: 'Digital inputs on',
  waterway_vessels: 'Vessels', locode_place: 'UN/LOCODE place', vessels_waiting_up: 'Vessels waiting upbound',
  waiting_up: 'Wait upbound', vessels_waiting_down: 'Vessels waiting downbound', waiting_down: 'Wait downbound',
  lockage: 'Average lockage time', upper_pool_change: 'Upper pool, change over 24 h',
  lower_pool_change: 'Lower pool, change over 24 h', conditions: 'Weather',
  stoppage_from_utc: 'Stoppage from (UTC)', full_operation_utc: 'Full operation from (UTC)',
  waypoint_eta: 'Next waypoint ETA (UTC)',
});

/** Columns first and last whatever order the fields come in. */
const FIRST = ['callsign', 'name', 'address', 'model', 'identifier', 'channel'];
const LAST = ['frequency_hz', 'ais_channel', 'level_db', 'level_dbfs', 'frames', 'presses', 'packets', 'messages',
  // FT8 and WSPR's message, after Seen (`AFTER_SEEN`); the pagers' follows its address (`isLongText`).
  'message'];
/**
 * In a table of groups, the ISM sensors' and AIS's, whose entities of one
 * group give different fields: the values in this order after the first
 * columns, the others by name, then the battery, whatever entity came
 * first.
 */
const VALUES = ['temperature_c', 'humidity_pct', 'moisture_pct', 'pressure_kpa', 'wind_speed_km_h',
  'wind_gust_km_h', 'wind_direction_deg', 'rain_total_mm', 'uv_index', 'device', 'mode', 'encrypted', 'button',
  'tri_state', 'code',
  // AIS's stations (plugins.md, AIS's results).
  'mmsi', 'call_sign', 'imo', 'ship_type', 'aton_type', 'class', 'status', 'speed_kt', 'course_deg', 'heading_deg',
  'turn_deg_min', 'altitude_m', 'length_metres', 'beam_metres', 'draught_metres', 'mothership_mmsi', 'destination', 'eta', 'utc',
  'virtual', 'off_position',
  // An aid to navigation's monitoring data (the GLA's, DAC 235 and 250).
  'supply_volts', 'analogue_1_volts', 'analogue_2_volts', 'racon', 'light', 'aton_health', 'inputs_on',
  // A vessel's extended static data, a VTS target's and a traffic signal's, in IMO SN.1/Circ.289's order.
  'air_draught_metres', 'last_port', 'next_port', 'second_port', 'equipment_operational',
  'equipment_not_operational', 'ice_class', 'shaft_power_hp', 'vhf_channel', 'lloyds_type', 'gross_tonnage',
  'loading', 'heavy_fuel_oil', 'light_fuel_oil', 'diesel', 'bunker_tonnes', 'persons_on_board',
  'target_identifier', 'target_identifier_type', 'second', 'service', 'signal', 'next_shift', 'next_signal',
  // Inland AIS's (ES-RIS): a vessel's own, then a place on the waterway's, a bridge's, a signal station's.
  'eni', 'inland_type', 'dangerous_cargo_signal', 'speed_quality', 'course_quality', 'heading_quality',
  'crew_on_board', 'passengers_on_board', 'shipboard_personnel_on_board', 'convoy_formation', 'barges',
  'barge_list', 'un_country', 'fairway_section',
  'object_code', 'fairway_hectometre', 'gauge_id', 'bridge_clearance_metres', 'measured_utc', 'clearance_accuracy',
  'signal_form', 'orientation_deg', 'signal_impact', 'lights',
  // The Saint Lawrence Seaway's lock, then the US Coast Guard's waterways and locks.
  'lockage_order',
  'waterway', 'waterway_vessels', 'locode_place', 'lock_status', 'stoppage', 'locking_instructions',
  'vessels_waiting_up', 'waiting_up_min', 'vessels_waiting_down', 'waiting_down_min', 'lockage_min',
  'upper_pool_metres', 'upper_pool_change_metres', 'lower_pool_metres', 'lower_pool_change_metres', 'conditions',
  'stoppage_from_utc', 'full_operation_utc',
  // A dangerous cargo broadcast's raw codes (FI 25), as AIS-catcher reads them.
  'cargo_report_code', 'cargo_class_code', 'cargo_category_code', 'cargo_identifier_code', 'cargo_quantity',
  // An area notice's and a route's, then an environmental sensor site's own.
  'sender_class', 'notice_action', 'start_utc', 'duration_min', 'waypoints', 'waypoint_eta', 'text', 'sensor_owner',
  'sensor_altitude_metres',
  'data_timeout',
  // AIS's meteorological and hydrographic stations, in the circular's order, a ship's observation's own first.
  'location', 'present_weather', 'wind_speed_kt', 'wind_gust_kt', 'wind_from_deg', 'wind_gust_from_deg',
  'wind_averaging_min',
  'air_temperature_c', 'relative_humidity_pct', 'dew_point_c', 'pressure_hpa', 'pressure_tendency', 'visibility_nm',
  'visibility_beyond_range', 'water_level_metres', 'water_level_reference', 'water_level_trend', 'water_flow_m3_s',
  'current_speed_kt',
  'current_direction_deg',
  'current_2_speed_kt', 'current_2_direction_deg', 'current_2_depth_metres', 'current_3_speed_kt',
  'current_3_direction_deg', 'current_3_depth_metres', 'wave_height_metres', 'wave_period_s', 'wave_direction_deg',
  'swell_height_metres', 'swell_period_s', 'swell_direction_deg', 'sea_state', 'water_temperature_c',
  'precipitation', 'salinity_ppt', 'ice'];
/**
 * In a table without groups, ADS-B's, APRS's and the pagers': the values in this order
 * after the first columns, the others by name, whatever entity came first.
 */
const PLAIN_VALUES = ['category', 'kind', 'by', 'symbol', 'latitude', 'longitude',
  // ADS-B's aircraft.
  'altitude_ft', 'on_ground', 'speed_kt', 'speed_type', 'track_deg', 'heading_deg', 'vertical_rate_ft_min',
  // APRS's stations, objects and items, then their weather and telemetry.
  'altitude_m', 'speed_km_h', 'course_deg', 'mic_e', 'comment', 'status',
  'wind_direction_deg', 'wind_speed_km_h', 'wind_gust_km_h', 'temperature_c', 'rain_1h_mm', 'rain_24h_mm',
  'rain_midnight_mm', 'humidity_pct', 'pressure_hpa', 'luminosity_w_m2', 'telemetry', 'path',
  // The pagers' addresses (plugins.md, Where FLEX stands, pull request 4).
  'protocol', 'function', 'type', 'pages',
  // FT8 and WSPR's stations (plugins.md, Where FT8 and WSPR stands).
  'mode', 'band', 'dial_hz', 'locator', 'distance_km', 'bearing_deg', 'snr_db', 'power_dbm', 'decodes'];
const BATTERY = 'battery';
/** The columns that come after Seen where they are the last of a table's keys: FT8 and WSPR's message. */
const AFTER_SEEN = ['message'];

/**
 * Where a table's Seen column goes among its keys: before the last where
 * `AFTER_SEEN` names it, else after them all.
 * @param {string[]} keys  the table's columns, in their order
 * @returns {number}
 */
export function seenAt(keys) {
  return AFTER_SEEN.includes(keys[keys.length - 1]) ? keys.length - 1 : keys.length;
}

/**
 * Whether a field is a text that may be long, among an entity's or a
 * table's keys: the pagers' message, sent to an address, NAVTEX's, from a
 * station, or ACARS's, an aircraft's. The table shows it on one line, cut to the place that the other
 * columns leave, and the entity's card whole.
 * @param {string} key
 * @param {string[]} keys
 * @returns {boolean}
 */
export function isLongText(key, keys) {
  return key === 'message' && ['address', 'station', 'aircraft'].some((whose) => keys.includes(whose));
}
/**
 * Fields for the map alone, which the table leaves out: the shape and the
 * colour that draw an entity (shapes.js), whether it is drawn hollow, and
 * the outline drawn under it (map.js `shapeCopies`).
 */
const MAP_ONLY = ['shape', 'colour', 'outlined', 'geometry'];

/** The characters of an entity's name, the engine's ``devicenames.NAME_MAX``. */
export const NAME_MAX = 40;

/** The entities' field that keys the name the user gives them, the core's ``NAME_KEY_FIELD``: never a column. */
export const NAME_KEY_FIELD = 'name_key';
/**
 * The name that an entity sends, an AIS vessel's, which `namedEntities`
 * keeps here once the user's replaces it: its card's first line alone,
 * never a column of the table nor a line under the map.
 */
export const BROADCAST_NAME_FIELD = 'broadcast_name';
const LEFT_OUT = [...MAP_ONLY, NAME_KEY_FIELD, BROADCAST_NAME_FIELD];

/**
 * A field's unit, from its key's end, and the key without it.
 * @param {string} key
 * @returns {{base: string, unit: string}}
 */
function unitOf(key) {
  const converted = fieldUnit(key);
  if (converted) return { base: converted.base, unit: '' };
  for (const [end, unit] of UNITS) {
    if (key.endsWith(end) && key.length > end.length) return { base: key.slice(0, -end.length), unit };
  }
  return { base: key, unit: '' };
}

/**
 * A column's heading, from its field's key: "altitude_ft" reads
 * "Altitude", "vertical_rate_ft_min" "Vertical rate".
 * @param {string} key
 * @returns {string}
 */
export function columnName(key) {
  const { base } = unitOf(key);
  if (Object.hasOwn(NAMES, base)) return NAMES[base];
  const name = base.replace(/_/g, ' ');
  return name.charAt(0).toUpperCase() + name.slice(1);
}

/**
 * A cell's text: a number with its key's unit, or in the unit that
 * ``units`` chooses for its quantity, a frequency in MHz, "yes" or "no", a
 * text as it is, "—" for nothing.
 * @param {string} key
 * @param {unknown} value
 * @param {Units} [units]
 * @returns {string}
 */
export function cellText(key, value, units = DEFAULT_UNITS) {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'boolean') return value ? 'yes' : 'no';
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) return '—';
    const converted = fieldUnit(key);
    if (converted) return quantityText(value, converted.quantity, converted.unit, units);
    const { unit } = unitOf(key);
    if (unit === ' MHz') return `${formatFrequency(value)} MHz`;
    const number = Number.isInteger(value) ? value.toLocaleString('en-US') : String(value);
    return `${number}${unit}`;
  }
  if (typeof value === 'string') return value;
  return JSON.stringify(value);
}

/**
 * The table's columns: every field that an entity has but the map's own,
 * the call sign or name, the address, the model, identifier and channel
 * first, the frequency, the signal and the frames last, the others in the
 * order they come; or, ``fixed``, the others in an order that does not
 * depend on which entity came first: the known ``values``, the rest by
 * name, then the battery.
 * @param {PluginEntity[]} entities
 * @param {boolean} [fixed]
 * @param {string[]} [values]
 * @returns {string[]}
 */
export function columns(entities, fixed = false, values = VALUES) {
  /** @type {string[]} */
  const keys = [];
  for (const entity of entities) {
    for (const key of Object.keys(entity.fields)) if (!keys.includes(key) && !LEFT_OUT.includes(key)) keys.push(key);
  }
  const rank = (/** @type {string} */ key) => {
    if (FIRST.includes(key)) return FIRST.indexOf(key) - FIRST.length - values.length - 1;
    if (LAST.includes(key)) return 2 + LAST.indexOf(key);
    if (!fixed) return 0;
    if (values.includes(key)) return values.indexOf(key) - values.length - 1;
    return key === BATTERY ? 1 : 0;
  };
  const order = (/** @type {{key: string, index: number}} */ a, /** @type {{key: string, index: number}} */ b) =>
    rank(a.key) - rank(b.key) || (fixed ? (a.key < b.key ? -1 : a.key > b.key ? 1 : 0) : a.index - b.index);
  return keys.map((key, index) => ({ key, index })).sort(order).map((one) => one.key);
}

/** The entities' field whose value names their group, the core's ``GROUP_FIELD``. */
export const GROUP_FIELD = 'family';

/** The field of a station's Maidenhead locator, which places it. */
const LOCATOR = 'locator';

/**
 * A plugin's table's columns in their fixed order, whatever entity came
 * first: a table of groups' values, or a table without groups' own, a
 * table of stations that give a locator without their latitude and
 * longitude, and the pagers' message right after its address, in sight
 * whatever the pane's width.
 * @param {{value: string, name: string}[]} groups
 * @param {PluginEntity[]} entities
 * @returns {string[]}
 */
export function tableColumns(groups, entities) {
  const keys = columns(entities, true, groups.length ? VALUES : PLAIN_VALUES);
  const long = keys.find((key) => isLongText(key, keys));
  if (long) {
    keys.splice(keys.indexOf(long), 1);
    keys.splice(keys.indexOf('address') + 1, 0, long);
  }
  // Stations placed by their locator, FT8 and WSPR's: the locator says where, the map and the card the rest.
  if (!keys.includes(LOCATOR)) return keys;
  return keys.filter((key) => key !== 'latitude' && key !== 'longitude');
}

/**
 * The table's sections: the entities in one piece, without a heading, for
 * a plugin that declares no groups; otherwise a section per group that has
 * an entity, in the order declared, under its heading, then "Other" for
 * those whose group is none of them, the group's field left out; each
 * with its columns in their fixed order; one section without a heading
 * while there is no entity.
 * @param {{value: string, name: string}[]} groups
 * @param {PluginEntity[]} entities
 * @returns {{name: string, entities: PluginEntity[], keys: string[]}[]}
 */
export function tableSections(groups, entities) {
  if (!groups.length || !entities.length) return [{ name: '', entities, keys: tableColumns(groups, entities) }];
  /** @type {Map<string, PluginEntity[]>} */
  const byGroup = new Map(groups.map((group) => [group.value, []]));
  /** @type {PluginEntity[]} */
  const other = [];
  for (const entity of entities) (byGroup.get(String(entity.fields[GROUP_FIELD])) ?? other).push(entity);
  return [...groups.map((group) => ({ name: group.name, entities: byGroup.get(group.value) ?? [] })),
    { name: 'Other', entities: other }]
    .filter((section) => section.entities.length)
    .map((section) => ({
      ...section, keys: tableColumns(groups, section.entities).filter((key) => key !== GROUP_FIELD),
    }));
}

/**
 * The key under which the names keep an entity's name: its plugin's id and
 * its `name_key` field, "ism:Nexus-TH ch 3", or null for an entity without
 * one.
 * @param {string} plugin
 * @param {PluginEntity} entity
 * @returns {string | null}
 */
export function nameKey(plugin, entity) {
  const key = entity.fields[NAME_KEY_FIELD];
  return typeof key === 'string' && key ? `${plugin}:${key}` : null;
}

/**
 * The entities with the names that the user gave them, each a `name` field
 * before its others, which the table shows first, in place of the name
 * that the entity sends, an AIS vessel's, kept for its card under
 * `BROADCAST_NAME_FIELD` where it differs; the others as they come.
 * @param {string} plugin
 * @param {PluginEntity[]} entities
 * @param {Record<string, string>} names  by their key (nameKey)
 * @returns {PluginEntity[]}
 */
export function namedEntities(plugin, entities, names) {
  return entities.map((entity) => {
    const key = nameKey(plugin, entity);
    const name = key === null ? undefined : names[key];
    if (!name) return entity;
    /** @type {Record<string, unknown>} */
    const fields = { name, ...entity.fields };
    const sent = entity.fields.name;
    fields.name = name;
    if (typeof sent === 'string' && sent && sent !== name) fields[BROADCAST_NAME_FIELD] = sent;
    return { ...entity, fields };
  });
}

/**
 * What an entity's card shows: each of its fields, as the table writes
 * them, but its name, which its field gives, and its group, which the
 * table's heading gives, then when it was last seen, and last a text that
 * may be long, `long`, the pagers' message, which the card shows whole.
 * @param {PluginEntity} entity
 * @param {number} nowS
 * @param {Units} [units]
 * @returns {{name: string, value: string, long?: boolean}[]}
 */
export function cardDetails(entity, nowS, units = DEFAULT_UNITS) {
  const keys = columns([entity]).filter((key) => key !== 'name' && key !== GROUP_FIELD);
  if (typeof entity.fields[BROADCAST_NAME_FIELD] === 'string') keys.unshift(BROADCAST_NAME_FIELD);
  const long = keys.find((key) => isLongText(key, keys));
  const details = entityDetails(entity, keys.filter((key) => key !== long), nowS, units);
  return long ? [...details, { name: columnName(long), value: cellText(long, entity.fields[long], units), long: true }]
    : details;
}

/**
 * The entities in the table's order: by a column, `seen` sorting by the
 * latest news, ascending or not; an entity without the field comes last
 * either way, and ties keep the keys' order.
 * @param {PluginEntity[]} entities
 * @param {string | null} column  null: by key
 * @param {boolean} ascending
 * @returns {PluginEntity[]}
 */
export function sortEntities(entities, column, ascending) {
  const sign = ascending ? 1 : -1;
  /** @param {PluginEntity} entity */
  const valueOf = (entity) => (column === 'seen' ? entity.lastS : column === null ? entity.key
    : entity.fields[column]);
  return entities.slice().sort((a, b) => {
    const x = valueOf(a), y = valueOf(b);
    const xMissing = x === null || x === undefined, yMissing = y === null || y === undefined;
    if (xMissing || yMissing) return xMissing === yMissing ? a.key.localeCompare(b.key) : xMissing ? 1 : -1;
    const order = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y));
    return sign * order || a.key.localeCompare(b.key);
  });
}

/**
 * How long ago an entity was last heard of: "now" within 2 s.
 * @param {number} lastS
 * @param {number} nowS
 * @returns {string}
 */
export function seenText(lastS, nowS) {
  const ago = Math.max(0, nowS - lastS);
  if (ago < 2) return 'now';
  if (ago < 60) return `${Math.round(ago)} s`;
  return `${Math.floor(ago / 60)} min`;
}

/**
 * A `says` field's text, each field's key between braces that the message
 * carries as a finite number, `{speed_km_h}` for instance, replaced with
 * that value in the units chosen, as the table shows it; other braces stay
 * as they are.
 * @param {string} says
 * @param {Record<string, unknown>} fields
 * @param {Units} units
 * @returns {string}
 */
function saysText(says, fields, units) {
  return says.replace(/\{([a-z0-9_]+)\}/g, (whole, key) => {
    const value = Object.hasOwn(fields, key) ? fields[key] : undefined;
    const unit = fieldUnit(key);
    return unit && typeof value === 'number' && Number.isFinite(value)
      ? quantityText(value, unit.quantity, unit.unit, units) : whole;
  });
}

/**
 * A journal's line as the pane draws it (`journalLine`).
 * @typedef {object} JournalLine
 * @property {string} time
 * @property {string} text
 * @property {string} frame
 * @property {number} sequence
 * @property {string} reply
 */

/**
 * A journal's line: its time, as this computer's clock reads it, and what
 * it says: its `says` field, a plugin's own line of text, its values in
 * the units chosen, or else its fields, in the units chosen; and its
 * `frame`, the frame as its standard format writes it, such as APRS's
 * TNC2 line, or an empty text; its sequence, and the station that its
 * Reply would answer, a message's sender, or an empty text.
 * @param {PluginMessage} message
 * @param {Units} [units]
 * @returns {JournalLine}
 */
export function journalLine(message, units = DEFAULT_UNITS) {
  const date = new Date(message.timeS * 1000);
  const two = (/** @type {number} */ n) => String(n).padStart(2, '0');
  const time = `${two(date.getHours())}:${two(date.getMinutes())}:${two(date.getSeconds())}`;
  const { says, frame, reply } = message.fields;
  const raw = typeof frame === 'string' ? frame : '';
  const to = typeof reply === 'string' ? reply : '';
  const text = typeof says === 'string' ? saysText(says, message.fields, units) : Object.entries(message.fields)
    .filter(([key]) => !(key === 'frame' && raw) && !(key === 'reply' && to))
    .map(([key, value]) => `${columnName(key)}: ${cellText(key, value, units)}`).join(' · ');
  return { time, text, frame: raw, sequence: message.sequence, reply: to };
}

/**
 * Whether a setting is a frequency, which the interface shows and reads in
 * MHz: a number whose key ends with `_hz`.
 * @param {PluginSetting} setting
 * @returns {boolean}
 */
export const isFrequency = (setting) => setting.type === 'number' && setting.key.endsWith('_hz');

/**
 * A number setting's value as its field shows it: a frequency in MHz, and
 * empty while the band plan gives it, or at its default where a hint says
 * what that is, LoRa's free channel's "Off".
 * @param {PluginSetting} setting
 * @param {boolean | string | number} value
 * @param {PluginState} state
 * @returns {string}
 */
export function settingText(setting, value, state) {
  if (state.fromPlan.includes(setting.key) || (setting.hint && value === setting.default)) return '';
  if (!isFrequency(setting) || typeof value !== 'number') return String(value);
  return formatFrequency(value);
}

/**
 * A setting's value as an interface took it, checked as the hello
 * describes it, or null with why: the engine would refuse it.
 * @param {PluginSetting} setting
 * @param {string | boolean} input  a box's state, or a field's or a list's text
 * @returns {{value: boolean | string | number} | {error: string}}
 */
export function settingValue(setting, input) {
  if (setting.type === 'bool') return { value: input === true };
  if (setting.type === 'text') return { value: String(input) };       // its plugin checks it
  if (setting.type === 'choice') {
    return setting.options.some((option) => option.value === input) ? { value: String(input) }
      : { error: `${setting.name}: not one of its choices` };
  }
  const text = String(input).trim();
  // Empty, the band plan's for a planned one, or what its hint says.
  if (text === '' && (setting.planned || setting.hint)) return { value: setting.default };
  if (isFrequency(setting)) {
    // A frequency typed as every frequency is.
    const hz = parseFrequency(text);
    const [lowest, highest] = setting.range ?? [-Infinity, Infinity];
    if (hz === null || hz < lowest || hz > highest) return { error: `${setting.name}: not a frequency` };
    return { value: hz };
  }
  const number = text === '' ? NaN : Number(text);
  const [lowest, highest] = setting.range ?? [-Infinity, Infinity];
  if (!Number.isFinite(number)) return { error: `${setting.name}: not a number` };
  if (setting.integer && !Number.isInteger(number)) return { error: `${setting.name}: a whole number` };
  if (number < lowest || number > highest) return { error: `${setting.name}: from ${lowest} to ${highest}` };
  return { value: number };
}

/**
 * The chips under the frequency: one per plugin that runs or waits on the
 * receiver shown, in the hello's order, the one that holds it with a lock.
 * @param {PluginEntry[]} plugins
 * @param {PluginsState | null} state
 * @returns {{id: string, name: string, lock: boolean, title: string}[]}
 */
export function chips(plugins, state) {
  if (!state) return [];
  return plugins.filter((entry) => isActive(state.plugins.find((one) => one.id === entry.id))).map((entry) => {
    const lock = state.holder === entry.id;
    return { id: entry.id, name: entry.name, lock,
      title: lock ? `${entry.name} holds this receiver: what it holds, Show or Release` : `Show ${entry.name}` };
  });
}

/**
 * A size in the binary units of the recordings' limits: 2 GiB free, 4 GiB
 * per file.
 * @param {number} bytes
 * @returns {string}
 */
export function bytesText(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KiB', 'MiB', 'GiB', 'TiB'];
  let value = bytes / 1024, unit = 0;
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit += 1; }
  return `${value < 10 ? value.toFixed(1) : Math.round(value)} ${units[unit]}`;
}

/**
 * A Save button in a plugin's tab's head (plugins.md, Saved journals and
 * Where decoding a recording stands): its journal's, and beside it, for a
 * plugin that takes a channel, its channel's I/Q; none for a plugin that
 * saves none or does not run; pressed, with its size, while it saves.
 * @typedef {object} SaveButton
 * @property {string} text     the button's words: Save alone, Save journal beside Save I/Q
 * @property {boolean} pressed
 * @property {string} size     the file's size, or "starting" before its first frame; empty when not saved
 * @property {string} label    what a press does, for assistive technologies
 * @property {string} title
 */

/**
 * Whether a plugin may save its channel's I/Q: it runs or waits on its
 * radio's samples and takes a channel, its own or the VFO's.
 * @param {PluginState | undefined} state
 * @returns {boolean}
 */
function savesChannel(state) {
  return state !== undefined && (state.state === 'running' || state.state === 'waiting') && !state.recording
    && (state.input === 'channel' || state.input === 'vfo');
}

/**
 * @param {PluginEntry} entry
 * @param {PluginState | undefined} state
 * @returns {SaveButton | null}
 */
export function saveButton(entry, state) {
  if (entry.journal === null || state === undefined || state.state === 'off' || state.state === 'stopped') {
    return null;
  }
  const text = savesChannel(state) ? 'Save journal' : 'Save';
  const journal = state.journal;
  if (journal === null) {
    return { text, pressed: false, size: '', label: `Save ${possessive(entry.name)} journal`,
      title: `Saves each frame into the recordings folder, as ${entry.journal} lines` };
  }
  return { text, pressed: true, size: journal.file === null ? 'starting' : bytesText(journal.bytes),
    label: `Stop saving ${possessive(entry.name)} journal`,
    title: journal.files.length ? journal.files.join('\n') : `Saving ${possessive(entry.name)} journal` };
}

/**
 * The Save I/Q button of a plugin's channel: its samples as its channel
 * filter gives them, in 32-bit floats, into the recordings folder, where
 * Decode's "On a recording…" finds them again; none for a plugin that
 * takes no channel, does not run or decodes a recording.
 * @param {PluginEntry} entry
 * @param {PluginState | undefined} state
 * @returns {SaveButton | null}
 */
export function iqButton(entry, state) {
  if (!savesChannel(state)) return null;
  const saved = /** @type {PluginState} */ (state).channelIq;
  if (saved === null) {
    const channel = /** @type {PluginState} */ (state).channel;
    // cf32: 8 bytes a sample.
    const rate = channel ? `, ${rateText(channel.rateHz)} in 32-bit floats, about ${bytesText(channel.rateHz * 8 * 60)}`
      + ' a minute' : ', in 32-bit floats';
    return { text: 'Save I/Q', pressed: false, size: '', label: `Save ${possessive(entry.name)} channel as I/Q`,
      title: `Saves the channel's I/Q into the recordings folder${rate}` };
  }
  return { text: 'Save I/Q', pressed: true, size: saved.file === null ? 'starting' : bytesText(saved.bytes),
    label: `Stop saving ${possessive(entry.name)} channel`,
    title: saved.file ?? `Saving ${possessive(entry.name)} channel` };
}

/** Why a journal or a channel's I/Q stopped by itself, in words. */
const JOURNAL_STOPS = /** @type {Record<string, string>} */ ({
  source: 'the simulated band was chosen', space: 'less than 2 GiB is free on its disk', disk: 'a disk error',
  rate: "its channel's rate changed", refused: 'it could not start',
});

/**
 * Why a saving stopped by itself, in words.
 * @param {import('./stream.js').JournalStop} stop
 * @returns {string}
 */
function stopReason(stop) {
  const reason = JOURNAL_STOPS[stop.reason] ?? 'an unknown reason';
  return stop.detail ? `${reason} (${stop.detail})` : reason;
}

/**
 * What the tab's head says of a journal that stopped by itself, or an
 * empty text: one stopped with its plugin, after an error, says nothing,
 * as the plugin's state does. Beside Save I/Q, it names the journal.
 * @param {PluginState | undefined} state
 * @returns {string}
 */
export function journalStopText(state) {
  const stop = state?.journalStopped;
  if (!stop || stop.reason === 'plugin' || state?.journal) return '';
  return `${savesChannel(state) ? 'Journal saving' : 'Saving'} stopped: ${stopReason(stop)}`;
}

/**
 * What the tab's head says of a channel's I/Q that stopped by itself, or
 * an empty text, as for the journal.
 * @param {PluginState | undefined} state
 * @returns {string}
 */
export function iqStopText(state) {
  const stop = state?.channelIqStopped;
  if (!stop || stop.reason === 'plugin' || state?.channelIq || !savesChannel(state)) return '';
  return `I/Q saving stopped: ${stopReason(stop)}`;
}

/** Where the local outputs listen, and send: this computer alone. */
export const OUTPUT_HOST = '127.0.0.1';

/**
 * What a plugin's settings say of one of its local outputs: off, where it
 * listens and the programs connected, or for a UDP output where it sends,
 * why it does not, or that it listens, or sends, while its plugin runs.
 * @param {PluginEntry} entry
 * @param {OutputState | undefined} output
 * @returns {string}
 */
export function outputText(entry, output) {
  if (!output || !output.on) return 'Off';
  const sends = entry.outputs.find((one) => one.name === output.name)?.kind === 'udp';
  if (output.listening !== null) {
    if (sends) return `Sends to ${OUTPUT_HOST}:${output.listening}`;
    const clients = output.clients === 0 ? 'no program connected'
      : `${output.clients} program${output.clients === 1 ? '' : 's'} connected`;
    return `Serves ${OUTPUT_HOST}:${output.listening} · ${clients}`;
  }
  if (output.why) return output.why.charAt(0).toUpperCase() + output.why.slice(1);
  return `${sends ? 'Sends' : 'Listens'} while ${entry.name} runs`;
}

/**
 * What the settings say of the requests to transmit that a plugin's local
 * outputs' programs made since it started, all refused
 * (docs/design/outputs-and-transmit.md, The seam), or '' while none came.
 * @param {PluginState | undefined} state
 * @returns {string}
 */
export function refusedText(state) {
  if (!state || state.refused <= 0) return '';
  return `Frames to transmit refused: ${state.refused} · Radiolack does not transmit`;
}

/** The note under a plugin's Transmit section (docs/design/outputs-and-transmit.md, The interface). */
export const TRANSMIT_NOTE = 'Off: Radiolack does not transmit.';

/**
 * The line under Decode's heading of the private family, its plugins'
 * settings repeating it (docs/design/plugins.md, What Pagers is): the
 * pagers' ``LAW``.
 */
export const PRIVATE_LAW = 'Intercepting, using or disclosing private correspondence is an offence in many countries.';

/**
 * Decode's lines in their order: the hello's, those of the private family
 * last, under its heading, so that no other plugin falls under it.
 * @template {{family: 'open' | 'private'}} T
 * @param {readonly T[]} entries
 * @returns {T[]}
 */
export function decodeOrder(entries) {
  return [...entries.filter((entry) => entry.family !== 'private'),
    ...entries.filter((entry) => entry.family === 'private')];
}

/**
 * What Why?'s card says, its heading and its paragraphs: the device's line
 * comes with the keying point (outputs-and-transmit.md, Pull requests, 5).
 */
export const WHY_CARD = {
  heading: 'Transmission is off',
  paragraphs: [
    'Transmitting on the amateur bands needs an amateur radio licence and a call sign. This version of Radiolack '
      + 'does not transmit, and no setting can change that: a later version will turn these functions on, once its '
      + 'owner holds a licence and has decided so.',
  ],
};

/**
 * The port typed for a local output, or why it is not one.
 * @param {string} typed
 * @returns {{value: number} | {error: string}}
 */
export function outputPort(typed) {
  const text = typed.trim();
  const port = /^[0-9]+$/.test(text) ? Number(text) : NaN;
  if (!Number.isInteger(port) || port < 1 || port > 65535) return { error: 'Port: a whole number from 1 to 65535' };
  return { value: port };
}

/**
 * What the lock's card says that a reservation holds.
 * @param {string} name       the plugin's
 * @param {number | null} radio  the receiver's number, null with one receiver
 * @param {number | null} centreHz  where it holds it
 * @param {number | null} rateHz
 * @returns {string}
 */
export function holdsText(name, radio, centreHz, rateHz) {
  const receiver = radio === null ? 'this receiver' : `receiver ${radio}`;
  const at = centreHz === null ? '' : ` at ${formatFrequency(centreHz)} MHz`;
  const rate = rateHz === null ? '' : `, ${(rateHz / 1e6).toFixed(rateHz % 1e5 === 0 ? 1 : 3)} MS/s`;
  return `${name} holds ${receiver}${at}${rate}: its centre frequency, its sample rate, the device and the scans `
    + 'wait for its release. The gain, the antenna and the correction stay yours, and the VFO tunes within the span.';
}

/**
 * An entity's name: its call sign, or its name or address, or else its key.
 * @param {PluginEntity} entity
 * @returns {string}
 */
export function entityName(entity) {
  const { fields } = entity;
  const name = [fields.callsign, fields.name, fields.address].find((value) => typeof value === 'string' && value);
  return typeof name === 'string' ? name : entity.key;
}

/**
 * An entity's details, as the map's foot shows them on one view: each of
 * the table's columns that it has, its name and its cell, then when it was
 * last seen.
 * @param {PluginEntity} entity
 * @param {string[]} keys  the table's columns
 * @param {number} nowS
 * @param {Units} [units]
 * @returns {{name: string, value: string}[]}
 */
export function entityDetails(entity, keys, nowS, units = DEFAULT_UNITS) {
  return [
    ...keys.map((key) => ({ name: columnName(key), value: cellText(key, entity.fields[key], units) }))
      .filter((detail) => detail.value !== '—'),
    { name: 'Seen', value: seenText(entity.lastS, nowS) },
  ];
}

/** The fields that give an entity's altitude, in the units that their key's end names. */
const ALTITUDES = ['altitude_ft', 'altitude_m'];

/**
 * The entities that the map draws, those with a position: each with its
 * direction, its track over the ground, its heading or its course, its
 * call sign, or its name or address, as its label, its altitude for the
 * selected one's label, in the units chosen, or "ground" for one on the
 * ground (its `on_ground` field), which is drawn dimmed, the shape and the
 * colour that its plugin names, whether it is drawn hollow, as an APRS
 * object or a virtual aid to navigation is, and the shapes that its
 * `geometry` field gives, an AIS area notice's or route's, copied across
 * the antimeridian (map.js `shapeCopies`), those of a rounded position,
 * LoRa's Meshtastic nodes', while it is selected alone: the cells of
 * several nodes would cover one another.
 * @param {PluginEntity[]} entities
 * @param {Units} [units]
 * @returns {import('./mapview.js').MapAircraft[]}
 */
export function mapAircraft(entities, units = DEFAULT_UNITS) {
  const number = (/** @type {unknown} */ value) => (typeof value === 'number' && Number.isFinite(value) ? value : null);
  const out = [];
  for (const entity of entities) {
    const { fields } = entity;
    const latitude = number(fields.latitude);
    const longitude = number(fields.longitude);
    if (latitude === null || longitude === null || Math.abs(latitude) > 90 || Math.abs(longitude) > 180) continue;
    const direction = number(fields.track_deg) ?? number(fields.heading_deg) ?? number(fields.course_deg);
    const altitudeKey = ALTITUDES.find((key) => number(fields[key]) !== null);
    const onGround = fields.on_ground === true;
    out.push({ key: entity.key, latitude, longitude, directionDeg: direction, label: entityName(entity),
      detail: altitudeKey !== undefined ? cellText(altitudeKey, fields[altitudeKey], units) : onGround ? 'ground' : '',
      shape: typeof fields.shape === 'string' ? fields.shape : null,
      colour: typeof fields.colour === 'string' ? fields.colour : null, outlined: fields.outlined === true,
      dimmed: onGround, shapes: shapeCopies(fields.geometry),
      ...(number(fields.position_within_km) !== null ? { shapesWhenSelected: true } : {}) });
  }
  return out;
}

/**
 * Whether a plugin's tab shows its map: one whose views name it, and, for
 * one whose map shows once placed, the ISM sensors', while one of its
 * entities has a position.
 * @param {PluginEntry} entry
 * @param {PluginEntity[]} entities
 */
export function showsMap(entry, entities) {
  return entry.views.includes('map') && (!entry.mapOncePlaced || mapAircraft(entities).length > 0);
}
