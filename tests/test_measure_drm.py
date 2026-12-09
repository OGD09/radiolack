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

TOOLS = Path(__file__).resolve().parents[1] / "tools"


def load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module     # its dataclasses look their module up by this name
    spec.loader.exec_module(module)
    return module


measure = load("measure_drm")


class AudioFramesTest(unittest.TestCase):
    def test_a_superframe_splits_at_its_borders(self):
        # Five frames of 3, 4, 2, 5 and 6 bytes, equal protection: four
        # borders of 12 bits (6 bytes), five CRCs, then the frames.
        borders = "".join(format(end, "012b") for end in (3, 7, 9, 14))
        head = int(borders, 2).to_bytes(6, "big")
        crcs = bytes([0xA0, 0xA1, 0xA2, 0xA3, 0xA4])
        body = bytes(range(20))
        frames = measure.audio_frames(head + crcs + body, 0, 5)
        self.assertEqual(frames, [bytes([0xA0, 0, 1, 2]), bytes([0xA1, 3, 4, 5, 6]), bytes([0xA2, 7, 8]),
                                  bytes([0xA3, 9, 10, 11, 12, 13]), bytes([0xA4, 14, 15, 16, 17, 18, 19])])

    def test_the_more_protected_bytes_come_first(self):
        # Two frames of 3 and 4 bytes, one of each more protected: a border
        # of 12 bits and 4 of padding, then each frame's first byte and CRC.
        head = (3 << 4).to_bytes(2, "big")
        data = head + bytes([10, 0xC0, 20, 0xC1]) + bytes([11, 12, 21, 22, 23])
        self.assertEqual(measure.audio_frames(data, 2 + 4, 2), [bytes([0xC0, 10, 11, 12]),
                                                                bytes([0xC1, 20, 21, 22, 23])])

    def test_borders_that_do_not_add_up_give_nothing(self):
        borders = "".join(format(end, "012b") for end in (3, 2, 9, 14))
        self.assertEqual(measure.audio_frames(int(borders, 2).to_bytes(6, "big") + bytes(25), 0, 5), [])


@unittest.skipUnless(COMPILER, "a C compiler")
class MeasureTest(unittest.TestCase):
    def test_it_measures_each_number_of_iterations_on_a_recording(self):
        transmitter = modulator.Transmitter(modulator.Service())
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
                    mock.patch.object(measure, "load_faad", return_value=None), \
                    contextlib.redirect_stdout(printed):
                status = measure.main([str(base.with_suffix(".sigmf-meta")), "--frequency", "6002000",
                                       "--iterations", "0,1", "--output", str(report)])
            self.assertEqual(status, 0)
            self.assertEqual(report.read_text(), printed.getvalue())
        lines = printed.getvalue().splitlines()
        self.assertIn("AAC check: none, libfaad_drm.so.2 missing", lines)
        rows = [line.split() for line in lines if line.split()[:1] in (["0"], ["1"])]
        self.assertEqual([row[0] for row in rows], ["0", "1"])
        for row in rows:
            self.assertGreater(int(row[1]), 0)
            self.assertEqual((row[3], row[-1]), ("-", "synchronised"))

    def test_the_arguments_are_checked(self):
        for arguments in (["--iterations", "one"], ["--iterations", "-1"], ["--seconds", "0"]):
            with self.subTest(arguments=arguments), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit):
                measure.parse_arguments(["x.sigmf-data", *arguments])


if __name__ == "__main__":
    unittest.main()
