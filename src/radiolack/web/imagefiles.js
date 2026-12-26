/*
 * The plugins' images' PNG files taken by HTTP (docs/design/protocol.md,
 * `GET /plugin-images/...`; docs/design/plugins.md, Meteor-M's images over
 * a slow link), so that a pass of 20 MB does not hold up the sound that
 * the stream carries: the gallery's thumbnails first, then the image shown
 * large, one at a time, and once. What the tab no longer shows ends its
 * download at once. Everything here is apart from the page, for the tests
 * in Node; pane.js says what is wanted and holds the files.
 */

import { OVERLAY_VIEW } from './stream.js';

/** @typedef {import('./stream.js').PluginImage} PluginImage */

/** An image's first view, whatever its name, and its thumbnail, as the engine names them (plugins/core.py). */
export const FIRST_VIEW = 'image';
export const THUMBNAIL_VIEW = 'thumbnail';
/** The files on their way at once, at most, as many as the engine gives a device, one large image among them. */
export const FILES_AT_ONCE = 2;
/** A file that did not come is asked for again after this long. */
export const RETRY_MS = 10_000;

/**
 * One of a plugin's images' files, by its view.
 * @typedef {object} ImageFile
 * @property {number} radio
 * @property {string} plugin
 * @property {number} number
 * @property {string} view
 */

/**
 * Whether an image's files come by HTTP: its engine gives them so when it
 * gives a thumbnail. A small image has none and comes through the stream,
 * as every image from an engine older than them (2026-12-25).
 * @param {PluginImage} image
 */
export const byHttp = (image) => image.thumbnailBytes > 0;

/**
 * The files that a tab wants now, in the order they are taken: the
 * thumbnails that the interface lacks, the newest first, then the image
 * shown large, in its view, its coastlines and borders, and its first view
 * for the map.
 * @param {PluginImage[]} images  newest first
 * @param {{image: PluginImage, view: string, lines: boolean, map: boolean} | null} shown  the image shown large, its
 *   view, empty for the only one, whether its lines are drawn and whether the map shows it
 * @param {(number: number, view: string) => boolean} held
 * @returns {{number: number, view: string}[]}
 */
export function wantedFiles(images, shown, held) {
  const wanted = images.filter(byHttp).map((image) => ({ number: image.number, view: THUMBNAIL_VIEW }));
  if (shown && byHttp(shown.image)) {
    const { image, view, lines, map } = shown;
    const large = view && view !== image.views[0] ? view : FIRST_VIEW;
    wanted.push({ number: image.number, view: large });
    if (lines && image.overlayBytes) wanted.push({ number: image.number, view: OVERLAY_VIEW });
    if (map && large !== FIRST_VIEW) wanted.push({ number: image.number, view: FIRST_VIEW });
  }
  return wanted.filter(({ number, view }) => !held(number, view));
}

/** @param {ImageFile} file */
const pathOf = (file) => `plugin-images/${file.radio}/${file.plugin}/${file.number}/${file.view}`;

/**
 * The files on their way: those that `want` lists, a few at a time, in
 * its order, one that failed again after a while, one no longer listed
 * ended at once.
 */
export class ImageFiles {
  /** @type {ImageFile[]} */
  #wanted = [];
  /** @type {Map<string, {file: ImageFile, abort: AbortController}>} */
  #coming = new Map();
  /** @type {Map<string, ReturnType<typeof setTimeout>>} */
  #failed = new Map();      // the files that did not come, until they are asked for again
  #received;
  #fetch;

  /**
   * @param {(file: ImageFile, png: Blob) => void} received
   * @param {(path: string, options: {signal: AbortSignal}) => Promise<Response>} [fetchFile]  the tests' own
   */
  constructor(received, fetchFile = (path, options) => fetch(path, options)) {
    this.#received = received;
    this.#fetch = fetchFile;
  }

  /** @param {ImageFile[]} files  every file wanted now, those on their way included */
  want(files) {
    this.#wanted = files;
    const paths = new Set(files.map(pathOf));
    for (const [path, { abort }] of this.#coming) {
      if (!paths.has(path)) { this.#coming.delete(path); abort.abort(); }
    }
    for (const [path, timer] of this.#failed) {
      if (!paths.has(path)) { clearTimeout(timer); this.#failed.delete(path); }
    }
    this.#next();
  }

  /** Nothing is wanted any more: the tab closed, or the connection ended. */
  stop() {
    this.want([]);
  }

  #next() {
    for (const file of this.#wanted) {
      if (this.#coming.size >= FILES_AT_ONCE) return;
      const path = pathOf(file);
      if (this.#coming.has(path) || this.#failed.has(path)) continue;
      const large = file.view !== THUMBNAIL_VIEW;
      if (large && [...this.#coming.values()].some((one) => one.file.view !== THUMBNAIL_VIEW)) return;
      this.#take(file, path);
    }
  }

  /** @param {ImageFile} file @param {string} path */
  async #take(file, path) {
    const abort = new AbortController();
    this.#coming.set(path, { file, abort });
    /** @type {Blob | null} */
    let png = null;
    try {
      const response = await this.#fetch(path, { signal: abort.signal });
      if (response.ok) png = await response.blob();
    } catch {
      // Ended by `want`, or cut short: the image left the plugin, the engine is busy or gone.
    }
    if (this.#coming.get(path)?.abort !== abort) return;      // no longer wanted
    this.#coming.delete(path);
    if (png) {
      this.#wanted = this.#wanted.filter((one) => pathOf(one) !== path);
      this.#received(file, png);
    } else {
      this.#failed.set(path, setTimeout(() => { this.#failed.delete(path); this.#next(); }, RETRY_MS));
    }
    this.#next();
  }
}
