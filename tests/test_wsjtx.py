"""Tests for WSJT-X's network messages (radiolack/plugins/wsjtx.py,
docs/design/plugins.md, FT8 and WSPR's saved journal and outputs, pull
request 6b): each datagram read back field by field by a reader of the
tests' own, written from NetworkMessage.hpp's layouts apart from the
writer; the session's Heartbeats, Status, Decode, WSPRDecode, Clear and
Close; and what readers send back, every request to transmit refused by
transmit.request, counted, its content neither kept nor logged, no
sample made. No socket: the output's are tested in test_plugin_outputs."""

from __future__ import annotations

import ast
import logging
import struct
import unittest
from pathlib import Path
from unittest import mock

from radiolack import __version__, transmit
from radiolack.plugins import ft8plugin, wsjtx
from radiolack.plugins.wsjtx import Session, Spot

T0 = 1_800_000_000.0            # 2027-01-15 08:00:00 UTC
DIAL_HZ = 14_074_000


class Fields:
    """A datagram's fields read in turn, as NetworkMessage.hpp lays them out."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.at = 0

    def take(self, layout: str):
        (value,) = struct.unpack_from(">" + layout, self.data, self.at)
        self.at += struct.calcsize(">" + layout)
        return value

    def utf8(self) -> str | None:
        size = self.take("I")
        if size == 0xFFFFFFFF:
            return None
        text = self.data[self.at:self.at + size].decode()
        self.at += size
        return text

    def boolean(self) -> bool:
        value = self.take("B")
        assert value in (0, 1)
        return bool(value)

    def done(self) -> bool:
        return self.at == len(self.data)


def header(data: bytes) -> tuple[int, str, Fields]:
    fields = Fields(data)
    assert fields.take("I") == 0xADBCCBDA
    assert fields.take("I") == 3
    kind = fields.take("I")
    return kind, fields.utf8(), fields


def written(kind: int, ident: str, *parts: bytes) -> bytes:
    """A datagram as a reader of WSJT-X writes one."""
    data = ident.encode()
    return struct.pack(">IIII", 0xADBCCBDA, 3, kind, len(data)) + data + b"".join(parts)


def text(value: str) -> bytes:
    data = value.encode()
    return struct.pack(">I", len(data)) + data


def reply(message: str) -> bytes:
    return written(4, "Radiolack FT8", struct.pack(">Iidi", 28_800_000, -12, 0.4, 1234), text("~"), text(message),
                   b"\x00\x00")


FT8_SPOT = Spot("FT8", T0 + 30, DIAL_HZ, -12, 0.4, 1234.4, "CQ Q1ABC HM73")
WSPR_SPOT = Spot("WSPR", T0 + 120, 14_095_600, -24, 0.7, 1538.0, "Q7WS HJ40 37", call="Q7WS", locator="HJ40",
                 dbm=37, drift_hz=-1.0, recorded=True)


class Frame:
    def __init__(self, spot: Spot) -> None:
        self.spot = spot


class MessagesTest(unittest.TestCase):
    def test_heartbeat(self):
        kind, ident, fields = header(wsjtx.heartbeat("Radiolack FT8"))
        self.assertEqual((kind, ident), (0, "Radiolack FT8"))
        self.assertEqual((fields.take("I"), fields.utf8(), fields.utf8()), (3, __version__, ""))
        self.assertTrue(fields.done())

    def test_status_says_a_receiver_that_never_transmits(self):
        kind, ident, fields = header(wsjtx.status("Radiolack FT8", "FT8", DIAL_HZ))
        self.assertEqual((kind, ident), (1, "Radiolack FT8"))
        self.assertEqual(fields.take("Q"), DIAL_HZ)
        self.assertEqual([fields.utf8() for _ in range(4)], ["FT8", "", "", "FT8"])    # mode, DX call, report, Tx mode
        self.assertEqual([fields.boolean() for _ in range(3)], [False, False, False])  # Tx enabled, transmitting, decoding
        self.assertEqual((fields.take("I"), fields.take("I")), (0, 0))                 # Rx DF, Tx DF
        self.assertEqual([fields.utf8() for _ in range(3)], ["", "", ""])              # DE call, DE grid, DX grid
        self.assertEqual((fields.boolean(), fields.utf8(), fields.boolean(), fields.take("B")), (False, "", False, 0))
        self.assertEqual((fields.take("I"), fields.take("I")), (0xFFFFFFFF, 0xFFFFFFFF))   # tolerance, T/R period
        self.assertEqual((fields.utf8(), fields.utf8()), ("", ""))                     # configuration, Tx message
        self.assertTrue(fields.done())
        *_, fields = header(wsjtx.status("Radiolack WSPR", "WSPR", 14_095_600))
        self.assertEqual(fields.take("Q"), 14_095_600)
        # The T/R period not applicable in every mode, as WSJT-X, which hides its box in FT8, FT4 and WSPR.
        for ident, mode in (("Radiolack WSPR", "WSPR"), ("Radiolack FT4", "FT4")):
            datagram = wsjtx.status(ident, mode, 14_140_000)
            self.assertEqual(struct.unpack(">II", datagram[-16:-8]), (0xFFFFFFFF, 0xFFFFFFFF))

    def test_decode(self):
        kind, ident, fields = header(wsjtx.decode("Radiolack FT8", FT8_SPOT))
        self.assertEqual((kind, ident), (2, "Radiolack FT8"))
        self.assertEqual((fields.boolean(), fields.take("I"), fields.take("i"), fields.take("d"), fields.take("I")),
                         (True, 28_830_000, -12, 0.4, 1234))       # new, 08:00:30 in ms, SNR, dt, audio
        self.assertEqual((fields.utf8(), fields.utf8(), fields.boolean(), fields.boolean()),
                         ("~", "CQ Q1ABC HM73", False, False))      # mode, message, low confidence, off air
        self.assertTrue(fields.done())
        # FT4's mode, a plus, as WSJT-X's band activity writes it.
        *_, fields = header(wsjtx.decode("Radiolack FT4", Spot("FT4", T0 + 37.5, 14_140_000, -8, 0.1, 900.0,
                                                               "CQ Q6FF HD27")))
        self.assertEqual((fields.boolean(), fields.take("I")), (True, 28_837_500))     # 08:00:37.5 in ms
        fields.take("i"), fields.take("d"), fields.take("I")
        self.assertEqual((fields.utf8(), fields.utf8()), ("+", "CQ Q6FF HD27"))

    def test_wspr_decode(self):
        kind, ident, fields = header(wsjtx.wspr_decode("Radiolack WSPR", WSPR_SPOT))
        self.assertEqual((kind, ident), (10, "Radiolack WSPR"))
        self.assertEqual((fields.boolean(), fields.take("I"), fields.take("i"), fields.take("d"), fields.take("Q"),
                          fields.take("i")), (True, 28_920_000, -24, 0.7, 14_097_138, -1))
        self.assertEqual((fields.utf8(), fields.utf8(), fields.take("i"), fields.boolean()),
                         ("Q7WS", "HJ40", 37, True))                # call, grid, power, off air: a recording's
        self.assertTrue(fields.done())

    def test_clear_and_close(self):
        for writer, kind in ((wsjtx.clear, 3), (wsjtx.close, 6)):
            got, ident, fields = header(writer("Radiolack FT8"))
            self.assertEqual((got, ident), (kind, "Radiolack FT8"))
            self.assertTrue(fields.done())

    def test_the_plugin_s_spots(self):
        # The plugin's spot of a decode carries what the messages send.
        message = mock.Mock(text="Q7WS HJ40 37", call="Q7WS", locator=None, dbm=37)
        decode = mock.Mock(message=message, snr_db=-24, dt_s=0.7, frequency_hz=1538.0, drift_hz=-1.0)
        made = ft8plugin.spot("WSPR", T0, 14_095_600, decode, recorded=True)
        self.assertEqual(made, Spot("WSPR", T0, 14_095_600, -24, 0.7, 1538.0, "Q7WS HJ40 37", call="Q7WS",
                                    locator="", dbm=37, drift_hz=-1.0, recorded=True))


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.requests: list[tuple] = []
        self.session = Session(2, "ft8", request=lambda *asked: self.requests.append(asked) or transmit.REFUSED)

    def kinds(self, datagrams: list[bytes]) -> list[tuple[int, str]]:
        return [header(datagram)[:2] for datagram in datagrams]

    def test_each_mode_announced_at_its_first_message_and_again_when_its_dial_moves(self):
        sent = self.session.frames([Frame(FT8_SPOT), Frame(FT8_SPOT), object(), Frame(WSPR_SPOT)])
        self.assertEqual(self.kinds(sent), [(0, "Radiolack FT8"), (1, "Radiolack FT8"), (2, "Radiolack FT8"),
                                            (2, "Radiolack FT8"), (0, "Radiolack WSPR"), (1, "Radiolack WSPR"),
                                            (10, "Radiolack WSPR")])
        moved = Spot("FT8", T0 + 45, 7_074_000, -5, 0.1, 900.0, "CQ Q2DEF JN05")
        self.assertEqual(self.kinds(self.session.frames([Frame(moved)])), [(1, "Radiolack FT8"), (2, "Radiolack FT8")])
        # Every 15 s, each mode's Heartbeat and its latest Status, for the readers that started since.
        pulse = self.session.pulse()
        self.assertEqual(self.kinds(pulse), [(0, "Radiolack FT8"), (1, "Radiolack FT8"),
                                             (0, "Radiolack WSPR"), (1, "Radiolack WSPR")])
        self.assertEqual(pulse[1::2], [wsjtx.status("Radiolack FT8", "FT8", 7_074_000),
                                       wsjtx.status("Radiolack WSPR", "WSPR", 14_095_600)])
        self.assertEqual(self.session.pulse_s, 15.0)
        self.assertEqual(self.kinds(self.session.close()), [(3, "Radiolack FT8"), (6, "Radiolack FT8"),
                                                            (3, "Radiolack WSPR"), (6, "Radiolack WSPR")])
        self.assertEqual(self.session.pulse(), [])

    def test_nothing_sent_before_a_message(self):
        self.assertEqual(self.session.pulse(), [])
        self.assertEqual(self.session.close(), [])

    def test_the_requests_to_transmit_go_to_transmit_request(self):
        asked = [reply("CQ Q1ABC HM73"), written(8, "Radiolack FT8", b"\x01"),
                 written(9, "Radiolack FT8", text("Q1ABC Q2DEF RR73"), b"\x01"),
                 written(9, "Radiolack FT8", struct.pack(">I", 0xFFFFFFFF), b"\x00")]    # a null text
        for datagram in asked:
            self.assertTrue(self.session.receive(datagram))
        self.assertEqual(self.requests, [("wsjtx", "ft8", 2, datagram) for datagram in asked])

    def test_every_other_message_is_discarded(self):
        for kind, rest in ((0, struct.pack(">I", 3) + text("x") + text("y")), (3, b"\x02"), (6, b""), (7, b""),
                           (11, text("JN05")), (13, b""), (15, b""), (99, b"anything")):
            with self.subTest(kind=kind):
                self.assertTrue(self.session.receive(written(kind, "GridTracker", rest)))
        self.assertEqual(self.requests, [])

    def test_a_malformed_datagram_is_refused_and_does_nothing(self):
        whole = reply("CQ Q1ABC HM73")
        for data in (b"", b"\x00" * 3, b"not WSJT-X's" * 4, struct.pack(">II", 0xADBCCBDA, 0) + whole[8:],
                     whole[:12], whole[:16 + 4], whole[:-1], written(8, "x"), written(9, "x", text("ab")[:5]),
                     written(9, "x", struct.pack(">I", 1_000_000) + b"short"), written(9, "x", text("a"))):
            with self.subTest(data=data[:24]):
                self.assertFalse(self.session.receive(data))
        self.assertEqual(self.requests, [])


class RefusedTest(unittest.TestCase):
    """Through the real transmit.request, never past it: refused, counted
    for the plugins state's ``refused``, the content kept nowhere and
    logged nowhere, no modulator called."""

    def setUp(self):
        for patch in (mock.patch.dict(transmit._refused, clear=True), mock.patch.dict(transmit._reports, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_each_request_is_refused_counted_and_its_content_never_logged(self):
        self.assertIs(transmit.ENABLED, False)
        session = Session(4, "ft8")
        secret = "Q9SECRET FREE TEXT"
        returned = []
        real = transmit.request

        def through(*asked):
            returned.append(real(*asked))
            return returned[-1]

        modulators = [mock.patch(f"radiolack.modulate.{name}", side_effect=AssertionError("a modulator ran"))
                      for name in ("FmModulator", "SsbModulator", "AmModulator", "morse", "fm")]
        modulators.append(mock.patch("radiolack.plugins.afsk.modulate", side_effect=AssertionError("AFSK ran")))
        for patch in modulators:
            patch.start()
            self.addCleanup(patch.stop)
        with mock.patch.object(transmit, "request", side_effect=through) as request, \
                self.assertLogs("radiolack", logging.DEBUG) as logged:
            session._request = transmit.request
            for datagram in (reply(secret), written(8, "x", b"\x00"), written(9, "x", text(secret), b"\x01")):
                self.assertTrue(session.receive(datagram))
        self.assertEqual(request.call_count, 3)
        self.assertEqual(returned, [transmit.REFUSED] * 3)
        self.assertEqual(transmit.refused("ft8", 4), 3)
        self.assertTrue(any("WSJT-X's readers" in line for line in logged.output), logged.output)
        self.assertFalse(any("SECRET" in line for line in logged.output), logged.output)

    def test_the_module_makes_no_sample(self):
        # It imports neither NumPy nor a modulator, nor anything that reaches a device.
        tree = ast.parse(Path(wsjtx.__file__).read_text(encoding="utf-8"))
        imported = {alias.name for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
                    for alias in node.names}
        imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module}
        self.assertFalse(imported & {"numpy", "modulate", "voice", "afsk", "soapy", "soapytx", "Key"}, imported)
        self.assertEqual(imported & {"transmit"}, {"transmit"})


if __name__ == "__main__":
    unittest.main()
