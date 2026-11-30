"""Tests for what the interface's page declares to the browser that shows
it: on iOS, a Home Screen web app draws the page under the status bar, as
Safari does, and what sits at the top keeps clear of that bar."""

import re
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "src" / "radiolack" / "web"


def meta(page: str, name: str) -> str | None:
    """The content of the page's meta element named ``name``, or None."""
    found = re.search(rf'<meta name="{re.escape(name)}" content="([^"]*)">', page)
    return found.group(1) if found else None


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
        style = (WEB / "style.css").read_text(encoding="utf-8")
        tops = re.findall(r"#marks \{[^}]*?\btop: ([^;]+);", style)
        self.assertEqual(len(tops), 2, tops)     # the usual one and the short viewport's
        for top in tops:
            self.assertIn("env(safe-area-inset-top)", top)


if __name__ == "__main__":
    unittest.main()
