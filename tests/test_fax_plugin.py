"""Tests for the weather fax's plugin (radiolack/plugins/faxplugin.py), on the
test modulator's charts of a weather that never was."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from radiolack.plugins import fax, faxplugin
from radiolack.plugins.core import Block, Output
from radiolack.plugins.faxplugin import CENTRE_HZ, PLUGIN, Station
from tests.fax_modulator import Charts, Scene, Transmission, chart

RATE_HZ = faxplugin.RATE_HZ
BLOCK = 1_200
START_S = 1_800_000_000.0
STATION_HZ = 7_880_000
# A fictitious station, chosen in the tests' settings.
ALDER = Station("alder", "Port Alder", "Nowhere", STATION_HZ)


def settings(**changed):
    return {**PLUGIN.defaults(), "station": ALDER.value, **changed}


def sent(lines=60, **given):
    """A short chart, at 240 lines a minute."""
    return Transmission(chart(np.random.default_rng(3), lines), 0, 25.0, 240, start_s=6.0, phasing_s=12.0,
                        after_s=2.0, **given)


def samples(transmission, tail_s=2.0):
    count = transmission.end(RATE_HZ) + round(tail_s * RATE_HZ)
    return Scene(RATE_HZ, [transmission], 7, count).block(0, count)


class Radio:
    """Samples given to a decoder as the plugins' core gives them, its clock
    going on from one to the next."""

    def __init__(self, chosen=None, recorded=False):
        with mock.patch.object(faxplugin, "stations", return_value=(ALDER,)):
            self.decoder = PLUGIN.make(RATE_HZ, settings() if chosen is None else chosen)
        self.recorded = recorded
        self.time_s, self.lost_s = START_S, 0.0
        self.pictures, self.messages, self.lives = [], [], []

    def note(self, output):
        output = output or Output()
        self.pictures += output.pictures
        self.messages += output.messages
        if output.live is not None:
            self.lives.append(output.live)

    def give(self, given, frequency_hz=STATION_HZ, mode=None, rate_scale=1.0):
        for start in range(0, len(given), BLOCK):
            part = given[start:start + BLOCK]
            self.time_s += len(part) / RATE_HZ
            self.note(self.decoder.process(Block(
                part, RATE_HZ, frequency_hz, self.time_s, mode=mode, recorded=self.recorded, rate_scale=rate_scale,
                lost_s=0.0 if self.recorded else self.lost_s)))
            self.lost_s = 0.0

    def wait(self, seconds):
        """Time without a sample, which the next block tells lost."""
        self.time_s += seconds
        self.lost_s += seconds


class ChartsTest(unittest.TestCase):
    def test_a_chart_goes_to_the_gallery_and_the_journal(self):
        radio, transmission = Radio(), sent()
        radio.give(samples(transmission))
        [picture] = radio.pictures
        self.assertEqual((picture.label, picture.pixels.shape, picture.height), ("Port Alder", (60, 1810), 60))
        self.assertAlmostEqual(picture.started_s, START_S + transmission.first_line_s, delta=0.3)
        fields = dict(picture.fields)
        self.assertAlmostEqual(fields.pop("tuning_hz"), 0.0, delta=5.0)
        self.assertEqual(fields, {
            "station": "Port Alder", "frequency_hz": STATION_HZ, "speed": 240, "index": 576, "lines": 60,
            "seconds": 15.0, "found": "tones", "framed": True, "lost_s": 0.0, "complete": True, "ended": "tone"})
        self.assertEqual(radio.messages, [{
            "says": "Port Alder, 60 lines, complete", "station": "Port Alder", "frequency_hz": STATION_HZ,
            "lines": 60, "speed": 240, "index": 576, "found": "tones", "complete": True, "ended": "tone"}])

    def test_shows_the_chart_being_received_under_one_key(self):
        radio = Radio()
        radio.give(samples(sent()))
        shown = [live.picture for live in radio.lives if live.picture is not None]
        [picture] = radio.pictures
        self.assertEqual({(each.key, each.started_s, each.height) for each in shown},
                         {(picture.key, picture.started_s, faxplugin.ROOM)})
        lines = [each.fields["lines"] for each in shown]
        self.assertEqual(lines, sorted(lines))
        self.assertGreater(len(set(lines)), 20)
        self.assertNotIn("complete", shown[-1].fields)
        self.assertIsNone(radio.lives[-1].picture)          # once it ended
        stages = [live.fields["stage"] for live in radio.lives]
        self.assertEqual([each for each, before in zip(stages, [None, *stages]) if each != before],
                         ["waiting", "tone", "phasing", "chart", "waiting"])

    def test_the_chart_s_room_grows_by_steps(self):
        radio = Radio()
        decoder = radio.decoder
        for lines, height in ((1, 512), (511, 512), (512, 1024), (8191, 8192), (8192, 8192)):
            charted = fax.Chart(0.0, 120, 576, "tones", True, 0.0, np.zeros((lines, 4), np.uint8))
            with mock.patch.object(type(decoder._decoder), "receiving", charted), self.subTest(lines=lines):
                self.assertEqual(decoder._live().picture.height, height)

    def test_what_it_shows_tells_the_tuning(self):
        radio = Radio()
        times = np.arange(round(RATE_HZ)) / RATE_HZ
        radio.give(np.exp(2j * np.pi * -300.0 * times).astype(np.complex64))        # 1600 Hz as a receiver plays it
        fields = radio.lives[-1].fields
        self.assertEqual((fields["station"], fields["frequency_hz"], fields["dial_hz"], fields["spectrum_hz"]),
                         ("Port Alder", STATION_HZ, STATION_HZ - 1_900, [1_000.0, 2_800.0]))
        spectrum = np.array(fields["spectrum"])
        peak_hz = 1_000 + (np.argmax(spectrum) + 0.5) * 1_800 / len(spectrum)
        self.assertAlmostEqual(peak_hz, 1_600, delta=15)
        self.assertAlmostEqual(spectrum.max(), 0.0, delta=1.5)      # full scale

    def test_the_vfo_s_audio_in_usb_gives_the_same_chart(self):
        # The dial 1900 Hz below the signal's middle: 1500 Hz is black and 2300 Hz white.
        transmission = sent()
        given = samples(transmission)
        audio = np.real(given * np.exp(2j * np.pi * CENTRE_HZ * np.arange(len(given)) / RATE_HZ)).astype(np.float32)
        radio = Radio(settings(listen="audio"))
        radio.give(audio, STATION_HZ - round(CENTRE_HZ), "USB")
        [picture] = radio.pictures
        self.assertEqual((picture.label, picture.fields["station"], picture.fields["frequency_hz"],
                          picture.fields["complete"]), ("7880 kHz", None, STATION_HZ, True))
        self.assertGreater(np.mean((picture.pixels < 128) == (transmission.pixels < 128)), 0.97)

    def test_another_frequency_names_its_charts(self):
        radio = Radio(settings(other_hz=5_000_500))
        radio.give(samples(sent()), 5_000_500)
        self.assertEqual(radio.messages[0]["says"], "5000.5 kHz, 60 lines, complete")
        self.assertIsNone(radio.pictures[0].fields["station"])

    def test_the_speed_and_the_index_may_be_imposed(self):
        radio = Radio(settings(speed="240", index="576"))
        radio.give(samples(sent()))
        self.assertEqual([(each.fields["speed"], each.fields["index"]) for each in radio.pictures], [(240, 576)])

    def test_the_receiver_s_correction_straightens_the_lines(self):
        # A receiver's clock 80 ppm fast, which its correction knows: more samples a line.
        transmission = sent(clock_ppm=-80.0)
        radio = Radio()
        radio.give(samples(transmission), rate_scale=1.00008)
        self.assertGreater(np.mean((radio.pictures[0].pixels < 128) == (transmission.pixels < 128)), 0.97)


    def test_the_fake_receiver_s_charts_come_whole_round_and_round(self):
        charts, radio = Charts(), Radio()
        for start in range(0, round(1.2 * charts.period_s * RATE_HZ), BLOCK):
            radio.give(charts.samples(start / RATE_HZ, RATE_HZ, BLOCK, 1.0))
        self.assertEqual([(each.fields["speed"], each.fields["index"], each.fields["lines"], each.fields["complete"])
                          for each in radio.pictures], [(240, 576, 60, True), (120, 288, 40, True)])


class EndsTest(unittest.TestCase):
    def test_a_decoder_dropped_gives_its_chart_cut_short(self):
        radio, transmission = Radio(), sent()
        cut = round((transmission.first_line_s + 8) * RATE_HZ)
        radio.give(samples(transmission)[:cut])
        radio.note(radio.decoder.finish())
        [message] = radio.messages
        self.assertEqual((message["complete"], message["ended"]), (False, "stopped"))
        self.assertRegex(message["says"], r"^Port Alder, (29|30|31|32) lines, incomplete$")
        self.assertEqual(radio.decoder.finish().pictures, [])

    def test_a_chart_whose_samples_stop_ends_after_a_minute(self):
        radio, transmission = Radio(), sent()
        cut = round((transmission.first_line_s + 8) * RATE_HZ)
        radio.give(samples(transmission)[:cut])
        self.assertIsNone(radio.decoder.idle(radio.time_s + fax.QUIET_S, None))
        radio.note(radio.decoder.idle(radio.time_s + fax.QUIET_S + 1, None))
        self.assertEqual([message["complete"] for message in radio.messages], [False])
        self.assertIsNone(radio.lives[-1].picture)
        self.assertIsNone(radio.decoder.idle(radio.time_s + 1_000, None))

    def test_a_chart_goes_on_over_samples_lost(self):
        radio, transmission = Radio(), sent()
        given = samples(transmission)
        first, last = (round((transmission.first_line_s + each) * RATE_HZ) for each in (5.0, 6.5))
        radio.give(given[:first])
        radio.wait(1.5)
        radio.give(given[last:])
        [picture] = radio.pictures
        self.assertEqual((picture.fields["lines"], picture.fields["complete"], picture.fields["lost_s"]),
                         (60, True, 1.5))

    def test_a_recording_s_holes_are_told_by_its_times(self):
        transmission = sent()
        given = samples(transmission)
        first, last = (round((transmission.first_line_s + each) * RATE_HZ) for each in (5.0, 6.5))
        radio = Radio(recorded=True)
        radio.give(given[:first])
        radio.time_s += 1.5
        radio.give(given[last:])
        self.assertEqual([(each.fields["lines"], each.fields["lost_s"]) for each in radio.pictures], [(60, 1.5)])
        # Another stretch, whose times go back: the chart ends.
        radio = Radio(recorded=True)
        radio.give(given[:round((transmission.first_line_s + 10) * RATE_HZ)])
        radio.time_s -= 500
        radio.give(given[:BLOCK])
        self.assertEqual([each.fields["complete"] for each in radio.pictures], [False])


class SettingsTest(unittest.TestCase):
    def test_the_channel_is_the_station_s_or_the_frequency_typed(self):
        self.assertIsNone(PLUGIN.channel(PLUGIN.defaults()))
        channel = PLUGIN.channel({**PLUGIN.defaults(), "station": "hamburg:7880000"})
        self.assertEqual((channel.frequency_hz, channel.width_hz, channel.rate_hz), (7_880_000, 3_000, 12_000))
        channel = PLUGIN.channel({**PLUGIN.defaults(), "station": "hamburg:7880000", "other_hz": 4_000_000})
        self.assertEqual(channel.frequency_hz, 4_000_000)
        self.assertEqual(PLUGIN.settings[1].checked("hamburg:7880000"), "hamburg:7880000")
        with self.assertRaises(ValueError):
            PLUGIN.settings[1].checked("hamburg:1")

    def test_reserves_the_receiver_clear_of_its_centre(self):
        def reserved(frequency_hz):
            return PLUGIN.reserve({**PLUGIN.defaults(), "other_hz": frequency_hz})

        self.assertEqual(reserved(7_880_000).centre_hz, 7_974_000)
        # Every frequency of the list lies well within every rate, never at the centre, and above what an RTL-SDR in
        # direct sampling tunes, half its rate.
        for frequency_hz in (*(each.frequency_hz for each in faxplugin.stations()), 60_000, 480_000):
            reservation = reserved(int(frequency_hz))
            away = reservation.centre_hz - int(frequency_hz)
            with self.subTest(frequency_hz=frequency_hz):
                self.assertGreater(away, 50_000)
                self.assertLess(away + 1_500, 0.45 * reservation.rates_hz[0] + 1)
                self.assertGreaterEqual(reservation.min_bandwidth_hz, 2 * away + 3_000)
        self.assertGreater(reserved(148_000).centre_hz, 512_000)
        with self.assertRaisesRegex(ValueError, "no station to receive: choose one"):
            PLUGIN.reserve(PLUGIN.defaults())

    def test_never_transmits(self):
        self.assertEqual((PLUGIN.transmit, PLUGIN.outputs), ((), ()))


class StationsTest(unittest.TestCase):
    def test_the_list_reads(self):
        listed = json.loads(faxplugin.STATIONS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(set(listed), {"source", "date", "note", "stations"})
        self.assertEqual(len({each["id"] for each in listed["stations"]}), len(listed["stations"]))
        for each in listed["stations"]:
            with self.subTest(station=each["id"]):
                self.assertEqual(set(each), {"id", "name", "country", "given", "frequencies_hz"})
                self.assertIn(each["given"], ("middle", "dial"))
                self.assertRegex(each["id"], r"^[a-z]+$")
                self.assertTrue(each["name"].isascii() and each["country"].isascii())
                self.assertEqual(each["frequencies_hz"], sorted(set(each["frequencies_hz"])))
                for frequency_hz in each["frequencies_hz"]:
                    self.assertTrue(100_000 <= frequency_hz <= 30_000_000)
        found = faxplugin.stations()
        self.assertEqual(len(found), sum(len(each["frequencies_hz"]) for each in listed["stations"]))
        self.assertEqual(len({each.value for each in found}), len(found))

    def test_a_dial_s_frequency_becomes_the_signal_s_middle(self):
        found = {each.value: each for each in faxplugin.stations()}
        self.assertEqual(found["athens:4482900"].name, "Athens")
        self.assertEqual(found["hamburg:13882500"].frequency_hz, 13_882_500)
        self.assertIn(("athens:4482900", "Athens, 4482.9 kHz"), PLUGIN.settings[1].options)

    def test_a_list_that_does_not_read_leaves_no_station(self):
        faxplugin.stations.cache_clear()
        self.addCleanup(faxplugin.stations.cache_clear)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fax-stations.json"
            for text in (None, "{", "[]", '{"stations": [{"id": "x"}]}'):
                if text is not None:
                    path.write_text(text, encoding="utf-8")
                faxplugin.stations.cache_clear()
                with self.subTest(text=text), mock.patch.object(faxplugin, "STATIONS_FILE", path), \
                        self.assertLogs("radiolack", "WARNING"):
                    self.assertEqual(faxplugin.stations(), ())


if __name__ == "__main__":
    unittest.main()
