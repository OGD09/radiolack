/*
 * DRM's slideshow in the interface (docs/design/later-milestones.md,
 * section 6, pull request 7b), as the owner chose on 2026-12-11: the image
 * that a station's slideshow shows, in the pane's DRM tab beside
 * Journaline's pages, the latest alone, kept in memory until the VFO moves,
 * and saved in the Downloads folder only when Save is pressed. The
 * `drm_slide` message decoded, the image's kind told by its first bytes,
 * JPEG or PNG and nothing else, never by what the station declares, the
 * views that the DRM tab offers, and a saved image's name, Radiolack's
 * own, never the station's.
 */

/**
 * The engine's answer for a slideshow's image (docs/design/protocol.md,
 * the `drm_slide` message), its bytes decoded.
 * @typedef {object} DrmSlide
 * @property {number} service  the slideshow's short id
 * @property {number} id  counts the images shown, this one's
 * @property {'jpeg' | 'png'} kind
 * @property {Uint8Array<ArrayBuffer>} bytes
 */

/** The MIME type of each kind. */
export const MIME = { jpeg: 'image/jpeg', png: 'image/png' };

/** How each kind's bytes begin. */
const SIGNATURES = { jpeg: [0xFF, 0xD8, 0xFF], png: [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A] };

/** TS 101 499, 9.2.2: an image's bytes at most, as the engine keeps them. */
const MAX_BYTES = 460_800;

/**
 * The `drm_slide` message, or null when the slideshow shows nothing or the
 * message is malformed: bytes that are no JPEG or PNG. The kind is the
 * bytes', whatever the message names.
 * @param {any} m
 * @returns {DrmSlide | null}
 */
export function decodeDrmSlide(m) {
  if (m === null || typeof m !== 'object' || !Number.isInteger(m.service) || m.service < 0 || m.service > 3
    || !Number.isSafeInteger(m.id) || m.id < 1
    || typeof m.data !== 'string' || m.data.length > Math.ceil(MAX_BYTES / 3) * 4) return null;
  let text;
  try {
    text = atob(m.data);
  } catch {
    return null;
  }
  const bytes = Uint8Array.from(text, (c) => c.charCodeAt(0));
  const kind = kindOf(bytes);
  return kind && { service: m.service, id: m.id, kind, bytes };
}

/**
 * JPEG or PNG, as an image's first bytes tell, or null.
 * @param {Uint8Array} bytes
 * @returns {'jpeg' | 'png' | null}
 */
export function kindOf(bytes) {
  const starts = (/** @type {number[]} */ signature) => bytes.length >= signature.length
    && signature.every((byte, n) => bytes[n] === byte);
  return starts(SIGNATURES.png) ? 'png' : starts(SIGNATURES.jpeg) ? 'jpeg' : null;
}

/**
 * The views that the DRM tab offers for a station: its pages, its
 * slideshow, or both, pages first.
 * @param {boolean} pages
 * @param {boolean} slides
 * @returns {('pages' | 'slideshow')[]}
 */
export function drmViews(pages, slides) {
  /** @type {('pages' | 'slideshow')[]} */
  const views = [];
  if (pages) views.push('pages');
  if (slides) views.push('slideshow');
  return views;
}

/**
 * The name under which Save writes an image, as Radiolack names its
 * recordings: when it came, in UTC, the VFO's frequency and the extension
 * of its kind, never anything that the station sent.
 * @param {'jpeg' | 'png'} kind
 * @param {Date} came
 * @param {number} frequencyHz
 */
export function slideName(kind, came, frequencyHz) {
  const two = (/** @type {number} */ n) => String(n).padStart(2, '0');
  const stamp = `${came.getUTCFullYear()}-${two(came.getUTCMonth() + 1)}-${two(came.getUTCDate())}_`
    + `${two(came.getUTCHours())}-${two(came.getUTCMinutes())}-${two(came.getUTCSeconds())}Z`;
  return `${stamp}_${(frequencyHz / 1e6).toFixed(6)}MHz_DRM-slide.${kind === 'jpeg' ? 'jpg' : 'png'}`;
}
