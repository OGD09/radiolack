/*
 * The map in a plugin's tab (docs/design/plugins.md, The map): the
 * coastlines, borders, places and airports of Natural Earth that
 * tools/build_map.py reduced into map-lines.bin and map-places.json, or,
 * over its lines, an online background's tiles, dimmed, which the server
 * fetches (tiles.py), only those in view, with its attribution; the
 * antenna with its range rings, in the colour chosen, cased over tiles,
 * and a plugin's entities, ADS-B's aircraft or APRS's stations, each
 * with the shape that its plugin names (shapes.js), hollow for an APRS
 * object, its heading, its track, as long as its plugin keeps it, and
 * its call sign. North stays up; the scale sits at the bottom left; +
 * and − joined, then back to the antenna, then Map settings, stay at the
 * right, halfway up (docs/design/map-settings.md, The buttons); Map
 * settings opens the card that its owner gives, beside them, or a sheet
 * from the bottom edge on one view (The settings in the map). The mouse drags the map, the
 * wheel zooms where it points, a double click zooms in there; a finger
 * drags it, and a flick carries on, a pinch zooms, a double tap zooms in
 * (The map on a touch screen); the arrow keys move the map and + and − zoom
 * while it has the focus. The zoom, the recentring and the arrow keys glide,
 * quick presses gathering, except under "reduce motion". A click on an
 * aircraft picks it, a tap any of the six nearest within a finger's width,
 * and a press elsewhere none: its owner
 * selects or asks which, in the foot that it fills. The satellites' map
 * (``world``) zooms out to the whole world, which it opens on and the
 * antenna's button keeps, and draws the selected satellite's ground track
 * and the circle within which it is seen, which its owner gives. It draws only when
 * something changed, as WebKitGTK paints on the processor. map.js holds its
 * geometry.
 */

import {
  CENTRE_GLIDE_MS, CHOICES_MAX, COARSE_BELOW_DEG, FLICK_SAMPLE_MS, FLICK_STOP_PX_MS, KIND_BORDER, KIND_COAST, MAX_ZOOM,
  MIN_ZOOM, PAN_GLIDE_MS, TILES_MAX_ZOOM, TILE_PX, WHEEL_GLIDE_MS, ZOOM_GLIDE_MS,
  airportShownAt, aircraftUnder, anchoredView, ancestorTile, decodeLines, decodePlaces, easeOut, fitView, flickSpeed,
  flickStep, gatheredZoom, isDoubleTap, labelsPlaced, meshStrides, meshWorld, metresPerPixel, pinchView, placeRankAt,
  project, recentringGlides, ringPoints, scaleBar, strided, tileZoom, tilesInView, trackCopies, triangleTransform,
  unproject, unrolled, viewBetween, widened, worldAt,
} from './map.js';
import { DEFAULT_RING_COLOUR, DEFAULT_UNITS, ringColour, ringDistances } from './units.js';
import { colourOf, shapeOf } from './shapes.js';
import { HALO, SCREEN, font, rgba } from './palette.js';

/** @typedef {import('./map.js').MapLayer} MapLayer */
/** @typedef {import('./map.js').MapPlace} MapPlace */
/** @typedef {import('./map.js').Track} Track */
/** @typedef {import('./map.js').MapShape} MapShape */
/** @typedef {import('./map.js').Tile} Tile */
/** @typedef {import('./map.js').View} View */
/** @typedef {import('./stream.js').AntennaPosition} AntennaPosition */

/**
 * An aircraft as the map draws it.
 * @typedef {object} MapAircraft
 * @property {string} key
 * @property {number} latitude
 * @property {number} longitude
 * @property {number | null} directionDeg  its track over the ground, or its heading
 * @property {string} label                its call sign, or its address
 * @property {string} detail               its altitude, or "ground", for the selected one
 * @property {string | null} shape         the shape that its plugin names, shapes.js
 * @property {string | null} colour        the colour that its plugin names, shapes.js
 * @property {boolean} outlined            drawn hollow: an APRS object or item, which a station places
 * @property {boolean} dimmed              drawn fainter, unless selected: an aircraft on the ground
 * @property {MapShape[]} [shapes]         drawn under it, in its colour: an AIS area notice's or route's outline
 * @property {boolean} [shapesWhenSelected]  its shapes drawn while it is selected alone: a rounded position's cell
 */

/** @typedef {{layers: MapLayer[], places: MapPlace[], airports: MapPlace[]}} MapData */

/**
 * An online background as the map draws it: its tiles' key and its attribution.
 * The tiles drawn under the map: a tile file's or the satellite's zooms,
 * null for a tile server's, from 0 to TILES_MAX_ZOOM.
 * @typedef {{key: string, attribution: string, minZoom: number | null, maxZoom: number | null}} MapBackground
 */

/** @typedef {{image: HTMLImageElement, ready: boolean, loading: boolean, failedAt: number}} TileImage */

/** @typedef {'near' | 'world' | 'far'} MapKind */

const ANTENNA_ZOOM = 7;
const FAR_MAX_ZOOM = 5;       // the closest view that fits far stations: a few hundred miles across, for one alone
const DOT_PATH = 'M0 -4 A4 4 0 0 1 0 4 A4 4 0 0 1 0 -4 Z';     // a shape that turns, without a direction
const PICK_MOUSE_PX = 12;
const PICK_TOUCH_PX = 24;
const DRAG_PX = 4;
const RING_LABEL_PX = 14;     // a range ring's label shows that far at least from the one inside it
// The range rings' opacity, their line's and their label's, faint on Natural Earth's dark background, and
// stronger over their casing, which tiles and a dark colour take.
const RING_ALPHA = { line: 0.28, label: 0.7, casedLine: 0.75, casedLabel: 1 };
const TILES_LOADING = 6;      // the tiles asked for at once, as a browser asks a server
const TILES_KEPT = 400;       // the tiles kept in memory, those drawn longest ago leaving first
const TILE_RETRY_MS = 30000;  // a tile that failed is asked for again after this, once drawn
const ANCESTOR_LEVELS = 5;    // a tile that loads shows its ancestor's part, at most this many zooms up
const DATA_RETRY_MS = 10000;  // the map's data that failed to load is asked for again after this, once the map shows
const DIMMED_ALPHA = 0.45;     // an aircraft on the ground, drawn fainter than those in the air, unless selected
const SHAPE_FILL_ALPHA = 0.12; // an area that an entity carries, filled faintly under the map's other marks
const RASTER_ALPHA = 0.9;      // an image laid on the map, over its background, which shows a little through it
const RASTER_CELL_PX = 16;     // its cells drawn, each this wide at least: zoomed out, a few large ones
const RASTER_SMALL_PX = 2048;  // its copy for a map zoomed out, this tall at most
// The map's colours, the screens' (palette.js).
const COLOURS = {
  coast: rgba(SCREEN.text, 0.42),
  border: rgba(SCREEN.text, 0.22),
  place: SCREEN.muted,
  airport: rgba(SCREEN.muted, 0.85),
  antenna: SCREEN.blue,
  track: rgba(SCREEN.text, 0.35),
  selected: SCREEN.blue,
  label: SCREEN.text,
  halo: HALO,
  lightHalo: rgba(SCREEN.text, 0.85),    // a dark ring colour's casing (units.js ringColour)
  scale: SCREEN.text,
  orbitTrack: rgba(SCREEN.blue, 0.75),   // the selected satellite's ground track, in the selection's colour
  orbitCircle: rgba(SCREEN.blue, 0.6),
  orbitFill: rgba(SCREEN.blue, 0.07),
  rasterTrack: rgba(SCREEN.blue, 0.8),   // the ground track under an image laid on the map
};
const LABEL_FONT = font(11), RING_FONT = font(10.5);
const SVG_NS = 'http://www.w3.org/2000/svg';
const ICON_PATHS = {
  plus: ['M12 5v14', 'M5 12h14'],
  minus: ['M5 12h14'],
  antenna: ['M12 12v9', 'M12 12l-4 9', 'M12 12l4 9', 'M7.5 7.5a6.4 6.4 0 0 1 9 0', 'M4.6 4.6a10.5 10.5 0 0 1 14.8 0'],
  sliders: ['M4 8h16', 'M4 16h16', 'M9 5.5v5', 'M15 13.5v5'],
};

/** @type {Promise<MapData> | null} */
let loading = null;

/**
 * The map's data, fetched once for every map of the page, and again after a failure.
 * @returns {Promise<MapData>}
 */
function loadMapData() {
  if (!loading) {
    loading = Promise.all([
      fetch('map-lines.bin').then((response) => {
        if (!response.ok) throw new Error(`map-lines.bin: ${response.status}`);
        return response.arrayBuffer();
      }),
      fetch('map-places.json').then((response) => {
        if (!response.ok) throw new Error(`map-places.json: ${response.status}`);
        return response.json();
      }),
    ]).then(([lines, places]) => ({ layers: decodeLines(lines), ...decodePlaces(places) }));
    loading.catch(() => { loading = null; });       // the next call fetches it again
  }
  return loading;
}

/**
 * @param {string} name  one of ICON_PATHS
 * @param {string} label
 */
function iconButton(name, label) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'map-button';
  b.setAttribute('aria-label', label);
  b.title = label;
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  for (const d of ICON_PATHS[/** @type {keyof typeof ICON_PATHS} */ (name)]) {
    const path = document.createElementNS(SVG_NS, 'path');
    path.setAttribute('d', d);
    svg.append(path);
  }
  b.append(svg);
  return b;
}

/**
 * An image laid on the map (docs/design/plugins.md, Meteor-M's pull
 * request 6): ``key`` names it, the same while it stays; ``url``, its PNG
 * file, ``width`` and ``height`` its size, and ``mesh``, where its pixels
 * lie.
 * @typedef {{key: string, url: string, width: number, height: number,
 *   mesh: import('./stream.js').ImageMesh}} MapRaster
 */

/**
 * An image laid on the map, as drawn: its file loaded, a smaller copy
 * for a map zoomed out, and its mesh on the world.
 * @typedef {{raster: MapRaster, image: HTMLImageElement | null, small: HTMLCanvasElement | null,
 *   world: import('./map.js').MeshWorld}} RasterDrawn
 */

export class MapView {
  /** The map's element, which its owner places. */
  element = document.createElement('div');
  /** At the map's foot, over it: what its owner says of the aircraft picked. */
  foot = document.createElement('div');
  /**
   * A press picked these aircraft, the nearest first: none, one, or, under a finger, up to six.
   * @type {(keys: string[]) => void}
   */
  onPick = () => {};

  #canvas = document.createElement('canvas');
  #note = document.createElement('p');
  #antennaButton = iconButton('antenna', 'Centre on the antenna');
  #zoomIn = iconButton('plus', 'Zoom in');
  #zoomOut = iconButton('minus', 'Zoom out');
  #settingsButton = iconButton('sliders', 'Map settings');
  /** @type {HTMLElement | null} */
  #settings = null;         // the card that Map settings opens, which the owner gives
  #scrim = document.createElement('div');     // under the card, on one view, where it is a sheet
  #credit = document.createElement('p');
  #legend = document.createElement('ul');     // what the entities' colours and shapes mean, FT8 and WSPR's
  #legendKey = '';
  /** @type {MapBackground | null} */
  #background = null;
  /** @type {Map<string, TileImage>} */
  #tileImages = new Map();
  #tilesLoading = 0;
  /** @type {MapData | null} */
  #data = null;
  #dataRetry = false;       // the map's data failed to load a while ago: the next drawing asks for it again
  /** @type {AntennaPosition | null} */
  #antenna = null;
  /** @type {import('./units.js').DistanceUnit} */
  #distanceUnit = DEFAULT_UNITS.distance;
  /** @type {import('./units.js').RingChoice} */
  #rings = 'auto';
  /** @type {import('./units.js').RingColourName} */
  #ringColour = DEFAULT_RING_COLOUR;
  #dim = 0.45;              // how much the tiles darken under the drawing, from 0 to 1
  /** @type {'name' | 'altitude' | 'none'} */
  #labels = 'name';         // the names, the names with their altitude, or the selected entity's alone
  #trackS = Infinity;       // how long the tracks drawn last, in seconds
  #clockOffset = 0;         // the tracks' clock less the wall clock, in seconds: a recording's, decoded
  /** @type {MapAircraft[]} */
  #aircraft = [];
  #aircraftDrawn = '';      // what the aircraft and their tracks draw: setAircraft draws again when it changes
  /** @type {number[][][]} */
  #orbitTrack = [];         // the selected satellite's ground track, its parts between the antimeridian's crossings
  /** @type {number[][][]} */
  #orbitCircle = [];        // the circle within which it is seen, in parts too
  #world = false;           // the satellites' map: the whole world at the widest and from the antenna
  /** @type {RasterDrawn | null} */
  #raster = null;           // an image laid on the map, a Meteor-M pass
  #rasterFit = false;       // the view fits the image laid on it once the map shows
  #layer = document.createElement('canvas');      // where the image is warped before it is laid, at once
  #minZoom = MIN_ZOOM;
  #far = false;             // entities hundreds of miles away, NAVTEX's stations or ACARS's aircraft: the view shows all
  /** @type {Map<MapKind, {x: number, y: number, zoom: number, placed: boolean}>} */
  #views = new Map();       // the view that each other kind of map left, which it finds again
  /** @type {Map<string, Path2D>} */
  #paths = new Map();
  /** @type {Map<string, Track>} */
  #tracks = new Map();
  /** @type {string | null} */
  #selected = null;
  /** @type {{x: number, y: number, zoom: number}} */
  #view = { x: 0.5, y: 0.5, zoom: MIN_ZOOM };
  #placed = false;          // the view was placed on the antenna, or moved by the user: until then it fits the aircraft
  #frame = 0;
  /** @type {{key: string, px: number, py: number}[]} */
  #drawn = [];
  /** @type {{id: number, t: number, x: number, y: number, moved: boolean, view: {x: number, y: number}} | null} */
  #press = null;            // the one pointer down, which drags the map, or picks if it did not move
  /** @type {Map<number, {x: number, y: number}>} */
  #pointers = new Map();    // the pointers down, two at most
  /** @type {{view: {x: number, y: number, zoom: number}, from: {x: number, y: number, d: number}} | null} */
  #pinch = null;
  /** @type {{t: number, x: number, y: number} | null} */
  #lastTap = null;          // where the latest tap was, and when its finger lifted
  #lastPointerType = 'mouse';
  /**
   * The view's glide to ``to``, eased over ``ms``: a zoom keeps ``world`` under (ax, ay); a pan or a recentring,
   * without ``world``, moves evenly between the views.
   * @type {{from: View, to: View, start: number, ms: number, world: {x: number, y: number} | null,
   *   ax: number, ay: number} | null}
   */
  #glide = null;
  /** @type {{vx: number, vy: number, t: number} | null} */
  #flick = null;            // a finger's flick carrying the map on, in px a ms
  /** @type {{t: number, x: number, y: number}[]} */
  #trail = [];              // a finger's drag's latest points, for its flick
  #reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

  constructor() {
    this.element.className = 'map';
    this.element.tabIndex = 0;
    this.element.setAttribute('role', 'application');
    this.element.setAttribute('aria-roledescription', 'map');
    this.setNames('aircraft');
    this.#canvas.setAttribute('aria-hidden', 'true');
    this.#note.className = 'map-note note';
    this.#note.textContent = 'Loading the map…';
    const controls = document.createElement('div');
    controls.className = 'map-controls';
    this.#zoomIn.addEventListener('click', () => this.#zoomBy(1));
    this.#zoomOut.addEventListener('click', () => this.#zoomBy(-1));
    this.#antennaButton.addEventListener('click', () => this.#centreOnAntenna(CENTRE_GLIDE_MS));
    const zoom = document.createElement('div');
    zoom.className = 'map-group';
    zoom.setAttribute('role', 'group');
    zoom.setAttribute('aria-label', 'Zoom');
    zoom.append(this.#zoomIn, this.#zoomOut);
    const antenna = document.createElement('div');
    antenna.className = 'map-group';
    antenna.append(this.#antennaButton);
    const settings = document.createElement('div');
    settings.className = 'map-group';
    settings.append(this.#settingsButton);
    this.#settingsButton.setAttribute('aria-expanded', 'false');
    this.#settingsButton.addEventListener('click', () => this.#showSettings(!this.#settingsShown()));
    controls.append(zoom, antenna, settings);
    this.#scrim.className = 'sheet-scrim map-scrim';
    this.#scrim.hidden = true;
    // The scrim takes the press that closes the sheet, on its click, as the pane's scrims do (pane.js).
    this.#scrim.addEventListener('pointerdown', (event) => event.preventDefault());
    this.#scrim.addEventListener('click', () => this.#showSettings(false));
    this.#credit.className = 'map-credit';
    this.#credit.textContent = 'Natural Earth';
    this.foot.className = 'map-foot';
    this.foot.hidden = true;
    this.#legend.className = 'map-legend';
    this.#legend.hidden = true;
    this.element.append(this.#canvas, controls, this.#note, this.#legend, this.#credit, this.foot);

    this.#canvas.addEventListener('pointerdown', (event) => this.#pointerDown(event));
    this.#canvas.addEventListener('pointermove', (event) => this.#pointerMove(event));
    this.#canvas.addEventListener('pointerup', (event) => this.#pointerUp(event));
    this.#canvas.addEventListener('pointercancel', (event) => this.#pointerCancel(event));
    // After a pointerup, which forgot the pointer already, or when the browser took it back without a pointercancel.
    this.#canvas.addEventListener('lostpointercapture', (event) => this.#pointerCancel(event));
    this.#canvas.addEventListener('wheel', (event) => this.#wheel(event), { passive: false });
    this.#canvas.addEventListener('dblclick', (event) => {
      event.preventDefault();
      if (this.#lastPointerType !== 'mouse') return;      // a finger's double tap zoomed in already
      const { x, y } = this.#local(event);
      this.#zoomBy(1, x, y);
    });
    this.element.addEventListener('keydown', (event) => this.#key(event));
    new ResizeObserver(() => this.#redraw()).observe(this.element);
    this.#syncAntennaButton();
    this.#loadData();
  }

  /**
   * Fetch the map's data; after a failure, which the note says, the first drawing once DATA_RETRY_MS have passed
   * asks for it again: the page has one map, which would otherwise stay without its lines until it loads again.
   */
  #loadData() {
    loadMapData().then((data) => {
      this.#data = data;
      this.#note.hidden = true;
      this.#redraw();
    }, (error) => {
      this.#note.textContent = `The map could not load: ${error instanceof Error ? error.message : error}`;
      setTimeout(() => {
        this.#dataRetry = true;
        this.#redraw();
      }, DATA_RETRY_MS);
    });
  }

  /**
   * The distance unit of the range rings and the scale, and the rings' step and colour.
   * @param {import('./units.js').DistanceUnit} unit
   * @param {import('./units.js').RingChoice} rings
   * @param {import('./units.js').RingColourName} colour
   */
  setDistances(unit, rings, colour) {
    if (unit === this.#distanceUnit && rings === this.#rings && colour === this.#ringColour) return;
    this.#distanceUnit = unit;
    this.#rings = rings;
    this.#ringColour = colour;
    this.#redraw();
  }

  /**
   * How the map draws its background and its entities (map-settings.md, Three more settings).
   * @param {number} dim  how much the tiles darken, from 0 to 1
   * @param {'name' | 'altitude' | 'none'} labels  the names, each with its altitude where it covers no other label,
   *   or the selected entity's alone
   * @param {number} trackS  how long the tracks drawn last, in seconds, 0 for none
   */
  setDisplay(dim, labels, trackS) {
    if (dim === this.#dim && labels === this.#labels && trackS === this.#trackS) return;
    this.#dim = dim;
    this.#labels = labels;
    this.#trackS = trackS;
    this.#redraw();
  }

  /**
   * What the map draws, for its accessible name: the plugin shown's entities, such as
   * "aircraft" or "stations"; the name is written only when it changes.
   * @param {string} several
   */
  setNames(several) {
    const label = `Map of the ${several}. The arrow keys move it, + and − zoom; `
      + 'a press on one in the list selects it and centres the map on it.';
    if (this.element.getAttribute('aria-label') !== label) this.element.setAttribute('aria-label', label);
  }

  /**
   * The legend at the map's top left, which its owner gives: each item a
   * swatch in its colour, or a shape's path in its colour over the halo,
   * and its label; none hides it. Written only when it changes.
   * @param {{label: string, colour: string, path: string}[]} items
   */
  setLegend(items) {
    const key = JSON.stringify(items);
    if (key === this.#legendKey) return;
    this.#legendKey = key;
    this.#legend.replaceChildren(...items.map((item) => {
      const li = document.createElement('li');
      const svg = document.createElementNS(SVG_NS, 'svg');
      svg.setAttribute('viewBox', '-8 -8 16 16');
      svg.setAttribute('aria-hidden', 'true');
      const mark = document.createElementNS(SVG_NS, item.path ? 'path' : 'rect');
      if (item.path) mark.setAttribute('d', item.path);
      else for (const [name, value] of [['x', '-6'], ['y', '-1.5'], ['width', '12'], ['height', '3'], ['rx', '1']]) {
        mark.setAttribute(name, value);
      }
      mark.setAttribute('fill', item.colour);
      mark.setAttribute('stroke', COLOURS.halo);
      mark.setAttribute('stroke-width', '1.5');
      mark.setAttribute('paint-order', 'stroke');
      svg.append(mark);
      li.append(svg, item.label);
      return li;
    }));
    this.#legend.hidden = !items.length;
  }

  /** @param {AntennaPosition | null} position */
  setAntenna(position) {
    const before = this.#antenna;
    this.#antenna = position;
    this.#syncAntennaButton();
    // A position set for the first time, or moved, brings the view there unless the user placed it.
    if (position && (!before || before.latitude !== position.latitude || before.longitude !== position.longitude)) {
      if (!this.#far && (!this.#placed || !before)) this.#centreOnAntenna(0);
    }
    this.#redraw();
  }

  /**
   * The background: a tile server's or a tile file's tiles over Natural
   * Earth's lines, or those lines alone with null.
   * @param {MapBackground | null} background
   */
  setBackground(background) {
    const before = this.#background;
    if (before?.key === background?.key && before?.attribution === background?.attribution
      && before?.minZoom === background?.minZoom && before?.maxZoom === background?.maxZoom) return;
    if (before?.key !== background?.key) this.#tileImages.clear();
    this.#background = background;
    this.#syncCredit();
    this.#redraw();
  }

  /** The attribution of what the view draws: Natural Earth's in a view wider than a tile file's zooms. */
  #syncCredit() {
    const background = this.#tileZoom(this.#view.zoom) === null ? null : this.#background;
    const credit = background ? background.attribution : 'Natural Earth';
    if (this.#credit.textContent !== credit) this.#credit.textContent = credit;
    if (this.#credit.classList.contains('over-tiles') !== Boolean(background)) {
      this.#credit.classList.toggle('over-tiles', Boolean(background));
    }
  }

  /**
   * The tiles' zoom for the view's, a tile file's or the satellite's
   * deepest past it; null without tiles, or in a view wider than a tile
   * file's widest zoom,
   * where Natural Earth's lines and places show alone.
   * @param {number} zoom
   */
  #tileZoom(zoom) {
    const background = this.#background;
    if (!background) return null;
    const z = Math.min(tileZoom(zoom), background.maxZoom ?? TILES_MAX_ZOOM);
    return z < (background.minZoom ?? 0) ? null : z;
  }

  /**
   * The deepest zoom: deeper over tiles, which show more; past a tile
   * file's or the satellite's deepest, their tiles are enlarged.
   */
  #maxZoom() {
    return this.#background ? TILES_MAX_ZOOM : MAX_ZOOM;
  }

  /**
   * The entities to draw, and their tracks, which their owner keeps for each
   * plugin (map.js, keepTracks): drawn again only when what they draw
   * changed, a track's oldest point leaving its time included.
   * @param {MapAircraft[]} aircraft  those with a position
   * @param {Map<string, Track>} tracks
   * @param {number | null} [nowS]  the tracks' clock, a recording's that its plugin decodes; null: the wall clock
   */
  setAircraft(aircraft, tracks, nowS = null) {
    this.#aircraft = aircraft;
    this.#tracks = tracks;
    this.#clockOffset = nowS === null ? 0 : nowS - Date.now() / 1000;
    const ends = this.#tracksShown().map((track) => [track.length, track[track.length - 1].s]);
    const drawn = JSON.stringify([aircraft, ends]);
    if (drawn === this.#aircraftDrawn) return;
    this.#aircraftDrawn = drawn;
    if (!this.#placed && !this.#antenna) this.#fit();
    this.#redraw();
  }

  /**
   * Which kind of map this is: ``near``, the aircraft's and the stations',
   * which opens on the antenna; ``world``, the satellites', which zooms out
   * to the whole world, opens on it and keeps its zoom when it centres the
   * antenna; or ``far``, NAVTEX's and ACARS's, which shows its stations or
   * its aircraft and the antenna together until the user moves it, and keeps
   * its zoom too. Each finds its view again as it comes back; the
   * satellites' orbit goes with the change.
   * @param {MapKind} kind
   */
  setKind(kind) {
    const before = this.#world ? 'world' : this.#far ? 'far' : 'near';
    if (kind === before) return;
    this.#stopMotion();
    this.#views.set(before, { ...this.#view, placed: this.#placed });
    this.#world = kind === 'world';
    this.#far = kind === 'far';
    this.#minZoom = this.#world ? 0 : MIN_ZOOM;
    const left = this.#views.get(kind);
    if (left) {
      const { placed, ...view } = left;
      this.#view = view;
      this.#placed = placed;
    } else {
      this.#view = { x: 0.5, y: 0.5, zoom: this.#minZoom };
      this.#placed = false;
    }
    // The aircraft's map, never shown yet, opens on the antenna as it would have.
    if (kind === 'near' && !this.#placed && this.#antenna) this.#centreOnAntenna(0);
    this.#orbitTrack = [];
    this.#orbitCircle = [];
    this.#syncAntennaButton();
    this.#redraw();
  }

  /**
   * The selected satellite's ground track and the circle within which it is
   * seen, each in parts of [latitude, longitude] points between the
   * antimeridian's crossings (satelliteviews.js), drawn under the entities;
   * empty for none.
   * @param {number[][][]} track
   * @param {number[][][]} circle
   */
  setOrbit(track, circle) {
    if (JSON.stringify([track, circle]) === JSON.stringify([this.#orbitTrack, this.#orbitCircle])) return;
    this.#orbitTrack = track;
    this.#orbitCircle = circle;
    this.#redraw();
  }

  /**
   * An image laid on the map, under its marks and over its background,
   * warped by its mesh, with the ground track under it; null for none. A
   * new image fits the view to it.
   * @param {MapRaster | null} raster
   */
  setRaster(raster) {
    const now = this.#raster?.raster ?? null;
    if (raster === null ? now === null
      : now !== null && now.key === raster.key && now.url === raster.url) return;
    if (!raster) {
      this.#raster = null;
      this.#redraw();
      return;
    }
    const world = meshWorld(raster.mesh);
    /** @type {RasterDrawn} */
    const drawn = { raster, image: null, small: null, world };
    if (!now || now.key !== raster.key) this.#rasterFit = world.box !== null;
    this.#raster = drawn;
    const image = new Image();
    image.onload = () => {
      if (this.#raster !== drawn) return;
      drawn.image = image;
      drawn.small = smallCopy(image);
      this.#redraw();
    };
    image.src = raster.url;
    this.#redraw();
  }

  /** @param {string | null} key */
  select(key) {
    if (key === this.#selected) return;
    this.#selected = key;
    this.#redraw();
  }

  /**
   * Centre the view on an aircraft, zooming in to the antenna's zoom at least: in
   * the part of the map that its foot, if shown, leaves clear. On a map of
   * far stations, the view moves only to one out of sight, its zoom kept.
   * @param {string} key
   */
  centreOn(key) {
    const one = this.#aircraft.find((aircraft) => aircraft.key === key);
    if (!one) return;
    const { x, y } = project(one.latitude, one.longitude);
    if (this.#far && this.#inSight(x, y)) return;
    const zoom = Math.max(this.#view.zoom, this.#antennaZoom());
    const covered = this.foot.hidden ? 0 : Math.max(0, this.element.clientHeight - this.foot.offsetTop);
    this.#recentre({ x, y: Math.max(0, Math.min(1, y + covered / 2 / (TILE_PX * 2 ** zoom))), zoom }, CENTRE_GLIDE_MS);
  }

  /**
   * The card that Map settings opens, placed in the map, hidden until then: its close button, marked ``data-close``,
   * Escape, a press on Map settings again or on the scrim close it, and the focus goes back to the button. A press on
   * its text keeps the focus in it, which would otherwise go to the map behind, deaf to Escape for the card, and no
   * key pressed in it reaches the window's shortcuts.
   * @param {HTMLElement} card
   */
  setSettings(card) {
    if (this.#settings === card) return;
    this.#settings?.remove();
    this.#settings = card;
    card.hidden = true;
    card.tabIndex = -1;
    this.#settingsButton.setAttribute('aria-controls', card.id);
    card.addEventListener('click', (event) => {
      if (/** @type {Element} */ (event.target).closest('[data-close]')) this.#showSettings(false);
    });
    card.addEventListener('keydown', (event) => {
      // The card keeps every key, its fields' and buttons' included: the window's shortcuts, which would tune, zoom
      // or change the mode behind it, never see them, and the menu, if open, stays on Escape.
      event.stopPropagation();
      if (event.key === 'Escape') this.#showSettings(false);
    });
    this.element.append(this.#scrim, card);
  }

  #settingsShown() {
    return !!this.#settings && !this.#settings.hidden;
  }

  /**
   * @param {boolean} show
   */
  #showSettings(show) {
    const card = this.#settings;
    if (!card || show === this.#settingsShown()) return;
    card.hidden = !show;
    this.#scrim.hidden = !show;
    this.#settingsButton.setAttribute('aria-expanded', String(show));
    if (show) {
      // On a touch screen a field would bring the keyboard up over the sheet: the focus goes to its close button.
      const first = /** @type {HTMLElement | null} */ (card.querySelector(window.matchMedia('(pointer: coarse)').matches
        ? '[data-close]' : 'select:not(:disabled), input:not([readonly])'));
      first?.focus();
    } else if (card.contains(document.activeElement) || document.activeElement === document.body) {
      this.#settingsButton.focus();
    }
  }

  #syncAntennaButton() {
    const label = this.#antenna ? 'Centre on the antenna'
      : 'Centre on the antenna: set its position in Map settings first';
    this.#antennaButton.disabled = !this.#antenna;
    this.#antennaButton.setAttribute('aria-label', label);
    this.#antennaButton.title = label;
  }

  /** @param {number} ms  the glide's length, 0 to move at once */
  #centreOnAntenna(ms) {
    if (!this.#antenna) return;
    if (this.#world && !this.element.clientWidth) return;     // placed at its first drawing, once its width is known
    const { x, y } = project(this.#antenna.latitude, this.#antenna.longitude);
    this.#recentre({ x, y, zoom: this.#antennaZoom() }, ms);
  }

  /**
   * The zoom that the antenna's button brings: ANTENNA_ZOOM, or on the
   * satellites' map the one where the world's width fills the map's, which
   * the button keeps when the user zoomed in further; on a map of far
   * stations, the view's own.
   */
  #antennaZoom() {
    if (this.#far) return this.#view.zoom;
    if (!this.#world) return ANTENNA_ZOOM;
    const widthPx = this.element.clientWidth;
    const whole = widthPx > 0 ? Math.max(this.#minZoom, Math.log2(widthPx / TILE_PX)) : this.#minZoom;
    return this.#placed ? Math.max(whole, this.#view.zoom) : whole;
  }

  /**
   * Whether a point of the world lies in the view.
   * @param {number} x
   * @param {number} y
   */
  #inSight(x, y) {
    const scale = TILE_PX * 2 ** this.#view.zoom;
    const dx = x - this.#view.x;
    return Math.abs(dx - Math.round(dx)) * scale < this.element.clientWidth / 2
      && Math.abs(y - this.#view.y) * scale < this.element.clientHeight / 2;
  }

  /**
   * Bring the view to ``to``: gliding for ``ms`` when it lies near enough, at once otherwise.
   * @param {View} to
   * @param {number} ms
   */
  #recentre(to, ms) {
    this.#placed = true;
    const near = recentringGlides(this.#view, to, this.element.clientWidth);
    this.#glideTo({ ...to, zoom: Math.min(to.zoom, this.#maxZoom()) }, near ? ms : 0);
  }

  /**
   * Glide the view to ``to`` over ``ms``, or move it at once with 0 or
   * under "reduce motion"; a flick stops.
   * @param {View} to
   * @param {number} ms
   * @param {{world: {x: number, y: number}, ax: number, ay: number}} [anchor]  a zoom's point that stays put
   */
  #glideTo(to, ms, anchor) {
    this.#advance(performance.now());       // from where the view is now, which a slow frame may not have drawn
    this.#flick = null;
    if (ms <= 0 || this.#reduceMotion.matches) {
      this.#glide = null;
      this.#view = to;
    } else {
      this.#glide = { from: { ...this.#view }, to, start: performance.now(), ms, world: anchor?.world ?? null,
        ax: anchor?.ax ?? 0, ay: anchor?.ay ?? 0 };
    }
    this.#redraw();
  }

  /** A press stops the view where it is now, which a slow frame may not have drawn yet. */
  #stopMotion() {
    this.#advance(performance.now());
    this.#glide = null;
    this.#flick = null;
  }

  /**
   * Move the view along its glide or its flick to ``now``.
   * @param {number} now  in ms
   * @returns {boolean} whether it still moves
   */
  #advance(now) {
    const glide = this.#glide;
    if (glide) {
      const share = easeOut((now - glide.start) / glide.ms);
      if (share >= 1) {
        this.#view = glide.to;
        this.#glide = null;
      } else if (glide.world) {
        const zoom = glide.from.zoom + (glide.to.zoom - glide.from.zoom) * share;
        this.#view = anchoredView(glide.world, glide.ax, glide.ay, zoom, this.element.clientWidth,
          this.element.clientHeight);
      } else {
        this.#view = viewBetween(glide.from, glide.to, share);
      }
    }
    const flick = this.#flick;
    if (flick) {
      const step = flickStep(flick, now - flick.t);
      const scale = TILE_PX * 2 ** this.#view.zoom;
      const before = this.#view;
      this.#view = { ...before, x: this.#clampX(before.x - step.dx / scale),
        y: Math.max(0, Math.min(1, before.y - step.dy / scale)) };
      // It stops once slow, or held at the world's edges.
      const held = this.#view.x === before.x && this.#view.y === before.y && (step.dx !== 0 || step.dy !== 0);
      this.#flick = Math.hypot(step.vx, step.vy) < FLICK_STOP_PX_MS || held ? null : { vx: step.vx, vy: step.vy, t: now };
    }
    return this.#glide !== null || this.#flick !== null;
  }

  /**
   * The view that shows every aircraft, until the user moves it: no glide runs then, as each starts from a move of
   * the user's, or from the antenna, which places the view.
   */
  #fit() {
    const width = this.element.clientWidth;
    const height = this.element.clientHeight;
    if (!width || !height) return;
    if (this.#world) {
      this.#placeWorld();
      return;
    }
    const points = this.#aircraft.map((one) => project(one.latitude, one.longitude));
    if (!this.#far) {
      const view = fitView(points, width, height);
      if (view) this.#view = view;
      return;
    }
    // With the antenna, and the shorter way round the world from it.
    if (this.#antenna) points.unshift(project(this.#antenna.latitude, this.#antenna.longitude));
    const view = fitView(points.map(({ x, y }) => ({ x: x - Math.round(x - points[0].x), y })), width, height,
      FAR_MAX_ZOOM);
    if (view) this.#view = { ...view, x: view.x - Math.floor(view.x) };
  }

  /**
   * The view that shows the whole image laid on the map, once, as a new one comes: the user moves it from there.
   * @param {number} width
   * @param {number} height
   */
  #fitRaster(width, height) {
    this.#rasterFit = false;
    const box = this.#raster?.world.box;
    if (!box) return;
    const view = fitView([{ x: box.left, y: box.top }, { x: box.right, y: box.bottom }], width, height, 8);
    if (!view) return;
    this.#stopMotion();
    this.#view = { ...view, x: view.x - Math.floor(view.x) };
    this.#placed = true;
  }

  /** The satellites' map's first view: the world's width, centred on the antenna, or on the equator without it. */
  #placeWorld() {
    const at = this.#antenna ? project(this.#antenna.latitude, this.#antenna.longitude) : { x: 0.5, y: 0.5 };
    this.#view = { ...at, zoom: this.#antennaZoom() };
    this.#placed = true;
  }

  /**
   * Zoom by ``steps`` from the zoom aimed at, so that quick presses gather,
   * gliding there over ``ms``.
   * @param {number} steps   whole zoom levels, or fractions from the wheel
   * @param {number} [px]    the point that stays put, by default the centre
   * @param {number} [py]
   * @param {number} [ms]
   */
  #zoomBy(steps, px, py, ms = ZOOM_GLIDE_MS) {
    const width = this.element.clientWidth;
    const height = this.element.clientHeight;
    this.#advance(performance.now());
    const glide = this.#glide;
    const aimed = glide ? glide.to : this.#view;
    const zoom = gatheredZoom(aimed.zoom, steps, this.#minZoom, this.#maxZoom());
    if (zoom === aimed.zoom) return;
    const ax = px ?? width / 2;
    const ay = py ?? height / 2;
    // The world point under (ax, ay) in the view aimed at stays there, so that a recentring under way still ends
    // where it was going. The glide keeps it under (ax, ay) all along when the view shown holds it there already: no
    // glide, or a zoom's about the same point; otherwise it moves evenly to the zoom aimed at.
    const world = worldAt(aimed, ax, ay, width, height);
    const anchored = !glide || (glide.world !== null && glide.ax === ax && glide.ay === ay);
    this.#placed = true;
    this.#glideTo(anchoredView(world, ax, ay, zoom, width, height), ms, anchored ? { world, ax, ay } : undefined);
  }

  /**
   * Move by (dx, dy) from the view aimed at, gliding: a key held adds a move each time it repeats.
   * @param {number} dx  pixels
   * @param {number} dy
   */
  #panBy(dx, dy) {
    const aimed = this.#glide ? this.#glide.to : this.#view;
    const scale = TILE_PX * 2 ** aimed.zoom;
    this.#placed = true;
    this.#glideTo({ ...aimed, x: this.#clampX(aimed.x + dx / scale), y: Math.max(0, Math.min(1, aimed.y + dy / scale)) },
      PAN_GLIDE_MS);
  }

  /** @param {number} x */
  #clampX(x) {
    return Math.max(0, Math.min(1, x));
  }

  /** @param {MouseEvent} event */
  #local(event) {
    const box = this.#canvas.getBoundingClientRect();
    return { x: event.clientX - box.left, y: event.clientY - box.top };
  }

  /** The two pointers' midpoint and the distance between them. */
  #span() {
    const [a, b] = this.#pointers.values();
    return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, d: Math.hypot(a.x - b.x, a.y - b.y) };
  }

  /** @param {PointerEvent} event */
  #pointerDown(event) {
    // A pointer that the canvas no longer captures lifted unseen, its canvas taken out of the page for instance, where
    // its lostpointercapture went to the document: forgotten, with its gesture.
    for (const id of [...this.#pointers.keys()]) {
      if (this.#canvas.hasPointerCapture(id)) continue;
      this.#pointers.delete(id);
      this.#press = null;
      this.#pinch = null;
      this.#trail = [];
    }
    // A mouse's other buttons, and a third finger, do nothing.
    if (event.button !== 0 || this.#pointers.has(event.pointerId) || this.#pointers.size >= 2) return;
    this.#lastPointerType = event.pointerType;
    this.#canvas.setPointerCapture(event.pointerId);
    this.#stopMotion();
    const point = this.#local(event);
    this.#pointers.set(event.pointerId, point);
    this.#trail = [];
    if (this.#pointers.size === 2) {
      // A pinch: neither finger's lift picks.
      this.#press = null;
      this.#pinch = { view: { ...this.#view }, from: this.#span() };
    } else {
      this.#press = { id: event.pointerId, t: event.timeStamp, ...point, moved: false,
        view: { x: this.#view.x, y: this.#view.y } };
    }
  }

  /** @param {PointerEvent} event */
  #pointerMove(event) {
    if (!this.#pointers.has(event.pointerId)) return;
    const { x, y } = this.#local(event);
    this.#pointers.set(event.pointerId, { x, y });
    if (this.#pinch) {
      this.#view = pinchView(this.#pinch.view, this.#pinch.from, this.#span(),
        this.element.clientWidth, this.element.clientHeight, this.#maxZoom(), this.#minZoom);
      this.#placed = true;
      this.#redraw();
      return;
    }
    const press = this.#press;
    if (!press || press.id !== event.pointerId) return;
    if (!press.moved && Math.hypot(x - press.x, y - press.y) < DRAG_PX) return;
    press.moved = true;
    if (event.pointerType !== 'mouse') {
      this.#trail.push({ t: event.timeStamp, x, y });
      while (this.#trail.length > 2 && event.timeStamp - this.#trail[0].t > FLICK_SAMPLE_MS) this.#trail.shift();
    }
    const scale = TILE_PX * 2 ** this.#view.zoom;
    this.#view = { ...this.#view, x: this.#clampX(press.view.x - (x - press.x) / scale),
      y: Math.max(0, Math.min(1, press.view.y - (y - press.y) / scale)) };
    this.#placed = true;
    this.#redraw();
  }

  /** @param {PointerEvent} event */
  #pointerUp(event) {
    if (!this.#pointers.delete(event.pointerId)) return;
    if (this.#pinch) {
      this.#pinch = null;
      // The finger left drags on from where it is, and its lift picks nothing.
      const [left] = this.#pointers;
      if (left) {
        const [id, { x, y }] = left;
        this.#press = { id, t: event.timeStamp, x, y, moved: true, view: { x: this.#view.x, y: this.#view.y } };
        this.#trail = [];
      }
      return;
    }
    const press = this.#press;
    if (!press || press.id !== event.pointerId) return;
    this.#press = null;
    if (press.moved) {
      // A finger lifted while moving carries the map on.
      const speed = event.pointerType === 'mouse' || this.#reduceMotion.matches ? null
        : flickSpeed(this.#trail, event.timeStamp);
      this.#trail = [];
      if (speed) {
        this.#flick = { ...speed, t: performance.now() };
        this.#redraw();
      }
      return;
    }
    const finger = event.pointerType !== 'mouse';
    if (finger) {
      if (isDoubleTap(this.#lastTap, { t: press.t, x: press.x, y: press.y })) {
        this.#lastTap = null;
        this.#zoomBy(1, press.x, press.y);
        return;
      }
      this.#lastTap = { t: event.timeStamp, x: press.x, y: press.y };
    }
    const keys = aircraftUnder(this.#drawn, press.x, press.y, finger ? PICK_TOUCH_PX : PICK_MOUSE_PX);
    this.onPick(keys.slice(0, finger ? CHOICES_MAX : 1));
  }

  /** @param {PointerEvent} event  the browser took the pointer back: what it did stays, and nothing picks */
  #pointerCancel(event) {
    if (!this.#pointers.delete(event.pointerId)) return;
    this.#press = null;
    this.#pinch = null;
    this.#trail = [];
  }

  /** @param {WheelEvent} event */
  #wheel(event) {
    event.preventDefault();
    const lines = event.deltaMode === 1 ? event.deltaY * 33 : event.deltaMode === 2 ? event.deltaY * 400 : event.deltaY;
    const { x, y } = this.#local(event);
    this.#zoomBy(Math.max(-1, Math.min(1, -lines / 240)), x, y, WHEEL_GLIDE_MS);
  }

  /** @param {KeyboardEvent} event */
  #key(event) {
    // The map's keys, there and on the buttons that move it, which a click focuses; on Map settings, as after its
    // card closes, the window's shortcuts work, and the card keeps its own keys.
    const buttons = [this.#zoomIn, this.#zoomOut, this.#antennaButton];
    const target = /** @type {HTMLElement} */ (event.target);
    if ((target !== this.element && !buttons.includes(/** @type {HTMLButtonElement} */ (target)))
      || event.altKey || event.ctrlKey || event.metaKey) return;
    const width = this.element.clientWidth;
    const height = this.element.clientHeight;
    const moves = /** @type {Record<string, [number, number]>} */ ({
      ArrowLeft: [-width / 4, 0], ArrowRight: [width / 4, 0], ArrowUp: [0, -height / 4], ArrowDown: [0, height / 4],
    });
    if (moves[event.key]) this.#panBy(...moves[event.key]);
    else if (event.key === '+' || event.key === '=') this.#zoomBy(1);
    else if (event.key === '-' || event.key === '_') this.#zoomBy(-1);
    else return;
    event.preventDefault();
    event.stopPropagation();       // the spectrum's own keys stay with the spectrum
  }

  #redraw() {
    if (this.#frame) return;
    this.#frame = requestAnimationFrame(() => {
      this.#frame = 0;
      this.#draw();
    });
  }

  #draw() {
    const width = this.element.clientWidth;
    const height = this.element.clientHeight;
    if (!width || !height) {                // hidden: drawn again once shown, where its glide ended
      if (this.#glide) this.#view = this.#glide.to;
      this.#glide = null;
      this.#flick = null;
      return;
    }
    if (this.#dataRetry) {
      this.#dataRetry = false;
      this.#loadData();
    }
    const moving = this.#advance(performance.now());
    if (this.#world && !this.#placed) this.#placeWorld();
    if (this.#rasterFit) this.#fitRaster(width, height);
    if (!this.#placed && this.#aircraft.length) this.#fit();      // the size it needs is known now
    const ratio = window.devicePixelRatio || 1;
    const canvas = this.#canvas;
    if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
    }
    const ctx = /** @type {CanvasRenderingContext2D} */ (canvas.getContext('2d'));
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const maxZoom = this.#maxZoom();
    // Deeper than the offline map goes, once an online background left.
    if (this.#view.zoom > maxZoom) this.#view = { ...this.#view, zoom: maxZoom };
    const { x: cx, y: cy, zoom } = this.#view;
    // + and − dim at the zoom's limits, the zoom aimed at, through aria-disabled, which leaves a focused button its
    // focus.
    const aimed = this.#glide ? this.#glide.to.zoom : zoom;
    for (const [button, limit] of /** @type {[HTMLButtonElement, boolean][]} */ ([
      [this.#zoomIn, aimed >= maxZoom], [this.#zoomOut, aimed <= this.#minZoom]])) {
      if ((button.getAttribute('aria-disabled') === 'true') !== limit) button.setAttribute('aria-disabled', String(limit));
    }
    const scale = TILE_PX * 2 ** zoom;
    const left = cx - width / 2 / scale;
    const top = cy - height / 2 / scale;
    const tileZ = this.#tileZoom(zoom);
    const right = cx + width / 2 / scale;
    const bottom = cy + height / 2 / scale;
    /** @param {number} wx @param {number} wy */
    const at = (wx, wy) => [(wx - left) * scale, (wy - top) * scale];
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    if (this.#data) {
      const coarse = (right - left) * 360 > COARSE_BELOW_DEG;
      for (const layer of this.#data.layers) {
        if (layer.coarse !== coarse) continue;
        ctx.strokeStyle = layer.kind === KIND_COAST ? COLOURS.coast : COLOURS.border;
        ctx.lineWidth = 1;
        ctx.setLineDash(layer.kind === KIND_BORDER ? [4, 3] : []);
        ctx.beginPath();
        const { lines, boxes } = layer;
        for (let index = 0; index < lines.length; index++) {
          const b = index * 4;
          if (boxes[b] > right || boxes[b + 2] < left || boxes[b + 1] > bottom || boxes[b + 3] < top) continue;
          const line = lines[index];
          let [px, py] = at(line[0], line[1]);
          ctx.moveTo(px, py);
          for (let i = 2; i < line.length; i += 2) {
            const [qx, qy] = at(line[i], line[i + 1]);
            if (Math.abs(qx - px) + Math.abs(qy - py) < 0.75 && i < line.length - 2) continue;
            ctx.lineTo(qx, qy);
            px = qx; py = qy;
          }
        }
        ctx.stroke();
      }
      ctx.setLineDash([]);
      // Tiles name their own places.
      if (tileZ === null) this.#drawPlaces(ctx, at, left, top, right, bottom, zoom, width, height);
    }
    const overTiles = tileZ !== null && this.#background !== null;
    this.#syncCredit();
    if (tileZ !== null && this.#background) {
      this.#drawTiles(ctx, this.#background.key, tileZ, left, top, right, bottom, scale, !moving);
    }
    if (this.#raster) this.#drawRaster(ctx, this.#raster, left, right, scale, width, height, ratio);
    if (this.#antenna) {
      const radiusM = metresPerPixel(unproject(cx, cy).latitude, zoom) * Math.max(width, height) / 2;
      this.#drawAntenna(ctx, at, radiusM, overTiles);
    }
    this.#drawOrbit(ctx, at);
    this.#drawAircraft(ctx, at);
    this.#drawScale(ctx, height);
    if (moving) this.#redraw();       // the glide's or the flick's next frame
  }

  /**
   * The tiles in view, dimmed, over Natural Earth's lines, which show where
   * a tile is missing; a tile that loads shows its ancestor's part
   * meanwhile. Then the tiles in view that are missing are asked for,
   * unless the view glides: only those where it ends are.
   * @param {CanvasRenderingContext2D} ctx
   * @param {string} key
   * @param {number} z  the tiles' zoom
   * @param {number} left @param {number} top @param {number} right @param {number} bottom
   * @param {number} scale  the world's width in px
   * @param {boolean} ask    whether to ask for the tiles missing
   */
  #drawTiles(ctx, key, z, left, top, right, bottom, scale, ask) {
    const n = 2 ** z;
    const wanted = tilesInView(left, top, right, bottom, z);
    ctx.fillStyle = rgba(SCREEN.background, this.#dim);
    for (const tile of wanted) {
      const px = Math.round((tile.x / n - left) * scale);
      const py = Math.round((tile.y / n - top) * scale);
      const size = [Math.round(((tile.x + 1) / n - left) * scale) - px, Math.round(((tile.y + 1) / n - top) * scale) - py];
      const image = this.#tileImage(key, tile);
      if (image) {
        ctx.drawImage(image, px, py, size[0], size[1]);
        ctx.fillRect(px, py, size[0], size[1]);
        continue;
      }
      for (let levels = 1; levels <= Math.min(z, ANCESTOR_LEVELS); levels++) {
        const { tile: above, part } = ancestorTile(tile, levels);
        const enlarged = this.#tileImage(key, above);
        if (!enlarged) continue;
        const w = enlarged.naturalWidth;
        const h = enlarged.naturalHeight;
        ctx.drawImage(enlarged, part.x * w, part.y * h, part.size * w, part.size * h, px, py, size[0], size[1]);
        ctx.fillRect(px, py, size[0], size[1]);
        break;
      }
    }
    if (ask) this.#askTiles(key, wanted);
  }

  /**
   * A tile's image once it loaded, which counts as drawn now, or null.
   * @param {string} key @param {Tile} tile
   */
  #tileImage(key, tile) {
    const name = `${key}/${tile.z}/${tile.x}/${tile.y}`;
    const entry = this.#tileImages.get(name);
    if (!entry?.ready) return null;
    this.#tileImages.delete(name);
    this.#tileImages.set(name, entry);
    return entry.image;
  }

  /**
   * Ask for the tiles in view that are missing, the nearest to the
   * centre first, a few at a time; a tile that failed, again after
   * TILE_RETRY_MS. Those drawn longest ago leave beyond TILES_KEPT.
   * @param {string} key @param {Tile[]} wanted
   */
  #askTiles(key, wanted) {
    const now = performance.now();
    for (const tile of wanted) {
      if (this.#tilesLoading >= TILES_LOADING) break;
      const name = `${key}/${tile.z}/${tile.x}/${tile.y}`;
      const kept = this.#tileImages.get(name);
      if (kept && (kept.ready || kept.loading || now - kept.failedAt < TILE_RETRY_MS)) continue;
      const image = new Image();
      /** @type {TileImage} */
      const entry = { image, ready: false, loading: true, failedAt: 0 };
      const settle = (/** @type {boolean} */ ready) => {
        entry.loading = false;
        entry.ready = ready;
        if (!ready) entry.failedAt = performance.now();
        this.#tilesLoading -= 1;
        this.#redraw();
      };
      image.addEventListener('load', () => settle(true), { once: true });
      image.addEventListener('error', () => settle(false), { once: true });
      this.#tilesLoading += 1;
      image.src = `tiles/${name}`;
      this.#tileImages.delete(name);
      this.#tileImages.set(name, entry);
    }
    for (const [name, entry] of this.#tileImages) {
      if (this.#tileImages.size <= TILES_KEPT) break;
      if (!entry.loading) this.#tileImages.delete(name);
    }
  }

  /**
   * @param {CanvasRenderingContext2D} ctx
   * @param {(wx: number, wy: number) => number[]} at
   * @param {number} left @param {number} top @param {number} right @param {number} bottom
   * @param {number} zoom @param {number} width @param {number} height
   */
  #drawPlaces(ctx, at, left, top, right, bottom, zoom, width, height) {
    const data = /** @type {MapData} */ (this.#data);
    /** @type {number[][]} */
    const taken = [];
    const free = (/** @type {number[]} */ box) => !taken.some((other) => box[0] < other[2] && box[2] > other[0]
      && box[1] < other[3] && box[3] > other[1]);
    ctx.font = LABEL_FONT;
    ctx.textBaseline = 'middle';
    const inView = (/** @type {MapPlace} */ place) => place.x >= left && place.x <= right
      && place.y >= top && place.y <= bottom;
    for (const airport of data.airports) {
      if (!inView(airport) || !airportShownAt(airport.kind ?? '', zoom)) continue;
      const [px, py] = at(airport.x, airport.y);
      const text = airport.code || airport.name;
      const w = ctx.measureText(text).width;
      const box = [px - 4, py - 7, px + 7 + w, py + 7];
      if (!free(box)) continue;
      taken.push(box);
      ctx.strokeStyle = COLOURS.airport;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(px - 3.5, py); ctx.lineTo(px + 3.5, py);
      ctx.moveTo(px, py - 3.5); ctx.lineTo(px, py + 3.5);
      ctx.stroke();
      ctx.fillStyle = COLOURS.airport;
      ctx.fillText(text, px + 6, py);
    }
    const largest = placeRankAt(zoom);
    for (const place of data.places) {          // sorted by rank, the largest first
      if (place.rank > largest) break;
      if (!inView(place)) continue;
      const [px, py] = at(place.x, place.y);
      const w = ctx.measureText(place.name).width;
      const box = [px - 3, py - 7, px + 6 + w, py + 7];
      if (box[2] > width + 40 || !free(box)) continue;
      taken.push(box);
      ctx.fillStyle = COLOURS.place;
      ctx.beginPath();
      ctx.arc(px, py, 2, 0, 2 * Math.PI);
      ctx.fill();
      ctx.fillText(place.name, px + 5, py);
    }
  }

  /**
   * @param {CanvasRenderingContext2D} ctx
   * @param {(wx: number, wy: number) => number[]} at
   * @param {number} radiusM  the view's half width, which automatic rings span
   * @param {boolean} overTiles  whether the rings lie over a background's tiles
   */
  #drawAntenna(ctx, at, radiusM, overTiles) {
    const antenna = /** @type {AntennaPosition} */ (this.#antenna);
    // Over tiles, light or dark, a casing under each ring and a halo under its label keep them apart, as a
    // dark colour's do over Natural Earth's dark background; there the others stay faint, without one.
    const { rgb, dark } = ringColour(this.#ringColour);
    const cased = overTiles || dark;
    const casing = dark ? COLOURS.lightHalo : COLOURS.halo;
    const line = `rgba(${rgb.join(', ')}, ${cased ? RING_ALPHA.casedLine : RING_ALPHA.line})`;
    const label = `rgba(${rgb.join(', ')}, ${cased ? RING_ALPHA.casedLabel : RING_ALPHA.label})`;
    ctx.font = RING_FONT;
    ctx.textBaseline = 'bottom';
    ctx.textAlign = 'center';
    let labelY = Infinity;      // the latest ring's label: a ring's shows only clear of it, as the view widens
    for (const ring of ringDistances(this.#rings, this.#distanceUnit, radiusM)) {
      const points = ringPoints(antenna, ring.metres);
      ctx.beginPath();
      points.forEach((point, index) => {
        const { x, y } = project(point.latitude, point.longitude);
        const [px, py] = at(x, y);
        // A wide ring, on the satellites' map, crosses the antimeridian: it goes on from the other edge.
        const across = index > 0 && Math.abs(point.longitude - points[index - 1].longitude) > 180;
        if (index && !across) ctx.lineTo(px, py); else ctx.moveTo(px, py);
      });
      if (cased) {
        ctx.strokeStyle = casing;
        ctx.lineWidth = 3;
        ctx.stroke();
      }
      ctx.strokeStyle = line;
      ctx.lineWidth = 1;
      ctx.stroke();
      const north = project(points[0].latitude, points[0].longitude);
      const [nx, ny] = at(north.x, north.y);
      if (labelY - ny >= RING_LABEL_PX) {
        if (cased) {
          ctx.strokeStyle = casing;
          ctx.lineWidth = 3;
          ctx.strokeText(ring.text, nx, ny - 2);
        }
        ctx.fillStyle = label;
        ctx.fillText(ring.text, nx, ny - 2);
        labelY = ny;
      }
    }
    ctx.textAlign = 'start';
    const centre = project(antenna.latitude, antenna.longitude);
    const [ax, ay] = at(centre.x, centre.y);
    ctx.fillStyle = COLOURS.antenna;
    ctx.strokeStyle = COLOURS.halo;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(ax, ay - 7); ctx.lineTo(ax + 6, ay + 5); ctx.lineTo(ax - 6, ay + 5);
    ctx.closePath();
    ctx.stroke();
    ctx.fill();
  }

  /** The tracks drawn now: their points of the latest trackS seconds, those of two points at least. */
  #tracksShown() {
    if (this.#trackS <= 0) return [];
    const since = Date.now() / 1000 + this.#clockOffset - this.#trackS;
    return [...this.#tracks.values()].map((kept) => kept.filter((point) => point.s >= since))
      .filter((track) => track.length >= 2);
  }

  /**
   * @param {CanvasRenderingContext2D} ctx
   * @param {(wx: number, wy: number) => number[]} at
   */
  #drawAircraft(ctx, at) {
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = COLOURS.track;
    for (const track of this.#tracksShown()) {
      ctx.beginPath();
      for (const copy of trackCopies(track)) {
        copy.forEach((point, index) => {
          const [px, py] = at(point.x, point.y);
          if (index) ctx.lineTo(px, py); else ctx.moveTo(px, py);
        });
      }
      ctx.stroke();
    }
    this.#drawShapes(ctx, at);
    /** @type {{key: string, px: number, py: number}[]} */
    const drawn = [];
    ctx.font = LABEL_FONT;
    ctx.textBaseline = 'middle';
    // The selected aircraft last, over the others.
    const order = [...this.#aircraft].sort((a, b) => Number(a.key === this.#selected) - Number(b.key === this.#selected));
    const placed = order.map((one) => {
      const { x, y } = project(one.latitude, one.longitude);
      const [px, py] = at(x, y);
      const selected = one.key === this.#selected;
      const long = one.detail ? `${one.label} \u00b7 ${one.detail}` : one.label;
      // The texts its label may show, preferred first: the selected entity's with its altitude whatever the
      // setting; with Names and altitudes, each one's, else its name alone where that covers another label.
      const texts = selected ? [long] : this.#labels === 'none' ? [] : this.#labels === 'altitude' && one.detail
        ? [long, one.label] : [one.label];
      return { one, px, py, texts, widthsPx: texts.map((text) => ctx.measureText(text).width) };
    });
    const labelled = labelsPlaced(placed.map(({ one, px, py, widthsPx }) => ({ key: one.key, px, py, widthsPx })),
      this.#selected);
    for (const { one, px, py, texts } of placed) {
      drawn.push({ key: one.key, px, py });
      const selected = one.key === this.#selected;
      ctx.save();
      ctx.translate(px, py);
      const colour = selected ? COLOURS.selected : colourOf(one.colour);
      if (one.dimmed && !selected) ctx.globalAlpha = DIMMED_ALPHA;
      ctx.fillStyle = colour;
      ctx.strokeStyle = COLOURS.halo;
      ctx.lineWidth = 2;
      const shape = shapeOf(one.shape);
      /** @type {Path2D} */
      let path;
      let scale = 1;
      if (shape.turns && one.directionDeg === null) {
        // A shape that points somewhere, without a direction to point to: a dot.
        path = this.#path(DOT_PATH);
      } else {
        if (shape.turns && one.directionDeg !== null) ctx.rotate(one.directionDeg * Math.PI / 180);
        scale = shape.scale;
        ctx.scale(scale, scale);
        path = this.#path(shape.path);
      }
      if (one.outlined) {
        // Hollow: its outline in its colour over a wider halo.
        ctx.lineWidth = 4 / scale;
        ctx.stroke(path);
        ctx.strokeStyle = colour;
        ctx.lineWidth = 1.6 / scale;
        ctx.stroke(path);
      } else {
        ctx.lineWidth = 2 / scale;
        ctx.stroke(path);
        ctx.fill(path);
      }
      ctx.restore();
      const index = labelled.get(one.key);
      if (index === undefined) continue;
      const text = texts[index];
      ctx.lineWidth = 3;
      ctx.strokeStyle = COLOURS.halo;
      ctx.strokeText(text, px + 10, py);
      ctx.fillStyle = selected ? COLOURS.selected : COLOURS.label;
      ctx.fillText(text, px + 10, py);
    }
    this.#drawn = drawn;
  }

  /**
   * The shapes that entities carry, under their marks, each in its entity's
   * colour over a halo, an area faintly filled, the selected entity's last,
   * in the selection's colour; a press selects them by their marks. A
   * rounded position's cell is drawn for the selected entity alone.
   * @param {CanvasRenderingContext2D} ctx
   * @param {(wx: number, wy: number) => number[]} at
   */
  #drawShapes(ctx, at) {
    const order = this.#aircraft
      .filter((one) => one.shapes?.length && (!one.shapesWhenSelected || one.key === this.#selected))
      .sort((a, b) => Number(a.key === this.#selected) - Number(b.key === this.#selected));
    for (const one of order) {
      const colour = one.key === this.#selected ? COLOURS.selected : colourOf(one.colour);
      for (const shape of one.shapes ?? []) {
        ctx.beginPath();
        shape.points.forEach(([latitude, longitude], index) => {
          const { x, y } = project(latitude, longitude);
          const [px, py] = at(x, y);
          if (index) ctx.lineTo(px, py); else ctx.moveTo(px, py);
        });
        if (shape.kind === 'area') {
          ctx.closePath();
          ctx.globalAlpha = SHAPE_FILL_ALPHA;
          ctx.fillStyle = colour;
          ctx.fill();
          ctx.globalAlpha = 1;
        }
        ctx.strokeStyle = COLOURS.halo;
        ctx.lineWidth = 3;
        ctx.stroke();
        ctx.strokeStyle = colour;
        ctx.lineWidth = 1.5;
        ctx.stroke();
      }
    }
  }

  /**
   * The image laid on the map: each cell of its mesh in view, two
   * triangles, its part of the image carried there by its own affine
   * transform, drawn on a layer of their own, then laid at once, a little
   * transparent; each wherever the map shows it, a world's width away too,
   * but the cell around a pole, which the map does not show; then the
   * ground track along its middle column.
   * @param {CanvasRenderingContext2D} ctx
   * @param {RasterDrawn} drawn
   * @param {number} left  the view's left edge, in world coordinates
   * @param {number} right
   * @param {number} scale  the world's width in px
   * @param {number} width @param {number} height  the view's, in px
   * @param {number} ratio  device pixels a px
   */
  #drawRaster(ctx, drawn, left, right, scale, width, height, ratio) {
    const { raster, world } = drawn;
    if (!world.box) return;
    const { mesh } = raster;
    const columns = mesh.columns.length;
    const top = this.#view.y - height / 2 / scale;
    const image = drawn.image;
    if (image) {
      const layer = this.#layer;
      if (layer.width !== ctx.canvas.width || layer.height !== ctx.canvas.height) {
        layer.width = ctx.canvas.width;
        layer.height = ctx.canvas.height;
      }
      const g = /** @type {CanvasRenderingContext2D} */ (layer.getContext('2d'));
      g.setTransform(1, 0, 0, 1, 0, 0);
      g.clearRect(0, 0, layer.width, layer.height);
      g.imageSmoothingEnabled = true;
      const strides = meshStrides(mesh, world, scale, RASTER_CELL_PX);
      const rowsTaken = strided(mesh.rows.length, strides.rows);
      const columnsTaken = strided(columns, strides.columns);
      // Zoomed out, where a pixel of the image is smaller than a pixel of the screen, its smaller copy.
      const across = Math.hypot(world.x[columns - 1] - world.x[0], world.y[columns - 1] - world.y[0]) * scale;
      const useSmall = drawn.small !== null && across * ratio < raster.width * drawn.small.height / raster.height;
      const source = useSmall && drawn.small ? drawn.small : image;
      const k = source.height / raster.height;
      /** @param {number} n */
      const sy = (n) => (world.y[n] - top) * scale;
      for (let i = 0; i + 1 < rowsTaken.length; i++) {
        const r0 = rowsTaken[i]; const r1 = rowsTaken[i + 1];
        for (let j = 0; j + 1 < columnsTaken.length; j++) {
          const c0 = columnsTaken[j]; const c1 = columnsTaken[j + 1];
          const a = r0 * columns + c0; const b = r0 * columns + c1;
          const c = r1 * columns + c0; const d = r1 * columns + c1;
          for (const [p, q, t] of [[a, b, c], [b, d, c]]) {
            const across3 = unrolled(world.x[p], world.x[q], world.x[t]);
            if (!across3 || across3.some(Number.isNaN)) continue;
            for (let copy = Math.ceil(left - Math.max(...across3)); copy <= right - Math.min(...across3); copy++) {
              const [x0, x1, x2] = across3.map((wx) => (wx + copy - left) * scale);
              const to = [x0, sy(p), x1, sy(q), x2, sy(t)];
              const minX = Math.min(to[0], to[2], to[4]); const maxX = Math.max(to[0], to[2], to[4]);
              const minY = Math.min(to[1], to[3], to[5]); const maxY = Math.max(to[1], to[3], to[5]);
              if (maxX < 0 || minX > width || maxY < 0 || minY > height) continue;
              const from = [p, q, t].flatMap((n) => [mesh.columns[n % columns] * k,
                mesh.rows[Math.floor(n / columns)] * k]);
              const transform = triangleTransform(from, to);
              if (!transform) continue;
              const clip = widened(to, 0.6);
              g.setTransform(ratio, 0, 0, ratio, 0, 0);
              g.beginPath();
              g.moveTo(clip[0], clip[1]);
              g.lineTo(clip[2], clip[3]);
              g.lineTo(clip[4], clip[5]);
              g.closePath();
              g.save();
              g.clip();
              g.transform(...(/** @type {[number, number, number, number, number, number]} */ (transform)));
              // The source's part under the cell alone, a pixel round it.
              const u0 = Math.max(0, Math.floor(Math.min(from[0], from[2], from[4])) - 1);
              const v0 = Math.max(0, Math.floor(Math.min(from[1], from[3], from[5])) - 1);
              const u1 = Math.min(source.width, Math.ceil(Math.max(from[0], from[2], from[4])) + 1);
              const v1 = Math.min(source.height, Math.ceil(Math.max(from[1], from[3], from[5])) + 1);
              if (u1 > u0 && v1 > v0) g.drawImage(source, u0, v0, u1 - u0, v1 - v0, u0, v0, u1 - u0, v1 - v0);
              g.restore();
            }
          }
        }
      }
      ctx.save();
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.globalAlpha = RASTER_ALPHA;
      ctx.drawImage(layer, 0, 0);
      ctx.restore();
    }
    // The ground track, along the middle column, each point the shorter way from the one before (meshWorld).
    const track = world.track.filter((n) => !Number.isNaN(world.x[n]));
    const xs = track.map((n) => world.x[n]);
    ctx.save();
    ctx.strokeStyle = COLOURS.rasterTrack;
    ctx.lineWidth = 1.5;
    ctx.setLineDash([6, 5]);
    for (let copy = Math.ceil(left - Math.max(...xs)); copy <= right - Math.min(...xs); copy++) {
      ctx.beginPath();
      track.forEach((n, index) => {
        const px = (world.x[n] + copy - left) * scale; const py = (world.y[n] - top) * scale;
        if (index) ctx.lineTo(px, py); else ctx.moveTo(px, py);
      });
      ctx.stroke();
    }
    ctx.restore();
  }

  /**
   * The selected satellite's ground track, and the circle within which it is
   * seen, faintly filled while it does not cross the antimeridian.
   * @param {CanvasRenderingContext2D} ctx
   * @param {(wx: number, wy: number) => number[]} at
   */
  #drawOrbit(ctx, at) {
    /** @param {number[][]} part */
    const trace = (part) => {
      part.forEach(([latitude, longitude], index) => {
        const { x, y } = project(latitude, longitude);
        const [px, py] = at(x, y);
        if (index) ctx.lineTo(px, py); else ctx.moveTo(px, py);
      });
    };
    if (this.#orbitCircle.length) {
      ctx.beginPath();
      for (const part of this.#orbitCircle) trace(part);
      if (this.#orbitCircle.length === 1) {
        ctx.closePath();
        ctx.fillStyle = COLOURS.orbitFill;
        ctx.fill();
      }
      ctx.strokeStyle = COLOURS.orbitCircle;
      ctx.lineWidth = 1.2;
      ctx.stroke();
    }
    if (this.#orbitTrack.length) {
      ctx.beginPath();
      for (const part of this.#orbitTrack) trace(part);
      ctx.strokeStyle = COLOURS.orbitTrack;
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  }

  /**
   * A shape's path, made once.
   * @param {string} data  SVG path data
   */
  #path(data) {
    let path = this.#paths.get(data);
    if (!path) {
      path = new Path2D(data);
      this.#paths.set(data, path);
    }
    return path;
  }

  /**
   * @param {CanvasRenderingContext2D} ctx
   * @param {number} height
   */
  #drawScale(ctx, height) {
    const { latitude } = unproject(this.#view.x, this.#view.y);
    const bar = scaleBar(latitude, this.#view.zoom, this.#distanceUnit);
    const x = 12;
    const y = height - 14;
    ctx.strokeStyle = COLOURS.halo;
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(x, y - 5); ctx.lineTo(x, y); ctx.lineTo(x + bar.px, y); ctx.lineTo(x + bar.px, y - 5);
    ctx.stroke();
    ctx.strokeStyle = COLOURS.scale;
    ctx.lineWidth = 1.5;
    ctx.stroke();
    ctx.font = LABEL_FONT;
    ctx.textBaseline = 'bottom';
    ctx.lineWidth = 3;
    ctx.strokeStyle = COLOURS.halo;
    ctx.strokeText(bar.text, x + 4, y - 4);
    ctx.fillStyle = COLOURS.scale;
    ctx.fillText(bar.text, x + 4, y - 4);
  }
}

/**
 * A copy of an image laid on the map, ``RASTER_SMALL_PX`` tall at most,
 * which a map zoomed out draws faster; null for one that small already.
 * @param {HTMLImageElement} image
 * @returns {HTMLCanvasElement | null}
 */
function smallCopy(image) {
  const height = image.naturalHeight;
  if (height <= RASTER_SMALL_PX) return null;
  const canvas = document.createElement('canvas');
  canvas.height = RASTER_SMALL_PX;
  canvas.width = Math.max(1, Math.round(image.naturalWidth * RASTER_SMALL_PX / height));
  const g = canvas.getContext('2d');
  if (!g) return null;
  g.imageSmoothingEnabled = true;
  g.imageSmoothingQuality = 'high';
  g.drawImage(image, 0, 0, canvas.width, canvas.height);
  return canvas;
}
