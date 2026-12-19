/*
 * The map's settings, set from the map itself (docs/design/map-settings.md,
 * The settings in the map): a card that the map's Map settings button
 * opens, a sheet from the bottom edge on one view. Its first part is the
 * map of the plugin shown: its background, which the engine keeps for
 * each plugin, and its range rings and their colour, each plugin's own
 * and this interface's own, kept with its preferences as one text per
 * plugin, `map.ID`. Its second is every map's: the antenna's position, and
 * the custom tile server and the tile file, which any map may show. The
 * background, the position, the server and the file are set on this
 * computer's interfaces alone; a remote device's shows the background
 * and the position and says where they are set. The position is typed in
 * decimal degrees, a pasted "latitude, longitude" filling both fields,
 * which map.js reads. A background is Natural Earth, offline,
 * OpenStreetMap, EOX's Sentinel-2 satellite imagery, the custom tile
 * server, whose address and attribution the engine checks (tiles.py), or
 * the tile file on this computer, which the engine reads first; the
 * server and the file kept while no map shows them. The page holds one
 * card, as it holds one map.
 */

import { closeButton } from './icons.js';
import { degreesText, parseDegrees, readPosition, splitPair } from './map.js';
import { possessive } from './plugins.js';
import { mapBackgroundOf } from './stream.js';
import { DEFAULT_RING_COLOUR, RING_CHOICES, RING_COLOURS, ringChoiceText } from './units.js';

/** @typedef {import('./stream.js').EngineStream} Stream */
/** @typedef {import('./stream.js').AntennaPosition} AntennaPosition */
/** @typedef {import('./stream.js').MapTiles} MapTiles */
/** @typedef {import('./stream.js').MapBackgroundState} MapBackgroundState */
/** @typedef {import('./units.js').DistanceUnit} DistanceUnit */
/** @typedef {import('./units.js').RingChoice} RingChoice */
/** @typedef {import('./units.js').RingColourName} RingColourName */
/**
 * A plugin's map as this interface draws it: its range rings and their colour; how much its background's tiles are
 * dimmed under its drawing; whose labels show, the names, the names with their altitudes, or the selected entity's
 * alone; and how long its tracks are, the plugin's whole, a quarter of it, or none (map-settings.md, Three more
 * settings).
 * @typedef {{rings: RingChoice, colour: RingColourName, dim: Dimming, labels: Labels, tracks: Tracks}} MapPreferences
 */
/** @typedef {'strong' | 'light' | 'none'} Dimming */
/** @typedef {'name' | 'altitude' | 'none'} Labels */
/** @typedef {'full' | 'quarter' | 'none'} Tracks */

/** The preferences' name of a plugin's map is this, then the plugin's id. */
const MAP_PREFERENCE = 'map.';
// A plugin's id as the preferences' names hold it, 40 characters at most with the prefix (preferences.py).
const PLUGIN_ID = /^[a-z][a-z0-9_]{0,35}$/;
// The longest text that a preference holds (preferences.py, MAX_TEXT).
const MAX_TEXT = 100;
/** @type {Readonly<MapPreferences>} */
export const DEFAULT_MAP_PREFERENCES = Object.freeze({
  rings: 'auto', colour: DEFAULT_RING_COLOUR, dim: 'strong', labels: 'name', tracks: 'full' });
// Each field of a map's text, in its order, and the values it takes, its default among them.
const FIELDS = /** @type {const} */ ({
  rings: RING_CHOICES, colour: Object.keys(RING_COLOURS), dim: ['strong', 'light', 'none'],
  labels: ['name', 'altitude', 'none'], tracks: ['full', 'quarter', 'none'] });
/** How much each dimming darkens the tiles. */
export const DIMMING = Object.freeze({ strong: 0.45, light: 0.2, none: 0 });

/**
 * A track's length as the Tracks setting names it: "2 min", "30 s", "1 h".
 * @param {number} seconds
 * @returns {string}
 */
export function durationText(seconds) {
  if (seconds < 60) return `${Math.round(seconds)} s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
  return `${Math.round(seconds / 360) / 10} h`;
}

/**
 * How long a map's tracks last, in seconds, for its plugin's ``trackS``: never longer than the plugin keeps them.
 * @param {Tracks} tracks
 * @param {number} trackS
 * @returns {number}
 */
export function trackSeconds(tracks, trackS) {
  return tracks === 'full' ? trackS : tracks === 'quarter' ? trackS / 4 : 0;
}

/**
 * The preferences' name of ``plugin``'s map, or null for an id that it cannot name.
 * @param {string} plugin
 * @returns {string | null}
 */
export function mapPreferenceName(plugin) {
  return PLUGIN_ID.test(plugin) ? `${MAP_PREFERENCE}${plugin}` : null;
}

/**
 * The plugin whose map a preference's name names, or null for another preference.
 * @param {string} name
 * @returns {string | null}
 */
export function mapPreferencePlugin(name) {
  if (!name.startsWith(MAP_PREFERENCE)) return null;
  const plugin = name.slice(MAP_PREFERENCE.length);
  return PLUGIN_ID.test(plugin) ? plugin : null;
}

/**
 * A map's text, `rings=auto;colour=blue`, as its fields: the others kept, in their order, for a newer interface's.
 * @param {string} text
 * @returns {[string, string][]}
 */
function fieldsOf(text) {
  return text.split(';').flatMap((part) => {
    const at = part.indexOf('=');
    return at > 0 ? [/** @type {[string, string]} */ ([part.slice(0, at), part.slice(at + 1)])] : [];
  });
}

/**
 * A plugin's map as this interface's preferences keep it: each field of its text, or its default when the text
 * leaves it out or holds a value it does not take; without a text, ``fallback``, the interface's own rings and colour
 * from before each map had its own, and the other fields' defaults.
 * @param {unknown} text
 * @param {{rings: unknown, colour: unknown}} fallback
 * @returns {MapPreferences}
 */
export function readMapPreferences(text, fallback) {
  /** @type {Record<string, unknown>} */
  const given = typeof text === 'string' ? Object.fromEntries(fieldsOf(text)) : fallback;
  /** @type {(key: keyof typeof FIELDS) => string} */
  const pick = (key) => {
    const value = given[key];
    return typeof value === 'string' && /** @type {readonly string[]} */ (FIELDS[key]).includes(value)
      ? value : DEFAULT_MAP_PREFERENCES[key];
  };
  return /** @type {MapPreferences} */ (Object.fromEntries(Object.keys(FIELDS).map((key) => [key,
    pick(/** @type {keyof typeof FIELDS} */ (key))])));
}

/**
 * A map's text with ``preferences`` in it: the fields of ``text`` that this interface does not know kept after them,
 * as long as the text fits a preference.
 * @param {unknown} text
 * @param {MapPreferences} preferences
 * @returns {string}
 */
export function writeMapPreferences(text, preferences) {
  const own = Object.keys(FIELDS).map((key) => `${key}=${preferences[/** @type {keyof MapPreferences} */ (key)]}`)
    .join(';');
  const others = typeof text === 'string'
    ? fieldsOf(text).filter(([key]) => !Object.hasOwn(FIELDS, key)).map(([key, value]) => `${key}=${value}`) : [];
  const whole = [own, ...others].join(';');
  return whole.length <= MAX_TEXT ? whole : own;
}

const WHERE_LOCAL = 'Where the maps centre and draw their range rings, in decimal degrees; a pasted "latitude, '
  + 'longitude" fills both. Kept on this computer and sent nowhere else than to Radiolack\'s own interfaces.';
const WHERE_REMOTE = "Set under Map settings on the computer that runs Radiolack: this device's maps follow it.";
const SOURCE_LOCAL = "An online background comes from its tile server through Radiolack, only the tiles in view, "
  + "which it keeps in its cache: the server then learns this computer's address and the places the maps show.";
const SOURCE_FILE = 'A tile file is read on this computer, without the network, and serves every interface.';
const SOURCE_REMOTE = 'Chosen on the computer that runs Radiolack.';
const RINGS_NOTE = "This device's own. Automatic spaces the five rings to the map's zoom; the other choices, in the "
  + 'distance unit, keep their step.';
/** @type {[Dimming, string][]} */
const DIMMINGS = [['strong', 'Strong'], ['light', 'Light'], ['none', 'None']];
/** @type {[Labels, string][]} */
const LABELS = [['name', 'Names'], ['altitude', 'Names and altitudes'], ['none', 'None']];
/** @type {[string, string][]} */
const SOURCES = [['none', 'Natural Earth (offline)'], ['osm', 'OpenStreetMap (online)'],
  ['satellite', 'Satellite (online)'], ['custom', 'Custom tile server (online)'], ['file', 'Tile file (offline)']];

/**
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {string} [className]
 * @param {string} [text]
 * @returns {HTMLElementTagNameMap[K]}
 */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/**
 * A labelled field.
 * @param {string} id
 * @param {string} label
 * @param {HTMLInputElement | HTMLSelectElement} control
 */
function field(id, label, control) {
  control.id = id;
  const box = el('div', 'field');
  const name = el('label', '', label);
  name.htmlFor = id;
  box.append(name, control);
  return box;
}

/**
 * A text field as the position's and the background's are.
 * @param {string} placeholder
 * @param {string} [inputMode]
 */
function textInput(placeholder, inputMode) {
  const input = el('input');
  input.type = 'text';
  input.autocomplete = 'off';
  input.spellcheck = false;
  input.placeholder = placeholder;
  if (inputMode) input.inputMode = inputMode;
  return input;
}

/** @param {string} text @param {string} id */
function button(text, id) {
  const b = el('button', 'btn', text);
  b.type = 'button';
  b.id = id;
  return b;
}

/**
 * @param {string} id
 * @param {boolean} [status]  a status that a screen reader reads as it changes
 */
function note(id, status = false) {
  const p = el('p', 'note');
  if (id) p.id = id;
  if (status) p.setAttribute('role', 'status');
  return p;
}

/**
 * A part's heading: its title, then whose settings it holds.
 * @param {HTMLElement} title
 * @param {string} scope
 */
function part(title, scope) {
  const h = el('h4', 'map-settings-part');
  h.append(title, el('span', 'scope', scope));
  return h;
}

/**
 * The antenna's position's two fields, Forget and their notes, shared by
 * every map's Map settings and the satellites' settings: typed or pasted
 * on this computer, read-only on a remote device.
 */
export class AntennaFields {
  /** @type {Stream} */
  #stream;
  /** @type {AntennaPosition | null} */
  #position = null;
  #whereLocal;
  #whereRemote;
  latitude = textInput('North positive', 'decimal');
  longitude = textInput('East positive', 'decimal');
  forget;
  message = el('span', 'note');
  where;

  /**
   * @param {Stream} stream
   * @param {string} prefix  the fields' ids' start: PREFIX-lat, PREFIX-lon, PREFIX-clear, PREFIX-msg, PREFIX-where
   * @param {string} whereLocal  the note under the fields on this computer
   * @param {string} whereRemote  and on a remote device
   */
  constructor(stream, prefix, whereLocal, whereRemote) {
    this.#stream = stream;
    this.#whereLocal = whereLocal;
    this.#whereRemote = whereRemote;
    this.latitude.id = `${prefix}-lat`;
    this.longitude.id = `${prefix}-lon`;
    this.forget = button('Forget', `${prefix}-clear`);
    this.message.id = `${prefix}-msg`;
    this.message.setAttribute('role', 'status');
    this.where = note(`${prefix}-where`);
    for (const input of [this.latitude, this.longitude]) {
      input.addEventListener('change', () => this.#submit());
      input.addEventListener('keydown', (event) => {
        // Enter brings the change event, which submits.
        if (event.key === 'Escape' && input.value !== this.#text(input)) {
          input.value = this.#text(input);      // back to the position in use, the card staying open
          this.message.textContent = '';
          event.stopPropagation();
        }
      });
      input.addEventListener('paste', (event) => {
        // A remote device's fields are read-only: a paste changes nothing there, the position in use staying shown.
        if (this.#stream.remote || input.readOnly) return;
        const pair = splitPair(event.clipboardData?.getData('text') ?? '');
        if (!pair) return;
        event.preventDefault();
        [this.latitude.value, this.longitude.value] = pair;
        this.#submit();
      });
    }
    this.forget.addEventListener('click', () => {
      this.latitude.value = '';
      this.longitude.value = '';
      this.#submit();
    });
  }

  /**
   * The two fields side by side, then Forget and the message, then the note.
   * @returns {HTMLElement[]}
   */
  parts() {
    const position = el('div', 'grid2');
    position.append(field(this.latitude.id, 'Antenna latitude (°)', this.latitude),
      field(this.longitude.id, 'Antenna longitude (°)', this.longitude));
    const forget = el('div', 'row');
    forget.append(this.forget, this.message);
    return [position, forget, this.where];
  }

  /** @param {AntennaPosition | null} position */
  set(position) {
    this.#position = position;
    this.message.textContent = '';
    this.sync();
  }

  /** @param {string} message  the engine's refusal */
  refused(message) {
    this.message.textContent = `Refused: ${message}.`;
    this.sync(true);
  }

  /** A new connection. */
  reset() {
    this.message.textContent = '';
    this.sync();
  }

  /** @param {HTMLInputElement} input */
  #text(input) {
    if (!this.#position) return '';
    return degreesText(input === this.latitude ? this.#position.latitude : this.#position.longitude);
  }

  /**
   * Whether a field holds the position in use, as typed: "2.294481" once
   * the engine rounded it to 2.29448, for instance.
   * @param {HTMLInputElement} input
   */
  #holdsPosition(input) {
    if (!this.#position) return false;
    const axis = input === this.latitude ? 'latitude' : 'longitude';
    const typed = Math.round(parseDegrees(input.value, axis) * 1e5) / 1e5;
    return typed === (input === this.latitude ? this.#position.latitude : this.#position.longitude);
  }

  /**
   * @param {boolean} [force]  the fields go back to the position in use, even one being typed in; without it, a
   *   field being typed in is written only when it holds that position, so that Escape then closes the card
   */
  sync(force = false) {
    const remote = this.#stream.remote;
    for (const input of [this.latitude, this.longitude]) {
      input.readOnly = remote;
      if (force || document.activeElement !== input || this.#holdsPosition(input)) input.value = this.#text(input);
    }
    this.forget.hidden = remote;
    this.forget.disabled = !this.#position;
    const where = remote ? this.#whereRemote : this.#whereLocal;
    if (this.where.textContent !== where) this.where.textContent = where;
  }

  #submit() {
    if (this.#stream.remote) return;
    const latitudeText = this.latitude.value;
    const longitudeText = this.longitude.value;
    // One field filled: the other is still to type.
    if (!latitudeText.trim() !== !longitudeText.trim()) {
      this.message.textContent = '';
      return;
    }
    const { position, error } = readPosition(latitudeText, longitudeText);
    if (error) {
      this.message.textContent = error;
      return;
    }
    const same = position === null ? this.#position === null : this.#position !== null
      && position.latitude === this.#position.latitude && position.longitude === this.#position.longitude;
    if (same) {
      this.sync(true);
      return;
    }
    this.message.textContent = this.#stream.setAntennaPosition(position) ? '' : 'Not connected to Radiolack.';
  }
}

export class MapSettings {
  element = el('div', 'map-settings');
  /** @type {Stream} */
  #stream;
  /** @type {(plugin: string) => MapPreferences} */
  #preferencesOf;
  /** @type {(plugin: string, preferences: MapPreferences) => void} */
  #setPreferences;
  /** @type {string | null} */
  #plugin = null;           // the map's plugin
  #trackS = 120;            // how long its plugin keeps its tracks
  /** @type {DistanceUnit} */
  #unit = 'nm';
  /** @type {AntennaFields} */
  #antenna;
  /** @type {MapTiles | null} */
  #tiles = null;
  /** @type {'custom' | 'file' | null} */
  #asked = null;              // Custom or File chosen for this map without one kept: its fields wait for one

  #mapTitle = el('span');
  #rings = el('select');
  #colours = el('div', 'swatches');
  #dim = el('select');
  #labels = el('select');
  #tracks = el('select');
  #source = el('select');
  #custom = el('div');
  #url = textInput('https://server/{z}/{x}/{y}.png', 'url');
  #attribution = textInput("As the server's terms ask");
  #use = button('Use this server', 'map-custom-use');
  #fileBox = el('div');
  #file = textInput('~/Maps/region.mbtiles');
  #useFile = button('Use this file', 'map-file-use');
  #fileProblem = note('map-file-problem', true);
  #sourceMessage = note('map-source-msg', true);
  #sourceNote = note('map-source-note');

  /**
   * @param {Stream} stream
   * @param {{preferencesOf: (plugin: string) => MapPreferences,
   *   setPreferences: (plugin: string, preferences: MapPreferences) => void}} preferences
   *   a plugin's map as this interface's preferences keep it, and its change
   */
  constructor(stream, preferences) {
    this.#stream = stream;
    this.#preferencesOf = preferences.preferencesOf;
    this.#setPreferences = preferences.setPreferences;
    this.#antenna = new AntennaFields(stream, 'map', WHERE_LOCAL, WHERE_REMOTE);
    this.#build();
    this.#rings.addEventListener('change', () => {
      this.#change({ rings: /** @type {RingChoice} */ (this.#rings.value) });
    });
    this.#dim.addEventListener('change', () => this.#change({ dim: /** @type {Dimming} */ (this.#dim.value) }));
    this.#labels.addEventListener('change', () => this.#change({ labels: /** @type {Labels} */ (this.#labels.value) }));
    this.#tracks.addEventListener('change', () => this.#change({ tracks: /** @type {Tracks} */ (this.#tracks.value) }));
    this.#colours.addEventListener('change', (event) => {
      const input = /** @type {HTMLInputElement} */ (event.target);
      this.#change({ colour: /** @type {RingColourName} */ (input.value) });
    });
    this.#source.addEventListener('change', () => this.#chooseSource());
    this.#use.addEventListener('click', () => this.#useCustom());
    for (const input of [this.#url, this.#attribution]) {
      input.addEventListener('keydown', (event) => {
        if (event.key === 'Enter') this.#useCustom();
      });
    }
    this.#useFile.addEventListener('click', () => this.#chooseFile());
    this.#file.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') this.#chooseFile();
    });
    this.#antenna.sync();
    this.#syncTiles();
    this.#syncMap();
  }

  #build() {
    const card = this.element;
    card.id = 'map-settings';
    card.setAttribute('role', 'dialog');
    card.setAttribute('aria-label', 'Map settings');
    const head = el('div', 'map-settings-head');
    const close = closeButton('Close the map settings');
    close.dataset.close = '';
    head.append(el('h3', '', 'Map settings'), close);

    for (const choice of RING_CHOICES) {
      const option = el('option');
      option.value = choice;
      this.#rings.append(option);
    }
    const coloursName = el('span', 'label', 'Ring colour');
    coloursName.id = 'map-ring-colour-label';
    this.#colours.setAttribute('role', 'radiogroup');
    this.#colours.setAttribute('aria-labelledby', coloursName.id);
    for (const [name, hex] of Object.entries(RING_COLOURS)) {
      const swatch = el('input', 'swatch');
      swatch.type = 'radio';
      swatch.name = 'map-ring-colour';
      swatch.value = name;
      const label = name[0].toUpperCase() + name.slice(1);
      swatch.setAttribute('aria-label', label);
      swatch.title = label;
      swatch.style.setProperty('--swatch', hex);
      this.#colours.append(swatch);
    }
    const colours = el('div', 'field');
    colours.append(coloursName, this.#colours);

    for (const [select, choices] of /** @type {[HTMLSelectElement, [string, string][]][]} */ ([
      [this.#dim, DIMMINGS], [this.#labels, LABELS],
      [this.#tracks, [['full', ''], ['quarter', ''], ['none', 'None']]]])) {  // the tracks' lengths named by #syncMap
      for (const [value, text] of choices) {
        const option = el('option', '', text);
        option.value = value;
        select.append(option);
      }
    }

    for (const [value, text] of SOURCES) {
      const option = el('option', '', text);
      option.value = value;
      this.#source.append(option);
    }
    this.#custom.id = 'map-custom';
    const use = el('div', 'row');
    use.append(this.#use);
    this.#custom.append(field('map-url', 'Tile address', this.#url),
      field('map-attribution', 'Attribution', this.#attribution), use,
      el('p', 'note', '{z}, {x} and {y} stand for the zoom, the column and the row, in the order the server takes '
        + 'them. The address may hold a key: it stays on this computer.'));
    this.#fileBox.id = 'map-file';
    const useFile = el('div', 'row');
    useFile.append(this.#useFile);
    this.#fileBox.append(field('map-file-path', 'Tile file', this.#file), useFile, this.#fileProblem,
      el('p', 'note', 'The full path of an MBTiles file of raster tiles, PNG, JPEG or WebP, on this computer; its own '
        + 'attribution shows on the maps.'));

    // The head stays in sight, with its close button, while the settings scroll under it.
    const body = el('div', 'map-settings-body pinned-scroll');
    body.append(part(this.#mapTitle, 'this map only'), field('map-source', 'Background', this.#source),
      this.#sourceNote, field('map-rings', 'Range rings', this.#rings), colours, el('p', 'note', RINGS_NOTE),
      field('map-dim', 'Dimming', this.#dim), field('map-labels', 'Labels', this.#labels),
      field('map-tracks', 'Tracks', this.#tracks),
      part(el('span', '', 'Every map'), 'shared'), ...this.#antenna.parts(), this.#custom, this.#fileBox,
      this.#sourceMessage);
    card.append(head, body);
  }

  /**
   * The map's plugin, whose background, rings, dimming, labels and tracks the first part sets.
   * @param {string} plugin  its id
   * @param {string} name    its name, as its tab shows it
   * @param {number} trackS  how long it keeps its tracks, which Tracks names
   */
  setPlugin(plugin, name, trackS) {
    this.#trackS = trackS;
    const title = `${possessive(name)} map`;
    if (this.#mapTitle.textContent !== title) this.#mapTitle.textContent = title;
    if (plugin !== this.#plugin) {
      // Another map: what was asked for the former one goes.
      this.#plugin = plugin;
      this.#asked = null;
      this.#say('');
      this.#syncTiles();
    }
    this.#syncMap();
  }

  /**
   * The distance unit, which the rings' choices name.
   * @param {DistanceUnit} unit
   */
  setDistanceUnit(unit) {
    this.#unit = unit;
    this.#syncMap();
  }

  /**
   * A plugin's map as this interface's preferences keep it.
   * @param {string} plugin
   * @returns {MapPreferences}
   */
  preferences(plugin) {
    return this.#preferencesOf(plugin);
  }

  /** The maps' preferences changed, read again at a connection. */
  syncPreferences() {
    this.#syncMap();
  }

  /** @param {Partial<MapPreferences>} change */
  #change(change) {
    if (this.#plugin === null) return;
    this.#setPreferences(this.#plugin, { ...this.#preferencesOf(this.#plugin), ...change });
    this.#syncMap();
  }

  #syncMap() {
    const preferences = this.#plugin === null ? DEFAULT_MAP_PREFERENCES : this.#preferencesOf(this.#plugin);
    for (const option of this.#rings.options) {
      const text = ringChoiceText(/** @type {RingChoice} */ (option.value), this.#unit);
      if (option.textContent !== text) option.textContent = text;
    }
    if (this.#rings.value !== preferences.rings) this.#rings.value = preferences.rings;
    const [full, quarter] = this.#tracks.options;
    for (const [option, text] of /** @type {[HTMLOptionElement, string][]} */ ([
      [full, durationText(this.#trackS)], [quarter, durationText(this.#trackS / 4)]])) {
      if (option.textContent !== text) option.textContent = text;
    }
    for (const [select, value] of /** @type {[HTMLSelectElement, string][]} */ ([[this.#dim, preferences.dim],
      [this.#labels, preferences.labels], [this.#tracks, preferences.tracks]])) {
      if (select.value !== value) select.value = value;
    }
    for (const swatch of /** @type {NodeListOf<HTMLInputElement>} */ (this.#colours.querySelectorAll('input'))) {
      const checked = swatch.value === preferences.colour;
      if (swatch.checked !== checked) swatch.checked = checked;
    }
  }

  /** A new connection: a remote device only shows the position and the background. */
  reset() {
    this.#antenna.reset();
    this.#asked = null;
    this.#say('');
    this.#syncTiles(true);
  }

  /** @param {MapTiles} tiles */
  setTiles(tiles) {
    this.#tiles = tiles;
    if (this.#shown()?.source === this.#asked) this.#asked = null;
    this.#say('');
    this.#syncTiles();
  }

  /**
   * The background of the map shown, or null before the engine's state.
   * @returns {MapBackgroundState | null}
   */
  #shown() {
    return this.#tiles && this.#plugin !== null ? mapBackgroundOf(this.#tiles, this.#plugin) : null;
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
    const source = /** @type {'none' | 'osm' | 'satellite' | 'custom' | 'file'} */ (this.#source.value);
    if ((source === 'custom' && !this.#tiles?.customUrl) || (source === 'file' && !this.#tiles?.file)) {
      // None kept yet: its fields first.
      this.#asked = source;
      this.#say('');
      this.#syncTiles();
      (source === 'custom' ? this.#url : this.#file).focus();
      return;
    }
    this.#asked = null;
    if (this.#plugin !== null) {
      this.#say(this.#stream.setMapTiles(this.#plugin, source) ? '' : 'Not connected to Radiolack.');
    }
    this.#syncTiles();
  }

  #chooseFile() {
    if (this.#stream.remote || this.#plugin === null) return;
    const file = this.#file.value.trim();
    if (!file) {
      this.#say("Give the tile file's full path.");
      this.#file.focus();
      return;
    }
    this.#say(this.#stream.setMapTiles(this.#plugin, 'file', { file })
      ? 'Reading the file…' : 'Not connected to Radiolack.');
  }

  #useCustom() {
    if (this.#stream.remote || this.#plugin === null) return;
    const url = this.#url.value.trim();
    const attribution = this.#attribution.value.trim();
    if (!url || !attribution) {
      this.#say(url ? "Give the attribution that the server's terms ask for." : "Give the tile server's address.");
      (url ? this.#attribution : this.#url).focus();
      return;
    }
    this.#say(this.#stream.setMapTiles(this.#plugin, 'custom', { url, attribution })
      ? '' : 'Not connected to Radiolack.');
  }

  /**
   * @param {boolean} [force]  the custom server's and the file's fields go back to those kept, even while typed in
   */
  #syncTiles(force = false) {
    const remote = this.#stream.remote;
    const tiles = this.#tiles;
    const shown = this.#shown();
    const source = this.#asked ?? shown?.source ?? 'none';
    if (this.#source.value !== source) this.#source.value = source;
    this.#source.disabled = remote || !shown;
    this.#dim.disabled = !shown?.key;        // greyed without tiles to dim
    this.#custom.hidden = remote || source !== 'custom';
    this.#fileBox.hidden = remote || source !== 'file';
    for (const [input, kept] of /** @type {[HTMLInputElement, string | null | undefined][]} */ ([
      [this.#url, tiles?.customUrl], [this.#attribution, tiles?.customAttribution], [this.#file, tiles?.file]])) {
      if (force || document.activeElement !== input) input.value = kept ?? '';
    }
    const problem = shown?.source === 'file' && tiles?.fileProblem
      ? `The file cannot be read: ${tiles.fileProblem}. Use this file again once it can.` : '';
    if (this.#fileProblem.textContent !== problem) this.#fileProblem.textContent = problem;
    this.#fileProblem.hidden = !problem;
    this.#sourceNote.textContent = remote ? SOURCE_REMOTE : source === 'file' ? SOURCE_FILE : SOURCE_LOCAL;
  }

  /** @param {AntennaPosition | null} position */
  set(position) {
    this.#antenna.set(position);
  }

  /** @param {string} message  the engine's refusal */
  refused(message) {
    this.#antenna.refused(message);
  }
}
