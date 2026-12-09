"""Checks of the satellites' views' geometry and data (satelliteviews.js):
the sky plot's points and scene, the timeline's rows, blocks, presses and
hours, the selection, the ground track and the circle within which a
satellite is seen, cut at the antimeridian, a typed module without a
browser. Node.js runs a script that imports it from the interface's
folder, in UTC, and prints what it gives, as JSON. Skipped where Node.js
is not installed; GitHub's runners and the type check's job have it."""

import json
import math
import os
import shutil
import subprocess
import unittest

from radiolack.server import WEB_DIR

NODE = shutil.which("node")
NOW_S = 1_800_000_000      # 2027-01-15T08:00:00Z

SCRIPT = """
const v = await import(process.argv[1]);
const s = await import(process.argv[2]);
const NOW = NOW_S;
const pass = (rise, highest, set, top) => ({ rise_s: rise, rise_azimuth_deg: 300, highest_s: highest,
  highest_elevation_deg: top, set_s: set, set_azimuth_deg: 120 });
const entity = (key, fields) => ({ key, firstS: NOW - 5, lastS: NOW, news: 3, fields: { name: `Sat ${key}`, ...fields } });
const up = entity('25544', { name: 'ISS', azimuth_deg: 90, elevation_deg: 30, latitude: 10, longitude: 170,
  altitude_km: 420, ...pass(NOW - 120, NOW + 180, NOW + 480, 60),
  path: [[300, 0], [0, 45], [90, 60], 'x', [null, 3], [120, 0]],
  passes: [pass(NOW - 120, NOW + 180, NOW + 480, 60), pass(NOW + 6000, NOW + 6300, NOW + 6600, 20),
    pass(NOW + 90000, NOW + 90300, NOW + 90600, 40)],
  ground_track: [[0, 170], [5, 179], [10, -175], [15, -170], [95, 0], [0, 'x']] });
const later = entity('7530', { name: 'ao-7', azimuth_deg: 10, elevation_deg: -20,
  ...pass(NOW + 3600, NOW + 3900, NOW + 4200, 90), passes: [pass(NOW + 3600, NOW + 3900, NOW + 4200, 90)] });
const none = entity('101101', { name: 'Beta' });
const entities = [none, later, up];
const rows = v.timelineRows(entities, NOW);
const blocks = v.timelineBlocks(rows, NOW, 664);
const block = blocks.find((one) => one.key === '7530');
const row = (key, number) => ({ key, number });
console.log(JSON.stringify({
  points: [[0, 90], [0, 0], [90, 0], [180, 0], [270, 45], [45, -10]].map(([az, el]) => v.skyPoint(az, el, 100, 100, 90)),
  passOf: [v.passOf(up), v.passOf(none)],
  rows: rows.map((one) => [one.key, one.name, one.passes.map((p) => p.highestS - NOW)]),
  height: [0, 3, 20].map(v.timelineHeight),
  x: [NOW, NOW + 43200, NOW + 86400].map((t) => v.timelineX(t, NOW, 664)),
  blocks: blocks.map((one) => [one.key, Math.round(one.x0 * 10) / 10, Math.round(one.x1 * 10) / 10,
    Math.round((one.y1 - one.y0) * 10) / 10, one.rowY0]),
  hits: [[(block.x0 + block.x1) / 2, block.rowY0 + 5], [block.x1 + 3, block.rowY0 + 5],
    [block.x1 + 6, block.rowY0 + 5], [(block.x0 + block.x1) / 2, block.rowY0 - 5]]
    .map(([x, y]) => v.timelineHit(blocks, x, y)),
  ticks: v.hourTicks(NOW).map((tick) => [tick.s - NOW, tick.text]),
  selected: [v.selectedSatellite([row('1', 1), row('2', 2)], '2', s.NO_FOLLOW),
    v.selectedSatellite([row('1', 1), row('2', 2)], '9', { ...s.NO_FOLLOW, number: 2 }),
    v.selectedSatellite([row('1', 1), row('2', 2)], null, s.NO_FOLLOW), v.selectedSatellite([], null, s.NO_FOLLOW)],
  footprint: v.footprint(0, 0, 500, 8),
  parts: [v.antimeridianParts([[0, 170], [10, -170]]), v.antimeridianParts([[0, -170], [10, 170]]),
    v.antimeridianParts([[0, 0], [1, 10]]), v.antimeridianParts([[0, 0]])],
  track: v.groundTrack(up),
  circle: v.seenCircle(up).map((part) => part.length),
  noCircle: [v.seenCircle(none), v.seenCircle(undefined), v.groundTrack(undefined)],
  words: v.passWords('ISS', v.passOf(up).pass),
  wordsUnderWay: v.passWords('ISS', { ...v.passOf(up).pass, riseS: null, riseAzimuthDeg: null }),
  scene: v.skyScene(entities, '25544', 10),
  sceneNone: v.skyScene(entities, '101101', 0).selected,
}));
""".replace("NOW_S", str(NOW_S))


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class SatelliteViewsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "satelliteviews.js").as_uri(),
                               (WEB_DIR / "stream.js").as_uri()], capture_output=True, text=True, timeout=60,
                              check=True, env={**os.environ, "TZ": "UTC"})
        cls.found = json.loads(done.stdout)

    def assertPointsAlmostEqual(self, found, expected):
        self.assertEqual(len(found), len(expected))
        for point, wanted in zip(found, expected):
            for a, b in zip(point, wanted):
                self.assertAlmostEqual(a, b, places=6)

    def test_the_sky_plot_puts_the_zenith_in_the_middle_north_up_and_east_right(self):
        self.assertPointsAlmostEqual(self.found["points"], [
            [100, 100], [100, 10], [190, 100], [100, 190], [55, 100], [100 + 90 * math.sqrt(0.5), 100 - 90 * math.sqrt(0.5)]])

    def test_a_pass_and_its_way_across_the_sky(self):
        found, none = self.found["passOf"]
        self.assertIsNone(none)
        self.assertEqual(found["pass"], {"riseS": NOW_S - 120, "riseAzimuthDeg": 300, "highestS": NOW_S + 180,
                                         "highestElevationDeg": 60, "setS": NOW_S + 480, "setAzimuthDeg": 120})
        self.assertEqual(found["path"], [[300, 0], [0, 45], [90, 60], [120, 0]])

    def test_the_timeline_s_rows_by_name_with_the_passes_within_its_day(self):
        self.assertEqual(self.found["rows"], [["7530", "ao-7", [3900]], ["101101", "Beta", []],
                                              ["25544", "ISS", [180, 6300]]])

    def test_the_timeline_shows_eight_rows_at_most(self):
        self.assertEqual(self.found["height"], [{"heightPx": 40, "shownPx": 40}, {"heightPx": 76, "shownPx": 76},
                                                {"heightPx": 382, "shownPx": 166}])

    def test_the_timeline_runs_from_now_at_its_labels_to_a_day_later(self):
        self.assertEqual(self.found["x"], [64, 360, 656])

    def test_each_pass_s_block_is_as_tall_as_its_highest_elevation_says(self):
        blocks = {(key, x0): (x1, tall, row_y0) for key, x0, x1, tall, row_y0 in self.found["blocks"]}
        self.assertEqual(len(blocks), 3)
        # ao-7's pass, highest at 90°: the row's full height, on the first row.
        self.assertEqual(blocks[("7530", 88.7)], (92.8, 13, 2))
        # The ISS's pass under way starts at now, on the third row; its later pass at 20° stays low.
        self.assertEqual(blocks[("25544", 64)], (67.3, 10.6, 38))
        self.assertEqual(blocks[("25544", 105.1)], (109.2, 4.8, 38))

    def test_a_press_within_4_px_of_a_pass_on_its_row_selects_it(self):
        self.assertEqual(self.found["hits"], ["7530", "7530", None, None])

    def test_the_hours_every_three_on_the_clock(self):
        ticks = self.found["ticks"]
        self.assertEqual(ticks[0], [3600, "09:00"])
        self.assertEqual(ticks[-1], [79200, "06:00"])
        self.assertEqual(len(ticks), 8)

    def test_the_selection_the_chosen_then_the_followed_then_the_first(self):
        self.assertEqual(self.found["selected"], ["2", "2", "1", None])

    def test_the_circle_where_it_is_seen(self):
        points = self.found["footprint"]
        self.assertEqual(len(points), 9)
        reach = math.degrees(math.acos(6371.0 / 6871.0))
        self.assertAlmostEqual(points[0][0], reach, places=3)       # north first
        self.assertAlmostEqual(points[4][0], -reach, places=3)      # then south
        self.assertAlmostEqual(points[2][1], reach, places=3)       # east on the equator
        self.assertAlmostEqual(points[0][1], 0, places=6)

    def test_lines_are_cut_at_the_antimeridian(self):
        east, west, plain, single = self.found["parts"]
        self.assertEqual(east, [[[0, 170], [5, 180]], [[5, -180], [10, -170]]])
        self.assertEqual(west, [[[0, -170], [5, -180]], [[5, 180], [10, 170]]])
        self.assertEqual(plain, [[[0, 0], [1, 10]]])
        self.assertEqual(single, [])

    def test_the_ground_track_leaves_out_points_off_the_map(self):
        track = self.found["track"]
        self.assertEqual(len(track), 2)
        self.assertEqual(track[0][:2], [[0, 170], [5, 179]])
        self.assertEqual(track[0][-1][1], 180)
        self.assertEqual(track[1][0][1], -180)
        self.assertEqual(track[1][-1], [15, -170])

    def test_the_circle_crossing_the_antimeridian_is_cut_twice(self):
        self.assertEqual(len(self.found["circle"]), 3)
        self.assertEqual(self.found["noCircle"], [[], [], []])

    def test_what_the_sky_plot_says(self):
        self.assertEqual(self.found["words"], {
            "head": "ISS, max 60° at 08:03",
            "label": "Sky plot of ISS's pass: rises at 07:58 in the NW, highest at 60° at 08:03, sets at 08:08 in the SE."})
        self.assertEqual(self.found["wordsUnderWay"]["label"],
                         "Sky plot of ISS's pass: highest at 60° at 08:03, sets at 08:08 in the SE.")

    def test_the_scene_the_selected_pass_and_those_up(self):
        scene = self.found["scene"]
        self.assertEqual(scene["selected"]["key"], "25544")
        self.assertEqual(scene["selected"]["name"], "ISS")
        self.assertEqual(scene["up"], [{"key": "25544", "name": "ISS", "azimuthDeg": 90, "elevationDeg": 30}])
        self.assertEqual(scene["minElevationDeg"], 10)
        self.assertIsNone(self.found["sceneNone"])


if __name__ == "__main__":
    unittest.main()
