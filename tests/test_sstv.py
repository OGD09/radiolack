"""SSTV's plugin (docs/design/plugins.md, SSTV's pull request 4) on the
test modulator's audio, block after block, as the VFO's audio reaches it:
the image being received, the images that ended, their FSK ID, the
journal's lines and the tuning indicator; and the PNG files that the core
writes of them."""

from __future__ import annotations

import math
import struct
import time
import unittest
import zlib

import numpy as np

from radiolack import pngfile
from radiolack.plugins import sstvplugin
from radiolack.plugins.core import Block, Output, PluginRun, Results
from radiolack.plugins.sstvplugin import PLUGIN, SstvPlugin
from tests import sstv_modulator

RATE_HZ = 12_000.0
BLOCK = 1_200               # 0.1 s of audio a block
START_S = 1_797_000_000.0   # when the audio began
FREQUENCY_HZ = 14_230_000.0


def png_pixels(data: bytes, colour: int = 2) -> tuple[int, int, bytes]:
    """A PNG's width, height and RGB rows, or grey ones for ``colour`` 0,
    as pngfile.py writes them: its chunks' CRCs checked, its rows
    unfiltered."""
    assert data.startswith(pngfile.SIGNATURE)
    chunks: dict[bytes, bytes] = {}
    at = len(pngfile.SIGNATURE)
    while at < len(data):
        length = struct.unpack(">I", data[at:at + 4])[0]
        kind, body = data[at + 4:at + 8], data[at + 8:at + 8 + length]
        assert struct.unpack(">I", data[at + 8 + length:at + 12 + length])[0] == zlib.crc32(kind + body)
        chunks[kind] = body
        at += 12 + length
    assert list(chunks) == [b"IHDR", b"IDAT", b"IEND"]
    colour_wanted = colour == 2
    width, height, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", chunks[b"IHDR"])
    assert (depth, interlace) == (8, 0) and colour == (2 if colour_wanted else 0)
    raw = zlib.decompress(chunks[b"IDAT"])
    stride = 1 + (3 if colour_wanted else 1) * width
    assert len(raw) == height * stride and all(raw[row * stride] == 0 for row in range(height))
    return width, height, b"".join(raw[row * stride + 1:(row + 1) * stride] for row in range(height))


def block(audio: np.ndarray, start: int, mode: str = "USB", lost_s: float = 0.0, start_s: float = START_S) -> Block:
    """The block of ``audio`` that begins at ``start``, ``lost_s`` missing
    before it, the audio begun at ``start_s``."""
    samples = audio[start:start + BLOCK].astype(np.float32)
    return Block(samples, RATE_HZ, FREQUENCY_HZ, start_s + (start + len(samples)) / RATE_HZ, mode, lost_s=lost_s)


def decoded(audio: np.ndarray, settings: dict | None = None, mode: str = "USB") -> list[Output]:
    """The plugin's output for each block of ``audio``."""
    plugin = SstvPlugin(RATE_HZ, {**PLUGIN.defaults(), **(settings or {})})
    return [plugin.process(block(audio, start, mode)) for start in range(0, len(audio), BLOCK)]


class PngTest(unittest.TestCase):
    def test_writes_rgb_rows_that_a_reader_reads_back(self) -> None:
        pixels = np.random.default_rng(1).integers(0, 256, (7, 5, 3), dtype=np.uint8)
        self.assertEqual(png_pixels(pngfile.encode(pixels)), (5, 7, pixels.tobytes()))

    def test_writes_grey_rows_that_a_reader_reads_back(self) -> None:
        pixels = np.random.default_rng(2).integers(0, 256, (6, 9), dtype=np.uint8)
        self.assertEqual(png_pixels(pngfile.encode(pixels), colour=0), (9, 6, pixels.tobytes()))

    def test_refuses_what_is_no_rgb_or_grey_image(self) -> None:
        for shape in ((0, 4, 3), (4, 0, 3), (0, 4), (4, 4, 4), (4,), (pngfile.MAX_SIDE + 1, 1, 3),
                      (1, pngfile.MAX_SIDE + 1)):
            with self.subTest(shape=shape), self.assertRaises(ValueError):
                pngfile.encode(np.zeros(shape, np.uint8))


class SstvPluginTest(unittest.TestCase):
    def test_declares_the_vfo_s_audio_its_gallery_and_its_settings(self) -> None:
        described = PLUGIN.describe()
        self.assertEqual((described["id"], described["input"], described["modes"], described["views"],
                          described["images"]),
                         ("sstv", "audio", ["NFM", "AM", "SAM", "USB", "LSB"], ["images", "journal"], 50))
        self.assertEqual(PLUGIN.defaults(), {"mode": "auto", "save_all": False})
        mode = next(setting for setting in described["settings"] if setting["key"] == "mode")
        self.assertEqual(mode["options"][0], {"value": "auto", "name": "Automatic"})
        self.assertEqual([option["value"] for option in mode["options"][1:]],
                         [each.name for each in sstvplugin.sstv.MODES])
        self.assertEqual(PLUGIN.save_images, "save_all")

    def test_receives_an_image_row_by_row_then_gives_it_with_its_fsk_id(self) -> None:
        mode = sstv_modulator.MODES["Robot 36"]
        picture = sstv_modulator.picture(mode.width, mode.height, "QX0SSTV")
        audio = sstv_modulator.audio("Robot 36", picture, 30.0, after_s=1.0,
                                     after=sstv_modulator.fsk_id("QX0SSTV"))
        outputs = decoded(np.concatenate((audio, np.zeros(round(2 * RATE_HZ)))))
        receiving = [output.live.picture for output in outputs if output.live.picture is not None]
        # Its rows as they come, the time it has left falling.
        rows = [each.pixels.shape[0] for each in receiving]
        self.assertEqual(rows, sorted(rows))
        self.assertGreater(len(set(rows)), 20)
        self.assertGreater(receiving[0].fields["left_s"], receiving[-1].fields["left_s"])
        self.assertEqual({(each.label, each.height, each.fields["found"]) for each in receiving},
                         {("Robot 36", mode.height, "VIS")})
        self.assertEqual(len({each.key for each in receiving}), 1)
        # The image that ended: whole, its fields, its start among the blocks' times.
        [ended] = [each for output in outputs for each in output.pictures]
        self.assertEqual((ended.key, ended.label, ended.pixels.shape), (receiving[0].key, "Robot 36",
                                                                        (mode.height, mode.width, 3)))
        self.assertEqual({key: ended.fields[key] for key in ("mode", "found", "rows", "lines", "complete",
                                                            "frequency_hz", "vfo_mode", "fsk_id")},
                         {"mode": "Robot 36", "found": "VIS", "rows": mode.height,
                          "lines": sstvplugin.sstv.BY_NAME["Robot 36"].lines,
                          "complete": True, "frequency_hz": FREQUENCY_HZ, "vfo_mode": "USB", "fsk_id": None})
        self.assertLess(abs(ended.fields["tuning_hz"]), 5.0)
        self.assertTrue(START_S < ended.started_s < START_S + 2.0)
        shown = sstv_modulator.expected(mode, picture).astype(float)
        self.assertLess(float(np.mean(np.abs(ended.pixels.astype(float) - shown))), 12.0)
        # Its FSK ID, after it.
        amended = [output.amended for output in outputs if output.amended]
        self.assertEqual(amended, [{ended.key: {"fsk_id": "QX0SSTV"}}])
        says = [message["says"] for output in outputs for message in output.messages]
        self.assertEqual(says, ["Robot 36, by its VIS, complete", "FSK ID QX0SSTV, after Robot 36"])
        # Kept by the core, its call sign with it.
        results = Results(images=PLUGIN.images)
        for output in outputs:
            results.add(output, START_S)
        [kept] = results.images()
        self.assertEqual((kept["fields"]["fsk_id"], kept["width"], kept["height"]),
                         ("QX0SSTV", mode.width, mode.height))
        self.assertEqual(png_pixels(results.image(kept["number"])["png"])[2], ended.pixels.tobytes())
        # Nothing shown once it ended.
        self.assertIsNone(outputs[-1].live.picture)

    def test_keeps_one_key_while_the_fit_moves_the_image_s_start(self) -> None:
        # At 10 dB with the clock and the tuning off, each pulse found moves
        # the start that the fit gives; the key, the start's time and the
        # rows sent to the interfaces stay those of the first sight.
        mode = sstv_modulator.MODES["Martin 1"]
        picture = sstv_modulator.picture(mode.width, mode.height, "QX0KEY")
        audio = sstv_modulator.audio("Martin 1", picture, 10.0, seed=2, clock_error=0.0005, tuning_hz=50.0)
        outputs = decoded(np.concatenate((audio, np.zeros(round(RATE_HZ)))))
        receiving = [output.live.picture for output in outputs if output.live.picture is not None]
        [ended] = [each for output in outputs for each in output.pictures]
        self.assertEqual({(each.key, each.started_s) for each in receiving}, {(ended.key, ended.started_s)})
        # An interface that follows it gets each row once, the one before
        # the latest it holds again, never the whole image again.
        results = Results(images=PLUGIN.images)
        held: tuple[str | None, int] = (None, 0)
        rows_sent = asked = 0
        for output in outputs:
            results.add(output, START_S)
            _, image, pixels = results.live(*held)
            if image is not None:
                self.assertEqual(image["first_row"], max(0, held[1] - 1))
                asked += 1
                rows_sent += len(pixels) // (3 * image["width"])
                held = (image["key"], image["rows"])
        self.assertLessEqual(rows_sent, mode.height + asked)

    def test_gives_each_image_a_key_of_its_own(self) -> None:
        mode = sstv_modulator.MODES["Robot 36"]
        picture = sstv_modulator.picture(mode.width, mode.height, "QX0TWO")
        audio = sstv_modulator.audio("Robot 36", picture, 30.0)
        keys = [each.key for _ in range(2)
                for output in decoded(audio) for each in output.pictures]
        self.assertEqual(len(keys), 2)
        self.assertNotEqual(*keys)

    def test_a_mode_imposed_receives_an_image_without_its_vis(self) -> None:
        mode = sstv_modulator.MODES["Robot B&W 8"]
        picture = sstv_modulator.picture(mode.width, mode.height, "QX0BW")
        audio = sstv_modulator.audio("Robot B&W 8", picture, 30.0, with_vis=False)
        outputs = decoded(np.concatenate((audio, np.zeros(round(RATE_HZ)))), {"mode": "Robot B&W 8"}, "NFM")
        self.assertEqual({output.live.fields["mode"] for output in outputs}, {"Robot B&W 8"})
        ended = [each for output in outputs for each in output.pictures]
        self.assertEqual([(each.label, each.fields["found"], each.fields["vfo_mode"]) for each in ended],
                         [("Robot B&W 8", "sync", "NFM")])

    def test_waits_while_the_vfo_s_mode_carries_no_image(self) -> None:
        run = PluginRun(PLUGIN, PLUGIN.defaults(), lambda: None)
        self.addCleanup(run.stop)
        run.feed(np.zeros(BLOCK, np.int16), RATE_HZ, FREQUENCY_HZ, START_S, mode="WFM")
        deadline = time.monotonic() + 5
        while run.state != "waiting" and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual((run.state, run.why), ("waiting", "it decodes NFM, AM, SAM, USB or LSB: the VFO is in WFM"))

    def test_its_finish_keeps_the_image_being_received_cut_short(self) -> None:
        # The core calls it when it drops the decoder: Mode changed, the
        # VFO out of the plugin's modes.
        mode = sstv_modulator.MODES["Robot 36"]
        picture = sstv_modulator.picture(mode.width, mode.height, "QX0CUT")
        audio = sstv_modulator.audio("Robot 36", picture, 30.0)
        plugin = SstvPlugin(RATE_HZ, PLUGIN.defaults())
        half = len(audio) // 2 // BLOCK * BLOCK
        for start in range(0, half, BLOCK):
            output = plugin.process(block(audio, start, "NFM"))
        receiving = output.live.picture
        finished = plugin.finish()
        [ended] = finished.pictures
        self.assertEqual((ended.key, ended.started_s), (receiving.key, receiving.started_s))
        self.assertEqual({key: ended.fields[key] for key in ("complete", "frequency_hz", "vfo_mode")},
                         {"complete": False, "frequency_hz": FREQUENCY_HZ, "vfo_mode": "NFM"})
        self.assertTrue(mode.height / 3 < ended.fields["rows"] < mode.height)
        self.assertEqual([message["says"] for message in finished.messages],
                         [f"Robot 36, by its VIS, incomplete, {ended.fields['rows']} of 240 rows"])
        self.assertEqual(plugin.finish().pictures, [])

    def test_tells_the_silent_audio_during_an_image(self) -> None:
        # NFM's squelch closed for 0.6 s within the image, its rows white:
        # the image says it, the silence before and after it counting none.
        mode = sstv_modulator.MODES["Robot 36"]
        picture = sstv_modulator.picture(mode.width, mode.height, "QX0MUTE")
        audio = sstv_modulator.audio("Robot 36", picture, 25.0)
        half = len(audio) // 2
        cut = np.concatenate((np.zeros(round(RATE_HZ)), audio[:half], np.zeros(round(0.6 * RATE_HZ)),
                              audio[half:], np.zeros(round(RATE_HZ))))
        for sent, muted_s in ((cut, 0.6), (np.concatenate((audio, np.zeros(round(RATE_HZ)))), 0.0)):
            outputs = decoded(sent, mode="NFM")
            [ended] = [each for output in outputs for each in output.pictures]
            self.assertAlmostEqual(ended.fields["muted_s"], muted_s, delta=0.1)
            self.assertEqual(ended.fields["vfo_mode"], "NFM")
            receiving = [output.live.picture.fields for output in outputs if output.live.picture is not None]
            self.assertAlmostEqual(receiving[-1]["muted_s"], muted_s, delta=0.1)
            self.assertEqual(receiving[0]["muted_s"], 0.0)

    def test_an_image_goes_on_after_lost_audio(self) -> None:
        # Half a second, told 20 ms short, then 33 ms of which the clock tells almost nothing: one image, the
        # rows after each in their place.
        mode = sstv_modulator.MODES["Robot 36"]
        picture = sstv_modulator.picture(mode.width, mode.height, "QX0LOST")
        audio = sstv_modulator.audio("Robot 36", picture, 25.0, after_s=1.0)
        audio = np.delete(audio, slice(250 * BLOCK, 250 * BLOCK + round(0.033 * RATE_HZ)))
        plugin = SstvPlugin(RATE_HZ, PLUGIN.defaults())
        cut, back = 150 * BLOCK, 155 * BLOCK
        lost_s = {back: 0.48, 250 * BLOCK: 1 / 2.4e6}
        outputs = [plugin.process(block(audio, start, "NFM", lost_s.get(start, 0.0)))
                   for start in range(0, len(audio), BLOCK) if not cut <= start < back]
        [ended] = [each for output in outputs for each in output.pictures]
        self.assertEqual((ended.fields["complete"], ended.fields["lost_s"], ended.fields["muted_s"]), (True, 0.5, 0.0))
        self.assertAlmostEqual(ended.started_s, START_S + 0.5 + 0.91, delta=0.05)
        self.assertEqual({output.live.picture.key for output in outputs if output.live.picture is not None},
                         {ended.key})
        shown = sstv_modulator.expected(mode, picture).astype(float)
        errors = np.abs(ended.pixels.astype(float) - shown).mean(axis=(1, 2))
        self.assertEqual(np.flatnonzero(errors > 60.0).tolist(), [90, 91, 92, 93, 157])     # 15 s and 25 s, less 1.41

    def test_a_long_loss_ends_the_image_and_keeps_the_time(self) -> None:
        # Thirty years, for the bound: what was received is kept, and the next image starts at its time.
        lost_s = 1e9
        mode = sstv_modulator.MODES["Robot B&W 8"]
        audio = sstv_modulator.audio("Robot B&W 8", sstv_modulator.picture(mode.width, mode.height, "QX0LONG"), 25.0,
                                     after_s=1.0)
        plugin = SstvPlugin(RATE_HZ, PLUGIN.defaults())
        for start in range(0, 50 * BLOCK, BLOCK):
            output = plugin.process(block(audio, start))
        receiving = output.live.picture
        after_s = START_S + 5.0 + lost_s
        outputs = [plugin.process(block(audio, start, lost_s=0.0 if start else lost_s, start_s=after_s))
                   for start in range(0, len(audio), BLOCK)]
        [cut] = outputs[0].pictures
        self.assertEqual((cut.key, cut.started_s, cut.fields["complete"]),
                         (receiving.key, receiving.started_s, False))
        self.assertTrue(40 < cut.fields["rows"] < 60)
        [whole] = [each for output in outputs[1:] for each in output.pictures]
        self.assertTrue(whole.fields["complete"])
        self.assertEqual(whole.fields["lost_s"], 0.0)
        self.assertAlmostEqual(whole.started_s, after_s + 0.5 + 0.91, delta=0.05)

    def test_its_tuning_indicator_shows_the_audio_s_spectrum(self) -> None:
        times = np.arange(round(RATE_HZ)) / RATE_HZ
        outputs = decoded(np.sin(2 * math.pi * 1200.0 * times))
        fields = outputs[-1].live.fields
        self.assertEqual((fields["spectrum_hz"], fields["mode"]), ([1000.0, 2500.0], None))
        spectrum = fields["spectrum"]
        step_hz = RATE_HZ / sstvplugin.SPECTRUM_SIZE
        low = math.ceil(1000.0 / step_hz)
        self.assertEqual(len(spectrum), math.floor(2500.0 / step_hz) - low + 1)
        self.assertAlmostEqual((low + int(np.argmax(spectrum))) * step_hz, 1200.0, delta=step_hz)
        self.assertGreater(max(spectrum) - float(np.median(spectrum)), 30.0)
        self.assertGreaterEqual(min(spectrum), sstvplugin.SPECTRUM_FLOOR_DB)
        # Nothing being received over a tone.
        self.assertTrue(all(output.live.picture is None and not output.pictures for output in outputs))


if __name__ == "__main__":
    unittest.main()
