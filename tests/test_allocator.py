"""Tests for the allocator's thresholds (allocator.py): what is asked of
glibc and when nothing is, with a stand-in for ``mallopt``, and, on a glibc
that takes the thresholds, a program of its own whose large arrays no
longer cost a page fault once they are set."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from unittest import mock

from radiolack import allocator
from radiolack.allocator import MMAP_THRESHOLD, TRIM_THRESHOLD, keep_freed_memory

M_TRIM_THRESHOLD, M_MMAP_THRESHOLD = -1, -3     # glibc's malloc.h
# What the engine's blocks do, in small: several NumPy arrays of hundreds
# of kilobytes at once, written to, then freed together, again and again;
# the page faults of the rounds after the first ones, which the program
# prints, or "unsupported" where the allocator cannot be set.
PROBE = """
import resource
import sys

import numpy as np

from radiolack.allocator import keep_freed_memory

if sys.argv[1] == "set" and not keep_freed_memory():
    print("unsupported")
    sys.exit(0)


def a_round():
    arrays = [np.full(175_000, 1.0, np.float32) for _ in range(4)]
    del arrays


for _ in range(20):
    a_round()
before = resource.getrusage(resource.RUSAGE_SELF).ru_minflt
for _ in range(100):
    a_round()
print(resource.getrusage(resource.RUSAGE_SELF).ru_minflt - before)
"""


class Mallopt:
    """Stands in for glibc's ``mallopt``: records what it is asked, and
    refuses the parameters in ``refused``."""

    def __init__(self, refused: tuple[int, ...] = ()) -> None:
        self.refused = refused
        self.calls: list[tuple[int, int]] = []

    def __call__(self, parameter: int, value: int) -> int:
        self.calls.append((parameter, value))
        return 0 if parameter in self.refused else 1


class KeepFreedMemoryTest(unittest.TestCase):
    def test_sets_the_mapping_threshold_then_the_trim_threshold(self):
        mallopt = Mallopt()
        self.assertTrue(keep_freed_memory({}, mallopt))
        self.assertEqual(mallopt.calls, [(M_MMAP_THRESHOLD, MMAP_THRESHOLD), (M_TRIM_THRESHOLD, TRIM_THRESHOLD)])

    def test_the_thresholds_are_those_a_64_bit_glibc_takes_with_room_for_a_block(self):
        self.assertLessEqual(MMAP_THRESHOLD, 32 * 1024 * 1024)      # glibc refuses more
        self.assertGreater(TRIM_THRESHOLD, MMAP_THRESHOLD)          # a block frees several arrays at once

    def test_a_refused_mapping_threshold_leaves_the_trim_threshold_as_it_was(self):
        # The trim threshold alone would end glibc's own adjusting and map every array anew.
        mallopt = Mallopt(refused=(M_MMAP_THRESHOLD,))
        self.assertFalse(keep_freed_memory({}, mallopt))
        self.assertEqual(mallopt.calls, [(M_MMAP_THRESHOLD, MMAP_THRESHOLD)])

    def test_a_refused_trim_threshold_is_told(self):
        self.assertFalse(keep_freed_memory({}, Mallopt(refused=(M_TRIM_THRESHOLD,))))

    def test_the_environment_s_own_settings_stand(self):
        for environ in ({"MALLOC_TRIM_THRESHOLD_": "131072"}, {"MALLOC_MMAP_THRESHOLD_": "131072"},
                        {"MALLOC_TOP_PAD_": "0"}, {"MALLOC_MMAP_MAX_": "65536"}, {"MALLOC_TRIM_THRESHOLD_": ""},
                        {"GLIBC_TUNABLES": "glibc.malloc.trim_threshold=131072"},
                        {"GLIBC_TUNABLES": "glibc.pthread.rseq=0:glibc.malloc.mmap_threshold=131072"},
                        {"GLIBC_TUNABLES": "glibc.malloc.top_pad=0"}, {"GLIBC_TUNABLES": "glibc.malloc.mmap_max=0"}):
            with self.subTest(environ=environ):
                mallopt = Mallopt()
                self.assertFalse(keep_freed_memory(environ, mallopt))
                self.assertEqual(mallopt.calls, [])

    def test_other_variables_and_tunables_change_nothing(self):
        mallopt = Mallopt()
        environ = {"MALLOC_ARENA_MAX": "2", "GLIBC_TUNABLES": "glibc.malloc.tcache_count=0", "HOME": "/nowhere"}
        self.assertTrue(keep_freed_memory(environ, mallopt))
        self.assertEqual(len(mallopt.calls), 2)

    def test_reads_the_process_s_environment_by_default(self):
        mallopt = Mallopt()
        with mock.patch.dict(os.environ, {"MALLOC_TOP_PAD_": "0"}):
            self.assertFalse(keep_freed_memory(mallopt=mallopt))
        self.assertEqual(mallopt.calls, [])

    def test_another_c_library_is_left_alone(self):
        # Not glibc: no such name for confstr, as on musl and macOS, or no confstr at all, as on Windows.
        for confstr in (mock.Mock(side_effect=ValueError("unrecognized configuration name")),
                        mock.Mock(side_effect=AttributeError("confstr")), mock.Mock(return_value=None),
                        mock.Mock(return_value="another 1.0")):
            with self.subTest(confstr=confstr), mock.patch.object(allocator.os, "confstr", confstr, create=True):
                self.assertFalse(keep_freed_memory({}))

    def test_a_python_without_ctypes_still_starts(self):
        with mock.patch.object(allocator.os, "confstr", return_value="glibc 2.36", create=True), \
                mock.patch.dict(sys.modules, {"ctypes": None}):     # importing it raises ImportError
            self.assertFalse(keep_freed_memory({}))


class PageFaultsTest(unittest.TestCase):
    """The effect itself, where glibc takes the thresholds: each program
    runs alone, as the thresholds hold for a whole process, for good."""

    def probe(self, mode: str) -> str:
        """What the probe prints, run without the allocator settings that
        this environment may hold."""
        environment = {name: value for name, value in os.environ.items()
                       if name not in allocator._VARIABLES and name != "GLIBC_TUNABLES"}
        environment["PYTHONPATH"] = os.pathsep.join(path for path in sys.path if path)
        done = subprocess.run([sys.executable, "-c", PROBE, mode], env=environment, capture_output=True, text=True,
                              timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_large_arrays_freed_and_made_again_cost_no_page_fault_once_set(self):
        faults = self.probe("set")
        if faults == "unsupported":
            self.skipTest("the C library's allocator cannot be set here: not glibc, or a 32-bit one")
        # 100 rounds of 2.8 MB: left to itself, glibc's allocator hands them back and
        # takes them again, about 65,000 page faults with pages of 4 KiB (glibc 2.41).
        self.assertLess(int(faults), 500)


if __name__ == "__main__":
    unittest.main()
