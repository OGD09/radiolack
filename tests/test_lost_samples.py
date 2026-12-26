"""What a decoder is told that it missed of its input (``Block.lost_s``,
docs/design/plugins.md, Lost samples): each loss once, whatever lost it,
and nothing while the samples follow; by the plugins' core alone, then
through a radio, from its source, then with rtl_tcp's client and the
computer held up, in Radiolack's process and in a radio's.

The samples tell on their own: the receiver's are numbered, and a channel
holds a tone of the span's timeline. A decoder's blocks laid end to end,
``lost_s`` between them, must give each sample its number and keep the
tone's phase. The sources' own losses: tests/test_rtltcp.py and
tests/test_soapy.py."""

from __future__ import annotations

import asyncio
import dataclasses
import os
import signal
import tempfile
import threading
import time
import unittest
from collections.abc import Callable, Sequence
from pathlib import Path
from unittest import mock

import numpy as np

from radiolack.engine import Engine, Source
from radiolack.plugins import core
from radiolack.plugins.core import Block, ChannelInput, Plugin, PluginRun
from radiolack.radio import Radio
from radiolack.radioproxy import RadioProcess
from radiolack.sources import Sources
from tests import probe_plugins
from tests.fakes import FAKE_RATE_HZ, FAKE_RTL_TCP, FakeRtlTcpRuns, FakeSource, captured_log
from tests.test_engine import FakeSources, OtherSource, eventually as reached
from tests.test_plugins_core import eventually

PLAN = ((145_064_000, "one"), (144_968_000, "two"))     # the channels', at CHANNEL_HZ and OTHER_HZ
RATE_HZ = 256_000.0             # 25 of a channel's samples, at 25 kHz, for 256
CENTRE_HZ = 145_000_000.0
CHANNEL_HZ = CENTRE_HZ + 64_000.0
OTHER_HZ = CENTRE_HZ - 32_000.0
TONE_HZ = 2_718.3               # from a channel's centre
BLOCK = 8_016                   # a multiple of 16 but not of 256: the filters hold some samples over
START_S = 1_000.0


def span(start: int, count: int, centre_hz: float = CENTRE_HZ) -> np.ndarray:
    """The receiver's ``count`` samples from the one numbered ``start``: a
    tone in each channel. The channels lie a sixteenth of the rate or its
    multiples from every centre here: blocks and losses of 16 samples or
    their multiples leave their tones' phase as it is."""
    index = start + np.arange(count)
    return sum(0.1 * np.exp(2j * np.pi * ((channel_hz + TONE_HZ - centre_hz) / RATE_HZ * index % 1.0))
               for channel_hz in (CHANNEL_HZ, OTHER_HZ)).astype(np.complex64)


def numbered(start: int, count: int) -> np.ndarray:
    """Samples that hold their numbers, exactly up to 2**24."""
    return np.arange(start, start + count).astype(np.complex64)


class Keeping:
    """A decoder that keeps its blocks in ``blocks``, waiting at each for
    ``gate``, if any."""

    def __init__(self, blocks: list[Block], gate: threading.Event | None = None) -> None:
        self._blocks, self._gate = blocks, gate

    def process(self, block: Block) -> None:
        if self._gate is not None:
            self._gate.wait(10.0)
        self._blocks.append(block)


class Carrying(Keeping):
    def carry(self, previous: Keeping) -> None:
        pass


class LostSamplesCase(unittest.TestCase):
    def start(self, plugin: Plugin, kind: type[Keeping] = Keeping, queue_s: float = 60.0,
              plan: Sequence[tuple[int, str]] = PLAN, **settings) -> PluginRun:
        """``plugin`` running with ``settings``, its decoder keeping its
        blocks, on a timeline of its own."""
        self.blocks: list[Block] = []
        self.gate = threading.Event()
        self.gate.set()
        self.at = 0             # the next sample's number on the span's timeline
        blocks, gate = self.blocks, self.gate
        plugin = dataclasses.replace(plugin, make=lambda rate_hz, chosen: kind(blocks, gate))
        run = PluginRun(plugin, {**plugin.defaults(), **settings}, lambda: None, queue_s=queue_s,
                        plan=lambda: tuple(plan))
        self.addCleanup(lambda: (gate.set(), run.stop(), self.assertTrue(run.join(5.0))))
        self.run_ = run
        return run

    def feed(self, count: int = BLOCK, lost: int = 0, centre_hz: float = CENTRE_HZ,
             made: Callable[..., np.ndarray] = span, **options) -> None:
        """The next ``count`` samples of the timeline, after ``lost`` that
        the receiver's source lost."""
        self.at += lost
        samples = made(self.at, count, centre_hz) if made is span else made(self.at, count)
        self.at += count
        self.run_.feed(samples, RATE_HZ, centre_hz, START_S + self.at / RATE_HZ, lost_s=lost / RATE_HZ, **options)

    def given(self, channels: int = 1) -> list[Block]:
        """The blocks given to the decoder, once the latest one fed, longer
        than a filter holds, came on each of the ``channels``."""
        latest_s = START_S + (self.at - 256) / RATE_HZ
        eventually(lambda: sum(block.time_s > latest_s for block in list(self.blocks)) >= channels)
        return list(self.blocks)

    def assert_told(self, blocks: list[Block], missing: list[int]) -> None:
        """What each block says is missing before it, in samples of the span's."""
        self.assertEqual([round(block.lost_s * RATE_HZ, 3) for block in blocks], missing)

    def assert_follows(self, blocks: list[Block], tone_hz: float = TONE_HZ) -> None:
        """A channel's ``blocks``, laid end to end with what each says is
        missing before it, keep the tone's phase; each block's time is its
        last sample's."""
        first = blocks[0]
        rate_hz, position, phases = first.rate_hz, 0.0, []
        for block in blocks:
            position += block.lost_s * rate_hz + len(block.samples)
            phases.append(np.angle(block.samples[-1] * np.exp(-2j * np.pi * (tone_hz * position / rate_hz % 1.0))))
            self.assertAlmostEqual(block.time_s - first.time_s, (position - len(first.samples)) / rate_hz, places=9)
        self.assertLess(np.ptp(np.unwrap(phases)), 0.01)        # a sample at RATE_HZ turns it by 0.07


class FollowingTest(LostSamplesCase):
    """Nothing is missing while the samples follow: 0.0 exactly."""

    SIZES = (8_016, 16, 16, 240, 4_096, 9_984, 32, 256, 16, 7_504)      # some without a whole sample of the channels'

    def test_whatever_the_input(self) -> None:
        cases = (("receiver", probe_plugins.PLUGIN, {}, 0),
                 ("channel", probe_plugins.CHANNEL, {"frequency_hz": CHANNEL_HZ}, 1),
                 ("channels", probe_plugins.CHANNELS, {}, 2), ("vfo", probe_plugins.CHANNELS, {"listen": "vfo"}, 0))
        for name, plugin, settings, channels in cases:
            with self.subTest(input=name):
                self.start(plugin, **settings)
                for number, count in enumerate(self.SIZES * 4):
                    # The VFO, moving, misses nothing.
                    self.feed(count, vfo_hz=CENTRE_HZ + 1_000.0 * number)
                blocks = self.given(max(channels, 1))
                self.assertGreater(len(blocks), 20)
                self.assertEqual({block.lost_s for block in blocks}, {0.0})
                found = {block.channel for block in blocks}
                if channels:
                    self.assertEqual(len(found), channels)
                    for channel in found:
                        self.assert_follows([block for block in blocks if block.channel == channel])

    def test_the_audio(self) -> None:
        self.start(probe_plugins.AUDIO)
        for number in range(20):
            self.run_.feed(np.zeros(400, np.int16), 12_000.0, CENTRE_HZ, number / 30, mode="USB")
        eventually(lambda: len(self.blocks) == 20)
        self.assertEqual({block.lost_s for block in self.blocks}, {0.0})


class LossesTest(LostSamplesCase):
    def test_what_the_source_lost_comes_with_the_next_block(self) -> None:
        lost = (5_000, 0, 1, 0, 0, 700_000, 0)      # the first block's, before the plugin's start, is not told
        self.start(probe_plugins.PLUGIN)
        for count in lost:
            self.feed(lost=count, made=numbered)
        blocks = self.given()
        self.assert_told(blocks, [0, *lost[1:]])
        for before, after in zip(blocks, blocks[1:]):
            self.assertEqual(after.samples[0].real - before.samples[-1].real - 1, round(after.lost_s * RATE_HZ))

    def test_each_channel_is_told_what_the_source_lost(self) -> None:
        self.start(probe_plugins.CHANNELS)
        lost = (0, 0, 4_816, 0, 16, 160_000, 0)
        for count in lost:
            self.feed(lost=count)
        blocks = self.given(2)
        for name in ("one", "two"):
            channel = [block for block in blocks if block.channel.label == name]
            self.assert_told(channel, list(lost))
            self.assert_follows(channel)

    def test_what_the_queue_drops_adds_up_with_what_was_missing_already(self) -> None:
        self.enterContext(captured_log())       # the plugin behind
        for plugin, settings, made in ((probe_plugins.PLUGIN, {}, numbered),
                                       (probe_plugins.CHANNEL, {"frequency_hz": CHANNEL_HZ}, span)):
            with self.subTest(plugin=plugin.id):
                run = self.start(plugin, queue_s=3.5 * BLOCK / RATE_HZ, **settings)     # three blocks wait at most
                self.gate.clear()
                self.feed(made=made)
                eventually(lambda: not run._queue)          # noqa: SLF001 - the decoder holds the first block
                for lost in (0, 1_600, 0, 32, 0, 0, 800, 0):
                    self.feed(lost=lost, made=made)
                self.gate.set()
                eventually(lambda: len(self.blocks) == 4)
                self.feed(made=made)
                blocks = self.given()
                # Five blocks dropped, with 1,632 missing before two of them; the 800, before the last but one.
                self.assert_told(blocks, [0, 5 * BLOCK + 1_632, 800, 0, 0])
                self.assertAlmostEqual(run.lost_s, 5 * BLOCK / RATE_HZ)
                if made is span:
                    self.assert_follows(blocks)
                else:
                    self.assertEqual(blocks[1].samples[0], self.at - 4 * BLOCK - 800)

    def test_a_block_too_short_for_a_sample_of_the_channel_waits_with_what_is_missing_before_it(self) -> None:
        self.start(probe_plugins.CHANNEL, frequency_hz=CHANNEL_HZ)
        self.feed(8_192)                    # whole: the filter holds none
        for lost in (0, 320, 0, 64):
            self.feed(16, lost=lost)
        self.feed()
        blocks = self.given()
        self.assertEqual(len(blocks), 2)
        self.assert_told(blocks, [0, 384])
        self.assert_follows(blocks)


class AwayTest(LostSamplesCase):
    """An input that does not reach its decoder for a while, or whose
    filter is made again."""

    AWAY_HZ = CENTRE_HZ + 1_024_000.0

    def held(self, samples: int) -> int:
        """Those of ``samples`` that a channel's filter keeps for its next
        whole sample; one, for none, as a filter made again is always told."""
        return max(samples % 256, 1)

    def test_a_channel_back_within_the_span_was_away_for_whole_blocks(self) -> None:
        for kind in (Keeping, Carrying):    # the decoder waits meanwhile, the same one
            with self.subTest(kind=kind.__name__):
                run = self.start(probe_plugins.CHANNEL, kind, frequency_hz=CHANNEL_HZ)
                self.feed()
                self.feed()
                for lost in (0, 48, 0):
                    self.feed(lost=lost, centre_hz=self.AWAY_HZ)
                eventually(lambda: run.state == "waiting")
                self.feed(lost=96)
                self.feed()
                blocks = self.given()
                self.assert_told(blocks, [0, 0, 3 * BLOCK + 48 + 96 + self.held(2 * BLOCK), 0])
                self.assert_follows(blocks)

    def test_one_channel_of_several_leaves_the_span_the_other_misses_what_its_filter_held(self) -> None:
        self.start(probe_plugins.CHANNELS)
        beside_hz = CENTRE_HZ - 128_000.0   # the other's alone within 128 kHz of it
        for centre_hz in (CENTRE_HZ, CENTRE_HZ, beside_hz, beside_hz, beside_hz, CENTRE_HZ, CENTRE_HZ):
            self.feed(centre_hz=centre_hz)
        blocks = self.given(2)
        one, two = ([block for block in blocks if block.channel.label == name] for name in ("one", "two"))
        self.assert_told(one, [0, 0, 3 * BLOCK + self.held(2 * BLOCK), 0])
        self.assert_told(two, [0, 0, self.held(2 * BLOCK), 0, 0, self.held(3 * BLOCK), 0])
        self.assert_follows(one)
        self.assert_follows(two)

    def test_a_channel_misses_nothing_while_others_come_and_go(self) -> None:
        plan = [PLAN[0]]
        run = self.start(probe_plugins.CHANNELS, plan=plan)
        for wanted in ([PLAN[0]], list(PLAN), [PLAN[1], PLAN[0]], [PLAN[0]], list(PLAN)):
            eventually(lambda: not run._queue)          # noqa: SLF001 - the plan changes between two blocks
            time.sleep(0.05)
            plan[:] = wanted
            self.feed()
            self.feed()
        blocks = self.given(2)
        one, two = ([block for block in blocks if block.channel.label == name] for name in ("one", "two"))
        self.assert_told(one, [0] * 10)
        self.assert_follows(one)
        # The other left, then came back in a new filter: what it missed is told, less the samples that waited in the
        # first one's, which it takes too.
        self.assert_told(two, [0, 0, 0, 0, 2 * BLOCK + self.held(6 * BLOCK) - self.held(8 * BLOCK), 0])
        self.assert_follows(two)

    def test_filters_that_ran_apart_are_made_again_to_share_and_tell_it(self) -> None:
        # A rate without a common measure with the others' has each filter run its own transform, each holding samples
        # of its own; once it leaves, the others share one from a new start.
        rates = {"one": 25_000.0, "two": 100_000.0, "odd": 24_917.0}
        plugin = dataclasses.replace(
            probe_plugins.RATES, channels=lambda settings, planned: [
                ChannelInput(float(hz), 10_000.0, rates[name], label=name) for hz, name in planned])
        plan = [*PLAN, (144_900_000, "odd")]
        filters = core._Channels(plugin.channels({}, plan), CENTRE_HZ, RATE_HZ, 1.0)    # noqa: SLF001
        self.assertEqual(len(filters._banks), 3)        # noqa: SLF001
        run = self.start(plugin, plan=plan)
        self.feed()
        self.feed()
        eventually(lambda: not run._queue)              # noqa: SLF001
        time.sleep(0.05)
        plan.pop()
        self.feed()
        self.feed()
        blocks = self.given(2)
        for name, down in (("one", 256), ("two", 64)):
            channel = [block for block in blocks if block.channel.label == name]
            self.assert_told(channel, [0, 0, 2 * BLOCK % down, 0])
            self.assert_follows(channel)

    def test_a_filter_made_again_misses_one_sample_at_least(self) -> None:
        self.start(probe_plugins.CHANNEL, frequency_hz=CHANNEL_HZ)
        self.feed(8_192)                            # whole: the filter holds none
        self.feed(8_192, centre_hz=CENTRE_HZ + 16_000.0)
        # Again twice before a whole sample: each filter's samples are missing.
        self.feed(48, centre_hz=CENTRE_HZ + 32_000.0)
        self.feed(8_192, centre_hz=CENTRE_HZ)
        self.assert_told(self.given(), [0, 1, 1 + 48])

    def test_a_decoder_made_again_is_told_what_was_missed_since_the_one_it_carries_from(self) -> None:
        for kind, missing in ((Carrying, 2 * BLOCK + 800 + self.held(BLOCK)), (Keeping, 0)):
            with self.subTest(kind=kind.__name__):
                run = self.start(probe_plugins.CHANNEL, kind, frequency_hz=CHANNEL_HZ)
                self.feed()
                self.given()
                # Its settings change, which drop its decoder, while its channel is away.
                run.configure({"frequency_hz": CHANNEL_HZ, "width_hz": 9_000.0})
                self.feed(centre_hz=self.AWAY_HZ)
                self.feed(centre_hz=self.AWAY_HZ)
                self.feed(lost=800)
                self.feed()
                self.assert_told(self.given(), [0, missing, 0])

    def test_a_decoder_made_again_on_the_same_channel_misses_nothing(self) -> None:
        run = self.start(probe_plugins.SELF_RECORDING, Carrying, frequency_hz=CHANNEL_HZ)
        self.feed()
        self.given()
        run.configure({"frequency_hz": CHANNEL_HZ, "blocks": 40})
        self.feed()
        self.feed()
        blocks = self.given()
        self.assertEqual([block.lost_s for block in blocks], [0.0, 0.0, 0.0])
        self.assert_follows(blocks)

    def test_the_vfo_s_audio_in_another_mode(self) -> None:
        for kind, missing_s in ((Carrying, 0.3), (Keeping, 0.0)):
            with self.subTest(kind=kind.__name__):
                run = self.start(probe_plugins.LISTENING, kind, listen="audio")
                for mode in ("NFM", "AM", "AM", "AM", "NFM", "NFM"):
                    run.feed(np.zeros(1_200, np.int16), 12_000.0, CENTRE_HZ, START_S, mode=mode)
                eventually(lambda: len(self.blocks) == 3)
                self.assertEqual([round(block.lost_s, 9) for block in self.blocks], [0.0, missing_s, 0.0])


class LosingSource(FakeSource):
    """A fake source that says at the reads that ``losses`` numbers how
    many seconds are missing before its samples (engine.Source)."""

    def __init__(self, losses: dict[int, float]) -> None:
        super().__init__()
        self._losses = losses

    async def read(self, count: int) -> np.ndarray | None:
        samples = await super().read(count)
        self.lost_s = self._losses.get(self.reads, 0.0)
        return samples


class LateSource(OtherSource):
    """Another receiver, whose samples begin to come ``LATE_S`` after it is
    opened."""

    LATE_S = 0.4

    async def read(self, count: int) -> np.ndarray | None:
        if not self.reads:
            await asyncio.sleep(self.LATE_S)
        return await super().read(count)


class RadioTest(unittest.IsolatedAsyncioTestCase):
    """What a radio's source says is missing reaches its plugins, by the
    VFO's audio too."""

    def started(self, source: FakeSource, **options) -> tuple[Engine, list[Block], list[Block]]:
        """An engine on ``source``, with the blocks that reach a plugin of
        the receiver and one of the audio, from its first samples on."""
        taken: list[Block] = []
        heard: list[Block] = []
        for name, blocks in (("PLUGIN", taken), ("AUDIO", heard)):
            probe = getattr(probe_plugins, name)
            self.enterContext(mock.patch.object(probe_plugins, name, dataclasses.replace(
                probe, make=lambda rate_hz, settings, blocks=blocks: Keeping(blocks))))
        engine = Engine(source, plugins=probe_plugins.NAMES, **options)
        for plugin_id in ("probe", "probe_audio"):
            engine.radios[0].configure_plugin({"id": plugin_id, "run": True})
        task = asyncio.ensure_future(engine.run())

        async def stop() -> None:
            engine.close()
            await asyncio.wait_for(task, 10.0)
        self.addAsyncCleanup(stop)
        return engine, taken, heard

    async def test_what_its_source_lost_reaches_every_plugin_once(self) -> None:
        losses = {20: 0.25, 21: 1e-6, 30: 3_600.0}
        _, taken, heard = self.started(LosingSource(losses))
        await reached(lambda: min(len(taken), len(heard)) > 35)
        for blocks in (taken, heard):
            self.assertEqual([block.lost_s for block in blocks if block.lost_s], list(losses.values()))

    async def test_from_one_receiver_to_the_next_goes_by_the_clock(self) -> None:
        engine, taken, heard = self.started(FakeSource(), sources=FakeSources(other=LateSource))
        await reached(lambda: min(len(taken), len(heard)) > 5)
        engine.radios[0].configure({"kind": "other"})
        await reached(lambda: taken[-1].frequency_hz == LateSource.centre_hz and len(heard) == len(taken))
        for blocks in (taken, heard):
            [(before, after)] = [pair for pair in zip(blocks, blocks[1:]) if pair[1].lost_s]
            length_s = len(taken[0].samples) / FAKE_RATE_HZ
            self.assertGreater(after.lost_s, LateSource.LATE_S - length_s)
            self.assertAlmostEqual(after.lost_s, after.time_s - before.time_s - length_s, delta=0.05)

    async def test_the_time_that_gives_no_audio_is_missing_from_it(self) -> None:
        engine, taken, heard = self.started(FakeSource())
        await reached(lambda: len(heard) > 5)
        engine.radios[0].configure_demod({"mode": "WFM"})       # whose channel this receiver is too slow for
        since = len(taken)
        await reached(lambda: len(taken) > since + 10)
        engine.radios[0].configure_demod({"mode": "NFM"})
        since = len(heard)
        await reached(lambda: len(heard) > since + 5)
        [(before, after)] = [pair for pair in zip(heard, heard[1:]) if pair[1].lost_s]
        silent = [block for block in taken if before.time_s < block.time_s < after.time_s]
        self.assertAlmostEqual(after.lost_s, sum(len(block.samples) for block in silent) / FAKE_RATE_HZ)
        self.assertGreater(len(silent), 5)
        self.assertEqual({block.lost_s for block in taken}, {0.0})


NUMBERED = {"kind": "rtl_sdr", "device": "numbered"}        # tests/fake_rtl_tcp.py's


class HeldUpTest(unittest.IsolatedAsyncioTestCase):
    """The computer held up for longer than rtl_tcp's client keeps samples
    (rtltcp.BUFFER_S), whose stream goes on: what the client drops reaches
    the decoder to the sample, as the samples' own numbers show."""

    HELD_S = 0.9
    RATE_HZ = 240_000.0

    async def asyncSetUp(self) -> None:
        asyncio.get_running_loop().slow_callback_duration = 10.0    # held up on purpose
        self.enterContext(captured_log())       # the client says what it dropped
        self.enterContext(mock.patch("radiolack.plugins.host.RESULTS_INTERVAL_S", 0.05))    # in this process alone
        FakeRtlTcpRuns(self)        # also where a radio's process imports from
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.sources = Sources(rtl_tcp_program=FAKE_RTL_TCP, usb_devices=self.folder / "usb")

    def started(self, source: Source) -> Engine:
        engine = Engine(source, sources=self.sources, plugins=("tests.probe_plugins:NUMBERED",),
                        recordings=self.folder / "recordings", radio_processes=True)
        task = asyncio.ensure_future(engine.run())

        async def stop() -> None:
            engine.close()
            await asyncio.wait_for(engine.wait_closed(), 20.0)
            await asyncio.wait_for(task, 20.0)
        self.addAsyncCleanup(stop)
        return engine

    async def check(self, engine: Engine, radio: Radio | RadioProcess, hold: Callable[[], None]) -> None:
        """What the plugin finds on ``radio``, whose process ``hold`` holds
        up for HELD_S."""
        subscription = engine.subscribe()
        engine.configure_radios({"id": radio.id}, subscription)
        found: dict = {}

        async def until(wanted: Callable[[dict], bool]) -> None:
            async def follow() -> None:
                while not (found and wanted(found)):
                    message = await subscription.get()
                    if isinstance(message, dict) and message["type"] == "plugin_results":
                        for entity in message["entities"]:
                            found.update(entity["fields"])
            await asyncio.wait_for(follow(), 20.0)

        await reached(lambda: (radio.state() or {}).get("status") == "streaming", 20.0)     # none from its process yet
        radio.configure({"sample_rate_hz": self.RATE_HZ})
        radio.configure_plugin({"id": "probe_numbered", "run": True}, subscription)
        radio.configure_plugin({"results": ["probe_numbered"]}, subscription)
        await until(lambda fields: fields["rate_hz"] == self.RATE_HZ and fields["blocks"] > 10)
        before = dict(found)            # nothing missing yet, on a computer that keeps up
        hold()
        await until(lambda fields: fields["losses"] > before["losses"])
        held = dict(found)
        await until(lambda fields: fields["blocks"] > held["blocks"] + 10)
        self.assertEqual(found["astray"], 0)
        self.assertGreater(held["lost_s"], before["lost_s"] + 0.1)

    async def test_in_radiolack_s_process(self) -> None:
        engine = self.started(self.sources.open(NUMBERED))
        await self.check(engine, engine.radios[0], lambda: time.sleep(self.HELD_S))

    async def test_in_a_radio_s_process(self) -> None:
        engine = self.started(FakeSource())
        radio = engine.add_radio(NUMBERED)
        self.assertIsInstance(radio, RadioProcess)

        def hold() -> None:
            os.kill(radio._process.pid, signal.SIGSTOP)     # noqa: SLF001
            try:
                time.sleep(self.HELD_S)
            finally:
                os.kill(radio._process.pid, signal.SIGCONT)     # noqa: SLF001
        await self.check(engine, radio, hold)


if __name__ == "__main__":
    unittest.main()
