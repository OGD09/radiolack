"""The engine's scheduler (schedule.py): the satellites received
automatically, their saved form, the passes planned, skipped, added and
overlapping, and the scheduler on its own clock with stand-in radios: the
minute's notice, a pass taken and given back, Skip, the end of a pass that
overlapped, another receiver chosen on the way, a clock that goes back, a
receiver missing and a radio that refuses, which no problem report says.
The radio's part, a pass taking a real receiver, is
tests/test_scheduled_pass.py's."""

from __future__ import annotations

import asyncio
import dataclasses
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from radiolack import schedule
from radiolack.rtldevices import RtlDevice, list_devices
from radiolack.satellites import checked_satellite
from radiolack.schedule import Auto, Outcome, Planned, Scheduler, plan, restored, settled
from radiolack.sky import Sky, Tracker
from tests import satellite_sky
from tests.fakes import captured_log, plug_usb_device
from tests.test_satellites_plugin import needs_sgp4

RECEIVER = "rtl_sdr:00000001"
ANOTHER = "rtl_sdr:00000002"
OTHER = 900_000_002         # a second fictitious satellite, on the first's orbit two minutes later
SECOND_HZ = 137_100_000     # a weather satellite's second LRPT downlink


def a_sky(highest_s: float, *, weather: bool = False, second: bool = False, position: bool = True) -> Sky:
    """The fictitious satellite, highest over the antenna at ``highest_s``,
    as a weather satellite with ``weather``, on two LRPT downlinks and a
    voice one, and with ``second`` another on its orbit two minutes later."""
    entry = satellite_sky.weather_entry() if weather else satellite_sky.satellite_entry()
    if weather:
        entry["frequencies"] += [
            {"frequency_hz": SECOND_HZ, "direction": "downlink", "mode": "OQPSK", "use": "lrpt"},
            {"frequency_hz": satellite_sky.DOWNLINK_HZ, "direction": "downlink", "mode": "NFM", "use": "voice"}]
    satellites = [checked_satellite(entry)]
    elements = {satellite_sky.NUMBER: satellite_sky.overhead(highest_s)}
    if second:
        satellites.append(checked_satellite({**satellite_sky.satellite_entry(), "number": OTHER, "name": "Other"}))
        elements[OTHER] = dataclasses.replace(satellite_sky.overhead(highest_s + 120), number=OTHER)
    return Sky(satellites, elements, satellite_sky.POSITION if position else None)


@needs_sgp4
class PlanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.highest_s = round(time.time()) + 3600
        cls.now_s = cls.highest_s - 1800
        cls.sky = a_sky(cls.highest_s, second=True)

    def planned(self, *autos: Auto, sky: Sky | None = None, now_s: float | None = None) -> list[Planned]:
        found, problems = plan(list(autos), sky or self.sky, self.now_s if now_s is None else now_s, Tracker())
        self.assertEqual(problems, {})
        return settled(found, {auto.number: auto for auto in autos}, {})

    def test_a_pass_that_reaches_the_minimum_is_scheduled(self):
        found = self.planned(Auto(satellite_sky.NUMBER, RECEIVER))
        first = found[0]
        self.assertEqual((first.number, first.name, first.receiver, first.state, first.why, first.imaging,
                          first.frequency_hz, first.record_audio),
                         (satellite_sky.NUMBER, satellite_sky.NAME, RECEIVER, "scheduled", None, False,
                          satellite_sky.DOWNLINK_HZ, False))
        # Above the horizon from its rise to its set, overhead at its highest.
        self.assertLess(first.rise_s, self.highest_s)
        self.assertGreater(first.set_s, self.highest_s)
        self.assertAlmostEqual(first.highest_s, self.highest_s, delta=15)
        self.assertGreater(first.highest_deg, 89)
        # A day's passes, in order, those below the minimum left out.
        self.assertTrue(all(a.rise_s < b.rise_s for a, b in zip(found, found[1:])))
        self.assertLessEqual(found[-1].rise_s, self.now_s + schedule.PLAN_HOURS * 3600)
        below = [each for each in found if each.highest_deg < schedule.MIN_ELEVATION_DEG]
        self.assertTrue(below)
        self.assertTrue(all((each.state, each.why) == ("unscheduled", "below") for each in below))

    def test_a_pass_up_for_longer_than_the_search_goes_back_is_found_whole(self):
        # As on a high orbit, whose passes last over an hour.
        auto = Auto(satellite_sky.NUMBER, RECEIVER)
        first, following = self.planned(auto)[:2]
        with mock.patch("radiolack.orbits.LOOKBACK_S", 60.0):
            found = self.planned(auto, now_s=first.set_s - 30)
        again = found[0]
        for one, other in ((again.rise_s, first.rise_s), (again.set_s, first.set_s),
                           (again.highest_s, first.highest_s), (again.rise_azimuth_deg, first.rise_azimuth_deg)):
            self.assertAlmostEqual(one, other, delta=1)
        self.assertGreater(again.highest_deg, 89)       # not where the search began, near its set
        self.assertEqual(again.state, "scheduled")
        self.assertAlmostEqual(found[1].rise_s, following.rise_s, delta=1)

    def test_its_downlink_and_audio_as_ticked(self):
        first = self.planned(Auto(satellite_sky.NUMBER, RECEIVER, frequency_hz=satellite_sky.DOWNLINKS[1],
                                  record_audio=True))[0]
        self.assertEqual((first.frequency_hz, first.record_audio), (satellite_sky.DOWNLINKS[1], True))

    def test_an_imaging_satellite_s_pass_is_meteor_m_s(self):
        first = self.planned(Auto(satellite_sky.NUMBER, RECEIVER, record_audio=True),
                             sky=a_sky(self.highest_s, weather=True))[0]
        self.assertEqual((first.imaging, first.frequency_hz, first.record_audio), (True, None, False))
        self.assertEqual(first.taken(), {"number": satellite_sky.NUMBER, "name": satellite_sky.WEATHER_NAME,
                                         "rise_s": first.rise_s, "set_s": first.set_s, "imaging": True,
                                         "frequency_hz": None, "record_audio": False})
        # On the LRPT downlink chosen for its satellite.
        first = self.planned(Auto(satellite_sky.NUMBER, RECEIVER, frequency_hz=SECOND_HZ),
                             sky=a_sky(self.highest_s, weather=True))[0]
        self.assertEqual((first.imaging, first.taken()["frequency_hz"]), (True, SECOND_HZ))

    def test_a_pass_skipped_and_one_below_the_minimum_scheduled_by_hand(self):
        first = self.planned(Auto(satellite_sky.NUMBER, RECEIVER))[0]
        below = next(each for each in self.planned(Auto(satellite_sky.NUMBER, RECEIVER))
                     if each.state == "unscheduled")
        # Each named by its rise, a few minutes off as new elements move it.
        found = self.planned(Auto(satellite_sky.NUMBER, RECEIVER, skipped=(first.rise_s + 30,),
                                  added=(below.rise_s - 30,)))
        self.assertEqual((found[0].state, found[0].why), ("skipped", "skipped"))
        again = next(each for each in found if abs(each.rise_s - below.rise_s) < 1)
        self.assertEqual((again.state, again.why, again.added), ("scheduled", None, True))
        # Skipped and added: skipped.
        found = self.planned(Auto(satellite_sky.NUMBER, RECEIVER, skipped=(below.rise_s,), added=(below.rise_s,)))
        self.assertEqual(next(each for each in found if abs(each.rise_s - below.rise_s) < 1).state, "skipped")

    def test_of_two_passes_that_overlap_on_a_receiver_the_first_to_rise_keeps_it(self):
        found = self.planned(Auto(OTHER, RECEIVER), Auto(satellite_sky.NUMBER, RECEIVER))
        first, other = found[0], found[1]
        self.assertEqual((first.number, first.state), (satellite_sky.NUMBER, "scheduled"))
        self.assertEqual((other.number, other.state, other.why), (OTHER, "skipped", "overlap"))
        self.assertLess(other.rise_s, first.set_s)
        # On another receiver, both.
        found = self.planned(Auto(OTHER, ANOTHER), Auto(satellite_sky.NUMBER, RECEIVER))
        self.assertEqual([each.state for each in found[:2]], ["scheduled", "scheduled"])

    def test_why_a_satellite_has_no_passes(self):
        autos = [Auto(satellite_sky.NUMBER, RECEIVER), Auto(123, RECEIVER)]
        found, problems = plan(autos, a_sky(self.highest_s, position=False), self.now_s, Tracker())
        self.assertEqual((found, problems), ([], {satellite_sky.NUMBER: "it needs the antenna's position",
                                                 123: "it is no longer listed"}))
        found, problems = plan(autos[:1], Sky([checked_satellite(satellite_sky.satellite_entry())], {},
                                              satellite_sky.POSITION), self.now_s, Tracker())
        self.assertEqual((found, problems), ([], {satellite_sky.NUMBER: "it needs its orbital elements"}))
        # The downlink chosen for it no longer among those that it sends images on, or at all.
        for weather, why in ((True, "it sends no images on 145.880 MHz"),
                             (False, "it has no downlink that Follow takes")):
            autos = [Auto(satellite_sky.NUMBER, RECEIVER,
                          frequency_hz=satellite_sky.DOWNLINK_HZ if weather else SECOND_HZ)]
            self.assertEqual(plan(autos, a_sky(self.highest_s, weather=weather), self.now_s, Tracker()),
                             ([], {satellite_sky.NUMBER: why}))

    def test_the_schedule_message_names_the_radio_and_the_notice(self):
        first = self.planned(Auto(satellite_sky.NUMBER, RECEIVER))[0]
        described = first.describe(2, True)
        self.assertEqual((described["radio"], described["state"], described["noticed"], described["imaging"]),
                         (2, "scheduled", True, False))
        self.assertEqual(described["takes_s"], described["rise_s"])
        self.assertNotIn("refused", described)


def a_pass(number: int, rise_s: float, set_s: float, highest_deg: float = 60.0) -> Planned:
    """A made-up pass, as ``plan`` finds it."""
    return Planned(number, f"Satellite {number}", RECEIVER, rise_s, set_s, (rise_s + set_s) / 2, highest_deg,
                   0.0, 180.0, False, 145_800_000, False, rise_s)


class SettledTest(unittest.TestCase):
    """The passes that ``plan`` found, settled: made-up ones, on one receiver
    unless told, the second rising before the first sets."""

    FIRST, SECOND, THIRD = a_pass(1, 1000, 1700), a_pass(2, 1300, 1900), a_pass(3, 1800, 2400)

    def settled(self, *autos: Auto, found: tuple[Planned, ...] = (FIRST, SECOND, THIRD),
                outcomes: dict[tuple[int, float], Outcome] | None = None) -> dict[int, tuple]:
        """Each pass's state, why, and when it takes its receiver, by satellite."""
        ticked = {**{number: Auto(number, RECEIVER) for number in (1, 2, 3)}, **{auto.number: auto for auto in autos}}
        return {each.number: (each.state, each.why, each.takes_s)
                for each in settled(found, ticked, outcomes or {})}

    def test_the_first_to_rise_keeps_the_receiver(self):
        self.assertEqual(self.settled(), {1: ("scheduled", None, 1000), 2: ("skipped", "overlap", 1300),
                                          3: ("scheduled", None, 1800)})

    def test_scheduled_by_hand_the_second_takes_it_once_the_first_has_set(self):
        # Its rise a few seconds off, as new elements move it; the third then overlaps it.
        self.assertEqual(self.settled(Auto(2, RECEIVER, added=(1295.0,))),
                         {1: ("scheduled", None, 1000), 2: ("scheduled", None, 1700),
                          3: ("skipped", "overlap", 1800)})

    def test_scheduled_by_hand_nothing_is_left_of_one_that_sets_first(self):
        self.assertEqual(self.settled(Auto(2, RECEIVER, added=(1300.0,)), found=(self.FIRST, a_pass(2, 1300, 1600))),
                         {1: ("scheduled", None, 1000), 2: ("skipped", "overlap", 1300)})

    def test_scheduled_by_hand_is_said_only_of_what_would_not_be_scheduled(self):
        def added(found: Planned, *rises: float) -> bool:
            return settled([self.FIRST, found], {1: Auto(1, RECEIVER), 2: Auto(2, RECEIVER, added=rises)}, {})[1].added
        self.assertFalse(added(a_pass(2, 1800, 2400), 1800.0))              # scheduled without it
        self.assertTrue(added(a_pass(2, 1800, 2400, 10.0), 1800.0))         # below the minimum
        self.assertTrue(added(self.SECOND, 1300.0))                         # once the first has set

    def test_a_receiver_that_did_not_take_its_pass_is_free_for_the_next(self):
        found = self.settled(outcomes={(1, 1000.0): Outcome(RECEIVER, "refused", "a test")})
        self.assertEqual(found, {1: ("skipped", "refused", 1000), 2: ("scheduled", None, 1300),
                                 3: ("skipped", "overlap", 1800)})

    def test_the_pass_that_holds_the_receiver_keeps_it_from_one_that_rose_before(self):
        # The first's satellite ticked while the second's pass is received.
        found = self.settled(outcomes={(2, 1300.0): Outcome(RECEIVER)})
        self.assertEqual((found[1], found[2]), (("skipped", "overlap", 1000), ("scheduled", None, 1300)))

    def test_what_became_of_a_pass_tells_nothing_of_it_on_another_receiver(self):
        for outcome in (Outcome(RECEIVER), Outcome(RECEIVER, "receiver"), Outcome(RECEIVER, "refused", "a test")):
            with self.subTest(outcome=outcome):
                found = self.settled(Auto(1, ANOTHER), outcomes={(1, 1000.0): outcome})
                self.assertEqual((found[1], found[2]), (("scheduled", None, 1000), ("scheduled", None, 1300)))

    def test_a_pass_unticked_since_it_was_planned_is_left_out(self):
        self.assertEqual([each.number for each in settled((self.FIRST, self.SECOND), {2: Auto(2, RECEIVER)}, {})], [2])


class SavedTest(unittest.TestCase):
    def test_the_settings_keep_each_satellite_received_automatically(self):
        auto = Auto(5, RECEIVER, 30.0, 145_800_000, True, (1_800_000_000.0,), (1_800_100_000.0,))
        self.assertEqual(restored({"auto": [auto.stored()]}), [auto])
        self.assertEqual(restored(None), [])
        self.assertEqual(restored({"auto": "all"}), [])

    def test_an_entry_that_does_not_read_is_left_out(self):
        good = Auto(5, RECEIVER).stored()
        with self.assertLogs("radiolack.schedule", "WARNING") as logged:
            found = restored({"auto": [good, {**good, "number": 6, "receiver": ""},
                                       {**good, "number": 7, "min_elevation_deg": 95},
                                       {**good, "number": 8, "record_audio": "yes"},
                                       {**good, "number": 9, "skipped": [0]},
                                       {**good, "number": 10, "frequency_hz": 1.5}, "five", dict(good)]})
        self.assertEqual(found, [Auto(5, RECEIVER)])
        self.assertEqual(len(logged.records), 6)

    def test_at_most_auto_max_and_forgotten_once_long_set(self):
        entries = [Auto(number, RECEIVER).stored() for number in range(1, schedule.AUTO_MAX + 5)]
        self.assertEqual(len(restored({"auto": entries})), schedule.AUTO_MAX)
        auto = Auto(5, RECEIVER, skipped=(1000.0, 9000.0), added=(2000.0,))
        now_s = 2000.0 + schedule.KEPT_S + 1
        self.assertEqual(auto.forgotten(now_s), Auto(5, RECEIVER, skipped=(9000.0,)))
        # But one still up, its rise a few seconds off, and another satellite's tells nothing.
        self.assertEqual(auto.forgotten(now_s, [(5, 2010.0), (6, 1000.0)]),
                         Auto(5, RECEIVER, skipped=(9000.0,), added=(2000.0,)))


class FakeRadio:
    """A radio as the scheduler sees it: the pass it holds, the passes
    taken and given back, and a refusal when asked."""

    def __init__(self, radio_id: int, key: str = RECEIVER) -> None:
        self.id = radio_id
        self.settings_key = key
        self.may: tuple[str, ...] = ()  # the receivers that it may read, until it tells which
        self.held: dict[str, Any] | None = None
        self.taken: list[dict[str, Any]] = []
        self.ended = 0
        self.refusal: str | None = None
        self.by_hand = False            # whether a client holds it for the pass
        self.skipped: list[dict[str, Any]] = []
        self.plugins: list[str] = []

    def summary(self) -> dict[str, Any]:
        held = self.held
        return {"id": self.id, "plugins": self.plugins, "pass": None if held is None else {
            "number": held["number"], "name": held["name"], "rise_s": held["rise_s"], "set_s": held["set_s"],
            "by_hand": self.by_hand}}

    def may_read(self, receiver: str) -> bool:
        return receiver in self.may

    def take_pass(self, described: dict[str, Any]) -> None:
        if self.refusal is not None:
            raise ValueError(self.refusal)
        self.taken.append(described)
        self.held = described

    def end_pass(self) -> None:
        if self.held is not None:
            self.ended += 1
        self.held = None

    def pass_skipped(self, described: dict[str, Any]) -> None:
        self.skipped.append(described)


@needs_sgp4
class SchedulerTest(unittest.IsolatedAsyncioTestCase):
    """The scheduler on its own clock, a pass of the fictitious satellite
    rising some minutes after its start."""

    async def asyncSetUp(self):
        self.highest_s = round(time.time()) + 3600
        self.sky = a_sky(self.highest_s, second=True)
        self.changes = 0
        self.saves = 0
        self.looks = 0
        self.usb = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.begin()

    def begin(self) -> None:
        """A scheduler without any satellite ticked, half an hour before the pass is highest."""
        self.now = self.highest_s - 1800
        self.radios = [FakeRadio(1)]
        self.scheduler = Scheduler(None, sky=lambda: self.sky, radios=lambda: self.radios,
                                   on_change=self.changed, on_settings=self.saved, clock=lambda: self.now,
                                   rtl_devices=self.rtl_devices)
        self.addCleanup(self.scheduler.close)

    def rtl_devices(self) -> list[RtlDevice] | None:
        """Those that a fake sysfs tree lists, each look counted."""
        self.looks += 1
        return list_devices(self.usb)

    def changed(self) -> None:
        self.changes += 1

    def saved(self) -> None:
        self.saves += 1

    def radio(self, radio_id: object) -> FakeRadio:
        found = next((radio for radio in self.radios if radio.id == radio_id), None)
        if found is None:
            raise ValueError("no such receiver: it may have been removed")
        return found

    async def configure(self, changes: dict) -> None:
        self.scheduler.configure(changes, self.radio)
        await self.scheduler.planned_now()

    async def ticked(self, **auto: object) -> dict:
        await self.configure({"auto": {"number": satellite_sky.NUMBER, "radio": 1, **auto}})
        return next(each for each in self.scheduler.state()["passes"] if each["state"] == "scheduled")

    async def both(self) -> tuple[dict, dict]:
        """Both satellites ticked on one receiver: the passes of the first,
        scheduled, and of the other, skipped for the overlap."""
        await self.ticked()
        await self.configure({"auto": {"number": OTHER, "radio": 1}})
        first, other = self.scheduler.state()["passes"][:2]
        self.assertEqual([(each["number"], each["state"], each["why"]) for each in (first, other)],
                         [(satellite_sky.NUMBER, "scheduled", None), (OTHER, "skipped", "overlap")])
        return first, other

    async def at(self, now_s: float) -> None:
        """The scheduler's tick at ``now_s``, whatever it plans again planned."""
        self.now = now_s
        self.scheduler.tick()
        await self.scheduler.planned_now()

    def numbers(self, radio: int = 0) -> list[int]:
        """The satellites of the passes that a radio took."""
        return [each["number"] for each in self.radios[radio].taken]

    def described(self, number: int) -> dict:
        """The first pass of ``number`` that the schedule gives."""
        return next(each for each in self.scheduler.state()["passes"] if each["number"] == number)

    async def test_a_pass_takes_its_receiver_at_its_rise_and_gives_it_back_at_its_set(self):
        first = await self.ticked()
        self.assertEqual(self.saves, 1)
        state = self.scheduler.state()
        self.assertEqual(state["auto"], [{"number": satellite_sky.NUMBER, "name": satellite_sky.NAME, "radio": 1,
                                          "min_elevation_deg": 20.0, "frequency_hz": None, "record_audio": False,
                                          "imaging": False, "problem": None}])
        self.assertEqual((first["radio"], first["noticed"]), (1, False))
        self.now = first["rise_s"] - 61
        self.assertFalse(self.scheduler.state()["passes"][0]["noticed"])
        # The minute's notice: the clients learn it as it begins.
        self.now = first["rise_s"] - 30
        changes = self.changes
        self.scheduler.tick()
        self.assertEqual(self.changes, changes + 1)
        self.assertTrue(self.scheduler.state()["passes"][0]["noticed"])
        self.assertEqual(self.radios[0].taken, [])
        # The rise: the radio takes it, once.
        self.now = first["rise_s"] + 0.5
        self.scheduler.tick()
        self.scheduler.tick()
        self.assertEqual([(each["number"], each["frequency_hz"], each["record_audio"])
                          for each in self.radios[0].taken], [(satellite_sky.NUMBER, satellite_sky.DOWNLINK_HZ, False)])
        self.assertFalse(self.scheduler.state()["passes"][0]["noticed"])
        # New elements move its rise by seconds: still the pass taken.
        self.scheduler.changed()
        await self.scheduler.planned_now()
        self.scheduler.tick()
        self.assertEqual((len(self.radios[0].taken), self.radios[0].ended), (1, 0))
        # The set gives it back.
        self.now = first["set_s"] + 0.5
        self.scheduler.tick()
        self.assertEqual(self.radios[0].ended, 1)

    async def test_skip_gives_the_receiver_back_at_once(self):
        first = await self.ticked()
        self.now = first["rise_s"] + 10
        self.scheduler.tick()
        self.assertIsNotNone(self.radios[0].held)
        await self.configure({"pass": {"number": satellite_sky.NUMBER, "rise_s": first["rise_s"], "on": False}})
        self.assertEqual(self.scheduler.state()["passes"][0]["state"], "skipped")
        self.scheduler.tick()
        self.assertEqual(self.radios[0].ended, 1)
        # Scheduled again while it goes: taken again.
        await self.configure({"pass": {"number": satellite_sky.NUMBER, "rise_s": first["rise_s"], "on": True}})
        self.scheduler.tick()
        self.assertEqual(len(self.radios[0].taken), 2)

    async def test_a_pass_that_its_radio_let_go_is_given_again_once_scheduled_anew(self):
        first = await self.ticked()
        again = {"pass": {"number": satellite_sky.NUMBER, "rise_s": first["rise_s"], "on": True}}
        await self.at(first["rise_s"] + 10)
        await self.configure(again)
        await self.at(first["rise_s"] + 11)
        self.assertEqual((len(self.radios[0].taken), self.radios[0].ended), (1, 0))     # held: nothing to give
        # Its plugin stopped by the user, for instance: the receiver stays theirs until they say otherwise.
        self.radios[0].held = None
        await self.at(first["rise_s"] + 12)
        self.assertEqual(len(self.radios[0].taken), 1)
        await self.configure(again)
        await self.at(first["rise_s"] + 13)
        self.assertEqual(len(self.radios[0].taken), 2)

    async def test_a_pass_that_a_client_holds_is_skipped_then_scheduled_and_stays_theirs(self):
        first = await self.ticked()
        self.radios[0].held, self.radios[0].by_hand = first, True
        await self.at(first["rise_s"] + 10)
        for second, on, state in ((11, False, "skipped"), (12, True, "scheduled")):
            await self.configure({"pass": {"number": satellite_sky.NUMBER, "rise_s": first["rise_s"], "on": on}})
            await self.at(first["rise_s"] + second)
            self.assertEqual(self.described(satellite_sky.NUMBER)["state"], state)
        self.radios[0].settings_key = ANOTHER       # whichever receiver its radio turns out to read
        self.scheduler.receiver_learnt(self.radios[0], "soapy driver=hackrf")
        self.assertEqual(self.radios[0].ended, 0)

    async def test_a_pass_skipped_for_an_overlap_stays_skipped_once_the_other_has_set(self):
        first, other = await self.both()
        await self.at(first["rise_s"] + 1)
        await self.at(other["rise_s"] + 1)
        await self.at(first["set_s"] + 1)
        self.assertEqual((self.numbers(), self.radios[0].ended), ([satellite_sky.NUMBER], 1))
        # Planned again, the first pass gone from the plan: the receiver stays the user's.
        self.scheduler.changed()
        await self.scheduler.planned_now()
        self.scheduler.tick()
        self.assertEqual(self.numbers(), [satellite_sky.NUMBER])
        found = self.described(OTHER)
        self.assertEqual((found["rise_s"], found["state"], found["why"]), (other["rise_s"], "skipped", "overlap"))

    async def test_scheduled_by_hand_the_end_of_a_pass_that_overlaps_is_taken_after_its_minute_s_notice(self):
        for risen in (False, True):
            with self.subTest(risen=risen):
                self.begin()
                first, other = await self.both()
                await self.at(first["rise_s"] + 1)
                if risen:
                    await self.at(other["rise_s"] + 1)
                await self.configure({"pass": {"number": OTHER, "rise_s": other["rise_s"], "on": True}})
                found = self.described(OTHER)
                self.assertEqual((found["state"], found["added"], found["takes_s"], found["noticed"]),
                                 ("scheduled", True, first["set_s"], False))
                await self.at(first["set_s"] - 30)
                self.assertTrue(self.described(OTHER)["noticed"])
                self.assertEqual((self.numbers(), self.radios[0].ended), ([satellite_sky.NUMBER], 0))
                await self.at(first["set_s"] + 0.5)
                self.assertEqual((self.numbers(), self.radios[0].ended), ([satellite_sky.NUMBER, OTHER], 1))
                self.assertEqual(self.radios[0].held["number"], OTHER)
                await self.at(other["set_s"] + 0.5)
                self.assertEqual(self.radios[0].ended, 2)

    async def test_nothing_is_scheduled_of_a_pass_that_sets_before_the_one_that_holds_its_receiver(self):
        first, other = await self.both()
        self.scheduler._found = [dataclasses.replace(each, set_s=first["set_s"] - 60) if each.number == OTHER else each
                                 for each in self.scheduler._found]
        before = self.scheduler.stored()
        with self.assertRaisesRegex(ValueError, "^another pass holds its receiver until after its set$"):
            self.scheduler.configure({"pass": {"number": OTHER, "rise_s": other["rise_s"], "on": True}}, self.radio)
        self.assertEqual((self.scheduler.stored(), self.described(OTHER)["why"]), (before, "overlap"))

    async def test_a_receiver_that_refused_its_pass_takes_the_next_one(self):
        first, other = await self.both()
        self.radios[0].refusal = "a test"
        await self.at(first["rise_s"] - 30)
        self.now = first["rise_s"] + 1
        self.scheduler.tick()       # at once: nothing was planned again
        self.radios[0].refusal = None
        self.assertEqual((self.described(satellite_sky.NUMBER)["why"], self.described(OTHER)["state"]),
                         ("refused", "scheduled"))
        await self.at(other["rise_s"] + 1)
        self.assertEqual(self.numbers(), [OTHER])

    async def test_moved_to_another_receiver_a_pass_goes_on_there(self):
        self.radios.append(FakeRadio(2, ANOTHER))
        first = await self.ticked()
        await self.at(first["rise_s"] + 10)
        await self.configure({"auto": {"number": satellite_sky.NUMBER, "radio": 2}})
        self.assertEqual(self.described(satellite_sky.NUMBER)["radio"], 2)
        await self.at(first["rise_s"] + 11)
        await self.at(first["rise_s"] + 12)
        self.assertEqual((self.radios[0].held, self.radios[0].ended), (None, 1))
        self.assertEqual((self.numbers(0), self.numbers(1), self.radios[1].ended),
                         ([satellite_sky.NUMBER], [satellite_sky.NUMBER], 0))

    async def test_refused_by_a_receiver_a_pass_is_tried_on_the_one_chosen_next(self):
        self.radios.append(FakeRadio(2, ANOTHER))
        self.radios[0].refusal = "a test"
        first = await self.ticked()
        await self.at(first["rise_s"] + 10)
        self.assertEqual(self.described(satellite_sky.NUMBER)["why"], "refused")
        await self.configure({"auto": {"number": satellite_sky.NUMBER, "radio": 2}})
        await self.at(first["rise_s"] + 11)
        self.assertEqual((self.described(satellite_sky.NUMBER)["state"], self.numbers(1)),
                         ("scheduled", [satellite_sky.NUMBER]))

    async def test_the_satellites_follow_the_receiver_that_a_radio_learns(self):
        self.radios = [FakeRadio(1, "soapy driver=hackrf"), FakeRadio(2)]
        first = await self.ticked()
        await self.configure({"auto": {"number": OTHER, "radio": 2}})
        await self.at(first["rise_s"] + 10)
        changes, saves = self.changes, self.saves
        self.radios[0].settings_key = "soapy hackrf 0123"
        self.scheduler.receiver_learnt(self.radios[0], "soapy driver=hackrf")
        self.assertEqual((self.changes, self.saves), (changes + 1, saves + 1))
        self.assertEqual([auto["receiver"] for auto in self.scheduler.stored()["auto"]],
                         ["soapy hackrf 0123", RECEIVER])
        await self.at(first["rise_s"] + 11)
        self.assertEqual((self.radios[0].ended, self.numbers()), (0, [satellite_sky.NUMBER]))
        self.assertEqual((self.described(satellite_sky.NUMBER)["state"], self.described(satellite_sky.NUMBER)["radio"]),
                         ("scheduled", 1))
        # Nothing is ticked under the key of one learnt since: nothing to save.
        self.scheduler.receiver_learnt(self.radios[0], "soapy driver=hackrf")
        self.assertEqual(self.saves, saves + 1)

    async def test_a_radio_that_does_not_tell_its_receiver_yet_takes_the_pass_when_alone(self):
        for others, radio, taken in ((0, 1, [satellite_sky.NUMBER]), (1, None, [])):
            with self.subTest(others=others):
                self.begin()
                first = await self.ticked()
                self.radios[:] = [FakeRadio(1 + each, f"soapy driver=hackrf,index={each}")
                                  for each in range(1 + others)]
                for each in self.radios:
                    each.may = (RECEIVER,)
                self.assertEqual(self.scheduler.state()["auto"][0]["radio"], radio)
                await self.at(first["rise_s"] + 1)
                await self.at(first["rise_s"] + 2)
                self.assertEqual(self.numbers(), taken)
                self.assertEqual(self.described(satellite_sky.NUMBER)["why"], None if taken else "receiver")
                # Another receiver plugged in meanwhile leaves it the pass under way.
                self.radios[0].may = ()
                await self.at(first["rise_s"] + 3)
                self.assertEqual(self.radios[0].ended, 0)

    async def test_a_pass_taken_by_a_radio_that_reads_another_receiver_goes_to_the_one_that_does(self):
        for reader in (False, True):
            with self.subTest(reader=reader):
                self.begin()
                first = await self.ticked()
                self.radios[:] = [FakeRadio(1, "soapy driver=hackrf")]
                self.radios[0].may = (RECEIVER,)
                await self.at(first["rise_s"] + 1)
                self.assertEqual(self.numbers(), [satellite_sky.NUMBER])
                self.radios[0].may, self.radios[0].settings_key = (), ANOTHER
                if reader:
                    self.radios.append(FakeRadio(2))
                self.scheduler.receiver_learnt(self.radios[0], "soapy driver=hackrf")
                self.assertEqual((self.radios[0].held, self.radios[0].ended), (None, 1))
                await self.at(first["rise_s"] + 2)
                self.assertEqual((self.radios[0].ended, len(self.radios[0].taken)), (1, 1))
                described = self.described(satellite_sky.NUMBER)
                if reader:
                    self.assertEqual((described["state"], self.numbers(1)), ("scheduled", [satellite_sky.NUMBER]))
                else:
                    self.assertEqual((described["state"], described["why"]), ("skipped", "receiver"))

    async def test_a_pass_goes_on_past_the_search_for_its_rise(self):
        first = await self.ticked()
        await self.at(first["rise_s"] + 1)
        with mock.patch("radiolack.orbits.LOOKBACK_S", 60.0):
            self.now = first["set_s"] - 60
            self.scheduler.changed()
            await self.scheduler.planned_now()
            self.scheduler.tick()
        self.assertEqual((self.radios[0].ended, len(self.radios[0].taken)), (0, 1))
        await self.at(first["set_s"] + 1)
        self.assertEqual(self.radios[0].ended, 1)

    async def test_the_minimum_raised_then_lowered_during_a_pass_takes_it_again(self):
        await self.ticked()
        low = next(each for each in self.scheduler.state()["passes"] if each["state"] == "unscheduled")
        for minimum_deg, times, held in ((0, 1, True), (20, 1, False), (0, 2, True)):
            await self.configure({"auto": {"number": satellite_sky.NUMBER, "min_elevation_deg": minimum_deg}})
            await self.at(max(low["rise_s"], self.now) + 1)
            self.assertEqual((len(self.radios[0].taken), self.radios[0].held is not None), (times, held))

    async def test_a_pass_that_goes_wrong_is_given_once(self):
        first = await self.ticked()
        self.now = first["rise_s"] + 1
        with mock.patch.object(self.radios[0], "take_pass", side_effect=RuntimeError("a test")) as take:
            with self.assertRaises(RuntimeError):
                self.scheduler.tick()
            self.scheduler.tick()
        self.assertEqual(take.call_count, 1)

    async def test_the_clock_set_back_plans_at_once(self):
        first = await self.ticked()
        self.now = first["set_s"] + 7200
        self.scheduler.changed()
        await self.scheduler.planned_now()
        self.assertGreater(self.described(satellite_sky.NUMBER)["rise_s"], self.now)
        await self.at(first["rise_s"] - 300)
        self.assertAlmostEqual(self.described(satellite_sky.NUMBER)["rise_s"], first["rise_s"], delta=1)
        await self.at(first["rise_s"] + 1)
        self.assertEqual(self.numbers(), [satellite_sky.NUMBER])

    async def test_a_pass_given_by_a_clock_since_set_back_is_given_again_at_its_rise(self):
        first = await self.ticked()
        # Set back past the latest planning or not: 300 s before the rise lies after it here, 3000 s before it.
        await self.at(first["rise_s"] - 400)
        self.scheduler.changed()
        await self.scheduler.planned_now()
        for count, back_s in ((1, 300), (2, 3000)):
            with self.subTest(back_s=back_s):
                await self.at(first["rise_s"] + 10)
                self.assertEqual((len(self.radios[0].taken), self.radios[0].ended), (count, count - 1))
                await self.at(first["rise_s"] - back_s)
                self.assertEqual((len(self.radios[0].taken), self.radios[0].ended), (count, count))
        await self.at(first["rise_s"] + 1)
        # A second or so back, as the network's time sets it, changes nothing.
        await self.at(first["rise_s"] - 1)
        await self.at(first["rise_s"] + 1)
        self.assertEqual((len(self.radios[0].taken), self.radios[0].ended), (3, 2))

    async def test_unticked_its_pass_gives_the_receiver_back(self):
        first = await self.ticked()
        self.now = first["rise_s"] + 10
        self.scheduler.tick()
        await self.configure({"untick": satellite_sky.NUMBER})
        self.assertEqual(self.scheduler.state(), {"type": "schedule", "auto": [], "passes": [], "notice_s": 60.0})
        self.scheduler.tick()
        self.assertEqual(self.radios[0].ended, 1)
        self.assertEqual(self.scheduler.stored(), {"auto": []})

    async def test_a_pass_below_the_minimum_scheduled_by_hand(self):
        await self.ticked()
        below = next(each for each in self.scheduler.state()["passes"] if each["state"] == "unscheduled")
        await self.configure({"pass": {"number": satellite_sky.NUMBER, "rise_s": below["rise_s"], "on": True}})
        again = next(each for each in self.scheduler.state()["passes"] if each["rise_s"] == below["rise_s"])
        self.assertEqual((again["state"], again["added"]), ("scheduled", True))
        [added] = self.scheduler.stored()["auto"][0]["added"]
        self.assertAlmostEqual(added, below["rise_s"], delta=0.1)

    async def test_a_receiver_ticked_by_its_serial_number_alone_plugged_in_is_found_at_the_rise(self):
        self.radios[:] = [FakeRadio(1, "rtl_sdr 00000042")]
        plug_usb_device(self.usb, "1-1", serial="00000042")
        first = await self.ticked()
        # Radiolack started again with --rtl-sdr alone: nothing is read before the rise.
        self.radios[:] = [FakeRadio(1, "rtl_tcp"), FakeRadio(2, "rtl_sdr 0")]
        await self.at(first["rise_s"] - 30)
        self.assertEqual((self.looks, self.described(satellite_sky.NUMBER)["radio"]), (0, None))
        await self.at(first["rise_s"] + 1)
        self.assertEqual((self.numbers(0), self.numbers(1)), ([], [satellite_sky.NUMBER]))
        self.assertEqual(self.described(satellite_sky.NUMBER)["radio"], 2)
        # Read once for the pass, which its radio keeps until its set, the satellite ticked on that receiver still.
        for later_s in (2, 60, 120):
            await self.at(first["rise_s"] + later_s)
        self.assertEqual((self.looks, self.radios[1].ended), (1, 0))
        await self.at(first["set_s"] + 1)
        self.assertEqual((self.looks, self.radios[1].ended), (1, 1))
        self.assertEqual(self.scheduler.stored()["auto"][0]["receiver"], "rtl_sdr 00000042")
        # Another receiver in its place at the next rise: not that one.
        shutil.rmtree(self.usb / "1-1")
        plug_usb_device(self.usb, "1-1", serial="00000043")
        following = next(each for each in self.scheduler.state()["passes"] if each["rise_s"] > self.now)
        with captured_log() as log:
            await self.at(following["rise_s"] + 1)
        self.assertRegex(log.left_out[0], "is skipped: its receiver is not there$")
        self.assertEqual((self.looks, self.numbers(1)), (2, [satellite_sky.NUMBER]))

    async def test_a_receiver_ticked_by_its_serial_number_is_never_guessed(self):
        one, other = ("1-1", {"serial": "00000042"}), ("1-2", {"serial": "00000043"})
        for name, plugged, key, looks in (
                ("several plugged in", (one, other), "rtl_sdr 0", 1),
                ("none", (), "rtl_sdr 0", 1),
                ("another opened by its serial number", (one,), "rtl_sdr 00000043", 1),
                ("an rtl_tcp that the user runs", (one,), "rtl_tcp", 1)):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as usb:
                self.usb, self.looks = Path(usb), 0
                for where, described in plugged:
                    plug_usb_device(self.usb, where, **described)
                self.begin()
                self.radios[:] = [FakeRadio(1, "rtl_sdr 00000042")]
                first = await self.ticked()
                self.radios[:] = [FakeRadio(1, key)]
                with captured_log() as log:
                    await self.at(first["rise_s"] + 1)
                    await self.at(first["rise_s"] + 2)
                self.assertRegex(log.left_out[0], "is skipped: its receiver is not there$")
                self.assertEqual((self.looks, self.numbers()), (looks, []))
        # Nor sought for another kind of receiver, or for one that a radio reads.
        for key, after in (("soapy hackrf 0001", "rtl_sdr 0"), ("rtl_sdr 00000042", "rtl_sdr 00000042")):
            with self.subTest(key=key, after=after):
                self.looks = 0
                self.begin()
                self.radios[:] = [FakeRadio(1, key)]
                first = await self.ticked()
                self.radios[:] = [FakeRadio(1, after)]
                with captured_log():
                    await self.at(first["rise_s"] + 1)
                self.assertEqual(self.looks, 0)

    async def test_a_receiver_that_is_not_there_skips_the_pass(self):
        first = await self.ticked()
        self.radios.clear()
        self.assertIsNone(self.scheduler.state()["passes"][0]["radio"])
        self.now = first["rise_s"] + 1
        with captured_log() as log:
            self.scheduler.tick()
        self.assertRegex(log.output[0], rf"^{satellite_sky.NAME}'s pass at \d\d:\d\d UTC is skipped: "
                                        "its receiver is not there$")
        self.assertEqual((len(log.output), log.reported), (1, []))
        self.assertEqual((self.scheduler.state()["passes"][0]["state"], self.scheduler.state()["passes"][0]["why"]),
                         ("skipped", "receiver"))

    async def test_a_radio_that_refuses_skips_the_pass_saying_why(self):
        first = await self.ticked()
        self.radios[0].refusal = "this receiver does not tune"
        self.now = first["rise_s"] + 1
        with captured_log() as log:
            self.scheduler.tick()
        self.assertRegex(log.output[0], "is skipped: this receiver does not tune$")
        self.assertEqual((len(log.output), log.reported), (1, []))
        described = self.scheduler.state()["passes"][0]
        self.assertEqual((described["state"], described["why"], described["refused"]),
                         ("skipped", "refused", "this receiver does not tune"))

    async def test_a_radio_that_refuses_a_moment_later_from_its_process_skips_the_pass_too(self):
        first, other = await self.both()
        await self.at(first["rise_s"] + 1)
        [given], changes = self.radios[0].taken, self.changes
        self.radios[0].held = None
        with captured_log() as log:
            self.scheduler.refused(self.radios[0], given, "the receiver tunes from 24 to 1766 MHz")
            self.scheduler.refused(self.radios[0], given, "said again")
        self.assertRegex(log.output[0], "is skipped: the receiver tunes from 24 to 1766 MHz$")
        self.assertEqual((len(log.output), log.reported, self.changes), (1, [], changes + 1))
        described = self.described(satellite_sky.NUMBER)
        self.assertEqual((described["state"], described["why"], described["refused"]),
                         ("skipped", "refused", "the receiver tunes from 24 to 1766 MHz"))
        # Its receiver is free for the next.
        self.assertEqual(self.described(OTHER)["state"], "scheduled")
        await self.at(other["rise_s"] + 1)
        self.assertEqual(self.numbers(), [satellite_sky.NUMBER, OTHER])

    async def test_a_refusal_that_comes_too_late_changes_nothing(self):
        self.radios.append(FakeRadio(2, ANOTHER))
        first = await self.ticked()
        await self.at(first["rise_s"] + 1)
        [given] = self.radios[0].taken
        with captured_log() as log:
            self.scheduler.refused(self.radios[1], given, "of another receiver")
            self.assertEqual(self.described(satellite_sky.NUMBER)["state"], "scheduled")
            await self.configure({"pass": {"number": satellite_sky.NUMBER, "rise_s": first["rise_s"], "on": False}})
            self.scheduler.refused(self.radios[0], given, "skipped meanwhile")
            await self.configure({"untick": satellite_sky.NUMBER})
            self.scheduler.refused(self.radios[0], given, "unticked meanwhile")
        self.assertEqual(log.output, [])

    async def test_a_tick_that_fails_is_logged_alone_and_the_next_one_comes(self):
        with mock.patch.object(self.scheduler, "tick", side_effect=RuntimeError("a test")), captured_log() as log:
            self.scheduler._tick()
        self.assertEqual((log.output, log.reported), (["the scheduler's tick failed"], []))
        self.assertIsNotNone(self.scheduler._timer)

    async def test_the_second_of_two_passes_that_overlap_is_skipped_and_logged(self):
        await self.ticked()
        with self.assertLogs("radiolack.schedule", "INFO") as logs:
            await self.configure({"auto": {"number": OTHER, "radio": 1}})
        self.assertIn("another pass holds its receiver", logs.output[0])
        first, other = self.scheduler.state()["passes"][:2]
        self.assertEqual([(first["number"], first["state"]), (other["number"], other["state"], other["why"])],
                         [(satellite_sky.NUMBER, "scheduled"), (OTHER, "skipped", "overlap")])
        self.now = other["rise_s"] + 1
        self.scheduler.tick()
        self.assertEqual([each["number"] for each in self.radios[0].taken], [satellite_sky.NUMBER])

    async def test_refused_commands_change_nothing(self):
        await self.ticked()
        before = self.scheduler.stored()
        for changes, why in (
                ({}, "alone"),
                ({"auto": {"number": 5}, "untick": 5}, "alone"),
                ({"auto": {"number": satellite_sky.NUMBER, "colour": 1}}, "unknown auto field"),
                ({"auto": {"number": 77}}, "not listed"),
                ({"auto": {"number": OTHER}}, "name it"),
                ({"auto": {"number": OTHER, "radio": 9}}, "no such receiver"),
                ({"auto": {"number": satellite_sky.NUMBER, "min_elevation_deg": 85}}, "minimum elevation"),
                ({"auto": {"number": satellite_sky.NUMBER, "min_elevation_deg": 10 ** 400}}, "minimum elevation"),
                ({"auto": {"number": satellite_sky.NUMBER, "frequency_hz": 100}}, "on that frequency"),
                ({"auto": {"number": satellite_sky.NUMBER, "record_audio": 1}}, "true or false"),
                ({"untick": OTHER}, "not received automatically"),
                ({"pass": {"number": satellite_sky.NUMBER, "rise_s": 1.0, "on": False}}, "no pass"),
                ({"pass": {"number": satellite_sky.NUMBER, "rise_s": 10 ** 400, "on": False}}, "a pass's rise"),
                ({"pass": {"number": satellite_sky.NUMBER, "rise_s": 1.0}}, "number and rise"),
                ({"pass": {"number": satellite_sky.NUMBER, "rise_s": self.now, "on": "no"}}, "true or false")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, why):
                self.scheduler.configure(changes, self.radio)
        self.assertEqual(self.scheduler.stored(), before)

    async def test_an_imaging_satellite_takes_one_of_its_lrpt_downlinks_and_no_audio(self):
        self.sky = a_sky(self.highest_s, weather=True)
        for asked, why in (({"record_audio": True}, "Meteor-M takes its passes, without audio"),
                           ({"frequency_hz": satellite_sky.DOWNLINK_HZ}, "sends no images on that frequency"),
                           ({"frequency_hz": 137_500_000}, "sends no images on that frequency"),
                           ({"frequency_hz": "137.1"}, "a frequency in Hz")):
            with self.subTest(asked=asked), self.assertRaisesRegex(ValueError, why):
                self.scheduler.configure({"auto": {"number": satellite_sky.NUMBER, "radio": 1, **asked}}, self.radio)
        self.assertEqual(self.scheduler.stored()["auto"], [])
        first = await self.ticked()
        self.assertEqual((first["imaging"], first["frequency_hz"], first["record_audio"]), (True, None, False))
        # Its own, given to the radio at the pass's rise, kept as something else changes, and None the default again.
        first = await self.ticked(frequency_hz=SECOND_HZ)
        self.assertEqual(first["frequency_hz"], SECOND_HZ)
        await self.ticked(min_elevation_deg=30)
        self.assertEqual(self.scheduler.state()["auto"][0]["frequency_hz"], SECOND_HZ)
        await self.at(first["rise_s"] + 1)
        self.assertEqual([each["frequency_hz"] for each in self.radios[0].taken], [SECOND_HZ])
        self.assertEqual((await self.ticked(frequency_hz=None))["frequency_hz"], None)

    async def test_an_imaging_pass_skipped_is_told_to_meteor_m_s_journal_once_at_its_rise(self):
        self.sky = a_sky(self.highest_s, weather=True)
        first = await self.ticked()
        await self.configure({"pass": {"number": satellite_sky.NUMBER, "rise_s": first["rise_s"], "on": False}})
        self.now = first["rise_s"] - 5
        self.scheduler.tick()
        self.assertEqual(self.radios[0].skipped, [])
        self.now = first["rise_s"] + 1
        self.scheduler.tick()
        self.scheduler.tick()
        self.assertEqual([(each["name"], each["why"]) for each in self.radios[0].skipped],
                         [(satellite_sky.WEATHER_NAME, "skipped from the schedule")])
        self.assertEqual(self.radios[0].taken, [])

    async def test_without_its_receiver_the_radios_where_meteor_m_runs_are_told(self):
        self.sky = a_sky(self.highest_s, weather=True)
        first = await self.ticked()
        other = FakeRadio(2, "rtl_sdr:00000002")
        other.plugins = ["meteor"]
        self.radios[:] = [other, FakeRadio(3, "rtl_sdr:00000003")]
        self.now = first["rise_s"] + 1
        with self.assertLogs("radiolack.schedule", "WARNING"):
            self.scheduler.tick()
        self.assertEqual([each["why"] for each in other.skipped], ["its receiver is not there"])
        self.assertEqual(self.radios[1].skipped, [])

    async def test_a_satellite_without_images_tells_no_journal(self):
        first = await self.ticked()
        await self.configure({"pass": {"number": satellite_sky.NUMBER, "rise_s": first["rise_s"], "on": False}})
        self.now = first["rise_s"] + 1
        self.scheduler.tick()
        self.assertEqual(self.radios[0].skipped, [])

    async def test_restored_from_the_settings_and_planned_once_started(self):
        auto = Auto(satellite_sky.NUMBER, RECEIVER, min_elevation_deg=10.0)
        scheduler = Scheduler({"auto": [auto.stored()]}, sky=lambda: self.sky, radios=lambda: self.radios,
                              on_change=self.changed, on_settings=self.saved, clock=lambda: self.now)
        self.addCleanup(scheduler.close)
        self.assertTrue(scheduler.ticked)
        scheduler.start()
        await scheduler.planned_now()
        state = scheduler.state()
        self.assertEqual(state["auto"][0]["min_elevation_deg"], 10.0)
        self.assertTrue(any(each["state"] == "scheduled" for each in state["passes"]))
        await asyncio.sleep(0)


if __name__ == "__main__":
    unittest.main()
