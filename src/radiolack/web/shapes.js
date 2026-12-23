/*
 * The shapes that the maps draw their entities with (docs/design/plugins.md,
 * Where the aircraft's shapes stand): Radiolack's own drawings, as SVG
 * paths in a box from -12 to 12 pixels, its nose up, filled and outlined
 * with a halo. A plugin names an entity's shape in its `shape` field, such
 * as ADS-B's emitter categories and APRS's families of symbols (The map's
 * stations); an entity without one, or with a shape unknown here, is drawn
 * with `DEFAULT_SHAPE`. A shape that `turns` is
 * rotated to the entity's direction, and drawn as a dot without one; the
 * others stand upright. A plugin may also name an entity's colour in its
 * `colour` field among `COLOURS`, AIS's types of vessel (plugins.md, AIS's
 * map) and FT8 and WSPR's bands (Where FT8 and WSPR stands), each at least 3:1 against the halo over any background, never the
 * only sign of a type, which the shape and the table give too; an entity
 * without one, or with one unknown here, takes `DEFAULT_COLOUR`.
 */

import { SCREEN } from './palette.js';

/**
 * @typedef {object} Shape
 * @property {string} path    SVG path data, every part clockwise so that they join when filled
 * @property {boolean} turns  rotated to the direction
 * @property {number} scale   of the drawing, for sizes that share a path
 */

/**
 * A bar from one point to another, ``width`` wide, as a clockwise
 * polygon's path.
 * @param {number} x1 @param {number} y1 @param {number} x2 @param {number} y2 @param {number} width
 */
function bar(x1, y1, x2, y2, width) {
  const length = Math.hypot(x2 - x1, y2 - y1);
  const nx = (-(y2 - y1) / length) * width / 2;
  const ny = ((x2 - x1) / length) * width / 2;
  const points = [[x1 - nx, y1 - ny], [x2 - nx, y2 - ny], [x2 + nx, y2 + ny], [x1 + nx, y1 + ny]];
  return `M${points.map(([x, y]) => `${round(x)} ${round(y)}`).join(' L')} Z`;
}

/**
 * A circle's path, clockwise.
 * @param {number} cx @param {number} cy @param {number} r
 */
function circle(cx, cy, r) {
  return `M${round(cx)} ${round(cy - r)} A${r} ${r} 0 0 1 ${round(cx)} ${round(cy + r)} `
    + `A${r} ${r} 0 0 1 ${round(cx)} ${round(cy - r)} Z`;
}

/** @param {number} value */
function round(value) {
  return Math.round(value * 100) / 100;
}

// A lattice mast with its antenna on top: APRS's digipeaters and AIS's base stations.
const MAST = [bar(0, -7, -5, 8, 1.6), bar(5, 8, 0, -7, 1.6), bar(-3.2, 3, 3.2, 3, 1.4), circle(0, -8, 2.2)].join(' ');
// A small hull: a pointed bow, a square stern.
const HULL = 'M0 -9 L3 -5 L4 0 L4 7 L-4 7 L-4 0 L-3 -5 Z';

// A swept-wing jet, which three sizes share.
const JET = 'M0 -10 L1.5 -7.5 L1.5 -2.5 L10 3 L10 4.5 L1.5 1.5 L1.2 6.5 L4 8.5 L4 9.5 L0 8.6 L-4 9.5 L-4 8.5 '
  + 'L-1.2 6.5 L-1.5 1.5 L-10 4.5 L-10 3 L-1.5 -2.5 L-1.5 -7.5 Z';

/** @type {Record<string, Shape>} */
export const SHAPES = {
  // The arrow of an entity whose kind is unknown.
  arrow: { path: 'M0 -8 L5.5 6 L0 3 L-5.5 6 Z', turns: true, scale: 1 },
  // A light aircraft: a straight wing, a small tail.
  light: { path: 'M0 -8 L1.1 -6.5 L1.1 -3.5 L9 -3 L9 -1 L1.1 -0.5 L0.8 5 L3.5 6 L3.5 7.6 L0 7.2 L-3.5 7.6 '
    + 'L-3.5 6 L-0.8 5 L-1.1 -0.5 L-9 -1 L-9 -3 L-1.1 -3.5 L-1.1 -6.5 Z', turns: true, scale: 0.85 },
  small: { path: JET, turns: true, scale: 0.75 },
  large: { path: JET, turns: true, scale: 0.95 },
  heavy: { path: JET, turns: true, scale: 1.2 },
  // A fast jet: a delta wing.
  fast: { path: 'M0 -10 L1.8 -4 L8 6 L8 8 L1.8 6.2 L0 8.5 L-1.8 6.2 L-8 8 L-8 6 L-1.8 -4 Z', turns: true, scale: 0.85 },
  // A helicopter seen from above: its rotor's blades across its body and tail.
  rotorcraft: { path: [
    'M0 -6 A3 4.5 0 0 1 0 3 A3 4.5 0 0 1 0 -6 Z', bar(0, 2, 0, 9, 1.4), bar(-2.6, 8.6, 2.6, 8.6, 1.4),
    bar(-6.4, -7.9, 6.4, 4.9, 1.2), bar(6.4, -7.9, -6.4, 4.9, 1.2),
  ].join(' '), turns: true, scale: 0.9 },
  // A glider: long, thin wings.
  glider: { path: 'M0 -6 L0.8 -4 L0.8 -2 L11 -1.5 L11 -0.4 L0.8 0 L0.6 6 L3 7 L3 8 L0 7.6 L-3 8 L-3 7 L-0.6 6 '
    + 'L-0.8 0 L-11 -0.4 L-11 -1.5 L-0.8 -2 L-0.8 -4 Z', turns: true, scale: 0.9 },
  // A balloon: its envelope, its neck and its basket.
  balloon: { path: [circle(0, -3, 6), 'M-3.2 1.5 L3.2 1.5 L1.2 5 L-1.2 5 Z', 'M-1.6 6 L1.6 6 L1.6 8.6 L-1.6 8.6 Z']
    .join(' '), turns: false, scale: 0.85 },
  // A parachutist: the canopy, its lines and the person under it.
  parachutist: { path: ['M-8 -2 A8 7 0 0 1 8 -2 Z', bar(-7, -2, -1, 5, 0.9), bar(1, 5, 7, -2, 0.9), circle(0, 6.5, 2)]
    .join(' '), turns: false, scale: 0.85 },
  // A drone: four rotors on a cross.
  drone: { path: [bar(-5.5, -5.5, 5.5, 5.5, 1.4), bar(5.5, -5.5, -5.5, 5.5, 1.4), circle(-5.5, -5.5, 2.8),
    circle(5.5, -5.5, 2.8), circle(5.5, 5.5, 2.8), circle(-5.5, 5.5, 2.8)].join(' '), turns: false, scale: 0.85 },
  // A space vehicle: a rocket.
  space: { path: 'M0 -10 L3 -4 L3 5 L5.5 9 L-5.5 9 L-3 5 L-3 -4 Z', turns: true, scale: 0.85 },
  // A vehicle on the surface.
  vehicle: { path: 'M-3.5 -7 L3.5 -7 L3.5 7 L-3.5 7 Z', turns: true, scale: 0.8 },
  // An obstacle: a warning triangle.
  obstacle: { path: 'M0 -8 L8 6 L-8 6 Z', turns: false, scale: 0.8 },
  // APRS's families of symbols. A house: its roof and walls.
  house: { path: 'M0 -8 L8 -1 L6 -1 L6 7 L-6 7 L-6 -1 L-8 -1 Z', turns: false, scale: 0.8 },
  // A weather station: a cloud.
  weather: { path: [circle(-3.5, 1, 4), circle(3.5, 1, 4), circle(0, -2.5, 4.5), 'M-3.5 1 L3.5 1 L3.5 5 L-3.5 5 Z']
    .join(' '), turns: false, scale: 0.85 },
  // A digipeater or a gateway: a lattice mast with its antenna on top.
  digipeater: { path: MAST, turns: false, scale: 0.85 },
  // A boat seen from above: a pointed bow, a square stern.
  boat: { path: HULL, turns: true, scale: 0.85 },
  // AIS's vessels, seen from above, their bow up (plugins.md, AIS's map). A cargo ship: a long, pointed hull.
  ship: { path: 'M0 -11 L3 -7 L3 10 L-3 10 L-3 -7 Z', turns: true, scale: 1 },
  // A tanker: a long hull, its bow rounded, told from a cargo ship without its colour.
  tanker: { path: 'M-3 -7 A3 3 0 0 1 3 -7 L3 10 L-3 10 Z', turns: true, scale: 1 },
  // A passenger ship: a long, wide hull, its bow blunter.
  passenger: { path: 'M0 -10 L3.5 -7 L4 -3 L4 10 L-4 10 L-4 -3 L-3.5 -7 Z', turns: true, scale: 1 },
  // A fishing vessel: a short hull with its outriggers across.
  fishing: { path: ['M0 -7 L3 -3 L3 6 L-3 6 L-3 -3 Z', bar(-8, 1, 8, 1, 1.2)].join(' '), turns: true, scale: 0.85 },
  // A pleasure craft: the small hull, smaller.
  pleasure: { path: HULL, turns: true, scale: 0.7 },
  // A sailing vessel: a narrow hull and its boom.
  sailing: { path: ['M0 -9 L2.5 -4 L2.5 7 L-2.5 7 L-2.5 -4 Z', bar(0, -2, 5, 6, 1.2)].join(' '), turns: true,
    scale: 0.8 },
  // A tug, a pilot or a service vessel: a short, wide hull.
  tug: { path: 'M0 -7 L4.5 -3 L4.5 7 L-4.5 7 L-4.5 -3 Z', turns: true, scale: 0.8 },
  // A high-speed craft: a slender hull, its bow long and sharp.
  'high-speed': { path: 'M0 -11 L2.5 -1 L2.5 9 L-2.5 9 L-2.5 -1 Z', turns: true, scale: 0.9 },
  // A vessel of no known type: the small hull.
  vessel: { path: HULL, turns: true, scale: 0.85 },
  // An aid to navigation: a diamond.
  aton: { path: 'M0 -7 L7 0 L0 7 L-7 0 Z', turns: false, scale: 0.8 },
  // A base station: the lattice mast.
  tower: { path: MAST, turns: false, scale: 0.85 },
  // A traffic signal station: a signal's head on its post.
  signal: { path: ['M-3.5 -9 L3.5 -9 L3.5 2 L-3.5 2 Z', bar(0, 2, 0, 9, 1.6), bar(-4, 9, 4, 9, 1.4)].join(' '),
    turns: false, scale: 0.85 },
  // A person: a head over a body.
  person: { path: [circle(0, -6, 2.6), 'M-4 -2 L4 -2 L3 8 L-3 8 Z'].join(' '), turns: false, scale: 0.8 },
  // An emergency: a cross.
  emergency: { path: 'M-2.2 -8 L2.2 -8 L2.2 -2.2 L8 -2.2 L8 2.2 L2.2 2.2 L2.2 8 L-2.2 8 L-2.2 2.2 L-8 2.2 L-8 -2.2 '
    + 'L-2.2 -2.2 Z', turns: false, scale: 0.8 },
  // Any other station: a point, FT8's stations among them.
  point: { path: circle(0, 0, 4), turns: false, scale: 1 },
  // A WSPR beacon: a small diamond, beside FT8's points.
  diamond: { path: 'M0 -5.5 L5.5 0 L0 5.5 L-5.5 0 Z', turns: false, scale: 1 },
  // An FT4 station, or a Meshtastic node: a small square, beside FT8's points and WSPR's diamonds.
  square: { path: 'M-4.5 -4.5 L4.5 -4.5 L4.5 4.5 L-4.5 4.5 Z', turns: false, scale: 1 },
};

export const DEFAULT_SHAPE = 'arrow';

/**
 * The colours that an entity's `colour` field names, on the dark halo
 * that outlines every shape: AIS's types of vessel, FT8 and WSPR's
 * bands and LoRa's formats. Blue is left to the
 * selection (mapview.js).
 * @type {Record<string, string>}
 */
export const COLOURS = {
  default: SCREEN.text,      // the screens' text, as every entity was drawn before the colours
  cargo: '#5fd38d',
  tanker: '#ff7a7a',
  passenger: '#c9a2ff',
  fishing: '#ffa94d',
  pleasure: '#ff8fd0',
  'high-speed': '#f2d64b',
  service: '#4fd6d6',
  // FT8 and WSPR's bands (ft8plugin.band_colour), from the lowest to the highest, neighbours apart.
  'band-160m': '#f28ab0',
  'band-80m': '#ee8279',
  'band-60m': '#ffa94d',
  'band-40m': '#e0a94e',
  'band-30m': '#f2d64b',
  'band-20m': '#b5d65a',
  'band-17m': '#6dbb86',
  'band-15m': '#4fd6b0',
  'band-12m': '#4fd6d6',
  'band-10m': '#c9a2ff',
  'band-6m': '#e29cff',
  'band-4m': '#d7c3a0',
  'band-2m': '#ffc9a8',
  'band-1_25m': '#bfe3a0',
  'band-70cm': '#e6e6a0',
  // LoRa's formats (lora.GROUPS), whose legend loratab.js gives.
  lora_aprs: '#6dbb86',
  meshtastic: '#e0a94e',
};

export const DEFAULT_COLOUR = 'default';

/**
 * The shape that an entity's `shape` field names, or the default one.
 * @param {unknown} name
 * @returns {Shape}
 */
export function shapeOf(name) {
  return typeof name === 'string' && Object.hasOwn(SHAPES, name) ? SHAPES[name] : SHAPES[DEFAULT_SHAPE];
}

/**
 * The colour that an entity's `colour` field names, or the default one.
 * @param {unknown} name
 * @returns {string}
 */
export function colourOf(name) {
  return typeof name === 'string' && Object.hasOwn(COLOURS, name) ? COLOURS[name] : COLOURS[DEFAULT_COLOUR];
}
