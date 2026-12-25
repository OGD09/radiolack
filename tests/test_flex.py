"""Tests for FLEX's decoding blocks (radiolack/plugins/flex.py) against
the FLEX test transmitter (tests/flex_modulator.py), written apart from
them: its codewords, its frames in the four modes and either polarity,
its messages of every kind, in fragments and to groups, with noise, a
carrier offset and a clock off, samples lost, and noise alone."""

import unittest
from unittest import mock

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

    def test_the_checksum(self):
        # The Frame Information Word's, the Block Information Word's and the vectors' (M.584-2, Annex 2, 1.4.1).
        words = [modulator.frame_information(cycle, number) for cycle, number in ((0, 0), (14, 127), (7, 64))]
        words += [modulator.block_information(vectors) for vectors in (1, 5, 44)]
        words += [modulator.vector(modulator.ALPHANUMERIC, 3, 40),
                  modulator.vector(modulator.SHORT, extra=modulator.short_extra("123"))]
        for information in words:
            with self.subTest(information=hex(information)):
                self.assertTrue(flex.checksum_ok(information))
                self.assertFalse(flex.checksum_ok(information ^ 1 << 8))
        # An idle block's codewords pass the code, never the checksum.
        for idle in (0, 0x1FFFFF):
            self.assertEqual(flex.correct(modulator.codeword(idle)), (modulator.codeword(idle), 0))
            self.assertFalse(flex.checksum_ok(idle))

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

    def test_a_word_whose_checksum_fails_leaves_its_pages_out(self):
        entries = [short_entry(1234, modulator.ALPHANUMERIC, modulator.alphanumeric_fragments("HELLO")[0]),
                   short_entry(99, modulator.SHORT, extra=modulator.short_extra("123"))]
        words = modulator.phase_words(entries)
        vectors = 1 + len(entries)
        for place, kept in ((0, []), (vectors, [99]), (vectors + 1, [1234])):
            for bit in (0, 9, 20):
                with self.subTest(place=place, bit=bit):
                    wrong = list(words)
                    wrong[place] ^= 1 << bit        # a codeword whose code passes, its content another
                    pages = flex.phase_pages(wrong, [0] * 88, 0.0, 1600, 2, "A", 0, 0)
                    self.assertEqual([page.capcode for page in pages], kept)

    def test_a_message_s_own_check(self):
        # Sums made by hand from SPRA193's 2.2.2, 2.4.1 and 2.5.1, apart from both programs: 128, whose two
        # highest of eight bits make 2; 252 + 255 + 31, 26 in eight bits; 24, then 255 + 255 + 31 more.
        for kind, vector, words in ((modulator.NUMERIC, 0xD << 17, (0x000083,)),
                                    (modulator.NUMERIC, 0x5 << 17, (0x1FFFFE,)),
                                    (modulator.ALPHANUMERIC, 0, (0x1800 | 458, 0x1FFFFF)),
                                    (flex.SECURE, 0, (0x1800 | 458, 0x1FFFFF))):
            with self.subTest(kind=kind, words=words):
                self.assertTrue(flex.message_ok(kind, vector, words))
                for bit in range(21):
                    self.assertFalse(flex.message_ok(kind, vector, (*words[:-1], words[-1] ^ 1 << bit)))
        self.assertFalse(flex.message_ok(modulator.NUMERIC, 0xF << 17, (0x000083,)))
        self.assertTrue(flex.message_ok(modulator.BINARY, 0, (1, 2)))      # its check is not read

    def test_a_vector_that_gives_its_message_no_word_leaves_its_page_out(self):
        # Stopped the plugin before (IndexError): an alphanumeric message without its header word.
        secure = 0
        for kind in (secure, modulator.ALPHANUMERIC, modulator.BINARY):
            with self.subTest(kind=kind):
                entries = [short_entry(1234, kind),
                           short_entry(99, modulator.SHORT, extra=modulator.short_extra("1-2"))]
                words = modulator.phase_words(entries)
                self.assertTrue(flex.checksum_ok(words[3]))
                pages = flex.phase_pages(words, [0] * 88, 0.0, 1600, 2, "A", 0, 0)
                self.assertEqual([page.capcode for page in pages], [99])
                self.assertEqual([message.text for message in flex.Assembler().pages(pages)], ["1-2"])


class ModesTest(unittest.TestCase):
    """Every kind of message in each mode and polarity, without noise."""

    def test_the_transmitter_s_idle_blocks(self):
        # Reversals of the outer levels at 1600 bit/s in every mode (M.584-2, Annex 2, 1.1), which give nothing.
        for mode in modulator.MODES:
            with self.subTest(mode=mode):
                frame = modulator.Frame(mode, 0, 0)
                levels, lengths = frame.levels()
                last = np.repeat(levels, np.round(lengths * 2).astype(int))[-2 * 256:]      # in 3200ths of a second
                self.assertEqual(last.tolist(), [1.0, 1.0, -1.0, -1.0] * 128)
                messages, receiver = decode(sent([frame]), noise=False)
                self.assertEqual((messages, receiver.pages, receiver.frames), ([], [], 1))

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

    def test_a_block_longer_than_the_samples_kept(self):
        rng = np.random.default_rng(14)
        frames, made = [], []
        for number in range(5):
            made.append(modulator.single(rng))
            frames += modulator.frames_of((1600, 2), made[-1:], 0, number, rng)
        scene = sent(frames)
        messages, _ = decode(scene, block=scene.end + round(4 * modulator.FRAME_S * RATE_HZ), noise=False)
        self.assertEqual([(message.capcodes, message.text) for message in messages],
                         [(message.capcodes, message.text) for message, _ in made])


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

    @staticmethod
    def assignment(capcode, frame, target, address=2, time_s=None):
        """A page of ``frame`` that assigns a temporary address, by its
        number, to ``capcode`` for frame ``target``."""
        instruction = modulator.vector(modulator.INSTRUCTION, extra=target << 3 | address << 10)
        return flex.Page(1.875 * frame if time_s is None else time_s, 1600, 2, "A", 0, frame,
                         capcode + flex.ADDRESS_OFFSET, flex.INSTRUCTION, instruction, (), 0)

    @staticmethod
    def to_group(text, frame, address=2, time_s=None):
        """The page of ``frame`` to a temporary address, by its number."""
        words = tuple(modulator.alphanumeric_fragments(text)[0])
        return flex.Page(1.875 * frame if time_s is None else time_s, 1600, 2, "A", 0, frame,
                         flex.TEMPORARY_ADDRESSES[address], flex.ALPHANUMERIC, 0, words, 0)

    def read(self, *frames):
        """The capcodes and texts of the messages that an assembler makes
        of ``frames``, each a list of pages."""
        assembler = flex.Assembler()
        return [(message.capcodes, message.text) for pages in frames for message in assembler.pages(pages)]

    def test_an_assignment_is_for_its_frame_and_expires(self):
        assign = self.assignment(1234, 3, 5)
        self.assertEqual(self.read([assign], [self.to_group("ON TIME", 5)]), [((1234,), "ON TIME")])
        # The frame named has gone by: the message is another group's, whose assignment was missed.
        self.assertEqual(self.read([assign], [self.to_group("LATE", 6)]), [])
        self.assertEqual(self.read([assign], [self.to_group("EARLY", 4)]), [])
        # An hour later, the same frame again.
        self.assertEqual(self.read([assign], [self.to_group("AN HOUR LATER", 5, time_s=3_609.4)]), [])

    def test_two_groups_share_a_temporary_address(self):
        # Sixteen temporary addresses serve every group: each message reaches the capcodes assigned for its frame.
        self.assertEqual(self.read([self.assignment(1, 0, 8), self.assignment(2, 0, 8)],
                                   [self.assignment(3, 1, 9), self.assignment(4, 1, 9)],
                                   [self.to_group("FOR ONE AND TWO", 8)], [self.to_group("FOR THREE AND FOUR", 9)]),
                         [((1, 2), "FOR ONE AND TWO"), ((3, 4), "FOR THREE AND FOUR")])
        # Another group's message before its own, whose assignment was missed, takes nobody's.
        self.assertEqual(self.read([self.assignment(1, 0, 8)], [self.to_group("OF OTHERS", 6)],
                                   [self.to_group("FOR ONE", 8)]), [((1,), "FOR ONE")])

    def test_a_message_s_own_check_on_another_encoder_s_messages(self):
        # The vectors and words of Tinyflex's sample frames (github.com/Theldus/tinyflex, tests/*_output.bin, at commit
        # e0496db6babf33b0ae2bf50ea198dbd72fe19c03, public domain under the Unlicense), an encoder that cites FLEX's
        # specification, apart from SPRA193 and from the test transmitter. The frames' addresses, 1234567 and
        # 123456789, placeholders, are left out.
        for name, kind, vector, words in (
                ("7digit_output", flex.ALPHANUMERIC, 0x1C1D4,
                 (0x1A94, 0x10647D, 0x825C3, 0x116454, 0x132820, 0x116741, 0xC1D4)),
                ("9digit_output", flex.ALPHANUMERIC, 0x202DE,
                 (0x18A9, 0x106402, 0x1265C3, 0x823CE, 0x827D4, 0x116454, 0x1063A0, 0xE2D4)),
                ("7digit_numeric_output", flex.NUMERIC_STANDARD, 0x1001B2, (0x150C85,)),
                ("9digit_numeric_output", flex.NUMERIC_STANDARD, 0x642B8, (0x159E24, 0x182468))):
            with self.subTest(name):
                self.assertTrue(flex.checksum_ok(vector))
                self.assertTrue(flex.message_ok(kind, vector, words))
                self.assertFalse(flex.message_ok(kind, vector, (*words[:-1], words[-1] ^ 1 << 9)))

    def test_a_message_whose_own_check_fails_is_dropped_and_counted(self):
        numeric, check = modulator.numeric_words("0123456789")
        entries = [short_entry(1, modulator.ALPHANUMERIC, modulator.alphanumeric_fragments("HELLO")[0]),
                   short_entry(2, modulator.NUMERIC, numeric, check), short_entry(3, modulator.BINARY, [1, 2])]
        for wrong, texts, refused in ((None, ["HELLO", "0123456789", "000001 000002"], 0),
                                      (0, ["0123456789", "000001 000002"], 1), (1, ["HELLO", "000001 000002"], 1),
                                      (2, ["HELLO", "0123456789", "000001 000003"], 0)):
            with self.subTest(wrong=wrong):
                sent_so = [short_entry(entry.address - modulator.SHORT_OFFSET, entry.kind,
                                       [*entry.words[:-1], entry.words[-1] ^ (index == wrong)], entry.extra)
                           for index, entry in enumerate(entries)]
                assembler = flex.Assembler()
                pages = flex.phase_pages(modulator.phase_words(sent_so), [0] * 88, 0.0, 1600, 2, "A", 0, 0)
                self.assertEqual([message.text for message in assembler.pages(pages)], texts)
                # The binary message's check is not read: it is not among those checked.
                self.assertEqual((assembler.refused, assembler.checked), (refused, 2))

    def test_a_fragment_whose_check_fails_drops_its_message_counted_once(self):
        fragments = modulator.alphanumeric_fragments("ABCDEFGHIJ" * 9, 30)
        for wrong in range(3):
            with self.subTest(wrong=wrong):
                assembler = flex.Assembler()
                for frame, words in enumerate(fragments):
                    words = tuple(word ^ (index == 1 and frame == wrong) << 9 for index, word in enumerate(words))
                    self.assertEqual(assembler.pages([flex.Page(1.875 * frame, 1600, 2, "A", 0, frame, 40_000,
                                                                flex.ALPHANUMERIC, 0, words, 0)]), [])
                self.assertEqual((assembler.refused, assembler.checked), (1, 1))
        # A group's whose assignment was missed had no message to give.
        page = self.to_group("OF OTHERS", 5)
        assembler = flex.Assembler()
        assembler.pages([flex.Page(page.time_s, 1600, 2, "A", 0, 5, page.address, page.vector_type, 0,
                                   (page.words[0] ^ 1, *page.words[1:]), 0)])
        self.assertEqual((assembler.refused, assembler.checked), (0, 0))

    def test_a_message_longer_than_any_is_dropped(self):
        message, frames = modulator.fragmented(np.random.default_rng(16), (1600, 2), 0, 0)
        pages = [flex.Page(1.875 * frame.number, 1600, 2, "A", 0, frame.number, entry.address, entry.kind, 0,
                           tuple(entry.words), 0) for frame in frames for entry in frame.phases["A"]]
        words = sum(len(page.words) for page in pages)
        for most, expected_texts in ((words, [message.text]), (words - 1, [])):
            with self.subTest(most=most), mock.patch.object(flex, "MESSAGE_WORDS_MAX", most):
                self.assertEqual([text for _, text in self.read(*([page] for page in pages))], expected_texts)


class LossTest(unittest.TestCase):
    """Samples missing in the stream, told by ``restart``."""

    BEGINS = 1_000 + round(0.04 * RATE_HZ)              # the sample where ``sent``'s first frame begins
    FRAME = round(modulator.FRAME_S * RATE_HZ)
    MARKER_S = 32 / modulator.SYNC_BAUD                 # a message's time, its frame's first rate word's

    def received(self, frames, first, missing):
        """The messages of ``frames``, ``missing`` samples left out of
        their scene from sample ``first``, the receiver and the scene."""
        scene = sent(frames)
        receiver = flex.Receiver(RATE_HZ)
        messages = receiver.process(scene.block(0, first, noise=False))
        messages += receiver.restart(missing)
        start = first + missing
        messages += receiver.process(scene.block(start, scene.end + round(RATE_HZ) - start, noise=False))
        return messages, receiver, scene

    def test_a_loss_drops_what_it_cuts_alone(self):
        text = "A MESSAGE LONG ENOUGH TO GO ON IN THE BLOCKS THAT FOLLOW THE LOSS"
        for mode in modulator.MODES:
            names = modulator.Frame(mode, 0, 0).phase_names()
            # In each phase of each frame, a tone and a word within the first two blocks, a message beyond.
            frames = [modulator.Frame(mode, 0, number, {
                name: [short_entry(1000 * number + 10 * place, modulator.SHORT, extra=modulator.short_extra("")),
                       short_entry(1000 * number + 10 * place + 1, modulator.ALPHANUMERIC,
                                   modulator.alphanumeric_fragments("A WORD")[0]),
                       short_entry(1000 * number + 10 * place + 2, modulator.ALPHANUMERIC,
                                   modulator.alphanumeric_fragments(text)[0])]
                for place, name in enumerate(names, 1)}) for number in range(3)]
            data = self.BEGINS + self.FRAME + round((0.090 + modulator.SYNC2_S) * RATE_HZ)     # the second's
            block = round(0.160 * RATE_HZ)
            for cut, missing, kept in ((data - 1_000, 7, ()), (data + block // 2, 24, ()),
                                       (data + 2 * block + 100, 1, (0, 1)), (data + 2 * block + 3_000, 20_000, (0, 1)),
                                       (data + 7 * block, 3_840, (0, 1, 2)), (data + 7 * block, 40_000, (0, 1, 2))):
                with self.subTest(mode=mode, cut=cut, missing=missing):
                    messages, receiver, scene = self.received(frames, cut, missing)
                    third = (0, 1, 2) if missing < 40_000 else ()       # the third frame's beginning lost too
                    self.assertEqual(sorted((message.capcodes[0], message.text) for message in messages),
                                     [(1000 * number + 10 * place + each, ("", "A WORD", text)[each])
                                      for number, these in enumerate(((0, 1, 2), kept, third))
                                      for place in range(1, len(names) + 1) for each in these])
                    # Their times count the samples missing.
                    for message in messages:
                        self.assertAlmostEqual(message.time_s, (self.BEGINS + message.frame * self.FRAME) / RATE_HZ
                                               + self.MARKER_S, delta=0.001)
                    self.assertAlmostEqual(receiver.read_s, scene.end / RATE_HZ + 1.0, delta=1e-9)

    def test_a_group_and_fragments_outlast_a_loss_between_their_frames(self):
        rng = np.random.default_rng(17)
        for name, (message, frames) in (("group", modulator.group(rng, (1600, 2), 0, 7)),
                                        ("fragments", modulator.fragmented(rng, (1600, 2), 0, 7))):
            with self.subTest(name=name):
                # Within the reversals that begin the second frame, the first read whole.
                messages, _, _ = self.received(frames, self.BEGINS + self.FRAME + 60, 100)
                self.assertEqual(found(messages), {(message.capcodes, message.kind, message.text)})

    def test_fragments_do_not_outlast_a_loss_that_may_hide_three(self):
        # The fragments' numbers go round by three: the fifth would follow the first, three lost between them.
        text = "".join(np.random.default_rng(19).choice(list(modulator.LETTERS), 150))
        pieces = modulator.alphanumeric_fragments(text, 30, 5)
        self.assertEqual([words[0] >> 11 & 3 for words in pieces], [3, 0, 1, 2, 0])
        frames = [modulator.Frame((1600, 2), 0, number, {"A": [short_entry(1234, modulator.ALPHANUMERIC, words)]})
                  for number, words in enumerate(pieces)]
        messages, _, _ = self.received(frames, self.BEGINS + self.FRAME + 60, 0)
        self.assertEqual([message.text for message in messages], [text])
        messages, _, _ = self.received(frames, self.BEGINS + self.FRAME + 60, 3 * self.FRAME)
        self.assertEqual(messages, [])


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
