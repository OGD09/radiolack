"""Stand-in for the rtl_tcp program, run by tests in place of the real one.

It takes rtl_tcp's -a, -p, -n and -d options and serves FakeRtlTcp on the
port given. The device decides what it does:

- "none", "busy", "denied" and "crash": writes on stderr what rtl_tcp and
  librtlsdr write for a missing, busy or forbidden receiver, or something
  unknown, and exits.
- "mute": never listens, until stopped.
- "stubborn": serves, but ignores SIGTERM, logging "<pid> ignoring" each time.
- "carrier": serves CARRIER_HZ through a crystal CARRIER_CRYSTAL_PPB off,
  its R820T's PLL computed as rtl-sdr up to 2.0.1 does, until SIGTERM.
- "references": serves a carrier on every standard-frequency station of
  the band plan (bandplan.py's ``references``) through a crystal
  REFERENCES_CRYSTAL_PPB off, its tuner exact, until SIGTERM: what the
  automatic calibration measures.
- "crackle": serves noise with an impulse of CRACKLE_SAMPLES samples every
  CRACKLE_PERIOD, which a noise blanker removes, until SIGTERM.
- "numbered": serves samples that hold their numbers (tests/fakes.py's
  ``numbered``), paced on the clock, until SIGTERM: what is missing
  between two of them shows.
- "adsb": serves noise and, at 1090 MHz, the Mode S frames that FLIGHTS,
  fictitious aircraft, send (tests/mode_s_modulator.py), from its first
  sample, until SIGTERM.
- "aprs": serves noise and, at APRS_HZ, the packets of fictitious APRS
  stations (tests/afsk_modulator.py's ``stations``), one every
  APRS_INTERVAL_S, round and round, until SIGTERM.
- "sstv": serves noise and, at SSTV_HZ, a test picture with a fictitious
  call sign and its FSK ID, in FM, round and round, each after a few
  seconds of silence (tests/sstv_modulator.py's ``Pictures``), in the mode that the
  FAKE_RTL_TCP_SSTV_MODE environment variable names, Robot 36 by default,
  until SIGTERM.
- "ism": serves noise and, at ISM_HZ, fictitious weather probes
  (tests/ism_modulator.py's ``Probes``), one transmission a second,
  round and round, until SIGTERM.
- "ism-tracker": likewise, a fictitious tracker that a described
  protocol reads, giving its position at sea (ism_modulator.TRACKER),
  one frame every 2 s, as one sent again within pulses.SAME_FRAME_S
  counts once, until SIGTERM.
- "ais": serves noise and, on AIS 1 and AIS 2 either side of AIS_HZ,
  the messages of fictitious stations far out at sea, a ship, a yacht,
  a base station, an aid to navigation and a SAR aircraft
  (tests/ais_modulator.py's ``Fleet``), one every
  ais_modulator.FLEET_INTERVAL_S, round and round, until SIGTERM.
- "pagers": serves noise and, at PAGERS_HZ, the pages of fictitious
  pagers at 512, 1200 and 2400 bauds (tests/pocsag_modulator.py's
  ``Pagers``), then FLEX's messages to fictitious capcodes in its four
  modes (tests/flex_modulator.py's ``Pagers``), taking turns
  (tests/fakes.py's ``Turns``), one transmission after another, round and
  round, until SIGTERM.
- "satellite": serves noise and, at satellite_sky.DOWNLINK_HZ, the NFM
  downlink of a fictitious satellite (tests/satellite_sky.py), off by its
  Doppler, its pass highest over satellite_sky.POSITION at the time that
  the FAKE_RTL_TCP_SATELLITE_S environment variable gives, in POSIX
  seconds, or SATELLITE_LEAD_S after it starts, until SIGTERM; it needs
  the sgp4 module.
- "meteor": serves noise and, at METEOR_HZ, a fictitious Meteor-M pass's
  LRPT without its Doppler, a test picture sent round and round
  (tests/lrpt_modulator.py's ``Broadcast``), until SIGTERM; the passes
  of tests/satellite_sky.py's weather satellite tell when it is up.
- "ft8": serves noise and, at 6 m's FT8, FT4 and WSPR dial frequencies,
  ft8_modulator.BAND_FT8_DIAL_HZ, BAND_FT4_DIAL_HZ and BAND_WSPR_DIAL_HZ,
  fictitious FT8 and FT4 stations in every slot of UTC and WSPR beacons
  every even minute
  (tests/ft8_modulator.py's ``Band``), its samples paced on the clock,
  until SIGTERM.
- "lora-mesh": serves noise and, at lora_modulator.MESH_HZ, Meshtastic's
  packets of three fictitious nodes, two on the published default channel,
  one of them through the internet, and one on another
  (tests/lora_modulator.py's ``mesh``);
- "lora-wan": serves noise and, at lora_modulator.WAN_HZ, LoRaWAN's
  frames of two fictitious devices and of their network
  (tests/lora_modulator.py's ``wan``);
- "lora-wan-join": the same for a fictitious device that joins its
  network, again and again (``wan_joined``);
- "lora": serves noise and, at LORA_HZ, LoRa APRS's packets of
  fictitious stations far out at sea, and a frame of an unknown format
  lora_modulator.BAND_RAW_SHIFT_HZ above them (tests/lora_modulator.py's
  ``Band``), one after another, round and round, until SIGTERM.
- "navtex": serves noise and, on 518 and 490 kHz, the messages of
  fictitious coast stations (tests/navtex_modulator.py's ``Broadcasts``),
  round and round, until SIGTERM.
- "fax": serves noise and, at FAX_HZ, two short weather charts of a
  weather that never was (tests/fax_modulator.py's ``Charts``), one after
  another, round and round, until SIGTERM.
- "acars": serves noise and, around 131.725 MHz, three channels of
  fictitious aircraft's messages (tests/acars_modulator.py's
  ``Traffic``), round and round, until SIGTERM.
- "acars-vdl2": likewise, three channels of VDL Mode 2 around
  136.925 MHz (tests/vdl2_modulator.py's ``Traffic``).
- any other value: serves until SIGTERM.

Like rtl_tcp, it opens the receiver for a moment before it listens. Each run
appends "<pid> started <arguments>" to the file that the FAKE_RTL_TCP_LOG
environment variable names, "<pid> command <command> <value>" for each
command it receives, then "<pid> stopping" on SIGTERM.
"""

import argparse
import asyncio
import functools
import os
import signal
import sys
import time

from radiolack import r82xx
from tests import (acars_modulator, afsk_modulator, ais_modulator, fax_modulator, flex_modulator, ft8_modulator,
                   ism_modulator, lora_modulator, lrpt_modulator, navtex_modulator, pocsag_modulator, satellite_sky,
                   sstv_modulator, vdl2_modulator)
from tests.fakes import FakeRtlTcp, Turns, reference_carriers
from tests.mode_s_modulator import Flight, Traffic

OPEN_S = 0.2    # rtl_tcp opens the receiver before it listens
CARRIER_HZ = 145_010_000            # the "carrier" device's carrier, on the air
CARRIER_CRYSTAL_PPB = 3_210         # and its crystal's error
REFERENCES_CRYSTAL_PPB = -4_270     # the "references" device's crystal's error
CRACKLE_PERIOD = 2_000              # the "crackle" device's impulses: one every this many samples,
CRACKLE_SAMPLES = 2                 # each this long
ADSB_HZ = 1_090_000_000
FLIGHTS = (Flight(0x3C6DD5, "TEST101", 50.2, -30.4, 34_000, 320, -180, 0, level_db=20.0, category=(4, 5)),
           Flight(0x4B1A2C, "TEST202", 49.6, -29.2, 12_500, -150, 260, 1280, level_db=16.0))
APRS_HZ = 144_800_000
APRS_INTERVAL_S = 0.8
SSTV_HZ = 145_800_000
ISM_HZ = 433_920_000
AIS_HZ = 162_000_000                # between AIS 1 and AIS 2
PAGERS_HZ = 439_987_500             # the amateur paging frequency
METEOR_HZ = 137_900_000
LORA_HZ = 433_775_000
FAX_HZ = 7_880_000                  # the signal's middle, one of web/fax-stations.json's
SATELLITE_LEAD_S = 120.0            # the "satellite" device's pass: highest this long after it starts, by default


def aprs_beacons() -> afsk_modulator.Beacons:
    """The "aprs" device's stations, sent round and round."""
    return afsk_modulator.Beacons([afsk_modulator.frame(destination, source, information, path)
                                   for source, destination, information, path in afsk_modulator.stations()],
                                  APRS_INTERVAL_S)


def satellite_highest_s() -> float:
    """When the "satellite" device's pass is highest."""
    given = os.environ.get("FAKE_RTL_TCP_SATELLITE_S")
    return float(given) if given else time.time() + SATELLITE_LEAD_S


FOUND = ("Found 1 device(s):\n  0:  Realtek, RTL2838UHIDIR, SN: 00000001\n\n"
         "Using device 0: Generic RTL2832U OEM\n")
FAILURES = {
    "none": ("No supported devices found.\n", 1),
    "busy": (FOUND + "usb_claim_interface error -6\nFailed to open rtlsdr device #0.\n", 1),
    "denied": (FOUND + "usb_open error -3\nPlease fix the device permissions, e.g. by "
               "installing the udev rules file rtl-sdr.rules\nFailed to open rtlsdr device #0.\n", 1),
    "crash": ("Something unexpected happened\n", 3),
}


def log(event: str) -> None:
    path = os.environ.get("FAKE_RTL_TCP_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as file:
            file.write(f"{os.getpid()} {event}\n")


def stop(_signum, _frame) -> None:
    log("stopping")
    os._exit(0)


def ignore(_signum, _frame) -> None:
    log("ignoring")


async def serve(port: int, device: str) -> None:
    scene = {}
    if device == "carrier":
        scene = {"carriers": {CARRIER_HZ: 0.3}, "crystal_ppb": CARRIER_CRYSTAL_PPB,
                 "tuner_pll": functools.partial(r82xx.tuned_hz, "truncating")}
    elif device == "references":
        scene = {"carriers": reference_carriers(), "crystal_ppb": REFERENCES_CRYSTAL_PPB}
    elif device == "crackle":
        scene = {"carriers": {}, "impulses": (CRACKLE_PERIOD, CRACKLE_SAMPLES)}
    elif device == "numbered":
        scene = {"numbered": True, "paced": True}
    elif device == "adsb":
        scene = {"carriers": {}, "sky": (ADSB_HZ, Traffic(FLIGHTS))}
    elif device == "aprs":
        scene = {"carriers": {}, "sky": (APRS_HZ, aprs_beacons())}
    elif device == "sstv":
        scene = {"carriers": {}, "sky": (SSTV_HZ, sstv_modulator.Pictures(
            os.environ.get("FAKE_RTL_TCP_SSTV_MODE") or "Robot 36"))}
    elif device == "ism-tracker":
        scene = {"carriers": {}, "sky": (ISM_HZ, ism_modulator.Probes(made=[ism_modulator.tracker()],
                                                                       interval_s=2.0))}
    elif device == "ism":
        scene = {"carriers": {}, "sky": (ISM_HZ, ism_modulator.Probes())}
    elif device == "ais":
        scene = {"carriers": {}, "sky": (AIS_HZ, ais_modulator.Fleet())}
    elif device == "pagers":
        scene = {"carriers": {}, "sky": (PAGERS_HZ, Turns(pocsag_modulator.Pagers(), flex_modulator.Pagers()))}
    elif device == "satellite":
        scene = {"carriers": {}, "sky": (satellite_sky.DOWNLINK_HZ, satellite_sky.Downlink(
            satellite_sky.overhead(satellite_highest_s())))}
    elif device == "meteor":
        scene = {"carriers": {}, "sky": (METEOR_HZ, lrpt_modulator.Broadcast())}
    elif device == "ft8":
        scene = {"carriers": {}, "sky": (ft8_modulator.BAND_FT8_DIAL_HZ, ft8_modulator.Band()), "paced": True}
    elif device == "lora-mesh":
        scene = {"carriers": {}, "sky": (lora_modulator.MESH_HZ, lora_modulator.Band(sent=lora_modulator.mesh()))}
    elif device == "lora-wan":
        scene = {"carriers": {}, "sky": (lora_modulator.WAN_HZ, lora_modulator.Band(sent=lora_modulator.wan()))}
    elif device == "lora-wan-join":
        scene = {"carriers": {}, "sky": (lora_modulator.WAN_HZ, lora_modulator.Band(sent=lora_modulator.wan_joined()))}
    elif device == "lora":
        scene = {"carriers": {}, "sky": (LORA_HZ, lora_modulator.Band())}
    elif device == "navtex":
        scene = {"carriers": {}, "sky": (navtex_modulator.NAVTEX_HZ, navtex_modulator.Broadcasts())}
    elif device == "fax":
        scene = {"carriers": {}, "sky": (FAX_HZ, fax_modulator.Charts())}
    elif device == "acars":
        scene = {"carriers": {}, "sky": (acars_modulator.ACARS_HZ, acars_modulator.Traffic())}
    elif device == "acars-vdl2":
        scene = {"carriers": {}, "sky": (vdl2_modulator.VDL2_HZ, vdl2_modulator.Traffic())}
    async with FakeRtlTcp(port=port, chunk_bytes=8000, **scene) as fake:
        fake.on_command = lambda command, value: log(f"command {command} {value}")
        await asyncio.Event().wait()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("-a", required=True)
    parser.add_argument("-p", type=int, required=True)
    parser.add_argument("-n", type=int)
    parser.add_argument("-d", default="0")
    args = parser.parse_args()
    log("started " + " ".join(sys.argv[1:]))
    if args.d in FAILURES:
        text, code = FAILURES[args.d]
        sys.stderr.write(text)
        sys.exit(code)
    signal.signal(signal.SIGTERM, ignore if args.d == "stubborn" else stop)
    sys.stderr.write(FOUND + "Found Rafael Micro R820T tuner\nTuned to 100000000 Hz.\n")
    sys.stderr.flush()
    time.sleep(OPEN_S)
    if args.d == "mute":
        while True:
            time.sleep(60)
    asyncio.run(serve(args.p, args.d))


if __name__ == "__main__":
    main()
