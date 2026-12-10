#!/usr/bin/env python3
"""Build radiolack-drm, the Debian package of the DRM decoder's compiled
component (docs/design/later-milestones.md, section 6), for amd64 and arm64.

The package installs one C library, drm/radiolack_drm.c compiled, as
/usr/lib/TRIPLET/radiolack/libradiolack-drm.so, which Radiolack loads
through ctypes (src/radiolack/drmlib.py), with the changelog and licence
notice that Debian keeps in /usr/share/doc/radiolack-drm. It depends on the
radiolack package of the same version, which suggests it, and on the C
library of Debian 12, which every supported system has.

    python3 packaging/build_drm_deb.py --container podman --maintainer "Name <address>"

builds both architectures as a release does, reproducibly: in Debian 12's
container image named by its digest (IMAGE), with the compilers and dpkg of
Debian's archive on one date (SNAPSHOT), arm64 cross-compiled there too, so
that anyone with Podman, or Docker (--container docker), builds the same
packages, byte for byte, from the same commit, and the owner checks a
release's packages so before signing them (publish_apt.py). The container
fetches its tools from snapshot.debian.org.

Without --container, or with --container none, the compilers of this
computer build the packages, for its own architecture by default: a quick
build for development and the tests, whose bytes differ from a release's.
The version, the maintainer and the dates follow build_deb.py: the same
commit gives radiolack and radiolack-drm the same version.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import build_deb     # beside this file

PACKAGE = "radiolack-drm"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = ROOT / "drm" / "radiolack_drm.c"
LIBRARY = "libradiolack-drm.so"     # as src/radiolack/drmlib.py looks for it
# Each architecture's multiarch triplet, which names its compilers and its library folder.
ARCHITECTURES = {"amd64": "x86_64-linux-gnu", "arm64": "aarch64-linux-gnu"}
# Debian 12 as Docker's official image of 2026-11-23 has it, by its digest,
# and Debian's archive on that day, from which the container installs its
# tools: a release builds the same bytes years later. Change both together,
# at a release of their own (its packages differ from the previous ones).
IMAGE = ("docker.io/library/debian:bookworm-20261123"
         "@sha256:1d04200c2ece1d4d75a2a6f8e11ebce7d86a2ae28b34bb2c9cbb3ee9f4953e75")
SNAPSHOT = "20261123T000000Z"
CONTAINER_TOOLS = ("python3", "gcc", "libc6-dev", "gcc-aarch64-linux-gnu", "libc6-dev-arm64-cross")
CONTAINERS = ("podman", "docker")
# Debian's hardening flags; no debugging information, so that the source's
# path leaves no trace in the library.
CFLAGS = ("-std=c11", "-O2", "-fPIC", "-Wall", "-Wextra", "-Werror", "-fstack-protector-strong",
          "-D_FORTIFY_SOURCE=2", "-fstack-clash-protection")
LDFLAGS = ("-shared", f"-Wl,-soname,{LIBRARY}", "-Wl,-z,relro", "-Wl,-z,now", "-Wl,--no-as-needed", "-lc")
# Debian 12's C library, the oldest of the supported systems, against which the container builds, and
# libfaad2, whose libfaad_drm.so.2 decodes DRM's AAC on the four supported systems (radiolack.drm.aac).
DEPENDS = ("libc6 (>= 2.36)", "libfaad2")
DESCRIPTION = """\
DRM decoding for Radiolack
 The compiled component of Radiolack's decoder of Digital Radio Mondiale,
 the digital broadcasts of long, medium and short wave: a library that
 Radiolack loads by itself, built for this architecture. Radiolack's DRM
 decoding needs it; the rest of Radiolack works without it. It brings
 libfaad2, which decodes DRM's AAC audio.
"""
# Run in the container with the version, the date, the maintainer and the
# architectures as arguments: Debian's archive on SNAPSHOT, its tools, then
# this file's build with them.
CONTAINER_SCRIPT = f"""\
rm -f /etc/apt/sources.list /etc/apt/sources.list.d/*
cat > /etc/apt/sources.list.d/snapshot.sources <<EOF
Types: deb
URIs: http://snapshot.debian.org/archive/debian/{SNAPSHOT}/
Suites: bookworm bookworm-updates
Components: main
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

Types: deb
URIs: http://snapshot.debian.org/archive/debian-security/{SNAPSHOT}/
Suites: bookworm-security
Components: main
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
EOF
cat > /etc/apt/apt.conf.d/90snapshot <<EOF
Acquire::Retries "5";
Acquire::Check-Valid-Until "false";
Acquire::http::Timeout "60";
EOF
apt-get -qq update
DEBIAN_FRONTEND=noninteractive apt-get -qq install -y --no-install-recommends {' '.join(CONTAINER_TOOLS)} > /dev/null
version=$1 epoch=$2 maintainer=$3
shift 3
for architecture in "$@"; do
    set -- "$@" --architecture "$architecture"
    shift
done
python3 /source/packaging/build_drm_deb.py --container none --version "$version" --epoch "$epoch" \\
    --maintainer "$maintainer" --output /output "$@"
"""


def compile_library(architecture: str, output: Path) -> Path:
    """The library for this architecture, compiled with this computer's
    compilers for it, stripped as Debian strips its libraries. Raises
    RuntimeError when a compiler is missing or fails."""
    triplet = ARCHITECTURES[architecture]
    compiler, strip = (_program(f"{triplet}-{name}", f"install the {architecture} C compiler")
                       for name in ("gcc", "strip"))
    output.mkdir(parents=True, exist_ok=True)
    library = output / LIBRARY
    # From the source's folder, by its name alone, as the source's path must not matter.
    result = subprocess.run([compiler, *CFLAGS, SOURCE.name, *LDFLAGS, "-o", str(library)], cwd=SOURCE.parent,
                            capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError(f"{compiler} failed: {result.stderr.strip() or result.returncode}")
    result = subprocess.run([strip, "--strip-unneeded", "--remove-section=.comment", "--remove-section=.note",
                             str(library)], capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(f"{strip} failed: {result.stderr.strip() or result.returncode}")
    return library


def stage(tree: Path, library: Path, architecture: str, version: str, maintainer: str, epoch: int) -> None:
    """Lay out the package's files and control files in ``tree``, all of
    them dated ``epoch``."""
    destination = tree / "usr/lib" / ARCHITECTURES[architecture] / "radiolack" / LIBRARY
    destination.parent.mkdir(parents=True)
    shutil.copyfile(library, destination)
    documentation = tree / "usr/share/doc" / PACKAGE
    build_deb._write(documentation / "copyright", (HERE / "copyright").read_text(encoding="utf-8"))
    build_deb._write(documentation / "changelog.gz",
                     build_deb._compress(build_deb.changelog(version, maintainer, epoch, PACKAGE)))
    tree.chmod(0o755)
    for path in tree.rglob("*"):
        path.chmod(0o755 if path.is_dir() else 0o644)
    files = sorted(path for path in tree.rglob("*") if path.is_file())
    installed_kib = sum((path.stat().st_size + 1023) // 1024 for path in files) + len(
        [path for path in tree.rglob("*") if path.is_dir()])
    control = [
        f"Package: {PACKAGE}",
        f"Version: {version}",
        f"Architecture: {architecture}",
        f"Maintainer: {build_deb.maintainer_field(maintainer)}",
        f"Installed-Size: {installed_kib}",
        f"Depends: {', '.join(DEPENDS)}, {build_deb.PACKAGE} (= {version})",
        "Section: hamradio",
        "Priority: optional",
        f"Description: {DESCRIPTION}",
    ]
    debian = tree / "DEBIAN"
    build_deb._write(debian / "control", "\n".join(control).rstrip("\n") + "\n")
    build_deb._write(debian / "md5sums", "".join(
        f"{hashlib.md5(path.read_bytes()).hexdigest()}  {path.relative_to(tree).as_posix()}\n" for path in files))
    debian.chmod(0o755)
    for path in (tree, *tree.rglob("*")):
        os.utime(path, (epoch, epoch))


def build_here(output: Path, architecture: str, version: str, maintainer: str, epoch: int) -> Path:
    """Build the package for this architecture with this computer's tools,
    into ``output``, and return its path. Raises RuntimeError when a tool is
    missing or fails."""
    dpkg_deb = _program("dpkg-deb", "build on Debian or Ubuntu")
    output.mkdir(parents=True, exist_ok=True)
    package = output / f"{PACKAGE}_{version}_{architecture}.deb"
    with tempfile.TemporaryDirectory() as temporary:
        library = compile_library(architecture, Path(temporary) / "build")
        tree = Path(temporary) / "tree"
        stage(tree, library, architecture, version, maintainer, epoch)
        # As build_deb.py builds the main package.
        result = subprocess.run([dpkg_deb, "--root-owner-group", "-Zxz", "-z6", "--build", str(tree), str(package)],
                                capture_output=True, text=True, timeout=300,
                                env={**os.environ, "SOURCE_DATE_EPOCH": str(epoch)})
    if result.returncode != 0:
        raise RuntimeError(f"dpkg-deb failed: {result.stderr.strip() or result.stdout.strip()}")
    return package


def build_in_container(tool: str, output: Path, architectures: list[str], version: str, maintainer: str,
                       epoch: int) -> list[Path]:
    """Build the packages for these architectures in the pinned container,
    run by ``tool`` (podman or docker), into ``output``, and return their
    paths. Raises RuntimeError when the tool is missing or the build fails,
    and ValueError for a folder that the tool cannot mount."""
    program = _program(tool, f"install {tool}")
    output.mkdir(parents=True, exist_ok=True)
    for folder in (ROOT, output.resolve()):
        if re.search(r"[:,\s]", str(folder)):
            raise ValueError(f"{tool} cannot mount {folder}: its path holds a colon, a comma or a space")
    result = subprocess.run([program, "run", "--rm", "--pull=missing",
                             "--volume", f"{ROOT}:/source:ro", "--volume", f"{output.resolve()}:/output",
                             IMAGE, "sh", "-euc", CONTAINER_SCRIPT, "sh", version, str(epoch),
                             build_deb.maintainer_field(maintainer), *architectures],
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=1800)
    if result.returncode != 0:
        raise RuntimeError(f"the build in {tool}'s container failed: {result.stderr.strip() or result.returncode}")
    packages = [output / f"{PACKAGE}_{version}_{architecture}.deb" for architecture in architectures]
    missing = [package.name for package in packages if not package.is_file()]
    if missing:
        raise RuntimeError(f"the build in {tool}'s container made no {', '.join(missing)}")
    return packages


def host_architecture() -> str:
    """This computer's Debian architecture. Raises RuntimeError when dpkg
    is missing, and ValueError for an architecture that the package does
    not support."""
    result = subprocess.run([_program("dpkg", "build on Debian or Ubuntu"), "--print-architecture"],
                            capture_output=True, text=True, timeout=60)
    architecture = result.stdout.strip()
    if architecture not in ARCHITECTURES:
        raise ValueError(f"{PACKAGE} is built for {', '.join(ARCHITECTURES)}, not {architecture or 'this computer'}")
    return architecture


def _program(name: str, advice: str) -> str:
    """The path of a program. Raises RuntimeError when it is missing."""
    path = shutil.which(name)
    if path is None:
        raise RuntimeError(f"{name} is missing: {advice}")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build radiolack-drm, the Debian package of the DRM decoder's "
                                                 "compiled component.")
    parser.add_argument("--output", type=Path, default=ROOT / "dist",
                        help="folder for the packages (default: dist in the repository)")
    parser.add_argument("--maintainer", default=build_deb.default_maintainer(),
                        help='"Name <address>" (default: from DEBFULLNAME and DEBEMAIL)')
    parser.add_argument("--container", choices=(*CONTAINERS, "none"), default="none",
                        help="build as a release does, in the pinned container that podman or docker runs "
                             "(default: none, with this computer's compilers)")
    parser.add_argument("--architecture", action="append", choices=tuple(ARCHITECTURES),
                        help="an architecture to build, repeated for several (default: amd64 and arm64 in the "
                             "container, this computer's otherwise)")
    # Given by the build outside the container to the one inside it.
    parser.add_argument("--version", help=argparse.SUPPRESS)
    parser.add_argument("--epoch", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not args.maintainer:
        parser.error('a maintainer is needed: give --maintainer "Name <address>", or set DEBFULLNAME and DEBEMAIL')
    try:
        maintainer = build_deb.maintainer_field(args.maintainer)
        version = args.version or build_deb.debian_version(build_deb.python_version(), build_deb.commit_build())
        epoch = args.epoch if args.epoch is not None else build_deb.source_date_epoch()
        if args.container == "none":
            architectures = list(dict.fromkeys(args.architecture or [host_architecture()]))
            packages = [build_here(args.output, architecture, version, maintainer, epoch)
                        for architecture in architectures]
        else:
            architectures = list(dict.fromkeys(args.architecture or ARCHITECTURES))
            packages = build_in_container(args.container, args.output, architectures, version, maintainer, epoch)
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:     # such as a timeout
        print(f"build_drm_deb: {error}", file=sys.stderr)
        return 1
    for package in packages:
        print(package)
    return 0


if __name__ == "__main__":
    sys.exit(main())
