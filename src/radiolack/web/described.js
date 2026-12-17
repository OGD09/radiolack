// The ISM sensors' described protocols in the interface (docs/design/plugins.md,
// The described decoder, pull request 9b): the setting's JSON text read into
// descriptions, the card's form read back into one, and the text that a
// change sends. The engine (plugins/ism_described.py) checks every
// description again and refuses, saying why, what this module lets through:
// this module's checks are those that a form can tell at once.

/** The setting's key, ISM's `described`. */
export const DESCRIBED_KEY = 'described';
/** Descriptions at most, fields of one at most: the engine's LIMIT and FIELDS. */
export const LIMIT = 20;
export const FIELDS = 32;
/** The characters of a description's name at most: the engine's NAME_MAX. */
export const NAME_MAX = 32;
/**
 * The setting's text at most, in bytes once written in JSON as the command
 * that carries it: the engine's TEXT_LIMIT, which keeps that command within
 * a client's message. Beyond, the server would close the stream.
 */
export const TEXT_BYTES = 61440;

/** @typedef {'pwm' | 'ppm' | 'manchester' | 'nrz'} Slicer */
/** @typedef {'short_us' | 'long_us' | 'gap_us' | 'pulse_us' | 'bit_us'} Timing */

/**
 * One of a description's fields, as the engine keeps it.
 * @typedef {object} DescribedField
 * @property {string} name
 * @property {number} first  its first bit in the frame
 * @property {number} bits
 * @property {boolean} signed
 * @property {number} scale
 * @property {number} offset
 * @property {string} unit  one of UNITS' values
 * @property {string} role  one of ROLES' values
 */

/**
 * A description, as the engine keeps it; the timings of its slicer alone.
 * @typedef {object} Description
 * @property {string} name
 * @property {boolean} on
 * @property {'ook' | 'fsk'} modulation
 * @property {Slicer} slicer
 * @property {number} [short_us]
 * @property {number} [long_us]
 * @property {number} [gap_us]
 * @property {number} [pulse_us]
 * @property {number} [bit_us]
 * @property {boolean} invert
 * @property {string} preamble
 * @property {number} bits
 * @property {string} check  one of CHECKS' values
 * @property {number} [poly]
 * @property {number} [init]
 * @property {DescribedField[]} fields
 */

/**
 * A description as the card's form holds it: texts as typed, boxes as ticked.
 * @typedef {object} DescriptionForm
 * @property {string} name
 * @property {boolean} on
 * @property {string} modulation
 * @property {string} slicer
 * @property {Record<Timing, string>} timings
 * @property {boolean} invert
 * @property {string} preamble
 * @property {string} bits
 * @property {string} check
 * @property {string} poly
 * @property {string} init
 * @property {FieldForm[]} fields
 */

/**
 * @typedef {object} FieldForm
 * @property {string} name
 * @property {string} first
 * @property {string} bits
 * @property {boolean} signed
 * @property {string} scale
 * @property {string} offset
 * @property {string} unit
 * @property {string} role
 */

/** @type {[string, string][]} */
export const MODULATIONS = [['ook', 'OOK (on-off keying)'], ['fsk', 'FSK (two tones)']];
/** Each slicer, its name and the timings it takes, in the engine's order. */
export const SLICERS = /** @type {Record<Slicer, {name: string, timings: Timing[]}>} */ ({
  pwm: { name: 'PWM (pulse width)', timings: ['short_us', 'long_us', 'gap_us'] },
  ppm: { name: 'PPM (pulse position)', timings: ['pulse_us', 'short_us', 'long_us', 'gap_us'] },
  manchester: { name: 'Manchester', timings: ['bit_us'] },
  nrz: { name: 'NRZ', timings: ['bit_us'] },
});
/** What each timing is called in the form, for each slicer that takes it. */
export const TIMING_NAMES = /** @type {Record<Slicer, Partial<Record<Timing, string>>>} */ ({
  pwm: { short_us: 'Short pulse (µs)', long_us: 'Long pulse (µs)', gap_us: 'Gap that ends a row (µs)' },
  ppm: { pulse_us: 'Pulse (µs)', short_us: 'Short gap (µs)', long_us: 'Long gap (µs)',
    gap_us: 'Gap that ends a row (µs)' },
  manchester: { bit_us: 'Bit (µs)' },
  nrz: { bit_us: 'Bit (µs)' },
});
/** A new description's timings, a PWM sensor's. */
const NEW_TIMINGS = /** @type {Partial<Record<Timing, number>>} */ ({ short_us: 500, long_us: 1500, gap_us: 5000 });
/** @type {Timing[]} */
export const TIMINGS = ['pulse_us', 'short_us', 'long_us', 'gap_us', 'bit_us'];
/** @type {[string, string][]} */
export const CHECKS = [['none', 'None: the frame sent twice'], ['sum8', 'Sum of the bytes'],
  ['xor8', 'XOR of the bytes'], ['crc8', 'CRC-8'], ['crc16', 'CRC-16']];
/** Each check's bytes at the frame's end, as the engine's CHECKS. */
/** @type {Record<string, number>} */
export const CHECK_BYTES = { none: 0, sum8: 1, xor8: 1, crc8: 1, crc16: 2 };
/** The units that end a value's key, as the engine's UNITS, with their names. */
/** @type {[string, string][]} */
export const UNITS = [['', 'None'], ['c', '°C'], ['pct', '%'], ['hpa', 'hPa'], ['kpa', 'kPa'], ['bar', 'bar'],
  ['psi', 'psi'], ['mm', 'mm'], ['km_h', 'km/h'], ['deg', '°'], ['m', 'm'], ['s', 's'], ['w', 'W'], ['kwh', 'kWh'],
  ['m3', 'm³'], ['db', 'dB']];
/** @type {[string, string][]} */
export const ROLES = [['value', 'Value'], ['id', 'Identifier'], ['channel', 'Channel'], ['latitude', 'Latitude'],
  ['longitude', 'Longitude']];

/**
 * The descriptions of the setting's text; none for a text that is not a
 * list, and a description that is not an object left out.
 * @param {unknown} text
 * @returns {Description[]}
 */
export function readDescriptions(text) {
  if (typeof text !== 'string') return [];
  let value;
  try {
    value = JSON.parse(text);
  } catch {
    return [];
  }
  if (!Array.isArray(value)) return [];
  return value.filter((each) => each && typeof each === 'object' && typeof each.name === 'string'
    && Array.isArray(each.fields));
}

/**
 * The form of a description, or of a new one: a PWM sensor of 40 bits
 * with its identifier first, its box ticked.
 * @param {Description | null} description
 * @returns {DescriptionForm}
 */
export function formOf(description) {
  const d = description;
  /** @type {Record<Timing, string>} */
  const timings = { pulse_us: '', short_us: '', long_us: '', gap_us: '', bit_us: '' };
  for (const timing of TIMINGS) {
    const value = d ? d[timing] : NEW_TIMINGS[timing];
    if (typeof value === 'number') timings[timing] = String(value);
  }
  return {
    name: d?.name ?? '', on: d?.on ?? true, modulation: d?.modulation ?? 'ook', slicer: d?.slicer ?? 'pwm', timings,
    invert: d?.invert ?? false, preamble: d?.preamble ?? '', bits: String(d?.bits ?? 40), check: d?.check ?? 'none',
    poly: typeof d?.poly === 'number' ? hex(d.poly) : '', init: typeof d?.init === 'number' ? hex(d.init) : '',
    fields: d ? d.fields.map(fieldFormOf) : [blankField(0)],
  };
}

/**
 * @param {DescribedField} field
 * @returns {FieldForm}
 */
function fieldFormOf(field) {
  return { name: field.name, first: String(field.first), bits: String(field.bits), signed: field.signed === true,
    scale: String(field.scale), offset: String(field.offset), unit: field.unit, role: field.role };
}

/**
 * A new field's row: after the others, 8 bits.
 * @param {number} first
 * @returns {FieldForm}
 */
export function blankField(first) {
  return { name: first ? '' : 'sensor', first: String(first), bits: '8', signed: false, scale: '1', offset: '0',
    unit: '', role: first ? 'value' : 'id' };
}

/**
 * The bit after a form's fields, where a new one starts.
 * @param {FieldForm[]} fields
 */
export function nextBit(fields) {
  return fields.reduce((end, field) => {
    const first = Number(field.first);
    const bits = Number(field.bits);
    return Number.isInteger(first) && Number.isInteger(bits) ? Math.max(end, first + bits) : end;
  }, 0);
}

/** @param {number} value */
function hex(value) {
  return `0x${value.toString(16).toUpperCase().padStart(2, '0')}`;
}

/**
 * The description of a form, or why it is not one; ``names`` are the
 * other descriptions' names, which it may not take.
 * @param {DescriptionForm} form
 * @param {string[]} names
 * @returns {{value: Description} | {error: string}}
 */
export function described(form, names) {
  const name = form.name.trim();
  if (!name) return { error: 'Name: give the sensors\' model' };
  if (name.length > NAME_MAX) return { error: `Name: ${NAME_MAX} characters at most` };
  if (!/^[A-Za-z0-9][A-Za-z0-9 ._-]*$/.test(name)) {
    return { error: 'Name: letters, digits, spaces, dots, dashes or underscores, a letter or digit first' };
  }
  if (names.some((other) => other.toLowerCase() === name.toLowerCase())) {
    return { error: `Name: another described protocol is called ${name}` };
  }
  if (form.modulation !== 'ook' && form.modulation !== 'fsk') return { error: 'Modulation: OOK or FSK' };
  if (!Object.hasOwn(SLICERS, form.slicer)) return { error: 'Slicer: one of its choices' };
  const slicer = /** @type {Slicer} */ (form.slicer);
  /** @type {Description} */
  const result = { name, on: form.on, modulation: form.modulation, slicer, invert: form.invert, preamble: '', bits: 0,
    check: form.check, fields: [] };
  for (const timing of SLICERS[slicer].timings) {
    const value = number(form.timings[timing]);
    if (value === null || value <= 0) return { error: `${TIMING_NAMES[slicer][timing]}: a number of microseconds` };
    result[timing] = value;
  }
  const preamble = form.preamble.replace(/\s+/g, '');
  if (/[^01]/.test(preamble)) return { error: 'Preamble: bits, 0 and 1' };
  result.preamble = preamble;
  const bits = whole(form.bits);
  if (bits === null || bits < 1) return { error: 'Frame: a number of bits' };
  result.bits = bits;
  if (!CHECKS.some(([value]) => value === form.check)) return { error: 'Check: one of its choices' };
  // A frame of its check alone would read nothing.
  if (bits <= 8 * CHECK_BYTES[form.check]) return { error: 'Frame: a byte at least before its check' };
  if (form.check === 'crc8' || form.check === 'crc16') {
    const poly = whole(form.poly);
    if (poly === null || poly < 1) return { error: 'Polynomial: a whole number, such as 0x31' };
    const init = form.init.trim() === '' ? 0 : whole(form.init);
    if (init === null || init < 0) return { error: 'Initial value: a whole number, such as 0x00' };
    result.poly = poly;
    result.init = init;
  }
  if (!form.fields.length) return { error: 'Fields: one at least' };
  if (form.fields.length > FIELDS) return { error: `Fields: ${FIELDS} at most` };
  for (const [index, field] of form.fields.entries()) {
    const checked = describedField(field, index + 1, bits);
    if ('error' in checked) return checked;
    result.fields.push(checked.value);
  }
  return { value: result };
}

/**
 * @param {FieldForm} field
 * @param {number} row  its number, from 1
 * @param {number} frameBits
 * @returns {{value: DescribedField} | {error: string}}
 */
function describedField(field, row, frameBits) {
  const where = `Field ${row}`;
  const name = field.name.trim();
  if (!/^[a-z][a-z0-9_]{0,23}$/.test(name)) {
    return { error: `${where}: a name of lower-case letters, digits or underscores, a letter first` };
  }
  const first = whole(field.first);
  const bits = whole(field.bits);
  if (first === null || first < 0) return { error: `${where}: its first bit, from 0` };
  if (bits === null || bits < 1 || bits > 64) return { error: `${where}: from 1 to 64 bits` };
  if (first + bits > frameBits) return { error: `${where}: its bits lie beyond the frame's ${frameBits}` };
  const scale = number(field.scale);
  const offset = number(field.offset);
  if (scale === null || scale === 0) return { error: `${where}: a scale, not 0` };
  if (offset === null) return { error: `${where}: an offset` };
  if (!ROLES.some(([value]) => value === field.role)) return { error: `${where}: a role among its choices` };
  if (!UNITS.some(([value]) => value === field.unit)) return { error: `${where}: a unit among its choices` };
  return { value: { name, first, bits, signed: field.signed, scale, offset,
    unit: field.role === 'value' ? field.unit : '', role: field.role } };
}

/**
 * A number typed, or null.
 * @param {string} text
 * @returns {number | null}
 */
function number(text) {
  const trimmed = text.trim();
  const value = trimmed === '' ? NaN : Number(trimmed);
  return Number.isFinite(value) ? value : null;
}

/**
 * A whole number typed, in decimal or in hexadecimal after 0x, or null.
 * @param {string} text
 * @returns {number | null}
 */
function whole(text) {
  const trimmed = text.trim();
  if (!/^(0x[0-9a-f]+|\d+)$/i.test(trimmed)) return null;
  const value = Number(trimmed);
  return Number.isSafeInteger(value) ? value : null;
}

/**
 * The setting's text with ``description`` in the place of the one named
 * ``replacing``, or after the others; with none of that name, removed.
 * @param {Description[]} list
 * @param {Description | null} description
 * @param {string | null} replacing
 * @returns {string}
 */
export function changedText(list, description, replacing) {
  const index = replacing === null ? -1 : list.findIndex((each) => each.name === replacing);
  const result = list.slice();
  if (index < 0) {
    if (description) result.push(description);
  } else if (description) result.splice(index, 1, description);
  else result.splice(index, 1);
  return JSON.stringify(result);
}

/**
 * Why the setting's text cannot be sent, or null when it can: beyond
 * `TEXT_BYTES`, as the command carries it.
 * @param {string} text
 * @returns {string | null}
 */
export function tooLong(text) {
  return new TextEncoder().encode(JSON.stringify(text)).length > TEXT_BYTES
    ? 'Too long to send: remove a protocol or some of its fields' : null;
}

/**
 * The setting's text with the box of the description named ``name``
 * ticked or not.
 * @param {Description[]} list
 * @param {string} name
 * @param {boolean} on
 * @returns {string}
 */
export function tickedText(list, name, on) {
  return JSON.stringify(list.map((each) => (each.name === name ? { ...each, on } : each)));
}

/**
 * Whether two descriptions are the same, as the engine would keep them.
 * @param {Description} a
 * @param {Description} b
 */
export function sameDescription(a, b) {
  return JSON.stringify(canonical(a)) === JSON.stringify(canonical(b));
}

/**
 * @param {unknown} value
 * @returns {unknown}
 */
function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort()
      .map((key) => [key, canonical(/** @type {Record<string, unknown>} */ (value)[key])]));
  }
  return value;
}

/**
 * The line under a description's box: its modulation, slicer and frame.
 * @param {Description} description
 */
export function summary(description) {
  const slicer = SLICERS[description.slicer]?.name.split(' ')[0] ?? description.slicer;
  const check = CHECKS.find(([value]) => value === description.check)?.[1].split(':')[0] ?? description.check;
  return `${description.modulation.toUpperCase()}, ${slicer}, ${description.bits} bits, check: ${check}`;
}
