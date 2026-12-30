#!/usr/bin/env python3
"""Watch a plugin's results in a terminal: the table of its entities, such
as ADS-B's aircraft, APRS's stations, the satellites, the ISM sensors,
FT8 and WSPR's stations, LoRa's, NAVTEX's messages or ACARS's aircraft,
or of its images, such as SSTV's, Meteor-M's or the weather fax's, from a
Radiolack already running, before the interface's pane shows them
(docs/design/plugins.md, pull requests 6 and 7, APRS's pull request 3, the satellites' pull
request 4, ISM's pull request 3, Meteor-M's pull request 4, FT8 and WSPR's
pull request 4a, LoRa's, NAVTEX's, the weather fax's and ACARS's).

It connects to that Radiolack's stream on 127.0.0.1, as an interface does,
shows the radio given (the first unless told), follows the plugin's
results and prints its entities each time they come, at most once a
second: one line per entity, its key and its fields, sorted by key, a
list or an object as the number of its items between brackets or braces,
with the plugin's state above them, and the satellite that the radio
follows, if any (the satellites' plugin, pull request 4a). For a plugin
that gives images (SSTV's pull request 4), one line per image kept, its
number, start and fields, the newest first, and above them the image
being received, its mode, line and time left, or the lines received of a
weather fax's chart, whose length nothing tells, printed again as an image
starts and ends; for Meteor-M, the pass being recorded, its length and
lock, and the one being decoded with its progress, printed again as a
pass starts, ends or is decoded (``passing``). It reads only:
it starts, stops and sets nothing, so the plugin runs because an
interface or ``--decode`` started it, and the tool says so while it is
off.

It stops after ``--seconds``, its exit status 0, or on Ctrl-C, 130; 1
when no Radiolack answers, the plugin is unknown or the stream closes. It runs
from a checkout of the repository; the Debian package does not install
it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from collections.abc import Sequence
from typing import Any, TextIO

import aiohttp

HOST = "127.0.0.1"
CONNECT_S = 10.0
CLEAR = "\x1b[H\x1b[2J"         # a terminal's cursor home and clear screen
EXIT_INTERRUPTED = 130


class Failed(Exception):
    """The watch cannot go on, for the reason given."""


def cell(value: Any) -> str:
    """A field's value as a table's cell: a list or an object, such as a
    satellite's downlinks or passes, as the number of its items; a text of
    several lines, NAVTEX's messages, on one."""
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, list):
        return f"[{len(value)}]"
    if isinstance(value, dict):
        return f"{{{len(value)}}}"
    return "" if value is None else " ".join(str(value).splitlines())


def followed(follow: dict[str, Any]) -> str | None:
    """The follow state in words while the radio follows a satellite."""
    if follow.get("number") is None:
        return None
    return (f"following {follow['name']} ({follow['number']}) on {follow['frequency_hz'] / 1e6:.6f} MHz,"
            f" Doppler {follow['doppler_hz']:+g} Hz, offset {follow['offset_hz']:+g} Hz")


def table(entities: list[dict[str, Any]]) -> list[str]:
    """The entities as aligned lines: the key and every field, the columns
    in the order the fields first come, the rows sorted by key."""
    columns: list[str] = []
    for entity in entities:
        for name in entity["fields"]:
            if name not in columns:
                columns.append(name)
    rows = [["key", *columns]]
    for entity in sorted(entities, key=lambda entity: entity["key"]):
        rows.append([entity["key"], *(cell(entity["fields"].get(name)) for name in columns)])
    widths = [max(len(row[index]) for row in rows) for index in range(len(rows[0]))]
    return ["  ".join(text.ljust(width) for text, width in zip(row, widths)).rstrip() for row in rows]


class Watch:
    """One watch of ``options.plugin`` on the Radiolack at ``options.port``."""

    def __init__(self, options: argparse.Namespace, out: TextIO) -> None:
        self.options = options
        self.out = out
        self.name = options.plugin
        self.state = "unknown"
        self.entities: list[dict[str, Any]] = []
        self.images: list[dict[str, Any]] | None = None     # a plugin that gives images: those it keeps
        self.receiving: str | None = None
        self.receiving_key: str | None = None     # the image being received's, printed again as it changes
        self.following: str | None = None
        self.clear = options.clear if options.clear is not None else out.isatty()

    def show(self) -> None:
        if self.images is None:
            lines = [f"{time.strftime('%H:%M:%S')}  {self.name}: {self.state}, {len(self.entities)} entities"]
        else:
            lines = [f"{time.strftime('%H:%M:%S')}  {self.name}: {self.state}, {len(self.images)} images"]
            if self.receiving:
                lines.append(self.receiving)
        if self.following:
            lines.append(self.following)
        if self.entities:
            lines += table(self.entities)
        if self.images:
            lines += table([{"key": str(image["number"]), "fields": {
                "started": time.strftime("%H:%M:%S", time.localtime(image["started_s"])),
                "size": f"{image['width']}x{image['height']}", **image["fields"], "saved": image["saved"]}}
                for image in self.images])
        text = "\n".join(lines) + "\n"
        print((CLEAR if self.clear else "") + text, file=self.out, end="" if self.clear else "\n", flush=True)

    async def run(self) -> None:
        url = f"http://{HOST}:{self.options.port}"
        async with aiohttp.ClientSession() as session:
            try:
                ws = await asyncio.wait_for(session.ws_connect(f"{url}/stream", origin=url), CONNECT_S)
            except (aiohttp.ClientError, OSError, TimeoutError) as problem:
                raise Failed(f"no Radiolack answers on {url}: {problem or type(problem).__name__}") from problem
            async with ws:
                await self.follow(ws)

    async def follow(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        async for message in ws:
            if message.type != aiohttp.WSMsgType.TEXT:
                continue        # spectrum and audio frames
            data = json.loads(message.data)
            kind = data.get("type")
            if kind == "hello":
                await self.start(ws, data)
            elif kind == "plugins":
                entry = next((plugin for plugin in data["plugins"] if plugin["id"] == self.options.plugin), None)
                if entry is not None:
                    self.state = described(entry, data.get("holder") == self.options.plugin)
                    self.show()
            elif kind == "plugin_results" and data.get("id") == self.options.plugin:
                self.entities = data["entities"]        # every entity the plugin keeps
                if "images" in data:
                    self.images = data["images"]        # and every image
                self.show()
            elif kind == "plugin_live" and data.get("id") == self.options.plugin:
                image, fields = data.get("image"), data.get("fields") or {}
                if image is None and "state" in fields:     # Meteor-M's passes
                    self.receiving = passing(fields)
                    key = (fields["state"], fields.get("satellite"), (fields.get("decoding") or {}).get("satellite"))
                else:
                    self.receiving = receiving(image)   # shown with the next table, or now as an image starts or ends
                    key = None if image is None else image.get("key")
                if key != self.receiving_key:
                    self.receiving_key = key
                    self.show()
            elif kind == "follow":
                self.following = followed(data)        # shown with the next table
            elif kind == "error":
                raise Failed(f"Radiolack refused a message: {data.get('message')}")
        raise Failed("the stream closed")

    async def start(self, ws: aiohttp.ClientWebSocketResponse, hello: dict[str, Any]) -> None:
        offered = {plugin["id"]: plugin["name"] for plugin in hello.get("plugins", [])}
        if self.options.plugin not in offered:
            raise Failed(f"this Radiolack offers no plugin {self.options.plugin!r}"
                         f" (it offers: {', '.join(offered) or 'none'})")
        self.name = offered[self.options.plugin]
        if self.options.radio is not None:
            await ws.send_json({"type": "radio", "id": self.options.radio})
        await ws.send_json({"type": "plugin", "results": [self.options.plugin]})


def receiving(image: dict[str, Any] | None) -> str:
    """The image being received, in words."""
    if image is None:
        return "waiting for an image"
    fields = image.get("fields", {})
    if "line" not in fields:        # the weather fax's charts, whose length nothing tells
        return f"receiving {image.get('label')}, {fields.get('lines')} lines"
    text = f"receiving {image.get('label')}, line {fields.get('line')} of {fields.get('lines')}"
    return text + (f", {fields['left_s']:g} s left" if isinstance(fields.get("left_s"), (int, float)) else "")


def passing(fields: dict[str, Any]) -> str:
    """Meteor-M's pass being recorded or read, and the one being decoded,
    in words."""
    state = fields.get("state")
    parts = []
    if state == "recording":
        parts.append(f"recording {fields.get('satellite') or 'a pass'}, {fields.get('recorded_s', 0):g} s, "
                     + ("locked" if fields.get("locked") else "not locked"))
    elif state == "reading":
        parts.append(f"reading the recording, {fields.get('recorded_s', 0):g} s")
    decoding = fields.get("decoding")
    if isinstance(decoding, dict):
        parts.append(f"decoding {decoding.get('satellite') or 'a pass'}, {100 * decoding.get('progress', 0):.0f}%")
    return "; ".join(parts) or "waiting for a pass"


def described(entry: dict[str, Any], holds: bool) -> str:
    """A plugin's state as the plugins state gives it, in words."""
    state = entry["state"]
    if state == "off":
        return "off: start it with --decode or from an interface"
    text = state + (f" ({entry['why']})" if entry.get("why") else "")
    if holds:
        text += ", holding the receiver"
    if entry.get("lost_s"):
        text += f", {entry['lost_s']:g} s of samples lost"
    return text


def port_number(text: str) -> int:
    port = int(text)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("a port is a number from 1 to 65535")
    return port


def positive(kind: type):
    def parse(text: str):
        value = kind(text)
        if not value > 0:
            raise argparse.ArgumentTypeError("must be above 0")
        return value
    return parse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="watch_plugin.py",
        description="Print a plugin's entities, such as ADS-B's aircraft, APRS's stations, the satellites or "
                    "the ISM sensors, "
                    "or its images, such as SSTV's, from a Radiolack already running, each time they come. It reads only: start the plugin with --decode or from an interface.",
        epilog="It connects to 127.0.0.1 only. Exit status: 0 after --seconds, 130 after Ctrl-C, 1 when no "
               "Radiolack answers, the plugin is unknown or the stream closes.")
    parser.add_argument("port", type=port_number,
                        help="the port of that Radiolack on 127.0.0.1 (its address http://127.0.0.1:PORT/)")
    parser.add_argument("plugin", help="the plugin's id, such as adsb, aprs, ism, ais, pagers, satellites or sstv")
    parser.add_argument("--radio", type=positive(int), metavar="ID",
                        help="the radio whose plugin to watch, by its number (default: the first)")
    parser.add_argument("--seconds", type=positive(float), metavar="S", help="stop after S seconds")
    parser.add_argument("--clear", action=argparse.BooleanOptionalAction, default=None,
                        help="clear the terminal before each table (default: when the output is a terminal)")
    return parser


async def run(argv: Sequence[str], out: TextIO = sys.stdout, err: TextIO = sys.stderr) -> int:
    """Watch as ``argv`` asks; the exit status."""
    options = build_parser().parse_args(argv)
    try:
        await asyncio.wait_for(Watch(options, out).run(), options.seconds)
    except TimeoutError:
        return 0        # --seconds ran out
    except Failed as problem:
        print(f"watch_plugin.py: {problem}", file=err)
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    try:
        return asyncio.run(run(sys.argv[1:] if argv is None else argv))
    except KeyboardInterrupt:
        return EXIT_INTERRUPTED


if __name__ == "__main__":
    sys.exit(main())
