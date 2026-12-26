"""LoRa's saved journal and local outputs (plugins/lora.py): a frame's line
of the journal, KISS, LoRa APRS's frames alone, whose programs' own are
refused, and JSON, an object per frame of every format. Every station, node,
device and key is made up."""

from __future__ import annotations

import json
import unittest
from unittest import mock

from radiolack import transmit
from radiolack.plugins import aprs, ax25, lora, lorawan, meshtastic
from radiolack.plugins.core import Output
from radiolack.plugins.lora import PLUGIN, LoraDecoder
from radiolack.plugins.lorakeys import Keys
from tests import lora_modulator as made
from tests.lora_modulator import APRS_PREFIX, mesh_content, mesh_packet, wan_frame
from tests.test_lora import frame, read, settings

TIDE = lorawan.Device("Tide", made.WAN_ADDRESS, made.WAN_NETWORK_KEY, made.WAN_APPLICATION_KEY)
BOATS = meshtastic.Channel("Boats", made.MESH_KEY)
ALL = {"meshtastic": True, "lorawan": True}


def decoder(*, keys: bool = False, **given: object) -> LoraDecoder:
    made_decoder = LoraDecoder(1e6, settings(**{**ALL, **given}))
    if keys:
        made_decoder._keys = Keys((BOATS,), (TIDE,))
    return made_decoder


def objects(output: Output) -> list[dict]:
    return [json.loads(line) for line in lora.json_lines(output.frames).decode().splitlines()]


class JournalTest(unittest.TestCase):
    def test_a_line_of_each_format(self) -> None:
        reader = decoder(keys=True)
        place = "433.775 MHz, SF 12, 125 kHz, SNR -7.3 dB"
        said = mesh_content(3, made.mesh_position(-46.35, -123.1, 2, 14, 90))
        boats = {"channel": "Boats", "key": made.MESH_KEY}
        for sent, line in (
                (frame(APRS_PREFIX + b"Q0AAA-7>APLRT1,Q0AAB*:>At \xc3\xa9 \xff \x1c"),
                 f"LoRa APRS, {place}: Q0AAA-7>APLRT1,Q0AAB*:>At \u00e9 \udcff \x1c"),
                (frame(mesh_packet(made.BUOY, 1, said, **boats), sync_word=0x2B),
                 f"Meshtastic, {place}: !0badf00d: Position -46.35000, -123.10000, 14 km/h, 2 m"),
                (frame(wan_frame(1, b"0.9 m", 2), sync_word=0x34),
                 f'LoRaWAN, {place}: Tide: Uplink 1, port 2: 30 2E 39 20 6D "0.9 m"'),
                (frame(made.wan_join_accept(), sync_word=0x34, crc_passed=None, inverted=True),
                 f"LoRaWAN, {place}, no CRC: Join accept, encrypted"),
                (frame(b"\x01\xfe", sync_word=0x57), f"Other, {place}: sync word 0x57, 2 bytes: 01 FE")):
            with self.subTest(line=line):
                output = read(reader, sent)
                self.assertEqual(output.journal, [(100.0, line)])
                self.assertEqual(len(output.frames), 1)

    def test_a_frame_left_out_leaves_no_line(self) -> None:
        for reader, sent in ((decoder(), frame(b"x", sync_word=0x57, crc_passed=None)),
                             (decoder(lorawan=False), frame(wan_frame(1), sync_word=0x34))):
            self.assertEqual(read(reader, sent), Output())


class JsonTest(unittest.TestCase):
    PLACE = {"time": "1970-01-01T00:01:40.000Z", "frequency_hz": 433_775_000, "spreading_factor": 12,
             "bandwidth_hz": 125_000, "coding": "4/5", "snr_db": -7.3, "level_dbfs": -40.0, "crc": True}

    def test_an_object_of_each_format(self) -> None:
        packet = APRS_PREFIX + b"Q0AAA>APLRT1:>At sea \xff"
        text = mesh_packet(made.BUOY, 1, mesh_content(1, b"Sea calm"), channel="Boats", key=made.MESH_KEY)
        uplink = wan_frame(1, b"0.9 m", 2)
        for sync_word, payload, told in (
                (0x12, packet, {"format": "LoRa APRS", "sender": "Q0AAA", "text": "Q0AAA>APLRT1:>At sea <0xff>"}),
                (0x2B, text, {"format": "Meshtastic", "sender": "!0badf00d", "address": "!0badf00d", "encrypted": False,
                              "repeat": False, "via_mqtt": False, "text": 'Text to all: "Sea calm"'}),
                (0x34, uplink, {"format": "LoRaWAN", "sender": "Tide", "address": "0BADF00D", "encrypted": False,
                                "repeat": False, "text": 'Uplink 1, port 2: 30 2E 39 20 6D "0.9 m"'}),
                (0x57, b"\x01", {"format": "Other", "text": "sync word 0x57, 1 byte: 01"})):
            with self.subTest(sync_word=sync_word):
                found, = objects(read(decoder(keys=True), frame(payload, sync_word=sync_word)))
                self.assertEqual(found, {**self.PLACE, "sync_word": sync_word, "payload": payload.hex(), **told})

    def test_a_node_s_packet_through_the_internet_and_the_bits_of_its_position(self) -> None:
        reader = decoder(meshtastic_default=True)
        position = mesh_content(3, made.mesh_position(-46.35, -123.1, precision=13))
        sent = mesh_packet(made.BUOY, 1, position, via_internet=True)
        found, = objects(read(reader, frame(sent, sync_word=0x2B, spreading=11, bandwidth_hz=250_000.0)))
        self.assertEqual((found["via_mqtt"], found["precision_bits"]), (True, 13))
        self.assertEqual(found["text"], "Position -46.37327, -123.07661, within 3.6 km, 0 km/h, 0 m, via the internet")
        # What its key does not read says nothing of a position.
        hidden = mesh_packet(made.BUOY, 2, position, channel="Boats", key=made.MESH_KEY[::-1])
        found, = objects(read(reader, frame(hidden, sync_word=0x2B, spreading=11, bandwidth_hz=250_000.0)))
        self.assertEqual((found["encrypted"], found["via_mqtt"], "precision_bits" in found), (True, False, False))

    def test_a_join_s_answer_names_nobody(self) -> None:
        found, = objects(read(decoder(), frame(made.wan_join_accept(), sync_word=0x34, crc_passed=None, inverted=True)))
        self.assertEqual({key: found[key] for key in ("sender", "address", "encrypted", "repeat", "text", "crc")},
                         {"sender": None, "address": None, "encrypted": True, "repeat": False,
                          "text": "Join accept, encrypted", "crc": False})

    def test_without_its_key_a_frame_stays_encrypted(self) -> None:
        # A node read before, by the default channel's key, whose next packet is under another.
        reader = decoder(meshtastic_default=True)
        reader_sf11 = frame(mesh_packet(made.BUOY, 1, mesh_content(1, b"Sea calm")), sync_word=0x2B, spreading=11,
                            bandwidth_hz=250_000.0)
        hidden = frame(mesh_packet(made.BUOY, 2, mesh_content(1, b"Secret"), channel="Boats", key=made.MESH_KEY),
                       sync_word=0x2B, spreading=11, bandwidth_hz=250_000.0)
        found = objects(read(reader, reader_sf11, hidden))
        self.assertEqual([each["encrypted"] for each in found], [False, True])
        self.assertTrue(found[1]["text"].endswith("encrypted"))
        found, = objects(read(decoder(), frame(wan_frame(1, b"Secret"), sync_word=0x34)))
        self.assertEqual((found["encrypted"], found["sender"]), (True, "0BADF00D"))
        self.assertNotIn("Secret", str(found))

    def test_every_frame_has_its_object_a_repeat_said_so(self) -> None:
        for sync_word, payload in ((0x2B, mesh_packet(made.BUOY, 1, mesh_content(1, b"a"))), (0x34, wan_frame(1, b"a"))):
            with self.subTest(sync_word=sync_word):
                output = read(decoder(), *[frame(payload, sync_word=sync_word)] * 2)
                first, again = objects(output)
                self.assertEqual((first["repeat"], again["repeat"], first["text"]), (False, True, again["text"]))
                self.assertEqual((len(output.messages), len(output.journal)), (1, 2))


class KissTest(unittest.TestCase):
    def setUp(self) -> None:
        self.now = 0.0
        for patch in (mock.patch.object(lora, "_left_out", lora.LeftOut(lambda: self.now)),
                      mock.patch.dict(transmit._refused, clear=True), mock.patch.dict(transmit._reports, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def packets(self, output: Output) -> list[ax25.Packet]:
        found = []
        for each in ax25.KissDecoder().push(lora.kiss(output.frames)):
            self.assertEqual(each[0], ax25.KISS_DATA)
            packet = ax25.parse(each[1:])
            assert packet is not None
            found.append(packet)
        return found

    def test_lora_aprs_s_packets_alone_as_ax25(self) -> None:
        texts = (b"Q0AAA-7>APLRT1,WIDE1-1:>At sea \xff\xc0", b"Q0AAA>APLRT1,Q0AAB*,WIDE2-1:!4630.00S/12215.00W-")
        output = read(decoder(keys=True), *(frame(APRS_PREFIX + text) for text in texts),
                      frame(mesh_packet(made.BUOY, 1, mesh_content(1, b"a")), sync_word=0x2B),
                      frame(wan_frame(1, b"a"), sync_word=0x34), frame(b"x", sync_word=0x57))
        self.assertEqual([packet.tnc2(raw=True).encode("utf-8", "surrogateescape") for packet in self.packets(output)],
                         list(texts))

    def test_a_packet_without_a_crc_is_left_out_and_counted(self) -> None:
        sent = APRS_PREFIX + b"Q0AAA>APLRT1:>At sea"
        output = read(decoder(), frame(sent), frame(sent, crc_passed=None))
        self.assertEqual([each["crc"] for each in objects(output)], [True, False])
        with self.assertLogs(lora.log, "WARNING") as logged:
            self.assertEqual(len(self.packets(output)), 1)
        self.assertEqual(logged.output, ["WARNING:radiolack.plugins.lora:plugin lora: 1 LoRa APRS packet left out of "
                                         "KISS, sent without a CRC or that AX.25 does not carry"])

    def test_what_ax25_does_not_carry_is_left_out_and_counted(self) -> None:
        long = b"Q0AAA>APLRT1:>" + b"x" * ax25.MAX_INFORMATION
        output = read(decoder(), *(frame(APRS_PREFIX + text) for text in (
            b"Q0AAAAAA>APLRT1:>x", b"Q0AAA-AB>APLRT1:>x", b"Q0AAA>APLRT1,Q0AAAAAAA*:>x", long, b"Q0AAA>APLRT1:>x")))
        self.assertEqual(len(objects(output)), 5)       # JSON and the journal have them
        with self.assertLogs(lora.log, "WARNING") as logged:
            self.assertEqual([str(packet.source) for packet in self.packets(output)], ["Q0AAA"])
            self.packets(output)
            self.now = lora.LOG_EVERY_S
            self.packets(output)
        self.assertEqual(logged.output, [f"WARNING:radiolack.plugins.lora:plugin lora: {count} LoRa APRS packets left out "
                                         "of KISS, sent without a CRC or that AX.25 does not carry"
                                         for count in (4, 8)])
        with self.assertNoLogs(lora.log):
            self.now += lora.LOG_EVERY_S
            self.assertEqual(lora.kiss([]), b"")

    def test_what_its_programs_send_is_refused_and_counted_for_lora(self) -> None:
        client = PLUGIN.outputs[0].connect(2)
        self.assertIsInstance(client, aprs.KissClient)
        beacon = ax25.kiss_frame(ax25.ui_frame("APLRT1", "Q0AAA", (), b">x"))
        with self.assertLogs(transmit.log, "WARNING"):
            self.assertTrue(client.receive(beacon))
        self.assertEqual((transmit.refused("lora", 2), transmit.refused("aprs", 2)), (1, 0))


class DeclarationTest(unittest.TestCase):
    def test_its_journal_and_outputs(self) -> None:
        described = PLUGIN.describe()
        self.assertEqual(described["journal"], "LoRa")
        self.assertEqual(described["outputs"],
                         [{"name": "kiss", "label": "KISS, LoRa APRS alone", "port": 8002, "kind": "tcp"},
                          {"name": "json", "label": "JSON, every frame", "port": 8439, "kind": "tcp"}])


if __name__ == "__main__":
    unittest.main()
