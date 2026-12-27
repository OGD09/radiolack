"""Tests for NAVTEX's plugin (radiolack/plugins/navtexplugin.py), on the
test modulator's broadcasts of fictitious messages."""

import dataclasses
import json
import unittest
from unittest import mock

import numpy as np

from radiolack.bandplan import PLANS, load_plan
from radiolack.plugins import navtex, navtexplugin
from radiolack.plugins.core import Block, ChannelInput, Output
from radiolack.plugins.navtexplugin import PLUGIN, Station, better, plainly_differs
from radiolack.recordings import journal_line
from radiolack.sky import Sky
from tests.navtex_modulator import Message, Scene, Transmission

RATE_HZ = navtexplugin.RATE_HZ
BLOCK = 1_200
START_S = 1_800_000_000.0
BUOY = Message("S", "A", 12, "TEST BUOY UNLIT\r\n45-12.3S 120-04.5W.\r\nWIDE BERTH REQUESTED.")
GALE = Message("S", "B", 3, "TEST GALE\r\nSEA ROUGH.")
SEA = (-45.0, -120.0)           # a fictitious antenna, far out at sea
# Fictitious stations around it.
STATIONS = (Station(518_000, "S", "Far Shoal", "Nowhere", -20.0, -120.0, "English"),
            Station(518_000, "S", "Port Alder", "Nowhere", -44.0, -121.0, "English"),
            Station(490_000, "S", "Skerry Point", "Nowhere", -45.5, -120.0, "English"),
            Station(518_000, "T", "Sandholm", "Nowhere", -45.0, -120.1, "English"))


def sky(position):
    return Sky(position=position)


def message(text, complete=True):
    return navtex.Message(0.0, "S", "A", 12, text, complete)


class Radio:
    """Broadcasts given to a decoder as the plugins' core gives them, its
    clock going on from one to the next."""

    def __init__(self, decoder=None, position=None, recorded=False):
        self.decoder = decoder or PLUGIN.make(RATE_HZ, PLUGIN.defaults())
        self.context = sky(position)
        self.recorded = recorded
        self.time_s = START_S
        self.lost_s = 0.0
        self.entities, self.messages, self.gone = {}, [], []
        self.journal, self.frames = [], []

    def note(self, output):
        """An output's results, as the core keeps them."""
        for key, fields in (output or Output()).entities.items():
            self.entities.setdefault(key, {}).update(fields)
        for key, names in (output or Output()).cleared.items():
            for name in names:
                self.entities[key].pop(name, None)
        for key in (output or Output()).gone:
            del self.entities[key]
            self.gone.append(key)
        self.messages += (output or Output()).messages
        self.journal += (output or Output()).journal
        self.frames += (output or Output()).frames
        return output

    def wait(self, seconds):
        """Time without a sample, which the next block tells lost."""
        self.time_s += seconds
        self.lost_s += seconds

    def give(self, samples, frequency_hz=518_000):
        channel = ChannelInput(float(frequency_hz), navtex.CHANNEL_WIDTH_HZ, RATE_HZ)
        for start in range(0, len(samples), BLOCK):
            part = samples[start:start + BLOCK]
            self.time_s += len(part) / RATE_HZ
            self.note(self.decoder.process(Block(
                part, RATE_HZ, frequency_hz, self.time_s, context=self.context, channel=channel,
                recorded=self.recorded, lost_s=0.0 if self.recorded else self.lost_s)))
            self.lost_s = 0.0

    def broadcast(self, *sent, silent=(), frequency_hz=518_000, tail_s=1.0, until_s=None):
        """A broadcast, its ``silent`` spans, in seconds from its start,
        without a signal, and stopped at ``until_s``."""
        self.give(samples(*sent, silent=silent, tail_s=tail_s, until_s=until_s), frequency_hz)

    def says(self):
        return [each["says"] for each in self.messages]


def samples(*sent, silent=(), tail_s=1.0, until_s=None):
    transmission = Transmission(list(sent), 0, 20.0, 12.0, 10.0)
    count = transmission.end(RATE_HZ) + round(tail_s * RATE_HZ) if until_s is None else round(until_s * RATE_HZ)
    out = Scene(RATE_HZ, [transmission], 7, count).block(0, count)
    for start_s, end_s in silent:
        out[round(start_s * RATE_HZ):round(end_s * RATE_HZ)] = 0
    return out


class MessagesTest(unittest.TestCase):
    def test_a_message_is_an_entity_and_a_line_of_the_journal(self):
        radio = Radio()
        radio.broadcast(BUOY)
        self.assertEqual(list(radio.entities), ["518 SA12"])
        fields = dict(radio.entities["518 SA12"])
        # Received a little before the broadcast's end, NNNN and two seconds of idle signals after its text.
        self.assertAlmostEqual(fields.pop("received_s"), radio.time_s - 4.5, delta=1.0)
        self.assertEqual(fields, {
            "family": "warnings", "identity": "SA12", "letter": "S", "kind": "Navigational warning", "number": "12",
            "frequency_hz": 518_000, "lost": 0, "complete": True, "receptions": 1, "name_key": "518 kHz S",
            "text": "TEST BUOY UNLIT\n45-12.3S 120-04.5W.\nWIDE BERTH REQUESTED."})
        self.assertEqual(radio.messages, [{
            "says": "Navigational warning, 1st reception, whole", "frequency_hz": 518_000, "identity": "SA12",
            "letter": "S", "name_key": "518 kHz S"}])

    def test_a_repeat_counts_and_keeps_the_best_copy(self):
        radio = Radio()
        radio.broadcast(BUOY, silent=((6.0, 7.5),))
        worse = radio.entities["518 SA12"]["lost"]
        self.assertGreater(worse, 5)
        text = radio.entities["518 SA12"]["text"]
        self.assertEqual(text.count("*"), worse)
        radio.wait(4 * 3600)
        radio.broadcast(BUOY)
        self.assertEqual((radio.entities["518 SA12"]["lost"], radio.entities["518 SA12"]["receptions"]), (0, 2))
        radio.wait(4 * 3600)
        radio.broadcast(BUOY, silent=((6.0, 7.5),))
        fields = radio.entities["518 SA12"]
        self.assertEqual((fields["lost"], fields["receptions"], fields["text"]),
                         (0, 3, "TEST BUOY UNLIT\n45-12.3S 120-04.5W.\nWIDE BERTH REQUESTED."))
        self.assertAlmostEqual(fields["received_s"], radio.time_s - 4.5, delta=1.0)
        self.assertEqual(radio.says(), [f"Navigational warning, 1st reception, {worse} characters lost",
                                        "Navigational warning, 2nd reception, whole",
                                        f"Navigational warning, 3rd reception, {worse} characters lost"])

    def test_a_number_that_comes_back_for_another_message_starts_a_line(self):
        other = dataclasses.replace(BUOY, text="TEST CABLE LAYING\r\n46-30.0S 119-10.0W.\r\nUNTIL FURTHER NOTICE.")
        radio = Radio()
        for sent in (BUOY, other, BUOY, other):
            radio.broadcast(sent)
            radio.wait(3600)
        self.assertEqual({key: (fields["identity"], fields["receptions"], fields["text"].split()[1])
                          for key, fields in radio.entities.items()},
                         {"518 SA12": ("SA12", 2, "BUOY"), "518 SA12 2": ("SA12", 2, "CABLE")})

    def test_an_identity_not_whole_goes_to_the_journal_alone(self):
        radio = Radio()
        # The phasing signals take 2.24 s, a carriage return, a line feed, ZCZC and a space 0.98 s more.
        radio.broadcast(BUOY, silent=((3.3, 3.75),))
        self.assertEqual(radio.entities, {})
        (line,) = radio.messages
        self.assertRegex(line["says"], r"^Identity not received whole: [SA12*]*\*[SA12*]*, kept here alone$")
        self.assertIn("WIDE BERTH REQUESTED.", line["frame"])
        self.assertEqual(line["frequency_hz"], 518_000)
        self.assertNotIn("identity", line)

    def test_the_same_identity_on_two_frequencies_is_two_messages(self):
        radio = Radio()
        radio.broadcast(GALE)
        radio.broadcast(GALE, frequency_hz=490_000)
        self.assertEqual([(key, fields["family"], fields["name_key"]) for key, fields in radio.entities.items()],
                         [("518 SB03", "weather", "518 kHz S"), ("490 SB03", "weather", "490 kHz S")])

    def test_every_type_of_the_manual_has_its_group(self):
        groups = dict(navtexplugin.GROUPS)
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            family, name = navtexplugin.kind_of(letter)
            self.assertIn(family, groups)
            self.assertTrue(name)
        self.assertEqual([navtexplugin.kind_of(letter)[0] for letter in "DALBEI"],
                         ["rescue", "warnings", "warnings", "weather", "forecasts", "other"])
        self.assertEqual(navtexplugin.kind_of("I"), ("other", "Type I"))

    def test_they_stay_three_days_from_their_latest_reception(self):
        radio = Radio()
        radio.broadcast(BUOY)
        # The antenna's position known meanwhile tells the message again, which must not keep it longer.
        with mock.patch.object(navtexplugin, "stations", return_value=STATIONS):
            radio.note(radio.decoder.idle(START_S + 71 * 3600, sky(SEA)))
            self.assertEqual(radio.entities["518 SA12"]["station"], "Port Alder")
            self.assertIsNone(radio.decoder.idle(START_S + 72 * 3600, sky(SEA)))
            radio.note(radio.decoder.idle(START_S + 72 * 3600 + 30, sky(SEA)))
        self.assertEqual((radio.entities, radio.gone), ({}, ["518 SA12"]))
        self.assertGreater(PLUGIN.entity_s, navtexplugin.KEPT_S)

    def test_they_are_bounded(self):
        with mock.patch.object(navtexplugin, "KEPT_MAX", 1):
            radio = Radio()
            radio.broadcast(BUOY, GALE)
        self.assertEqual((list(radio.entities), radio.gone), (["518 SB03"], ["518 SA12"]))


class LossesTest(unittest.TestCase):
    def test_samples_lost_leave_the_station_followed(self):
        radio = Radio()
        sent = samples(BUOY)
        cut, again = round(6.0 * RATE_HZ), round(7.0 * RATE_HZ)
        radio.give(sent[:cut])
        radio.wait(1.0)
        radio.give(sent[again:])
        fields = radio.entities["518 SA12"]
        self.assertTrue(fields["complete"])
        self.assertTrue(1 <= fields["lost"] <= 16, fields)
        self.assertTrue(fields["text"].endswith("BERTH REQUESTED."), fields["text"])

    def test_a_long_loss_ends_the_message_cut_short(self):
        radio = Radio()
        radio.broadcast(BUOY, until_s=8.0)
        self.assertEqual(radio.messages, [])
        ended_s = radio.time_s
        radio.wait(3 * 3600)
        radio.broadcast(GALE)
        self.assertEqual(list(radio.entities), ["518 SA12", "518 SB03"])
        fields = radio.entities["518 SA12"]
        self.assertFalse(fields["complete"])
        self.assertTrue(BUOY.text.replace("\r", "").startswith(fields["text"][:20]))
        self.assertAlmostEqual(fields["received_s"], ended_s, delta=1.5)
        self.assertRegex(radio.says()[0], r"^Navigational warning, 1st reception, .*cut short$")

    def test_a_channel_without_samples_ends(self):
        radio = Radio()
        radio.broadcast(BUOY, until_s=8.0)
        self.assertIsNone(radio.decoder.idle(radio.time_s + 10, radio.context))
        # Another channel's blocks end it too, and so does a wait.
        for end in (lambda: radio.note(radio.decoder.idle(radio.time_s + 17, radio.context)),
                    lambda: (radio.wait(17), radio.give(samples(GALE)[:2 * BLOCK], 490_000))):
            end()
            self.assertFalse(radio.entities["518 SA12"]["complete"])
            radio.entities.clear()
            radio.broadcast(BUOY, until_s=8.0)

    def test_a_recording_s_holes_show_by_its_times_and_its_end_ends_it(self):
        radio = Radio(recorded=True)
        sent = samples(BUOY)
        radio.give(sent[:round(6.0 * RATE_HZ)])
        radio.time_s += 1.0
        radio.give(sent[round(7.0 * RATE_HZ):round(9.0 * RATE_HZ)])
        self.assertEqual(radio.entities, {})
        radio.note(radio.decoder.finish())
        fields = radio.entities["518 SA12"]
        self.assertEqual((fields["complete"], fields["text"][:11]), (False, "TEST BUOY U"))
        self.assertIn("45-12.3S", fields["text"])           # it went on after the hole
        self.assertIsNone(radio.decoder.finish())

    def test_new_settings_keep_the_messages_and_the_one_under_way(self):
        radio = Radio()
        radio.broadcast(GALE)
        sent = samples(BUOY)
        radio.give(sent[:5 * BLOCK * 10])
        previous = radio.decoder
        self.assertIsNone(previous.finish())        # a receiver's channels go on
        radio.decoder = PLUGIN.make(RATE_HZ, {**PLUGIN.defaults(), "f490": False})
        radio.decoder.carry(previous)
        radio.give(sent[5 * BLOCK * 10:])
        radio.broadcast(GALE)
        self.assertEqual({key: (fields["receptions"], fields["complete"]) for key, fields in radio.entities.items()},
                         {"518 SB03": (2, True), "518 SA12": (1, True)})

    def test_it_takes_its_rate_alone(self):
        with self.assertRaisesRegex(ValueError, "12500 Hz rather than 12000 Hz"):
            PLUGIN.make(12_500.0, PLUGIN.defaults())


class CopiesTest(unittest.TestCase):
    def test_what_plainly_differs(self):
        text = "GALE WARNING NORTH SEA WIND 45 SEA ROUGH VISIBILITY MODERATE UNTIL 1200 UTC"
        for other, complete, differs in (
                (text, True, False),
                (text.replace("45", "50"), True, False),                        # a correction
                (text.replace("GALE WARNING NORTH", "CABLE LAYING SOUTH"), True, True),
                (text.replace("GALE WARNING NORTH", "C***E LAYING SOUTH"), True, False),    # nothing tells
                (text[:30], False, False), (text[:4], False, False), ("", False, False),
                ("CABLE LAYING IN PROGRESS BY VESSEL", False, True),
                ("CABLE LAYING IN PROGRESS BY VESSEL", True, True),
                ("NO", True, True), ("*" * 40, True, False)):
            with self.subTest(other=other, complete=complete):
                self.assertEqual(plainly_differs(message(text), message(other, complete)), differs)
                self.assertEqual(plainly_differs(message(other, complete), message(text)), differs)

    def test_the_best_copy_misses_the_fewest_characters(self):
        whole, holed = message("TEST BUOY UNLIT"), message("TEST B**Y UNLIT")
        cut, short = message("TEST BUOY UNL", False), message("TE", False)
        for one, other, expected in ((whole, holed, True), (holed, whole, False), (whole, whole, True),
                                     (holed, short, True), (short, holed, False), (whole, cut, True),
                                     (cut, whole, False), (holed, cut, True), (cut, holed, False)):
            with self.subTest(one=one.text, other=other.text):
                self.assertEqual(better(one, other), expected)


class StationsTest(unittest.TestCase):
    def test_the_probable_station_is_the_nearest_of_its_letter_on_its_frequency(self):
        with mock.patch.object(navtexplugin, "stations", return_value=STATIONS):
            for frequency_hz, letter, antenna, name in (
                    (518_000, "S", SEA, "Port Alder"), (518_000, "S", (-21.0, -119.0), "Far Shoal"),
                    (490_000, "S", SEA, "Skerry Point"), (490_000, "T", SEA, None), (518_000, "S", None, None)):
                with self.subTest(frequency_hz=frequency_hz, letter=letter, antenna=antenna):
                    station = navtexplugin.probable_station(frequency_hz, letter, antenna)
                    self.assertEqual(None if station is None else station.name, name)
            radio = Radio(position=SEA)
            radio.broadcast(GALE)
            fields = radio.entities["518 SB03"]
            self.assertEqual((fields["station"], fields["latitude"], fields["longitude"]),
                             ("Port Alder", -44.0, -121.0))
            self.assertEqual(radio.messages[0]["station"], "Port Alder")
            # Without the position any more, the letter alone.
            radio.note(radio.decoder.idle(radio.time_s, sky(None)))
            self.assertFalse({"station", "latitude", "longitude"} & set(radio.entities["518 SB03"]))

    def test_the_shipped_list(self):
        listed = navtexplugin.stations()
        data = json.loads(navtexplugin.STATIONS_FILE.read_text(encoding="utf-8"))
        self.assertEqual((data["source"], data["date"], len(listed)),
                         ("IMO GMDSS.1/Circ.22, Annex 7, NAVTEX service", "2018-07-30", 267))
        self.assertEqual(len(set(listed)), len(listed))
        counts = {}
        for each in listed:
            with self.subTest(station=each):
                counts[each.frequency_hz] = counts.get(each.frequency_hz, 0) + 1
                self.assertRegex(each.letter, "^[A-X]$")
                self.assertTrue(-90 <= each.latitude <= 90 and -180 <= each.longitude <= 180)
                for text in (each.name, each.country):
                    self.assertTrue(text and text == text.strip() and text.isprintable())
        # China's national service on 486 kHz and Japan's on 424 kHz, as the circular says.
        self.assertEqual(counts, {518_000: 166, 490_000: 81, 4_209_500: 8, 486_000: 7, 424_000: 5})

    def test_a_list_that_does_not_read_leaves_the_letters(self):
        navtexplugin.stations.cache_clear()
        self.addCleanup(navtexplugin.stations.cache_clear)
        with mock.patch.object(navtexplugin, "STATIONS_FILE", navtexplugin.STATIONS_FILE.with_name("missing.json")), \
                self.assertLogs("radiolack.plugins.navtexplugin", "WARNING"):
            self.assertIsNone(navtexplugin.probable_station(518_000, "S", SEA))


class ChannelsTest(unittest.TestCase):
    def test_every_plan_names_its_three_frequencies(self):
        for plan in PLANS:
            planned = load_plan(plan).decoder_frequencies("navtex")
            with self.subTest(plan=plan):
                channels = PLUGIN.channels_for(PLUGIN.defaults(), planned)
                self.assertEqual([(each.frequency_hz, each.label) for each in channels],
                                 [(518_000, "518 kHz"), (490_000, "490 kHz"), (4_209_500, "4209.5 kHz")])

    def test_its_settings_choose_its_channels(self):
        planned = load_plan("europe").decoder_frequencies("navtex")
        for changes, expected in (({"f490": False}, [518_000, 4_209_500]), ({"free_hz": 424_000},
                                  [518_000, 490_000, 4_209_500, 424_000]),
                                  ({"free_hz": 518_000}, [518_000, 490_000, 4_209_500]),
                                  ({"f518": False, "f490": False, "f4209": False, "free_hz": 518_000}, [518_000]),
                                  ({"f518": False, "f490": False, "f4209": False}, [])):
            with self.subTest(changes=changes):
                channels = PLUGIN.channels_for({**PLUGIN.defaults(), **changes}, planned)
                self.assertEqual([each.frequency_hz for each in channels], expected)
        # A plan that does not read names none: the free frequency alone.
        self.assertEqual([each.label for each in PLUGIN.channels_for({**PLUGIN.defaults(), "free_hz": 12_579_250}, ())],
                         ["12579.25 kHz"])

    def test_a_reserved_receiver_holds_518_and_490_khz_together(self):
        planned = load_plan("europe").decoder_frequencies("navtex")
        for changes, centre_hz, held, label in (
                ({}, 612_000, (518_000, 490_000), "518 and 490 kHz"),
                ({"free_hz": 424_000}, 612_000, (518_000, 490_000, 424_000), "518, 490 and 424 kHz"),
                ({"free_hz": 8_416_500}, 612_000, (518_000, 490_000), "518 and 490 kHz"),
                ({"f518": False}, 584_000, (490_000,), "490 kHz"),
                ({"f518": False, "f490": False}, 4_303_500, (4_209_500,), "4209.5 kHz")):
            with self.subTest(changes=changes):
                reservation = PLUGIN.reservation({**PLUGIN.defaults(), **changes}, planned)
                self.assertEqual((reservation.centre_hz, reservation.channels_hz, reservation.label),
                                 (centre_hz, held, label))
                # Within the span at the lowest rate, clear of the centre, and where direct sampling tunes.
                for each in held:
                    self.assertTrue(50_000 < centre_hz - each < 0.45 * reservation.rates_hz[0])
                self.assertGreaterEqual(centre_hz, reservation.rates_hz[0] / 2)
        with self.assertRaisesRegex(ValueError, "NAVTEX cannot reserve the receiver: no frequency to decode"):
            PLUGIN.reservation({"f518": False, "f490": False, "f4209": False, "free_hz": 0}, planned)

    def test_the_saved_journal_and_the_json_output_give_each_reception_as_it_came(self):
        with mock.patch.object(navtexplugin, "stations", lambda: STATIONS):
            radio = Radio(position=SEA)
            radio.broadcast(BUOY)
            radio.wait(3600)
            radio.broadcast(BUOY, silent=((6.0, 7.5),))
            radio.wait(3600)
            radio.broadcast(BUOY, silent=((3.3, 3.75),))
        text = "TEST BUOY UNLIT\n45-12.3S 120-04.5W.\nWIDE BERTH REQUESTED."
        first, again, unnamed = (json.loads(line) for line in navtexplugin.json_lines(radio.frames).splitlines())
        self.assertRegex(first.pop("time"), r"^2027-01-15T08:00:\d\d\.\d{3}Z$")
        self.assertEqual(first, {
            "frequency_hz": 518_000, "identity": "SA12", "letter": "S", "type": "A", "kind": "Navigational warning",
            "number": 12, "probable_station": {"name": "Port Alder", "country": "Nowhere"}, "reception": 1, "lost": 0,
            "complete": True, "text": text})
        # The second copy, worse than the one that the table keeps.
        self.assertEqual((again["reception"], again["lost"]), (2, again["text"].count("*")))
        self.assertGreater(again["lost"], 5)
        self.assertIsNone(unnamed["identity"])
        self.assertFalse({"letter", "probable_station", "reception"} & set(unnamed))
        self.assertIn("*", unnamed["heard"])
        self.assertTrue(unnamed["text"].endswith("WIDE BERTH REQUESTED."))
        whole, worse, alone = (line for _, line in radio.journal)
        self.assertEqual(whole, "518 kHz, SA12, Port Alder (probable), Navigational warning, 1st reception, whole: "
                                f"{text}")
        self.assertTrue(worse.startswith("518 kHz, SA12, Port Alder (probable), Navigational warning, 2nd reception, "
                                         f"{again['lost']} characters lost: "), worse)
        self.assertTrue(alone.startswith(f"518 kHz, identity not received whole ({unnamed['heard']}), "), alone)
        self.assertAlmostEqual(radio.journal[0][0], START_S + 20, delta=20)
        # A line of the file each, the text's line breaks written as spaces.
        self.assertEqual(journal_line(*radio.journal[0]).count("\n"), 1)
        self.assertEqual([(each.name, each.label, each.port) for each in PLUGIN.outputs], [("json", "JSON", 8440)])
        self.assertEqual(PLUGIN.journal, "NAVTEX")

    def test_it_is_received_only(self):
        self.assertEqual((PLUGIN.family, PLUGIN.transmit, PLUGIN.transmit_part), ("open", (), None))


if __name__ == "__main__":
    unittest.main()
