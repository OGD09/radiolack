/*
 * What the interface shows of DRM's state (docs/design/later-milestones.md,
 * section 6, pull request 5), as the owner chose on 2026-12-10: a chip
 * beside the mode, whose details a pointer over it or a press on it shows,
 * the station's label under the frequency in place of the band's name, and
 * the station's text message at the head of the status line; since pull
 * request 6c, the VFO's filter on the channel that the decoder reads; and
 * since 6e, the audio services of a station that sends several, listed in
 * the chip's details, where a press chooses the one that plays; and since
 * 7a, the data applications that the station sends, named in the details,
 * a press there showing Journaline's pages in the pane's DRM tab
 * (journaline.js); and since 7b, the slideshow's image there too
 * (slideshow.js).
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
 * @property {DrmApplication[]} applications  the data applications that the station announces, while synchronised
 * @property {DrmJournaline[]} journaline  the Journaline services whose pages have come, while synchronised
 * @property {DrmSlideshow[]} slideshow  the slideshows that show an image or refused one, while synchronised
 */

/**
 * A slideshow that shows an image, or whose latest image was of a format
 * not shown.
 * @typedef {object} DrmSlideshow
 * @property {number} service  its short id
 * @property {string | null} label
 * @property {number | null} id  counts the images shown, the latest's; null before one shows
 * @property {'jpeg' | 'png' | null} kind
 * @property {boolean} refused  whether its latest image was of a format not shown
 */

/**
 * A data application that a station announces.
 * @typedef {object} DrmApplication
 * @property {number} service  the short id of the service that it belongs to
 * @property {string} name  "Journaline", "Slideshow", "Broadcast website", ...
 * @property {string | null} label  that service's label
 */

/**
 * A Journaline service whose pages have come.
 * @typedef {object} DrmJournaline
 * @property {number} service  its short id
 * @property {string | null} label
 * @property {number} entry  the object that it opens on
 * @property {number} objects  the pages kept
 * @property {number} revision  counts their changes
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
 * @param {any} value
 * @returns {string | null}
 */
function label(value) {
  return typeof value === 'string' && value ? value : null;
}

/**
 * The data applications from the engine: those well formed.
 * @param {any} value
 * @returns {DrmApplication[]}
 */
function applications(value) {
  if (!Array.isArray(value)) return [];
  return value.filter((entry) => entry !== null && typeof entry === 'object' && Number.isInteger(entry.service)
    && entry.service >= 0 && entry.service <= 3 && typeof entry.name === 'string' && entry.name)
    .map((entry) => ({ service: entry.service, name: entry.name, label: label(entry.label) }));
}

/**
 * The Journaline services from the engine: those well formed, each once.
 * @param {any} value
 * @returns {DrmJournaline[]}
 */
function journalines(value) {
  if (!Array.isArray(value)) return [];
  const count = (/** @type {any} */ n) => Number.isSafeInteger(n) && n >= 0;
  /** @type {DrmJournaline[]} */
  const out = [];
  for (const entry of value) {
    if (entry === null || typeof entry !== 'object' || !Number.isInteger(entry.service) || entry.service < 0
      || entry.service > 3 || out.some((known) => known.service === entry.service)
      || !Number.isInteger(entry.entry) || entry.entry < 0 || entry.entry > 0xFFFF
      || !count(entry.objects) || !count(entry.revision)) continue;
    out.push({ service: entry.service, label: label(entry.label), entry: entry.entry, objects: entry.objects,
      revision: entry.revision });
  }
  return out;
}

/**
 * The slideshows from the engine: those well formed, each once.
 * @param {any} value
 * @returns {DrmSlideshow[]}
 */
function slideshows(value) {
  if (!Array.isArray(value)) return [];
  /** @type {DrmSlideshow[]} */
  const out = [];
  for (const entry of value) {
    if (entry === null || typeof entry !== 'object' || !Number.isInteger(entry.service) || entry.service < 0
      || entry.service > 3 || out.some((known) => known.service === entry.service)) continue;
    const shown = Number.isSafeInteger(entry.id) && entry.id >= 1 && (entry.kind === 'jpeg' || entry.kind === 'png');
    const refused = entry.refused === true;
    if (!shown && !refused) continue;
    out.push({ service: entry.service, label: label(entry.label), id: shown ? entry.id : null,
      kind: shown ? entry.kind : null, refused });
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
    applications: applications(m.applications),
    journaline: journalines(m.journaline),
    slideshow: slideshows(m.slideshow),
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
 * Whether the station shown sends Journaline pages that have come: the DRM
 * tab shows them.
 * @param {DrmState | null} drm
 */
export function hasPages(drm) {
  return !!drm && drm.state === 'synchronised' && drm.journaline.length > 0;
}

/**
 * Whether a slideshow of the station shown shows an image: the DRM tab
 * shows it.
 * @param {DrmState | null} drm
 */
export function hasSlides(drm) {
  return !!drm && drm.state === 'synchronised' && drm.slideshow.some((entry) => entry.id !== null);
}

/**
 * The text of the chip's details' button that opens the DRM tab, or '' when
 * it has nothing to show.
 * @param {DrmState | null} drm
 */
export function showText(drm) {
  const pages = hasPages(drm), slides = hasSlides(drm);
  if (pages && slides) return 'Show the pages and the slideshow';
  return pages ? 'Show the pages' : slides ? 'Show the slideshow' : '';
}

/**
 * The data that the station sends, in a line of the chip's details: those
 * that the interface shows first, then the others, "not shown".
 * @param {DrmState | null} drm
 */
export function dataText(drm) {
  if (!drm || drm.state !== 'synchronised' || !drm.applications.length) return '';
  const names = [...new Set(drm.applications.map((application) => application.name))];
  const decoded = ['Journaline', 'Slideshow'];
  const refused = drm.slideshow.some((entry) => entry.refused);
  const shown = names.filter((name) => decoded.includes(name))
    .map((name) => (name === 'Slideshow' && refused ? 'Slideshow (image format not shown)' : name));
  const others = names.filter((name) => !decoded.includes(name));
  return [shown.length ? `Data: ${shown.join(', ')}` : '',
    others.length ? `${shown.length ? 'also ' : 'Data: '}${others.join(', ')}, not shown` : ''].filter(Boolean)
    .join('; ');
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
      const data = dataText(drm);
      if (data) lines.push(data);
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
