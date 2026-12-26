"""Tests for LoRa, the tenth plugin (radiolack/plugins/lora.py): its
channels, LoRa APRS's text, the raw frames, what each channel lets show,
and the plugin on the test modulator's band (tests/lora_modulator.py),
through the core's own filters."""

from __future__ import annotations

import dataclasses
import logging
import time
import unittest
from unittest import mock

import numpy as np

from radiolack import bandplan
from radiolack.plugins import core, lora
from radiolack.plugins.core import Block, Output, PluginRun
from radiolack.plugins.lora import PLUGIN, LoraDecoder
from radiolack.plugins.lora_phy import Frame
from tests import lora_modulator
from tests.lora_modulator import APRS_PREFIX, BAND_HZ, BAND_RAW, BAND_RAW_SHIFT_HZ, Band
from tests.test_plugins_core import Changes, eventually

PLAN = [(433_775_000, "LoRa APRS"), (869_525_000, "Meshtastic LongFast")]
PLANS = {plan: bandplan.load_plan(plan) for plan in bandplan.PLANS}
KNOWN = lora.channel(BAND_HZ, 125_000.0, "LoRa APRS")
FREE = lora.channel(BAND_HZ + BAND_RAW_SHIFT_HZ, 125_000.0, lora.FREE_LABEL)
FREE_SETTINGS = {"free_hz": int(BAND_HZ + BAND_RAW_SHIFT_HZ), "free_spreading": "8"}


def settings(**given: object) -> dict:
    return {**PLUGIN.defaults(), **given}


def frame(payload: bytes, *, sync_word: int = 0x12, spreading: int = 12, bandwidth_hz: float = 125_000.0,
          crc_passed: bool | None = True, inverted: bool = False) -> Frame:
    return Frame(0, spreading, bandwidth_hz, 1, sync_word, payload, crc_passed, 100.0, -7.26, -40.04, inverted, 20)


def read(decoder: LoraDecoder, *frames: Frame, channel: core.ChannelInput = KNOWN, now_s: float = 100.0) -> Output:
    output = Output()
    for each in frames:
        decoder._read(channel, each, now_s, output)
    return output


class ChannelsTest(unittest.TestCase):
    def test_at_first_lora_aprs_s_alone(self) -> None:
        self.assertEqual(PLUGIN.channels_for(PLUGIN.defaults(), PLAN), (KNOWN,))
        self.assertEqual((KNOWN.width_hz, KNOWN.rate_hz), (140_000.0, 250_000.0))
        self.assertEqual(PLUGIN.channels_for(PLUGIN.defaults(), []), ())

    def test_the_free_channel_once_its_frequency_is_typed(self) -> None:
        taken = PLUGIN.channels_for(settings(**FREE_SETTINGS), PLAN)
        self.assertEqual([(each.frequency_hz, each.label) for each in taken],
                         [(433_775_000.0, "LoRa APRS"), (433_975_000.0, "Free")])
        for value, _ in lora.FREE_BANDWIDTH.options:
            with self.subTest(bandwidth=value):
                free = PLUGIN.channels_for(settings(lora_aprs=False, free_bandwidth=value, **FREE_SETTINGS), PLAN)
                self.assertEqual([each.rate_hz for each in free], [2e3 * float(value)])

    def test_the_free_channel_on_a_known_one_is_that_one(self) -> None:
        self.assertEqual(PLUGIN.channels_for(settings(free_hz=433_775_000), PLAN), (KNOWN,))
        self.assertEqual(len(PLUGIN.channels_for(settings(free_hz=433_775_000, free_bandwidth="250"), PLAN)), 2)
        # Heard both ways while LoRaWAN is ticked, as the free channel is elsewhere, and counted as LoRaWAN's.
        self.assertEqual(PLUGIN.channels_for(settings(free_hz=433_775_000, lorawan=True), PLAN),
                         (dataclasses.replace(KNOWN, cost=1.3),))
        self.assertEqual(PLUGIN.channels_for(settings(lorawan=True), PLAN), (KNOWN,))

    @staticmethod
    def reservation(plan: str = "europe", **settings):
        return PLUGIN.reservation({**PLUGIN.defaults(), **settings}, PLANS[plan].decoder_frequencies("lora"))

    def test_reserved_it_tunes_clear_of_its_channels(self) -> None:
        for plan, settings, label, held in (
                ("europe", {}, "433 MHz", (433_775_000, 433_900_000)),
                ("france", {"band": "440"}, "440 MHz", (439_912_500,)),
                ("americas", {}, "433 MHz", (433_775_000,)),
                ("asia-pacific", {"band": "433"}, "433 MHz", (433_775_000,)),
                ("europe", {"free_hz": 434_855_000}, "433 MHz", (433_775_000, 433_900_000, 434_855_000)),
                # Without LoRa APRS, the free channel's own band, or the channel alone where none holds it.
                ("europe", {"lora_aprs": False, "free_hz": 439_900_000}, "440 MHz", (439_900_000,)),
                ("americas", {"lora_aprs": False, "free_hz": 780_000_000, "free_bandwidth": "500"}, "780.000 MHz",
                 (780_000_000,))):
            with self.subTest(plan=plan, settings=settings):
                found = self.reservation(plan, **settings)
                self.assertEqual((found.label, found.channels_hz), (label, held))
                channels = [each for each in lora._channels({**PLUGIN.defaults(), **settings},
                                                            PLANS[plan].decoder_frequencies("lora"))
                            if each.frequency_hz in held]
                for each in channels:
                    self.assertGreaterEqual(abs(each.frequency_hz - found.centre_hz) - each.width_hz / 2,
                                            lora.RESERVED_GUARD_HZ - 1)
                    self.assertIsNone(core.channel_waits(each, found.centre_hz, found.rates_hz[0]))
                    self.assertLessEqual(abs(each.frequency_hz - found.centre_hz) + each.width_hz / 2,
                                         lora.RESERVED_SHARE * found.rates_hz[0] / 2 + 1)
                self.assertEqual(sorted(found.rates_hz), sorted(lora.RESERVED_RATES_HZ))    # else its lower rates
        self.assertEqual(self.reservation().rates_hz, lora.RESERVED_RATES_HZ)
        self.assertEqual(self.reservation(free_hz=434_855_000).rates_hz[-2:], (1_200_000.0, 1_024_000.0))

    def test_every_band_of_every_plan_fits_an_rtl_sdr(self) -> None:
        for plan in PLANS:
            ticked = {"meshtastic": True, "lorawan": True}
            for band in PLUGIN.offered(settings(), PLANS[plan].decoder_frequencies("lora"))["band"]:
                with self.subTest(plan=plan, band=band):
                    found = self.reservation(plan, **ticked, band=band)
                    self.assertLessEqual(len(found.channels_hz), core.MAX_DECODED)
                    # At the highest rate that it takes where the first ones are beyond it.
                    rate_hz = next(rate_hz for rate_hz in found.rates_hz if rate_hz <= 2_400_000)
                    for frequency_hz in found.channels_hz:
                        each = lora.channel(frequency_hz, 250_000.0, "")
                        self.assertIsNone(core.channel_waits(each, found.centre_hz, rate_hz))

    def test_meshtastic_alone_reserves_its_own_channels(self) -> None:
        for plan, band, label, held in (
                ("europe", "868", "868 MHz", (869_525_000,)), ("europe", "automatic", "433 MHz", (433_875_000,)),
                # A national use comes after the others: Automatic takes the band that most use.
                ("americas", "automatic", "907 MHz", (906_875_000,)), ("americas", "903", "903 MHz", (903_875_000,)),
                ("asia-pacific", "923", "923 MHz", (922_875_000, 923_375_000, 923_875_000))):
            with self.subTest(plan=plan, band=band):
                found = self.reservation(plan, lora_aprs=False, meshtastic=True, band=band)
                self.assertEqual((found.label, found.channels_hz), (label, held))

    def test_meshtastic_s_channels_come_last_and_once_ticked(self) -> None:
        taken = PLUGIN.channels_for(settings(meshtastic=True, **FREE_SETTINGS), PLAN)
        self.assertEqual([(each.label, each.frequency_hz, each.rate_hz) for each in taken],
                         [("LoRa APRS", 433_775_000.0, 250_000.0), ("Free", 433_975_000.0, 250_000.0),
                          ("Meshtastic", 869_525_000.0, 500_000.0)])
        # Its default channel's box alone ticks nothing.
        self.assertEqual(PLUGIN.channels_for(settings(meshtastic_default=True), PLAN), (KNOWN,))

    def test_lorawan_s_channels_come_last_in_the_plan_s_order(self) -> None:
        def taken(plan: str, **given: object) -> list[float]:
            planned = PLANS[plan].decoder_frequencies("lora")
            channels = PLUGIN.channels_for(settings(**{"lora_aprs": False, "lorawan": True, **given}), planned)
            self.assertEqual({each.label for each in channels[len(channels) - 3:]}, {"LoRaWAN"})
            return [each.frequency_hz / 1e6 for each in channels]
        self.assertEqual(taken("france"), [868.1, 868.3, 868.5, 433.175, 433.375, 433.575])
        self.assertEqual(taken("france", lora_aprs=True)[:3], [433.775, 433.9, 439.9125])
        # The eight uplinks that a public network uses before the others of its plan.
        self.assertEqual(taken("americas")[:9], [903.9, 904.1, 904.3, 904.5, 904.7, 904.9, 905.1, 905.3, 916.8])
        # Every format of the longest plan, with a free channel, within the core's bound.
        self.assertGreater(len(taken("asia-pacific", lora_aprs=True, meshtastic=True, free_hz=100_000_000)), 200)

    def test_its_channels_count_by_their_cost(self) -> None:
        def decoded(plan: str, centre_hz: float, rate_hz: float, **given: object) -> list[float]:
            channels = PLUGIN.channels_for(settings(**given), PLANS[plan].decoder_frequencies("lora"))
            within = [each for each in channels if core.channel_waits(each, centre_hz, rate_hz) is None]
            return [each.frequency_hz / 1e6 for each in core.first_decoded(within)]
        # Asia-Pacific's five channels of Meshtastic's, all within a wide receiver's span: the first three.
        five = {"lora_aprs": False, "meshtastic": True}
        self.assertEqual(len([each for each in PLUGIN.channels_for(settings(**five),
                                                                  PLANS["asia-pacific"].decoder_frequencies("lora"))
                              if core.channel_waits(each, 920.8e6, 8e6) is None]), 5)
        self.assertEqual(decoded("asia-pacific", 920.8e6, 8e6, **five), [917.875, 919.875, 922.875])
        self.assertEqual(decoded("americas", 904.6e6, 2.4e6, lora_aprs=False, lorawan=True), [903.9, 904.1, 904.3, 904.5])
        # The free channel comes before them, and counts for one, or for two at 500 kHz.
        for bandwidth, cost, wan in (("125", 1, 3), ("250", 1, 3), ("500", 2, 3)):
            with self.subTest(bandwidth=bandwidth):
                given = {"lora_aprs": False, "lorawan": True, "free_hz": 904_600_000, "free_bandwidth": bandwidth}
                self.assertEqual(PLUGIN.channels_for(settings(**given), PLAN)[0].cost, cost)
                self.assertEqual(decoded("americas", 904.6e6, 2.4e6, **given),
                                 [904.6, 903.9, 904.1, 904.3, 904.5][:1 + wan])

    def test_a_reserved_receiver_s_channels_are_those_decoded(self) -> None:
        # Around 868 MHz with both formats: Meshtastic's and LoRaWAN's three default ones, 2 + 3 x 1.3 within six. At 433 MHz, beside
        # LoRa APRS's two, one of LoRaWAN's three.
        both = {"lora_aprs": False, "meshtastic": True, "lorawan": True}
        self.assertEqual(self.reservation("europe", **both, band="868").channels_hz,
                         (869_525_000, 868_100_000, 868_300_000, 868_500_000))
        self.assertEqual(self.reservation("europe", **{**both, "lora_aprs": True}, band="433").channels_hz,
                         (433_775_000, 433_900_000, 433_875_000, 433_175_000))
        for plan, planned in PLANS.items():
            named = planned.decoder_frequencies("lora")
            for ticked in (both, {**both, "meshtastic": False}, {**both, "lora_aprs": True}):
                for free_hz in (0, 868_950_000, 904_600_000):
                    given = settings(**ticked, free_hz=free_hz, free_bandwidth="500")
                    for band in PLUGIN.offered(given, named)["band"]:
                        with self.subTest(plan=plan, ticked=ticked, free_hz=free_hz, band=band):
                            try:
                                found = PLUGIN.reservation({**given, "band": band}, named)
                            except ValueError:      # a band of a format that is not ticked
                                continue
                            rate_hz = next(rate_hz for rate_hz in found.rates_hz if rate_hz <= 2_400_000)
                            within = [each for each in core.held_first(PLUGIN.channels_for(given, named), found.channels_hz)
                                      if core.channel_waits(each, found.centre_hz, rate_hz) is None]
                            decoded = {each.frequency_hz for each in core.first_decoded(within)}
                            self.assertLessEqual({each.frequency_hz for each in within} & set(found.channels_hz), decoded)

    def test_lorawan_reserved_holds_the_first_of_a_band_s_channels(self) -> None:
        for plan, band, label, held in (
                ("france", "automatic", "868 MHz", (868_100_000, 868_300_000, 868_500_000)),
                ("americas", "automatic", "903 MHz", tuple(range(903_900_000, 904_600_000, 200_000))),
                ("asia-pacific", "486", "486 MHz", tuple(range(486_300_000, 487_000_000, 200_000))),
                # A pair of AS923's, then the uplinks of another plan that lie near enough.
                ("asia-pacific", "920", "920 MHz", (921_400_000, 921_600_000, 919_600_000, 919_800_000))):
            with self.subTest(plan=plan, band=band):
                found = self.reservation(plan, lora_aprs=False, lorawan=True, band=band)
                self.assertEqual((found.label, found.channels_hz), (label, held))
                for frequency_hz in held:
                    self.assertGreaterEqual(abs(frequency_hz - found.centre_hz) - 70_000, lora.LEAST_GUARD_HZ - 1)

    def test_a_reservation_without_a_channel_says_why(self) -> None:
        for plan, settings, why in (
                ("americas", {"band": "440"}, "no channel to decode at 440 MHz: choose another Band in its settings"),
                ("europe", {"band": "440", "lora_aprs": False, "free_hz": 433_775_000}, "no channel to decode at 440 MHz"),
                ("europe", {"lora_aprs": False}, "no channel to decode: tick a format")):
            with self.subTest(plan=plan, settings=settings), self.assertRaisesRegex(ValueError, why):
                self.reservation(plan, **settings)

    def test_band_offers_the_bands_of_the_plan_in_use(self) -> None:
        def offered(plan: str, **settings) -> tuple[str, ...]:
            return PLUGIN.offered({**PLUGIN.defaults(), **settings}, PLANS[plan].decoder_frequencies("lora"))["band"]
        self.assertEqual({plan: offered(plan) for plan in PLANS},
                         {"europe": ("automatic", "433", "440", "865", "868", "918", "923"),
                          "france": ("automatic", "433", "440", "868"),
                          "americas": ("automatic", "433", "868", "903", "907", "912", "918", "920", "923"),
                          "asia-pacific": ("automatic", "433", "470", "486", "865", "868", "912", "918", "920",
                                           "923")})
        self.assertEqual(offered("france", free_hz=923_000_000), ("automatic", "433", "440", "868", "923"))
        # Every LoRa frequency of every plan lies in a band that Band may offer.
        for plan, each in PLANS.items():
            for frequency_hz, name in each.decoder_frequencies("lora"):
                with self.subTest(plan=plan, name=name):
                    self.assertIsNotNone(lora._band_of(frequency_hz))

    def test_its_errors_keep_to_their_type_and_lines(self) -> None:
        # It may hear private correspondence, which an error's text might quote.
        self.assertEqual((PLUGIN.family, PLUGIN.private_errors), ("open", True))
        run = PluginRun(PLUGIN, settings(), Changes(), plan=lambda: PLAN)
        self.addCleanup(run.join)
        self.addCleanup(run.stop)
        with mock.patch.object(LoraDecoder, "process", side_effect=ValueError("Q0AAA said hello")), \
                self.assertLogs("radiolack", logging.ERROR) as logs:
            run.feed(np.zeros(16_384, np.complex64), 1_024_000.0, BAND_HZ + 100_000, 1.0)
            eventually(lambda: run.state == "stopped")
        self.assertEqual(run.why, "ValueError")
        self.assertNotIn("hello", "".join(logs.output))


class PacketTest(unittest.TestCase):
    def test_reads_a_packet_as_tnc2_writes_it(self) -> None:
        packet = lora.packet_of(b"Q0AAA-7>APLRT1,Q1BCD,WIDE1-1*,WIDE2-1:>At: sea")
        assert packet is not None
        self.assertEqual(packet.tnc2(), "Q0AAA-7>APLRT1,Q1BCD,WIDE1-1*,WIDE2-1:>At: sea")
        self.assertEqual((packet.source.call_sign, packet.source.ssid), ("Q0AAA", 7))
        # The digipeaters before the latest one marked have repeated it too, as AX.25 marks them.
        self.assertEqual([hop.high for hop in packet.path], [True, True, False])
        self.assertEqual(packet.information, b">At: sea")

    def test_reads_addresses_in_small_letters(self) -> None:
        packet = lora.packet_of(b"q0aaa-7>aplrt1,Wide1-1*:>At sea")
        assert packet is not None
        self.assertEqual(packet.tnc2(), "Q0AAA-7>APLRT1,WIDE1-1*:>At sea")
        self.assertEqual((packet.source.call_sign, packet.source.ssid), ("Q0AAA", 7))

    def test_keeps_the_call_signs_that_ax25_cannot_carry(self) -> None:
        for text in ("Q0AAAAAA>APLRT1:>x", "Q0AAA-L4>APLRT1:>x", "Q0AAA-16>APLRT1:>x", "Q0AAA-0>APLRT1:>x"):
            with self.subTest(text=text):
                packet = lora.packet_of(text.encode())
                assert packet is not None
                self.assertEqual(packet.tnc2(), text)

    def test_refuses_what_is_no_packet(self) -> None:
        for text in (b"", b"hello", b"Q0AAA>APLRT1", b">APLRT1:x", b"Q0AAA:>x", b"Q0AAA>:x", b"Q0AAA*>APLRT1:x",
                     b"Q0AAA>APLRT1,:x", b"Q0AAA>APLRT1," + b",".join([b"W"] * 9) + b":x",
                     b"Q0\xc3\xa9>APLRT1:x", b"Q0AAA >APLRT1:x"):
            with self.subTest(text=text):
                self.assertIsNone(lora.packet_of(text))


class ReadTest(unittest.TestCase):
    def test_a_lora_aprs_station_with_what_heard_it(self) -> None:
        output = read(LoraDecoder(1e6, settings()),
                      frame(APRS_PREFIX + b"Q0AAA-7>APLRT1:!4630.00S/12215.00W>088/036/A=000131"))
        station = output.entities["Q0AAA-7"]
        self.assertEqual({key: station[key] for key in ("family", "colour", "callsign", "packets", "frequency_hz",
                                                       "spreading_factor", "bandwidth", "coding", "snr_db",
                                                       "level_dbfs")},
                         {"family": "lora_aprs", "colour": "lora_aprs", "callsign": "Q0AAA-7", "packets": 1,
                          "frequency_hz": 433_775_000, "spreading_factor": 12, "bandwidth": "125 kHz", "coding": "4/5", "snr_db": -7.3,
                          "level_dbfs": -40.0})
        self.assertAlmostEqual(station["latitude"], -46.5)
        self.assertEqual(station["shape"], "vehicle")
        message = output.messages[0]
        self.assertEqual((message["format"], message["frame"].split(":")[0], message["spreading_factor"]),
                         ("LoRa APRS", "Q0AAA-7>APLRT1", 12))
        self.assertNotIn("CRC", message["says"])

    def test_an_object_is_an_entity_of_the_format_that_its_station_removes(self) -> None:
        decoder = LoraDecoder(1e6, settings())
        output = read(decoder, frame(APRS_PREFIX + b"Q0AAA>APLRT1:;BUOY 1   *111111z4630.00S/12215.00W-"))
        self.assertEqual((output.entities["*BUOY 1"]["family"], output.entities["*BUOY 1"]["by"]),
                         ("lora_aprs", "Q0AAA"))
        self.assertNotIn("snr_db", output.entities["*BUOY 1"])
        output = read(decoder, frame(APRS_PREFIX + b"Q0AAA>APLRT1:;BUOY 1   *111111z4630.00S/12215.00W-"),
                      frame(APRS_PREFIX + b"Q0AAA>APLRT1:;BUOY 1   _111111z4630.00S/12215.00W-"))
        self.assertEqual((output.gone, sorted(output.entities)), (["*BUOY 1"], ["Q0AAA"]))

    def test_a_frame_of_no_known_format_shows_raw(self) -> None:
        decoder = LoraDecoder(1e6, settings())
        for count in (1, 2):
            output = read(decoder, frame(b"\x01\xfe", sync_word=0x57, spreading=8))
            (key, fields), = output.entities.items()
            self.assertGreater(len(key), 10)        # never a station's, object's or item's
            self.assertEqual((fields["family"], fields["sync_word"], fields["size_bytes"], fields["frames"]),
                             ("other", "0x57", 2, count))
        self.assertEqual(output.messages[0]["says"], "SF 8, 125 kHz, sync word 0x57, 2 bytes: 01 FE")
        self.assertEqual(output.messages[0]["format"], "Other")
        # LoRa APRS's prefix without a packet after it, a private frame with its sync word, an empty one.
        for payload in (APRS_PREFIX + b"no packet", b"private", b""):
            with self.subTest(payload=payload):
                self.assertEqual([fields["family"] for fields in read(decoder, frame(payload)).entities.values()],
                                 ["other"])

    def test_another_format_s_frames_show_on_the_free_channel_alone(self) -> None:
        decoder = LoraDecoder(1e6, settings(**FREE_SETTINGS))
        for sync_word in (0x2B, 0x34):
            with self.subTest(sync_word=sync_word):
                foreign = frame(bytes(20), sync_word=sync_word, spreading=8)
                self.assertEqual(read(decoder, foreign), Output())
                self.assertEqual(len(read(decoder, foreign, channel=FREE).messages), 1)
        # The free channel on a known one: its spreading factor alone.
        decoder = LoraDecoder(1e6, settings(free_hz=433_775_000, free_spreading="8"))
        self.assertEqual(len(read(decoder, frame(bytes(20), sync_word=0x2B, spreading=8)).messages), 1)
        self.assertEqual(read(decoder, frame(bytes(20), sync_word=0x2B, spreading=9)), Output())

    def test_lora_aprs_unticked_shows_raw_on_the_free_channel(self) -> None:
        output = read(LoraDecoder(1e6, settings(lora_aprs=False, **FREE_SETTINGS)),
                      frame(APRS_PREFIX + b"Q0AAA>APLRT1:>x"), channel=FREE)
        self.assertEqual([fields["family"] for fields in output.entities.values()], ["other"])

    def test_a_frame_without_a_crc_says_so_or_is_left_out(self) -> None:
        decoder = LoraDecoder(1e6, settings())
        output = read(decoder, frame(APRS_PREFIX + b"Q0AAA>APLRT1:>At sea", crc_passed=None))
        self.assertTrue(output.messages[0]["says"].endswith("At sea (no CRC)"))
        self.assertEqual(read(decoder, frame(b"x", sync_word=0x57, crc_passed=None)), Output())

    def test_a_decoder_made_again_keeps_the_counts(self) -> None:
        packet, raw = frame(APRS_PREFIX + b"Q0AAA>APLRT1:>x"), frame(b"x", sync_word=0x57)
        first = LoraDecoder(1e6, settings())
        read(first, packet, raw)
        second = LoraDecoder(2e6, settings(**FREE_SETTINGS))
        second.carry(first)
        output = read(second, packet, raw)
        self.assertEqual(output.entities.pop("Q0AAA")["packets"], 2)
        self.assertEqual([fields["frames"] for fields in output.entities.values()], [2])

    def test_the_raw_counts_kept_are_bounded(self) -> None:
        decoder = LoraDecoder(1e6, settings())
        with mock.patch.object(lora, "KEPT_RAW", 3):
            for sync_word in range(0x50, 0x58):
                read(decoder, frame(b"x", sync_word=sync_word))
        self.assertEqual(len(decoder._raw), 3)


class DecoderTest(unittest.TestCase):
    RATE_HZ = 1_024_000.0
    CENTRE_HZ = BAND_HZ + 150_000

    def feed(self, run: PluginRun, seconds: float, rate_scale: float = 1.0) -> None:
        """The band over noise, as a receiver whose clock runs
        ``rate_scale`` times its rate gives it, a block at a time, waiting
        for the plugin."""
        band, rng, size = Band(), np.random.default_rng(3), 65_536
        true_hz = self.RATE_HZ * rate_scale
        for number in range(int(seconds * true_hz / size) + 1):
            samples = (rng.standard_normal(size) + 1j * rng.standard_normal(size)).astype(np.complex64) * 0.05
            samples += band.samples(number * size / true_hz, true_hz, size, 0.05 * np.sqrt(2),
                                    BAND_HZ - self.CENTRE_HZ)
            deadline = time.monotonic() + 20
            while run._queued_s > 0.5 and time.monotonic() < deadline:
                time.sleep(0.002)
            run.feed(samples, self.RATE_HZ, self.CENTRE_HZ, 1000.0 + number * size / true_hz, rate_scale)

    def check(self, rate_scale: float) -> None:
        run = PluginRun(PLUGIN, settings(**FREE_SETTINGS), Changes(), plan=lambda: PLAN)
        self.addCleanup(run.join)
        self.addCleanup(run.stop)
        self.feed(run, Band().period_s + 0.5, rate_scale)
        eventually(lambda: len(run.results.since(0)[1]) >= len(lora_modulator.band()))
        entities = {entity["key"]: entity["fields"] for entity in run.results.since(0)[0]}
        raw = [fields for fields in entities.values() if fields["family"] == "other"]
        self.assertEqual(sorted(key for key in entities if entities[key]["family"] == "lora_aprs"),
                         ["Q0AAA-7", "Q3LMN-10", "Q5STU-12"])
        self.assertEqual([(fields["frequency_hz"], fields["spreading_factor"], fields["coding"]) for fields in raw],
                         [(int(BAND_HZ + BAND_RAW_SHIFT_HZ), 8, "4/8")])
        self.assertEqual((entities["Q3LMN-10"]["packets"], entities["Q5STU-12"]["humidity_pct"]), (2, 50.0))
        for fields in entities.values():
            self.assertAlmostEqual(fields["snr_db"], 12.0, delta=2.0)
        says = [message["fields"]["says"] for message in run.results.since(0)[1]]
        self.assertIn(BAND_RAW.hex(" ").upper(), "".join(says))

    def test_the_band_on_its_known_channel_and_the_free_one(self) -> None:
        self.check(1.0)

    def test_the_band_with_a_receiver_s_clock_far_off(self) -> None:
        # A clock 80 ppm fast, which the frequency's correction does not mend: a symbol's places by SF 12's end.
        self.check(1 + 80e-6)

    def test_a_channel_starts_again_after_a_rest_and_at_another_rate(self) -> None:
        decoder = LoraDecoder(self.RATE_HZ, settings())
        first = decoder._listen(KNOWN, 250_000.0, 0.0)
        self.assertIs(decoder._listen(KNOWN, 250_000.0, 1.0), first)
        self.assertIsNot(decoder._listen(KNOWN, 250_000.0, 1.1 + lora.IDLE_S), first)
        second = decoder._listen(KNOWN, 250_000.0, 12.0)
        self.assertIsNot(decoder._listen(KNOWN, 250_010.0, 12.1), second)
        self.assertEqual(len(decoder._listening), 1)

    def test_a_recording_s_last_frame_comes_at_its_end(self) -> None:
        sent = lora_modulator.Transmission(APRS_PREFIX + b"Q0AAA>APLRT1:>At sea", 9, 0.1, 10.0)
        scene = lora_modulator.Scene((sent,), sent.end_s + 1e-5, 4, 250_000.0)
        decoder = LoraDecoder(self.RATE_HZ, settings())
        samples = np.concatenate(list(scene.blocks(8_192)))
        self.assertIsNone(decoder.process(Block(samples, 250_000.0, BAND_HZ, 50.0, channel=KNOWN)))
        output = decoder.finish()
        assert output is not None
        self.assertEqual(list(output.entities), ["Q0AAA"])
        self.assertIsNone(decoder.finish())

    def test_a_setting_changed_during_a_frame_leaves_it_whole(self) -> None:
        # The core makes the decoder again at each change, and its channels' filters where the channels differ.
        sent = lora_modulator.Transmission(APRS_PREFIX + b"Q0AAA>APLRT1:>At sea, well off any coast", 9, 0.1, 10.0)
        scene = lora_modulator.Scene((sent,), sent.end_s + 0.3, 4, self.RATE_HZ, (BAND_HZ - self.CENTRE_HZ,))
        changes = ({"meshtastic_default": True}, {"band": "868"}, {"meshtastic": True}, FREE_SETTINGS, {"lorawan": True})
        size = 16_384
        run = PluginRun(PLUGIN, settings(), Changes(), queue_s=60.0, plan=lambda: PLAN)
        self.addCleanup(run.join)
        self.addCleanup(run.stop)
        given, turns = settings(), {round((0.1 + share * sent.seconds) * self.RATE_HZ / size): change
                                    for share, change in zip((0.1, 0.3, 0.5, 0.7, 0.9), changes)}
        self.assertEqual(len(turns), len(changes))
        for number, samples in enumerate(scene.blocks(size)):
            if number in turns:
                eventually(lambda: not run._queue)
                given = {**given, **turns[number]}
                run.configure(given)
            run.feed(samples, self.RATE_HZ, self.CENTRE_HZ, 1000.0 + (number + 1) * size / self.RATE_HZ)
        eventually(lambda: not run._queue and run.results.since(0)[1])
        run.stop()
        run.join()
        self.assertEqual([message["fields"]["frame"] for message in run.results.since(0)[1]],
                         [sent.payload[len(APRS_PREFIX):].decode()])

    def test_channels_that_come_and_go_during_a_frame_without_a_crc_leave_it_whole(self) -> None:
        # Such a frame, a network's answer for instance, is left out where samples of its channel are missing: none is
        # as others come beside it and leave.
        sent = lora_modulator.Transmission(APRS_PREFIX + b"Q0AAA>APLRT1:>At sea, well off any coast", 9, 0.1, 10.0,
                                           with_crc=False)
        scene = lora_modulator.Scene((sent,), sent.end_s + 0.3, 4, self.RATE_HZ, (BAND_HZ - self.CENTRE_HZ,))
        plan = [PLAN[0], (433_875_000, "Meshtastic LongFast")]
        size = 16_384
        run = PluginRun(PLUGIN, settings(), Changes(), queue_s=60.0, plan=lambda: plan)
        self.addCleanup(run.join)
        self.addCleanup(run.stop)
        given, changes = settings(), ({"meshtastic": True}, FREE_SETTINGS, {"meshtastic": False})
        turns = {round((0.1 + share * sent.seconds) * self.RATE_HZ / size): change
                 for share, change in zip((0.3, 0.5, 0.7), changes)}
        for number, samples in enumerate(scene.blocks(size)):
            if number in turns:
                eventually(lambda: not run._queue)
                given = {**given, **turns[number]}
                run.configure(given)
            run.feed(samples, self.RATE_HZ, self.CENTRE_HZ, 1000.0 + (number + 1) * size / self.RATE_HZ)
        eventually(lambda: not run._queue and run.results.since(0)[1])
        self.assertEqual([message["fields"]["frame"] for message in run.results.since(0)[1]],
                         [sent.payload[len(APRS_PREFIX):].decode()])

    def test_the_receivers_that_a_change_does_not_touch_go_on(self) -> None:
        wan = lora.channel(868_100_000.0, 125_000.0, "LoRaWAN")
        first = LoraDecoder(self.RATE_HZ, settings(**FREE_SETTINGS, lorawan=True))
        before = {each: first._listen(each, 250_000.0, 0.0) for each in (KNOWN, FREE, wan)}
        for change, changed in (({"meshtastic": True}, []), ({"free_spreading": "9"}, [FREE]),
                                ({"lorawan": False}, [FREE, wan])):     # which seeks the inverted chirps no more
            with self.subTest(change=change):
                second = LoraDecoder(self.RATE_HZ, settings(**{**FREE_SETTINGS, "lorawan": True, **change}))
                second.carry(first)
                second._listening = dict(second._listening)             # each change apart from the others
                after = {each: second._listen(each, 250_000.0, 0.1) for each in before}
                self.assertEqual([each for each in before if after[each] is not before[each]], changed)

    def test_a_network_s_answer_on_the_free_channel_over_a_known_one(self) -> None:
        answer = lora_modulator.wan_frame(41, b"", None, kind=lora_modulator.DOWNLINK)
        sent = lora_modulator.Transmission(answer, 9, 0.1, 10.0, sync_word=0x34, inverted=True, with_crc=False)
        samples = np.concatenate(list(lora_modulator.Scene((sent,), sent.end_s + 0.2, 4, 250_000.0).blocks(8_192)))
        for given, says in (({"free_hz": int(BAND_HZ)}, ["Downlink 41, no content (no CRC)"]), ({}, [])):
            with self.subTest(given=given):
                decoder = LoraDecoder(self.RATE_HZ, settings(lorawan=True, **given))
                output = decoder.process(Block(samples, 250_000.0, BAND_HZ, 50.0, channel=KNOWN))
                self.assertEqual([] if output is None else [message["says"] for message in output.messages], says)

    def test_a_frame_without_a_crc_that_a_loss_cuts_is_left_out(self) -> None:
        sent = lora_modulator.Transmission(APRS_PREFIX + b"Q0AAA>APLRT1:>At sea", 9, 0.1, 10.0, with_crc=False)
        samples = np.concatenate(list(lora_modulator.Scene((sent,), sent.end_s + 0.2, 4, 250_000.0).blocks(8_192)))
        cut, lost = round((0.1 + 0.6 * sent.seconds) * 250_000), 5_000

        def says(resumed: int, lost_s: float = 0.0, late_s: float = 0.0, recorded: bool = False) -> list[str]:
            """What a decoder says of the samples to ``cut``, then of those from ``resumed`` on."""
            decoder, said = LoraDecoder(self.RATE_HZ, settings()), []
            for part, end, each_s in ((samples[:cut], cut, 0.0), (samples[resumed:], len(samples), lost_s)):
                output = decoder.process(Block(part, 250_000.0, BAND_HZ, 50.0 + end / 250_000 + (late_s if end > cut else 0.0),
                                               channel=KNOWN, lost_s=each_s, recorded=recorded))
                said += [] if output is None else [message["says"] for message in output.messages]
            return said

        whole = ["Status: At sea (no CRC)"]
        self.assertEqual((says(cut), says(cut + lost, lost_s=lost / 250_000)), (whole, []))
        # A recording's holes show by its blocks' times alone, which its file rounds to the millisecond.
        self.assertEqual((says(cut, late_s=9e-4, recorded=True), says(cut + lost, recorded=True)), (whole, []))
        self.assertEqual(says(cut, late_s=-0.5, recorded=True), [])         # times that go back tell nothing sure


if __name__ == "__main__":
    unittest.main()
