"""The DRM decoder's compiled component (docs/design/later-milestones.md,
section 6): the library of the radiolack-drm package, found, loaded through
ctypes, its interface's version checked against Radiolack's and its
self-test run, or the reason why DRM is unavailable.

The Debian package radiolack-drm installs it as
/usr/lib/TRIPLET/radiolack/libradiolack-drm.so, TRIPLET being the system's
multiarch name, such as x86_64-linux-gnu, which Debian's Python gives.
``RADIOLACK_DRM_LIBRARY`` names another file instead, such as one built
from a checkout (packaging/build_drm_deb.py), and is then the only place
looked at.

    python3 -m radiolack.drmlib

says where the library was found and whether it passed, and exits with 1
when it is unavailable.
"""

from __future__ import annotations

import ctypes
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

PACKAGE = "radiolack-drm"                   # the Debian package that brings the library
LIBRARY = "libradiolack-drm.so"
ENVIRONMENT = "RADIOLACK_DRM_LIBRARY"       # another library's path, which replaces the package's
ABI = 1     # the interface's version that this Radiolack calls, drm/radiolack_drm.c's RADIOLACK_DRM_ABI
CHECK_VALUES = (0.5, -1.25, 3.0, 1e300, -0.0)


class Unavailable(Exception):
    """The compiled component cannot serve: its message says why, for the
    interface."""


@dataclass(frozen=True)
class Component:
    """The library, loaded and checked."""
    path: Path
    library: ctypes.CDLL


def candidates(environ: Mapping[str, str] = os.environ) -> list[Path]:
    """Where the library may be, in order: the file that
    ``RADIOLACK_DRM_LIBRARY`` names alone when it is set, otherwise the
    package's place for this system's architecture."""
    given = environ.get(ENVIRONMENT, "")
    if given:
        return [Path(given)]
    multiarch = getattr(sys.implementation, "_multiarch", "")
    return [Path("/usr/lib") / multiarch / "radiolack" / LIBRARY] if multiarch else []


def load(environ: Mapping[str, str] = os.environ) -> Component:
    """The first library found among the candidates, loaded and checked.
    Raises Unavailable when none is found, or when the one found does not
    load, has another interface's version or fails its self-test."""
    paths = candidates(environ)
    path = next((path for path in paths if path.is_file()), None)
    if path is None:
        if environ.get(ENVIRONMENT, ""):
            raise Unavailable(f"{ENVIRONMENT} names {paths[0]}, which is not a file")
        raise Unavailable(f"DRM needs the {PACKAGE} package, which is not installed")
    try:
        library = ctypes.CDLL(str(path))
        abi = library.radiolack_drm_abi
        check = library.radiolack_drm_check
    except (OSError, AttributeError) as error:
        raise Unavailable(f"{path} is not a library of {PACKAGE}: {error}") from None
    abi.argtypes, abi.restype = [], ctypes.c_int
    found = abi()
    if found != ABI:
        raise Unavailable(f"{path} has interface {found}, but this Radiolack needs {ABI}: "
                          f"install the {PACKAGE} of the same version as Radiolack")
    Array = ctypes.c_double * len(CHECK_VALUES)
    check.argtypes = [ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double), ctypes.c_int]
    check.restype = ctypes.c_int
    output = Array()
    status = check(Array(*CHECK_VALUES), output, len(CHECK_VALUES))
    expected = [2.0 * value for value in reversed(CHECK_VALUES)]
    if status != 0 or list(output) != expected or check(None, None, -1) != -1:
        raise Unavailable(f"{path} failed its self-test")
    return Component(path, library)


def main(environ: Mapping[str, str] = os.environ) -> int:
    try:
        component = load(environ)
    except Unavailable as error:
        print(f"DRM unavailable: {error}", file=sys.stderr)
        return 1
    print(f"{PACKAGE}: {component.path}, interface {ABI}, self-test passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
