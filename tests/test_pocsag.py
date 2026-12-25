"""Tests for POCSAG's blocks (radiolack/plugins/pocsag.py), on the test
modulator's pages (tests/pocsag_modulator.py): the BCH code's check bits
against the modulator's shift register, the idle and synchronisation
codewords, the correction of one and two bits and the refusal of three,
the numeric and alphanumeric contents, and the receiver on its channel at
each rate and in both polarities, up to 2.5 kHz off, whatever the blocks,
without the preamble, a codeword beyond correction, a transmission cut
short, samples lost, a message without an end, a transmission that stops
after a page's last word, a fade there, a voice channel beside it,
and the noise alone."""

import itertools
import unittest
from unittest import mock

import numpy as np

from radiolack.plugins import pocsag
from radiolack.plugins.core import ChannelInput, _Channel
from tests import pocsag_modulator as modulator

RATE_HZ = pocsag.CHANNEL_RATE_HZ
BATCH = pocsag.BATCH_CODEWORDS
CHANNEL = ChannelInput(0.0, pocsag.CHANNEL_WIDTH_HZ, RATE_HZ, transition_hz=pocsag.CHANNEL_TRANSITION_HZ)


def receive(scene, size=1280, corrections=None):
    """The pages that the receiver returns from the scene, through the
    core's channel filter, then half a second of noise; its corrections
    its own by default."""
    filtering = _Channel(CHANNEL, 0.0, scene.rate_hz, 1.0)
    receiver = (pocsag.Receiver(filtering.rate_hz) if corrections is None
                else pocsag.Receiver(filtering.rate_hz, corrections))
    end = scene.end + round(0.5 * scene.rate_hz)
    pages = []
    for start in range(0, end, size):
        pages += receiver.process(filtering.filter.process(scene.block(start, min(size, end - start))))
    return pages


class Beside:
    """A scene of one transmission with an NFM voice beside it, noise from
    300 to 3000 Hz at a deviation of 2.5 kHz at most, ``offset_hz`` away and
    ``stronger_db`` stronger than the transmission."""

    def __init__(self, scene, offset_hz, stronger_db):
        self.rate_hz, self.end = scene.rate_hz, scene.end
        count = scene.end + round(0.5 * scene.rate_hz)      # as receive() reads
        spectrum = np.fft.rfft(np.random.default_rng(7).normal(size=count))
        audio_hz = np.fft.rfftfreq(count, 1 / scene.rate_hz)
        spectrum[(audio_hz < 300) | (audio_hz > 3_000)] = 0
        audio = np.fft.irfft(spectrum, count)
        audio = np.clip(audio / (3 * audio.std()), -1, 1)
        turns = np.cumsum(offset_hz + 2_500.0 * audio) / scene.rate_hz
        self._samples = scene.block(0, count)
        after = np.mean(np.abs(self._samples[scene.end + 1_000:]) ** 2)
        during = np.mean(np.abs(self._samples[scene.end // 4:scene.end // 2]) ** 2)
        self._samples = self._samples + np.sqrt((during - after) * 10 ** (stronger_db / 10)) * np.exp(2j * np.pi * turns)

    def block(self, start, count):
        return self._samples[start:start + count].astype(np.complex64)


def carried(pages):
    return [(page.address, page.function, page.words) for page in pages]


def sent(pages):
    return [(page.address, page.function, page.words) for page in pages]


def address_times(transmission, rate_hz):
    """When each page's address codeword starts, in seconds, from the
    codewords' places."""
    stream = transmission.codewords()
    places = [place for place, word in enumerate(stream) if word >> 31 == 0 and word != modulator.IDLE]
    bits = [transmission.preamble_bits + place // 16 * 544 + 32 + place % 16 * 32 for place in places]
    return [transmission.start / rate_hz + transmission.delay_s + bit * transmission.bit_s for bit in bits]


def to_the_last_word(batches=2):
    """A page whose last word is its transmission's last codeword, and the
    codewords of its transmission, which no idle codeword ends."""
    page = modulator.Page(1_000_002, 3, tuple(range(1, BATCH * batches - 4)))
    stream = [modulator.IDLE] * 4 + [modulator.address_codeword(page.address, page.function)]
    return page, stream + [modulator.message_codeword(word) for word in page.words]


class Faded:
    """A scene of one transmission at ``share(elapsed)`` of its amplitude,
    ``elapsed`` in seconds from its start, the noise unchanged."""

    def __init__(self, scene, share):
        self.rate_hz, self.end = scene.rate_hz, scene.end
        self._scene, self._share = scene, share
        self._sent, = scene.transmissions

    def block(self, start, count):
        wave = self._sent.samples(start, count, self.rate_hz)
        elapsed = (np.arange(start, start + count) - self._sent.start) / self.rate_hz
        return self._scene.block(start, count) + ((self._share(elapsed) - 1) * wave).astype(np.complex64)


def some_pages():
    return [modulator.numeric_page(123_456, "0123 456-789 U[]"),
            modulator.Page(654_321, 2),
            modulator.alphanumeric_page(1_048_575, "TEST PAGE, a few words", end=modulator.END_OF_TRANSMISSION),
            modulator.alphanumeric_page(2_000_001, "TEST " + "LONGER " * 12)]


class CodeTest(unittest.TestCase):
    def test_the_modulator_s_codewords_pass(self):
        rng = np.random.default_rng(1)
        for _ in range(500):
            flag, content = int(rng.integers(0, 2)), int(rng.integers(0, 1 << 20))
            word = modulator.codeword(flag, content)
            with self.subTest(word=hex(word)):
                self.assertEqual(pocsag.syndrome(word >> 1), 0)
                self.assertEqual(pocsag.correct(word), (word, 0))

    def test_idle_and_synchronisation_codewords_are_codewords(self):
        self.assertEqual(pocsag.correct(pocsag.IDLE), (pocsag.IDLE, 0))
        self.assertEqual(modulator.codeword(0, pocsag.IDLE >> 11 & 0xFFFFF), pocsag.IDLE)
        # The synchronisation codeword is an address codeword's, which the modulator never sends.
        self.assertEqual(pocsag.correct(pocsag.SYNC), (pocsag.SYNC, 0))
        self.assertIn(pocsag.SYNC >> 13 & 0x3FFFF, modulator.RESERVED_PREFIXES)

    def test_a_codeword_s_complement_is_a_codeword(self):
        # Hence the polarity comes from the synchronisation codeword alone.
        word = modulator.codeword(1, 0x12345)
        self.assertEqual(pocsag.correct(word ^ 0xFFFFFFFF), (word ^ 0xFFFFFFFF, 0))

    def test_corrects_one_and_two_bits_parity_counted(self):
        for word in (modulator.codeword(0, 0x5A5A5), modulator.codeword(1, 0xFFFFF), pocsag.IDLE):
            for count in (1, 2):
                for places in itertools.combinations(range(32), count):
                    received = word ^ sum(1 << place for place in places)
                    with self.subTest(word=hex(word), places=places):
                        self.assertEqual(pocsag.correct(received), (word, count))
                        self.assertEqual(pocsag.correct(received, count), (word, count))
                        self.assertIsNone(pocsag.correct(received, count - 1))

    def test_never_takes_three_bits_for_another_codeword(self):
        for word in (modulator.codeword(0, 0x00001), modulator.codeword(1, 0xABCDE)):
            for places in itertools.combinations(range(32), 3):
                with self.subTest(word=hex(word), places=places):
                    self.assertIsNone(pocsag.correct(word ^ sum(1 << place for place in places)))


class ContentTest(unittest.TestCase):
    def test_numeric(self):
        for text in ("0123456789", " -U[]", "12345", "1", "999 123-4567 U"):
            with self.subTest(text=text):
                self.assertEqual(pocsag.numeric(modulator.numeric_page(8, text).words), text.rstrip(" "))
        # The spare character, 1010, sent bit 1 first, then spaces.
        self.assertEqual(pocsag.numeric((0b0101_0011_0011_0011_0011,)), ".")

    def test_alphanumeric(self):
        for text, end in (("TEST PAGE", None), ("Seven characters x 20 = 140 bits.ab", None),
                          ("Ends with EOT", modulator.END_OF_TRANSMISSION), ("Two\nlines", None), ("", 0x03)):
            with self.subTest(text=text, end=end):
                self.assertEqual(pocsag.alphanumeric(modulator.alphanumeric_page(8, text, end=end).words), text)

    def test_tone_only(self):
        page = pocsag.Page(0.0, 1200, False, 8, 1, ())
        self.assertTrue(page.tone_only)
        self.assertFalse(pocsag.Page(0.0, 1200, False, 8, 0, (0x33333,)).tone_only)


class ReceiverTest(unittest.TestCase):
    def test_each_rate_and_polarity(self):
        for (baud, inverted), offset_hz in zip(itertools.product(pocsag.BAUDS, (False, True)),
                                               itertools.cycle((2_500.0, -2_500.0, 900.0))):
            with self.subTest(baud=baud, inverted=inverted, offset_hz=offset_hz):
                transmission = modulator.Transmission(some_pages(), baud, 1_000, 20.0, offset_hz, inverted,
                                                      delay_s=1e-5, clock_ppm=-45.0 if inverted else 45.0,
                                                      phase=1.0)
                scene = modulator.Scene(RATE_HZ, [transmission], baud, transmission.end(RATE_HZ))
                pages = receive(scene)
                self.assertEqual(carried(pages), sent(transmission.pages))
                self.assertEqual({(page.baud, page.inverted, page.corrected) for page in pages}, {(baud, inverted, 0)})
                for page, expected in zip(pages, address_times(transmission, RATE_HZ)):
                    self.assertAlmostEqual(page.time_s, expected, delta=0.5 / baud + 5e-4)

    def test_whatever_the_blocks(self):
        rng = np.random.default_rng(2)
        transmissions = []
        start = 2_000
        for baud in (2400, 1200, 512):
            transmissions.append(modulator.Transmission([modulator.page(rng) for _ in range(3)], baud, start, 20.0,
                                                        -1_000.0, baud == 1200))
            start = transmissions[-1].end(RATE_HZ) + 10_000
        scene = modulator.Scene(RATE_HZ, transmissions, 3, transmissions[-1].end(RATE_HZ))
        expected = carried(receive(scene))
        self.assertEqual(sorted(expected), sorted(page for each in transmissions for page in sent(each.pages)))
        for size in (97, 4_096, 50_000, scene.end + RATE_HZ):
            with self.subTest(size=size):
                self.assertEqual(carried(receive(scene, int(size))), expected)

    def test_found_without_the_preamble_from_the_second_batch_s_codeword(self):
        pages = some_pages()
        long = modulator.Transmission(pages, 1200, 500, 20.0, preamble_bits=0)
        self.assertGreater(len(long.codewords()), 16)
        scene = modulator.Scene(RATE_HZ, [long], 4, long.end(RATE_HZ))
        self.assertEqual(carried(receive(scene)), sent(pages))
        # A single batch without a preamble: nothing confirms its codeword.
        short = modulator.Transmission([pages[0]], 1200, 500, 20.0, preamble_bits=0)
        self.assertEqual(len(short.codewords()), 16)
        scene = modulator.Scene(RATE_HZ, [short], 4, short.end(RATE_HZ))
        self.assertEqual(receive(scene), [])

    def test_a_codeword_found_alone_opens_nothing_while_another_rate_follows(self):
        filtering = _Channel(CHANNEL, 0.0, RATE_HZ, 1.0)
        pages = some_pages()
        for preamble_bits, found in ((0, []), (576, sent(pages))):
            with self.subTest(preamble_bits=preamble_bits):
                transmission = modulator.Transmission(pages, 1200, 500, 20.0, preamble_bits=preamble_bits)
                scene = modulator.Scene(RATE_HZ, [transmission], 4, transmission.end(RATE_HZ) + 20_000)
                receiver = pocsag.Receiver()
                # 2400 bauds follows a transmission whose next batch never comes.
                receiver._rates[pocsag.BAUDS.index(2400)].track = (10 ** 12, False, 0.0)
                self.assertEqual(carried(receiver.process(filtering.filter.process(scene.block(0, scene.end)))),
                                 found)

    def test_a_page_ends_with_a_transmission_that_stops_after_its_last_word(self):
        # As a transmitter sends that adds no idle codeword to a batch its page fills.
        for baud, level_db, batches in itertools.product(pocsag.BAUDS, (12.0, 30.0), (1, 2)):
            with self.subTest(baud=baud, level_db=level_db, batches=batches):
                page, stream = to_the_last_word(batches)
                sent_so = modulator.Transmission([page], baud, 2_000, level_db, offset_hz=-1_500.0, clock_ppm=40.0,
                                                 inverted=batches == 2, stream=stream)
                scene = modulator.Scene(RATE_HZ, [sent_so], 21, sent_so.end(RATE_HZ))
                self.assertEqual(carried(receive(scene)), sent([page]))

    def test_a_tone_only_page_s_address_codeword_takes_no_correction(self):
        tone, text = modulator.Page(8 * 125_000 + 7, 1), modulator.numeric_page(8 * 125_000 + 7, "42")
        address = modulator.address_codeword(tone.address, tone.function)
        batch = modulator.codewords([tone])
        for name, page, stream in (("an idle codeword ends it", tone, batch),
                                   ("the transmission's end ends it", tone, [modulator.IDLE] * 15 + [address]),
                                   ("it has a message", text, modulator.codewords([text]))):
            for wrong, baud in itertools.product((0, 1), pocsag.BAUDS):
                with self.subTest(name, wrong=wrong, baud=baud):
                    given = [word ^ wrong << 9 if word == address else word for word in stream]
                    sent_so = modulator.Transmission([page], baud, 2_000, 30.0, stream=given)
                    scene = modulator.Scene(RATE_HZ, [sent_so], 25, sent_so.end(RATE_HZ))
                    self.assertEqual(carried(receive(scene)), [] if wrong and page is tone else sent([page]))

    def test_its_last_word_beyond_correction_drops_it(self):
        page, stream = to_the_last_word()
        stream[-1] ^= 0b101 << 12
        sent_so = modulator.Transmission([page], 1200, 2_000, 30.0, stream=stream)
        self.assertEqual(receive(modulator.Scene(RATE_HZ, [sent_so], 22, sent_so.end(RATE_HZ))), [])

    def test_a_fade_where_a_batch_ends_drops_a_longer_page(self):
        # The page goes on for a batch after the fade, which hides its synchronisation codeword.
        page, stream = to_the_last_word(3)
        for baud in pocsag.BAUDS:
            sent_so = modulator.Transmission([page], baud, 2_000, 25.0, stream=stream)
            bit_s = sent_so.bit_s
            end_s = (sent_so.preamble_bits + 2 * pocsag.BATCH_BITS) * bit_s
            scene = modulator.Scene(RATE_HZ, [sent_so], 23, sent_so.end(RATE_HZ))
            fades = {"comes over 16 bits": lambda t: np.clip((end_s + 8 * bit_s - t) / (16 * bit_s), 0, 1),
                     "comes slowly, deepest there": lambda t: np.where(t < end_s, np.clip((end_s - t) / (300 * bit_s), 0.1, 1),
                                                                       0.0),
                     "comes before the last word ends": lambda t: np.where(t < end_s - 3 * bit_s, 1.0, 0.0),
                     "goes before the codeword ends": lambda t: np.where((t > end_s) & (t < end_s + 24 * bit_s), 0.0, 1.0)}
            for name, share in fades.items():
                with self.subTest(baud=baud, fade=name):
                    self.assertNotIn(page.address, [each.address for each in receive(Faded(scene, share))
                                                    if each.words != page.words])

    def test_samples_lost_where_a_batch_ends_drop_the_page(self):
        page, stream = to_the_last_word()
        for baud in pocsag.BAUDS:
            sent_so = modulator.Transmission([page], baud, 2_000, 30.0, stream=stream)
            scene = modulator.Scene(RATE_HZ, [sent_so], 24, sent_so.end(RATE_HZ) + round(RATE_HZ / 2))
            samples = _Channel(CHANNEL, 0.0, RATE_HZ, 1.0).filter.process(scene.block(0, scene.end))
            end = sent_so.end(RATE_HZ)
            for heard in (0, 16 * RATE_HZ / baud):      # up to the last word, and half a codeword of what follows
                with self.subTest(baud=baud, heard=heard):
                    receiver, cut = pocsag.Receiver(RATE_HZ), round(end + heard)
                    pages = receiver.process(samples[:cut]) + receiver.restart(500) + receiver.process(samples[cut + 500:])
                    self.assertEqual(pages, [])

    def test_a_voice_channel_beside_it_leaves_the_pages(self):
        # 12.5 kHz away and 18 dB stronger: a filter 20 kHz wide, its edges 9.2 kHz, lost them.
        rate_hz = 4 * RATE_HZ
        pages = some_pages()
        for baud, side in ((512, -1), (1200, 1)):
            with self.subTest(baud=baud):
                transmission = modulator.Transmission(pages, baud, 2_000, 25.0)
                scene = modulator.Scene(rate_hz, [transmission], 6, transmission.end(rate_hz))
                found = receive(Beside(scene, side * 12_500.0, 18.0))
                self.assertEqual(carried(found), sent(pages))

    def test_a_codeword_beyond_correction_drops_its_page_alone(self):
        pages = some_pages()
        stream = modulator.codewords(pages)
        third = [place for place, word in enumerate(stream) if word == modulator.address_codeword(1_048_575, 3)][0]
        # One bit corrected by default, the owner's choice at the spike; two when asked; never three.
        for flips, corrections, kept in ((0b100 << 12, None, True), (0b101 << 12, None, False),
                                         (0b101 << 12, 2, True), (0b10101 << 3, 2, False)):
            with self.subTest(flips=bin(flips), corrections=corrections):
                transmission = modulator.Transmission(pages, 2400, 700, 20.0, errors={third + 1: flips})
                scene = modulator.Scene(RATE_HZ, [transmission], 5, transmission.end(RATE_HZ))
                found = receive(scene, corrections=corrections)
                self.assertEqual(carried(found), sent(pages if kept else pages[:2] + pages[3:]))
                if kept:
                    self.assertEqual([page.corrected for page in found], [0, 0, bin(flips).count("1"), 0])

    def test_a_page_that_nothing_ends_is_dropped(self):
        first = modulator.numeric_page(8 * 1_000 + 1, "123")
        cut = modulator.alphanumeric_page(8 * 2_000, "A" * 42)       # frame 0, 15 message codewords
        self.assertEqual(len(cut.words), 15)
        stream = modulator.codewords([first])[:16] + [modulator.address_codeword(cut.address, cut.function)]
        stream += [modulator.message_codeword(word) for word in cut.words]
        transmission = modulator.Transmission([first, cut], 1200, 300, 20.0, stream=stream)
        scene = modulator.Scene(RATE_HZ, [transmission], 6, transmission.end(RATE_HZ))
        self.assertEqual(carried(receive(scene)), sent([first, cut]))   # the transmission's end ended it
        # Its carrier held after its last bit: nothing tells the page from one that goes on.
        end, block = transmission.end(RATE_HZ), scene.block
        amplitude = np.sqrt(np.mean(np.abs(block(end - 1_000, 1_000)) ** 2))
        with mock.patch.object(scene, "block", lambda start, count: (
                block(start, count) + amplitude * (np.arange(start, start + count) >= end)).astype(np.complex64)):
            self.assertEqual(carried(receive(scene)), sent([first]))

    def test_samples_lost_drop_the_page_being_read_alone(self):
        # Five long pages, a short one before the second in its batch.
        pages = [modulator.alphanumeric_page(8 * (1_000 + place) + 2, f"PAGE {place} " + "A FEW WORDS MORE " * 4)
                 for place in range(5)]
        pages.insert(1, modulator.numeric_page(8 * 2_000, "123"))
        for baud in pocsag.BAUDS:
            transmission = modulator.Transmission(pages, baud, 500, 30.0)
            scene = modulator.Scene(RATE_HZ, [transmission], 9, transmission.end(RATE_HZ) + round(0.2 * RATE_HZ))
            times = address_times(transmission, RATE_HZ)
            missing = round(5 * 32 / baud * RATE_HZ)    # five codewords: at 2400 bauds, two of the radio's blocks
            for after, told in ((5.0, True), (5.4, True), (5.0, False)):
                with self.subTest(baud=baud, after=after, told=told):
                    first = round((times[2] + after * 32 / baud) * RATE_HZ)
                    receiver = pocsag.Receiver()
                    found = receiver.process(scene.block(0, first))
                    if told:
                        # The batch that the loss cuts ends the first page and holds the short one, both whole.
                        found += receiver.restart(missing)
                        self.assertEqual(carried(found), sent(pages[:2]))
                    found += receiver.process(scene.block(first + missing, scene.end - first - missing))
                    if not told:                        # between two codewords, nothing else tells of the loss
                        wrong = [page for page in carried(found) if page not in sent(pages)]
                        self.assertEqual([address for address, _, _ in wrong][:1], [pages[2].address])
                        continue
                    self.assertEqual(carried(found), sent(pages[:2] + pages[3:]))
                    # The times of the pages that follow count the samples missing.
                    for page, expected in zip(found, times[:2] + times[3:]):
                        self.assertAlmostEqual(page.time_s, expected, delta=0.5 / baud + 5e-4)
                    self.assertAlmostEqual(receiver.read_s, scene.end / RATE_HZ, delta=1e-9)

    def test_a_message_longer_than_any_is_dropped(self):
        pages = [modulator.alphanumeric_page(8 * 1_000, "A" * 80), modulator.numeric_page(8 * 2_000, "123")]
        transmission = modulator.Transmission(pages, 2400, 500, 30.0)
        scene = modulator.Scene(RATE_HZ, [transmission], 10, transmission.end(RATE_HZ))
        for most, kept in ((len(pages[0].words), pages), (len(pages[0].words) - 1, pages[1:])):
            with self.subTest(most=most), mock.patch.object(pocsag, "MESSAGE_WORDS_MAX", most):
                self.assertEqual(carried(receive(scene)), sent(kept))

    def test_the_measure_s_scene(self):
        scene = modulator.alone(RATE_HZ, 3, 7, levels=(20.0,))
        pages = receive(scene)
        self.assertEqual(sorted(carried(pages)),
                         sorted(page for each in scene.transmissions for page in sent(each.pages)))

    def test_noise_alone(self):
        receiver = pocsag.Receiver()
        self.assertEqual(receiver.process(np.zeros(0, np.complex64)), [])
        self.assertEqual(receive(modulator.quiet(RATE_HZ, 30.0, 8), size=38_400), [])

    def test_refuses_what_it_cannot_decode(self):
        with self.assertRaises(ValueError):
            pocsag.Receiver(48_000.0)
        with self.assertRaises(ValueError):
            pocsag.Receiver(corrections=3)


if __name__ == "__main__":
    unittest.main()
