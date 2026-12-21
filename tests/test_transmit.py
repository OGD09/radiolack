"""Tests for transmission's gate and seam (radiolack/transmit.py,
docs/design/outputs-and-transmit.md, Safeguards): the gate is the literal
False that nothing else assigns, and every request is refused, counted by
plugin and radio and logged at most once a minute. No test changes the
gate or transmits."""

import ast
import unittest
from pathlib import Path
from unittest import mock

from radiolack import transmit

PACKAGE = Path(transmit.__file__).parent


class GateTest(unittest.TestCase):
    def test_the_gate_is_the_literal_false_assigned_once(self):
        tree = ast.parse(Path(transmit.__file__).read_text(encoding="utf-8"))
        gates = [node for node in ast.walk(tree) if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign))
                 and any(isinstance(target, ast.Name) and target.id == "ENABLED"
                         for target in (node.targets if isinstance(node, ast.Assign) else [node.target]))]
        self.assertEqual(len(gates), 1)
        (gate,) = gates
        self.assertIsInstance(gate, ast.AnnAssign)
        self.assertEqual(ast.unparse(gate.annotation), "Final")
        self.assertIsInstance(gate.value, ast.Constant)
        self.assertIs(gate.value.value, False)
        self.assertFalse(any(isinstance(node, ast.Global) for node in ast.walk(tree)))

    def test_no_module_reaches_into_the_gate(self):
        # Neither an assignment to an attribute named ENABLED, nor the name imported, anywhere in the package.
        for path in sorted(PACKAGE.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                with self.subTest(path=path.name, line=getattr(node, "lineno", 0)):
                    if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Delete)):
                        targets = node.targets if isinstance(node, (ast.Assign, ast.Delete)) else [node.target]
                        self.assertFalse(any(isinstance(target, ast.Attribute) and target.attr == "ENABLED"
                                             for target in targets))
                    if isinstance(node, ast.ImportFrom):
                        self.assertNotIn("ENABLED", [alias.name for alias in node.names])
                    if isinstance(node, ast.Constant) and path != Path(transmit.__file__):
                        self.assertNotEqual(node.value, "ENABLED")


def identifiers(tree: ast.AST) -> set[str]:
    """Every name that a syntax tree uses or defines: names, attributes,
    functions, classes, arguments and imports."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update(part for alias in node.names for part in (alias.name.split(".") + [alias.asname or ""]))
            if isinstance(node, ast.ImportFrom) and node.module:
                names.update(node.module.split("."))
    return names


class NoOtherPathTest(unittest.TestCase):
    """Safeguard 3: what reaches a device in transmission lives in
    ``soapytx.py`` alone, which ``transmit.py`` alone imports, and only
    ``transmit.py`` makes the keying point, ``Key``; none of them exists
    yet (outputs-and-transmit.md, Pull requests, 5)."""

    DEVICE_NAMES = {"SOAPY_SDR_TX", "writeStream", "ptt", "PTT"}

    def test_only_soapytx_reaches_a_device_to_transmit(self):
        for path in sorted(PACKAGE.rglob("*.py")):
            names = identifiers(ast.parse(path.read_text(encoding="utf-8")))
            with self.subTest(path=path.name):
                if path.name != "soapytx.py":
                    self.assertFalse(names & self.DEVICE_NAMES)
                if path.name != "transmit.py":
                    self.assertNotIn("soapytx", names)
                    self.assertFalse(any(isinstance(node, ast.Call) and (
                        isinstance(node.func, ast.Attribute) and node.func.attr == "Key"
                        and isinstance(node.func.value, ast.Name) and node.func.value.id == "transmit")
                        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))))

    def test_finds_what_it_looks_for(self):
        # The test above would pass on a package it cannot read: it finds these names where they are written.
        tree = ast.parse("import radiolack.soapytx as tx\nfrom SoapySDR import SOAPY_SDR_TX\n"
                         "def key(ptt): device.writeStream(stream)\nk = transmit.Key()\n")
        self.assertLessEqual(self.DEVICE_NAMES - {"PTT"} | {"soapytx", "Key"}, identifiers(tree))


class RequestTest(unittest.TestCase):
    def setUp(self):
        self.now = 50.0
        for patch in (mock.patch.object(transmit, "clock", lambda: self.now),
                      mock.patch.dict(transmit._refused, clear=True), mock.patch.dict(transmit._reports, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_every_request_is_refused_and_counted(self):
        with self.assertLogs(transmit.log, "WARNING"):
            for radio, plugin in ((1, "aprs"), (1, "aprs"), (2, "aprs"), (1, "other")):
                self.assertEqual(transmit.request("kiss", plugin, radio, b"\x00frame"), transmit.REFUSED)
        self.assertEqual([transmit.refused("aprs", 1), transmit.refused("aprs", 2), transmit.refused("other", 1),
                          transmit.refused("other", 2)], [2, 1, 1, 0])

    def test_logged_at_most_once_a_minute_without_the_frame(self):
        with self.assertLogs(transmit.log, "WARNING") as logged:
            transmit.request("kiss", "aprs", 1, b"\x00QX0AA")
            for _ in range(6):
                self.now += 10.0
                transmit.request("kiss", "aprs", 1, b"\x00QX0AA")
        self.assertEqual(logged.output, [
            "WARNING:radiolack.transmit:plugin aprs: KISS programs sent 1 frames to transmit; "
            "Radiolack does not transmit",
            "WARNING:radiolack.transmit:plugin aprs: KISS programs sent 6 frames to transmit; "
            "Radiolack does not transmit, in the last 60 s"])

    def test_wsjt_x_s_readers_are_refused_like_the_rest(self):
        # FT8 and WSPR's WSJT-X (UDP): its readers' replies, named by their origin, the gate still shut.
        self.assertIs(transmit.ENABLED, False)
        with self.assertLogs(transmit.log, "WARNING") as logged:
            self.assertEqual(transmit.request("wsjtx", "ft8", 1, b"Q9SECRET"), transmit.REFUSED)
        self.assertEqual(transmit.refused("ft8", 1), 1)
        self.assertEqual(logged.output, [
            "WARNING:radiolack.transmit:plugin ft8: WSJT-X's readers sent 1 frames to transmit; "
            "Radiolack does not transmit"])

    def test_the_voice_s_press_and_audio_are_refused_first(self):
        tree = ast.parse(Path(transmit.__file__).read_text(encoding="utf-8"))
        (audio,) = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "voice_audio"]
        first = audio.body[1] if isinstance(audio.body[0].value, ast.Constant) else audio.body[0]
        self.assertEqual(ast.unparse(first), "if not ENABLED:\n    return _refuse('voice_audio', VFO, radio)")
        with self.assertLogs(transmit.log, "WARNING") as logged:
            self.assertEqual(transmit.request(transmit.VOICE_ORIGIN, transmit.VFO, 1, b""), transmit.REFUSED)
            for _ in range(3):
                self.assertEqual(transmit.voice_audio(1, bytes(488)), transmit.REFUSED)
        self.assertEqual(transmit.refused(transmit.VFO, 1), 4)
        self.assertEqual(logged.output, [
            "WARNING:radiolack.transmit:the VFO: the voice's TX sent 1 frames to transmit; Radiolack does not transmit",
            "WARNING:radiolack.transmit:the VFO: the voice's audio sent 1 frames to transmit; "
            "Radiolack does not transmit"])


class ConfigureTest(unittest.TestCase):
    def test_a_settings_command_is_refused_first_and_counts_nothing(self):
        tree = ast.parse(Path(transmit.__file__).read_text(encoding="utf-8"))
        (configure,) = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "configure"]
        first = configure.body[1] if isinstance(configure.body[0].value, ast.Constant) else configure.body[0]
        self.assertEqual(ast.unparse(first), "if not ENABLED:\n    return REFUSED")
        with mock.patch.dict(transmit._refused, clear=True):
            self.assertEqual(transmit.configure({"station": {"call_sign": "QX0ST"}}), transmit.REFUSED)
            self.assertEqual(transmit._refused, {})
        self.assertEqual(transmit.STATION, transmit.Station())


if __name__ == "__main__":
    unittest.main()
