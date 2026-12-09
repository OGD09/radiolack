"""Tests for the DRM decoder's compiled component as Radiolack loads it
(radiolack.drmlib): the library of drm/radiolack_drm.c, compiled here with
this computer's C compiler, and variants of it that Radiolack refuses. They
need a C compiler, as on Debian and Ubuntu."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

from radiolack import drmlib

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "drm" / "radiolack_drm.c"
COMPILER = shutil.which("cc")


@unittest.skipUnless(COMPILER, "a C compiler")
class LoadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.folder = Path(temporary.name)
        source = SOURCE.read_text()
        cls.library = cls.compile("library", source)
        abi = f"#define RADIOLACK_DRM_ABI {drmlib.ABI}"
        cls.other_abi = cls.compile("other-abi", source.replace(abi, f"#define RADIOLACK_DRM_ABI {drmlib.ABI + 1}"))
        cls.wrong = cls.compile("wrong", source.replace("{0133, 0171, 0145, 0133}", "{0133, 0173, 0145, 0133}"))
        cls.empty = cls.compile("empty", "int radiolack_other(void) { return 0; }\n")

    @classmethod
    def compile(cls, name, source):
        """A library built from this C source."""
        path = cls.folder / f"{name}.c"
        path.write_text(source)
        library = cls.folder / f"lib{name}.so"
        subprocess.run([COMPILER, "-shared", "-fPIC", "-O2", "-Wall", "-Werror", str(path), "-o", str(library)],
                       check=True, capture_output=True, timeout=120)
        return library

    def environ(self, path):
        return {drmlib.ENVIRONMENT: str(path)}

    def test_loads_the_library_and_runs_its_self_test(self):
        component = drmlib.load(self.environ(self.library))
        self.assertEqual(component.path, self.library)
        self.assertEqual(component.library.radiolack_drm_abi(), drmlib.ABI)

    def test_the_abi_is_the_one_of_the_source(self):
        match = re.search(r"^#define RADIOLACK_DRM_ABI (\d+)$", SOURCE.read_text(), re.MULTILINE)
        self.assertIsNotNone(match)
        self.assertEqual(int(match.group(1)), drmlib.ABI)

    def test_refuses_a_library_of_another_interface(self):
        with self.assertRaises(drmlib.Unavailable) as caught:
            drmlib.load(self.environ(self.other_abi))
        self.assertIn(f"has interface {drmlib.ABI + 1}, but this Radiolack needs {drmlib.ABI}", str(caught.exception))
        self.assertIn("radiolack-drm of the same version", str(caught.exception))

    def test_refuses_a_library_that_fails_its_self_test(self):
        with self.assertRaises(drmlib.Unavailable) as caught:
            drmlib.load(self.environ(self.wrong))
        self.assertIn("failed its self-test", str(caught.exception))

    def test_refuses_what_is_not_its_library(self):
        text = self.folder / "notes.so"
        text.write_text("not a library\n")
        for path in (self.empty, text):
            with self.subTest(path=path.name), self.assertRaises(drmlib.Unavailable) as caught:
                drmlib.load(self.environ(path))
            self.assertIn("is not a library of radiolack-drm", str(caught.exception))
        with self.assertRaises(drmlib.Unavailable) as caught:
            drmlib.load(self.environ(self.folder / "missing.so"))
        self.assertIn("which is not a file", str(caught.exception))

    def test_says_which_package_brings_it(self):
        with mock.patch.object(drmlib, "candidates", return_value=[self.folder / "absent" / drmlib.LIBRARY]):
            with self.assertRaises(drmlib.Unavailable) as caught:
                drmlib.load({})
        self.assertEqual(str(caught.exception), "DRM needs the radiolack-drm package, which is not installed")

    def test_the_command_says_whether_it_is_available(self):
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            self.assertEqual(drmlib.main(self.environ(self.library)), 0)
            self.assertEqual(drmlib.main(self.environ(self.wrong)), 1)
        self.assertEqual(output.getvalue(), f"radiolack-drm: {self.library}, interface {drmlib.ABI}, self-test passed\n")
        self.assertEqual(errors.getvalue(), f"DRM unavailable: {self.wrong} failed its self-test\n")


class CandidatesTest(unittest.TestCase):
    def test_looks_where_the_package_installs_it(self):
        with mock.patch.object(sys.implementation, "_multiarch", "x86_64-linux-gnu", create=True):
            self.assertEqual(drmlib.candidates({}),
                             [Path("/usr/lib/x86_64-linux-gnu/radiolack/libradiolack-drm.so")])
        with mock.patch.object(sys.implementation, "_multiarch", "", create=True):
            self.assertEqual(drmlib.candidates({}), [])

    def test_the_environment_names_the_only_place(self):
        self.assertEqual(drmlib.candidates({drmlib.ENVIRONMENT: "/elsewhere/lib.so"}), [Path("/elsewhere/lib.so")])
        self.assertEqual(drmlib.candidates({drmlib.ENVIRONMENT: ""}), drmlib.candidates({}))
        self.assertEqual(drmlib.candidates(os.environ), drmlib.candidates(dict(os.environ)))


if __name__ == "__main__":
    unittest.main()
