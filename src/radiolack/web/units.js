/*
 * The units that the decoders' results and their maps show
 * (docs/design/plugins.md, Where the units stand): each quantity's
 * choices, the interface's own, kept with its preferences, aviation's by
 * default; a field's value, in the unit that its key's end names, shown in
 * the unit chosen; and the range rings' distances, at a step chosen or
 * one that follows the view.
 */

/** @typedef {'nm' | 'km' | 'mi'} DistanceUnit */
/** @typedef {'ft' | 'm'} AltitudeUnit */
/** @typedef {'kt' | 'km_h' | 'mph'} SpeedUnit */
/** @typedef {'ft_min' | 'm_s'} VerticalRateUnit */
/** @typedef {'distance' | 'altitude' | 'speed' | 'verticalRate'} Quantity */
/**
 * @typedef {object} Units
 * @property {DistanceUnit} distance
 * @property {AltitudeUnit} altitude
 * @property {SpeedUnit} speed
 * @property {VerticalRateUnit} verticalRate
 */
/** @typedef {'auto' | 'none' | '10' | '25' | '50' | '100'} RingChoice */

/**
 * Each quantity's units: how each reads, its size in the SI unit, metres
 * or metres a second, and the decimals that a value converted to it keeps.
 * @type {Record<Quantity, Record<string, {label: string, si: number, decimals: number}>>}
 */
export const UNIT_CHOICES = {
  distance: {
    nm: { label: 'NM', si: 1852, decimals: 1 },
    km: { label: 'km', si: 1000, decimals: 1 },
    mi: { label: 'mi', si: 1609.344, decimals: 1 },
  },
  altitude: {
    ft: { label: 'ft', si: 0.3048, decimals: 0 },
    m: { label: 'm', si: 1, decimals: 0 },
  },
  speed: {
    kt: { label: 'kt', si: 1852 / 3600, decimals: 0 },
    km_h: { label: 'km/h', si: 1 / 3.6, decimals: 0 },
    mph: { label: 'mph', si: 0.44704, decimals: 0 },
  },
  verticalRate: {
    ft_min: { label: 'ft/min', si: 0.3048 / 60, decimals: 0 },
    m_s: { label: 'm/s', si: 1, decimals: 1 },
  },
};

/** @type {Units} */
export const DEFAULT_UNITS = Object.freeze({ distance: 'nm', altitude: 'ft', speed: 'kt', verticalRate: 'ft_min' });

/** @type {RingChoice[]} */
export const RING_CHOICES = ['auto', 'none', '10', '25', '50', '100'];
export const RING_COUNT = 5;

/**
 * The units of a field's key end, `_ft` or `_km_h` for instance, each a
 * unit's own name: the longest first, so that `_ft_min` reads before `_ft`.
 * @type {{end: string, quantity: Quantity, unit: string}[]}
 */
const FIELD_ENDS = /** @type {[Quantity, Record<string, unknown>][]} */ (Object.entries(UNIT_CHOICES))
  .flatMap(([quantity, units]) => Object.keys(units).map((unit) => ({ end: `_${unit}`, quantity, unit })))
  .sort((a, b) => b.end.length - a.end.length);

/**
 * The quantity that a field measures and its unit, from its key's end, and
 * the key without it; null for a key that names no unit to convert.
 * @param {string} key
 * @returns {{base: string, quantity: Quantity, unit: string} | null}
 */
export function fieldUnit(key) {
  for (const { end, quantity, unit } of FIELD_ENDS) {
    if (key.endsWith(end) && key.length > end.length) return { base: key.slice(0, -end.length), quantity, unit };
  }
  return null;
}

/**
 * The units that an interface's preferences choose, each a quantity's own
 * or else its default.
 * @param {{distance?: unknown, altitude?: unknown, speed?: unknown, verticalRate?: unknown}} chosen
 * @returns {Units}
 */
export function checkedUnits(chosen) {
  const pick = (/** @type {Quantity} */ quantity) => {
    const unit = chosen[quantity];
    return typeof unit === 'string' && Object.hasOwn(UNIT_CHOICES[quantity], unit) ? unit : DEFAULT_UNITS[quantity];
  };
  return /** @type {Units} */ ({ distance: pick('distance'), altitude: pick('altitude'), speed: pick('speed'),
    verticalRate: pick('verticalRate') });
}

/**
 * A number as the interface writes it, with at most ``decimals`` decimals.
 * @param {number} value
 * @param {number} decimals
 */
function numberText(value, decimals) {
  return value.toLocaleString('en-US', { maximumFractionDigits: decimals });
}

/**
 * A value of ``quantity`` in ``unit``, as text in the unit that ``units``
 * chooses, with that unit's label: as it is when the units are the same,
 * otherwise converted and rounded to the chosen unit's decimals.
 * @param {number} value
 * @param {Quantity} quantity
 * @param {string} unit
 * @param {Units} units
 * @returns {string}
 */
export function quantityText(value, quantity, unit, units) {
  const chosen = units[quantity];
  const to = UNIT_CHOICES[quantity][chosen];
  if (chosen === unit) {
    return `${Number.isInteger(value) ? value.toLocaleString('en-US') : String(value)} ${to.label}`;
  }
  const converted = value * UNIT_CHOICES[quantity][unit].si / to.si;
  // A rounded zero keeps no sign: "-0 m/s" would read oddly.
  const text = numberText(converted, to.decimals);
  return `${/^-0(\.0+)?$/.test(text) ? text.slice(1) : text} ${to.label}`;
}

/**
 * The largest of 0.1, 0.2, 0.5, 1, 2, 5, 10… up to ``most``, 0.1 at least.
 * @param {number} most
 */
function niceStep(most) {
  if (!(most > 0.1)) return 0.1;
  const power = 10 ** Math.floor(Math.log10(most));
  const digit = most / power;
  return Number(((digit >= 5 ? 5 : digit >= 2 ? 2 : 1) * power).toPrecision(1));
}

/**
 * How the range rings' choice reads, its step in ``unit``.
 * @param {RingChoice} choice
 * @param {DistanceUnit} unit
 * @returns {string}
 */
export function ringChoiceText(choice, unit) {
  if (choice === 'auto') return 'Automatic';
  if (choice === 'none') return 'None';
  return `Every ${choice} ${UNIT_CHOICES.distance[unit].label}`;
}

/**
 * The range rings around the antenna: ``RING_COUNT`` of them at the step
 * that ``choice`` gives, in ``unit``, or at the round step that spreads them
 * across ``radiusM`` metres, half the view's larger side, with ``auto``; none
 * with ``none``. Each with its distance in metres and its label.
 * @param {RingChoice} choice
 * @param {DistanceUnit} unit
 * @param {number} radiusM
 * @returns {{metres: number, text: string}[]}
 */
export function ringDistances(choice, unit, radiusM) {
  if (choice === 'none') return [];
  const { si, label } = UNIT_CHOICES.distance[unit];
  const step = choice === 'auto' ? niceStep(radiusM / si / RING_COUNT) : Number(choice);
  return Array.from({ length: RING_COUNT }, (_, index) => {
    const distance = Math.round(step * (index + 1) * 10) / 10;
    return { metres: distance * si, text: `${numberText(distance, 1)} ${label}` };
  });
}
