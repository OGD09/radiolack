"""Tests for the transmit path's frames and modulation
(docs/design/outputs-and-transmit.md, The path, steps 4 and 5, and
Safeguards, 4): AX.25's and APRS's writers (radiolack/plugins/ax25.py and
aprs.py) and the AFSK and FM modulator (radiolack/plugins/afsk.py), read
back by Radiolack's own decoders, into the tests' own lists. Nothing here
goes through ``transmit.request`` or reaches a device: the modulator's
output is an array that the decoders read. The tests' own modulator
(tests/afsk_modulator.py), written apart, checks the bits; the stations
are fictitious, under the Q prefix, their positions far out at sea."""

import math
import unittest

import numpy as np

from radiolack.plugins import afsk, aprs, ax25
from radiolack.plugins.core import Block, ChannelInput, _Channel
from tests import afsk_modulator as modulator

SEA = (-30.123456, -120.654321)     # far out in the Pacific


def heard(audio: np.ndarray) -> list[ax25.Packet]:
    """The packets that APRS's demodulator finds in audio at 12 kHz."""
    return afsk.AfskDemodulator().process(audio)


class FrameWriterTest(unittest.TestCase):
    def test_a_ui_frame_reads_back_field_for_field(self):
        frame = ax25.ui_frame("APZ001", "QX0AA-7", ["WIDE1-1", "WIDE2-2"], b">On the air")
        packet = ax25.parse(frame)
        self.assertEqual((str(packet.destination), str(packet.source), [str(one) for one in packet.path],
                          packet.information), ("APZ001", "QX0AA-7", ["WIDE1-1", "WIDE2-2"], b">On the air"))
        # A command, as AX.25 2.0 writes it: the destination's bit set, the source's clear; no digipeater yet.
        self.assertEqual((packet.destination.high, packet.source.high), (True, False))
        self.assertFalse(any(one.high for one in packet.path))
        self.assertEqual(packet.frame, frame)

    def test_refuses_what_ax25_would_not_carry(self):
        for text in ("", "QX0AAAA", "qx0aa", "QX0-AA", "QX0AA-16", "QX0AA-01", "QX0AA-", "QX0É"):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "call sign|SSID"):
                ax25.address(text)
        with self.assertRaisesRegex(ValueError, "addresses"):
            ax25.ui_frame("APZ001", "QX0AA", ["WIDE1-1"] * 9, b"")
        with self.assertRaisesRegex(ValueError, "256 bytes"):
            ax25.ui_frame("APZ001", "QX0AA", [], bytes(257))

    def test_the_bits_on_the_air_agree_with_the_tests_modulator(self):
        # The FCS from a table and the stuffing here; bit after bit there.
        frame = ax25.ui_frame("APZ001", "QX0AA", ["WIDE1-1"], b"\xff" * 40 + b"\x7e\x7e" + bytes(range(32)))
        bits = ax25.hdlc_bits([frame], 30, 3)
        self.assertEqual(bits.tolist(), modulator.hdlc_bits(frame + modulator.fcs(frame), 30, 3))
        self.assertEqual(ax25.nrzi(bits).astype(int).tolist(), modulator.tones(bits.tolist()))
        with self.assertRaisesRegex(ValueError, "flag before and after"):
            ax25.hdlc_bits([frame], 0, 3)

    def test_several_frames_share_one_preamble_and_a_flag_between_them(self):
        frames = [ax25.ui_frame("APZ001", f"QX0A{letter}", [], f">{letter}".encode()) for letter in "BCD"]
        packets = []
        decoder = ax25.HdlcDecoder()
        for index, tone in enumerate(ax25.nrzi(ax25.hdlc_bits(frames, 2, 1)).tolist()):
            packet = decoder.push(tone, index)
            if packet is not None:
                packets.append(packet.frame)
        self.assertEqual(packets, frames)


class DigipeatedTest(unittest.TestCase):
    def path(self, path, station="QX0DI-1", source="QX0AA-7"):
        frame = ax25.digipeated(ax25.parse(ax25.ui_frame("APZ001", source, path, b">Hi")), station)
        return None if frame is None else ax25.parse(frame).tnc2()

    def test_the_fill_in_alias_is_used_up_and_traced(self):
        self.assertEqual(self.path(["WIDE1-1", "WIDE2-1"]), "QX0AA-7>APZ001,QX0DI-1,WIDE1*,WIDE2-1:>Hi")
        # Eight digipeaters already: the call sign takes the alias's place.
        full = ["WIDE1-1"] + [f"QX0R{index}" for index in range(7)]
        self.assertEqual(self.path(full), "QX0AA-7>APZ001,QX0DI-1*," + ",".join(full[1:]) + ":>Hi")

    def test_its_own_call_sign_next_is_marked_repeated(self):
        self.assertEqual(self.path(["QX0DI-1", "WIDE2-1"]), "QX0AA-7>APZ001,QX0DI-1*,WIDE2-1:>Hi")

    def test_leaves_the_frames_that_do_not_ask_it(self):
        self.assertIsNone(self.path([]))
        self.assertIsNone(self.path(["WIDE2-1"]))                    # not a fill-in's alias
        self.assertIsNone(self.path(["QX0DI-2"]))                    # another SSID
        self.assertIsNone(self.path(["WIDE1-1"], source="QX0DI-1"))  # its own frame
        repeated = ax25.digipeated(ax25.parse(ax25.ui_frame("APZ001", "QX0AA", ["QX0DI-1"], b">Hi")), "QX0DI-1")
        self.assertIsNone(ax25.digipeated(ax25.parse(repeated), "QX0DI-1"))     # once only


class AprsWriterTest(unittest.TestCase):
    def read(self, information):
        return aprs.read(ax25.parse(ax25.ui_frame("APZ001", "QX0AA", [], information)))

    def test_a_position_reads_back_to_the_hundredth_of_a_minute(self):
        latitude, longitude = SEA
        information = aprs.position_field(latitude, longitude, "/", "-", "Fixed station")
        self.assertEqual(information, b"=3007.41S/12039.26W-Fixed station")
        report = self.read(information)
        self.assertAlmostEqual(report.fields["latitude"], latitude, delta=0.5 / 6000)
        self.assertAlmostEqual(report.fields["longitude"], longitude, delta=0.5 / 6000)
        self.assertEqual((report.fields["symbol"], report.fields["comment"]), ("House", "Fixed station"))
        # Without messaging, on the alternate table; a minute that rounds up carries into the degree.
        self.assertEqual(aprs.position_field(-30.999999, 0.0, "\\", "#", messaging=False),
                         b"!3100.00S\\00000.00E#")

    def test_a_message_and_its_acknowledgement_read_back(self):
        self.assertEqual(self.read(aprs.message_field("QX0BB-9", "See you at sea", "42")).says,
                         "Message to QX0BB-9: See you at sea (number 42)")
        self.assertEqual(self.read(aprs.message_field("QX0BB", "No answer needed")).says,
                         "Message to QX0BB: No answer needed")
        self.assertEqual(aprs.ack_field("QX0BB-9", "42"), b":QX0BB-9  :ack42")
        self.assertEqual(self.read(aprs.ack_field("QX0BB-9", "42")).says, "Acknowledgement to QX0BB-9 of 42")

    def test_refuses_what_aprs_does_not_allow(self):
        latitude, longitude = SEA
        for wrong in ({"latitude": 91.0}, {"longitude": float("nan")}, {"table": "x"}, {"code": " "},
                      {"comment": "x" * 44}, {"comment": "a|b"}, {"comment": "café"}, {"comment": "a\nb"}):
            arguments = {"latitude": latitude, "longitude": longitude, "table": "/", "code": "-", **wrong}
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                aprs.position_field(**arguments)
        for addressee, text, number in (("", "Hi", None), (" QX0BB", "Hi", None), ("QX0BBBBBBB", "Hi", None),
                                        ("QX:BB", "Hi", None), ("QX0BB", "a{b", None), ("QX0BB", "x" * 68, None),
                                        ("QX0BB", "Hi", ""), ("QX0BB", "Hi", "123456"), ("QX0BB", "Hi", "1-2")):
            with self.subTest(addressee=addressee, text=text, number=number), self.assertRaises(ValueError):
                aprs.message_field(addressee, text, number)


class ModulatorTest(unittest.TestCase):
    def frames(self):
        latitude, longitude = SEA
        return [ax25.ui_frame("APZ001", "QX0AA-7", ["WIDE1-1", "WIDE2-1"],
                              aprs.position_field(latitude, longitude, "/", ">", "Mobile")),
                ax25.ui_frame("APZ001", "QX0AA-7", [], aprs.message_field("QX0BB", "Hello", "1")),
                ax25.ui_frame("APZ001", "QX0AA-7", [], b"\xff" * 80)]      # stuffing all along

    def test_its_audio_reads_back_through_the_demodulator(self):
        frames = self.frames()
        audio = afsk.modulate(frames, afsk.AUDIO_RATE_HZ)
        self.assertEqual([packet.frame for packet in heard(audio)], frames)
        # The preamble and the tail: TXDELAY's 300 ms and TXTAIL's 100 ms, in whole flags.
        bits = len(ax25.hdlc_bits(frames, 45, 15))
        self.assertEqual(len(audio), math.ceil(bits * afsk.AUDIO_RATE_HZ / afsk.BAUD))
        self.assertLessEqual(np.max(np.abs(audio)), 1.0)
        # The phase continuous: no step larger than the space tone's.
        self.assertLessEqual(np.max(np.abs(np.diff(audio))), 2 * math.pi * afsk.SPACE_HZ / afsk.AUDIO_RATE_HZ)
        with self.assertRaisesRegex(ValueError, "nothing"):
            afsk.modulate([], afsk.AUDIO_RATE_HZ)
        with self.assertRaisesRegex(ValueError, "space tone"):
            afsk.modulate(frames, 4_000.0)

    def test_its_fm_reads_back_through_aprs_s_channel(self):
        # At 240 kHz, 30 kHz off the centre, through the plugin's own channel and decoder: each frame as sent,
        # and each field of the station read.
        frames = self.frames()
        rate_hz, offset_hz = 240_000.0, 30_000.0
        samples = afsk.fm(afsk.modulate(frames, rate_hz), rate_hz, offset_hz)
        samples = np.concatenate((np.ones(int(rate_hz / 10), np.complex64), samples,
                                  np.ones(int(rate_hz / 10), np.complex64)))
        channel = _Channel(ChannelInput(offset_hz, 12_500.0, aprs.CHANNEL_RATE_HZ), 0.0, rate_hz, 1.0)
        decoder = aprs.AprsDecoder(channel.rate_hz, {"listen": "channel"})
        received, entities, says = [], {}, []
        for start in range(0, len(samples), 24_000):
            block = channel.filter.process(samples[start:start + 24_000])
            output = decoder.process(Block(block, channel.rate_hz, 144_800_000.0, start / rate_hz))
            if output is not None:
                received += output.frames
                for key, fields in output.entities.items():       # the fields that changed
                    entities.setdefault(key, {}).update(fields)
                says += [message["says"] for message in output.messages]
        self.assertEqual(received, frames)
        station = entities["QX0AA-7"]
        self.assertAlmostEqual(station["latitude"], SEA[0], delta=0.5 / 6000)
        self.assertAlmostEqual(station["longitude"], SEA[1], delta=0.5 / 6000)
        self.assertEqual(station["comment"], "Mobile")
        self.assertIn("Message to QX0BB: Hello (number 1)", says)

    def test_its_fm_stays_within_its_channel(self):
        # 99% of its power, the occupied bandwidth's measure, within 12.5 kHz around its offset; its peak
        # deviation 3 kHz.
        rate_hz, offset_hz = 96_000.0, 10_000.0
        samples = afsk.fm(afsk.modulate(self.frames(), rate_hz), rate_hz, offset_hz)
        self.assertTrue(np.allclose(np.abs(samples), 1.0, atol=1e-5))
        steps = np.angle(samples[1:] * np.conj(samples[:-1])) * rate_hz / (2 * math.pi)
        self.assertAlmostEqual(float(np.max(steps)), offset_hz + afsk.DEVIATION_HZ, delta=1.0)
        self.assertAlmostEqual(float(np.min(steps)), offset_hz - afsk.DEVIATION_HZ, delta=1.0)
        power = np.abs(np.fft.fftshift(np.fft.fft(samples))) ** 2
        frequencies = np.fft.fftshift(np.fft.fftfreq(len(samples), 1 / rate_hz))
        within = np.abs(frequencies - offset_hz) <= 6_250.0
        self.assertGreater(power[within].sum() / power.sum(), 0.99)
        with self.assertRaisesRegex(ValueError, "does not fit"):
            afsk.fm(np.zeros(10), 24_000.0, 8_000.0)


if __name__ == "__main__":
    unittest.main()
