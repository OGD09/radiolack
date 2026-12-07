"""The maps' backgrounds (tiles.py): the choices and their checks, the
caching headers, the cache on disk and the fetcher, against a stand-in
tile server on 127.0.0.1, never a real one, and the tile files, which the
tests write themselves."""

import asyncio
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from aiohttp import web

from radiolack import __version__, tiles
from radiolack.tiles import (OSM_ATTRIBUTION, OSM_TEMPLATE, CachedTile, MapTiles, TileCache, TileFetcher,
                             TileFile, TileFileReader, TileUnavailable, changed_tiles, checked_attribution,
                             checked_file, checked_template, fresh_for, image_type, needs_reading, read_tile_file,
                             saved_tiles, with_file)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"\x01" * 40
WEBP = b"RIFF\x20\x00\x00\x00WEBPVP8 " + b"\x02" * 30


def write_mbtiles(path: Path, tiles_: dict[tuple[int, int, int], bytes],
                  metadata: dict[str, str] | None = None) -> Path:
    """An MBTiles file at ``path`` holding ``tiles_`` by their zoom, column
    and row as the maps count them, from the north, which the file keeps
    from the south, as TMS counts."""
    database = sqlite3.connect(path)
    try:
        database.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
        database.execute("CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, "
                         "tile_data BLOB)")
        database.execute("CREATE UNIQUE INDEX tile_index ON tiles (zoom_level, tile_column, tile_row)")
        database.executemany("INSERT INTO metadata VALUES (?, ?)",
                             ({"name": "Test map", "format": "png"} if metadata is None else metadata).items())
        database.executemany("INSERT INTO tiles VALUES (?, ?, ?, ?)",
                             [(z, x, (1 << z) - 1 - y, body) for (z, x, y), body in tiles_.items()])
        database.commit()
    finally:
        database.close()
    return path


MAPS = ("adsb", "aprs")      # the plugins that have a map, in their order
NAMES = {"adsb": "ADS-B", "aprs": "APRS"}


def shown(source: str, url: str = "", attribution: str = "", file: str = "", other: str = "none") -> MapTiles:
    """ADS-B's map showing ``source`` and APRS's ``other``."""
    return MapTiles((("adsb", source), ("aprs", other)), url, attribution, file)


class ChoiceTest(unittest.TestCase):
    def test_offline_by_default(self):
        tiles_ = MapTiles.offline(MAPS)
        self.assertEqual((tiles_.source, tiles_.sources(), tiles_.source_of("aprs")), ("none", {"none"}, "none"))
        self.assertEqual((tiles_.template("none"), tiles_.key("none"), tiles_.attribution_of("none")),
                         (None, None, None))
        self.assertEqual(tiles_.report_line(NAMES),
                         "Map backgrounds: ADS-B, Natural Earth, offline; APRS, Natural Earth, offline")
        self.assertEqual(MapTiles().report_line(NAMES), "Map backgrounds: no map")

    def test_openstreetmap_s_address_and_attribution(self):
        osm = shown("osm")
        self.assertEqual(osm.template("osm"), "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
        self.assertEqual(osm.attribution_of("osm"), "© OpenStreetMap contributors")
        self.assertRegex(osm.key("osm"), "^[0-9a-f]{16}$")

    def test_the_satellite_s_address_attribution_and_zooms(self):
        satellite = shown("satellite", other="osm")
        template = satellite.template("satellite")
        # EOX's Sentinel-2 cloudless of 2016 alone, under CC BY 4.0, by HTTPS, rows before columns.
        self.assertEqual(template, tiles.SATELLITE_TEMPLATE)
        self.assertTrue(template.startswith("https://tiles.maps.eox.at/"), template)
        self.assertIn("/s2cloudless_3857/", template)
        self.assertTrue(template.endswith("/{z}/{y}/{x}.jpg"), template)
        self.assertEqual(checked_template(template), template)
        self.assertEqual(satellite.attribution_of("satellite"),
                         "EOxCloudless https://cloudless.eox.at by EOX IT Services GmbH "
                         "(Contains modified Copernicus Sentinel data 2016)")
        self.assertLessEqual(len(satellite.attribution_of("satellite")), tiles.ATTRIBUTION_MAX)
        self.assertEqual((satellite.zooms("satellite"), satellite.zooms("osm"), satellite.zooms("none")),
                         ((0, 14), None, None))
        self.assertNotEqual(satellite.key("satellite"), satellite.key("osm"))
        self.assertEqual(satellite.served(satellite.key("satellite")), "satellite")
        self.assertEqual(satellite.describe(True)["maps"]["adsb"],
                         {"source": "satellite", "key": satellite.key("satellite"),
                          "attribution": satellite.attribution_of("satellite"), "min_zoom": 0, "max_zoom": 14})
        self.assertEqual(satellite.report_line(NAMES),
                         "Map backgrounds: ADS-B, Sentinel-2 satellite, online; APRS, OpenStreetMap, online")
        self.assertEqual(changed_tiles(MapTiles.offline(MAPS), {"plugin": "adsb", "source": "satellite"}),
                         shown("satellite"))
        self.assertEqual(saved_tiles(satellite.stored(), MAPS), satellite)

    def test_the_key_changes_with_the_address_and_does_not_tell_it(self):
        one = shown("custom", "https://a.example/{z}/{x}/{y}.png?key=one", "A")
        other = shown("custom", "https://a.example/{z}/{x}/{y}.png?key=two", "A")
        self.assertNotEqual(one.key("custom"), other.key("custom"))
        self.assertEqual(one.key("custom"), shown("custom", one.url, "B").key("custom"))
        self.assertNotIn("one", one.key("custom"))

    def test_only_the_backgrounds_that_a_map_shows_are_served(self):
        both = shown("osm", "https://a.example/{z}/{x}/{y}.png", "A", other="custom")
        self.assertEqual((both.served(both.key("osm")), both.served(both.key("custom"))), ("osm", "custom"))
        osm_alone = shown("osm", "https://a.example/{z}/{x}/{y}.png", "A")
        self.assertIsNone(osm_alone.served(both.key("custom")))
        self.assertIsNone(osm_alone.served("0123456789abcdef"))

    def test_each_map_s_background_is_described(self):
        both = shown("osm", "https://a.example/{z}/{x}/{y}.png?key=secret", "A", other="custom")
        state = both.describe(True)
        self.assertEqual(state, {"type": "map_tiles", "source": "osm", "key": both.key("osm"),
                                 "attribution": OSM_ATTRIBUTION, "min_zoom": None, "max_zoom": None,
                                 "maps": {"adsb": {"source": "osm", "key": both.key("osm"),
                                                   "attribution": OSM_ATTRIBUTION, "min_zoom": None,
                                                   "max_zoom": None},
                                          "aprs": {"source": "custom", "key": both.key("custom"),
                                                   "attribution": "A", "min_zoom": None, "max_zoom": None}}})
        self.assertNotIn("secret", str(state))
        self.assertEqual(both.report_line(NAMES),
                         "Map backgrounds: ADS-B, OpenStreetMap, online; APRS, a custom tile server, online")
        self.assertNotIn("secret", both.report_line(NAMES))

    def test_a_remote_device_never_gets_the_custom_server(self):
        kept = shown("osm", "https://a.example/{z}/{x}/{y}.png?key=secret", "A")
        self.assertNotIn("custom_url", kept.describe(True))
        self.assertNotIn("secret", str(kept.describe(True)))
        self.assertEqual(kept.describe(False)["custom_url"], kept.url)
        self.assertNotIn("secret", kept.report_line(NAMES))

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
        offline = MapTiles.offline(MAPS)
        custom = changed_tiles(offline, {"source": "custom", "custom_url": "https://t.example/{z}/{x}/{y}",
                                         "custom_attribution": "T"})
        # Without a plugin, as an older interface asks, every map.
        self.assertEqual(custom, shown("custom", "https://t.example/{z}/{x}/{y}", "T", other="custom"))
        # Another source keeps the custom server, and custom takes it back.
        self.assertEqual(changed_tiles(custom, {"source": "none"}), shown("none", custom.url, "T"))
        self.assertEqual(changed_tiles(shown("none", custom.url, "T", other="none"), {"source": "custom"}), custom)
        # A plugin's map alone.
        self.assertEqual(changed_tiles(custom, {"plugin": "aprs", "source": "osm"}),
                         shown("custom", custom.url, "T", other="osm"))
        # The custom server may change while another source is in use, for every map that shows it.
        self.assertEqual(changed_tiles(custom, {"plugin": "adsb", "source": "osm",
                                                "custom_url": "https://u.example/{z}/{x}/{y}",
                                                "custom_attribution": "U"}),
                         shown("osm", "https://u.example/{z}/{x}/{y}", "U", other="custom"))
        for changes, why in (({}, "unknown map background: None"), ({"source": "aerial"}, "unknown map background"),
                             ({"source": "custom"}, "needs its address and its attribution"),
                             ({"source": "osm", "custom_url": "https://t.example/{z}/{x}/{y}"}, "together"),
                             ({"source": "osm", "zoom": 3}, "unknown map tiles field: zoom"),
                             ({"plugin": "fm", "source": "osm"}, "no map of the plugin fm"),
                             ({"plugin": ["adsb"], "source": "osm"}, "no map of the plugin")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, why):
                changed_tiles(offline, changes)

    def test_saved_backgrounds(self):
        self.assertEqual(saved_tiles(None, MAPS), MapTiles.offline(MAPS))
        kept = shown("osm", "https://t.example/{z}/{x}/{y}", "T", other="custom")
        self.assertEqual(kept.stored(), {"source": "osm", "maps": {"adsb": "osm", "aprs": "custom"},
                                         "url": "https://t.example/{z}/{x}/{y}", "attribution": "T", "file": None})
        self.assertEqual(saved_tiles(kept.stored(), MAPS), kept)
        self.assertEqual(saved_tiles(shown("osm").stored(), MAPS), shown("osm"))
        # A file saved before each map had its own: every map shows its source.
        self.assertEqual(saved_tiles({"source": "osm", "url": None, "attribution": None, "file": None}, MAPS),
                         shown("osm", other="osm"))
        # A map that the file does not name, as a plugin added later, shows Natural Earth; one that it names
        # and that is gone is left out.
        self.assertEqual(saved_tiles({"source": "osm", "maps": {"adsb": "osm", "gone": "osm"}}, MAPS),
                         shown("osm"))
        self.assertEqual(saved_tiles({"source": "osm", "maps": {"adsb": "osm"}}, ("adsb", "aprs", "later")),
                         MapTiles((("adsb", "osm"), ("aprs", "none"), ("later", "none"))))
        for saved in ("osm", {"source": "custom", "url": None, "attribution": None},
                      {"source": "osm", "url": "https://t.example/{z}/{x}", "attribution": "T"},
                      {"source": "osm", "maps": ["adsb"]}, {"maps": {"adsb": "aerial"}},
                      {"maps": {"adsb": "custom"}}):
            with self.subTest(saved=saved), self.assertLogs("radiolack", "WARNING"):
                self.assertEqual(saved_tiles(saved, MAPS), MapTiles.offline(MAPS))

    def test_the_cache_folder(self):
        self.assertEqual(tiles.default_folder({"XDG_CACHE_HOME": "/somewhere/cache"}),
                         Path("/somewhere/cache/radiolack/tiles"))
        self.assertEqual(tiles.default_folder({"XDG_CACHE_HOME": "relative", "HOME": "/home/someone"}),
                         Path("/home/someone/.cache/radiolack/tiles"))

    def test_images(self):
        self.assertEqual([image_type(body) for body in (PNG, JPEG, WEBP, b"<svg/>", b"", b"RIFF0000WAVE")],
                         ["image/png", "image/jpeg", "image/webp", None, None, None])


class TileFileTest(unittest.TestCase):
    """An MBTiles file chosen as the background: its path's checks, what
    it says of itself and its tiles."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def file(self, tiles_=None, metadata=None, name="map.mbtiles") -> Path:
        return write_mbtiles(self.folder / name, {(2, 1, 0): PNG, (2, 1, 1): PNG, (4, 3, 2): PNG}
                             if tiles_ is None else tiles_, metadata)

    def test_paths(self):
        self.assertEqual(checked_file(" /maps/../maps/region.mbtiles "), "/maps/region.mbtiles")
        self.assertEqual(checked_file("~/Maps/region.mbtiles"), os.path.expanduser("~/Maps/region.mbtiles"))
        for path, why in ((None, "is a path"), ("", "is empty"), ("  ", "is empty"), ("maps/region.mbtiles", "full path"),
                          ("/maps/a\0b", "is a path"), ("/" + "a" * tiles.FILE_PATH_MAX, "is a path")):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, why):
                checked_file(path)

    def test_what_a_file_says_of_itself(self):
        path = self.file(metadata={"name": "Region", "format": "png",
                                   "attribution": '<a href="https://example.org">&copy; Example</a>\n data'})
        info = read_tile_file(str(path))
        status = path.stat()
        self.assertEqual(info, TileFile("\u00a9 Example data", "image/png", 2, 4,
                                        f"{status.st_size}-{status.st_mtime_ns}"))
        # Without an attribution, its name, then the file's.
        self.assertEqual(read_tile_file(str(self.file(metadata={"name": "Region"}, name="b.mbtiles"))).attribution,
                         "Region")
        self.assertEqual(read_tile_file(str(self.file(metadata={}, name="c.mbtiles"))).attribution, "c.mbtiles")
        long = read_tile_file(str(self.file(metadata={"attribution": "x" * 300}, name="d.mbtiles"))).attribution
        self.assertEqual(len(long), tiles.ATTRIBUTION_MAX)
        # Its zooms are its tiles', within the map's; its tiles' type is theirs.
        deep = read_tile_file(str(self.file({(18, 1, 1): JPEG, (21, 2, 2): JPEG}, {"format": "jpg"}, "e.mbtiles")))
        self.assertEqual((deep.kind, deep.min_zoom, deep.max_zoom), ("image/jpeg", 18, tiles.MAX_ZOOM))

    def test_files_that_are_not_used(self):
        (self.folder / "text.mbtiles").write_text("not a database")
        (self.folder / "folder.mbtiles").mkdir()
        empty = sqlite3.connect(self.folder / "empty.mbtiles")
        empty.execute("CREATE TABLE other (a)")
        empty.close()
        cases = [
            (self.folder / "missing.mbtiles", "does not exist"),
            (self.folder / "folder.mbtiles", "not a file"),
            (self.folder / "text.mbtiles", "not an MBTiles file"),
            (self.folder / "empty.mbtiles", "not an MBTiles file"),
            (self.file({}, name="none.mbtiles"), "holds no tiles"),
            (self.file({(25, 1, 1): PNG}, name="deep.mbtiles"), "no tiles from zoom 0 to 19"),
            (self.file({(1, 0, 0): b"\x1f\x8b..."}, {"format": "pbf"}, "vector.mbtiles"), "vector tiles"),
            (self.file({(1, 0, 0): PNG}, {"format": "tiff"}, "tiff.mbtiles"), "are tiff, not PNG"),
            (self.file({(1, 0, 0): b"GIF89a..."}, {}, "gif.mbtiles"), "not PNG, JPEG or WebP images")]
        if os.geteuid() != 0:
            locked = self.file(name="locked.mbtiles")
            locked.chmod(0)
            cases.append((locked, "may not read"))
        for path, why in cases:
            with self.subTest(path=path.name), self.assertRaisesRegex(ValueError, why) as raised:
                read_tile_file(str(path))
            self.assertNotIn(str(self.folder), str(raised.exception))

    def test_the_reader_counts_rows_from_the_north(self):
        path = str(write_mbtiles(self.folder / "rows.mbtiles", {(2, 1, 0): PNG, (2, 1, 3): JPEG, (3, 0, 0): b"x"}))
        reader = TileFileReader()
        self.addCleanup(reader.close)
        self.assertEqual(reader.tile(path, "1", 2, 1, 0), ("image/png", PNG))
        self.assertEqual(reader.tile(path, "1", 2, 1, 3), ("image/jpeg", JPEG))
        self.assertIsNone(reader.tile(path, "1", 2, 1, 1))
        with self.assertRaisesRegex(TileUnavailable, "not a PNG, JPEG or WebP"):
            reader.tile(path, "1", 3, 0, 0)
        # Another file takes the first's place.
        other = str(write_mbtiles(self.folder / "other.mbtiles", {(2, 1, 0): WEBP}))
        self.assertEqual(reader.tile(other, "1", 2, 1, 0), ("image/webp", WEBP))
        # A file replaced, then chosen again, opens again; one that cannot be read, once it can.
        os.rename(other, other + ".old")
        write_mbtiles(Path(other), {(2, 1, 0): JPEG})
        self.assertEqual(reader.tile(other, "1", 2, 1, 0), ("image/webp", WEBP))      # the same choice
        self.assertEqual(reader.tile(other, "2", 2, 1, 0), ("image/jpeg", JPEG))
        os.replace(other, other + ".new")
        Path(other).write_text("not a database")
        with self.assertRaisesRegex(TileUnavailable, "cannot be read"):
            reader.tile(other, "3", 2, 1, 0)
        os.replace(other + ".new", other)
        self.assertEqual(reader.tile(other, "3", 2, 1, 0), ("image/jpeg", JPEG))

    def test_a_file_chosen(self):
        path = str(self.file())
        info = read_tile_file(path)
        offline = MapTiles.offline(MAPS)
        chosen = changed_tiles(offline, {"plugin": "adsb", "source": "file", "file": path})
        self.assertEqual(chosen, shown("file", file=path))
        self.assertTrue(needs_reading(offline, {"plugin": "adsb", "source": "file", "file": path}, chosen))
        used = with_file(chosen, info)
        self.assertEqual((used.attribution_of("file"), used.template("file"), used.tile_file("file")),
                         ("Test map", None, info))
        self.assertRegex(used.key("file"), "^[0-9a-f]{16}$")
        self.assertEqual(used.served(used.key("file")), "file")
        self.assertEqual(used.report_line(NAMES),
                         "Map backgrounds: ADS-B, a file of tiles, offline; APRS, Natural Earth, offline")
        # Another source keeps the file, read, which choosing it again reads anew, for any map that did not show
        # it; a map that showed it already does not read it again.
        osm = changed_tiles(used, {"plugin": "adsb", "source": "osm"})
        self.assertEqual((osm.file, osm.file_info, osm.tile_file("osm"), osm.attribution_of("osm")),
                         (path, info, None, OSM_ATTRIBUTION))
        self.assertIsNone(osm.served(used.key("file")))
        self.assertTrue(needs_reading(osm, {"source": "file"}, changed_tiles(osm, {"source": "file"})))
        again = {"plugin": "adsb", "source": "file"}
        self.assertFalse(needs_reading(used, again, changed_tiles(used, again)))
        aprs = {"plugin": "aprs", "source": "file"}
        self.assertTrue(needs_reading(used, aprs, changed_tiles(used, aprs)))
        # No map that shows it: nothing to read.
        aside = {"plugin": "adsb", "source": "osm", "file": path}
        self.assertFalse(needs_reading(offline, aside, changed_tiles(offline, aside)))
        # The key follows the file's path and stamp.
        self.assertNotEqual(used.key("file"),
                            with_file(chosen, TileFile("Test map", "image/png", 2, 4, "other")).key("file"))
        # The path and the problem stay on this computer.
        self.assertEqual(used.describe(True)["maps"]["adsb"], {"source": "file", "key": used.key("file"),
                                                               "attribution": "Test map", "min_zoom": 2,
                                                               "max_zoom": 4})
        self.assertNotIn(path, str(used.describe(True)))
        here = used.describe(False)
        self.assertEqual((here["file"], here["file_problem"]), (path, None))
        self.assertEqual(saved_tiles(used.stored(), MAPS), used)
        with self.assertRaisesRegex(ValueError, "needs its path"):
            changed_tiles(offline, {"source": "file"})

    def test_a_saved_file_that_cannot_be_read_stays_chosen_with_its_problem(self):
        path = str(self.folder / "gone.mbtiles")
        with self.assertLogs("radiolack", "WARNING") as logs:
            kept = saved_tiles({"source": "file", "file": path}, MAPS)
        self.assertEqual((kept.source_of("aprs"), kept.file, kept.key("file"), kept.attribution_of("file")),
                         ("file", path, None, None))
        self.assertEqual(kept.describe(False)["file_problem"], "the file does not exist")
        self.assertNotIn("file_problem", kept.describe(True))
        self.assertNotIn(str(self.folder), "\n".join(logs.output))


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
