"""Tests for the native window helpers that run without GTK or a display."""

import ast
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from radiolack import PROJECT_URL, report, window

ORIGIN = window._origin("http://127.0.0.1:8000/")


class OriginTest(unittest.TestCase):
    def test_same_origin(self):
        for uri in ("http://127.0.0.1:8000/", "http://127.0.0.1:8000/x?y#z", "HTTP://127.0.0.1:8000"):
            with self.subTest(uri=uri):
                self.assertEqual(window._origin(uri), ORIGIN)

    def test_other_origins(self):
        for uri in ("http://127.0.0.1:8001/", "https://127.0.0.1:8000/", "http://localhost:8000/",
                    "http://127.0.0.1/", "http://127.0.0.1:99999/", "file:///tmp/a.html",
                    "about:blank", "data:text/html,x"):
            with self.subTest(uri=uri):
                self.assertNotEqual(window._origin(uri), ORIGIN)


class FakeDecision:
    def __init__(self, uri):
        request = SimpleNamespace(get_uri=lambda: uri)
        self._action = SimpleNamespace(get_request=lambda: request)
        self.ignored = False

    def get_navigation_action(self):
        return self._action

    def ignore(self):
        self.ignored = True


DECISION = SimpleNamespace(NAVIGATION_ACTION=0, NEW_WINDOW_ACTION=1, RESPONSE=2)
FAKE_WEBKIT = SimpleNamespace(PolicyDecisionType=DECISION)


class StayOnOriginTest(unittest.TestCase):
    def decide(self, uri, decision_type):
        decision = FakeDecision(uri)
        handled = window._stay_on_origin(None, decision, decision_type, ORIGIN, FAKE_WEBKIT)
        self.assertEqual(handled, decision.ignored)
        return decision.ignored

    def test_allows_navigation_within_interface(self):
        self.assertFalse(self.decide("http://127.0.0.1:8000/", DECISION.NAVIGATION_ACTION))

    def test_refuses_navigation_elsewhere(self):
        for uri in ("https://radiolack.example/", "file:///home/user/picture.png"):
            with self.subTest(uri=uri):
                self.assertTrue(self.decide(uri, DECISION.NAVIGATION_ACTION))

    def test_refuses_new_windows(self):
        self.assertTrue(self.decide("http://127.0.0.1:8000/", DECISION.NEW_WINDOW_ACTION))

    def test_opens_the_project_pages_in_the_web_browser(self):
        for uri in (PROJECT_URL, f"{PROJECT_URL}/", f"{report.ISSUES_URL}?body=%2A%2AWhat+happened%2A%2A",
                    report.ISSUES_URL, f"{PROJECT_URL}/blob/main/LICENSE", f"{PROJECT_URL}#legal-notice"):
            for decision_type in (DECISION.NEW_WINDOW_ACTION, DECISION.NAVIGATION_ACTION):
                with (self.subTest(uri=uri, decision_type=decision_type),
                      mock.patch.object(window, "_open_outside") as open_outside):
                    self.assertTrue(self.decide(uri, decision_type))
                    open_outside.assert_called_once_with(uri)

    def test_opens_no_other_page_in_the_web_browser(self):
        for uri in ("http://github.com/OGD09/radiolack", "https://example.com/OGD09/radiolack",
                    "https://someone@github.com/OGD09/radiolack", "https://github.com:444/OGD09/radiolack",
                    "https://github.com/OGD09", "https://github.com/OGD09/other", "https://github.com/OGD09/radiolack-fork",
                    "https://github.com/OGD09/radiolack/../other", "https://github.com/OGD09/radiolack/%2e%2E/other",
                    "https://github.com/OGD09/radiolack/..\\..\\other", "https://github.com/OGD09/radiolack/.\t./other",
                    "https://github.com/OGD09/radiolack/issues new", "https://github.com/OGD09/radiolack/./issues"):
            with self.subTest(uri=uri), mock.patch.object(window, "_open_outside") as open_outside:
                self.assertTrue(self.decide(uri, DECISION.NEW_WINDOW_ACTION))
                open_outside.assert_not_called()

    def test_opens_every_link_of_the_interface_that_leaves_it(self):
        page = (Path(window.__file__).parent / "web" / "index.html").read_text(encoding="utf-8")
        links = [href for href in re.findall(r'\bhref="([^"]*)"', page) if re.match(r"[a-z]+:", href)]
        self.assertGreaterEqual(len(links), 3)      # About's links and the licence's
        for href in links:
            with self.subTest(href=href):
                self.assertTrue(window._is_project_page(href))

    def test_leaves_responses_alone(self):
        decision = SimpleNamespace(ignore=mock.Mock())
        self.assertFalse(window._stay_on_origin(None, decision, DECISION.RESPONSE, ORIGIN, FAKE_WEBKIT))
        decision.ignore.assert_not_called()


class ShowTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(report, "_window", None))     # show() names its toolkit there
        self.enterContext(mock.patch.dict(os.environ))     # show() sets CPU_PAINTING's variable

    def test_keeps_no_browser_data_on_disk(self):
        # A persistent context would fill ~/.local/share/radiolack and ~/.cache/radiolack at each start.
        Gdk, GLib, Gtk, WebKit2 = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
        with mock.patch.object(window, "_load_toolkit", return_value=(Gdk, GLib, Gtk, WebKit2)):
            window.show("http://127.0.0.1:8000/")
        WebKit2.WebContext.new_ephemeral.assert_called_once_with()
        self.assertIs(WebKit2.WebView.call_args.kwargs["web_context"], WebKit2.WebContext.new_ephemeral.return_value)
        WebKit2.WebView.return_value.load_uri.assert_called_once_with("http://127.0.0.1:8000/")

    def test_names_its_toolkit_for_the_reports(self):
        Gdk, GLib, Gtk, WebKit2 = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
        for module, version in ((Gtk, (3, 24, 38)), (WebKit2, (2, 50, 6))):
            module.get_major_version.return_value, module.get_minor_version.return_value, \
                module.get_micro_version.return_value = version
        with mock.patch.object(window, "_load_toolkit", return_value=(Gdk, GLib, Gtk, WebKit2)), \
                mock.patch.object(report, "set_window") as set_window:
            window.show("http://127.0.0.1:8000/")
        set_window.assert_called_once_with("GTK 3.24.38, WebKitGTK 2.50.6")

    def test_saves_the_downloads(self):
        Gdk, GLib, Gtk, WebKit2 = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
        with mock.patch.object(window, "_load_toolkit", return_value=(Gdk, GLib, Gtk, WebKit2)):
            window.show("http://127.0.0.1:8000/")
        WebKit2.WebContext.new_ephemeral.return_value.connect.assert_called_once_with(
            "download-started", window._save_download, WebKit2.WebView.return_value, GLib)

    def test_has_webkit_paint_on_the_cpu_unless_set_otherwise(self):
        # Skia's GPU painting crashed WebKitGTK 2.50's web process; a value the user set stays.
        name, value = window.CPU_PAINTING
        for preset, expected in ((None, value), ("0", "0")):
            with self.subTest(preset=preset), mock.patch.dict(os.environ):
                os.environ.pop(name, None)
                if preset is not None:
                    os.environ[name] = preset
                Gdk, GLib, Gtk, WebKit2 = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
                # What the web process would find, as the view's context comes before it.
                seen = []
                WebKit2.WebContext.new_ephemeral.side_effect = \
                    lambda: seen.append(os.environ.get(name)) or mock.DEFAULT
                with mock.patch.object(window, "_load_toolkit", return_value=(Gdk, GLib, Gtk, WebKit2)):
                    window.show("http://127.0.0.1:8000/")
                self.assertEqual(seen, [expected])

    def test_refuses_every_permission_while_radiolack_does_not_transmit(self):
        # The voice's safeguard 1 (outputs-and-transmit.md, Part 3): the microphone's request is refused first.
        Gdk, GLib, Gtk, WebKit2 = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
        with mock.patch.object(window, "_load_toolkit", return_value=(Gdk, GLib, Gtk, WebKit2)):
            window.show("http://127.0.0.1:8000/")
        view = WebKit2.WebView.return_value
        handlers = {call.args[0]: call.args[1:] for call in view.connect.call_args_list}
        handler, origin, webkit = handlers["permission-request"]
        self.assertEqual((handler, origin, webkit), (window._permission, window._origin("http://127.0.0.1:8000/"), WebKit2))
        view.get_uri.return_value = "http://127.0.0.1:8000/"
        request = mock.Mock()
        self.assertTrue(handler(view, request, origin, WebKit2))
        request.deny.assert_called_once_with()
        request.allow.assert_not_called()
        tree = ast.parse(Path(window.__file__).read_text(encoding="utf-8"))
        (function,) = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_permission"]
        self.assertEqual(ast.unparse(function.body[1]), "if not transmit.ENABLED:\n    request.deny()\n    return True")

    def test_follows_the_end_of_the_web_process(self):
        Gdk, GLib, Gtk, WebKit2 = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
        stopped_page = mock.Mock()
        with mock.patch.object(window, "_load_toolkit", return_value=(Gdk, GLib, Gtk, WebKit2)), \
                mock.patch.object(window, "_stopped_page", stopped_page):
            window.show("http://127.0.0.1:8000/")
        view, pages, stopped = WebKit2.WebView.return_value, Gtk.Stack.return_value, stopped_page.return_value
        Gtk.Window.return_value.add.assert_called_once_with(pages)
        self.assertEqual(pages.add_named.call_args_list, [mock.call(view, "interface"), mock.call(stopped, "stopped")])
        handlers = {call.args[0]: call.args[1:] for call in view.connect.call_args_list}
        handler, ends, url, show_stopped = handlers["web-process-terminated"]
        self.assertIs(handler, window._web_process_terminated)
        self.assertIsInstance(ends, window._WebProcessEnds)
        self.assertEqual(url, "http://127.0.0.1:8000/")
        show_stopped()
        pages.set_visible_child.assert_called_once_with(stopped)
        # The message's button brings the interface back and loads it again.
        reload_page = stopped_page.call_args.args[1]
        reload_page()
        pages.set_visible_child.assert_called_with(view)
        self.assertEqual(view.load_uri.call_args_list, [mock.call("http://127.0.0.1:8000/")] * 2)


class FakeClock:
    """A monotonic clock that a test moves on."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class WebProcessEndTest(unittest.TestCase):
    """When WebKit's web process ends, the page loads again, unless it ended
    less than a minute before already: the window then says it stopped."""

    URL = "http://127.0.0.1:8000/"

    def setUp(self) -> None:
        self.clock = FakeClock()
        self.ends = window._WebProcessEnds(window.RELOAD_SPACING_S, clock=self.clock)
        self.view = mock.Mock()
        self.show_stopped = mock.Mock()

    def end(self, reason="crashed") -> list[str]:
        with self.assertLogs("radiolack.window", "WARNING") as logs:
            window._web_process_terminated(self.view, SimpleNamespace(value_nick=reason), self.ends,
                                           self.URL, self.show_stopped)
        return logs.output

    def test_loads_the_page_again(self):
        output = self.end("crashed")
        self.view.load_uri.assert_called_once_with(self.URL)
        self.show_stopped.assert_not_called()
        self.assertIn("ended (crashed): loading the page again", output[0])

    def test_says_the_interface_stopped_when_it_ends_again_within_a_minute(self):
        self.end()
        self.clock.now += window.RELOAD_SPACING_S - 0.1
        output = self.end("exceeded-memory-limit")
        self.view.load_uri.assert_called_once_with(self.URL)
        self.show_stopped.assert_called_once_with()
        self.assertIn("ended again (exceeded-memory-limit) within 60 s", output[0])

    def test_loads_the_page_again_a_minute_after_the_last_end(self):
        self.end()
        self.clock.now += window.RELOAD_SPACING_S - 0.1
        self.end()
        self.clock.now += window.RELOAD_SPACING_S
        self.end()
        self.assertEqual(self.view.load_uri.call_count, 2)
        self.show_stopped.assert_called_once_with()

    def test_the_message_has_a_button_that_reloads(self):
        Gtk, reload_page = mock.Mock(), mock.Mock()
        window._stopped_page(Gtk, reload_page)
        button = Gtk.Button.return_value
        Gtk.Button.assert_called_once_with(label="Reload")
        signal_name, handler = button.connect.call_args.args
        self.assertEqual(signal_name, "clicked")
        handler(button)
        reload_page.assert_called_once_with()


class OpenOutsideTest(unittest.TestCase):
    def test_says_why_no_web_browser_opened_the_page(self):
        class Error(Exception):
            message = "No application is registered as handling this file"

        launch = mock.Mock(side_effect=Error())
        repository = SimpleNamespace(Gio=SimpleNamespace(AppInfo=SimpleNamespace(launch_default_for_uri=launch)),
                                     GLib=SimpleNamespace(Error=Error))
        uri = f"{report.ISSUES_URL}?body=report"
        with mock.patch.dict(sys.modules, {"gi": SimpleNamespace(repository=repository), "gi.repository": repository}), \
                self.assertLogs("radiolack.window", "WARNING") as logs:
            window._open_outside(uri)
        launch.assert_called_once_with(uri, None)
        # Without the report, which the page gave in full.
        self.assertEqual(logs.output, [f"WARNING:radiolack.window:no web browser opened {report.ISSUES_URL}: "
                                       "No application is registered as handling this file"])


class UnavailableReasonTest(unittest.TestCase):
    def test_without_pygobject(self):
        with mock.patch.dict(sys.modules, {"gi": None}):
            self.assertEqual(window.unavailable_reason(), "PyGObject is not installed")


class FakeDownload:
    """A WebKit download: its signals' handlers, which a test emits, and its destination."""

    def __init__(self) -> None:
        self.handlers = {}
        self.destination = None

    def connect(self, name, handler):
        self.handlers[name] = handler

    def emit(self, name, *values):
        return self.handlers[name](self, *values)

    def set_destination(self, uri):
        self.destination = uri


class FakeView:
    """A web view that keeps the scripts it runs in the page."""

    def __init__(self) -> None:
        self.scripts = []

    def evaluate_javascript(self, script, length, world_name, source_uri, cancellable, callback, user_data):
        self.scripts.append(script)


EVENT = re.compile(r"^window\.dispatchEvent\(new CustomEvent\(\"radiolack-download\", \{detail: (.*)\}\)\);$")


class DownloadTest(unittest.TestCase):
    """What the interface downloads goes to the Downloads folder, without
    asking, under a name not taken there, and the page learns where."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        # Not "Downloads", as xdg-user-dirs may name it; the quotes test the event's escaping.
        self.downloads = self.home / 'Saved "files"'
        self.downloads.mkdir()
        self.special = str(self.downloads)
        self.glib = SimpleNamespace(UserDirectory=SimpleNamespace(DIRECTORY_DOWNLOAD="download"),
                                    get_user_special_dir=lambda which: self.special if which == "download" else None,
                                    get_home_dir=lambda: str(self.home),
                                    filename_to_uri=lambda path, hostname: Path(path).as_uri())

    def download(self, suggested: str, view=None, error: str | None = None):
        """Download ``suggested``: returns where it went and what the page learnt."""
        download, view = FakeDownload(), view or FakeView()
        window._save_download(None, download, view, self.glib)
        self.assertTrue(download.emit("decide-destination", suggested))
        if error is not None:
            download.emit("failed", SimpleNamespace(message=error))
        download.emit("finished")
        [script] = view.scripts
        return download.destination, json.loads(EVENT.match(script)[1])

    def test_saves_in_the_downloads_folder_under_a_name_not_taken(self):
        name = "2026-11-06_21-20-00Z_145.500000MHz_NFM.wav"
        destination, detail = self.download(name)
        self.assertEqual(destination, (self.downloads / name).as_uri())
        self.assertEqual(detail, {"name": name, "path": str(self.downloads / name), "error": None})
        (self.downloads / name).write_bytes(b"saved")
        destination, detail = self.download(name)
        again = "2026-11-06_21-20-00Z_145.500000MHz_NFM (2).wav"
        self.assertEqual((destination, detail["path"]),
                         ((self.downloads / again).as_uri(), str(self.downloads / again)))

    def test_keeps_only_the_name_of_what_the_server_suggests(self):
        destination, detail = self.download("../../.bashrc")
        self.assertEqual((destination, detail["name"]), ((self.downloads / ".bashrc").as_uri(), ".bashrc"))
        self.assertEqual(self.download("..\\x.wav")[0], (self.downloads / "x.wav").as_uri())

    def test_without_a_downloads_folder_saves_in_the_home_folder(self):
        for special in (None, str(self.home / "missing")):
            with self.subTest(special=special):
                self.special = special
                self.assertEqual(self.download("x.wav")[0], (self.home / "x.wav").as_uri())

    def test_tells_the_page_why_a_download_failed(self):
        _, detail = self.download("x.wav", error="Permission denied")
        self.assertEqual(detail["error"], "Permission denied")

    def test_runs_the_script_with_an_older_webkit_too(self):
        view = SimpleNamespace(scripts=[])
        view.run_javascript = lambda script, cancellable, callback, user_data: view.scripts.append(script)
        self.assertEqual(self.download("x.wav", view=view)[1]["name"], "x.wav")


if __name__ == "__main__":
    unittest.main()
