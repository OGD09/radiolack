"""Checks of the units that the decoders' results and their maps show
(units.js), a typed module, without a browser: Node.js runs a script that
imports it from the interface's folder and prints what it gives, as JSON;
and of Decode's Units part in index.html, whose choices must be the
module's. The rings' colours are checked against WCAG's contrast, apart
from the module's computation. Skipped where Node.js is not installed; GitHub's runners and the
type check's job have it."""

import json
import re
import shutil
import subprocess
import unittest

from radiolack.server import WEB_DIR

NODE = shutil.which("node")


def over(top, alpha, bottom):
    """``top`` at ``alpha`` over ``bottom``, as a canvas paints it."""
    return tuple(alpha * t + (1 - alpha) * b for t, b in zip(top, bottom))


def contrast(a, b):
    """WCAG's contrast ratio between two colours."""
    def luminance(rgb):
        r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (v / 255 for v in rgb))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)

SCRIPT = """
const u = await import(process.argv[1]);
const METRIC = { distance: 'km', altitude: 'm', speed: 'km_h', verticalRate: 'm_s', pressure: 'bar' };
console.log(JSON.stringify({
  choices: Object.fromEntries(Object.entries(u.UNIT_CHOICES).map(([q, units]) => [q, Object.keys(units)])),
  defaults: u.DEFAULT_UNITS,
  rings: [u.RING_CHOICES, u.RING_COUNT],
  fields: ['altitude_ft', 'vertical_rate_ft_min', 'speed_kt', 'ground_speed_km_h', 'range_mi', 'height_m',
    'climb_m_s', 'pressure_kpa', 'ft', '_ft', 'track_deg', 'frames', 'altitude_feet', 'pressure_hpa'].map(u.fieldUnit),
  checked: [u.checkedUnits({}), u.checkedUnits(METRIC),
    u.checkedUnits({ distance: 'm', altitude: 'km', speed: 3, verticalRate: 'toString', pressure: 'hpa' })],
  texts: [
    u.quantityText(32000, 'altitude', 'ft', u.DEFAULT_UNITS), u.quantityText(12.25, 'distance', 'nm', u.DEFAULT_UNITS),
    u.quantityText(32000, 'altitude', 'ft', METRIC), u.quantityText(1000, 'altitude', 'm', u.DEFAULT_UNITS),
    u.quantityText(100, 'speed', 'kt', METRIC), u.quantityText(100, 'speed', 'km_h', u.DEFAULT_UNITS),
    u.quantityText(-640, 'verticalRate', 'ft_min', METRIC), u.quantityText(-5, 'verticalRate', 'ft_min', METRIC),
    u.quantityText(-0.004, 'distance', 'nm', METRIC), u.quantityText(1, 'distance', 'mi', METRIC),
    u.quantityText(230, 'pressure', 'kpa', u.DEFAULT_UNITS), u.quantityText(230, 'pressure', 'kpa', METRIC),
    u.quantityText(230, 'pressure', 'kpa', { ...METRIC, pressure: 'psi' }),
    u.quantityText(0.4, 'speed', 'kt', METRIC), u.quantityText(1.3, 'speed', 'kt', { ...METRIC, speed: 'mph' }),
    u.quantityText(12.3, 'speed', 'kt', METRIC)],
  ringTexts: u.RING_CHOICES.map((c) => u.ringChoiceText(c, 'km')),
  ringDistances: [
    u.ringDistances('auto', 'nm', 100000), u.ringDistances('auto', 'km', 3000), u.ringDistances('auto', 'km', 50),
    u.ringDistances('auto', 'km', 2000000), u.ringDistances('auto', 'mi', 0), u.ringDistances('none', 'nm', 100000),
    u.ringDistances('25', 'mi', 1)].map((rings) => rings.map((r) => [Math.round(r.metres * 1000) / 1000, r.text])),
  ringColours: [Object.keys(u.RING_COLOURS), u.DEFAULT_RING_COLOUR],
  ringColour: Object.fromEntries(Object.keys(u.RING_COLOURS).map((name) => [name, u.ringColour(name)])),
  unknownColours: ['purple', '', null, 3, 'toString', 'BLUE'].map(u.ringColour),
}));
"""


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class UnitsTest(unittest.TestCase):
    """units.js, run in Node.js, and the Units part that offers its choices."""

    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "units.js").as_uri()],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_aviation_s_units_by_default(self):
        self.assertEqual(self.found["defaults"],
                         {"distance": "nm", "altitude": "ft", "speed": "kt", "verticalRate": "ft_min",
                          "pressure": "kpa"})
        self.assertEqual(self.found["rings"], [["auto", "none", "10", "25", "50", "100"], 5])

    def test_a_field_s_unit_from_its_key_s_end(self):
        self.assertEqual(self.found["fields"], [
            {"base": "altitude", "quantity": "altitude", "unit": "ft"},
            {"base": "vertical_rate", "quantity": "verticalRate", "unit": "ft_min"},
            {"base": "speed", "quantity": "speed", "unit": "kt"},
            {"base": "ground_speed", "quantity": "speed", "unit": "km_h"},
            {"base": "range", "quantity": "distance", "unit": "mi"},
            {"base": "height", "quantity": "altitude", "unit": "m"},
            {"base": "climb", "quantity": "verticalRate", "unit": "m_s"},
            # A tyre's pressure; a weather station's, in hPa, converts none.
            {"base": "pressure", "quantity": "pressure", "unit": "kpa"},
            None, None, None, None, None, None])

    def test_the_units_chosen_each_or_its_default(self):
        metric = {"distance": "km", "altitude": "m", "speed": "km_h", "verticalRate": "m_s", "pressure": "bar"}
        defaults = self.found["defaults"]
        self.assertEqual(self.found["checked"], [defaults, metric, defaults])

    def test_a_value_in_the_unit_chosen(self):
        # As it is in its own unit; converted and rounded otherwise, a rounded zero without its sign.
        self.assertEqual(self.found["texts"], [
            "32,000 ft", "12.25 NM", "9,754 m", "3,281 ft", "185 km/h", "54 kt", "-3.3 m/s", "0 m/s", "0 km",
            "1.6 km", "230 kPa", "2.3 bar", "33.4 psi",
            # A slow speed, a current's or a drifting ship's, keeps its tenth.
            "0.7 km/h", "1.5 mph", "23 km/h"])

    def test_the_range_rings(self):
        self.assertEqual(self.found["ringTexts"],
                         ["Automatic", "None", "Every 10 km", "Every 25 km", "Every 50 km", "Every 100 km"])
        nm, km, mi = 1852, 1000, 1609.344
        expected = [
            # 100 km across half the view: five rings of 10 NM; of 0.5 km for 3 km; 0.1 at least.
            [[10 * n * nm, f"{10 * n} NM"] for n in range(1, 6)],
            [[0.5 * n * km, f"{0.5 * n:g} km"] for n in range(1, 6)],
            [[0.1 * n * km, f"{0.1 * n:.1f} km"] for n in range(1, 6)],
            [[200 * n * km, f"{200 * n:,} km"] for n in range(1, 6)],
            [[0.1 * n * mi, f"{0.1 * n:.1f} mi"] for n in range(1, 6)],
            [],
            # A step chosen whatever the view.
            [[25 * n * mi, f"{25 * n} mi"] for n in range(1, 6)],
        ]
        found = self.found["ringDistances"]
        self.assertEqual(len(found), len(expected))
        for rings, wanted in zip(found, expected):
            self.assertEqual([text for _, text in rings], [text for _, text in wanted])
            for (metres, _), (wanted_metres, _) in zip(rings, wanted):
                self.assertAlmostEqual(metres, wanted_metres, places=3)

    def test_the_units_part_offers_the_module_s_choices(self):
        page = (WEB_DIR / "index.html").read_text(encoding="utf-8")

        def options(select_id):
            found = re.search(rf'<select id="{select_id}">(.*?)</select>', page, re.S)
            self.assertIsNotNone(found, select_id)
            return re.findall(r'<option value="([^"]*)"', found.group(1))

        choices = self.found["choices"]
        self.assertEqual(options("unit-distance"), choices["distance"])
        self.assertEqual(options("unit-altitude"), choices["altitude"])
        self.assertEqual(options("unit-speed"), choices["speed"])
        self.assertEqual(options("unit-vertical-rate"), choices["verticalRate"])
        self.assertEqual(options("unit-pressure"), choices["pressure"])
        # The rings and their colour are each map's, in its Map settings (mapsettings.js), which the module fills.
        self.assertNotIn('id="map-rings"', page)

    def test_the_rings_colours_blue_first_and_by_default(self):
        names, default = self.found["ringColours"]
        self.assertEqual(names, ["blue", "white", "yellow", "orange", "red", "green", "black"])
        self.assertEqual(default, "blue")
        # Blue is the accent that the rings always took, which Natural Earth's background keeps.
        self.assertEqual(self.found["ringColour"]["blue"], {"rgb": [89, 167, 255], "dark": False})

    def test_an_unknown_ring_colour_is_the_default(self):
        self.assertEqual(self.found["unknownColours"], [self.found["ringColour"]["blue"]] * 6)

    def test_each_ring_colour_stands_out_from_its_casing(self):
        # A dark colour takes the light casing, the others the dark one, and each line, at the opacity that
        # mapview.js draws over a casing, keeps 3:1 at least against its casing over light and dark tiles.
        dark_casing, light_casing, dim = (10, 12, 15), (215, 221, 229), (10, 12, 15)
        tiles = [(242, 239, 233), (170, 211, 223), (255, 255, 255), (200, 250, 204), (31, 33, 36), (10, 12, 15)]
        for name, colour in self.found["ringColour"].items():
            with self.subTest(colour=name):
                rgb = tuple(colour["rgb"])
                self.assertEqual(colour["dark"], name == "black")
                casing = light_casing if colour["dark"] else dark_casing
                for tile in tiles:
                    dimmed = over(dim, 0.45, tile)
                    under = over(casing, 0.85, dimmed)
                    self.assertGreaterEqual(contrast(over(rgb, 0.75, under), under), 3, tile)


if __name__ == "__main__":
    unittest.main()
