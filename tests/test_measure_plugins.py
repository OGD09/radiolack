"""Tests for the tool that measures the plugins' decoders
(tools/measure_plugins.py), whose figures they leave alone: they depend on
the computer, the tests on nothing but the samples."""

import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / "tools"
RATE_HZ = 2_400_000.0


def load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module     # its dataclasses look their module up by this name
    spec.loader.exec_module(module)
    return module


plugins = load("measure_plugins")
modulator = plugins.modulator
Frame = plugins.Frame


class FakeClock:
    """A wall clock that moves only when told to, and a sleep that moves
    it: the paced measure runs without waiting."""

    def __init__(self):
        self.now = 0.0
        self.slept = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        self.slept += seconds


def tables_of(text):
    """Each Markdown table of ``text``: its rows of cells, the header's
    first, without the separator."""
    tables, current = [], None
    for line in text.splitlines():
        if line.startswith("| "):
            if current is None:
                current = []
                tables.append(current)
            if not line.startswith("| ---"):
                current.append([cell.strip() for cell in line.strip().strip("|").split("|")])
        else:
            current = None
    return tables


class TallyTest(unittest.TestCase):
    """What a frame returned counts for, against the frames sent."""

    def setUp(self):
        self.alone = modulator.Sent(1000.0, modulator.extended_squitter(0x10A0B0, bytes(7)), 12.0)
        self.first = modulator.Sent(5000.0, modulator.all_call_reply(0x20C0D0), 20.0)
        self.second = modulator.Sent(5100.0, modulator.extended_squitter(0x30E0F0, bytes(range(7))), 30.0)
        self.reply = modulator.Sent(9000.0, modulator.surveillance_reply(4, 0x10A0B0, bytes(3)), 15.0)
        self.scene = modulator.Scene(RATE_HZ, [self.reply, self.second, self.first, self.alone], 1)

    def test_each_frame_sent_counts_once_alone_or_overlapped(self):
        tally = plugins.Tally()
        tally.add(self.scene, [])
        self.assertEqual(dict(tally.alone), {12.0: 1})     # the surveillance reply is not the decoder's
        self.assertEqual(dict(tally.overlapped), {20.0: 1, 30.0: 1})
        self.assertEqual(sum(tally.alone_found.values()) + sum(tally.overlapped_found.values()), 0)
        self.assertEqual((tally.returned, tally.not_sent, tally.not_sent_corrected, tally.twice), (0, 0, 0, 0))

    def test_a_frame_returned_is_one_sent_with_its_bytes_and_start(self):
        within = plugins.MATCH_US * RATE_HZ / 1e6
        tally = plugins.Tally()
        tally.add(self.scene, [
            Frame(self.alone.start + within - 0.1, self.alone.data),
            Frame(self.first.start - 1.5, self.first.data, corrected=True),
            Frame(self.alone.start + 0.4, self.alone.data),                    # twice
            Frame(self.second.start + within + 0.1, self.second.data),         # too far
            Frame(self.first.start, self.second.data, corrected=True),          # another frame's bytes
            Frame(self.reply.start, self.reply.data),
        ])
        self.assertEqual(tally.alone_exact[12.0], 1)
        self.assertEqual(tally.alone_found[12.0], 1)
        self.assertEqual(tally.overlapped_found[20.0], 1)   # with a bit corrected
        self.assertEqual(tally.overlapped_found[30.0], 0)
        self.assertEqual(tally.returned, 6)
        self.assertEqual(tally.corrected, 2)
        self.assertEqual(tally.twice, 1)
        self.assertEqual(tally.not_sent, 1)
        self.assertEqual(tally.not_sent_corrected, 1)

    def test_a_frame_found_with_a_bit_corrected_is_not_found_exact(self):
        tally = plugins.Tally()
        tally.add(self.scene, [Frame(self.alone.start, self.alone.data, corrected=True)])
        self.assertEqual(tally.alone_exact[12.0], 0)
        self.assertEqual(tally.alone_found[12.0], 1)

    def test_frames_that_touch_are_alone(self):
        rate = RATE_HZ
        first = modulator.Sent(0.0, modulator.all_call_reply(0x111111), 20.0)
        second = modulator.Sent(first.duration(rate), modulator.all_call_reply(0x222222), 20.0)
        tally = plugins.Tally()
        tally.add(modulator.Scene(rate, [first, second], 1), [])
        self.assertEqual(dict(tally.alone), {20.0: 2})


class VerdictTest(unittest.TestCase):
    """The rules' arithmetic, on figures given."""

    @staticmethod
    def run_at(percent):
        return plugins.Run({RATE_HZ: 1.0}, {RATE_HZ: round(percent / 100 * 1e9)}, "0.00 0.00 0.00")

    @staticmethod
    def paced(over):
        paced = plugins.Paced(1 / 30)
        for took in (0.01, 0.01, 0.05)[:2 + over]:
            paced.add(1_000_000, took)
        return plugins.PacedRun({RATE_HZ: paced}, "0.00 0.00 0.00")

    @staticmethod
    def tally(found_15, not_sent=0):
        tally = plugins.Tally()
        for level, found in ((12.0, 0), (15.0, found_15), (20.0, 100)):
            tally.alone[level] = 100
            tally.alone_exact[level] = found
            tally.alone_found[level] = found
        tally.not_sent = not_sent
        return tally

    def test_each_rule_passes_or_fails_on_its_limit(self):
        lines = plugins.verdicts([self.run_at(19.0)], [self.paced(0)], {RATE_HZ: self.tally(95)})
        self.assertIn("back to back at 2.4 MS/s, 19.0% of one core: within the rule's 20%", lines[0])
        self.assertIn("paced, 0 of 2 blocks took longer than their period", lines[0])
        self.assertIn("95.0% at least from 15 dB up: passes", lines[1])     # 12 dB no longer counts
        self.assertIn("passes", lines[2])
        self.assertEqual(lines[3], "3. Frames not sent: 0 over the whole measure: passes the rule, which allows none.")
        lines = plugins.verdicts([self.run_at(21.0), self.run_at(19.0), self.run_at(22.0)], [self.paced(1)],
                                 {RATE_HZ: self.tally(94, not_sent=1)})
        self.assertIn("21.0% of one core: over the rule's 20%", lines[0])     # the median of the runs
        self.assertIn("paced, 1 of 3 blocks took longer", lines[0])
        self.assertIn("94.0% at least from 15 dB up: fails", lines[1])
        self.assertIn("1 over the whole measure: fails", lines[3])

    def test_without_the_rules_rate_the_first_two_are_not_measured(self):
        lines = plugins.verdicts([], [], {3_200_000.0: plugins.Tally()})
        self.assertEqual(lines[0], "1 and 2: not measured, the rules read 2.4 MS/s.")
        self.assertTrue(lines[1].startswith("3. Frames not sent: 0"))


class MeasureTest(unittest.TestCase):
    def test_the_engines_block_follows_the_rate(self):
        self.assertEqual(plugins.block_size(RATE_HZ), 80_000)
        self.assertEqual(plugins.block_size(3_200_000.0), 106_667)

    def test_the_measure_checks_every_frame_it_decodes(self):
        tallies, activity = {RATE_HZ: plugins.Tally()}, {RATE_HZ: []}
        run = plugins.measure((RATE_HZ,), 0.2, 0.1, 500.0, 3, tallies, activity)
        self.assertAlmostEqual(run.seconds[RATE_HZ], 6 * 80_000 / RATE_HZ)
        self.assertGreater(run.cpu_ns[RATE_HZ], 0)
        (done,) = activity[RATE_HZ]
        self.assertEqual(done.samples, 9 * 80_000)      # three blocks of warm-up, six timed
        tally = tallies[RATE_HZ]
        self.assertEqual(tally.returned, done.frames)
        self.assertGreater(tally.returned, 0)
        scene = modulator.busy_sky(RATE_HZ, 9 * 80_000 / RATE_HZ, 500.0, 3)
        decoded = sum(sent.downlink_format in plugins.DECODED for sent in scene.frames)
        self.assertEqual(sum(tally.alone.values()) + sum(tally.overlapped.values()), decoded)

    def test_the_paced_measure_follows_a_receivers_pace(self):
        clock = FakeClock()
        durations = iter([0.010, 0.050, 0.010, 0.020, 0.040, 0.010])     # the timed blocks', on the clock
        timeline = []

        class Busy:
            """Takes a set time on the clock."""

            def __init__(self, rate_hz):
                self.rate_hz = rate_hz
                self.warm = 2       # warm-up blocks, 0.01 s each

            def process(self, samples):
                timeline.append(clock.now)
                self.warm -= 1
                clock.now += 0.010 if self.warm >= 0 else next(durations)
                return []

        run = plugins.measure_paced((RATE_HZ,), 6 / 30, 2 / 30, 100.0, 1, clock, clock.sleep, Busy)
        paced = run.rates[RATE_HZ]
        period = 1 / 30
        self.assertAlmostEqual(paced.period_s, period)
        self.assertEqual(paced.blocks, 6)
        self.assertEqual(paced.over, 2)
        self.assertAlmostEqual(max(paced.took_s), 0.050)
        # Each block starts once delivered, or at once when the one before
        # ran late: the blocks after the two that ran over wait for nothing.
        due = [(index + 1) * period for index in range(8)]
        expected = due[:4] + [due[3] + 0.050, due[5], due[6], due[6] + 0.040]
        for started, wanted in zip(timeline, expected):
            self.assertAlmostEqual(started, wanted)
        self.assertEqual(len(timeline), 8)

    def test_the_paced_measure_runs_the_decoder(self):
        clock = FakeClock()
        run = plugins.measure_paced((RATE_HZ, 3_200_000.0), 0.1, 0.1, 100.0, 1, clock, clock.sleep)
        self.assertEqual(set(run.rates), {RATE_HZ, 3_200_000.0})
        for paced in run.rates.values():
            self.assertEqual(paced.blocks, 3)
            self.assertGreater(paced.cpu_ns, 0)
        self.assertAlmostEqual(clock.slept, 2 * 6 / 30, places=3)

    def test_a_short_run_writes_its_tables_with_every_rate(self):
        clock = FakeClock()
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--runs", "2", "--seconds", "0.1", "--warmup-s", "0.1", "--rates", "2.4,3.2",
                                   "--frames-per-s", "300", "--output", str(output)], out, err, clock, clock.sleep)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        self.assertGreater(clock.slept, 0.0)        # paced on the clock given, without waiting
        self.assertRegex(text, r"\n1\. Processor time: back to back at 2\.4 MS/s, [0-9.]+% of one core: (within|over) ")
        self.assertRegex(text, r"\n2\. Frames found without correction: .*: (passes|fails) ")
        self.assertRegex(text, r"\n2\. Frames found with one bit corrected: .*: (passes|fails) ")
        self.assertRegex(text, r"\n3\. Frames not sent: [0-9]+ over the whole measure: (passes|fails) ")
        tables = tables_of(text)
        self.assertEqual(len(tables), 5)
        time_rows = {row[0]: row for row in tables[0][1:]}
        self.assertEqual(set(time_rows), {"2.4", "3.2"})
        for cells in time_rows.values():
            self.assertEqual(len(cells), 5)
            for cell in cells[1:3]:
                float(cell.split(" ")[0])
            self.assertRegex(cells[4], r"^0$")      # the given clock stands still while a block runs
        found = tables[1][1:]
        self.assertEqual({row[0] for row in found}, {"2.4", "3.2"})
        for cells in found:
            self.assertEqual(len(cells), 7)
            self.assertIn(float(cells[1]), modulator.LEVELS_DB)
        self.assertEqual([row[0] for row in tables[2][1:]], ["2.4", "3.2"])
        self.assertEqual([row[0] for row in tables[3][1:]], ["2.4", "3.2"])
        self.assertEqual([row[0] for row in tables[4][1:]], ["1", "2"])
        self.assertIn("NumPy ", text)
        self.assertIn("load average", text)

    def test_an_output_that_cannot_be_written_fails(self):
        clock = FakeClock()
        with tempfile.TemporaryDirectory() as folder:
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--runs", "1", "--seconds", "0.1", "--warmup-s", "0.1", "--rates", "2.4",
                                   "--frames-per-s", "100", "--output", folder], out, err, clock, clock.sleep)
        self.assertEqual(status, plugins.EXIT_FAILED)
        self.assertIn("Cannot write", err.getvalue())
        self.assertIn("## Verdicts", out.getvalue())     # the tables were printed all the same

    def test_options_are_checked(self):
        for argv in (["--runs", "0"], ["--seconds", "-1"], ["--frames-per-s", "0"], ["--rates", "1.9"],
                     ["--rates", "x"], ["--rates", ""]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.build_parser().parse_args(argv)
        self.assertEqual(plugins.build_parser().parse_args(["--rates", "3.2,2.4"]).rates, (2.4e6, 3.2e6))


if __name__ == "__main__":
    unittest.main()
