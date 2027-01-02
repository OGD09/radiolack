"""Tests for ACARS's plugin (radiolack/plugins/acars.py), on the test
modulators' blocks of fictitious aircraft, over both of its links."""

import json
import math
import unittest

import numpy as np

from radiolack.bandplan import PLANS, load_plan
from radiolack.plugins import acars
from radiolack.plugins.acars import CLASSIC, MISSING, PLUGIN, VDL2
from radiolack.plugins.core import Block as Samples
from radiolack.plugins.core import Output, Waiting, check_geometry, first_decoded
from radiolack.recordings import journal_line
from tests import acars_modulator, vdl2_modulator
from tests.acars_modulator import (Block, Scene, Transmission, cpdlc, level, position_group, position_report,
                                   route_group, vector_group, words)

RECEIVER_HZ = 2_400_000.0
RATE_HZ = CLASSIC.rate_hz
BLOCK_S = 0.1
BLOCK = round(BLOCK_S * RATE_HZ)
START_S = 1_800_000_000.0
CHANNEL_HZ = 131_725_000
VDL2_CHANNEL_HZ = 136_925_000
ADDRESS = 0xF01B44              # in the block that ICAO keeps for temporary ones
EUROPE = ((131_525_000, "ACARS"), (131_725_000, "ACARS"), (131_825_000, "ACARS"))
EUROPE_VDL2 = tuple((hz, "VDL Mode 2") for hz in range(136_675_000, 136_975_001, 25_000))


def down(number, text="TEST", more=False, block_id="1", registration=".QQ-TST", label="H1", **fields):
    """An aircraft's block: its message's number and letter, then its
    flight, before its text."""
    return Block(registration=registration, label=label, block_id=block_id, text=f"{number}XX0123{text}", more=more,
                 **fields)


def up(block_id, text="TEST", more=False, registration=".QQ-TST", label="C1", **fields):
    return Block(registration=registration, label=label, block_id=block_id, text=text, more=more, **fields)


class Radio:
    """Blocks given to a decoder as the plugins' core gives them, its clock
    going on from one to the next."""

    def __init__(self, recorded=False, **settings):
        self.decoder = PLUGIN.make(RECEIVER_HZ, {**PLUGIN.defaults(), **settings})
        self.recorded = recorded
        self.time_s = START_S
        self.lost_s = 0.0
        self.entities, self.messages, self.journal, self.frames = {}, [], [], []

    def note(self, output):
        for key, fields in (output or Output()).entities.items():
            self.entities.setdefault(key, {}).update(fields)
        for key, names in (output or Output()).cleared.items():
            for name in names:
                self.entities[key].pop(name, None)
        for name in ("messages", "journal", "frames"):
            getattr(self, name).extend(getattr(output or Output(), name))

    def set(self, **settings):
        """New settings, as the core changes the decoder."""
        self.note(self.decoder.finish())
        decoder = PLUGIN.make(RECEIVER_HZ, {**PLUGIN.defaults(), **settings})
        decoder.carry(self.decoder)
        self.decoder = decoder

    def wait(self, seconds):
        self.time_s += seconds
        self.lost_s += seconds
        self.note(self.decoder.idle(self.time_s, None))

    def give(self, samples, frequency_hz=CHANNEL_HZ, link=CLASSIC):
        channel, size = link.channel(frequency_hz), round(BLOCK_S * link.rate_hz)
        for start in range(0, len(samples), size):
            part = samples[start:start + size]
            self.time_s += len(part) / link.rate_hz
            self.note(self.decoder.process(Samples(
                part, link.rate_hz, frequency_hz, self.time_s, channel=channel, recorded=self.recorded,
                lost_s=0.0 if self.recorded else self.lost_s)))
            self.lost_s = 0.0

    def hear(self, *blocks, frequency_hz=CHANNEL_HZ):
        """Blocks one after another on a classic channel, 0.1 s apart."""
        for each in blocks:
            sent = Transmission(each, 600, 25.0, 200.0, 20.0)
            count = math.ceil((sent.end(RATE_HZ) + 2_400) / BLOCK) * BLOCK
            self.give(Scene(RATE_HZ, [sent], 5, count).block(0, count), frequency_hz)

    def hear_vdl2(self, *sent, frequency_hz=VDL2_CHANNEL_HZ):
        """Blocks of the aircraft at ``ADDRESS``, or whole frames, one after
        another on a VDL Mode 2 channel, a burst each."""
        for each in sent:
            self.give(burst(each), frequency_hz, VDL2)

    def texts(self):
        return [each["text"] for each in self.messages]


def burst(sent):
    """A VDL Mode 2 channel's samples, the burst of a block or of a frame
    among them."""
    if isinstance(sent, Block):
        sent = vdl2_modulator.carried(vdl2_modulator.Block(**vars(sent)), ADDRESS)
    sent = vdl2_modulator.Transmission([sent], 2_100, 25.0, 200.0, 20.0)
    size = round(BLOCK_S * VDL2.rate_hz)
    count = math.ceil((sent.end(VDL2.rate_hz) + 2 * size) / size) * size
    return vdl2_modulator.Scene(VDL2.rate_hz, [sent], 5, count).block(0, count)


class MessagesTest(unittest.TestCase):
    def test_an_aircraft_s_message_with_its_type_and_its_entity(self):
        radio = Radio()
        radio.hear(down("D07A", "#DFBTEST\r\nREPORT\x01", acknowledgement="K"))
        self.assertEqual(len(radio.messages), 1)
        fields = dict(radio.messages[0])
        level_db = fields.pop("level_db")
        self.assertAlmostEqual(level_db, 25 + 10 * math.log10(25_000), delta=1.0)
        self.assertAlmostEqual(fields.pop("received_s"), START_S + 0.13, delta=0.2)
        shown = {"sender": "aircraft", "kind": "Aircraft systems, flight data unit", "label": "H1",
                 "frequency_hz": CHANNEL_HZ, "link": "ACARS", "complete": True, "text": "#DFBTEST\nREPORT<SOH>",
                 "flight": "XX0123", "registration": "QQ-TST", "name_key": "QQ-TST"}
        self.assertEqual(fields, {"says": "QQ-TST, XX0123, from the aircraft, Aircraft systems, flight data unit: "
                                          "#DFBTEST<CR><LF>REPORT<SOH>", **shown})
        entity = dict(radio.entities["QQ-TST"])
        self.assertEqual((entity.pop("level_db"), entity.pop("messages"), entity.pop("retransmissions")),
                         (level_db, 1, 0))
        entity.pop("received_s")
        self.assertEqual(entity, shown)

    def test_the_ground_s_message_joins_its_aircraft_s_row(self):
        radio = Radio()
        radio.hear(down("M01A", label="5U"), up("K", "TEST WIND", acknowledgement="1"))
        self.assertEqual([each["says"] for each in radio.messages],
                         ["QQ-TST, XX0123, from the aircraft, Weather request: TEST",
                          "QQ-TST, from the ground, Cabin printer: TEST WIND"])
        entity = radio.entities["QQ-TST"]
        self.assertEqual((entity["messages"], entity["flight"], entity["text"]), (2, "XX0123", "TEST WIND"))

    def test_a_ground_station_s_broadcast_names_no_aircraft(self):
        radio = Radio()
        radio.hear(Block(registration="\0" * 7, label="SQ", block_id="\0", text="TEST STATION"),
                   Block(label="_\x7f", block_id="X", acknowledgement="1"))
        self.assertEqual([each["says"] for each in radio.messages],
                         ["No aircraft, from the ground, Ground station: TEST STATION",
                          "QQ-TST, from the ground, General response"])
        self.assertEqual(list(radio.entities), ["QQ-TST"])

    def test_a_label_that_no_public_source_names_shows_as_it_is(self):
        radio = Radio()
        radio.hear(down("M01A", label="5Z"), down("M02A", block_id="2", text="#ZZBTEST"))
        self.assertEqual([each["kind"] for each in radio.messages], ["Label 5Z", "Aircraft systems"])

    def test_a_text_too_short_for_a_number_and_a_flight_stays_whole(self):
        radio = Radio()
        radio.hear(Block(text="M01AXX", block_id="1"), Block(text="0123456789TEST", block_id="2"))
        self.assertEqual(radio.texts(), ["M01AXX", "0123456789TEST"])
        self.assertNotIn("flight", radio.messages[0])

    def test_a_retransmission_is_counted_and_not_shown_again(self):
        radio = Radio()
        radio.hear(down("M01A"))
        radio.wait(20)
        radio.hear(down("M01A"), frequency_hz=131_525_000)      # tried again on another channel
        radio.hear(down("M02A", block_id="2"))
        self.assertEqual(len(radio.messages), 2)
        entity = radio.entities["QQ-TST"]
        self.assertEqual((entity["messages"], entity["retransmissions"]), (2, 1))
        radio.wait(acars.REPEATED_S + 1)
        radio.hear(down("M01A"))        # the number came round again
        self.assertEqual(radio.entities["QQ-TST"]["messages"], 3)

    def test_an_answer_without_a_text_comes_round_again_sooner(self):
        radio = Radio()
        answer = Block(label="_\x7f", block_id="X", acknowledgement="1")
        radio.hear(answer, answer)
        radio.wait(acars.ANSWERED_S + 1)
        radio.hear(answer)
        self.assertEqual(len(radio.messages), 2)


class LinksTest(unittest.TestCase):
    """VDL Mode 2's messages beside classic ACARS's."""

    def test_a_vdl_mode_2_message_gives_its_link_and_its_aircraft_s_address(self):
        radio = Radio()
        radio.hear_vdl2(down("M01A", label="5U"), up("K", "GATE 12"))
        self.assertEqual([each["says"] for each in radio.messages],
                         ["QQ-TST, XX0123, from the aircraft, Weather request: TEST",
                          "QQ-TST, from the ground, Cabin printer: GATE 12"])
        entity = radio.entities["QQ-TST"]
        for each in (*radio.messages, entity):      # whichever end is the aircraft's
            self.assertEqual((each["frequency_hz"], each["link"], each["icao_address"]),
                             (VDL2_CHANNEL_HZ, "VDL Mode 2", "F01B44"))
        self.assertAlmostEqual(radio.messages[0]["received_s"], START_S + 0.05, delta=0.1)
        self.assertAlmostEqual(entity["level_db"], 25 + 10 * math.log10(25_000), delta=1.0)
        # A classic message gives no address, which its aircraft keeps.
        radio.hear(down("M02A", block_id="2"))
        self.assertEqual((radio.messages[-1]["link"], radio.messages[-1].get("icao_address")), ("ACARS", None))
        entity = radio.entities["QQ-TST"]
        self.assertEqual((entity["messages"], entity["link"], entity["icao_address"]), (3, "ACARS", "F01B44"))

    def test_a_message_goes_on_and_comes_again_over_the_other_link(self):
        radio = Radio()
        radio.hear_vdl2(down("D07A", "ONE ", True, "4"))
        radio.hear(down("D07B", "END", block_id="5"))
        radio.hear_vdl2(down("D07B", "END", block_id="5"))
        self.assertEqual(radio.texts(), ["ONE END"])
        self.assertEqual(radio.entities["QQ-TST"]["retransmissions"], 1)

    def test_a_message_told_late_gives_its_aircraft_s_flight_and_address_alone(self):
        radio = Radio()
        radio.hear_vdl2(down("D07A", "ONE ", True, "4"))
        radio.hear(up("K", "GATE 12"))
        radio.wait(acars.JOINED_S["aircraft"] + 1)
        self.assertEqual(radio.texts(), ["GATE 12", f"ONE {MISSING}"])
        entity = radio.entities["QQ-TST"]
        self.assertEqual((entity["text"], entity["link"], entity["flight"], entity["icao_address"]),
                         ("GATE 12", "ACARS", "XX0123", "F01B44"))

    def test_the_frames_without_an_acars_block_are_left_out(self):
        radio = Radio()
        radio.hear_vdl2(vdl2_modulator.Frame(control=0x01), vdl2_modulator.Frame(control=0xAF, data=b"\x82TEST"),
                        down("M01A"))
        self.assertEqual((radio.texts(), list(radio.entities)), (["TEST"], ["QQ-TST"]))

    def test_a_loss_and_a_recording_s_hole_end_the_burst_under_way(self):
        size = round(BLOCK_S * VDL2.rate_hz)
        samples = burst(down("M01A", "TEST " * 40))
        for recorded in (False, True):
            radio = Radio(recorded=recorded)
            radio.give(samples[:size], VDL2_CHANNEL_HZ, VDL2)
            radio.time_s += BLOCK_S
            radio.lost_s = BLOCK_S
            radio.give(samples[2 * size:], VDL2_CHANNEL_HZ, VDL2)
            with self.subTest(recorded=recorded):
                self.assertEqual(radio.messages, [])
                began_s = radio.time_s
                radio.hear_vdl2(down("M02A"))
                self.assertEqual(radio.texts(), ["TEST"])
                # Timed by the clock, the samples lost included.
                self.assertAlmostEqual(radio.messages[0]["received_s"], began_s + 0.05, delta=0.1)

    def test_a_channel_off_its_link_s_rate_waits(self):
        decoder = PLUGIN.make(2_345_678.0, PLUGIN.defaults())
        for link, frequency_hz, needed in ((CLASSIC, CHANNEL_HZ, "12 kS/s"), (VDL2, VDL2_CHANNEL_HZ, "42 kS/s")):
            with self.subTest(link=link.name), self.assertRaisesRegex(
                    Waiting, f"^its channel needs {needed}: choose another sample rate than 2.34568 MS/s$"):
                decoder.process(Samples(np.zeros(100, np.complex64), link.rate_hz * 1.001, frequency_hz, START_S,
                                        channel=link.channel(frequency_hz)))


class JoinTest(unittest.TestCase):
    def test_an_aircraft_s_blocks_are_joined_by_their_letters_in_any_order(self):
        for places in ((0, 1, 2), (2, 0, 1)):
            blocks = [down("D07A", "ONE ", True, "4"), down("D07B", "TWO ", True, "5"), down("D07C", "END", False, "6")]
            radio = Radio()
            radio.hear(*(blocks[place] for place in places))
            with self.subTest(places=places):
                self.assertEqual([(each["text"], each["complete"]) for each in radio.messages],
                                 [("ONE TWO END", True)])
                self.assertEqual(json.loads(radio.frames[0])["blocks"], 3)
                self.assertEqual(radio.entities["QQ-TST"]["messages"], 1)

    def test_an_aircraft_s_message_that_lacks_a_block_shows_incomplete_once_waited_for(self):
        first, second, last = (down("D07A", "ONE ", True, "4"), down("D07B", "TWO ", True, "5"),
                               down("D07C", "END", False, "6"))
        for heard, text in (((first, last), f"ONE {MISSING}END"), ((last,), f"{MISSING}END"),
                            ((first,), f"ONE {MISSING}"), ((second,), f"{MISSING}TWO {MISSING}")):
            radio = Radio()
            radio.hear(*heard)
            with self.subTest(text=text):
                radio.wait(600)
                self.assertEqual(radio.messages, [])
                radio.wait(100)
                self.assertEqual([(each["text"], each["complete"]) for each in radio.messages], [(text, False)])
                self.assertIn(", incomplete: ", radio.messages[0]["says"])

    def test_a_message_told_late_leaves_a_later_one_as_its_aircraft_s_latest(self):
        radio = Radio()
        radio.hear(down("D07A", "ONE ", True, "4"), down("M08A", "LATER", block_id="5"))
        radio.wait(700)
        self.assertEqual(radio.texts(), ["LATER", f"ONE {MISSING}"])
        aircraft = radio.entities["QQ-TST"]
        self.assertEqual((aircraft["text"], aircraft["complete"], aircraft["messages"]), ("LATER", True, 2))
        radio.hear(down("M09A", "LAST", block_id="6"))
        self.assertEqual(radio.entities["QQ-TST"]["text"], "LAST")
        # The ground's, whole while the aircraft's was under way: the flight that only the aircraft's names stays.
        radio = Radio()
        radio.hear(down("D07A", "ONE ", True, "4"), up("K", "GATE 12"), down("D07B", "TWO", block_id="5"))
        aircraft = radio.entities["QQ-TST"]
        self.assertEqual((aircraft["text"], aircraft["sender"], aircraft["flight"]), ("GATE 12", "ground", "XX0123"))

    def test_two_aircraft_s_blocks_do_not_mix(self):
        radio = Radio()
        radio.hear(down("D07A", "ONE ", True), down("D07A", "UNE ", True, registration=".QQ-ABC"),
                   down("D07B", "END", registration=".QQ-ABC"), down("D07B", "FIN"))
        self.assertEqual([(each["registration"], each["text"]) for each in radio.messages],
                         [("QQ-ABC", "UNE END"), ("QQ-TST", "ONE FIN")])

    def test_the_ground_s_blocks_are_joined_by_identifiers_that_follow_each_other(self):
        radio = Radio()
        radio.hear(up("V", "ONE ", True), up("W", "TWO ", True), up("A", "END"))
        self.assertEqual(radio.texts(), ["ONE TWO END"])

    def test_the_ground_s_blocks_are_never_joined_over_a_gap(self):
        radio = Radio()
        radio.hear(up("C", "ONE ", True), up("E", "OTHER"))
        self.assertEqual([(each["text"], each["complete"]) for each in radio.messages],
                         [(f"ONE {MISSING}", False), ("OTHER", True)])
        radio.hear(up("F", "LAST ", True))
        radio.wait(acars.JOINED_S["ground"] + 1)
        self.assertEqual(radio.texts()[2:], [f"LAST {MISSING}"])

    def test_a_recording_s_end_ends_the_message_under_way_and_new_settings_do_not(self):
        for recorded, texts in ((True, [f"ONE {MISSING}"]), (False, [])):
            radio = Radio(recorded=recorded)
            radio.hear(down("D07A", "ONE ", True))
            radio.note(radio.decoder.finish())
            with self.subTest(recorded=recorded):
                self.assertEqual(radio.texts(), texts)
        radio.set(f131525=False)
        radio.hear(down("D07B", "END"))
        self.assertEqual(radio.texts(), ["ONE END"])


class SamplesTest(unittest.TestCase):
    def test_a_loss_drops_the_block_under_way_alone(self):
        sent = Transmission(down("M01A", "TEST " * 20), 600, 25.0)
        count = math.ceil((sent.end(RATE_HZ) + 2_400) / BLOCK) * BLOCK
        samples = Scene(RATE_HZ, [sent], 5, count).block(0, count)
        radio = Radio()
        radio.give(samples[:2 * BLOCK])
        radio.time_s += 0.1
        radio.lost_s = 0.1
        radio.give(samples[3 * BLOCK:])
        self.assertEqual(radio.messages, [])
        radio.hear(down("M02A"))
        self.assertEqual(radio.texts(), ["TEST"])
        # Timed by the clock, the samples lost included.
        self.assertAlmostEqual(radio.messages[0]["received_s"], radio.time_s - 0.5, delta=0.3)

    def test_a_recording_s_hole_ends_the_block_and_its_times_date_the_messages(self):
        radio = Radio(recorded=True)
        radio.hear(down("M01A"))
        radio.time_s += 3600
        radio.hear(down("M02A"))
        self.assertAlmostEqual(radio.messages[1]["received_s"] - radio.messages[0]["received_s"], 3600.5, delta=1.0)

    def test_the_channels_of_the_fake_sky_give_its_messages_once(self):
        traffic, radio = acars_modulator.Traffic(), Radio()
        count = round(2 * acars_modulator.TRAFFIC_S * RATE_HZ)
        noise = np.random.default_rng(1).normal(0, math.sqrt(0.5), (3, 2, count))
        for place, offset_hz in enumerate((-200_000, 0, 100_000)):
            # Each channel's own part of the sky: the others lie beyond the rate.
            only = acars_modulator.Traffic()
            only.sent = [each for each in traffic.sent if abs(each[1].offset_hz - offset_hz) < 1_000]
            for _, each in only.sent:
                each.offset_hz -= offset_hz
            samples = only.samples(0.0, RATE_HZ, count, 1.0) + noise[place, 0] + 1j * noise[place, 1]
            radio.time_s, radio.lost_s = START_S, 0.0
            radio.give(samples.astype(np.complex64), CHANNEL_HZ + offset_hz)
        self.assertEqual(sorted(radio.texts()), sorted([
            "", "", "TEST WEATHER REQUEST", "#DFBTEST REPORT PART ONE\nTEST REPORT PART TWO",
            "TEST WIND 270/45\nGATE 12", "TEST STATION", "ZZAAZZBB12140268", acars_modulator.POSITION,
            *acars_modulator.SAID]))
        self.assertEqual([(each["phrases"], each.get("answers")) for each in radio.messages if "phrases" in each], [
            (["CLIMB TO AND MAINTAIN FL350", "REPORT LEVEL FL350"], None),
            (["WILCO"], "CLIMB TO AND MAINTAIN FL350 / REPORT LEVEL FL350"),
            (["PAN PAN PAN", "DESCENDING TO FL100"], None),
            (["CLIMB TO AND MAINTAIN FL370", "REPORT LEVEL FL370"], None),
            (["WILCO"], "CLIMB TO AND MAINTAIN FL370 / REPORT LEVEL FL370")])


class PositionsTest(unittest.TestCase):
    """The position reports to air traffic control (tests/test_acars_adsc.py
    reads their layout)."""

    def position(self, radio, number, groups, label="B6", before="", registration="QQ-TST", **fields):
        radio.hear(down(f"L{number:02}A", before + position_report(registration, groups), label=label,
                        block_id=str(number % 10), **fields))
        return radio.messages[-1]

    def test_a_position_report_places_its_aircraft_and_its_way(self):
        radio = Radio()
        past_hour_s = (radio.time_s - 60) % 3600
        said = {"latitude": 45.62, "longitude": -34.35, "altitude_ft": 37_000, "track_deg": 287.0, "speed_kt": 468.0,
                "next_latitude": 46.5, "next_longitude": -40.0}
        message = self.position(radio, 1, [
            position_group(45.62, -34.35, 37_000, past_hour_s), vector_group(287, 468),
            route_group((46.5, -40.0, 37_000), 1740, (47.0, -50.0, 38_000))])
        entity, sent = radio.entities["QQ-TST"], json.loads(radio.frames[-1])["position"]
        for fields in (message, entity):
            for name, value in said.items():
                self.assertAlmostEqual(fields[name], value, delta=0.05 if name == "track_deg" else 1e-4)
            self.assertAlmostEqual(fields["next_s"] - fields["position_s"], 1740, delta=0.01)
            self.assertAlmostEqual(fields["position_s"], message["received_s"] - 60, delta=2)
            self.assertNotIn("emergency", fields)
        [line] = entity["geometry"]
        check_geometry(entity["geometry"])
        self.assertEqual((line["kind"], line["points"][0], len(line["points"])),
                         ("line", [entity["latitude"], entity["longitude"]], 3))
        self.assertEqual((message["kind"], entity["shape"]), ("Position report", "large"))
        self.assertNotIn("geometry", message)
        self.assertEqual((sent["latitude"], sent["altitude_ft"], sent["emergency"], len(sent["route"])),
                         (entity["latitude"], 37_000, False, 2))
        self.assertTrue(sent["time"].endswith("Z") and sent["next_time"].endswith("Z"))
        self.assertIn("ADS.QQ-TST", message["text"])            # as received

    def test_the_next_report_replaces_the_whole_of_the_one_before(self):
        radio = Radio()
        self.position(radio, 1, [position_group(45, -30, 37_000, 0), vector_group(287, 468),
                                 route_group((46.5, -40.0, 37_000), 1740, (47.0, -50.0, 38_000))])
        self.position(radio, 2, [position_group(46, -31, 38_000, 60, number=9)])
        entity = radio.entities["QQ-TST"]
        self.assertAlmostEqual(entity["latitude"], 46, places=3)
        self.assertEqual((entity["altitude_ft"], entity["emergency"]), (38_000, True))
        for name in ("track_deg", "speed_kt", "next_latitude", "next_longitude", "next_s", "geometry"):
            self.assertNotIn(name, entity)
        # Another message leaves the aircraft where it was, and so do new settings.
        radio.set(only="QQ-TST")
        radio.hear(down("M03A", "TEST", block_id="3"))
        self.assertAlmostEqual(radio.entities["QQ-TST"]["latitude"], 46, places=3)

    def test_the_row_names_a_report_while_it_is_its_aircraft_s_latest_message(self):
        radio = Radio()
        here = [position_group(45, -30, 37_000, 0)]
        self.assertNotIn("report", self.position(radio, 1, here))               # its message says it by its fields
        self.assertEqual(radio.entities["QQ-TST"]["report"], acars.POSITION)
        radio.hear(down("M02A", "ZZAAZZBB1214", label="QQ", block_id="2"))
        self.assertEqual(radio.entities["QQ-TST"]["report"], "off")
        radio.set(only="QQ-TST")
        radio.hear(down("M03A", "TEST", block_id="3"))
        entity = radio.entities["QQ-TST"]
        self.assertNotIn("report", entity)
        self.assertEqual((entity["text"], entity["latitude"], entity["off_time"]), ("TEST", 45.0, "12:14"))

    def test_a_report_told_late_is_not_named_on_the_row(self):
        radio = Radio()
        text = position_report("QQ-TST", [position_group(45, -30, 37_000, 0)])
        radio.hear(down("L01A", text[:20], more=True, label="B6"))
        radio.hear(down("M02A", "TEST", block_id="2"))
        radio.hear(down("L01B", text[20:], block_id="3", label="B6"))
        self.assertEqual(radio.messages[-1]["latitude"], 45.0)
        entity = radio.entities["QQ-TST"]
        self.assertEqual((entity["text"], entity["latitude"]), ("TEST", 45.0))  # placed, its latest message another
        self.assertNotIn("report", entity)

    def test_a_flight_management_computer_s_message_carries_one_too(self):
        for number, before in enumerate(("#M1B", "#M1B/B6 ", "")):
            with self.subTest(before=before):
                here = [position_group(45, -30, 37_000, 0)]
                message = self.position(Radio(), number, here, label="H1", before=before)
                self.assertEqual(message["latitude"], 45.0)

    def test_what_is_no_report_of_its_own_aircraft_places_nothing(self):
        here = [position_group(45, -30, 37_000, 0)]
        for why, fields in {"another aircraft's": {"registration": "QQ-ABC"}, "another label": {"label": "5U"},
                            "an address before it": {"before": "#M1B"}}.items():
            with self.subTest(why=why):
                radio = Radio()
                self.assertNotIn("latitude", self.position(radio, 1, here, **fields))
                self.assertNotIn("latitude", radio.entities["QQ-TST"])
                self.assertIsNone(json.loads(radio.frames[-1])["position"])
        radio = Radio()
        radio.hear(up("K", position_report("QQ-TST", here), label="B6"))        # from the ground
        self.assertNotIn("latitude", radio.messages[-1])


class ExchangesTest(unittest.TestCase):
    """What controllers and pilots say (tests/test_acars_cpdlc.py reads the
    phrases)."""

    def ask(self, radio, block_id="K", number=12, registration="QQ-TST", label="AA", before="", **fields):
        radio.hear(up(block_id, before + cpdlc(registration, [(20, level(350)), (129, level(350))], number, **fields),
                      label=label))
        return radio.messages[-1]

    def answer(self, radio, number, phrases, label="BA", before="", **fields):
        radio.hear(down(f"L{number:02}A", before + cpdlc("QQ-TST", phrases, number, **fields), label=label,
                        block_id=str(number % 10)))
        return radio.messages[-1]

    def test_a_clearance_its_answer_and_their_aircraft(self):
        radio = Radio()
        asked = self.ask(radio)
        self.assertEqual((asked["kind"], asked["phrases"]),
                         ("Controllers' message", ["CLIMB TO AND MAINTAIN FL350", "REPORT LEVEL FL350"]))
        self.assertIn("AT1.QQ-TST", asked["text"])             # as received
        self.assertNotIn("answers", asked)
        answered = self.answer(radio, 3, [(0, "")], answers=12)
        self.assertEqual((answered["kind"], answered["phrases"], answered["answers"]),
                         ("Pilots' message", ["WILCO"], "CLIMB TO AND MAINTAIN FL350 / REPORT LEVEL FL350"))
        entity = radio.entities["QQ-TST"]
        self.assertEqual((entity["phrases"], entity["answers"]), (answered["phrases"], answered["answers"]))
        self.assertEqual(json.loads(radio.frames[-1])["cpdlc"], {
            "kind": "AT1", "number": 3, "answers": 12, "time": None,
            "phrases": [{"number": "dM0", "words": "WILCO"}]})
        self.assertIn(", from the aircraft, Pilots' message, WILCO: /", answered["says"])
        # The next message leaves nothing of it on the aircraft's row.
        radio.hear(down("M04A", "TEST", block_id="4"))
        for name in ("phrases", "answers", "urgent"):
            self.assertNotIn(name, radio.entities["QQ-TST"])

    def test_a_call_for_help(self):
        radio = Radio()
        self.assertEqual(self.answer(radio, 1, [(56, ""), (61, level(100))])["urgent"], ["MAYDAY MAYDAY MAYDAY"])
        self.assertEqual(radio.entities["QQ-TST"]["urgent"], ["MAYDAY MAYDAY MAYDAY"])
        self.assertNotIn("urgent", self.answer(radio, 2, [(58, "")]))
        self.assertNotIn("urgent", radio.entities["QQ-TST"])

    def test_an_answer_whose_question_never_came_names_none(self):
        radio = Radio()
        self.ask(radio)
        self.assertNotIn("answers", self.answer(radio, 3, [(0, "")], answers=13))
        self.answer(radio, 12, [(6, level(370))])               # the aircraft's own number 12, not the ground's
        self.assertTrue(self.answer(radio, 4, [(0, "")], answers=12)["answers"].startswith("CLIMB"))

    def test_each_centre_numbers_its_own_from_the_connection_on(self):
        radio = Radio()
        self.ask(radio)
        self.assertNotIn("answers", self.answer(radio, 3, [(0, "")], answers=12, ground="ZZYYCAA"))
        self.assertIn("answers", self.answer(radio, 4, [(0, "")], answers=12))
        self.answer(radio, 5, [], kind="CC1", ground="ZZYYCAA")
        self.assertIn("answers", self.answer(radio, 6, [(0, "")], answers=12))
        self.answer(radio, 7, [], kind="CC1")           # connected again: its numbers begin again
        self.assertNotIn("answers", self.answer(radio, 8, [(0, "")], answers=12))

    def test_new_settings_keep_the_questions_and_an_hour_without_a_message_forgets_them(self):
        radio = Radio()
        self.ask(radio)
        radio.set(only="QQ-TST")
        self.assertIn("answers", self.answer(radio, 3, [(0, "")], answers=12))
        radio.wait(3700)
        self.assertNotIn("answers", self.answer(radio, 4, [(0, "")], answers=12))

    def test_a_message_told_late_leaves_the_row_as_it_is(self):
        radio = Radio()
        text = cpdlc("QQ-TST", [(56, "")])
        radio.hear(down("L01A", text[:20], more=True, label="BA"))
        radio.hear(down("M02A", "TEST", block_id="2"))
        radio.hear(down("L01B", text[20:], block_id="3", label="BA"))
        self.assertTrue(radio.messages[-1]["urgent"])
        self.assertEqual(radio.entities["QQ-TST"]["text"], "TEST")
        self.assertNotIn("phrases", radio.entities["QQ-TST"])

    def test_a_management_computer_s_message_and_a_connection_s(self):
        radio = Radio()
        self.assertIn("phrases", self.ask(radio, label="H1", before="- #M1"))
        self.assertIn("phrases", self.ask(radio, "M", label="H1", before="- #M1/AA "))
        self.assertIn("answers", self.answer(radio, 5, [(0, "")], label="H1", before="#M1B/BA ", answers=12))
        self.assertEqual(self.answer(radio, 6, [], kind="CC1")["phrases"], ["CONNECTION CONFIRMED"])

    def test_what_is_no_message_of_its_own_aircraft_stays_text(self):
        for why, fields in {"another aircraft's": {"registration": "QQ-ABC"}, "another label": {"label": "C1"}}.items():
            with self.subTest(why=why):
                radio = Radio()
                self.assertNotIn("phrases", self.ask(radio, **fields))
                self.assertIsNone(json.loads(radio.frames[-1])["cpdlc"])

    def test_control_characters_show_by_their_names(self):
        radio = Radio()
        said = self.answer(radio, 1, [(67, words("TEST\r\nONE", 1, 256))])
        self.assertEqual(said["phrases"], ["TEST<CR><LF>ONE"])


class ReportsTest(unittest.TestCase):
    """The out, off, on and in times."""

    def report(self, radio, number, label, text, **fields):
        """A report heard, then its aircraft's flight as it stands."""
        radio.hear(down(f"M{number:02}A", text, label=label, block_id=str(number % 10), **fields))
        entity = radio.entities["QQ-TST"]
        return {name: entity[name] for name in ("departure", "destination", *(f"{each}_time" for each in acars.EVENTS))
                if name in entity}

    def test_a_report_says_its_event_its_time_and_its_route_and_keeps_its_text(self):
        radio = Radio()
        for number, (label, event, kind) in enumerate(
                (("QP", "out", "Out"), ("QQ", "off", "Off"), ("QR", "on", "On"), ("QS", "in", "In"))):
            self.report(radio, number, label, f"ZZAAZZBB12{number}2 0276")
            message, sent = radio.messages[-1], json.loads(radio.frames[-1])
            told = {"event": event, "event_time": f"12:{number}2", "departure": "ZZAA", "destination": "ZZBB"}
            with self.subTest(label=label):
                self.assertEqual({name: message[name] for name in told}, told)
                self.assertEqual({name: sent[name] for name in told}, told)
                self.assertEqual((message["kind"], message["text"]), (kind, f"ZZAAZZBB12{number}2 0276"))
        entity = radio.entities["QQ-TST"]
        self.assertEqual([entity[f"{each}_time"] for each in acars.EVENTS], ["12:02", "12:12", "12:22", "12:32"])
        self.assertEqual((entity["departure"], entity["destination"]), ("ZZAA", "ZZBB"))
        self.assertNotIn("event", entity)

    def test_what_is_not_laid_out_as_a_report_stays_text(self):
        radio = Radio()
        for number, (label, text) in enumerate((
                ("QQ", "ZZAAZZBB    0276"), ("QQ", "ZZAAZZBB2460"), ("QQ", "ZZAAZZBB1260"), ("QQ", "ZZAA1214"),
                ("QQ", "zzaaZZBB1214"), ("QQ", ""), ("QA", "ZZAA1214"), ("QF", "ZZAAZZBB1214"),
                ("5Z", "ZZAAZZBB1214"))):
            with self.subTest(label=label, text=text):
                self.assertEqual(self.report(radio, number, label, text), {})
                self.assertNotIn("event", radio.messages[-1])
                self.assertIsNone(json.loads(radio.frames[-1])["event"])
        radio.hear(up("K", "ZZAAZZBB1214", label="QQ"))         # from the ground
        self.assertNotIn("event", radio.messages[-1])

    def test_a_flight_s_times_leave_with_the_next_one(self):
        radio = Radio()
        route = {"departure": "ZZAA", "destination": "ZZBB"}
        self.report(radio, 1, "QP", "ZZAAZZBB1202")
        self.assertEqual(self.report(radio, 2, "QQ", "ZZAAZZBB1214"),
                         {**route, "out_time": "12:02", "off_time": "12:14"})
        # The gate's time corrected: what followed it is no longer known.
        self.assertEqual(self.report(radio, 3, "QP", "ZZAAZZBB1230"), {**route, "out_time": "12:30"})
        self.report(radio, 4, "QR", "ZZAAZZBB1352")
        # One known sent once more changes nothing.
        self.assertEqual(self.report(radio, 5, "QP", "ZZAAZZBB1230"),
                         {**route, "out_time": "12:30", "on_time": "13:52"})
        # The way back, whose gate report was missed.
        self.assertEqual(self.report(radio, 6, "QQ", "ZZBBZZAA1500"),
                         {"departure": "ZZBB", "destination": "ZZAA", "off_time": "15:00"})
        self.report(radio, 7, "QS", "ZZBBZZAA1630")
        # The same route again: an arrival known, a departure begins another flight.
        self.assertEqual(self.report(radio, 8, "QQ", "ZZBBZZAA1900"),
                         {"departure": "ZZBB", "destination": "ZZAA", "off_time": "19:00"})

    def test_new_settings_keep_a_flight_and_an_hour_without_a_message_forgets_it(self):
        radio = Radio()
        self.report(radio, 1, "QP", "ZZAAZZBB1202")
        radio.set(only="QQ-TST")
        self.assertIn("out_time", self.report(radio, 2, "QQ", "ZZAAZZBB1214"))
        radio.wait(acars.AIRCRAFT_S)
        radio.entities.clear()                                  # as the core does
        self.assertNotIn("out_time", self.report(radio, 3, "QR", "ZZAAZZBB1352"))

    def test_a_report_told_late_changes_nothing(self):
        leg = acars._Leg(("XX0123", "ZZAA", "ZZBB"), {"off": "12:14"}, START_S)
        decoder, output = Radio().decoder, Output(entities={"QQ-TST": {}})
        decoder._legs["QQ-TST"] = leg
        late = acars.Message(START_S - 60, CHANNEL_HZ, 0.0, "aircraft", "QQ-TST", "XX0123", "M01A", "QP", "",
                             "ZZAAZZBB1202")
        decoder._follow(late, late.report, output)
        self.assertEqual((leg.times, output.entities, output.cleared), ({"off": "12:14"}, {"QQ-TST": {}}, {}))


class OnlyTest(unittest.TestCase):
    def test_the_others_are_dropped_as_they_are_decoded(self):
        radio = Radio(only="QQTST")
        radio.hear(down("M01A"), down("M02A", registration=".QQ-ABC"),
                   Block(registration="\0" * 7, label="SQ", block_id="\0", text="TEST STATION"))
        self.assertEqual((len(radio.messages), list(radio.entities), len(radio.journal), len(radio.frames)),
                         (1, ["QQ-TST"], 1, 1))

    def test_new_settings_drop_the_messages_under_way_and_the_counts(self):
        radio = Radio()
        radio.hear(down("D07A", "ONE ", True, registration=".QQ-ABC"), down("M01A"))
        radio.set(only="QQ-TST")
        radio.wait(700)
        self.assertEqual(radio.texts(), ["TEST"])
        radio.hear(down("M02A"))
        self.assertEqual(radio.entities["QQ-TST"]["messages"], 2)

    def test_the_setting_is_written_alike_and_refuses_the_rest(self):
        only = next(each for each in PLUGIN.settings if each.key == "only")
        self.assertEqual(only.checked(" .qq-tst, QQABC,,QQ-TST "), "QQ-TST, QQABC")
        self.assertEqual(only.checked(" "), "")
        for text in ("QQ-TSTXYZ", "QQ TST", "---", "QQ_TST"):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "is not a registration"):
                only.checked(text)

    def test_what_new_settings_still_show(self):
        shown = {"registration": "QQ-TST", "text": "TEST"}
        for only, expected in (("", shown), ("QQTST", shown), ("QQ-ABC", None)):
            self.assertEqual(acars.still_shown(shown, {"only": only}), expected)
        self.assertIsNone(acars.still_shown({"text": "TEST"}, {"only": "QQ-ABC"}))


class OutputsTest(unittest.TestCase):
    def test_the_saved_journal_and_the_json_output(self):
        radio = Radio()
        radio.hear(down("M01A", "TEST\r\nONE", label="5U"),
                   Block(registration="\0" * 7, label="SQ", block_id="\0", text="TEST STATION"))
        time_s, line = radio.journal[0]
        self.assertEqual(line, "131.725 MHz, QQ-TST, XX0123, from the aircraft, Weather request: TEST<CR><LF>ONE")
        self.assertTrue(journal_line(time_s, line).endswith(line + "\n") or line in journal_line(time_s, line))
        frame, broadcast = (json.loads(each) for each in radio.frames)
        self.assertRegex(frame.pop("time"), r"^2027-01-15T08:00:00\.\d{3}Z$")
        frame.pop("level_db")
        self.assertEqual(frame, {
            "frequency_hz": CHANNEL_HZ, "link": "ACARS", "sender": "aircraft", "registration": "QQ-TST",
            "icao_address": None, "flight": "XX0123", "number": "M01A", "label": "5U", "sublabel": None,
            "type": "Weather request", "acknowledgement": None, "blocks": 1, "complete": True, "text": "TEST\r\nONE",
            "event": None, "event_time": None, "departure": None, "destination": None, "position": None,
            "cpdlc": None})
        self.assertEqual((broadcast["registration"], broadcast["flight"], broadcast["number"]), (None, None, None))
        self.assertEqual(acars.json_lines(["{}", "[]"]), b"{}\n[]\n")
        radio.hear_vdl2(up("K", "GATE 12"))
        self.assertEqual(radio.journal[-1][1],
                         "136.925 MHz, VDL Mode 2, QQ-TST, from the ground, Cabin printer: GATE 12")
        frame = json.loads(radio.frames[-1])
        self.assertEqual((frame["frequency_hz"], frame["link"], frame["icao_address"]),
                         (VDL2_CHANNEL_HZ, "VDL Mode 2", "F01B44"))


def chosen(changes, planned):
    """What its settings choose among a plan's frequencies: the frequencies
    of each link, in the order that they are decoded."""
    channels = PLUGIN.channels_for({**PLUGIN.defaults(), **changes}, planned)
    return {link: [round(each.frequency_hz) for each in channels if each.label == link] for link in acars.LINKS}


class ChannelsTest(unittest.TestCase):
    def test_every_plan_s_channels_have_a_box_under_their_link(self):
        ticked = {setting.key: True for _, _, setting in acars.BOXES}
        named = set()
        for plan in PLANS:
            planned = load_plan(plan).decoder_frequencies("acars")
            with self.subTest(plan=plan):
                self.assertEqual({(hz, link) for link, each in chosen(ticked, planned).items() for hz in each},
                                 set(planned))
                offered = PLUGIN.offered(PLUGIN.defaults(), planned)
                self.assertEqual(offered, {setting.key: () for link, hz, setting in acars.BOXES
                                           if (hz, link.name) not in planned})
                named |= set(planned)
        self.assertEqual(named, {(hz, link.name) for link, hz, _ in acars.BOXES})

    def test_its_settings_choose_its_channels(self):
        classic, vdl2 = [131_525_000, 131_725_000, 131_825_000], list(range(136_975_000, 136_849_999, -25_000))
        for changes, expected, expected_vdl2 in (
                ({}, classic, vdl2),                                # the first six of VDL Mode 2's, from the top
                ({"f131525": False, "f136975": False}, classic[1:], vdl2[1:]),
                ({"f136675": True, "f136825": True}, classic, [*vdl2, 136_825_000, 136_675_000]),
                ({"free_hz": 131_125_000}, [131_125_000, *classic], [131_125_000, *vdl2]),     # both ways, first
                ({"free_hz": 131_725_000}, [131_725_000, 131_525_000, 131_825_000], [131_725_000, *vdl2]),
                ({"free_hz": 136_850_000}, [136_850_000, *classic], [136_850_000, *vdl2[:-1]])):
            with self.subTest(changes=changes):
                self.assertEqual(chosen(changes, EUROPE + EUROPE_VDL2),
                                 {"ACARS": expected, "VDL Mode 2": expected_vdl2})
        self.assertEqual(chosen({"free_hz": 130_025_000}, ()), {"ACARS": [130_025_000], "VDL Mode 2": [130_025_000]})

    def test_a_reserved_receiver_holds_the_most_channels(self):
        asia = tuple((hz, "ACARS") for hz in (128_800_000, 131_450_000, 131_550_000, 131_725_000, 131_850_000))
        six = tuple(range(136_850_000, 136_975_001, 25_000))
        every = {setting.key: True for _, _, setting in acars.BOXES}
        for changes, planned, centre_hz, held in (
                ({}, EUROPE + EUROPE_VDL2, 131_875_000, (131_525_000, 131_725_000, 131_825_000)),
                ({}, asia, 131_900_000, (131_450_000, 131_550_000, 131_725_000, 131_850_000)),
                ({"free_hz": 131_475_000}, EUROPE, 131_875_000, (131_475_000, 131_525_000, 131_725_000, 131_825_000)),
                ({"free_hz": 129_125_000}, (), 129_175_000, (129_125_000,)),
                ({"band": "136"}, EUROPE + EUROPE_VDL2, 137_025_000, six),
                ({"band": "136", **every}, EUROPE + EUROPE_VDL2, 137_025_000, six),    # the others left out
                # Heard both ways, the frequency typed takes the place of two.
                ({"band": "136", "free_hz": 136_700_000}, EUROPE_VDL2, 137_025_000, (136_700_000, *six[2:])),
                ({"band": "136", "free_hz": 129_125_000}, EUROPE_VDL2, 137_025_000, six),
                ({"band": "136", "free_hz": 129_125_000}, EUROPE, 129_175_000, (129_125_000,))):
            with self.subTest(changes=changes, planned=planned):
                settings = {**PLUGIN.defaults(), **changes}
                reservation = PLUGIN.reservation(settings, planned)
                self.assertEqual((reservation.centre_hz, reservation.channels_hz), (centre_hz, held))
                for each in held:
                    self.assertTrue(9_500 < centre_hz - each <= 0.45 * reservation.rates_hz[0] - 9_500)
                self.assertEqual(reservation.min_bandwidth_hz, 2 * (centre_hz - held[0] + 9_500))
                decoded = first_decoded(each for each in PLUGIN.channels_for(settings, planned)
                                        if each.frequency_hz in held)
                self.assertEqual({each.frequency_hz for each in decoded}, set(held))

    def test_a_reservation_s_label_names_its_channels(self):
        americas = tuple((hz, "VDL Mode 2") for hz in (136_850_000, 136_900_000, 136_925_000, 136_950_000, 136_975_000))
        for band, planned, label in (("131", EUROPE, "131.525, 131.725 and 131.825 MHz"),
                                     ("136", EUROPE_VDL2, "136.850 to 136.975 MHz"),
                                     ("136", americas, "136.850 and 136.900 to 136.975 MHz"),
                                     ("136", EUROPE_VDL2[-2:], "136.950 and 136.975 MHz"),
                                     ("136", EUROPE_VDL2[-1:], "136.975 MHz")):
            with self.subTest(band=band, label=label):
                self.assertEqual(PLUGIN.reservation({**PLUGIN.defaults(), "band": band}, planned).label, label)

    def test_a_reservation_without_a_channel_says_why(self):
        for changes, planned, why in (
                ({}, (), "no channel to decode: tick one of the band plan's"),
                ({"band": "136"}, EUROPE, "no channel to decode at 136 MHz, VDL Mode 2: choose another Band"),
                ({}, EUROPE_VDL2, "no channel to decode at 131 MHz, ACARS: choose another Band")):
            with self.subTest(why=why), self.assertRaisesRegex(
                    ValueError, f"^ACARS cannot reserve the receiver: {why}"):
                PLUGIN.reservation({**PLUGIN.defaults(), **changes}, planned)


class DeclarationTest(unittest.TestCase):
    def test_it_is_private_never_suggested_nor_transmitted(self):
        self.assertEqual((PLUGIN.family, PLUGIN.suggested, PLUGIN.transmit), ("private", {}, ()))
        self.assertEqual((PLUGIN.views, PLUGIN.journal_name), (("journal", "table", "map"), "Messages"))


if __name__ == "__main__":
    unittest.main()
