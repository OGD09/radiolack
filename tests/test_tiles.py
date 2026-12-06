"""The maps' online backgrounds (tiles.py): the choices and their checks,
the caching headers, the cache on disk and the fetcher, against a stand-in
tile server on 127.0.0.1, never a real one."""

import asyncio
import os
import tempfile
import time
import unittest
from pathlib import Path

from aiohttp import web

from radiolack import __version__, tiles
from radiolack.tiles import (OSM_ATTRIBUTION, OSM_TEMPLATE, CachedTile, MapTiles, TileCache, TileFetcher,
                             TileUnavailable, changed_tiles, checked_attribution, checked_template, fresh_for,
                             image_type, saved_tiles)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"\x01" * 40
WEBP = b"RIFF\x20\x00\x00\x00WEBPVP8 " + b"\x02" * 30


class ChoiceTest(unittest.TestCase):
    def test_offline_by_default(self):
        tiles_ = MapTiles()
        self.assertEqual((tiles_.template(), tiles_.key(), tiles_.attribution_in_use()), (None, None, None))
        self.assertEqual(tiles_.report_line(), "Map background: Natural Earth, offline")

    def test_openstreetmap_s_address_and_attribution(self):
        osm = MapTiles("osm")
        self.assertEqual(osm.template(), "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
        self.assertEqual(osm.attribution_in_use(), "© OpenStreetMap contributors")
        self.assertRegex(osm.key(), "^[0-9a-f]{16}$")

    def test_the_key_changes_with_the_address_and_does_not_tell_it(self):
        one = MapTiles("custom", "https://a.example/{z}/{x}/{y}.png?key=one", "A")
        other = MapTiles("custom", "https://a.example/{z}/{x}/{y}.png?key=two", "A")
        self.assertNotEqual(one.key(), other.key())
        self.assertEqual(one.key(), MapTiles("custom", one.url, "B").key())
        self.assertNotIn("one", one.key())

    def test_a_remote_device_never_gets_the_custom_server(self):
        kept = MapTiles("osm", "https://a.example/{z}/{x}/{y}.png?key=secret", "A")
        self.assertEqual(kept.describe(True), {"type": "map_tiles", "source": "osm", "key": kept.key(),
                                               "attribution": OSM_ATTRIBUTION})
        self.assertEqual(kept.describe(False)["custom_url"], kept.url)
        self.assertNotIn("secret", kept.report_line())

    def test_addresses(self):
        for url in ("https://tiles.example/{z}/{x}/{y}.png", "http://192.168.1.20:8080/osm/{z}/{x}/{y}.png",
                    "https://server.arcgisonline.example/tile/{z}/{y}/{x}",
                    "https://tiles.example/{z}/{x}/{y}.jpg?api_key=abc&style=dark",
                    "  https://tiles.example/{z}/{x}/{y}  "):
            with self.subTest(url=url):
                self.assertEqual(checked_template(url), url.strip())
        for url, why in (
                (3, "must be a text"), ("", "is empty"), ("https://tiles.example/{z}/{x}.png", "must hold {y}"),
                ("https://tiles.example/{z}/{x}/{y}/{s}.png", "not {s}"),
                ("https://{s}.tiles.example/{z}/{x}/{y}.png", "not {s}"),
                ("https://tiles.example/{-y}/{z}/{x}/{y}.png", "not {-y}"),
                ("ftp://tiles.example/{z}/{x}/{y}.png", "http:// or https://"),
                ("tiles.example/{z}/{x}/{y}.png", "http:// or https://"),
                ("https://tiles.{z}.example/{x}/{y}.png", "host may not hold"),
                ("https://tiles.example/{z}/{x}/{y}.png\nX-Other: 1", "space or a control character"),
                ("https://tiles.example/{z} /{x}/{y}.png", "space or a control character"),
                ("https://tiles.example/" + "a" * tiles.URL_MAX + "/{z}/{x}/{y}", "longer than")):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, why.replace("{", r"\{")):
                checked_template(url)

    def test_attributions(self):
        self.assertEqual(checked_attribution("  Tiles © Example, data © OpenStreetMap  "),
                         "Tiles © Example, data © OpenStreetMap")
        for text, why in ((None, "must be a text"), ("", "is empty"), ("  ", "is empty"),
                          ("a" * (tiles.ATTRIBUTION_MAX + 1), "longer than"), ("one\ntwo", "one line"),
                          ("one two", "one line")):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, why):
                checked_attribution(text)

    def test_changes(self):
        custom = changed_tiles(MapTiles(), {"source": "custom", "custom_url": "https://t.example/{z}/{x}/{y}",
                                            "custom_attribution": "T"})
        self.assertEqual(custom, MapTiles("custom", "https://t.example/{z}/{x}/{y}", "T"))
        # Another source keeps the custom server, and custom takes it back.
        self.assertEqual(changed_tiles(custom, {"source": "none"}), MapTiles("none", custom.url, "T"))
        self.assertEqual(changed_tiles(MapTiles("none", custom.url, "T"), {"source": "custom"}), custom)
        # The custom server may change while another source is in use.
        self.assertEqual(changed_tiles(custom, {"source": "osm", "custom_url": "https://u.example/{z}/{x}/{y}",
                                                "custom_attribution": "U"}),
                         MapTiles("osm", "https://u.example/{z}/{x}/{y}", "U"))
        for changes, why in (({}, "unknown map background: None"), ({"source": "satellite"}, "unknown map background"),
                             ({"source": "custom"}, "needs its address and its attribution"),
                             ({"source": "osm", "custom_url": "https://t.example/{z}/{x}/{y}"}, "together"),
                             ({"source": "osm", "zoom": 3}, "unknown map tiles field: zoom")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, why):
                changed_tiles(MapTiles(), changes)

    def test_saved_backgrounds(self):
        self.assertEqual(saved_tiles(None), MapTiles())
        kept = MapTiles("osm", "https://t.example/{z}/{x}/{y}", "T")
        self.assertEqual(saved_tiles(kept.stored()), kept)
        self.assertEqual(saved_tiles(MapTiles("osm").stored()), MapTiles("osm"))
        for saved in ("osm", {"source": "custom", "url": None, "attribution": None},
                      {"source": "osm", "url": "https://t.example/{z}/{x}", "attribution": "T"}):
            with self.subTest(saved=saved), self.assertLogs("radiolack", "WARNING"):
                self.assertEqual(saved_tiles(saved), MapTiles())

    def test_the_cache_folder(self):
        self.assertEqual(tiles.default_folder({"XDG_CACHE_HOME": "/somewhere/cache"}),
                         Path("/somewhere/cache/radiolack/tiles"))
        self.assertEqual(tiles.default_folder({"XDG_CACHE_HOME": "relative", "HOME": "/home/someone"}),
                         Path("/home/someone/.cache/radiolack/tiles"))

    def test_images(self):
        self.assertEqual([image_type(body) for body in (PNG, JPEG, WEBP, b"<svg/>", b"", b"RIFF0000WAVE")],
                         ["image/png", "image/jpeg", "image/webp", None, None, None])


class FreshnessTest(unittest.TestCase):
    NOW = 1_800_000_000.0

    def test_caching_headers(self):
        date = "Fri, 15 Jan 2027 08:00:00 GMT"
        for headers, fresh in (
                ({}, tiles.DEFAULT_FRESH_S),
                ({"Cache-Control": "max-age=604800, stale-while-revalidate=86400"}, 604800),
                ({"Cache-Control": "public, max-age=0"}, 0), ({"Cache-Control": "max-age=-5"}, 0),
                ({"Cache-Control": "max-age=abc"}, 0), ({"Cache-Control": "no-cache"}, 0),
                ({"Cache-Control": "no-store"}, None), ({"Cache-Control": "NO-STORE"}, None),
                ({"Cache-Control": "max-age=99999999999"}, tiles.LONGEST_FRESH_S),
                ({"Date": date, "Expires": "Fri, 15 Jan 2027 09:00:00 GMT"}, 3600),
                ({"Date": date, "Expires": "Fri, 15 Jan 2027 07:00:00 GMT"}, 0),
                ({"Expires": "0"}, 0),
                ({"Cache-Control": "max-age=60", "Expires": "Fri, 15 Jan 2027 09:00:00 GMT"}, 60)):
            with self.subTest(headers=headers):
                self.assertEqual(fresh_for(headers, self.NOW), fresh)


class CacheTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name) / "tiles"

    def test_keeps_a_tile_with_its_headers(self):
        cache = TileCache(self.folder)
        self.assertIsNone(cache.read("k", 3, 1, 2))
        cache.write("k", 3, 1, 2, CachedTile(PNG, "image/png", 123.5, '"abc"', "Wed, 01 Jan 2025 00:00:00 GMT"))
        self.assertEqual(cache.read("k", 3, 1, 2),
                         CachedTile(PNG, "image/png", 123.5, '"abc"', "Wed, 01 Jan 2025 00:00:00 GMT"))
        cache.write("k", 3, 1, 2, CachedTile(JPEG, "image/jpeg", 200.0))
        self.assertEqual(cache.read("k", 3, 1, 2), CachedTile(JPEG, "image/jpeg", 200.0))
        self.assertEqual(oct(self.folder.stat().st_mode & 0o777), "0o700")
        self.assertEqual(list(self.folder.rglob(".tile-*")), [])

    def test_a_damaged_file_is_dropped(self):
        cache = TileCache(self.folder)
        cache.write("k", 1, 0, 0, CachedTile(PNG, "image/png", 1.0))
        path = self.folder / "k/1/0/0.tile"
        for damaged in (b"", b"garbage", path.read_bytes()[:20], path.read_bytes().replace(b"image/png", b"image/gif")):
            with self.subTest(damaged=damaged):
                path.write_bytes(damaged)
                self.assertIsNone(cache.read("k", 1, 0, 0))
                self.assertFalse(path.exists())

    def test_makes_room_from_the_tiles_used_longest_ago(self):
        cache = TileCache(self.folder)
        cache.write("k", 5, 0, 0, CachedTile(PNG, "image/png", 1.0))
        cache.limit = cache.size() * 10     # ten tiles
        for x in range(8):
            cache.write("k", 5, x, 0, CachedTile(PNG, "image/png", 1.0))
            os.utime(self.folder / f"k/5/{x}/0.tile", (1000 + x, 1000 + x))
        cache.read("k", 5, 0, 0)        # used now: it stays
        for x in range(8, 14):
            cache.write("k", 5, x, 0, CachedTile(PNG, "image/png", 1.0))
        self.assertLessEqual(cache.size(), cache.limit)
        kept = sorted(int(path.parent.name) for path in self.folder.rglob("*.tile"))
        self.assertIn(0, kept)
        self.assertNotIn(1, kept)
        self.assertIn(13, kept)
        self.assertEqual(cache.size(), sum(path.stat().st_size for path in self.folder.rglob("*.tile")))

    def test_an_unwritable_folder_leaves_the_tile_out(self):
        self.folder.write_text("not a folder")
        cache = TileCache(self.folder)
        with self.assertLogs("radiolack", "WARNING"):
            cache.write("k", 1, 0, 0, CachedTile(PNG, "image/png", 1.0))
        self.assertIsNone(cache.read("k", 1, 0, 0))


class StandInTileServer:
    """A tile server on 127.0.0.1, which answers as each test sets it and
    notes every request."""

    def __init__(self):
        self.requests: list[web.Request] = []
        self.body = PNG
        self.status = 200
        self.headers: dict[str, str] = {"Cache-Control": "max-age=3600", "ETag": '"v1"'}
        self.delay_s = 0.0
        self.port = 0
        self._runner: web.AppRunner | None = None

    async def start(self):
        app = web.Application()
        app.router.add_get("/{z}/{x}/{y}.png", self._tile)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        self.port = site._server.sockets[0].getsockname()[1]

    async def stop(self):
        if self._runner is not None:
            runner, self._runner = self._runner, None
            await runner.cleanup()

    @property
    def template(self) -> str:
        return f"http://127.0.0.1:{self.port}/{{z}}/{{x}}/{{y}}.png?key=secret"

    async def _tile(self, request: web.Request) -> web.StreamResponse:
        self.requests.append(request)
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        etag = self.headers.get("ETag")
        if self.status == 200 and etag is not None and request.headers.get("If-None-Match") == etag:
            return web.Response(status=304, headers=self.headers)
        return web.Response(status=self.status, body=self.body, headers=self.headers, content_type="image/png")


class FetcherTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.server = StandInTileServer()
        await self.server.start()
        self.addAsyncCleanup(self.server.stop)
        self.now = 1_800_000_000.0
        self.fetcher = TileFetcher(Path(temporary.name) / "tiles", clock=lambda: self.now)
        self.addAsyncCleanup(self.fetcher.close)

    async def get(self, z=3, x=1, y=2):
        return await self.fetcher.tile(self.server.template, "k", z, x, y)

    async def test_fetches_once_then_serves_from_the_cache_while_fresh(self):
        self.assertEqual(await self.get(), ("image/png", PNG))
        [request] = self.server.requests
        self.assertEqual(request.path_qs, "/3/1/2.png?key=secret")
        self.assertEqual(request.headers["User-Agent"], f"Radiolack/{__version__} (+https://github.com/OGD09/radiolack)")
        self.assertNotIn("Referer", request.headers)
        self.assertNotIn("Cache-Control", request.headers)
        self.assertNotIn("Pragma", request.headers)
        self.now += 3599
        self.assertEqual(await self.get(), ("image/png", PNG))
        self.assertEqual(len(self.server.requests), 1)

    async def test_asks_again_once_stale_with_a_conditional_request(self):
        await self.get()
        self.now += 3601
        self.server.body = JPEG     # a 304 keeps the image kept
        self.assertEqual(await self.get(), ("image/png", PNG))
        self.assertEqual(self.server.requests[-1].headers["If-None-Match"], '"v1"')
        self.now += 3599            # fresh again, from the 304's headers
        await self.get()
        self.assertEqual(len(self.server.requests), 2)

    async def test_a_new_image_replaces_the_one_kept(self):
        await self.get()
        self.now += 3601
        self.server.headers = {"Cache-Control": "max-age=60", "ETag": '"v2"', "Last-Modified": "Mon, 04 Jan 2027 00:00:00 GMT"}
        self.server.body = WEBP
        self.assertEqual(await self.get(), ("image/webp", WEBP))
        self.now += 61
        await self.get()
        self.assertEqual(self.server.requests[-1].headers["If-Modified-Since"], "Mon, 04 Jan 2027 00:00:00 GMT")

    async def test_no_store_is_not_kept(self):
        self.server.headers = {"Cache-Control": "no-store"}
        await self.get()
        await self.get()
        self.assertEqual(len(self.server.requests), 2)
        self.assertEqual(self.fetcher.cache.size(), 0)

    async def test_the_tiles_kept_show_while_the_server_is_unreachable(self):
        await self.get()
        await self.server.stop()
        self.now += 10 * 24 * 3600
        with self.assertLogs("radiolack", "WARNING") as logs:
            self.assertEqual(await self.get(), ("image/png", PNG))
            with self.assertRaises(TileUnavailable):
                await self.get(x=0)
        # Its host alone, never the address, which may hold a key.
        self.assertIn("127.0.0.1", logs.output[0])
        self.assertNotIn("secret", "\n".join(logs.output))
        self.assertEqual(len(logs.output), 1)      # once a minute at most

    async def test_refusals_and_answers_that_are_not_images(self):
        for status, body in ((403, PNG), (404, PNG), (200, b"<svg onload='alert(1)'/>"), (200, b"")):
            with self.subTest(status=status, body=body[:10]):
                self.server.status, self.server.body = status, body
                self.fetcher._warned_s = -tiles.WARNING_EVERY_S
                with self.assertLogs("radiolack", "WARNING"), self.assertRaises(TileUnavailable):
                    await self.get(x=status % 8)
        self.assertEqual(self.fetcher.cache.size(), 0)

    async def test_an_image_too_large_is_refused(self):
        self.server.body = PNG + b"\x00" * tiles.TILE_MAX_BYTES
        with self.assertLogs("radiolack", "WARNING"), self.assertRaises(TileUnavailable):
            await self.get()

    async def test_one_fetch_for_a_tile_asked_at_once(self):
        self.server.delay_s = 0.2
        results = await asyncio.gather(*(self.get() for _ in range(5)))
        self.assertEqual(results, [("image/png", PNG)] * 5)
        self.assertEqual(len(self.server.requests), 1)

    async def test_a_client_that_goes_away_leaves_the_fetch_to_the_cache(self):
        self.server.delay_s = 0.2
        waiting = asyncio.ensure_future(self.get())
        await asyncio.sleep(0.05)
        waiting.cancel()
        await asyncio.sleep(0.3)
        self.assertEqual(await self.get(), ("image/png", PNG))
        self.assertEqual(len(self.server.requests), 1)

    async def test_a_few_fetches_at_a_time(self):
        self.server.delay_s = 0.2
        started = time.monotonic()
        await asyncio.gather(*(self.get(x=x) for x in range(tiles.FETCHES_AT_ONCE * 2)))
        self.assertGreaterEqual(time.monotonic() - started, 0.38)

    def test_openstreetmap_s_address_is_the_policy_s(self):
        self.assertEqual(OSM_TEMPLATE, "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
