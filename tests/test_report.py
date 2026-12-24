"""Tests for the problem reports: what they give, what they leave out, the
satellites' passes among it, wherever they are logged, and GitHub's page for
a new issue that carries them."""

import ast
import io
import logging
import re
import threading
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from radiolack import __version__, report
from tests.fakes import ABOUT_A_PASS, captured_log

LINE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\dZ (WARNING|ERROR) radiolack\.tests: .+$")
PACKAGE = Path(report.__file__).parent
# The modules that know the satellites, their passes or the antenna's position.
KNOWING = ("celestrak.py", "elements.py", "orbits.py", "position.py", "satellites.py", "schedule.py", "sky.py",
           "plugins/meteor.py", "plugins/satellites.py", "plugins/swath.py")
# Their lines that a report gives, and those of any other module that speak of them: logged as a file, the settings
# or new elements are read or planned from, whatever passes, naming no satellite, no pass and no position. Add one
# only where that holds; any other goes within report.unreported.
REPORTED = {
    "celestrak.py": {"orbital elements: %s; the fetch stopped there",
                     "orbital elements: CelesTrak gave none for %d of the listed satellites"},
    "elements.py": {"the saved orbital elements are not a list: none is used",
                    "saved orbital elements are left out: %s"},
    "engine.py": {"the saved satellites' settings are not used"},
    "position.py": {"the saved antenna position is not used: %s"},
    "radioproc.py": {"the satellites' sky could not be read: %s"},
    "satellites.py": {"the satellites' file %s cannot be read: %s",
                      "the saved satellites are not a list: none is used",
                      "a saved satellite is left out: %s"},
    "schedule.py": {"a satellite received automatically was left out of the settings: %s",
                    "the satellites' passes could not be planned: %s"},
}


class RecentMessagesTest(unittest.TestCase):
    """The latest warnings and errors, kept in memory, one line each."""

    def setUp(self):
        self.recent = report.RecentMessages(size=3)
        self.logger = logging.getLogger("radiolack.tests")
        self.logger.addHandler(self.recent)
        self.addCleanup(self.logger.removeHandler, self.recent)
        self.logger.propagate = False   # nothing on the test run's error output
        self.addCleanup(setattr, self.logger, "propagate", True)

    def test_keeps_the_latest_warnings_and_errors(self):
        self.logger.info("tuned")
        for message in ("first", "second", "third", "fourth"):
            self.logger.warning("%s warning", message)
        self.logger.error("an error")
        lines = self.recent.lines()
        self.assertEqual([line.split(": ", 1)[1] for line in lines], ["third warning", "fourth warning", "an error"])
        for line in lines:
            self.assertRegex(line, LINE)

    def test_writes_each_on_one_line_in_utc(self):
        record = logging.LogRecord("radiolack.engine", logging.WARNING, __file__, 1, "two\nlines  apart", (), None)
        record.created = 0.0
        self.recent.handle(record)
        self.assertEqual(self.recent.lines(), ["1970-01-01 00:00:00Z WARNING radiolack.engine: two lines apart"])

    def test_names_an_exception_by_its_type_and_message(self):
        try:
            raise OSError("No space left on device")
        except OSError:
            self.logger.exception("the settings were not saved")
        [line] = self.recent.lines()
        self.assertTrue(line.endswith("ERROR radiolack.tests: the settings were not saved "
                                      "(OSError: No space left on device)"), line)

    def test_cuts_a_long_message(self):
        self.logger.warning("x" * 2000)
        [line] = self.recent.lines()
        self.assertEqual(len(line), report.MAX_MESSAGE)
        self.assertTrue(line.endswith("x..."))


class UnreportedTest(unittest.TestCase):
    """What is logged within ``unreported``: on the error output alone."""

    def setUp(self):
        self.logger = logging.getLogger("radiolack.tests")

    def test_the_error_output_has_what_the_reports_leave_out(self):
        with captured_log() as log:
            self.logger.warning("before")
            with report.unreported():
                self.logger.warning("within")
                with report.unreported(False):
                    self.logger.error("still within")
                self.logger.error("within again")
            with report.unreported(False):
                self.logger.warning("after")
        self.assertEqual(log.output, ["before", "within", "still within", "within again", "after"])
        self.assertEqual(log.left_out, ["within", "still within", "within again"])
        self.assertEqual(log.reported, ["before", "after"])

    def test_it_ends_with_the_function_it_decorates_whatever_ends_it(self):
        @report.unreported()
        def failing(what: str) -> None:
            """What it does."""
            self.logger.warning("%s, within", what)
            raise ValueError(what)

        self.assertEqual((failing.__name__, failing.__doc__), ("failing", "What it does."))
        with captured_log() as log:
            for what in ("first", "second"):
                with self.assertRaisesRegex(ValueError, what):
                    failing(what)
                self.assertFalse(report.is_unreported())
                self.logger.warning("%s, after", what)
        self.assertEqual(log.output, ["first, within", "first, after", "second, within", "second, after"])
        self.assertEqual(log.reported, ["first, after", "second, after"])

    def test_it_covers_its_own_thread_alone(self):
        with captured_log() as log, report.unreported():
            thread = threading.Thread(target=self.logger.warning, args=("another thread",))
            thread.start()
            thread.join()
            self.logger.warning("this thread")
        self.assertEqual(log.output, ["another thread", "this thread"])
        self.assertEqual(log.reported, ["another thread"])


class PassesStayOutTest(unittest.TestCase):
    """Every line of the package on the satellites' passes, read in its
    syntax tree: within ``unreported``, or listed in ``REPORTED``."""

    def test_the_package_logs_the_passes_within_unreported_alone(self):
        for name in KNOWING:
            self.assertTrue((PACKAGE / name).is_file(), name)
        for path in sorted(PACKAGE.rglob("*.py")):
            name = path.relative_to(PACKAGE).as_posix()
            with self.subTest(module=name):
                lines, waiting = lines_logged(path.read_text(encoding="utf-8"))
                self.assertEqual({text for text, within in lines
                                  if not within and (name in KNOWING or ABOUT_A_PASS.search(text))},
                                 REPORTED.get(name, set()))
                # The event loop runs others meanwhile, whose lines would stay out too.
                self.assertEqual(waiting, [], "waits within unreported")

    def test_the_reader_tells_what_lies_within(self):
        lines, waiting = lines_logged("""
@unreported()
def take():
    log.warning("in its function")
    def later():
        self._log.error("in another, called later")
@unreported()
async def asked():
    log.exception("in a coroutine, which runs later")
def end(plugin):
    with unreported(), other:
        log.warning("in a block")
        call(lambda: log.warning("in a lambda, called later"))
    with unreported(plugin.unreported):
        log.critical("in a block that may not be")
    log.info("no warning")
    log.warning("%s" % text)
async def wait():
    with unreported():
        await other()
""")
        self.assertEqual(lines, [("in its function", True), ("in another, called later", False),
                                 ("in a coroutine, which runs later", False), ("in a block", True),
                                 ("in a lambda, called later", False), ("in a block that may not be", False),
                                 ("'%s' % text", False)])
        self.assertEqual(waiting, [20])


def lines_logged(source: str) -> tuple[list[tuple[str, bool]], list[int]]:
    """The warnings and errors that a module logs, each with its text as
    written and whether it always lies within ``unreported``, and the
    lines where a coroutine waits within it."""
    lines: list[tuple[str, bool]] = []
    waiting: list[int] = []

    def always(node: ast.expr) -> bool:
        return (isinstance(node, ast.Call) and ast.unparse(node.func).split(".")[-1] == "unreported"
                and not node.args and not node.keywords)

    def within_it(node: ast.AST, within: bool) -> bool:
        if isinstance(node, ast.FunctionDef):
            return any(always(each) for each in node.decorator_list)
        if isinstance(node, (ast.AsyncFunctionDef, ast.Lambda)):
            return False        # called later, a coroutine's decorator over before it runs
        return within or (isinstance(node, ast.With) and any(always(item.context_expr) for item in node.items))

    def visit(node: ast.AST, within: bool) -> None:
        within = within_it(node, within)
        if within and isinstance(node, (ast.Await, ast.AsyncFor, ast.AsyncWith, ast.Yield, ast.YieldFrom)):
            waiting.append(node.lineno)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args \
                and node.func.attr in ("warning", "error", "exception", "critical") \
                and ast.unparse(node.func.value) in ("log", "self._log"):
            text = node.args[0]
            lines.append((text.value if isinstance(text, ast.Constant) else ast.unparse(text), within))
        for child in ast.iter_child_nodes(node):
            visit(child, within)

    visit(ast.parse(source), False)
    return lines, waiting


class KeepRecentMessagesTest(unittest.TestCase):
    def setUp(self):
        # As at a start: no handler yet, which a run of cli.main() in another test may have added.
        logger = logging.getLogger(report.LOGGER)
        self.addCleanup(setattr, logger, "handlers", logger.handlers)
        logger.handlers = []
        self.enterContext(mock.patch.object(report, "_recent", None))

    def test_keeps_them_once_and_still_writes_them_on_the_error_output(self):
        recent = report.keep_recent_messages()
        self.assertIs(report.keep_recent_messages(), recent)
        output = io.StringIO()
        with redirect_stderr(output):
            logging.getLogger("radiolack.engine").warning("the disk is full")
            logging.getLogger("radiolack.engine").info("tuned")
            with report.unreported():
                logging.getLogger("radiolack.schedule").warning("a pass is skipped")
        # As Python writes them without a handler.
        self.assertEqual(output.getvalue(), "the disk is full\na pass is skipped\n")
        self.assertTrue(recent.lines()[-1].endswith(" WARNING radiolack.engine: the disk is full"))


class ReportTest(unittest.TestCase):
    RECEIVER = "rtl_tcp, streaming, tuner R820T, 2.048 MS/s"

    def setUp(self):
        self.recent = report.RecentMessages()
        self.enterContext(mock.patch.object(report, "_recent", self.recent))
        self.enterContext(mock.patch.object(report, "_window", None))
        self.enterContext(mock.patch.object(report, "_map_background", None))
        self.enterContext(mock.patch.object(report, "_celestrak", None))
        self.enterContext(mock.patch.object(report.Path, "home", return_value=Path("/home/someone")))

    def warn(self, message: str) -> None:
        record = logging.LogRecord("radiolack.store", logging.WARNING, __file__, 1, message, (), None)
        record.created = 0.0
        self.recent.handle(record)

    def test_gives_what_radiolack_runs_on_and_its_latest_messages(self):
        report.set_window("GTK 3.24.38, WebKitGTK 2.50.6")
        report.set_map_background("Map background: OpenStreetMap, online")
        report.set_celestrak(True)
        self.warn("/home/someone/.config/radiolack/settings.json could not be read: kept aside")
        lines = report.Report.now(self.RECEIVER, "a browser; WebGL2 views").text().splitlines()
        self.assertTrue(lines[0].startswith(f"Radiolack {__version__}"), lines[0])
        self.assertTrue(lines[1].startswith("Python "), lines[1])
        self.assertIn("aiohttp ", lines[1])
        self.assertTrue(lines[2].startswith("System: "), lines[2])
        self.assertEqual(lines[3:8], ["Window: GTK 3.24.38, WebKitGTK 2.50.6", "Interface: a browser; WebGL2 views",
                                      f"Receiver: {self.RECEIVER}", "Map background: OpenStreetMap, online",
                                      "Satellites' elements from CelesTrak: on"])
        self.assertTrue(lines[8].startswith("Running for "), lines[8])
        # The home folder is "~".
        self.assertEqual(lines[9:], ["", "Latest warnings and errors (UTC):",
                                     "1970-01-01 00:00:00Z WARNING radiolack.store: "
                                     "~/.config/radiolack/settings.json could not be read: kept aside"])

    def test_without_a_window_page_or_message(self):
        text = report.Report.now(self.RECEIVER).text()
        self.assertNotIn("Window:", text)
        self.assertNotIn("Interface:", text)
        self.assertNotIn("Map background:", text)
        self.assertTrue(text.endswith("\n\nNo warnings or errors since Radiolack started."), text)
        with mock.patch.object(report, "_recent", None):
            self.assertTrue(report.Report.now(self.RECEIVER).text().endswith("\n\nWarnings and errors: not kept."))

    def test_says_that_it_leaves_the_satellites_passes_out(self):
        with report.unreported():
            self.warn("a pass is skipped")
        text = report.Report.now(self.RECEIVER).text()
        self.assertTrue(text.endswith("\n\nNo warnings or errors since Radiolack started, "
                                      "those of the satellites' passes left out."), text)
        self.warn("the recording stopped: the disk is full")
        text = report.Report.now(self.RECEIVER).text()
        self.assertTrue(text.endswith("\n\nLatest warnings and errors (UTC), "
                                      "those of the satellites' passes left out:\n"
                                      "1970-01-01 00:00:00Z WARNING radiolack.store: "
                                      "the recording stopped: the disk is full"), text)

    def test_opens_github_with_the_report_under_a_heading_for_the_problem(self):
        self.warn("the recording stopped: the disk is full")
        made = report.Report.now(self.RECEIVER)
        url = made.issue_url()
        self.assertTrue(url.startswith(f"{report.ISSUES_URL}?"), url)
        [body] = parse_qs(urlsplit(url).query)["body"]
        self.assertTrue(body.startswith("**What happened**\n\n"), body)
        self.assertTrue(body.endswith(f"**Report from Radiolack**\n\n```text\n{made.text()}\n```\n"), body)

    def test_leaves_the_oldest_messages_out_of_the_issue_to_keep_its_address_short(self):
        messages = tuple(f"2026-11-15 12:{n:02d}:00Z WARNING radiolack.engine: {n} " + "x" * 300 for n in range(50))
        made = report.Report(("Radiolack 9.9.9",), messages)
        url = made.issue_url()
        self.assertLessEqual(len(url), report.MAX_ISSUE_URL)
        [body] = parse_qs(urlsplit(url).query)["body"]
        left_out = int(re.search(r"\((\d+) older left out: copy the report in Radiolack to give them all\)",
                                 body)[1])
        self.assertGreater(left_out, 0)
        self.assertNotIn(messages[left_out - 1], body)
        self.assertTrue(all(message in body for message in messages[left_out:]))
        self.assertTrue(all(message in made.text() for message in messages))     # what Copy gives

    def test_leaves_a_home_folder_of_slash_alone(self):
        with mock.patch.object(report.Path, "home", return_value=Path("/")):
            self.assertEqual(report._home_hidden("/var/lib/radiolack"), "/var/lib/radiolack")

    def test_how_long_radiolack_has_run(self):
        for seconds, shown in ((59, "less than a minute"), (60, "1 min"), (110 * 60, "1 h 50 min"),
                               (86_400 + 120, "1 d 2 min"), (2 * 86_400, "2 d")):
            with self.subTest(seconds=seconds):
                self.assertEqual(report._duration(seconds), shown)


class ReceiverLineTest(unittest.TestCase):
    def test_kind_state_tuner_and_rate_without_address_or_frequency(self):
        state = {"kind": "rtl_tcp", "status": "waiting", "detail": "no answer", "address": "192.0.2.7:1234",
                 "tuner": "R820T", "centre_hz": 145_500_000, "sample_rate_hz": 2_048_000}
        self.assertEqual(report.receiver_line(state), "rtl_tcp, waiting, tuner R820T, 2.048 MS/s (no answer)")
        state = {"kind": "synthetic", "status": "streaming", "detail": "", "address": None, "tuner": None,
                 "centre_hz": 145_000_000, "sample_rate_hz": 1_024_000}
        self.assertEqual(report.receiver_line(state), "synthetic, streaming, 1.024 MS/s")

    def test_the_shortwave_input_in_use_without_a_frequency(self):
        state = {"kind": "rtl_sdr", "status": "streaming", "detail": "", "address": None,
                 "tuner": "R820T", "centre_hz": 7_100_000, "sample_rate_hz": 2_400_000,
                 "hf_input": "q", "direct": True}
        self.assertEqual(report.receiver_line(state), "rtl_sdr, streaming, tuner R820T, "
                         "shortwave input q, using direct sampling, Q input, 2.4 MS/s")
        for hf_input, direct, shown in (("i", False, ", shortwave input i, using the tuner"),
                                        ("tuner", False, ", shortwave input tuner, using the tuner"),
                                        ("none", False, ""), (None, False, "")):
            with self.subTest(hf_input=hf_input):
                state.update(hf_input=hf_input, direct=direct, centre_hz=145_500_000)
                self.assertEqual(report.receiver_line(state),
                                 f"rtl_sdr, streaming, tuner R820T{shown}, 2.4 MS/s")


    def test_the_converter_without_its_oscillator_s_frequency(self):
        state = {"kind": "rtl_tcp", "status": "streaming", "detail": "", "address": "192.0.2.10:1234",
                 "tuner": "R820T", "centre_hz": 10_489_500_000, "sample_rate_hz": 2_400_000,
                 "hf_input": "none", "direct": False, "converter": "down", "converter_lo_hz": 9_750_000_000}
        line = report.receiver_line(state)
        self.assertEqual(line, "rtl_tcp, streaming, tuner R820T, converter down, 2.4 MS/s")
        for converter in ("none", None, "sideways"):
            with self.subTest(converter=converter):
                state["converter"] = converter
                self.assertEqual(report.receiver_line(state), "rtl_tcp, streaming, tuner R820T, 2.4 MS/s")

    def test_a_soapysdr_devices_driver(self):
        state = {"kind": "soapy", "status": "waiting", "detail": "no sdrplay device found with its serial number",
                 "address": None, "tuner": None, "driver": "sdrplay", "centre_hz": 7_100_000,
                 "sample_rate_hz": 2_000_000}
        self.assertEqual(report.receiver_line(state), "soapy, waiting, driver sdrplay, 2 MS/s "
                                                      "(no sdrplay device found with its serial number)")


class CheckPageTest(unittest.TestCase):
    def test_takes_a_line_of_text(self):
        for page in ("", "a browser; WebGL2 views; 1280x800 at 1x", "x" * report.MAX_PAGE):
            with self.subTest(page=page[:20]):
                self.assertEqual(report.check_page(page), page)

    def test_refuses_anything_else(self):
        for page in ("x" * (report.MAX_PAGE + 1), "two\nlines", "\x1b[31m", 3, None, ["page"]):
            with self.subTest(page=page if not isinstance(page, str) else page[:20]), \
                    self.assertRaisesRegex(ValueError, "^page must be a line of text of at most 300 characters$"):
                report.check_page(page)


if __name__ == "__main__":
    unittest.main()
