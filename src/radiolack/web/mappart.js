/*
 * Decode's Map part (docs/design/plugins.md, Decode and the plugin's tab):
 * the antenna's position, which serves every map and belongs to no
 * plugin. Typed on this computer's interfaces alone, in decimal degrees, a
 * pasted "latitude, longitude" filling both fields; a remote device's
 * shows it and says where it is set. map.js reads what is typed.
 */

import { degreesText, parseDegrees, readPosition, splitPair } from './map.js';

/** @typedef {import('./stream.js').EngineStream} Stream */
/** @typedef {import('./stream.js').AntennaPosition} AntennaPosition */

const WHERE_LOCAL = 'Where the maps centre and draw their range rings, in decimal degrees; a pasted "latitude, '
  + 'longitude" fills both. Kept on this computer and sent nowhere else than to Radiolack\'s own interfaces.';
const WHERE_REMOTE = "Set in Decode on the computer that runs Radiolack: this device's maps follow it.";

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
    this.#sync();
  }

  /** A new connection: a remote device only shows the position. */
  reset() {
    this.#message.textContent = '';
    this.#sync();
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
