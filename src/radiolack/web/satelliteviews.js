/*
 * The satellites' views (docs/design/plugins.md, The satellites' interface,
 * and Where the satellites' views stand): the sky plot, the selected
 * satellite's pass seen from below, its rings at 0°, 30° and 60° of
 * elevation, the minimum elevation dashed, the rise's and the set's times
 * at its ends, and the satellites up where they stand; the timeline, the
 * next 24 hours, a row per satellite, a block per pass whose height
 * follows its highest elevation, a line at the current time, a press on a
 * pass selecting its satellite and opening its card; once a satellite is
 * received automatically, each pass drawn by the schedule (schedule.js),
 * scheduled filled in cream, skipped struck through, the others outlined,
 * the selected satellite's row lit, under a legend; the satellite selected by default; and
 * what the map draws of the selected one, its ground track over one orbit
 * and the circle within which it is seen, cut where they cross the
 * antimeridian. Each view draws on a canvas, again only when what it shows
 * changed or its size did. pane.js places them.
 */

/** @typedef {import('./stream.js').PluginEntity} PluginEntity */
/** @typedef {import('./satellitetab.js').SatelliteRow} SatelliteRow */
/** @typedef {import('./stream.js').FollowState} FollowState */

import { clockText, compassPoint } from './satellitetab.js';
import { HALO, SCREEN, font, rgba } from './palette.js';

/** The timeline's span, s. */
export const SPAN_S = 24 * 3600;
/** The timeline's hours, each this many apart. */
export const TICK_HOURS = 3;
export const TIMELINE = Object.freeze({ labelPx: 64, rowPx: 18, axisPx: 18, padPx: 8, rowsShown: 8 });
const EARTH_RADIUS_KM = 6371.0;
const DEG = Math.PI / 180;
// The sky plot's and the timeline's colours and fonts, the screens' (palette.js).
const COLOURS = {
  ring: rgba(SCREEN.text, 0.14),
  muted: SCREEN.muted,
  text: SCREEN.text,
  selected: SCREEN.blue,
  other: rgba(SCREEN.text, 0.42),
  now: SCREEN.green,
  halo: HALO,
  scheduled: SCREEN.cream,
  skipped: rgba(SCREEN.cream, 0.25),
  strike: SCREEN.red,
  row: rgba(SCREEN.cream, 0.07),
};
const FONT = font(11), TIMELINE_FONT = font(10.5);

/**
 * @param {unknown} value
 * @returns {number | null}
 */
const num = (value) => (typeof value === 'number' && Number.isFinite(value) ? value : null);

/**
 * A pass as the satellites' entities give it.
 * @typedef {object} SatellitePass
 * @property {number | null} riseS
 * @property {number | null} riseAzimuthDeg
 * @property {number} highestS
 * @property {number} highestElevationDeg
 * @property {number | null} setS
 * @property {number | null} setAzimuthDeg
 */

/**
 * A pass from an entity's fields, or null when malformed.
 * @param {Record<string, unknown>} f
 * @returns {SatellitePass | null}
 */
function passFrom(f) {
  const highestS = num(f.highest_s), highestElevationDeg = num(f.highest_elevation_deg);
  if (highestS === null || highestElevationDeg === null) return null;
  return { riseS: num(f.rise_s), riseAzimuthDeg: num(f.rise_azimuth_deg), highestS, highestElevationDeg,
    setS: num(f.set_s), setAzimuthDeg: num(f.set_azimuth_deg) };
}

/**
 * A satellite's pass under way or its next one, with its way across the
 * sky, [azimuth, elevation] in degrees from its rise to its set.
 * @param {PluginEntity} entity
 * @returns {{pass: SatellitePass, path: number[][]} | null}
 */
export function passOf(entity) {
  const pass = passFrom(entity.fields);
  if (!pass) return null;
  const raw = Array.isArray(entity.fields.path) ? entity.fields.path : [];
  const path = raw.flatMap((/** @type {unknown} */ point) => {
    if (!Array.isArray(point)) return [];
    const azimuth = num(point[0]), elevation = num(point[1]);
    return azimuth !== null && elevation !== null ? [[azimuth, elevation]] : [];
  });
  return { pass, path };
}

/**
 * Where a direction of the sky lies on the sky plot: the zenith at its
 * centre, the horizon on its edge, north up and east at the right, as the
 * sky is seen from below.
 * @param {number} azimuthDeg
 * @param {number} elevationDeg
 * @param {number} cx @param {number} cy @param {number} radiusPx
 * @returns {number[]}  [x, y]
 */
export function skyPoint(azimuthDeg, elevationDeg, cx, cy, radiusPx) {
  const away = radiusPx * (90 - Math.max(0, Math.min(90, elevationDeg))) / 90;
  return [cx + away * Math.sin(azimuthDeg * DEG), cy - away * Math.cos(azimuthDeg * DEG)];
}

/**
 * The satellite selected: the one the user chose while it is listed, else
 * the one followed, else the table's first.
 * @param {SatelliteRow[]} rows  in the table's order
 * @param {string | null} chosen
 * @param {FollowState} follow
 * @returns {string | null}
 */
export function selectedSatellite(rows, chosen, follow) {
  if (chosen !== null && rows.some((row) => row.key === chosen)) return chosen;
  const followed = rows.find((row) => follow.number !== null && row.number === follow.number);
  return followed ? followed.key : rows[0]?.key ?? null;
}

/**
 * A row of the timeline: a satellite, by name, and its passes within the span.
 * @typedef {{key: string, name: string, passes: SatellitePass[]}} TimelineRow
 */

/**
 * The timeline's rows, a satellite each, in the satellites' order by name,
 * each with its passes that set after ``nowS`` and rise within the span.
 * @param {PluginEntity[]} entities
 * @param {number} nowS
 * @returns {TimelineRow[]}
 */
export function timelineRows(entities, nowS) {
  const rows = entities.map((entity) => {
    const f = entity.fields;
    const list = Array.isArray(f.passes) ? f.passes : [];
    const passes = list.flatMap((/** @type {any} */ one) => {
      const pass = one && typeof one === 'object' ? passFrom(one) : null;
      if (!pass) return [];
      const start = pass.riseS ?? Math.min(nowS, pass.highestS);
      const end = pass.setS ?? Infinity;
      return end > nowS && start < nowS + SPAN_S ? [pass] : [];
    });
    return { key: entity.key, name: typeof f.name === 'string' ? f.name : entity.key, passes };
  });
  return rows.sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base' })
    || Number(a.key) - Number(b.key));
}

/**
 * The timeline's height for so many rows, its axis included, and the
 * height that shows, at most TIMELINE.rowsShown rows, the rest scrolled.
 * @param {number} count
 * @returns {{heightPx: number, shownPx: number}}
 */
export function timelineHeight(count) {
  const rows = Math.max(1, count);
  const heightPx = rows * TIMELINE.rowPx + TIMELINE.axisPx + 4;
  return { heightPx, shownPx: Math.min(heightPx, TIMELINE.rowsShown * TIMELINE.rowPx + TIMELINE.axisPx + 4) };
}

/**
 * Where a time lies across the timeline, its left edge being now.
 * @param {number} s @param {number} nowS @param {number} widthPx
 * @returns {number}
 */
export function timelineX(s, nowS, widthPx) {
  const left = TIMELINE.labelPx, right = widthPx - TIMELINE.padPx;
  return left + (s - nowS) / SPAN_S * (right - left);
}

/**
 * A pass's block on the timeline.
 * @typedef {{key: string, pass: SatellitePass, x0: number, x1: number, y0: number, y1: number, rowY0: number,
 *   rowY1: number}} TimelineBlock
 */

/**
 * Each pass's block: from its rise to its set, at least 3 px wide, standing
 * on its row's foot, as tall as its highest elevation says.
 * @param {TimelineRow[]} rows
 * @param {number} nowS
 * @param {number} widthPx
 * @returns {TimelineBlock[]}
 */
export function timelineBlocks(rows, nowS, widthPx) {
  const { rowPx, labelPx } = TIMELINE;
  const right = widthPx - TIMELINE.padPx;
  /** @type {TimelineBlock[]} */
  const blocks = [];
  rows.forEach((row, index) => {
    const rowY0 = 2 + index * rowPx, rowY1 = rowY0 + rowPx;
    for (const pass of row.passes) {
      const start = pass.riseS ?? nowS, end = pass.setS ?? nowS + SPAN_S;
      const x0 = Math.max(labelPx, timelineX(start, nowS, widthPx));
      const x1 = Math.min(right, Math.max(x0 + 3, timelineX(end, nowS, widthPx)));
      if (x0 >= right) continue;
      const tall = Math.max(3, (rowPx - 5) * Math.min(1, pass.highestElevationDeg / 90 + 0.15));
      blocks.push({ key: row.key, pass, x0, x1, y0: rowY1 - 2 - tall, y1: rowY1 - 2, rowY0, rowY1 });
    }
  });
  return blocks;
}

/**
 * The pass under a press on the timeline: on its row, within 4 px of its
 * block; the nearest block when several are.
 * @param {TimelineBlock[]} blocks
 * @param {number} x @param {number} y
 * @returns {TimelineBlock | null}
 */
export function timelineBlockHit(blocks, x, y) {
  let best = null, bestPx = Infinity;
  for (const block of blocks) {
    if (y < block.rowY0 || y >= block.rowY1) continue;
    const away = x < block.x0 ? block.x0 - x : x > block.x1 ? x - block.x1 : 0;
    if (away <= 4 && away < bestPx) { best = block; bestPx = away; }
  }
  return best;
}

/**
 * The satellite whose pass lies under a press on the timeline, or null.
 * @param {TimelineBlock[]} blocks
 * @param {number} x @param {number} y
 * @returns {string | null}
 */
export function timelineHit(blocks, x, y) {
  return timelineBlockHit(blocks, x, y)?.key ?? null;
}

/**
 * A pass's name among the timeline's kinds: its satellite's key and its highest point.
 * @param {string} key
 * @param {SatellitePass} pass
 * @returns {string}
 */
export const passId = (key, pass) => `${key}@${Math.round(pass.highestS)}`;

/**
 * The hours written under the timeline, local, every TICK_HOURS on the
 * clock, within the span.
 * @param {number} nowS
 * @returns {{s: number, text: string}[]}
 */
export function hourTicks(nowS) {
  const ticks = [];
  const at = new Date(nowS * 1000);
  at.setMinutes(0, 0, 0);
  // Each hour from the first after now, those on the clock's step kept: a change of summer time moves none.
  for (at.setHours(at.getHours() + 1); at.getTime() / 1000 < nowS + SPAN_S; at.setHours(at.getHours() + 1)) {
    if (at.getHours() % TICK_HOURS === 0) ticks.push({ s: at.getTime() / 1000, text: clockText(at.getTime() / 1000) });
  }
  return ticks;
}

/**
 * The circle within which a satellite is seen above the horizon, around
 * the point under it, on a sphere: ``count`` points, [latitude, longitude]
 * in degrees.
 * @param {number} latitudeDeg @param {number} longitudeDeg @param {number} altitudeKm
 * @param {number} [count]
 * @returns {number[][]}
 */
export function footprint(latitudeDeg, longitudeDeg, altitudeKm, count = 90) {
  const reach = Math.acos(EARTH_RADIUS_KM / (EARTH_RADIUS_KM + Math.max(0, altitudeKm)));
  const lat = latitudeDeg * DEG, lon = longitudeDeg * DEG;
  const points = [];
  for (let k = 0; k <= count; k++) {
    const bearing = (k / count) * 2 * Math.PI;
    const pLat = Math.asin(Math.sin(lat) * Math.cos(reach) + Math.cos(lat) * Math.sin(reach) * Math.cos(bearing));
    const pLon = lon + Math.atan2(Math.sin(bearing) * Math.sin(reach) * Math.cos(lat),
      Math.cos(reach) - Math.sin(lat) * Math.sin(pLat));
    points.push([pLat / DEG, ((pLon / DEG + 540) % 360) - 180]);
  }
  return points;
}

/**
 * A line of [latitude, longitude] points in parts that do not cross the
 * antimeridian: where a step jumps across it, each part runs to the map's
 * edge, at the latitude where the step crosses it.
 * @param {number[][]} points
 * @returns {number[][][]}
 */
export function antimeridianParts(points) {
  /** @type {number[][][]} */
  const parts = [];
  /** @type {number[][]} */
  let part = [];
  points.forEach((point, index) => {
    if (index) {
      const [lat0, lon0] = points[index - 1];
      const [lat1, lon1] = point;
      if (Math.abs(lon1 - lon0) > 180) {
        // The step goes the short way round: across ±180.
        const east = lon0 > 0;
        const span = east ? (180 - lon0) + (lon1 + 180) : (lon0 + 180) + (180 - lon1);
        const share = span > 0 ? (east ? 180 - lon0 : lon0 + 180) / span : 0.5;
        const lat = lat0 + (lat1 - lat0) * share;
        part.push([lat, east ? 180 : -180]);
        parts.push(part);
        part = [[lat, east ? -180 : 180]];
      }
    }
    part.push(point);
  });
  if (part.length > 1) parts.push(part);
  return parts;
}

/**
 * The selected satellite's ground track as its entity gives it, in parts.
 * @param {PluginEntity | undefined} entity
 * @returns {number[][][]}
 */
export function groundTrack(entity) {
  const raw = entity && Array.isArray(entity.fields.ground_track) ? entity.fields.ground_track : [];
  const points = raw.flatMap((/** @type {unknown} */ point) => {
    if (!Array.isArray(point)) return [];
    const latitude = num(point[0]), longitude = num(point[1]);
    return latitude !== null && longitude !== null && Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180
      ? [[latitude, longitude]] : [];
  });
  return antimeridianParts(points);
}

/**
 * The circle within which the selected satellite is seen, in parts; none
 * without its position and height.
 * @param {PluginEntity | undefined} entity
 * @returns {number[][][]}
 */
export function seenCircle(entity) {
  if (!entity) return [];
  const latitude = num(entity.fields.latitude), longitude = num(entity.fields.longitude);
  const altitude = num(entity.fields.altitude_km);
  if (latitude === null || longitude === null || altitude === null) return [];
  return antimeridianParts(footprint(latitude, longitude, altitude));
}

/**
 * What the sky plot says of the selected satellite's pass, for its heading
 * and for assistive technologies.
 * @param {string} name
 * @param {SatellitePass} pass
 * @returns {{head: string, label: string}}
 */
export function passWords(name, pass) {
  const head = `${name}, max ${Math.round(pass.highestElevationDeg)}° at ${clockText(pass.highestS)}`;
  const parts = [];
  if (pass.riseS !== null) {
    parts.push(`rises at ${clockText(pass.riseS)}${pass.riseAzimuthDeg === null ? ''
      : ` in the ${compassPoint(pass.riseAzimuthDeg)}`}`);
  }
  parts.push(`highest at ${Math.round(pass.highestElevationDeg)}° at ${clockText(pass.highestS)}`);
  if (pass.setS !== null) {
    parts.push(`sets at ${clockText(pass.setS)}${pass.setAzimuthDeg === null ? ''
      : ` in the ${compassPoint(pass.setAzimuthDeg)}`}`);
  }
  return { head, label: `Sky plot of ${name}'s pass: ${parts.join(', ')}.` };
}

/**
 * A canvas sized to its element, in device pixels, its context scaled to CSS pixels.
 * @param {HTMLCanvasElement} canvas
 * @param {number} widthPx @param {number} heightPx
 * @returns {CanvasRenderingContext2D}
 */
function sized(canvas, widthPx, heightPx) {
  const ratio = window.devicePixelRatio || 1;
  const w = Math.round(widthPx * ratio), h = Math.round(heightPx * ratio);
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  const ctx = /** @type {CanvasRenderingContext2D} */ (canvas.getContext('2d'));
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, widthPx, heightPx);
  return ctx;
}

/**
 * Text with a dark halo, legible over the lines under it.
 * @param {CanvasRenderingContext2D} ctx
 * @param {string} text @param {number} x @param {number} y
 */
function haloText(ctx, text, x, y) {
  ctx.lineWidth = 3;
  ctx.strokeStyle = COLOURS.halo;
  ctx.strokeText(text, x, y);
  ctx.fillText(text, x, y);
}

/**
 * The sky plot: what it shows.
 * @typedef {object} SkyScene
 * @property {{key: string, name: string, pass: SatellitePass, path: number[][]} | null} selected
 * @property {{key: string, name: string, azimuthDeg: number, elevationDeg: number}[]} up  the satellites above
 *   the horizon now
 * @property {number} minElevationDeg
 */

/**
 * The satellites above the horizon now, where they stand, and the selected one's pass.
 * @param {PluginEntity[]} entities
 * @param {string | null} selectedKey
 * @param {number} minElevationDeg
 * @returns {SkyScene}
 */
export function skyScene(entities, selectedKey, minElevationDeg) {
  const name = (/** @type {PluginEntity} */ entity) => (typeof entity.fields.name === 'string'
    ? entity.fields.name : entity.key);
  const entity = entities.find((one) => one.key === selectedKey);
  const found = entity ? passOf(entity) : null;
  const up = entities.flatMap((one) => {
    const azimuthDeg = num(one.fields.azimuth_deg), elevationDeg = num(one.fields.elevation_deg);
    return azimuthDeg !== null && elevationDeg !== null && elevationDeg >= 0
      ? [{ key: one.key, name: name(one), azimuthDeg, elevationDeg }] : [];
  });
  return { selected: entity && found ? { key: entity.key, name: name(entity), ...found } : null, up,
    minElevationDeg };
}

export class SkyPlot {
  /** The view's element, which its owner places. */
  element = document.createElement('div');
  /** A press on a satellite's dot picked it. @type {(key: string) => void} */
  onPick = () => {};

  #canvas = document.createElement('canvas');
  /** @type {SkyScene} */
  #scene = { selected: null, up: [], minElevationDeg: 0 };
  #key = '';
  #frame = 0;
  /** @type {{key: string, x: number, y: number}[]} */
  #dots = [];

  constructor() {
    this.element.className = 'sat-sky';
    this.element.setAttribute('role', 'img');
    this.#canvas.setAttribute('aria-hidden', 'true');
    this.element.append(this.#canvas);
    this.#canvas.addEventListener('click', (event) => {
      const box = this.#canvas.getBoundingClientRect();
      const x = event.clientX - box.left, y = event.clientY - box.top;
      let best = null, bestPx = 14;
      for (const dot of this.#dots) {
        const away = Math.hypot(dot.x - x, dot.y - y);
        if (away < bestPx) { best = dot.key; bestPx = away; }
      }
      if (best !== null) this.onPick(best);
    });
    new ResizeObserver(() => { this.#key = ''; this.#redraw(); }).observe(this.element);
  }

  /** @param {SkyScene} scene */
  show(scene) {
    const key = JSON.stringify(scene);
    if (key === this.#key) return;
    this.#scene = scene;
    this.#key = key;
    const selected = scene.selected;
    const label = selected ? passWords(selected.name, selected.pass).label : 'Sky plot: no pass to show.';
    if (this.element.getAttribute('aria-label') !== label) this.element.setAttribute('aria-label', label);
    this.#redraw();
  }

  #redraw() {
    if (this.#frame) return;
    this.#frame = requestAnimationFrame(() => { this.#frame = 0; this.#draw(); });
  }

  #draw() {
    const width = this.element.clientWidth, height = this.element.clientHeight;
    if (!width || !height) return;
    const ctx = sized(this.#canvas, width, height);
    const { selected, up, minElevationDeg } = this.#scene;
    const cx = width / 2, cy = height / 2 + 8;
    const radius = Math.max(20, Math.min(width, height - 16) / 2 - 20);
    const at = (/** @type {number} */ az, /** @type {number} */ el) => skyPoint(az, el, cx, cy, radius);
    ctx.lineWidth = 1;
    ctx.strokeStyle = COLOURS.ring;
    for (const elevation of [0, 30, 60]) {
      ctx.beginPath();
      ctx.arc(cx, cy, radius * (90 - elevation) / 90, 0, 2 * Math.PI);
      ctx.stroke();
    }
    for (let azimuth = 0; azimuth < 360; azimuth += 45) {
      const [x, y] = at(azimuth, 0);
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(x, y);
      ctx.stroke();
    }
    if (minElevationDeg > 0) {
      ctx.setLineDash([3, 4]);
      ctx.beginPath();
      ctx.arc(cx, cy, radius * (90 - minElevationDeg) / 90, 0, 2 * Math.PI);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.font = FONT;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillStyle = COLOURS.muted;
    for (const [azimuth, text] of /** @type {[number, string][]} */ ([[0, 'N'], [90, 'E'], [180, 'S'], [270, 'W']])) {
      const [x, y] = skyPoint(azimuth, 0, cx, cy, radius + 10);
      ctx.fillText(text, x, y);
    }
    ctx.fillText('30°', cx + 14, cy - radius * 60 / 90 + 8);
    ctx.fillText('60°', cx + 14, cy - radius * 30 / 90 + 8);
    if (selected && selected.path.length > 1) {
      ctx.strokeStyle = COLOURS.selected;
      ctx.lineWidth = 2;
      ctx.beginPath();
      selected.path.forEach(([azimuth, elevation], index) => {
        const [x, y] = at(azimuth, elevation);
        if (index) ctx.lineTo(x, y); else ctx.moveTo(x, y);
      });
      ctx.stroke();
      ctx.fillStyle = COLOURS.text;
      const ends = /** @type {[number[], number | null, string, number][]} */ ([
        [selected.path[0], selected.pass.riseS, 'rise', -10],
        [selected.path[selected.path.length - 1], selected.pass.setS, 'set', 12]]);
      for (const [[azimuth, elevation], s, word, dy] of ends) {
        if (s === null) continue;
        const [x, y] = at(azimuth, elevation);
        const text = `${word} ${clockText(s)}`;
        const textWidth = ctx.measureText(text).width;
        const left = x < cx ? x - textWidth - 6 : x + 6;
        ctx.textAlign = 'left';
        haloText(ctx, text, Math.min(width - textWidth - 4, Math.max(4, left)), y + dy);
      }
    }
    if (selected) {
      ctx.textAlign = 'left';
      ctx.fillStyle = COLOURS.muted;
      ctx.fillText(passWords(selected.name, selected.pass).head, 8, 10);
    }
    this.#dots = [];
    const order = [...up].sort((a, b) => Number(a.key === selected?.key) - Number(b.key === selected?.key));
    for (const one of order) {
      const [x, y] = at(one.azimuthDeg, one.elevationDeg);
      const chosen = one.key === selected?.key;
      ctx.fillStyle = chosen ? COLOURS.selected : COLOURS.other;
      ctx.beginPath();
      ctx.arc(x, y, chosen ? 5.5 : 4, 0, 2 * Math.PI);
      ctx.fill();
      ctx.fillStyle = chosen ? COLOURS.selected : COLOURS.text;
      ctx.textAlign = 'left';
      haloText(ctx, one.name, x + 8, y - 8);
      this.#dots.push({ key: one.key, x, y });
    }
  }
}

export class PassTimeline {
  /** The view's element, which its owner places. */
  element = document.createElement('div');
  /** A press on a pass picked its satellite. @type {(key: string) => void} */
  onPick = () => {};
  /** A press on a pass, with the pass and where it lies across the view. @type {(key: string, pass: SatellitePass,
   *   xPx: number) => void} */
  onPass = () => {};

  #canvas = document.createElement('canvas');
  /** @type {TimelineRow[]} */
  #rows = [];
  /** @type {string | null} */
  #selected = null;
  #nowS = 0;
  #key = '';
  #frame = 0;
  /** @type {TimelineBlock[]} */
  #blocks = [];
  /** @type {Map<string, import('./schedule.js').PassKind> | null} */
  #kinds = null;
  /** @type {string | null} */
  #open = null;

  constructor() {
    this.element.className = 'sat-timeline';
    this.#canvas.setAttribute('role', 'img');
    this.element.append(this.#canvas);
    this.#canvas.addEventListener('click', (event) => {
      const box = this.#canvas.getBoundingClientRect();
      const x = event.clientX - box.left;
      const block = timelineBlockHit(this.#blocks, x, event.clientY - box.top);
      if (block === null) return;
      this.onPick(block.key);
      this.onPass(block.key, block.pass, x);
    });
    new ResizeObserver(() => { this.#key = ''; this.#redraw(); }).observe(this.element);
  }

  /**
   * @param {TimelineRow[]} rows
   * @param {string | null} selected
   * @param {number} nowS
   * @param {Map<string, import('./schedule.js').PassKind> | null} [kinds]  each pass's kind by passId, once a
   *   satellite is received automatically; null: none is
   * @param {string | null} [open]  the passId whose card is open
   */
  show(rows, selected, nowS, kinds = null, open = null) {
    // The line of now moves a pixel every few minutes: drawn again each minute.
    const key = JSON.stringify([rows, selected, Math.floor(nowS / 60), kinds ? [...kinds] : null, open]);
    if (key === this.#key) return;
    this.#key = key;
    this.#rows = rows;
    this.#selected = selected;
    this.#nowS = nowS;
    this.#kinds = kinds;
    this.#open = open;
    const { heightPx, shownPx } = timelineHeight(rows.length);
    // The element's borders, 1 px above and below, come on top of the rows shown.
    const height = `${heightPx}px`, shown = `${shownPx + 2}px`;
    if (this.#canvas.style.height !== height) this.#canvas.style.height = height;
    if (this.element.style.height !== shown) this.element.style.height = shown;
    const count = rows.reduce((sum, row) => sum + row.passes.length, 0);
    const label = `Timeline of the next 24 hours: ${count} ${count === 1 ? 'pass' : 'passes'} of ${rows.length} `
      + `${rows.length === 1 ? 'satellite' : 'satellites'}`
      + (kinds ? `, ${[...kinds.values()].filter((kind) => kind === 'scheduled').length} scheduled` : '')
      + '. A press on a pass selects its satellite and opens its card.';
    if (this.#canvas.getAttribute('aria-label') !== label) this.#canvas.setAttribute('aria-label', label);
    this.#redraw();
  }

  #redraw() {
    if (this.#frame) return;
    this.#frame = requestAnimationFrame(() => { this.#frame = 0; this.#draw(); });
  }

  #draw() {
    const width = this.#canvas.clientWidth;
    const { heightPx } = timelineHeight(this.#rows.length);
    if (!width) return;
    const ctx = sized(this.#canvas, width, heightPx);
    const nowS = this.#nowS;
    const rowsPx = this.#rows.length * TIMELINE.rowPx + 2;
    ctx.font = TIMELINE_FONT;
    ctx.textBaseline = 'middle';
    ctx.lineWidth = 1;
    for (const tick of hourTicks(nowS)) {
      const x = timelineX(tick.s, nowS, width);
      ctx.strokeStyle = COLOURS.ring;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, rowsPx);
      ctx.stroke();
      ctx.fillStyle = COLOURS.muted;
      ctx.textAlign = 'center';
      ctx.fillText(tick.text, x, rowsPx + TIMELINE.axisPx / 2);
    }
    if (this.#kinds) {
      const index = this.#rows.findIndex((row) => row.key === this.#selected);
      if (index >= 0) {
        ctx.fillStyle = COLOURS.row;
        ctx.fillRect(0, 2 + index * TIMELINE.rowPx, width, TIMELINE.rowPx);
      }
    }
    this.#rows.forEach((row, index) => {
      ctx.textAlign = 'left';
      ctx.fillStyle = row.key === this.#selected ? COLOURS.text : COLOURS.muted;
      const y = 2 + index * TIMELINE.rowPx + TIMELINE.rowPx / 2;
      let name = row.name;
      while (name.length > 1 && ctx.measureText(name).width > TIMELINE.labelPx - 10) name = name.slice(0, -1);
      ctx.fillText(name === row.name ? name : `${name.slice(0, -1)}…`, 6, y);
    });
    this.#blocks = timelineBlocks(this.#rows, nowS, width);
    const selectedRow = this.#rows.find((row) => row.key === this.#selected);
    const next = selectedRow?.passes[0];
    for (const block of this.#blocks) {
      const chosen = block.key === this.#selected;
      if (this.#kinds) {
        this.#drawKind(ctx, block, chosen, block.pass === next);
        continue;
      }
      ctx.fillStyle = chosen ? COLOURS.selected : COLOURS.other;
      ctx.globalAlpha = chosen && block.pass !== next ? 0.55 : 1;
      ctx.fillRect(block.x0, block.y0, block.x1 - block.x0, block.y1 - block.y0);
      ctx.globalAlpha = 1;
      if (block.pass === next) {
        ctx.strokeStyle = COLOURS.text;
        ctx.strokeRect(block.x0 - 1.5, block.y0 - 1.5, block.x1 - block.x0 + 3, block.y1 - block.y0 + 3);
      }
    }
    ctx.strokeStyle = COLOURS.now;
    ctx.beginPath();
    ctx.moveTo(TIMELINE.labelPx + 0.5, 0);
    ctx.lineTo(TIMELINE.labelPx + 0.5, rowsPx);
    ctx.stroke();
  }

  /**
   * A pass drawn by the schedule: scheduled filled in cream, skipped
   * faint and struck through, the others outlined, in blue for the
   * satellite selected; the pass whose card is open framed in blue.
   * @param {CanvasRenderingContext2D} ctx
   * @param {TimelineBlock} block
   * @param {boolean} chosen
   * @param {boolean} next
   */
  #drawKind(ctx, block, chosen, next) {
    const id = passId(block.key, block.pass);
    const kind = this.#kinds?.get(id) ?? 'other';
    const { x0, x1, y0, y1 } = block;
    if (kind === 'scheduled') {
      ctx.fillStyle = COLOURS.scheduled;
      ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
    } else if (kind === 'skipped') {
      ctx.fillStyle = COLOURS.skipped;
      ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
      ctx.strokeStyle = COLOURS.strike;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(x0 - 1, y1);
      ctx.lineTo(x1 + 1, y0);
      ctx.stroke();
      ctx.lineWidth = 1;
    } else {
      ctx.strokeStyle = chosen ? COLOURS.selected : COLOURS.other;
      ctx.strokeRect(x0 + 0.5, y0 + 0.5, Math.max(1, x1 - x0 - 1), Math.max(1, y1 - y0 - 1));
    }
    if (id === this.#open || (next && chosen)) {
      ctx.strokeStyle = id === this.#open ? COLOURS.selected : COLOURS.text;
      ctx.lineWidth = id === this.#open ? 1.5 : 1;
      ctx.strokeRect(x0 - 2, y0 - 2, x1 - x0 + 4, y1 - y0 + 4);
      ctx.lineWidth = 1;
    }
  }
}
