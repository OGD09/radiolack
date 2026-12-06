"""The maps' online backgrounds (docs/design/plugins.md, Network options):
raster tiles that Radiolack fetches from a tile server, keeps in a cache on
disk and serves to its own interfaces, remote devices included, which never
reach the tile server themselves.

The maps' background is one of ``SOURCES``: Natural Earth's lines alone,
offline, by default; OpenStreetMap's standard tiles; or a tile server that
the user names, by an address holding ``{z}``, ``{x}`` and ``{y}``, with the
attribution that its terms ask for. Only this computer's interfaces choose
it (server.py refuses the others). The custom server's address may hold a
key: it stays on this computer, never in a remote device's state, the log
or a problem report, which name its host at most.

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

Only PNG, JPEG and WebP images are served, whatever the server calls them,
each ``TILE_MAX_BYTES`` at most.
"""

from __future__ import annotations

import asyncio
import email.utils
import hashlib
import json
import logging
import os
import re
import tempfile
import threading
import time
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aiohttp
from yarl import URL

from . import PROJECT_URL, __version__

log = logging.getLogger("radiolack")

SOURCES = ("none", "osm", "custom")
OSM_TEMPLATE = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
OSM_ATTRIBUTION = "© OpenStreetMap contributors"
USER_AGENT = f"Radiolack/{__version__} (+{PROJECT_URL})"
PLACEHOLDERS = ("{z}", "{x}", "{y}")
URL_MAX = 2048
ATTRIBUTION_MAX = 200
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


@dataclass(frozen=True)
class MapTiles:
    """The maps' background: its ``source``, and the custom server's
    ``url`` and ``attribution``, kept while another source is in use."""

    source: str = "none"
    url: str = ""
    attribution: str = ""

    def template(self) -> str | None:
        """The address of the tiles in use, or None offline."""
        if self.source == "osm":
            return OSM_TEMPLATE
        if self.source == "custom":
            return self.url
        return None

    def attribution_in_use(self) -> str | None:
        """What the maps credit for the tiles in use, or None offline."""
        if self.source == "osm":
            return OSM_ATTRIBUTION
        if self.source == "custom":
            return self.attribution
        return None

    def key(self) -> str | None:
        """The tiles' name in the interfaces' addresses and the cache,
        which changes with the server's address and stands for it without
        telling it; None offline."""
        template = self.template()
        if template is None:
            return None
        return hashlib.sha256(template.encode("utf-8")).hexdigest()[:KEY_LENGTH]

    def describe(self, remote: bool) -> dict[str, Any]:
        """The map tiles message (docs/design/protocol.md): a remote device
        gets neither the custom server's address nor its attribution
        unless in use."""
        state: dict[str, Any] = {"type": "map_tiles", "source": self.source, "key": self.key(),
                                 "attribution": self.attribution_in_use()}
        if not remote:
            state["custom_url"] = self.url or None
            state["custom_attribution"] = self.attribution or None
        return state

    def stored(self) -> dict[str, Any]:
        """What the settings file keeps."""
        return {"source": self.source, "url": self.url or None, "attribution": self.attribution or None}

    def report_line(self) -> str:
        """The problem report's line: whether the maps reach the network,
        without the custom server's address."""
        if self.source == "osm":
            return "Map background: OpenStreetMap, online"
        if self.source == "custom":
            return "Map background: a custom tile server, online"
        return "Map background: Natural Earth, offline"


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


def changed_tiles(current: MapTiles, changes: Mapping[str, object]) -> MapTiles:
    """The background that ``changes`` asks for: ``source``, required, and
    the custom server's ``custom_url`` and ``custom_attribution``, given
    together. Raises ValueError, changing nothing, for another field or
    value, and for a custom source without a server."""
    for name in changes:
        if name not in ("source", "custom_url", "custom_attribution"):
            raise ValueError(f"unknown map tiles field: {str(name)[:40]}")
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
    return MapTiles(str(source), url, attribution)


def saved_tiles(saved: object) -> MapTiles:
    """The background as the settings file kept it: offline when it kept
    none or something else, which the log says without the address."""
    if saved is None:
        return MapTiles()
    try:
        if not isinstance(saved, dict):
            raise ValueError("not an object")
        url, attribution = saved.get("url"), saved.get("attribution")
        changes: dict[str, object] = {"source": saved.get("source")}
        if url is not None or attribution is not None:
            changes.update(custom_url=url, custom_attribution=attribution)
        return changed_tiles(MapTiles(), changes)
    except ValueError as error:
        log.warning("the saved map background is not used: %s", error)
        return MapTiles()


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

    def _settled(self, name: tuple[str, int, int, int], done: asyncio.Future) -> None:
        self._pending.pop(name, None)
        if not done.cancelled():
            done.exception()        # retrieved: whoever waited has it

    async def close(self) -> None:
        """Stop the fetches and close the connections."""
        for pending in list(self._pending.values()):
            pending.cancel()
        await asyncio.gather(*self._pending.values(), return_exceptions=True)
        if self._session is not None:
            await self._session.close()
            self._session = None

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
        now = time.monotonic()
        if now - self._warned_s >= WARNING_EVERY_S:
            self._warned_s = now
            log.warning("map tiles: %s%s", reason, "; the tiles kept are shown" if kept is not None else "")
        if kept is None:
            raise TileUnavailable(reason)
        return kept.kind, kept.body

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
