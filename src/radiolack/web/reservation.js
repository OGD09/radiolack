/*
 * A receiver reserved for a plugin, as the interface shows it
 * (docs/design/plugins.md, A reserved receiver): which plugin holds the
 * receiver shown, the source settings that a reservation leaves to the
 * user, and what the status line, the pointer's tip and the refusals say
 * of it. The interface draws a reserved receiver as one that does not
 * tune: the VFO within the span, beyond it hatched.
 */

import { formatFrequency } from './frequency.js';

/** @typedef {import('./stream.js').RadiosState} RadiosState */
/** @typedef {import('./stream.js').PluginEntry} PluginEntry */

/**
 * The source settings that a reserved receiver still takes, the engine's
 * RESERVATION_KEEPS (radio.py): what it hears and the correction, never
 * where it tunes nor at what rate.
 */
export const RESERVATION_KEEPS = Object.freeze(['gain_db', 'stage_gains_db', 'rtl_agc', 'bias_tee', 'antenna',
  'dc_removal', 'ppm', 'device_settings']);

/**
 * The plugin that holds a radio's receiver, and that radio.
 * @typedef {object} Holder
 * @property {number} radio  the radio's id, the receiver's number in the interface
 * @property {string} id     the plugin's
 * @property {string} name   the plugin's, as the hello names it
 */

/**
 * A plugin's name, as the hello gives it, or its id for one that the hello
 * does not list.
 * @param {string} id
 * @param {PluginEntry[]} plugins  the hello's
 * @returns {string}
 */
export function pluginName(id, plugins) {
  return plugins.find((plugin) => plugin.id === id)?.name ?? id;
}

/**
 * The plugin that holds the receiver shown, or null when none does.
 * @param {RadiosState | null} radios
 * @param {PluginEntry[]} plugins  the hello's
 * @returns {Holder | null}
 */
export function shownHolder(radios, plugins) {
  const radio = radios ? radios.radios.find((one) => one.id === radios.shown) : undefined;
  if (!radio || radio.reserved === null) return null;
  return { radio: radio.id, id: radio.reserved, name: pluginName(radio.reserved, plugins) };
}

/**
 * The source settings that this interface may change: those of the
 * source state, less those that a reservation holds.
 * @param {string[]} settable  the source state's
 * @param {Holder | null} holder
 * @returns {string[]}
 */
export function reservedSettable(settable, holder) {
  return holder ? settable.filter((key) => RESERVATION_KEEPS.includes(key)) : settable.slice();
}

/**
 * The tip by the pointer beyond the span of a reserved receiver.
 * @param {Holder} holder
 * @returns {string}
 */
export const reservedTip = (holder) => `Reserved for ${holder.name}: a click tunes nothing`;

/**
 * What the status line says of a reserved receiver, at its end, and the
 * readout beyond its span.
 * @param {Holder} holder
 * @returns {string}
 */
export const reservedStatus = (holder) => `reserved for ${holder.name}`;

/**
 * A gesture that a reservation refuses, for the head of the status line.
 * @param {Holder} holder
 * @param {string} what  why it would move the receiver, outsideSpan's or spanEnds's
 * @returns {string}
 */
export const refusal = (holder, what) => `Refused: receiver ${holder.radio} is reserved for ${holder.name}; ${what}`;

/**
 * @param {number} hz  where the VFO was asked to go
 * @returns {string}
 */
export const outsideSpan = (hz) => `${formatFrequency(hz)} MHz lies outside its span`;

/**
 * @param {number} edgeHz  the edge of the span that a step went past
 * @returns {string}
 */
export const spanEnds = (edgeHz) => `its span ends at ${formatFrequency(edgeHz)} MHz`;

/**
 * Why a control that would move a reserved receiver is off, for the note
 * beside it.
 * @param {Holder} holder
 * @param {string} action  what releasing it allows, such as "scan"
 * @returns {string}
 */
export const releaseFirst = (holder, action) =>
  `Receiver ${holder.radio} is reserved for ${holder.name}: release it to ${action}.`;

/**
 * Whether an engine's refusal is a reservation's, which names the plugin
 * (docs/design/protocol.md, the plugin message): "the receiver is reserved
 * for ADS-B", followed at times by why.
 * @param {string} message
 * @returns {boolean}
 */
export const isReservationRefusal = (message) => message.startsWith('the receiver is reserved for ');
