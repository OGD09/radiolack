"""Tests for Meshtastic's packets (radiolack/plugins/meshtastic.py) and
what LoRa's plugin does with them, on packets of fictitious nodes that
tests/lora_modulator.py lays out apart from the reader, under made-up keys
and the published one."""

from __future__ import annotations

import builtins
import random
import unittest
from unittest import mock

import numpy as np

from radiolack.plugins import core, lora, meshtastic
from radiolack.plugins.core import Block, Output
from radiolack.plugins.lora import PLUGIN, LoraDecoder
from radiolack.plugins.lora_phy import Frame
from radiolack.plugins.lorakeys import LoraKeys
from radiolack.plugins.maidenhead import distance_km
from tests import lora_modulator as made
from tests.lora_modulator import BOAT, BUOY, MESH_KEY, mesh_content, mesh_packet
from tests.test_plugins_core import Changes, eventually

KNOWN = lora.channel(869_525_000, 250_000.0, "Meshtastic")
DEFAULT, CUSTOM = meshtastic.default_channels(11, 250_000.0)
OWN = meshtastic.Channel("Boats", MESH_KEY)
TEXT = mesh_content(1, b"Sea calm")


def message(payload: bytes, *channels: meshtastic.Channel) -> tuple[str, dict] | None:
    packet = meshtastic.packet_of(payload)
    assert packet is not None
    found = meshtastic.message_of(packet, channels)
    return None if found is None else meshtastic.read(found)


class PacketTest(unittest.TestCase):
    def test_reads_the_header_in_the_clear(self) -> None:
        packet = meshtastic.packet_of(mesh_packet(BUOY, 0x01020304, TEXT, to=BOAT, hops_left=1, hops_first=3))
        assert packet is not None
        self.assertEqual((packet.to, packet.sender, packet.packet_id, packet.hop_limit, packet.hops),
                         (BOAT, BUOY, 0x01020304, 1, 2))
        self.assertEqual(meshtastic.node_name(packet.sender), "!0badf00d")
        self.assertEqual(packet.channel_hash, 0x08)     # LongFast's under the published key
        old = meshtastic.packet_of(mesh_packet(BUOY, 1, TEXT, hops_left=3, hops_first=0))
        assert old is not None
        self.assertIsNone(old.hops)

    def test_refuses_what_is_no_packet(self) -> None:
        whole = mesh_packet(BUOY, 1, TEXT)
        for payload in (b"", whole[:15], mesh_packet(0, 1, TEXT), mesh_packet(made.MESH_ALL, 1, TEXT)):
            with self.subTest(payload=payload):
                self.assertIsNone(meshtastic.packet_of(payload))
        self.assertIsNotNone(meshtastic.packet_of(whole[:16]))      # a header alone

    def test_a_default_channel_s_names(self) -> None:
        self.assertEqual([each.name for each in (DEFAULT, CUSTOM)], ["LongFast", "Custom"])
        # Settings of no preset are typed alone, and a preset's may be too.
        self.assertEqual([each.name for each in meshtastic.default_channels(9, 62_500.0)], ["Custom"])
        sent = mesh_packet(BUOY, 1, TEXT, channel="Custom")
        self.assertEqual(message(sent, DEFAULT, CUSTOM), ('Text: "Sea calm"', {}))
        self.assertIsNone(message(sent, DEFAULT))

    def test_reads_a_channel_s_message_under_its_key_alone(self) -> None:
        said = ('Text: "Sea calm"', {})
        self.assertEqual(message(mesh_packet(BUOY, 1, TEXT), DEFAULT), said)
        self.assertIsNone(message(mesh_packet(BUOY, 1, TEXT)))
        for authenticated in (False, True):
            for key in (MESH_KEY, MESH_KEY * 2):
                with self.subTest(authenticated=authenticated, size=len(key)):
                    sent = mesh_packet(BUOY, 7, TEXT, channel="Boats", key=key, authenticated=authenticated)
                    self.assertEqual(message(sent, DEFAULT, meshtastic.Channel("Boats", key)), said)
                    self.assertIsNone(message(sent, DEFAULT, meshtastic.Channel("Boats", bytes(16))))
        # In the clear, whatever the channels.
        self.assertEqual(message(mesh_packet(BUOY, 1, TEXT, key=b"")), said)

    def test_a_wrong_key_whose_hash_agrees_shows_nothing(self) -> None:
        # The header's hash is one byte: a key of the same hash agrees, and reads no message among many.
        rng = random.Random(7)
        read = 0
        for number in range(3_000):
            key = bytearray(rng.randbytes(16))
            key[0] ^= OWN.hash() ^ meshtastic.Channel("Boats", bytes(key)).hash()
            wrong = meshtastic.Channel("Boats", bytes(key))
            self.assertEqual(wrong.hash(), OWN.hash())
            content = mesh_content(1, rng.randbytes(20).hex().encode())
            read += message(mesh_packet(BUOY, number, content, channel="Boats", key=MESH_KEY), wrong) is not None
        self.assertEqual(read, 0)

    def test_a_direct_message_for_its_addressee_s_own_key_is_not_read(self) -> None:
        sent = bytearray(mesh_packet(BUOY, 1, TEXT, to=BOAT))
        sent[13] = 0        # such a packet names no channel
        self.assertIsNone(message(bytes(sent), DEFAULT, OWN))

    def test_a_channel_never_shows_its_key(self) -> None:
        for shown in (repr(OWN), str(OWN), f"{[OWN]}"):
            self.assertNotIn("Boats", shown)
            for form in (MESH_KEY.hex(), repr(MESH_KEY)[2:-1]):
                self.assertNotIn(form, shown)

    def test_random_bytes_never_raise(self) -> None:
        rng = random.Random(11)
        for _ in range(5_000):
            payload = rng.randbytes(rng.randrange(60))
            meshtastic.parse(payload)
            for reader in meshtastic.READERS.values():
                reader(payload)
            packet = meshtastic.packet_of(payload)
            if packet is not None:
                meshtastic.message_of(packet, (DEFAULT, OWN))


class ReadTest(unittest.TestCase):
    def test_what_each_port_says(self) -> None:
        position = made.mesh_position(-46.35, -123.1, -3, 14, 118)
        device = made.bytes_field(2, made.number_field(1, 81) + made.fixed_field(2, 3.9))
        weather = made.bytes_field(3, made.fixed_field(1, 14.2) + made.fixed_field(2, 57.0) + made.fixed_field(3, 1015.0))
        node = made.bytes_field(1, b"!0badf00d") + made.bytes_field(2, b"Buoy north") + made.bytes_field(3, b"BN")
        for port, payload, says, fields in (
                (1, "Mer calme à 7 h\n".encode(), 'Text: "Mer calme à 7 h"', {}),
                (3, position, "Position -46.35000, -123.10000, {speed_km_h}, {altitude_m}",
                 {"latitude": -46.35, "longitude": -123.1, "speed_km_h": 14, "course_deg": 118, "altitude_m": -3}),
                (3, b"", "Position, without one", {}),
                (4, node, "Its name: Buoy north, BN", {"name": "Buoy north", "short_name": "BN"}),
                (8, made.number_field(1, 5) + made.bytes_field(6, b"Reef"), 'Waypoint: "Reef"', {}),
                (67, device, "Telemetry: battery 81%, 3.90 V", {"battery": "81%", "battery_volts": 3.9}),
                (67, made.bytes_field(2, made.number_field(1, 101)), "Telemetry: battery powered", {"battery": "powered"}),
                (67, weather, "Telemetry: 14.2 °C, 57%, 1015 hPa",
                 {"temperature_c": 14.2, "humidity_pct": 57.0, "pressure_hpa": 1015.0}),
                (70, b"\x01\x02", "Traceroute", {}), (256, b"\xff", "Private application", {})):
            with self.subTest(port=port, says=says):
                self.assertEqual(message(mesh_packet(BUOY, 1, mesh_content(port, payload)), DEFAULT), (says, fields))

    def test_what_recent_firmwares_add_reads_too(self) -> None:
        # The bits that a position kept (field 23) and a packet that came through the internet (via_mqtt).
        rounded = made.mesh_position(-46.35, -123.1, precision=13)
        found = message(mesh_packet(BUOY, 1, mesh_content(3, rounded)), DEFAULT)
        assert found is not None
        self.assertEqual((found[1]["latitude"], found[1]["longitude"]), (-46.3732736, -123.0766080))
        relayed = mesh_packet(BUOY, 1, TEXT, via_internet=True)
        self.assertEqual(message(relayed, DEFAULT), ('Text: "Sea calm"', {}))
        for sent, through in ((relayed, True), (mesh_packet(BUOY, 1, TEXT), False)):
            packet = meshtastic.packet_of(sent)
            assert packet is not None
            self.assertEqual((packet.via_mqtt, packet.hop_limit, packet.hops), (through, 3, 0))

    def test_the_bits_that_a_position_kept(self) -> None:
        for bits, told in ((13, 13), (1, 1), (32, 32), (40, 32), (0, None)):
            with self.subTest(bits=bits):
                sent = meshtastic.Message(3, made.mesh_position(-46.35, -123.1, precision=bits), None)
                self.assertEqual(meshtastic.precision_bits(sent), told)
        # Neither a position without coordinates nor another message has any.
        rounded = made.mesh_position(-46.35, -123.1, precision=13)
        for port, payload in ((3, made.number_field(23, 13)), (3, b""), (8, rounded)):
            self.assertIsNone(meshtastic.precision_bits(meshtastic.Message(port, payload, None)))

    def test_a_name_is_bounded_as_the_firmware_bounds_it(self) -> None:
        # 39 bytes and 4: a longer one is cut between two characters, never within one.
        whole = "Buoy north of the reef, the second of 9"
        self.assertEqual(len(whole), 39)
        for name, short, shown in ((whole, "BN", f"{whole}, BN"), (whole + "0", "BUOYS", f"{whole}, BUOY"),
                                   ("W" * 90, "é" * 3, f"{'W' * 39}, éé"), ("é" * 30, "abc\u20ac", f"{'é' * 19}, abc")):
            with self.subTest(name=name):
                sent = made.bytes_field(2, name.encode()) + made.bytes_field(3, short.encode())
                found = message(mesh_packet(BUOY, 1, mesh_content(4, sent)), DEFAULT)
                assert found is not None
                self.assertEqual(found[0], f"Its name: {shown}")
                self.assertEqual(", ".join(found[1].values()), shown)

    def test_a_text_shows_as_sent(self) -> None:
        # Among them an emoji that Python's Unicode may not know yet, and one made of three, joined.
        for text in ("\U0001FAE9", "Sea \U0001F468\u200d\U0001F469\u200d\U0001F467 calm", "7\u00a0h", "{altitude_m}"):
            with self.subTest(text=ascii(text)):
                self.assertEqual(message(mesh_packet(BUOY, 1, mesh_content(1, text.encode())), DEFAULT),
                                 (f'Text: "{text}"', {}))

    def test_what_would_not_show_or_turn_a_line_shows_as_spaces(self) -> None:
        for text, says in (("a\r\nb\x00c\x9bd\u2028e\u2029f", 'Text: "a  b c d e f"'),
                           ("\u202eab\u2066c\u2069", 'Text: "ab c"'), (" \n", "Text, empty"),
                           ("\u200b\ufe0f", "Text, empty")):
            with self.subTest(text=ascii(text)):
                self.assertEqual(message(mesh_packet(BUOY, 1, mesh_content(1, text.encode())), DEFAULT), (says, {}))
        # Nothing to name a node by: its number stays.
        for name in ("\u200b", " \x07 "):
            node = made.bytes_field(2, name.encode()) + made.bytes_field(3, b"BN")
            sent = mesh_packet(BUOY, 1, mesh_content(4, node))
            self.assertEqual(message(sent, DEFAULT), ("Its name: BN", {"short_name": "BN"}))

    def test_a_content_that_does_not_read_whole_is_not_a_message(self) -> None:
        nowhere = made.fixed_field(1, 910_000_000) + made.fixed_field(2, 0)
        for content in (mesh_content(1, b"\xff\xfe"), mesh_content(1, b""), mesh_content(3, nowhere),
                        mesh_content(3, b"\x0d\x01"), mesh_content(500, b"x"), TEXT[:-1], TEXT + b"\x07",
                        TEXT + TEXT, made.bytes_field(2, b"Sea") + made.number_field(1, 1), b"\x08"):
            with self.subTest(content=content):
                self.assertIsNone(message(mesh_packet(BUOY, 1, content), DEFAULT))


def settings(**given: object) -> dict:
    return {**PLUGIN.defaults(), "meshtastic": True, "meshtastic_default": True, **given}


def frame(payload: bytes, crc_passed: bool | None = True) -> Frame:
    return Frame(0, 11, 250_000.0, 1, 0x2B, payload, crc_passed, 100.0, -7.26, -40.04, False, 16)


class PluginTest(unittest.TestCase):
    def read(self, decoder: LoraDecoder, payload: bytes, *, channel: core.ChannelInput = KNOWN, now_s: float = 100.0,
             crc_passed: bool | None = True) -> Output:
        output = Output()
        decoder._read(channel, frame(payload, crc_passed), now_s, output)
        return output

    def test_a_node_and_what_it_says(self) -> None:
        decoder = LoraDecoder(500_000.0, settings())
        self.read(decoder, mesh_packet(BUOY, 1, mesh_content(4, made.bytes_field(2, b"Buoy north"))))
        found = self.read(decoder, mesh_packet(BUOY, 2, mesh_content(3, made.mesh_position(-46.35, -123.1, 2, 14, 90)),
                                               hops_left=2))
        self.assertEqual(found.entities, {"Meshtastic !0badf00d": {
            "address": "!0badf00d", "name": "Buoy north", "latitude": -46.35, "longitude": -123.1, "speed_km_h": 14,
            "course_deg": 90, "altitude_m": 2, "hops": 1, "channel": "LongFast", "encrypted": False, "frames": 2,
            "family": "meshtastic", "colour": "meshtastic", "shape": "square", "frequency_hz": 869_525_000,
            "spreading_factor": 11, "bandwidth": "250 kHz", "coding": "4/5", "snr_db": -7.3, "level_dbfs": -40.0}})
        (said,) = found.messages
        self.assertEqual({key: said[key] for key in ("says", "sender", "format", "speed_km_h", "altitude_m")},
                         {"says": "Position -46.35000, -123.10000, {speed_km_h}, {altitude_m}", "sender": "Buoy north",
                          "format": "Meshtastic", "speed_km_h": 14, "altitude_m": 2})
        texts = [self.read(decoder, mesh_packet(BOAT, number, mesh_content(1, text), to=to)).messages[0]["says"]
                 for number, (text, to) in enumerate(((b"Sea calm", made.MESH_ALL), (b"Sea calm", BUOY),
                                                      (b" ", made.MESH_ALL)))]
        self.assertEqual(texts, ['Text to all: "Sea calm"', 'Text to Buoy north: "Sea calm"', "Text to all, empty"])

    def test_a_rounded_position_says_its_cell_until_a_finer_one(self) -> None:
        # 13 bits: the cell of 0.0524288° that holds the position, whose middle the node sends, and its furthest corner.
        decoder = LoraDecoder(500_000.0, settings())
        key = "Meshtastic !0badf00d"

        def position(number: int, latitude: float, longitude: float, bits: int) -> tuple[Output, dict]:
            sent = made.mesh_position(latitude, longitude, precision=bits)
            found = self.read(decoder, mesh_packet(BUOY, number, mesh_content(3, sent)))
            return found, found.entities[key]
        found, node = position(1, -46.35, -123.1, 13)
        south, west, side = -46.399488, -123.1028224, 0.0524288
        (shape,) = node["geometry"]
        self.assertEqual(shape["kind"], "area")
        for corner, wanted in zip(shape["points"], ((south, west), (south, west + side), (south + side, west + side),
                                                    (south + side, west))):
            np.testing.assert_allclose(corner, wanted, atol=1e-7)
        self.assertEqual((node["position_within_km"], node["outlined"]), (3.6, True))
        self.assertEqual(found.cleared[key], ["heard"])
        (said,) = found.messages
        self.assertEqual(said["says"], "Position -46.37327, -123.07661, within {position_within_km}, {speed_km_h}, "
                                       "{altitude_m}")
        self.assertEqual(said["position_within_km"], 3.6)
        # A packet that places nothing keeps the cell; a position as its node has it, or rounded by less than 100 m,
        # drops it.
        self.assertIn("geometry", self.read(decoder, mesh_packet(BUOY, 2, TEXT)).entities[key])
        for number, bits in ((3, 32), (4, 19), (5, 0)):
            position(10 + number, -46.35, -123.1, 13)
            found, node = position(number, -46.35, -123.1, bits)
            self.assertEqual(found.cleared[key], ["position_within_km", "geometry", "outlined", "heard"])
            self.assertFalse({"position_within_km", "geometry", "outlined"} & set(node))
            self.assertNotIn("within", found.messages[0]["says"])

    def test_a_cell_keeps_within_the_map_s_bounds(self) -> None:
        # Every precision, by the antimeridian and near the poles: the core takes what is drawn, a cell of a few bits
        # is told alone, and the node's true place is never further than what is told.
        drawn = 0
        for bits in range(1, 33):
            for latitude, longitude in ((-46.35, -123.1), (0.01, 179.99), (-88.9, -179.99), (78.2, 0.0), (89.99, 15.0)):
                sent = meshtastic.Message(3, made.mesh_position(latitude, longitude, precision=bits), None)
                said = meshtastic.read(sent)[1]
                if "latitude" not in said:      # the middle of the cell lies beyond the coordinates' bounds
                    continue
                away = distance_km((latitude, longitude), (said["latitude"], said["longitude"]))
                self.assertLessEqual(away, said.get("position_within_km", 0.1))
                if "geometry" in said:
                    core.check_geometry(said["geometry"])
                    drawn += 1
                self.assertEqual("geometry" in said, "position_within_km" in said and bits >= 4)
        self.assertGreater(drawn, 40)

    def test_what_came_through_the_internet_is_told_and_not_placed(self) -> None:
        decoder = LoraDecoder(500_000.0, settings())
        key, place = "Meshtastic !0badf00d", mesh_content(3, made.mesh_position(-46.35, -123.1, 7, precision=13))
        name = mesh_content(4, made.bytes_field(2, b"Buoy north"))
        found = self.read(decoder, mesh_packet(BUOY, 1, place, via_internet=True))
        self.assertEqual(found.entities[key]["heard"], "via the internet")
        self.assertFalse({"latitude", "longitude", "position_within_km", "geometry", "outlined", "altitude_m"}
                         & set(found.entities[key]))
        self.assertTrue(found.messages[0]["says"].endswith("within {position_within_km}, {speed_km_h}, {altitude_m}, "
                                                           "via the internet"))
        found = self.read(decoder, mesh_packet(BUOY, 2, name, via_internet=True))
        self.assertEqual((found.entities[key]["name"], found.messages[0]["says"]),
                         ("Buoy north", "Its name: Buoy north, via the internet"))
        # The same packet by radio places it, told once; nothing that comes through the internet moves it then.
        found = self.read(decoder, mesh_packet(BUOY, 1, place))
        self.assertEqual((found.messages, found.cleared[key]), ([], ["heard"]))
        self.assertEqual((found.entities[key]["latitude"], found.entities[key]["altitude_m"]), (-46.3732736, 7))
        far = mesh_content(3, made.mesh_position(10.0, 20.0))
        found = self.read(decoder, mesh_packet(BUOY, 3, far, via_internet=True))
        node = found.entities[key]
        self.assertEqual((node["latitude"], node["position_within_km"]), (-46.3732736, 3.6))
        self.assertNotIn("heard", found.entities[key])
        self.assertIn("via the internet", found.messages[0]["says"])
        # What no key reads says so too.
        hidden = mesh_packet(made.HIDDEN, 1, TEXT, channel="Boats", key=MESH_KEY, via_internet=True)
        self.assertEqual(self.read(decoder, hidden).messages[0]["says"],
                         "To all, 3 hops left, encrypted, via the internet")

    def test_braces_in_a_text_are_not_its_node_s_values(self) -> None:
        decoder = LoraDecoder(500_000.0, settings())
        self.read(decoder, mesh_packet(BUOY, 1, mesh_content(3, made.mesh_position(-46.35, -123.1, 7, 14))))
        found = self.read(decoder, mesh_packet(BUOY, 2, mesh_content(1, b"{altitude_m}, {speed_km_h}")))
        said = 'Text to all: "{altitude_m}, {speed_km_h}"'
        self.assertEqual((found.messages[0]["says"], found.journal[0][1].endswith(said)), (said, True))
        self.assertFalse({"altitude_m", "speed_km_h"} & found.messages[0].keys())
        (node,) = found.entities.values()
        self.assertEqual((node["altitude_m"], node["speed_km_h"]), (7, 14))

    def test_the_default_channel_of_settings_typed_by_hand(self) -> None:
        sent = mesh_packet(BUOY, 1, TEXT, channel="Custom")
        found = self.read(LoraDecoder(500_000.0, settings()), sent)
        self.assertEqual((found.messages[0]["says"], found.entities["Meshtastic !0badf00d"]["channel"]),
                         ('Text to all: "Sea calm"', "Custom"))
        found = self.read(LoraDecoder(500_000.0, settings(meshtastic_default=False)), sent)
        self.assertIn("encrypted", found.messages[0]["says"])

    def test_without_its_channel_s_key_the_header_alone(self) -> None:
        sent = mesh_packet(BOAT, 1, TEXT, channel="Boats", key=MESH_KEY, hops_left=1)
        for decoder, payload in ((LoraDecoder(500_000.0, settings()), sent),
                                 (LoraDecoder(500_000.0, settings(meshtastic_default=False)), mesh_packet(BOAT, 1, TEXT))):
            found = self.read(decoder, payload)
            node = found.entities["Meshtastic !0c0ffee1"]
            self.assertEqual((node["encrypted"], node["channel"]), (True, f"0x{payload[13]:02X}"))
            self.assertRegex(found.messages[0]["says"], r"^To all, [13] hops? left, encrypted$")
            self.assertNotIn("Sea", repr(found))

    def test_a_packet_repeated_is_told_once_and_counted(self) -> None:
        decoder = LoraDecoder(500_000.0, settings())
        first = self.read(decoder, mesh_packet(BUOY, 9, TEXT))
        again = self.read(decoder, mesh_packet(BUOY, 9, TEXT, hops_left=2), now_s=101.0, crc_passed=None)
        self.assertEqual((len(first.messages), again.messages), (1, []))
        self.assertEqual(again.entities["Meshtastic !0badf00d"]["frames"], 2)
        # Encrypted at first, it is told again once a key reads it.
        unread = LoraDecoder(500_000.0, settings(meshtastic_default=False))
        said = [self.read(unread, mesh_packet(BOAT, 4, TEXT)).messages for _ in range(2)]
        self.assertEqual([len(each) for each in said], [1, 0])
        decoder.carry(unread)
        said = [self.read(decoder, mesh_packet(BOAT, 4, TEXT)).messages for _ in range(2)]
        self.assertEqual([[each["says"] for each in one] for one in said], [['Text to all: "Sea calm"'], []])
        self.read(decoder, mesh_packet(BUOY, 9, TEXT))
        later = self.read(decoder, mesh_packet(BUOY, 9, TEXT), now_s=101.0 + meshtastic.REPEATS_S + 1)
        self.assertEqual(len(later.messages), 1)

    def test_unticked_it_shows_raw_on_the_free_channel_alone(self) -> None:
        for given in ({"meshtastic": False}, {"meshtastic": False, "meshtastic_default": False}):
            off = settings(free_hz=869_525_000, free_bandwidth="250", free_spreading="11", **given)
            raw = self.read(LoraDecoder(500_000.0, off), mesh_packet(BUOY, 1, TEXT))
            self.assertEqual([each["family"] for each in raw.entities.values()], ["other"])
            self.assertNotIn("Sea", repr(raw))
            self.assertEqual(self.read(LoraDecoder(500_000.0, settings(**given)), mesh_packet(BUOY, 1, TEXT)), Output())

    def test_a_frame_that_is_no_packet_shows_raw(self) -> None:
        found = self.read(LoraDecoder(500_000.0, settings()), b"short")
        self.assertEqual([each["family"] for each in found.entities.values()], ["other"])

    def test_without_cryptography_it_says_why_it_does_not_read(self) -> None:
        real = builtins.__import__

        def refused(name: str, *args: object, **kwargs: object) -> object:
            if name.startswith("cryptography"):
                raise ImportError(name)
            return real(name, *args, **kwargs)

        sent = mesh_packet(BUOY, 1, TEXT)
        with mock.patch.object(builtins, "__import__", refused):
            found = self.read(LoraDecoder(500_000.0, settings()), sent)
        self.assertEqual(found.messages[0]["says"],
                         "To all, 3 hops left, encrypted (python3-cryptography is missing)")

    def test_what_it_keeps_is_bounded_and_forgotten(self) -> None:
        nodes = meshtastic.Nodes()
        with mock.patch.object(meshtastic, "NODES_MAX", 3), mock.patch.object(meshtastic, "REPEATS_MAX", 3):
            for number in range(10):
                packet = meshtastic.packet_of(mesh_packet(BUOY + number, 1, TEXT))
                assert packet is not None
                nodes.read(packet, (), 100.0)
            self.assertEqual((len(nodes._nodes), len(nodes._heard_s), len(nodes._repeats)), (3, 3, 3))
        nodes.forget(100.0 + 3_601, 3_600.0)
        self.assertEqual((nodes._nodes, nodes._heard_s, nodes._repeats), ({}, {}, {}))

    def test_a_node_heard_again_is_kept_whatever_the_others(self) -> None:
        nodes = meshtastic.Nodes()
        heard = (BUOY, 100.0), (BOAT, 200.0), (BUOY, 3_000.0), (made.HIDDEN, 3_100.0)
        for number, (sender, heard_s) in enumerate(heard):
            packet = meshtastic.packet_of(mesh_packet(sender, number, TEXT))
            assert packet is not None
            nodes.read(packet, (), heard_s)
        nodes.forget(3_550.0, 3_600.0)      # none is that old, but two packets
        self.assertEqual(list(nodes._nodes), [BOAT, BUOY, made.HIDDEN])
        self.assertEqual(list(nodes._repeats), [(BUOY, 2), (made.HIDDEN, 3)])
        nodes.forget(3_801.0, 3_600.0)
        self.assertEqual((list(nodes._nodes), list(nodes._heard_s)), ([BUOY, made.HIDDEN],) * 2)

    def test_a_decoder_made_again_keeps_the_nodes(self) -> None:
        first = LoraDecoder(500_000.0, settings())
        self.read(first, mesh_packet(BUOY, 1, TEXT))
        second = LoraDecoder(500_000.0, settings(meshtastic_default=False))
        second.carry(first)
        found = self.read(second, mesh_packet(BUOY, 2, TEXT))
        self.assertEqual(found.entities["Meshtastic !0badf00d"]["frames"], 2)

    def test_the_mesh_on_its_channel_through_the_demodulator(self) -> None:
        band = made.Band(sent=made.mesh())
        decoder = LoraDecoder(500_000.0, settings())
        channel = lora.channel(made.MESH_HZ, 250_000.0, "Meshtastic")
        rng = np.random.default_rng(3)
        texts, nodes = [], {}
        for start in np.arange(0.0, band.period_s, 0.25):
            count = 125_000
            noise = (rng.standard_normal(count) + 1j * rng.standard_normal(count)) * np.sqrt(0.5)
            samples = (noise + band.samples(float(start), 500_000.0, count, 1.0)).astype(np.complex64)
            found = decoder.process(Block(samples, 500_000.0, made.MESH_HZ, 100.0 + float(start), channel=channel))
            if found is not None:
                texts += [each["says"] for each in found.messages]
                nodes.update(found.entities)
        self.assertEqual(texts, ["Its name: Buoy north, BN",
                                 "Position -46.37327, -123.07661, within {position_within_km}, {speed_km_h}, "
                                 "{altitude_m}",
                                 "Telemetry: battery 81%", 'Text to all: "Sea calm, all well"',
                                 "To all, 3 hops left, encrypted",
                                 f"Its name: {made.HARBOUR_NAME.decode()}, via the internet",
                                 "Position -30.20000, -110.40000, {speed_km_h}, {altitude_m}, via the internet"])
        self.assertEqual(sorted(nodes), ["Meshtastic !0b5e55ed", "Meshtastic !0badf00d", "Meshtastic !0c0ffee1"])
        self.assertEqual([key for key in sorted(nodes) if "latitude" in nodes[key]], ["Meshtastic !0badf00d"])

    def test_a_key_replaced_or_removed_while_it_runs_reads_nothing_more(self) -> None:
        typed = {"name": "Boats", "kind": "meshtastic", "key": MESH_KEY.hex()}
        held = LoraKeys()
        held.apply({"add": typed})
        run = core.PluginRun(PLUGIN, settings(meshtastic_default=False), Changes(), keys=held.keys,
                             plan=lambda: ((int(made.MESH_HZ), "Meshtastic LongFast"),))
        self.addCleanup(run.join)
        self.addCleanup(run.stop)
        rate_hz, centre_hz = 512_000.0, made.MESH_HZ + 80_000
        rng = np.random.default_rng(4)

        def told(number: int) -> str:
            """What the run says of a packet of its own, sent now."""
            sent = made.Transmission(mesh_packet(BOAT, number, TEXT, channel="Boats", key=MESH_KEY), 11, 0.1, 5.0,
                                     bandwidth_hz=250_000.0, sync_word=made.MESH_SYNC_WORD, carrier_hz=made.MESH_HZ)
            scene = made.Scene((sent,), sent.end_s + 0.2, number, rate_hz, (made.MESH_HZ - centre_hz,))
            before = len(run.results.since(0)[1])
            for block in scene.blocks(round(rate_hz / 10)):
                run.feed(block, rate_hz, centre_hz, 100.0 * number)
            quiet = (rng.standard_normal(51_200) * 0.7 + 0j).astype(np.complex64)
            run.feed(quiet, rate_hz, centre_hz, 100.0 * number)
            eventually(lambda: len(run.results.since(0)[1]) > before)
            return run.results.since(0)[1][-1]["fields"]["says"]
        self.assertEqual(told(1), 'Text to all: "Sea calm"')
        held.apply({"replace": 1, "with": {**typed, "key": bytes(range(16)).hex()}})
        self.assertEqual(told(2), "To all, 3 hops left, encrypted")
        held.apply({"replace": 1, "with": typed})
        self.assertEqual(told(3), 'Text to all: "Sea calm"')
        held.apply({"remove": 1})
        self.assertEqual(told(4), "To all, 3 hops left, encrypted")


if __name__ == "__main__":
    unittest.main()
