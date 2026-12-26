"""Local web server: the Radiolack interface and its data stream.

The server listens on the loopback interface only and runs its own asyncio
event loop in a background thread, so that the main thread stays free for the
desktop window toolkit, which must own it. The engine runs in that loop and
streams its frames, its audio, its source state, its demodulation settings,
its bookmarks, the signals it finds and what its update check found to each
interface over a WebSocket (``/stream``; see docs/design/protocol.md), which
also carries the interfaces' changes, their preferences, their requests for
audio, for the fine spectrum, for an update check, for the observations,
for the list of the recordings, for the measure of a carrier, for the
automatic calibration, for the SoapySDR devices, for the RTL-SDR
receivers plugged in and for the radio each shows, which they may add and
remove. It serves the recordings that
the engine lists, and the I/Q recordings' metadata, to download
(``/recordings/NAME``).

The server reads the interface's files once, when it is made, and serves
them from memory: a running Radiolack keeps serving the interface it started
with after a newer package replaced the files, so that a page and its engine
always come from the same version.

Remote access (remote.py), once this computer's interface or the command
line turns it on, adds a second web application to the same loop, with a
runner of its own: it serves the interface and the stream over HTTPS on
this computer's private addresses, which it follows while on, to devices
that entered the access code, and turning it off stops it without stopping
the first. Remote devices may not change remote access, the update check,
the rtl_tcp server's address or the recordings folder, nor search for
SoapySDR devices or open one by its device arguments, a radio's
included, nor choose the maps' backgrounds, nor import the satellites' orbital
elements or fetch them from CelesTrak, and the preferences they give
are their own.

Both applications serve the maps' tiles (``/tiles/KEY/Z/X/Y``) of the
backgrounds that the maps show, which a fetcher (tiles.py) takes from its tile server
through its cache, so that no interface reaches the tile server itself, or
reads from the tile file.

Both serve the plugins' images too (``/plugin-images/RADIO/PLUGIN/NUMBER/VIEW``),
PNG files of up to tens of megabytes that would hold up a stream's sound:
each on a connection of its own, part by part from the plugin's results,
few at once, and to a device little ahead of what it acknowledged.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import inspect
import json
import logging
import os
import re
import socket
import struct
import sys
import threading
import time
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from aiohttp import WSCloseCode, WSMsgType, web

from . import __version__, transmit, voice
from .bandplan import plan_choices
from .engine import (LOCAL_DEVICE_FIELDS, LOCAL_RECORDING_SETTINGS, Engine, Source, SourceOpener,
                     Subscription, UpdateChecker)
from .remote import (SESSION_COOKIE, SESSION_MAX_AGE_S, Device, RemoteAccess, device_label, host_name,
                     is_private, issue_server_certificate, remote_urls, server_context)
from .radio import LOCAL_SETTINGS
from .recordings import open_recording
from .scanners import SCANNERS
from .store import Store
from .synthetic import SyntheticBand
from .tiles import KEY_LENGTH, MAX_ZOOM, TileFetcher, TileUnavailable

try:
    import fcntl
    import termios
except ImportError:     # Windows
    fcntl = termios = None      # type: ignore[assignment]

LOOPBACK_HOST = "127.0.0.1"
PROTOCOL_VERSION = 9
WEB_DIR = Path(__file__).with_name("web")
CLOSE_NOT_PAIRED = 4001     # closes a remote stream whose device is not paired, or no longer
CLOSE_REMOTE_OFF = 4002     # closes the remote streams when remote access turns off
CLOSE_MOVING = 1012         # (Service Restart) closes them when remote access moves to new addresses
ADDRESS_CHECK_S = 10.0      # how often remote access, while on, looks at this computer's addresses

_START_TIMEOUT_S = 10.0
_STOP_TIMEOUT_S = 10.0
_REMOTE_START_TIMEOUT_S = 30.0  # the first turn-on also makes the local authority
_CLOSE_TIMEOUT_S = 2.0          # wait for a client to acknowledge a closed stream
_CLIENT_MESSAGE_LIMIT = 64 * 1024
_MAX_CHANGE_ID = 2 ** 53 - 1         # the largest whole number JavaScript counts exactly
_COMMANDS = ("source", "demod", "audio", "fine", "bookmark", "band_plan", "scanner", "observations", "scans",
             "preferences", "recording", "recordings", "update", "remote", "report", "carrier", "calibration",
             "devices", "rtl_devices", "radio", "plugin", "antenna_position", "map_tiles", "satellite",
             "satellite_elements", "follow", "transmit", "drm", "ptt", "voice", "entity_names", "schedule",
             "lora_keys")
_LOCAL_COMMANDS = ("update", "remote", "report", "antenna_position", "map_tiles",
                   "satellite_elements", "transmit", "lora_keys")    # refused to remote devices
# The fields of other commands refused to remote devices.
_LOCAL_FIELDS = {"source": LOCAL_SETTINGS, "recording": LOCAL_RECORDING_SETTINGS, "devices": LOCAL_DEVICE_FIELDS}
RECORDING_KINDS = ("audio", "iq")  # what the engine records, as the hello tells
# What the engine measures when an interface asks, as the hello tells.
MEASURES = ("carrier", "driver_pll", "calibration")
SPECTRA = ("fine",)     # the spectra the engine sends besides the spectrum frames when asked, as the hello tells
_DOWNLOAD_CHUNK = 256 * 1024    # a recording goes out in parts this large
_DOWNLOAD_TYPES = {".wav": "audio/wav", ".txt": "text/plain; charset=utf-8", ".jsonl": "text/plain; charset=utf-8",
                   ".nmea": "text/plain; charset=utf-8", ".png": "image/png"}     # SigMF's files: bytes
_IMAGE_PART = 32 * 1024         # a plugin's image goes out in parts this large, each asked from its radio in turn
_IMAGE_REMOTE_PART = 8 * 1024   # to a device, whose sound goes out between them
_IMAGE_QUEUE_S = 0.02           # how long what is on its way to a device waits in its link's queue: its player holds 0.15 s
_IMAGE_AHEAD_LEAST = 8 * 1024   # bytes on their way at least
_IMAGE_AHEAD_MOST = 1024 * 1024
_TCP_MIN_RTT = 148              # where Linux's tcp_info holds the shortest round trip, tcpi_min_rtt
_ROUND_TRIP_MOST_S = 1.0        # a longer one, or 2^32 - 1 before any, counts as this
_IMAGE_MEASURE_S = 0.1          # what the link carries is measured over this long at least
_IMAGE_LOOK_S = 0.004           # and what it acknowledged looked at this often
_IMAGE_STALL_S = 20.0           # a part that a client does not take within this long ends its download
_IMAGES_AT_ONCE = 6             # the images going out at once, to a listener's clients in all
_IMAGES_PER_CLIENT = 2          # and to one device, or to this computer
_IMAGES_WAITING = 8             # those that a device may have waiting for their turn: a gallery asks a few at a time
_REMOTE_HEARTBEAT_S = 20.0      # a device that stops answering pings loses its stream
VOICE_AUDIO_KIND = 4            # a binary message of the voice's audio, from an interface
_UNSENT_LIMIT = 16 * 1024       # bytes a device's stream keeps unsent, in its socket and in its transport
_REMOTE_KEEPALIVE_S = 15.0      # an idle HTTPS connection closes after this long
_REMOTE_BODY_LIMIT = 4 * 1024   # a pairing request's body
_WRONG_CODE_DELAY_S = 1.0       # a wrong code is answered this late, and codes are checked one at a time
# What a device loads before pairing: the pairing page's code, its styles and its icons.
_PAIRING_FILES = frozenset({"pair.js", "pair.css", "style.css", "favicon.svg", "apple-touch-icon.png"})
# How long stopping remote access waits for its requests: aiohttp 3.9 moved
# that setting from the sites, where it now warns, to the runner, while
# aiohttp 3.8 (Debian 12) takes it on the sites only.
_REMOTE_SHUTDOWN = {"shutdown_timeout": _CLOSE_TIMEOUT_S}
_SHUTDOWN_ON_RUNNER = "shutdown_timeout" in inspect.signature(web.BaseRunner.__init__).parameters
_CLOSE_REASONS = {CLOSE_NOT_PAIRED: b"This device is not paired.", CLOSE_REMOTE_OFF: b"Remote access is off.",
                  CLOSE_MOVING: b"Remote access moves to this computer's new addresses."}
_BLOCKED = "Too many wrong codes: make a new code in Radiolack's settings on the computer."

log = logging.getLogger(__name__)

# The page loads its scripts and styles from files served next to it, never
# inline. It may only talk to this server, and other pages may not frame it.
# Its images come from this server, or from the object URLs that its own
# scripts make of a DRM slideshow's image received through the stream: no
# other page and no data: URL may name one.
CONTENT_SECURITY_POLICY = "; ".join((
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' blob:",
    "connect-src 'self'",
    "base-uri 'none'",
    "form-action 'none'",
    "frame-ancestors 'none'",
))

# Interface files served next to the page: flat lower-case names only, so a
# request can never reach a file outside WEB_DIR. Each type, with the
# charset of the text ones; .bin, the map's coastlines and borders.
_FILE_TYPES = {
    ".css": ("text/css", "utf-8"),
    ".js": ("text/javascript", "utf-8"),
    ".json": ("application/json", "utf-8"),
    ".svg": ("image/svg+xml", "utf-8"),
    ".png": ("image/png", None),
    ".bin": ("application/octet-stream", None),
}
_FILE_NAME = r"[a-z0-9][a-z0-9_-]*\.(?:css|js|json|svg|png|bin)"
_FILE_ROUTE = rf"/{{name:{_FILE_NAME}}}"
# A recording to download: the engine checks the name.
_RECORDING_ROUTE = r"/recordings/{name:[A-Za-z0-9._-]+}"
# A map tile of the background in use, by its key, zoom, column and row.
_TILE_ROUTE = rf"/tiles/{{key:[0-9a-f]{{{KEY_LENGTH}}}}}/{{z:[0-9]{{1,2}}}}/{{x:[0-9]{{1,7}}}}/{{y:[0-9]{{1,7}}}}"
# A plugin's image's PNG file: its radio, its plugin, its number and one of its views, never a path.
_IMAGE_ROUTE = (r"/plugin-images/{radio:[1-9][0-9]{0,8}}/{plugin:[a-z][a-z0-9_]{0,39}}/{number:[1-9][0-9]{0,8}}"
                r"/{view:[a-z][a-z0-9]{0,15}}")
_PAGES = ("index.html", "pair.html")


class InterfaceUnreadable(Exception):
    """The interface's files cannot be read: the message says which, to the user."""


class InterfaceFiles:
    """The interface's pages and the files served next to them, read from
    ``folder`` once and served from memory. Raises InterfaceUnreadable when
    one cannot be read."""

    def __init__(self, folder: Path) -> None:
        try:
            self._pages = {name: (folder / name).read_bytes() for name in _PAGES}
            self._files = {path.name: path.read_bytes() for path in folder.iterdir()
                           if re.fullmatch(_FILE_NAME, path.name) and path.is_file()}
        except OSError as error:
            raise InterfaceUnreadable(f"cannot read the interface: {error.filename or folder}: "
                                      f"{error.strerror or error}") from error

    def page(self, name: str) -> web.Response:
        """A page of the interface, under its Content-Security-Policy."""
        return web.Response(
            body=self._pages[name],
            content_type="text/html",
            charset="utf-8",
            headers={
                "Cache-Control": "no-store",
                "Content-Security-Policy": CONTENT_SECURITY_POLICY,
            },
        )

    def file(self, name: str) -> web.Response:
        """A file served next to the pages; HTTPNotFound for any other name."""
        body = self._files.get(name)
        if body is None:
            raise web.HTTPNotFound()
        content_type, charset = _FILE_TYPES[Path(name).suffix]
        return web.Response(
            body=body,
            content_type=content_type,
            charset=charset,
            headers={"Cache-Control": "no-store"},
        )


def create_app(port: int, engine: Engine, remote: RemoteListener, interface: InterfaceFiles,
               tiles: TileFetcher | None = None) -> web.Application:
    """Build the web application for a server listening on ``port``.

    The application serves ``interface``, and the maps' tiles through
    ``tiles``, none without it, runs ``engine`` from its startup to its
    cleanup, and passes the ``remote`` messages of its interfaces to
    ``remote``.
    """
    names = (LOOPBACK_HOST, "localhost")
    allowed_hosts = {f"{name}:{port}" for name in names}
    if port == 80:  # Browsers omit the default port from the Host header.
        allowed_hosts.update(names)
    allowed_origins = {f"http://{host}" for host in allowed_hosts}

    @web.middleware
    async def check_host(request: web.Request, handler):
        # A page from another site can reach a loopback server through DNS
        # rebinding, but its requests then carry that site's host name.
        if (request.host or "").lower() not in allowed_hosts:
            raise web.HTTPForbidden(text="Unexpected Host header.\n")
        response = await handler(request)
        if not response.prepared:   # a stream has already sent its headers
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    async def index(_request: web.Request) -> web.Response:
        return interface.page("index.html")

    async def interface_file(request: web.Request) -> web.Response:
        return interface.file(request.match_info["name"])

    async def recording(request: web.Request) -> web.StreamResponse:
        return await _download(request, engine)

    async def tile(request: web.Request) -> web.Response:
        return await _tile(request, engine, tiles)

    images = _ImageDownloads()

    async def plugin_image(request: web.Request) -> web.StreamResponse:
        return await _image(request, engine, images, "", lambda: True)

    async def stream(request: web.Request) -> web.StreamResponse:
        # Any page may open a WebSocket to any address, but browsers always
        # tell the page's origin: only the interface itself may connect.
        if request.headers.get("Origin", "").lower() not in allowed_origins:
            raise web.HTTPForbidden(text="Unexpected Origin header.\n")
        ws = web.WebSocketResponse(timeout=_CLOSE_TIMEOUT_S, compress=False,
                                   max_msg_size=_CLIENT_MESSAGE_LIMIT)
        await ws.prepare(request)
        await _serve_stream(ws, engine, remote, device=None)
        return ws

    async def stop_streams(_app: web.Application) -> None:
        engine.close()

    async def run_engine(_app: web.Application):
        task = asyncio.ensure_future(engine.run())
        yield
        engine.close()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await engine.wait_closed()      # such as rtl_tcp stopped, before Radiolack ends

    app = web.Application(middlewares=[check_host])
    app.router.add_get("/", index)
    app.router.add_get("/stream", stream)
    app.router.add_get(_FILE_ROUTE, interface_file)
    app.router.add_get(_RECORDING_ROUTE, recording, allow_head=False)
    app.router.add_get(_TILE_ROUTE, tile, allow_head=False)
    app.router.add_get(_IMAGE_ROUTE, plugin_image, allow_head=False)
    app.on_shutdown.append(stop_streams)
    app.cleanup_ctx.append(run_engine)
    return app


async def _serve_stream(ws: web.WebSocketResponse, engine: Engine, remote: RemoteListener,
                        device: str | None) -> None:
    """Run an open stream, of this computer's interface or of the paired
    ``device`` named by its id: the hello, then the engine's messages one way
    and the interface's commands the other, until either side ends it."""
    try:
        await ws.send_json({"type": "hello", "protocol": PROTOCOL_VERSION, "version": __version__,
                            "remote": device is not None, "scanners": list(SCANNERS),
                            "recording": list(RECORDING_KINDS), "measures": list(MEASURES),
                            "spectra": list(SPECTRA), "band_plans": plan_choices(),
                            "listings": ["rtl_sdr"] if engine.lists_rtl_devices else [],
                            "radios": engine.radios_state()["radios"],
                            "plugins": [plugin.describe() for plugin in engine.plugins.values()],
                            "transmit": transmit.ENABLED,
                            "voice": {"settings": voice.VOICE.describe(),
                                      "identification": voice.IDENTIFICATION.describe(),
                                      "choices": voice.choices()}})
    except ConnectionResetError:
        return
    subscription = engine.subscribe(device=device)
    sender = asyncio.ensure_future(_send(ws, subscription))
    receiver = asyncio.ensure_future(_receive(ws, engine, subscription, remote))
    try:
        await asyncio.wait({sender, receiver}, return_when=asyncio.FIRST_COMPLETED)
        if not receiver.done():     # the engine stopped, or sending failed
            await ws.close(code=WSCloseCode.GOING_AWAY, message=b"Radiolack is stopping.")
    finally:
        engine.unsubscribe(subscription)
        for task in (sender, receiver):
            task.cancel()
        await asyncio.gather(sender, receiver, return_exceptions=True)


async def _send(ws: web.WebSocketResponse, subscription: Subscription) -> None:
    """Forward the engine's messages to one client until the engine stops."""
    while (message := await subscription.get()) is not None:
        if isinstance(message, bytes):
            await ws.send_bytes(message)
        else:
            await ws.send_json(message)


async def _receive(ws: web.WebSocketResponse, engine: Engine, subscription: Subscription,
                   remote: RemoteListener) -> None:
    """Apply the client's commands until it closes the stream. A refused
    command gets an error message, for this client only."""
    async for message in ws:
        if message.type is WSMsgType.BINARY:
            _receive_audio(subscription, message.data)
            continue
        if message.type is not WSMsgType.TEXT:
            continue
        kind: str | None = None
        try:
            kind, refusal = _apply_command(engine, subscription, remote, message.data)
        except Exception:
            log.exception("a command from the interface failed")
            refusal = "the command failed"
        if refusal is not None:
            subscription.reply({"type": "error", "command": kind, "message": refusal})


def _receive_audio(subscription: Subscription, data: bytes) -> None:
    """A binary message from an interface: a block of the voice's audio,
    kind 4, which ``transmit.voice_audio`` drops and counts; another kind
    is ignored. No error answers it: the page sends one every 20 ms."""
    radio = subscription.radio
    if radio is not None and data[:1] == bytes([VOICE_AUDIO_KIND]):
        transmit.voice_audio(radio.id, data)


def _apply_command(engine: Engine, subscription: Subscription, remote: RemoteListener,
                   text: str) -> tuple[str | None, str | None]:
    """Apply one command from an interface: returns its type, if known, and
    why it was refused, or None."""
    try:
        command = json.loads(text)
    except (ValueError, RecursionError):
        return None, "a command must be a JSON object"
    if not isinstance(command, dict) or command.get("type") not in _COMMANDS:
        return None, "unknown command"
    kind = command["type"]
    changes = {key: value for key, value in command.items() if key != "type"}
    if subscription.remote and (kind in _LOCAL_COMMANDS
                                or any(name in changes for name in _LOCAL_FIELDS.get(kind, ()))):
        return kind, "only Radiolack's interface on the computer may change this"
    radio = subscription.radio
    if radio is None:       # the stream is ending
        return kind, "the stream is closing"
    try:
        if kind == "radio":
            if subscription.remote and isinstance(changes.get("add"), dict) and "args" in changes["add"]:
                return kind, "only Radiolack's interface on the computer may change this"
            engine.configure_radios(changes, subscription)
        elif kind == "source":
            radio.configure(changes, subscription)
        elif kind == "demod":
            change_id = changes.pop("id", None)
            if change_id is not None and (isinstance(change_id, bool) or not isinstance(change_id, int)
                                          or not 0 < change_id <= _MAX_CHANGE_ID):
                return kind, "a change id must be a whole number from 1"
            radio.configure_demod(changes, subscription, change_id)
        elif kind == "bookmark":
            engine.edit_bookmarks(changes)
        elif kind == "band_plan":
            engine.configure_band_plan(changes)
        elif kind == "antenna_position":
            engine.configure_antenna_position(changes)
        elif kind == "entity_names":
            engine.configure_entity_names(changes)
        elif kind == "map_tiles":
            engine.configure_map_tiles(changes, subscription)
        elif kind == "satellite":
            engine.edit_satellites(changes)
        elif kind == "lora_keys":
            engine.configure_lora_keys(changes)
        elif kind == "satellite_elements":
            engine.configure_satellite_elements(changes, subscription)
        elif kind == "schedule":
            engine.configure_schedule(changes)
        elif kind == "scanner":
            radio.configure_scanner(changes, subscription)
        elif kind == "observations":
            engine.configure_observations(changes, subscription)
        elif kind == "scans":
            engine.configure_scans(changes, subscription)
        elif kind == "recording":
            radio.configure_recording(changes, subscription)
        elif kind == "recordings":
            engine.configure_recordings(changes, subscription)
        elif kind == "preferences":
            values = changes.pop("values", None)
            if changes:
                return kind, f"unknown preferences field: {next(iter(changes))}"
            engine.set_preferences(values, subscription.device)
        elif kind == "update":
            engine.configure_updates(changes)
        elif kind == "remote":
            remote.command(changes)
        elif kind == "report":
            radio.report(changes, subscription)
        elif kind == "carrier":
            radio.measure_carrier(changes, subscription)
        elif kind == "calibration":
            radio.calibrate(changes, subscription)
        elif kind == "devices":
            radio.configure_devices(changes, subscription)
        elif kind == "rtl_devices":
            radio.configure_rtl_devices(changes, subscription)
        elif kind == "plugin":
            radio.configure_plugin(changes, subscription)
        elif kind == "follow":
            radio.configure_follow(changes, subscription)
        elif kind == "drm":
            radio.configure_drm(changes, subscription)
        elif kind in ("transmit", "voice"):
            return kind, transmit.configure(changes)
        elif kind == "ptt":
            return kind, _push(radio.id, changes)
        else:
            on = changes.pop("on", None)
            what = "audio" if kind == "audio" else "the fine spectrum"
            if changes:
                return kind, f"unknown {kind} setting: {next(iter(changes))}"
            if not isinstance(on, bool):
                return kind, f"{what} must be turned on or off: true or false"
            if kind == "audio":
                radio.set_audio(subscription, on)
            else:
                radio.set_fine(subscription, on)
    except ValueError as error:
        return kind, str(error)
    return kind, None


def _push(radio: int, changes: dict[str, Any]) -> str | None:
    """A ``ptt`` message, TX pressed or released on ``radio``'s VFO, the
    1750 Hz button with ``burst``: a press is a request to transmit, which
    ``transmit.request`` refuses; a release changes nothing."""
    on = changes.pop("on", None)
    burst = changes.pop("burst", False)
    if changes:
        return f"unknown ptt field: {next(iter(changes))}"
    if not isinstance(on, bool) or not isinstance(burst, bool):
        return "TX is pressed or released: true or false"
    if not on:
        return None
    return transmit.request(transmit.VOICE_ORIGIN, transmit.VFO, radio, b"")


async def _download(request: web.Request, engine: Engine) -> web.StreamResponse:
    """The recording's file that the request names, as an attachment: only
    one named as the engine names them, in its recordings folder, a regular
    file and not one of a recording that runs; HTTPNotFound for any other.
    A WAV file is audio, a journal text; SigMF files are bytes, which a
    browser saves under their own name."""
    name = request.match_info["name"]
    folder = engine.download_folder(name)
    if folder is None:
        raise web.HTTPNotFound()
    try:
        file, size = await asyncio.to_thread(open_recording, folder, name)
    except FileNotFoundError:
        raise web.HTTPNotFound() from None
    except OSError as error:
        # Never by its name, as recordings.py's lines: a problem report repeats the output.
        log.warning("a recording cannot be read: %s", error.strerror or error)
        raise web.HTTPForbidden(text="This recording cannot be read.\n") from None
    try:
        response = web.StreamResponse(headers={
            "Content-Type": _DOWNLOAD_TYPES.get(Path(name).suffix, "application/octet-stream"),
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        })
        response.content_length = size
        response.force_close()      # should the file come short, the connection tells
        await response.prepare(request)
        remaining = size
        while remaining > 0:
            chunk = await asyncio.to_thread(file.read, min(_DOWNLOAD_CHUNK, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            await response.write(chunk)
        await response.write_eof()
    finally:
        file.close()
    return response


async def _tile(request: web.Request, engine: Engine, tiles: TileFetcher | None) -> web.Response:
    """The map tile that the request names, of a background that a map
    shows: HTTPNotFound for another background's, a tile outside the world
    or the zooms of the tile file or the satellite, a tile that the file lacks, or without a
    fetcher; HTTPForbidden when another site's page asks for it
    (``Sec-Fetch-Site``); HTTPBadGateway when neither its server nor the cache gives
    it, or the file cannot."""
    if request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
        # Another site's page: never fetched for it, nor its tiles in the cache shown.
        raise web.HTTPForbidden(text="A map tile for another site.\n")
    key = request.match_info["key"]
    background = engine.map_tiles
    source = background.served(key)
    if tiles is None or source is None:
        raise web.HTTPNotFound()
    template, info = background.template(source), background.tile_file(source)
    z, x, y = (int(request.match_info[name]) for name in ("z", "x", "y"))
    low, high = background.zooms(source) or (0, MAX_ZOOM)
    if not low <= z <= high or x >= 2 ** z or y >= 2 ** z:
        raise web.HTTPNotFound()
    try:
        if info is not None:
            found = await tiles.file_tile(background.file, info.stamp, z, x, y)
            if found is None:
                raise web.HTTPNotFound()
            kind, body = found
        else:
            kind, body = await tiles.tile(str(template), key, z, x, y)
    except TileUnavailable:
        raise web.HTTPBadGateway(text="This map tile is unavailable.\n") from None
    return web.Response(body=body, content_type=kind, headers={"Cache-Control": "no-store"})


class _ImageDownloads:
    """The plugins' images that go out at once from one listener:
    ``_IMAGES_PER_CLIENT`` to a client and ``_IMAGES_AT_ONCE`` in all, the
    others waiting for their turn, ``_IMAGES_WAITING`` a client at most."""

    def __init__(self) -> None:
        self._all = asyncio.Semaphore(_IMAGES_AT_ONCE)
        self._turns: dict[str, asyncio.Semaphore] = {}      # each client's, while it asks for any
        self._asked: Counter[str] = Counter()               # each client's images, going out or waiting

    @contextlib.asynccontextmanager
    async def turn(self, client: str) -> AsyncIterator[None]:
        """Wait for ``client``'s turn; HTTPServiceUnavailable when too many
        of its images wait already."""
        if self._asked[client] >= _IMAGES_PER_CLIENT + _IMAGES_WAITING:
            raise web.HTTPServiceUnavailable(text="Too many images at once.\n", headers={"Retry-After": "1"})
        turns = self._turns.setdefault(client, asyncio.Semaphore(_IMAGES_PER_CLIENT))
        self._asked[client] += 1
        try:
            async with turns, self._all:
                yield
        finally:
            self._asked[client] -= 1
            if not self._asked[client]:
                del self._asked[client], self._turns[client]


async def _image(request: web.Request, engine: Engine, downloads: _ImageDownloads, client: str,
                 allowed: Callable[[], bool], pace: _Pace | None = None) -> web.StreamResponse:
    """The PNG file of a plugin's image that the request names, part by
    part, so that no other copy of it is made, whatever the client's pace:
    HTTPNotFound, without saying more, for one that there is not, and
    HTTPForbidden when another site's page asks for it. The download ends,
    short, once the client leaves or stops reading, the image goes, or
    ``client``, a device's id or "" for this computer, is no longer
    ``allowed``. ``pace`` is a device's, whose sound goes first."""
    if request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
        raise web.HTTPForbidden(text="An image for another site.\n")
    asked = request.match_info
    where = int(asked["radio"]), asked["plugin"], int(asked["number"]), asked["view"]
    size = _IMAGE_PART if pace is None else _IMAGE_REMOTE_PART
    async with downloads.turn(client):
        if request.transport is None or request.transport.is_closing() or not allowed():
            raise web.HTTPNotFound()    # it left while it waited, or may no longer have it
        first = part = await engine.plugin_image(*where, 0, size)
        if first is None:
            raise web.HTTPNotFound()
        response = web.StreamResponse(headers={
            "Content-Type": "image/png",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        })
        response.content_length = first.size
        response.force_close()      # should the file come short, the connection tells
        await response.prepare(request)
        sent = 0
        while part is not None and part.data and part[:2] == first[:2] and allowed():
            try:
                await asyncio.wait_for(response.write(part.data), _IMAGE_STALL_S)
                if pace is not None:
                    await asyncio.wait_for(pace.sent(len(part.data)), _IMAGE_STALL_S)
            except (asyncio.TimeoutError, ConnectionError):     # it reads no more, or left
                if request.transport is not None:
                    request.transport.abort()       # what waits for it goes too
                break
            sent += len(part.data)
            if sent >= first.size:
                await response.write_eof()
                break
            part = await engine.plugin_image(*where, sent, size)
    return response


def _bind(host: str, port: int) -> socket.socket:
    """Return a listening TCP socket on ``host``, an IPv4 address."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "posix":
            # Lets a restart reuse a fixed port still in TIME_WAIT. Windows
            # gives this option another meaning (sharing a busy port).
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        sock.listen(128)
    except OSError:
        sock.close()
        raise
    return sock


class _Refusal(Exception):
    """Remote access cannot turn on: the message says why, to the user."""


class RemoteListener:
    """Remote access's HTTPS listener (remote.py): a web application with a
    runner of its own, which shares the engine, on this computer's private
    addresses.

    This computer's interfaces turn it on and off, and change its settings,
    with ``remote`` messages (``command``). It listens only while on, on the
    private addresses among those that ``addresses`` gives, which it looks
    at every ADDRESS_CHECK_S: once they change, it listens on the new ones,
    with a new certificate, and stays on while there are none, or while it
    cannot listen on them, until they change again. Moving, or turning off,
    it refuses every request at once, then closes the remote streams and
    stops listening. ``host`` is this computer's mDNS name, without
    ``.local``, or "" for none. It serves ``interface``, the local
    server's, and the maps' tiles through ``tiles``, the local server's."""

    def __init__(self, engine: Engine, access: RemoteAccess, addresses: Callable[[], Sequence[str]],
                 host: str, interface: InterfaceFiles, tiles: TileFetcher | None = None) -> None:
        self._engine = engine
        self._tiles = tiles
        self._access = access
        self._addresses = addresses
        self._host = host
        self._interface = interface
        self._runner: web.AppRunner | None = None
        self._sockets: list[socket.socket] = []
        self._serving = False       # listening, and not stopping: requests are answered
        self._hosts: frozenset[str] = frozenset()     # the Host headers that name this listener
        self._streams: dict[web.WebSocketResponse, Device] = {}     # the open remote streams
        self._images = _ImageDownloads()
        self._switching = asyncio.Lock()    # one turn-on, turn-off or move at a time
        self._pairing = asyncio.Lock()      # one code checked at a time
        self._tasks: set[asyncio.Future] = set()
        self._closed = False
        self._on = False            # turned on, and not off since: listens where it can
        # The addresses listened on, or tried last; None to try them again at the next check.
        self._tried: frozenset[str] | None = frozenset()
        self._follower: asyncio.Task | None = None     # looks at the addresses while on

    def command(self, changes: Mapping[str, object]) -> None:
        """Apply a ``remote`` message from this computer's interface: one of
        ``on``, ``port``, ``new_code`` and ``forget``. Raises ValueError,
        changing nothing, when refused. Turning on or off goes on in the
        background: the remote access state tells how it went."""
        if len(changes) != 1:
            raise ValueError("a remote message changes one setting at a time")
        [(name, value)] = changes.items()
        if name == "on":
            if not isinstance(value, bool):
                raise ValueError("remote access is turned on or off: true or false")
            self._run(self.turn_on() if value else self.turn_off())
        elif name == "port":
            if self._switching.locked():
                raise ValueError("the port changes only while remote access is off")
            self._access.set_port(value)
        elif name == "new_code":
            if value is not True:
                raise ValueError("new_code takes true")
            forgotten = set(self._access.renew_code())
            self._run(self._close_streams(lambda device: device.id in forgotten, CLOSE_NOT_PAIRED))
        elif name == "forget":
            self._access.forget(value)
            self._run(self._close_streams(lambda device: device.id == value, CLOSE_NOT_PAIRED))
        else:
            raise ValueError(f"unknown remote access setting: {str(name)[:40]}")

    async def turn_on(self) -> None:
        """Listen on this computer's private addresses with a new server
        certificate, then follow them; the remote access state says why when
        it cannot, and remote access then stays off."""
        async with self._switching:
            if self._on or self._closed:
                return
            try:
                addresses = self._private_addresses()
                if not addresses:
                    raise _Refusal("This computer has no address on a local network: connect it to one, "
                                   "then turn remote access on.")
                await self._listen(addresses)
            except _Refusal as refusal:
                self._access.stopped(str(refusal))
                return
            except Exception:
                log.exception("remote access could not turn on")
                self._access.stopped("Remote access could not turn on: Radiolack's error output says why.")
                return
            self._on, self._tried = True, frozenset(addresses)
            self._follower = asyncio.ensure_future(self._follow())

    async def turn_off(self) -> None:
        """Stop following the addresses and stop listening: every remote
        request is refused at once, then the remote streams close and the
        port is released."""
        async with self._switching:
            if not self._on:
                return
            self._on = False
            follower, self._follower = self._follower, None
            if follower is not None:    # between two checks, as a move holds the lock held here
                follower.cancel()
                await asyncio.gather(follower, return_exceptions=True)
            await self._stop_listening(CLOSE_REMOTE_OFF)
            self._access.stopped()

    async def close(self) -> None:
        """Turn off for good, once the turn-ons and turn-offs asked for have ended."""
        self._closed = True
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        await self.turn_off()

    def _private_addresses(self) -> list[str]:
        """The private addresses among those that ``addresses`` gives now, once each, in its order."""
        return [address for address in dict.fromkeys(self._addresses()) if is_private(address)]

    async def _follow(self) -> None:
        """While on, look at this computer's addresses every ADDRESS_CHECK_S:
        move once they change, and try again where listening was refused."""
        while True:
            await asyncio.sleep(ADDRESS_CHECK_S)
            async with self._switching:
                if not self._on or self._closed:
                    return
                try:
                    addresses = self._private_addresses()
                    if frozenset(addresses) != self._tried:
                        await self._move(addresses)
                except Exception:
                    log.exception("remote access could not follow this computer's addresses")

    async def _move(self, addresses: list[str]) -> None:
        """Listen on ``addresses``, this computer's private addresses now, in
        place of those before: the remote streams close with CLOSE_MOVING, and
        the devices on an address that remains reconnect. Without addresses,
        or where it cannot listen, remote access stays on, listening nowhere,
        and its state says why."""
        self._tried = frozenset(addresses)
        await self._stop_listening(CLOSE_MOVING)
        if not addresses:
            log.warning("remote access listens nowhere until this computer has an address on a local network")
            problem = ("This computer has no address on a local network for now: remote access listens "
                       "again once it has one.")
        else:
            try:
                await self._listen(addresses)
                return
            except _Refusal as refusal:
                problem = str(refusal)
                self._tried = None      # the port, say, may be free at the next check
                if problem != self._access.problem:     # once, and not at each check
                    log.warning("remote access cannot listen on this computer's new addresses: %s", problem)
            except Exception:
                log.exception("remote access could not listen on this computer's new addresses")
                problem = ("Remote access could not listen on this computer's new addresses: Radiolack's "
                           "error output says why.")
        self._access.started([], problem)

    async def _stop_listening(self, code: int) -> None:
        """Refuse every remote request at once, close the remote streams with
        ``code``, then release the port."""
        runner, sockets = self._runner, self._sockets
        if runner is None:
            return
        self._serving = False
        self._runner, self._sockets = None, []
        await self._close_streams(lambda _device: True, code)
        try:
            await asyncio.wait_for(runner.cleanup(), _STOP_TIMEOUT_S)
        except Exception:
            log.exception("remote access did not stop cleanly")
        finally:
            for sock in sockets:
                sock.close()

    async def _listen(self, addresses: Sequence[str]) -> None:
        """Listen on ``addresses``, private ones, at least one, with a new
        server certificate that names them. Raises _Refusal when it cannot."""
        port = self._access.port
        names = [f"{self._host}.local"] if self._host else []
        try:
            chain, key = issue_server_certificate(self._access.prepare(self._host), names, addresses)
        except ImportError:
            raise _Refusal("Remote access needs the Python package cryptography "
                           "(python3-cryptography on Debian and Ubuntu).") from None
        context = server_context(chain, key)
        sockets: list[socket.socket] = []
        try:
            for address in addresses:
                sockets.append(_bind(address, port))
        except OSError as error:
            for sock in sockets:
                sock.close()
            if error.errno == errno.EADDRINUSE:
                raise _Refusal(f"Port {port} is in use by another program: choose another port.") from None
            raise _Refusal(f"Remote access cannot listen on {address}, port {port}: "
                           f"{error.strerror or error}.") from None
        runner = web.AppRunner(self._app(), handle_signals=False, keepalive_timeout=_REMOTE_KEEPALIVE_S,
                               **(_REMOTE_SHUTDOWN if _SHUTDOWN_ON_RUNNER else {}))
        try:
            await runner.setup()
            for sock in sockets:
                await web.SockSite(runner, sock, ssl_context=context,
                                   **({} if _SHUTDOWN_ON_RUNNER else _REMOTE_SHUTDOWN)).start()
        except BaseException:
            try:
                await runner.cleanup()
            finally:
                for sock in sockets:
                    sock.close()
            raise
        self._hosts = frozenset(f"{name}:{port}" for name in [*names, *addresses])
        self._runner, self._sockets, self._serving = runner, sockets, True
        self._access.started(remote_urls(self._host, addresses, port))

    def _run(self, work: Awaitable[None]) -> None:
        """Run ``work`` in the background, unless closed."""
        if self._closed:
            if asyncio.iscoroutine(work):
                work.close()
            return
        task = asyncio.ensure_future(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _close_streams(self, match: Callable[[Device], bool], code: int) -> None:
        """Close the remote streams of the devices that ``match``, with ``code``."""
        closing = [ws.close(code=code, message=_CLOSE_REASONS[code])
                   for ws, device in list(self._streams.items()) if match(device)]
        await asyncio.gather(*closing, return_exceptions=True)

    def _device(self, request: web.Request) -> Device | None:
        """The paired device that sent ``request``, or None."""
        return self._access.session(request.cookies.get(SESSION_COOKIE))

    def _app(self) -> web.Application:
        @web.middleware
        async def check(request: web.Request, handler):
            # Off, nothing is answered, not even on connections opened before.
            if not self._serving:
                raise web.HTTPServiceUnavailable(text="Remote access is off.\n")
            if not is_private(request.remote or ""):
                raise web.HTTPForbidden(text="Unexpected peer address.\n")
            # Against DNS rebinding, as on the loopback listener.
            if (request.host or "").lower() not in self._hosts:
                raise web.HTTPForbidden(text="Unexpected Host header.\n")
            response = await handler(request)
            if not response.prepared:
                response.headers.setdefault("X-Content-Type-Options", "nosniff")
                response.headers.setdefault("Referrer-Policy", "no-referrer")
                response.headers.setdefault("Cache-Control", "no-store")
            return response

        app = web.Application(middlewares=[check], client_max_size=_REMOTE_BODY_LIMIT)
        app.router.add_get("/", self._index)
        app.router.add_get("/stream", self._stream)
        app.router.add_post("/pair", self._pair)
        app.router.add_get("/certificate", self._certificate)
        app.router.add_get(_FILE_ROUTE, self._file)
        app.router.add_get(_RECORDING_ROUTE, self._recording, allow_head=False)
        app.router.add_get(_TILE_ROUTE, self._tile, allow_head=False)
        app.router.add_get(_IMAGE_ROUTE, self._image, allow_head=False)
        return app

    async def _index(self, request: web.Request) -> web.Response:
        """The interface for a paired device, the pairing page for another."""
        return self._interface.page("index.html" if self._device(request) is not None else "pair.html")

    async def _file(self, request: web.Request) -> web.Response:
        name = request.match_info["name"]
        if name not in _PAIRING_FILES and self._device(request) is None:
            raise web.HTTPForbidden(text="This device is not paired.\n")
        return self._interface.file(name)

    async def _recording(self, request: web.Request) -> web.StreamResponse:
        if self._device(request) is None:
            raise web.HTTPForbidden(text="This device is not paired.\n")
        return await _download(request, self._engine)

    async def _tile(self, request: web.Request) -> web.Response:
        if self._device(request) is None:
            raise web.HTTPForbidden(text="This device is not paired.\n")
        return await _tile(request, self._engine, self._tiles)

    async def _image(self, request: web.Request) -> web.StreamResponse:
        device = self._device(request)
        if device is None:
            raise web.HTTPForbidden(text="This device is not paired.\n")
        # Asked again at each part: turning remote access off, or forgetting the device, ends it.
        return await _image(request, self._engine, self._images, device.id,
                            lambda: self._serving and self._device(request) is not None, _Pace(request.transport))

    async def _certificate(self, _request: web.Request) -> web.Response:
        """The local authority's root certificate, which a device installs."""
        authority = self._access.authority
        if authority is None:
            raise web.HTTPNotFound()
        name = f"radiolack-{self._host}.crt" if self._host else "radiolack.crt"
        return web.Response(body=authority.root.encode("ascii"), content_type="application/x-x509-ca-cert",
                            headers={"Content-Disposition": f'attachment; filename="{name}"'})

    async def _pair(self, request: web.Request) -> web.Response:
        """Check the access code a device sends, as JSON: the right one pairs
        the device, which gets its session cookie. Wrong codes are answered
        late, one at a time, and too many block the code."""
        if not _same_origin(request):
            raise web.HTTPForbidden(text="Unexpected Origin header.\n")
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType(text="Send the code as JSON.\n")
        try:
            body = json.loads(await request.text())     # a larger body than allowed raises 413
        except (ValueError, RecursionError):
            body = None
        code = body.get("code") if isinstance(body, dict) else None
        if not isinstance(code, str):
            return _answer(400, "Send the access code.")
        if self._device(request) is not None:
            # Its page may have loaded without the cookie, which Safari can
            # leave out (see _paired): set again, an older cookie takes the
            # attributes in use.
            return _paired(request.cookies[SESSION_COOKIE])
        async with self._pairing:
            access = self._access
            if not self._serving:
                raise web.HTTPServiceUnavailable(text="Remote access is off.\n")
            if access.blocked:
                return _answer(429, _BLOCKED)
            if not access.check_code(code):
                await asyncio.sleep(_WRONG_CODE_DELAY_S)
                return _answer(429, _BLOCKED) if access.blocked else _answer(403, "Wrong code.")
            try:
                token = access.pair(device_label(request.headers.get("User-Agent", "")))
            except ValueError as error:
                reason = str(error)
                return _answer(409, f"{reason[:1].upper()}{reason[1:]}.")
        return _paired(token)

    async def _stream(self, request: web.Request) -> web.StreamResponse:
        if not _same_origin(request):
            raise web.HTTPForbidden(text="Unexpected Origin header.\n")
        # Deflate (RFC 7692), which the browsers offer, halves the spectrum
        # frames for the device's link; the stream carries no secret that
        # compression could reveal. A device's messages stay limited once
        # inflated.
        ws = web.WebSocketResponse(timeout=_CLOSE_TIMEOUT_S, compress=True, max_msg_size=_CLIENT_MESSAGE_LIMIT,
                                   heartbeat=_REMOTE_HEARTBEAT_S)
        transport = request.transport   # which the request no longer gives once prepared
        await ws.prepare(request)
        _limit_unsent(transport)
        # Checked once the handshake is over, so that the page learns why from
        # the close code; then noted at once, so that turning off or
        # forgetting the device closes the stream.
        device = self._device(request)
        if not self._serving or device is None:
            # Not serving: remote access turns off, or moves while it stays on.
            code = CLOSE_NOT_PAIRED if self._serving else CLOSE_MOVING if self._on else CLOSE_REMOTE_OFF
            await ws.close(code=code, message=_CLOSE_REASONS[code])
            return ws
        self._streams[ws] = device
        self._access.connected(device)
        try:
            await _serve_stream(ws, self._engine, self, device=device.id)
        finally:
            del self._streams[ws]
            self._access.disconnected(device)
        return ws


def _limit_unsent(transport: asyncio.BaseTransport | None) -> None:
    """Keep few bytes unsent for a device whose link may be slower than its
    stream: otherwise the system keeps more and more of it, and the device
    hears the radio later and later. Its socket (with TCP_NOTSENT_LOWAT, on
    Linux and macOS) and its transport then hold little, and the engine
    drops the device's oldest frames instead."""
    if not isinstance(transport, asyncio.WriteTransport):
        return
    transport.set_write_buffer_limits(high=_UNSENT_LIMIT)
    sock = transport.get_extra_info("socket")
    option = getattr(socket, "TCP_NOTSENT_LOWAT", None)
    if sock is not None and option is not None:
        try:
            sock.setsockopt(socket.IPPROTO_TCP, option, _UNSENT_LIMIT)
        except OSError as error:
            log.warning("a remote stream may fall behind on a slow link: %s", error)


class _Pace:
    """Keeps what is on its way to a device of an image, sent and not
    acknowledged, to what the link carries in its own round trip, the
    shortest seen, and _IMAGE_QUEUE_S, measured as it goes: left to TCP
    alone, the image fills the link's queue, where the device's sound then
    waits. On Linux, whose sockets tell both; elsewhere, the image goes at
    TCP's own pace."""

    def __init__(self, transport: asyncio.BaseTransport | None) -> None:
        _limit_unsent(transport)
        self._socket = transport.get_extra_info("socket") if transport is not None else None
        self._sent = 0
        self._bound = _IMAGE_AHEAD_LEAST
        self._measured = time.monotonic(), 0     # when, and the bytes acknowledged by then

    async def sent(self, size: int) -> None:
        """``size`` bytes more were written: returns once the next may be."""
        self._sent += size
        while (ahead := self._ahead()) > self._bound:
            self._measure(self._sent - ahead)
            await asyncio.sleep(_IMAGE_LOOK_S)

    def _measure(self, acknowledged: int) -> None:
        now, (then, before) = time.monotonic(), self._measured
        if now - then >= _IMAGE_MEASURE_S:
            self._measured = now, acknowledged
            carried = (acknowledged - before) / (now - then) * (self._round_trip_s() + _IMAGE_QUEUE_S)
            self._bound = min(max(carried, _IMAGE_AHEAD_LEAST), _IMAGE_AHEAD_MOST)

    def _round_trip_s(self) -> float:
        """The link's shortest round trip: Linux's tcp_info gives it, in
        microseconds, after its first 148 bytes."""
        try:
            info = self._socket.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, _TCP_MIN_RTT + 4)
            [shortest] = struct.unpack_from("I", info, _TCP_MIN_RTT)
        except (OSError, struct.error):     # it closed, or an old kernel gives less
            return 0.0
        return min(shortest / 1e6, _ROUND_TRIP_MOST_S)

    def _ahead(self) -> int:
        """The bytes written that the device has not acknowledged."""
        if self._socket is None or fcntl is None or termios is None or sys.platform != "linux":
            return 0
        try:
            [waiting] = struct.unpack("i", fcntl.ioctl(self._socket.fileno(), termios.TIOCOUTQ, bytes(4)))
        except (OSError, ValueError):       # it closed: the next write tells
            return 0
        return waiting


def _same_origin(request: web.Request) -> bool:
    """Whether the request comes from a page of the host it names."""
    return request.headers.get("Origin", "").lower() == f"https://{(request.host or '').lower()}"


def _answer(status: int, message: str) -> web.Response:
    """A pairing request's refusal, with a sentence for the user."""
    return web.json_response({"error": message}, status=status)


def _paired(token: str) -> web.Response:
    """A paired device's answer, with its session cookie. SameSite=Lax rather
    than Strict: Safari leaves Strict cookies out of the pages it restores,
    the stream's WebSocket included (WebKit bug 200345), so that an iPhone's
    Home Screen web app, reopened, was asked for the code again. Lax also
    sends the cookie on another site's top-level navigations, which only
    show a page or download a recording to the device; the stream and
    pairing check the Origin header."""
    response = web.json_response({"paired": True})
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_MAX_AGE_S, path="/", secure=True,
                        httponly=True, samesite="Lax")
    return response


def _no_addresses() -> list[str]:
    return []


class LocalServer:
    """Serve the interface on the loopback interface from a background thread.

    The constructor reads the interface's files, then binds the port, so
    that an unreadable file raises InterfaceUnreadable and a busy port
    ``OSError`` before anything starts; the server serves the files as they
    were read, until it stops. Use it as a context manager: entering starts the
    server, leaving stops it. The engine's first radio reads ``source``, and
    one more radio reads each of ``more_sources``; without either, the
    radios used last read the sources that ``sources`` opened last. The
    engine closes them when the server stops; with ``sources``, an
    interface may switch to another kind of source, and add a radio. Each
    radio after the first runs in a process of its own (radioproxy.py).
    Without ``source`` and ``sources``, it reads the synthetic band. With
    ``tiles``, a folder, it fetches the maps' tiles through a cache there,
    and serves none without it. With a ``store``, the engine
    starts from the saved settings and saves their changes; with ``updates``,
    it checks for a newer Radiolack. It records into ``recordings``, unless
    the user chose another folder; without it, it never does. No scan runs
    until an interface or ``start_scan`` starts one, and no recording until
    an interface starts one.

    Remote access, which stays off until an interface or ``turn_on_remote``
    turns it on, listens on the addresses that ``remote_addresses`` gives,
    such as remote.private_addresses, at each turn-on and then every
    ADDRESS_CHECK_S while on: without it, it finds none and cannot turn on.
    ``host`` is this computer's mDNS name, by default its host name.
    """

    def __init__(self, port: int = 0, source: Source | None = None, store: Store | None = None,
                 sources: SourceOpener | None = None, updates: UpdateChecker | None = None,
                 remote_addresses: Callable[[], Sequence[str]] | None = None, host: str | None = None,
                 recordings: Path | None = None, more_sources: Sequence[Source] = (),
                 tiles: Path | None = None) -> None:
        self._source = source
        self._tiles = tiles
        self._more_sources = tuple(more_sources)
        self._sources = sources
        self._store = store
        self._updates = updates
        self._recordings = recordings
        self._remote_addresses = remote_addresses if remote_addresses is not None else _no_addresses
        self._host = host_name() if host is None else host
        self._interface = InterfaceFiles(WEB_DIR)
        self._sock = _bind(LOOPBACK_HOST, port)
        self.port: int = self._sock.getsockname()[1]
        self.url = f"http://{LOOPBACK_HOST}:{self.port}/"
        self._thread = threading.Thread(target=self._run, name="radiolack-server", daemon=True)
        self._ready = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_requested: asyncio.Event | None = None
        self._error: BaseException | None = None
        # Made in the server's loop before it is ready, and used only there.
        self._engine: Engine | None = None
        self._access: RemoteAccess | None = None
        self._remote: RemoteListener | None = None

    def __enter__(self) -> LocalServer:
        self.start()
        return self

    def __exit__(self, *exc_info) -> None:
        self.stop()

    def start(self) -> None:
        """Start serving; on failure, release the port and raise."""
        self._thread.start()
        started = self._ready.wait(_START_TIMEOUT_S)
        if started and self._error is None:
            return
        self.stop()
        if self._error is not None:
            raise self._error
        raise RuntimeError("the web server did not start in time")

    def stop(self) -> None:
        """Stop serving and release the ports. Safe to call more than once."""
        loop, stop_requested = self._loop, self._stop_requested
        if loop is not None and stop_requested is not None and self._thread.is_alive():
            try:
                loop.call_soon_threadsafe(stop_requested.set)
            except RuntimeError:  # The loop has just closed.
                pass
        if self._thread.is_alive():
            self._thread.join(_STOP_TIMEOUT_S)
        self._sock.close()

    def turn_on_remote(self, port: int | None = None) -> dict[str, Any]:
        """Turn remote access on, as this computer's interface does in
        Settings, on ``port`` if given, which it keeps for the next turn-ons
        as Settings would, and wait until it listens or cannot. Returns the
        remote access state that this computer's interfaces get
        (RemoteAccess.describe): ``on`` says which, and ``problem`` why not.
        Raises ValueError for a port that remote access refuses, and
        TimeoutError when turning on takes too long."""
        loop, access, remote = self._loop, self._access, self._remote
        if loop is None or access is None or remote is None:
            raise RuntimeError("the server is not running")

        async def turn_on() -> dict[str, Any]:
            if port is not None:
                access.set_port(port)
            await remote.turn_on()
            return access.describe()

        future = asyncio.run_coroutine_threadsafe(turn_on(), loop)
        try:
            return future.result(_REMOTE_START_TIMEOUT_S)
        except TimeoutError:
            future.cancel()
            raise

    def start_scan(self, scan: str) -> None:
        """Start ``scan``, "memory" or "sweep", given at start, on the
        engine's radio, as Radio.start_given_scan does: it goes on without
        any interface. Raises ValueError, saying why, when it cannot start, and TimeoutError
        when the server does not answer in time."""
        loop, engine = self._loop, self._engine
        if loop is None or engine is None:
            raise RuntimeError("the server is not running")

        async def start() -> None:
            engine.radios[0].start_given_scan(scan)

        future = asyncio.run_coroutine_threadsafe(start(), loop)
        try:
            future.result(_START_TIMEOUT_S)
        except TimeoutError:
            future.cancel()
            raise

    def start_plugin(self, plugin_id: str) -> None:
        """Start the plugin ``plugin_id``, given at start, on the engine's
        first radio, as Radio.start_given_plugin does: it goes on without
        any interface. Raises ValueError, saying why, when it cannot start,
        and TimeoutError when the server does not answer in time."""
        loop, engine = self._loop, self._engine
        if loop is None or engine is None:
            raise RuntimeError("the server is not running")

        async def start() -> None:
            engine.radios[0].start_given_plugin(plugin_id)

        future = asyncio.run_coroutine_threadsafe(start(), loop)
        try:
            future.result(_START_TIMEOUT_S)
        except TimeoutError:
            future.cancel()
            raise

    def turn_on_output(self, plugin_id: str, name: str, port: int | None) -> None:
        """Turn on a plugin's local output, given at start, on the engine's
        first radio, as Radio.turn_on_given_output does. Raises ValueError,
        saying why, when it cannot, and TimeoutError when the server does
        not answer in time."""
        loop, engine = self._loop, self._engine
        if loop is None or engine is None:
            raise RuntimeError("the server is not running")

        async def turn_on() -> None:
            engine.radios[0].turn_on_given_output(plugin_id, name, port)

        future = asyncio.run_coroutine_threadsafe(turn_on(), loop)
        try:
            future.result(_START_TIMEOUT_S)
        except TimeoutError:
            future.cancel()
            raise

    def power_antenna(self) -> None:
        """Turn the antenna power on for the receiver in use, given at start
        (cli's --bias-tee), as Radio.power_antenna does. Raises ValueError,
        saying why, for a source without it, and TimeoutError when the
        server does not answer in time."""
        loop, engine = self._loop, self._engine
        if loop is None or engine is None:
            raise RuntimeError("the server is not running")

        async def power() -> None:
            engine.radios[0].power_antenna()

        future = asyncio.run_coroutine_threadsafe(power(), loop)
        try:
            future.result(_START_TIMEOUT_S)
        except TimeoutError:
            future.cancel()
            raise

    def _run(self) -> None:
        try:
            asyncio.run(self._serve())
        except BaseException as error:  # Reported to the starting thread.
            self._error = error
        finally:
            self._ready.set()

    async def _serve(self) -> None:
        source = SyntheticBand() if self._source is None and self._sources is None else self._source
        access = RemoteAccess()
        engine = Engine(source, more_sources=self._more_sources, sources=self._sources, store=self._store,
                        updates=self._updates, remote=access, recordings=self._recordings, radio_processes=True)
        tiles = TileFetcher(self._tiles) if self._tiles is not None else None
        remote = RemoteListener(engine, access, self._remote_addresses, self._host, self._interface, tiles)
        self._engine, self._access, self._remote = engine, access, remote
        runner = web.AppRunner(create_app(self.port, engine, remote, self._interface, tiles), handle_signals=False)
        await runner.setup()
        try:
            await web.SockSite(runner, self._sock).start()
            self._stop_requested = asyncio.Event()
            self._loop = asyncio.get_running_loop()
            self._ready.set()
            await self._stop_requested.wait()
        finally:
            engine.close()      # ends the streams, so that no client holds up the shutdown
            await remote.close()
            await runner.cleanup()
            if tiles is not None:
                await tiles.close()
