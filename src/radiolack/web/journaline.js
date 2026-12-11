/*
 * DRM's Journaline pages in the interface (docs/design/later-milestones.md,
 * section 6, pull request 7a), as the owner chose on 2026-12-11: a "DRM"
 * tab in the plugins' pane while the station shown sends Journaline, which
 * opens from the chip's details or the tab itself, never by itself. This
 * module decodes the engine's `drm_page` message, keeps the path through
 * the pages as TS 102 979, 4.3 and 7.2.1, lays out the receiver's
 * behaviour, and says what the tab shows; pane.js draws it.
 */

/** The DRM tab's key among the pane's tabs, apart from the plugins' ids. */
export const DRM_TAB = 'drm';

/** The longest path kept (TS 102 979, 4.3: at least 20 objects). */
export const PATH_LIMIT = 20;

/**
 * A menu's link.
 * @typedef {object} PageItem
 * @property {number} id  the object that it opens
 * @property {string} text
 * @property {boolean} received  whether that object has come
 */

/**
 * A Journaline page as the engine sends it.
 * @typedef {object} DrmPage
 * @property {number} id
 * @property {'menu' | 'text' | 'title' | 'list'} kind
 * @property {string} title
 * @property {string | null} body  a plain text message's
 * @property {PageItem[]} items  a menu's links
 * @property {string[][]} rows  a list message's lines, each its columns
 */

/**
 * The engine's answer for one page.
 * @typedef {object} DrmPageAnswer
 * @property {number} service  the Journaline service's short id
 * @property {number} id  the object asked for
 * @property {DrmPage | null} page  null while it has not come
 */

const KINDS = ['menu', 'text', 'title', 'list'];

/**
 * @param {any} value
 * @returns {value is number}
 */
function objectId(value) {
  return Number.isInteger(value) && value >= 0 && value <= 0xFFFF;
}

/**
 * A page from the engine, or null when malformed.
 * @param {any} m
 * @returns {DrmPage | null}
 */
function decodePage(m) {
  if (m === null || typeof m !== 'object' || !objectId(m.id) || !KINDS.includes(m.kind)
    || typeof m.title !== 'string' || !(m.body === null || typeof m.body === 'string')
    || !Array.isArray(m.items) || !Array.isArray(m.rows)) return null;
  /** @type {PageItem[]} */
  const items = [];
  for (const item of m.items) {
    if (item === null || typeof item !== 'object' || !objectId(item.id) || typeof item.text !== 'string') return null;
    items.push({ id: item.id, text: item.text, received: item.received === true });
  }
  /** @type {string[][]} */
  const rows = [];
  for (const row of m.rows) {
    if (!Array.isArray(row) || !row.every((column) => typeof column === 'string')) return null;
    rows.push(row.slice());
  }
  return { id: m.id, kind: m.kind, title: m.title, body: m.body, items, rows };
}

/**
 * The `drm_page` message, or null when malformed.
 * @param {any} m
 * @returns {DrmPageAnswer | null}
 */
export function decodeDrmPage(m) {
  if (m === null || typeof m !== 'object' || !Number.isInteger(m.service) || m.service < 0 || m.service > 3
    || !objectId(m.id)) return null;
  if (m.page === null) return { service: m.service, id: m.id, page: null };
  const page = decodePage(m.page);
  return page && page.id === m.id ? { service: m.service, id: m.id, page } : null;
}

/**
 * The path once a link to `id` is followed: shortened back to `id` when it
 * already holds it, as a link to a menu above does, the oldest left out
 * beyond PATH_LIMIT.
 * @param {number[]} path
 * @param {number} id
 * @returns {number[]}
 */
export function follow(path, id) {
  const at = path.indexOf(id);
  if (at >= 0) return path.slice(0, at + 1);
  return path.concat(id).slice(-PATH_LIMIT);
}

/**
 * The path once Back is pressed: the page before, or the point of entry
 * when none is left.
 * @param {number[]} path
 * @param {number} entry
 * @returns {number[]}
 */
export function back(path, entry) {
  return path.length > 1 ? path.slice(0, -1) : [entry];
}

/**
 * The columns' count of a list message's widest line.
 * @param {string[][]} rows
 */
export function columnCount(rows) {
  return rows.reduce((most, row) => Math.max(most, row.length), 0);
}

/**
 * A Journaline service's name in the tab: its label, or "Service N".
 * @param {{service: number, label: string | null}} entry
 */
export function serviceName(entry) {
  return entry.label ?? `Service ${entry.service + 1}`;
}
