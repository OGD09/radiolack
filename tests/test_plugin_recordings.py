"""The plugins' recordings (docs/design/plugins.md, Inputs): an I/Q
recording of the recordings folder read back (recordings.IQReader), a
plugin's run decoding one as fast as its decoder takes it, and a plugin's
channel recorded (recordings.ChannelRecording) with the Doppler it
followed; then both in their radio: the plugin command's ``recording`` and
``channel_iq``, their refusals and the plugins state."""

from __future__ import annotations

import dataclasses
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from radiolack import recordings
from radiolack.plugins import core
from radiolack.plugins.core import PluginRun
from radiolack.recordings import ChannelRecording, IQReader, IQRecording, iq_samples, meta_name
from tests import probe_plugins
from tests.fakes import FAKE_CENTRE_HZ, FAKE_RATE_HZ
from tests.test_engine import RecordingCase, SimulatedBandSource, SimulatedBandSources, eventually
from tests.test_plugins_core import Changes, eventually as eventually_sync, tone
from tests.test_plugins_radio import channels_plan, plugin_entry

STARTED = 1_796_567_400.0       # 2026-12-06 14:30:00 UTC
RATE_HZ = 245_760.0
CENTRE_HZ = 145_000_000.0


class Reports:
    """What a recording's thread tells, kept."""

    def __init__(self) -> None:
        self.events: list[tuple[str, object]] = []
        self._lock = threading.Lock()

    def __call__(self, recording, event: str, value) -> None:
        with self._lock:
            self.events.append((event, value))


def written(folder: Path, recording: IQRecording, chunks) -> str:
    """Write ``chunks`` (data, centre, when, joined) into ``recording``,
    then wait for its files; its data file's name."""
    before = set(folder.iterdir())
    recording.start()
    for chunk in chunks:
        assert recording.write(*chunk)
    recording.stop()
    assert recording.join(10.0)
    [name] = [path.name for path in set(folder.iterdir()) - before if path.name.endswith(".sigmf-data")]
    return name


def cu8(samples: np.ndarray) -> bytes:
    """Complex samples within ±1 as rtl_tcp's unsigned bytes."""
    levels = np.empty(2 * len(samples), np.float32)
    levels[0::2], levels[1::2] = samples.real, samples.imag
    return np.clip(np.round(levels * 127.5 + 127.5), 0, 255).astype(np.uint8).tobytes()


class Folder(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def recording(self, datatype: str = "cu8", rate_hz: float = RATE_HZ, full_scale: float | None = None,
                  centre_hz: float = CENTRE_HZ) -> IQRecording:
        return IQRecording(self.folder, STARTED, centre_hz, rate_hz, hardware="a test receiver", make_folder=False,
                           report=Reports(), datatype=datatype, full_scale=full_scale)


class ReaderTest(Folder):
    def test_reads_back_each_capture_s_samples_centre_and_time(self) -> None:
        first, second = tone(30_000, 1000.0), tone(20_000, -5000.0)
        name = written(self.folder, self.recording(), [
            (cu8(first), CENTRE_HZ, STARTED + 30_000 / RATE_HZ, False),
            (cu8(second), CENTRE_HZ + 100_000.0, STARTED + 1.0, False)])
        reader = IQReader(self.folder, name)
        self.addCleanup(reader.close)
        self.assertEqual((reader.name, reader.rate_hz, reader.samples), (name, RATE_HZ, 50_000))
        self.assertEqual(reader.frequencies_hz, (CENTRE_HZ, CENTRE_HZ + 100_000.0))
        blocks = list(reader.blocks())
        self.assertEqual(reader.read, 50_000)
        # Each block within one capture, READ_BLOCK_S long at most, labelled with its centre.
        self.assertTrue(all(len(samples) <= round(recordings.READ_BLOCK_S * RATE_HZ) for samples, _, _ in blocks))
        centres = [centre for _, centre, _ in blocks]
        self.assertEqual(sorted(set(centres)), [CENTRE_HZ, CENTRE_HZ + 100_000.0])
        self.assertEqual(centres, sorted(centres))
        joined = np.concatenate([samples for samples, _, _ in blocks])
        expected = np.concatenate([iq_samples(cu8(first), "cu8"), iq_samples(cu8(second), "cu8")])
        np.testing.assert_array_equal(joined, expected)
        # Each block's time is its last sample's, from its capture's start, to the millisecond.
        first_end = [when for _, centre, when in blocks if centre == CENTRE_HZ][-1]
        self.assertAlmostEqual(first_end, STARTED + 30_000 / RATE_HZ, delta=1e-3)
        self.assertAlmostEqual(blocks[-1][2], STARTED + 1.0, delta=1e-3)

    def test_takes_each_format_as_the_sources_give_it(self) -> None:
        values = np.array([0.5 - 0.25j, -1 + 0.125j], np.complex64)
        for datatype, data, full_scale, expected in (
                ("cf32_le", values.astype("<c8").tobytes(), None, values),
                ("ci8", np.array([64, -32, -128, 16], np.int8).tobytes(), None, values),
                ("ci16_le", np.array([1024, -512, -2048, 256], "<i2").tobytes(), 2048.0, values)):
            with self.subTest(datatype=datatype):
                for path in self.folder.iterdir():
                    path.unlink()
                name = written(self.folder, self.recording(datatype, full_scale=full_scale),
                               [(data, CENTRE_HZ, STARTED, False)])
                reader = IQReader(self.folder, name)
                self.addCleanup(reader.close)
                [(samples, _, _)] = list(reader.blocks())
                self.assertEqual(samples.dtype, np.complex64)
                np.testing.assert_allclose(samples, expected, atol=1e-6)

    def test_a_capture_without_a_time_takes_the_previous_one_s_or_the_name_s(self) -> None:
        name = written(self.folder, self.recording(), [(cu8(tone(1000, 0.0)), CENTRE_HZ, STARTED + 10.0, False)])
        meta = self.folder / meta_name(name)
        metadata = json.loads(meta.read_text())
        metadata["captures"] = [{"core:sample_start": 0, "core:frequency": CENTRE_HZ},
                                {"core:sample_start": 500, "core:frequency": CENTRE_HZ}]
        meta.write_text(json.dumps(metadata))
        reader = IQReader(self.folder, name)
        self.addCleanup(reader.close)
        times = [when for _, _, when in reader.blocks()]
        self.assertAlmostEqual(times[0], STARTED + 500 / RATE_HZ, delta=1e-6)
        self.assertAlmostEqual(times[-1], STARTED + 1000 / RATE_HZ, delta=1e-6)

    def test_refuses_what_it_does_not_read(self) -> None:
        name = written(self.folder, self.recording(), [(cu8(tone(1000, 0.0)), CENTRE_HZ, STARTED, False)])
        meta = self.folder / meta_name(name)
        kept = meta.read_text()

        def with_meta(change) -> None:
            metadata = json.loads(kept)
            change(metadata)
            meta.write_text(json.dumps(metadata))

        for refusal, prepare in (
                ("^this I/Q recording's metadata is not JSON$", lambda: meta.write_text("{")),
                ("^Radiolack does not read I/Q in ri16_le$",
                 lambda: with_meta(lambda m: m["global"].update({"core:datatype": "ri16_le"}))),
                ("^this I/Q recording's metadata gives no sample rate$",
                 lambda: with_meta(lambda m: m["global"].pop("core:sample_rate"))),
                ("^this I/Q recording's metadata gives no sample rate$",
                 lambda: with_meta(lambda m: m["global"].update({"core:sample_rate": 10 ** 400}))),
                ("^this I/Q recording's metadata gives no format or no captures$",
                 lambda: with_meta(lambda m: m.update({"captures": []}))),
                ("^each capture of this I/Q recording needs its first sample and frequency$",
                 lambda: with_meta(lambda m: m["captures"][0].pop("core:frequency"))),
                ("^each capture of this I/Q recording needs its first sample and frequency$",
                 lambda: with_meta(lambda m: m["captures"].append(
                     {"core:sample_start": 10 ** 400, "core:frequency": 1.0}))),
                ("^this I/Q recording's captures are out of order$",
                 lambda: with_meta(lambda m: m["captures"].extend(
                     [{"core:sample_start": 10, "core:frequency": 1.0}, {"core:sample_start": 10,
                                                                         "core:frequency": 2.0}]))),
                ("^this I/Q recording's full scale is not a number above 0$",
                 lambda: with_meta(lambda m: m["global"].update({recordings.FULL_SCALE_FIELD: -1}))),
                ("^this I/Q recording has no metadata$", meta.unlink)):
            with self.subTest(refusal=refusal):
                meta.write_text(kept)
                prepare()
                with self.assertRaisesRegex(ValueError, refusal):
                    IQReader(self.folder, name)
        meta.write_text(kept)
        for bad in ("notes.txt", meta_name(name), "2026-12-06_14-30-00Z_aprs.txt", "../" + name):
            with self.subTest(name=bad), self.assertRaisesRegex(ValueError, "^only an I/Q recording"):
                IQReader(self.folder, bad)
        # A link stands for no recording.
        (self.folder / name).rename(self.folder / "elsewhere")
        os.symlink(self.folder / "elsewhere", self.folder / name)
        with self.assertRaisesRegex(ValueError, "^this I/Q recording cannot be read"):
            IQReader(self.folder, name)
        (self.folder / name).unlink()
        with self.assertRaisesRegex(ValueError, "^this I/Q recording is no longer there$"):
            IQReader(self.folder, name)


class ChannelRecordingTest(Folder):
    def test_notes_the_doppler_it_followed_once_a_second_at_most(self) -> None:
        rate_hz = 25_000.0
        recording = ChannelRecording(self.folder, STARTED, "probe_channel", 145_050_000.0, rate_hz,
                                     hardware="a test receiver", make_folder=False, report=Reports())
        recording.start()
        block = tone(2500, 0.0, rate_hz).astype("<c8").tobytes()      # 0.1 s
        for index in range(25):
            self.assertTrue(recording.write(block, 145_050_000.0, STARTED + (index + 1) * 0.1, index > 0,
                                            1000.0 - 10 * index))
        recording.stop()
        self.assertTrue(recording.join(10.0))
        self.assertEqual(recording.bytes, 25 * len(block))
        [name] = [path.name for path in self.folder.iterdir() if path.name.endswith(".sigmf-data")]
        self.assertEqual(name, "2026-12-06_14-30-00Z_145.050000MHz_0.025000MSps.sigmf-data")
        metadata = json.loads((self.folder / meta_name(name)).read_text())
        self.assertEqual(metadata["global"]["core:datatype"], "cf32_le")
        self.assertEqual(metadata["global"]["core:extensions"], [recordings.EXTENSION])
        self.assertEqual([capture["core:frequency"] for capture in metadata["captures"]], [145_050_000])
        self.assertEqual(metadata["annotations"], [
            {"core:sample_start": 0, recordings.DOPPLER_FIELD: 1000},
            {"core:sample_start": 25_000, recordings.DOPPLER_FIELD: 900},
            {"core:sample_start": 50_000, recordings.DOPPLER_FIELD: 800}])
        reader = IQReader(self.folder, name)
        self.addCleanup(reader.close)
        self.assertEqual((reader.rate_hz, reader.samples, reader.frequencies_hz), (rate_hz, 62_500, (145_050_000.0,)))

    def test_without_doppler_it_notes_none(self) -> None:
        name = written(self.folder, self.recording("cf32_le", 25_000.0),
                       [(tone(2500, 0.0, 25_000.0).astype("<c8").tobytes(), CENTRE_HZ, STARTED, False)])
        metadata = json.loads((self.folder / meta_name(name)).read_text())
        self.assertEqual(metadata["annotations"], [])
        self.assertNotIn("core:extensions", metadata["global"])


class Writer:
    """A channel's writer that keeps what it takes, ``takes`` writes at most."""

    def __init__(self, rate_hz: float, takes: int | None = None) -> None:
        self.rate_hz = rate_hz
        self.writes: list[tuple[int, float, float, bool, float | None]] = []
        self._takes = takes

    def write(self, data: bytes, centre_hz: float, when_s: float, joined: bool, doppler_hz=None) -> bool:
        if self._takes is not None and len(self.writes) >= self._takes:
            return False
        self.writes.append((len(data) // 8, centre_hz, when_s, joined, doppler_hz))
        return True


class RunTest(Folder):
    def start(self, plugin, settings=None, **options) -> tuple[PluginRun, Changes]:
        changes = Changes()
        run = PluginRun(plugin, settings if settings is not None else plugin.defaults(), changes, **options)

        def stop() -> None:
            run.stop()
            self.assertTrue(run.join(5.0))

        self.addCleanup(stop)
        return run, changes

    def test_decodes_a_recording_to_its_end_on_its_clock(self) -> None:
        count = round(2.05 * RATE_HZ)
        name = written(self.folder, self.recording(), [(cu8(tone(count, 1000.0)), CENTRE_HZ,
                                                        STARTED + count / RATE_HZ, False)])
        reader = IQReader(self.folder, name)
        run, _ = self.start(probe_plugins.PLUGIN, recording=reader)
        self.assertIs(run.recording, reader)
        eventually_sync(lambda: run.state == "stopped")
        self.assertEqual((run.why, run.ended, reader.read), (core.RECORDING_ENDED, True, count))
        self.assertTrue(reader._file.closed)
        [entity] = run.results.since(0)[0]
        self.assertEqual((entity["fields"]["samples"], entity["fields"]["frequency_hz"]), (count, CENTRE_HZ))
        self.assertAlmostEqual(entity["last_s"], STARTED + count / RATE_HZ, delta=1e-3)
        self.assertAlmostEqual(entity["first_s"], STARTED + recordings.READ_BLOCK_S, delta=1e-3)
        self.assertEqual(run.now_s(0.0), entity["last_s"])     # its entities age on its clock
        # The radio's samples go elsewhere.
        run.feed(tone(100, 0.0), RATE_HZ, CENTRE_HZ, 1.0)
        self.assertEqual(run.results.since(0)[0][0]["fields"]["samples"], count)

    def test_a_channel_comes_from_a_recording_as_from_the_span(self) -> None:
        count = round(1.0 * RATE_HZ)
        name = written(self.folder, self.recording(), [(cu8(tone(count, 52_000.0)), CENTRE_HZ, STARTED + 1, False)])
        run, _ = self.start(probe_plugins.CHANNEL, {"frequency_hz": 145_050_000.0, "width_hz": 10_000.0},
                            recording=IQReader(self.folder, name))
        eventually_sync(lambda: run.state == "stopped")
        [entity] = run.results.since(0)[0]
        self.assertAlmostEqual(entity["fields"]["strongest_hz"], 145_052_000.0, delta=20.0)

    def test_a_recording_loses_nothing_its_holes_show_by_the_times(self) -> None:
        first, second = (round(seconds * RATE_HZ) for seconds in (0.5, 0.4))
        name = written(self.folder, self.recording(), [
            (cu8(tone(first, 52_000.0)), CENTRE_HZ, STARTED + 0.5, False),
            # 2.5 s missing between them, and another centre, which makes the channel's filter again.
            (cu8(tone(second, 42_000.0)), CENTRE_HZ + 10_000.0, STARTED + 3.4, False)])
        for plugin in (probe_plugins.PLUGIN, probe_plugins.CHANNEL):
            with self.subTest(plugin=plugin.id):
                blocks: list[core.Block] = []
                keeping = dataclasses.replace(
                    plugin, make=lambda rate_hz, settings: SimpleNamespace(process=blocks.append))
                run, _ = self.start(keeping, {**plugin.defaults(), "frequency_hz": 145_050_000.0},
                                    recording=IQReader(self.folder, name))
                eventually_sync(lambda: run.state == "stopped")
                self.assertEqual((run.why, {block.lost_s for block in blocks}), (core.RECORDING_ENDED, {0.0}))
                holes = [after.time_s - before.time_s - len(after.samples) / after.rate_hz
                         for before, after in zip(blocks, blocks[1:])]
                self.assertAlmostEqual(max(holes), 2.5, delta=1e-3)     # a capture's time is to the millisecond
                holes.remove(max(holes))
                self.assertLess(max(map(abs, holes)), 1e-5)

    def test_a_decoder_never_idles_on_a_recording(self) -> None:
        self.enterContext(mock.patch.object(core, "IDLE_EVERY_S", 0.0))
        calls: list[float] = []

        class Idling:
            def process(self, block) -> None:
                return None

            def idle(self, time_s: float, context) -> None:
                calls.append(time_s)

        plugin = dataclasses.replace(probe_plugins.PLUGIN, make=lambda rate_hz, settings: Idling())
        count = round(1.0 * RATE_HZ)
        name = written(self.folder, self.recording(), [(cu8(tone(count, 0.0)), CENTRE_HZ, STARTED + 1, False)])
        run, _ = self.start(plugin, recording=IQReader(self.folder, name))
        eventually_sync(lambda: run.state == "stopped")
        self.assertEqual((run.why, calls), (core.RECORDING_ENDED, []))

    def test_a_stop_closes_the_recording_part_read(self) -> None:
        probe_plugins.RELEASE.clear()
        self.addCleanup(probe_plugins.RELEASE.set)
        count = round(2.0 * RATE_HZ)
        name = written(self.folder, self.recording(), [(cu8(tone(count, 0.0)), CENTRE_HZ, STARTED + 2, False)])
        reader = IQReader(self.folder, name)
        run, _ = self.start(probe_plugins.HELD, recording=reader)
        eventually_sync(lambda: reader.read > 0)
        run.stop()
        probe_plugins.RELEASE.set()
        self.assertTrue(run.join(5.0))
        self.assertTrue(reader._file.closed)
        self.assertFalse(run.ended)
        self.assertLess(reader.read, count)

    def test_hands_its_channel_to_its_writer_with_the_doppler_it_followed(self) -> None:
        shift = {"hz": 0.0}
        run, changes = self.start(probe_plugins.CHANNEL, {"frequency_hz": 145_050_000.0, "width_hz": 10_000.0},
                                  shift=lambda frequency_hz: shift["hz"])
        channel_rate = core.channel_rate(RATE_HZ, 25_000.0)
        writer = Writer(channel_rate)
        run.record_channel(writer)
        run.feed(tone(8192, 52_000.0), RATE_HZ, CENTRE_HZ, 1.0)
        eventually_sync(lambda: len(writer.writes) == 1)
        shift["hz"] = 1234.5
        run.feed(tone(8192, 52_000.0), RATE_HZ, CENTRE_HZ, 2.0)
        eventually_sync(lambda: len(writer.writes) == 2)
        # The filter keeps back those that do not make up whole outputs yet: a block's time is that of its last sample.
        up, down = core.channel_ratio(RATE_HZ, 25_000.0)
        self.assertEqual([write[1:] for write in writer.writes],
                         [(145_050_000.0, 1.0 - 8192 % down / RATE_HZ, False, None),
                          (145_050_000.0, 2.0 - 2 * 8192 % down / RATE_HZ, True, 1234.5)])
        self.assertEqual(sum(write[0] for write in writer.writes), 2 * 8192 // down * up)
        # A writer at another rate is let go, as one that can take no more.
        for other, why in ((Writer(channel_rate * 2), "rate"), (Writer(channel_rate, takes=0), "disk")):
            with self.subTest(why=why):
                before = changes.count
                run.record_channel(other)
                run.feed(tone(8192, 52_000.0), RATE_HZ, CENTRE_HZ, 3.0)
                eventually_sync(lambda: run.channel_iq_stopped == why)
                self.assertEqual(other.writes, [])
                self.assertGreater(changes.count, before)


class RadioTest(RecordingCase):
    """A plugin decoding a recording of the folder, and a plugin's channel
    recorded, in their radio."""

    def engine(self, *args, **options):
        return super().engine(*args, plugins=probe_plugins.NAMES + ("tests.probe_plugins:LISTENING",
                                                                    "tests.probe_plugins:SELF_RECORDING",
                                                                    "tests.probe_plugins:CHANNELS"), **options)

    def recorded(self, offset_hz: float = 52_000.0, seconds: float = 1.0, centre_hz: float = FAKE_CENTRE_HZ) -> str:
        """An I/Q recording of a tone in the recordings folder."""
        self.folder.mkdir(parents=True, exist_ok=True)
        count = round(seconds * FAKE_RATE_HZ)
        return written(self.folder, IQRecording(self.folder, STARTED, centre_hz, FAKE_RATE_HZ, hardware="a test",
                                                make_folder=False, report=Reports(), datatype="cu8"),
                       [(cu8(tone(count, offset_hz, FAKE_RATE_HZ)), centre_hz, STARTED + seconds, False)])

    async def test_decodes_a_recording_its_results_kept_once_read(self):
        engine = self.engine()
        radio = engine.radios[0]
        name = self.recorded()
        radio.configure_plugin({"id": "probe_channel", "run": True, "recording": name,
                                "settings": {"frequency_hz": 145_050_000.0}})
        await eventually(lambda: plugin_entry(radio.plugins_state(), "probe_channel")["state"] == "stopped")
        entry = plugin_entry(radio.plugins_state(), "probe_channel")
        self.assertEqual((entry["why"], entry["recording"]),
                         (core.RECORDING_ENDED, {"name": name, "seconds": 1.0, "read": 1.0, "ended": True}))
        self.assertEqual(radio.summary()["plugins"], [])
        run = radio._plugins._runs["probe_channel"]
        [found] = run.results.since(0)[0]
        self.assertAlmostEqual(found["fields"]["strongest_hz"], 145_052_000.0, delta=20.0)
        # Started again on the radio, it decodes the radio's samples.
        radio.configure_plugin({"id": "probe_channel", "run": True})
        entry = plugin_entry(radio.plugins_state(), "probe_channel")
        self.assertEqual((entry["state"], entry["recording"]), ("running", None))

    async def test_a_plugin_that_chooses_its_input_takes_its_channel(self):
        engine = self.engine()
        radio = engine.radios[0]
        name = self.recorded()
        radio.configure_plugin({"id": "probe_listening", "run": True, "recording": name,
                                "settings": {"listen": "audio", "frequency_hz": 145_050_000}})
        entry = lambda: plugin_entry(radio.plugins_state(), "probe_listening")      # noqa: E731
        host = radio._plugins
        # For this run alone: what the user chose stays as it was, in the state and in what is saved.
        self.assertEqual((entry()["settings"]["listen"], entry()["input"]), ("audio", "channel"))
        self.assertEqual(host._runs["probe_listening"]._settings["listen"], "channel")
        self.assertEqual(host.saved()["probe_listening"]["listen"], "audio")
        await eventually(lambda: entry()["state"] == "stopped")
        self.assertEqual((entry()["why"], entry()["input"]), (core.RECORDING_ENDED, "audio"))
        radio.configure_plugin({"id": "probe_listening", "run": True})
        self.assertEqual((entry()["input"], host._runs["probe_listening"]._settings["listen"]), ("audio", "audio"))

    async def test_a_setting_changed_while_a_recording_is_decoded_is_kept(self):
        engine = self.engine()
        radio = engine.radios[0]
        name = self.recorded(seconds=20.0)
        radio.configure_plugin({"id": "probe_listening", "run": True, "recording": name,
                                "settings": {"listen": "audio", "frequency_hz": 145_050_000}})
        host = radio._plugins
        run = host._runs["probe_listening"]
        with mock.patch.object(run, "configure", wraps=run.configure) as configure:
            # Listen is for the next run: this one's decoder is not made again.
            radio.configure_plugin({"id": "probe_listening", "settings": {"listen": "channel"}})
            radio.configure_plugin({"id": "probe_listening", "settings": {"listen": "audio"}})
            configure.assert_not_called()
            # The others reach this run too, which stays on its channel.
            radio.configure_plugin({"id": "probe_listening", "settings": {"frequency_hz": 145_060_000}})
            [given] = [call.args[0] for call in configure.call_args_list]
        self.assertTrue(run.active)
        self.assertEqual((given["listen"], given["frequency_hz"]), ("channel", 145_060_000))
        radio.configure_plugin({"id": "probe_listening", "run": False})
        entry = plugin_entry(radio.plugins_state(), "probe_listening")
        self.assertEqual((entry["settings"]["listen"], entry["settings"]["frequency_hz"]), ("audio", 145_060_000))
        self.assertEqual(host.saved()["probe_listening"]["listen"], "audio")

    async def test_every_shipped_plugin_s_listen_stays_as_it_was(self):
        host = super().engine(run=False).radios[0]._plugins
        found = {}
        for plugin_id, plugin in host._catalogue.items():
            if plugin.input_setting is None or plugin.own_channels is None:
                continue
            [setting] = [setting for setting in plugin.settings if setting.key == plugin.input_setting]
            for value, _ in setting.options:
                chosen = {**host._settings[plugin_id], plugin.input_setting: value}
                kept = dict(chosen)
                used = host._recording_settings(plugin, chosen)
                self.assertEqual((chosen, used), (kept, {**chosen, plugin.input_setting: plugin.own_channels}))
                found[plugin_id] = plugin.own_channels
        self.assertEqual(found, {"aprs": "channel", "pagers": "channel", "ft8": "channels",
                                 "fax": "channel"})

    async def test_a_plugin_of_several_channels_decodes_those_that_a_recording_holds(self):
        engine = self.engine()
        radio = engine.radios[0]
        name = self.recorded()
        engine.plan = channels_plan((round(FAKE_CENTRE_HZ) + 50_000, "A"), (round(FAKE_CENTRE_HZ) + 10_000_000, "B"))
        # Its Listen's "The VFO" goes to its channels, as a reserved receiver's.
        radio.configure_plugin({"id": "probe_channels", "run": True, "recording": name,
                                "settings": {"listen": "vfo"}})
        entry = lambda: plugin_entry(radio.plugins_state(), "probe_channels")
        self.assertEqual((entry()["settings"]["listen"], entry()["input"]), ("vfo", "channels"))
        await eventually(lambda: entry()["state"] == "stopped")
        self.assertEqual(entry()["why"], core.RECORDING_ENDED)
        [found] = radio._plugins._runs["probe_channels"].results.since(0)[0]
        self.assertEqual(found["key"], "A")
        self.assertAlmostEqual(found["fields"]["strongest_hz"], FAKE_CENTRE_HZ + 52_000.0, delta=20.0)
        # A recording that holds none of them, or a plan that names none, is refused, saying why.
        for plan, refusal in ((channels_plan((round(FAKE_CENTRE_HZ) + 10_000_000, "B")),
                               "^the recording holds none of Channels probe's channels$"),
                              (channels_plan(), "^Channels probe: the band plan names none of its channels$")):
            engine.plan = plan
            with self.subTest(refusal=refusal), self.assertRaisesRegex(ValueError, refusal):
                radio.configure_plugin({"id": "probe_channels", "run": True, "recording": name})

    async def test_refusals_change_nothing(self):
        engine = self.engine()
        radio = engine.radios[0]
        name = self.recorded()
        remote = engine.subscribe(device="phone")
        for changes, subscription, refusal in (
                ({"id": "probe_channel", "run": True, "recording": name}, remote,
                 "^a recording is decoded from this computer alone$"),
                ({"id": "probe_channel", "recording": name}, None,
                 "^a recording is decoded by a plugin's start, without a receiver$"),
                ({"id": "probe_reserving", "run": True, "reserve": True, "recording": name}, None,
                 "^a recording is decoded by a plugin's start, without a receiver$"),
                ({"id": "probe_channel", "run": True, "recording": 3}, None,
                 "^a recording to decode is named by its file$"),
                ({"id": "probe_audio", "run": True, "recording": name}, None,
                 "^Audio probe decodes the VFO's audio: it decodes no recording$"),
                ({"id": "probe_channel", "run": True, "recording": name, "settings": {"frequency_hz": 146e6}}, None,
                 r"^the recording does not hold Channel probe's channel, 146\.000 MHz$"),
                ({"id": "probe_reserving", "run": True, "recording": name}, None,
                 r"^the recording does not hold 1090\.000 MHz, where Reserving probe decodes$"),
                ({"id": "probe_channel", "run": True, "recording": "2026-12-06_14-30-00Z_aprs.txt"}, None,
                 "^only an I/Q recording of the recordings folder is decoded$")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, refusal):
                radio.configure_plugin(changes, subscription)
        for plugin_id in ("probe_channel", "probe_audio", "probe_reserving"):
            self.assertEqual(plugin_entry(radio.plugins_state(), plugin_id)["state"], "off")
        self.assertEqual(plugin_entry(radio.plugins_state(), "probe_channel")["settings"]["frequency_hz"],
                         144_907_120.0)
        radio.configure_plugin({"id": "probe", "run": True})
        with self.assertRaisesRegex(ValueError, "^Probe runs: stop it to decode a recording$"):
            radio.configure_plugin({"id": "probe", "run": True, "recording": name})

    async def test_records_a_plugin_s_channel_until_a_client_stops_it(self):
        engine = self.engine()
        radio = engine.radios[0]
        radio.configure_plugin({"id": "probe_channel", "run": True, "channel_iq": True,
                                "settings": {"frequency_hz": 145_050_000.0}})
        entry = lambda: plugin_entry(radio.plugins_state(), "probe_channel")     # noqa: E731
        await eventually(lambda: (entry()["channel_iq"] or {}).get("file") is not None)
        self.assertEqual(radio.summary()["recording"], ["channel"])
        name = entry()["channel_iq"]["file"]
        rate_hz = core.channel_rate(FAKE_RATE_HZ, 25_000.0)
        self.assertRegex(name, r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}Z_145\.050000MHz_0\.0\d{5}MSps\.sigmf-data$")
        self.assertEqual(radio.running_files(), {name, meta_name(name)})
        await eventually(lambda: entry()["channel_iq"]["bytes"] > 0, timeout=5)
        radio.configure_plugin({"id": "probe_channel", "channel_iq": False})
        self.assertEqual((entry()["channel_iq"], entry()["channel_iq_stopped"], entry()["state"]),
                         (None, None, "running"))
        self.assertEqual(radio.summary()["recording"], [])
        await self.stopped(engine)
        reader = IQReader(self.folder, name)
        self.addCleanup(reader.close)
        self.assertEqual((reader.rate_hz, reader.frequencies_hz), (rate_hz, (145_050_000.0,)))
        self.assertGreater(reader.samples, 0)

    async def test_a_plugin_records_its_channel_by_itself(self):
        engine = self.engine()
        radio = engine.radios[0]
        entry = lambda: plugin_entry(radio.plugins_state(), "probe_self_recording")     # noqa: E731
        radio.configure_plugin({"id": "probe_self_recording", "run": True, "settings": {"blocks": 60}})
        # Its recording starts at its first block and stops at its 60th, whatever the computer's pace.
        await eventually(lambda: entry()["channel_iq"] is not None, timeout=20)
        await eventually(lambda: entry()["channel_iq"] is None, timeout=30)
        self.assertEqual((entry()["channel_iq_stopped"], entry()["state"]), (None, "running"))
        await self.stopped(engine)
        [name] = [path.name for path in self.folder.glob("*.sigmf-data")]
        reader = IQReader(self.folder, name)
        self.addCleanup(reader.close)
        self.assertEqual(reader.frequencies_hz, (145_050_000.0,))
        self.assertGreater(reader.samples, 0)

    async def test_a_plugin_s_requests_to_record_are_taken_in_their_order(self):
        # Several may come before the host's next turn, as on a busy computer: none is lost.
        engine = self.engine()
        radio = engine.radios[0]
        host = radio._plugins
        radio.configure_plugin({"id": "probe_self_recording", "run": True, "settings": {"blocks": 100_000}})
        await eventually(lambda: (plugin_entry(radio.plugins_state(), "probe_self_recording")["channel_iq"]
                                  or {}).get("file") is not None, timeout=20)
        first = host._channel_iqs["probe_self_recording"]
        run = host._runs["probe_self_recording"]
        # A stop then a start: the recording let go and another begun.
        run.record_asked.extend([False, True])
        host._run_changed("probe_self_recording")
        self.assertEqual(list(run.record_asked), [])
        self.assertIsNot(host._channel_iqs["probe_self_recording"], first)
        # A stop, a start and a stop: let go, another begun, then let go too.
        run.record_asked.extend([False, True, False])
        with mock.patch.object(host, "configure", wraps=host.configure) as configure:
            host._run_changed("probe_self_recording")
        configure.assert_called_once_with({"id": "probe_self_recording", "channel_iq": True}, None)
        self.assertNotIn("probe_self_recording", host._channel_iqs)
        self.assertIsNone(plugin_entry(radio.plugins_state(), "probe_self_recording")["channel_iq_stopped"])
        await self.stopped(engine)

    async def test_a_plugin_s_own_recording_refused_is_said(self):
        engine = self.engine(SimulatedBandSource())
        radio = engine.radios[0]
        entry = lambda: plugin_entry(radio.plugins_state(), "probe_self_recording")     # noqa: E731
        with self.assertLogs("radiolack", "WARNING") as logs:
            radio.configure_plugin({"id": "probe_self_recording", "run": True,
                                    "settings": {"frequency_hz": 145_000_000.0}})
            await eventually(lambda: entry()["channel_iq_stopped"] is not None, timeout=10)
        self.assertEqual(entry()["channel_iq_stopped"], {"reason": "refused",
                                                         "detail": "the simulated band is not recorded"})
        self.assertIn("probe_self_recording's channel was not recorded", logs.output[-1])
        self.assertIsNone(entry()["channel_iq"])
        self.assertEqual(entry()["state"], "running")

    async def test_its_channel_s_recording_stops_with_it_and_is_refused_without_a_channel(self):
        engine = self.engine()
        radio = engine.radios[0]
        entry = lambda plugin_id: plugin_entry(radio.plugins_state(), plugin_id)     # noqa: E731
        for changes, refusal in (
                ({"id": "probe_channel", "channel_iq": True}, "^Channel probe does not run: start it to record"),
                ({"id": "probe", "run": True, "channel_iq": True},
                 "^Probe takes no channel: it decodes the receiver's samples$"),
                ({"id": "probe_channel", "run": True, "channel_iq": "yes"},
                 "^a plugin's channel is recorded or not: true or false$")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, refusal):
                radio.configure_plugin(changes)
        self.assertEqual(entry("probe")["state"], "off")
        radio.configure_plugin({"id": "probe_channel", "run": True, "channel_iq": True})
        await eventually(lambda: (entry("probe_channel")["channel_iq"] or {}).get("file") is not None)
        radio.configure_plugin({"id": "probe_channel", "run": False})
        self.assertEqual((entry("probe_channel")["channel_iq"], entry("probe_channel")["channel_iq_stopped"]),
                         (None, None))
        name = self.recorded()
        radio.configure_plugin({"id": "probe_channel", "run": True, "recording": name})
        with self.assertRaisesRegex(ValueError, "^Channel probe decodes a recording: its channel is not recorded$"):
            radio.configure_plugin({"id": "probe_channel", "channel_iq": True})

    async def test_never_on_the_simulated_band_which_stops_it(self):
        engine = self.engine(SimulatedBandSource())
        radio = engine.radios[0]
        with self.assertRaisesRegex(ValueError, "^the simulated band is not recorded$"):
            radio.configure_plugin({"id": "probe_channel", "run": True, "channel_iq": True})
        self.assertEqual(plugin_entry(radio.plugins_state(), "probe_channel")["state"], "off")
        # A recording is decoded on any radio, the simulated band's included.
        name = self.recorded()
        radio.configure_plugin({"id": "probe", "run": True, "recording": name})
        await eventually(lambda: plugin_entry(radio.plugins_state(), "probe")["state"] == "stopped")
        engine = self.engine(sources=SimulatedBandSources())
        radio = engine.radios[0]
        radio.configure_plugin({"id": "probe_channel", "run": True, "channel_iq": True})
        await eventually(lambda: (plugin_entry(radio.plugins_state(), "probe_channel")["channel_iq"] or {}).get(
            "file") is not None)
        with self.assertLogs("radiolack", "WARNING") as logs:
            radio.configure({"kind": "synthetic"})
        entry = plugin_entry(radio.plugins_state(), "probe_channel")
        self.assertEqual((entry["channel_iq"], entry["channel_iq_stopped"]), (None, {"reason": "source", "detail": ""}))
        self.assertIn("probe_channel's channel's recording stopped: the simulated band was chosen", logs.output[-1])
        self.assertNotIn(".sigmf", "".join(logs.output))


if __name__ == "__main__":
    unittest.main()
