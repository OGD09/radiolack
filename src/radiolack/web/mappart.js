/*
 * Decode's Map part (docs/design/plugins.md, Decode and the plugin's tab):
 * the antenna's position and the maps' background, which serve every map
 * and belong to no plugin. Both are set on this computer's interfaces
 * alone; a remote device's shows them and says where they are set. The
 * position is typed in decimal degrees, a pasted "latitude, longitude"
 * filling both fields, which map.js reads. The background is Natural
 * Earth, offline, OpenStreetMap, a custom tile server, whose address and
 * attribution the engine checks (tiles.py), or a tile file on this
 * computer, which the engine reads first; each kept while another is
 * chosen.
 */

import { degreesText, parseDegrees, readPosition, splitPair } from './map.js';

/** @typedef {import('./stream.js').EngineStream} Stream */
/** @typedef {import('./stream.js').AntennaPosition} AntennaPosition */
/** @typedef {import('./stream.js').MapTiles} MapTiles */

const WHERE_LOCAL = 'Where the maps centre and draw their range rings, in decimal degrees; a pasted "latitude, '
  + 'longitude" fills both. Kept on this computer and sent nowhere else than to Radiolack\'s own interfaces.';
const WHERE_REMOTE = "Set in Decode on the computer that runs Radiolack: this device's maps follow it.";
const SOURCE_LOCAL = "An online background comes from its tile server through Radiolack, only the tiles in view, "
  + "which it keeps in its cache: the server then learns this computer's address and the places the maps show.";
const SOURCE_FILE = 'A tile file is read on this computer, without the network, and serves every interface.';
const SOURCE_REMOTE = 'Chosen in Decode on the computer that runs Radiolack.';

export class MapPart {
  /** @type {Stream} */
  #stream;
  /** @type {AntennaPosition | null} */
  #position = null;
  #latitude = /** @type {HTMLInputElement} */ (document.getElementById('map-lat'));
  #longitude = /** @type {HTMLInputElement} */ (document.getElementById('map-lon'));
  #forget = /** @type {HTMLButtonElement} */ (document.getElementById('map-clear'));
  #message = /** @type {HTMLElement} */ (document.getElementById('map-msg'));
  #where = /** @type {HTMLElement} */ (document.getElementById('map-where'));
  /** @type {MapTiles | null} */
  #tiles = null;
  /** @type {'custom' | 'file' | null} */
  #asked = null;              // Custom or File chosen without one kept: its fields wait for one
  #source = /** @type {HTMLSelectElement} */ (document.getElementById('map-source'));
  #custom = /** @type {HTMLElement} */ (document.getElementById('map-custom'));
  #url = /** @type {HTMLInputElement} */ (document.getElementById('map-url'));
  #attribution = /** @type {HTMLInputElement} */ (document.getElementById('map-attribution'));
  #use = /** @type {HTMLButtonElement} */ (document.getElementById('map-custom-use'));
  #fileBox = /** @type {HTMLElement} */ (document.getElementById('map-file'));
  #file = /** @type {HTMLInputElement} */ (document.getElementById('map-file-path'));
  #useFile = /** @type {HTMLButtonElement} */ (document.getElementById('map-file-use'));
  #fileProblem = /** @type {HTMLElement} */ (document.getElementById('map-file-problem'));
  #sourceMessage = /** @type {HTMLElement} */ (document.getElementById('map-source-msg'));
  #sourceNote = /** @type {HTMLElement} */ (document.getElementById('map-source-note'));

  /** @param {Stream} stream */
  constructor(stream) {
    this.#stream = stream;
    for (const field of [this.#latitude, this.#longitude]) {
      field.addEventListener('change', () => this.#submit());
      field.addEventListener('keydown', (event) => {
        // Enter brings the change event, which submits.
        if (event.key === 'Escape' && field.value !== this.#text(field)) {
          field.value = this.#text(field);      // back to the position in use, the menu staying open
          this.#message.textContent = '';
          event.stopPropagation();
        }
      });
      field.addEventListener('paste', (event) => {
        const pair = splitPair(event.clipboardData?.getData('text') ?? '');
        if (!pair) return;
        event.preventDefault();
        [this.#latitude.value, this.#longitude.value] = pair;
        this.#submit();
      });
    }
    this.#forget.addEventListener('click', () => {
      this.#latitude.value = '';
      this.#longitude.value = '';
      this.#submit();
    });
    this.#source.addEventListener('change', () => this.#chooseSource());
    this.#use.addEventListener('click', () => this.#useCustom());
    for (const field of [this.#url, this.#attribution]) {
      field.addEventListener('keydown', (event) => {
        if (event.key === 'Enter') this.#useCustom();
      });
    }
    this.#useFile.addEventListener('click', () => this.#chooseFile());
    this.#file.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') this.#chooseFile();
    });
    this.#sync();
    this.#syncTiles();
  }

  /** A new connection: a remote device only shows the position and the background. */
  reset() {
    this.#message.textContent = '';
    this.#asked = null;
    this.#say('');
    this.#sync();
    this.#syncTiles(true);
  }

  /** @param {MapTiles} tiles */
  setTiles(tiles) {
    this.#tiles = tiles;
    if (tiles.source === this.#asked) this.#asked = null;
    this.#say('');
    this.#syncTiles();
  }

  /** @param {string} message  the engine's refusal */
  tilesRefused(message) {
    this.#say(`Refused: ${message}.`);
    this.#syncTiles();
  }

  /** @param {string} text */
  #say(text) {
    this.#sourceMessage.textContent = text;
    this.#sourceMessage.hidden = !text;
  }

  #chooseSource() {
    const source = /** @type {'none' | 'osm' | 'custom' | 'file'} */ (this.#source.value);
    if ((source === 'custom' && !this.#tiles?.customUrl) || (source === 'file' && !this.#tiles?.file)) {
      // None kept yet: its fields first.
      this.#asked = source;
      this.#say('');
      this.#syncTiles();
      (source === 'custom' ? this.#url : this.#file).focus();
      return;
    }
    this.#asked = null;
    this.#say(this.#stream.setMapTiles(source) ? '' : 'Not connected to Radiolack.');
    this.#syncTiles();
  }

  #chooseFile() {
    if (this.#stream.remote) return;
    const file = this.#file.value.trim();
    if (!file) {
      this.#say("Give the tile file's full path.");
      this.#file.focus();
      return;
    }
    this.#say(this.#stream.setMapTiles('file', { file }) ? 'Reading the file\u2026' : 'Not connected to Radiolack.');
  }

  #useCustom() {
    if (this.#stream.remote) return;
    const url = this.#url.value.trim();
    const attribution = this.#attribution.value.trim();
    if (!url || !attribution) {
      this.#say(url ? "Give the attribution that the server's terms ask for." : "Give the tile server's address.");
      (url ? this.#attribution : this.#url).focus();
      return;
    }
    this.#say(this.#stream.setMapTiles('custom', { url, attribution }) ? '' : 'Not connected to Radiolack.');
  }

  /**
   * @param {boolean} [force]  the custom server's and the file's fields go back to those kept, even while typed in
   */
  #syncTiles(force = false) {
    const remote = this.#stream.remote;
    const tiles = this.#tiles;
    const source = this.#asked ?? tiles?.source ?? 'none';
    if (this.#source.value !== source) this.#source.value = source;
    this.#source.disabled = remote || !tiles;
    this.#custom.hidden = remote || source !== 'custom';
    this.#fileBox.hidden = remote || source !== 'file';
    for (const [field, kept] of /** @type {[HTMLInputElement, string | null | undefined][]} */ ([
      [this.#url, tiles?.customUrl], [this.#attribution, tiles?.customAttribution], [this.#file, tiles?.file]])) {
      if (force || document.activeElement !== field) field.value = kept ?? '';
    }
    const problem = tiles?.source === 'file' && tiles.fileProblem
      ? `The file cannot be read: ${tiles.fileProblem}. Use this file again once it can.` : '';
    if (this.#fileProblem.textContent !== problem) this.#fileProblem.textContent = problem;
    this.#fileProblem.hidden = !problem;
    this.#sourceNote.textContent = remote ? SOURCE_REMOTE : source === 'file' ? SOURCE_FILE : SOURCE_LOCAL;
  }

  /** @param {AntennaPosition | null} position */
  set(position) {
    this.#position = position;
    this.#message.textContent = '';
    this.#sync();
  }

  /** @param {string} message  the engine's refusal */
  refused(message) {
    this.#message.textContent = `Refused: ${message}.`;
    this.#sync(true);
  }

  /** @param {HTMLInputElement} field */
  #text(field) {
    if (!this.#position) return '';
    return degreesText(field === this.#latitude ? this.#position.latitude : this.#position.longitude);
  }

  /**
   * Whether a field holds the position in use, as typed: "2.294481" once
   * the engine rounded it to 2.29448, for instance.
   * @param {HTMLInputElement} field
   */
  #holdsPosition(field) {
    if (!this.#position) return false;
    const typed = Math.round(parseDegrees(field.value) * 1e5) / 1e5;
    return typed === (field === this.#latitude ? this.#position.latitude : this.#position.longitude);
  }

  /**
   * @param {boolean} [force]  the fields go back to the position in use, even one being typed in; without it, a
   *   field being typed in is written only when it holds that position, so that Escape then closes the menu
   */
  #sync(force = false) {
    const remote = this.#stream.remote;
    for (const field of [this.#latitude, this.#longitude]) {
      field.readOnly = remote;
      if (force || document.activeElement !== field || this.#holdsPosition(field)) field.value = this.#text(field);
    }
    this.#forget.hidden = remote;
    this.#forget.disabled = !this.#position;
    this.#where.textContent = remote ? WHERE_REMOTE : WHERE_LOCAL;
  }

  #submit() {
    if (this.#stream.remote) return;
    const latitudeText = this.#latitude.value;
    const longitudeText = this.#longitude.value;
    // One field filled: the other is still to type.
    if (!latitudeText.trim() !== !longitudeText.trim()) {
      this.#message.textContent = '';
      return;
    }
    const { position, error } = readPosition(latitudeText, longitudeText);
    if (error) {
      this.#message.textContent = error;
      return;
    }
    const same = position === null ? this.#position === null : this.#position !== null
      && position.latitude === this.#position.latitude && position.longitude === this.#position.longitude;
    if (same) {
      this.#sync(true);
      return;
    }
    this.#message.textContent = this.#stream.setAntennaPosition(position) ? '' : 'Not connected to Radiolack.';
  }
}
