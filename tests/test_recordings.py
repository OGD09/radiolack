"""Tests for the recordings: the folder, the names, the WAV and SigMF
files that a recording's thread writes and why it stops, the list of the
recordings, their deletion and their reading for a download. Every file
goes into a temporary folder, with synthetic audio and I/Q."""

import errno
import json
import os
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np

from radiolack import __version__, recordings
from radiolack.recordings import (AudioRecording, IQRecording, JournalRecording, check_folder, chosen_folder,
                                  default_folder, delete_recording, image_label, image_name, iq_name,
                                  is_recording_file, is_recording_name, journal_line, journal_name, list_recordings,
                                  meta_name, open_recording, recording_name, save_image, wav_header, wav_seconds)
from radiolack.report import unreported
from tests.fakes import captured_log
from tests.sigmf_check import check_sigmf

STARTED = 1_794_000_000.0       # 2026-11-06 21:20:00 UTC
NAME = "2026-11-06_21-20-00Z_145.500000MHz_NFM.wav"
IQ_NAME = "2026-11-06_21-20-00Z_145.000000MHz_2.400000MSps.sigmf-data"
IQ_META = "2026-11-06_21-20-00Z_145.000000MHz_2.400000MSps.sigmf-meta"
IQ_RATE = 2_400_000.0
JOURNAL = "2026-11-06_21-20-00Z_aprs.txt"
IMAGE = "2026-11-06_21-20-00Z_sstv_pd120.png"
PNG = b"\x89PNG\r\n\x1a\n" + bytes(40)      # its bytes are the plugin's: never read here
AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0     # permissions do not stop root


def tone(seconds: float, rate_hz: int = 12_000) -> bytes:
    """16-bit audio: a 1 kHz tone."""
    t = np.arange(round(seconds * rate_hz)) / rate_hz
    return (np.sin(2 * np.pi * 1000 * t) * 8000).astype("<i2").tobytes()


def write_wav(path: Path, seconds: float, rate_hz: int = 12_000) -> None:
    audio = tone(seconds, rate_hz)
    path.write_bytes(wav_header(rate_hz, len(audio)) + audio)


def iq(pairs: int, code: int = 0x81) -> bytes:
    """Raw I/Q as rtl_tcp sends it: ``pairs`` I/Q pairs of unsigned bytes,
    whose I byte tells them apart."""
    return bytes((code, 0x7E)) * pairs


class Reports:
    """What a recording's thread reported, in order, and when it stopped."""

    def __init__(self) -> None:
        self.events: list[tuple[str, object]] = []
        self.stopped = threading.Event()

    def __call__(self, _recording: recordings.Recording, event: str, value: object) -> None:
        self.events.append((event, value))
        if event == "stopped":
            self.stopped.set()

    def wait(self, test: unittest.TestCase) -> tuple[str | None, str]:
        test.assertTrue(self.stopped.wait(10), "the recording did not stop")
        return self.events[-1][1]

    @property
    def files(self) -> list[str]:
        return [value for event, value in self.events if event == "opened"]


class TemporaryFolder(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)


class FolderTest(TemporaryFolder):
    def test_the_default_folder_follows_xdg_data_home(self):
        self.assertEqual(default_folder({"XDG_DATA_HOME": "/data", "HOME": "/home/user"}),
                         Path("/data/radiolack/recordings"))
        for environ in ({"XDG_DATA_HOME": "relative", "HOME": "/home/user"}, {"HOME": "/home/user"}):
            with self.subTest(environ=environ):
                self.assertEqual(default_folder(environ), Path("/home/user/.local/share/radiolack/recordings"))

    def test_a_chosen_folder_is_a_full_path(self):
        self.assertIsNone(chosen_folder(None))
        self.assertIsNone(chosen_folder(""))
        self.assertEqual(chosen_folder("/media/radio/"), Path("/media/radio"))
        self.assertEqual(chosen_folder(" ~/Music "), Path.home() / "Music")
        for value in ("Music", "./x", 12, True, ["/x"], "/x\0y", "/" + "x" * 5000):
            with self.subTest(value=value), self.assertRaises(ValueError):
                chosen_folder(value)

    def test_checks_that_it_may_write_into_the_folder(self):
        check_folder(self.folder)
        with self.assertRaisesRegex(ValueError, "does not exist$"):
            check_folder(self.folder / "missing")
        (self.folder / "file").write_text("x")
        with self.assertRaisesRegex(ValueError, "is not a folder$"):
            check_folder(self.folder / "file")

    @unittest.skipIf(AS_ROOT, "root writes anywhere")
    def test_refuses_a_folder_it_may_not_write_into(self):
        locked = self.folder / "locked"
        locked.mkdir(mode=0o500)
        self.addCleanup(locked.chmod, 0o700)
        with self.assertRaisesRegex(ValueError, "^Radiolack may not write into "):
            check_folder(locked)


class NameTest(unittest.TestCase):
    def test_names_tell_the_start_in_utc_the_frequency_and_the_mode(self):
        self.assertEqual(recording_name(STARTED, 145_500_000.0, "NFM"), NAME)
        self.assertEqual(recording_name(STARTED + 0.9, 1_090_000_000.0, "AM", count=2),
                         "2026-11-06_21-20-00Z_1090.000000MHz_AM-2.wav")
        self.assertEqual(recording_name(STARTED, 7_074_250.0, "USB"), "2026-11-06_21-20-00Z_7.074250MHz_USB.wav")
        self.assertEqual(recording_name(STARTED, 9_420_000.0, "SAM"), "2026-11-06_21-20-00Z_9.420000MHz_SAM.wav")

    def test_only_its_own_names_are_recordings(self):
        for name in (NAME, NAME.replace(".wav", "-2.wav"), NAME.replace("NFM", "WFM"), NAME.replace("NFM", "SAM"),
                     NAME.replace("NFM", "AM").replace(".wav", "-3.wav")):
            with self.subTest(name=name):
                self.assertTrue(is_recording_name(name))
        for name in ("main.js", "../" + NAME, NAME + ".part", NAME.replace("NFM", "FM"), NAME.replace("NFM", "SSAM"),
                     NAME.replace(".wav", "-0.wav"), NAME.replace(".wav", "-1000.wav"), "." + NAME,
                     NAME.replace("Z_", "_"), NAME.replace("2026-11-06", "2026-13-06"),
                     NAME.replace("21-20-00", "24-20-00"), None, 12):
            with self.subTest(name=name):
                self.assertFalse(is_recording_name(name))

    def test_names_an_iq_recording_after_the_centre_frequency_and_the_sample_rate(self):
        self.assertEqual(iq_name(STARTED, 145e6, IQ_RATE), IQ_NAME)
        self.assertEqual(iq_name(STARTED, 433_920_000.0, 1_024_000.0, count=3),
                         "2026-11-06_21-20-00Z_433.920000MHz_1.024000MSps-3.sigmf-data")
        self.assertEqual(meta_name(IQ_NAME), IQ_META)
        with self.assertRaises(ValueError):
            meta_name(NAME)

    def test_an_iq_recording_is_its_data_file_and_its_metadata_downloads_too(self):
        self.assertTrue(is_recording_name(IQ_NAME))
        self.assertFalse(is_recording_name(IQ_META))    # listed and deleted with its data
        for name in (NAME, IQ_NAME, IQ_META, IQ_META.replace(".sigmf-meta", "-2.sigmf-meta")):
            with self.subTest(name=name):
                self.assertTrue(is_recording_file(name))
        for name in (IQ_NAME.replace("2.400000", "0.000000"), IQ_NAME.replace("2.400000", "2.4"),
                     IQ_NAME.replace(".sigmf-data", ".sigmf"), IQ_NAME.replace(".sigmf-data", ".sigmf-data.tmp"),
                     "." + IQ_META, "../" + IQ_META, IQ_NAME.replace("MSps", "MHz"), "notes.txt", None):
            with self.subTest(name=name):
                self.assertFalse(is_recording_file(name))


    def test_names_a_journal_after_its_start_and_its_plugin(self):
        self.assertEqual(journal_name(STARTED + 0.9, "aprs"), JOURNAL)
        self.assertEqual(journal_name(STARTED, "probe_2", count=4), "2026-11-06_21-20-00Z_probe_2-4.txt")
        self.assertEqual(journal_name(STARTED, "ism", suffix=".jsonl"), "2026-11-06_21-20-00Z_ism.jsonl")
        self.assertEqual(journal_name(STARTED, "ais", suffix=".nmea"), "2026-11-06_21-20-00Z_ais.nmea")
        for name in (JOURNAL, JOURNAL.replace(".txt", "-2.txt"), journal_name(STARTED, "probe_2"),
                     JOURNAL.replace(".txt", ".jsonl"), JOURNAL.replace(".txt", "-3.jsonl"),
                     JOURNAL.replace(".txt", ".nmea"), JOURNAL.replace(".txt", "-2.nmea")):
            with self.subTest(name=name):
                self.assertTrue(is_recording_name(name))
        for name in ("notes.txt", JOURNAL.replace("aprs", "2aprs"), JOURNAL.replace("aprs", "ap-Rs"),
                     JOURNAL.replace("aprs", "aprs-2rs"), JOURNAL.replace("aprs", "aprs-rs-"), JOURNAL.replace("aprs", "aprs--rs"),
                     JOURNAL.replace("aprs", "aprs-" + "r" * 17),
                     JOURNAL.replace("aprs", ""), JOURNAL.replace(".txt", ".log"), JOURNAL.replace(".txt", "-0.txt"),
                     JOURNAL.replace(".txt", ".json"), JOURNAL.replace(".txt", ".jsonl.txt"),
                     JOURNAL.replace(".txt", ".nmea0"), JOURNAL.replace(".txt", ".NMEA"),
                     "../" + JOURNAL, "." + JOURNAL):
            with self.subTest(name=name):
                self.assertFalse(is_recording_name(name))

    def test_names_an_image_after_its_start_its_plugin_and_its_label(self):
        self.assertEqual(image_name(STARTED + 0.9, "sstv", image_label("PD 120")), IMAGE)
        self.assertEqual(image_name(STARTED, "probe_2", "robotbw8", count=3),
                         "2026-11-06_21-20-00Z_probe_2_robotbw8-3.png")
        self.assertEqual([image_label(text) for text in ("Robot B&W 8", "Martin 1", "é", "", "x" * 40)],
                         ["robotbw8", "martin1", "image", "image", "x" * 32])
        for name in (IMAGE, IMAGE.replace(".png", "-2.png"), image_name(STARTED, "probe_2", "image")):
            with self.subTest(name=name):
                self.assertTrue(is_recording_name(name))
        for name in ("picture.png", IMAGE.replace("pd120", "PD120"), IMAGE.replace("pd120", "pd.120"),
                     IMAGE.replace("_pd120", ""), IMAGE.replace("sstv", "2sstv"), IMAGE.replace(".png", ".jpg"),
                     IMAGE.replace(".png", "-0.png"), IMAGE.replace("pd120", "x" * 33), "../" + IMAGE, "." + IMAGE):
            with self.subTest(name=name):
                self.assertFalse(is_recording_name(name))

    def test_a_journal_s_line_is_its_time_and_its_frame_on_one_line(self):
        self.assertEqual(journal_line(STARTED + 5.1234, "QX0AA>APRS:>Status"),
                         "2026-11-06T21:20:05.123Z QX0AA>APRS:>Status\n")
        self.assertEqual(journal_line(STARTED, "one\ntwo\r\nthree\rfour"),
                         "2026-11-06T21:20:00.000Z one two three four\n")
        # Mic-E's bytes are no line breaks.
        self.assertEqual(journal_line(STARTED, "QX0AA>APRS:`a\x1c\x1d\x1e\x1f\x7f"),
                         "2026-11-06T21:20:00.000Z QX0AA>APRS:`a\x1c\x1d\x1e\x1f\x7f\n")


class WavTest(unittest.TestCase):
    def test_a_header_gives_the_length(self):
        header = wav_header(12_000, 24_000)
        self.assertEqual(len(header), 44)
        self.assertEqual(wav_seconds(header, 44 + 24_000), 1.0)
        # A crash leaves the header behind the audio, or the audio behind the header.
        self.assertEqual(wav_seconds(wav_header(12_000, 12_000), 44 + 24_000), 0.5)
        self.assertEqual(wav_seconds(header, 44 + 12_000), 0.5)
        self.assertEqual(wav_seconds(wav_header(32_000, 0), 44), 0.0)

    def test_other_files_have_no_length(self):
        header = wav_header(12_000, 24_000)
        for other in (header[:40], b"RIFX" + header[4:], header[:20] + b"\x02\x00" + header[22:],
                      header[:24] + b"\x00\x00\x00\x00" + header[28:]):
            with self.subTest(other=other):
                self.assertIsNone(wav_seconds(other, 44 + 24_000))


class AudioRecordingTest(TemporaryFolder):
    def record(self, folder: Path | None = None, make_folder: bool = True, mode: str = "NFM") -> Reports:
        reports = Reports()
        self.recording = AudioRecording(folder or self.folder, STARTED, 145_500_000.0, mode,
                                        make_folder=make_folder, report=reports)
        self.recording.start()
        self.addCleanup(self.recording.join, 10)
        self.addCleanup(self.recording.stop)
        return reports

    def test_writes_a_wav_file_readable_by_the_user_only(self):
        folder = self.folder / "data" / "radiolack" / "recordings"
        reports = self.record(folder)
        for _ in range(3):
            self.assertTrue(self.recording.write(tone(0.5), 12_000))
        self.recording.stop()
        self.assertEqual(reports.wait(self), (None, ""))
        self.assertEqual(reports.files, [NAME])
        path = folder / NAME
        with wave.open(str(path)) as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()),
                             (1, 2, 12_000, 18_000))
            self.assertEqual(wav.readframes(18_000), tone(0.5) * 3)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        for made in (folder, folder.parent):
            self.assertEqual(made.stat().st_mode & 0o777, 0o700)

    def test_the_header_follows_each_write(self):
        reports = self.record()
        self.assertTrue(self.recording.write(tone(1.0, 32_000), 32_000))
        path = self.folder / NAME
        deadline = time.monotonic() + 5
        # Read while it records, as after a crash.
        while not (path.exists() and wav_seconds(path.read_bytes()[:44], path.stat().st_size) == 1.0):
            self.assertLess(time.monotonic(), deadline, "the header did not follow the write")
            time.sleep(0.05)
        with wave.open(str(path)) as wav:
            self.assertEqual((wav.getframerate(), wav.getnframes()), (32_000, 32_000))
        self.recording.stop()
        reports.wait(self)

    def test_no_audio_leaves_no_file(self):
        reports = self.record()
        self.recording.stop()
        self.assertEqual(reports.wait(self), (None, ""))
        self.assertEqual(reports.files, [])
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_a_name_taken_gets_a_number(self):
        (self.folder / NAME).write_bytes(b"taken")
        reports = self.record()
        self.recording.write(tone(0.1), 12_000)
        self.recording.stop()
        reports.wait(self)
        self.assertEqual(reports.files, [NAME.replace(".wav", "-2.wav")])
        self.assertEqual((self.folder / NAME).read_bytes(), b"taken")

    def test_does_not_start_when_space_is_short(self):
        with mock.patch.object(recordings, "MIN_FREE_BYTES", 2 ** 62):
            reports = self.record()
            self.assertEqual(reports.wait(self), ("space", ""))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_stops_when_space_falls_short(self):
        reports = self.record()
        self.recording.write(tone(0.1), 12_000)
        while not reports.files:
            time.sleep(0.05)
        with mock.patch.object(recordings, "MIN_FREE_BYTES", 2 ** 62):
            self.assertEqual(reports.wait(self), ("space", ""))
        with wave.open(str(self.folder / NAME)) as wav:
            self.assertEqual(wav.getnframes(), 1200)

    def test_stops_once_the_file_is_full(self):
        with mock.patch.object(recordings, "WAV_DATA_LIMIT", 10_000):
            reports = self.record()
            self.recording.write(tone(1.0), 12_000)
            self.assertEqual(reports.wait(self), ("full", ""))
        with wave.open(str(self.folder / NAME)) as wav:
            self.assertEqual(wav.getnframes(), 5_000)

    def test_stops_on_a_disk_error(self):
        reports = self.record()
        failure = OSError(errno.ENOSPC, "No space left on device")
        with mock.patch.object(recordings, "_write_all", side_effect=failure):
            self.recording.write(tone(0.1), 12_000)
            self.assertEqual(reports.wait(self), ("disk", "No space left on device"))

    def test_an_error_that_no_one_expects_stops_it_and_is_logged(self):
        unexpected = ("disk", "an unexpected error, which Radiolack's error output gives")
        with mock.patch.object(recordings, "_write_all", side_effect=RuntimeError("a test")):
            for for_a_pass in (False, True):
                with self.subTest(for_a_pass=for_a_pass), captured_log() as log:
                    with unreported(for_a_pass):
                        reports = self.record()
                    self.recording.write(tone(0.1), 12_000)
                    self.assertEqual(reports.wait(self), unexpected)
                    self.assertEqual(log.output, ["the recording stopped on an error"])
                    self.assertEqual(log.reported,
                                     [] if for_a_pass else ["the recording stopped on an error (RuntimeError: a test)"])

    def test_one_made_or_stopped_for_a_pass_stays_out_of_the_problem_reports(self):
        with unreported():
            self.record()
        self.assertTrue(self.recording.unreported)
        self.recording.stop()
        self.assertTrue(self.recording.unreported)
        self.record()
        self.assertFalse(self.recording.unreported)
        with unreported():
            self.recording.stop()
        self.assertTrue(self.recording.unreported)

    def test_a_chosen_folder_that_went_stops_it(self):
        reports = self.record(self.folder / "unplugged", make_folder=False)
        self.assertEqual(reports.wait(self), ("disk", "No such file or directory"))
        self.assertFalse((self.folder / "unplugged").exists())

    def test_too_much_waiting_for_the_disk_is_refused(self):
        self.record()
        with mock.patch.object(recordings, "PENDING_LIMIT_BYTES", 30_000):
            self.assertTrue(self.recording.write(tone(1.0), 12_000))
            self.assertFalse(self.recording.write(tone(1.0), 12_000))


class IQRecordingTest(TemporaryFolder):
    def record(self, folder: Path | None = None, make_folder: bool = True) -> Reports:
        reports = Reports()
        self.recording = IQRecording(folder or self.folder, STARTED, 145e6, IQ_RATE, hardware="RTL-SDR",
                                     make_folder=make_folder, report=reports)
        self.recording.start()
        self.addCleanup(self.recording.join, 10)
        self.addCleanup(self.recording.stop)
        return reports

    def captures(self) -> list[dict] | None:
        """The captures of the metadata as it is now, or None before it is written."""
        try:
            return json.loads((self.folder / IQ_META).read_text(encoding="ascii"))["captures"]
        except FileNotFoundError:
            return None

    def wait_for(self, condition) -> None:
        deadline = time.monotonic() + 5
        while not condition():
            self.assertLess(time.monotonic(), deadline, "the condition never held")
            time.sleep(0.02)

    def test_writes_the_samples_and_their_metadata_readable_by_the_user_only(self):
        folder = self.folder / "data" / "radiolack" / "recordings"
        reports = self.record(folder)
        self.recording.hardware = "RTL-SDR, Rafael Micro R820T"    # once rtl_tcp named its tuner
        when = STARTED + 10
        self.assertTrue(self.recording.write(iq(1200), 145e6, when, False))
        self.assertTrue(self.recording.write(iq(1200), 145e6, when + 0.001, True))
        self.assertTrue(self.recording.write(iq(2400, 0x90), 433.92e6, when + 2, False))   # retuned
        self.assertTrue(self.recording.write(iq(240, 0x90), 433.92e6, when + 3, False))    # after a gap
        self.recording.stop()
        self.assertEqual(reports.wait(self), (None, ""))
        self.assertEqual(reports.files, [IQ_NAME])
        self.assertEqual((folder / IQ_NAME).read_bytes(), iq(2400) + iq(2640, 0x90))
        self.assertEqual(json.loads((folder / IQ_META).read_text(encoding="ascii")), {
            "global": {"core:datatype": "cu8", "core:sample_rate": 2_400_000, "core:version": "1.0.0",
                       "core:hw": "RTL-SDR, Rafael Micro R820T", "core:recorder": f"Radiolack {__version__}"},
            # Each capture starts with its first sample: its chunk's length before the chunk came.
            "captures": [
                {"core:sample_start": 0, "core:frequency": 145_000_000, "core:datetime": "2026-11-06T21:20:09.999Z"},
                {"core:sample_start": 2400, "core:frequency": 433_920_000,
                 "core:datetime": "2026-11-06T21:20:11.999Z"},
                {"core:sample_start": 4800, "core:frequency": 433_920_000,
                 "core:datetime": "2026-11-06T21:20:12.999Z"},
            ],
            "annotations": [],
        })
        check_sigmf(self, folder / IQ_NAME, folder / IQ_META)
        for path in (folder / IQ_NAME, folder / IQ_META):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(sorted(path.name for path in folder.iterdir()), [IQ_NAME, IQ_META])   # nothing else

    def test_the_metadata_follows_the_captures_while_it_records(self):
        with mock.patch.object(recordings, "META_INTERVAL_S", 0.0):
            reports = self.record()
            self.recording.write(iq(100), 145e6, STARTED, False)
            # Read while it records, as after a crash.
            self.wait_for(lambda: self.captures() is not None)
            self.assertEqual([capture["core:frequency"] for capture in self.captures()], [145_000_000])
            self.recording.write(iq(100), 146e6, STARTED + 1, False)
            self.wait_for(lambda: len(self.captures()) == 2)
            self.recording.stop()
            reports.wait(self)
        self.assertEqual([capture["core:sample_start"] for capture in self.captures()], [0, 100])

    def test_the_metadata_is_written_at_most_every_interval_and_at_the_end(self):
        with mock.patch.object(recordings, "META_INTERVAL_S", 3600.0):
            reports = self.record()
            self.recording.write(iq(100), 145e6, STARTED, False)
            self.wait_for(lambda: self.captures() is not None)      # the first, at once
            self.recording.write(iq(100), 146e6, STARTED + 1, False)
            time.sleep(3 * recordings.WRITE_INTERVAL_S)
            self.assertEqual(len(self.captures()), 1)
            self.recording.stop()
            reports.wait(self)
        self.assertEqual([capture["core:frequency"] for capture in self.captures()], [145_000_000, 146_000_000])

    def test_no_samples_leave_no_file(self):
        reports = self.record()
        self.recording.stop()
        self.assertEqual(reports.wait(self), (None, ""))
        self.assertEqual(reports.files, [])
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_a_name_taken_by_either_file_gets_a_number(self):
        (self.folder / IQ_NAME).write_bytes(b"taken")
        lone = IQ_META.replace(".sigmf-meta", "-2.sigmf-meta")     # metadata whose data went
        (self.folder / lone).write_text("{}")
        reports = self.record()
        self.recording.write(iq(10), 145e6, STARTED, False)
        self.recording.stop()
        reports.wait(self)
        self.assertEqual(reports.files, [IQ_NAME.replace(".sigmf-data", "-3.sigmf-data")])
        self.assertEqual(((self.folder / IQ_NAME).read_bytes(), (self.folder / lone).read_text()), (b"taken", "{}"))

    def test_does_not_start_when_space_is_short(self):
        with mock.patch.object(recordings, "MIN_FREE_BYTES", 2 ** 62):
            reports = self.record()
            self.assertEqual(reports.wait(self), ("space", ""))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_stops_when_space_falls_short_with_its_metadata(self):
        reports = self.record()
        self.recording.write(iq(100), 145e6, STARTED, False)
        while not reports.files:
            time.sleep(0.05)
        with mock.patch.object(recordings, "MIN_FREE_BYTES", 2 ** 62):
            self.assertEqual(reports.wait(self), ("space", ""))
        self.assertEqual((self.folder / IQ_NAME).read_bytes(), iq(100))
        self.assertEqual(len(self.captures()), 1)

    def test_stops_on_a_disk_error(self):
        reports = self.record()
        failure = OSError(errno.ENOSPC, "No space left on device")
        with mock.patch.object(recordings, "_write_all", side_effect=failure):
            self.recording.write(iq(10), 145e6, STARTED, False)
            self.assertEqual(reports.wait(self), ("disk", "No space left on device"))
        self.assertEqual([path.name for path in self.folder.iterdir()], [IQ_NAME])      # no metadata, no temporary file

    def test_too_much_waiting_for_the_disk_is_refused(self):
        self.record()
        with mock.patch.object(recordings, "IQ_PENDING_LIMIT_BYTES", 30_000), \
                mock.patch.object(recordings, "IQ_PENDING_S", 0.001):     # 9600 bytes at 2.4 MS/s
            self.assertTrue(self.recording.write(iq(15_000), 145e6, STARTED, False))
            self.assertFalse(self.recording.write(iq(1), 145e6, STARTED, True))

    def test_what_may_wait_for_the_disk_follows_the_rate_and_the_format(self):
        # A millisecond's worth, at least 40 kB: as 2 s, at least 64 MiB, but smaller.
        cases = ((IQ_RATE, "cu8", 40_000),      # 4800 bytes: the floor
                 (8e6, "ci16_le", 40_000),      # 32 kB: the floor again
                 (8e6, "cf32_le", 64_000))      # 64 MB a second
        for rate_hz, datatype, limit in cases:
            with self.subTest(datatype=datatype), mock.patch.object(recordings, "IQ_PENDING_S", 0.001), \
                    mock.patch.object(recordings, "IQ_PENDING_LIMIT_BYTES", 40_000):
                recording = IQRecording(self.folder, STARTED, 145e6, rate_hz, hardware="test", make_folder=False,
                                        report=Reports(), datatype=datatype)
                pair_bytes = recordings.IQ_DATATYPES[datatype]
                # Not started: what it takes only waits.
                self.assertTrue(recording.write(bytes(limit - pair_bytes), 145e6, STARTED, False))
                self.assertTrue(recording.write(bytes(pair_bytes), 145e6, STARTED, True))
                self.assertFalse(recording.write(bytes(pair_bytes), 145e6, STARTED, True))

    def test_writes_each_format_with_its_full_scale_where_it_is_not_its_types(self):
        cases = (("ci8", None, np.int8), ("ci16_le", 2048.0, np.dtype("<i2")), ("ci16_le", None, np.dtype("<i2")),
                 ("cf32_le", None, np.dtype("<f4")))
        for datatype, full_scale, component in cases:
            with self.subTest(datatype=datatype, full_scale=full_scale):
                folder = self.folder / f"{datatype}-{full_scale}"
                reports = Reports()
                recording = IQRecording(folder, STARTED, 145e6, 2_000_000.0, hardware="SoapySDR test, test-tuner",
                                        make_folder=True, report=reports, datatype=datatype, full_scale=full_scale)
                recording.start()
                self.addCleanup(recording.join, 10)
                samples = (np.arange(-1000, 1000, dtype=np.float64) / 1000 * 100).astype(component)
                self.assertTrue(recording.write(samples.tobytes(), 145e6, STARTED + 1, False))
                self.assertTrue(recording.write(samples[:400].tobytes(), 433e6, STARTED + 2, False))
                recording.stop()
                self.assertEqual(reports.wait(self), (None, ""))
                name = iq_name(STARTED, 145e6, 2_000_000.0)
                self.assertEqual((folder / name).read_bytes(), samples.tobytes() + samples[:400].tobytes())
                metadata = check_sigmf(self, folder / name, folder / meta_name(name))
                described = metadata["global"]
                self.assertEqual((described["core:datatype"], described.get("radiolack:full_scale")),
                                 (datatype, full_scale))
                self.assertEqual("core:extensions" in described, full_scale is not None)
                # 1000 pairs, then 200, whatever their size: each capture's first sample, and the time it
                # came, its chunk's length (0.5 ms, then 0.1 ms) before the chunk did.
                self.assertEqual([(capture["core:sample_start"], capture["core:frequency"], capture["core:datetime"])
                                  for capture in metadata["captures"]],
                                 [(0, 145_000_000, "2026-11-06T21:20:00.999Z"),
                                  (1000, 433_000_000, "2026-11-06T21:20:01.999Z")])

    def test_the_format_is_the_first_given(self):
        recording = IQRecording(self.folder, STARTED, 145e6, IQ_RATE, hardware="test", make_folder=False,
                                report=Reports(), datatype=None)
        self.assertIsNone(recording.pair_bytes)
        with self.assertRaisesRegex(ValueError, "format comes before its samples"):
            recording.write(iq(1), 145e6, STARTED, False)
        for datatype, full_scale in (("cu16", None), ("ci16_le", 0.0), ("ci16_le", float("nan"))):
            with self.subTest(datatype=datatype, full_scale=full_scale), self.assertRaises(ValueError):
                recording.take_format(datatype, full_scale)
        self.assertTrue(recording.take_format("ci16_le", 2048.0))
        self.assertTrue(recording.take_format("ci16_le", 2048.0))
        self.assertFalse(recording.take_format("ci16_le", None))
        self.assertFalse(recording.take_format("ci8", None))
        self.assertEqual((recording.datatype, recording.full_scale, recording.pair_bytes), ("ci16_le", 2048.0, 4))

    def test_writes_as_soon_as_a_batch_waits(self):
        with mock.patch.object(recordings, "WRITE_INTERVAL_S", 3600.0), \
                mock.patch.object(recordings, "WRITE_BATCH_BYTES", 1000):
            reports = self.record()
            self.recording.write(iq(100), 145e6, STARTED, False)       # less: it waits
            self.recording.write(iq(500), 145e6, STARTED, True)        # 1200 bytes: written at once
            self.wait_for(lambda: (self.folder / IQ_NAME).exists()
                          and (self.folder / IQ_NAME).stat().st_size == 1200)
            self.recording.stop()
            reports.wait(self)

    def test_never_takes_the_disk_under_its_limit(self):
        written = []

        def free(_recording):
            # What stays free: 3000 bytes above the limit, less what it wrote.
            done = (self.folder / IQ_NAME).stat().st_size if (self.folder / IQ_NAME).exists() else 0
            written.append(done)
            return recordings.MIN_FREE_BYTES + 3000 - done

        with mock.patch.object(IQRecording, "_free_bytes", free):
            reports = self.record()
            self.recording.write(iq(1000), 145e6, STARTED, False)      # 2000 bytes: 1000 above the limit
            self.wait_for(lambda: reports.files)
            self.recording.write(iq(1000), 145e6, STARTED, True)       # 2000 more would go under it
            self.assertEqual(reports.wait(self), ("space", ""))
        self.assertEqual((self.folder / IQ_NAME).read_bytes(), iq(1000))
        self.assertEqual(len(self.captures()), 1)


class JournalRecordingTest(TemporaryFolder):
    def record(self, folder: Path | None = None, make_folder: bool = True) -> Reports:
        reports = Reports()
        self.recording = JournalRecording(folder or self.folder, STARTED, "aprs", make_folder=make_folder,
                                          report=reports)
        self.recording.start()
        self.addCleanup(self.recording.join, 10)
        self.addCleanup(self.recording.stop)
        return reports

    def test_writes_a_line_per_frame_readable_by_the_user_only(self):
        folder = self.folder / "data" / "radiolack" / "recordings"
        reports = self.record(folder)
        self.assertTrue(self.recording.write([(STARTED + 1, "QX0AA>APRS:>One")]))
        self.assertTrue(self.recording.write([(STARTED + 2.5, "QX0AB>APRS:>Caf\u00e9")]))
        self.assertTrue(self.recording.write([]))       # a block without a frame
        raw = b"QX0AC>APRS:`a\x1c\xff".decode("utf-8", errors="surrogateescape")     # as ax25's raw TNC2
        self.assertTrue(self.recording.write([(STARTED + 3, raw)]))
        self.recording.stop()
        self.assertEqual(reports.wait(self), (None, ""))
        self.assertEqual(reports.files, [JOURNAL])
        path = folder / JOURNAL
        data = ("2026-11-06T21:20:01.000Z QX0AA>APRS:>One\n2026-11-06T21:20:02.500Z QX0AB>APRS:>Caf\u00e9\n"
                .encode("utf-8") + b"2026-11-06T21:20:03.000Z QX0AC>APRS:`a\x1c\xff\n")
        self.assertEqual(path.read_bytes(), data)       # the bytes that are not UTF-8 as they came
        self.assertEqual(self.recording.bytes, len(data))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)

    def test_json_lines_hold_each_object_alone_in_a_jsonl_file(self):
        reports = Reports()
        self.recording = JournalRecording(self.folder, STARTED, "ism", make_folder=True, report=reports,
                                          suffix=".jsonl")
        self.recording.start()
        self.addCleanup(self.recording.join, 10)
        self.addCleanup(self.recording.stop)
        lines = ['{"time": "2026-11-06T21:20:01.000Z", "model": "Nexus-TH", "id": "90"}',
                 '{"time": "2026-11-06T21:20:02.000Z", "model": "Rubicson", "id": "7"}']
        self.assertTrue(self.recording.write([(STARTED + 1, lines[0]), (STARTED + 2, lines[1])]))
        self.recording.stop()
        self.assertEqual(reports.wait(self), (None, ""))
        name = "2026-11-06_21-20-00Z_ism.jsonl"
        self.assertEqual(reports.files, [name])
        self.assertEqual((self.folder / name).read_text(), f"{lines[0]}\n{lines[1]}\n")
        # Listed as a journal, beside an older Radiolack's in text and a file named otherwise, left out.
        (self.folder / JOURNAL).write_text("2026-11-06T21:20:01.000Z QX0AA>APRS:>Status\n")
        (self.folder / "notes.jsonl").write_text("{}\n")
        listed = {entry["name"]: (entry["kind"], entry["mode"]) for entry in list_recordings(self.folder)["files"]}
        self.assertEqual(listed, {name: ("journal", "ism"), JOURNAL: ("journal", "aprs")})

    def test_nmea_sentences_hold_each_sentence_alone_in_a_nmea_file(self):
        reports = Reports()
        self.recording = JournalRecording(self.folder, STARTED, "ais", make_folder=True, report=reports,
                                          suffix=".nmea")
        self.recording.start()
        self.addCleanup(self.recording.join, 10)
        self.addCleanup(self.recording.stop)
        lines = ["\\c:1794000001*5C\\!AIVDM,1,1,,A,0,0*26", "\\c:1794000002*5F\\!AIVDM,1,1,,B,0,0*25"]
        self.assertTrue(self.recording.write([(STARTED + 1, lines[0]), (STARTED + 2, lines[1])]))
        self.recording.stop()
        self.assertEqual(reports.wait(self), (None, ""))
        name = "2026-11-06_21-20-00Z_ais.nmea"
        self.assertEqual(reports.files, [name])
        self.assertEqual((self.folder / name).read_text(), f"{lines[0]}\n{lines[1]}\n")
        listed = {entry["name"]: (entry["kind"], entry["mode"]) for entry in list_recordings(self.folder)["files"]}
        self.assertEqual(listed, {name: ("journal", "ais")})

    def record_parts(self) -> Reports:
        reports = Reports()
        self.recording = JournalRecording(self.folder, STARTED, "ft8", make_folder=True, report=reports,
                                          headless=True, parts=("ft8", "wspr"))
        self.recording.start()
        self.addCleanup(self.recording.join, 10)
        self.addCleanup(self.recording.stop)
        return reports

    def test_a_journal_in_parts_writes_a_file_per_part_at_its_first_line(self):
        reports = self.record_parts()
        ft8_lines = ["231221_120430    14.074 Rx FT8    -12  0.4 1234 CQ Q1ABC HM73",
                     "231221_120445    14.074 Rx FT8     -3  0.1  987 Q1ABC Q2DEF -05"]
        wspr_line = "231221 1204 -24  0.70  14.0971380  Q7WS HJ40 37           -1"
        self.assertTrue(self.recording.write([(STARTED + 1, ft8_lines[0], "ft8")]))
        self.wait_for(lambda: reports.files)
        self.assertEqual(reports.files, ["2026-11-06_21-20-00Z_ft8-ft8.txt"])     # no file for WSPR yet
        self.assertTrue(self.recording.write([(STARTED + 2, wspr_line, "wspr"), (STARTED + 3, ft8_lines[1], "ft8")]))
        self.recording.stop()
        self.assertEqual(reports.wait(self), (None, ""))
        self.assertEqual([event for event, _ in reports.events].count("stopped"), 1)
        names = ["2026-11-06_21-20-00Z_ft8-ft8.txt", "2026-11-06_21-20-00Z_ft8-wspr.txt"]
        self.assertEqual(reports.files, names)
        # Each line alone, holding its time, without the head.
        self.assertEqual((self.folder / names[0]).read_text(), f"{ft8_lines[0]}\n{ft8_lines[1]}\n")
        self.assertEqual((self.folder / names[1]).read_text(), f"{wspr_line}\n")
        self.assertEqual(self.recording.bytes, sum((self.folder / name).stat().st_size for name in names))
        for name in names:
            self.assertEqual((self.folder / name).stat().st_mode & 0o777, 0o600)
        # Listed, downloaded and deleted as journals of their plugin, apart from each other.
        listed = {entry["name"]: (entry["kind"], entry["mode"]) for entry in list_recordings(self.folder)["files"]}
        self.assertEqual(listed, {name: ("journal", "ft8") for name in names})
        file, size = open_recording(self.folder, names[1])
        with file:
            self.assertEqual(file.read().decode(), f"{wspr_line}\n")
        delete_recording(self.folder, names[1])
        self.assertEqual([path.name for path in self.folder.iterdir()], [names[0]])

    def test_a_part_whose_names_are_taken_gets_a_number_of_its_own(self):
        (self.folder / "2026-11-06_21-20-00Z_ft8-wspr.txt").write_text("taken")
        reports = self.record_parts()
        self.recording.write([(STARTED, "A", "ft8"), (STARTED, "B", "wspr")])
        self.recording.stop()
        reports.wait(self)
        self.assertEqual(reports.files, ["2026-11-06_21-20-00Z_ft8-ft8.txt", "2026-11-06_21-20-00Z_ft8-wspr-2.txt"])

    def test_a_journal_in_parts_stops_whole_once_when_space_falls_short(self):
        reports = self.record_parts()
        self.recording.write([(STARTED, "A", "ft8"), (STARTED, "B", "wspr")])
        self.wait_for(lambda: len(reports.files) == 2)
        with mock.patch.object(recordings, "MIN_FREE_BYTES", 2 ** 62):
            self.recording.write([(STARTED + 1, "C", "wspr")])
            self.assertEqual(reports.wait(self), ("space", ""))
        self.assertEqual([event for event, _ in reports.events].count("stopped"), 1)
        self.assertEqual((self.folder / "2026-11-06_21-20-00Z_ft8-ft8.txt").read_text(), "A\n")
        self.assertEqual((self.folder / "2026-11-06_21-20-00Z_ft8-wspr.txt").read_text(), "B\n")

    def test_a_journal_in_parts_refuses_a_line_without_its_part_and_parts_that_name_no_file(self):
        self.record_parts()
        for lines in ([(STARTED, "A")], [(STARTED, "A", "ft4")]):
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                self.recording.write(lines)
        for parts in (("ft8", "ft8"), ("FT8",), ("8ft",), ("a-b",), ("r" * 17,)):
            with self.subTest(parts=parts), self.assertRaises(ValueError):
                JournalRecording(self.folder, STARTED, "ft8", make_folder=True, report=Reports(), parts=parts)

    def wait_for(self, condition) -> None:
        deadline = time.monotonic() + 10
        while not condition():
            self.assertLess(time.monotonic(), deadline, "timed out")
            time.sleep(0.02)

    def test_a_journal_s_suffix_is_one_of_its_formats(self):
        with self.assertRaises(ValueError):
            JournalRecording(self.folder, STARTED, "ais", make_folder=True, report=Reports(), suffix=".log")

    def test_no_frame_leaves_no_file_and_a_name_taken_gets_a_number(self):
        reports = self.record()
        self.recording.stop()
        self.assertEqual(reports.wait(self), (None, ""))
        self.assertEqual(list(self.folder.iterdir()), [])
        (self.folder / JOURNAL).write_text("taken")
        reports = self.record()
        self.recording.write([(STARTED, "F")])
        self.recording.stop()
        reports.wait(self)
        self.assertEqual(reports.files, [JOURNAL.replace(".txt", "-2.txt")])
        self.assertEqual((self.folder / JOURNAL).read_text(), "taken")

    def test_refuses_a_plugin_id_that_names_no_file(self):
        for plugin_id in ("", "2aprs", "a/b", "../x"):
            with self.subTest(plugin_id=plugin_id), self.assertRaises(ValueError):
                JournalRecording(self.folder, STARTED, plugin_id, make_folder=True, report=Reports())

    def test_stops_when_space_falls_short_or_on_a_disk_error(self):
        with mock.patch.object(recordings, "MIN_FREE_BYTES", 2 ** 62):
            reports = self.record()
            self.assertEqual(reports.wait(self), ("space", ""))
        self.assertEqual(list(self.folder.iterdir()), [])
        reports = self.record()
        failure = OSError(errno.EIO, "Input/output error")
        with mock.patch.object(recordings, "_write_all", side_effect=failure):
            self.recording.write([(STARTED, "F")])
            self.assertEqual(reports.wait(self), ("disk", "Input/output error"))

    def test_what_may_wait_for_the_disk_outlasts_a_slow_disk_s_stall(self):
        # ADS-B near a hub: 2,000 frames a second of about 50 bytes, through 10 s of a stalled USB key.
        self.assertGreaterEqual(recordings.PENDING_LIMIT_BYTES, 10 * 2_000 * 50)
        self.record()
        line = (STARTED, "*8D4840D6202CC371C32CE0576098;")
        with mock.patch.object(recordings, "_write_all", side_effect=lambda *_: time.sleep(1)):    # a stalled disk
            self.assertTrue(self.recording.write([line] * 2_000))       # its first batch, stalled
            accepted = sum(self.recording.write([line] * 2_000) for _ in range(10))
        self.assertEqual(accepted, 10)

    def test_too_much_waiting_for_the_disk_is_refused(self):
        self.record()
        with mock.patch.object(recordings, "PENDING_LIMIT_BYTES", 150):     # 112 bytes, then 86 more
            self.assertTrue(self.recording.write([(STARTED, "x" * 30), (STARTED, "x" * 30)]))
            self.assertFalse(self.recording.write([(STARTED, "x" * 60)]))


class ListTest(TemporaryFolder):
    def test_lists_the_recordings_newest_first(self):
        first, second = NAME, recording_name(STARTED + 60, 9_420_000.0, "SAM")
        again = NAME.replace(".wav", "-2.wav")
        for name, seconds in ((first, 1.0), (second, 0.5), (again, 2.0)):
            write_wav(self.folder / name, seconds)
        (self.folder / "notes.txt").write_text("not a recording")
        (self.folder / recording_name(STARTED + 120, 145e6, "NFM")).mkdir()
        os.symlink(self.folder / first, self.folder / recording_name(STARTED + 180, 145e6, "NFM"))
        listed = list_recordings(self.folder, running={second})
        self.assertEqual(listed["files"], [
            {"name": second, "kind": "audio", "started": STARTED + 60, "frequency_hz": 9_420_000, "mode": "SAM",
             "bytes": 44 + 12_000, "seconds": 0.5, "running": True},
            {"name": again, "kind": "audio", "started": STARTED, "frequency_hz": 145_500_000, "mode": "NFM",
             "bytes": 44 + 48_000, "seconds": 2.0, "running": False},
            {"name": first, "kind": "audio", "started": STARTED, "frequency_hz": 145_500_000, "mode": "NFM",
             "bytes": 44 + 24_000, "seconds": 1.0, "running": False},
        ])
        self.assertEqual((listed["more"], listed["problem"]), (0, ""))
        self.assertIsInstance(listed["free_bytes"], int)

    def test_lists_an_iq_recording_as_its_data_with_its_metadata(self):
        write_wav(self.folder / NAME, 1.0)
        meta_text = '{"global": {"core:datatype": "cu8"}}'
        (self.folder / IQ_NAME).write_bytes(iq(240_000))       # 0.1 s
        (self.folder / IQ_META).write_text(meta_text)
        other = iq_name(STARTED + 60, 433_920_000.0, 1_024_000.0)
        (self.folder / other).write_bytes(iq(1_024_000))       # without its metadata: of a length unknown
        (self.folder / meta_name(iq_name(STARTED + 120, 145e6, IQ_RATE))).write_text("{}")     # without its data
        listed = list_recordings(self.folder, running={other, meta_name(other)})
        self.assertEqual(listed["files"], [
            {"name": other, "kind": "iq", "started": STARTED + 60, "frequency_hz": 433_920_000, "mode": "I/Q",
             "bytes": 2_048_000, "seconds": None, "running": True, "rate_hz": 1_024_000, "meta": None},
            {"name": NAME, "kind": "audio", "started": STARTED, "frequency_hz": 145_500_000, "mode": "NFM",
             "bytes": 44 + 24_000, "seconds": 1.0, "running": False},
            {"name": IQ_NAME, "kind": "iq", "started": STARTED, "frequency_hz": 145_000_000, "mode": "I/Q",
             "bytes": 480_000 + len(meta_text), "seconds": 0.1, "running": False, "rate_hz": 2_400_000,
             "meta": IQ_META},
        ])

    def test_lists_a_journal_with_its_plugin_and_its_size(self):
        write_wav(self.folder / NAME, 1.0)
        later = journal_name(STARTED + 60, "aprs")
        (self.folder / later).write_text("2026-11-06T21:21:00.000Z F\n")
        listed = list_recordings(self.folder, running={later})
        self.assertEqual(listed["files"], [
            {"name": later, "kind": "journal", "started": STARTED + 60, "frequency_hz": None, "mode": "aprs",
             "bytes": 27, "seconds": None, "running": True},
            {"name": NAME, "kind": "audio", "started": STARTED, "frequency_hz": 145_500_000, "mode": "NFM",
             "bytes": 44 + 24_000, "seconds": 1.0, "running": False},
        ])

    def test_lists_an_image_with_its_plugin_and_its_size(self):
        write_wav(self.folder / NAME, 1.0)
        later = image_name(STARTED + 60, "sstv", "robot36")
        (self.folder / later).write_bytes(PNG)
        listed = list_recordings(self.folder)
        self.assertEqual(listed["files"], [
            {"name": later, "kind": "image", "started": STARTED + 60, "frequency_hz": None, "mode": "sstv",
             "bytes": len(PNG), "seconds": None, "running": False},
            {"name": NAME, "kind": "audio", "started": STARTED, "frequency_hz": 145_500_000, "mode": "NFM",
             "bytes": 44 + 24_000, "seconds": 1.0, "running": False},
        ])

    def test_an_iq_recordings_length_follows_the_format_its_metadata_gives(self):
        cases = (("ci8", 2.0), ("ci16_le", 1.0), ("cf32_le", 0.5), ("cf32_be", 0.5), ("cu16_le", None))
        for datatype, seconds in cases:
            with self.subTest(datatype=datatype):
                # A description that quotes another format first is not taken for the format.
                metadata = {"global": {"core:description": '"core:datatype": "ci8"', "core:datatype": datatype,
                                       "core:sample_rate": 2_400_000, "core:version": "1.0.0"},
                            "captures": [], "annotations": []}
                (self.folder / IQ_META).write_text(json.dumps(metadata, indent=2))
                (self.folder / IQ_NAME).write_bytes(bytes(9_600_000))
                [entry] = list_recordings(self.folder)["files"]
                self.assertEqual((entry["seconds"], entry["meta"]), (seconds, IQ_META))
        # A format beyond the part read is not known.
        (self.folder / IQ_META).write_text(" " * recordings.META_HEAD_BYTES + '{"global": {"core:datatype": "ci8"}}')
        [entry] = list_recordings(self.folder)["files"]
        self.assertEqual((entry["seconds"], entry["meta"]), (None, IQ_META))

    def test_lists_the_latest_only(self):
        for minute in range(5):
            write_wav(self.folder / recording_name(STARTED + 60 * minute, 145e6, "NFM"), 0.1)
        listed = list_recordings(self.folder, limit=2)
        self.assertEqual([entry["name"] for entry in listed["files"]],
                         [recording_name(STARTED + 240, 145e6, "NFM"), recording_name(STARTED + 180, 145e6, "NFM")])
        self.assertEqual(listed["more"], 3)

    def test_a_file_that_is_not_wav_has_no_length(self):
        (self.folder / NAME).write_bytes(b"not a wav file")
        [entry] = list_recordings(self.folder)["files"]
        self.assertEqual((entry["bytes"], entry["seconds"]), (14, None))

    def test_a_folder_not_made_yet_holds_none(self):
        listed = list_recordings(self.folder / "not" / "made")
        self.assertEqual((listed["files"], listed["more"], listed["problem"]), ([], 0, ""))
        self.assertIsInstance(listed["free_bytes"], int)    # that of the folders above

    @unittest.skipIf(AS_ROOT, "root reads anywhere")
    def test_tells_when_the_folder_cannot_be_read(self):
        locked = self.folder / "locked"
        locked.mkdir(mode=0o300)
        self.addCleanup(locked.chmod, 0o700)
        listed = list_recordings(locked)
        self.assertEqual(listed["files"], [])
        self.assertRegex(listed["problem"], r"cannot be read: Permission denied\.$")


class DeleteAndReadTest(TemporaryFolder):
    def test_deletes_a_recording(self):
        write_wav(self.folder / NAME, 0.1)
        delete_recording(self.folder, NAME)
        self.assertFalse((self.folder / NAME).exists())
        with self.assertRaises(FileNotFoundError):
            delete_recording(self.folder, NAME)

    def test_deletes_nothing_else(self):
        (self.folder / "notes.txt").write_text("kept")
        with self.assertRaises(ValueError):
            delete_recording(self.folder, "notes.txt")
        target = self.folder / "target.wav"
        write_wav(target, 0.1)
        os.symlink(target, self.folder / NAME)
        with self.assertRaises(ValueError):
            delete_recording(self.folder, NAME)
        self.assertTrue(target.exists() and (self.folder / NAME).is_symlink())

    def test_deletes_an_iq_recording_with_its_metadata(self):
        (self.folder / IQ_NAME).write_bytes(iq(10))
        (self.folder / IQ_META).write_text("{}")
        with self.assertRaises(ValueError):
            delete_recording(self.folder, IQ_META)      # it goes with its data
        delete_recording(self.folder, IQ_NAME)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_an_iq_recording_without_its_metadata_and_a_link_in_its_place(self):
        (self.folder / IQ_NAME).write_bytes(iq(10))
        delete_recording(self.folder, IQ_NAME)          # without its metadata
        self.assertEqual(list(self.folder.iterdir()), [])
        target = self.folder / "target.json"
        target.write_text("{}")
        (self.folder / IQ_NAME).write_bytes(iq(10))
        os.symlink(target, self.folder / IQ_META)
        delete_recording(self.folder, IQ_NAME)
        self.assertEqual(sorted(path.name for path in self.folder.iterdir()), [IQ_META, "target.json"])

    def test_reads_an_iq_recording_and_its_metadata(self):
        for name, content in ((IQ_NAME, iq(10)), (IQ_META, b"{}")):
            (self.folder / name).write_bytes(content)
            file, size = open_recording(self.folder, name)
            with file:
                self.assertEqual((file.read(), size), (content, len(content)))

    def test_reads_a_recording(self):
        write_wav(self.folder / NAME, 0.5)
        file, size = open_recording(self.folder, NAME)
        with file:
            self.assertEqual(file.read(), (self.folder / NAME).read_bytes())
        self.assertEqual(size, 44 + 12_000)

    def test_deletes_and_reads_a_journal(self):
        (self.folder / JOURNAL).write_text("line\n")
        file, size = open_recording(self.folder, JOURNAL)
        with file:
            self.assertEqual((file.read(), size), (b"line\n", 5))
        delete_recording(self.folder, JOURNAL)
        self.assertEqual(list(self.folder.iterdir()), [])
        # In JSON lines and in NMEA too, and nothing else named so.
        others = []
        for name in (JOURNAL.replace("aprs.txt", "ism.jsonl"), JOURNAL.replace("aprs.txt", "ais.nmea")):
            (self.folder / name).write_text("{}\n")
            file, size = open_recording(self.folder, name)
            with file:
                self.assertEqual((file.read(), size), (b"{}\n", 3))
            delete_recording(self.folder, name)
            suffix = name[name.rindex("."):]
            others += [f"notes{suffix}", name.replace(suffix, ".json"), f"{name}{suffix}",
                       name.replace("2026", "26"), name.replace("Z_", "_")]
        for other in others:
            (self.folder / other).write_text("{}\n")
            with self.subTest(name=other):
                with self.assertRaises(ValueError):
                    delete_recording(self.folder, other)
                with self.assertRaises(FileNotFoundError):
                    open_recording(self.folder, other)
        self.assertEqual(sorted(path.name for path in self.folder.iterdir()), sorted(set(others)))

    def test_each_shipped_plugin_s_journal_keeps_its_file_s_suffix(self):
        # The text journals, ADS-B's AVR, APRS's TNC2, LoRa's, NAVTEX's and ACARS's lines, keep their common head
        # in a .txt file.
        from radiolack.plugins import PLUGINS
        from radiolack.plugins.core import load_plugins
        from radiolack.radio import _JOURNAL_SUFFIXES
        formats = {plugin.id: plugin.journal for plugin in load_plugins(PLUGINS).values() if plugin.journal}
        self.assertEqual({plugin_id: _JOURNAL_SUFFIXES.get(journal, recordings.JOURNAL_SUFFIX)
                          for plugin_id, journal in formats.items()},
                         {"adsb": ".txt", "aprs": ".txt", "ism": ".jsonl", "ais": ".nmea",
                          "pagers": ".txt", "ft8": ".txt", "lora": ".txt", "navtex": ".txt", "acars": ".txt"})
        self.assertEqual(journal_name(STARTED, "adsb"), "2026-11-06_21-20-00Z_adsb.txt")
        # FT8 and WSPR's, WSJT-X's lines in a .txt file per mode, without the head.
        from radiolack.plugins.core import HEADLESS_JOURNALS
        self.assertEqual({plugin_id for plugin_id, journal in formats.items() if journal in HEADLESS_JOURNALS},
                         {"ism", "ais", "ft8"})

    def test_deletes_and_reads_an_image(self):
        (self.folder / IMAGE).write_bytes(PNG)
        file, size = open_recording(self.folder, IMAGE)
        with file:
            self.assertEqual((file.read(), size), (PNG, len(PNG)))
        delete_recording(self.folder, IMAGE)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_reads_nothing_else(self):
        target = self.folder / "secret.txt"
        target.write_text("secret")
        os.symlink(target, self.folder / NAME)
        other = NAME.replace(".wav", "-2.wav")
        os.mkfifo(self.folder / other)      # a named pipe would block a reader without its writer
        for name in (NAME, other, "secret.txt", "../secret.txt", NAME.replace(".wav", "-3.wav")):
            with self.subTest(name=name), self.assertRaises(FileNotFoundError):
                open_recording(self.folder, name)


class SaveImageTest(TemporaryFolder):
    """A plugin's image saved: a file of its own, under the first name not
    taken, readable by the user alone, its folder made where asked, never
    when the disk would fall short."""

    def test_saves_each_under_a_name_of_its_own(self):
        folder = self.folder / "made"
        first = save_image(folder, STARTED, "sstv", "PD 120", PNG, make_folder=True)
        second = save_image(folder, STARTED, "sstv", "PD 120", PNG + b"x", make_folder=False)
        self.assertEqual((first, second), (IMAGE, IMAGE.replace(".png", "-2.png")))
        self.assertEqual((folder / first).read_bytes(), PNG)
        self.assertEqual((folder / second).read_bytes(), PNG + b"x")
        self.assertEqual((folder / first).stat().st_mode & 0o777, 0o600)
        with mock.patch.object(recordings, "MAX_COUNT", 2), self.assertRaises(FileExistsError):
            save_image(folder, STARTED, "sstv", "PD 120", PNG, make_folder=False)

    def test_an_image_s_views_each_under_a_name_of_its_own(self):
        colour = save_image(self.folder, STARTED, "meteor", "N2-4", PNG, make_folder=False, view="colour")
        channel = save_image(self.folder, STARTED, "meteor", "N2-4", PNG, make_folder=False, view="ch1")
        again = save_image(self.folder, STARTED, "meteor", "N2-4", PNG, make_folder=False, view="ch1")
        stamp = IMAGE.split("_sstv_")[0]
        self.assertEqual((colour, channel, again), (f"{stamp}_meteor_n24-colour.png", f"{stamp}_meteor_n24-ch1.png",
                                                    f"{stamp}_meteor_n24-ch1-2.png"))
        self.assertEqual({entry["name"] for entry in list_recordings(self.folder)["files"]}, {colour, channel, again})

    def test_refuses_what_it_cannot_save(self):
        with self.assertRaises(FileNotFoundError):
            save_image(self.folder / "missing", STARTED, "sstv", "Robot 36", PNG, make_folder=False)
        with self.assertRaisesRegex(ValueError, "^no image named after a plugin named '2x'$"):
            save_image(self.folder, STARTED, "2x", "Robot 36", PNG, make_folder=False)
        with mock.patch.object(recordings, "MIN_FREE_BYTES", 2 ** 62), \
                self.assertRaisesRegex(ValueError, "^less than 2 GiB would stay free on its disk$"):
            save_image(self.folder, STARTED, "sstv", "Robot 36", PNG, make_folder=False)
        # A disk error leaves no file.
        with mock.patch.object(recordings, "_write_all", side_effect=OSError(errno.EIO, "I/O error")), \
                self.assertRaises(OSError):
            save_image(self.folder, STARTED, "sstv", "Robot 36", PNG, make_folder=False)
        self.assertEqual(list(self.folder.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
