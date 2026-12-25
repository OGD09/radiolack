"""Tests for the pagers' Send a page (radiolack/plugins/pagersend.py;
docs/design/plugins.md, Sending a page, greyed): the encoder's codewords
against the test modulator's, written apart (tests/pocsag_modulator.py),
and its I/Q read back by the plugin's own channel and decoder, into the
tests' lists, at every rate, fictitious addresses and call signs under
the Q prefix; the function's defaults ship empty, its own checks refuse
first, and its request is refused by ``transmit.request``. Nothing here
reaches a device nor ``transmit.Key``."""

import unittest
from unittest import mock

import numpy as np

from radiolack import bandplan, transmit
from radiolack.plugins import pagers, pagersend, pocsag
from radiolack.plugins.core import Block, _Channel
from tests import pocsag_modulator as modulator

SIGN = "QX0PG"
STATION = transmit.Station("QX0ST", ("2 m", "70 cm"), 0.0)
PLAN = bandplan.load_plan("europe")
DEVICE_RATE_HZ = 1_024_000.0
CENTRE_HZ = 440_100_000.0
FREQUENCY_HZ = 439_987_500.0


def codewords_of(bits: np.ndarray) -> list[int]:
    """The codewords after the preamble, without the synchronisation
    codewords, each batch's first."""
    words = [int("".join(map(str, bits[start:start + 32])), 2)
             for start in range(pagersend.PREAMBLE_BITS, len(bits), 32)]
    batches = [words[start:start + 17] for start in range(0, len(words), 17)]
    assert all(batch[0] == pocsag.SYNC and len(batch) == 17 for batch in batches)
    return [word for batch in batches for word in batch[1:]]


def read_back(bits: np.ndarray, baud: int) -> list[dict]:
    """The messages that the plugin's channel and decoder give of ``bits``
    sent as I/Q at the device's rate, at FREQUENCY_HZ, the receiver
    centred at CENTRE_HZ, a little silence on each side, over noise."""
    lead = np.zeros(baud // 4, np.int8)
    samples = pagersend.iq(np.concatenate((lead, bits, lead, lead)), baud, DEVICE_RATE_HZ,
                           FREQUENCY_HZ - CENTRE_HZ)
    rng = np.random.default_rng(5)
    samples = (0.5 * samples + rng.normal(0, 0.02, len(samples)) + 1j * rng.normal(0, 0.02, len(samples)))
    channel_input = pagers._channel({"frequency_hz": FREQUENCY_HZ})
    assert channel_input is not None
    channel = _Channel(channel_input, CENTRE_HZ, DEVICE_RATE_HZ, 1.0)
    decoder = pagers.PagersDecoder(channel.rate_hz, pagers.PLUGIN.defaults())
    messages = []
    for start in range(0, len(samples), 80_000):
        block = samples[start:start + 80_000].astype(np.complex64)
        output = decoder.process(Block(channel.filter.process(block), channel.rate_hz, FREQUENCY_HZ,
                                       1_800_000_000.0 + start / DEVICE_RATE_HZ))
        if output is not None:
            messages += output.messages
    return messages


class EncoderTest(unittest.TestCase):
    def test_check_bits_and_parity_as_the_modulator_writes_them(self):
        for data in (0, 1, 0x155555, 0x1FFFFF, 1 << 20 | 12345):
            with self.subTest(data=data):
                word = pagersend.codeword(data)
                self.assertEqual(word, modulator.codeword(data >> 20, data & 0xFFFFF))
                self.assertEqual((pocsag.syndrome(word >> 1), bin(word).count("1") % 2), (0, 0))

    def test_the_batches_as_the_modulator_lays_them_out(self):
        sent = [(1_000_003, 0, "numeric", "0123456789 -U[]"), (1_000_014, 3, "alphanumeric", "TEST PAGE"),
                (1_000_009, 1, "numeric", ""), (1_000_008, 2, "alphanumeric", "AGAIN")]
        bits = pagersend.encode(sent)
        self.assertEqual(list(bits[:pagersend.PREAMBLE_BITS]), [1, 0] * (pagersend.PREAMBLE_BITS // 2))
        self.assertEqual(codewords_of(bits), modulator.codewords([
            modulator.numeric_page(1_000_003, "0123456789 -U[]"),
            modulator.alphanumeric_page(1_000_014, "TEST PAGE", end=modulator.END_OF_TRANSMISSION),
            modulator.Page(1_000_009, 1),
            modulator.alphanumeric_page(1_000_008, "AGAIN", 2, end=modulator.END_OF_TRANSMISSION)]))

    def test_read_back_through_the_plugin_s_channel_and_decoder_at_every_rate(self):
        for baud in pocsag.BAUDS:
            for function, kind, message, says in (
                    (3, "alphanumeric", "TEST PAGE [1]", "alphanumeric: TEST PAGE [1]"),
                    (0, "numeric", "U0123 456-789", "numeric: U0123 456-789"),
                    (1, "numeric", "", "tone only")):
                with self.subTest(baud=baud, kind=kind, message=message):
                    settings = pagersend.Settings(address=2_000_001, function=function, kind=kind,
                                                  message=message, baud=baud)
                    messages = read_back(pagersend.transmission(settings, SIGN), baud)
                    separator = ": " if says == "tone only" else ", "
                    self.assertEqual([one["says"] for one in messages], [
                        f"2000001, POCSAG {baud}, function {function}{separator}{says}",
                        f"2000001, POCSAG {baud}, function 3, alphanumeric: {SIGN}"])

    def test_a_message_s_checks(self):
        for kind, message in (("numeric", "12A"), ("numeric", "1.2"), ("alphanumeric", "café"),
                              ("alphanumeric", "A\nB"), ("alphanumeric", "A" * 81), ("text", "")):
            with self.subTest(kind=kind, message=message), self.assertRaises(ValueError):
                pagersend.Settings(kind=kind, message=message)
        for changes in ({"address": -1}, {"address": 1 << 21}, {"function": 4}, {"baud": 9600},
                        {"frequency_hz": 0.0}, {"frequency_hz": float("nan")}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                pagersend.Settings(**changes)
        with self.assertRaises(ValueError):
            pagersend.encode([])


class SendTest(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch.dict(transmit._refused, clear=True), mock.patch.dict(transmit._reports, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_nothing_personal_ships(self):
        self.assertEqual(pagersend.SETTINGS, pagersend.Settings(on=False, address=None, function=0, kind="numeric",
                                                                message="", baud=1200, frequency_hz=None))
        (declared,) = pagers.PLUGIN.describe()["transmit"]
        self.assertEqual(declared, {
            "id": "page", "name": "Send a page",
            "line": "A page to a pager on the amateur paging frequency, with your call sign in an identification page",
            "settings": [{"label": "Address", "value": "None"}, {"label": "Function", "value": "0"},
                         {"label": "Message", "value": "Numeric, empty"}, {"label": "Rate", "value": "1200 bauds"},
                         {"label": "Frequency", "value": "The band plan's paging frequency, if any"}]})

    def test_the_band_plan_s_amateur_paging_frequency(self):
        self.assertEqual({name: pagersend.paging_frequency(bandplan.load_plan(name))
                          for name in ("europe", "france", "americas", "asia-pacific")},
                         {"europe": 439_987_500, "france": 439_987_500, "americas": None, "asia-pacific": None})

    def test_refused_by_the_function_first(self):
        on = pagersend.Settings(on=True, address=1_000_003, message="123")
        outside = "its channel lies outside the licence's bands"
        for station, settings, plan, why in (
                (STATION, pagersend.Settings(address=1_000_003), PLAN, "the function is off"),
                (transmit.STATION, on, PLAN, "no call sign"),
                (transmit.Station("QX0 ST", ("70 cm",)), on, PLAN, "the call sign is not one"),
                (transmit.Station("QXST", ("70 cm",)), on, PLAN, "the call sign is not one"),
                (STATION, pagersend.Settings(on=True), PLAN, "no address"),
                (STATION, on, bandplan.load_plan("americas"),
                 "no frequency: the band plan names no amateur paging frequency"),
                (transmit.Station("QX0ST", ("2 m",)), on, PLAN, outside),
                (STATION, pagersend.Settings(on=True, address=1, frequency_hz=152_240_000.0), PLAN, outside),
                (STATION, pagersend.Settings(on=True, address=1, frequency_hz=439_997_000.0), PLAN, outside)):
            with self.subTest(why=why, station=station.call_sign):
                self.assertEqual(pagersend.send(1, plan, station, settings), why)
        self.assertEqual(transmit._refused, {})

    def test_then_by_the_seam_never_logging_the_page(self):
        settings = pagersend.Settings(on=True, address=1_000_003, kind="alphanumeric", message="SECRET TEXT")
        with mock.patch.object(pagersend, "transmission", wraps=pagersend.transmission) as made, \
                self.assertLogs(transmit.log, "WARNING") as logged:
            refusal = pagersend.send(2, PLAN, STATION, settings)
        self.assertEqual(refusal, transmit.REFUSED)
        made.assert_called_once_with(settings, "QX0ST")
        self.assertEqual([transmit.refused("pagers", 2), transmit.refused("pagers", 1)], [1, 0])
        self.assertEqual(logged.output, ["WARNING:radiolack.transmit:plugin pagers: the pagers' Send a page sent 1 "
                                         "frames to transmit; Radiolack does not transmit"])
        self.assertNotIn("SECRET", "".join(logged.output))
        self.assertNotIn("1000003", "".join(logged.output))


if __name__ == "__main__":
    unittest.main()
