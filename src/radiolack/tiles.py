"""The maps' backgrounds (docs/design/plugins.md, Network options): raster
tiles that Radiolack fetches from a tile server, keeps in a cache on disk
and serves to its own interfaces, remote devices included, which never
reach the tile server themselves; or raster tiles that it reads from a file
on this computer, without the network.

Each plugin's map has a background of its own (docs/design/map-settings.md,
Where each setting is kept), one of ``SOURCES``: Natural Earth's lines
alone, offline, by default; OpenStreetMap's standard tiles; EOX's
Sentinel-2 cloudless imagery of 2016 (map-settings.md, The satellite
background), whose tiles reach zoom ``SATELLITE_MAX_ZOOM`` and which the
map enlarges past it; a tile server
that the user names, by an address holding ``{z}``, ``{x}`` and ``{y}``,
with the attribution that its terms ask for; or an MBTiles file of PNG,
JPEG or WebP tiles that the user names by its path, read when chosen and
at start, whose own metadata gives the attribution. The custom server and
the file are kept once, for every map, each map choosing only which
background it shows. Only this computer's interfaces choose them
(server.py refuses the others). The custom server's
address may hold a key, and the file's path names this computer's
folders: both stay on this computer, never in a remote device's state, the
log or a problem report, which name the server's host at most.

OpenStreetMap's tile usage policy, read again on 2026-12-06, shapes the
fetching for every server: a user agent naming Radiolack and its version;
only the tiles that a map shows, which the interface asks for, never ahead
nor in bulk; each tile kept as its server's caching headers say, seven days
without them, then asked again with If-None-Match and If-Modified-Since; and
the attribution shown on the map. The cache, in
``$XDG_CACHE_HOME/radiolack/tiles`` unless given another folder, holds
``CACHE_LIMIT_BYTES`` at most, the tiles used longest ago leaving first. A
tile whose server cannot be reached is served from the cache however old,
so that a map seen before still shows offline.

Only PNG, JPEG and WebP images are served, whatever the server or the
file calls them, each ``TILE_MAX_BYTES`` at most.

An MBTiles file (MBTiles 1.3) is an SQLite database: its ``metadata``
table, by name and value, and its ``tiles`` table, by zoom, column and
row, the row counted from the south as TMS counts it. It is opened read
only, and a vector file (``pbf``) is refused, as it would need a renderer
of its own.
"""

from __future__ import annotations

import asyncio
import email.utils
import hashlib
import html
import json
import logging
import os
import re
import sqlite3
import stat
import tempfile
import threading
import time
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import quote

import aiohttp
from yarl import URL

from . import PROJECT_URL, __version__

log = logging.getLogger("radiolack")

SOURCES = ("none", "osm", "satellite", "custom", "file")
OSM_TEMPLATE = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
OSM_ATTRIBUTION = "© OpenStreetMap contributors"
# EOX's Sentinel-2 cloudless of 2016, under CC BY 4.0, by HTTPS alone: its later years are non-commercial.
SATELLITE_TEMPLATE = "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg"
SATELLITE_ATTRIBUTION = ("EOxCloudless https://cloudless.eox.at by EOX IT Services GmbH "
                         "(Contains modified Copernicus Sentinel data 2016)")
SATELLITE_MAX_ZOOM = 14         # about 10 m a pixel at mid latitudes: the imagery holds nothing finer
USER_AGENT = f"Radiolack/{__version__} (+{PROJECT_URL})"
PLACEHOLDERS = ("{z}", "{x}", "{y}")
URL_MAX = 2048
ATTRIBUTION_MAX = 200
FILE_PATH_MAX = 4096
METADATA_ROWS_MAX = 200         # a file's metadata rows read, enough for its standard names
RASTER_FORMATS = ("png", "jpg", "jpeg", "webp")
VECTOR_FORMATS = ("pbf", "mvt")
MAX_ZOOM = 19                   # the deepest tile asked for; the interface asks for 17 at most
KEY_LENGTH = 16                 # hexadecimal digits of the source's key
CACHE_LIMIT_BYTES = 200 * 1024 * 1024
CACHE_KEPT = 0.9                # what a full cache keeps once it made room
TILE_MAX_BYTES = 2 * 1024 * 1024
DEFAULT_FRESH_S = 7 * 24 * 3600     # the policy's minimum, for a server that says nothing
LONGEST_FRESH_S = 365 * 24 * 3600
FETCH_TIMEOUT_S = 15.0
FETCHES_AT_ONCE = 4
WARNING_EVERY_S = 60.0
FOLDER_NAME = "tiles"
_MAGIC = b"RLTILE1\n"           # a cached tile: this, its header in JSON on one line, then the image
_PLACEHOLDER = re.compile(r"\{[^{}]*\}")
_AUTHORITY = re.compile(r"https?://([^/?#]+)", re.IGNORECASE)
_TAG = re.compile(r"<[^<>]*>")


@dataclass(frozen=True)
class TileFile:
    """What an MBTiles file says of itself, read when chosen."""

    attribution: str
    kind: str                   # its tiles' media type
    min_zoom: int
    max_zoom: int
    stamp: str                  # its size and modification time, which change the tiles' key


# What the problem report says of each source, without the custom server's address or the file's path.
_REPORT_WORDS = {"none": "Natural Earth, offline", "osm": "OpenStreetMap, online",
                 "satellite": "Sentinel-2 satellite, online",
                 "custom": "a custom tile server, online", "file": "a file of tiles, offline"}


@dataclass(frozen=True)
class MapTiles:
    """The maps' backgrounds: ``maps``, each plugin's map by its id and the
    source it shows, in the plugins' order; the custom server's ``url`` and
    ``attribution``, and the tile ``file``'s path, kept for every map, each
    kept while no map shows it; what the file says of itself,
    ``file_info``, once read, or why it cannot be, ``file_problem``."""

    maps: tuple[tuple[str, str], ...] = ()
    url: str = ""
    attribution: str = ""
    file: str = ""
    file_info: TileFile | None = None
    file_problem: str | None = None

    @classmethod
    def offline(cls, plugins: Sequence[str]) -> MapTiles:
        """Natural Earth under every map of ``plugins``, the ids of the
        plugins that have a map, in their order."""
        return cls(tuple((plugin, "none") for plugin in plugins))

    @property
    def source(self) -> str:
        """The first map's source, which the state's own fields describe
        for an older interface, and an older Radiolack reads; Natural
        Earth without a map."""
        return self.maps[0][1] if self.maps else "none"

    def source_of(self, plugin: str) -> str:
        """The source that ``plugin``'s map shows: Natural Earth for a
        plugin without a map."""
        return dict(self.maps).get(plugin, "none")

    def sources(self) -> set[str]:
        """The sources that the maps show."""
        return {source for _, source in self.maps}

    def template(self, source: str) -> str | None:
        """The address of ``source``'s tiles, or None offline, a file's
        included."""
        if source == "osm":
            return OSM_TEMPLATE
        if source == "satellite":
            return SATELLITE_TEMPLATE
        if source == "custom":
            return self.url
        return None

    def attribution_of(self, source: str) -> str | None:
        """What a map that shows ``source`` credits, or None offline."""
        if source == "osm":
            return OSM_ATTRIBUTION
        if source == "satellite":
            return SATELLITE_ATTRIBUTION
        if source == "custom":
            return self.attribution
        if source == "file" and self.file_info is not None:
            return self.file_info.attribution
        return None

    def tile_file(self, source: str) -> TileFile | None:
        """The file that ``source`` names, once read, or None."""
        return self.file_info if source == "file" else None

    def zooms(self, source: str) -> tuple[int, int] | None:
        """The lowest and the deepest zoom of ``source``'s tiles, or None
        for a tile server's, which serves every zoom: a tile file's, once
        read, or the satellite's."""
        info = self.tile_file(source)
        if info is not None:
            return info.min_zoom, info.max_zoom
        return (0, SATELLITE_MAX_ZOOM) if source == "satellite" else None

    def key(self, source: str) -> str | None:
        """The name of ``source``'s tiles in the interfaces' addresses and
        the cache, which changes with the server's address, or the file's
        path and stamp, and stands for them without telling them; None
        without tiles."""
        template = self.template(source)
        if template is not None:
            name = template
        elif source == "file" and self.file_info is not None:
            name = f"file\n{self.file}\n{self.file_info.stamp}"
        else:
            return None
        return hashlib.sha256(name.encode("utf-8")).hexdigest()[:KEY_LENGTH]

    def served(self, key: str) -> str | None:
        """The source, among those that the maps show, whose tiles ``key``
        names, or None: another source's tiles are not served."""
        return next((source for source in sorted(self.sources()) if self.key(source) == key), None)

    def _background(self, source: str) -> dict[str, Any]:
        low, high = self.zooms(source) or (None, None)
        return {"source": source, "key": self.key(source), "attribution": self.attribution_of(source),
                "min_zoom": low, "max_zoom": high}

    def describe(self, remote: bool) -> dict[str, Any]:
        """The map tiles message (docs/design/protocol.md): each plugin's
        map's background under ``maps``, the first's beside it; a remote
        device gets neither the custom server's address nor its
        attribution unless a map shows it, nor the file's path or
        problem."""
        state: dict[str, Any] = {"type": "map_tiles", **self._background(self.source),
                                 "maps": {plugin: self._background(source) for plugin, source in self.maps}}
        if not remote:
            state["custom_url"] = self.url or None
            state["custom_attribution"] = self.attribution or None
            state["file"] = self.file or None
            state["file_problem"] = self.file_problem if "file" in self.sources() else None
        return state

    def stored(self) -> dict[str, Any]:
        """What the settings file keeps: each map's source, and the first's
        as ``source``, which an older Radiolack reads."""
        return {"source": self.source, "maps": dict(self.maps), "url": self.url or None,
                "attribution": self.attribution or None, "file": self.file or None}

    def report_line(self, names: Mapping[str, str]) -> str:
        """The problem report's line: whether each map reaches the network,
        by the plugins' ``names``, without the custom server's address."""
        if not self.maps:
            return "Map backgrounds: no map"
        return "Map backgrounds: " + "; ".join(f"{names.get(plugin, plugin)}, {_REPORT_WORDS[source]}"
                                               for plugin, source in self.maps)


def checked_template(url: object) -> str:
    """A custom tile server's address, without its surrounding spaces.
    Raises ValueError, saying why, for anything but an http or https
    address holding ``{z}``, ``{x}`` and ``{y}`` and no other placeholder."""
    if not isinstance(url, str):
        raise ValueError("the tile server's address must be a text")
    url = url.strip()
    if not url:
        raise ValueError("the tile server's address is empty")
    if len(url) > URL_MAX:
        raise ValueError(f"the tile server's address is longer than {URL_MAX} characters")
    if any(character.isspace() or unicodedata.category(character) == "Cc" for character in url):
        raise ValueError("the tile server's address holds a space or a control character")
    found = _PLACEHOLDER.findall(url)
    others = sorted(set(found) - set(PLACEHOLDERS))
    if others:
        raise ValueError(f"the tile server's address may hold only {{z}}, {{x}} and {{y}}, not {others[0][:20]}")
    missing = [name for name in PLACEHOLDERS if name not in found]
    if missing:
        raise ValueError(f"the tile server's address must hold {', '.join(missing)}")
    authority = _AUTHORITY.match(url)
    if authority is None:
        raise ValueError("the tile server's address must start with http:// or https:// and name a host")
    if "{" in authority.group(1):
        raise ValueError("the tile server's host may not hold a placeholder")
    try:
        sample = URL(tile_url(url, 1, 0, 0))
    except ValueError:
        raise ValueError("the tile server's address cannot be read") from None
    if not sample.host:
        raise ValueError("the tile server's address must start with http:// or https:// and name a host")
    return url


def checked_attribution(text: object) -> str:
    """A custom tile server's attribution, without its surrounding spaces.
    Raises ValueError for an empty, long or multi-line one."""
    if not isinstance(text, str):
        raise ValueError("the tile server's attribution must be a text")
    text = text.strip()
    if not text:
        raise ValueError("the tile server's attribution is empty: its terms ask for one")
    if len(text) > ATTRIBUTION_MAX:
        raise ValueError(f"the tile server's attribution is longer than {ATTRIBUTION_MAX} characters")
    if any(unicodedata.category(character) in ("Cc", "Zl", "Zp") for character in text):
        raise ValueError("the tile server's attribution must hold one line")
    return text


def checked_file(path: object) -> str:
    """A tile file's path, a full one, ``~`` standing for the home folder,
    as an absolute path. Raises ValueError, saying why, for another value."""
    if not isinstance(path, str) or len(path) > FILE_PATH_MAX or "\0" in path:
        raise ValueError("the tile file is a path, such as ~/Maps/region.mbtiles")
    path = os.path.expanduser(path.strip())
    if not path:
        raise ValueError("the tile file's path is empty")
    if not os.path.isabs(path):
        raise ValueError("give the tile file's full path, such as ~/Maps/region.mbtiles")
    return os.path.normpath(path)


def _chosen(current: MapTiles, changes: Mapping[str, object]) -> list[str]:
    """The maps whose background ``changes`` sets: its ``plugin``'s, or
    every map's without one. Raises ValueError for a plugin without a map."""
    if "plugin" not in changes:
        return [plugin for plugin, _ in current.maps]
    plugin = changes["plugin"]
    if not isinstance(plugin, str) or plugin not in dict(current.maps):
        raise ValueError(f"no map of the plugin {str(plugin)[:40]}")
    return [plugin]


def changed_tiles(current: MapTiles, changes: Mapping[str, object]) -> MapTiles:
    """The backgrounds that ``changes`` asks for: ``source``, required,
    which the map of ``plugin`` shows, or every map without it, as an older
    interface asks; the custom server's ``custom_url`` and
    ``custom_attribution``, given together, and the tile ``file``'s path,
    which replace those kept, whichever map shows them. Raises ValueError,
    changing nothing, for another field or value, for a plugin without a
    map, for a custom source without a server and a file source without a
    file. A file given anew, or chosen again, is still to read
    (``needs_reading``): its ``file_info`` is that of the file kept, if the
    same, until then."""
    for name in changes:
        if name not in ("plugin", "source", "custom_url", "custom_attribution", "file"):
            raise ValueError(f"unknown map tiles field: {str(name)[:40]}")
    chosen = _chosen(current, changes)
    source = changes.get("source")
    if source not in SOURCES:
        raise ValueError(f"unknown map background: {str(source)[:40]}")
    url, attribution = current.url, current.attribution
    if "custom_url" in changes or "custom_attribution" in changes:
        if "custom_url" not in changes or "custom_attribution" not in changes:
            raise ValueError("a custom tile server needs its address and its attribution together")
        url = checked_template(changes["custom_url"])
        attribution = checked_attribution(changes["custom_attribution"])
    if source == "custom" and not url:
        raise ValueError("a custom tile server needs its address and its attribution")
    file, info, problem = current.file, current.file_info, current.file_problem
    if "file" in changes:
        file = checked_file(changes["file"])
        if file != current.file:
            info, problem = None, None
    if source == "file" and not file:
        raise ValueError("a file of tiles needs its path")
    maps = tuple((plugin, str(source) if plugin in chosen else shown) for plugin, shown in current.maps)
    return MapTiles(maps, url, attribution, file, info, problem)


def needs_reading(current: MapTiles, changes: Mapping[str, object], wanted: MapTiles) -> bool:
    """Whether the file of ``wanted``, which ``changes`` asks for, is to be
    read before it serves: shown by a map and given, or chosen again for a
    map that did not show it, or not read yet."""
    if "file" not in wanted.sources():
        return False
    chosen_again = changes.get("source") == "file" and any(
        current.source_of(plugin) != "file" for plugin in _chosen(current, changes))
    return "file" in changes or chosen_again or wanted.file_info is None


def with_file(tiles: MapTiles, info: TileFile | None, problem: str | None = None) -> MapTiles:
    """``tiles`` with its file read: what it says of itself, or why not."""
    return replace(tiles, file_info=info, file_problem=problem)


def saved_tiles(saved: object, plugins: Sequence[str], read: Callable[[str], TileFile] | None = None) -> MapTiles:
    """The backgrounds as the settings file kept them, for the maps of
    ``plugins``, the ids of the plugins that have one, in their order: each
    map's under ``maps``, Natural Earth for a map it does not name, as one
    added later; a file saved before each map had its own keeps one
    ``source``, which every map then shows. Offline when it kept none or
    something else, which the log says without the address. Its file, shown
    by a map, is read through ``read`` (``read_tile_file``); a file that
    cannot be read stays chosen, its problem said, for the user to choose
    it again once back."""
    offline = MapTiles.offline(plugins)
    if saved is None:
        return offline
    try:
        if not isinstance(saved, dict):
            raise ValueError("not an object")
        url, attribution, file = saved.get("url"), saved.get("attribution"), saved.get("file")
        changes: dict[str, object] = {"source": "none"}
        if url is not None or attribution is not None:
            changes.update(custom_url=url, custom_attribution=attribution)
        if file is not None:
            changes["file"] = file
        tiles = changed_tiles(offline, changes)
        maps = saved.get("maps")
        if maps is None:
            tiles = changed_tiles(tiles, {"source": saved.get("source")})
        elif not isinstance(maps, dict):
            raise ValueError("its maps are not an object")
        else:
            for plugin in plugins:
                if plugin in maps:
                    tiles = changed_tiles(tiles, {"plugin": plugin, "source": maps[plugin]})
    except ValueError as error:
        log.warning("the saved map background is not used: %s", error)
        return offline
    if "file" not in tiles.sources():
        return tiles
    try:
        return with_file(tiles, (read or read_tile_file)(tiles.file))
    except ValueError as error:
        log.warning("the map's tile file cannot be read: %s", error)
        return with_file(tiles, None, str(error))


def tile_url(template: str, z: int, x: int, y: int) -> str:
    """The address of one tile."""
    return template.replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y))


def default_folder(environ: Mapping[str, str] | None = None) -> Path:
    """The folder that keeps the tiles fetched."""
    environ = os.environ if environ is None else environ
    base = environ.get("XDG_CACHE_HOME", "")
    if base and os.path.isabs(base):
        return Path(base) / "radiolack" / FOLDER_NAME
    home = environ.get("HOME")
    return (Path(home) if home else Path.home()) / ".cache" / "radiolack" / FOLDER_NAME


def image_type(body: bytes) -> str | None:
    """The media type of a PNG, JPEG or WebP image, or None."""
    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if body.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(body) >= 12 and body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    return None


def read_tile_file(path: str) -> TileFile:
    """What the MBTiles file at ``path`` says of itself: the attribution of
    its metadata, without markup, else its name, else the file's; its
    tiles' type, from a tile; its zooms, from its tiles, ``MAX_ZOOM`` at
    most. Raises ValueError, saying why without the path, for a file that
    cannot be read, is no MBTiles file, holds no tiles, or vector or other
    tiles. Blocks: for a worker thread, as the disk may be slow."""
    try:
        info = os.stat(path)
    except FileNotFoundError:
        raise ValueError("the file does not exist") from None
    except OSError as error:
        raise ValueError(f"the file cannot be reached: {error.strerror or error}") from None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("this is not a file")
    if not os.access(path, os.R_OK):
        raise ValueError("Radiolack may not read the file")
    try:
        with closing(_open_tile_file(path)) as database:
            metadata = {str(name).lower(): value for name, value in database.execute(
                "SELECT name, value FROM metadata LIMIT ?", (METADATA_ROWS_MAX,)) if isinstance(value, str)}
            fmt = metadata.get("format", "").strip().lower()
            if fmt in VECTOR_FORMATS:
                raise ValueError("the file holds vector tiles, which Radiolack does not draw: "
                                 "choose one of PNG, JPEG or WebP tiles")
            if fmt and fmt not in RASTER_FORMATS:
                raise ValueError(f"the file's tiles are {fmt[:20]}, not PNG, JPEG or WebP")
            low, high = database.execute("SELECT MIN(zoom_level), MAX(zoom_level) FROM tiles").fetchone()
            row = database.execute("SELECT tile_data FROM tiles LIMIT 1").fetchone()
    except sqlite3.Error:
        raise ValueError("the file is not an MBTiles file") from None
    if row is None or not isinstance(low, int) or not isinstance(high, int):
        raise ValueError("the file holds no tiles")
    if high < 0 or low > MAX_ZOOM:
        raise ValueError(f"the file holds no tiles from zoom 0 to {MAX_ZOOM}")
    sample = row[0]
    kind = image_type(bytes(sample)) if isinstance(sample, (bytes, memoryview)) else None
    if kind is None:
        raise ValueError("the file's tiles are not PNG, JPEG or WebP images")
    attribution = (_plain(metadata.get("attribution", "")) or _plain(metadata.get("name", ""))
                   or _plain(os.path.basename(path)))
    return TileFile(attribution, kind, max(low, 0), min(high, MAX_ZOOM), f"{info.st_size}-{info.st_mtime_ns}")


def _open_tile_file(path: str) -> sqlite3.Connection:
    """A read-only connection to an MBTiles file, usable from any thread
    under its holder's lock."""
    return sqlite3.connect(f"file:{quote(path)}?mode=ro", uri=True, check_same_thread=False)


def _plain(text: str) -> str:
    """A metadata text as one line of plain text, ``ATTRIBUTION_MAX``
    characters at most: its markup and control characters left out."""
    text = html.unescape(_TAG.sub(" ", text))
    text = "".join(" " if unicodedata.category(character)[0] in "CZ" else character for character in text)
    text = " ".join(text.split())
    return text if len(text) <= ATTRIBUTION_MAX else text[:ATTRIBUTION_MAX - 1].rstrip() + "\u2026"


class TileFileReader:
    """Reads the tiles of the file in use, through one read-only connection
    kept open while the same file, by its path and stamp (``TileFile``), is
    in use, and closed after an error. Its methods block, for a worker
    thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._file: tuple[str, str] | None = None
        self._database: sqlite3.Connection | None = None

    def tile(self, path: str, stamp: str, z: int, x: int, y: int) -> tuple[str, bytes] | None:
        """The tile's media type and image, or None when the file holds no
        such tile. Raises TileUnavailable, saying why, when the file cannot
        be read or the tile is no PNG, JPEG or WebP image. A file chosen
        again with another stamp, replaced meanwhile, opens again."""
        with self._lock:
            try:
                if self._database is None or self._file != (path, stamp):
                    self._close()
                    self._database = _open_tile_file(path)
                    self._file = (path, stamp)
                row = self._database.execute(
                    "SELECT tile_data FROM tiles WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?",
                    (z, x, (1 << z) - 1 - y)).fetchone()
            except sqlite3.Error as error:
                self._close()
                raise TileUnavailable(f"the tile file cannot be read: {error}") from None
        if row is None:
            return None
        body = bytes(row[0]) if isinstance(row[0], (bytes, memoryview)) else b""
        if len(body) > TILE_MAX_BYTES:
            raise TileUnavailable(f"a tile of the file is larger than {TILE_MAX_BYTES // (1024 * 1024)} MiB")
        kind = image_type(body)
        if kind is None:
            raise TileUnavailable("a tile of the file is not a PNG, JPEG or WebP image")
        return kind, body

    def close(self) -> None:
        """Close the file."""
        with self._lock:
            self._close()

    def _close(self) -> None:
        if self._database is not None:
            self._database.close()
        self._database = None
        self._file = None


def fresh_for(headers: Mapping[str, str], now: float) -> float | None:
    """How long a tile stays fresh, in seconds, from its server's caching
    headers, ``DEFAULT_FRESH_S`` without any; None when it may not be kept
    (no-store)."""
    directives = {}
    for part in headers.get("Cache-Control", "").split(","):
        name, _, value = part.strip().partition("=")
        if name:
            directives[name.lower()] = value.strip().strip('"')
    if "no-store" in directives:
        return None
    if "no-cache" in directives:
        return 0.0
    if "max-age" in directives:
        try:
            return float(min(max(int(directives["max-age"]), 0), LONGEST_FRESH_S))
        except ValueError:
            return 0.0      # unreadable: asked again next time
    expires = headers.get("Expires")
    if expires is not None:
        expires_s = _http_date(expires)
        if expires_s is None:
            return 0.0      # an invalid date means already expired
        date_s = _http_date(headers.get("Date", "")) or now
        return min(max(expires_s - date_s, 0.0), float(LONGEST_FRESH_S))
    return float(DEFAULT_FRESH_S)


def _http_date(text: str) -> float | None:
    try:
        return email.utils.parsedate_to_datetime(text).timestamp()
    except (TypeError, ValueError, IndexError):
        return None


class TileUnavailable(Exception):
    """A tile that neither its server nor the cache gives."""


@dataclass(frozen=True)
class CachedTile:
    """A tile as the cache keeps it."""

    body: bytes
    kind: str                   # its media type
    fresh_until: float          # Unix time
    etag: str | None = None
    last_modified: str | None = None


class TileCache:
    """The tiles kept on disk under ``folder``, a file each, by the
    source's key, zoom, column and row, ``limit`` bytes at most: once over
    it, the tiles used longest ago leave until ``CACHE_KEPT`` of it remain.
    Its methods block, for a thread of their own; a disk error leaves the
    tile out of the cache, which the log says."""

    def __init__(self, folder: Path, limit: int = CACHE_LIMIT_BYTES) -> None:
        self.folder = folder
        self.limit = limit
        self._lock = threading.Lock()
        self._size: int | None = None       # the files' bytes, counted at the first write

    def _path(self, key: str, z: int, x: int, y: int) -> Path:
        return self.folder / key / str(z) / str(x) / f"{y}.tile"

    def read(self, key: str, z: int, x: int, y: int) -> CachedTile | None:
        """The tile kept, which counts as used now, or None."""
        path = self._path(key, z, x, y)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError as error:
            log.warning("a map tile cannot be read from the cache: %s", error.strerror or error)
            return None
        tile = _decoded(data)
        if tile is None:
            self._remove(path)
            return None
        try:
            os.utime(path)
        except OSError:
            pass
        return tile

    def write(self, key: str, z: int, x: int, y: int, tile: CachedTile) -> None:
        """Keep ``tile``, in place of any before it, making room if needed."""
        path = self._path(key, z, x, y)
        header = {"type": tile.kind, "fresh_until": tile.fresh_until, "etag": tile.etag,
                  "last_modified": tile.last_modified}
        data = _MAGIC + json.dumps(header, separators=(",", ":")).encode("utf-8") + b"\n" + tile.body
        with self._lock:
            try:
                self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                before = path.stat().st_size if path.exists() else 0
                handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".tile-")
                try:
                    with os.fdopen(handle, "wb") as file:
                        file.write(data)
                    os.replace(temporary, path)
                except BaseException:
                    os.unlink(temporary)
                    raise
            except OSError as error:
                log.warning("a map tile cannot be kept in the cache: %s", error.strerror or error)
                return
            if self._size is None:
                self._size = self._count()
            else:
                self._size += len(data) - before
            if self._size > self.limit:
                self._make_room()

    def size(self) -> int:
        """The bytes that the cache holds."""
        with self._lock:
            if self._size is None:
                self._size = self._count()
            return self._size

    def _files(self) -> list[tuple[float, int, Path]]:
        found = []
        for root, _folders, names in os.walk(self.folder):
            for name in names:
                if not name.endswith(".tile"):
                    continue
                path = Path(root) / name
                try:
                    status = path.stat()
                except OSError:
                    continue
                found.append((status.st_mtime, status.st_size, path))
        return found

    def _count(self) -> int:
        return sum(size for _, size, _ in self._files())

    def _make_room(self) -> None:
        files = sorted(self._files(), key=lambda entry: entry[0])
        size = sum(entry[1] for entry in files)
        for _, file_size, path in files:
            if size <= self.limit * CACHE_KEPT:
                break
            if self._remove(path):
                size -= file_size
        self._size = size

    @staticmethod
    def _remove(path: Path) -> bool:
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return True
        except OSError as error:
            log.warning("a map tile cannot be removed from the cache: %s", error.strerror or error)
            return False


def _decoded(data: bytes) -> CachedTile | None:
    if not data.startswith(_MAGIC):
        return None
    line_end = data.find(b"\n", len(_MAGIC))
    if line_end < 0:
        return None
    try:
        header = json.loads(data[len(_MAGIC):line_end])
        body = data[line_end + 1:]
        kind = image_type(body)
        if kind is None or header.get("type") != kind:
            return None
        fresh_until = float(header["fresh_until"])
        etag, last_modified = header.get("etag"), header.get("last_modified")
        if not all(value is None or isinstance(value, str) for value in (etag, last_modified)):
            return None
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
    return CachedTile(body, kind, fresh_until, etag, last_modified)


class TileFetcher:
    """Fetches the tiles that the interfaces ask for, through the cache
    under ``folder``, ``FETCHES_AT_ONCE`` at most at a time, one fetch for a
    tile that several ask for at once. Use it in one event loop, and close
    it there."""

    def __init__(self, folder: Path, limit: int = CACHE_LIMIT_BYTES, clock: Callable[[], float] = time.time) -> None:
        self.cache = TileCache(folder, limit)
        self.files = TileFileReader()
        self._clock = clock
        self._session: aiohttp.ClientSession | None = None
        self._fetches: asyncio.Semaphore | None = None
        self._pending: dict[tuple[str, int, int, int], asyncio.Future] = {}
        self._warned_s = -WARNING_EVERY_S

    async def tile(self, template: str, key: str, z: int, x: int, y: int) -> tuple[str, bytes]:
        """The tile's media type and image, from the cache while fresh,
        otherwise from its server, or the cache however old when the server
        cannot give it. Raises TileUnavailable when neither does."""
        tile = await asyncio.to_thread(self.cache.read, key, z, x, y)
        if tile is not None and tile.fresh_until > self._clock():
            return tile.kind, tile.body
        name = (key, z, x, y)
        pending = self._pending.get(name)
        if pending is None:
            pending = asyncio.ensure_future(self._fetch(template, key, z, x, y, tile))
            self._pending[name] = pending
            pending.add_done_callback(lambda done: self._settled(name, done))
        # A client that goes away leaves the fetch to the others, and to the cache.
        return await asyncio.shield(pending)

    async def file_tile(self, path: str, stamp: str, z: int, x: int, y: int) -> tuple[str, bytes] | None:
        """The tile's media type and image from the tile file at ``path``,
        read with ``stamp``, or None when it holds no such tile. Raises
        TileUnavailable when the file cannot give it, which the log says
        once a minute at most."""
        try:
            return await asyncio.to_thread(self.files.tile, path, stamp, z, x, y)
        except TileUnavailable as error:
            self._warn(str(error))
            raise

    def _settled(self, name: tuple[str, int, int, int], done: asyncio.Future) -> None:
        self._pending.pop(name, None)
        if not done.cancelled():
            done.exception()        # retrieved: whoever waited has it

    async def close(self) -> None:
        """Stop the fetches and close the connections and the tile file."""
        for pending in list(self._pending.values()):
            pending.cancel()
        await asyncio.gather(*self._pending.values(), return_exceptions=True)
        if self._session is not None:
            await self._session.close()
            self._session = None
        await asyncio.to_thread(self.files.close)

    async def _fetch(self, template: str, key: str, z: int, x: int, y: int,
                     kept: CachedTile | None) -> tuple[str, bytes]:
        url = tile_url(template, z, x, y)
        headers = {}
        if kept is not None and kept.etag:
            headers["If-None-Match"] = kept.etag
        if kept is not None and kept.last_modified:
            headers["If-Modified-Since"] = kept.last_modified
        if self._fetches is None:
            self._fetches = asyncio.Semaphore(FETCHES_AT_ONCE)
        try:
            async with self._fetches:
                async with self._client().get(url, headers=headers) as response:
                    now = self._clock()
                    if response.status == 304 and kept is not None:
                        fresh = fresh_for(response.headers, now)
                        tile = CachedTile(kept.body, kept.kind, now + (fresh or 0.0),
                                          response.headers.get("ETag", kept.etag),
                                          response.headers.get("Last-Modified", kept.last_modified))
                    elif response.status == 200:
                        body = await _limited_body(response)
                        kind = image_type(body)
                        if kind is None:
                            raise TileUnavailable("the tile server's answer is not a PNG, JPEG or WebP image")
                        fresh = fresh_for(response.headers, now)
                        tile = CachedTile(body, kind, now + (fresh or 0.0), response.headers.get("ETag"),
                                          response.headers.get("Last-Modified"))
                    else:
                        raise TileUnavailable(f"the tile server answered {response.status} {response.reason or ''}"
                                              .rstrip())
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as error:
            reason = getattr(error, "strerror", None) or type(error).__name__
            return self._fallback(kept, f"cannot reach {URL(url).host}: {reason}")
        except TileUnavailable as error:
            return self._fallback(kept, f"{URL(url).host}: {error}")
        if fresh is not None:
            await asyncio.to_thread(self.cache.write, key, z, x, y, tile)
        return tile.kind, tile.body

    def _fallback(self, kept: CachedTile | None, reason: str) -> tuple[str, bytes]:
        self._warn(reason + ("; the tiles kept are shown" if kept is not None else ""))
        if kept is None:
            raise TileUnavailable(reason)
        return kept.kind, kept.body

    def _warn(self, reason: str) -> None:
        now = time.monotonic()
        if now - self._warned_s >= WARNING_EVERY_S:
            self._warned_s = now
            log.warning("map tiles: %s", reason)

    def _client(self) -> aiohttp.ClientSession:
        if self._session is None:
            self._session = aiohttp.ClientSession(headers={"User-Agent": USER_AGENT},
                                                  timeout=aiohttp.ClientTimeout(total=FETCH_TIMEOUT_S))
        return self._session


async def _limited_body(response: aiohttp.ClientResponse) -> bytes:
    if response.content_length is not None and response.content_length > TILE_MAX_BYTES:
        raise TileUnavailable(f"the tile server's image is larger than {TILE_MAX_BYTES // (1024 * 1024)} MiB")
    chunks = []
    size = 0
    async for chunk in response.content.iter_chunked(64 * 1024):
        size += len(chunk)
        if size > TILE_MAX_BYTES:
            raise TileUnavailable(f"the tile server's image is larger than {TILE_MAX_BYTES // (1024 * 1024)} MiB")
        chunks.append(chunk)
    return b"".join(chunks)
