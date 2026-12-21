// @ts-check
/**
 * The Settings menu's Transmit part (docs/design/outputs-and-transmit.md,
 * Settings and The interface): the station's Call sign, its Locator,
 * for FT8's messages, with the button that would fill it from the
 * antenna's position (plugins.md, FT8 and WSPR's transmission), the Bands its
 * licence allows, among the band plan's amateur bands, each a small box,
 * and its Power, all greyed at their defaults, empty, none and the lowest,
 * with the note and Why?, whose card opens under the part, as the plugins'
 * settings show theirs; then the voice's (Part 3, The voice's settings):
 * Voice, its switch, Allow paired devices to transmit, both off, and
 * Identification, its reminder, automatic identification and log, at the
 * engine's defaults, the hello's `voice`. Radiolack does not transmit:
 * nothing here changes a setting or sends anything to the engine, on any
 * device.
 */

import { TRANSMIT_NOTE, WHY_CARD } from './plugins.js';
import { checkField, greyedText, holdGreyed, valueText } from './voice.js';

/** @typedef {import('./stream.js').VoiceDefaults} VoiceDefaults */

/** @typedef {import('./bandplan.js').BandPlan} BandPlan */

/**
 * The plan's amateur bands, lowest first, each by its short name, or its
 * name without one, as the engine's band check names them
 * (bandplan.py, `BandPlan.amateur`).
 * @param {BandPlan} plan
 * @returns {string[]}
 */
export function amateurBands(plan) {
  return plan.bands.filter((band) => band.type === 'amateur').map((band) => band.short ?? band.name);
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

/** The Transmit part, drawn into its section of the Settings menu. */
export class TransmitSettings {
  /** @type {HTMLElement} */
  #section;
  /** @type {HTMLElement} */
  #bands;
  /** @type {HTMLButtonElement} */
  #why;
  /** @type {HTMLElement} */
  #card;
  /** @type {string | null} */
  #shown = null;            // the bands drawn, none before the first plan
  /** @type {HTMLElement} */
  #voice;

  /** @param {HTMLElement} section  empty: the part draws its head, fields, note and card */
  constructor(section) {
    this.#section = section;
    const head = el('div', 'transmit-head');
    this.#why = el('button', 'why', 'Why?');
    this.#why.type = 'button';
    this.#why.id = 'st-transmit-why';
    this.#why.setAttribute('aria-expanded', 'false');
    this.#why.setAttribute('aria-controls', 'st-transmit-card');
    this.#why.title = 'Why transmission is off';
    head.append(el('h3', '', 'Transmit'), this.#why);
    const note = el('p', 'note', TRANSMIT_NOTE);
    note.id = 'st-transmit-note';

    const call = el('input');
    call.type = 'text';
    call.id = 'st-transmit-call';
    call.value = '';
    call.readOnly = true;
    call.autocomplete = 'off';
    call.setAttribute('aria-disabled', 'true');
    call.setAttribute('aria-describedby', note.id);
    const callField = el('div', 'field');
    const callLabel = el('label', '', 'Call sign');
    callLabel.htmlFor = call.id;
    callField.append(callLabel, call);

    const locator = el('input');
    locator.type = 'text';
    locator.id = 'st-transmit-locator';
    locator.value = '';
    locator.readOnly = true;
    locator.autocomplete = 'off';
    locator.setAttribute('aria-disabled', 'true');
    locator.setAttribute('aria-describedby', note.id);
    const fill = el('button', 'btn', "From the antenna's position");
    fill.type = 'button';
    fill.id = 'st-transmit-locator-fill';
    fill.setAttribute('aria-disabled', 'true');
    fill.setAttribute('aria-describedby', note.id);
    const locatorField = el('div', 'field');
    const locatorLabel = el('label', '', 'Locator');
    locatorLabel.htmlFor = locator.id;
    locatorField.append(locatorLabel, locator, fill);

    this.#bands = el('div', 'transmit-bands');
    this.#bands.id = 'st-transmit-bands';
    this.#bands.setAttribute('role', 'group');
    this.#bands.setAttribute('aria-labelledby', 'st-transmit-bands-label');
    this.#bands.setAttribute('aria-describedby', note.id);
    const bandsField = el('div', 'field');
    const bandsLabel = el('span', 'label', 'Bands your licence allows');
    bandsLabel.id = 'st-transmit-bands-label';
    bandsField.append(bandsLabel, this.#bands);

    const power = el('input');
    power.type = 'range';
    power.id = 'st-transmit-power';
    power.min = '0';
    power.max = '100';
    power.step = '1';
    power.value = '0';
    power.setAttribute('aria-disabled', 'true');
    power.setAttribute('aria-valuetext', 'Lowest');
    power.setAttribute('aria-describedby', note.id);
    const powerField = el('div', 'field');
    const powerLabel = el('label', '', 'Power: lowest');
    powerLabel.htmlFor = power.id;
    powerField.append(powerLabel, power);

    this.#card = el('div', 'transmit-card');
    this.#card.id = 'st-transmit-card';
    this.#card.setAttribute('role', 'region');
    this.#card.setAttribute('aria-labelledby', 'st-transmit-card-heading');
    this.#card.hidden = true;
    const heading = el('h4', '', WHY_CARD.heading);
    heading.id = 'st-transmit-card-heading';
    const close = el('button', 'btn', 'Close');
    close.type = 'button';
    const actions = el('div', 'actions');
    actions.append(close);
    this.#card.append(heading, ...WHY_CARD.paragraphs.map((text) => el('p', '', text)), actions);

    this.#voice = el('div', 'transmit-voice');
    this.#voice.id = 'st-transmit-voice';
    this.#voice.hidden = true;
    section.replaceChildren(head, this.#card, callField, locatorField, bandsField, powerField, this.#voice, note);
    holdGreyed(this.#voice);
    // Greyed: the boxes and the slider stay where they are, focusable so that a screen reader reads them.
    section.addEventListener('click', (event) => {
      const target = /** @type {Element} */ (event.target);
      if (target instanceof HTMLInputElement && target.getAttribute('aria-disabled') === 'true') event.preventDefault();
      if (target === this.#why) this.#toggle(!this.cardOpen);
      else if (target === close) { this.#toggle(false); this.#why.focus(); }
    });
    // The slider stays at the lowest: neither a pointer nor a key other than Tab and Escape moves it.
    power.addEventListener('pointerdown', (event) => event.preventDefault());
    power.addEventListener('keydown', (event) => {
      if (event.key !== 'Tab' && event.key !== 'Escape') event.preventDefault();
    });
    power.addEventListener('input', () => { power.value = '0'; });
    // Escape closes the card alone, the menu staying open; so does a press outside it.
    section.addEventListener('keydown', (event) => {
      if (event.key !== 'Escape' || this.#card.hidden) return;
      this.#toggle(false);
      this.#why.focus();
      event.preventDefault();
      event.stopPropagation();
    });
    document.addEventListener('pointerdown', (event) => {
      const target = /** @type {Node} */ (event.target);
      if (!this.#card.hidden && !this.#card.contains(target) && target !== this.#why) this.#toggle(false);
    });
  }

  /**
   * Draw the bands of the plan in use, each box off.
   * @param {readonly string[]} bands
   */
  setBands(bands) {
    const key = bands.join('\n');
    if (key === this.#shown) return;
    this.#shown = key;
    this.#bands.replaceChildren(...bands.map((name, index) => {
      const label = el('label', 'check');
      const box = el('input');
      box.type = 'checkbox';
      box.id = `st-transmit-band-${index}`;
      box.checked = false;
      box.setAttribute('aria-disabled', 'true');
      label.append(box, ` ${name}`);
      return label;
    }));
    if (!bands.length) this.#bands.append(el('span', 'note', 'The band plan lists no amateur band.'));
  }

  /**
   * Draw the voice's settings at the engine's defaults; none from an
   * engine older than the voice.
   * @param {VoiceDefaults | null} defaults
   */
  setVoice(defaults) {
    this.#voice.hidden = !defaults;
    if (!defaults) {
      this.#voice.replaceChildren();
      return;
    }
    const id = defaults.identification, note = 'st-transmit-note';
    const field = (/** @type {string} */ key, /** @type {string} */ label) => greyedText(`st-transmit-${key}`, label,
      valueText(key, id[key]), note);
    const heading = el('h4', '', 'Identification');
    this.#voice.replaceChildren(
      checkField('st-transmit-voice-on', 'Voice', false, note),
      checkField('st-transmit-paired', 'Allow paired devices to transmit', false, note),
      heading,
      checkField('st-transmit-reminder', 'Reminder to say the call sign', id.reminder === true, note),
      field('interval_min', 'Interval'),
      field('form', 'Form'),
      field('automatic', 'Automatic identification'),
      field('when', 'When'),
      field('cw_speed_wpm', 'CW speed'),
      field('cw_pitch_hz', 'CW pitch'),
      field('cw_level_db', 'CW level against the voice'),
      checkField('st-transmit-log', 'Log of transmissions', id.log === true, note),
      field('log_format', 'Format'));
  }

  /** Whether Why?'s card is open, for the menu's own Escape. */
  get cardOpen() {
    return !this.#card.hidden;
  }

  /** @param {boolean} open */
  #toggle(open) {
    this.#card.hidden = !open;
    this.#why.setAttribute('aria-expanded', String(open));
  }
}
