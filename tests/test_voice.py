"""Tests for the VFO's voice behind the gate (radiolack/voice.py and
transmit.py's ``Ptt`` and ``check_voice``, docs/design/outputs-and-transmit.md,
Part 3): its settings and their defaults, where it would transmit, the
repeaters' shift from the band plans and a followed satellite's uplink,
the checks, push to talk's rules on the tests' own clock, the
identification's timing, the log's lines, and the stages driven into a
list, the I/Q read back through demod's NFM. Nothing here goes through
``transmit.request`` or reaches a device, and no microphone opens: the
audio is the tests' own arrays. The call sign is fictitious, under the Q
prefix."""

import ast
import csv
import io
import stat
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

from radiolack import bandplan, demod, modulate, orbits, transmit, voice
from radiolack.satellites import Frequency, Satellite

CALL_SIGN = "QX0ST"
STATION = transmit.Station(CALL_SIGN, ("2 m", "70 cm", "20 m"))
EUROPE = bandplan.load_plan("europe")
RATE_HZ = 96_000.0
OFFSET_HZ = 10_000.0
BLOCK = 240                         # 20 ms at 12 kHz, as the page sends them


class Clock:
    def __init__(self, now: float = 100.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class SettingsTest(unittest.TestCase):
    def test_the_defaults_are_the_design_s(self):
        self.assertEqual(voice.VOICE, voice.VoiceSettings("automatic", 0, None, "hold", 180.0, None,
                                                          modulate.ADVANCED))
        self.assertEqual(voice.IDENTIFICATION.describe(), {
            "reminder": True, "interval_min": 10, "form": "blink", "automatic": "off", "when": "end",
            "cw_speed_wpm": 20, "cw_pitch_hz": 800.0, "cw_level_db": -6.0, "log": True, "log_format": "text"})
        self.assertEqual(transmit.STATION, transmit.Station("", (), 0.0, False))

    def test_wrong_settings_are_refused(self):
        for wrong in ({"shift": "up"}, {"shift_hz": 1.5}, {"shift_hz": True}, {"shift_hz": 60_000_000},
                      {"tone_hz": 101.0}, {"push": "vox"}, {"longest_s": 20.0}, {"longest_s": 615.0},
                      {"longest_s": 45.0}, {"through": 0}, {"through": True}, {"through": 5}):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                voice.VoiceSettings(**wrong)
        for wrong in ({"interval_min": 7}, {"form": "flash"}, {"automatic": "phone"}, {"when": "start"},
                      {"cw_speed_wpm": 40}, {"cw_speed_wpm": 20.5}, {"cw_pitch_hz": 1200.0},
                      {"cw_level_db": 3.0}, {"log_format": "adif"}):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                voice.Identification(**wrong)
        self.assertEqual(voice.VoiceSettings(longest_s=600.0, tone_hz=88.5, through=2).through, 2)

    def test_the_choices_hold_the_defaults(self):
        choices = voice.choices()
        self.assertIn(voice.VOICE.push, choices["push_modes"])
        self.assertIn(voice.VOICE.shift, choices["shifts"])
        self.assertEqual(len(choices["tones_hz"]), 50)
        self.assertEqual(choices["longest_range_s"], [30.0, 600.0, 30.0])
        self.assertIn(voice.IDENTIFICATION.interval_min, choices["intervals_min"])


class WhereTest(unittest.TestCase):
    def test_automatic_takes_the_repeater_s_input(self):
        where = voice.planned(145_612_500, "NFM", voice.VOICE, EUROPE)
        self.assertEqual((where.frequency_hz, where.shift_hz, where.tone_hz), (145_012_500, -600_000, None))
        where = voice.planned(438_700_000, "NFM", voice.VoiceSettings(tone_hz=88.5), EUROPE)
        self.assertEqual((where.frequency_hz, where.tone_hz), (431_100_000, 88.5))
        self.assertEqual(voice.planned(145_500_000, "NFM", voice.VOICE, EUROPE).shift_hz, 0)   # simplex

    def test_none_and_typed(self):
        none = voice.VoiceSettings(shift="none")
        self.assertEqual(voice.planned(145_612_500, "NFM", none, EUROPE).frequency_hz, 145_612_500)
        typed = voice.VoiceSettings(shift="typed", shift_hz=1_600_000)
        self.assertEqual(voice.planned(433_000_000, "NFM", typed, EUROPE).frequency_hz, 434_600_000)

    def test_a_followed_satellite_s_uplink(self):
        uplink = Frequency(145_990_000, "uplink", "NFM", "repeater", 67.0)
        satellite = Satellite(25_544, "QSAT", (Frequency(437_800_000, "downlink", "NFM", "voice"),
                                               Frequency(145_825_000, "uplink", "NFM", "aprs", None, "ARISS"),
                                               uplink))
        self.assertEqual(voice.satellite_uplink(satellite), uplink)
        self.assertIsNone(voice.satellite_uplink(Satellite(1, "QSAT", satellite.frequencies[:2])))
        where = voice.planned(437_800_000, "NFM", voice.VoiceSettings(tone_hz=88.5), EUROPE, (uplink, -5.0))
        self.assertEqual(where.frequency_hz, round(145_990_000 + orbits.uplink_correction_hz(145_990_000, -5.0)))
        self.assertLess(where.frequency_hz, 145_990_000)       # coming closer: sent lower
        self.assertEqual((where.shift_hz, where.tone_hz), (0, 67.0))

    def test_occupied_bands(self):
        self.assertEqual(voice.occupied_hz("NFM"), (-5_700.0, 5_700.0))
        self.assertEqual(voice.occupied_hz("NFM", modulate.Advanced(deviation_hz=5_000.0)), (-8_200.0, 8_200.0))
        self.assertEqual(voice.occupied_hz("USB"), (0.0, 2_900.0))
        self.assertEqual(voice.occupied_hz("LSB"), (-2_900.0, 0.0))
        self.assertEqual(voice.occupied_hz("AM"), (-2_900.0, 2_900.0))
        with self.assertRaises(ValueError):
            voice.occupied_hz("WFM")

    def test_through(self):
        self.assertEqual(voice.through(voice.VOICE, 2, [1, 2]), 2)
        self.assertEqual(voice.through(voice.VoiceSettings(through=1), 2, [1, 2]), 1)
        with self.assertRaises(ValueError):
            voice.through(voice.VoiceSettings(through=3), 2, [1, 2])


class CheckTest(unittest.TestCase):
    def check(self, station=STATION, switch=True, remote=False, mode="NFM", low=145_500_000, high=145_510_000):
        return transmit.check_voice(station, switch, remote, mode, low, high, EUROPE)

    def test_each_refusal(self):
        self.assertIsNone(self.check())
        self.assertEqual(self.check(station=transmit.STATION), "no call sign")
        self.assertEqual(self.check(station=transmit.Station("Q!", ("2 m",))), "the call sign is not one")
        self.assertEqual(self.check(switch=False), "the voice is off")
        self.assertEqual(self.check(remote=True), "paired devices may not transmit")
        self.assertIsNone(self.check(station=transmit.Station(CALL_SIGN, ("2 m",), allow_paired=True), remote=True))
        self.assertEqual(self.check(mode="WFM"), "WFM does not transmit: NFM, USB, LSB, AM do")
        refusal = "its channel lies outside the licence's bands"
        self.assertEqual(self.check(low=143_995_000), refusal)               # its channel crosses the edge
        self.assertEqual(self.check(station=transmit.Station(CALL_SIGN, ("20 m",))), refusal)
        self.assertEqual(self.check(low=118_000_000, high=118_010_000), refusal)


class PttTest(unittest.TestCase):
    def setUp(self):
        self.ends = []
        self.push = transmit.Ptt(lambda session, reason, now: self.ends.append((session.device, reason, now)))

    def talk(self, device, start, stop, step=0.02):
        now = start
        while now < stop:
            self.push.audio(device, now)
            self.push.tick(now)
            now += step

    def test_held_ends_at_the_release(self):
        self.assertIsNone(self.push.press("roamer", 0.0))
        self.assertTrue(self.push.audio("roamer", 0.01))
        self.assertEqual(self.push.left_s(30.0), 150.0)
        self.push.release("roamer", 2.0)
        self.assertEqual(self.ends, [("roamer", "released", 2.0)])
        self.assertIsNone(self.push.left_s(3.0))
        self.assertFalse(self.push.audio("roamer", 3.0))     # dropped: no transmission open

    def test_one_device_at_a_time(self):
        self.push.press("roamer", 0.0)
        self.assertEqual(self.push.press("iPhone", 0.1), "Transmitting from roamer")
        self.assertFalse(self.push.audio("iPhone", 0.2))
        self.push.release("iPhone", 0.3)
        self.assertEqual(self.ends, [])

    def test_toggle_ends_at_the_second_press(self):
        push = transmit.Ptt(lambda session, reason, now: self.ends.append((reason, now)), transmit.TOGGLE)
        push.press("roamer", 0.0)
        push.release("roamer", 0.2)
        self.assertEqual(self.ends, [])
        push.audio("roamer", 0.3)
        push.press("roamer", 0.4)
        self.assertEqual(self.ends, [("pressed", 0.4)])

    def test_half_a_second_without_audio(self):
        self.push.press("roamer", 0.0)
        self.talk("roamer", 0.0, 1.0)
        self.push.tick(1.48)
        self.assertEqual(self.ends, [])
        self.push.tick(1.49)
        self.assertEqual([reason for _, reason, _ in self.ends], ["silence"])

    def test_the_longest_time_then_released_first(self):
        push = transmit.Ptt(lambda session, reason, now: self.ends.append((reason, now)), longest_s=30.0)
        push.press("roamer", 0.0)
        now = 0.0
        while not self.ends:
            push.audio("roamer", now)
            push.tick(now)
            now += 0.02
        self.assertEqual(self.ends[0][0], "longest")
        self.assertAlmostEqual(self.ends[0][1], 30.0, delta=0.03)
        self.assertEqual(push.press("roamer", 31.0), "release TX before pressing it again")
        push.release("roamer", 32.0)
        self.assertIsNone(push.press("roamer", 33.0))

    def test_the_engine_s_ends(self):
        for reason in ("vfo", "device", "stopped"):
            self.push.press("roamer", 0.0)
            self.push.stop(reason, 1.0)
        self.assertEqual([reason for _, reason, _ in self.ends], ["vfo", "device", "stopped"])
        self.push.stop("vfo", 2.0)          # nothing open: nothing ends
        self.assertEqual(len(self.ends), 3)
        with self.assertRaises(ValueError):
            self.push.stop("released", 2.0)

    def test_wrong_settings(self):
        with self.assertRaises(ValueError):
            transmit.Ptt(print, "vox")
        with self.assertRaises(ValueError):
            transmit.Ptt(print, longest_s=601.0)


class IdentificationTest(unittest.TestCase):
    def test_the_reminder(self):
        reminder = voice.Reminder()
        self.assertTrue(reminder.press(0.0))
        self.assertFalse(reminder.press(300.0))
        self.assertTrue(reminder.press(600.0))
        self.assertFalse(voice.Reminder(voice.Identification(reminder=False)).press(0.0))

    def test_the_automatic_identification_s_timing(self):
        self.assertFalse(voice.AutoIdentification().ended(0.0))      # off by default
        both = voice.AutoIdentification(voice.Identification(automatic="cw", when="both", interval_min=5))
        both.started(0.0)
        self.assertFalse(both.due(299.0))
        self.assertTrue(both.due(300.0))
        self.assertFalse(both.due(400.0))
        self.assertTrue(both.ended(450.0))
        self.assertFalse(both.due(700.0))
        self.assertTrue(both.due(750.0))
        interval = voice.AutoIdentification(voice.Identification(automatic="voice", when="interval"))
        interval.started(0.0)
        self.assertFalse(interval.ended(10.0))
        self.assertTrue(interval.due(600.0))

    def test_its_audio(self):
        cw = voice.identification_audio(voice.Identification(automatic="cw", cw_level_db=-6.0), CALL_SIGN, None)
        self.assertAlmostEqual(np.max(np.abs(cw)), 10 ** (-6 / 20), places=2)
        recorded = np.full(1200, 0.25)
        self.assertIs(voice.identification_audio(voice.Identification(automatic="voice"), CALL_SIGN, recorded),
                      recorded)
        for settings, call_sign, recording in ((voice.Identification(automatic="cw"), "", None),
                                               (voice.Identification(automatic="voice"), CALL_SIGN, None),
                                               (voice.IDENTIFICATION, CALL_SIGN, recorded)):
            with self.subTest(settings=settings.automatic), self.assertRaises(ValueError):
                voice.identification_audio(settings, call_sign, recording)

    def test_the_voice_identification_s_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / voice.VOICE_ID_FILE
            audio = 0.5 * np.sin(2 * np.pi * 440 * np.arange(24_000) / 12_000)
            voice.write_voice_id(path, audio)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            np.testing.assert_allclose(voice.read_voice_id(path), audio, atol=1 / 32768)
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), [voice.VOICE_ID_FILE])
            with self.assertRaises(ValueError):
                voice.write_voice_id(path, np.zeros(60_001))
            with self.assertRaises(ValueError):
                voice.write_voice_id(path, np.zeros(0))
            import wave
            for channels, rate, frames in ((2, 12_000, 100), (1, 48_000, 100), (1, 12_000, 60_001)):
                with self.subTest(channels=channels, rate=rate, frames=frames):
                    with wave.open(str(path), "wb") as file:
                        file.setnchannels(channels)
                        file.setsampwidth(2)
                        file.setframerate(rate)
                        file.writeframes(bytes(2 * channels * frames))
                    with self.assertRaises(ValueError):
                        voice.read_voice_id(path)
            path.write_bytes(b"not a WAV file")
            with self.assertRaises(ValueError):
                voice.read_voice_id(path)


START_S = 1_797_160_000.0           # 2026-12-13T11:06:40Z


class LogTest(unittest.TestCase):
    ENTRY = voice.Logged(START_S, "voice", 145_012_500, "NFM", -600_000, 88.5, 12.34, "roamer", "released")

    def test_a_text_line(self):
        self.assertEqual(voice.log_line(self.ENTRY, "text"),
                         "2026-12-13T11:06:40Z voice 145.012500 MHz NFM shift -600 kHz tone 88.5 Hz 12.3 s "
                         "from roamer: TX released\n")
        simplex = voice.Logged(START_S, "sstv", 145_500_000, "NFM", 0, None, 36.0, "iPhone\n", "silence")
        self.assertEqual(voice.log_line(simplex, "text"),
                         "2026-12-13T11:06:40Z sstv 145.500000 MHz NFM simplex no tone 36.0 s from iPhone?: "
                         "no audio for half a second\n")
        with self.assertRaises(ValueError):
            voice.log_line(voice.Logged(START_S, "ads-b", 1, "NFM", 0, None, 1.0, "roamer", "released"), "text")

    def test_the_month_s_files(self):
        with tempfile.TemporaryDirectory() as folder:
            for log_format in voice.LOG_FORMATS:
                path = voice.append_log(Path(folder), self.ENTRY, log_format)
                voice.append_log(Path(folder), self.ENTRY, log_format)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()),
                             ["transmissions-2026-12.csv", "transmissions-2026-12.txt"])
            self.assertEqual(len((Path(folder) / "transmissions-2026-12.txt").read_text().splitlines()), 2)
            rows = list(csv.reader(io.StringIO((Path(folder) / "transmissions-2026-12.csv").read_text())))
        self.assertEqual(rows[0], list(voice.CSV_FIELDS))
        self.assertEqual(rows[1:], [["2026-12-13T11:06:40Z", "voice", "145012500", "NFM", "-600000", "88.5",
                                     "12.3", "roamer", "released"]] * 2)


def received(samples: np.ndarray, frequency_hz: float) -> np.ndarray:
    """demod's NFM audio of ``samples``, at ``frequency_hz`` from a device
    centred OFFSET_HZ below, the squelch open."""
    demodulator = demod.Demodulator()
    settings = demod.DemodSettings(frequency_hz, "NFM", 12_500.0, squelch_db=-160.0, squelch_auto=False)
    audio = []
    for start in range(0, len(samples), 9_600):
        _, pcm = demodulator.process(samples[start:start + 9_600], frequency_hz - OFFSET_HZ, RATE_HZ, settings,
                                     None, True, None)
        audio.append(pcm)
    return np.concatenate(audio).astype(np.float64) / 32768


class VoiceTest(unittest.TestCase):
    """The stages driven on the tests' clock into a list."""

    def setUp(self):
        self.clock, self.sent, self.logged = Clock(), [], []
        self.wall = Clock(START_S)

    def voice(self, **kwargs):
        return voice.Voice(self.sent.append, self.logged.append, RATE_HZ, OFFSET_HZ, clock=self.clock,
                           wall=self.wall, **kwargs)

    def talk(self, transmitter, device, audio):
        taken = []
        for start in range(0, len(audio), BLOCK):
            taken.append(transmitter.audio(device, audio[start:start + BLOCK]))
            self.clock.now += BLOCK / 12_000
            self.wall.now += BLOCK / 12_000
            transmitter.tick()
        return taken

    def test_a_repeater_s_input_reads_back(self):
        transmitter = self.voice(settings=voice.VoiceSettings(tone_hz=88.5))
        where = voice.planned(145_612_500, "NFM", transmitter._settings, EUROPE)
        self.assertEqual(transmitter.press("roamer", False, STATION, True, where, EUROPE), (None, True))
        self.assertEqual((transmitter.transmitting, transmitter.left_s()), ("roamer", 180.0))
        audio = 0.3 * np.sin(2 * np.pi * 1_000 * np.arange(36_000) / 12_000)
        self.assertTrue(all(self.talk(transmitter, "roamer", audio)))
        transmitter.release("roamer")
        self.assertIsNone(transmitter.transmitting)
        samples = np.concatenate(self.sent)
        self.assertLessEqual(np.max(np.abs(samples)), 1.0 + 1e-6)
        heard = received(samples, 145_012_500)[12_000:30_000]
        spectrum = np.abs(np.fft.rfft(heard * np.hanning(len(heard))))
        self.assertAlmostEqual(np.argmax(spectrum) * 12_000 / len(heard), 1_000, delta=2)
        (entry,) = self.logged
        self.assertAlmostEqual(entry.duration_s, 3.0, places=6)
        self.assertEqual(entry, voice.Logged(START_S, "voice", 145_012_500, "NFM", -600_000, 88.5,
                                             entry.duration_s, "roamer", "released"))

    def test_refusals_send_nothing(self):
        transmitter = self.voice()
        where = voice.planned(145_500_000, "NFM", voice.VOICE, EUROPE)
        self.assertEqual(transmitter.press("roamer", False, transmit.STATION, True, where, EUROPE),
                         ("no call sign", False))
        self.assertEqual(transmitter.press("iPhone", True, STATION, True, where, EUROPE),
                         ("paired devices may not transmit", False))
        self.assertEqual(transmitter.press("roamer", False, STATION, True, voice.Planned(145_500_000, "USB", 0, None),
                                           EUROPE, burst=True), ("the 1750 Hz burst is FM's", False))
        self.assertEqual(transmitter.press("roamer", False, STATION, True, voice.Planned(145_500_000, "WFM", 0, None),
                                           EUROPE), ("WFM does not transmit: NFM, USB, LSB, AM do", False))
        self.assertFalse(any(self.talk(transmitter, "roamer", np.zeros(2_400))))
        self.assertEqual((self.sent, self.logged), ([], []))

    def test_another_device_is_refused_while_one_transmits(self):
        transmitter = self.voice()
        where = voice.planned(145_500_000, "NFM", voice.VOICE, EUROPE)
        transmitter.press("roamer", False, STATION, True, where, EUROPE)
        allowed = transmit.Station(CALL_SIGN, ("2 m",), allow_paired=True)
        self.assertEqual(transmitter.press("iPhone", True, allowed, True, where, EUROPE),
                         ("Transmitting from roamer", False))
        self.assertFalse(transmitter.audio("iPhone", np.zeros(BLOCK)))
        transmitter.stop("vfo")
        self.assertEqual([entry.ended for entry in self.logged], ["vfo"])

    def test_silence_ends_it_and_the_cw_identification_follows(self):
        identification = voice.Identification(automatic="cw", cw_speed_wpm=30)
        transmitter = self.voice(identification=identification)
        where = voice.planned(145_500_000, "USB", voice.VOICE, EUROPE)
        transmitter.press("roamer", False, STATION, True, where, EUROPE)
        self.talk(transmitter, "roamer", np.zeros(1_200))
        sent = sum(len(block) for block in self.sent)
        for _ in range(30):
            self.clock.now += 0.02
            transmitter.tick()
        self.assertEqual([entry.ended for entry in self.logged], ["silence"])
        identification_s = len(modulate.morse(CALL_SIGN, 30)) / 12_000
        self.assertGreater(sum(len(block) for block in self.sent) - sent, identification_s * RATE_HZ)

    def test_the_burst_lasts_three_seconds_at_most(self):
        transmitter = self.voice()
        where = voice.planned(145_612_500, "NFM", voice.VOICE, EUROPE)
        transmitter.press("roamer", False, STATION, True, where, EUROPE, burst=True)
        taken = self.talk(transmitter, "roamer", np.zeros(48_000))
        self.assertIn(taken.count(True), (150, 151))     # 3 s of 20 ms blocks, on a clock that adds them
        heard = received(np.concatenate(self.sent), 145_012_500)[6_000:30_000]
        spectrum = np.abs(np.fft.rfft(heard * np.hanning(len(heard))))
        self.assertAlmostEqual(np.argmax(spectrum) * 12_000 / len(heard), 1_750, delta=2)
        self.assertEqual([entry.ended for entry in self.logged], ["released"])

    def test_nothing_reaches_the_seam_or_a_device(self):
        tree = ast.parse(Path(voice.__file__).read_text(encoding="utf-8"))
        called = {ast.unparse(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
        self.assertFalse({"transmit.request", "transmit.Key", "transmit.voice_audio"} & called)


if __name__ == "__main__":
    unittest.main()
