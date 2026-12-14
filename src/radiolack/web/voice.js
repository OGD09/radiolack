// @ts-check
/**
 * The VFO's voice in the interface, greyed (docs/design/outputs-and-transmit.md,
 * Part 3, The voice's interface): TX beside the mode chip, focusable and
 * `aria-disabled`, its note by `aria-describedby`; the arrow beside it, which
 * opens the Voice card under the readout, as the mode chip opens the Mode
 * and filter panel; on a phone, a large TX in the bottom bar, the card a
 * sheet rising from the bottom edge over a scrim. The card holds the
 * voice's settings at the engine's defaults, the hello's `voice`, each
 * greyed: Shift, with where TX would transmit, Tone, the 1750 Hz button,
 * Push-to-talk mode, Longest transmission, Transmit through, Mic level
 * with its meter, empty while the microphone is closed, and Advanced,
 * folded: Compression, Bass, Treble, FM deviation and VOX; and the voice
 * identification's Record. Why? opens Part 2's card. Radiolack does not
 * transmit: nothing here sends a command, and TX's press goes through
 * voicecapture.js, which refuses first.
 */

import { rangeAt } from './bandplan.js';
import { formatFrequency } from './frequency.js';
import { TRANSMIT_NOTE, WHY_CARD } from './plugins.js';

/** @typedef {import('./bandplan.js').BandPlan} BandPlan */
/** @typedef {import('./stream.js').VoiceDefaults} VoiceDefaults */
/** @typedef {import('./stream.js').VoiceValue} VoiceValue */

/** The VFO's modes that transmit, as the engine's (modulate.MODES). */
export const VOICE_MODES = ['NFM', 'USB', 'LSB', 'AM'];
export const REPEATER_OUTPUT = 'amateur-repeater-output';
const SVG_NS = 'http://www.w3.org/2000/svg';

/**
 * What TX's note says: transmission is off, and, in a mode that does not
 * transmit, why TX would stay off there too.
 * @param {string} mode  the VFO's
 */
export function txNote(mode) {
  if (VOICE_MODES.includes(mode)) return TRANSMIT_NOTE;
  return `${TRANSMIT_NOTE} ${mode} does not transmit: ${VOICE_MODES.slice(0, -1).join(', ')} and AM do.`;
}

/**
 * A shift in kHz, signed, as the card writes it: "−600 kHz", "+1.6 MHz".
 * @param {number} hz
 */
export function shiftText(hz) {
  const sign = hz < 0 ? '−' : '+';
  const size = Math.abs(hz);
  return size >= 1e6 ? `${sign}${size / 1e6} MHz` : `${sign}${size / 1e3} kHz`;
}

/**
 * Where TX would transmit from the VFO under the shift set, as the
 * engine's `voice.planned` places it: Automatic takes the band plan's
 * repeater input, an output without a shift staying simplex, which the
 * line says.
 * @param {number} vfoHz
 * @param {Record<string, VoiceValue>} settings  the Voice card's, at their defaults
 * @param {BandPlan} plan
 */
export function transmitLine(vfoHz, settings, plan) {
  const range = rangeAt(plan.ranges, vfoHz);
  let shift = 0;
  if (settings.shift === 'typed' && typeof settings.shift_hz === 'number') shift = settings.shift_hz;
  else if (settings.shift === 'automatic' && range?.shift) shift = range.shift;
  const on = `TX ${formatFrequency(vfoHz + shift)} MHz`;
  if (settings.shift === 'automatic' && range?.type === REPEATER_OUTPUT && !range.shift) {
    return `${on}: the band plan gives no shift for this repeater output, simplex`;
  }
  if (!shift) return `${on}, simplex`;
  return settings.shift === 'automatic' ? `${on}: the repeater's input, ${shiftText(shift)}` : `${on}, ${shiftText(shift)}`;
}

/** @type {Record<string, Record<string, string>>} */
const NAMES = {
  shift: { automatic: 'Automatic', none: 'None', typed: 'Typed' },
  push: { hold: 'Hold', toggle: 'Toggle' },
  form: { blink: 'Call sign blinking beside TX', status: 'A line in the status line', both: 'Both' },
  automatic: { off: 'Off', cw: 'CW', voice: 'Voice' },
  when: { end: 'At the end of each transmission', interval: 'Every interval while transmitting', both: 'Both' },
  log_format: { text: 'Text', csv: 'CSV' },
};

/**
 * A setting's value as the greyed field shows it.
 * @param {string} key  its name in the hello's `voice`
 * @param {VoiceValue | undefined} value
 */
export function valueText(key, value) {
  if (value === undefined) return '';
  if (typeof value === 'string') return NAMES[key]?.[value] ?? value;
  if (value === null) return { tone_hz: 'None', through: 'The receiver shown' }[key] ?? 'None';
  if (typeof value === 'boolean') return value ? 'On' : 'Off';
  switch (key) {
    case 'longest_s': return value % 60 ? `${value / 60} min`.replace('.5 min', ' min 30 s') : `${value / 60} min`;
    case 'shift_hz': return value ? shiftText(value) : '0 kHz';
    case 'tone_hz': return `${value} Hz`;
    case 'deviation_hz': return `${value / 1000} kHz`;
    case 'bass_db': case 'treble_db': case 'cw_level_db': return `${value} dB`;
    case 'interval_min': return `${value} min`;
    case 'cw_speed_wpm': return `${value} words a minute`;
    case 'cw_pitch_hz': return `${value} Hz`;
    case 'through': return `Receiver ${value}`;
    default: return String(value);
  }
}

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
 * A greyed field: its label and its value as read-only text.
 * @param {string} id
 * @param {string} label
 * @param {string} value
 * @param {string} note  the id of what describes it
 */
function textField(id, label, value, note) {
  const field = el('div', 'field');
  const name = el('label', '', label);
  name.htmlFor = id;
  const input = el('input');
  input.type = 'text';
  input.id = id;
  input.value = value;
  input.readOnly = true;
  input.autocomplete = 'off';
  input.setAttribute('aria-disabled', 'true');
  input.setAttribute('aria-describedby', note);
  field.append(name, input);
  return field;
}

/**
 * A greyed choice among a few: a segmented group, the default checked.
 * @param {string} id
 * @param {string} label
 * @param {[string, string][]} options  value and text
 * @param {string} checked
 * @param {string} note
 */
function segmentedField(id, label, options, checked, note) {
  const field = el('div', 'field');
  const name = el('span', 'label', label);
  name.id = `${id}-label`;
  const group = el('div', 'segmented');
  group.id = id;
  group.setAttribute('role', 'radiogroup');
  group.setAttribute('aria-labelledby', name.id);
  group.setAttribute('aria-describedby', note);
  for (const [value, text] of options) {
    const button = el('button', '', text);
    button.type = 'button';
    button.setAttribute('role', 'radio');
    button.dataset.value = value;
    button.setAttribute('aria-checked', String(value === checked));
    button.setAttribute('aria-disabled', 'true');
    group.append(button);
  }
  field.append(name, group);
  return field;
}

/**
 * A greyed switch, its default shown.
 * @param {string} id
 * @param {string} label
 * @param {boolean} checked
 * @param {string} note
 */
export function checkField(id, label, checked, note) {
  const line = el('label', 'check');
  const box = el('input');
  box.type = 'checkbox';
  box.id = id;
  box.checked = checked;
  box.setAttribute('aria-disabled', 'true');
  box.setAttribute('aria-describedby', note);
  line.append(box, ` ${label}`);
  return line;
}

export { textField as greyedText };

/**
 * Keep a greyed control as it is: a press, Space or Enter on a box, a
 * segment or a button marked `aria-disabled` changes nothing.
 * @param {HTMLElement} root
 */
export function holdGreyed(root) {
  root.addEventListener('click', (event) => {
    const target = /** @type {Element} */ (event.target);
    const greyed = target.closest('[aria-disabled="true"]');
    if (greyed && root.contains(greyed) && !(greyed instanceof HTMLInputElement && greyed.type === 'text')) {
      event.preventDefault();
    }
  });
}

/**
 * @typedef {object} VoiceElements
 * @property {HTMLButtonElement} tx      beside the mode chip
 * @property {HTMLButtonElement} arrow   beside TX, which opens the card
 * @property {HTMLButtonElement} pad     the large TX in a phone's bottom bar
 * @property {HTMLElement} card          empty: the card draws itself into it
 * @property {HTMLElement} scrim         under the card, on a phone
 * @property {HTMLElement} note          TX's note, which `aria-describedby` names
 */

/** TX, its arrow and the Voice card (module docstring). */
export class VoiceControls {
  #els;
  /** @type {(down: boolean) => void} */
  #onPress;
  /** @type {HTMLElement | null} */
  #opener = null;
  /** @type {HTMLButtonElement} */
  #why;
  /** @type {HTMLElement} */
  #whyCard;
  /** @type {HTMLElement} */
  #body;
  /** @type {HTMLElement} */
  #line;
  /** @type {HTMLElement} */
  #cardNote;
  /** @type {VoiceDefaults | null} */
  #defaults = null;
  #shown = '';          // the line and the note as last written
  /** @type {HTMLElement | null} */
  #meter = null;
  #level = '';          // the meter's width as last written

  /**
   * @param {VoiceElements} els
   * @param {(down: boolean) => void} onPress  TX pressed or released, on either button
   */
  constructor(els, onPress) {
    this.#els = els;
    this.#onPress = onPress;
    const { tx, arrow, pad, card, scrim, note } = els;
    note.textContent = TRANSMIT_NOTE;
    for (const button of [tx, pad]) {
      button.setAttribute('aria-disabled', 'true');
      button.setAttribute('aria-describedby', note.id);
      button.addEventListener('pointerdown', (event) => {
        if (event.button === 0) this.#onPress(true);
      });
      button.addEventListener('pointerup', () => this.#onPress(false));
      button.addEventListener('pointercancel', () => this.#onPress(false));
      button.addEventListener('keydown', (event) => {
        if ((event.key === ' ' || event.key === 'Enter') && !event.repeat) {
          event.preventDefault();
          this.#onPress(true);
        }
      });
      button.addEventListener('keyup', (event) => {
        if (event.key === ' ' || event.key === 'Enter') this.#onPress(false);
      });
      // Greyed: a press opens the card, which says why.
      button.addEventListener('click', () => this.open(button));
    }
    arrow.addEventListener('click', () => (card.hidden ? this.open(arrow) : this.close(true)));
    scrim.addEventListener('pointerdown', (event) => { event.preventDefault(); this.close(false); });

    const head = el('div', 'voice-head');
    const heading = el('h3', '', 'Voice');
    heading.id = 'voice-heading';
    this.#why = el('button', 'why', 'Why?');
    this.#why.type = 'button';
    this.#why.id = 'voice-why';
    this.#why.title = 'Why transmission is off';
    this.#why.setAttribute('aria-expanded', 'false');
    this.#why.setAttribute('aria-controls', 'voice-why-card');
    const close = el('button', 'close');
    close.type = 'button';
    close.setAttribute('aria-label', 'Close the Voice card');
    const cross = document.createElementNS(SVG_NS, 'svg');
    cross.setAttribute('class', 'ico');
    cross.setAttribute('viewBox', '0 0 24 24');
    cross.setAttribute('aria-hidden', 'true');
    const path = document.createElementNS(SVG_NS, 'path');
    path.setAttribute('d', 'M6.5 6.5l11 11M17.5 6.5l-11 11');
    cross.append(path);
    close.append(cross);
    close.addEventListener('click', () => this.close(true));
    head.append(heading, this.#why, close);
    this.#whyCard = el('div', 'transmit-card');
    this.#whyCard.id = 'voice-why-card';
    this.#whyCard.setAttribute('role', 'region');
    this.#whyCard.setAttribute('aria-labelledby', 'voice-why-heading');
    this.#whyCard.hidden = true;
    const whyHeading = el('h4', '', WHY_CARD.heading);
    whyHeading.id = 'voice-why-heading';
    this.#whyCard.append(whyHeading, ...WHY_CARD.paragraphs.map((text) => el('p', '', text)));
    this.#why.addEventListener('click', () => this.#toggleWhy());
    this.#cardNote = el('p', 'note');
    this.#cardNote.id = 'voice-note';
    this.#line = el('p', 'voice-line');
    this.#line.id = 'voice-line';
    this.#body = el('div', 'voice-body');
    card.setAttribute('aria-labelledby', heading.id);
    card.replaceChildren(head, this.#whyCard, this.#cardNote, this.#line, this.#body);
    holdGreyed(card);
    card.addEventListener('keydown', (event) => {
      if (event.key !== 'Escape') return;
      event.preventDefault();
      event.stopPropagation();
      if (!this.#whyCard.hidden) this.#toggleWhy();
      else this.close(true);
    });
    document.addEventListener('pointerdown', (event) => {
      const target = /** @type {Node} */ (event.target);
      if (card.hidden || card.contains(target) || [tx, arrow, pad].some((one) => one.contains(target))) return;
      this.close(false);
    });
  }

  /** Whether the Voice card is open. */
  get isOpen() {
    return !this.#els.card.hidden;
  }

  /**
   * Draw the card's settings at the engine's defaults; none from an engine
   * older than the voice, whose TX stays greyed alone.
   * @param {VoiceDefaults | null} defaults
   */
  setDefaults(defaults) {
    this.#defaults = defaults;
    this.#shown = '';
    if (!defaults) {
      this.#body.replaceChildren(el('p', 'note', 'Radiolack runs an engine without the voice.'));
      return;
    }
    const s = defaults.settings, note = this.#cardNote.id;
    const list = (/** @type {string} */ key) => {
      const values = defaults.choices[key];
      return Array.isArray(values) ? values.map(String) : [];
    };
    const advanced = el('details', 'voice-advanced');
    const summary = el('summary', '', 'Advanced');
    advanced.append(summary,
      segmentedField('voice-compression', 'Compression', list('compressions').map((one) => [one, one]),
        String(s.compression), note),
      textField('voice-bass', 'Bass', valueText('bass_db', s.bass_db), note),
      textField('voice-treble', 'Treble', valueText('treble_db', s.treble_db), note),
      segmentedField('voice-deviation', 'FM deviation',
        list('deviations_hz').map((one) => [one, valueText('deviation_hz', Number(one))]), String(s.deviation_hz), note),
      checkField('voice-vox', 'VOX', false, note),
      textField('voice-vox-threshold', 'VOX threshold', '\u221230 dBFS', note),
      textField('voice-vox-hang', 'VOX hang', '1 s', note));
    const meter = el('div', 'voice-meter');
    meter.id = 'voice-meter';
    meter.setAttribute('role', 'img');
    meter.setAttribute('aria-label', 'Microphone level: closed');
    meter.append(el('div', 'fill'));
    this.#meter = meter;
    this.#level = '';
    const level = textField('voice-mic', 'Mic level', '0 dB', note);
    level.append(meter, el('p', 'note', 'The microphone is closed.'));
    const burst = el('button', 'btn', '1750 Hz');
    burst.type = 'button';
    burst.id = 'voice-burst';
    burst.setAttribute('aria-disabled', 'true');
    burst.setAttribute('aria-describedby', note);
    burst.title = "A repeater's opening tone, while held, 3 s at most";
    const record = el('button', 'btn', 'Record');
    record.type = 'button';
    record.id = 'voice-record';
    record.setAttribute('aria-disabled', 'true');
    record.setAttribute('aria-describedby', `voice-record-note ${note}`);
    const recordNote = el('p', 'note', 'Your call sign in your voice, 5 s at most, for the automatic identification.');
    recordNote.id = 'voice-record-note';
    const identification = el('div', 'field');
    identification.append(el('span', 'label', 'Voice identification'), record, recordNote);
    const shift = segmentedField('voice-shift', 'Shift', list('shifts').map((one) => [one, valueText('shift', one)]),
      String(s.shift), note);
    shift.append(textField('voice-shift-typed', 'Typed shift', valueText('shift_hz', s.shift_hz), note));
    this.#body.replaceChildren(
      shift,
      textField('voice-tone', 'Tone', valueText('tone_hz', s.tone_hz), note),
      burst,
      segmentedField('voice-push', 'Push-to-talk mode', list('push_modes').map((one) => [one, valueText('push', one)]),
        String(s.push), note),
      textField('voice-longest', 'Longest transmission', valueText('longest_s', s.longest_s), note),
      textField('voice-through', 'Transmit through', valueText('through', s.through), note),
      level,
      advanced,
      identification);
  }

  /**
   * Follow the VFO: TX's note in its mode, and where it would transmit;
   * written only when it changes.
   * @param {number} vfoHz
   * @param {string} mode
   * @param {BandPlan} plan
   */
  update(vfoHz, mode, plan) {
    const note = txNote(mode);
    const line = this.#defaults && VOICE_MODES.includes(mode) ? transmitLine(vfoHz, this.#defaults.settings, plan) : '';
    const key = `${note}\n${line}`;
    if (key === this.#shown) return;
    this.#shown = key;
    this.#els.note.textContent = note;
    this.#cardNote.textContent = note;
    this.#line.textContent = line;
    this.#line.hidden = !line;
  }

  /**
   * Mic level's meter: a block's peak in dBFS from -60 to 0, empty at
   * -Infinity, as the capture gives it once closed; written only when it
   * changes.
   * @param {number} db
   */
  setLevel(db) {
    if (!this.#meter) return;
    const share = Number.isFinite(db) ? Math.min(1, Math.max(0, (db + 60) / 60)) : 0;
    const width = `${Math.round(share * 100)}%`;
    if (width === this.#level) return;
    this.#level = width;
    const fill = /** @type {HTMLElement} */ (this.#meter.firstElementChild);
    fill.style.width = width;
    this.#meter.setAttribute('aria-label', Number.isFinite(db) ? `Microphone level: ${Math.round(db)} dBFS`
      : 'Microphone level: closed');
  }

  /**
   * Open the card under the readout, or as a sheet on a phone.
   * @param {HTMLElement} opener
   */
  open(opener) {
    const { card, scrim, arrow } = this.#els;
    this.#opener = opener;
    card.hidden = false;
    scrim.hidden = false;
    arrow.setAttribute('aria-expanded', 'true');
    this.#why.focus();
  }

  /** @param {boolean} keyboard  focus goes back to what opened it */
  close(keyboard) {
    const { card, scrim, arrow } = this.#els;
    if (card.hidden) return;
    card.hidden = true;
    scrim.hidden = true;
    arrow.setAttribute('aria-expanded', 'false');
    if (!this.#whyCard.hidden) this.#toggleWhy();
    if (keyboard) this.#opener?.focus();
    this.#opener = null;
  }

  #toggleWhy() {
    const open = this.#whyCard.hidden;
    this.#whyCard.hidden = !open;
    this.#why.setAttribute('aria-expanded', String(open));
  }
}
