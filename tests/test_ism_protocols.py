"""Tests for the ISM sensors' protocols (radiolack/plugins/ism_remotes.py,
ism_weather.py, ism_meters.py and the ism_rtl433_*.py ports): each
decoded through the chain from the test modulator's fictitious sensors
(tests/ism_modulator.py), its identifier and fields those that the
modulator drew, the weather sensors' among all the plugin's protocols,
and the frames that their checks or repeat rule refuse."""

import unittest

import numpy as np

from radiolack.plugins import (ism, ism_meters, ism_remotes, ism_rtl433_acurite, ism_rtl433_ambient_weather,
                               ism_rtl433_bits, ism_rtl433_fineoffset, ism_rtl433_infactory,
                               ism_rtl433_lacrosse_tx141x, ism_rtl433_nexus, ism_rtl433_rubicson,
                               ism_rtl433_tpms_renault, ism_weather, pulses)
from tests import ism_modulator as modulator
from tests.test_pulses import PROTOCOLS, decoded, rate_of, scene_of

def readings(coding, seeds=range(4), level_db=15.0, protocols=PROTOCOLS):
    """Each seed's transmission and the readings decoded from it."""
    for seed in seeds:
        rng = np.random.default_rng(seed)
        sent = modulator.transmission(coding, rng, round(0.05 * rate_of(coding)), level_db)
        frames, _ = decoded(scene_of([sent], rate_of(coding), seed), protocols=protocols)
        yield sent, [frame.reading for frame in frames]


def rows(bits, count=1, gap=0.01):
    return [pulses.Row(np.asarray(bits, np.uint8), index * gap) for index in range(count)]


def bits_of(data, count=None):
    return modulator.bits_of(data, count)


class DecodedTest(unittest.TestCase):
    def check(self, coding, model, protocols=PROTOCOLS):
        for sent, found in readings(coding, protocols=protocols):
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
        self.check(modulator.OOK_PWM, "EV1527")

    def test_nexus(self):
        self.check(modulator.OOK_PPM, "Nexus-TH")      # the modulator's probes send a humidity

    def test_oregon_v3(self):
        self.check(modulator.OOK_MANCHESTER, "Oregon-THGR810")

    def test_renault(self):
        self.check(modulator.FSK_MANCHESTER, "Renault")

    def test_wireless_mbus_t1(self):
        self.check(modulator.FSK_T1, "Wireless-MBus")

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

    def test_each_protocol_names_its_source(self):
        for protocol in PROTOCOLS + ism.PROTOCOLS:
            with self.subTest(protocol=protocol.name):
                self.assertTrue(protocol.source)


class RefusedTest(unittest.TestCase):
    """Rows that a protocol must refuse, its check or repeat rule broken."""

    def test_ev1527_needs_three_identical_rows(self):
        code = [1, 0, 1, 1] * 5 + [0, 1, 1, 0]
        self.assertEqual(len(ism_remotes.read_ev1527(rows(code, 3))), 1)
        self.assertEqual(ism_remotes.read_ev1527(rows(code, 2)), [])
        self.assertEqual(ism_remotes.read_ev1527(rows(code, 2) + rows(code[:-1] + [1], 1)), [])
        self.assertEqual(ism_remotes.read_ev1527(rows([0] * 20 + [0, 1, 1, 0], 3)), [])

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

    def test_renault_refuses_a_wrong_crc(self):
        sent, _ = modulator.renault(np.random.default_rng(12))
        good = list(ism_rtl433_tpms_renault.RENAULT_PREAMBLE) + bits_of(sent.data)
        self.assertEqual(len(ism_rtl433_tpms_renault.read_renault(rows(good))), 1)
        bad = good.copy()
        bad[20] ^= 1
        self.assertEqual(ism_rtl433_tpms_renault.read_renault(rows(bad)), [])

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


if __name__ == "__main__":
    unittest.main()
