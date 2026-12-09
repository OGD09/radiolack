"""The satellites' orbital elements from CelesTrak (docs/design/plugins.md,
Network options, and Satellites, the third plugin, What it is): an option
of this computer's interfaces, off by default, that fetches the elements of
the listed satellites alone, at most once a day (``due``), with
Radiolack's name and version as its user agent.

``fetch`` asks CelesTrak's GP service for each satellite by its catalogue
number, in OMM's JSON, which writes the numbers that two-line elements
cannot. It follows CelesTrak's usage rules, read on 2026-12-09 in its
documentation of the GP data formats: one download per update at most (its
data changes every two hours; once a day is far fewer), and a client stops
at the first answer other than 200 and leaves it to a person, as repeating
a refused request may put the address in CelesTrak's firewall. A
satellite that CelesTrak does not know (its "No GP data found", or no
valid elements) is passed over, and said.

What it fetched, and why it stopped, go to the engine (satellites.py,
elements.py); the log names neither the satellites nor their numbers, as
a problem report gives the log's latest messages and says only whether
the option is on.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
from collections.abc import Iterable

import aiohttp

from .elements import Elements, parse
from .tiles import USER_AGENT

log = logging.getLogger(__name__)

GP_URL = "https://celestrak.org/NORAD/elements/gp.php"
INTERVAL_S = 86_400.0           # at most once a day
TIMEOUT_S = 30.0
MAX_BODY_BYTES = 256 * 1024     # one satellite's OMM is under 1 KiB


@dataclasses.dataclass(frozen=True)
class Fetched:
    """What a fetch brought: the elements found, how many satellites
    CelesTrak gave none for, and why it stopped before the end, if it
    did."""

    elements: tuple[Elements, ...]
    missing: int
    problem: str | None


def due(last_s: float | None, now_s: float) -> bool:
    """Whether a fetch may run at ``now_s``, the latest having run at
    ``last_s`` (POSIX time), or never: once a day at most, and again at once
    after the clock went back."""
    return last_s is None or now_s - last_s >= INTERVAL_S or now_s < last_s


async def fetch(numbers: Iterable[int], url: str = GP_URL) -> Fetched:
    """The elements of the satellites ``numbers``, in order, from CelesTrak's
    GP service at ``url``."""
    found: list[Elements] = []
    missing = 0
    problem = None
    async with aiohttp.ClientSession(headers={"User-Agent": USER_AGENT},
                                     timeout=aiohttp.ClientTimeout(total=TIMEOUT_S)) as session:
        for number in sorted(set(numbers)):
            try:
                async with session.get(url, params={"CATNR": str(number), "FORMAT": "json"}) as response:
                    if response.status != 200:
                        problem = f"CelesTrak answered {response.status} {response.reason or ''}".rstrip()
                        break
                    body = await _limited_body(response)
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as error:
                problem = f"CelesTrak cannot be reached: {getattr(error, 'strerror', None) or type(error).__name__}"
                break
            except ValueError as error:
                problem = str(error)
                break
            try:
                elements = [each for each in parse(body).elements if each.number == number]
            except ValueError:
                elements = []
            if elements:
                found.extend(elements)
            else:
                missing += 1
    if problem is not None:
        log.warning("orbital elements: %s; the fetch stopped there", problem)
    if missing:
        log.warning("orbital elements: CelesTrak gave none for %d of the listed satellites", missing)
    return Fetched(tuple(found), missing, problem)


async def _limited_body(response: aiohttp.ClientResponse) -> bytes:
    too_large = ValueError(f"CelesTrak's answer is larger than {MAX_BODY_BYTES // 1024} KiB")
    if response.content_length is not None and response.content_length > MAX_BODY_BYTES:
        raise too_large
    chunks = []
    size = 0
    async for chunk in response.content.iter_chunked(64 * 1024):
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise too_large
        chunks.append(chunk)
    return b"".join(chunks)
