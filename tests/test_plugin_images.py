"""Tests for the plugins' images over HTTP (server.py, ``_image``): the
file sent part by part from what the engine keeps, few at once, ended with
its client, over real sockets on 127.0.0.1 and ephemeral ports; then the
route on this computer's listener, on a plugin's images. Remote access's
is in test_remote_server.py."""

from __future__ import annotations

import asyncio
import functools
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import aiohttp
from aiohttp import web

from radiolack import server
from radiolack.engine import Engine
from radiolack.plugins.core import ImagePart
from radiolack.server import LOOPBACK_HOST, LocalServer
from tests.fakes import FakeSource
from tests.test_server import next_text, read_start

IMAGING = "tests.probe_plugins:IMAGING"
PNG = b"\x89PNG\r\n\x1a\n"
WAIT_S = 10.0


class StandInEngine:
    """Gives one image's file, ``data``, part by part, counting them, and
    how many downloads it serves at once at most."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.started_s = 1.0
        self.asked: list[int] = []          # the offsets
        self.held = asyncio.Event()         # the parts after the first wait for it
        self.held.set()
        self.open: set[int] = set()         # the numbers of the images on their way
        self.most = 0

    async def plugin_image(self, radio: int, plugin: str, number: int, view: str, offset: int,
                           length: int) -> ImagePart | None:
        if view != "image":
            return None
        self.asked.append(offset)
        self.open.add(number)
        self.most = max(self.most, len(self.open))
        if offset:
            await self.held.wait()
        if offset + length >= len(self.data):
            self.open.discard(number)
        return ImagePart(len(self.data), self.started_s, self.data[offset:offset + length])


class ImageDownloadTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = StandInEngine(bytes(range(256)) * 4096)       # 1 MiB, 32 parts
        self.allowed = True
        downloads = server._ImageDownloads()

        async def handler(request: web.Request) -> web.StreamResponse:
            client = request.headers.get("X-Client", "")
            return await server._image(request, self.engine, downloads, client, lambda: self.allowed)

        app = web.Application()
        app.router.add_get(server._IMAGE_ROUTE, handler, allow_head=False)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        self.addAsyncCleanup(self.runner.cleanup)
        site = web.TCPSite(self.runner, LOOPBACK_HOST, 0)
        await site.start()
        self.port = self.runner.addresses[0][1]
        self.session = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=0))
        self.addAsyncCleanup(self.session.close)

    async def get(self, number: int = 1, view: str = "image", **headers: str) -> tuple[int, bytes]:
        url = f"http://{LOOPBACK_HOST}:{self.port}/plugin-images/1/meteor/{number}/{view}"
        async with self.session.get(url, headers=headers) as response:
            return response.status, await response.read()

    async def until(self, condition) -> None:
        async def wait() -> None:
            while not condition():
                await asyncio.sleep(0.01)
        await asyncio.wait_for(wait(), WAIT_S)

    async def test_the_file_goes_whole_in_parts(self) -> None:
        self.assertEqual(await self.get(), (200, self.engine.data))
        self.assertEqual(self.engine.asked, list(range(0, len(self.engine.data), server._IMAGE_PART)))
        status, body = await self.get(view="ch1")
        self.assertEqual((status, b"meteor" in body or b"ch1" in body), (404, False))

    async def test_an_image_that_goes_or_is_another_s_meanwhile_ends_short(self) -> None:
        for change in ("gone", "another", "no longer allowed"):
            with self.subTest(change=change):
                self.engine.asked.clear()
                self.engine.held.clear()
                asked = asyncio.ensure_future(self.get())
                await self.until(lambda: len(self.engine.asked) == 2)
                if change == "gone":
                    self.engine.data = b""
                elif change == "another":
                    self.engine.started_s += 1
                else:
                    self.allowed = False
                self.engine.held.set()
                with self.assertRaises(aiohttp.ClientPayloadError):
                    await asked
                self.assertEqual(len(self.engine.asked), 2)
                self.engine.data = bytes(range(256)) * 4096
        self.assertEqual((await self.get())[0], 404)        # not allowed any more

    async def test_a_client_that_leaves_ends_its_download(self) -> None:
        self.engine.held.clear()
        asked = asyncio.ensure_future(self.get())
        await self.until(lambda: len(self.engine.asked) == 2)
        with self.assertNoLogs(level="WARNING"):        # closing a tab is no error
            asked.cancel()
            await asyncio.gather(asked, return_exceptions=True)
            await asyncio.sleep(0.05)
            self.engine.held.set()
            await asyncio.sleep(0.2)
        self.assertLessEqual(len(self.engine.asked), 3)
        self.assertEqual((await self.get(2))[0], 200)       # its turn given back

    async def test_a_client_that_does_not_read_holds_little_and_not_for_long(self) -> None:
        self.engine.data = bytes(64 * 1024 * 1024)
        with mock.patch.object(server, "_IMAGE_STALL_S", 0.3), socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            sock.connect((LOOPBACK_HOST, self.port))
            sock.sendall(b"GET /plugin-images/1/meteor/1/image HTTP/1.1\r\nHost: x\r\n\r\n")
            await self.until(lambda: self.engine.asked)
            await asyncio.sleep(1.0)
            asked = len(self.engine.asked)
            self.assertLess(asked * server._IMAGE_PART, 16 * 1024 * 1024)     # what the system's buffers took
            await asyncio.sleep(0.3)
            self.assertEqual(len(self.engine.asked), asked)
            self.engine.open.clear()
            # Both its turns are free again.
            self.engine.data = bytes(100)
            self.assertEqual([status for status, _ in await asyncio.gather(self.get(2), self.get(3))], [200, 200])

    async def test_few_go_at_once_and_few_wait(self) -> None:
        self.engine.held.clear()
        many = server._IMAGES_PER_CLIENT + server._IMAGES_WAITING
        asked = [asyncio.ensure_future(self.get(number)) for number in range(1, many + 1)]
        await self.until(lambda: self.engine.asked.count(server._IMAGE_PART) == server._IMAGES_PER_CLIENT)
        await asyncio.sleep(0.1)
        self.assertEqual((await self.get(99))[0], 503)
        self.assertEqual(self.engine.most, server._IMAGES_PER_CLIENT)
        # Other clients have turns of their own, up to the listener's.
        others = [asyncio.ensure_future(self.get(100 * client + number, **{"X-Client": str(client)}))
                  for client in range(1, 5) for number in range(server._IMAGES_PER_CLIENT)]
        await self.until(lambda: self.engine.most == server._IMAGES_AT_ONCE)
        await asyncio.sleep(0.1)
        self.assertEqual(self.engine.most, server._IMAGES_AT_ONCE)
        self.engine.held.set()
        self.assertEqual({status for status, _ in await asyncio.gather(*asked, *others)}, {200})

    async def test_never_for_another_site_s_page(self) -> None:
        for site, status in (("cross-site", 403), ("same-site", 403), ("same-origin", 200), ("none", 200)):
            with self.subTest(site=site):
                self.assertEqual((await self.get(**{"Sec-Fetch-Site": site}))[0], status)


class ImageRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_this_computer_gets_a_plugin_s_image(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(server, "Engine", functools.partial(Engine, plugins=(IMAGING,))))
        self.enterContext(mock.patch.object(server, "_IMAGE_PART", 16))
        local = LocalServer(source=FakeSource(), recordings=folder)
        local.start()
        self.addCleanup(local.stop)
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(f"{local.url}stream", origin=f"http://{LOOPBACK_HOST}:{local.port}") as ws:
                await read_start(self, ws)
                await ws.send_json({"type": "plugin", "id": "probe_imaging", "run": True})
                await ws.send_json({"type": "plugin", "results": ["probe_imaging"]})
                while (results := await next_text(ws))["type"] != "plugin_results" or not results["images"]:
                    continue
                image = results["images"][0]
                base = f"{local.url}plugin-images/1/probe_imaging/{image['number']}"
                async with session.get(f"{base}/image") as response:
                    self.assertEqual(response.status, 200)
                    body = await response.read()
                    self.assertEqual({name: response.headers.get(name) for name in (
                        "Content-Type", "Cache-Control", "X-Content-Type-Options", "Content-Disposition")},
                        {"Content-Type": "image/png", "Cache-Control": "no-store",
                         "X-Content-Type-Options": "nosniff", "Content-Disposition": None})
                self.assertEqual((len(body), body[:8]), (image["bytes"], PNG))
                for path in (f"{base}/ch1", f"{base}/thumbnail", f"{base}/..", f"{base}/Image", f"{base}/image/",
                             f"{local.url}plugin-images/2/probe_imaging/1/image",
                             f"{local.url}plugin-images/1/meteor/1/image",
                             f"{local.url}plugin-images/1/probe_imaging/0/image",
                             f"{local.url}plugin-images/1/probe_imaging/9999/image",
                             f"{local.url}plugin-images/1/..%2Fprobe_imaging/1/image"):
                    with self.subTest(path=path):
                        async with session.get(path) as response:
                            self.assertEqual((response.status, b"probe" in await response.read()), (404, False))


if __name__ == "__main__":
    unittest.main()
