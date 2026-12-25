"""Recordings: what the VFO plays, in WAV files, the receiver's raw I/Q,
in SigMF files, and a plugin's saved journal, in a text file; and the list
of the recordings in their folder.

Radiolack records only when an interface asks, never at start and never on
the simulated band (engine.py). A recording is written by a thread of its
own, so that a slow disk never holds up the receiver: the engine hands it
what comes, and the thread writes it about twice a second. Its files are
made with the first data, readable by the user only, and named after the
recording's start, in UTC, and its frequency; a name already taken gets
``-2``, ``-3`` and so on. A recording that ends before any data came leaves
no file.

An audio recording is a 16-bit mono WAV file at the audio rate, named after
the VFO's frequency and its mode, such as
``2026-11-14_15-30-45Z_145.500000MHz_NFM.wav``. The WAV header follows each
write, so that a crash leaves a file that plays.

An I/Q recording keeps the receiver's samples as they come, before
anything else, in a SigMF recording (https://sigmf.org): a ``.sigmf-data``
file of I/Q pairs, I first, in the receiver's own format, as SigMF names it
(``IQ_DATATYPES``): unsigned 8-bit samples as rtl_tcp sends them ("cu8"),
or a SoapySDR device's signed 8-bit or 16-bit integers or 32-bit floats
("ci8", "ci16_le", "cf32_le"); and a ``.sigmf-meta`` file, which gives the
format, the sample rate, the receiver, and a capture for each stretch of
samples: its first sample, its centre frequency and the UTC time it
started. A retune, and a gap in the samples, start a new capture. Integers
whose full scale is not their type's, such as a bladeRF's 12 bits in 16-bit
integers, are written as they come, and the metadata gives that full scale
in a field of Radiolack's own, ``radiolack:full_scale``, which
``core:extensions`` declares optional, as SigMF asks of a namespace other
than its core, which has no field for it. Both files are named after the
receiver's centre frequency and its sample rate, such as
``2026-11-14_15-30-45Z_145.000000MHz_2.400000MSps.sigmf-data``: the
format is the metadata's alone. The metadata is written whole, under a
temporary name then renamed, with the first samples, then after the
captures change, at most every META_INTERVAL_S, and at the end: a crash
leaves a recording that reads.

A plugin's channel recorded (docs/design/plugins.md, Inputs) is an I/Q
recording too, its samples as the plugin's channel filter gives them, in
32-bit floats, at that filter's rate, named after the channel's
frequency (``ChannelRecording``); a channel that follows a satellite's
Doppler keeps its own frequency in the captures, and the metadata notes
the Doppler that it followed in annotations of Radiolack's namespace,
``radiolack:doppler_hz``, from their first sample, once a second at most
while it changes. An I/Q recording of the folder, whatever program wrote
it, is read back for a plugin to decode (``IQReader``): its metadata
whole, its format, rate and captures, and its samples as the sources
give theirs.

A saved journal (docs/design/plugins.md, Saved journals) holds a line per
frame that a plugin decoded while it was saved, in the plugin's own
standard format, such as APRS's TNC2, each led by the UTC time its samples
were read, in ISO 8601 to the millisecond, and a space:
``2026-12-06T14:30:05.123Z QX0AA>APRS:>Status``. It is named after its
start and its plugin, such as ``2026-12-06_14-30-00Z_aprs.txt``, and
written as text in UTF-8, a frame's line breaks written as spaces, and
the bytes of a frame that are not UTF-8, which a plugin keeps as Python's
surrogate escapes (APRS's raw TNC2), written as they came. A journal in
JSON lines, the ISM sensors', holds each frame's object alone, its time
inside, in a ``.jsonl`` file, such as ``2026-12-14_14-30-00Z_ism.jsonl``,
and one in NMEA, AIS's, each sentence alone, led by its tag block of
time, in a ``.nmea`` file (``HEADLESS_SUFFIXES``). A journal whose lines
hold their time in a ``.txt`` file, FT8, FT4 and WSPR's as WSJT-X writes
them, is saved without the head too (``headless``). A journal in parts,
FT8, FT4 and WSPR's, FT8's and FT4's in one, is a file per part, its part after its
plugin, such as ``2026-12-21_14-30-00Z_ft8-wspr.txt``, made at its
part's first line, so that a mode that gives none makes no file; its
parts stop together, as one recording.

A plugin's image (docs/design/plugins.md, SSTV's images) is a PNG file
that the user saves, or that the plugin's Save every image writes as each
image ends, named after the image's start, its plugin and its label, its
mode in lower-case letters and digits, such as
``2026-12-08_14-30-00Z_sstv_pd120.png``. It is written at once, not by a
recording's thread, from a worker thread (``save_image``), when 2 GiB
stay free on its disk once written.

A recording does not start, or stops by itself, when less than 2 GiB stays
free on its disk (``space``): its thread checks the free space before each
write, against what it is about to write, so that the disk never goes
under 2 GiB through it, whatever the rate. An audio recording also stops
when its file reaches the WAV format's limit of 4 GiB (``full``), and both
stop on a disk error or a disk too slow for them (``disk``, with what went
wrong): more audio, or journal, waiting for the disk than PENDING_LIMIT_BYTES, or I/Q
than IQ_PENDING_S of it (IQ_PENDING_LIMIT_BYTES at least). The thread
writes what came about twice a second, and as soon as WRITE_BATCH_BYTES
wait, so that it keeps up with 64 MB a second, a SoapySDR device's 8 MS/s
in 32-bit floats, on a disk that does.

The recordings go to ``$XDG_DATA_HOME/radiolack/recordings``, or
``~/.local/share/radiolack/recordings`` when that variable is unset or not
an absolute path, made when needed and readable by the user only, unless
the user chose another folder, which must exist. The list shows the latest
LIST_LIMIT recordings of the folder, the newest first: the regular files
named as Radiolack names them, which alone are downloaded or deleted. An
I/Q recording is listed and deleted as its data file, with its metadata,
whose format gives its length; a journal, with its plugin and its size.
"""

from __future__ import annotations

import contextlib
import errno
import json
import logging
import math
import os
import re
import stat
import struct
import tempfile
import threading
import time
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO, NamedTuple

import numpy as np

from . import __version__
from .demod import MODES
from .report import is_unreported, unreported
from .rtltcp import finite_number
from .store import shown_path, sync_directory

FOLDER_NAME = "recordings"
MIN_FREE_BYTES = 2 * 1024 ** 3      # a recording does not start, or stops, with less free on its disk
# A canonical 44-byte header: RIFF, the "fmt " chunk of 16-bit PCM, then the data chunk's header.
WAV_HEADER = struct.Struct("<4sI4s4sIHHIIHH4sI")
WAV_DATA_LIMIT = (0xFFFFFFFF - (WAV_HEADER.size - 8)) & ~1     # RIFF sizes are 32-bit: 4 GiB
LIST_LIMIT = 500                    # the recordings listed, the latest
WRITE_INTERVAL_S = 0.5              # the thread writes what came this often,
WRITE_BATCH_BYTES = 4 * 1024 * 1024 # or as soon as this much waits
SPACE_CHECK_S = 1.0                 # it checks the free space before each write, and this often meanwhile
PENDING_LIMIT_BYTES = 16 * 1024 * 1024      # audio waiting for the disk: more stops the recording
IQ_PENDING_S = 2.0                  # I/Q waiting for the disk: more than this many seconds of it stops the
IQ_PENDING_LIMIT_BYTES = 64 * 1024 * 1024   # recording, or than this when more: 14 s at 2.4 MS/s in 8 bits
META_INTERVAL_S = 5.0               # an I/Q recording's metadata follows its captures this often
SIGMF_VERSION = "1.0.0"             # the SigMF version the metadata follows, its readers' oldest
# The I/Q formats recorded, as SigMF names them, with the bytes of an I/Q
# pair in each: rtl_tcp's unsigned bytes, and a SoapySDR device's CS8, CS16
# and CF32, in the computer's byte order.
IQ_DATATYPES = {"cu8": 2, "ci8": 2, "ci16_le": 4, "ci16_be": 4, "cf32_le": 8, "cf32_be": 8}
EXTENSION = {"name": "radiolack", "version": "1.0.0", "optional": True}   # Radiolack's namespace, for SigMF
FULL_SCALE_FIELD = "radiolack:full_scale"   # an integer format's full scale, where it is not its type's
DOPPLER_FIELD = "radiolack:doppler_hz"      # an annotation's: the Doppler shift that a channel followed from it
DOPPLER_INTERVAL_S = 1.0            # a channel's recording notes the Doppler it follows this often at most
CHANNEL_DATATYPE = "cf32_le"        # a plugin's channel recorded: its complex64 samples as they come
READ_BLOCK_S = 0.1                  # a recording that a plugin decodes is read this much at a time
META_READ_LIMIT_BYTES = 16 * 1024 * 1024    # an I/Q recording's metadata, read whole for a plugin to decode
SAMPLES_MAX = 2 ** 62               # no file holds more: a capture's first sample beyond it is no sample's
# Each format's component and full scale, as the sources give them, but rtl_tcp's unsigned bytes.
_COMPONENTS = {"ci8": (np.dtype(np.int8), 128.0), "ci16_le": (np.dtype("<i2"), 32768.0),
               "ci16_be": (np.dtype(">i2"), 32768.0), "cf32_le": (np.dtype("<f4"), 1.0),
               "cf32_be": (np.dtype(">f4"), 1.0)}
META_HEAD_BYTES = 65536             # of an I/Q recording's metadata, read for its format in the list
IQ_MODE = "I/Q"                     # an I/Q recording's mode in the list
JOURNAL_SUFFIX = ".txt"
JSON_LINES_SUFFIX = ".jsonl"          # a journal whose lines are JSON objects, their time inside
NMEA_SUFFIX = ".nmea"               # a journal whose lines are NMEA sentences, each led by its tag block of time
HEADLESS_SUFFIXES = (JSON_LINES_SUFFIX, NMEA_SUFFIX)    # the journals whose lines hold their time, without the head
IMAGE_SUFFIX = ".png"
DATA_SUFFIX = ".sigmf-data"
META_SUFFIX = ".sigmf-meta"
MAX_COUNT = 999                     # recordings of the same name, -2 to -999 after the first
FOLDER_PATH_LIMIT = 4096            # characters in a folder that a user gives
_SAMPLE_BYTES = 2                   # 16-bit mono
_START = r"(?P<start>\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})Z_(?P<mhz>\d{1,5}\.\d{6})MHz_"
_COUNT = r"(?:-(?P<count>[1-9]\d{0,2}))?"
_AUDIO_NAME = re.compile(_START + "(?P<mode>" + "|".join(MODES) + ")" + _COUNT + r"\.wav")
_IQ_NAME = re.compile(_START + r"(?P<msps>\d{1,3}\.\d{6})MSps" + _COUNT + r"\.(?P<part>sigmf-data|sigmf-meta)")
# A plugin's id: letters, digits and underscores, a letter first (plugins/core.py).
_LINE_BREAK = re.compile(r"\r\n|[\r\n]")     # within a journal's frame
# A journal in parts: its part after its plugin's id, lower-case letters and digits, a letter first, unlike a count.
_JOURNAL_NAME = re.compile(r"(?P<start>\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})Z_(?P<plugin>[A-Za-z][A-Za-z0-9_]{0,63})"
                           r"(?:-(?P<journal_part>[a-z][a-z0-9]{0,15}))?" + _COUNT + r"\.(?P<part>txt|jsonl|nmea)")
# A plugin's image: its plugin's id, then its label, lower-case letters and digits.
_IMAGE_NAME = re.compile(r"(?P<start>\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})Z_(?P<plugin>[A-Za-z][A-Za-z0-9_]{0,63})"
                         r"_(?P<label>[a-z0-9]{1,32})(?:-(?P<view>[a-z][a-z0-9]{0,15}))?" + _COUNT + r"\.png")
# SigMF's datatype: in the global object alone, which comes first in the metadata Radiolack writes.
_DATATYPE = re.compile(rb'"core:datatype"\s*:\s*"([a-z0-9_]{1,16})"')

log = logging.getLogger(__name__)

# What the engine is told from a recording's thread, as (recording, event, value):
# "opened" with the file's name, then "stopped" with (reason or None, detail).
Report = Callable[["Recording", str, Any], None]


def default_folder(environ: Mapping[str, str] | None = None) -> Path:
    """The folder Radiolack records into unless the user chose another."""
    environ = os.environ if environ is None else environ
    base = environ.get("XDG_DATA_HOME", "")
    if base and os.path.isabs(base):
        return Path(base) / "radiolack" / FOLDER_NAME
    home = environ.get("HOME")
    return (Path(home) if home else Path.home()) / ".local" / "share" / "radiolack" / FOLDER_NAME


def recording_name(started: float, frequency_hz: float, mode: str, count: int = 1) -> str:
    """The name of an audio recording started at ``started`` (Unix time) on
    ``frequency_hz`` in ``mode``: the ``count``-th of that name."""
    return f"{_stamp(started)}_{frequency_hz / 1e6:.6f}MHz_{mode}{_suffix(count)}.wav"


def iq_name(started: float, frequency_hz: float, rate_hz: float, count: int = 1) -> str:
    """The name of the data file of an I/Q recording started at ``started``
    (Unix time) on ``frequency_hz`` at ``rate_hz`` samples per second: the
    ``count``-th of that name. ``meta_name`` gives its metadata's."""
    return f"{_stamp(started)}_{frequency_hz / 1e6:.6f}MHz_{rate_hz / 1e6:.6f}MSps{_suffix(count)}{DATA_SUFFIX}"


def journal_name(started: float, plugin_id: str, count: int = 1, *, suffix: str = JOURNAL_SUFFIX,
                 part: str = "") -> str:
    """The name of the journal of the plugin ``plugin_id`` saved from
    ``started`` (Unix time): the ``count``-th of that name, ``suffix``
    its format's, ``.jsonl`` for JSON lines, ``.nmea`` for NMEA; for a
    journal in parts, ``part``'s file."""
    return f"{_stamp(started)}_{plugin_id}{f'-{part}' if part else ''}{_suffix(count)}{suffix}"


def image_label(text: str) -> str:
    """An image's label in its file's name: ``text``, such as its mode,
    in lower-case letters and digits alone, 32 at most, "image" when none
    is left."""
    label = "".join(character for character in text.lower() if character.isascii() and character.isalnum())
    return label[:32] or "image"


def image_name(started: float, plugin_id: str, label: str, count: int = 1, view: str = "") -> str:
    """The name of the image of the plugin ``plugin_id`` started at
    ``started`` (Unix time), labelled ``label`` (``image_label``), and
    ``view``, if any, for one of an image's views, such as a Meteor-M
    pass's channel, "n24-ch1": the ``count``-th of that name."""
    viewed = f"-{view}" if view else ""
    return f"{_stamp(started)}_{plugin_id}_{label}{viewed}{_suffix(count)}{IMAGE_SUFFIX}"


def journal_line(time_s: float, frame: str) -> str:
    """A journal's line: the frame ``frame``, as its plugin's format writes
    it, read at ``time_s`` (Unix time), with its line break; a carriage
    return or a line feed within it written as a space, every other
    character kept, Mic-E's 0x1C to 0x1F included."""
    return f"{_utc(time_s)} {_LINE_BREAK.sub(' ', frame)}\n"


def _journal_bytes(lines: Sequence[tuple[float, str]], headless: bool = False) -> bytes:
    """A batch of a journal's lines as the file holds them: UTF-8, the bytes
    that a frame kept as surrogate escapes given back as they came; with
    ``headless``, each frame alone, a JSON object or an NMEA sentence that
    holds its time, without the common head."""
    if headless:
        text = "".join(f"{_LINE_BREAK.sub(' ', frame)}\n" for _, frame in lines)
    else:
        text = "".join(journal_line(time_s, frame) for time_s, frame in lines)
    try:
        return text.encode("utf-8", errors="surrogateescape")
    except UnicodeEncodeError:      # a lone surrogate that escapes no byte
        return text.encode("utf-8", errors="replace")


def meta_name(data_name: str) -> str:
    """The name of the metadata of the I/Q recording whose data file is ``data_name``."""
    if not data_name.endswith(DATA_SUFFIX):
        raise ValueError(f"{data_name} is not an I/Q recording's data")
    return data_name.removesuffix(DATA_SUFFIX) + META_SUFFIX


def _stamp(started: float) -> str:
    return time.strftime("%Y-%m-%d_%H-%M-%SZ", time.gmtime(started))


def _suffix(count: int) -> str:
    return "" if count == 1 else f"-{count}"


class _Named(NamedTuple):
    """What a recording's file name tells."""
    started: int            # Unix time
    frequency_hz: int | None    # none for a journal
    mode: str               # the audio's mode, IQ_MODE, or a journal's or an image's plugin's id
    count: int              # 1, then 2 and on for the names already taken
    part: str               # "wav", "sigmf-data", "sigmf-meta" (I/Q), "txt", "jsonl" (a journal), "png" (an image)
    rate_hz: int | None     # an I/Q recording's sample rate


def _named(name: object) -> _Named | None:
    """What ``name`` tells, if Radiolack could have named a recording's file
    so; None otherwise."""
    if not isinstance(name, str):
        return None
    match = (_AUDIO_NAME.fullmatch(name) or _IQ_NAME.fullmatch(name) or _JOURNAL_NAME.fullmatch(name)
             or _IMAGE_NAME.fullmatch(name))
    if match is None:
        return None
    try:
        started = datetime.strptime(match["start"], "%Y-%m-%d_%H-%M-%S").replace(tzinfo=timezone.utc)
    except ValueError:      # such as a 13th month
        return None
    count = int(match["count"] or 1)
    if match.re is _JOURNAL_NAME:
        return _Named(int(started.timestamp()), None, match["plugin"], count, match["part"], None)
    if match.re is _IMAGE_NAME:
        return _Named(int(started.timestamp()), None, match["plugin"], count, "png", None)
    # Six decimals of MHz or MS/s: their digits are hertz, or samples per second.
    frequency_hz = int(match["mhz"].replace(".", ""))
    if match.re is _AUDIO_NAME:
        return _Named(int(started.timestamp()), frequency_hz, match["mode"], count, "wav", None)
    rate_hz = int(match["msps"].replace(".", ""))
    if not rate_hz:
        return None
    return _Named(int(started.timestamp()), frequency_hz, IQ_MODE, count, match["part"], rate_hz)


def is_recording_name(name: object) -> bool:
    """Whether ``name`` is named as Radiolack names its recordings, as listed
    and deleted: a WAV file, an I/Q recording's data file, a journal or an
    image."""
    named = _named(name)
    return named is not None and named.part != "sigmf-meta"


def is_recording_file(name: object) -> bool:
    """Whether ``name`` is named as Radiolack names its recordings' files, to
    download: a recording's, or an I/Q recording's metadata."""
    return _named(name) is not None


def chosen_folder(value: object) -> Path | None:
    """The recordings folder that a user gave, checked for its form: a full
    path, ``~`` standing for the home folder; None for the default (null or
    an empty text). Raises ValueError, saying why."""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or len(value) > FOLDER_PATH_LIMIT or "\0" in value:
        raise ValueError("the recordings folder is a path, such as ~/Music/Radiolack")
    path = os.path.expanduser(value.strip())
    if not os.path.isabs(path):
        raise ValueError("give the folder's full path, such as ~/Music/Radiolack or /media/radio")
    return Path(path)


def check_folder(folder: Path) -> None:
    """Raise ValueError, saying why, unless ``folder`` is a folder that
    Radiolack may write into. For a worker thread: the disk may be slow."""
    shown = shown_path(folder)
    try:
        info = os.stat(folder)
    except FileNotFoundError:
        raise ValueError(f"{shown} does not exist") from None
    except OSError as error:
        raise ValueError(f"{shown} cannot be reached: {_reason(error)}") from None
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError(f"{shown} is not a folder")
    if not os.access(folder, os.W_OK | os.X_OK):
        raise ValueError(f"Radiolack may not write into {shown}")


def free_bytes(folder: Path) -> int | None:
    """The space free for Radiolack on the disk of ``folder``, or of its
    nearest folder that exists; None when it cannot be known."""
    path = folder
    while True:
        try:
            info = os.statvfs(path)
        except FileNotFoundError:
            if path.parent == path:
                return None
            path = path.parent
        except OSError:
            return None
        else:
            return info.f_bavail * info.f_frsize


def list_recordings(folder: Path, running: Collection[str] = (), limit: int = LIST_LIMIT) -> dict[str, Any]:
    """The recordings of ``folder``, the latest ``limit`` of them, the newest
    first, ``running`` holding the files of the recordings that run, how
    many others it holds, the free space and what went wrong reading it: the
    recordings message's fields (docs/design/protocol.md). For a worker
    thread."""
    found: dict[str, _Named] = {}
    problem = ""
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                named = _named(entry.name)
                # An I/Q recording is listed as its data file.
                if named is not None and named.part != "sigmf-meta" and entry.is_file(follow_symlinks=False):
                    found[entry.name] = named
    except FileNotFoundError:
        pass        # nothing recorded there yet
    except OSError as error:
        problem = f"{shown_path(folder)} cannot be read: {_reason(error)}."
    # In the order they started.
    names = sorted(found, key=lambda name: (found[name].started, found[name].count, name), reverse=True)
    files = [described for name in names[:limit]
             if (described := _describe(folder, name, found[name], name in running)) is not None]
    return {"files": files, "more": max(0, len(names) - limit), "free_bytes": free_bytes(folder),
            "problem": problem}


def delete_recording(folder: Path, name: str) -> None:
    """Delete the recording ``name`` of ``folder``: an I/Q recording's data
    file, with its metadata. Raises ValueError for a file that is not a
    recording, FileNotFoundError when it is no longer there and OSError when
    it cannot be deleted. For a worker thread."""
    if not is_recording_name(name):
        raise ValueError("not a recording")
    path = folder / name
    if not stat.S_ISREG(os.lstat(path).st_mode):
        raise ValueError(f"{name} is not a recording")
    if name.endswith(DATA_SUFFIX):
        # The metadata first: a failure leaves the data, which the list shows.
        meta = folder / meta_name(name)
        with contextlib.suppress(FileNotFoundError):
            if stat.S_ISREG(os.lstat(meta).st_mode):
                os.unlink(meta)
    os.unlink(path)


def open_recording(folder: Path, name: str) -> tuple[BinaryIO, int]:
    """The recording's file ``name`` of ``folder``, open for reading, and its
    size. Raises FileNotFoundError when there is no such file, a link or
    another kind of file included, and OSError when it cannot be read. For
    a worker thread."""
    if not is_recording_file(name):
        raise FileNotFoundError(errno.ENOENT, "not a recording", name)
    try:
        # Without following a link, and without waiting for a named pipe's writer.
        descriptor = os.open(folder / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise FileNotFoundError(errno.ENOENT, "not a recording", name) from None
        raise
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise FileNotFoundError(errno.ENOENT, "not a recording", name)
        os.set_blocking(descriptor, True)
        return os.fdopen(descriptor, "rb"), info.st_size
    except BaseException:
        os.close(descriptor)
        raise


def save_image(folder: Path, started: float, plugin_id: str, label: str, data: bytes, *,
               make_folder: bool, view: str = "") -> str:
    """Write the image ``data``, a PNG file's bytes, of the plugin
    ``plugin_id``, started at ``started`` (Unix time), its name labelled
    after ``label``, such as its mode (``image_label``), and ``view``, one
    of an image's views, such as "ch1", into ``folder``,
    which it makes first if ``make_folder``, under the first name not
    taken, readable by the user only; returns its name. Raises ValueError, saying why, when less than
    MIN_FREE_BYTES would stay free on its disk or for a plugin's id that
    no name takes, and OSError on a disk error, leaving no file. For a
    worker thread."""
    label, view = image_label(label), image_label(view) if view else ""
    if _IMAGE_NAME.fullmatch(image_name(started, plugin_id, label, view=view)) is None:
        raise ValueError(f"no image named after a plugin named {plugin_id!r}"
                         + (f" and a view named {view!r}" if view else ""))
    if make_folder:
        _make_folders(folder)
    info = os.statvfs(folder)
    if info.f_bavail * info.f_frsize - len(data) < MIN_FREE_BYTES:
        raise ValueError("less than 2 GiB would stay free on its disk")
    for count in range(1, MAX_COUNT + 1):
        name = image_name(started, plugin_id, label, count, view)
        descriptor = _new_file(folder / name)
        if descriptor is None:
            continue
        try:
            _write_all(descriptor, data)
            os.fsync(descriptor)
        except BaseException:
            os.close(descriptor)
            with contextlib.suppress(OSError):
                os.unlink(folder / name)
            raise
        os.close(descriptor)
        return name
    raise FileExistsError(errno.EEXIST, "every name for this image is taken")


def wav_header(rate_hz: int, data_bytes: int) -> bytes:
    """The header of a 16-bit mono WAV file at ``rate_hz`` with ``data_bytes`` of audio."""
    return WAV_HEADER.pack(b"RIFF", WAV_HEADER.size - 8 + data_bytes, b"WAVE", b"fmt ", 16, 1, 1, rate_hz,
                           rate_hz * _SAMPLE_BYTES, _SAMPLE_BYTES, 8 * _SAMPLE_BYTES, b"data", data_bytes)


def wav_seconds(header: bytes, size: int) -> float | None:
    """The length in seconds, to the tenth, of the 16-bit PCM WAV file of
    ``size`` bytes whose first bytes are ``header``, as Radiolack writes
    them; None for another file."""
    if len(header) < WAV_HEADER.size:
        return None
    riff, _, wave, fmt, fmt_bytes, form, channels, rate, _, align, bits, data, data_bytes = \
        WAV_HEADER.unpack_from(header)
    if ((riff, wave, fmt, data) != (b"RIFF", b"WAVE", b"fmt ", b"data") or (fmt_bytes, form, bits) != (16, 1, 16)
            or not rate or align != channels * _SAMPLE_BYTES or not align):
        return None
    # A crash leaves the header behind the audio after it, by up to a write.
    audio_bytes = max(0, min(data_bytes, size - WAV_HEADER.size))
    return round(audio_bytes / (rate * align), 1)


class Recording:
    """What both kinds of recordings share: a thread of their own writes
    what the engine hands over into ``folder``, which it makes first if
    ``make_folder``, the default folder's way. ``started`` and
    ``frequency_hz`` name the files. The thread tells ``report`` of its file
    once made, and that it stopped, with the reason when it stopped by
    itself. ``file`` is for the engine, which sets it once told.
    ``description`` names it in the output, never by its file, whose name
    holds the frequency, as a problem report repeats the output; what is
    logged of one started or stopped for a satellite's pass stays out of
    the reports from then on (``unreported``, report.py)."""

    kind = ""
    description = "the recording"

    def __init__(self, folder: Path, started: float, frequency_hz: float | None, *, make_folder: bool,
                 report: Report) -> None:
        self.folder = folder
        self.started = started
        self.frequency_hz = frequency_hz
        self.file: str | None = None
        self.unreported = is_unreported()
        self._make_folder = make_folder
        self._report = report
        self._lock = threading.Lock()
        self._wake = threading.Condition(self._lock)
        # Shared with the thread, under the lock.
        self._items: list[Any] = []
        self._pending = 0               # bytes in _items
        self._stopping = False
        # The thread's own.
        self._descriptor: int | None = None
        self._thread = threading.Thread(target=self._run, name=f"radiolack-{self.kind}-recording", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """Write what came, then close the files. Safe to repeat."""
        with self._lock:
            self.unreported = self.unreported or is_unreported()
            self._stopping = True
            self._wake.notify()

    def join(self, timeout: float | None = None) -> bool:
        """Wait for the thread to end; returns whether it did."""
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def _queue(self, item: Any, size: int, limit: int) -> bool:
        """Hand ``item``, of ``size`` bytes, to the thread; False, taking
        nothing, when more than ``limit`` bytes would wait for the disk."""
        with self._lock:
            if self._pending + size > limit:
                return False
            self._items.append(item)
            self._pending += size
            if self._pending >= WRITE_BATCH_BYTES:
                self._wake.notify()
        return True

    def _consume(self, items: list[Any]) -> str | None:
        """Write ``items``, making the file first; the reason to stop, if any."""
        raise NotImplementedError

    def _run(self) -> None:
        reason: str | None = None
        detail = ""
        try:
            reason = self._prepare()
            checked_s = time.monotonic()
            while reason is None:
                items, size, stopping = self._take()
                # Before each write, against what it writes: whatever the
                # rate, the disk keeps MIN_FREE_BYTES; and meanwhile, as
                # other programs may fill it.
                if items or time.monotonic() - checked_s >= SPACE_CHECK_S:
                    checked_s = time.monotonic()
                    if self._free_bytes() - size < MIN_FREE_BYTES:
                        reason = "space"
                        break
                if items:
                    reason = self._consume(items)
                    if reason is not None:
                        break
                if stopping:
                    break
        except OSError as error:
            reason, detail = "disk", _reason(error)
        except Exception:
            with unreported(self.unreported):
                log.exception("the recording stopped on an error")
            reason, detail = "disk", "an unexpected error, which Radiolack's error output gives"
        problem = self._close()
        if problem and reason is None:
            reason, detail = "disk", problem
        self._report(self, "stopped", (reason, detail))

    def _prepare(self) -> str | None:
        """Make the default folder if needed; "space" when its disk is short of space."""
        if self._make_folder:
            _make_folders(self.folder)
        return "space" if self._free_bytes() < MIN_FREE_BYTES else None

    def _take(self) -> tuple[list[Any], int, bool]:
        """What came, its bytes, and whether to stop: once WRITE_INTERVAL_S
        passed, WRITE_BATCH_BYTES came or a stop was asked."""
        with self._lock:
            if not self._stopping and self._pending < WRITE_BATCH_BYTES:
                self._wake.wait(WRITE_INTERVAL_S)
            items, size = self._items, self._pending
            self._items, self._pending = [], 0
            return items, size, self._stopping

    def _free_bytes(self) -> int:
        info = os.fstatvfs(self._descriptor) if self._descriptor is not None else os.statvfs(self.folder)
        return info.f_bavail * info.f_frsize

    def _close(self) -> str:
        """Close the file once it reached the disk; what went wrong, or ""."""
        descriptor, self._descriptor = self._descriptor, None
        if descriptor is None:
            return ""
        problem = ""
        try:
            os.fsync(descriptor)
        except OSError as error:
            problem = _reason(error)
        try:
            os.close(descriptor)
        except OSError as error:
            problem = problem or _reason(error)
        return problem


class AudioRecording(Recording):
    """A recording of the VFO's audio into a WAV file, named after
    ``started``, ``frequency_hz`` and ``mode``."""

    kind = "audio"
    description = "the audio recording"

    def __init__(self, folder: Path, started: float, frequency_hz: float, mode: str, *,
                 make_folder: bool, report: Report) -> None:
        super().__init__(folder, started, frequency_hz, make_folder=make_folder, report=report)
        self.mode = mode
        self._data = 0                  # bytes of audio written, the thread's own

    def write(self, pcm: bytes, rate_hz: int) -> bool:
        """Hand over 16-bit audio at ``rate_hz``, which the first audio sets
        for the whole recording. Returns False, taking nothing, when too much
        already waits for the disk."""
        return self._queue((pcm, rate_hz), len(pcm), PENDING_LIMIT_BYTES)

    def _consume(self, items: list[tuple[bytes, int]]) -> str | None:
        if self._descriptor is None:
            self._create(items[0][1])
        return None if self._append(b"".join(pcm for pcm, _ in items)) else "full"

    def _create(self, rate_hz: int) -> None:
        """Make the file, under the first name not taken, with its header."""
        for count in range(1, MAX_COUNT + 1):
            name = recording_name(self.started, self.frequency_hz, self.mode, count)
            descriptor = _new_file(self.folder / name)
            if descriptor is None:
                continue
            self._descriptor = descriptor
            _write_all(descriptor, wav_header(rate_hz, 0))
            self._report(self, "opened", name)
            return
        raise FileExistsError(errno.EEXIST, "every name for this recording is taken")

    def _append(self, data: bytes) -> bool:
        """Write ``data`` and bring the header up to date; returns False once
        the file is full, with what fitted written."""
        descriptor = self._descriptor
        room = WAV_DATA_LIMIT - self._data
        full = len(data) > room
        if full:
            data = data[:room]
        _write_all(descriptor, data)
        self._data += len(data)
        os.pwrite(descriptor, struct.pack("<I", WAV_HEADER.size - 8 + self._data), 4)
        os.pwrite(descriptor, struct.pack("<I", self._data), WAV_HEADER.size - 4)
        return not full


class IQRecording(Recording):
    """A recording of the receiver's raw I/Q into a SigMF recording, named
    after ``started``, ``frequency_hz``, the receiver's centre frequency, and
    ``rate_hz``, its sample rate, which stays the same throughout.
    ``hardware`` names the receiver in the metadata: the engine may change
    it, before handing the samples that follow a gap. ``datatype``, one of
    IQ_DATATYPES, is the samples' format, and ``full_scale`` an integer
    format's full scale where it is not its type's, or None; with
    ``datatype`` None, the format is the first that ``take_format`` gives,
    before the first samples."""

    kind = "iq"
    description = "the I/Q recording"

    def __init__(self, folder: Path, started: float, frequency_hz: float, rate_hz: float, *, hardware: str,
                 make_folder: bool, report: Report, datatype: str | None = "cu8",
                 full_scale: float | None = None) -> None:
        super().__init__(folder, started, frequency_hz, make_folder=make_folder, report=report)
        self.rate_hz = rate_hz
        self.hardware = hardware
        self.datatype: str | None = None
        self.full_scale: float | None = None
        if datatype is not None:
            self.take_format(datatype, full_scale)
        # The thread's own.
        self._meta: str | None = None           # the metadata's name, once the data file is made
        self._samples = 0                       # I/Q pairs written
        self._captures: list[dict[str, Any]] = []
        self._centre_hz: float | None = None    # that of the latest capture
        self._meta_due = False                  # the captures changed since the metadata was written
        self._meta_next_s = 0.0                 # when it may be written again
        self._annotations: list[dict[str, Any]] = []    # the Doppler that a channel followed (DOPPLER_FIELD)
        self._doppler: tuple[int, int] | None = None    # the latest noted: its first sample and its shift

    @property
    def pair_bytes(self) -> int | None:
        """The bytes of an I/Q pair, once the format is known."""
        return None if self.datatype is None else IQ_DATATYPES[self.datatype]

    def take_format(self, datatype: str, full_scale: float | None) -> bool:
        """Whether samples in ``datatype`` at ``full_scale`` (None: their
        type's) may be handed over: the first format given becomes the
        recording's, and only that one may. Raises ValueError for a format
        that SigMF does not name or a full scale that is not a positive
        number."""
        if datatype not in IQ_DATATYPES:
            raise ValueError(f"no I/Q recording in {datatype}")
        if full_scale is not None and not (math.isfinite(full_scale) and full_scale > 0):
            raise ValueError(f"no full scale of {full_scale}")
        with self._lock:
            if self.datatype is None:
                self.datatype, self.full_scale = datatype, full_scale
                return True
            return (self.datatype, self.full_scale) == (datatype, full_scale)

    def write(self, data: bytes, centre_hz: float, when_s: float, joined: bool,
              doppler_hz: float | None = None) -> bool:
        """Hand over raw samples: whole I/Q pairs in the recording's format,
        I first, taken on ``centre_hz``, which came at ``when_s`` (Unix
        time), and whether they follow those handed before without a gap;
        for a plugin's channel that follows a satellite, the Doppler shift
        it followed from ``centre_hz``, which the metadata notes, rounded to
        the hertz, every DOPPLER_INTERVAL_S at most while it changes.
        Returns False, taking nothing, when too much already waits for the
        disk. Raises ValueError before the format is known."""
        pair_bytes = self.pair_bytes
        if pair_bytes is None:
            raise ValueError("an I/Q recording's format comes before its samples")
        limit = max(IQ_PENDING_LIMIT_BYTES, round(IQ_PENDING_S * self.rate_hz * pair_bytes))
        return self._queue((data, centre_hz, when_s, joined, doppler_hz), len(data), limit)

    def _consume(self, items: list[tuple[bytes, float, float, bool, float | None]]) -> str | None:
        pair_bytes = self.pair_bytes
        assert pair_bytes is not None       # set before the first samples
        for data, centre_hz, when_s, joined, doppler_hz in items:
            if self._descriptor is None:
                self._create()
            if not joined or centre_hz != self._centre_hz:
                # The first sample came the chunk's length before the chunk ended.
                first_s = when_s - len(data) / pair_bytes / self.rate_hz
                self._captures.append({"core:sample_start": self._samples, "core:frequency": _number(centre_hz),
                                       "core:datetime": _utc(first_s)})
                self._centre_hz = centre_hz
                self._meta_due = True
            if doppler_hz is not None:
                self._note_doppler(round(doppler_hz))
            _write_all(self._descriptor, data)
            self._samples += len(data) // pair_bytes
        if self._meta_due and time.monotonic() >= self._meta_next_s:
            self._write_meta()
        return None

    def _note_doppler(self, shift_hz: int) -> None:
        """Note the Doppler that the samples to come followed, when it
        changed and the latest note is DOPPLER_INTERVAL_S old."""
        if self._doppler is not None:
            first, latest = self._doppler
            if latest == shift_hz or self._samples - first < DOPPLER_INTERVAL_S * self.rate_hz:
                return
        self._doppler = (self._samples, shift_hz)
        self._annotations.append({"core:sample_start": self._samples, DOPPLER_FIELD: shift_hz})
        self._meta_due = True

    def _create(self) -> None:
        """Make the data file, under the first name not taken by either file."""
        for count in range(1, MAX_COUNT + 1):
            name = iq_name(self.started, self.frequency_hz, self.rate_hz, count)
            if os.path.lexists(self.folder / meta_name(name)):
                continue        # metadata whose data went: it stays as it is
            descriptor = _new_file(self.folder / name)
            if descriptor is None:
                continue
            self._descriptor, self._meta = descriptor, meta_name(name)
            self._report(self, "opened", name)
            return
        raise FileExistsError(errno.EEXIST, "every name for this recording is taken")

    def _write_meta(self) -> None:
        """Write the metadata whole, under a temporary name that is then
        renamed, so that a crash leaves the previous one."""
        description: dict[str, Any] = {
            "core:datatype": self.datatype,
            "core:sample_rate": _number(self.rate_hz),
            "core:version": SIGMF_VERSION,
            "core:hw": self.hardware,
            "core:recorder": f"Radiolack {__version__}",
        }
        if self.full_scale is not None or self._annotations:
            description["core:extensions"] = [EXTENSION]
        if self.full_scale is not None:
            description[FULL_SCALE_FIELD] = _number(self.full_scale)
        metadata = {"global": description, "captures": self._captures, "annotations": self._annotations}
        text = json.dumps(metadata, indent=2) + "\n"
        descriptor, temporary = tempfile.mkstemp(prefix=f".{self._meta}.", suffix=".tmp", dir=self.folder)
        try:
            try:
                _write_all(descriptor, text.encode("ascii"))
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            os.replace(temporary, self.folder / self._meta)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temporary)
            raise
        sync_directory(self.folder)
        self._meta_due, self._meta_next_s = False, time.monotonic() + META_INTERVAL_S

    def _close(self) -> str:
        """Close the data file, then bring the metadata up to date."""
        problem = super()._close()
        if self._meta_due:
            try:
                self._write_meta()
            except OSError as error:
                problem = problem or _reason(error)
        return problem


class Capture(NamedTuple):
    """A stretch of an I/Q recording read back: its first sample, its
    centre frequency and the Unix time of its first sample."""

    sample_start: int
    frequency_hz: float
    time_s: float


class IQReader:
    """An I/Q recording of ``folder`` read back for a plugin to decode
    (docs/design/plugins.md, Inputs): its data file ``name``, named as
    Radiolack names them, and its metadata, read whole, whatever program
    wrote it. Raises ValueError, saying why, for a name that is not an I/Q
    recording's data, a file that is not there or not regular, metadata
    that does not read, a format or rate that it does not give, or
    captures out of order. ``blocks`` gives its samples in READ_BLOCK_S at
    a time, as complex64 at full scale 1, as the sources give theirs, each
    within one capture, with its centre frequency and the Unix time of its
    last sample; ``read`` counts the samples given, which another thread
    may read for the progress. ``close`` lets the file go."""

    def __init__(self, folder: Path, name: str) -> None:
        named = _named(name)
        if named is None or named.part != "sigmf-data":
            raise ValueError("only an I/Q recording of the recordings folder is decoded")
        self.name = name
        try:
            meta = _read_regular(folder / meta_name(name), META_READ_LIMIT_BYTES)
        except FileNotFoundError:
            raise ValueError("this I/Q recording has no metadata") from None
        except OSError as error:
            raise ValueError(f"this I/Q recording's metadata cannot be read: {_reason(error)}") from None
        if meta is None:
            raise ValueError("this I/Q recording's metadata is not a file that Radiolack reads")
        self.datatype, self.rate_hz, self.full_scale, described = _read_meta(meta, named.started)
        try:
            descriptor = os.open(folder / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        except FileNotFoundError:
            raise ValueError("this I/Q recording is no longer there") from None
        except OSError as error:
            raise ValueError(f"this I/Q recording cannot be read: {_reason(error)}") from None
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("this I/Q recording is not a regular file")
        except BaseException:
            os.close(descriptor)
            raise
        self._file = os.fdopen(descriptor, "rb")
        self.samples = info.st_size // IQ_DATATYPES[self.datatype]
        self.captures = tuple(capture for capture in described if capture.sample_start < self.samples)
        if not self.captures:
            self.close()
            raise ValueError("this I/Q recording holds no samples")
        self.read = 0

    @property
    def frequencies_hz(self) -> tuple[float, ...]:
        """The centre frequencies its stretches were taken on, each once."""
        return tuple(dict.fromkeys(capture.frequency_hz for capture in self.captures))

    def blocks(self) -> Iterator[tuple[np.ndarray, float, float]]:
        """Each block: its samples, the centre frequency they were taken on
        and the Unix time of the last."""
        pair_bytes = IQ_DATATYPES[self.datatype]
        length = max(1, round(READ_BLOCK_S * self.rate_hz))
        ends = [capture.sample_start for capture in self.captures[1:]] + [self.samples]
        for capture, end in zip(self.captures, ends):
            self._file.seek(capture.sample_start * pair_bytes)
            position = capture.sample_start
            while position < end:
                count = min(length, end - position)
                data = self._file.read(count * pair_bytes)
                count = len(data) // pair_bytes
                if not count:
                    return      # the file shrank meanwhile
                position += count
                self.read = position
                when_s = capture.time_s + (position - capture.sample_start) / self.rate_hz
                yield iq_samples(data[:count * pair_bytes], self.datatype, self.full_scale), \
                    capture.frequency_hz, when_s

    def close(self) -> None:
        self._file.close()


def iq_samples(data: bytes, datatype: str, full_scale: float | None = None) -> np.ndarray:
    """Whole I/Q pairs in ``datatype``, one of IQ_DATATYPES, as complex64
    at full scale 1, as the sources give them: rtl_tcp's unsigned bytes
    around 127.5 (rtltcp.py), and a SoapySDR device's integers by
    ``full_scale``, if given, otherwise their type's (soapy.py)."""
    if datatype == "cu8":
        levels = np.frombuffer(data, np.uint8).astype(np.float32)
        levels -= np.float32(127.5)
        levels /= np.float32(127.5)
        return levels.view(np.complex64)
    component, scale = _COMPONENTS[datatype]
    levels = np.frombuffer(data, component).astype(np.float32)
    scale = scale if full_scale is None else full_scale
    if scale != 1.0:
        levels *= np.float32(1 / scale)
    return levels.view(np.complex64)


def _read_meta(text: bytes, started: int) -> tuple[str, float, float | None, list[Capture]]:
    """An I/Q recording's metadata: its format, sample rate, full scale
    where it gives one, and captures, each with its time, from the
    previous one's, or from the file's name for the first, where it gives
    none. Raises ValueError, saying why."""
    try:
        metadata = json.loads(text)
    except (ValueError, RecursionError):
        raise ValueError("this I/Q recording's metadata is not JSON") from None
    described = metadata.get("global") if isinstance(metadata, dict) else None
    captures = metadata.get("captures") if isinstance(metadata, dict) else None
    if not isinstance(described, dict) or not isinstance(captures, list) or not captures:
        raise ValueError("this I/Q recording's metadata gives no format or no captures")
    datatype = described.get("core:datatype")
    if datatype not in IQ_DATATYPES:
        raise ValueError(f"Radiolack does not read I/Q in {str(datatype)[:20]}")
    rate_hz = _positive(described.get("core:sample_rate"))
    if rate_hz is None:
        raise ValueError("this I/Q recording's metadata gives no sample rate")
    full_scale = None
    if FULL_SCALE_FIELD in described and not datatype.startswith("cf"):
        full_scale = _positive(described[FULL_SCALE_FIELD])
        if full_scale is None:
            raise ValueError("this I/Q recording's full scale is not a number above 0")
    read: list[Capture] = []
    for capture in captures:
        start = capture.get("core:sample_start", 0) if isinstance(capture, dict) else None
        frequency_hz = _positive(capture.get("core:frequency")) if isinstance(capture, dict) else None
        if (isinstance(start, bool) or not isinstance(start, int) or not 0 <= start <= SAMPLES_MAX
                or frequency_hz is None):
            raise ValueError("each capture of this I/Q recording needs its first sample and frequency")
        if read and start <= read[-1].sample_start:
            raise ValueError("this I/Q recording's captures are out of order")
        when = capture.get("core:datetime")
        time_s = _parsed_time(when) if isinstance(when, str) else None
        if time_s is None:
            time_s = float(started) if not read else read[-1].time_s + (start - read[-1].sample_start) / rate_hz
        read.append(Capture(start, frequency_hz, time_s))
    if read[0].sample_start:
        read[0] = read[0]._replace(sample_start=0)      # the samples before the first capture are its own
    return datatype, rate_hz, full_scale, read


def _positive(value: object) -> float | None:
    """``value`` as a finite number above 0, or None."""
    try:
        number = finite_number(value, "it")
    except ValueError:
        return None
    return number if number > 0 else None


def _parsed_time(text: str) -> float | None:
    """SigMF's ISO 8601 time as Unix time; None when it does not read."""
    try:
        when = datetime.fromisoformat(text[:40].replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.timestamp()


def _read_regular(path: Path, limit: int) -> bytes | None:
    """The bytes of the regular file at ``path``, ``limit`` at most; None
    for anything else, or a longer file. Raises OSError."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            return None
        with os.fdopen(os.dup(descriptor), "rb") as file:
            return file.read(limit + 1)[:limit]
    finally:
        os.close(descriptor)


class ChannelRecording(IQRecording):
    """A plugin's channel recorded (docs/design/plugins.md, Inputs): an I/Q
    recording in CHANNEL_DATATYPE, its samples as the plugin's channel
    filter gives them, which its run hands over (plugins/core.py), named
    after ``started``, the channel's ``frequency_hz`` and ``rate_hz``.
    ``plugin_id`` names its plugin; ``bytes`` is what it wrote, the
    thread's own, which the engine reads for the interfaces."""

    kind = "channel"
    description = "a plugin's channel recording"

    def __init__(self, folder: Path, started: float, plugin_id: str, frequency_hz: float, rate_hz: float, *,
                 hardware: str, make_folder: bool, report: Report) -> None:
        super().__init__(folder, started, frequency_hz, rate_hz, hardware=hardware, make_folder=make_folder,
                         report=report, datatype=CHANNEL_DATATYPE)
        self.plugin_id = plugin_id
        self.bytes = 0

    def _consume(self, items: list[tuple[bytes, float, float, bool, float | None]]) -> str | None:
        reason = super()._consume(items)
        self.bytes += sum(len(item[0]) for item in items)
        return reason


class JournalRecording(Recording):
    """A plugin's saved journal (module docstring) into a text file named
    after ``started`` and the plugin's id, in a ``.txt`` file with the
    common head, or in a file of one of ``HEADLESS_SUFFIXES`` without it,
    or ``headless``, its lines holding their time; for a journal in
    ``parts``, a file per part, made at its first line, each line then
    naming its part. ``bytes`` is what it wrote, the thread's own, which
    the engine reads for the interfaces; ``files``, the engine's, the
    files made, in the order they were, ``file`` the first."""

    kind = "journal"

    def __init__(self, folder: Path, started: float, plugin_id: str, *, make_folder: bool,
                 report: Report, suffix: str = JOURNAL_SUFFIX, headless: bool = False,
                 parts: Sequence[str] = ()) -> None:
        super().__init__(folder, started, None, make_folder=make_folder, report=report)
        if suffix not in (JOURNAL_SUFFIX, *HEADLESS_SUFFIXES):
            raise ValueError(f"no journal is saved as {suffix!r}")
        if len(set(parts)) != len(parts) or any(
                _JOURNAL_NAME.fullmatch(journal_name(started, plugin_id, part=part)) is None for part in (*parts, "")):
            raise ValueError(f"no journal for a plugin named {plugin_id!r} in parts {list(parts)!r}")
        self.plugin_id = plugin_id
        self.suffix = suffix
        self.headless = headless or suffix in HEADLESS_SUFFIXES
        self.parts = tuple(parts)
        self.description = f"{plugin_id}'s saved journal"
        self.bytes = 0
        self.files: list[str] = []
        self._descriptors: dict[str, int] = {}      # the thread's own: each part's file, "" for a journal in one

    def write(self, lines: Sequence[tuple[float, str] | tuple[float, str, str]]) -> bool:
        """Hand over a block's lines, each the time (Unix time) of a frame
        that the plugin decoded and the frame as its format writes it, then
        its part for a journal in parts. Returns False, taking nothing,
        when too much already waits for the disk."""
        if not self.parts:
            batches = [("", _journal_bytes([(line[0], line[1]) for line in lines], self.headless))]
        else:
            if any(len(line) != 3 or line[2] not in self.parts for line in lines):
                raise ValueError("a journal in parts names each line's part")
            batches = [(part, _journal_bytes([(line[0], line[1]) for line in lines if line[2] == part],
                                             self.headless)) for part in self.parts]
        batches = [(part, data) for part, data in batches if data]
        size = sum(len(data) for _, data in batches)
        return not batches or self._queue(batches, size, PENDING_LIMIT_BYTES)

    def _consume(self, items: list[list[tuple[str, bytes]]]) -> str | None:
        for batches in items:
            for part, data in batches:
                descriptor = self._descriptors.get(part)
                if descriptor is None:
                    descriptor = self._create(part)
                _write_all(descriptor, data)
                self.bytes += len(data)
        return None

    def _create(self, part: str) -> int:
        """Make ``part``'s file, under the first name not taken."""
        for count in range(1, MAX_COUNT + 1):
            name = journal_name(self.started, self.plugin_id, count, suffix=self.suffix, part=part)
            descriptor = _new_file(self.folder / name)
            if descriptor is None:
                continue
            self._descriptors[part] = descriptor
            if self._descriptor is None:        # the first, whose disk the free space is read on
                self._descriptor = descriptor
            self._report(self, "opened", name)
            return descriptor
        raise FileExistsError(errno.EEXIST, "every name for this journal is taken")

    def _close(self) -> str:
        """Close every part's file once it reached the disk; what went wrong, or ""."""
        problem = ""
        for descriptor in self._descriptors.values():
            if descriptor == self._descriptor:
                continue
            try:
                os.fsync(descriptor)
            except OSError as error:
                problem = problem or _reason(error)
            try:
                os.close(descriptor)
            except OSError as error:
                problem = problem or _reason(error)
        self._descriptors.clear()
        return super()._close() or problem


def _make_folders(folder: Path) -> None:
    """Make ``folder`` and the folders missing above it, readable by the user only."""
    missing = []
    path = folder
    while not path.is_dir():
        missing.append(path)
        if path.parent == path:
            break
        path = path.parent
    for path in reversed(missing):
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            if not path.is_dir():
                raise


def _new_file(path: Path) -> int | None:
    """A new file at ``path``, open for writing and readable by the user
    only; None when the name is taken."""
    try:
        return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except FileExistsError:
        return None


def _write_all(descriptor: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(descriptor, view):]


def _number(value: float) -> int | float:
    """A number for the metadata, without a decimal part when it has none."""
    return int(value) if float(value).is_integer() else value


def _utc(when: float) -> str:
    """``when`` (Unix time) as SigMF writes times: in UTC, to the millisecond."""
    return datetime.fromtimestamp(when, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _describe(folder: Path, name: str, named: _Named, running: bool) -> dict[str, Any] | None:
    """A recording's entry in the list; None once it is no longer there."""
    iq = named.part == "sigmf-data"
    kind = ("iq" if iq else "journal" if named.part in ("txt", "jsonl", "nmea") else "image" if named.part == "png"
            else "audio")
    entry: dict[str, Any] = {"name": name, "kind": kind, "started": named.started,
                             "frequency_hz": named.frequency_hz, "mode": named.mode, "bytes": None, "seconds": None,
                             "running": running}
    if iq:
        entry.update(rate_hz=named.rate_hz, meta=None)
    try:
        descriptor = os.open(folder / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    except OSError:
        return entry
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            return None
        entry["bytes"] = info.st_size
        if kind == "audio":
            entry["seconds"] = wav_seconds(os.pread(descriptor, WAV_HEADER.size, 0), info.st_size)
    except OSError:
        pass
    finally:
        os.close(descriptor)
    if iq:
        data_bytes = entry["bytes"]
        meta = _iq_meta(folder / meta_name(name))
        if meta is not None:
            entry["meta"] = meta_name(name)
            meta_bytes, pair_bytes = meta
            if data_bytes is not None:
                entry["bytes"] = data_bytes + meta_bytes
                # Its length from its format, which only its metadata gives.
                if pair_bytes:
                    entry["seconds"] = round(data_bytes // pair_bytes / named.rate_hz, 1)
    return entry


def _iq_meta(meta: Path) -> tuple[int, int] | None:
    """The size of the I/Q recording's metadata ``meta`` and the bytes of
    an I/Q pair in the format it gives, 0 when it gives none that
    IQ_DATATYPES knows; None without a regular file there. Only its first
    META_HEAD_BYTES are read: the format comes first."""
    try:
        descriptor = os.open(meta, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            return None
        try:
            found = _DATATYPE.search(os.pread(descriptor, META_HEAD_BYTES, 0))
        except OSError:
            found = None
        pair_bytes = IQ_DATATYPES.get(found[1].decode("ascii"), 0) if found is not None else 0
        return info.st_size, pair_bytes
    finally:
        os.close(descriptor)


def _reason(error: OSError) -> str:
    return error.strerror or str(error)
