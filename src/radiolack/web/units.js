/*
 * The units that the decoders' results and their maps show
 * (docs/design/plugins.md, Where the units stand): each quantity's
 * choices, the interface's own, kept with its preferences, aviation's by
 * default; a field's value, in the unit that its key's end names, shown in
 * the unit chosen; the range rings' distances, at a step chosen or one
 * that follows the view; and the rings' colour, the interface's own too,
 * with the casing that keeps it apart from any background.
 */

/** @typedef {'nm' | 'km' | 'mi'} DistanceUnit */
/** @typedef {'ft' | 'm'} AltitudeUnit */
/** @typedef {'kt' | 'km_h' | 'mph'} SpeedUnit */
/** @typedef {'ft_min' | 'm_s'} VerticalRateUnit */
/** @typedef {'kpa' | 'bar' | 'psi'} PressureUnit */
/** @typedef {'distance' | 'altitude' | 'speed' | 'verticalRate' | 'pressure'} Quantity */
/**
 * @typedef {object} Units
 * @property {DistanceUnit} distance
 * @property {AltitudeUnit} altitude
 * @property {SpeedUnit} speed
 * @property {VerticalRateUnit} verticalRate
 * @property {PressureUnit} pressure
 */
/** @typedef {'auto' | 'none' | '10' | '25' | '50' | '100'} RingChoice */
/** @typedef {'blue' | 'white' | 'yellow' | 'orange' | 'red' | 'green' | 'black'} RingColourName */
/**
 * A ring colour as the map draws it: its red, green and blue, and whether
 * it is dark, which a light casing keeps apart from the backgrounds, the
 * others taking a dark one.
 * @typedef {{rgb: [number, number, number], dark: boolean}} RingColour
 */

/**
 * Each quantity's units: how each reads, its size in the SI unit, metres,
 * metres a second or pascals, and the decimals that a value converted to
 * it keeps, and those that a value under 10 keeps where that differs, a
 * current's or a drifting ship's speed (AIS) read to the tenth. The
 * pressure is a tyre's (the ISM sensors' tyres), a weather station's
 * staying in hPa.
 * @type {Record<Quantity, Record<string, {label: string, si: number, decimals: number, smallDecimals?: number}>>}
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
    kt: { label: 'kt', si: 1852 / 3600, decimals: 0, smallDecimals: 1 },
    km_h: { label: 'km/h', si: 1 / 3.6, decimals: 0, smallDecimals: 1 },
    mph: { label: 'mph', si: 0.44704, decimals: 0, smallDecimals: 1 },
  },
  verticalRate: {
    ft_min: { label: 'ft/min', si: 0.3048 / 60, decimals: 0 },
    m_s: { label: 'm/s', si: 1, decimals: 1 },
  },
  pressure: {
    kpa: { label: 'kPa', si: 1000, decimals: 0 },
    bar: { label: 'bar', si: 100000, decimals: 2 },
    psi: { label: 'psi', si: 6894.757293168361, decimals: 1 },
  },
};

/** @type {Units} */
export const DEFAULT_UNITS = Object.freeze({ distance: 'nm', altitude: 'ft', speed: 'kt', verticalRate: 'ft_min',
  pressure: 'kpa' });

/** @type {RingChoice[]} */
export const RING_CHOICES = ['auto', 'none', '10', '25', '50', '100'];
export const RING_COUNT = 5;

/**
 * The range rings' colours, in the Units part's order: the interface's
 * accent, Blue, first and by default.
 * @type {Record<RingColourName, string>}
 */
export const RING_COLOURS = {
  blue: '#59a7ff', white: '#f2f4f7', yellow: '#ffd84d', orange: '#ff9b42', red: '#ff5f57', green: '#3ccf9a',
  black: '#0a0c0f',
};
/** @type {RingColourName} */
export const DEFAULT_RING_COLOUR = 'blue';
// The casings: the map's halo, under a light colour, and its text's colour, under a dark one.
const DARK_CASING = [10, 12, 15];
const LIGHT_CASING = [215, 221, 229];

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
 * @param {{distance?: unknown, altitude?: unknown, speed?: unknown, verticalRate?: unknown, pressure?: unknown}} chosen
 * @returns {Units}
 */
export function checkedUnits(chosen) {
  const pick = (/** @type {Quantity} */ quantity) => {
    const unit = chosen[quantity];
    return typeof unit === 'string' && Object.hasOwn(UNIT_CHOICES[quantity], unit) ? unit : DEFAULT_UNITS[quantity];
  };
  return /** @type {Units} */ ({ distance: pick('distance'), altitude: pick('altitude'), speed: pick('speed'),
    verticalRate: pick('verticalRate'), pressure: pick('pressure') });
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
 * otherwise converted and rounded to the chosen unit's decimals, its
 * ``smallDecimals`` under 10.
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
  const decimals = Math.abs(converted) < 10 ? to.smallDecimals ?? to.decimals : to.decimals;
  const text = numberText(converted, decimals);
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

/**
 * WCAG's relative luminance of a colour.
 * @param {number[]} rgb  0 to 255 each
 */
function luminance(rgb) {
  const [r, g, b] = rgb.map((value) => {
    const c = value / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/**
 * WCAG's contrast ratio between two colours.
 * @param {number[]} a @param {number[]} b
 */
function contrast(a, b) {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
}

/**
 * The range rings' colour that ``name`` names, the default for any other
 * value: dark when the light casing sets it apart better than the dark one.
 * @param {unknown} name
 * @returns {RingColour}
 */
export function ringColour(name) {
  const hex = typeof name === 'string' && Object.hasOwn(RING_COLOURS, name)
    ? RING_COLOURS[/** @type {RingColourName} */ (name)] : RING_COLOURS[DEFAULT_RING_COLOUR];
  const rgb = /** @type {[number, number, number]} */ ([1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16)));
  return { rgb, dark: contrast(rgb, LIGHT_CASING) > contrast(rgb, DARK_CASING) };
}
