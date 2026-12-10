"""Tests for radiolack-drm's Debian package (packaging/build_drm_deb.py):
built here for this computer's architecture with its own compilers, twice,
to compare; its control fields, its files, and its library as Radiolack
loads it. The build in the pinned container runs through a stand-in for
Podman, which records what it was asked: the tests reach no network and
run no container. Building needs dpkg-deb and the C compiler for this
computer's architecture, as on Debian and Ubuntu."""

import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import radiolack
from radiolack import drmlib

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging"
with mock.patch.object(sys, "path", [str(PACKAGING), *sys.path]):     # it imports build_deb from beside it
    spec = importlib.util.spec_from_file_location("build_drm_deb", PACKAGING / "build_drm_deb.py")
    build_drm_deb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_drm_deb)
build_deb = build_drm_deb.build_deb

MAINTAINER = "A Name <a@example.org>"
TRIPLET = getattr(sys.implementation, "_multiarch", "")
ARCHITECTURE = {triplet: architecture for architecture, triplet in build_drm_deb.ARCHITECTURES.items()}.get(TRIPLET)
BUILDS = (ARCHITECTURE is not None and shutil.which("dpkg-deb") is not None
          and all(shutil.which(f"{TRIPLET}-{tool}") for tool in ("gcc", "strip")))
# Stands in for podman: notes its arguments, then makes the packages that the
# arguments name in the output folder, or none when told to fail.
STAND_IN = """#!{python}
import json, sys
from pathlib import Path
arguments = sys.argv[1:]
Path({log!r}).write_text(json.dumps(arguments))
if {fail!r}:
    sys.exit(3)
output = next(argument.split(":")[0] for argument in arguments if argument.endswith(":/output"))
version, architectures = arguments[arguments.index("-euc") + 3], arguments[arguments.index("-euc") + 6:]
for architecture in architectures:
    (Path(output) / f"radiolack-drm_{{version}}_{{architecture}}.deb").write_bytes(b"package")
"""


class SettingsTest(unittest.TestCase):
    def test_the_container_is_pinned(self):
        image, digest = build_drm_deb.IMAGE.split("@")
        self.assertRegex(digest, r"^sha256:[0-9a-f]{64}$")
        # Debian's archive on the day of Docker's image, which a tag of the image names.
        date = re.fullmatch(r"docker\.io/library/debian:bookworm-(\d{8})", image)
        self.assertIsNotNone(date, image)
        self.assertEqual(build_drm_deb.SNAPSHOT, f"{date.group(1)}T000000Z")
        self.assertIn(f"/archive/debian/{build_drm_deb.SNAPSHOT}/", build_drm_deb.CONTAINER_SCRIPT)
        self.assertIn(f"/archive/debian-security/{build_drm_deb.SNAPSHOT}/", build_drm_deb.CONTAINER_SCRIPT)

    def test_builds_where_radiolack_looks(self):
        self.assertEqual(build_drm_deb.LIBRARY, drmlib.LIBRARY)
        self.assertEqual(build_drm_deb.PACKAGE, drmlib.PACKAGE)
        self.assertEqual(set(build_drm_deb.ARCHITECTURES), {"amd64", "arm64"})

    def test_radiolack_suggests_it(self):
        self.assertIn(build_drm_deb.PACKAGE, build_deb.SUGGESTS)


class ContainerTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.log = self.folder / "arguments.json"
        self.bin = self.folder / "bin"
        self.bin.mkdir()
        path = mock.patch.dict(os.environ, {"PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}"})
        path.start()
        self.addCleanup(path.stop)

    def stand_in(self, fail=False):
        program = self.bin / "podman"
        program.write_text(STAND_IN.format(python=sys.executable, log=str(self.log), fail=fail))
        program.chmod(stat.S_IRWXU)

    def test_builds_in_the_pinned_container(self):
        self.stand_in()
        output = self.folder / "dist"
        packages = build_drm_deb.build_in_container("podman", output, ["amd64", "arm64"], "1.2.0", MAINTAINER, 1700)
        self.assertEqual([package.name for package in packages],
                         ["radiolack-drm_1.2.0_amd64.deb", "radiolack-drm_1.2.0_arm64.deb"])
        arguments = json.loads(self.log.read_text())
        self.assertEqual(arguments[:3], ["run", "--rm", "--pull=missing"])
        self.assertIn(f"{build_drm_deb.ROOT}:/source:ro", arguments)
        self.assertIn(f"{output.resolve()}:/output", arguments)
        start = arguments.index(build_drm_deb.IMAGE)
        self.assertEqual(arguments[start:], [build_drm_deb.IMAGE, "sh", "-euc", build_drm_deb.CONTAINER_SCRIPT, "sh",
                                             "1.2.0", "1700", MAINTAINER, "amd64", "arm64"])

    def test_says_when_the_container_fails(self):
        self.stand_in(fail=True)
        with self.assertRaises(RuntimeError) as caught:
            build_drm_deb.build_in_container("podman", self.folder / "dist", ["amd64"], "1.2.0", MAINTAINER, 1700)
        self.assertIn("the build in podman's container failed", str(caught.exception))

    def test_refuses_folders_that_it_cannot_mount(self):
        self.stand_in()
        with self.assertRaises(ValueError) as caught:
            build_drm_deb.build_in_container("podman", self.folder / "a:b", ["amd64"], "1.2.0", MAINTAINER, 1700)
        self.assertIn("cannot mount", str(caught.exception))
        self.assertFalse(self.log.exists())

    def test_the_command_builds_both_architectures_by_default(self):
        self.stand_in()
        with contextlib.redirect_stdout(io.StringIO()) as output:
            status = build_drm_deb.main(["--container", "podman", "--maintainer", MAINTAINER,
                                         "--output", str(self.folder / "dist")])
        self.assertEqual(status, 0)
        version = build_deb.debian_version(build_deb.python_version(), build_deb.commit_build())
        self.assertEqual(output.getvalue().splitlines(),
                         [str(self.folder / "dist" / f"radiolack-drm_{version}_{architecture}.deb")
                          for architecture in ("amd64", "arm64")])

    def test_the_command_needs_its_container_tool(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}), \
                contextlib.redirect_stderr(io.StringIO()) as errors:
            status = build_drm_deb.main(["--container", "docker", "--maintainer", MAINTAINER,
                                         "--output", str(self.folder / "dist")])
        self.assertEqual(status, 1)
        self.assertIn("docker is missing", errors.getvalue())


@unittest.skipUnless(BUILDS, "dpkg-deb and a C compiler for amd64 or arm64, as on Debian and Ubuntu")
class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.folder = Path(temporary.name)
        cls.version = build_deb.debian_version(build_deb.python_version(), build_deb.commit_build())
        cls.epoch = build_deb.source_date_epoch()
        cls.package = build_drm_deb.build_here(cls.folder / "first", ARCHITECTURE, cls.version, MAINTAINER, cls.epoch)
        cls.tree = cls.folder / "tree"
        subprocess.run(["dpkg-deb", "-x", str(cls.package), str(cls.tree)], check=True, timeout=60)

    def field(self, name):
        return subprocess.run(["dpkg-deb", "--field", str(self.package), name], capture_output=True, text=True,
                              check=True, timeout=60).stdout.strip()

    def test_two_builds_are_identical(self):
        second = build_drm_deb.build_here(self.folder / "second", ARCHITECTURE, self.version, MAINTAINER, self.epoch)
        self.assertEqual(second.read_bytes(), self.package.read_bytes())

    def test_describes_a_package_of_this_architecture_that_follows_radiolack(self):
        self.assertEqual((self.field("Package"), self.field("Architecture"), self.field("Version")),
                         ("radiolack-drm", ARCHITECTURE, self.version))
        self.assertEqual(self.package.name, f"radiolack-drm_{self.version}_{ARCHITECTURE}.deb")
        self.assertTrue(self.version.startswith(build_deb.debian_version(radiolack.__version__)))
        self.assertEqual(self.field("Depends"), f"libc6 (>= 2.36), libfaad2, radiolack (= {self.version})")
        self.assertEqual(self.field("Maintainer"), MAINTAINER)
        self.assertEqual(self.field("Section"), "hamradio")

    def test_installs_the_library_and_its_notices(self):
        listing = subprocess.run(["dpkg-deb", "--contents", str(self.package)], capture_output=True, text=True,
                                 check=True, timeout=60).stdout.splitlines()
        files = {line.split()[-1].removeprefix("."): (line.split()[0], line.split()[1]) for line in listing
                 if not line.startswith("d")}
        self.assertEqual(files, {
            f"/usr/lib/{TRIPLET}/radiolack/libradiolack-drm.so": ("-rw-r--r--", "root/root"),
            "/usr/share/doc/radiolack-drm/copyright": ("-rw-r--r--", "root/root"),
            "/usr/share/doc/radiolack-drm/changelog.gz": ("-rw-r--r--", "root/root"),
        })
        self.assertEqual((self.tree / "usr/share/doc/radiolack-drm/copyright").read_text(),
                         (PACKAGING / "copyright").read_text())

    def test_every_file_carries_the_commits_date(self):
        for path in self.tree.rglob("*"):
            self.assertEqual(int(path.stat().st_mtime), self.epoch, path)

    def test_radiolack_loads_its_library(self):
        library = self.tree / "usr/lib" / TRIPLET / "radiolack" / drmlib.LIBRARY
        component = drmlib.load({drmlib.ENVIRONMENT: str(library)})
        self.assertEqual(component.path, library)
        # Stripped, without the compiler's notes, as Debian strips its libraries.
        sections = subprocess.run(["readelf", "-S", str(library)], capture_output=True, text=True, check=True,
                                  timeout=60).stdout
        self.assertNotIn(".symtab", sections)
        self.assertNotIn(".comment", sections)

    def test_the_command_builds_this_computers_architecture(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            status = build_drm_deb.main(["--maintainer", MAINTAINER, "--output", str(self.folder / "command")])
        self.assertEqual(status, 0)
        self.assertEqual(Path(output.getvalue().strip()).read_bytes(), self.package.read_bytes())


if __name__ == "__main__":
    unittest.main()
