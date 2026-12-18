"""Checks of the interface's colour tokens (web/style.css's `:root`): every
token that colours text stands at 4.5:1 at least against each background
that text sits on, as AGENTS.md's Visual direction asks, computed as WCAG 2
does, a translucent colour laid over the background under it."""

import pathlib
import re
import unittest

from tests.test_shapes import contrast

STYLE = pathlib.Path(__file__).resolve().parents[1] / "src" / "radiolack" / "web" / "style.css"
TOKEN = re.compile(r"^\s*--([a-z-]+):\s*([^;]+);", re.MULTILINE)
HEX = re.compile(r"#([0-9a-f]{6})$")
RGBA = re.compile(r"rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)$")

# The tokens that colour text, and the backgrounds that it sits on: the page,
# the menu's sheet, and a control's or a hovered control's fill over it. The
# faint text, the status line's, lies on the page alone: a control hovered
# turns it to --text.
TEXT = ("text", "muted", "faint", "accent", "ok", "warn", "rec")
OVER_SHEET = ("control", "control-hover")
PAGE_ONLY = ("faint",)


def tokens():
    """The `:root` block's tokens, by name."""
    root = STYLE.read_text(encoding="utf-8").split(":root {", 1)[1].split("}", 1)[0]
    return {name: value.strip() for name, value in TOKEN.findall(root)}


def colour(value):
    """An opaque token's RGB and alpha 1, or a translucent one's RGB and alpha."""
    if match := HEX.match(value):
        digits = match[1]
        return tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4)), 1.0
    if match := RGBA.match(value):
        return (int(match[1]), int(match[2]), int(match[3])), float(match[4])
    raise ValueError(f"not a colour: {value}")


def over(value, behind):
    """A colour laid over an opaque background."""
    rgb, alpha = colour(value)
    return tuple(round(each * alpha + under * (1 - alpha)) for each, under in zip(rgb, behind))


class TokensTest(unittest.TestCase):
    """style.css's colour tokens."""

    def test_every_text_token_stands_out_of_every_background(self):
        found = tokens()
        page = colour(found["bg"])[0]
        sheet = colour(found["sheet"])[0]
        backgrounds = {"bg": page, "sheet": sheet}
        for name in OVER_SHEET:
            backgrounds[name] = over(found[name], sheet)
        for text in TEXT:
            for name, behind in backgrounds.items():
                if text in PAGE_ONLY and name in OVER_SHEET:
                    continue
                with self.subTest(text=text, background=name):
                    self.assertGreaterEqual(contrast(over(found[text], behind), behind), 4.5)

    def test_the_sheet_is_the_panel_made_opaque(self):
        found = tokens()
        rgb, alpha = colour(found["panel"])
        self.assertLess(alpha, 1)
        self.assertEqual(colour(found["sheet"]), (rgb, 1.0))


if __name__ == "__main__":
    unittest.main()
