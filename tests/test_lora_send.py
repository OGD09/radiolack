"""Tests for LoRa APRS's transmit functions (radiolack/plugins/lorasend.py;
docs/design/plugins.md, LoRa APRS's transmission, greyed): the modulator's
symbols against the test modulator's, written apart
(tests/lora_modulator.py), its I/Q read back by the plugin's own channel and
decoder, into the tests' lists; the functions' defaults ship empty, their
own checks refuse first, and each request is refused by
``transmit.request``. The stations are fictitious, under the Q prefix,
their positions far out at sea. Nothing here reaches a device nor
``transmit.Key``."""

import unittest
from unittest import mock

import numpy as np

from radiolack import bandplan, transmit
from radiolack.plugins import aprs, aprsfunctions, ax25, lora, lora_coding, lorasend
from radiolack.plugins.core import Block, Output, _Channel
from radiolack.plugins.lora_phy import Frame
from tests import lora_modulator

SEA = (-30.123456, -120.654321)     # far out in the Pacific
STATION = transmit.Station("QX0ST", ("70 cm",), 0.0)
PLAN = bandplan.load_plan("europe")
DEVICE_RATE_HZ = 1_024_000.0
CENTRE_HZ = 434_020_000.0
FREQUENCY_HZ = 433_775_000.0
ON = frozenset(lorasend.FUNCTIONS)


def read_back(data: bytes, spreading: int, parity_bits: int = 1) -> list[dict]:
    """The messages that the plugin's channel and decoder give of ``data``
    sent at the device's rate, the receiver centred at CENTRE_HZ, over
    noise."""
    rng = np.random.default_rng(7)
    taken = lora.channel(FREQUENCY_HZ, 125_000.0, "LoRa APRS")
    channel = _Channel(taken, CENTRE_HZ, DEVICE_RATE_HZ, 1.0)
    decoder = lora.LoraDecoder(DEVICE_RATE_HZ, lora.PLUGIN.defaults())
    silence = [np.zeros(lorasend.BLOCK, np.complex64)] * 4
    messages, at = [], 0
    for block in (*silence, *lorasend.iq(data, spreading, DEVICE_RATE_HZ, FREQUENCY_HZ - CENTRE_HZ, parity_bits),
                  *silence, *silence):
        noise = rng.normal(0, 0.02, len(block)) + 1j * rng.normal(0, 0.02, len(block))
        output = decoder.process(Block(channel.filter.process((0.5 * block + noise).astype(np.complex64)),
                                       channel.rate_hz, FREQUENCY_HZ, 1_800_000_000.0 + at / DEVICE_RATE_HZ,
                                       channel=taken))
        at += len(block)
        if output is not None:
            messages += output.messages
    return messages


class ModulatorTest(unittest.TestCase):
    def test_the_symbols_as_the_test_modulator_writes_them(self):
        for spreading in lorasend.SPREADING_FACTORS:
            for parity_bits in range(1, 5):
                for length in (2, 3, 47, 255):
                    data = bytes(np.random.default_rng(length).integers(0, 256, length, np.uint8))
                    with self.subTest(spreading=spreading, parity_bits=parity_bits, length=length):
                        self.assertEqual(lorasend.symbols(data, spreading, parity_bits), lora_modulator.symbols(
                            data, spreading, rate=parity_bits, low_data_rate=lora_modulator.low_rate(spreading)))

    def test_its_samples_as_the_test_modulator_s(self):
        data = lorasend.PREFIX + b"QX0ST>APZRLK:>At sea"
        sent = lora_modulator.Transmission(data, 9, 0.0, 0.0, shift_hz=20_000.0)
        made = np.concatenate(list(lorasend.iq(data, 9, 500_000.0, 20_000.0)))
        self.assertAlmostEqual(len(made) / 500_000.0, sent.seconds, places=5)
        self.assertAlmostEqual(lorasend.airtime(data, 9), sent.seconds, places=9)
        self.assertEqual(max(map(len, lorasend.iq(data, 9, 500_000.0))), lorasend.BLOCK)
        away = np.abs(made - sent.samples(np.arange(len(made)) / 500_000.0))
        self.assertLess(np.mean(away > 1e-3), 1e-3)     # a chirp's first or last sample alone, rounded either way

    def test_steady_and_without_a_jump(self):
        made = np.concatenate(list(lorasend.iq(lorasend.PREFIX + b"QX0ST>APZRLK:>At sea", 7, 1_024_000.0)))
        np.testing.assert_allclose(np.abs(made), 1.0, atol=1e-5)
        # Never faster than the band's edge, a fold's sample apart: no phase jump between two chirps.
        turns = np.angle(made[1:] * made[:-1].conj()) / (2 * np.pi) * 1_024_000.0
        self.assertLess(np.abs(turns).max(), 63_500.0)

    def test_what_it_refuses(self):
        for length in (1, 256):
            with self.subTest(length=length), self.assertRaises(ValueError):
                lorasend.symbols(bytes(length), 12)
        with self.assertRaises(ValueError):
            next(lorasend.iq(b"at sea", 12, 250_000.0, 70_000.0))
        for given in ({"on": frozenset({"meshtastic"})}, {"spreading": 6}, {"parity_bits": 5},
                      {"frequency_hz": float("nan")}):
            with self.subTest(given=given), self.assertRaises(ValueError):
                lorasend.Settings(**given)

    def test_the_header_reads_back(self):
        for length in (1, 47, 255):
            for with_crc in (False, True):
                header = lora_coding.Header(length, 3, with_crc)
                self.assertEqual(lora_coding.read_header(np.array(lora_coding.header_nibbles(header))), header)


class FramesTest(unittest.TestCase):
    """APRS's functions' frames, as LoRa APRS's, read back by the plugin."""

    def test_every_function_s_frame_reads_back(self):
        station = aprsfunctions.Functions("QX0ST", lambda: SEA)
        beacon = station.beacon(0.0)
        heard = [ax25.parse(ax25.ui_frame("APRS", "QX0AA-9", path, information)) for path, information in (
            ([], b":QX0ST    :Hello{12"), (["WIDE1-1"], b">On the air"))]
        frames = [beacon, station.message("QX0AA-9", "Good wind", 1.0), *station.heard(heard[0], 2.0),
                  *station.heard(heard[1], 3.0), ("kiss", ax25.ui_frame("APRS", "QX0ST-3", [], b">\x1c by KISS \xe2\x82\xac"))]
        self.assertEqual([function for function, _ in frames], list(("beacon", "messages", "acks", "digipeating", "kiss")))
        for (function, frame), spreading in zip(frames, (12, 7, 9, 11, 10)):
            with self.subTest(function=function):
                (message,) = read_back(lorasend.payload(frame), spreading)
                self.assertEqual((message["format"], message["frame"], message["spreading_factor"]),
                                 ("LoRa APRS", ax25.parse(frame).tnc2(), spreading))

    def test_a_beacon_stands_where_the_station_is(self):
        _, frame = aprsfunctions.Functions("QX0ST", lambda: SEA).beacon(0.0)
        packet = lora.packet_of(lorasend.payload(frame)[len(lorasend.PREFIX):])
        self.assertEqual(packet.tnc2(raw=True), "QX0ST>APZRLK,WIDE1-1:=3007.41S/12039.26W-")
        self.assertEqual(ax25.packet_frame(packet), frame)

    def test_a_reply_is_offered_to_lora_aprs_s_messages_alone(self):
        given = {**lora.PLUGIN.defaults(), "meshtastic": True, "meshtastic_default": True, "lorawan": True}
        decoder = lora.LoraDecoder(DEVICE_RATE_HZ, given)

        def told(payload, sync_word, inverted=False):
            output = Output()
            decoder._read(lora.channel(FREQUENCY_HZ, 125_000.0, lora.FREE_LABEL),
                          Frame(0, 12, 125_000.0, 1, sync_word, payload, True, 0.0, 5.0, -40.0, inverted, 20), 1.0, output)
            return output.messages

        _, message = aprsfunctions.Functions("QX0ST", lambda: SEA).message("QX0AA-9", "Good wind", 0.0)
        self.assertEqual([one.get("reply") for one in told(lorasend.payload(message), 0x12)], ["QX0ST"])
        others = [one for sent in (*lora_modulator.mesh(), *lora_modulator.wan())
                  for one in told(sent.payload, sent.sync_word, sent.inverted)]
        self.assertLessEqual({"Meshtastic", "LoRaWAN"}, {one["format"] for one in others})
        self.assertFalse([one for one in others if "reply" in one])

    def test_what_lora_aprs_does_not_carry(self):
        with self.assertRaisesRegex(ValueError, "not an AX.25 frame"):
            lorasend.payload(b"\xff" * 40)
        with self.assertRaisesRegex(ValueError, "255 bytes at most"):
            lorasend.payload(ax25.ui_frame("APRS", "QX0ST", [], b"x" * 250))


class SendTest(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch.dict(transmit._refused, clear=True), mock.patch.dict(transmit._reports, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.frame = ax25.ui_frame("APZRLK", "QX0ST", ["WIDE1-1"], b">SECRET TEXT")

    def send(self, function="messages", frame=None, station=STATION, settings=lorasend.Settings(on=ON), plan=PLAN,
             rate=None, radio=1):
        return lorasend.send(function, self.frame if frame is None else frame, radio, plan,
                             transmit.Rate() if rate is None else rate, 0.0, station, settings)

    def test_nothing_personal_ships(self):
        self.assertEqual(lorasend.SETTINGS, lorasend.Settings(frozenset(), None, 12, 1))
        declared = lora.PLUGIN.describe()
        self.assertEqual([function["id"] for function in declared["transmit"]], list(lorasend.FUNCTIONS))
        self.assertEqual([function["id"] for function in declared["transmit"]],
                         [function["id"] for function in aprs.PLUGIN.describe()["transmit"]])
        self.assertEqual(declared["transmit"][0]["settings"], [
            {"label": "Interval", "value": "30 min"}, {"label": "Symbol", "value": "House"},
            {"label": "Comment", "value": ""}])
        self.assertEqual(declared["transmit_part"], {
            "note": "LoRa APRS alone.", "why": "Meshtastic and LoRaWAN are received only.",
            "settings": [{"label": "Frequency", "value": "433.775 MHz"},
                         {"label": "Spreading factor", "value": "12, 4/5"}]})

    def test_every_band_plan_s_frequency_is_the_one_shown(self):
        for name in bandplan.PLANS:
            with self.subTest(plan=name):
                self.assertEqual(lorasend.aprs_frequency(bandplan.load_plan(name)), 433_775_000)

    def test_refused_by_the_function_first(self):
        outside = "its channel lies outside the licence's bands"
        at = lambda frequency_hz: lorasend.Settings(on=ON, frequency_hz=frequency_hz)  # noqa: E731
        for given, why in (
                ({"settings": lorasend.SETTINGS}, "the function is off"),
                ({"settings": lorasend.Settings(on=frozenset({"beacon"}))}, "the function is off"),
                ({"station": transmit.STATION}, "no call sign"),
                ({"station": transmit.STATION, "settings": lorasend.SETTINGS}, "no call sign"),
                ({"station": transmit.Station("QX0 ST", ("70 cm",))}, "the call sign is not one"),
                ({"station": transmit.Station("QX0ST", ("2 m",))}, outside),
                ({"settings": at(868_100_000.0)}, outside),
                ({"settings": at(430_050_000.0)}, outside),       # its centre within the band, its edge not
                ({"frame": b"\xff" * 40}, "not an AX.25 frame"),
                ({"frame": ax25.ui_frame("APZRLK", "QX0AA", [], b">Hello")}, "its source is not the station's call sign"),
                ({"rate": transmit.Rate(frames=0)}, "too many frames")):
            with self.subTest(why=why, given=given):
                self.assertEqual(self.send(**given), why)
        self.assertEqual(transmit._refused, {})
        with self.assertRaises(ValueError):
            self.send("meshtastic")

    def test_then_by_the_seam_never_logging_the_frame(self):
        for function in lorasend.FUNCTIONS:
            with self.subTest(function=function), self.assertLogs(transmit.log, "WARNING") as logged:
                self.assertEqual(self.send(function, radio=2), transmit.REFUSED)
            self.assertIn(transmit.ORIGINS[function], logged.output[0])
            self.assertNotIn("SECRET", logged.output[0])
            self.assertNotIn("QX0ST", logged.output[0])
        self.assertEqual([transmit.refused("lora", 2), transmit.refused("lora", 1)], [5, 0])


if __name__ == "__main__":
    unittest.main()
