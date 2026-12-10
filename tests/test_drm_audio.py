"""DRM's audio (docs/design/later-milestones.md, section 6, pull request 4):
the audio super frames, the text message, the concealment, libfaad's AAC
and FFmpeg's xHE-AAC configuration, against the test transmitter's
writers (tests/drm_modulator.py). The libraries' tests are skipped where
they are missing: libfaad2's `libfaad_drm.so.2`, and FFmpeg 7.1 or later
for xHE-AAC."""

from __future__ import annotations

import unittest

import numpy as np

from radiolack.drm import aac, audio, usac
from radiolack.drm.receiver import MultiplexFrame, Receiver
from radiolack.drm.sdc import Audio, Multiplex, Sdc, Stream
from radiolack.drm.text import TextMessage
from tests import drm_modulator as modulator
from tests.test_drm import COMPILER, viterbi


def faad_missing() -> str | None:
    try:
        aac.load()
    except aac.Unavailable as error:
        return str(error)
    return None


def ffmpeg_missing() -> str | None:
    try:
        usac.load()
    except usac.Unsupported as error:
        return str(error)
    return None


FAAD_MISSING = faad_missing()
FFMPEG_MISSING = ffmpeg_missing()


def frame_of(stream: bytes, entity: Audio, bytes_a: int = 0) -> MultiplexFrame:
    multiplex = Multiplex(0, 1, (Stream(bytes_a, len(stream) - bytes_a),))
    return MultiplexFrame([stream], None, Sdc(0, multiplex, {}, {entity.short_id: entity}), None)


def entity(coding: int = 0, sbr: bool = False, mode: int = 0, rate: int = 3, text: bool = False,
           config: bytes = b"") -> Audio:
    return Audio(short_id=0, stream=0, coding=coding, sbr=sbr, mode=mode, rate=rate, text=text,
                 enhancement=False, coder_field=0, config=config)


class AacSuperframeTest(unittest.TestCase):

    def frames(self, count: int, sizes: list[int]) -> list[bytes]:
        rng = np.random.default_rng(count)
        return [bytes(rng.integers(0, 256, size, dtype=np.uint8)) for size in sizes]

    def check(self, count: int, length: int, bytes_a: int = 0):
        frames = self.frames(count, [40 + 3 * n for n in range(count)])
        superframe = modulator.aac_superframe(frames, length, bytes_a)
        found = audio.aac_frames(superframe, bytes_a, count)
        self.assertEqual(len(found), count)
        for sent, got in zip(frames, found):
            self.assertEqual(got[:len(sent)], sent)
            self.assertEqual(got[len(sent):], bytes(len(got) - len(sent)))
        self.assertEqual(sum(map(len, found)), length - (12 * (count - 1) + 7) // 8)

    def test_equal_protection(self):
        self.check(10, 1044)
        self.check(5, 700)

    def test_unequal_protection(self):
        self.check(10, 1044, bytes_a=14 + 10 * 13)
        self.check(5, 700, bytes_a=6 + 5 * 9)

    def test_borders_beyond_4095_bytes(self):
        self.check(10, 9000)

    def test_borders_that_do_not_add_up(self):
        superframe = bytearray(modulator.aac_superframe(self.frames(5, [50] * 5), 400))
        superframe[0:2] = b"\xff\xf0"        # a first border beyond the payload's end, taken as 4095
        self.assertIsNone(audio.aac_frames(bytes(superframe[:300]), 0, 5))
        self.assertIsNone(audio.aac_frames(b"\x00" * 6, 0, 5))


class AacBordersTest(unittest.TestCase):
    """Super frames written by hand."""

    def test_a_superframe_splits_at_its_borders(self):
        # Five frames of 3, 4, 2, 5 and 6 bytes, equal protection: four
        # borders of 12 bits (6 bytes), five CRCs, then the frames.
        borders = "".join(format(end, "012b") for end in (3, 7, 9, 14))
        head = int(borders, 2).to_bytes(6, "big")
        crcs = bytes([0xA0, 0xA1, 0xA2, 0xA3, 0xA4])
        body = bytes(range(20))
        frames = audio.aac_frames(head + crcs + body, 0, 5)
        self.assertEqual(frames, [bytes([0xA0, 0, 1, 2]), bytes([0xA1, 3, 4, 5, 6]), bytes([0xA2, 7, 8]),
                                  bytes([0xA3, 9, 10, 11, 12, 13]), bytes([0xA4, 14, 15, 16, 17, 18, 19])])

    def test_the_more_protected_bytes_come_first(self):
        # Two frames of 3 and 4 bytes, one of each more protected: a border
        # of 12 bits and 4 of padding, then each frame's first byte and CRC.
        head = (3 << 4).to_bytes(2, "big")
        data = head + bytes([10, 0xC0, 20, 0xC1]) + bytes([11, 12, 21, 22, 23])
        self.assertEqual(audio.aac_frames(data, 2 + 4, 2), [bytes([0xC0, 10, 11, 12]),
                                                                bytes([0xC1, 20, 21, 22, 23])])

    def test_borders_that_do_not_add_up_give_none(self):
        borders = "".join(format(end, "012b") for end in (3, 2, 9, 14))
        self.assertEqual(audio.aac_frames(int(borders, 2).to_bytes(6, "big") + bytes(25), 0, 5), None)


class TextMessageTest(unittest.TestCase):

    def feed(self, text: TextMessage, pieces: list[bytes]) -> None:
        for piece in pieces:
            text.take(piece)

    def test_a_message_of_several_segments(self):
        text = TextMessage()
        message = "A test message that takes three segments: é."
        self.feed(text, [b"\x12\x34\x56\x78"] + modulator.text_pieces(message))
        self.assertEqual(text.message, message)

    def test_a_segment_whose_crc_fails_waits_for_the_next_turn(self):
        text = TextMessage()
        pieces = modulator.text_pieces("Twenty characters!! and more")
        broken = list(pieces)
        broken[2] = bytes([broken[2][0] ^ 1]) + broken[2][1:]
        self.feed(text, broken)
        self.assertIsNone(text.message)
        self.feed(text, pieces)
        self.assertEqual(text.message, "Twenty characters!! and more")

    def test_a_new_message_takes_the_place_of_the_old(self):
        text = TextMessage()
        self.feed(text, modulator.text_pieces("The first message, long enough", toggle=0))
        self.feed(text, modulator.text_pieces("The second", toggle=1)[:2])
        self.assertEqual(text.message, "The first message, long enough")
        self.feed(text, modulator.text_pieces("The second", toggle=1))
        self.assertEqual(text.message, "The second")

    def test_the_clear_command(self):
        text = TextMessage()
        self.feed(text, modulator.text_pieces("Shown"))
        bits = [0, 1, 1, 1] + modulator.to_bits(0b0001, 4) + [1, 1, 1, 1] + [0] * 4    # command: clear
        segment = modulator.bits_bytes(bits + modulator.crc_bits(bits, 16, modulator.CRC16_TAPS))
        self.feed(text, [b"\xff" * 4, segment])
        self.assertEqual(text.message, "")

    def test_reset_drops_the_segment_under_way(self):
        text = TextMessage()
        pieces = modulator.text_pieces("Lost")
        self.feed(text, pieces[:1])
        text.reset()
        self.feed(text, pieces[1:])
        self.assertIsNone(text.message)


class XheaacSuperframeTest(unittest.TestCase):

    def stream(self, seed: int, count: int, length: int) -> tuple[list[bytes], list[bytes]]:
        rng = np.random.default_rng(seed)
        units = [bytes(rng.integers(0, 256, int(size), dtype=np.uint8)) for size in rng.integers(1, 90, count)]
        writer = modulator.XheaacSuperframes(length)
        for unit in units:
            writer.add(modulator.xheaac_frame(unit))
        superframes = []
        while True:
            try:
                superframes.append(writer.next())
            except AssertionError:
                return units, superframes

    def test_frames_across_super_frames_with_delayed_borders(self):
        delayed = 0
        for seed in range(6):
            units, superframes = self.stream(seed, 300, 97)
            frames = audio.XheaacFrames()
            found = [unit for superframe in superframes for unit in frames.take(superframe)]
            self.assertEqual(found, units[:len(found)])
            self.assertGreater(len(found), 250)
            delayed += sum(int.from_bytes(sf[-2:], "big") >> 4 >= 0xFFE for sf in superframes)
        self.assertGreater(delayed, 0)

    def test_a_frame_whose_crc_fails(self):
        units, superframes = self.stream(1, 60, 97)
        broken = bytearray(superframes[3])
        broken[10] ^= 0x40
        superframes[3] = bytes(broken)
        frames = audio.XheaacFrames()
        found = [unit for superframe in superframes for unit in frames.take(superframe)]
        self.assertEqual(sum(unit is None for unit in found), 1)
        for sent, unit in zip(units, found):
            if unit is not None:
                self.assertEqual(unit, sent)

    def test_a_header_whose_crc_fails_counts_from_the_directory(self):
        units, superframes = self.stream(2, 60, 97)
        superframes = [bytes([superframe[0], superframe[1] ^ 0xFF]) + superframe[2:] for superframe in superframes]
        frames = audio.XheaacFrames()
        found = [unit for superframe in superframes for unit in frames.take(superframe)]
        self.assertNotIn(None, found)
        self.assertEqual(found, units[:len(found)])

    def test_a_super_frame_lost_starts_again_at_the_next_border(self):
        units, superframes = self.stream(3, 80, 97)
        frames = audio.XheaacFrames()
        found = []
        for n, superframe in enumerate(superframes):
            if n == 5:
                found.extend(frames.take(b"\x00" * 50 + b"\xff\xff"))
            else:
                found.extend(frames.take(superframe))
        good = [unit for unit in found if unit is not None]
        self.assertTrue(set(good) <= set(units))
        self.assertGreater(len(good), 60)
        self.assertEqual(good, sorted(good, key=units.index))


    def test_a_frame_longer_than_any_is_dropped(self):
        units, superframes = self.stream(4, 40, 97)
        frames = audio.XheaacFrames()
        empty = modulator.bits_bytes([0] * 8 + modulator.crc_bits([0] * 8, 8, modulator.CRC8_TAPS))
        found = frames.take(superframes[0])
        for _ in range(40):
            found += frames.take(empty + bytes(95))
        self.assertEqual(found[-1:], [None])
        self.assertEqual(found.count(None), 1)


class ConcealmentTest(unittest.TestCase):

    def test_fade_out_silence_and_fade_in(self):
        concealment = audio.Concealment()
        loud = np.ones((100, 2), np.float32)
        first = concealment.good(loud)
        self.assertEqual(first[0, 0], 0.0)
        self.assertEqual(first[-1, 0], 1.0)
        self.assertEqual(concealment.good(loud)[0, 0], 1.0)
        out = concealment.bad(None)
        self.assertEqual(out.shape, (100, 2))
        self.assertEqual(out[0, 0], 1.0)
        self.assertEqual(out[-1, 0], 0.0)
        self.assertFalse(np.any(concealment.bad(80)))
        self.assertEqual(concealment.bad(80).shape, (80, 2))
        self.assertEqual(concealment.good(loud)[0, 0], 0.0)

    def test_nothing_heard_yet(self):
        self.assertEqual(audio.Concealment().bad(None).shape, (0, 2))


@unittest.skipIf(FAAD_MISSING, FAAD_MISSING)
class AacTest(unittest.TestCase):

    def test_silent_frames(self):
        library = aac.load()
        for rate, stereo in ((12000, False), (24000, False), (24000, True)):
            decoder = aac.Decoder(library, aac.Setting(rate, False, 2 if stereo else 0))
            frame = modulator.silent_aac_frame(stereo) + bytes(20)
            self.assertEqual(decoder.decode(frame).shape, (0, 2))
            samples = decoder.decode(frame)
            self.assertEqual(samples.shape, (960, 2))
            self.assertEqual(samples.dtype, np.float32)
            self.assertFalse(np.any(samples))
            broken = bytes([frame[0] ^ 1]) + frame[1:]
            self.assertIsNone(decoder.decode(broken))
            decoder.close()
            decoder.close()

    def test_settings(self):
        self.assertEqual(aac.Setting(24000, True, 1).output_rate, 48000)
        with self.assertRaises(ValueError):
            aac.Decoder(aac.load(), aac.Setting(48000, False, 0))
        with self.assertRaises(ValueError):
            aac.Decoder(aac.load(), aac.Setting(24000, False, 1))

    def test_a_missing_library(self):
        with self.assertRaisesRegex(aac.Unavailable, "libfaad2"):
            aac.load("libradiolack-missing.so.0")


class UsacConfigTest(unittest.TestCase):
    """The AudioSpecificConfig that FFmpeg takes, from DRM's fields."""

    @staticmethod
    def static(frame_length: int = 0, sbr: list[int] | None = None, stereo_config: int | None = None,
               temp_shape: int = 1, extensions: int = 0, config_extension: bool = False) -> bytes:
        bits = modulator.to_bits(frame_length, 2) + [1]                 # noiseFilling
        if sbr is not None:
            bits += sbr + modulator.to_bits(5, 4) + modulator.to_bits(9, 4) + [1, 1]
            bits += [0, 1] + [0] + [0, 1]                                # dflt_header_extra1
            bits += [0, 1] + [1, 0] + [1] + [1]                          # dflt_header_extra2
        if stereo_config is not None:
            bits += modulator.to_bits(stereo_config, 2)
            if stereo_config:
                bits += modulator.to_bits(2, 3) + modulator.to_bits(0, 3) + [temp_shape] + [0, 0] + [0]
                if stereo_config >= 2:
                    bits += modulator.to_bits(7, 5) + [0]
        bits += modulator.to_bits(extensions, 2)
        for _ in range(extensions):
            bits += modulator.to_bits(0, 4) + modulator.to_bits(0, 4) + [0] + [0]     # fill element
        bits += [int(config_extension)]
        if config_extension:
            bits += modulator.to_bits(0, 2) + modulator.to_bits(0, 4) + modulator.to_bits(0, 4)   # one fill
        return modulator.bits_bytes(bits)

    def test_mono_without_sbr(self):
        config = usac.audio_specific_config(self.static(), 1, 0)
        # AOT 42 escaped, index 9 (12 kHz), one channel; the rate escaped as 12000, 1024 samples, mono,
        # one element, a single channel with noise filling, no extension.
        self.assertEqual(config.audio_specific_config.hex(), "f9523f002ee0210100")
        self.assertEqual((config.rate, config.stereo, config.parametric), (12000, False, False))

    def test_drm_rates(self):
        for code, rate in usac.RATES.items():
            self.assertEqual(usac.audio_specific_config(self.static(), code, 0).rate, rate)

    def test_refusals(self):
        with self.assertRaisesRegex(usac.Unsupported, "reserved"):
            usac.audio_specific_config(self.static(), 1, 1)
        with self.assertRaisesRegex(usac.Unsupported, "ends too early"):
            usac.audio_specific_config(b"", 1, 0)
        with self.assertRaisesRegex(usac.Unsupported, "ends too early"):
            usac.audio_specific_config(self.static(2, sbr=[0, 0, 0])[:1], 1, 0)

    def test_parametric_stereo_is_flagged(self):
        config = usac.audio_specific_config(self.static(2, sbr=[0, 0, 0], stereo_config=1), 4, 2)
        self.assertTrue(config.parametric)
        config = usac.audio_specific_config(self.static(2, sbr=[0, 0, 0], stereo_config=0), 4, 2)
        self.assertFalse(config.parametric)

    @unittest.skipIf(FFMPEG_MISSING, FFMPEG_MISSING)
    def test_ffmpeg_reads_each_configuration_whole(self):
        # SBR at 2:1, the one ratio that FFmpeg 7.1 decodes.
        library = usac.load()
        cases = [(self.static(), 0), (self.static(extensions=2, config_extension=True), 0),
                 (self.static(2, sbr=[0, 0, 0]), 0), (self.static(2, sbr=[0, 0, 0], extensions=1), 0),
                 (self.static(stereo_config=None), 2), (self.static(2, sbr=[0, 0, 0], stereo_config=0), 2),
                 (self.static(2, sbr=[0, 0, 0], stereo_config=1, temp_shape=1), 2),
                 (self.static(2, sbr=[0, 0, 0], stereo_config=2, extensions=1), 2)]
        for static, mode in cases:
            config = usac.audio_specific_config(static, 4, mode)
            decoder = usac.Decoder(library, config)
            decoder.close()
            decoder.close()

    @unittest.skipIf(FFMPEG_MISSING, FFMPEG_MISSING)
    def test_ffmpeg_reads_the_enhanced_sbr_flags_where_they_are(self):
        # FFmpeg 7.1 refuses the enhanced SBR's tools: its refusal shows that it reads the flags where
        # the configuration puts them.
        library = usac.load()
        for flags in ([1, 0, 0], [0, 1, 0], [0, 0, 1]):
            config = usac.audio_specific_config(self.static(2, sbr=flags), 4, 0)
            try:
                usac.Decoder(library, config).close()
            except usac.Unsupported:
                continue
            self.skipTest("this FFmpeg decodes the enhanced SBR")


class AudioDecoderTest(unittest.TestCase):

    def test_reserved_coding(self):
        decoder = audio.AudioDecoder()
        self.assertIsNone(decoder.take(frame_of(bytes(100), entity(coding=1))))
        self.assertEqual(decoder.status.unsupported, "audio coding not supported")

    def test_mode_e_rate(self):
        decoder = audio.AudioDecoder()
        self.assertIsNone(decoder.take(frame_of(bytes(100), entity(rate=5))))
        self.assertIn("mode E", decoder.status.unsupported)
        self.assertEqual(decoder.status.coding, "AAC")

    def test_libfaad_missing(self):
        def missing():
            raise aac.Unavailable("DRM's AAC audio needs the libfaad2 package")
        decoder = audio.AudioDecoder(load_aac=missing)
        self.assertIsNone(decoder.take(frame_of(bytes(100), entity())))
        self.assertIn("libfaad2", decoder.status.unsupported)

    def test_ffmpeg_missing(self):
        def missing():
            raise usac.Unsupported("xHE-AAC needs FFmpeg 7.1 or later")
        decoder = audio.AudioDecoder(load_usac=missing)
        self.assertIsNone(decoder.take(frame_of(bytes(100), entity(coding=3, rate=4,
                                                                   config=UsacConfigTest.static()))))
        self.assertEqual(decoder.status.coding, "xHE-AAC")
        self.assertIn("FFmpeg", decoder.status.unsupported)

    def test_no_audio_entity_yet(self):
        frame = MultiplexFrame([bytes(10)], None, Sdc(0, None), None)
        self.assertIsNone(audio.AudioDecoder().take(frame))

    @unittest.skipIf(FAAD_MISSING, FAAD_MISSING)
    def test_aac_with_text_and_a_broken_super_frame(self):
        decoder = audio.AudioDecoder()
        pieces = modulator.text_pieces("Text")
        for n in range(8):
            superframe = modulator.aac_superframe([modulator.silent_aac_frame()] * 10, 300)
            if n == 4:
                superframe = b"\xff\xff" + superframe[2:]
            pcm = decoder.take(frame_of(superframe + pieces[n % len(pieces)], entity(text=True)))
            self.assertEqual(pcm.rate, 24000)
            self.assertEqual(len(pcm.samples), 9 * 960 if n == 0 else 9600)
        self.assertEqual(decoder.status.frames, 70)
        self.assertEqual(decoder.status.frames_bad, 10)
        self.assertEqual(decoder.status.text, "Text")
        self.assertIsNone(decoder.status.unsupported)
        self.assertEqual(decoder.lost(2).samples.shape, (19200, 2))
        decoder.close()

    def test_frames_lost_before_any_audio(self):
        self.assertIsNone(audio.AudioDecoder().lost(3))

    @unittest.skipIf(FFMPEG_MISSING, FFMPEG_MISSING)
    def test_xheaac_frames_reach_ffmpeg(self):
        writer = modulator.XheaacSuperframes(200)
        rng = np.random.default_rng(5)
        for _ in range(40):
            writer.add(modulator.xheaac_frame(bytes(rng.integers(0, 256, 60, dtype=np.uint8))))
        decoder = audio.AudioDecoder()
        for _ in range(8):
            decoder.take(frame_of(writer.next(), entity(coding=3, rate=4, config=UsacConfigTest.static())))
        self.assertEqual(decoder.status.coding, "xHE-AAC")
        self.assertEqual(decoder.status.rate, 24000)
        self.assertGreater(decoder.status.frames + decoder.status.frames_bad, 20)
        decoder.close()


@unittest.skipIf(FAAD_MISSING, FAAD_MISSING)
@unittest.skipIf(COMPILER is None, "no C compiler")
class ReceivedAudioTest(unittest.TestCase):
    """The test transmitter's AAC and text, through a channel, the
    receiver and the audio decoder."""

    def test_aac_and_text(self):
        message = "Test transmitter"
        pieces = modulator.text_pieces(message)
        sent = iter(range(10 ** 6))

        def source():
            n = next(sent)
            superframe = modulator.aac_superframe([modulator.silent_aac_frame()] * 10, 1044)
            return [superframe + pieces[n % len(pieces)]]

        service = modulator.Service(audio=modulator.AudioEntity(sbr=False, mode=0, rate=3, text=True), source=source)
        samples = modulator.Channel(snr_db=20, frequency_hz=40.0).apply(modulator.Transmitter(service).samples(9))
        receiver = Receiver(viterbi(), iterations=1)
        decoder = audio.AudioDecoder()
        heard = 0
        for start in range(0, len(samples), 4800):
            for frame in receiver.feed(samples[start:start + 4800]):
                pcm = decoder.take(frame)
                heard += len(pcm.samples)
        self.assertEqual(decoder.status.text, message)
        self.assertEqual(decoder.status.frames_bad, 0)
        self.assertGreater(decoder.status.frames, 50)
        self.assertEqual(heard, 960 * (decoder.status.frames - 1))


if __name__ == "__main__":
    unittest.main()
