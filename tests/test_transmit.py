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


if __name__ == "__main__":
    unittest.main()
