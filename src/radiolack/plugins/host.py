"""A radio's plugins (docs/design/plugins.md, Where a plugin runs, and
Protocol): which run, their settings, saved with the radio, the
interfaces' commands, and the results sent to the interfaces that follow
them.

The radio hands every block it reads to the plugins that take the
receiver or a channel, and the VFO's audio to those that take the audio;
it computes that audio while one of them runs, as it does for an
interface that listens. While a plugin runs or waits, the radio keeps
reading without any interface. Any interface, remote devices included,
starts and stops a plugin and changes its settings; a plugin that runs
already starts again only once stopped by an error. Each interface
follows the results of the plugins it names, and of those alone: it
receives all of them at once, then, at most once a second and only when
they changed, every entity and the messages that came since. A plugin
that the user stops takes its results away; one stopped by an error keeps
them until it starts again.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Callable, Mapping
from typing import Any

import numpy as np

from .core import Plugin, PluginRun, Value

RESULTS_INTERVAL_S = 1.0        # an interface receives a plugin's results at most this often
FIELDS = ("id", "run", "settings", "results")


class PluginHost:
    """The plugins of one radio (module docstring). ``catalogue`` holds the
    engine's plugins by id, ``saved`` their settings as the radio saved
    them. ``on_state`` is called when the plugins state changes, and
    ``on_settings`` when a setting does, which the radio saves; both on the
    event loop."""

    def __init__(self, catalogue: Mapping[str, Plugin], saved: object, *, on_state: Callable[[], None],
                 on_settings: Callable[[], None]) -> None:
        self._catalogue = dict(catalogue)
        saved_plugins = saved if isinstance(saved, dict) else {}
        self._settings = {plugin_id: plugin.restored(saved_plugins.get(plugin_id))
                          for plugin_id, plugin in self._catalogue.items()}
        self._on_state = on_state
        self._on_settings = on_settings
        self._runs: dict[str, PluginRun] = {}
        # Each interface that follows results: by plugin, the run it heard
        # of last, its latest message's sequence and its results' version.
        self._followers: dict[Any, dict[str, tuple[PluginRun | None, int, int]]] = {}
        self._lost_sent: dict[str, float] = {}      # each run's losses as the latest state told them
        self._loop: asyncio.AbstractEventLoop | None = None
        self._timer: asyncio.TimerHandle | None = None
        self._closed = False

    @property
    def running(self) -> bool:
        """Whether a plugin runs or waits, which keeps the radio reading."""
        return any(run.active for run in self._runs.values())

    @property
    def wants_audio(self) -> bool:
        """Whether a plugin that takes the VFO's audio runs or waits."""
        return any(run.active and run.plugin.input == "audio" for run in self._runs.values())

    def settings(self) -> dict[str, dict[str, Value]]:
        """Each plugin's settings, as the radio saves them."""
        return {plugin_id: dict(values) for plugin_id, values in self._settings.items()}

    def state(self) -> dict[str, Any]:
        """The plugins state message (docs/design/protocol.md)."""
        plugins = []
        for plugin_id in self._catalogue:
            run = self._runs.get(plugin_id)
            plugins.append({"id": plugin_id, "state": "off" if run is None else run.state,
                            "why": None if run is None else run.why, "settings": dict(self._settings[plugin_id]),
                            "lost_s": 0.0 if run is None else round(run.lost_s, 3)})
            if run is not None:
                self._lost_sent[plugin_id] = run.lost_s
        return {"type": "plugins", "plugins": plugins}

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
        run_asked = changes.get("run")
        if "run" in changes and not isinstance(run_asked, bool):
            raise ValueError("a plugin's run is true or false")
        if "settings" not in changes and "run" not in changes:
            raise ValueError("a plugin command names its run or its settings")
        settings = self._settings[plugin.id]
        if "settings" in changes:
            settings = plugin.changed(settings, changes["settings"])
        if self._closed:
            raise ValueError("the receiver is closing")
        if settings != self._settings[plugin.id]:
            self._settings[plugin.id] = settings
            run = self._runs.get(plugin.id)
            if run is not None and run.active:
                run.configure(settings)
            self._on_settings()
        if run_asked is True:
            self._start(plugin)
        elif run_asked is False:
            self._stop(plugin.id)
        self._on_state()

    def feed_samples(self, samples: np.ndarray, centre_hz: float, rate_hz: float, rate_scale: float,
                     time_s: float) -> None:
        """A block of the receiver's samples, as read, for the plugins that
        take the receiver or a channel."""
        for run in self._runs.values():
            if run.active and run.plugin.input != "audio":
                run.feed(samples, rate_hz, centre_hz, time_s, rate_scale)

    def feed_audio(self, pcm: np.ndarray, rate_hz: float, vfo_hz: float, time_s: float) -> None:
        """A block of the VFO's audio, for the plugins that take it."""
        for run in self._runs.values():
            if run.active and run.plugin.input == "audio":
                run.feed(pcm, rate_hz, vfo_hz, time_s)

    def detach(self, subscription: Any) -> None:
        """An interface no longer shows the radio: it follows nothing."""
        self._followers.pop(subscription, None)

    def close(self) -> None:
        """Stop every plugin, for good. Safe to repeat."""
        self._closed = True
        for run in self._runs.values():
            run.stop()
        self._runs.clear()
        self._followers.clear()
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    # Runs.

    def _start(self, plugin: Plugin) -> None:
        run = self._runs.get(plugin.id)
        if run is not None and run.active:
            return
        self._loop = asyncio.get_running_loop()
        loop = self._loop

        def changed() -> None:      # in the plugin's thread
            with contextlib.suppress(RuntimeError):     # the event loop closed: nobody to tell
                loop.call_soon_threadsafe(self._run_changed, plugin.id)

        self._runs[plugin.id] = PluginRun(plugin, self._settings[plugin.id], changed)
        self._lost_sent[plugin.id] = 0.0
        if self._timer is None:
            self._timer = loop.call_later(RESULTS_INTERVAL_S, self._tick)

    def _stop(self, plugin_id: str) -> None:
        run = self._runs.pop(plugin_id, None)
        if run is None:
            return
        run.stop()
        for subscription, followed in self._followers.items():
            if plugin_id in followed:
                followed[plugin_id] = (None, 0, 0)
                subscription.reply({"type": "plugin_results", "id": plugin_id, "reset": True,
                                    "entities": [], "messages": []})

    def _run_changed(self, plugin_id: str) -> None:
        """A run's state changed, in its thread: the interfaces learn it, and
        one stopped by an error sends its latest results."""
        run = self._runs.get(plugin_id)
        if run is None or self._closed:
            return
        if not run.active:
            self._send_results(plugin_id)
        self._on_state()

    def _tick(self) -> None:
        """Once a second while plugins run: entities without news leave,
        the followers receive what changed, and the interfaces the losses."""
        self._timer = None
        if self._closed or not self._runs:
            return
        assert self._loop is not None
        # The next tick first: whatever fails below, the results keep going.
        self._timer = self._loop.call_later(RESULTS_INTERVAL_S, self._tick)
        now_s = time.time()
        lost = False
        for plugin_id, run in self._runs.items():
            run.results.expire(now_s)
            self._send_results(plugin_id)
            lost = lost or run.lost_s != self._lost_sent.get(plugin_id)
        if lost:
            self._on_state()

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
        for plugin_id in value:
            if plugin_id not in before:
                self._send_results(plugin_id, subscription)

    def _send_results(self, plugin_id: str, only: Any = None) -> None:
        """Send a plugin's results to its followers, or to ``only``, where
        they changed since they last heard: all of them after another
        run."""
        run = self._runs.get(plugin_id)
        if run is None:
            return
        version = run.results.version
        for subscription, followed in self._followers.items():
            if (only is not None and subscription is not only) or plugin_id not in followed:
                continue
            heard, sequence, heard_version = followed[plugin_id]
            reset = heard is not run
            if not reset and heard_version == version:
                continue
            entities, messages, latest = run.results.since(0 if reset else sequence)
            followed[plugin_id] = (run, latest, version)
            subscription.reply({"type": "plugin_results", "id": plugin_id, "reset": reset,
                                "entities": entities, "messages": messages})
