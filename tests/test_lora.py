"""Tests for LoRa, the tenth plugin (radiolack/plugins/lora.py): its
channels, LoRa APRS's text, the raw frames, what each channel lets show,
and the plugin on the test modulator's band (tests/lora_modulator.py),
through the core's own filters."""

from __future__ import annotations

import logging
import time
import unittest
from unittest import mock

import numpy as np

from radiolack.plugins import core, lora
from radiolack.plugins.core import Block, Output, PluginRun
from radiolack.plugins.lora import PLUGIN, LoraDecoder
from radiolack.plugins.lora_phy import Frame
from tests import lora_modulator
from tests.lora_modulator import APRS_PREFIX, BAND_HZ, BAND_RAW, BAND_RAW_SHIFT_HZ, Band
from tests.test_plugins_core import Changes, eventually

PLAN = [(433_775_000, "LoRa APRS"), (869_525_000, "Meshtastic LongFast")]
KNOWN = lora.channel(BAND_HZ, 125_000.0, "LoRa APRS")
FREE = lora.channel(BAND_HZ + BAND_RAW_SHIFT_HZ, 125_000.0, lora.FREE_LABEL)
FREE_SETTINGS = {"free_hz": int(BAND_HZ + BAND_RAW_SHIFT_HZ), "free_spreading": "8"}


def settings(**given: object) -> dict:
    return {**PLUGIN.defaults(), **given}


def frame(payload: bytes, *, sync_word: int = 0x12, spreading: int = 12, crc_passed: bool | None = True) -> Frame:
    return Frame(0, spreading, 125_000.0, 1, sync_word, payload, crc_passed, 100.0, -7.26, -40.04, False, 20)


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

    def test_keeps_the_call_signs_that_ax25_cannot_carry(self) -> None:
        for text in ("Q0AAAAAA>APLRT1:>x", "Q0AAA-L4>APLRT1:>x", "Q0AAA-16>APLRT1:>x", "Q0AAA-0>APLRT1:>x"):
            with self.subTest(text=text):
                packet = lora.packet_of(text.encode())
                assert packet is not None
                self.assertEqual(packet.tnc2(), text)

    def test_refuses_what_is_no_packet(self) -> None:
        for text in (b"", b"hello", b"Q0AAA>APLRT1", b">APLRT1:x", b"Q0AAA:>x", b"Q0AAA>:x", b"Q0AAA*>APLRT1:x",
                     b"q0aaa>APLRT1:x", b"Q0AAA>APLRT1,:x", b"Q0AAA>APLRT1," + b",".join([b"W"] * 9) + b":x",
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


if __name__ == "__main__":
    unittest.main()
