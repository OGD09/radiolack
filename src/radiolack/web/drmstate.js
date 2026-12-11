/*
 * What the interface shows of DRM's state (docs/design/later-milestones.md,
 * section 6, pull request 5), as the owner chose on 2026-12-10: a chip
 * beside the mode, whose details a pointer over it or a press on it shows,
 * the station's label under the frequency in place of the band's name, and
 * the station's text message at the head of the status line; since pull
 * request 6c, the VFO's filter on the channel that the decoder reads; and
 * since 6e, the audio services of a station that sends several, listed in
 * the chip's details, where a press chooses the one that plays.
 */

/**
 * DRM's state, the demodulation state's `drm` (docs/design/protocol.md).
 * @typedef {object} DrmState
 * @property {string} state  unavailable, searching, no signal, am, unsupported or synchronised
 * @property {string | null} why  why nothing plays, when the engine says
 * @property {number | null} snrDb  the signal-to-noise ratio, dB, while synchronised
 * @property {number} framesLost  multiplex frames lost since the decoder started
 * @property {boolean} incomplete  whether part of the channel is missing
 * @property {string | null} label  the station's label, while synchronised
 * @property {string | null} text  the station's text message, while synchronised
 * @property {string | null} coding  AAC or xHE-AAC, once the station names it
 * @property {boolean | null} sbr  with AAC, whether it carries SBR
 * @property {string | null} audioMode  mono, parametric stereo or stereo
 * @property {boolean} playing  whether its audio plays
 * @property {[number, number] | null} passband  the channel that the decoder reads, Hz from the VFO, which the VFO's filter follows
 * @property {DrmService[]} services  the station's audio services, while synchronised
 * @property {number | null} service  the id of the one that plays
 */

/**
 * One of a station's audio services.
 * @typedef {object} DrmService
 * @property {number} id  its short id, 0 to 3
 * @property {string | null} label  its label, once the station sends it
 */

const STATES = ['unavailable', 'searching', 'no signal', 'am', 'unsupported', 'synchronised'];

/**
 * A channel's edges from the engine, Hz from the VFO, or null.
 * @param {any} value
 * @returns {[number, number] | null}
 */
function band(value) {
  if (!Array.isArray(value) || value.length !== 2) return null;
  const [low, high] = value;
  return Number.isFinite(low) && Number.isFinite(high) && low < high ? [low, high] : null;
}

/**
 * The audio services from the engine: those well formed, each id once.
 * @param {any} value
 * @returns {DrmService[]}
 */
function services(value) {
  if (!Array.isArray(value)) return [];
  /** @type {DrmService[]} */
  const out = [];
  for (const entry of value) {
    if (entry === null || typeof entry !== 'object') continue;
    const { id, label } = entry;
    if (!Number.isInteger(id) || id < 0 || id > 3 || out.some((known) => known.id === id)) continue;
    out.push({ id, label: typeof label === 'string' && label ? label : null });
  }
  return out;
}

/**
 * The demodulation state's `drm`, or null when absent or malformed.
 * @param {any} m
 * @returns {DrmState | null}
 */
export function decodeDrm(m) {
  if (m === null || typeof m !== 'object' || !STATES.includes(m.state)) return null;
  const text = (/** @type {any} */ value) => (typeof value === 'string' && value ? value : null);
  return {
    state: m.state,
    why: text(m.why),
    snrDb: Number.isFinite(m.snr_db) ? m.snr_db : null,
    framesLost: Number.isSafeInteger(m.frames_lost) && m.frames_lost >= 0 ? m.frames_lost : 0,
    incomplete: m.incomplete === true,
    label: text(m.label),
    text: text(m.text),
    coding: text(m.coding),
    sbr: typeof m.sbr === 'boolean' ? m.sbr : null,
    audioMode: text(m.audio_mode),
    playing: m.playing === true,
    passband: band(m.passband_hz),
    services: services(m.services),
    service: Number.isInteger(m.service) ? m.service : null,
  };
}

/**
 * A service's name: its label, or its place in the list before the station sends one.
 * @param {DrmService} service
 * @param {number} index
 */
function serviceName(service, index) {
  return service.label ?? `Service ${index + 1}`;
}

/**
 * The audio services to choose among in the chip's details, while a station
 * that sends several plays: each with its name and whether it plays.
 * @param {DrmState | null} drm
 * @returns {{id: number, name: string, playing: boolean}[]}
 */
export function serviceChoices(drm) {
  if (!drm || drm.state !== 'synchronised' || drm.services.length < 2) return [];
  return drm.services.map((service, index) => ({
    id: service.id, name: serviceName(service, index), playing: service.id === drm.service,
  }));
}

/**
 * The chip's text: the signal-to-noise ratio while it plays, else what it does or why it is silent.
 * @param {DrmState | null} drm
 */
export function chipText(drm) {
  if (!drm) return '';
  switch (drm.state) {
    case 'unavailable': return 'not installed';
    case 'searching': return 'searching';
    case 'no signal': return 'no DRM';
    case 'am': return 'AM, not DRM';
    case 'unsupported': return 'not supported';
    default:
      if (drm.why) return 'no audio';
      if (!drm.playing) return 'starting';
      return drm.snrDb === null ? 'playing' : `${drm.snrDb} dB`;
  }
}

/**
 * Whether the chip shows as on: the audio plays.
 * @param {DrmState | null} drm
 */
export function chipOn(drm) {
  return !!drm && drm.state === 'synchronised' && drm.playing && !drm.why;
}

/**
 * The audio coding in words: "AAC with SBR, parametric stereo, played in mono".
 * @param {DrmState} drm
 */
export function codingText(drm) {
  if (!drm.coding) return '';
  let text = drm.coding + (drm.sbr ? ' with SBR' : '');
  if (drm.audioMode) text += `, ${drm.audioMode}`;
  if (drm.audioMode && drm.audioMode !== 'mono') text += ', played in mono';
  return text;
}

/**
 * The chip's details, a line each: what a pointer over it or a press on it shows.
 * @param {DrmState | null} drm
 * @returns {string[]}
 */
export function details(drm) {
  if (!drm) return [];
  const sentence = (/** @type {string} */ text) => text.charAt(0).toUpperCase() + text.slice(1)
    + (/[.!?]$/.test(text) ? '' : '.');
  switch (drm.state) {
    case 'unavailable':
      return [sentence(drm.why ?? 'DRM needs the radiolack-drm package')];
    case 'searching':
      return ['Looking for a DRM signal at the VFO.'];
    case 'no signal':
      return ['No DRM signal at the VFO.'];
    case 'am':
      return ['An AM broadcast at the VFO, not DRM: AM or SAM plays it.'];
    case 'unsupported':
      return [sentence(drm.why ?? 'This DRM signal is not supported yet')];
    default: {
      const lines = [];
      if (drm.label) lines.push(drm.label);
      const choices = serviceChoices(drm);
      if (choices.length) lines.push(`${choices.length} services: ${choices.map((choice) => choice.name).join(', ')}`);
      if (drm.snrDb !== null) lines.push(`Signal to noise ${drm.snrDb} dB`);
      const coding = codingText(drm);
      if (coding) lines.push(coding);
      lines.push(drm.framesLost === 1 ? '1 frame lost' : `${drm.framesLost} frames lost`);
      if (drm.incomplete) lines.push('Part of the channel does not arrive.');
      if (drm.why) lines.push(`No audio: ${drm.why}`);
      return lines;
    }
  }
}

/**
 * The station's label, in place of the band's name under the frequency, while synchronised.
 * @param {DrmState | null} drm
 */
export function stationLabel(drm) {
  return drm && drm.state === 'synchronised' ? drm.label : null;
}

/**
 * The station's text message, at the head of the status line, while synchronised.
 * @param {DrmState | null} drm
 */
export function statusText(drm) {
  return drm && drm.state === 'synchronised' && drm.text ? drm.text.replace(/\s+/g, ' ').trim() : '';
}
