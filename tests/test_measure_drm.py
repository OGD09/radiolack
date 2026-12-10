"""Tests for the tool that measures DRM's channel decoder on recordings
(tools/measure_drm.py), on the test transmitter's signal written as a
SigMF recording: its figures are left alone, as they depend on the
computer. They need a C compiler, as tests/test_drm.py does."""

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from tests import drm_modulator as modulator
from tests.test_drm import COMPILER, library_path
from tests.test_drm_audio import FAAD_MISSING

TOOLS = Path(__file__).resolve().parents[1] / "tools"


def load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module     # its dataclasses look their module up by this name
    spec.loader.exec_module(module)
    return module


measure = load("measure_drm")


@unittest.skipUnless(COMPILER, "a C compiler")
class MeasureTest(unittest.TestCase):
    def test_it_measures_each_number_of_iterations_on_a_recording(self):
        def source():
            return [modulator.aac_superframe([modulator.silent_aac_frame()] * 10, 1048)]

        transmitter = modulator.Transmitter(modulator.Service(
            audio=modulator.AudioEntity(sbr=False, mode=0, text=False), source=source))
        samples = modulator.Channel(snr_db=20).apply(transmitter.samples(4))
        samples = samples * np.exp(2j * np.pi * 2000.0 / modulator.FS * np.arange(len(samples)))
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "signal"
            pairs = np.empty(2 * len(samples), np.float32)
            pairs[0::2], pairs[1::2] = samples.real / 4, samples.imag / 4
            pairs.astype("<f4").tofile(base.with_suffix(".sigmf-data"))
            base.with_suffix(".sigmf-meta").write_text(json.dumps({
                "global": {"core:datatype": "cf32_le", "core:sample_rate": 48000, "core:version": "1.0.0"},
                "captures": [{"core:sample_start": 0, "core:frequency": 6000000}]}))
            report = Path(folder) / "report.txt"
            printed = io.StringIO()
            with mock.patch.dict(os.environ, {"RADIOLACK_DRM_LIBRARY": str(library_path())}), \
                    contextlib.redirect_stdout(printed):
                status = measure.main([str(base.with_suffix(".sigmf-meta")), "--frequency", "6002000",
                                       "--iterations", "0,1", "--output", str(report)])
            self.assertEqual(status, 0)
            self.assertEqual(report.read_text(), printed.getvalue())
        lines = printed.getvalue().splitlines()
        rows = [line.split() for line in lines if line.split()[:1] in (["0"], ["1"])]
        self.assertEqual([row[0] for row in rows], ["0", "1"])
        for row in rows:
            self.assertGreater(int(row[1]), 0)
            self.assertEqual(row[-1], "synchronised")
            decoded, sent = map(int, row[3].split("/"))
            if FAAD_MISSING:
                self.assertEqual((decoded, sent), (0, 0))
            else:
                self.assertEqual(decoded, sent)
                self.assertEqual(sent, 10 * int(row[1]))
        if FAAD_MISSING:
            self.assertIn(f"audio: {FAAD_MISSING}", lines)

    def test_the_arguments_are_checked(self):
        for arguments in (["--iterations", "one"], ["--iterations", "-1"], ["--seconds", "0"]):
            with self.subTest(arguments=arguments), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit):
                measure.parse_arguments(["x.sigmf-data", *arguments])


if __name__ == "__main__":
    unittest.main()
