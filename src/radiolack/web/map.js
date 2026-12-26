/*
 * The offline map's geometry and data (docs/design/plugins.md, The map),
 * apart from the page so that the tests run it in Node: Web Mercator, the
 * lines file that tools/build_map.py writes from Natural Earth, the antenna's
 * position typed in Map settings, the range rings and the scale, in the
 * distance unit chosen (units.js), which places get
 * a label at each zoom, the aircraft's short tracks, which aircraft lie
 * under a press, the view during a pinch and the double tap, the glides of
 * the zoom, the recentring and the arrow keys, a finger's flick
 * (docs/design/map-settings.md, The buttons), the online tiles that a
 * view shows, and an image laid on the map by its mesh, a Meteor-M pass
 * (docs/design/plugins.md, Meteor-M's pull request 6). mapview.js draws
 * the map from these.
 */

import { UNIT_CHOICES } from './units.js';

/** @typedef {import('./stream.js').AntennaPosition} AntennaPosition */
/** @typedef {import('./units.js').DistanceUnit} DistanceUnit */
/** @typedef {import('./stream.js').ImageMesh} ImageMesh */

export const TILE_PX = 256;             // the world's width in pixels at zoom 0
export const MIN_ZOOM = 2;
export const MAX_ZOOM = 14;
export const TILES_MAX_ZOOM = 17;       // the deepest view, and tiles, over an online background
export const COARSE_BELOW_DEG = 30;     // tools/build_map.py: the coarse lines beyond this span of longitude
export const TRACK_S = 120;             // an aircraft's track: its positions of the latest two minutes, by default
export const TRACK_POINTS = 120;        // in so long a track, as many more in a longer one
export const CHOICES_MAX = 6;           // the aircraft that a tap's list offers, the nearest first
export const DOUBLE_TAP_MS = 300;
export const DOUBLE_TAP_PX = 30;
const EARTH_M = 6378137;                // Web Mercator's sphere
const MAX_LATITUDE = 85.05112878;

export const KIND_COAST = 0;
export const KIND_BORDER = 1;

/**
 * Where a position lies on the world of Web Mercator, from 0 to 1 eastwards
 * and southwards.
 * @param {number} latitude
 * @param {number} longitude
 * @returns {{x: number, y: number}}
 */
export function project(latitude, longitude) {
  const lat = Math.max(-MAX_LATITUDE, Math.min(MAX_LATITUDE, latitude)) * Math.PI / 180;
  return { x: (longitude + 180) / 360, y: (1 - Math.log(Math.tan(lat) + 1 / Math.cos(lat)) / Math.PI) / 2 };
}

/**
 * The position at a point of the world, the other way round.
 * @param {number} x
 * @param {number} y
 * @returns {{latitude: number, longitude: number}}
 */
export function unproject(x, y) {
  const n = Math.PI * (1 - 2 * y);
  return { latitude: Math.atan(Math.sinh(n)) * 180 / Math.PI, longitude: x * 360 - 180 };
}

/**
 * The metres that one pixel spans at ``latitude`` and ``zoom``.
 * @param {number} latitude
 * @param {number} zoom
 */
export function metresPerPixel(latitude, zoom) {
  return 2 * Math.PI * EARTH_M * Math.cos(latitude * Math.PI / 180) / (TILE_PX * 2 ** zoom);
}

/**
 * One layer of lines: each line's points as world coordinates, x then y,
 * one after the other, and its bounding box.
 * @typedef {object} MapLayer
 * @property {number} kind     KIND_COAST or KIND_BORDER
 * @property {boolean} coarse  drawn beyond COARSE_BELOW_DEG of longitude
 * @property {Float64Array[]} lines
 * @property {Float64Array} boxes  each line's smallest x, smallest y, largest x, largest y
 */

/**
 * Read the lines file (tools/build_map.py's docstring gives its layout).
 * Throws an Error for a file of another kind or cut short.
 * @param {ArrayBuffer} buffer
 * @returns {MapLayer[]}
 */
export function decodeLines(buffer) {
  const bytes = new Uint8Array(buffer);
  const magic = 'RLMAPLN1';
  if (bytes.length < 10 || String.fromCharCode(...bytes.subarray(0, 8)) !== magic) {
    throw new Error('not a map lines file');
  }
  const view = new DataView(buffer);
  let at = 8;
  const count = view.getUint16(at, true);
  at += 2;
  const varint = () => {
    let value = 0;
    let scale = 1;
    for (;;) {
      if (at >= bytes.length) throw new Error('the map lines file is cut short');
      const byte = bytes[at++];
      value += (byte & 0x7f) * scale;
      if (byte < 0x80) return value;
      scale *= 128;
      if (scale > 2 ** 49) throw new Error('a varint is too long');
    }
  };
  const zigzag = () => {
    const value = varint();
    return value % 2 ? -(value + 1) / 2 : value / 2;
  };
  /** @type {MapLayer[]} */
  const layers = [];
  for (let layer = 0; layer < count; layer++) {
    if (at + 6 > bytes.length) throw new Error('the map lines file is cut short');
    const kind = bytes[at];
    const coarse = bytes[at + 1] === 1;
    const lineCount = view.getUint32(at + 2, true);
    at += 6;
    const lines = [];
    const boxes = new Float64Array(lineCount * 4);
    for (let index = 0; index < lineCount; index++) {
      const points = varint();
      const line = new Float64Array(points * 2);
      let lon = 0;
      let lat = 0;
      let minX = Infinity; let minY = Infinity; let maxX = -Infinity; let maxY = -Infinity;
      for (let point = 0; point < points; point++) {
        lon += zigzag();
        lat += zigzag();
        const { x, y } = project(lat * 1e-4, lon * 1e-4);
        line[point * 2] = x;
        line[point * 2 + 1] = y;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
      lines.push(line);
      boxes.set([minX, minY, maxX, maxY], index * 4);
    }
    layers.push({ kind, coarse, lines, boxes });
  }
  return layers;
}

/**
 * A place or an airport on the map, its world coordinates computed once.
 * @typedef {object} MapPlace
 * @property {string} name
 * @property {number} x
 * @property {number} y
 * @property {number} rank     a place's Natural Earth scalerank, 0 the largest; -1 for an airport
 * @property {string} [code]   an airport's
 * @property {string} [kind]   an airport's: major, mid, small, military…
 */

/**
 * Read the places file: its places then its airports, leaving out
 * malformed entries.
 * @param {any} document
 * @returns {{places: MapPlace[], airports: MapPlace[], source: string}}
 */
export function decodePlaces(document) {
  /** @type {MapPlace[]} */
  const places = [];
  /** @type {MapPlace[]} */
  const airports = [];
  const valid = (/** @type {unknown} */ lat, /** @type {unknown} */ lon) => typeof lat === 'number'
    && typeof lon === 'number' && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
  for (const entry of Array.isArray(document?.places) ? document.places : []) {
    if (!Array.isArray(entry)) continue;
    const [name, lat, lon, rank] = entry;
    if (typeof name !== 'string' || !valid(lat, lon) || typeof rank !== 'number') continue;
    places.push({ name, ...project(lat, lon), rank });
  }
  for (const entry of Array.isArray(document?.airports) ? document.airports : []) {
    if (!Array.isArray(entry)) continue;
    const [code, name, lat, lon, kind] = entry;
    if (typeof code !== 'string' || typeof name !== 'string' || !valid(lat, lon)) continue;
    airports.push({ name, code, kind: typeof kind === 'string' ? kind : '', ...project(lat, lon), rank: -1 });
  }
  return { places, airports, source: typeof document?.source === 'string' ? document.source : '' };
}

/**
 * The largest place rank labelled at ``zoom``: the capitals and largest
 * cities zoomed out, every place once the view spans a region.
 * @param {number} zoom
 */
export function placeRankAt(zoom) {
  return Math.max(0, Math.min(10, Math.floor(zoom * 1.25 - 3)));
}

/**
 * Whether an airport of ``kind`` is drawn at ``zoom``: the major ones from
 * zoom 6, the others from zoom 8.
 * @param {string} kind
 * @param {number} zoom
 */
export function airportShownAt(kind, zoom) {
  return zoom >= (kind.includes('major') ? 6 : 8);
}

/**
 * Read a number of degrees typed by hand: a decimal number, its comma read
 * as a point when it holds no point, with an optional N, S, E or W after it
 * (S and W negative) instead of a sign, and the axis that its letter names,
 * null without one. NaN for anything else.
 * @param {string} text
 * @returns {{degrees: number, axis: 'latitude' | 'longitude' | null}}
 */
function readDegrees(text) {
  let value = text.trim().replace(/\s+/g, '').replace(/°/g, '').toUpperCase();
  let sign = 1;
  /** @type {'latitude' | 'longitude' | null} */
  let axis = null;
  const hemisphere = value.match(/[NSEW]$/);
  if (hemisphere) {
    if (hemisphere[0] === 'S' || hemisphere[0] === 'W') sign = -1;
    axis = hemisphere[0] === 'N' || hemisphere[0] === 'S' ? 'latitude' : 'longitude';
    value = value.slice(0, -1);
    if (/^[+-]/.test(value)) return { degrees: NaN, axis };      // "-30 W": a sign and a hemisphere
  }
  if (!value.includes('.')) value = value.replace(',', '.');
  if (!/^[+-]?(\d+\.?\d*|\.\d+)$/.test(value)) return { degrees: NaN, axis };
  return { degrees: sign * Number(value), axis };
}

/**
 * Read a number of degrees typed by hand (readDegrees), NaN for anything
 * else, or, for an ``axis``, with the other axis's letters: E or W in a
 * latitude, N or S in a longitude.
 * @param {string} text
 * @param {'latitude' | 'longitude'} [axis]
 * @returns {number}
 */
export function parseDegrees(text, axis) {
  const read = readDegrees(text);
  return axis && read.axis && read.axis !== axis ? NaN : read.degrees;
}

/**
 * The position that Map settings' two fields give, or why none.
 * @param {string} latitudeText
 * @param {string} longitudeText
 * @returns {{position: AntennaPosition | null, error: string}}
 *   null without error when both fields are empty
 */
export function readPosition(latitudeText, longitudeText) {
  if (!latitudeText.trim() && !longitudeText.trim()) return { position: null, error: '' };
  const { degrees: latitude, axis: latitudeAxis } = readDegrees(latitudeText);
  const { degrees: longitude, axis: longitudeAxis } = readDegrees(longitudeText);
  if (latitudeAxis === 'longitude') return { position: null, error: 'The latitude takes N or S, not E or W.' };
  if (longitudeAxis === 'latitude') return { position: null, error: 'The longitude takes E or W, not N or S.' };
  if (!Number.isFinite(latitude) || Math.abs(latitude) > 90) {
    return { position: null, error: 'The latitude is a number of degrees from -90 to 90.' };
  }
  if (!Number.isFinite(longitude) || Math.abs(longitude) > 180) {
    return { position: null, error: 'The longitude is a number of degrees from -180 to 180.' };
  }
  return { position: { latitude: Math.round(latitude * 1e5) / 1e5, longitude: Math.round(longitude * 1e5) / 1e5 },
    error: '' };
}

/**
 * A pasted "latitude, longitude" (or the two separated by a space or a
 * semicolon), split in two, latitude first: a pair whose letters put the
 * longitude first, "7.26E, 43.70N", comes back in that order; null for a
 * text that is not one, or whose letters name one axis twice.
 * @param {string} text
 * @returns {[string, string] | null}
 */
export function splitPair(text) {
  const parts = text.trim().split(/\s*[;,]\s*|\s+/).filter(Boolean);
  if (parts.length !== 2) return null;
  const [first, second] = parts.map(readDegrees);
  if (!Number.isFinite(first.degrees) || !Number.isFinite(second.degrees)) return null;
  if (first.axis && first.axis === second.axis) return null;
  return first.axis === 'longitude' || second.axis === 'latitude' ? [parts[1], parts[0]] : [parts[0], parts[1]];
}

/**
 * A position's text in Map settings' fields.
 * @param {number} degrees
 */
export function degreesText(degrees) {
  return String(Math.round(degrees * 1e5) / 1e5);
}

/**
 * The points of a range ring, ``metres`` around ``centre``, as positions: a
 * circle on the Earth, which Web Mercator stretches away from the equator.
 * @param {AntennaPosition} centre
 * @param {number} metres
 * @param {number} [steps]
 * @returns {{latitude: number, longitude: number}[]}
 */
export function ringPoints(centre, metres, steps = 96) {
  const distance = metres / 6371008.8;
  const lat1 = centre.latitude * Math.PI / 180;
  const lon1 = centre.longitude * Math.PI / 180;
  const points = [];
  for (let step = 0; step <= steps; step++) {
    const bearing = 2 * Math.PI * step / steps;
    const lat2 = Math.asin(Math.sin(lat1) * Math.cos(distance)
      + Math.cos(lat1) * Math.sin(distance) * Math.cos(bearing));
    const lon2 = lon1 + Math.atan2(Math.sin(bearing) * Math.sin(distance) * Math.cos(lat1),
      Math.cos(distance) - Math.sin(lat1) * Math.sin(lat2));
    points.push({ latitude: lat2 * 180 / Math.PI, longitude: ((lon2 * 180 / Math.PI + 540) % 360) - 180 });
  }
  return points;
}

/**
 * A shape that an entity carries for the map, the plugins' core's
 * ``GEOMETRY_FIELD``: a line or an area, closed back to its first point,
 * its points [latitude, longitude].
 * @typedef {{kind: 'line' | 'area', points: number[][]}} MapShape
 */

/**
 * The shapes of an entity's ``geometry`` field as the map draws them,
 * anything else left out: each with its longitudes made continuous, a step
 * never wider than 180°, so that one that crosses the antimeridian goes on
 * beyond ±180°, and then copied 360° back, so that its other part shows at
 * the map's other edge.
 * @param {unknown} geometry
 * @returns {MapShape[]}
 */
export function shapeCopies(geometry) {
  /** @type {MapShape[]} */
  const copies = [];
  if (!Array.isArray(geometry)) return copies;
  for (const shape of geometry) {
    if (!shape || (shape.kind !== 'line' && shape.kind !== 'area') || !Array.isArray(shape.points)) continue;
    const valid = shape.points.every((/** @type {unknown} */ point) => Array.isArray(point) && point.length === 2
      && point.every((value) => typeof value === 'number' && Number.isFinite(value)));
    if (!valid || shape.points.length < 2) continue;
    /** @type {number[][]} */
    const points = [];
    for (const [latitude, longitude] of shape.points) {
      const before = points.length ? points[points.length - 1][1] : longitude;
      points.push([latitude, longitude + 360 * Math.round((before - longitude) / 360)]);
    }
    copies.push({ kind: shape.kind, points });
    const longitudes = points.map((point) => point[1]);
    if (Math.max(...longitudes) > 180) copies.push({ kind: shape.kind, points: points.map(([a, o]) => [a, o - 360]) });
    if (Math.min(...longitudes) < -180) copies.push({ kind: shape.kind, points: points.map(([a, o]) => [a, o + 360]) });
  }
  return copies;
}

/**
 * The scale bar: the round distance, in ``unit``, closest to ``targetPx``
 * pixels without exceeding it, and its length in pixels.
 * @param {number} latitude
 * @param {number} zoom
 * @param {DistanceUnit} [unit]
 * @param {number} [targetPx]
 * @returns {{distance: number, px: number, text: string}}
 */
export function scaleBar(latitude, zoom, unit = 'nm', targetPx = 100) {
  const { si, label } = UNIT_CHOICES.distance[unit];
  const perPx = metresPerPixel(latitude, zoom) / si;
  const most = targetPx * perPx;
  const steps = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000];
  let distance = steps[0];
  for (const step of steps) if (step <= most) distance = step;
  return { distance, px: distance / perPx, text: `${distance} ${label}` };
}

/**
 * An entity's recent positions, the latest last.
 * @typedef {{x: number, y: number, s: number}[]} Track
 */

/**
 * Keep each entity's track: its new position added when it moved, the
 * positions older than ``trackS``, its plugin's, and the entities no
 * longer listed, left out.
 * @param {Map<string, Track>} tracks
 * @param {{key: string, latitude: number, longitude: number}[]} positions
 * @param {number} nowS
 * @param {number} [trackS]
 */
export function keepTracks(tracks, positions, nowS, trackS = TRACK_S) {
  const most = Math.max(TRACK_POINTS, Math.round(TRACK_POINTS * trackS / TRACK_S));
  const listed = new Set();
  for (const { key, latitude, longitude } of positions) {
    listed.add(key);
    const { x, y } = project(latitude, longitude);
    let track = tracks.get(key);
    if (!track) tracks.set(key, track = []);
    const last = track[track.length - 1];
    if (!last || last.x !== x || last.y !== y) track.push({ x, y, s: nowS });
    while (track.length > most || (track.length > 1 && nowS - track[0].s > trackS)) track.shift();
  }
  for (const key of [...tracks.keys()]) if (!listed.has(key)) tracks.delete(key);
}

/**
 * A track as the map draws it: its x made continuous, a step never wider
 * than half the world, so that one that crosses the antimeridian goes on
 * beyond the world's edge rather than across the map, and then copied a
 * world's width back, so that its other part shows at the other edge.
 * @param {Track} track
 * @returns {Track[]}
 */
export function trackCopies(track) {
  /** @type {Track} */
  const points = [];
  for (const point of track) {
    const before = points.length ? points[points.length - 1].x : point.x;
    points.push({ ...point, x: point.x + Math.round(before - point.x) });
  }
  const copies = [points];
  const xs = points.map((point) => point.x);
  if (Math.max(...xs) > 1) copies.push(points.map((point) => ({ ...point, x: point.x - 1 })));
  if (Math.min(...xs) < 0) copies.push(points.map((point) => ({ ...point, x: point.x + 1 })));
  return copies;
}

/**
 * The text that each aircraft's label shows, by its index among the texts
 * that the aircraft offers, the one it prefers first: each label sits right
 * of its aircraft, ``heightPx`` high, and shows the first of its texts that
 * overlaps no label placed before it, or none; the selected aircraft's is
 * placed first, the others in the order given.
 * @param {{key: string, px: number, py: number, widthsPx: number[]}[]} labels  each text's width, preferred first
 * @param {string | null} selected
 * @param {number} [heightPx]
 * @returns {Map<string, number>}
 */
export function labelsPlaced(labels, selected, heightPx = 14) {
  const order = [...labels].sort((a, b) => Number(b.key === selected) - Number(a.key === selected));
  /** @type {number[][]} */
  const taken = [];
  /** @type {Map<string, number>} */
  const shown = new Map();
  for (const { key, px, py, widthsPx } of order) {
    const index = widthsPx.findIndex((widthPx) => {
      const box = [px + 8, py - heightPx / 2, px + 12 + widthPx, py + heightPx / 2];
      return !taken.some((other) => box[0] < other[2] && box[2] > other[0] && box[1] < other[3] && box[3] > other[1]);
    });
    if (index < 0) continue;
    taken.push([px + 8, py - heightPx / 2, px + 12 + widthsPx[index], py + heightPx / 2]);
    shown.set(key, index);
  }
  return shown;
}

/**
 * The aircraft under a press at (px, py), within ``reachPx``: the nearest
 * first.
 * @param {{key: string, px: number, py: number}[]} shown  the aircraft where they are drawn
 * @param {number} px
 * @param {number} py
 * @param {number} reachPx
 * @returns {string[]}
 */
export function aircraftUnder(shown, px, py, reachPx) {
  return shown.map((one) => ({ key: one.key, d: Math.hypot(one.px - px, one.py - py) }))
    .filter((one) => one.d <= reachPx)
    .sort((a, b) => a.d - b.d || (a.key < b.key ? -1 : 1))
    .map((one) => one.key);
}

/**
 * The view during a pinch: the zoom follows the distance between the two
 * fingers, and the world point that lay under their midpoint at the
 * pinch's start stays under their midpoint, which may move.
 * @param {{x: number, y: number, zoom: number}} start  the view at the pinch's start
 * @param {{x: number, y: number, d: number}} from     the fingers' midpoint and distance then, in px
 * @param {{x: number, y: number, d: number}} to       now
 * @param {number} widthPx
 * @param {number} heightPx
 * @param {number} [maxZoom]  the deepest zoom
 * @param {number} [minZoom]  the widest
 * @returns {{x: number, y: number, zoom: number}}
 */
export function pinchView(start, from, to, widthPx, heightPx, maxZoom = MAX_ZOOM, minZoom = MIN_ZOOM) {
  const ratio = from.d > 0 && to.d > 0 ? to.d / from.d : 1;
  const zoom = Math.max(minZoom, Math.min(maxZoom, start.zoom + Math.log2(ratio)));
  const before = TILE_PX * 2 ** start.zoom;
  const after = TILE_PX * 2 ** zoom;
  const wx = start.x + (from.x - widthPx / 2) / before;
  const wy = start.y + (from.y - heightPx / 2) / before;
  const clamp = (/** @type {number} */ v) => Math.max(0, Math.min(1, v));
  return { x: clamp(wx - (to.x - widthPx / 2) / after), y: clamp(wy - (to.y - heightPx / 2) / after), zoom };
}

/**
 * Whether a tap makes a double tap with the one before it: its finger
 * pressed within ``maxMs`` of the lift of the one before, and within
 * ``maxPx`` of it.
 * @param {{t: number, x: number, y: number} | null} before  the tap before, when its finger lifted, in ms
 * @param {{t: number, x: number, y: number}} tap            this one, when its finger pressed
 * @param {number} [maxMs]
 * @param {number} [maxPx]
 * @returns {boolean}
 */
export function isDoubleTap(before, tap, maxMs = DOUBLE_TAP_MS, maxPx = DOUBLE_TAP_PX) {
  return before !== null && tap.t - before.t >= 0 && tap.t - before.t <= maxMs
    && Math.hypot(tap.x - before.x, tap.y - before.y) <= maxPx;
}

/**
 * A map's view: its centre in world coordinates, from 0 to 1, and its zoom.
 * @typedef {{x: number, y: number, zoom: number}} View
 */

/**
 * How far an eased glide has gone at ``t``, the share of its time gone, from
 * 0 to 1: fast at first, slowing to its end.
 * @param {number} t
 */
export function easeOut(t) {
  const u = Math.max(0, Math.min(1, t));
  return 1 - (1 - u) ** 3;
}

/**
 * The view ``share`` of the way from one view to another, its centre and
 * zoom each moving evenly: a glide that pans, or recentres, eased by its
 * caller.
 * @param {View} from @param {View} to
 * @param {number} share
 * @returns {View}
 */
export function viewBetween(from, to, share) {
  return { x: from.x + (to.x - from.x) * share, y: from.y + (to.y - from.y) * share,
    zoom: from.zoom + (to.zoom - from.zoom) * share };
}

/**
 * The world point under (px, py) of a view ``widthPx`` by ``heightPx``.
 * @param {View} view
 * @param {number} px @param {number} py
 * @param {number} widthPx @param {number} heightPx
 * @returns {{x: number, y: number}}
 */
export function worldAt(view, px, py, widthPx, heightPx) {
  const scale = TILE_PX * 2 ** view.zoom;
  return { x: view.x + (px - widthPx / 2) / scale, y: view.y + (py - heightPx / 2) / scale };
}

/**
 * The view at ``zoom`` that keeps the world point ``world`` under (px, py),
 * held within the world: a zoom about the pointer, or about the centre.
 * @param {{x: number, y: number}} world
 * @param {number} px @param {number} py
 * @param {number} zoom
 * @param {number} widthPx @param {number} heightPx
 * @returns {View}
 */
export function anchoredView(world, px, py, zoom, widthPx, heightPx) {
  const scale = TILE_PX * 2 ** zoom;
  const clamp = (/** @type {number} */ v) => Math.max(0, Math.min(1, v));
  return { x: clamp(world.x - (px - widthPx / 2) / scale), y: clamp(world.y - (py - heightPx / 2) / scale), zoom };
}

/**
 * The zoom that a press or a wheel's notch aims at: ``steps`` more than the
 * zoom aimed at already, so that quick presses gather, within the zooms.
 * @param {number} aimed  the glide's target, or the view's zoom without a glide
 * @param {number} steps  whole levels from the buttons, fractions from the wheel
 * @param {number} minZoom @param {number} maxZoom
 */
export function gatheredZoom(aimed, steps, minZoom, maxZoom) {
  return Math.max(minZoom, Math.min(maxZoom, aimed + steps));
}

export const ZOOM_GLIDE_MS = 200;      // +, −, a double click or tap, the keyboard's + and −
export const WHEEL_GLIDE_MS = 120;     // the wheel's notches, gathered into one movement
export const CENTRE_GLIDE_MS = 300;    // back to the antenna, or onto an entity
export const PAN_GLIDE_MS = 150;       // the arrow keys' quarter
export const GLIDE_WIDTHS = 4;         // a recentring farther than so many of the map's widths moves at once
export const FLICK_MIN_PX_MS = 0.3;    // a drag lifted faster than this carries on
export const FLICK_SAMPLE_MS = 100;    // over the drag's latest so many ms
export const FLICK_TAU_MS = 325;       // the time in which a flick's speed falls to 1/e, as phones do
export const FLICK_STOP_PX_MS = 0.02;  // the speed at which a flick stops

/**
 * Whether a recentring from one view to another glides: when the target
 * lies within GLIDE_WIDTHS of the map's widths at the first view's zoom; a
 * glide across the world would show nothing.
 * @param {View} from @param {View} to
 * @param {number} widthPx
 */
export function recentringGlides(from, to, widthPx) {
  const scale = TILE_PX * 2 ** from.zoom;
  return Math.hypot(to.x - from.x, to.y - from.y) * scale <= GLIDE_WIDTHS * widthPx;
}

/**
 * The speed at which a finger's drag was lifted, in px a ms, from its
 * points of the latest FLICK_SAMPLE_MS, the oldest first; null when it was
 * slower than FLICK_MIN_PX_MS, or had stopped before its lift.
 * @param {{t: number, x: number, y: number}[]} trail  the drag's latest points, t in ms
 * @param {number} liftMs  when the finger lifted
 * @returns {{vx: number, vy: number} | null}
 */
export function flickSpeed(trail, liftMs) {
  const recent = trail.filter((point) => liftMs - point.t <= FLICK_SAMPLE_MS && point.t <= liftMs);
  if (recent.length < 2) return null;
  const first = recent[0];
  const last = recent[recent.length - 1];
  const ms = last.t - first.t;
  if (!(ms > 0)) return null;
  const vx = (last.x - first.x) / ms;
  const vy = (last.y - first.y) / ms;
  return Math.hypot(vx, vy) >= FLICK_MIN_PX_MS ? { vx, vy } : null;
}

/**
 * A flick ``ms`` later: how far it carried the map, in px, and its speed
 * then, decaying with a time constant of FLICK_TAU_MS.
 * @param {{vx: number, vy: number}} speed  in px a ms
 * @param {number} ms
 * @returns {{dx: number, dy: number, vx: number, vy: number}}
 */
export function flickStep(speed, ms) {
  const kept = Math.exp(-Math.max(0, ms) / FLICK_TAU_MS);
  const carried = FLICK_TAU_MS * (1 - kept);
  return { dx: speed.vx * carried, dy: speed.vy * carried, vx: speed.vx * kept, vy: speed.vy * kept };
}

/**
 * A view that shows every position given, at most at ``maxZoom``: its
 * centre in world coordinates and its zoom; null without positions.
 * @param {{x: number, y: number}[]} points
 * @param {number} widthPx
 * @param {number} heightPx
 * @param {number} [maxZoom]
 * @returns {{x: number, y: number, zoom: number} | null}
 */
export function fitView(points, widthPx, heightPx, maxZoom = 9) {
  if (!points.length) return null;
  let minX = Infinity; let minY = Infinity; let maxX = -Infinity; let maxY = -Infinity;
  for (const { x, y } of points) {
    minX = Math.min(minX, x); maxX = Math.max(maxX, x);
    minY = Math.min(minY, y); maxY = Math.max(maxY, y);
  }
  const spanX = Math.max(maxX - minX, 1e-9);
  const spanY = Math.max(maxY - minY, 1e-9);
  const zoom = Math.log2(Math.min((widthPx * 0.8) / (spanX * TILE_PX), (heightPx * 0.8) / (spanY * TILE_PX)));
  return { x: (minX + maxX) / 2, y: (minY + maxY) / 2,
    zoom: Math.max(MIN_ZOOM, Math.min(maxZoom, Math.floor(zoom))) };
}

/**
 * A tile of an online background: its zoom, column and row.
 * @typedef {{z: number, x: number, y: number}} Tile
 */

/**
 * The zoom of the tiles that a view at ``zoom`` draws: the nearest whole
 * level, which a tile then draws from 0.7 to 1.4 times its size.
 * @param {number} zoom
 */
export function tileZoom(zoom) {
  return Math.max(0, Math.min(TILES_MAX_ZOOM, Math.round(zoom)));
}

/**
 * The tiles of zoom ``z`` that a view's box covers, in world coordinates,
 * the nearest to its centre first, as they are fetched: never a tile beyond
 * the world's edges.
 * @param {number} left @param {number} top @param {number} right @param {number} bottom
 * @param {number} z
 * @returns {Tile[]}
 */
export function tilesInView(left, top, right, bottom, z) {
  const n = 2 ** z;
  const x0 = Math.max(0, Math.floor(left * n));
  const x1 = Math.min(n - 1, Math.floor(right * n));
  const y0 = Math.max(0, Math.floor(top * n));
  const y1 = Math.min(n - 1, Math.floor(bottom * n));
  const cx = (left + right) / 2 * n - 0.5;
  const cy = (top + bottom) / 2 * n - 0.5;
  /** @type {Tile[]} */
  const tiles = [];
  for (let y = y0; y <= y1; y++) {
    for (let x = x0; x <= x1; x++) tiles.push({ z, x, y });
  }
  return tiles.sort((a, b) => Math.hypot(a.x - cx, a.y - cy) - Math.hypot(b.x - cx, b.y - cy));
}

/**
 * The tile ``levels`` zooms above ``tile`` that holds it, and the part of
 * it that ``tile`` covers, from 0 to 1 across: what a view shows, enlarged,
 * while ``tile`` loads.
 * @param {Tile} tile
 * @param {number} levels
 * @returns {{tile: Tile, part: {x: number, y: number, size: number}}}
 */
export function ancestorTile(tile, levels) {
  const f = 2 ** levels;
  const x = Math.floor(tile.x / f);
  const y = Math.floor(tile.y / f);
  return { tile: { z: tile.z - levels, x, y }, part: { x: tile.x / f - x, y: tile.y / f - y, size: 1 / f } };
}

/**
 * An image's mesh on the world: each point's place, NaN where it shows no
 * ground, its longitudes taken the shorter way, down the image's middle
 * column, `track`, then outwards along each row, so that an image across
 * the antimeridian stays whole, its x then beyond 0 or 1; and the box
 * that a view of it frames, half a world wide at most, or null without a
 * point on the ground. Around a pole, two neighbours may still lie a
 * world's width apart: `unrolled` brings a triangle's together.
 * @typedef {{x: Float64Array, y: Float64Array, track: number[], box: WorldBox | null}} MeshWorld
 * @typedef {{left: number, top: number, right: number, bottom: number}} WorldBox
 * @param {ImageMesh} mesh
 * @returns {MeshWorld}
 */
export function meshWorld(mesh) {
  const count = mesh.latitude.length;
  const columns = mesh.columns.length;
  const middle = Math.floor(columns / 2);
  const x = new Float64Array(count).fill(NaN);
  const y = new Float64Array(count).fill(NaN);
  /** @type {number[]} */
  const track = [];
  /** @param {number} n @param {number} near  the x it is taken the shorter way from, NaN for none */
  const place = (n, near) => {
    if (Number.isNaN(mesh.latitude[n]) || Number.isNaN(mesh.longitude[n])) return near;
    const at = project(mesh.latitude[n], mesh.longitude[n]);
    x[n] = Number.isNaN(near) ? at.x : at.x + Math.round(near - at.x);
    y[n] = at.y;
    return x[n];
  };
  let last = NaN;
  for (let first = 0; first < count; first += columns) {
    last = place(first + middle, last);
    track.push(first + middle);
    let near = last;
    for (let n = first + middle - 1; n >= first; n--) near = place(n, near);
    if (Number.isNaN(last)) last = near;      // off the ground at its middle until now
    near = last;
    for (let n = first + middle + 1; n < first + columns; n++) near = place(n, near);
    if (Number.isNaN(last)) last = near;
  }
  return { x, y, track, box: meshBox(x, y, track) };
}

/** An image wider than this on the world goes round a pole: framed by its track, away from the pole. */
const BOX_WIDTH_MAX = 0.5;
/** The world's top and bottom left out of such an image's frame: beyond 78 degrees, where a map shows little. */
const POLE_Y = project(78, 0).y;

/**
 * The box that frames an image's points (``meshWorld``).
 * @param {Float64Array} x
 * @param {Float64Array} y
 * @param {number[]} track
 * @returns {WorldBox | null}
 */
function meshBox(x, y, track) {
  /** @param {Iterable<number>} points @returns {WorldBox | null} */
  const boxOf = (points) => {
    let left = Infinity; let top = Infinity; let right = -Infinity; let bottom = -Infinity;
    for (const n of points) {
      if (Number.isNaN(x[n])) continue;
      left = Math.min(left, x[n]); right = Math.max(right, x[n]);
      top = Math.min(top, y[n]); bottom = Math.max(bottom, y[n]);
    }
    return left > right ? null : { left, top, right, bottom };
  };
  const whole = boxOf(x.keys());
  if (!whole || whole.right - whole.left <= BOX_WIDTH_MAX) return whole;
  const under = boxOf(track.filter((n) => y[n] >= POLE_Y && y[n] <= 1 - POLE_Y)) ?? boxOf(track) ?? whole;
  const centre = (under.left + under.right) / 2;
  return { left: Math.max(whole.left, centre - BOX_WIDTH_MAX / 2), right: Math.min(whole.right, centre + BOX_WIDTH_MAX / 2),
    top: Math.max(whole.top, POLE_Y), bottom: Math.min(whole.bottom, 1 - POLE_Y) };
}

/**
 * A triangle's three x on the world, the second and third the shorter way
 * from the first; null for one around a pole, whose corners go round the
 * world: a Mercator map does not show it.
 * @param {number} x0
 * @param {number} x1
 * @param {number} x2
 * @returns {[number, number, number] | null}
 */
export function unrolled(x0, x1, x2) {
  const b = x1 + Math.round(x0 - x1);
  const c = x2 + Math.round(x0 - x2);
  return Math.abs(b - c) > 0.5 ? null : [x0, b, c];
}

/**
 * The indexes of ``count`` points taken every ``stride``, the last always.
 * @param {number} count
 * @param {number} stride
 * @returns {number[]}
 */
export function strided(count, stride) {
  /** @type {number[]} */
  const taken = [];
  for (let n = 0; n < count - 1; n += Math.max(1, stride)) taken.push(n);
  taken.push(count - 1);
  return taken;
}

/**
 * Every how many of a mesh's rows and columns a cell drawn takes, so that
 * it spans ``px`` pixels at least where the world is ``scale`` pixels
 * wide: a map zoomed out draws a few large cells.
 * @param {ImageMesh} mesh
 * @param {MeshWorld} world
 * @param {number} scale
 * @param {number} px
 * @returns {{rows: number, columns: number}}
 */
export function meshStrides(mesh, world, scale, px) {
  const rows = mesh.rows.length;
  const columns = mesh.columns.length;
  /** @param {number} from @param {number} step @param {number} steps */
  const mean = (from, step, steps) => {
    let sum = 0; let counted = 0;
    for (let k = 0; k < steps; k++) {
      const a = from + k * step; const b = a + step;
      const dx = world.x[b] - world.x[a];
      const d = Math.hypot(dx - Math.round(dx), world.y[b] - world.y[a]);
      if (Number.isFinite(d)) { sum += d; counted++; }
    }
    return counted ? sum / counted * scale : 0;
  };
  const down = mean(Math.floor(columns / 2), columns, rows - 1);         // along the middle column
  const across = mean(Math.floor(rows / 2) * columns, 1, columns - 1);   // along the middle row
  /** @param {number} spanned */
  const stride = (spanned) => spanned > 0 ? Math.max(1, Math.ceil(px / spanned)) : 1;
  return { rows: stride(down), columns: stride(across) };
}

/**
 * The canvas transform, ``[a, b, c, d, e, f]``, that carries the triangle
 * of ``from``'s three points, x then y each, onto ``to``'s; null for a
 * triangle without area.
 * @param {number[]} from
 * @param {number[]} to
 * @returns {number[] | null}
 */
export function triangleTransform(from, to) {
  const [u0, v0, u1, v1, u2, v2] = from;
  const [x0, y0, x1, y1, x2, y2] = to;
  const det = (u1 - u0) * (v2 - v0) - (u2 - u0) * (v1 - v0);
  if (Math.abs(det) < 1e-12) return null;
  const a = ((x1 - x0) * (v2 - v0) - (x2 - x0) * (v1 - v0)) / det;
  const b = ((y1 - y0) * (v2 - v0) - (y2 - y0) * (v1 - v0)) / det;
  const c = ((x2 - x0) * (u1 - u0) - (x1 - x0) * (u2 - u0)) / det;
  const d = ((y2 - y0) * (u1 - u0) - (y1 - y0) * (u2 - u0)) / det;
  return [a, b, c, d, x0 - a * u0 - c * v0, y0 - b * u0 - d * v0];
}

/**
 * A triangle's points moved ``px`` away from its centre, which hides the
 * seams that a canvas leaves between triangles drawn side by side.
 * @param {number[]} points  x then y of each of three
 * @param {number} px
 * @returns {number[]}
 */
export function widened(points, px) {
  const cx = (points[0] + points[2] + points[4]) / 3;
  const cy = (points[1] + points[3] + points[5]) / 3;
  /** @type {number[]} */
  const out = [];
  for (let k = 0; k < 6; k += 2) {
    const dx = points[k] - cx; const dy = points[k + 1] - cy;
    const d = Math.hypot(dx, dy);
    out.push(d ? points[k] + dx / d * px : points[k], d ? points[k + 1] + dy / d * px : points[k + 1]);
  }
  return out;
}
