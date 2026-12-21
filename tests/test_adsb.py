"""ADS-B's plugin (radiolack.plugins.adsb), on the test modulator's messages
and frames (tests/mode_s_modulator.py), written apart from it: the
longitude zones, the altitudes, the call signs, CPR's positions in the
air and on the ground, the surface movement, the velocities, the
aircraft that a sky of fictitious flights shows, on the ground too, its
frames kept with their times and written as AVR lines, and its local
outputs: Beast, AVR and BaseStation's SBS lines, each SBS transmission
type that it writes read back apart from the plugin."""

from __future__ import annotations

import math
import unittest

import numpy as np

from radiolack.plugins import adsb
from radiolack.plugins.core import Block, Reservation, Results
from radiolack.plugins.mode_s import Frame, syndrome
from radiolack.sky import Sky
from tests import mode_s_modulator as modulator
from tests.mode_s_modulator import Flight, Traffic

CPR_DEG = 360 / 60 / (1 << 17)      # CPR's latitude step, about 5 m
SURFACE_DEG = CPR_DEG / 4           # surface CPR's, about 1.3 m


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


class SurfaceTest(unittest.TestCase):
    """Surface CPR, ambiguous by 90 degrees of longitude and between the
    hemispheres, and the movement's table."""

    def setUp(self):
        self.rng = np.random.default_rng(13)

    def test_an_even_and_an_odd_frame_place_an_aircraft_near_a_reference(self):
        for _ in range(2000):
            latitude, longitude = float(self.rng.uniform(-85, 85)), float(self.rng.uniform(-180, 180))
            # Anywhere within 40 degrees: the ambiguity needs 45.
            reference = (max(-89.0, min(89.0, latitude + float(self.rng.uniform(-40, 40)))),
                         longitude + float(self.rng.uniform(-40, 40)))
            even = modulator.cpr(latitude, longitude, False, surface=True)
            odd = modulator.cpr(latitude, longitude, True, surface=True)
            for odd_latest in (False, True):
                found = adsb.surface_position(even, odd, odd_latest, reference)
                if found is None:       # a zone's edge between them: the next pair places it
                    self.assertNotEqual(modulator.longitude_zones(latitude + SURFACE_DEG),
                                        modulator.longitude_zones(latitude - SURFACE_DEG))
                    continue
                self.assertAlmostEqual(found[0], latitude, delta=SURFACE_DEG)
                self.assertLess(abs((found[1] - longitude + 180) % 360 - 180), longitude_step(latitude) / 4)

    def test_both_hemispheres_around_the_equator(self):
        for latitude in (-0.3, 0.3, -44.0, 44.0):
            even = modulator.cpr(latitude, 10.0, False, surface=True)
            odd = modulator.cpr(latitude, 10.0, True, surface=True)
            found = adsb.surface_position(even, odd, True, (latitude / 2, 12.0))
            self.assertAlmostEqual(found[0], latitude, delta=SURFACE_DEG)
            self.assertAlmostEqual(found[1], 10.0, delta=1e-4)

    def test_one_frame_near_the_latest_position(self):
        for _ in range(2000):
            latitude, longitude = float(self.rng.uniform(-85, 85)), float(self.rng.uniform(-180, 180))
            odd = bool(self.rng.integers(2))
            reference = (latitude + float(self.rng.uniform(-0.25, 0.25)),
                         longitude + float(self.rng.uniform(-0.25, 0.25)))
            found = adsb.local_position(modulator.cpr(latitude, longitude, odd, surface=True), odd, reference,
                                        adsb.SURFACE_SPAN)
            self.assertAlmostEqual(found[0], latitude, delta=SURFACE_DEG)
            self.assertLess(abs((found[1] - longitude + 180) % 360 - 180), longitude_step(latitude) / 4)

    def test_the_movement_s_table(self):
        # Every code read back as the modulator quantizes it, and the
        # bands' edges as DO-260B gives them.
        for code in range(1, 125):
            self.assertEqual(modulator.movement(adsb.movement_kt(code)), code, code)
        self.assertEqual([adsb.movement_kt(code) for code in (1, 2, 8, 9, 12, 13, 38, 39, 93, 94, 108, 109, 123, 124)],
                         [0.0, 0.125, 0.875, 1.0, 1.75, 2.0, 14.5, 15.0, 69.0, 70.0, 98.0, 100.0, 170.0, 175.0])
        self.assertEqual([modulator.movement(speed) for speed in (0.0, 0.1, 14.9, 99.9, 174.9, 175.0, 400.0)],
                         [1, 1, 38, 108, 123, 124, 124])
        for code in (0, 125, 126, 127):
            self.assertIsNone(adsb.movement_kt(code))

    def test_a_surface_frame_s_movement_and_track(self):
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        values = decoder._surface(adsb._Aircraft(0.0), message(modulator.surface_position(50, -30, False, 10.0, 90.0)),
                                  0.0)
        self.assertEqual({key: values[key] for key in ("on_ground", "speed_kt", "speed_type", "track_deg")},
                         {"on_ground": True, "speed_kt": 10.0, "speed_type": "ground", "track_deg": 90.0})
        # Stopped, the track not valid: no track.
        values = decoder._surface(adsb._Aircraft(0.0), message(modulator.surface_position(50, -30, False, 0.0)), 0.0)
        self.assertEqual((values["speed_kt"], "track_deg" in values), (0.0, False))
        # No movement: no speed.
        values = decoder._surface(adsb._Aircraft(0.0), message(modulator.surface_position(50, -30, False)), 0.0)
        self.assertNotIn("speed_kt", values)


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
        for key, fields in decoder._read_frames([frame], time_s)[0].items():
            entities.setdefault(key, {}).update(fields)
    return entities


def sky(rate_hz: float, seconds: float = 12.0, heard: list | None = None,
        flights=FLIGHTS) -> tuple[dict, Traffic, list[tuple[float, bytes]]]:
    """The entities that a sky of ``flights`` gives, its traffic, and
    the frames of its journal, with their times, block after block;
    each block's time is when its last sample ends, as the radio's.
    ``heard`` receives the frames that its outputs write, block after
    block."""
    traffic = Traffic(flights)
    scene = traffic.scene(rate_hz, seconds, seed=5)
    decoder = adsb.AdsbDecoder(rate_hz, {"correct": True, "rate": "2.4"})
    size = int(rate_hz / 30)
    entities: dict[str, dict] = {}
    frames: list[tuple[float, bytes]] = []
    for start in range(0, int(seconds * rate_hz) - size + 1, size):
        output = decoder.process(Block(scene.block(start, size), rate_hz, adsb.FREQUENCY_HZ,
                                       (start + size) / rate_hz))
        frames.extend((time_s, bytes.fromhex(line[1:-1])) for time_s, line in (output.journal if output else []))
        if heard is not None and output is not None:
            heard.append(output.frames)
        for key, fields in (output.entities if output else {}).items():
            entities.setdefault(key, {}).update(fields)
    return entities, traffic, frames


class DecoderTest(unittest.TestCase):
    sky = staticmethod(lambda *args, **options: sky(*args, **options))

    def test_a_sky_of_flights(self):
        for rate_hz in (2_400_000.0, 3_200_000.0):
            with self.subTest(rate_hz=rate_hz):
                entities, traffic, _ = self.sky(rate_hz)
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

    def test_a_sky_s_frames_with_their_times(self):
        for rate_hz in (2_400_000.0, 3_200_000.0):
            with self.subTest(rate_hz=rate_hz):
                _, traffic, frames = self.sky(rate_hz)
                sent = traffic.frames(0.0, 12.0 - modulator.LONGEST_S)
                # Every frame sent, each kept once, in time order, within
                # a tenth of a microsecond of its start: the finder places
                # a start to a tenth of a sample.
                self.assertEqual([data for _, data in frames], [data for _, _, data in sent])
                self.assertEqual(frames, sorted(frames, key=lambda frame: frame[0]))
                for (time_s, _), (at, _, _) in zip(frames, sent):
                    self.assertAlmostEqual(time_s, at, delta=1e-7)
                self.assertEqual({data[:1].hex() for _, data in frames}, {"8d", "90", "5d"})   # DF 17, 18 and 11

    def test_the_journal_holds_frames_that_the_table_leaves_out(self):
        # A TIS-B frame, a ground station's of others, alone in a block: no
        # entity, yet its line in the journal.
        tis_b = modulator.extended_squitter(0x111111, modulator.identification("ABC"), 18, 2)
        rate_hz = 2_400_000.0
        scene = modulator.Scene(rate_hz, [modulator.Sent(1000.0, tis_b, 25.0)], seed=1)
        decoder = adsb.AdsbDecoder(rate_hz, {})
        output = decoder.process(Block(scene.block(0, 24_000), rate_hz, adsb.FREQUENCY_HZ, 24_000 / rate_hz))
        self.assertIsNotNone(output)
        self.assertEqual(output.entities, {})
        [(time_s, line)] = output.journal
        self.assertEqual(line, adsb.avr_line(tis_b))
        self.assertAlmostEqual(time_s, 1000.0 / rate_hz, delta=1e-7)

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

    def test_a_decoder_made_again_keeps_the_aircraft_until_the_plugin_stops(self):
        # An even frame, then a decoder made again for new settings and a new rate, as the core makes it,
        # and the odd one: its frames counted on, and the pair places it.
        address = 0x0E0E0E
        even, odd = (self.frame(modulator.extended_squitter(address, modulator.airborne_position(50, -30, 1000, half)))
                     for half in (False, True))
        first = adsb.AdsbDecoder(2_400_000.0, {})
        self.assertEqual(first._read_frames([even], 0.0)[0]["0e0e0e"]["frames"], 1)
        carried = adsb.AdsbDecoder(2_000_000.0, {"correct": False, "rate": "2"})
        carried.carry(first)
        fields = carried._read_frames([odd], 1.0)[0]["0e0e0e"]
        self.assertEqual((fields["frames"], round(fields["latitude"], 3)), (2, 50.0))
        # A start begins without: the odd frame alone, nothing to pair it with.
        fields = adsb.AdsbDecoder(2_400_000.0, {})._read_frames([odd], 1.0)[0]["0e0e0e"]
        self.assertEqual(fields["frames"], 1)
        self.assertNotIn("latitude", fields)

    def test_a_position_too_far_from_the_latest_is_left_out(self):
        address = 0x0F0F0F
        frames = [self.frame(modulator.extended_squitter(address, modulator.airborne_position(*where, 1000, odd)))
                  for where, odd in (((50, -30), False), ((50, -30), True), ((50.5, -30), False), ((50.5, -30), True),
                                     ((50.5, -30), False))]
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        placed = [decoder._read_frames([frame], time_s)[0].get("0f0f0f", {}).get("latitude")
                  for frame, time_s in zip(frames, (0.0, 1.0, 2.0, 3.0, 4.0))]
        # 30 NM in a second: left out, then a new pair places it again.
        self.assertEqual([None if latitude is None else round(latitude, 3) for latitude in placed],
                         [None, 50.0, None, 50.5, 50.5])

    def test_a_stale_position_is_cleared(self):
        # Its positions stop at 20 s, its velocity and identification go on:
        # the position stays a minute, then the aircraft loses it alone.
        flight = Flight(0x347454, "TEST01", 40.0, -40.0, 30000, 400, 0)
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        results = Results(adsb.AIRCRAFT_S)
        cleared_at = []
        sent = Traffic([flight]).frames(0.0, 150.0)
        placed = [at for at, _, data in sent if message(data[4:11]) >> 51 == 11]
        first, last = placed[1], max(at for at in placed if at <= 20)      # a pair places it, then each frame
        sent = [(at, flight, data) for at, flight, data in sent if at <= 20 or at not in placed]
        for at, _, data in sent:
            cleared = decoder._stale(at)
            if cleared:
                cleared_at.append(at)
            results.add(adsb.Output(entities=decoder._read_frames([self.frame(data)], at)[0], cleared=cleared), at)
            [entity] = results.since(0)[0]
            fields = entity["fields"]
            self.assertEqual("latitude" in fields, first <= at < last + adsb.LOCAL_S, at)
            self.assertEqual("longitude" in fields, "latitude" in fields)
        self.assertEqual(fields["callsign"], "TEST01")      # the rest stays
        self.assertIn("speed_kt", fields)
        self.assertEqual(cleared_at, [min(at for at, _, _ in sent if at >= last + adsb.LOCAL_S)])
        # Its positions again: placed anew by a pair, at once.
        for at, _, data in Traffic([flight]).frames(150.0, 152.0):
            decoder._read_frames([self.frame(data)], at)
        changed = decoder._read_frames([self.frame(data) for _, _, data in Traffic([flight]).frames(152.0, 153.0)],
                                       153.0)[0]["347454"]
        self.assertAlmostEqual(changed["longitude"], flight.position(152.5)[1], delta=2e-3)
        self.assertEqual(decoder._stale(153.0), {})

    def test_type_code_0_s_altitude(self):
        # No position, an altitude: read, as readsb reads it; none, nothing.
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        changed = decoder._read_frames([self.frame(modulator.extended_squitter(0x0A0A0A, modulator.no_position(
            31_000)))], 0.0)[0]["0a0a0a"]
        self.assertEqual(changed["altitude_ft"], 31_000)
        self.assertNotIn("on_ground", changed)
        changed = decoder._read_frames([self.frame(modulator.extended_squitter(0x0A0A0A, modulator.no_position(
            None)))], 1.0)[0]["0a0a0a"]
        self.assertNotIn("altitude_ft", changed)
        # On the ground, its altitude is left out, as readsb leaves it.
        decoder._read_frames([self.frame(modulator.extended_squitter(0x0A0A0A, modulator.surface_position(
            50, -30, False, 5.0, 90.0)))], 2.0)
        changed = decoder._read_frames([self.frame(modulator.extended_squitter(0x0A0A0A, modulator.no_position(
            500)))], 3.0)[0]["0a0a0a"]
        self.assertNotIn("altitude_ft", changed)
        # No SBS line, as readsb writes none.
        self.assertEqual(adsb.sbs_type(0), 0)

    def test_each_field_stale_a_minute_after_it_was_told(self):
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        address = 0x0B0B0B

        def heard(data: bytes, at_s: float) -> tuple[dict, dict]:
            changed, _, cleared = decoder._read_frames([self.frame(modulator.extended_squitter(address, data))],
                                                       at_s)
            return changed.get("0b0b0b", {}), cleared.get("0b0b0b", [])

        heard(modulator.airborne_position(50, -30, 20_000, False), 0.0)
        heard(modulator.ground_velocity(300, 400, -640), 10.0)
        heard(modulator.airborne_position(50, -30, 20_100, False), 20.0)
        self.assertEqual(decoder._stale(10.0 + adsb.LOCAL_S - 0.1), {})
        # The altitude, told again at 20 s, stays; the velocity's fields go.
        self.assertEqual(sorted(decoder._stale(10.0 + adsb.LOCAL_S)["0b0b0b"]),
                         ["speed_kt", "speed_type", "track_deg", "vertical_rate_ft_min"])
        self.assertEqual(decoder._stale(20.0 + adsb.LOCAL_S - 0.1), {})
        self.assertEqual(decoder._stale(20.0 + adsb.LOCAL_S), {"0b0b0b": ["altitude_ft"]})
        self.assertEqual(decoder._stale(100.0), {})
        # Told again, stale again a minute later.
        heard(modulator.air_velocity(200.0, 250, 0), 100.0)
        self.assertEqual(sorted(decoder._stale(100.0 + adsb.LOCAL_S)["0b0b0b"]),
                         ["heading_deg", "speed_kt", "speed_type", "vertical_rate_ft_min"])

    def test_one_kind_of_direction_at_a_time(self):
        # A heading through the air clears the track over the ground, and
        # the other way round, unless the same block tells it again.
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        ground = self.frame(modulator.extended_squitter(0x0C0C0C, modulator.ground_velocity(300, 400, 0)))
        air = self.frame(modulator.extended_squitter(0x0C0C0C, modulator.air_velocity(200.0, 250, 0)))
        changed, _, cleared = decoder._read_frames([ground], 0.0)
        self.assertEqual((changed["0c0c0c"]["track_deg"], cleared), (36.9, {"0c0c0c": ["heading_deg"]}))
        changed, _, cleared = decoder._read_frames([air], 1.0)
        self.assertEqual((changed["0c0c0c"]["heading_deg"], cleared), (200.0, {"0c0c0c": ["track_deg"]}))
        self.assertEqual(decoder._read_frames([ground, air], 2.0)[2], {"0c0c0c": ["track_deg"]})
        changed, _, cleared = decoder._read_frames([air, ground], 3.0)
        self.assertEqual(cleared, {"0c0c0c": ["heading_deg"]})
        self.assertNotIn("track_deg", cleared["0c0c0c"])
        # The track cleared no longer goes stale later.
        self.assertNotIn("heading_deg", decoder._stale(3.0 + adsb.LOCAL_S).get("0c0c0c", []))

    def test_a_block_without_frames_clears_a_stale_position(self):
        address = 0x0F0F0F
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        for odd, time_s in ((False, 0.0), (True, 1.0)):
            decoder._read_frames([self.frame(modulator.extended_squitter(
                address, modulator.airborne_position(50, -30, 1000, odd)))], time_s)
        decoder._read_frames([self.frame(modulator.all_call_reply(address))], 30.0)     # still heard
        quiet = np.zeros(80_000, dtype=np.complex64)
        self.assertIsNone(decoder.process(Block(quiet, 2_400_000.0, adsb.FREQUENCY_HZ, 1.0 + adsb.LOCAL_S - 0.1)))
        output = decoder.process(Block(quiet, 2_400_000.0, adsb.FREQUENCY_HZ, 1.0 + adsb.LOCAL_S))
        self.assertEqual(output.cleared, {"0f0f0f": ["altitude_ft", "latitude", "longitude"]})
        self.assertEqual((output.entities, output.journal, output.frames), ({}, [], []))
        self.assertIsNone(decoder.process(Block(quiet, 2_400_000.0, adsb.FREQUENCY_HZ, 2.0 + adsb.LOCAL_S)))

    def test_a_position_left_out_keeps_the_latest_until_stale(self):
        # A jump left out starts again from a pair: the entity keeps the
        # latest position meanwhile, cleared a minute after it was placed.
        address = 0x0F0F0F
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        for where, odd, time_s in (((50, -30), False, 0.0), ((50, -30), True, 1.0), ((50.5, -30), False, 2.0)):
            decoder._read_frames([self.frame(modulator.extended_squitter(
                address, modulator.airborne_position(*where, 1000, odd)))], time_s)
        self.assertEqual(decoder._stale(1.0 + adsb.LOCAL_S - 0.1), {})
        self.assertEqual(decoder._stale(1.0 + adsb.LOCAL_S), {"0f0f0f": ["latitude", "longitude"]})

    def test_an_aircraft_is_forgotten_after_a_minute(self):
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        decoder._read_frames([self.frame(modulator.all_call_reply(0xABCDEF))], 0.0)
        decoder._read_frames([self.frame(modulator.all_call_reply(0xABCDEF))], 30.0)
        self.assertEqual(decoder._read_frames([self.frame(modulator.all_call_reply(0xABCDEF))], 60.0)[0]["abcdef"]["frames"],
                         3)
        decoder._read_frames([], 120.0)
        self.assertEqual(decoder._read_frames([self.frame(modulator.all_call_reply(0xABCDEF))], 121.0)[0]["abcdef"]["frames"],
                         1)

    def test_an_aircraft_taxiing_among_others(self):
        # No antenna's position: the airborne aircraft placed first give
        # the reference that the taxiing one's pair needs.
        taxiing = Flight(0x3C0404, "TEST404", 50.05, -30.1, 0, 6, 8, level_db=22.0, ground=True)
        entities, traffic, _ = self.sky(2_400_000.0, flights=FLIGHTS + (taxiing,))
        fields = entities["3c0404"]
        last = max(at for at, sent, data in traffic.frames(0.0, 12.0 - modulator.LONGEST_S)
                   if sent is taxiing and message(data[4:11]) >> 51 == 7)
        latitude, longitude = taxiing.position(last)
        self.assertEqual((fields["callsign"], fields["on_ground"], fields["speed_kt"], fields["speed_type"]),
                         ("TEST404", True, 10.0, "ground"))
        self.assertEqual(fields["track_deg"], round(round(math.degrees(math.atan2(6, 8)) * 128 / 360) * 360 / 128, 1))
        self.assertAlmostEqual(fields["latitude"], latitude, delta=1e-4)
        self.assertAlmostEqual(fields["longitude"], longitude, delta=1e-4)
        self.assertNotIn("altitude_ft", fields)
        self.assertNotIn("vertical_rate_ft_min", fields)
        for flight in FLIGHTS:
            self.assertIs(entities[f"{flight.address:06x}"]["on_ground"], False)

    def surface(self, address: int, where: tuple[float, float], odd: bool, speed_kt: float | None = None) -> Frame:
        return self.frame(modulator.extended_squitter(address, modulator.surface_position(*where, odd, speed_kt),
                                                      capability=4))

    def airborne(self, address: int, where: tuple[float, float], odd: bool, altitude: int = 1000) -> Frame:
        return self.frame(modulator.extended_squitter(address, modulator.airborne_position(*where, altitude, odd)))

    def test_an_aircraft_that_lands_keeps_its_position(self):
        # Placed in the air, then each surface frame alone near it: no
        # reference needed. Its altitude and vertical rate leave at the
        # first surface frame; an airborne frame brings them back.
        address = 0x0F0F0F
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        decoder._read_frames([self.airborne(address, (50, -30), False)], 0.0)
        changed, _, cleared = decoder._read_frames([self.airborne(address, (50.001, -30), True)], 1.0)
        self.assertEqual((changed["0f0f0f"]["on_ground"], cleared), (False, {}))
        changed, _, cleared = decoder._read_frames([self.surface(address, (50.01, -30.01), False, 120.0)], 30.0)
        fields = changed["0f0f0f"]
        self.assertEqual((fields["on_ground"], fields["speed_kt"]), (True, 120.0))
        self.assertAlmostEqual(fields["latitude"], 50.01, delta=SURFACE_DEG)
        self.assertAlmostEqual(fields["longitude"], -30.01, delta=1e-4)
        self.assertEqual(cleared, {"0f0f0f": ["altitude_ft", "vertical_rate_ft_min"]})
        # The next surface frames clear nothing more.
        changed, _, cleared = decoder._read_frames([self.surface(address, (50.011, -30.011), True, 60.0)], 31.0)
        self.assertEqual((changed["0f0f0f"]["on_ground"], cleared), (True, {}))
        self.assertAlmostEqual(changed["0f0f0f"]["latitude"], 50.011, delta=SURFACE_DEG)
        # A takeoff and its landing in one block: the altitude that the
        # airborne frame gives again stays; the vertical rate goes.
        changed, _, cleared = decoder._read_frames([self.airborne(address, (50.012, -30.012), False, 500)], 32.0)
        self.assertEqual((changed["0f0f0f"]["on_ground"], changed["0f0f0f"]["altitude_ft"], cleared), (False, 500, {}))
        changed, _, cleared = decoder._read_frames([self.surface(address, (50.012, -30.012), False),
                                                    self.airborne(address, (50.012, -30.012), True, 600)], 33.0)
        self.assertEqual((changed["0f0f0f"]["on_ground"], changed["0f0f0f"]["altitude_ft"]), (False, 600))
        self.assertEqual(cleared, {"0f0f0f": ["vertical_rate_ft_min"]})

    def test_a_parked_aircraft_needs_a_reference(self):
        address, where = 0x0E0E0E, (-33.95, 151.2)
        pair = [self.surface(address, where, odd) for odd in (False, True)]
        # Neither the antenna nor another aircraft: on the ground, no position.
        fields = decode(pair, [0.0, 5.0])["0e0e0e"]
        self.assertEqual(fields["on_ground"], True)
        self.assertNotIn("latitude", fields)
        # The antenna's position, from the block's sky, even 40 degrees off.
        for antenna in ((-33.9, 151.1), (5.0, 175.0)):
            with self.subTest(antenna=antenna):
                decoder = adsb.AdsbDecoder(2_400_000.0, {})
                decoder.process(Block(np.zeros(8, dtype=np.complex64), 2_400_000.0, adsb.FREQUENCY_HZ, 0.0,
                                      context=Sky(position=antenna)))
                decoder._read_frames(pair[:1], 0.0)
                fields = decoder._read_frames(pair[1:], 5.0)[0]["0e0e0e"]
                self.assertAlmostEqual(fields["latitude"], where[0], delta=SURFACE_DEG)
                self.assertAlmostEqual(fields["longitude"], where[1], delta=1e-4)
        # Another aircraft placed in the air, however long ago.
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        decoder._read_frames([self.airborne(0x0D0D0D, (-34.5, 150.8), odd) for odd in (False, True)], 0.0)
        decoder._read_frames(pair[:1], 500.0)
        fields = decoder._read_frames(pair[1:], 505.0)[0]["0e0e0e"]
        self.assertAlmostEqual(fields["latitude"], where[0], delta=SURFACE_DEG)
        self.assertAlmostEqual(fields["longitude"], where[1], delta=1e-4)

    def test_a_surface_pair_s_time_apart(self):
        antenna = Sky(position=(50.0, -30.0))
        for speed_kt, apart_s, placed in ((30.0, adsb.SURFACE_PAIR_S, True), (30.0, adsb.SURFACE_PAIR_S + 1, False),
                                          (20.0, adsb.SLOW_PAIR_S, True), (20.0, adsb.SLOW_PAIR_S + 1, False),
                                          (None, adsb.SLOW_PAIR_S, True)):
            with self.subTest(speed_kt=speed_kt, apart_s=apart_s):
                decoder = adsb.AdsbDecoder(2_400_000.0, {})
                decoder.process(Block(np.zeros(8, dtype=np.complex64), 2_400_000.0, adsb.FREQUENCY_HZ, 0.0,
                                      context=antenna))
                decoder._read_frames([self.surface(0x0C0C0C, (50.01, -30.01), False, speed_kt)], 0.0)
                fields = decoder._read_frames([self.surface(0x0C0C0C, (50.01, -30.01), True, speed_kt)],
                                              apart_s)[0]["0c0c0c"]
                self.assertEqual("latitude" in fields, placed)

    def test_a_surface_frame_never_pairs_with_an_airborne_one(self):
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        decoder.process(Block(np.zeros(8, dtype=np.complex64), 2_400_000.0, adsb.FREQUENCY_HZ, 0.0,
                              context=Sky(position=(50.0, -30.0))))
        decoder._read_frames([self.airborne(0x0B0B0B, (50.01, -30.01), False)], 0.0)
        self.assertNotIn("latitude", decoder._read_frames([self.surface(0x0B0B0B, (50.01, -30.01), True)],
                                                          1.0)[0]["0b0b0b"])

    def test_nothing_in_noise(self):
        rng = np.random.default_rng(3)
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        for index in range(30):
            noise = (rng.standard_normal(80_000) + 1j * rng.standard_normal(80_000)).astype(np.complex64) * 0.02
            self.assertIsNone(decoder.process(Block(noise, 2_400_000.0, adsb.FREQUENCY_HZ, index / 30)))


def beast_frames(data: bytes, partial: bool = False) -> list[tuple[int, int, bytes]]:
    """Beast's binary frames read back, apart from the plugin's writer:
    each one's ticks, signal level and bytes, an escape byte doubled
    within them; with ``partial``, a frame cut at the end, as a socket's
    read may cut it, is left out."""
    frames = []
    at = 0
    try:
        while at < len(data):
            if data[at] != 0x1A or data[at + 1:at + 2] not in (b"2", b"3"):
                raise AssertionError(f"no Beast frame at {at}")
            size = 6 + 1 + (7 if data[at + 1:at + 2] == b"2" else 14)
            at += 2
            body = bytearray()
            while len(body) < size:
                byte = data[at]
                at += 1
                if byte == 0x1A:
                    if data[at] != 0x1A:
                        raise AssertionError(f"a lone escape at {at - 1}")
                    at += 1
                body.append(byte)
            frames.append((int.from_bytes(body[:6], "big"), body[6], bytes(body[7:])))
    except IndexError:
        if not partial:
            raise AssertionError("a frame cut at the end") from None
    return frames


class OutputsTest(unittest.TestCase):
    """ADS-B's local outputs: Beast's binary frames, AVR's lines and SBS's."""

    def test_a_sky_s_frames_in_beast_and_avr(self):
        for rate_hz in (2_400_000.0, 3_200_000.0):
            with self.subTest(rate_hz=rate_hz):
                heard: list = []
                _, _, journal = sky(rate_hz, heard=heard)
                beast = beast_frames(b"".join(adsb.beast(frames) for frames in heard))
                avr = b"".join(adsb.avr(frames) for frames in heard).decode("ascii")
                # Every frame of the journal, in both, in the same order.
                self.assertEqual([data for _, _, data in beast], [data for _, data in journal])
                self.assertEqual(avr, "".join(f"*{data.hex().upper()};\n" for _, data in journal))
                # Beast's ticks: 12 MHz, as the frames' times are apart, to a tick or so.
                ticks = [frame_ticks for frame_ticks, _, _ in beast]
                self.assertEqual(ticks, sorted(ticks))
                for (first, _), (second, _), before, after in zip(journal, journal[1:], ticks, ticks[1:]):
                    self.assertAlmostEqual(after - before, (second - first) * 12e6, delta=2)
                # Each frame's level its aircraft's, within a decibel,
                # its all-call replies' as its squitters'.
                sent = {flight.address: adsb.signal_level(modulator.amplitude(flight.level_db))
                        for flight in FLIGHTS}
                for _, level, data in beast:
                    expected = sent[int.from_bytes(data[1:4], "big")]
                    self.assertLessEqual(abs(20 * math.log10(level / expected)), 1.0)
                self.assertTrue({data[0] >> 3 for _, _, data in beast} >= {11, 17, 18})

    def test_an_escape_byte_is_doubled_wherever_it_falls(self):
        frame = Frame(start=0.0, data=bytes.fromhex("1a") * 7, amplitude=0x1A / 255)
        written = adsb.beast([adsb.Heard(0x1A1A, frame)])
        self.assertEqual(written[:2], b"\x1a2")
        self.assertEqual(written[2:], b"\x00" * 4 + b"\x1a" * 4 + b"\x1a\x1a" + b"\x1a" * 14)
        self.assertEqual(beast_frames(written), [(0x1A1A, 0x1A, frame.data)])
        long = Frame(start=0.0, data=bytes.fromhex("8D4840D6202CC371C32CE0576098"), amplitude=0.5)
        self.assertEqual(adsb.beast([adsb.Heard(5000, long)]),
                         bytes.fromhex("1a33000000001388808d4840d6202cc371c32ce0576098"))
        with self.assertRaises(ValueError):
            adsb.beast([adsb.Heard(0, Frame(start=0.0, data=bytes(8)))])

    def test_the_signal_level_and_the_ticks(self):
        self.assertEqual([adsb.signal_level(amplitude) for amplitude in (0.0, -1.0, math.nan, 0.5, 1.0, 3.0)],
                         [0, 0, 0, 128, 255, 255])
        self.assertEqual(adsb.ticks(2_400_000.0, 2_400_000.0), 12_000_000)
        self.assertEqual(adsb.ticks(0.1, 2_400_000.0), 0)      # half a tick, rounded to even
        self.assertEqual(adsb.ticks(float(1 << 48) / 5, 2_400_000.0), 0)    # Beast's six bytes wrap

    def test_avr_s_lines(self):
        short = modulator.all_call_reply(0xABCDEF)
        self.assertEqual(adsb.avr([adsb.Heard(0, Frame(start=0.0, data=short))]), f"*{short.hex().upper()};\n".encode())
        self.assertEqual(adsb.avr([]), b"")


# 2026/12/06 14:30:05.125 UTC, and a quarter of a second later, exact in
# binary: the milliseconds that SBS writes are no rounding's.
HEARD_S = 1_796_567_405.125
READ_S = HEARD_S + 0.25


def sbs_row(kind: int, key: str, callsign: str = "", altitude: str = "", speed: str = "", track: str = "",
            latitude: str = "", longitude: str = "", rate: str = "", ground: str = "") -> list[str]:
    """An SBS line's 22 fields as readsb writes them, apart from the
    plugin's writer: MSG, the transmission type, session, aircraft and
    flight ids, the address, when heard and when read, then the fields;
    the squawk and the alert, emergency and ident flags, which no message
    read gives, empty."""
    return ["MSG", str(kind), "1", "1", key, "1", "2026/12/06", "14:30:05.125", "2026/12/06", "14:30:05.375",
            callsign, altitude, speed, track, latitude, longitude, rate, "", "", "", "", ground]


def sbs_type(data: bytes) -> str | None:
    """A frame's SBS transmission type, apart from the plugin: DF 11's
    all-call reply 8; an extended squitter's identification 1, surface
    position 2, airborne position with the barometric altitude 3,
    airborne velocity 4."""
    if data[0] >> 3 == 11:
        return "8"
    type_code = data[4] >> 3
    return ("1" if 1 <= type_code <= 4 else "2" if 5 <= type_code <= 8 else "3" if 9 <= type_code <= 18
            else "4" if type_code == 19 else None)


class SbsTest(unittest.TestCase):
    """BaseStation's SBS lines, each transmission type that ADS-B writes."""

    def heard(self, decoder: adsb.AdsbDecoder, data: bytes, at_s: float = HEARD_S) -> adsb.Heard:
        """A frame as the decoder reads it and hands it to the outputs."""
        frame = Frame(0.0, data, amplitude=0.1)
        _, [read], _ = decoder._read_frames([frame], at_s)
        return adsb.Heard(0, frame, at_s, at_s + 0.25, *read)

    def line(self, heard: adsb.Heard) -> list[str] | None:
        line = adsb.sbs_line(heard)
        return None if line is None else line.split(",")

    def test_msg_1_the_identification(self):
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        heard = self.heard(decoder, modulator.extended_squitter(0x3C6DD5, modulator.identification("TEST101")))
        self.assertEqual(self.line(heard), sbs_row(1, "3C6DD5", callsign="TEST101", ground="0"))
        heard = self.heard(decoder, modulator.extended_squitter(0x3C6DD6, modulator.identification("TEST102"),
                                                                capability=4))
        self.assertEqual(self.line(heard), sbs_row(1, "3C6DD6", callsign="TEST102", ground="-1"))
        # DF 18 with an address that is not ICAO's: ``~`` before it, and
        # neither on the ground nor airborne, as readsb.
        heard = self.heard(decoder, modulator.extended_squitter(0x123456, modulator.identification("ABC"), 18, 1))
        self.assertEqual(self.line(heard), sbs_row(1, "~123456", callsign="ABC"))

    def test_msg_2_the_surface_position(self):
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        decoder.process(Block(np.zeros(8, dtype=np.complex64), 2_400_000.0, adsb.FREQUENCY_HZ, 0.0,
                              context=Sky(position=(50.0, -30.0))))
        even = self.heard(decoder, modulator.extended_squitter(0x4B1A2E, modulator.surface_position(
            50.01, -30.01, False, 15.0, 270.0), capability=4))
        odd = self.heard(decoder, modulator.extended_squitter(0x4B1A2E, modulator.surface_position(
            50.01, -30.01, True), capability=4))
        # The first frame alone: its movement and track; the pair: the
        # position too, without a movement nor a track.
        self.assertEqual(self.line(even), sbs_row(2, "4B1A2E", speed="15", track="270", ground="-1"))
        fields = self.line(odd)
        self.assertEqual(fields[:14] + fields[16:], sbs_row(2, "4B1A2E", ground="-1")[:14]
                         + sbs_row(2, "4B1A2E", ground="-1")[16:])
        self.assertAlmostEqual(float(fields[14]), 50.01, delta=1e-4)
        self.assertAlmostEqual(float(fields[15]), -30.01, delta=1e-4)

    def test_msg_3_the_airborne_position(self):
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        even = self.heard(decoder, modulator.extended_squitter(0x4B1A2C, modulator.airborne_position(50, -30, 34_000,
                                                                                                     False)))
        odd = self.heard(decoder, modulator.extended_squitter(0x4B1A2C, modulator.airborne_position(50, -30, 34_000,
                                                                                                    True)))
        # The first frame alone: the altitude; the pair: the position too.
        self.assertEqual(self.line(even), sbs_row(3, "4B1A2C", altitude="34000", ground="0"))
        fields = self.line(odd)
        self.assertEqual(fields[:14] + fields[16:], (sbs_row(3, "4B1A2C", altitude="34000", ground="0")[:14]
                                                     + sbs_row(3, "4B1A2C", ground="0")[16:]))
        self.assertRegex(fields[14], r"^-?\d+\.\d{5}$")
        self.assertRegex(fields[15], r"^-?\d+\.\d{5}$")
        self.assertAlmostEqual(float(fields[14]), 50.0, delta=1e-4)
        self.assertAlmostEqual(float(fields[15]), -30.0, delta=2e-4)
        # Gillham's code, an altitude in 100 ft steps.
        heard = self.heard(decoder, modulator.extended_squitter(
            0x4B1A2D, modulator.airborne_position(50, -30, 2_300, False, gillham=True)))
        self.assertEqual(self.line(heard), sbs_row(3, "4B1A2D", altitude="2300", ground="0"))

    def test_msg_4_the_airborne_velocity(self):
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        heard = self.heard(decoder, modulator.extended_squitter(0x8D0011, modulator.ground_velocity(300, 400, -640)))
        self.assertEqual(self.line(heard), sbs_row(4, "8D0011", speed="500", track="37", rate="-640", ground="0"))
        # Through the air: no speed nor track over the ground, as readsb.
        heard = self.heard(decoder, modulator.extended_squitter(0x8D0011, modulator.air_velocity(90.0, 250, 1280)))
        self.assertEqual(self.line(heard), sbs_row(4, "8D0011", rate="1280", ground="0"))

    def test_msg_8_the_all_call_reply(self):
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        heard = self.heard(decoder, modulator.all_call_reply(0xABCDEF))
        self.assertEqual(self.line(heard), sbs_row(8, "ABCDEF", ground="0"))
        # On the ground from the capability, as readsb: 4 on the ground,
        # 5 airborne, the others neither.
        for capability, ground in ((4, "-1"), (5, "0"), (0, ""), (6, ""), (7, "")):
            with self.subTest(capability=capability):
                heard = self.heard(decoder, modulator.all_call_reply(0xABCDEF, capability))
                self.assertEqual(self.line(heard), sbs_row(8, "ABCDEF", ground=ground))

    def test_frames_of_no_sbs_type_write_nothing(self):
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        identification = modulator.identification("ABC")
        for data in (modulator.extended_squitter(0x111111, identification, 18, 2),         # TIS-B
                     modulator.extended_squitter(0x111112, identification, 18, 6),         # of others
                     modulator.extended_squitter(0x111113, modulator.airborne_position(50, -30, 0, False,
                                                                                       type_code=20))):  # GNSS
            with self.subTest(data=data.hex()):
                heard = self.heard(decoder, data)
                self.assertIsNone(adsb.sbs_line(heard))
                self.assertEqual(adsb.sbs([heard]), b"")
        # An identification whose call sign does not read.
        frame = Frame(0.0, modulator.all_call_reply(0xABCDEF))
        self.assertIsNone(adsb.sbs_line(adsb.Heard(0, frame, HEARD_S, READ_S, 1, "abcdef", {"frames": 1})))

    def test_lines_end_with_a_carriage_return_and_a_line_feed(self):
        decoder = adsb.AdsbDecoder(2_400_000.0, {})
        frames = [self.heard(decoder, modulator.all_call_reply(0xABCDEF)),
                  self.heard(decoder, modulator.extended_squitter(0x111111, modulator.identification("ABC"), 18, 2)),
                  self.heard(decoder, modulator.extended_squitter(0x3C6DD5, modulator.identification("TEST101")))]
        self.assertEqual(adsb.sbs(frames).decode("ascii"),
                         ",".join(sbs_row(8, "ABCDEF", ground="0")) + "\r\n"
                         + ",".join(sbs_row(1, "3C6DD5", callsign="TEST101", ground="0")) + "\r\n")
        self.assertEqual(adsb.sbs([]), b"")

    def test_times_in_utc_to_the_millisecond(self):
        frame = Frame(0.0, modulator.all_call_reply(0xABCDEF))
        fields = adsb.sbs_line(adsb.Heard(0, frame, 0.9995, 86_400.0, 8, "abcdef", {})).split(",")
        self.assertEqual(fields[6:10], ["1970/01/01", "00:00:00.999", "1970/01/02", "00:00:00.000"])

    def test_a_sky_s_messages(self):
        for rate_hz in (2_400_000.0, 3_200_000.0):
            with self.subTest(rate_hz=rate_hz):
                heard: list = []
                _, _, journal = sky(rate_hz, heard=heard)
                text = b"".join(adsb.sbs(frames) for frames in heard).decode("ascii")
                self.assertTrue(text.endswith("\r\n"))
                lines = [line.split(",") for line in text.split("\r\n")[:-1]]
                # A line for each frame of the journal, of its type, in order.
                self.assertEqual([(fields[1], fields[4]) for fields in lines],
                                 [(sbs_type(data), data[1:4].hex().upper()) for _, data in journal])
                for fields in lines:
                    self.assertEqual(len(fields), 22)
                    self.assertEqual(fields[0] + fields[2] + fields[3] + fields[5], "MSG111")
                    self.assertLessEqual(fields[6:8], fields[8:10])
                for flight in FLIGHTS:
                    key = f"{flight.address:06X}"
                    mine = [fields for fields in lines if fields[4] == key]
                    self.assertEqual({fields[10] for fields in mine if fields[1] == "1"}, {flight.callsign})
                    self.assertEqual({(fields[12], fields[13], fields[16]) for fields in mine if fields[1] == "4"},
                                     {(f"{math.hypot(flight.east_kt, flight.north_kt):.0f}",
                                       f"{math.degrees(math.atan2(flight.east_kt, flight.north_kt)) % 360:.0f}",
                                       str(flight.vertical_fpm))})
                    placed = [fields for fields in mine if fields[1] == "3" and fields[14]]
                    self.assertGreater(len(placed), 10)
                    # On the ground as readsb writes it: DF 17's capability, 5, airborne; DF 18, none.
                    self.assertTrue(all(fields[11] and fields[21] == ("" if flight.df18 else "0")
                                        for fields in mine if fields[1] == "3"))


class AvrTest(unittest.TestCase):
    def test_a_long_and_a_short_frame(self):
        # An identification, KLM1023, and an all-call reply.
        long = bytes.fromhex("8D4840D6202CC371C32CE0576098")
        self.assertEqual(syndrome(long), 0)
        self.assertEqual(adsb.avr_line(long), "*8D4840D6202CC371C32CE0576098;")
        short = modulator.all_call_reply(0xABCDEF)
        self.assertEqual(adsb.avr_line(short), f"*{short.hex().upper()};")
        self.assertEqual(len(adsb.avr_line(short)), 16)

    def test_a_line_reads_back(self):
        for data in (modulator.extended_squitter(0x3C6DD5, modulator.identification("TEST101")),
                     modulator.extended_squitter(0x8D0011, modulator.ground_velocity(10, -20, 640), 18, 0),
                     modulator.all_call_reply(0x4B1A2C)):
            with self.subTest(data=data.hex()):
                line = adsb.avr_line(data)
                self.assertRegex(line, r"^\*([0-9A-F]{14}|[0-9A-F]{28});$")
                self.assertEqual(bytes.fromhex(line[1:-1]), data)

    def test_other_lengths_are_refused(self):
        for size in (0, 6, 8, 13, 15):
            with self.subTest(size=size), self.assertRaises(ValueError):
                adsb.avr_line(bytes(size))


class DeclarationTest(unittest.TestCase):
    def test_reserves_1090_mhz_at_the_rate_chosen(self):
        plugin = adsb.PLUGIN
        self.assertEqual(plugin.reserve(plugin.defaults()), Reservation(1.09e9, (2.4e6,), 2e6))
        self.assertEqual(plugin.reserve({**plugin.defaults(), "rate": "3.2"}), Reservation(1.09e9, (3.2e6, 2.4e6), 2e6))
        self.assertEqual(plugin.defaults(), {"correct": True, "rate": "2.4"})
        self.assertEqual((plugin.journal, plugin.describe()["journal"]), ("AVR", "AVR"))
        self.assertEqual((plugin.input, plugin.rates, plugin.entity_s), ("receiver", (2.4e6, 3.2e6), 60.0))
        self.assertTrue(plugin.describe()["reserves"])
        self.assertEqual(plugin.describe()["outputs"], [{"name": "beast", "label": "Beast", "port": 30005, "kind": "tcp"},
                                                        {"name": "avr", "label": "AVR", "port": 30002, "kind": "tcp"},
                                                        {"name": "sbs", "label": "SBS", "port": 30003, "kind": "tcp"}])


if __name__ == "__main__":
    unittest.main()
