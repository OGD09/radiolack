"""Tests of the fake rtl_tcp server's paced samples (tests/fakes.py), whose
sky keeps to the computer's clock."""

import asyncio
import contextlib
import time
import unittest

import numpy as np

from tests.fakes import LOOPBACK, FakeRtlTcp

SKY_HZ = 100_000_000        # the frequency that the fake starts on


class ClockedSky:
    """A silent sky that notes how far each span's start lies from the
    clock, and holds the fake up ``stall_s`` once, when asked."""

    def __init__(self) -> None:
        self.offsets_s: list[float] = []
        self.stall_s = 0.0

    def samples(self, start_s, rate_hz, count, noise_rms, offset_hz=0.0):
        self.offsets_s.append(time.monotonic() - start_s)
        stall_s, self.stall_s = self.stall_s, 0.0
        time.sleep(stall_s)
        return np.zeros(count, np.complex64)


class PacedTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.sky = ClockedSky()
        self.fake = FakeRtlTcp(carriers={}, chunk_bytes=40_960, paced=True, sky=(SKY_HZ, self.sky))
        await self.fake.__aenter__()
        self.addAsyncCleanup(self.fake.__aexit__, None, None, None)

    async def read_for(self, seconds: float) -> None:
        """Connect, read what the fake sends for ``seconds``, and leave."""
        reader, writer = await asyncio.open_connection(LOOPBACK, self.fake.port)
        with contextlib.suppress(asyncio.TimeoutError):
            async with asyncio.timeout(seconds):
                while await reader.read(65_536):
                    pass
        writer.close()
        await writer.wait_closed()

    async def test_the_sky_keeps_to_the_clock_after_a_reconnection(self):
        await self.read_for(0.2)
        before = self.sky.offsets_s[-1]
        await asyncio.sleep(1.5)        # without a client
        first = len(self.sky.offsets_s)
        await self.read_for(0.2)
        self.assertGreater(len(self.sky.offsets_s), first)
        self.assertAlmostEqual(self.sky.offsets_s[first], before, delta=0.5)

    async def test_the_sky_keeps_to_the_clock_after_falling_behind(self):
        # Held up 2.5 s, the stream skips all but the last second, which it then sends at once.
        self.sky.stall_s = 2.5
        await self.read_for(4.0)
        self.assertAlmostEqual(self.sky.offsets_s[-1], 0.0, delta=0.5)


if __name__ == "__main__":
    unittest.main()
