"""Tests for SSTV's writer and Send an image (radiolack/plugins/sstv.py's
encoder, radiolack/plugins/sstvsend.py; docs/design/plugins.md, Sending an
image, greyed): the encoder's audio is read back by the plugin's own
decoder, into the tests' lists, for every mode and the FSK ID, against
the tests' modulator's pictures (tests/sstv_modulator.py), fictitious call
signs under the Q prefix; the function's defaults ship empty, and its
request is refused by ``transmit.request``. Nothing here reaches a device
nor ``transmit.Key``."""

import ast
import math
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from radiolack import bandplan, demod, transmit, voice
from radiolack.plugins import sstv, sstvplugin, sstvsend
from tests import sstv_modulator as modulator

RATE_HZ = sstv.AUDIO_RATE_HZ
SIGN = "QX0ABC"
STATION = transmit.Station("QX0ST", ("20 m", "2 m"), 0.0)
PLAN = bandplan.load_plan("europe")
HEADER_S = (2 * sstv.HEADER_LEADER_MS + sstv.HEADER_BREAK_MS) / 1000


def picture(mode: sstv.Mode, seed: int = 0) -> np.ndarray:
    return modulator.picture(mode.width, mode.height, SIGN, seed)


def decode(audio: np.ndarray, block: int = 4000, after_s: float = 1.0) -> list[sstv.Image]:
    """Every image that ``audio`` gives, ``after_s`` of silence after it
    so that its FSK ID is read, then the one being received, if any."""
    audio = np.concatenate((audio, np.zeros(round(after_s * RATE_HZ), np.float32)))
    decoder = sstv.SstvDecoder()
    images = []
    for start in range(0, len(audio), block):
        images += decoder.process(audio[start:start + block])
    if decoder.receiving is not None:
        images.append(decoder.receiving)
    return images


class EncoderTest(unittest.TestCase):
    def check(self, image: sstv.Image, sent: np.ndarray, rows: int, colour_pct: float = 4.0) -> None:
        """The rows received against those sent, as a receiver should show
        them: no slant, and their colours' error and cast within bounds."""
        sent = modulator.expected(modulator.MODES[image.mode.name], sent)[:rows]
        received = image.pixels[:rows]
        self.assertLess(modulator.slant(modulator.row_shifts(received, sent)), 1.0)
        absolute, cast = modulator.colour_error(received, sent)
        self.assertLess(absolute, colour_pct)
        self.assertLess(cast, 1.0)

    def test_each_mode_starts_by_its_vis(self):
        # Each mode's first lines, by its VIS code, MMSSTV's of 16 bits included, against the picture sent.
        for mode in sstv.MODES:
            with self.subTest(mode=mode.name):
                image = picture(mode)
                lines = max(4, math.ceil(4.0 / (mode.line_ms / 1000)))
                lead_s = HEADER_S + sstv.VIS_MS / 1000 + mode.lead_ms / 1000
                audio = sstv.encode(image, mode)[:round((lead_s + (lines + 0.5) * mode.line_ms / 1000) * RATE_HZ)]
                images = decode(audio, after_s=0.0)
                self.assertEqual(len(images), 1)
                received = images[0]
                self.assertEqual((received.mode.name, received.found, received.complete), (mode.name, "VIS", False))
                rows = lines * mode.rows_per_line
                self.assertIn(received.rows, (rows, rows - mode.rows_per_line))
                # Robot 12's chrominance, 160 columns in 30 ms of a line pair.
                self.check(received, image, received.rows, 6.0 if mode.name == "Robot 12" else 4.0)

    def test_whole_images_and_their_fsk_id(self):
        # An image of each family to its last line, its call sign read after it; the decoder reads it as it
        # reads the tests' modulator's, each image's error within a tenth of the modulator's own, plus a level.
        for name in ("Martin 4", "Scottie 4", "Robot 36", "PD 50", "Robot 24", "Robot 72", "Wraase SC-2 30",
                     "MR73", "MP73", "Robot B&W 12"):
            with self.subTest(name=name):
                mode = sstv.BY_NAME[name]
                image = picture(mode)
                (received,) = decode(sstv.encode(image, mode, fsk_id="QX0ABC/P"))
                self.assertTrue(received.complete)
                self.assertEqual(received.rows, mode.height)
                self.assertEqual(received.fsk_id, "QX0ABC/P")
                self.assertAlmostEqual(received.tuning_hz, 0.0, delta=2.0)
                self.assertAlmostEqual(received.clock_error, 0.0, delta=2e-5)
                self.check(received, image, mode.height)
                (reference,) = decode(modulator.audio(name, image))
                sent = modulator.expected(modulator.MODES[name], image).astype(np.float64)
                errors = [np.abs(each.pixels.astype(np.float64) - sent).mean() for each in (received, reference)]
                self.assertLess(errors[0], errors[1] * 1.1 + 1.0)

    def test_continuous_in_phase_at_any_rate(self):
        # Each sample's phase is the frequency's integral up to its time: at 48 kHz, every fourth sample is
        # the 12 kHz audio's, and no step between samples exceeds what 2300 Hz turns.
        mode = sstv.BY_NAME["Robot 36"]
        image = picture(mode)
        low = sstv.encode(image, mode, fsk_id=SIGN)
        high = sstv.encode(image, mode, fsk_id=SIGN, rate_hz=4 * RATE_HZ)
        self.assertEqual(len(high), 4 * len(low))
        np.testing.assert_allclose(high[::4], low, atol=1e-4)
        self.assertLessEqual(float(np.max(np.abs(low))), 1.0)
        self.assertLess(float(np.max(np.abs(np.diff(high.astype(np.float64))))),
                        2 * np.pi * sstv.SILENT_HZ / (4 * RATE_HZ))

    def test_how_long_it_lasts(self):
        # The header, the VIS, Scottie's first pulse, the lines and the FSK ID, nothing else.
        for name, fsk_id in (("Scottie 1", None), ("PD 120", None), ("MR73", SIGN)):
            with self.subTest(name=name):
                mode = sstv.BY_NAME[name]
                vis_ms = sstv.VIS_LONG_MS if mode.vis > 0xFF else sstv.VIS_MS
                fsk_ms = 0.0 if fsk_id is None else sstv.FSK_GUARD_SENT_MS + (1 + 6 * (len(fsk_id) + 3)) \
                    * sstv.FSK_BIT_MS
                seconds = HEADER_S + (vis_ms + mode.lead_ms + mode.lines * mode.line_ms + fsk_ms) / 1000
                self.assertEqual(len(sstv.encode(picture(mode), mode, fsk_id=fsk_id)),
                                 math.floor(seconds * RATE_HZ))

    def test_refusals(self):
        mode = sstv.BY_NAME["Robot 36"]
        with self.assertRaisesRegex(ValueError, "320 by 240"):
            sstv.encode(np.zeros((240, 321, 3), np.uint8), mode)
        for fsk_id in ("", "   ", "qx0abc", "Q" * (sstv.FSK_LONGEST + 1), "QX0É"):
            with self.subTest(fsk_id=fsk_id), self.assertRaises(ValueError):
                sstv.encode(picture(mode), mode, fsk_id=fsk_id)

    def test_ycbcr_both_ways(self):
        rgb = np.random.default_rng(1).integers(0, 256, (64, 3))
        ycbcr = sstv.rgb_to_ycbcr(rgb)
        back = sstv.ycbcr_to_rgb(ycbcr[:, 0], ycbcr[:, 1], ycbcr[:, 2])
        self.assertLessEqual(int(np.max(np.abs(back.astype(int) - rgb))), 1)
        np.testing.assert_allclose(sstv.rgb_to_ycbcr([[0, 0, 0], [255, 255, 255]]),
                                   [[16, 128, 128], [235, 128, 128]], atol=0.1)


class CaptionTest(unittest.TestCase):
    def test_the_font(self):
        self.assertEqual(set(sstvsend.FONT), set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/-"))
        for character, glyph in sstvsend.FONT.items():
            with self.subTest(character=character):
                self.assertEqual(len(glyph), sstvsend.GLYPH_HEIGHT)
                self.assertTrue(all(len(row) == sstvsend.GLYPH_WIDTH and set(row) <= {"#", "."} for row in glyph))
        self.assertEqual(len(set(sstvsend.FONT.values())), len(sstvsend.FONT))

    def test_the_call_sign_over_the_picture(self):
        image = np.full((240, 320, 3), 128, np.uint8)
        captioned = sstvsend.caption(image, "QX0ST")
        np.testing.assert_array_equal(image, 128)                   # a copy
        size = 3        # a font's pixel: a ninth of 240 rows, over the glyph's 7 rows and the box's 2
        box = captioned[size:size + 9 * size, size:size + (5 * 6 + 1) * size]
        self.assertTrue(np.all((box == 0) | (box == 255)))
        np.testing.assert_array_equal(captioned[size + 9 * size:], 128)
        # The Q's first row, its middle three pixels lit, each a square of the size.
        first = box[size:2 * size, size:6 * size, 0]
        np.testing.assert_array_equal(first[:, ::size] // 255, [[0, 1, 1, 1, 0]] * size)
        # A long call sign on a small picture: smaller, never beyond it.
        small = sstvsend.caption(np.full((120, 160, 3), 128, np.uint8), "QX0ABC/QX0DEF/P-123")
        self.assertTrue(np.any(small == 255))
        for call_sign in ("", "qx0st", "QX0 ST", "QX0.ST"):
            with self.subTest(call_sign=call_sign), self.assertRaises(ValueError):
                sstvsend.caption(image, call_sign)

    def test_an_image_is_fitted_to_the_mode(self):
        # Covered and cut about its centre: a picture twice as wide keeps its middle half.
        wide = np.zeros((240, 640, 3), np.uint8)
        wide[:, 160:480] = 200
        np.testing.assert_array_equal(sstvsend.fit(wide, 320, 240), 200)
        # Scaled down by the mean of each cell, up by the nearest pixel.
        stripes = np.zeros((480, 640, 3), np.uint8)
        stripes[::2] = 255
        np.testing.assert_array_equal(sstvsend.fit(stripes, 320, 240), 128)
        dot = np.zeros((2, 2, 3), np.uint8)
        dot[0, 0] = 255
        fitted = sstvsend.fit(dot, 320, 240)
        self.assertEqual(fitted.shape, (240, 320, 3))
        np.testing.assert_array_equal(fitted[:120, :160], 255)
        np.testing.assert_array_equal(fitted[120:], 0)
        for bad in (np.zeros((0, 4, 3)), np.zeros((4, 4)), np.zeros((4, 4, 4))):
            with self.assertRaises(ValueError):
                sstvsend.fit(bad, 320, 240)

    def test_the_audio_read_back(self):
        # Any picture, fitted, the call sign over it and in its FSK ID, in the settings' mode.
        settings = sstvsend.Settings(on=True, mode="Robot B&W 8")
        image = modulator.picture(400, 300, "QX0XYZ")
        (received,) = decode(sstvsend.audio(image, "QX0ST", settings))
        self.assertEqual((received.mode.name, received.complete, received.fsk_id), ("Robot B&W 8", True, "QX0ST"))
        mode = sstv.BY_NAME["Robot B&W 8"]
        sent = sstvsend.caption(sstvsend.fit(image, mode.width, mode.height), "QX0ST")
        expected = modulator.expected(modulator.MODES[mode.name], sent).astype(np.float64)
        self.assertLess(np.abs(received.pixels.astype(np.float64) - expected).mean(), 8.0)


class SendTest(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch.dict(transmit._refused, clear=True), mock.patch.dict(transmit._reports, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)
        mode = sstv.BY_NAME["Robot 36"]
        self.image = picture(mode)

    def test_nothing_personal_ships(self):
        self.assertEqual(sstvsend.SETTINGS, sstvsend.Settings(on=False, mode="Robot 36"))
        (declared,) = sstvplugin.PLUGIN.describe()["transmit"]
        self.assertEqual(declared, {"id": "image", "name": "Send an image",
                                    "line": "An image with your call sign over it and in its FSK ID",
                                    "settings": [{"label": "Mode", "value": "Robot 36"},
                                                 {"label": "Image", "value": "None chosen"}]})
        with self.assertRaises(ValueError):
            sstvsend.Settings(mode="Robot 37")

    def test_refused_by_the_function_first(self):
        on = sstvsend.Settings(on=True)
        outside = "its channel lies outside the licence's bands"
        for station, settings, frequency_hz, mode, why in (
                (STATION, sstvsend.SETTINGS, 14_230_000, "USB", "the function is off"),
                (transmit.STATION, on, 14_230_000, "USB", "no call sign"),
                (transmit.Station("QX0 ST", ("20 m",)), on, 14_230_000, "USB", "the call sign is not one"),
                (STATION, on, 14_230_000, "WFM", "WFM does not transmit: NFM, USB, LSB, AM do"),
                (STATION, on, 7_165_000, "LSB", outside),
                (STATION, on, 14_348_000, "USB", outside),        # its channel past the band's top
                (STATION, on, 435_000_000, "NFM", outside)):
            with self.subTest(why=why, frequency_hz=frequency_hz):
                self.assertEqual(sstvsend.send(1, self.image, frequency_hz, mode, PLAN, station, settings), why)
        # A typed shift takes the image out of the licence's 2 m, to 431.050 MHz.
        typed = voice.VoiceSettings(shift="typed", shift_hz=-7_600_000)
        self.assertEqual(sstvsend.send(1, self.image, 438_650_000, "NFM", PLAN, transmit.Station("QX0ST", ("2 m",)),
                                       on, voice_settings=typed), outside)
        self.assertEqual(transmit._refused, {})

    def test_then_by_the_seam(self):
        sent, entries = [], []
        sender = voice.Voice(sent.append, entries.append, RATE_HZ * 8)
        with mock.patch.object(sstvsend, "audio", wraps=sstvsend.audio) as made, \
                self.assertLogs(transmit.log, "WARNING") as logged:
            refusal = sstvsend.send(2, self.image, 14_230_000, "USB", PLAN, STATION, sstvsend.Settings(on=True),
                                    sender=sender, device="roamer")
        self.assertEqual(refusal, transmit.REFUSED)
        made.assert_called_once()
        self.assertEqual((sent, entries, sender.transmitting), ([], [], None))
        self.assertEqual([transmit.refused("sstv", 2), transmit.refused("sstv", 1)], [1, 0])
        self.assertEqual(logged.output, ["WARNING:radiolack.transmit:plugin sstv: SSTV's Send an image sent 1 "
                                         "frames to transmit; Radiolack does not transmit"])

    def test_the_voice_comes_only_past_the_seam(self):
        # send's last three statements: the seam's refusal, returned while it refuses, before the voice.
        tree = ast.parse(Path(sstvsend.__file__).read_text(encoding="utf-8"))
        (function,) = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "send"]
        self.assertEqual([ast.unparse(statement) for statement in function.body[-3:]], [
            "refusal = transmit.request(ID, PLUGIN_ID, radio, sound.tobytes())",
            "if refusal or sender is None:\n    return refusal",
            "return sender.image(device, remote, station, where, plan, LEVEL * sound)"])
        calls = [ast.unparse(node.func) for node in ast.walk(function) if isinstance(node, ast.Call)]
        self.assertEqual(calls.count("sender.image"), 1)


DEVICE_HZ = 96_000.0
OFFSET_HZ = 10_000.0
START_S = 1_797_160_000.0


class Clock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def heard(samples: np.ndarray, frequency_hz: float, mode: str) -> np.ndarray:
    """demod's audio of ``samples`` in ``mode`` at ``frequency_hz``, from a
    device centred OFFSET_HZ below, the squelch open, half a second without
    a carrier after them for the receiver's own delay."""
    samples = np.concatenate((samples, np.zeros(round(DEVICE_HZ / 2), np.complex64)))
    demodulator = demod.Demodulator()
    settings = demod.DemodSettings(frequency_hz, mode, 12_500.0 if mode == "NFM" else 2_800.0, squelch_db=-160.0,
                                   squelch_auto=False)
    audio = [demodulator.process(samples[start:start + 9_600], frequency_hz - OFFSET_HZ, DEVICE_HZ, settings,
                                 None, True, None)[1] for start in range(0, len(samples), 9_600)]
    return (np.concatenate(audio).astype(np.float64) / 32768).astype(np.float32)


class ThroughTheModulatorsTest(unittest.TestCase):
    """Send an image's audio through the voice's push to talk, modulators
    and log (outputs-and-transmit.md, Part 3, pull request 5), driven on
    the tests' clock into a list, read back through demod and the plugin's
    decoder; never through the seam nor a device."""

    def setUp(self):
        self.clock, self.wall, self.sent, self.logged = Clock(100.0), Clock(START_S), [], []
        mode = sstv.BY_NAME["Robot 36"]
        self.picture = modulator.picture(mode.width, mode.height, "QX0XYZ")
        self.audio = sstvsend.LEVEL * sstvsend.audio(self.picture, STATION.call_sign, sstvsend.Settings(on=True))
        self.expected = modulator.expected(modulator.MODES[mode.name], sstvsend.caption(self.picture, "QX0ST"))

    def sender(self, **kwargs) -> voice.Voice:
        return voice.Voice(self.sent.append, self.logged.append, DEVICE_HZ, OFFSET_HZ, clock=self.clock,
                           wall=self.wall, **kwargs)

    def run_to_end(self, sender: voice.Voice, step_s: float = 0.5) -> None:
        while sender.transmitting is not None:
            self.clock.now += step_s
            sender.tick()

    def check(self, frequency_hz: float, mode: str) -> None:
        samples = np.concatenate(self.sent)
        self.assertLessEqual(np.max(np.abs(samples)), 1.0 + 1e-6)
        received = decode(heard(samples, frequency_hz, mode))
        self.assertEqual([(image.mode.name, image.complete, image.fsk_id) for image in received],
                         [("Robot 36", True, "QX0ST")])
        self.assertLess(np.abs(received[0].pixels.astype(np.float64) - self.expected).mean(), 8.0)

    def test_a_repeater_s_input_in_fm_reads_back(self):
        sender = self.sender(settings=voice.VoiceSettings(tone_hz=88.5))
        where = voice.planned(145_612_500, "NFM", sender._settings, PLAN)
        self.assertIsNone(sender.image("roamer", False, STATION, where, PLAN, self.audio))
        self.assertEqual(sender.transmitting, "roamer")
        self.run_to_end(sender)
        self.check(145_012_500, "NFM")
        (entry,) = self.logged
        self.assertAlmostEqual(entry.duration_s, len(self.audio) / RATE_HZ, delta=0.5)
        self.assertEqual(entry, voice.Logged(START_S, "sstv", 145_012_500, "NFM", -600_000, 88.5, entry.duration_s,
                                             "roamer", "sent"))

    def test_usb_on_shortwave_reads_back(self):
        sender = self.sender()
        where = voice.planned(14_230_000, "USB", voice.VOICE, PLAN)
        self.assertIsNone(sender.image("roamer", False, STATION, where, PLAN, self.audio))
        self.run_to_end(sender)
        self.check(14_230_000, "USB")
        self.assertEqual([(entry.function, entry.mode, entry.shift_hz, entry.ended) for entry in self.logged],
                         [("sstv", "USB", 0, "sent")])

    def test_modulated_a_slice_at_a_time_ahead_of_the_clock(self):
        # What it holds stays a slice, whatever the image's length and the
        # device's rate: IMAGE_AHEAD_S at the start, then the clock's pace.
        sender = self.sender()
        where = voice.planned(145_500_000, "NFM", voice.VOICE, PLAN)
        self.assertIsNone(sender.image("roamer", False, STATION, where, PLAN, self.audio))
        slice_ = round(voice.IMAGE_SLICE_S * DEVICE_HZ)
        sent_s = lambda: sum(len(block) for block in self.sent) / DEVICE_HZ  # noqa: E731
        self.assertAlmostEqual(sent_s(), voice.IMAGE_AHEAD_S, delta=0.01)
        self.clock.now += 2.0
        sender.tick()
        self.assertAlmostEqual(sent_s(), 2.0 + voice.IMAGE_AHEAD_S, delta=0.01)
        self.run_to_end(sender, step_s=1.0)
        self.assertLessEqual(max(len(block) for block in self.sent), slice_ + 1)
        self.assertAlmostEqual(sent_s(), len(self.audio) / RATE_HZ, delta=0.05)
        self.check(145_500_000, "NFM")

    def test_one_transmission_at_a_time(self):
        sender = self.sender()
        where = voice.planned(145_500_000, "NFM", voice.VOICE, PLAN)
        allowed = transmit.Station("QX0ST", ("2 m",), allow_paired=True)
        self.assertIsNone(sender.image("roamer", False, STATION, where, PLAN, self.audio))
        sent = len(self.sent)
        self.assertEqual(sender.image("iPhone", True, allowed, where, PLAN, self.audio), "Transmitting from roamer")
        self.assertEqual(sender.press("roamer", False, STATION, True, where, PLAN), ("an image is being sent", False))
        self.assertFalse(sender.audio("roamer", np.zeros(240)))
        sender.release("roamer")                    # an image ends by itself
        self.assertEqual((sender.transmitting, len(self.sent)), ("roamer", sent))
        self.clock.now += 10.0
        sender.tick()                               # no silence ends it while it lasts
        self.assertEqual(sender.transmitting, "roamer")
        sender.stop("vfo")
        self.assertEqual([entry.ended for entry in self.logged], ["vfo"])
        # And the voice's transmission keeps an image out.
        self.assertEqual(sender.press("roamer", False, STATION, True, where, PLAN), (None, True))
        self.assertEqual(sender.image("iPhone", True, allowed, where, PLAN, self.audio), "Transmitting from roamer")

    def test_refusals_send_nothing(self):
        sender = self.sender(settings=voice.VoiceSettings(longest_s=30.0))
        where = voice.planned(145_500_000, "NFM", voice.VOICE, PLAN)
        for station, remote, place, why in (
                (transmit.STATION, False, where, "no call sign"),
                (STATION, True, where, "paired devices may not transmit"),
                (STATION, False, voice.Planned(145_500_000, "WFM", 0, None), "WFM does not transmit: NFM, USB, LSB, AM do"),
                (STATION, False, voice.Planned(7_100_000, "LSB", 0, None), "its channel lies outside the licence's bands"),
                (STATION, False, where, "the image lasts 38 s, longer than Longest transmission")):
            with self.subTest(why=why):
                self.assertEqual(sender.image("roamer", remote, station, place, PLAN, self.audio), why)
        self.assertEqual((self.sent, self.logged, sender.transmitting), ([], [], None))


if __name__ == "__main__":
    unittest.main()
