"""The VFO's DRM mode (docs/design/later-milestones.md, section 6, pull
request 5): the resampler, the pacer, the decoder's thread on the test
transmitter's signal, and the demodulator in DRM. The decoding tests need
a C compiler, as tests/test_drm.py does, and libfaad2 for the audio."""

from __future__ import annotations

import functools
import os
import time
import unittest
from unittest import mock

import numpy as np

from radiolack import drmlib
from radiolack.demod import (DRM_BANDWIDTH_HZ, MODES, DemodSettings, Demodulator, bandwidth_range_hz,
                             channel_taps)
from radiolack.drm import mode
from radiolack.drm.tables import FS
from tests import drm_modulator as modulator
from tests.test_drm import COMPILER, library_path
from tests.test_drm_audio import FAAD_MISSING

BLOCK = 1600        # samples of the channel per block, as the radio gives at 2.4 MS/s


def missing() -> drmlib.Component:
    raise drmlib.Unavailable("DRM needs the radiolack-drm package, which is not installed")


def signal(superframes: int, message: str = "Test text", robustness: str = "B", occupancy: int = 3) -> np.ndarray:
    """The test transmitter's DRM with silent AAC, mono at 24 kHz, and a
    text message, through a little noise, its one stream as long as the
    multiplex frame holds."""
    pieces = modulator.text_pieces(message)
    count = iter(range(10 ** 6))
    length = modulator.msc_code(64, 0, 1, 0, modulator.frame_map(robustness, occupancy).n_mux).bits // 8

    def source():
        return [modulator.aac_superframe([modulator.silent_aac_frame()] * 10, length - 4)
                + pieces[next(count) % len(pieces)]]

    service = modulator.Service(robustness=robustness, occupancy=occupancy,
                                audio=modulator.AudioEntity(sbr=False, mode=0, text=True), streams=[(0, length)],
                                source=source)
    channel = modulator.Channel(snr_db=25, robustness=robustness, occupancy=occupancy)
    return channel.apply(modulator.Transmitter(service).samples(superframes))


def two_services(superframes: int) -> np.ndarray:
    """The test transmitter's DRM with two audio services, "Test" in
    stream 0, whose text message says "One", and "Second" in stream 1,
    whose says "Two", each silent AAC, mono at 24 kHz."""
    length = modulator.msc_code(64, 0, 1, 0, modulator.N_MUX).bits // 8 // 2
    texts = [modulator.text_pieces("One"), modulator.text_pieces("Two")]
    count = iter(range(10 ** 6))

    def source():
        n = next(count)
        return [modulator.aac_superframe([modulator.silent_aac_frame()] * 10, length - 4) + pieces[n % len(pieces)]
                for pieces in texts]

    audio = modulator.AudioEntity(sbr=False, mode=0, text=True)
    service = modulator.Service(audio=audio, streams=[(0, length), (0, length)], source=source,
                                others=[modulator.OtherService("Second", 1, audio)])
    return modulator.Channel(snr_db=25).apply(modulator.Transmitter(service).samples(superframes))


SLIDE = modulator.png_image(40, 30)
"""The test transmitter's made-up slide."""


def with_journaline(superframes: int, slideshow: bool = False) -> np.ndarray:
    """The test transmitter's DRM, its audio random bytes, with made-up
    Journaline pages in stream 1, in packet mode, sent again and again,
    and with ``slideshow`` a made-up slide on packet id 1 beside them."""
    total = modulator.msc_code(64, 0, 1, 0, modulator.N_MUX).bits // 8
    stream = modulator.PacketStream(45)
    pages = [modulator.jml_object(0, "menu", "Main", items=[(1, "First"), (2, "Missing")]),
             modulator.jml_object(1, "text", "First page", body="Made up for the tests.", compress=True)]
    applications = [modulator.DataApplication()]
    slide = []
    if slideshow:
        applications.append(modulator.DataApplication(packet_id=1, user_type=0x002, data=b""))
        slide = modulator.mot_object(7, modulator.mot_header(len(SLIDE), 2, 3, "slide.png", trigger="now"),
                                     SLIDE, 400)
    for _ in range(4 * superframes):
        for page in pages:
            stream.send(0, modulator.msc_data_group(page))
        for group in slide:     # repeated under its TransportId, as a station does
            stream.send(1, group)
    service = modulator.Service(streams=[(0, total - 10 * 48), (0, 10 * 48)], packet_streams={1: stream},
                                applications=applications)
    return modulator.Channel(snr_db=25).apply(modulator.Transmitter(service).samples(superframes))


def feed(drm: mode.DrmMode, samples: np.ndarray) -> np.ndarray:
    """``samples`` block after block, each once the decoder's thread has
    nearly caught up, as at the receiver's pace; the audio handed out."""
    out = []
    for start in range(0, len(samples), BLOCK):
        deadline = time.monotonic() + 30
        while drm._waiting > FS and time.monotonic() < deadline:
            time.sleep(0.005)
        out.append(drm.process(samples[start:start + BLOCK]))
    return np.concatenate(out)


class ResamplerTest(unittest.TestCase):

    def test_each_codec_rate_to_32_khz(self):
        for rate in (12_000, 24_000, 48_000):
            resampler = mode.Resampler(rate)
            n = np.arange(rate)     # one second of 1 kHz
            out = np.concatenate([resampler.process(chunk) for chunk in np.split(np.sin(2 * np.pi * 1000 * n / rate),
                                                                                 4)])
            self.assertAlmostEqual(len(out), mode.AUDIO_RATE_HZ, delta=40)
            steady = out[2000:-2000]
            self.assertAlmostEqual(float(np.sqrt(np.mean(steady ** 2))), np.sqrt(0.5), delta=0.02)
            peak = np.argmax(np.abs(np.fft.rfft(steady * np.hanning(len(steady)))))
            self.assertAlmostEqual(peak * mode.AUDIO_RATE_HZ / len(steady), 1000, delta=2)

    def test_what_48_khz_holds_beyond_16_khz_goes(self):
        resampler = mode.Resampler(48_000)
        n = np.arange(48_000)
        out = resampler.process(np.sin(2 * np.pi * 20_000 * n / 48_000))
        self.assertLess(float(np.max(np.abs(out[2000:-2000]))), 0.01)

    def test_a_rate_that_does_not_divide(self):
        with self.assertRaises(ValueError):
            mode.Resampler(44_100)


class PacerTest(unittest.TestCase):

    def test_it_holds_then_hands_out_at_the_channel_s_pace(self):
        pacer = mode.Pacer()
        pacer.add(np.ones(round(1.2 * mode.AUDIO_RATE_HZ), np.float32))
        self.assertEqual(len(pacer.take(0.1)), 0)               # less than PREFILL_S held
        pacer.add(np.ones(round(1.2 * mode.AUDIO_RATE_HZ), np.float32))
        handed = [len(pacer.take(BLOCK / FS)) for _ in range(30)]
        self.assertEqual(sum(handed), round(30 * BLOCK / FS * mode.AUDIO_RATE_HZ))
        self.assertLessEqual(max(handed) - min(handed), 1)

    def test_it_holds_again_once_dry(self):
        pacer = mode.Pacer()
        pacer.add(np.ones(round(mode.PREFILL_S * mode.AUDIO_RATE_HZ), np.float32))
        self.assertEqual(len(pacer.take(mode.PREFILL_S - 0.1)), round((mode.PREFILL_S - 0.1) * mode.AUDIO_RATE_HZ))
        self.assertEqual(len(pacer.take(0.5)), round(0.1 * mode.AUDIO_RATE_HZ))     # what was left
        pacer.add(np.ones(100, np.float32))
        self.assertEqual(len(pacer.take(0.1)), 0)

    def test_beyond_its_margin_it_drops_the_oldest(self):
        pacer = mode.Pacer()
        pacer.add(np.arange(round(5 * mode.AUDIO_RATE_HZ), dtype=np.float32))
        out = pacer.take(0.001)
        self.assertEqual(out[0], round((5 - mode.PREFILL_S) * mode.AUDIO_RATE_HZ))


class UnavailableTest(unittest.TestCase):

    def test_without_the_package(self):
        drm = mode.DrmMode(load=missing)
        state = drm.describe()
        self.assertEqual((state["state"], state["why"], state["passband_hz"]),
                         ("unavailable", "DRM needs the radiolack-drm package, which is not installed",
                          [-5_000.0, 5_000.0]))
        self.assertEqual(len(drm.process(np.zeros(BLOCK, np.complex64))), 0)
        drm.restart()
        drm.close()


@unittest.skipIf(COMPILER is None, "no C compiler")
class DecodingTest(unittest.TestCase):

    def load(self) -> functools.partial:
        return functools.partial(drmlib.load, {drmlib.ENVIRONMENT: str(library_path())})

    @unittest.skipIf(FAAD_MISSING, FAAD_MISSING)
    def test_a_station_plays_with_its_label_and_text(self):
        drm = mode.DrmMode(load=self.load())
        self.addCleanup(drm.close)
        self.assertEqual(drm.describe()["state"], "searching")
        out = feed(drm, signal(14))
        state = drm.describe()
        self.assertEqual({key: state[key] for key in ("state", "why", "label", "text", "coding", "sbr",
                                                         "audio_mode", "playing", "incomplete")},
                         {"state": "synchronised", "why": None, "label": "Test", "text": "Test text",
                          "coding": "AAC", "sbr": False, "audio_mode": "mono", "playing": True,
                          "incomplete": False})
        self.assertGreater(state["snr_db"], 15)
        self.assertEqual(drm.dropped, 0)
        self.assertGreater(len(out), 2 * mode.AUDIO_RATE_HZ)
        self.assertFalse(np.any(out))           # silent frames
        drm.restart()
        self.assertEqual(len(drm.process(np.zeros(BLOCK, np.complex64))), 0)

    @unittest.skipIf(FAAD_MISSING, FAAD_MISSING)
    def test_stations_in_robustness_modes_a_c_and_d_play_too(self):
        for robustness in "ACD":
            with self.subTest(robustness=robustness):
                drm = mode.DrmMode(load=self.load())
                self.addCleanup(drm.close)
                out = feed(drm, signal(14, robustness=robustness))
                state = drm.describe()
                self.assertEqual((state["state"], state["label"], state["playing"]), ("synchronised", "Test", True))
                self.assertGreater(len(out), 2 * mode.AUDIO_RATE_HZ)

    @unittest.skipIf(FAAD_MISSING, FAAD_MISSING)
    def test_another_service_plays_once_chosen(self):
        drm = mode.DrmMode(load=self.load())
        self.addCleanup(drm.close)
        samples = two_services(24)
        half = len(samples) // 2
        feed(drm, samples[:half])
        state = drm.describe()
        listed = [{"id": 0, "label": "Test"}, {"id": 1, "label": "Second"}]
        self.assertEqual((state["services"], state["service"], state["label"], state["text"]),
                         (listed, 0, "Test", "One"))
        drm.choose(1)
        state = drm.describe()      # at once
        self.assertEqual((state["service"], state["label"], state["text"]), (1, "Second", None))
        out = feed(drm, samples[half:])
        state = drm.describe()
        self.assertEqual((state["services"], state["service"], state["label"], state["text"], state["playing"]),
                         (listed, 1, "Second", "Two", True))
        self.assertGreater(len(out), mode.AUDIO_RATE_HZ)
        drm.restart()               # the choice goes with the station
        feed(drm, samples[:half])
        state = drm.describe()
        self.assertEqual((state["service"], state["label"], state["text"]), (0, "Test", "One"))

    def test_journaline_s_pages_are_kept_until_the_decoder_starts_again(self):
        drm = mode.DrmMode(load=self.load())
        self.addCleanup(drm.close)
        feed(drm, with_journaline(8))
        state = drm.describe()
        self.assertEqual(state["applications"], [{"service": 0, "name": "Journaline", "label": "Test"}])
        self.assertEqual([(entry["service"], entry["label"], entry["entry"], entry["objects"])
                          for entry in state["journaline"]], [(0, "Test", 0, 2)])
        menu = drm.page(0, 0)
        self.assertEqual((menu["title"], [(item["text"], item["received"]) for item in menu["items"]]),
                         ("Main", [("First", True), ("Missing", False)]))
        self.assertEqual(drm.page(0, 1)["body"], "Made up for the tests.")
        self.assertIsNone(drm.page(0, 2))
        self.assertIsNone(drm.page(3, 0))
        drm.restart()
        self.assertIsNone(drm.page(0, 0))

    def test_a_slideshow_s_image_shows_until_the_decoder_starts_again(self):
        drm = mode.DrmMode(load=self.load())
        self.addCleanup(drm.close)
        feed(drm, with_journaline(8, slideshow=True))
        state = drm.describe()
        self.assertEqual([entry["name"] for entry in state["applications"]], ["Journaline", "Slideshow"])
        self.assertEqual(state["slideshow"], [{"service": 0, "label": "Test", "id": 1, "kind": "png",
                                               "refused": False}])
        self.assertEqual(drm.slide(0), {"id": 1, "kind": "png", "data": SLIDE})
        self.assertIsNone(drm.slide(1))
        drm.restart()
        self.assertIsNone(drm.slide(0))

    def test_noise_alone_plays_nothing(self):
        drm = mode.DrmMode(load=self.load())
        self.addCleanup(drm.close)
        rng = np.random.default_rng(3)
        noise = (rng.normal(size=8 * FS) + 1j * rng.normal(size=8 * FS)).astype(np.complex64) * 0.01
        self.assertEqual(len(feed(drm, noise)), 0)
        state = drm.describe()
        self.assertIn(state["state"], ("searching", "no signal"))
        self.assertIsNone(state["label"])
        self.assertFalse(state["playing"])

    def test_a_queue_full_leaves_blocks_out(self):
        drm = mode.DrmMode(load=self.load())
        self.addCleanup(drm.close)
        with mock.patch.object(mode, "QUEUE_S", 0.1):
            for _ in range(20):
                drm.process(np.zeros(BLOCK, np.complex64))
        self.assertGreater(drm.dropped, 0)


class DemodulatorTest(unittest.TestCase):

    def test_drm_s_filter_is_the_signal_s(self):
        self.assertIn("DRM", MODES)
        self.assertEqual(bandwidth_range_hz("DRM"), (DRM_BANDWIDTH_HZ, DRM_BANDWIDTH_HZ))
        settings = DemodSettings(7_000_000).changed({"mode": "DRM"})
        self.assertEqual(settings.bandwidth_hz, DRM_BANDWIDTH_HZ)
        with self.assertRaises(ValueError):
            settings.changed({"bandwidth_hz": 8_000})
        taps = channel_taps("DRM", DRM_BANDWIDTH_HZ, FS)
        response = np.abs(np.fft.fft(taps, FS))      # 1 Hz a bin
        self.assertGreater(response[4_850], 0.99)     # the edge carriers whole
        self.assertLess(response[8_000], 1e-3)
        # The channel that the decoder reads, 20 kHz from 5 kHz below the VFO.
        response = np.abs(np.fft.fft(channel_taps("DRM", DRM_BANDWIDTH_HZ, FS, (-5_000.0, 15_000.0)), FS))
        self.assertGreater(min(response[-4_850], response[14_850], response[5_000]), 0.99)
        self.assertLess(max(response[-8_000], response[18_000]), 1e-3)
        # Which the other modes ignore.
        np.testing.assert_array_equal(channel_taps("AM", 8_000.0, FS, (-5_000.0, 15_000.0)),
                                      channel_taps("AM", 8_000.0, FS))

    def test_without_the_package_the_meter_says_why(self):
        demodulator = Demodulator()
        self.addCleanup(demodulator.close)
        settings = DemodSettings(7_000_000).changed({"mode": "DRM"})
        with mock.patch.dict(os.environ, {drmlib.ENVIRONMENT: "/nonexistent/libradiolack-drm.so"}):
            meter, pcm = demodulator.process(np.zeros(4800, np.complex64), 7_000_000, FS, settings, None, True)
        self.assertEqual(meter.drm["state"], "unavailable")
        self.assertIn("/nonexistent", meter.drm["why"])
        self.assertFalse(meter.open)
        self.assertEqual((len(pcm), demodulator.audio_rate_hz), (0, 32_000.0))

    @unittest.skipIf(COMPILER is None, "no C compiler")
    @unittest.skipIf(FAAD_MISSING, FAAD_MISSING)
    def test_drm_plays_and_starts_again_when_the_vfo_moves(self):
        demodulator = Demodulator()
        self.addCleanup(demodulator.close)
        samples = signal(14) * np.exp(2j * np.pi * 3_000 / FS * np.arange(14 * 3 * 19_200))
        settings = DemodSettings(7_003_000).changed({"mode": "DRM"})
        heard, meter = 0, None
        with mock.patch.dict(os.environ, {drmlib.ENVIRONMENT: str(library_path())}):
            for start in range(0, len(samples), BLOCK):
                drm = demodulator._drm
                deadline = time.monotonic() + 30
                while drm is not None and drm._waiting > FS and time.monotonic() < deadline:
                    time.sleep(0.005)
                meter, pcm = demodulator.process(samples[start:start + BLOCK], 7_000_000, FS, settings, None, True)
                heard += len(pcm)
        self.assertEqual(meter.drm["label"], "Test")
        self.assertTrue(meter.open)
        self.assertGreater(heard, 2 * 32_000)
        moved = settings.changed({"frequency_hz": 7_013_000})
        meter, pcm = demodulator.process(np.zeros(BLOCK, np.complex64), 7_000_000, FS, moved, None, True)
        self.assertEqual(len(pcm), 0)
        meter, pcm = demodulator.process(np.zeros(BLOCK, np.complex64), 7_000_000, FS,
                                         moved.changed({"mode": "AM"}), None, True)
        self.assertIsNone(meter.drm)
        self.assertIsNone(demodulator._drm)
        self.assertEqual(demodulator.audio_rate_hz, 12_000.0)

    @unittest.skipIf(COMPILER is None, "no C compiler")
    @unittest.skipIf(FAAD_MISSING, FAAD_MISSING)
    def test_the_filter_follows_the_occupancy_that_the_signal_announces(self):
        # 20 kHz from 5 kHz below the VFO: the filter searches on 10 kHz
        # around it, then takes the signal's channel, and again 10 kHz once
        # the VFO moves.
        demodulator = Demodulator()
        self.addCleanup(demodulator.close)
        samples = signal(16, occupancy=5)
        settings = DemodSettings(7_000_000).changed({"mode": "DRM"})
        heard, meter, bands = 0, None, set()
        with mock.patch.dict(os.environ, {drmlib.ENVIRONMENT: str(library_path())}):
            for start in range(0, len(samples), BLOCK):
                drm = demodulator._drm
                deadline = time.monotonic() + 30
                while drm is not None and drm._waiting > FS and time.monotonic() < deadline:
                    time.sleep(0.005)
                meter, pcm = demodulator.process(samples[start:start + BLOCK], 7_000_000, FS, settings, None, True)
                bands.add(tuple(meter.drm["passband_hz"]))
                heard += len(pcm)
        self.assertEqual(bands, {(-5_000.0, 5_000.0), (-5_000.0, 15_000.0)})
        self.assertEqual((meter.drm["state"], meter.drm["label"], meter.drm["passband_hz"]),
                         ("synchronised", "Test", [-5_000.0, 15_000.0]))
        self.assertEqual(demodulator._drm_band, (-5_000.0, 15_000.0))
        self.assertGreater(heard, 2 * 32_000)
        moved = settings.changed({"frequency_hz": 7_010_000})
        meter, _ = demodulator.process(np.zeros(BLOCK, np.complex64), 7_000_000, FS, moved, None, True)
        self.assertEqual(meter.drm["passband_hz"], [-5_000.0, 5_000.0])

    def test_once_closed_it_starts_no_decoder(self):
        demodulator = Demodulator()
        settings = DemodSettings(7_000_000).changed({"mode": "DRM"})
        demodulator.process(np.zeros(BLOCK, np.complex64), 7_000_000, FS, settings, None, False)
        self.assertIsNotNone(demodulator._drm)
        demodulator.close()
        self.assertIsNone(demodulator._drm)
        meter, pcm = demodulator.process(np.zeros(BLOCK, np.complex64), 7_000_000, FS, settings, None, True)
        self.assertIsNone(demodulator._drm)
        self.assertEqual((meter.drm, meter.open, pcm), (None, False, None))


if __name__ == "__main__":
    unittest.main()
