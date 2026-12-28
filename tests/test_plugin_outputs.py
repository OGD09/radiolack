"""A plugin's local outputs (radiolack.plugins.outputs, core.py, host.py):
the listener on 127.0.0.1 and its clients, real sockets on ports that the
system chooses, each client's bounded buffer, what clients send, a port
already taken; then the outputs in their radio, off at first, turned on
and off, listening while their plugin runs, refused to a remote client,
saved with the radio's plugins. Never a fixed port: every output is asked
port 0."""

from __future__ import annotations

import asyncio
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from radiolack.engine import Engine
from radiolack.plugins import PLUGINS as PLUGINS_SHIPPED, core, outputs
from radiolack.plugins.core import LocalOutput
from radiolack.plugins.outputs import CLIENT_BUFFER_BYTES, HOST, MAX_CLIENTS, DatagramSender, OutputListener
from radiolack.store import SETTINGS_FILE, Store
from tests import probe_plugins
from tests.fakes import FakeSource
from tests.test_engine import eventually
from tests.test_plugins_radio import plugin_entry

WAIT_S = 10.0
PLUGINS = (*probe_plugins.NAMES, "tests.probe_plugins:OUTPUTTING", "tests.probe_plugins:BAD_OUTPUT",
           "tests.probe_plugins:SENDING")


async def read_lines(reader: asyncio.StreamReader, count: int) -> list[str]:
    return [(await asyncio.wait_for(reader.readline(), WAIT_S)).decode() for _ in range(count)]


class Lines:
    """A client's connection that reads lines, ``\n``-terminated, however
    the reads cut them, into ``received``, refuses a line "refuse", and
    counts its closes."""

    def __init__(self, received: list[bytes], fail: bool = False) -> None:
        self.received = received
        self.fail = fail
        self.pending = b""
        self.closes = 0

    def receive(self, data: bytes) -> bool:
        if self.fail:
            raise ValueError("no")
        self.pending += data
        *whole, self.pending = self.pending.split(b"\n")
        self.received.extend(whole)
        return b"refuse" not in whole

    def close(self) -> None:
        self.closes += 1


class ListenerTest(unittest.IsolatedAsyncioTestCase):
    """One output's listener, on the test's event loop."""

    async def asyncSetUp(self):
        self.received: list[bytes] = []
        self.connections: list[Lines] = []
        self.changes = 0

    def lines(self, radio: int) -> Lines:
        """A connection of the tests' own, which reads lines and records
        its close."""
        self.assertEqual(radio, 3)
        connection = Lines(self.received)
        self.connections.append(connection)
        return connection

    def listener(self, port: int = 0, connect=None, **options) -> OutputListener:
        output = LocalOutput("text", "Text", 30101, lambda frames: b"", *(() if connect is None else (connect,)))
        listener = OutputListener("probe", output, port, asyncio.get_running_loop(), self.changed, radio=3,
                                  **options)
        self.addCleanup(listener.close)
        return listener

    def changed(self) -> None:
        self.changes += 1

    async def connected(self, listener: OutputListener, clients: int = 1):
        await eventually(lambda: listener.listening)
        reader, writer = await asyncio.open_connection(HOST, listener.port)
        self.addCleanup(writer.close)
        await eventually(lambda: listener.clients == clients)
        return reader, writer

    async def test_listens_on_127_0_0_1_and_writes_to_every_client(self):
        listener = self.listener()
        self.assertFalse(listener.wanted)       # nobody yet: the plugin writes nothing
        first, _ = await self.connected(listener)
        second, _ = await self.connected(listener, 2)
        self.assertTrue(listener.wanted)
        self.assertGreaterEqual(self.changes, 2)
        listener.put(b"one\n")
        listener.put(b"two\n")
        self.assertEqual(await read_lines(first, 2), ["one\n", "two\n"])
        self.assertEqual(await read_lines(second, 2), ["one\n", "two\n"])
        # Bound to the loopback address alone.
        self.assertEqual(listener._server.sockets[0].getsockname()[0], HOST)

    async def test_a_client_that_leaves_is_forgotten(self):
        listener = self.listener()
        _, writer = await self.connected(listener)
        writer.close()
        await eventually(lambda: listener.clients == 0)
        self.assertFalse(listener.wanted)
        listener.put(b"nobody\n")       # nobody to write to

    async def test_a_client_that_does_not_keep_up_is_closed_and_logged_at_most_once_a_minute(self):
        now = [0.0]
        listener = self.listener(connect=self.lines, clock=lambda: now[0])
        slow = []
        for _ in range(2):
            client = socket.socket()
            client.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            client.connect((HOST, (await self._port(listener))))
            self.addCleanup(client.close)
            slow.append(client)
        await eventually(lambda: listener.clients == 2)
        reader, _ = await self.connected(listener, 3)      # one that reads
        # The slow clients' connections send little at once, so that what waits shows soon.
        slow_ports = {client.getsockname()[1] for client in slow}
        for client in listener._clients:
            if client.transport.get_extra_info("peername")[1] in slow_ports:
                client.transport.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        chunk = b"x" * 65536
        with self.assertLogs("radiolack.plugins.outputs", "WARNING") as logged:
            for _ in range(4 * CLIENT_BUFFER_BYTES // len(chunk)):
                listener.put(chunk)
                await reader.readexactly(len(chunk))     # the one that reads takes everything
                await asyncio.sleep(0)
            await eventually(lambda: listener.clients == 1)
        self.assertEqual(len(logged.records), 1)
        self.assertIn("closed 1 client that did not keep up", logged.output[0])
        # Each dropped client's connection closed once, the reader's open.
        await eventually(lambda: sorted(connection.closes for connection in self.connections) == [0, 1, 1])
        # The second, within the minute, waits for the next line.
        now[0] = 61.0
        with self.assertLogs("radiolack.plugins.outputs", "WARNING") as logged:
            listener.close()
        self.assertIn("closed 1 client", logged.output[0])

    async def test_clients_beyond_the_most_are_closed_as_they_connect_and_logged(self):
        listener = self.listener(connect=self.lines)
        kept = [await self.connected(listener, count) for count in range(1, MAX_CLIENTS + 1)]
        with self.assertLogs("radiolack.plugins.outputs", "WARNING") as logged:
            extra, extra_writer = await asyncio.open_connection(HOST, listener.port)
            self.addCleanup(extra_writer.close)
            self.assertEqual(await extra.read(), b"")       # closed at once, before any line
        self.assertEqual(len(logged.records), 1)
        self.assertIn(f"closed 1 client beyond its {MAX_CLIENTS}", logged.output[0])
        self.assertEqual((listener.clients, len(self.connections)), (MAX_CLIENTS, MAX_CLIENTS))
        listener.put(b"one\n")
        for reader, _ in kept:
            self.assertEqual(await read_lines(reader, 1), ["one\n"])
        # One that leaves makes room for another.
        kept[0][1].close()
        await eventually(lambda: listener.clients == MAX_CLIENTS - 1)
        await self.connected(listener, MAX_CLIENTS)

    async def _port(self, listener: OutputListener) -> int:
        await eventually(lambda: listener.listening)
        assert listener.port is not None
        return listener.port

    async def test_each_client_has_its_connection_which_reads_frames_cut_across_reads(self):
        listener = self.listener(connect=self.lines)
        _, first = await self.connected(listener)
        _, second = await self.connected(listener, 2)
        self.assertEqual(len(self.connections), 2)
        # A frame cut across two reads, another client's whole frame between them.
        first.write(b"fra")
        await first.drain()
        await asyncio.sleep(0.05)
        second.write(b"other\n")
        await eventually(lambda: self.received == [b"other"])
        first.write(b"me\n")
        await eventually(lambda: self.received == [b"other", b"frame"])
        # Each connection closed once as its client goes.
        first.close()
        await eventually(lambda: listener.clients == 1)
        self.assertEqual(sorted(connection.closes for connection in self.connections), [0, 1])
        listener.close()
        await eventually(lambda: all(connection.closes == 1 for connection in self.connections))

    async def test_a_client_whose_bytes_its_connection_refuses_is_closed_alone_and_logged(self):
        now = [0.0]
        listener = self.listener(connect=self.lines, clock=lambda: now[0])
        reader, refused = await self.connected(listener)
        kept_reader, kept = await self.connected(listener, 2)
        with self.assertLogs("radiolack.plugins.outputs", "WARNING") as logged:
            refused.write(b"refuse\n")
            self.assertEqual(await asyncio.wait_for(reader.read(), WAIT_S), b"")
            await eventually(lambda: listener.clients == 1)
        self.assertEqual(logged.output, ["WARNING:radiolack.plugins.outputs:probe's Text output closed 1 client "
                                         "whose bytes it refused"])
        self.assertEqual(sorted(connection.closes for connection in self.connections), [0, 1])
        # The other client still sends and is still served.
        kept.write(b"fine\n")
        await eventually(lambda: self.received[-1:] == [b"fine"])
        listener.put(b"served\n")
        self.assertEqual(await read_lines(kept_reader, 1), ["served\n"])
        # Two more within the minute: one line, with their count, once the minute is up.
        for _ in range(2):
            more_reader, more = await self.connected(listener, 2)
            more.write(b"refuse\n")
            self.assertEqual(await asyncio.wait_for(more_reader.read(), WAIT_S), b"")
            await eventually(lambda: listener.clients == 1)
        now[0] = 61.0
        with self.assertLogs("radiolack.plugins.outputs", "WARNING") as logged:
            listener.close()
        self.assertEqual(len(logged.records), 1)
        self.assertIn("closed 2 clients whose bytes it refused", logged.output[0])

    def test_the_default_connection_takes_everything(self):
        self.assertIs(core.discard(1).receive(b"anything"), True)

    async def test_by_default_what_clients_send_is_discarded(self):
        discarding = self.listener()
        reader, writer = await self.connected(discarding)
        writer.write(b"anything")
        await writer.drain()
        discarding.put(b"still served\n")
        self.assertEqual(await read_lines(reader, 1), ["still served\n"])

    async def test_a_client_whose_bytes_its_connection_fails_on_is_closed_and_its_connection_too(self):
        failing = Lines([], fail=True)
        listener = self.listener(connect=lambda radio: failing)
        reader, writer = await self.connected(listener)
        with self.assertLogs("radiolack.plugins.outputs", "ERROR"):
            writer.write(b"x")
            await eventually(lambda: listener.clients == 0)
        self.assertEqual(await asyncio.wait_for(reader.read(), WAIT_S), b"")
        self.assertEqual(failing.closes, 1)

    async def test_a_connection_that_cannot_be_made_closes_its_client_alone(self):
        def refuse(radio):
            raise RuntimeError("no")
        listener = self.listener(connect=refuse)
        await eventually(lambda: listener.listening)
        with self.assertLogs("radiolack.plugins.outputs", "ERROR"):
            reader, writer = await asyncio.open_connection(HOST, listener.port)
            self.addCleanup(writer.close)
            self.assertEqual(await asyncio.wait_for(reader.read(), WAIT_S), b"")
        self.assertEqual((listener.clients, listener.listening), (0, True))

    @unittest.skipUnless(Path("/proc/net/tcp").exists(), "Linux's table of sockets")
    async def test_it_listens_on_127_0_0_1_alone(self):
        listener = self.listener()
        port = await self._port(listener)
        self.assertEqual(HOST, "127.0.0.1")
        # Another loopback address of Linux reaches nothing on that port.
        with self.assertRaises(OSError):
            await asyncio.wait_for(asyncio.open_connection("127.0.0.2", port), WAIT_S)
        # Nothing listens on that port but 127.0.0.1's socket.
        listening = [line.split() for line in Path("/proc/net/tcp").read_text().splitlines()[1:]
                     if line.split()[3] == "0A" and int(line.split()[1].split(":")[1], 16) == port]
        self.assertEqual([fields[1] for fields in listening], [f"0100007F:{port:04X}"])
        self.assertFalse(any(int(line.split()[1].split(":")[-1], 16) == port and line.split()[3] == "0A"
                             for line in Path("/proc/net/tcp6").read_text().splitlines()[1:]))

    async def test_a_port_already_taken_says_so_and_listens_nowhere(self):
        taken = socket.socket()
        self.addCleanup(taken.close)
        taken.bind((HOST, 0))
        taken.listen()
        port = taken.getsockname()[1]
        with self.assertLogs("radiolack.plugins.outputs", "WARNING"):
            listener = self.listener(port)
        self.assertFalse(listener.listening)
        self.assertEqual(listener.why, f"port {port} is in use by another program: "
                                       "decoding goes on without this output")
        listener.put(b"nowhere")

    async def test_closing_ends_every_client_and_stops_listening(self):
        listener = self.listener()
        reader, _ = await self.connected(listener)
        port = listener.port
        listener.close()
        self.assertEqual(await asyncio.wait_for(reader.read(), WAIT_S), b"")
        self.assertFalse(listener.listening)
        await asyncio.sleep(0.05)
        with self.assertRaises(OSError):
            await asyncio.open_connection(HOST, port)
        listener.close()        # safe to repeat

    def test_the_reasons_a_port_is_refused(self):
        self.assertIn("choose one from 1024 up", outputs.port_refused(80, PermissionError(13, "denied")))
        self.assertEqual(outputs.port_refused(0, OSError(99, "Cannot assign")),
                         "cannot listen on 127.0.0.1: Cannot assign")


class Program:
    """A program of the tests' own that listens for a UDP output's
    datagrams on 127.0.0.1, on a port that the system chooses."""

    def __init__(self, test: unittest.TestCase) -> None:
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        test.addCleanup(self.socket.close)
        self.socket.bind((HOST, 0))
        self.socket.setblocking(False)
        self.port = self.socket.getsockname()[1]

    async def datagram(self) -> tuple[bytes, tuple[str, int]]:
        loop = asyncio.get_running_loop()
        return await asyncio.wait_for(loop.sock_recvfrom(self.socket, 65536), WAIT_S)

    async def until(self, wanted: bytes) -> tuple[str, int]:
        """Read datagrams until ``wanted``; where it came from."""
        while True:
            data, address = await self.datagram()
            if data == wanted:
                return address


class DatagramSenderTest(unittest.IsolatedAsyncioTestCase):
    """One UDP output's sender, on the test's event loop, sending to a
    program of the tests' own: never a fixed port."""

    async def asyncSetUp(self):
        self.changes = 0
        self.sessions: list[probe_plugins.Datagrams] = []
        probe_plugins.DATAGRAMS_IN.clear()

    def session(self, radio: int) -> probe_plugins.Datagrams:
        made = probe_plugins.Datagrams(radio)
        self.sessions.append(made)
        return made

    def sender(self, port: int, **options) -> DatagramSender:
        output = LocalOutput("datagrams", "Datagrams", 30104, kind=core.UDP, session=self.session)
        sender = DatagramSender("probe", output, port, asyncio.get_running_loop(), self.changed, radio=3, **options)
        self.addCleanup(sender.close)
        return sender

    def changed(self) -> None:
        self.changes += 1

    async def test_sends_from_127_0_0_1_to_its_port_pulses_and_says_goodbye(self):
        program = Program(self)
        sender = self.sender(program.port)
        self.assertEqual((sender.port, sender.why, sender.clients, sender.wanted), (program.port, None, 0, True))
        self.assertEqual([session.radio for session in self.sessions], [3])
        await eventually(lambda: sender._transport is not None)
        sender.put((1, 2))
        self.assertEqual((await program.datagram())[0], b"block 1")
        data, address = await program.datagram()
        self.assertEqual((data, address[0]), (b"block 2", HOST))
        await program.until(b"pulse")
        await program.until(b"pulse")       # again, every pulse_s
        sender.close()
        await program.until(b"bye")
        self.assertEqual((sender.port, sender.wanted), (None, False))
        sender.put((3,))                    # closed: nothing more
        sender.close()                      # twice is fine
        with self.assertRaises(TimeoutError):
            while True:
                data, _ = await asyncio.wait_for(program.datagram(), 0.3)
                self.assertNotEqual(data, b"block 3")

    async def test_reads_what_its_program_sends_back_and_logs_the_malformed_at_most_once_a_minute(self):
        now = [0.0]
        program = Program(self)
        sender = self.sender(program.port, clock=lambda: now[0])
        await eventually(lambda: sender._transport is not None)
        sender.put((1,))
        _, address = await program.datagram()
        with self.assertLogs("radiolack.plugins.outputs", "WARNING") as logged:
            for data in (b"hello", b"bad", b"bad", b"again"):
                program.socket.sendto(data, address)
            await eventually(lambda: len(probe_plugins.DATAGRAMS_IN) == 4)
        self.assertEqual(probe_plugins.DATAGRAMS_IN, [b"hello", b"bad", b"bad", b"again"])
        self.assertEqual(len(logged.records), 1)
        self.assertIn("left 1 datagram unread", logged.output[0])
        self.assertNotIn("bad", logged.output[0])       # never what it said
        # The second, within the minute, waits for the next line, which the close writes.
        now[0] = 30.0
        with self.assertLogs("radiolack.plugins.outputs", "WARNING") as logged:
            sender.close()
        self.assertIn("left 1 datagram unread", logged.output[0])

    async def test_a_session_that_fails_on_a_datagram_leaves_it_unread(self):
        program = Program(self)
        sender = self.sender(program.port)
        await eventually(lambda: sender._transport is not None)
        sender.put((1,))
        _, address = await program.datagram()
        self.sessions[0].receive = mock.Mock(side_effect=ValueError("no"))
        with self.assertLogs("radiolack.plugins.outputs", "WARNING") as logged:
            program.socket.sendto(b"anything", address)
            await eventually(lambda: self.sessions[0].receive.called)
        self.assertIn("left 1 datagram unread", logged.output[0])
        sender.put((2,))                    # and it goes on
        await program.until(b"block 2")

    async def test_reads_nothing_from_another_port(self):
        program = Program(self)
        sender = self.sender(program.port)
        await eventually(lambda: sender._transport is not None)
        sender.put((1,))
        _, address = await program.datagram()
        stranger = Program(self)
        stranger.socket.sendto(b"from elsewhere", address)
        program.socket.sendto(b"from its program", address)
        await eventually(lambda: probe_plugins.DATAGRAMS_IN)
        await asyncio.sleep(0.1)
        self.assertEqual(probe_plugins.DATAGRAMS_IN, [b"from its program"])
        sender.received(b"forged", ("192.0.2.1", program.port))   # and one from another host, were it to come
        self.assertEqual(probe_plugins.DATAGRAMS_IN, [b"from its program"])

    async def test_nothing_listening_is_silent_and_it_goes_on(self):
        gone = Program(self)
        port = gone.port
        gone.socket.close()                 # nothing listens there now
        with self.assertNoLogs("radiolack.plugins.outputs"):
            sender = self.sender(port)
            await eventually(lambda: sender._transport is not None)
            for number in range(20):        # the system's refusals come back between them
                sender.put((number,))
                await asyncio.sleep(0.01)
            self.assertEqual((sender.port, sender.why, sender.wanted), (port, None, True))
            sender.close()

    async def test_port_0_names_no_program(self):
        with self.assertLogs("radiolack.plugins.outputs", "WARNING"):
            sender = self.sender(0)
        self.assertIsNone(sender.port)
        self.assertFalse(sender.wanted)
        self.assertIn("port 0 names no program", sender.why)
        sender.put((1,))                    # nothing to send it with
        sender.close()

    def test_the_host_is_127_0_0_1_written_alone(self):
        # The address is a constant, never a setting: no other is written in the module.
        source = Path(outputs.__file__).read_text(encoding="utf-8")
        self.assertEqual(HOST, "127.0.0.1")
        self.assertEqual(source.count('"127.0.0.1"'), 1)
        self.assertNotIn("SO_BROADCAST", source)
        self.assertNotIn("IP_MULTICAST", source)


class DeclarationTest(unittest.TestCase):
    def test_a_udp_output_takes_a_session_alone_and_a_tcp_one_a_write(self):
        session = probe_plugins.Datagrams
        self.assertEqual(LocalOutput("a", "A", 1, kind=core.UDP, session=session).describe(),
                         {"name": "a", "label": "A", "port": 1, "kind": "udp"})
        for options, message in (({"kind": core.UDP}, "a session alone"),
                                 ({"kind": core.UDP, "session": session, "write": _text}, "a session alone"),
                                 ({"kind": core.UDP, "session": session, "connect": probe_plugins._Collect},
                                  "a session alone"),
                                 ({}, "takes a write"),
                                 ({"write": _text, "session": session}, "takes a write"),
                                 ({"kind": "sctp", "write": _text}, "its kind is")):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, message):
                LocalOutput("a", "A", 1, **options)


def _text(frames) -> bytes:
    return b""


class ShippedOutputsTest(unittest.TestCase):
    def test_the_shipped_plugins_default_ports_are_each_their_own(self):
        declared = [(plugin.id, output.name, output.port)
                    for plugin in core.load_plugins(PLUGINS_SHIPPED).values() for output in plugin.outputs]
        self.assertEqual(sorted(declared), [("acars", "json", 8441), ("adsb", "avr", 30002), ("adsb", "beast", 30005),
                                            ("adsb", "sbs", 30003), ("ais", "json", 8435), ("ais", "nmea", 10110),
                                            ("aprs", "kiss", 8001), ("ft8", "json", 8438), ("ft8", "wsjtx", 2237),
                                            ("ism", "json", 8434), ("lora", "json", 8439), ("lora", "kiss", 8002),
                                            ("navtex", "json", 8440),
                                            ("pagers", "json", 8436), ("pagers", "multimonng", 8437)])
        ports = [port for _, _, port in declared]
        self.assertEqual(len(ports), len(set(ports)))
        # None on the ports that the tests and Radiolack's own listeners keep away from.
        self.assertFalse({1234, 1235, 7356, 8443} & set(ports))


class RadioOutputsTest(unittest.IsolatedAsyncioTestCase):
    """The outputs of a radio's plugins."""

    async def asyncSetUp(self):
        self.enterContext(mock.patch("radiolack.plugins.host.RESULTS_INTERVAL_S", 0.05))
        self.engine = Engine(FakeSource(), queue_size=4, plugins=PLUGINS)
        self.radio = self.engine.radios[0]
        self.task = asyncio.ensure_future(self.engine.run())
        probe_plugins.INBOUND.clear()
        probe_plugins.CONNECTED.clear()
        probe_plugins.DATAGRAMS_IN.clear()

    async def asyncTearDown(self):
        self.engine.close()
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    def outputs(self, plugin_id: str = "probe_outputs") -> dict[str, dict]:
        return {output["name"]: output for output in plugin_entry(self.radio.plugins_state(), plugin_id)["outputs"]}

    async def test_each_output_is_off_at_first_on_its_own_port(self):
        self.assertEqual(self.outputs(), {
            "text": {"name": "text", "on": False, "port": 30101, "listening": None, "clients": 0, "why": None},
            "upper": {"name": "upper", "on": False, "port": 30102, "listening": None, "clients": 0, "why": None}})
        self.assertEqual(plugin_entry(self.radio.plugins_state(), "probe")["outputs"], [])
        self.assertEqual(probe_plugins.OUTPUTTING.describe()["outputs"], [
            {"name": "text", "label": "Text", "port": 30101, "kind": "tcp"},
            {"name": "upper", "label": "Upper", "port": 30102, "kind": "tcp"}])

    async def test_an_output_on_listens_while_its_plugin_runs_and_serves_its_frames(self):
        self.radio.configure_plugin({"id": "probe_outputs", "outputs": {"text": {"on": True, "port": 0}}})
        self.assertIsNone(self.outputs()["text"]["listening"])     # its plugin does not run
        self.radio.configure_plugin({"id": "probe_outputs", "run": True})
        await eventually(lambda: self.outputs()["text"]["listening"])
        port = self.outputs()["text"]["listening"]
        self.assertIsNone(self.outputs()["upper"]["listening"])    # off
        reader, writer = await asyncio.open_connection(HOST, port)
        self.addCleanup(writer.close)
        await eventually(lambda: self.outputs()["text"]["clients"] == 1)
        lines = await read_lines(reader, 3)
        numbers = [int(line.split()[1]) for line in lines]
        self.assertTrue(all(line.startswith("block ") for line in lines))
        self.assertEqual(numbers, list(range(numbers[0], numbers[0] + 3)))
        # Stopping the plugin closes it, and the clients.
        self.radio.configure_plugin({"id": "probe_outputs", "run": False})
        self.assertIsNone(self.outputs()["text"]["listening"])
        self.assertTrue(self.outputs()["text"]["on"])
        await asyncio.wait_for(reader.read(), WAIT_S)
        with self.assertRaises(OSError):
            await asyncio.open_connection(HOST, port)

    async def test_a_udp_output_on_sends_its_frames_while_its_plugin_runs(self):
        program = Program(self)
        state = {output["name"]: output for output in plugin_entry(self.radio.plugins_state(),
                                                                    "probe_sending")["outputs"]}
        self.assertEqual(state["datagrams"], {"name": "datagrams", "on": False, "port": 30104, "listening": None,
                                              "clients": 0, "why": None})
        # Changed from this computer alone, as every output.
        with self.assertRaisesRegex(ValueError, "changed on this computer alone"):
            self.radio.configure_plugin({"id": "probe_sending", "outputs": {"datagrams": {"on": True}}},
                                        self.engine.subscribe(device="phone"))
        self.radio.configure_plugin({"id": "probe_sending", "run": True,
                                     "outputs": {"datagrams": {"on": True, "port": program.port}}})
        await eventually(lambda: self.outputs("probe_sending")["datagrams"]["listening"] == program.port)
        first, address = await program.datagram()
        self.assertTrue(first.startswith(b"block "), first)
        self.assertEqual(address[0], HOST)
        program.socket.sendto(b"back", address)
        await eventually(lambda: probe_plugins.DATAGRAMS_IN == [b"back"])
        self.radio.configure_plugin({"id": "probe_sending", "run": False})
        await program.until(b"bye")
        self.assertIsNone(self.outputs("probe_sending")["datagrams"]["listening"])

    async def test_turned_off_or_moved_while_its_plugin_runs(self):
        self.radio.configure_plugin({"id": "probe_outputs", "run": True,
                                     "outputs": {"upper": {"on": True, "port": 0}}})
        await eventually(lambda: self.outputs()["upper"]["listening"])
        reader, writer = await asyncio.open_connection(HOST, self.outputs()["upper"]["listening"])
        self.addCleanup(writer.close)
        self.assertTrue((await read_lines(reader, 1))[0].startswith("BLOCK "))
        writer.write(b"inbound bytes")
        await eventually(lambda: b"".join(probe_plugins.INBOUND) == b"inbound bytes")
        self.assertEqual(probe_plugins.CONNECTED, [self.radio.id])
        # A new port: listening there, its clients closed.
        taken = socket.socket()
        self.addCleanup(taken.close)
        taken.bind((HOST, 0))
        free = taken.getsockname()[1]
        taken.close()
        self.radio.configure_plugin({"id": "probe_outputs", "outputs": {"upper": {"port": free}}})
        await eventually(lambda: self.outputs()["upper"]["listening"] == free)
        await asyncio.wait_for(reader.read(), WAIT_S)
        self.radio.configure_plugin({"id": "probe_outputs", "outputs": {"upper": {"on": False}}})
        self.assertEqual(self.outputs()["upper"], {"name": "upper", "on": False, "port": free, "listening": None,
                                                   "clients": 0, "why": None})
        self.assertEqual(plugin_entry(self.radio.plugins_state(), "probe_outputs")["state"], "running")

    async def test_a_port_already_taken_leaves_the_plugin_decoding(self):
        taken = socket.socket()
        self.addCleanup(taken.close)
        taken.bind((HOST, 0))
        taken.listen()
        port = taken.getsockname()[1]
        with self.assertLogs("radiolack.plugins.outputs", "WARNING"):
            self.radio.configure_plugin({"id": "probe_outputs", "run": True,
                                         "outputs": {"text": {"on": True, "port": port}}})
        self.assertIsNone(self.outputs()["text"]["listening"])
        self.assertIn(f"port {port} is in use by another program", self.outputs()["text"]["why"])
        self.radio.configure_plugin({"results": ["probe_outputs"]}, self.engine.subscribe())
        await eventually(lambda: plugin_entry(self.radio.plugins_state(), "probe_outputs")["state"] == "running")

    async def test_a_remote_client_sees_them_but_does_not_change_them(self):
        remote = self.engine.subscribe(device="phone")
        with self.assertRaisesRegex(ValueError, "changed on this computer alone"):
            self.radio.configure_plugin({"id": "probe_outputs", "run": True,
                                         "outputs": {"text": {"on": True}}}, remote)
        self.assertFalse(self.outputs()["text"]["on"])
        self.assertEqual(plugin_entry(self.radio.plugins_state(), "probe_outputs")["state"], "off")
        local = self.engine.subscribe()
        self.radio.configure_plugin({"id": "probe_outputs", "outputs": {"text": {"on": True, "port": 0}}}, local)
        self.assertTrue(self.outputs()["text"]["on"])

    async def test_refusals_change_nothing(self):
        for changes, message in (
                ({"outputs": {"kiss": {"on": True}}}, "Outputting probe has no output kiss"),
                ({"outputs": {"text": {"on": "yes"}}}, "on or off: true or false"),
                ({"outputs": {"text": {"port": 70000}}}, "from 1 to 65535"),
                ({"outputs": {"text": {"port": True}}}, "from 1 to 65535"),
                ({"outputs": {"text": {"port": 3.5}}}, "from 1 to 65535"),
                ({"outputs": {"text": {"colour": 1}}}, "unknown output field: colour"),
                ({"outputs": {"text": True}}, "on and port"),
                ({"outputs": ["text"]}, "an object, by the output's name")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, message):
                self.radio.configure_plugin({"id": "probe_outputs", "run": True, **changes})
        self.assertEqual(plugin_entry(self.radio.plugins_state(), "probe_outputs")["state"], "off")
        self.assertFalse(any(output["on"] for output in self.outputs().values()))

    async def test_an_output_that_writes_no_bytes_stops_its_plugin(self):
        self.radio.configure_plugin({"id": "probe_bad_output", "run": True,
                                     "outputs": {"text": {"on": True, "port": 0}}})
        await eventually(lambda: self.outputs("probe_bad_output")["text"]["listening"])
        _, writer = await asyncio.open_connection(HOST, self.outputs("probe_bad_output")["text"]["listening"])
        self.addCleanup(writer.close)
        with self.assertLogs("radiolack.plugins.core", "ERROR"):
            await eventually(lambda: plugin_entry(self.radio.plugins_state(), "probe_bad_output")["state"]
                             == "stopped")
        self.assertIn("wrote str, not bytes", plugin_entry(self.radio.plugins_state(), "probe_bad_output")["why"])
        self.assertIsNone(self.outputs("probe_bad_output")["text"]["listening"])

    async def test_closing_the_engine_closes_them(self):
        self.radio.configure_plugin({"id": "probe_outputs", "run": True, "outputs": {"text": {"on": True, "port": 0}}})
        await eventually(lambda: self.outputs()["text"]["listening"])
        reader, writer = await asyncio.open_connection(HOST, self.outputs()["text"]["listening"])
        self.addCleanup(writer.close)
        self.engine.close()
        await asyncio.wait_for(reader.read(), WAIT_S)


class SavedOutputsTest(unittest.IsolatedAsyncioTestCase):
    """The outputs saved with the radio's plugins."""

    async def asyncSetUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name) / "radiolack"

    async def engine(self) -> Engine:
        engine = Engine(FakeSource(), store=Store(self.directory), plugins=PLUGINS)

        async def closed() -> None:
            engine.close()
            await asyncio.wait_for(engine.wait_closed(), timeout=5)
        self.addAsyncCleanup(closed)
        return engine

    async def test_saved_with_the_plugin_s_settings_and_restored(self):
        engine = await self.engine()
        engine.radios[0].configure_plugin({"id": "probe_outputs", "outputs": {"text": {"on": True, "port": 30111}}})
        self.assertEqual(engine.radios[0].plugin_settings()["probe_outputs"],
                         {"outputs": {"text": {"on": True, "port": 30111}, "upper": {"on": False, "port": 30102}}})
        # Those whose outputs are as declared save none.
        self.assertEqual(engine.radios[0].plugin_settings()["probe"], probe_plugins.PLUGIN.defaults())
        engine.close()
        await asyncio.wait_for(engine.wait_closed(), timeout=5)
        saved = json.loads((self.directory / SETTINGS_FILE).read_text(encoding="utf-8"))
        self.assertEqual(saved["plugins"]["probe_outputs"]["outputs"]["text"], {"on": True, "port": 30111})
        again = await self.engine()
        entry = plugin_entry(again.radios[0].plugins_state(), "probe_outputs")
        self.assertEqual(entry["outputs"][0], {"name": "text", "on": True, "port": 30111, "listening": None,
                                               "clients": 0, "why": None})
        self.assertEqual(entry["state"], "off")       # saved, nothing listens at start

    async def test_saved_outputs_that_are_not_valid_are_off_on_their_own_port(self):
        self.directory.mkdir()
        (self.directory / SETTINGS_FILE).write_text(json.dumps({"version": 1, "plugins": {"probe_outputs": {
            "outputs": {"text": {"on": "yes"}, "upper": {"on": True, "port": 30112}, "gone": {"on": True}}}}}),
            encoding="utf-8")
        with self.assertLogs("radiolack.plugins.host", "WARNING"):
            engine = await self.engine()
        entry = plugin_entry(engine.radios[0].plugins_state(), "probe_outputs")
        self.assertEqual([(output["on"], output["port"]) for output in entry["outputs"]],
                         [(False, 30101), (True, 30112)])


if __name__ == "__main__":
    unittest.main()
