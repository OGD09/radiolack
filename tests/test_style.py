"""Checks of the interface's look (AGENTS.md, Conventions, Visual direction;
scoping.md, 2026-12-18), its contrast computed as WCAG 2 does, a
translucent colour laid over the ground under it: every token that colours
text stands at 4.5:1 at least against each ground that it sits on; every
other colour of style.css and pair.css is a token's, at another opacity at
most, or black or white; palette.js, the canvases' palette, repeats the
screens' tokens and the font, checked in Node.js where it is installed;
nothing else names a font; and each page's theme colour is the ground that
it shows."""

import json
import re
import shutil
import subprocess
import unittest

from radiolack.server import WEB_DIR
from tests.test_shapes import contrast

NODE = shutil.which("node")
STYLE = WEB_DIR / "style.css"
PAIR_STYLE = WEB_DIR / "pair.css"
TOKEN = re.compile(r"^\s*--([a-z-]+):\s*([^;]+);", re.MULTILINE)
HEX = re.compile(r"#([0-9a-f]{6})$")
RGBA = re.compile(r"rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)$")
RGB_ANY = re.compile(r"rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*[\d.]+)?\)$")
COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
# A colour written out: a hex value, which no selector's id is, or a functional notation.
LITERAL = re.compile(r"#[0-9a-fA-F]{3,8}(?![\w-])|(?:rgba?|hsla?)\([^)]*\)")
BLACK_AND_WHITE = {(0, 0, 0), (255, 255, 255)}
FONT_NAMES = re.compile(r"\b(?:serif|sans-serif|monospace|system-ui|ui-monospace)\b")
THEME = re.compile(r'<meta name="theme-color" content="([^"]+)">')

# The grounds that text sits on: the chrome's, from its ground to a tag's tone, and the screens'.
GROUNDS = ("bg", "sheet", "raised", "well", "control", "control-hover", "control-down", "tone", "screen")
# The tints of the tags and the notices: a status colour at this opacity over a panel or a card.
TINT_ALPHA = 0.24
TINTS = ("ok", "warn", "rec")
TINTED = ("sheet", "raised")
TINTED_GROUNDS = tuple(f"{tint} on {under}" for tint in TINTS for under in TINTED)
# Each token that colours text, and the grounds that it sits on. The tags' and notices' words are the text
# or the cream; the red of a recording or an error never lies on a tone.
TEXT = {
    "text": GROUNDS + TINTED_GROUNDS,
    "muted": GROUNDS,
    "accent": GROUNDS + TINTED_GROUNDS,
    "ok": GROUNDS,
    "warn": GROUNDS,
    "rec": tuple(name for name in GROUNDS if name != "tone"),
}

PALETTE_SCRIPT = """
const p = await import(process.argv[1]);
let refused = false;
try { p.channels('#fff'); } catch { refused = true; }
console.log(JSON.stringify({
  screen: p.SCREEN, family: p.FONT_FAMILY, font: p.font(10.5), halo: p.HALO, refused,
  rgba: p.rgba('#59a7ff', 0.5), vec3: p.vec3('#59a7ff'), unit: p.unitRgba('#3ccf9a', 0.9),
}));
"""


def root_block(text):
    """style.css's `:root` block, braces included."""
    start = text.index(":root {")
    return text[start:text.index("}", start) + 1]


def tokens():
    """The `:root` block's tokens, by name."""
    return {name: value.strip() for name, value in TOKEN.findall(root_block(STYLE.read_text(encoding="utf-8")))}


def colour(value):
    """An opaque token's RGB and alpha 1, or a translucent one's RGB and alpha."""
    if match := HEX.match(value):
        digits = match[1]
        return tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4)), 1.0
    if match := RGBA.match(value):
        return (int(match[1]), int(match[2]), int(match[3])), float(match[4])
    raise ValueError(f"not a colour: {value}")


def is_colour(value):
    return bool(HEX.match(value) or RGBA.match(value))


def over(value, behind):
    """A colour laid over an opaque ground."""
    rgb, alpha = colour(value)
    return tuple(round(each * alpha + under * (1 - alpha)) for each, under in zip(rgb, behind))


def grounds(found):
    """Every ground by name: the opaque tokens, and each tint over a panel and a card."""
    named = {name: colour(found[name])[0] for name in GROUNDS}
    for tint in TINTS:
        rgb = colour(found[tint])[0]
        for under in TINTED:
            named[f"{tint} on {under}"] = over(tint_literal(rgb), named[under])
    return named


def tint_literal(rgb):
    """A tint as style.css writes it."""
    return f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, {TINT_ALPHA})"


def literal_rgb(literal):
    """A colour literal's RGB, or None for a notation that the tokens never take."""
    if literal.startswith("#"):
        digits = literal[1:].lower()
        if len(digits) == 3:
            digits = "".join(each * 2 for each in digits)
        return tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4)) if len(digits) == 6 else None
    if match := RGB_ANY.match(literal):
        return int(match[1]), int(match[2]), int(match[3])
    return None


class TokensTest(unittest.TestCase):
    """style.css's colour tokens and the colours written out beside them."""

    def test_every_text_token_stands_out_of_every_ground_it_sits_on(self):
        found = tokens()
        named = grounds(found)
        for text, under in TEXT.items():
            for name in under:
                behind = named[name]
                with self.subTest(text=text, ground=name):
                    self.assertGreaterEqual(contrast(over(found[text], behind), behind), 4.5)

    def test_the_text_on_the_cream_and_on_the_green(self):
        found = tokens()
        ink = colour(found["accent-ink"])[0]
        for name in ("accent", "ok"):
            with self.subTest(ground=name):
                self.assertGreaterEqual(contrast(ink, colour(found[name])[0]), 4.5)

    def test_the_faint_text_over_the_screens(self):
        found = tokens()
        screen = colour(found["screen"])[0]
        self.assertGreaterEqual(contrast(over(found["faint"], screen), screen), 4.5)

    def test_the_tints_are_those_that_style_css_writes(self):
        found = tokens()
        style = STYLE.read_text(encoding="utf-8")
        for tint in TINTS:
            with self.subTest(tint=tint):
                self.assertIn(tint_literal(colour(found[tint])[0]), style)

    def test_every_other_colour_is_a_token_s_or_black_or_white(self):
        found = tokens()
        allowed = {colour(value)[0] for value in found.values() if is_colour(value)} | BLACK_AND_WHITE
        for path in (STYLE, PAIR_STYLE):
            text = path.read_text(encoding="utf-8")
            if path == STYLE:
                text = text.replace(root_block(text), "")
            for literal in LITERAL.findall(COMMENT.sub("", text)):
                with self.subTest(file=path.name, colour=literal):
                    rgb = literal_rgb(literal)
                    self.assertIsNotNone(rgb)
                    self.assertIn(rgb, allowed)
                    if literal.startswith("#"):
                        # A token's own colour is written var(--name).
                        self.assertIn(rgb, BLACK_AND_WHITE)

    def test_only_the_tokens_and_palette_js_name_a_font(self):
        for path in sorted(WEB_DIR.iterdir()):
            if path.suffix not in {".css", ".html", ".js"} or path.name == "palette.js":
                continue
            text = path.read_text(encoding="utf-8")
            if path == STYLE:
                text = text.replace(root_block(text), "")
            with self.subTest(file=path.name):
                self.assertIsNone(FONT_NAMES.search(text))

    def test_each_page_s_theme_colour_is_its_ground(self):
        # The interface opens on the screens' black, the pairing page on the chrome's ground (pair.css).
        found = tokens()
        self.assertIn("background: var(--bg)", PAIR_STYLE.read_text(encoding="utf-8"))
        for page, ground in (("index.html", "screen"), ("pair.html", "bg")):
            with self.subTest(page=page):
                theme = THEME.search((WEB_DIR / page).read_text(encoding="utf-8"))
                self.assertIsNotNone(theme)
                self.assertEqual(theme[1], found[ground])


@unittest.skipUnless(NODE, "Node.js runs the interface's modules")
class PaletteTest(unittest.TestCase):
    """palette.js, run in Node.js: the screens' colours and the font that the canvases take."""

    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "--input-type=module", "-e", PALETTE_SCRIPT, (WEB_DIR / "palette.js").as_uri()],
                              capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_it_repeats_the_screens_tokens_and_the_font(self):
        found = tokens()
        screen = self.found["screen"]
        self.assertEqual(screen["background"], found["screen"])
        self.assertEqual(screen["text"], found["screen-text"])
        self.assertEqual(screen["label"], found["screen-label"])
        self.assertEqual(screen["blue"], found["vfo"])
        self.assertEqual(self.found["family"], found["font"])
        self.assertEqual(self.found["font"], f"10.5px {found['font']}")
        self.assertEqual(self.found["halo"], "rgba(10, 12, 15, 0.85)")

    def test_each_of_its_colours_is_written_in_full(self):
        for name, value in self.found["screen"].items():
            with self.subTest(colour=name):
                self.assertRegex(value, r"^#[0-9a-f]{6}$")

    def test_it_writes_a_colour_for_a_canvas_and_a_shader(self):
        self.assertEqual(self.found["rgba"], "rgba(89, 167, 255, 0.5)")
        self.assertEqual(self.found["vec3"], "(vec3(89.0, 167.0, 255.0) / 255.0)")
        for got, wanted in zip(self.found["unit"], (60 / 255, 207 / 255, 154 / 255, 0.9)):
            self.assertAlmostEqual(got, wanted)
        self.assertTrue(self.found["refused"])


if __name__ == "__main__":
    unittest.main()
