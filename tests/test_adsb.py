"""ADS-B's plugin (radiolack.plugins.adsb), on the test modulator's messages
and frames (tests/mode_s_modulator.py), written apart from it: the
longitude zones, the altitudes, the call signs, CPR's positions, the
velocities, and the aircraft that a sky of fictitious flights shows."""

from __future__ import annotations

import math
import unittest

import numpy as np

from radiolack.plugins import adsb
from radiolack.plugins.core import Block, Reservation
from radiolack.plugins.mode_s import Frame
from tests import mode_s_modulator as modulator
from tests.mode_s_modulator import Flight, Traffic

CPR_DEG = 360 / 60 / (1 << 17)      # CPR's latitude step, about 5 m


def longitude_step(latitude: float) -> float:
    """CPR's longitude step at a latitude, the odd format's, the wider."""
    return 360 / max(modulator.longitude_zones(latitude) - 1, 1) / (1 << 17)


def message(data: bytes) -> int:
    return int.from_bytes(data, "big")


class ZonesTest(unittest.TestCase):
    def test_the_table_agrees_with_the_formula(self):
        latitudes = np.concatenate((np.linspace(-90, 90, 20_001), np.array(adsb.ZONE_EDGES) + 1e-7,
                                    np.array(adsb.ZONE_EDGES) - 1e-7, [0.0, 87.0, -87.0]))
        for latitude in latitudes:
            self.assertEqual(adsb.longitude_zones(float(latitude)), modulator.longitude_zones(float(latitude)),
                             latitude)

    def test_known_values(self):
        self.assertEqual([adsb.longitude_zones(latitude) for latitude in (0.0, 10.0, 52.0, 86.9, 87.5, -89.0)],
                         [59, 59, 36, 2, 1, 1])


class AltitudeTest(unittest.TestCase):
    def test_25_ft_steps(self):
        for altitude in range(-1000, 50_176, 25):
            self.assertEqual(adsb.altitude_ft(modulator.altitude_q(altitude)), altitude)

    def test_gillham_s_code(self):
        for altitude in range(-1200, 126_701, 100):
            self.assertEqual(adsb.altitude_ft(modulator.altitude_gillham(altitude)), altitude)

    def test_none(self):
        self.assertIsNone(adsb.altitude_ft(0))
        # 100 ft steps that Gillham's code never sends: C1 C2 C4 all clear.
        self.assertIsNone(adsb.altitude_ft(0b010000000001))


class CallsignTest(unittest.TestCase):
    def test_eight_characters_without_padding(self):
        for name in ("TEST1234", "AB 12", "Z9", "A"):
            self.assertEqual(adsb.callsign(message(modulator.identification(name))), name)

    def test_a_character_outside_the_code(self):
        word = message(modulator.identification("ABC")) & ~(0x3F << 42) | (27 << 42)     # 27: none
        self.assertIsNone(adsb.callsign(word))
        self.assertIsNone(adsb.callsign(message(modulator.identification(""))))


class CategoryTest(unittest.TestCase):
    def test_the_categories_of_sets_a_b_and_c(self):
        for (type_code, bits), kind in adsb.CATEGORIES.items():
            self.assertEqual(adsb.category(message(modulator.identification("TEST", bits, type_code))), kind)
        self.assertEqual(adsb.category(message(modulator.identification("TEST", 7, 4))), ("Rotorcraft", "rotorcraft"))
        self.assertEqual(adsb.category(message(modulator.identification("TEST", 2, 3))), ("Lighter than air", "balloon"))

    def test_no_information_and_the_reserved_categories(self):
        # Each set's 0, set B's 5, set C's 6 and 7, and set D, type code 1, whole.
        for type_code, bits in [(4, 0), (3, 0), (2, 0), (3, 5), (2, 6), (2, 7)] + [(1, bits) for bits in range(8)]:
            self.assertIsNone(adsb.category(message(modulator.identification("TEST", bits, type_code))))

    def test_an_identification_gives_the_call_sign_with_its_category(self):
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        aircraft = adsb._Aircraft(last_s=0.0)
        found = decoder._message(aircraft, message(modulator.identification("TEST7", 1, 3)), 0.0)
        self.assertEqual(found, {"callsign": "TEST7", "category": "Glider", "shape": "glider"})
        found = decoder._message(aircraft, message(modulator.identification("TEST7", 0, 4)), 0.0)
        self.assertEqual(found, {"callsign": "TEST7"})


class PositionTest(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(11)

    def test_an_even_and_an_odd_frame_place_an_aircraft_anywhere(self):
        for _ in range(2000):
            latitude, longitude = float(self.rng.uniform(-85, 85)), float(self.rng.uniform(-180, 180))
            even, odd = modulator.cpr(latitude, longitude, False), modulator.cpr(latitude, longitude, True)
            for odd_latest in (False, True):
                found = adsb.global_position(even, odd, odd_latest)
                if found is None:       # a zone's edge between them: the next pair places it
                    self.assertNotEqual(modulator.longitude_zones(latitude + CPR_DEG),
                                        modulator.longitude_zones(latitude - CPR_DEG))
                    continue
                self.assertAlmostEqual(found[0], latitude, delta=CPR_DEG)
                self.assertLess(abs((found[1] - longitude + 180) % 360 - 180), longitude_step(latitude))

    def test_one_frame_near_the_latest_position(self):
        for _ in range(2000):
            latitude, longitude = float(self.rng.uniform(-85, 85)), float(self.rng.uniform(-180, 180))
            odd = bool(self.rng.integers(2))
            reference = (latitude + float(self.rng.uniform(-1, 1)), longitude + float(self.rng.uniform(-1, 1)))
            found = adsb.local_position(modulator.cpr(latitude, longitude, odd), odd, reference)
            self.assertAlmostEqual(found[0], latitude, delta=CPR_DEG)
            self.assertLess(abs((found[1] - longitude + 180) % 360 - 180), longitude_step(latitude))

    def test_distance(self):
        self.assertAlmostEqual(adsb.distance_nm((0.0, 0.0), (1.0, 0.0)), 60.0, delta=0.1)
        self.assertAlmostEqual(adsb.distance_nm((10.0, 179.9), (10.0, -179.9)), 0.2 * 60 * math.cos(math.radians(10)),
                               delta=0.01)


class VelocityTest(unittest.TestCase):
    def test_over_the_ground(self):
        values = adsb._velocity(message(modulator.ground_velocity(-300, 400, -1280)))
        self.assertEqual(values, {"speed_kt": 500, "speed_type": "ground",
                                  "track_deg": round(math.degrees(math.atan2(-300, 400)) % 360, 1),
                                  "vertical_rate_ft_min": -1280})
        values = adsb._velocity(message(modulator.ground_velocity(1200, 0, 0, supersonic=True)))
        self.assertEqual((values["speed_kt"], values["track_deg"], values["vertical_rate_ft_min"]), (1200, 90.0, 0))

    def test_through_the_air(self):
        values = adsb._velocity(message(modulator.air_velocity(243.98, 375, 2304, true_airspeed=True)))
        self.assertEqual(values, {"heading_deg": round(round(243.98 * 1024 / 360) * 360 / 1024, 1), "speed_kt": 375,
                                  "speed_type": "true", "vertical_rate_ft_min": 2304})
        values = adsb._velocity(message(modulator.air_velocity(10.0, 1600, 0, supersonic=True)))
        self.assertEqual((values["speed_kt"], values["speed_type"]), (1600, "indicated"))

    def test_other_subtypes_tell_nothing(self):
        word = message(modulator.ground_velocity(10, 10, 0)) & ~(0x7 << 48) | (5 << 48)
        self.assertEqual(adsb._velocity(word), {})


FLIGHTS = (Flight(0x3C6DD5, "TEST101", 50.2, -30.4, 34_000, 320, -180, 0, level_db=25.0),
           Flight(0x4B1A2C, "TEST202", 49.6, -29.2, 12_500, -150, 260, 1280, level_db=18.0),
           Flight(0x8D0011, "TEST303", 50.9, -28.1, 2_000, 0, 120, -640, level_db=30.0, df18=True,
                  category=(4, 7)))


def decode(frames: list[Frame], times: list[float], settings=None) -> dict:
    """The entities that a decoder gives for frames, each at its time."""
    decoder = adsb.AdsbDecoder(2_400_000.0, settings or {})
    entities: dict[str, dict] = {}
    for frame, time_s in zip(frames, times):
        for key, fields in decoder._read_frames([frame], time_s).items():
            entities.setdefault(key, {}).update(fields)
    return entities


class DecoderTest(unittest.TestCase):
    def sky(self, rate_hz: float, seconds: float = 12.0) -> tuple[dict, Traffic]:
        traffic = Traffic(FLIGHTS)
        scene = traffic.scene(rate_hz, seconds, seed=5)
        decoder = adsb.AdsbDecoder(rate_hz, {"correct": True, "rate": "2.4"})
        size = int(rate_hz / 30)
        entities: dict[str, dict] = {}
        for start in range(0, int(seconds * rate_hz) - size + 1, size):
            output = decoder.process(Block(scene.block(start, size), rate_hz, adsb.FREQUENCY_HZ,
                                           (start + size) / rate_hz))
            for key, fields in (output.entities if output else {}).items():
                entities.setdefault(key, {}).update(fields)
        return entities, traffic

    def test_a_sky_of_flights(self):
        for rate_hz in (2_400_000.0, 3_200_000.0):
            with self.subTest(rate_hz=rate_hz):
                entities, traffic = self.sky(rate_hz)
                self.assertEqual(set(entities), {f"{flight.address:06x}" for flight in FLIGHTS})
                for flight in FLIGHTS:
                    fields = entities[f"{flight.address:06x}"]
                    last = max(at for at, sent, data in traffic.frames(0.0, 12.0 - modulator.LONGEST_S)
                               if sent is flight and message(data[4:11]) >> 51 == 11)
                    latitude, longitude = flight.position(last)
                    self.assertEqual(fields["callsign"], flight.callsign)
                    self.assertEqual((fields["category"], fields["shape"]), adsb.CATEGORIES[flight.category])
                    self.assertEqual(fields["address"], f"{flight.address:06X}")
                    self.assertEqual(fields["altitude_ft"], flight.altitude(last))
                    self.assertAlmostEqual(fields["latitude"], latitude, delta=1e-4)
                    self.assertAlmostEqual(fields["longitude"], longitude, delta=2e-4)
                    self.assertEqual(fields["speed_kt"], round(math.hypot(flight.east_kt, flight.north_kt)))
                    self.assertEqual(fields["track_deg"],
                                     round(math.degrees(math.atan2(flight.east_kt, flight.north_kt)) % 360, 1))
                    self.assertEqual(fields["vertical_rate_ft_min"], flight.vertical_fpm)
                    # 12 s: 24 positions, 24 velocities, 3 identifications, 12 all-calls.
                    self.assertGreaterEqual(fields["frames"], 60)
                    self.assertAlmostEqual(fields["level_dbfs"],
                                           20 * math.log10(modulator.amplitude(flight.level_db)), delta=1.5)

    def frame(self, data: bytes) -> Frame:
        return Frame(0.0, data, amplitude=0.1)

    def test_df_18_other_addresses_and_others_frames(self):
        identification = modulator.identification("ABC")
        entities = decode([self.frame(modulator.extended_squitter(0x123456, identification, 18, 1)),
                           self.frame(modulator.extended_squitter(0x654321, identification, 18, 2)),
                           self.frame(modulator.extended_squitter(0x111111, identification, 18, 6))], [0.0] * 3)
        self.assertEqual(list(entities), ["~123456"])

    def test_an_address_heard_alone(self):
        entities = decode([self.frame(modulator.all_call_reply(0xABCDEF))], [0.0])
        self.assertEqual(entities, {"abcdef": {"address": "ABCDEF", "frames": 1, "level_dbfs": -20.0}})

    def test_a_pair_too_far_apart_places_nothing(self):
        address = 0x0F0F0F
        frames = [self.frame(modulator.extended_squitter(address, modulator.airborne_position(50, -30, 1000, odd)))
                  for odd in (False, True)]
        self.assertNotIn("latitude", decode(frames, [0.0, adsb.PAIR_S + 1])["0f0f0f"])
        self.assertIn("latitude", decode(frames, [0.0, adsb.PAIR_S])["0f0f0f"])

    def test_a_position_too_far_from_the_latest_is_left_out(self):
        address = 0x0F0F0F
        frames = [self.frame(modulator.extended_squitter(address, modulator.airborne_position(*where, 1000, odd)))
                  for where, odd in (((50, -30), False), ((50, -30), True), ((50.5, -30), False), ((50.5, -30), True),
                                     ((50.5, -30), False))]
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        placed = [decoder._read_frames([frame], time_s).get("0f0f0f", {}).get("latitude")
                  for frame, time_s in zip(frames, (0.0, 1.0, 2.0, 3.0, 4.0))]
        # 30 NM in a second: left out, then a new pair places it again.
        self.assertEqual([None if latitude is None else round(latitude, 3) for latitude in placed],
                         [None, 50.0, None, 50.5, 50.5])

    def test_an_aircraft_is_forgotten_after_a_minute(self):
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        decoder._read_frames([self.frame(modulator.all_call_reply(0xABCDEF))], 0.0)
        decoder._read_frames([self.frame(modulator.all_call_reply(0xABCDEF))], 30.0)
        self.assertEqual(decoder._read_frames([self.frame(modulator.all_call_reply(0xABCDEF))], 60.0)["abcdef"]["frames"], 3)
        decoder._read_frames([], 120.0)
        self.assertEqual(decoder._read_frames([self.frame(modulator.all_call_reply(0xABCDEF))], 121.0)["abcdef"]["frames"], 1)

    def test_nothing_in_noise(self):
        rng = np.random.default_rng(3)
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        for index in range(30):
            noise = (rng.standard_normal(80_000) + 1j * rng.standard_normal(80_000)).astype(np.complex64) * 0.02
            self.assertIsNone(decoder.process(Block(noise, 2_400_000.0, adsb.FREQUENCY_HZ, index / 30)))


class DeclarationTest(unittest.TestCase):
    def test_reserves_1090_mhz_at_the_rate_chosen(self):
        plugin = adsb.PLUGIN
        self.assertEqual(plugin.reserve(plugin.defaults()), Reservation(1.09e9, (2.4e6,), 2e6))
        self.assertEqual(plugin.reserve({**plugin.defaults(), "rate": "3.2"}), Reservation(1.09e9, (3.2e6, 2.4e6), 2e6))
        self.assertEqual(plugin.defaults(), {"correct": True, "rate": "2.4"})
        self.assertEqual((plugin.input, plugin.rates, plugin.entity_s), ("receiver", (2.4e6, 3.2e6), 60.0))
        self.assertTrue(plugin.describe()["reserves"])


if __name__ == "__main__":
    unittest.main()
