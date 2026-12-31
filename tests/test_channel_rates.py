"""Every shipped plugin's channels at every sample rate that a receiver may
give, through the plugins' core and each plugin's own decoder: a channel
comes at exactly the rate that its plugin asks for, which the decoders that
place their symbols by the samples' count alone take."""

from __future__ import annotations

import dataclasses
import time
import unittest
from collections.abc import Iterator, Mapping, Sequence

import numpy as np

from radiolack import rtltcp, soapy
from radiolack.plugins import PLUGINS, core
from radiolack.plugins.core import Block, ChannelInput, Plugin, PluginRun, Value, load_plugins
from tests.test_plugins_core import eventually

# The rates that the devices of soapysearch.LISTED_DRIVERS list themselves, which the interface then offers in
# place of COMMON_RATES_HZ (soapy.Capabilities.menu_rates): Airspy HF+'s, Airspy's, SDRplay's and the HackRF's.
LISTED_RATES_HZ = (62_500.0, 96_000.0, 125_000.0, 192_000.0, 250_000.0, 256_000.0, 384_000.0, 456_000.0, 500_000.0,
                   768_000.0, 912_000.0, 1e6, 2e6, 2.5e6, 3e6, 4e6, 5e6, 6e6, 7e6, 8e6)
OFFERED_RATES_HZ = sorted({*rtltcp.MENU_RATES_HZ, *soapy.COMMON_RATES_HZ, *LISTED_RATES_HZ})
PLAN = ((14_074_000, "FT8"), (433_775_000, "LoRa APRS"), (868_100_000, "LoRaWAN"), (869_525_000, "Meshtastic"),
        (518_000, "NAVTEX"), (131_725_000, "ACARS"), (136_975_000, "VDL Mode 2"))
SAMPLES = 32_768                # more than any channel's filter remembers


@dataclasses.dataclass(frozen=True)
class Taken:
    """A way that a plugin takes a channel: its settings, the band plan's
    frequencies given to it, and the channel."""

    plugin: Plugin
    settings: Mapping[str, Value]
    plan: Sequence[tuple[int, str]]
    channel: ChannelInput


def settings_of(plugin: Plugin) -> Iterator[dict[str, Value]]:
    """A plugin's defaults, with a frequency where one is to be typed or
    comes from the band plan, then each other choice and box in turn."""
    base = {setting.key: 433_920_000 if setting.kind == "number" and setting.low <= 433_920_000 <= setting.high
            else setting.default for setting in plugin.settings}
    yield base
    for setting in plugin.settings:
        for value in (*(value for value, _ in setting.options), *((True, False) if setting.kind == "bool" else ())):
            if value != base[setting.key]:
                yield {**base, setting.key: value}


def channels_taken() -> list[Taken]:
    """Each input, rate and width of the channels that the shipped plugins
    take, whatever their settings, once each."""
    found: dict[tuple[str, str, float, float], Taken] = {}
    for plugin in load_plugins(PLUGINS).values():
        for settings in settings_of(plugin):
            taken = plugin.input_for(settings)
            ways: list[tuple[Sequence[tuple[int, str]], ChannelInput | None]] = []
            if taken == "channel":
                assert plugin.channel is not None
                ways = [((), plugin.channel(settings))]
            elif taken == "vfo":
                assert plugin.vfo_channel is not None
                ways = [((), plugin.vfo_channel(settings))]
            elif taken == "channels":
                ways = [((entry,), channel) for entry in PLAN for channel in plugin.channels_for(settings, (entry,))]
            for plan, channel in ways:
                if channel is not None:
                    found.setdefault((plugin.id, taken, channel.rate_hz, channel.width_hz),
                                     Taken(plugin, settings, plan, channel))
    return list(found.values())


class Kept:
    """A decoder that a plugin made, whose blocks are kept, not decoded."""

    def __init__(self, decoder: object, blocks: list[Block]) -> None:
        self._decoder, self._blocks = decoder, blocks

    def process(self, block: Block) -> None:
        self._blocks.append(block)

    def cancel(self) -> None:
        getattr(self._decoder, "cancel", lambda: None)()


class ChannelRatesTest(unittest.TestCase):
    def test_every_plugin_that_takes_a_channel_is_checked(self) -> None:
        plugins = load_plugins(PLUGINS).values()
        self.assertEqual({(taken.plugin.id, taken.plugin.input_for(taken.settings)) for taken in channels_taken()},
                         {(plugin.id, each) for plugin in plugins for each in plugin.inputs
                          if each in ("channel", "channels", "vfo")})

    def test_a_channel_comes_at_the_rate_asked_at_every_rate_offered(self) -> None:
        # FT8 waited at 5, 7 and 8 MS/s, and Pagers at 2.5, 5 and 7: their channels came a hundredth off.
        for taken in channels_taken():
            channel, vfo_hz = taken.channel, 145_000_000.0
            centre_hz = vfo_hz if taken.plugin.input_for(taken.settings) == "vfo" else channel.frequency_hz
            for rate_hz in OFFERED_RATES_HZ:
                if rate_hz < channel.rate_hz:
                    continue        # the receiver gives less than the channel needs
                with self.subTest(plugin=taken.plugin.id, channel_rate_hz=channel.rate_hz, rate_hz=rate_hz):
                    [block] = self.decoded(taken, rate_hz, centre_hz, vfo_hz)
                    self.assertEqual(block.rate_hz, channel.rate_hz)
                    up, down = core.channel_ratio(rate_hz, channel.rate_hz)
                    self.assertEqual(len(block.samples), SAMPLES // down * up)

    def decoded(self, taken: Taken, rate_hz: float, centre_hz: float, vfo_hz: float) -> list[Block]:
        """What the decoder that the plugin makes for it is given of a
        block of the receiver's samples at ``rate_hz``."""
        blocks: list[Block] = []
        plugin = dataclasses.replace(taken.plugin, make=lambda rate_hz, settings: Kept(
            taken.plugin.make(rate_hz, settings), blocks))
        run = PluginRun(plugin, taken.settings, lambda: None, plan=lambda: taken.plan)
        try:
            run.feed(np.zeros(SAMPLES, np.complex64), rate_hz, centre_hz, time.time(), vfo_hz=vfo_hz)
            eventually(lambda: blocks or run.state != "running")
            self.assertEqual((run.state, run.why), ("running", None))
        finally:
            run.stop()
            self.assertTrue(run.join(5.0))
        return blocks

    def test_a_channel_comes_at_the_rate_asked_at_every_rate_that_its_plugin_reserves(self) -> None:
        reserved = set()
        for taken in channels_taken():
            if not taken.plugin.reserves:
                continue
            # FT8 reserves its receiver for WSPR's band hopping alone, ACARS on the band of one link.
            settings = {**taken.settings, **({"hopping": True} if "hopping" in taken.settings else {}),
                        **({"band": "136"} if taken.channel.label == "VDL Mode 2" else {})}
            reservation = taken.plugin.reservation(settings, taken.plan)
            for rate_hz in reservation.rates_hz:
                with self.subTest(plugin=taken.plugin.id, channel_rate_hz=taken.channel.rate_hz, rate_hz=rate_hz):
                    self.assertEqual(core.channel_rate(rate_hz, taken.channel.rate_hz), taken.channel.rate_hz)
            reserved.add(taken.plugin.id)
        self.assertEqual(reserved, {"ism", "ais", "pagers", "meteor", "ft8", "lora", "navtex", "fax", "acars"})

    def test_a_channel_s_rate_stays_near_at_a_rate_without_an_exact_ratio(self) -> None:
        # As an I/Q recording of another program may have.
        for rate_hz in (999_983.0, 2_345_678.0):
            for channel_rate_hz in (12_000.0, 38_400.0, 144_000.0):
                with self.subTest(rate_hz=rate_hz, channel_rate_hz=channel_rate_hz):
                    self.assertAlmostEqual(core.channel_rate(rate_hz, channel_rate_hz) / channel_rate_hz, 1.0,
                                           delta=0.005)
        with self.assertRaises(ValueError):
            core.channel_rate(24_000.0, 38_400.0)


if __name__ == "__main__":
    unittest.main()
