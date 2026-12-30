#!/usr/bin/env python3
"""Measure the plugins' decoders on synthetic samples: docs/design/plugins.md,
Tests, and spike 11 of scoping.md. ADS-B's decoding core
(radiolack/plugins/mode_s.py) is the first, measured by default; each
plugin's spike adds its own measure, which ``--plugin`` chooses: APRS's,
SSTV's, the ISM sensors', AIS's, the pagers', FLEX's, Meteor-M's, FT8 and
WSPR's, FT4's, LoRa's, NAVTEX's, the weather fax's, ACARS's and VDL Mode 2's
follow ADS-B's below.

The scene is the test modulator's (tests/mode_s_modulator.py, loaded from
its file): a busy sky of ``--frames-per-s`` frames a second on average,
1,000 by default, arriving at random and overlapping as they come:
extended squitters (DF 17, and some DF 18), acquisition squitters (DF 11),
and the surveillance replies that the decoder sets aside (DF 4, 5, 20 and
21), from fictitious aircraft, at 6 to 30 dB over the noise (the pulses'
power over the noise's, at the sample rate), their carriers' phases and
frequencies spread. Each sample is the signal averaged over its time, as a
receiver whose band is its sample rate would give it. The measure answers
the spike's three questions, each against its rule as the owner settled it
on 2026-12-04, after the first measure (scoping.md, spike 11):

1. Processor time. The decoder, a ``FrameFinder`` that corrects one bit
   within the limits its docstring gives, takes the scene in the engine's
   blocks, 1/30 s of samples, at each rate, back to back and then paced,
   one block every 1/30 s as a receiver delivers them, as
   tools/measure_rates.py does: the processor time of this thread
   (``time.thread_time_ns``) per second of signal, as a percentage of one
   core. The rule: back to back at 2.4 MS/s, the work, under 20%; paced,
   what a system monitor shows on a processor that slows down between
   blocks, tells whether each block fits its period.
2. Frames found. Each frame of a format that the decoder accepts, DF 11,
   17 and 18, alone in the air, no other frame overlapping it, counts as
   found when a frame returned carries its bytes and starts within a
   microsecond of it: without correction, and with one bit corrected.
   The rule: at 2.4 MS/s, 95% of those 15 dB above the noise or more;
   12 dB was out of reach there, a half bit spanning 1.2 samples.
   Those that another frame overlaps are counted apart.
3. Frames not sent. No frame returned may carry bytes that no frame sent
   within a microsecond of it carries, over the whole measure.

Back to back, each run decodes a scene of its own, its seed the seed plus
the run's number, over ``--warmup-s`` not timed then ``--seconds`` timed,
and checks every frame returned. Paced, it decodes a second of that scene,
made beforehand, again and again, so that nothing but the decoding runs
between the blocks, and checks nothing: its figures depend on the
processor's governor and the computer's other work, as
tools/measure_rates.py explains, and show whether a block fits its period.

Like Radiolack's own processes, the tool has the allocator keep the memory
its blocks free (radiolack/allocator.py).

``--plugin aprs`` measures APRS's decoding (radiolack/plugins/afsk.py and
ax25.py; docs/design/plugins.md, APRS, Its spike) on the packets of its
test modulator (tests/afsk_modulator.py, loaded from its file):
fictitious stations' packets, one after another with quiet between them,
sent as FM with 3 kHz of peak deviation by transmitters with and without
pre-emphasis, at C/N from 6 to 20 dB in 12.5 kHz, their carriers within
1 kHz of the channel's centre, over white noise, at 48 kS/s, the rate of
Radiolack's NFM channel. Each run, ``--packets`` of them, its seed the
seed plus the run's number, goes three ways, as the plugin may listen: on
its channel, the core's channel filter down to 24 kS/s, then the plugin's
FM discriminator; and through Radiolack's NFM demodulator
(radiolack/demod.py), as the VFO's audio, with the squelch open and with
the automatic squelch, which the measure tells the noise's true density.
The measure answers the spike's four questions, each against the rule
proposed with the design (2026-12-06):

1. Processor time, back to back, as a percentage of one core per second
   of signal: from the VFO's audio, the demodulator alone, under 5%; from
   its channel, the channel's filter on the receiver's samples at 2.4 MS/s
   included, under 10%. ``--seconds`` of the scene, each run.
2. Packets found: at least 95% of those at 12 dB, from either kind of
   transmitter, on its channel and from the VFO with the automatic
   squelch. A packet is found when one returned carries its addresses and
   information. Each run sends as many again at 3.5 kHz off, the ISS's
   Doppler at most, which the measure reports without a rule.
3. Packets not sent: none returned that no packet sent carries, over the
   whole measure and over ``--noise-s`` of noise alone, on its channel
   and from the VFO with the squelch open.
4. The squelch: from the VFO with the automatic squelch, at least 90% of
   what its channel finds at 12 dB.

``--plugin sstv`` measures SSTV's decoding (radiolack/plugins/sstv.py;
docs/design/plugins.md, SSTV's spike), as its section below describes.

``--plugin ism`` measures the ISM sensors' chain (radiolack/plugins/
pulses.py and its protocols; docs/design/plugins.md, ISM's spike) on
the frames of its test modulator (tests/ism_modulator.py, loaded from
its file), at C/N from 6 to 20 dB in the channel's width, their
carriers within 100 kHz of its centre, over white noise, on the
sensors' channel, 250 kHz at 250 kS/s, and on Wireless M-Bus's, 1 MHz
at 1 MS/s. ``--protocols`` chooses the protocols ticked and the codings
sent for them:

- ``default``, by default: the protocols ticked by default, as the
  plugin ships, the tyres' and the meters' unticked, and every coding
  that the test modulator writes for them, each a transmission of which
  names one of them. Those that the sensors' channel takes are sent
  there, the others, Wireless M-Bus's, on its channel: none while no
  meter is ticked, that channel then measured on its busy scene alone,
  though the plugin, set to Automatic, then takes the sensors' channel.
- ``spike``: the spike's measure, its protocols and five codings, a
  remote's OOK by pulse width (EV1527), a probe's by pulse position
  (Nexus), a weather station's OOK Manchester (Oregon Scientific v3), a
  tyre's FSK Manchester (Renault) and a meter's Wireless M-Bus T1, the
  sensors' four on their channel and the meter's on Wireless M-Bus's.
- ``all``: every protocol ticked, and every coding that the test
  modulator writes, shared between the channels as with ``default``.

The busy scene sends those of the sensors' channel on both channels, and
Wireless M-Bus's beside them on its own. The measure answers the spike's
three questions, each against its rule as the owner set it on
2026-12-14, before the measure of the spike's protocols, whatever the
protocols chosen:

1. Processor time, back to back, as a percentage of one core per second
   of signal, the core's channel filter from 2.4 MS/s included, on the
   busy scene, 20 transmissions a second, ``--seconds`` each run:
   under 10% on the sensors' channel and under 20% on Wireless M-Bus's.
2. Frames found: at least 95% of each coding's frames at 10 dB, each run
   ``--frames`` of each coding at each C/N, one after another; and two
   sensors sending at once at different frequencies, ``--pairs`` pairs
   at 10 dB each run, both decoded in 95% of the pairs. A frame is found
   when one returned carries its bytes, from its start to its end.
3. Frames not sent: none returned that no transmission on the air then
   carries, over the whole measure and over ``--noise-s`` of noise alone
   on each channel, the remotes and Nexus's probes, which have no check,
   included.

``--plugin ais`` measures AIS's decoding (radiolack/plugins/gmsk.py and
ais_link.py; docs/design/plugins.md, AIS's spike) on the messages of its
test modulator (tests/ais_modulator.py, loaded from its file):
fictitious vessels' class A and class B positions and static data on
AIS 1 and AIS 2 at once, at C/N from 6 to 20 dB in 25 kHz, their
carriers within 1 kHz of their channel's and their clocks within
50 ppm, over white noise, the span's channel 80 kHz wide at 144 kS/s,
centred between the two. Each measure runs three configurations: the FM
discriminator's sampling phases alone, the coherent demodulation's
alone, and both. The measure answers the spike's three questions, each
against its rule as the owner set it on 2026-12-15, before the measure:

1. Processor time, back to back, as a percentage of one core per second
   of signal, the core's channel filter from 2.4 MS/s included, on a busy
   scene of 40 messages a second across both channels, ``--seconds``
   each run: under 10% for the configuration kept, both demodulations
   when the coherent one reaches 95% of the messages at least 1 dB
   lower than the discriminator and both stay under 10%, the
   discriminator alone otherwise.
2. Messages found: at least 95% of each channel's messages at 12 dB with
   the configuration kept, each run ``--messages`` at each C/N on each
   channel. A message is found when one returned carries its data, from
   its start to its end.
3. Messages not sent: none returned that no transmission on the air
   then carries, over the whole measure and over ``--noise-s`` of noise
   alone.

``--plugin pagers`` measures POCSAG's decoding (radiolack/plugins/
pocsag.py; docs/design/plugins.md, Pagers' spike) on the pages of its
test modulator (tests/pocsag_modulator.py, loaded from its file):
fictitious addresses' pages, numeric, alphanumeric and tone-only, at 512,
1200 and 2400 bauds, in both polarities, at C/N from 6 to 20 dB in
12.5 kHz, their carriers within 2.5 kHz of the channel's centre and their
clocks within 50 ppm, over white noise, through the core's channel
filter, 17 kHz wide at 38.4 kS/s. Each measure runs three
configurations, a codeword corrected of no bit, of one at most and of
two at most. The measure answers the spike's three questions, each
against its rule as the owner set it on 2026-12-17, before the measure:

1. Processor time, back to back, as a percentage of one core per second
   of signal, the three rates and both polarities at once, the core's
   channel filter from 2.4 MS/s included, on a busy channel, one
   transmission after another, ``--seconds`` each run: under 10%.
2. Pages found: at least 95% of each rate's pages at 12 dB with the
   configuration kept, each run ``--pages`` at each C/N at each rate. A
   page is found when one returned carries its address, function and
   message, at its rate and in its polarity, while its transmission is
   on the air.
3. Pages not sent: none returned that no transmission on the air then
   carries, over the whole measure and over ``--noise-s`` of noise
   alone. The configuration kept is the one that corrects the most bits
   among those that pass.

``--plugin flex`` measures FLEX's decoding (radiolack/plugins/flex.py;
docs/design/plugins.md, FLEX in Pagers) on the messages of its test
modulator (tests/flex_modulator.py, loaded from its file): fictitious
capcodes' messages, alphanumeric, numeric, short, tone-only, binary, in
fragments and to groups, at 1600 and 3200 bit/s in 2-FSK and 3200 and
6400 bit/s in 4-FSK, in both polarities, at C/N from 6 to 24 dB in
12.5 kHz, their carriers within 2.5 kHz of the channel's centre and their
clocks within 50 ppm, over white noise, through Pagers' channel. Each
measure runs three configurations, a codeword corrected of no bit, of one
at most and of two at most. The measure answers the spike's three
questions, each against its rule as the owner set it on 2026-12-18,
before the measure:

1. Processor time, back to back, as a percentage of one core per second
   of signal, POCSAG's receiver and FLEX's together, the core's channel
   filter from 2.4 MS/s included, on a busy channel, ``--seconds`` each
   run: under 10%.
2. Messages found: at least 95% of each mode's messages at 12 dB in
   2-FSK and 18 dB in 4-FSK with the configuration kept, each run
   ``--messages`` at each C/N in each mode. A message is found when one
   returned carries its capcodes, type and text, in its mode, while its
   transmission is on the air.
3. Messages not sent: none returned that no transmission on the air then
   carries, over the whole measure and over ``--noise-s`` of noise
   alone; a group's message returned to some of its capcodes alone, the
   short instructions to the others lost, its text whole, counted apart.
   The configuration kept is the one that corrects the most bits among
   those that pass. Nor any page returned by POCSAG's receiver, which
   Pagers runs beside FLEX's, on the same scenes.

``--plugin meteor`` measures Meteor-M's LRPT decoding (radiolack/plugins/
lrpt_demod.py, ccsds.py, lrpt.py and msumr.py; docs/design/plugins.md,
Meteor-M's spike) on the passes of its test modulator
(tests/lrpt_modulator.py, loaded from its file): a test picture's three
channels, differentially coded, in the 72k and 80k modes, ``--seconds``
of frames around a pass's highest point with its Doppler, the carrier
within 1.5 kHz of the channel's centre and the clock 50 ppm off, at C/N
from 2 to 10 dB in 150 kHz over white noise, the channel at 150 kS/s.
The measure answers the spike's three questions, each against its rule
as the owner set it on 2026-12-19, before the measure, the first's
receiver rate as the owner chose it after:

1. Processor time: recording the channel, the core's channel filter from
   the receiver reserved at 1.024 MS/s and the file's writes, under 5% of
   one core, its figure from 2.4 MS/s given too; and a 12-minute pass
   decoded, the mode and coding chosen first, within 12 minutes of one
   core.
2. Lines found: at least 95% of the image's lines at 4 dB, in each mode;
   a line is found when its whole strip came and differs from the one
   sent by 2 at most.
3. Nothing returned over ``--noise-s`` of noise alone in each mode, with
   and without the differential coding: no frame corrected, no image
   packet read.

``--plugin ft8`` measures FT8's and WSPR's decoding (radiolack/plugins/
ft8.py, ft8_ldpc.py, ft8_message.py and wspr.py; docs/design/plugins.md,
FT8 and WSPR's spike) on the messages of its test modulator
(tests/ft8_modulator.py, loaded from its file): fictitious stations'
messages at audio frequencies spread over a USB channel's audio, the
clock 2 s off, over white noise at an SNR in 2,500 Hz. The measure
answers the spike's three questions, each against its rule as the owner
set it on 2026-12-20, before the measure:

1. Processor time: a busy FT8 slot of 50 stations decoded within 5 s of
   one core, a busy WSPR two minutes of 20 beacons within 30 s, and a
   band's channel, the core's filter from 2.4 MS/s into USB's audio at
   12 kS/s, under 8% of one core.
2. Messages found: at least 90% of FT8's at -17 dB and of WSPR's at
   -25 dB, the clock 2 s off.
3. Nothing returned over ``--noise-s`` of noise alone in each mode.

``--plugin ft4`` measures FT4's decoding (radiolack/plugins/ft4.py, on
ft8.py's decoder; docs/design/plugins.md, FT4's spike) on the test
modulator's FT4 messages likewise, the clock 1 s off, against the rules
that the owner set on 2026-12-21, before the measure:

1. Processor time: a busy FT4 slot of 50 stations decoded within 2.5 s
   of one core, a third of its 7.5 s as FT8's rule is of its 15 s; its
   channel is FT8's, whose cost ``--plugin ft8`` measures.
2. Messages found: at least 90% at -13 dB, the clock 1 s off.
3. Nothing returned over ``--noise-s`` of noise alone.

``--plugin lora`` measures LoRa's demodulation (radiolack/plugins/lora_phy.py
and lora_coding.py; docs/design/plugins.md, LoRa's spike) on the test
modulator's frames (tests/lora_modulator.py), against the rules that the
owner set on 2026-12-23, before the measure:

1. Processor time: from 2.4 MS/s, back to back, the channels' filters
   included, one LoRa APRS channel, spreading factors 7 to 12 at once,
   under 12% of one core, and six channels under 50%: three of LoRaWAN's,
   where reversed chirps are sought too, one of Meshtastic's, 250 kHz
   wide, LoRa APRS's and the free one at 125 kHz. The six share one
   transform (dsp.FilterBank). Each channel is busy, half its time on the
   air on average at one spreading factor or another; the same six quiet
   are timed too, apart from the rules.
2. Frames found: at each spreading factor, 90% at 1 dB above the SNR that
   the SX1276's datasheet gives its demodulator, senders 10 ppm off.
3. Nothing returned that was not sent, over the whole measure and
   ``--noise-s`` of noise alone, both ways of the chirps sought.

``--plugin navtex`` measures NAVTEX's decoding (radiolack/plugins/navtex.py;
docs/design/plugins.md, NAVTEX's spike) on the broadcasts of its test
modulator (tests/navtex_modulator.py, loaded from its file): fictitious
messages, one to three in a broadcast, at SNRs in 500 Hz from -2 to 10 dB
over white noise, each carrier within 50 Hz of the channel's frequency and
each clock 30 ppm off, early or late, against the rules that the owner set
on 2026-12-27, before the measure:

1. Processor time: from 2.4 MS/s, back to back, the channels' filters
   included, four channels at once, each busy, under 20% of one core. The
   four share one transform (dsp.FilterBank).
2. Characters right: at least 99% at 3 dB, and 95% of the messages with
   their identity. A character is one of a text as sent, its line ends
   included, compared with the one that a message returned shows at its
   time.
3. Nothing invented: no message returned that was not sent, over the whole
   measure and ``--noise-s`` of noise alone; and under one character in a
   thousand shown wrong without being marked, over every level, one read
   in the wrong case, a shift before it lost, counted as wrong.

``--plugin fax`` measures the weather fax's decoding
(radiolack/plugins/fax.py; docs/design/plugins.md, The fax's spike) on the
charts of its test modulator (tests/fax_modulator.py, loaded from its
file): made-up charts, their SNR in 3 kHz over white noise, each carrier
within 50 Hz of the channel's centre and each clock 30 ppm off, against the
rules that the owner set on 2026-12-27, before the measure:

1. Processor time: from 2.4 MS/s, back to back, the channel's filter
   included, a chart being received takes under 10% of one core.
2. Charts framed: at 3 dB, 95% of short charts of every speed, index and
   phasing are started by their tone at the right speed and index, framed
   within 5 points of 1,810, and ended by their tone.
3. The image: on charts of ten minutes, 95% of the black points and 95% of
   the white ones right at 10 dB, each on its side of the middle grey, a
   point received compared with what the station sent during it, and left
   out where that was two greys; each grey within 2% of the scale on
   average at 20 dB; and, straightened by the clock's error, the last lines
   within one point of the first ones. The points of the chart straightened
   and shifted are compared one for one with those sent too, apart from the
   rule: half a point aside, which nobody sees, turns a stroke's edges.
4. Charts joined late: at 10 dB, 95% are kept, shown within 30 s and marked
   incomplete.
5. Nothing invented: no chart over ``--noise-s`` of noise alone, nor over
   as long of a station's carrier at rest, black, grey and white in turn,
   and no chart returned that was not sent, nor any in two, over the whole
   measure.

``--plugin acars`` measures classic ACARS's decoding
(radiolack/plugins/acars_link.py; docs/design/plugins.md, ACARS's spike) on
the blocks of its test modulator (tests/acars_modulator.py, loaded from its
file): fictitious aircraft's, their texts of none to 220 characters, their
carriers within 1 kHz of the channel's centre, their clocks within 100 ppm
and their modulation depths from 60 to 90%, at C/N of the carrier in 25 kHz
from 2 to 16 dB over white noise, against the rules set with the owner
on 2026-12-28, before the measure:

1. Processor time: from 2.4 MS/s, back to back, the channels' filters
   included, five channels at once, a region's four and the free one, each
   busy, under 20% of one core. The five share one transform
   (dsp.FilterBank).
2. Blocks found: at least 95% at 8 dB.
3. Wrong bits put right in a block: of none, one and two at most, the most
   that return nothing that was not sent.
4. Nothing invented: no block returned that was not sent, over the whole
   measure and ``--noise-s`` of noise alone.

``--plugin vdl2`` measures VDL Mode 2's decoding, ACARS's second carrier
(radiolack/plugins/vdl2_link.py; docs/design/plugins.md, VDL Mode 2's
spike) on the bursts of its test modulator (tests/vdl2_modulator.py, loaded
from its file): fictitious aircraft's ACARS messages, their texts of none to
220 characters, their carriers within 1 kHz of the channel's centre and
their clocks within 50 ppm, at C/N of the burst in 25 kHz from 10 to 20 dB
over white noise, against the rules set with the owner on 2026-12-30, before
the measure:

1. Processor time: from 2.4 MS/s, back to back, the channels' filters
   included, six channels next to each other, each busy, under 25% of one
   core. The six share one transform (dsp.FilterBank).
2. Messages found: at least 95% at 16 dB.
3. Nothing invented: no message returned that was not sent, over the whole
   measure and ``--noise-s`` of noise alone.

It needs no receiver and no network, and runs from a checkout of the
repository; the Debian package does not install it.
"""

from __future__ import annotations

import argparse
import bisect
import importlib.util
import math
import os
import platform
import statistics
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import Any, TextIO

import numpy as np

REPOSITORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY / "src"))
from radiolack.allocator import keep_freed_memory  # noqa: E402
from radiolack.demod import (AUDIO_HIGH_PASS_HZ, CHANNEL_RATE_HZ, MODE_BANDWIDTHS_HZ, SQUELCH_RANGE_DB,  # noqa: E402
                              Demodulator, DemodSettings)
from radiolack.dsp import FftFilter, FilterBank, shaped  # noqa: E402
from radiolack.plugins import (acars_link, afsk, ais_link, ax25, ccsds, fax, flex, ft4, ft8, gmsk, ism,  # noqa: E402
                                ism_meters, ism_remotes, ism_rtl433_nexus, ism_rtl433_tpms_renault, ism_weather,
                                lora_phy, lrpt, lrpt_demod, msumr, navtex, pocsag, pulses, sstv, vdl2_link, wspr)
from radiolack.plugins.core import ChannelInput, _Channel  # noqa: E402
from radiolack.plugins.mode_s import Activity, Frame, FrameFinder  # noqa: E402
from radiolack.radio import FRAME_RATE  # noqa: E402
from radiolack.spectrum import FFT_SIZE  # noqa: E402

MODULATOR = REPOSITORY / "tests" / "mode_s_modulator.py"
AFSK_MODULATOR = REPOSITORY / "tests" / "afsk_modulator.py"
SSTV_MODULATOR = REPOSITORY / "tests" / "sstv_modulator.py"
ISM_MODULATOR = REPOSITORY / "tests" / "ism_modulator.py"
AIS_MODULATOR = REPOSITORY / "tests" / "ais_modulator.py"
PAGERS_MODULATOR = REPOSITORY / "tests" / "pocsag_modulator.py"
FLEX_MODULATOR = REPOSITORY / "tests" / "flex_modulator.py"
LRPT_MODULATOR = REPOSITORY / "tests" / "lrpt_modulator.py"
FT8_MODULATOR = REPOSITORY / "tests" / "ft8_modulator.py"
LORA_MODULATOR = REPOSITORY / "tests" / "lora_modulator.py"
NAVTEX_MODULATOR = REPOSITORY / "tests" / "navtex_modulator.py"
FAX_MODULATOR = REPOSITORY / "tests" / "fax_modulator.py"
ACARS_MODULATOR = REPOSITORY / "tests" / "acars_modulator.py"
VDL2_MODULATOR = REPOSITORY / "tests" / "vdl2_modulator.py"
RATES_HZ = (2_000_000.0, 2_400_000.0, 3_200_000.0)
RULE_RATE_HZ = 2_400_000.0
LIMIT_PCT = 20.0            # rule 1: of one core, back to back at 2.4 MS/s
FOUND_PCT = 95.0            # rule 2: of the frames alone in the air,
FOUND_DB = 15.0             # this far above the noise or more
FRAMES_PER_S = 1000.0
MATCH_US = 1.0              # a frame returned is one sent with its bytes, starting this close
DECODED = (11, 17, 18)      # the formats that the decoder accepts
EXIT_DONE = 0
EXIT_FAILED = 1
EXIT_INTERRUPTED = 130


def load_modulator(path: Path = MODULATOR, name: str = "mode_s_modulator") -> ModuleType:
    """A test modulator, from its file, without the tests' package,
    whose start sets up the environment of a test run."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module          # where its dataclasses look themselves up
    spec.loader.exec_module(module)
    return module


modulator = load_modulator()
afsk_modulator = load_modulator(AFSK_MODULATOR, "afsk_modulator")
sstv_modulator = load_modulator(SSTV_MODULATOR, "sstv_modulator")
ism_modulator = load_modulator(ISM_MODULATOR, "ism_modulator")
ais_modulator = load_modulator(AIS_MODULATOR, "ais_modulator")
pagers_modulator = load_modulator(PAGERS_MODULATOR, "pocsag_modulator")
flex_modulator = load_modulator(FLEX_MODULATOR, "flex_modulator")
lrpt_modulator = load_modulator(LRPT_MODULATOR, "lrpt_modulator")
ft8_modulator = load_modulator(FT8_MODULATOR, "ft8_modulator")
lora_modulator = load_modulator(LORA_MODULATOR, "lora_modulator")
navtex_modulator = load_modulator(NAVTEX_MODULATOR, "navtex_modulator")
fax_modulator = load_modulator(FAX_MODULATOR, "fax_modulator")
acars_modulator = load_modulator(ACARS_MODULATOR, "acars_modulator")
vdl2_modulator = load_modulator(VDL2_MODULATOR, "vdl2_modulator")


def block_size(rate_hz: float) -> int:
    """The engine's block at this rate (radio.Radio.run)."""
    return max(FFT_SIZE, round(rate_hz / FRAME_RATE))


def correcting(rate_hz: float) -> FrameFinder:
    """The decoder measured: a finder that corrects one bit."""
    return FrameFinder(rate_hz, correct=True)


@dataclass
class Tally:
    """What the frames returned at one rate tell, over every run: for each
    level, the frames sent in a format that the decoder accepts, alone in
    the air or overlapped, and those found, without correction or with it;
    the frames returned that no frame sent carries, without correction and
    with it; those returned twice; all those returned."""

    alone: Counter = field(default_factory=Counter)
    alone_exact: Counter = field(default_factory=Counter)
    alone_found: Counter = field(default_factory=Counter)
    overlapped: Counter = field(default_factory=Counter)
    overlapped_found: Counter = field(default_factory=Counter)
    not_sent: int = 0
    not_sent_corrected: int = 0
    twice: int = 0
    returned: int = 0
    corrected: int = 0

    def add(self, scene: Any, frames: Sequence[Frame]) -> None:
        """Check the frames returned for a scene against those it sent."""
        rate_hz = scene.rate_hz
        sent = scene.frames
        starts = [each.start for each in sent]
        tolerance = MATCH_US * rate_hz / 1e6
        found: dict[int, Frame] = {}
        for frame in frames:
            self.returned += 1
            self.corrected += frame.corrected
            low = bisect.bisect_left(starts, frame.start - tolerance)
            high = bisect.bisect_right(starts, frame.start + tolerance)
            hit = next((index for index in range(low, high) if sent[index].data == frame.data), None)
            if hit is None:
                self.not_sent_corrected += frame.corrected
                self.not_sent += not frame.corrected
            elif hit in found:
                self.twice += 1
            else:
                found[hit] = frame
        ends = [each.start + each.duration(rate_hz) for each in sent]
        latest_end = -math.inf
        for index, each in enumerate(sent):
            alone = latest_end <= each.start and (index + 1 == len(sent) or starts[index + 1] >= ends[index])
            latest_end = max(latest_end, ends[index])
            if each.downlink_format not in DECODED:
                continue
            frame = found.get(index)
            if alone:
                self.alone[each.level_db] += 1
                self.alone_found[each.level_db] += frame is not None
                self.alone_exact[each.level_db] += frame is not None and not frame.corrected
            else:
                self.overlapped[each.level_db] += 1
                self.overlapped_found[each.level_db] += frame is not None


@dataclass
class Run:
    """A run back to back: at each rate, the timed seconds of signal and
    the processor time over them; the load average at its end."""

    seconds: dict[float, float]
    cpu_ns: dict[float, int]
    load: str

    def percent(self, rate_hz: float) -> float:
        return self.cpu_ns[rate_hz] / 1e9 / self.seconds[rate_hz] * 100


def measure(rates_hz: Sequence[float], seconds: float, warmup_s: float, frames_per_s: float, seed: int,
            tallies: dict[float, Tally], activity: dict[float, list[Activity]],
            progress: Callable[[str], None] = lambda line: None) -> Run:
    """One run back to back at each rate, its frames checked."""
    timed_s: dict[float, float] = {}
    cpu: dict[float, int] = {}
    for rate in rates_hz:
        size = block_size(rate)
        warmup = math.ceil(warmup_s * FRAME_RATE)
        timed = max(1, round(seconds * FRAME_RATE))
        scene = modulator.busy_sky(rate, (warmup + timed) * size / rate, frames_per_s, seed)
        finder = correcting(rate)
        frames: list[Frame] = []
        spent = 0
        for index in range(warmup + timed):
            samples = scene.block(index * size, size)
            started = time.thread_time_ns()
            frames += finder.process(samples)
            if index >= warmup:
                spent += time.thread_time_ns() - started
        timed_s[rate] = timed * size / rate
        cpu[rate] = spent
        tallies[rate].add(scene, frames)
        activity[rate].append(finder.activity)
        progress(f"  {megas(rate)} MS/s back to back: {len(frames)} frames")
    return Run(timed_s, cpu, load())


@dataclass
class Paced:
    """One rate's blocks decoded at a receiver's pace."""

    period_s: float                 # a block's time at the rate
    cpu_ns: int = 0                 # the decoding thread's processor time
    took_s: list[float] = field(default_factory=list)      # each block's time on the wall clock

    def add(self, cpu_ns: int, took_s: float) -> None:
        self.cpu_ns += cpu_ns
        self.took_s.append(took_s)

    @property
    def blocks(self) -> int:
        return len(self.took_s)

    @property
    def percent(self) -> float:
        """The processor time per second of signal, in % of one core."""
        return self.cpu_ns / 1e9 / max(self.blocks * self.period_s, 1e-9) * 100

    @property
    def over(self) -> int:
        """The blocks that took longer than their period."""
        return sum(took > self.period_s for took in self.took_s)


@dataclass
class PacedRun:
    rates: dict[float, Paced]
    load: str                       # the load average at the paced measure's end


def measure_paced(rates_hz: Sequence[float], seconds: float, warmup_s: float, frames_per_s: float, seed: int,
                  clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                  decoder: Callable[[float], Any] = correcting,
                  progress: Callable[[str], None] = lambda line: None) -> PacedRun:
    """Each rate in turn, its blocks decoded one every period, as a
    receiver delivers them: block ``index`` once the receiver has delivered
    it, a period after the one before, or at once when the decoding is
    late. The blocks are a second of the scene, made beforehand and
    decoded again in turn."""
    warmup = math.ceil(warmup_s * FRAME_RATE)
    timed = max(1, round(seconds * FRAME_RATE))
    results: dict[float, Paced] = {}
    for rate in rates_hz:
        size = block_size(rate)
        count = round(FRAME_RATE)
        scene = modulator.busy_sky(rate, count * size / rate, frames_per_s, seed)
        blocks = [scene.block(index * size, size) for index in range(count)]
        finder = decoder(rate)
        paced = Paced(size / rate)
        started = clock()
        for index in range(warmup + timed):
            wait = started + (index + 1) * paced.period_s - clock()
            if wait > 0:
                sleep(wait)
            began = clock()
            cpu_started = time.thread_time_ns()
            finder.process(blocks[index % count])
            spent = time.thread_time_ns() - cpu_started
            took = clock() - began
            if index >= warmup:
                paced.add(spent, took)
        results[rate] = paced
        progress(f"  {megas(rate)} MS/s paced")
    return PacedRun(results, load())


def processor() -> str:
    """The processor's model, as the system names it."""
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as cpuinfo:
            for line in cpuinfo:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def load() -> str:
    try:
        return " ".join(f"{value:.2f}" for value in os.getloadavg())
    except OSError:
        return "unknown"


def spread(values: Sequence[float]) -> str:
    return f"{statistics.median(values):.1f} ({min(values):.1f} to {max(values):.1f})"


def megas(rate_hz: float) -> str:
    return f"{rate_hz / 1e6:g}"


def share(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "none sent"


def verdicts(runs: Sequence[Run], paced_runs: Sequence[PacedRun], tallies: dict[float, Tally]) -> list[str]:
    """Each rule's outcome."""
    lines = []
    if RULE_RATE_HZ in tallies:
        work = statistics.median(run.percent(RULE_RATE_HZ) for run in runs)
        over = sum(run.rates[RULE_RATE_HZ].over for run in paced_runs)
        blocks = sum(run.rates[RULE_RATE_HZ].blocks for run in paced_runs)
        lines.append(f"1. Processor time: back to back at {megas(RULE_RATE_HZ)} MS/s, {work:.1f}% of one core:"
                     f" {'within' if work < LIMIT_PCT else 'over'} the rule's {LIMIT_PCT:g}%; paced, {over} of"
                     f" {blocks} blocks took longer than their period.")
        tally = tallies[RULE_RATE_HZ]
        levels = [level for level in sorted(tally.alone) if level >= FOUND_DB]
        for name, found in (("without correction", tally.alone_exact), ("with one bit corrected", tally.alone_found)):
            lowest = min((100 * found[level] / tally.alone[level] for level in levels), default=0.0)
            passes = bool(levels) and lowest >= FOUND_PCT
            lines.append(f"2. Frames found {name}: at {megas(RULE_RATE_HZ)} MS/s, {lowest:.1f}% at least from"
                         f" {FOUND_DB:g} dB up: {'passes' if passes else 'fails'} the rule's {FOUND_PCT:g}%.")
    else:
        lines.append(f"1 and 2: not measured, the rules read {megas(RULE_RATE_HZ)} MS/s.")
    wrong = sum(tally.not_sent + tally.not_sent_corrected for tally in tallies.values())
    lines.append(f"3. Frames not sent: {wrong} over the whole measure: {'passes' if not wrong else 'fails'}"
                 " the rule, which allows none.")
    return lines


def report(runs: Sequence[Run], paced_runs: Sequence[PacedRun], tallies: dict[float, Tally],
           activity: dict[float, list[Activity]], options: argparse.Namespace, started: datetime,
           first_load: str) -> list[str]:
    """The tables and what they were measured on, in Markdown."""
    rates = options.rates
    kinds = ", ".join(f"{part * 100:g}% {name}" for name, part in modulator.KINDS)
    lines = [
        "# ADS-B's decoding core: processor time and frames found (spike 11)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {len(runs)} runs of {options.seconds:g} s of signal at each"
        f" rate, after {options.warmup_s:g} s not timed; seeds {options.seed} to {options.seed + len(runs) - 1}.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- The scene: {options.frames_per_s:g} frames a second on average, arriving at random and overlapping"
        f" as they come: {kinds}; from {modulator.AIRCRAFT} fictitious aircraft; at"
        f" {', '.join(f'{level:g}' for level in modulator.LEVELS_DB)} dB over the noise, in equal shares;"
        f" carriers within {modulator.OFFSET_HZ / 1e3:g} kHz of the receiver's. Each sample is the signal"
        " averaged over its time.",
        f"- The decoder: FrameFinder, one bit corrected; the engine's blocks, {FRAME_RATE:g} a second.",
        "",
        "## Verdicts",
        "",
        *verdicts(runs, paced_runs, tallies),
        "",
        "## Processor time",
        "",
        "Processor time of the decoding thread per second of signal, in % of one core: the median of the runs,"
        " then the lowest and the highest. Paced: the blocks' mean and longest time on the wall clock, and those"
        f" that took longer than their period, out of {sum(run.rates[rates[0]].blocks for run in paced_runs)}"
        " at each rate.",
        "",
        "| Rate (MS/s) | Back to back | Paced | Paced block, mean / longest (ms) | Over their period |",
        "| --- | --- | --- | --- | --- |",
    ]
    for rate in rates:
        took = [took for run in paced_runs for took in run.rates[rate].took_s]
        lines.append(f"| {megas(rate)} | {spread([run.percent(rate) for run in runs])}"
                     f" | {spread([run.rates[rate].percent for run in paced_runs])}"
                     f" | {statistics.fmean(took) * 1e3:.1f} / {max(took) * 1e3:.1f}"
                     f" | {sum(run.rates[rate].over for run in paced_runs)} |")
    lines += [
        "",
        "## Frames found",
        "",
        f"Frames in the formats that the decoder accepts (DF {', '.join(map(str, DECODED))}), at each level over"
        " the noise: alone in the air, and found without correction or with one bit corrected; then overlapped"
        f" by another frame, and found. A frame is found when one returned carries its bytes, starting within"
        f" {MATCH_US:g} us of it.",
        "",
        "| Rate (MS/s) | Level (dB) | Alone | Found | With correction | Overlapped | Found |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for rate in rates:
        tally = tallies[rate]
        for level in sorted(set(tally.alone) | set(tally.overlapped)):
            lines.append(f"| {megas(rate)} | {level:g} | {tally.alone[level]}"
                         f" | {share(tally.alone_exact[level], tally.alone[level])}"
                         f" | {share(tally.alone_found[level], tally.alone[level])}"
                         f" | {tally.overlapped[level]}"
                         f" | {share(tally.overlapped_found[level], tally.overlapped[level])} |")
    lines += [
        "",
        "## Frames returned",
        "",
        "| Rate (MS/s) | Returned | Corrected | Not sent | Not sent, corrected | Returned twice |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for rate in rates:
        tally = tallies[rate]
        lines.append(f"| {megas(rate)} | {tally.returned} | {tally.corrected} | {tally.not_sent}"
                     f" | {tally.not_sent_corrected} | {tally.twice} |")
    lines += [
        "",
        "## What the decoder did",
        "",
        "Back to back, per second of signal, the warm-up included: the starts that the coarse step kept, the"
        " runs of them placed, the frames whose bits were read, and those returned.",
        "",
        "| Rate (MS/s) | Starts | Runs | Read | Returned |",
        "| --- | --- | --- | --- | --- |",
    ]
    for rate in rates:
        seconds = sum(done.samples for done in activity[rate]) / rate
        lines.append(f"| {megas(rate)} | " + " | ".join(
            f"{sum(getattr(done, name) for done in activity[rate]) / seconds:.0f}"
            for name in ("starts", "runs", "read", "frames")) + " |")
    lines += [
        "",
        "Each run, % of one core, back to back then paced, and the load average at the end of each:",
        "",
        "| Run | " + " | ".join(f"{megas(rate)} MS/s" for rate in rates) + " | Load average |",
        "| --- | " + " | ".join("---" for _ in rates) + " | --- |",
    ]
    for number, (run, paced) in enumerate(zip(runs, paced_runs), 1):
        lines.append(f"| {number} | " + " | ".join(f"{run.percent(rate):.1f}, {paced.rates[rate].percent:.1f}"
                                                   for rate in rates) + f" | {run.load}, then {paced.load} |")
    return lines


# APRS (docs/design/plugins.md, APRS, Its spike) ------------------------------

APRS_RATE_HZ = CHANNEL_RATE_HZ      # the scene's rate: Radiolack's NFM channel's
APRS_BLOCK = round(APRS_RATE_HZ / FRAME_RATE)
CHANNEL_WIDTH_HZ = 12_500.0
WIDE_CHANNEL_HZ = 20_000.0          # a channel wide enough for the ISS's Doppler, measured beside
CHANNEL_SAMPLES_HZ = 24_000.0
RECEIVER_RATE_HZ = 2_400_000.0      # rule 1: the channel filtered from a receiver at this rate
VFO_LIMIT_PCT = 5.0                 # rule 1: of one core, from the VFO's audio
CHANNEL_LIMIT_PCT = 10.0            # and from its channel
PACKETS_FOUND_PCT = 95.0            # rule 2: of the packets
PACKETS_FOUND_DB = 12.0             # at this C/N
SQUELCH_PCT = 90.0                  # rule 4: of what its channel finds
FAR_OFFSET_HZ = 3_500.0
PACKETS = 60
NOISE_S = 3600.0
CHANNEL = "its channel"
WIDE = "its channel, 20 kHz wide"
VFO_OPEN = "the VFO, squelch open"
VFO_AUTOMATIC = "the VFO, automatic squelch"
WAYS = (CHANNEL, WIDE, VFO_OPEN, VFO_AUTOMATIC)


def carried(packet: ax25.Packet) -> tuple[Any, ...]:
    """What a packet carries, by which a packet returned is one sent."""
    return (str(packet.destination), str(packet.source),
            tuple((str(each), each.high) for each in packet.path), packet.information)


class Listener:
    """One way to listen, as the plugin may: on its channel, the core's
    filter, 12.5 kHz or 20 kHz wide, then the plugin's FM discriminator, or
    through Radiolack's NFM demodulator, the VFO on the channel's centre,
    with its squelch open or automatic, told the noise's density."""

    def __init__(self, way: str, rate_hz: float) -> None:
        self.way = way
        self.rate_hz = rate_hz
        self.demodulator = afsk.AfskDemodulator()
        if way in (CHANNEL, WIDE):
            width_hz = CHANNEL_WIDTH_HZ if way == CHANNEL else WIDE_CHANNEL_HZ
            self._channel = _Channel(ChannelInput(0.0, width_hz, CHANNEL_SAMPLES_HZ), 0.0, rate_hz, 1.0)
            self._fm = afsk.FmAudio(self._channel.rate_hz)
        else:
            self._vfo = Demodulator()
            self._settings = DemodSettings(frequency_hz=0.0, mode="NFM", squelch_auto=way == VFO_AUTOMATIC,
                                           squelch_db=SQUELCH_RANGE_DB[0])

    def audio(self, samples: np.ndarray) -> np.ndarray:
        """The audio at 12 kHz that the AFSK demodulator takes."""
        if self.way in (CHANNEL, WIDE):
            return self._fm.process(self._channel.filter.process(samples))
        _, pcm = self._vfo.process(samples, 0.0, self.rate_hz, self._settings, afsk_modulator.NOISE_DENSITY, True)
        assert pcm is not None
        return pcm.astype(np.float32) / 32768.0     # as the core gives a plugin the VFO's audio

    def process(self, samples: np.ndarray) -> list[ax25.Packet]:
        return self.demodulator.process(self.audio(samples))


@dataclass
class PacketTally:
    """What the packets returned one way tell, over every run: at each C/N
    and twist, the packets sent and those found; those returned, those
    that no packet sent carries, and those returned twice."""

    sent: Counter = field(default_factory=Counter)
    found: Counter = field(default_factory=Counter)
    returned: int = 0
    not_sent: int = 0
    twice: int = 0

    def add(self, scene: Any, packets: Sequence[ax25.Packet]) -> None:
        sent = {}
        for each in scene.transmissions:
            packet = ax25.parse(each.data[:-2])
            assert packet is not None, "the modulator sent a frame that is not APRS's"
            sent[carried(packet)] = each
        found = set()
        for packet in packets:
            self.returned += 1
            key = carried(packet)
            if key not in sent:
                self.not_sent += 1
            elif key in found:
                self.twice += 1
            else:
                found.add(key)
        for key, each in sent.items():
            cell = (each.level_db, round(each.twist_db, 1))
            self.sent[cell] += 1
            self.found[cell] += key in found

    def at(self, level_db: float, twist_db: float | None = None) -> tuple[int, int]:
        """The packets found and sent at a C/N, of one twist or of all."""
        cells = [cell for cell in self.sent if cell[0] == level_db and (twist_db is None or cell[1] == twist_db)]
        return sum(self.found[cell] for cell in cells), sum(self.sent[cell] for cell in cells)


def decode_scene(scene: Any, ways: Sequence[str], progress: Callable[[str], None] = lambda line: None,
                 name: str = "") -> dict[str, list[ax25.Packet]]:
    """The packets that each way returns over a whole scene, block after
    block of the engine's size."""
    listeners = {way: Listener(way, scene.rate_hz) for way in ways}
    packets: dict[str, list[ax25.Packet]] = {way: [] for way in ways}
    blocks = 0
    for start in range(0, scene.end, APRS_BLOCK):
        samples = scene.block(start, min(APRS_BLOCK, scene.end - start))
        for way, listener in listeners.items():
            packets[way] += listener.process(samples)
        blocks += 1
        if blocks % round(600 * FRAME_RATE) == 0:
            progress(f"  {name}: {start / scene.rate_hz / 60:.0f} min of signal")
    return packets


@dataclass
class AprsRun:
    """A run's processor time, in % of one core: from the VFO's audio and
    from its channel; the load average at its end."""

    vfo_pct: float
    channel_pct: float
    load: str


def time_vfo(seconds: float, seed: int) -> float:
    """The AFSK demodulator alone on the VFO's audio, the automatic
    squelch's, the audio made beforehand: % of one core."""
    count = round(seconds * APRS_RATE_HZ)
    scene = afsk_modulator.traffic(APRS_RATE_HZ, math.ceil(seconds) + 1, seed)
    listener = Listener(VFO_AUTOMATIC, APRS_RATE_HZ)
    audio = np.concatenate([listener.audio(scene.block(start, min(APRS_BLOCK, count - start)))
                            for start in range(0, count, APRS_BLOCK)])
    demodulator = afsk.AfskDemodulator()
    step = round(afsk.AUDIO_RATE_HZ / FRAME_RATE)
    spent = 0
    for start in range(0, len(audio), step):
        block = audio[start:start + step]
        began = time.thread_time_ns()
        demodulator.process(block)
        spent += time.thread_time_ns() - began
    return spent / 1e9 / (len(audio) / afsk.AUDIO_RATE_HZ) * 100


def time_channel(seconds: float, seed: int) -> float:
    """Its channel from a receiver's samples at 2.4 MS/s: the channel's
    filter, the FM discriminator and the AFSK demodulator, in the engine's
    blocks, the samples made beforehand each block: % of one core."""
    size = block_size(RECEIVER_RATE_HZ)
    blocks = max(1, round(seconds * FRAME_RATE))
    scene = afsk_modulator.traffic(RECEIVER_RATE_HZ, math.ceil(seconds) + 1, seed)
    listener = Listener(CHANNEL, RECEIVER_RATE_HZ)
    spent = 0
    for index in range(blocks):
        samples = scene.block(index * size, size)
        began = time.thread_time_ns()
        listener.process(samples)
        spent += time.thread_time_ns() - began
    return spent / 1e9 / (blocks * size / RECEIVER_RATE_HZ) * 100


@dataclass
class AprsMeasure:
    """Every run's figures, and each way's tallies: the packets near the
    channel's centre, those 3.5 kHz off, and the noise alone."""

    runs: list[AprsRun] = field(default_factory=list)
    near: dict[str, PacketTally] = field(default_factory=lambda: {way: PacketTally() for way in WAYS})
    far: dict[str, PacketTally] = field(default_factory=lambda: {way: PacketTally() for way in WAYS})
    noise: dict[str, PacketTally] = field(default_factory=dict)
    noise_s: float = 0.0


def measure_aprs(options: argparse.Namespace, progress: Callable[[str], None]) -> AprsMeasure:
    result = AprsMeasure()
    for number in range(options.runs):
        seed = options.seed + number
        progress(f"Run {number + 1} of {options.runs}")
        near = afsk_modulator.traffic(APRS_RATE_HZ, options.packets, seed)
        for way, packets in decode_scene(near, WAYS, progress, "near the centre").items():
            result.near[way].add(near, packets)
        far = afsk_modulator.traffic(APRS_RATE_HZ, options.packets, seed + 10_000, offset_hz=FAR_OFFSET_HZ,
                                     at_offset=True)
        for way, packets in decode_scene(far, WAYS, progress, "3.5 kHz off").items():
            result.far[way].add(far, packets)
        progress("  processor time")
        result.runs.append(AprsRun(time_vfo(options.seconds, seed), time_channel(options.seconds, seed), load()))
    progress(f"Noise alone, {options.noise_s:g} s")
    quiet = afsk_modulator.Scene(APRS_RATE_HZ, [], options.seed, round(options.noise_s * APRS_RATE_HZ))
    result.noise_s = quiet.end / APRS_RATE_HZ
    for way, packets in decode_scene(quiet, (CHANNEL, WIDE, VFO_OPEN), progress, "noise alone").items():
        tally = result.noise[way] = PacketTally()
        tally.add(quiet, packets)
    return result


def title(way: str) -> str:
    return way[0].upper() + way[1:]


def aprs_verdicts(result: AprsMeasure) -> list[str]:
    """Each rule's outcome."""
    vfo = statistics.median(run.vfo_pct for run in result.runs)
    channel = statistics.median(run.channel_pct for run in result.runs)
    within = vfo < VFO_LIMIT_PCT and channel < CHANNEL_LIMIT_PCT
    lines = [f"1. Processor time, back to back: {vfo:.2f}% of one core from the VFO's audio, {channel:.2f}% from"
             f" its channel at {megas(RECEIVER_RATE_HZ)} MS/s: {'within' if within else 'over'} the rule's"
             f" {VFO_LIMIT_PCT:g}% and {CHANNEL_LIMIT_PCT:g}%."]
    twists = sorted({cell[1] for tally in result.near.values() for cell in tally.sent})
    shares = []
    for way in (CHANNEL, VFO_AUTOMATIC):
        for twist in twists:
            found, sent = result.near[way].at(PACKETS_FOUND_DB, twist)
            shares.append(100 * found / sent if sent else 0.0)
    lowest = min(shares, default=0.0)
    lines.append(f"2. Packets found at {PACKETS_FOUND_DB:g} dB, on its channel and from the VFO with the automatic"
                 f" squelch, from either transmitter: {lowest:.1f}% at least:"
                 f" {'passes' if shares and lowest >= PACKETS_FOUND_PCT else 'fails'} the rule's"
                 f" {PACKETS_FOUND_PCT:g}%.")
    wrong = sum(tally.not_sent for group in (result.near, result.far, result.noise) for tally in group.values())
    lines.append(f"3. Packets not sent: {wrong} over the whole measure and {result.noise_s:g} s of noise alone:"
                 f" {'passes' if not wrong else 'fails'} the rule, which allows none.")
    channel_found, _ = result.near[CHANNEL].at(PACKETS_FOUND_DB)
    vfo_found, _ = result.near[VFO_AUTOMATIC].at(PACKETS_FOUND_DB)
    ratio = 100 * vfo_found / channel_found if channel_found else 0.0
    lines.append(f"4. The squelch: from the VFO with the automatic squelch, {ratio:.1f}% of what its channel finds at"
                 f" {PACKETS_FOUND_DB:g} dB: {'passes' if channel_found and ratio >= SQUELCH_PCT else 'fails'}"
                 f" the rule's {SQUELCH_PCT:g}%.")
    return lines


def aprs_report(result: AprsMeasure, options: argparse.Namespace, started: datetime, first_load: str) -> list[str]:
    """The tables and what they were measured on, in Markdown."""
    levels = ", ".join(f"{level:g}" for level in afsk_modulator.LEVELS_DB)
    twists = ", ".join(f"{twist:.1f}" for twist in afsk_modulator.TWISTS_DB)
    lines = [
        "# APRS's decoding: processor time and packets found (its spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {len(result.runs)} runs of {options.packets} packets near the"
        f" channel's centre and as many {FAR_OFFSET_HZ / 1e3:g} kHz off; seeds {options.seed} to"
        f" {options.seed + len(result.runs) - 1}; then {result.noise_s:g} s of noise alone.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- The scene: fictitious stations' packets, {afsk_modulator.PREAMBLE_FLAGS} flags before each, sent as FM"
        f" with {afsk_modulator.DEVIATION_HZ / 1e3:g} kHz of peak deviation, one after another with"
        f" {afsk_modulator.GAP_S[0]:g} to {afsk_modulator.GAP_S[1]:g} s of quiet between them; at C/N of"
        f" {levels} dB in {afsk_modulator.NOISE_BANDWIDTH_HZ / 1e3:g} kHz, and with the space tone {twists} dB"
        f" above the mark (a flat transmitter, and one that pre-emphasises), in turn; carriers within"
        f" {afsk_modulator.OFFSET_HZ / 1e3:g} kHz of the channel's centre; {APRS_RATE_HZ / 1e3:g} kS/s.",
        f"- The ways to listen: {CHANNEL}, {CHANNEL_WIDTH_HZ / 1e3:g} kHz at {CHANNEL_SAMPLES_HZ / 1e3:g} kS/s"
        f" then the plugin's FM discriminator, and beside it {WIDE_CHANNEL_HZ / 1e3:g} kHz wide, for the ISS's"
        " Doppler; Radiolack's NFM demodulator, the VFO's audio, with the squelch"
        " open or automatic. The AFSK demodulator at 12 kHz.",
        "",
        "## Verdicts",
        "",
        *aprs_verdicts(result),
        "",
        "## Processor time",
        "",
        f"Back to back, in % of one core per second of signal: the AFSK demodulator on the VFO's audio, and its"
        f" channel from {megas(RECEIVER_RATE_HZ)} MS/s, the channel's filter and the discriminator included;"
        f" {options.seconds:g} s each run.",
        "",
        "| Run | From the VFO's audio | From its channel | Load average |",
        "| --- | --- | --- | --- |",
    ]
    for number, run in enumerate(result.runs, 1):
        lines.append(f"| {number} | {run.vfo_pct:.2f} | {run.channel_pct:.2f} | {run.load} |")
    lines += [
        "",
        "## Packets found",
        "",
        "Near the channel's centre: at each C/N and twist, the packets sent, then those found each way.",
        "",
        "| C/N (dB) | Twist (dB) | Sent | " + " | ".join(title(way) for way in WAYS) + " |",
        "| --- | --- | --- | " + " | ".join("---" for _ in WAYS) + " |",
    ]
    cells = sorted(set().union(*(tally.sent for tally in result.near.values())))
    for level, twist in cells:
        sent = result.near[CHANNEL].sent[(level, twist)]
        lines.append(f"| {level:g} | {twist:.1f} | {sent} | " + " | ".join(
            share(*result.near[way].at(level, twist)) for way in WAYS) + " |")
    lines += [
        "",
        f"{FAR_OFFSET_HZ / 1e3:g} kHz off the channel's centre, either side, both twists together:",
        "",
        "| C/N (dB) | Sent | " + " | ".join(title(way) for way in WAYS) + " |",
        "| --- | --- | " + " | ".join("---" for _ in WAYS) + " |",
    ]
    for level in sorted({cell[0] for cell in result.far[CHANNEL].sent}):
        _, sent = result.far[CHANNEL].at(level)
        lines.append(f"| {level:g} | {sent} | " + " | ".join(share(*result.far[way].at(level)) for way in WAYS)
                     + " |")
    lines += [
        "",
        "## Packets returned",
        "",
        "| Signal | Way | Returned | Not sent | Returned twice |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, group in (("Near the centre", result.near), (f"{FAR_OFFSET_HZ / 1e3:g} kHz off", result.far),
                        (f"Noise alone, {result.noise_s:g} s", result.noise)):
        for way, tally in group.items():
            lines.append(f"| {name} | {title(way)} | {tally.returned} | {tally.not_sent} | {tally.twice} |")
    return lines


# SSTV (docs/design/plugins.md, SSTV's spike) ----------------------------------

SSTV_RATE_HZ = sstv.AUDIO_RATE_HZ           # the VFO's audio
SSTV_BLOCK = round(SSTV_RATE_HZ / FRAME_RATE)
FM_RATE_HZ = CHANNEL_RATE_HZ                # the scene's rate through FM: Radiolack's NFM channel's
SCENE_S = 0.1                               # the scenes made this much at a time
SSB_BAND_HZ = (AUDIO_HIGH_PASS_HZ, MODE_BANDWIDTHS_HZ["USB"])   # SSB's audio, as the VFO's USB passes it
SSB_TRANSITION_HZ = 100.0
SSTV_LEVELS_DB = (6.0, 8.0, 10.0, 12.0, 15.0)
SSTV_RULE_DB = 10.0                         # rule 2: at this S/N or C/N
SSTV_FOUND_PCT = 95.0                       # of each family's images, by VIS or by sync
SSTV_LIMIT_PCT = 5.0                        # rule 1: of one core, back to back
CORRECTION_DB = 20.0                        # rule 4: at this S/N
CLOCK_ERROR = 0.001
TUNING_HZ = 100.0
CORNERS = ((CLOCK_ERROR, TUNING_HZ), (CLOCK_ERROR, -TUNING_HZ), (-CLOCK_ERROR, TUNING_HZ),
           (-CLOCK_ERROR, -TUNING_HZ))
STRAIGHT_PX = 1.0                           # rule 4: straight within this
COLOUR_PCT = 5.0                            # and its colours' cast under this: what a correction moves
FM_OFFSET_HZ = 1_000.0                      # FM's carriers within this of the channel's centre
SKIPPED_LINES = 3                           # an image without its VIS starts this many lines in
MATCH_S = 1.0                               # an image returned is one sent when it starts this close to it
IMAGES = 5
IMAGE_S = 12.0
SSTV_RUNS = 4
SSB = "SSB's audio"
NFM = "NFM, automatic squelch"
NFM_OPEN = "NFM, squelch open"
SSTV_WAYS = (SSB, NFM)
CORRECTED = tuple(mode.name for mode in sstv.MODES)     # the modes whose corrections are measured


def family_modes(family: str, with_vis: bool) -> list[str]:
    """A family's modes; without the VIS, those that the pulses name."""
    return [mode.name for mode in sstv.MODES if mode.family == family and (with_vis or mode.name not in sstv.SHARED)]


class SstvListener:
    """One way to listen: SSB's audio through the VFO's USB passband, or
    the FM scene through Radiolack's NFM demodulator, its squelch
    automatic or open, told the noise's density; then the decoder, in the
    engine's blocks of audio, timed."""

    def __init__(self, way: str) -> None:
        self.way = way
        self.decoder = sstv.SstvDecoder()
        self.cpu_ns = 0
        self.audio_s = 0.0
        self.images: list[sstv.Image] = []
        if way == SSB:
            low, high = SSB_BAND_HZ
            taps = shaped(lambda frequency: ((frequency >= low) & (frequency <= high)).astype(np.float64),
                          SSB_TRANSITION_HZ, SSTV_RATE_HZ, 60.0)
            self._band = FftFilter(taps, SSTV_RATE_HZ)
            self.delay = (len(taps) - 1) // 2       # the band's, in the scene's samples
            self.scale = 1.0
        else:
            self._vfo = Demodulator()
            self._settings = DemodSettings(frequency_hz=0.0, mode="NFM", squelch_auto=way == NFM,
                                           squelch_db=SQUELCH_RANGE_DB[0])
            self.delay = 0
            self.scale = FM_RATE_HZ / SSTV_RATE_HZ

    def audio(self, samples: np.ndarray) -> np.ndarray:
        if self.way == SSB:
            return self._band.process(samples).real.astype(np.float64)
        _, pcm = self._vfo.process(samples, 0.0, FM_RATE_HZ, self._settings, sstv_modulator.NOISE_DENSITY, True)
        assert pcm is not None
        return pcm.astype(np.float32) / 32768.0

    def process(self, samples: np.ndarray) -> None:
        audio = self.audio(samples)
        for start in range(0, len(audio), SSTV_BLOCK):
            began = time.thread_time_ns()
            self.images += self.decoder.process(audio[start:start + SSTV_BLOCK])
            self.cpu_ns += time.thread_time_ns() - began
        self.audio_s += len(audio) / SSTV_RATE_HZ

    def finish(self) -> list[sstv.Image]:
        """Every image returned, and the one being received at the end."""
        receiving = self.decoder.receiving
        return self.images + ([receiving] if receiving is not None and receiving.rows else [])

    def at(self, image: sstv.Image) -> float:
        """Where ``image`` started, in the scene's samples."""
        return (image.start - self.delay) * self.scale

    @property
    def percent(self) -> float:
        return self.cpu_ns / 1e9 / max(self.audio_s, 1e-9) * 100


def listen(scene: Any, way: str, progress: Callable[[str], None] = lambda line: None,
           name: str = "") -> SstvListener:
    """A whole scene, one way, a tenth of a second of it at a time."""
    listener = SstvListener(way)
    step = round(SCENE_S * scene.rate_hz)
    for start in range(0, scene.end, step):
        listener.process(scene.block(start, min(step, scene.end - start)))
        if (start // step + 1) % round(600 / SCENE_S) == 0:
            progress(f"  {name}: {start / scene.rate_hz / 60:.0f} min of signal")
    return listener


def scene_rate(way: str) -> float:
    return SSTV_RATE_HZ if way == SSB else FM_RATE_HZ


def matched(scene: Any, listener: SstvListener, images: Sequence[sstv.Image]) \
        -> tuple[dict[int, sstv.Image], list[sstv.Image]]:
    """The images returned that are images sent, by the transmission
    whose span holds their start, give or take ``MATCH_S``, in its mode (or
    one that shares its line, found by its pulses); the others, not sent
    or found twice."""
    sent = scene.transmissions
    starts = [each.start for each in sent]
    tolerance = MATCH_S * scene.rate_hz
    found: dict[int, sstv.Image] = {}
    others = []
    for image in images:
        at = listener.at(image)
        index = bisect.bisect_right(starts, at + tolerance) - 1
        hit = None
        if index >= 0:
            each = sent[index]
            if at <= scene.ends(index) + tolerance and \
                    image.mode.name in (each.mode, sstv.SHARED.get(each.mode)):
                hit = index
        if hit is None or hit in found:
            others.append(image)
        else:
            found[hit] = image
    return found, others


@dataclass
class ImageTally:
    """What the images returned one way tell, over every run: at each
    family, level and VIS or not, the images sent and found, by VIS or by
    their pulses; those returned, not sent (or found twice)."""

    sent: Counter = field(default_factory=Counter)
    found: Counter = field(default_factory=Counter)
    by_sync: Counter = field(default_factory=Counter)
    returned: int = 0
    not_sent: int = 0

    def add(self, scene: Any, listener: SstvListener) -> None:
        images = listener.finish()
        found, others = matched(scene, listener, images)
        self.returned += len(images)
        self.not_sent += len(others)
        for index, each in enumerate(scene.transmissions):
            cell = (sstv.BY_NAME[each.mode].family, each.level_db, each.with_vis)
            self.sent[cell] += 1
            if index in found:
                self.found[cell] += 1
                self.by_sync[cell] += found[index].found == "sync"

    def at(self, family: str, level_db: float, with_vis: bool) -> tuple[int, int, int]:
        """The images found, found by their pulses, and sent."""
        cell = (family, level_db, with_vis)
        return self.found[cell], self.by_sync[cell], self.sent[cell]


@dataclass
class Corrected:
    """An image sent at 20 dB with its clock and tuning off, as
    received: found or not, complete, its slant and colours' errors, and
    the tuning and clock that the decoder measured."""

    mode: str
    clock_error: float
    tuning_hz: float
    found: str = "none"
    complete: bool = False
    rows: int = 0
    slant_px: float = math.nan
    colour_pct: float = math.nan
    cast_pct: float = math.nan
    tuning_measured_hz: float = math.nan
    clock_measured: float = math.nan

    @property
    def passes(self) -> bool:
        return self.complete and self.slant_px <= STRAIGHT_PX and self.cast_pct < COLOUR_PCT


def corrections(scene: Any, listener: SstvListener) -> list[Corrected]:
    found, _ = matched(scene, listener, listener.finish())
    results = []
    for index, each in enumerate(scene.transmissions):
        result = Corrected(each.mode, each.clock_error, each.tuning_hz)
        image = found.get(index)
        if image is not None:
            rows = image.rows
            shown = sstv_modulator.expected(sstv_modulator.MODES[each.mode], each.picture)
            received, sent = image.pixels[:rows], shown[:rows]
            result.found, result.complete, result.rows = image.found, image.complete, rows
            result.slant_px = sstv_modulator.slant(sstv_modulator.row_shifts(received, sent))
            result.colour_pct, result.cast_pct = sstv_modulator.colour_error(received, sent)
            result.tuning_measured_hz, result.clock_measured = image.tuning_hz, image.clock_error
        results.append(result)
    return results


@dataclass
class SstvRun:
    """A run's processor time, in % of one core: the decoder on SSB's
    audio and on NFM's, the images at 10 dB and around, and on the
    corrections' images; the load average at its end."""

    ssb_pct: float
    nfm_pct: float
    corrections_pct: float
    load: str


@dataclass
class SstvMeasure:
    runs: list[SstvRun] = field(default_factory=list)
    tallies: dict[str, ImageTally] = field(default_factory=lambda: {way: ImageTally() for way in SSTV_WAYS})
    corrected: list[Corrected] = field(default_factory=list)
    noise: dict[str, int] = field(default_factory=dict)
    noise_s: float = 0.0


def detection_plan(way: str, run: int, options: argparse.Namespace, rng: np.random.Generator) -> list[Any]:
    """Each level in turn, ``--images`` of each family with their VIS,
    their modes in turn across the runs, and one of each without its VIS,
    ``--image-s`` of their lines each; their clocks within 0.1% and, as
    SSB's audio, their tuning within 100 Hz, FM's carriers within 1 kHz."""
    offset = TUNING_HZ if way == SSB else FM_OFFSET_HZ
    plan = []
    for level in SSTV_LEVELS_DB:
        for number in range(options.images + 1):
            with_vis = number < options.images
            for family in sstv_modulator.FAMILIES:
                modes = family_modes(family, with_vis)
                mode = modes[(run * (options.images + 1) + number) % len(modes)]
                plan.append(sstv_modulator.Sent(mode, level, float(rng.uniform(-CLOCK_ERROR, CLOCK_ERROR)),
                                                float(rng.uniform(-offset, offset)), with_vis,
                                                0 if with_vis else SKIPPED_LINES, options.image_s))
    return plan


def measure_sstv(options: argparse.Namespace, progress: Callable[[str], None]) -> SstvMeasure:
    result = SstvMeasure()
    for number in range(options.runs):
        seed = options.seed + number
        progress(f"Run {number + 1} of {options.runs}")
        rng = np.random.default_rng(seed)
        percent = {}
        for way, scene_way in ((SSB, "ssb"), (NFM, "fm")):
            plan = detection_plan(way, number, options, rng)
            scene = sstv_modulator.traffic(scene_rate(way), scene_way, plan, seed)
            listener = listen(scene, way, progress, f"images, {way}")
            result.tallies[way].add(scene, listener)
            percent[way] = listener.percent
        progress("  corrections")
        plan = [sstv_modulator.Sent(name, CORRECTION_DB, *CORNERS[(index + number) % len(CORNERS)])
                for index, name in enumerate(CORRECTED)]
        scene = sstv_modulator.traffic(SSTV_RATE_HZ, "ssb", plan, seed + 10_000)
        listener = listen(scene, SSB, progress, "corrections")
        result.corrected += corrections(scene, listener)
        result.runs.append(SstvRun(percent[SSB], percent[NFM], listener.percent, load()))
    result.noise_s = options.noise_s
    for way, scene_way in ((SSB, "ssb"), (NFM_OPEN, "fm")):
        progress(f"Noise alone, {way}, {options.noise_s:g} s")
        rate = scene_rate(way)
        quiet = sstv_modulator.Scene(rate, scene_way, [], options.seed, round(options.noise_s * rate))
        result.noise[way] = len(listen(quiet, way, progress, "noise alone").finish())
    return result


def sstv_verdicts(result: SstvMeasure) -> list[str]:
    """Each rule's outcome."""
    ssb = statistics.median(run.ssb_pct for run in result.runs)
    nfm = statistics.median(run.nfm_pct for run in result.runs)
    within = ssb < SSTV_LIMIT_PCT and nfm < SSTV_LIMIT_PCT
    lines = [f"1. Processor time, back to back: {ssb:.2f}% of one core on SSB's audio, {nfm:.2f}% on NFM's:"
             f" {'within' if within else 'over'} the rule's {SSTV_LIMIT_PCT:g}%."]
    shares = []
    for way in SSTV_WAYS:
        for family in sstv_modulator.FAMILIES:
            found, _, sent = result.tallies[way].at(family, SSTV_RULE_DB, True)
            shares.append((100 * found / sent if sent else 0.0, f"{family}, {way}"))
    lowest, where = min(shares, default=(0.0, "none"))
    lines.append(f"2. Images found at {SSTV_RULE_DB:g} dB, by VIS or by sync, each family and way:"
                 f" {lowest:.1f}% at least ({where}):"
                 f" {'passes' if shares and lowest >= SSTV_FOUND_PCT else 'fails'} the rule's {SSTV_FOUND_PCT:g}%.")
    started = sum(result.noise.values())
    lines.append(f"3. Images started over {result.noise_s:g} s of noise alone, each way: {started}:"
                 f" {'passes' if not started else 'fails'} the rule, which allows none.")
    images = result.corrected
    slants = [each.slant_px for each in images if each.complete]
    casts = [each.cast_pct for each in images if each.complete]
    passing = sum(each.passes for each in images)
    worst_slant = max(slants, default=math.nan)
    worst_cast = max(casts, default=math.nan)
    lines.append(f"4. Corrections at {CORRECTION_DB:g} dB, clock off by {CLOCK_ERROR * 100:g}% and tuning by"
                 f" {TUNING_HZ:g} Hz either way: {passing} of {len(images)} images complete, straight within"
                 f" {STRAIGHT_PX:g} px (the largest slant {worst_slant:.2f} px) and with a colours' cast"
                 f" under {COLOUR_PCT:g}% (the largest {worst_cast:.2f}%):"
                 f" {'passes' if images and passing == len(images) else 'fails'} the rule.")
    return lines


def sstv_report(result: SstvMeasure, options: argparse.Namespace, started: datetime, first_load: str) -> list[str]:
    """The tables and what they were measured on, in Markdown."""
    levels = ", ".join(f"{level:g}" for level in SSTV_LEVELS_DB)
    lines = [
        "# SSTV's decoding: processor time, images found and corrections (its spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {len(result.runs)} runs; seeds {options.seed} to"
        f" {options.seed + len(result.runs) - 1}; then {result.noise_s:g} s of noise alone each way.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- The images: test pictures with fictitious call signs, in the {len(sstv_modulator.FAMILIES)} families' modes"
        f" ({', '.join(mode.name for mode in sstv.MODES)}). Each run sends, each way and at each level of"
        f" {levels} dB, {options.images} images of each family with their VIS and one without, its lines"
        f" from the {SKIPPED_LINES + 1}th, each {options.image_s:g} s of lines, {sstv_modulator.GAP_S[0]:g} to"
        f" {sstv_modulator.GAP_S[1]:g} s of quiet between them; the transmitters' clocks within"
        f" {CLOCK_ERROR * 100:g}%.",
        f"- The ways: {SSB}, at a S/N in {sstv_modulator.SSB_BANDWIDTH_HZ / 1e3:g} kHz, the tones within"
        f" {TUNING_HZ:g} Hz of theirs, through the VFO's USB passband, {SSB_BAND_HZ[0]:g} to {SSB_BAND_HZ[1]:g} Hz;"
        f" FM of {sstv_modulator.DEVIATION_HZ / 1e3:g} kHz' peak deviation at a C/N in"
        f" {sstv_modulator.FM_BANDWIDTH_HZ / 1e3:g} kHz, the carriers within {FM_OFFSET_HZ / 1e3:g} kHz of the"
        f" channel's centre, through Radiolack's NFM demodulator at {FM_RATE_HZ / 1e3:g} kS/s, its squelch"
        " automatic (open over the noise alone). The decoder on the VFO's audio at"
        f" {SSTV_RATE_HZ / 1e3:g} kHz, in the engine's blocks.",
        f"- The corrections: each run, every mode once, whole, as SSB's audio at {CORRECTION_DB:g} dB, its"
        f" clock {CLOCK_ERROR * 100:g}% off and its tones {TUNING_HZ:g} Hz off, either way, the four corners in"
        " turn across the runs. Its slant: the spread of its rows' shifts against the picture sent (in grey for the"
        " black-and-white modes, each row pair's mean in Robot 24), each the"
        " median of 16 rows; its colours' error: the mean absolute error over its pixels and colours, the"
        " noise's mostly; and its cast, each colour's mean error, what a tuning wrongly corrected moves, on"
        " which the rule decides (the owner's reading, 2026-12-10).",
        "",
        "## Verdicts",
        "",
        *sstv_verdicts(result),
        "",
        "## Processor time",
        "",
        "Back to back, the decoder alone, in % of one core per second of audio.",
        "",
        f"| Run | {SSB} | {NFM} | Corrections | Load average |",
        "| --- | --- | --- | --- | --- |",
    ]
    for number, run in enumerate(result.runs, 1):
        lines.append(f"| {number} | {run.ssb_pct:.2f} | {run.nfm_pct:.2f} | {run.corrections_pct:.2f} | {run.load} |")
    lines += [
        "",
        "## Images found",
        "",
        "At each level, each family's images sent with their VIS, found by VIS or by sync (of which by sync),"
        " then those sent without their VIS, found by sync.",
        "",
        "| Way | Level (dB) | Family | With VIS | Found | Of which by sync | Without VIS | Found |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for way in SSTV_WAYS:
        tally = result.tallies[way]
        for level in SSTV_LEVELS_DB:
            for family in sstv_modulator.FAMILIES:
                found, by_sync, sent = tally.at(family, level, True)
                alone, _, alone_sent = tally.at(family, level, False)
                lines.append(f"| {way} | {level:g} | {family} | {sent} | {share(found, sent)} | {by_sync}"
                             f" | {alone_sent} | {share(alone, alone_sent)} |")
    lines += [
        "",
        "## Corrections",
        "",
        "| Mode | Clock | Tuning (Hz) | Found | Complete | Slant (px) | Colours' error | Cast | Tuning measured"
        " (Hz) | Clock measured |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for each in result.corrected:
        lines.append(f"| {each.mode} | {each.clock_error * 100:+g}% | {each.tuning_hz:+g} | {each.found}"
                     f" | {'yes' if each.complete else 'no'} | {each.slant_px:.2f} | {each.colour_pct:.2f}%"
                     f" | {each.cast_pct:.2f}% | {each.tuning_measured_hz:+.1f} | {each.clock_measured * 100:+.3f}% |")
    lines += [
        "",
        "## Images returned",
        "",
        "| Signal | Returned | Not sent, or found twice |",
        "| --- | --- | --- |",
    ]
    for way in SSTV_WAYS:
        tally = result.tallies[way]
        lines.append(f"| Images, {way} | {tally.returned} | {tally.not_sent} |")
    for way, count in result.noise.items():
        lines.append(f"| Noise alone, {way}, {result.noise_s:g} s | {count} | {count} |")
    return lines


# ISM (docs/design/plugins.md, ISM sensors, ISM's spike) ---------------------------------

SENSORS = "the sensors' channel, 250 kHz"
METERS = "Wireless M-Bus's channel, 1 MHz"
ISM_CHANNELS = (SENSORS, METERS)
# Each channel's rate, the width of its filter's passband within it, the width its C/N is measured
# in, and how far apart in it two sensors that send at once are drawn.
ISM_RATE_HZ = {SENSORS: 250_000.0, METERS: 1_000_000.0}
ISM_FILTER_HZ = {SENSORS: 220_000.0, METERS: 880_000.0}
ISM_WIDTH_HZ = {SENSORS: ism_modulator.SENSORS_WIDTH_HZ, METERS: ism_modulator.METERS_WIDTH_HZ}
# The protocols that ``--protocols`` ticks: those ticked by default, the plugin's configuration as it
# ships; the spike's, its measure of 2026-12-14; or every one.
ISM_DEFAULT, ISM_SPIKE, ISM_ALL = "default", "spike", "all"
ISM_PROTOCOL_CHOICES = (ISM_DEFAULT, ISM_SPIKE, ISM_ALL)
# The spike's protocols and codings, the sensors' four sent alone on their channel and Wireless M-Bus's
# T1 on its own, beside them in its busy scene.
ISM_SPIKE_PROTOCOLS = (ism_weather.PROTOCOLS + ism_rtl433_nexus.PROTOCOLS + ism_remotes.PROTOCOLS
                       + ism_rtl433_tpms_renault.PROTOCOLS + ism_meters.PROTOCOLS)
ISM_SPIKE_CODINGS = {SENSORS: ism_modulator.SENSOR_CODINGS, METERS: ism_modulator.METER_CODINGS}
ISM_SPIKE_BUSY_CODINGS = {SENSORS: ism_modulator.SENSOR_CODINGS,
                          METERS: ism_modulator.SENSOR_CODINGS + ism_modulator.METER_CODINGS}
# Every coding that the test modulator writes, of which the other choices keep those of their protocols.
ISM_ALL_CODINGS = (ism_modulator.SENSOR_CODINGS + ism_modulator.WEATHER_CODINGS + (ism_modulator.WH1080,)
                   + ism_modulator.FSK_WEATHER_CODINGS + ism_modulator.REMOTE_CODINGS + ism_modulator.TYRE_CODINGS
                   + ism_modulator.MBUS_CODINGS)
ISM_PAIR_REACH_HZ = {SENSORS: ism_modulator.OFFSET_HZ, METERS: 350_000.0}
ISM_LIMIT_PCT = {SENSORS: 10.0, METERS: 20.0}   # rule 1: of one core, back to back
ISM_FOUND_PCT = 95.0                            # rule 2: of each coding's frames
ISM_RULE_DB = 10.0                              # at this C/N
ISM_BURSTS_PER_S = 20.0                         # the busy scene
ISM_FRAMES = 20
ISM_PAIRS = 20
ISM_RUNS = 3
ISM_MATCH_S = 0.05      # a frame returned is one sent when it carries its bytes, from its start to its end, this close


@dataclass(frozen=True)
class IsmProtocols:
    """What ``--protocols`` chooses: its name, the protocols ticked, and
    on each channel the codings sent alone and in pairs, and those of its
    busy scene."""

    name: str
    protocols: tuple[pulses.Protocol, ...]
    codings: dict[str, tuple[str, ...]]
    busy: dict[str, tuple[str, ...]]


def ism_protocols(name: str) -> IsmProtocols:
    """The protocols and codings that ``--protocols NAME`` measures. The
    spike's are its own. Otherwise, the protocols ticked, by default or
    all, and the codings of the test modulator that they read, which a
    transmission of each names: alone and in pairs on the sensors'
    channel those that it takes, on Wireless M-Bus's those that need a
    faster one; in the busy scene, the first on the sensors' channel and
    all of them on Wireless M-Bus's, as in the spike's."""
    if name == ISM_SPIKE:
        return IsmProtocols(name, ISM_SPIKE_PROTOCOLS, ISM_SPIKE_CODINGS, ISM_SPIKE_BUSY_CODINGS)
    if name not in ISM_PROTOCOL_CHOICES:
        raise ValueError(f"no such choice of ISM's protocols: {name}")
    protocols = ism.PROTOCOLS if name == ISM_ALL else ism.ticked_protocols({})
    by_name = {protocol.name: protocol for protocol in protocols}
    rng = np.random.default_rng(0)
    read = [(coding, by_name.get(ism_modulator.transmission(coding, rng, 0, ISM_RULE_DB).sent.protocol))
            for coding in ISM_ALL_CODINGS]
    narrow = tuple(coding for coding, protocol in read
                   if protocol is not None and protocol.least_rate_hz <= ISM_RATE_HZ[SENSORS])
    wide = tuple(coding for coding, protocol in read
                 if protocol is not None and protocol.least_rate_hz > ISM_RATE_HZ[SENSORS])
    return IsmProtocols(name, tuple(protocols), {SENSORS: narrow, METERS: wide},
                        {SENSORS: narrow, METERS: narrow + wide})


def ism_chain(channel: str, protocols: IsmProtocols) -> pulses.Chain:
    """The chain on a channel, the protocols chosen ticked."""
    return pulses.Chain(ISM_RATE_HZ[channel], protocols.protocols)


@dataclass
class IsmTally:
    """What the frames returned on one channel tell: each coding's frames
    sent alone and found, at each C/N; the pairs sent and those whose two
    frames were found; the frames returned, those that no transmission on
    the air then carries, and those returned twice; and over the busy
    scene, the frames sent and found."""

    sent: Counter = field(default_factory=Counter)
    found: Counter = field(default_factory=Counter)
    pairs: int = 0
    pairs_found: int = 0
    pair_frames: int = 0
    pair_frames_found: int = 0
    returned: int = 0
    not_sent: int = 0
    twice: int = 0
    busy_sent: int = 0
    busy_found: int = 0
    wrong: list[str] = field(default_factory=list)

    def match(self, scene: Any, frames: Sequence[pulses.Frame]) -> set[int]:
        """The transmissions of ``scene`` that ``frames`` carry, by index;
        the others counted as not sent or twice."""
        by_key: dict[tuple[str, bytes], list[int]] = {}
        for index, each in enumerate(scene.transmissions):
            by_key.setdefault((each.sent.protocol, each.sent.data), []).append(index)
        found: set[int] = set()
        for frame in frames:
            self.returned += 1
            moment = frame.time_s * scene.rate_hz
            margin = ISM_MATCH_S * scene.rate_hz
            hits = [index for index in by_key.get((frame.protocol.name, frame.reading.data), [])
                    if scene.transmissions[index].start - margin <= moment
                    <= scene.transmissions[index].end(scene.rate_hz) + margin]
            if not hits:
                self.not_sent += 1
                if len(self.wrong) < 10:
                    self.wrong.append(f"{frame.protocol.name} {frame.reading.data.hex()} at {frame.time_s:.3f} s")
            elif hits[0] in found:
                self.twice += 1
            else:
                found.add(hits[0])
        return found

    def add_alone(self, scene: Any, frames: Sequence[pulses.Frame]) -> None:
        found = self.match(scene, frames)
        for index, each in enumerate(scene.transmissions):
            self.sent[(each.coding, each.level_db)] += 1
            self.found[(each.coding, each.level_db)] += index in found

    def add_pairs(self, scene: Any, frames: Sequence[pulses.Frame]) -> None:
        found = self.match(scene, frames)
        for index in range(0, len(scene.transmissions), 2):
            self.pairs += 1
            self.pairs_found += index in found and index + 1 in found
            self.pair_frames += 2
            self.pair_frames_found += (index in found) + (index + 1 in found)

    def add_busy(self, scene: Any, frames: Sequence[pulses.Frame], end: int) -> None:
        """The busy scene's frames, those that ended before sample ``end``
        counted as sent, all of them matched: a frame read from the first
        repeats of a transmission that the scene cuts short was sent."""
        found = self.match(scene, frames)
        ended = [index for index, each in enumerate(scene.transmissions) if each.end(scene.rate_hz) < end]
        self.busy_sent += len(ended)
        self.busy_found += len(found.intersection(ended))

    def at(self, coding: str, level_db: float) -> tuple[int, int]:
        return self.found[(coding, level_db)], self.sent[(coding, level_db)]


def decode_ism(scene: Any, channel: str, protocols: IsmProtocols) -> list[pulses.Frame]:
    """The frames that the chain returns over a whole scene at the
    channel's rate, block after block of the engine's size."""
    chain = ism_chain(channel, protocols)
    step = round(scene.rate_hz / FRAME_RATE)
    frames: list[pulses.Frame] = []
    for start in range(0, scene.end, step):
        frames += chain.process(scene.block(start, min(step, scene.end - start)))
    frames += chain.process(scene.block(scene.end, round(pulses.GAP_S * 2 * scene.rate_hz), noise=True))
    return frames


@dataclass
class IsmRun:
    """A run's processor time on each channel, in % of one core, the
    channel's filter included, and the load average at its end."""

    percent: dict[str, float]
    filter_percent: dict[str, float]
    load: str


def time_ism(channel: str, protocols: IsmProtocols, seconds: float, seed: int, tally: IsmTally,
             progress: Callable[[str], None]) -> tuple[float, float]:
    """The channel from a receiver's samples at 2.4 MS/s on the busy scene:
    its filter and the chain, in the engine's blocks, the samples made
    beforehand each block: % of one core, all and the filter's alone. The
    frames returned are checked against the scene."""
    size = block_size(RECEIVER_RATE_HZ)
    blocks = max(1, round(seconds * FRAME_RATE))
    scene = ism_modulator.busy(RECEIVER_RATE_HZ, ISM_WIDTH_HZ[channel], protocols.busy[channel],
                               ISM_BURSTS_PER_S, blocks * size / RECEIVER_RATE_HZ + 1, seed)
    filtering = _Channel(ChannelInput(0.0, ISM_FILTER_HZ[channel], ISM_RATE_HZ[channel]), 0.0, RECEIVER_RATE_HZ, 1.0)
    chain = pulses.Chain(filtering.rate_hz, protocols.protocols)
    spent = filtered = 0
    frames: list[pulses.Frame] = []
    for index in range(blocks):
        samples = scene.block(index * size, size)
        began = time.thread_time_ns()
        channel_samples = filtering.filter.process(samples)
        middle = time.thread_time_ns()
        frames += chain.process(channel_samples)
        spent += time.thread_time_ns() - began
        filtered += middle - began
        if (index + 1) % round(10 * FRAME_RATE) == 0:
            progress(f"  {channel}: {(index + 1) / FRAME_RATE:.0f} s of the busy scene")
    # The filter's delay moves the frames' times by a few samples, well within the match's margin.
    tally.add_busy(scene, frames, blocks * size - round(pulses.GAP_S * 2 * scene.rate_hz))
    period = blocks * size / RECEIVER_RATE_HZ
    return spent / 1e9 / period * 100, filtered / 1e9 / period * 100


@dataclass
class IsmMeasure:
    """The protocols measured, every run's figures, each channel's tally,
    and the noise alone."""

    protocols: IsmProtocols = field(default_factory=lambda: ism_protocols(ISM_DEFAULT))
    runs: list[IsmRun] = field(default_factory=list)
    tallies: dict[str, IsmTally] = field(default_factory=lambda: {channel: IsmTally() for channel in ISM_CHANNELS})
    noise: dict[str, int] = field(default_factory=dict)
    noise_s: float = 0.0
    activity: dict[str, pulses.Activity] = field(default_factory=dict)


def measure_ism(options: argparse.Namespace, progress: Callable[[str], None]) -> IsmMeasure:
    protocols = ism_protocols(options.protocols)
    result = IsmMeasure(protocols)
    for number in range(options.runs):
        seed = options.seed + number
        progress(f"Run {number + 1} of {options.runs}")
        percent: dict[str, float] = {}
        filter_percent: dict[str, float] = {}
        for channel in ISM_CHANNELS:
            tally = result.tallies[channel]
            rate, width = ISM_RATE_HZ[channel], ISM_WIDTH_HZ[channel]
            codings = protocols.codings[channel]
            if codings:     # none on Wireless M-Bus's channel while no meter is ticked
                progress(f"  {channel}: frames alone")
                scene = ism_modulator.alone(rate, width, codings, options.frames, seed)
                tally.add_alone(scene, decode_ism(scene, channel, protocols))
                progress(f"  {channel}: pairs")
                scene = ism_modulator.pairs(rate, width, codings, options.pairs, seed + 10_000, ISM_RULE_DB,
                                            reach_hz=ISM_PAIR_REACH_HZ[channel])
                tally.add_pairs(scene, decode_ism(scene, channel, protocols))
            progress(f"  {channel}: processor time on the busy scene")
            percent[channel], filter_percent[channel] = time_ism(channel, protocols, options.seconds, seed + 20_000,
                                                                 tally, progress)
        result.runs.append(IsmRun(percent, filter_percent, load()))
    result.noise_s = options.noise_s
    for channel in ISM_CHANNELS:
        progress(f"Noise alone, {channel}, {options.noise_s:g} s")
        rate = ISM_RATE_HZ[channel]
        quiet = ism_modulator.Scene(rate, ISM_WIDTH_HZ[channel], [], options.seed, round(options.noise_s * rate))
        chain = ism_chain(channel, protocols)
        step = round(rate / FRAME_RATE)
        returned = 0
        for start in range(0, quiet.end, step):
            returned += len(chain.process(quiet.block(start, min(step, quiet.end - start))))
            if start // step % round(600 * FRAME_RATE) == 0 and start:
                progress(f"  {start / rate / 60:.0f} min of noise")
        result.noise[channel] = returned
        result.activity[channel] = chain.activity
    return result


def ism_verdicts(result: IsmMeasure) -> list[str]:
    """Each rule's outcome."""
    costs = {channel: statistics.median(run.percent[channel] for run in result.runs) for channel in ISM_CHANNELS}
    within = all(costs[channel] < ISM_LIMIT_PCT[channel] for channel in ISM_CHANNELS)
    lines = [f"1. Processor time, back to back, the channel's filter from {megas(RECEIVER_RATE_HZ)} MS/s included:"
             + ", ".join(f" {costs[channel]:.2f}% of one core on {channel} (the rule's {ISM_LIMIT_PCT[channel]:g}%)"
                         for channel in ISM_CHANNELS)
             + f": {'within' if within else 'over'} the rule."]
    shares = []
    for channel in ISM_CHANNELS:
        for coding in result.protocols.codings[channel]:
            found, sent = result.tallies[channel].at(coding, ISM_RULE_DB)
            shares.append((100 * found / sent if sent else 0.0, coding))
    lowest, where = min(shares, default=(0.0, "none"))
    pairs = sum(tally.pairs for tally in result.tallies.values())
    both = sum(tally.pairs_found for tally in result.tallies.values())
    pair_share = 100 * both / pairs if pairs else 0.0
    passes = shares and lowest >= ISM_FOUND_PCT and pair_share >= ISM_FOUND_PCT
    lines.append(f"2. Frames found at {ISM_RULE_DB:g} dB, each coding, within {ism_modulator.OFFSET_HZ / 1e3:g} kHz of"
                 f" the centre: {lowest:.1f}% at least ({where}); two sensors at once at different frequencies:"
                 f" both decoded in {pair_share:.1f}% of the pairs ({both} of {pairs}):"
                 f" {'passes' if passes else 'fails'} the rule's {ISM_FOUND_PCT:g}%.")
    wrong = sum(tally.not_sent for tally in result.tallies.values()) + sum(result.noise.values())
    lines.append(f"3. Frames not sent: {wrong} over the whole measure and {result.noise_s:g} s of noise alone on each"
                 f" channel, the remotes and Nexus's probes, without a check, included:"
                 f" {'passes' if not wrong else 'fails'} the rule, which allows none.")
    return lines


def ism_report(result: IsmMeasure, options: argparse.Namespace, started: datetime, first_load: str) -> list[str]:
    """The tables and what they were measured on, in Markdown."""
    levels = ", ".join(f"{level:g}" for level in ism_modulator.LEVELS_DB)
    protocols = result.protocols
    title = {ISM_DEFAULT: "the protocols ticked by default", ISM_SPIKE: "its spike's protocols",
             ISM_ALL: "every protocol ticked"}[protocols.name]
    alone = {channel: ", ".join(protocols.codings[channel]) or "none" for channel in ISM_CHANNELS}
    lines = [
        f"# ISM sensors' decoding: processor time and frames found ({title})",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {len(result.runs)} runs; seeds {options.seed} to"
        f" {options.seed + len(result.runs) - 1}; then {result.noise_s:g} s of noise alone on each channel.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- The protocols (--protocols {protocols.name}), each tried on every channel whose rate it needs: "
        + "; ".join(f"{protocol.name} ({protocol.family}, {protocol.modulation}, {type(protocol.slicer).__name__})"
                    for protocol in protocols.protocols) + ".",
        f"- The channels: {SENSORS}, at {ISM_RATE_HZ[SENSORS] / 1e3:g} kS/s, the codings sent there alone and in"
        f" pairs: {alone[SENSORS]}; {METERS}, at {ISM_RATE_HZ[METERS] / 1e3:g} kS/s: {alone[METERS]}. A C/N is"
        " measured in the channel's width.",
        f"- Frames alone: each run, {options.frames} frames of each coding at each C/N of {levels} dB, one after"
        f" another with {ism_modulator.GAP_S[0] * 1e3:g} to {ism_modulator.GAP_S[1] * 1e3:g} ms of quiet between"
        f" them, at the channel's rate; the carriers within {ism_modulator.OFFSET_HZ / 1e3:g} kHz of the centre, an"
        " FSK transmitter's two tones within it; the fictitious sensors' clocks and units drawn.",
        f"- Pairs: each run, {options.pairs} pairs at {ISM_RULE_DB:g} dB on each channel, the second starting within"
        " 20 ms of the first, what they occupy 20 kHz apart at least, within"
        f" {ISM_PAIR_REACH_HZ[SENSORS] / 1e3:g} kHz of the centre on {SENSORS}, and"
        f" {ISM_PAIR_REACH_HZ[METERS] / 1e3:g} kHz on {METERS}.",
        f"- Processor time: each run, {options.seconds:g} s of a busy scene, {ISM_BURSTS_PER_S:g} transmissions a"
        f" second arriving at random, their codings, C/N ({levels} dB) and carriers drawn, as a receiver's samples"
        f" at {megas(RECEIVER_RATE_HZ)} MS/s; the core's channel filter (a passband of"
        f" {ISM_FILTER_HZ[SENSORS] / 1e3:g} kHz in {SENSORS}, {ISM_FILTER_HZ[METERS] / 1e3:g} kHz in {METERS}),"
        " then the chain, in the engine's blocks. Those sent on the sensors' channel on both channels, and"
        " Wireless M-Bus's beside them on its own.",
        "",
        "## Verdicts",
        "",
        *ism_verdicts(result),
        "",
        "## Processor time",
        "",
        "Back to back, in % of one core per second of signal, the channel's filter included, then the filter"
        " alone.",
        "",
        "| Run | " + " | ".join(ISM_CHANNELS) + " | Load average |",
        "| --- | " + " | ".join("---" for _ in ISM_CHANNELS) + " | --- |",
    ]
    for number, run in enumerate(result.runs, 1):
        cells = (f"{run.percent[channel]:.2f} (filter {run.filter_percent[channel]:.2f})" for channel in ISM_CHANNELS)
        lines.append(f"| {number} | " + " | ".join(cells) + f" | {run.load} |")
    lines += [
        "",
        "## Frames found",
        "",
        "Each coding's frames sent alone at each C/N, and those found.",
        "",
        "| Channel | Coding | " + " | ".join(f"{level:g} dB" for level in ism_modulator.LEVELS_DB) + " |",
        "| --- | --- | " + " | ".join("---" for _ in ism_modulator.LEVELS_DB) + " |",
    ]
    for channel in ISM_CHANNELS:
        tally = result.tallies[channel]
        for coding in result.protocols.codings[channel]:
            lines.append(f"| {channel} | {coding} | " + " | ".join(
                f"{share(*tally.at(coding, level))} of {tally.at(coding, level)[1]}"
                for level in ism_modulator.LEVELS_DB) + " |")
    lines += [
        "",
        "## Two sensors at once",
        "",
        "| Channel | Pairs | Both found | Frames found |",
        "| --- | --- | --- | --- |",
    ]
    for channel in ISM_CHANNELS:
        tally = result.tallies[channel]
        lines.append(f"| {channel} | {tally.pairs} | {share(tally.pairs_found, tally.pairs)}"
                     f" | {share(tally.pair_frames_found, tally.pair_frames)} |")
    lines += [
        "",
        "## Frames returned",
        "",
        "The busy scene's frames found are those of transmissions that ended within it, among others on the air"
        " at the same time, without a rule.",
        "",
        "| Channel | Returned | Not sent | Returned twice | Busy scene: sent | Busy scene: found |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for channel in ISM_CHANNELS:
        tally = result.tallies[channel]
        lines.append(f"| {channel} | {tally.returned} | {tally.not_sent} | {tally.twice} | {tally.busy_sent}"
                     f" | {share(tally.busy_found, tally.busy_sent)} |")
    for channel, count in result.noise.items():
        activity = result.activity[channel]
        lines.append(f"| Noise alone, {channel}, {result.noise_s:g} s | {count} | {count} | 0 | | |")
        lines.append(f"| (its signals, clusters, candidates, rows) | {activity.signals}, {activity.clusters},"
                     f" {activity.candidates}, {activity.rows} | | | | |")
    wrong = [line for tally in result.tallies.values() for line in tally.wrong]
    if wrong:
        lines += ["", "Frames returned that were not sent, the first ones:", ""] + [f"- {line}" for line in wrong]
    return lines


# AIS (docs/design/plugins.md, AIS, the sixth plugin, AIS's spike) ---------------------------------

AIS_FM, AIS_COHERENT, AIS_BOTH = "FM discriminator", "Coherent", "Both"
AIS_CONFIGURATIONS = {AIS_FM: ("fm",), AIS_COHERENT: ("coherent",), AIS_BOTH: ("fm", "coherent")}
AIS_CHANNELS = tuple(ais_modulator.CHANNELS_HZ)
AIS_RUNS = 3
AIS_MESSAGES = 40
AIS_SECONDS = 60.0
AIS_PER_S = 40.0                # the busy scene's messages a second, across both channels
AIS_LIMIT_PCT = 10.0            # rule 1: of one core, back to back, the channel's filter included
AIS_FOUND_PCT = 95.0            # rule 2: of each channel's messages
AIS_RULE_DB = 12.0              # at this C/N in 25 kHz
AIS_GAIN_DB = 1.0               # the coherent demodulation kept when it gains this much
AIS_MATCH_S = 0.01              # a message returned is one sent when it carries its data, from its start to its end


@dataclass
class AisTally:
    """What the messages returned with one configuration tell: each
    channel's messages sent alone and found, at each C/N; the messages
    returned, those that no transmission on the air then carries, and
    those returned twice; and over the busy scene, the messages sent and
    found."""

    sent: Counter = field(default_factory=Counter)
    found: Counter = field(default_factory=Counter)
    returned: int = 0
    not_sent: int = 0
    twice: int = 0
    busy_sent: int = 0
    busy_found: int = 0
    wrong: list[str] = field(default_factory=list)

    def match(self, scene: Any, frames: Sequence[ais_link.Frame]) -> set[int]:
        """The transmissions of ``scene`` that ``frames`` carry, by index;
        the others counted as not sent or twice."""
        by_key: dict[tuple[str, bytes], list[int]] = {}
        for index, each in enumerate(scene.transmissions):
            by_key.setdefault((each.channel, each.data), []).append(index)
        found: set[int] = set()
        for frame in frames:
            self.returned += 1
            hits = [index for index in by_key.get((frame.channel, frame.data), [])
                    if scene.transmissions[index].start / scene.rate_hz - AIS_MATCH_S <= frame.time_s
                    <= scene.transmissions[index].end(scene.rate_hz) / scene.rate_hz + AIS_MATCH_S]
            if not hits:
                self.not_sent += 1
                if len(self.wrong) < 10:
                    self.wrong.append(f"type {frame.kind} on {frame.channel} {frame.data.hex()} at {frame.time_s:.3f} s")
            elif hits[0] in found:
                self.twice += 1
            else:
                found.add(hits[0])
        return found

    def add_alone(self, scene: Any, frames: Sequence[ais_link.Frame]) -> None:
        found = self.match(scene, frames)
        for index, each in enumerate(scene.transmissions):
            self.sent[(each.channel, each.level_db)] += 1
            self.found[(each.channel, each.level_db)] += index in found

    def add_busy(self, scene: Any, frames: Sequence[ais_link.Frame], end: int) -> None:
        """The busy scene's messages, those that ended before sample
        ``end`` counted as sent, all of them matched."""
        found = self.match(scene, frames)
        ended = [index for index, each in enumerate(scene.transmissions) if each.end(scene.rate_hz) < end]
        self.busy_sent += len(ended)
        self.busy_found += len(found.intersection(ended))

    def at(self, channel: str, level_db: float) -> tuple[int, int]:
        return self.found[(channel, level_db)], self.sent[(channel, level_db)]

    def threshold_db(self) -> float | None:
        """The C/N at which both channels' messages together are found at
        ``AIS_FOUND_PCT``, between the levels measured: None when they never
        are, the lowest level when they are there already."""
        levels = ais_modulator.LEVELS_DB
        shares = []
        for level in levels:
            found = sum(self.at(channel, level)[0] for channel in AIS_CHANNELS)
            sent = sum(self.at(channel, level)[1] for channel in AIS_CHANNELS)
            shares.append(100 * found / sent if sent else 0.0)
        if shares[0] >= AIS_FOUND_PCT:
            return levels[0]
        for low in range(len(levels) - 1, 0, -1):
            if shares[low - 1] < AIS_FOUND_PCT <= shares[low]:
                if all(share >= AIS_FOUND_PCT for share in shares[low:]):
                    fraction = (AIS_FOUND_PCT - shares[low - 1]) / (shares[low] - shares[low - 1])
                    return levels[low - 1] + fraction * (levels[low] - levels[low - 1])
                break
        return None


def decode_ais(scene: Any, methods: Sequence[str]) -> list[ais_link.Frame]:
    """The messages that the receiver returns over a whole scene at the
    channel's rate, block after block of the engine's size, then some
    noise that lets the last one end."""
    receiver = ais_link.Receiver(scene.rate_hz, methods)
    step = round(scene.rate_hz / FRAME_RATE)
    frames: list[ais_link.Frame] = []
    for start in range(0, scene.end, step):
        frames += receiver.process(scene.block(start, min(step, scene.end - start)))
    frames += receiver.process(scene.block(scene.end, round(0.2 * scene.rate_hz)))
    return frames


@dataclass
class AisRun:
    """A run's processor time with each configuration, in % of one core,
    the channel's filter included, the filter's alone, and the load
    average at its end."""

    percent: dict[str, float]
    filter_percent: float
    load: str


def time_ais(seconds: float, seed: int, tallies: dict[str, AisTally],
             progress: Callable[[str], None]) -> tuple[dict[str, float], float]:
    """The span's channel from a receiver's samples at 2.4 MS/s on the busy
    scene, with each configuration: the core's filter and the receiver,
    in the engine's blocks, the samples made beforehand each block: % of
    one core for each, and the filter's alone. The messages returned are
    checked against the scene."""
    size = block_size(RECEIVER_RATE_HZ)
    blocks = max(1, round(seconds * FRAME_RATE))
    scene = ais_modulator.busy(RECEIVER_RATE_HZ, AIS_PER_S, blocks * size / RECEIVER_RATE_HZ + 1, seed)
    channel = ChannelInput(0.0, ais_link.CHANNEL_WIDTH_HZ, ais_link.CHANNEL_RATE_HZ)
    pipelines = {}
    for name, methods in AIS_CONFIGURATIONS.items():
        filtering = _Channel(channel, 0.0, RECEIVER_RATE_HZ, 1.0)
        pipelines[name] = (filtering, ais_link.Receiver(filtering.rate_hz, methods))
    spent = Counter()
    filtered = 0
    frames: dict[str, list[ais_link.Frame]] = {name: [] for name in AIS_CONFIGURATIONS}
    for index in range(blocks):
        samples = scene.block(index * size, size)
        for name, (filtering, receiver) in pipelines.items():
            began = time.thread_time_ns()
            channel_samples = filtering.filter.process(samples)
            middle = time.thread_time_ns()
            frames[name] += receiver.process(channel_samples)
            spent[name] += time.thread_time_ns() - began
            filtered += middle - began
        if (index + 1) % round(10 * FRAME_RATE) == 0:
            progress(f"  {(index + 1) / FRAME_RATE:.0f} s of the busy scene")
    # The filters' delays move the messages' times by well under the match's margin.
    for name in AIS_CONFIGURATIONS:
        tallies[name].add_busy(scene, frames[name], blocks * size - round(0.05 * scene.rate_hz))
    period = blocks * size / RECEIVER_RATE_HZ
    return ({name: spent[name] / 1e9 / period * 100 for name in AIS_CONFIGURATIONS},
            filtered / len(AIS_CONFIGURATIONS) / 1e9 / period * 100)


@dataclass
class AisMeasure:
    """Every run's figures, each configuration's tally, and the noise
    alone."""

    runs: list[AisRun] = field(default_factory=list)
    tallies: dict[str, AisTally] = field(default_factory=lambda: {name: AisTally() for name in AIS_CONFIGURATIONS})
    noise: int = 0
    noise_s: float = 0.0
    noise_candidates: int = 0


def measure_ais(options: argparse.Namespace, progress: Callable[[str], None]) -> AisMeasure:
    result = AisMeasure()
    for number in range(options.runs):
        seed = options.seed + number
        progress(f"Run {number + 1} of {options.runs}")
        scene = ais_modulator.alone(ais_link.CHANNEL_RATE_HZ, options.messages, seed)
        for name, methods in AIS_CONFIGURATIONS.items():
            progress(f"  messages alone, {name}")
            result.tallies[name].add_alone(scene, decode_ais(scene, methods))
        progress("  processor time on the busy scene")
        percent, filter_percent = time_ais(options.seconds, seed + 10_000, result.tallies, progress)
        result.runs.append(AisRun(percent, filter_percent, load()))
    result.noise_s = options.noise_s
    progress(f"Noise alone, {options.noise_s:g} s")
    quiet = ais_modulator.quiet(ais_link.CHANNEL_RATE_HZ, options.noise_s, options.seed)
    receiver = ais_link.Receiver(quiet.rate_hz, AIS_CONFIGURATIONS[AIS_BOTH])
    step = round(quiet.rate_hz / FRAME_RATE)
    for start in range(0, quiet.end, step):
        result.noise += len(receiver.process(quiet.block(start, min(step, quiet.end - start))))
        if start // step % round(600 * FRAME_RATE) == 0 and start:
            progress(f"  {start / quiet.rate_hz / 60:.0f} min of noise")
    result.noise_candidates = receiver.candidates
    return result


def ais_costs(result: AisMeasure) -> dict[str, float]:
    return {name: statistics.median(run.percent[name] for run in result.runs) for name in AIS_CONFIGURATIONS}


def ais_kept(result: AisMeasure) -> tuple[str, float | None]:
    """The configuration that the rule keeps, and the coherent
    demodulation's gain in dB, None where either never reaches the share."""
    fm = result.tallies[AIS_FM].threshold_db()
    coherent = result.tallies[AIS_COHERENT].threshold_db()
    gain = None if fm is None or coherent is None else fm - coherent
    if coherent is not None and (fm is None or fm - coherent >= AIS_GAIN_DB) \
            and ais_costs(result)[AIS_BOTH] < AIS_LIMIT_PCT:
        return AIS_BOTH, gain
    return AIS_FM, gain


def ais_verdicts(result: AisMeasure) -> list[str]:
    """Each rule's outcome."""
    costs = ais_costs(result)
    kept, gain = ais_kept(result)
    thresholds = {name: result.tallies[name].threshold_db() for name in (AIS_FM, AIS_COHERENT)}
    lowest_db = ais_modulator.LEVELS_DB[0]

    def reached_at(value: float | None) -> str:
        if value is None:
            return "never"
        return f"{value:.1f} dB" + (" or below" if value <= lowest_db else "")

    reached = ", ".join(f"{name} {reached_at(value)}" for name, value in thresholds.items())
    # Where the coherent demodulation reaches the share at the lowest level already, its gain is a bound.
    bound = "at least " if thresholds[AIS_COHERENT] is not None and thresholds[AIS_COHERENT] <= lowest_db else ""
    lines = [f"1. Processor time, back to back, the channel's filter from {megas(RECEIVER_RATE_HZ)} MS/s included: "
             + ", ".join(f"{costs[name]:.2f}% of one core with {name}" for name in AIS_CONFIGURATIONS)
             + f"; {AIS_FOUND_PCT:g}% of the messages reached at: {reached}"
             + ("" if gain is None else f", the coherent demodulation's gain {bound}{gain:.1f} dB")
             + f"; kept: {kept}, {costs[kept]:.2f}%, {'within' if costs[kept] < AIS_LIMIT_PCT else 'over'}"
             f" the rule's {AIS_LIMIT_PCT:g}%."]
    tally = result.tallies[kept]
    shares = []
    for channel in AIS_CHANNELS:
        found, sent = tally.at(channel, AIS_RULE_DB)
        shares.append((100 * found / sent if sent else 0.0, channel))
    lowest, where = min(shares)
    lines.append(f"2. Messages found at {AIS_RULE_DB:g} dB of C/N in 25 kHz with {kept}, on the channel that"
                 f" found fewer (channel {where}): {lowest:.1f}%: {'passes' if lowest >= AIS_FOUND_PCT else 'fails'}"
                 f" the rule's {AIS_FOUND_PCT:g}%.")
    wrong = sum(each.not_sent for each in result.tallies.values()) + result.noise
    lines.append(f"3. Messages not sent: {wrong} over the whole measure, every configuration, and"
                 f" {result.noise_s:g} s of noise alone: {'passes' if not wrong else 'fails'} the rule, which"
                 " allows none.")
    return lines


def ais_report(result: AisMeasure, options: argparse.Namespace, started: datetime, first_load: str) -> list[str]:
    """The tables and what they were measured on, in Markdown."""
    levels = ais_modulator.LEVELS_DB
    lines = [
        "# AIS's decoding: processor time and messages found (its spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {len(result.runs)} runs; seeds {options.seed} to"
        f" {options.seed + len(result.runs) - 1}; then {result.noise_s:g} s of noise alone.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- The span's channel: {ais_link.CHANNEL_WIDTH_HZ / 1e3:g} kHz at {ais_link.CHANNEL_RATE_HZ / 1e3:g} kS/s,"
        " centred between AIS 1 and AIS 2, 25 kHz on either side; each AIS channel brought to"
        f" {gmsk.RATE_HZ / 1e3:g} kS/s, {gmsk.SAMPLES_PER_BIT} samples a bit, each sampling phase decided apart.",
        f"- The configurations: {AIS_FM}, the discriminator's phases alone; {AIS_COHERENT}, the coherent"
        f" demodulation's alone; {AIS_BOTH}, the two, a message found by either returned once.",
        f"- Messages alone: each run, {options.messages} messages at each C/N of"
        f" {', '.join(f'{level:g}' for level in levels)} dB on each channel, the two channels at once, a slot"
        " free between two; class A positions, class B positions and two-slot static data of fictitious"
        f" vessels; each carrier within {ais_modulator.OFFSET_HZ / 1e3:g} kHz of its channel, each clock within"
        f" {ais_modulator.CLOCK_PPM:g} ppm, at the channel's rate. A C/N is measured in 25 kHz.",
        f"- Processor time: each run, {options.seconds:g} s of a busy scene, {AIS_PER_S:g} messages a second across"
        f" both channels in free slots drawn at random, at C/N of {ais_modulator.LEVELS_DB[2]:g} dB and above, as"
        f" a receiver's samples at {megas(RECEIVER_RATE_HZ)} MS/s; the core's channel filter, then the receiver,"
        " in the engine's blocks, each configuration on the same samples.",
        "",
        "## Verdicts",
        "",
        *ais_verdicts(result),
        "",
        "## Processor time",
        "",
        "Back to back, in % of one core per second of signal, the channel's filter included, which takes the"
        " last column's share.",
        "",
        "| Run | " + " | ".join(AIS_CONFIGURATIONS) + " | Filter | Load average |",
        "| --- | " + " | ".join("---" for _ in AIS_CONFIGURATIONS) + " | --- | --- |",
    ]
    for number, run in enumerate(result.runs, 1):
        lines.append(f"| {number} | " + " | ".join(f"{run.percent[name]:.2f}" for name in AIS_CONFIGURATIONS)
                     + f" | {run.filter_percent:.2f} | {run.load} |")
    lines += [
        "",
        "## Messages found",
        "",
        "Each channel's messages sent alone at each C/N, and those found.",
        "",
        "| Configuration | Channel | " + " | ".join(f"{level:g} dB" for level in levels) + " |",
        "| --- | --- | " + " | ".join("---" for _ in levels) + " |",
    ]
    for name in AIS_CONFIGURATIONS:
        tally = result.tallies[name]
        for channel in AIS_CHANNELS:
            lines.append(f"| {name} | {channel} | " + " | ".join(
                f"{share(*tally.at(channel, level))} of {tally.at(channel, level)[1]}" for level in levels) + " |")
    lines += [
        "",
        "## Messages returned",
        "",
        "The busy scene's messages found are those of transmissions that ended within it, without a rule.",
        "",
        "| Signal | Returned | Not sent | Returned twice | Busy scene: sent | Busy scene: found |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name in AIS_CONFIGURATIONS:
        tally = result.tallies[name]
        lines.append(f"| {name} | {tally.returned} | {tally.not_sent} | {tally.twice} | {tally.busy_sent}"
                     f" | {share(tally.busy_found, tally.busy_sent)} |")
    lines.append(f"| Noise alone, {AIS_BOTH}, {result.noise_s:g} s ({result.noise_candidates} flags read)"
                 f" | {result.noise} | {result.noise} | 0 | | |")
    wrong = [line for tally in result.tallies.values() for line in tally.wrong]
    if wrong:
        lines += ["", "Messages returned that were not sent, the first ones:", ""] + [f"- {line}" for line in wrong]
    return lines


# Pagers (docs/design/plugins.md, Pagers, the seventh plugin, Pagers' spike) -----------------------------

PAGERS_CORRECTIONS = (0, 1, 2)          # each configuration: the bits that a codeword may have corrected
PAGERS_BAUDS = tuple(pocsag.BAUDS)
PAGERS_RUNS = 3
PAGERS_PAGES = 40
PAGERS_SECONDS = 60.0
PAGERS_LIMIT_PCT = 10.0                 # rule 1: of one core, back to back, the channel's filter included
PAGERS_FOUND_PCT = 95.0                 # rule 2: of each rate's pages
PAGERS_RULE_DB = 12.0                   # at this C/N in 12.5 kHz
PAGERS_MATCH_S = 0.01                   # a page returned is one sent when its transmission is on the air then
PAGERS_TAIL_S = 1.0                     # noise after a scene, which lets its last transmission end
PAGERS_CHANNEL = ChannelInput(0.0, pocsag.CHANNEL_WIDTH_HZ, pocsag.CHANNEL_RATE_HZ,
                              transition_hz=pocsag.CHANNEL_TRANSITION_HZ)


def corrected_name(corrections: int) -> str:
    return f"{corrections} bit{'' if corrections == 1 else 's'} corrected"


@dataclass
class PagersTally:
    """What the pages returned with one configuration tell: each rate's
    pages sent and found at each C/N; the pages returned, those that no
    transmission on the air then carries, and those returned twice; over
    the busy scene, the pages sent and found; and the pages found by the
    bits corrected among their codewords."""

    sent: Counter = field(default_factory=Counter)
    found: Counter = field(default_factory=Counter)
    returned: int = 0
    not_sent: int = 0
    twice: int = 0
    busy_sent: int = 0
    busy_found: int = 0
    corrected: Counter = field(default_factory=Counter)
    wrong: list[str] = field(default_factory=list)

    def match(self, scene: Any, pages: Sequence[pocsag.Page]) -> set[tuple[int, int]]:
        """The pages of ``scene`` that ``pages`` carry, by their
        transmission's index and their own; the others counted as not
        sent or twice. The scene's transmissions come one at a time."""
        starts = [each.start / scene.rate_hz for each in scene.transmissions]
        found: set[tuple[int, int]] = set()
        for page in pages:
            self.returned += 1
            hits = []
            index = bisect.bisect_right(starts, page.time_s + PAGERS_MATCH_S) - 1
            if index >= 0:
                each = scene.transmissions[index]
                if (each.baud, each.inverted) == (page.baud, page.inverted) \
                        and page.time_s <= each.end(scene.rate_hz) / scene.rate_hz + PAGERS_MATCH_S:
                    hits = [(index, number) for number, sent in enumerate(each.pages)
                            if (sent.address, sent.function, sent.words) == (page.address, page.function, page.words)]
            fresh = [hit for hit in hits if hit not in found]
            if fresh:
                found.add(fresh[0])
                self.corrected[page.corrected] += 1
            elif hits:
                self.twice += 1
            else:
                self.not_sent += 1
                if len(self.wrong) < 10:
                    self.wrong.append(f"{page.baud} bauds{', inverted' if page.inverted else ''}, address"
                                      f" {page.address}, function {page.function}, {len(page.words)} words,"
                                      f" {page.corrected} bits corrected, at {page.time_s:.3f} s")
        return found

    def add_alone(self, scene: Any, pages: Sequence[pocsag.Page]) -> None:
        found = self.match(scene, pages)
        for index, each in enumerate(scene.transmissions):
            for number in range(len(each.pages)):
                self.sent[(each.baud, each.level_db)] += 1
                self.found[(each.baud, each.level_db)] += (index, number) in found

    def add_busy(self, scene: Any, pages: Sequence[pocsag.Page], end: int) -> None:
        """The busy scene's pages, those whose transmission ended before
        sample ``end`` counted as sent, all of them matched."""
        found = self.match(scene, pages)
        for index, each in enumerate(scene.transmissions):
            if each.end(scene.rate_hz) < end:
                self.busy_sent += len(each.pages)
                self.busy_found += sum((index, number) in found for number in range(len(each.pages)))

    def at(self, baud: int, level_db: float) -> tuple[int, int]:
        return self.found[(baud, level_db)], self.sent[(baud, level_db)]

    def threshold_db(self, baud: int) -> float | None:
        """The C/N at which the rate's pages are found at
        ``PAGERS_FOUND_PCT``, between the levels measured: None when they
        never are, the lowest level when they are there already."""
        levels = pagers_modulator.LEVELS_DB
        shares = []
        for level in levels:
            found, sent = self.at(baud, level)
            shares.append(100 * found / sent if sent else 0.0)
        if shares[0] >= PAGERS_FOUND_PCT:
            return levels[0]
        for low in range(len(levels) - 1, 0, -1):
            if shares[low - 1] < PAGERS_FOUND_PCT <= shares[low]:
                if all(share >= PAGERS_FOUND_PCT for share in shares[low:]):
                    fraction = (PAGERS_FOUND_PCT - shares[low - 1]) / (shares[low] - shares[low - 1])
                    return levels[low - 1] + fraction * (levels[low] - levels[low - 1])
                break
        return None


def decode_pagers(scene: Any, progress: Callable[[str], None] | None = None
                  ) -> tuple[dict[int, list[pocsag.Page]], dict[int, pocsag.Receiver]]:
    """The pages that each configuration's receiver returns over a whole
    scene at the channel's rate, through the core's channel filter, block
    after block of the engine's size, then noise that lets the last
    transmission end; and the receivers."""
    filtering = _Channel(PAGERS_CHANNEL, 0.0, scene.rate_hz, 1.0)
    receivers = {corrections: pocsag.Receiver(filtering.rate_hz, corrections) for corrections in PAGERS_CORRECTIONS}
    pages: dict[int, list[pocsag.Page]] = {corrections: [] for corrections in PAGERS_CORRECTIONS}
    step = round(scene.rate_hz / FRAME_RATE)
    end = scene.end + round(PAGERS_TAIL_S * scene.rate_hz)
    for start in range(0, end, step):
        samples = filtering.filter.process(scene.block(start, min(step, end - start)))
        for corrections, receiver in receivers.items():
            pages[corrections] += receiver.process(samples)
        if progress is not None and start and start // step % round(600 * FRAME_RATE) == 0:
            progress(f"  {start / scene.rate_hz / 60:.0f} min of noise")
    return pages, receivers


@dataclass
class PagersRun:
    """A run's processor time with each configuration, in % of one core,
    the channel's filter included, the filter's alone, and the load
    average at its end."""

    percent: dict[int, float]
    filter_percent: float
    load: str


def time_pagers(seconds: float, seed: int, tallies: dict[int, PagersTally],
                progress: Callable[[str], None]) -> tuple[dict[int, float], float]:
    """The channel from a receiver's samples at 2.4 MS/s on the busy
    scene: the core's filter, then each configuration's receiver on its
    output, in the engine's blocks, the samples made beforehand each
    block: % of one core for each, the filter included, and the filter's
    alone. The pages returned are checked against the scene."""
    size = block_size(RECEIVER_RATE_HZ)
    blocks = max(1, round(seconds * FRAME_RATE))
    scene = pagers_modulator.busy(RECEIVER_RATE_HZ, blocks * size / RECEIVER_RATE_HZ + 1, seed)
    filtering = _Channel(PAGERS_CHANNEL, 0.0, RECEIVER_RATE_HZ, 1.0)
    receivers = {corrections: pocsag.Receiver(filtering.rate_hz, corrections) for corrections in PAGERS_CORRECTIONS}
    spent = Counter()
    filtered = 0
    pages: dict[int, list[pocsag.Page]] = {corrections: [] for corrections in PAGERS_CORRECTIONS}
    for index in range(blocks):
        samples = scene.block(index * size, size)
        began = time.thread_time_ns()
        channel_samples = filtering.filter.process(samples)
        filtered += time.thread_time_ns() - began
        for corrections, receiver in receivers.items():
            began = time.thread_time_ns()
            pages[corrections] += receiver.process(channel_samples)
            spent[corrections] += time.thread_time_ns() - began
        if (index + 1) % round(10 * FRAME_RATE) == 0:
            progress(f"  {(index + 1) / FRAME_RATE:.0f} s of the busy scene")
    # A transmission's last pages come once the next codeword's time has passed, well within this.
    end = blocks * size - round(0.2 * scene.rate_hz)
    for corrections in PAGERS_CORRECTIONS:
        tallies[corrections].add_busy(scene, pages[corrections], end)
    period = blocks * size / RECEIVER_RATE_HZ
    return ({corrections: (spent[corrections] + filtered) / 1e9 / period * 100 for corrections in PAGERS_CORRECTIONS},
            filtered / 1e9 / period * 100)


@dataclass
class PagersMeasure:
    """Every run's figures, each configuration's tally, and the noise
    alone: the pages returned by each configuration, the synchronisation
    codewords that the search found and the transmissions opened."""

    runs: list[PagersRun] = field(default_factory=list)
    tallies: dict[int, PagersTally] = field(
        default_factory=lambda: {corrections: PagersTally() for corrections in PAGERS_CORRECTIONS})
    noise: dict[int, int] = field(default_factory=dict)
    noise_s: float = 0.0
    noise_candidates: int = 0
    noise_opened: int = 0


def measure_pagers(options: argparse.Namespace, progress: Callable[[str], None]) -> PagersMeasure:
    result = PagersMeasure()
    for number in range(options.runs):
        seed = options.seed + number
        progress(f"Run {number + 1} of {options.runs}")
        progress("  pages at each C/N and rate")
        scene = pagers_modulator.alone(pocsag.CHANNEL_RATE_HZ, options.pages, seed)
        pages, _ = decode_pagers(scene)
        for corrections in PAGERS_CORRECTIONS:
            result.tallies[corrections].add_alone(scene, pages[corrections])
        progress("  processor time on the busy scene")
        percent, filter_percent = time_pagers(options.seconds, seed + 10_000, result.tallies, progress)
        result.runs.append(PagersRun(percent, filter_percent, load()))
    result.noise_s = options.noise_s
    progress(f"Noise alone, {options.noise_s:g} s")
    quiet = pagers_modulator.quiet(pocsag.CHANNEL_RATE_HZ, options.noise_s, options.seed)
    pages, receivers = decode_pagers(quiet, progress)
    result.noise = {corrections: len(pages[corrections]) for corrections in PAGERS_CORRECTIONS}
    # The search and the transmissions do not depend on the corrections.
    result.noise_candidates = receivers[pocsag.MAX_CORRECTIONS].candidates
    result.noise_opened = receivers[pocsag.MAX_CORRECTIONS].opened
    return result


def pagers_costs(result: PagersMeasure) -> dict[int, float]:
    return {corrections: statistics.median(run.percent[corrections] for run in result.runs)
            for corrections in PAGERS_CORRECTIONS}


def pagers_wrong(result: PagersMeasure) -> dict[int, int]:
    """Each configuration's pages returned that were not sent, over the
    whole measure and the noise alone."""
    return {corrections: result.tallies[corrections].not_sent + result.noise.get(corrections, 0)
            for corrections in PAGERS_CORRECTIONS}


def pagers_kept(result: PagersMeasure) -> int | None:
    """The most bits corrected a codeword among the configurations that
    return no page that was not sent: None when none passes."""
    passing = [corrections for corrections, wrong in pagers_wrong(result).items() if not wrong]
    return max(passing) if passing else None


def pagers_verdicts(result: PagersMeasure) -> list[str]:
    """Each rule's outcome, the second with the configuration kept, or the
    one that corrects the most where none is."""
    costs = pagers_costs(result)
    kept = pagers_kept(result)
    shown = pocsag.MAX_CORRECTIONS if kept is None else kept
    lowest_db = pagers_modulator.LEVELS_DB[0]

    def reached_at(value: float | None) -> str:
        if value is None:
            return "never"
        return f"{value:.1f} dB" + (" or below" if value <= lowest_db else "")

    lines = [f"1. Processor time, back to back, the three rates and both polarities at once, the channel's filter"
             f" from {megas(RECEIVER_RATE_HZ)} MS/s included: "
             + ", ".join(f"{costs[corrections]:.2f}% of one core with {corrected_name(corrections)}"
                         for corrections in PAGERS_CORRECTIONS)
             + f"; with {corrected_name(shown)}, {'within' if costs[shown] < PAGERS_LIMIT_PCT else 'over'} the"
             f" rule's {PAGERS_LIMIT_PCT:g}%."]
    tally = result.tallies[shown]
    shares = []
    for baud in PAGERS_BAUDS:
        found, sent = tally.at(baud, PAGERS_RULE_DB)
        shares.append((100 * found / sent if sent else 0.0, baud))
    lowest, where = min(shares)
    reached = ", ".join(f"{baud} bauds {reached_at(tally.threshold_db(baud))}" for baud in PAGERS_BAUDS)
    lines.append(f"2. Pages found at {PAGERS_RULE_DB:g} dB of C/N in 12.5 kHz with {corrected_name(shown)}, at the"
                 f" rate that found fewer ({where} bauds): {lowest:.1f}%:"
                 f" {'passes' if lowest >= PAGERS_FOUND_PCT else 'fails'} the rule's {PAGERS_FOUND_PCT:g}%;"
                 f" {PAGERS_FOUND_PCT:g}% of the pages reached at: {reached}.")
    wrong = pagers_wrong(result)
    lines.append(f"3. Pages not sent, over the whole measure and {result.noise_s:g} s of noise alone: "
                 + ", ".join(f"{wrong[corrections]} with {corrected_name(corrections)}"
                             for corrections in PAGERS_CORRECTIONS)
                 + (f"; kept: {corrected_name(kept)}, the most that passes the rule, which allows none."
                    if kept is not None else "; none passes the rule, which allows none: the checks are to be"
                                             " tightened."))
    return lines


def pagers_report(result: PagersMeasure, options: argparse.Namespace, started: datetime,
                  first_load: str) -> list[str]:
    """The tables and what they were measured on, in Markdown."""
    levels = pagers_modulator.LEVELS_DB
    lines = [
        "# POCSAG's decoding: processor time and pages found (the pagers' spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {len(result.runs)} runs; seeds {options.seed} to"
        f" {options.seed + len(result.runs) - 1}; then {result.noise_s:g} s of noise alone.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- The channel: {pocsag.CHANNEL_WIDTH_HZ / 1e3:g} kHz at {pocsag.CHANNEL_RATE_HZ / 1e3:g} kS/s through the"
        " core's channel filter; each rate's bits summed from the FM discriminator at every sample, the three"
        f" rates, {', '.join(str(baud) for baud in PAGERS_BAUDS)} bauds, and both polarities at once.",
        "- The configurations: a codeword corrected of no bit, of one at most and of two at most, its parity bit"
        " counted.",
        f"- Pages: each run, {options.pages} pages at each C/N of {', '.join(f'{level:g}' for level in levels)} dB"
        " at each rate, one to four in a transmission, the transmissions one after another in a random order,"
        " each after a preamble of 576 bits, inverted or not; numeric, alphanumeric and tone-only pages to"
        f" fictitious addresses; each carrier within {pagers_modulator.OFFSET_HZ / 1e3:g} kHz of the channel's"
        f" centre, each clock within {pagers_modulator.CLOCK_PPM:g} ppm, at the channel's rate. A C/N is measured"
        " in 12.5 kHz.",
        f"- Processor time: each run, {options.seconds:g} s of a busy channel, one transmission of one to eight"
        " pages after another, 50 to 500 ms apart, at a rate drawn among the three and C/N of"
        f" {pagers_modulator.LEVELS_DB[3]:g} dB and above, as a receiver's samples at {megas(RECEIVER_RATE_HZ)}"
        " MS/s; the core's channel filter, then each configuration's receiver on its output, in the engine's"
        " blocks.",
        "",
        "## Verdicts",
        "",
        *pagers_verdicts(result),
        "",
        "## Processor time",
        "",
        "Back to back, in % of one core per second of signal, the channel's filter included, which takes the"
        " last column's share.",
        "",
        "| Run | " + " | ".join(corrected_name(corrections) for corrections in PAGERS_CORRECTIONS)
        + " | Filter | Load average |",
        "| --- | " + " | ".join("---" for _ in PAGERS_CORRECTIONS) + " | --- | --- |",
    ]
    for number, run in enumerate(result.runs, 1):
        lines.append(f"| {number} | " + " | ".join(f"{run.percent[corrections]:.2f}"
                                                   for corrections in PAGERS_CORRECTIONS)
                     + f" | {run.filter_percent:.2f} | {run.load} |")
    lines += [
        "",
        "## Pages found",
        "",
        "Each rate's pages sent at each C/N, and those found.",
        "",
        "| Configuration | Rate | " + " | ".join(f"{level:g} dB" for level in levels) + " |",
        "| --- | --- | " + " | ".join("---" for _ in levels) + " |",
    ]
    for corrections in PAGERS_CORRECTIONS:
        tally = result.tallies[corrections]
        for baud in PAGERS_BAUDS:
            lines.append(f"| {corrected_name(corrections)} | {baud} bauds | " + " | ".join(
                f"{share(*tally.at(baud, level))} of {tally.at(baud, level)[1]}" for level in levels) + " |")
    lines += [
        "",
        "## Pages returned",
        "",
        "The busy scene's pages found are those of transmissions that ended within it, without a rule; the"
        " last column gives the pages found by the bits corrected among their codewords.",
        "",
        "| Signal | Returned | Not sent | Returned twice | Busy scene: sent | Busy scene: found | Bits corrected |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for corrections in PAGERS_CORRECTIONS:
        tally = result.tallies[corrections]
        bits = ", ".join(f"{count}: {tally.corrected[count]}" for count in sorted(tally.corrected))
        lines.append(f"| {corrected_name(corrections)} | {tally.returned} | {tally.not_sent} | {tally.twice}"
                     f" | {tally.busy_sent} | {share(tally.busy_found, tally.busy_sent)} | {bits} |")
    for corrections in PAGERS_CORRECTIONS:
        count = result.noise.get(corrections, 0)
        lines.append(f"| Noise alone, {corrected_name(corrections)}, {result.noise_s:g} s | {count} | {count} | 0"
                     " | | | |")
    lines += ["", f"Over the noise alone, the search found {result.noise_candidates} synchronisation codewords and"
                  f" opened {result.noise_opened} transmissions."]
    wrong = [line for tally in result.tallies.values() for line in tally.wrong]
    if wrong:
        lines += ["", "Pages returned that were not sent, the first ones:", ""] + [f"- {line}" for line in wrong]
    return lines


# FLEX (docs/design/plugins.md, FLEX in Pagers) ---------------------------------------------------------

FLEX_MODES = tuple(flex_modulator.MODES)
FLEX_RUNS = 3
FLEX_MESSAGES = 30
FLEX_SECONDS = 60.0
FLEX_LIMIT_PCT = 10.0                   # rule 1: POCSAG and FLEX together, the channel's filter included
FLEX_FOUND_PCT = 95.0                   # rule 2: of each mode's messages
FLEX_RULE_DB = {2: 12.0, 4: 18.0}       # at this C/N in 12.5 kHz, by the mode's levels
FLEX_MATCH_S = 0.01


def mode_name(mode: tuple[int, int]) -> str:
    baud, levels = mode
    return f"{baud * (2 if levels == 4 else 1)} bit/s, {levels}-FSK"


@dataclass
class FlexTally:
    """What the messages returned with one configuration tell: each
    mode's messages sent and found at each C/N; the messages returned,
    those that no transmission on the air then carries, those returned
    twice, and a group's messages returned to some of its capcodes alone,
    whose short instructions to the others were lost, its text whole;
    over the busy scene, the messages sent and found."""

    sent: Counter = field(default_factory=Counter)
    found: Counter = field(default_factory=Counter)
    returned: int = 0
    not_sent: int = 0
    twice: int = 0
    partial: int = 0
    busy_sent: int = 0
    busy_found: int = 0
    wrong: list[str] = field(default_factory=list)

    def match(self, scene: Any, messages: Sequence[flex.Message]) -> set[tuple[int, int]]:
        """The messages of ``scene`` that ``messages`` carry, by their
        transmission's index and their own; the others counted as not
        sent or twice. The scene's transmissions come one at a time."""
        starts = [each.start / scene.rate_hz for each in scene.transmissions]
        found: set[tuple[int, int]] = set()
        for message in messages:
            self.returned += 1
            hits = []
            partial = False
            index = bisect.bisect_right(starts, message.time_s + FLEX_MATCH_S) - 1
            if index >= 0:
                each = scene.transmissions[index]
                if each.frames[0].mode == (message.baud, message.levels) \
                        and message.time_s <= each.end(scene.rate_hz) / scene.rate_hz + FLEX_MATCH_S:
                    hits = [(index, number) for number, sent in enumerate(each.messages)
                            if (sent.capcodes, sent.kind, sent.text) == (message.capcodes, message.kind, message.text)]
                    partial = any((sent.kind, sent.text) == (message.kind, message.text)
                                  and set(message.capcodes) < set(sent.capcodes) for sent in each.messages)
            fresh = [hit for hit in hits if hit not in found]
            if fresh:
                found.add(fresh[0])
            elif hits:
                self.twice += 1
            elif partial and message.capcodes:
                self.partial += 1
            else:
                self.not_sent += 1
                if len(self.wrong) < 10:
                    self.wrong.append(f"{message.mode}, phase {message.phase}, capcodes {message.capcodes},"
                                      f" {message.kind}, {len(message.text)} characters, {message.corrected} bits"
                                      f" corrected, at {message.time_s:.3f} s")
        return found

    def add_alone(self, scene: Any, messages: Sequence[flex.Message]) -> None:
        found = self.match(scene, messages)
        for index, each in enumerate(scene.transmissions):
            for number in range(len(each.messages)):
                self.sent[(each.frames[0].mode, each.level_db)] += 1
                self.found[(each.frames[0].mode, each.level_db)] += (index, number) in found

    def add_busy(self, scene: Any, messages: Sequence[flex.Message], end: int) -> None:
        found = self.match(scene, messages)
        for index, each in enumerate(scene.transmissions):
            if each.end(scene.rate_hz) < end:
                self.busy_sent += len(each.messages)
                self.busy_found += sum((index, number) in found for number in range(len(each.messages)))

    def at(self, mode: tuple[int, int], level_db: float) -> tuple[int, int]:
        return self.found[(mode, level_db)], self.sent[(mode, level_db)]

    def threshold_db(self, mode: tuple[int, int]) -> float | None:
        """The C/N at which the mode's messages are found at
        ``FLEX_FOUND_PCT``, between the levels measured, as the pagers'."""
        levels = flex_modulator.LEVELS_DB
        shares = []
        for level in levels:
            found, sent = self.at(mode, level)
            shares.append(100 * found / sent if sent else 0.0)
        if shares[0] >= FLEX_FOUND_PCT:
            return levels[0]
        for low in range(len(levels) - 1, 0, -1):
            if shares[low - 1] < FLEX_FOUND_PCT <= shares[low]:
                if all(value >= FLEX_FOUND_PCT for value in shares[low:]):
                    fraction = (FLEX_FOUND_PCT - shares[low - 1]) / (shares[low] - shares[low - 1])
                    return levels[low - 1] + fraction * (levels[low] - levels[low - 1])
                break
        return None


def decode_flex(scene: Any, progress: Callable[[str], None] | None = None
                ) -> tuple[dict[int, list[flex.Message]], dict[int, flex.Receiver], int]:
    """The messages that each configuration's receiver returns over a
    whole scene at the channel's rate, through the core's channel filter,
    block after block of the engine's size, then noise that lets the last
    frame end; the receivers; and how many pages POCSAG's receiver returns
    meanwhile, but over the noise alone, which its own measure covers."""
    filtering = _Channel(PAGERS_CHANNEL, 0.0, scene.rate_hz, 1.0)
    receivers = {corrections: flex.Receiver(filtering.rate_hz, corrections) for corrections in PAGERS_CORRECTIONS}
    pagers = pocsag.Receiver(filtering.rate_hz) if scene.transmissions else None
    pages = 0
    messages: dict[int, list[flex.Message]] = {corrections: [] for corrections in PAGERS_CORRECTIONS}
    step = round(scene.rate_hz / FRAME_RATE)
    end = scene.end + round(2 * flex_modulator.FRAME_S * scene.rate_hz)
    for start in range(0, end, step):
        samples = filtering.filter.process(scene.block(start, min(step, end - start)))
        for corrections, receiver in receivers.items():
            messages[corrections] += receiver.process(samples)
        if pagers is not None:
            pages += len(pagers.process(samples))
        if progress is not None and start and start // step % round(600 * FRAME_RATE) == 0:
            progress(f"  {start / scene.rate_hz / 60:.0f} min of noise")
    return messages, receivers, pages


@dataclass
class FlexRun:
    """A run's processor time, in % of one core, the channel's filter
    and POCSAG's receiver included, with each FLEX configuration; the
    filter's alone and POCSAG's alone; and the load average at its end."""

    percent: dict[int, float]
    filter_percent: float
    pocsag_percent: float
    load: str


def time_flex(seconds: float, seed: int, tallies: dict[int, FlexTally],
              progress: Callable[[str], None]) -> tuple[dict[int, float], float, float, int]:
    """The channel from a receiver's samples at 2.4 MS/s on the busy
    scene: the core's filter, POCSAG's receiver, as Pagers runs it, and
    each FLEX configuration's receiver on its output, in the engine's
    blocks: % of one core for each with the filter and POCSAG's, the
    filter's alone and POCSAG's alone; and how many pages POCSAG's
    returned. The messages returned are checked against the scene."""
    size = block_size(RECEIVER_RATE_HZ)
    blocks = max(1, round(seconds * FRAME_RATE))
    scene = flex_modulator.busy(RECEIVER_RATE_HZ, blocks * size / RECEIVER_RATE_HZ + 1, seed)
    filtering = _Channel(PAGERS_CHANNEL, 0.0, RECEIVER_RATE_HZ, 1.0)
    pagers = pocsag.Receiver(filtering.rate_hz)
    receivers = {corrections: flex.Receiver(filtering.rate_hz, corrections) for corrections in PAGERS_CORRECTIONS}
    spent = Counter()
    filtered = paged = pages = 0
    messages: dict[int, list[flex.Message]] = {corrections: [] for corrections in PAGERS_CORRECTIONS}
    for index in range(blocks):
        samples = scene.block(index * size, size)
        began = time.thread_time_ns()
        channel_samples = filtering.filter.process(samples)
        filtered += time.thread_time_ns() - began
        began = time.thread_time_ns()
        returned = pagers.process(channel_samples)
        paged += time.thread_time_ns() - began
        pages += len(returned)
        for corrections, receiver in receivers.items():
            began = time.thread_time_ns()
            messages[corrections] += receiver.process(channel_samples)
            spent[corrections] += time.thread_time_ns() - began
        if (index + 1) % round(10 * FRAME_RATE) == 0:
            progress(f"  {(index + 1) / FRAME_RATE:.0f} s of the busy scene")
    end = blocks * size - round(2 * flex_modulator.FRAME_S * scene.rate_hz)
    for corrections in PAGERS_CORRECTIONS:
        tallies[corrections].add_busy(scene, messages[corrections], end)
    period = blocks * size / RECEIVER_RATE_HZ
    return ({corrections: (spent[corrections] + filtered + paged) / 1e9 / period * 100
             for corrections in PAGERS_CORRECTIONS},
            filtered / 1e9 / period * 100, paged / 1e9 / period * 100, pages)


@dataclass
class FlexMeasure:
    """Every run's figures, each configuration's tally, the pages that
    POCSAG's receiver returned on the same scenes, where none was sent,
    and the noise alone: the messages returned by each configuration, the
    markers that the search found and the frames whose Frame Information
    Word passed."""

    runs: list[FlexRun] = field(default_factory=list)
    tallies: dict[int, FlexTally] = field(
        default_factory=lambda: {corrections: FlexTally() for corrections in PAGERS_CORRECTIONS})
    pocsag_pages: int = 0
    noise: dict[int, int] = field(default_factory=dict)
    noise_s: float = 0.0
    noise_candidates: int = 0
    noise_frames: int = 0


def measure_flex(options: argparse.Namespace, progress: Callable[[str], None]) -> FlexMeasure:
    result = FlexMeasure()
    for number in range(options.runs):
        seed = options.seed + number
        progress(f"Run {number + 1} of {options.runs}")
        progress("  messages at each C/N in each mode")
        scene = flex_modulator.alone(flex.CHANNEL_RATE_HZ, options.messages, seed)
        messages, _, pages = decode_flex(scene)
        for corrections in PAGERS_CORRECTIONS:
            result.tallies[corrections].add_alone(scene, messages[corrections])
        progress("  processor time on the busy scene")
        percent, filter_percent, pocsag_percent, busy_pages = time_flex(options.seconds, seed + 10_000,
                                                                        result.tallies, progress)
        result.pocsag_pages += pages + busy_pages
        result.runs.append(FlexRun(percent, filter_percent, pocsag_percent, load()))
    result.noise_s = options.noise_s
    progress(f"Noise alone, {options.noise_s:g} s")
    quiet = flex_modulator.quiet(flex.CHANNEL_RATE_HZ, options.noise_s, options.seed)
    messages, receivers, _ = decode_flex(quiet, progress)
    result.noise = {corrections: len(messages[corrections]) for corrections in PAGERS_CORRECTIONS}
    # The search does not depend on the corrections; the frames found do, through the Frame Information Word.
    result.noise_candidates = receivers[flex.MAX_CORRECTIONS].candidates
    result.noise_frames = receivers[flex.MAX_CORRECTIONS].frames
    return result


def flex_costs(result: FlexMeasure) -> dict[int, float]:
    return {corrections: statistics.median(run.percent[corrections] for run in result.runs)
            for corrections in PAGERS_CORRECTIONS}


def flex_wrong(result: FlexMeasure) -> dict[int, int]:
    return {corrections: result.tallies[corrections].not_sent + result.noise.get(corrections, 0)
            for corrections in PAGERS_CORRECTIONS}


def flex_kept(result: FlexMeasure) -> int | None:
    """The most bits corrected a codeword among the configurations that
    return no message that was not sent: None when none passes."""
    passing = [corrections for corrections, wrong in flex_wrong(result).items() if not wrong]
    return max(passing) if passing else None


def flex_verdicts(result: FlexMeasure) -> list[str]:
    """Each rule's outcome, the second with the configuration kept, or the
    one that corrects the most where none is."""
    costs = flex_costs(result)
    kept = flex_kept(result)
    shown = flex.MAX_CORRECTIONS if kept is None else kept
    lowest_db = flex_modulator.LEVELS_DB[0]

    def reached_at(value: float | None) -> str:
        if value is None:
            return "never"
        return f"{value:.1f} dB" + (" or below" if value <= lowest_db else "")

    lines = [f"1. Processor time, back to back, POCSAG's and FLEX's receivers together, the channel's filter from"
             f" {megas(RECEIVER_RATE_HZ)} MS/s included: "
             + ", ".join(f"{costs[corrections]:.2f}% of one core with {corrected_name(corrections)} in FLEX"
                         for corrections in PAGERS_CORRECTIONS)
             + f"; with {corrected_name(shown)}, {'within' if costs[shown] < FLEX_LIMIT_PCT else 'over'} the"
             f" rule's {FLEX_LIMIT_PCT:g}%."]
    tally = result.tallies[shown]
    shares = []
    for mode in FLEX_MODES:
        found, sent = tally.at(mode, FLEX_RULE_DB[mode[1]])
        shares.append((100 * found / sent if sent else 0.0, mode))
    lowest, where = min(shares)
    reached = ", ".join(f"{mode_name(mode)} {reached_at(tally.threshold_db(mode))}" for mode in FLEX_MODES)
    lines.append(f"2. Messages found at {FLEX_RULE_DB[2]:g} dB of C/N in 12.5 kHz in 2-FSK and"
                 f" {FLEX_RULE_DB[4]:g} dB in 4-FSK with {corrected_name(shown)}, in the mode that found fewer"
                 f" ({mode_name(where)}): {lowest:.1f}%:"
                 f" {'passes' if lowest >= FLEX_FOUND_PCT else 'fails'} the rule's {FLEX_FOUND_PCT:g}%;"
                 f" {FLEX_FOUND_PCT:g}% of the messages reached at: {reached}.")
    wrong = flex_wrong(result)
    lines.append(f"3. Messages not sent, over the whole measure and {result.noise_s:g} s of noise alone: "
                 + ", ".join(f"{wrong[corrections]} with {corrected_name(corrections)}"
                             for corrections in PAGERS_CORRECTIONS)
                 + (f"; kept: {corrected_name(kept)}, the most that passes the rule, which allows none."
                    if kept is not None else "; none passes the rule, which allows none: the checks are to be"
                                             " tightened.")
                 + f" Pages that POCSAG's receiver returned on the same scenes, none sent: {result.pocsag_pages}:"
                   f" {'fails' if result.pocsag_pages else 'passes'}.")
    return lines


def flex_report(result: FlexMeasure, options: argparse.Namespace, started: datetime, first_load: str) -> list[str]:
    """The tables and what they were measured on, in Markdown."""
    levels = flex_modulator.LEVELS_DB
    lines = [
        "# FLEX's decoding: processor time and messages found (FLEX's spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {len(result.runs)} runs; seeds {options.seed} to"
        f" {options.seed + len(result.runs) - 1}; then {result.noise_s:g} s of noise alone.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- The channel: Pagers', {pocsag.CHANNEL_WIDTH_HZ / 1e3:g} kHz at {flex.CHANNEL_RATE_HZ / 1e3:g} kS/s"
        " through the core's channel filter; the synchronisation sought at every sample in both polarities, the"
        " frame's symbols summed from the FM discriminator, its timing followed block after block.",
        "- The configurations: a codeword corrected of no bit, of one at most and of two at most, its parity bit"
        " counted.",
        f"- Messages: each run, {options.messages} messages at each C/N of"
        f" {', '.join(f'{level:g}' for level in levels)} dB in each mode, one to four in a transmission of as"
        " many frames as they take, a fragmented message or a group's in some, the transmissions one after"
        " another in a random order, inverted or not; alphanumeric, numeric, short, tone-only and binary"
        f" messages to fictitious capcodes; each carrier within {flex_modulator.OFFSET_HZ / 1e3:g} kHz of the"
        f" channel's centre, each clock within {flex_modulator.CLOCK_PPM:g} ppm. A C/N is measured in 12.5 kHz.",
        f"- Processor time: each run, {options.seconds:g} s of a busy channel, one transmission after another,"
        f" 50 to 500 ms apart, in a mode drawn among the four and at C/N of {flex_modulator.LEVELS_DB[3]:g} dB and"
        f" above, as a receiver's samples at {megas(RECEIVER_RATE_HZ)} MS/s; the core's channel filter, POCSAG's"
        " receiver and each configuration's FLEX receiver on its output, in the engine's blocks.",
        "",
        "## Verdicts",
        "",
        *flex_verdicts(result),
        "",
        "## Processor time",
        "",
        "Back to back, in % of one core per second of signal, the channel's filter and POCSAG's receiver"
        " included, which take the last columns' shares.",
        "",
        "| Run | " + " | ".join(corrected_name(corrections) for corrections in PAGERS_CORRECTIONS)
        + " | Filter | POCSAG | Load average |",
        "| --- | " + " | ".join("---" for _ in PAGERS_CORRECTIONS) + " | --- | --- | --- |",
    ]
    for number, run in enumerate(result.runs, 1):
        lines.append(f"| {number} | " + " | ".join(f"{run.percent[corrections]:.2f}"
                                                   for corrections in PAGERS_CORRECTIONS)
                     + f" | {run.filter_percent:.2f} | {run.pocsag_percent:.2f} | {run.load} |")
    lines += [
        "",
        "## Messages found",
        "",
        "Each mode's messages sent at each C/N, and those found.",
        "",
        "| Configuration | Mode | " + " | ".join(f"{level:g} dB" for level in levels) + " |",
        "| --- | --- | " + " | ".join("---" for _ in levels) + " |",
    ]
    for corrections in PAGERS_CORRECTIONS:
        tally = result.tallies[corrections]
        for mode in FLEX_MODES:
            lines.append(f"| {corrected_name(corrections)} | {mode_name(mode)} | " + " | ".join(
                f"{share(*tally.at(mode, level))} of {tally.at(mode, level)[1]}" for level in levels) + " |")
    lines += [
        "",
        "## Messages returned",
        "",
        "The busy scene's messages found are those of transmissions that ended within it, without a rule. A"
        " group's message to some of its capcodes alone, the short instructions to the others lost, its text"
        " whole, is neither found nor not sent.",
        "",
        "| Signal | Returned | Not sent | Returned twice | A group's, capcodes missing | Busy scene: sent"
        " | Busy scene: found |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for corrections in PAGERS_CORRECTIONS:
        tally = result.tallies[corrections]
        lines.append(f"| {corrected_name(corrections)} | {tally.returned} | {tally.not_sent} | {tally.twice}"
                     f" | {tally.partial} | {tally.busy_sent} | {share(tally.busy_found, tally.busy_sent)} |")
    for corrections in PAGERS_CORRECTIONS:
        count = result.noise.get(corrections, 0)
        lines.append(f"| Noise alone, {corrected_name(corrections)}, {result.noise_s:g} s | {count} | {count} | 0"
                     " | 0 | | |")
    lines += ["", f"Over the noise alone, the search found {result.noise_candidates} markers, and"
                  f" {result.noise_frames} frames passed their Frame Information Word."]
    wrong = [line for tally in result.tallies.values() for line in tally.wrong]
    if wrong:
        lines += ["", "Messages returned that were not sent, the first ones:", ""] + [f"- {line}" for line in wrong]
    return lines


# Meteor-M (docs/design/plugins.md, Meteor-M's spike) -----------------------------------------------------

METEOR_MODES = tuple(lrpt_modulator.SYMBOL_RATES_HZ)
METEOR_RUNS = 2
METEOR_SECONDS = 60.0
METEOR_PASS_S = 12 * 60.0                   # rule 1: a pass this long decoded within as long of one core
METEOR_RECORDING_PCT = 5.0                  # rule 1: recording the channel, of one core
METEOR_FOUND_PCT = 95.0                     # rule 2: of the image's lines
METEOR_RULE_DB = 4.0                        # at this C/N in 150 kHz
METEOR_OFFSET_HZ = 1500.0                   # the carrier's offset, drawn within this
METEOR_TOLERANCE = 2                        # a strip found differs from the one sent by this at most
METEOR_NOISE_PIECE_S = 60.0                 # the noise alone demodulated a piece at a time
METEOR_LOCK_EVERY_S = 5.0                   # the tab's lock: the fourth power's line computed every this
METEOR_RESERVED_RATE_HZ = 1_024_000.0       # rule 1: the receiver reserved for a pass, recorded from this rate
METEOR_RECORDING_RATES_HZ = (METEOR_RESERVED_RATE_HZ, RECEIVER_RATE_HZ)
METEOR_CHANNEL = ChannelInput(0.0, 140_000.0, lrpt_modulator.CHANNEL_RATE_HZ)
METEOR_LATENCY_S = ((lrpt.BRANCHES - 1) * lrpt.BRANCH_DELAY) / lrpt.coded_bits_per_s()


@dataclass
class MeteorTally:
    """One mode's passes: at each C/N, the channels' lines carried and
    found; the strips returned that differ from those sent; the frames
    carried, found and corrected; the decoding's processor time and the
    signal's seconds."""

    lines: Counter = field(default_factory=Counter)
    found: Counter = field(default_factory=Counter)
    wrong: int = 0
    frames: Counter = field(default_factory=Counter)
    frames_found: Counter = field(default_factory=Counter)
    frames_corrected: Counter = field(default_factory=Counter)
    seconds: float = 0.0
    spent_s: float = 0.0

    def threshold_db(self) -> float | None:
        """The lowest C/N from which every C/N measured above finds the
        rule's share of the lines."""
        reached = None
        for level in sorted(lrpt_modulator.LEVELS_DB, reverse=True):
            if not self.lines[level] or 100 * self.found[level] / self.lines[level] < METEOR_FOUND_PCT:
                break
            reached = level
        return reached


@dataclass
class MeteorMeasure:
    """Each mode's tally, the choice of the mode and coding, the
    recording's and the tab's lock's processor time, and the noise
    alone: the frames that Reed-Solomon corrected and the image packets
    read in each mode and coding."""

    tallies: dict[str, MeteorTally] = field(default_factory=lambda: {mode: MeteorTally() for mode in METEOR_MODES})
    choices: list[tuple[str, str, bool, float]] = field(default_factory=list)
    recording_pct: dict[float, list[float]] = field(
        default_factory=lambda: {rate: [] for rate in METEOR_RECORDING_RATES_HZ})
    lock_s: list[float] = field(default_factory=list)
    noise: Counter = field(default_factory=Counter)
    noise_read: Counter = field(default_factory=Counter)
    noise_s: float = 0.0
    loads: list[str] = field(default_factory=list)


def meteor_pass(mode: str, level_db: float, seconds: float, seed: int) -> Any:
    """A pass's stretch around its highest point, where its Doppler moves
    fastest: in the 80k mode, longer by the interleaver's delay, so that
    both modes carry ``seconds`` of frames."""
    rng = np.random.default_rng((seed, 77))
    return lrpt_modulator.Pass(
        seconds=seconds + (METEOR_LATENCY_S if mode == "80k" else 0.0), level_db=level_db, mode=mode,
        offset_hz=float(rng.uniform(-METEOR_OFFSET_HZ, METEOR_OFFSET_HZ)),
        clock_ppm=float(rng.choice((-1, 1)) * lrpt_modulator.CLOCK_PPM),
        phase=float(rng.uniform(0, 2 * math.pi)), seed=seed, picture_seed=seed)


def meteor_lines(passing: Any, decoded: lrpt.Decoded) -> tuple[int, int, int]:
    """The channels' lines carried and found, and the strips returned that
    differ from those sent."""
    carried = lrpt_modulator.strips_carried(passing)
    first = decoded.origin // msumr.PERIOD
    found = wrong = 0
    for apid in lrpt_modulator.APIDS:
        channel = decoded.channels.get(apid)
        if channel is None:
            continue
        for strip, rows in channel.strips.items():
            sent = first + strip
            if not channel.came[strip].all() or not 0 <= sent < len(passing.sent):
                continue
            difference = np.abs(rows.astype(int) - lrpt_modulator.expected_strip(passing, sent, apid)).max()
            if difference > METEOR_TOLERANCE:
                wrong += 1
            elif sent < carried:
                found += 1
    return 8 * len(lrpt_modulator.APIDS) * carried, 8 * found, wrong


def time_meteor_recording(seconds: float, seed: int, rate_hz: float) -> float:
    """The core's channel filter from a receiver's samples at ``rate_hz``
    into the channel, written to a file as complex64, in the engine's
    blocks: % of one core."""
    size = block_size(rate_hz)
    blocks = max(1, round(seconds * FRAME_RATE))
    rng = np.random.default_rng(seed)
    pool = [(rng.normal(0, 1, size) + 1j * rng.normal(0, 1, size)).astype(np.complex64) for _ in range(8)]
    filtering = _Channel(METEOR_CHANNEL, 0.0, rate_hz, 1.0)
    spent = 0.0
    with tempfile.TemporaryDirectory() as folder, open(Path(folder) / "channel.cf32", "wb") as out:
        for index in range(blocks):
            began = time.process_time()
            filtering.filter.process(pool[index % len(pool)]).astype(np.complex64).tofile(out)
            spent += time.process_time() - began
    return spent / (blocks * size / rate_hz) * 100


def measure_meteor(options: argparse.Namespace, progress: Callable[[str], None]) -> MeteorMeasure:
    result = MeteorMeasure()
    rate_hz = lrpt_modulator.CHANNEL_RATE_HZ
    for number in range(options.runs):
        seed = options.seed + number
        progress(f"Run {number + 1} of {options.runs}")
        for mode in METEOR_MODES:
            tally = result.tallies[mode]
            for level in lrpt_modulator.LEVELS_DB:
                progress(f"  {mode}, {level:g} dB")
                passing = meteor_pass(mode, level, options.seconds, seed * 100 + int(level * 10))
                samples = passing.samples(0, passing.length())
                began = time.process_time()
                decoded = lrpt.decode(samples, rate_hz, mode, True)
                tally.spent_s += time.process_time() - began
                tally.seconds += len(samples) / rate_hz
                lines, found, wrong = meteor_lines(passing, decoded)
                tally.lines[level] += lines
                tally.found[level] += found
                tally.wrong += wrong
                tally.frames[level] += lrpt_modulator.frames_carried(passing)
                tally.frames_found[level] += len(decoded.linked.frames)
                tally.frames_corrected[level] += decoded.linked.corrected
                if level == METEOR_RULE_DB:
                    progress(f"  {mode}, {level:g} dB: the mode and coding chosen")
                    began = time.process_time()
                    chosen, coded = lrpt.choose(samples, rate_hz)
                    result.choices.append((mode, chosen, coded, time.process_time() - began))
                    began = time.process_time()
                    lrpt_demod.coarse_offsets(samples[None, :round(lrpt_demod.COARSE_S * rate_hz)], rate_hz)
                    result.lock_s.append(time.process_time() - began)
        progress("  recording the channel")
        for recording_rate in METEOR_RECORDING_RATES_HZ:
            result.recording_pct[recording_rate].append(time_meteor_recording(options.seconds, seed, recording_rate))
        result.loads.append(load())
    result.noise_s = options.noise_s
    pieces = max(1, math.ceil(options.noise_s / METEOR_NOISE_PIECE_S))
    count = round(options.noise_s / pieces * rate_hz)
    for mode in METEOR_MODES:
        for piece in range(pieces):
            progress(f"Noise alone, {mode}, {(piece + 1) * count / rate_hz:g} s of {options.noise_s:g}")
            samples = lrpt_modulator.noise_samples(rate_hz, piece * count, count, options.seed).astype(np.complex64)
            bits = lrpt_demod.demodulate(samples, rate_hz, lrpt.symbol_rate(mode)).bits
            for coded in (True, False):
                linked = lrpt.link(bits, mode, coded)
                result.noise[(mode, coded)] += linked.corrected
                packets = ccsds.Packets()
                gathered = msumr.Channels()
                for unit in linked.units:
                    for packet in packets.add(unit):
                        gathered.add(packet.apid, packet.sequence, packet.data)
                result.noise_read[(mode, coded)] += len(gathered.segments)
    return result


def meteor_pass_s(result: MeteorMeasure, mode: str) -> float:
    """A 12-minute pass's decoding, in processor seconds: each second of
    signal as the measure decoded it, and the choice of the mode."""
    tally = result.tallies[mode]
    per_second = tally.spent_s / tally.seconds if tally.seconds else 0.0
    choice = max((spent for _, _, _, spent in result.choices), default=0.0)
    return METEOR_PASS_S * per_second + choice


def coding_name(coded: bool) -> str:
    return "differential" if coded else "plain"


def meteor_verdicts(result: MeteorMeasure) -> list[str]:
    reserved = result.recording_pct[METEOR_RESERVED_RATE_HZ]
    recording = statistics.median(reserved) if reserved else 0.0
    wide = result.recording_pct[RECEIVER_RATE_HZ]
    pass_s = {mode: meteor_pass_s(result, mode) for mode in METEOR_MODES}
    worst = max(METEOR_MODES, key=lambda mode: pass_s[mode])
    lines = [f"1. Recording the channel on the receiver reserved at {megas(METEOR_RESERVED_RATE_HZ)} MS/s, the"
             f" core's filter to {METEOR_CHANNEL.rate_hz / 1e3:g} kS/s and the file's writes: {recording:.2f}% of"
             f" one core, {'within' if recording < METEOR_RECORDING_PCT else 'over'} the rule's"
             f" {METEOR_RECORDING_PCT:g}% (from {megas(RECEIVER_RATE_HZ)} MS/s,"
             f" {statistics.median(wide) if wide else 0.0:.2f}%)."
             f" A {METEOR_PASS_S / 60:g}-minute pass's decoding, the mode chosen first: "
             + ", ".join(f"{pass_s[mode] / 60:.1f} minutes of one core in {mode}" for mode in METEOR_MODES)
             + f"; {'within' if pass_s[worst] <= METEOR_PASS_S else 'over'} the rule's"
             f" {METEOR_PASS_S / 60:g} minutes."]
    shares = []
    for mode in METEOR_MODES:
        tally = result.tallies[mode]
        lines_sent = tally.lines[METEOR_RULE_DB]
        shares.append((100 * tally.found[METEOR_RULE_DB] / lines_sent if lines_sent else 0.0, mode))
    lowest, where = min(shares)

    def reached(mode: str) -> str:
        value = result.tallies[mode].threshold_db()
        if value is None:
            return "never"
        return f"{value:g} dB" + (" or below" if value <= lrpt_modulator.LEVELS_DB[0] else "")

    lines.append(f"2. Lines found at {METEOR_RULE_DB:g} dB of C/N in 150 kHz, in the mode that found fewer"
                 f" ({where}): {lowest:.1f}%: {'passes' if lowest >= METEOR_FOUND_PCT else 'fails'} the rule's"
                 f" {METEOR_FOUND_PCT:g}%; {METEOR_FOUND_PCT:g}% of the lines reached at: "
                 + ", ".join(f"{mode} {reached(mode)}" for mode in METEOR_MODES) + ".")
    returned = sum(result.noise.values()) + sum(result.noise_read.values())
    wrong = sum(tally.wrong for tally in result.tallies.values())
    lines.append(f"3. Over {result.noise_s:g} s of noise alone in each mode, linked with and without the"
                 f" differential coding: {sum(result.noise.values())} frames corrected and"
                 f" {sum(result.noise_read.values())} image packets read:"
                 f" {'passes' if not returned else 'fails'} the rule, which allows none. Strips returned that"
                 f" differ from those sent, over the passes: {wrong}.")
    return lines


def meteor_report(result: MeteorMeasure, options: argparse.Namespace, started: datetime,
                  first_load: str) -> list[str]:
    levels = lrpt_modulator.LEVELS_DB
    lines = [
        "# Meteor-M's decoding: processor time and lines found (Meteor-M's spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {options.runs} runs; seeds {options.seed} to"
        f" {options.seed + options.runs - 1}; then {result.noise_s:g} s of noise alone in each mode.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start,"
        f" {', '.join(result.loads)} after each run.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- The passes: each run, at each C/N of {', '.join(f'{level:g}' for level in levels)} dB in 150 kHz"
        f" and in each mode, {options.seconds:g} s of frames around a pass's highest point, overhead, its"
        f" Doppler moving fastest there, in the 80k mode {METEOR_LATENCY_S:.1f} s more for its interleaver;"
        f" the carrier within {METEOR_OFFSET_HZ / 1e3:g} kHz of the channel's centre, the clock"
        f" {lrpt_modulator.CLOCK_PPM:g} ppm off; the three channels of a test picture, differentially coded,"
        f" Reed-Solomon in the conventional basis; the channel at {lrpt_modulator.CHANNEL_RATE_HZ / 1e3:g} kS/s."
        f" A line is found when its whole strip came and differs from the one sent by {METEOR_TOLERANCE} at"
        " most; the lines counted are those of the strips whose every packet the frames carried.",
        f"- A pass's decoding: the processor time of each second of signal, the demodulator, the link and the"
        f" images, times {METEOR_PASS_S / 60:g} minutes, and the choice of the mode and coding on"
        f" {lrpt.DETECT_S:g} s, the longest measured. Recording: {options.seconds:g} s of a receiver's samples"
        f" at {megas(METEOR_RESERVED_RATE_HZ)} MS/s, the rate of the receiver reserved for a pass, and at"
        f" {megas(RECEIVER_RATE_HZ)} MS/s, through the core's channel filter,"
        f" {METEOR_CHANNEL.width_hz / 1e3:g} kHz wide, in the engine's blocks, written to a file.",
        "",
        "## Verdicts",
        "",
        *meteor_verdicts(result),
        "",
        "## Lines found",
        "",
        "Each mode's lines carried at each C/N, and those found; then the frames carried, those whose sync"
        " marker was found and those that Reed-Solomon corrected.",
        "",
        "| Mode | What | " + " | ".join(f"{level:g} dB" for level in levels) + " |",
        "| --- | --- | " + " | ".join("---" for _ in levels) + " |",
    ]
    for mode in METEOR_MODES:
        tally = result.tallies[mode]
        lines.append(f"| {mode} | Lines | " + " | ".join(
            f"{share(tally.found[level], tally.lines[level])} of {tally.lines[level]}" for level in levels) + " |")
        lines.append(f"| {mode} | Frames | " + " | ".join(
            f"{tally.frames_found[level]}, {tally.frames_corrected[level]} of {tally.frames[level]}"
            for level in levels) + " |")
    lines += [
        "",
        "## Processor time",
        "",
        "| Mode | Decoding, % of one core per second of signal | A pass, minutes of one core |",
        "| --- | --- | --- |",
    ]
    for mode in METEOR_MODES:
        tally = result.tallies[mode]
        percent = 100 * tally.spent_s / tally.seconds if tally.seconds else 0.0
        lines.append(f"| {mode} | {percent:.1f} | {meteor_pass_s(result, mode) / 60:.1f} |")
    lines += [
        "",
        "| Run | " + " | ".join(f"Recording from {megas(rate)} MS/s, % of one core"
                               for rate in METEOR_RECORDING_RATES_HZ) + " |",
        "| --- | " + " | ".join("---" for _ in METEOR_RECORDING_RATES_HZ) + " |",
    ]
    for number, percents in enumerate(zip(*result.recording_pct.values()), 1):
        lines.append(f"| {number} | " + " | ".join(f"{percent:.2f}" for percent in percents) + " |")
    lines += ["", "The mode and coding chosen on each run's 4 dB pass, and the time the choice took:", ""]
    for sent, chosen, coded, spent in result.choices:
        lines.append(f"- {sent} sent, differentially coded: {chosen} {coding_name(coded)} chosen, in {spent:.1f} s.")
    if result.lock_s:
        lock = statistics.median(result.lock_s)
        lines += ["", f"The tab's lock and level, apart from the rules: the fourth power's line of"
                      f" {lrpt_demod.COARSE_S:g} s takes {1000 * lock:.0f} ms of one core,"
                      f" {100 * lock / METEOR_LOCK_EVERY_S:.2f}% of one core once every {METEOR_LOCK_EVERY_S:g} s."]
    lines += [
        "",
        "## Noise alone",
        "",
        "| Mode | Coding | Frames corrected | Image packets read |",
        "| --- | --- | --- | --- |",
    ]
    for mode in METEOR_MODES:
        for coded in (True, False):
            lines.append(f"| {mode} | {coding_name(coded)} | {result.noise[(mode, coded)]}"
                         f" | {result.noise_read[(mode, coded)]} |")
    return lines


# ---------------------------------------------------------------- FT8 and WSPR

FT8_RUNS = 3
FT8_SLOTS = 10                              # FT8's slots at each SNR in each run, WSPR's a fifth
FT8_PER_SLOT = 20                           # stations in each of those slots
WSPR_PER_SLOT = 10                          # beacons in each of WSPR's
FT8_LEVELS_DB = (-24.0, -22.0, -20.0, -19.0, -18.0, -17.0, -16.0, -15.0, -12.0)
WSPR_LEVELS_DB = (-31.0, -30.0, -29.0, -28.0, -27.0, -26.0, -25.0, -22.0)
FT8_RULE_DB = -17.0                         # rule 2: at this SNR in 2,500 Hz
WSPR_RULE_DB = -25.0
FT8_FOUND_PCT = 90.0                        # rule 2: of the messages
FT8_CLOCK_S = 2.0                           # rule 2: the clock this far off
FT8_BUSY = 50                               # rule 1: stations in a busy slot
WSPR_BUSY = 20                              # and beacons in a busy two minutes
FT8_SLOT_LIMIT_S = 5.0                      # rule 1: a busy slot, of one core
WSPR_SLOT_LIMIT_S = 30.0
FT8_CHANNEL_PCT = 8.0                       # rule 1: a band's channel from 2.4 MS/s, of one core
FT8_CHANNEL = ChannelInput(1_500.0, 3_200.0, 12_000.0)


@dataclass
class Ft8Tally:
    """One mode's messages over every run: those sent and found at each
    SNR, those returned that were not sent, the busy slots' processor
    times and counts, and the SNRs reported against those sent."""

    sent: Counter = field(default_factory=Counter)
    found: Counter = field(default_factory=Counter)
    not_sent: int = 0
    wrong: list[str] = field(default_factory=list)
    busy_s: list[float] = field(default_factory=list)
    busy_sent: int = 0
    busy_found: int = 0
    slot_s: list[float] = field(default_factory=list)
    snr_errors: list[float] = field(default_factory=list)

    def match(self, sent: Sequence[Any], decodes: Sequence[Any]) -> set[str]:
        texts = {each.text: each for each in sent}
        found = set()
        for decode in decodes:
            each = texts.get(decode.message.text)
            if each is None:
                self.not_sent += 1
                if len(self.wrong) < 10:
                    self.wrong.append(f"{decode.message.text!r} at {decode.frequency_hz:.1f} Hz,"
                                      f" {decode.dt_s:+.2f} s, {decode.snr_db} dB")
            else:
                found.add(each.text)
                self.snr_errors.append(decode.snr_db - each.snr_db)
        return found

    def share_at(self, level: float) -> float:
        return 100 * self.found[level] / self.sent[level] if self.sent[level] else 0.0

    def threshold_db(self, levels: Sequence[float]) -> float | None:
        """The SNR above which the messages are found at ``FT8_FOUND_PCT``,
        between the levels measured; None when they never are."""
        shares = [self.share_at(level) for level in levels]
        if shares[0] >= FT8_FOUND_PCT:
            return levels[0]
        for low in range(len(levels) - 1, 0, -1):
            if shares[low - 1] < FT8_FOUND_PCT <= shares[low]:
                if all(share >= FT8_FOUND_PCT for share in shares[low:]):
                    fraction = (FT8_FOUND_PCT - shares[low - 1]) / (shares[low] - shares[low - 1])
                    return levels[low - 1] + fraction * (levels[low] - levels[low - 1])
                break
        return None


@dataclass
class Ft8Measure:
    ft8: Ft8Tally = field(default_factory=Ft8Tally)
    wspr: Ft8Tally = field(default_factory=Ft8Tally)
    channel_pct: list[float] = field(default_factory=list)
    noise_s: float = 0.0
    noise_ft8: int = 0
    noise_wspr: int = 0
    noise_wrong: list[str] = field(default_factory=list)
    loads: list[str] = field(default_factory=list)


def ft8_slot_seconds() -> float:
    return ft8.audio_samples() / ft8.RATE_HZ


def wspr_slot_seconds() -> float:
    return 2 * wspr.SEARCH_S + wspr.SYMBOLS * wspr.SYMBOL_S + 1.0


def decode_ft8(stations: Sequence[Any], rng: np.random.Generator, tally: Ft8Tally) -> tuple[set[str], float]:
    """A slot's stations through FT8's decoder: those found, and the
    decoder's processor time."""
    audio = ft8_modulator.slot_audio(stations, ft8_slot_seconds(), ft8.SEARCH_S, rng)
    began = time.process_time()
    decodes = ft8.Decoder().decode(audio)
    spent = time.process_time() - began
    tally.slot_s.append(spent)
    return tally.match(stations, decodes), spent


def decode_wspr(beacons: Sequence[Any], rng: np.random.Generator, tally: Ft8Tally) -> tuple[set[str], float]:
    """Two minutes' beacons through WSPR's decoder."""
    audio = ft8_modulator.slot_audio(beacons, wspr_slot_seconds(), wspr.SEARCH_S, rng)
    began = time.process_time()
    decodes = wspr.Decoder().decode(audio)
    spent = time.process_time() - began
    tally.slot_s.append(spent)
    return tally.match(beacons, decodes), spent


def clock_off(rng: np.random.Generator) -> tuple[float, float]:
    """The stations' time offsets with the clock ``FT8_CLOCK_S`` off, early
    or late, each within a tenth of a second of it."""
    side = FT8_CLOCK_S if rng.random() < 0.5 else -FT8_CLOCK_S
    return side - 0.1, side + 0.1


def time_ft8_channel(seconds: float, seed: int) -> float:
    """A band's channel from a receiver's samples at 2.4 MS/s, through the
    core's filter, into USB's audio at 12 kS/s: % of one core."""
    size = block_size(RECEIVER_RATE_HZ)
    blocks = max(1, round(seconds * FRAME_RATE))
    rng = np.random.default_rng(seed)
    pool = [(rng.normal(0, 1, size) + 1j * rng.normal(0, 1, size)).astype(np.complex64) for _ in range(8)]
    filtering = _Channel(FT8_CHANNEL, 0.0, RECEIVER_RATE_HZ, 1.0)
    rate = filtering.rate_hz
    done = 0
    spent = 0.0
    for index in range(blocks):
        began = time.process_time()
        channel = filtering.filter.process(pool[index % len(pool)])
        turns = np.exp(2j * np.pi * FT8_CHANNEL.frequency_hz * (done + np.arange(len(channel))) / rate)
        audio = (channel * turns).real.astype(np.float32)
        done += len(audio)
        spent += time.process_time() - began
    return spent / (blocks * size / RECEIVER_RATE_HZ) * 100


def measure_ft8(options: argparse.Namespace, progress: Callable[[str], None]) -> Ft8Measure:
    result = Ft8Measure()
    wspr_slots = max(1, options.slots // 5)
    for number in range(options.runs):
        seed = options.seed + number
        rng = np.random.default_rng(seed)
        progress(f"Run {number + 1} of {options.runs}")
        result.channel_pct.append(time_ft8_channel(options.seconds, seed))
        for level in FT8_LEVELS_DB:
            progress(f"  FT8, {level:g} dB")
            for _ in range(options.slots):
                stations = ft8_modulator.ft8_stations(rng, FT8_PER_SLOT, level, clock_off(rng))
                found, _ = decode_ft8(stations, rng, result.ft8)
                result.ft8.sent[level] += len(stations)
                result.ft8.found[level] += len(found)
        progress("  FT8, a busy slot")
        stations = ft8_modulator.busy_slot(rng, FT8_BUSY)
        found, spent = decode_ft8(stations, rng, result.ft8)
        result.ft8.busy_s.append(spent)
        result.ft8.busy_sent += len(stations)
        result.ft8.busy_found += len(found)
        for level in WSPR_LEVELS_DB:
            progress(f"  WSPR, {level:g} dB")
            for _ in range(wspr_slots):
                beacons = ft8_modulator.wspr_beacons(rng, WSPR_PER_SLOT, level, clock_off(rng))
                found, _ = decode_wspr(beacons, rng, result.wspr)
                result.wspr.sent[level] += len(beacons)
                result.wspr.found[level] += len(found)
        progress("  WSPR, a busy two minutes")
        beacons = ft8_modulator.busy_wspr(rng, WSPR_BUSY)
        found, spent = decode_wspr(beacons, rng, result.wspr)
        result.wspr.busy_s.append(spent)
        result.wspr.busy_sent += len(beacons)
        result.wspr.busy_found += len(found)
        result.loads.append(load())
    result.noise_s = options.noise_s
    rng = np.random.default_rng(options.seed + options.runs)
    ft8_decoder, wspr_decoder = ft8.Decoder(), wspr.Decoder()
    for index in range(max(1, round(options.noise_s / ft8.SLOT_S))):
        audio = ft8_modulator.slot_audio([], ft8_slot_seconds(), ft8.SEARCH_S, rng)
        for decode in ft8_decoder.decode(audio):
            result.noise_ft8 += 1
            if len(result.noise_wrong) < 10:
                result.noise_wrong.append(f"FT8 {decode.message.text!r}")
        if index and index % 40 == 0:
            progress(f"  {index * ft8.SLOT_S / 60:.0f} min of noise in FT8")
    for index in range(max(1, round(options.noise_s / 120.0))):
        audio = ft8_modulator.slot_audio([], wspr_slot_seconds(), wspr.SEARCH_S, rng)
        for decode in wspr_decoder.decode(audio):
            result.noise_wspr += 1
            if len(result.noise_wrong) < 10:
                result.noise_wrong.append(f"WSPR {decode.message.text!r}")
        if index and index % 5 == 0:
            progress(f"  {index * 2} min of noise in WSPR")
    return result


def ft8_verdicts(result: Ft8Measure) -> list[str]:
    lines = []
    channel = statistics.median(result.channel_pct)
    ft8_busy, wspr_busy = max(result.ft8.busy_s), max(result.wspr.busy_s)
    passes = ft8_busy <= FT8_SLOT_LIMIT_S and wspr_busy <= WSPR_SLOT_LIMIT_S and channel < FT8_CHANNEL_PCT
    lines.append(f"1. Processor time: a busy FT8 slot of {FT8_BUSY} stations decoded in {ft8_busy:.2f} s at most"
                 f" (rule {FT8_SLOT_LIMIT_S:g} s), a busy WSPR two minutes of {WSPR_BUSY} beacons in"
                 f" {wspr_busy:.1f} s at most (rule {WSPR_SLOT_LIMIT_S:g} s), a band's channel from"
                 f" {megas(RECEIVER_RATE_HZ)} MS/s {channel:.2f}% of one core (rule under {FT8_CHANNEL_PCT:g}%):"
                 f" {'passes' if passes else 'fails'}.")
    ft8_share, wspr_share = result.ft8.share_at(FT8_RULE_DB), result.wspr.share_at(WSPR_RULE_DB)
    passes = ft8_share >= FT8_FOUND_PCT and wspr_share >= FT8_FOUND_PCT

    def reached(tally: Ft8Tally, levels: Sequence[float]) -> str:
        threshold = tally.threshold_db(levels)
        return "never" if threshold is None else f"{threshold:.1f} dB"

    lines.append(f"2. Messages found, the clock {FT8_CLOCK_S:g} s off: FT8 {ft8_share:.1f}% at {FT8_RULE_DB:g} dB,"
                 f" WSPR {wspr_share:.1f}% at {WSPR_RULE_DB:g} dB in 2,500 Hz: {'passes' if passes else 'fails'}"
                 f" the rule's {FT8_FOUND_PCT:g}%; {FT8_FOUND_PCT:g}% reached from"
                 f" {reached(result.ft8, FT8_LEVELS_DB)} in FT8 and {reached(result.wspr, WSPR_LEVELS_DB)} in WSPR.")
    wrong = result.noise_ft8 + result.noise_wspr
    lines.append(f"3. Over {result.noise_s:g} s of noise alone in each mode: {result.noise_ft8} FT8 messages and"
                 f" {result.noise_wspr} WSPR messages returned: {'passes' if not wrong else 'fails'} the rule,"
                 f" which allows none. Messages returned that were not sent, over the signals:"
                 f" {result.ft8.not_sent} in FT8, {result.wspr.not_sent} in WSPR.")
    return lines


def ft8_report(result: Ft8Measure, options: argparse.Namespace, started: datetime, first_load: str) -> list[str]:
    lines = [
        "# FT8 and WSPR's decoding: processor time and messages found (FT8 and WSPR's spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {options.runs} runs; seeds {options.seed} to"
        f" {options.seed + options.runs - 1}; then {result.noise_s:g} s of noise alone in each mode.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start,"
        f" {', '.join(result.loads)} after each run.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- FT8: each run, at each SNR, {options.slots} slots of {FT8_PER_SLOT} stations at distinct audio"
        f" frequencies from 200 to 2,950 Hz, their messages a QSO's turns and free text, drifting up to"
        f" 0.1 Hz/s, all {FT8_CLOCK_S:g} s early or late within 0.1 s; then a busy slot of {FT8_BUSY} stations"
        " from -20 to +10 dB, within 0.5 s, some overlapping.",
        f"- WSPR: each run, at each SNR, {max(1, options.slots // 5)} two minutes of {WSPR_PER_SLOT} beacons"
        f" at distinct frequencies within the 200 Hz around 1,500 Hz, drifting up to 1 Hz over the message,"
        f" all {FT8_CLOCK_S:g} s early or late within 0.1 s; then a busy two minutes of {WSPR_BUSY} beacons"
        " from -28 to +5 dB.",
        "- Each over white noise at its SNR in 2,500 Hz, as WSJT-X reports it; the audio at 12 kS/s, beginning"
        f" {ft8.SEARCH_S:g} s before the signals' start. A message is found when one returned says its text.",
        f"- The channel: {options.seconds:g} s of a receiver's samples at {megas(RECEIVER_RATE_HZ)} MS/s through"
        f" the core's channel filter, {FT8_CHANNEL.width_hz / 1e3:g} kHz wide at"
        f" {FT8_CHANNEL.rate_hz / 1e3:g} kS/s, in the engine's blocks, then into USB's audio.",
        "",
        "## Verdicts",
        "",
        *ft8_verdicts(result),
        "",
        "## Messages found",
        "",
        "| Mode | SNR (dB) | Sent | Found |",
        "| --- | --- | --- | --- |",
    ]
    for name, tally, levels in (("FT8", result.ft8, FT8_LEVELS_DB), ("WSPR", result.wspr, WSPR_LEVELS_DB)):
        for level in levels:
            lines.append(f"| {name} | {level:g} | {tally.sent[level]} | {share(tally.found[level], tally.sent[level])} |")
        lines.append(f"| {name} | busy | {tally.busy_sent} | {share(tally.busy_found, tally.busy_sent)} |")
    lines += [
        "",
        "## Processor time",
        "",
        "| Mode | A slot, median (s) | A busy slot, each run (s) |",
        "| --- | --- | --- |",
    ]
    for name, tally in (("FT8", result.ft8), ("WSPR", result.wspr)):
        lines.append(f"| {name} | {statistics.median(tally.slot_s):.2f}"
                     f" | {', '.join(f'{spent:.2f}' for spent in tally.busy_s)} |")
    lines += ["", f"A band's channel, % of one core, each run: {', '.join(f'{pct:.2f}' for pct in result.channel_pct)}."]
    lines += ["", "## The SNR reported, apart from the rules", "",
              "The SNR that the decoder reports less the SNR sent, over the messages found: median, then the"
              " lowest and the highest.", ""]
    for name, tally in (("FT8", result.ft8), ("WSPR", result.wspr)):
        if tally.snr_errors:
            lines.append(f"- {name}: {spread(tally.snr_errors)} dB.")
    wrong = result.ft8.wrong + result.wspr.wrong + result.noise_wrong
    if wrong:
        lines += ["", "## Returned, not sent", ""] + [f"- {each}" for each in wrong]
    return lines


def main_ft8(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """FT8 and WSPR's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_ft8(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(ft8_report(result, options, started, first_load)) + "\n", options, out, err)


# ---------------------------------------------------------------- FT4

FT4_RUNS = 3
FT4_PER_SLOT = 10                           # stations in each slot, 100 Hz apart at least
FT4_LEVELS_DB = (-17.0, -16.0, -15.0, -14.0, -13.0, -12.0, -10.0)
FT4_RULE_DB = -13.0                         # rule 2: at this SNR in 2,500 Hz, for FT8_FOUND_PCT
FT4_CLOCK_S = 1.0                           # rule 2: the clock this far off
FT4_BUSY = 50                               # rule 1: stations in a busy slot
FT4_SLOT_LIMIT_S = 2.5                      # rule 1: a busy slot, of one core


@dataclass
class Ft4Measure:
    ft4: Ft8Tally = field(default_factory=Ft8Tally)
    noise_s: float = 0.0
    noise_ft4: int = 0
    noise_wrong: list[str] = field(default_factory=list)
    loads: list[str] = field(default_factory=list)


def ft4_slot_seconds() -> float:
    return ft4.audio_samples() / ft8.RATE_HZ


def decode_ft4(stations: Sequence[Any], rng: np.random.Generator, tally: Ft8Tally) -> tuple[set[str], float]:
    """A slot's stations through FT4's decoder: those found, and the
    decoder's processor time."""
    audio = ft8_modulator.slot_audio(stations, ft4_slot_seconds(), ft4.SEARCH_S, rng)
    began = time.process_time()
    decodes = ft4.Decoder().decode(audio)
    spent = time.process_time() - began
    tally.slot_s.append(spent)
    return tally.match(stations, decodes), spent


def ft4_clock_off(rng: np.random.Generator) -> tuple[float, float]:
    """The stations' time offsets with the clock ``FT4_CLOCK_S`` off, early
    or late, each within a tenth of a second of it."""
    side = FT4_CLOCK_S if rng.random() < 0.5 else -FT4_CLOCK_S
    return side - 0.1, side + 0.1


def measure_ft4(options: argparse.Namespace, progress: Callable[[str], None]) -> Ft4Measure:
    result = Ft4Measure()
    for number in range(options.runs):
        rng = np.random.default_rng(options.seed + number)
        progress(f"Run {number + 1} of {options.runs}")
        for level in FT4_LEVELS_DB:
            progress(f"  FT4, {level:g} dB")
            for _ in range(options.slots):
                stations = ft8_modulator.ft4_stations(rng, FT4_PER_SLOT, level, ft4_clock_off(rng))
                found, _ = decode_ft4(stations, rng, result.ft4)
                result.ft4.sent[level] += len(stations)
                result.ft4.found[level] += len(found)
        progress("  FT4, a busy slot")
        stations = ft8_modulator.busy_ft4(rng, FT4_BUSY)
        found, spent = decode_ft4(stations, rng, result.ft4)
        result.ft4.busy_s.append(spent)
        result.ft4.busy_sent += len(stations)
        result.ft4.busy_found += len(found)
        result.loads.append(load())
    result.noise_s = options.noise_s
    rng = np.random.default_rng(options.seed + options.runs)
    decoder = ft4.Decoder()
    for index in range(max(1, round(options.noise_s / ft4.SLOT_S))):
        audio = ft8_modulator.slot_audio([], ft4_slot_seconds(), ft4.SEARCH_S, rng)
        for decode in decoder.decode(audio):
            result.noise_ft4 += 1
            if len(result.noise_wrong) < 10:
                result.noise_wrong.append(f"FT4 {decode.message.text!r}")
        if index and index % 80 == 0:
            progress(f"  {index * ft4.SLOT_S / 60:.0f} min of noise in FT4")
    return result


def ft4_verdicts(result: Ft4Measure) -> list[str]:
    busy = max(result.ft4.busy_s)
    found = result.ft4.share_at(FT4_RULE_DB)
    threshold = result.ft4.threshold_db(FT4_LEVELS_DB)
    reached = "never" if threshold is None else f"{threshold:.1f} dB"
    return [
        f"1. Processor time: a busy FT4 slot of {FT4_BUSY} stations decoded in {busy:.2f} s at most"
        f" (rule {FT4_SLOT_LIMIT_S:g} s): {'passes' if busy <= FT4_SLOT_LIMIT_S else 'fails'}.",
        f"2. Messages found, the clock {FT4_CLOCK_S:g} s off: {found:.1f}% at {FT4_RULE_DB:g} dB in 2,500 Hz:"
        f" {'passes' if found >= FT8_FOUND_PCT else 'fails'} the rule's {FT8_FOUND_PCT:g}%;"
        f" {FT8_FOUND_PCT:g}% reached from {reached}.",
        f"3. Over {result.noise_s:g} s of noise alone: {result.noise_ft4} FT4 messages returned:"
        f" {'passes' if not result.noise_ft4 else 'fails'} the rule, which allows none. Messages returned that"
        f" were not sent, over the signals: {result.ft4.not_sent}.",
    ]


def ft4_report(result: Ft4Measure, options: argparse.Namespace, started: datetime, first_load: str) -> list[str]:
    tally = result.ft4
    lines = [
        "# FT4's decoding: processor time and messages found (FT4's spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {options.runs} runs; seeds {options.seed} to"
        f" {options.seed + options.runs - 1}; then {result.noise_s:g} s of noise alone.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start,"
        f" {', '.join(result.loads)} after each run.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- Each run, at each SNR, {options.slots} slots of {FT4_PER_SLOT} stations at distinct audio frequencies"
        f" from 200 to 2,900 Hz, their messages a QSO's turns and free text, drifting up to 0.1 Hz/s, all"
        f" {FT4_CLOCK_S:g} s early or late within 0.1 s; then a busy slot of {FT4_BUSY} stations from -15 to"
        " +10 dB, within 0.25 s, overlapping.",
        "- Each over white noise at its SNR in 2,500 Hz, as WSJT-X reports it; the audio at 12 kS/s, beginning"
        f" {ft4.SEARCH_S:g} s before the signals' start. A message is found when one returned says its text.",
        "",
        "## Verdicts",
        "",
        *ft4_verdicts(result),
        "",
        "## Messages found",
        "",
        "| SNR (dB) | Sent | Found |",
        "| --- | --- | --- |",
    ]
    for level in FT4_LEVELS_DB:
        lines.append(f"| {level:g} | {tally.sent[level]} | {share(tally.found[level], tally.sent[level])} |")
    lines.append(f"| busy | {tally.busy_sent} | {share(tally.busy_found, tally.busy_sent)} |")
    lines += [
        "",
        "## Processor time",
        "",
        f"A slot, median: {statistics.median(tally.slot_s):.2f} s; a busy slot, each run:"
        f" {', '.join(f'{spent:.2f}' for spent in tally.busy_s)} s.",
    ]
    if tally.snr_errors:
        lines += ["", "## The SNR reported, apart from the rules", "",
                  "The SNR that the decoder reports less the SNR sent, over the messages found: median, then the"
                  f" lowest and the highest: {spread(tally.snr_errors)} dB."]
    wrong = tally.wrong + result.noise_wrong
    if wrong:
        lines += ["", "## Returned, not sent", ""] + [f"- {each}" for each in wrong]
    return lines


def main_ft4(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """FT4's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_ft4(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(ft4_report(result, options, started, first_load)) + "\n", options, out, err)


LORA_RUNS = 3
LORA_FRAMES = 60                            # at each SNR and spreading factor, in each run
LORA_SECONDS = 12.0                         # of the busy channels, timed in each run
LORA_LOAD = 0.5                             # frames on the air at once on a busy channel, on average
LORA_ONE_PCT = 12.0                         # rule 1: one channel, of one core
LORA_SIX_PCT = 50.0                         # rule 1: six channels
LORA_FOUND_PCT = 90.0                       # rule 2: of the frames
LORA_MARGINS_DB = (-1.0, 0.0, 1.0, 2.0)     # against the datasheet's limit
LORA_RULE_DB = 1.0                          # rule 2: at this margin
LORA_CARRIER_HZ = 868_300_000.0
LORA_WIDTH = 1.12                           # a channel's width against its bandwidth
# Rule 1's channels: their name, place, bandwidth and whether reversed chirps are sought.
LORA_CHANNELS = (("LoRa APRS", 300_000.0, 125_000.0, False), ("free", -800_000.0, 125_000.0, False),
                 ("Meshtastic", 700_000.0, 250_000.0, False), ("LoRaWAN 1", -400_000.0, 125_000.0, True),
                 ("LoRaWAN 2", -200_000.0, 125_000.0, True), ("LoRaWAN 3", 0.0, 125_000.0, True))


def lora_limit_db(spreading: int) -> float:
    """The SX1276's demodulator's SNR limit, by its datasheet."""
    return -7.5 - 2.5 * (spreading - 7)


@dataclass
class LoraRun:
    one_pct: float
    six_pct: float
    six_filters_pct: float
    quiet_pct: float
    load: str


@dataclass
class LoraMeasure:
    runs: list[LoraRun] = field(default_factory=list)
    sent: Counter[tuple[int, float]] = field(default_factory=Counter)
    found: Counter[tuple[int, float]] = field(default_factory=Counter)
    busy_sent: int = 0
    busy_found: int = 0
    failed: int = 0                         # frames whose CRC failed, dropped
    snr_errors: list[float] = field(default_factory=list)
    wrong: list[str] = field(default_factory=list)      # returned, not sent
    noise_s: float = 0.0
    noise_frames: int = 0

    def share_at(self, spreading: int, margin: float) -> float:
        sent = self.sent[spreading, margin]
        return 100 * self.found[spreading, margin] / sent if sent else 0.0


def lora_sent(result: LoraMeasure, scene: Any, frames: Sequence[lora_phy.Frame]) -> int:
    """How many of the scene's frames came; those returned that it did not
    send are noted."""
    sent = {(each.payload, each.spreading): each for each in scene.transmissions}
    found = set()
    for frame in frames:
        key = (frame.payload, frame.spreading)
        if key not in sent or key in found:
            result.wrong.append(f"SF {frame.spreading}, {frame.snr_db:.1f} dB: {frame.payload[:24]!r}")
            continue
        found.add(key)
        result.snr_errors.append(frame.snr_db - sent[key].snr_db)
    return len(found)


def find_lora(result: LoraMeasure, spreading: int, margin: float, frames: int, seed: int) -> None:
    """Rule 2's frames through the channel's filter, from four times the
    bandwidth: what the filter leaves beyond the band is the same as from
    the receiver's rate."""
    rate_hz = 4 * lora_modulator.BANDWIDTH_HZ
    scene = lora_modulator.alone(spreading, lora_limit_db(spreading) + margin, frames, seed, rate_hz,
                                 carrier_hz=LORA_CARRIER_HZ)
    receiver = lora_phy.Receiver(lora_modulator.BANDWIDTH_HZ, LORA_CARRIER_HZ)
    filtering = _Channel(ChannelInput(0.0, LORA_WIDTH * receiver.bandwidth_hz, receiver.rate_hz), 0.0, rate_hz, 1.0)
    returned: list[lora_phy.Frame] = []
    for block in scene.blocks(block_size(rate_hz)):
        returned += receiver.process(filtering.filter.process(block))
    returned += receiver.finish()
    result.sent[spreading, margin] += len(scene.transmissions)
    result.found[spreading, margin] += lora_sent(result, scene, returned)
    result.failed += receiver.failed


def time_lora(result: LoraMeasure, channels: Sequence[tuple[str, float, float, bool]], load_: float, seconds: float,
              seed: int) -> tuple[float, float]:
    """The channels' cost from the receiver's rate, each as busy as
    ``load_``: percent of one core, and the filters' part."""
    rate_hz = RECEIVER_RATE_HZ
    sent, centres = [], []
    for number, (_, centre_hz, bandwidth_hz, _) in enumerate(channels):
        if load_:
            busy = lora_modulator.busy(seconds, seed * 10 + number, rate_hz, bandwidth_hz=bandwidth_hz, load=load_,
                                       carrier_hz=LORA_CARRIER_HZ)
            sent += busy.transmissions
            centres += [centre_hz] * len(busy.transmissions)
    scene = lora_modulator.Scene(tuple(sent), seconds, seed, rate_hz, tuple(centres))
    bank = FilterBank([_Channel(ChannelInput(centre_hz, LORA_WIDTH * bandwidth_hz, 2 * bandwidth_hz), 0.0, rate_hz,
                                1.0).filter for _, centre_hz, bandwidth_hz, _ in channels])
    receivers = [lora_phy.Receiver(bandwidth_hz, LORA_CARRIER_HZ, inverted=inverted)
                 for _, _, bandwidth_hz, inverted in channels]
    filters_s = whole_s = 0.0
    returned: list[lora_phy.Frame] = []
    for block in scene.blocks(block_size(rate_hz)):
        begin = time.process_time()
        parts = bank.process(block)
        filters_s += time.process_time() - begin
        for receiver, part in zip(receivers, parts):
            returned += receiver.process(part)
        whole_s += time.process_time() - begin
    returned += [frame for receiver in receivers for frame in receiver.finish()]
    result.busy_sent += len(scene.transmissions)
    result.busy_found += lora_sent(result, scene, returned)
    result.failed += sum(receiver.failed for receiver in receivers)
    return 100 * whole_s / seconds, 100 * filters_s / seconds


def measure_lora(options: argparse.Namespace, progress: Callable[[str], None]) -> LoraMeasure:
    result = LoraMeasure()
    for number in range(options.runs):
        seed = options.seed + number
        progress(f"Run {number + 1} of {options.runs}")
        progress("  processor time")
        one, _ = time_lora(result, LORA_CHANNELS[:1], LORA_LOAD, options.seconds, seed)
        six, filters = time_lora(result, LORA_CHANNELS, LORA_LOAD, options.seconds, seed)
        quiet, _ = time_lora(result, LORA_CHANNELS, 0.0, options.seconds, seed)
        result.runs.append(LoraRun(one, six, filters, quiet, load()))
        for spreading in lora_phy.SPREADING_FACTORS:
            progress(f"  frames at SF {spreading}")
            for margin in LORA_MARGINS_DB:
                find_lora(result, spreading, margin, options.frames, seed)
    result.noise_s = options.noise_s
    receiver = lora_phy.Receiver(lora_modulator.BANDWIDTH_HZ, LORA_CARRIER_HZ, inverted=True)
    scene = lora_modulator.quiet(options.noise_s, options.seed + options.runs, receiver.rate_hz)
    size = block_size(receiver.rate_hz)
    for index, block in enumerate(scene.blocks(size)):
        for frame in receiver.process(block):
            result.noise_frames += 1
            result.wrong.append(f"noise, SF {frame.spreading}: {frame.payload[:24]!r}")
        if index and index % round(600 * receiver.rate_hz / size) == 0:
            progress(f"  {index * size / receiver.rate_hz / 60:.0f} min of noise")
    result.failed += receiver.failed
    return result


def lora_verdicts(result: LoraMeasure) -> list[str]:
    one = statistics.median(run.one_pct for run in result.runs)
    six = statistics.median(run.six_pct for run in result.runs)
    shares = {spreading: result.share_at(spreading, LORA_RULE_DB) for spreading in lora_phy.SPREADING_FACTORS}
    worst = min(shares, key=lambda spreading: shares[spreading])
    return [
        f"1. Processor time, the filters included, median of the runs: one LoRa APRS channel {one:.1f}% of one core"
        f" (rule {LORA_ONE_PCT:g}%): {'passes' if one < LORA_ONE_PCT else 'fails'}; six channels {six:.1f}%"
        f" (rule {LORA_SIX_PCT:g}%): {'passes' if six < LORA_SIX_PCT else 'fails'}.",
        f"2. Frames found at {LORA_RULE_DB:g} dB above the datasheet's limit: {shares[worst]:.1f}% at SF {worst}, the"
        f" lowest: {'passes' if shares[worst] >= LORA_FOUND_PCT else 'fails'} the rule's {LORA_FOUND_PCT:g}%.",
        f"3. Returned, not sent: {len(result.wrong)}, of which {result.noise_frames} over {result.noise_s:g} s of noise"
        f" alone: {'passes' if not result.wrong else 'fails'} the rule, which allows none.",
    ]


def lora_report(result: LoraMeasure, options: argparse.Namespace, started: datetime, first_load: str) -> list[str]:
    lines = [
        "# LoRa's demodulation: processor time and frames found (LoRa's spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {options.runs} runs; seeds {options.seed} to"
        f" {options.seed + options.runs - 1}; then {result.noise_s:g} s of noise alone.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- Each run, {options.seconds:g} s of busy channels at {megas(RECEIVER_RATE_HZ)} MS/s, frames from 0 to 20 dB"
        f" whose time on the air adds up to {LORA_LOAD:g} of each channel's, whatever the others do, so that some"
        f" overlap; then {options.frames} frames at each spreading factor and SNR, one after another, senders"
        " 10 ppm off, 4/5 to 4/8, every spreading factor sought.",
        "- A frame is found when one returned carries its bytes at its spreading factor.",
        "",
        "## Verdicts",
        "",
        *lora_verdicts(result),
        "",
        "## Processor time, of one core",
        "",
        "| Run | One channel | Six channels | of which their filters | Six quiet channels | Load average |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for number, run in enumerate(result.runs, 1):
        lines.append(f"| {number} | {run.one_pct:.1f}% | {run.six_pct:.1f}% | {run.six_filters_pct:.1f}%"
                     f" | {run.quiet_pct:.1f}% | {run.load} |")
    lines += ["", "## Frames found, by their SNR against the datasheet's limit", "",
              "| SF | Limit (dB) | " + " | ".join(f"{margin:+g} dB" for margin in LORA_MARGINS_DB) + " |",
              "| --- " * (2 + len(LORA_MARGINS_DB)) + "|"]
    for spreading in lora_phy.SPREADING_FACTORS:
        shares = [share(result.found[spreading, margin], result.sent[spreading, margin]) for margin in LORA_MARGINS_DB]
        lines.append(f"| {spreading} | {lora_limit_db(spreading):g} | " + " | ".join(shares) + " |")
    lines += ["", f"On the busy channels: {share(result.busy_found, result.busy_sent)} of {result.busy_sent}, those"
                  f" that others overlap included. Frames dropped as their CRC failed: {result.failed}."]
    if result.snr_errors:
        lines += ["", "The SNR reported less the SNR sent, over the frames found: median, then the lowest and the"
                      f" highest: {spread(result.snr_errors)} dB."]
    if result.wrong:
        lines += ["", "## Returned, not sent", ""] + [f"- {each}" for each in result.wrong[:20]]
    return lines


def main_lora(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """LoRa's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_lora(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(lora_report(result, options, started, first_load)) + "\n", options, out, err)


# ---------------------------------------------------------------- NAVTEX

NAVTEX_RUNS = 3
NAVTEX_MESSAGES = 20                        # at each SNR, in each run
NAVTEX_SECONDS = 20.0                       # of the four busy channels, timed in each run
NAVTEX_CENTRES_HZ = (-14_000.0, 14_000.0, 400_000.0, -700_000.0)
NAVTEX_LIMIT_PCT = 20.0                     # rule 1: the four channels, of one core
NAVTEX_RULE_DB = 3.0                        # rule 2: at this SNR in 500 Hz,
NAVTEX_RIGHT_PCT = 99.0                     # of the characters
NAVTEX_NAMED_PCT = 95.0                     # of the messages, with their identity
NAVTEX_WRONG_PCT = 0.1                      # rule 3: of the characters, shown wrong without a mark
NAVTEX_MATCH_S = 0.02                       # a signal read is the one sent when it began this close
NAVTEX_TAIL_S = 12.0                        # noise after a scene, which lets its last station be gone


@dataclass
class NavtexMeasure:
    percent: list[float] = field(default_factory=list)          # rule 1's, each run
    filter_percent: list[float] = field(default_factory=list)   # its filters' part
    loads: list[str] = field(default_factory=list)
    characters: Counter[float] = field(default_factory=Counter)     # sent, by SNR
    right: Counter[float] = field(default_factory=Counter)
    wrong: Counter[float] = field(default_factory=Counter)      # shown, not the one sent, without a mark
    messages: Counter[float] = field(default_factory=Counter)
    named: Counter[float] = field(default_factory=Counter)      # come with their identity
    nameless: int = 0                                           # come without it
    invented: list[str] = field(default_factory=list)           # returned, not sent
    noise_s: float = 0.0
    noise_messages: int = 0
    noise_stations: int = 0

    def share_wrong(self) -> float:
        sent = self.characters.total()
        return 100 * self.wrong.total() / sent if sent else 0.0


def navtex_sent(scene: Any) -> list[tuple[float, str, float, bool]]:
    """What the scene's messages send after their identity, each character
    with when it begins, its transmission's level and whether it is the
    text's rather than ``NNNN`` or the lines after it."""
    characters = {elements: letter for letter, elements in navtex_modulator.LETTERS.items()}
    controls = {elements: character for character, elements in navtex_modulator.CONTROLS.items()}
    figures = {letter: figure for figure, letter in navtex_modulator.FIGURES.items()}
    sent = []
    for each in scene.transmissions:
        shifted = started = ended = False
        line = ""
        for index, elements in enumerate(each.signals):
            if elements in (navtex_modulator.PHASING, navtex_modulator.ALPHA):
                started, ended, line = False, False, ""
            elif elements in (navtex_modulator.TO_LETTERS, navtex_modulator.TO_FIGURES):
                shifted = elements == navtex_modulator.TO_FIGURES
            else:
                character = controls.get(elements) or characters[elements]
                character = figures[character] if shifted and character in figures else character
                started = started or character == "\r" and line.startswith("ZCZC")
                line = "" if character == "\n" else line + character
                if started:
                    time_s = each.start / scene.rate_hz + index * 2 * navtex.ELEMENTS * each.element_s
                    sent.append((time_s, character, each.level_db, not ended))
                    if line == "NNNN":
                        sent[-4:] = [(*before[:3], False) for before in sent[-4:]]
                        ended = True
    return sent


def navtex_characters(result: NavtexMeasure, scene: Any, messages: Sequence[navtex.Message]) -> None:
    """Compare each character that the scene's messages send with the one
    that the messages returned show at its time; one shown while none is
    sent is wrong too."""
    sent = navtex_sent(scene)
    times = [time_s for time_s, *_ in sent]
    for _, _, level, text in sent:
        result.characters[level] += text
    for message in messages:
        for time_s, shown in message.characters:
            if shown == navtex.LOST:
                continue
            place = bisect.bisect_left(times, time_s - NAVTEX_MATCH_S)
            if place < len(sent) and times[place] < time_s + NAVTEX_MATCH_S:
                _, character, level, text = sent[place]
                result.right[level] += text and shown == character
                result.wrong[level] += shown != character
            else:
                level = sent[max(place - 1, 0)][2] if sent else 0.0
                result.wrong[level] += 1


def navtex_messages(result: NavtexMeasure, scene: Any, messages: Sequence[navtex.Message]) -> None:
    """Find each message returned among those sent, by when its ``ZCZC``
    began; one returned again was not sent twice."""
    sent = []
    for each in scene.transmissions:
        codes, start = each.signals, 0
        for message in each.messages:
            start = codes.index(navtex_modulator.LETTERS["Z"], codes.index(navtex_modulator.PHASING, start))
            sent.append((each.start / scene.rate_hz + start * 2 * navtex.ELEMENTS * each.element_s, message,
                         each.level_db))
            result.messages[each.level_db] += 1
    sent.sort(key=lambda each: each[0])
    starts = [time_s for time_s, _, _ in sent]
    found = set()
    for message in messages:
        place = bisect.bisect_left(starts, message.time_s - 0.5)
        identity = None if message.station is None else f"{message.station}{message.subject}{message.number:02d}"
        if place < len(sent) and place not in found and starts[place] < message.time_s + 0.5 \
                and identity in (None, sent[place][1].identity):
            found.add(place)
            if identity is None:
                result.nameless += 1
            else:
                result.named[sent[place][2]] += 1
        else:
            result.invented.append(f"{identity or 'no identity'}, at {message.time_s:.1f} s: {message.text[:40]!r}")


def decode_navtex(scene: Any, progress: Callable[[str], None] | None = None
                  ) -> tuple[list[navtex.Message], int]:
    """A scene at the channel's rate through the core's channel filter: its
    messages and how many stations were found."""
    filtering = _Channel(ChannelInput(0.0, navtex.CHANNEL_WIDTH_HZ, navtex.CHANNEL_RATE_HZ), 0.0, scene.rate_hz, 1.0)
    receiver, reader = navtex.Receiver(), navtex.Reader()
    messages: list[navtex.Message] = []
    step = round(scene.rate_hz)
    for number, start in enumerate(range(0, scene.end + round(NAVTEX_TAIL_S * scene.rate_hz), step), 1):
        messages += reader.process(receiver.process(filtering.filter.process(scene.block(start, step))))
        if progress is not None and number % 600 == 0:
            progress(f"  {number // 60} min of noise")
    return messages, receiver.found


def time_navtex(seconds: float, seed: int) -> tuple[float, float, list[navtex.Message]]:
    """Four busy channels from the receiver's rate: percent of one core, the
    filters' part, and the messages returned."""
    size = block_size(RECEIVER_RATE_HZ)
    scene = navtex_modulator.busy(RECEIVER_RATE_HZ, seconds, seed, centres_hz=NAVTEX_CENTRES_HZ)
    bank = FilterBank([_Channel(ChannelInput(centre_hz, navtex.CHANNEL_WIDTH_HZ, navtex.CHANNEL_RATE_HZ), 0.0,
                                RECEIVER_RATE_HZ, 1.0).filter for centre_hz in NAVTEX_CENTRES_HZ])
    channels = [(navtex.Receiver(), navtex.Reader()) for _ in NAVTEX_CENTRES_HZ]
    filtered = whole = 0
    messages: list[navtex.Message] = []
    blocks = max(1, round(seconds * RECEIVER_RATE_HZ / size))
    for index in range(blocks):
        samples = scene.block(index * size, size)
        began = time.thread_time_ns()
        parts = bank.process(samples)
        filtered += time.thread_time_ns() - began
        for (receiver, reader), part in zip(channels, parts):
            messages += reader.process(receiver.process(part))
        whole += time.thread_time_ns() - began
    period = blocks * size / RECEIVER_RATE_HZ
    return whole / 1e9 / period * 100, filtered / 1e9 / period * 100, messages


def measure_navtex(options: argparse.Namespace, progress: Callable[[str], None]) -> NavtexMeasure:
    result = NavtexMeasure()
    for number in range(options.runs):
        seed = options.seed + number
        progress(f"Run {number + 1} of {options.runs}")
        progress("  processor time")
        percent, filter_percent, _ = time_navtex(options.seconds, seed)
        result.percent.append(percent)
        result.filter_percent.append(filter_percent)
        result.loads.append(load())
        progress("  messages at each SNR")
        scene = navtex_modulator.alone(navtex.CHANNEL_RATE_HZ, options.messages, seed)
        messages, _ = decode_navtex(scene)
        navtex_characters(result, scene, messages)
        navtex_messages(result, scene, messages)
    result.noise_s = options.noise_s
    progress(f"Noise alone, {options.noise_s:g} s")
    quiet = navtex_modulator.quiet(navtex.CHANNEL_RATE_HZ, options.noise_s, options.seed + options.runs)
    messages, result.noise_stations = decode_navtex(quiet, progress)
    result.noise_messages = len(messages)
    navtex_messages(result, quiet, messages)
    return result


def navtex_verdicts(result: NavtexMeasure) -> list[str]:
    cost = statistics.median(result.percent)
    level = NAVTEX_RULE_DB
    right = 100 * result.right[level] / result.characters[level] if result.characters[level] else 0.0
    named = 100 * result.named[level] / result.messages[level] if result.messages[level] else 0.0
    wrong = result.share_wrong()
    return [
        f"1. Processor time, the filters included, median of the runs: four channels {cost:.1f}% of one core"
        f" (rule {NAVTEX_LIMIT_PCT:g}%): {'passes' if cost < NAVTEX_LIMIT_PCT else 'fails'}.",
        f"2. At {level:g} dB in 500 Hz: {right:.2f}% of the characters right (rule {NAVTEX_RIGHT_PCT:g}%):"
        f" {'passes' if right >= NAVTEX_RIGHT_PCT else 'fails'}; {named:.1f}% of the messages with their identity"
        f" (rule {NAVTEX_NAMED_PCT:g}%): {'passes' if named >= NAVTEX_NAMED_PCT else 'fails'}.",
        f"3. Messages returned, not sent: {len(result.invented)}, of which {result.noise_messages} over"
        f" {result.noise_s:g} s of noise alone (rule 0): {'passes' if not result.invented else 'fails'}; characters"
        f" shown wrong without a mark, over every SNR: {wrong:.3f}% (rule {NAVTEX_WRONG_PCT:g}%):"
        f" {'passes' if wrong < NAVTEX_WRONG_PCT else 'fails'}.",
    ]


def navtex_report(result: NavtexMeasure, options: argparse.Namespace, started: datetime,
                  first_load: str) -> list[str]:
    lines = [
        "# NAVTEX's decoding: processor time and characters read (NAVTEX's spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {options.runs} runs; seeds {options.seed} to"
        f" {options.seed + options.runs - 1}; then {result.noise_s:g} s of noise alone.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start,"
        f" {', '.join(result.loads)} after each run's processor time.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- Each run, {options.messages} messages at each SNR, one to three in a broadcast, each carrier within"
        f" {navtex_modulator.OFFSET_HZ:g} Hz and each clock {navtex_modulator.CLOCK_PPM:g} ppm off, over white noise,"
        " the SNR in 500 Hz; and four busy channels at 10 dB from"
        f" {megas(RECEIVER_RATE_HZ)} MS/s, {options.seconds:g} s.",
        "",
        "## Verdicts",
        "",
        *navtex_verdicts(result),
        "",
        "## Characters and messages",
        "",
        "| SNR (dB) | Characters | Right | Lost, marked | Wrong, not marked | Messages | With their identity |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for level in navtex_modulator.LEVELS_DB:
        sent = result.characters[level]
        lost = sent - result.right[level] - result.wrong[level]
        lines.append(f"| {level:g} | {sent} | {share(result.right[level], sent)} | {share(lost, sent)}"
                     f" | {result.wrong[level]} | {result.messages[level]}"
                     f" | {share(result.named[level], result.messages[level])} |")
    lines += [
        "",
        "## Processor time",
        "",
        "Percent of one core, each run: the four channels"
        f" {', '.join(f'{percent:.1f}' for percent in result.percent)}, of which their filters"
        f" {', '.join(f'{percent:.1f}' for percent in result.filter_percent)}.",
        "",
        "## Apart from the rules",
        "",
        f"Messages come without their identity: {result.nameless}. Stations found over the noise alone:"
        f" {result.noise_stations}.",
    ]
    if result.invented:
        lines += ["", "## Returned, not sent", ""] + [f"- {each}" for each in result.invented[:20]]
    return lines


def main_navtex(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """NAVTEX's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_navtex(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(navtex_report(result, options, started, first_load)) + "\n", options, out, err)


# ---------------------------------------------------------------- The weather fax

FAX_RUNS = 3
FAX_CHARTS = 8                              # at each SNR, and joined late, in each run: each kind once
FAX_SECONDS = 20.0                          # of a chart, timed in each run
FAX_CENTRE_HZ = 400_000.0                   # the station timed, from the receiver's centre
FAX_LIMIT_PCT = 10.0                        # rule 1: of one core
FAX_FRAMED_DB = 3.0                         # rule 2: at this SNR in 3 kHz,
FAX_FRAMED_PCT = 95.0                       # of the charts,
FAX_FRAMED_POINTS = 5.0                     # within this many of a line's 1,810 points
FAX_IMAGE_DB = 10.0                         # rule 3: at this SNR,
FAX_IMAGE_PCT = 95.0                        # of the black points, and of the white ones
FAX_GREY_DB = 20.0                          # at this one,
FAX_GREY_PCT = 2.0                          # each grey's mean error, of the scale
FAX_SLANT_POINTS = 1                        # the last lines from the first ones
FAX_LATE_DB = 10.0                          # rule 4: at this SNR,
FAX_LATE_PCT = 95.0                         # of the charts joined late,
FAX_LATE_S = 30.0                           # shown within this
FAX_REST_DB = 20.0                          # rule 5: the carrier at rest
FAX_ENDS = 100                              # lines at each end of a chart that tell its slant


@dataclass
class FaxMeasure:
    percent: list[float] = field(default_factory=list)          # rule 1's, each run
    filter_percent: list[float] = field(default_factory=list)   # its filter's part
    loads: list[str] = field(default_factory=list)
    charts: Counter[float] = field(default_factory=Counter)     # sent, by SNR
    framed: Counter[float] = field(default_factory=Counter)     # rule 2's
    points: dict[float, list[float]] = field(default_factory=dict)  # how far each framed chart is, by SNR
    blacks: dict[float, list[float]] = field(default_factory=dict)  # percent right, each whole chart, by SNR
    whites: dict[float, list[float]] = field(default_factory=dict)
    one_for_one: dict[float, list[float]] = field(default_factory=dict)     # of the black points, once corrected
    greys: dict[float, list[float]] = field(default_factory=dict)   # each grey's mean error, percent of the scale
    slants: list[int] = field(default_factory=list)
    late: int = 0                                               # charts joined late
    late_kept: int = 0
    late_s: list[float] = field(default_factory=list)           # when each was shown
    invented: list[str] = field(default_factory=list)           # returned, not sent, or in two
    noise_s: float = 0.0
    noise_charts: int = 0
    rest_charts: int = 0


def decode_fax(scene: Any) -> tuple[list[fax.Chart], float | None]:
    """A scene at the channel's rate through the core's channel filter: its
    charts, and when the first one was shown."""
    filtering = _Channel(ChannelInput(0.0, fax.CHANNEL_WIDTH_HZ, fax.CHANNEL_RATE_HZ), 0.0, scene.rate_hz, 1.0)
    delay_s = filtering.filter._delay / scene.rate_hz
    decoder = fax.FaxDecoder()
    charts: list[fax.Chart] = []
    shown = None
    step = round(scene.rate_hz)
    for start in range(0, scene.end + step, step):
        charts += decoder.process(filtering.filter.process(scene.block(start, step)))
        if shown is None and decoder.receiving is not None:
            shown = (start + step) / scene.rate_hz
    charts += decoder.finish()
    for chart in charts:
        chart.start_s -= delay_s
    return charts, shown


def fax_sent(result: FaxMeasure, scene: Any, charts: Sequence[fax.Chart]) -> list[tuple[Any, float, fax.Chart]]:
    """Each chart sent in a scene with the time of its first line and the
    chart returned for it; those returned besides were invented."""
    found = []
    left = list(charts)
    for each in scene.transmissions:
        first_s = each.start / scene.rate_hz + each.first_line_s
        last_s = each.start / scene.rate_hz + each.last_line_s
        near = [chart for chart in left if first_s - 5 < chart.start_s < last_s]
        if near:
            found.append((each, first_s, near[0]))
            left.remove(near[0])
    for chart in left:
        result.invented.append(f"{chart.lines} lines at {chart.start_s:.1f} s, found by its {chart.found}")
    return found


def fax_framing(result: FaxMeasure, scene: Any, charts: Sequence[fax.Chart]) -> None:
    """Rule 2's tally."""
    for each in scene.transmissions:
        result.charts[each.level_db] += 1
    for each, first_s, chart in fax_sent(result, scene, charts):
        away = (chart.start_s - first_s) / each.line_s * fax.width(576)
        if chart.framed:
            result.points.setdefault(each.level_db, []).append(away)
        result.framed[each.level_db] += (
            chart.found == "tones" and (chart.speed, chart.index) == (each.speed, each.index) and chart.framed
            and abs(away) <= FAX_FRAMED_POINTS and chart.ended == "tone")


def fax_away(received: np.ndarray, sent: np.ndarray) -> int:
    """How many points to the right of those sent the lines received are."""
    spectra = [np.fft.rfft(each - each.mean(), axis=1) for each in (received.astype(float), sent.astype(float))]
    match = np.fft.irfft((spectra[0] * np.conj(spectra[1])).sum(axis=0), sent.shape[1])
    place = int(np.argmax(match))
    return place if place <= sent.shape[1] // 2 else place - sent.shape[1]


def fax_image(result: FaxMeasure, scene: Any, charts: Sequence[fax.Chart]) -> None:
    """Rule 3's tally, on a whole chart."""
    for each, first_s, chart in fax_sent(result, scene, charts):
        level, across = each.level_db, chart.pixels.shape[1]
        count = min(chart.lines, len(each.pixels))
        sent, received = each.pixels[:count], chart.pixels[:count]
        # Where each point received begins and ends among those sent.
        points = np.arange(count * across + 1) * (60 / each.speed) / each.line_s
        points += (chart.start_s - first_s) / each.line_s * across
        places = np.clip(points.astype(np.int64), 0, count * across - 1)
        flat = sent.reshape(-1)
        begun, ended = flat[places[:-1]], flat[places[1:]]
        during = np.where(begun == ended, begun.astype(np.int16), np.int16(-1)).reshape(count, across)
        result.blacks.setdefault(level, []).append(100 * float((received[during == 0] < 128).mean()))
        result.whites.setdefault(level, []).append(100 * float((received[during == 255] >= 128).mean()))
        for grey in fax_modulator.GREYS[1:-1]:
            error = float(received[during == grey].mean()) - grey
            result.greys.setdefault(level, []).append(100 * error / 255)
        slant_ppm = -each.clock_ppm             # a slow clock's lines are longer, and lean to the right
        straight = fax.corrected(received, 0, slant_ppm)
        ends = min(FAX_ENDS, count // 2)
        first, last = fax_away(straight[:ends], sent[:ends]), fax_away(straight[-ends:], sent[-ends:])
        result.slants.append(last - first)
        straight = fax.corrected(received, -first, slant_ppm)
        result.one_for_one.setdefault(level, []).append(100 * float((straight[sent == 0] < 128).mean()))


def time_fax(seconds: float, seed: int) -> tuple[float, float]:
    """A chart being received from the receiver's rate: percent of one core,
    and the filter's part."""
    size = block_size(RECEIVER_RATE_HZ)
    scene = fax_modulator.whole(RECEIVER_RATE_HZ, FAX_IMAGE_DB, seed, lines=2 * math.ceil(seconds) + 60)
    sent = scene.transmissions[0]
    sent.offset_hz += FAX_CENTRE_HZ
    channel = ChannelInput(FAX_CENTRE_HZ, fax.CHANNEL_WIDTH_HZ, fax.CHANNEL_RATE_HZ)
    filtering = _Channel(channel, 0.0, RECEIVER_RATE_HZ, 1.0)
    decoder = fax.FaxDecoder()
    # Its last seconds of phasing and what follows, the decoder on the chart.
    start = sent.start + round((sent.first_line_s - 12.0) * RECEIVER_RATE_HZ)
    filtered = whole = blocks = 0
    while blocks * size < seconds * RECEIVER_RATE_HZ:
        samples = scene.block(start, size)
        start += size
        timed = decoder.receiving is not None
        began = time.thread_time_ns()
        part = filtering.filter.process(samples)
        between = time.thread_time_ns()
        decoder.process(part)
        if timed:
            whole += time.thread_time_ns() - began
            filtered += between - began
            blocks += 1
        elif start > sent.end(RECEIVER_RATE_HZ):
            raise RuntimeError("the chart to time was not found")
    period = blocks * size / RECEIVER_RATE_HZ
    return whole / 1e9 / period * 100, filtered / 1e9 / period * 100


def measure_fax(options: argparse.Namespace, progress: Callable[[str], None]) -> FaxMeasure:
    result = FaxMeasure()
    rate_hz = fax.CHANNEL_RATE_HZ
    for number in range(options.runs):
        seed = options.seed + number
        progress(f"Run {number + 1} of {options.runs}")
        progress("  processor time")
        percent, filter_percent = time_fax(options.seconds, seed)
        result.percent.append(percent)
        result.filter_percent.append(filter_percent)
        result.loads.append(load())
        progress("  short charts at each SNR")
        scene = fax_modulator.framed(rate_hz, options.charts, seed)
        fax_framing(result, scene, decode_fax(scene)[0])
        progress("  whole charts")
        for level in (FAX_IMAGE_DB, FAX_GREY_DB):
            scene = fax_modulator.whole(rate_hz, level, seed)
            fax_image(result, scene, decode_fax(scene)[0])
        progress("  charts joined late")
        for scene in fax_modulator.joined(rate_hz, options.charts, FAX_LATE_DB, seed):
            charts, shown = decode_fax(scene)
            result.late += 1
            for _, _, chart in fax_sent(result, scene, charts):
                if shown is not None:
                    result.late_s.append(shown)
                    result.late_kept += shown <= FAX_LATE_S and not chart.complete
    result.noise_s = options.noise_s
    seed = options.seed + options.runs
    progress(f"Noise alone, {options.noise_s:g} s")
    scene = fax_modulator.quiet(rate_hz, options.noise_s, seed)
    charts = decode_fax(scene)[0]
    result.noise_charts = len(charts)
    fax_sent(result, scene, charts)
    progress(f"A carrier at rest, {options.noise_s:g} s")
    for offset_hz in (-fax.DEVIATION_HZ, 0.0, fax.DEVIATION_HZ):
        scene = fax_modulator.resting(rate_hz, options.noise_s / 3, seed, FAX_REST_DB, offset_hz)
        charts = decode_fax(scene)[0]
        result.rest_charts += len(charts)
        fax_sent(result, scene, charts)
    return result


def fax_verdicts(result: FaxMeasure) -> list[str]:
    def verdict(passes: bool) -> str:
        return "passes" if passes else "fails"

    cost = statistics.median(result.percent)
    framed = 100 * result.framed[FAX_FRAMED_DB] / max(result.charts[FAX_FRAMED_DB], 1)
    black, white = (statistics.fmean(each.get(FAX_IMAGE_DB, [0.0])) for each in (result.blacks, result.whites))
    grey = max((abs(error) for error in result.greys.get(FAX_GREY_DB, [100.0])))
    slant = max((abs(points) for points in result.slants), default=fax.width(576))
    late = 100 * result.late_kept / max(result.late, 1)
    return [
        f"1. Processor time, the filter included, median of the runs: a chart being received {cost:.1f}% of one core"
        f" (rule {FAX_LIMIT_PCT:g}%): {verdict(cost < FAX_LIMIT_PCT)}.",
        f"2. At {FAX_FRAMED_DB:g} dB in 3 kHz: {framed:.1f}% of the charts started by their tone, framed within"
        f" {FAX_FRAMED_POINTS:g} points and ended by their tone (rule {FAX_FRAMED_PCT:g}%):"
        f" {verdict(framed >= FAX_FRAMED_PCT)}.",
        f"3. At {FAX_IMAGE_DB:g} dB: {black:.1f}% of the black points and {white:.1f}% of the white ones right"
        f" (rule {FAX_IMAGE_PCT:g}%): {verdict(min(black, white) >= FAX_IMAGE_PCT)}; at {FAX_GREY_DB:g} dB, the greys"
        f" within {grey:.1f}% (rule {FAX_GREY_PCT:g}%): {verdict(grey <= FAX_GREY_PCT)}; the last lines within"
        f" {slant} points of the first ones, once straightened (rule {FAX_SLANT_POINTS}):"
        f" {verdict(slant <= FAX_SLANT_POINTS)}.",
        f"4. At {FAX_LATE_DB:g} dB: {late:.1f}% of the charts joined late kept, shown within {FAX_LATE_S:g} s and"
        f" marked incomplete (rule {FAX_LATE_PCT:g}%): {verdict(late >= FAX_LATE_PCT)}.",
        f"5. Charts returned, not sent or in two: {len(result.invented)}, of which {result.noise_charts} over"
        f" {result.noise_s:g} s of noise alone and {result.rest_charts} over as long of a carrier at rest (rule 0):"
        f" {verdict(not result.invented)}.",
    ]


def fax_report(result: FaxMeasure, options: argparse.Namespace, started: datetime, first_load: str) -> list[str]:
    lines = [
        "# The weather fax's decoding: processor time, framing and image (the fax's spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {options.runs} runs; seeds {options.seed} to"
        f" {options.seed + options.runs - 1}; then {result.noise_s:g} s of noise alone and of a carrier at rest.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start,"
        f" {', '.join(result.loads)} after each run's processor time.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- Each run, {options.charts} short charts at each SNR, of every speed, index and phasing, a chart of ten"
        f" minutes at {FAX_IMAGE_DB:g} and at {FAX_GREY_DB:g} dB, and {options.charts} joined late, each carrier within"
        f" {fax_modulator.OFFSET_HZ:g} Hz and each clock {fax_modulator.CLOCK_PPM:g} ppm off, over white noise, the SNR"
        f" in 3 kHz; and a chart at {FAX_IMAGE_DB:g} dB from {megas(RECEIVER_RATE_HZ)} MS/s, {options.seconds:g} s.",
        "",
        "## Verdicts",
        "",
        *fax_verdicts(result),
        "",
        "## Charts framed",
        "",
        "| SNR (dB) | Charts | Started, framed and ended | Farthest from their first point |",
        "| --- | --- | --- | --- |",
    ]
    for level in fax_modulator.LEVELS_DB:
        away = max((abs(points) for points in result.points.get(level, [])), default=None)
        lines.append(f"| {level:g} | {result.charts[level]} | {share(result.framed[level], result.charts[level])}"
                     f" | {'none framed' if away is None else f'{away:.1f} points'} |")
    lines += [
        "",
        "## The image",
        "",
        "| SNR (dB) | Black points right | White points right | Greys, farthest mean error"
        " | Black points one for one |",
        "| --- | --- | --- | --- | --- |",
    ]
    for level in sorted(result.blacks):
        lines.append(f"| {level:g} | {statistics.fmean(result.blacks[level]):.1f}%"
                     f" | {statistics.fmean(result.whites[level]):.1f}%"
                     f" | {max(abs(error) for error in result.greys[level]):.1f}%"
                     f" | {statistics.fmean(result.one_for_one[level]):.1f}% |")
    lines += [
        "",
        "## Processor time",
        "",
        f"Percent of one core, each run: a chart {', '.join(f'{percent:.1f}' for percent in result.percent)}, of which"
        f" its filter {', '.join(f'{percent:.1f}' for percent in result.filter_percent)}.",
        "",
        "## Apart from the rules",
        "",
        "Charts joined late, shown after at most"
        f" {max(result.late_s, default=0.0):.0f} s.",
    ]
    if result.invented:
        lines += ["", "## Returned, not sent, or in two", ""] + [f"- {each}" for each in result.invented[:20]]
    return lines


def main_fax(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """The weather fax's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_fax(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(fax_report(result, options, started, first_load)) + "\n", options, out, err)


# ---------------------------------------------------------------- ACARS

ACARS_RUNS = 3
ACARS_MESSAGES = 300                        # at each C/N, in each run
ACARS_SECONDS = 20.0                        # of the five busy channels, timed in each run
ACARS_CENTRES_HZ = (-225_000.0, -125_000.0, 50_000.0, 150_000.0, 700_000.0)     # a region's four, and a free one
ACARS_LIMIT_PCT = 20.0                      # rule 1: the five channels, of one core
ACARS_RULE_DB = 8.0                         # rule 2: at this C/N in 25 kHz,
ACARS_FOUND_PCT = 95.0                      # of the blocks
ACARS_CORRECTIONS = (0, 1, 2)               # rule 3: wrong bits put right in a block
ACARS_MATCH_S = 0.01                        # a block returned is the one sent when it began this close


@dataclass
class AcarsMeasure:
    """Rule 1's figures by run; the blocks sent by C/N; by how many wrong
    bits are put right, those found, those returned that were not sent and
    how many of them came over the noise alone."""

    percent: dict[int, list[float]] = field(default_factory=lambda: {each: [] for each in ACARS_CORRECTIONS})
    filter_percent: list[float] = field(default_factory=list)
    loads: list[str] = field(default_factory=list)
    sent: Counter[float] = field(default_factory=Counter)
    found: dict[int, Counter[float]] = field(
        default_factory=lambda: {each: Counter() for each in ACARS_CORRECTIONS})
    invented: dict[int, list[str]] = field(default_factory=lambda: {each: [] for each in ACARS_CORRECTIONS})
    noise_blocks: dict[int, int] = field(default_factory=dict)
    noise_s: float = 0.0

    def kept(self) -> int | None:
        """Rule 3's: the most wrong bits put right without a block returned
        that was not sent, nor with fewer; None where even none does."""
        clean = [each for each in ACARS_CORRECTIONS if not any(self.invented[less] for less in range(each + 1))]
        return clean[-1] if clean else None


def acars_found(result: AcarsMeasure, corrections: int, scene: Any, blocks: Sequence[acars_link.Block]) -> None:
    """Find each block returned among those sent, by when its ``+*`` began
    and all its fields; one returned again was not sent twice."""
    modulator = acars_modulator
    sent = [(each.start / scene.rate_hz + each.before_s + 8 * modulator.PRE_KEY * each.bit_s, each)
            for each in scene.transmissions]
    starts = [time_s for time_s, _ in sent]
    taken = set()
    for block in blocks:
        place = bisect.bisect_left(starts, block.time_s - ACARS_MATCH_S)
        fields = modulator.Block(block.mode, block.registration, block.acknowledgement, block.label, block.block_id,
                                 block.text, block.more)
        if place < len(sent) and place not in taken and starts[place] < block.time_s + ACARS_MATCH_S \
                and sent[place][1].block == fields:
            taken.add(place)
            result.found[corrections][sent[place][1].level_db] += 1
        else:
            result.invented[corrections].append(
                f"{corrections} corrected at most, {block.corrected} here, at {block.time_s:.2f} s:"
                f" {block.registration!r} {block.label!r} {block.text[:40]!r}")


def decode_acars(scene: Any, progress: Callable[[str], None] | None = None) -> dict[int, list[acars_link.Block]]:
    """A scene at the channel's rate through the core's channel filter: its
    blocks, by how many wrong bits are put right."""
    filtering = _Channel(ChannelInput(0.0, acars_link.CHANNEL_WIDTH_HZ, acars_link.CHANNEL_RATE_HZ), 0.0,
                         scene.rate_hz, 1.0)
    receivers = {each: acars_link.Receiver(each) for each in ACARS_CORRECTIONS}
    blocks: dict[int, list[acars_link.Block]] = {each: [] for each in ACARS_CORRECTIONS}
    step = round(scene.rate_hz)
    for number, start in enumerate(range(0, scene.end + step, step), 1):
        samples = filtering.filter.process(scene.block(start, step))
        for each, receiver in receivers.items():
            blocks[each] += receiver.process(samples)
        if progress is not None and number % 600 == 0:
            progress(f"  {number // 60} min of noise")
    return blocks


def time_acars(seconds: float, seed: int) -> tuple[dict[int, float], float]:
    """Five busy channels from the receiver's rate: percent of one core by
    how many wrong bits are put right, and the filters' part."""
    size = block_size(RECEIVER_RATE_HZ)
    scene = acars_modulator.busy(RECEIVER_RATE_HZ, seconds, seed, centres_hz=ACARS_CENTRES_HZ)
    bank = FilterBank([_Channel(ChannelInput(centre_hz, acars_link.CHANNEL_WIDTH_HZ, acars_link.CHANNEL_RATE_HZ), 0.0,
                                RECEIVER_RATE_HZ, 1.0).filter for centre_hz in ACARS_CENTRES_HZ])
    channels = {each: [acars_link.Receiver(each) for _ in ACARS_CENTRES_HZ] for each in ACARS_CORRECTIONS}
    filtered = 0
    decoded = dict.fromkeys(ACARS_CORRECTIONS, 0)
    blocks = max(1, round(seconds * RECEIVER_RATE_HZ / size))
    for index in range(blocks):
        samples = scene.block(index * size, size)
        began = time.thread_time_ns()
        parts = bank.process(samples)
        filtered += time.thread_time_ns() - began
        for each, receivers in channels.items():
            began = time.thread_time_ns()
            for receiver, part in zip(receivers, parts):
                receiver.process(part)
            decoded[each] += time.thread_time_ns() - began
    period = blocks * size / RECEIVER_RATE_HZ
    return ({each: (filtered + spent) / 1e9 / period * 100 for each, spent in decoded.items()},
            filtered / 1e9 / period * 100)


def measure_acars(options: argparse.Namespace, progress: Callable[[str], None]) -> AcarsMeasure:
    result = AcarsMeasure()
    for number in range(options.runs):
        seed = options.seed + number
        progress(f"Run {number + 1} of {options.runs}")
        progress("  processor time")
        percent, filter_percent = time_acars(options.seconds, seed)
        for each, spent in percent.items():
            result.percent[each].append(spent)
        result.filter_percent.append(filter_percent)
        result.loads.append(load())
        progress("  blocks at each C/N")
        scene = acars_modulator.alone(acars_link.CHANNEL_RATE_HZ, options.messages, seed)
        result.sent.update(each.level_db for each in scene.transmissions)
        for each, blocks in decode_acars(scene).items():
            acars_found(result, each, scene, blocks)
    result.noise_s = options.noise_s
    progress(f"Noise alone, {options.noise_s:g} s")
    quiet = acars_modulator.quiet(acars_link.CHANNEL_RATE_HZ, options.noise_s, options.seed + options.runs)
    for each, blocks in decode_acars(quiet, progress).items():
        result.noise_blocks[each] = len(blocks)
        acars_found(result, each, quiet, blocks)
    return result


def acars_verdicts(result: AcarsMeasure) -> list[str]:
    kept = result.kept()
    shown = kept if kept is not None else ACARS_CORRECTIONS[0]
    cost = statistics.median(result.percent[shown])
    level = ACARS_RULE_DB
    found = 100 * result.found[shown][level] / result.sent[level] if result.sent[level] else 0.0
    returned = "; ".join(f"{len(result.invented[each])} with {each} corrected, {result.noise_blocks.get(each, 0)} of"
                         " them over the noise alone" for each in ACARS_CORRECTIONS)
    return [
        f"1. Processor time, the filters included, median of the runs: {len(ACARS_CENTRES_HZ)} channels {cost:.1f}% of"
        f" one core (rule {ACARS_LIMIT_PCT:g}%): {'passes' if cost < ACARS_LIMIT_PCT else 'fails'}.",
        f"2. At {level:g} dB in 25 kHz, {shown} wrong bits put right at most: {found:.1f}% of the blocks (rule"
        f" {ACARS_FOUND_PCT:g}%): {'passes' if found >= ACARS_FOUND_PCT else 'fails'}.",
        f"3. Wrong bits put right in a block, the most that return nothing not sent:"
        f" {'none, not even without correction: fails' if kept is None else f'{kept}: passes'}.",
        f"4. Blocks returned, not sent, over every C/N and {result.noise_s:g} s of noise alone: {returned} (rule 0 with"
        f" {shown}): {'fails' if result.invented[shown] else 'passes'}.",
    ]


def acars_report(result: AcarsMeasure, options: argparse.Namespace, started: datetime, first_load: str) -> list[str]:
    modulator = acars_modulator
    lines = [
        "# ACARS's decoding: processor time and blocks found (ACARS's spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {options.runs} runs; seeds {options.seed} to"
        f" {options.seed + options.runs - 1}; then {result.noise_s:g} s of noise alone.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start,"
        f" {', '.join(result.loads)} after each run's processor time.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- Each run, {options.messages} blocks at each C/N, their texts of none to {modulator.TEXT_MAX} characters,"
        f" each carrier within {modulator.OFFSET_HZ:g} Hz, each clock within {modulator.CLOCK_PPM:g} ppm and each"
        f" modulation depth between {modulator.DEPTHS[0]:.0%} and {modulator.DEPTHS[1]:.0%}, over white noise, the C/N"
        f" the carrier's in 25 kHz; and {len(ACARS_CENTRES_HZ)} busy channels at 12 dB from"
        f" {megas(RECEIVER_RATE_HZ)} MS/s, {options.seconds:g} s.",
        "",
        "## Verdicts",
        "",
        *acars_verdicts(result),
        "",
        "## Blocks found",
        "",
        f"| C/N (dB) | Sent | {' | '.join(f'{each} corrected' for each in ACARS_CORRECTIONS)} |",
        f"| --- | --- |{' --- |' * len(ACARS_CORRECTIONS)}",
    ]
    for level in modulator.LEVELS_DB:
        sent = result.sent[level]
        found = " | ".join(share(result.found[each][level], sent) for each in ACARS_CORRECTIONS)
        lines.append(f"| {level:g} | {sent} | {found} |")
    lines += ["", "## Processor time", "", "Percent of one core, each run, the filters included:"]
    lines += [f"- {each} corrected: {', '.join(f'{percent:.1f}' for percent in result.percent[each])}."
              for each in ACARS_CORRECTIONS]
    lines += [f"- The filters alone: {', '.join(f'{percent:.1f}' for percent in result.filter_percent)}."]
    invented = [each for corrections in ACARS_CORRECTIONS for each in result.invented[corrections]]
    if invented:
        lines += ["", "## Returned, not sent", ""] + [f"- {each}" for each in invented[:20]]
    return lines


def main_acars(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """ACARS's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_acars(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(acars_report(result, options, started, first_load)) + "\n", options, out, err)


# ---------------------------------------------------------------- VDL Mode 2

VDL2_RUNS = 3
VDL2_MESSAGES = 300                         # at each C/N, in each run
VDL2_SECONDS = 20.0                         # of the six busy channels, timed in each run
VDL2_CENTRES_HZ = (50_000.0, 75_000.0, 100_000.0, 125_000.0, 150_000.0, 175_000.0)
VDL2_LIMIT_PCT = 25.0                       # rule 1: the six channels, of one core
VDL2_RULE_DB = 16.0                         # rule 2: at this C/N in 25 kHz,
VDL2_FOUND_PCT = 95.0                       # of the messages
VDL2_MATCH_S = 0.002                        # a frame returned is the one sent when its burst began this close


@dataclass
class Vdl2Measure:
    """Rule 1's figures by run; the messages sent and found by C/N; the
    frames returned that were not sent, and how many came over the noise
    alone."""

    percent: list[float] = field(default_factory=list)
    filter_percent: list[float] = field(default_factory=list)
    loads: list[str] = field(default_factory=list)
    sent: Counter[float] = field(default_factory=Counter)
    found: Counter[float] = field(default_factory=Counter)
    invented: list[str] = field(default_factory=list)
    noise_frames: int = 0
    noise_s: float = 0.0


def vdl2_found(result: Vdl2Measure, scene: Any, frames: Sequence[vdl2_link.Frame]) -> None:
    """Find each frame returned among those sent, by when its burst began,
    all its fields and its ACARS block's; one returned again was not sent
    twice."""
    modulator = vdl2_modulator
    starts = [each.start / scene.rate_hz + each.word_s for each in scene.transmissions]
    left = [[each.data for each in sent.frames] for sent in scene.transmissions]
    for frame in frames:
        place = bisect.bisect_left(starts, frame.time_s - VDL2_MATCH_S)
        fields = modulator.Frame((frame.source.kind, frame.source.address),
                                 (frame.destination.kind, frame.destination.address), frame.control, frame.data,
                                 frame.on_ground, frame.response)
        block = frame.acars
        if place < len(starts) and starts[place] < frame.time_s + VDL2_MATCH_S \
                and fields in scene.transmissions[place].frames and frame.data in left[place] \
                and block is not None and frame.data == modulator.Block(
                    block.mode, block.registration, block.acknowledgement, block.label, block.block_id, block.text,
                    block.more).data():
            left[place].remove(frame.data)
            result.found[scene.transmissions[place].level_db] += 1
        else:
            result.invented.append(f"at {frame.time_s:.2f} s, {frame.corrected} octets put right: control"
                                   f" {frame.control:#04x}, {frame.data[:24].hex()}")


def decode_vdl2(scene: Any, progress: Callable[[str], None] | None = None) -> list[vdl2_link.Frame]:
    """A scene at the channel's rate through the core's channel filter: its
    frames."""
    filtering = _Channel(ChannelInput(0.0, vdl2_link.CHANNEL_WIDTH_HZ, vdl2_link.CHANNEL_RATE_HZ), 0.0,
                         scene.rate_hz, 1.0)
    receiver = vdl2_link.Receiver()
    frames: list[vdl2_link.Frame] = []
    step = round(scene.rate_hz)
    for number, start in enumerate(range(0, scene.end + step, step), 1):
        frames += receiver.process(filtering.filter.process(scene.block(start, step)))
        if progress is not None and number % 600 == 0:
            progress(f"  {number // 60} min of noise")
    return frames


def time_vdl2(seconds: float, seed: int) -> tuple[float, float]:
    """Six busy channels from the receiver's rate: percent of one core, and
    the filters' part."""
    size = block_size(RECEIVER_RATE_HZ)
    scene = vdl2_modulator.busy(RECEIVER_RATE_HZ, seconds, seed, centres_hz=VDL2_CENTRES_HZ)
    bank = FilterBank([_Channel(ChannelInput(centre_hz, vdl2_link.CHANNEL_WIDTH_HZ, vdl2_link.CHANNEL_RATE_HZ), 0.0,
                                RECEIVER_RATE_HZ, 1.0).filter for centre_hz in VDL2_CENTRES_HZ])
    receivers = [vdl2_link.Receiver() for _ in VDL2_CENTRES_HZ]
    filtered = decoded = 0
    blocks = max(1, round(seconds * RECEIVER_RATE_HZ / size))
    for index in range(blocks):
        samples = scene.block(index * size, size)
        began = time.thread_time_ns()
        parts = bank.process(samples)
        filtered += time.thread_time_ns() - began
        began = time.thread_time_ns()
        for receiver, part in zip(receivers, parts):
            receiver.process(part)
        decoded += time.thread_time_ns() - began
    period = blocks * size / RECEIVER_RATE_HZ
    return (filtered + decoded) / 1e9 / period * 100, filtered / 1e9 / period * 100


def measure_vdl2(options: argparse.Namespace, progress: Callable[[str], None]) -> Vdl2Measure:
    result = Vdl2Measure()
    for number in range(options.runs):
        seed = options.seed + number
        progress(f"Run {number + 1} of {options.runs}")
        progress("  processor time")
        percent, filter_percent = time_vdl2(options.seconds, seed)
        result.percent.append(percent)
        result.filter_percent.append(filter_percent)
        result.loads.append(load())
        progress("  messages at each C/N")
        scene = vdl2_modulator.alone(vdl2_link.CHANNEL_RATE_HZ, options.messages, seed)
        result.sent.update(each.level_db for each in scene.transmissions)
        vdl2_found(result, scene, decode_vdl2(scene))
    result.noise_s = options.noise_s
    progress(f"Noise alone, {options.noise_s:g} s")
    quiet = vdl2_modulator.quiet(vdl2_link.CHANNEL_RATE_HZ, options.noise_s, options.seed + options.runs)
    frames = decode_vdl2(quiet, progress)
    result.noise_frames = len(frames)
    vdl2_found(result, quiet, frames)
    return result


def vdl2_verdicts(result: Vdl2Measure) -> list[str]:
    cost = statistics.median(result.percent)
    level = VDL2_RULE_DB
    found = 100 * result.found[level] / result.sent[level] if result.sent[level] else 0.0
    return [
        f"1. Processor time, the filters included, median of the runs: {len(VDL2_CENTRES_HZ)} channels {cost:.1f}% of"
        f" one core (rule {VDL2_LIMIT_PCT:g}%): {'passes' if cost < VDL2_LIMIT_PCT else 'fails'}.",
        f"2. At {level:g} dB in 25 kHz: {found:.1f}% of the messages (rule {VDL2_FOUND_PCT:g}%):"
        f" {'passes' if found >= VDL2_FOUND_PCT else 'fails'}.",
        f"3. Messages returned, not sent, over every C/N and {result.noise_s:g} s of noise alone:"
        f" {len(result.invented)}, {result.noise_frames} of them over the noise alone (rule 0):"
        f" {'fails' if result.invented else 'passes'}.",
    ]


def vdl2_report(result: Vdl2Measure, options: argparse.Namespace, started: datetime, first_load: str) -> list[str]:
    modulator = vdl2_modulator
    lines = [
        "# VDL Mode 2's decoding: processor time and messages found (VDL Mode 2's spike)",
        "",
        f"- Measured on {started:%Y-%m-%d %H:%M} UTC, {options.runs} runs; seeds {options.seed} to"
        f" {options.seed + options.runs - 1}; then {result.noise_s:g} s of noise alone.",
        f"- Processor: {processor()}, {os.cpu_count()} logical processors; load average {first_load} at start,"
        f" {', '.join(result.loads)} after each run's processor time.",
        f"- Python {platform.python_version()}, NumPy {np.__version__}.",
        f"- Each run, {options.messages} ACARS messages at each C/N, a burst each, their texts of none to"
        f" {modulator.TEXT_MAX} characters, each carrier within {modulator.OFFSET_HZ:g} Hz and each clock within"
        f" {modulator.CLOCK_PPM:g} ppm, over white noise, the C/N the burst's in 25 kHz; and"
        f" {len(VDL2_CENTRES_HZ)} busy channels at 20 dB from {megas(RECEIVER_RATE_HZ)} MS/s, {options.seconds:g} s.",
        "",
        "## Verdicts",
        "",
        *vdl2_verdicts(result),
        "",
        "## Messages found",
        "",
        "| C/N (dB) | Sent | Found |",
        "| --- | --- | --- |",
    ]
    lines += [f"| {level:g} | {result.sent[level]} | {share(result.found[level], result.sent[level])} |"
              for level in modulator.LEVELS_DB]
    lines += ["", "## Processor time", "", "Percent of one core, each run:",
              f"- With the filters: {', '.join(f'{percent:.1f}' for percent in result.percent)}.",
              f"- The filters alone: {', '.join(f'{percent:.1f}' for percent in result.filter_percent)}."]
    if result.invented:
        lines += ["", "## Returned, not sent", ""] + [f"- {each}" for each in result.invented[:20]]
    return lines


def main_vdl2(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """VDL Mode 2's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_vdl2(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(vdl2_report(result, options, started, first_load)) + "\n", options, out, err)


def positive(kind: type) -> Callable[[str], object]:
    def parse(text: str) -> object:
        value = kind(text)
        if not value > 0:
            raise argparse.ArgumentTypeError(f"must be positive, not {text}")
        return value
    return parse


def rate_list(text: str) -> tuple[float, ...]:
    """Rates in MS/s, comma-separated, from 2 to 20."""
    try:
        rates = tuple(sorted({float(part) * 1e6 for part in text.split(",") if part.strip()}))
    except ValueError:
        raise argparse.ArgumentTypeError(f"not rates in MS/s: {text}") from None
    if not rates or not all(2_000_000.0 <= rate <= 20_000_000.0 for rate in rates):
        raise argparse.ArgumentTypeError(f"rates from 2 to 20 MS/s, not {text}")
    return rates


# Each plugin's own options and their defaults; another plugin's are refused.
OWN = {
    "adsb": {"runs": 5, "seconds": 10.0, "warmup_s": 1.0, "rates": RATES_HZ, "frames_per_s": FRAMES_PER_S},
    "aprs": {"runs": 5, "seconds": 10.0, "packets": PACKETS, "noise_s": NOISE_S},
    "sstv": {"runs": SSTV_RUNS, "noise_s": NOISE_S, "images": IMAGES, "image_s": IMAGE_S},
    "ism": {"runs": ISM_RUNS, "seconds": 10.0, "noise_s": NOISE_S, "frames": ISM_FRAMES, "pairs": ISM_PAIRS,
            "protocols": ISM_DEFAULT},
    "ais": {"runs": AIS_RUNS, "seconds": AIS_SECONDS, "noise_s": NOISE_S, "messages": AIS_MESSAGES},
    "pagers": {"runs": PAGERS_RUNS, "seconds": PAGERS_SECONDS, "noise_s": NOISE_S, "pages": PAGERS_PAGES},
    "flex": {"runs": FLEX_RUNS, "seconds": FLEX_SECONDS, "noise_s": NOISE_S, "messages": FLEX_MESSAGES},
    "meteor": {"runs": METEOR_RUNS, "seconds": METEOR_SECONDS, "noise_s": NOISE_S},
    "ft8": {"runs": FT8_RUNS, "seconds": 10.0, "noise_s": NOISE_S, "slots": FT8_SLOTS},
    "ft4": {"runs": FT4_RUNS, "noise_s": NOISE_S, "slots": FT8_SLOTS},
    "lora": {"runs": LORA_RUNS, "seconds": LORA_SECONDS, "noise_s": NOISE_S, "frames": LORA_FRAMES},
    "navtex": {"runs": NAVTEX_RUNS, "seconds": NAVTEX_SECONDS, "noise_s": NOISE_S, "messages": NAVTEX_MESSAGES},
    "fax": {"runs": FAX_RUNS, "seconds": FAX_SECONDS, "noise_s": NOISE_S, "charts": FAX_CHARTS},
    "acars": {"runs": ACARS_RUNS, "seconds": ACARS_SECONDS, "noise_s": NOISE_S, "messages": ACARS_MESSAGES},
    "vdl2": {"runs": VDL2_RUNS, "seconds": VDL2_SECONDS, "noise_s": NOISE_S, "messages": VDL2_MESSAGES},
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Measure a plugin's decoding on synthetic signals. ADS-B's decoding core, on a busy sky:"
                    " the processor time it takes, back to back and paced as a receiver delivers its blocks,"
                    " the frames it finds at each level over the noise, and any frame it returns that was not"
                    " sent. APRS's, on fictitious stations' packets: the processor time, back to back, the"
                    " packets found at each C/N on its channel and from the VFO's audio, any packet returned"
                    " that was not sent, over the noise alone too, and what the squelch loses. SSTV's, on"
                    " test pictures: the processor time, the images found at each level as SSB's audio and"
                    " through NFM, any image started over the noise alone, and the slant and colours of"
                    " images sent with their clock and tuning off. The ISM sensors', on fictitious sensors' frames"
                    " of the codings that the protocols chosen read: the processor time on a busy channel, the"
                    " frames found at each C/N, alone and two at once, and any frame returned that was not sent,"
                    " over the noise alone too. AIS's,"
                    " on fictitious vessels' messages on both channels: the processor time of each demodulation"
                    " on a busy pair of channels, the messages found at each C/N, and any message returned that"
                    " was not sent, over the noise alone too. The pagers', on fictitious POCSAG pages at three"
                    " rates in both polarities: the processor time on a busy channel, the pages found at each"
                    " C/N with no bit, one and two corrected a codeword, and any page returned that was not sent,"
                    " over the noise alone too. FLEX's, on fictitious messages in its four modes: the processor"
                    " time with POCSAG's receiver on a busy channel, the messages found at each C/N with no bit, one"
                    " and two corrected a codeword, and any message returned that was not sent, over the noise"
                    " alone too. Meteor-M's, on a test picture's passes in its two modes: the processor time"
                    " of recording the channel and of decoding a pass, the image's lines found at each C/N, and"
                    " anything returned over the noise alone. FT8 and WSPR's, on fictitious stations' messages,"
                    " the clock off: the processor time of a busy slot and of a band's channel, the messages"
                    " found at each SNR, and any message returned that was not sent, over the noise alone too."
                    " FT4's likewise, the processor time of a busy slot alone. LoRa's, on fictitious stations'"
                    " frames at spreading factors 7 to 12: the processor time of one channel and of six, the"
                    " frames found at each SNR, and any frame returned that was not sent, over the noise alone"
                    " too. NAVTEX's, on fictitious stations' messages: the processor time of four channels, the"
                    " characters read at each SNR, and any message returned that was not sent, over the noise"
                    " alone too. The weather fax's, on made-up charts: the processor time of one being received,"
                    " the charts framed at each SNR, the image's points and slant, the charts joined late, and any"
                    " chart returned that was not sent, over the noise and a carrier alone too. ACARS's, on"
                    " fictitious aircraft's blocks: the processor time of five busy channels, the blocks found at"
                    " each C/N with no bit, one and two corrected, and any block returned that was not sent, over"
                    " the noise alone too. VDL Mode 2's, on fictitious aircraft's messages: the processor time of six"
                    " busy channels, the messages found at each C/N, and any message returned that was not sent, over"
                    " the noise alone too. No receiver, no network.")
    parser.add_argument("--plugin", choices=tuple(OWN), default="adsb",
                        help="the plugin whose decoding is measured (default adsb)")
    parser.add_argument("--runs", type=positive(int),
                        help=f"runs, each with fresh state (default 5, SSTV {SSTV_RUNS}, ISM {ISM_RUNS},"
                             f" AIS {AIS_RUNS}, pagers {PAGERS_RUNS}, FLEX {FLEX_RUNS}, Meteor-M {METEOR_RUNS},"
                             f" FT8 {FT8_RUNS}, FT4 {FT4_RUNS}, LoRa {LORA_RUNS},"
                             f" NAVTEX {NAVTEX_RUNS}, fax {FAX_RUNS}, ACARS {ACARS_RUNS},"
                             f" VDL Mode 2 {VDL2_RUNS})")
    parser.add_argument("--seconds", type=positive(float),
                        help="ADS-B, APRS, ISM, AIS, pagers and FLEX: seconds of signal timed at each rate in each"
                             f" run and each measure (default 10, AIS {AIS_SECONDS:g}, pagers {PAGERS_SECONDS:g},"
                             f" FLEX {FLEX_SECONDS:g}); Meteor-M: seconds of frames of each pass, at each C/N in"
                             f" each mode (default {METEOR_SECONDS:g}); FT8: seconds of a band's channel timed in"
                             f" each run (default 10); LoRa: seconds of busy channels timed in each run"
                             f" (default {LORA_SECONDS:g}); NAVTEX: seconds of four busy channels timed in each run"
                             f" (default {NAVTEX_SECONDS:g}); fax: seconds of a chart timed in each run"
                             f" (default {FAX_SECONDS:g}); ACARS: seconds of five busy channels timed in each run"
                             f" (default {ACARS_SECONDS:g}); VDL Mode 2: seconds of six busy ones"
                             f" (default {VDL2_SECONDS:g})")
    parser.add_argument("--warmup-s", type=positive(float),
                        help="ADS-B: seconds of signal decoded first in each run, not timed (default 1)")
    parser.add_argument("--rates", type=rate_list,
                        help="ADS-B: sample rates in MS/s, comma-separated (default 2,2.4,3.2)")
    parser.add_argument("--frames-per-s", type=positive(float),
                        help="ADS-B: frames a second in the scene, on average (default 1000)")
    parser.add_argument("--packets", type=positive(int),
                        help=f"APRS: packets in each run, near the channel's centre and again off it"
                             f" (default {PACKETS})")
    parser.add_argument("--noise-s", type=positive(float),
                        help=f"every plugin but ADS-B: seconds of noise alone decoded after the runs, on each of ISM's"
                             f" channels and in each of Meteor-M's and FT8's modes; fax: and as long of a carrier alone"
                             f" (default {NOISE_S:g})")
    parser.add_argument("--images", type=positive(int),
                        help=f"SSTV: images of each family with their VIS at each level, each way and each run"
                             f" (default {IMAGES})")
    parser.add_argument("--image-s", type=positive(float),
                        help=f"SSTV: seconds of lines of each of those images (default {IMAGE_S:g})")
    parser.add_argument("--frames", type=positive(int),
                        help=f"ISM: frames of each coding at each C/N in each run (default {ISM_FRAMES});"
                             f" LoRa: at each spreading factor and SNR in each run (default {LORA_FRAMES})")
    parser.add_argument("--pairs", type=positive(int),
                        help=f"ISM: pairs of sensors sending at once on each channel in each run (default {ISM_PAIRS})")
    parser.add_argument("--protocols", choices=ISM_PROTOCOL_CHOICES,
                        help=f"ISM: the protocols ticked, and the codings sent for them: those ticked by default, as"
                             f" the plugin ships, the spike's, or all (default {ISM_DEFAULT})")
    parser.add_argument("--messages", type=positive(int),
                        help=f"AIS: messages at each C/N on each channel in each run (default {AIS_MESSAGES});"
                             f" FLEX: at each C/N in each mode (default {FLEX_MESSAGES}); NAVTEX: at each SNR in each"
                             f" run (default {NAVTEX_MESSAGES}); ACARS: blocks at each C/N in each run"
                             f" (default {ACARS_MESSAGES}); VDL Mode 2: messages at each C/N in each run"
                             f" (default {VDL2_MESSAGES})")
    parser.add_argument("--pages", type=positive(int),
                        help=f"pagers: pages at each C/N at each rate in each run (default {PAGERS_PAGES})")
    parser.add_argument("--charts", type=positive(int),
                        help=f"fax: short charts at each SNR, and charts joined late, in each run"
                             f" (default {FAX_CHARTS})")
    parser.add_argument("--slots", type=positive(int),
                        help=f"FT8: FT8's slots at each SNR in each run, WSPR's two minutes a fifth as many;"
                             f" FT4: its slots at each SNR in each run (default {FT8_SLOTS})")
    parser.add_argument("--seed", type=int, default=1, help="the first run's seed (default 1)")
    parser.add_argument("--output", type=Path, help="also write the tables to this file")
    return parser


def parse_options(argv: Sequence[str] | None) -> argparse.Namespace:
    """The options, each plugin's own defaults filled in; another plugin's
    refused."""
    parser = build_parser()
    options = parser.parse_args(argv)
    own = OWN[options.plugin]
    for name in sorted({name for options_of in OWN.values() for name in options_of} - set(own)):
        if getattr(options, name) is not None:
            parser.error(f"--{name.replace('_', '-')} does not measure {options.plugin}")
    for name, default in own.items():
        if getattr(options, name) is None:
            setattr(options, name, default)
    return options


def main(argv: Sequence[str] | None = None, out: TextIO = sys.stdout, err: TextIO = sys.stderr,
         clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> int:
    """Run the measures; ``clock`` and ``sleep`` pace ADS-B's paced one."""
    options = parse_options(argv)
    keep_freed_memory()     # as Radiolack's processes do
    started = datetime.now(timezone.utc)
    first_load = load()
    if options.plugin == "aprs":
        return main_aprs(options, out, err, started, first_load)
    if options.plugin == "sstv":
        return main_sstv(options, out, err, started, first_load)
    if options.plugin == "ism":
        return main_ism(options, out, err, started, first_load)
    if options.plugin == "ais":
        return main_ais(options, out, err, started, first_load)
    if options.plugin == "pagers":
        return main_pagers(options, out, err, started, first_load)
    if options.plugin == "flex":
        return main_flex(options, out, err, started, first_load)
    if options.plugin == "meteor":
        return main_meteor(options, out, err, started, first_load)
    if options.plugin == "ft8":
        return main_ft8(options, out, err, started, first_load)
    if options.plugin == "ft4":
        return main_ft4(options, out, err, started, first_load)
    if options.plugin == "lora":
        return main_lora(options, out, err, started, first_load)
    if options.plugin == "navtex":
        return main_navtex(options, out, err, started, first_load)
    if options.plugin == "fax":
        return main_fax(options, out, err, started, first_load)
    if options.plugin == "acars":
        return main_acars(options, out, err, started, first_load)
    if options.plugin == "vdl2":
        return main_vdl2(options, out, err, started, first_load)
    runs: list[Run] = []
    paced_runs: list[PacedRun] = []
    tallies = {rate: Tally() for rate in options.rates}
    activity: dict[float, list[Activity]] = {rate: [] for rate in options.rates}

    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        for number in range(options.runs):
            seed = options.seed + number
            progress(f"Run {number + 1} of {options.runs}, back to back")
            runs.append(measure(options.rates, options.seconds, options.warmup_s, options.frames_per_s, seed,
                                tallies, activity, progress))
            progress(f"Run {number + 1} of {options.runs}, paced")
            paced_runs.append(measure_paced(options.rates, options.seconds, options.warmup_s, options.frames_per_s,
                                            seed, clock, sleep, progress=progress))
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    text = "\n".join(report(runs, paced_runs, tallies, activity, options, started, first_load)) + "\n"
    return write_tables(text, options, out, err)


def main_aprs(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """APRS's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_aprs(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(aprs_report(result, options, started, first_load)) + "\n", options, out, err)


def main_sstv(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """SSTV's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_sstv(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(sstv_report(result, options, started, first_load)) + "\n", options, out, err)


def main_ism(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """ISM's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_ism(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(ism_report(result, options, started, first_load)) + "\n", options, out, err)


def main_ais(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """AIS's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_ais(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(ais_report(result, options, started, first_load)) + "\n", options, out, err)


def main_pagers(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """The pagers' measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_pagers(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(pagers_report(result, options, started, first_load)) + "\n", options, out, err)


def main_flex(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """FLEX's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_flex(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(flex_report(result, options, started, first_load)) + "\n", options, out, err)


def main_meteor(options: argparse.Namespace, out: TextIO, err: TextIO, started: datetime, first_load: str) -> int:
    """Meteor-M's measure, its tables printed and written."""
    def progress(line: str) -> None:
        print(line, file=err, flush=True)

    try:
        result = measure_meteor(options, progress)
    except KeyboardInterrupt:
        print("Interrupted: no table.", file=err)
        return EXIT_INTERRUPTED
    return write_tables("\n".join(meteor_report(result, options, started, first_load)) + "\n", options, out, err)


def write_tables(text: str, options: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Print the tables, and write them to ``--output`` if given."""
    out.write(text)
    if options.output is not None:
        try:
            options.output.write_text(text, encoding="utf-8")
        except OSError as error:
            print(f"Cannot write {options.output}: {error}", file=err)
            return EXIT_FAILED
    return EXIT_DONE


if __name__ == "__main__":
    sys.exit(main())
