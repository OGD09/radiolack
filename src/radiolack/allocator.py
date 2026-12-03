"""The C library's allocator, set for the engine's blocks.

Each block of samples makes arrays of several hundred kilobytes to a few
megabytes: the block without its DC offset, the filters' segments, their
spectra. Left to itself, glibc's allocator hands memory of that size back
to the system as soon as it is freed and asks for it again at the next
block, which the system gives zeroed, page by page: about 900 page faults
a block at 2.4 MS/s, 25,000 a second, and 2,800 a block at 8 MS/s, nearly
a third of what the blocks cost the processor (measured on 2026-12-02:
docs/design/scoping.md, Decisions). ``keep_freed_memory`` has it keep that
memory for the next block instead: Radiolack's process and each radio's
call it as they start, and hold a few megabytes more per receiver at
2.4 MS/s for it, 25 to 30 MB at 8 MS/s.

It sets two of glibc's thresholds, through ``mallopt``, and only together,
as either alone makes more page faults than neither: the size from which
an array gets a mapping of its own, given back as soon as it is freed
(``M_MMAP_THRESHOLD``), and the freed memory at the top of a heap beyond
which the heap shrinks (``M_TRIM_THRESHOLD``). Setting either also ends
glibc's own adjusting of both, which settles within reach of a block's
arrays: hence the page faults.

Nothing changes with another C library, with a glibc that refuses the
first threshold, as a 32-bit one does, or when the environment already sets
glibc's allocator (``MALLOC_TRIM_THRESHOLD_``, ``MALLOC_MMAP_THRESHOLD_``,
``MALLOC_TOP_PAD_``, ``MALLOC_MMAP_MAX_``, or the same in
``GLIBC_TUNABLES``): the user's settings stand.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping

# Above the largest array a block makes: between 4 and 8 MiB at 8 MS/s, the
# highest rate offered. glibc takes at most 32 MiB on a 64-bit system, and
# 512 KiB on a 32-bit one, where it refuses this one.
MMAP_THRESHOLD = 16 * 1024 * 1024
# Above what a block frees at once: about 19 MiB at 8 MS/s. A heap, the
# process's or a thread's, keeps at most this much freed memory at its top.
TRIM_THRESHOLD = 64 * 1024 * 1024

# mallopt's parameters (glibc's malloc.h).
_M_TRIM_THRESHOLD = -1
_M_MMAP_THRESHOLD = -3
# The environment's own settings of these thresholds, and of the two others
# that also end glibc's adjusting of them: variables, and tunables.
_VARIABLES = ("MALLOC_TRIM_THRESHOLD_", "MALLOC_MMAP_THRESHOLD_", "MALLOC_TOP_PAD_", "MALLOC_MMAP_MAX_")
_TUNABLES = ("glibc.malloc.trim_threshold", "glibc.malloc.mmap_threshold", "glibc.malloc.top_pad",
             "glibc.malloc.mmap_max")


def keep_freed_memory(environ: Mapping[str, str] | None = None,
                      mallopt: Callable[[int, int], int] | None = None) -> bool:
    """Have glibc's allocator keep the memory that the blocks' arrays free
    rather than hand it back to the system at every block (module
    docstring); whether it does from now on, for the whole process. Safe to
    repeat. ``environ`` stands in for the environment, and ``mallopt`` for
    the C library's, which is then not looked for."""
    if _set_by_user(os.environ if environ is None else environ):
        return False
    if mallopt is None:
        mallopt = _glibc_mallopt()
    if mallopt is None:
        return False
    # The mapping threshold first: a glibc that refuses it stays as it was,
    # whereas the trim threshold alone would map every array anew.
    if mallopt(_M_MMAP_THRESHOLD, MMAP_THRESHOLD) != 1:
        return False
    return mallopt(_M_TRIM_THRESHOLD, TRIM_THRESHOLD) == 1


def _set_by_user(environ: Mapping[str, str]) -> bool:
    """Whether the environment sets glibc's allocator thresholds itself."""
    tunables = environ.get("GLIBC_TUNABLES", "")
    return any(name in environ for name in _VARIABLES) or any(name in tunables for name in _TUNABLES)


def _glibc_mallopt() -> Callable[[int, int], int] | None:
    """glibc's ``mallopt``, or None with another C library, whose own
    ``mallopt``, if it has one, takes other parameters, and where ctypes
    cannot reach the C library."""
    try:
        if not os.confstr("CS_GNU_LIBC_VERSION").startswith("glibc"):
            return None
        import ctypes       # only here: a Python without it still runs Radiolack

        function = ctypes.CDLL(None).mallopt
        function.argtypes = (ctypes.c_int, ctypes.c_int)
        function.restype = ctypes.c_int
    except (AttributeError, ImportError, OSError, TypeError, ValueError):
        return None
    return function
