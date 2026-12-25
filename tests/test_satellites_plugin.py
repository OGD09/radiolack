"""The satellites' plugin (plugins/satellites.py), its sky (sky.py), the
core's input without samples and a channel that follows a Doppler shift
(plugins/core.py), Follow in the radio (radio.py) on the fake rtl_tcp's
fictitious satellite (tests/satellite_sky.py), and CelesTrak's fetches by
the engine against a stand-in of its GP service on 127.0.0.1. Never the
network. Skipped where the sgp4 module is missing (pip's extra
``satellites``, python3-sgp4), but for what needs no predictions."""

from __future__ import annotations

import asyncio
import dataclasses
import datetime
import json
import math
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from radiolack import orbits
from radiolack import sky as sky_module
from radiolack.demod import MODE_BANDWIDTHS_HZ
from radiolack.elements import Elements, from_tle
from radiolack.engine import Engine
from radiolack.orbits import PredictionError
from radiolack.plugins import PLUGINS
from radiolack.plugins.core import Block, Output, Plugin, PluginRun, Setting, Waiting
from radiolack.plugins import satellites as satellites_plugin
from radiolack.plugins.satellites import PLUGIN, SatellitesDecoder
from radiolack.rtltcp import RtlTcpSource
from radiolack.satellites import USES, checked_satellite
from radiolack.sky import DOWNLINK_USES, NO_ELEMENTS, NO_POSITION, Sky, Tracker, default_downlink, start
from tests import probe_plugins, satellite_sky
from tests.fakes import LOOPBACK, FakeRtlTcp
from tests.test_celestrak import StandInGp
from tests.test_elements import ISS_LINE1, ISS_LINE2
from tests.test_engine import eventually, of_type, waiting

try:
    import sgp4  # noqa: F401
    HAVE_SGP4 = True
except ImportError:
    HAVE_SGP4 = False

needs_sgp4 = unittest.skipUnless(HAVE_SGP4, "the sgp4 module is missing (python3-sgp4, pip's satellites extra)")
SATELLITE = checked_satellite(satellite_sky.satellite_entry())
UPLINK_ONLY = checked_satellite({"number": 900_000_002, "name": "Uplink only", "frequencies": [
    {"frequency_hz": 145_990_000, "direction": "uplink", "mode": "NFM", "use": "voice"}]})


def sky_at(highest_s: float, *, position: bool = True, elements: bool = True) -> Sky:
    """A sky of the fictitious satellite, highest over the antenna at
    ``highest_s``."""
    found = {satellite_sky.NUMBER: satellite_sky.overhead(highest_s)} if elements else {}
    return Sky([SATELLITE], found, satellite_sky.POSITION if position else None)


def far_from_any_pass(now_s: float) -> float:
    """A highest point some hours away whose satellite is down at
    ``now_s`` and does not rise within the notice."""
    for hours in (3, 4, 5, 6, 7, 8):
        highest_s = now_s + hours * 3600
        elements = satellite_sky.overhead(highest_s)
        passes = Tracker().propagator(elements).passes(sky_at(highest_s).observer, now_s, 1.0, 5.0)
        if not passes or passes[0].rise_s is not None and passes[0].rise_s > now_s + sky_module.NOTICE_S:
            return highest_s
    raise AssertionError("no quiet time found")


class NoInputTest(unittest.TestCase):
    """The core's input "none" and ``Waiting``."""

    def test_a_plugin_without_input_takes_no_other(self):
        with self.assertRaisesRegex(ValueError, "without input takes no other"):
            Plugin(id="mixed", name="Mixed", family="open", input="none", rates=(1.0, 1.0),
                   make=lambda rate, settings: None, input_setting="listen",
                   settings=(Setting("listen", "Listen", "choice", "none",
                                     options=(("none", "None"), ("audio", "Audio"))),))

    def test_its_decoder_is_called_at_its_rate_with_the_context_and_may_wait(self):
        calls: list[Block] = []
        wait = threading.Event()

        class Decoder:
            def __init__(self, rate_hz, settings):
                pass

            def process(self, block):
                calls.append(block)
                if wait.is_set():
                    raise Waiting("it needs something")
                return Output(entities={"tick": {"count": len(calls)}})

        plugin = Plugin(id="ticking", name="Ticking", family="open", input="none", rates=(20.0, 20.0),
                        make=Decoder, views=("table",))
        changed = threading.Event()
        run = PluginRun(plugin, {}, changed.set, context=lambda: "the sky", wall=lambda: 1234.5)
        self.addCleanup(run.stop)
        deadline = time.monotonic() + 5
        while len(calls) < 3 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertGreaterEqual(len(calls), 3)
        self.assertEqual(run.state, "running")
        self.assertEqual((len(calls[0].samples), calls[0].time_s, calls[0].context), (0, 1234.5, "the sky"))
        self.assertEqual(run.results.since(0)[0][0]["fields"]["count"] >= 1, True)
        wait.set()
        while run.state != "waiting" and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual((run.state, run.why), ("waiting", "it needs something"))
        wait.clear()
        while run.state != "running" and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(run.state, "running")

    def test_a_channel_follows_its_shift(self):
        rate_hz, centre_hz = 1_024_000.0, 145_000_000.0
        wanted_hz = 145_100_000.0
        shift_hz = 3_210.0
        plugin = probe_plugins.CHANNEL
        settings = {"frequency_hz": wanted_hz, "width_hz": 10_000.0}
        found: list[float] = []
        run = PluginRun(plugin, settings, lambda: None, shift=lambda frequency_hz: shift_hz
                        if frequency_hz == wanted_hz else 0.0)
        self.addCleanup(run.stop)
        t = np.arange(rate_hz // 10) / rate_hz
        offset = 0
        deadline = time.monotonic() + 5
        while not found and time.monotonic() < deadline:
            block = np.exp(2j * np.pi * (wanted_hz + shift_hz - centre_hz) * (t + offset / rate_hz)).astype(np.complex64)
            offset += len(t)
            run.feed(block, rate_hz, centre_hz, time.time())
            time.sleep(0.02)
            entities = run.results.since(0)[0]
            if entities:
                found.append(entities[0]["fields"]["strongest_hz"])
        self.assertTrue(found)
        # The signal arrives 3.21 kHz above: the channel took it there, and shows it at its frequency.
        self.assertAlmostEqual(found[0], wanted_hz, delta=10.0)


@needs_sgp4
class SkyTest(unittest.TestCase):
    def test_its_copy_for_a_radio_s_process(self):
        sky = sky_at(time.time() + 60)
        again = Sky.from_copy(json.loads(json.dumps(sky.copy())))
        self.assertEqual(again.copy(), sky.copy())
        self.assertEqual(again.satellite(satellite_sky.NUMBER), SATELLITE)
        with self.assertRaises(ValueError):
            Sky.from_copy({"satellites": [], "elements": [], "position": "here"})

    def test_a_radio_s_names_the_satellite_whose_pass_holds_its_receiver(self):
        sky = sky_at(time.time() + 60)
        held = sky.holding(satellite_sky.NUMBER)
        self.assertEqual((sky.held, held.held), (None, satellite_sky.NUMBER))
        self.assertEqual((held.copy(), held.observer), (sky.copy(), sky.observer))

    def test_what_the_predictions_need(self):
        self.assertEqual(sky_at(time.time(), position=False).needs(), NO_POSITION)
        self.assertEqual(sky_at(time.time(), elements=False).needs(), NO_ELEMENTS)
        self.assertIsNone(sky_at(time.time()).needs())

    def test_follow_takes_the_downlink_named_or_the_first_by_its_use(self):
        now_s = time.time()
        sky = sky_at(now_s + 60)
        followed = start(sky, Tracker(), satellite_sky.NUMBER, None, 5.0, now_s)
        self.assertEqual(followed.frequency_hz, satellite_sky.DOWNLINK_HZ)       # voice before APRS
        followed = start(sky, Tracker(), satellite_sky.NUMBER, 435_880_000, 5.0, now_s)
        self.assertEqual(followed.frequency_hz, 435_880_000)
        followed = start(sky, Tracker(), satellite_sky.NUMBER, satellite_sky.DOWNLINK_HZ, 5.0, now_s)
        self.assertEqual(followed.frequency_hz, satellite_sky.DOWNLINK_HZ)
        self.assertIsNotNone(followed.set_s)
        self.assertGreater(followed.set_s, now_s + 60)

    def test_follow_searches_a_long_pass_s_set_again(self):
        # A high orbit, two revolutions a day: its passes last hours.
        high = dataclasses.replace(from_tle(ISS_LINE1, ISS_LINE2), number=99_998, mean_motion=2.005,
                                   eccentricity=0.001, bstar=0.0)
        entry = checked_satellite({"number": 99_998, "name": "High", "frequencies": [
            {"frequency_hz": 435_000_000, "direction": "downlink", "mode": "NFM", "use": "beacon"}]})
        sky = Sky([entry], {99_998: high}, (40.0, 10.0))
        tracker = Tracker()
        [long] = [each for each in tracker.propagator(high).passes(sky.observer, high.epoch_s, 48, 5.0)
                  if each.rise_s is not None and each.set_s is not None
                  and each.set_s - each.rise_s > 2.5 * 3600][:1]
        now_s = long.rise_s + 60
        followed = start(sky, tracker, 99_998, None, 5.0, now_s)
        self.assertIsNone(followed.set_s)       # beyond the first search
        self.assertEqual(followed.searched_s, now_s + sky_module.SET_SEARCH_HOURS * 3600)
        searches = 0
        while followed.set_s is None:       # each time Follow reaches the search's end
            self.assertTrue(followed.search_set(followed.searched_s))
            searches += 1
        self.assertEqual(searches, math.ceil((long.set_s - now_s) / 7200) - 1)
        self.assertAlmostEqual(followed.set_s, long.set_s, delta=0.1)
        self.assertFalse(followed.search_set(long.set_s + 1))

    def test_the_default_downlink_goes_by_use_then_by_the_file_s_order(self):
        self.assertEqual(sorted(DOWNLINK_USES), sorted(set(USES) - {"lrpt"}))     # Follow never takes LRPT
        voice, aprs = (each for each in SATELLITE.frequencies if each.direction == "downlink")
        sstv = dataclasses.replace(aprs, frequency_hz=437_550_000, use="sstv")
        first = dataclasses.replace(aprs, frequency_hz=437_800_000, use="repeater")
        second = dataclasses.replace(first, frequency_hz=436_795_000)
        self.assertIs(default_downlink((sstv, aprs, voice)), voice)
        self.assertIs(default_downlink((sstv, aprs, first, second)), first)
        self.assertIs(default_downlink((sstv, aprs, second, first)), second)
        self.assertIs(default_downlink((sstv,)), sstv)

    def test_follow_s_target_and_the_channels_shifts(self):
        now_s = time.time()
        followed = start(sky_at(now_s + 120), Tracker(), satellite_sky.NUMBER, satellite_sky.DOWNLINK_HZ, 5.0, now_s)
        followed.offset_hz = -300.0
        rate = followed.range_rate(now_s)
        self.assertLess(rate, 0)        # it nears: its signal arrives higher
        doppler = followed.doppler_hz(rate)
        self.assertGreater(doppler, 1000)
        self.assertEqual(followed.target_hz(rate), round(satellite_sky.DOWNLINK_HZ + doppler - 300))
        shifts = followed.shifts(rate)
        self.assertAlmostEqual(shifts[satellite_sky.DOWNLINK_HZ], doppler - 300, places=6)
        scale = 435_880_000 / satellite_sky.DOWNLINK_HZ
        self.assertAlmostEqual(shifts[435_880_000], (doppler - 300) * scale, delta=0.01)

    def test_follow_s_refusals(self):
        now_s = time.time()
        sky = sky_at(now_s + 60)
        tracker = Tracker()
        with self.assertRaisesRegex(ValueError, "is not listed"):
            start(sky, tracker, 1, None, 5.0, now_s)
        with self.assertRaisesRegex(ValueError, "catalogue number"):
            start(sky, tracker, "25544", None, 5.0, now_s)
        with self.assertRaisesRegex(ValueError, "no downlink on that frequency"):
            start(sky, tracker, satellite_sky.NUMBER, 145_000_000, 5.0, now_s)
        with self.assertRaisesRegex(ValueError, "no downlink to follow"):
            start(Sky([UPLINK_ONLY], {}, satellite_sky.POSITION), tracker, UPLINK_ONLY.number, None, 5.0, now_s)
        weather = dataclasses.replace(SATELLITE, frequencies=(dataclasses.replace(
            SATELLITE.frequencies[0], frequency_hz=137_900_000, mode="OQPSK", use="lrpt"),))
        with self.assertRaisesRegex(ValueError, "no downlink to follow"):      # LRPT, which no VFO's mode plays
            start(Sky([weather], {}, satellite_sky.POSITION), tracker, weather.number, None, 5.0, now_s)
        with self.assertRaisesRegex(ValueError, "antenna's position"):
            start(sky_at(now_s + 60, position=False), tracker, satellite_sky.NUMBER, None, 5.0, now_s)
        with self.assertRaisesRegex(ValueError, "no orbital elements"):
            start(sky_at(now_s + 60, elements=False), tracker, satellite_sky.NUMBER, None, 5.0, now_s)
        with self.assertRaisesRegex(ValueError, "is not up, and does not rise within 5 minutes"):
            start(sky_at(far_from_any_pass(now_s)), tracker, satellite_sky.NUMBER, None, 5.0, now_s)

    def test_an_offset_is_bounded(self):
        self.assertEqual(sky_module.checked_offset(-300.4), -300.0)
        for value in (True, "1", float("nan"), 60_000, 10 ** 400):
            with self.assertRaises(ValueError):
                sky_module.checked_offset(value)


@needs_sgp4
class DecoderTest(unittest.TestCase):
    def decoded(self, sky: object, now_s: float, decoder: SatellitesDecoder | None = None) -> Output:
        decoder = decoder or SatellitesDecoder(1.0, {"min_elevation_deg": 5})
        return decoder.process(Block(np.empty(0, np.float32), 1.0, 0.0, now_s, None, sky))

    def test_a_satellite_up_its_figures_and_its_pass(self):
        now_s = time.time()
        output = self.decoded(sky_at(now_s + 60), now_s)
        fields = output.entities[str(satellite_sky.NUMBER)]
        self.assertEqual(fields["name"], satellite_sky.NAME)
        self.assertTrue(fields["up"])
        self.assertTrue(fields["followable"])
        self.assertFalse(fields["notice"])
        self.assertGreater(fields["elevation_deg"], 30)
        # A weather satellite's LRPT is shown with its Doppler, never followed.
        weather = dataclasses.replace(SATELLITE, frequencies=(dataclasses.replace(
            SATELLITE.frequencies[0], frequency_hz=137_900_000, mode="OQPSK", use="lrpt"),))
        sky = sky_at(now_s + 60)
        lrpt = self.decoded(Sky([weather], sky.elements, sky.position), now_s).entities[str(satellite_sky.NUMBER)]
        self.assertTrue(lrpt["up"])
        self.assertFalse(lrpt["followable"])
        self.assertEqual([each["use"] for each in lrpt["downlinks"]], ["lrpt"])
        self.assertLess(fields["range_rate_km_s"], 0)
        self.assertEqual([each["frequency_hz"] for each in fields["downlinks"]], list(satellite_sky.DOWNLINKS))
        self.assertGreater(fields["downlinks"][0]["doppler_hz"], 1000)
        self.assertIsNotNone(fields["rise_s"])
        self.assertLess(fields["rise_s"], now_s)
        self.assertAlmostEqual(fields["highest_s"], now_s + 60, delta=1.0)
        self.assertGreater(fields["highest_elevation_deg"], 89)
        self.assertGreater(fields["set_s"], now_s + 60)
        self.assertEqual(fields["passes"][0]["highest_s"], fields["highest_s"])
        self.assertTrue(all(each["highest_s"] < now_s + 24 * 3600 + 3600 for each in fields["passes"]))
        self.assertAlmostEqual(fields["elements_s"], now_s + 60 - satellite_sky.LEAD_S, delta=1.0)
        json.dumps(output.entities, allow_nan=False)

    def test_the_pass_s_way_across_the_sky_and_one_orbit_s_ground_track(self):
        now_s = time.time()
        # The track's grid starts half an orbit before now: keep half a second
        # later on the same grid, whatever the wall clock reads.
        period_s = 86_400.0 / satellite_sky.overhead(now_s + 60).mean_motion
        while satellites_plugin.track_times(period_s, now_s)[0] != satellites_plugin.track_times(period_s, now_s + 0.5)[0]:
            now_s += 1.0
        decoder = SatellitesDecoder(1.0, {"min_elevation_deg": 5})
        fields = self.decoded(sky_at(now_s + 60), now_s, decoder).entities[str(satellite_sky.NUMBER)]
        path = fields["path"]
        self.assertLessEqual(len(path), satellites_plugin.PATH_POINTS + 1)
        self.assertGreater(len(path), 10)
        # From the rise to the set, over the minimum elevation, through the highest point overhead.
        self.assertAlmostEqual(path[0][1], 5, delta=0.2)
        self.assertAlmostEqual(path[-1][1], 5, delta=0.2)
        self.assertGreater(max(point[1] for point in path), 85)
        self.assertTrue(all(0 <= azimuth < 360 for azimuth, _ in path))
        track = fields["ground_track"]
        step_s = satellites_plugin.TRACK_STEP_S
        self.assertAlmostEqual(len(track), period_s / step_s, delta=3)
        self.assertTrue(all(abs(latitude) <= satellite_sky.INCLINATION_DEG + 0.5 for latitude, _ in track))
        self.assertTrue(all(-180 <= longitude <= 180 for _, longitude in track))
        # The point under it now lies on the track, within a step's way.
        times = satellites_plugin.track_times(period_s, now_s)
        middle = int(np.argmin(np.abs(times - now_s)))
        self.assertAlmostEqual(track[middle][0], fields["latitude"], delta=4)
        self.assertAlmostEqual(track[middle][1], fields["longitude"], delta=5)
        # The same within a step and a pass: the very lists kept, computed once.
        again = self.decoded(sky_at(now_s + 60), now_s + 0.5, decoder).entities[str(satellite_sky.NUMBER)]
        self.assertEqual(again["path"], path)
        self.assertEqual(again["ground_track"], track)
        json.dumps(fields, allow_nan=False)

    def test_the_way_and_the_track_s_times(self):
        times = satellites_plugin.track_times(5400.0, 10_000.0)
        self.assertTrue(np.all(np.mod(times, satellites_plugin.TRACK_STEP_S) == 0))
        self.assertLessEqual(times[0], 10_000.0 - 2700.0)
        self.assertGreaterEqual(times[-1], 10_000.0 + 2700.0)
        self.assertLessEqual(len(satellites_plugin.track_times(86_164.0, 0.3)), satellites_plugin.TRACK_POINTS + 2)
        from radiolack.orbits import Pass
        whole = Pass(100.0, 10.0, 400.0, 90.0, 60.0, 700.0, 170.0)
        times = satellites_plugin.path_times(whole, 50.0)
        self.assertEqual((times[0], times[-1]), (100.0, 700.0))
        self.assertLessEqual(len(times), satellites_plugin.PATH_POINTS + 1)
        # A pass under way since before the search: from now, as long after its highest point.
        under_way = Pass(None, None, 400.0, 90.0, 60.0, None, None)
        self.assertEqual(list(satellites_plugin.path_times(under_way, 300.0)[[0, -1]]), [300.0, 500.0])

    def test_the_notice_five_minutes_before_it_rises(self):
        now_s = time.time()
        # Highest 7 minutes from now: it rises above 5° about 3 minutes from now.
        fields = self.decoded(sky_at(now_s + 420), now_s).entities[str(satellite_sky.NUMBER)]
        self.assertFalse(fields["up"])
        self.assertTrue(fields["notice"])
        self.assertTrue(fields["followable"])
        self.assertGreater(fields["rise_s"], now_s)
        quiet = self.decoded(sky_at(far_from_any_pass(now_s)), now_s).entities[str(satellite_sky.NUMBER)]
        self.assertFalse(quiet["notice"] or quiet["followable"])

    def test_it_waits_for_what_it_needs(self):
        now_s = time.time()
        for sky, why in ((None, "the satellites are not known yet"), (sky_at(now_s, position=False), NO_POSITION),
                         (sky_at(now_s, elements=False), NO_ELEMENTS)):
            with self.assertRaises(Waiting) as raised:
                self.decoded(sky, now_s)
            self.assertEqual(str(raised.exception), why)

    def test_a_satellite_that_leaves_the_list_leaves_the_results(self):
        now_s = time.time()
        decoder = SatellitesDecoder(1.0, {"min_elevation_deg": 5})
        self.decoded(sky_at(now_s + 60), now_s, decoder)
        output = self.decoded(Sky([SATELLITE, UPLINK_ONLY], {UPLINK_ONLY.number: satellite_sky.overhead(now_s + 60)},
                                  satellite_sky.POSITION), now_s + 1, decoder)
        self.assertEqual(output.gone, [str(satellite_sky.NUMBER)])
        self.assertEqual(list(output.entities), [str(UPLINK_ONLY.number)])
        self.assertEqual(output.entities[str(UPLINK_ONLY.number)]["downlinks"], [])

    def two_satellites(self, now_s: float, other: Elements) -> Sky:
        """The fictitious satellite, up at ``now_s``, and another listed
        with ``other``'s elements."""
        entry = checked_satellite({"number": other.number, "name": "Other", "frequencies": [
            {"frequency_hz": 435_000_000, "direction": "downlink", "mode": "NFM", "use": "beacon"}]})
        return Sky([SATELLITE, entry], {satellite_sky.NUMBER: satellite_sky.overhead(now_s + 60),
                                        other.number: other}, satellite_sky.POSITION)

    def test_a_satellite_that_sgp4_cannot_place_leaves_unsearched(self):
        # Elements whose drag SGP4 brings down 18 days after their epoch, a month on.
        decayed = dataclasses.replace(from_tle(ISS_LINE1, ISS_LINE2), number=99_998, bstar=0.02)
        now_s = time.time()
        decayed = dataclasses.replace(decayed, epoch=datetime.datetime.fromtimestamp(
            now_s - 30 * 86_400, datetime.timezone.utc))
        decoder = SatellitesDecoder(1.0, {"min_elevation_deg": 5})
        with mock.patch.object(orbits.Propagator, "passes", autospec=True,
                               side_effect=orbits.Propagator.passes) as searched:
            for second in range(3):
                output = self.decoded(self.two_satellites(now_s, decayed), now_s + second, decoder)
                self.assertEqual(list(output.entities), [str(satellite_sky.NUMBER)])
        self.assertEqual(searched.call_count, 1)      # the fictitious satellite's, once

    def test_a_satellite_whose_passes_sgp4_cannot_propagate_leaves_alone(self):
        now_s = time.time()
        other = dataclasses.replace(satellite_sky.overhead(now_s + 3600), number=99_997)
        original = orbits.Propagator.passes

        def failing(found, *args, **kwargs):
            if found.elements.number == other.number:
                raise PredictionError("SGP4 cannot propagate satellite 99997 to that time")
            return original(found, *args, **kwargs)

        with mock.patch.object(orbits.Propagator, "passes", autospec=True, side_effect=failing):
            output = self.decoded(self.two_satellites(now_s, other), now_s)
        self.assertEqual(list(output.entities), [str(satellite_sky.NUMBER)])

    def test_the_passes_due_are_searched_again_a_few_at_a_time(self):
        now_s = time.time()
        sky = self.two_satellites(now_s, dataclasses.replace(satellite_sky.overhead(now_s + 3600), number=99_997))
        decoder = SatellitesDecoder(1.0, {"min_elevation_deg": 5})
        with mock.patch.object(orbits.Propagator, "passes", autospec=True,
                               side_effect=orbits.Propagator.passes) as searched:
            self.decoded(sky, now_s, decoder)
            self.assertEqual(searched.call_count, 2)      # both lacked passes: both searched at once
            with mock.patch.object(satellites_plugin, "REFRESH_BUDGET_S", 0.0):
                counts = []
                for second in range(3):
                    searched.reset_mock()
                    output = self.decoded(sky, now_s + satellites_plugin.PASSES_REFRESH_S + second, decoder)
                    counts.append(searched.call_count)
                    self.assertEqual(len(output.entities), 2)
        self.assertEqual(counts, [1, 1, 0])     # one due a call at least, then none
        # Another antenna position: every satellite at once, whatever the time.
        moved = Sky(sky.satellites, sky.elements, (satellite_sky.POSITION[0] + 1, satellite_sky.POSITION[1]))
        with mock.patch.object(orbits.Propagator, "passes", autospec=True,
                               side_effect=orbits.Propagator.passes) as searched, \
                mock.patch.object(satellites_plugin, "REFRESH_BUDGET_S", 0.0):
            self.decoded(moved, now_s + satellites_plugin.PASSES_REFRESH_S + 3, decoder)
        self.assertEqual(searched.call_count, 2)

    def test_its_declaration(self):
        self.assertIn("radiolack.plugins.satellites", PLUGINS)
        self.assertEqual((PLUGIN.id, PLUGIN.input, PLUGIN.inputs), ("satellites", "none", ("none",)))
        self.assertEqual(PLUGIN.defaults(), {"min_elevation_deg": 5})
        self.assertEqual(PLUGIN.entity_names, ("satellite", "satellites"))
        self.assertEqual(PLUGIN.views, ("table", "map"))


class FollowCase(unittest.IsolatedAsyncioTestCase):
    """An engine on the fake rtl_tcp whose sky holds the fictitious
    satellite, highest over the antenna a minute after the start."""

    CENTRE_HZ = 145_500_000

    async def asyncSetUp(self):
        self.enterContext(mock.patch("radiolack.plugins.host.RESULTS_INTERVAL_S", 0.05))
        self.highest_s = time.time() + 60
        self.elements = satellite_sky.overhead(self.highest_s)
        self.downlink = satellite_sky.Downlink(self.elements, deviation_hz=0.0)     # its carrier alone
        self.fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004,
                               sky=(satellite_sky.DOWNLINK_HZ, self.downlink))
        await self.fake.__aenter__()
        self.addAsyncCleanup(self.fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, self.fake.port, centre_hz=self.CENTRE_HZ, sample_rate_hz=1_024_000,
                              settle_s=0.1)
        self.engine = Engine(source, queue_size=64,
                             plugins=(*PLUGINS, "tests.probe_plugins:CHANNEL"))
        self.radio = self.engine.radios[0]
        self.task = asyncio.ensure_future(self.engine.run())
        self.addAsyncCleanup(self.stop_engine)
        self.subscription = self.engine.subscribe()
        self.engine.edit_satellites({"action": "add", **satellite_sky.satellite_entry()})
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "test.json").write_bytes(satellite_sky.omm(self.elements))
        self.engine.configure_satellite_elements({"path": str(folder / "test.json")}, self.subscription)
        self.engine.configure_antenna_position({"latitude": satellite_sky.POSITION[0],
                                                "longitude": satellite_sky.POSITION[1]})
        await eventually(lambda: satellite_sky.NUMBER in self.engine.sky.elements)

    async def stop_engine(self):
        self.engine.close()
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)
        await self.engine.wait_closed()

    def follow(self) -> dict:
        return self.radio.follow_state()

    async def start_plugin(self) -> None:
        self.radio.configure_plugin({"id": "satellites", "run": True})
        await eventually(lambda: self.plugin_state()["state"] == "running")

    def plugin_state(self) -> dict:
        return next(entry for entry in self.radio.plugins_state()["plugins"] if entry["id"] == "satellites")


@needs_sgp4
class FollowTest(FollowCase):
    async def test_the_plugin_shows_the_satellite_to_its_followers(self):
        self.radio.configure_plugin({"results": ["satellites"]}, self.subscription)
        await self.start_plugin()
        # It reads no samples: without clients, scans or other plugins, the radio may stop reading.
        self.assertFalse(self.radio._plugins.running)
        await eventually(lambda: any(
            message["type"] == "plugin_results" and any(each["key"] == str(satellite_sky.NUMBER)
                                                        for each in message["entities"])
            for message in of_type(waiting(self.subscription), "plugin_results")))

    async def test_follow_keeps_the_vfo_on_the_satellite_s_signal(self):
        await self.start_plugin()
        self.radio.configure_follow({"number": satellite_sky.NUMBER})
        state = self.follow()
        self.assertEqual((state["number"], state["name"], state["frequency_hz"], state["mode"], state["offset_hz"]),
                         (satellite_sky.NUMBER, satellite_sky.NAME, satellite_sky.DOWNLINK_HZ, "NFM", 0))
        self.assertIsNotNone(state["set_s"])
        demod = self.radio.demod_state()
        self.assertEqual(demod["mode"], "NFM")
        for _ in range(5):
            await asyncio.sleep(0.25)
            # Where the fake's carrier is now, within the Doppler's moves between two steps.
            self.assertAlmostEqual(self.radio.demod_state()["frequency_hz"],
                                   satellite_sky.DOWNLINK_HZ + self.downlink.doppler_hz(time.time()), delta=25.0)
        self.assertAlmostEqual(self.follow()["doppler_hz"],
                               self.radio.demod_state()["frequency_hz"] - satellite_sky.DOWNLINK_HZ, delta=1.0)
        # Its other downlink's channel follows its own Doppler.
        other = self.radio._follow_shifts[satellite_sky.DOWNLINKS[1]]
        self.assertAlmostEqual(other / self.follow()["doppler_hz"], satellite_sky.DOWNLINKS[1] / satellite_sky.DOWNLINK_HZ,
                               delta=0.05)
        self.assertEqual(self.radio.state()["centre_hz"], self.CENTRE_HZ)      # within the span: not tuned
        self.assertTrue(of_type(waiting(self.subscription), "follow"))

    async def test_a_new_mode_takes_its_width_and_the_same_mode_keeps_the_user_s(self):
        await self.start_plugin()
        # USB's 2.7 kHz lies within NFM's range, yet NFM's voice needs its own width.
        self.radio.configure_demod({"mode": "USB", "bandwidth_hz": 2_700.0})
        self.radio.configure_follow({"number": satellite_sky.NUMBER})
        demod = self.radio.demod_state()
        self.assertEqual((demod["mode"], demod["bandwidth_hz"]), ("NFM", MODE_BANDWIDTHS_HZ["NFM"]))
        # The mode unchanged, at a start or another downlink: the user's width stays.
        voice_hz, aprs_hz = satellite_sky.DOWNLINKS
        self.radio.configure_demod({"bandwidth_hz": 12_000.0})
        self.radio.configure_follow({"number": satellite_sky.NUMBER, "frequency_hz": aprs_hz})
        self.assertEqual(self.radio.demod_state()["bandwidth_hz"], 12_000.0)
        self.radio.configure_follow({"number": None})
        self.radio.configure_follow({"number": satellite_sky.NUMBER, "frequency_hz": voice_hz})
        self.assertEqual(self.radio.demod_state()["bandwidth_hz"], 12_000.0)

    async def test_the_downlink_named_or_voice_first_and_another_in_place(self):
        await self.start_plugin()
        voice_hz, aprs_hz = satellite_sky.DOWNLINKS
        # The VFO beside the APRS downlink: Follow without a downlink still takes the voice one, by its use.
        self.radio.configure({"centre_hz": float(aprs_hz - 300_000)})
        self.radio.configure_demod({"frequency_hz": float(aprs_hz)})
        self.radio.configure_follow({"number": satellite_sky.NUMBER})
        self.assertEqual(self.follow()["frequency_hz"], voice_hz)
        # A client that names a downlink keeps its choice, its offset with it.
        self.radio.configure_follow({"number": satellite_sky.NUMBER, "frequency_hz": aprs_hz, "offset_hz": 400})
        state = self.follow()
        self.assertEqual((state["frequency_hz"], state["offset_hz"]), (aprs_hz, 400))
        # The follow state an older interface reads: its fields unchanged.
        self.assertEqual(set(state), {"type", "number", "name", "frequency_hz", "mode", "doppler_hz", "offset_hz",
                                      "set_s", "ended"})
        # Another downlink while it follows: in place, without an ending, the offset back to zero.
        self.radio.configure_follow({"number": satellite_sky.NUMBER, "frequency_hz": voice_hz})
        state = self.follow()
        self.assertEqual((state["frequency_hz"], state["offset_hz"], state["ended"]), (voice_hz, 0, None))
        self.assertAlmostEqual(self.radio.demod_state()["frequency_hz"], voice_hz + state["doppler_hz"], delta=1.0)

    async def test_an_offset_moves_the_vfo_and_stop_brings_it_back(self):
        await self.start_plugin()
        self.radio.configure_follow({"number": satellite_sky.NUMBER, "offset_hz": 500})
        self.assertEqual(self.follow()["offset_hz"], 500)
        self.radio.configure_follow({"offset_hz": -300})
        state = self.follow()
        self.assertEqual(state["offset_hz"], -300)
        self.assertAlmostEqual(self.radio.demod_state()["frequency_hz"],
                               satellite_sky.DOWNLINK_HZ + state["doppler_hz"] - 300, delta=1.0)
        self.radio.configure_follow({"number": None})
        self.assertEqual(self.follow(), {"type": "follow", "number": None, "ended": "stopped"})
        self.assertEqual(self.radio.demod_state()["frequency_hz"], satellite_sky.DOWNLINK_HZ)

    async def test_what_ends_it(self):
        await self.start_plugin()
        # Tuning by hand: the VFO stays where it was tuned.
        self.radio.configure_follow({"number": satellite_sky.NUMBER})
        self.radio.configure_demod({"frequency_hz": 145_600_000})
        self.assertEqual(self.follow()["ended"], "tuned")
        await asyncio.sleep(0.3)
        self.assertEqual(self.radio.demod_state()["frequency_hz"], 145_600_000)
        # Another mode or filter keeps it.
        self.radio.configure_follow({"number": satellite_sky.NUMBER})
        self.radio.configure_demod({"mode": "AM"})
        self.assertIsNotNone(self.follow()["number"])
        # The pass's set: the VFO back on the downlink.
        self.radio._followed.set_s = time.time() - 1
        await eventually(lambda: self.follow()["number"] is None)
        self.assertEqual(self.follow()["ended"], "set")
        self.assertEqual(self.radio.demod_state()["frequency_hz"], satellite_sky.DOWNLINK_HZ)
        # A set beyond the search, searched again as the search's end comes:
        # found under way, Follow goes on; found set, it ends.
        self.radio.configure_follow({"number": satellite_sky.NUMBER})
        self.radio._followed.set_s, self.radio._followed.searched_s = None, time.time() - 1
        with mock.patch.object(sky_module.Followed, "search_set", autospec=True, return_value=True) as search:
            await eventually(lambda: search.call_count > 1)
        self.assertIsNotNone(self.follow()["number"])
        with mock.patch.object(sky_module.Followed, "search_set", autospec=True, return_value=False):
            await eventually(lambda: self.follow()["number"] is None)
        self.assertEqual(self.follow()["ended"], "set")
        # A scan.
        self.radio.configure_follow({"number": satellite_sky.NUMBER})
        self.radio.configure_scanner({"scan": "signals"})
        self.assertEqual(self.follow()["ended"], "scan")
        self.radio.configure_scanner({"scan": None})
        # The plugin's stop.
        self.radio.configure_follow({"number": satellite_sky.NUMBER})
        self.radio.configure_plugin({"id": "satellites", "run": False})
        self.assertEqual(self.follow()["ended"], "plugin")
        # Its satellite removed.
        await self.start_plugin()
        self.radio.configure_follow({"number": satellite_sky.NUMBER})
        self.engine.edit_satellites({"action": "remove", "number": satellite_sky.NUMBER})
        await eventually(lambda: self.follow()["number"] is None)
        self.assertEqual(self.follow()["ended"], "satellite")

    async def test_refusals_change_nothing(self):
        before = self.radio.demod_state()
        with self.assertRaisesRegex(ValueError, "Satellites does not run on this receiver"):
            self.radio.configure_follow({"number": satellite_sky.NUMBER})
        await self.start_plugin()
        for changes, why in (({"offset_hz": 10}, "no satellite is followed"),
                             ({"number": 1}, "is not listed"),
                             ({"number": satellite_sky.NUMBER, "speed": 1}, "unknown follow field"),
                             ({"frequency_hz": satellite_sky.DOWNLINK_HZ}, "names a satellite"),
                             ({"number": None, "offset_hz": 1}, "takes no other field"),
                             ({"number": satellite_sky.NUMBER, "offset_hz": 1e6}, "offset lies within")):
            with self.assertRaisesRegex(ValueError, why):
                self.radio.configure_follow(changes)
        self.assertEqual(self.radio.demod_state(), before)
        self.assertEqual(self.follow(), {"type": "follow", "number": None, "ended": None})

    async def test_a_channel_on_a_followed_downlink_follows_its_doppler(self):
        # The probe's channel at the fake's downlink: the shift brings its signal to the channel's frequency.
        self.radio.configure_plugin({"id": "probe_channel", "run": True,
                                     "settings": {"frequency_hz": float(satellite_sky.DOWNLINK_HZ)}})
        await self.start_plugin()
        self.radio.configure_follow({"number": satellite_sky.NUMBER})
        self.radio.configure_plugin({"results": ["probe_channel"]}, self.subscription)
        found: list[float] = []

        def strongest() -> bool:
            for message in of_type(waiting(self.subscription), "plugin_results"):
                for each in message["entities"]:
                    if each["key"] == "channel":
                        found.append(each["fields"]["strongest_hz"])
            return len(found) >= 3

        await eventually(strongest)
        # The carrier, at the channel's frequency within a few of the probe's bins, not a Doppler away.
        self.assertAlmostEqual(found[-1], satellite_sky.DOWNLINK_HZ, delta=50.0)


@needs_sgp4
class FollowTunesTest(FollowCase):
    CENTRE_HZ = 144_000_000

    async def test_a_downlink_outside_the_span_tunes_the_receiver_once(self):
        await self.start_plugin()
        self.radio.configure_follow({"number": satellite_sky.NUMBER})
        self.assertEqual(self.radio.state()["centre_hz"], satellite_sky.DOWNLINK_HZ - 1_024_000 / 4)
        self.assertIsNotNone(self.follow()["number"])


class CelestrakTest(unittest.IsolatedAsyncioTestCase):
    """The engine's fetches from CelesTrak: on while its option is on and
    the satellites' plugin runs, once a day at most."""

    async def asyncSetUp(self):
        self.gp = StandInGp()
        await self.gp.start()
        self.addAsyncCleanup(self.gp.stop)
        self.fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004)
        await self.fake.__aenter__()
        self.addAsyncCleanup(self.fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, self.fake.port, centre_hz=145_500_000, sample_rate_hz=1_024_000)
        self.engine = Engine(source, celestrak_url=self.gp.url)
        self.radio = self.engine.radios[0]
        self.addCleanup(self.engine.close)

    async def test_the_option_off_fetches_nothing(self):
        self.radio.configure_plugin({"id": "satellites", "run": True})
        await asyncio.sleep(0.2)
        self.assertEqual(self.gp.requests, [])

    async def test_on_with_the_plugin_running_it_fetches_once_a_day(self):
        self.engine.configure_satellite_elements({"celestrak": True})
        await asyncio.sleep(0.1)
        self.assertEqual(self.gp.requests, [])      # the plugin does not run
        self.radio.configure_plugin({"id": "satellites", "run": True})
        listed = self.engine.satellites.numbers()
        await eventually(lambda: len(self.gp.requests) == len(listed) and not self.engine._fetching)
        self.assertEqual({int(request.query["CATNR"]) for request in self.gp.requests}, listed)
        self.assertEqual(self.engine.elements.get(25544).source, "celestrak")
        state = self.engine.satellites_state()
        self.assertAlmostEqual(state["celestrak_s"], time.time(), delta=10)
        self.assertRegex(state["celestrak_problem"], "CelesTrak gave no elements for")
        self.assertIn(25544, self.engine.sky.elements)
        # Started again within the day: nothing more.
        self.radio.configure_plugin({"id": "satellites", "run": False})
        self.radio.configure_plugin({"id": "satellites", "run": True})
        await asyncio.sleep(0.2)
        self.assertEqual(len(self.gp.requests), len(listed))
        self.assertEqual(self.engine._contents()["settings.json"]["satellites"]["celestrak_s"], state["celestrak_s"])

    async def test_a_refusal_is_said_and_waits_a_day(self):
        self.gp.refuse[25544] = 403
        self.engine.configure_satellite_elements({"celestrak": True})
        self.radio.configure_plugin({"id": "satellites", "run": True})
        await eventually(lambda: self.engine.satellites_state()["celestrak_problem"] is not None)
        self.assertEqual(self.engine.satellites_state()["celestrak_problem"], "CelesTrak answered 403 Forbidden")
        count = len(self.gp.requests)
        self.engine._check_celestrak()
        await asyncio.sleep(0.1)
        self.assertEqual(len(self.gp.requests), count)


if __name__ == "__main__":
    unittest.main()
