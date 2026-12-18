"""Tests for FLEX's decoding blocks (radiolack/plugins/flex.py) against
the FLEX test transmitter (tests/flex_modulator.py), written apart from
them: its codewords, its frames in the four modes and either polarity,
its messages of every kind, in fragments and to groups, with noise, a
carrier offset and a clock off, and noise alone."""

import unittest

import numpy as np

from radiolack.plugins import flex
from tests import flex_modulator as modulator

RATE_HZ = flex.CHANNEL_RATE_HZ
BLOCK = 3_200


def decode(scene, receiver=None, block=BLOCK, noise=True):
    """The messages that a receiver returns over a scene, then two frames
    of silence or noise; and the receiver."""
    receiver = receiver or flex.Receiver(RATE_HZ)
    receiver.keep_pages = True
    end = scene.end + round(2 * modulator.FRAME_S * RATE_HZ)
    messages = []
    for start in range(0, end, block):
        messages += receiver.process(scene.block(start, min(block, end - start), noise))
    return messages, receiver


def sent(frames, level_db=40.0, inverted=False, offset_hz=0.0, clock_ppm=0.0, messages=()):
    """A scene of one transmission of ``frames``."""
    transmission = modulator.Transmission(frames, 1_000, level_db, offset_hz, inverted, 0.0, clock_ppm, 0.3,
                                          list(messages))
    return modulator.Scene(RATE_HZ, [transmission], 5, transmission.end(RATE_HZ) + 1_000)


def found(messages):
    return {(message.capcodes, message.kind, message.text) for message in messages}


def expected(messages):
    return {(message.capcodes, message.kind, message.text) for message in messages}


def short_entry(capcode, kind, words=(), extra=0):
    return modulator.Entry(capcode + modulator.SHORT_OFFSET, kind, list(words), extra)


class CodewordTest(unittest.TestCase):
    """The transmitter's codewords, from a shift register, against the
    decoder's correction, from POCSAG's tables of syndromes."""

    def test_codewords_pass_and_errors_are_corrected(self):
        rng = np.random.default_rng(1)
        for information in [0, 0x1FFFFF, *rng.integers(0, 1 << 21, 200).tolist()]:
            word = modulator.codeword(int(information))
            self.assertEqual(flex.correct(word, 0), (word, 0))
            one = word ^ 1 << int(rng.integers(0, 32))
            self.assertIsNone(flex.correct(one, 0))
            self.assertEqual(flex.correct(one, 1), (word, 1))
            places = rng.choice(32, 2, replace=False).tolist()
            two = word ^ 1 << places[0] ^ 1 << places[1]
            self.assertIsNone(flex.correct(two, 1))
            self.assertEqual(flex.correct(two, 2), (word, 2))
            places = rng.choice(32, 3, replace=False).tolist()
            three = word ^ 1 << places[0] ^ 1 << places[1] ^ 1 << places[2]
            self.assertIsNone(flex.correct(three, 2))

    def test_the_frame_information_words_checksum(self):
        for cycle, number in ((0, 0), (14, 127), (7, 64)):
            information = modulator.frame_information(cycle, number)
            self.assertTrue(flex.checksum_ok(information))
            self.assertFalse(flex.checksum_ok(information ^ 1 << 8))

    def test_reverse32(self):
        self.assertEqual(flex.reverse32(1), 1 << 31)
        self.assertEqual(flex.reverse32(0x0000FFFF), 0xFFFF0000)
        self.assertEqual(flex.reverse32(flex.reverse32(0x12345678)), 0x12345678)


class ContentTest(unittest.TestCase):
    """A message's words, written by the transmitter, read back."""

    def test_numeric_digits(self):
        for text in ("0123456789", "1", "-U[]", "12345678901234567890123456789012345"[:34]):
            for numbered in (False, True):
                words, _ = modulator.numeric_words(text, numbered)
                self.assertEqual(flex.numeric_text(tuple(words), 10 if numbered else 2), text)

    def test_short_message(self):
        extra = modulator.short_extra("042")
        vector = modulator.vector(modulator.SHORT, extra=extra)
        self.assertEqual(flex.short_text(vector), "042")
        self.assertEqual(flex.short_text(modulator.vector(modulator.SHORT, extra=modulator.short_extra(""))), "")

    def test_characters_and_fragments(self):
        fragments = modulator.alphanumeric_fragments("ABCDEFGHIJ" * 9, 30)
        self.assertEqual(len(fragments), 3)
        texts = [flex.characters(tuple(words), index == 0) for index, words in enumerate(fragments)]
        self.assertEqual("".join(texts), "ABCDEFGHIJ" * 9)
        headers = [words[0] for words in fragments]
        self.assertEqual([header >> 11 & 3 for header in headers], [3, 0, 1])
        self.assertEqual([header >> 10 & 1 for header in headers], [1, 1, 0])

    def test_pages_of_a_phase(self):
        entries = [short_entry(1234, modulator.ALPHANUMERIC, modulator.alphanumeric_fragments("HELLO")[0]),
                   short_entry(99, modulator.SHORT, extra=modulator.short_extra("123")),
                   modulator.Entry(0x1E0001 + 5, modulator.BINARY, [1, 2])]          # a long address's
        words = modulator.phase_words(entries)
        pages = flex.phase_pages(list(words), [0] * len(words), 0.0, 1600, 2, "A", 0, 0)
        self.assertEqual([(page.capcode, page.vector_type) for page in pages], [(1234, 5), (99, 2)])
        # A codeword that failed leaves its page out, and the others whole.
        failed = list(words)
        failed[1] = None
        pages = flex.phase_pages(failed, [0] * len(words), 0.0, 1600, 2, "A", 0, 0)
        self.assertEqual([page.capcode for page in pages], [99])
        self.assertEqual(flex.phase_pages([None] + list(words[1:]), [0] * 88, 0.0, 1600, 2, "A", 0, 0), [])


class ModesTest(unittest.TestCase):
    """Every kind of message in each mode and polarity, without noise."""

    def test_each_mode_and_polarity(self):
        rng = np.random.default_rng(3)
        for mode in modulator.MODES:
            for inverted in (False, True):
                with self.subTest(mode=mode, inverted=inverted):
                    made = [modulator.single(rng) for _ in range(6)]
                    frames = modulator.frames_of(mode, made, 3, 10, rng)
                    scene = sent(frames, inverted=inverted, messages=[message for message, _ in made])
                    messages, receiver = decode(scene, noise=False)
                    self.assertEqual(found(messages), expected(message for message, _ in made))
                    self.assertEqual(receiver.frames, len(frames))
                    first = messages[0]
                    self.assertEqual((first.baud, first.levels, first.cycle, first.frame), (*mode, 3, 10))
                    self.assertEqual(first.mode, f"{mode[0]}/{mode[1]}")
                    self.assertTrue(all(message.corrected == 0 for message in messages))

    def test_every_kind(self):
        entries = [
            short_entry(1001, modulator.ALPHANUMERIC, modulator.alphanumeric_fragments("TEST ONE")[0]),
            short_entry(1002, modulator.NUMERIC, *modulator.numeric_words("5551234")),
            short_entry(1003, modulator.NUMBERED, *modulator.numeric_words("987", True)),
            short_entry(1004, modulator.SHORT, extra=modulator.short_extra("246")),
            short_entry(1005, modulator.SHORT, extra=modulator.short_extra("")),
            short_entry(1006, modulator.BINARY, [0x0ABCDE, 0x123456]),
        ]
        frame = modulator.Frame((3200, 4), 0, 0, {"C": entries})
        messages, _ = decode(sent([frame]), noise=False)
        self.assertEqual(found(messages), {
            ((1001,), "alphanumeric", "TEST ONE"), ((1002,), "numeric", "5551234"), ((1003,), "numeric", "987"),
            ((1004,), "tone", "246"), ((1005,), "tone", ""), ((1006,), "binary", "0abcde 123456")})
        self.assertEqual({message.phase for message in messages}, {"C"})

    def test_the_block_size_changes_nothing(self):
        rng = np.random.default_rng(4)
        made = [modulator.single(rng) for _ in range(5)]
        scene = sent(modulator.frames_of((1600, 4), made, 0, 0, rng), 20.0, offset_hz=1_500.0, clock_ppm=40.0)
        texts = [found(decode(scene, block=size)[0]) for size in (100, 997, 38_400)]
        self.assertEqual(texts[0], texts[1])
        self.assertEqual(texts[0], texts[2])
        self.assertEqual(texts[0], expected(message for message, _ in made))


class AssemblyTest(unittest.TestCase):
    """A message's fragments and a group's message."""

    def test_fragments_are_put_back_together(self):
        rng = np.random.default_rng(5)
        message, frames = modulator.fragmented(rng, (3200, 2), 4, 126)
        self.assertGreater(message.fragments, 1)
        messages, receiver = decode(sent(frames), noise=False)
        self.assertEqual(found(messages), {(message.capcodes, message.kind, message.text)})
        self.assertEqual(messages[0].fragments, message.fragments)
        self.assertEqual(len(receiver.pages), message.fragments)

    def test_a_missing_fragment_drops_the_message(self):
        rng = np.random.default_rng(6)
        _, frames = modulator.fragmented(rng, (1600, 2), 0, 0)
        for missing in range(len(frames)):
            with self.subTest(missing=missing):
                kept = [frame for index, frame in enumerate(frames) if index != missing]
                messages, _ = decode(sent(kept), noise=False)
                self.assertEqual(messages, [])

    def test_a_groups_message_reaches_its_capcodes(self):
        rng = np.random.default_rng(7)
        message, frames = modulator.group(rng, (1600, 4), 14, 127)    # its message in the next cycle's first frame
        messages, _ = decode(sent(frames), noise=False)
        self.assertEqual(found(messages), {(message.capcodes, message.kind, message.text)})
        self.assertEqual(len(message.capcodes), 3)
        # Without its instructions, the group's message has no capcode: nothing.
        messages, _ = decode(sent(frames[1:]), noise=False)
        self.assertEqual(messages, [])

    def test_an_assignment_expires(self):
        assembler = flex.Assembler()
        instruction = modulator.vector(modulator.INSTRUCTION, extra=5 << 3 | 2 << 10)
        assign = flex.Page(0.0, 1600, 2, "A", 0, 3, 1234 + flex.ADDRESS_OFFSET, flex.INSTRUCTION, instruction, (), 0)
        words = tuple(modulator.alphanumeric_fragments("LATE")[0])
        late = flex.Page(20.0, 1600, 2, "A", 0, 6, flex.TEMPORARY_ADDRESSES[2], flex.ALPHANUMERIC, 0, words, 0)
        self.assertEqual(assembler.pages([assign, late]), [])
        on_time = flex.Page(10.0, 1600, 2, "A", 0, 5, flex.TEMPORARY_ADDRESSES[2], flex.ALPHANUMERIC, 0, words, 0)
        messages = assembler.pages([assign, on_time])
        self.assertEqual([(message.capcodes, message.text) for message in messages], [((1234,), "LATE")])


class NoiseTest(unittest.TestCase):
    def test_messages_through_noise_offset_and_clock(self):
        rng = np.random.default_rng(8)
        for mode in modulator.MODES:
            with self.subTest(mode=mode):
                made = [modulator.single(rng) for _ in range(4)]
                frames = modulator.frames_of(mode, made, 1, 1, rng)
                scene = sent(frames, 24.0, bool(mode[1] == 4), -2_400.0, -50.0)
                messages, _ = decode(scene)
                self.assertEqual(found(messages), expected(message for message, _ in made))

    def test_noise_alone_gives_nothing(self):
        for corrections in range(flex.MAX_CORRECTIONS + 1):
            messages, receiver = decode(modulator.quiet(RATE_HZ, 20.0, 9), flex.Receiver(RATE_HZ, corrections))
            self.assertEqual(messages, [])
            self.assertEqual(receiver.pages, [])

    def test_its_settings_are_checked(self):
        with self.assertRaises(ValueError):
            flex.Receiver(44_100.0)
        with self.assertRaises(ValueError):
            flex.Receiver(RATE_HZ, 3)


if __name__ == "__main__":
    unittest.main()
