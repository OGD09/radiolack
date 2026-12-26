/*
 * What the interface says of the schedule (docs/design/plugins.md,
 * Scheduling, and Meteor-M's pull request 7b): the Auto box of a
 * satellite's row; the kind of each pass on the timeline, scheduled,
 * skipped or neither; a pass's card, its times, highest elevation and
 * directions, what will happen and Skip or Schedule; the minute's notice
 * in the status line and the satellites' tab, and the pass that holds the
 * receiver, its Follow stopped or not; the satellites received
 * automatically in the satellites' settings, each with its receiver,
 * minimum elevation, downlink and, without images, Record the audio; and
 * the schedule commands that they send. pane.js and main.js draw them.
 */

import { DOWNLINK_USES, byUse, clockText, compassPoint, downlinkText, durationText } from './satellitetab.js';

/** @typedef {import('./stream.js').ScheduleState} ScheduleState */
/** @typedef {import('./stream.js').ScheduleAuto} ScheduleAuto */
/** @typedef {import('./stream.js').SchedulePass} SchedulePass */
/** @typedef {import('./stream.js').RadioPass} RadioPass */
/** @typedef {import('./stream.js').Satellite} Satellite */
/** @typedef {import('./satelliteviews.js').SatellitePass} SatellitePass */

/** A pass is the schedule's whose rise lies this close, s, as the engine matches them (schedule.py, MATCH_S). */
export const MATCH_S = 600;
/** The minimum elevation's bounds, degrees (schedule.py, MIN_ELEVATION_RANGE). */
export const MIN_ELEVATION_RANGE = Object.freeze([0, 80]);

/**
 * @typedef {'scheduled' | 'skipped' | 'other'} PassKind
 *   how the timeline draws a pass: filled, struck through, or outlined
 */

/**
 * A pass's card.
 * @typedef {object} PassCard
 * @property {string} title    the satellite's name
 * @property {string} when     "14:32 to 14:46, max 54°, NE to SW"
 * @property {string} words    what will happen
 * @property {'skip' | 'schedule' | null} action
 */

/**
 * A satellite received automatically, as the satellites' settings show it.
 * @typedef {object} AutoRow
 * @property {number} number
 * @property {string} name
 * @property {number | null} radio
 * @property {number} minElevationDeg
 * @property {boolean} imaging
 * @property {{frequencyHz: number, text: string}[]} downlinks   those that Follow takes, or Meteor-M with images
 * @property {number | null} frequencyHz   the one chosen; null: the default, the first by its use
 * @property {boolean} recordAudio
 * @property {string} problem    why it has no passes, or ''
 */

/**
 * The satellite received automatically, or null.
 * @param {ScheduleState} schedule
 * @param {number} number
 * @returns {ScheduleAuto | null}
 */
export function autoOf(schedule, number) {
  return schedule.auto.find((one) => one.number === number) ?? null;
}

/**
 * The schedule's pass of a satellite whose rise lies within MATCH_S of
 * `riseS`, the nearest, or null: the satellites' plugin and the scheduler
 * compute each pass apart.
 * @param {ScheduleState} schedule
 * @param {number} number
 * @param {number | null} riseS
 * @returns {SchedulePass | null}
 */
export function scheduledPass(schedule, number, riseS) {
  if (riseS === null) return null;
  let best = null;
  for (const one of schedule.passes) {
    const away = Math.abs(one.riseS - riseS);
    if (one.number === number && away <= MATCH_S && (!best || away < Math.abs(best.riseS - riseS))) best = one;
  }
  return best;
}

/**
 * How the timeline draws a pass.
 * @param {SchedulePass | null} pass  the schedule's, or null for a satellite not received automatically
 * @returns {PassKind}
 */
export function passKind(pass) {
  if (!pass) return 'other';
  return pass.state === 'scheduled' ? 'scheduled' : pass.state === 'skipped' ? 'skipped' : 'other';
}

/**
 * A receiver by its radio, as the interface names it.
 * @param {number | null} radio
 * @returns {string}
 */
export const receiverText = (radio) => (radio === null ? 'its receiver' : `Receiver ${radio}`);

/**
 * What a pass's taking does, as its card and its notice say it.
 * @param {SchedulePass} pass
 * @returns {string}
 */
function doing(pass) {
  if (pass.imaging) return 'Meteor-M decodes it';
  return pass.recordAudio ? 'Follow takes its downlink and records its audio' : 'Follow takes its downlink';
}

/**
 * Why a pass is skipped, in a sentence.
 * @param {SchedulePass} pass
 * @returns {string}
 */
function skippedWords(pass) {
  switch (pass.why) {
    case 'overlap': return `Skipped: another pass holds ${receiverText(pass.radio)} first.`;
    case 'receiver': return 'Skipped: its receiver was not there at its rise.';
    case 'refused': return `Skipped: ${pass.refused ?? 'the receiver refused it'}.`;
    default: return 'Skipped: the receiver stays as it is.';
  }
}

/**
 * A pass's card on the timeline: what will happen, and the button that
 * changes it. A pass of a satellite not received automatically has none.
 * @param {string} name
 * @param {SatellitePass} pass                  the satellites' plugin's, which the timeline draws
 * @param {ScheduleAuto | null} auto
 * @param {SchedulePass | null} scheduled       the schedule's
 * @param {number} nowS
 * @returns {PassCard}
 */
export function passCard(name, pass, auto, scheduled, nowS) {
  const riseS = scheduled?.riseS ?? pass.riseS, setS = scheduled?.setS ?? pass.setS;
  const highestDeg = scheduled?.highestDeg ?? pass.highestElevationDeg;
  // A pass left out by less than a degree says so: "max 19.6°" under a minimum of 20°, never above what it is.
  const highest = auto && scheduled?.state === 'unscheduled' && Math.round(highestDeg) >= auto.minElevationDeg
    ? (Math.floor(10 * highestDeg) / 10).toFixed(1) : Math.round(highestDeg);
  const riseAz = scheduled?.riseAzimuthDeg ?? pass.riseAzimuthDeg, setAz = scheduled?.setAzimuthDeg ?? pass.setAzimuthDeg;
  const parts = [riseS === null ? (setS === null ? 'up now' : `until ${clockText(setS)}`)
    : setS === null ? `from ${clockText(riseS)}` : `${clockText(riseS)} to ${clockText(setS)}`,
    `max ${highest}°`];
  if (riseAz !== null && setAz !== null) parts.push(`${compassPoint(riseAz)} to ${compassPoint(setAz)}`);
  const when = parts.join(', ');
  if (!auto) return { title: name, when, words: 'Not received automatically: tick Auto on its row.', action: null };
  if (!scheduled) {
    return { title: name, when, words: auto.problem ? `Not scheduled: ${auto.problem}.` : 'Not scheduled yet.',
      action: null };
  }
  const gone = scheduled.setS <= nowS;
  if (scheduled.state === 'scheduled') {
    const how = scheduled.added ? 'Scheduled by hand' : 'Scheduled';
    const from = scheduled.takesS > scheduled.riseS
      ? `, from ${clockText(scheduled.takesS)}, once the other pass has set` : '';
    return { title: name, when, words: `${how} on ${receiverText(scheduled.radio)}${from}: ${doing(scheduled)}.`,
      action: gone ? null : 'skip' };
  }
  if (scheduled.state === 'skipped') {
    // Whatever left it out, scheduled by hand while it lasts: the engine gives it again, its receiver back or free.
    return { title: name, when, words: skippedWords(scheduled), action: gone ? null : 'schedule' };
  }
  return { title: name, when, words: `Below the minimum elevation of ${auto.minElevationDeg}°.`,
    action: gone ? null : 'schedule' };
}

/**
 * The pass whose minute's notice runs on a radio, by the engine's clock,
 * whatever this device's says, the first to take the receiver; null
 * without one.
 * @param {ScheduleState} schedule
 * @param {number | null} radio
 * @returns {SchedulePass | null}
 */
export function noticedPass(schedule, radio) {
  if (radio === null) return null;
  let best = null;
  for (const one of schedule.passes) {
    if (!one.noticed || one.radio !== radio) continue;
    if (!best || one.takesS < best.takesS) best = one;
  }
  return best;
}

/**
 * The status line's notice: "Meteor-M N2-4 takes Receiver 1 in 58 s, until 14:46".
 * @param {SchedulePass} pass
 * @param {number} nowS
 * @returns {string}
 */
export function noticeText(pass, nowS) {
  return `${pass.name} takes ${receiverText(pass.radio)} in ${durationText(pass.takesS - nowS)}, `
    + `until ${clockText(pass.setS)}`;
}

/**
 * The satellites' tab's notice: "Meteor-M N2-4 rises in 58 s, NE, max 54°: Receiver 1 is taken until 14:46"; the
 * status line's for a pass that is up before it takes the receiver.
 * @param {SchedulePass} pass
 * @param {number} nowS
 * @returns {string}
 */
export function bannerText(pass, nowS) {
  if (pass.takesS > pass.riseS) return noticeText(pass, nowS);
  return `${pass.name} rises in ${durationText(pass.riseS - nowS)}, ${compassPoint(pass.riseAzimuthDeg)}, `
    + `max ${Math.round(pass.highestDeg)}°: ${receiverText(pass.radio)} is taken until ${clockText(pass.setS)}`;
}

/**
 * The status line while a pass holds the receiver shown: "Meteor-M N2-4's pass until 14:46".
 * @param {RadioPass} held
 * @returns {string}
 */
export const heldText = (held) => `${held.name}'s pass until ${clockText(held.setS)}`;

/**
 * The satellites' tab while a pass holds a receiver: "Meteor-M N2-4 is up: Meteor-M records it on Receiver 1
 * until 14:46".
 * @param {RadioPass} held
 * @param {number} radio
 * @param {boolean} imaging
 * @returns {string}
 */
export function upText(held, radio, imaging) {
  const what = imaging ? 'Meteor-M records it' : 'Follow takes its downlink';
  return `${held.name} is up: ${what} on ${receiverText(radio)} until ${clockText(held.setS)}`;
}

/**
 * The status line and the satellites' tab while a pass whose Follow stopped holds a receiver: "Follow stopped:
 * ISS's pass holds Receiver 1 until 14:46".
 * @param {RadioPass} held
 * @param {number} radio
 * @returns {string}
 */
export const unfollowedText = (held, radio) => `Follow stopped: ${held.name}'s pass holds ${receiverText(radio)} until `
  + clockText(held.setS);

/**
 * The satellites received automatically, as the satellites' settings show
 * them, in the satellites' order by name; their downlinks from the
 * satellites listed.
 * @param {ScheduleState} schedule
 * @param {Satellite[]} satellites
 * @returns {AutoRow[]}
 */
export function autoRows(schedule, satellites) {
  return schedule.auto.map((auto) => {
    const satellite = satellites.find((one) => one.number === auto.number);
    const downlinks = !satellite ? [] : byUse(satellite.frequencies
      .filter((one) => one.direction === 'downlink'
        && (auto.imaging ? one.use === 'lrpt' : DOWNLINK_USES.includes(one.use)))
      .map((one) => ({ frequencyHz: one.frequencyHz, mode: one.mode, use: one.use, dopplerHz: 0 })))
      .map((one) => ({ frequencyHz: one.frequencyHz, text: downlinkText(one) }));
    return { number: auto.number, name: auto.name ?? satellite?.name ?? `Satellite ${auto.number}`, radio: auto.radio,
      minElevationDeg: auto.minElevationDeg, imaging: auto.imaging, downlinks, frequencyHz: auto.frequencyHz,
      recordAudio: auto.recordAudio, problem: auto.problem ?? '' };
  }).sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base' }) || a.number - b.number);
}

/**
 * A minimum elevation typed, or null when it is not a number within the bounds.
 * @param {string} text  "20", "20°"
 * @returns {number | null}
 */
export function readElevation(text) {
  const trimmed = text.trim().replace(/°$/, '').trim().replace(',', '.');
  if (!/^\d+(\.\d+)?$/.test(trimmed)) return null;
  const value = Number(trimmed);
  return value >= MIN_ELEVATION_RANGE[0] && value <= MIN_ELEVATION_RANGE[1] ? value : null;
}

/**
 * The Auto box's command: ticked on the radio shown, or unticked.
 * @param {number} number
 * @param {boolean} on
 * @param {number} radio  the radio shown
 * @returns {{auto: {number: number, radio: number}} | {untick: number}}
 */
export function autoCommand(number, on, radio) {
  return on ? { auto: { number, radio } } : { untick: number };
}

/**
 * Skip's or Schedule's command, the pass by its satellite and rise.
 * @param {SchedulePass} pass
 * @param {boolean} on
 * @returns {{pass: {number: number, rise_s: number, on: boolean}}}
 */
export function passCommand(pass, on) {
  return { pass: { number: pass.number, rise_s: pass.riseS, on } };
}
