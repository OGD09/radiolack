"""Tests for LoRaWAN's frames (radiolack/plugins/lorawan.py) and what
LoRa's plugin does with them, on frames of fictitious devices that
tests/lora_modulator.py lays out apart from the reader, under made-up
keys, and on published examples, which check both (``PublishedTest``)."""

from __future__ import annotations

import builtins
import dataclasses
import random
import unittest
from unittest import mock

import numpy as np

from radiolack.plugins import core, lora, lorawan
from radiolack.plugins.core import Block, Output
from radiolack.plugins.lora import PLUGIN, LoraDecoder
from radiolack.plugins.lora_phy import Frame
from radiolack.plugins.lorakeys import Keys
from tests import lora_modulator as made
from tests.lora_modulator import CONFIRMED_DOWNLINK, CONFIRMED_UPLINK, DOWNLINK, UPLINK, wan_frame

KNOWN = lora.channel(made.WAN_HZ, 125_000.0, "LoRaWAN")
JOINER = lorawan.Joiner("Buoy", made.WAN_DEV_EUI, made.WAN_APP_KEY)
JOINED = dataclasses.replace(JOINER, session=lorawan.Device("Buoy", made.WAN_ADDRESS, *made.wan_session_keys(7)))
TIDE = lorawan.Device("Tide", made.WAN_ADDRESS, made.WAN_NETWORK_KEY, made.WAN_APPLICATION_KEY)
DEV_EUI = "00-00-00-00-00-00-00-2A"


def settings(**given: object) -> dict:
    return {**PLUGIN.defaults(), "lora_aprs": False, "lorawan": True, **given}


def data(payload: bytes) -> lorawan.Data:
    downlink = payload[0] >> 5 in (DOWNLINK, CONFIRMED_DOWNLINK)
    found = lorawan.frame_of(payload, downlink, not downlink)
    assert isinstance(found, lorawan.Data)
    return found


class FrameTest(unittest.TestCase):
    def test_reads_a_data_frame_s_header_in_the_clear(self) -> None:
        found = data(wan_frame(0x2_0107, b"abc", 10, kind=CONFIRMED_UPLINK, control=0x20, options=b"\x02\x03"))
        self.assertEqual((found.downlink, found.confirmed, found.address, found.acknowledges, found.counter, found.port,
                          len(found.content)), (False, True, made.WAN_ADDRESS, True, 0x0107, 10, 3))
        found = data(wan_frame(5, port=None, kind=DOWNLINK))
        self.assertEqual((found.downlink, found.confirmed, found.port, found.content), (True, False, None, b""))

    def test_reads_the_joins(self) -> None:
        sent = made.wan_join_request(0x0102)
        self.assertEqual(lorawan.frame_of(sent, False, True),
                         lorawan.JoinRequest(made.WAN_JOIN_EUI, made.WAN_DEV_EUI, 0x0102, sent[:-4], sent[-4:]))
        self.assertEqual(lorawan.eui_text(made.WAN_DEV_EUI), DEV_EUI)
        for size in (17, 33):
            self.assertEqual(lorawan.frame_of(b"\x20" + bytes(size - 1), True, False), lorawan.JoinAccept(bytes(size - 1)))

    def test_refuses_what_is_no_frame(self) -> None:
        uplink, downlink = wan_frame(1, b"abc"), wan_frame(1, b"abc", kind=DOWNLINK)
        for payload, inverted, has_crc in (
                (b"", False, True), (uplink[:11], False, True), (b"\x41" + uplink[1:], False, True),
                (b"\x44" + uplink[1:], False, True),        # another version, a reserved bit
                (b"\xC0" + uplink[1:], False, True), (b"\xE0" + uplink[1:], False, True),
                (uplink, True, True), (uplink, True, False), (uplink, False, False),        # a relay's, the wrong way
                (downlink, False, True), (downlink, True, True), (downlink, False, False),
                (wan_frame(1, port=None, control=0x0F), False, True),       # options that it does not hold
                (wan_frame(1, b"\x02", 0, options=b"\x02"), False, True),
                (made.wan_join_request(1)[:-1], False, True), (b"\x20" + bytes(17), True, False)):
            with self.subTest(payload=payload, inverted=inverted, has_crc=has_crc):
                self.assertIsNone(lorawan.frame_of(payload, inverted, has_crc))

    def test_a_join_heard_whole_opens_the_device_s_session(self) -> None:
        request = lorawan.frame_of(made.wan_join_request(7), False, True)
        self.assertTrue(lorawan.asked(request, JOINER))
        for other in (dataclasses.replace(JOINER, app_key=bytes(16)), dataclasses.replace(JOINER, dev_eui=1)):
            self.assertFalse(lorawan.asked(request, other))
        for channels in (b"", bytes(range(16))):
            answer = lorawan.frame_of(made.wan_join_accept(channels=channels), True, False)
            self.assertEqual(lorawan.session(answer, JOINER, 7), JOINED.session)
            self.assertNotEqual(lorawan.session(answer, JOINER, 8), JOINED.session)
            self.assertIsNone(lorawan.session(answer, dataclasses.replace(JOINER, app_key=bytes(16)), 7))
        self.assertNotIn(repr(made.WAN_APP_KEY)[2:-1], f"{JOINED!r} {Keys(joiners=(JOINED,))!r}")

    def test_random_bytes_never_raise(self) -> None:
        rng = random.Random(8)
        for _ in range(3_000):
            payload = rng.randbytes(rng.randrange(60))
            for inverted in (False, True):
                found = lorawan.frame_of(payload, inverted, not inverted)
                if isinstance(found, lorawan.Data):
                    self.assertIsNone(lorawan.opened(found, lorawan.Device("x", found.address, bytes(16), bytes(16))))

    def test_opens_a_frame_under_its_device_s_keys(self) -> None:
        long = bytes(range(222))
        for counter, content, port, kind, high in (
                (7, b"abc", 2, UPLINK, None), (0x1_0007, long, 223, UPLINK, None), (0xFF_FFFF, b"x", 1, UPLINK, None),
                (0x345_0001, b"x", 1, UPLINK, 0x345), (0x345_0001, b"x", 1, UPLINK, 0x344), (3, b"abc", 2, DOWNLINK, 9),
                (3, b"\x02\x30", 0, UPLINK, None), (3, b"", None, UPLINK, None), (4, bytes(16), 1, CONFIRMED_DOWNLINK, None)):
            with self.subTest(counter=counter, size=len(content), port=port, kind=kind):
                self.assertEqual(lorawan.opened(data(wan_frame(counter, content, port, kind=kind)), TIDE, high),
                                 (counter, content))

    def test_a_key_that_is_not_the_device_s_opens_nothing(self) -> None:
        sent = wan_frame(7, b"abc", 2)
        other = lorawan.Device("Tide", made.WAN_ADDRESS, bytes(16), made.WAN_APPLICATION_KEY)
        self.assertIsNone(lorawan.opened(data(sent), other))
        self.assertIsNone(lorawan.opened(data(wan_frame(7, address=made.WAN_STRANGER)), TIDE))
        for index in range(1, len(sent)):       # one bit wrong anywhere
            wrong = bytearray(sent)
            wrong[index] ^= 0x10
            found = lorawan.frame_of(bytes(wrong), False, True)
            if isinstance(found, lorawan.Data):
                self.assertIsNone(lorawan.opened(found, TIDE), index)
        # Beyond what is tried: no search goes on.
        self.assertIsNone(lorawan.opened(data(wan_frame(0x345_0001)), TIDE))

    def test_a_device_never_shows_its_keys(self) -> None:
        shown = f"{TIDE!r} {TIDE} {Keys(devices=(TIDE,))!r}"
        self.assertNotIn(repr(made.WAN_NETWORK_KEY)[2:-1], shown)
        self.assertNotIn("Tide", shown)

    def test_a_content_shows_its_octets_and_its_text(self) -> None:
        for content, shown in ((b"\x01\x67", "01 67"), (b"Tide", '54 69 64 65 "Tide"'), (b"ok", "6F 6B"),
                               (b"a\x00bc", "61 00 62 63"), (b"\xff\xfe\xfd", "FF FE FD")):
            self.assertEqual(lorawan.content_text(content), shown)


class PublishedTest(unittest.TestCase):
    """The examples that github.com/anthonykirby/lora-packet (MIT) gives with
    their keys in its README and its ``__tests__``, read on 2026-12-24:
    what neither the reader nor the test modulator wrote."""

    APP_KEY = bytes.fromhex("98929B92C49EDBA9676D646D3B612456")

    def test_a_data_frame(self) -> None:        # parse_test.ts, decrypt_test.ts, mic_test.ts
        sent = bytes.fromhex("40F17DBE4900020001954378762B11FF0D")
        keys = {"network_key": bytes.fromhex("44024241ED4CE9A68C6A8BC055233FD3"),
                "application_key": bytes.fromhex("EC925802AE430CA77FD3DD73CB2CC588")}
        found = data(sent)
        self.assertEqual((lorawan.address_text(found.address), found.counter, found.port), ("49BE7DF1", 2, 1))
        self.assertEqual(lorawan.opened(found, lorawan.Device("Example", found.address, **keys)), (2, b"test"))
        self.assertEqual(wan_frame(2, b"test", 1, address=0x49BE7DF1, **keys), sent)

    def test_a_request_to_join(self) -> None:       # mic_test.ts
        sent = bytes.fromhex("0039363463336913AA05693574323831330489C65B1304")
        request = lorawan.frame_of(sent, False, True)
        assert isinstance(request, lorawan.JoinRequest)
        self.assertEqual((lorawan.eui_text(request.join_eui), lorawan.eui_text(request.dev_eui), request.nonce),
                         ("AA-13-69-33-63-34-36-39", "33-31-38-32-74-35-69-05", 0x8904))
        self.assertTrue(lorawan.asked(request, lorawan.Joiner("Example", request.dev_eui, self.APP_KEY)))
        with mock.patch.object(made, "WAN_JOIN_EUI", request.join_eui):
            self.assertEqual(made.wan_join_request(0x8904, self.APP_KEY, request.dev_eui), sent)

    def test_the_session_that_an_answer_opens(self) -> None:        # parse_test.ts, mic_test.ts, key_gen_test.ts
        clear = bytes.fromhex("386337CCBBAAE7CD2C010000D9D0A6E7")       # given before AES seals it
        answer = lorawan.JoinAccept(made.aes_block(self.APP_KEY, clear, backwards=True))
        keys = bytes.fromhex("4E3D6E6AFBCC67AF2BA3C8E8EC4ACF4B"), bytes.fromhex("610897AA6F1460623443B527D3AC6A9D")
        self.assertEqual(lorawan.session(answer, lorawan.Joiner("Example", 0, self.APP_KEY), 0xF18E),
                         lorawan.Device("Example", 0x012CCDE7, *keys))
        with mock.patch.object(made, "WAN_ANSWER", clear[:6]):
            self.assertEqual(made.wan_session_keys(0xF18E, self.APP_KEY), keys)

    def test_an_answer_as_sealed(self) -> None:         # join_accept_encrypt.ts, whose fields and key are zeros
        answer = lorawan.frame_of(bytes.fromhex("20E3DE108795F776B8037610EF7869B5B3"), True, False)
        assert isinstance(answer, lorawan.JoinAccept)
        found = lorawan.session(answer, lorawan.Joiner("Example", 0, bytes(16)), 0)
        self.assertEqual(None if found is None else found.address, 0)


class PluginTest(unittest.TestCase):
    def read(self, decoder: LoraDecoder, payload: bytes, *devices: lorawan.Device, now_s: float = 100.0,
             channel: core.ChannelInput = KNOWN, joiners: tuple[lorawan.Joiner, ...] = ()) -> Output:
        downlink = payload[0] >> 5 in (1, DOWNLINK, CONFIRMED_DOWNLINK)
        decoder._keys = Keys(devices=devices, joiners=joiners)
        output = Output()
        decoder._read(channel, Frame(0, 7, 125_000.0, 1, 0x34, payload, None if downlink else True, 100.0, -7.26,
                                     -40.04, downlink, 20), now_s, output)
        return output

    def test_a_device_without_its_keys_shows_its_header(self) -> None:
        found = self.read(LoraDecoder(1e6, settings()), wan_frame(0x1_0007, b"Secret", 10))
        self.assertEqual(found.entities, {"LoRaWAN 0BADF00D": {
            "address": "0BADF00D", "encrypted": True, "counter": 7, "size_bytes": 6, "port": 10, "frames": 1,
            "family": "lorawan", "frequency_hz": 868_100_000, "spreading_factor": 7, "bandwidth": "125 kHz",
            "coding": "4/5", "snr_db": -7.3, "level_dbfs": -40.0}})
        self.assertEqual({key: found.messages[0][key] for key in ("says", "sender", "format")},
                         {"says": "Uplink 7, port 10, 6 bytes, encrypted", "sender": "0BADF00D", "format": "LoRaWAN"})
        self.assertNotIn("Secret", repr(found))

    def test_a_device_with_its_keys_shows_under_its_name(self) -> None:
        decoder = LoraDecoder(1e6, settings())
        sent = wan_frame(0x1_0007, b"Tide 1.4 m", 2)
        self.read(decoder, sent)
        found = self.read(decoder, sent, TIDE)      # told again, since the key reads it
        self.assertEqual(found.gone, ["LoRaWAN 0BADF00D"])
        (device,) = found.entities.values()
        self.assertEqual({key: device[key] for key in ("name", "address", "encrypted", "counter", "port", "frames")},
                         {"name": "Tide", "address": "0BADF00D", "encrypted": False, "counter": 0x1_0007, "port": 2,
                          "frames": 1})
        self.assertEqual((found.messages[0]["says"], found.messages[0]["sender"]),
                         ('Uplink 65543, port 2: 54 69 64 65 20 31 2E 34 20 6D "Tide 1.4 m"', "Tide"))
        again = self.read(decoder, sent, TIDE)
        self.assertEqual((again.messages, again.gone, [each["frames"] for each in again.entities.values()]),
                         ([], [], [2]))

    def test_what_each_frame_says(self) -> None:
        decoder = LoraDecoder(1e6, settings())
        for payload, says in (
                (wan_frame(1, b"\x02\x30", 0), "Uplink 1, port 0, network commands: 02 30"),
                (wan_frame(2, b"", 5), "Uplink 2, port 5, no content"),
                (wan_frame(3, b"\x01", 5, kind=CONFIRMED_UPLINK), "Confirmed uplink 3, port 5: 01"),
                (wan_frame(4, b"", None, kind=DOWNLINK, control=0x20), "Downlink 4, acknowledges, no content (no CRC)"),
                (wan_frame(5, b"a", 9, address=made.WAN_STRANGER), "Uplink 5, port 9, 1 byte, encrypted"),
                (made.wan_join_request(3), f"DevEUI {DEV_EUI}, JoinEUI 00-00-00-00-DE-AD-BE-E5"),
                (b"\x20" + bytes(16), "Join accept, encrypted (no CRC)")):
            with self.subTest(says=says):
                found = self.read(decoder, payload, TIDE)
                self.assertEqual([each["says"] for each in found.messages], [says])
                self.assertEqual(len(found.entities), not says.startswith("Join accept"))

    def test_a_device_that_joins_under_its_appkey(self) -> None:
        network_key, application_key = made.wan_session_keys(7)

        def uplink(counter: int) -> bytes:
            return wan_frame(counter, b"0.9 m", 2, network_key=network_key, application_key=application_key)
        decoder, key = LoraDecoder(1e6, settings()), f"LoRaWAN {DEV_EUI}"
        self.assertEqual(set(self.read(decoder, uplink(1), joiners=(JOINER,)).entities), {"LoRaWAN 0BADF00D"})
        found = self.read(decoder, made.wan_join_request(7), joiners=(JOINER,))
        self.assertEqual({name: found.entities[key].get(name) for name in ("name", "dev_eui", "address")},
                         {"name": "Buoy", "dev_eui": DEV_EUI, "address": None})
        self.assertEqual(found.messages[0]["sender"], "Buoy")
        found = self.read(decoder, made.wan_join_accept(), joiners=(JOINER,), now_s=106.0)
        self.assertEqual((found.messages[0]["says"], found.messages[0]["sender"], found.entities[key]["address"]),
                         ("Join accept, address 0BADF00D (no CRC)", "Buoy", "0BADF00D"))
        self.assertEqual(found.learned, [])     # not before a frame has passed under it
        found = self.read(decoder, uplink(2), joiners=(JOINER,), now_s=120.0)
        self.assertEqual((found.messages[0]["says"], found.gone, found.learned),
                         ('Uplink 2, port 2: 30 2E 39 20 6D "0.9 m"', ["LoRaWAN 0BADF00D"], [JOINED]))
        self.assertEqual((found.entities[key]["name"], found.entities[key]["encrypted"]), ("Buoy", False))
        # Kept, it is neither given again nor needs another join, in a decoder that heard none.
        self.assertEqual(self.read(decoder, uplink(3), joiners=(JOINED,), now_s=130.0).learned, [])
        found = self.read(LoraDecoder(1e6, settings()), uplink(4), joiners=(JOINED,))
        self.assertEqual((found.messages[0]["says"][:16], found.learned), ("Uplink 4, port 2", []))
        # Its AppKey removed, nothing reads it any more.
        self.assertIn("encrypted", self.read(decoder, uplink(5), now_s=140.0).messages[0]["says"])

    def test_a_removed_appkey_typed_again_waits_for_a_join(self) -> None:
        network_key, application_key = made.wan_session_keys(7)
        other = lorawan.Joiner("Other", 7, bytes(range(16)),
                               lorawan.Device("Other", made.WAN_STRANGER, bytes(16), bytes(16)))

        def typed(decoder: LoraDecoder, *joiners: lorawan.Joiner) -> None:
            """The next block comes with the keys as the user left them."""
            quiet = np.zeros(2_500, np.complex64)
            self.assertIsNone(decoder.process(Block(quiet, 250_000.0, made.WAN_HZ, 130.0, channel=KNOWN,
                                                    keys=Keys(joiners=joiners))))

        def uplink(decoder: LoraDecoder, counter: int, *joiners: lorawan.Joiner) -> str:
            sent = wan_frame(counter, b"0.9 m", 2, network_key=network_key, application_key=application_key)
            return self.read(decoder, sent, joiners=joiners, now_s=130.0 + counter).messages[0]["says"]
        for changes, forgotten in (((), False), (((JOINED, other),), False),       # kept, its session saved beside it
                                   (((JOINED,), (), (JOINER,)), True), (((JOINED,), (JOINER, other)), True)):
            with self.subTest(changes=changes):
                decoder = LoraDecoder(1e6, settings())
                typed(decoder, JOINER, other)
                self.read(decoder, made.wan_join_request(7), joiners=(JOINER,))
                self.read(decoder, made.wan_join_accept(), joiners=(JOINER,), now_s=106.0)
                self.assertIn("0.9 m", uplink(decoder, 1, JOINER))
                for joiners in changes:
                    typed(decoder, *joiners)
                again = LoraDecoder(1e6, settings())        # and through a change of settings
                again.carry(decoder)
                self.assertEqual("encrypted" in uplink(again, 2, JOINER), forgotten)

    def test_a_counter_that_goes_back_says_so(self) -> None:
        decoder = LoraDecoder(1e6, settings())
        sent = [(57, UPLINK), (12, UPLINK), (13, UPLINK), (0x1_0002, UPLINK), (0xFFFE, UPLINK), (3, DOWNLINK),
                (3, DOWNLINK), (2, DOWNLINK)]
        said = [each["says"] for counter, kind in sent
                for each in self.read(decoder, wan_frame(counter, b"\x01", 2, kind=kind), TIDE).messages]
        self.assertEqual(said, [
            "Uplink 57, port 2: 01", "Uplink 12, counter back from 57, port 2: 01", "Uplink 13, port 2: 01",
            "Uplink 65538, port 2: 01", "Uplink 65534, counter back from 65538, port 2: 01",
            "Downlink 3, port 2: 01 (no CRC)", "Downlink 2, counter back from 3, port 2: 01 (no CRC)"])
        # Without its keys, nothing proves which device sent it, nor its whole counter.
        said = [self.read(decoder, wan_frame(counter, b"\x01", 2, address=made.WAN_STRANGER), TIDE).messages[0]["says"]
                for counter in (57, 12)]
        self.assertEqual(said, [f"Uplink {counter}, port 2, 1 byte, encrypted" for counter in (57, 12)])

    def test_a_device_that_joins_again_counts_from_the_start(self) -> None:
        decoder = LoraDecoder(1e6, settings())
        for nonce, counter, now_s in ((7, 400, 100.0), (8, 1, 900.0)):
            network_key, application_key = made.wan_session_keys(nonce)
            sent = wan_frame(counter, b"\x01", 2, network_key=network_key, application_key=application_key)
            self.read(decoder, made.wan_join_request(nonce), joiners=(JOINER,), now_s=now_s)
            self.read(decoder, made.wan_join_accept(), joiners=(JOINER,), now_s=now_s + 5)
            self.assertEqual(self.read(decoder, sent, joiners=(JOINER,), now_s=now_s + 9).messages[0]["says"],
                             f"Uplink {counter}, port 2: 01")

    def test_two_devices_on_one_appkey(self) -> None:
        # As development kits often are: the answer's MIC passes under both, and the latest that asked is let in.
        twin = dataclasses.replace(JOINER, name="Twin", dev_eui=made.WAN_DEV_EUI + 1)
        network_key, application_key = made.wan_session_keys(7)
        sent = wan_frame(1, b"0.9 m", 2, network_key=network_key, application_key=application_key)
        for joiners in ((twin, JOINER), (JOINER, twin)):
            for asked in ((), (made.wan_join_request(6, dev_eui=twin.dev_eui),)):
                with self.subTest(joiners=joiners, both=bool(asked)):
                    decoder = LoraDecoder(1e6, settings())
                    for payload in asked:
                        self.read(decoder, payload, joiners=joiners, now_s=99.0)
                    self.read(decoder, made.wan_join_request(7), joiners=joiners)
                    found = self.read(decoder, made.wan_join_accept(), joiners=joiners, now_s=105.0)
                    self.assertEqual((found.messages[0]["says"], found.messages[0]["sender"]),
                                     ("Join accept, address 0BADF00D (no CRC)", "Buoy"))
                    found = self.read(decoder, sent, joiners=joiners, now_s=120.0)
                    self.assertEqual((found.messages[0]["sender"], found.learned), ("Buoy", [JOINED]))
        # No request heard: nothing says which of the two it lets in.
        found = self.read(LoraDecoder(1e6, settings()), made.wan_join_accept(), joiners=(twin, JOINER))
        self.assertEqual((found.messages[0]["says"], found.entities),
                         ("Join accept, address 0BADF00D, its request not heard (no CRC)", {}))
        self.assertNotIn("sender", found.messages[0])

    def test_a_join_heard_in_part_opens_nothing(self) -> None:
        for request, asked_s, says in ((None, 0.0, ", its request not heard"), (7, 80.0, ", its request not heard"),
                                       (6, 95.0, "")):       # another request's: its keys would be wrong
            with self.subTest(request=request, asked_s=asked_s):
                decoder = LoraDecoder(1e6, settings())
                if request is not None:
                    self.read(decoder, made.wan_join_request(request), joiners=(JOINER,), now_s=asked_s)
                found = self.read(decoder, made.wan_join_accept(), joiners=(JOINER,))
                self.assertEqual(found.messages[0]["says"], f"Join accept, address 0BADF00D{says} (no CRC)")
                network_key, application_key = made.wan_session_keys(7)
                sent = wan_frame(1, b"a", 2, network_key=network_key, application_key=application_key)
                found = self.read(decoder, sent, joiners=(JOINER,), now_s=110.0)
                self.assertIn("encrypted", found.messages[0]["says"])
                self.assertEqual(found.learned, [])
        found = self.read(LoraDecoder(1e6, settings()), made.wan_join_request(7),
                          joiners=(dataclasses.replace(JOINER, app_key=bytes(16)),))
        self.assertEqual(found.messages[0]["sender"], "Join request")

    def test_two_devices_at_one_address_stay_apart(self) -> None:
        decoder = LoraDecoder(1e6, settings())
        twin = lorawan.Device("Twin", made.WAN_ADDRESS, bytes(16), bytes(16))
        names = [[each["name"] for each in self.read(decoder, payload, TIDE, twin).entities.values()]
                 for payload in (wan_frame(1, b"a"), wan_frame(1, b"a", network_key=bytes(16), application_key=bytes(16)))]
        self.assertEqual(names, [["Tide"], ["Twin"]])

    def test_unticked_or_no_frame_of_its_own_it_shows_raw(self) -> None:
        off = settings(lorawan=False, free_hz=int(made.WAN_HZ), free_spreading="7")
        found = self.read(LoraDecoder(1e6, off), wan_frame(1, b"Tide"), TIDE)
        self.assertEqual([each["family"] for each in found.entities.values()], ["other"])
        self.assertNotIn("Tide", repr(found))
        self.assertEqual(self.read(LoraDecoder(1e6, settings(lorawan=False)), wan_frame(1)), Output())
        found = self.read(LoraDecoder(1e6, settings()), b"\xE0proprietary")
        self.assertEqual([each["family"] for each in found.entities.values()], ["other"])

    def test_without_cryptography_it_says_why_it_does_not_read(self) -> None:
        real, sent = builtins.__import__, wan_frame(1, b"a", 2)
        join = made.wan_join_request(3), made.wan_join_accept()

        def refused(name: str, *args: object, **kwargs: object) -> object:
            if name.startswith("cryptography"):
                raise ImportError(name)
            return real(name, *args, **kwargs)

        with mock.patch.object(builtins, "__import__", refused):
            found = self.read(LoraDecoder(1e6, settings()), sent, TIDE)
            joins = [self.read(LoraDecoder(1e6, settings()), payload, joiners=(JOINER,)).messages[0]["says"]
                     for payload in join]
        self.assertEqual(found.messages[0]["says"],
                         "Uplink 1, port 2, 1 byte, encrypted (python3-cryptography is missing)")
        self.assertEqual(joins, [f"DevEUI {DEV_EUI}, JoinEUI 00-00-00-00-DE-AD-BE-E5",
                                 "Join accept, encrypted (python3-cryptography is missing) (no CRC)"])

    def test_what_it_keeps_is_bounded_forgotten_and_carried(self) -> None:
        devices = lorawan.Devices()
        with mock.patch.object(lorawan, "DEVICES_MAX", 3):
            for number in range(10):
                devices.read(data(wan_frame(1, address=number + 1)), (), 100.0)
            devices.forget(100.0, 3_600.0)
            self.assertEqual((len(devices._known), len(devices._latest)), (3, 3))
            devices.read(data(wan_frame(2, address=8)), (), 3_000.0)       # heard again: the others leave alone
        devices.forget(100.0 + 3_601, 3_600.0)
        self.assertEqual(list(devices._known), [f"{8:08X}"])
        devices.forget(3_000.0 + 3_601, 3_600.0)
        self.assertEqual(devices._known, {})
        first, second = LoraDecoder(1e6, settings()), LoraDecoder(1e6, settings())
        self.read(first, wan_frame(1))
        second.carry(first)
        self.assertEqual(self.read(second, wan_frame(2)).entities["LoRaWAN 0BADF00D"]["frames"], 2)

    def test_the_network_on_its_channel_through_the_demodulator(self) -> None:
        band = made.Band(sent=made.wan())
        rng = np.random.default_rng(3)
        for ticked in (True, False):
            decoder = LoraDecoder(1e6, settings() if ticked else
                                  settings(lorawan=False, free_hz=int(made.WAN_HZ), free_spreading="9"))
            channel = KNOWN if ticked else lora.channel(made.WAN_HZ, 125_000.0, lora.FREE_LABEL)
            says = []
            for start in np.arange(0.0, band.period_s, 0.25):
                count = 62_500
                noise = (rng.standard_normal(count) + 1j * rng.standard_normal(count)) * np.sqrt(0.5)
                samples = (noise + band.samples(float(start), 250_000.0, count, 1.0)).astype(np.complex64)
                found = decoder.process(Block(samples, 250_000.0, made.WAN_HZ, 100.0 + float(start), channel=channel,
                                              keys=Keys(devices=(TIDE,))))
                says += [] if found is None else [each["says"] for each in found.messages]
            if ticked:
                self.assertEqual(says, ['Uplink 65543, port 2: 54 69 64 65 20 31 2E 34 20 6D "Tide 1.4 m"',
                                        "Uplink 65544, port 2: 01 67 E1", "Downlink 41, acknowledges, no content (no CRC)",
                                        "Uplink 5, port 10, 7 bytes, encrypted",
                                        f"DevEUI {DEV_EUI}, JoinEUI 00-00-00-00-DE-AD-BE-E5"])
            else:       # inverted chirps are not sought then
                self.assertEqual([each[:36] for each in says], ["SF 9, 125 kHz, sync word 0x34, 16 by"])


if __name__ == "__main__":
    unittest.main()
