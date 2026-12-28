/*
 * The suggestion (docs/design/plugins.md, The suggestion): the plugins
 * that the band plan names within reach of the receiver shown, one button
 * each at the end of the line under the frequency, and what a press does.
 * A plugin of a channel of the span, APRS, shows while its channel fits in
 * the span, a press starting it there with the settings it declares for
 * the entry, on a known frequency or a range's centre, AIS's 162.000 MHz
 * between AIS 1 and AIS 2; a plugin of several channels, FT8 and WSPR,
 * while one of its entries lies within the span, a press starting it on
 * every one there; a plugin of the whole receiver, ADS-B, while the span
 * overlaps its range, a press opening a card that offers to decode while
 * listening or to reserve the receiver; a plugin of the VFO's audio, while
 * the VFO is on its entry, or while Follow holds the VFO on a satellite's
 * downlink whose use names it, such as an ISS event's SSTV, wherever the
 * Doppler and the offset put the VFO; the weather fax, which the band plans
 * do not name, while the VFO is near a station of its own list (faxtab.js),
 * a press starting it on that station. A plugin that runs, waits or stopped on the
 * receiver shown shows its chip instead, and one of private correspondence
 * is never suggested. No DOM: pane.js draws them.
 */

import { formatFrequency } from './frequency.js';
import { SPOT_TOLERANCE_HZ } from './channels.js';
import { FAX_ID, khz, stationNear } from './faxtab.js';
import { isActive } from './plugins.js';

/** @typedef {import('./stream.js').PluginEntry} PluginEntry */
/** @typedef {import('./stream.js').PluginsState} PluginsState */
/** @typedef {import('./stream.js').PluginChannel} PluginChannel */
/** @typedef {import('./bandplan.js').BandPlan} BandPlan */
/** @typedef {import('./stream.js').FollowState} FollowState */
/** @typedef {import('./stream.js').SatellitesState} SatellitesState */

/**
 * Half the widest channel of APRS's, at least: the channel's centre lies
 * this far within the span's edges, or half the channel that the plugins
 * state gives, the ISM sensors' 220 kHz or 880 kHz, so that a press never
 * starts a plugin that waits (the engine's channel_waits, plugins/core.py).
 */
export const CHANNEL_MARGIN_HZ = 12_500;

/**
 * Where the receiver shown listens.
 * @typedef {object} Reach
 * @property {number} centreHz
 * @property {number} rateHz
 * @property {number} vfoHz
 */

/**
 * A plugin suggested, and what a press on it does: `start` sends
 * `settings` and starts it; `card` opens its card (`cardChoices`).
 * @typedef {object} Suggestion
 * @property {string} id
 * @property {string} name
 * @property {'start' | 'card'} press
 * @property {number | null} frequencyHz  the entry's frequency, null for a range's or several channels'
 * @property {Record<string, boolean | string | number>} settings  what a start sets
 * @property {string} label   the button's text, with the frequency that a start takes
 * @property {string} title   what a press does
 */

/**
 * An entry of the band plan that names a plugin: a known frequency, `from`
 * and `to` both its frequency, or a range; or the downlink that Follow
 * holds the VFO on (`followed`), whose use names a plugin.
 * @typedef {object} Decoded
 * @property {string} decoder
 * @property {number} from
 * @property {number} to
 * @property {number | null} f
 * @property {string} type
 * @property {boolean} [followed]
 */

/**
 * Where a channel on `decoded` lies: its known frequency, or its range's
 * centre, as the engine plans a channel's frequency on a range
 * (bandplan.py's decoder_frequency).
 * @param {Decoded} decoded
 * @returns {number}
 */
const centreOf = (decoded) => decoded.f ?? (decoded.from + decoded.to) / 2;

/**
 * The plan's entries that name a plugin, known frequencies first.
 * @param {BandPlan} plan
 * @returns {Decoded[]}
 */
export function decodedEntries(plan) {
  /** @type {Decoded[]} */
  const out = [];
  for (const spot of plan.spots) {
    if (spot.decoder) out.push({ decoder: spot.decoder, from: spot.f, to: spot.f, f: spot.f, type: spot.type });
  }
  for (const range of plan.ranges) {
    if (range.decoder) out.push({ decoder: range.decoder, from: range.from, to: range.to, f: null, type: '' });
  }
  return out;
}

/**
 * The downlink that Follow holds the VFO on, when the satellites listed
 * give it a use, which names the plugin that decodes it, such as `sstv`:
 * none while nothing is followed.
 * @param {FollowState} follow
 * @param {SatellitesState | null} satellites
 * @returns {Decoded[]}
 */
export function followedEntries(follow, satellites) {
  if (follow.number === null || !satellites) return [];
  const satellite = satellites.satellites.find((one) => one.number === follow.number);
  if (!satellite) return [];
  return satellite.frequencies
    .filter((one) => one.direction === 'downlink' && one.frequencyHz === follow.frequencyHz)
    .map((one) => ({ decoder: one.use, from: one.frequencyHz, to: one.frequencyHz, f: one.frequencyHz,
      type: 'satellite', followed: true }));
}

/**
 * The choice among a plugin's settings that chooses its input, as the
 * engine declares it: a choice whose options' values are all inputs.
 * @param {PluginEntry} entry
 * @returns {string | null}
 */
function inputSetting(entry) {
  if (entry.inputs.length < 2) return null;
  const setting = entry.settings.find((one) => one.type === 'choice' && one.options.length > 0
    && one.options.every((option) => entry.inputs.includes(option.value)));
  return setting ? setting.key : null;
}

/**
 * The settings that a press on a plugin's suggestion on `decoded` sets:
 * those it declares for the entry's type, or for any type, and its planned
 * frequency, the entry's, or a range's centre.
 * @param {PluginEntry} entry
 * @param {Decoded} decoded
 * @returns {Record<string, boolean | string | number>}
 */
export function suggestedSettings(entry, decoded) {
  const settings = { ...(entry.suggested[decoded.type] ?? entry.suggested[''] ?? {}) };
  const planned = entry.settings.find((setting) => setting.planned);
  if (planned) settings[planned.key] = centreOf(decoded);
  return settings;
}

/**
 * Whether a plugin is suggested on `decoded`: on any entry that names it,
 * but where the settings that it declares are for other types of entry
 * alone, as LoRa's are LoRa APRS's, never Meshtastic's.
 * @param {PluginEntry} entry
 * @param {Decoded} decoded
 * @returns {boolean}
 */
const suggestedOn = (entry, decoded) => {
  const types = Object.keys(entry.suggested);
  return !types.length || types.includes('') || types.includes(decoded.type);
};

/**
 * The input that a plugin takes once a press sets `settings` over its own.
 * @param {PluginEntry} entry
 * @param {Record<string, boolean | string | number>} current  its settings on the receiver shown
 * @param {Record<string, boolean | string | number>} settings
 * @returns {string}
 */
function inputAfter(entry, current, settings) {
  const key = inputSetting(entry);
  if (key === null) return entry.input;
  const value = settings[key] ?? current[key];
  return typeof value === 'string' && entry.inputs.includes(value) ? value : entry.input;
}

/**
 * Whether `decoded` is within reach of a plugin that takes `input`: the
 * VFO on it for the audio, or a downlink followed, which the VFO follows,
 * its channel within the span for a channel, and for several channels its
 * own among them, the span over it for the whole receiver.
 * @param {string} input
 * @param {Decoded} decoded
 * @param {Reach} reach
 * @param {{widthHz: number, rateHz: number} | null} channel  the channel that the plugins state gives
 * @param {PluginChannel[]} channels  the channels that it gives, a plugin's of several
 * @returns {boolean}
 */
function withinReach(input, decoded, reach, channel, channels) {
  const low = reach.centreHz - reach.rateHz / 2, high = reach.centreHz + reach.rateHz / 2;
  if (decoded.followed) return input === 'audio';
  if (input === 'audio') {
    return decoded.f !== null ? Math.abs(reach.vfoHz - decoded.f) <= SPOT_TOLERANCE_HZ
      : reach.vfoHz >= decoded.from && reach.vfoHz < decoded.to;
  }
  if (input === 'channel') {
    if (channel && reach.rateHz < channel.rateHz) return false;
    const margin = Math.max(CHANNEL_MARGIN_HZ, channel ? channel.widthHz / 2 : 0);
    const centre = centreOf(decoded);
    return centre - margin >= low && centre + margin <= high;
  }
  if (input === 'channels') {
    // The entry's own channel, the nearest: FT8's is a few kilohertz wide, LoRa's 140 kHz.
    const centre = centreOf(decoded);
    const own = channels.reduce((/** @type {PluginChannel | null} */ best, one) =>
      best && Math.abs(best.frequencyHz - centre) <= Math.abs(one.frequencyHz - centre) ? best : one, null);
    if (own && reach.rateHz < own.rateHz) return false;
    const margin = Math.max(CHANNEL_MARGIN_HZ, own ? own.widthHz / 2 : 0);
    return centre - margin >= low && centre + margin <= high;
  }
  if (input === 'receiver') return decoded.from < high && decoded.to > low;
  return false;
}

/**
 * The distance from the VFO to an entry, 0 within a range or on a downlink
 * followed.
 * @param {Decoded} decoded
 * @param {number} vfoHz
 * @returns {number}
 */
const distance = (decoded, vfoHz) => decoded.followed ? 0 : Math.max(decoded.from - vfoHz, vfoHz - decoded.to, 0);

/**
 * The plugins suggested on the receiver shown, the VFO's first, then the
 * nearest to the VFO: one per plugin, on its entry nearest the VFO.
 * @param {Decoded[]} decoded       the plan's entries that name a plugin
 * @param {PluginEntry[]} plugins   the hello's
 * @param {PluginsState | null} state  the plugins on the receiver shown
 * @param {Reach | null} reach      null before the source and the VFO are known
 * @returns {Suggestion[]}
 */
export function suggestions(decoded, plugins, state, reach) {
  if (!state || !reach || !(reach.rateHz > 0)) return [];
  /** @type {{suggestion: Suggestion, audio: boolean, distance: number}[]} */
  const found = [];
  for (const entry of plugins) {
    if (entry.family === 'private') continue;
    const current = state.plugins.find((one) => one.id === entry.id);
    if (!current || isActive(current)) continue;
    if (entry.id === FAX_ID) {
      const near = stationNear(entry, reach.vfoHz);
      const station = near && { decoder: entry.id, from: near.frequencyHz, to: near.frequencyHz, f: near.frequencyHz,
        type: '' };
      if (!station || !withinReach('channel', station, reach, null, [])) continue;
      found.push({ audio: false, distance: distance(station, reach.vfoHz),
        suggestion: { id: entry.id, name: entry.name, press: 'start', frequencyHz: near.frequencyHz,
          settings: near.settings, label: `Decode ${entry.name} ${khz(near.frequencyHz)}`,
          title: `Start ${entry.name} on its station at ${khz(near.frequencyHz)} kHz` } });
      continue;
    }
    let best = null, bestDistance = Infinity;
    for (const one of decoded) {
      if (one.decoder !== entry.id || !suggestedOn(entry, one)) continue;
      const input = inputAfter(entry, current.settings, suggestedSettings(entry, one));
      if (!withinReach(input, one, reach, current.channel ?? null, current.channels ?? [])) continue;
      const away = distance(one, reach.vfoHz);
      if (away < bestDistance) { best = one; bestDistance = away; }
    }
    if (!best) continue;
    const settings = suggestedSettings(entry, best);
    const input = inputAfter(entry, current.settings, settings);
    const card = input === 'receiver' && entry.reserves;
    // A channel's frequency, a range's centre too; a receiver plugin's range names none, nor several channels,
    // which take every entry within the span.
    const frequencyHz = input === 'channel' ? centreOf(best) : input === 'channels' ? null : best.f;
    const at = frequencyHz !== null ? ` at ${formatFrequency(frequencyHz)} MHz` : '';
    const where = input === 'audio' ? ' from the VFO' : input === 'channel' ? ` on its channel${at}`
      : input === 'channels' ? " on the band plan's frequencies within the span" : '';
    found.push({
      audio: input === 'audio', distance: bestDistance,
      // A start names the frequency it takes, as it replaces a frequency typed or the VFO chosen.
      suggestion: { id: entry.id, name: entry.name, press: card ? 'card' : 'start', frequencyHz,
        settings: card ? {} : settings,
        label: !card && frequencyHz !== null ? `Decode ${entry.name} ${formatFrequency(frequencyHz)}`
          : `Decode ${entry.name}`,
        title: card ? `Decode ${entry.name}: while listening, or reserving the receiver`
          : `Start ${entry.name}${where}` },
    });
  }
  found.sort((a, b) => Number(b.audio) - Number(a.audio) || a.distance - b.distance);
  return found.map((one) => one.suggestion);
}

/**
 * A choice of a plugin's card: decode while listening, or reserve the
 * receiver; `enabled` false says why it cannot, in `text`.
 * @typedef {object} CardChoice
 * @property {'run' | 'reserve'} how
 * @property {string} label
 * @property {string} text
 * @property {boolean} enabled
 */

/**
 * The card of a plugin of the whole receiver, as Decode's Start… offers
 * it on the receiver shown (plugins.js, startChoices): decoding while
 * listening, which takes nothing and waits while its frequency lies
 * outside the span; reserving the receiver, where it tunes, but for
 * another plugin's, and absent on a receiver that does not tune.
 * @param {PluginEntry} entry
 * @param {number | null} frequencyHz  where it decodes, as the plugins state says
 * @param {boolean} tunes             the receiver shown tunes
 * @param {string | null} holderName  the plugin that holds the receiver shown
 * @returns {CardChoice[]}
 */
export function cardChoices(entry, frequencyHz, tunes, holderName) {
  const at = frequencyHz !== null ? `${formatFrequency(frequencyHz)} MHz` : 'its frequency';
  /** @type {CardChoice[]} */
  const choices = [{ how: 'run', label: 'Decode while listening', enabled: true,
    text: `Takes nothing, waiting while ${at} lies outside the span.` }];
  if (tunes) {
    choices.push(holderName === null
      ? { how: 'reserve', label: 'Reserve the receiver', enabled: true, text: `Sets it to ${at}; nobody moves it until Release.` }
      : { how: 'reserve', label: 'Reserve the receiver', enabled: false, text: `Reserved for ${holderName}: release it first.` });
  }
  return choices;
}
