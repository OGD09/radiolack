"""Tests for HDLC's and AX.25's frames and KISS's framing
(radiolack/plugins/ax25.py), against the test modulator's frames
(tests/afsk_modulator.py) and a KISS encoder of the tests' own, built
apart."""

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
        self.assertEqual(packet.frame, frame[:-2])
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

    def test_a_packet_keeps_its_frame_as_received(self):
        # The reserved bits of an SSID byte, which the addresses leave out, stay in the frame.
        frame = modulator.frame("APRS", "QX0AA", bytes([0xC0, 0xDB, 0x7E, 0x00]), ["WIDE2-1"])
        unusual = bytearray(frame[:-2])
        unusual[13] &= ~0x60
        unusual = bytes(unusual) + ax25.fcs(bytes(unusual))
        packets = decode(modulator.hdlc_bits(frame) + modulator.hdlc_bits(unusual))
        self.assertEqual([packet.frame for packet in packets], [frame[:-2], unusual[:-2]])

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


def kiss(frame: bytes) -> bytes:
    """``frame`` as a KISS data frame on port 0, byte after byte as the
    KISS TNC's description writes it, apart from ax25.py's."""
    out = [0xC0, 0x00]
    for byte in frame:
        out += {0xC0: [0xDB, 0xDC], 0xDB: [0xDB, 0xDD]}.get(byte, [byte])
    return bytes(out + [0xC0])


class KissTest(unittest.TestCase):
    def frames(self):
        """The test modulator's frames, FCS left out: its stations' and a
        busy channel's, and frames full of the bytes that KISS escapes."""
        frames = [modulator.frame(destination, source, information, path)
                  for source, destination, information, path in modulator.stations()]
        rng = np.random.default_rng(3)
        frames += [modulator.packet(rng) for _ in range(50)]
        frames += [modulator.frame("APRS", "QX0AA", information) for information in
                   (b"\xc0", b"\xdb", b"\xc0\xc0", b"\xdb\xdb", b"\xdb\xdc", b"\xdb\xdd", b"\xc0\xdb\xdc\xdd" * 64,
                    bytes(range(256)))]
        return [frame[:-2] for frame in frames]

    def test_the_escapes(self):
        self.assertEqual(ax25.kiss_frame(b"\x01\xc0\x02\xdb\x03"),
                         bytes([0xC0, 0x00, 0x01, 0xDB, 0xDC, 0x02, 0xDB, 0xDD, 0x03, 0xC0]))
        self.assertEqual(ax25.kiss_frame(b"\xdb\xdc"), bytes([0xC0, 0x00, 0xDB, 0xDD, 0xDC, 0xC0]))
        self.assertEqual(ax25.kiss_frame(b"\xc0\xdd"), bytes([0xC0, 0x00, 0xDB, 0xDC, 0xDD, 0xC0]))

    def test_frames_written_and_read_back(self):
        for frame in self.frames():
            with self.subTest(frame=frame[:20]):
                written = ax25.kiss_frame(frame)
                self.assertEqual(written, kiss(frame))
                self.assertNotIn(0xC0, written[1:-1])
                self.assertEqual(ax25.KissDecoder().push(written), [b"\x00" + frame])
                self.assertEqual(ax25.parse(ax25.KissDecoder().push(written)[0][1:]), ax25.parse(frame))

    def test_a_stream_read_in_pieces(self):
        frames = self.frames()
        stream = b"".join(ax25.kiss_frame(frame) for frame in frames)
        for size in (1, 2, 7, 1000):
            with self.subTest(size=size):
                decoder = ax25.KissDecoder()
                read = []
                for start in range(0, len(stream), size):
                    read += decoder.push(stream[start:start + size])
                self.assertEqual(read, [b"\x00" + frame for frame in frames])

    def test_frames_sharing_an_fend_and_empty_ones(self):
        stream = b"\xc0\xc0\xc0\x00one\xc0\x00two\xc0\xc0\xc0\x01\x32\xc0"
        self.assertEqual(ax25.KissDecoder().push(stream), [b"\x00one", b"\x00two", b"\x01\x32"])

    def test_it_stops_beyond_the_most_asked(self):
        stream = b"".join(b"\xc0\x00%d" % n for n in range(10)) + b"\xc0"
        self.assertEqual(ax25.KissDecoder().push(stream, most=3), [b"\x00%d" % n for n in range(4)])
        self.assertEqual(len(ax25.KissDecoder().push(stream, most=10)), 10)
        self.assertEqual(ax25.KissDecoder().push(stream, most=0), [b"\x000"])

    def test_what_is_dropped(self):
        decoder = ax25.KissDecoder(limit=8)
        cases = {
            "before the first FEND": b"\x00lost\xc0\x00kept\xc0",
            "an FESC before another byte": b"\xc0\x00a\xdbb\xc0\x00kept\xc0",
            "an FESC that ends the frame": b"\xc0\x00a\xdb\xc0\x00kept\xc0",
            "longer than the limit": b"\xc0\x00123456789\xc0\x00kept\xc0",
        }
        for name, stream in cases.items():
            with self.subTest(name):
                self.assertEqual(decoder.push(stream), [b"\x00kept"])
                self.assertEqual(decoder.too_long, name == "longer than the limit")
        # The limit counts the escaped bytes, which a frame that never ends cannot exceed.
        decoder = ax25.KissDecoder(limit=8)
        self.assertEqual(decoder.push(b"\xc0" + b"x" * 100_000), [])
        self.assertEqual(decoder.push(b"\xc0\x00kept\xc0"), [b"\x00kept"])
        self.assertEqual(decoder.push(b"\xc0\x00" + b"\xdb\xdc" * 3 + b"\xc0"), [b"\x00" + b"\xc0" * 3])


if __name__ == "__main__":
    unittest.main()
