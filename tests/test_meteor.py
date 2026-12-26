"""Meteor-M's plugin (docs/design/plugins.md, Meteor-M, pull request 4a):
its views of a pass, its channel written while a fictitious satellite
passes over a fictitious position at sea, decoded after the set in a
thread of its own, a recording decoded once read whole, and what it says
while it waits. The passes come from the LRPT test modulator
(tests/lrpt_modulator.py), the satellite's elements from
tests/satellite_sky.py."""

from __future__ import annotations

import dataclasses
import datetime
import errno
import json
import os
import shutil
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from radiolack import orbits, recordings
from radiolack.plugins import lrpt, lrpt_demod, meteor, msumr, swath
from radiolack.plugins.core import Block, Output, Picture, Waiting
from radiolack.satellites import checked_satellite
from radiolack.sky import Sky
from tests import lrpt_modulator as modulator
from tests import satellite_sky
from tests.fakes import captured_log

RATE_HZ = modulator.CHANNEL_RATE_HZ
DOWNLINK_HZ = 137_900_000.0
WEATHER = checked_satellite({**satellite_sky.weather_entry(), "name": "Meteor-M N9-9"})
OTHER = checked_satellite({**satellite_sky.satellite_entry(), "number": satellite_sky.NUMBER + 1})
SECOND = checked_satellite({**satellite_sky.weather_entry(), "number": satellite_sky.NUMBER + 2,
                            "name": "Meteor-M N9-8"})
HIGHEST_S = 1_900_000_000.0
SETTINGS = {"downlink": str(int(DOWNLINK_HZ)), "rate": "72k", "save_all": True, "keep_iq": False}
FAST = (mock.patch.object(lrpt_demod, "CHUNK_S", 0.15), mock.patch.object(lrpt_demod, "WARMUP_S", 0.1))


def fast(test):
    """Short chunks for the demodulator: a few seconds' pass decodes in a
    few seconds of processor time, as the spike's chain test does."""
    for patch in FAST:
        test = patch(test)
    return test


def sky(elements: bool = True, position: bool = True) -> Sky:
    found = {satellite_sky.NUMBER: satellite_sky.overhead(HIGHEST_S)} if elements else {}
    return Sky([WEATHER], found, satellite_sky.POSITION if position else None)


def both(second_s: float) -> Sky:
    """Two satellites on the Downlink, the second highest at ``second_s``."""
    return Sky([WEATHER, SECOND], {
        WEATHER.number: satellite_sky.overhead(HIGHEST_S),
        SECOND.number: dataclasses.replace(satellite_sky.overhead(second_s), number=SECOND.number)},
        satellite_sky.POSITION)


def fallen():
    """The second satellite's elements, of an orbit that SGP4 finds under
    the ground."""
    return dataclasses.replace(satellite_sky.overhead(HIGHEST_S), number=SECOND.number, mean_motion=18.0)


def strip_channel(apid: int, strips: dict[int, int], whole: bool = True) -> msumr.Channel:
    channel = msumr.Channel(apid)
    for strip, level in strips.items():
        channel.strips[strip] = np.full((8, msumr.WIDTH), level, np.uint8)
        channel.strips[strip][:, :8] = 0      # a little texture for the stretch
        channel.came[strip] = np.ones(msumr.PACKETS_PER_LINE, bool)
        if not whole:
            channel.came[strip][0] = False
    return channel


class CompositeTest(unittest.TestCase):
    def test_natural_colour_by_day(self) -> None:
        channels = {64: strip_channel(64, {3: 50, 4: 60}), 65: strip_channel(65, {3: 100, 4: 110}),
                    66: strip_channel(66, {3: 150, 4: 160})}
        found = meteor.composite(channels)
        assert found is not None
        rgb, views = found.rgb, found.greys
        self.assertEqual((found.view, rgb.shape, found.lines, found.lost, found.channels, found.first, found.last),
                         ("colour", (16, msumr.WIDTH, 3), 16, 0, [1, 2, 3], 3, 4))
        self.assertEqual(sorted(views), ["ch1", "ch2", "ch3"])
        # Red from channel 3, green from 2, blue from 1, each its own stretch.
        for colour, name in enumerate(("ch3", "ch2", "ch1")):
            np.testing.assert_array_equal(rgb[:, :, colour], views[name])
        self.assertEqual((int(views["ch1"][8, 100]), int(views["ch1"][0, 100]), int(views["ch1"][0, 0])), (255, 212, 0))

    def test_two_two_one_without_channel_3_and_infrared_by_night(self) -> None:
        found = meteor.composite({64: strip_channel(64, {0: 40}), 65: strip_channel(65, {0: 90})})
        assert found is not None
        self.assertEqual(found.view, "colour")
        np.testing.assert_array_equal(found.rgb[:, :, 0], found.greys["ch2"])
        np.testing.assert_array_equal(found.rgb[:, :, 2], found.greys["ch1"])
        found = meteor.composite({68: strip_channel(68, {0: 200}), 69: strip_channel(69, {0: 10})})
        assert found is not None
        self.assertEqual((found.view, sorted(found.greys)), ("infrared", ["ch5", "ch6"]))
        np.testing.assert_array_equal(found.rgb[:, :, 1], 255 - found.greys["ch5"])       # the coldest brightest

    def test_lines_lost_and_the_latest_lines_kept(self) -> None:
        channels = {64: strip_channel(64, {0: 50, 2: 60}), 65: strip_channel(65, {0: 50, 2: 60}, whole=False)}
        found = meteor.composite(channels)
        assert found is not None
        self.assertEqual((found.lines, found.lost), (24, 24))      # the gap's strip and channel 2's packets missing
        self.assertIsNone(meteor.composite({64: msumr.Channel(64)}))
        with mock.patch.object(meteor.pngfile, "MAX_SIDE", 16):
            found = meteor.composite({64: strip_channel(64, {0: 10, 1: 20, 5: 30})})
        assert found is not None
        self.assertEqual((found.rgb.shape[0], found.first, found.last), (16, 4, 5))

    def test_each_strip_s_time_the_median_of_its_channels(self) -> None:
        channels = {apid: strip_channel(apid, {0: 50, 1: 60, 2: 70}) for apid in (64, 65, 66)}
        for apid, late in ((64, 0.0), (65, 0.5), (66, 9.0)):
            channels[apid].times = {0: 100.0 + late, 1: 101.2 + late}
        found = meteor.composite(channels)
        assert found is not None
        self.assertEqual(found.times, {0: 100.5, 1: 101.7})


class SpoolTest(unittest.TestCase):
    def test_writes_reads_back_and_stops_short(self) -> None:
        spool = meteor.Spool(RATE_HZ, 1.0)
        samples = (np.arange(10) * (1 + 1j)).astype(np.complex64)
        spool.write(samples)
        np.testing.assert_array_equal(spool.samples(), samples)
        self.assertEqual(os.listdir(spool.folder), [])      # unlinked: nothing stays behind
        with mock.patch.object(meteor, "MAX_PASS_S", 15 / RATE_HZ):
            spool.write(samples)
        self.assertEqual((spool.count, spool.short), (15, "it lasted longer than 20 minutes"))
        spool.close()
        spool = meteor.Spool(RATE_HZ, 1.0)
        with mock.patch.object(recordings, "MIN_FREE_BYTES", 2 ** 62):
            spool.write(samples)
        self.assertEqual((spool.count, spool.short), (0, "less than 2 GiB is free on its disk"))
        spool.close()
        spool.write(samples)        # once closed, nothing more
        self.assertEqual(len(spool.samples()), 0)

    def test_goes_on_once_its_folder_is_gone(self) -> None:
        # The cache emptied during a pass.
        folder = meteor.cache_folder() / "emptied"
        spool = meteor.Spool(RATE_HZ, 1.0, folder=folder)
        self.addCleanup(spool.close)
        samples = np.ones(10, np.complex64)
        spool.write(samples)
        shutil.rmtree(folder)
        spool.write(samples)
        self.assertEqual((spool.count, spool.short), (20, None))
        np.testing.assert_array_equal(spool.samples(), np.ones(20, np.complex64))

    def test_its_end_is_its_latest_samples(self) -> None:
        spool = meteor.Spool(RATE_HZ, 1000.0)
        self.addCleanup(spool.close)
        spool.write(np.ones(1500, np.complex64), 1000.0)
        spool.write(np.ones(1500, np.complex64))        # right after those before
        self.assertAlmostEqual(spool.ended_s, 1000.01)
        spool.write(np.ones(1500, np.complex64), 1180.0)        # its channel left, then came back
        self.assertAlmostEqual(spool.ended_s, 1180.0)
        self.assertAlmostEqual(spool.middle_s, 1090.0)
        self.assertAlmostEqual(spool.seconds, 0.03)

    def test_silence_stands_for_the_samples_lost(self) -> None:
        spool = meteor.Spool(RATE_HZ, 1000.0)
        self.addCleanup(spool.close)
        came = np.ones(4, np.complex64)
        # Before its first samples, none of the pass was lost; then a fraction of a sample waits for the next loss.
        for lost, silence in ((60 * RATE_HZ, 0), (3.4, 3), (0.0, 0), (3.3, 4), (0.4, 0), (0.0, 0), (0.4, 1)):
            count = spool.count
            spool.write(came, 1001.0, lost / RATE_HZ)
            with self.subTest(lost=lost):
                np.testing.assert_array_equal(spool.samples()[count:], [0] * silence + [1] * 4)
        self.assertEqual((spool.count, spool.silent, spool.ended_s), (36, 8, 1001.0))
        self.assertAlmostEqual(spool.seconds, 28 / RATE_HZ)     # what came alone
        # Hours: no more than the 80k mode's interleaver spans.
        spanned_s = ((lrpt.BRANCHES - 1) * lrpt.BRANCH_DELAY * lrpt.GROUP_BITS / lrpt.DATA_BITS
                     / (2 * lrpt.symbol_rate("80k")))
        self.assertTrue(spanned_s <= meteor.SILENCE_MAX_S < spanned_s + 1)
        with mock.patch.object(meteor, "SILENCE_MAX_S", 10 / RATE_HZ):
            spool.write(came, 9000.0, 7999.0)
        self.assertEqual((spool.count, spool.silent), (50, 18))
        with mock.patch.object(meteor, "MAX_PASS_S", 53 / RATE_HZ):
            spool.write(came, 9001.0, 5 / RATE_HZ)
        self.assertEqual((spool.count, spool.silent, spool.short), (53, 21, "it lasted longer than 20 minutes"))

    def test_its_folder_is_the_cache_s(self) -> None:
        self.assertEqual(meteor.cache_folder({"XDG_CACHE_HOME": "/c", "HOME": "/h"}), Path("/c/radiolack/meteor"))
        self.assertEqual(meteor.cache_folder({"XDG_CACHE_HOME": "rel", "HOME": "/h"}),
                         Path("/h/.cache/radiolack/meteor"))


class DecodePassTest(unittest.TestCase):
    @fast
    def test_a_pass_into_its_views(self) -> None:
        passing = modulator.Pass(seconds=6, level_db=8, offset_hz=-900, clock_ppm=-50, seed=2)
        spool = meteor.Spool(RATE_HZ, HIGHEST_S, "Meteor-M N2-4", DOWNLINK_HZ, 61.24)
        spool.write(passing.samples(0, passing.length()))
        shares: list[float] = []
        picture, message = meteor.decode_pass(spool, "auto", shares.append)
        spool.close()
        assert picture is not None
        self.assertEqual((picture.label, picture.view, sorted(picture.views)), ("N2-4", "colour", ["ch1", "ch2", "ch3"]))
        self.assertEqual(picture.fields["mode"], "72k")
        self.assertTrue(picture.fields["coded"])
        self.assertEqual(picture.fields["elevation_deg"], 61.2)
        self.assertGreaterEqual(picture.fields["lines"] - picture.fields["lines_lost"], 24)
        self.assertEqual(shares[0], 0.0)
        self.assertEqual(shares, sorted(shares))
        self.assertTrue(message["says"].startswith("Meteor-M N2-4, 72k, channels 1, 2, 3, "))

    @fast
    def test_a_pass_placed_north_up_with_its_lines(self) -> None:
        # The test modulator's packets say 10:00:00 from the pass's start: on a clock three hours ahead of
        # UTC, as a satellite's might be, the pass starts at 07:00:00 UTC, over the position at sea.
        start_s = HIGHEST_S - HIGHEST_S % 86_400 + 7 * 3600
        passing = modulator.Pass(seconds=6, level_db=12, seed=4)
        samples = passing.samples(0, passing.length())
        meridian = np.linspace(satellite_sky.POSITION[0] - 1, satellite_sky.POSITION[0] + 1, 201)
        lines = swath.MapLines(meridian, np.full(201, satellite_sky.POSITION[1]), np.array([0]))

        def decoded(elements, drawn: bool = True):
            spool = meteor.Spool(RATE_HZ, start_s, "Meteor-M N2-4", DOWNLINK_HZ, 61.24,
                                 number=satellite_sky.NUMBER, elements=elements)
            spool.write(samples)
            try:
                with mock.patch.object(swath, "map_lines", return_value=lines):
                    return meteor.decode_pass(spool, "72k", lines=drawn)
            finally:
                spool.close()

        picture, message = decoded(satellite_sky.overhead(start_s + 3))
        unplaced, said = decoded(None, drawn=False)
        assert picture is not None and unplaced is not None and picture.overlay is not None
        self.assertEqual((picture.fields["placed"], picture.fields["northbound"]), (True, True))
        self.assertNotIn("not placed", message["says"])
        # Going north, turned half a turn: every view, and the lines with them.
        np.testing.assert_array_equal(picture.pixels, unplaced.pixels[::-1, ::-1])
        np.testing.assert_array_equal(picture.views["ch2"], unplaced.views["ch2"][::-1, ::-1])
        self.assertEqual(picture.overlay.shape, picture.pixels.shape[:2])
        self.assertEqual(picture.overlay_rgb, meteor.LINES_RGB)
        # Its mesh, of the image as it stands, north up; none unplaced.
        assert picture.mesh is not None
        self.assertEqual((picture.mesh.rows[0], picture.mesh.rows[-1]), (0.0, picture.fields["lines"] - 1.0))
        self.assertGreater(picture.mesh.latitude[0, 10], picture.mesh.latitude[-1, 10])
        self.assertIsNone(unplaced.mesh)
        # The meridian through the position, under the track, near the middle column.
        rows, columns = np.nonzero(picture.overlay)
        self.assertGreater(len(rows), picture.fields["lines"] // 2)
        self.assertLess(abs(float(np.median(columns)) - (msumr.WIDTH - 1) / 2), 30)
        # Unplaced: as it came, without lines, saying why.
        self.assertEqual((unplaced.fields["placed"], unplaced.fields["unplaced"], unplaced.overlay,
                          unplaced.overlay_rgb), (False, "its satellite's orbital elements are not known", None, None))
        self.assertTrue(said["says"].endswith(", not placed: its satellite's orbital elements are not known"))
        self.assertNotIn("elements_days", picture.fields)

    def test_elements_far_from_the_pass_place_it_roughly_then_not_at_all(self) -> None:
        elements = satellite_sky.overhead(HIGHEST_S)
        strips = {strip: 43_200.0 + strip for strip in range(40)}
        linked = mock.Mock(corrected=99, failed=0)
        whole = {64: strip_channel(64, dict.fromkeys(strips, 100))}
        whole[64].times.update(strips)

        def decoded(days: float) -> tuple[dict, str]:
            start_s = HIGHEST_S - HIGHEST_S % 86_400 + 43_200 + days * 86_400
            spool = meteor.Spool(1000.0, start_s, "Meteor-M N2-4", DOWNLINK_HZ, number=satellite_sky.NUMBER,
                                 elements=dataclasses.replace(elements, epoch=datetime.datetime.fromtimestamp(
                                     start_s - days * 86_400, datetime.timezone.utc)))
            self.addCleanup(spool.close)
            spool.write(np.zeros(40_000, np.complex64))
            found = lrpt.Decoded("72k", False, linked, whole, 0, 1.0, 0)
            with mock.patch.object(lrpt, "decode", return_value=found):
                picture, message = meteor.decode_pass(spool, "72k")
            assert picture is not None
            return picture.fields, message["says"]

        fields, says = decoded(6.0)
        self.assertEqual((fields["placed"], fields.get("elements_days")), (True, None))
        for days in (14.0, -14.0):      # either way: a recording older than its elements too
            fields, says = decoded(days)
            self.assertEqual((fields["placed"], fields["elements_days"]), (True, 14))
            self.assertTrue(says.endswith(", placed roughly: orbital elements 14 days away"), says)
        fields, says = decoded(90.0)
        self.assertEqual((fields["placed"], fields["unplaced"], fields.get("elements_days")),
                         (False, "its orbital elements are 90 days away", None))
        self.assertTrue(says.endswith(", not placed: its orbital elements are 90 days away"), says)

    def test_a_pass_whose_channel_left_for_a_while_is_placed(self) -> None:
        # Its strips, one every 1.2 s, but for two minutes: the later ones lie beyond its samples' length.
        start_s, elements = HIGHEST_S - 200, satellite_sky.overhead(HIGHEST_S)
        spool = meteor.Spool(RATE_HZ, start_s, WEATHER.name, DOWNLINK_HZ, number=satellite_sky.NUMBER,
                             elements=elements)
        self.addCleanup(spool.close)
        for second in (*range(0, 120, 10), *range(240, 360, 10)):
            spool.write(np.zeros(1500, np.complex64), start_s + second)
        came = [strip for strip in range(300) if not 100 <= strip < 200]
        rows = np.zeros((1, 1), np.uint8)
        found = meteor.Views("colour", rows, {}, 2400, 800, [1], 0, 299,
                             {strip: (start_s + 1.2 * strip) % 86_400 for strip in came})
        placed, why = meteor.place(found, spool)
        self.assertIsNone(why)
        assert placed is not None
        self.assertEqual(placed.lines, 2400)
        # The last line under the satellite where it stood then.
        latitude, longitude = placed.ground(np.array([2399]), np.array([(msumr.WIDTH - 1) / 2]))
        under = orbits.propagator(elements).look(orbits.Observer(*satellite_sky.POSITION), start_s + 1.2 * 299 + 1.05)
        self.assertAlmostEqual(float(latitude[0]), under.latitude_deg, delta=0.05)
        self.assertAlmostEqual(float(longitude[0]), under.longitude_deg, delta=0.05)

    def test_packets_left_out_are_told(self) -> None:
        channels = {apid: strip_channel(apid, {0: 50, 1: 60}) for apid in (64, 65, 66)}
        spool = meteor.Spool(RATE_HZ, HIGHEST_S, "Meteor-M N9-9", DOWNLINK_HZ)
        self.addCleanup(spool.close)
        spool.write(np.zeros(round(meteor.MIN_PASS_S * RATE_HZ), np.complex64))
        for left_out, told in ((0, ""), (3, ", 3 packets left out")):
            decoded = lrpt.Decoded("72k", True, lrpt.Linked(), channels, 0, 1.0, left_out)
            with mock.patch.object(lrpt, "decode", return_value=decoded):
                picture, message = meteor.decode_pass(spool, "auto")
            assert picture is not None
            self.assertEqual(message["says"], f"Meteor-M N9-9, 72k, channels 1, 2, 3, 16 lines{told}, "
                                              "not placed: its satellite's orbital elements are not known")
            self.assertEqual((picture.fields["lines_lost"], picture.fields["complete"]), (0, not left_out))

    @fast
    def test_noise_gives_no_image_and_a_short_pass_nothing(self) -> None:
        spool = meteor.Spool(RATE_HZ, 1.0)
        spool.write(modulator.noise_samples(RATE_HZ, 0, round(6 * RATE_HZ), 3).astype(np.complex64))
        picture, message = meteor.decode_pass(spool, "72k")
        self.assertIsNone(picture)
        self.assertEqual(message["says"], "LRPT: no image, 0 frames corrected")
        short = meteor.Spool(RATE_HZ, 1.0, "Meteor-M N2-3")
        short.write(np.zeros(100, np.complex64))
        self.assertEqual(meteor.decode_pass(short, "auto")[1]["says"],
                         "Meteor-M N2-3: 0 s recorded, too short to decode")


def blocks(samples: np.ndarray, start_s: float, context, recorded: bool = False, size: int = 5000):
    for first in range(0, len(samples), size):
        yield Block(samples[first:first + size], RATE_HZ, DOWNLINK_HZ, start_s + first / RATE_HZ, None, context,
                    recorded)


class DecoderTest(unittest.TestCase):
    def outputs(self, decoder: meteor.MeteorDecoder, block: Block) -> Output | str:
        try:
            return decoder.process(block)
        except Waiting as waiting:
            return str(waiting)

    def test_what_it_says_while_it_waits(self) -> None:
        noise = modulator.noise_samples(RATE_HZ, 0, 5000, 1).astype(np.complex64)
        for context, why in ((None, "the satellites are not known yet"),
                             (Sky([], {}, satellite_sky.POSITION), "no satellite listed sends LRPT on 137.900 MHz"),
                             (sky(position=False), "it needs the antenna's position"),
                             (Sky([WEATHER], {}, satellite_sky.POSITION), "it needs the satellites' orbital elements"),
                             (Sky([WEATHER, OTHER], {OTHER.number: dataclasses.replace(
                                 satellite_sky.overhead(HIGHEST_S), number=OTHER.number)}, satellite_sky.POSITION),
                              "it needs Meteor-M N9-9's orbital elements")):
            decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
            with self.subTest(why=why):
                said = self.outputs(decoder, Block(noise, RATE_HZ, DOWNLINK_HZ, HIGHEST_S, None, context))
                self.assertIsInstance(said, str)
                self.assertTrue(str(said).startswith(why), said)
        # Its pass to come, by its rise in UTC.
        decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
        said = self.outputs(decoder, Block(noise, RATE_HZ, DOWNLINK_HZ, HIGHEST_S - 3600, None, sky()))
        self.assertRegex(said, r"^next pass: Meteor-M N9-9 at \d\d:\d\d UTC$")
        # Another downlink, another satellite's.
        decoder = meteor.MeteorDecoder(RATE_HZ, {**SETTINGS, "downlink": "137100000"})
        self.assertEqual(self.outputs(decoder, Block(noise, RATE_HZ, 137.1e6, HIGHEST_S, None, sky())),
                         "no satellite listed sends LRPT on 137.100 MHz")

    def test_it_tells_that_it_is_busy_no_longer_with_blocks_or_without(self) -> None:
        # Its image taken before the decoding's thread ended: the live fields say so once more, then nothing.
        noise = modulator.noise_samples(RATE_HZ, 0, 5000, 1).astype(np.complex64)
        context, before_s = sky(), HIGHEST_S - 3600
        for name, given in (
                ("blocks", lambda decoder: self.outputs(
                    decoder, Block(noise, RATE_HZ, DOWNLINK_HZ, before_s, None, context))),
                ("no block", lambda decoder: decoder.idle(before_s, context))):
            with self.subTest(name=name):
                decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
                decoder._decoding._thread = threading.current_thread()
                decoder._decoding._done.append((None, {"says": "a test"}))
                first = given(decoder)
                self.assertEqual([message["says"] for message in first.messages], ["a test"])
                self.assertIs(first.live.fields["busy"], True)
                decoder._decoding._thread = None
                self.assertIs(given(decoder).live.fields["busy"], False)
                self.assertNotIsInstance(given(decoder), Output)

    @fast
    def test_a_pass_recorded_from_its_rise_and_decoded_after_its_set(self) -> None:
        passing = modulator.Pass(seconds=6, level_db=8, offset_hz=1200, seed=4)
        decoder = meteor.MeteorDecoder(RATE_HZ, {**SETTINGS, "keep_iq": True})
        context = sky()
        said: list[Output] = []
        for block in blocks(passing.samples(0, passing.length()), HIGHEST_S, context):
            said.append(decoder.process(block))
        first = said[0]
        self.assertEqual(first.messages[0]["says"], "Meteor-M N9-9 rose: recording its pass")
        self.assertTrue(first.record)
        assert first.live is not None
        self.assertEqual(first.live.fields["state"], "recording")
        self.assertTrue(first.live.fields["locked"])
        self.assertGreater(first.live.fields["elevation_deg"], 80)
        # The set, far later: the pass is decoded in a thread of its own while blocks come.
        later = HIGHEST_S + 3 * 3600
        noise = modulator.noise_samples(RATE_HZ, 0, 5000, 2).astype(np.complex64)
        ended = decoder.process(Block(noise, RATE_HZ, DOWNLINK_HZ, later, None, context))
        self.assertIs(ended.record, False)
        self.assertEqual(ended.messages[0]["says"], "Meteor-M N9-9 set: 6 s recorded, decoding")
        pictures = []
        deadline = time.monotonic() + 120
        while not pictures and time.monotonic() < deadline:
            later += 1 / 30
            try:
                output = decoder.process(Block(noise, RATE_HZ, DOWNLINK_HZ, later, None, context))
            except Waiting:
                continue
            pictures += output.pictures
            if not output.pictures and output.live is not None:
                self.assertEqual(output.live.fields["state"], "decoding")
            time.sleep(0.05)
        [picture] = pictures
        self.assertEqual((picture.label, picture.view), ("N9-9", "colour"))
        self.assertGreater(picture.fields["elevation_deg"], 80)
        # Then it waits for the next pass.
        time.sleep(0.1)
        self.assertRegex(self.outputs(decoder, Block(noise, RATE_HZ, DOWNLINK_HZ, later + 10, None, context)),
                         r"^next pass: ")

    def test_samples_lost_cost_an_80k_pass_nothing_more(self) -> None:
        # Its interleaver and its markers' blocks 32 and 8 times shorter, and short chunks, for a short pass.
        for module, name, value in ((modulator, "BRANCH_BITS", 64), (lrpt, "BRANCH_DELAY", 36 * 64),
                                    (lrpt, "MARKER_BLOCK", 80 * 128), (lrpt_demod, "CHUNK_S", 0.3),
                                    (lrpt_demod, "WARMUP_S", 0.1)):
            self.enterContext(mock.patch.object(module, name, value))
        passing = modulator.Pass(seconds=2.4, level_db=10, mode="80k", offset_hz=1200, clock_ppm=20, seed=4)
        decoder, context = meteor.MeteorDecoder(RATE_HZ, SETTINGS), sky()
        self.addCleanup(decoder.cancel)
        for index, block in enumerate(blocks(passing.samples(0, passing.length()), HIGHEST_S, context, size=5021)):
            if index != 34:         # its queue dropped it: 33 ms, a fraction of a symbol among them
                decoder.process(dataclasses.replace(block, lost_s=5021 / RATE_HZ if index == 35 else 0.0))
        assert decoder._spool is not None
        decoded = lrpt.decode(decoder._spool.samples(), RATE_HZ, "80k", True)
        self.assertGreaterEqual(decoded.linked.corrected, modulator.frames_carried(passing) - 2)

    def test_a_pass_whose_channel_left_ends_at_its_set_and_gives_its_image(self) -> None:
        # A scheduled pass's set gives the receiver back: from then on the core calls ``idle`` alone.
        release = threading.Event()
        decoded: list[tuple[str | None, float, float]] = []

        def decode(spool, rate, tell, lines):
            tell(0.5)
            release.wait(10)
            decoded.append((spool.satellite, spool.started_s, spool.seconds))
            return Picture("1", spool.started_s, "N9-9", np.zeros((8, 4, 3), np.uint8), 8), {"says": "decoded"}

        self.enterContext(mock.patch.object(meteor, "decode_pass", decode))
        self.addCleanup(release.set)
        decoder = meteor.MeteorDecoder(RATE_HZ, {**SETTINGS, "keep_iq": True})
        context = sky()
        self.assertIsNone(decoder.idle(HIGHEST_S, context))     # no pass begins without its channel
        for block in blocks(np.zeros(round(RATE_HZ), np.complex64), HIGHEST_S, context):
            decoder.process(block)
        # Gone before the set: the pass stays open, for the channel may come back; no signal is shown meanwhile.
        away = decoder.idle(HIGHEST_S + 60, context)
        assert away is not None and away.live is not None
        self.assertEqual((away.messages, away.record), ([], None))
        self.assertEqual((away.live.fields["state"], away.live.fields["recorded_s"]), ("recording", 1.0))
        self.assertNotIn("locked", away.live.fields)
        # At the set, it is decoded as it would be with its channel.
        ended = decoder.idle(HIGHEST_S + 3 * 3600, context)
        assert ended is not None
        self.assertIs(ended.record, False)
        self.assertEqual([message["says"] for message in ended.messages], ["Meteor-M N9-9 set: 1 s recorded, decoding"])
        deadline = time.monotonic() + 10
        while decoder._decoding.progress != 0.5 and time.monotonic() < deadline:
            time.sleep(0.005)
        waiting = decoder.idle(HIGHEST_S + 3 * 3600 + 1, context)
        assert waiting is not None and waiting.live is not None
        self.assertEqual(waiting.live.fields["decoding"], {"satellite": "Meteor-M N9-9", "progress": 0.5})
        release.set()
        given = None
        while time.monotonic() < deadline:
            given = decoder.idle(HIGHEST_S + 3 * 3600 + 2, context)
            if given is None or given.pictures:
                break
            time.sleep(0.005)
        assert given is not None and given.live is not None
        self.assertEqual(([picture.label for picture in given.pictures], given.messages), (["N9-9"], [{"says": "decoded"}]))
        self.assertNotIn("decoding", given.live.fields)         # nothing left to show but the next pass
        self.assertIsNotNone(given.live.fields["next"])
        self.assertEqual(decoded, [("Meteor-M N9-9", HIGHEST_S, 1.0)])
        while decoder._decoding.busy and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertIsNone(decoder.idle(HIGHEST_S + 3 * 3600 + 3, context))
        # The same satellite's next pass starts its own.
        later = HIGHEST_S + 5 * 3600
        following = Sky([WEATHER], {satellite_sky.NUMBER: satellite_sky.overhead(later)}, satellite_sky.POSITION)
        rose = decoder.process(Block(np.zeros(5000, np.complex64), RATE_HZ, DOWNLINK_HZ, later, None, following))
        self.assertEqual(([message["says"] for message in rose.messages], rose.record),
                         (["Meteor-M N9-9 rose: recording its pass"], True))
        assert decoder._spool is not None
        self.assertEqual((decoder._spool.started_s, decoder._spool.count), (later, 5000))
        decoder.cancel()

    def test_the_first_to_rise_keeps_its_pass(self) -> None:
        # The second rises three minutes later, on the same Downlink, and is higher from halfway on.
        self.enterContext(mock.patch.object(meteor, "decode_pass", lambda *_: (None, {"says": "decoded"})))
        context, silence = both(HIGHEST_S + 180), np.zeros(5000, np.complex64)
        decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
        said = []
        for second in range(-300, 600, 10):
            output = self.outputs(decoder, Block(silence, RATE_HZ, DOWNLINK_HZ, HIGHEST_S + second, None, context))
            if isinstance(output, Output):
                said += [(second, message["says"].split(":")[0]) for message in output.messages
                         if "decoded" not in message["says"]]
            if second == 200:
                assert decoder._up is not None and decoder._spool is not None
                self.assertLess(decoder._up[1], 30)     # low by then, the second overhead
                self.assertEqual((decoder._up[2], decoder._spool.number), (WEATHER.number, WEATHER.number))
        self.assertEqual([what for _, what in said], [
            "Meteor-M N9-9 rose", "Meteor-M N9-9 set", "Meteor-M N9-8 rose", "Meteor-M N9-8 set"])
        self.assertGreater(said[1][0], satellite_sky.SETS_AFTER_S - 10)
        decoder.cancel()

    def test_the_pass_that_holds_the_receiver_is_recorded_alone(self) -> None:
        # The first satellite is high already, recorded from the span, when the second's pass takes the receiver.
        self.enterContext(mock.patch.object(meteor, "decode_pass", lambda *_: (None, {"says": "decoded"})))
        shared, silence = both(HIGHEST_S + 180), np.zeros(5000, np.complex64)
        assert shared.observer is not None
        [each] = [each for each in orbits.propagator(shared.elements[SECOND.number]).passes(
            shared.observer, HIGHEST_S - 400, 0.3, 0.0) if each.rise_s is not None]
        assert each.rise_s is not None and each.set_s is not None
        held = shared.holding(SECOND.number)
        # Whether the receiver takes a moment to come, and whether the pass gives it back before its set is seen.
        for idle, last in ((False, held), (True, shared)):
            with self.subTest(idle=idle):
                decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
                said = []
                for context, time_s in ((shared, each.rise_s - 20), (held, each.rise_s - 10), (held, each.rise_s - 5),
                                        (held, each.rise_s + 2), (held, each.set_s - 5), (last, each.set_s + 5)):
                    if idle and time_s == each.rise_s - 10:
                        output = decoder.idle(time_s, context)
                    else:
                        output = self.outputs(decoder, Block(silence, RATE_HZ, DOWNLINK_HZ, time_s, None, context))
                    if isinstance(output, Output):
                        said += [message["says"].split(":")[0] for message in output.messages
                                 if message["says"] != "decoded"]
                self.assertEqual(said, ["Meteor-M N9-9 rose", "Meteor-M N9-9's pass ends", "Meteor-M N9-8 rose",
                                        "Meteor-M N9-8 set"])
                decoder.cancel()

    def test_a_pass_goes_on_to_its_set_while_another_kind_of_satellite_s_holds_the_receiver(self) -> None:
        self.enterContext(mock.patch.object(meteor, "decode_pass", lambda *_: (None, {"says": "decoded"})))
        context, silence = sky().holding(OTHER.number), np.zeros(5000, np.complex64)
        decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
        decoder.process(Block(silence, RATE_HZ, DOWNLINK_HZ, HIGHEST_S, None, context))
        ended = decoder.process(Block(silence, RATE_HZ, DOWNLINK_HZ, HIGHEST_S + satellite_sky.SETS_AFTER_S + 5, None,
                                      context))
        self.assertRegex(ended.messages[0]["says"], "^Meteor-M N9-9 set: ")
        decoder.cancel()

    def test_a_decoder_that_begins_during_a_pass_records_the_one_that_holds_the_receiver(self) -> None:
        # The first satellite is the higher at first, then the second; without a pass, or with that of a satellite that
        # sends no LRPT there, the higher is recorded.
        shared = both(HIGHEST_S + 180)
        for number, names in ((SECOND.number, ("Meteor-M N9-8", "Meteor-M N9-8")),
                              (WEATHER.number, ("Meteor-M N9-9", "Meteor-M N9-9")),
                              (OTHER.number, ("Meteor-M N9-9", "Meteor-M N9-8"))):
            for after_s, name in zip((0.0, 200.0), names):
                with self.subTest(number=number, after_s=after_s):
                    decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
                    rose = decoder.process(Block(np.zeros(5000, np.complex64), RATE_HZ, DOWNLINK_HZ,
                                                 HIGHEST_S + after_s, None, shared.holding(number)))
                    self.assertEqual(rose.messages[0]["satellite"], name)
                    decoder.cancel()

    def test_a_satellite_that_sgp4_cannot_place_leaves_the_others(self) -> None:
        silence = np.zeros(5000, np.complex64)
        sound = Sky([SECOND, WEATHER], {SECOND.number: fallen(), WEATHER.number: satellite_sky.overhead(HIGHEST_S)},
                    satellite_sky.POSITION)
        decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
        rose = decoder.process(Block(silence, RATE_HZ, DOWNLINK_HZ, HIGHEST_S, None, sound))
        self.assertEqual(rose.messages[0]["says"], "Meteor-M N9-9 rose: recording its pass")
        decoder.cancel()
        spool = meteor.Spool(RATE_HZ, HIGHEST_S)
        self.addCleanup(spool.close)
        decoder._identify(spool)
        self.assertEqual(spool.satellite, "Meteor-M N9-9")
        # Alone, it says so rather than wait for a pass.
        alone = Sky([SECOND], {SECOND.number: fallen()}, satellite_sky.POSITION)
        decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
        self.assertEqual(self.outputs(decoder, Block(silence, RATE_HZ, DOWNLINK_HZ, HIGHEST_S, None, alone)),
                         f"SGP4 cannot propagate satellite {SECOND.number} to that time")

    def test_a_clock_set_back_is_followed_at_once(self) -> None:
        silence, context = np.zeros(5000, np.complex64), sky()
        decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
        ahead = self.outputs(decoder, Block(silence, RATE_HZ, DOWNLINK_HZ, HIGHEST_S + 3600, None, context))
        self.assertRegex(ahead, "^next pass: ")
        # Before the pass: its rise is the next one again.
        back = self.outputs(decoder, Block(silence, RATE_HZ, DOWNLINK_HZ, HIGHEST_S - 1200, None, context))
        self.assertRegex(back, "^next pass: ")
        self.assertNotEqual(back, ahead)
        self.outputs(decoder, Block(silence, RATE_HZ, DOWNLINK_HZ, HIGHEST_S + 3600, None, context))
        rose = self.outputs(decoder, Block(silence, RATE_HZ, DOWNLINK_HZ, HIGHEST_S, None, context))
        assert isinstance(rose, Output)
        self.assertEqual(rose.messages[0]["says"], "Meteor-M N9-9 rose: recording its pass")
        decoder.cancel()

    def test_the_next_rise_follows_the_satellites_at_once(self) -> None:
        silence, before_s = np.zeros(5000, np.complex64), HIGHEST_S - 3600
        decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
        self.assertRegex(self.outputs(decoder, Block(silence, RATE_HZ, DOWNLINK_HZ, before_s, None, sky())),
                         "^next pass: Meteor-M N9-9 at ")
        # Its elements replaced by another satellite's a moment later: no longer the pass first found.
        other = Sky([SECOND], {SECOND.number: dataclasses.replace(satellite_sky.overhead(HIGHEST_S + 1800),
                                                                  number=SECOND.number)}, satellite_sky.POSITION)
        self.assertRegex(self.outputs(decoder, Block(silence, RATE_HZ, DOWNLINK_HZ, before_s + 1, None, other)),
                         "^next pass: Meteor-M N9-8 at ")

    def test_what_is_no_number_counts_as_silence(self) -> None:
        samples = modulator.Pass(seconds=0.1, level_db=10, seed=3).samples(0, 5000).astype(np.complex64)
        damaged = samples.copy()
        damaged[100:105] = complex(np.nan, 0), complex(0, np.inf), complex(-np.inf, np.nan), 1e30, complex(3e38, 3e38)
        silent = samples.copy()
        silent[100:105] = 0
        for recorded in (False, True):
            with self.subTest(recorded=recorded):
                decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
                output = decoder.process(Block(damaged, RATE_HZ, DOWNLINK_HZ, HIGHEST_S, None, sky(), recorded))
                assert output.live is not None and decoder._spool is not None
                json.dumps(output.live.fields, allow_nan=False)     # as the core checks it
                self.assertEqual(output.live.fields["line_db"], lrpt_demod.line_db(silent, RATE_HZ))
                np.testing.assert_array_equal(decoder._spool.samples(), silent)
                decoder.cancel()
        self.assertTrue(np.isnan(damaged[100]))         # the receiver's samples left as they are

    def test_its_channel_is_kept_while_its_box_is_ticked(self) -> None:
        self.enterContext(mock.patch.object(meteor, "decode_pass", lambda *_: (None, {"says": "decoded"})))
        silence, context, now_s = np.zeros(5000, np.complex64), sky(), HIGHEST_S
        kept, left = {**SETTINGS, "keep_iq": True}, {**SETTINGS, "keep_iq": False}
        asked = []
        decoder = meteor.MeteorDecoder(RATE_HZ, left)
        # Ticked during the pass, unticked, then ticked again: each new setting makes a new decoder.
        for settings in (left, kept, kept, left, left, kept):
            following = meteor.MeteorDecoder(RATE_HZ, settings)
            decoder.finish()
            following.carry(decoder)
            decoder = following
            for _ in range(2):
                now_s += 1
                asked.append(decoder.process(Block(silence, RATE_HZ, DOWNLINK_HZ, now_s, None, context)).record)
        self.assertEqual(asked, [None, None, True, None, None, None, False, None, None, None, True, None])
        # Another Downlink, where another satellite is up: that pass has a recording of its own.
        beside = checked_satellite({
            **satellite_sky.weather_entry(), "number": SECOND.number, "name": "Meteor-M N9-8",
            "frequencies": [{"frequency_hz": 137_100_000, "direction": "downlink", "mode": "OQPSK", "use": "lrpt"}]})
        elements = satellite_sky.overhead(HIGHEST_S)
        context = Sky([WEATHER, beside], {
            WEATHER.number: elements, beside.number: dataclasses.replace(elements, number=beside.number)},
            satellite_sky.POSITION)
        following = meteor.MeteorDecoder(RATE_HZ, {**kept, "downlink": "137100000"})
        decoder.finish()
        following.carry(decoder)
        asked = []
        for _ in range(3):
            now_s += 1
            asked.append(following.process(Block(silence, RATE_HZ, 137_100_000.0, now_s, None, context)).record)
        self.assertEqual(asked, [False, True, None])
        # Back to the first, its channel out of the span: the recording ends though no block comes.
        away = meteor.MeteorDecoder(RATE_HZ, kept)
        following.finish()
        away.carry(following)
        ended = away.idle(now_s + 1, context)
        assert ended is not None
        self.assertIs(ended.record, False)
        self.assertRegex(ended.messages[0]["says"], "^Meteor-M N9-8's pass ends: 0 s recorded, decoding$")
        away.cancel()

    def test_a_later_pass_never_joins_one_left_open(self) -> None:
        # As on a computer that slept from one pass of a satellite to its next.
        self.enterContext(mock.patch.object(meteor, "decode_pass", lambda *_: (None, {"says": "decoded"})))
        decoder = meteor.MeteorDecoder(RATE_HZ, {**SETTINGS, "keep_iq": True})
        silence = np.zeros(5000, np.complex64)
        decoder.process(Block(silence, RATE_HZ, DOWNLINK_HZ, HIGHEST_S, None, sky()))
        later = HIGHEST_S + 6000
        following = Sky([WEATHER], {satellite_sky.NUMBER: satellite_sky.overhead(later)}, satellite_sky.POSITION)
        ended = decoder.process(Block(silence, RATE_HZ, DOWNLINK_HZ, later, None, following))
        self.assertEqual((ended.messages[0]["says"], ended.record), ("Meteor-M N9-9 set: 0 s recorded, decoding", False))
        rose = decoder.process(Block(silence, RATE_HZ, DOWNLINK_HZ, later + 1, None, following))
        self.assertEqual((rose.messages[0]["says"], rose.record), ("Meteor-M N9-9 rose: recording its pass", True))
        assert decoder._spool is not None
        self.assertEqual(decoder._spool.started_s, later + 1)
        decoder.cancel()

    @fast
    def test_a_recording_decoded_once_read_whole(self) -> None:
        passing = modulator.Pass(seconds=6, level_db=8, seed=5)
        decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
        for block in blocks(passing.samples(0, passing.length()), 1000.0, None, recorded=True):
            output = decoder.process(block)
            assert output.live is not None
            self.assertEqual(output.live.fields["state"], "reading")
        self.assertEqual(output.live.fields["recorded_s"], 6.0)
        finished = decoder.finish()
        [picture] = finished.pictures
        self.assertEqual((picture.label, picture.started_s), ("LRPT", 1000.0))
        self.assertEqual(len(finished.messages), 1)

    @fast
    def test_a_recording_longer_than_what_is_kept_says_so(self) -> None:
        passing = modulator.Pass(seconds=7, level_db=8, seed=5)
        decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
        with mock.patch.object(meteor, "MAX_PASS_S", 6.0):
            said = [decoder.process(block).live.fields["short"]
                    for block in blocks(passing.samples(0, passing.length()), 1000.0, None, recorded=True)]
        self.assertIsNone(said[0])
        self.assertEqual(said[-1], meteor.TOO_LONG)
        finished = decoder.finish()
        [picture], [message] = finished.pictures, finished.messages
        self.assertEqual((picture.fields["recorded_s"], picture.fields["short"]), (6.0, meteor.TOO_LONG))
        self.assertTrue(message["says"].endswith(", stopped short: it lasted longer than 20 minutes"), message["says"])

    @fast
    def test_a_recording_s_satellite_found_by_the_sky(self) -> None:
        # The modulator's packets say 10:00:00: a recording at 18:00:00 UTC agrees with them, whole hours apart.
        start_s = HIGHEST_S - HIGHEST_S % 86_400 + 18 * 3600
        elements = satellite_sky.overhead(start_s + 3)
        context = Sky([WEATHER], {satellite_sky.NUMBER: elements}, satellite_sky.POSITION)
        samples = modulator.Pass(seconds=6, level_db=12, seed=5).samples(0, round(6 * RATE_HZ))
        decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
        for block in blocks(samples, start_s, context, recorded=True):
            decoder.process(block)
        [picture] = decoder.finish().pictures
        self.assertEqual((picture.label, picture.fields["satellite"], picture.fields["placed"]),
                         ("N9-9", "Meteor-M N9-9", True))
        # Recorded from long before the pass, its satellite is sought where the signal shows, not at the middle.
        decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
        decoder._sky = context
        spool = meteor.Spool(RATE_HZ, start_s - 1800)
        self.addCleanup(spool.close)
        quiet = modulator.noise_samples(RATE_HZ, 0, round(6 * RATE_HZ), 3).astype(np.complex64)
        spool.write(quiet, start_s - 1794)
        spool.write(samples, start_s + 6)       # the channel left for half an hour meanwhile
        self.assertAlmostEqual(spool.time_of(round(6 * RATE_HZ)), start_s, delta=0.01)
        with mock.patch.object(lrpt, "DETECT_S", 4.0):
            decoder._identify(spool)
        self.assertEqual(spool.satellite, "Meteor-M N9-9")
        # Half an hour later the satellite is down: nobody's pass.
        decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
        for block in blocks(samples, start_s + 1800, context, recorded=True):
            decoder.process(block)
        [picture] = decoder.finish().pictures
        self.assertEqual((picture.label, picture.fields["unplaced"]), ("LRPT", "its satellite is not known"))
        # Its satellite known, yet its lines' times half an hour away from its recording's.
        spool = meteor.Spool(RATE_HZ, start_s + 1800, "Meteor-M N9-9", DOWNLINK_HZ, number=satellite_sky.NUMBER,
                             elements=elements)
        spool.write(samples)
        picture, _ = meteor.decode_pass(spool, "72k")
        spool.close()
        assert picture is not None
        self.assertEqual(picture.fields["unplaced"], "its lines' times disagree with its recording's")

    def test_a_pass_carried_to_the_next_decoder_and_cancelled(self) -> None:
        passing = modulator.Pass(seconds=1, level_db=8, seed=6)
        context = sky()
        decoder = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
        for block in blocks(passing.samples(0, passing.length()), HIGHEST_S, context):
            decoder.process(block)
        self.assertEqual(decoder.finish().pictures, [])         # its pass goes on in the next one
        following = meteor.MeteorDecoder(RATE_HZ, {**SETTINGS, "rate": "auto"})
        following.carry(decoder)
        spool = following._spool
        assert spool is not None
        self.assertEqual(spool.seconds, 1.0)
        # Another downlink: the pass is decoded as it stands, then everything stops with the plugin.
        other = meteor.MeteorDecoder(RATE_HZ, {**SETTINGS, "downlink": "137100000"})
        with mock.patch.object(meteor.Decoding, "add") as add:
            other.carry(following)
        self.assertIs(add.call_args.args[0].spool, spool)
        # Its journal says so before the next one waits for a pass of its own.
        output = other.process(Block(np.zeros(5000, np.complex64), RATE_HZ, 137_100_000.0, HIGHEST_S + 1, None, context))
        self.assertEqual([(message["says"], message["recorded_s"]) for message in output.messages],
                         [("Meteor-M N9-9's pass ends: 1 s recorded, decoding", 1.0)])
        self.assertEqual(self.outputs(other, Block(np.zeros(5000, np.complex64), RATE_HZ, 137_100_000.0,
                                                   HIGHEST_S + 2, None, context)),
                         "no satellite listed sends LRPT on 137.100 MHz")
        other.cancel()
        decoding = meteor.Decoding()
        decoding.cancel()
        late = meteor.Spool(RATE_HZ, 1.0)
        decoding.add(meteor.Job(late, "auto"))
        self.assertFalse(decoding.busy)
        self.assertEqual(len(late.samples()), 0)        # closed at once
        spool.close()

    def test_a_decode_that_goes_wrong_is_told_and_the_next_ones_go_on(self) -> None:
        errors = [MemoryError("Unable to allocate 3.1 GiB"), OSError(errno.EIO, "Input/output error", "/its/file"),
                  IndexError("index -1 is out of bounds"), None]

        def decode(spool, rate, tell, lines):
            error = errors[int(spool.started_s)]
            if error is not None:
                raise error
            return None, {"says": "decoded"}

        self.enterContext(mock.patch.object(meteor, "decode_pass", decode))
        decoding = meteor.Decoding()
        spools = [meteor.Spool(RATE_HZ, float(index), "Meteor-M N9-9", DOWNLINK_HZ) for index in range(len(errors))]
        for spool in spools:
            spool.write(np.ones(1500, np.complex64))
        with captured_log() as logged:
            for spool in spools:
                decoding.add(meteor.Job(spool, "auto"))
            done, deadline = [], time.monotonic() + 10
            while len(done) < len(errors) and time.monotonic() < deadline:
                done += decoding.take()
                time.sleep(0.005)
            while decoding.busy and time.monotonic() < deadline:
                time.sleep(0.005)
            recorded = meteor.MeteorDecoder(RATE_HZ, SETTINGS)
            recorded.process(Block(np.ones(1500, np.complex64), RATE_HZ, DOWNLINK_HZ, 1.0, None, None, True))
            finished = recorded.finish()
        why = ["not enough memory", "Input/output error", "IndexError"]
        self.assertEqual([message["says"] for _, message in done],
                         [*(f"Meteor-M N9-9: could not be decoded ({each})" for each in why), "decoded"])
        self.assertEqual({key: done[0][1][key] for key in ("satellite", "frequency_hz", "recorded_s")},
                         {"satellite": "Meteor-M N9-9", "frequency_hz": DOWNLINK_HZ, "recorded_s": 0.0})
        self.assertEqual([picture for picture, _ in done], [None] * 4)
        self.assertFalse(decoding.busy)
        self.assertIsNone(decoding.current)
        self.assertEqual([len(spool.samples()) for spool in spools], [0] * 4)       # their files let go
        # A recording's too: the plugin ends as it reads any other.
        self.assertEqual([message["says"] for message in finished.messages],
                         ["LRPT: could not be decoded (Input/output error)"])
        # The output tells all, a problem report nothing.
        self.assertEqual(logged.left_out, ["a Meteor-M pass could not be decoded"] * 4)
        self.assertEqual(logged.reported, [])

    def test_a_decode_under_way_stops_with_the_plugin(self) -> None:
        decoding = meteor.Decoding()
        started, release = threading.Event(), threading.Event()

        def slow(spool, rate, tell, lines):
            started.set()
            release.wait(10)
            tell(0.5)       # raises once cancelled
            return None, {"says": "never"}

        spool = meteor.Spool(RATE_HZ, 1.0)
        with mock.patch.object(meteor, "decode_pass", slow):
            decoding.add(meteor.Job(spool, "auto"))
            self.assertTrue(started.wait(10))
            decoding.cancel()
            release.set()
            deadline = time.monotonic() + 10
            while decoding.busy and time.monotonic() < deadline:
                time.sleep(0.01)
        self.assertFalse(decoding.busy)
        self.assertEqual(decoding.take(), [])


    def test_one_decode_at_a_time(self) -> None:
        # A plugin started again while its last decode ends: the next one waits for it, or for its own stop.
        first, second, third = meteor.Decoding(), meteor.Decoding(), meteor.Decoding()
        started, release, under_way, most = threading.Event(), threading.Event(), [], []

        def slow(spool, rate, tell, lines):
            under_way.append(rate)
            most.append(len(under_way))
            started.set()
            release.wait(10)
            under_way.remove(rate)
            return None, {"says": rate}

        def until(done) -> None:
            deadline = time.monotonic() + 10
            while not done() and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(done())

        self.addCleanup(release.set)
        with mock.patch.object(meteor, "decode_pass", slow), mock.patch.object(meteor, "DECODES_WAIT_S", 0.01):
            first.add(meteor.Job(meteor.Spool(RATE_HZ, 1.0), "first"))
            self.assertTrue(started.wait(10))
            for decoding, rate in ((second, "second"), (third, "third")):
                decoding.add(meteor.Job(meteor.Spool(RATE_HZ, 1.0), rate))
            third.cancel()
            until(lambda: not third.busy)           # though the first one still goes on
            self.assertEqual((under_way, second.busy), (["first"], True))
            release.set()
            until(lambda: second.current is None and first.current is None)
        self.assertEqual([[message["says"] for _, message in each.take()] for each in (first, second, third)],
                         [["first"], ["second"], []])
        self.assertEqual(most, [1, 1])


class DeclarationTest(unittest.TestCase):
    def test_its_channel_and_its_reservation(self) -> None:
        channel = meteor.PLUGIN.channel(SETTINGS)
        self.assertEqual((channel.frequency_hz, channel.width_hz, channel.rate_hz), (DOWNLINK_HZ, 140e3, 150e3))
        reserved = meteor.PLUGIN.reserve({**SETTINGS, "downlink": "137100000"})
        self.assertEqual(reserved.centre_hz, 137_356_000.0)
        self.assertEqual(reserved.rates_hz[0], 1_024_000.0)
        # Its channel's far edge within the narrowest span, its DC and image clear of it.
        self.assertLess(meteor.RESERVED_OFFSET_HZ + 70e3, 1_024_000 / 2 * 0.7)
        self.assertGreater(meteor.RESERVED_OFFSET_HZ - 70e3, 0)
        self.assertEqual((meteor.PLUGIN.images, meteor.PLUGIN.save_images), (20, "save_all"))
        self.assertEqual({setting.key: setting.default for setting in meteor.PLUGIN.settings},
                         {"downlink": "137900000", "rate": "auto", "save_all": True, "keep_iq": False, "lines": True})
        self.assertEqual(meteor.PLUGIN.transmit, ())


if __name__ == "__main__":
    unittest.main()
