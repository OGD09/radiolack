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

A UDP output (``core.UDP``), such as FT8 and WSPR's WSJT-X, listens on
nothing: a ``DatagramSender`` sends its datagrams from a port of its own
on 127.0.0.1 to the port chosen on 127.0.0.1, where a program may listen,
as WSJT-X sends its network messages, and reads what that program sends
back, its session (``core.DatagramSession``) writing and reading them.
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

HOST = "127.0.0.1"              # the outputs listen, and send, there alone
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


class DatagramSender:
    """One UDP output of the plugin named ``plugin_name`` (``core.UDP``),
    of the radio ``radio``, which sends datagrams from a port of its own on
    ``HOST`` to ``HOST`` and ``port``, where a program may listen, on
    ``loop``: its session (``core.DatagramSession``), made as it opens,
    writes a block's frames, the datagrams sent every ``pulse_s`` and
    those of its close, and reads what that program sends back.

    The address is ``HOST`` alone, never another, and the socket is
    connected to it, so that the system hands it only what comes from that
    port of ``HOST``; a datagram from elsewhere is left unread all the
    same. A datagram sent while nothing listens, which the system answers
    with a refusal, or that the system cannot take, is lost without a
    word, the plugin decoding on; one that would let more than
    ``CLIENT_BUFFER_BYTES`` wait is dropped likewise. Each datagram read,
    64 KiB at most as UDP's are, goes to the session alone, nothing kept
    of it here; one that the session refuses or fails on is left, counted
    and logged at most once every ``DROPS_REPORT_S``, never its content. ``port`` is the one it sends
    to once open; ``why`` says why it does not send, or is None."""

    def __init__(self, plugin_name: str, output: LocalOutput, port: int, loop: asyncio.AbstractEventLoop,
                 on_change: Callable[[], None], *, radio: int, clock: Callable[[], float] = time.monotonic) -> None:
        assert output.session is not None       # a UDP output's, LocalOutput checks
        self.name = f"{plugin_name}'s {output.label} output"
        self._loop = loop
        self._on_change = on_change
        self._clock = clock
        self._session = output.session(radio)
        self._transport: asyncio.DatagramTransport | None = None
        self._starting: asyncio.Task[Any] | None = None
        self._pulsing: asyncio.TimerHandle | None = None
        self._closed = False
        self._malformed = 0             # datagrams left unread since the latest line
        self._logged = -math.inf
        self.wanted = False             # true while it sends: read from the plugin's thread
        self.port: int | None = None
        self.why: str | None = None
        self.clients = 0                # a listener's count, which datagrams do not know
        self._open(port)

    @property
    def listening(self) -> bool:
        return self.port is not None

    def _open(self, port: int) -> None:
        if port == 0:       # which a listener takes for any free port
            self.why = "port 0 names no program: choose the port that the program listens on"
            log.warning("%s cannot send: %s", self.name, self.why)
            return
        sending = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sending.bind((HOST, 0))
            sending.connect((HOST, port))
            sending.setblocking(False)
        except OSError as error:
            sending.close()
            self.why = send_refused(port, error)
            log.warning("%s cannot send: %s", self.name, self.why)
            return
        self.port = port
        self.wanted = True
        self._starting = self._loop.create_task(self._start(sending))

    async def _start(self, sending: socket.socket) -> None:
        try:
            transport, _ = await self._loop.create_datagram_endpoint(lambda: _Datagrams(self), sock=sending)
        except OSError as error:
            sending.close()
            self.port, self.why, self.wanted = None, send_refused(0, error), False
            log.warning("%s cannot send: %s", self.name, self.why)
            self._on_change()
            return
        self._transport = transport
        if self._closed:
            transport.close()
            return
        self._pulsing = self._loop.call_later(self._session.pulse_s, self._pulse)

    def _send(self, datagrams: list[bytes]) -> None:
        transport = self._transport
        if transport is None or transport.is_closing():
            return
        for datagram in datagrams:
            if transport.get_write_buffer_size() + len(datagram) > CLIENT_BUFFER_BYTES:
                continue
            transport.sendto(datagram)      # a refusal reaches error_received, which keeps silent

    def put(self, frames: Any) -> None:
        """Send the datagrams of a block's frames, on the loop."""
        if self._closed:
            return
        self._send(self._session.frames(frames))

    def _pulse(self) -> None:
        if self._closed:
            return
        self._send(self._session.pulse())
        self._pulsing = self._loop.call_later(self._session.pulse_s, self._pulse)

    def received(self, data: bytes, address: Any) -> None:
        """A datagram that a program sent back, which the session takes; one
        that it refuses or fails on left unread, counted and logged."""
        if self._closed or not (isinstance(address, tuple) and address[:1] == (HOST,)):
            return
        try:
            taken = self._session.receive(data)
        except Exception:
            taken = False
        if taken is False:
            self._malformed += 1
            self._report()

    def _report(self, flush: bool = False) -> None:
        """Log the datagrams left unread since the latest line, at most once
        every ``DROPS_REPORT_S``, or at once when ``flush``."""
        now = self._clock()
        if not self._malformed or not (flush or now - self._logged >= DROPS_REPORT_S):
            return
        log.warning("%s left %d datagram%s unread that it could not read", self.name, self._malformed,
                    "" if self._malformed == 1 else "s")
        self._malformed = 0
        self._logged = now

    def close(self) -> None:
        """Send the session's last datagrams and stop sending. Safe to
        repeat."""
        if self._closed:
            return
        if self._transport is not None:
            self._send(self._session.close())
        self._closed = True
        self.wanted = False
        self._report(flush=True)
        if self._pulsing is not None:
            self._pulsing.cancel()
        if self._transport is not None:
            self._transport.close()     # else _start closes it once made
        self.port = None


class _Datagrams(asyncio.DatagramProtocol):
    """A UDP output's socket: what comes in goes to its sender, and the
    system's refusals, a datagram sent while nothing listens, are silent."""

    def __init__(self, sender: DatagramSender) -> None:
        self._sender = sender

    def datagram_received(self, data: bytes, addr: Any) -> None:
        self._sender.received(data, addr)

    def error_received(self, exc: Exception) -> None:
        pass


def send_refused(port: int, error: OSError) -> str:
    """Why a UDP output cannot send to ``port``, as its state says it."""
    where = f"{HOST}:{port}" if port else HOST
    return f"cannot send to {where}: {error.strerror or error}"


def port_refused(port: int, error: OSError) -> str:
    """Why an output cannot listen on ``port``, as its state says it."""
    where = f"{HOST}:{port}" if port else HOST
    if error.errno == errno.EADDRINUSE:
        return f"port {port} is in use by another program: decoding goes on without this output"
    if error.errno == errno.EACCES:
        return f"the system refuses port {port}: choose one from 1024 up"
    return f"cannot listen on {where}: {error.strerror or error}"
