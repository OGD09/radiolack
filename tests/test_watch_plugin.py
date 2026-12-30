"""Tests for tools/watch_plugin.py: its table, then whole runs against a
Radiolack whose ADS-B decodes the fake rtl_tcp's sky, whose APRS its
packets on 2 m, whose satellites' plugin follows the fictitious
satellite, whose SSTV receives its test pictures, whose ISM sensors'
plugin its fictitious probes, whose AIS its fictitious stations, whose
FT8 and WSPR its fictitious FT8 stations, and whose Meteor-M records the fictitious weather satellite's pass, over
real sockets on ephemeral ports."""

import importlib.util
import io
import json
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path

import aiohttp

from radiolack.rtltcp import RtlTcpSource
from radiolack.server import LocalServer
from tests import (acars_modulator, ais_modulator, fax_modulator, flex_modulator, ft8_modulator, ism_modulator,
                   lora_modulator, lrpt_modulator, navtex_modulator, pocsag_modulator, satellite_sky, sstv_modulator)
from tests.fake_rtl_tcp import (ADSB_HZ, AIS_HZ, APRS_HZ, FAX_HZ, FLIGHTS, ISM_HZ, LORA_HZ, METEOR_HZ, PAGERS_HZ,
                                SSTV_HZ, aprs_beacons)
from tests.fakes import LOOPBACK, FakeRtlTcp, Turns
from tests.mode_s_modulator import Traffic
from tests.test_satellites_plugin import needs_sgp4

TOOL_PATH = Path(__file__).resolve().parents[1] / "tools" / "watch_plugin.py"


def load_tool():
    spec = importlib.util.spec_from_file_location("watch_plugin", TOOL_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool = load_tool()


class TableTest(unittest.TestCase):
    def test_columns_in_the_order_fields_come_and_rows_by_key(self):
        lines = tool.table([{"key": "b", "fields": {"callsign": "TWO", "altitude_ft": 1000}},
                            {"key": "a", "fields": {"callsign": "ONE", "speed_kt": 250.5}}])
        self.assertEqual(lines, ["key  callsign  altitude_ft  speed_kt",
                                 "a    ONE                    250.5",
                                 "b    TWO       1000"])

    def test_lists_and_objects_as_their_number_of_items(self):
        lines = tool.table([{"key": "1", "fields": {"downlinks": [{}, {}], "pass": {"rise_s": 1.0}, "up": True}}])
        self.assertEqual(lines, ["key  downlinks  pass  up", "1    [2]        {1}   True"])

    def test_the_satellite_followed_in_words(self):
        self.assertIsNone(tool.followed({"type": "follow", "number": None, "ended": "set"}))
        self.assertEqual(tool.followed({"type": "follow", "number": 900000001, "name": "Test satellite",
                                        "frequency_hz": 145_880_000, "mode": "NFM", "doppler_hz": -2150,
                                        "offset_hz": 0, "set_s": 0.0, "ended": None}),
                         "following Test satellite (900000001) on 145.880000 MHz, Doppler -2150 Hz, offset +0 Hz")

    def test_the_image_being_received_in_words(self):
        self.assertEqual(tool.receiving(None), "waiting for an image")
        self.assertEqual(tool.receiving({"label": "PD 120", "fields": {"line": 12, "lines": 248, "left_s": 112.4}}),
                         "receiving PD 120, line 12 of 248, 112.4 s left")

    def test_meteor_m_s_passes_in_words(self):
        self.assertEqual(tool.passing({"state": "recording", "satellite": "Meteor-M N2-4", "recorded_s": 42.5,
                                       "locked": True}), "recording Meteor-M N2-4, 42.5 s, locked")
        self.assertEqual(tool.passing({"state": "decoding", "decoding": {"satellite": None, "progress": 0.375}}),
                         "decoding a pass, 38%")
        self.assertEqual(tool.passing({"state": "reading", "recorded_s": 3}), "reading the recording, 3 s")
        self.assertEqual(tool.passing({"state": "decoding"}), "waiting for a pass")

    def test_states_in_words(self):
        self.assertEqual(tool.described({"state": "off", "why": None, "lost_s": 0.0}, False),
                         "off: start it with --decode or from an interface")
        self.assertEqual(tool.described({"state": "running", "why": None, "lost_s": 1.5}, True),
                         "running, holding the receiver, 1.5 s of samples lost")


class RunTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004, sky=(ADSB_HZ, Traffic(FLIGHTS)))
        await self.fake.__aenter__()
        self.addAsyncCleanup(self.fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, self.fake.port, centre_hz=ADSB_HZ, sample_rate_hz=2_400_000,
                              settle_s=0.1)
        self.server = LocalServer(source=source)
        self.server.start()
        self.addCleanup(self.server.stop)

    async def run_tool(self, *arguments: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = await tool.run([str(self.server.port), *arguments], out, err)
        return code, out.getvalue(), err.getvalue()

    async def test_prints_the_aircraft_while_an_interface_runs_the_plugin(self):
        origin = f"http://{LOOPBACK}:{self.server.port}"
        async with aiohttp.ClientSession() as session, \
                session.ws_connect(f"{origin}/stream", origin=origin) as operator:
            await operator.send_json({"type": "plugin", "id": "adsb", "run": True})
            code, out, err = await self.run_tool("adsb", "--seconds", "12", "--no-clear")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("ADS-B: running", out)
        for flight in FLIGHTS:
            self.assertRegex(out, rf"{flight.address:06x} +{flight.address:06X} .*{flight.callsign}")

    async def test_says_the_plugin_is_off(self):
        code, out, err = await self.run_tool("adsb", "--seconds", "1", "--no-clear")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("ADS-B: off: start it with --decode or from an interface, 0 entities", out)

    async def test_an_unknown_plugin(self):
        code, out, err = await self.run_tool("nothing", "--seconds", "5")
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "watch_plugin.py: this Radiolack offers no plugin 'nothing' "
                              "(it offers: adsb, aprs, satellites, sstv, ism, ais, pagers, meteor, ft8, lora, navtex, fax, acars)\n")


class AprsTest(unittest.IsolatedAsyncioTestCase):
    async def test_prints_the_stations_heard(self):
        fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004, sky=(APRS_HZ, aprs_beacons()))
        await fake.__aenter__()
        self.addAsyncCleanup(fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, fake.port, centre_hz=145_000_000, sample_rate_hz=2_400_000, settle_s=0.1)
        server = LocalServer(source=source)
        server.start()
        self.addCleanup(server.stop)
        origin = f"http://{LOOPBACK}:{server.port}"
        async with aiohttp.ClientSession() as session, \
                session.ws_connect(f"{origin}/stream", origin=origin) as operator:
            # On its channel, at the band plan's frequency: 144.800 MHz in Europe's.
            await operator.send_json({"type": "plugin", "id": "aprs", "run": True})
            out, err = io.StringIO(), io.StringIO()
            code = await tool.run([str(server.port), "aprs", "--seconds", "12", "--no-clear"], out, err)
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("APRS: running", out.getvalue())
        for callsign in ("QX0MOB-9", "QX0HOM", "QX0WX"):
            self.assertRegex(out.getvalue(), rf"(?m)^{callsign} +{callsign} ")


class IsmTest(unittest.IsolatedAsyncioTestCase):
    async def test_prints_the_sensors_heard(self):
        fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004, sky=(ISM_HZ, ism_modulator.Probes()))
        await fake.__aenter__()
        self.addAsyncCleanup(fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, fake.port, centre_hz=434_000_000, sample_rate_hz=2_048_000, settle_s=0.1)
        server = LocalServer(source=source)
        server.start()
        self.addCleanup(server.stop)
        origin = f"http://{LOOPBACK}:{server.port}"
        async with aiohttp.ClientSession() as session, \
                session.ws_connect(f"{origin}/stream", origin=origin) as operator:
            # On its channel, at the band plan's frequency: 433.920 MHz in Europe's.
            await operator.send_json({"type": "plugin", "id": "ism", "run": True})
            out, err = io.StringIO(), io.StringIO()
            code = await tool.run([str(server.port), "ism", "--seconds", "8", "--no-clear"], out, err)
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("ISM sensors: running", out.getvalue())
        for sent in ism_modulator.Probes().sent:
            if sent.protocol == "Nexus":
                self.assertRegex(out.getvalue(), rf"(?m)^Nexus-TH {sent.id} ch {sent.values['channel']} ")


class AisTest(unittest.IsolatedAsyncioTestCase):
    async def test_prints_the_stations_heard(self):
        fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004, sky=(AIS_HZ, ais_modulator.Fleet()))
        await fake.__aenter__()
        self.addAsyncCleanup(fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, fake.port, centre_hz=162_300_000, sample_rate_hz=1_024_000, settle_s=0.1)
        server = LocalServer(source=source)
        server.start()
        self.addCleanup(server.stop)
        origin = f"http://{LOOPBACK}:{server.port}"
        async with aiohttp.ClientSession() as session, \
                session.ws_connect(f"{origin}/stream", origin=origin) as operator:
            # On its channel, at the band plan's frequency: 162.000 MHz.
            await operator.send_json({"type": "plugin", "id": "ais", "run": True})
            out, err = io.StringIO(), io.StringIO()
            code = await tool.run([str(server.port), "ais", "--seconds", "8", "--no-clear"], out, err)
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("AIS: running", out.getvalue())
        self.assertRegex(out.getvalue(), r"(?m)^200000101 +200000101 ")


class Ft8Test(unittest.IsolatedAsyncioTestCase):
    async def test_prints_the_stations_heard(self):
        fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, paced=True,
                          sky=(ft8_modulator.BAND_FT8_DIAL_HZ, ft8_modulator.Band()))
        await fake.__aenter__()
        self.addAsyncCleanup(fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, fake.port, centre_hz=50_200_000, sample_rate_hz=1_024_000, settle_s=0.1)
        server = LocalServer(source=source)
        server.start()
        self.addCleanup(server.stop)
        origin = f"http://{LOOPBACK}:{server.port}"
        async with aiohttp.ClientSession() as session, \
                session.ws_connect(f"{origin}/stream", origin=origin) as operator:
            # On the VFO, taken as FT8's dial: the next slot of UTC whole, at most 28 s away, then its decoding.
            await operator.send_json({"type": "demod", "frequency_hz": ft8_modulator.BAND_FT8_DIAL_HZ, "mode": "USB"})
            await operator.send_json({"type": "plugin", "id": "ft8", "run": True, "settings": {"listen": "vfo"}})
            out, err = io.StringIO(), io.StringIO()
            code = await tool.run([str(server.port), "ft8", "--seconds", "34", "--no-clear"], out, err)
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("FT8, FT4 and WSPR: running", out.getvalue())
        self.assertRegex(out.getvalue(), r"(?m)^Q3SEA +Q3SEA +FT8 +-?\d+ +CQ Q3SEA JD84 +\d+ +point +6 m +band-6m +JD84 ")


class LoraTest(unittest.IsolatedAsyncioTestCase):
    async def test_prints_the_stations_heard(self):
        fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004, sky=(LORA_HZ, lora_modulator.Band()))
        await fake.__aenter__()
        self.addAsyncCleanup(fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, fake.port, centre_hz=434_000_000, sample_rate_hz=1_024_000, settle_s=0.1)
        server = LocalServer(source=source)
        server.start()
        self.addCleanup(server.stop)
        origin = f"http://{LOOPBACK}:{server.port}"
        async with aiohttp.ClientSession() as session, \
                session.ws_connect(f"{origin}/stream", origin=origin) as operator:
            # On the free channel, no band plan naming LoRa's frequencies yet.
            await operator.send_json({"type": "plugin", "id": "lora", "run": True,
                                      "settings": {"free_hz": LORA_HZ, "free_spreading": "9"}})
            out, err = io.StringIO(), io.StringIO()
            code = await tool.run([str(server.port), "lora", "--seconds", "12", "--no-clear"], out, err)
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("LoRa: running", out.getvalue())
        self.assertRegex(out.getvalue(), r"(?m)^Q3LMN-10 +Q3LMN-10 .*lora_aprs +433775000 +9 +125 kHz +4/5 ")


class NavtexTest(unittest.IsolatedAsyncioTestCase):
    async def test_prints_the_messages_received(self):
        fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004,
                          sky=(navtex_modulator.NAVTEX_HZ, navtex_modulator.Broadcasts()))
        await fake.__aenter__()
        self.addAsyncCleanup(fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, fake.port, centre_hz=145_000_000, sample_rate_hz=1_024_000, settle_s=0.1)
        source.configure({"hf_input": "q", "centre_hz": 612_000})
        server = LocalServer(source=source)
        server.start()
        self.addCleanup(server.stop)
        origin = f"http://{LOOPBACK}:{server.port}"
        async with aiohttp.ClientSession() as session, \
                session.ws_connect(f"{origin}/stream", origin=origin) as operator:
            await operator.send_json({"type": "plugin", "id": "navtex", "run": True})
            out, err = io.StringIO(), io.StringIO()
            code = await tool.run([str(server.port), "navtex", "--seconds", "20", "--no-clear"], out, err)
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("NAVTEX: running", out.getvalue())
        # One line per message, its text's lines included.
        self.assertRegex(out.getvalue(), r"(?m)^490 TB03 +.*TB03 .*TEST GALE SEA ROUGH\.")


class AcarsTest(unittest.IsolatedAsyncioTestCase):
    async def test_prints_the_aircraft_heard(self):
        fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004,
                          sky=(acars_modulator.ACARS_HZ, acars_modulator.Traffic()))
        await fake.__aenter__()
        self.addAsyncCleanup(fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, fake.port, centre_hz=131_875_000, sample_rate_hz=1_024_000, settle_s=0.1)
        server = LocalServer(source=source)
        server.start()
        self.addCleanup(server.stop)
        origin = f"http://{LOOPBACK}:{server.port}"
        async with aiohttp.ClientSession() as session, \
                session.ws_connect(f"{origin}/stream", origin=origin) as operator:
            await operator.send_json({"type": "plugin", "id": "acars", "run": True})
            out, err = io.StringIO(), io.StringIO()
            code = await tool.run([str(server.port), "acars", "--seconds", "8", "--no-clear"], out, err)
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("ACARS: running", out.getvalue())
        self.assertRegex(out.getvalue(), r"(?m)^QQ-ABC +.*XX0456")


class FaxTest(unittest.IsolatedAsyncioTestCase):
    async def test_prints_the_charts_received(self):
        fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004, sky=(FAX_HZ, fax_modulator.Charts()))
        await fake.__aenter__()
        self.addAsyncCleanup(fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, fake.port, centre_hz=145_000_000, sample_rate_hz=1_024_000, settle_s=0.1)
        source.configure({"hf_input": "q", "centre_hz": 7_974_000})
        server = LocalServer(source=source)
        server.start()
        self.addCleanup(server.stop)
        origin = f"http://{LOOPBACK}:{server.port}"
        async with aiohttp.ClientSession() as session, \
                session.ws_connect(f"{origin}/stream", origin=origin) as operator:
            await operator.send_json({"type": "plugin", "id": "fax", "run": True,
                                      "settings": {"station": f"hamburg:{FAX_HZ}"}})
            out, err = io.StringIO(), io.StringIO()
            code = await tool.run([str(server.port), "fax", "--seconds", "40", "--no-clear"], out, err)
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("Weather fax: running", out.getvalue())
        self.assertRegex(out.getvalue(), r"receiving Hamburg, \d+ lines")
        self.assertRegex(out.getvalue(), r"(?m)^1 +\d\d:\d\d:\d\d +1810x(59|60) +Hamburg ")


class PagersTest(unittest.IsolatedAsyncioTestCase):
    async def test_prints_the_addresses_paged(self):
        fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004,
                          sky=(PAGERS_HZ, Turns(pocsag_modulator.Pagers(), flex_modulator.Pagers())))
        await fake.__aenter__()
        self.addAsyncCleanup(fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, fake.port, centre_hz=440_100_000, sample_rate_hz=1_024_000, settle_s=0.1)
        server = LocalServer(source=source)
        server.start()
        self.addCleanup(server.stop)
        origin = f"http://{LOOPBACK}:{server.port}"
        async with aiohttp.ClientSession() as session, \
                session.ws_connect(f"{origin}/stream", origin=origin) as operator:
            # On its channel at the Frequency that Europe's band plan gives, the fake's 439.9875 MHz.
            await operator.send_json({"type": "plugin", "id": "pagers", "run": True, "settings": {"listen": "channel"}})
            out, err = io.StringIO(), io.StringIO()
            code = await tool.run([str(server.port), "pagers", "--seconds", "10", "--no-clear"], out, err)
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("Pagers: running", out.getvalue())
        self.assertRegex(out.getvalue(), r"(?m)^1000003 +1000003 +POCSAG 1200 +3 +alphanumeric +"
                                         r"TEST PAGE AT 1200 BAUDS +\d+ +1000003 *$")


class SstvTest(unittest.IsolatedAsyncioTestCase):
    async def test_prints_the_images_received(self):
        fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004,
                          sky=(SSTV_HZ, sstv_modulator.Pictures("Robot B&W 8", gap_s=2.0)))
        await fake.__aenter__()
        self.addAsyncCleanup(fake.__aexit__, None, None, None)
        # A rate at which the fake keeps pace with the wall clock, so that the decoder hears the first image whole.
        source = RtlTcpSource(LOOPBACK, fake.port, centre_hz=145_500_000, sample_rate_hz=1_024_000, settle_s=0.1)
        server = LocalServer(source=source)
        server.start()
        self.addCleanup(server.stop)
        origin = f"http://{LOOPBACK}:{server.port}"
        async with aiohttp.ClientSession() as session, \
                session.ws_connect(f"{origin}/stream", origin=origin) as operator:
            await operator.send_json({"type": "demod", "frequency_hz": SSTV_HZ, "mode": "NFM"})
            await operator.send_json({"type": "plugin", "id": "sstv", "run": True})
            out, err = io.StringIO(), io.StringIO()
            code = await tool.run([str(server.port), "sstv", "--seconds", "18", "--no-clear"], out, err)
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("SSTV: running", out.getvalue())
        self.assertRegex(out.getvalue(), r"receiving Robot B&W 8, line \d+ of 120")
        self.assertRegex(out.getvalue(), r"(?m)^key +started +size +mode .*saved$")
        self.assertRegex(out.getvalue(), r"(?m)^1 +\d\d:\d\d:\d\d +160x120 +Robot B&W 8 ")


@needs_sgp4
class MeteorTest(unittest.IsolatedAsyncioTestCase):
    async def test_prints_the_pass_recorded(self):
        elements = satellite_sky.overhead(time.time() + 120)
        fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004,
                          sky=(METEOR_HZ, lrpt_modulator.Broadcast(seconds=4)))
        await fake.__aenter__()
        self.addAsyncCleanup(fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, fake.port, centre_hz=137_500_000, sample_rate_hz=1_024_000, settle_s=0.1)
        server = LocalServer(source=source)
        server.start()
        self.addCleanup(server.stop)
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "elements.json"
        path.write_bytes(satellite_sky.omm(elements))
        origin = f"http://{LOOPBACK}:{server.port}"
        async with aiohttp.ClientSession() as session, \
                session.ws_connect(f"{origin}/stream", origin=origin) as operator:
            await operator.send_json({"type": "satellite", "action": "add", **satellite_sky.weather_entry()})
            await operator.send_json({"type": "satellite_elements", "path": str(path)})
            latitude, longitude = satellite_sky.POSITION
            await operator.send_json({"type": "antenna_position", "latitude": latitude, "longitude": longitude})
            await operator.send_json({"type": "plugin", "id": "meteor", "run": True})
            out, err = io.StringIO(), io.StringIO()
            code = await tool.run([str(server.port), "meteor", "--seconds", "8", "--no-clear"], out, err)
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("Meteor-M: running, 0 images", out.getvalue())
        self.assertRegex(out.getvalue(), rf"recording {satellite_sky.WEATHER_NAME}, [\d.]+ s, locked")


@needs_sgp4
class SatellitesTest(unittest.IsolatedAsyncioTestCase):
    async def test_prints_the_satellites_and_the_one_followed(self):
        elements = satellite_sky.overhead(time.time() + 60)
        fake = FakeRtlTcp(carriers={}, chunk_bytes=16_384, interval_s=0.004,
                          sky=(satellite_sky.DOWNLINK_HZ, satellite_sky.Downlink(elements)))
        await fake.__aenter__()
        self.addAsyncCleanup(fake.__aexit__, None, None, None)
        source = RtlTcpSource(LOOPBACK, fake.port, centre_hz=145_500_000, sample_rate_hz=1_024_000, settle_s=0.1)
        server = LocalServer(source=source)
        server.start()
        self.addCleanup(server.stop)
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "elements.json"
        path.write_bytes(satellite_sky.omm(elements))
        origin = f"http://{LOOPBACK}:{server.port}"
        key = str(satellite_sky.NUMBER)
        async with aiohttp.ClientSession() as session, \
                session.ws_connect(f"{origin}/stream", origin=origin) as operator:
            await operator.send_json({"type": "satellite", "action": "add", **satellite_sky.satellite_entry()})
            await operator.send_json({"type": "satellite_elements", "path": str(path)})
            latitude, longitude = satellite_sky.POSITION
            await operator.send_json({"type": "antenna_position", "latitude": latitude, "longitude": longitude})
            await operator.send_json({"type": "plugin", "id": "satellites", "run": True})
            await operator.send_json({"type": "plugin", "results": ["satellites"]})
            async for message in operator:      # Follow once the plugin shows the satellite
                data = json.loads(message.data) if message.type == aiohttp.WSMsgType.TEXT else {}
                self.assertNotEqual(data.get("type"), "error", data)
                if data.get("type") == "plugin_results" and any(entity["key"] == key for entity in data["entities"]):
                    break
            await operator.send_json({"type": "follow", "number": satellite_sky.NUMBER})
            out, err = io.StringIO(), io.StringIO()
            code = await tool.run([str(server.port), "satellites", "--seconds", "4", "--no-clear"], out, err)
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("Satellites: running, 1 entities", out.getvalue())
        self.assertRegex(out.getvalue(), rf"(?m)^{key} +{satellite_sky.NAME} +True ")
        self.assertRegex(out.getvalue(), r"following Test satellite \(900000001\) on 145\.880000 MHz, Doppler [-+]\d+ Hz")


class NoRadiolackTest(unittest.IsolatedAsyncioTestCase):
    async def test_nobody_answers(self):
        with socket.socket() as probe:
            probe.bind((LOOPBACK, 0))
            port = probe.getsockname()[1]       # bound, never listening
            out, err = io.StringIO(), io.StringIO()
            code = await tool.run([str(port), "adsb", "--seconds", "5"], out, err)
        self.assertEqual(code, 1)
        self.assertRegex(err.getvalue(), rf"^watch_plugin.py: no Radiolack answers on http://{LOOPBACK}:{port}: ")


if __name__ == "__main__":
    unittest.main()
