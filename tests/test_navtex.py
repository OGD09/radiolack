"""Tests for NAVTEX's decoding blocks (radiolack/plugins/navtex.py), on
the test modulator's broadcasts of fictitious messages."""

import unittest

import numpy as np

from radiolack.plugins import navtex
from tests import navtex_modulator as modulator
from tests.navtex_modulator import Message, Scene, Transmission

RATE_HZ = navtex.CHANNEL_RATE_HZ
FIRST = Message("F", "A", 1, "TEST BUOY UNLIT\r\n45-12.3S 120-04.5W.")
SECOND = Message("F", "E", 27, "TEST WIND 25 (NORTHWEST), SEA 3/4: +5 = 6 - 7 'OFF'?")


def code(letters):
    """A signal as the modulator prints it, as the decoder numbers it."""
    return int(letters.replace("B", "0").replace("Y", "1"), 2)


def codes(text, figures=None):
    return [code(each) for each in modulator.encode(text, figures)[0]]


def signals(values, start_s=0.0):
    return [navtex.Signal(start_s + 0.14 * index, value) for index, value in enumerate(values)]


def scene(*transmissions, tail_s=14.0, seed=3):
    last = max(each.end(RATE_HZ) for each in transmissions)
    return Scene(RATE_HZ, list(transmissions), seed, last + round(tail_s * RATE_HZ))


def decode(source, size=401, change=lambda samples, start: samples):
    """A scene's signals and messages, in blocks as the engine gives
    them."""
    receiver, reader = navtex.Receiver(), navtex.Reader()
    received, messages = [], []
    for start in range(0, source.end, size):
        part = receiver.process(change(source.block(start, size), start))
        received += part
        messages += reader.process(part)
    return received, messages


def shown(message):
    """A message's text as the reader shows it."""
    return message.text.replace("\r", "")


class CodeTest(unittest.TestCase):
    def test_table_is_the_recommendations(self):
        self.assertEqual(navtex.LETTERS, {code(each): letter for letter, each in modulator.LETTERS.items()})
        self.assertEqual({letter: figure for figure, letter in modulator.FIGURES.items()}, navtex.FIGURES)
        self.assertEqual((navtex.RETURN, navtex.FEED, navtex.SPACE, navtex.TO_LETTERS, navtex.TO_FIGURES),
                         tuple(map(code, (modulator.RETURN, modulator.FEED, modulator.SPACE, modulator.TO_LETTERS,
                                          modulator.TO_FIGURES))))
        self.assertEqual((navtex.ALPHA, navtex.REPETITION), (code(modulator.ALPHA), code(modulator.REPETITION)))

    def test_signals_are_the_thirty_five_with_four_higher_elements(self):
        known = {*navtex.TRAFFIC, navtex.ALPHA, navtex.BETA, navtex.REPETITION}
        self.assertEqual(known, {value for value in range(128) if bin(value).count("1") == 3})


class ReceiverTest(unittest.TestCase):
    def test_broadcast_is_read_whole(self):
        for offset_hz, clock_ppm in ((0.0, 0.0), (50.0, 30.0), (-50.0, -30.0), (97.0, 100.0)):
            with self.subTest(offset_hz=offset_hz, clock_ppm=clock_ppm):
                sent = Transmission([FIRST, SECOND], 30_000, 10.0, offset_hz, clock_ppm)
                _, messages = decode(scene(sent))
                self.assertEqual([(each.station, each.subject, each.number, each.text, each.complete, each.lost)
                                  for each in messages],
                                 [(each.station, each.subject, each.number, shown(each), True, 0)
                                  for each in (FIRST, SECOND)])

    def test_times_are_the_signals(self):
        sent = Transmission([FIRST], 30_000, 20.0)
        received, messages = decode(scene(sent))
        starts = {round((each.time_s - sent.start / RATE_HZ) / 0.14, 1): each.code for each in received
                  if each.code not in (navtex.NO_SIGNAL, navtex.GONE)}
        for index, each in enumerate(sent.signals[:-2]):
            near = [value for place, value in starts.items() if abs(place - index) < 0.1]
            self.assertEqual(near, [navtex.PHASING if each is None else code(each)], index)
        first = sent.signals.index(modulator.LETTERS["Z"])
        self.assertAlmostEqual(messages[0].time_s, sent.start / RATE_HZ + 0.14 * first, 1)

    def test_blocks_change_nothing(self):
        source = scene(Transmission([FIRST], 3_000, 3.0, 20.0))
        samples = source.block(0, source.end)
        whole = navtex.Receiver().process(samples)
        receiver = navtex.Receiver()
        parts = []
        for start in range(0, len(samples), 999):
            parts += receiver.process(samples[start:start + 999])
        self.assertEqual(parts, whole)

    def test_phasing_hidden_loses_nothing(self):
        # A station before it runs over its phasing signals: the traffic alone tells where its signals stand.
        sent = Transmission([FIRST], 0, 10.0)
        hidden = round(modulator.PHASING_PAIRS * 0.14 * RATE_HZ)

        def silent(samples, start):
            return np.where(np.arange(start, start + len(samples)) < hidden, 0, samples)

        _, messages = decode(scene(sent), change=silent)
        self.assertEqual([(each.station, each.text) for each in messages], [("F", shown(FIRST))])

    def test_fade_is_lost_and_the_rest_read(self):
        sent = Transmission([Message("B", "A", 12, "TEST " * 40 + ".")], 0, 10.0)
        source = scene(sent)
        noise = Scene(RATE_HZ, [], 9)
        fade = range(round(15 * RATE_HZ), round(20 * RATE_HZ))
        _, messages = decode(source, 2_000, lambda samples, start: noise.block(start, 2_000) if start in fade
                             else samples)
        message, = messages
        self.assertEqual((message.station, message.complete), ("B", True))
        self.assertTrue(30 <= message.lost <= 38, message.text)
        self.assertEqual(len(message.text), 201)
        wrong = [each for each, expected in zip(message.text, "TEST " * 40 + ".") if each not in (expected, "*")]
        self.assertLessEqual(len(wrong), 1)

    def test_station_after_another_takes_its_place(self):
        first = Transmission([FIRST], 0, 10.0, -40.0, ended=False)
        # At the first one's timing, some of the second one's signals exist too.
        for gap in (0, 720, 1_560, 2_400):
            with self.subTest(gap=gap):
                second = Transmission([SECOND], first.end(RATE_HZ) + gap, 10.0, 30.0)
                _, messages = decode(scene(first, second))
                self.assertEqual([(each.station, each.subject, each.complete) for each in messages],
                                 [("F", "A", False), ("F", "E", True)])

    def test_station_gone_ends_its_message(self):
        received, messages = decode(scene(Transmission([FIRST], 0, 10.0, ended=False)))
        self.assertEqual(received[-1].code, navtex.GONE)
        self.assertEqual([(each.text, each.complete) for each in messages], [(shown(FIRST), False)])

    def test_noise_and_silence_give_nothing(self):
        noise = Scene(RATE_HZ, [], 4).block(0, 60 * round(RATE_HZ))
        self.assertEqual(navtex.Receiver().process(noise), [])
        self.assertEqual(navtex.Receiver().process(np.zeros(20_000, np.complex64)), [])

    def test_samples_that_are_not_numbers_pass(self):
        source = scene(Transmission([FIRST, SECOND], 0, 20.0))

        def broken(samples, start):
            return np.full_like(samples, np.nan) if start == 0 else samples

        _, messages = decode(source, 600, broken)
        self.assertEqual([each.subject for each in messages], ["A", "E"])


class ReaderTest(unittest.TestCase):
    """The messages, from signals given."""

    HEAD = "\r\nZCZC "

    def read(self, values):
        return navtex.Reader().process(signals(values))

    def test_lost_signals_are_marked(self):
        values = codes(self.HEAD + "FA01\r\nTEST BUOY\r\nNNNN")
        place = len(codes(self.HEAD + "FA01\r\nTE"))
        values[place] = navtex.NO_SIGNAL
        message, = self.read(values)
        self.assertEqual((message.text, message.lost, message.complete), ("TE*T BUOY", 1, True))

    def test_frame_may_miss_one_letter(self):
        for word in ("ZCZC", "NNNN"):
            for lost in range(4):
                with self.subTest(word=word, lost=lost):
                    values = codes(self.HEAD + "FA01\r\nTEST\r\nNNNN")
                    letters = [index for index, value in enumerate(values)
                               if navtex.LETTERS.get(value) in tuple(word)]
                    values[letters[lost]] = navtex.NO_SIGNAL
                    message, = self.read(values)
                    self.assertEqual((message.station, message.number, message.text, message.complete),
                                     ("F", 1, "TEST", True))

    def test_frame_missing_two_letters_is_none(self):
        values = codes(self.HEAD + "FA01\r\nTEST\r\nNNNN")
        first = values.index(code(modulator.LETTERS["Z"]))
        values[first] = values[first + 1] = navtex.NO_SIGNAL
        self.assertEqual(self.read(values), [])

    def test_identity_is_whole_or_none(self):
        # After ZCZC: the space, F, A, the shift to figures, 0, 1, the line's end.
        base = codes(self.HEAD + "FA01\r\nTEST\r\nNNNN")
        after = len(codes("\r\nZCZC"))
        for place, whole in ((0, True), (1, False), (2, False), (3, True), (4, False), (5, False), (6, True)):
            with self.subTest(place=place):
                values = list(base)
                values[after + place] = navtex.NO_SIGNAL
                message, = self.read(values)
                expected = ("F", "A", 1) if whole else (None, None, None)
                self.assertEqual((message.station, message.subject, message.number), expected)
                self.assertTrue(message.text.endswith("TEST"))

    def test_text_never_completes_an_identity(self):
        # F lost, and the line's end with it: the text's first letters are not the number.
        values = codes(self.HEAD + "FA01\r\nTEST\r\nNNNN")
        after = len(codes("\r\nZCZC"))
        for place in (1, 6, 7):
            values[after + place] = navtex.NO_SIGNAL
        message, = self.read(values)
        self.assertIsNone(message.station)

    def test_number_that_is_no_number_gives_none(self):
        message, = self.read(codes(self.HEAD + "FA0/\r\nTEST\r\nNNNN"))
        self.assertIsNone(message.number)

    def text(self, sent, *lost):
        """What is shown of ``sent`` whose signals ``lost`` are lost, by
        their places after the identity's line."""
        head = codes(self.HEAD + "FA01\r\n")
        values = codes(self.HEAD + "FA01\r\n" + sent)
        for place in lost:
            values[len(head) + place] = navtex.NO_SIGNAL
        message, = self.read(values)
        return message.text

    def test_lost_shift_leaves_no_wrong_character(self):
        # The signals: letters, GALE, space, figures, 25, space, letters, SOON, line's end.
        sent = "GALE 25 SOON\r\nNNNN"
        self.assertEqual(self.text(sent), "GALE 25 SOON")
        self.assertEqual(self.text(sent, 6), "GALE *25 SOON")           # the next shift tells what 25 is
        self.assertEqual(self.text(sent, 10), "GALE 25 *SOON")          # NNNN tells what SOON is
        self.assertEqual(self.text(sent, 6, 10), "GALE *** *SOON")      # nothing tells what 25 is
        self.assertEqual(self.text("SOON\r\nNNNN", 0), "*SOON")

    def test_case_is_told_by_both_sides_where_few_are_lost(self):
        words = "SPARSE WORDS " * 10
        self.assertEqual(self.text(words + "\r\nNNNN", 10, 14), "SPARSE WO*DS *PARSE " + words[20:-1])

    def test_letter_without_figure_tells_the_case(self):
        sent = codes(self.HEAD + "FA01\r\nTEST BAD EXERCISE")
        sent[len(codes(self.HEAD + "FA01\r\nTEST"))] = navtex.NO_SIGNAL
        ended, = self.read(sent + [navtex.GONE])
        self.assertEqual((ended.text, ended.complete), ("TEST*BAD EXERCISE", False))
        sent = codes(self.HEAD + "FA01\r\nTEST TEN")
        sent[len(codes(self.HEAD + "FA01\r\nTEST"))] = navtex.NO_SIGNAL
        ended, = self.read(sent + [navtex.GONE])
        self.assertEqual((ended.text, ended.characters[-1][1]), ("TEST", navtex.LOST))

    def test_repeated_shifts_tell_nothing(self):
        # A station that sends its shift again at each line: the shift that follows does not make figures of SEA.
        head, again = codes(self.HEAD + "FA01\r\n"), [navtex.TO_LETTERS]
        values = head + codes("SEA\r\n") + again + codes("SEA ", False)
        lost = [*values, navtex.NO_SIGNAL, *codes("SEA\r\n", False), *again, *codes("SEA\r\nNNNN", False)]
        message, = self.read(lost)
        self.assertNotIn("'", message.text)
        self.assertEqual(message.text.split("\n")[0::2], ["SEA", "SEA"])

    def test_characters_carry_their_times(self):
        values = codes(self.HEAD + "FA01\r\nTEST 5\r\nNNNN")
        message, = self.read(values)
        place = len(codes(self.HEAD + "FA01"))
        self.assertEqual("".join(character for _, character in message.characters), "\r\nTEST 5\r\n")
        self.assertAlmostEqual(message.characters[0][0], 0.14 * place)
        self.assertAlmostEqual(message.characters[2][0], 0.14 * (place + 3))

    def test_next_message_ends_one_without_its_end(self):
        messages = self.read(codes(self.HEAD + "FA01\r\nTEST\r\n") + codes("ZCZC FA02\r\nBUOY\r\nNNNN"))
        self.assertEqual([(each.number, each.text, each.complete) for each in messages],
                         [(1, "TEST", False), (2, "BUOY", True)])

    def test_phasing_pauses_a_message_then_ends_it(self):
        head = codes(self.HEAD + "FA01\r\nTEST ")
        rest = codes("BUOY\r\nNNNN", figures=False)
        paused, = self.read(head + [navtex.PHASING] * 4 + rest)
        self.assertEqual((paused.text, paused.complete), ("TEST BUOY", True))
        ended, = self.read(head + [navtex.PHASING] * navtex.PHASINGS + rest)
        self.assertEqual((ended.text, ended.complete), ("TEST", False))

    def test_idle_signals_end_a_message(self):
        message, = self.read(codes(self.HEAD + "FA01\r\nTEST") + [navtex.ALPHA] * 2)
        self.assertFalse(message.complete)

    def test_message_without_end_is_bounded(self):
        messages = self.read(codes(self.HEAD + "FA01\r\nE") + codes("E", False) * (navtex.CHARACTERS_MAX + 100))
        message, = messages
        self.assertEqual((set(message.text), message.complete), ({"E"}, False))
        self.assertLessEqual(len(message.text), navtex.CHARACTERS_MAX)


if __name__ == "__main__":
    unittest.main()
