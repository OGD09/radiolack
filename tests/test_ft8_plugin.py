"""FT8 and WSPR's plugin (docs/design/plugins.md, FT8 and WSPR, pull
request 4a): its channels from the band plan's names, a channel's audio
against the clock, the slots decoded into messages and stations, the
clock's offset, Listen on the VFO, its decoding thread, and the plugin's
run through the core's channels, on the test modulator's fictitious
stations (tests/ft8_modulator.py), on a clock of the tests' own, and the
fake rtl_tcp's band of them (``Band``)."""

from __future__ import annotations

import json
import math
import threading
import time
import unittest
from dataclasses import replace
from unittest import mock

import numpy as np

from radiolack import bandplan, rtltcp
from radiolack.plugins import core, ft4, ft8, ft8_message, ft8plugin, maidenhead, wspr
from radiolack.plugins.core import Block, ChannelInput, PluginRun
from radiolack.plugins.ft8plugin import FT4, FT8, PLUGIN, WSPR, Ft8Decoder
from radiolack.plugins.host import PluginHost
from radiolack.sky import Sky
from tests import ft8_modulator
from tests.test_plugins_core import Changes, eventually

T0 = 1_800_000_000.0            # 2027-01-15 08:00:00 UTC: an FT8 slot and an even minute
DIAL_HZ = 50_313_000
WSPR_DIAL_HZ = 50_293_000
FT4_DIAL_HZ = 50_318_000
ANTENNA = (-40.0, -20.0)        # at sea
BLOCK = 1_200                   # 0.1 s at 12 kS/s


def stations() -> list[ft8_modulator.Station]:
    """Three fictitious FT8 stations, a CQ with its locator among them, at
    0.2 s behind the slot."""
    sent = (("CQ", "Q1FT", "BE14", 600.0), ("Q1FT", "Q2WX", "FE52", 1_200.0), ("Q2WX", "Q1FT", "-12", 1_800.0))
    return [ft8_modulator.Station(f"{to} {de} {extra}", tuple(ft8_modulator.standard(to, de, extra)), frequency,
                                  0.2, -8.0) for to, de, extra, frequency in sent]


def beacons() -> list[ft8_modulator.Beacon]:
    sent = (("Q4WS", "GM25", 23, 1_450.0), ("Q5WP", "LD60", 30, 1_550.0))
    return [ft8_modulator.Beacon(f"{call} {grid} {dbm}", tuple(ft8_modulator.wspr_standard(call, grid, dbm)),
                                 frequency, 0.3, -12.0) for call, grid, dbm, frequency in sent]


def slot_channel(sent, seconds: float, lead_s: float, seed: int = 1) -> np.ndarray:
    """A slot's transmissions over noise as a channel's samples, complex at
    12 kS/s, centred 1,500 Hz above the dial, from ``lead_s`` before their
    signals' start."""
    audio = ft8_modulator.slot_audio(sent, seconds, lead_s, np.random.default_rng(seed))
    spectrum = np.fft.fft(audio)
    frequencies = np.fft.fftfreq(len(audio))
    analytic = np.fft.ifft(spectrum * np.where(frequencies > 0, 2.0, np.where(frequencies == 0, 1.0, 0.0)))
    return (analytic * np.exp(-2j * np.pi * 1_500.0 * np.arange(len(audio)) / 12_000.0)).astype(np.complex64)


def fed(decoder: Ft8Decoder, samples: np.ndarray, start_s: float, frequency_hz: float,
        channel: ChannelInput | None, *, recorded: bool = True, context=None) -> list[core.Output]:
    """Blocks of 0.1 s of ``samples`` through ``decoder``, the first
    sample at ``start_s``: their outputs."""
    outputs = []
    for at in range(0, len(samples), BLOCK):
        piece = samples[at:at + BLOCK]
        output = decoder.process(Block(piece, 12_000.0, frequency_hz, start_s + (at + len(piece)) / 12_000.0, None,
                                       context, recorded, channel))
        if output is not None:
            outputs.append(output)
    return outputs


def held_up(decoder: Ft8Decoder, samples: np.ndarray, start_s: float, frequency_hz: float, channel: ChannelInput,
            at_s: float, stall_s: float) -> tuple[list[core.Output], float]:
    """``samples`` through ``decoder`` in blocks of 1/30 s as the radio
    reads them live, held up for ``stall_s`` once ``at_s`` of them came:
    the source keeps the latest rtltcp.BUFFER_S meanwhile, then the blocks
    that waited are read one after another, late, and the next ones on
    time. Their outputs, each slot decoded at once, and the seconds lost."""
    size, outputs, lost_s = 400, [], 0.0
    at, now = 0, 0.0            # the next sample to read, and the clock, in seconds from the first sample
    with decoded_at_once():
        while at + size <= len(samples):
            if now >= at_s:
                now, stall_s = now + stall_s, 0.0
            missing = max(0, round((now - rtltcp.BUFFER_S) * 12_000) - at)
            at += missing + size
            now = max(now + 0.005, at / 12_000)     # 5 ms for the radio to process a block, once its samples came
            output = decoder.process(Block(samples[at - size:at], 12_000.0, frequency_hz, start_s + now, None, None,
                                           False, channel, lost_s=missing / 12_000))
            lost_s += missing / 12_000
            if output is not None:
                outputs.append(output)
    return outputs, lost_s


def ft4_stations() -> list[ft8_modulator.Ft4Station]:
    """Two fictitious FT4 stations, a CQ with its locator, at 0.1 s behind
    the slot."""
    sent = (("CQ", "Q6FF", "HD27", 900.0), ("Q6FF", "Q7FG", "FD43", 1_500.0))
    return [ft8_modulator.Ft4Station(f"{to} {de} {extra}", tuple(ft8_modulator.standard(to, de, extra)), frequency,
                                     0.1, -6.0) for to, de, extra, frequency in sent]


def ft8_channel(dial_hz: float = DIAL_HZ) -> ChannelInput:
    return ChannelInput(dial_hz + 1_500.0, ft8plugin.WIDTH_HZ, 12_000.0, label=FT8)


def ft8_slot(clock_s: float = 0.0, seed: int = 1) -> tuple[np.ndarray, float]:
    """An FT8 slot's channel and the time of its first sample, read by a
    clock ``clock_s`` ahead."""
    lead_s = ft8.SEARCH_S + 1.0
    return slot_channel(stations(), ft8.audio_samples() / 12_000.0 + 3.0, lead_s, seed), \
        T0 + ft8.START_S - lead_s + clock_s


def ft4_slot() -> tuple[np.ndarray, float]:
    """The FT4 slot of 08:00:07.5's channel and the time of its first sample."""
    lead_s = ft4.SEARCH_S + 1.0
    return slot_channel(ft4_stations(), ft4.audio_samples() / 12_000.0 + 2.0, lead_s, seed=5), \
        T0 + 7.5 + ft4.START_S - lead_s


def messages(outputs: list[core.Output]) -> list[dict]:
    return [message for output in outputs for message in output.messages]


def texts(outputs: list[core.Output]) -> list[str]:
    return sorted(message["message"] for message in messages(outputs))


def decoded_at_once():
    """A live slot decoded as it is ready, in place of its thread."""
    return mock.patch.object(ft8plugin._Work, "add", lambda work, job: work._done.append(work.decode(job)))


def decoded_as(*heard: tuple[list[int], float]):
    """Each slot decoded as the messages given, their bits and their time
    offset by the computer's clock each, whatever its audio."""
    hashes = ft8_message.Hashes()

    def decode(work, job):
        return ft8plugin._Done(job, [ft8.Decode(ft8_message.unpack(bits, hashes), 600.0 + 60.0 * index,
                                                dt_s - job.offset_s, -8, 10.0, ())
                                     for index, (bits, dt_s) in enumerate(heard)])
    return mock.patch.object(ft8plugin._Work, "decode", decode)


class FunctionsTest(unittest.TestCase):
    def test_a_known_frequency_s_name_says_its_mode(self) -> None:
        for name, mode in (("FT8", FT8), ("20 m FT8", FT8), ("WSPR", WSPR), ("6 m WSPR beacons", WSPR),
                           ("FT4", FT4), ("SSB QRP centre, FT4", FT4), ("APRS", None), ("FT8X", None),
                           ("FT4X", None)):
            with self.subTest(name=name):
                self.assertEqual(ft8plugin.mode_of(name), mode)

    def test_a_dial_s_band(self) -> None:
        self.assertEqual([ft8plugin.band_of(hz) for hz in (1_840_000, 14_074_000, 50_313_000, 144_174_000,
                                                            14_500_000)], ["160 m", "20 m", "6 m", "2 m", None])

    def test_a_band_s_colour_by_its_name_in_the_maps_shapes(self) -> None:
        self.assertEqual([ft8plugin.band_colour(band) for _, _, band in ft8plugin.BANDS],
                         ["band-160m", "band-80m", "band-60m", "band-40m", "band-30m", "band-20m", "band-17m",
                          "band-15m", "band-12m", "band-10m", "band-6m", "band-4m", "band-2m", "band-1_25m",
                          "band-70cm"])

    def test_a_sender_s_call_sign(self) -> None:
        self.assertEqual([ft8plugin.sender(call) for call in ("Q1FT", "<Q1FT>", "<...>", "CQ", "", "Q1 FT")],
                         ["Q1FT", "Q1FT", None, None, None, None])

    def test_the_lines_as_wsjt_x_and_wsprd_write_them(self) -> None:
        message = ft8.Decode(ft8_modulator_message("CQ Q1ABC HM73"), 1234.0, 0.4, -12, 10.0, ())
        self.assertEqual(ft8plugin.ft8_line(T0 + 4 * 3600 + 4 * 60 + 30, message),
                         "120430 -12  0.4 1234 ~  CQ Q1ABC HM73")
        # FT4's, a plus for its mode, its slot of 12:04:37.5 at its whole second as WSJT-X writes it.
        self.assertEqual(ft8plugin.ft8_line(T0 + 4 * 3600 + 4 * 60 + 37.5, message, FT4),
                         "120437 -12  0.4 1234 +  CQ Q1ABC HM73")
        spot = wspr.Decode(wspr.Message("Q7WS HJ40 37", "Q7WS", "HJ40", 37), 1_538.0, 0.7, -24, -1.0)
        self.assertEqual(ft8plugin.wspr_line(T0 + 4 * 3600 + 4 * 60, 14_095_600.0, spot),
                         "1204 -24  0.7  14.097138  -1  Q7WS HJ40 37")

    def test_the_saved_journal_s_lines_as_wsjt_x_s_all_txt_and_wsprd_s_all_wspr_txt(self) -> None:
        # The layouts of WSJT-X's mainwindow.cpp, write_all, and wsprd.c at WSJTX_COMMIT: the slot's start, the
        # dial, Rx and the mode padded to six, then the band activity's columns without its tilde; wsprd's
        # first seven columns, the message padded to 22.
        message = ft8.Decode(ft8_modulator_message("CQ Q1ABC HM73"), 1234.0, 0.4, -12, 10.0, ())
        self.assertEqual(ft8plugin.all_txt_line(T0 + 4 * 3600 + 4 * 60 + 30, 14_074_000.0, message),
                         "270115_120430    14.074 Rx FT8    -12  0.4 1234 CQ Q1ABC HM73")
        weak = ft8.Decode(ft8_modulator_message("Q1ABC Q2DEF -05"), 87.0, -1.2, 5, 10.0, ())
        self.assertEqual(ft8plugin.all_txt_line(T0 + 15, 50_313_000.0, weak),
                         "270115_080015    50.313 Rx FT8      5 -1.2   87 Q1ABC Q2DEF -05")
        self.assertEqual(ft8plugin.all_txt_line(T0 + 22.5, 50_318_000.0, weak, FT4),
                         "270115_080022    50.318 Rx FT4      5 -1.2   87 Q1ABC Q2DEF -05")
        spot = wspr.Decode(wspr.Message("Q7WS HJ40 37", "Q7WS", "HJ40", 37), 1_538.0, 0.7, -24, -1.0)
        self.assertEqual(ft8plugin.all_wspr_line(T0 + 4 * 3600 + 4 * 60, 14_095_600.0, spot),
                         "270115 1204 -24  0.70  14.0971380  Q7WS HJ40 37           -1")

    def test_the_json_output_s_lines_name_wsjt_x_s_network_fields(self) -> None:
        message = ft8.Decode(ft8_modulator_message("CQ Q1ABC HM73"), 1234.4, 0.4, -12, 10.0, ())
        self.assertEqual(json.loads(ft8plugin.json_line(FT8, T0 + 30, 14_074_000, message)),
                         {"time": "2027-01-15T08:00:30.000Z", "mode": "FT8", "dial_hz": 14_074_000, "snr": -12,
                          "delta_time_s": 0.4, "delta_frequency_hz": 1234, "message": "CQ Q1ABC HM73"})
        spot = wspr.Decode(wspr.Message("<Q7WS> HJ40 37", "<Q7WS>", "", 37), 1_538.0, 0.7, -24, -1.0)
        self.assertEqual(json.loads(ft8plugin.json_line(WSPR, T0 + 120, 14_095_600, spot)),
                         {"time": "2027-01-15T08:02:00.000Z", "mode": "WSPR", "dial_hz": 14_095_600, "snr": -24,
                          "delta_time_s": 0.7, "frequency_hz": 14_097_138, "drift_hz": -1, "callsign": "<Q7WS>",
                          "grid": "", "power_dbm": 37})
        heard = [ft8plugin.Heard(text, ft8plugin.spot(FT8, T0, 14_074_000, message)) for text in ("{}", '{"a": 1}')]
        self.assertEqual(ft8plugin.json_lines(heard), b'{}\n{"a": 1}\n')


def ft8_modulator_message(text: str):
    """A message as ``ft8_message`` reads it, of the text alone."""
    from radiolack.plugins.ft8_message import STANDARD, Message
    return Message(text, STANDARD)


class ChannelsTest(unittest.TestCase):
    def test_settings_saved_before_ft4_decode_it_too(self) -> None:
        # Settings saved by a Radiolack before FT4, without its box: FT4 counts as ticked, its default.
        saved = {"ft8": True, "wspr": False, "listen": "channels", "hopping": False}
        planned = ((14_074_000, "FT8"), (14_080_000, "FT4"), (14_095_600, "WSPR"))
        self.assertEqual(ft8plugin.ticked(saved), (FT8, FT4))
        self.assertEqual([one.label for one in PLUGIN.channels_for(saved, planned)], [FT8, FT4])
        self.assertEqual(PLUGIN.restored(saved), {**PLUGIN.defaults(), "wspr": False})

    def test_its_channels_are_the_band_plan_s_dials_of_the_modes_ticked(self) -> None:
        planned = ((14_074_000, "FT8"), (14_080_000, "FT4"), (14_095_600, "WSPR"), (144_800_000, "APRS"),
                   (14_074_000, "FT8 again"))
        channels = PLUGIN.channels_for(PLUGIN.defaults(), planned)
        self.assertEqual([(one.frequency_hz, one.label, one.width_hz, one.rate_hz) for one in channels],
                         [(14_075_500, FT8, 3_200.0, 12_000.0), (14_081_500, FT4, 3_200.0, 12_000.0),
                          (14_097_100, WSPR, 3_200.0, 12_000.0)])
        unticked = PLUGIN.channels_for({**PLUGIN.defaults(), "wspr": False, "ft4": False}, planned)
        self.assertEqual([one.label for one in unticked], [FT8])
        self.assertEqual(PLUGIN.channels_for({**PLUGIN.defaults(), "ft8": False, "ft4": False, "wspr": False},
                                             planned), ())

    def test_listen_chooses_its_channels_or_the_vfo(self) -> None:
        self.assertEqual(PLUGIN.inputs, ("channels", "vfo"))
        self.assertEqual(PLUGIN.input_for(PLUGIN.defaults()), "channels")
        self.assertEqual(PLUGIN.input_for({**PLUGIN.defaults(), "listen": "vfo"}), "vfo")
        self.assertEqual(PLUGIN.vfo_channel(PLUGIN.defaults()), ChannelInput(1_500.0, 3_200.0, 12_000.0))


class HoppingTest(unittest.TestCase):
    """WSPR's band hopping (plugins.md, FT8 and WSPR's band hopping), on
    its own clock."""

    HOPPING = {**PLUGIN.defaults(), "hopping": True}

    def test_it_follows_wspr_s_coordinated_schedule_by_the_minute_of_utc(self) -> None:
        # WSJT-X's next_hopping_band: (minute mod 20) div 2 among the ten coordinated bands; 60 m, outside the band
        # plans, keeps the receiver on 80 m.
        expected = ["160 m", "80 m", "80 m", "40 m", "30 m", "20 m", "17 m", "15 m", "12 m", "10 m"]
        for minute in range(0, 60, 2):
            with self.subTest(minute=minute):
                hop = ft8plugin.hops(self.HOPPING, T0 + minute * 60 + 30)
                self.assertEqual(hop.now.label, expected[(minute % 20) // 2])
        self.assertEqual([setting.name for setting in ft8plugin.BAND_SETTINGS],
                         ["160 m", "80 m", "40 m", "30 m", "20 m", "17 m", "15 m", "12 m", "10 m"])

    def test_the_receiver_moves_between_slots_never_during_one(self) -> None:
        # T0 is 08:00 UTC: 20 m from 08:10, the receiver moving there HOP_LEAD_S before.
        at_s = T0 + 600
        self.assertEqual(ft8plugin.hops(self.HOPPING, at_s - ft8plugin.HOP_LEAD_S - 0.01).now.label, "30 m")
        hop = ft8plugin.hops(self.HOPPING, at_s - ft8plugin.HOP_LEAD_S + 0.01)
        self.assertEqual((hop.now.label, hop.next.label, hop.next_s), ("20 m", "17 m", at_s + 120))
        before = ft8plugin.hops(self.HOPPING, at_s - 60)
        self.assertEqual((before.next.label, before.next_s), ("20 m", at_s))
        # The move falls after the WSPR slot that ends and before the FT8 and WSPR slots that begin, all decoded
        # whole; FT8's slot under way across it, begun on the band before, is never decoded.
        move_s = at_s - ft8plugin.HOP_LEAD_S
        wspr_slot = ft8plugin.SLOTS[WSPR]
        self.assertLess(wspr_slot.whole(at_s - 120), move_s - 1)
        # With the clock ahead, WSPR's signals end late by it: still before the move, up to its search's limit.
        self.assertGreater(wspr_slot.whole(at_s - 120) + wspr.SEARCH_S, move_s)
        self.assertLess(wspr_slot.over(at_s - 120) + wspr.SEARCH_S, move_s)
        for mode in (FT8, WSPR):
            with self.subTest(mode=mode):
                self.assertGreater(ft8plugin.SLOTS[mode].first(at_s), move_s + 1)

    def test_a_band_unticked_keeps_the_band_before_and_the_next_skips_it(self) -> None:
        settings = {**self.HOPPING, "hop_30m": False, "hop_20m": False}
        hop = ft8plugin.hops(settings, T0 + 9 * 60)       # 30 m's two minutes
        self.assertEqual((hop.now.label, hop.next.label, hop.next_s), ("40 m", "17 m", T0 + 12 * 60))
        alone = {**{setting.key: False for setting in ft8plugin.BAND_SETTINGS}, "hopping": True, "hop_15m": True}
        hop = ft8plugin.hops(alone, T0)
        self.assertEqual((hop.now.label, hop.next, hop.next_s), ("15 m", None, None))

    def test_it_reserves_only_to_hop_and_says_why(self) -> None:
        self.assertIs(PLUGIN.hops, ft8plugin.hops)
        self.assertFalse(PLUGIN.defaults()["hopping"])
        with self.assertRaisesRegex(ValueError, "^FT8, FT4 and WSPR cannot reserve the receiver: "
                                                "tick Follow WSPR's band hopping first$"):
            PLUGIN.reserve(PLUGIN.defaults())
        none = {**self.HOPPING, **{setting.key: False for setting in ft8plugin.BAND_SETTINGS}}
        with self.assertRaisesRegex(ValueError, "tick a band of the band hopping first"):
            PLUGIN.reserve(none)
        with mock.patch.object(ft8plugin.time, "time", return_value=T0 + 600):
            self.assertEqual(PLUGIN.reserve(self.HOPPING).label, "20 m")

    def test_the_plugins_state_gives_its_channels_in_every_band_plan(self) -> None:
        # Its state, whole and in order, whatever the core allows other plugins (LoRa's channels of several rates).
        centres = {WSPR: (1_838_100, 3_570_100, 7_040_100, 10_140_200, 14_097_100, 18_106_100, 21_096_100, 24_926_100,
                          28_126_100, 50_294_500),
                   FT8: (1_841_500, 3_574_500, 7_075_500, 10_137_500, 14_075_500, 18_101_500, 21_075_500, 24_916_500,
                         28_075_500, 50_314_500),
                   FT4: (3_576_500, 7_049_000, 10_141_500, 14_081_500, 18_105_500, 21_141_500, 24_920_500, 28_181_500,
                         50_319_500, 144_171_500)}
        expected = [{"frequency_hz": float(frequency_hz), "width_hz": 3_200.0, "rate_hz": 12_000.0, "label": mode,
                     "cost": 1.0}
                    for frequency_hz, mode in sorted((frequency_hz, mode) for mode, each in centres.items()
                                                     for frequency_hz in each)]
        for plan_id in bandplan.PLANS:
            with self.subTest(plan=plan_id):
                host = PluginHost({PLUGIN.id: PLUGIN}, None, on_state=mock.Mock(), on_settings=mock.Mock(),
                                  reserve=mock.Mock(), release=mock.Mock(),
                                  planned_frequencies=bandplan.load_plan(plan_id).decoder_frequencies)
                self.assertEqual(host.state()["plugins"][0]["channels"], expected)
        self.assertEqual(core.MAX_DECODED, 6)
        self.assertFalse(PLUGIN.several_rates)

    def test_each_band_s_channels_stand_clear_of_the_dc_and_image_in_every_band_plan(self) -> None:
        span_hz = ft8plugin.RESERVED_RATES_HZ[0]
        for plan_id in bandplan.PLANS:
            planned = bandplan.load_plan(plan_id).decoder_frequencies(ft8plugin.ID)
            for band, (name, dial_hz) in enumerate(ft8plugin.HOPPING_BANDS):
                if dial_hz is None:
                    continue
                with self.subTest(plan=plan_id, band=name):
                    self.assertIn((dial_hz, "WSPR"), planned)
                    reservation = ft8plugin._reservation_of(band)
                    channels = [channel for channel in PLUGIN.channels_for(self.HOPPING, planned)
                                if ft8plugin.band_of(channel.frequency_hz) == name]
                    # FT4 on every band but 160 m, which its document gives no frequency on.
                    self.assertEqual({channel.label for channel in channels},
                                     {FT8, WSPR} if name == "160 m" else {FT8, FT4, WSPR})
                    for channel in channels:
                        offset_hz = channel.frequency_hz - reservation.centre_hz
                        # Above the DC by 40 kHz at least, their images below it, within the span and the bandwidth asked.
                        self.assertGreater(offset_hz - channel.width_hz / 2, 40_000)
                        self.assertLess(offset_hz + channel.width_hz / 2, span_hz / 2)
                        self.assertLessEqual(offset_hz + channel.width_hz / 2, reservation.min_bandwidth_hz / 2)

    def test_the_wider_window_holds_ft4_where_40_khz_left_it_out(self) -> None:
        # FT4's dials of 15 m and 10 m lie more than 40 kHz above WSPR's, the window before FT4: their channels' far
        # edges now within RESERVED_ABOVE_HZ, the bandwidth asked and half the hop's first rate, beside FT8's and
        # WSPR's, in every band plan; the other bands' FT4 already within 40 kHz.
        span_hz = ft8plugin.RESERVED_RATES_HZ[0]
        beyond = {"15 m", "10 m"}
        for plan_id in bandplan.PLANS:
            planned = bandplan.load_plan(plan_id).decoder_frequencies(ft8plugin.ID)
            for band, (name, dial_hz) in enumerate(ft8plugin.HOPPING_BANDS):
                if dial_hz is None or name == "160 m":
                    continue
                with self.subTest(plan=plan_id, band=name):
                    reservation = ft8plugin._reservation_of(band)
                    self.assertEqual(reservation.rates_hz[0], span_hz)
                    channels = {channel.label: channel for channel in PLUGIN.channels_for(self.HOPPING, planned)
                                if ft8plugin.band_of(channel.frequency_hz) == name}
                    self.assertEqual(set(channels), {FT8, FT4, WSPR})
                    for mode, channel in channels.items():
                        edge_hz = channel.frequency_hz + channel.width_hz / 2 - dial_hz      # above WSPR's dial
                        self.assertLessEqual(edge_hz, ft8plugin.RESERVED_ABOVE_HZ)
                        self.assertLess(edge_hz + ft8plugin.RESERVED_OFFSET_HZ, span_hz / 2)
                        self.assertLessEqual(edge_hz + ft8plugin.RESERVED_OFFSET_HZ, reservation.min_bandwidth_hz / 2)
                        if mode == FT4:
                            self.assertEqual(edge_hz > 40_000, name in beyond, edge_hz)
                        else:
                            self.assertLessEqual(edge_hz, 40_000)


class StreamTest(unittest.TestCase):
    """A channel's audio against the clock, in blocks of 0.1 s."""

    SOUND = np.ones(BLOCK, np.complex64)

    def on_time(self, seconds: float, start_s: float = T0) -> ft8plugin._Stream:
        """A stream's first ``seconds``, from ``start_s``, each block on time."""
        stream = ft8plugin._Stream()
        self.go_on(stream, seconds, start_s)
        return stream

    def go_on(self, stream: ft8plugin._Stream, seconds: float, start_s: float, late_s: float = 0.0) -> None:
        for number in range(1, round(seconds * 10) + 1):
            stream.add(self.SOUND, start_s + 0.1 * number + late_s)

    def check(self, stream: ft8plugin._Stream, start_s: float, blocks: int) -> None:
        self.assertAlmostEqual(stream.start_s, start_s, places=5)
        self.assertEqual(stream.length, blocks * BLOCK)
        self.assertEqual(len(self.audio(stream)), blocks * BLOCK)

    @staticmethod
    def audio(stream: ft8plugin._Stream) -> np.ndarray:
        return np.concatenate([audio for audio, _ in stream.pieces])

    def test_replaces_what_is_missing_with_as_much_silence(self) -> None:
        for lost_s, blocks in ((0.1, 1), (0.4, 4), (ft8plugin.GAP_S, round(ft8plugin.GAP_S * 10))):
            with self.subTest(lost_s=lost_s):
                stream = self.on_time(1.0)
                stream.add(self.SOUND, T0 + 1.1 + lost_s, lost_s)
                self.check(stream, T0, 11 + blocks)
                self.assertFalse(self.audio(stream)[10 * BLOCK:(10 + blocks) * BLOCK].any())
                self.assertTrue(self.audio(stream)[(10 + blocks) * BLOCK:].any())
        # Beyond, it starts again, however late its block came.
        stream = self.on_time(1.0)
        stream.slots((FT8,))
        stream.add(self.SOUND, T0 + 4.2, ft8plugin.GAP_S + 0.1)
        self.check(stream, T0 + 4.1, 1)
        self.assertEqual(stream.next, {})

    def test_the_blocks_that_waited_while_the_computer_was_held_up_move_nothing(self) -> None:
        stream = self.on_time(3.0)
        for number, late_s in enumerate((0.45, 0.36, 0.27, 0.18, 0.09, 0.0, 0.0), 31):
            stream.add(self.SOUND, T0 + 0.1 * number + late_s)
        self.check(stream, T0, 37)
        # Held up for 1.2 s, the source kept the latest half second: 0.7 s missing, then the blocks that waited.
        for number, late_s in enumerate((0.4, 0.31, 0.22, 0.13, 0.04, 0.0), 45):
            stream.add(self.SOUND, T0 + 0.1 * number + late_s, 0.7 if number == 45 else 0.0)
        self.check(stream, T0, 50)
        self.assertFalse(self.audio(stream)[37 * BLOCK:44 * BLOCK].any())
        self.go_on(stream, 3.0, T0 + 5.0)
        self.check(stream, T0, 80)

    def test_its_time_follows_the_earliest_blocks(self) -> None:
        # Its first block came late: the next one, on time, tells.
        stream = ft8plugin._Stream()
        stream.add(self.SOUND, T0 + 0.1 + 0.3)
        self.check(stream, T0 + 0.3, 1)
        stream.add(self.SOUND, T0 + 0.2)
        self.check(stream, T0, 2)
        # Every block 0.2 s late, as after the clock went forward: believed after FOLLOW_S of audio.
        self.go_on(stream, ft8plugin.FOLLOW_S - 0.1, T0 + 0.2, late_s=0.2)
        self.check(stream, T0, 1 + round(ft8plugin.FOLLOW_S * 10))
        self.go_on(stream, 0.1, T0 + 0.1 + ft8plugin.FOLLOW_S, late_s=0.2)
        self.check(stream, T0 + 0.2, 2 + round(ft8plugin.FOLLOW_S * 10))

    def test_the_clock_set_moves_its_audio_and_finds_the_slots_again(self) -> None:
        # Back, at once; forward, once every block of FOLLOW_S in a row came late.
        for moved_s, after_s in ((-2.0, 0.1), (-3_600.0, 0.1), (2.0, 2 * ft8plugin.FOLLOW_S)):
            with self.subTest(moved_s=moved_s):
                stream = self.on_time(5.0, T0 - 5.0)
                self.assertEqual((stream.slots((FT8,)), stream.next), ([], {FT8: T0}))
                kept = stream.length // BLOCK
                self.go_on(stream, after_s, T0 + moved_s)
                self.check(stream, T0 + moved_s - kept / 10, kept + round(after_s * 10))
                self.assertEqual(stream.next, {})
        # Forward by more than GAP_S, the clock set or the computer asleep: the audio before is let go.
        stream = self.on_time(5.0, T0 - 5.0)
        self.go_on(stream, 2 * ft8plugin.FOLLOW_S, T0 + 100.0)
        self.assertGreaterEqual(stream.start_s, T0 + 100.0 - 1e-5)
        self.assertAlmostEqual(stream.end_s, T0 + 100.0 + 2 * ft8plugin.FOLLOW_S, places=5)

    def test_a_recording_s_times_tell_its_holes(self) -> None:
        stream = ft8plugin._Stream()
        # Half a second missing, then 10 ms, a clock's jitter, then ten seconds.
        for end_s, start_s, blocks in ((T0 + 0.1, T0, 1), (T0 + 0.7, T0, 7), (T0 + 0.81, T0, 8),
                                       (T0 + 10.9, T0 + 10.8, 1)):
            stream.add(self.SOUND, end_s, recorded=True)
            self.check(stream, start_s, blocks)

    def test_gives_each_slot_once_its_audio_is_whole_and_lets_the_rest_go(self) -> None:
        stream = ft8plugin._Stream()
        slot = ft8plugin.SLOTS[FT8]
        start_s = T0 - 3.0
        stream.add(np.zeros(BLOCK, np.complex64), start_s + 0.1)
        ready = []
        for index in range(1, 400):
            stream.add(np.zeros(BLOCK, np.complex64), start_s + (index + 1) * 0.1)
            ready += stream.slots((FT8,))
        self.assertEqual([job.t0_s for job in ready], [T0, T0 + 15.0])
        self.assertTrue(all(len(job.audio) == slot.samples for job in ready))
        # What it keeps reaches back to the next slot's first sample alone.
        self.assertLessEqual(stream.start_s, slot.first(T0 + 30.0) + 1e-6)
        self.assertGreater(stream.start_s, slot.first(T0 + 30.0) - 0.2)
        # A slot whose signals start too soon after the audio waits for the next.
        late = ft8plugin._Stream()
        late.add(np.zeros(BLOCK, np.complex64), T0 + 0.3)
        self.assertEqual(late.slots((FT8,)), [])
        self.assertEqual(late.next[FT8], T0 + 15.0)
        # Too soon by the clock's offset: the signals of a clock ahead seem to start later, of one behind earlier.
        for audio_s, offset_s, first_s in ((0.3, 1.3, 0.0), (-1.0, 0.0, 0.0), (-1.0, -1.3, 15.0)):
            with self.subTest(audio_s=audio_s, offset_s=offset_s):
                stream = self.on_time(0.1, T0 + audio_s)
                self.assertEqual(stream.slots((FT8,), offset_s), [])
                self.assertEqual(stream.next[FT8], T0 + first_s)

    def test_a_mode_unticked_lets_its_audio_go(self) -> None:
        stream = self.on_time(40.0, T0 - 3.0)
        self.assertEqual([job.t0_s for job in stream.slots((FT8, WSPR))], [T0, T0 + 15.0])
        self.assertAlmostEqual(stream.start_s, ft8plugin.SLOTS[WSPR].first(T0), delta=0.001)
        self.assertEqual(stream.slots((FT8,)), [])
        self.assertAlmostEqual(stream.start_s, ft8plugin.SLOTS[FT8].first(T0 + 30.0), delta=0.001)
        # Ticked again, the first slot whose signals start in the audio that it kept.
        self.assertEqual(stream.slots((FT8, WSPR)), [])
        self.assertEqual(stream.next, {FT8: T0 + 30.0, WSPR: T0 + 120.0})

    def test_a_slot_whose_audio_stops_once_its_signals_are_over_is_given_with_silence_after(self) -> None:
        for mode, slot in ft8plugin.SLOTS.items():
            for offset_s in (0.0, 1.3):
                with self.subTest(mode=mode, offset_s=offset_s):
                    over_s = slot.start_s + slot.signals_s + offset_s
                    self.assertLess(over_s, slot.whole(0.0) + offset_s)
                    stream = self.on_time(3.0 + math.floor(over_s * 10) / 10, T0 - 3.0)
                    self.assertEqual(stream.slots((mode,), offset_s, ended=True), [])      # still on the air
                    self.go_on(stream, 0.1, stream.end_s)
                    self.assertEqual(stream.slots((mode,), offset_s), [])                  # its audio not whole
                    heard_s = stream.end_s - slot.first(T0) - offset_s
                    [job] = stream.slots((mode,), offset_s, ended=True)
                    self.assertEqual((job.mode, job.t0_s, job.offset_s, len(job.audio)),
                                     (mode, T0, offset_s, slot.samples))
                    whole = np.flatnonzero(job.audio)
                    self.assertAlmostEqual(whole[-1] / 12_000.0, heard_s, delta=0.001)
                    # Once: neither as it stays so, nor as its audio goes on, the next slot's whole then.
                    self.assertEqual(stream.slots((mode,), offset_s, ended=True), [])
                    self.go_on(stream, slot.period_s + slot.whole(T0) - slot.over(T0), stream.end_s)
                    self.assertEqual([one.t0_s for one in stream.slots((mode,), offset_s)], [T0 + slot.period_s])

    def test_a_slot_cut_from_blocks_of_any_length_is_its_audio(self) -> None:
        rng = np.random.default_rng(8)
        slot = ft8plugin.SLOTS[FT4]
        sound = rng.standard_normal(40 * 12_000).astype(np.complex64)
        turned = (sound * np.resize(ft8plugin.TURN, len(sound))).real.astype(np.float32)
        start_s, ready, at = T0 - 2.0, [], 0
        stream = ft8plugin._Stream()
        while at < len(sound):
            end = min(len(sound), at + int(rng.integers(1, 5_000)))
            stream.add(sound[at:end], start_s + end / 12_000.0, recorded=True)
            ready += stream.slots((FT4,))
            at = end
        self.assertEqual([job.t0_s for job in ready], [T0 + 7.5 * number for number in range(5)])
        for job in ready:
            first = round((slot.first(job.t0_s) - start_s) * 12_000)
            np.testing.assert_array_equal(job.audio, turned[first:first + slot.samples])

    def test_a_slot_has_the_dial_of_the_middle_of_its_signals(self) -> None:
        # The VFO moves by 1 Hz every 0.1 s, as Follow moves it.
        stream = ft8plugin._Stream()
        slot = ft8plugin.SLOTS[FT8]
        for number in range(1, 200):
            stream.add(self.SOUND, T0 - 3.0 + 0.1 * number, dial_hz=DIAL_HZ + number)
        [job] = stream.slots((FT8,))
        self.assertAlmostEqual(job.dial_hz, DIAL_HZ + (3.0 + slot.start_s + slot.signals_s / 2) * 10, delta=1.0)


class DecoderTest(unittest.TestCase):
    def test_held_up_in_the_middle_of_a_slot_it_loses_no_message(self) -> None:
        # Below half a second the source keeps every sample; beyond, its latest half second.
        slots = ((FT8, *ft8_slot(), stations(), DIAL_HZ, 9.0), (FT4, *ft4_slot(), ft4_stations(), FT4_DIAL_HZ, 5.0))
        for mode, samples, start_s, sent, dial_hz, at_s in slots:
            channel = ChannelInput(dial_hz + 1_500.0, ft8plugin.WIDTH_HZ, 12_000.0, label=mode)
            for stall_s, lost_s in ((0.4, 0.0), (0.8, 0.3), (2.0, 1.5)):
                with self.subTest(mode=mode, stall_s=stall_s):
                    outputs, missing_s = held_up(self.decoder(), samples, start_s, dial_hz + 1_500.0, channel, at_s,
                                                 stall_s)
                    self.assertAlmostEqual(missing_s, lost_s, delta=0.04)
                    self.assertEqual(sorted(one["message"] for one in messages(outputs)),
                                     sorted(one.text for one in sent))

    def test_the_vfo_s_audio_keeps_the_time_that_it_spent_on_another_dial(self) -> None:
        # Five blocks there, 0.2 s missing before the third.
        decoder, sound = self.decoder(), StreamTest.SOUND
        for number in range(1, 21):
            dial_hz = DIAL_HZ if not 10 < number <= 15 else FT4_DIAL_HZ
            decoder.process(Block(sound, 12_000.0, dial_hz + 1_500.0, T0 + 0.1 * (number if number < 13 else number + 2),
                                  lost_s=0.2 if number == 13 else 0.0))
        stream = next(stream for stream in decoder._streams if stream.dial_hz == DIAL_HZ)
        self.assertEqual(stream.length, 22 * BLOCK)
        self.assertFalse(StreamTest.audio(stream)[10 * BLOCK:17 * BLOCK].any())
        self.assertTrue(StreamTest.audio(stream)[17 * BLOCK:].any())
        self.assertAlmostEqual(stream.start_s, T0, places=5)

    def test_its_channels_audio_misses_nothing_while_the_vfo_s_is_taken(self) -> None:
        # What a channel missed meanwhile, the core tells it (Block.lost_s): never counted twice.
        decoder, sound = self.decoder(), StreamTest.SOUND
        for number, channel in enumerate((ft8_channel(), None, None, ft8_channel()), 1):
            decoder.process(Block(sound, 12_000.0, DIAL_HZ + 1_500.0, T0 + 0.1 * number, channel=channel,
                                  lost_s=0.2 if number == 4 else 0.0))
        self.assertEqual({stream.label: stream.length for stream in decoder._streams}, {FT8: 4 * BLOCK, None: 2 * BLOCK})

    def test_the_vfo_s_audio_goes_on_as_the_vfo_moves_a_little(self) -> None:
        # By a hertz, which the pointer's wheel tunes by, and as Follow corrects the Doppler, ten times a second.
        samples, start_s = ft8_slot()
        follow = [3 * number for number in range(len(samples) // BLOCK + 1)]
        one = [0 if number < 30 else 1 for number in range(len(follow))]
        for name, moves in (("a hertz", one), ("followed", follow)):
            with self.subTest(name):
                decoder, outputs = self.decoder(), []
                for number, at in enumerate(range(0, len(samples), BLOCK)):
                    piece = samples[at:at + BLOCK]
                    output = decoder.process(Block(piece, 12_000.0, DIAL_HZ + moves[number] + 1_500.0,
                                                   start_s + (at + len(piece)) / 12_000.0, recorded=True))
                    outputs += [output] if output is not None else []
                self.assertEqual(texts(outputs), sorted(one.text for one in stations()))
                self.assertEqual(len(decoder._streams), 1)
        # A move of more than 50 Hz begins another audio, which a return within GAP_S leaves for the first, or for
        # the latest where both are near.
        for moves, blocks in (((0, 50, 101, 40), {40: 4, 101: 1}), ((0, 80, 40), {0: 1, 40: 2})):
            with self.subTest(moves=moves):
                decoder = self.decoder()
                for number, moved_hz in enumerate(moves, 1):
                    decoder.process(Block(StreamTest.SOUND, 12_000.0, DIAL_HZ + moved_hz + 1_500.0, T0 + 0.1 * number))
                self.assertEqual({stream.dial_hz - DIAL_HZ: stream.length // BLOCK for stream in decoder._streams},
                                 blocks)
        # Two of its channels never share theirs, however near.
        decoder = self.decoder()
        for channel in (ft8_channel(), ft8_channel(DIAL_HZ + 40)):
            decoder.process(Block(StreamTest.SOUND, 12_000.0, channel.frequency_hz, T0 + 0.1, channel=channel))
        self.assertEqual([stream.length for stream in decoder._streams], [BLOCK, BLOCK])

    def test_the_vfo_s_audio_goes_on_as_modes_are_ticked(self) -> None:
        samples, start_s = ft8_slot()
        half = len(samples) // BLOCK // 2 * BLOCK
        first = self.decoder(ft8=False)
        fed(first, samples[:half], start_s, DIAL_HZ + 1_500.0, None)
        second = self.decoder()
        second.carry(first)
        found = fed(second, samples[half:], start_s + half / 12_000.0, DIAL_HZ + 1_500.0, None)
        self.assertEqual(texts(found), sorted(one.text for one in stations()))

    def cut_short(self) -> tuple[np.ndarray, float]:
        """``ft8_slot`` until 0.4 s after its signals, which are 0.2 s late,
        before its whole audio."""
        samples, start_s = ft8_slot()
        count = round((ft8.SEARCH_S + 1.0 + ft8plugin.SLOTS[FT8].signals_s + 0.6) * 12_000)
        self.assertLess(start_s + count / 12_000.0, ft8plugin.SLOTS[FT8].whole(T0))
        return samples[:count], start_s

    def test_a_recording_read_whole_gives_its_last_slot(self) -> None:
        samples, start_s = self.cut_short()
        decoder = self.decoder()
        self.assertEqual(fed(decoder, samples, start_s, DIAL_HZ + 1_500.0, ft8_channel(),
                             context=Sky(position=ANTENNA)), [])
        output = decoder.finish()
        self.assertEqual(texts([output]), sorted(one.text for one in stations()))
        # As its blocks would have: off the air, the distance from the antenna, by the recording's time.
        self.assertTrue(all(frame.spot.recorded for frame in output.frames))
        self.assertIn("distance_km", output.entities["Q1FT"])
        self.assertEqual(output.entities["Q1FT"]["decodes"], 2)
        self.assertIsNone(decoder.finish())

    def test_a_receiver_s_audio_goes_on_through_new_settings(self) -> None:
        # A decoder dropped for new settings gives nothing of a slot that the next one has whole.
        samples, start_s = ft8_slot()
        cut = len(self.cut_short()[0])
        first, second = self.decoder(), self.decoder(wspr=False)
        with decoded_at_once():
            fed(first, samples[:cut], start_s, DIAL_HZ + 1_500.0, ft8_channel(), recorded=False)
            self.assertIsNone(first.finish())
            second.carry(first)
            found = fed(second, samples[cut:], start_s + cut / 12_000.0, DIAL_HZ + 1_500.0, ft8_channel(),
                        recorded=False)
        self.assertEqual(texts(found), sorted(one.text for one in stations()))

    def test_a_channel_that_leaves_the_span_gives_the_slot_whose_signals_are_over(self) -> None:
        # Another channel goes on: LATE_S later, the slot comes, once, and the audio goes after STREAM_S.
        samples, start_s = self.cut_short()
        end_s = start_s + len(samples) / 12_000.0
        other = ChannelInput(WSPR_DIAL_HZ + 1_500.0, ft8plugin.WIDTH_HZ, 12_000.0, label=WSPR)
        decoder, found = self.decoder(), {}
        with decoded_at_once():
            self.assertEqual(fed(decoder, samples, start_s, DIAL_HZ + 1_500.0, ft8_channel(), recorded=False), [])
            for number in range(1, 320):
                block = Block(StreamTest.SOUND, 12_000.0, other.frequency_hz, end_s + 0.1 * number, channel=other)
                output = decoder.process(block)
                if output is not None:
                    found[number] = output
        self.assertEqual(list(found), [round(ft8plugin.LATE_S * 10) + 2])
        self.assertEqual(texts(list(found.values())), sorted(one.text for one in stations()))
        self.assertEqual([stream.label for stream in decoder._streams], [WSPR])

    def test_a_receiver_that_falls_silent_gives_the_slot_whose_signals_are_over(self) -> None:
        samples, start_s = self.cut_short()
        end_s = start_s + len(samples) / 12_000.0
        decoder = self.decoder()
        with decoded_at_once():
            self.assertEqual(fed(decoder, samples, start_s, DIAL_HZ + 1_500.0, ft8_channel(), recorded=False), [])
            # The core calls it every second, a computer held up as long too: what follows may still come.
            self.assertIsNone(decoder.idle(end_s + ft8plugin.LATE_S, None))
            output = decoder.idle(end_s + ft8plugin.LATE_S + 1.0, Sky(position=ANTENNA))
        self.assertEqual(texts([output]), sorted(one.text for one in stations()))
        self.assertIn("distance_km", output.entities["Q1FT"])
        self.assertIsNone(decoder.idle(end_s + ft8plugin.LATE_S + 2.0, None))

    def test_the_audio_that_starts_again_gives_the_slot_that_it_held(self) -> None:
        # Tuned elsewhere for more than GAP_S, then back: the slot under way comes as its audio starts again.
        samples, start_s = self.cut_short()
        end_s = start_s + len(samples) / 12_000.0
        decoder = self.decoder()
        with decoded_at_once():
            self.assertEqual(fed(decoder, samples, start_s, DIAL_HZ + 1_500.0, ft8_channel(), recorded=False), [])
            away_s = ft8plugin.GAP_S + 0.1
            output = decoder.process(Block(StreamTest.SOUND, 12_000.0, DIAL_HZ + 1_500.0, end_s + away_s + 0.1,
                                           channel=ft8_channel(), lost_s=away_s))
        self.assertEqual(texts([output]), sorted(one.text for one in stations()))
        self.assertEqual([stream.next for stream in decoder._streams], [{FT8: T0 + 30.0}])

    def decoder(self, **settings) -> Ft8Decoder:
        decoder = Ft8Decoder(12_000.0, {**PLUGIN.defaults(), **settings})
        self.addCleanup(decoder.cancel)
        return decoder

    def test_decodes_an_ft8_slot_into_its_messages_and_stations(self) -> None:
        samples, start_s = ft8_slot()
        outputs = fed(self.decoder(), samples, start_s, DIAL_HZ + 1_500.0, ft8_channel(),
                      context=Sky(position=ANTENNA))
        self.assertEqual(sorted(message["message"] for message in messages(outputs)),
                         sorted(one.text for one in stations()))
        cq = next(message for message in messages(outputs) if message["message"].startswith("CQ"))
        self.assertEqual(cq["says"], f"080000 {cq['snr_db']:3d}  0.2 {round(cq['audio_hz']):4d} ~  CQ Q1FT BE14")
        # The saved journal's lines, FT8's file each, and the JSON output's frames, a message each.
        journal = [line for output in outputs for line in output.journal]
        self.assertEqual({(time_s, part) for time_s, _, part in journal}, {(T0, "ft8")})
        self.assertIn(f"270115_080000    50.313 Rx FT8    {cq['snr_db']:3d}  0.2 {round(cq['audio_hz']):4d} "
                      f"CQ Q1FT BE14", [text for _, text, _ in journal])
        frames = [json.loads(frame.line) for output in outputs for frame in output.frames]
        self.assertEqual(sorted(frame["message"] for frame in frames), sorted(one.text for one in stations()))
        # And WSJT-X (UDP)'s spots, a message each, off air as a recording's.
        heard = next(frame.spot for output in outputs for frame in output.frames if frame.spot.text == cq["message"])
        self.assertEqual((heard.mode, heard.t0_s, heard.dial_hz, heard.snr_db, heard.recorded),
                         (FT8, T0, DIAL_HZ, cq["snr_db"], True))
        self.assertAlmostEqual(heard.audio_hz, cq["audio_hz"], delta=0.1)
        self.assertEqual((cq["mode"], cq["dial_hz"], cq["band"], cq["callsign"]), (FT8, DIAL_HZ, "6 m", "Q1FT"))
        self.assertAlmostEqual(cq["audio_hz"], 600.0, delta=4.0)
        self.assertAlmostEqual(cq["dt_s"], 0.2, delta=0.1)
        # The stations: Q1FT sent twice, its locator and position from the CQ; Q2WX's from its call.
        entities = {key: fields for output in outputs for key, fields in output.entities.items()}
        self.assertEqual(sorted(entities), ["Q1FT", "Q2WX"])
        q1ft = entities["Q1FT"]
        self.assertEqual((q1ft["decodes"], q1ft["locator"], q1ft["mode"]), (2, "BE14", FT8))
        position = maidenhead.position("BE14")
        self.assertEqual((q1ft["latitude"], q1ft["longitude"]), position)
        self.assertEqual(q1ft["distance_km"], round(maidenhead.distance_km(ANTENNA, position), 1))
        self.assertEqual(q1ft["bearing_deg"], round(maidenhead.bearing_deg(ANTENNA, position), 1))
        self.assertEqual(entities["Q2WX"]["locator"], "FE52")
        # The station's latest alone, the message's own figures left to its line; a beacon's power and a dial
        # outside every band cleared.
        self.assertEqual(set(q1ft), {"callsign", "mode", "band", "snr_db", "message", "decodes", "locator",
                                     "latitude", "longitude", "distance_km", "bearing_deg", "shape", "colour",
                                     "geometry"})
        cleared = [name for output in outputs for name in output.cleared.get("Q1FT", [])]
        self.assertEqual(set(cleared), {"dial_hz", "power_dbm"})
        # The map's look: FT8's dot in 6 m's colour, and the great circle from the antenna, as the core bounds it.
        self.assertEqual((q1ft["shape"], q1ft["colour"]), ("point", "band-6m"))
        [line] = q1ft["geometry"]
        self.assertEqual((line["kind"], len(line["points"])), ("line", core.GEOMETRY_POINTS_MAX))
        self.assertEqual((line["points"][0], line["points"][-1]), (list(ANTENNA), list(position)))
        core.check_geometry(q1ft["geometry"])

    def test_decodes_an_ft4_slot_on_its_channel(self) -> None:
        # An FT4 slot of 7.5 s, 08:00:07.5's, on its channel: its messages and stations, FT4's plus in their
        # lines, their journal's lines in ALL.TXT's file with FT8's, FT4's square on the map.
        samples, start_s = ft4_slot()
        t0_s = T0 + 7.5
        channel = ChannelInput(FT4_DIAL_HZ + 1_500.0, 3_200.0, 12_000.0, label=FT4)
        outputs = fed(self.decoder(), samples, start_s, FT4_DIAL_HZ + 1_500.0, channel, context=Sky(position=ANTENNA))
        found = messages(outputs)
        texts = [one.text for one in ft4_stations()]
        self.assertEqual(sorted(message["message"] for message in found), sorted(texts))
        cq = next(message for message in found if message["message"].startswith("CQ"))
        self.assertEqual((cq["mode"], cq["dial_hz"], cq["band"], cq["callsign"]), (FT4, FT4_DIAL_HZ, "6 m", "Q6FF"))
        self.assertEqual(cq["says"], f"080007 {cq['snr_db']:3d}  0.1 {round(cq['audio_hz']):4d} +  CQ Q6FF HD27")
        self.assertEqual(cq["reply"], "Q6FF")       # QSO's Reply answers it in FT4
        journal = [line for output in outputs for line in output.journal]
        self.assertEqual({(time_s, part) for time_s, _, part in journal}, {(t0_s, "ft8")})
        self.assertTrue(any(text.startswith("270115_080007    50.318 Rx FT4    ") for _, text, _ in journal), journal)
        self.assertEqual({json.loads(frame.line)["mode"] for output in outputs for frame in output.frames}, {FT4})
        self.assertEqual({frame.spot.mode for output in outputs for frame in output.frames}, {FT4})
        entities = {key: fields for output in outputs for key, fields in output.entities.items()}
        self.assertEqual(sorted(entities), ["Q6FF", "Q7FG"])
        self.assertEqual((entities["Q6FF"]["shape"], entities["Q6FF"]["colour"], entities["Q6FF"]["decodes"]),
                         ("square", "band-6m", 1))

    def test_ft8_and_ft4_share_the_call_signs_heard(self) -> None:
        work = ft8plugin._Work()
        self.assertIs(work._decoders[FT4].hashes, work._decoders[FT8].hashes)
        self.assertIsNot(work._decoders[WSPR].hashes, work._decoders[FT8].hashes)

    def test_a_station_has_no_distance_without_the_antenna_s_position(self) -> None:
        samples, start_s = ft8_slot()
        outputs = fed(self.decoder(), samples, start_s, DIAL_HZ + 1_500.0, ft8_channel())
        entity = next(output.entities["Q1FT"] for output in outputs if "Q1FT" in output.entities)
        self.assertIn("latitude", entity)
        self.assertNotIn("distance_km", entity)
        self.assertNotIn("geometry", entity)

    def test_the_clock_s_offset_shows_in_each_message_s_time_offset(self) -> None:
        # The computer's clock 0.8 s ahead: its slots start that much earlier, and the signals seem as late.
        samples, start_s = ft8_slot(clock_s=0.8)
        found = messages(fed(self.decoder(), samples, start_s, DIAL_HZ + 1_500.0, ft8_channel()))
        self.assertEqual(len(found), 3)
        for message in found:
            self.assertAlmostEqual(message["dt_s"], 0.2 + 0.8, delta=0.1)

    def test_the_clock_s_offset_moves_the_next_slots(self) -> None:
        # The clock 2 s behind: the signals 1.8 s early by it, found within the search's 2.5 s; once three
        # stations are heard, the median of theirs moves the next slots, whose signals the search finds again
        # near its middle. The third station's own clock is 1.4 s late.
        third_station = ft8_modulator.Station("CQ Q3CQ BE14", tuple(ft8_modulator.standard("CQ", "Q3CQ", "BE14")),
                                              900.0, 1.4, -8.0)
        slots = (stations(), [third_station], stations())
        lead_s = ft8.SEARCH_S + 1.0
        samples = slot_channel([replace(one, dt_s=one.dt_s + 15.0 * number) for number, sent in enumerate(slots)
                                for one in sent], 50.0, lead_s)
        start_s = T0 + ft8.START_S - lead_s - 2.0
        decoder = self.decoder()

        def heard(from_s: float, to_s: float) -> list[dict]:
            first, end = (round((T0 + each_s - start_s) * 12_000) for each_s in (from_s, to_s))
            return messages(fed(decoder, samples[first:end], T0 + from_s, DIAL_HZ + 1_500.0, ft8_channel()))
        self.assertEqual(decoder.offset_s(T0), 0.0)
        found = heard(-5.0, 16.0)
        self.assertEqual(len(found), 3)
        for message in found:
            self.assertAlmostEqual(message["dt_s"], 0.2 - 2.0, delta=0.1)
        self.assertEqual(decoder.offset_s(T0 + 16.0), 0.0)      # three messages, of two stations: too few
        [message] = heard(16.0, 31.0)
        self.assertAlmostEqual(message["dt_s"], 1.4 - 2.0, delta=0.1)
        self.assertAlmostEqual(decoder.offset_s(T0 + 31.0), -1.8, delta=0.1)
        with mock.patch.object(ft8plugin._Work, "decode", autospec=True, side_effect=ft8plugin._Work.decode) as decode:
            later = heard(31.0, 45.0)
        [(_, job)] = [call.args for call in decode.call_args_list]
        self.assertAlmostEqual(job.offset_s, -1.8, delta=0.1)
        self.assertEqual(len(later), 3)
        for message in later:
            self.assertAlmostEqual(message["dt_s"], 0.2 - 2.0, delta=0.1)
        # Two minutes without a decode: no offset any more.
        self.assertEqual(decoder.offset_s(T0 + 45.0 + ft8plugin.OFFSET_S), 0.0)

    def slots_of(self, decoder: Ft8Decoder, start_s: float, count: int, *heard: tuple[list[int], float],
                 ) -> list[core.Output]:
        """``count`` slots of a recording from the one at ``start_s``, each
        decoded as ``heard`` (``decoded_as``)."""
        slot = ft8plugin.SLOTS[FT8]
        first = decoder._streams[0].end_s if decoder._streams else slot.first(start_s)
        blocks = math.ceil((slot.whole(start_s + 15.0 * (count - 1)) + 2.0 - first) * 10)
        with decoded_as(*heard):
            return fed(decoder, np.zeros(blocks * BLOCK, np.complex64), first, DIAL_HZ + 1_500.0, ft8_channel())

    @staticmethod
    def cq(call: str, dt_s: float) -> tuple[list[int], float]:
        return ft8_modulator.standard("CQ", call, "BE14"), dt_s

    def test_the_clock_s_offset_counts_each_station_once(self) -> None:
        # A station heard in every slot, its own clock 2 s late, and two others: the median is not its.
        decoder = self.decoder()
        self.slots_of(decoder, T0, 6, self.cq("Q1LT", 2.0))
        self.assertEqual(decoder.offset_s(decoder._time_s), 0.0)
        self.slots_of(decoder, T0 + 90.0, 1, self.cq("Q1LT", 2.0), self.cq("Q2OK", 0.1), self.cq("Q3OK", -0.1))
        self.assertAlmostEqual(decoder.offset_s(decoder._time_s), 0.1, places=5)
        # Each station's latest alone.
        self.slots_of(decoder, T0 + 105.0, 1, self.cq("Q2OK", 0.3), self.cq("Q3OK", 0.4))
        self.assertAlmostEqual(decoder.offset_s(decoder._time_s), 0.4, places=5)

    def test_the_clock_set_forgets_its_offset(self) -> None:
        # At its first block, or, set forward by less than STREAM_S, once every block of FOLLOW_S came late.
        followed = round(ft8plugin.FOLLOW_S * 10)
        for moved_s, blocks in ((-3_600.0, 1), (-1.0, 1), (ft8plugin.STREAM_S + 1.0, 1), (1.0, 2 * followed),
                                (ft8plugin.GAP_S + 1.0, 2 * followed)):
            with self.subTest(moved_s=moved_s):
                decoder = self.decoder()
                self.slots_of(decoder, T0, 1, self.cq("Q1OK", 1.0), self.cq("Q2OK", 1.0), self.cq("Q3OK", 1.0))
                end_s = decoder._streams[0].end_s
                self.assertEqual(decoder.offset_s(end_s), 1.0)
                fed(decoder, np.ones(blocks * BLOCK, np.complex64), end_s + moved_s, DIAL_HZ + 1_500.0, ft8_channel(),
                    recorded=False)
                self.assertEqual(decoder.offset_s(end_s + 0.1 * blocks + moved_s), 0.0)
        # Set back while no block came, the messages dated later than now count no more either.
        decoder = self.decoder()
        self.slots_of(decoder, T0, 1, self.cq("Q1OK", 1.0), self.cq("Q2OK", 1.0), self.cq("Q3OK", 1.0))
        self.assertEqual(decoder.offset_s(T0 - 3_600.0), 0.0)

    def test_the_clock_s_offset_stays_as_the_receiver_hops_to_another_band(self) -> None:
        decoder = self.decoder()
        self.slots_of(decoder, T0, 1, self.cq("Q1OK", 1.0), self.cq("Q2OK", 1.0), self.cq("Q3OK", 1.0))
        end_s, channel = decoder._streams[0].end_s, ChannelInput(WSPR_DIAL_HZ + 1_500.0, 3_200.0, 12_000.0, label=WSPR)
        fed(decoder, np.zeros(round((ft8plugin.STREAM_S + 5.0) * 12_000), np.complex64), end_s,
            WSPR_DIAL_HZ + 1_500.0, channel)
        self.assertEqual([stream.label for stream in decoder._streams], [WSPR])
        self.assertEqual(decoder.offset_s(decoder._time_s), 1.0)
        # New settings keep it too.
        changed = self.decoder(ft4=False)
        changed.carry(decoder)
        self.assertEqual(changed.offset_s(changed._time_s), 1.0)

    def test_a_sender_known_by_twelve_bits_is_no_station(self) -> None:
        # A nonstandard message gives one of its two call signs by a hash of 12 bits, which 1 in 4,096 shares.
        by_hash = ft8_modulator.nonstandard("Q2ABC/MM", "Q1OK", "RR73", plain_first=True)
        in_full = ft8_modulator.nonstandard("Q2ABC/MM", "Q1OK", "RR73")
        outputs = self.slots_of(self.decoder(), T0, 1, self.cq("Q1OK", 0.1), (by_hash, 0.1), (in_full, 0.1))
        found = {message["message"]: message.get("callsign") for message in messages(outputs)}
        self.assertEqual(found, {"CQ Q1OK BE14": "Q1OK", "Q2ABC/MM <Q1OK> RR73": None,
                                 "<Q1OK> Q2ABC/MM RR73": "Q2ABC/MM"})
        self.assertEqual({key: fields["decodes"] for output in outputs for key, fields in output.entities.items()},
                         {"Q1OK": 1, "Q2ABC/MM": 1})

    def test_reply_answers_a_cq_alone(self) -> None:
        # CQ7ABC is a Portuguese call sign, not a CQ.
        self.assertTrue(ft8_message.calls_cq("CQ"))
        self.assertTrue(ft8_message.calls_cq("CQ DX"))
        self.assertFalse(ft8_message.calls_cq("CQ7ABC"))
        to_it = ft8_modulator.standard("CQ7ABC", "Q2OK", "BE14")
        outputs = self.slots_of(self.decoder(), T0, 1, self.cq("Q1OK", 0.1), (to_it, 0.1))
        self.assertEqual({message["message"]: message.get("reply") for message in messages(outputs)},
                         {"CQ Q1OK BE14": "Q1OK", "CQ7ABC Q2OK BE14": None})

    def test_decodes_wspr_s_two_minutes_on_its_channel(self) -> None:
        lead_s = wspr.SEARCH_S + 1.0
        samples = slot_channel(beacons(), ft8plugin.SLOTS[WSPR].samples / 12_000.0 + 3.0, lead_s)
        channel = ChannelInput(WSPR_DIAL_HZ + 1_500.0, 3_200.0, 12_000.0, label=WSPR)
        outputs = fed(self.decoder(), samples, T0 + wspr.START_S - lead_s, WSPR_DIAL_HZ + 1_500.0, channel)
        found = messages(outputs)
        self.assertEqual(sorted(message["message"] for message in found), sorted(one.text for one in beacons()))
        spot = next(message for message in found if message["callsign"] == "Q4WS")
        self.assertEqual((spot["mode"], spot["power_dbm"], spot["dial_hz"]), (WSPR, 23, WSPR_DIAL_HZ))
        beacon = next(output.entities["Q4WS"] for output in outputs if "Q4WS" in output.entities)
        self.assertEqual((beacon["shape"], beacon["colour"]), ("diamond", "band-6m"))
        self.assertTrue(spot["says"].startswith("0800 "))
        journal = [line for output in outputs for line in output.journal]
        self.assertEqual({part for _, _, part in journal}, {"wspr"})
        self.assertTrue(any(text.startswith("270115 0800 ") and " Q4WS " in text for _, text, _ in journal), journal)
        self.assertEqual({json.loads(frame.line)["mode"] for output in outputs for frame in output.frames}, {WSPR})
        heard = next(frame.spot for output in outputs for frame in output.frames if frame.spot.call == "Q4WS")
        self.assertEqual((heard.mode, heard.dial_hz, heard.dbm, heard.locator),
                         (WSPR, WSPR_DIAL_HZ, 23, beacon["locator"]))
        self.assertIn(f"{(WSPR_DIAL_HZ + spot['audio_hz']) / 1e6:10.6f}"[:8], spot["says"])

    def test_the_vfo_s_channel_decodes_the_modes_ticked(self) -> None:
        samples, start_s = ft8_slot()
        found = messages(fed(self.decoder(), samples, start_s, DIAL_HZ + 1_500.0, None))
        self.assertEqual(len(found), 3)
        self.assertEqual(found[0]["dial_hz"], DIAL_HZ)
        self.assertEqual(messages(fed(self.decoder(ft8=False), samples, start_s, DIAL_HZ + 1_500.0, None)), [])

    def test_counts_on_through_new_settings(self) -> None:
        samples, start_s = ft8_slot()
        first = self.decoder()
        fed(first, samples, start_s, DIAL_HZ + 1_500.0, ft8_channel())
        second = self.decoder(wspr=False)
        second.carry(first)
        again, again_s = ft8_slot(seed=2)
        outputs = fed(second, again, again_s + 15.0, DIAL_HZ + 1_500.0, ft8_channel())
        entity = next(output.entities["Q1FT"] for output in outputs if "Q1FT" in output.entities)
        self.assertEqual(entity["decodes"], 4)

    def test_a_live_slot_is_decoded_in_its_thread_and_comes_with_a_later_block(self) -> None:
        samples, start_s = ft8_slot()
        decoder = self.decoder()
        outputs = fed(decoder, samples, start_s, DIAL_HZ + 1_500.0, ft8_channel(), recorded=False)
        quiet = np.zeros(BLOCK, np.complex64)
        end_s = start_s + len(samples) / 12_000.0
        deadline = time.monotonic() + 30.0
        while len(messages(outputs)) < 3 and time.monotonic() < deadline:
            end_s += 0.1
            output = decoder.process(Block(quiet, 12_000.0, DIAL_HZ + 1_500.0, end_s, None, None, False,
                                           ft8_channel()))
            if output is not None:
                outputs.append(output)
            time.sleep(0.01)
        self.assertEqual(len(messages(outputs)), 3)

    def test_its_thread_keeps_a_bounded_queue_and_ends_once_cancelled(self) -> None:
        work = ft8plugin._Work()
        release = threading.Event()
        decoding = threading.Event()

        def slow(job):
            decoding.set()
            release.wait(5.0)
            return ft8plugin._Done(job)
        with mock.patch.object(work, "decode", slow), \
                self.assertLogs("radiolack.plugins.ft8plugin", "WARNING") as logged:
            for index in range(ft8plugin.MAX_WAITING + 4):
                work.add(ft8plugin._Job(FT8, DIAL_HZ, T0 + 15.0 * index, np.zeros(12_000, np.float32)))
                if index == 0:
                    self.assertTrue(decoding.wait(5.0))
                if index == ft8plugin.MAX_WAITING + 1:
                    self.assertEqual(work.take(), [])       # one let go: told at once
            self.assertEqual(len(work._jobs), ft8plugin.MAX_WAITING)
            self.assertEqual(work._jobs[0].t0_s, T0 + 15.0 * 4)
            self.assertEqual(work.take(), [])               # two more: told within a minute, or as it ends
            work.cancel()
            release.set()
            eventually(lambda: work._thread is None)
        self.assertEqual([line.partition("ft8plugin:")[2] for line in logged.output],
                         [f"{PLUGIN.name}: {12_000 * count} samples dropped ({count}.0 s), its decoding behind"
                          for count in (1, 2)])
        self.assertEqual(work.take(), [])

    def test_refuses_another_rate(self) -> None:
        with self.assertRaisesRegex(ValueError, "^its channels come at 24000 Hz rather than 12000 Hz$"):
            Ft8Decoder(24_000.0, PLUGIN.defaults())


class BandTest(unittest.TestCase):
    """The fake rtl_tcp's band (ft8_modulator.Band), read at 12 kS/s on
    each dial's channel over noise, decoded as the plugin does."""

    def channel(self, band: ft8_modulator.Band, seconds: float, centre_hz: float, start_s: float) -> np.ndarray:
        count = round(seconds * 12_000)
        noise = 0.05
        rng = np.random.default_rng(4)
        samples = band.samples(0.0, 12_000.0, count, noise, ft8_modulator.BAND_FT8_DIAL_HZ - centre_hz)
        samples += noise / np.sqrt(2) * (rng.standard_normal(count) + 1j * rng.standard_normal(count))
        return samples.astype(np.complex64)

    def test_its_stations_in_every_slot_and_its_beacons_every_even_minute(self) -> None:
        start_s = T0 - 3.0
        decoder = Ft8Decoder(12_000.0, PLUGIN.defaults())
        self.addCleanup(decoder.cancel)
        ft8_centre = ft8_modulator.BAND_FT8_DIAL_HZ + 1_500.0
        stations = ft8_modulator.Band(clock=lambda: start_s, beacons=(), ft4_stations=())
        found = messages(fed(decoder, self.channel(stations, 36.0, ft8_centre, start_s), start_s, ft8_centre,
                             ft8_channel(ft8_modulator.BAND_FT8_DIAL_HZ)))
        self.assertEqual(sorted((message["says"][:6], message["message"]) for message in found),
                         sorted((t0, text) for t0 in ("080000", "080015")
                                for text in stations.texts()))
        wspr_centre = ft8_modulator.BAND_WSPR_DIAL_HZ + 1_500.0
        beacons = ft8_modulator.Band(clock=lambda: start_s, stations=(), ft4_stations=())
        channel = ChannelInput(wspr_centre, 3_200.0, 12_000.0, label=WSPR)
        found = messages(fed(decoder, self.channel(beacons, 125.0, wspr_centre, start_s), start_s, wspr_centre,
                             channel))
        self.assertEqual(sorted(message["message"] for message in found), sorted(beacons.texts()))
        self.assertEqual({message["dial_hz"] for message in found}, {ft8_modulator.BAND_WSPR_DIAL_HZ})
        for message in found:
            self.assertAlmostEqual(message["dt_s"], ft8_modulator.BAND_DT_S, delta=0.2)
        # FT4's stations in each of its slots of 7.5 s.
        ft4_centre = ft8_modulator.BAND_FT4_DIAL_HZ + 1_500.0
        ft4_band = ft8_modulator.Band(clock=lambda: start_s, stations=(), beacons=())
        channel = ChannelInput(ft4_centre, 3_200.0, 12_000.0, label=FT4)
        found = messages(fed(decoder, self.channel(ft4_band, 18.0, ft4_centre, start_s), start_s, ft4_centre,
                             channel))
        self.assertEqual(sorted((message["says"][:6], message["message"]) for message in found),
                         sorted((t0, text) for t0 in ("080000", "080007") for text in ft4_band.texts()))


class RunTest(unittest.TestCase):
    """The plugin run by the core on a receiver's samples, its channels
    named by a band plan, on the tests' clock."""

    RATE_HZ = 96_000.0
    CENTRE_HZ = DIAL_HZ - 20_000.0

    def run_on(self, settings: dict, plan) -> PluginRun:
        run = PluginRun(PLUGIN, {**PLUGIN.defaults(), **settings}, Changes(), queue_s=60.0, plan=plan)
        self.addCleanup(lambda: (run.stop(), run.join(5.0)))
        return run

    def span(self) -> tuple[np.ndarray, float]:
        """An FT8 slot at DIAL_HZ as a receiver's samples at RATE_HZ,
        centred CENTRE_HZ, from the time of their first sample."""
        channel, start_s = ft8_slot()
        spectrum = np.fft.fftshift(np.fft.fft(channel))
        up = round(self.RATE_HZ / 12_000.0)
        padded = np.zeros(len(channel) * up, np.complex128)
        middle = len(padded) // 2 - len(channel) // 2
        padded[middle:middle + len(channel)] = spectrum
        wide = np.fft.ifft(np.fft.ifftshift(padded)) * up
        offset_hz = DIAL_HZ + 1_500.0 - self.CENTRE_HZ
        wide *= np.exp(2j * np.pi * offset_hz * np.arange(len(wide)) / self.RATE_HZ)
        return (0.3 * wide).astype(np.complex64), start_s

    def feed(self, run: PluginRun, samples: np.ndarray, start_s: float, vfo_hz: float | None = None,
             lost: range = range(0)) -> None:
        """``samples`` in blocks of 0.1 s, but those that ``lost`` numbers,
        then quiet blocks, which bring the slots decoded meanwhile, until
        three messages come."""
        size, lost_s = round(self.RATE_HZ / 10), 0.0
        for number, at in enumerate(range(0, len(samples), size)):
            piece = samples[at:at + size]
            if number in lost:
                lost_s += len(piece) / self.RATE_HZ
                continue
            run.feed(piece, self.RATE_HZ, self.CENTRE_HZ, start_s + (at + len(piece)) / self.RATE_HZ, vfo_hz=vfo_hz,
                     lost_s=lost_s)
            lost_s = 0.0
        end_s = start_s + len(samples) / self.RATE_HZ
        deadline = time.monotonic() + 60.0
        while len(run.results.since(0)[1]) < 3 and time.monotonic() < deadline:
            end_s += 0.1
            run.feed(np.zeros(size, np.complex64), self.RATE_HZ, self.CENTRE_HZ, end_s, vfo_hz=vfo_hz)
            time.sleep(0.05)

    def test_decodes_its_channels_that_the_band_plan_names(self) -> None:
        run = self.run_on({}, lambda: ((round(DIAL_HZ), "FT8"), (round(WSPR_DIAL_HZ), "WSPR"),
                                       (144_174_000, "FT8")))
        samples, start_s = self.span()
        self.feed(run, samples, start_s)
        found = run.results.since(0)[1]
        self.assertEqual(sorted(message["fields"]["message"] for message in found),
                         sorted(one.text for one in stations()))
        self.assertEqual({message["fields"]["dial_hz"] for message in found}, {DIAL_HZ})
        self.assertEqual(run.state, "running")

    def test_samples_lost_in_the_middle_of_a_slot_cost_no_message(self) -> None:
        samples, start_s = self.span()
        for settings, vfo_hz in (({}, None), ({"listen": "vfo"}, DIAL_HZ)):
            with self.subTest(settings=settings):
                run = self.run_on(settings, lambda: ((round(DIAL_HZ), "FT8"),))
                self.feed(run, samples, start_s, vfo_hz, lost=range(90, 94))
                self.assertEqual(sorted(message["fields"]["message"] for message in run.results.since(0)[1]),
                                 sorted(one.text for one in stations()))

    def test_waits_while_the_band_plan_names_none(self) -> None:
        run = self.run_on({}, lambda: ())
        run.feed(np.zeros(9_600, np.complex64), self.RATE_HZ, self.CENTRE_HZ, T0)
        eventually(lambda: run.why == "the band plan names none of its channels")
        self.assertEqual(run.state, "waiting")

    def test_listens_to_the_vfo_taken_as_a_dial(self) -> None:
        run = self.run_on({"listen": "vfo"}, lambda: ())
        samples, start_s = self.span()
        self.feed(run, samples, start_s, vfo_hz=DIAL_HZ)
        self.assertEqual({message["fields"]["dial_hz"] for message in run.results.since(0)[1]}, {DIAL_HZ})


if __name__ == "__main__":
    unittest.main()
