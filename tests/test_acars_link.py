"""Tests for classic ACARS's decoding blocks
(radiolack/plugins/acars_link.py), on the test modulator's blocks of
fictitious aircraft."""

import itertools
import unittest

import numpy as np

from radiolack.plugins import acars_link as link
from tests import acars_modulator as modulator
from tests.acars_modulator import Block, Scene, Transmission

RATE_HZ = link.CHANNEL_RATE_HZ
LONG = Block(text="M01AXX0123" + "TEST REPORT 25\r\n" * 13)
SHORT = Block("2", ".QQ-ABC", "3", "_\x7f", "B")


def scene(*transmissions, tail_s=0.3, seed=3):
    last = max(each.end(RATE_HZ) for each in transmissions)
    return Scene(RATE_HZ, list(transmissions), seed, last + round(tail_s * RATE_HZ))


def decode(source, size=400, corrections=0, noise=True, change=lambda samples, start: samples):
    """A scene's blocks, given to the receiver as the engine gives its
    samples."""
    receiver = link.Receiver(corrections)
    blocks = []
    for start in range(0, source.end, size):
        blocks += receiver.process(change(source.block(start, size, noise), start))
    return blocks


def sent(block):
    """A block returned, as the modulator writes it."""
    return Block(block.mode, block.registration, block.acknowledgement, block.label, block.block_id, block.text,
                 block.more)


def data(block):
    """A block's characters from its mode to its check, with their
    parity."""
    before = 8 * (modulator.PRE_KEY + 5)
    return np.packbits(modulator.bits(block)[before:-8], bitorder="little").tobytes()


def flipped(block, *places):
    """A block's bits with those at ``places``, counted from its mode's
    first, the other way."""
    changed = modulator.bits(block)
    for place in places:
        changed[8 * (modulator.PRE_KEY + 5) + place] ^= 1
    return changed


class CheckTest(unittest.TestCase):
    def test_a_block_with_its_check_gives_zero(self):
        for block in (LONG, SHORT):
            with self.subTest(text=block.text[:10]):
                self.assertEqual(link.check(data(block)), 0)
                self.assertNotEqual(link.check(data(block)[:-1] + b"\0"), 0)

    def test_every_single_bit_is_put_right(self):
        right = data(SHORT)
        for place in range(8 * len(right)):
            wrong = bytearray(right)
            wrong[place // 8] ^= 1 << place % 8
            self.assertIsNone(link.corrected(bytes(wrong), 0), place)
            self.assertEqual(link.corrected(bytes(wrong), 1), (right, 1), place)

    def test_two_bits_are_put_right_in_two_characters_alone(self):
        right = data(SHORT)
        for first, second in itertools.combinations(range(0, 8 * len(right), 5), 2):
            wrong = bytearray(right)
            wrong[first // 8] ^= 1 << first % 8
            wrong[second // 8] ^= 1 << second % 8
            self.assertIsNone(link.corrected(bytes(wrong), 1), (first, second))
            same = first // 8 == second // 8 and first // 8 < len(right) - 2
            self.assertEqual(link.corrected(bytes(wrong), 2), None if same else (right, 2), (first, second))


class ReceiverTest(unittest.TestCase):
    def test_blocks_come_with_their_fields(self):
        first = Transmission(LONG, 6_000, 20.0, offset_hz=420.0)
        second = Transmission(SHORT, first.end(RATE_HZ) + 1_200, 14.0, offset_hz=-650.0)
        blocks = decode(scene(first, second))
        self.assertEqual([sent(each) for each in blocks], [LONG, SHORT])
        for block, each in zip(blocks, (first, second)):
            starts_s = each.start / RATE_HZ + each.before_s + 8 * modulator.PRE_KEY * each.bit_s
            self.assertAlmostEqual(block.time_s, starts_s, delta=0.0002)
            power_db = each.level_db + 10 * np.log10(modulator.NOISE_BANDWIDTH_HZ)
            self.assertAlmostEqual(block.level_db, power_db, delta=0.5)
            self.assertEqual(block.corrected, 0)

    def test_the_other_ways_to_send(self):
        for changes in ({"offset_hz": 1_000.0}, {"offset_hz": -1_000.0}, {"clock_ppm": 100.0}, {"clock_ppm": -100.0},
                        {"depth": 0.6}, {"depth": 0.9}, {"inverted": True}, {"before_s": 0.0, "after_s": 0.0}):
            with self.subTest(**changes):
                self.assertEqual([sent(each) for each in decode(scene(Transmission(LONG, 5_000, 16.0, **changes)))],
                                 [LONG])

    def test_every_length_of_text_and_more_to_follow(self):
        for length in (0, 1, 2, 3, 219, 220):
            block = Block(text="X" * length, more=bool(length % 2))
            with self.subTest(length=length):
                self.assertEqual([sent(each) for each in decode(scene(Transmission(block, 4_000, 20.0)))], [block])

    def test_the_size_of_the_samples_given_changes_nothing(self):
        source = scene(Transmission(LONG, 5_000, 14.0), Transmission(SHORT, 20_000, 14.0))
        whole = np.concatenate([source.block(start, 400) for start in range(0, source.end, 400)])
        expected = link.Receiver().process(whole)
        self.assertEqual(len(expected), 2)
        for size in (1, 333, 5_000):
            receiver = link.Receiver()
            blocks = [block for start in range(0, len(whole), size)
                      for block in receiver.process(whole[start:start + size])]
            self.assertEqual(blocks, expected, size)

    def test_a_carrier_that_stays_on(self):
        # A station that never lets its carrier go, and a block on it.
        source = scene(Transmission(SHORT, 0, 18.0, before_s=1.0, after_s=1.0))
        self.assertEqual([sent(each) for each in decode(source)], [SHORT])

    def test_wrong_bits_are_counted_or_the_block_dropped(self):
        for places in ((100,), (100, 300), (100, 101), (100, 300, 500)):
            source = scene(Transmission(LONG, 5_000, 25.0, sent=flipped(LONG, *places)))
            for corrections in range(3):
                with self.subTest(places=places, corrections=corrections):
                    blocks = decode(source, corrections=corrections)
                    if len(places) <= corrections and places != (100, 101):
                        self.assertEqual([(sent(each), each.corrected) for each in blocks], [(LONG, len(places))])
                    else:
                        self.assertEqual(blocks, [])

    def test_a_wrong_bit_in_the_characters_that_frame_the_text(self):
        for name, character in (("STX", link.HEADER), ("ETX", len(data(LONG)) - 3), ("check", len(data(LONG)) - 1)):
            with self.subTest(name):
                source = scene(Transmission(LONG, 5_000, 25.0, sent=flipped(LONG, 8 * character + 2)))
                self.assertEqual(decode(source), [])
                self.assertEqual([(sent(each), each.corrected) for each in decode(source, corrections=1)], [(LONG, 1)])

    def test_a_block_without_its_place_for_the_text_is_not_one(self):
        # Its check passes, but another character stands where ``STX`` should.
        wrong = Block(text="A")
        characters = wrong.characters.replace(modulator.STX, "B")
        bits = [bit for character in characters for bit in modulator.character_bits(character)]
        before = modulator.bits(wrong)[:8 * (modulator.PRE_KEY + 5)]
        whole = before + bits + modulator.check_bits(bits) + modulator.character_bits(modulator.DEL)
        self.assertEqual(decode(scene(Transmission(wrong, 5_000, 25.0, sent=whole)), corrections=2), [])

    def test_a_block_cut_short_gives_nothing_and_the_next_one_comes(self):
        cut = Transmission(LONG, 5_000, 20.0, sent=modulator.bits(LONG)[:900])
        after = Transmission(SHORT, cut.end(RATE_HZ) + 600, 20.0)
        self.assertEqual([sent(each) for each in decode(scene(cut, after), corrections=1)], [SHORT])

    def test_noise_and_silence_give_nothing(self):
        self.assertEqual(decode(Scene(RATE_HZ, [], 1, 240_000), corrections=2), [])
        self.assertEqual(decode(Scene(RATE_HZ, [], 1, 24_000), noise=False), [])

    def test_samples_that_are_not_numbers_are_silence(self):
        def spoiled(samples, start):
            return np.full_like(samples, np.nan) if start < 4_000 else samples

        self.assertEqual([sent(each) for each in decode(scene(Transmission(SHORT, 6_000, 20.0)), change=spoiled)],
                         [SHORT])


class RestartTest(unittest.TestCase):
    def test_a_loss_ends_the_block_and_keeps_the_clock(self):
        first, second = Transmission(LONG, 5_000, 25.0), Transmission(SHORT, 24_000, 25.0)
        source = scene(first, second)
        receiver = link.Receiver(2)
        blocks = receiver.process(source.block(0, 8_000))
        receiver.restart(3_000)
        blocks += receiver.process(source.block(11_000, source.end - 11_000))
        self.assertEqual([sent(each) for each in blocks], [SHORT])
        starts_s = second.start / RATE_HZ + second.before_s + 8 * modulator.PRE_KEY * second.bit_s
        self.assertAlmostEqual(blocks[0].time_s, starts_s, delta=0.0002)


if __name__ == "__main__":
    unittest.main()
