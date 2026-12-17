"""A plugin's local outputs (docs/design/plugins.md, Local outputs): the
frames it decodes, served on 127.0.0.1 alone, in a standard format, to
the programs that read them there, such as the feeders of the sites that
gather ADS-B, which Radiolack never reaches itself.

A plugin declares each output (``core.LocalOutput``): its name, the
format's, its label and its default port, how a block's frames are
written in it, and what becomes of the bytes that a client sends. An
``OutputListener`` serves one output of one plugin: a TCP listener on
127.0.0.1 and the port chosen, on the radio's event loop, while the output
is on and its plugin runs or waits.

The plugin's thread writes a block's frames in the format only while a
client listens (``wanted``), and hands the bytes to the event loop
(``put``), which writes them to every client. Each client gets
``CLIENT_BUFFER_BYTES`` at most waiting to be sent: one that does not take
them in time is closed, never the decoder slowed; the clients closed so
are logged at most once a minute. An output serves ``MAX_CLIENTS`` at
once: the next is closed as it connects, logged likewise, so that no
program spends the process's file descriptors. A port that another program holds, or
that the system refuses, leaves the output off with the reason
(``why``), and the plugin goes on decoding.

Each client that connects gets a connection of its own from the output's
``connect``, given the radio's id (``core.OutputConnection``), which
takes every read of what the client sends, a frame possibly cut across
reads, and is closed once when the client goes, however it goes: by
itself, closed for not keeping
up, for a read that its connection refuses (``receive`` returning False)
or fails on, or with the listener; the clients closed for a refused
read are logged at most once a minute too. The core keeps none of what
clients send: each read goes straight to the connection, the kernel
holding the rest, so the 64 KiB bound on a client's unread bytes that
docs/design/outputs-and-transmit.md names is enforced by the connection,
APRS's KISS connection refusing a read past 64 KiB pending or a frame
past 1 KiB, never here. The default connection
discards (``core.Discard``); a format that carries frames to transmit,
such as KISS's, hands them to ``transmit.request``, which refuses them
while transmission is not enabled (docs/design/outputs-and-transmit.md,
The seam).
"""

from __future__ import annotations

import asyncio
import errno
import logging
import math
import socket
import time
from collections.abc import Callable
from typing import Any

from .core import LocalOutput, OutputConnection

log = logging.getLogger(__name__)

HOST = "127.0.0.1"              # the outputs listen there alone
CLIENT_BUFFER_BYTES = 256 * 1024    # a client that lets more wait is closed
MAX_CLIENTS = 16                # an output's clients at once: the next is closed as it connects
DROPS_REPORT_S = 60.0           # the clients closed for that are logged at most this often


class OutputListener:
    """One output of the plugin named ``plugin_name``, as the log names
    it, of the radio ``radio``, listening on ``HOST`` and ``port``, 0 for
    any free port, on ``loop`` (module docstring). ``on_change`` is called
    on the loop when its clients come or go. ``port`` is the one it
    listens on once listening; ``why`` says why it does not listen, or is
    None."""

    def __init__(self, plugin_name: str, output: LocalOutput, port: int, loop: asyncio.AbstractEventLoop,
                 on_change: Callable[[], None], *, radio: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.name = f"{plugin_name}'s {output.label} output"
        self._output = output
        self._radio = radio
        self._loop = loop
        self._on_change = on_change
        self._clock = clock
        self._clients: set[_Client] = set()
        self._server: asyncio.AbstractServer | None = None
        self._starting: asyncio.Task[Any] | None = None
        self._closed = False
        self._dropped = 0               # clients closed for not keeping up since the latest line
        self._refused = 0               # clients closed for a refused read since the latest line
        self._turned_away = 0           # clients closed beyond MAX_CLIENTS since the latest line
        self._logged = -math.inf
        self.wanted = False             # whether a client listens: read from the plugin's thread
        self.port: int | None = None
        self.why: str | None = None
        self._open(port)

    @property
    def listening(self) -> bool:
        return self.port is not None

    @property
    def clients(self) -> int:
        return len(self._clients)

    def _open(self, port: int) -> None:
        listening = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listening.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listening.bind((HOST, port))
            listening.listen(16)
            listening.setblocking(False)
        except OSError as error:
            listening.close()
            self.why = port_refused(port, error)
            log.warning("%s cannot listen: %s", self.name, self.why)
            return
        self.port = listening.getsockname()[1]
        self._starting = self._loop.create_task(self._serve(listening))

    async def _serve(self, listening: socket.socket) -> None:
        try:
            self._server = await self._loop.create_server(lambda: _Client(self), sock=listening)
        except OSError as error:
            listening.close()
            self.port, self.why = None, port_refused(0, error)
            log.warning("%s cannot listen: %s", self.name, self.why)
            self._on_change()
        if self._closed and self._server is not None:
            self._server.close()

    def put(self, data: bytes) -> None:
        """Write ``data`` to every client, on the loop: one that already lets
        ``CLIENT_BUFFER_BYTES`` wait is closed instead."""
        if self._closed or not data:
            return
        for client in list(self._clients):
            transport = client.transport
            if transport is None or transport.is_closing():
                continue
            if transport.get_write_buffer_size() + len(data) > CLIENT_BUFFER_BYTES:
                transport.abort()
                self._dropped += 1
                self._report()
                continue
            transport.write(data)

    def received(self, client: _Client, data: bytes) -> None:
        """What a client sent, which its connection takes; a client whose
        bytes its connection refuses, or fails on, is closed."""
        if client.connection is None:
            return
        try:
            taken = client.connection.receive(data)
        except Exception:
            log.exception("%s closed a client: what it sent could not be handled", self.name)
            client.abort()
            return
        if taken is False:
            client.abort()
            self._refused += 1
            self._report()

    def _joined(self, client: _Client) -> None:
        if self._closed:        # accepted as the listener closed
            client.abort()
            return
        if len(self._clients) >= MAX_CLIENTS:
            client.abort()
            self._turned_away += 1
            self._report()
            return
        try:
            client.connection = self._output.connect(self._radio)
        except Exception:
            log.exception("%s closed a client: its connection could not be made", self.name)
            client.abort()
            return
        self._clients.add(client)
        self.wanted = True
        self._on_change()

    def _left(self, client: _Client) -> None:
        if client in self._clients:
            self._clients.discard(client)
            self.wanted = bool(self._clients)
            if not self._closed:
                self._on_change()

    def _report(self, flush: bool = False) -> None:
        """Log the clients closed since the latest line, for not keeping up,
        for a refused read and beyond ``MAX_CLIENTS``, at most once every
        ``DROPS_REPORT_S``, or at once when ``flush``."""
        now = self._clock()
        if not (self._dropped or self._refused or self._turned_away) or not (
                flush or now - self._logged >= DROPS_REPORT_S):
            return
        if self._dropped:
            log.warning("%s closed %d client%s that did not keep up", self.name, self._dropped,
                        "" if self._dropped == 1 else "s")
        if self._refused:
            log.warning("%s closed %d client%s whose bytes it refused", self.name, self._refused,
                        "" if self._refused == 1 else "s")
        if self._turned_away:
            log.warning("%s closed %d client%s beyond its %d", self.name, self._turned_away,
                        "" if self._turned_away == 1 else "s", MAX_CLIENTS)
        self._dropped = self._refused = self._turned_away = 0
        self._logged = now

    def close(self) -> None:
        """Stop listening and close every client. Safe to repeat."""
        if self._closed:
            return
        self._closed = True
        self.wanted = False
        self._report(flush=True)
        if self._server is not None:
            self._server.close()        # else _serve closes it once made
        for client in list(self._clients):
            client.abort()
        self._clients.clear()
        self.port = None


class _Client(asyncio.Protocol):
    """One client of an output, with the connection that takes its bytes,
    closed once when it goes."""

    def __init__(self, listener: OutputListener) -> None:
        self._listener = listener
        self.transport: asyncio.Transport | None = None
        self.connection: OutputConnection | None = None

    def abort(self) -> None:
        if self.transport is not None:
            self.transport.abort()

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        assert isinstance(transport, asyncio.Transport)
        self.transport = transport
        self._listener._joined(self)

    def data_received(self, data: bytes) -> None:
        self._listener.received(self, data)

    def connection_lost(self, exc: Exception | None) -> None:
        connection, self.connection = self.connection, None
        if connection is not None:
            try:
                connection.close()
            except Exception:
                log.exception("%s: a client's connection failed to close", self._listener.name)
        self._listener._left(self)


def port_refused(port: int, error: OSError) -> str:
    """Why an output cannot listen on ``port``, as its state says it."""
    where = f"{HOST}:{port}" if port else HOST
    if error.errno == errno.EADDRINUSE:
        return f"port {port} is in use by another program: decoding goes on without this output"
    if error.errno == errno.EACCES:
        return f"the system refuses port {port}: choose one from 1024 up"
    return f"cannot listen on {where}: {error.strerror or error}"
