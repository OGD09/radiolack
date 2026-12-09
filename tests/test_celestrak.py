"""CelesTrak's orbital elements (celestrak.py), against a stand-in of its GP
service on 127.0.0.1: one request per listed satellite in OMM's JSON, with
Radiolack's user agent, a stop at the first refusal, and once a day at
most. Never the network."""

import asyncio
import json
import socket
import unittest

from aiohttp import web

from radiolack import celestrak
from radiolack.celestrak import INTERVAL_S, due, fetch
from radiolack.tiles import USER_AGENT

from tests.test_elements import ISS_OMM


class StandInGp:
    """CelesTrak's GP service on 127.0.0.1: the elements of the numbers it
    knows, "No GP data found" for the others, and the status each test
    sets; it notes every request."""

    def __init__(self):
        self.known = {25544: ISS_OMM, 27607: {**ISS_OMM, "NORAD_CAT_ID": 27607},
                      101101: {**ISS_OMM, "NORAD_CAT_ID": 101101}}
        self.refuse: dict[int, int] = {}        # a number: the status it gets
        self.body: bytes | None = None          # every answer's body, when set
        self.requests: list[web.Request] = []
        self.port = 0
        self._runner: web.AppRunner | None = None

    async def start(self):
        app = web.Application()
        app.router.add_get("/NORAD/elements/gp.php", self._gp)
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
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/NORAD/elements/gp.php"

    async def _gp(self, request: web.Request) -> web.Response:
        self.requests.append(request)
        number = int(request.query["CATNR"])
        if number in self.refuse:
            return web.Response(status=self.refuse[number], text="GP data has not updated since your last download")
        if self.body is not None:
            return web.Response(body=self.body, content_type="application/json")
        if number not in self.known:
            return web.Response(text="No GP data found")
        return web.Response(text=json.dumps([self.known[number]]), content_type="application/json")


class FetchTest(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.server = StandInGp()
        await self.server.start()
        self.addAsyncCleanup(self.server.stop)

    async def test_the_listed_satellites_alone_in_omm_s_json(self):
        found = await fetch([101101, 25544, 27607, 25544], self.server.url)
        self.assertEqual(([each.number for each in found.elements], found.missing, found.problem),
                         ([25544, 27607, 101101], 0, None))
        self.assertEqual([dict(request.query) for request in self.server.requests],
                         [{"CATNR": str(number), "FORMAT": "json"} for number in (25544, 27607, 101101)])
        self.assertEqual({request.headers["User-Agent"] for request in self.server.requests}, {USER_AGENT})

    async def test_a_satellite_it_does_not_know_is_passed_over(self):
        with self.assertLogs("radiolack", "WARNING") as logs:
            found = await fetch([25544, 90001, 27607], self.server.url)
        self.assertEqual(([each.number for each in found.elements], found.missing, found.problem),
                         ([25544, 27607], 1, None))
        self.assertNotIn("90001", "\n".join(logs.output))       # the log never names them

    async def test_another_satellite_s_elements_are_not_taken(self):
        self.server.known[25544] = {**ISS_OMM, "NORAD_CAT_ID": 27607}
        with self.assertLogs("radiolack", "WARNING"):
            found = await fetch([25544], self.server.url)
        self.assertEqual((found.elements, found.missing), ((), 1))

    async def test_the_first_refusal_stops_the_fetch(self):
        self.server.refuse[27607] = 403
        with self.assertLogs("radiolack", "WARNING") as logs:
            found = await fetch([25544, 27607, 101101], self.server.url)
        self.assertEqual([each.number for each in found.elements], [25544])
        self.assertEqual(found.problem, "CelesTrak answered 403 Forbidden")
        self.assertEqual(len(self.server.requests), 2)      # never asked again, nor for the next
        self.assertNotIn("27607", "\n".join(logs.output))

    async def test_an_answer_too_large_stops_the_fetch(self):
        self.server.body = b"[" + b" " * celestrak.MAX_BODY_BYTES + b"]"
        with self.assertLogs("radiolack", "WARNING"):
            found = await fetch([25544, 27607], self.server.url)
        self.assertEqual((found.elements, found.problem), ((), "CelesTrak's answer is larger than 256 KiB"))
        self.assertEqual(len(self.server.requests), 1)

    async def test_a_server_that_cannot_be_reached(self):
        with socket.socket() as unused:
            unused.bind(("127.0.0.1", 0))
            port = unused.getsockname()[1]
        with self.assertLogs("radiolack", "WARNING"):
            found = await fetch([25544], f"http://127.0.0.1:{port}/gp.php")
        self.assertTrue(found.problem.startswith("CelesTrak cannot be reached"))
        self.assertEqual(found.elements, ())

    async def test_nothing_listed_asks_nothing(self):
        self.assertEqual(await fetch([], self.server.url), celestrak.Fetched((), 0, None))
        self.assertEqual(self.server.requests, [])
        await asyncio.sleep(0)


class DueTest(unittest.TestCase):

    def test_once_a_day_at_most(self):
        self.assertTrue(due(None, 1_800_000_000.0))
        self.assertFalse(due(1_800_000_000.0, 1_800_000_000.0 + INTERVAL_S - 1))
        self.assertTrue(due(1_800_000_000.0, 1_800_000_000.0 + INTERVAL_S))
        self.assertTrue(due(1_800_000_000.0, 1_700_000_000.0))     # the clock went back

    def test_its_address_is_celestrak_s_over_https(self):
        self.assertEqual(celestrak.GP_URL, "https://celestrak.org/NORAD/elements/gp.php")


if __name__ == "__main__":
    unittest.main()
