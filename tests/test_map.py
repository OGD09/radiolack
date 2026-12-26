"""Checks of the offline map's geometry and data (map.js), a typed module,
without a browser: Node.js runs a script that imports it from the
interface's folder and prints what it gives, as JSON. The lines file comes
from tools/build_map.py's own encoding, and from the package. Skipped where
Node.js is not installed; GitHub's runners and the type check's job have
it."""

import importlib.util
import json
import math
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from radiolack.server import WEB_DIR

NODE = shutil.which("node")

TOOL = Path(__file__).resolve().parent.parent / "tools" / "build_map.py"
_spec = importlib.util.spec_from_file_location("build_map", TOOL)
build_map = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_map)

# Two layers: a coast of two lines, one across the antimeridian's side,
# and a border of one line.
COAST = [[(2.29448, 48.85837), (2.35, 48.9), (2.4, 48.85)], [(179.5, -16.5), (179.9, -16.0)]]
BORDER = [[(-30.0, 50.0), (-29.5, 50.25)]]

SCRIPT = """
// A mesh of 9 by 9 points 4 degrees apart round a pole, which lies within one of its cells: the triangles laid,
// the widest, those left out, the longest step of the track and the box that frames it.
const poleMesh = (m, sign) => {
  const n = [...Array(9).keys()];
  const at = n.flatMap((row) => n.map((column) => [4 * (row - 4) + 1.3, 4 * (column - 4) + 0.9]));
  const mesh = { rows: n, columns: n, latitude: Float64Array.from(at.map(([u, v]) => sign * (90 - Math.hypot(u, v)))),
    longitude: Float64Array.from(at.map(([u, v]) => Math.atan2(v, u) * 180 / Math.PI)) };
  const world = m.meshWorld(mesh);
  const spans = [];
  for (let r = 0; r < 8; r++) {
    for (let c = 0; c < 8; c++) {
      const a = 9 * r + c;
      for (const three of [[a, a + 1, a + 9], [a + 1, a + 10, a + 9]]) {
        const xs = m.unrolled(...three.map((k) => world.x[k]));
        spans.push(xs && Math.max(...xs) - Math.min(...xs));
      }
    }
  }
  const steps = world.track.slice(1).map((k, index) => Math.abs(world.x[k] - world.x[world.track[index]]));
  const { left, right, top, bottom } = world.box;
  return { laid: spans.filter((span) => span !== null).length, widest: Math.max(...spans), left: spans.filter(
    (span) => span === null).length, step: Math.max(...steps), width: right - left, top, bottom };
};
const m = await import(process.argv[1]);
const fs = await import('node:fs');
const round = (v, n = 6) => Math.round(v * 10 ** n) / 10 ** n;
const buffer = (path) => { const b = fs.readFileSync(path); return b.buffer.slice(b.byteOffset, b.byteOffset + b.length); };
const failure = (f) => { try { f(); return null; } catch (error) { return error.message; } };
const small = m.decodeLines(buffer(process.argv[2]));
const shipped = m.decodeLines(buffer(process.argv[3]));
const bytes = new Uint8Array(buffer(process.argv[2]));
const tracks = new Map();
m.keepTracks(tracks, [{ key: 'a', latitude: 50, longitude: -30 }, { key: 'b', latitude: 1, longitude: 2 }], 0);
m.keepTracks(tracks, [{ key: 'a', latitude: 50, longitude: -30 }, { key: 'b', latitude: 1.1, longitude: 2 }], 1);
m.keepTracks(tracks, [{ key: 'a', latitude: 50.1, longitude: -30 }], 200);
const long = new Map();
for (let s = 0; s < 150; s++) m.keepTracks(long, [{ key: 'a', latitude: 0, longitude: s / 100 }], s * 0.5);
const hour = new Map();
for (let s = 0; s < 400; s++) m.keepTracks(hour, [{ key: 'a', latitude: 0, longitude: s / 100 }], s * 10, 3600);
const ring = m.ringPoints({ latitude: 50, longitude: -30 }, 100 * 1852, 8);
const nearPole = m.ringPoints({ latitude: 89.5, longitude: 179.9 }, 250 * 1852, 8);
const p = m.project(48.85837, 2.29448);
console.log(JSON.stringify({
  constants: [m.TILE_PX, m.MIN_ZOOM, m.MAX_ZOOM, m.COARSE_BELOW_DEG, m.TRACK_S, m.TRACK_POINTS],
  project: [m.project(0, 0), m.project(0, 180), m.project(90, -180), m.project(-90, 0)].map((q) => [round(q.x), round(q.y)]),
  back: [round(m.unproject(p.x, p.y).latitude), round(m.unproject(p.x, p.y).longitude)],
  metres: [round(m.metresPerPixel(0, 0), 3), round(m.metresPerPixel(60, 10), 3)],
  small: small.map((layer) => ({ kind: layer.kind, coarse: layer.coarse,
    lines: layer.lines.map((line) => Array.from({ length: line.length / 2 }, (_, i) => {
      const q = m.unproject(line[2 * i], line[2 * i + 1]);
      return [round(q.longitude, 4), round(q.latitude, 4)];
    })),
    boxes: Array.from(layer.boxes).map((v) => round(v, 9)),
    expected: layer.lines.map((line) => {
      const xs = line.filter((_, i) => i % 2 === 0); const ys = line.filter((_, i) => i % 2 === 1);
      return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)].map((v) => round(v, 9));
    }).flat() })),
  shipped: shipped.map((layer) => [layer.kind, layer.coarse, layer.lines.length > 100]),
  errors: [failure(() => m.decodeLines(new ArrayBuffer(4))),
    failure(() => m.decodeLines(new TextEncoder().encode('RLMAPLN2\\u0000\\u0000').buffer)),
    failure(() => m.decodeLines(bytes.slice(0, 14).buffer)),
    failure(() => m.decodeLines(bytes.slice(0, bytes.length - 1).buffer)),
    failure(() => m.decodeLines(new Uint8Array([...bytes.slice(0, 10), 0, 0, 1, 0, 0, 0,
      255, 255, 255, 255, 255, 255, 255, 255, 1]).buffer))],
  places: (() => {
    const d = m.decodePlaces({ source: 'S', places: [['Paris', 48.8566, 2.3522, 0], ['Bad', 91, 0, 1], 'x',
      ['NoRank', 1, 2], [3, 1, 2, 0]], airports: [['CDG', 'Charles de Gaulle', 49.0097, 2.5478, 'major'],
      ['', 'Field', 44.5, -0.5, 7], ['X', 'Bad', 0, 200, 'small'], ['Y', null, 0, 0, 'small']] });
    return { source: d.source, places: d.places.map((q) => [q.name, q.rank]),
      airports: d.airports.map((q) => [q.code, q.name, q.kind, q.rank]), empty: m.decodePlaces(null) };
  })(),
  ranks: [0, 2, 3, 4, 6, 8, 10, 14].map(m.placeRankAt),
  airports: [['major', 5.9], ['major', 6], ['mid', 7.9], ['mid', 8], ['', 8], ['military major', 6]]
    .map(([k, z]) => m.airportShownAt(k, z)),
  degrees: ['48.85837', ' -30,5 ', '+2.5', '30 W', '30W', '45.5 s', '12.5N', '2,294,48', '1.5.2', '', 'abc',
    '-30 W', '30°', '.5', '5.', 'E'].map((t) => { const v = m.parseDegrees(t); return Number.isNaN(v) ? 'NaN' : v; }),
  positions: [['48.858374', '2.294481'], ['', ''], ['  ', ''], ['91', '0'], ['0', '-180.5'], ['x', '1'],
    ['-90', '180'], ['-0.000001', '0']].map(([a, b]) => m.readPosition(a, b)),
  pairs: ['48.85837, 2.29448', '48.85837;2.29448', '48.85837 2.29448', '48,85837, 2,29448', '1', '1, 2, 3',
    'a, b', '50N 30W'].map(m.splitPair),
  letteredPairs: ['7.26E, 43.70N', '7.26E 43.70', '7.26, 43.70N', '43.70N; 7.26E', '43.70 7.26W', '50N 30N',
    '7E, 30W', '50S, 30'].map(m.splitPair),
  axisDegrees: [['12.5N', 'latitude'], ['12.5E', 'latitude'], ['12.5W', 'longitude'], ['12.5S', 'longitude'],
    ['12.5', 'latitude'], ['-12.5', 'longitude'], ['12.5E', undefined]]
    .map(([t, axis]) => { const v = m.parseDegrees(t, axis); return Number.isNaN(v) ? 'NaN' : v; }),
  letteredPositions: [['43.70N', '7.26E'], ['7.26E', '43.70N'], ['43.7E', '7.26N'], ['43.7S', '7.26N'],
    ['43.7', '7.26W'], ['91N', '7E']].map(([a, b]) => m.readPosition(a, b)),
  texts: [48.858374999, -30, 0, 2.5].map(m.degreesText),
  ring: [ring.length, ring.map((q) => [round(q.latitude, 6), round(q.longitude, 6)])],
  pole: nearPole.every((q) => Math.abs(q.longitude) <= 180 && Math.abs(q.latitude) <= 90),
  scales: [[0, 7], [50, 7], [50, 2], [50, 14], [0, 0]].map(([lat, z]) => {
    const s = m.scaleBar(lat, z); return [s.distance, round(s.px, 3), s.text]; }),
  otherScales: ['km', 'mi'].map((unit) => { const s = m.scaleBar(50, 7, unit); return [unit, s.distance, round(s.px, 3), s.text]; }),
  deepScales: ['nm', 'km', 'mi'].flatMap((unit) => [0, 45, 60, 70, 78].map((lat) => {
    const s = m.scaleBar(lat, 17, unit); return [unit, lat, s.distance, round(s.px, 3), s.text]; })),
  tracks: [...tracks].map(([k, t]) => [k, t.length, t.map((q) => q.s)]),
  long: [long.get('a').length, long.get('a')[0].s],
  hour: [hour.get('a').length, hour.get('a')[0].s],
  labels: [...m.labelsPlaced([{ key: 'a', px: 0, py: 0, widthsPx: [40] }, { key: 'b', px: 10, py: 5, widthsPx: [40] },
    { key: 'c', px: 0, py: 20, widthsPx: [40] }], null)],
  labelsSelected: [...m.labelsPlaced([{ key: 'a', px: 0, py: 0, widthsPx: [40] },
    { key: 'b', px: 10, py: 5, widthsPx: [40] }, { key: 'c', px: 0, py: 20, widthsPx: [40] }], 'b')],
  // Names and altitudes: a's long text would cover b's, so a's name alone; b and c keep their long ones; d none.
  labelsLonger: [...m.labelsPlaced([{ key: 'b', px: 100, py: 0, widthsPx: [60, 30] },
    { key: 'a', px: 0, py: 0, widthsPx: [120, 40] }, { key: 'c', px: 0, py: 40, widthsPx: [60, 30] },
    { key: 'd', px: 0, py: 4, widthsPx: [60, 30] }, { key: 'e', px: 0, py: 80, widthsPx: [] }], null)],
  shapes: [
    m.shapeCopies([{ kind: 'line', points: [[40.5, -30.25], [40.6, -30.1]] }]),
    m.shapeCopies([{ kind: 'area', points: [[-41, 179], [-41, -179], [-42, -179], [-42, 179]] }]),
    m.shapeCopies([{ kind: 'line', points: [[-40, -179.5], [-40.5, 179.5]] }]),
    m.shapeCopies([null, { kind: 'circle', points: [[0, 0], [1, 1]] }, { kind: 'line', points: [[0, 0]] },
      { kind: 'area', points: [[0, 0], [1, 'x'], [2, 2]] }, { kind: 'line' }]),
    m.shapeCopies(undefined), m.shapeCopies('geometry')],
  // A track within the map's edges, one across the antimeridian eastward and back, one westward.
  trackCopies: [
    m.trackCopies([{ x: 0.2, y: 0.3, s: 0 }, { x: 0.25, y: 0.3, s: 1 }]),
    m.trackCopies([{ x: 0.99, y: 0.5, s: 0 }, { x: 0.01, y: 0.5, s: 1 }, { x: 0.99, y: 0.5, s: 2 }]),
    m.trackCopies([{ x: 0.02, y: 0.4, s: 0 }, { x: 0.98, y: 0.4, s: 1 }]),
    m.trackCopies([])],
  under: [m.aircraftUnder([{ key: 'b', px: 10, py: 0 }, { key: 'a', px: 0, py: 10 }, { key: 'c', px: 50, py: 50 }],
    0, 0, 12), m.aircraftUnder([{ key: 'c', px: 50, py: 50 }], 0, 0, 24)],
  fit: [m.fitView([], 800, 600), m.fitView([m.project(50, -30)], 800, 600),
    m.fitView([m.project(50, -30), m.project(49, -29)], 800, 600),
    m.fitView([m.project(70, -170), m.project(-50, 170)], 800, 600)].map((v) => v && [round(v.x), round(v.y), v.zoom]),
  pinch: [
    m.pinchView({ x: 0.5, y: 0.5, zoom: 5 }, { x: 400, y: 300, d: 100 }, { x: 400, y: 300, d: 200 }, 800, 600),
    m.pinchView({ x: 0.5, y: 0.5, zoom: 5 }, { x: 600, y: 150, d: 100 }, { x: 600, y: 150, d: 200 }, 800, 600),
    m.pinchView({ x: 0.5, y: 0.5, zoom: 5 }, { x: 400, y: 300, d: 100 }, { x: 500, y: 250, d: 100 }, 800, 600),
    m.pinchView({ x: 0.5, y: 0.5, zoom: 13 }, { x: 400, y: 300, d: 10 }, { x: 400, y: 300, d: 1000 }, 800, 600),
    m.pinchView({ x: 0.5, y: 0.5, zoom: 3 }, { x: 400, y: 300, d: 1000 }, { x: 400, y: 300, d: 10 }, 800, 600),
    m.pinchView({ x: 0.5, y: 0.5, zoom: 5 }, { x: 400, y: 300, d: 0 }, { x: 400, y: 300, d: 50 }, 800, 600),
    m.pinchView({ x: 0.001, y: 0.5, zoom: 2 }, { x: 400, y: 300, d: 100 }, { x: 790, y: 300, d: 100 }, 800, 600),
    m.pinchView({ x: 0.5, y: 0.5, zoom: 13 }, { x: 400, y: 300, d: 10 }, { x: 400, y: 300, d: 1000 }, 800, 600,
      m.TILES_MAX_ZOOM),
    m.pinchView({ x: 0.5, y: 0.5, zoom: 3 }, { x: 400, y: 300, d: 1000 }, { x: 400, y: 300, d: 10 }, 800, 600,
      m.MAX_ZOOM, 0),
  ].map((v) => [round(v.x, 9), round(v.y, 9), round(v.zoom, 9)]),
  tiles: {
    max: m.TILES_MAX_ZOOM,
    zooms: [-1, 0, 2.4, 2.5, 7.49, 16.6, 30].map(m.tileZoom),
    // A view of 2 x 1.5 tiles of zoom 3 about the world's middle, and one beyond its edges.
    middle: m.tilesInView(0.375, 0.40625, 0.625, 0.59375, 3),
    edge: m.tilesInView(-0.1, -0.2, 0.05, 0.02, 3),
    outside: m.tilesInView(1.2, 0.2, 1.4, 0.3, 3),
    ancestors: [m.ancestorTile({ z: 5, x: 13, y: 6 }, 1), m.ancestorTile({ z: 5, x: 13, y: 6 }, 3)],
  },
  taps: [m.CHOICES_MAX, m.DOUBLE_TAP_MS, m.DOUBLE_TAP_PX,
    m.isDoubleTap(null, { t: 100, x: 0, y: 0 }),
    m.isDoubleTap({ t: 0, x: 0, y: 0 }, { t: 300, x: 18, y: 24 }),
    m.isDoubleTap({ t: 0, x: 0, y: 0 }, { t: 301, x: 0, y: 0 }),
    m.isDoubleTap({ t: 0, x: 0, y: 0 }, { t: 100, x: 30, y: 1 }),
    m.isDoubleTap({ t: 100, x: 0, y: 0 }, { t: 50, x: 0, y: 0 })],
  glides: (() => {
    const view = { x: 0.5, y: 0.5, zoom: 5 };
    const world = m.worldAt(view, 600, 150, 800, 600);
    return {
      constants: [m.ZOOM_GLIDE_MS, m.WHEEL_GLIDE_MS, m.CENTRE_GLIDE_MS, m.PAN_GLIDE_MS, m.GLIDE_WIDTHS,
        m.FLICK_MIN_PX_MS, m.FLICK_SAMPLE_MS, m.FLICK_TAU_MS, m.FLICK_STOP_PX_MS],
      ease: [-1, 0, 0.5, 1, 2].map((t) => round(m.easeOut(t), 9)),
      between: [m.viewBetween({ x: 0.2, y: 0.4, zoom: 3 }, { x: 0.6, y: 0.2, zoom: 7 }, 0.25)].map(
        (v) => [round(v.x, 9), round(v.y, 9), round(v.zoom, 9)]),
      anchored: [6, 5.5, 2].map((zoom) => {
        const v = m.anchoredView(world, 600, 150, zoom, 800, 600);
        const back = m.worldAt(v, 600, 150, 800, 600);
        return [round(back.x - world.x, 12), round(back.y - world.y, 12), v.zoom];
      }),
      edge: [m.anchoredView({ x: 0.001, y: 0.999 }, 800, 0, 2, 800, 600)].map((v) => [v.x, v.y]),
      gathered: [m.gatheredZoom(5, 1, 2, 14), m.gatheredZoom(6, 1, 2, 14), m.gatheredZoom(13.5, 1, 2, 14),
        m.gatheredZoom(2.2, -1, 2, 14), m.gatheredZoom(5, 0.25, 2, 17)],
      // A recentring 3 and 5 widths away at zoom 5 (8192 px across the world).
      recentres: [m.recentringGlides(view, { x: 0.5 + 3 * 800 / 8192, y: 0.5, zoom: 7 }, 800),
        m.recentringGlides(view, { x: 0.5 + 5 * 800 / 8192, y: 0.5, zoom: 7 }, 800)],
      flicks: [
        m.flickSpeed([{ t: 0, x: 0, y: 0 }, { t: 50, x: 40, y: -30 }, { t: 100, x: 80, y: -60 }], 100),
        m.flickSpeed([{ t: 0, x: 0, y: 0 }, { t: 100, x: 20, y: 0 }], 100),
        m.flickSpeed([{ t: 0, x: 0, y: 0 }, { t: 50, x: 80, y: 0 }], 300),
        m.flickSpeed([{ t: 0, x: 0, y: 0 }, { t: 50, x: 50, y: 0 }, { t: 150, x: 100, y: 0 }], 150),
        m.flickSpeed([{ t: 10, x: 0, y: 0 }], 10),
        m.flickSpeed([{ t: 10, x: 0, y: 0 }, { t: 10, x: 30, y: 0 }], 10),
      ],
      steps: [m.flickStep({ vx: 1, vy: -0.5 }, 0), m.flickStep({ vx: 1, vy: -0.5 }, 325),
        m.flickStep({ vx: 1, vy: -0.5 }, 1e6)].map((st) => [st.dx, st.dy, st.vx, st.vy].map((v) => round(v, 6))),
    };
  })(),
  raster: (() => {
    // A mesh of 3 rows and 3 columns across the antimeridian, its middle row's first point off the ground.
    const mesh = { rows: [0, 50, 99], columns: [0, 10, 20],
      latitude: Float64Array.from([10, 10, 10, 5, 5, NaN, 0, 0, 0]),
      longitude: Float64Array.from([179, -180, -179, 179, -180, NaN, 179, -180, -179]) };
    const world = m.meshWorld(mesh);
    const none = m.meshWorld({ rows: [0, 1], columns: [0, 1], latitude: Float64Array.from([NaN, NaN, NaN, NaN]),
      longitude: Float64Array.from([NaN, NaN, NaN, NaN]) });
    const unit = [0, 0, 1, 0, 0, 1];
    const to = [10, 20, 14, 21, 9, 26];
    const t = m.triangleTransform(unit, to);
    const carry = (u, v) => [t[0] * u + t[2] * v + t[4], t[1] * u + t[3] * v + t[5]];
    return {
      x: Array.from(world.x).map((v) => Number.isNaN(v) ? null : round(v, 9)),
      y: Array.from(world.y).map((v) => Number.isNaN(v) ? null : round(v, 9)),
      box: world.box && Object.values(world.box).map((v) => round(v, 9)), none: none.box,
      strided: [m.strided(5, 2), m.strided(6, 2), m.strided(4, 1), m.strided(3, 10), m.strided(2, 0)],
      strides: [m.meshStrides(mesh, world, 256 * 2 ** 2, 24), m.meshStrides(mesh, world, 256 * 2 ** 10, 24)],
      carried: [carry(0, 0), carry(1, 0), carry(0, 1), carry(0.5, 0.5)].map((pt) => pt.map((v) => round(v, 9))),
      flat: m.triangleTransform([0, 0, 1, 1, 2, 2], to),
      track: world.track,
      unrolled: [m.unrolled(0.9, 0.1, 0.2), m.unrolled(0.1, 0.9, 0.2), m.unrolled(0, 0.4, 0.7)]
        .map((xs) => xs && xs.map((v) => round(v, 9))),
      pole: [89, -89].map((sign) => poleMesh(m, Math.sign(sign))),
      widened: m.widened([0, 0, 3, 0, 0, 3], 1).map((v) => round(v, 6)),
    };
  })(),
}));
"""


def web_mercator(latitude: float, longitude: float) -> tuple[float, float]:
    lat = math.radians(latitude)
    return (longitude + 180) / 360, (1 - math.log(math.tan(lat) + 1 / math.cos(lat)) / math.pi) / 2


def nm_between(a: tuple[float, float], b: tuple[float, float]) -> float:
    """The great-circle distance between two (latitude, longitude), in nautical miles."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371008.8 * math.asin(math.sqrt(h)) / 1852


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class MapTest(unittest.TestCase):
    """map.js, run in Node.js."""

    @classmethod
    def setUpClass(cls) -> None:
        with tempfile.TemporaryDirectory() as folder:
            small = Path(folder) / "small.bin"
            layers = [build_map.encode_layer(build_map.KIND_COAST, build_map.DETAIL_FINE, COAST, 0.0001),
                      build_map.encode_layer(build_map.KIND_BORDER, build_map.DETAIL_COARSE, BORDER, 0.0001)]
            small.write_bytes(build_map.MAGIC + struct.pack("<H", len(layers)) + b"".join(layers))
            done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "map.js").as_uri(),
                                   str(small), str(WEB_DIR / "map-lines.bin")],
                                  capture_output=True, text=True, timeout=120, check=True)
        cls.found = json.loads(done.stdout)

    def test_constants_match_the_build_tool(self) -> None:
        self.assertEqual(self.found["constants"],
                         [256, 2, 14, build_map.COARSE_BELOW_DEG, 120, 120])

    def test_web_mercator(self) -> None:
        project = self.found["project"]
        self.assertEqual(project[0], [0.5, 0.5])
        self.assertEqual(project[1], [1, 0.5])
        # The poles are held at Web Mercator's limit, the world's top and bottom edges.
        self.assertEqual(project[2], [0, 0])
        self.assertEqual(project[3], [0.5, 1])
        self.assertEqual(self.found["back"], [48.85837, 2.29448])
        # The equator's 40,075 km over 256 pixels at zoom 0; half of it at 60 degrees, over 2**10 more.
        self.assertAlmostEqual(self.found["metres"][0], 156543.034, places=2)
        self.assertAlmostEqual(self.found["metres"][1], 156543.034 / 2 / 1024, places=2)

    def test_reads_the_lines_that_the_tool_writes(self) -> None:
        coast, border = self.found["small"]
        self.assertEqual((coast["kind"], coast["coarse"], border["kind"], border["coarse"]), (0, False, 1, True))
        self.assertEqual(coast["lines"], [[[2.2945, 48.8584], [2.35, 48.9], [2.4, 48.85]],
                                          [[179.5, -16.5], [179.9, -16.0]]])
        self.assertEqual(border["lines"], [[[-30.0, 50.0], [-29.5, 50.25]]])
        for layer in (coast, border):
            self.assertEqual(layer["boxes"], layer["expected"])

    def test_reads_the_shipped_lines(self) -> None:
        self.assertEqual(self.found["shipped"], [[0, False, True], [1, False, True], [0, True, True],
                                                 [1, True, True]])

    def test_refuses_other_files(self) -> None:
        self.assertEqual(self.found["errors"], [
            "not a map lines file", "not a map lines file", "the map lines file is cut short",
            "the map lines file is cut short", "a varint is too long"])

    def test_places(self) -> None:
        places = self.found["places"]
        self.assertEqual(places["source"], "S")
        self.assertEqual(places["places"], [["Paris", 0]])
        self.assertEqual(places["airports"], [["CDG", "Charles de Gaulle", "major", -1], ["", "Field", "", -1]])
        self.assertEqual(places["empty"], {"places": [], "airports": [], "source": ""})
        self.assertEqual(self.found["ranks"], [0, 0, 0, 2, 4, 7, 9, 10])
        self.assertEqual(self.found["airports"], [False, True, False, True, True, True])

    def test_degrees_typed(self) -> None:
        self.assertEqual(self.found["degrees"], [
            48.85837, -30.5, 2.5, -30, -30, -45.5, 12.5, "NaN", "NaN", "NaN", "NaN", "NaN", 30, 0.5, 5, "NaN"])

    def test_position_typed(self) -> None:
        latitude = "The latitude is a number of degrees from -90 to 90."
        longitude = "The longitude is a number of degrees from -180 to 180."
        self.assertEqual(self.found["positions"], [
            {"position": {"latitude": 48.85837, "longitude": 2.29448}, "error": ""},
            {"position": None, "error": ""},
            {"position": None, "error": ""},
            {"position": None, "error": latitude},
            {"position": None, "error": longitude},
            {"position": None, "error": latitude},
            {"position": {"latitude": -90, "longitude": 180}, "error": ""},
            {"position": {"latitude": 0, "longitude": 0}, "error": ""}])

    def test_pasted_pair(self) -> None:
        self.assertEqual(self.found["pairs"], [
            ["48.85837", "2.29448"], ["48.85837", "2.29448"], ["48.85837", "2.29448"],
            # Decimal commas within a pair split it in four: no pair.
            None, None, None, None, ["50N", "30W"]])
        self.assertEqual(self.found["texts"], ["48.85837", "-30", "0", "2.5"])

    def test_pasted_pair_with_letters(self) -> None:
        # Latitude first, whatever order the letters give: a longitude's E or W, or a latitude's N or S, first or
        # second, puts the other part in its field; one axis named twice is no pair.
        self.assertEqual(self.found["letteredPairs"], [
            ["43.70N", "7.26E"], ["43.70", "7.26E"], ["43.70N", "7.26"], ["43.70N", "7.26E"], ["43.70", "7.26W"],
            None, None, ["50S", "30"]])

    def test_letters_name_their_axis(self) -> None:
        self.assertEqual(self.found["axisDegrees"], [12.5, "NaN", -12.5, "NaN", 12.5, -12.5, 12.5])
        latitude = "The latitude takes N or S, not E or W."
        longitude = "The longitude takes E or W, not N or S."
        self.assertEqual(self.found["letteredPositions"], [
            {"position": {"latitude": 43.7, "longitude": 7.26}, "error": ""},
            {"position": None, "error": latitude},
            {"position": None, "error": latitude},
            {"position": None, "error": longitude},
            {"position": {"latitude": 43.7, "longitude": -7.26}, "error": ""},
            {"position": None, "error": "The latitude is a number of degrees from -90 to 90."}])

    def test_range_ring(self) -> None:
        count, points = self.found["ring"]
        self.assertEqual(count, 9)
        self.assertEqual(points[0], points[-1])
        for point in points:
            self.assertAlmostEqual(nm_between((50, -30), tuple(point)), 100, delta=0.01)
        # Due north first, then clockwise: east after a quarter.
        self.assertGreater(points[0][0], 50)
        self.assertAlmostEqual(points[0][1], -30, places=6)
        self.assertGreater(points[2][1], -30)
        self.assertTrue(self.found["pole"])

    def test_scale_bar(self) -> None:
        scales = self.found["scales"]
        for (nm, px, text), (latitude, zoom) in zip(scales, [(0, 7), (50, 7), (50, 2), (50, 14), (0, 0)]):
            self.assertEqual(text, f"{nm} NM")
            self.assertLessEqual(px, 100)
            nm_per_px = 156543.03392804097 * math.cos(math.radians(latitude)) / 2 ** zoom / 1852
            self.assertAlmostEqual(px * nm_per_px, nm, delta=0.0005 * nm_per_px)   # px rounded to 3 decimals
        self.assertEqual([nm for nm, _, _ in scales], [50, 20, 1000, 0.2, 5000])
        # In the distance unit chosen: 786 m a pixel at 50° and zoom 7.
        for (unit, distance, px, text), size, expected in zip(self.found["otherScales"], [1000, 1609.344],
                                                              [50, 20]):
            self.assertEqual((distance, text), (expected, f"{expected} {unit}"))
            metres_per_px = 156543.03392804097 * math.cos(math.radians(50)) / 2 ** 7
            self.assertAlmostEqual(px * metres_per_px / size, distance, delta=0.0005 * metres_per_px / size)
            self.assertLessEqual(px, 100)

    def test_scale_bar_at_deep_zooms(self) -> None:
        # At zoom 17, over tiles, up to high latitudes: the bar stays within its target, never shorter than 40 px,
        # through the steps below 0.1.
        sizes = {"nm": 1852, "km": 1000, "mi": 1609.344}
        for unit, latitude, distance, px, text in self.found["deepScales"]:
            self.assertLessEqual(px, 100)
            self.assertGreaterEqual(px, 40)
            self.assertEqual(text, f"{distance} {'NM' if unit == 'nm' else unit}")
            unit_per_px = 156543.03392804097 * math.cos(math.radians(latitude)) / 2 ** 17 / sizes[unit]
            self.assertAlmostEqual(px * unit_per_px, distance, delta=0.0005 * unit_per_px)   # px rounded to 3 decimals
        self.assertEqual([distance for unit, _, distance, _, _ in self.found["deepScales"] if unit == "nm"],
                         [0.05, 0.02, 0.02, 0.02, 0.01])

    def test_tracks(self) -> None:
        # a: a repeated position adds nothing; a move 200 s later leaves the older position out. b: gone once
        # no longer listed.
        self.assertEqual(self.found["tracks"], [["a", 1, [200]]])
        # 150 positions half a second apart: the latest 120, within two minutes.
        self.assertEqual(self.found["long"], [120, 15])
        # A plugin's longer tracks: the latest hour of 400 positions ten seconds apart, past the 120 positions
        # of two minutes.
        self.assertEqual(self.found["hour"], [361, 390])

    def test_labels(self) -> None:
        # b's label overlaps a's; c's lies below both.
        self.assertEqual(self.found["labels"], [["a", 0], ["c", 0]])
        self.assertEqual(self.found["labelsSelected"], [["b", 0], ["c", 0]])
        # The first text that covers no label placed before: a longer one, else a shorter one, else none.
        self.assertEqual(self.found["labelsLonger"], [["b", 0], ["a", 1], ["c", 0]])

    def test_an_entity_s_shapes_copied_across_the_antimeridian(self) -> None:
        within, across_east, across_west, malformed, missing, text = self.found["shapes"]
        # A shape within the map's edges stays as it is.
        self.assertEqual(within, [{"kind": "line", "points": [[40.5, -30.25], [40.6, -30.1]]}])
        # An area across the antimeridian goes on beyond 180°, and a copy 360° back shows its other part.
        self.assertEqual(across_east, [
            {"kind": "area", "points": [[-41, 179], [-41, 181], [-42, 181], [-42, 179]]},
            {"kind": "area", "points": [[-41, -181], [-41, -179], [-42, -179], [-42, -181]]}])
        # A line that crosses it westward goes on beyond -180°, and its copy 360° on.
        self.assertEqual(across_west, [
            {"kind": "line", "points": [[-40, -179.5], [-40.5, -180.5]]},
            {"kind": "line", "points": [[-40, 180.5], [-40.5, 179.5]]}])
        # Anything else is left out.
        self.assertEqual((malformed, missing, text), ([], [], []))

    def test_tracks_across_the_antimeridian(self):
        within, east, west, empty = self.found["trackCopies"]
        # A track within the map's edges stays as it is.
        self.assertEqual(within, [[{"x": 0.2, "y": 0.3, "s": 0}, {"x": 0.25, "y": 0.3, "s": 1}]])
        # One that crosses eastward and back goes on beyond the edge, never across the map, and a copy a world's
        # width back shows its other part.
        [(first, east_copy)] = [east]
        self.assertEqual([point["x"] for point in first], [0.99, 1.01, 0.99])
        self.assertEqual([round(point["x"], 9) for point in east_copy], [-0.01, 0.01, -0.01])
        self.assertEqual([point["s"] for point in east_copy], [0, 1, 2])
        # Westward, beyond the other edge, and its copy a world's width on.
        self.assertEqual([[round(point["x"], 9) for point in copy] for copy in west], [[0.02, -0.02], [1.02, 0.98]])
        self.assertEqual(empty, [[]])

    def test_aircraft_under_a_press(self) -> None:
        self.assertEqual(self.found["under"], [["a", "b"], []])

    def test_fit_view(self) -> None:
        none, one, two, wide = self.found["fit"]
        self.assertIsNone(none)
        x, y = web_mercator(50, -30)
        self.assertEqual(one, [round(x, 6), round(y, 6), 9])
        (x1, y1), (x2, y2) = web_mercator(50, -30), web_mercator(49, -29)
        self.assertEqual(two[2], math.floor(math.log2(min(640 / ((x2 - x1) * 256), 480 / ((y2 - y1) * 256)))))
        self.assertEqual(two[2], 8)
        # The whole Pacific: below the smallest zoom, held at it.
        self.assertEqual(wide[2], 2)

    def test_an_image_laid_round_a_pole(self) -> None:
        # No triangle torn across the world, the one that holds the pole alone left out, the track without a leap,
        # and a frame that is not the whole world.
        for pole in self.found["raster"]["pole"]:
            self.assertEqual((pole["laid"], pole["left"]), (127, 1))
            self.assertLessEqual(pole["widest"], 0.5)
            self.assertLessEqual(pole["step"], 0.5)
            self.assertLessEqual(pole["width"], 0.5)
            self.assertGreater(pole["bottom"], pole["top"])

    def test_an_image_laid_on_the_map(self) -> None:
        raster = self.found["raster"]
        # Each point on the world, its longitudes the shorter way from the middle column's, across the antimeridian.
        expected = [web_mercator(lat, lon) for lat, lon in ((10, -181), (10, -180), (10, -179), (5, -181), (5, -180))]
        self.assertEqual(raster["x"][:5], [round(x, 9) for x, _ in expected])
        self.assertEqual(raster["y"][:5], [round(y, 9) for _, y in expected])
        self.assertEqual((raster["x"][5], raster["y"][5]), (None, None))       # no ground there
        self.assertLess(raster["x"][0], 0)
        self.assertEqual(raster["track"], [1, 4, 7])
        left, top, right, bottom = raster["box"]
        self.assertEqual((left, right), (round(web_mercator(0, -181)[0], 9), round(web_mercator(0, -179)[0], 9)))
        self.assertEqual((top, bottom), (round(web_mercator(10, 0)[1], 9), round(web_mercator(0, 0)[1], 9)))
        self.assertIsNone(raster["none"])
        # A triangle's corners brought together; none for one whose corners go round the world.
        self.assertEqual(raster["unrolled"], [[0.9, 1.1, 1.2], [0.1, -0.1, 0.2], None])
        # Every so many rows or columns, the last always.
        self.assertEqual(raster["strided"], [[0, 2, 4], [0, 2, 4, 5], [0, 1, 2, 3], [0, 2], [0, 1]])
        # Zoomed out, cells of several rows and columns; zoomed in, each.
        zoomed_out, zoomed_in = raster["strides"]
        self.assertEqual((zoomed_in["rows"], zoomed_in["columns"]), (1, 1))
        self.assertGreater(zoomed_out["rows"], 1)
        self.assertGreater(zoomed_out["columns"], 1)
        # A triangle carried onto another, a point inside onto the same place inside; none without area.
        self.assertEqual(raster["carried"], [[10, 20], [14, 21], [9, 26], [11.5, 23.5]])
        self.assertIsNone(raster["flat"])
        # Its points a pixel further from its centre, (1, 1).
        self.assertEqual(raster["widened"], [round(-1 / math.sqrt(2), 6), round(-1 / math.sqrt(2), 6),
                                             round(3 + 2 / math.sqrt(5), 6), round(-1 / math.sqrt(5), 6),
                                             round(-1 / math.sqrt(5), 6), round(3 + 2 / math.sqrt(5), 6)])

    def test_pinch(self) -> None:
        def at(view_x: float, view_y: float, zoom: float, px: float, py: float) -> tuple[float, float]:
            # The world point under (px, py) of an 800 x 600 view.
            scale = 256 * 2 ** zoom
            return view_x + (px - 400) / scale, view_y + (py - 300) / scale
        centred, aside, moved, highest, lowest, from_zero, edge, over_tiles, world = self.found["pinch"]
        # The fingers twice as far apart: one zoom level in, about their midpoint.
        self.assertEqual(centred, [0.5, 0.5, 6])
        wx, wy = at(0.5, 0.5, 5, 600, 150)
        self.assertEqual(aside[2], 6)
        for got, wanted in zip(at(aside[0], aside[1], 6, 600, 150), (wx, wy)):
            self.assertAlmostEqual(got, wanted, places=8)
        # The same distance, the midpoint moved: the map follows it, at the same zoom.
        self.assertEqual(moved, [round(0.5 - 100 / (256 * 32), 9), round(0.5 + 50 / (256 * 32), 9), 5])
        # Held within the zooms; no distance at the start leaves the zoom as it was.
        self.assertEqual(highest[2], 14)
        self.assertEqual(lowest[2], 2)
        self.assertEqual(from_zero, [0.5, 0.5, 5])
        # Held within the world.
        self.assertEqual(edge[0], 0)
        # Over an online background, deeper.
        self.assertEqual(over_tiles[2], 17)
        # The satellites' world map goes out to the whole world.
        self.assertEqual(world[2], 0)

    def test_online_tiles(self) -> None:
        tiles = self.found["tiles"]
        self.assertEqual(tiles["max"], 17)
        # The nearest whole zoom, within the tiles' zooms.
        self.assertEqual(tiles["zooms"], [0, 0, 2, 3, 7, 17, 17])
        # Every tile that the view touches, the nearest to its centre first.
        middle = [(tile["x"], tile["y"]) for tile in tiles["middle"]]
        self.assertEqual(sorted(middle), [(x, y) for x in (3, 4, 5) for y in (3, 4)])
        self.assertEqual(set(middle[:4]), {(3, 3), (4, 3), (3, 4), (4, 4)})
        self.assertEqual({tile["z"] for tile in tiles["middle"]}, {3})
        # Never beyond the world's edges.
        self.assertEqual([(tile["x"], tile["y"]) for tile in tiles["edge"]], [(0, 0)])
        self.assertEqual(tiles["outside"], [])
        # A tile's ancestor, and the part of it that the tile covers.
        self.assertEqual(tiles["ancestors"], [
            {"tile": {"z": 4, "x": 6, "y": 3}, "part": {"x": 0.5, "y": 0, "size": 0.5}},
            {"tile": {"z": 2, "x": 1, "y": 0}, "part": {"x": 0.625, "y": 0.75, "size": 0.125}}])

    def test_taps(self) -> None:
        self.assertEqual(self.found["taps"], [6, 300, 30, False, True, False, False, False])

    def test_glides(self) -> None:
        glides = self.found["glides"]
        self.assertEqual(glides["constants"], [200, 120, 300, 150, 4, 0.3, 100, 325, 0.02])
        # Eased out: fast at first, held within its ends.
        self.assertEqual(glides["ease"], [0, 0, 0.875, 1, 1])
        # Between two views, the centre and the zoom move evenly.
        self.assertEqual(glides["between"], [[0.3, 0.35, 4]])
        # A zoom keeps the world point under its anchor, at whole and fractional zooms, held within the world.
        self.assertEqual(glides["anchored"], [[0, 0, 6], [0, 0, 5.5], [0, 0, 2]])
        self.assertEqual(glides["edge"], [[0, 1]])
        # Presses gather from the zoom aimed at, within the zooms.
        self.assertEqual(glides["gathered"], [6, 7, 14, 2, 5.25])
        # Within four widths a recentring glides; farther, it moves at once.
        self.assertEqual(glides["recentres"], [True, False])
        fast, slow, stopped, latest, alone, same_time = glides["flicks"]
        # 0.8 px/ms right and 0.6 up over the latest 100 ms: a flick of 1 px/ms.
        self.assertAlmostEqual(fast["vx"], 0.8)
        self.assertAlmostEqual(fast["vy"], -0.6)
        # Slower than 0.3 px/ms, or still for 200 ms before the lift: none.
        self.assertIsNone(slow)
        self.assertIsNone(stopped)
        # Only the latest 100 ms count: 50 px in 100 ms.
        self.assertAlmostEqual(latest["vx"], 0.5)
        self.assertIsNone(alone)
        self.assertIsNone(same_time)
        # The speed falls to 1/e in 325 ms, having carried 325 * (1 - 1/e) px a px/ms; 325 in all.
        start, tau, end = glides["steps"]
        self.assertEqual(start, [0, 0, 1, -0.5])
        kept = math.exp(-1)
        self.assertEqual(tau, [round(325 * (1 - kept), 6), round(-0.5 * 325 * (1 - kept), 6), round(kept, 6),
                               round(-0.5 * kept, 6)])
        self.assertEqual(end, [325, -162.5, 0, 0])


# What stream.js decodes of map tiles messages, valid or not.
DECODE_TILES_SCRIPT = """
const s = await import(process.argv[1]);
const key = '0123456789abcdef';
const none = { type: 'map_tiles', source: 'none', key: null, attribution: null, min_zoom: null, max_zoom: null,
  custom_url: null, custom_attribution: null, file: null, file_problem: null };
const file = { ...none, source: 'file', key, attribution: 'Region', min_zoom: 3, max_zoom: 12, file: '/maps/r.mbtiles' };
const remote = { type: 'map_tiles', source: 'custom', key, attribution: 'Stand-in', min_zoom: null, max_zoom: null };
const offline = { source: 'none', key: null, attribution: null, min_zoom: null, max_zoom: null };
const custom = { source: 'custom', key, attribution: 'Stand-in', min_zoom: null, max_zoom: null };
const both = s.decodeMapTiles({ ...remote, maps: { adsb: custom, aprs: offline } });
console.log(JSON.stringify({
  file: s.decodeMapTiles(file),
  satellite: s.decodeMapTiles({ ...remote, source: 'satellite', min_zoom: 0, max_zoom: 14 }),
  both,
  shown: ['adsb', 'aprs', 'later'].map((plugin) => s.mapBackgroundOf(both, plugin).source),
  older: ['adsb', 'aprs'].map((plugin) => s.mapBackgroundOf(s.decodeMapTiles(remote), plugin).source),
  unread: s.decodeMapTiles({ ...file, key: null, attribution: null, min_zoom: null, max_zoom: null,
    file_problem: 'the file does not exist' }),
  remote: s.decodeMapTiles(remote),
  refused: [
    { ...file, min_zoom: null }, { ...file, max_zoom: 20 }, { ...file, min_zoom: 5, max_zoom: 4 },
    { ...file, min_zoom: 2.5 }, { ...file, key: null }, { ...file, file: 3 }, { ...file, file_problem: false },
    { ...remote, min_zoom: 0 }, { ...none, source: 'mbtiles' }, { ...remote, key: null },
    { ...remote, maps: [custom] }, { ...remote, maps: null }, { ...remote, maps: { adsb: 'custom' } },
    { ...remote, maps: { adsb: { ...custom, key: null } } },
    { ...remote, source: 'satellite' }, { ...remote, source: 'satellite', min_zoom: 0, max_zoom: 20 },
  ].map(s.decodeMapTiles),
}));
"""


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class MapTilesDecodingTest(unittest.TestCase):
    """stream.js's decoding of the map tiles message, run in Node.js."""

    def test_a_map_tiles_message_decodes_only_when_whole(self) -> None:
        done = subprocess.run([NODE, "--input-type=module", "-e", DECODE_TILES_SCRIPT,
                               (WEB_DIR / "stream.js").as_uri()], capture_output=True, text=True, timeout=60, check=True)
        found = json.loads(done.stdout)
        self.assertEqual(found["file"], {
            "source": "file", "key": "0123456789abcdef", "attribution": "Region", "minZoom": 3, "maxZoom": 12,
            "maps": {}, "customUrl": None, "customAttribution": None, "file": "/maps/r.mbtiles", "fileProblem": None})
        # Each plugin's map: its own background, the first's for a map that the message does not name, as an
        # older engine's.
        self.assertEqual(found["both"]["maps"], {
            "adsb": {"source": "custom", "key": "0123456789abcdef", "attribution": "Stand-in", "minZoom": None,
                     "maxZoom": None},
            "aprs": {"source": "none", "key": None, "attribution": None, "minZoom": None, "maxZoom": None}})
        self.assertEqual(found["shown"], ["custom", "none", "custom"])
        self.assertEqual(found["older"], ["custom", "custom"])
        self.assertEqual((found["unread"]["key"], found["unread"]["fileProblem"]), (None, "the file does not exist"))
        # A remote device's: neither the custom server nor the file.
        self.assertEqual(found["remote"], {"source": "custom", "key": "0123456789abcdef", "attribution": "Stand-in",
                                           "minZoom": None, "maxZoom": None, "maps": {}})
        self.assertEqual(found["refused"], [None] * 16)
        # The satellite's zooms, which the map enlarges past the deepest.
        self.assertEqual((found["satellite"]["source"], found["satellite"]["minZoom"], found["satellite"]["maxZoom"]),
                         ("satellite", 0, 14))


if __name__ == "__main__":
    unittest.main()
