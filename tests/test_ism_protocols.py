"""Tests for the ISM sensors' protocols (radiolack/plugins/ism_remotes.py,
ism_weather.py, ism_meters.py and the ism_rtl433_*.py ports): each
decoded through the chain from the test modulator's fictitious sensors
(tests/ism_modulator.py), its identifier and fields those that the
modulator drew, the weather sensors' and the tyres' among all the
plugin's protocols, and the frames that their checks or repeat rule
refuse."""

import functools
import itertools
import struct
import unittest
from pathlib import Path

import numpy as np

from radiolack.plugins import (ism, ism_meters, ism_remotes, ism_rtl433_acurite, ism_rtl433_ambient_weather,
                               ism_rtl433_bits, ism_rtl433_bresser, ism_rtl433_fineoffset,
                               ism_rtl433_fineoffset_wh1080, ism_rtl433_infactory, ism_rtl433_lacrosse_tx141x,
                               ism_rtl433_lacrosse_tx35, ism_rtl433_nexus, ism_rtl433_rubicson,
                               ism_rtl433_tpms_bmw, ism_rtl433_tpms_citroen, ism_rtl433_tpms_ford,
                               ism_rtl433_tpms_honda, ism_rtl433_tpms_hyundai_vdo, ism_rtl433_tpms_jeep,
                               ism_rtl433_tpms_kia, ism_rtl433_tpms_nissan, ism_rtl433_tpms_pmv107j,
                               ism_rtl433_tpms_renault, ism_rtl433_tpms_schrader, ism_rtl433_tpms_toyota,
                               ism_weather, pulses)
from radiolack.plugins import ism_rtl433_m_bus as m_bus
from tests import ism_modulator as modulator
from tests.test_pulses import PROTOCOLS, decoded, rate_of, scene_of

ROOT = Path(__file__).resolve().parent.parent

# Pull request 3c's sensors sent by FSK start past the noise's first estimate, as the measure's do: a
# frame sent while the chain learns the noise may be missed.
SETTLED_S = 0.3


def readings(coding, seeds=range(4), level_db=15.0, protocols=PROTOCOLS, start_s=0.05):
    """Each seed's transmission and the readings decoded from it."""
    for seed in seeds:
        rng = np.random.default_rng(seed)
        sent = modulator.transmission(coding, rng, round(start_s * rate_of(coding)), level_db)
        frames, _ = decoded(scene_of([sent], rate_of(coding), seed), protocols=protocols)
        yield sent, [frame.reading for frame in frames]


def rows(bits, count=1, gap=0.01):
    return [pulses.Row(np.asarray(bits, np.uint8), index * gap) for index in range(count)]


def bits_of(data, count=None):
    return modulator.bits_of(data, count)


class DecodedTest(unittest.TestCase):
    def check(self, coding, model, protocols=PROTOCOLS, start_s=0.05):
        for sent, found in readings(coding, protocols=protocols, start_s=start_s):
            with self.subTest(seed=sent.sent.id):
                self.assertEqual(len(found), 1)
                reading = found[0]
                self.assertEqual(reading.data, sent.sent.data)
                self.assertEqual(reading.id, sent.sent.id)
                self.assertEqual(reading.model, model)
                for key, value in sent.sent.values.items():
                    if isinstance(value, float):
                        self.assertAlmostEqual(reading.fields[key], value, places=6, msg=key)
                    else:
                        self.assertEqual(reading.fields[key], value, key)

    def test_ev1527(self):
        self.check(modulator.OOK_PWM, "PT2262/EV1527")

    # The remotes of pull request 5, among all the plugin's protocols.
    def test_pt2262_with_its_tri_state_code(self):
        self.check(modulator.PT2262, "PT2262/EV1527", protocols=ism.PROTOCOLS)

    def test_keeloq_without_its_hopping_code(self):
        self.check(modulator.KEELOQ, "KeeLoq", protocols=ism.PROTOCOLS)
        for sent, found in readings(modulator.KEELOQ, protocols=ism.PROTOCOLS):
            # The reading's bytes: the serial number, the buttons and VLOW, 33 bits, never the hopping code.
            self.assertEqual(len(found[0].data), 5)
            self.assertNotIn("hopping", repr(found[0].fields))

    def test_nexus(self):
        self.check(modulator.OOK_PPM, "Nexus-TH")      # the modulator's probes send a humidity

    def test_oregon_v3(self):
        self.check(modulator.OOK_MANCHESTER, "Oregon-THGR810")

    def test_renault(self):
        self.check(modulator.FSK_MANCHESTER, "Renault")

    def test_wireless_mbus_t1(self):
        self.check(modulator.FSK_T1, "Wireless-MBus")

    # The meters of pull request 7a, among all the plugin's protocols.
    def test_wireless_mbus_c1(self):
        self.check(modulator.FSK_C1, "Wireless-MBus", ism.PROTOCOLS)

    def test_wireless_mbus_s1(self):
        self.check(modulator.FSK_S1, "Wireless-MBus", ism.PROTOCOLS)

    def test_each_meter_is_its_own_protocol_s_alone(self):
        # Seed 0's S1 frame was read by BMW's tyres too, before their chips' spread was narrowed.
        for coding in modulator.MBUS_CODINGS:
            for seed in range(8):
                with self.subTest(coding=coding, seed=seed):
                    sent = modulator.transmission(coding, np.random.default_rng(seed), round(0.3 * rate_of(coding)),
                                                  12.0)
                    frames, _ = decoded(scene_of([sent], rate_of(coding), seed), protocols=ism.PROTOCOLS)
                    self.assertEqual([(frame.protocol.name, frame.reading.data) for frame in frames],
                                     [(sent.sent.protocol, sent.sent.data)])

    # The weather sensors that pull request 3b ported, among all the plugin's protocols.
    def test_rubicson(self):
        self.check(modulator.RUBICSON, "Rubicson-Temperature", ism.PROTOCOLS)

    def test_infactory(self):
        self.check(modulator.INFACTORY, "inFactory-TH", ism.PROTOCOLS)

    def test_lacrosse_tx141th_bv2(self):
        self.check(modulator.TX141TH, "LaCrosse-TX141THBv2", ism.PROTOCOLS)

    def test_fine_offset_wh2(self):
        self.check(modulator.WH2, "Fineoffset-WH2", ism.PROTOCOLS)

    def test_ambient_weather_f007th(self):
        self.check(modulator.F007TH, "Ambientweather-F007TH", ism.PROTOCOLS)

    def test_acurite_592txr(self):
        self.check(modulator.ACURITE_TOWER, "Acurite-Tower", ism.PROTOCOLS)

    # Those of pull request 3c, the FSK ones sent as NRZ, among all the plugin's protocols.
    def test_fine_offset_wh1080_by_on_off_keying(self):
        self.check(modulator.WH1080, "Fineoffset-WHx080", ism.PROTOCOLS)

    def test_fine_offset_wh1080_by_fsk(self):
        self.check(modulator.WH1080_FSK, "Fineoffset-WHx080", ism.PROTOCOLS, SETTLED_S)

    def test_lacrosse_tx29_it(self):
        self.check(modulator.TX29, "LaCrosse-TX29IT", ism.PROTOCOLS, SETTLED_S)

    def test_lacrosse_tx35dth_it(self):
        self.check(modulator.TX35, "LaCrosse-TX35DTHIT", ism.PROTOCOLS, SETTLED_S)

    def test_bresser_5in1(self):
        self.check(modulator.BRESSER_5IN1, "Bresser-5in1", ism.PROTOCOLS, SETTLED_S)

    def test_bresser_6in1(self):
        self.check(modulator.BRESSER_6IN1, "Bresser-6in1", ism.PROTOCOLS, SETTLED_S)

    def test_each_fsk_sensor_is_its_own_protocols_alone(self):
        # TX29's bits are half TX35's, and the two Bressers share their bit and sync word.
        for coding, name in ((modulator.TX29, "LaCrosse TX29-IT"), (modulator.TX35, "LaCrosse TX35DTH-IT"),
                             (modulator.BRESSER_5IN1, "Bresser 5-in-1"), (modulator.BRESSER_6IN1, "Bresser 6-in-1"),
                             (modulator.WH1080_FSK, "Fine Offset WH1080 (FSK)")):
            for seed in range(4, 8):
                with self.subTest(coding=coding, seed=seed):
                    sent = modulator.transmission(coding, np.random.default_rng(seed),
                                                  round(SETTLED_S * rate_of(coding)), 15.0)
                    frames, _ = decoded(scene_of([sent], rate_of(coding), seed), protocols=ism.PROTOCOLS)
                    self.assertEqual([frame.protocol.name for frame in frames], [name])

    # The tyres of pull request 6, among all the plugin's protocols.
    def test_citroen(self):
        # Jeep's box reads its frames too: Citroen's alone here, each tyre among all below.
        self.check(modulator.CITROEN, "Citroen", ism_rtl433_tpms_citroen.PROTOCOLS, SETTLED_S)

    def test_ford(self):
        self.check(modulator.FORD, "Ford", ism.PROTOCOLS, SETTLED_S)

    def test_toyota(self):
        self.check(modulator.TOYOTA, "Toyota", ism.PROTOCOLS, SETTLED_S)

    def test_pmv107j(self):
        self.check(modulator.PMV107J, "PMV-107J", ism.PROTOCOLS, SETTLED_S)

    def test_hyundai_vdo(self):
        self.check(modulator.HYUNDAI_VDO, "Hyundai-VDO", ism.PROTOCOLS, SETTLED_S)

    def test_kia(self):
        self.check(modulator.KIA, "Kia", ism.PROTOCOLS, SETTLED_S)

    def test_schrader_eg53ma4(self):
        self.check(modulator.SCHRADER_EG53MA4, "Schrader-EG53MA4", ism.PROTOCOLS, SETTLED_S)

    def test_schrader_smd3ma4(self):
        self.check(modulator.SCHRADER_SMD3MA4, "Schrader-SMD3MA4", ism.PROTOCOLS, SETTLED_S)

    def test_nissan(self):
        # Its frame is the SMD3MA4's sent by FSK: a tone of it keyed is not read again by on-off keying.
        self.check(modulator.NISSAN, "Nissan", ism.PROTOCOLS, SETTLED_S)

    def test_bmw(self):
        self.check(modulator.BMW, "BMW-GEN5", ism.PROTOCOLS, SETTLED_S)

    def test_audi_s_pressure_alert(self):
        self.check(modulator.AUDI, "Audi-PressureAlert", ism.PROTOCOLS, SETTLED_S)

    def test_jeep(self):
        # Citroen's frame: Jeep's box alone here, the two together in test_ism.
        self.check(modulator.JEEP, "Jeep", ism_rtl433_tpms_jeep.PROTOCOLS, SETTLED_S)

    def test_honda_trw(self):
        self.check(modulator.HONDA, "Honda-TRW", ism.PROTOCOLS, SETTLED_S)

    def test_each_tyre_is_its_own_protocol_s_alone(self):
        # Several share VDO's preamble and Manchester, at 52 us; Kia's and Honda's chips are 50 us.
        # Jeep's frames are Citroen's, as rtl_433's files say: each box reads both.
        same = {"Citroen TPMS", "Jeep TPMS"}
        for coding in (*modulator.TYRE_CODINGS, modulator.FSK_MANCHESTER):
            for seed in range(4, 8):
                with self.subTest(coding=coding, seed=seed):
                    sent = modulator.transmission(coding, np.random.default_rng(seed),
                                                  round(SETTLED_S * rate_of(coding)), 15.0)
                    frames, _ = decoded(scene_of([sent], rate_of(coding), seed), protocols=ism.PROTOCOLS)
                    expected = same if sent.sent.protocol in same else {sent.sent.protocol}
                    self.assertEqual(sorted(frame.protocol.name for frame in frames), sorted(expected))

    def test_each_protocol_names_its_source(self):
        for protocol in PROTOCOLS + ism.PROTOCOLS:
            with self.subTest(protocol=protocol.name):
                self.assertTrue(protocol.source)

    def test_each_port_of_rtl_433_has_its_notice_in_the_package(self):
        copyright = (ROOT / "packaging" / "copyright").read_text(encoding="utf-8")
        ports = sorted((ROOT / "src" / "radiolack" / "plugins").glob("ism_rtl433_*.py"))
        self.assertGreater(len(ports), 10)
        for port in ports:
            with self.subTest(port=port.name):
                self.assertIn(f"Files: src/radiolack/plugins/{port.name}\n", copyright)
                self.assertIn("9abb1f4334faba1e779d576e0552564a4490edee", port.read_text(encoding="utf-8"))


class RefusedTest(unittest.TestCase):
    """Rows that a protocol must refuse, its check or repeat rule broken."""

    def test_ev1527_needs_three_identical_rows(self):
        code = [1, 0, 1, 1] * 5 + [0, 1, 1, 0]
        self.assertEqual(len(ism_remotes.read_pt2262_ev1527(rows(code, 3))), 1)
        self.assertEqual(ism_remotes.read_pt2262_ev1527(rows(code, 2)), [])
        self.assertEqual(ism_remotes.read_pt2262_ev1527(rows(code, 2) + rows(code[:-1] + [1], 1)), [])
        self.assertEqual(ism_remotes.read_pt2262_ev1527(rows([0] * 20 + [0, 1, 1, 0], 3)), [])

    def test_a_tri_state_code_only_where_every_pair_is_one(self):
        # PT2262's "0" is EV1527's 00, "1" 11 and "f" 01; 10 is no PT2262 bit.
        pt2262 = [0, 0, 1, 1, 0, 1] * 4
        [reading] = ism_remotes.read_pt2262_ev1527(rows(pt2262, 3))
        self.assertEqual(reading.fields["tri_state"], "01F01F01F01F")
        ev1527 = [1, 0] + pt2262[2:]
        [reading] = ism_remotes.read_pt2262_ev1527(rows(ev1527, 3))
        self.assertNotIn("tri_state", reading.fields)
        self.assertEqual(reading.fields["code"], "fixed")

    def keeloq_bits(self, serial=0x1234567, buttons=(0, 1, 0, 0), low=0):
        hopping = [1, 0, 0, 1] * 8
        return hopping + [(serial >> index) & 1 for index in range(28)] + list(buttons) + [low, 0]

    def test_keeloq_needs_its_preamble_and_66_bits(self):
        preamble = rows([1] * 12)
        word = rows(self.keeloq_bits())
        [reading] = ism_remotes.read_keeloq(preamble + word)
        self.assertEqual((reading.model, reading.id), ("KeeLoq", "1234567"))
        self.assertEqual(reading.fields, {"button": 1, "code": "rolling, encrypted", "battery_ok": True})
        self.assertEqual(ism_remotes.read_keeloq(word), [])                         # no preamble
        self.assertEqual(ism_remotes.read_keeloq(rows([1] * 8) + word), [])         # too short a preamble
        self.assertEqual(ism_remotes.read_keeloq(rows([1, 0] * 6) + word), [])      # not the preamble's pulses
        self.assertEqual(ism_remotes.read_keeloq(preamble + rows(self.keeloq_bits()[:65])), [])
        self.assertEqual(ism_remotes.read_keeloq(preamble + rows(self.keeloq_bits(serial=0))), [])
        # S3, S0, S1 and S2 are bits 60 to 63; VLOW, bit 64, the battery low.
        [reading] = ism_remotes.read_keeloq(preamble + rows(self.keeloq_bits(buttons=(1, 0, 0, 1), low=1)))
        self.assertEqual((reading.fields["button"], reading.fields["battery_ok"]), (8 + 4, False))

    def test_keeloq_s_bytes_leave_its_hopping_code_and_repeat_bit_out(self):
        first, held = self.keeloq_bits(), self.keeloq_bits()
        held[0], held[65] = 1 - held[0], 1          # another hopping code, and the repeat bit
        [one] = ism_remotes.read_keeloq(rows([1] * 12) + rows(first))
        [two] = ism_remotes.read_keeloq(rows([1] * 12) + rows(held))
        self.assertEqual(one.data, two.data)

    def nexus_bits(self, b1=0x05, b2=0x67):
        data = bytes([0x2A, b1, b2, 0xF3, 0x20])
        return bits_of(data, 36)

    def test_nexus_needs_its_constant_nibble_and_three_repeats(self):
        self.assertEqual(len(ism_rtl433_nexus.read_nexus(rows(self.nexus_bits(), 3))), 1)
        self.assertEqual(ism_rtl433_nexus.read_nexus(rows(self.nexus_bits(), 2)), [])
        broken = self.nexus_bits()
        broken[24] = 0          # the constant nibble 1111
        self.assertEqual(ism_rtl433_nexus.read_nexus(rows(broken, 3)), [])

    def test_nexus_leaves_rubicsons_layout_to_its_family(self):
        for b2 in range(256):
            data = bytes([0x2A, 0x05, b2, 0xF3, 0x20])
            rubicson = bytes((data[0], data[1], data[2], data[3] & 0xF0, (data[3] & 0x0F) << 4 | data[4] >> 4))
            if pulses.crc8(rubicson, 0x31, 0x6C) == 0:
                self.assertEqual(ism_rtl433_nexus.read_nexus(rows(bits_of(data, 36), 3)), [])
                break
        else:
            self.fail("no Rubicson layout found")

    def test_oregon_refuses_a_wrong_sum(self):
        values, _, _ = modulator.oregon_nibbles(np.random.default_rng(11))
        sync = list(ism_weather.OREGON_SYNC)
        good = sync + [(value >> shift) & 1 for value in values for shift in range(4)]
        self.assertEqual(len(ism_weather.read_oregon_v3(rows(good))), 1)
        values[15] ^= 1
        bad = sync + [(value >> shift) & 1 for value in values for shift in range(4)]
        self.assertEqual(ism_weather.read_oregon_v3(rows(bad)), [])

    @staticmethod
    def oregon_read(channel=None, identifier=(0xF, 0x8, 0x2, 0x4)):
        values, rolling, expected = modulator.oregon_nibbles(np.random.default_rng(12), channel, identifier)
        bits = list(ism_weather.OREGON_SYNC) + [(value >> shift) & 1 for value in values for shift in range(4)]
        return ism_weather.read_oregon_v3(rows(bits)), rolling, expected

    def test_oregon_gives_the_channel_s_nibble_as_rtl_433_does(self):
        for channel in (1, 3, 4, 5, 10):
            found, rolling, _ = self.oregon_read(channel)
            with self.subTest(channel=channel):
                self.assertEqual([(each.id, each.channel, each.fields["channel"]) for each in found],
                                 [(rolling, channel, channel)])

    def test_oregon_takes_the_thgr810_s_ids_as_rtl_433_does(self):
        # Any second nibble (rebranded sensors' F024, F224, FA24, and F124 with rtl_433's button bit), and F8B4.
        for identifier in ((0xF, 0x8, 0x2, 0x4), (0xF, 0x0, 0x2, 0x4), (0xF, 0x2, 0x2, 0x4), (0xF, 0xA, 0x2, 0x4),
                           (0xF, 0x1, 0x2, 0x4), (0xF, 0x8, 0xB, 0x4)):
            found, _, expected = self.oregon_read(identifier=identifier)
            with self.subTest(identifier=identifier):
                self.assertEqual([each.fields for each in found], [expected])
        # Another sensor's ID, its sum right: THGR122NX's 1D20, and F825.
        for identifier in ((0x1, 0xD, 0x2, 0x0), (0xF, 0x8, 0x2, 0x5), (0xF, 0x8, 0xB, 0x5)):
            with self.subTest(identifier=identifier):
                self.assertEqual(self.oregon_read(identifier=identifier)[0], [])

    def test_oregon_reads_the_temperature_s_sign_and_bounds_as_rtl_433_does(self):
        def read(tenths: int, sign: int) -> list[float]:
            values, _, _ = modulator.oregon_nibbles(np.random.default_rng(12))
            values[8:12] = [tenths % 10, tenths // 10 % 10, tenths // 100, sign]
            total = sum(values[:15]) & 0xFF
            values[15:] = [total & 0xF, total >> 4]
            bits = list(ism_weather.OREGON_SYNC) + [(value >> shift) & 1 for value in values for shift in range(4)]
            return [each.fields["temperature_C"] for each in ism_weather.read_oregon_v3(rows(bits))]

        for tenths, sign, expected in ((84, 0x0, [8.4]), (84, 0x8, [-8.4]), (700, 0x0, [70.0]), (701, 0x0, []),
                                       (500, 0x8, [-50.0]), (501, 0x8, []),
                                       # The nibble's other bits are hundreds of degrees, never a sign.
                                       (84, 0x1, []), (84, 0x4, []), (84, 0x9, []), (84, 0xF, [])):
            with self.subTest(tenths=tenths, sign=sign):
                self.assertEqual(read(tenths, sign), expected)

    def test_wireless_mbus_refuses_a_wrong_block_crc(self):
        sent, chips = modulator.wmbus_t1(np.random.default_rng(13))
        self.assertEqual(len(ism_meters.read_t1(rows(list(chips)))), 1)
        self.assertEqual(len(ism_meters.read_t1(rows([1 - chip for chip in chips]))), 1)    # either polarity
        data = bytearray(modulator.with_crcs(sent.data))
        data[3] ^= 0x01         # within the first block, its CRC unchanged
        sync = [int(chip) for chip in "0000111101"]
        start = next(index for index in range(len(chips)) if list(chips[index:index + 10]) == sync) + 10
        bad = list(chips[:start])
        for byte in data:
            bad += [int(chip) for chip in modulator.THREE_OF_SIX[byte >> 4] + modulator.THREE_OF_SIX[byte & 0xF]]
        self.assertEqual(ism_meters.read_t1(rows(bad)), [])

    def test_wireless_mbus_names_its_manufacturer(self):
        self.assertEqual(ism_meters.manufacturer(int.from_bytes(modulator.manufacturer_field("QQQ"), "little")), "QQQ")

    def test_wireless_mbus_reads_each_header_in_each_mode(self):
        readers = {"T1": (modulator.wmbus_t1, ism_meters.read_t1), "C1": (modulator.wmbus_c1, ism_meters.read_c1),
                   "S1": (modulator.wmbus_s1, ism_meters.read_s1)}
        for mode, (writer, reader) in readers.items():
            for header in (modulator.SHORT, modulator.LONG, modulator.ENCRYPTED):
                for seed in range(3):
                    with self.subTest(mode=mode, header=header, seed=seed):
                        sent, chips = writer(np.random.default_rng(seed), header)
                        for polarity in (list(chips), [1 - chip for chip in chips]):
                            found = reader(rows(polarity))
                            self.assertEqual(len(found), 1)
                            self.assertEqual((found[0].id, found[0].data), (sent.id, sent.data))
                            self.assertEqual(found[0].fields, sent.values)

    def test_an_encrypted_meter_s_reading_keeps_its_headers_alone(self):
        # As KeeLoq's hopping code: the encrypted content is never kept, so no journal or client gets it.
        for writer, reader in ((modulator.wmbus_t1, ism_meters.read_t1), (modulator.wmbus_c1, ism_meters.read_c1),
                               (modulator.wmbus_s1, ism_meters.read_s1)):
            for seed in range(4):
                with self.subTest(reader=reader.__name__, seed=seed):
                    sent, chips = writer(np.random.default_rng(seed), modulator.ENCRYPTED)
                    [found] = reader(rows(list(chips)))
                    # The length, the link layer's nine bytes and the short header's five: no content.
                    self.assertEqual(len(found.data), 15)
                    self.assertEqual(found.data, sent.data)
                    self.assertTrue(found.fields["encrypted"])
                    # No value of its content either, since the data records are read (pull request 7b).
                    self.assertEqual(set(found.fields), {"manufacturer", "version", "device", "mode", "access_number",
                                                         "status", "security", "encrypted"})
                    self.assertTrue(all(isinstance(value, (str, int, bool)) for value in found.fields.values()))
        # A frame whose transport layer OMS does not list keeps its link layer alone; one in the clear, all of it.
        link = bytes([0x20, 0x44]) + modulator.manufacturer_field("QQQ") + bytes([0x78, 0x56, 0x34, 0x12, 1, 7])
        self.assertEqual(ism_meters.kept(link + bytes([0x79, 1, 2, 3])), link + bytes([0x79]))
        self.assertEqual(ism_meters.kept(link + bytes([0x7A, 1, 0, 0x10, 0x05, 9, 9])), link + bytes([0x7A, 1, 0, 0x10,
                                                                                                        0x05]))
        clear = link + bytes([0x7A, 1, 0, 0, 0, 9, 9])
        self.assertEqual(ism_meters.kept(clear), clear)

    def test_wireless_mbus_c1_and_s1_refuse_a_wrong_block_crc(self):
        # C1 in format A and in format B, whose first CRC covers the first two blocks (pull request 7b), and S1.
        c1_a = functools.partial(modulator.wmbus_c1, layout="A")
        c1_b = functools.partial(modulator.wmbus_c1, layout="B")
        for case, (writer, reader, sync) in {"C1 A": (c1_a, ism_meters.read_c1, list(ism_meters.C1_SYNC_A)),
                                             "C1 B": (c1_b, ism_meters.read_c1, list(ism_meters.C1_SYNC_B)),
                                             "S1": (modulator.wmbus_s1, ism_meters.read_s1,
                                                    list(ism_meters.S1_SYNC))}.items():
            with self.subTest(case=case):
                sent, chips = writer(np.random.default_rng(14), modulator.SHORT)
                self.assertEqual(len(reader(rows(list(chips)))), 1)
                start = next(index for index in range(len(chips))
                             if list(chips[index:index + len(sync)]) == sync) + len(sync)
                step = 1 if reader is ism_meters.read_c1 else 2     # S1: two chips a bit
                bad = list(chips)
                for chip in range(30 * step, 31 * step):      # a bit of the first block, its CRC unchanged
                    bad[start + chip] ^= 1
                self.assertEqual(reader(rows(bad)), [])

    def test_wireless_mbus_s_transport_layer(self):
        link = bytes([0x20, 0x44]) + modulator.manufacturer_field("QQQ") + bytes([0x78, 0x56, 0x34, 0x12, 1, 7])
        # A short header in the clear, after a short extended link layer (8Ch: CC, ACC).
        self.assertEqual(ism_meters.transport(link + bytes([0x8C, 0x20, 0x11, 0x7A, 0x11, 0x00, 0x00, 0x00])),
                         {"access_number": 0x11, "status": "00", "security": "none", "encrypted": False})
        # Security mode 7, and one that OMS does not name.
        self.assertEqual(ism_meters.transport(link + bytes([0x7A, 1, 0, 0x10, 0x07]))["security"],
                         "mode 7, advanced symmetric")
        self.assertEqual(ism_meters.transport(link + bytes([0x7A, 1, 0, 0x00, 0x03]))["security"], "mode 3")
        # A long header for the meter itself names no other meter.
        own = link + bytes([0x72, 0x78, 0x56, 0x34, 0x12]) + modulator.manufacturer_field("QQQ") + bytes(
            [1, 7, 9, 0, 0, 0])
        self.assertNotIn("meter", ism_meters.transport(own))
        # No header: nothing to encrypt; a CI-field that OMS does not list, or a header cut short: nothing said.
        self.assertEqual(ism_meters.transport(link + bytes([0x70, 0x01])), {"encrypted": False})
        self.assertEqual(ism_meters.transport(link + bytes([0x79, 0x01, 0x02])), {})
        self.assertEqual(ism_meters.transport(link + bytes([0x7A, 0x01])), {})
        self.assertEqual(ism_meters.transport(link), {})
        # The device types: OMS's names, a reserved code by its number.
        self.assertEqual((ism_meters.device(0x07), ism_meters.device(0x2B)), ("Water meter", "type 2Bh"))


class BitsTest(unittest.TestCase):
    """The checks ported from rtl_433's bit_util.c against the modulator's,
    computed bit after bit."""

    def test_crc4(self):
        rng = np.random.default_rng(21)
        for _ in range(50):
            data = bytes(rng.integers(0, 256, 4, dtype=np.uint8))
            self.assertEqual(ism_rtl433_bits.crc4(data, 0x3, 0), modulator.crc4_bits(bits_of(data), 0x3))

    def test_the_digests(self):
        rng = np.random.default_rng(22)
        for _ in range(50):
            data = bytes(rng.integers(0, 256, 5, dtype=np.uint8))
            self.assertEqual(ism_rtl433_bits.lfsr_digest8(data, 0x98, 0x3E),
                             modulator.digest8_bits(bits_of(data), 0x98, 0x3E))
            reflected = [(byte >> shift) & 1 for byte in reversed(data) for shift in range(8)]
            self.assertEqual(ism_rtl433_bits.lfsr_digest8_reflect(data, 0x31, 0xF4),
                             modulator.digest8_bits(reflected, 0x31, 0xF4, reflected=True))

    def test_digest16(self):
        rng = np.random.default_rng(23)
        for _ in range(50):
            data = bytes(rng.integers(0, 256, 15, dtype=np.uint8))
            self.assertEqual(ism_rtl433_bits.lfsr_digest16(data, 0x8810, 0x5412),
                             modulator.digest16_bits(bits_of(data), 0x8810, 0x5412))

    def test_parity(self):
        self.assertEqual(ism_rtl433_bits.parity_bytes(bytes([0x03, 0x80])), 1)
        self.assertEqual(ism_rtl433_bits.parity_bytes(bytes([0x03, 0x81])), 0)
        self.assertEqual([ism_rtl433_bits.parity8(byte) for byte in (0, 1, 0xFF, 0xFE)], [0, 1, 0, 1])


class WeatherRefusedTest(unittest.TestCase):
    """The ported weather protocols refuse a frame whose check, layout or
    values are wrong."""

    @staticmethod
    def sent(writer, seed=31):
        return writer(np.random.default_rng(seed))[0]

    def test_rubicson_needs_its_crc_and_three_repeats(self):
        bits = bits_of(self.sent(modulator.rubicson).data, 36)
        self.assertEqual(len(ism_rtl433_rubicson.read_rubicson(rows(bits, 3))), 1)
        self.assertEqual(ism_rtl433_rubicson.read_rubicson(rows(bits, 2)), [])
        bits[20] ^= 1
        self.assertEqual(ism_rtl433_rubicson.read_rubicson(rows(bits, 3)), [])

    def test_rubicson_and_nexus_each_take_their_own_frames_alone(self):
        rubicson = bits_of(self.sent(modulator.rubicson).data, 36)
        self.assertEqual(ism_rtl433_nexus.read_nexus(rows(rubicson, 3)), [])
        nexus = bits_of(bytes([0x2A, 0x05, 0x67, 0xF3, 0x20]), 36)
        self.assertEqual(len(ism_rtl433_nexus.read_nexus(rows(nexus, 3))), 1)
        self.assertEqual(ism_rtl433_rubicson.read_rubicson(rows(nexus, 3)), [])
        # Through the chain and all the plugin's protocols, each transmission is its own protocol's alone.
        for coding, name in ((modulator.OOK_PPM, "Nexus"), (modulator.RUBICSON, "Rubicson")):
            for seed in range(4):
                with self.subTest(coding=coding, seed=seed):
                    sent = modulator.transmission(coding, np.random.default_rng(seed), 12_500, 15.0)
                    frames, _ = decoded(scene_of([sent], rate_of(coding), seed), protocols=ism.PROTOCOLS)
                    self.assertEqual([frame.protocol.name for frame in frames], [name])

    def test_infactory_needs_its_crc_and_a_channel(self):
        data = bytearray(self.sent(modulator.infactory).data)
        self.assertEqual(len(ism_rtl433_infactory.read_infactory(rows(bits_of(data)))), 1)
        for index, flip in ((2, 0x10), (4, 0x03)):
            bad = bytearray(data)
            bad[index] ^= flip
            with self.subTest(byte=index):
                self.assertEqual(ism_rtl433_infactory.read_infactory(rows(bits_of(bad))), [])
        self.assertEqual(ism_rtl433_infactory.read_infactory(rows(bits_of(data, 39))), [])

    def test_tx141th_needs_its_digest_and_sane_values(self):
        data = bytearray(self.sent(modulator.tx141th).data)
        self.assertEqual(len(ism_rtl433_lacrosse_tx141x.read_tx141th(rows(bits_of(data)))), 1)
        bad = bytearray(data)
        bad[3] ^= 0x01
        self.assertEqual(ism_rtl433_lacrosse_tx141x.read_tx141th(rows(bits_of(bad))), [])
        # A humidity of 0 with its digest right is refused too.
        dry = bytearray(data[:3]) + bytes([0])
        dry.append(ism_rtl433_bits.lfsr_digest8_reflect(bytes(dry), 0x31, 0xF4))
        self.assertEqual(ism_rtl433_lacrosse_tx141x.read_tx141th(rows(bits_of(dry))), [])

    def test_tx141th_reads_one_row_by_the_file_s_repeat_rule(self):
        read = ism_rtl433_lacrosse_tx141x.read_tx141th
        good = bits_of(bytes.fromhex("5a129c373d"))
        # Four bits wrong that its digest passes: rtl_433 shows sensor 5a alone, never an "8a" at 119.2 C.
        ghost = bits_of(bytes.fromhex("8a169c373d"))
        self.assertEqual(ism_rtl433_bits.lfsr_digest8_reflect(bytes.fromhex("8a169c37"), 0x31, 0xF4), 0x3D)
        found = read(rows(good, 11) + rows(ghost))
        self.assertEqual([(each.id, each.fields["temperature_C"], each.fields["humidity"]) for each in found],
                         [("5a", 16.8, 55)])
        self.assertEqual([each.id for each in read(rows(ghost) + rows(good, 11))], ["5a"])
        # A weak transmission: rows lost, or broken each its own way, their digest wrong.

        def broken(count):
            return [row for index in range(count) for row in rows([bit ^ (place == 3 * index + 1)
                                                                 for place, bit in enumerate(good)])]

        for name, transmission, count in (("7 of 12 right", broken(5) + rows(good, 7), 1),
                                          ("5 of 6 right", broken(1) + rows(good, 5), 1),
                                          ("4 of 12 right", rows(good, 4) + broken(8), 0),
                                          ("3 of 5 right", broken(2) + rows(good, 3), 1),
                                          ("2 of 5 right", rows(good, 2) + broken(3), 0),
                                          ("1 of 4 right", broken(3) + rows(good), 1),
                                          ("1 of 1 right", rows(good), 1),
                                          ("1 of 5 right", broken(4) + rows(good), 0)):
            with self.subTest(name):
                self.assertEqual(len(read(transmission)), count)
        # A broken row repeated is the row read, as in rtl_433: its digest refuses the transmission.
        self.assertEqual(read(rows(broken(1)[0].bits, 3) + rows(good)), [])
        # Rows of 41 bits: up to 12 rows, as rtl_433 refuses more to tell a GT-WT03 apart.
        self.assertEqual(len(read(rows(good + [0], 12))), 1)
        self.assertEqual(read(rows(good + [0], 13)), [])
        # The first row repeated is another of the file's sensors' (32 bits): no TX141TH-Bv2.
        self.assertEqual(read(rows(good[:32], 5) + rows(good, 5)), [])

    def test_wh2_needs_its_preamble_crc_and_type(self):
        data = self.sent(modulator.wh2).data
        good = [1] * 8 + bits_of(data)
        self.assertEqual(len(ism_rtl433_fineoffset.read_wh2(rows(good))), 1)
        self.assertEqual(ism_rtl433_fineoffset.read_wh2(rows([0] + good[1:])), [])
        bad = good.copy()
        bad[30] ^= 1
        self.assertEqual(ism_rtl433_fineoffset.read_wh2(rows(bad)), [])
        other = bytearray(data[:4])
        other[0] = 0x50 | other[0] & 0x0F        # another type, its CRC right
        other.append(pulses.crc8(bytes(other), 0x31, 0))
        self.assertEqual(ism_rtl433_fineoffset.read_wh2(rows([1] * 8 + bits_of(other))), [])

    def test_f007th_needs_its_preamble_and_digest(self):
        data = self.sent(modulator.f007th).data
        preamble = [0] * 12 + [0, 0, 0, 1]
        self.assertEqual(len(ism_rtl433_ambient_weather.read_f007th(rows(preamble + bits_of(data)))), 1)
        inverted = bits_of(bytes([0xFD]))      # the preamble as rtl_433 also finds it: 0xFD, then the frame's 0x45
        self.assertEqual(len(ism_rtl433_ambient_weather.read_f007th(rows(inverted + bits_of(data)))), 1)
        bad = preamble + bits_of(data)
        bad[30] ^= 1
        self.assertEqual(ism_rtl433_ambient_weather.read_f007th(rows(bad)), [])
        self.assertEqual(ism_rtl433_ambient_weather.read_f007th(rows([1] * 16 + bits_of(data))), [])

    def test_acurite_needs_its_sum_parity_type_and_channel(self):
        data = self.sent(modulator.acurite_tower).data
        self.assertEqual(len(ism_rtl433_acurite.read_tower(rows(bits_of(data)))), 1)

        def resummed(changed):
            changed = bytearray(changed[:6])
            return bytes(changed) + bytes([sum(changed) & 0xFF])

        wrong_sum = bytearray(data)
        wrong_sum[6] ^= 0x01
        parity = bytearray(data)
        parity[3] ^= 0x80                       # the humidity's parity bit
        kind = bytearray(data)
        kind[2] = kind[2] & 0xC0 ^ 0x81         # message type 0x01, parity kept even
        channel = bytearray(data)
        channel[0] = 0x40 | channel[0] & 0x3F   # 01, no channel
        for name, bad in (("sum", wrong_sum), ("parity", resummed(parity)), ("type", resummed(kind)),
                          ("channel", resummed(channel))):
            with self.subTest(name):
                self.assertEqual(ism_rtl433_acurite.read_tower(rows(bits_of(bad))), [])


class FskWeatherRefusedTest(unittest.TestCase):
    """Pull request 3c's protocols refuse a frame whose check, layout or
    values are wrong, and read their frames whichever tone stands for a 1
    where their files do not say."""

    @staticmethod
    def sent(writer, seed=41):
        return writer(np.random.default_rng(seed))

    def test_wh1080_needs_its_crc_and_type_both_ways(self):
        sent, runs = self.sent(modulator.wh1080)
        data = sent.data
        good = bits_of(data)
        self.assertEqual(len(ism_rtl433_fineoffset_wh1080.read_ook(rows(good))), 1)
        # rtl_433 also takes a row whose first bit was lost.
        self.assertEqual(len(ism_rtl433_fineoffset_wh1080.read_ook(rows(good[1:]))), 1)
        bad = good.copy()
        bad[40] ^= 1
        self.assertEqual(ism_rtl433_fineoffset_wh1080.read_ook(rows(bad)), [])
        other = bytearray(data[:10])
        other[1] = 0xB0 | other[1] & 0x0F        # another type, its CRC right
        other.append(pulses.crc8(bytes(other), 0x31, 0xFF))
        self.assertEqual(ism_rtl433_fineoffset_wh1080.read_ook(rows(bits_of(other))), [])
        fsk_sent, fsk_bits = self.sent(modulator.wh1080_fsk)
        # A byte after the CRC, as rtl_433 needs 88 bits after the sync word.
        self.assertEqual(len(fsk_bits), 40 + 88)
        for bits in (list(fsk_bits), [1 - bit for bit in fsk_bits]):
            self.assertEqual(len(ism_rtl433_fineoffset_wh1080.read_fsk(rows(bits))), 1)
        broken = list(fsk_bits)
        broken[60] ^= 1
        self.assertEqual(ism_rtl433_fineoffset_wh1080.read_fsk(rows(broken)), [])

    def test_lacrosse_needs_its_crc_both_ways(self):
        _, bits = self.sent(lambda rng: modulator.lacrosse_it(rng, "LaCrosse TX29-IT"))
        for each in (list(bits), [1 - bit for bit in bits]):
            self.assertEqual(len(ism_rtl433_lacrosse_tx35.read_tx29(rows(each))), 1)
        bad = list(bits)
        bad[-12] ^= 1
        self.assertEqual(ism_rtl433_lacrosse_tx35.read_tx29(rows(bad)), [])

    def test_bresser_5in1_needs_its_inverted_copy(self):
        sent, bits = self.sent(modulator.bresser_5in1)
        for each in (list(bits), [1 - bit for bit in bits]):
            self.assertEqual(len(ism_rtl433_bresser.read_5in1(rows(each))), 1)
        # Its frame ends two bits short of 26 bytes, as the sensors' do.
        self.assertEqual(len(ism_rtl433_bresser.read_5in1(rows(list(bits)[:-2]))), 1)
        # rtl_433 checks the inverted copy alone, never the count of set bits.
        for index in (0, 7, 20, 25):
            bad = bytearray(sent.data)
            bad[index] ^= 0x01                  # no longer the inverse of its partner
            with self.subTest(byte=index):
                frame = bits_of(bytes([0xAA] * 5 + [0x2D, 0xD4]) + bytes(bad))
                self.assertEqual(ism_rtl433_bresser.read_5in1(rows(frame)), [])

    def test_bresser_6in1_needs_its_digest_and_sum(self):
        sent, bits = self.sent(modulator.bresser_6in1)
        for each in (list(bits), [1 - bit for bit in bits]):
            self.assertEqual(len(ism_rtl433_bresser.read_6in1(rows(each))), 1)
        digest = bytearray(sent.data)
        digest[8] ^= 0x01
        total = bytearray(sent.data)
        total[17] ^= 0x01
        total[0:2] = ism_rtl433_bits.lfsr_digest16(bytes(total[2:17]), 0x8810, 0x5412).to_bytes(2, "big")
        for name, bad in (("digest", digest), ("sum", total)):
            with self.subTest(name):
                frame = bits_of(bytes([0xAA, 0xAA, 0xAA, 0x2D, 0xD4]) + bytes(bad))
                self.assertEqual(ism_rtl433_bresser.read_6in1(rows(frame)), [])

    def test_bresser_6in1_gives_no_temperature_beside_the_rain(self):
        for seed in range(12):
            sent, bits = modulator.bresser_6in1(np.random.default_rng(seed))
            reading = ism_rtl433_bresser.read_6in1(rows(list(bits)))[0]
            with self.subTest(seed=seed):
                if "rain_mm" in sent.values:
                    self.assertNotIn("temperature_C", reading.fields)
                    self.assertNotIn("humidity", reading.fields)
                else:
                    self.assertIn("temperature_C", reading.fields)

    def test_bresser_reads_rows_of_the_files_lengths(self):
        # The 5-in-1's rows of 248 to 440 bits, the preamble's bytes before the sync word's three left out or
        # added; the 6-in-1's up to 440 (160 at least, which its sync word and frame always reach).
        five = list(self.sent(modulator.bresser_5in1)[1])
        six = list(self.sent(modulator.bresser_6in1)[1])
        self.assertEqual(len(five), 264)
        for reader, bits, count in ((ism_rtl433_bresser.read_5in1, five[:-1], 1),
                                    (ism_rtl433_bresser.read_5in1, five[16:], 1),
                                    (ism_rtl433_bresser.read_5in1, five[16:-1], 0),
                                    (ism_rtl433_bresser.read_5in1, [1, 0] * 88 + five, 1),
                                    (ism_rtl433_bresser.read_5in1, [0] + [1, 0] * 88 + five, 0),
                                    (ism_rtl433_bresser.read_6in1, [1, 0] * 128 + six, 1),
                                    (ism_rtl433_bresser.read_6in1, [0] + [1, 0] * 128 + six, 0)):
            with self.subTest(reader=reader.__name__, bits=len(bits)):
                self.assertEqual(len(reader(rows(bits))), count)


class TyresRefusedTest(unittest.TestCase):
    """Pull request 6's tyres read their frames whichever tone stands for
    a 1, and refuse one whose check fails for a bit changed."""

    # Each tyre's reader, writer, the first chip of its frame and whether its bits are differential.
    TYRES = (
        (ism_rtl433_tpms_renault.read_renault, modulator.renault, 32, False),
        (ism_rtl433_tpms_citroen.read_citroen, modulator.citroen, 32, False),
        (ism_rtl433_tpms_ford.read_ford, modulator.ford, 32, False),
        (ism_rtl433_tpms_toyota.read_toyota, modulator.toyota, 14, True),
        (ism_rtl433_tpms_pmv107j.read_pmv107j, modulator.pmv107j, 7, True),
        (ism_rtl433_tpms_hyundai_vdo.read_hyundai_vdo, modulator.hyundai_vdo, 32, False),
        (ism_rtl433_tpms_kia.read_kia, modulator.kia, 16, False),
        (ism_rtl433_tpms_nissan.read_nissan, modulator.nissan, 36, False),
        (ism_rtl433_tpms_bmw.read_bmw, modulator.bmw, 16, False),
        (ism_rtl433_tpms_bmw.read_bmw, lambda rng: modulator.bmw(rng, alert=True), 16, False),
        (ism_rtl433_tpms_jeep.read_jeep, modulator.jeep, 32, False),
        (ism_rtl433_tpms_honda.read_honda, modulator.honda, 23, False),
    )

    def test_each_tyre_reads_its_frame_in_either_tone(self):
        for read, writer, _, _ in self.TYRES:
            for seed in range(6):
                sent, chips = writer(np.random.default_rng(seed))
                with self.subTest(writer=writer.__name__, seed=seed):
                    for each in (list(chips), [1 - chip for chip in chips]):
                        found = read(rows(each))
                        self.assertEqual([(reading.id, reading.data) for reading in found], [(sent.id, sent.data)])

    def test_each_tyre_refuses_a_bit_changed(self):
        for read, writer, first, differential in self.TYRES:
            sent, chips = writer(np.random.default_rng(23))
            for bit in (12, 20, 30):     # past Citroen's first byte, outside its check, within Nissan's 37 bits
                bad = list(chips)
                pair = first + 2 * bit
                if differential:
                    # The bit's change in its middle, and so every chip after it, the other way.
                    bad[pair + 1:] = [1 - chip for chip in bad[pair + 1:]]
                else:
                    bad[pair], bad[pair + 1] = bad[pair + 1], bad[pair]
                with self.subTest(writer=writer.__name__, bit=bit):
                    self.assertEqual(read(rows(bad)), [])

    def test_ford_refuses_flags_it_does_not_know(self):
        sent, _ = modulator.ford(np.random.default_rng(5))
        data = bytearray(sent.data)
        data[6] |= 0x10
        data[7] = sum(data[:7]) & 0xFF
        chips = modulator.VDO_PREAMBLE + modulator.manchester_chips(bits_of(bytes(data)), (1, 0))
        self.assertEqual(ism_rtl433_tpms_ford.read_ford(rows(chips)), [])
        self.assertEqual(len(ism_rtl433_tpms_ford.read_ford(rows(modulator.VDO_PREAMBLE + modulator.manchester_chips(
            bits_of(sent.data), (1, 0))))), 1)

    def test_toyota_refuses_a_pressure_unlike_its_inverted_copy(self):
        sent, _ = modulator.toyota(np.random.default_rng(5))
        data = bytearray(sent.data)
        data[7] ^= 0x01
        data[8] = modulator.crc8_bits(bytes(data[:8]), 0x07, 0x80)
        sync = [0, 1, 0, 1, 0, 1, 0, 1, 0, 0, 1, 1, 1, 1]
        frame = modulator.differential_chips(bits_of(bytes(data)), 1)
        self.assertEqual(ism_rtl433_tpms_toyota.read_toyota(rows(sync + frame + [1 - frame[-1]] * 3)), [])

    def test_honda_refuses_a_pressure_under_10_psi(self):
        sent, _ = modulator.honda(np.random.default_rng(5))
        for pressure, found in ((0, 1), (1, 0), (49, 0), (50, 1)):
            data = bytes([pressure]) + sent.data[1:7]
            data += bytes([modulator.crc8_bits(data, 0x07, 0x00)])
            chips = bits_of(bytes([0xDA, 0xE3, 0x54]), 23) + modulator.manchester_chips(bits_of(data), (0, 1))
            with self.subTest(pressure=pressure):
                self.assertEqual(len(ism_rtl433_tpms_honda.read_honda(rows(chips))), found)


class TyresAsRtl433Test(unittest.TestCase):
    """Frames that rtl_433's files read although the chips that the tyres'
    rows hold are not exactly the frame's: a stray chip before Renault's
    preamble, Hyundai-VDO's last chip missing, Kia's last pair broken."""

    @staticmethod
    def runs(chips, chip_s):
        pairs = [(level, len(list(run)) * chip_s) for level, run in itertools.groupby(chips)]
        return pulses.Runs(np.asarray([level for level, _ in pairs], np.int8),
                           np.asarray([seconds for _, seconds in pairs], np.float64))

    def test_renault_finds_its_preamble_after_stray_chips(self):
        protocol = ism_rtl433_tpms_renault.RENAULT
        for seed in range(4):
            sent, frame = modulator.renault(np.random.default_rng(seed))
            # The carrier, then chips that no Manchester pair explains, which ended a Manchester slicer's row;
            # after the frame, either tone held longer than a run that Nrz takes, which takes the frame's last
            # chip when it has that tone.
            for before in ([1] * 10, [1] * 10 + [0, 0, 1, 1], [1] * 10 + [0, 0, 0, 1, 1, 1]):
                for after in ([1] * 10, [0] * 10):
                    chips = before + list(frame) + after
                    with self.subTest(seed=seed, before=before, after=after[0]):
                        found = protocol.read(protocol.slicer.rows(self.runs(chips, 52e-6)))
                        self.assertEqual([(reading.id, reading.data) for reading in found], [(sent.id, sent.data)])

    def test_hyundai_vdo_reads_a_frame_without_its_last_chip(self):
        read = ism_rtl433_tpms_hyundai_vdo.read_hyundai_vdo
        seen = set()
        for seed in range(12):
            sent, chips = modulator.hyundai_vdo(np.random.default_rng(seed))
            # The CRC's last bit, a 0, ends on a 0 in the tone where the preamble is aa aa aa a9: that chip
            # is read as rtl_433 reads it past the row's end; a 1 ends on a 1, and the frame is lost.
            last_bit = sent.data[-1] & 1
            seen.add(last_bit)
            with self.subTest(seed=seed):
                found = read(rows(list(chips[:-1])))
                expected = [] if last_bit else [(sent.id, sent.data)]
                self.assertEqual([(reading.id, reading.data) for reading in found], expected)
                self.assertEqual(read(rows(list(chips[:-2]))), [])
        self.assertEqual(seen, {0, 1})

    def test_kia_reads_a_frame_whose_last_pair_is_broken(self):
        read = ism_rtl433_tpms_kia.read_kia
        seen = set()
        for seed in range(12):
            sent, chips = modulator.kia(np.random.default_rng(seed))
            # The 69th bit, the CRC's fifth: the pair broken, it is read as a 0, which the CRC accepts or not.
            last_bit = sent.data[8] >> 3 & 1
            seen.add(last_bit)
            with self.subTest(seed=seed):
                for broken in ([0, 0], [1, 1]):
                    found = read(rows(list(chips[:-2]) + broken))
                    expected = [] if last_bit else [(sent.id, sent.data)]
                    self.assertEqual([(reading.id, reading.data) for reading in found], expected)
                self.assertEqual(read(rows(list(chips[:-1]))), [])
        self.assertEqual(seen, {0, 1})

    def test_kia_compares_the_crc_s_first_five_bits(self):
        # The file's code would refuse a frame whose CRC does not end in 000; the port follows its comment.
        for seed in range(12):
            sent, chips = modulator.kia(np.random.default_rng(seed))
            crc = pulses.crc8(sent.data[:8], 0x07, 0x76)
            with self.subTest(seed=seed, crc=crc):
                self.assertEqual(len(ism_rtl433_tpms_kia.read_kia(rows(list(chips)))), 1)
                if crc & 0x07:
                    break
        else:
            self.fail("no CRC that does not end in 000")


class SchraderRefusedTest(unittest.TestCase):
    """Schrader's sensors, sent by on-off keying: their rows' lengths and
    checks, in the bits that the slicers give."""

    def test_eg53ma4_needs_its_120_bits_and_sum(self):
        sent, _ = modulator.eg53ma4(np.random.default_rng(4))
        bits = [0] * 39 + [1] + bits_of(sent.data)
        found = ism_rtl433_tpms_schrader.read_eg53ma4(rows(bits))
        self.assertEqual([(reading.id, reading.data) for reading in found], [(sent.id, sent.data)])
        for bad in (bits[:-1], bits + [0], bits[:60] + [1 - bits[60]] + bits[61:]):
            with self.subTest(length=len(bad)):
                self.assertEqual(ism_rtl433_tpms_schrader.read_eg53ma4(rows(bad)), [])

    def test_eg53ma4_refuses_a_frame_of_zeros(self):
        self.assertEqual(ism_rtl433_tpms_schrader.read_eg53ma4(rows([0] * 39 + [1] + [0] * 80)), [])

    def test_smd3ma4_needs_its_preamble_length_and_check(self):
        for seed in range(4):
            sent, _ = modulator.smd3ma4(np.random.default_rng(seed))
            # The preamble, its last two chips the frame's first bit, a 1, then the other 37 bits.
            chips = (bits_of(bytes([0xF5, 0x55, 0x55, 0x55])) + [1, 1, 1, 0]
                     + modulator.manchester_chips(bits_of(sent.data, 38)[1:], (1, 0)))
            with self.subTest(seed=seed):
                found = ism_rtl433_tpms_schrader.read_smd3ma4(rows(chips))
                self.assertEqual([(reading.id, reading.data) for reading in found], [(sent.id, sent.data)])
                # A last chip of 0, which the gap after it takes, is read as one.
                last = chips[:-1] if chips[-1] == 0 else chips
                self.assertEqual(len(ism_rtl433_tpms_schrader.read_smd3ma4(rows(last))), 1)
        swapped = list(chips)
        swapped[60], swapped[61] = swapped[61], swapped[60]     # a bit's pair of chips, 13 bits into the frame
        for bad in (swapped, chips[21:], [1, 0, 1, 0, 1, 0] + chips, chips + [1, 0] * 5):
            with self.subTest(length=len(bad)):
                self.assertEqual(ism_rtl433_tpms_schrader.read_smd3ma4(rows(bad)), [])

    def test_smd3ma4_reads_the_rows_that_rtl_433_reads(self):
        # rtl_433's rows hold 4 zeros more after the last pulse, and its window, 94 to 120 chips excluded,
        # is 90 to 116 here: a preamble cut by 16 to 19 chips is read, as rtl_433 reads it, and so is a row
        # of 115 chips; one of 89 or 116 is not. Each row starts with a pulse, as on-off keying's do.
        sent, _ = modulator.smd3ma4(np.random.default_rng(2))
        chips = (bits_of(bytes([0xF5, 0x55, 0x55, 0x55])) + [1, 1, 1, 0]
                 + modulator.manchester_chips(bits_of(sent.data, 38)[1:], (1, 0)))
        for row in (chips[17:], chips[19:], [1, 0, 1, 0, 1] + chips):
            with self.subTest(length=len(row)):
                found = ism_rtl433_tpms_schrader.read_smd3ma4(rows(row))
                self.assertEqual([(reading.id, reading.data) for reading in found], [(sent.id, sent.data)])
        self.assertEqual(len(chips[19:]), 91)
        self.assertEqual(len(chips[21:]), 89)


class MBusRecordsTest(unittest.TestCase):
    """Pull request 7b's port of rtl_433's m_bus.c: the data records, format
    B and the layers, on records written here, byte by byte."""

    def test_each_coding(self):
        records = bytes.fromhex(
            "2f2f"                      # two idle fillers
            "0113fb"                    # 8 bits, signed: -5 litres
            "032bffffff"                # 24 bits: -1 W
            "0606010000000000"          # 48 bits: 1 kWh (10^3 Wh)
            "479300" "0200000000000000"  # 64 bits in storage 1, the VIF extended by a combinable VIFE: 2 litres
        )
        self.assertEqual(m_bus.records(records), {"volume_m3": -0.005, "power_w": -1, "energy_kwh": 1,
                                                  "volume_storage_1_m3": 0.002})
        # A float, 12.6 W rounded as rtl_433 rounds it, then BCD of 12 digits, the lowest first.
        self.assertEqual(m_bus.records(bytes.fromhex("052b9a994941" "0e13563412907856")),
                         {"power_w": 13, "volume_m3": 567890123.456})
        # A half rounded away from zero, as llround rounds it: 2.5 W and -2.5 W.
        for half, watts in ((2.5, 3), (-2.5, -3), (0.5, 1), (0.49999997, 0)):
            with self.subTest(half=half):
                self.assertEqual(m_bus.records(bytes([0x05, 0x2B]) + struct.pack("<f", half)), {"power_w": watts})

    def test_the_functions_and_storage_numbers(self):
        payload = bytes.fromhex("142b0a000000" "242b0b000000" "342b0c000000" "4413e8030000" "c40113d0070000"
                                "840a1301000000")
        self.assertEqual(m_bus.records(payload), {"max_power_w": 10, "min_power_w": 11, "error_power_w": 12,
                                                  "volume_storage_1_m3": 1.0, "volume_storage_3_m3": 2.0})
        # Storage numbers 8 to 19 are the previous months' volumes, as rtl_433 names them; 20, nothing.
        self.assertEqual(m_bus.records(bytes.fromhex("8404130a000000" "c40513e8030000")),
                         {"volume_month_1_m3": 0.01, "volume_month_4_m3": 1.0})
        # A tariff's and a subunit's registers, the first DIFE's bits 4 and 5 and its bit 6, beside the total
        # that they never replace, whatever their order, with a storage number, a month and a function.
        payload = bytes.fromhex("0413e8030000" "841013d0070000" "844013b80b0000" "84701301000000"
                                "c4111302000000" "84241303000000" "94202b04000000")
        expected = {"volume_m3": 1.0, "volume_tariff_1_m3": 2.0, "volume_subunit_1_m3": 3.0,
                    "volume_tariff_3_subunit_1_m3": 0.001, "volume_storage_3_tariff_1_m3": 0.002,
                    "volume_month_1_tariff_2_m3": 0.003, "max_power_tariff_2_w": 4}
        self.assertEqual(m_bus.records(payload), expected)
        self.assertEqual(m_bus.records(payload[6:] + payload[:6]), expected)
        # The humidity's and the time points' keys likewise.
        self.assertEqual(m_bus.records(bytes.fromhex("8210fb1a0102" "82406c3f3c")),
                         {"humidity_tariff_1_pct": 51.3, "date_subunit_1": "2025-12-31"})

    def test_the_primary_table_s_quantities(self):
        payload = bytes.fromhex(
            "021b0700"      # mass, 10^0 kg: 7 kg, which rtl_433 gives as an energy in J
            "024b0700"      # volume flow, 10^(3-9) m3/s: 7 ml/s, 0.007 l/s, which rtl_433 gives as 7 l/s
            "020e0700"      # energy, 10^6 J: 7 MJ
            "02330700"      # power, 10^3 J/h
            "02470700"      # volume flow, 10^0 m3/min
            "02530700"      # mass flow, 10^0 kg/h
            "023b0700"      # volume flow, 10^(3-6) m3/h
            "0262f9ff"      # temperature difference, 10^-1 K: -0.7 K
            "0266c800"      # external temperature, 10^-1 degrees: 20.0
            "026b0200"      # pressure, 10^0 bar
            "02220300"      # on time in hours
            "02270400"      # operating time in days
            "026e0900"      # heat cost allocator's units
            "027c0100"      # a VIF in plain text, which says nothing
            "02700100"      # an averaging duration, which says nothing
        )
        self.assertEqual(m_bus.records(payload), {
            "mass_kg": 7, "volume_flow_l_s": 0.007, "energy_mj": 7, "power_j_h": 7000, "volume_flow_m3_min": 7,
            "mass_flow_kg_h": 7, "volume_flow_m3_h": 0.007, "temperature_difference_k": -0.7,
            "external_temperature_c": 20.0, "pressure_bar": 2, "on_time_h": 3, "operating_time_d": 4, "hca": 9})

    def test_the_time_points(self):
        # Type F's date and time, type I's with seconds, type G's date, and a start of a period (VIFE 39h).
        f = bytes([30, 14, 15 | 2 << 5, 7 | 3 << 4])         # 2026-07-15T14:30
        i = bytes([45, 30, 14, 15 | 2 << 5, 7 | 3 << 4, 0])
        g = bytes([31 | 1 << 5, 12 | 3 << 4])                  # 2025-12-31
        payload = (bytes([0x04, 0x6D]) + f + bytes([0x06, 0x6D]) + i + bytes([0x02, 0x6C]) + g
                   + bytes([0x44, 0xED, 0x39]) + f)
        self.assertEqual(m_bus.records(payload), {"date_time": "2026-07-15T14:30:45", "date": "2025-12-31",
                                                  "start_date_time_storage_1": "2026-07-15T14:30:00"})
        # The meter marks an invalid time; a month beyond 12 is an invalid date.
        self.assertEqual(m_bus.records(bytes([0x04, 0x6D, 0x80 | 30, 14, 15, 7]) + bytes([0x02, 0x6C, 1, 13])),
                         {"date_time": "invalid", "date": "invalid"})

    def test_the_extension_tables(self):
        payload = bytes.fromhex(
            "02fb1a0102"    # humidity, 0.1 %: 51.3 %
            "12fb1b2f00"    # its maximum over an hour, 1 %
            "01fd0c03"      # model version
            "01fd1b44"      # switch, open
            "01fd1b04"      # switch, closed
            "8640fd3a010000000000"     # counter 1 (the DIFE's unit bit), 32 bits of its 48
            "02ff2a0100"    # manufacturer's, which says nothing
        )
        self.assertEqual(m_bus.records(payload), {"humidity_pct": 51.3, "maximum_humidity_1h_pct": 47.0,
                                                  "model_version": 3, "switch": "closed", "counter_1": 1})
        # The counter's 32 bits signed, as the file's int gives them.
        self.assertEqual(m_bus.records(bytes.fromhex("06fd3a" "feffffff0000")), {"counter_0": -2})

    def test_variable_lengths_are_skipped_and_the_records_end_where_they_must(self):
        # ASCII of two characters, a BCD of two bytes, then a volume read.
        self.assertEqual(m_bus.records(bytes.fromhex("0d13026162" "0d13c21234" "0413e8030000")), {"volume_m3": 1.0})
        # A reserved length, a special function and a selection for readout end them, the volume after them unread.
        for ending in ("0d13fb", "0f0102", "081301"):
            with self.subTest(ending=ending):
                self.assertEqual(m_bus.records(bytes.fromhex("0213e803" + ending + "0443d0070000")),
                                 {"volume_m3": 1.0})
        # A record cut short at the payload's end.
        self.assertEqual(m_bus.records(bytes.fromhex("0213e803" "0443d007")), {"volume_m3": 1.0})
        # No data, and DIFEs or VIFEs that never end.
        self.assertEqual(m_bus.records(bytes.fromhex("0013" "0213e803")), {"volume_m3": 1.0})
        self.assertEqual(m_bus.records(bytes.fromhex("84848484")), {})
        self.assertEqual(m_bus.records(bytes.fromhex("0493939393")), {})
        # A tenth DIFE or VIFE ends them, as in the file; nine are read.
        for count, expected in ((9, {"volume_m3": 1.0}), (10, {})):
            with self.subTest(count=count):
                difes = bytes([0x84] + [0x80] * (count - 1) + [0x00, 0x13]) + bytes.fromhex("e8030000")
                vifes = bytes([0x04, 0x93] + [0x80] * (count - 1) + [0x00]) + bytes.fromhex("e8030000")
                self.assertEqual(m_bus.records(difes), expected)
                self.assertEqual(m_bus.records(vifes), expected)
        # A time point in a coding other than a date's or a date and time's gives nothing.
        self.assertEqual(m_bus.records(bytes.fromhex("036c010203" "0213e803")), {"volume_m3": 1.0})

    def test_format_b(self):
        link = bytes([0x44]) + modulator.manufacturer_field("QQQ") + bytes([0x78, 0x56, 0x34, 0x12, 1, 7])
        short = bytes([0x7A, 1, 0, 0, 0]) + bytes.fromhex("0413e8030000")
        long = bytes([0x7A, 1, 0, 0, 0]) + bytes.fromhex("0413e8030000") * 22      # past the second block
        for content in (short, long):
            with self.subTest(length=len(content)):
                frame = bytes([len(link) + len(content)]) + link + content
                sent = modulator.format_b(frame)
                self.assertEqual(len(sent), sent[0] + 1)
                self.assertEqual(m_bus.unblock_b(sent), sent[:1] + frame[1:])
                bad = bytearray(sent)
                bad[-3] ^= 1
                self.assertIsNone(m_bus.unblock_b(bytes(bad)))
                self.assertIsNone(m_bus.unblock_b(sent[:-1]))
        self.assertIsNone(m_bus.unblock_b(bytes([11]) + bytes(20)))
        self.assertIsNone(m_bus.unblock_b(b""))

    def test_the_link_layers_that_oms_leaves_out(self):
        link = bytes([0x20, 0x44]) + modulator.manufacturer_field("QQQ") + bytes([0x78, 0x56, 0x34, 0x12, 1, 7])
        clear = bytes([0x7A, 0x11, 0x00, 0x00, 0x00])
        # 8Dh, its session number's mode 0: the transport layer follows in the clear.
        session = bytes([0x8D, 0x20, 0x11]) + (0).to_bytes(4, "little") + bytes(2)
        self.assertEqual(ism_meters.transport(link + session + clear),
                         {"access_number": 0x11, "status": "00", "security": "none", "encrypted": False})
        # 8Fh, its mode 1: encrypted, its reading keeping the headers alone.
        session = bytes([0x8F, 0x20, 0x11]) + bytes(8) + (1 << 29).to_bytes(4, "little") + bytes(2)
        frame = link + session + clear + bytes(8)
        self.assertEqual(ism_meters.transport(frame), {"security": "link layer, mode 1", "encrypted": True})
        self.assertEqual(ism_meters.kept(frame), link + session)
        # 90h, skipped by its length for a message whole, its fragment ID 0, its MAC's flag and two bytes beside,
        # or a first fragment that no other follows; a layer cut short, or without its fragmentation control.
        for afl in (bytes([0x90, 2, 0, 0]), bytes([0x90, 4, 0, 0x04, 9, 9]), bytes([0x90, 2, 1, 0])):
            with self.subTest(afl=afl.hex()):
                self.assertEqual(ism_meters.transport(link + afl + clear)["encrypted"], False)
        self.assertEqual(ism_meters.transport(link + bytes([0x90, 5, 9])), {})
        self.assertEqual(ism_meters.transport(link + bytes([0x90, 1, 0]) + clear), {})
        self.assertEqual(ism_meters.transport(link + bytes([0x8D, 0x20, 0x11, 0])), {})

    def test_a_fragment_of_a_message_keeps_its_headers_alone(self):
        # EN 13757-7's fragmentation control field, little-endian: the fragment ID in bits 0 to 7, more fragments
        # in bit 14. A later fragment's content continues the first's, encrypted perhaps: never read as records,
        # even where it starts as a CI-field 78h and records would.
        link = bytes([0x44]) + modulator.manufacturer_field("QQQ") + bytes([0x78, 0x56, 0x34, 0x12, 1, 7])
        content = bytes([0x78]) + bytes.fromhex("04139a3c5107")
        for control, fragment in ((0x0002, 2), (0x4001, 1), (0x4003, 3), (0x4000, 0)):
            with self.subTest(control=hex(control)):
                afl = bytes([0x90, 2]) + control.to_bytes(2, "little")
                frame = bytes([len(link) + len(afl) + len(content)]) + link + afl + content
                self.assertEqual(ism_meters.transport(frame), {"fragment": fragment})
                self.assertEqual(ism_meters.kept(frame), frame[:-len(content)])
                [reading] = ism_meters.read_c1(rows(list(ism_meters.C1_SYNC_A) + bits_of(modulator.with_crcs(frame))))
                self.assertEqual(reading.fields, {"manufacturer": "QQQ", "version": 1, "device": "Water meter",
                                                  "mode": "C1", "fragment": fragment})
                self.assertEqual(reading.data, frame[:-len(content)])

    def test_knx_rf_s_frames_stay_out(self):
        # KNX-RF's frames carry FF 03 where a meter's M-field lies, as rtl_433's file tells them: none read, in any
        # mode or format, where the same frame with a meter's M-field is.
        knx = bytes([0x44, 0xFF, 0x03, 0x00, 0xFA, 0x12, 0x34, 0x56, 0x78, 0x05, 0x11, 0x01, 0x00, 0x01, 0xE1, 0x00,
                     0x80, 0x01])
        meter = knx[:1] + modulator.manufacturer_field("QQQ") + knx[3:]
        for body, count in ((knx, 0), (meter, 1)):
            frame = bytes([len(body)]) + body
            on_air = modulator.with_crcs(frame)
            t1 = [int(chip) for chip in "0000111101"]
            for byte in on_air:
                t1 += [int(chip) for chip in modulator.THREE_OF_SIX[byte >> 4] + modulator.THREE_OF_SIX[byte & 0xF]]
            s1 = list(ism_meters.S1_SYNC) + modulator.manchester_chips(bits_of(on_air), (1, 0)) + [0, 1] * 4
            c1_a = list(ism_meters.C1_SYNC_A) + bits_of(on_air)
            c1_b = list(ism_meters.C1_SYNC_B) + bits_of(modulator.format_b(frame))
            for case, reader, chips in (("T1", ism_meters.read_t1, [0, 1] * 20 + t1),
                                        ("S1", ism_meters.read_s1, s1), ("C1 A", ism_meters.read_c1, c1_a),
                                        ("C1 B", ism_meters.read_c1, c1_b)):
                with self.subTest(case=case, knx=count == 0):
                    self.assertEqual(len(reader(rows(chips))), count)

    def test_a_frame_without_a_header_and_qundis_s_walk_by(self):
        link = bytes([0x44]) + modulator.manufacturer_field("QQQ") + bytes([0x78, 0x56, 0x34, 0x12, 1, 6])
        plain = link + bytes([0x78]) + bytes.fromhex("0413e8030000")
        [reading] = ism_meters.read_c1(rows(list(ism_meters.C1_SYNC_A) + bits_of(modulator.with_crcs(
            bytes([len(plain)]) + plain))))
        self.assertEqual((reading.fields["encrypted"], reading.fields["volume_m3"]), (False, 1.0))
        # Walk-by: 78h, DIF 0Dh, VIF FFh, VIFE 5Fh, 53 bytes: status, a byte, the access number, the configuration
        # field, then its places, a warm water meter's total and due date's.
        walk = bytearray(54)
        walk[0], walk[2], walk[3], walk[4] = 0x00, 0x2A, 0x00, 0x00
        walk[12:16] = _bcd_le(123456)                       # the block's 17th byte: the total, 0.001 m3
        walk[16:18] = bytes([31 | 1 << 5, 12 | 3 << 4])    # the due date
        walk[18:22] = _bcd_le(100000)
        walk[22:24] = bytes([30 | 1 << 5, 6 | 3 << 4])
        walk[24:28] = _bcd_le(90000)
        block = bytes([0x78, 0x0D, 0xFF, 0x5F, 0x35]) + bytes(walk[:53]) + bytes.fromhex("046d") + bytes(
            [30, 14, 15 | 2 << 5, 7 | 3 << 4])
        frame = bytes([len(link) + len(block)]) + link + block
        layer, content, ci = ism_meters._transport(frame)
        self.assertEqual(layer, {"access_number": 0x2A, "status": "00", "security": "none", "encrypted": False})
        self.assertEqual(m_bus.values(frame, ci, content), {
            "volume_m3": 123.456, "date_storage_1": "2025-12-31", "volume_storage_1_m3": 100.0,
            "date_storage_17": "2025-06-30", "volume_month_10_m3": 90.0, "date_time": "2026-07-15T14:30:00"})

    def test_the_values_of_a_header_that_carries_none(self):
        # A short header in the clear whose CI-field rtl_433 reads no records after: the header alone.
        link = bytes([0x44]) + modulator.manufacturer_field("QQQ") + bytes([0x78, 0x56, 0x34, 0x12, 1, 7])
        frame = link + bytes([0x67, 1, 0, 0, 0]) + bytes.fromhex("0413e8030000")
        [reading] = ism_meters.read_c1(rows(list(ism_meters.C1_SYNC_A) + bits_of(modulator.with_crcs(
            bytes([len(frame)]) + frame))))
        self.assertNotIn("volume_m3", reading.fields)


def _bcd_le(value):
    """Eight BCD digits, the lowest first."""
    digits = f"{value:08d}"
    return bytes(int(digits[index:index + 2], 16) for index in (6, 4, 2, 0))


if __name__ == "__main__":
    unittest.main()
