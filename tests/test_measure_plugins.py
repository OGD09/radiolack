"""Tests for the tool that measures the plugins' decoders
(tools/measure_plugins.py), whose figures they leave alone: they depend on
the computer, the tests on nothing but the samples."""

import functools
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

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


afsk_modulator = plugins.afsk_modulator


class AprsTallyTest(unittest.TestCase):
    """What a packet returned counts for, against the packets sent."""

    def setUp(self):
        frames = [afsk_modulator.frame("APRS", "QX0AA", b"one"), afsk_modulator.frame("APRS", "QX0AA", b"two"),
                  afsk_modulator.frame("APRS", "QX1BB-3", b"one", ["QY2CC*", "WIDE2-1"])]
        self.sent = [afsk_modulator.Transmission(frame, 1000 * index, level, 0.0, twist)
                     for index, (frame, level, twist) in enumerate(zip(frames, (12.0, 12.0, 20.0), (0.0, 5.3, 0.0)))]
        self.scene = afsk_modulator.Scene(48_000.0, self.sent, 1, 10_000)

    def packet(self, frame):
        return plugins.ax25.parse(frame[:-2])

    def test_packets_found_twice_and_not_sent(self):
        tally = plugins.PacketTally()
        other = afsk_modulator.frame("APRS", "QX1BB-3", b"one", ["QY2CC", "WIDE2-1"])   # not repeated: another
        tally.add(self.scene, [self.packet(self.sent[0].data), self.packet(self.sent[2].data),
                               self.packet(self.sent[0].data), self.packet(other)])
        self.assertEqual((tally.returned, tally.not_sent, tally.twice), (4, 1, 1))
        self.assertEqual(tally.at(12.0), (1, 2))
        self.assertEqual(tally.at(12.0, 0.0), (1, 1))
        self.assertEqual(tally.at(12.0, 5.3), (0, 1))
        self.assertEqual(tally.at(20.0), (1, 1))
        self.assertEqual(tally.at(6.0), (0, 0))


class AprsVerdictTest(unittest.TestCase):
    """APRS's rules' arithmetic, on figures given."""

    @staticmethod
    def measure(vfo=1.0, channel=6.0, channel_12=(20, 20), vfo_12=(20, 20), not_sent=0):
        result = plugins.AprsMeasure(runs=[plugins.AprsRun(vfo, channel, "0.00 0.00 0.00")], noise_s=3600.0)
        for way, (found_flat, found_emphasised) in ((plugins.CHANNEL, channel_12), (plugins.VFO_AUTOMATIC, vfo_12)):
            tally = result.near[way]
            tally.sent[(12.0, 0.0)] = tally.sent[(12.0, 5.3)] = 20
            tally.found[(12.0, 0.0)], tally.found[(12.0, 5.3)] = found_flat, found_emphasised
        result.noise[plugins.CHANNEL] = plugins.PacketTally(not_sent=not_sent)
        return result

    def verdicts(self, **figures):
        return "\n".join(plugins.aprs_verdicts(self.measure(**figures)))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertIn("within the rule's 5% and 10%", text)
        self.assertIn("100.0% at least: passes", text)
        self.assertIn("Packets not sent: 0 over the whole measure and 3600 s of noise alone: passes", text)
        self.assertIn("100.0% of what its channel finds at 12 dB: passes", text)

    def test_each_rule_fails_on_its_limit(self):
        self.assertIn("over the rule's", self.verdicts(vfo=5.0))
        self.assertIn("over the rule's", self.verdicts(channel=10.0))
        self.assertIn("95.0% at least: passes", self.verdicts(channel_12=(19, 20), vfo_12=(19, 20)))
        self.assertIn("90.0% at least: fails", self.verdicts(vfo_12=(18, 20)))
        self.assertIn("Packets not sent: 2 over the whole measure", self.verdicts(not_sent=2))
        self.assertIn(": fails the rule, which allows none", self.verdicts(not_sent=2))
        self.assertIn("85.0% of what its channel finds at 12 dB: fails",
                      self.verdicts(vfo_12=(17, 17)))


class AprsRunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--plugin", "aprs", "--runs", "1", "--packets", "12", "--noise-s", "2",
                                   "--seconds", "0.5", "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        for number in range(1, 5):
            self.assertRegex(text, rf"\n{number}\. .*: (within|over|passes|fails) ")
        tables = tables_of(text)
        self.assertEqual(len(tables), 4)
        self.assertEqual(tables[0][0], ["Run", "From the VFO's audio", "From its channel", "Load average"])
        self.assertEqual(len(tables[1]) - 1, 2 * len(afsk_modulator.LEVELS_DB))
        self.assertEqual([float(row[0]) for row in tables[2][1:]], list(afsk_modulator.LEVELS_DB))
        returned = {(row[0], row[1]): row for row in tables[3][1:]}
        self.assertEqual(len(returned), 2 * len(plugins.WAYS) + 3)
        # No packet that was not sent, the short measure's noise included.
        self.assertEqual({row[3] for row in returned.values()}, {"0"})

    def test_options_of_another_plugin_are_refused(self):
        for argv in (["--plugin", "aprs", "--rates", "2.4"], ["--plugin", "aprs", "--warmup-s", "1"],
                     ["--packets", "10"], ["--plugin", "adsb", "--noise-s", "5"], ["--plugin", "x"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "aprs"])
        self.assertEqual((options.packets, options.noise_s, options.rates), (plugins.PACKETS, plugins.NOISE_S, None))
        self.assertEqual(plugins.parse_options([]).rates, plugins.RATES_HZ)


sstv_modulator = plugins.sstv_modulator


class SstvTallyTest(unittest.TestCase):
    """What an image returned counts for, against the images sent."""

    def setUp(self):
        sent = [sstv_modulator.Sent("Martin 3", 10.0, seconds=3.0), sstv_modulator.Sent("PD 50", 10.0, seconds=3.0),
                sstv_modulator.Sent("Robot 36", 6.0, with_vis=False, first=3, seconds=3.0)]
        self.scene = sstv_modulator.traffic(plugins.SSTV_RATE_HZ, "ssb", sent, 1)
        self.listener = plugins.SstvListener(plugins.SSB)

    def image(self, index, mode, found="VIS"):
        each = self.scene.transmissions[index]
        image = plugins.sstv.Image(plugins.sstv.BY_NAME[mode], found, np.zeros((1, 1, 3), np.uint8), rows=1)
        image.start = each.start + 500 + self.listener.delay
        return image

    def test_images_found_twice_in_another_mode_and_not_sent(self):
        self.listener.images = [self.image(0, "Martin 1", "sync"), self.image(1, "PD 90"), self.image(2, "Robot 36"),
                                self.image(2, "Robot 36")]
        tally = plugins.ImageTally()
        tally.add(self.scene, self.listener)
        self.assertEqual((tally.returned, tally.not_sent), (4, 2))
        self.assertEqual(tally.at("Martin and Scottie", 10.0, True), (1, 1, 1))     # Martin 3's line: Martin 1's
        self.assertEqual(tally.at("PD", 10.0, True), (0, 0, 1))                     # the wrong mode
        self.assertEqual(tally.at("Robot", 6.0, False), (1, 0, 1))
        self.assertEqual(tally.at("Robot", 10.0, True), (0, 0, 0))

    def test_an_image_far_from_any_sent_is_not_sent(self):
        late = self.image(2, "Robot 36")
        late.start = self.scene.end + 10 * plugins.SSTV_RATE_HZ
        self.listener.images = [late]
        tally = plugins.ImageTally()
        tally.add(self.scene, self.listener)
        self.assertEqual(tally.not_sent, 1)


class SstvVerdictTest(unittest.TestCase):
    """SSTV's rules' arithmetic, on figures given."""

    @staticmethod
    def measure(ssb=2.0, nfm=2.0, found=(), noise=0, slant=0.5, cast=0.2, complete=True):
        """``found``: the images found of 20 in the first families, all of them in the others."""
        found = tuple(found) + (20,) * (len(sstv_modulator.FAMILIES) - len(found))
        result = plugins.SstvMeasure(runs=[plugins.SstvRun(ssb, nfm, 2.0, "0.00 0.00 0.00")], noise_s=3600.0)
        for way in plugins.SSTV_WAYS:
            for family, count in zip(sstv_modulator.FAMILIES, found):
                cell = (family, plugins.SSTV_RULE_DB, True)
                result.tallies[way].sent[cell] = 20
                result.tallies[way].found[cell] = count
        result.noise = {plugins.SSB: noise, plugins.NFM_OPEN: 0}
        result.corrected = [plugins.Corrected("Martin 1", 0.001, 100.0, "VIS", complete, 256, slant, 6.0, cast,
                                              99.0, 0.001)]
        return result

    def verdicts(self, **figures):
        return "\n".join(plugins.sstv_verdicts(self.measure(**figures)))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertIn("within the rule's 5%", text)
        self.assertIn("100.0% at least (", text)
        self.assertIn("noise alone, each way: 0: passes", text)
        self.assertIn("1 of 1 images complete", text)
        self.assertRegex(text, r"\n4\. .*: passes the rule\.")

    def test_each_rule_fails_on_its_limit(self):
        self.assertIn("over the rule's", self.verdicts(ssb=5.0))
        self.assertIn("over the rule's", self.verdicts(nfm=5.0))
        self.assertRegex(self.verdicts(found=(20, 19, 20)), r"95\.0% at least \(Robot, [^)]*\): passes")
        self.assertRegex(self.verdicts(found=(20, 20, 18)), r"90\.0% at least \(PD, [^)]*\): fails")
        self.assertIn("noise alone, each way: 1: fails", self.verdicts(noise=1))
        for figures in ({"slant": 1.01}, {"cast": 5.0}, {"complete": False}):
            with self.subTest(figures=figures):
                self.assertRegex(self.verdicts(**figures), r"\n4\. .*0 of 1 images.*: fails the rule\.")


class SstvRunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(plugins, "CORRECTED", ("Martin 4",)):
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--plugin", "sstv", "--runs", "1", "--images", "1", "--image-s", "2",
                                   "--noise-s", "2", "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        for number in range(1, 5):
            self.assertRegex(text, rf"\n{number}\. .*: (within|over|passes|fails) ")
        tables = tables_of(text)
        self.assertEqual(len(tables), 4)
        self.assertEqual(tables[0][0], ["Run", plugins.SSB, plugins.NFM, "Corrections", "Load average"])
        found = tables[1][1:]
        self.assertEqual(len(found), len(plugins.SSTV_WAYS) * len(plugins.SSTV_LEVELS_DB) * len(sstv_modulator.FAMILIES))
        self.assertEqual({row[3] for row in found}, {"1"})
        self.assertEqual({row[6] for row in found}, {"1"})
        self.assertEqual([row[0] for row in tables[2][1:]], ["Martin 4"])
        returned = {row[0]: row for row in tables[3][1:]}
        self.assertEqual(len(returned), 4)
        # Nothing started in the short measure's noise.
        self.assertEqual({row[2] for name, row in returned.items() if name.startswith("Noise")}, {"0"})

    def test_options_of_another_plugin_are_refused(self):
        for argv in (["--plugin", "sstv", "--seconds", "1"], ["--plugin", "sstv", "--packets", "1"],
                     ["--plugin", "aprs", "--images", "1"], ["--image-s", "2"], ["--plugin", "sstv", "--images", "0"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "sstv"])
        self.assertEqual((options.runs, options.images, options.image_s, options.noise_s, options.seconds),
                         (plugins.SSTV_RUNS, plugins.IMAGES, plugins.IMAGE_S, plugins.NOISE_S, None))
        self.assertEqual(plugins.parse_options(["--plugin", "aprs"]).runs, 5)


ism_modulator = plugins.ism_modulator


class IsmTallyTest(unittest.TestCase):
    """What a frame returned counts for, against the transmissions sent."""

    def setUp(self):
        self.scene = ism_modulator.alone(plugins.ISM_RATE_HZ[plugins.SENSORS], ism_modulator.SENSORS_WIDTH_HZ,
                                         (ism_modulator.OOK_PWM, ism_modulator.OOK_PPM), 1, 3, levels=(10.0,))
        self.protocols = {protocol.name: protocol for protocol in plugins.ISM_SPIKE_PROTOCOLS}

    def frame(self, index, data=None, shift_s=0.0):
        each = self.scene.transmissions[index]
        reading = plugins.pulses.Reading("model", "id", None, {}, each.sent.data if data is None else data, 0.0)
        return plugins.pulses.Frame(self.protocols[each.sent.protocol], reading,
                                    each.start / self.scene.rate_hz + shift_s, 0.0, 10.0)

    def test_frames_found_twice_elsewhere_and_not_sent(self):
        tally = plugins.IsmTally()
        tally.add_alone(self.scene, [self.frame(0), self.frame(0), self.frame(1, data=b"\x00"),
                                     self.frame(1, shift_s=5.0)])
        self.assertEqual((tally.returned, tally.twice, tally.not_sent), (4, 1, 2))
        self.assertEqual(tally.at(ism_modulator.OOK_PWM, 10.0), (1, 1))
        self.assertEqual(tally.at(ism_modulator.OOK_PPM, 10.0), (0, 1))
        self.assertEqual(len(tally.wrong), 2)

    def test_a_pair_counts_when_both_are_found(self):
        tally = plugins.IsmTally()
        tally.add_pairs(self.scene, [self.frame(0)])
        self.assertEqual((tally.pairs, tally.pairs_found, tally.pair_frames, tally.pair_frames_found), (1, 0, 2, 1))
        tally.add_pairs(self.scene, [self.frame(0), self.frame(1)])
        self.assertEqual((tally.pairs, tally.pairs_found, tally.pair_frames_found), (2, 1, 3))

    def test_a_busy_scene_counts_what_ended_and_matches_all(self):
        # The second transmission ends after the scene's end: its frame was sent, and is not counted.
        tally = plugins.IsmTally()
        end = self.scene.transmissions[1].end(self.scene.rate_hz) - 1
        tally.add_busy(self.scene, [self.frame(0), self.frame(1)], end)
        self.assertEqual((tally.busy_sent, tally.busy_found, tally.not_sent), (1, 1, 0))


class IsmVerdictTest(unittest.TestCase):
    """ISM's rules' arithmetic, on figures given."""

    @staticmethod
    def measure(sensors=5.0, meters=10.0, found=20, pairs_found=20, not_sent=0, noise=0):
        """``found``: the first coding's frames found of 20, all of them for the others."""
        result = plugins.IsmMeasure(runs=[plugins.IsmRun({plugins.SENSORS: sensors, plugins.METERS: meters},
                                                         {plugins.SENSORS: 3.0, plugins.METERS: 5.0}, "0 0 0")],
                                    noise_s=3600.0)
        for channel in plugins.ISM_CHANNELS:
            tally = result.tallies[channel]
            for number, coding in enumerate(result.protocols.codings[channel]):
                tally.sent[(coding, plugins.ISM_RULE_DB)] = 20
                tally.found[(coding, plugins.ISM_RULE_DB)] = found if number == 0 and channel == plugins.SENSORS else 20
            tally.pairs, tally.pairs_found = 20, pairs_found if channel == plugins.SENSORS else 20
        result.tallies[plugins.SENSORS].not_sent = not_sent
        result.noise = {channel: noise if channel == plugins.METERS else 0 for channel in plugins.ISM_CHANNELS}
        return result

    def verdicts(self, **figures):
        return "\n".join(plugins.ism_verdicts(self.measure(**figures)))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertRegex(text, r"\n?1\. .*: within the rule\.")
        self.assertRegex(text, r"\n2\. .*100\.0% at least .*: passes the rule's 95%\.")
        self.assertRegex(text, r"\n3\. Frames not sent: 0 .*: passes the rule")

    def test_each_rule_fails_on_its_limit(self):
        self.assertIn("over the rule", self.verdicts(sensors=10.0))
        self.assertIn("over the rule", self.verdicts(meters=20.0))
        self.assertRegex(self.verdicts(found=19), r"95\.0% at least \(OOK[^)]*\)[^\n]*: passes")
        self.assertRegex(self.verdicts(found=18), r"90\.0% at least \(OOK[^)]*\)[^\n]*: fails")
        self.assertRegex(self.verdicts(pairs_found=17), r"92\.5% of the pairs \(37 of 40\): fails")
        self.assertIn("3. Frames not sent: 1 ", self.verdicts(not_sent=1))
        self.assertIn("3. Frames not sent: 1 ", self.verdicts(noise=1))


class IsmRunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            # The spike's few codings, to keep it short.
            status = plugins.main(["--plugin", "ism", "--runs", "1", "--frames", "1", "--pairs", "1",
                                   "--seconds", "0.5", "--noise-s", "1", "--protocols", "spike",
                                   "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        self.assertIn("(its spike's protocols)", text.splitlines()[0])
        for number in range(1, 4):
            self.assertRegex(text, rf"\n{number}\. .*: (within|over|passes|fails) ")
        tables = tables_of(text)
        self.assertEqual(len(tables), 4)
        self.assertEqual(tables[0][0], ["Run", *plugins.ISM_CHANNELS, "Load average"])
        codings = sum(len(plugins.ISM_SPIKE_CODINGS[channel]) for channel in plugins.ISM_CHANNELS)
        self.assertEqual(len(tables[1]) - 1, codings)
        self.assertEqual(len(tables[2]) - 1, len(plugins.ISM_CHANNELS))
        returned = tables[3][1:]
        # No frame that was not sent, the short measure's noise included.
        self.assertEqual({row[2] for row in returned if not row[0].startswith("(")}, {"0"})

    def test_options_of_another_plugin_are_refused(self):
        for argv in (["--plugin", "ism", "--packets", "1"], ["--plugin", "ism", "--images", "1"],
                     ["--plugin", "aprs", "--frames", "1"], ["--pairs", "2"], ["--plugin", "ism", "--frames", "0"],
                     ["--plugin", "aprs", "--protocols", "spike"], ["--plugin", "ism", "--protocols", "none"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "ism"])
        self.assertEqual((options.runs, options.frames, options.pairs, options.seconds, options.noise_s,
                          options.protocols),
                         (plugins.ISM_RUNS, plugins.ISM_FRAMES, plugins.ISM_PAIRS, 10.0, plugins.NOISE_S, "default"))

    def test_the_protocols_chosen_and_their_codings(self):
        sensors, meters = plugins.SENSORS, plugins.METERS
        spike = plugins.ism_protocols("spike")
        self.assertEqual((spike.protocols, spike.codings, spike.busy),
                         (plugins.ISM_SPIKE_PROTOCOLS, plugins.ISM_SPIKE_CODINGS, plugins.ISM_SPIKE_BUSY_CODINGS))
        # As the plugin ships: no tyre nor meter, every protocol ticked by default sent, and nothing else.
        default = plugins.ism_protocols("default")
        self.assertEqual(default.protocols, plugins.ism.ticked_protocols({}))
        self.assertFalse({protocol.family for protocol in default.protocols} & {"tyres", "meters"})
        self.assertEqual(default.codings[meters], ())
        self.assertEqual(default.busy, {sensors: default.codings[sensors], meters: default.codings[sensors]})
        rng = np.random.default_rng(1)
        read = {ism_modulator.transmission(coding, rng, 0, 10.0).sent.protocol for coding in default.codings[sensors]}
        self.assertEqual(read, {protocol.name for protocol in default.protocols})
        # Every one: the meters' on their channel alone.
        every = plugins.ism_protocols("all")
        self.assertEqual(every.protocols, plugins.ism.PROTOCOLS)
        self.assertEqual(every.codings[meters], ism_modulator.MBUS_CODINGS)
        self.assertEqual(set(every.codings[sensors]) | set(every.codings[meters]), set(plugins.ISM_ALL_CODINGS))
        with self.assertRaises(ValueError):
            plugins.ism_protocols("none")


ais_modulator = plugins.ais_modulator


class AisTallyTest(unittest.TestCase):
    """What a message returned counts for, against the transmissions sent."""

    def setUp(self):
        self.scene = ais_modulator.alone(plugins.ais_link.CHANNEL_RATE_HZ, 1, 3, levels=(10.0, 20.0))

    def frame(self, index, data=None, shift_s=0.0):
        each = self.scene.transmissions[index]
        return plugins.ais_link.Frame(each.data if data is None else data, each.channel,
                                      each.start / self.scene.rate_hz + 0.004 + shift_s, "fm", 0)

    def test_messages_found_twice_elsewhere_and_not_sent(self):
        tally = plugins.AisTally()
        tally.add_alone(self.scene, [self.frame(0), self.frame(0), self.frame(1, data=b"\x10" * 21),
                                     self.frame(1, shift_s=5.0)])
        self.assertEqual((tally.returned, tally.twice, tally.not_sent), (4, 1, 2))
        first, second = self.scene.transmissions[:2]
        self.assertEqual(tally.at(first.channel, first.level_db), (1, 1))
        self.assertEqual(tally.at(second.channel, second.level_db), (0, 1))
        self.assertEqual(len(tally.wrong), 2)

    def test_the_busy_scene_counts_the_messages_that_ended(self):
        tally = plugins.AisTally()
        last = self.scene.transmissions[-1]
        tally.add_busy(self.scene, [self.frame(0), self.frame(len(self.scene.transmissions) - 1)],
                       last.start + 1)
        # The last slot's two messages, one on each channel, had not ended.
        self.assertEqual((tally.busy_sent, tally.busy_found, tally.not_sent),
                         (len(self.scene.transmissions) - 2, 1, 0))

    def test_the_threshold_between_levels(self):
        tally = plugins.AisTally()
        levels = ais_modulator.LEVELS_DB
        for number, level in enumerate(levels):
            for channel in plugins.AIS_CHANNELS:
                tally.sent[(channel, level)] = 10
                tally.found[(channel, level)] = min(10, 4 + 2 * number)
        # 80% at the third level, 100% at the fourth: 95% three quarters of the way.
        self.assertAlmostEqual(tally.threshold_db(), levels[2] + 0.75 * (levels[3] - levels[2]))
        for channel in plugins.AIS_CHANNELS:
            tally.found[(channel, levels[0])] = 10
        self.assertEqual(tally.threshold_db(), levels[0])
        self.assertIsNone(plugins.AisTally().threshold_db())


class AisVerdictTest(unittest.TestCase):
    """AIS's rules' arithmetic, on figures given."""

    @staticmethod
    def measure(fm_db=12.0, coherent_db=9.0, both=9.0, found=20, not_sent=0, noise=0):
        """Each configuration's messages found, 20 of 20 from its level
        given on, none below, but ``found`` at the rule's C/N on channel A
        with the configuration kept."""
        percent = {plugins.AIS_FM: 7.0, plugins.AIS_COHERENT: 8.0, plugins.AIS_BOTH: both}
        result = plugins.AisMeasure(runs=[plugins.AisRun(percent, 3.0, "0 0 0")], noise_s=3600.0)
        thresholds = {plugins.AIS_FM: fm_db, plugins.AIS_COHERENT: coherent_db, plugins.AIS_BOTH: coherent_db}
        for name, tally in result.tallies.items():
            for level in ais_modulator.LEVELS_DB:
                for channel in plugins.AIS_CHANNELS:
                    tally.sent[(channel, level)] = 20
                    tally.found[(channel, level)] = 20 if level >= thresholds[name] else 0
        kept = plugins.AIS_BOTH if fm_db - coherent_db >= plugins.AIS_GAIN_DB and both < 10.0 else plugins.AIS_FM
        result.tallies[kept].found[("A", plugins.AIS_RULE_DB)] = found
        result.tallies[plugins.AIS_FM].not_sent = not_sent
        result.noise = noise
        return result

    def verdicts(self, **figures):
        return "\n".join(plugins.ais_verdicts(self.measure(**figures)))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertRegex(text, r"1\. .*gain 2\.0 dB; kept: Both, 9\.00%, within the rule's 10%\.")
        self.assertRegex(text, r"\n2\. .*\(channel A\): 100\.0%: passes the rule's 95%\.")
        self.assertRegex(text, r"\n3\. Messages not sent: 0 .*: passes the rule")

    def test_the_discriminator_alone_without_gain_or_within_the_cost(self):
        self.assertIn("kept: FM discriminator, 7.00%", self.verdicts(coherent_db=12.0))
        self.assertIn("kept: FM discriminator, 7.00%", self.verdicts(both=10.5))

    def test_a_threshold_at_the_lowest_level_is_a_bound(self):
        text = self.verdicts(coherent_db=ais_modulator.LEVELS_DB[0])
        # The discriminator's 95% at 11.9 dB, between none found at 10 dB and all at 12 dB.
        self.assertIn("FM discriminator 11.9 dB, Coherent 6.0 dB or below, the coherent demodulation's gain"
                      " at least 5.9 dB", text)

    def test_each_rule_fails_on_its_limit(self):
        self.assertRegex(self.verdicts(found=19), r"\(channel A\): 95\.0%: passes")
        self.assertRegex(self.verdicts(found=18), r"\(channel A\): 90\.0%: fails")
        self.assertIn("3. Messages not sent: 1 ", self.verdicts(not_sent=1))
        self.assertIn("3. Messages not sent: 1 ", self.verdicts(noise=1))


class AisRunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--plugin", "ais", "--runs", "1", "--messages", "1", "--seconds", "0.5",
                                   "--noise-s", "1", "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        for number in range(1, 4):
            self.assertRegex(text, rf"\n{number}\. .*(within|over|passes|fails) ")
        tables = tables_of(text)
        self.assertEqual(len(tables), 3)
        self.assertEqual(tables[0][0], ["Run", *plugins.AIS_CONFIGURATIONS, "Filter", "Load average"])
        self.assertEqual(len(tables[1]) - 1, len(plugins.AIS_CONFIGURATIONS) * len(plugins.AIS_CHANNELS))
        returned = tables[2][1:]
        self.assertEqual(len(returned), len(plugins.AIS_CONFIGURATIONS) + 1)
        # No message that was not sent, the short measure's noise included.
        self.assertEqual({row[2] for row in returned}, {"0"})

    def test_options_of_another_plugin_are_refused(self):
        for argv in (["--plugin", "ais", "--frames", "1"], ["--plugin", "ais", "--packets", "1"],
                     ["--plugin", "ism", "--messages", "1"], ["--messages", "2"],
                     ["--plugin", "ais", "--messages", "0"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "ais"])
        self.assertEqual((options.runs, options.messages, options.seconds, options.noise_s),
                         (plugins.AIS_RUNS, plugins.AIS_MESSAGES, plugins.AIS_SECONDS, plugins.NOISE_S))


pagers_modulator = plugins.pagers_modulator


class PagersTallyTest(unittest.TestCase):
    """What a page returned counts for, against the transmissions sent."""

    def setUp(self):
        self.scene = pagers_modulator.alone(plugins.pocsag.CHANNEL_RATE_HZ, 1, 3, levels=(10.0, 20.0))

    def page(self, index, shift_s=0.2, **changes):
        each = self.scene.transmissions[index]
        sent = each.pages[0]
        fields = {"time_s": each.start / self.scene.rate_hz + shift_s, "baud": each.baud, "inverted": each.inverted,
                  "address": sent.address, "function": sent.function, "words": sent.words, "corrected": 0}
        return plugins.pocsag.Page(**{**fields, **changes})

    def test_pages_found_twice_elsewhere_and_not_sent(self):
        tally = plugins.PagersTally()
        second = self.scene.transmissions[1]
        tally.add_alone(self.scene, [self.page(0, corrected=2), self.page(0), self.page(1, words=(0x33333,)),
                                     self.page(1, inverted=not second.inverted),
                                     self.page(1, baud=512 if second.baud != 512 else 1200)])
        self.assertEqual((tally.returned, tally.twice, tally.not_sent), (5, 1, 3))
        first = self.scene.transmissions[0]
        # Each rate and level sends one page here, so the two transmissions differ by one of them.
        self.assertEqual(tally.at(first.baud, first.level_db), (1, 1))
        self.assertEqual(tally.at(second.baud, second.level_db), (0, 1))
        self.assertEqual(tally.corrected, {2: 1})
        self.assertEqual(len(tally.wrong), 3)

    def test_a_page_after_its_transmission_is_not_sent(self):
        tally = plugins.PagersTally()
        last = len(self.scene.transmissions) - 1
        tally.add_alone(self.scene, [self.page(last, shift_s=100.0)])
        self.assertEqual((tally.returned, tally.not_sent), (1, 1))

    def test_the_busy_scene_counts_the_pages_that_ended(self):
        tally = plugins.PagersTally()
        last = self.scene.transmissions[-1]
        tally.add_busy(self.scene, [self.page(0), self.page(len(self.scene.transmissions) - 1)], last.start + 1)
        sent = sum(len(each.pages) for each in self.scene.transmissions)
        self.assertEqual((tally.busy_sent, tally.busy_found, tally.not_sent), (sent - len(last.pages), 1, 0))

    def test_the_threshold_between_levels(self):
        tally = plugins.PagersTally()
        levels = pagers_modulator.LEVELS_DB
        for number, level in enumerate(levels):
            tally.sent[(1200, level)] = 10
            tally.found[(1200, level)] = min(10, 4 + 2 * number)
        # 80% at the third level, 100% at the fourth: 95% three quarters of the way.
        self.assertAlmostEqual(tally.threshold_db(1200), levels[2] + 0.75 * (levels[3] - levels[2]))
        tally.found[(1200, levels[0])] = 10
        self.assertEqual(tally.threshold_db(1200), levels[0])
        self.assertIsNone(tally.threshold_db(512))


class PagersVerdictTest(unittest.TestCase):
    """The pagers' rules' arithmetic, on figures given."""

    @staticmethod
    def measure(found=20, not_sent=(0, 0, 0), noise=(0, 0, 0), cost=8.5):
        """Each configuration's pages found, 20 of 20 from 8 dB on, none
        below, but ``found`` at the rule's C/N at 1200 bauds with every
        configuration; the configuration that corrects two bits costs
        ``cost``."""
        percent = {0: 8.0, 1: 8.2, 2: cost}
        result = plugins.PagersMeasure(runs=[plugins.PagersRun(percent, 5.5, "0 0 0")], noise_s=3600.0)
        for corrections, tally in result.tallies.items():
            for level in pagers_modulator.LEVELS_DB:
                for baud in plugins.PAGERS_BAUDS:
                    tally.sent[(baud, level)] = 20
                    tally.found[(baud, level)] = 20 if level >= 8.0 else 0
            tally.found[(1200, plugins.PAGERS_RULE_DB)] = found
            tally.not_sent = not_sent[corrections]
        result.noise = dict(enumerate(noise))
        return result

    def verdicts(self, **figures):
        return "\n".join(plugins.pagers_verdicts(self.measure(**figures)))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertRegex(text, r"1\. .*8\.50% of one core with 2 bits corrected; with 2 bits corrected, within the"
                               r" rule's 10%\.")
        self.assertRegex(text, r"\n2\. .*with 2 bits corrected, .*\(512 bauds\): 100\.0%: passes the rule's 95%;"
                               r" 95% of the pages reached at: 512 bauds 7\.9 dB")
        self.assertRegex(text, r"\n3\. Pages not sent, .*: 0 with 0 bits corrected, 0 with 1 bit corrected, 0 with 2"
                               r" bits corrected; kept: 2 bits corrected, the most that passes")

    def test_the_most_corrections_that_pass_are_kept(self):
        self.assertIn("kept: 1 bit corrected", self.verdicts(not_sent=(0, 0, 1)))
        self.assertIn("kept: 0 bits corrected", self.verdicts(not_sent=(0, 0, 1), noise=(0, 2, 0)))
        text = self.verdicts(not_sent=(1, 1, 1))
        self.assertIn("none passes the rule, which allows none: the checks are to be tightened", text)
        # Without a configuration kept, the others' verdicts take the one that corrects the most.
        self.assertIn("2. Pages found at 12 dB of C/N in 12.5 kHz with 2 bits corrected", text)

    def test_each_rule_fails_on_its_limit(self):
        self.assertRegex(self.verdicts(found=19), r"\(1200 bauds\): 95\.0%: passes")
        self.assertRegex(self.verdicts(found=18), r"\(1200 bauds\): 90\.0%: fails")
        self.assertIn("with 2 bits corrected, over the rule's 10%", self.verdicts(cost=10.0))


class PagersRunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--plugin", "pagers", "--runs", "1", "--pages", "1", "--seconds", "0.5",
                                   "--noise-s", "1", "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        for number in range(1, 4):
            self.assertRegex(text, rf"\n{number}\. .*(within|over|passes|fails|kept|none passes)")
        tables = tables_of(text)
        self.assertEqual(len(tables), 3)
        self.assertEqual(tables[0][0], ["Run", *map(plugins.corrected_name, plugins.PAGERS_CORRECTIONS), "Filter",
                                        "Load average"])
        self.assertEqual(len(tables[1]) - 1, len(plugins.PAGERS_CORRECTIONS) * len(plugins.PAGERS_BAUDS))
        returned = tables[2][1:]
        self.assertEqual(len(returned), 2 * len(plugins.PAGERS_CORRECTIONS))
        # No page that was not sent, the short measure's noise included.
        self.assertEqual({row[2] for row in returned}, {"0"})

    def test_options_of_another_plugin_are_refused(self):
        for argv in (["--plugin", "pagers", "--messages", "1"], ["--plugin", "ais", "--pages", "1"],
                     ["--pages", "2"], ["--plugin", "pagers", "--pages", "0"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "pagers"])
        self.assertEqual((options.runs, options.pages, options.seconds, options.noise_s),
                         (plugins.PAGERS_RUNS, plugins.PAGERS_PAGES, plugins.PAGERS_SECONDS, plugins.NOISE_S))


flex_modulator = plugins.flex_modulator


class FlexTallyTest(unittest.TestCase):
    """What a FLEX message returned counts for, against the transmissions
    sent."""

    def setUp(self):
        self.scene = flex_modulator.alone(plugins.flex.CHANNEL_RATE_HZ, 1, 3, levels=(10.0, 20.0),
                                          modes=((1600, 2), (3200, 4)))

    def message(self, index, shift_s=0.2, **changes):
        each = self.scene.transmissions[index]
        sent = each.messages[0]
        baud, levels = each.frames[0].mode
        fields = {"time_s": each.start / self.scene.rate_hz + shift_s, "baud": baud, "levels": levels, "phase": "A",
                  "cycle": 0, "frame": 0, "capcodes": sent.capcodes, "kind": sent.kind, "text": sent.text,
                  "corrected": 0}
        return plugins.flex.Message(**{**fields, **changes})

    def test_messages_found_twice_elsewhere_and_not_sent(self):
        tally = plugins.FlexTally()
        second = self.scene.transmissions[1]
        other = (3200, 4) if second.frames[0].mode == (1600, 2) else (1600, 2)
        tally.add_alone(self.scene, [self.message(0), self.message(0), self.message(1, text="NOT SENT"),
                                     self.message(1, baud=other[0], levels=other[1])])
        self.assertEqual((tally.returned, tally.twice, tally.not_sent), (4, 1, 2))
        first = self.scene.transmissions[0]
        self.assertEqual(tally.at(first.frames[0].mode, first.level_db)[0], 1)
        self.assertEqual(tally.at(second.frames[0].mode, second.level_db)[0], 0)
        self.assertEqual(len(tally.wrong), 2)

    def test_a_groups_message_to_some_of_its_capcodes(self):
        rng = flex_modulator.np.random.default_rng(2)
        message, frames = flex_modulator.group(rng, (1600, 2), 0, 0)
        transmission = flex_modulator.Transmission(frames, 0, 20.0, messages=[message])
        scene = flex_modulator.Scene(plugins.flex.CHANNEL_RATE_HZ, [transmission])
        tally = plugins.FlexTally()
        fields = {"time_s": 0.5, "baud": 1600, "levels": 2, "phase": "A", "cycle": 0, "frame": 1,
                  "kind": message.kind, "corrected": 0}
        tally.add_alone(scene, [plugins.flex.Message(capcodes=message.capcodes[:2], text=message.text, **fields),
                                plugins.flex.Message(capcodes=(), text=message.text, **fields),
                                plugins.flex.Message(capcodes=message.capcodes[:2], text="OTHER", **fields)])
        self.assertEqual((tally.returned, tally.partial, tally.not_sent), (3, 1, 2))
        self.assertEqual(tally.at((1600, 2), 20.0), (0, 1))

    def test_a_message_after_its_transmission_is_not_sent(self):
        tally = plugins.FlexTally()
        tally.add_alone(self.scene, [self.message(len(self.scene.transmissions) - 1, shift_s=100.0)])
        self.assertEqual((tally.returned, tally.not_sent), (1, 1))

    def test_the_busy_scene_counts_the_messages_that_ended(self):
        tally = plugins.FlexTally()
        last = self.scene.transmissions[-1]
        tally.add_busy(self.scene, [self.message(0)], last.start + 1)
        sent = sum(len(each.messages) for each in self.scene.transmissions)
        self.assertEqual((tally.busy_sent, tally.busy_found, tally.not_sent), (sent - len(last.messages), 1, 0))

    def test_the_threshold_between_levels(self):
        tally = plugins.FlexTally()
        levels = flex_modulator.LEVELS_DB
        for number, level in enumerate(levels):
            tally.sent[((1600, 2), level)] = 10
            tally.found[((1600, 2), level)] = min(10, 4 + 2 * number)
        self.assertAlmostEqual(tally.threshold_db((1600, 2)), levels[2] + 0.75 * (levels[3] - levels[2]))
        self.assertIsNone(tally.threshold_db((3200, 4)))


class FlexVerdictTest(unittest.TestCase):
    """FLEX's rules' arithmetic, on figures given."""

    @staticmethod
    def measure(found=20, not_sent=(0, 0, 0), noise=(0, 0, 0), cost=8.5, pages=0):
        """Each configuration's messages found, 20 of 20 in every mode at
        every level, but ``found`` at 18 dB in 3200 bit/s 4-FSK; the
        configuration that corrects two bits costs ``cost``; POCSAG's
        receiver returned ``pages``."""
        percent = {0: 8.0, 1: 8.2, 2: cost}
        result = plugins.FlexMeasure(runs=[plugins.FlexRun(percent, 4.0, 2.8, "0 0 0")], noise_s=3600.0,
                                     pocsag_pages=pages)
        for corrections, tally in result.tallies.items():
            for level in flex_modulator.LEVELS_DB:
                for mode in plugins.FLEX_MODES:
                    tally.sent[(mode, level)] = 20
                    tally.found[(mode, level)] = 20
            tally.found[((1600, 4), plugins.FLEX_RULE_DB[4])] = found
            tally.not_sent = not_sent[corrections]
        result.noise = dict(enumerate(noise))
        return result

    def verdicts(self, **figures):
        return "\n".join(plugins.flex_verdicts(self.measure(**figures)))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertRegex(text, r"1\. .*8\.50% of one core with 2 bits corrected in FLEX; with 2 bits corrected,"
                               r" within the rule's 10%\.")
        self.assertRegex(text, r"\n2\. Messages found at 12 dB .* and 18 dB in 4-FSK with 2 bits corrected, .*"
                               r"100\.0%: passes the rule's 95%; 95% of the messages reached at: 1600 bit/s, 2-FSK"
                               r" 6\.0 dB or below")
        self.assertRegex(text, r"\n3\. Messages not sent, .*: 0 with 0 bits corrected, .*; kept: 2 bits corrected")
        self.assertRegex(text, r"POCSAG's receiver returned on the same scenes, none sent: 0: passes\.$")

    def test_pages_that_pocsag_returns_on_flex_fail(self):
        self.assertRegex(self.verdicts(pages=2), r"POCSAG's receiver .*, none sent: 2: fails\.$")

    def test_the_most_corrections_that_pass_are_kept(self):
        self.assertIn("kept: 1 bit corrected", self.verdicts(not_sent=(0, 0, 1)))
        self.assertIn("kept: 0 bits corrected", self.verdicts(noise=(0, 2, 1)))
        self.assertIn("none passes the rule", self.verdicts(not_sent=(1, 1, 1)))

    def test_each_rule_fails_on_its_limit(self):
        self.assertRegex(self.verdicts(found=19), r"\(3200 bit/s, 4-FSK\): 95\.0%: passes")
        self.assertRegex(self.verdicts(found=18), r"\(3200 bit/s, 4-FSK\): 90\.0%: fails")
        self.assertIn("with 2 bits corrected, over the rule's 10%", self.verdicts(cost=10.0))


class FlexRunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--plugin", "flex", "--runs", "1", "--messages", "1", "--seconds", "0.5",
                                   "--noise-s", "1", "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        for number in range(1, 4):
            self.assertRegex(text, rf"\n{number}\. .*(within|over|passes|fails|kept|none passes)")
        tables = tables_of(text)
        self.assertEqual(len(tables), 3)
        self.assertEqual(tables[0][0], ["Run", *map(plugins.corrected_name, plugins.PAGERS_CORRECTIONS), "Filter",
                                        "POCSAG", "Load average"])
        self.assertEqual(len(tables[1]) - 1, len(plugins.PAGERS_CORRECTIONS) * len(plugins.FLEX_MODES))
        returned = tables[2][1:]
        self.assertEqual(len(returned), 2 * len(plugins.PAGERS_CORRECTIONS))
        self.assertEqual({row[2] for row in returned}, {"0"})
        self.assertIn("returned on the same scenes, none sent: 0: passes.", text)

    def test_it_counts_the_pages_that_pocsag_returns(self):
        # On a scene that does send POCSAG's pages, to see that the count is one: FLEX's own scenes send none.
        scene = plugins.pagers_modulator.alone(plugins.pocsag.CHANNEL_RATE_HZ, 1, 3, levels=(20.0,))
        messages, _, pages = plugins.decode_flex(scene)
        self.assertEqual(pages, sum(len(each.pages) for each in scene.transmissions))
        self.assertFalse(any(messages.values()))

    def test_its_options(self):
        for argv in (["--plugin", "flex", "--pages", "1"], ["--plugin", "flex", "--messages", "0"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "flex"])
        self.assertEqual((options.runs, options.messages, options.seconds, options.noise_s),
                         (plugins.FLEX_RUNS, plugins.FLEX_MESSAGES, plugins.FLEX_SECONDS, plugins.NOISE_S))


class MeteorVerdictTest(unittest.TestCase):
    """Meteor-M's rules' arithmetic, on figures given."""

    @staticmethod
    def measure(found=960, recording=1.5, spent_s=30.0, noise=0):
        """Each mode's 1,000 lines at every C/N, all found but ``found``
        at 4 dB in the 80k mode; ``spent_s`` of decoding for 60 s of each
        mode's signal."""
        result = plugins.MeteorMeasure(recording_pct={plugins.METEOR_RESERVED_RATE_HZ: [recording],
                                                      plugins.RECEIVER_RATE_HZ: [6.0]}, noise_s=3600.0,
                                       choices=[("72k", "72k", True, 6.0)], lock_s=[0.5])
        for mode, tally in result.tallies.items():
            for level in plugins.lrpt_modulator.LEVELS_DB:
                tally.lines[level] = 1000
                tally.found[level] = 1000
            tally.seconds = 60.0
            tally.spent_s = spent_s
        result.tallies["80k"].found[plugins.METEOR_RULE_DB] = found
        result.noise[("72k", True)] = noise
        return result

    def verdicts(self, **figures):
        return "\n".join(plugins.meteor_verdicts(self.measure(**figures)))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertRegex(text, r"1\. Recording the channel on the receiver reserved at 1\.024 MS/s, .*: 1\.50% of"
                               r" one core, within the rule's 5% \(from 2\.4 MS/s, 6\.00%\)\. A"
                               r" 12-minute pass's decoding, .*: 6\.1 minutes of one core in 72k, 6\.1 minutes"
                               r" of one core in 80k; within the rule's 12 minutes\.")
        self.assertRegex(text, r"\n2\. Lines found at 4 dB .* \(80k\): 96\.0%: passes the rule's 95%; 95% of the"
                               r" lines reached at: 72k 2 dB or below, 80k 2 dB or below\.")
        self.assertRegex(text, r"\n3\. .*: 0 frames corrected and 0 image packets read: passes the rule")

    def test_each_rule_fails_on_its_limit(self):
        self.assertRegex(self.verdicts(found=950), r"\(80k\): 95\.0%: passes")
        self.assertRegex(self.verdicts(found=949), r"\(80k\): 94\.9%: fails")
        self.assertIn("over the rule's 5%", self.verdicts(recording=5.0))
        self.assertIn("within the rule's 12 minutes", self.verdicts(spent_s=59.0))
        self.assertIn("over the rule's 12 minutes", self.verdicts(spent_s=60.0))
        self.assertIn("1 frames corrected and 0 image packets read: fails", self.verdicts(noise=1))


class MeteorRunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        # One C/N, the 80k mode without its interleaver's delay, short chunks: a run that never reads its
        # figures.
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(plugins.lrpt_modulator, "LEVELS_DB", (plugins.METEOR_RULE_DB,)), \
                mock.patch.object(plugins, "METEOR_LATENCY_S", 0.0), \
                mock.patch.object(plugins.lrpt_demod, "CHUNK_S", 0.05), \
                mock.patch.object(plugins.lrpt_demod, "WARMUP_S", 0.05), \
                mock.patch.object(plugins.lrpt, "DETECT_S", 0.5):
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--plugin", "meteor", "--runs", "1", "--seconds", "1", "--noise-s", "0.5",
                                   "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        for number in range(1, 4):
            self.assertRegex(text, rf"\n{number}\. .*(within|over|passes|fails)")
        tables = tables_of(text)
        self.assertEqual(len(tables), 4)
        self.assertEqual([row[:2] for row in tables[0][1:]], [["72k", "Lines"], ["72k", "Frames"], ["80k", "Lines"],
                                                             ["80k", "Frames"]])
        self.assertEqual([row[:2] for row in tables[3][1:]], [["72k", "differential"], ["72k", "plain"],
                                                             ["80k", "differential"], ["80k", "plain"]])
        self.assertEqual({row[2] for row in tables[3][1:]}, {"0"})

    def test_its_options(self):
        for argv in (["--plugin", "meteor", "--pages", "1"], ["--plugin", "meteor", "--seconds", "0"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "meteor"])
        self.assertEqual((options.runs, options.seconds, options.noise_s),
                         (plugins.METEOR_RUNS, plugins.METEOR_SECONDS, plugins.NOISE_S))


class Ft8TallyTest(unittest.TestCase):
    @staticmethod
    def decode(text, snr=-10):
        return mock.Mock(message=mock.Mock(text=text), frequency_hz=1000.0, dt_s=0.0, snr_db=snr)

    def test_found_and_not_sent(self):
        tally = plugins.Ft8Tally()
        sent = [mock.Mock(text="CQ Q1ABC AN12", snr_db=-12.0), mock.Mock(text="Q1ABC Q2DEF -05", snr_db=-8.0)]
        found = tally.match(sent, [self.decode("CQ Q1ABC AN12"), self.decode("CQ Q9ZZZ BE45")])
        self.assertEqual(found, {"CQ Q1ABC AN12"})
        self.assertEqual((tally.not_sent, tally.snr_errors), (1, [2.0]))
        self.assertIn("CQ Q9ZZZ BE45", tally.wrong[0])

    def test_the_threshold_between_levels(self):
        tally = plugins.Ft8Tally()
        levels = (-20.0, -18.0, -16.0)
        for level, found in zip(levels, (50, 80, 100)):
            tally.sent[level], tally.found[level] = 100, found
        self.assertAlmostEqual(tally.threshold_db(levels), -17.0)
        tally.found[-16.0] = 85
        self.assertIsNone(tally.threshold_db(levels))
        tally.found[-20.0] = 95
        self.assertEqual(tally.threshold_db(levels), -20.0)


class Ft8VerdictTest(unittest.TestCase):
    """FT8 and WSPR's rules' arithmetic, on figures given."""

    @staticmethod
    def measure(ft8_found=90, wspr_found=95, ft8_busy=1.0, wspr_busy=10.0, channel=4.0, noise=0):
        result = plugins.Ft8Measure(channel_pct=[channel], noise_s=3600.0, noise_ft8=noise)
        for tally, levels in ((result.ft8, plugins.FT8_LEVELS_DB), (result.wspr, plugins.WSPR_LEVELS_DB)):
            for level in levels:
                tally.sent[level], tally.found[level] = 100, 100
        result.ft8.found[plugins.FT8_RULE_DB] = ft8_found
        result.wspr.found[plugins.WSPR_RULE_DB] = wspr_found
        result.ft8.busy_s, result.wspr.busy_s = [ft8_busy], [wspr_busy]
        return result

    def verdicts(self, **figures):
        return "\n".join(plugins.ft8_verdicts(self.measure(**figures)))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertRegex(text, r"1\. Processor time: .* 1\.00 s at most \(rule 5 s\), .* 10\.0 s at most"
                               r" \(rule 30 s\), .* 4\.00% of one core \(rule under 8%\): passes\.")
        self.assertRegex(text, r"\n2\. .*FT8 90\.0% at -17 dB, WSPR 95\.0% at -25 dB .*: passes the rule's 90%")
        self.assertRegex(text, r"\n3\. .*: 0 FT8 messages and 0 WSPR messages returned: passes the rule")

    def test_each_rule_fails_on_its_limit(self):
        self.assertIn("FT8 89.0% at -17 dB, WSPR 95.0% at -25 dB in 2,500 Hz: fails", self.verdicts(ft8_found=89))
        self.assertIn("WSPR 89.0% at -25 dB in 2,500 Hz: fails", self.verdicts(wspr_found=89))
        self.assertIn("(rule under 8%): passes", self.verdicts(ft8_busy=5.0, wspr_busy=30.0))
        self.assertIn("(rule under 8%): fails", self.verdicts(ft8_busy=5.01))
        self.assertIn("(rule under 8%): fails", self.verdicts(wspr_busy=30.1))
        self.assertIn("(rule under 8%): fails", self.verdicts(channel=8.0))
        self.assertIn("1 FT8 messages and 0 WSPR messages returned: fails", self.verdicts(noise=1))


class Ft8RunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        # One SNR in each mode, few stations: a run that never reads its figures.
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(plugins, "FT8_LEVELS_DB", (plugins.FT8_RULE_DB,)), \
                mock.patch.object(plugins, "WSPR_LEVELS_DB", (plugins.WSPR_RULE_DB,)), \
                mock.patch.object(plugins, "FT8_PER_SLOT", 4), mock.patch.object(plugins, "WSPR_PER_SLOT", 3), \
                mock.patch.object(plugins, "FT8_BUSY", 6), mock.patch.object(plugins, "WSPR_BUSY", 4):
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--plugin", "ft8", "--runs", "1", "--slots", "1", "--seconds", "0.5",
                                   "--noise-s", "1", "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        for number in range(1, 4):
            self.assertRegex(text, rf"\n{number}\. .*(passes|fails)")
        tables = tables_of(text)
        self.assertEqual([row[:3] for row in tables[0][1:]], [["FT8", "-17", "4"], ["FT8", "busy", "6"],
                                                             ["WSPR", "-25", "3"], ["WSPR", "busy", "4"]])
        self.assertEqual([row[0] for row in tables[1][1:]], ["FT8", "WSPR"])

    def test_its_options(self):
        for argv in (["--plugin", "ft8", "--pages", "1"], ["--plugin", "ft8", "--slots", "0"],
                     ["--plugin", "aprs", "--slots", "2"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "ft8"])
        self.assertEqual((options.runs, options.slots, options.noise_s),
                         (plugins.FT8_RUNS, plugins.FT8_SLOTS, plugins.NOISE_S))



class Ft4VerdictTest(unittest.TestCase):
    """FT4's rules' arithmetic, on figures given."""

    @staticmethod
    def verdicts(found=90, busy=1.0, noise=0):
        result = plugins.Ft4Measure(noise_s=3600.0, noise_ft4=noise)
        for level in plugins.FT4_LEVELS_DB:
            result.ft4.sent[level], result.ft4.found[level] = 100, 100
        result.ft4.found[plugins.FT4_RULE_DB] = found
        result.ft4.busy_s = [busy]
        return "\n".join(plugins.ft4_verdicts(result))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertRegex(text, r"1\. Processor time: .* 1\.00 s at most \(rule 2\.5 s\): passes\.")
        self.assertRegex(text, r"\n2\. .*clock 1 s off: 90\.0% at -13 dB in 2,500 Hz: passes the rule's 90%")
        self.assertRegex(text, r"\n3\. .*: 0 FT4 messages returned: passes the rule")

    def test_each_rule_fails_on_its_limit(self):
        self.assertIn("89.0% at -13 dB in 2,500 Hz: fails", self.verdicts(found=89))
        self.assertIn("(rule 2.5 s): passes", self.verdicts(busy=2.5))
        self.assertIn("(rule 2.5 s): fails", self.verdicts(busy=2.51))
        self.assertIn("1 FT4 messages returned: fails", self.verdicts(noise=1))


class Ft4RunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        # One SNR, few stations: a run that never reads its figures.
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(plugins, "FT4_LEVELS_DB", (plugins.FT4_RULE_DB,)), \
                mock.patch.object(plugins, "FT4_PER_SLOT", 3), mock.patch.object(plugins, "FT4_BUSY", 4):
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--plugin", "ft4", "--runs", "1", "--slots", "1", "--noise-s", "1",
                                   "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        for number in range(1, 4):
            self.assertRegex(text, rf"\n{number}\. .*(passes|fails)")
        self.assertEqual([row[:2] for row in tables_of(text)[0][1:]], [["-13", "3"], ["busy", "4"]])

    def test_its_options(self):
        for argv in (["--plugin", "ft4", "--seconds", "1"], ["--plugin", "ft4", "--slots", "0"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "ft4"])
        self.assertEqual((options.runs, options.slots, options.noise_s),
                         (plugins.FT4_RUNS, plugins.FT8_SLOTS, plugins.NOISE_S))


class LoraRulesTest(unittest.TestCase):
    @staticmethod
    def verdicts(found=90, one=10.0, six=40.0, noise=0):
        result = plugins.LoraMeasure(noise_s=3600.0, noise_frames=noise)
        result.wrong = ["noise, SF 7: b'?'"] * noise
        for spreading in plugins.lora_phy.SPREADING_FACTORS:
            for margin in plugins.LORA_MARGINS_DB:
                result.sent[spreading, margin] = result.found[spreading, margin] = 100
        result.found[8, plugins.LORA_RULE_DB] = found
        result.runs = [plugins.LoraRun(one, six, 9.0, 30.0, "0.10")]
        return "\n".join(plugins.lora_verdicts(result))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertRegex(text, r"1\. .*one LoRa APRS channel 10\.0% of one core \(rule 12%\): passes;"
                               r" six channels 40\.0% \(rule 50%\): passes\.")
        self.assertRegex(text, r"\n2\. .*: 90\.0% at SF 8, the lowest: passes the rule's 90%")
        self.assertRegex(text, r"\n3\. Returned, not sent: 0, .*: passes the rule")

    def test_each_rule_fails_on_its_limit(self):
        self.assertIn("89.0% at SF 8, the lowest: fails", self.verdicts(found=89))
        self.assertIn("(rule 12%): fails", self.verdicts(one=12.0))
        self.assertIn("(rule 50%): fails", self.verdicts(six=50.0))
        self.assertIn("1 over 3600 s of noise alone: fails", self.verdicts(noise=1))

    def test_the_datasheets_limits(self):
        self.assertEqual([plugins.lora_limit_db(each) for each in plugins.lora_phy.SPREADING_FACTORS],
                         [-7.5, -10.0, -12.5, -15.0, -17.5, -20.0])

    def test_a_frame_returned_twice_or_not_sent_is_wrong(self):
        result = plugins.LoraMeasure()
        scene = plugins.lora_modulator.alone(7, 0.0, 2, 1, 250_000)

        def frame(payload):
            return plugins.lora_phy.Frame(0, 7, 125_000.0, 1, 0x12, payload, True, 0.0, 0.0, 0.0, False, 20)

        first = scene.transmissions[0].payload
        self.assertEqual(plugins.lora_sent(result, scene, [frame(first), frame(first), frame(b"other")]), 1)
        self.assertEqual(len(result.wrong), 2)


class LoraRunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        # The fastest spreading factors, few frames: a run that never reads its figures.
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(plugins, "LORA_MARGINS_DB", (plugins.LORA_RULE_DB,)), \
                mock.patch.object(plugins.lora_phy, "SPREADING_FACTORS", (7, 8)):
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--plugin", "lora", "--runs", "1", "--seconds", "0.5", "--frames", "2",
                                   "--noise-s", "1", "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        for number in range(1, 4):
            self.assertRegex(text, rf"\n{number}\. .*(passes|fails)")
        self.assertEqual([row[:2] for row in tables_of(text)[1][1:]], [["7", "-7.5"], ["8", "-10"]])

    def test_its_options(self):
        for argv in (["--plugin", "lora", "--slots", "1"], ["--plugin", "lora", "--frames", "0"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "lora"])
        self.assertEqual((options.runs, options.seconds, options.frames, options.noise_s),
                         (plugins.LORA_RUNS, plugins.LORA_SECONDS, plugins.LORA_FRAMES, plugins.NOISE_S))


class NavtexRulesTest(unittest.TestCase):
    """NAVTEX's rules' arithmetic, on figures given, and its tally."""

    @staticmethod
    def verdicts(right=990, named=95, percent=10.0, wrong=0, invented=()):
        result = plugins.NavtexMeasure(percent=[percent], noise_s=3600.0, invented=list(invented))
        for level in plugins.navtex_modulator.LEVELS_DB:
            result.characters[level], result.right[level] = 1_000, 1_000
            result.messages[level] = result.named[level] = 100
        result.right[plugins.NAVTEX_RULE_DB], result.named[plugins.NAVTEX_RULE_DB] = right, named
        result.wrong[-2.0] = wrong
        return "\n".join(plugins.navtex_verdicts(result))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertRegex(text, r"1\. .*four channels 10\.0% of one core \(rule 20%\): passes\.")
        self.assertRegex(text, r"\n2\. At 3 dB in 500 Hz: 99\.00% of the characters right \(rule 99%\): passes;"
                               r" 95\.0% of the messages with their identity \(rule 95%\): passes\.")
        self.assertRegex(text, r"\n3\. Messages returned, not sent: 0, .*: passes;"
                               r" .*: 0\.000% \(rule 0\.1%\): passes\.")

    def test_each_rule_fails_on_its_limit(self):
        self.assertIn("(rule 20%): fails", self.verdicts(percent=20.0))
        self.assertIn("98.90% of the characters right (rule 99%): fails", self.verdicts(right=989))
        self.assertIn("(rule 95%): fails", self.verdicts(named=94))
        self.assertIn("(rule 0.1%): passes", self.verdicts(wrong=7))
        self.assertIn("(rule 0.1%): fails", self.verdicts(wrong=8))
        self.assertIn("(rule 0): fails", self.verdicts(invented=("FA01",)))

    def scene(self):
        modulator = plugins.navtex_modulator
        sent = modulator.Transmission([modulator.Message("F", "A", 1, "SEA 25")], 12_000, 3.0)
        return modulator.Scene(12_000.0, [sent], 1, sent.end(12_000.0))

    def test_sent_characters_are_the_texts(self):
        sent = plugins.navtex_sent(self.scene())
        self.assertEqual("".join(character for _, character, _, _ in sent), "\r\nSEA 25\r\nNNNN\r\n\n")
        self.assertEqual("".join(character for _, character, _, text in sent if text), "\r\nSEA 25\r\n")

    def test_characters_shown_are_compared_with_those_sent(self):
        scene = self.scene()
        times = [time_s for time_s, *_ in plugins.navtex_sent(scene)]
        result = plugins.NavtexMeasure()

        def message(text):
            return plugins.navtex.Message(0.0, "F", "A", 1, text, True, tuple(zip(times, text)))

        plugins.navtex_characters(result, scene, [message("\r\nSE* WT")])
        self.assertEqual((result.characters[3.0], result.right[3.0], result.wrong[3.0]), (10, 5, 2))
        # Shown while nothing is sent: wrong too.
        stray = plugins.navtex.Message(0.0, None, None, None, "A", False, ((0.2, "A"), (0.4, "*")))
        plugins.navtex_characters(result, scene, [stray])
        self.assertEqual(result.wrong[3.0], 3)

    def test_a_message_returned_twice_or_not_sent_is_invented(self):
        scene = self.scene()
        start = 1.0 + 0.14 * scene.transmissions[0].signals.index(plugins.navtex_modulator.LETTERS["Z"])

        def message(time_s, station="F"):
            return plugins.navtex.Message(time_s, station, "A", 1, "", True)

        result = plugins.NavtexMeasure()
        plugins.navtex_messages(result, scene, [message(start), message(start, "G"), message(start), message(0.0)])
        self.assertEqual((result.messages[3.0], result.named[3.0], len(result.invented)), (1, 1, 3))


class NavtexRunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        # One SNR, one message: a run that never reads its figures.
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(plugins.navtex_modulator, "alone", functools.partial(
                    plugins.navtex_modulator.alone, levels=(plugins.NAVTEX_RULE_DB,))):
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--plugin", "navtex", "--runs", "1", "--seconds", "0.5", "--messages", "1",
                                   "--noise-s", "1", "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        for number in range(1, 4):
            self.assertRegex(text, rf"\n{number}\. .*(passes|fails)")
        self.assertEqual([row[0] for row in tables_of(text)[0][1:]],
                         [f"{level:g}" for level in plugins.navtex_modulator.LEVELS_DB])

    def test_its_options(self):
        for argv in (["--plugin", "navtex", "--slots", "1"], ["--plugin", "navtex", "--messages", "0"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "navtex"])
        self.assertEqual((options.runs, options.seconds, options.messages, options.noise_s),
                         (plugins.NAVTEX_RUNS, plugins.NAVTEX_SECONDS, plugins.NAVTEX_MESSAGES, plugins.NOISE_S))



class FaxRulesTest(unittest.TestCase):
    """The weather fax's rules' arithmetic, on figures given, and its
    tally."""

    @staticmethod
    def verdicts(percent=6.0, framed=95, black=95.0, white=95.0, grey=2.0, slant=1, late=95, invented=()):
        result = plugins.FaxMeasure(percent=[percent], blacks={10.0: [black]}, whites={10.0: [white]},
                                    greys={20.0: [0.5, -grey]}, slants=[0, -slant], late=100, late_kept=late,
                                    invented=list(invented), noise_s=3600.0)
        result.charts[3.0], result.framed[3.0] = 100, framed
        return "\n".join(plugins.fax_verdicts(result))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertNotIn("fails", text)
        self.assertRegex(text, r"^1\. .* 6\.0% of one core \(rule 10%\): passes\.")
        self.assertRegex(text, r"\n2\. At 3 dB in 3 kHz: 95\.0% of the charts .* \(rule 95%\): passes\.")
        self.assertRegex(text, r"\n3\. .* \(rule 95%\): passes; .* \(rule 2%\): passes; .* \(rule 1\): passes\.")
        self.assertRegex(text, r"\n4\. .* \(rule 95%\): passes\.\n5\. .* \(rule 0\): passes\.$")

    def test_each_rule_fails_on_its_limit(self):
        for figures in ({"percent": 10.0}, {"framed": 94}, {"black": 94.9}, {"white": 94.9}, {"grey": 2.1},
                        {"slant": 2}, {"late": 94}, {"invented": ("a chart",)}):
            with self.subTest(**figures):
                self.assertEqual(self.verdicts(**figures).count("fails"), 1)
        self.assertEqual("\n".join(plugins.fax_verdicts(plugins.FaxMeasure(percent=[1.0]))).count("fails"), 5)

    def scene(self, clock_ppm=0.0):
        modulator = plugins.fax_modulator
        pixels = modulator.chart(np.random.default_rng(1), 60)
        sent = modulator.Transmission(pixels, 12_000, 10.0, clock_ppm=clock_ppm)
        return modulator.Scene(12_000.0, [sent], 1, sent.end(12_000.0)), sent

    def chart(self, sent, points=0.0, pixels=None, **changes):
        fields = {"start_s": 1.0 + sent.first_line_s + points * sent.line_s / 1810, "speed": 120, "index": 576,
                  "found": "tones", "framed": True, "tuning_hz": 0.0, "ended": "tone",
                  "pixels": sent.pixels if pixels is None else pixels, **changes}
        return plugins.fax.Chart(**fields)

    def test_charts_framed(self):
        scene, sent = self.scene()
        for changes, framed in (({"points": 4.0}, 1), ({"points": -6.0}, 0), ({"speed": 90}, 0), ({"index": 288}, 0),
                                ({"found": "phasing"}, 0), ({"framed": False}, 0), ({"ended": "next"}, 0)):
            with self.subTest(**changes):
                result = plugins.FaxMeasure()
                plugins.fax_framing(result, scene, [self.chart(sent, **changes)])
                self.assertEqual((result.charts[10.0], result.framed[10.0], result.invented), (1, framed, []))

    def test_a_chart_in_two_or_not_sent_is_invented(self):
        scene, sent = self.scene()
        result = plugins.FaxMeasure()
        found = plugins.fax_sent(result, scene, [self.chart(sent), self.chart(sent, start_s=60.0),
                                                 self.chart(sent, start_s=500.0)])
        self.assertEqual((len(found), len(result.invented)), (1, 2))

    def test_points_are_compared_with_what_was_sent_during_them(self):
        scene, sent = self.scene()
        result = plugins.FaxMeasure()
        plugins.fax_image(result, scene, [self.chart(sent, 0.3)])
        self.assertEqual((result.blacks[10.0], result.whites[10.0], result.slants), ([100.0], [100.0], [0]))
        self.assertEqual(max(map(abs, result.greys[10.0])), 0.0)
        result = plugins.FaxMeasure()
        plugins.fax_image(result, scene, [self.chart(sent, pixels=np.full_like(sent.pixels, 255))])
        self.assertEqual((result.blacks[10.0], result.whites[10.0]), ([0.0], [100.0]))


class FaxRunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        # One SNR, one short chart of each: a run that never reads its figures.
        modulator = plugins.fax_modulator
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(modulator, "framed", functools.partial(modulator.framed, levels=(3.0,))), \
                mock.patch.object(modulator, "whole", functools.partial(modulator.whole, lines=60)), \
                mock.patch.object(plugins, "time_fax", return_value=(6.0, 4.0)):
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--plugin", "fax", "--runs", "1", "--charts", "1", "--noise-s", "3",
                                   "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        for number in range(1, 6):
            self.assertRegex(text, rf"\n{number}\. .*(passes|fails)")
        self.assertEqual([row[0] for row in tables_of(text)[0][1:]], [f"{level:g}" for level in modulator.LEVELS_DB])

    def test_the_time_is_a_chart_s(self):
        # From 2.4 MS/s, a tenth of a second of a chart, once its phasing has been read.
        percent, filter_percent = plugins.time_fax(0.1, 1)
        self.assertGreater(percent, filter_percent)
        self.assertGreater(filter_percent, 0.0)

    def test_its_options(self):
        for argv in (["--plugin", "fax", "--messages", "1"], ["--plugin", "fax", "--charts", "0"],
                     ["--plugin", "navtex", "--charts", "1"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "fax"])
        self.assertEqual((options.runs, options.seconds, options.charts, options.noise_s),
                         (plugins.FAX_RUNS, plugins.FAX_SECONDS, plugins.FAX_CHARTS, plugins.NOISE_S))


class AcarsRulesTest(unittest.TestCase):
    """ACARS's rules' arithmetic, on figures given, and its tally."""

    @staticmethod
    def verdicts(found=95, percent=10.0, invented=()):
        result = plugins.AcarsMeasure(noise_s=3600.0)
        for each in plugins.ACARS_CORRECTIONS:
            result.percent[each] = [percent]
            result.found[each][plugins.ACARS_RULE_DB] = found
            result.invented[each] = ["a block"] * (each in invented)
        result.sent[plugins.ACARS_RULE_DB] = 100
        return "\n".join(plugins.acars_verdicts(result))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertNotIn("fails", text)
        self.assertRegex(text, r"^1\. .*5 channels 10\.0% of one core \(rule 20%\): passes\.")
        self.assertRegex(text, r"\n2\. At 8 dB in 25 kHz, 2 .*: 95\.0% of the blocks \(rule 95%\): passes\.")
        self.assertRegex(text, r"\n3\. .*: 2: passes\.\n4\. .* \(rule 0 with 2\): passes\.$")

    def test_each_rule_fails_on_its_limit(self):
        self.assertIn("(rule 20%): fails", self.verdicts(percent=20.0))
        self.assertIn("(rule 95%): fails", self.verdicts(found=94))
        text = self.verdicts(invented=(0,))
        self.assertIn("not even without correction: fails", text)
        self.assertIn("(rule 0 with 0): fails", text)

    def test_the_most_correction_that_invents_nothing_is_kept(self):
        self.assertIn(": 1: passes", self.verdicts(invented=(2,)))
        self.assertIn(": 0: passes", self.verdicts(invented=(1,)))

    def test_a_block_returned_twice_or_not_sent_is_invented(self):
        modulator = plugins.acars_modulator
        sent = modulator.Transmission(modulator.Block(text="TEST"), 12_000, 8.0)
        scene = modulator.Scene(12_000.0, [sent], 1, sent.end(12_000.0))
        start_s = 1.0 + sent.before_s + 8 * modulator.PRE_KEY * sent.bit_s

        def block(time_s, text="TEST"):
            return plugins.acars_link.Block(time_s, 0.0, "2", ".QQ-TST", "\x15", "H1", "1", text, False)

        result = plugins.AcarsMeasure()
        plugins.acars_found(result, 1, scene, [block(start_s, "TASK"), block(start_s), block(start_s), block(0.0)])
        self.assertEqual((result.found[1][8.0], len(result.invented[1])), (1, 3))


class AcarsRunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        # One C/N, one block: a run that never reads its figures.
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(plugins.acars_modulator, "alone", functools.partial(
                    plugins.acars_modulator.alone, levels=(16.0,))):
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--plugin", "acars", "--runs", "1", "--seconds", "0.5", "--messages", "1",
                                   "--noise-s", "1", "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        for number in range(1, 5):
            self.assertRegex(text, rf"\n{number}\. .*(passes|fails)")
        self.assertEqual([row[0] for row in tables_of(text)[0][1:]],
                         [f"{level:g}" for level in plugins.acars_modulator.LEVELS_DB])

    def test_its_options(self):
        for argv in (["--plugin", "acars", "--slots", "1"], ["--plugin", "acars", "--messages", "0"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "acars"])
        self.assertEqual((options.runs, options.seconds, options.messages, options.noise_s),
                         (plugins.ACARS_RUNS, plugins.ACARS_SECONDS, plugins.ACARS_MESSAGES, plugins.NOISE_S))


class Vdl2RulesTest(unittest.TestCase):
    """VDL Mode 2's rules' arithmetic, on figures given, and its tally."""

    @staticmethod
    def verdicts(found=95, percent=10.0, invented=()):
        result = plugins.Vdl2Measure(percent=[percent], invented=list(invented), noise_s=3600.0)
        result.sent[plugins.VDL2_RULE_DB], result.found[plugins.VDL2_RULE_DB] = 100, found
        return "\n".join(plugins.vdl2_verdicts(result))

    def test_every_rule_passes(self):
        text = self.verdicts()
        self.assertNotIn("fails", text)
        self.assertRegex(text, r"^1\. .*6 channels 10\.0% of one core \(rule 25%\): passes\.")
        self.assertRegex(text, r"\n2\. At 16 dB in 25 kHz: 95\.0% of the messages \(rule 95%\): passes\.")
        self.assertRegex(text, r"\n3\. .* \(rule 0\): passes\.$")

    def test_each_rule_fails_on_its_limit(self):
        self.assertIn("(rule 25%): fails", self.verdicts(percent=25.0))
        self.assertIn("(rule 95%): fails", self.verdicts(found=94))
        self.assertIn("(rule 0): fails", self.verdicts(invented=["a frame"]))

    def test_a_message_returned_twice_or_not_sent_is_invented(self):
        modulator, link = plugins.vdl2_modulator, plugins.vdl2_link
        frame = modulator.Frame(data=modulator.Block(text="TEST").data())
        sent = modulator.Transmission([frame], 42_000, 16.0)
        scene = modulator.Scene(42_000.0, [sent], 1, sent.end(42_000.0))
        start_s = 1.0 + sent.word_s

        def returned(time_s, data=frame.data):
            return link.Frame(time_s, 0.0, 0.0, link.Address(*frame.source), link.Address(*frame.destination), False,
                              False, 0, data, 0, link.acars_of(data, time_s, 0.0))

        result = plugins.Vdl2Measure()
        plugins.vdl2_found(result, scene, [returned(start_s, modulator.Block(text="TASK").data()), returned(start_s),
                                           returned(start_s), returned(0.0)])
        self.assertEqual((result.found[16.0], len(result.invented)), (1, 3))


class Vdl2RunTest(unittest.TestCase):
    def test_a_short_measure_writes_its_tables(self):
        # One C/N, one message: a run that never reads its figures.
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(plugins.vdl2_modulator, "alone", functools.partial(
                    plugins.vdl2_modulator.alone, levels=(16.0,))):
            output = Path(folder) / "table.md"
            out, err = io.StringIO(), io.StringIO()
            status = plugins.main(["--plugin", "vdl2", "--runs", "1", "--seconds", "0.5", "--messages", "1",
                                   "--noise-s", "1", "--output", str(output)], out, err)
            self.assertEqual(status, plugins.EXIT_DONE, err.getvalue())
            text = output.read_text(encoding="utf-8")
        self.assertEqual(text, out.getvalue())
        for number in range(1, 4):
            self.assertRegex(text, rf"\n{number}\. .*(passes|fails)")
        self.assertEqual([row[0] for row in tables_of(text)[0][1:]],
                         [f"{level:g}" for level in plugins.vdl2_modulator.LEVELS_DB])

    def test_its_options(self):
        for argv in (["--plugin", "vdl2", "--slots", "1"], ["--plugin", "vdl2", "--messages", "0"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with mock.patch("sys.stderr", io.StringIO()):
                    plugins.parse_options(argv)
        options = plugins.parse_options(["--plugin", "vdl2"])
        self.assertEqual((options.runs, options.seconds, options.messages, options.noise_s),
                         (plugins.VDL2_RUNS, plugins.VDL2_SECONDS, plugins.VDL2_MESSAGES, plugins.NOISE_S))


if __name__ == "__main__":
    unittest.main()
