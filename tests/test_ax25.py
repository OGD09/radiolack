"""Tests for HDLC's and AX.25's frames (radiolack/plugins/ax25.py), against
the test modulator's frames (tests/afsk_modulator.py), built apart."""

import unittest

import numpy as np

from radiolack.plugins import ax25
from tests import afsk_modulator as modulator


def decode(bits, decoder=None):
    """The packets that ``bits``, sent in NRZI, give."""
    decoder = decoder or ax25.HdlcDecoder()
    packets = []
    for index, tone in enumerate(modulator.tones(bits)):
        packet = decoder.push(tone == 1, index)
        if packet is not None:
            packets.append(packet)
    return packets


class FcsTest(unittest.TestCase):
    def test_the_check_value(self):
        # CRC-16/X-25's published check value, over "123456789".
        self.assertEqual(ax25.fcs(b"123456789"), (0x906E).to_bytes(2, "little"))

    def test_the_table_agrees_with_the_bits(self):
        rng = np.random.default_rng(5)
        for length in (0, 1, 2, 17, 100, 330):
            data = rng.integers(0, 256, length, dtype=np.uint8).tobytes()
            self.assertEqual(ax25.fcs(data), modulator.fcs(data))
            self.assertEqual(ax25.crc(data + ax25.fcs(data)), ax25.FCS_GOOD)


class ParseTest(unittest.TestCase):
    def test_addresses_and_information(self):
        frame = modulator.frame("APRS", "QX0AA-9", b"!0000.00S/00000.00W-", ["QY1BB*", "WIDE2-1"])
        packet = ax25.parse(frame[:-2], 42)
        self.assertEqual(str(packet.destination), "APRS")
        self.assertEqual(str(packet.source), "QX0AA-9")
        self.assertEqual([str(each) for each in packet.path], ["QY1BB", "WIDE2-1"])
        self.assertEqual([each.high for each in packet.path], [True, False])
        self.assertEqual(packet.information, b"!0000.00S/00000.00W-")
        self.assertEqual(packet.end, 42)
        self.assertEqual(packet.tnc2(), "QX0AA-9>APRS,QY1BB*,WIDE2-1:!0000.00S/00000.00W-")

    def test_the_latest_repeater_alone_is_marked(self):
        frame = modulator.frame("APRS", "QX0AA", b">", ["QY1BB*", "QZ2CC*", "WIDE2-1"])
        self.assertEqual(ax25.parse(frame[:-2]).tnc2(), "QX0AA>APRS,QY1BB,QZ2CC*,WIDE2-1:>")

    def test_bytes_outside_ascii_are_written_out(self):
        frame = modulator.frame("APRS", "QX0AA", b"`a\x1c\x7f\xff")
        self.assertEqual(ax25.parse(frame[:-2]).tnc2(), "QX0AA>APRS:`a<0x1c><0x7f><0xff>")
        # Raw, for APRS's programs: the bytes as they came.
        raw = ax25.parse(frame[:-2]).tnc2(raw=True)
        self.assertEqual(raw.encode("utf-8", errors="surrogateescape"), b"QX0AA>APRS:`a\x1c\x7f\xff")

    def test_layouts_that_are_not_apras_are_refused(self):
        good = modulator.frame("APRS", "QX0AA", b"!")[:-2]
        self.assertIsNotNone(ax25.parse(good))
        cases = {
            "one address": modulator.address("APRS", last=True) + bytes([0x03, 0xF0]),
            "eleven addresses": b"".join(modulator.address(f"QX{n}AA", last=n == 10) for n in range(11))
            + bytes([0x03, 0xF0]),
            "lower case": modulator.address("aprs") + modulator.address("QX0AA", last=True) + bytes([0x03, 0xF0]),
            "a space within": modulator.address("QX AA") + modulator.address("QX0AA", last=True)
            + bytes([0x03, 0xF0]),
            "all spaces": bytes([0x40] * 6 + [0x60]) + modulator.address("QX0AA", last=True) + bytes([0x03, 0xF0]),
            "a set low bit": bytes([ord("A") << 1 | 1] * 6 + [0x60]) + modulator.address("QX0AA", last=True)
            + bytes([0x03, 0xF0]),
            "another control": good[:14] + bytes([0x13, 0xF0]),
            "another protocol": good[:14] + bytes([0x03, 0xCF]),
            "no extension bit": good[:7] + modulator.address("QX0AA") + bytes([0x03, 0xF0]),
            "too long": good + bytes(257),
        }
        for name, frame in cases.items():
            with self.subTest(name):
                self.assertIsNone(ax25.parse(frame))


class HdlcTest(unittest.TestCase):
    def test_frames_with_stuffed_bits(self):
        # Bytes of ones bring stuffed zeros, which must leave again.
        frames = [modulator.frame("APRS", "QX0AA", bytes([0xFF, 0x7E, 0x3F, 0xFC]) * 20),
                  modulator.frame("APRS", "QX1BB-15", b"~~~~ ????", ["WIDE1-1"])]
        bits = []
        for frame in frames:
            bits += modulator.hdlc_bits(frame)
        packets = decode(bits)
        self.assertEqual([packet.information for packet in packets],
                         [bytes([0xFF, 0x7E, 0x3F, 0xFC]) * 20, b"~~~~ ????"])

    def test_frames_sharing_a_flag(self):
        one = modulator.frame("APRS", "QX0AA", b"one")
        two = modulator.frame("APRS", "QX0AA", b"two")
        bits = modulator.hdlc_bits(one, after=1) + modulator.hdlc_bits(two, before=0)
        self.assertEqual([packet.information for packet in decode(bits)], [b"one", b"two"])

    def test_where_a_packet_ends(self):
        bits = modulator.hdlc_bits(modulator.frame("APRS", "QX0AA", b"!"), after=1)
        (packet,) = decode(bits)
        self.assertEqual(packet.end, len(bits) - 1)

    def test_a_bit_changed_fails_the_fcs(self):
        bits = modulator.hdlc_bits(modulator.frame("APRS", "QX0AA", b"hello"))
        for index in range(30 * 8 + 3, len(bits) - 3 * 8, 7):
            with self.subTest(index):
                changed = list(bits)
                changed[index] ^= 1
                self.assertEqual(decode(changed), [])

    def test_an_abort_drops_the_frame(self):
        frame = modulator.frame("APRS", "QX0AA", b"hello")
        bits = modulator.hdlc_bits(frame, after=0)
        bits = bits[:-20] + [1] * 8 + modulator.hdlc_bits(frame, before=1)
        (packet,) = decode(bits)
        self.assertEqual(packet.information, b"hello")

    def test_a_frame_off_a_byte_edge_is_dropped(self):
        frame = modulator.frame("APRS", "QX0AA", b"hello")
        bits = modulator.hdlc_bits(frame)
        cut = 30 * 8 + 40
        self.assertEqual(decode(bits[:cut] + [0] + bits[cut:]), [])

    def test_random_bits_give_nothing(self):
        rng = np.random.default_rng(11)
        decoder = ax25.HdlcDecoder()
        self.assertEqual(decode(rng.integers(0, 2, 200_000).tolist(), decoder), [])


if __name__ == "__main__":
    unittest.main()
