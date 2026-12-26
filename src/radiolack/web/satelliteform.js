/*
 * The satellites' plugin's own settings (docs/design/plugins.md, The
 * satellites' interface, Its settings), under its Minimum elevation: the
 * satellites listed, the user's added, changed and removed, a shipped one
 * changed as the user's own, which replaces it until removed; the import
 * of orbital elements from a file and CelesTrak's option, this computer's
 * alone; and the satellites received automatically (the schedule,
 * schedule.js), each with its receiver, its minimum elevation, its
 * downlink and, without images, Record the audio, any client's. The form's
 * checks are the engine's (satellites.py), so that a mistake shows at once
 * beside the field; the engine checks again.
 */

import { formatFrequency, parseFrequency } from './frequency.js';
import { closeButton } from './icons.js';
import { AntennaFields } from './mapsettings.js';
import { ageText, elementsAgeText } from './satellitetab.js';
import { autoRows, readElevation } from './schedule.js';

/** @typedef {import('./stream.js').EngineStream} Stream */
/** @typedef {import('./stream.js').Satellite} Satellite */
/** @typedef {import('./stream.js').SatelliteFrequency} SatelliteFrequency */
/** @typedef {import('./stream.js').SatellitesState} SatellitesState */
/** @typedef {import('./stream.js').ElementsImport} ElementsImport */
/** @typedef {import('./stream.js').AntennaPosition} AntennaPosition */
/** @typedef {import('./stream.js').ScheduleState} ScheduleState */
/** @typedef {import('./stream.js').Radio} Radio */

export const MAX_OWN = 50;
export const MAX_FREQUENCIES = 16;
export const MAX_NAME_CHARS = 40;
export const MAX_NUMBER = 999_999_999;
export const TONE_RANGE_HZ = [67, 254.1];
export const MAX_PATH_CHARS = 40;
export const DIRECTIONS = [['downlink', 'Downlink'], ['uplink', 'Uplink']];
export const MODES = [['NFM', 'NFM'], ['USB', 'USB'], ['LSB', 'LSB'], ['CW', 'CW'], ['OQPSK', 'OQPSK']];
export const USES = [['voice', 'Voice'], ['aprs', 'APRS'], ['repeater', 'Repeater'], ['beacon', 'Beacon'],
  ['telemetry', 'Telemetry'], ['sstv', 'SSTV'], ['lrpt', 'LRPT']];
const PATH = /^[A-Z0-9]{1,6}(-([0-9]|1[0-5]))?(,[A-Z0-9]{1,6}(-([0-9]|1[0-5]))?){0,7}$/;
const CONTROL = /[\p{Cc}\p{Cf}\p{Cs}]/u;
const WHERE_LOCAL = 'Where the satellites are seen from, in decimal degrees; a pasted "latitude, longitude" fills '
  + "both. Every map's antenna too. Kept on this computer and sent nowhere else than to Radiolack's own interfaces.";
const WHERE_REMOTE = "Set on the computer that runs Radiolack, here or in a map's Map settings: this device follows it.";

/**
 * A frequency as the form holds it, its texts as typed.
 * @typedef {object} FrequencyForm
 * @property {string} mhz
 * @property {string} direction
 * @property {string} mode
 * @property {string} use
 * @property {string} tone   Hz, an uplink's; empty: none
 * @property {string} path   APRS's uplink's; empty: none
 */

/**
 * A satellite as the form holds it.
 * @typedef {object} SatelliteForm
 * @property {string} number
 * @property {string} name
 * @property {FrequencyForm[]} frequencies
 */

/** @returns {FrequencyForm} */
export const emptyFrequency = () => ({ mhz: '', direction: 'downlink', mode: 'NFM', use: 'voice', tone: '', path: '' });

/**
 * The form for a satellite listed, or an empty one.
 * @param {Satellite | null} satellite
 * @returns {SatelliteForm}
 */
export function formOf(satellite) {
  if (!satellite) return { number: '', name: '', frequencies: [emptyFrequency()] };
  return {
    number: String(satellite.number), name: satellite.name,
    frequencies: satellite.frequencies.map((one) => ({
      mhz: formatFrequency(one.frequencyHz), direction: one.direction, mode: one.mode, use: one.use,
      tone: one.toneHz === null ? '' : String(one.toneHz), path: one.path ?? '',
    })),
  };
}

/**
 * @param {string} text
 * @param {string[][]} choices
 */
const among = (text, choices) => choices.some(([value]) => value === text);

/**
 * A frequency of the form checked as the engine checks it.
 * @param {FrequencyForm} form
 * @param {number} index  from 1, to name it
 * @returns {{value: Record<string, string | number>} | {error: string}}
 */
function checkedFrequency(form, index) {
  const which = `Frequency ${index}`;
  const hz = parseFrequency(form.mhz);
  if (hz === null) return { error: `${which}: type it in MHz, such as 145.800` };
  if (!among(form.direction, DIRECTIONS) || !among(form.mode, MODES) || !among(form.use, USES)) {
    return { error: `${which}: choose its direction, mode and use` };
  }
  if ((form.mode === 'OQPSK') !== (form.use === 'lrpt') || (form.use === 'lrpt' && form.direction !== 'downlink')) {
    return { error: `${which}: LRPT is a downlink in OQPSK, and OQPSK is LRPT's alone` };
  }
  /** @type {Record<string, string | number>} */
  const value = { frequency_hz: hz, direction: form.direction, mode: form.mode, use: form.use };
  const tone = form.tone.trim();
  if (tone) {
    if (form.direction !== 'uplink') return { error: `${which}: only an uplink has a tone` };
    const hzTone = Number(tone.replace(',', '.'));
    if (!/^\d+([.,]\d*)?$/.test(tone) || hzTone < TONE_RANGE_HZ[0] || hzTone > TONE_RANGE_HZ[1]) {
      return { error: `${which}: a tone lies from ${TONE_RANGE_HZ[0]} to ${TONE_RANGE_HZ[1]} Hz` };
    }
    value.tone_hz = Math.round(hzTone * 10) / 10;
  }
  const path = form.path.trim().toUpperCase();
  if (path) {
    if (form.direction !== 'uplink' || form.use !== 'aprs') return { error: `${which}: only APRS's uplink has a path` };
    if (path.length > MAX_PATH_CHARS || !PATH.test(path)) {
      return { error: `${which}: a path is up to eight call signs or aliases separated by commas, such as ARISS, `
        + 'each with an SSID from 0 to 15 or none' };
    }
    value.path = path;
  }
  return { value };
}

/**
 * The form checked as the engine checks a satellite: its number, its name
 * and its frequencies.
 * @param {SatelliteForm} form
 * @returns {{value: {number: number, name: string, frequencies: Record<string, string | number>[]}}
 *   | {error: string}}
 */
export function checkedSatellite(form) {
  const numberText = form.number.trim();
  const number = Number(numberText);
  if (!/^\d+$/.test(numberText) || number < 1 || number > MAX_NUMBER) {
    return { error: `The catalogue number is a whole number from 1 to ${MAX_NUMBER}` };
  }
  const name = form.name.split(/\s+/).filter(Boolean).join(' ');
  if (!name) return { error: 'Give the satellite a name' };
  if (name.length > MAX_NAME_CHARS) return { error: `A name is at most ${MAX_NAME_CHARS} characters` };
  if (CONTROL.test(name)) return { error: 'A name cannot hold control characters' };
  if (!form.frequencies.length || form.frequencies.length > MAX_FREQUENCIES) {
    return { error: `A satellite has 1 to ${MAX_FREQUENCIES} frequencies` };
  }
  const frequencies = [];
  const seen = new Set();
  for (const [index, one] of form.frequencies.entries()) {
    const checked = checkedFrequency(one, index + 1);
    if ('error' in checked) return checked;
    const key = JSON.stringify(checked.value);
    if (seen.has(key)) return { error: `Frequency ${index + 1} appears twice` };
    seen.add(key);
    frequencies.push(checked.value);
  }
  return { value: { number, name, frequencies } };
}

/**
 * The satellite message that saves the form: a change of one of the
 * user's satellites, or else an addition, which replaces a shipped one
 * that carries its number.
 * @param {SatelliteForm} form
 * @param {Satellite[]} listed
 * @param {number | null} editing  the user's satellite being changed; null: a new one or a shipped one's copy
 * @returns {{command: {action: 'add' | 'change', number: number, name: string,
 *   frequencies: Record<string, string | number>[]}} | {error: string}}
 */
export function satelliteCommand(form, listed, editing) {
  const checked = checkedSatellite(form);
  if ('error' in checked) return checked;
  const { number } = checked.value;
  const own = listed.filter((one) => one.own);
  if (editing !== null) {
    if (number !== editing) return { error: 'The catalogue number of a satellite of yours stays as it is' };
    return { command: { action: 'change', ...checked.value } };
  }
  if (own.some((one) => one.number === number)) {
    return { error: `Satellite ${number} is already one of yours: change it` };
  }
  if (own.length >= MAX_OWN) return { error: `You have ${MAX_OWN} satellites already, the most Radiolack keeps` };
  return { command: { action: 'add', ...checked.value } };
}

/**
 * What the list says of a satellite: whose it is and its elements' age.
 * @param {Satellite} satellite
 * @param {number} nowS
 * @returns {string}
 */
export function satelliteNote(satellite, nowS) {
  const whose = satellite.own ? (satellite.shipped ? 'yours, in place of the shipped one' : 'yours') : 'shipped';
  const elements = satellite.elements
    ? `elements ${elementsAgeText(nowS - satellite.elements.epochS)}${satellite.elements.source === 'celestrak'
      ? ', from CelesTrak' : ''}`
    : 'no elements';
  return `${satellite.number} · ${whose} · ${elements}`;
}

/**
 * What the Remove button of a satellite of the user's says, Restore over a
 * shipped one, before and at its second press.
 * @param {Satellite} satellite
 * @param {boolean} confirming whether it was pressed once
 * @returns {{text: string, label: string}}
 */
export function removeWords(satellite, confirming) {
  if (satellite.shipped) {
    return confirming ? { text: 'Restore it', label: `Press again to restore the shipped ${satellite.name}` }
      : { text: 'Restore', label: `Restore the shipped ${satellite.name}` };
  }
  return confirming ? { text: 'Remove it', label: `Press again to remove ${satellite.name}` }
    : { text: 'Remove', label: `Remove ${satellite.name}` };
}

/**
 * What CelesTrak's option says under its box.
 * @param {SatellitesState} state
 * @param {number} nowS
 * @returns {string}
 */
export function celestrakText(state, nowS) {
  const latest = state.celestrakS === null ? 'No fetch yet.' : `Latest fetch ${ageText(nowS - state.celestrakS)} ago.`;
  return state.celestrakProblem ? `${latest} ${state.celestrakProblem}` : latest;
}

/**
 * What an import's outcome says.
 * @param {ElementsImport} outcome
 * @returns {string}
 */
export function importText(outcome) {
  const parts = [`${outcome.imported} ${outcome.imported === 1 ? 'satellite' : 'satellites'} got newer elements`];
  if (outcome.older) parts.push(`${outcome.older} no newer than those kept`);
  if (outcome.unlisted) parts.push(`${outcome.unlisted} for satellites not listed`);
  if (outcome.ahead) parts.push(`${outcome.ahead} dated more than 30 days after this computer's clock`);
  if (outcome.invalid) parts.push(`${outcome.invalid} not valid`);
  return `${parts.join(', ')}.`;
}

/**
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {string} [className]
 * @param {string} [text]
 * @returns {HTMLElementTagNameMap[K]}
 */
function el(tag, className = '', text = '') {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

/**
 * @param {string} text
 * @param {string} act
 * @param {string} [className]
 * @returns {HTMLButtonElement}
 */
function button(text, act, className = 'btn') {
  const b = el('button', className, text);
  b.type = 'button';
  b.dataset.sat = act;
  return b;
}

/**
 * @param {string} id
 * @param {string} label
 * @param {string[][]} choices
 * @param {string} value
 * @returns {HTMLSelectElement}
 */
function select(id, label, choices, value) {
  const node = el('select');
  node.id = id;
  node.setAttribute('aria-label', label);
  for (const [one, name] of choices) {
    const option = el('option', '', name);
    option.value = one;
    option.selected = one === value;
    node.append(option);
  }
  return node;
}

/**
 * @param {string} id
 * @param {string} value
 * @param {string} [mode]  the keyboard's
 * @returns {HTMLInputElement}
 */
function field(id, value, mode = 'text') {
  const input = el('input');
  input.type = 'text';
  input.id = id;
  input.value = value;
  input.autocomplete = 'off';
  input.spellcheck = false;
  if (mode !== 'text') input.inputMode = /** @type {'decimal' | 'numeric'} */ (mode);
  return input;
}

/**
 * The satellites received automatically, in the satellites' settings: a
 * block each, its receiver, its minimum elevation and, without images,
 * the downlink that Follow takes and Record the audio; each change sent at
 * once, for every interface. Drawn again only when what it shows changed,
 * and not while one of its fields is being typed in.
 */
export class AutoSettings {
  /** @type {Stream} */
  #stream;
  /** @type {ScheduleState | null} */
  #schedule = null;
  /** @type {Satellite[]} */
  #satellites = [];
  /** @type {{radios: Radio[], label: (radio: Radio) => string}} */
  #radios = { radios: [], label: (radio) => `Receiver ${radio.id}` };
  #key = '';
  #stale = false;       // a choice that the engine refused shows: draw again what stands
  element = el('div', 'sat-auto');
  #list = el('div', 'sat-auto-list');
  #note = el('p', 'note');

  /** @param {Stream} stream */
  constructor(stream) {
    this.#stream = stream;
    this.#note.setAttribute('role', 'status');
    this.#note.hidden = true;
    this.element.append(el('h3', 'pane-settings-part', 'Received automatically'), this.#list, this.#note,
      el('p', 'note', 'A pass takes its receiver at its rise, told a minute before, and gives it back at its set.'));
    this.element.addEventListener('change', (event) => this.#changed(/** @type {HTMLElement} */ (event.target)));
    this.element.addEventListener('keydown', (event) => {
      const target = /** @type {HTMLElement} */ (event.target);
      if (event.key === 'Enter' && target instanceof HTMLInputElement && target.type === 'text') {
        event.preventDefault();
        this.#changed(target);
      }
    });
    // What came while a field was typed in shows once it is left.
    this.element.addEventListener('focusout', () => setTimeout(() => this.draw(), 0));
  }

  /** @param {ScheduleState} schedule */
  setSchedule(schedule) {
    this.#schedule = schedule;
    this.draw();
  }

  /** @param {Satellite[]} satellites */
  setSatellites(satellites) {
    this.#satellites = satellites;
    this.draw();
  }

  /**
   * The radios that a satellite may be received on, and how they are named.
   * @param {Radio[]} radios
   * @param {(radio: Radio) => string} label
   */
  setRadios(radios, label) {
    this.#radios = { radios, label };
    this.draw();
  }

  /** @param {string} message  why the engine refused a schedule message */
  refused(message) {
    this.#stale = true;
    this.draw();
    this.#note.textContent = `Refused: ${message}.`;
    this.#note.hidden = false;
  }

  draw() {
    const typing = document.activeElement instanceof HTMLInputElement && document.activeElement.type === 'text'
      && this.element.contains(document.activeElement);
    if (typing || !this.#schedule) return;
    const rows = autoRows(this.#schedule, this.#satellites);
    const radios = this.#radios.radios.map((radio) => [radio.id, this.#radios.label(radio)]);
    const key = JSON.stringify([rows, radios]);
    if (key === this.#key && !this.#stale) return;
    if (key !== this.#key) this.#note.hidden = true;
    this.#key = key;
    this.#stale = false;
    if (!rows.length) {
      this.#list.replaceChildren(el('p', 'note empty', 'None: tick Auto on a satellite\'s row.'));
      return;
    }
    this.#list.replaceChildren(...rows.map((row) => {
      const block = el('div', 'sat-auto-one');
      block.dataset.auto = String(row.number);
      const choices = radios.map(([id, label]) => [String(id), String(label)]);
      if (row.radio === null) choices.unshift(['', 'Its receiver is not there']);
      const receiver = select(`sat-auto-radio-${row.number}`, `${row.name}'s receiver`, choices,
        row.radio === null ? '' : String(row.radio));
      receiver.dataset.autoField = 'radio';
      const elevation = field(`sat-auto-min-${row.number}`, String(row.minElevationDeg), 'decimal');
      elevation.dataset.autoField = 'min_elevation_deg';
      elevation.setAttribute('aria-label', `${row.name}'s minimum elevation, in degrees`);
      elevation.title = 'From 0° to 80°: a pass whose highest point reaches it is scheduled';
      const line = (/** @type {(string | HTMLElement)[]} */ ...parts) => {
        const div = el('div', 'line');
        div.append(...parts);
        return div;
      };
      block.append(el('b', '', row.name), line('Receiver ', receiver), line('Above ', elevation, '° of elevation'));
      if (row.downlinks.length) {
        const downlink = select(`sat-auto-downlink-${row.number}`,
          `${row.name}'s downlink, which ${row.imaging ? 'Meteor-M decodes' : 'Follow takes'}`,
          row.downlinks.map((one) => [String(one.frequencyHz), one.text]),
          String(row.frequencyHz ?? row.downlinks[0].frequencyHz));
        downlink.dataset.autoField = 'frequency_hz';
        block.append(line(row.imaging ? 'Decodes ' : 'Follows ', downlink));
      }
      if (!row.imaging) {
        const audio = el('input');
        audio.type = 'checkbox';
        audio.id = `sat-auto-audio-${row.number}`;
        audio.checked = row.recordAudio;
        audio.dataset.autoField = 'record_audio';
        const check = el('label', 'check');
        check.append(audio, ' Record the audio');
        block.append(check);
      }
      if (row.problem) block.append(el('p', 'note', `No passes: ${row.problem}.`));
      return block;
    }));
  }

  /**
   * A field changed: its satellite's auto message, or the field back as it was when it reads wrong.
   * @param {HTMLElement} target
   */
  #changed(target) {
    const name = target.dataset.autoField;
    const block = /** @type {HTMLElement | null} */ (target.closest('[data-auto]'));
    if (!name || !block || !this.#schedule) return;
    const number = Number(block.dataset.auto);
    const row = autoRows(this.#schedule, this.#satellites).find((one) => one.number === number);
    if (!row) return;
    /** @type {{number: number, radio?: number, min_elevation_deg?: number, frequency_hz?: number | null,
     *   record_audio?: boolean}} */
    const auto = { number };
    if (name === 'radio' && target instanceof HTMLSelectElement && target.value) {
      auto.radio = Number(target.value);
    } else if (name === 'min_elevation_deg' && target instanceof HTMLInputElement) {
      const value = readElevation(target.value);
      if (value === null) {
        this.#note.textContent = 'A minimum elevation is a number of degrees from 0 to 80.';
        this.#note.hidden = false;
        target.value = String(row.minElevationDeg);
        return;
      }
      if (value === row.minElevationDeg) return;
      auto.min_elevation_deg = value;
    } else if (name === 'frequency_hz' && target instanceof HTMLSelectElement) {
      const hz = Number(target.value);
      auto.frequency_hz = hz === row.downlinks[0]?.frequencyHz ? null : hz;
    } else if (name === 'record_audio' && target instanceof HTMLInputElement) {
      auto.record_audio = target.checked;
    } else {
      return;
    }
    this.#note.hidden = true;
    this.#stream.schedule({ auto });
  }
}

/**
 * The settings' satellites and orbital elements parts, kept from one
 * drawing of the settings to the next, so that a form being filled in
 * stays as it is.
 */
export class SatelliteSettings {
  /** @type {Stream} */
  #stream;
  /** @type {SatellitesState | null} */
  #state = null;
  /** @type {{editing: number | null, title: string} | null} */
  #editor = null;            // the form open: a change of the user's satellite, or an addition
  /** @type {{action: string, number: number} | null} */
  #pending = null;           // a message sent, until the satellites message brings it, or a refusal
  /** @type {number | null} */
  #removing = null;          // the satellite whose Remove was pressed once
  #removeTimer = 0;
  #listKey = '';

  element = el('div', 'sat-settings');
  #list = el('ul', 'sat-list');
  #form = el('div', 'sat-form');
  #note = el('p', 'note');
  #elements = el('div', 'sat-elements');
  #path = field('sat-import-path', '');
  #importNote = el('p', 'note');
  #celestrak = el('input');
  #celestrakNote = el('p', 'note');
  /** @type {AntennaFields} */
  #antenna;
  /** The satellites received automatically. */
  auto;

  /** @param {Stream} stream */
  constructor(stream) {
    this.#stream = stream;
    this.auto = new AutoSettings(stream);
    this.#antenna = new AntennaFields(stream, 'sat', WHERE_LOCAL, WHERE_REMOTE);
    this.#note.setAttribute('role', 'status');
    this.#note.hidden = true;
    this.#form.hidden = true;
    const add = button('Add a satellite', 'add');
    this.element.append(this.auto.element, el('h3', 'pane-settings-part', 'The satellites'), this.#list, add,
      this.#form, this.#note,
      el('h3', 'pane-settings-part', 'Orbital elements'), this.#elements,
      el('h3', 'pane-settings-part', 'The antenna'), ...this.#antenna.parts());
    const label = el('label', '', 'File of elements');
    label.htmlFor = this.#path.id;
    this.#path.placeholder = '~/Downloads/amateur.txt';
    this.#path.title = "Two-line elements or OMM, in JSON or XML: the file's full path on this computer";
    const row = el('div', 'sat-import');
    row.append(this.#path, button('Import', 'import'));
    const importField = el('div', 'field');
    importField.append(label, row);
    this.#importNote.setAttribute('role', 'status');
    this.#importNote.hidden = true;
    this.#celestrak.type = 'checkbox';
    this.#celestrak.id = 'sat-celestrak';
    this.#celestrak.dataset.sat = 'celestrak';
    const check = el('label', 'check');
    check.append(this.#celestrak, ' Fetch them from CelesTrak once a day');
    this.#celestrakNote.id = 'sat-celestrak-note';
    this.#celestrak.setAttribute('aria-describedby', this.#celestrakNote.id);
    this.#elements.append(importField, this.#importNote, check, this.#celestrakNote);
    this.element.addEventListener('click', (event) => this.#onClick(event));
    this.element.addEventListener('change', (event) => {
      const target = /** @type {HTMLElement} */ (event.target);
      // The settings' own change listener reads data-setting: these fields are not plugin settings.
      event.stopPropagation();
      if (target === this.#celestrak) this.#stream.setCelestrak(this.#celestrak.checked);
      else if (target.closest('.sat-freq')) this.#syncRow(/** @type {HTMLElement} */ (target.closest('.sat-freq')));
    });
    this.#path.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') { event.preventDefault(); this.#import(); }
    });
  }

  /**
   * The satellites message.
   * @param {SatellitesState} state
   */
  setState(state) {
    this.#state = state;
    this.auto.setSatellites(state.satellites);
    const pending = this.#pending;
    if (pending) {
      const own = state.satellites.find((one) => one.number === pending.number && one.own);
      if (pending.action === 'remove' ? !own : !!own) {
        this.#pending = null;
        if (pending.action !== 'remove') this.#closeForm();
      }
    }
    this.draw();
  }

  /** @param {AntennaPosition | null} position  where the satellites are seen from, every map's antenna too */
  setPosition(position) {
    this.#antenna.set(position);
  }

  /** @param {string} message  the engine's refusal of a position */
  positionRefused(message) {
    this.#antenna.refused(message);
  }

  /** @param {ElementsImport} outcome */
  imported(outcome) {
    this.#importNote.textContent = importText(outcome);
    this.#importNote.hidden = false;
  }

  /**
   * The engine refused a satellite or satellite_elements message.
   * @param {'satellite' | 'satellite_elements'} command
   * @param {string} message
   */
  refused(command, message) {
    if (command === 'satellite') {
      this.#pending = null;
      this.#say(`Refused: ${message}.`);
    } else {
      this.#importNote.textContent = `Refused: ${message}.`;
      this.#importNote.hidden = false;
      this.draw();          // CelesTrak's box shows the option as the engine keeps it
    }
  }

  /** Draw the list and the elements' part, the form left as it is. */
  draw() {
    const state = this.#state;
    const remote = this.#stream.remote;
    this.#antenna.sync();
    const now = Date.now() / 1000;
    const satellites = state ? state.satellites : [];
    const key = JSON.stringify([satellites.map((one) => [one.number, one.name, satelliteNote(one, now)]),
      this.#removing, remote]);
    if (key !== this.#listKey) {
      this.#listKey = key;
      this.#list.replaceChildren(...satellites.map((one) => {
        const item = el('li');
        item.dataset.number = String(one.number);
        const words = el('div', 'sat-words');
        words.append(el('b', '', one.name), el('span', 'note', satelliteNote(one, now)));
        const actions = el('div', 'sat-actions');
        const change = button('Change', 'change');
        change.setAttribute('aria-label', `Change ${one.name}`);
        change.title = one.own ? '' : 'Saved as yours, in place of the shipped one until you remove it';
        actions.append(change);
        if (one.own) {
          const confirming = this.#removing === one.number;
          const words = removeWords(one, confirming);
          const remove = button(words.text, 'remove');
          remove.setAttribute('aria-label', words.label);
          if (confirming) remove.classList.add('danger');
          actions.append(remove);
        }
        item.append(words, actions);
        return item;
      }));
      if (!satellites.length) this.#list.append(el('li', 'note', 'No satellite is listed yet.'));
    }
    for (const input of [this.#path, this.#celestrak]) input.disabled = remote;
    for (const b of this.#elements.querySelectorAll('button')) b.disabled = remote;
    if (state && this.#celestrak.checked !== state.celestrak) this.#celestrak.checked = state.celestrak;
    const words = remote ? 'Set on this computer: a remote device shows them only. '
      : 'Asks celestrak.org for the listed satellites while their plugin runs. ';
    const text = words + (state ? celestrakText(state, now) : '');
    if (this.#celestrakNote.textContent !== text) this.#celestrakNote.textContent = text;
  }

  /** @param {string} text */
  #say(text) {
    this.#note.textContent = text;
    this.#note.hidden = !text;
  }

  /** @param {Event} event */
  #onClick(event) {
    const target = /** @type {HTMLElement | null} */ (/** @type {Element} */ (event.target).closest('[data-sat]'));
    if (!target) return;
    const act = target.dataset.sat;
    const item = /** @type {HTMLElement | null} */ (target.closest('li[data-number]'));
    const number = item ? Number(item.dataset.number) : null;
    const satellite = this.#state?.satellites.find((one) => one.number === number) ?? null;
    if (act === 'add') this.#openForm(null);
    else if (act === 'change' && satellite) this.#openForm(satellite);
    else if (act === 'remove' && satellite) this.#remove(satellite);
    else if (act === 'add-frequency') this.#addRow(emptyFrequency(), true);
    else if (act === 'drop-frequency') this.#dropRow(/** @type {HTMLElement} */ (target.closest('.sat-freq')));
    else if (act === 'save') this.#save();
    else if (act === 'cancel') this.#closeForm();
    else if (act === 'import') this.#import();
  }

  /** @param {Satellite} satellite */
  #remove(satellite) {
    clearTimeout(this.#removeTimer);
    if (this.#removing !== satellite.number) {
      this.#removing = satellite.number;
      this.#removeTimer = window.setTimeout(() => { this.#removing = null; this.draw(); }, 4000);
      this.draw();
      this.#list.querySelector(`li[data-number="${satellite.number}"] [data-sat="remove"]`)
        ?.closest('button')?.focus();
      return;
    }
    this.#removing = null;
    this.#pending = { action: 'remove', number: satellite.number };
    this.#say('');
    this.#stream.sendSatellite({ action: 'remove', number: satellite.number });
    this.draw();
  }

  /** @param {Satellite | null} satellite */
  #openForm(satellite) {
    const editing = satellite && satellite.own ? satellite.number : null;
    const form = formOf(satellite);
    this.#editor = { editing, title: satellite ? `Change ${satellite.name}` : 'Add a satellite' };
    this.#say('');
    const number = field('sat-number', form.number, 'numeric');
    number.disabled = satellite !== null;       // a shipped one's copy keeps its number, as the user's own does
    const name = field('sat-name', form.name);
    name.maxLength = MAX_NAME_CHARS;
    const numberField = el('div', 'field');
    const numberLabel = el('label', '', 'Catalogue number');
    numberLabel.htmlFor = number.id;
    numberField.append(numberLabel, number);
    const nameField = el('div', 'field');
    const nameLabel = el('label', '', 'Name');
    nameLabel.htmlFor = name.id;
    nameField.append(nameLabel, name);
    const rows = el('div', 'sat-freqs');
    const actions = el('div', 'actions');
    actions.append(button('Cancel', 'cancel'), button('Save', 'save', 'btn primary'));
    this.#form.replaceChildren(el('h4', '', this.#editor.title), numberField, nameField, rows,
      button('Add a frequency', 'add-frequency'), actions);
    if (satellite && !satellite.own) {
      this.#form.append(el('p', 'note', 'Saved as yours, in place of the shipped one until you remove it.'));
    }
    for (const one of form.frequencies) this.#addRow(one, false);
    this.#form.hidden = false;
    (satellite ? name : number).focus();
  }

  #closeForm() {
    this.#editor = null;
    this.#form.hidden = true;
    this.#form.replaceChildren();
  }

  /**
   * @param {FrequencyForm} form
   * @param {boolean} focus
   */
  #addRow(form, focus) {
    const rows = this.#form.querySelector('.sat-freqs');
    if (!rows) return;
    if (rows.children.length >= MAX_FREQUENCIES) {
      this.#say(`A satellite has ${MAX_FREQUENCIES} frequencies at most.`);
      return;
    }
    const id = `sat-f${Date.now().toString(36)}${rows.children.length}`;
    const row = el('fieldset', 'sat-freq');
    const legend = el('legend', '');
    const mhz = field(`${id}-mhz`, form.mhz, 'decimal');
    mhz.dataset.part = 'mhz';
    mhz.placeholder = 'MHz';
    mhz.title = 'Frequency in MHz, such as 145.800';
    const direction = select(`${id}-direction`, 'Direction', DIRECTIONS, form.direction);
    direction.dataset.part = 'direction';
    const mode = select(`${id}-mode`, 'Mode', MODES, form.mode);
    mode.dataset.part = 'mode';
    const use = select(`${id}-use`, 'Use', USES, form.use);
    use.dataset.part = 'use';
    const tone = field(`${id}-tone`, form.tone, 'decimal');
    tone.dataset.part = 'tone';
    tone.placeholder = 'Tone (Hz)';
    tone.setAttribute('aria-label', 'CTCSS tone, Hz');
    const path = field(`${id}-path`, form.path);
    path.dataset.part = 'path';
    path.placeholder = 'Path';
    path.title = "APRS's path, such as ARISS";
    path.setAttribute('aria-label', "APRS's path");
    // Its label, which names the row's number, comes with #numberRows.
    const drop = closeButton('Remove the frequency');
    drop.dataset.sat = 'drop-frequency';
    row.append(legend, mhz, direction, mode, use, tone, path, drop);
    rows.append(row);
    this.#numberRows();
    this.#syncRow(row);
    if (focus) mhz.focus();
  }

  /** @param {HTMLElement | null} row */
  #dropRow(row) {
    const rows = this.#form.querySelector('.sat-freqs');
    if (!row || !rows) return;
    if (rows.children.length <= 1) { this.#say('A satellite keeps one frequency at least.'); return; }
    row.remove();
    this.#numberRows();
    /** @type {HTMLElement | null} */ (rows.querySelector('[data-part="mhz"]'))?.focus();
  }

  /** Name each row's fields after its place. */
  #numberRows() {
    const rows = this.#form.querySelectorAll('.sat-freq');
    rows.forEach((row, index) => {
      const n = index + 1;
      const legend = row.querySelector('legend');
      if (legend) legend.textContent = `Frequency ${n}`;
      row.querySelector('[data-part="mhz"]')?.setAttribute('aria-label', `Frequency ${n}, MHz`);
      row.querySelector('[data-sat="drop-frequency"]')?.setAttribute('aria-label', `Remove frequency ${n}`);
    });
  }

  /**
   * A tone only for an uplink, a path only for APRS's uplink.
   * @param {HTMLElement} row
   */
  #syncRow(row) {
    const part = (/** @type {string} */ name) => /** @type {HTMLInputElement} */ (row.querySelector(`[data-part="${name}"]`));
    const uplink = part('direction').value === 'uplink';
    part('tone').disabled = !uplink;
    part('path').disabled = !(uplink && part('use').value === 'aprs');
  }

  /** @returns {SatelliteForm} */
  #read() {
    const value = (/** @type {string} */ id) => /** @type {HTMLInputElement | null} */ (this.#form.querySelector(`#${id}`))
      ?.value ?? '';
    return {
      number: value('sat-number'), name: value('sat-name'),
      frequencies: [...this.#form.querySelectorAll('.sat-freq')].map((row) => {
        /** @param {string} name */
        const part = (name) => {
          const input = /** @type {HTMLInputElement} */ (row.querySelector(`[data-part="${name}"]`));
          return input.disabled ? '' : input.value;
        };
        return { mhz: part('mhz'), direction: part('direction'), mode: part('mode'), use: part('use'),
          tone: part('tone'), path: part('path') };
      }),
    };
  }

  #save() {
    if (!this.#editor) return;
    const checked = satelliteCommand(this.#read(), this.#state?.satellites ?? [], this.#editor.editing);
    if ('error' in checked) { this.#say(`${checked.error}.`); return; }
    this.#say('');
    this.#pending = { action: checked.command.action, number: checked.command.number };
    if (!this.#stream.sendSatellite(checked.command)) {
      this.#pending = null;
      this.#say('Not connected to the engine: try again once it is back.');
    }
  }

  #import() {
    const path = this.#path.value.trim();
    if (!path || this.#stream.remote) return;
    this.#importNote.textContent = 'Reading the file…';
    this.#importNote.hidden = false;
    if (!this.#stream.importElements(path)) this.#importNote.textContent = 'Not connected to the engine.';
  }
}
