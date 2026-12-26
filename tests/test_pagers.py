"""Tests for the pagers' plugin (radiolack/plugins/pagers.py) on its
channel of the span, on the test modulators' fictitious pagers
(tests/pocsag_modulator.py's ``Pagers`` then tests/flex_modulator.py's,
taking turns as the fake band's): a message per page, POCSAG's and
FLEX's, and an entity per address, what interrupts a page, samples lost,
the VFO moved or a setting changed, Read messages as, Only these
addresses, the saved journal's multimon-ng lines and the local outputs,
the reservation, and the declaration of the first plugin of private
correspondence."""

from __future__ import annotations

import json
import logging
import unittest
from dataclasses import replace
from unittest import mock

import numpy as np

from radiolack.plugins import flex, pagers, pocsag
from radiolack.plugins.core import Block, Output, Setting, _Channel
from radiolack.server import WEB_DIR
from tests import flex_modulator
from tests import pocsag_modulator as modulator
from tests.fakes import Turns

RECEIVER_RATE_HZ = 2_400_000.0
FREQUENCY_HZ = 439_987_500.0
CENTRE_HZ = 440_100_000.0
BLOCK = 80_000
NOISE_RMS = 0.05
CHANNEL_RATE_HZ = pocsag.CHANNEL_RATE_HZ
START_S = 1_800_000_000.0


def band() -> Turns:
    """The fake band's pagers: POCSAG's round, then FLEX's."""
    return Turns(modulator.Pagers(), flex_modulator.Pagers())


PERIOD_S = band().period_s
FLEX_SAYS = [
    "1200001, FLEX 1600/2, alphanumeric: FLEX TEST AT 1600/2",
    "1200002, FLEX 3200/2, numeric: 0123456789",
    "1200003, 1200004, 1200005, FLEX 3200/4, alphanumeric: FLEX GROUP TEST",
    "1200006, FLEX 1600/4, numeric: 042",
    "1200007, FLEX 1600/4: tone only",
    "1200008, FLEX 3200/4, alphanumeric: FLEX TEST IN TWO FRAGMENTS, EACH IN A FRAME OF ITS OWN"]


def decoded(seconds: float, settings: dict | None = None) -> list[Output]:
    """The outputs of the plugin's decoder on the fake band's pagers at
    FREQUENCY_HZ, read by a receiver centred at CENTRE_HZ, over noise."""
    return decoding(seconds, settings)[0]


def decoding(seconds: float, settings: dict | None = None,
             previous: pagers.PagersDecoder | None = None) -> tuple[list[Output], pagers.PagersDecoder]:
    """``decoded``'s outputs and its decoder, which carries from
    ``previous``, if given, as the core has it carry."""
    settings = {"frequency_hz": FREQUENCY_HZ, **(settings or {})}
    channel_input = pagers._channel(settings)
    assert channel_input is not None
    channel = _Channel(channel_input, CENTRE_HZ, RECEIVER_RATE_HZ, 1.0)
    decoder = pagers.PagersDecoder(channel.rate_hz, pagers.PLUGIN.restored(settings))
    if previous is not None:
        decoder.carry(previous)
    sent = band()
    rng = np.random.default_rng(3)
    outputs = []
    for start in range(0, int(seconds * RECEIVER_RATE_HZ), BLOCK):
        start_s = start / RECEIVER_RATE_HZ
        samples = (rng.normal(0, NOISE_RMS / np.sqrt(2), BLOCK)
                   + 1j * rng.normal(0, NOISE_RMS / np.sqrt(2), BLOCK)).astype(np.complex64)
        samples += sent.samples(start_s, RECEIVER_RATE_HZ, BLOCK, NOISE_RMS, FREQUENCY_HZ - CENTRE_HZ)
        taken = channel.filter.process(samples)
        # The time that the radio read the last sample given, as the core's.
        time_s = START_S + (start + BLOCK) / RECEIVER_RATE_HZ - channel.held_s
        output = decoder.process(Block(taken, channel.rate_hz, FREQUENCY_HZ, time_s))
        if output is not None:
            outputs.append(output)
    return outputs, decoder


def merged(outputs: list[Output]) -> dict[str, dict]:
    """The entities as the core keeps them: each output's fields over the
    earlier ones."""
    entities: dict[str, dict] = {}
    for output in outputs:
        for key, fields in output.entities.items():
            entities.setdefault(key, {}).update(fields)
    return entities


def page(words: tuple[int, ...], function: int = 3, address: int = 1_000_003) -> pocsag.Page:
    return pocsag.Page(0.0, 1200, False, address, function, words)


class DecoderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Two rounds of the fake band's transmissions, at 1200, 512 and 2400 bauds, then FLEX's.
        cls.outputs = decoded(2 * PERIOD_S + 0.2)
        cls.entities = merged(cls.outputs)
        cls.messages = [message for output in cls.outputs for message in output.messages]

    def test_every_page_is_a_message_that_says_it(self):
        self.assertEqual([message["says"] for message in self.messages], 2 * [
            "1000003, POCSAG 1200, function 3, alphanumeric: TEST PAGE AT 1200 BAUDS",
            "1000014, POCSAG 512, function 0, numeric: 0123456789",
            "1000025, POCSAG 2400, function 1: tone only",
            "1000036, POCSAG 2400, function 3, alphanumeric: TEST PAGE AT 2400 BAUDS", *FLEX_SAYS])
        self.assertEqual({key: self.messages[0][key] for key in ("address", "protocol", "function", "type", "message")},
                         {"address": "1000003", "protocol": "POCSAG 1200", "function": 3, "type": "alphanumeric",
                          "message": "TEST PAGE AT 1200 BAUDS"})

    def test_each_address_is_an_entity_with_its_latest_page_and_its_count(self):
        self.assertEqual(sorted(self.entities), ["1000003", "1000014", "1000025", "1000036",
                                                 *(f"FLEX {capcode}" for capcode in range(1_200_001, 1_200_009))])
        self.assertEqual(self.entities["1000014"], {"address": "1000014", "protocol": "POCSAG 512", "function": 0,
                                                    "type": "numeric", "message": "0123456789", "pages": 2,
                                                    "name_key": "1000014"})
        self.assertEqual(self.entities["1000025"], {"address": "1000025", "protocol": "POCSAG 2400", "function": 1,
                                                    "type": "tone only", "message": "", "pages": 2,
                                                    "name_key": "1000025"})

    def test_the_pages_sent_are_those_found(self):
        sent = sorted((str(each.address), baud) for baud, each in modulator.Pagers().sent)
        found = sorted((message["address"], int(message["protocol"].removeprefix("POCSAG ")))
                       for message in self.messages if "function" in message)
        self.assertEqual(found, sorted(2 * sent))
        sent_flex = sorted((", ".join(map(str, each.capcodes)), each.text) for each in flex_modulator.Pagers().sent)
        found_flex = sorted((message["address"], message["message"]) for message in self.messages
                            if message["protocol"].startswith("FLEX "))
        self.assertEqual(found_flex, sorted(2 * sent_flex))

    def test_a_flex_message_s_fields_and_its_capcodes_entities(self):
        group = next(message for message in self.messages if message["message"] == "FLEX GROUP TEST")
        self.assertEqual({key: value for key, value in group.items() if key != "says"},
                         {"address": "1200003, 1200004, 1200005", "protocol": "FLEX 3200/4", "type": "alphanumeric",
                          "message": "FLEX GROUP TEST"})
        # Each capcode of a group's message its own entity, keyed and named apart from POCSAG's addresses.
        for capcode in ("1200003", "1200004", "1200005"):
            self.assertEqual(self.entities[f"FLEX {capcode}"],
                             {"address": capcode, "protocol": "FLEX 3200/4", "type": "alphanumeric",
                              "message": "FLEX GROUP TEST", "pages": 2, "name_key": f"FLEX {capcode}"})
        self.assertEqual(self.entities["FLEX 1200007"]["type"], "tone only")

    def test_noise_alone_gives_nothing(self):
        decoder = pagers.PagersDecoder(pocsag.CHANNEL_RATE_HZ, pagers.PLUGIN.defaults())
        rng = np.random.default_rng(4)
        for index in range(60):
            samples = (rng.normal(0, 1, 38_400) + 1j * rng.normal(0, 1, 38_400)).astype(np.complex64)
            self.assertIsNone(decoder.process(Block(samples, pocsag.CHANNEL_RATE_HZ, FREQUENCY_HZ, float(index))))

    def test_a_rate_other_than_the_channel_s_is_refused(self):
        with self.assertRaisesRegex(ValueError, "^its channel comes at 48000 Hz rather than 38400 Hz$"):
            pagers.PagersDecoder(48_000.0, pagers.PLUGIN.defaults())
        # The core's rate, a hair off, is taken.
        pagers.PagersDecoder(pocsag.CHANNEL_RATE_HZ * (1 + 1e-7), pagers.PLUGIN.defaults())

    def test_the_plugin_logs_nothing(self):
        # Neither an address nor a content in the log (plugins.md, Pagers' privacy).
        with self.assertNoLogs("radiolack", logging.DEBUG):
            decoded(PERIOD_S)


def sky(transmission: modulator.Transmission | flex_modulator.Transmission, seconds: float) -> np.ndarray:
    """``seconds`` of the channel's samples that hold ``transmission``,
    over noise."""
    maker = modulator if isinstance(transmission, modulator.Transmission) else flex_modulator
    return maker.Scene(CHANNEL_RATE_HZ, [transmission], 11).block(0, round(seconds * CHANNEL_RATE_HZ))


def blocks(samples: np.ndarray, begin: int = 0, lost: int = 0, recorded: bool = False,
           frequency_hz: float = FREQUENCY_HZ, size: int = 1_280) -> list[Block]:
    """The channel's ``samples``, the first of them ``begin`` samples
    after its start, as the core gives them: in the radio's blocks of
    1/30 s, the first after ``lost`` samples missing, which it tells live
    and which its time alone shows on a recording."""
    return [Block(samples[start:start + size], CHANNEL_RATE_HZ, frequency_hz,
                  START_S + (begin + min(start + size, len(samples))) / CHANNEL_RATE_HZ, recorded=recorded,
                  lost_s=0.0 if start or recorded else lost / CHANNEL_RATE_HZ)
            for start in range(0, len(samples), size)]


def heard(given: list[Block], decoder: pagers.PagersDecoder | None = None) -> list[dict]:
    """The messages that a decoder, a new one by default, makes of the
    blocks ``given``."""
    decoder = decoder or pagers.PagersDecoder(CHANNEL_RATE_HZ, pagers.PLUGIN.defaults())
    return [message for output in map(decoder.process, given) if output is not None for message in output.messages]


def said(messages: list[dict]) -> list[tuple[str, str]]:
    return [(message["address"], message["message"]) for message in messages]


def times(given: list[Block]) -> list[float]:
    """The times of the pages that a new decoder makes of the blocks
    ``given``, from the first sample on."""
    decoder = pagers.PagersDecoder(CHANNEL_RATE_HZ, pagers.PLUGIN.defaults())
    return [time_s - START_S for output in map(decoder.process, given) if output is not None
            for time_s, _ in output.journal]


def flex_page(capcode: int, text: str) -> flex_modulator.Entry:
    return flex_modulator.Entry(capcode + flex_modulator.SHORT_OFFSET, flex_modulator.ALPHANUMERIC,
                                flex_modulator.alphanumeric_fragments(text)[0])


class InterruptedTest(unittest.TestCase):
    """What stops a page being read: samples lost, another channel; and
    what does not: a small move, a new setting."""

    CODEWORD = 32 * 16                                  # at 2400 bauds, in samples
    FLEX_LEAD = round(0.04 * CHANNEL_RATE_HZ)           # from a FLEX transmission's start to its first frame's
    FLEX_FRAME = round(flex_modulator.FRAME_S * CHANNEL_RATE_HZ)

    @classmethod
    def setUpClass(cls):
        # Five long pages at 2400 bauds, a short one before the second in its batch.
        pages = [modulator.alphanumeric_page(8 * (1_000 + place) + 2, f"PAGE {place} " + "A FEW WORDS MORE " * 4)
                 for place in range(5)]
        pages.insert(1, modulator.numeric_page(8 * 2_000, "123"))
        cls.sent = [(str(page.address), page.text) for page in pages]
        cls.pocsag, cls.address = cls.pocsag_sky(pages, pages[2])

    @classmethod
    def pocsag_sky(cls, pages: list[modulator.Page], at: modulator.Page) -> tuple[np.ndarray, int]:
        """The channel's samples that hold ``pages`` at 2400 bauds, and
        where the address codeword of the page ``at`` begins in them."""
        transmission = modulator.Transmission(pages, 2400, 1_000, 30.0)
        place = modulator.codewords(pages).index(modulator.address_codeword(at.address, at.function))
        begins = 1_000 + 576 * 16 + (place // 16 * 17 + 1 + place % 16) * cls.CODEWORD
        return sky(transmission, transmission.end(CHANNEL_RATE_HZ) / CHANNEL_RATE_HZ + 0.2), begins

    def flex_sky(self, *frames, start: int = 1_000, offset_hz: float = 0.0) -> np.ndarray:
        transmission = flex_modulator.Transmission(list(frames), start, 30.0, offset_hz)
        return sky(transmission, transmission.end(CHANNEL_RATE_HZ) / CHANNEL_RATE_HZ + 0.2)

    def test_samples_lost_drop_the_page_being_read_alone(self):
        every = times(blocks(self.pocsag))
        # Two of the radio's blocks, five codewords at 2400 bauds, lost within the second long page: nothing but the
        # loss told keeps it from coming with a part of its text missing.
        cut, missing = self.address + 5 * self.CODEWORD, 5 * self.CODEWORD
        before, after = self.pocsag[:cut], self.pocsag[cut + missing:]
        untold = [page for page in said(heard(blocks(before) + blocks(after, cut + missing))) if page not in self.sent]
        self.assertEqual(untold[0][0], self.sent[2][0])
        self.assertTrue(untold[0][1].startswith("PAGE 1 "))
        for recorded in (False, True):
            with self.subTest(recorded=recorded):
                self.assertEqual(said(heard(blocks(self.pocsag, recorded=recorded))), self.sent)
                # The short page of the batch cut had arrived whole; those after the loss keep their times.
                given = blocks(before, recorded=recorded) + blocks(after, cut + missing, missing, recorded)
                self.assertEqual(said(heard(given)), self.sent[:2] + self.sent[3:])
                for time_s, expected in zip(times(given), every[:2] + every[3:], strict=True):
                    self.assertAlmostEqual(time_s, expected, delta=0.001)

    def test_a_single_bit_lost_on_a_recording_makes_no_other_address(self):
        # As the channel's filter made again at another centre frequency may lose: nine addresses in ten still pass
        # when read a bit late, each then another one.
        pages = [modulator.Page(8 * (30_000 + 77 * place) + place // 2 % 8, 0) for place in range(48)]
        sent = [str(page.address) for page in pages]
        samples, address = self.pocsag_sky(pages, pages[20])
        cut, missing = address + 100, 16
        before, after = samples[:cut], samples[cut + missing:]
        self.assertEqual([address for address, _ in said(heard(blocks(samples, recorded=True)))], sent)
        untold = {address for address, _ in said(heard(blocks(before) + blocks(after, cut + missing)))}
        self.assertGreater(len(untold - set(sent)), 3)
        told = said(heard(blocks(before, recorded=True) + blocks(after, cut + missing, recorded=True)))
        # The page before the cut waited for the codeword that ends it.
        self.assertEqual([address for address, _ in told], sent[:19] + sent[32:])

    def test_a_recording_s_clock_set_back_begins_again(self):
        # A file whose next capture says an earlier time: its samples do not follow, however many are missing.
        every = times(blocks(self.pocsag))
        cut, missing, back = self.address + 5 * self.CODEWORD, 5 * self.CODEWORD, round(5 * CHANNEL_RATE_HZ)
        given = (blocks(self.pocsag[:cut], recorded=True)
                 + blocks(self.pocsag[cut + missing:], cut + missing - back, recorded=True))
        self.assertEqual(said(heard(given)), self.sent[:2] + self.sent[3:])
        for time_s, expected in zip(times(given), every[:2] + [each - 5.0 for each in every[3:]], strict=True):
            self.assertAlmostEqual(time_s, expected, delta=0.001)

    def test_the_vfo_moved_to_another_channel_mixes_no_page(self):
        # A network's channels send their frames at the same time: the first blocks of one's, the others of the
        # other's, make a message of both that every codeword passes, if not its own check.
        text = "A MESSAGE OF THE FIRST CHANNEL, LONG ENOUGH TO FILL FOUR BLOCKS"
        other = "SOMETHING ELSE, TO SOMEBODY ELSE, ON THE NETWORK S OTHER CHANNEL"[:len(text)]
        self.assertEqual(len(text), len(other))
        first = self.flex_sky(flex_modulator.Frame((1600, 2), 0, 0, {"A": [
            flex_page(1_111_111, "SHORT"), flex_page(1_111_112, text)]}))
        second = self.flex_sky(
            flex_modulator.Frame((1600, 2), 0, 0, {"A": [flex_page(1_222_221, "ALIKE"), flex_page(1_222_222, other)]}),
            flex_modulator.Frame((1600, 2), 0, 1, {"A": [flex_page(1_222_223, "THE NEXT")]}))
        # The VFO moved between the frame's third block and its fourth, a hundred samples later.
        cut = 1_000 + self.FLEX_LEAD + round((0.115 + 2 * 0.16) * CHANNEL_RATE_HZ)
        before, after = blocks(np.concatenate((first[:cut], second[cut:cut + 100]))), second[cut + 100:]
        kept = [("1111111", "SHORT"), ("1222223", "THE NEXT")]
        self.assertEqual(said(heard(before + blocks(after, cut + 100))), kept)
        with mock.patch.object(flex, "message_ok", return_value=True):
            mixed = said(heard(before + blocks(after, cut + 100)))
            self.assertEqual([address for address, _ in mixed], ["1111111", "1111112", "1222223"])
            self.assertTrue(mixed[1][1].startswith(text[:20]) and mixed[1][1].endswith(other[-20:]), mixed[1])
            # The channel followed drops it by itself; what had arrived whole from the first one is kept.
            found = heard(before + blocks(after, cut + 100, frequency_hz=FREQUENCY_HZ + 25_000.0))
            self.assertEqual(said(found), kept)

    def test_a_group_announced_on_another_channel_takes_no_message(self):
        message, frames = flex_modulator.group(np.random.default_rng(12), (1600, 2), 3, 20)
        frames[1].phases["A"].append(flex_page(1_222_222, "TO ONE"))
        samples = self.flex_sky(*frames)
        self.assertEqual([text for _, text in said(heard(blocks(samples)))], [message.text, "TO ONE"])
        # The VFO moved within the reversals that begin the second frame, the first read whole: at once, or in
        # steps each of which alone would lose nothing.
        cut = 1_000 + self.FLEX_LEAD + self.FLEX_FRAME + 200
        for steps_hz in ((12_500.0,), (600.0, 1_200.0)):
            with self.subTest(steps_hz=steps_hz):
                given = blocks(samples[:cut])
                for number, step_hz in enumerate(steps_hz):
                    begin = cut + 50 * number
                    until = begin + 50 if step_hz != steps_hz[-1] else len(samples)
                    given += blocks(samples[begin:until], begin, frequency_hz=FREQUENCY_HZ + step_hz)
                self.assertEqual(said(heard(given)), [("1222222", "TO ONE")])

    def test_a_move_of_a_kilohertz_loses_nothing(self):
        rng = np.random.default_rng(13)
        made = [flex_modulator.single(rng) for _ in range(3)]
        skies = {"POCSAG": (self.pocsag, self.sent)}
        for mode in flex_modulator.MODES:
            frames = flex_modulator.frames_of(mode, made, 0, 0, rng)
            skies[f"FLEX {mode}"] = (self.flex_sky(*frames, offset_hz=700.0),
                                     [(str(message.capcodes[0]), message.text) for message, _ in made])
        cut = self.address + 5 * self.CODEWORD          # in a page, and in the frame
        for name, (samples, sent) in skies.items():
            for moved_hz in (pagers.MOVED_HZ, -pagers.MOVED_HZ):
                with self.subTest(name=name, moved_hz=moved_hz):
                    later = samples[cut:]
                    turns = np.exp(-2j * np.pi * moved_hz / CHANNEL_RATE_HZ * np.arange(len(later)))
                    found = heard(blocks(samples[:cut]) + blocks((later * turns).astype(np.complex64), cut,
                                                                 frequency_hz=FREQUENCY_HZ + moved_hz))
                    self.assertEqual(sorted(said(found)), sorted(sent))

    def test_a_setting_changed_loses_nothing(self):
        # A long page at 512 bauds, a message in fragments, a group's: the decoder made again in the middle of each.
        rng = np.random.default_rng(14)
        page = modulator.alphanumeric_page(8 * 1_000, "A PAGE OF A FEW SECONDS AT 512 BAUDS " * 2)
        transmission = modulator.Transmission([page], 512, 1_280, 30.0)
        fragments, fragments_frames = flex_modulator.fragmented(rng, (3200, 4), 0, 0)
        group, group_frames = flex_modulator.group(rng, (1600, 4), 0, 0)
        page_s = transmission.end(CHANNEL_RATE_HZ) / CHANNEL_RATE_HZ + 0.2
        for name, samples, text, address in (
                ("page", sky(transmission, page_s), page.text, "8000"),
                ("fragments", self.flex_sky(*fragments_frames), fragments.text, str(fragments.capcodes[0])),
                ("group", self.flex_sky(*group_frames), group.text, ", ".join(map(str, group.capcodes)))):
            given = blocks(samples)
            for change in (len(given) // 3, 2 * len(given) // 3):
                with self.subTest(name=name, change=change):
                    decoder = pagers.PagersDecoder(CHANNEL_RATE_HZ, pagers.PLUGIN.defaults())
                    self.assertEqual(heard(given[:change], decoder), [])
                    again = pagers.PagersDecoder(CHANNEL_RATE_HZ, {**pagers.PLUGIN.defaults(),
                                                                   pagers.READ_AS.key: pagers.ALPHANUMERIC})
                    again.carry(decoder)
                    self.assertEqual(said(heard(given[change:], again)), [(address, text)])

    def test_the_messages_dropped_by_their_own_check_are_counted_since_the_start(self):
        _, frames = flex_modulator.fragmented(np.random.default_rng(15), (1600, 2), 0, 0)
        for frame in frames:
            for entry in frame.phases["A"]:
                entry.words[0] ^= 1                 # its check, in a codeword that passes
        given = blocks(self.flex_sky(*frames))
        decoder = pagers.PagersDecoder(CHANNEL_RATE_HZ, pagers.PLUGIN.defaults())
        with self.assertNoLogs("radiolack"):
            self.assertEqual(heard(given, decoder), [])
            self.assertEqual(decoder.dropped, (1, 1))
            # Another channel begins the receivers again, and new settings the decoder: the count goes on.
            moved = [replace(block, frequency_hz=FREQUENCY_HZ + 25_000.0) for block in given]
            self.assertEqual(heard(moved, decoder), [])
            again = pagers.PagersDecoder(CHANNEL_RATE_HZ, pagers.PLUGIN.defaults())
            again.carry(decoder)
        self.assertEqual(again.dropped, (2, 2))

    def test_the_count_of_the_dropped_is_told_once_there_is_one_and_as_it_changes(self):
        # HELLO passes, then a frame whose check fails, then HELLO again: nothing is told before a message is dropped.
        rng = np.random.default_rng(15)
        _, good = flex_modulator.fragmented(rng, (1600, 2), 0, 0)
        _, bad = flex_modulator.fragmented(rng, (1600, 2), 0, 0)
        for frame in bad:
            for entry in frame.phases["A"]:
                entry.words[0] ^= 1
        decoder = pagers.PagersDecoder(CHANNEL_RATE_HZ, pagers.PLUGIN.defaults())
        told = []
        for frames in (good, bad, good):
            outputs = [decoder.process(block) for block in blocks(self.flex_sky(*frames))]
            told.append([output.dropped for output in outputs if output is not None and output.dropped is not None])
        self.assertEqual(told, [[], [(1, 2)], [(1, 3)]])

    def test_a_page_s_time_is_its_signal_s_whatever_the_blocks(self):
        first = times(blocks(self.pocsag))
        self.assertEqual(len(first), len(self.sent))
        for size in (1_280, 3_840, 7_919):
            with self.subTest(size=size):
                each = times(blocks(self.pocsag, size=size))
                self.assertAlmostEqual(each[2], self.address / CHANNEL_RATE_HZ, delta=0.001)
                for one, other in zip(each, first, strict=True):
                    self.assertAlmostEqual(one, other, delta=1e-5)


class CountTest(unittest.TestCase):
    def counts(self, addresses: list[int], every_s: float = 1.0) -> list[int]:
        """The count of pages told with each of the pages sent to
        ``addresses`` in turn, ``every_s`` apart."""
        decoder = pagers.PagersDecoder(CHANNEL_RATE_HZ, pagers.PLUGIN.defaults())
        counts = []
        for number, address in enumerate(addresses):
            transmission = modulator.Transmission([modulator.Page(address, 1)], 2400, 100, 30.0)
            output = decoder.process(Block(sky(transmission, 0.6), CHANNEL_RATE_HZ, FREQUENCY_HZ,
                                           START_S + number * every_s))
            assert output is not None
            counts.append(output.entities[str(address)]["pages"])
        return counts

    def test_the_counts_leave_with_the_addresses_that_the_results_let_go(self):
        self.assertEqual(self.counts([8, 16, 8, 24, 8]), [1, 1, 2, 1, 3])
        # As many addresses as the results keep, the one without a page the longest leaving first.
        with mock.patch.object(pagers, "ENTITIES_MAX", 2):
            self.assertEqual(self.counts([8, 16, 8, 24, 8, 16]), [1, 1, 2, 1, 3, 1])
        # An hour without a page.
        self.assertEqual(self.counts([8, 8, 16, 8], pagers.ADDRESS_S - 1), [1, 2, 1, 1])
        self.assertEqual(self.counts([8, 8], pagers.ADDRESS_S), [1, 1])

    def test_the_counts_go_on_through_new_settings_until_the_plugin_stops(self):
        # A round, then the decoder made again for new settings, as the core makes it, for another.
        first, decoder = decoding(PERIOD_S + 0.2)
        self.assertEqual({key: fields["pages"] for key, fields in merged(first).items()}["1000014"], 1)
        settings = {pagers.READ_AS.key: pagers.NUMERIC}
        carried, _ = decoding(PERIOD_S + 0.2, settings, decoder)
        counts = {key: fields["pages"] for key, fields in merged(carried).items()}
        self.assertEqual(sorted(set(counts.values())), [2])
        self.assertEqual(len(counts), 12)
        # A start begins without.
        anew, _ = decoding(PERIOD_S + 0.2, settings)
        self.assertEqual(sorted({fields["pages"] for fields in merged(anew).values()}), [1])


class OnlyTheseAddressesTest(unittest.TestCase):
    def test_the_others_are_dropped_where_they_are_decoded(self):
        outputs = decoded(PERIOD_S + 0.2, {"only": "1000003, 1000020-1000030"})
        self.assertEqual(sorted(merged(outputs)), ["1000003", "1000025"])
        self.assertEqual([message["address"] for output in outputs for message in output.messages],
                         ["1000003", "1000025"])

    def test_a_flex_group_s_message_keeps_the_capcodes_listed(self):
        outputs = decoded(PERIOD_S + 0.2, {"only": "1200004-1200006"})
        self.assertEqual(sorted(merged(outputs)), ["FLEX 1200004", "FLEX 1200005", "FLEX 1200006"])
        self.assertEqual([message["says"] for output in outputs for message in output.messages],
                         ["1200004, 1200005, FLEX 3200/4, alphanumeric: FLEX GROUP TEST",
                          "1200006, FLEX 1600/4, numeric: 042"])
        # The journal and the outputs name the capcodes kept alone.
        self.assertEqual([line for output in outputs for _, line in output.journal], [
            "FLEX|2027-01-15 08:00:12|3200/4/K/A|00.003|001200004 001200005|ALN|FLEX GROUP TEST",
            "FLEX: 2027-01-15 08:00:14 1600/4/B 00.004 [001200006] TON 042"])
        self.assertEqual([json.loads(frame.json)["capcodes"] for output in outputs for frame in output.frames],
                         [[1200004, 1200005], [1200006]])

    def test_none_kept_gives_no_output(self):
        self.assertEqual(decoded(PERIOD_S + 0.2, {"only": "7"}), [])

    def test_the_others_reach_neither_the_journal_nor_the_outputs(self):
        outputs = decoded(PERIOD_S + 0.2, {"only": "1000014"})
        self.assertEqual([line for output in outputs for _, line in output.journal],
                         ["POCSAG512: Address: 1000014  Function: 0  Numeric: 0123456789"])
        self.assertEqual([frame.line for output in outputs for frame in output.frames],
                         ["POCSAG512: Address: 1000014  Function: 0  Numeric: 0123456789"])

    def test_new_settings_leave_the_pages_to_the_addresses_kept_alone(self):
        outputs = decoded(PERIOD_S + 0.2)
        shown = [message for output in outputs for message in output.messages]
        for only, addresses in (("", None), ("1000003", ["1000003"]), ("7", []),
                                ("1200004", ["1200004"]), ("0-2097151", None)):
            with self.subTest(only=only):
                left = [pagers.still_shown(message, {"only": only}) for message in shown]
                if addresses is None:       # widened or emptied: nothing changes
                    self.assertEqual(left, shown)
                    continue
                self.assertEqual([message["address"] for message in left if message is not None], addresses)
                # As the decoder writes them with that setting, a group's capcodes kept alone.
                self.assertEqual([message for message in left if message is not None],
                                 [message for output in decoded(PERIOD_S + 0.2, {"only": only})
                                  for message in output.messages])
        entities = merged(outputs)
        self.assertEqual({key for key, fields in entities.items()
                          if pagers.still_shown(fields, {"only": "1000003, 1200005"}) == fields},
                         {"1000003", "FLEX 1200005"})
        self.assertEqual(sum(pagers.still_shown(fields, {"only": "1000003, 1200005"}) is None
                             for fields in entities.values()), len(entities) - 2)

    def test_the_counts_of_the_others_leave_with_them(self):
        decoder = decoding(PERIOD_S + 0.2)[1]
        self.assertGreater(len(decoder._heard), 2)
        narrowed = pagers.PagersDecoder(pocsag.CHANNEL_RATE_HZ, {"only": "1000003, 1200005"})
        narrowed.carry(decoder)
        self.assertEqual(set(narrowed._heard), {"1000003", "FLEX 1200005"})
        widened = pagers.PagersDecoder(pocsag.CHANNEL_RATE_HZ, {})
        widened.carry(narrowed)
        self.assertEqual(widened._heard, narrowed._heard)

    def test_the_setting_keeps_its_addresses_and_ranges_written_alike(self):
        only = pagers.ONLY
        self.assertEqual(only.checked(" 1000003 ,1000010 - 1000020,, 0, 2097151"),
                         "1000003, 1000010-1000020, 0, 2097151")
        self.assertEqual((only.checked(""), only.checked(" , ")), ("", ""))
        self.assertEqual(pagers.address_ranges("1000003, 1000010-1000020"), ((1_000_003, 1_000_003),
                                                                            (1_000_010, 1_000_020)))
        self.assertEqual(only.checked("0012"), "12")

    def test_the_setting_refuses_anything_else_saying_why(self):
        for text in ("abc", "1-", "-5", "2097152", "1 2", "1.5", "1;2", "١٢", "²"):
            with self.subTest(text=text), self.assertRaisesRegex(
                    ValueError, r"^Only these addresses: '.*' is not an address from 0 to 2097151, "
                                r"nor two joined by a hyphen$"):
                only = pagers.ONLY.checked(text)
                self.fail(only)
        with self.assertRaisesRegex(ValueError, "^Only these addresses: 20-10 runs backwards$"):
            pagers.ONLY.checked("20-10")


class ReadingTest(unittest.TestCase):
    """Read messages as (plugins.md, Pagers' decoding): Automatic keeps the
    reading whose characters make text, the function bits breaking a tie;
    Numeric or Alphanumeric imposes one."""

    def test_a_tone_only_page(self):
        for read_as in (pagers.AUTOMATIC, pagers.NUMERIC, pagers.ALPHANUMERIC):
            self.assertEqual(pagers.reading(page(()), read_as), ("tone only", ""))

    def test_automatic_keeps_the_reading_that_makes_text(self):
        text = modulator.alphanumeric_page(1, "Call back at the office", function=0)
        number = modulator.numeric_page(1, "U0612345678", function=3)
        self.assertEqual(pagers.reading(page(text.words, 0), pagers.AUTOMATIC),
                         ("alphanumeric", "Call back at the office"))
        self.assertEqual(pagers.reading(page(number.words, 3), pagers.AUTOMATIC), ("numeric", "U0612345678"))

    def test_the_function_bits_break_a_tie(self):
        # "140" read as an alphanumeric message is "A": both readings make text.
        words = modulator.numeric_page(1, "140").words
        self.assertEqual(pocsag.alphanumeric(words), "A")
        self.assertEqual(pagers.reading(page(words, 0), pagers.AUTOMATIC), ("numeric", "140"))
        self.assertEqual(pagers.reading(page(words, 3), pagers.AUTOMATIC), ("alphanumeric", "A"))

    def test_numeric_or_alphanumeric_imposes_its_reading(self):
        words = modulator.alphanumeric_page(1, "OK").words
        self.assertEqual(pagers.reading(page(words), pagers.NUMERIC), ("numeric", pocsag.numeric(words)))
        number = modulator.numeric_page(1, "123").words
        self.assertEqual(pagers.reading(page(number, 0), pagers.ALPHANUMERIC),
                         ("alphanumeric", pagers.shown(pocsag.alphanumeric(number))))

    def test_control_characters_are_written_by_their_names(self):
        words = modulator.alphanumeric_page(1, "LINE ONE\r\nLINE\tTWO\x7f").words
        self.assertEqual(pagers.reading(page(words), pagers.AUTOMATIC),
                         ("alphanumeric", "LINE ONE<CR><LF>LINE<HT>TWO<DEL>"))

    def test_a_message_s_line(self):
        sent = page(modulator.numeric_page(1, "123").words, 0)
        self.assertEqual(pagers.says("1000003", sent, "numeric", "123"), "1000003, POCSAG 1200, function 0, numeric: 123")
        self.assertEqual(pagers.says("1000003", sent, "numeric", ""), "1000003, POCSAG 1200, function 0, numeric, empty")
        self.assertEqual(pagers.says("1000003", page(()), "tone only", ""), "1000003, POCSAG 1200, function 3: tone only")


    def test_a_flex_message_s_type_and_line(self):
        def message(kind, text):
            return flex.Message(0.0, 3200, 4, "A", 0, 0, (1200001,), kind, text, 0)

        self.assertEqual(pagers.flex_reading(message("alphanumeric", "A\r\nB")), ("alphanumeric", "A<CR><LF>B"))
        self.assertEqual(pagers.flex_reading(message("numeric", "123")), ("numeric", "123"))
        self.assertEqual(pagers.flex_reading(message("tone", "042")), ("numeric", "042"))
        self.assertEqual(pagers.flex_reading(message("tone", "")), ("tone only", ""))
        self.assertEqual(pagers.flex_reading(message("binary", "0abcde")), ("binary", "0abcde"))
        sent = message("numeric", "")
        self.assertEqual(pagers.flex_says("1200001", sent, "numeric", "1"), "1200001, FLEX 3200/4, numeric: 1")
        self.assertEqual(pagers.flex_says("1200001", sent, "numeric", ""), "1200001, FLEX 3200/4, numeric, empty")
        self.assertEqual(pagers.flex_says("1200001", sent, "tone only", ""), "1200001, FLEX 3200/4: tone only")
        self.assertEqual(pagers.flex_key(1200001), "FLEX 1200001")
        self.assertEqual(pagers.protocol(sent), "FLEX 3200/4")
        self.assertEqual(pagers.protocol(page(())), "POCSAG 1200")


class JournalAndOutputsTest(unittest.TestCase):
    """The saved journal's multimon-ng lines and the two local outputs (pull request 7), FLEX's since FLEX's pull
    request 5."""

    @classmethod
    def setUpClass(cls):
        cls.outputs = decoded(PERIOD_S + 0.2)

    def test_the_journal_holds_multimon_ng_s_lines_at_each_page_s_time(self):
        journal = [entry for output in self.outputs for entry in output.journal]
        self.assertEqual([line for _, line in journal], [
            "POCSAG1200: Address: 1000003  Function: 3  Alpha:   TEST PAGE AT 1200 BAUDS",
            "POCSAG512: Address: 1000014  Function: 0  Numeric: 0123456789",
            "POCSAG2400: Address: 1000025  Function: 1 ",
            "POCSAG2400: Address: 1000036  Function: 3  Alpha:   TEST PAGE AT 2400 BAUDS",
            "FLEX|2027-01-15 08:00:05|1600/2/K/A|00.000|001200001|ALN|FLEX TEST AT 1600/2",
            "FLEX: 2027-01-15 08:00:08 3200/2/C 00.001 [001200002] NUM 0123456789",
            "FLEX|2027-01-15 08:00:12|3200/4/K/A|00.003|001200003 001200004 001200005|ALN|FLEX GROUP TEST",
            "FLEX: 2027-01-15 08:00:14 1600/4/B 00.004 [001200006] TON 042",
            "FLEX: 2027-01-15 08:00:14 1600/4/B 00.004 [001200007] TON ",
            "FLEX|2027-01-15 08:00:19|3200/4/K/D|00.006|001200008|ALN|"
            "FLEX TEST IN TWO FRAGMENTS, EACH IN A FRAME OF ITS OWN"])
        # Each line at its page's time, within the blocks' times, in order.
        times = [time_s for time_s, _ in journal]
        self.assertEqual(times, sorted(times))
        self.assertTrue(all(START_S <= time_s < START_S + PERIOD_S + 0.2 for time_s in times))
        # The first page's address codeword comes after the preamble, the synchronisation codeword and three frames.
        self.assertAlmostEqual(times[0], START_S + (576 + 32 + 3 * 64) / 1200, delta=0.002)

    def test_the_outputs_give_the_lines_and_a_json_object_per_page(self):
        frames = [frame for output in self.outputs for frame in output.frames]
        self.assertEqual(pagers.multimon_lines(frames).decode().splitlines(),
                         [line for output in self.outputs for _, line in output.journal])
        objects = [json.loads(line) for line in pagers.json_lines(frames).decode().splitlines()]
        self.assertEqual([{key: value for key, value in one.items() if key != "time"} for one in objects], [
            {"protocol": "POCSAG", "rate": 1200, "address": 1000003, "function": 3, "type": "alphanumeric",
             "message": "TEST PAGE AT 1200 BAUDS"},
            {"protocol": "POCSAG", "rate": 512, "address": 1000014, "function": 0, "type": "numeric",
             "message": "0123456789"},
            {"protocol": "POCSAG", "rate": 2400, "address": 1000025, "function": 1, "type": "tone only",
             "message": ""},
            {"protocol": "POCSAG", "rate": 2400, "address": 1000036, "function": 3, "type": "alphanumeric",
             "message": "TEST PAGE AT 2400 BAUDS"},
            {"protocol": "FLEX", "mode": "1600/2", "phase": "A", "cycle": 0, "frame": 0, "capcodes": [1200001],
             "type": "alphanumeric", "message": "FLEX TEST AT 1600/2"},
            {"protocol": "FLEX", "mode": "3200/2", "phase": "C", "cycle": 0, "frame": 1, "capcodes": [1200002],
             "type": "numeric", "message": "0123456789"},
            {"protocol": "FLEX", "mode": "3200/4", "phase": "A", "cycle": 0, "frame": 3,
             "capcodes": [1200003, 1200004, 1200005], "type": "alphanumeric", "message": "FLEX GROUP TEST"},
            {"protocol": "FLEX", "mode": "1600/4", "phase": "B", "cycle": 0, "frame": 4, "capcodes": [1200006],
             "type": "numeric", "message": "042"},
            {"protocol": "FLEX", "mode": "1600/4", "phase": "B", "cycle": 0, "frame": 4, "capcodes": [1200007],
             "type": "tone only", "message": ""},
            {"protocol": "FLEX", "mode": "3200/4", "phase": "D", "cycle": 0, "frame": 6, "capcodes": [1200008],
             "type": "alphanumeric", "message": "FLEX TEST IN TWO FRAGMENTS, EACH IN A FRAME OF ITS OWN"}])
        self.assertRegex(objects[0]["time"], r"^2027-01-15T08:0\d:\d\d\.\d{3}Z$")
        self.assertEqual(list(objects[0])[0], "time")
        self.assertEqual((pagers.multimon_lines([]), pagers.json_lines([])), (b"", b""))

    def test_a_line_writes_the_address_on_seven_characters_and_control_characters_by_their_names(self):
        short = pocsag.Page(0.0, 512, True, 42, 2, ())
        self.assertEqual(pagers.multimon_line(short, pagers.TONE_ONLY, ""), "POCSAG512: Address:      42  Function: 2 ")
        self.assertEqual(pagers.multimon_line(short, "numeric", ""), "POCSAG512: Address:      42  Function: 2  Numeric: ")
        sent = page(modulator.alphanumeric_page(1, "A\r\nB").words)
        kind, content = pagers.reading(sent, "automatic")
        self.assertEqual(pagers.multimon_line(sent, kind, content),
                         "POCSAG1200: Address: 1000003  Function: 3  Alpha:   A<CR><LF>B")
        self.assertEqual(json.loads(pagers.json_line(sent, kind, content, 0.0))["message"], "A<CR><LF>B")

    def test_a_flex_message_s_lines(self):
        def message(kind, text, capcodes=(1200001,)):
            return flex.Message(0.0, 3200, 4, "C", 14, 127, capcodes, kind, text, 0)

        def lines(sent):
            return pagers.flex_multimon_lines(sent, *pagers.flex_reading(sent), 1_800_000_000.0)

        # An alphanumeric message's control characters by their names; a group's other messages a line per capcode.
        self.assertEqual(lines(message("alphanumeric", "A\r\nB")),
                         ["FLEX|2027-01-15 08:00:00|3200/4/K/C|14.127|001200001|ALN|A<CR><LF>B"])
        self.assertEqual(lines(message("numeric", "123", (1, 1200002))),
                         ["FLEX: 2027-01-15 08:00:00 3200/4/C 14.127 [000000001] NUM 123",
                          "FLEX: 2027-01-15 08:00:00 3200/4/C 14.127 [001200002] NUM 123"])
        self.assertEqual(lines(message("binary", "0abcde 1fffff")),
                         ["FLEX: 2027-01-15 08:00:00 3200/4/C 14.127 [001200001] UNK 0abcde 1fffff"])
        sent = message("alphanumeric", "A\nB", (1200003, 1200004))
        heard = json.loads(pagers.flex_json_line(sent, *pagers.flex_reading(sent), 1_800_000_000.0))
        self.assertEqual(heard, {"time": "2027-01-15T08:00:00.000Z", "protocol": "FLEX", "mode": "3200/4",
                                 "phase": "C", "cycle": 14, "frame": 127, "capcodes": [1200003, 1200004],
                                 "type": "alphanumeric", "message": "A<LF>B"})


class PluginTest(unittest.TestCase):
    def test_the_vfo_s_channel_is_its_channel_s_width_and_rate_centred_on_the_vfo(self):
        self.assertEqual(pagers.PLUGIN.vfo_channel({"frequency_hz": FREQUENCY_HZ}),
                         pagers.ChannelInput(0.0, 17_000.0, 38_400.0, transition_hz=6_000.0))

    def test_its_channel_follows_its_frequency(self):
        self.assertIsNone(pagers._channel({}))
        self.assertIsNone(pagers._channel({"frequency_hz": 0}))
        channel = pagers._channel({"frequency_hz": FREQUENCY_HZ})
        self.assertEqual(channel, pagers.ChannelInput(FREQUENCY_HZ, 17_000.0, 38_400.0, transition_hz=6_000.0))

    def test_its_declaration(self):
        plugin = pagers.PLUGIN
        self.assertEqual((plugin.id, plugin.name, plugin.input, plugin.family), ("pagers", "Pagers", "vfo",
                                                                                  "private"))
        self.assertEqual([setting.key for setting in plugin.settings], ["listen", "frequency_hz", "read_as", "only"])
        self.assertTrue(pagers.FREQUENCY.planned)
        self.assertEqual(plugin.defaults(), {"listen": "vfo", "frequency_hz": 0, "read_as": "automatic", "only": ""})
        # Listen: the VFO's channel by default, or its channel at its Frequency (pull request 4).
        self.assertEqual(pagers.LISTEN.options, (("vfo", "The VFO"), ("channel", "Its channel")))
        self.assertEqual((plugin.input_setting, plugin.inputs), ("listen", ("vfo", "channel")))
        self.assertEqual([name for _, name in pagers.READ_AS.options], ["Automatic", "Numeric", "Alphanumeric"])
        self.assertEqual((plugin.entity_s, plugin.entity_names), (3600.0, ("address", "addresses")))
        # The line on the law under the settings' heading of private correspondence, as Decode's under the
        # family's (plugins.js' PRIVATE_LAW), and Only these addresses' hint while empty.
        self.assertEqual(plugin.notes, (("Private correspondence", pagers.LAW),))
        self.assertEqual((pagers.ONLY.group, pagers.ONLY.hint), ("Private correspondence", "Every address"))
        self.assertIn(f"export const PRIVATE_LAW = '{pagers.LAW}';", (WEB_DIR / "plugins.js").read_text())
        # Never suggested: no setting by the band plan's type; Send a page declared, greyed (pull request 8,
        # tests/test_pagers_send.py).
        self.assertEqual((dict(plugin.suggested), [function.id for function in plugin.transmit]), ({}, ["page"]))
        # Its journal saved in multimon-ng's lines with the common head, and its two local outputs (pull
        # request 7).
        self.assertEqual(plugin.journal, "multimon-ng")
        self.assertEqual([(output.name, output.label, output.port) for output in plugin.outputs],
                         [("multimonng", "multimon-ng", 8437), ("json", "JSON", 8436)])
        self.assertIsInstance(pagers.ONLY, Setting)

    def test_it_reserves_its_receiver_with_the_channel_its_image_and_the_dc_apart(self):
        # 256 kHz above the channel, at an RTL-SDR's 1.024 MS/s first, as AIS's (plugins.md, What Pagers is).
        reservation = pagers.PLUGIN.reserve({"frequency_hz": FREQUENCY_HZ})
        self.assertEqual((reservation.centre_hz, reservation.rates_hz[0]), (440_243_500.0, 1_024_000.0))
        self.assertEqual(list(reservation.rates_hz), sorted(reservation.rates_hz))
        for airspy in ({2_500_000.0, 10_000_000.0}, {3_000_000.0, 6_000_000.0}):    # the R2's rates, the Mini's
            self.assertTrue(airspy & set(reservation.rates_hz))
        self.assertLessEqual(reservation.rates_hz[-1], 8e6)     # a SoapySDR source's highest
        low, high = FREQUENCY_HZ - 8_500 - reservation.centre_hz, FREQUENCY_HZ + 8_500 - reservation.centre_hz
        self.assertLess(high, 0)        # all below the centre: its image, from -high to -low, lies apart
        self.assertLessEqual(-low, 0.65 * reservation.rates_hz[0] / 2)
        self.assertEqual(reservation.min_bandwidth_hz, 2 * -low)
        self.assertTrue(pagers.PLUGIN.describe()["reserves"])
        with self.assertRaisesRegex(ValueError, "^Pagers cannot reserve the receiver: its Frequency is not set$"):
            pagers.PLUGIN.reserve({"frequency_hz": 0})

    def test_every_reserved_rate_brings_the_channel_to_38_4_khz(self):
        for rate_hz in pagers.RESERVED_RATES_HZ:
            channel = _Channel(pagers._channel({"frequency_hz": FREQUENCY_HZ}), FREQUENCY_HZ + 256_000.0, rate_hz,
                               1.0)
            with self.subTest(rate_hz=rate_hz):
                low, high = pagers.PLUGIN.rates
                self.assertTrue(low <= channel.rate_hz <= high)


if __name__ == "__main__":
    unittest.main()
