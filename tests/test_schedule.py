"""The engine's scheduler (schedule.py): the satellites received
automatically, their saved form, the passes planned, skipped, added and
overlapping, and the scheduler on its own clock with stand-in radios: the
minute's notice, a pass taken and given back, Skip, a receiver missing and
a radio that refuses, which no problem report says. The radio's part, a pass
taking a real receiver, is tests/test_scheduled_pass.py's."""

from __future__ import annotations

import asyncio
import dataclasses
import time
import unittest
from typing import Any
from unittest import mock

from radiolack import schedule
from radiolack.satellites import checked_satellite
from radiolack.schedule import Auto, Scheduler, plan, restored
from radiolack.sky import Sky, Tracker
from tests import satellite_sky
from tests.fakes import captured_log
from tests.test_satellites_plugin import needs_sgp4

RECEIVER = "rtl_sdr:00000001"
OTHER = 900_000_002         # a second fictitious satellite, on the first's orbit two minutes later


def a_sky(highest_s: float, *, weather: bool = False, second: bool = False, position: bool = True) -> Sky:
    """The fictitious satellite, highest over the antenna at ``highest_s``,
    as a weather satellite with ``weather``, and with ``second`` another
    on its orbit two minutes later."""
    entry = satellite_sky.weather_entry() if weather else satellite_sky.satellite_entry()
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

    def planned(self, *autos: Auto, sky: Sky | None = None) -> list[schedule.Planned]:
        found, problems = plan(list(autos), sky or self.sky, self.now_s, Tracker())
        self.assertEqual(problems, {})
        return found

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
        found = self.planned(Auto(OTHER, "rtl_sdr:00000002"), Auto(satellite_sky.NUMBER, RECEIVER))
        self.assertEqual([each.state for each in found[:2]], ["scheduled", "scheduled"])

    def test_why_a_satellite_has_no_passes(self):
        autos = [Auto(satellite_sky.NUMBER, RECEIVER), Auto(123, RECEIVER)]
        found, problems = plan(autos, a_sky(self.highest_s, position=False), self.now_s, Tracker())
        self.assertEqual((found, problems), ([], {satellite_sky.NUMBER: "it needs the antenna's position",
                                                 123: "it is no longer listed"}))
        found, problems = plan(autos[:1], Sky([checked_satellite(satellite_sky.satellite_entry())], {},
                                              satellite_sky.POSITION), self.now_s, Tracker())
        self.assertEqual((found, problems), ([], {satellite_sky.NUMBER: "it needs its orbital elements"}))

    def test_the_schedule_message_names_the_radio_and_the_notice(self):
        first = self.planned(Auto(satellite_sky.NUMBER, RECEIVER))[0]
        described = first.describe(2, first.rise_s - 30)
        self.assertEqual((described["radio"], described["state"], described["noticed"], described["imaging"]),
                         (2, "scheduled", True, False))
        self.assertFalse(first.describe(None, first.rise_s - 90)["noticed"])
        self.assertFalse(first.describe(None, first.rise_s + 1)["noticed"])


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
        self.assertEqual(auto.forgotten(2000.0 + schedule.KEPT_S + 1), Auto(5, RECEIVER, skipped=(9000.0,)))


class FakeSource:
    def __init__(self, key: str) -> None:
        self.settings_key = key


class FakeRadio:
    """A radio as the scheduler sees it: the pass it holds, the passes
    taken and given back, and a refusal when asked."""

    def __init__(self, radio_id: int, key: str = RECEIVER) -> None:
        self.id = radio_id
        self.source = FakeSource(key)
        self.held: dict[str, Any] | None = None
        self.taken: list[dict[str, Any]] = []
        self.ended = 0
        self.refusal: str | None = None
        self.skipped: list[dict[str, Any]] = []
        self.plugins: list[str] = []

    def summary(self) -> dict[str, Any]:
        held = self.held
        return {"id": self.id, "plugins": self.plugins, "pass": None if held is None else {
            "number": held["number"], "name": held["name"], "rise_s": held["rise_s"], "set_s": held["set_s"],
            "by_hand": False}}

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
        self.now = self.highest_s - 1800
        self.radios = [FakeRadio(1)]
        self.changes = 0
        self.saves = 0
        self.scheduler = Scheduler(None, sky=lambda: self.sky, radios=lambda: self.radios,
                                   on_change=self.changed, on_settings=self.saved, clock=lambda: self.now)
        self.addCleanup(self.scheduler.close)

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

    async def test_a_pass_takes_its_receiver_at_its_rise_and_gives_it_back_at_its_set(self):
        first = await self.ticked()
        self.assertEqual(self.saves, 1)
        state = self.scheduler.state()
        self.assertEqual(state["auto"], [{"number": satellite_sky.NUMBER, "name": satellite_sky.NAME, "radio": 1,
                                          "min_elevation_deg": 20.0, "frequency_hz": None, "record_audio": False,
                                          "imaging": False, "problem": None}])
        self.assertEqual((first["radio"], first["noticed"]), (1, False))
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
                ({"auto": {"number": satellite_sky.NUMBER, "frequency_hz": 100}}, "on that frequency"),
                ({"auto": {"number": satellite_sky.NUMBER, "record_audio": 1}}, "true or false"),
                ({"untick": OTHER}, "not received automatically"),
                ({"pass": {"number": satellite_sky.NUMBER, "rise_s": 1.0, "on": False}}, "no pass"),
                ({"pass": {"number": satellite_sky.NUMBER, "rise_s": 1.0}}, "number and rise"),
                ({"pass": {"number": satellite_sky.NUMBER, "rise_s": self.now, "on": "no"}}, "true or false")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, why):
                self.scheduler.configure(changes, self.radio)
        self.assertEqual(self.scheduler.stored(), before)

    async def test_an_imaging_satellite_takes_neither_a_downlink_nor_audio(self):
        self.sky = a_sky(self.highest_s, weather=True)
        with self.assertRaisesRegex(ValueError, "Meteor-M takes its passes"):
            self.scheduler.configure({"auto": {"number": satellite_sky.NUMBER, "radio": 1, "record_audio": True}},
                                     self.radio)
        first = await self.ticked()
        self.assertEqual((first["imaging"], first["frequency_hz"], first["record_audio"]), (True, None, False))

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
