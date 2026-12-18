"""Checks of the interface's look (AGENTS.md, Conventions, Visual direction;
scoping.md, 2026-12-18), its contrast computed as WCAG 2 does, a
translucent colour laid over the ground under it: every token that colours
text stands at 4.5:1 at least against each ground that it sits on; colours
are written in style.css's tokens alone, which its rules and pair.css take
by var() or color-mix(), and in palette.js, the canvases' palette, which
repeats the screens' tokens and the font, checked in Node.js where it is
installed, and in the files whose colours are their data, each named here
with its reason; nothing else names a font; no emoji, and no character
drawn as an icon; and each page's theme colour is the ground that it
shows."""

import fnmatch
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
# A token at another opacity, as the rules and the tokens write it, and any color-mix() as a rule may write it.
MIX = re.compile(r"color-mix\(in srgb, var\(--([a-z-]+)\) ([\d.]+)%, transparent\)$")
ANY_MIX = re.compile(r"color-mix\([^()]*(?:\([^()]*\)[^()]*)*\)")
COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
# A colour written out: a hex value after a delimiter, which no id, private name or character reference is, or
# a functional notation with its numbers, which a template's ${…} and palette.js's rgba(SCREEN.text, …) are not.
HEX_LITERAL = re.compile(r"(?<![\w&#.-])#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})(?![\w-])")
FUNCTION_LITERAL = re.compile(
    r"\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(\s*[-+\d.][^)]*\)|\bcolor\(\s*[a-z-]+\s+[-+\d.][^)]*\)")
# CSS's named colours, which no rule names: a rule takes var(), as transparent and currentColor alone are not colours.
NAMED_COLOURS = frozenset("""
aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown burlywood
cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod darkgray
darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen
darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue
firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey honeydew
hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan
lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue lightslategray
lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine mediumblue
mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise mediumvioletred
midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid
palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple
rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue slateblue
slategray slategrey snow springgreen steelblue tan teal thistle tomato turquoise violet wheat white whitesmoke
yellow yellowgreen""".split())
RULE_BODY = re.compile(r"\{([^{}]*)\}")
STRING = re.compile(r"\"[^\"]*\"|'[^']*'")
VARIABLE = re.compile(r"var\(--[\w-]+")
WORD = re.compile(r"[A-Za-z]+")
# The one rule that writes a colour out: custom properties do not reach ::backdrop in older engines.
BACKDROP_RULE = re.compile(r"[^{}]*::backdrop[^{}]*\{[^}]*\}")
# The files whose colours are their data, each with its reason.
DATA_COLOURS = {
    "palette.js": "the screens' colours and the waterfall's palettes, which the canvases and the shaders draw with;"
                  " PaletteTest checks those that repeat style.css's tokens",
    "shapes.js": "AIS's types' colours on the maps; tests/test_shapes.py computes their contrast against the halo",
    "units.js": "the range rings' colours, which Map settings chooses among; tests/test_units.py computes their"
                " contrast against their casing",
    "bandplan-*.json": "the band plans' colours of each type of band, on the band plan strip and the overview bar",
    "favicon.svg": "the identity's icon, which packaging/identity.py draws; tests/test_identity.py checks it",
}
TEXT_FILES = {".css", ".html", ".js", ".json", ".svg"}
FONT_NAMES = re.compile(r"\b(?:serif|sans-serif|monospace|system-ui|ui-monospace)\b")
THEME = re.compile(r'<meta name="theme-color" content="([^"]+)">')
# Emoji and pictographs, and the characters that stand for icons in other programs, which a string or an
# element's text would begin or end with, or be made of: the interface's icons are SVG (icons.js).
PICTOGRAPH = re.compile("[\u2600-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff\ufe0f]")
ICON_CHARACTERS = "\u00d7\u2039\u203a\u00ab\u00bb\u2190-\u2195\u25b2-\u25c2\u2630\u22ee\u22ef\u27f3\u21bb\u21ba\u25cb\u25cf\u25c9"
ICON_STRING = re.compile(f"[\"'`]\\s*[{ICON_CHARACTERS}][{ICON_CHARACTERS}\\s]*[\"'`]|[\"'`][{ICON_CHARACTERS}]\\s|\\s[{ICON_CHARACTERS}][\"'`]")
ICON_TEXT = re.compile(f">\\s*[{ICON_CHARACTERS}]|[{ICON_CHARACTERS}]\\s*<")
# The keyboard help names the arrow keys by their arrows.
KEYS_NAMED = re.compile(r"<dt>[^<]*</dt>")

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


def colour(value, found):
    """A token's RGB and alpha: written out, or another token's at an opacity."""
    if match := HEX.match(value):
        return tuple(int(match[1][i:i + 2], 16) for i in (0, 2, 4)), 1.0
    if match := RGBA.match(value):
        return (int(match[1]), int(match[2]), int(match[3])), float(match[4])
    if match := MIX.match(value):
        rgb, alpha = colour(found[match[1]], found)
        return rgb, alpha * float(match[2]) / 100
    raise ValueError(f"not a colour: {value}")


def over(painted, behind):
    """A colour, its RGB and alpha, laid over an opaque ground."""
    rgb, alpha = painted
    return tuple(round(each * alpha + under * (1 - alpha)) for each, under in zip(rgb, behind))


def grounds(found):
    """Every ground by name: the opaque tokens, and each tint over a panel and a card."""
    named = {name: colour(found[name], found)[0] for name in GROUNDS}
    for tint in TINTS:
        for under in TINTED:
            named[f"{tint} on {under}"] = over(colour(found[f"{tint}-tint"], found), named[under])
    return named


def literals(text):
    """The colours that a text writes out."""
    return HEX_LITERAL.findall(text) + FUNCTION_LITERAL.findall(text)


def named_colours(css):
    """The named colours that a style sheet's declarations take, their strings and variables' names aside."""
    named = []
    for body in RULE_BODY.findall(css):
        for declaration in body.split(";"):
            if ":" in declaration:
                value = VARIABLE.sub("", STRING.sub("", declaration.split(":", 1)[1]))
                named += [word for word in WORD.findall(value) if word.lower() in NAMED_COLOURS]
    return named


def rules(path):
    """A style sheet without its comments, and style.css without its tokens."""
    text = COMMENT.sub("", path.read_text(encoding="utf-8"))
    return text.replace(root_block(text), "") if path == STYLE else text


def data_colours(path):
    """Whether a file's colours are its data, which DATA_COLOURS names."""
    return any(fnmatch.fnmatch(path.name, pattern) for pattern in DATA_COLOURS)


class TokensTest(unittest.TestCase):
    """style.css's colour tokens, and the colours that the rest of the interface takes from them."""

    def test_every_text_token_stands_out_of_every_ground_it_sits_on(self):
        found = tokens()
        named = grounds(found)
        for text, under in TEXT.items():
            for name in under:
                behind = named[name]
                with self.subTest(text=text, ground=name):
                    self.assertGreaterEqual(contrast(over(colour(found[text], found), behind), behind), 4.5)

    def test_the_text_on_the_cream_and_on_the_green(self):
        found = tokens()
        ink = colour(found["accent-ink"], found)[0]
        for name in ("accent", "ok"):
            with self.subTest(ground=name):
                self.assertGreaterEqual(contrast(ink, colour(found[name], found)[0]), 4.5)

    def test_the_faint_text_over_the_screens(self):
        found = tokens()
        screen = colour(found["screen"], found)[0]
        self.assertGreaterEqual(contrast(over(colour(found["faint"], found), screen), screen), 4.5)

    def test_each_tint_is_its_status_colour_faint(self):
        found = tokens()
        for tint in TINTS:
            with self.subTest(tint=tint):
                self.assertEqual(found[f"{tint}-tint"],
                                 f"color-mix(in srgb, var(--{tint}) {TINT_ALPHA * 100:g}%, transparent)")

    def test_the_rules_take_their_colours_from_the_tokens(self):
        # A token by var(), or at another opacity by color-mix(), never a colour written out nor a named one.
        sheets = sorted(WEB_DIR.glob("*.css"))
        self.assertLessEqual({STYLE, PAIR_STYLE}, set(sheets))
        for path in sheets:
            text = rules(path)
            with self.subTest(file=path.name):
                backdrop = BACKDROP_RULE.search(text)
                if path == STYLE:
                    self.assertIsNotNone(backdrop)
                    for literal in literals(backdrop[0]):
                        self.assertRegex(literal, r"^rgba\(0, 0, 0, [\d.]+\)$")    # black at an opacity
                    text = text.replace(backdrop[0], "")
                declarations = " ".join(RULE_BODY.findall(text))     # an id in a selector is no colour
                self.assertTrue(declarations)
                self.assertEqual(literals(declarations), [])
                self.assertEqual(named_colours(text), [])

    def test_each_color_mix_takes_a_token_at_an_opacity(self):
        found = tokens()
        mixes = [mix for path in sorted(WEB_DIR.glob("*.css")) for mix in ANY_MIX.findall(rules(path))]
        self.assertTrue(mixes)
        for mix in mixes:
            with self.subTest(colour=mix):
                match = MIX.match(mix)
                self.assertIsNotNone(match)
                self.assertIn(match[1], found)

    def test_the_other_files_take_their_colours_from_palette_js_or_the_tokens(self):
        # A page's theme colour, which a meta element takes without a variable, is checked below.
        for path in sorted(WEB_DIR.iterdir()):
            if path.suffix not in TEXT_FILES or path.suffix == ".css" or data_colours(path):
                continue
            with self.subTest(file=path.name):
                self.assertEqual(literals(THEME.sub("", path.read_text(encoding="utf-8"))), [])

    def test_each_file_whose_colours_are_data_holds_some(self):
        # So that the list stays the list of what it lets through.
        for pattern in DATA_COLOURS:
            paths = [path for path in sorted(WEB_DIR.iterdir()) if fnmatch.fnmatch(path.name, pattern)]
            with self.subTest(files=pattern):
                self.assertTrue(paths)
                for path in paths:
                    self.assertTrue(literals(path.read_text(encoding="utf-8")), path.name)

    def test_no_emoji_and_no_character_drawn_as_an_icon(self):
        for path in sorted(WEB_DIR.iterdir()):
            if path.suffix not in TEXT_FILES:
                continue
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertEqual(PICTOGRAPH.findall(text), [])
                self.assertEqual(ICON_STRING.findall(text), [])
                if path.suffix == ".html":
                    self.assertEqual(ICON_TEXT.findall(KEYS_NAMED.sub("", text)), [])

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
        self.assertEqual(screen["white"], found["white"])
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
