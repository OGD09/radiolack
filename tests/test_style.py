"""Checks of the interface's look (AGENTS.md, Conventions, Visual direction;
scoping.md, 2026-12-18), its contrast computed as WCAG 2 does, a
translucent colour laid over the ground under it: every token that colours
text stands at 4.5:1 at least against each ground that it sits on; colours
are written in style.css's tokens alone, which its rules and pair.css take
by var(), or at another opacity by rgba() of a token's channels, its -rgb
twin, which repeats it (color-mix() would need Safari 16.2); in palette.js,
the canvases' and the shaders' palette, which repeats the screens' tokens
and the font, checked in Node.js where it is installed; and in the files
whose colours are their data, each named here with its reason; nothing else
names a font; no emoji, and no character drawn as an icon, their escapes
and character references read; and each page's theme colour is the ground
that it shows. ReadersTest tries the readers of the files on samples."""

import fnmatch
import html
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
CHANNELS = re.compile(r"(\d{1,3}), (\d{1,3}), (\d{1,3})")
# A token at another opacity, as the rules and the tokens write it: its channels, which its -rgb twin repeats.
TWIN = re.compile(r"rgba\(\s*var\(--([a-z-]+)-rgb\)\s*,\s*(\d*\.?\d+)\s*\)")
COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
# A colour written out: a hex value after a delimiter, which no character reference is, or a colour function
# whose arguments begin with a number, which a template's ${…} and palette.js's rgba(SCREEN.text, …) do not.
HEX_LITERAL = re.compile(r"(?<![\w&#.-])#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})(?![\w-])", re.IGNORECASE)
FUNCTION_LITERAL = re.compile(r"\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(\s*(?:[-+\d.]|none\b)[^)]*\)"
                              r"|\bcolor\(\s*[a-z\d-]+\s+(?:[-+\d.]|none\b)[^)]*\)", re.IGNORECASE)
# Every colour function: a rule takes rgba() of a token's channels alone.
COLOUR_FUNCTION = re.compile(r"\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|color-mix|light-dark|device-cmyk)\(",
                             re.IGNORECASE)
# What an engine that the interface runs in may lack: color-mix() needs Safari 16.2, light-dark() Safari 17.5.
NEWER = re.compile(r"\b(?:color-mix|light-dark)\(", re.IGNORECASE)
# The dialogs' backdrop writes its black out: custom properties do not reach ::backdrop in older engines.
BLACK_AT_AN_OPACITY = re.compile(r"rgba\(0, 0, 0, [\d.]+\)")
# CSS's named colours and system colours, which no rule names: a rule takes var(); transparent and currentColor
# are not colours.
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
yellow yellowgreen
accentcolor accentcolortext activetext buttonborder buttonface buttontext canvas canvastext field fieldtext graytext
highlight highlighttext linktext mark marktext selecteditem selecteditemtext visitedtext""".split())
# The properties whose words are names that the style sheet gives, an animation's or a grid's areas, not colours.
NAME_PROPERTIES = frozenset("""
anchor-name animation animation-name container container-name content counter-increment counter-reset counter-set
font font-family grid grid-area grid-column grid-column-end grid-column-start grid-row grid-row-end grid-row-start
grid-template grid-template-areas list-style list-style-type position-anchor quotes view-transition-name""".split())
STRING = re.compile(r"\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'")
URL = re.compile(r"\burl\([^)]*\)", re.IGNORECASE)
VARIABLE = re.compile(r"var\(--[\w-]+")
# A word of a declaration's value: an identifier whole, hyphens included, and not a function's name.
IDENT = re.compile(r"(?<![\w-])-?[A-Za-z_][\w-]*(?![\w(-])")
# A style sheet read past its strings and its url(), which may hold braces and semicolons.
CSS_TOKEN = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|\burl\([^)]*\)|[{};]", re.IGNORECASE)
# Where a script gives a colour by its name: a canvas's paint, an element's colour, a gradient's stop, an attribute
# or a style's property; and where a page or an SVG file does.
NAMED_PLACES = (
    re.compile(r"\b(?:fillStyle|strokeStyle|\w*[cC]olou?r|fill|stroke)\s*=\s*[\"'`](?P<name>[A-Za-z]+)[\"'`]"),
    re.compile(r"\baddColorStop\([^,()]+,\s*[\"'`](?P<name>[A-Za-z]+)[\"'`]"),
    re.compile(r"\b(?:setAttribute|setProperty)\(\s*[\"'][\w-]+[\"']\s*,\s*[\"'`](?P<name>[A-Za-z]+)[\"'`]"),
)
NAMED_ATTRIBUTE = re.compile(
    r"\b(?:fill|stroke|stop-color|flood-color|lighting-color|color)\s*=\s*[\"'](?P<name>[A-Za-z]+)[\"']")
# A string that selects elements, and a reference to an element of the page: no colours.
SELECTOR_CALL = re.compile(r"(?:querySelector(?:All)?|closest|matches|\$\$?)\(\s*$")
REFERENCE = re.compile(r"\burl\(\s*[\"']?#[^)]*\)|\bhref\s*=\s*[\"']#[^\"']*[\"']", re.IGNORECASE)
# A script read as JavaScript reads it: after these, a slash begins a regular expression rather than a division.
IDENTIFIER = re.compile(r"[\w$]+")
BEFORE_REGEX = frozenset("(,=:[!&|?{};+-*%<>~^") | frozenset(
    {"", "return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void", "throw", "yield", "await",
     "instanceof"})
JS_ESCAPE = re.compile(r"\\u\{([0-9a-fA-F]+)\}|\\u([0-9a-fA-F]{4})|\\x([0-9a-fA-F]{2})")
CSS_ESCAPE = re.compile(r"\\([0-9a-fA-F]{1,6})\s?")
ENTITY = re.compile(r"&(?:#\d+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z\d]*);")
MARKUP = frozenset("<>&\"'")
# The files whose colours are their data, each with its reason.
DATA_COLOURS = {
    "palette.js": "the screens' colours and the waterfall's palettes, which the canvases and the shaders draw with;"
                  " PaletteTest checks those that repeat style.css's tokens",
    "shapes.js": "AIS's types' and FT8 and WSPR's bands' colours on the maps; tests/test_shapes.py computes their"
                 " contrast against the halo",
    "units.js": "the range rings' colours, which Map settings chooses among; tests/test_units.py computes their"
                " contrast against their casing",
    "bandplan-*.json": "the band plans' colours of each type of band, on the band plan strip and the overview bar",
    "favicon.svg": "the identity's icon, which packaging/identity.py draws; tests/test_identity.py checks it",
}
TEXT_FILES = {".css", ".html", ".js", ".json", ".svg"}
FONT_NAMES = re.compile(r"\b(?:serif|sans-serif|monospace|system-ui|ui-monospace)\b")
THEME = re.compile(r'<meta name="theme-color" content="([^"]+)">')
# Emoji and pictographs, anywhere: those of the astral planes, the variation selector that asks for an emoji, and
# the characters of the basic plane that are emoji, the hourglass's and the information's among them.
PICTOGRAPH = re.compile(
    "[\u203c\u2049\u2139\u231a\u231b\u2328\u23cf\u23e9-\u23f3\u23f8-\u23fa\u24c2\u25aa\u25ab\u25b6\u25c0"
    "\u25fb-\u25fe\u2600-\u27bf\u2934\u2935\u2b00-\u2bff\u3030\u303d\u3297\u3299\U0001f000-\U0001faff\ufe0f]")
# The characters that stand for icons in other programs, which a string or an element's text would begin or end
# with, or be made of: the interface's icons are SVG (icons.js). The multiplication sign, the arrows, the
# geometric shapes, the menus' dots and the information's letter.
ICON = re.compile("[\u00d7\u2039\u203a\u00ab\u00bb\u2190-\u21ff\u22ee\u22ef\u2302-\u2304\u24d8\u25a0-\u25ff"
                  "\u27f2-\u27ff\u2b00-\u2bff]")
# An arrow or the multiplication sign alone between spaces, in a string: a word of the text, "A → B", "320 × 240".
INFIX = re.compile("\\s+[\u00d7\u2190-\u21ff\u27f5-\u27ff]\\s+")
TEXT_NODE = re.compile(r">([^<]+)<")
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
    """A token's RGB and alpha: written out, or another token's channels at an opacity."""
    if match := HEX.match(value):
        return tuple(int(match[1][i:i + 2], 16) for i in (0, 2, 4)), 1.0
    if match := RGBA.match(value):
        return (int(match[1]), int(match[2]), int(match[3])), float(match[4])
    if match := TWIN.fullmatch(value):
        return tuple(int(each) for each in CHANNELS.fullmatch(found[f"{match[1]}-rgb"]).groups()), float(match[2])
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


def data_colours(path):
    """Whether a file's colours are its data, which DATA_COLOURS names."""
    return any(fnmatch.fnmatch(path.name, pattern) for pattern in DATA_COLOURS)


def declarations(text):
    """A style sheet's declarations, its comments aside, each with the selectors and at-rules around it, the
    outermost first: those of nested rules too."""
    found, around, start = [], [], 0
    text = COMMENT.sub("", text)
    for match in CSS_TOKEN.finditer(text):
        if len(match[0]) > 1:           # a string or url(), read past
            continue
        segment, start = text[start:match.start()].strip(), match.end()
        if match[0] == "{":
            around.append(segment)
            continue
        if ":" in segment and not segment.startswith("@"):
            found.append((tuple(around), segment))
        if match[0] == "}":
            around.pop()
    if around:
        raise ValueError(f"a rule left open: {around}")
    return found


def named_colours(value):
    """The named colours that a declaration's value takes, its strings, url() and variables' names aside."""
    plain = VARIABLE.sub("", URL.sub("", STRING.sub("", value)))
    return [word for word in IDENT.findall(plain) if word.lower() in NAMED_COLOURS]


def css_problems(text, found, tokens_here=False):
    """What a style sheet writes that it should take from the tokens: a colour written out, but in style.css's
    tokens (tokens_here) and the dialogs' backdrop; a colour function, but rgba() of a token's channels, which
    `found` holds; a named colour; and what an engine that the interface runs in may lack."""
    problems = NEWER.findall(COMMENT.sub("", text))
    for around, declaration in declarations(text):
        name, value = (part.strip() for part in declaration.split(":", 1))
        if tokens_here and around == (":root",) and name.startswith("--"):
            continue                    # a token, which TokensTest reads
        if any("::backdrop" in each for each in around):
            problems += [each for each in literals(value) if not BLACK_AT_AN_OPACITY.fullmatch(each)]
            continue
        problems += [match[0] for match in TWIN.finditer(value)
                     if f"{match[1]}-rgb" not in found or not 0 <= float(match[2]) <= 1]
        rest = TWIN.sub("", value)
        problems += HEX_LITERAL.findall(rest) + [match[0] for match in COLOUR_FUNCTION.finditer(rest)]
        if name.lower() not in NAME_PROPERTIES:
            problems += named_colours(value)
    return problems


def script_parts(source):
    """A script read as JavaScript reads it, roughly: its strings, each as the index of its opening quote and its
    text, a template's texts one by one, those within a ${…} included; and the script with its comments and its
    regular expressions blanked."""
    strings, code = [], list(source)
    i, n, last, depth = 0, len(source), "", []

    def blank(start, end):
        code[start:end] = " " * (end - start)

    while i < n:
        c = source[i]
        if source.startswith("//", i):
            end = source.find("\n", i)
            end = n if end < 0 else end
            blank(i, end)
            i = end
        elif source.startswith("/*", i):
            end = source.index("*/", i + 2) + 2
            blank(i, end)
            i = end
        elif c in "'\"":
            j = i + 1
            while source[j] != c:
                if source[j] == "\n":
                    raise ValueError(f"a string left open at {i}")
                j += 2 if source[j] == "\\" else 1
            strings.append((i, source[i + 1:j]))
            i, last = j + 1, "string"
        elif c == "`" or (c == "}" and depth and depth[-1] == 0):
            if c == "}":
                depth.pop()             # a ${…} ends, and its template goes on
            j = i + 1
            while source[j] != "`" and not source.startswith("${", j):
                j += 2 if source[j] == "\\" else 1
            strings.append((i, source[i + 1:j]))
            if source[j] == "`":
                i, last = j + 1, "string"
            else:
                depth.append(0)
                i, last = j + 2, "("
        elif c == "/" and last in BEFORE_REGEX:
            j, in_class = i + 1, False
            while in_class or source[j] != "/":
                if source[j] == "\n":
                    raise ValueError(f"a regular expression left open at {i}")
                if source[j] == "\\":
                    j += 1
                elif source[j] == "[":
                    in_class = True
                elif source[j] == "]":
                    in_class = False
                j += 1
            j += 1
            while j < n and (source[j].isalnum() or source[j] == "_"):
                j += 1                  # its flags
            blank(i, j)
            i, last = j, "regex"
        elif source.startswith(("++", "--"), i):
            i, last = i + 2, "++"       # after an operand: a division may follow
        elif c.isspace():
            i += 1
        elif match := IDENTIFIER.match(source, i):
            i, last = match.end(), match[0]
        else:
            if c == "{" and depth:
                depth[-1] += 1
            elif c == "}" and depth:
                depth[-1] -= 1
            i, last = i + 1, c
    if depth:
        raise ValueError("a template left open")
    return strings, "".join(code)


def script_problems(text):
    """The colours that a script writes out in its strings, but those that select elements or refer to one; the
    colours that it names where a colour goes; and what an engine that the interface runs in may lack."""
    strings, code = script_parts(text)
    problems = []
    for start, string in strings:
        if not SELECTOR_CALL.search(text[max(0, start - 40):start]):
            string = REFERENCE.sub("", string)
            problems += literals(string) + NEWER.findall(string)
    return problems + [match["name"] for pattern in NAMED_PLACES for match in pattern.finditer(code)
                       if match["name"].lower() in NAMED_COLOURS]


def page_problems(text):
    """The colours that a page, an SVG file or a data file writes out, but its theme colour and its references
    to its own elements; and the colours that its attributes name."""
    text = REFERENCE.sub("", THEME.sub("", text))
    return literals(text) + NEWER.findall(text) + [match["name"] for match in NAMED_ATTRIBUTE.finditer(text)
                                                   if match["name"].lower() in NAMED_COLOURS]


def unescaped(text, escape=None):
    """A text with its escapes read, JavaScript's or CSS's, and HTML's character references but those of markup."""
    if escape is not None:
        def read(match):
            code = int(next(group for group in match.groups() if group), 16)
            return chr(code) if code <= 0x10FFFF else "\ufffd"
        text = escape.sub(read, text).encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return ENTITY.sub(lambda match: match[0] if html.unescape(match[0]) in MARKUP else html.unescape(match[0]), text)


def drawn_as_icon(text, infix):
    """Whether a string or an element's text draws an icon with a character: made of such characters alone, or
    beginning or ending with one beside a word, as "×", "‹ Back" or "Next ›" would. Where infix is true, as in
    a script's strings, an arrow or the multiplication sign alone between spaces is a word of the text."""
    words = text.strip()
    if not words or (infix and INFIX.fullmatch(text)):
        return False
    if all(ICON.match(each) or each.isspace() for each in words):
        return True

    def beside(each):
        return each.isspace() or each.isalpha()
    return bool(ICON.match(words[0]) and beside(words[1]) or ICON.match(words[-1]) and beside(words[-2]))


def icon_problems(text, suffix):
    """The emoji, and the characters drawn as icons, that a file holds, its escapes and character references
    read: in a script's strings, a page's text and a style sheet's strings."""
    if suffix == ".js":
        strings = [unescaped(string, JS_ESCAPE) for _, string in script_parts(text)[0]]
        read, pieces = strings, [(each, True) for each in strings]
    elif suffix in {".html", ".svg"}:
        page = unescaped(KEYS_NAMED.sub("", text))
        read, pieces = [page], [(each, False) for each in TEXT_NODE.findall(page)]
    elif suffix == ".css":
        strings = [unescaped(match[0][1:-1], CSS_ESCAPE) for match in STRING.finditer(COMMENT.sub("", text))]
        read, pieces = strings, [(each, False) for each in strings]
    else:
        read, pieces = [unescaped(text, JS_ESCAPE)], []
    problems = PICTOGRAPH.findall(text) + [found for each in read for found in PICTOGRAPH.findall(each)]
    return problems + [each for each, infix in pieces if drawn_as_icon(each, infix)]


class ReadersTest(unittest.TestCase):
    """The readers of the files, on samples: what each must find, and what each must let through."""

    def test_a_script_s_strings_comments_and_regular_expressions(self):
        strings, code = script_parts(
            "const a = 'x'; // it's\n"
            "/* \"no\" */ const b = /['\"]/g.test(s) ? `t${f(`u${1}`, {c: 'v'})}w` : 2 / 3 / i++ / 4;\n"
            "class C { #fade = 0; has(o) { return #fade in o; } }\n")
        self.assertEqual([each for _, each in strings], ["x", "t", "u", "", "v", "w"])
        self.assertNotIn("it's", code)
        self.assertNotIn("no", code)
        self.assertIn("#fade in o", code)

    def test_what_a_script_writes_that_is_no_colour(self):
        self.assertEqual(script_problems(
            "class A { #add(x) {} #fade = 0; #feed; has(o) { return #face in o && this.#bead; } }\n"
            "document.querySelector('#fade'); el.closest('#face'); $('#bed');\n"
            "el.innerHTML = '<a href=\"#add\">x</a>'; mask.setAttribute('fill', 'url(#fade)');\n"
            "palette = 'gray'; colour === 'red'; label = `${w} \u00d7 ${h}`;\n"
            "ctx.fillStyle = rgba(SCREEN.text, 0.5);\n"), [])

    def test_what_a_script_writes_that_is_a_colour(self):
        self.assertEqual(script_problems(
            "ctx.fillStyle = '#fff'; el.style.cssText = 'color: RGB(1, 2, 3);'; ctx.strokeStyle = 'white';\n"
            "el.style.backgroundColor = 'Canvas'; grad.addColorStop(0, 'black'); el.setAttribute('fill', 'red');\n"
            "el.style.setProperty('--x', 'color-mix(in srgb, var(--vfo) 50%, transparent)'); mark.colour = 'grey';\n"),
            ["#fff", "RGB(1, 2, 3)", "color-mix(", "white", "Canvas", "grey", "black", "red"])

    def test_what_a_page_writes(self):
        self.assertEqual(page_problems('<a href="#add">x</a><svg><rect fill="url(#fade)"/></svg>'
                                       '<meta name="theme-color" content="#0a0c0f"><input type="color">'), [])
        self.assertEqual(page_problems('<svg><path fill="white" stroke="#123"/><stop stop-color="rgb(1 2 3)"/></svg>'),
                         ["#123", "rgb(1 2 3)", "white"])

    def test_what_a_style_sheet_writes(self):
        found = {"vfo-rgb": "89, 167, 255"}
        self.assertEqual(css_problems(
            "#fade { color: var(--text); } .a { grid-area: canvas; animation: mark 1s; transform: rotate(tan(1)); "
            "background: rgba(var(--vfo-rgb), 0.5) url(\"a;b{c}.png\"); --tint: var(--vfo); "
            "border-color: rgba( var(--vfo-rgb) ,.5 ); } "
            "dialog::backdrop { background: rgba(0, 0, 0, 0.5); }", found), [])
        self.assertEqual(css_problems(
            ".a { color: #FFF; &:hover { background: RGB(1, 2, 3); } }\n"
            ".b { outline-color: GrayText; border-color: color(xyz-d65 0.1 0.2 0.3); fill: white; }\n"
            ".c { color: color-mix(in srgb, var(--vfo) 50%, transparent); box-shadow: 0 0 rgba(var(--no-rgb), 0.5); }\n"
            ".d { color: rgba(var(--vfo-rgb), 1.5); } dialog::backdrop { background: #123456; }", found),
            ["color-mix(", "#FFF", "RGB(", "GrayText", "color(", "white", "color-mix(", "rgba(var(--no-rgb), 0.5)",
             "rgba(var(--vfo-rgb), 1.5)", "#123456"])
        self.assertEqual(css_problems(":root { --x: #fff; } .a { color: var(--x); }", found, tokens_here=True), [])
        self.assertEqual(css_problems(":root { --x: #fff; } .a { color: var(--x); }", found), ["#fff"])

    def test_what_is_drawn_as_an_icon(self):
        for script in ("a = '\u23f3 Waiting';", "b = '\u00d7';", "c = '\u2190Back';", "d = '\\u2190 Back';",
                       "e = 'Next \u203a';", "f = '&times;';", "g = `${n} \u25b6`;", "h = '\u2139';", "i = '\u25c4';"):
            with self.subTest(script=script):
                self.assertTrue(icon_problems(script, ".js"))
        for page in ("<button>&times;</button>", "<button>\n  \u00d7\n</button>", "<span>\u2190 Back</span>",
                     "<p>&#x23f3;</p>"):
            with self.subTest(page=page):
                self.assertTrue(icon_problems(page, ".html"))
        for sheet in ('.a::after { content: "\\2192"; }', '.a::after { content: "\u00d7"; }'):
            with self.subTest(sheet=sheet):
                self.assertTrue(icon_problems(sheet, ".css"))

    def test_what_is_text(self):
        for script in ("a = w + ' \u00d7 ' + h;", "b = `${w} \u00d7 ${h}`;", "c = '320 \u00d7 240';", "d = '\u00d72';",
                       "e = 'A \u2192 B';", "f = '\u00a9 2026';", "g = /[\u2190-\u2195]/;"):
            with self.subTest(script=script):
                self.assertEqual(icon_problems(script, ".js"), [])
        self.assertEqual(icon_problems("<dl><dt>\u2190 \u2192</dt><dd>Move</dd></dl><p>A &amp; B &lt; C</p>",
                                       ".html"), [])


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
                self.assertEqual(found[f"{tint}-tint"], f"rgba(var(--{tint}-rgb), {TINT_ALPHA:g})")

    def test_each_twin_repeats_its_token_s_channels(self):
        # And each serves: a rule or a token takes it.
        found = tokens()
        twins = [name[:-len("-rgb")] for name in found if name.endswith("-rgb")]
        self.assertTrue(twins)
        taken = " ".join(declaration for path in (STYLE, PAIR_STYLE)
                         for _, declaration in declarations(path.read_text(encoding="utf-8")))
        for name in twins:
            with self.subTest(token=name):
                channels = CHANNELS.fullmatch(found[f"{name}-rgb"])
                self.assertIsNotNone(channels)
                self.assertEqual((tuple(int(each) for each in channels.groups()), 1.0), colour(found[name], found))
                self.assertIn(f"var(--{name}-rgb)", taken)

    def test_the_rules_take_their_colours_from_the_tokens(self):
        # A token by var(), or at another opacity by rgba() of its channels, never a colour written out nor a
        # named one, the dialogs' backdrop excepted, which stays the one exception.
        found = tokens()
        sheets = sorted(WEB_DIR.glob("*.css"))
        self.assertLessEqual({STYLE, PAIR_STYLE}, set(sheets))
        for path in sheets:
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertTrue(declarations(text))
                self.assertEqual(css_problems(text, found, tokens_here=path == STYLE), [])
        around = [each for selectors, _ in declarations(STYLE.read_text(encoding="utf-8")) for each in selectors]
        self.assertTrue(any("::backdrop" in each for each in around))

    def test_the_other_files_take_their_colours_from_palette_js_or_the_tokens(self):
        # A page's theme colour, which a meta element takes without a variable, is checked below.
        for path in sorted(WEB_DIR.iterdir()):
            if path.suffix not in TEXT_FILES or path.suffix == ".css" or data_colours(path):
                continue
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertEqual(script_problems(text) if path.suffix == ".js" else page_problems(text), [])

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
            if path.suffix in TEXT_FILES:
                with self.subTest(file=path.name):
                    self.assertEqual(icon_problems(path.read_text(encoding="utf-8"), path.suffix), [])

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
    """palette.js, run in Node.js: the screens' colours and the font that the canvases and the shaders take."""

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
        self.assertEqual(screen["cream"], found["accent"])
        self.assertEqual(screen["red"], found["rec"])
        self.assertEqual(screen["white"], found["white"])
        self.assertEqual(screen["black"], found["black"])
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
