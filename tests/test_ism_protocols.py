"""Tests for the ISM sensors' protocols of the spike (radiolack/plugins/
ism_remotes.py, ism_weather.py, ism_rtl433_nexus.py,
ism_rtl433_tpms_renault.py and ism_meters.py): each decoded through the
chain from the test modulator's fictitious sensors (tests/ism_modulator.py),
its identifier and fields those that the modulator drew, and the frames
that their checks or repeat rule refuse."""

import unittest

import numpy as np

from radiolack.plugins import (ism_meters, ism_remotes, ism_rtl433_nexus, ism_rtl433_tpms_renault, ism_weather,
                               pulses)
from tests import ism_modulator as modulator
from tests.test_pulses import PROTOCOLS, decoded, rate_of, scene_of

def readings(coding, seeds=range(4), level_db=15.0):
    """Each seed's transmission and the readings decoded from it."""
    for seed in seeds:
        rng = np.random.default_rng(seed)
        sent = modulator.transmission(coding, rng, round(0.05 * rate_of(coding)), level_db)
        frames, _ = decoded(scene_of([sent], rate_of(coding), seed))
        yield sent, [frame.reading for frame in frames]


def rows(bits, count=1, gap=0.01):
    return [pulses.Row(np.asarray(bits, np.uint8), index * gap) for index in range(count)]


def bits_of(data, count=None):
    return modulator.bits_of(data, count)


class DecodedTest(unittest.TestCase):
    def check(self, coding, model):
        for sent, found in readings(coding):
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

    def test_each_protocol_names_its_source(self):
        for protocol in PROTOCOLS:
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


if __name__ == "__main__":
    unittest.main()
