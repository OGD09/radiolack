"""A radio's plugins (docs/design/plugins.md, Where a plugin runs, and
Protocol): which run, their settings, saved with the radio, the
interfaces' commands, and the results sent to the interfaces that follow
them.

The radio hands every block it reads to the plugins that take the
receiver or channels, and the VFO's audio, with its mode, to those that
take the audio, each plugin's input being the one its settings choose; it
computes that audio while one of them runs, as it does for an interface
that listens. While a plugin runs or waits, the radio keeps
reading without any interface. Any interface, remote devices included,
starts and stops a plugin and changes its settings; a plugin that runs
already starts again only once stopped by an error. Each interface
follows the results of the plugins it names, and of those alone: it
receives all of them at once, then, at most once a second and only when
they changed, every entity and the messages that came since. A plugin
that the user stops takes its results away; one stopped by an error keeps
them until it starts again.

A plugin that declares where it tunes a receiver may reserve its radio's
(docs/design/plugins.md, Reserved receivers), one plugin at a time: the
radio tunes the receiver for it, or refuses saying why, before anything
changes, and from then on refuses what would move the receiver, naming
the plugin. Releasing the receiver keeps the plugin running, passive;
stopping the plugin, by the user or after an error, releases it. Either
way the radio brings the receiver back where it was. A plugin whose
reservation follows the clock (core.py's ``Plugin.hops``, FT8 and WSPR's
band hopping) moves the receiver it holds in place once a second at most,
when its reservation changes; where the radio refuses, the receiver stays
where it was, and the plugins state says which reservation was skipped
and why (``hop``), until the next one comes. A pass that suspends the
plugin stops its hops until it gives the receiver back, the plugin then
taking the reservation of that time.

A setting that takes its default from the band plan (core.py) follows the
plan in use until the user gives it a value, and is saved only once given:
``plan_changed`` brings the others to the new plan's. A plugin that
takes several channels (core.py, "channels") takes them from the plan's
known frequencies that name it, which its run reads at each block, and
the plugins state lists them (``channels``).

A plugin that names its journal's format saves its journal when an
interface asks, never at start (docs/design/plugins.md, Saved journals):
the radio opens a recording for it (recordings.JournalRecording), which the
run hands every frame from then on, until an interface stops it, the
plugin stops, by the user or after an error, the radio closes, or the
recording stops by itself, short of space, on a disk error, or when the
radio stops it ("source": the simulated band was chosen). The plugins state
gives each one's file and size, every second while it grows, and why the
latest stopped by itself.

A plugin that takes a channel, its own or the VFO's, records it in the
recordings folder when an interface asks (``channel_iq``), as it saves
its journal, and the plugins state gives the file and its size
likewise; it also stops when the channel's rate changes. A plugin that
takes several channels records none of them. This
computer's interfaces start a plugin on an I/Q recording of the folder
(``recording``) in place of its radio's samples, taking its channel, or
channels, where its settings choose the VFO's, for that run alone: the
settings kept, saved and sent stay the user's; the plugins state gives the
recording's name, length and share read, and the radio does not read
for it.

A plugin's local outputs (docs/design/plugins.md, Local outputs) are off
until this computer turns them on, an interface of its own or a start
option, never a remote client, each on its port, saved with the plugin's
settings. An output that is on listens while its plugin runs or waits
(plugins/outputs.py); the plugins state gives each one's port, whether it
listens and its clients, or why it does not listen, and each plugin's
requests to transmit since it started, such as the frames that a KISS
output's programs sent, all refused (``refused``, from transmit.py).

A plugin that gives images (core.py; docs/design/plugins.md, SSTV's
images) sends what it shows, the image being received among it, to the
interfaces that follow it, a few times a second when it changed, each
receiving the rows it lacks (``plugin_live``); its results list the
images that ended, each of which an interface asks for, as a PNG
(``plugin_image``), its first view with its mesh, where an image placed
on the Earth lies. Any interface, remote devices included, saves one
into the recordings folder (``save``), as it starts a recording; while
the setting that the plugin names is on, each image is saved as it
ends. The radio writes it from a worker thread; the plugins state says
why the latest save failed, if it did (``image_problem``), and of which
image (``image_problem_number``), naming the plugin and never the file,
as the output does. Any interface shifts and straightens an image of a
plugin that allows it, a weather chart (``adjust``, core.py's
``Plugin.adjust``), for every interface; it is saved so.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import functools
import logging
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import numpy as np

from .. import pngfile, transmit
from .core import (FIRST_VIEW, MESH_VIEW, OUTPUTS_KEY, SLANT_MAX_PPM, UDP, ImagePart, Output, Plugin, PluginRun,
                   RecordingSource, Reservation, Value, channel_waits, channels_wait, frequency_waits, held_first,
                   image_file, mhz_text)
from ..recordings import meta_name
from ..report import unreported
from .outputs import DatagramSender, OutputListener

log = logging.getLogger(__name__)

RESULTS_INTERVAL_S = 1.0        # an interface receives a plugin's results at most this often
LIVE_INTERVAL_S = 0.25          # and what a plugin that gives images shows, at most this often
ENDING_WAIT_S = 0.2             # a start waits this long, at most, for the block that a stopped run still decodes
REST_AFTER_S = 5.0              # a plugin that a pass started rests this long after its work ended
FIELDS = ("id", "run", "reserve", "settings", "results", "journal", "outputs", "image", "view", "save", "adjust",
          "recording",
          "channel_iq")
OUTPUT_FIELDS = ("on", "port")
# Why a journal, or a channel's recording, stopped by itself, as the output tells it.
JOURNAL_STOPS = {"plugin": "its plugin stopped on an error", "source": "the simulated band was chosen",
                 "space": "less than 2 GiB is free on its disk", "disk": "a disk error",
                 "rate": "its channel's rate changed", "refused": "it could not start"}
RECORDING_INPUTS = ("receiver", "channel", "channels")     # the inputs that a recording gives (module docstring)
DESCRIBED_INPUTS = {"receiver": "the receiver's samples", "audio": "the VFO's audio", "none": "no samples",
                    "channels": "several channels"}


class PluginHost:
    """The plugins of one radio (module docstring). ``catalogue`` holds the
    engine's plugins by id, ``saved`` their settings as the radio saved
    them. ``on_state`` is called when the plugins state changes, and
    ``on_settings`` when a setting does, which the radio saves; both on the
    event loop. ``reserve`` tunes the radio's receiver for a plugin and its
    settings, or raises ValueError, saying why, changing nothing;
    ``release`` brings the receiver back. ``planned`` gives the lowest
    frequency, in hertz, among the band plan's entries whose decoder names
    a plugin, by its id, or None, and ``planned_frequencies`` the plan's
    known frequencies that name it, lowest first, each its frequency and
    name, which the plugins' threads read. ``open_journal`` opens and starts a
    plugin's journal, by its id, its format (``Plugin.journal``) and its
    parts (``Plugin.journal_parts``), or raises ValueError, saying why.
    ``context`` gives the blocks' context, ``keys`` the user's keys for
    the plugins that take them, and ``shift`` a channel's
    Doppler shift for its frequency while the radio follows a satellite
    (core.py), all three read from the plugins' threads. ``save_image`` saves
    a plugin's image, by its id, start, label and PNG's bytes, or a
    function that makes them in the thread that writes them, and the
    view's name for one of an image's other views: it raises
    ValueError, saying why, or gives a future of the file's name, which
    raises ValueError or OSError should the writing fail.
    ``open_recording`` opens an I/Q recording of the recordings folder,
    by its data file's name, for a plugin to decode
    (recordings.IQReader), or raises ValueError, saying why;
    ``open_channel_iq`` opens and starts a plugin's channel's recording
    (recordings.ChannelRecording), by its id, the channel's frequency,
    or None for the VFO's, and the rate that the plugin asks of its
    channel, or raises ValueError, saying why. ``learned`` takes a key that
    a plugin completed from what it heard (``Output.learned``), on the event
    loop."""

    def __init__(self, catalogue: Mapping[str, Plugin], saved: object, *, on_state: Callable[[], None],
                 on_settings: Callable[[], None], reserve: Callable[[Plugin, Mapping[str, Value]], None],
                 release: Callable[[], None],
                 planned: Callable[[str], float | None] = lambda plugin_id: None,
                 planned_frequencies: Callable[[str], Sequence[tuple[int, str]]] = lambda plugin_id: (),
                 open_journal: Callable[[str, str, Sequence[str]], Any] | None = None, radio: int = 1,
                 context: Callable[[], Any] = lambda: None, keys: Callable[[], Any] = lambda: None,
                 shift: Callable[[float], float] = lambda frequency_hz: 0.0,
                 save_image: Callable[..., Any] | None = None,
                 open_recording: Callable[[str], RecordingSource] | None = None,
                 open_channel_iq: Callable[[str, float | None, float], Any] | None = None,
                 learned: Callable[[Any], None] = lambda key: None) -> None:
        self._catalogue = dict(catalogue)
        self._open_recording = open_recording
        self._open_channel_iq = open_channel_iq
        self._channel_iqs: dict[str, Any] = {}          # the channels recorded, by plugin: ChannelRecording
        self._channel_iq_bytes: dict[str, int] = {}     # their sizes as the latest state told them
        self._channel_iq_stopped: dict[str, dict[str, str]] = {}   # why each one's latest stopped by itself
        self._progress_sent: dict[str, int] = {}        # each recording decoded: its samples read, as told
        self._save_image = save_image
        self._context = context
        self._keys = keys
        self._learned = learned
        self._shift = shift
        self._radio = radio
        self._planned = planned
        self._planned_frequencies = planned_frequencies
        saved_plugins = saved if isinstance(saved, dict) else {}
        self._settings = {plugin_id: plugin.restored(saved_plugins.get(plugin_id))
                          for plugin_id, plugin in self._catalogue.items()}
        # The settings that the plan gives, by plugin: those that the user
        # has not given, or gave their default, which stands for the plan's.
        self._from_plan = {plugin_id: {setting.key for setting in plugin.settings if setting.planned
                                       and self._settings[plugin_id][setting.key] == setting.default}
                           for plugin_id, plugin in self._catalogue.items()}
        for plugin_id in self._catalogue:
            self._settings[plugin_id] = self._with_plan(plugin_id, self._settings[plugin_id])
        self._on_state = on_state
        self._on_settings = on_settings
        self._reserve = reserve
        self._release = release
        self.holder: Plugin | None = None       # the plugin that holds the receiver, if any
        # Where the receiver reserved for the holder was tuned last, and,
        # for a plugin that hops, the reservation that the radio refused,
        # with why, while it is the one its clock gives.
        self._held_where: Reservation | None = None
        self._hop_skipped: tuple[Reservation, str] | None = None
        # The plugin that held the receiver when a satellite's pass took it,
        # and why it waits, until the pass gives it back (``suspend``).
        self._suspended: tuple[str, str] | None = None
        # The plugin that a pass started, until a client starts or reserves
        # it too (``started_by_pass``); when it last had something to do, on
        # the monotonic clock; and whether it rests since (``_rest``).
        self._by_pass: str | None = None
        self._worked_s = 0.0
        self._rested = False
        self._runs: dict[str, PluginRun] = {}
        self._ending: dict[str, PluginRun] = {}     # runs stopped whose thread may still decode a block
        # Each interface that follows results: by plugin, the run it heard
        # of last, its latest message's sequence and its results' version.
        self._followers: dict[Any, dict[str, tuple[PluginRun | None, int, int]]] = {}
        self._lost_sent: dict[str, float] = {}      # each run's losses as the latest state told them
        # The requests to transmit refused before each run started, and
        # each run's as the latest state told them (transmit.py).
        self._refused_before: dict[str, int] = {}
        self._refused_sent: dict[str, int] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._timer: asyncio.TimerHandle | None = None
        self._closed = False
        self._open_journal = open_journal
        self._journals: dict[str, Any] = {}             # the journals saved, by plugin: JournalRecording
        self._journal_bytes: dict[str, int] = {}        # their sizes as the latest state told them
        self._journal_stopped: dict[str, dict[str, str]] = {}  # why each one's latest stopped by itself
        # Each plugin's outputs, on or off, and their ports, by name; and the
        # listeners of those that listen, with the port each was asked.
        self._outputs = {plugin_id: _restored_outputs(plugin, saved_plugins.get(plugin_id))
                         for plugin_id, plugin in self._catalogue.items()}
        self._listeners: dict[tuple[str, str], tuple[int, OutputListener | DatagramSender]] = {}
        # What each interface that follows a plugin giving images heard of
        # what it shows: by plugin, the run, its live version, and the
        # image being received with the rows it holds.
        self._watchers: dict[Any, dict[str, tuple[PluginRun | None, int, str | None, int]]] = {}
        self._live_timer: asyncio.TimerHandle | None = None
        self._images_checked: dict[str, int] = {}      # each run's latest image looked at for Save every image
        self._saving: set[tuple[int, int]] = set()      # the images being saved: id(run), number
        self._image_problem: dict[str, tuple[str, int]] = {}    # why each plugin's latest save failed, its image

    @property
    def running(self) -> bool:
        """Whether a plugin that takes samples runs or waits, which keeps
        the radio reading: one without input (core.py), or on a recording,
        does not, nor one that a pass started, once it rests."""
        return any(run.active and run.recording is None and self._input(plugin_id) != "none"
                   and not (plugin_id == self._by_pass and self._rested and self.holder is None)
                   for plugin_id, run in self._runs.items())

    def started_by_pass(self, plugin_id: str) -> None:
        """A satellite's pass started ``plugin_id``, not a client: it runs
        on after the set, its results kept, but keeps the radio reading no
        longer than its work lasts (the owner, 2026-12-25)."""
        self._by_pass, self._worked_s, self._rested = plugin_id, time.monotonic(), False

    def kept_by_client(self, plugin_id: str) -> None:
        """A client started or reserved ``plugin_id``: it keeps the radio
        reading until it stops, whatever started it."""
        if plugin_id == self._by_pass:
            self._by_pass = None
            self._on_state()        # the radio reads again, if it stopped

    def _rest(self) -> bool:
        """Whether the plugin that a pass started began to rest, or to work
        again, since the latest look: it rests ``REST_AFTER_S`` after it
        last held the receiver, showed itself ``busy`` (its live fields) or
        had an image to save."""
        run = None if self._by_pass is None else self._runs.get(self._by_pass)
        if run is None:
            return False
        now_s = time.monotonic()
        if (self.holder is not None or run.results.live(None, 0)[0].get("busy") is True
                or any(owner == id(run) for owner, _ in self._saving)):
            self._worked_s = now_s
        before, self._rested = self._rested, now_s - self._worked_s >= REST_AFTER_S
        return self._rested != before

    def suspend(self, why: str) -> None:
        """A satellite's pass takes the receiver (schedule.py): the plugin
        that holds it, if any, lets it go without the receiver coming back,
        and waits, its state saying ``why``, until ``resume``."""
        if self.holder is not None:
            self._suspended = (self.holder.id, why)
            self.holder = None
            self._on_state()

    @unreported()
    def resume(self) -> None:
        """The pass gave the receiver back: the plugin that held it takes it
        again, unless it stopped or was released meanwhile; where the
        receiver refuses, it runs on without it, which the log says."""
        suspended, self._suspended = self._suspended, None
        if suspended is None or self._closed:
            return
        plugin_id = suspended[0]
        run = self._runs.get(plugin_id)
        if run is None or not run.active or self.holder is not None:
            self._on_state()
            return
        plugin = self._catalogue[plugin_id]
        try:
            self._tune(plugin, self._settings[plugin_id])
        except ValueError as error:
            log.warning("%s did not take its receiver back after the pass: %s", plugin.name, error)
        else:
            self.holder = plugin
        self._on_state()

    def on_recording(self, plugin_id: str) -> bool:
        """Whether ``plugin_id`` decodes an I/Q recording of the folder."""
        run = self._runs.get(plugin_id)
        return run is not None and run.active and run.recording is not None

    def note(self, plugin_id: str, fields: dict[str, Any]) -> None:
        """A message in ``plugin_id``'s results, as its decoder would give
        it, while it runs or waits: the scheduler's events in Meteor-M's
        journal (schedule.py)."""
        run = self._runs.get(plugin_id)
        if run is not None and run.active:
            run.results.add(Output(messages=[dict(fields)]), time.time())

    @property
    def suspended(self) -> str | None:
        """The plugin that waits for a pass to give its receiver back."""
        return None if self._suspended is None else self._suspended[0]

    def running_ids(self) -> list[str]:
        """The plugins that run or wait, in the catalogue's order."""
        return [plugin_id for plugin_id in self._catalogue
                if (run := self._runs.get(plugin_id)) is not None and run.active]

    @property
    def wants_audio(self) -> bool:
        """Whether a plugin that takes the VFO's audio runs or waits."""
        return any(run.active and run.recording is None and self._input(plugin_id) == "audio"
                   for plugin_id, run in self._runs.items())

    @property
    def journals_run(self) -> bool:
        """Whether a journal is saved."""
        return bool(self._journals)

    @property
    def channels_recorded(self) -> bool:
        """Whether a plugin's channel is recorded."""
        return bool(self._channel_iqs)

    def journal_files(self) -> set[str]:
        """The files of the journals saved and the channels recorded, which
        their threads write."""
        files = {file for journal in self._journals.values() for file in journal.files}
        for recording in self._channel_iqs.values():
            if recording.file is not None:
                files |= {recording.file, meta_name(recording.file)}
        return files

    def values(self, plugin_id: str) -> dict[str, Value]:
        """A plugin's settings in use, those that the band plan gives
        included."""
        return dict(self._settings[plugin_id])

    def settings(self) -> dict[str, dict[str, Value]]:
        """Each plugin's settings, as the radio saves them: those that the
        band plan gives left out."""
        return {plugin_id: {key: value for key, value in values.items() if key not in self._from_plan[plugin_id]}
                for plugin_id, values in self._settings.items()}

    def saved(self) -> dict[str, dict[str, Any]]:
        """Each plugin's settings as the radio saves them, with its outputs
        where any differs from its declaration's: off on its own port."""
        saved: dict[str, dict[str, Any]] = {}
        for plugin_id, values in self.settings().items():
            plugin = self._catalogue[plugin_id]
            outputs = self._outputs[plugin_id]
            if any(outputs[output.name] != {"on": False, "port": output.port} for output in plugin.outputs):
                values = {**values, OUTPUTS_KEY: {name: dict(output) for name, output in outputs.items()}}
            saved[plugin_id] = values
        return saved

    def plan_changed(self) -> None:
        """The band plan in use changed: the settings that it gives follow
        it, in the plugins that run too, and so do the channels of those
        that take several, which their runs read from it."""
        changed = any(self._input(plugin_id) == "channels" for plugin_id in self._catalogue)
        for plugin_id, values in self._settings.items():
            planned = self._with_plan(plugin_id, values)
            if planned != values:
                plugin = self._catalogue[plugin_id]
                if self.holder is plugin:
                    self._follow_plan(plugin, values, planned)
                self._settings[plugin_id] = planned
                run = self._runs.get(plugin_id)
                if run is not None and run.active:
                    run.configure(self._used(plugin_id))
                changed = True
        if self.holder is not None and self.holder.reserve_planned is not None:
            settings = self._settings[self.holder.id]
            self._follow_plan(self.holder, settings, settings)
        if changed:
            self._on_state()

    def _follow_plan(self, plugin: Plugin, values: Mapping[str, Value], planned: Mapping[str, Value]) -> None:
        """The receiver that ``plugin`` holds moved to where the new plan's
        settings tune it, the ISM sensors' frequency, or its frequencies,
        LoRa's channels; where the receiver
        refuses, or the plan gives none, it stays, the plugin waiting while
        its channel lies outside the span, which its state says."""
        try:
            self._move_held(plugin, values, planned)
        except ValueError as error:
            log.info("%s keeps the receiver where it was: %s", plugin.name, error)

    def reservation(self, plugin: Plugin, settings: Mapping[str, Value]) -> Reservation:
        """Where ``plugin`` tunes a receiver reserved for it with
        ``settings`` and the band plan in use; raises ValueError, saying
        why, where they give it nowhere."""
        return plugin.reservation(settings, self._planned_frequencies(plugin.id))

    def _where(self, plugin: Plugin, settings: Mapping[str, Value]) -> Reservation | None:
        """Where ``plugin`` tunes a receiver reserved for it with
        ``settings``, or None where they give it nowhere, as the ISM
        sensors' without a Frequency."""
        try:
            return self.reservation(plugin, settings)
        except ValueError:
            return None

    def _move_held(self, plugin: Plugin, before: Mapping[str, Value], after: Mapping[str, Value]) -> None:
        """The receiver that ``plugin`` holds moved where ``after`` tunes
        it, when that differs from ``before``; raises ValueError, saying
        why, changing nothing, when the receiver refuses or ``after``
        gives it nowhere while ``before`` did, a plugin that hops then
        naming the release that it takes. A reservation that follows
        the band plan's frequencies is compared with where the receiver
        was tuned: the plan may have changed since."""
        was = self._held_where if plugin.reserve_planned is not None else self._where(plugin, before)
        will = self._where(plugin, after)
        if will is None and was is not None:
            if plugin.hops is not None:
                # Its own reason says how to reserve, the opposite of what turned the hopping off.
                raise ValueError(f"the receiver is reserved for {plugin.name}'s band hopping: release it first")
            self.reservation(plugin, after)     # raises, saying why
        if will is not None and will != was:
            self._tune(plugin, after)

    def _tune(self, plugin: Plugin, settings: Mapping[str, Value]) -> None:
        """Have the radio tune the receiver where ``plugin`` reserves it with
        ``settings``, noting where for its hops; raises ValueError, saying
        why, changing nothing, when the radio refuses."""
        self._reserve(plugin, settings)
        self._held_where, self._hop_skipped = self._where(plugin, settings), None

    def _hop(self, now_s: float) -> bool:
        """The receiver that a plugin that hops holds moved in place where
        its clock gives it at ``now_s``, when that changed; where the radio
        refuses, it stays, the refused reservation skipped until the clock
        gives another. Whether anything changed."""
        plugin = self.holder
        run = None if plugin is None else self._runs.get(plugin.id)
        if plugin is None or plugin.hops is None or run is None or not run.active:
            return False
        settings = self._settings[plugin.id]
        try:
            will = plugin.hops(settings, now_s).now
        except ValueError:
            return False
        skipped = None if self._hop_skipped is None else self._hop_skipped[0]
        if will in (self._held_where, skipped):
            return False
        try:
            self._tune(plugin, settings)
        except ValueError as error:
            why = str(error).removeprefix(f"{plugin.name} cannot reserve the receiver: ")
            self._hop_skipped = (will, why[:200])
            log.info("%s skipped %s: %s", plugin.name, will.label or "a hop", why)
        return True

    def _hop_state(self, plugin_id: str) -> dict[str, Any] | None:
        """A plugin that hops: while it holds the receiver, the label of
        where it tuned it, the next one's with the time of its slots, and
        the one skipped, with why, while its clock gives it; otherwise,
        why its settings give it no receiver to reserve, if they do not
        (``reserve_why``). None for any other plugin."""
        plugin = self._catalogue[plugin_id]
        if plugin.hops is None:
            return None
        state: dict[str, Any] = {"band": None, "next": None, "next_s": None, "skipped": None, "why": None,
                                 "reserve_why": None}
        try:
            hop = plugin.hops(self._settings[plugin_id], time.time())
        except ValueError as error:
            if self.holder is not plugin:
                state["reserve_why"] = str(error).removeprefix(f"{plugin.name} cannot reserve the receiver: ")[:200]
            return state
        if self.holder is not plugin or self._held_where is None:
            return state
        skipped = self._hop_skipped if self._hop_skipped is not None and self._hop_skipped[0] == hop.now else None
        state.update({"band": self._held_where.label, "next": None if hop.next is None else hop.next.label,
                      "next_s": hop.next_s, "skipped": None if skipped is None else skipped[0].label,
                      "why": None if skipped is None else skipped[1]})
        return state

    def _reservation_state(self, plugin_id: str) -> dict[str, Any] | None:
        """A plugin whose reservation follows the band plan's frequencies:
        the label and the channels of where it tuned the receiver it holds,
        or would tune one, or why its settings and the plan give it none,
        and the options that they leave to its choices. None for any other
        plugin."""
        plugin = self._catalogue[plugin_id]
        if plugin.reserve_planned is None:
            return None
        settings = self._settings[plugin_id]
        where, why = (self._held_where if self.holder is plugin else None), None
        if where is None:
            try:
                where = self.reservation(plugin, settings)
            except ValueError as error:
                why = str(error).removeprefix(f"{plugin.name} cannot reserve the receiver: ")[:200]
        offered = {} if plugin.offered is None else plugin.offered(settings, self._planned_frequencies(plugin_id))
        return {"label": None if where is None else where.label,
                "frequencies_hz": [] if where is None else list(where.channels_hz), "why": why,
                "offered": {key: list(options) for key, options in offered.items()}}

    def _with_plan(self, plugin_id: str, values: Mapping[str, Value],
                   from_plan: set[str] | None = None) -> dict[str, Value]:
        """``values`` with the settings that the band plan gives,
        ``from_plan`` or the plugin's, taken from it, their default where
        it names no frequency or one outside their range."""
        result = dict(values)
        plugin = self._catalogue[plugin_id]
        keys = self._from_plan[plugin_id] if from_plan is None else from_plan
        for setting in plugin.settings:
            if setting.key in keys:
                frequency_hz = self._planned(plugin_id)
                try:
                    result[setting.key] = setting.default if frequency_hz is None else setting.checked(frequency_hz)
                except ValueError:
                    result[setting.key] = setting.default
        return result

    def _used(self, plugin_id: str) -> dict[str, Value]:
        """The settings that a plugin decodes with: the user's, but on a
        recording, its own channel whatever they choose."""
        settings = self._settings[plugin_id]
        return self._on_own_channels(self._catalogue[plugin_id], settings) if self.on_recording(plugin_id) else settings

    def _input(self, plugin_id: str) -> str:
        """The input that a plugin takes, as its settings choose."""
        return self._catalogue[plugin_id].input_for(self._used(plugin_id))

    def _channel_state(self, plugin_id: str) -> dict[str, float] | None:
        """The channel of the span that a plugin's settings choose, its
        width and rate, for the suggestion's reach; None for another input
        or while they name no frequency."""
        plugin, settings = self._catalogue[plugin_id], self._used(plugin_id)
        if plugin.channel is None or plugin.input_for(settings) != "channel":
            return None
        channel = plugin.channel(settings)
        return None if channel is None else {"width_hz": channel.width_hz, "rate_hz": channel.rate_hz}

    def _held_channels(self, plugin: Plugin) -> tuple[float, ...]:
        """The centres of the channels that ``plugin`` holds the receiver
        for, none while it does not hold it; read from its thread too."""
        where = self._held_where
        return where.channels_hz if self.holder is plugin and where is not None else ()

    def _channels_state(self, plugin_id: str) -> list[dict[str, Any]] | None:
        """The channels that a "channels" plugin's settings and the band
        plan choose, each its frequency, width, rate, label and cost, within
        the span or not, those that it holds the receiver for first; None
        for another input. Channels that break the
        plugin's bounds, which stop it as it runs, are none here."""
        plugin, settings = self._catalogue[plugin_id], self._used(plugin_id)
        if plugin.channels is None or plugin.input_for(settings) != "channels":
            return None
        try:
            channels = held_first(plugin.channels_for(settings, self._planned_frequencies(plugin_id)),
                                  self._held_channels(plugin))
        except (TypeError, ValueError):
            return []
        return [{"frequency_hz": channel.frequency_hz, "width_hz": channel.width_hz, "rate_hz": channel.rate_hz,
                 "label": channel.label, "cost": channel.cost} for channel in channels]

    def state(self) -> dict[str, Any]:
        """The plugins state message (docs/design/protocol.md)."""
        plugins = []
        for plugin_id in self._catalogue:
            run = self._runs.get(plugin_id)
            why = None if run is None else run.why
            if (run is not None and run.state == "waiting" and self._suspended is not None
                    and self._suspended[0] == plugin_id):
                why = self._suspended[1]
            plugins.append({"id": plugin_id, "state": "off" if run is None else run.state,
                            "why": why, "settings": dict(self._settings[plugin_id]),
                            "lost_s": 0.0 if run is None else round(run.lost_s, 3),
                            "frequency_hz": self._frequency(plugin_id), "input": self._input(plugin_id),
                            "channel": self._channel_state(plugin_id), "channels": self._channels_state(plugin_id),
                            "from_plan": sorted(self._from_plan[plugin_id]), "journal": self._journal_state(plugin_id),
                            "journal_stopped": self._journal_stopped.get(plugin_id),
                            "outputs": self._outputs_state(plugin_id), "refused": self._refused(plugin_id),
                            "image_problem": self._image_problem.get(plugin_id, (None, 0))[0],
                            **({"image_problem_number": self._image_problem[plugin_id][1]}
                               if plugin_id in self._image_problem else {}),
                            "recording": self._recording_state(plugin_id),
                            "channel_iq": self._channel_iq_state(plugin_id),
                            "channel_iq_stopped": self._channel_iq_stopped.get(plugin_id),
                            "hop": self._hop_state(plugin_id), "reservation": self._reservation_state(plugin_id)})
            if run is not None:
                self._lost_sent[plugin_id] = run.lost_s
                self._refused_sent[plugin_id] = self._refused(plugin_id)
        return {"type": "plugins", "plugins": plugins, "holder": None if self.holder is None else self.holder.id}

    def _refused(self, plugin_id: str) -> int:
        """The requests to transmit that a plugin's run made, all refused
        (transmit.py), since it started; 0 while it does not run."""
        if plugin_id not in self._runs:
            return 0
        return transmit.refused(plugin_id, self._radio) - self._refused_before.get(plugin_id, 0)

    def _outputs_state(self, plugin_id: str) -> list[dict[str, Any]]:
        """Each of a plugin's outputs: on or off, its port, whether it
        listens, on which port, with how many clients, or why not; none
        listens once its plugin no longer runs nor waits, as its listener
        closes on the loop right after."""
        run = self._runs.get(plugin_id)
        active = run is not None and run.active and not self._closed
        states = []
        for output in self._catalogue[plugin_id].outputs:
            chosen = self._outputs[plugin_id][output.name]
            _, listener = self._listeners.get((plugin_id, output.name), (None, None)) if active else (None, None)
            states.append({"name": output.name, "on": chosen["on"], "port": chosen["port"],
                           "listening": None if listener is None else listener.port,
                           "clients": 0 if listener is None else listener.clients,
                           "why": None if listener is None else listener.why})
        return states

    def _journal_state(self, plugin_id: str) -> dict[str, Any] | None:
        """The journal saved for a plugin: its first file, once made, its
        start, its size, all its files together, and its files, each
        part's as it is made."""
        journal = self._journals.get(plugin_id)
        if journal is None:
            return None
        size = self._journal_bytes[plugin_id] = journal.bytes
        return {"file": journal.file, "started": round(journal.started), "bytes": size, "files": list(journal.files)}

    def _recording_state(self, plugin_id: str) -> dict[str, Any] | None:
        """The recording that a plugin decodes, if any: its name, its
        length, the share of it read and whether it was read to its end."""
        run = self._runs.get(plugin_id)
        recording = None if run is None else run.recording
        if recording is None:
            return None
        read = self._progress_sent[plugin_id] = recording.read
        return {"name": recording.name, "seconds": round(recording.samples / recording.rate_hz, 1),
                "read": round(read / recording.samples, 4) if recording.samples else 1.0, "ended": run.ended}

    def _channel_iq_state(self, plugin_id: str) -> dict[str, Any] | None:
        """The channel recorded for a plugin: its file, once made, its start and its size."""
        recording = self._channel_iqs.get(plugin_id)
        if recording is None:
            return None
        size = self._channel_iq_bytes[plugin_id] = recording.bytes
        return {"file": recording.file, "started": round(recording.started), "bytes": size}

    def _frequency(self, plugin_id: str) -> float | None:
        """Where a plugin decodes, for its settings: the centre frequency
        of the receiver it reserves, or its channel's; None for the
        others, which decode wherever the receiver or the VFO is, the VFO's
        channel among them, for a plugin that hops, whose state says where,
        and for a channel without a frequency."""
        plugin, settings = self._catalogue[plugin_id], self._used(plugin_id)
        if plugin.input_for(settings) == "vfo":
            return None
        if plugin.channel is not None and plugin.input_for(settings) == "channel":
            # Reserved or not, the channel's: the ISM sensors' receiver is centred on it.
            channel = plugin.channel(settings)
            return None if channel is None else channel.frequency_hz
        if plugin.reserve is not None and plugin.hops is None:
            try:
                return plugin.reserve(settings).centre_hz
            except ValueError:      # its settings give none yet: its start says why
                return None
        return None

    def configure(self, changes: Mapping[str, object], subscription: Any) -> None:
        """Apply an interface's plugin command; raises ValueError, saying
        why, before changing anything."""
        for name in changes:
            if name not in FIELDS:
                raise ValueError(f"unknown plugin field: {str(name)[:40]}")
        if "results" in changes:
            if len(changes) > 1:
                raise ValueError("the results followed are asked alone")
            self._follow(subscription, changes["results"])
            return
        plugin_id = changes.get("id")
        plugin = self._catalogue.get(plugin_id) if isinstance(plugin_id, str) else None
        if plugin is None:
            raise ValueError(f"unknown plugin: {str(changes.get('id'))[:40]}")
        if "image" in changes or "save" in changes or "view" in changes:
            if len(changes) > 2 + ("view" in changes):
                raise ValueError("an image is asked for or saved alone")
            self._image_asked(plugin, changes, subscription)
            return
        if "adjust" in changes:
            if len(changes) > 2:
                raise ValueError("an image is adjusted alone")
            self._adjust(plugin, changes["adjust"])
            return
        run_asked, reserve_asked = changes.get("run"), changes.get("reserve")
        journal_asked, channel_iq_asked = changes.get("journal"), changes.get("channel_iq")
        recording_asked = changes.get("recording")
        if "run" in changes and not isinstance(run_asked, bool):
            raise ValueError("a plugin's run is true or false")
        if "reserve" in changes and not isinstance(reserve_asked, bool):
            raise ValueError("a plugin's reserve is true or false")
        if "journal" in changes and not isinstance(journal_asked, bool):
            raise ValueError("a plugin's journal is saved or not: true or false")
        if "channel_iq" in changes and not isinstance(channel_iq_asked, bool):
            raise ValueError("a plugin's channel is recorded or not: true or false")
        if "recording" in changes:
            if not isinstance(recording_asked, str) or not recording_asked:
                raise ValueError("a recording to decode is named by its file")
            if run_asked is not True or "reserve" in changes:
                raise ValueError("a recording is decoded by a plugin's start, without a receiver")
            if subscription is not None and getattr(subscription, "remote", False):
                raise ValueError("a recording is decoded from this computer alone")
        if not any(name in changes for name in ("settings", "run", "reserve", "journal", "outputs", "channel_iq")):
            raise ValueError("a plugin command names its run, its reserve, its settings, its journal, its channel's "
                             "recording or its outputs")
        outputs = None
        if "outputs" in changes:
            if subscription is not None and getattr(subscription, "remote", False):
                raise ValueError("a plugin's local outputs are changed on this computer alone")
            outputs = _changed_outputs(plugin, self._outputs[plugin.id], changes["outputs"])
        if run_asked is False and reserve_asked is True:
            raise ValueError("a plugin that stops holds no receiver")
        run = self._runs.get(plugin.id)
        will_run = run_asked is not False and (run_asked is True or reserve_asked is True
                                               or (run is not None and run.active))
        opens_journal = journal_asked is True and plugin.id not in self._journals
        if opens_journal:
            if plugin.journal is None or self._open_journal is None:
                raise ValueError(f"{plugin.name} saves no journal")
            if not will_run:
                raise ValueError(f"{plugin.name} does not run: start it to save its journal")
        if recording_asked is not None:
            if run is not None and run.active:
                raise ValueError(f"{plugin.name} runs: stop it to decode a recording")
            if self._open_recording is None:
                raise ValueError(f"{plugin.name} decodes no recording here")
        on_recording = recording_asked is not None or (run is not None and run.active and run.recording is not None)
        opens_channel_iq = channel_iq_asked is True and plugin.id not in self._channel_iqs
        if opens_channel_iq:
            if self._open_channel_iq is None:
                raise ValueError(f"{plugin.name}'s channel is not recorded here")
            if on_recording:
                raise ValueError(f"{plugin.name} decodes a recording: its channel is not recorded")
            if not will_run:
                raise ValueError(f"{plugin.name} does not run: start it to record its channel")
        settings = self._settings[plugin.id]
        from_plan = self._from_plan[plugin.id]
        if "settings" in changes:
            settings = plugin.changed(settings, changes["settings"])
            # Given by the user, no longer the plan's, even at the plan's
            # value; given its default, the plan's again.
            from_plan = set(from_plan)
            for setting in plugin.settings:
                if setting.planned and setting.key in changes["settings"]:
                    if settings[setting.key] == setting.default:
                        from_plan.add(setting.key)
                    else:
                        from_plan.discard(setting.key)
            settings = self._with_plan(plugin.id, settings, from_plan)
        holds = reserve_asked is True or (self.holder is plugin and reserve_asked is not False
                                          and run_asked is not False)
        if holds and plugin.input_setting is not None and plugin.input_for(settings) in ("vfo", "audio") \
                and plugin.own_channels is not None:
            # A receiver reserved for a plugin is tuned for its channel, which it decodes while it holds it: the
            # pagers' Listen goes to "Its channel", as that of a plugin of the VFO's audio (core module docstring).
            if reserve_asked is not True:
                raise ValueError(f"{plugin.name} decodes its channel while it holds the receiver: release it first")
            settings = {**settings, plugin.input_setting: plugin.own_channels}
        channel_iq_where = self._channel_iq_where(plugin, settings) if opens_channel_iq else None
        if self._closed:
            raise ValueError("the receiver is closing")
        # Opened before anything changes, as the radio may refuse them; let
        # go should what follows refuse.
        recording = None
        journal = channel_iq = None
        try:
            if recording_asked is not None:
                assert self._open_recording is not None
                used = self._recording_settings(plugin, settings)
                recording = self._open_recording(recording_asked)
                self._check_covers(plugin, used, recording)
            if opens_journal:
                assert plugin.journal is not None and self._open_journal is not None
                with unreported(plugin.unreported):
                    journal = self._open_journal(plugin.id, plugin.journal, plugin.journal_parts)
            if channel_iq_where is not None:
                assert self._open_channel_iq is not None
                with unreported(plugin.unreported):
                    channel_iq = self._open_channel_iq(plugin.id, *channel_iq_where)
            self._apply(plugin, changes, settings, from_plan, recording)
        except BaseException:
            for opened in (journal, channel_iq):
                if opened is not None:
                    opened.stop()
            if recording is not None and (plugin.id not in self._runs or self._runs[plugin.id].recording
                                          is not recording):
                recording.close()
            raise
        if journal_asked is False:
            self._stop_journal(plugin.id, None)
        elif journal is not None:
            self._journals[plugin.id] = journal
            self._journal_stopped.pop(plugin.id, None)
            self._runs[plugin.id].save(journal)
        if channel_iq_asked is False:
            self._stop_channel_iq(plugin.id, None)
        elif channel_iq is not None:
            self._channel_iqs[plugin.id] = channel_iq
            self._channel_iq_stopped.pop(plugin.id, None)
            self._runs[plugin.id].record_channel(channel_iq)
        if outputs is not None and outputs != self._outputs[plugin.id]:
            self._outputs[plugin.id] = outputs
            self._on_settings()
        self._listen(plugin.id)
        self._on_state()

    @staticmethod
    def _on_own_channels(plugin: Plugin, settings: dict[str, Value]) -> dict[str, Value]:
        """``settings`` as they decode a recording: its channel for a
        plugin whose settings choose the VFO's channel or audio and that
        has one."""
        if (plugin.input_for(settings) not in RECORDING_INPUTS and plugin.input_setting is not None
                and plugin.own_channels is not None):
            return {**settings, plugin.input_setting: plugin.own_channels}
        return settings

    @classmethod
    def _recording_settings(cls, plugin: Plugin, settings: dict[str, Value]) -> dict[str, Value]:
        """The settings that decode a recording (``_on_own_channels``);
        raises ValueError for a plugin that takes neither the receiver nor
        a channel."""
        settings = cls._on_own_channels(plugin, settings)
        taken = plugin.input_for(settings)
        if taken == "audio":
            raise ValueError(f"{plugin.name} decodes the VFO's audio: it decodes no recording")
        if taken not in RECORDING_INPUTS:
            raise ValueError(f"{plugin.name} takes no samples: it decodes no recording")
        return settings

    def _check_covers(self, plugin: Plugin, settings: Mapping[str, Value], recording: RecordingSource) -> None:
        """Raise ValueError, saying why, when no stretch of ``recording``
        holds what ``plugin`` decodes with ``settings``: its channel, one
        of its channels, or its receiver's rates and frequency."""
        rate_hz, centres = recording.rate_hz, recording.frequencies_hz
        if plugin.input_for(settings) == "channels":
            try:
                channels = plugin.channels_for(settings, self._planned_frequencies(plugin.id))
            except (TypeError, ValueError) as error:
                raise ValueError(f"{plugin.name}'s channels: {error}") from None
            if not channels:
                raise ValueError(f"{plugin.name}: {channels_wait(plugin, channels, rate_hz)}")
            needed_hz = min(channel.rate_hz for channel in channels)
            if rate_hz < needed_hz:
                raise ValueError(f"{plugin.name}'s channels need {needed_hz / 1e3:g} kHz of samples: "
                                 f"the recording gives {rate_hz / 1e3:g} kHz")
            if all(channel_waits(channel, centre_hz, rate_hz) is not None
                   for channel in channels for centre_hz in centres):
                raise ValueError(f"the recording holds none of {plugin.name}'s channels")
            return
        if plugin.input_for(settings) == "channel":
            assert plugin.channel is not None
            wanted = plugin.channel(settings)
            if wanted is None:
                raise ValueError(f"{plugin.name}: {no_channel_why(plugin)}")
            if rate_hz < wanted.rate_hz:
                raise ValueError(f"{plugin.name}'s channel needs {wanted.rate_hz / 1e3:g} kHz of samples: "
                                 f"the recording gives {rate_hz / 1e3:g} kHz")
            if all(channel_waits(wanted, centre_hz, rate_hz) is not None for centre_hz in centres):
                raise ValueError(f"the recording does not hold {plugin.name}'s channel, "
                                 f"{mhz_text(wanted.frequency_hz)} MHz")
            return
        low, high = plugin.rates
        if not low <= rate_hz <= high:
            raise ValueError(f"{plugin.name} takes {low / 1e6:g} to {high / 1e6:g} MS/s: "
                             f"the recording comes at {rate_hz / 1e6:g} MS/s")
        if plugin.reserve is None:
            return
        try:
            wanted_hz = plugin.reserve(settings).centre_hz
        except ValueError as error:     # its settings give no frequency yet
            raise ValueError(f"{plugin.name}: {error}") from None
        if all(frequency_waits(wanted_hz, centre_hz, rate_hz) is not None for centre_hz in centres):
            raise ValueError(f"the recording does not hold {mhz_text(wanted_hz)} MHz, where {plugin.name} decodes")

    def _channel_iq_where(self, plugin: Plugin, settings: Mapping[str, Value]) -> tuple[float | None, float]:
        """Where a plugin's channel is recorded: its frequency, None for
        the VFO's, and the rate that the plugin asks of it; raises
        ValueError for a plugin that takes no channel."""
        taken = plugin.input_for(settings)
        if taken == "channel" and plugin.channel is not None:
            wanted = plugin.channel(settings)
            if wanted is None:
                raise ValueError(f"{plugin.name}: {no_channel_why(plugin)}")
            return wanted.frequency_hz, wanted.rate_hz
        if taken == "vfo" and plugin.vfo_channel is not None:
            return None, plugin.vfo_channel(settings).rate_hz
        if taken == "channels":
            raise ValueError(f"{plugin.name} takes several channels: none is recorded alone")
        raise ValueError(f"{plugin.name} takes no channel: it decodes {DESCRIBED_INPUTS.get(taken, taken)}")

    def image_part(self, plugin_id: str, number: int, view: str, offset: int, length: int) -> ImagePart | None:
        """Some of a plugin's image's file (``Results.image_part``), or
        None for one that it does not keep."""
        run = self._runs.get(plugin_id)
        return None if run is None or not run.plugin.images else run.results.image_part(number, view, offset, length)

    def _image_asked(self, plugin: Plugin, changes: Mapping[str, object], subscription: Any) -> None:
        """An interface asks for one of a plugin's images, which it receives
        alone, or has it saved; raises ValueError, saying why."""
        number = changes.get("image", changes.get("save"))
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise ValueError("an image is named by its number, from 1")
        view = changes.get("view")
        if view is not None and ("image" not in changes or not isinstance(view, str)):
            raise ValueError("a view is named by its name, for an image asked for")
        run = self._runs.get(plugin.id)
        image = None if run is None or not plugin.images else run.results.image(number)
        if image is None:
            raise ValueError(f"{plugin.name} no longer keeps that image")
        if "image" in changes:
            # Where its pixels lie, with its first view, or alone for an interface that takes the file over HTTP.
            mesh = image["mesh"] if view in (None, image["view"], FIRST_VIEW, MESH_VIEW) else None
            png = None if view == MESH_VIEW else image_file(image, FIRST_VIEW if view is None else view)
            if png is None and mesh is None:
                raise ValueError(f"that image of {plugin.name} has no such view")
            if subscription is not None:
                subscription.reply({"type": "plugin_image", "id": plugin.id, "number": number,
                                    **({"view": view} if view is not None else {}),
                                    **({"mesh": mesh} if mesh is not None else {}),
                                    **({"data": base64.b64encode(png).decode("ascii")} if png is not None else {})})
            return
        assert run is not None
        self._save(plugin, run, image, subscription)

    def _adjust(self, plugin: Plugin, asked: object) -> None:
        """An interface shifts and straightens one of a plugin's images,
        named by its key, for every interface (``Results.adjust``). Raises
        ValueError, saying why."""
        if plugin.adjust is None:
            raise ValueError(f"{plugin.name}'s images are not adjusted")
        if not isinstance(asked, dict) or set(asked) != {"key", "shift", "slant_ppm"}:
            raise ValueError("an image is adjusted by its key, its shift and its slant_ppm")
        key, shift, slant_ppm = asked["key"], asked["shift"], asked["slant_ppm"]
        if not isinstance(key, str) \
                or isinstance(shift, bool) or not isinstance(shift, int) or abs(shift) > pngfile.MAX_SIDE \
                or isinstance(slant_ppm, bool) or not isinstance(slant_ppm, (int, float)) \
                or not abs(slant_ppm) <= SLANT_MAX_PPM:
            raise ValueError(f"an image is shifted by {pngfile.MAX_SIDE} pixels at most and straightened by "
                             f"{SLANT_MAX_PPM:.0f} parts per million at most")
        run = self._runs.get(plugin.id)
        if run is None or not run.results.adjust(key, shift, float(slant_ppm)):
            raise ValueError(f"{plugin.name} no longer keeps that image")
        self._send_live(plugin.id)
        self._send_results(plugin.id)

    def _save(self, plugin: Plugin, run: PluginRun, image: Mapping[str, Any], subscription: Any = None) -> None:
        """Save a plugin's image into the recordings folder, once, each of
        its views into a file of its own: the radio writes them from a
        worker thread. Raises ValueError, saying why, when it refuses at
        once; a failure later goes to the plugins state, and to
        ``subscription``, which asked, if any."""
        if image["saved"] or (id(run), image["number"]) in self._saving:
            return
        if self._save_image is None or self._closed:
            raise ValueError(f"{plugin.name}'s images are not saved here")
        first = image["png_saved"] or image["png"]       # with its overlay drawn, where the plugin asks
        adjusted = image["adjusted"]
        if adjusted is not None and plugin.adjust is not None:
            first = functools.partial(_adjusted_file, plugin.adjust, first, *adjusted)
        if image["views"]:
            future = asyncio.gather(
                self._save_image(plugin.id, image["started_s"], image["label"], first, image["view"]),
                *(self._save_image(plugin.id, image["started_s"], image["label"], png, name)
                  for name, png in image["views"].items()))
        else:
            future = self._save_image(plugin.id, image["started_s"], image["label"], first)
        key = (id(run), image["number"])
        self._saving.add(key)

        def done(finished: Any) -> None:     # on the event loop
            self._saving.discard(key)
            if finished.cancelled():        # Radiolack ends
                return
            try:
                finished.result()
            except (ValueError, OSError) as error:
                why = str(error) if isinstance(error, ValueError) else (error.strerror or str(error))
                self._image_problem[plugin.id] = (why[:200], image["number"])
                self._warn(plugin.id, "an image of %s was not saved: %s", plugin.id, why)
                if subscription is not None:
                    subscription.reply({"type": "error", "command": "plugin", "message": f"not saved: {why}"})
            else:
                self._image_problem.pop(plugin.id, None)
                run.results.saved(image["number"], adjusted)
                if self._runs.get(plugin.id) is run:
                    self._send_results(plugin.id)
            if not self._closed:
                self._on_state()

        future.add_done_callback(done)

    def _apply(self, plugin: Plugin, changes: Mapping[str, object], settings: dict[str, Value],
               from_plan: set[str], recording: RecordingSource | None = None) -> None:
        """Apply a plugin command's run, reserve and settings, once checked,
        the run on ``recording`` if given; raises ValueError, saying why,
        when the receiver refuses, changing nothing."""
        run_asked, reserve_asked = changes.get("run"), changes.get("reserve")
        if run_asked is True or reserve_asked is True:
            self._check_ended(plugin)       # may refuse: nothing changed yet
        if (self.holder is plugin and plugin.reserves and reserve_asked is not False
                and run_asked is not False):
            # Moves the receiver it holds, or refuses: nothing changed yet.
            self._move_held(plugin, self._settings[plugin.id], settings)
        if reserve_asked is True and self.holder is not plugin:
            if not plugin.reserves:
                raise ValueError(f"{plugin.name} does not take a receiver of its own")
            if self.holder is not None:
                raise ValueError(f"the receiver is reserved for {self.holder.name}")
            self._tune(plugin, settings)        # may refuse: nothing changed yet
            self.holder = plugin
        saved_changed = from_plan != self._from_plan[plugin.id]
        self._from_plan[plugin.id] = from_plan
        if settings != self._settings[plugin.id]:
            used = self._used(plugin.id)
            self._settings[plugin.id] = settings
            run = self._runs.get(plugin.id)
            # An input chosen while it decodes a recording is for its next run: this one's decoder goes on.
            if run is not None and run.active and self._used(plugin.id) != used:
                run.configure(self._used(plugin.id))
            if run is not None:     # one that waits, or stopped by itself, keeps its results
                run.withdraw(self._used(plugin.id))
            saved_changed = True
        if saved_changed:
            self._on_settings()
        if run_asked is False or (reserve_asked is False and self.holder is plugin):
            self._release_from(plugin.id)
        if (run_asked is False or reserve_asked is False) and self.suspended == plugin.id:
            self._suspended = None      # it no longer takes the receiver back
        if run_asked is True or reserve_asked is True:
            self._start(plugin, recording)
        elif run_asked is False:
            self._stop(plugin.id)

    def feed_samples(self, samples: np.ndarray, centre_hz: float, rate_hz: float, rate_scale: float,
                     time_s: float, vfo_hz: float | None = None, lost_s: float = 0.0) -> None:
        """A block of the receiver's samples, as read, for the plugins that
        take the receiver, a channel, channels or the VFO's channel, at
        ``vfo_hz``; ``lost_s``, the seconds missing before it (engine.Source)."""
        for plugin_id, run in self._runs.items():
            if run.active and self._input(plugin_id) in ("receiver", "channel", "channels", "vfo"):
                run.feed(samples, rate_hz, centre_hz, time_s, rate_scale, vfo_hz=vfo_hz, lost_s=lost_s)

    def feed_audio(self, pcm: np.ndarray, rate_hz: float, vfo_hz: float, mode: str, time_s: float,
                   lost_s: float = 0.0) -> None:
        """A block of the VFO's audio, in ``mode``, for the plugins that
        take it; ``lost_s``, the seconds missing before it."""
        for plugin_id, run in self._runs.items():
            if run.active and self._input(plugin_id) == "audio":
                run.feed(pcm, rate_hz, vfo_hz, time_s, mode=mode, lost_s=lost_s)

    def release(self) -> None:
        """Release the receiver, the plugin that held it running on,
        passive."""
        if self.holder is not None:
            self._release_from(self.holder.id)
            self._on_state()

    def stop_journals(self, reason: str) -> None:
        """Stop every journal saved and every channel recorded, for
        ``reason`` (module docstring)."""
        for plugin_id in list(self._journals):
            self._stop_journal(plugin_id, reason)
        for plugin_id in list(self._channel_iqs):
            self._stop_channel_iq(plugin_id, reason)
        self._on_state()

    def journal_event(self, journal: Any, event: str, value: Any) -> None:
        """What the thread of a journal, or of a channel's recording, told,
        on the event loop: its file was made ("opened", its name), or it
        stopped ("stopped", the reason and its detail)."""
        channel = journal.kind == "channel"
        saved = (self._channel_iqs if channel else self._journals).get(journal.plugin_id) is journal
        if event == "opened":
            if channel:
                journal.file = value
            else:       # a journal in parts makes a file per part, the first its file
                journal.file = journal.file or value
                journal.files.append(value)
            if saved:
                self._on_state()
            return
        reason, detail = value
        if saved:                               # by itself
            (self._stop_channel_iq if channel else self._stop_journal)(journal.plugin_id, reason or "disk", detail)
            self._on_state()
        elif reason is not None:                # while closing its file, once stopped
            self._warn(journal.plugin_id, "%s's %s may be incomplete: %s%s", journal.plugin_id,
                       "channel's recording" if channel else "saved journal", JOURNAL_STOPS.get(reason, reason),
                       f" ({detail})" if detail else "")

    def detach(self, subscription: Any) -> None:
        """An interface no longer shows the radio: it follows nothing."""
        self._followers.pop(subscription, None)
        self._watchers.pop(subscription, None)

    def close(self) -> None:
        """Stop every plugin, for good, the receiver released first. Safe to
        repeat."""
        if self.holder is not None:
            self.holder = None
            self._release()
        self._suspended = None
        self._closed = True
        for plugin_id in list(self._journals):
            self._stop_journal(plugin_id, None)
        for plugin_id in list(self._channel_iqs):
            self._stop_channel_iq(plugin_id, None)
        for run in self._runs.values():
            run.stop()
        self._runs.clear()
        self._ending.clear()
        for _, listener in self._listeners.values():
            listener.close()
        self._listeners.clear()
        self._followers.clear()
        self._watchers.clear()
        for timer in (self._timer, self._live_timer):
            if timer is not None:
                timer.cancel()
        self._timer = self._live_timer = None

    # Runs.

    def _check_ended(self, plugin: Plugin) -> None:
        """Before a start: raises ValueError while the thread of a run of
        ``plugin`` that stopped still decodes its latest block, as a
        decoder stuck in it would, so that its threads never pile up."""
        run = self._runs.get(plugin.id)
        ending = self._ending.get(plugin.id)
        if (run is not None and run.active) or ending is None:
            return
        if not ending.join(ENDING_WAIT_S):
            raise ValueError(f"{plugin.name} has not finished decoding its latest block: "
                             "it starts once that block ends")
        self._take_learned(ending)
        del self._ending[plugin.id]

    def _start(self, plugin: Plugin, recording: RecordingSource | None = None) -> None:
        """Start ``plugin``, unless it runs, on its radio's samples or on
        ``recording``, which its run then holds."""
        run = self._runs.get(plugin.id)
        if run is not None and run.active:
            return
        self._loop = asyncio.get_running_loop()
        loop = self._loop

        def changed() -> None:      # in the plugin's thread
            with contextlib.suppress(RuntimeError):     # the event loop closed: nobody to tell
                loop.call_soon_threadsafe(self._run_changed, plugin.id)

        def plan() -> Sequence[tuple[int, str]]:       # in the plugin's thread
            return self._planned_frequencies(plugin.id)

        if recording is None:
            self._runs[plugin.id] = PluginRun(plugin, self._settings[plugin.id], changed, context=self._context,
                                              keys=self._keys, shift=self._shift, plan=plan,
                                              held=lambda: self._held_channels(plugin))
        else:
            # The sky as it stands, which places a Meteor-M pass recorded before, but not the Doppler of the
            # radio's Follow, which the recording followed or not as it was made.
            self._runs[plugin.id] = PluginRun(plugin, self._on_own_channels(plugin, self._settings[plugin.id]), changed,
                                              context=self._context, keys=self._keys, recording=recording, plan=plan)
            self._progress_sent[plugin.id] = 0
        self._lost_sent[plugin.id] = 0.0
        self._refused_before[plugin.id] = transmit.refused(plugin.id, self._radio)
        self._refused_sent[plugin.id] = 0
        self._images_checked[plugin.id] = 0
        self._image_problem.pop(plugin.id, None)
        self._listen(plugin.id)
        if self._timer is None:
            self._timer = loop.call_later(RESULTS_INTERVAL_S, self._tick)
        if plugin.images and self._live_timer is None:
            self._live_timer = loop.call_later(LIVE_INTERVAL_S, self._live_tick)

    def _stop(self, plugin_id: str) -> None:
        self._stop_journal(plugin_id, None)
        self._stop_channel_iq(plugin_id, None)
        run = self._runs.pop(plugin_id, None)
        if run is None:
            return
        if plugin_id == self._by_pass:
            self._by_pass = None
        run.stop()
        self._ending[plugin_id] = run
        self._listen(plugin_id)
        for subscription, followed in self._followers.items():
            if plugin_id in followed:
                followed[plugin_id] = (None, 0, 0)
                subscription.reply({"type": "plugin_results", "id": plugin_id, "reset": True,
                                    "entities": [], "messages": [],
                                    **({"images": []} if self._catalogue[plugin_id].images else {})})
        for subscription, watched in self._watchers.items():
            if plugin_id in watched:
                watched[plugin_id] = (None, 0, None, 0)
                subscription.reply({"type": "plugin_live", "id": plugin_id, "fields": {}, "image": None})

    def _warn(self, plugin_id: str, message: str, *values: object) -> None:
        """Log what goes wrong with a plugin, out of the problem reports for
        one that works at the satellites' passes (``Plugin.unreported``)."""
        with unreported(self._catalogue[plugin_id].unreported):
            log.warning(message, *values, stacklevel=2)

    def _take_learned(self, run: PluginRun) -> None:
        """Have the keys that a run completed kept."""
        while run.learned:      # the decoder's thread appending meanwhile
            self._learned(run.learned.popleft())

    def _run_changed(self, plugin_id: str) -> None:
        """A run's state changed, in its thread: the interfaces learn it, and
        one stopped by an error sends its latest results. One that a client
        stopped gives the keys that its latest block completed, no more."""
        if self._closed:
            return
        if plugin_id in self._ending:
            self._take_learned(self._ending[plugin_id])
        run = self._runs.get(plugin_id)
        if run is None:
            return
        self._take_learned(run)
        if not run.active:
            self._release_from(plugin_id)       # a plugin stopped by an error holds nothing
            # Its recording read to its end, its journal is whole.
            self._stop_journal(plugin_id, None if run.ended else "plugin")
            self._stop_channel_iq(plugin_id, "plugin")
            self._listen(plugin_id)
            self._send_results(plugin_id)
        else:
            if run.journal_behind:
                self._stop_journal(plugin_id, "disk", "the disk did not keep up")
            while run.record_asked:     # each in its order, the decoder's thread appending meanwhile
                self._record_asked(plugin_id, run, run.record_asked.popleft())
            if run.channel_iq_stopped is not None and plugin_id in self._channel_iqs:
                why = run.channel_iq_stopped
                self._stop_channel_iq(plugin_id, why, "the disk did not keep up" if why == "disk" else "")
        self._on_state()

    def _record_asked(self, plugin_id: str, run: PluginRun, asked: bool) -> None:
        """A decoder's ``Output.record``: its channel's recording started,
        as an interface's Save I/Q, its checks included, unless one runs,
        or stopped; a refusal said by the plugins state and the output."""
        if not asked:
            self._stop_channel_iq(plugin_id, None)
        elif plugin_id not in self._channel_iqs and run.recording is None:
            try:
                self.configure({"id": plugin_id, "channel_iq": True}, None)
            except ValueError as error:
                self._channel_iq_stopped[plugin_id] = {"reason": "refused", "detail": str(error)[:200]}
                self._warn(plugin_id, "%s's channel was not recorded: %s", plugin_id, error)

    def _stop_journal(self, plugin_id: str, reason: str | None, detail: str = "") -> None:
        """Stop the journal saved for a plugin, if any, for ``reason``, or
        None when an interface asked or its plugin stopped: its thread writes
        what came, then closes its file. The output tells of a stop by
        itself, as no interface may be open to show it, naming the plugin
        and never the file, which a problem report would repeat."""
        journal = self._journals.pop(plugin_id, None)
        if journal is None:
            return
        self._journal_bytes.pop(plugin_id, None)
        run = self._runs.get(plugin_id)
        if run is not None:
            run.save(None)
        journal.stop()
        if reason is not None:
            self._journal_stopped[plugin_id] = {"reason": reason, "detail": detail}
            self._warn(plugin_id, "%s's saved journal stopped: %s%s", plugin_id, JOURNAL_STOPS.get(reason, reason),
                       f" ({detail})" if detail else "")

    def _stop_channel_iq(self, plugin_id: str, reason: str | None, detail: str = "") -> None:
        """Stop the recording of a plugin's channel, if any, for ``reason``,
        or None when an interface asked or its plugin stopped, as a journal
        stops (``_stop_journal``)."""
        recording = self._channel_iqs.pop(plugin_id, None)
        if recording is None:
            return
        self._channel_iq_bytes.pop(plugin_id, None)
        run = self._runs.get(plugin_id)
        if run is not None:
            run.record_channel(None)
        recording.stop()
        if reason is not None:
            self._channel_iq_stopped[plugin_id] = {"reason": reason, "detail": detail}
            self._warn(plugin_id, "%s's channel's recording stopped: %s%s", plugin_id,
                       JOURNAL_STOPS.get(reason, reason), f" ({detail})" if detail else "")

    def _listen(self, plugin_id: str) -> None:
        """Bring a plugin's listeners in line with its outputs and its run:
        each output that is on listens while the plugin runs or waits, on
        the port chosen, and a UDP output sends to it likewise; the run hands
        its frames to those that listen or send."""
        run = self._runs.get(plugin_id)
        active = run is not None and run.active and not self._closed
        sinks: dict[str, OutputListener | DatagramSender] = {}
        for output in self._catalogue[plugin_id].outputs:
            key = (plugin_id, output.name)
            chosen = self._outputs[plugin_id][output.name]
            port, listener = self._listeners.get(key, (None, None))
            if listener is not None and not (active and chosen["on"] and port == chosen["port"]):
                listener.close()
                del self._listeners[key]
                listener = None
            if listener is None and active and chosen["on"]:
                assert self._loop is not None       # set when the run started
                kind = DatagramSender if output.kind == UDP else OutputListener
                listener = kind(self._catalogue[plugin_id].name, output, chosen["port"], self._loop,
                                self._on_state, radio=self._radio)
                self._listeners[key] = (chosen["port"], listener)
            if listener is not None and listener.listening:
                sinks[output.name] = listener
        if run is not None and self._loop is not None:
            loop = self._loop

            def deliver(sink: Any, data: bytes) -> None:    # in the plugin's thread
                with contextlib.suppress(RuntimeError):     # the event loop closed: nobody to serve
                    loop.call_soon_threadsafe(sink.put, data)

            run.publish(sinks, deliver)

    def _release_from(self, plugin_id: str) -> None:
        """Release the receiver if ``plugin_id`` holds it."""
        if self.holder is not None and self.holder.id == plugin_id:
            self.holder = None
            self._release()

    def _tick(self) -> None:
        """Once a second while plugins run: entities without news leave,
        the followers receive what changed, and the interfaces the losses,
        the requests to transmit refused and the journals' sizes."""
        self._timer = None
        if self._closed or not self._runs:
            return
        assert self._loop is not None
        # The next tick first: whatever fails below, the results keep going.
        self._timer = self._loop.call_later(RESULTS_INTERVAL_S, self._tick)
        now_s = time.time()
        # The losses, and the journals as they grow, every second.
        changed = any(journal.bytes != self._journal_bytes.get(plugin_id)
                      for plugin_id, journal in self._journals.items())
        changed = changed or any(recording.bytes != self._channel_iq_bytes.get(plugin_id)
                                 for plugin_id, recording in self._channel_iqs.items())
        changed = self._hop(now_s) or changed
        for plugin_id, run in list(self._runs.items()):
            if run.active:      # one stopped by an error, or at its recording's end, keeps its entities
                run.results.expire(run.now_s(now_s))
            if run.recording is not None and run.recording.read != self._progress_sent.get(plugin_id):
                changed = True
            self._save_every_image(plugin_id, run)
            self._send_results(plugin_id)
            changed = (changed or run.lost_s != self._lost_sent.get(plugin_id)
                       or self._refused(plugin_id) != self._refused_sent.get(plugin_id))
        changed = self._rest() or changed       # after its images were looked at, those to save among them
        if changed:
            self._on_state()

    def _save_every_image(self, plugin_id: str, run: PluginRun) -> None:
        """Save the images that ended since the latest look, while the
        plugin's Save every image is on."""
        plugin = self._catalogue[plugin_id]
        if not plugin.images or not (run.active or run.ended):
            return
        latest = run.results.latest_image()
        checked = self._images_checked.get(plugin_id, 0)
        self._images_checked[plugin_id] = latest
        if plugin.save_images is None or not self._settings[plugin_id].get(plugin.save_images) or latest == checked:
            return
        for number in range(checked + 1, latest + 1):
            image = run.results.image(number)
            if image is None:
                continue
            try:
                self._save(plugin, run, image)
            except ValueError as error:
                why = str(error)[:200]
                if self._image_problem.get(plugin_id, (None, 0))[0] != why:
                    self._warn(plugin_id, "an image of %s was not saved: %s", plugin_id, error)
                self._image_problem[plugin_id] = (why, number)
                self._on_state()

    def _live_tick(self) -> None:
        """A few times a second while a plugin that gives images runs: the
        interfaces that follow it receive what it shows, when it changed."""
        self._live_timer = None
        if self._closed or not any(self._catalogue[plugin_id].images for plugin_id in self._runs):
            return
        assert self._loop is not None
        self._live_timer = self._loop.call_later(LIVE_INTERVAL_S, self._live_tick)
        for plugin_id in self._runs:
            if self._catalogue[plugin_id].images:
                self._send_live(plugin_id)

    def _send_live(self, plugin_id: str, only: Any = None) -> None:
        """Send what a plugin shows to its followers, or to ``only``, where
        it changed since they last heard, with the rows of the image being
        received that each lacks, or the first of them, the others going at
        the next calls (``Results.live``)."""
        run = self._runs.get(plugin_id)
        if run is None:
            return
        version = run.results.live_version
        for subscription, watched in self._watchers.items():
            if (only is not None and subscription is not only) or plugin_id not in watched:
                continue
            heard, heard_version, key, rows = watched[plugin_id]
            if heard is run and heard_version == version and rows >= run.results.live_rows:
                continue
            fields, image, pixels = run.results.live(key if heard is run else None, rows)
            if image is not None:
                image["pixels"] = base64.b64encode(pixels).decode("ascii")
            watched[plugin_id] = (run, version, None if image is None else image["key"],
                                  0 if image is None else image["rows"])
            subscription.reply({"type": "plugin_live", "id": plugin_id, "fields": fields, "image": image})

    # Results.

    def _follow(self, subscription: Any, value: object) -> None:
        if not isinstance(value, list) or not all(isinstance(plugin_id, str) for plugin_id in value):
            raise ValueError("the results followed are a list of plugins' ids")
        for plugin_id in value:
            if plugin_id not in self._catalogue:
                raise ValueError(f"unknown plugin: {plugin_id[:40]}")
        if subscription is None:
            return      # the interface went away meanwhile: nobody to send them to
        before = self._followers.get(subscription, {})
        followed = {plugin_id: before.get(plugin_id, (None, 0, 0)) for plugin_id in value}
        if followed:
            self._followers[subscription] = followed
        else:
            self._followers.pop(subscription, None)
        watched_before = self._watchers.get(subscription, {})
        watched = {plugin_id: watched_before.get(plugin_id, (None, 0, None, 0)) for plugin_id in value
                   if self._catalogue[plugin_id].images}
        if watched:
            self._watchers[subscription] = watched
        else:
            self._watchers.pop(subscription, None)
        for plugin_id in value:
            if plugin_id not in before:
                self._send_results(plugin_id, subscription)
                if plugin_id in watched:
                    self._send_live(plugin_id, subscription)

    def _send_results(self, plugin_id: str, only: Any = None) -> None:
        """Send a plugin's results to its followers, or to ``only``, where
        they changed since they last heard: all of them after another
        run, or once its settings took some out."""
        run = self._runs.get(plugin_id)
        if run is None:
            return
        version = run.results.version
        for subscription, followed in self._followers.items():
            if (only is not None and subscription is not only) or plugin_id not in followed:
                continue
            heard, sequence, heard_version = followed[plugin_id]
            reset = heard is not run or heard_version < run.results.withdrawn
            if not reset and heard_version == version:
                continue
            entities, messages, latest = run.results.since(0 if reset else sequence)
            followed[plugin_id] = (run, latest, version)
            images = {"images": run.results.images()} if run.plugin.images else {}
            count = run.results.dropped
            dropped = {} if count is None else {"dropped": {"count": count[0], "of": count[1]}}
            subscription.reply({"type": "plugin_results", "id": plugin_id, "reset": reset,
                                "entities": entities, "messages": messages, **images, **dropped})


def _adjusted_file(adjust: Callable[[np.ndarray, int, float], np.ndarray], png: bytes, shift: int,
                   slant_ppm: float) -> bytes:
    """An image's PNG file adjusted by hand, for a worker thread."""
    return pngfile.encode(adjust(pngfile.decode(png), shift, slant_ppm))


def _restored_outputs(plugin: Plugin, saved: object) -> dict[str, dict[str, Any]]:
    """A plugin's outputs as saved, each off on its own port where nothing
    valid was saved."""
    outputs = {output.name: {"on": False, "port": output.port} for output in plugin.outputs}
    saved_outputs = saved.get(OUTPUTS_KEY) if isinstance(saved, dict) else None
    if not isinstance(saved_outputs, dict):
        return outputs
    for name, values in saved_outputs.items():
        if name not in outputs:
            continue
        try:
            outputs[name] = _checked_output(values, outputs[name])
        except ValueError:
            log.warning("the saved output %s of %s is not used", name, plugin.name)
    return outputs


def _changed_outputs(plugin: Plugin, current: Mapping[str, dict[str, Any]],
                     changes: object) -> dict[str, dict[str, Any]]:
    """A plugin's outputs with ``changes`` applied, each checked; raises
    ValueError, saying why, for any that is not valid."""
    if not isinstance(changes, dict):
        raise ValueError("a plugin's outputs are an object, by the output's name")
    outputs = {name: dict(values) for name, values in current.items()}
    for name, values in changes.items():
        if name not in outputs:
            raise ValueError(f"{plugin.name} has no output {str(name)[:40]}")
        outputs[name] = _checked_output(values, outputs[name])
    return outputs


def _checked_output(values: object, current: Mapping[str, Any]) -> dict[str, Any]:
    """An output's ``on`` and ``port`` with ``values`` applied: on is true
    or false, the port from 0, any free port, to 65535."""
    if not isinstance(values, dict):
        raise ValueError("an output's settings are an object: on and port")
    for name in values:
        if name not in OUTPUT_FIELDS:
            raise ValueError(f"unknown output field: {str(name)[:40]}")
    result = dict(current)
    if "on" in values:
        if not isinstance(values["on"], bool):
            raise ValueError("an output is on or off: true or false")
        result["on"] = values["on"]
    if "port" in values:
        port = values["port"]
        if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= 65535:
            raise ValueError("an output's port is a whole number from 1 to 65535, or 0 for any free port")
        result["port"] = port
    return result
