"""Tests for what the interface's page declares to the browser that shows
it: on iOS, a Home Screen web app draws the page under the status bar, as
Safari does, and what sits at the top, the dialogs included, keeps clear of
that bar."""

import re
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "src" / "radiolack" / "web"

SIDES = ("top", "right", "bottom", "left")


def meta(page: str, name: str) -> str | None:
    """The content of the page's meta element named ``name``, or None."""
    found = re.search(rf'<meta name="{re.escape(name)}" content="([^"]*)">', page)
    return found.group(1) if found else None


def rules(style: str) -> list[tuple[list[str], dict[str, str]]]:
    """The stylesheet's rules, those within at-rules included, each as its
    selectors and its declarations."""
    found = []
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", style, flags=re.S)):
        declarations = {}
        for declaration in body.split(";"):
            name, colon, value = declaration.partition(":")
            if colon:
                declarations[name.strip()] = value.strip()
        found.append(([selector.strip() for selector in selectors.split(",")], declarations))
    return found


class PageHeadTest(unittest.TestCase):
    def setUp(self):
        self.page = (WEB / "index.html").read_text(encoding="utf-8")

    def test_a_home_screen_app_draws_the_page_under_the_status_bar(self):
        # Below a status bar that iOS kept apart, WebKit 26 placed touches
        # about the bar's height below what it drew.
        self.assertIn("viewport-fit=cover", meta(self.page, "viewport") or "")
        self.assertEqual(meta(self.page, "apple-mobile-web-app-status-bar-style"), "black-translucent")
        self.assertEqual(meta(self.page, "apple-mobile-web-app-capable"), "yes")
        self.assertEqual(meta(self.page, "mobile-web-app-capable"), "yes")

    def test_the_bookmarks_marks_keep_clear_of_the_status_bar(self):
        # They stand on the frequency scale, at the spectrum's foot
        # (scoping.md, 2026-12-07), never placed from the page's top, where
        # the status bar lies.
        marks = [declarations for selectors, declarations in rules((WEB / "style.css").read_text(encoding="utf-8"))
                 if "#marks" in selectors]
        self.assertTrue(marks)
        self.assertEqual(marks[0].get("bottom"), "18px")    # the scale's height
        for declarations in marks:
            self.assertNotIn("top", declarations)

    def test_the_dialogs_keep_clear_of_the_status_bar_and_the_home_indicator(self):
        # Centred within the safe area and smaller than it: centred on the
        # whole page, the legal notice's close button lay under the status
        # bar (issue #146). Every dialog may grow as large as the page.
        dialogs = re.findall(r'<dialog id="([^"]+)"', self.page)
        self.assertIn("legal-dialog", dialogs)
        style = rules((WEB / "style.css").read_text(encoding="utf-8"))
        for dialog in dialogs:
            with self.subTest(dialog=dialog):
                values: dict[str, list[str]] = {}
                for selectors, declarations in style:
                    if any(re.fullmatch(rf"#{dialog}(\[open\])?", selector) for selector in selectors):
                        for name in (*SIDES, "max-width", "max-height"):
                            if name in declarations:
                                values.setdefault(name, []).append(declarations[name])
                for side in SIDES:
                    self.assertEqual(values.get(side), [f"env(safe-area-inset-{side})"], side)
                for name, sides in (("max-width", ("left", "right")), ("max-height", ("top", "bottom"))):
                    self.assertTrue(values.get(name), name)
                    for value in values[name]:
                        for side in sides:
                            self.assertIn(f"env(safe-area-inset-{side})", value, name)


if __name__ == "__main__":
    unittest.main()
