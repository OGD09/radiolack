"""DRM's data applications (docs/design/later-milestones.md, section 6, pull
request 7a): the SDC's type 5, the packet mode's packets and data units,
the MSC data groups and Journaline's objects, against the test
transmitter's writers (tests/drm_modulator.py), with made-up pages alone."""

from __future__ import annotations

import unittest
import zlib

from radiolack.drm import journaline, packets, sdc
from radiolack.drm.packets import DataGroup, DataStreams, DataUnits, data_group
from tests import drm_modulator as modulator


def received(stream: modulator.PacketStream, frames: int, length: int = 45) -> list[packets.Packet | None]:
    return [packet for _ in range(frames) for packet in packets.packets(stream.frame(4 * (length + 3)), length)]


def units(found: list[packets.Packet | None], packet_id: int = 0) -> list[bytes]:
    gathering = DataUnits()
    out = []
    for packet in found:
        if packet is None:
            gathering.lose()
        elif packet.packet_id == packet_id:
            unit = gathering.take(packet)
            if unit is not None:
                out.append(unit)
    return out


def group(data: bytes, **fields) -> DataGroup:
    values = {"kind": 0, "continuity": 0, "repetition": 0, "extension": False, "crc": True, "segment": None,
              "transport_id": None, "user_access": False, "data": data}
    values.update(fields)
    return DataGroup(**values)


class SdcTest(unittest.TestCase):

    def test_a_data_application_is_read_from_type_5(self):
        application = modulator.DataApplication(short_id=1, stream=1, packet_id=2, packet_length=61,
                                                data=bytes([0, 0, 0x12, 0x34]))
        service = modulator.Service(streams=[(0, 500), (0, 4 * 64)], applications=[application])
        bits = modulator.Transmitter(service).sdc_bits()
        found = sdc.parse(bits[:20 + 8 * ((len(bits) - 20) // 8)])
        self.assertEqual(found.applications, (sdc.Application(
            short_id=1, stream=1, packet_mode=True, data_units=True, packet_id=2, packet_length=61, domain=1,
            user_type=0x44A, data=bytes([0, 0, 0x12, 0x34])),))
        self.assertNotIn(5, found.others)


class PacketTest(unittest.TestCase):

    def test_data_units_come_back_whole_whatever_their_length(self):
        stream = modulator.PacketStream(45)
        sent = [b"", b"a", bytes(range(45)), bytes(range(46)), bytes(200), bytes(range(256)) * 4]
        for unit in sent:
            stream.send(0, unit)
        self.assertEqual(units(received(stream, 12)), [unit for unit in sent if unit])

    def test_packet_ids_are_kept_apart(self):
        stream = modulator.PacketStream(45)
        for n in range(3):
            stream.send(0, bytes([n]) * 100)
            stream.send(1, bytes([10 + n]) * 70)
        found = received(stream, 6)
        self.assertEqual(units(found, 0), [bytes([n]) * 100 for n in range(3)])
        self.assertEqual(units(found, 1), [bytes([10 + n]) * 70 for n in range(3)])

    def test_a_broken_packet_drops_its_unit_alone(self):
        stream = modulator.PacketStream(45)
        for n in range(3):
            stream.send(0, bytes([n]) * 120)
        data = bytearray(b"".join(stream.frame(4 * 48) for _ in range(3)))
        data[48 * 4 + 10] ^= 0xFF       # the second unit's second packet
        found = packets.packets(bytes(data), 45)
        self.assertIsNone(found[4])
        self.assertEqual(units(found), [bytes([0]) * 120, bytes([2]) * 120])

    def test_a_packet_missing_by_its_continuity_drops_its_unit(self):
        stream = modulator.PacketStream(45)
        for n in range(2):
            stream.send(0, bytes([n]) * 120)
        found = received(stream, 2)
        del found[1]
        self.assertEqual(units(found), [bytes([1]) * 120])

    def test_padding_that_claims_too_much_is_refused(self):
        whole = bytes([0xC8, 60]) + bytes(44)
        self.assertEqual(packets.packets(whole + modulator.crc16(whole), 45), [None])


class DataGroupTest(unittest.TestCase):

    def test_a_group_and_its_crc(self):
        made = modulator.msc_data_group(b"page", kind=0, continuity=5)
        self.assertEqual(data_group(made), group(b"page", continuity=5))
        broken = bytearray(made)
        broken[3] ^= 1
        self.assertIsNone(data_group(bytes(broken)))
        self.assertIsNone(data_group(b"\x40"))

    def test_the_session_header_is_read(self):
        # A segment field (last, segment 3), then a user access field with a transport id.
        body = bytes([0x74, 0x12]) + bytes([0x80, 0x03]) + bytes([0x12, 0xAB, 0xCD]) + b"segment"
        made = body + modulator.crc16(body)
        self.assertEqual(data_group(made), group(b"segment", kind=4, continuity=1, repetition=2,
                                                 segment=(True, 3), transport_id=0xABCD, user_access=True))
        self.assertIsNone(data_group(made[:5] + modulator.crc16(made[:5])))


class JournalineTest(unittest.TestCase):

    def test_each_kind_of_object_as_a_page(self):
        kept = journaline.Journaline()
        objects = [
            modulator.jml_object(0, "menu", "Main", items=[(1, "News"), (2, "Scores"), (9, "Later")]),
            modulator.jml_object(1, "text", "Headline", body="First line.\nSecond line.", compress=True),
            modulator.jml_object(2, "list", "Scores", rows=[["Alpha", "2:1"], ["Beta", "", "late"]]),
            modulator.jml_object(3, "title", "A ticker line"),
        ]
        for jml in objects:
            self.assertTrue(kept.take(group(jml), 0.0))
        self.assertEqual(kept.page(0, 0.0), {
            "id": 0, "kind": "menu", "title": "Main", "body": None, "rows": [], "revision": 0,
            "items": [{"id": 1, "text": "News", "received": True}, {"id": 2, "text": "Scores", "received": True},
                      {"id": 9, "text": "Later", "received": False}]})
        self.assertEqual(kept.page(1, 0.0)["body"], "First line.\nSecond line.")
        self.assertEqual(kept.page(2, 0.0)["rows"], [["Alpha", "2:1"], ["Beta", "", "late"]])
        self.assertEqual((kept.page(3, 0.0)["kind"], kept.page(3, 0.0)["title"]), ("title", "A ticker line"))
        self.assertIsNone(kept.page(9, 0.0))
        self.assertEqual(len(kept), 4)

    def test_escape_sequences_are_read_for_their_length(self):
        # A line break, a word break, highlights, a data section of padding, an extended code.
        content = (b"\x01Ti\x11tle\x03One\x10two \x12bold\x13 \x1a\x02\x00\xff\x01end\x1c\x07.\x00")
        jml = bytes([0, 4, 0x40]) + content
        page = journaline.parse(jml)
        self.assertEqual((page.title, page.body), ("Title", "One\ntwo bold end."))

    def test_objects_that_cannot_show_are_left_out(self):
        good = modulator.jml_object(0, "text", "T", body="b")
        self.assertIsNone(journaline.parse(bytes([0, 0, 0xA0]) + good[3:]))         # type 5, reserved
        self.assertIsNone(journaline.parse(bytes([0, 0, 0x40]) + b"\x03body"))     # no title
        self.assertIsNone(journaline.parse(bytes([0, 0, 0x48]) + b"\x09" + good[3:]))  # not deflate
        self.assertIsNone(journaline.parse(bytes([0, 0, 0x48, 0x08]) + b"junk"))
        self.assertIsNone(journaline.parse(bytes([0, 0, 0x20]) + b"\x01Menu\x02\x00"))  # a link cut short
        self.assertIsNone(journaline.parse(bytes([0, 0, 0x40]) + b"\x01T\x1a\x05ab"))   # a data section too
        deflater = zlib.compressobj(9, zlib.DEFLATED, -12)
        large = deflater.compress(b"\x01T\x03" + b"x" * 5000) + deflater.flush()
        self.assertIsNone(journaline.parse(bytes([0, 0, 0x48, 0x08]) + large))     # beyond 4,092 bytes

    def test_groups_otherwise_laid_out_are_left_out(self):
        kept = journaline.Journaline()
        jml = modulator.jml_object(0, "title", "T")
        for fields in ({"kind": 6}, {"crc": False}, {"segment": (True, 0)}, {"user_access": True},
                       {"extension": True}):
            self.assertFalse(kept.take(group(jml, **fields), 0.0))
        self.assertEqual(len(kept), 0)

    def test_an_object_received_again_unchanged_changes_nothing(self):
        kept = journaline.Journaline()
        first = modulator.jml_object(0, "title", "One")
        self.assertTrue(kept.take(group(first), 0.0))
        self.assertFalse(kept.take(group(first), 1.0))
        self.assertTrue(kept.take(group(modulator.jml_object(0, "title", "Two", revision=1)), 2.0))
        self.assertEqual((kept.revision, kept.page(0, 2.0)["title"], kept.page(0, 2.0)["revision"]), (2, "Two", 1))

    def test_timeouts(self):
        kept = journaline.Journaline()
        # Ten minutes from each reception (DS type 2).
        kept.take(group(modulator.jml_object(1, "title", "R", before=b"\x1a\x02\x02\x00\x0a")), 1000.0)
        self.assertIsNotNone(kept.page(1, 1599.0))
        self.assertIsNone(kept.page(1, 1600.0))
        # Until 2000-01-01 00:15 UTC (DS type 1).
        kept.take(group(modulator.jml_object(2, "title", "A", before=b"\x1a\x03\x01\x00\x00\x01")), 1000.0)
        self.assertIsNotNone(kept.page(2, 946_685_699.0))
        self.assertIsNone(kept.page(2, 946_685_700.0))

    def test_the_oldest_object_goes_beyond_the_cap(self):
        kept = journaline.Journaline()
        for n in range(journaline.MAX_OBJECTS + 1):
            kept.take(group(modulator.jml_object(n, "title", f"T{n}")), 0.0)
        self.assertEqual(len(kept), journaline.MAX_OBJECTS)
        self.assertIsNone(kept.page(0, 0.0))
        self.assertIsNotNone(kept.page(1, 0.0))

    def test_the_signalling_names_the_entry_and_the_extended_header(self):
        kept = journaline.Journaline(bytes([0, 2, 0x00, 0x07]))
        self.assertEqual((kept.extended, kept.entry), (2, 7))
        jml = modulator.jml_object(7, "title", "Entry")
        self.assertTrue(kept.take(group(jml[:3] + b"\xee\xee" + jml[3:]), 0.0))
        self.assertEqual(kept.page(7, 0.0)["title"], "Entry")
        self.assertEqual(journaline.Journaline(bytes([0, 0])).entry, 0)


class DataStreamsTest(unittest.TestCase):

    def test_an_application_s_groups_frame_after_frame(self):
        application = sdc.Application(short_id=0, stream=1, packet_mode=True, data_units=True, packet_id=0,
                                      packet_length=45, domain=1, user_type=0x44A, data=bytes(2))
        service_sdc = sdc.Sdc(afs_index=0, applications=(application,))
        stream = modulator.PacketStream(45)
        made = [modulator.msc_data_group(modulator.jml_object(n, "title", f"T{n}")) for n in range(3)]
        for unit in made:
            stream.send(0, unit)
        streams = DataStreams()
        found = []
        for _ in range(3):
            found += streams.take([b"audio", stream.frame(2 * 48)], service_sdc)
        self.assertEqual([(found_application, data_group(unit)) for found_application, unit in
                          zip([application] * 3, made)], found)
        self.assertEqual(streams.take([b"audio"], service_sdc), [])     # no such stream
        self.assertEqual(streams.take([b"", b""], None), [])


if __name__ == "__main__":
    unittest.main()
