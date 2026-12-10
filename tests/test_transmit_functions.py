"""Tests for the transmit path's checks, channel access and APRS's
functions (docs/design/outputs-and-transmit.md, The path, steps 1, 3 and
6): transmit.check, transmit.Channel and radiolack/plugins/aprsfunctions.py,
driven into the tests' own lists. Nothing here goes through
``transmit.request`` or reaches a device; the frames are read back by
Radiolack's own decoders. The station is fictitious, under the Q prefix,
its position far out at sea, and its settings the tests' own: the shipped
ones stay empty."""

import unittest

from radiolack import bandplan, orbits, satellites, transmit
from radiolack.plugins import afsk, aprsfunctions, ax25
from radiolack.plugins import satellites as satellites_plugin
from tests import satellite_sky

try:
    import sgp4  # noqa: F401
    HAVE_SGP4 = True
except ImportError:
    HAVE_SGP4 = False

SEA = (-30.123456, -120.654321)     # far out in the Pacific
PLAN = bandplan.load_plan("europe")
APRS_HZ = 144_800_000
STATION = transmit.Station("QX0ST", ("2 m",), 0.0)


def packet(source: str, information: bytes, path: tuple[str, ...] = ()) -> ax25.Packet:
    return ax25.parse(ax25.ui_frame("APRS", source, list(path), information))


class DefaultsTest(unittest.TestCase):
    def test_nothing_personal_ships(self):
        self.assertEqual(transmit.STATION, transmit.Station("", (), 0.0))
        self.assertEqual(aprsfunctions.SETTINGS.comment, "")
        self.assertEqual(aprsfunctions.SETTINGS.path, ("WIDE1-1",))
        self.assertEqual(aprsfunctions.SETTINGS.interval_s, 30 * 60)

    def test_the_functions_need_a_call_sign(self):
        with self.assertRaises(ValueError):
            aprsfunctions.Functions(transmit.STATION.call_sign, lambda: SEA)

    def test_a_beacon_waits_ten_minutes_at_least(self):
        with self.assertRaises(ValueError):
            aprsfunctions.Settings(interval_s=9 * 60)

    def test_the_plan_lists_its_amateur_bands(self):
        self.assertEqual(PLAN.amateur_band("2 m"), bandplan.AmateurBand("2 m", 144_000_000, 146_000_000))
        self.assertIsNone(PLAN.amateur_band("1.25 m"))
        self.assertEqual(bandplan.load_plan("americas").amateur_band("1.25 m").from_hz, 220_000_000)
        self.assertEqual(len(PLAN.amateur), 21)


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.rate = transmit.Rate(frames=3, window_s=60.0)
        self.frame = ax25.ui_frame("APZRLK", "QX0ST-9", ["WIDE1-1"], b">Hello")

    def check(self, station=STATION, switch=True, frame=None, frequency_hz=APRS_HZ, now=0.0):
        return transmit.check(station, switch, self.frame if frame is None else frame, frequency_hz, PLAN,
                              self.rate, now)

    def test_a_frame_that_passes(self):
        self.assertIsNone(self.check())

    def test_each_refusal(self):
        cases = {
            "no call sign": {"station": transmit.STATION},
            "the call sign is not one": {"station": transmit.Station("QX0 ST", ("2 m",))},
            "the function is off": {"switch": False},
            "not an AX.25 frame": {"frame": b"\x00\x01"},
            "its source is not the station's call sign": {
                "frame": ax25.ui_frame("APZRLK", "QX0AA", [], b">Hello")},
            "its frequency lies outside the licence's bands": {"frequency_hz": 432_500_000},
        }
        for why, arguments in cases.items():
            with self.subTest(why=why):
                self.assertEqual(self.check(**arguments), why)
        # A band the plan does not hold allows nothing.
        self.assertEqual(self.check(station=transmit.Station("QX0ST", ("1.25 m",))),
                         "its frequency lies outside the licence's bands")
        self.assertEqual(self.check(frequency_hz=146_000_000), "its frequency lies outside the licence's bands")

    def test_the_rate_bounds_the_frames_within_its_window(self):
        self.assertEqual([self.check(now=now) for now in (0.0, 1.0, 2.0, 3.0)],
                         [None, None, None, "too many frames"])
        self.assertIsNone(self.check(now=60.5))
        # A refused frame does not count.
        self.assertEqual(self.check(now=60.6), "too many frames")
        self.assertIsNone(self.check(now=61.5))


class ChannelTest(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.busy = False
        self.draws = []
        self.sent: list[list[bytes]] = []
        self.channel = transmit.Channel(self.sent.append, lambda frames: 2.0 * len(frames), lambda: self.busy,
                                        clock=lambda: self.now, draw=lambda: self.draws.pop(0) if self.draws else 0.0,
                                        persist=0.25, slot_s=0.1, queue=3, timeout_s=5.0)

    def test_sends_in_a_free_slot_when_the_draw_allows(self):
        self.channel.tick()
        self.assertEqual(self.sent, [])          # nothing queued
        self.assertTrue(self.channel.offer(b"a"))
        self.draws = [0.5, 0.1]
        self.channel.tick()                      # the draw says wait
        self.assertEqual(self.sent, [])
        self.now = 0.05
        self.channel.tick()                      # within the slot: no draw
        self.assertEqual((self.sent, self.draws), ([], [0.1]))
        self.now = 0.1
        self.channel.tick()
        self.assertEqual(self.sent, [[b"a"]])
        self.assertEqual(self.channel.queued, 0)

    def test_waits_while_the_channel_is_busy(self):
        self.channel.offer(b"a")
        self.busy = True
        for step in range(5):
            self.now = step * 0.1
            self.channel.tick()
        self.assertEqual(self.sent, [])
        self.busy = False
        self.now = 0.5
        self.channel.tick()
        self.assertEqual(self.sent, [[b"a"]])

    def test_one_transmission_at_a_time_grouped_within_the_time_out(self):
        for frame in (b"a", b"b", b"c"):
            self.assertTrue(self.channel.offer(frame))
        self.assertFalse(self.channel.offer(b"d"))         # the queue is full
        self.channel.tick()
        self.assertEqual(self.sent, [[b"a", b"b"]])        # 4 s; a third would take 6
        self.now = 3.9
        self.channel.tick()                                 # still on the air
        self.assertEqual(len(self.sent), 1)
        self.now = 4.0
        self.channel.tick()
        self.assertEqual(self.sent, [[b"a", b"b"], [b"c"]])

    def test_refuses_a_frame_longer_than_the_time_out(self):
        channel = transmit.Channel(self.sent.append, lambda frames: 6.0, lambda: False, clock=lambda: self.now,
                                   timeout_s=5.0)
        self.assertFalse(channel.offer(b"long"))


class FunctionsTest(unittest.TestCase):
    def setUp(self):
        self.position = SEA
        self.functions = aprsfunctions.Functions("QX0ST", lambda: self.position)

    def test_the_beacon_every_interval_with_the_position(self):
        function, frame = self.functions.beacon(100.0)
        sent = ax25.parse(frame)
        self.assertEqual((function, str(sent.source), str(sent.destination), [str(one) for one in sent.path]),
                         ("beacon", "QX0ST", aprsfunctions.TOCALL, ["WIDE1-1"]))
        self.assertEqual(sent.information, b"=3007.41S/12039.26W-")
        self.assertIsNone(self.functions.beacon(100.0 + 29 * 60))
        self.assertEqual(self.functions.beacon(100.0 + 30 * 60)[0], "beacon")

    def test_no_beacon_without_a_position(self):
        self.position = None
        self.assertIsNone(self.functions.beacon(0.0))
        self.assertEqual(self.functions.due(0.0), [])

    def test_acknowledges_every_copy_of_a_message_to_the_station(self):
        for _ in range(2):
            ((function, frame),) = self.functions.heard(packet("QX0AA-9", b":QX0ST    :Hello{12"), 0.0)
            self.assertEqual((function, ax25.parse(frame).information), ("acks", b":QX0AA-9  :ack12"))
        # A reply-ack's number, its first part.
        ((_, frame),) = self.functions.heard(packet("QX0AA-9", b":QX0ST    :Hi{MM}AA"), 0.0)
        self.assertEqual(ax25.parse(frame).information, b":QX0AA-9  :ackMM")
        # Not to another station, another SSID, an acknowledgement, a rejection or an unnumbered message.
        for information in (b":QX0BB    :Hello{12", b":QX0ST-1  :Hello{12", b":QX0ST    :ack12",
                            b":QX0ST    :rej12", b":QX0ST    :Hello", b">Status"):
            with self.subTest(information=information):
                self.assertEqual(self.functions.heard(packet("QX0AA-9", information), 0.0), [])
        # Nor its own frames, heard back through a digipeater.
        self.assertEqual(self.functions.heard(packet("QX0ST", b":QX0ST    :Hello{12"), 0.0), [])

    def test_a_message_is_sent_again_until_acknowledged(self):
        function, frame = self.functions.message("QX0AA-9", "Hello", 0.0)
        self.assertEqual((function, ax25.parse(frame).information), ("messages", b":QX0AA-9  :Hello{1"))
        self.functions.beacon(0.0)
        self.assertEqual(self.functions.due(29.0), [])
        self.assertEqual(self.functions.due(30.0), [("messages", frame)])
        self.assertEqual(self.functions.due(89.0), [])
        self.assertEqual(self.functions.due(90.0), [("messages", frame)])          # 60 s after
        self.functions.heard(packet("QX0AA-9", b":QX0ST    :ack1"), 100.0)
        self.assertEqual(self.functions.due(1000.0), [])
        # Its acknowledgement from another station ends nothing.
        _, other = self.functions.message("QX0AA-9", "Again", 0.0)
        self.functions.heard(packet("QX0BB", b":QX0ST    :ack2"), 1.0)
        self.assertEqual(self.functions.due(30.0), [("messages", other)])

    def test_a_message_unanswered_stops_after_five_sends(self):
        self.functions.beacon(0.0)
        self.functions.message("QX0AA-9", "Hello", 0.0)
        sends = 1 + sum(len(self.functions.due(float(now))) for now in range(0, 1000))
        self.assertEqual(sends, aprsfunctions.SENDS)

    def test_messages_are_numbered_round_and_round(self):
        self.functions._number = aprsfunctions.NUMBERS - 2
        numbers = [ax25.parse(self.functions.message("QX0AA", "Hi", 0.0)[1]).information.rpartition(b"{")[2]
                   for _ in range(2)]
        self.assertEqual(numbers, [b"99999", b"1"])

    def test_digipeats_what_asks_for_it_once_within_thirty_seconds(self):
        heard = packet("QX0AA-9", b">On the air", ("WIDE1-1", "WIDE2-1"))
        ((function, frame),) = self.functions.heard(heard, 0.0)
        repeated = ax25.parse(frame)
        self.assertEqual((function, repeated.tnc2()), ("digipeating", "QX0AA-9>APRS,QX0ST,WIDE1*,WIDE2-1:>On the air"))
        self.assertEqual(self.functions.heard(heard, 29.0), [])
        self.assertEqual(len(self.functions.heard(heard, 31.0)), 1)
        # Its call sign as the next digipeater; WIDE2-1 alone, a fill-in's, is left alone.
        self.assertEqual(len(self.functions.heard(packet("QX0AA", b">x", ("QX0ST",)), 0.0)), 1)
        self.assertEqual(self.functions.heard(packet("QX0AA", b">y", ("WIDE2-1",)), 0.0), [])


class PathTest(unittest.TestCase):
    """The functions, the checks and the channel's access together, into a
    list, then modulated and read back by APRS's decoder."""

    def test_the_frames_read_back_as_they_were_written(self):
        functions = aprsfunctions.Functions("QX0ST", lambda: SEA)
        rate = transmit.Rate()
        sent: list[list[bytes]] = []
        channel = transmit.Channel(sent.append, afsk.airtime, lambda: False, clock=lambda: 0.0, draw=lambda: 0.0)
        frames = functions.due(0.0) + functions.heard(packet("QX0AA-9", b":QX0ST    :Hello{7"), 0.0)
        frames.append(functions.message("QX0AA-9", "Thanks", 0.0))
        switches = {"beacon": True, "acks": True, "messages": False}
        for function, frame in frames:
            if transmit.check(STATION, switches[function], frame, APRS_HZ, PLAN, rate, 0.0) is None:
                self.assertTrue(channel.offer(frame))
        channel.tick()
        (group,) = sent
        decoded = afsk.AfskDemodulator().process(afsk.modulate(group, afsk.AUDIO_RATE_HZ))
        self.assertEqual([one.tnc2() for one in decoded], [
            "QX0ST>APZRLK,WIDE1-1:=3007.41S/12039.26W-", "QX0ST>APZRLK,WIDE1-1::QX0AA-9  :ack7"])


class UplinkTest(unittest.TestCase):
    """The satellites' APRS uplink (docs/design/plugins.md, The uplinks,
    greyed), driven into a list as the rest."""

    def setUp(self):
        self.iss = next(one for one in satellites.load_shipped() if one.name == "ISS")
        self.link = aprsfunctions.uplink(self.iss)
        self.functions = aprsfunctions.Functions("QX0ST", lambda: SEA)

    def test_the_satellite_s_aprs_uplink_and_its_path(self):
        self.assertEqual(self.link, aprsfunctions.Uplink(437_825_000, ("ARISS",)))
        voice = satellites.Satellite(1, "Voice", (satellites.Frequency(145_990_000, "uplink", "NFM", "voice", 67.0),))
        self.assertIsNone(aprsfunctions.uplink(voice))
        two = satellites.Satellite(2, "Two", (satellites.Frequency(145_825_000, "uplink", "NFM", "aprs", None,
                                                                   "ARISS,WIDE2-1"),))
        self.assertEqual(aprsfunctions.uplink(two).path, ("ARISS", "WIDE2-1"))

    def test_the_frames_go_through_the_satellite_s_path_at_its_doppler(self):
        heard = packet("QX0AA-9", b">On the air", ("WIDE1-1",))
        frames = (self.functions.due(0.0) + self.functions.heard(heard, 0.0)
                  + [self.functions.message("QX0AA-9", "Hi", 0.0), ("kiss", b"\x00not a frame")])
        self.assertEqual([function for function, _ in frames], ["beacon", "digipeating", "messages", "kiss"])
        # Coming closer at 7 km/s, the uplink leaves lower, so that the satellite hears it on its frequency.
        frequency, sent = aprsfunctions.through(self.link, frames, -7.0)
        self.assertAlmostEqual(frequency, 437_825_000 * orbits.SPEED_OF_LIGHT_KM_S / (orbits.SPEED_OF_LIGHT_KM_S + 7.0))
        self.assertAlmostEqual(frequency + orbits.doppler_hz(frequency, -7.0), 437_825_000, delta=1)
        self.assertGreater(aprsfunctions.through(self.link, frames, 7.0)[0], 437_825_000)
        self.assertEqual([(function, ax25.parse(frame).tnc2()) for function, frame in sent], [
            ("beacon", "QX0ST>APZRLK,ARISS:=3007.41S/12039.26W-"),
            ("messages", "QX0ST>APZRLK,ARISS::QX0AA-9  :Hi{1")])

    def test_checked_against_the_licence_s_bands_then_read_back(self):
        frequency, sent = aprsfunctions.through(self.link, self.functions.due(0.0), 5.0)
        ((_, frame),) = sent
        rate = transmit.Rate()
        self.assertEqual(transmit.check(STATION, True, frame, frequency, PLAN, rate, 0.0),
                         "its frequency lies outside the licence's bands")      # 2 m alone
        both = transmit.Station("QX0ST", ("2 m", "70 cm"))
        self.assertIsNone(transmit.check(both, True, frame, frequency, PLAN, rate, 0.0))
        decoded = afsk.AfskDemodulator().process(afsk.modulate([frame], afsk.AUDIO_RATE_HZ))
        self.assertEqual([one.tnc2() for one in decoded], ["QX0ST>APZRLK,ARISS:=3007.41S/12039.26W-"])

    @unittest.skipUnless(HAVE_SGP4, "the sgp4 module is missing (python3-sgp4, pip's satellites extra)")
    def test_a_pass_s_doppler_moves_the_uplink_from_below_to_above(self):
        # A fictitious satellite highest over a fictitious position at sea: rising, it comes closer and the
        # uplink leaves below its frequency; setting, above; at its highest, nearly on it.
        highest_s = 1_800_000_000.0
        propagator = orbits.propagator(satellite_sky.overhead(highest_s))
        observer = orbits.Observer(*satellite_sky.POSITION)
        frequencies = [aprsfunctions.through(self.link, [], propagator.look(observer, highest_s + offset_s)
                                             .range_rate_km_s)[0] - 437_825_000 for offset_s in (-240, 0, 240)]
        self.assertLess(frequencies[0], -5_000)
        self.assertLess(abs(frequencies[1]), 500)
        self.assertGreater(frequencies[2], 5_000)

    def test_the_satellites_plugin_shows_it_greyed(self):
        (function,) = satellites_plugin.PLUGIN.describe()["transmit"]
        self.assertEqual((function["id"], function["name"]), ("aprs_uplink", "APRS uplink"))
        self.assertEqual([one["label"] for one in function["settings"]], ["Satellite", "Uplink", "Path"])


if __name__ == "__main__":
    unittest.main()
