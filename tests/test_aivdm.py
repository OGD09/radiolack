"""Tests for AIS's NMEA sentences (radiolack/plugins/aivdm.py): the test
modulator's fictitious messages armoured and cut into sentences, read
back here apart from the writer, by their six-bit table and their
checksum computed character by character; the tag block of time; and
the output's bytes."""

from __future__ import annotations

import math
import re
import unittest
from functools import reduce

from radiolack.plugins import aivdm
from tests import ais_modulator as modulator

SENTENCE = re.compile(r"!AIVDM,(?P<count>[1-9]),(?P<number>[1-9]),(?P<sequence>\d?),(?P<channel>[AB]),"
                      r"(?P<payload>[0-9:;<=>?@A-W`a-w]+),(?P<fill>[0-5])\*(?P<checksum>[0-9A-F]{2})")
TAGGED = re.compile(r"\\c:(?P<time>\d+)\*(?P<checksum>[0-9A-F]{2})\\(?P<sentence>!.*)")


def nmea_checksum(text: str) -> str:
    return f"{reduce(lambda value, character: value ^ ord(character), text, 0):02X}"


def unarmoured(payload: str, fill: int) -> str:
    """The bits that ``payload`` carries, as a string of 0 and 1, its fill bits left out."""
    bits = ""
    for character in payload:
        code = ord(character) - 48
        if code > 40:
            code -= 8
        bits += format(code, "06b")
    return bits[:len(bits) - fill]


def read_back(sentences: list[str]) -> tuple[str, str, set[str]]:
    """The channel, the bits and the sequential IDs of a frame's
    sentences, each checked: its checksum, its count and number."""
    channel, bits, sequences = "", "", set()
    for number, sentence in enumerate(sentences, 1):
        match = SENTENCE.fullmatch(sentence)
        assert match is not None, sentence
        assert nmea_checksum(sentence[1:sentence.index("*")]) == match["checksum"], sentence
        assert (int(match["count"]), int(match["number"])) == (len(sentences), number), sentence
        assert number == len(sentences) or match["fill"] == "0", sentence
        channel = match["channel"]
        sequences.add(match["sequence"])
        bits += unarmoured(match["payload"], int(match["fill"]))
    return channel, bits, sequences


def frame_bits(data: bytes) -> str:
    return "".join(format(byte, "08b") for byte in data)


class SentencesTest(unittest.TestCase):
    def test_a_short_message_is_one_sentence(self):
        data = modulator.payload(modulator.position_report(200_000_101, -30.5, -120.25))
        sentences = aivdm.Sentences().write(data, "A")
        self.assertEqual(len(sentences), 1)
        channel, bits, sequences = read_back(sentences)
        self.assertEqual((channel, bits, sequences), ("A", frame_bits(data), {""}))
        # 168 bits: 28 characters, no fill.
        self.assertTrue(sentences[0].endswith(",0*" + sentences[0][-2:]))

    def test_a_long_message_is_cut_into_sentences_that_share_their_sequence(self):
        data = modulator.payload(modulator.static_voyage(200_000_101, "TEST ALBATROSS", "QTEST1", "NOWHERE"))
        writer = aivdm.Sentences()
        sentences = writer.write(data, "B")
        self.assertEqual(len(sentences), 2)
        channel, bits, sequences = read_back(sentences)
        self.assertEqual((channel, bits, sequences), ("B", frame_bits(data), {"0"}))
        # 424 bits: 71 characters, two fill bits on the last sentence.
        self.assertEqual(SENTENCE.fullmatch(sentences[1])["fill"], "2")
        for sentence in sentences:
            self.assertLessEqual(len(sentence) + 2, 82)

    def test_the_sequential_id_counts_from_0_to_9_then_over_again(self):
        data = modulator.payload(modulator.static_voyage(200_000_101, "TEST ALBATROSS", "QTEST1", "NOWHERE"))
        short = modulator.payload(modulator.position_report(200_000_101, -30.5, -120.25))
        writer = aivdm.Sentences()
        ids = []
        for _ in range(12):
            ids.append(read_back(writer.write(data, "A"))[2].pop())
            writer.write(short, "A")        # a single sentence takes no ID
        self.assertEqual(ids, [str(each % 10) for each in range(12)])

    def test_every_length_reads_back(self):
        writer = aivdm.Sentences()
        for size in range(1, 130):
            data = bytes((7 * index + size) % 256 for index in range(size))
            sentences = writer.write(data, "A")
            self.assertEqual(read_back(sentences)[1], frame_bits(data))
            self.assertEqual(len(sentences), math.ceil(math.ceil(8 * size / 6) / aivdm.PAYLOAD_MAX))

    def test_another_channel_or_no_data_is_refused(self):
        with self.assertRaises(ValueError):
            aivdm.Sentences().write(b"\x10", "C")
        with self.assertRaises(ValueError):
            aivdm.Sentences().write(b"", "A")


class TagBlockTest(unittest.TestCase):
    def test_a_sentence_is_led_by_its_time_in_whole_seconds(self):
        line = aivdm.tagged("!AIVDM,1,1,,A,0,0*26", 1_797_345_000.9)
        match = TAGGED.fullmatch(line)
        self.assertIsNotNone(match)
        self.assertEqual(match["time"], "1797345000")
        self.assertEqual(match["checksum"], nmea_checksum("c:1797345000"))
        self.assertEqual(match["sentence"], "!AIVDM,1,1,,A,0,0*26")

    def test_the_output_s_bytes_end_each_sentence_with_cr_lf(self):
        self.assertEqual(aivdm.lines(["!A*00", "!B*00"]), b"!A*00\r\n!B*00\r\n")
        self.assertEqual(aivdm.lines([]), b"")


if __name__ == "__main__":
    unittest.main()
