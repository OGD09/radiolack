// The card that describes an ISM protocol (docs/design/plugins.md, Where the
// described decoder stands, pull request 9b): its guided fields drawn from a
// form (described.js), a row per field of the frame with its Remove, and the
// form read back from what was typed. The pane (pane.js) opens it, draws it
// again when its slicer, its check or its rows change, and sends what Save
// checks.

import { CHECKS, FIELDS, MODULATIONS, NAME_MAX, ROLES, SLICERS, TIMINGS, TIMING_NAMES, UNITS } from './described.js';

/** @typedef {import('./described.js').DescriptionForm} DescriptionForm */
/** @typedef {import('./described.js').FieldForm} FieldForm */
/** @typedef {import('./described.js').Slicer} Slicer */

/**
 * An element with its class and text.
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
 * A labelled text field, its value as typed.
 * @param {string} key  its `data-d`
 * @param {string} label
 * @param {string} value
 * @param {{numeric?: boolean, hint?: string, maxLength?: number}} [options]
 */
function textField(key, label, value, options = {}) {
  const field = el('div', 'field');
  const id = `described-${key}`;
  const name = el('label', '', label);
  name.htmlFor = id;
  const input = el('input');
  input.type = 'text';
  input.id = id;
  input.dataset.d = key;
  input.value = value;
  input.autocomplete = 'off';
  input.spellcheck = false;
  if (options.numeric) input.inputMode = 'decimal';
  if (options.maxLength) input.maxLength = options.maxLength;
  if (options.hint) input.placeholder = options.hint;
  field.append(name, input);
  return field;
}

/**
 * A labelled list of choices.
 * @param {string} key
 * @param {string} label
 * @param {[string, string][]} choices
 * @param {string} value
 * @param {string} [id]
 */
function choiceField(key, label, choices, value, id = `described-${key}`) {
  const field = el('div', 'field');
  const name = el('label', '', label);
  name.htmlFor = id;
  const select = el('select');
  select.id = id;
  select.dataset.d = key;
  for (const [option, text] of choices) {
    const o = el('option', '', text);
    o.value = option;
    o.selected = option === value;
    select.append(o);
  }
  field.append(name, select);
  return field;
}

/**
 * A labelled box.
 * @param {string} key
 * @param {string} label
 * @param {boolean} checked
 * @param {string} [id]
 */
function boxField(key, label, checked, id = `described-${key}`) {
  const wrap = el('label', 'check');
  const box = el('input');
  box.type = 'checkbox';
  box.id = id;
  box.dataset.d = key;
  box.checked = checked;
  wrap.append(box, ` ${label}`);
  return wrap;
}

/**
 * The card's body for a form: a new description's when ``editing`` is
 * null, else the one of that name's, with Remove.
 * @param {DescriptionForm} form
 * @param {string | null} editing
 * @returns {HTMLElement}
 */
export function drawForm(form, editing) {
  const body = el('div', 'plugin-card-body described-form');
  body.append(el('h3', '', editing === null ? 'Describe a protocol' : `Edit ${editing}`));
  body.append(el('p', '', 'The frames of sensors that no protocol reads: how they are sent, and what their bits '
    + 'say. Saved with this receiver.'));
  body.append(textField('name', 'Name, the sensors\' model', form.name, { maxLength: NAME_MAX }));
  const radio = el('div', 'described-row');
  radio.append(choiceField('modulation', 'Modulation', MODULATIONS, form.modulation),
    choiceField('slicer', 'Coding', Object.entries(SLICERS).map(([value, { name }]) => [value, name]), form.slicer));
  body.append(radio);
  const slicer = /** @type {Slicer} */ (Object.hasOwn(SLICERS, form.slicer) ? form.slicer : 'pwm');
  const timings = el('div', 'described-row');
  for (const timing of TIMINGS) {
    const name = TIMING_NAMES[slicer][timing];
    if (name) timings.append(textField(timing, name, form.timings[timing], { numeric: true }));
  }
  body.append(timings);
  body.append(boxField('invert', 'Bits inverted: a 1 read as 0', form.invert));
  const frame = el('div', 'described-row');
  frame.append(textField('preamble', 'Preamble, before the frame', form.preamble, { hint: 'None, or bits such as 1010' }),
    textField('bits', 'Frame (bits)', form.bits, { numeric: true }));
  body.append(frame);
  const check = el('div', 'described-row');
  check.append(choiceField('check', 'Check', CHECKS, form.check));
  if (form.check === 'crc8' || form.check === 'crc16') {
    check.append(textField('poly', 'Polynomial', form.poly, { hint: form.check === 'crc8' ? '0x31' : '0x1021' }),
      textField('init', 'Initial value', form.init, { hint: '0x00' }));
  }
  body.append(check);
  body.append(el('p', 'note', form.check === 'none' ? 'Without a check, a frame counts once it comes twice.'
    : 'The check is the frame\'s last byte, or two for CRC-16, over the bytes before it.'));
  const fields = el('fieldset', 'described-fields');
  fields.append(el('legend', '', 'Fields'));
  for (const [index, field] of form.fields.entries()) fields.append(fieldRow(field, index));
  const add = el('button', 'btn', 'Add a field');
  add.type = 'button';
  add.dataset.act = 'described-add';
  add.disabled = form.fields.length >= FIELDS;
  fields.append(add);
  body.append(fields);
  const status = el('p', 'note described-status');
  status.setAttribute('role', 'status');
  status.hidden = true;
  body.append(status);
  const actions = el('div', 'actions');
  if (editing !== null) {
    const remove = el('button', 'btn danger', 'Remove');
    remove.type = 'button';
    remove.dataset.act = 'described-remove';
    actions.append(remove);
  }
  const cancel = el('button', 'btn', 'Cancel');
  cancel.type = 'button';
  cancel.dataset.act = 'close';
  const save = el('button', 'btn primary', 'Save');
  save.type = 'button';
  save.dataset.act = 'described-save';
  actions.append(cancel, save);
  body.append(actions);
  return body;
}

/**
 * A field's row: its name, bits, sign, scale, offset, unit and role, and
 * Remove, each named after the row's number for a screen reader.
 * @param {FieldForm} field
 * @param {number} index
 */
function fieldRow(field, index) {
  const row = el('div', 'described-field');
  row.dataset.row = String(index);
  const number = index + 1;
  /**
   * @param {string} key
   * @param {string} label
   * @param {string} value
   * @param {boolean} [numeric]
   */
  const text = (key, label, value, numeric = false) => {
    const wrap = el('label', `described-cell ${key}`);
    wrap.append(el('span', '', label));
    const input = el('input');
    input.type = 'text';
    input.dataset.d = key;
    input.value = value;
    input.autocomplete = 'off';
    input.spellcheck = false;
    if (numeric) input.inputMode = 'decimal';
    input.setAttribute('aria-label', `Field ${number}: ${label}`);
    wrap.append(input);
    return wrap;
  };
  /**
   * @param {string} key
   * @param {string} label
   * @param {[string, string][]} choices
   * @param {string} value
   */
  const choice = (key, label, choices, value) => {
    const wrap = el('label', `described-cell ${key}`);
    wrap.append(el('span', '', label));
    const select = el('select');
    select.dataset.d = key;
    select.setAttribute('aria-label', `Field ${number}: ${label}`);
    for (const [option, name] of choices) {
      const o = el('option', '', name);
      o.value = option;
      o.selected = option === value;
      select.append(o);
    }
    wrap.append(select);
    return wrap;
  };
  const signed = el('label', 'described-cell signed');
  signed.append(el('span', '', 'Signed'));
  const box = el('input');
  box.type = 'checkbox';
  box.dataset.d = 'signed';
  box.checked = field.signed;
  box.setAttribute('aria-label', `Field ${number}: Signed`);
  signed.append(box);
  const remove = el('button', 'close', '×');
  remove.type = 'button';
  remove.dataset.act = 'described-drop';
  remove.setAttribute('aria-label', `Remove field ${number}`);
  row.append(text('name', 'Name', field.name), text('first', 'First bit', field.first, true),
    text('bits', 'Bits', field.bits, true), signed, text('scale', 'Scale', field.scale, true),
    text('offset', 'Offset', field.offset, true), choice('unit', 'Unit', UNITS, field.unit),
    choice('role', 'Role', ROLES, field.role), remove);
  return row;
}

/**
 * The form as the card's controls hold it; ``on`` is kept from the
 * description being edited.
 * @param {HTMLElement} body
 * @param {boolean} on
 * @returns {DescriptionForm}
 */
export function readForm(body, on) {
  /**
   * @param {ParentNode} root
   * @param {string} key
   */
  const value = (root, key) => {
    const control = root.querySelector(`[data-d="${key}"]`);
    return control instanceof HTMLInputElement || control instanceof HTMLSelectElement ? control.value : '';
  };
  /**
   * @param {ParentNode} root
   * @param {string} key
   */
  const ticked = (root, key) => {
    const control = root.querySelector(`[data-d="${key}"]`);
    return control instanceof HTMLInputElement && control.checked;
  };
  const head = /** @type {ParentNode} */ (body);
  /** @type {Record<import('./described.js').Timing, string>} */
  const timings = { pulse_us: '', short_us: '', long_us: '', gap_us: '', bit_us: '' };
  for (const timing of TIMINGS) timings[timing] = value(head, timing);
  const rows = [...body.querySelectorAll('.described-field')];
  return {
    name: value(head, 'name'), on, modulation: value(head, 'modulation'), slicer: value(head, 'slicer'), timings,
    invert: ticked(head, 'invert'), preamble: value(head, 'preamble'), bits: value(head, 'bits'),
    check: value(head, 'check'), poly: value(head, 'poly'), init: value(head, 'init'),
    fields: rows.map((row) => ({ name: value(row, 'name'), first: value(row, 'first'), bits: value(row, 'bits'),
      signed: ticked(row, 'signed'), scale: value(row, 'scale'), offset: value(row, 'offset'),
      unit: value(row, 'unit'), role: value(row, 'role') })),
  };
}
