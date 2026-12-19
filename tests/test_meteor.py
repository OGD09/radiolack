"""Meteor-M's plugin (docs/design/plugins.md, Meteor-M, pull request 4a):
its views of a pass, its channel written while a fictitious satellite
passes over a fictitious position at sea, decoded after the set in a
thread of its own, a recording decoded once read whole, and what it says
while it waits. The passes come from the LRPT test modulator
(tests/lrpt_modulator.py), the satellite's elements from
tests/satellite_sky.py."""

from __future__ import annotations

import dataclasses
import os
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from radiolack import recordings
from radiolack.plugins import lrpt_demod, meteor, msumr
from radiolack.plugins.core import Block, Output, Waiting
from radiolack.satellites import checked_satellite
from radiolack.sky import Sky
from tests import lrpt_modulator as modulator
from tests import satellite_sky

RATE_HZ = modulator.CHANNEL_RATE_HZ
DOWNLINK_HZ = 137_900_000.0
WEATHER = checked_satellite({**satellite_sky.weather_entry(), "name": "Meteor-M N9-9"})
OTHER = checked_satellite({**satellite_sky.satellite_entry(), "number": satellite_sky.NUMBER + 1})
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
        view, rgb, views, lines, lost, numbers = meteor.composite(channels)
        self.assertEqual((view, rgb.shape, lines, lost, numbers), ("colour", (16, msumr.WIDTH, 3), 16, 0, [1, 2, 3]))
        self.assertEqual(sorted(views), ["ch1", "ch2", "ch3"])
        # Red from channel 3, green from 2, blue from 1, each its own stretch.
        for colour, name in enumerate(("ch3", "ch2", "ch1")):
            np.testing.assert_array_equal(rgb[:, :, colour], views[name])
        self.assertEqual((int(views["ch1"][8, 100]), int(views["ch1"][0, 100]), int(views["ch1"][0, 0])), (255, 212, 0))

    def test_two_two_one_without_channel_3_and_infrared_by_night(self) -> None:
        view, rgb, views, *_ = meteor.composite({64: strip_channel(64, {0: 40}), 65: strip_channel(65, {0: 90})})
        self.assertEqual(view, "colour")
        np.testing.assert_array_equal(rgb[:, :, 0], views["ch2"])
        np.testing.assert_array_equal(rgb[:, :, 2], views["ch1"])
        view, rgb, views, *_ = meteor.composite({68: strip_channel(68, {0: 200}), 69: strip_channel(69, {0: 10})})
        self.assertEqual((view, sorted(views)), ("infrared", ["ch5", "ch6"]))
        np.testing.assert_array_equal(rgb[:, :, 1], 255 - views["ch5"])       # the coldest brightest

    def test_lines_lost_and_the_latest_lines_kept(self) -> None:
        channels = {64: strip_channel(64, {0: 50, 2: 60}), 65: strip_channel(65, {0: 50, 2: 60}, whole=False)}
        *_, lines, lost, _ = meteor.composite(channels)
        self.assertEqual((lines, lost), (24, 24))      # the gap's strip and channel 2's packets missing
        self.assertIsNone(meteor.composite({64: msumr.Channel(64)}))
        with mock.patch.object(meteor.pngfile, "MAX_SIDE", 16):
            view, rgb, *_ = meteor.composite({64: strip_channel(64, {0: 10, 1: 20, 5: 30})})
        self.assertEqual(rgb.shape[0], 16)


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

    def test_its_folder_is_the_cache_s(self) -> None:
        self.assertEqual(meteor.cache_folder({"XDG_CACHE_HOME": "/c", "HOME": "/h"}), Path("/c/radiolack/meteor"))
        self.assertEqual(meteor.cache_folder({"XDG_CACHE_HOME": "rel", "HOME": "/h"}),
                         Path("/h/.cache/radiolack/meteor"))


class LockTest(unittest.TestCase):
    def test_the_line_tells_a_signal_from_noise(self) -> None:
        for seed in range(4):
            passing = modulator.Pass(seconds=0.1, level_db=4, offset_hz=1500, seed=seed)
            self.assertGreaterEqual(meteor.line_db(passing.samples(0, meteor.LINE_SAMPLES)), meteor.LOCK_DB)
            noise = modulator.noise_samples(RATE_HZ, 0, meteor.LINE_SAMPLES, seed)
            self.assertLess(meteor.line_db(noise), meteor.LOCK_DB)
        self.assertEqual(meteor.line_db(np.zeros(meteor.LINE_SAMPLES, np.complex64)), 0.0)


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
        other.cancel()
        decoding = meteor.Decoding()
        decoding.cancel()
        late = meteor.Spool(RATE_HZ, 1.0)
        decoding.add(meteor.Job(late, "auto"))
        self.assertFalse(decoding.busy)
        self.assertEqual(len(late.samples()), 0)        # closed at once
        spool.close()

    def test_a_decode_under_way_stops_with_the_plugin(self) -> None:
        decoding = meteor.Decoding()
        started, release = threading.Event(), threading.Event()

        def slow(spool, rate, tell):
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
                         {"downlink": "137900000", "rate": "auto", "save_all": True, "keep_iq": False})
        self.assertEqual(meteor.PLUGIN.transmit, ())


if __name__ == "__main__":
    unittest.main()
