"""Browser tests: the interface in headless Chromium, Firefox and WebKit,
driven by Playwright against a server on an ephemeral port, with the
simulated band or the fake rtl_tcp program: no receiver. Remote access
listens on 127.0.0.1 only, on another ephemeral port. Recordings go to
temporary folders.

They launch browsers, so they run only when the RADIOLACK_BROWSER_TESTS
environment variable is 1, as in CI, and then need Playwright and its
browsers (README.md, Tests). Each interface opens in its own browser
context, like a separate device, and any error in its page fails the test.
RADIOLACK_BROWSERS, such as "firefox" or "chromium,webkit", keeps them to
some of the browsers, as CI runs one job per browser.
"""

from __future__ import annotations

import base64
import contextlib
import dataclasses
import http.server
import itertools
import json
import math
import os
import re
import shutil
import struct
import sys
import tempfile
import threading
import time
import unittest
import zlib
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

import numpy as np

import radiolack
from radiolack import PROJECT_URL, __version__, drmlib, pngfile, r82xx
from radiolack.radio import Radio
from radiolack.elements import Kept
from radiolack.plugins import core, lrpt_demod, meteor, pagers, swath
from radiolack.plugins.core import Output
from radiolack.satellites import checked_satellite
from radiolack.schedule import Auto, Scheduler, plan
from radiolack.sky import Sky, Tracker
from radiolack.recordings import ChannelRecording, IQRecording, recording_name, wav_header
from radiolack.remote import REMOTE_FILE, RemoteAccess
from radiolack.report import ISSUES_URL
from radiolack.rtltcp import RtlSdrSource, RtlTcpSource
from radiolack.server import LocalServer
from radiolack.soapy import SoapySource
from radiolack.soapysearch import LISTED_DRIVERS
from radiolack.sources import Sources
from radiolack.store import (BOOKMARKS_FILE, ELEMENTS_FILE, OBSERVATIONS_FILE, SATELLITES_FILE, SCANS_FILE,
                             SETTINGS_FILE, Store, shown_path)
from radiolack.synthetic import Emitter, Schedule, SyntheticBand
from radiolack.updates import UpdateResult
from tests import ft8_modulator, ism_modulator, lora_modulator, lrpt_modulator, satellite_sky
from tests.fake_rtl_tcp import FLIGHTS
from tests.fakes import (FAKE_RTL_TCP, LOOPBACK, FakeRtlTcpRuns, FakeUpdates, free_port, plug_usb_device,
                         stand_in_soapysdr)
from tests.test_sstv import png_pixels
from tests.test_tiles import write_mbtiles

ENABLED = os.environ.get("RADIOLACK_BROWSER_TESTS") == "1"
try:
    import sgp4  # noqa: F401  (the satellites' plugin needs it: pip's satellites extra)
    HAVE_SGP4 = True
except ImportError:
    HAVE_SGP4 = False
DRIVEN = ("chromium", "firefox", "webkit")      # the browsers that the tests drive


def chosen_browsers(names: str) -> tuple[str, ...]:
    """The browsers that ``names`` lists, separated by commas, each once and
    in its order; all those the tests drive when it lists none. A name that
    the tests do not drive fails, rather than leave a browser untested."""
    chosen = tuple(dict.fromkeys(name.strip() for name in names.split(",") if name.strip()))
    unknown = [name for name in chosen if name not in DRIVEN]
    if unknown:
        raise ValueError(f"RADIOLACK_BROWSERS lists browsers that the tests do not drive: {', '.join(unknown)}")
    return chosen or DRIVEN


def pass_lead_s() -> float:
    """How long a pass of ``satellite_sky``'s orbit rises before its highest
    point, from the engine's own plan."""
    satellite = checked_satellite(satellite_sky.satellite_entry())
    highest_s = time.time() + 3600
    planned, _ = plan([Auto(satellite.number, "rtl_sdr:probe")], Sky(
        [satellite], {satellite.number: satellite_sky.overhead(highest_s)}, satellite_sky.POSITION),
        highest_s - 1800, Tracker())
    return highest_s - planned[0].rise_s


BROWSERS = chosen_browsers(os.environ.get("RADIOLACK_BROWSERS", ""))
TIMEOUT_MS = 10_000     # enough for the first frames on a slow runner
MENU_BUTTON = "#menu-button"
# The classes that show a dot on the menu's icon: red while a recording runs,
# green while the memory scan or the range scan does.
RECORDING = re.compile(r"(^|\s)recording(\s|$)")
SCANNING = re.compile(r"(^|\s)scanning(\s|$)")
# The menus, in the order of the keys 1 to 9, with their titles (index.html).
MENUS = {"radio": "Radio", "bookmarks": "Bookmarks", "scan": "Scan", "record": "Record", "decode": "Decode",
         "receiver": "Receivers", "display": "Display", "settings": "Settings", "about": "About"}
# The controls that did nothing, which the menu left out on 2026-11-15 (docs/design/scoping.md); the
# notch and the noise blanker came back, working, with the listening tools (later-milestones.md,
# section 2), and the SoapySDR entry with SoapySDR sources (section 1).
REMOVED_CONTROLS = ("#dm-ctcss", "#dm-agc", "#dm-nr",
                    '#src-device option[value="file"]', "#src-bias", "#ds-fft", "#ds-win", "#ds-rate", "#band-group",
                    "#st-wake", "#brand", "#toolbar", "#panel", "#mem-list")
S_ZERO, S_TOP = -104, -10   # the S-meter's scale, in dB, from its bar's left end to its right end (main.js)
SQUELCH_RANGE = (-130, -20)  # the squelch threshold's range, in dB (#dm-sql)
MID_SCALE = re.compile(r"^-5[6-8]$")    # the threshold that a press halfway along the S-meter sets: -57 dB, to a pixel
PREFERENCES_SAVE_MS = 1000  # how often an interface gives the engine its changed preferences (main.js)
HISTORY_CONFIRM_MS = 5000   # how long a first press of a Clear in the History waits for the second (main.js)
RECORDINGS_CONFIRM_MS = 5000  # how long a first press of a recording's Delete waits for the second (main.js)
# The fake sky sends each aircraft's call sign every 5 s of its own time, which runs slower than the wall
# clock on a busy runner: 21 frames, about 4 s of the sky's time, in 10 s on one of webkit's.
CALLSIGN_WAIT_MS = 30_000
# How long an SSTV test picture takes to start, or to end, at most: Robot B&W 8's 8 s and the gap before it.
SSTV_WAIT_MS = 40_000
AUDIO_FRAME = 2         # the first byte of an audio frame (docs/design/protocol.md)
FINE_FRAME = 3          # and of a fine frame, whose centre, in Hz, is the float64 at its byte 8
# Display's line on the spectrum shown, on the simulated band (2.4 MS/s in
# 8192 bins) and in its VFO's channel (48 kHz in 8192 bins).
WIDE_RESOLUTION = "Wide spectrum: 293 Hz per bin."
FINE_RESOLUTION = "Fine spectrum of the VFO's channel: 5.9 Hz per bin."
DOT = "\N{MIDDLE DOT}"  # the status line's separator
BOOKMARK_NAME = '#bm-list input[data-field="name"]'     # the name's field of the bookmark being edited
# A new bookmark on a channel or a known frequency takes its name.
RV48_NAME = f"2 m FM {DOT} RV48"                    # 145.6 MHz, where the simulated band starts
V40_NAME = f"2 m FM {DOT} V40"                      # 145.5 MHz
SSB_CENTRE_NAME = f"2 m amateur {DOT} SSB centre"   # 144.3 MHz
BOOKMARK_FREQUENCY = '#bm-list input[data-field="freq"]'     # and its frequency's
BOOKMARK_FREQUENCY_NOTE = "Not a frequency: type it in MHz, or with Hz, kHz, MHz or GHz, from 1 Hz to 100 GHz."
# The Radio menu's tuning steps, in their order (index.html).
STEPS = ["Automatic", "1 Hz", "10 Hz", "50 Hz", "100 Hz", "500 Hz", "1 kHz", "5 kHz", "6.25 kHz", "8.33 kHz",
         "9 kHz", "10 kHz", "12.5 kHz", "25 kHz", "50 kHz", "100 kHz"]
MAP_SETTINGS = re.compile("^Map settings$")      # the map's button, apart from "… in Map settings first"
# A record of what a page receives, for a test that failed now and then: each press, click and key, its target
# and the element focused, the plugins' card shown or hidden and the chips drawn again; the listeners and observers
# only note, cancelling and stopping nothing, and ``recorded`` adds the notes to the failure alone.
RECORD_SCRIPT = """() => {
  const notes = [];
  window.radiolackRecord = notes;
  const named = (node) => {
    if (!(node instanceof Element)) return String(node && node.nodeName);
    const label = (node.getAttribute('aria-label') || node.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 40);
    return `${node.tagName.toLowerCase()}${node.id ? '#' + node.id : ''}`
      + `${node.classList.length ? '.' + [...node.classList].join('.') : ''} "${label}"`;
  };
  const note = (text) => notes.push(`${performance.now().toFixed(0)} ms ${text}`);
  for (const type of ['pointerdown', 'click', 'keydown', 'keyup']) {
    document.addEventListener(type, (event) => note(`${type}${event.key ? ' ' + event.key : ''} on `
      + `${named(event.target)}, focus on ${named(document.activeElement)}`), true);
  }
  const card = document.getElementById('plugin-card');
  new MutationObserver(() => note(`card ${card.hidden ? 'hidden' : 'shown'} (${card.dataset.kind || ''})`))
    .observe(card, { attributes: true, attributeFilter: ['hidden'] });
  const chips = document.getElementById('plugin-chips');
  new MutationObserver(() => note(`chips drawn: ${chips.textContent}`)).observe(chips, { childList: true });
}"""
PHONE = {"viewport": {"width": 390, "height": 844}, "has_touch": True}     # a phone in portrait, with touch input
PHONE_ON_ITS_SIDE = {"viewport": {"width": 844, "height": 390}, "has_touch": True}    # the same, in landscape
NARROW = {"viewport": {"width": 500, "height": 800}}       # a narrow window, with a mouse: the menu in one column
NARROWEST = {"viewport": {"width": 390, "height": 800}}    # narrower: the frequency follows the menu's icon
# An init script that keeps the audio held, as Safari does until a gesture:
# the audio context reads suspended, whatever the browser does. Headless
# browsers start it earlier, Firefox and WebKit at times without any gesture.
HELD_AUDIO = "Object.defineProperty(AudioContext.prototype, 'state', { get: () => 'suspended', configurable: true });"
FRAME_RATE = re.compile(rf" {DOT} \d+ fps$")     # the frames an interface receives per second, in its status line
# A remote device's: about 15. A page that loads late may take a backlog in
# a burst, so the test waits until the rate settles below 21.
REMOTE_FRAME_RATE = re.compile(rf" {DOT} (?:1?\d|20) fps$")
# WebKit 27.2 (Playwright 1.64) refuses its own stylesheet for every <select>
# under the interface's style-src 'self': a WebKit bug without visible effect,
# which WebKitGTK 2.50 does not have. WebKit words a refused inline style the
# same way, but Chromium and Firefox report those in their own words.
# Where the band plan ends, in MHz: the view goes that far whatever the receiver.
PLAN_END_MHZ = max(band["to"] for band in json.loads(
    (Path(radiolack.__file__).parent / "web" / "bandplan-europe.json").read_text(encoding="utf-8"))["bands"]) / 1e6
WEBKIT_SELECT_REFUSAL = "Refused to apply a stylesheet because its hash, its nonce, or 'unsafe-inline'"
# Chromium and WebKit report a refused request in the console, such as the
# answer to a wrong access code.
WRONG_CODE_REFUSAL = "Failed to load resource: the server responded with a status of 403 (Forbidden)"
# A map tile asked for with the key of the background in use until another
# took its place, which the page learns a moment later: Radiolack answers it
# 404, and the map asks for the new background's tiles. Chromium and WebKit
# report that answer in the console.
STALE_TILE = "Failed to load resource: the server responded with a status of 404 (Not Found)"
# Without a GPU, as on a CI runner, Firefox refuses WebGL2 on Mesa's software
# renderer: this preference lifts that refusal. Firefox then also needs a
# display, which xvfb-run gives where there is none.
FIREFOX_PREFS = {"webgl.force-enabled": True}
# Chromium draws WebGL2 through the system's EGL: on the GPU where there is
# one, otherwise with Mesa's software renderer, llvmpipe, which drew two
# interfaces three times as many frames a second as Chromium's own,
# SwiftShader (2026-11-16), and Playwright waits for frames before its
# actions. Chromium refuses WebGL2 on llvmpipe unless it ignores its GPU
# blocklist, and its EGL did not start with the display variables of a
# desktop session, which a browser without a window does not need. Without
# EGL, Chromium falls back to SwiftShader.
CHROMIUM_ARGS = ["--use-angle=gl-egl", "--ignore-gpu-blocklist"]
DISPLAY_VARIABLES = ("DISPLAY", "WAYLAND_DISPLAY", "EGL_PLATFORM")
# A page's WebGL2 renderer as the page reads it, which the log gives for each
# browser, as the tests' durations depend on it. In WebKit, a page reads
# Apple GPU whatever draws.
WEBGL_RENDERER = """() => {
  const gl = document.createElement('canvas').getContext('webgl2');
  if (!gl) return 'nothing: no WebGL2';
  const info = gl.getExtension('WEBGL_debug_renderer_info');
  return gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER);
}"""
# Draws lines in a waterfall view of its own, 8 bins wide and 2 lines high,
# whose colour table gives each level code as its red: the red of each pixel,
# newest line first, after each move of the span; then the second history's
# line, that of the fine spectrum, whose window keeps out the bins beyond its
# cover, and the first history's lines again, which it left as they were.
WATERFALL_PROBE = """async () => {
  const { WaterfallView } = await import(new URL('waterfall-gl.js', document.baseURI).href);
  const canvas = document.createElement('canvas');
  const view = new WaterfallView(canvas, 4, () => {});
  view.resize(8, 2);
  view.setBins(8);
  const colours = new Uint8Array(256 * 4);
  for (let code = 0; code < 256; code += 1) colours.set([code, code, code, 255], code * 4);
  view.setColours(colours);
  const gl = canvas.getContext('webgl2'), pixels = new Uint8Array(8 * 2 * 4);
  const drawn = (scene = {}) => {
    view.draw({ head: 1, lines: 2, firstBin: 0, binsPerPixel: 1, ...scene });
    gl.readPixels(0, 0, 8, 2, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    return [1, 0].map((y) => Array.from({ length: 8 }, (_, x) => pixels[(y * 8 + x) * 4]));
  };
  view.uploadRow(0, Uint8Array.of(10, 20, 30, 40, 50, 60, 70, 80));
  view.setOffsets(Float32Array.of(-3, 0, 0, 0));      // the span moved 3 bins up
  view.uploadRow(1, Uint8Array.of(1, 2, 3, 4, 5, 6, 7, 8));
  const up = drawn();
  view.setOffsets(Float32Array.of(-1, 2, 0, 0));      // then 2 bins down
  const down = drawn();
  view.setOffsets(Float32Array.of(-2.5, 0, 0, 0));    // and by half a bin
  const half = drawn();
  view.setBins(8, 1);
  view.uploadRow(0, Uint8Array.of(11, 21, 31, 41, 51, 61, 71, 81), 1);
  const fine = drawn({ head: 0, lines: 1, layer: 1, window: [2, 6] });
  return [up, down, half, fine, drawn()];
}"""
# A span too narrow to see, as the spectrum and the waterfall draw it on
# canvases 8 px wide: a marker 2 px wide around its middle, the spectrum's
# over its decor, the waterfall's over black; and what view.js gives for
# the view's limits, the bands in view and the axis's decimals.
SPAN_MARKER_PROBE = """async () => {
  const base = document.baseURI;
  const { SpectrumView, MAX_MARKERS } = await import(new URL('spectrum-gl.js', base).href);
  const { WaterfallView } = await import(new URL('waterfall-gl.js', base).href);
  const view = await import(new URL('view.js', base).href);
  const marker = view.spanMarker(3.8, 4.2, 1);
  const row = (canvas) => {
    const gl = canvas.getContext('webgl2'), pixels = new Uint8Array(8 * 4);
    gl.readPixels(0, 0, 8, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    return Array.from({ length: 8 }, (_, x) => pixels[x * 4]);
  };
  const specCanvas = document.createElement('canvas');
  const spectrum = new SpectrumView(specCanvas, () => {});
  spectrum.resize(8, 4);
  const scene = {
    columns: new Float32Array(16).fill(4), plotHeight: 4, fill: false, traceWidth: 1, peakWidth: 0, grid: null,
    markers: new Float32Array(MAX_MARKERS * 6), markerCount: 0, span: [100, 101], reach: [-1e9, 1e9],
    scale: 1, fade: 0, glow: new Uint8Array(32), glowVersion: 1,
  };
  spectrum.draw({ ...scene, marker: null });
  const plain = row(specCanvas);
  spectrum.draw({ ...scene, marker });
  const marked = row(specCanvas);
  const wfCanvas = document.createElement('canvas');
  const waterfall = new WaterfallView(wfCanvas, 4, () => {});
  waterfall.resize(8, 2);
  waterfall.setBins(8);
  waterfall.draw({ head: 0, lines: 0, firstBin: 0, binsPerPixel: 1, marker });
  const bands = [{ from: 10, to: 20 }, { from: 20, to: 30 }, { from: 40, to: 50 }];
  return {
    marker, wide: view.spanMarker(3, 6, 1), doubled: view.spanMarker(3, 4, 2),
    spectrum: [plain, marked], waterfall: row(wfCanvas),
    extents: [view.viewExtent(6.425e9, [-0.7e6, 1767.2e6], [-0.7e6, 1.7e6]), view.viewExtent(0, [143.8e6, 146.2e6], [143.8e6, 146.2e6]),
      view.viewExtent(6.425e9, [23.6e6, 4295.3e6], [143.8e6, 146.2e6])],
    fitted: [view.fitWithin(-5, 4, [0, 100], 2), view.fitWithin(50, 500, [0, 100], 2), view.fitWithin(99, 1, [0, 100], 2)],
    inView: [[0, 5], [15, 25], [30, 40], [25, 45], [55, 60], [0, 100]].map(([a, b]) => view.bandsInView(bands, a, b)),
    decimals: [500e6, 100e6, 1e6, 0.5e6, 0.25e6, 25e3, 1, 0.1].map(view.axisDecimals),
    note: view.beyondReachNote(5760e6, [-0.7e6, 1767.2e6]),
  };
}"""
# The lengths antenna.js gives at a few frequencies (the wavelength, a
# half-wave and a quarter-wave element), and how it writes lengths at the
# edges of its units and lengths that are not positive numbers.
ANTENNA_PROBE = """async () => {
  const { antennaLengths, formatLength } = await import(new URL('antenna.js', document.baseURI).href);
  const at = (hz) => { const l = antennaLengths(hz); return [l.wavelength, l.half, l.quarter].map(formatLength); };
  return {
    lengths: [9e3, 7.1e6, 100e6, 433.5e6, 6.425e9].map(at),
    edges: [0, -1, NaN, Infinity, 0.99996, 999.96, 0.0004].map(formatLength),
  };
}"""
# How frequency.js writes frequencies, and what it reads in typed ones: a
# frequency in Hz, or null for a text that is not one.
FREQUENCY_PROBE = """async () => {
  const { formatFrequency, parseFrequency } = await import(new URL('frequency.js', document.baseURI).href);
  return {
    written: [145.5e6, 145612500, 145612550, 7074001, 1, 100e9, 145600000.4, 25000 / 3, NaN].map(formatFrequency),
    read: ['145.5', '145,6125', ' 145.61255 MHz ', '145612550', '7074 k', '7.074kHz', '1 GHz', '10489.5M', '12 hz',
      '.5', '99999', '100000', '0', '0.4 Hz', '100.1 GHz', '', 'abc', '145.5 x', '1e6', '-1', '10.489,5 M'].map(parseFrequency),
  };
}"""
# A stream of stream.js's own beside the interface's, which asks for the
# fine spectrum before it opens, then again after it reconnects: the fine
# frames it decodes, the VFO, and what the hello listed.
FINE_STREAM_PROBE = """async () => {
  const { EngineStream, FINE_COVER } = await import(new URL('stream.js', document.baseURI).href);
  const frames = [];
  let vfo = null, opened = 0;
  const noop = () => {};
  const handlers = { onFrame: noop, onAudio: noop, onSource: noop, onDemod: (demod) => { vfo = demod.frequencyHz; },
    onBookmarks: noop, onScanner: noop, onPeaks: noop, onObservations: noop, onPreferences: noop, onRecording: noop,
    onRecordings: noop, onStorage: noop, onUpdate: noop, onRemote: noop, onReport: noop, onCarrier: noop,
    onDriverCheck: noop, onError: noop, onState: (state) => { if (state === 'open') opened += 1; },
    onFine: (frame) => frames.push(frame) };
  const until = (done) => new Promise((resolve, reject) => {
    const started = performance.now();
    const poll = () => {
      if (done()) resolve();
      else if (performance.now() - started > 8000) reject(new Error(`waited for fine frames: ${frames.length}`));
      else setTimeout(poll, 20);
    };
    poll();
  });
  const stream = new EngineStream(handlers);
  stream.setFine(true);
  stream.start();
  await until(() => frames.length >= 2 && vfo !== null);
  stream.stop();
  const before = frames.length;
  stream.start();
  await until(() => opened === 2 && frames.length >= before + 2);
  const spectra = stream.spectra;
  stream.stop();
  return { spectra, cover: FINE_COVER, vfo, frames: frames.map((frame) => ({ centre: frame.centreHz,
    width: frame.widthHz, bins: frame.codes.length, step: frame.dbStep, top: Math.max(...frame.codes) })) };
}"""
# stream.js against stand-in sockets: an older engine's hello, without
# `spectra`, then a newer one's; fine frames and frames of a kind that no
# engine sends yet; and the decoding of malformed fine frames.
FINE_STAND_IN_PROBE = """async () => {
  const module = new URL('stream.js', document.baseURI).href;
  const { EngineStream, decodeFine, decodeFrame, decodeAudio } = await import(module);
  const frame = (kind, width = 48000, bins = 16) => {
    const buffer = new ArrayBuffer(40 + bins), view = new DataView(buffer);
    view.setUint8(0, kind);
    view.setUint8(1, 1);
    view.setUint32(4, 9, true);
    view.setFloat64(8, 7100000.5, true);
    view.setFloat64(16, width, true);
    view.setFloat32(24, -160, true);
    view.setFloat32(28, 0.625, true);
    return buffer;
  };
  const sockets = [];
  class StandIn extends EventTarget {
    static OPEN = 1;
    constructor() { super(); this.readyState = 1; this.sent = []; sockets.push(this); }
    send(text) { this.sent.push(JSON.parse(text)); }
    close() { this.readyState = 3; }
    receive(data) { this.dispatchEvent(new MessageEvent('message', { data })); }
  }
  const fine = [];
  const noop = () => {};
  const handlers = { onFrame: noop, onAudio: noop, onSource: noop, onDemod: noop, onBookmarks: noop, onScanner: noop,
    onPeaks: noop, onObservations: noop, onPreferences: noop, onRecording: noop, onRecordings: noop, onStorage: noop,
    onUpdate: noop, onRemote: noop, onReport: noop, onCarrier: noop, onDriverCheck: noop, onError: noop,
    onState: noop, onFine: (decoded) => fine.push(decoded.centreHz) };
  const real = window.WebSocket;
  window.WebSocket = StandIn;
  const engines = {};
  try {
    for (const [name, spectra] of [['older', undefined], ['newer', ['fine']]]) {
      fine.length = 0;
      const stream = new EngineStream(handlers, 'ws://stand-in');
      stream.start();
      const socket = sockets.at(-1);
      socket.receive(JSON.stringify({ type: 'hello', protocol: 9, ...(spectra ? { spectra } : {}) }));
      stream.setFine(true);
      for (const kind of [3, 9, 255]) socket.receive(frame(kind));
      const received = fine.length;
      stream.setFine(false);
      socket.receive(frame(3));
      engines[name] = { sent: socket.sent, received, after: fine.length - received, spectra: stream.spectra };
      stream.stop();
    }
  } finally {
    window.WebSocket = real;
  }
  const decoded = decodeFine(frame(3));
  return { engines, decoded: [decoded.sequence, decoded.centreHz, decoded.widthHz, decoded.dbMin, decoded.dbStep,
                              decoded.codes.length],
    refused: [decodeFine(frame(9)), decodeFine(frame(3, 0)), decodeFine(frame(3, NaN)), decodeFine(frame(3, 48000, 0)),
              decodeFrame(frame(3)), decodeAudio(frame(3))] };
}"""
# The mode that the band plan's mode gives (bandplan.js), from the VFO's:
# SAM counts as AM.
PLAN_MODE_PROBE = """async () => {
  const { planMode } = await import(new URL('bandplan.js', document.baseURI).href);
  return [['AM', 'SAM'], ['AM', 'NFM'], ['NFM', 'SAM'], ['USB', 'SAM'], [null, 'SAM'], [null, 'AM'], ['AM', 'AM']]
    .map(([planned, current]) => planMode(planned, current));
}"""
# The interface's modes, in the order of its Mode buttons and of the M key.
MODE_ORDER = ["NFM", "AM", "SAM", "USB", "LSB", "CW", "WFM", "DRM"]


class TwoServices:
    """A stand-in for DRM's decoder (drm/mode.py, DrmMode): a station that
    plays two audio services, the one chosen, silent."""

    NAMES = ("First", "Second")

    def __init__(self):
        self.chosen = None

    def describe(self):
        service = self.chosen if self.chosen is not None else 0
        return {"state": "synchronised", "why": None, "snr_db": 21, "frames_lost": 0, "incomplete": False,
                "label": self.NAMES[service], "text": None, "coding": "AAC", "sbr": False, "audio_mode": "mono",
                "playing": True, "passband_hz": [-5000.0, 5000.0],
                "services": [{"id": n, "label": name} for n, name in enumerate(self.NAMES)], "service": service}

    def process(self, channel):
        return np.zeros(len(channel) * 2 // 3, np.float32)

    def choose(self, service):
        self.chosen = service

    def restart(self):
        self.chosen = None

    def close(self):
        pass
class WithJournaline(TwoServices):
    """A stand-in for DRM's decoder whose station also sends made-up
    Journaline pages, which the engine's own Journaline keeps."""

    def __init__(self):
        super().__init__()
        from radiolack.drm.journaline import Journaline
        from radiolack.drm.packets import DataGroup
        from tests import drm_modulator as modulator
        self.pages = Journaline()
        for data in (modulator.jml_object(0, "menu", "Main", items=[(1, "News"), (9, "Later")]),
                     modulator.jml_object(1, "text", "Headline", body="Made up for the tests.")):
            self.pages.take(DataGroup(kind=0, continuity=0, repetition=0, extension=False, crc=True, segment=None,
                                      transport_id=None, user_access=False, data=data), 0.0)

    def describe(self):
        return {**super().describe(), "services": [{"id": 0, "label": "First"}],
                "applications": [{"service": 0, "name": "Journaline", "label": "First"}],
                "journaline": [{"service": 0, "label": "First", "entry": 0, "objects": len(self.pages),
                                "revision": self.pages.revision}]}

    def page(self, service, object_id):
        return self.pages.page(object_id, 0.0) if service == 0 else None


class WithSlideshow(WithJournaline):
    """A stand-in for DRM's decoder whose station sends made-up Journaline
    pages and a made-up slide (tests/drm_modulator.py)."""

    def __init__(self):
        super().__init__()
        from tests import drm_modulator as modulator
        self.image = modulator.png_image(64, 48)

    def describe(self):
        state = super().describe()
        return {**state, "applications": state["applications"] + [{"service": 0, "name": "Slideshow",
                                                                     "label": "First"}],
                "slideshow": [{"service": 0, "label": "First", "id": 1, "kind": "png", "refused": False}]}

    def slide(self, service):
        return {"id": 1, "kind": "png", "data": self.image} if service == 0 else None


ON = re.compile(r"(^|\s)on(\s|$)")   # SAM's lock, beside the mode, while it holds the carrier
# The fill and the stroke of each path of a logo, its text's colour where
# a browser gives the keyword currentcolor.
LOGO_PAINT = """(logo) => [...logo.querySelectorAll('path')].map((path) => {
  const style = getComputedStyle(path), paint = (value) => (/^currentcolor$/i.test(value) ? style.color : value);
  return [paint(style.fill), paint(style.stroke)];
})"""
# Loads each icon that the page links: the PNG's size, or whether the SVG,
# whose size each browser gives in its own way, loaded.
ICONS_PROBE = """async () => {
  const links = document.querySelectorAll('link[rel="icon"], link[rel="apple-touch-icon"]');
  return Object.fromEntries(await Promise.all([...links].map((link) => new Promise((resolve) => {
    const image = new Image(), name = link.getAttribute('href');
    image.onload = () => resolve([name, name.endsWith('.png') ? [image.naturalWidth, image.naturalHeight] : 'loaded']);
    image.onerror = () => resolve([name, 'broken']);
    image.src = link.href;
  }))));
}"""
# DejaVu Sans in place of the fonts that the stack names, as Debian and Ubuntu
# show the interface without them, named: Chromium's sans-serif is Arial's,
# which fontconfig gives Liberation Sans where it is installed. Then a frame,
# for the readout's backdrop and what follows the readout's size.
FALLBACK_FONT = """() => new Promise((resolve) => {
  document.documentElement.style.setProperty('--font', '"DejaVu Sans", sans-serif');
  requestAnimationFrame(() => requestAnimationFrame(resolve));
})"""
# What is wider than the window, and which of the menu's parts that show are
# wider than their place in it: none should be.
MENU_OVERFLOW = """() => {
  const wide = [document.documentElement, document.body].filter((el) => el.scrollWidth > innerWidth).map((el) => el.tagName);
  for (const el of document.querySelectorAll('#menu nav, #menu .menu-head, #menu .menu-scroll, #menu .menu-dock')) {
    if (el.offsetParent !== null && el.scrollWidth > el.clientWidth + 1) wide.push(el.className || el.tagName);
  }
  return wide;
}"""

if ENABLED:     # without Playwright, the tests then fail instead of being skipped
    from playwright.sync_api import Browser, Error as PlaywrightError, Locator, Page, Route, expect, sync_playwright


def launch_options(name: str, environment: Mapping[str, str]) -> dict:
    """Playwright's options to launch the browser ``name`` from
    ``environment``: Chromium draws WebGL2 through EGL, in that environment
    without its display variables; Firefox forces WebGL2 on, and like WebKit
    keeps the environment, display included."""
    if name == "chromium":
        return {"args": CHROMIUM_ARGS,
                "env": {key: value for key, value in environment.items() if key not in DISPLAY_VARIABLES}}
    if name == "firefox":
        return {"firefox_user_prefs": FIREFOX_PREFS}
    return {}


# Whether every part of the readout that shows lies within one of its
# backdrop's shapes (veil.js), as main.js places them.
VEIL_COVERS_READOUT = """() => {
  const shapes = [...document.querySelectorAll('#veil-dark > div')].map((s) => s.getBoundingClientRect());
  const parts = [...document.querySelectorAll('#freq, #meta button, #smeter .bar, #s-text')]
    .map((p) => p.getBoundingClientRect()).filter((r) => r.width > 0 && r.height > 0);
  return shapes.length > 0 && parts.every((p) => shapes.some((s) =>
    s.left <= p.left && p.right <= s.right && s.top <= p.top && p.bottom <= s.bottom));
}"""


def overlap(first: dict, second: dict) -> bool:
    """Whether two boxes, as Playwright gives them, cover a common area."""
    return (first["x"] < second["x"] + second["width"] and second["x"] < first["x"] + first["width"]
            and first["y"] < second["y"] + second["height"] and second["y"] < first["y"] + first["height"])


def mhz(frequency_hz: int) -> str:
    """A frequency as the interface writes it (frequency.js): in MHz, with 3
    to 6 decimals, the zeros at the end beyond the third dropped."""
    return re.sub(r"0{1,3}\Z", "", f"{frequency_hz // 1_000_000}.{frequency_hz % 1_000_000:06d}")


def in_use(centre_hz: int, rate_hz: int = 2_400_000) -> int:
    """Where the fake rtl_tcp's R820T sits for ``centre_hz``: on its grid,
    the driver's computation unknown and no correction (rtltcp.py)."""
    return r82xx.on_grid(centre_hz, r82xx.rate_if_hz(rate_hz), 24e6, 1766e6)


def kept_channel(frequency_hz: int, last_s: float) -> dict:
    """A channel of observations.json, first heard a day before ``last_s``,
    twice, both times at noon."""
    hours = [0] * 24
    hours[12] = 2
    return {"frequency_hz": frequency_hz, "first_s": last_s - 86_400, "last_s": last_s, "transmissions": 2,
            "active_s": 30.0, "margin_db": 20.0, "hours": hours}


class StandInTiles:
    """A tile server on 127.0.0.1, in a thread of its own, which answers
    every tile with the same small PNG image and notes the paths asked for."""

    def __init__(self):
        paths = self.paths = []
        row = b"\x00" + b"\x40\x60\x80" * 4
        image = zlib.compress(row * 4)

        def chunk(kind: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

        png = self.png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
                          + chunk(b"IDAT", image) + chunk(b"IEND", b""))

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                paths.append(self.path.split("?")[0])
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png)))
                self.send_header("Cache-Control", "max-age=3600")
                self.end_headers()
                self.wfile.write(png)

            def log_message(self, *_args):
                pass

        self._server = http.server.ThreadingHTTPServer((LOOPBACK, 0), Handler)
        self.template = f"http://{LOOPBACK}:{self._server.server_port}/{{z}}/{{x}}/{{y}}.png"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self):
        self._server.shutdown()
        self._server.server_close()


class ChosenBrowsersTest(unittest.TestCase):
    """RADIOLACK_BROWSERS, read without launching any browser."""

    def test_every_browser_unless_some_are_listed(self):
        for names in ("", " ", ",", " , "):
            self.assertEqual(chosen_browsers(names), ("chromium", "firefox", "webkit"), repr(names))

    def test_the_browsers_listed_each_once_in_their_order(self):
        self.assertEqual(chosen_browsers("firefox"), ("firefox",))
        self.assertEqual(chosen_browsers(" webkit, chromium ,webkit,"), ("webkit", "chromium"))

    def test_a_browser_that_the_tests_do_not_drive_fails(self):
        for names in ("safari", "firefox,Webkit", "chrome"):
            with self.subTest(names=names), self.assertRaisesRegex(ValueError, "do not drive"):
                chosen_browsers(names)


class LaunchOptionsTest(unittest.TestCase):
    """Each browser's launch options, read without launching any browser."""

    def test_chromium_draws_through_egl_without_the_display_variables(self):
        environment = {"DISPLAY": ":99", "WAYLAND_DISPLAY": "wayland-0", "EGL_PLATFORM": "wayland",
                       "HOME": "/home/user", "XDG_CONFIG_HOME": "/tmp/config"}
        options = launch_options("chromium", environment)
        self.assertEqual(options["args"], ["--use-angle=gl-egl", "--ignore-gpu-blocklist"])
        self.assertEqual(options["env"], {"HOME": "/home/user", "XDG_CONFIG_HOME": "/tmp/config"})
        self.assertEqual(environment["DISPLAY"], ":99")     # the tests' own environment stays as it is

    def test_firefox_and_webkit_keep_the_display(self):
        # Without a GPU, Firefox draws WebGL2 only on a display, such as xvfb-run's.
        self.assertEqual(launch_options("firefox", {"DISPLAY": ":99"}), {"firefox_user_prefs": {"webgl.force-enabled": True}})
        self.assertEqual(launch_options("webkit", {"DISPLAY": ":99"}), {})


@unittest.skipUnless(ENABLED, "browser tests run only with RADIOLACK_BROWSER_TESTS=1")
class BrowserTest(unittest.TestCase):
    """Each test runs in every browser in turn, or in those of
    RADIOLACK_BROWSERS."""

    @classmethod
    def setUpClass(cls) -> None:
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browsers = {}
        for name in BROWSERS:
            browser = getattr(playwright, name).launch(**launch_options(name, os.environ))   # headless
            cls.addClassCleanup(browser.close)
            cls.browsers[name] = browser
            renderer = cls.webgl_renderer(browser)
            print(f"{name} {browser.version}: WebGL2 renderer as a page reads it: {renderer}", file=sys.stderr, flush=True)
        expect.set_options(timeout=TIMEOUT_MS)

    @staticmethod
    def webgl_renderer(browser: Browser) -> str:
        """The WebGL2 renderer that a blank page in ``browser`` reads."""
        page = browser.new_page()
        try:
            return page.evaluate(WEBGL_RENDERER)
        except PlaywrightError as error:
            return f"unknown ({error.message})"
        finally:
            page.close()

    def serve(self, source: RtlTcpSource | None = None, store: Store | None = None,
              sources: Sources | None = None, updates: FakeUpdates | None = None,
              remote_addresses: Callable[[], list[str]] | None = None, host: str | None = None,
              recordings: Path | None = None) -> str:
        """The address of a server started for this test, which records
        into ``recordings``, if given."""
        server = LocalServer(source=source, store=store, sources=sources, updates=updates,
                             remote_addresses=remote_addresses, host=host, recordings=recordings)
        server.start()
        self.addCleanup(server.stop)
        return server.url

    @contextlib.contextmanager
    def interfaces(self, browser: str, url: str, count: int, **options) -> Iterator[list[Page]]:
        """``count`` interfaces at ``url``, each with the Receivers menu open:
        clicks, which let the audio start. ``self.audio[page]`` counts the
        audio frames each one receives, ``self.signals[page]`` the lists of
        signals found, ``self.fine[page]`` the centres of the fine frames,
        in Hz, ``self.sent[page]`` lists the messages each one sends, as
        text, and ``self.results[page]`` the plugins whose results each one
        receives, a plugin's id each time. ``options`` go to each browser context, such as a phone's
        viewport and touch input."""
        errors: list[str] = []
        self.audio: dict[Page, list[int]] = {}
        self.signals: dict[Page, list[int]] = {}
        self.fine: dict[Page, list[float]] = {}
        self.sent: dict[Page, list[str]] = {}
        self.results: dict[Page, list[str]] = {}
        with contextlib.ExitStack() as stack:
            pages = []
            for _ in range(count):
                context = self.browsers[browser].new_context(**options)
                stack.callback(context.close)
                page = self.watched_page(context, browser, errors)
                self.audio[page] = received = []
                self.signals[page] = lists = []
                self.fine[page] = fine = []
                self.sent[page] = sent = []
                self.results[page] = results = []

                def plugin_results(payload, results=results) -> None:
                    if isinstance(payload, str):
                        message = json.loads(payload)
                        if message.get("type") == "plugin_results":
                            results.append(message.get("id"))

                def watch(socket, received=received, lists=lists, fine=fine, sent=sent) -> None:
                    socket.on("framereceived", lambda payload: received.append(1) if isinstance(
                        payload, bytes) and payload[:1] == bytes([AUDIO_FRAME]) else None)
                    socket.on("framereceived", lambda payload: fine.append(struct.unpack_from("<d", payload, 8)[0])
                              if isinstance(payload, bytes) and payload[:1] == bytes([FINE_FRAME]) else None)
                    socket.on("framereceived", lambda payload: lists.append(1) if isinstance(
                        payload, str) and json.loads(payload).get("type") == "peaks" else None)
                    socket.on("framesent", lambda payload: sent.append(payload) if isinstance(payload, str) else None)
                    socket.on("framereceived", plugin_results)

                page.on("websocket", watch)
                page.goto(url)
                self.open_menu(page, "receiver")
                pages.append(page)
            yield pages
        self.assertEqual(errors, [], "errors in the interface")

    @staticmethod
    @contextlib.contextmanager
    def recorded(page: Page) -> Iterator[None]:
        """Record what ``page`` receives (``RECORD_SCRIPT``) while the
        block runs; a failure carries the record as a note, and a pass
        shows nothing."""
        page.evaluate(RECORD_SCRIPT)
        try:
            yield
        except Exception as error:      # an expectation unmet, or an action that timed out
            try:
                notes = page.evaluate("() => window.radiolackRecord")
            except Exception as unread:     # a page closed or crashed: the failure itself still shows
                notes = [f"the record could not be read: {unread}"]
            error.add_note("What the page received:\n" + "\n".join(notes))
            raise

    def assert_card_fits_a_short_window(self, page: Page, pick: Locator) -> None:
        """Check that the card which ``pick``, a row's button, opens lies
        whole within the window, as it is and 360 pixels high, its Close
        within reach; it is closed again, and the window's size kept."""
        size, card = page.viewport_size, page.locator("#plugin-card")
        for height in (size["height"], 360):
            page.set_viewport_size({"width": size["width"], "height": height})
            # By the keyboard: under a map, a list this short may show the row under its headings.
            pick.press("Enter")
            expect(card).to_be_visible()
            box = card.bounding_box()
            self.assertGreaterEqual(box["y"], 0)
            self.assertLessEqual(box["y"] + box["height"], height)
            card.get_by_role("button", name="Close", exact=True).click()
            expect(card).to_be_hidden()
        page.set_viewport_size(size)

    @staticmethod
    def open_menu(page: Page, name: str) -> None:
        """Show the menu ``name`` with the pointer: the icon opens the menu,
        and in one column its arrow goes back to the list of menus. The
        menu covers the views, the readout and the speaker until it closes:
        Escape closes it."""
        if page.locator("#menu").is_hidden():
            page.locator(MENU_BUTTON).click()
        back = page.get_by_role("button", name="Back to the menus", exact=True)
        if back.is_visible():
            back.click()
        page.locator(f'#menu nav button[data-menu="{name}"]').click()
        expect(page.locator(f'#menu section[data-menu="{name}"]')).to_be_visible()
        expect(page.locator("#menu-title")).to_have_text(MENUS[name])

    @staticmethod
    def choose_device(page: Page, *args, **kwargs) -> None:
        """Choose a device for the receiver shown, in the Receivers menu:
        "Change device\N{HORIZONTAL ELLIPSIS}" shows the list first."""
        if page.locator("#src-device-choice").is_hidden():
            page.locator("#src-change").click()
        page.locator("#src-device").select_option(*args, **kwargs)

    @contextlib.contextmanager
    def remote_device(self, browser: str, allowed: tuple[str, ...] = ()) -> Iterator[Page]:
        """A page in a browser context of its own, like a phone on the local
        network, which accepts remote access's certificate without having
        installed it. Console errors other than the ``allowed`` ones fail
        the test."""
        errors: list[str] = []
        context = self.browsers[browser].new_context(ignore_https_errors=True)
        try:
            yield self.watched_page(context, browser, errors)
        finally:
            context.close()
        unexpected = [error for error in errors if not error.startswith(tuple(allowed))]      # each, with its address
        self.assertEqual(unexpected, [], "errors in the remote device's pages")

    @staticmethod
    def watched_page(context, browser: str, errors: list[str]) -> Page:
        """A new page whose console errors, with the address they name, and
        uncaught exceptions go to ``errors``."""

        def console(message) -> None:
            if message.type != "error":
                return
            if browser == "webkit" and message.text.startswith(WEBKIT_SELECT_REFUSAL):
                return
            url = message.location.get("url", "")
            if message.text == STALE_TILE and urlsplit(url).path.startswith("/tiles/"):
                return
            errors.append(f"{message.text} ({url})" if url else message.text)

        page = context.new_page()
        page.set_default_timeout(TIMEOUT_MS)
        page.on("console", console)
        page.on("pageerror", lambda error: errors.append(str(error)))
        return page

    def test_shows_the_simulated_band_and_its_settings(self):
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                status = page.locator("#status")
                expect(status).to_contain_text(f"Synthetic source {DOT} 2.400 MS/s")
                expect(status).to_contain_text(FRAME_RATE)     # frames arrive
                expect(page.locator("#src-device")).to_have_value("synthetic")
                expect(page.locator("#src-note")).to_contain_text("2 m band simulated by the engine.")
                expect(page.locator("#src-address")).to_be_hidden()
                for receiver_setting in ("#src-center", "#src-rate", "#src-gain", "#src-agc", "#src-ppm"):
                    expect(page.locator(receiver_setting)).to_be_disabled()
                expect(page.locator("#src-dc")).to_be_checked()
                expect(page.locator("#src-dc")).to_be_enabled()

    def test_shows_a_soapysdr_device_with_its_rates_and_its_wait(self):
        soapy = self.enterContext(stand_in_soapysdr())
        device = soapy.add("test", serial="0001", hardware="test-tuner", formats=("CS8", "CF32"),
                           rates_hz=(1_024_000.0, 2_400_000.0, 6_000_000.0),
                           gains={"AMP": (0.0, 14.0, 14.0), "LNA": (0.0, 40.0, 8.0)})
        source = SoapySource("driver=test", silence_s=1.0, retry_s=(0.2, 0.2))
        url = self.serve(source=source)
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                device.present = True
                status = page.locator("#status")
                expect(status).to_contain_text(f"SoapySDR {DOT} 2.400 MS/s")
                expect(status).to_contain_text(FRAME_RATE)
                expect(page.locator("#src-device")).to_have_value("soapy")
                expect(page.locator("#src-note")).to_have_text("test-tuner through SoapySDR, driver test.")
                rate = page.locator("#src-rate")
                expect(rate).to_be_enabled()
                expect(rate.locator("option")).to_have_text(["1.024 MS/s", "2.400 MS/s", "6.000 MS/s"])
                rate.select_option("1024000")
                expect(status).to_contain_text(f"SoapySDR {DOT} 1.024 MS/s")
                # Several stages: the overall gain, and each stage's in the Advanced section.
                expect(page.locator("#src-gain")).to_be_enabled()
                expect(page.locator("#src-agc")).to_be_disabled()      # no automatic gain
                expect(page.locator("#src-agc")).not_to_be_checked()
                expect(page.locator("#src-advanced")).to_be_visible()
                expect(page.locator("#src-advanced-controls input[type=range]")).to_have_count(2)
                expect(page.locator("#src-antenna-field")).to_be_hidden()     # no socket to choose
                expect(page.locator("#src-power-row")).to_be_hidden()         # nor antenna power
                expect(page.locator("#src-ppm")).to_be_enabled()
                rate.select_option("2400000")
                device.present = False      # unplugged: a wait, which says why
                expect(page.locator("#src-note")).to_contain_text(
                    "Waiting: no test device found with its serial number. Radiolack tries again by itself.")
                expect(status).to_contain_text("Waiting for SoapySDR: ")

    def test_a_soapysdr_devices_own_controls_go_to_every_interface(self):
        soapy = self.enterContext(stand_in_soapysdr())
        soapy.rspdx_r2(refuses=("hdr_ctrl",))
        url = self.serve(source=SoapySource("driver=sdrplay"))
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#src-note")).to_contain_text("RSPdx-R2 through SoapySDR, driver sdrplay.")
                expect(first.locator("#src-agc")).to_be_enabled()      # its automatic gain
                # Its sockets, under its names.
                antenna = first.locator("#src-antenna")
                expect(antenna.locator("option")).to_have_text(["Antenna A", "Antenna B", "Antenna C"])
                for name in ("Antenna C", "Antenna B"):
                    antenna.select_option(name)
                    expect(second.locator("#src-antenna")).to_have_value(name)
                # Its stages, one slider each, and its settings with their descriptions.
                expect(first.locator("#src-advanced")).to_be_visible()
                for name in ("IFGR", "RFGR"):
                    expect(first.get_by_label(name)).to_be_enabled()
                for position, text in (("2", "2.0 dB"), ("6", "6.0 dB")):
                    first.get_by_label("RFGR").fill(position)
                    expect(second.get_by_label("RFGR")).to_have_value(position)
                    expect(second.locator("#src-advanced-controls output").nth(1)).to_have_text(text)
                notch = first.get_by_label("RfNotch Enable")
                expect(first.locator("#src-advanced-controls")).to_contain_text("RF Notch Filter Control")
                notch.uncheck()
                expect(second.get_by_label("RfNotch Enable")).not_to_be_checked()
                notch.check()
                expect(second.get_by_label("RfNotch Enable")).to_be_checked()
                setpoint = first.get_by_label("AGC Setpoint")
                setpoint.fill("-41")
                setpoint.press("Enter")
                expect(second.get_by_label("AGC Setpoint")).to_have_value("-41")
                # Refused: the box shows what the device holds, and the note why. A click, not
                # check(), which would find the box already back as the device holds it.
                first.get_by_label("HDR Enable").click()
                for page in (first, second):
                    expect(page.locator("#src-note")).to_contain_text(
                        "Change refused: the device refused HDR Enable: writeSetting(hdr_ctrl) refused.")
                    expect(page.get_by_label("HDR Enable")).not_to_be_checked()
                # Its antenna power, as an RTL-SDR's, without a voltage it does not know.
                power = first.locator("#src-power")
                expect(first.locator("#src-power-v")).to_have_text("off")
                power.click()
                expect(power).to_have_text("Confirm: power on the antenna socket")
                power.click()
                expect(second.locator("#src-power-v")).to_have_text("on")
                second.locator("#src-power").click()
                for page in (first, second):
                    expect(page.locator("#src-power-v")).to_have_text("off")

    def logo_box(self, page: Page, em_px: float) -> dict:
        """Check the logo in the page's heading, which it names Radiolack:
        the drawing's proportions, the name ``em_px`` pixels to the em, in
        the heading's colour. Return its box."""
        heading = page.get_by_role("heading", name="Radiolack", exact=True)
        expect(heading).to_be_visible()
        logo = heading.get_by_role("img", name="Radiolack", exact=True)
        _, _, width, height = (float(value) for value in logo.get_attribute("viewBox").split())
        box = logo.bounding_box()
        self.assertAlmostEqual(box["height"], height * em_px / 1000, delta=0.05)
        self.assertAlmostEqual(box["width"], box["height"] * width / height, delta=0.1)
        colour = heading.evaluate("(heading) => getComputedStyle(heading).color")
        self.assertEqual(logo.evaluate(LOGO_PAINT), [["none", colour], [colour, "none"]])   # the mark, the name
        return box

    def test_the_menu_leaves_the_frequency_clear_at_every_width_and_the_icons_load(self):
        # The interface names Radiolack in its title alone, so that nothing
        # pushes the frequency aside. Each menu, the menu's icon and the
        # speaker stay clear of the readout, and nothing is wider than the
        # window or than the menu, on a computer, in narrow windows, on a
        # phone and on a phone on its side. On a touch screen the icon lies
        # between the step buttons. The antenna icon's target, a finger's on
        # a touch screen, stays below the window's top edge. All of it holds
        # in the fonts that the stack names and in DejaVu Sans, wider, which
        # Debian and Ubuntu show without them.
        url = self.serve()
        readout = ("#freq", "#antenna", "#meta", "#smeter")
        for browser in BROWSERS:
            for options, fallback in itertools.product(({}, NARROW, NARROWEST, PHONE, PHONE_ON_ITS_SIDE), (False, True)):
                with (self.subTest(browser=browser, viewport=options.get("viewport"), fallback=fallback),
                      self.interfaces(browser, url, 1, **options) as [page]):
                    expect(page).to_have_title("Radiolack")
                    expect(page.get_by_role("heading", name="Radiolack")).to_have_count(0)
                    if fallback:
                        page.evaluate(FALLBACK_FONT)
                    width = page.viewport_size["width"]
                    for key, name in enumerate(MENUS, start=1):
                        page.keyboard.press(str(key))
                        expect(page.locator("#menu-title")).to_have_text(MENUS[name])
                        menu = page.locator("#menu").bounding_box()
                        self.assertTrue(menu["x"] >= 0 and menu["x"] + menu["width"] <= width, (name, menu))
                        for part in readout:
                            self.assertFalse(overlap(menu, page.locator(part).bounding_box()), (name, part))
                        self.assertEqual(page.evaluate(MENU_OVERFLOW), [], name)
                    page.keyboard.press("Escape")
                    expect(page.locator("#menu")).to_be_hidden()
                    self.assertEqual(page.evaluate(MENU_OVERFLOW), [])
                    antenna = page.locator("#antenna").bounding_box()
                    self.assertGreaterEqual(antenna["y"], -0.01, antenna)      # to within rounding
                    for control in (MENU_BUTTON, "#sound", "#hint"):
                        box = page.locator(control).bounding_box()      # None while hidden
                        for part in readout:
                            self.assertFalse(box is not None and overlap(box, page.locator(part).bounding_box()),
                                             (control, part))
                    icon = page.locator(MENU_BUTTON).bounding_box()
                    if options.get("has_touch"):
                        down, up = (page.locator(step).bounding_box() for step in ("#tune-down", "#tune-up"))
                        self.assertTrue(down["x"] + down["width"] <= icon["x"] and icon["x"] + icon["width"] <= up["x"])
                        self.assertGreaterEqual(min(icon["width"], icon["height"]), 44)
                    else:       # in the top left corner, at every width, and the speaker in the top right one
                        for got, wanted in zip((icon["x"], icon["y"], icon["width"], icon["height"]), (10, 8, 34, 32)):
                            self.assertAlmostEqual(got, wanted, delta=0.5)
                        speaker = page.locator("#sound").bounding_box()
                        corner = (10, 48) if width <= 420 else (width - 44, 8)      # under the icon when narrowest
                        if speaker is not None:
                            for got, wanted in zip((speaker["x"], speaker["y"], speaker["width"], speaker["height"]),
                                                   (*corner, 34, 32)):
                                self.assertAlmostEqual(got, wanted, delta=0.5)
                    if not options and not fallback:
                        self.assertEqual(page.evaluate(ICONS_PROBE),
                                         {"favicon.svg": "loaded", "apple-touch-icon.png": [180, 180]})

    def test_the_bookmarks_stand_on_the_scale_and_the_readout_on_its_backdrop(self):
        # The bookmarks' names stand along the bottom of the spectrum, each
        # line reaching down to the frequency scale, clear of the readout;
        # every line of the readout lies within its backdrop's shapes
        # (scoping.md, 2026-12-07), on a computer and on a phone, where the
        # plugins' suggestion takes a line of its own.
        for browser in BROWSERS:
            directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
            Store(directory).save(BOOKMARKS_FILE, {"bookmarks": [
                {"frequency_hz": 144_300_000, "name": "SSB calling", "mode": "USB", "scan": False},
                {"frequency_hz": 145_600_000, "name": "Repeater", "mode": "NFM", "scan": False}]})
            url = self.serve(store=Store(directory))    # the simulated band, from 143.8 to 146.2 MHz
            for options in ({}, PHONE):
                with (self.subTest(browser=browser, viewport=options.get("viewport")),
                      self.interfaces(browser, url, 1, **options) as [page]):
                    page.keyboard.press("Escape")       # the Receivers menu lies over the views
                    expect(page.locator("#menu")).to_be_hidden()
                    marks = page.locator("#marks .mark")
                    expect(marks).to_have_text(["SSB calling", "Repeater"])
                    spectrum = page.locator("#specwrap").bounding_box()
                    scale = spectrum["y"] + spectrum["height"] - 18      # the frequency scale's top (AXIS_H)
                    readout = [box for part in ("#freq", "#meta button", "#smeter .bar", "#s-text")
                               for box in self.boxes(page.locator(part)) if box is not None]
                    for mark in self.boxes(marks):
                        self.assertAlmostEqual(mark["y"] + mark["height"] + 7, scale, delta=1)    # its line, 7 px
                        self.assertFalse(any(overlap(mark, part) for part in readout), mark)
                    # The backdrop follows the readout a frame after it changes: waited for.
                    page.wait_for_function(VEIL_COVERS_READOUT)
                    self.assertFalse(page.locator("#readout-veil").evaluate("(veil) => veil.hidden"))

    @staticmethod
    def boxes(locator) -> list:
        """The bounding boxes of every element a locator finds, None for a hidden one."""
        return [locator.nth(index).bounding_box() for index in range(locator.count())]

    def test_a_newer_version_shows_until_closed_and_about_checks_again(self):
        updates = FakeUpdates(UpdateResult("available", latest="9.9.9"))
        url = self.serve(updates=updates)
        text = "Radiolack 9.9.9 is available: install it with the system's software updates."
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    expect(page.locator("#notice-text")).to_have_text(text)
                first.keyboard.press("Escape")      # the menu lies over the notice
                first.locator("#notice-close").click()
                expect(first.locator("#notice")).to_be_hidden()
                expect(second.locator("#notice")).to_be_visible()       # closed on its own page only
                for page in (first, second):
                    self.open_menu(page, "about")
                    expect(page.locator("#ab-update")).to_have_text(text)
                    expect(page.locator("#ab-update-start")).to_be_checked()
                first.locator("#ab-update-start").uncheck()
                expect(second.locator("#ab-update-start")).not_to_be_checked()
                second.locator("#ab-update-start").check()
                expect(first.locator("#ab-update-start")).to_be_checked()
                checks = updates.checks
                first.locator("#ab-update-check").click()
                deadline = time.monotonic() + TIMEOUT_MS / 1000
                while updates.checks == checks:
                    self.assertLess(time.monotonic(), deadline, "Check now did not check")
                    time.sleep(0.05)
                expect(first.locator("#ab-update")).to_have_text(text)
                expect(first.locator("#ab-update-check")).to_be_enabled()
                expect(first.locator("#notice")).to_be_hidden()         # the same version stays closed

    def test_about_reports_a_problem_to_read_then_share_or_copy(self):
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                self.open_menu(page, "about")
                page.locator("#ab-report").click()
                dialog = page.locator("#report-dialog")
                expect(dialog).to_be_visible()
                text = page.locator("#report-text")
                expect(text).to_have_value(re.compile(rf"^Radiolack {re.escape(__version__)}( \(Debian package\))?\n"))
                expect(text).to_have_value(re.compile(
                    r"\nInterface: \S.*; audio since load: ran dry \d+, \d+\.\d s dropped by the engine, "
                    r"\d+\.\d s skipped\nReceiver: synthetic, streaming, "))
                self.assertTrue(page.locator("#report-issue").get_attribute("href").startswith(f"{ISSUES_URL}?body="))
                page.locator("#report-copy").click()
                # Without the clipboard, which a headless browser may refuse, the report is selected.
                expect(page.locator("#report-msg")).to_have_text(
                    re.compile(r"^Report (copied|selected: copy it with Ctrl\+C)\.$"))
                page.keyboard.press("Escape")       # closes the dialog alone
                expect(dialog).to_be_hidden()
                expect(page.locator('#menu section[data-menu="about"]')).to_be_visible()

    def test_about_shows_the_version_the_links_and_the_legal_notice(self):
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                self.open_menu(page, "about")
                expect(page.locator("#ab-version")).to_have_text(f"Radiolack {__version__}")
                # Radiolack's pages on GitHub, which the desktop window opens in the web browser: never followed here.
                for link, href in (("#ab-idea", f"{PROJECT_URL}/issues/new"), ("#ab-project", PROJECT_URL)):
                    expect(page.locator(link)).to_have_attribute("href", href)
                    expect(page.locator(link)).to_have_attribute("target", "_blank")
                button, dialog = page.locator("#ab-legal"), page.locator("#legal-dialog")
                text = page.locator("#legal-text")
                button.click()
                expect(dialog).to_be_visible()
                expect(text).to_contain_text("Radiolack is free software, copyright 2026 OGD09.")
                expect(dialog.locator(f'a[href="{PROJECT_URL}/blob/main/LICENSE"]')).to_have_attribute("target", "_blank")
                # The notice scrolls under its title, whose close button stays in sight.
                self.assertGreater(text.evaluate("e => e.scrollHeight - e.clientHeight"), 0)
                text.evaluate("e => { e.scrollTop = e.scrollHeight; }")
                expect(text.get_by_text("If a court holds part of this notice unenforceable")).to_be_in_viewport()
                expect(dialog.locator(".close")).to_be_in_viewport()
                page.keyboard.press("Escape")       # closes the dialog alone, the focus back on its button
                expect(dialog).to_be_hidden()
                expect(page.locator('#menu section[data-menu="about"]')).to_be_visible()
                expect(button).to_be_focused()
                button.click()                      # again from its start
                expect(dialog).to_be_visible()
                self.assertEqual(text.evaluate("e => e.scrollTop"), 0)
                dialog.locator(".close").click()
                expect(dialog).to_be_hidden()
                expect(button).not_to_be_focused()  # closed with the pointer

    def test_a_change_in_one_interface_shows_in_the_others(self):
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    expect(page.locator("#src-dc")).to_be_checked()
                first.locator("#src-dc").uncheck()
                expect(second.locator("#src-dc")).not_to_be_checked()
                second.locator("#src-dc").check()
                expect(first.locator("#src-dc")).to_be_checked()

    def wait_for_audio(self, page: Page, frames: int = 3) -> None:
        deadline = time.monotonic() + TIMEOUT_MS / 1000
        while len(self.audio[page]) < frames:
            self.assertLess(time.monotonic(), deadline,
                            "no audio arrived (Firefox plays none without a sound server: README.md, Tests)")
            page.wait_for_timeout(100)      # lets Playwright deliver the page's events

    def wait_for_signals(self, page: Page, lists: int) -> None:
        """Wait until ``page`` has received ``lists`` lists of signals found."""
        deadline = time.monotonic() + TIMEOUT_MS / 1000
        while len(self.signals[page]) < lists:
            self.assertLess(time.monotonic(), deadline, "no new list of signals came")
            page.wait_for_timeout(100)      # lets Playwright deliver the page's events

    def centre(self, target: Locator) -> list[float]:
        """The centre of ``target``, scrolled into view: [x, y]. A list, or
        the frequency readout, rebuilt while the centre is sought takes the
        element found out of the page: it is then found again."""
        deadline = time.monotonic() + TIMEOUT_MS / 1000
        while True:
            try:
                target.scroll_into_view_if_needed()
                box = target.bounding_box()     # None once out of the page
            except PlaywrightError as error:
                if "not attached to the DOM" not in error.message:
                    raise
                box = None
            if box is not None:
                return [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2]
            self.assertLess(time.monotonic(), deadline, "the element sought kept leaving the page")

    def press(self, page: Page, target: Locator) -> list[float]:
        """Press the mouse's main button at the centre of ``target`` and keep
        it pressed: the point pressed, [x, y]. A list rebuilt after the centre
        is found leaves the press to the element in its place."""
        x, y = self.centre(target)
        page.mouse.move(x, y)
        page.mouse.down()
        return [x, y]

    def test_audio_starts_with_a_click_and_the_vfo_is_shared(self):
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    self.wait_for_audio(page)
                    expect(page.locator("#m-mode")).to_have_text("NFM")
                    expect(page.locator("#sound")).to_be_visible()     # with a mouse too
                self.open_menu(first, "radio")
                first.locator('#mode-group button[data-mode="AM"]').click()
                for page in (first, second):
                    expect(page.locator("#m-mode")).to_have_text("AM")
                    expect(page.locator("#m-bw")).to_have_text("8 kHz")
                expect(first.locator("#dm-audio-note")).to_be_hidden()     # AM plays too
                first.locator('#mode-group button[data-mode="NFM"]').click()
                expect(second.locator("#m-mode")).to_have_text("NFM")

    def test_the_mode_and_its_width_open_a_panel_that_every_interface_follows(self):
        # Where the VFO starts, the band plan names NFM: the panel marks it,
        # a mode chosen there reaches every interface and keeps the panel
        # open for its width, and a press outside closes it without tuning.
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                first.keyboard.press("Escape")      # the Receivers menu lies over the readout
                panel = first.locator("#mode-panel")
                first.locator("#mode-button").click()
                expect(panel).to_be_visible()
                expect(first.locator("#mode-button")).to_have_attribute("aria-expanded", "true")
                expect(panel.locator("[data-mode]")).to_have_count(len(MODE_ORDER))
                nfm = panel.locator('[data-mode="NFM"]')
                expect(nfm).to_have_attribute("aria-checked", "true")
                expect(nfm).to_have_class(re.compile(r"(^|\s)planned(\s|$)"))
                expect(nfm).to_be_focused()
                panel.locator('[data-mode="USB"]').click()
                for page in (first, second):
                    expect(page.locator("#m-mode")).to_have_text("USB")
                    expect(page.locator("#m-bw")).to_have_text("2.7 kHz")
                expect(panel).to_be_visible()
                expect(first.locator("#mp-bw")).to_have_attribute("min", "1500")
                expect(first.locator("#mp-bw")).to_have_attribute("max", "4000")
                expect(panel.locator('[data-width="normal"]')).to_have_attribute("aria-checked", "true")
                panel.locator('[data-width="wide"]').click()
                for page in (first, second):
                    expect(page.locator("#m-bw")).to_have_text("4 kHz")
                expect(panel.locator('[data-width="wide"]')).to_have_attribute("aria-checked", "true")
                first.keyboard.press("Escape")
                expect(panel).to_be_hidden()
                expect(first.locator("#mode-button")).to_be_focused()
                # The width opens it too; the band plan's box is the Radio menu's.
                first.locator("#bw-button").click()
                expect(first.locator("#mp-bw")).to_be_focused()
                first.locator("#mp-auto").uncheck()
                vfo = first.locator("#freq").get_attribute("aria-valuenow")
                box = first.locator("#spec").bounding_box()
                first.mouse.click(box["x"] + box["width"] * 0.2, box["y"] + box["height"] * 0.6)
                expect(panel).to_be_hidden()
                expect(first.locator("#freq")).to_have_attribute("aria-valuenow", vfo)
                self.open_menu(first, "radio")
                expect(first.locator("#dm-auto")).not_to_be_checked()
                first.locator("#dm-auto").check()
                first.locator('#mode-group button[data-mode="NFM"]').click()
                expect(second.locator("#m-mode")).to_have_text("NFM")

    def test_on_a_phone_the_mode_panel_rises_from_the_bottom_edge(self):
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1, **PHONE) as [page]:
                page.keyboard.press("Escape")       # the menu lies over the readout
                page.locator("#mode-button").tap()
                panel = page.locator("#mode-panel")
                expect(panel).to_be_visible()
                box = panel.bounding_box()
                self.assertAlmostEqual(box["x"], 0, delta=0.5)
                self.assertAlmostEqual(box["width"], PHONE["viewport"]["width"], delta=0.5)
                self.assertAlmostEqual(box["y"] + box["height"], PHONE["viewport"]["height"], delta=0.5)
                target = panel.locator('[data-mode="CW"]').bounding_box()
                self.assertGreaterEqual(target["height"], 40 - 0.01)
                panel.locator('[data-mode="CW"]').tap()
                expect(page.locator("#m-mode")).to_have_text("CW")
                page.locator("#mode-scrim").tap(position={"x": 20, "y": 200})
                expect(panel).to_be_hidden()

    def test_sam_sits_beside_am_and_says_on_every_interface_that_noise_gives_no_lock(self):
        # At a frequency of the simulated band where only noise lies: SAM
        # takes AM's filter widths and the line under the frequency says that
        # it holds no carrier; the M key reaches it after AM and leaves it for
        # USB, and the lock goes with it.
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text(FRAME_RATE)
                first.keyboard.press("Escape")      # the Receivers menu lies over the readout
                first.locator("#freq").dblclick()
                first.locator("#freq input").fill("145.2")
                first.locator("#freq input").press("Enter")
                expect(second.locator("#freq")).to_have_attribute("aria-valuenow", "145200000")
                self.open_menu(first, "radio")
                expect(first.locator("#mode-group button")).to_have_text(MODE_ORDER)
                first.locator('#mode-group button[data-mode="SAM"]').click()
                for page in (first, second):
                    expect(page.locator("#m-mode")).to_have_text("SAM")
                    expect(page.locator("#m-bw")).to_have_text("8 kHz")
                    expect(page.locator("#m-lock")).to_have_text("no lock")
                    expect(page.locator("#m-lock")).to_be_visible()
                    expect(page.locator("#m-lock")).not_to_have_class(ON)
                expect(first.locator('#mode-group button[data-mode="SAM"]')).to_have_attribute("aria-checked", "true")
                expect(first.locator("#dm-bw")).to_have_attribute("min", "3000")
                expect(first.locator("#dm-bw")).to_have_attribute("max", "15000")
                expect(first.locator("#dm-audio-note")).to_be_hidden()      # SAM plays
                first.keyboard.press("Escape")      # the menu closes
                first.keyboard.press("m")
                for page in (first, second):
                    expect(page.locator("#m-mode")).to_have_text("USB")
                    expect(page.locator("#m-lock")).to_be_hidden()
                for mode in MODE_ORDER[4:] + MODE_ORDER[:3]:     # round to SAM again
                    first.keyboard.press("m")
                    expect(second.locator("#m-mode")).to_have_text(mode)
                expect(second.locator("#m-lock")).to_have_text("no lock")

    def test_drm_s_chip_says_why_it_cannot_play_and_its_card_tells_more(self):
        # Without radiolack-drm's library, DRM's chip says so on every
        # interface, a press on it shows why, and its width is the signal's.
        url = self.serve()
        patch = mock.patch.dict(os.environ, {drmlib.ENVIRONMENT: "/nonexistent/libradiolack-drm.so"})
        patch.start()
        self.addCleanup(patch.stop)
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text(FRAME_RATE)
                first.keyboard.press("Escape")      # the Receivers menu lies over the readout
                expect(first.locator("#m-drm")).to_be_hidden()
                first.locator("#mode-button").click()
                first.locator('#mode-panel [data-mode="DRM"]').click()
                for page in (first, second):
                    expect(page.locator("#m-mode")).to_have_text("DRM")
                    expect(page.locator("#m-bw")).to_have_text("10 kHz")
                    expect(page.locator("#m-drm")).to_have_text("not installed")
                    expect(page.locator("#m-drm")).to_have_attribute("title", re.compile("/nonexistent"))
                expect(first.locator("#mp-bw")).to_be_disabled()
                expect(first.locator("#dm-bw")).to_be_disabled()
                expect(first.locator('#mp-presets [data-width="wide"]')).to_be_disabled()
                first.keyboard.press("Escape")      # the panel closes
                first.locator("#m-drm").click()
                expect(first.locator("#drm-card")).to_be_visible()
                expect(first.locator("#drm-card")).to_contain_text("/nonexistent")
                first.keyboard.press("Escape")
                expect(first.locator("#drm-card")).to_be_hidden()
                expect(first.locator("#m-drm")).to_be_focused()
                first.locator("#m-drm").click()
                first.locator("#freq").click()      # a press elsewhere closes it
                expect(first.locator("#drm-card")).to_be_hidden()
                first.keyboard.press("m")           # DRM, the last mode, leads back to NFM
                for page in (first, second):
                    expect(page.locator("#m-mode")).to_have_text("NFM")
                    expect(page.locator("#m-drm")).to_be_hidden()
                expect(first.locator("#dm-bw")).to_be_enabled()

    def test_drm_s_card_lists_a_station_s_services_and_a_press_chooses_one(self):
        # A stand-in for DRM's decoder plays a station of two audio
        # services: the card lists them, and a press on one has it play on
        # every interface, its label under the frequency.
        url = self.serve()
        patch = mock.patch("radiolack.demod.DrmMode", TwoServices)
        patch.start()
        self.addCleanup(patch.stop)
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text(FRAME_RATE)
                first.keyboard.press("Escape")      # the Receivers menu lies over the readout
                first.locator("#mode-button").click()
                first.locator('#mode-panel [data-mode="DRM"]').click()
                first.keyboard.press("Escape")
                for page in (first, second):
                    expect(page.locator("#m-drm")).to_have_text("21 dB")
                    expect(page.locator("#m-seg")).to_contain_text("First")
                    expect(page.locator("#m-drm")).to_have_attribute("title", re.compile("2 services: First, Second"))
                first.locator("#m-drm").click()
                services = first.locator('#drm-card [role="group"] button')
                expect(services).to_have_text(["First", "Second"])
                expect(services.nth(0)).to_have_attribute("aria-pressed", "true")
                services.nth(1).click()
                for page in (first, second):
                    expect(page.locator("#m-seg")).to_contain_text("Second")
                expect(services.nth(1)).to_have_attribute("aria-pressed", "true")
                expect(services.nth(0)).to_have_attribute("aria-pressed", "false")
                first.keyboard.press("Escape")
                first.keyboard.press("m")           # back to NFM for the next browser
                expect(first.locator("#m-drm")).to_be_hidden()

    def test_drm_s_journaline_pages_show_in_the_pane_s_drm_tab(self):
        # A stand-in for DRM's decoder plays a station that sends Journaline:
        # the pane does not open by itself, its handle names DRM; the chip's
        # card opens the DRM tab, whose menu leads to a page and back.
        url = self.serve()
        patch = mock.patch("radiolack.demod.DrmMode", WithJournaline)
        patch.start()
        self.addCleanup(patch.stop)
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text(FRAME_RATE)
                first.keyboard.press("Escape")      # the Receivers menu lies over the readout
                first.locator("#mode-button").click()
                first.locator('#mode-panel [data-mode="DRM"]').click()
                first.keyboard.press("Escape")
                for page in (first, second):
                    expect(page.locator("#m-drm")).to_have_attribute("title", re.compile("Data: Journaline"))
                    expect(page.locator("#pane-handle")).to_be_visible()
                    expect(page.locator("#pane-handle")).to_have_attribute("aria-label", re.compile("DRM"))
                    expect(page.locator("#pane")).to_be_hidden()
                first.locator("#m-drm").click()
                first.locator("#drm-card .drm-pages").click()
                expect(first.locator("#drm-card")).to_be_hidden()
                expect(first.locator("#pane")).to_be_visible()
                expect(first.locator('#pane-tabs [data-tab="drm"]')).to_have_attribute("aria-selected", "true")
                expect(first.locator("#pane-head")).to_contain_text("Journaline")
                body = first.locator("#pane-body")
                expect(body.locator("h3")).to_have_text("Main")
                expect(body.locator("ul.journaline-menu button")).to_have_text(["News", "Later"])
                expect(body.locator("ul.journaline-menu button.waiting")).to_have_text("Later")
                body.locator("ul.journaline-menu button", has_text="News").click()
                expect(body.locator("h3")).to_have_text("Headline")
                expect(body.locator("p")).to_have_text("Made up for the tests.")
                expect(second.locator("#pane")).to_be_hidden()      # the other interface stays as it was
                first.locator('#pane-head [data-act="drm-back"]').click()
                expect(body.locator("h3")).to_have_text("Main")
                first.keyboard.press("m")           # back to NFM for the next browser
                expect(first.locator("#m-drm")).to_be_hidden()
                for page in (first, second):
                    expect(page.locator("#pane-handle")).to_be_hidden()
                expect(first.locator("#pane")).to_be_hidden()

    def test_drm_s_slideshow_shows_beside_the_pages_and_saves_on_demand(self):
        # A stand-in for DRM's decoder plays a station that sends Journaline
        # and a slideshow: the chip's card opens the DRM tab, whose switch
        # shows the slide, which the page's policy lets load, and Save
        # downloads it.
        url = self.serve()
        patch = mock.patch("radiolack.demod.DrmMode", WithSlideshow)
        patch.start()
        self.addCleanup(patch.stop)
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                page.keyboard.press("Escape")       # the Receivers menu lies over the readout
                page.locator("#mode-button").click()
                page.locator('#mode-panel [data-mode="DRM"]').click()
                page.keyboard.press("Escape")
                expect(page.locator("#m-drm")).to_have_attribute("title", re.compile("Data: Journaline, Slideshow"))
                expect(page.locator("#pane")).to_be_hidden()
                page.locator("#m-drm").click()
                expect(page.locator("#drm-card .drm-pages")).to_have_text("Show the pages and the slideshow")
                page.locator("#drm-card .drm-pages").click()
                views = page.locator('#pane-head [data-act="drm-view"]')
                expect(views).to_have_text(["Pages", "Slideshow"])
                expect(views.nth(0)).to_have_attribute("aria-pressed", "true")
                expect(page.locator("#pane-body h3")).to_have_text("Main")
                views.nth(1).click()
                expect(views.nth(1)).to_have_attribute("aria-pressed", "true")
                image = page.locator("#pane-body figure.drm-slide img")
                expect(image).to_be_visible()
                page.wait_for_function("() => document.querySelector('figure.drm-slide img')?.naturalWidth === 64")
                with page.expect_download() as download:
                    page.locator('#pane-head [data-act="drm-save"]').click()
                self.assertRegex(download.value.suggested_filename,
                                 r"^\d{4}-\d\d-\d\d_\d\d-\d\d-\d\dZ_\d+\.\d{6}MHz_DRM-slide\.png$")
                views.nth(0).click()
                expect(page.locator("#pane-body h3")).to_have_text("Main")
                page.keyboard.press("m")            # back to NFM for the next browser
                expect(page.locator("#pane")).to_be_hidden()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_sam_holds_a_carrier_and_stays_where_the_plan_names_am(self):
        # The fake's carrier, at 145.010 MHz on the air, shows 465.5 Hz low
        # through its crystal: within the kilohertz around the VFO that SAM
        # searches. In the airband, where the plan names AM, SAM stays, with
        # "Mode and step from the band plan" on; where it names another mode,
        # that mode comes, SAM counting as AM alone.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        url = self.serve(RtlSdrSource("carrier", program=FAKE_RTL_TCP))
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                self.assertEqual(first.evaluate(PLAN_MODE_PROBE), ["SAM", "AM", "NFM", "USB", "SAM", "AM", "AM"])
                expect(first.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                for page in (first, second):
                    page.keyboard.press("Escape")   # the Receivers menu lies over the readout
                first.locator("#freq").dblclick()
                first.locator("#freq input").fill("145.0095")
                first.locator("#freq input").press("Enter")
                self.open_menu(first, "radio")
                expect(first.locator("#dm-auto")).to_be_checked()
                first.locator('#mode-group button[data-mode="SAM"]').click()
                for page in (first, second):
                    expect(page.locator("#m-mode")).to_have_text("SAM")
                    expect(page.locator("#m-lock")).to_have_text("locked")
                    expect(page.locator("#m-lock")).to_have_class(ON)
                first.keyboard.press("Escape")
                for _ in range(7):
                    first.keyboard.press("-")       # about 35.6 MHz wide, from 118.9 MHz
                _, text = self.readout_at(first, 0.08)
                self.assertRegex(text, rf"^\d+\.\d+ MHz {DOT} outside the span {DOT} Airband$")
                first.mouse.down()
                first.mouse.up()
                for page in (first, second):
                    expect(page.locator("#freq")).to_have_attribute("aria-valuenow", re.compile(r"^1[23]\d{7}$"))
                    expect(page.locator("#m-mode")).to_have_text("SAM")
                    expect(page.locator("#m-lock")).to_have_text("no lock")      # no carrier there

    def test_the_notch_is_one_box_shared_by_every_interface_and_greyed_where_it_does_not_act(self):
        # At a frequency of the simulated band where only noise lies: off at
        # first, greyed with a note in NFM; ticked in one interface, ticked in
        # the other, kept but greyed in WFM and CW, and unticked from the
        # keyboard in the other.
        for browser in BROWSERS:
            # A server of its own, as the test changes what the next browser would start from.
            url = self.serve()
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text(FRAME_RATE)
                first.keyboard.press("Escape")      # the Receivers menu lies over the readout
                first.locator("#freq").dblclick()
                first.locator("#freq input").fill("145.2")
                first.locator("#freq input").press("Enter")
                expect(second.locator("#freq")).to_have_attribute("aria-valuenow", "145200000")
                for page in (first, second):
                    self.open_menu(page, "radio")
                box, note = first.locator("#dm-notch"), first.locator("#dm-notch-note")
                expect(first.locator('label:has(#dm-notch)')).to_have_text("Automatic notch")
                for page in (first, second):
                    expect(page.locator("#dm-notch")).not_to_be_checked()
                    expect(page.locator("#dm-notch")).to_be_disabled()
                    expect(page.locator("#dm-notch-note")).to_have_text("No notch in NFM: it acts in AM, SAM, USB and LSB.")
                for mode in ("AM", "SAM", "USB", "LSB"):
                    first.locator(f'#mode-group button[data-mode="{mode}"]').click()
                    for page in (first, second):
                        expect(page.locator("#m-mode")).to_have_text(mode)
                        expect(page.locator("#dm-notch")).to_be_enabled()
                        expect(page.locator("#dm-notch-note")).to_be_hidden()
                box.check()
                expect(second.locator("#dm-notch")).to_be_checked()
                for mode in ("WFM", "CW"):
                    second.locator(f'#mode-group button[data-mode="{mode}"]').click()
                    for page in (first, second):
                        expect(page.locator("#dm-notch")).to_be_checked()      # kept across modes
                        expect(page.locator("#dm-notch")).to_be_disabled()
                    expect(note).to_have_text(f"No notch in {mode}: it acts in AM, SAM, USB and LSB.")
                second.locator('#mode-group button[data-mode="USB"]').click()
                expect(box).to_be_enabled()
                expect(note).to_be_hidden()     # nothing to remove in the noise there
                second.locator("#dm-notch").focus()
                second.keyboard.press("Space")
                for page in (first, second):
                    expect(page.locator("#dm-notch")).not_to_be_checked()
                expect(second.locator("#menu")).to_be_visible()     # the key stayed with the box

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_the_notch_removes_a_carrier_s_whistle_and_every_interface_says_so(self):
        # The fake's carrier, at 145.010 MHz on the air, shows 465.5 Hz low
        # through its crystal: about 1 kHz above the VFO in USB, a whistle.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        url = self.serve(RtlSdrSource("carrier", program=FAKE_RTL_TCP))
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                self.wait_for_audio(first)
                for page in (first, second):
                    page.keyboard.press("Escape")   # the Receivers menu lies over the readout
                first.locator("#freq").dblclick()
                first.locator("#freq input").fill("145.0085")
                first.locator("#freq input").press("Enter")
                for page in (first, second):
                    self.open_menu(page, "radio")
                first.locator('#mode-group button[data-mode="USB"]').click()
                expect(second.locator("#m-mode")).to_have_text("USB")
                expect(second.locator("#dm-notch-note")).to_be_hidden()
                first.locator("#dm-notch").check()
                for page in (first, second):
                    expect(page.locator("#dm-notch")).to_be_checked()
                    expect(page.locator("#dm-notch-note")).to_have_text("Removing 1 line.")
                second.locator("#dm-notch").uncheck()
                for page in (first, second):
                    expect(page.locator("#dm-notch")).not_to_be_checked()
                    expect(page.locator("#dm-notch-note")).to_be_hidden()

    def test_the_blanker_is_one_box_shared_by_every_interface_in_every_mode(self):
        # On the simulated band, which has no impulses: off at first and
        # enabled in every mode; ticked in one interface, ticked in the other
        # and kept across modes, saying nothing; unticked from the keyboard in
        # the other.
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text(FRAME_RATE)
                for page in (first, second):
                    page.keyboard.press("Escape")   # the Receivers menu lies over the readout
                    self.open_menu(page, "radio")
                box, note = first.locator("#dm-nb"), first.locator("#dm-nb-note")
                expect(first.locator('label:has(#dm-nb)')).to_have_text("Noise blanker")
                for page in (first, second):
                    expect(page.locator("#dm-nb")).not_to_be_checked()
                    expect(page.locator("#dm-nb")).to_be_enabled()
                    expect(page.locator("#dm-nb-note")).to_be_hidden()
                box.check()
                expect(second.locator("#dm-nb")).to_be_checked()
                for mode in ("AM", "SAM", "USB", "LSB", "CW", "WFM", "NFM"):
                    second.locator(f'#mode-group button[data-mode="{mode}"]').click()
                    for page in (first, second):
                        expect(page.locator("#m-mode")).to_have_text(mode)
                        expect(page.locator("#dm-nb")).to_be_checked()      # kept across modes
                        expect(page.locator("#dm-nb")).to_be_enabled()
                expect(note).to_be_hidden()     # nothing to blank there
                second.locator("#dm-nb").focus()
                second.keyboard.press("Space")
                for page in (first, second):
                    expect(page.locator("#dm-nb")).not_to_be_checked()
                expect(second.locator("#menu")).to_be_visible()     # the key stayed with the box

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_the_blanker_blanks_a_crackle_and_every_interface_says_so(self):
        # The fake's noise with an impulse every 2000 samples: about a
        # thousand a second at the receiver's rate.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        url = self.serve(RtlSdrSource("crackle", program=FAKE_RTL_TCP))
        blanking = re.compile(r"^Blanking \d+ impulses a second\.$")
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                for page in (first, second):
                    page.keyboard.press("Escape")   # the Receivers menu lies over the readout
                    self.open_menu(page, "radio")
                expect(second.locator("#dm-nb-note")).to_be_hidden()
                first.locator("#dm-nb").check()
                for page in (first, second):
                    expect(page.locator("#dm-nb")).to_be_checked()
                    expect(page.locator("#dm-nb-note")).to_have_text(blanking)
                second.locator("#dm-nb").uncheck()
                for page in (first, second):
                    expect(page.locator("#dm-nb")).not_to_be_checked()
                    expect(page.locator("#dm-nb-note")).to_be_hidden()

    def test_an_engine_without_the_blanker_greys_its_box(self):
        # A radio older than the blanker sends neither field.
        state = Radio.demod_state

        def older(radio, acknowledged=0):
            return {name: value for name, value in state(radio, acknowledged).items()
                    if name not in ("blanker", "blanker_impulses")}
        self.enterContext(mock.patch.object(Radio, "demod_state", older))
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                page.keyboard.press("Escape")
                self.open_menu(page, "radio")
                expect(page.locator("#dm-nb")).to_be_disabled()
                expect(page.locator("#dm-nb")).not_to_be_checked()
                expect(page.locator("#dm-nb-note")).to_have_text("The noise blanker needs Radiolack to restart.")
                expect(page.locator("#dm-notch")).to_be_attached()      # the rest of the menu as before

    def test_the_icon_beside_the_frequency_opens_the_antenna_lengths(self):
        # The lengths follow the VFO while they show, as when another
        # interface tunes, and the dialog keeps the keys: nothing tunes behind
        # it, and Escape closes it alone, giving the focus back to the icon.
        # Closed with a pointer, it leaves the icon unfocused, so that no
        # focus ring stays on it. A server for each browser, as the test moves
        # the VFO.
        for browser in BROWSERS:
            url = self.serve()      # the VFO on 145.6 MHz
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                icon = first.get_by_role("button", name="Antenna length", exact=True)
                expect(icon).to_have_attribute("title", "Antenna length for this frequency")
                dialog = first.locator("#antenna-dialog")
                expect(dialog).to_be_hidden()
                icon.focus()        # from the keyboard, as the Receivers menu lies over the readout
                first.keyboard.press("Enter")
                expect(dialog).to_be_visible()
                expect(first.locator("#antenna-for")).to_have_text(f"145.600 MHz {DOT} 2 m amateur")
                expect(dialog.locator(".lengths dd")).to_have_text(["2.06 m", "97.8 cm", "48.9 cm", "48.9 cm", "48.9 cm"])
                first.keyboard.press("ArrowRight")
                expect(first.locator("#freq")).to_have_attribute("aria-valuenow", "145600000")
                second.keyboard.press("ArrowRight")     # a step of 12.5 kHz, from the other interface
                expect(first.locator("#antenna-for")).to_have_text(f"145.6125 MHz {DOT} 2 m amateur")
                first.keyboard.press("Escape")
                expect(dialog).to_be_hidden()
                expect(icon).to_be_focused()
                expect(first.locator("#menu")).to_be_visible()      # the Receivers menu, open behind it
                first.keyboard.press("Escape")      # closes the menu in turn
                expect(first.locator("#menu")).to_be_hidden()
                icon.click()
                dialog.get_by_role("button", name="Close the antenna lengths").click()
                expect(dialog).to_be_hidden()
                expect(icon).not_to_be_focused()
                icon.click()
                first.mouse.click(4, 4)     # on the backdrop, away from the dialog
                expect(dialog).to_be_hidden()
                expect(icon).not_to_be_focused()
                icon.dblclick()             # whose second click lands on the backdrop
                expect(dialog).to_be_visible()
                first.keyboard.press("Escape")
                expect(dialog).to_be_hidden()

    def test_the_stream_decodes_the_fine_spectrum_it_asks_of_an_engine_that_knows_it(self):
        # A stream of stream.js's own asks, beside the interface's, which
        # keeps working.
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                found = page.evaluate(FINE_STREAM_PROBE)
                self.assertEqual((found["spectra"], found["cover"]), (["fine"], 0.4))
                self.assertGreaterEqual(len(found["frames"]), 4)
                for frame in found["frames"]:
                    # The simulated band's VFO, in NFM: the channel's 0 Hz, 48 kHz wide.
                    self.assertEqual((frame["centre"], frame["width"], frame["bins"], frame["step"]),
                                     (found["vfo"], 48_000, 8192, 0.625))
                    self.assertGreater(frame["top"], 0)
                stand_in = page.evaluate(FINE_STAND_IN_PROBE)
                # An older engine is never asked; a newer one is, and a frame
                # of a kind no engine sends yet is ignored.
                self.assertEqual(stand_in["engines"], {
                    "older": {"sent": [], "received": 0, "after": 0, "spectra": []},
                    "newer": {"sent": [{"type": "fine", "on": True}, {"type": "fine", "on": False}], "received": 1,
                              "after": 0, "spectra": ["fine"]},
                })
                self.assertEqual(stand_in["decoded"], [9, 7_100_000.5, 48_000, -160, 0.625, 16])
                self.assertEqual(stand_in["refused"], [None] * 6)
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)

    def test_antenna_lengths_take_the_unit_that_fits_them(self):
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                self.assertEqual(page.evaluate(ANTENNA_PROBE), {
                    "lengths": [
                        ["33.3 km", "15.8 km", "7.91 km"],    # 9 kHz
                        ["42.2 m", "20.1 m", "10.0 m"],       # 7.1 MHz
                        ["3.00 m", "1.42 m", "71.2 cm"],      # 100 MHz
                        ["69.2 cm", "32.8 cm", "16.4 cm"],    # 433.5 MHz
                        ["4.67 cm", "2.22 cm", "1.11 cm"],    # 6.425 GHz
                    ],
                    "edges": ["\N{EM DASH}"] * 4 + ["1.00 m", "1.00 km", "0.400 mm"],
                })

    def test_frequencies_are_written_exactly_and_typed_with_a_unit(self):
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                self.assertEqual(page.evaluate(FREQUENCY_PROBE), {
                    "written": ["145.500", "145.6125", "145.61255", "7.074001", "0.000001", "100000.000", "145.600",
                                "0.008333", "\N{EM DASH}"],
                    "read": [145_500_000, 145_612_500, 145_612_550, 145_612_550, 7_074_000, 7_074, 1_000_000_000,
                             10_489_500_000, 12, 500_000, 99_999_000_000, 100_000] + [None] * 9,
                })
                self.assertEqual([mhz(hz) for hz in (145_500_000, 145_612_500, 145_612_550, 7_074_001)],
                                 ["145.500", "145.6125", "145.61255", "7.074001"])     # as this test writes them
                self.open_menu(page, "radio")
                expect(page.locator("#dm-step option")).to_have_text(STEPS)

    def test_a_typed_frequency_tunes_exactly_and_one_left_unchanged_moves_nothing(self):
        # The entry opens with the whole frequency; Enter tunes there, off the
        # step's grid, and leaving it unchanged sends nothing. A frequency
        # beyond the receiver's reach, here the simulated band's span, or a
        # text that is not one, tunes nothing and the status line says why.
        url = self.serve()      # the simulated band, from 143.8 to 146.2 MHz, the VFO on 145.6 MHz
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                page.keyboard.press("Escape")       # the Receivers menu lies over the readout
                freq, entry = page.locator("#freq"), page.locator("#freq input")
                freq.dblclick()
                expect(entry).to_have_value("145.600")
                expect(entry).to_be_focused()
                entry.fill("145.61255")
                entry.press("Enter")
                expect(freq).to_have_attribute("aria-valuenow", "145612550")
                expect(freq).to_have_attribute("aria-valuetext", "145.61255 MHz")
                tuned = len([m for m in map(json.loads, self.sent[page]) if m.get("type") == "demod"])
                freq.dblclick()
                expect(entry).to_have_value("145.61255")
                entry.blur()                        # unchanged: nothing moves, nothing is sent
                expect(entry).to_have_count(0)
                expect(freq).to_have_attribute("aria-valuenow", "145612550")
                freq.dblclick()
                entry.fill("144,3 M")
                entry.press("Enter")
                expect(freq).to_have_attribute("aria-valuenow", "144300000")
                self.assertEqual(len([m for m in map(json.loads, self.sent[page]) if m.get("type") == "demod"]), tuned + 1)
                freq.dblclick()
                entry.fill("5 GHz")
                entry.press("Enter")
                expect(page.locator("#status")).to_contain_text(
                    f"5000.000 MHz is beyond this receiver's range (143.800 to 146.200 MHz) {DOT} Synthetic source")
                expect(freq).to_have_attribute("aria-valuenow", "144300000")
                freq.dblclick()
                entry.fill("abc")
                entry.press("Enter")
                expect(page.locator("#status")).to_contain_text(
                    f"Not a frequency: type it in MHz, or with Hz, kHz, MHz or GHz {DOT} Synthetic source")
                expect(freq).to_have_attribute("aria-valuenow", "144300000")

    def test_a_digit_dragged_or_under_the_wheel_changes_and_opens_no_entry(self):
        # Dragged up or down, a digit changes by one for each 16 px, off the
        # step's grid; a drag never opens the entry. Here the 1 kHz digit,
        # from 145.6 MHz. The drag stays within the page, which starts some
        # 20 px above the digits: beyond it, Firefox under Playwright reports
        # the pointer at another height.
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                page.keyboard.press("Escape")       # the Receivers menu lies over the readout
                freq = page.locator("#freq")
                x, y = self.centre(page.locator('#freq .d[data-m="1000"]'))
                page.mouse.move(x, y)
                page.mouse.down()
                page.mouse.move(x, y + 56, steps=8)        # three steps down
                expect(freq).to_have_attribute("aria-valuenow", "145597000")
                page.mouse.move(x, y - 20, steps=8)        # then one above where it started
                expect(freq).to_have_attribute("aria-valuenow", "145601000")
                page.mouse.up()
                page.mouse.move(x, y)
                page.mouse.down()
                page.mouse.move(x, y - 5)                  # a press that moves less than 8 px changes nothing
                page.mouse.up()
                expect(freq).to_have_attribute("aria-valuenow", "145601000")
                expect(page.locator("#freq input")).to_have_count(0)
                page.mouse.move(*self.centre(page.locator('#freq .d[data-m="10"]')))
                page.mouse.wheel(0, -100)                  # a notch up: 10 Hz more
                expect(freq).to_have_attribute("aria-valuenow", "145601010")

    def test_the_automatic_step_follows_the_zoom_and_the_channels(self):
        # On the 2 m repeaters, 12.5 kHz apart, the step is their spacing while
        # the view shows two channels or more; zoomed in further it follows the
        # view's width. Where the plan gives no spacing, the width alone sets
        # it, and a fixed step holds whatever the zoom.
        url = self.serve()      # the simulated band, the VFO on 145.6 MHz, the view 2.4 MHz wide
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                page.keyboard.press("Escape")       # the Receivers menu lies over the readout
                meta, freq = page.locator("#m-seg"), page.locator("#freq")
                expect(meta).to_have_text(re.compile(rf" {DOT} step 12\.5 kHz$"))
                for _ in range(11):                 # 27.7 kHz wide: still two channels
                    page.keyboard.press("+")
                expect(meta).to_have_text(re.compile(rf" {DOT} step 12\.5 kHz$"))
                page.keyboard.press("+")            # 18.5 kHz wide
                expect(meta).to_have_text(re.compile(rf" {DOT} step 1 Hz$"))
                freq.focus()
                freq.press("ArrowUp")
                expect(freq).to_have_attribute("aria-valuenow", "145600001")
                page.keyboard.press("0")            # the whole span, 2.4 MHz
                freq.dblclick()
                page.locator("#freq input").fill("144.05")     # the CW segment: no channels
                page.locator("#freq input").press("Enter")
                expect(meta).to_have_text(re.compile(rf" {DOT} step 1 kHz$"))
                for _ in range(3):                  # 711 kHz wide
                    page.keyboard.press("+")
                expect(meta).to_have_text(re.compile(rf" {DOT} step 100 Hz$"))
                self.open_menu(page, "radio")
                page.locator("#dm-step").select_option("25000")
                page.keyboard.press("Escape")
                expect(meta).to_have_text(re.compile(rf" {DOT} step 25 kHz$"))
                page.keyboard.press("0")
                expect(meta).to_have_text(re.compile(rf" {DOT} step 25 kHz$"))

    def strip_point(self, page: Page, frequency_mhz: float, part: float) -> tuple[float, float]:
        """The point of the band strip over ``frequency_mhz``, which the view
        shows, at ``part`` of its height from its top."""
        low, high = self.view_edges(page)
        spec, band = page.locator("#specwrap").bounding_box(), page.locator("#band").bounding_box()
        x = spec["x"] + 1 + (spec["width"] - 2) * (frequency_mhz - low) / (high - low)
        return x, band["y"] + band["height"] * part

    def test_the_channels_and_known_frequencies_show_on_the_line_and_the_strip(self):
        # The line under the frequency names the channel the VFO is on, and
        # the step keys go from channel to channel. On the strip, a channel's
        # tick, in its lower half, tunes there, and a known frequency's mark,
        # in its upper half, tunes there in its mode; Display hides them.
        url = self.serve()      # the simulated band, the VFO on 145.6 MHz in NFM
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                page.keyboard.press("Escape")       # the Receivers menu lies over the readout
                meta, freq, band = page.locator("#m-seg"), page.locator("#freq"), page.locator("#band")
                expect(meta).to_have_text(f"{RV48_NAME} {DOT} step 12.5 kHz")
                freq.focus()
                freq.press("ArrowUp")
                expect(freq).to_have_attribute("aria-valuenow", "145612500")
                expect(meta).to_have_text(f"2 m FM {DOT} RV49 {DOT} step 12.5 kHz")
                for _ in range(4):                  # 474 kHz wide: the channels lie 33 px apart
                    page.keyboard.press("+")
                x, y = self.strip_point(page, 145.65, 0.8)
                page.mouse.move(x, y)
                expect(band).to_have_attribute("title", f"2 m FM {DOT} RV52 {DOT} 145.650 MHz {DOT} NFM")
                page.mouse.down()
                page.mouse.up()
                expect(freq).to_have_attribute("aria-valuenow", "145650000")
                expect(meta).to_have_text(f"2 m FM {DOT} RV52 {DOT} step 12.5 kHz")
                page.keyboard.press("0")            # the whole span, 2.4 MHz
                x, y = self.strip_point(page, 144.75, 0.2)
                page.mouse.move(x, y)
                expect(band).to_have_attribute("title", f"2 m amateur {DOT} ATV talkback {DOT} 144.750 MHz {DOT} USB")
                page.mouse.down()
                page.mouse.up()
                expect(freq).to_have_attribute("aria-valuenow", "144750000")
                expect(page.locator("#m-mode")).to_have_text("USB")
                expect(meta).to_have_text(re.compile(rf"^2 m amateur {DOT} ATV talkback {DOT} step "))
                self.open_menu(page, "display")
                page.locator("#ov-channels").uncheck()
                page.keyboard.press("Escape")
                x, y = self.strip_point(page, 144.75, 0.2)
                page.mouse.move(x, y)
                expect(band).to_have_attribute("title", re.compile(rf"^2 m amateur {DOT} .* {DOT} drag: spectrum height$"))
                expect(meta).to_have_text(re.compile(rf"^2 m amateur {DOT} ATV talkback {DOT} step "))   # the line still names it

    def test_plan_changes_the_band_plan_on_every_interface(self):
        # Bookmarks > Plan chooses the engine's plan: France's, chosen on one
        # interface, shows on both, with its own ranges and without 4 m.
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                    self.open_menu(page, "bookmarks")
                names = second.locator("#plan-list .item .name")
                second.locator("#bm-filter").fill("4 m amateur")
                expect(names.first).to_contain_text("4 m amateur (some countries)")
                first.locator("#bm-plan").select_option("france")
                expect(second.locator("#bm-plan")).to_have_value("france")
                expect(names).to_have_count(0)
                second.locator("#bm-filter").fill("All modes, outside France")
                expect(names).to_have_text([f"160 m amateur {DOT} All modes, outside France"])
                first.locator("#bm-plan").select_option("europe")         # as the next browser expects it
                expect(second.locator("#bm-plan")).to_have_value("europe")
                expect(names).to_have_count(0)

    def test_the_band_plan_list_follows_the_view_and_the_filter(self):
        # Under the bookmarks, the band plan lists the ranges in view with the
        # known frequencies inside them, at most 200 rows; filtered, the
        # ranges, channel sets and known frequencies of the whole plan. A set
        # frames itself, a known frequency tunes there. Plan names the plan
        # in use among those the engine offers.
        url = self.serve()      # the simulated band, the VFO on 145.6 MHz
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                plan, note = page.locator("#plan-list"), page.locator("#plan-note")
                self.open_menu(page, "bookmarks")
                choice = page.locator("#bm-plan")
                expect(choice).to_have_value("europe")
                expect(choice.locator("option")).to_have_text(["Europe (ITU Region 1)", "France (metropolitan)",
                                                               "Americas (ITU Region 2)", "Asia-Pacific (ITU Region 3)"])
                expect(choice).to_be_enabled()
                expect(plan.locator(".item.sub .name", has_text="APRS")).to_have_count(1)
                page.keyboard.press("Escape")
                for _ in range(4):                  # 474 kHz around the VFO: 144.8 MHz out of view
                    page.keyboard.press("+")
                self.open_menu(page, "bookmarks")
                expect(plan.locator(".item .name", has_text="Repeater outputs")).to_have_count(1)
                expect(plan.locator(".item .name", has_text="APRS")).to_have_count(0)
                page.keyboard.press("Escape")
                for _ in range(30):                 # the whole plan
                    page.keyboard.press("-")
                self.open_menu(page, "bookmarks")
                expect(note).to_contain_text("The first 200 rows: zoom in to see the others.")
                self.assertLessEqual(plan.locator("li").count(), 200)     # a range comes with its known frequencies, or not at all
                page.locator("#bm-filter").fill("APRS")
                expect(plan.locator(".item .name")).to_have_text([
                    f"2 m amateur {DOT} APRS", f"70 cm amateur {DOT} APRS", f"70 cm amateur {DOT} LoRa APRS",
                    f"70 cm amateur {DOT} LoRa APRS, from gateways", f"70 cm amateur {DOT} LoRa APRS (national use)"])
                plan.locator(".item", has_text=f"2 m amateur {DOT} APRS").click()
                expect(page.locator("#freq")).to_have_attribute("aria-valuenow", "144800000")
                page.locator("#bm-filter").fill("PMR446")
                plan.locator("button.item", has=page.locator(".sw.set")).click()
                page.keyboard.press("Escape")
                low, high = self.view_edges(page)
                self.assertAlmostEqual(low, 446.0 - 0.016, delta=0.002)
                self.assertAlmostEqual(high, 446.2 + 0.016, delta=0.002)

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_a_digit_that_leaves_the_span_moves_it(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP))     # 2.4 MHz around 145 MHz, the VFO on 145.6
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(f"RTL-SDR {DOT} 2.400 MS/s")
                page.keyboard.press("Escape")       # the Receivers menu lies over the readout
                freq = page.locator("#freq")
                for expected in ("146600000", "147600000"):
                    # The readout shows the frequency asked at once, and writes its
                    # digits again as the span settles: centre() finds them again.
                    page.mouse.move(*self.centre(page.locator('#freq .d[data-m="1000000"]')))
                    page.mouse.wheel(0, -100)
                    expect(freq).to_have_attribute("aria-valuenow", expected)
                self.open_menu(page, "receiver")    # the span moved once, for 146.6 MHz, and holds 147.6 MHz
                expect(page.locator("#src-center")).to_have_value("146.525")
                expect(freq).to_have_attribute("aria-valuenow", "147600000")

    def test_the_antenna_icon_takes_a_finger_beside_the_frequency(self):
        # On a touch screen the icon's target is at least 40 px across and
        # lies past the frequency, which a tap edits; the dialog fits a phone.
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1, **PHONE) as [page]:
                icon = page.get_by_role("button", name="Antenna length", exact=True)
                target, freq = icon.bounding_box(), page.locator("#freq").bounding_box()
                # 40 px, to within the rounding of edges that fall between pixels (Firefox: 40 - 2**-20)
                self.assertGreaterEqual(min(target["width"], target["height"]), 40 - 0.01)
                self.assertGreaterEqual(target["x"], freq["x"] + freq["width"] - 0.5)
                page.keyboard.press("Escape")       # the menu lies over the readout
                icon.tap()
                dialog = page.locator("#antenna-dialog")
                expect(dialog).to_be_visible()
                box = dialog.bounding_box()
                self.assertGreaterEqual(box["x"], 0)
                self.assertLessEqual(box["x"] + box["width"], PHONE["viewport"]["width"])
                dialog.get_by_role("button", name="Close the antenna lengths").tap()
                expect(dialog).to_be_hidden()
                expect(icon).not_to_be_focused()

    def test_held_audio_shows_a_speaker_and_a_touch_asks_it_to_start(self):
        # A tap activates the page only once the finger leaves the screen, and
        # only then does Safari on the iPhone let the audio start. The audio
        # stays held here, and the test counts the page's requests to start
        # it. On a touch screen, the speaker shows it held: nothing else does
        # out of the Radio menu.
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser):
                context = self.browsers[browser].new_context(**PHONE)
                self.addCleanup(context.close)
                context.add_init_script(   # before the interface's scripts
                    HELD_AUDIO + " window.resumes = 0;"
                    " AudioContext.prototype.resume = () => { window.resumes += 1; return Promise.resolve(); };")
                errors: list[str] = []
                page = self.watched_page(context, browser, errors)
                page.goto(url)
                expect(page.locator("#dm-audio-note")).to_have_text(
                    "Audio starts with a click, a tap or a key press on the page.")
                speaker = page.get_by_role("button", name="Audio")
                expect(speaker).to_be_visible()
                expect(speaker).to_have_attribute("aria-pressed", "false")      # crossed out
                for event in ("new PointerEvent('pointerup', { pointerType: 'touch' })", "new Event('touchend')"):
                    before = page.evaluate("() => window.resumes")
                    page.evaluate(f"() => window.dispatchEvent({event})")
                    self.assertGreater(page.evaluate("() => window.resumes"), before, event)
                before = page.evaluate("() => window.resumes")
                speaker.tap()
                self.assertGreater(page.evaluate("() => window.resumes"), before, "a tap on the speaker")
                expect(page.locator("#dm-vol")).to_have_value("70")    # which the tap leaves as it was
                self.assertEqual(errors, [])

    def test_the_speaker_mutes_and_unmutes_on_a_touch_screen(self):
        # Muting sets the volume to 0, so that the engine stops sending audio,
        # and unmuting brings the volume back. A server for each browser: the
        # page saves its preferences each second, so the engine may still
        # hold the muted volume when it closes.
        for browser in BROWSERS:
            url = self.serve()
            with self.subTest(browser=browser), self.interfaces(browser, url, 1, **PHONE) as [page]:
                self.wait_for_audio(page)
                page.keyboard.press("Escape")       # the menu lies over the speaker
                speaker = page.get_by_role("button", name="Audio")
                expect(speaker).to_have_attribute("aria-pressed", "true")
                speaker.tap()
                expect(speaker).to_have_attribute("aria-pressed", "false")
                expect(page.locator("#dm-vol")).to_have_value("0")
                page.wait_for_timeout(500)      # audio frames already on their way
                received = len(self.audio[page])
                page.wait_for_timeout(1000)     # about 30 more if the engine still sent them
                self.assertEqual(len(self.audio[page]), received)
                speaker.tap()
                expect(speaker).to_have_attribute("aria-pressed", "true")
                expect(page.locator("#dm-vol")).to_have_value("70")
                self.wait_for_audio(page, received + 3)

    def test_with_a_mouse_the_speaker_mutes_on_a_click_and_sets_the_volume(self):
        # A click mutes and unmutes; the wheel over it moves the volume a
        # step of 5 a notch, a drag up or down 1 per 1.6 px, and its arrow
        # keys a step, its gauge showing it while it changes and while the
        # mouse is over the speaker or the gauge, which sets the volume
        # where it is pressed. Brought down to 0 by a drag, a click brings
        # back the volume the drag began from.
        for browser in BROWSERS:
            url = self.serve()
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                self.wait_for_audio(page)
                page.keyboard.press("Escape")       # a menu shown at start, whose scrim would take the presses
                expect(page.locator("#menu")).to_be_hidden()
                speaker = page.get_by_role("button", name="Audio")
                volume = page.locator("#dm-vol")
                gauge = page.locator("#volume-gauge")
                expect(speaker).to_have_attribute("aria-pressed", "true")
                expect(volume).to_have_value("70")
                expect(gauge).to_have_class(re.compile(r"\bgone\b"))
                box = speaker.bounding_box()
                x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                page.mouse.move(x, y)
                expect(gauge).not_to_have_class(re.compile(r"\bgone\b"))     # the mouse is over the speaker
                expect(gauge.locator("output")).to_have_text("70%")
                page.mouse.wheel(0, -100)
                expect(volume).to_have_value("75")
                expect(gauge.locator("output")).to_have_text("75%")
                page.mouse.wheel(0, 100)
                expect(volume).to_have_value("70")
                track = gauge.locator(".track").bounding_box()
                page.mouse.move(x, box["y"] + box["height"] + 4, steps=2)        # between the speaker and the gauge
                page.mouse.move(x, track["y"] + track["height"] / 2, steps=4)
                page.wait_for_timeout(1500)     # longer than the gauge stays once the volume changed
                expect(gauge).not_to_have_class(re.compile(r"\bgone\b"))
                page.mouse.click(x, track["y"] + track["height"] * 0.25)          # a quarter down its track
                expect(volume).to_have_value("75")
                page.mouse.wheel(0, 100)
                expect(volume).to_have_value("70")
                page.mouse.move(x - 300, y + 300)
                expect(gauge).to_have_class(re.compile(r"\bgone\b"))
                page.mouse.move(x, y)       # back on the speaker
                page.mouse.down()
                page.mouse.move(x, y + 16, steps=4)
                page.mouse.move(x, y + 32, steps=4)
                page.mouse.up()
                expect(volume).to_have_value("50")
                expect(speaker).to_have_attribute("aria-pressed", "true")      # the drag's end did not mute
                page.mouse.move(x - 300, y + 300)
                expect(gauge).to_have_class(re.compile(r"\bgone\b"))
                page.mouse.move(x, y)       # back on the speaker
                page.mouse.down()
                page.mouse.move(x, y + 200, steps=5)
                expect(gauge.locator("output")).to_have_text("Muted")
                page.mouse.up()
                expect(volume).to_have_value("0")
                expect(speaker).to_have_attribute("aria-pressed", "false")
                page.wait_for_timeout(500)      # a click sooner would be the drag's own
                speaker.click()
                expect(volume).to_have_value("50")
                expect(speaker).to_have_attribute("aria-pressed", "true")
                speaker.click()
                expect(volume).to_have_value("0")
                speaker.click()
                expect(volume).to_have_value("50")
                speaker.focus()
                page.keyboard.press("ArrowUp")
                expect(volume).to_have_value("55")
                page.keyboard.press("ArrowDown")
                page.keyboard.press("ArrowDown")
                expect(volume).to_have_value("45")
                # Under the decoders' handle, which a folded pane shows under the speaker.
                page.evaluate("() => { document.querySelector('#pane-handle').hidden = false; }")
                page.mouse.move(x, y)
                expect(gauge).not_to_have_class(re.compile(r"\bgone\b"))
                handle = page.locator("#pane-handle").bounding_box()
                self.assertGreater(gauge.bounding_box()["y"], handle["y"] + handle["height"])

    def test_the_waterfalls_handle_sets_the_time_it_shows(self):
        # The handle on the waterfall's right edge: the wheel over it lengthens
        # the time shown 15% a notch, down, and Display's Time shown follows,
        # the time shown written while the mouse is over it;
        # its arrow keys move it a notch, a double click brings back 25 lines
        # a second, and the waterfall under it neither tunes nor zooms. On a
        # phone it stops above the step button. A server for each browser:
        # the page saves its preferences each second.
        for browser in BROWSERS:
            url = self.serve()
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                page.keyboard.press("Escape")
                handle = page.get_by_role("slider", name="Time the waterfall shows")
                expect(handle).to_be_visible()
                height = page.locator("#wfwrap").bounding_box()["height"]
                default = height / 25
                self.assertAlmostEqual(float(handle.get_attribute("aria-valuenow")), default, delta=1)
                frequency = page.locator("#freq").text_content()
                box = handle.bounding_box()
                self.assertAlmostEqual(box["x"] + box["width"], page.viewport_size["width"], delta=0.5)
                tip = page.locator("#wf-scale-tip")
                expect(tip).not_to_have_class(re.compile(r"\bshown\b"))
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                expect(tip).to_have_class(re.compile(r"\bshown\b"))
                for _ in range(4):
                    page.mouse.wheel(0, 100)
                    page.wait_for_timeout(50)
                expect(page.locator("#wf-scale-tip")).to_contain_text("Waterfall: last")
                page.wait_for_function("(v) => Number(document.querySelector('#wf-scale').getAttribute('aria-valuenow')) > v",
                                       arg=default * 1.15 ** 3.5)
                longer = float(handle.get_attribute("aria-valuenow"))
                self.assertAlmostEqual(longer, default * 1.15 ** 4, delta=1.5)
                page.wait_for_timeout(1500)     # longer than the time shown stays once it changed
                expect(tip).to_have_class(re.compile(r"\bshown\b"))
                page.mouse.move(box["x"] - 200, box["y"] + box["height"] / 2)
                expect(tip).not_to_have_class(re.compile(r"\bshown\b"))
                self.assertEqual(page.locator("#freq").text_content(), frequency)
                handle.focus()
                page.keyboard.press("ArrowUp")
                page.wait_for_function("(v) => Number(document.querySelector('#wf-scale').getAttribute('aria-valuenow')) < v",
                                       arg=longer)
                self.assertAlmostEqual(float(handle.get_attribute("aria-valuenow")), longer / 1.15, delta=1.5)
                handle.dblclick()
                expect(handle).to_have_attribute("aria-valuenow", str(round(default)))
                self.open_menu(page, "display")
                expect(page.locator("#wf-span-v")).to_have_text(f"{round(default)} s")
                page.keyboard.press("Escape")
            with self.subTest(browser=browser, viewport="phone"), self.interfaces(browser, url, 1, **PHONE) as [page]:
                page.keyboard.press("Escape")
                handle = page.locator("#wf-scale").bounding_box()
                step = page.locator("#tune-up").bounding_box()
                self.assertLessEqual(handle["y"] + handle["height"], step["y"])

    def test_the_audio_asks_safari_for_its_playback_session(self):
        # Safari plays the "playback" session with the ringer switch on
        # silent. The other browsers lack the API, which the test stands in
        # for, and the audio stays held.
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser):
                context = self.browsers[browser].new_context()
                self.addCleanup(context.close)
                context.add_init_script(   # before the interface's scripts
                    HELD_AUDIO + " Object.defineProperty(Navigator.prototype, 'audioSession',"
                    " { value: { type: 'auto' }, configurable: true });")
                errors: list[str] = []
                page = self.watched_page(context, browser, errors)
                page.goto(url)
                expect(page.locator("#dm-audio-note")).to_have_text(
                    "Audio starts with a click, a tap or a key press on the page.")
                self.assertEqual(page.evaluate("() => navigator.audioSession.type"), "playback")
                self.assertEqual(errors, [])

    def test_bookmarks_are_shared(self):
        # Add opens the new bookmark's name in the interface that added it;
        # Edit opens a bookmark's name again.
        for browser in BROWSERS:
            url = self.serve()      # no bookmark yet
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                self.open_menu(first, "bookmarks")
                expect(first.locator("#bm-list .empty")).to_have_text("No bookmarks")
                first.locator("#bm-add").click()
                expect(second.locator("#bm-list .item .name")).to_have_text([RV48_NAME])
                name = first.locator(BOOKMARK_NAME)
                expect(name).to_be_focused()
                expect(name).to_have_value(RV48_NAME)
                name.fill("Not kept")
                name.press("Escape")        # cancels the new name, and leaves the menu open
                expect(first.locator("#bm-list .item .name")).to_have_text([RV48_NAME])
                expect(first.locator("#menu")).to_be_visible()
                edit = first.locator("#bm-list button[data-edit]")
                expect(edit).to_be_focused()
                edit.click()
                expect(name).to_be_focused()
                name.fill("  Calling ")
                name.press("Enter")
                for page in (first, second):
                    expect(page.locator("#bm-list .item .name")).to_have_text(["Calling"])
                    expect(page.locator("#marks .mark")).to_have_text(["Calling"])
                expect(edit).to_be_focused()
                self.open_menu(second, "bookmarks")
                second.locator("#bm-list button[data-edit]").click()
                second.locator(BOOKMARK_NAME).fill("FM calling")
                second.locator("#bm-filter").click()       # leaving the row saves the name
                for page in (first, second):
                    expect(page.locator("#bm-list .item .name")).to_have_text(["FM calling"])
                second.locator("#bm-list button[data-edit]").click()
                second.locator("#bm-list button[data-del]").click()     # while the name's field has the focus
                for page in (first, second):
                    expect(page.locator("#bm-list .empty")).to_have_text("No bookmarks")
                    expect(page.locator("#marks .mark")).to_have_count(0)
                expect(first.locator("#bm-note")).to_be_hidden()

    def test_a_bookmark_tunes_with_its_mode_and_a_new_one_opens_with_its_name_selected(self):
        # A click on a bookmark tunes every interface there, in its mode, and
        # its box ticks it for the memory scan. The engine sorts the bookmarks
        # by frequency, then by name: the one that Add makes opens wherever it
        # lands, here before another one at the same frequency.
        for browser in BROWSERS:
            directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
            Store(directory).save(BOOKMARKS_FILE, {"bookmarks": [
                {"frequency_hz": 144_300_000, "name": "SSB calling", "mode": "USB", "scan": False},
                {"frequency_hz": 145_500_000, "name": "FM calling", "mode": "NFM", "scan": True}]})
            url = self.serve(store=Store(directory))    # the simulated band, the VFO on 145.6 MHz in NFM
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                self.open_menu(first, "bookmarks")
                expect(first.locator("#bm-list .item .name")).to_have_text(["SSB calling", "FM calling"])
                first.locator("#bm-list button.item", has_text="SSB calling").click()
                for page in (first, second):    # the VFO is shared
                    expect(page.locator("#freq")).to_have_attribute("aria-valuenow", "144300000")
                    expect(page.locator("#m-mode")).to_have_text("USB")
                expect(first.locator("#menu")).to_be_visible()      # which stays open
                tick = first.get_by_role("checkbox", name="Scan SSB calling", exact=True)
                expect(tick).not_to_be_checked()
                tick.check()
                expect(second.locator('#bm-list input[aria-label="Scan SSB calling"]')).to_be_checked()
                first.locator("#bm-add").click()        # at the VFO, in its mode
                name = first.locator(BOOKMARK_NAME)
                expect(name).to_be_focused()
                expect(name).to_have_value(SSB_CENTRE_NAME)
                self.assertEqual(name.evaluate("(field) => [field.selectionStart, field.selectionEnd]"), [0, len(SSB_CENTRE_NAME)])
                expect(first.locator("#bm-list li").first.locator('input[data-field="name"]')).to_have_count(1)
                expect(second.locator("#bm-list .item .name")).to_have_text([SSB_CENTRE_NAME, "SSB calling", "FM calling"])
                expect(second.locator(BOOKMARK_NAME)).to_have_count(0)     # open where added only
                first.keyboard.type("Net")      # in place of the selected name
                first.keyboard.press("Enter")
                for page in (first, second):
                    expect(page.locator("#bm-list .item .name")).to_have_text(["Net", "SSB calling", "FM calling"])
                    expect(page.locator("#bm-list .item .tag")).to_have_text(["USB", "USB", "NFM"])
                expect(first.locator("#bm-list button[data-edit]").first).to_be_focused()

    def test_a_bookmark_s_frequency_is_edited_beside_its_name(self):
        # Edit opens the frequency, whole, beside the name: a new one moves
        # the bookmark for every interface, exactly, and one that is not a
        # frequency keeps the row open, its field marked, with a note.
        for browser in BROWSERS:
            directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
            Store(directory).save(BOOKMARKS_FILE, {"bookmarks": [
                {"frequency_hz": 145_500_000, "name": "FM calling", "mode": "NFM", "scan": False}]})
            url = self.serve(store=Store(directory))    # the simulated band
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    self.open_menu(page, "bookmarks")
                    expect(page.locator("#bm-list .item .num")).to_have_text(["145.500"])
                first.locator("#bm-list button[data-edit]").click()
                field = first.locator(BOOKMARK_FREQUENCY)
                expect(field).to_have_value("145.500")
                expect(field).to_have_accessible_name("Frequency of FM calling")
                field.fill("145.61255")
                field.press("Enter")
                for page in (first, second):
                    expect(page.locator("#bm-list .item .num")).to_have_text(["145.61255"])
                    expect(page.locator("#bm-list .item .name")).to_have_text(["FM calling"])
                first.locator("#bm-list button.item").click()     # a bookmark tunes off the step's grid
                for page in (first, second):
                    expect(page.locator("#freq")).to_have_attribute("aria-valuenow", "145612550")
                first.locator("#bm-list button[data-edit]").click()
                field.fill("145.6 MHz and more")
                field.press("Enter")
                expect(first.locator("#bm-list li[data-editing]")).to_have_count(1)
                expect(field).to_have_attribute("aria-invalid", "true")
                expect(first.locator("#bm-note")).to_have_text(BOOKMARK_FREQUENCY_NOTE)
                first.locator(BOOKMARK_NAME).fill("Calling")
                field.fill("145,5")
                first.locator("#bm-filter").click()       # leaving the row saves both
                for page in (first, second):
                    expect(page.locator("#bm-list .item .num")).to_have_text(["145.500"])
                    expect(page.locator("#bm-list .item .name")).to_have_text(["Calling"])
                expect(first.locator("#bm-note")).to_be_hidden()
                first.locator("#bm-list button[data-edit]").click()
                field.fill("0")
                field.press("Escape")                     # cancels, note and all
                expect(first.locator("#bm-list li[data-editing]")).to_have_count(0)
                expect(first.locator("#bm-note")).to_be_hidden()
                expect(second.locator("#bm-list .item .num")).to_have_text(["145.500"])

    def test_bookmarks_are_sorted_into_categories(self):
        # Every interface makes, renames and removes categories, and moves
        # bookmarks: dragged with the mouse onto a heading, after Confirm;
        # by Edit's Category; several at once in the Select mode. A
        # category's box ticks its bookmarks for the memory scan; folding is
        # each interface's own.
        headings, counts = "#bm-list li.cat .fold .name", "#bm-list li.cat .fold .num"
        for browser in BROWSERS:
            directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
            Store(directory).save(BOOKMARKS_FILE, {"bookmarks": [
                {"frequency_hz": 144_300_000, "name": "SSB calling", "mode": "USB", "scan": False},
                {"frequency_hz": 145_500_000, "name": "FM calling", "mode": "NFM", "scan": False},
                {"frequency_hz": 145_600_000, "name": "Repeater", "mode": "NFM", "scan": True}],
                "categories": [{"name": "Repeaters", "bookmarks": [2]}]})
            url = self.serve(store=Store(directory))    # the simulated band
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    self.open_menu(page, "bookmarks")
                    expect(page.locator(headings)).to_have_text(["Uncategorized", "Repeaters"])
                    expect(page.locator(counts)).to_have_text(["2", "1"])
                    expect(page.locator("#bm-list li.bm.in")).to_have_count(3)     # indented under their headings
                first.locator("#bm-new-category").click()
                field = first.locator('#bm-list input[data-field="cname"]')
                expect(field).to_be_focused()
                field.fill("Calling")
                field.press("Enter")
                for page in (first, second):
                    expect(page.locator(headings)).to_have_text(["Uncategorized", "Calling", "Repeaters"])
                expect(first.locator("#bm-new-category")).to_be_focused()
                first.locator("#bm-new-category").click()
                field.fill("repeaters")
                field.press("Enter")        # another category's name: the field stays, with the reason
                expect(field).to_have_attribute("aria-invalid", "true")
                expect(first.locator("#bm-note")).to_have_text("A category is already named repeaters.")
                field.press("Escape")
                expect(field).to_have_count(0)
                expect(first.locator("#bm-note")).to_be_hidden()

                dragged = first.locator("#bm-list button.item", has_text="FM calling")
                calling = first.locator("#bm-list li.cat[data-key]", has_text="Calling")
                dragged.drag_to(calling)
                expect(first.locator("#confirm-dialog")).to_be_visible()
                expect(first.locator("#confirm-text")).to_have_text('Move "FM calling" to "Calling"?')
                first.locator("#confirm-cancel").click()
                expect(first.locator("#confirm-dialog")).to_be_hidden()
                expect(second.locator(counts)).to_have_text(["2", "0", "1"])
                expect(first.locator("#freq")).to_have_attribute("aria-valuenow", "145600000")     # a drag does not tune
                dragged.drag_to(calling)
                first.locator("#confirm-ok").click()
                for page in (first, second):
                    expect(page.locator(counts)).to_have_text(["1", "1", "1"])

                box = first.get_by_role("checkbox", name="Scan the bookmarks of Calling", exact=True)
                expect(box).not_to_be_checked()
                box.check()
                expect(second.locator('#bm-list input[aria-label="Scan FM calling"]')).to_be_checked()
                expect(first.locator('#bm-list input[aria-label="Scan the bookmarks of Repeaters"]')).to_be_checked()

                first.get_by_role("button", name="Edit SSB calling", exact=True).click()
                first.locator('#bm-list select[data-field="category"]').select_option(label="Repeaters")
                for page in (first, second):
                    expect(page.locator(counts)).to_have_text(["0", "1", "2"])
                expect(first.locator("#bm-list li[data-editing]")).to_have_count(1)      # the row stays open
                first.locator(BOOKMARK_NAME).press("Escape")

                first.locator("#bm-select").click()
                expect(first.locator("#bm-select")).to_have_attribute("aria-pressed", "true")
                expect(first.locator("#bm-list button[data-edit]")).to_have_count(0)
                first.get_by_role("checkbox", name="Select SSB calling", exact=True).check()
                first.get_by_role("checkbox", name="Select Repeater", exact=True).check()
                expect(first.locator("#bm-selected")).to_have_text("2 selected")
                first.locator("#bm-move-to").select_option(label="Calling")
                first.locator("#bm-move").click()
                for page in (first, second):
                    expect(page.locator(counts)).to_have_text(["0", "3", "0"])
                expect(first.locator("#bm-selected")).to_have_text("0 selected")
                first.locator("#bm-select-done").click()
                expect(first.locator("#bm-select-bar")).to_be_hidden()

                first.get_by_role("button", name="Calling, 3 bookmarks", exact=True).click()     # folds it here only
                expect(first.locator("#bm-list .item")).to_have_count(0)
                expect(second.locator("#bm-list .item")).to_have_count(3)
                first.get_by_role("button", name="Calling, 3 bookmarks", exact=True).click()
                expect(first.locator("#bm-list .item")).to_have_count(3)

                first.get_by_role("button", name="Rename Calling", exact=True).click()
                expect(field).to_have_value("Calling")
                field.fill("Local")
                field.press("Enter")
                for page in (first, second):
                    expect(page.locator(headings)).to_have_text(["Uncategorized", "Local", "Repeaters"])
                first.get_by_role("button", name="Remove the category Local", exact=True).click()
                expect(first.locator("#confirm-text")).to_have_text(
                    'Remove the category "Local"? Its 3 bookmarks become uncategorized.')
                first.locator("#confirm-ok").click()
                for page in (first, second):
                    expect(page.locator(headings)).to_have_text(["Uncategorized", "Repeaters"])
                    expect(page.locator(counts)).to_have_text(["3", "0"])
                    expect(page.locator("#bm-list .item .name")).to_have_text(["SSB calling", "FM calling", "Repeater"])
                expect(first.locator("#bm-note")).to_be_hidden()

    def test_the_s_meter_sets_the_squelch_with_the_wheel_a_click_or_a_tap(self):
        # A notch of the wheel moves the threshold 1 dB, up raising it, and a
        # click or a tap on the bar sets it at that point of the meter's
        # scale, both within the threshold's range. Either turns the automatic
        # threshold off, the wheel starting from it. The squelch is shared.
        low, high = SQUELCH_RANGE
        for browser in BROWSERS:
            url = self.serve()      # a server for each browser, as the test changes the squelch
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                threshold, automatic = first.locator("#dm-sql"), first.locator("#dm-sql-auto")
                self.open_menu(first, "radio")
                expect(automatic).to_be_checked()
                expect(first.locator("#dm-sql-v")).to_have_text(re.compile(r"^-\d+ dB"))    # from the frames
                automatic.uncheck()
                threshold.fill(str(low + 5))    # a threshold by hand, far below the automatic one
                automatic.check()
                first.keyboard.press("Escape")      # the menu lies over the readout
                meter, bar = first.locator("#smeter"), first.locator("#smeter .bar")
                expect(meter).to_have_attribute("title", "Squelch: wheel or click")
                bar.hover()
                # The automatic threshold in use, where the S-meter marks it, on the centre of its dot: it
                # follows the noise.
                noise_based = S_ZERO + bar.locator(".sql").evaluate(
                    "(mark) => parseFloat(mark.style.left)") / 100 * (S_TOP - S_ZERO)
                first.mouse.wheel(0, -100)      # a notch up
                expect(automatic).not_to_be_checked()
                by_hand = int(threshold.input_value())
                half_dot = (S_TOP - S_ZERO) / 20 / 2
                # Whole dots: the ring on a dot's centre, the level lighting a whole number of them.
                ring, lit = meter.evaluate("""(meter) => [parseFloat(meter.querySelector('.sql').style.left),
                    parseFloat(meter.querySelector('.fill').style.clipPath.split(' ')[1])]""")
                self.assertAlmostEqual(ring / 5 % 1, 0.5, delta=0.01)
                self.assertEqual(lit % 5, 0)
                self.assertAlmostEqual(by_hand, noise_based + 1, delta=half_dot + 1.5)    # not from the threshold by hand
                first.mouse.wheel(0, -100)
                expect(threshold).to_have_value(str(by_hand + 1))
                first.mouse.wheel(0, 100)       # a notch down
                expect(threshold).to_have_value(str(by_hand))
                self.open_menu(second, "radio")
                expect(second.locator("#dm-sql-auto")).not_to_be_checked()
                expect(second.locator("#dm-sql")).to_have_value(str(by_hand))
                box = bar.bounding_box()
                bar.click(position={"x": box["width"] - 1, "y": box["height"] / 2})     # past the range's top
                expect(threshold).to_have_value(str(high))
                first.mouse.wheel(0, -100)
                first.mouse.wheel(0, 100)
                expect(threshold).to_have_value(str(high - 1))      # the notch up went nowhere
                bar.click(position={"x": box["width"] / 2, "y": box["height"] / 2})
                expect(threshold).to_have_value(MID_SCALE)
                self.open_menu(first, "radio")
                threshold.fill(str(low + 1))
                first.keyboard.press("Escape")
                bar.hover()
                first.mouse.wheel(0, 100)
                first.mouse.wheel(0, 100)
                first.mouse.wheel(0, -100)
                expect(threshold).to_have_value(str(low + 1))       # the second notch down went nowhere
                self.open_menu(first, "radio")
                automatic.check()
                first.keyboard.press("Escape")
                bar.click(position={"x": 1, "y": box["height"] / 2})
                expect(automatic).not_to_be_checked()
                expect(threshold).to_have_value(re.compile(rf"^({S_ZERO}|{S_ZERO + 1})$"))     # the scale's start
            with self.subTest(browser=browser, touch=True), self.interfaces(browser, url, 1, **PHONE) as [phone]:
                phone.keyboard.press("Escape")      # the menu lies over the readout
                bar = phone.locator("#smeter .bar")
                box = bar.bounding_box()
                bar.tap(position={"x": box["width"] / 2, "y": box["height"] / 2})
                self.open_menu(phone, "radio")
                expect(phone.locator("#dm-sql")).to_have_value(MID_SCALE)

    def test_keys_open_and_close_each_menu_and_the_icon_opens_the_last_one(self):
        # Keys 1 to 9 open the menus, in their order, or close the one that
        # shows, except in a field or with Ctrl, Alt or Meta. Escape, a click
        # outside the menu and its close button close it, and nothing behind
        # it takes that click. About shows the version that runs.
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                menu, title, icon = page.locator("#menu"), page.locator("#menu-title"), page.locator(MENU_BUTTON)
                for selector in REMOVED_CONTROLS:
                    expect(page.locator(selector)).to_have_count(0)
                expect(title).to_have_text("Receivers")     # which interfaces() opened
                expect(icon).to_have_attribute("aria-expanded", "true")
                for key, name in enumerate(MENUS, start=1):
                    page.keyboard.press(str(key))
                    expect(title).to_have_text(MENUS[name])
                    expect(page.locator("#menu section:not([hidden])")).to_have_attribute("data-menu", name)
                    expect(page.locator('#menu nav button[aria-current="true"]')).to_have_attribute("data-menu", name)
                expect(page.locator("#ab-version")).to_have_text(f"Radiolack {__version__}")
                page.keyboard.press("8")
                expect(page.locator('#menu section[data-menu="settings"]')).to_contain_text("1 to 9")
                page.keyboard.press("8")        # the menu that shows: closes it
                expect(menu).to_be_hidden()
                expect(icon).to_have_attribute("aria-expanded", "false")
                for key in ("Control+2", "Alt+2", "Meta+2"):
                    page.keyboard.press(key)
                    expect(menu).to_be_hidden()
                page.keyboard.press("2")
                expect(title).to_have_text("Bookmarks")
                page.locator("#bm-filter").click()
                page.keyboard.type("3")         # into the field
                expect(page.locator("#bm-filter")).to_have_value("3")
                expect(title).to_have_text("Bookmarks")
                page.keyboard.press("Escape")   # from the keyboard: the focus goes back to the icon
                expect(menu).to_be_hidden()
                expect(icon).to_be_focused()
                icon.click()                    # the last menu shown
                expect(title).to_have_text("Bookmarks")
                page.get_by_role("button", name="Close the menu", exact=True).click()
                expect(menu).to_be_hidden()
                expect(icon).not_to_be_focused()
                page.keyboard.press("3")
                expect(title).to_have_text("Scan")
                vfo = page.locator("#freq").get_attribute("aria-valuenow")
                box = page.locator("#specwrap").bounding_box()
                page.mouse.click(box["x"] + box["width"] * 0.9, box["y"] + box["height"] / 2)   # beside the menu
                expect(menu).to_be_hidden()
                expect(page.locator("#freq")).to_have_attribute("aria-valuenow", vfo)     # nothing tuned there

    def test_in_one_column_the_menu_shows_its_list_then_the_menu_chosen(self):
        # In a narrow window the icon opens the list of menus, a menu takes
        # the whole card, and its arrow goes back to the list.
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1, **NARROW) as [page]:
                nav, title = page.locator("#menu nav"), page.locator("#menu-title")
                back = page.get_by_role("button", name="Back to the menus", exact=True)
                expect(nav).to_be_hidden()      # the Receivers menu, alone
                back.click()
                expect(nav).to_be_visible()
                expect(title).to_be_hidden()
                expect(page.locator('#menu nav button[data-menu="receiver"]')).to_have_attribute("aria-current", "true")
                page.locator('#menu nav button[data-menu="scan"]').click()
                expect(nav).to_be_hidden()
                expect(title).to_have_text("Scan")
                page.keyboard.press("Escape")
                page.locator(MENU_BUTTON).click()   # the list again
                expect(nav).to_be_visible()
                page.keyboard.press("4")            # a key opens its menu
                expect(nav).to_be_hidden()
                expect(title).to_have_text("Record")
                back.click()
                page.set_viewport_size({"width": 1280, "height": 800})     # two columns: the list beside the last menu
                expect(nav).to_be_visible()
                expect(title).to_be_visible()
                expect(title).to_have_text("Record")
                expect(back).to_be_hidden()

    def test_preferences_are_kept_for_the_next_interfaces(self):
        for browser in BROWSERS:
            directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
            url = self.serve(store=Store(directory))    # no preference yet
            with self.subTest(browser=browser):
                with self.interfaces(browser, url, 1) as [page]:
                    self.open_menu(page, "settings")
                    expect(page.locator("#st-storage")).to_have_text(
                        f"Settings, bookmarks and history are saved in {Store(directory).location}.")
                    self.open_menu(page, "display")
                    page.locator("#wf-pal").select_option("gray")
                    page.locator("#ds-grid").uncheck()
                    page.wait_for_timeout(2 * PREFERENCES_SAVE_MS)
                with self.interfaces(browser, url, 1) as [page]:
                    expect(page.locator("#wf-pal")).to_have_value("gray")
                    expect(page.locator("#ds-grid")).not_to_be_checked()

    def test_every_interface_lists_the_signals_the_engine_finds(self):
        url = self.serve()      # the simulated band, whose beacons are always on the air
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    self.open_menu(page, "scan")     # on its Signals tab
                    expect(page.locator('#scan-tabs button[data-tab="signals"]')).to_have_attribute(
                        "aria-pressed", "true")
                    expect(page.locator("#pk-on")).to_be_checked()
                    expect(page.locator("#pk-body button[data-tune]").first).to_be_visible()
                frequency = first.locator("#pk-body button[data-tune]").first.get_attribute("data-tune")
                first.locator(f'#pk-body button[data-ignore="{frequency}"]').click()
                for page in (first, second):
                    expect(page.locator("#pk-excluded")).to_have_text("1 ignored frequency.")
                    expect(page.locator(f'#pk-body button[data-tune="{frequency}"]')).to_have_count(0)
                second.locator("#pk-restore").click()
                for page in (first, second):    # the engine's state after the restore still has detection on
                    expect(page.locator("#pk-restore")).to_be_hidden()
                second.locator("#pk-on").uncheck()
                for page in (first, second):
                    expect(page.locator("#pk-on")).not_to_be_checked()
                    expect(page.locator("#pk-body .empty")).to_have_text("Detection is off")
                first.locator("#pk-on").check()
                for page in (first, second):
                    expect(page.locator("#pk-body button[data-tune]").first).to_be_visible()
                expect(first.locator("#pk-note")).to_be_hidden()

    def test_the_signals_list_runs_by_frequency(self):
        # The engine sends the active signals first, the strongest first: on
        # the simulated band, the beacon at 144.465 MHz before the weaker one
        # at 144.415 MHz. Whatever order each list comes in, the rows run by
        # frequency, the lowest first.
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                self.open_menu(page, "scan")     # on its Signals tab
                tunes = page.locator("#pk-body button[data-tune]")
                expect(tunes.nth(1)).to_be_visible()      # two signals at least
                received = len(self.signals[page])
                for lists in range(received + 1, received + 4):
                    self.wait_for_signals(page, lists)
                    shown = [int(f) for f in tunes.evaluate_all("buttons => buttons.map((b) => b.dataset.tune)")]
                    self.assertEqual(shown, sorted(shown))

    def test_a_signal_pressed_while_a_new_list_comes_takes_the_click(self):
        # Each list rebuilds the Signals table: on the simulated band, about
        # every second, as the beacons' margins move. A list that comes
        # between the press and the release of a click waits until the click,
        # which reaches the button pressed.
        for browser in BROWSERS:
            url = self.serve()      # nothing ignored yet
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                self.open_menu(page, "scan")     # on its Signals tab
                ignore = page.locator("#pk-body button[data-ignore]").first
                expect(ignore).to_be_visible()
                point = self.press(page, ignore)
                # The signal of the button pressed, whichever list showed it.
                frequency = page.evaluate("([x, y]) => document.elementFromPoint(x, y).dataset.ignore", point)
                self.assertIsNotNone(frequency)
                self.wait_for_signals(page, len(self.signals[page]) + 2)    # one at least after the press
                page.mouse.up()
                expect(page.locator("#pk-excluded")).to_have_text("1 ignored frequency.")
                expect(page.locator(f'#pk-body button[data-tune="{frequency}"]')).to_have_count(0)

    def test_every_interface_follows_the_range_scan_over_the_current_window(self):
        url = self.serve()      # the simulated band, whose beacons are always on the air
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    self.open_menu(page, "scan")     # on its Signals tab
                    expect(page.locator("#pk-body button[data-tune]").first).to_be_visible()
                    page.locator('#scan-tabs button[data-tab="sweep"]').click()
                    # The simulated band does not tune: only a range within the current window scans.
                    expect(page.locator("#sw-state")).to_have_text(
                        "The source in use does not tune: choose a range within the current window.")
                    expect(page.locator("#sw-start")).to_be_disabled()
                    expect(page.locator("#sw-endless")).to_be_checked()
                    expect(page.locator("#sw-passes")).to_be_disabled()
                    expect(page.locator("#sw-listen")).not_to_be_checked()
                    expect(page.locator("#sig-listen")).to_be_disabled()
                    expect(page.locator(MENU_BUTTON)).not_to_have_class(SCANNING)
                first.locator("#sw-here").click()    # 145 MHz plus or minus 0.4 times 2.4 MS/s
                first.locator("#sw-listen").check()
                for page in (first, second):
                    expect(page.locator("#sw-from")).to_have_value("144.040")
                    expect(page.locator("#sw-to")).to_have_value("145.960")
                    expect(page.locator("#sw-listen")).to_be_checked()
                    expect(page.locator("#sig-listen")).to_be_enabled()
                    expect(page.locator("#sig-listen-v")).to_have_text("10 s")
                    expect(page.locator("#sw-state")).to_have_text("Stopped")
                    expect(page.locator("#ks-body")).to_have_text("No scan kept yet")
                first.locator("#sw-start").click()
                for page in (first, second):    # on a signal of the list, which marks it
                    expect(page.locator("#sw-state")).to_have_text(
                        re.compile(r"^Pass \d+, (checking|listening|waiting) \d+\.\d{4} MHz$"))
                    expect(page.locator("#sw-start")).to_have_text("Stop")
                    expect(page.locator("#sw-here")).to_be_disabled()
                    expect(page.locator(MENU_BUTTON)).to_have_class(SCANNING)     # the icon's dot, green
                    expect(page.locator("#status")).to_contain_text(f"{DOT} range scan")
                    page.locator('#scan-tabs button[data-tab="signals"]').click()
                    expect(page.locator("#pk-body tr.listening")).to_have_count(1)
                second.keyboard.press("ArrowRight")     # one step up: tuning by hand stops the scan
                for page in (first, second):
                    expect(page.locator("#pk-body tr.listening")).to_have_count(0)
                    page.locator('#scan-tabs button[data-tab="sweep"]').click()
                    expect(page.locator("#sw-state")).to_have_text("Stopped: the receiver was tuned by hand.")
                    expect(page.locator("#sw-start")).to_have_text("Start")
                    expect(page.locator(MENU_BUTTON)).not_to_have_class(SCANNING)
                    expect(page.locator("#status")).not_to_contain_text("range scan")
                first.locator("#sw-endless").uncheck()      # three passes, then it stops by itself
                for page in (first, second):
                    expect(page.locator("#sw-passes")).to_have_value("3")
                    expect(page.locator("#sw-passes")).to_be_enabled()
                first.locator("#sw-listen").uncheck()
                first.locator("#sw-start").click()
                for page in (first, second):
                    expect(page.locator("#sw-state")).to_have_text("Done: every pass set ran.")
                first.locator("#sw-listen").check()
                first.locator('#scan-tabs button[data-tab="signals"]').click()
                first.locator("#pk-on").uncheck()       # listening needs detection
                expect(second.locator("#sw-state")).to_have_text("Turn detection on to stop and listen.")
                expect(second.locator("#sw-start")).to_be_disabled()
                first.locator("#pk-on").check()
                expect(first.locator("#pk-note")).to_be_hidden()
                expect(second.locator("#sw-note")).to_be_hidden()

    def test_every_interface_lists_the_named_range_scans_kept(self):
        # The simulated band is never kept: the fake's carrier, at 145.010 MHz
        # on the air, lies within the receiver's current window around 145 MHz.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
            url = self.serve(RtlSdrSource("carrier", program=FAKE_RTL_TCP), store=Store(directory))
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    self.open_menu(page, "scan")
                    page.locator('#scan-tabs button[data-tab="sweep"]').click()
                    expect(page.locator("#ks-body")).to_have_text("No scan kept yet")
                    expect(page.locator("#ks-clear-all")).to_be_hidden()
                first.locator("#sw-here").click()
                first.locator("#sw-name").fill("Test scan")
                first.locator("#sw-start").click()
                expect(first.locator("#sw-name")).to_have_value("")     # for the next scan
                for page in (first, second):
                    expect(page.locator("#ks-body button[data-open]")).to_have_text(["Test scan"])
                    expect(page.locator("#ks-body tr")).to_contain_text(re.compile(r"MHz \S running"))
                    # The list follows the scan at most every 10 s.
                    expect(page.locator("#ks-body td").nth(1)).not_to_have_text("0", timeout=3 * TIMEOUT_MS)
                second.locator("#ks-body button[data-open]").click()
                expect(second.locator("#ks-list")).to_be_hidden()
                expect(second.locator("#ks-name")).to_have_value("Test scan")
                expect(second.locator("#ks-channels button[data-tune]").first).to_have_text(re.compile(r"^145\.0(09|10)"))
                expect(second.locator("#ks-delete")).to_be_hidden()     # the scan that runs stays
                first.locator("#sw-start").click()
                expect(second.locator("#ks-info")).to_contain_text(f"{DOT} Stopped")
                second.locator("#ks-name").fill("Carrier")
                second.locator("#ks-rename").click()
                expect(first.locator("#ks-body button[data-open]")).to_have_text(["Carrier"])
                deadline = time.monotonic() + TIMEOUT_MS / 1000     # the file follows, from a worker thread
                while [scan["name"] for scan in Store(directory).load(SCANS_FILE).get("scans", [])] != ["Carrier"]:
                    self.assertLess(time.monotonic(), deadline, "the new name did not reach scans.json")
                    time.sleep(0.05)
                second.locator("#ks-delete").click()
                expect(second.locator("#ks-delete")).to_have_text("Confirm: delete")
                second.locator("#ks-delete").click()
                for page in (first, second):
                    expect(page.locator("#ks-list")).to_be_visible()
                    expect(page.locator("#ks-body")).to_have_text("No scan kept yet")
                expect(second.locator("#ks-note")).to_be_hidden()

    def test_every_interface_follows_the_memory_scan_until_one_tunes_by_hand(self):
        for browser in BROWSERS:
            directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
            # A beacon of the simulated band, always on the air, and a bookmark outside the span.
            Store(directory).save(BOOKMARKS_FILE, {"bookmarks": [
                {"frequency_hz": 144_465_000, "name": "Beacon", "mode": "CW", "scan": True},
                {"frequency_hz": 433_500_000, "name": "Far away", "mode": "NFM", "scan": True}]})
            url = self.serve(store=Store(directory))
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    self.open_menu(page, "bookmarks")      # the scan watches the ticked ones
                    expect(page.locator("#bm-list li")).to_have_text(
                        [re.compile(r"^Beacon"), re.compile(r"^Far away.*outside the span")])
                    expect(page.locator("#mem-state")).to_have_text("Stopped")
                    expect(page.locator(MENU_BUTTON)).not_to_have_class(SCANNING)
                first.locator("#mem-start").click()
                for page in (first, second):
                    expect(page.locator("#mem-state")).to_have_text(re.compile(r"^(Listening|Waiting): Beacon$"))
                    expect(page.locator("#mem-start")).to_have_text("Stop the scan")
                    expect(page.locator(MENU_BUTTON)).to_have_class(SCANNING)     # the icon's dot, green
                    expect(page.locator("#m-mode")).to_have_text("CW")
                    expect(page.locator("#status")).to_contain_text(f"{DOT} memory scan")
                second.keyboard.press("ArrowRight")     # one step up: tuning by hand stops the scan
                for page in (first, second):
                    expect(page.locator("#mem-state")).to_have_text("Stopped: the receiver was tuned by hand.")
                    expect(page.locator("#mem-start")).to_have_text("Scan the ticked bookmarks")
                    expect(page.locator(MENU_BUTTON)).not_to_have_class(SCANNING)
                    expect(page.locator("#status")).not_to_contain_text("memory scan")
                expect(first.locator("#mem-note")).to_be_hidden()

    def test_every_interface_follows_the_memory_scan_across_windows_until_one_stops_it(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
            # The receiver starts on 145 MHz: a bookmark in its span, one far away, one beyond its reach.
            Store(directory).save(BOOKMARKS_FILE, {"bookmarks": [
                {"frequency_hz": 10_000_000, "name": "Low", "mode": "AM", "scan": True},
                {"frequency_hz": 145_500_000, "name": "Near", "mode": "NFM", "scan": True},
                {"frequency_hz": 433_500_000, "name": "Far", "mode": "NFM", "scan": True}]})
            url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP), store=Store(directory))
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text(f"RTL-SDR {DOT} 2.400 MS/s")
                home = first.locator("#src-center").input_value()
                for page in (first, second):
                    self.open_menu(page, "bookmarks")
                    expect(page.locator("#bm-list li")).to_have_text(
                        [re.compile(r"^Low.*out of reach"), re.compile(r"^Near[^·]*$"), re.compile(r"^Far[^·]*$")])
                    expect(page.locator("#mem-state")).to_have_text("Stopped")
                first.locator("#mem-start").click()
                for page in (first, second):    # Near and Far take a window each
                    expect(page.locator("#mem-state")).to_have_text("Watching 2 bookmarks, window 2 of 2")
                    expect(page.locator("#mem-start")).to_have_text("Stop the scan")
                    expect(page.locator("#status")).to_contain_text(f"{DOT} memory scan")
                second.locator("#mem-start").click()
                for page in (first, second):
                    expect(page.locator("#mem-state")).to_have_text("Stopped")
                    expect(page.locator("#mem-start")).to_have_text("Scan the ticked bookmarks")
                    expect(page.locator("#src-center")).to_have_value(home)     # the receiver came back
                expect(first.locator("#mem-note")).to_be_hidden()

    def test_every_interface_follows_the_sweep_until_one_stops_it(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP))
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text(f"RTL-SDR {DOT} 2.400 MS/s")
                home = first.locator("#src-center").input_value()
                for page in (first, second):
                    self.open_menu(page, "scan")
                    page.locator('#scan-tabs button[data-tab="sweep"]').click()
                    expect(page.locator("#sw-to")).to_have_value("440.000")
                    expect(page.locator("#sw-state")).to_have_text("Stopped")
                field = first.locator("#sw-from")
                field.fill("1240")      # above the range's end: the whole range moves
                field.press("Enter")
                for page in (first, second):
                    expect(page.locator("#sw-from")).to_have_value("1240.000")
                    expect(page.locator("#sw-to")).to_have_value("1250.000")
                first.locator("#sw-window").press("ArrowRight")
                for page in (first, second):
                    expect(page.locator("#sw-window-v")).to_have_text("0.75 s")
                first.locator("#sw-thr").press("ArrowRight")    # the Signals tab's threshold, shown here too
                for page in (first, second):
                    expect(page.locator("#sw-thr-v")).to_have_text("13 dB")
                    expect(page.locator("#pk-thr")).to_have_value("13")
                first.locator("#sw-start").click()
                for page in (first, second):     # 17 windows of 2.4 MHz, a quarter of the rate apart at most
                    expect(page.locator("#sw-state")).to_have_text(re.compile(r"^Pass 1, window ([2-9]|1\d) of 17$"))
                    expect(page.locator("#sw-start")).to_have_text("Stop")
                    expect(page.locator(MENU_BUTTON)).to_have_class(SCANNING)
                    expect(page.locator("#status")).to_contain_text(f"{DOT} range scan")
                second.locator("#sw-start").click()
                for page in (first, second):
                    expect(page.locator("#sw-state")).to_have_text("Stopped")
                    expect(page.locator("#sw-start")).to_have_text("Start")
                    expect(page.locator(MENU_BUTTON)).not_to_have_class(SCANNING)
                    expect(page.locator("#status")).not_to_contain_text("range scan")
                    expect(page.locator("#src-center")).to_have_value(home)     # the receiver came back
                expect(first.locator("#sw-note")).to_be_hidden()

    def test_the_history_tunes_bookmarks_and_clears_the_channels_kept(self):
        for browser in BROWSERS:
            directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
            heard = time.time()
            Store(directory).save(OBSERVATIONS_FILE, {"channels": [
                kept_channel(433_500_000, heard - 7200), kept_channel(145_500_000, heard - 600)]})
            url = self.serve(store=Store(directory))    # the simulated band, which is not recorded
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    self.open_menu(page, "scan")
                    page.locator('#scan-tabs button[data-tab="history"]').click()
                    # The latest heard first.
                    expect(page.locator("#hist-body button[data-tune]")).to_have_text(["145.5000", "433.5000"])
                    expect(page.locator("#hist-summary")).to_have_text(
                        "2 channels. The simulated band is not recorded.")
                expect(first.locator("#hist-body tr").first).to_contain_text("10 min ago")
                tune = first.locator('#hist-body button[data-tune="145500000"]')
                expect(tune).to_have_attribute("title", re.compile(
                    rf"^Listen {DOT} first heard .* most often from 12:00, on the engine's computer$"))
                tune.click()
                for page in (first, second):    # the VFO is shared
                    expect(page.locator("#freq")).to_have_attribute("aria-valuenow", "145500000")
                first.locator('#hist-body button[data-mark="145500000"]').click()
                expect(first.locator("#hist-note")).to_have_text(f"145.5000 MHz added to the bookmarks as {V40_NAME}.")
                expect(first.locator("#marks .mark")).to_have_text([V40_NAME])
                clear = first.locator('#hist-body button[data-clear="433500000"]')
                clear.click()       # a first press asks for a second one
                expect(clear).to_have_text("Confirm")
                clear.click()
                expect(first.locator("#hist-body button[data-tune]")).to_have_text(["145.5000"])
                expect(first.locator("#hist-note")).to_be_hidden()
                # The other interface sees the change once it asks again, as when its tab shows.
                second.locator('#scan-tabs button[data-tab="signals"]').click()
                second.locator('#scan-tabs button[data-tab="history"]').click()
                expect(second.locator("#hist-body button[data-tune]")).to_have_text(["145.5000"])
                clear_all = second.locator("#hist-clear-all")
                clear_all.click()
                expect(clear_all).to_have_text("Confirm: clear all")
                clear_all.click()
                expect(second.locator("#hist-body .empty")).to_have_text("No channel recorded yet")
                expect(second.locator("#hist-summary")).to_have_text("The simulated band is not recorded.")
                expect(clear_all).to_be_hidden()
                expect(second.locator("#hist-note")).to_be_hidden()

    def test_a_history_button_pressed_while_the_table_changes_takes_the_click(self):
        # A first press of Clear that no second one follows turns back into
        # Clear, which rebuilds the table: a button pressed meanwhile stays
        # until the click, which reaches it.
        for browser in BROWSERS:
            directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
            heard = time.time()
            Store(directory).save(OBSERVATIONS_FILE, {"channels": [
                kept_channel(433_500_000, heard - 7200), kept_channel(145_500_000, heard - 600)]})
            url = self.serve(store=Store(directory))
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                self.open_menu(page, "scan")
                page.locator('#scan-tabs button[data-tab="history"]').click()
                clear = page.locator('#hist-body button[data-clear="433500000"]')
                clear.click()
                expect(clear).to_have_text("Confirm")
                self.press(page, page.locator('#hist-body button[data-mark="145500000"]'))
                page.wait_for_timeout(HISTORY_CONFIRM_MS + 500)     # the Clear turns back meanwhile
                page.mouse.up()
                expect(page.locator("#hist-note")).to_have_text(f"145.5000 MHz added to the bookmarks as {V40_NAME}.")
                expect(clear).to_have_text("Clear")

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_every_interface_records_the_audio_and_lists_the_recordings(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "recordings"
            url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP), recordings=folder)    # the VFO on 145.6 MHz
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text(f"RTL-SDR {DOT} 2.400 MS/s")
                for page in (first, second):
                    self.open_menu(page, "record")
                    expect(page.locator("#rec-list .empty")).to_have_text("No recording yet")
                    expect(page.locator("#rec-summary")).to_contain_text(f"In {shown_path(folder)}, ")
                first.locator("#rec-audio").click()
                for page in (first, second):    # once the first audio made the file
                    expect(page.locator("#rec-state")).to_have_text(re.compile(
                        rf"^145\.600 MHz NFM {DOT} \d+:\d\d {DOT} [\d.]+ (B|KiB|MiB)$"))
                    expect(page.locator("#rec-audio")).to_have_text("Stop")
                    expect(page.locator(MENU_BUTTON)).to_have_class(RECORDING)
                    expect(page.locator("#status")).to_contain_text(f"{DOT} recording audio")
                    expect(page.locator("#rec-list li.rec .num")).to_have_text("Recording")
                second.locator("#rec-audio").click()
                for page in (first, second):
                    expect(page.locator("#rec-audio")).to_have_text("Record audio")
                    expect(page.locator(MENU_BUTTON)).not_to_have_class(RECORDING)
                    expect(page.locator("#status")).not_to_contain_text("recording")
                    expect(page.locator("#rec-list li.rec .name")).to_contain_text(["145.600 MHz NFM"])
                    expect(page.locator("#rec-list a.link")).to_have_text(["Download"])
                [recorded] = folder.iterdir()
                with first.expect_download() as downloading:
                    first.locator("#rec-list a.link").click()
                self.assertEqual(downloading.value.suggested_filename, recorded.name)
                downloaded = Path(downloading.value.path()).read_bytes()
                self.assertEqual((downloaded[:4], downloaded[8:12]), (b"RIFF", b"WAVE"))
                delete = first.locator("#rec-list button[data-del]")
                delete.click()      # a first press asks for a second one
                expect(delete).to_have_text("Confirm")
                delete.click()
                expect(first.locator("#rec-list .empty")).to_have_text("No recording yet")
                self.assertEqual(list(folder.iterdir()), [])
                # This computer's interfaces choose the folder, which must exist, in the Record menu.
                field, default = first.locator("#rec-folder"), first.locator("#rec-default")
                expect(field).to_have_value(shown_path(folder))
                expect(default).to_be_disabled()
                other, missing = folder.parent / "other", folder.parent / "missing"
                other.mkdir()
                field.fill(str(other))
                field.press("Enter")
                expect(field).to_have_value(shown_path(other))
                expect(default).to_be_enabled()
                field.fill(str(missing))
                field.press("Enter")
                expect(first.locator("#rec-folder-msg")).to_have_text(f"Refused: {shown_path(missing)} does not exist.")
                expect(field).to_have_value(shown_path(other))      # the folder in use
                default.click()
                expect(field).to_have_value(shown_path(folder))
                expect(first.locator("#rec-folder-msg")).to_be_empty()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_every_interface_records_the_raw_iq_with_the_audio_and_downloads_its_two_files(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "recordings"
            url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP), recordings=folder)    # on 145 MHz
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text(f"RTL-SDR {DOT} 2.400 MS/s")
                for page in (first, second):
                    self.open_menu(page, "record")
                    expect(page.locator("#rec-list .empty")).to_have_text("No recording yet")
                    expect(page.locator("#rec-iq-state")).to_be_empty()
                first.locator("#rec-iq").click()
                for page in (first, second):    # once the first samples made the files
                    expect(page.locator("#rec-iq-state")).to_have_text(re.compile(
                        rf"^145\.000 MHz {DOT} 2\.400 MS/s {DOT} \d+:\d\d {DOT} [\d.]+ (B|KiB|MiB|GiB)$"))
                    expect(page.locator("#rec-iq")).to_have_text("Stop")
                    expect(page.locator("#rec-audio")).to_have_text("Record audio")
                    expect(page.locator("#rec-state")).to_be_empty()
                    expect(page.locator(MENU_BUTTON)).to_have_class(RECORDING)
                    expect(page.locator("#status")).to_contain_text(f"{DOT} recording I/Q")
                    expect(page.locator("#rec-list li.rec .num")).to_have_text("Recording")
                second.locator("#rec-audio").click()    # both at once
                for page in (first, second):
                    expect(page.locator("#status")).to_contain_text(f"{DOT} recording audio and I/Q")
                    expect(page.locator("#rec-list li.rec .num")).to_have_text(["Recording", "Recording"])
                first.locator("#rec-audio").click()     # each stops on its own
                for page in (first, second):
                    expect(page.locator("#status")).to_contain_text(f"{DOT} recording I/Q")
                    expect(page.locator("#rec-iq")).to_have_text("Stop")
                second.locator("#rec-iq").click()
                iq_row = first.locator("#rec-list li.rec", has_text="I/Q")
                for page in (first, second):
                    expect(page.locator("#rec-iq")).to_have_text("Record I/Q")
                    expect(page.locator("#rec-iq-state")).to_be_empty()
                    expect(page.locator(MENU_BUTTON)).not_to_have_class(RECORDING)
                    expect(page.locator("#status")).not_to_contain_text("recording")
                    expect(page.locator("#rec-list li.rec", has_text="I/Q").locator(".name")).to_contain_text(
                        re.compile(rf"^145\.000 MHz I/Q.* {DOT} 2\.400 MS/s {DOT} "))
                    expect(page.locator("#rec-list li.rec", has_text="I/Q").locator("a.link")).to_have_text(
                        ["Data", "Metadata"])
                [data] = folder.glob("*.sigmf-data")
                with first.expect_download() as downloading:
                    iq_row.get_by_role("link", name="Data", exact=True).click()
                self.assertEqual(downloading.value.suggested_filename, data.name)
                downloaded = Path(downloading.value.path()).read_bytes()
                self.assertTrue(downloaded and len(downloaded) % 2 == 0)        # whole I/Q pairs
                self.assertEqual(downloaded, data.read_bytes()[:len(downloaded)])   # its thread may be closing it
                with first.expect_download() as downloading:
                    iq_row.get_by_role("link", name="Metadata", exact=True).click()
                self.assertEqual(downloading.value.suggested_filename, data.name.replace(".sigmf-data", ".sigmf-meta"))
                metadata = json.loads(Path(downloading.value.path()).read_text(encoding="ascii"))
                self.assertEqual((metadata["global"]["core:datatype"], metadata["global"]["core:sample_rate"]),
                                 ("cu8", 2_400_000))
                # Named after the centre asked, the samples labelled with the centre in use on the grid.
                self.assertEqual(metadata["captures"][0]["core:frequency"], in_use(145_000_000))
                delete = iq_row.locator("button[data-del]")
                delete.click()      # a first press asks for a second one
                expect(delete).to_have_text("Confirm")
                delete.click()
                expect(first.locator("#rec-list li.rec")).to_have_count(1)
                expect(first.locator("#rec-list li.rec .name")).to_contain_text("145.600 MHz NFM")    # the audio's
                self.assertEqual([path.suffix for path in folder.iterdir()], [".wav"])

    def test_the_simulated_band_is_not_recorded(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "recordings"
        url = self.serve(recordings=folder)
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                self.open_menu(page, "record")
                expect(page.locator("#rec-state")).to_have_text("The simulated band is not recorded.")
                expect(page.locator("#rec-audio")).to_be_disabled()
                expect(page.locator("#rec-iq")).to_be_disabled()
                expect(page.locator("#rec-iq-state")).to_be_empty()
                expect(page.locator("#rec-list .empty")).to_have_text("No recording yet")

    def test_a_recording_button_pressed_while_the_list_changes_takes_the_click(self):
        # A first press of Delete that no second one follows turns back into
        # Delete, which rebuilds the list: a button pressed meanwhile stays
        # until the click, which reaches it.
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "recordings"
        folder.mkdir()
        started = time.time()
        older = recording_name(started - 7200, 433_500_000.0, "AM")
        newer = recording_name(started - 600, 145_500_000.0, "NFM")
        for name in (older, newer):     # recorded before, without audio: the list needs no receiver
            (folder / name).write_bytes(wav_header(12_000, 0))
        url = self.serve(recordings=folder)
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                self.open_menu(page, "record")
                armed = page.locator(f'#rec-list button[data-del="{older}"]')
                pressed = page.locator(f'#rec-list button[data-del="{newer}"]')
                armed.click()
                expect(armed).to_have_text("Confirm")
                self.press(page, pressed)
                page.wait_for_timeout(RECORDINGS_CONFIRM_MS + 500)  # the Delete turns back meanwhile
                page.mouse.up()
                expect(pressed).to_have_text("Confirm")
                expect(armed).to_have_text("Delete")

    def test_remote_access_says_why_it_cannot_turn_on(self):
        url = self.serve()      # which finds no address on a local network
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                self.open_menu(page, "settings")
                expect(page.locator("#st-remote")).not_to_be_checked()
                expect(page.locator("#st-remote-client")).to_be_hidden()
                page.locator("#st-remote").click()
                expect(page.locator("#st-remote-msg")).to_have_text(
                    "This computer has no address on a local network: connect it to one, "
                    "then turn remote access on.")
                expect(page.locator("#st-remote")).not_to_be_checked()
                expect(page.locator("#st-remote-info")).to_be_hidden()
                expect(page.locator("#st-remote-devices")).to_have_text("No paired device")
                expect(page.locator("#status")).not_to_contain_text("remote access")

    def test_remote_access_stays_on_while_this_computer_has_no_address(self):
        self.enterContext(mock.patch("radiolack.server.ADDRESS_CHECK_S", 0.05))
        addresses: list[str] = []
        for browser in BROWSERS:
            addresses[:] = [LOOPBACK]
            url = self.serve(remote_addresses=lambda: list(addresses), host="radiolack-test")
            port = free_port()
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page], \
                    self.assertLogs("radiolack.server", "WARNING"):
                self.open_menu(page, "settings")
                page.locator("#st-remote-port").fill(str(port))
                page.locator("#st-remote-port").blur()
                page.locator("#st-remote").click()
                expect(page.locator("#st-remote-url")).to_have_text(f"https://{LOOPBACK}:{port}/")
                addresses.clear()
                expect(page.locator("#st-remote-msg")).to_have_text(
                    "This computer has no address on a local network for now: remote access "
                    "listens again once it has one.")
                expect(page.locator("#st-remote")).to_be_checked()
                expect(page.locator("#st-remote-url-field")).to_be_hidden()
                expect(page.locator("#st-remote-code")).to_have_text(re.compile(r"^[2-9A-Z]{4}-[2-9A-Z]{4}$"))
                addresses.append(LOOPBACK)
                expect(page.locator("#st-remote-url")).to_have_text(f"https://{LOOPBACK}:{port}/")
                expect(page.locator("#st-remote-url-field")).to_be_visible()
                expect(page.locator("#st-remote-msg")).to_be_empty()

    def test_a_device_pairs_with_the_code_then_shares_the_receiver_until_forgotten(self):
        for browser in BROWSERS:
            url = self.serve(remote_addresses=lambda: [LOOPBACK], host="radiolack-test")
            port = free_port()
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [computer]:
                self.open_menu(computer, "settings")
                computer.locator("#st-remote-port").fill(str(port))
                computer.locator("#st-remote-port").blur()
                computer.locator("#st-remote").click()
                expect(computer.locator("#st-remote-url")).to_have_text(f"https://{LOOPBACK}:{port}/")
                expect(computer.locator("#st-remote-urls")).to_have_text(f"Or: https://radiolack-test.local:{port}/")
                expect(computer.locator("#st-remote-code")).to_have_text(re.compile(r"^[2-9A-Z]{4}-[2-9A-Z]{4}$"))
                expect(computer.locator("#st-remote-port")).to_be_disabled()
                expect(computer.locator("#status")).to_contain_text("remote access on")
                code = computer.locator("#st-remote-code").inner_text()
                with self.remote_device(browser, allowed=(WRONG_CODE_REFUSAL,)) as device:
                    device.goto(f"https://{LOOPBACK}:{port}/")
                    expect(device.locator('a[href="certificate"]')).to_be_visible()
                    self.logo_box(device, 20)
                    device.locator("#pair-code").fill("ABCD-EFGH")
                    device.locator("#pair-submit").click()
                    expect(device.locator("#pair-msg")).to_have_text("Wrong code.")
                    device.locator("#pair-code").fill(code.lower())
                    device.locator("#pair-submit").click()
                    expect(device.locator("#status")).to_contain_text("MS/s")      # the interface, with frames
                    expect(device.locator("#status")).to_contain_text(REMOTE_FRAME_RATE)     # half the frames
                    self.open_menu(device, "settings")
                    expect(device.locator("#st-remote-client")).to_be_visible()
                    for section in ("#st-storage-section", "#st-remote-section"):
                        expect(device.locator(section)).to_be_hidden()
                    self.open_menu(device, "about")       # the version, without the updates or a report
                    expect(device.locator("#ab-remote-client")).to_be_visible()
                    expect(device.locator("#ab-version")).to_have_text(f"Radiolack {__version__}")
                    for section in ("#ab-update-section", "#ab-report-section"):
                        expect(device.locator(section)).to_be_hidden()
                    expect(device.locator("#ab-legal")).to_be_visible()
                    expect(device.locator("#status")).not_to_contain_text("remote access")
                    self.open_menu(device, "record")      # the recordings, not their folder
                    expect(device.locator("#rec-folder-section")).to_be_hidden()
                    # The device keeps its own settings when its page reloads, as Safari's often do.
                    self.open_menu(device, "display")
                    device.locator("#wf-pal").select_option("gray")
                    device.wait_for_timeout(2 * PREFERENCES_SAVE_MS)
                    device.reload()
                    expect(device.locator("#wf-pal")).to_have_value("gray")
                    expect(computer.locator("#st-remote-devices li.device")).to_contain_text("connected")
                    computer.locator("#st-remote-devices button[data-forget]").click()
                    expect(device.locator("#pair-form")).to_be_visible()    # reloaded: the pairing page again
                    expect(computer.locator("#st-remote-devices")).to_have_text("No paired device")
                computer.locator("#st-remote").click()
                expect(computer.locator("#st-remote-info")).to_be_hidden()
                expect(computer.locator("#st-remote-port")).to_be_enabled()
                computer.reload()       # this computer's interfaces keep their own settings
                expect(computer.locator("#status")).to_contain_text("fps")     # frames, which follow the preferences
                expect(computer.locator("#wf-pal")).to_have_value("classic")

    def test_a_paired_device_sees_lora_s_keys_by_name_alone(self):
        # LoRa's keys (plugins.md, pull request 7b): the computer adds one; a paired device lists its name and kind,
        # without a button, and says where keys are changed. The simulated band has no LoRa: the tab waits.
        for browser in BROWSERS:
            url = self.serve(remote_addresses=lambda: [LOOPBACK], host="radiolack-test")
            port = free_port()

            def settings(page: Page) -> Locator:
                page.locator("#plugin-chips .plugin-chip", has_text="LoRa").click()
                page.get_by_role("button", name="LoRa's settings").click()
                return page.locator("#pane-settings fieldset.lora-keys")
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [computer]:
                self.open_menu(computer, "settings")
                computer.locator("#st-remote-port").fill(str(port))
                computer.locator("#st-remote-port").blur()
                computer.locator("#st-remote").click()
                code = computer.locator("#st-remote-code")
                expect(code).to_have_text(re.compile(r"^[2-9A-Z]{4}-[2-9A-Z]{4}$"))
                shown_code = code.inner_text()
                self.open_menu(computer, "decode")
                line = computer.locator('#decode-list li[data-plugin="lora"]')
                line.get_by_role("switch", name="Run LoRa").click()
                expect(computer.locator("#pane-head")).to_contain_text("LoRa")
                computer.get_by_role("button", name="LoRa's settings").click()
                keys = computer.locator("#pane-settings fieldset.lora-keys")
                keys.get_by_role("button", name="Add a key…").click()
                keys.get_by_label("Channel name").fill("Boats")
                keys.get_by_label("Key", exact=True).fill(lora_modulator.MESH_KEY.hex())
                keys.get_by_role("button", name="Save").click()
                expect(keys.locator(".key > div")).to_have_text(["BoatsMeshtastic channel"])
                with self.remote_device(browser) as device:
                    device.goto(f"https://{LOOPBACK}:{port}/")
                    device.locator("#pair-code").fill(shown_code)
                    device.locator("#pair-submit").click()
                    expect(device.locator("#status")).to_contain_text("MS/s")
                    listed = settings(device)
                    expect(listed.locator(".key > div")).to_have_text(["BoatsMeshtastic channel"])
                    expect(listed.get_by_role("button")).to_have_count(0)
                    expect(listed).to_contain_text("Keys are added and removed on the computer that runs Radiolack.")
                    self.assertNotIn(lora_modulator.MESH_KEY.hex(), device.content())

    def test_a_device_button_pressed_while_remote_access_changes_takes_the_click(self):
        # Every state of remote access rebuilds the list of paired devices:
        # one that comes between the press and the release of Forget, such
        # as another interface's new port, waits until the click, which
        # forgets the device pressed.
        for browser in BROWSERS:
            directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
            access = RemoteAccess()
            access.pair("Phone")    # before this start: remote access stays off, listening nowhere
            Store(directory).save(REMOTE_FILE, access.stored())
            url = self.serve(store=Store(directory))
            port = free_port()
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    self.open_menu(page, "settings")
                self.press(first, first.get_by_role("button", name="Forget Phone", exact=True))
                second.locator("#st-remote-port").fill(str(port))
                second.locator("#st-remote-port").blur()
                expect(first.locator("#st-remote-port")).to_have_value(str(port))  # the state came during the press
                first.mouse.up()
                expect(first.locator("#st-remote-devices")).to_have_text("No paired device")

    def test_a_stream_refused_before_it_opened_asks_for_a_reload_instead_of_reloading(self):
        # As if the browser sent the session cookie with the page but not with
        # the stream: reloading would bring the same page back, again and again.
        # Every stream is refused before its hello, as remote access would.
        def refuse(socket) -> None:
            server = socket.connect_to_server()
            server.on_message(lambda _message: socket.close(code=4001, reason="This device is not paired."))

        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser):
                context = self.browsers[browser].new_context()
                self.addCleanup(context.close)
                errors: list[str] = []
                page = self.watched_page(context, browser, errors)
                page.route_web_socket(re.compile(r"/stream$"), refuse)
                loaded: list[str] = []
                page.on("request", lambda request: loaded.append(request.url)
                        if request.is_navigation_request() else None)
                page.goto(url)
                expect(page.locator("#status")).to_contain_text("This device is not paired: reload the page")
                self.assertEqual(loaded, [url])
                self.assertEqual(errors, [])

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_the_frequency_correction_takes_hundredths_and_is_shared(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP))
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text(f"RTL-SDR {DOT} 2.400 MS/s")
                expect(first.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                expect(first.locator("#src-address")).to_be_hidden()   # the source picks its own address
                field = first.locator("#src-ppm")
                for typed, shown in (("-2.6", "-2.60"), ("1.234", "1.23"), ("150", "100.00"), ("0", "0.00")):
                    field.fill(typed)
                    field.blur()        # the change applies when the field loses the focus
                    for page in (first, second):
                        expect(page.locator("#src-ppm")).to_have_value(shown)

    def test_calibrating_needs_a_receiver_with_a_frequency_correction(self):
        url = self.serve()      # the simulated band
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                expect(page.locator("#src-calibrate")).to_be_disabled()
                expect(page.locator("#src-calibrate-note")).to_have_text(
                    "The simulated band has no frequency correction to calibrate.")

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_a_calibration_brings_a_carrier_to_its_true_frequency(self):
        # The fake's carrier, at 145.010 MHz on the air, shows 465.5 Hz low
        # through its crystal, 3.21 ppm fast, once the check of the driver
        # labels the samples with the fake's computation, rtl-sdr 0.6.0's.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            # A server of its own, as the test changes what the next browser would start from.
            url = self.serve(RtlSdrSource("carrier", program=FAKE_RTL_TCP))
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                page.keyboard.press("Escape")       # the Receivers menu lies over the readout
                page.locator("#freq").dblclick()
                page.locator("#freq input").fill("145.0095")
                page.locator("#freq input").press("Enter")
                expect(page.locator("#freq")).to_have_attribute("aria-valuenow", "145009500")
                self.open_menu(page, "receiver")
                page.locator("#src-calibrate").click()
                dialog, true = page.locator("#calibrate-dialog"), page.locator("#calibrate-true")
                expect(dialog).to_be_visible()
                expect(true).to_have_value("145.010")       # the VFO, rounded to the kilohertz
                expect(page.locator("#calibrate-in-use")).to_have_text("0.00 ppm")
                driver = page.locator("#calibrate-driver")
                expect(driver).to_have_text("rtl-sdr up to 2.0.1, RTL-SDR Blog: identified, and saved with "
                                            "the receiver.", timeout=60_000)
                expect(page.locator("#calibrate-tuner")).to_be_hidden()
                expect(page.locator("#src-driver")).to_have_value("truncating")
                expect(page.locator("#calibrate-measured")).to_contain_text(
                    re.compile(rf"^145\.00953\d\d MHz {DOT} \d+ dB above the noise, "
                               r"46[45]\.\d Hz below its true frequency$"))
                expect(page.locator("#calibrate-correction")).to_have_text("3.21 ppm")
                apply = page.locator("#calibrate-apply")
                true.fill("146")                  # a typo, far beyond what a crystal is off
                expect(page.locator("#calibrate-note")).to_contain_text("beyond the -100 to 100 ppm")
                expect(apply).to_be_disabled()
                true.fill("145.012")              # 17 ppm: possible, but more than a drift
                expect(page.locator("#calibrate-note")).to_contain_text("more than a crystal drifts")
                expect(apply).to_be_enabled()
                true.fill("145.01")
                expect(page.locator("#calibrate-note")).to_have_text("")
                apply.click()
                expect(page.locator("#src-ppm")).to_have_value("3.21")
                expect(page.locator("#freq")).to_have_attribute("aria-valuenow", "145010000")
                expect(page.locator("#calibrate-in-use")).to_have_text("3.21 ppm")
                expect(page.locator("#calibrate-cancel")).to_have_text("Close")
                expect(page.locator("#calibrate-measured")).to_contain_text(
                    re.compile(r", 0\.\d Hz (above|below) its true frequency$"))
                page.locator("#calibrate-cancel").click()
                expect(dialog).to_be_hidden()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_a_calibration_on_the_stations_proposes_a_correction_for_every_interface(self):
        # The fake serves a carrier on every standard-frequency station
        # through a crystal 4.27 ppm slow; at 240 kS/s, direct sampling
        # reaches ten of them.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            # A server of its own, as the test changes what the next browser would start from.
            url = self.serve(RtlSdrSource("references", program=FAKE_RTL_TCP, sample_rate_hz=240_000.0, settle_s=0.1))
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                first.locator("#src-hf").select_option("q")
                expect(second.locator("#src-hf")).to_have_value("q")
                vfo = first.locator("#freq").get_attribute("aria-valuenow")
                first.locator("#src-calibrate").click()
                run, status = first.locator("#calibrate-run"), first.locator("#calibrate-run-status")
                expect(run).to_have_text("Calibrate on the stations")
                expect(first.locator("#calibrate-proposal")).to_have_text("—")
                run.click()
                expect(run).to_have_text("Stop")
                expect(status).to_contain_text(re.compile(r"^Station \d+ of 10: "))
                expect(first.locator("#calibrate-measured")).to_have_text(
                    "Measured once the calibration on the stations ends.")
                expect(second.locator("#src-calibrate-note")).to_have_text(
                    "Calibrating on the stations: the receiver and the VFO move until it ends.")
                expect(status).to_have_text(re.compile(r"^Done: \d+ of 10 stations received\.$"), timeout=120_000)
                expect(run).to_have_text("Calibrate on the stations")
                expect(first.locator("#calibrate-stations-body tr")).to_have_count(10)
                expect(first.locator("#freq")).to_have_attribute("aria-valuenow", vfo)      # the VFO came back
                expect(second.locator("#src-calibrate-note")).to_have_text("")
                proposal = re.compile(r"^-4\.(2[2-9]|3[0-2])")
                expect(first.locator("#calibrate-proposal")).to_have_text(proposal)
                expect(first.locator("#calibrate-run-note")).to_have_text(re.compile(r"^\d+ stations agree on it\.$"))
                first.locator("#calibrate-run-apply").click()
                for page in (first, second):
                    expect(page.locator("#src-ppm")).to_have_value(proposal)
                expect(first.locator("#calibrate-run-note")).to_have_text(
                    "This is the correction in use: nothing to change.")
                expect(first.locator("#calibrate-run-apply")).to_be_disabled()
                expect(first.locator("#calibrate-cancel")).to_have_text("Close")
                # The carrier is measured again after the change: once its answer has come, nothing in the
                # dialog moves under the click.
                expect(first.locator("#calibrate-measured")).to_contain_text("No steady carrier stands out")
                first.locator("#calibrate-cancel").click()
                expect(first.locator("#calibrate-dialog")).to_be_hidden()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_the_antenna_power_turns_on_with_a_second_press_and_off_with_one(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP))
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                power = first.locator("#src-power")
                expect(first.locator("#src-power-v")).to_have_text("off")
                expect(power).to_have_text("Turn on")
                power.click()
                expect(power).to_have_text("Confirm: 4.5 V on the antenna socket")
                expect(second.locator("#src-power-v")).to_have_text("off")     # nothing sent yet
                power.click()
                for page in (first, second):
                    expect(page.locator("#src-power-v")).to_have_text("on")
                    expect(page.locator("#src-power")).to_have_text("Turn off")
                second.locator("#src-power").click()                          # off at once
                for page in (first, second):
                    expect(page.locator("#src-power-v")).to_have_text("off")
                    expect(page.locator("#src-power")).to_have_text("Turn on")

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_wfm_says_it_needs_a_higher_sample_rate_than_the_lowest_ones(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP))
        note = "WFM needs a sample rate of 1.024 MS/s or more"
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text(f"RTL-SDR {DOT} 2.400 MS/s")
                first.locator("#src-rate").select_option("240000")
                for page in (first, second):
                    expect(page.locator("#status")).to_contain_text(f"RTL-SDR {DOT} 0.240 MS/s")
                    expect(page.locator("#status")).not_to_contain_text(note)
                self.open_menu(second, "radio")
                second.locator('#mode-group button[data-mode="WFM"]').click()
                for page in (first, second):
                    expect(page.locator("#m-mode")).to_have_text("WFM")     # the mode stays
                    expect(page.locator("#status")).to_contain_text(f"{note} {DOT} RTL-SDR {DOT} 0.240 MS/s")
                expect(second.locator("#dm-audio-note")).to_have_text(f"{note}.")
                first.locator("#src-rate").select_option("1024000")
                for page in (first, second):
                    expect(page.locator("#status")).to_contain_text(f"RTL-SDR {DOT} 1.024 MS/s")
                    expect(page.locator("#status")).not_to_contain_text(note)
                expect(second.locator("#dm-audio-note")).to_be_hidden()
                second.locator('#mode-group button[data-mode="NFM"]').click()
                first.locator("#src-rate").select_option("2400000")
                expect(second.locator("#status")).to_contain_text(f"RTL-SDR {DOT} 2.400 MS/s")

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_shortwave_samples_directly_below_the_tuner_without_gain_control(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP))
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                hf_input = first.locator("#src-hf")
                expect(hf_input).to_have_value("none")
                expect(first.locator("#src-hf-note")).to_contain_text("The tuner alone")
                expect(first.locator("#src-rtl-agc")).to_be_disabled()
                hf_input.select_option("q")
                for page in (first, second):
                    expect(page.locator("#src-hf")).to_have_value("q")
                    expect(page.locator("#src-hf-note")).to_contain_text("an RTL-SDR Blog V3")
                    expect(page.locator("#src-rtl-agc")).to_be_enabled()
                    expect(page.locator("#src-gain-note")).to_be_hidden()
                centre = first.locator("#src-center")
                centre.fill("7.1")
                centre.press("Enter")
                for page in (first, second):
                    expect(page.locator("#src-center")).to_have_value("7.100")
                    expect(page.locator("#src-gain-note")).to_have_text("Direct sampling: no gain control")
                    expect(page.locator("#src-gain")).to_be_disabled()
                    expect(page.locator("#src-agc")).to_be_disabled()
                    expect(page.locator("#src-hf-note")).to_contain_text(
                        "signals above and below 14.4 MHz mirror each other")
                first.locator("#src-rtl-agc").check()
                expect(second.locator("#src-rtl-agc")).to_be_checked()
                second.locator("#src-rtl-agc").uncheck()
                expect(first.locator("#src-rtl-agc")).not_to_be_checked()
                second.locator("#src-hf").select_option("none")     # the centre comes back within the tuner
                for page in (first, second):
                    expect(page.locator("#src-center")).to_have_value("24.000")
                    expect(page.locator("#src-gain-note")).to_be_hidden()
                    expect(page.locator("#src-agc")).to_be_enabled()
                    expect(page.locator("#src-rtl-agc")).to_be_disabled()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_the_driver_s_computation_is_chosen_for_every_interface_and_labels_the_samples(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP))     # on 145 MHz, placed 2.5 kHz below
        truncated = round(r82xx.tuned_hz("truncating", 144_997_500, 2_400_000))
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                driver = first.locator("#src-driver")
                expect(driver).to_have_value("unknown")
                expect(driver).to_be_enabled()
                expect(first.locator("#src-driver-note")).to_contain_text("Calibrate identifies the driver")
                expect(first.locator("#src-center")).to_have_value("145.000")       # the centre asked
                expect(first.locator("#src-center-note")).to_have_text("In use: 144.9975 MHz, where the tuner sits.")
                driver.select_option("truncating")
                for page in (first, second):
                    expect(page.locator("#src-driver")).to_have_value("truncating")
                    expect(page.locator("#src-driver-note")).to_contain_text("the RTL-SDR Blog driver")
                    expect(page.locator("#src-center-note")).to_have_text(
                        f"In use: {mhz(truncated)} MHz, where the tuner sits.")
                self.assertIn({"type": "source", "driver_pll": "truncating"}, map(json.loads, self.sent[first]))
                second.locator("#src-driver").select_option("rounding")
                for page in (first, second):
                    expect(page.locator("#src-driver")).to_have_value("rounding")
                    expect(page.locator("#src-driver-note")).to_contain_text("rtl-sdr 2.0.2 and later")
                    expect(page.locator("#src-center-note")).to_have_text("In use: 144.9975 MHz, where the tuner sits.")
                second.locator("#src-driver").select_option("unknown")       # as each browser found it
                expect(first.locator("#src-driver")).to_have_value("unknown")

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_the_centre_field_moves_the_vfo_with_the_centre_asked_through_the_tuner_s_grid(self):
        # The tuner sits 2.5 kHz below 145 MHz, on its grid: the VFO keeps
        # its place from the centre asked, so it comes back where it was.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP))     # 2.4 MHz around 145 MHz, the VFO on 145.6
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#src-center-note")).to_have_text("In use: 144.9975 MHz, where the tuner sits.")
                freq, centre = page.locator("#freq"), page.locator("#src-center")
                expect(freq).to_have_attribute("aria-valuenow", "145600000")
                for asked, vfo in (("145.3", "145900000"), ("145", "145600000")):
                    centre.fill(asked)
                    centre.press("Enter")
                    expect(freq).to_have_attribute("aria-valuenow", vfo)

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_a_converter_moves_the_frequencies_shown_and_the_receiver_stays_where_it_is_tuned(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP))
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                converter, oscillator = first.locator("#src-converter"), first.locator("#src-converter-lo")
                expect(converter).to_have_value("none")
                expect(oscillator).to_have_value("125.000")
                expect(first.locator("#src-converter-note")).to_have_text("Nothing between the antenna and the receiver.")
                expect(first.locator("#src-converter-lo-note")).to_contain_text("such as 125 MHz or 9750 MHz")
                converter.select_option("up")
                for page in (first, second):
                    expect(page.locator("#src-converter")).to_have_value("up")
                    expect(page.locator("#src-center")).to_have_value("20.000")
                    expect(page.locator("#freq")).to_have_attribute("aria-valuenow", "20600000")    # the same signal
                    expect(page.locator("#src-converter-note")).to_contain_text("an upconverter")
                # Behind an upconverter of 9750 MHz, all the tuner reaches is below 0 Hz: refused, as it was.
                oscillator.fill("9750 MHz")
                oscillator.press("Enter")
                expect(first.locator("#src-note")).to_contain_text(
                    "Change refused: through this converter the receiver reaches nothing on the air from 1.2 MHz")
                expect(oscillator).to_have_value("125.000")
                converter.select_option("down")
                oscillator.fill("9750")
                oscillator.press("Enter")
                for page in (first, second):
                    expect(page.locator("#src-converter-lo")).to_have_value("9750.000")
                    expect(page.locator("#src-center")).to_have_value("9895.000")
                    expect(page.locator("#freq")).to_have_attribute("aria-valuenow", "9895600000")
                    expect(page.locator("#src-converter-note")).to_contain_text("13 to 18 V")
                second.locator("#src-converter").select_option("none")
                for page in (first, second):
                    expect(page.locator("#src-center")).to_have_value("145.000")
                    expect(page.locator("#freq")).to_have_attribute("aria-valuenow", "145600000")

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_the_receiver_list_switches_the_source_for_every_interface(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
        address = f"{LOOPBACK}:{free_port()}"     # the rtl_tcp server used last: nothing listens there
        Store(directory).save(SETTINGS_FILE, {"receivers": {"rtl_tcp": {"source": {"address": address}}}})
        # No receiver plugged in: the entry that opens the one used last, the first the first time.
        url = self.serve(sources=Sources(rtl_tcp_program=FAKE_RTL_TCP, usb_devices=directory.parent / "usb"),
                         store=Store(directory))
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                receiver = first.locator("#src-device")
                expect(receiver).to_be_enabled()
                expect(receiver).to_have_value("synthetic")
                expect(first.locator("#src-note")).to_contain_text("Choose a receiver with Change device.")
                expect(first.locator("#src-hf-field")).to_be_hidden()     # the simulated band has no shortwave
                expect(first.locator("#src-power-row")).to_be_hidden()    # nor antenna power
                expect(first.locator("#src-driver-field")).to_be_hidden()     # nor a tuner on a grid
                expect(first.locator("#src-center-note")).to_be_hidden()
                self.choose_device(first, "rtl_sdr")
                for page in (first, second):
                    expect(page.locator("#src-device")).to_have_value("rtl_sdr")
                    expect(page.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                    expect(page.locator("#src-hf-field")).to_be_visible()
                    expect(page.locator("#src-driver-field")).to_be_visible()
                self.choose_device(first, "rtl_tcp")
                for page in (first, second):
                    expect(page.locator("#status")).to_contain_text(
                        f"Waiting for rtl_tcp at {address}: connection refused\N{HORIZONTAL ELLIPSIS}")
                    expect(page.locator("#src-address")).to_have_value(address)
                self.choose_device(second, "synthetic")
                for page in (first, second):
                    expect(page.locator("#src-device")).to_have_value("synthetic")
                    expect(page.locator("#src-address")).to_be_hidden()
                # No SoapySDR device chosen yet: the entry shows the devices
                # to choose from, and switches nothing. Without the module
                # (tests/__init__.py hides it), the search says what brings it.
                self.choose_device(first, "soapy")
                expect(first.locator("#src-note")).to_have_text("Choose a SoapySDR device below, or give its arguments.")
                expect(first.locator("#src-device")).to_have_value("soapy")
                expect(first.locator("#src-soapy-note")).to_have_text(
                    "The SoapySDR Python module is not installed (on Debian and Ubuntu: python3-soapysdr).")
                expect(first.locator("#src-soapy")).to_be_disabled()
                expect(first.locator("#src-soapy-args")).to_be_enabled()
                expect(second.locator("#src-device")).to_have_value("synthetic")
                expect(second.locator("#src-soapy-field")).to_be_hidden()
                self.choose_device(first, "synthetic")
                expect(first.locator("#src-soapy-field")).to_be_hidden()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_the_receiver_list_shows_each_rtl_sdr_plugged_in_while_the_menu_shows(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        usb = directory / "usb"
        plug_usb_device(usb, "1-1", manufacturer="Realtek", product="RTL2838UHIDIR", serial="RTLSDR1")
        plug_usb_device(usb, "3-1.3", manufacturer="Nooelec", product="NESDR SMArt v5", serial="59196661")
        url = self.serve(sources=Sources(rtl_tcp_program=FAKE_RTL_TCP, usb_devices=usb),
                         store=Store(directory / "radiolack"))
        listed = ["Synthetic band (2 m)", "RTL-SDR · RTL2838UHIDIR · RTLSDR1", "RTL-SDR · NESDR SMArt v5 · 59196661",
                  "RTL-SDR · rtl_tcp", "SoapySDR device"]
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    expect(page.locator("#src-device option")).to_have_text(listed)
                    expect(page.locator("#src-device")).to_have_value("synthetic")
                self.choose_device(first, label="RTL-SDR · NESDR SMArt v5 · 59196661")
                for page in (first, second):
                    expect(page.locator("#src-device")).to_have_value("rtl_sdr:1")
                    expect(page.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                # Plugged in while the menu shows: listed within a few seconds; unplugged, gone.
                plug_usb_device(usb, "1-2", serial="00000001", drivers=("usbfs",))
                expect(second.locator("#src-device option").nth(2)).to_have_text(
                    "RTL-SDR · RTL2838UHIDIR · 00000001 · in use by another program")
                expect(second.locator("#src-device")).to_have_value("rtl_sdr:2")
                shutil.rmtree(usb / "1-2")
                expect(second.locator("#src-device option")).to_have_text(listed)
                # Nothing is read while the menu is closed.
                sent = len(self.sent[first])
                first.keyboard.press("Escape")
                expect(first.locator("#menu")).to_be_hidden()
                first.wait_for_timeout(2500)
                self.assertEqual(sum('"rtl_devices"' in message for message in self.sent[first][sent:]), 0)
                self.choose_device(second, "synthetic")
                expect(second.locator("#src-device")).to_have_value("synthetic")

    def test_a_receiver_added_in_the_receivers_menu_reads_its_own_device(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program and the radio's process import from
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        usb = directory / "usb"
        plug_usb_device(usb, "1-1", manufacturer="Realtek", product="RTL2838UHIDIR", serial="RTLSDR1")
        url = self.serve(sources=Sources(rtl_tcp_program=FAKE_RTL_TCP, usb_devices=usb),
                         store=Store(directory / "radiolack"))
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                for page in (first, second):
                    cards = page.locator("#radio-cards > li")
                    expect(cards).to_have_count(1)
                    expect(cards.first).to_have_attribute("aria-label", "Receiver 1")
                    expect(cards.first).to_contain_text("Synthetic band")
                    expect(cards.first.locator(".tag.here")).to_be_visible()
                    expect(page.locator("#receiver-title-text")).to_have_text(f"Receiver 1 {DOT} Synthetic band")
                    expect(page.locator("#radio-remove")).to_be_hidden()
                    expect(page.locator("#radio-chip")).to_be_hidden()
                expect(first.locator("#radio-add-detail")).to_have_text(f"1 more plugged in {DOT} up to 4")
                expect(first.locator("#radio-add-list")).to_be_hidden()
                first.locator("#radio-add").click()
                expect(first.locator("#radio-add-list button")).to_have_text(
                    [f"RTL-SDR {DOT} RTL2838UHIDIR {DOT} RTLSDR1", f"RTL-SDR {DOT} rtl_tcp"])
                first.locator("#radio-add-list button", has_text="RTLSDR1").click()
                # The first interface shows the new receiver, read in a process of its own; the other stays.
                expect(first.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                expect(first.locator("#radio-add-list")).to_be_hidden()
                labels = []
                for page in (first, second):
                    expect(page.locator("#radio-cards > li")).to_have_count(2)
                    labels.append(page.locator("#radio-cards > li").nth(1).get_attribute("aria-label"))
                self.assertEqual(labels[0], labels[1])
                added = labels[0].removeprefix("Receiver ")
                shown = first.locator("#radio-cards > li.shown")
                expect(shown).to_have_attribute("aria-label", labels[0])
                expect(shown.locator(".card-name")).to_have_text("RTL2838UHIDIR RTLSDR1")     # the name, then the serial
                expect(shown.locator(".state")).to_have_text(f"Receiving {DOT} 145.000 MHz")
                expect(first.locator("#receiver-title-text")).to_have_text(f"{labels[0]} {DOT} RTL2838UHIDIR")
                expect(first.locator("#radio-chip")).to_have_text(f"{added} RTL2838UHIDIR")
                expect(first.locator("#radio-remove")).to_be_enabled()
                expect(second.locator("#radio-cards > li.shown")).to_have_attribute("aria-label", "Receiver 1")
                expect(second.locator("#radio-chip")).to_have_text("1 Synthetic band")
                expect(second.locator("#src-device option").nth(1)).to_have_text(
                    f"RTL-SDR {DOT} RTL2838UHIDIR {DOT} RTLSDR1 {DOT} read by receiver {added}")
                expect(second.locator("#src-device option").nth(1)).to_be_disabled()
                expect(second.locator("#radio-remove")).to_be_visible()
                expect(second.locator("#radio-remove")).to_be_disabled()     # receiver 1 stays
                # A page loaded again shows again the receiver it showed. Its
                # device's name comes once the Receivers menu lists the
                # receivers plugged in: its kind's until then. The chip opens
                # the menu.
                first.wait_for_timeout(1500)    # the preferences are saved every second
                first.reload()
                expect(first.locator("#radio-chip")).to_have_text(f"{added} RTL-SDR")
                expect(first.locator("#menu")).to_be_hidden()
                first.locator("#radio-chip").click()
                expect(first.locator('#menu section[data-menu="receiver"]')).to_be_visible()
                expect(first.locator("#radio-chip")).to_have_text(f"{added} RTL2838UHIDIR")
                expect(first.locator("#radio-cards > li.shown")).to_have_attribute("aria-label", labels[0])
                # Show here moves an interface to another receiver, and back.
                # A name given to the device shows on every interface, in
                # place of the device's own; emptied, the device's own is back.
                # A card that is not shown gives its own centre frequency too.
                name = first.locator("#src-name")
                expect(name).to_have_attribute("placeholder", "RTL2838UHIDIR")
                name.fill("V3 ADS-B")
                name.press("Enter")
                expect(first.locator("#radio-chip")).to_have_text(f"{added} V3 ADS-B")
                expect(first.locator("#receiver-title-text")).to_have_text(f"{labels[0]} {DOT} V3 ADS-B")
                other = second.locator("#radio-cards > li").nth(1)
                expect(other.locator(".card-name")).to_have_text("V3 ADS-B RTLSDR1")
                expect(other.locator(".state")).to_have_text(f"Receiving {DOT} 145.000 MHz")
                expect(second.locator("#src-device option").nth(1)).to_have_text(
                    f"RTL-SDR {DOT} V3 ADS-B {DOT} RTLSDR1 {DOT} read by receiver {added}")
                name.fill("")
                name.press("Enter")
                expect(first.locator("#radio-chip")).to_have_text(f"{added} RTL2838UHIDIR")
                expect(other.locator(".card-name")).to_have_text("RTL2838UHIDIR RTLSDR1")
                second.get_by_role("button", name=f"Show receiver {added} here", exact=True).click()
                expect(second.locator("#radio-cards > li.shown")).to_have_attribute("aria-label", labels[0])
                expect(second.locator("#src-note")).to_contain_text("Rafael Micro R820T on this computer")
                second.get_by_role("button", name="Show receiver 1 here", exact=True).click()
                expect(second.locator("#radio-cards > li.shown")).to_have_attribute("aria-label", "Receiver 1")
                first.locator("#radio-remove").click()
                for page in (first, second):
                    expect(page.locator("#radio-cards > li")).to_have_count(1)
                    expect(page.locator("#radio-cards > li.shown")).to_have_attribute("aria-label", "Receiver 1")
                    expect(page.locator("#radio-chip")).to_be_hidden()

    def test_the_receiver_menu_searches_and_opens_soapysdr_devices(self):
        # Stand-in devices only: the search and the devices are the stand-in's.
        soapy = self.enterContext(stand_in_soapysdr())
        soapy.add("hackrf", serial="0001", label="HackRF One 0001", hardware="test-tuner")
        directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
        url = self.serve(sources=Sources(), store=Store(directory))
        searched = "hackrf, airspy, airspyhf, lime, bladerf and sdrplay"
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#src-device")).to_be_enabled()
                if browser == BROWSERS[0]:
                    self.assertEqual(soapy.searches, [])        # nothing searched before the part shows
                    self.choose_device(first, "soapy")
                    expect(first.locator("#src-soapy-note")).to_have_text(f"Searched: {searched}.")
                    self.assertEqual(soapy.searches, [{"driver": driver} for driver in LISTED_DRIVERS])
                    devices = first.locator("#src-soapy")
                    expect(devices.locator("option")).to_have_text(["Choose a device", "HackRF One 0001"])
                    # Arguments the engine refuses say why, as the source's refusals.
                    arguments = first.locator("#src-soapy-args")
                    arguments.fill("serial=0001")
                    arguments.press("Enter")
                    expect(first.locator("#src-note")).to_contain_text("Change refused: ")
                    expect(arguments).to_have_value("")
                    devices.select_option(label="HackRF One 0001")
                else:
                    self.choose_device(first, "synthetic")
                    expect(first.locator("#src-device")).to_have_value("synthetic")
                    self.choose_device(first, "soapy")      # the device chosen last, at once
                for page in (first, second):
                    expect(page.locator("#src-device")).to_have_value("soapy")
                    expect(page.locator("#src-note")).to_contain_text("test-tuner through SoapySDR, driver hackrf.")
                    expect(page.locator("#src-soapy")).to_have_value("0")
                    expect(page.locator("#src-soapy-args")).to_have_value("driver=hackrf,serial=0001")
                # Search again finds a device plugged in since, and leaves
                # the driver in use alone.
                soapy.add("airspy", serial=f"a{browser}", label=f"Airspy {browser}")
                count = len(soapy.searches)
                first.locator("#src-soapy-search").click()
                expect(first.locator("#src-soapy option").last).to_have_text(f"Airspy {browser}")
                expect(first.locator("#src-soapy-note")).to_have_text(f"Searched: {searched}.")
                expect(first.locator("#src-soapy-search")).to_be_enabled()
                self.assertEqual(soapy.searches[count:], [{"driver": driver} for driver in LISTED_DRIVERS if driver != "hackrf"])

    def test_the_rtl_tcp_server_address_changes_in_the_receiver_menu(self):
        # Nothing listens on these ports: the source waits, refused.
        url = self.serve(RtlTcpSource(LOOPBACK, free_port()))
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text("connection refused")
                field = first.locator("#src-address")
                expect(field).to_be_enabled()
                port = free_port()
                address = f"{LOOPBACK}:{port}"
                field.fill(str(port))           # a port alone: on this computer
                field.press("Enter")
                for page in (first, second):
                    expect(page.locator("#status")).to_contain_text(
                        f"Waiting for rtl_tcp at {address}: connection refused\N{HORIZONTAL ELLIPSIS}")
                    expect(page.locator("#src-address")).to_have_value(address)    # as the engine reads it
                expect(field).to_be_focused()
                # What the user is typing stays while another interface changes a setting.
                field.fill(f"{LOOPBACK}:")
                second.locator("#src-dc").uncheck()
                expect(first.locator("#src-dc")).not_to_be_checked()
                expect(field).to_have_value(f"{LOOPBACK}:")
                field.press("Enter")
                expect(first.locator("#src-note")).to_contain_text(
                    "Change refused: the port must be a whole number from 1 to 65535.")
                expect(field).to_have_value(address)        # the address in use, the field still focused
                expect(field).to_be_focused()
                expect(second.locator("#status")).to_contain_text(address)

    def test_a_receiver_reserved_for_a_plugin_tunes_nothing_until_its_card_releases_it(self):
        # ADS-B, started as --decode starts it, holds the fake receiver at
        # 1090 MHz: every interface shows it reserved, refuses what would
        # move it, naming the plugin, and lets it go from its card.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        server = LocalServer(source=RtlSdrSource("adsb", program=FAKE_RTL_TCP))
        server.start()
        self.addCleanup(server.stop)
        reserved = f"{DOT} reserved for ADS-B"
        for browser in BROWSERS:
            server.start_plugin("adsb")         # again after the previous browser's release
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 2) as [first, second]:
                for page in (first, second):
                    # Frames from 1090 MHz: until the first, the interface knows no span.
                    expect(page.locator("#status")).to_contain_text(re.compile(rf" {DOT} \d+ fps {reserved}$"))
                    expect(page.locator("#radio-cards .tag.held")).to_have_text("ADS-B")
                    expect(page.locator("#radio-cards button[data-release]")).to_have_text("Release")
                    expect(page.locator("#src-center")).to_be_disabled()
                    expect(page.locator("#src-rate")).to_be_disabled()
                    expect(page.locator("#src-change")).to_be_disabled()
                    expect(page.locator("#src-ppm")).to_be_enabled()      # the correction stays the user's
                    expect(page.locator("#src-note")).to_contain_text(
                        "Receiver 1 is reserved for ADS-B: release it to change its settings.")
                    expect(page.locator(MENU_BUTTON)).to_have_class(SCANNING)
                first.keyboard.press("Escape")      # the Receivers menu lies over the frequency
                # The lock's chip stands centred on the readout's line, level with the filter's width beside it:
                # the lock, its first item, has no baseline, which raised the chip above the others.
                chip = first.locator("#plugin-chips .plugin-chip.lock").bounding_box()
                width = first.locator("#m-bw").bounding_box()
                self.assertAlmostEqual(chip["y"] + chip["height"] / 2, width["y"] + width["height"] / 2, delta=1.5)
                first.locator("#freq").dblclick()
                first.locator("#freq input").fill("145.5")
                first.locator("#freq input").press("Enter")
                expect(first.locator("#status")).to_contain_text(
                    "Refused: receiver 1 is reserved for ADS-B; 145.500 MHz lies outside its span")
                expect(first.locator("#freq")).to_have_attribute("aria-valuenow", re.compile(r"^10(8[89]|9[01])\d{6}$"))
                # Released from the other interface's card, ADS-B runs on, waiting
                # once the receiver goes back where it was.
                second.locator("#radio-cards button[data-release]").click()
                for page in (first, second):
                    expect(page.locator("#status")).not_to_contain_text(reserved)
                    expect(page.locator("#radio-cards .tag.held")).to_have_count(0)
                    expect(page.locator("#radio-cards .tag.plugin")).to_have_text("ADS-B")
                    expect(page.locator("#src-center")).to_be_enabled()
                    expect(page.locator("#src-change")).to_be_enabled()

    def test_a_press_holds_while_the_interface_would_draw_again_under_it(self):
        # A control drawn again between its press and its release loses the press: Firefox and WebKit
        # send no click, WebKit no double click. The readout's digits, through a zoom between the presses
        # of a double click, and Decode's lines, as another plugin starts during a press, keep theirs.
        for browser in BROWSERS:
            server = LocalServer()
            server.start()
            self.addCleanup(server.stop)
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu lies over the readout
                box = page.locator("#freq .d").nth(4).bounding_box()
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                page.mouse.down()
                page.mouse.up()
                page.keyboard.press("-")            # a zoom, which writes the readout again
                page.mouse.down(click_count=2)
                page.keyboard.press("-")
                page.mouse.up(click_count=2)
                expect(page.locator("#freq input")).to_be_focused()
                page.keyboard.press("Escape")
                page.keyboard.press("5")
                start = page.get_by_role("switch", name="Run ADS-B")
                box = start.bounding_box()
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                page.mouse.down()
                server.start_plugin("aprs")
                expect(page.locator("#plugin-chips")).to_contain_text("APRS")     # its state came during the press
                page.mouse.up()
                # The click came: on the simulated band, which does not tune, its one choice starts it at once.
                expect(page.locator("#plugin-chips")).to_contain_text("ADS-B")
                page.keyboard.press("5")
                for name in ("Run ADS-B", "Run APRS"):
                    expect(page.locator("#decode-list").get_by_role("switch", name=name)).to_be_checked()

    def test_decode_starts_a_plugin_whose_tab_shows_its_results_and_settings_until_it_stops(self):
        # ADS-B, started from Decode on the fake receiver's sky, reserves it: every interface gets its
        # tab beside the spectrum, with the aircraft in a table, its settings over them, the lock's
        # chip under the frequency, and the handle once folded; Stop takes it all away.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        server = LocalServer(source=RtlSdrSource("adsb", program=FAKE_RTL_TCP))
        server.start()
        self.addCleanup(server.stop)
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 2) as [first, second]:
                for page in (first, second):
                    expect(page.locator("#pane")).to_be_hidden()      # no plugin runs: the spectrum fills the window
                first.keyboard.press("5")
                expect(first.locator("#menu-title")).to_have_text("Decode")
                line = first.locator('#decode-list li[data-plugin="adsb"]')
                expect(line.get_by_role("switch", name="Run ADS-B")).not_to_be_checked()
                expect(line.locator("svg.ico.lead")).to_be_visible()      # the decoder's icon (scoping.md, 2026-12-19)
                expect(line).to_contain_text("A whole receiver · 1090.000 MHz")
                line.get_by_role("switch", name="Run ADS-B").click()
                expect(line).to_contain_text("Reserved and set to 1090.000 MHz.")
                line.locator('button[data-action="start"]').click()
                expect(first.locator("#menu")).to_be_hidden()     # the results come to the front
                for page in (first, second):
                    expect(page.locator("#pane")).to_be_visible()
                    expect(page.locator('#pane-tabs [role="tab"]')).to_contain_text("ADS-B")
                    expect(page.locator("#pane-head")).to_contain_text("Running, reserved")
                    expect(page.locator("#plugin-chips .plugin-chip.lock")).to_have_text("ADS-B")
                    for flight in FLIGHTS:
                        expect(page.locator("#pane-body tbody")).to_contain_text(flight.callsign,
                                                                                timeout=CALLSIGN_WAIT_MS)
                    expect(page.locator('#pane-tabs [role="tab"] .count')).to_have_text(str(len(FLIGHTS)))
                # The lock's card says what the reservation holds.
                first.locator("#plugin-chips .lock").click()
                expect(first.locator("#plugin-card")).to_contain_text("ADS-B holds receiver 1 at 1090.000 MHz")
                first.keyboard.press("Escape")
                expect(first.locator("#plugin-card")).to_be_hidden()
                # A setting changed in one tab shows in the other's.
                second.get_by_role("button", name="ADS-B's settings").click()
                correct = second.get_by_label("Correct one bit")
                was = correct.is_checked()
                correct.set_checked(not was)
                first.get_by_role("button", name="ADS-B's settings").click()
                expect(first.get_by_label("Correct one bit")).to_be_checked(checked=not was)
                expect(second.get_by_label("Correct one bit")).to_be_checked(checked=not was)
                # The sample rate that it holds the receiver at moves the receiver at once, still reserved.
                second.get_by_label("Sample rate when reserved").select_option("3.2")
                for page in (first, second):
                    expect(page.get_by_label("Sample rate when reserved")).to_have_value("3.2")
                    expect(page.locator("#pane-head")).to_contain_text("Running, reserved")
                    expect(page.locator("#pane-head")).to_contain_text("1090.000 MHz · 3.2 MS/s")
                second.get_by_label("Sample rate when reserved").select_option("2.4")
                for page in (first, second):
                    expect(page.locator("#pane-head")).to_contain_text("1090.000 MHz · 2.4 MS/s")
                # Folded under the speaker, the pane counts the results and comes back.
                first.get_by_role("button", name="Fold the decoders under the speaker").click()
                expect(first.locator("#pane")).to_be_hidden()
                handle = first.locator("#pane-handle")
                expect(handle).to_have_text(str(len(FLIGHTS)))
                handle.click()
                expect(first.locator("#pane")).to_be_visible()
                # Stop, in the tab's head, takes the tab and the reservation away everywhere.
                second.get_by_role("button", name="Stop ADS-B").click()
                for page in (first, second):
                    expect(page.locator("#pane")).to_be_hidden()
                    expect(page.locator("#plugin-chips .plugin-chip")).to_have_count(0)
                    expect(page.locator("#status")).not_to_contain_text("reserved for ADS-B")

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_sstv_s_tab_shows_the_image_being_received_then_its_gallery_saves_and_downloads(self):
        # SSTV on the fake receiver's test pictures (plugins.md, SSTV's tab): the image being received comes
        # row by row with Live, the tuning indicator under it, and, once it ends, the gallery's first image,
        # which a press shows large, and stays there, with Save, which writes it into the recordings folder,
        # and Download, which gives it under the same name; Gallery | Journal at the foot.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        self.enterContext(mock.patch.dict(os.environ, {"FAKE_RTL_TCP_SSTV_MODE": "Robot B&W 8"}))
        for browser in BROWSERS:
            folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
            # A rate at which the fake keeps pace with the wall clock.
            url = self.serve(RtlSdrSource("sstv", program=FAKE_RTL_TCP, centre_hz=145_500_000,
                                          sample_rate_hz=1_024_000), recordings=folder)
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                first.keyboard.press("Escape")      # the Receivers menu lies over the frequency
                first.locator("#freq").dblclick()
                first.locator("#freq input").fill("145.8")
                first.locator("#freq input").press("Enter")
                first.keyboard.press("5")
                # Its one choice, the VFO's audio, reserves nothing: the switch starts it at once.
                first.locator('#decode-list li[data-plugin="sstv"]').get_by_role("switch", name="Run SSTV").click()
                expect(first.locator("#menu")).to_be_hidden()
                for page in (first, second):
                    expect(page.locator("#pane")).to_be_visible()
                    tab = page.locator("#pane-body .images-tab")
                    expect(tab.locator(".images-label.live")).to_have_text("Live", timeout=SSTV_WAIT_MS)
                    expect(tab.locator(".images-live")).to_be_visible()
                    # An interface that starts SSTV during an image finds that one by its sync pulses, and
                    # the next one by its VIS.
                    expect(tab.locator(".images-info")).to_contain_text("Receiving Robot B&W 8, by its VIS",
                                                                        timeout=SSTV_WAIT_MS)
                    expect(tab.locator(".images-tune")).to_be_visible()
                    expect(tab.get_by_role("button", name="Show the image being received, Robot B&W 8")).to_be_visible()
                    expect(tab.get_by_role("button", name=re.compile(r"^Gallery \(\d+\)$"))).to_have_attribute("aria-pressed", "true")
                    # Once it ends, the gallery's first image, its PNG file asked for and shown.
                    ended = tab.get_by_role("button", name=re.compile(r"^Robot B&W 8, \d\d:\d\d UTC$"))
                    expect(ended.first).to_be_visible(timeout=SSTV_WAIT_MS)
                    expect(ended.first.locator("img")).to_have_attribute("src", re.compile(r"^blob:"))
                    expect(page.locator('#pane-tabs [role="tab"] .count')).not_to_have_text("0")
                tab = first.locator("#pane-body .images-tab")
                tab.get_by_role("button", name=re.compile(r"^Robot B&W 8, \d\d:\d\d UTC$")).last.click()
                number = tab.locator('.images-item[aria-pressed="true"]').get_attribute("data-number")
                chosen = tab.locator(f'.images-item[data-number="{number}"]')
                expect(chosen).to_have_attribute("aria-pressed", "true")
                expect(tab.locator(".images-picture")).to_be_visible()
                expect(tab.locator(".images-info")).to_contain_text("Robot B&W 8 160 × 120")
                expect(tab.locator(".images-info")).to_contain_text("145.800 MHz NFM")
                # The image chosen stays while the next comes; Live brings the image being received back.
                expect(tab.locator(".images-tools").get_by_role("button", name="Live")).to_be_visible(
                    timeout=SSTV_WAIT_MS)
                expect(chosen).to_have_attribute("aria-pressed", "true")
                download = tab.locator(".images-tools a", has_text="Download")
                name = download.get_attribute("download")
                self.assertRegex(name, r"^\d{4}-\d\d-\d\d_\d\d-\d\d-\d\dZ_sstv_robotbw8\.png$")
                with first.expect_download() as downloading:
                    download.click()
                self.assertEqual(downloading.value.suggested_filename, name)
                self.assertEqual(Path(downloading.value.path()).read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
                tab.locator(".images-tools").get_by_role("button", name="Save").click()
                expect(tab.locator(".images-tools .tag.saved")).to_have_text("Saved")
                expect(chosen.locator(".tag.saved")).to_have_text("Saved")
                self.assertEqual([path.name for path in folder.iterdir()], [name])
                # The journal at the foot, a line per image.
                tab.get_by_role("button", name="Journal").click()
                expect(tab.locator(".images-journal")).to_contain_text("Robot B&W 8, by its VIS, complete",
                                                                       timeout=SSTV_WAIT_MS)
                expect(tab.locator(".images-gallery")).to_be_hidden()
                # Live is there while an image is being received alone.
                tab.locator(".images-tools").get_by_role("button", name="Live").click(timeout=SSTV_WAIT_MS)
                expect(tab.locator(".images-label.live")).to_have_text("Live", timeout=SSTV_WAIT_MS)
                first.get_by_role("button", name="Stop SSTV").click()
                for page in (first, second):
                    expect(page.locator("#pane")).to_be_hidden()

    def test_the_weather_fax_s_charts_are_shifted_and_straightened_for_every_interface(self):
        # The weather fax on the fake receiver's short charts (plugins.md, The fax's tab), started by its suggestion
        # near its station: the chart being received, Adjust under it, a correction that the other interface gets,
        # kept once the chart ended, drawn as the file saved, and taken back by Reset.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
            source = RtlSdrSource("fax", program=FAKE_RTL_TCP, centre_hz=145_000_000, sample_rate_hz=1_024_000)
            source.configure({"hf_input": "q", "centre_hz": 7_974_000})
            url = self.serve(source, recordings=folder)
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                first.keyboard.press("Escape")      # the Receivers menu lies over the frequency
                first.locator("#freq").dblclick()
                first.locator("#freq input").fill("7.8781")
                first.locator("#freq input").press("Enter")
                first.locator("#plugin-chips .plugin-suggest", has_text="Decode Weather fax 7880").click()
                tabs = [page.locator("#pane-body .images-tab") for page in (first, second)]
                for page, tab in zip((first, second), tabs, strict=True):
                    expect(page.locator("#pane-slots")).to_contain_text("Hamburg, 7880 kHz (USB dial 7878.1)")
                    expect(tab.locator(".images-label.live")).to_have_text("Live", timeout=90_000)
                    expect(tab.locator(".images-info")).to_contain_text("Receiving")
                    expect(tab.locator(".images-tune")).to_be_visible()
                # The chart being received, corrected by the first interface for both.
                expect(tabs[0].locator(".images-adjust")).to_be_hidden()
                for tab in tabs:
                    tab.get_by_role("button", name="Adjust").click()
                    expect(tab.get_by_role("button", name="Reset")).to_be_disabled()
                tabs[0].get_by_role("button", name="Shift: to the right").click()
                expect(tabs[1].locator(".images-info")).to_contain_text("adjusted")
                expect(tabs[1].locator(".images-adjust output").first).to_have_text("+1")
                # A chart that ended, whichever it is: chosen, moved and straightened.
                item = tabs[0].locator(".images-item[data-number]").first
                expect(item).to_be_visible(timeout=90_000)
                number = item.get_attribute("data-number")
                tab, chosen = tabs[0], [tab.locator(f'.images-item[data-number="{number}"]') for tab in tabs]
                for one in chosen:
                    one.click()
                reset = tab.get_by_role("button", name="Reset")
                if reset.is_enabled():
                    reset.click()
                expect(tab.locator(".images-picture")).to_be_visible()
                tab.get_by_role("slider", name="Shift").fill("-120")
                tab.get_by_role("slider", name="Straighten").fill("300")
                for one in tabs:
                    expect(one.locator(".images-adjust output")).to_have_text(["\u2212120", "+300"])
                    expect(one.locator(".images-live")).to_be_visible()
                    expect(one.locator(".images-picture")).to_be_hidden()
                    expect(one.locator(".images-item[aria-pressed='true'] canvas")).to_be_visible()
                # The file that the engine saves holds what both draw.
                tab.locator(".images-tools").get_by_role("button", name="Save").click()
                expect(tab.locator(".images-tools .tag.saved")).to_have_text("Saved")
                [saved] = folder.iterdir()
                pixels = pngfile.decode(saved.read_bytes())
                drawn = """(canvas) => Array.from(canvas.getContext('2d').getImageData(0, 0, canvas.width,
                  canvas.height).data).filter((_, at) => at % 4 === 0)"""
                for one in tabs:
                    self.assertEqual(one.locator(".images-live").evaluate(drawn), pixels.reshape(-1).tolist())
                # A file's pixels, as the page reads them.
                read = """async (url) => {
                    const file = new Image();
                    file.src = url;
                    await file.decode();
                    const canvas = document.createElement('canvas');
                    [canvas.width, canvas.height] = [file.naturalWidth, file.naturalHeight];
                    const context = canvas.getContext('2d');
                    context.drawImage(file, 0, 0);
                    return Array.from(context.getImageData(0, 0, canvas.width, canvas.height).data)
                      .filter((_, at) => at % 4 === 0);
                  }"""
                received = first.evaluate(read, tab.locator(".images-picture").get_attribute("src"))
                self.assertNotEqual(received, pixels.reshape(-1).tolist())
                with first.expect_download() as downloading:
                    tab.locator(".images-tools").get_by_role("button", name="Download").click()
                self.assertEqual(downloading.value.suggested_filename, saved.name)
                # Read in a page of its own, whose policy lets a data URL in.
                downloaded = base64.b64encode(Path(downloading.value.path()).read_bytes()).decode()
                blank = first.context.new_page()
                self.assertEqual(blank.evaluate(read, f"data:image/png;base64,{downloaded}"),
                                 pixels.reshape(-1).tolist())
                blank.close()
                # At its own size, a pixel each, it scrolls; whole again, it does not.
                frame = tab.locator(".images-frame")
                tab.get_by_role("button", name="Full size").click()
                self.assertTrue(frame.evaluate("(frame) => frame.scrollWidth > frame.clientWidth"))
                tab.get_by_role("button", name="Fit", exact=True).click()
                self.assertFalse(frame.evaluate("(frame) => frame.scrollWidth > frame.clientWidth"))
                # Taken back, as received, and to be saved again.
                reset.click()
                for one in tabs:
                    expect(one.locator(".images-adjust output")).to_have_text(["0", "0"])
                    expect(one.locator(".images-picture")).to_be_visible()
                self.assertEqual(first.evaluate(read, tab.locator(".images-picture").get_attribute("src")), received)
                expect(tab.locator(".images-tools").get_by_role("button", name="Save")).to_be_visible()
                # The mouse moves the chart at its own size.
                tab.get_by_role("button", name="Full size").click()
                box = frame.bounding_box()
                first.mouse.move(box["x"] + 300, box["y"] + 20)
                first.mouse.down()
                first.mouse.move(box["x"] + 180, box["y"] + 20, steps=4)
                first.mouse.up()
                self.assertAlmostEqual(frame.evaluate("(frame) => frame.scrollLeft"), 120, delta=1)
                first.get_by_role("button", name="Stop Weather fax").click()
                expect(first.locator("#pane")).to_be_hidden()

    def served_pass(self) -> Callable[[], tuple[str, Path]]:
        """What serves a Radiolack whose recordings folder holds a channel recording of the LRPT test modulator's
        pass, for Meteor-M's plugin: its address and that folder. The pass's satellite is listed with its elements,
        and the antenna's position is set, so that the pass is placed; its coastlines and borders are a meridian
        through that position, at sea."""
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        # Short chunks for the demodulator, as test_meteor's: a few seconds' pass decodes in a few seconds.
        self.enterContext(mock.patch.object(lrpt_demod, "CHUNK_S", 0.15))
        self.enterContext(mock.patch.object(lrpt_demod, "WARMUP_S", 0.1))
        latitude, longitude = satellite_sky.POSITION
        meridian = np.linspace(latitude - 1, latitude + 1, 201)
        self.enterContext(mock.patch.object(swath, "map_lines", return_value=swath.MapLines(
            meridian, np.full(201, longitude), np.array([0]))))
        passing = lrpt_modulator.Pass(seconds=6, level_db=8, seed=5)
        samples = passing.samples(0, passing.length()).astype("<c8")
        rate_hz = lrpt_modulator.CHANNEL_RATE_HZ
        # 2026-12-06 14:00:00 UTC: the test modulator's packets say 10:00:00, whole hours apart.
        started = 1_796_565_600.0
        satellite = checked_satellite({**satellite_sky.weather_entry(), "name": "Meteor-M N9-9"})
        kept = Kept()
        kept.take([satellite_sky.overhead(started + 3)], "file", [satellite.number], started)

        def serve() -> tuple[str, Path]:
            folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
            directory = self.enterContext(tempfile.TemporaryDirectory())
            store = Store(directory)
            store.save(SATELLITES_FILE, {"satellites": [satellite.stored()]})
            store.save(ELEMENTS_FILE, {"elements": kept.stored()})
            store.save(SETTINGS_FILE, {"antenna_position": {"latitude": latitude, "longitude": longitude}})
            recording = ChannelRecording(folder, started, "meteor", 137_900_000.0, rate_hz, hardware="a test",
                                         make_folder=False, report=lambda recording, event, value: None)
            recording.start()
            second = round(rate_hz)
            for at in range(0, len(samples), second):
                self.assertTrue(recording.write(samples[at:at + second].tobytes(), 137_900_000.0,
                                                started + (at + second) / rate_hz, at > 0, None))
            recording.stop()
            self.assertTrue(recording.join(10.0))
            url = self.serve(RtlSdrSource("meteor", program=FAKE_RTL_TCP, centre_hz=137_500_000,
                                          sample_rate_hz=1_024_000), store=store, recordings=folder)
            return url, folder
        return serve

    def until(self, page: Page, condition: Callable[[], object]) -> None:
        """Wait, the page running meanwhile, until a condition on what the test noted holds."""
        for _ in range(200):
            if condition():
                return
            page.wait_for_timeout(50)
        self.fail("what the test waits for did not come")

    @staticmethod
    def decode_the_recording(page: Page) -> None:
        """Meteor-M started from Decode on the one recording that it may decode."""
        page.keyboard.press("Escape")       # the Receivers menu
        page.keyboard.press("5")
        line = page.locator('#decode-list li[data-plugin="meteor"]')
        line.get_by_role("switch", name="Run Meteor-M").click()
        line.get_by_role("button", name="On a recording…").click()
        line.get_by_role("button", name="Decode the recording of", exact=False).first.click()
        expect(page.locator("#pane")).to_be_visible()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_meteor_m_s_tab_shows_a_pass_decoded_from_a_recording_in_each_of_its_views(self):
        # Meteor-M on a channel recording of the LRPT test modulator's pass (plugins.md, Meteor-M's tab):
        # once read whole and decoded, the gallery's pass shows large in its composite, with its info line,
        # saved, every view as a file of its own; a press on a channel shows that view, which Download gives
        # under the name that Save wrote; Passes | Journal at the foot. Its satellite listed with its elements
        # and the antenna's position, the pass is placed (pull request 5): its coastlines and borders, here a
        # meridian through the position at sea, drawn over every view while Borders is on, and over the
        # composite saved.
        serve = self.served_pass()
        for browser in BROWSERS:
            url, folder = serve()
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                self.decode_the_recording(page)
                tab = page.locator("#pane-body .images-tab")
                expect(tab.locator(".images-tune")).to_be_hidden()
                expect(tab.get_by_role("button", name=re.compile(r"^Passes \(\d+\)$"))).to_have_attribute(
                    "aria-pressed", "true")
                # A pass of a few seconds lacks lines: incomplete. Its satellite found by the sky.
                done = tab.get_by_role("button", name="N9-9, 6 Dec 14:00 UTC, incomplete, saved")
                expect(done).to_be_visible(timeout=SSTV_WAIT_MS)
                expect(done.locator("img")).to_have_attribute("src", re.compile(r"^blob:"))
                # The latest pass, large, in its composite, with its views under it.
                expect(tab.locator(".images-label")).to_have_text(
                    re.compile(r"^Meteor-M N9-9 · 6 Dec( 2026)? 14:00 UTC · Colour$"))
                expect(tab.locator(".images-picture")).to_be_visible()
                info = tab.locator(".images-info")
                expect(info).to_contain_text(re.compile(r"pass of 6 Dec( 2026)? 14:00 UTC"))
                expect(info).to_contain_text("72k")
                expect(info).to_contain_text("channels 1, 2, 3")
                expect(info).not_to_contain_text("Not placed")
                expect(tab.locator(".images-tools .tag.saved")).to_have_text("Saved")
                views = tab.get_by_role("group", name="View")
                expect(views.get_by_role("button")).to_have_text(["Colour", "1", "2", "3"])
                expect(views.get_by_role("button", name="Colour")).to_have_attribute("aria-pressed", "true")
                # Its coastlines and borders over it, Borders on as the setting is.
                borders = tab.get_by_role("button", name="Borders")
                expect(borders).to_have_attribute("aria-pressed", "true")
                overlay = tab.locator(".images-overlay")
                expect(overlay).to_be_visible()
                expect(overlay).to_have_attribute("width", "1568")
                colour = tab.locator(".images-picture").get_attribute("src")
                views.get_by_role("button", name="Channel 2").click()
                expect(views.get_by_role("button", name="Channel 2")).to_have_attribute("aria-pressed", "true")
                expect(tab.locator(".images-label")).to_have_text(
                    re.compile(r"^Meteor-M N9-9 · 6 Dec( 2026)? 14:00 UTC · Channel 2$"))
                expect(tab.locator(".images-picture")).not_to_have_attribute("src", colour)
                expect(tab.locator(".images-picture")).to_have_attribute("src", re.compile(r"^blob:"))
                expect(overlay).to_be_visible()
                borders.click()
                expect(borders).to_have_attribute("aria-pressed", "false")
                expect(overlay).to_be_hidden()
                borders.click()
                expect(overlay).to_be_visible()
                # The pass on its map (pull request 6): Map in place of the image, the composite laid on the map
                # over the position at sea, which the view fits; Image brings the image back.
                shows = tab.get_by_role("group", name="Image or map")
                shows.get_by_role("button", name="Map").click()
                expect(shows.get_by_role("button", name="Map")).to_have_attribute("aria-pressed", "true")
                expect(tab.locator(".images-viewer")).to_be_hidden()
                map_canvas = tab.locator(".images-map .map canvas")
                expect(map_canvas).to_be_visible()
                page.wait_for_function("""() => {
                    const canvas = document.querySelector('.images-map .map canvas');
                    if (!canvas || !canvas.width) return false;
                    const g = canvas.getContext('2d');
                    const [r, gr, b, a] = g.getImageData(canvas.width / 2, canvas.height / 2, 1, 1).data;
                    return a > 200 && r + gr + b > 0;
                }""", timeout=10_000)
                shows.get_by_role("button", name="Image").click()
                expect(tab.locator(".images-viewer")).to_be_visible()
                expect(tab.locator(".images-map").first).to_be_hidden()
                # Over the whole window, the map beside the image, without the switch.
                page.get_by_role("button", name="The whole window for the decoders").click()
                expect(shows).to_be_hidden()
                expect(tab.locator(".images-viewer")).to_be_visible()
                expect(tab.locator(".images-side-map .map")).to_be_visible()
                page.get_by_role("button", name="Share the window with the spectrum").click()
                expect(shows).to_be_visible()
                # One view at a time, a phone's: Image | Map still, the map in place of the image.
                size = page.viewport_size
                page.set_viewport_size({"width": 390, "height": 844})
                expect(shows).to_be_visible()
                shows.get_by_role("button", name="Map").click()
                expect(tab.locator(".images-map .map canvas").first).to_be_visible()
                expect(tab.locator(".images-viewer")).to_be_hidden()
                # A thumbnail's day, time, satellite and highest elevation fit on one line, at their longest.
                self.assertEqual(1, page.evaluate("""() => {
                    const caption = document.querySelector('.images-gallery .images-item[data-number] .images-caption');
                    const longest = caption.cloneNode();
                    longest.replaceChildren(...['28 Aug 20:48', 'N2-4', '88°'].map((words) => {
                        const span = document.createElement('span');
                        span.textContent = words;
                        return span;
                    }));
                    caption.after(longest);
                    const lines = new Set([...longest.children].map((span) => span.offsetTop)).size;
                    longest.remove();
                    return lines;
                }"""))
                shows.get_by_role("button", name="Image").click()
                expect(tab.locator(".images-viewer")).to_be_visible()
                page.set_viewport_size(size)
                download = tab.locator(".images-tools a", has_text="Download")
                expect(download).to_have_attribute("download", "2026-12-06_14-00-00Z_meteor_n99-ch2.png")
                with page.expect_download() as downloading:
                    download.click()
                self.assertEqual(downloading.value.suggested_filename, "2026-12-06_14-00-00Z_meteor_n99-ch2.png")
                self.assertEqual(Path(downloading.value.path()).read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
                # Saved as it ended, each view a file of its own, the name that Download gave among them; the
                # composite with its lines, in their colour, the channels without.
                saved = {view: folder / f"2026-12-06_14-00-00Z_meteor_n99-{view}.png"
                         for view in ("ch1", "ch2", "ch3", "colour")}
                self.assertEqual(sorted(path.name for path in folder.glob("*.png")),
                                 sorted(path.name for path in saved.values()))
                width, height, rows = png_pixels(saved["colour"].read_bytes())
                pixels = np.frombuffer(rows, np.uint8).reshape(height, width, 3)
                self.assertGreater(int(np.all(pixels == meteor.LINES_RGB, axis=2).sum()), height // 2)
                # The journal at the foot, a line per pass.
                tab.get_by_role("button", name="Journal").click()
                expect(tab.locator(".images-journal")).to_contain_text("72k, channels 1, 2, 3")
                expect(tab.locator(".images-gallery")).to_be_hidden()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_a_pass_s_files_come_by_http_and_through_the_stream_from_an_older_engine(self):
        # Its thumbnail first, then the image shown large, once, which the sound does not wait for (plugins.md,
        # Meteor-M's images over a slow link): the tab closed ends its download, shown again it is asked for again,
        # and another view of the pass ends it too. An engine older than these files gives no thumbnail: the same
        # interface then takes every file through the stream, as before.
        serve = self.served_pass()
        for browser in BROWSERS:
            url, _ = serve()
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                asked: list[str] = []
                ended: list[str] = []
                held: list[Route] = []
                page.on("request", lambda request, asked=asked: asked.append(request.url.rsplit("/", 1)[1])
                        if "/plugin-images/" in request.url else None)
                page.on("requestfailed", lambda request, ended=ended: ended.append(request.url.rsplit("/", 1)[1]))
                page.route(re.compile(r"/plugin-images/.*/image$"),
                           lambda route, _request, held=held: held.append(route))
                self.decode_the_recording(page)
                tab = page.locator("#pane-body .images-tab")
                expect(tab.locator(".images-item img")).to_have_attribute("src", re.compile(r"^blob:"),
                                                                          timeout=SSTV_WAIT_MS)
                expect(tab.locator(".images-viewer")).to_contain_text("Asking for the image…")
                self.until(page, lambda: held)
                self.assertEqual(asked, ["thumbnail", "image"])
                # The tab closed, then shown again.
                page.get_by_role("button", name="Fold the decoders under the speaker").click()
                expect(page.locator("#pane")).to_be_hidden()
                self.until(page, lambda: ended == ["image"])
                page.locator("#pane-handle").click()
                self.until(page, lambda: len(held) == 2)
                self.assertEqual(asked, ["thumbnail", "image", "image"])
                # Another view, whose file comes, then its lines; back to the composite, once it comes too.
                views = tab.get_by_role("group", name="View")
                views.get_by_role("button", name="Channel 1").click()
                expect(tab.locator(".images-picture")).to_have_attribute("src", re.compile(r"^blob:"))
                expect(tab.locator(".images-overlay")).to_be_visible()
                self.assertEqual((asked[3:], ended), (["ch1", "overlay"], ["image", "image"]))
                page.unroute(re.compile(r"/plugin-images/.*/image$"))
                channel = tab.locator(".images-picture").get_attribute("src")
                views.get_by_role("button", name="Colour").click()
                expect(tab.locator(".images-picture")).not_to_have_attribute("src", channel)
                expect(tab.locator(".images-picture")).to_be_visible()
                page.wait_for_timeout(1500)      # the results come again: nothing more is asked for
                self.assertEqual(asked[5:], ["image"])
                self.assertFalse([text for text in self.sent[page] if '"image"' in text and '"mesh"' not in text])
        self.enterContext(mock.patch.object(core, "_thumbnail", return_value=None))
        for browser in BROWSERS:
            url, _ = serve()
            with self.subTest(browser=browser, engine="older"), self.interfaces(browser, url, 1) as [page]:
                asked = []
                page.on("request", lambda request, asked=asked: asked.append(request.url)
                        if "/plugin-images/" in request.url else None)
                self.decode_the_recording(page)
                tab = page.locator("#pane-body .images-tab")
                expect(tab.locator(".images-item img")).to_have_attribute("src", re.compile(r"^blob:"),
                                                                          timeout=SSTV_WAIT_MS)
                expect(tab.locator(".images-picture")).to_have_attribute("src", re.compile(r"^blob:"))
                colour = tab.locator(".images-picture").get_attribute("src")
                tab.get_by_role("group", name="View").get_by_role("button", name="Channel 1").click()
                expect(tab.locator(".images-picture")).not_to_have_attribute("src", colour)
                expect(tab.locator(".images-picture")).to_be_visible()
                expect(tab.locator(".images-overlay")).to_be_visible()
                self.assertEqual(asked, [])

    def test_the_tabs_keep_their_place_and_stop_stops_the_tab_shown_alone(self):
        # APRS on receiver 1, then ADS-B on a receiver added: the tabs keep the order they opened in,
        # whichever receiver is shown, as a browser's do. Stop stops the plugin shown alone and shows
        # the next tab, on its receiver; the pane closes with the last.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program and the radio's process import from
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        usb = directory / "usb"
        plug_usb_device(usb, "1-1", manufacturer="Realtek", product="RTL2838UHIDIR", serial="RTLSDR1")
        server = LocalServer(sources=Sources(rtl_tcp_program=FAKE_RTL_TCP, usb_devices=usb),
                             store=Store(directory / "radiolack"))
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("aprs")
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                cards = page.locator("#radio-cards > li")
                page.locator("#radio-add").click()
                page.locator("#radio-add-list button", has_text="RTLSDR1").click()
                expect(cards).to_have_count(2)
                expect(page.locator("#radio-cards > li.shown")).not_to_have_attribute("aria-label", "Receiver 1")
                added = page.locator("#radio-cards > li.shown").get_attribute("aria-label").removeprefix("Receiver ")
                page.keyboard.press("Escape")
                page.keyboard.press("5")
                line = page.locator('#decode-list li[data-plugin="adsb"]')
                line.get_by_role("switch", name="Run ADS-B").click()
                line.locator(f'button[data-action="start"][data-radio="{added}"]').click()
                tabs = page.locator('#pane-tabs [role="tab"]')
                # The receiver added shown: its ADS-B after receiver 1's APRS, which opened first.
                expect(tabs).to_have_count(2)
                expect(tabs.nth(0)).to_contain_text("APRSReceiver 1")
                expect(tabs.nth(1)).to_contain_text("ADS-B")
                expect(tabs.nth(1)).to_have_attribute("aria-selected", "true")
                tabs.nth(0).click()
                expect(page.locator("#radio-chip")).to_have_text(re.compile(r"^1 "))
                expect(tabs.nth(0)).to_have_attribute("aria-selected", "true")
                expect(tabs.nth(0)).not_to_contain_text("Receiver")
                expect(tabs.nth(1)).to_contain_text(f"ADS-BReceiver {added}")
                # Stop stops APRS alone, and shows ADS-B on its receiver.
                page.get_by_role("button", name="Stop APRS").click()
                expect(page.locator("#radio-chip")).to_have_text(re.compile(f"^{added} "))
                expect(tabs).to_have_count(1)
                expect(tabs.first).to_have_attribute("aria-selected", "true")
                expect(page.locator("#pane-head")).to_contain_text("ADS-B")
                page.locator("#radio-chip").click()
                expect(cards.nth(0).locator(".tag", has_text="APRS")).to_have_count(0)
                expect(cards.nth(1).locator(".tag", has_text="ADS-B")).to_have_count(1)
                page.keyboard.press("Escape")
                # With the last tab stopped, the pane closes.
                page.get_by_role("button", name="Stop ADS-B").click()
                expect(page.locator("#pane")).to_be_hidden()
                page.locator("#radio-chip").click()
                expect(cards.nth(1).locator(".tag", has_text="ADS-B")).to_have_count(0)
                page.locator("#radio-remove").click()
                expect(cards).to_have_count(1)
                server.start_plugin("aprs")      # for the next browser

    def test_the_arrows_on_the_pane_s_tabs_and_divider_leave_the_vfo_where_it_is(self):
        # The arrow keys that the tabs and the divider take move among the tabs and widen the pane alone:
        # the window's shortcuts, which would tune the VFO a step, never see them. Elsewhere they still tune.
        server = LocalServer()
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("aprs")
        server.start_plugin("sstv")
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu
                tabs = page.locator('#pane-tabs [role="tab"]')
                expect(tabs).to_have_count(2)
                freq = page.locator("#freq")
                vfo = freq.get_attribute("aria-valuenow")
                divider = page.locator("#pane-divider")
                width = divider.get_attribute("aria-valuenow")
                # Each press alone, as a pair of opposite steps would bring the VFO back.
                for control, key, done in (
                        (tabs.nth(0), "ArrowRight", lambda: expect(tabs.nth(1)).to_be_focused()),
                        (tabs.nth(1), "ArrowLeft", lambda: expect(tabs.nth(0)).to_be_focused()),
                        (divider, "ArrowLeft", lambda: expect(divider).not_to_have_attribute("aria-valuenow", width))):
                    control.focus()
                    page.keyboard.press(key)
                    done()
                    page.wait_for_timeout(500)      # the interface shows a change within its 400 ms refresh
                    expect(freq).to_have_attribute("aria-valuenow", vfo)
                freq.focus()
                page.keyboard.press("ArrowRight")   # the window's shortcut, which tunes
                expect(freq).not_to_have_attribute("aria-valuenow", vfo)

    @unittest.skipUnless(HAVE_SGP4, "the sgp4 module is missing (pip's satellites extra)")
    def test_the_satellites_tab_lists_a_satellite_added_in_its_settings_and_follows_it(self):
        # The satellites' plugin waits for what it needs: a satellite added with the settings' form, its
        # elements imported from a file and the antenna's position typed there too. Its table then lists the
        # fake receiver's satellite, whose pass comes within minutes, with its two downlinks in a list, voice
        # first whatever their order; the one chosen stays as the page reloads, and Follow tunes the VFO to it,
        # which the chip under the frequency, the row and the status line say; another chosen during Follow
        # takes the VFO there, and the chip's Stop ends it.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            with self.subTest(browser=browser), tempfile.TemporaryDirectory() as directory:
                highest_s = time.time() + 300
                elements = Path(directory) / "elements.json"
                elements.write_bytes(satellite_sky.omm(satellite_sky.overhead(highest_s)))
                # The fake rtl_tcp program starts once an interface opens: it reads when the pass comes.
                environment = mock.patch.dict(os.environ, {"FAKE_RTL_TCP_SATELLITE_S": str(highest_s)})
                environment.start()
                server = LocalServer(source=RtlSdrSource("satellite", program=FAKE_RTL_TCP),
                                     store=Store(Path(directory) / "config"))
                server.start()
                try:
                    server.start_plugin("satellites")
                    with self.interfaces(browser, server.url, 1) as [page]:
                        page.keyboard.press("Escape")
                        expect(page.locator('#pane-tabs [role="tab"]')).to_contain_text("Satellites")
                        expect(page.locator("#pane-head")).to_contain_text("Waiting")
                        page.get_by_role("button", name="Satellites' settings").click()
                        # The APRS uplink, greyed below the satellites' settings (plugins.md, The uplinks,
                        # greyed): its switch off, which a press leaves, its settings, and Why?.
                        sheet = page.locator("#pane-settings")
                        uplink = sheet.get_by_role("checkbox", name="APRS uplink")
                        expect(uplink).to_have_attribute("aria-disabled", "true")
                        uplink.click(force=True)
                        expect(uplink).not_to_be_checked()
                        expect(sheet.get_by_role("textbox", name="Path")).to_have_value(
                            "Its operators' (ARISS for the ISS)")
                        expect(sheet.get_by_role("button", name="Why?")).to_be_visible()
                        expect(sheet).to_contain_text("Off: Radiolack does not transmit.")
                        settings = page.locator("#pane-settings .sat-settings")
                        settings.get_by_role("button", name="Add a satellite").click()
                        form = settings.locator(".sat-form")
                        form.get_by_label("Catalogue number").fill(str(satellite_sky.NUMBER))
                        form.get_by_label("Name").fill(satellite_sky.NAME)
                        voice_hz, aprs_hz = satellite_sky.DOWNLINKS
                        form.get_by_label("Frequency 1, MHz").fill(mhz(aprs_hz))
                        form.locator('.sat-freq [data-part="use"]').select_option("aprs")
                        form.get_by_role("button", name="Add a frequency").click()
                        form.get_by_label("Frequency 2, MHz").fill(mhz(voice_hz))
                        form.get_by_role("button", name="Save").click()
                        expect(form).to_be_hidden()         # closed once the engine has it
                        expect(settings.locator(f'.sat-list li[data-number="{satellite_sky.NUMBER}"]')
                               ).to_contain_text("yours")
                        settings.get_by_label("File of elements").fill(str(elements))
                        settings.get_by_role("button", name="Import").click()
                        expect(settings.locator(".sat-elements > p.note").first).to_have_text(
                            "1 satellite got newer elements.")
                        latitude, longitude = satellite_sky.POSITION
                        page.locator("#sat-lat").fill(str(latitude))
                        page.locator("#sat-lon").fill(str(longitude))
                        page.locator("#sat-lon").press("Enter")
                        expect(page.locator("#pane-head")).to_contain_text("Running")
                        page.keyboard.press("Escape")
                        row = page.locator("#pane-body tbody tr", has_text=satellite_sky.NAME)
                        downlink = row.get_by_role("combobox",
                                                   name=f"{satellite_sky.NAME}'s downlink, which Follow takes")
                        expect(downlink).to_have_value(str(voice_hz))
                        expect(downlink.locator("option")).to_have_text([f"Voice {mhz(voice_hz)} NFM",
                                                                         f"APRS {mhz(aprs_hz)} NFM"])
                        downlink.select_option(str(aprs_hz))
                        page.wait_for_timeout(2 * PREFERENCES_SAVE_MS)
                        page.reload()
                        page.keyboard.press("Escape")
                        expect(downlink).to_have_value(str(aprs_hz))        # kept with this interface's preferences
                        follow = row.locator("button[data-follow]")
                        expect(follow).to_have_text("Follow")
                        follow.click()
                        expect(page.locator("#follow-chip")).to_be_visible()
                        expect(page.locator("#follow-text")).to_contain_text("Doppler")
                        expect(follow).to_have_text("Following")
                        expect(page.locator("#status")).to_contain_text(f"Following {satellite_sky.NAME}")
                        near = "(hz) => Math.abs(Number(document.querySelector('#freq').getAttribute('aria-valuenow'))" \
                            " - hz) < 15000"
                        page.wait_for_function(near, arg=aprs_hz)
                        downlink.select_option(str(voice_hz))       # Follow takes it at once
                        page.wait_for_function(near, arg=voice_hz)
                        expect(follow).to_have_text("Following")
                        expect(downlink).to_have_value(str(voice_hz))
                        page.locator("#follow-stop").click()
                        expect(page.locator("#follow-chip")).to_be_hidden()
                        expect(follow).to_have_text("Follow")
                finally:
                    server.stop()
                    environment.stop()

    @unittest.skipUnless(HAVE_SGP4, "the sgp4 module is missing (pip's satellites extra)")
    def test_the_satellites_views_the_sky_plot_the_timeline_and_the_map(self):
        # Two satellites listed through the settings, their elements imported and the antenna's position typed:
        # beside the spectrum, Sky | Map switches the view above the timeline and the table, and a press on a
        # pass in the timeline selects its satellite; in the whole window the sky plot and the map stand side by
        # side; on a phone, Passes | Map, the map's foot giving the selected satellite's details, and the list of a
        # satellite's downlinks on a line of its own under the satellite's, within the screen's width.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        second = satellite_sky.NUMBER + 1
        for browser in BROWSERS:
            with self.subTest(browser=browser), tempfile.TemporaryDirectory() as directory:
                highest_s = time.time() + 300
                later_s = highest_s + 3 * 3600
                elements = Path(directory) / "elements.json"
                elements.write_text(json.dumps(
                    json.loads(satellite_sky.omm(satellite_sky.overhead(highest_s)))
                    + json.loads(satellite_sky.omm(dataclasses.replace(satellite_sky.overhead(later_s),
                                                                       number=second)))))
                environment = mock.patch.dict(os.environ, {"FAKE_RTL_TCP_SATELLITE_S": str(highest_s)})
                environment.start()
                server = LocalServer(source=RtlSdrSource("satellite", program=FAKE_RTL_TCP),
                                     store=Store(Path(directory) / "config"))
                server.start()
                try:
                    server.start_plugin("satellites")
                    with self.interfaces(browser, server.url, 1) as [page]:
                        page.keyboard.press("Escape")
                        page.get_by_role("button", name="Satellites' settings").click()
                        settings = page.locator("#pane-settings .sat-settings")
                        for number, name in ((satellite_sky.NUMBER, satellite_sky.NAME), (second, "Second test")):
                            settings.get_by_role("button", name="Add a satellite").click()
                            form = settings.locator(".sat-form")
                            form.get_by_label("Catalogue number").fill(str(number))
                            form.get_by_label("Name").fill(name)
                            form.get_by_label("Frequency 1, MHz").fill(mhz(satellite_sky.DOWNLINK_HZ))
                            if number == second:
                                form.get_by_role("button", name="Add a frequency").click()
                                form.get_by_label("Frequency 2, MHz").fill(mhz(satellite_sky.DOWNLINKS[1]))
                            form.get_by_role("button", name="Save").click()
                            expect(form).to_be_hidden()
                        settings.get_by_label("File of elements").fill(str(elements))
                        settings.get_by_role("button", name="Import").click()
                        expect(settings.locator(".sat-elements > p.note").first).to_have_text(
                            "2 satellites got newer elements.")
                        latitude, longitude = satellite_sky.POSITION
                        page.locator("#sat-lat").fill(str(latitude))
                        page.locator("#sat-lon").fill(str(longitude))
                        page.locator("#sat-lon").press("Enter")
                        expect(page.locator("#pane-head")).to_contain_text("Running")
                        page.keyboard.press("Escape")
                        body = page.locator("#pane-body")
                        sky = body.locator(".sat-sky")
                        timeline = body.locator(".sat-timeline canvas")
                        # The satellite up first in the table, selected; Sky shown above the timeline.
                        expect(body.locator("tbody tr").first).to_contain_text(satellite_sky.NAME)
                        expect(body.get_by_role("button", name="Sky", exact=True)).to_have_attribute("aria-pressed", "true")
                        expect(sky).to_have_attribute("aria-label", re.compile(
                            f"^Sky plot of {satellite_sky.NAME}'s pass: "))
                        expect(timeline).to_have_attribute("aria-label", re.compile(
                            r"^Timeline of the next 24 hours: \d+ passes of 2 satellites\."))
                        self.assertLess(sky.bounding_box()["y"], timeline.bounding_box()["y"])
                        expect(body.locator(".map")).to_have_count(0)
                        # A press on the second satellite's pass, on the timeline's first row (by name).
                        box = timeline.bounding_box()
                        x = 64 + (later_s - time.time()) / 86_400 * (box["width"] - 72)
                        timeline.click(position={"x": x, "y": 11})
                        expect(sky).to_have_attribute("aria-label", re.compile("^Sky plot of Second test's pass: "))
                        expect(body.locator("tbody tr.picked")).to_contain_text("Second test")
                        # Map in place of the sky, the timeline and the table kept.
                        body.get_by_role("button", name="Map", exact=True).click()
                        expect(body.get_by_role("button", name="Map", exact=True)).to_have_attribute("aria-pressed", "true")
                        expect(body.locator(".map canvas")).to_be_visible()
                        expect(body.locator(".map")).to_have_attribute("aria-label", re.compile(
                            r"^Map of the satellites\."))
                        expect(sky).to_have_count(0)
                        expect(timeline).to_be_visible()
                        # The whole window: the sky plot and the map side by side, without the switch.
                        page.get_by_role("button", name="The whole window for the decoders").click()
                        expect(body.get_by_role("button", name="Sky", exact=True)).to_have_count(0)
                        expect(sky).to_be_visible()
                        expect(body.locator(".map canvas")).to_be_visible()
                        left, right = sky.bounding_box(), body.locator(".map").bounding_box()
                        self.assertAlmostEqual(left["y"], right["y"], delta=1)
                        self.assertLess(left["x"] + left["width"], right["x"] + 1)
                        self.assertLess(right["y"] + right["height"], timeline.bounding_box()["y"] + 1)
                    with self.interfaces(browser, server.url, 1, **PHONE) as [phone]:
                        phone.keyboard.press("Escape")
                        phone.locator("#pane-handle").tap()
                        body = phone.locator("#pane-body")
                        passes = body.get_by_role("button", name="Passes", exact=True)
                        expect(passes).to_have_attribute("aria-pressed", "true")
                        expect(body.locator(".sat-sky")).to_be_visible()
                        expect(body.locator(".sat-timeline canvas")).to_be_visible()
                        expect(body.locator(".map")).to_have_count(0)
                        body.get_by_role("button", name="Map", exact=True).tap()
                        expect(body.locator(".map canvas")).to_be_visible()
                        expect(body.locator(".sat-sky")).to_have_count(0)
                        expect(body.locator("tbody")).to_have_count(0)
                        foot = body.get_by_role("group", name=f"{satellite_sky.NAME}'s details")
                        expect(foot).to_contain_text("Next pass")
                        foot.get_by_role("button", name="Close the details").tap()
                        expect(foot).to_be_hidden()
                        passes.tap()
                        expect(body.locator(".sat-sky")).to_be_visible()
                        downlink = body.locator("tr.sat-under").get_by_role(
                            "combobox", name="Second test's downlink, which Follow takes")
                        expect(downlink).to_have_value(str(satellite_sky.DOWNLINK_HZ))
                        # Each satellite's second line: its downlink, a list where it has several, and Follow.
                        expect(body.locator("tr.sat-under")).to_have_count(2)
                        expect(body.locator("tr.sat-under select")).to_have_count(1)
                        expect(body.locator("tr.sat-under .sat-follow")).to_have_count(2)
                        # Nothing beyond the screen, on a smaller phone and under a long name too.
                        body.locator("tr.sat-over .pick").first.evaluate(
                            "(pick) => { pick.textContent = 'A satellite under a long name'; }")
                        for width in (phone.viewport_size["width"], 375):
                            phone.set_viewport_size({"width": width, "height": phone.viewport_size["height"]})
                            # The pane takes the new width a frame after the window.
                            table = body.locator("table.sat-table")
                            self.until(phone, lambda table=table, width=width: table.evaluate(
                                "(table) => table.scrollWidth") <= width)
                            for shown in (downlink, *body.locator("tr.sat-under .sat-follow").all()):
                                box = shown.bounding_box()
                                self.assertLessEqual(box["x"] + box["width"], width)
                finally:
                    server.stop()
                    environment.stop()

    @unittest.skipUnless(HAVE_SGP4, "the sgp4 module is missing (pip's satellites extra)")
    def test_a_satellite_received_automatically_its_pass_s_card_and_the_minute_s_notice(self):
        # The fake receiver's satellite listed with its elements and the antenna's position, its pass rising
        # about a minute and a quarter after the start: Auto on its row schedules it on the receiver shown, the
        # timeline draws its passes by the schedule, and a press on the next opens its card, whose Skip and
        # Schedule change it; the satellites' settings list it, received automatically. The minute's notice
        # then heads the status line and the tab, and the status line's Skip skips the pass before it rises.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        satellite = checked_satellite(satellite_sky.satellite_entry())
        name = satellite.name
        lead_s = pass_lead_s()
        latitude, longitude = satellite_sky.POSITION
        for browser in BROWSERS:
            with self.subTest(browser=browser), tempfile.TemporaryDirectory() as directory:
                highest_s = time.time() + 75 + lead_s
                kept = Kept()
                kept.take([satellite_sky.overhead(highest_s)], "file", [satellite.number], time.time())
                store = Store(Path(directory) / "config")
                store.save(SATELLITES_FILE, {"satellites": [satellite.stored()]})
                store.save(ELEMENTS_FILE, {"elements": kept.stored()})
                store.save(SETTINGS_FILE, {"antenna_position": {"latitude": latitude, "longitude": longitude}})
                server = LocalServer(source=RtlSdrSource("satellite", program=FAKE_RTL_TCP), store=store)
                server.start()
                try:
                    server.start_plugin("satellites")
                    with self.interfaces(browser, server.url, 1) as [page]:
                        page.keyboard.press("Escape")
                        body = page.locator("#pane-body")
                        tick = body.get_by_role("checkbox", name=f"Receive {name} automatically")
                        expect(tick).not_to_be_checked()
                        tick.click()
                        expect(tick).to_be_checked()
                        timeline = body.locator(".sat-timeline canvas")
                        expect(timeline).to_have_attribute("aria-label", re.compile(r", \d+ scheduled\. "))
                        # The next pass's card, from a press on its block.
                        box = timeline.bounding_box()
                        x = 64 + (highest_s - time.time()) / 86_400 * (box["width"] - 72)
                        timeline.click(position={"x": x, "y": 11})
                        card = page.locator("#plugin-card")
                        expect(card).to_contain_text("Scheduled on Receiver 1: Follow takes its downlink.")
                        card.get_by_role("button", name="Skip").click()
                        expect(card).to_contain_text("Skipped: the receiver stays as it is.")
                        card.get_by_role("button", name="Schedule").click()
                        expect(card).to_contain_text("Scheduled on Receiver 1")
                        card.get_by_role("button", name="Close").click()
                        expect(card).to_be_hidden()
                        # Its settings, received automatically on Receiver 1.
                        page.get_by_role("button", name="Satellites' settings").click()
                        auto = page.locator("#pane-settings .sat-auto")
                        expect(auto).to_contain_text(name)
                        expect(auto.get_by_role("combobox", name=f"{name}'s receiver")).to_have_value("1")
                        expect(auto.get_by_role("textbox", name=f"{name}'s minimum elevation, in degrees")
                               ).to_have_value("20")
                        expect(auto.get_by_role("checkbox", name="Record the audio")).not_to_be_checked()
                        page.keyboard.press("Escape")
                        # The minute's notice, in the status line and the tab, and the status line's Skip.
                        status = page.locator("#status")
                        expect(status).to_contain_text(f"{name} takes Receiver 1 in", timeout=90_000)
                        expect(body.locator(".sat-notice")).to_contain_text("is taken until")
                        page.locator("#status-skip").click()
                        expect(page.locator("#status-skip")).to_be_hidden()
                        expect(status).not_to_contain_text("takes Receiver 1")
                        expect(body.locator(".sat-notice", has_text="is taken until")).to_have_count(0)
                        tick.click()
                        expect(tick).not_to_be_checked()
                finally:
                    server.stop()

    @unittest.skipUnless(HAVE_SGP4, "the sgp4 module is missing (pip's satellites extra)")
    def test_a_pass_whose_follow_stopped_one_overlapped_and_an_imaging_satellite_s_downlink(self):
        # Three satellites of the shipped list on the fictitious orbit, received automatically: the first is up,
        # its pass followed. Its Follow stopped, the tab and the status line say that the pass keeps the receiver,
        # each with Follow, which takes it up again, and Skip, which gives the receiver back. The second rises
        # while the first is up: its card offers Schedule, which has it take the receiver at the first's set. The
        # third sends images: the settings list its LRPT downlinks, which Meteor-M decodes.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        shipped = {each["name"]: each["number"] for each in json.loads(
            (Path(radiolack.__file__).parent / "web" / "satellites.json").read_text(encoding="utf-8"))["satellites"]}
        up, overlapped, weather = "ISS", "SO-50 (SaudiSat-1C)", "Meteor-M N2-4"
        lead_s = pass_lead_s()
        latitude, longitude = satellite_sky.POSITION
        for browser in BROWSERS:
            with self.subTest(browser=browser), tempfile.TemporaryDirectory() as directory:
                now = time.time()
                rises = {up: now - 60, overlapped: now + 300, weather: now + 9000}
                kept = Kept()
                kept.take([dataclasses.replace(satellite_sky.overhead(rise_s + lead_s), number=shipped[name])
                           for name, rise_s in rises.items()], "file", list(shipped.values()), now)
                store = Store(Path(directory) / "config")
                store.save(ELEMENTS_FILE, {"elements": kept.stored()})
                store.save(SETTINGS_FILE, {"antenna_position": {"latitude": latitude, "longitude": longitude}})
                server = LocalServer(source=RtlSdrSource("satellite", program=FAKE_RTL_TCP), store=store)
                server.start()
                try:
                    server.start_plugin("satellites")
                    with self.interfaces(browser, server.url, 1) as [page]:
                        page.keyboard.press("Escape")
                        body = page.locator("#pane-body")
                        for name in rises:
                            # Held while the satellite that is up moves, which draws the table again every second.
                            tick = body.get_by_role("checkbox", name=f"Receive {name} automatically")
                            tick.hover()
                            page.mouse.down()
                            page.wait_for_timeout(1500)
                            page.mouse.up()
                            expect(tick).to_be_checked()
                        row = body.locator("tbody tr", has_text=up).locator("button[data-follow]")
                        expect(row).to_have_text("Following")
                        status, banner = page.locator("#status"), body.locator(".sat-notice")
                        follow, skip = page.locator("#status-follow"), page.locator("#status-skip")
                        expect(banner).to_contain_text(f"{up} is up: Follow takes its downlink on Receiver 1")
                        stopped = re.compile(rf"^Follow stopped: {up}'s pass holds Receiver 1 until \d\d:\d\d")
                        # Follow stopped, then taken up again from the tab, and from the status line.
                        for again in (banner.get_by_role("button", name=f"Follow {up}"), follow):
                            row.click()
                            expect(banner.locator("span")).to_have_text(stopped)
                            expect(status).to_have_text(stopped)
                            expect(status).not_to_contain_text(f"{up}'s pass until")
                            expect(skip).to_be_visible()
                            again.click()
                            expect(row).to_have_text("Following")
                            expect(banner).to_contain_text(f"{up} is up: Follow takes its downlink on Receiver 1")
                            expect(follow).to_be_hidden()
                            expect(skip).to_be_hidden()
                        # The overlapped pass's card, from a press on its block, on the third row by name.
                        timeline = body.locator(".sat-timeline canvas")
                        x = 64 + (rises[overlapped] + lead_s - time.time()) / 86_400 * (
                            timeline.bounding_box()["width"] - 72)
                        timeline.click(position={"x": x, "y": 47})
                        card = page.locator("#plugin-card")
                        expect(card).to_contain_text(overlapped)
                        expect(card).to_contain_text("Skipped: another pass holds Receiver 1 first.")
                        card.get_by_role("button", name="Schedule").click()
                        expect(card).to_contain_text(re.compile(
                            r"Scheduled by hand on Receiver 1, from \d\d:\d\d, once the other pass has set: "
                            r"Follow takes its downlink\."))
                        box = card.bounding_box()
                        self.assertLessEqual(box["y"] + box["height"], page.viewport_size["height"])
                        card.get_by_role("button", name="Skip").click()
                        expect(card).to_contain_text("Skipped: the receiver stays as it is.")
                        card.get_by_role("button", name="Close").click()
                        # The imaging satellite's downlink, its first by default.
                        page.get_by_role("button", name="Satellites' settings").click()
                        auto = page.locator("#pane-settings .sat-auto")
                        downlink = auto.get_by_role("combobox", name=f"{weather}'s downlink, which Meteor-M decodes")
                        expect(downlink).to_have_value("137900000")
                        self.assertEqual(downlink.locator("option").all_inner_texts(),
                                         ["LRPT 137.900 OQPSK", "LRPT 137.100 OQPSK"])
                        # Refused, the choice does not stay: the field shows what stands, and the note says why.
                        with mock.patch.object(Scheduler, "configure", side_effect=ValueError("no such downlink")):
                            downlink.select_option("137100000")
                            expect(auto.get_by_text("Refused: no such downlink.")).to_be_visible()
                        expect(downlink).to_have_value("137900000")
                        downlink.select_option("137100000")
                        expect(auto.get_by_text("Refused")).to_be_hidden()
                        page.reload()       # the engine keeps it
                        page.get_by_role("button", name="Satellites' settings").click()
                        expect(downlink).to_have_value("137100000")
                        page.keyboard.press("Escape")
                        # Skip gives the receiver back.
                        row.click()
                        expect(status).to_have_text(stopped)
                        skip.click()
                        expect(skip).to_be_hidden()
                        expect(status).not_to_contain_text("Follow stopped")
                        expect(banner.filter(has_text="Follow stopped")).to_have_count(0)
                finally:
                    server.stop()

    def test_the_map_follows_the_antenna_set_in_map_settings_and_the_table_selects_an_aircraft(self):
        # ADS-B's tab holds the map beside its table. The antenna's position typed in the map's Map settings
        # on one interface reaches the other; a row's press selects its aircraft; Forget takes the position
        # away. Map settings opens and closes as a card in the map, the focus back on its button.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        server = LocalServer(source=RtlSdrSource("adsb", program=FAKE_RTL_TCP))
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("adsb")
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 2) as [first, second]:
                for page in (first, second):
                    expect(page.locator("#pane-body .map canvas")).to_be_visible()
                    expect(page.locator("#pane-body .map")).to_have_attribute("aria-label", re.compile(r"^Map of the aircraft\."))
                    expect(page.locator("#pane-body .map-note")).to_be_hidden()      # the map's files loaded
                    expect(page.get_by_role("button", name="Zoom in")).to_be_visible()
                    expect(page.get_by_role("button", name=re.compile("^Centre on the antenna"))).to_be_disabled()
                # With a mouse, the map's buttons are 28 px, + and − joined (map-settings.md, The buttons).
                for name in ("Zoom in", "Zoom out", re.compile("^Centre on the antenna"), MAP_SETTINGS):
                    button = first.get_by_role("button", name=name).bounding_box()
                    self.assertEqual((button["width"], button["height"]), (28, 28))
                zoom_in = first.get_by_role("button", name="Zoom in").bounding_box()
                zoom_out = first.get_by_role("button", name="Zoom out").bounding_box()
                self.assertEqual(zoom_out["y"], zoom_in["y"] + 28)
                # Decode keeps its Units alone.
                first.keyboard.press("5")
                expect(first.locator("#menu-title")).to_have_text("Decode")
                expect(first.locator('#menu section[data-menu="decode"]').get_by_label("Antenna latitude (°)")
                       ).to_have_count(0)
                first.keyboard.press("Escape")
                settings = first.get_by_role("button", name=MAP_SETTINGS)
                expect(settings).to_have_attribute("aria-expanded", "false")
                settings.click()
                card = first.get_by_role("dialog", name="Map settings")
                expect(card).to_be_visible()
                expect(settings).to_have_attribute("aria-expanded", "true")
                expect(card.locator(".map-settings-part").first).to_have_text("ADS-B's mapthis map only")
                # Scrolled to its end, the card keeps its head, with its close button, in sight (scoping.md,
                # 2026-12-19): made short enough to scroll whatever the window's height.
                card.evaluate("card => { card.style.maxHeight = '200px'; }")
                body = card.locator(".map-settings-body")
                body.evaluate("body => { body.scrollTop = body.scrollHeight; }")
                self.assertGreater(body.evaluate("body => body.scrollTop"), 0)
                expect(card.get_by_role("button", name="Close the map settings")).to_be_in_viewport(ratio=1)
                card.evaluate("card => { card.style.maxHeight = ''; }")
                card.get_by_label("Antenna latitude (°)").fill("48.858374")
                card.get_by_label("Antenna longitude (°)").fill("2.294481")
                card.get_by_label("Antenna longitude (°)").press("Enter")
                # Once the engine has it, the field shows the position in use, rounded, and Escape closes the card,
                # the focus back on Map settings.
                expect(card.get_by_label("Antenna longitude (°)")).to_have_value("2.29448")
                first.keyboard.press("Escape")
                expect(card).to_be_hidden()
                expect(settings).to_be_focused()
                expect(settings).to_have_attribute("aria-expanded", "false")
                # A click on the card's text keeps the focus in it, away from the map behind: Escape still closes it.
                settings.click()
                card.locator(".map-settings-part").first.click()
                expect(card).to_be_focused()
                first.keyboard.press("Escape")
                expect(card).to_be_hidden()
                expect(settings).to_be_focused()
                # No key pressed in the card, on its text or on one of its buttons, reaches the window's shortcuts
                # behind it: the arrows would tune, + zoom, m change the mode and 1 open a menu.
                def edges() -> tuple[str, str]:
                    # The readout at a tenth and nine tenths of the spectrum, low enough to miss what lies over it.
                    box = first.locator("#specwrap").bounding_box()
                    found = []
                    for fraction in (0.1, 0.9):
                        first.mouse.move(box["x"] + box["width"] * fraction, box["y"] + box["height"] * 0.7)
                        expect(first.locator("#hoverinfo")).to_have_text(re.compile(r"^\d+\.\d+ MHz"))
                        found.append(first.locator("#hoverinfo").text_content().split(" ", 1)[0])
                    return found[0], found[1]

                vfo = first.locator("#freq").get_attribute("aria-valuenow")
                mode = first.locator("#m-mode").text_content()
                view = edges()
                settings.click()
                for focus in (lambda: card.locator(".map-settings-part").first.click(),
                              lambda: card.get_by_role("button", name="Forget").focus()):
                    focus()
                    for key in ("ArrowLeft", "ArrowLeft", "ArrowRight", "+", "m", "1"):
                        first.keyboard.press(key)
                    first.wait_for_timeout(500)     # the interface shows a change within its 400 ms refresh
                    expect(card).to_be_visible()
                    expect(first.locator("#menu")).to_be_hidden()
                    expect(first.locator("#freq")).to_have_attribute("aria-valuenow", vfo)
                    expect(first.locator("#m-mode")).to_have_text(mode)
                first.keyboard.press("Escape")      # from Forget too
                expect(card).to_be_hidden()
                expect(settings).to_be_focused()
                self.assertEqual(edges(), view)
                first.keyboard.press("ArrowLeft")   # outside the card, the window's shortcuts work
                expect(first.locator("#freq")).not_to_have_attribute("aria-valuenow", vfo)
                first.keyboard.press("ArrowRight")
                expect(first.locator("#freq")).to_have_attribute("aria-valuenow", vfo)
                for page in (first, second):
                    expect(page.get_by_role("button", name="Centre on the antenna")).to_be_enabled()
                second.get_by_role("button", name=MAP_SETTINGS).click()
                card = second.get_by_role("dialog", name="Map settings")
                expect(card.get_by_label("Antenna latitude (°)")).to_have_value("48.85837")
                expect(card.get_by_label("Antenna longitude (°)")).to_have_value("2.29448")
                # A wrong value says why and sends nothing.
                card.get_by_label("Antenna latitude (°)").fill("91")
                card.get_by_label("Antenna latitude (°)").press("Enter")
                expect(second.locator("#map-msg")).to_have_text("The latitude is a number of degrees from -90 to 90.")
                card.get_by_label("Antenna latitude (°)").press("Escape")
                expect(card.get_by_label("Antenna latitude (°)")).to_have_value("48.85837")
                expect(card).to_be_visible()      # that Escape restored the field alone
                # Its close button, or Map settings again, closes the card too.
                card.get_by_role("button", name="Close the map settings").click()
                expect(card).to_be_hidden()
                second.get_by_role("button", name=MAP_SETTINGS).click()
                expect(card).to_be_visible()
                second.get_by_role("button", name=MAP_SETTINGS).click()
                expect(card).to_be_hidden()
                # A row's press selects its aircraft, in this interface alone.
                flight = FLIGHTS[0]
                pick = first.get_by_role("button", name=f"{flight.callsign}: select and centre the map on it")
                expect(pick).to_be_visible(timeout=CALLSIGN_WAIT_MS)
                pick.click()
                expect(pick).to_have_attribute("aria-pressed", "true")
                expect(second.get_by_role("button", name=f"{flight.callsign}: select and centre the map on it")
                       ).to_have_attribute("aria-pressed", "false")
                # Forget, from Map settings, leaves every map without an antenna.
                first.get_by_role("button", name=MAP_SETTINGS).click()
                first.get_by_role("button", name="Forget").click()
                expect(first.get_by_label("Antenna latitude (°)")).to_have_value("")
                for page in (first, second):
                    expect(page.get_by_role("button", name=re.compile("^Centre on the antenna"))).to_be_disabled()

    def test_each_plugin_s_map_keeps_its_own_background_rings_and_display(self):
        # APRS on receiver 1 and ADS-B on a receiver added, each with its map: the background chosen in
        # ADS-B's Map settings, a stand-in tile server on 127.0.0.1, is ADS-B's alone, as are the ring
        # colour, the dimming, the labels and the tracks, APRS's keeping Natural Earth, the interface's
        # rings and the defaults; they are kept with this interface's preferences as ADS-B's map's own text.
        tiles = StandInTiles()
        self.addCleanup(tiles.stop)
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program and the radio's process import from
        for browser in BROWSERS:
            # A Radiolack of its own for each browser: this computer's interfaces share their preferences.
            directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
            usb = directory / "usb"
            plug_usb_device(usb, "1-1", manufacturer="Realtek", product="RTL2838UHIDIR", serial="RTLSDR1")
            server = LocalServer(sources=Sources(rtl_tcp_program=FAKE_RTL_TCP, usb_devices=usb),
                                 store=Store(directory / "radiolack"), tiles=directory / "tiles")
            server.start()
            self.addCleanup(server.stop)
            server.start_plugin("aprs")
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                cards = page.locator("#radio-cards > li")
                page.locator("#radio-add").click()
                page.locator("#radio-add-list button", has_text="RTLSDR1").click()
                expect(cards).to_have_count(2)
                added = page.locator("#radio-cards > li.shown").get_attribute("aria-label").removeprefix("Receiver ")
                page.keyboard.press("Escape")
                page.keyboard.press("5")
                line = page.locator('#decode-list li[data-plugin="adsb"]')
                line.get_by_role("switch", name="Run ADS-B").click()
                line.locator(f'button[data-action="start"][data-radio="{added}"]').click()
                page.keyboard.press("Escape")
                tabs = page.locator('#pane-tabs [role="tab"]')
                expect(tabs.nth(1)).to_have_attribute("aria-selected", "true")
                page.get_by_role("button", name=MAP_SETTINGS).click()
                card = page.get_by_role("dialog", name="Map settings")
                part = card.locator(".map-settings-part").first
                expect(part).to_have_text("ADS-B's mapthis map only")
                credit = page.locator("#pane-body .map-credit")
                background = card.get_by_label("Background")
                background.select_option("custom")
                card.get_by_label("Tile address").fill(tiles.template)
                card.get_by_label("Attribution").fill("Stand-in tiles")
                card.get_by_role("button", name="Use this server").click()
                expect(credit).to_have_text("Stand-in tiles")
                colours = card.get_by_role("radiogroup", name="Ring colour")
                expect(colours.get_by_role("radio", name="Blue")).to_be_checked()
                colours.get_by_role("radio", name="Red").click()
                expect(colours.get_by_role("radio", name="Red")).to_be_checked()
                card.get_by_label("Range rings").select_option("50")
                # The three settings: the tracks named by ADS-B's length, the dimming over its tiles.
                tracks, dimming, labels = (card.get_by_label(name) for name in ("Tracks", "Dimming", "Labels"))
                expect(tracks.locator("option")).to_have_text(["2 min", "30 s", "None"])
                expect(labels.locator("option")).to_have_text(["Names", "Names and altitudes", "None"])
                expect(dimming).to_be_enabled()
                for select, value in ((dimming, "light"), (labels, "altitude"), (tracks, "quarter")):
                    expect(select).not_to_have_value(value)
                    select.select_option(value)
                # APRS's map, its tab shown, keeps Natural Earth and the interface's rings, the card following
                # the tab; the custom server, every map's, stays kept.
                tabs.nth(0).click()
                expect(part).to_have_text("APRS's mapthis map only")
                expect(credit).to_have_text("Natural Earth")
                expect(background).to_have_value("none")
                expect(card.get_by_label("Tile address")).to_be_hidden()
                expect(colours.get_by_role("radio", name="Blue")).to_be_checked()
                expect(card.get_by_label("Range rings")).to_have_value("auto")
                # Natural Earth has no tiles to dim; APRS's tracks are named by its own length.
                expect(dimming).to_be_disabled()
                expect(tracks.locator("option")).to_have_text(["1 h", "15 min", "None"])
                for select, value in ((dimming, "strong"), (labels, "name"), (tracks, "full")):
                    expect(select).to_have_value(value)
                background.select_option("custom")
                expect(card.get_by_label("Tile address")).to_have_value(tiles.template)
                expect(credit).to_have_text("Stand-in tiles")
                background.select_option("none")
                expect(credit).to_have_text("Natural Earth")
                tabs.nth(1).click()
                expect(part).to_have_text("ADS-B's mapthis map only")
                expect(credit).to_have_text("Stand-in tiles")
                expect(background).to_have_value("custom")
                expect(colours.get_by_role("radio", name="Red")).to_be_checked()
                expect(card.get_by_label("Range rings")).to_have_value("50")
                for select, value in ((dimming, "light"), (labels, "altitude"), (tracks, "quarter")):
                    expect(select).to_have_value(value)
                deadline = time.monotonic() + TIMEOUT_MS / 1000
                while True:
                    saved = [m["values"] for m in map(json.loads, self.sent[page]) if m.get("type") == "preferences"]
                    if saved and saved[-1].get("map.adsb") == ("rings=50;colour=red;dim=light;labels=altitude;"
                                                                "tracks=quarter"):
                        break
                    self.assertLess(time.monotonic(), deadline, saved[-1:] if saved else "no preferences sent")
                    page.wait_for_timeout(100)
                self.assertNotIn("map.aprs", saved[-1])
                self.assertEqual((saved[-1]["rings"], saved[-1]["ringColour"]), ("auto", "blue"))
            server.stop()

    def test_a_remote_device_s_map_settings_show_the_computer_s_antenna_and_background(self):
        # The antenna's position and the background are set on this computer alone: a paired device's Map
        # settings show them read-only and say where they are set, without the custom server or the file;
        # its range rings stay its own to choose.
        server = LocalServer(remote_addresses=lambda: [LOOPBACK])
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("aprs")
        for browser in BROWSERS:
            port = free_port()
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [computer]:
                computer.get_by_role("button", name=MAP_SETTINGS).click()
                card = computer.get_by_role("dialog", name="Map settings")
                card.get_by_label("Antenna latitude (°)").fill("48.85837")
                card.get_by_label("Antenna longitude (°)").fill("2.29448")
                card.get_by_label("Antenna longitude (°)").press("Enter")
                expect(computer.get_by_role("button", name="Centre on the antenna")).to_be_enabled()
                computer.keyboard.press("Escape")
                self.open_menu(computer, "settings")
                computer.locator("#st-remote-port").fill(str(port))
                computer.locator("#st-remote-port").blur()
                computer.locator("#st-remote").click()
                expect(computer.locator("#st-remote-code")).to_have_text(re.compile(r"^[2-9A-Z]{4}-[2-9A-Z]{4}$"))
                code = computer.locator("#st-remote-code").inner_text()
                with self.remote_device(browser) as device:
                    device.goto(f"https://{LOOPBACK}:{port}/")
                    device.locator("#pair-code").fill(code)
                    device.locator("#pair-submit").click()
                    device.get_by_role("button", name=MAP_SETTINGS).click()
                    card = device.get_by_role("dialog", name="Map settings")
                    for name, value in (("Antenna latitude (°)", "48.85837"), ("Antenna longitude (°)", "2.29448")):
                        expect(card.get_by_label(name)).to_have_value(value)
                        expect(card.get_by_label(name)).not_to_be_editable()
                    expect(card.locator("#map-where")).to_have_text(
                        "Set under Map settings on the computer that runs Radiolack: this device's maps follow it.")
                    expect(card.get_by_role("button", name="Forget")).to_be_hidden()
                    expect(card.get_by_label("Background")).to_be_disabled()
                    expect(card.locator("#map-source-note")).to_have_text("Chosen on the computer that runs Radiolack.")
                    expect(card.get_by_label("Tile address")).to_be_hidden()
                    expect(card.get_by_label("Tile file")).to_be_hidden()
                    colours = card.get_by_role("radiogroup", name="Ring colour")
                    colours.get_by_role("radio", name="Green").click()
                    expect(colours.get_by_role("radio", name="Green")).to_be_checked()
                computer.locator("#st-remote").click()
                expect(computer.locator("#st-remote-info")).to_be_hidden()

    def test_the_units_chosen_in_decode_are_this_interface_s_own(self):
        # Aviation's units at first; metres chosen on one interface convert its table alone, and the
        # range rings' choices, in the map's Map settings, follow its distance unit.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        server = LocalServer(source=RtlSdrSource("adsb", program=FAKE_RTL_TCP))
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("adsb")
        in_feet = re.compile(r"^[\d,]+ ft$")
        in_metres = re.compile(r"^[\d,]+ m$")
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 2) as [first, second]:
                for page in (first, second):
                    expect(page.locator("#pane-body td").filter(has_text=in_feet).first).to_be_visible(
                        timeout=CALLSIGN_WAIT_MS)
                first.keyboard.press("5")
                first.locator("#decode-tabs").get_by_role("button", name="Options").click()
                expect(first.locator("#unit-altitude")).to_have_value("ft")
                first.locator("#unit-altitude").select_option("m")
                first.locator("#unit-distance").select_option("km")
                first.keyboard.press("Escape")
                first.get_by_role("button", name=MAP_SETTINGS).click()
                expect(first.locator('#map-rings option[value="10"]')).to_have_text("Every 10 km")
                first.keyboard.press("Escape")
                expect(first.locator("#pane-body td").filter(has_text=in_metres).first).to_be_visible()
                expect(first.locator("#pane-body td").filter(has_text=in_feet)).to_have_count(0)
                expect(second.locator("#pane-body td").filter(has_text=in_feet).first).to_be_visible()
                expect(second.locator("#pane-body td").filter(has_text=in_metres)).to_have_count(0)

    def test_a_background_chosen_in_map_settings_shows_on_every_interface(self):
        # Map settings' Background on one interface: a custom tile server, here a stand-in on 127.0.0.1, whose
        # tiles ADS-B's map then draws through Radiolack with its attribution, on every interface; Natural
        # Earth takes them away; then a tile file, whose own attribution shows.
        tiles = StandInTiles()
        self.addCleanup(tiles.stop)
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        region = write_mbtiles(folder / "region.mbtiles",
                               {(z, x, y): tiles.png for z in range(4) for x in range(2 ** z) for y in range(2 ** z)},
                               {"name": "Region tiles", "format": "png"})
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            # A Radiolack of its own for each browser: none keeps a custom server yet.
            server = LocalServer(source=RtlSdrSource("adsb", program=FAKE_RTL_TCP),
                                 tiles=Path(self.enterContext(tempfile.TemporaryDirectory())))
            server.start()
            self.addCleanup(server.stop)
            server.start_plugin("adsb")
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 2) as [first, second]:
                for page in (first, second):
                    expect(page.locator("#pane-body .map-credit")).to_have_text("Natural Earth")
                first.get_by_role("button", name=MAP_SETTINGS).click()
                background = first.get_by_label("Background")
                expect(background).to_have_value("none")
                # Satellite is offered, never chosen here: its tiles would come from EOX.
                expect(background.locator("option")).to_have_text(
                    ["Natural Earth (offline)", "OpenStreetMap (online)", "Satellite (online)",
                     "Custom tile server (online)", "Tile file (offline)"])
                expect(first.locator("#map-custom")).to_be_hidden()
                # Custom without a server kept: its fields first, nothing sent.
                background.select_option("custom")
                expect(first.locator("#map-custom")).to_be_visible()
                first.get_by_role("button", name="Use this server").click()
                expect(first.locator("#map-source-msg")).to_have_text("Give the tile server's address.")
                first.get_by_label("Tile address").fill(tiles.template)
                first.get_by_label("Attribution").fill("Stand-in tiles")
                first.get_by_role("button", name="Use this server").click()
                for page in (first, second):
                    credit = page.locator("#pane-body .map-credit")
                    expect(credit).to_have_text("Stand-in tiles")
                    expect(credit).to_have_class(re.compile(r"\bover-tiles\b"))
                deadline = time.monotonic() + TIMEOUT_MS / 1000
                while not tiles.paths:
                    self.assertLess(time.monotonic(), deadline, "no tile was asked for")
                    time.sleep(0.05)
                self.assertTrue(all(re.fullmatch(r"/\d+/\d+/\d+\.png", path) for path in tiles.paths), tiles.paths)
                second.get_by_role("button", name=MAP_SETTINGS).click()
                expect(second.get_by_label("Background")).to_have_value("custom")
                expect(second.get_by_label("Tile address")).to_have_value(tiles.template)
                second.get_by_label("Background").select_option("none")
                for page in (first, second):
                    expect(page.locator("#pane-body .map-credit")).to_have_text("Natural Earth")
                expect(first.get_by_label("Background")).to_have_value("none")
                # A tile file: its path first, a missing file refused, then its tiles on every interface.
                background.select_option("file")
                expect(first.locator("#map-file")).to_be_visible()
                first.get_by_role("button", name="Use this file").click()
                expect(first.locator("#map-source-msg")).to_have_text("Give the tile file's full path.")
                first.get_by_label("Tile file").fill(str(folder / "missing.mbtiles"))
                first.get_by_role("button", name="Use this file").click()
                expect(first.locator("#map-source-msg")).to_have_text("Refused: the file does not exist.")
                first.get_by_label("Tile file").fill(str(region))
                first.get_by_role("button", name="Use this file").click()
                for page in (first, second):
                    credit = page.locator("#pane-body .map-credit")
                    expect(credit).to_have_text("Region tiles")
                    expect(credit).to_have_class(re.compile(r"\bover-tiles\b"))
                expect(first.locator("#map-source-msg")).to_be_hidden()
                expect(second.get_by_label("Background")).to_have_value("file")
                expect(second.get_by_label("Tile file")).to_have_value(str(region))
            server.stop()
            tiles.paths.clear()

    def test_on_a_phone_the_results_and_the_spectrum_show_one_at_a_time(self):
        # ADS-B, started elsewhere, leaves a phone on its spectrum: the handle counts the aircraft and
        # opens them over the whole screen, Spectrum, with its back chevron, goes back, and the settings
        # and the lock's card rise from the bottom edge over a scrim that closes them; + gives the screen
        # back to the menu.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        server = LocalServer(source=RtlSdrSource("adsb", program=FAKE_RTL_TCP))
        server.start()
        self.addCleanup(server.stop)
        for browser in BROWSERS:
            for options in (PHONE, PHONE_ON_ITS_SIDE):
                width, height = options["viewport"]["width"], options["viewport"]["height"]
                with (self.subTest(browser=browser, viewport=options["viewport"]),
                      self.interfaces(browser, server.url, 1, **options) as [page]):
                    page.keyboard.press("Escape")       # the Receivers menu lies over the readout
                    server.start_plugin("adsb")         # as another interface would start it
                    handle = page.locator("#pane-handle")
                    expect(handle).to_have_text(str(len(FLIGHTS)))
                    expect(page.locator("#pane")).to_be_hidden()
                    speaker, box = page.locator("#sound").bounding_box(), handle.bounding_box()
                    self.assertGreaterEqual(box["y"], speaker["y"] + speaker["height"])    # under the speaker
                    self.assertGreaterEqual(min(box["width"], box["height"]), 40)
                    handle.tap()
                    pane = page.locator("#pane")
                    expect(pane).to_be_visible()
                    box = pane.bounding_box()
                    for got, wanted in zip((box["x"], box["y"], box["width"], box["height"]), (0, 0, width, height)):
                        self.assertAlmostEqual(got, wanted, delta=0.5)
                    for flight in FLIGHTS:
                        expect(page.locator("#pane-body tbody")).to_contain_text(flight.callsign,
                                                                                timeout=CALLSIGN_WAIT_MS)
                    for name in ("The whole window for the decoders", "Fold the decoders under the speaker"):
                        expect(page.get_by_role("button", name=name)).to_have_count(0)
                    # The settings rise from the bottom edge, the focus on their close button.
                    page.get_by_role("button", name="ADS-B's settings").tap()
                    sheet = page.locator("#pane-settings")
                    expect(sheet).to_be_visible()
                    expect(sheet.get_by_role("button", name="Close the settings")).to_be_focused()
                    box = sheet.bounding_box()
                    self.assertAlmostEqual(box["x"], 0, delta=0.5)
                    self.assertAlmostEqual(box["width"], width, delta=0.5)
                    self.assertAlmostEqual(box["y"] + box["height"], height, delta=0.5)
                    # Over the + of the tabs, which the press must not reach.
                    page.locator("#pane-scrim").tap(position={"x": width / 2, "y": 20})
                    expect(sheet).to_be_hidden()
                    expect(page.locator("#menu")).to_be_hidden()
                    expect(page.locator("#pane-head")).to_contain_text("Running, reserved")
                    page.get_by_role("button", name="Back to the spectrum").tap()
                    expect(pane).to_be_hidden()
                    expect(handle).to_be_visible()
                    # The lock's card rises from the bottom edge too; a press on its scrim tunes nothing.
                    vfo = page.locator("#freq").get_attribute("aria-valuenow")
                    page.locator("#plugin-chips .lock").tap()
                    card = page.locator("#plugin-card")
                    expect(card).to_contain_text("ADS-B holds receiver 1 at 1090.000 MHz")
                    box = card.bounding_box()
                    self.assertAlmostEqual(box["x"], 0, delta=0.5)
                    self.assertAlmostEqual(box["width"], width, delta=0.5)
                    self.assertAlmostEqual(box["y"] + box["height"], height, delta=0.5)
                    page.locator("#plugin-scrim").tap(position={"x": width / 4, "y": height / 3})
                    expect(card).to_be_hidden()
                    expect(page.locator("#freq")).to_have_attribute("aria-valuenow", vfo)
                    page.locator("#plugin-chips .lock").tap()
                    card.get_by_role("button", name="Show ADS-B").tap()
                    expect(pane).to_be_visible()
                    # + opens Decode, which the results would hide: the spectrum comes back under the menu.
                    page.get_by_role("button", name="Start a decoder").tap()
                    expect(page.locator("#menu-title")).to_have_text("Decode")
                    expect(page.locator("#menu")).to_be_visible()
                    expect(pane).to_be_hidden()
                    line = page.locator('#decode-list li[data-plugin="adsb"]')
                    expect(line).to_contain_text("Running")
                    line.get_by_role("switch", name="Run ADS-B").tap()        # for the next viewport
                    expect(line.get_by_role("switch", name="Run ADS-B")).not_to_be_checked()
                    expect(handle).to_be_hidden()

    def test_aprs_s_tab_shows_its_stations_or_its_journal_and_its_frequency_in_mhz(self):
        # APRS on the fake receiver's packets at 144.800 MHz, its channel within the span: its head says
        # where it decodes, its map draws the stations, and a switch under the map shows its stations or
        # its journal, each line with its TNC2 frame. Its Frequency, the band plan's, shows empty in MHz
        # until typed, and empty again gives it back to the plan.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        server = LocalServer(source=RtlSdrSource("aprs", program=FAKE_RTL_TCP))
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("aprs")
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                expect(page.locator('#pane-tabs [role="tab"]')).to_contain_text("APRS")
                expect(page.locator("#pane-head")).to_contain_text("The 144.800 MHz channel of the span")
                expect(page.locator("#pane-body .map canvas")).to_be_visible()
                expect(page.locator("#pane-body .map")).to_have_attribute("aria-label", re.compile(r"^Map of the stations\."))
                stations = page.get_by_role("button", name="Stations", exact=True)
                journal = page.get_by_role("button", name="Journal", exact=True)
                expect(stations).to_have_attribute("aria-pressed", "true")
                expect(page.locator("#pane-body tbody")).to_contain_text("QX0WX", timeout=CALLSIGN_WAIT_MS)
                journal.click()
                expect(journal).to_have_attribute("aria-pressed", "true")
                expect(page.locator("#pane-body tbody")).to_have_count(0)
                expect(page.locator("#pane-body ol.journal .frame").first).to_contain_text(">")
                # A station's message gets Reply, greyed, which opens Why?'s card; no other line does.
                reply = page.get_by_role("button", name="Reply to QX0MOB-9").first
                expect(reply).to_be_visible(timeout=CALLSIGN_WAIT_MS)
                self.assertEqual(page.locator("#pane-body ol.journal .reply").count(),
                                 page.locator("#pane-body ol.journal li", has_text="Message to").count())
                card = page.get_by_role("dialog", name="Transmission is off")
                reply.click()
                expect(card).to_be_visible()
                expect(page.locator("#pane-body ol.journal .reply[aria-expanded=true]")).to_have_count(1)
                page.wait_for_timeout(1500)     # new packets draw the journal again: the card stays
                expect(card).to_be_visible()
                page.keyboard.press("Escape")
                expect(card).to_be_hidden()
                expect(page.locator("#pane-body ol.journal .reply").first).to_be_attached()
                expect(page.locator("#pane-body ol.journal .reply[aria-expanded=true]")).to_have_count(0)
                stations.click()
                expect(page.locator("#pane-body tbody")).to_be_visible()
                page.get_by_role("button", name="APRS's settings").click()
                frequency = page.get_by_label("Frequency (MHz)", exact=True)       # not the centre frequency
                expect(frequency).to_have_value("")
                expect(frequency).to_have_attribute("placeholder", "144.800, the band plan's")
                frequency.fill("144.8")
                frequency.press("Enter")
                expect(frequency).to_have_value("144.800")
                frequency.fill("")
                frequency.press("Enter")
                expect(frequency).to_have_value("")
                expect(frequency).to_have_attribute("placeholder", "144.800, the band plan's")
                expect(page.locator("#pane-head")).to_contain_text("The 144.800 MHz channel of the span")

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_ft8_s_tab_shows_its_slots_its_clock_and_its_stations_by_band_on_the_map(self):
        # FT8, FT4 and WSPR (plugins.md, FT8 and WSPR's tab, band plan and suggestion): with 6 m's dials within
        # the span, the suggestion starts it on its channels; its head names them, the line under it shows FT8's
        # slot of UTC, FT4's and WSPR's, the stations come in the table under the map, their band and mode in the
        # map's legend, and the clock's offset once enough stations are heard.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            store = Store(self.enterContext(tempfile.TemporaryDirectory()))
            store.save(SETTINGS_FILE, {"antenna_position": {"latitude": -50.0, "longitude": -20.0}})
            # A rate at which the fake keeps pace with the wall clock.
            url = self.serve(RtlSdrSource("ft8", program=FAKE_RTL_TCP, centre_hz=50_200_000,
                                          sample_rate_hz=1_024_000), store=store)
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu
                suggestion = page.locator("#plugin-chips .plugin-suggest")
                expect(suggestion).to_have_text("Decode FT8, FT4 and WSPR")
                suggestion.click()
                expect(page.locator("#plugin-chips .plugin-chip")).to_have_text("FT8, FT4 and WSPR")
                head, slots = page.locator("#pane-head"), page.locator("#pane-slots")
                expect(head).to_contain_text("Running")
                expect(head).to_contain_text("WSPR 50.293 · FT8 50.313 · FT4 50.318 MHz")
                expect(slots.locator(".slot")).to_have_count(3)
                expect(slots.locator(".slot").first).to_contain_text(re.compile(r"^FT8 \d\d:\d\d:[0-5][05]\s*\d+ s$"))
                expect(slots.locator(".slot").nth(1)).to_contain_text(
                    re.compile(r"^FT4 \d\d:\d\d:([0-5][05]|[0-5][27]\.5)\s*\d+ s$"))
                expect(slots.locator(".slot").last).to_contain_text(re.compile(r"^WSPR \d\d:\d[02468]\s*\d+ s$"))
                expect(page.locator("#pane-body tbody")).to_contain_text("Q3SEA", timeout=40_000)
                legend = page.locator("#pane-body .map-legend li")
                expect(legend.first).to_have_text("6 m")
                expect(legend.nth(1)).to_have_text("FT8")
                # The fake's stations 0.2 s late on the clock: the median, once three are heard.
                expect(slots.locator(".slot-clock")).to_have_text(re.compile(r"^Clock \+0\.[1-3] s on \d+ stations$"),
                                                                  timeout=40_000)
                # Its stations' latitude and longitude left to the map, the locator saying where.
                headings = page.locator("#pane-body thead th")
                expect(headings.first).to_have_text(re.compile("^Call sign"))
                expect(headings.filter(has_text="Latitude")).to_have_count(0)
                expect(headings.filter(has_text="Locator")).to_have_count(1)
                # Listen to the VFO: its channel, whatever the band plan gives.
                page.get_by_role("button", name="FT8, FT4 and WSPR's settings").click()
                page.get_by_label("Listen", exact=True).select_option("vfo")
                expect(head).to_contain_text("The VFO's channel")
                # Its band hopping, a box per band under its heading: on without a reserved receiver, it moves
                # nothing, which the line says.
                page.get_by_label("Follow WSPR's band hopping", exact=True).check()
                expect(page.locator("#ps-ft8-hop_20m")).to_be_checked()
                expect(slots.locator(".slot-hop")).to_have_text(
                    "Band hopping moves a receiver reserved for it alone: stop, then start it reserved.")

    def test_ft8_decodes_a_recording_that_holds_one_of_its_channels(self):
        # A recording of the fictitious band around 6 m's FT8 dial, too narrow for FT4's and WSPR's, beside one of
        # another band: Decode offers the first alone under "On a recording…" and decodes it to its end, its
        # stations kept, without a line of slots, which are the clock's.
        started, rate_hz, seconds = 1_797_163_197.0, 8_000 * 3, 21      # a slot of 12:00:00 UTC whole, from 3 s before
        centre_hz = ft8_modulator.BAND_FT8_DIAL_HZ + ft8_modulator.AUDIO_CENTRE_HZ - 8_000
        band = ft8_modulator.Band(clock=lambda: started, snr_db=0.0)
        rng = np.random.default_rng(1)
        noise = 0.05 / math.sqrt(2) * (rng.normal(size=rate_hz * seconds) + 1j * rng.normal(size=rate_hz * seconds))
        samples = noise + band.samples(0.0, rate_hz, rate_hz * seconds, 0.05,
                                       ft8_modulator.BAND_FT8_DIAL_HZ - centre_hz)
        for browser in BROWSERS:
            folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
            for at_hz, sound in ((centre_hz, samples), (144_800_000.0, noise)):
                recording = IQRecording(folder, started, at_hz, rate_hz, hardware="a test", make_folder=False,
                                        report=lambda recording, event, value: None, datatype="cf32_le")
                recording.start()
                self.assertTrue(recording.write(sound.astype("<c8").tobytes(), at_hz, started + seconds, False))
                recording.stop()
                self.assertTrue(recording.join(10.0))
            url = self.serve(recordings=folder)
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                self.open_menu(page, "decode")
                line = page.locator('#decode-list li[data-plugin="ft8"]')
                line.get_by_role("switch", name="Run FT8, FT4 and WSPR").click()
                line.get_by_role("button", name="On a recording…").click()
                expect(line).to_contain_text("I/Q recordings that FT8, FT4 and WSPR can decode")
                rows = line.locator(".start-recordings li")
                expect(rows).to_have_count(1)
                expect(rows).to_contain_text(f"24 kS/s {DOT} 0:{seconds}")
                expect(line).to_contain_text("1 other I/Q recording does not hold what it decodes.")
                rows.get_by_role("button", name=re.compile(r"^Decode the recording of ")).click()
                head = page.locator("#pane-head")
                expect(head).to_contain_text("Decoded to its end", timeout=CALLSIGN_WAIT_MS)
                expect(page.locator("#pane-body tbody")).to_contain_text("Q3SEA")
                expect(page.locator("#pane-slots")).to_be_hidden()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_lora_s_and_the_ism_sensors_suggestions_show_whole_together_on_a_phone(self):
        # LoRa APRS's 433.900 MHz lies beside the sensors' 433.920 MHz: both buttons, each with its whole text,
        # within the screen and apart.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        url = self.serve(RtlSdrSource("lora", program=FAKE_RTL_TCP, centre_hz=434_000_000, sample_rate_hz=1_024_000))
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1, **PHONE) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu
                buttons = page.locator("#plugin-chips .plugin-suggest")
                expect(buttons).to_have_text(["Decode ISM sensors 433.920", "Decode LoRa"])
                first, second = (button.bounding_box() for button in buttons.all())
                for box in (first, second):
                    self.assertGreaterEqual(box["x"], 0)
                    self.assertLessEqual(box["x"] + box["width"], page.viewport_size["width"])
                self.assertTrue(first["x"] + first["width"] <= second["x"] or first["y"] + first["height"] <= second["y"],
                                (first, second))
                self.assertEqual(buttons.evaluate_all("all => all.map((b) => b.scrollWidth - b.clientWidth)"), [0, 0])

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_lora_s_tab_shows_its_channels_its_formats_and_its_stations_on_the_map(self):
        # LoRa (plugins.md, LoRa's tab, layout A), started by its suggestion on the band plan's channels; then,
        # LoRa APRS unticked, its free channel's raw frame alone, without a map; ticked again, LoRa APRS's
        # gateway, placed, the map over Stations | Journal, the formats' headings in one table, the legend, a
        # station's card, which takes no name, and each journal line's format and sender.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            url = self.serve(RtlSdrSource("lora", program=FAKE_RTL_TCP, centre_hz=434_000_000,
                                          sample_rate_hz=1_024_000))
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu
                page.locator("#plugin-chips .plugin-suggest", has_text="Decode LoRa").click()
                line, body = page.locator("#pane-slots"), page.locator("#pane-body")
                expect(line).to_have_text("2 channels: LoRa APRS 433.775, 433.900")
                page.get_by_role("button", name="LoRa's settings").click()
                known = page.locator("#pane-settings").get_by_role("checkbox", name="LoRa APRS", exact=True)
                known.uncheck()
                page.locator("#ps-lora-free_spreading").select_option("8")
                frequency = page.locator("#ps-lora-free_hz")
                expect(frequency).to_have_value("")
                expect(frequency).to_have_attribute("placeholder", "Off")
                frequency.fill("433.975")
                frequency.press("Enter")
                expect(line).to_have_text("1 channel: free 433.975")
                expect(body.locator("tr.group")).to_have_text(["Other"], timeout=40_000)
                expect(body.locator("tbody tr[data-key]")).to_contain_text("sync word 0x57, 12 bytes")
                expect(body.locator(".map-legend")).to_have_count(0)
                known.check()
                expect(line).to_have_text("3 channels: LoRa APRS 433.775, 433.900 · free 433.975")
                expect(body.locator("tr.group")).to_have_text(["LoRa APRS", "Other"], timeout=40_000)
                frequency.fill("")      # off again
                frequency.press("Enter")
                expect(line).to_have_text("2 channels: LoRa APRS 433.775, 433.900")
                expect(body.locator(".map-legend li")).to_have_text(["LoRa APRS"])
                expect(body.locator("thead")).to_have_count(1)
                page.get_by_role("button", name="LoRa's settings").click()
                gateway = body.locator("tbody tr", has_text="Q3LMN-10")
                expect(gateway).to_contain_text("433.775")
                pick = gateway.locator(".pick")
                expect(pick).to_have_attribute("aria-label", "Q3LMN-10: select it on the map, its details")
                pick.click()
                card = page.locator("#plugin-card")
                expect(card).to_contain_text("Spreading factor")
                expect(card.locator("input")).to_have_count(0)
                card.get_by_role("button", name="Close").click()
                expect(card).to_be_hidden()
                expect(pick).to_be_focused()
                self.assert_card_fits_a_short_window(page, pick)
                body.get_by_role("button", name="Journal", exact=True).click()
                first = body.locator("ol.journal li", has_text="LoRa APRS").first
                expect(first.locator(".who")).to_have_text("Q3LMN-10")

    def selection_pixels(self, page) -> int:
        """The pixels of the pane's map in the selection's blue, blended with the map under them."""
        return page.locator("#pane-body .map canvas").evaluate("""(canvas) => {
            const { data } = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height);
            let n = 0;
            for (let i = 0; i < data.length; i += 4) {
              if (data[i + 2] - data[i] >= 12 && data[i + 2] - data[i + 1] >= 5) n += 1;
            }
            return n;
          }""")

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_navtex_s_tab_shows_its_messages_by_type_and_its_stations_on_the_map(self):
        # NAVTEX (plugins.md, NAVTEX's tab), started by its suggestion at 612 kHz: the frequencies decoded under its
        # head, a mast per probable station over Messages | Journal, the messages under their types' headings, a
        # message's card with its text and its station's name, which the user changes; then a phone's three views.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            store = Store(self.enterContext(tempfile.TemporaryDirectory()))
            store.save(SETTINGS_FILE, {"antenna_position": {"latitude": 45.0, "longitude": -20.0}})
            source = RtlSdrSource("navtex", program=FAKE_RTL_TCP, centre_hz=145_000_000, sample_rate_hz=1_024_000)
            source.configure({"hf_input": "q", "centre_hz": 612_000})
            url = self.serve(source, store=store)
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu
                page.locator("#plugin-chips .plugin-suggest", has_text="Decode NAVTEX").click()
                line, body, card = page.locator("#pane-slots"), page.locator("#pane-body"), page.locator("#plugin-card")
                expect(line).to_have_text("518 and 490 kHz decoded \u00b7 4209.5 kHz outside the span")
                expect(body.locator("tr.group")).to_have_text(
                    ["Search and rescue", "Navigational warnings", "Weather warnings", "Forecasts"], timeout=90_000)
                expect(body.locator(".map")).to_be_visible()
                expect(body.locator("thead")).to_have_count(1)
                expect(body.locator("thead th")).to_have_text(["Station", "Identity", "kHz", "Copy", "Seen", "Message"])
                buoy, sea = body.locator('tr[data-key="518 SA12"]'), body.locator('tr[data-key="518 SE05"]')
                expect(buoy).to_contain_text("PinnebergSA12518Whole")
                expect(buoy).to_contain_text("TEST BUOY UNLIT 45-12.3S 120-04.5W.")
                pick = buoy.locator(".pick")
                expect(pick).to_have_attribute("aria-label", "Pinneberg: select it on the map, its details and name")
                canvas = body.locator(".map canvas")
                # The selection's blue in the map's right half, where the stations stand, the antenna and its range
                # rings, in the same blue, on the left.
                blue = """(canvas) => {
                    const half = Math.round(canvas.width / 2);
                    const { data } = canvas.getContext('2d').getImageData(half, 0, half, canvas.height);
                    let n = 0;
                    for (let i = 0; i < data.length; i += 4) {
                      if ([0x59, 0xa7, 0xff].every((value, at) => Math.abs(data[i + at] - value) <= 40)) n += 1;
                    }
                    return n;
                  }"""
                self.assertLess(canvas.evaluate(blue), 10)
                pick.click()
                # The view holds the far stations: the chosen one's mast and name turn blue where they stand.
                deadline = time.monotonic() + 10
                while canvas.evaluate(blue) < 30 and time.monotonic() < deadline:
                    page.wait_for_timeout(100)
                self.assertGreaterEqual(canvas.evaluate(blue), 30)
                expect(card.locator("h3")).to_have_text("Pinneberg \u00b7 SA12")
                expect(card).to_contain_text("StationLetter S, probable")
                self.assertEqual(card.bounding_box()["width"], 460)
                expect(card.locator(".long dd")).to_have_text("TEST BUOY UNLIT\n45-12.3S 120-04.5W.", use_inner_text=True)
                expect(body.locator("tr.picked")).to_have_count(1)
                name = card.get_by_label("Name of 518 kHz's station S")
                expect(name).to_have_attribute("placeholder", "Pinneberg")
                name.fill("The far cape")
                card.get_by_role("button", name="Save").click()
                expect(card).to_be_hidden()
                # Its station's two messages, picked out once the card is closed, and both renamed.
                expect(body.locator("tr.picked")).to_have_count(2)
                expect(sea).to_contain_text("The far cape")
                self.assert_card_fits_a_short_window(page, pick)
                expect(body.locator("tr.picked")).to_have_count(2)
                body.locator('tr[data-key="490 TB03"] .pick').click()
                expect(card.locator("h3")).to_have_text("Niton \u00b7 TB03")
                expect(body.locator("tr.picked")).to_have_attribute("data-key", "490 TB03")
                page.keyboard.press("Escape")
                expect(card).to_be_hidden()
                expect(body.locator("tr.picked")).to_have_attribute("data-key", "490 TB03")
                body.get_by_role("button", name="Journal", exact=True).click()
                first = body.locator("ol.journal li", has_text="SA12").first
                expect(first.locator(".who")).to_have_text("SA12 The far cape")
                expect(first.locator(".format")).to_have_text("518")
                expect(first).to_contain_text("Navigational warning, ")
                page.set_viewport_size({"width": 390, "height": 700})
                views = body.locator(".map-switch button")
                expect(views).to_have_text(["Map", "Messages", "Journal"])
                views.nth(1).click()
                expect(body.locator("thead th")).to_have_text(["Station", "Seen", "Message"])
                self.assertTrue(body.evaluate("node => node.scrollWidth <= node.clientWidth"))

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_acars_s_tab_shows_its_messages_then_its_aircraft_which_take_names(self):
        # ACARS (plugins.md, ACARS's tab), started from Decode, as nothing suggests it: the channels decoded under its
        # head; its messages, the aircraft and the type over the text line for line, one without a text dimmed, a
        # controller's and a pilot's in words over it, with what the answer answers and a call for help in amber; its
        # aircraft, the latest message on one line, a press opening a card with it whole and a name, which the messages
        # show too; its map above them once an aircraft gave its position; then a phone's columns and its map, last.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            store = Store(self.enterContext(tempfile.TemporaryDirectory()))
            source = RtlSdrSource("acars", program=FAKE_RTL_TCP, centre_hz=131_900_000, sample_rate_hz=1_024_000)
            url = self.serve(source, store=store)
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                page.keyboard.press("5")
                entry = page.locator('#decode-list li[data-plugin="acars"]')
                entry.get_by_role("switch", name="Run ACARS").click()
                entry.locator('button[data-action="start"][data-how="run"]').click()
                line, body, card = page.locator("#pane-slots"), page.locator("#pane-body"), page.locator("#plugin-card")
                expect(line).to_have_text(
                    "131.525, 131.725 and 131.825 MHz decoded · 136.850 to 136.975 MHz outside the span")
                expect(body.locator(".map-switch button")).to_have_text(["Messages", "Aircraft"])
                expect(body.locator(".map-switch button").first).to_have_attribute("aria-pressed", "true")
                messages = body.locator("ol.journal li.acars")
                wind = messages.filter(has_text="GATE 12").first
                expect(wind.locator("p")).to_have_text("To QQ-ABC Cabin printer", timeout=CALLSIGN_WAIT_MS)
                expect(wind.locator("pre")).to_have_text("TEST WIND 270/45\nGATE 12", use_inner_text=True)
                expect(messages.filter(has_text="Weather request").first.locator("p")).to_have_text(
                    "QQ-TST XX0123 Weather request", timeout=CALLSIGN_WAIT_MS)
                bare = messages.filter(has_text="Link test").first
                expect(bare).to_have_class("acars bare", timeout=CALLSIGN_WAIT_MS)
                expect(bare.locator("pre")).to_have_count(0)
                off = messages.filter(has_text="Took off").first
                expect(off.locator("p.says")).to_have_text("Took off at 12:14 · ZZAA to ZZBB", timeout=CALLSIGN_WAIT_MS)
                expect(off.locator("pre")).to_have_text("ZZAAZZBB12140268")
                station = messages.filter(has_text="TEST STATION").first
                expect(station.locator("p")).to_have_text("Ground station", timeout=CALLSIGN_WAIT_MS)
                placed = messages.filter(has_text="Position report").first
                expect(placed.locator("p.says")).to_have_text(re.compile(
                    r"^45\.6200, -34\.3500 · 37,000 ft at \d\d:22:07 UTC · next 46\.5000, -40\.0000 at \d\d:51 UTC$"),
                    timeout=CALLSIGN_WAIT_MS)
                # Whichever of the two exchanges is heard whole.
                answered = messages.filter(has_text="WILCO").filter(has_text="Answers").first
                expect(answered.locator("p")).to_have_text([
                    "QQ-XYZ XX0789 Pilots' message", "WILCO",
                    re.compile(r"^Answers: CLIMB TO AND MAINTAIN FL3[57]0 / REPORT LEVEL FL3[57]0$")],
                    timeout=CALLSIGN_WAIT_MS)
                expect(answered.locator("pre")).to_have_text(re.compile(r"^/ZZZZCAA\.AT1\.QQ-XYZ[0-9A-F]+$"))
                expect(messages.filter(has_text="Controllers' message").first.locator("p.says")).to_have_text([
                    re.compile("^CLIMB TO AND MAINTAIN FL3"), re.compile("^REPORT LEVEL FL3")])
                call = messages.filter(has_text="PAN PAN PAN").first
                expect(call.locator("p.says")).to_have_text(["PAN PAN PAN", "DESCENDING TO FL100"],
                                                            timeout=CALLSIGN_WAIT_MS)
                expect(call.locator("mark")).to_have_text(["PAN PAN PAN"])
                self.assertEqual(call.locator("mark").evaluate("node => getComputedStyle(node).color"),
                                 page.locator("body").evaluate(
                                     """node => { const each = document.createElement("i"); node.append(each);
                                         each.style.color = "var(--warn)"; const { color } = getComputedStyle(each);
                                         each.remove(); return color; }"""))
                expect(body.locator("canvas").first).to_be_visible()        # the map, above the messages still shown
                expect(body.locator(".map-switch button")).to_have_text(["Messages", "Aircraft"])
                body.get_by_role("button", name="Aircraft", exact=True).first.click()
                expect(body.locator("thead th")).to_have_text(["Aircraft", "Flight", "Messages", "Seen", "Message"])
                expect(body.locator("tbody tr")).to_have_count(3)
                expect(body.locator("tr.group")).to_have_count(0)
                abc = body.locator('tr[data-key="QQ-ABC"]')
                expect(abc).to_contain_text("QQ-ABCXX0456")
                expect(body.locator("tbody")).not_to_contain_text(re.compile("ADS|ZZAAZZBB"))   # the reports in words
                pick = abc.locator(".pick")
                expect(pick).to_have_attribute("aria-label", "QQ-ABC: select it on the map, its details and name")
                pick.click()
                expect(card.locator("h3")).to_have_text("QQ-ABC")
                expect(abc).to_have_class("picked")
                expect(card).to_contain_text("FlightXX0456")
                expect(card).to_contain_text("Position45.6200, -34.3500Reported at")
                expect(card).to_contain_text("Altitude37,000 ftSpeed468 ktTrack287°Next point46.5000, -40.0000 at")
                expect(card.locator(".long dd")).to_contain_text(re.compile("TEST|ADS"))
                name = card.get_by_label("Name", exact=True)
                expect(name).to_be_focused()
                name.fill("The mail")
                card.get_by_role("button", name="Save").click()
                expect(card).to_be_hidden()
                expect(pick).to_have_text("The mail")
                expect(abc).to_have_class("picked")         # selected on the map too
                body.locator('tr[data-key="QQ-TST"] .pick').click()
                expect(card).to_contain_text("RouteZZAA to ZZBBTook off12:14Latest")
                page.keyboard.press("Escape")
                body.locator('tr[data-key="QQ-XYZ"] .pick').click()
                says = card.locator("div.wide").first       # across the card
                expect(says).to_contain_text(re.compile("^Says(CLIMB|WILCO|PAN)"))
                self.assertGreater(says.bounding_box()["width"], 400)
                page.keyboard.press("Escape")
                expect(card).to_be_hidden()
                self.assert_card_fits_a_short_window(page, pick)
                page.get_by_role("button", name="The whole window for the decoders").click()    # all at once, no switch
                expect(body.locator(".map-switch")).to_have_count(0)
                expect(body.locator("canvas").first).to_be_visible()
                expect(body.locator("table")).to_be_visible()
                expect(messages.first).to_be_visible()
                page.get_by_role("button", name="Share the window with the spectrum").click()
                body.get_by_role("button", name="Messages", exact=True).first.click()
                expect(messages.filter(has_text="GATE 12").first.locator(".who")).to_have_text("The mail")
                page.set_viewport_size({"width": 390, "height": 700})
                body.get_by_role("button", name="Aircraft", exact=True).first.click()
                expect(body.locator("thead th")).to_have_text(["Aircraft", "Seen", "Message"])
                self.assertTrue(body.evaluate("node => node.scrollWidth <= node.clientWidth"))
                views = body.locator(".map-switch button")
                expect(views).to_have_text(["Messages", "Aircraft", "Map"])
                expect(body.locator("canvas").first).to_be_hidden()
                views.last.click()
                expect(body.locator("canvas").first).to_be_visible()
                expect(body.locator("table")).to_be_hidden()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_acars_decodes_vdl_mode_2_on_the_channels_ticked_six_at_once(self):
        # Its second link (plugins.md, ACARS's tab): the six channels ticked at first, a seventh left out in amber until
        # another gives it its place; the settings' boxes, those of the band plan in use alone, in two columns, on a
        # phone too; an aircraft's card, with its ICAO address and the link.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        classic = "131.525, 131.725 and 131.825 MHz outside the span"
        for browser in BROWSERS:
            url = self.serve(RtlSdrSource("acars-vdl2", program=FAKE_RTL_TCP, centre_hz=137_025_000,
                                          sample_rate_hz=1_024_000))
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                page.keyboard.press("5")
                entry = page.locator('#decode-list li[data-plugin="acars"]')
                entry.get_by_role("switch", name="Run ACARS").click()
                expect(entry).to_contain_text("Reserved and set to its channels at 131.525, 131.725 and 131.825 MHz.")
                entry.locator('button[data-action="start"][data-how="run"]').click()
                line, body, panel = (page.locator(each) for each in ("#pane-slots", "#pane-body", "#pane-settings"))
                warned = line.locator(".slot-hop.warn")
                expect(line).to_have_text(f"136.850 to 136.975 MHz decoded · {classic}")
                expect(warned).to_have_count(0)
                wind = body.locator("ol.journal li.acars").filter(has_text="GATE 12").first
                expect(wind.locator("p")).to_have_text("To QQ-ABC Cabin printer", timeout=CALLSIGN_WAIT_MS)
                page.get_by_role("button", name="ACARS's settings").click()
                expect(panel.locator("legend")).to_have_text([
                    "ACARS channels", "VDL Mode 2 channels", "Another channel", "Reserved receiver",
                    "Private correspondence"])
                known, digital = panel.locator("fieldset").nth(0), panel.locator("fieldset").nth(1)
                expect(known.locator("label")).to_have_text(["131.525 MHz", "131.725 MHz", "131.825 MHz"])
                self.assertEqual(known.locator("input").evaluate_all("all => all.map((box) => box.checked)"), [True] * 3)
                expect(digital.locator("label")).to_have_text(
                    [f"136.{kilohertz} MHz" for kilohertz in range(975, 674, -25)])
                self.assertEqual(digital.locator("input").evaluate_all("all => all.map((box) => box.checked)"),
                                 [True] * 6 + [False] * 7)
                expect(digital.locator(".note")).to_have_text("Six are decoded at once at most, from the top.")
                expect(panel.locator("fieldset").nth(2)).to_contain_text("Decoded as ACARS and as VDL Mode 2.")
                digital.get_by_role("checkbox", name="136.725 MHz").check()
                expect(line).to_have_text(
                    f"136.850 to 136.975 MHz decoded · 136.725 MHz left out, six at once at most · {classic}")
                expect(warned).to_have_count(1)
                digital.get_by_role("checkbox", name="136.975 MHz").uncheck()
                expect(line).to_have_text(f"136.725 and 136.850 to 136.950 MHz decoded · {classic}")
                expect(warned).to_have_count(0)
                band = panel.get_by_label("Band", exact=True)
                expect(band.locator("option")).to_have_text(["131 MHz, ACARS", "136 MHz, VDL Mode 2"])
                expect(band).to_have_value("131")
                columns = """all => new Set(all.map((label) => label.getBoundingClientRect().left)).size"""
                self.assertEqual(digital.locator("label").evaluate_all(columns), 2)
                page.keyboard.press("Escape")
                expect(panel).to_be_hidden()
                body.get_by_role("button", name="Aircraft", exact=True).first.click()
                body.locator('tr[data-key="QQ-ABC"] .pick').click()
                card = page.locator("#plugin-card")
                expect(card).to_contain_text("RegistrationQQ-ABCICAO addressF01B44Flight")
                on = card.locator("div.wide").first
                expect(on).to_have_text(re.compile(r"^Received on136\.(875|925) MHz, VDL Mode 2$"))
                page.keyboard.press("Escape")
                expect(card).to_be_hidden()
                page.set_viewport_size({"width": 390, "height": 700})
                page.get_by_role("button", name="ACARS's settings").click()
                self.assertEqual(digital.locator("label").evaluate_all(columns), 2)
                self.assertTrue(panel.evaluate("node => node.scrollWidth <= node.clientWidth"))

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_meshtastic_shows_encrypted_until_its_default_channel_is_ticked(self):
        # LoRa's second format (plugins.md, Where LoRa stands, pull request 7a): unticked at first under the line on
        # private correspondence, then its nodes by their number, encrypted; its default channel's box brings the
        # buoy's name, its position on the map and its text, the other node's channel staying encrypted. Its position is
        # rounded: its cell is drawn once it is selected, and its card says how far it may be. A harbour that came
        # through the internet says so and has no place on the map, its long name cut but in its card.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            server = LocalServer(source=RtlSdrSource("lora-mesh", program=FAKE_RTL_TCP, centre_hz=434_100_000,
                                                     sample_rate_hz=1_024_000))
            server.start()
            self.addCleanup(server.stop)
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu
                page.locator("#plugin-chips .plugin-suggest", has_text="Decode LoRa").click()
                line, body = page.locator("#pane-slots"), page.locator("#pane-body")
                page.get_by_role("button", name="LoRa's settings").click()
                private = page.locator('#pane-settings fieldset[data-group="Private correspondence"]')
                expect(private.locator(".note")).to_have_text(
                    "Intercepting, using or disclosing private correspondence is an offence in many countries.")
                mesh = private.get_by_role("checkbox", name="Meshtastic", exact=True)
                default = private.get_by_role("checkbox", name="Its default channel, whose key is public")
                expect(mesh).not_to_be_checked()
                expect(default).not_to_be_checked()
                mesh.check()
                expect(line).to_have_text("3 channels: LoRa APRS 433.775, 433.900 \u00b7 Meshtastic 433.875")
                expect(body.locator("tr.group")).to_have_text(["Meshtastic"], timeout=40_000)
                boat, buoy = body.locator("tbody tr", has_text="!0c0ffee1"), body.locator("tbody tr", has_text="!0badf00d")
                expect(boat).to_contain_text("encrypted", timeout=40_000)
                expect(buoy).to_contain_text("encrypted", timeout=40_000)
                expect(body.locator(".map-legend")).to_have_count(0)
                default.check()
                expect(buoy).to_contain_text("Buoy north", timeout=40_000)
                expect(body.locator(".map-legend li")).to_have_text(["Meshtastic"], timeout=40_000)
                expect(buoy).to_contain_text("battery 81%", timeout=40_000)
                expect(boat).to_contain_text("encrypted")
                page.get_by_role("button", name="LoRa's settings").click()
                name = "Harbour at the far end of the long bays"
                harbour = body.locator("tbody tr", has_text="Harbour")
                expect(harbour).to_contain_text("via the internet", timeout=40_000)
                pick = harbour.locator(".pick")
                expect(pick).to_have_attribute("aria-label", f"{name}: select it on the map, its details")
                self.assertTrue(pick.evaluate("node => node.scrollWidth > node.clientWidth"))
                pick.click()
                card = page.locator("#plugin-card")
                expect(card.locator("h3")).to_have_text(name)
                expect(card).to_contain_text("Heardvia the internet")
                expect(card).not_to_contain_text("Latitude")
                self.assertTrue(card.locator("h3").evaluate("node => node.scrollWidth <= node.clientWidth"))
                page.keyboard.press("Escape")
                buoy.locator(".pick").click()
                expect(card).to_contain_text(re.compile("Position within1.9 NM"))
                page.keyboard.press("Escape")
                expect(card).to_be_hidden()
                for _ in range(3):
                    body.get_by_role("button", name="Zoom in").click()
                    page.wait_for_timeout(500)      # the glide ends
                chosen = self.selection_pixels(page)
                pick.click()        # the harbour, which the map does not draw
                page.keyboard.press("Escape")
                page.wait_for_timeout(500)
                self.assertGreater(chosen, self.selection_pixels(page) + 5_000)
                body.get_by_role("button", name="Journal", exact=True).click()
                said = body.locator("ol.journal li", has_text='Text to all: "Sea calm, all well"').first
                expect(said).to_be_visible(timeout=40_000)
                # By its number while its name has not been read.
                expect(said.locator(".who")).to_have_text(re.compile("^(Buoy north|!0badf00d)$"))
                expect(body.locator("ol.journal")).not_to_contain_text("Made up")
                expect(body.locator("ol.journal li", has_text="within 1.9 NM").first).to_be_visible(timeout=40_000)
                far = body.locator("ol.journal li", has_text="Position -30.20000").first
                expect(far).to_contain_text("via the internet", timeout=40_000)
                self.assertLessEqual(far.locator(".who").bounding_box()["width"], 181)
                # A name that fits shows whole however long its line is, on a phone's width too.
                page.set_viewport_size({"width": 390, "height": 700})
                placed = body.locator("ol.journal li", has_text="within 1.9 NM").first.locator(".who")
                expect(placed).to_be_visible()
                self.assertTrue(placed.evaluate("node => node.scrollWidth <= node.clientWidth + 1"))
            # Before the next browser's: three at once on one computer lose the frames that this waits for.
            server.stop()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_a_key_typed_for_lora_reads_its_channel_and_is_never_shown_again(self):
        # LoRa's keys (plugins.md, pull request 7b): typed in the settings, under the line on private correspondence,
        # by its channel's name; refused, then kept, its channel's text read; only its name and kind left, in the
        # page and after a reload; replaced, then removed by a second press.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        typed = base64.b64encode(lora_modulator.MESH_KEY).decode()
        for browser in BROWSERS:
            server = LocalServer(source=RtlSdrSource("lora-mesh", program=FAKE_RTL_TCP, centre_hz=434_100_000,
                                                     sample_rate_hz=1_024_000))
            server.start()
            self.addCleanup(server.stop)
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu
                page.locator("#plugin-chips .plugin-suggest", has_text="Decode LoRa").click()
                body, panel = page.locator("#pane-body"), page.locator("#pane-settings")
                page.get_by_role("button", name="LoRa's settings").click()
                expect(panel.locator("fieldset legend")).to_have_text(
                    ["Formats", "Private correspondence", "Keys", "Free channel", "Reserved receiver"])
                keys = panel.locator("fieldset.lora-keys")
                expect(keys.locator(".key-list")).to_have_text("No key.")
                # Its outputs, off, and what they hold once a key is saved.
                expect(panel.locator(".output-row label")).to_have_text(["KISS, LoRa APRS alone", "JSON, every frame"])
                expect(panel.locator(".output-status")).to_have_text(["Off", "Off"])
                clear = panel.get_by_text("What your keys decrypt is written there in the clear.")
                expect(clear).to_be_hidden()
                panel.get_by_role("checkbox", name="Meshtastic", exact=True).check()
                add = keys.get_by_role("button", name="Add a key…")
                add.click()
                name, key = keys.get_by_label("Channel name"), keys.get_by_label("Key", exact=True)
                expect(name).to_be_focused()
                expect(key).to_have_attribute("type", "password")
                save, said = keys.get_by_role("button", name="Save"), keys.get_by_role("status")
                save.click()
                expect(said).to_have_text("Type the channel's name, as in its application.")
                name.fill("Boats")
                key.fill("typo")
                key.press("Enter")
                expect(said).to_contain_text("Refused: the key is 16 or 32 bytes in base64")
                # Another setting changed meanwhile draws the settings again: what was typed stays.
                panel.get_by_role("checkbox", name="LoRa APRS", exact=True).uncheck()
                expect(name).to_have_value("Boats")
                key.fill(typed)
                save.click()
                expect(keys.locator(".key > div")).to_have_text(["BoatsMeshtastic channel"])
                expect(add).to_be_focused()
                expect(clear).to_be_visible()
                boat = body.locator("tbody tr", has_text="!0c0ffee1")
                expect(boat).to_contain_text("Boats", timeout=40_000)
                # Closing the settings forgets what was typed in the form.
                keys.get_by_role("button", name="Replace Boats").click()
                expect(key).to_be_focused()
                expect(name).to_have_value("Boats")
                key.fill("half typed")
                key.press("Escape")
                expect(key).to_have_count(0)
                expect(panel).to_be_visible()
                keys.get_by_role("button", name="Replace Boats").click()
                expect(key).to_have_value("")
                key.fill("half typed")
                page.get_by_role("button", name="LoRa's settings").click()
                expect(panel).to_be_hidden()
                expect(body.locator("ol.journal")).to_contain_text("Made up", timeout=40_000)
                page.reload()
                page.locator("#plugin-chips .plugin-chip", has_text="LoRa").click()
                page.get_by_role("button", name="LoRa's settings").click()
                expect(keys.locator(".key > div")).to_have_text(["BoatsMeshtastic channel"])
                for form in (typed, lora_modulator.MESH_KEY.hex(), "half typed"):
                    self.assertNotIn(form, page.content())
                keys.get_by_role("button", name="Remove Boats").click()
                again = keys.get_by_role("button", name="Press again to remove Boats")
                expect(again).to_be_focused()
                again.click()
                expect(keys.locator(".key-list")).to_have_text("No key.")
            server.stop()       # before the next browser's, as above

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_a_key_that_got_no_answer_stays_in_its_form(self):
        # The connection lost between Save and the engine's answer (plugins.md, LoRa's keys): a key replaced under its
        # own name, whose message never arrived, stays typed, and Save sends it again; a new one that arrived closes
        # the form once the connection is back. Closing the settings still forgets what was typed.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        first, second = (base64.b64encode(bytes(range(start, start + 16))).decode() for start in (0x41, 0x61))
        for browser in BROWSERS:
            server = LocalServer(source=RtlSdrSource("lora-mesh", program=FAKE_RTL_TCP, centre_hz=434_100_000,
                                                     sample_rate_hz=1_024_000))
            server.start()
            self.addCleanup(server.stop)
            server.start_plugin("lora")
            cut: list[bool] = []        # whether the next key's message reaches the engine before the connection goes

            def route(socket, cut=cut) -> None:
                engine = socket.connect_to_server()

                def sent(message) -> None:
                    lost = isinstance(message, str) and '"lora_keys"' in message and bool(cut)
                    if not lost or cut[0]:
                        engine.send(message)
                    if lost:
                        cut.clear()
                        socket.close(code=1012)

                socket.on_message(sent)

            def held(server=server) -> list[str]:
                assert server._engine is not None
                return [bytes.fromhex(key["key"]).decode() for key in server._engine._lora_keys.stored()]

            with self.subTest(browser=browser):
                context = self.browsers[browser].new_context()
                self.addCleanup(context.close)
                errors: list[str] = []
                page = self.watched_page(context, browser, errors)
                page.route_web_socket(re.compile(r"/stream$"), route)
                page.goto(server.url)
                page.keyboard.press("Escape")       # the Receivers menu
                page.locator("#plugin-chips .plugin-chip", has_text="LoRa").click()
                page.get_by_role("button", name="LoRa's settings").click()
                keys = page.locator("#pane-settings fieldset.lora-keys")
                name, key = keys.get_by_label("Channel name"), keys.get_by_label("Key", exact=True)
                save, said = keys.get_by_role("button", name="Save"), keys.get_by_role("status")
                keys.get_by_role("button", name="Add a key\u2026").click()
                name.fill("Boats")
                key.fill(first)
                cut.append(True)
                save.click()        # it arrives, its answer does not: a name that no key had tells
                expect(keys.locator(".key > div")).to_have_text(["BoatsMeshtastic channel"], timeout=20_000)
                expect(key).to_have_count(0)
                expect(said).to_be_hidden()
                self.assertEqual(held(), ["ABCDEFGHIJKLMNOP"])
                keys.get_by_role("button", name="Replace Boats").click()
                key.fill(second)
                cut.append(False)
                save.click()
                expect(said).to_have_text("No answer: the connection was lost. Press Save again.")
                # Back: the form is as it was.
                expect(page.locator("#status")).to_contain_text("1.024 MS/s", timeout=20_000)
                expect(key).to_have_value(second)
                expect(said).to_have_text("No answer: the connection was lost. Press Save again.")
                self.assertEqual(held(), ["ABCDEFGHIJKLMNOP"])
                save.click()
                expect(key).to_have_count(0)
                expect(said).to_be_hidden()
                self.assertEqual(held(), ["abcdefghijklmnop"])
                keys.get_by_role("button", name="Replace Boats").click()
                key.fill(first)
                cut.append(False)
                save.click()
                expect(said).to_contain_text("No answer")
                expect(page.locator("#status")).to_contain_text("1.024 MS/s", timeout=20_000)
                page.wait_for_timeout(500)      # the keys' names came again too
                page.get_by_role("button", name="LoRa's settings").click()
                expect(page.locator("#pane-settings")).to_be_hidden()
                page.get_by_role("button", name="LoRa's settings").click()
                expect(said).to_have_text("The connection was lost before the latest key was answered: type it again.")
                keys.get_by_role("button", name="Replace Boats").click()
                expect(key).to_have_value("")
                expect(said).to_be_hidden()
                for typed in (first, second):
                    self.assertNotIn(typed, page.content())
                self.assertEqual(errors, [])
                context.close()
            server.stop()       # before the next browser's, as above

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_a_decoder_or_a_receiver_gone_while_away_takes_its_settings_and_the_key_typed(self):
        # The settings stay open over a connection lost, but not those of a decoder stopped meanwhile, nor of a
        # receiver removed meanwhile, nor of another receiver than the one shown: they close, the key typed forgotten.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program and the radio's process import from
        typed = base64.b64encode(bytes(range(0x41, 0x51))).decode()
        cases = ("decoder stopped", "receiver removed", "receiver not the first")
        for browser, case in itertools.product(BROWSERS, cases):
            source = RtlSdrSource("lora-mesh", program=FAKE_RTL_TCP, centre_hz=434_100_000, sample_rate_hz=1_024_000)
            alone = case == "decoder stopped"
            server = LocalServer(source=source) if alone else LocalServer(more_sources=[source])
            server.start()
            self.addCleanup(server.stop)
            away = threading.Event()

            def route(socket, away=away) -> None:
                if away.is_set():
                    socket.close(code=1012)
                    return
                engine = socket.connect_to_server()

                def sent(message) -> None:
                    if isinstance(message, str) and '"lora_keys"' in message:
                        away.set()
                        socket.close(code=1012)
                    else:
                        engine.send(message)

                socket.on_message(sent)

            with self.subTest(browser=browser, case=case):
                context = self.browsers[browser].new_context()
                self.addCleanup(context.close)
                errors: list[str] = []
                page = self.watched_page(context, browser, errors)
                page.route_web_socket(re.compile(r"/stream$"), route)
                page.goto(server.url)
                if not alone:
                    self.open_menu(page, "receiver")
                    page.locator('#radio-cards button[aria-label^="Show receiver"]').click()
                    expect(page.locator("#radio-chip")).to_contain_text("RTL-SDR")
                page.keyboard.press("Escape")       # the Receivers menu
                page.locator("#plugin-chips .plugin-suggest", has_text="Decode LoRa").click()
                page.get_by_role("button", name="LoRa's settings").click()
                panel = page.locator("#pane-settings")
                keys = panel.locator("fieldset.lora-keys")
                keys.get_by_role("button", name="Add a key\u2026").click()
                keys.get_by_label("Channel name").fill("Boats")
                field = keys.get_by_label("Key", exact=True)
                field.fill(typed)
                held = field.element_handle()
                keys.get_by_role("button", name="Save").click()
                expect(keys.get_by_role("status")).to_have_text("No answer: the connection was lost. Press Save again.")
                self.assertEqual(held.evaluate("node => node.value"), typed)
                engine, loop = server._engine, server._loop
                assert engine is not None and loop is not None
                if alone:
                    loop.call_soon_threadsafe(engine.radios[0].configure_plugin, {"id": "lora", "run": False})
                elif case == "receiver removed":
                    loop.call_soon_threadsafe(engine.remove_radio, engine.radios[1])
                away.clear()
                if case == "receiver not the first":        # the connection begins on the first one, then shows it again
                    expect(page.locator("#status")).to_contain_text("1.024 MS/s", timeout=20_000)
                    page.locator("#plugin-chips .plugin-chip", has_text="LoRa").wait_for()
                else:
                    expect(panel).to_be_hidden(timeout=20_000)
                    expect(page.locator("#plugin-chips .plugin-chip")).to_have_count(0)
                    expect(page.locator("#status")).to_contain_text("MS/s", timeout=20_000)
                    expect(panel).to_be_hidden()
                self.assertEqual(held.evaluate("node => node.value"), "")
                self.assertNotIn(typed, page.content())
                self.assertEqual(engine.lora_keys_state()["keys"], [])
                if case == "receiver not the first":
                    if panel.is_hidden():
                        page.get_by_role("button", name="LoRa's settings").click()
                    expect(keys.get_by_role("status")).to_have_text(
                        "The connection was lost before the latest key was answered: type it again.")
                self.assertEqual(errors, [])
                context.close()
            server.stop()       # before the next one's: three at once on one computer lose frames

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_a_lorawan_device_reads_once_its_session_keys_are_typed(self):
        # LoRa's third format (plugins.md, Where LoRa stands, pull request 8a): unticked at first, then the devices by
        # their address, encrypted; one's session keys typed in the same form bring its name and its content.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            server = LocalServer(source=RtlSdrSource("lora-wan", program=FAKE_RTL_TCP, centre_hz=868_250_000,
                                                     sample_rate_hz=1_024_000))
            server.start()
            self.addCleanup(server.stop)
            server.start_plugin("lora")
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu
                line, body, panel = (page.locator(each) for each in ("#pane-slots", "#pane-body", "#pane-settings"))
                page.get_by_role("button", name="LoRa's settings").click()
                wan = panel.get_by_role("checkbox", name="LoRaWAN", exact=True)
                expect(wan).not_to_be_checked()
                wan.check()
                expect(line).to_have_text("3 channels: LoRaWAN 868.100, 868.300, 868.500")
                device = body.locator("tbody tr", has_text="0BADF00D")
                expect(device).to_contain_text("encrypted", timeout=40_000)
                keys = panel.locator("fieldset.lora-keys")
                keys.get_by_role("button", name="Add a key…").click()
                expect(keys.get_by_role("button", name="Meshtastic", exact=True)).to_have_attribute("aria-pressed", "true")
                keys.get_by_role("button", name="LoRaWAN", exact=True).click()
                expect(keys.get_by_label("Channel name")).to_have_count(0)
                name = keys.get_by_label("Name", exact=True)
                expect(name).to_be_focused()
                name.fill("Tide gauge")
                keys.get_by_label("Device address").fill("0badf00d")
                typed = {"NwkSKey": lora_modulator.WAN_NETWORK_KEY.hex(),
                         "AppSKey": lora_modulator.WAN_APPLICATION_KEY.hex()}
                for label, key in typed.items():
                    expect(keys.get_by_label(label)).to_have_attribute("type", "password")
                    keys.get_by_label(label).fill(key)
                keys.get_by_role("button", name="Save").click()
                expect(keys.locator(".key > div")).to_have_text(["Tide gaugeLoRaWAN device, session keys"])
                expect(device).to_contain_text("Tide gauge", timeout=40_000)
                expect(body.locator("tr.group")).to_have_text(["LoRaWAN"])
                page.get_by_role("button", name="LoRa's settings").click()
                expect(body.locator("ol.journal")).to_contain_text("Tide 1.4 m", timeout=40_000)
                for key in typed.values():
                    self.assertNotIn(key, page.content())
                # The other way, an AppKey, on the same form: the name typed stays, the keys do not.
                page.get_by_role("button", name="LoRa's settings").click()
                keys.get_by_role("button", name="Add a key…").click()
                keys.get_by_role("button", name="LoRaWAN", exact=True).click()
                name.fill("Buoy")
                keys.get_by_label("NwkSKey").fill("half typed")
                keys.get_by_role("button", name="AppKey", exact=True).click()
                expect(name).to_have_value("Buoy")
                expect(keys.get_by_label("NwkSKey")).to_have_count(0)
                expect(keys.locator(".key-form .note").first).to_have_text(
                    "Reads the device once its next join is heard whole.")
                keys.get_by_label("DevEUI").fill(f"{lora_modulator.WAN_DEV_EUI:016X}")
                secret = keys.get_by_label("AppKey", exact=True).and_(keys.locator("input"))
                expect(secret).to_have_attribute("type", "password")
                secret.fill(lora_modulator.WAN_APP_KEY.hex())
                keys.get_by_role("button", name="Save").click()
                expect(keys.locator(".key > div")).to_have_text(
                    ["Tide gaugeLoRaWAN device, session keys", "BuoyLoRaWAN device, AppKey"])
                keys.get_by_role("button", name="Replace Buoy").click()     # it stays of its kind
                expect(keys.get_by_label("DevEUI")).to_be_focused()
                expect(keys.get_by_role("button", name="Session keys", exact=True)).to_have_count(0)
                self.assertNotIn(lora_modulator.WAN_APP_KEY.hex(), page.content())
            server.stop()       # before the next browser's, as above

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_aprs_s_channel_saved_as_i_q_is_decoded_again_from_decode(self):
        # APRS on the fake receiver's packets: Save I/Q, beside Save journal, records its channel into the
        # recordings folder. Stopped, its start in Decode offers that recording under "On a recording…",
        # which decodes it to its end in a tab tagged Recording, its stations kept until Close.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "recordings"
            server = LocalServer(source=RtlSdrSource("aprs", program=FAKE_RTL_TCP), recordings=folder)
            server.start()
            self.addCleanup(server.stop)
            server.start_plugin("aprs")
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                head = page.locator("#pane-head")
                expect(head.get_by_role("button", name="Save APRS's journal")).to_have_text("Save journal")
                head.get_by_role("button", name="Save APRS's channel as I/Q").click()
                saving = head.get_by_role("button", name="Stop saving APRS's channel")
                expect(saving).to_have_attribute("aria-pressed", "true")
                expect(saving.locator(".pane-save-size")).to_have_text(re.compile(r"^[\d.]+ (B|KiB|MiB)$"))
                expect(page.locator("#pane-body tbody")).to_contain_text("QX0WX", timeout=CALLSIGN_WAIT_MS)
                page.wait_for_timeout(9000)     # every station's packet once more, one every 0.8 s
                saving.click()
                expect(head.get_by_role("button", name="Save APRS's channel as I/Q")).to_have_attribute(
                    "aria-pressed", "false")
                head.get_by_role("button", name="Stop APRS").click()
                expect(page.locator("#pane")).to_be_hidden()
                # The Record menu lists it; Decode's start finds it among the recordings that hold 144.800 MHz.
                self.open_menu(page, "record")
                expect(page.locator("#rec-list li.rec", has_text="I/Q")).to_contain_text("144.800 MHz")
                self.open_menu(page, "decode")
                line = page.locator('#decode-list li[data-plugin="aprs"]')
                line.get_by_role("switch", name="Run APRS").click()
                line.get_by_role("button", name="On a recording…").click()
                expect(line).to_contain_text("I/Q recordings that hold 144.800 MHz")
                rows = line.locator(".start-recordings li")
                expect(rows).to_have_count(1)
                expect(rows).to_contain_text(f"144.800 MHz {DOT} 24 kS/s")
                rows.get_by_role("button", name=re.compile(r"^Decode the recording of ")).click()
                expect(page.locator("#menu")).to_be_hidden()
                expect(page.locator('#pane-tabs [role="tab"] .tag')).to_have_text("Recording")
                expect(head).to_contain_text("Decoded to its end", timeout=CALLSIGN_WAIT_MS)
                expect(head).to_contain_text(re.compile(rf"Recording of .* {DOT} 144\.800 MHz {DOT} 24 kS/s"))
                expect(head.locator(".pane-progress")).to_have_attribute("aria-valuenow", "100")
                expect(head.get_by_role("button", name="Save APRS's channel as I/Q")).to_have_count(0)
                expect(page.locator("#pane-body tbody")).to_contain_text("QX0WX")
                # Seen counts on the recording's clock, not the wall clock's.
                expect(page.locator("#pane-body tbody")).not_to_contain_text(" min")
                head.get_by_role("button", name="Decode the recording again with APRS").click()
                expect(head).to_contain_text("Decoded to its end", timeout=CALLSIGN_WAIT_MS)
                head.get_by_role("button", name="Close APRS").click()
                expect(page.locator("#pane")).to_be_hidden()

    def test_pagers_start_under_decode_s_private_heading_and_keep_only_the_addresses_typed(self):
        # The pagers (plugins.md, Where Pagers stands): Decode lists them under Private correspondence, with its
        # line on the law; started, they listen to the VFO's channel (pull request 4); set to their channel, at
        # the Frequency that the band plan gives (pull request 5), they show each address paged; Only these
        # addresses, empty with its hint, keeps the addresses typed, written alike, and refuses what is not one,
        # saying why.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        # Centred off the channel, at a rate at which the fake keeps pace with the wall clock.
        server = LocalServer(source=RtlSdrSource("pagers", program=FAKE_RTL_TCP, centre_hz=440_100_000,
                                                 sample_rate_hz=1_024_000))
        server.start()
        self.addCleanup(server.stop)
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                page.keyboard.press("5")
                expect(page.locator("#menu-title")).to_have_text("Decode")
                heading = page.locator("#decode-list li.decode-section", has_text="Private correspondence")
                expect(heading).to_be_visible()
                expect(heading.locator("+ li")).to_have_text(pagers.LAW)
                # The private family's plugins alone under it: Meteor-M, which follows the pagers in the
                # hello, above it.
                expect(page.locator('#decode-list li[data-plugin="meteor"]')).to_have_count(1)
                expect(page.locator('#decode-list li.decode-section ~ li[data-plugin="meteor"]')).to_have_count(0)
                line = page.locator('#decode-list li[data-plugin="pagers"]')
                expect(line.get_by_role("switch", name="Run Pagers")).not_to_be_checked()
                line.get_by_role("switch", name="Run Pagers").click()
                start = line.locator('button[data-action="start"][data-how="run"]')
                expect(line.locator(".start-choices")).to_contain_text(
                    "Decodes the VFO's channel, wherever the VFO is, in any mode.")
                start.click()
                expect(page.locator("#pane-head")).to_contain_text("The VFO's channel")
                page.get_by_role("button", name="Pagers' settings").click()
                listen = page.get_by_label("Listen", exact=True)
                expect(listen).to_have_value("vfo")
                listen.select_option("channel")
                settings = page.locator("#pane-settings")
                expect(settings).to_contain_text(pagers.LAW)
                # Its Frequency, Europe's band plan's (pull request 5): empty, as the plan gives it.
                frequency = page.get_by_label("Frequency (MHz)", exact=True)       # not the centre frequency
                expect(frequency).to_have_value("")
                expect(page.locator("#pane-head")).to_contain_text("Running")
                expect(page.locator("#pane-head")).to_contain_text("The 439.9875 MHz channel of the span")
                # Messages | Addresses, the messages first (pull request 6).
                messages = page.locator('#pane-body [data-shows="journal"]')
                expect(messages).to_have_text("Messages")
                expect(messages).to_have_attribute("aria-pressed", "true")
                expect(page.locator("#pane-body")).to_contain_text(
                    "1000003, POCSAG 1200, function 3, alphanumeric: TEST PAGE AT 1200 BAUDS", timeout=CALLSIGN_WAIT_MS)
                expect(page.locator("#pane-body table.results")).to_have_count(0)
                only = page.get_by_label("Only these addresses", exact=True)
                expect(only).to_have_value("")
                expect(only).to_have_attribute("placeholder", "Every address")
                only.fill("abc")
                only.press("Enter")
                expect(page.locator("#pane-settings-note")).to_have_text(
                    "Refused: Only these addresses: 'abc' is not an address from 0 to 2097151, "
                    "nor two joined by a hyphen")
                expect(only).to_have_value("")
                only.fill(" 1000014 ,1000020 - 1000030 ")
                only.press("Enter")
                expect(only).to_have_value("1000014, 1000020-1000030")
                # Send a page, greyed (pull request 8): its switch off and its settings read-only.
                send = settings.get_by_role("checkbox", name="Send a page")
                expect(send).to_have_attribute("aria-disabled", "true")
                send.click(force=True)       # Playwright waits for an aria-disabled box otherwise
                expect(send).not_to_be_checked()
                address = settings.get_by_role("textbox", name="Address", exact=True)
                expect(address).to_have_value("None")
                expect(address).not_to_be_editable()
                expect(settings.get_by_role("textbox", name="Frequency", exact=True)).to_have_value(
                    "The band plan's paging frequency, if any")
                page.get_by_role("button", name="Close the settings").click()
                expect(settings).to_be_hidden()
                page.locator('#pane-body [data-shows="table"]').click()
                row = page.locator("#pane-body table.results tbody tr", has_text="1000014").first
                expect(row).to_be_visible()
                # One Protocol column (FLEX's pull request 4), the message right after its address.
                expect(page.locator("#pane-body table.results thead th")).to_have_text(
                    ["Address", "Message", "Protocol", "Function", "Type", "Pages", "Seen"])
                expect(row.locator("td").nth(1)).to_have_text("0123456789")
                expect(row.locator("td").nth(2)).to_have_text("POCSAG 512")
                # An address takes the name that the user gives it, in place of its number in the first column.
                row.locator("td").nth(1).click()
                card = page.get_by_role("dialog")
                field = card.get_by_label("Name")
                expect(field).to_be_focused()
                field.fill(f"Test pager {browser}")
                field.press("Enter")
                expect(card).to_be_hidden()
                expect(page.locator("#pane-body table.results thead th").first).to_have_text("Name")
                expect(page.locator("#pane-body table.results tbody")).to_contain_text(f"Test pager {browser}")
                self.assert_card_fits_a_short_window(
                    page, page.locator("#pane-body table.results tbody tr", has_text=f"Test pager {browser}").locator(".pick"))
                page.get_by_role("button", name="Stop Pagers").click()
                expect(page.locator("#pane")).to_be_hidden()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_pagers_long_messages_and_flex_messages_dropped(self):
        # On a computer and on a phone (plugins.md, Where Pagers' audit stands): a long message wraps in Messages,
        # its spaces kept, follows its address in Addresses, cut to the place left, and shows whole in the
        # address's card; the FLEX messages dropped by their own check are counted under the head, in amber
        # beyond half of them.
        text = "TWO  SPACES " + "A LONG MESSAGE OF MADE-UP WORDS " * 12 + "X" * 150
        fields = {"address": "1000003", "protocol": "POCSAG 1200", "function": 3, "type": "alphanumeric",
                  "message": text}
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        outputs: list[Output] = []
        with mock.patch.object(pagers.PagersDecoder, "process",
                               lambda decoder, block: outputs.pop() if outputs else None):
            for browser in BROWSERS:
                for options in ({}, PHONE):
                    server = LocalServer(source=RtlSdrSource("pagers", program=FAKE_RTL_TCP, centre_hz=440_100_000,
                                                             sample_rate_hz=1_024_000))
                    server.start()
                    try:
                        with (self.subTest(browser=browser, phone=bool(options)),
                              self.interfaces(browser, server.url, 1, **options) as [page]):
                            self.assert_pagers_long_message(page, server, outputs, text, fields, bool(options))
                    finally:
                        outputs.clear()
                        server.stop()

    def assert_pagers_long_message(self, page, server, outputs, text, fields, phone) -> None:
        """What test_pagers_long_messages_and_flex_messages_dropped expects on one page."""
        server.start_plugin("pagers")
        page.keyboard.press("Escape")       # the Receivers menu
        if phone:
            page.locator("#pane-handle").tap()
        line = page.locator("#pane-slots")
        outputs.append(Output(entities={"1000003": {**fields, "pages": 1, "name_key": "1000003"}},
                              messages=[{"says": f"1000003, POCSAG 1200, function 3, alphanumeric: {text}", **fields}]))
        journal = page.locator("#pane-body ol.journal")
        expect(journal).to_contain_text("X" * 150)
        expect(line).to_be_hidden()
        self.assertIn("TWO  SPACES", journal.inner_text())
        fits = "(node) => node.scrollWidth <= node.clientWidth"
        self.assertTrue(journal.evaluate(fits))
        self.assertTrue(page.locator("#pane-body").evaluate(fits))
        outputs.append(Output(dropped=(3, 44)))
        expect(line).to_have_text("FLEX: 3 of 44 messages dropped, their check failed")
        expect(line.locator(".warn")).to_have_count(0)
        outputs.append(Output(dropped=(44, 80)))
        expect(line.locator(".warn")).to_have_text("FLEX: 44 of 80 messages dropped, their check failed")
        page.locator('#pane-body [data-shows="table"]').click()
        expect(page.locator("#pane-body table.results thead th")).to_have_text(
            ["Address", "Message", "Protocol", "Function", "Type", "Pages", "Seen"])
        cell = page.locator("#pane-body table.results tbody td").nth(1)
        expect(cell).to_have_text(text)
        self.assertTrue(cell.evaluate("(node) => node.scrollWidth > node.clientWidth"))      # cut, with an ellipsis
        # In sight without scrolling the table, at its least width at least.
        pane, box = page.locator("#pane").bounding_box(), cell.bounding_box()
        self.assertGreaterEqual(box["width"], (180 if phone else 110) - 0.5)     # Firefox rounds in single precision
        self.assertLessEqual(box["x"] + box["width"], pane["x"] + pane["width"] + 1)
        page.locator("#pane-body table.results .pick").click()
        whole = page.get_by_role("dialog").locator(".map-details .long dd")
        expect(whole).to_have_text(text)
        self.assertTrue(whole.evaluate(fits))
        self.assertGreater(whole.bounding_box()["height"], 60)       # over several lines
        # Another interface narrows Only these addresses: the other address leaves, with its page, and the card open
        # on the one kept stays, with the name being typed.
        page.keyboard.press("Escape")
        other = {**fields, "address": "1000014", "message": "OTHER PAGE"}
        outputs.append(Output(entities={"1000014": {**other, "pages": 1, "name_key": "1000014"}},
                              messages=[{"says": "1000014, POCSAG 1200, function 3, alphanumeric: OTHER PAGE", **other}]))
        rows = page.locator("#pane-body table.results tbody tr")
        expect(rows).to_have_count(2)
        rows.filter(has_text="1000003").locator(".pick").click()
        name = page.get_by_role("dialog").get_by_label("Name")
        name.fill("Half ty")
        assert server._loop is not None and server._engine is not None
        server._loop.call_soon_threadsafe(server._engine.radios[0].configure_plugin,
                                          {"id": "pagers", "settings": {"only": "1000003"}})
        expect(rows).to_have_count(1)
        expect(name).to_have_value("Half ty")
        expect(whole).to_have_text(text)
        page.keyboard.press("Escape")
        page.locator('#pane-body [data-shows="journal"]').click()
        expect(journal).to_contain_text("X" * 150)
        expect(journal).not_to_contain_text("OTHER PAGE")
        expect(line).to_have_text("FLEX: 44 of 80 messages dropped, their check failed")

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_each_plugin_s_tab_keeps_the_view_chosen_in_it(self):
        # APRS's tab opens on its stations under its map, or on the map alone on a phone, and the pagers' on its
        # messages, whatever the other shows, and each comes back as it was left (plugins.md, Where Pagers' audit
        # stands).
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        server = LocalServer(source=RtlSdrSource("pagers", program=FAKE_RTL_TCP, centre_hz=440_100_000,
                                                 sample_rate_hz=1_024_000))
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("aprs")
        server.start_plugin("pagers")
        for browser in BROWSERS:
            for options, first in (({}, "table"), (PHONE, "map")):
                with (self.subTest(browser=browser, phone=bool(options)),
                      self.interfaces(browser, server.url, 1, **options) as [page]):
                    page.keyboard.press("Escape")       # the Receivers menu
                    if options:
                        page.locator("#pane-handle").tap()
                    tabs = page.locator('#pane-tabs [role="tab"]')
                    pressed = page.locator('#pane-body [data-shows][aria-pressed="true"]')
                    tabs.filter(has_text="APRS").click()
                    expect(pressed).to_have_attribute("data-shows", first)
                    tabs.filter(has_text="Pagers").click()
                    expect(pressed).to_have_text("Messages")
                    tabs.filter(has_text="APRS").click()
                    expect(pressed).to_have_attribute("data-shows", first)
                    page.locator('#pane-body [data-shows="journal"]').click()
                    tabs.filter(has_text="Pagers").click()
                    page.locator('#pane-body [data-shows="table"]').click()
                    expect(pressed).to_have_text("Addresses")
                    tabs.filter(has_text="APRS").click()
                    expect(pressed).to_have_text("Journal")
                    tabs.filter(has_text="Pagers").click()
                    expect(pressed).to_have_text("Addresses")

    def test_ism_s_tab_groups_its_sensors_by_family_and_lists_its_protocols(self):
        # The ISM sensors on the fake receiver's probes at 433.92 MHz: their table under its family's heading,
        # Weather, without a Family column; its settings list the protocols under their family's heading, a box
        # each, ticked, which every interface follows when one unticks it.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        # Centred off the channel, at a rate at which the fake keeps pace with the wall clock.
        server = LocalServer(source=RtlSdrSource("ism", program=FAKE_RTL_TCP, centre_hz=434_000_000,
                                                 sample_rate_hz=1_024_000))
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("ism")
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 2) as [page, other]:
                expect(page.locator('#pane-tabs [role="tab"]')).to_contain_text("ISM sensors")
                table = page.locator("#pane-body table.results", has=page.locator("caption", has_text="Weather"))
                expect(table.locator("tbody")).to_contain_text("Nexus-TH", timeout=CALLSIGN_WAIT_MS)
                expect(table.locator("thead")).to_contain_text("Temperature")
                expect(table.locator("thead")).not_to_contain_text("Family")
                # No sensor gives its position: no map.
                expect(page.locator("#pane-body .map")).to_have_count(0)
                page.get_by_role("button", name="ISM sensors' settings").click()
                group = page.get_by_role("group", name="Weather protocols")
                nexus = group.get_by_role("checkbox", name="Nexus", exact=True)
                expect(nexus).to_be_checked()
                expect(group.get_by_role("checkbox")).to_have_count(14)
                nexus.uncheck()
                other.get_by_role("button", name="ISM sensors' settings").click()
                theirs = other.get_by_role("group", name="Weather protocols").get_by_role("checkbox", name="Nexus",
                                                                                        exact=True)
                expect(theirs).not_to_be_checked()
                theirs.check()
                expect(nexus).to_be_checked()
                # The tyres' boxes, unticked, under the privacy line.
                tyres = page.get_by_role("group", name="Tyres protocols")
                expect(tyres).to_contain_text("They identify vehicles and homes: personal data in many countries.")
                expect(tyres.get_by_role("checkbox", name="Ford TPMS")).not_to_be_checked()
                # The meters' boxes too, and Width at Automatic, which their ticking widens.
                meters = page.get_by_role("group", name="Meters protocols")
                expect(meters).to_contain_text("They identify vehicles and homes: personal data in many countries.")
                expect(meters.get_by_role("checkbox")).to_have_count(3)
                expect(meters.get_by_role("checkbox", name="Wireless M-Bus C1")).not_to_be_checked()
                expect(page.get_by_label("Width", exact=True)).to_have_value("automatic")

    def test_an_ism_sensor_takes_a_name_in_its_card(self):
        # A press on a sensor's row opens its card, its fields and its Name, named by its heading; Enter saves the
        # name, which every interface shows in a Name column first; Escape closes the card, the focus back on its
        # row.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        server = LocalServer(source=RtlSdrSource("ism", program=FAKE_RTL_TCP, centre_hz=434_000_000,
                                                 sample_rate_hz=1_024_000))
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("ism")
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 2) as [page, other]:
                name = f"Garden {browser}"
                row = page.locator("#pane-body table.results tbody tr", has_text="Nexus-TH").first
                expect(row).to_be_visible(timeout=CALLSIGN_WAIT_MS)
                row.locator("td").nth(1).click()
                card = page.get_by_role("dialog", name="Nexus-TH")
                expect(card).to_be_visible()
                expect(card.get_by_role("heading")).to_contain_text("Nexus-TH")
                expect(card).to_contain_text("Temperature")
                field = card.get_by_label("Name")
                expect(field).to_be_focused()
                field.fill(name)
                field.press("Enter")
                expect(card).to_be_hidden()
                for shown in (page, other):
                    table = shown.locator("#pane-body table.results", has=shown.locator("caption", has_text="Weather"))
                    expect(table.locator("thead th").first).to_have_text("Name")
                    expect(table.locator("tbody")).to_contain_text(name)
                # The fake's two Nexus probes on channel 3 share the name, by model and channel; the first, in
                # the keys' order, is the one named.
                named = page.locator("#pane-body table.results tbody tr", has_text=name).first
                expect(named.locator(".pick")).to_be_focused()
                # The card again, its name in its field; Escape closes it.
                named.locator(".pick").click()
                expect(card.get_by_label("Name")).to_have_value(name)
                page.keyboard.press("Escape")
                expect(card).to_be_hidden()
                expect(named.locator(".pick")).to_be_focused()
                self.assert_card_fits_a_short_window(page, named.locator(".pick"))

    def test_ism_s_map_shows_once_a_sensor_gives_its_position(self):
        # A described tracker at sea (tests/ism_modulator.py's TRACKER): its row under Described, the map beside
        # the table once it is placed; a press on its row selects it on the map and opens its card.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "radiolack"
        Store(directory).save(SETTINGS_FILE, {"version": 1, "plugins": {"ism": {
            "described": json.dumps([ism_modulator.TRACKER]), "width": "250"}}})
        server = LocalServer(source=RtlSdrSource("ism-tracker", program=FAKE_RTL_TCP, centre_hz=434_000_000,
                                                 sample_rate_hz=1_024_000), store=Store(directory))
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("ism")
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                table = page.locator("#pane-body table.results", has=page.locator("caption", has_text="Described"))
                row = table.locator("tbody tr", has_text="Tracker")
                expect(row).to_be_visible(timeout=CALLSIGN_WAIT_MS)
                expect(page.locator("#pane-body .map")).to_have_attribute("aria-label",
                                                                          re.compile(r"^Map of the sensors\."))
                pick = row.locator(".pick")
                expect(pick).to_have_attribute("aria-pressed", "false")
                row.locator("td").nth(1).click()
                card = page.get_by_role("dialog", name="Tracker 7")
                expect(card).to_be_visible()
                expect(card.get_by_label("Name")).to_be_focused()
                expect(pick).to_have_attribute("aria-pressed", "true")
                page.keyboard.press("Escape")
                expect(card).to_be_hidden()
                # The sensor stays selected on the map.
                expect(pick).to_have_attribute("aria-pressed", "true")
                expect(row).to_have_class(re.compile(r"\bpicked\b"))

    def ais_server(self) -> LocalServer:
        """AIS on the fake receiver's fleet (tests/ais_modulator.py), its channel within the span: centred
        off it, at a rate at which the fake keeps pace with the wall clock."""
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        server = LocalServer(source=RtlSdrSource("ais", program=FAKE_RTL_TCP, centre_hz=162_300_000,
                                                 sample_rate_hz=1_024_000))
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("ais")
        return server

    def test_ais_s_tab_groups_its_stations_by_family_and_names_one_in_its_card(self):
        # Its head says where it decodes; its table has a section per family, without a Family column, a ship's
        # sizes in metres; the switch under the map shows its journal, a line per message; a press on a vessel's
        # row opens its card, whose Name every interface shows.
        server = self.ais_server()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 2) as [page, other]:
                expect(page.locator('#pane-tabs [role="tab"]')).to_contain_text("AIS")
                expect(page.locator("#pane-head")).to_contain_text("The 162.000 MHz channel of the span")

                def section(shown, caption):
                    return shown.locator("#pane-body table.results", has=shown.locator("caption", has_text=caption))

                vessels = section(page, "Vessels")
                expect(vessels.locator("tbody")).to_contain_text("TEST ALBATROSS", timeout=CALLSIGN_WAIT_MS)
                expect(vessels.locator("tbody")).to_contain_text("TEST PETREL", timeout=CALLSIGN_WAIT_MS)
                expect(vessels.locator("thead")).not_to_contain_text("Family")
                for caption, station in (("Base stations", "002000103"), ("Aids to navigation", "TEST BUOY"),
                                         ("SAR aircraft", "111200105")):
                    expect(section(page, caption).locator("tbody")).to_contain_text(station,
                                                                                    timeout=CALLSIGN_WAIT_MS)
                # The yacht's length in metres, whatever the units chosen.
                expect(vessels.locator("tbody tr", has_text="TEST PETREL")).to_contain_text("11 m")
                stations = page.get_by_role("button", name="Stations", exact=True)
                journal = page.get_by_role("button", name="Journal", exact=True)
                expect(stations).to_have_attribute("aria-pressed", "true")
                journal.click()
                expect(page.locator("#pane-body tbody")).to_have_count(0)
                expect(page.locator("#pane-body ol.journal")).to_contain_text("200000101, AIS 1: Position report",
                                                                             timeout=CALLSIGN_WAIT_MS)
                stations.click()
                # Recorded, as it failed once on Firefox in CI, the card gone after the press on its row.
                with self.recorded(page):
                    name = f"Albatross {browser}"
                    row = vessels.locator("tbody tr", has_text="TEST ALBATROSS")
                    row.locator("td").nth(1).click()
                    card = page.get_by_role("dialog", name="200000101")       # its MMSI, its key
                    expect(card).to_be_visible()
                    expect(card).to_contain_text("QTEST1")
                    field = card.get_by_label("Name")
                    expect(field).to_be_focused()
                    expect(field).to_have_value("TEST ALBATROSS")       # the name it sends, until given another
                    field.fill(name)
                    field.press("Enter")
                    expect(card).to_be_hidden()
                    for shown in (page, other):
                        table = section(shown, "Vessels")
                        expect(table.locator("thead th").first).to_have_text("Name")
                        expect(table.locator("tbody")).to_contain_text(name)
                        expect(table.locator("tbody")).not_to_contain_text("TEST ALBATROSS")
                    # The name that the ship sends stays in its card, on a line of its own.
                    vessels.locator("tbody tr", has_text=name).locator(".pick").click()
                    expect(field).to_have_value(name)
                    expect(card.locator("dt").first).to_have_text("Broadcast name")
                    expect(card.locator("dd").first).to_have_text("TEST ALBATROSS")
                    # An empty name forgets it: the name that the ship sends again, for the next browser too.
                    field.fill("")
                    field.press("Enter")
                    for shown in (page, other):
                        expect(section(shown, "Vessels").locator("tbody")).to_contain_text("TEST ALBATROSS")
                        expect(section(shown, "Vessels").locator("tbody")).not_to_contain_text(name)
                    self.assert_card_fits_a_short_window(
                        page, vessels.locator("tbody tr", has_text="TEST ALBATROSS").locator(".pick"))

    def test_a_press_on_a_vessel_s_row_holds_while_its_results_come(self):
        # The table is drawn again whole as results come, every second: a row replaced between a press and its
        # release would lose the press, Firefox and WebKit sending no click. The rows wait for the press's end.
        server = self.ais_server()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                row = page.locator("#pane-body tbody tr", has_text="TEST ALBATROSS")
                expect(row).to_be_visible(timeout=CALLSIGN_WAIT_MS)
                box = row.locator("td").nth(1).bounding_box()
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                page.mouse.down()
                # Two results during the press: the fleet's counters move on between them.
                results = self.results[page]
                held = results.count("ais")
                deadline = time.monotonic() + CALLSIGN_WAIT_MS / 1000
                while results.count("ais") < held + 2 and time.monotonic() < deadline:
                    page.wait_for_timeout(100)
                self.assertGreaterEqual(results.count("ais"), held + 2, "results during the press")
                page.mouse.up()
                expect(page.get_by_role("dialog", name="200000101")).to_be_visible()

    def test_a_press_on_the_pane_s_tabs_head_and_chips_holds_while_they_are_drawn_again(self):
        # A decoder that starts or stops on another interface, or a setting changed there, draws the tabs, the chips,
        # the handle and the head again: under a press they wait for its end, and its click acts.
        for browser in BROWSERS:
            server = LocalServer()
            server.start()
            self.addCleanup(server.stop)
            server.start_plugin("aprs")
            server.start_plugin("sstv")
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 2) as [page, other]:
                for shown in (page, other):
                    shown.keyboard.press("Escape")      # the Receivers menu
                tabs = page.locator('#pane-tabs [role="tab"]')
                expect(tabs).to_have_count(2)

                def selected(name: str) -> None:
                    expect(page.locator('#pane-tabs [aria-selected="true"]')).to_contain_text(name)

                def held(target, meanwhile, away=None) -> None:
                    """A press on ``target`` while ``meanwhile`` changes what the pane shows, released there or
                    over ``away``."""
                    for place in (target, away):
                        if place is None:
                            continue
                        box = place.bounding_box()
                        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                        if place is target:
                            page.mouse.down()
                    meanwhile()
                    page.wait_for_timeout(500)      # the state has come to this interface too
                    page.mouse.up()

                def start_ft8() -> None:
                    server.start_plugin("ft8")
                    expect(other.locator('#pane-tabs [role="tab"]')).to_have_count(3)

                def stop(name: str) -> None:
                    other.locator('#pane-tabs [role="tab"]', has_text=name).click()
                    other.get_by_role("button", name=f"Stop {name}").click()
                    expect(other.locator('#pane-tabs [role="tab"]', has_text=name)).to_have_count(0)

                held(tabs.filter(has_text="SSTV"), start_ft8)
                selected("SSTV")
                expect(tabs).to_have_count(3)
                held(page.locator("#plugin-chips .plugin-chip", has_text="APRS"), lambda: stop("FT8, FT4 and WSPR"))
                selected("APRS")
                expect(tabs).to_have_count(2)
                page.get_by_role("button", name="Fold the decoders under the speaker").click()
                held(page.locator("#pane-handle"), start_ft8)
                expect(page.locator("#pane")).to_be_visible()
                expect(tabs).to_have_count(3)
                # Released elsewhere, the press chooses nothing, and what waited for it is drawn.
                selected("APRS")
                held(tabs.filter(has_text="SSTV"), lambda: stop("FT8, FT4 and WSPR"), away=page.locator("#pane-body"))
                expect(tabs).to_have_count(2)
                selected("APRS")
                # The head, which a setting changed elsewhere draws again.
                other.locator('#pane-tabs [role="tab"]', has_text="APRS").click()
                other.get_by_role("button", name="APRS's settings").click()
                held(page.get_by_role("button", name="Stop APRS"),
                     lambda: other.get_by_label("Listen", exact=True).select_option("audio"))
                expect(tabs).to_have_count(1)
                selected("SSTV")
                # Its plugin stopped elsewhere under the press, Stop never stops the one whose tab took its place.
                server.start_plugin("ft8")
                expect(tabs).to_have_count(2)
                held(page.get_by_role("button", name="Stop SSTV"), lambda: stop("SSTV"))
                expect(tabs).to_have_count(1)
                selected("FT8, FT4 and WSPR")
                page.wait_for_timeout(500)
                expect(tabs).to_have_count(1)
            server.stop()

    def test_a_press_on_decode_never_acts_on_the_receiver_that_takes_the_place_of_the_one_shown(self):
        # The receiver shown is removed from another interface under a press on SSTV's switch: receiver 1 comes in
        # its place, and the press starts nothing there.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program and the radio's process import from
        for browser in BROWSERS:
            server = LocalServer(more_sources=[RtlSdrSource("pagers", program=FAKE_RTL_TCP, centre_hz=145_000_000)])
            server.start()
            self.addCleanup(server.stop)
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 2) as [page, other]:
                for shown in (page, other):
                    shown.locator('#radio-cards button[aria-label^="Show receiver"]').click()
                    expect(shown.locator("#radio-cards > li.shown")).not_to_have_attribute("aria-label", "Receiver 1")
                self.open_menu(page, "decode")
                switch = page.locator('#menu li[data-plugin="sstv"] [data-action="toggle"]')
                expect(switch).to_have_attribute("aria-checked", "false")
                box = switch.bounding_box()
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                page.mouse.down()
                other.locator("#radio-remove").click()
                expect(other.locator("#radio-cards > li")).to_have_count(1)
                page.wait_for_timeout(500)      # the state has come to this interface too
                page.mouse.up()
                page.wait_for_timeout(500)      # what a click would have started would show
                expect(switch).to_have_attribute("aria-checked", "false")
                expect(switch).to_have_attribute("aria-expanded", "false")
            server.stop()

    def test_a_vessel_s_card_stays_open_while_another_plugin_starts(self):
        # The chips under the frequency change as SSTV starts; the card of a vessel being named stays, with what
        # was typed in it: only the chips' own cards, the lock's and a suggestion's, go with their chip.
        for browser in BROWSERS:
            server = self.ais_server()
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                row = page.locator("#pane-body tbody tr", has_text="TEST ALBATROSS")
                expect(row).to_be_visible(timeout=CALLSIGN_WAIT_MS)
                row.locator("td").nth(1).click()
                card = page.get_by_role("dialog", name="200000101")
                field = card.get_by_label("Name")
                expect(field).to_be_focused()
                field.fill("Being typed")
                server.start_plugin("sstv")
                expect(page.locator("#plugin-chips")).to_contain_text("SSTV")
                expect(card).to_be_visible()
                expect(field).to_be_focused()
                expect(field).to_have_value("Being typed")
            server.stop()

    def test_ais_s_map_draws_each_vessel_in_its_type_s_colour(self):
        # The cargo ship in green and the sailing yacht in pink, shapes.js's colours, and the station selected
        # from its row, the aid to navigation, a solid diamond, in the selection's blue.
        server = self.ais_server()
        colours = {"cargo": (0x5f, 0xd3, 0x8d), "pleasure": (0xff, 0x8f, 0xd0), "selected": (0x59, 0xa7, 0xff)}
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                expect(page.locator("#pane-body .map")).to_have_attribute("aria-label",
                                                                          re.compile(r"^Map of the stations\."))
                pick = page.get_by_role("button", name="TEST BUOY: select it on the map, its details and name")
                expect(pick).to_be_visible(timeout=CALLSIGN_WAIT_MS)
                expect(page.get_by_role("button", name="TEST PETREL: select it on the map, its details and name")
                       ).to_be_visible(timeout=CALLSIGN_WAIT_MS)
                # Its press opens its card too, which Escape closes, the station staying selected.
                pick.click()
                expect(page.get_by_role("dialog", name="992000104")).to_be_visible()
                page.keyboard.press("Escape")
                expect(page.get_by_role("dialog", name="992000104")).to_be_hidden()
                expect(pick).to_have_attribute("aria-pressed", "true")

                def counts() -> dict:
                    # The pixels of each colour, give or take a little for the canvas' rounding.
                    return page.locator("#pane-body .map canvas").evaluate("""(canvas, colours) => {
                        const { data } = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height);
                        const found = Object.fromEntries(Object.keys(colours).map((name) => [name, 0]));
                        for (let i = 0; i < data.length; i += 4) {
                          for (const [name, [r, g, b]] of Object.entries(colours)) {
                            if (Math.abs(data[i] - r) <= 2 && Math.abs(data[i + 1] - g) <= 2
                                && Math.abs(data[i + 2] - b) <= 2) found[name] += 1;
                          }
                        }
                        return found;
                      }""", colours)

                # The map draws again as the fleet's messages come: each colour once drawn, more than the few
                # pixels that an edge's blending could give it.
                deadline = time.monotonic() + CALLSIGN_WAIT_MS / 1000
                found = counts()
                while not all(count >= 10 for count in found.values()) and time.monotonic() < deadline:
                    page.wait_for_timeout(250)
                    found = counts()
                self.assertTrue(all(count >= 10 for count in found.values()), found)
                # The base station's area notice, selected from its row under Area notices, and the map zoomed in
                # on it: its circle of 3 km drawn in the selection's blue about its mark, many more of its pixels
                # than the buoy's mark alone.

                def bluish() -> int:
                    # The selection's blue, blended with the halo or the map where a line covers part of a pixel.
                    return page.locator("#pane-body .map canvas").evaluate("""(canvas) => {
                        const { data } = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height);
                        let n = 0;
                        for (let i = 0; i < data.length; i += 4) {
                          const [r, g, b] = [data[i], data[i + 1], data[i + 2]];
                          if (b >= 100 && b - r >= 50 && b - g >= 20) n += 1;
                        }
                        return n;
                      }""")

                buoy = bluish()
                notice = page.get_by_role("button", name="Caution: divers down: select it on the map, its details "
                                                          "and name")
                expect(notice).to_be_visible(timeout=CALLSIGN_WAIT_MS)
                notice.click()
                page.keyboard.press("Escape")
                expect(notice).to_have_attribute("aria-pressed", "true")
                canvas = page.locator("#pane-body .map canvas")
                # The wheel zooms in where the selection's pixels gather, the notice's mark and circle.
                middle = canvas.evaluate("""(canvas, [r, g, b]) => {
                    const { data } = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height);
                    let x = 0, y = 0, n = 0;
                    for (let i = 0; i < data.length; i += 4) {
                      if (Math.abs(data[i] - r) <= 2 && Math.abs(data[i + 1] - g) <= 2
                          && Math.abs(data[i + 2] - b) <= 2) {
                        x += (i / 4) % canvas.width; y += Math.floor(i / 4 / canvas.width); n += 1;
                      }
                    }
                    const box = canvas.getBoundingClientRect();
                    return n && [box.left + x / n * box.width / canvas.width,
                                 box.top + y / n * box.height / canvas.height];
                  }""", colours["selected"])
                self.assertTrue(middle)
                page.mouse.move(*middle)
                for _ in range(4):
                    page.mouse.wheel(0, -100)
                    page.wait_for_timeout(150)
                page.wait_for_timeout(600)      # the glides end
                # About 3,600 such pixels then in each browser, against some 245 for the buoy's mark alone.
                self.assertGreater(bluish(), 5 * buoy, buoy)

    def test_on_a_phone_a_tap_selects_ais_s_area_notice_as_any_station(self):
        # Zoomed out to the world, a tap on the fleet asks which station, the area notice among them, whose
        # details then show at the map's foot (plugins.md, An entity's geometry).
        server = self.ais_server()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1, **PHONE) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu lies over the readout
                page.locator("#pane-handle").tap()
                body = page.locator("#pane-body")
                canvas = body.locator(".map canvas")
                expect(canvas).to_be_visible()
                stations = page.get_by_role("button", name="Stations", exact=True)
                stations.tap()
                expect(body.locator("table.results", has=page.locator("caption", has_text="Area notices"))
                       .locator("tbody")).to_contain_text("Caution: divers down", timeout=CALLSIGN_WAIT_MS)
                page.get_by_role("button", name="Map", exact=True).tap()
                expect(canvas).to_be_visible()
                zoom_out = page.get_by_role("button", name="Zoom out")
                for _ in range(12):
                    zoom_out.tap(force=True)
                expect(zoom_out).to_have_attribute("aria-disabled", "true")
                page.wait_for_timeout(400)      # the glide ends: a press would stop it where it is
                box = canvas.bounding_box()
                page.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                foot = body.locator(".map-foot")
                expect(foot.locator("h3")).to_have_text("Which station?")
                foot.locator(".map-choices button").filter(has_text="Caution: divers down").tap()
                expect(foot.locator("h3")).to_have_text("Caution: divers down")
                foot.get_by_role("button", name="Close the details").tap()
                expect(foot).to_be_hidden()

    def test_lora_s_start_offers_the_span_or_the_receiver_reserved_on_a_band_of_the_plan(self):
        # LoRa (plugins.md, Where LoRa stands, pull request 6): its channels in the span, or the receiver reserved
        # for a band's; Band lists those of the plan in use alone and moves the receiver, which comes back at Stop.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        server = LocalServer(source=RtlSdrSource("lora", program=FAKE_RTL_TCP, centre_hz=145_000_000))
        server.start()
        self.addCleanup(server.stop)
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                page.keyboard.press("5")
                line = page.locator('#decode-list li[data-plugin="lora"]')
                line.get_by_role("switch", name="Run LoRa").click()
                choices = line.locator(".start-choice")
                expect(choices).to_have_count(2)
                expect(choices.nth(0)).to_contain_text(
                    "Decodes its channels within the span, waiting while none lies there.")
                expect(choices.nth(1)).to_contain_text("Reserved and set to its channels at 433 MHz.")
                choices.nth(1).get_by_role("button", name=re.compile(r", reserved$")).click()
                head, slots = page.locator("#pane-head"), page.locator("#pane-slots")
                expect(head).to_contain_text("Running, reserved")
                expect(head).to_contain_text("434.020 MHz")
                expect(slots).to_have_text("2 channels: LoRa APRS 433.775, 433.900")
                expect(page.locator("#plugin-chips .plugin-chip.lock")).to_have_text("LoRa")
                expect(page.locator("#pane-body tbody")).to_contain_text("Q3LMN-10", timeout=40_000)
                page.get_by_role("button", name="LoRa's settings").click()
                band = page.get_by_label("Band", exact=True)
                expect(band).to_have_value("automatic")
                expect(band.locator("option")).to_have_text(
                    ["Automatic", "433 MHz", "440 MHz", "865 MHz", "868 MHz", "918 MHz", "923 MHz"])
                band.select_option("440")
                expect(slots).to_have_text("1 channel: LoRa APRS 439.9125")
                band.select_option("automatic")
                expect(head).to_contain_text("434.020 MHz")
                page.get_by_role("button", name="LoRa's settings").click()
                page.keyboard.press("5")
                line.get_by_role("switch", name="Run LoRa").click()
                expect(page.locator("#plugin-chips .plugin-chip.lock")).to_have_count(0)

    def test_ism_s_start_offers_its_channel_or_the_receiver_reserved(self):
        # Its switch gives the receiver two lines (plugins.md, ISM sensors, pull request 10): its channel, which waits
        # outside the span, and the receiver reserved, centred 200 kHz above 433.920 MHz, where the probes come.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        server = LocalServer(source=RtlSdrSource("ism", program=FAKE_RTL_TCP, centre_hz=145_000_000))
        server.start()
        self.addCleanup(server.stop)
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                page.keyboard.press("5")
                line = page.locator('#decode-list li[data-plugin="ism"]')
                line.get_by_role("switch", name="Run ISM sensors").click()
                choices = line.locator(".start-choice")
                expect(choices).to_have_count(2)
                expect(choices.nth(0)).to_contain_text(
                    "Decodes the channel at 433.920 MHz, waiting while it lies outside the span.")
                expect(choices.nth(1)).to_contain_text("Reserved and set to 433.920 MHz.")
                choices.nth(1).get_by_role("button", name=re.compile(r", reserved$")).click()
                expect(page.locator("#pane-head")).to_contain_text("Running, reserved")
                expect(page.locator("#plugin-chips .plugin-chip.lock")).to_have_text("ISM sensors")
                expect(page.locator("#pane-body tbody")).to_contain_text("Nexus-TH", timeout=CALLSIGN_WAIT_MS)
                # Stop brings the receiver back, for the next browser.
                page.keyboard.press("5")
                line.get_by_role("switch", name="Run ISM sensors").click()
                expect(page.locator("#plugin-chips .plugin-chip.lock")).to_have_count(0)

    def test_ism_s_settings_describe_a_protocol_in_a_card(self):
        # The described protocols (plugins.md, Where the described decoder stands): "Describe a protocol…" opens a
        # card named by its heading, its fields guided; Save checks the form, then the engine, whose refusal the
        # card says, keeping what was typed; the box, Edit and Remove's second press follow in every interface.
        # start_plugin reserves a receiver that tunes: the fake rtl_tcp program, where it imports from.
        FakeRtlTcpRuns(self)
        server = LocalServer(source=RtlSdrSource("ism", program=FAKE_RTL_TCP, centre_hz=434_000_000))
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("ism")
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 2) as [page, other]:
                for shown in (page, other):
                    shown.get_by_role("button", name="ISM sensors' settings").click()
                # The settings open with the focus in Frequency, a text field, whose interface follows another's
                # changes only once it leaves it.
                other.locator("#pane-settings legend", has_text="Described protocols").click()
                group = page.get_by_role("group", name="Described protocols")
                theirs = other.get_by_role("group", name="Described protocols")
                expect(group).to_contain_text("None yet")
                group.get_by_role("button", name="Describe a protocol…").click()
                card = page.get_by_role("dialog", name="Describe a protocol")
                expect(card).to_be_visible()
                expect(card.get_by_label("Name, the sensors' model")).to_be_focused()
                card.get_by_label("Name, the sensors' model").fill("Garden probe")
                expect(card.get_by_label("Short pulse (µs)")).to_have_value("500")
                card.get_by_role("button", name="Add a field").click()
                expect(card.get_by_label("Field 2: Name")).to_be_focused()
                card.get_by_label("Field 2: Name").fill("temperature")
                card.get_by_label("Field 2: Bits").fill("12")
                card.get_by_label("Field 2: Signed").check()
                card.get_by_label("Field 2: Scale").fill("0.1")
                card.get_by_label("Field 2: Unit").select_option("c")
                # A CRC asks for its polynomial, which Save checks before sending anything.
                card.get_by_label("Check").select_option("crc8")
                card.get_by_role("button", name="Save").click()
                expect(card.get_by_role("status")).to_have_text("Polynomial: a whole number, such as 0x31")
                card.get_by_label("Polynomial").fill("0x31")
                # Typed text stays when the coding changes and comes back.
                card.get_by_label("Coding").select_option("nrz")
                expect(card.get_by_label("Bit (µs)")).to_be_visible()
                card.get_by_label("Coding").select_option("pwm")
                expect(card.get_by_label("Long pulse (µs)")).to_have_value("1500")
                expect(card.get_by_label("Field 2: Name")).to_have_value("temperature")
                card.get_by_role("button", name="Save").click()
                expect(card).to_be_hidden()
                box = group.get_by_role("checkbox", name="Garden probe")
                expect(box).to_be_checked()
                expect(group.get_by_role("button", name="Edit Garden probe")).to_be_focused()
                expect(group).to_contain_text("OOK, PWM, 40 bits, check: CRC-8")
                expect(theirs.get_by_role("checkbox", name="Garden probe")).to_be_checked()
                # The engine's refusal in the card, what was typed kept.
                group.get_by_role("button", name="Edit Garden probe").click()
                card = page.get_by_role("dialog", name="Edit Garden probe")
                card.get_by_label("Gap that ends a row (µs)").fill("1000")
                card.get_by_role("button", name="Save").click()
                expect(card.get_by_role("status")).to_contain_text(
                    "Refused: described protocol Garden probe: the gap that ends a row is longer than its long time")
                expect(card.get_by_label("Gap that ends a row (µs)")).to_have_value("1000")
                card.get_by_role("button", name="Cancel").click()
                expect(card).to_be_hidden()
                # Its box, in every interface.
                box.uncheck()
                expect(theirs.get_by_role("checkbox", name="Garden probe")).not_to_be_checked()
                # Remove, at its second press.
                group.get_by_role("button", name="Edit Garden probe").click()
                remove = card.get_by_role("button", name="Remove", exact=True)
                remove.click()
                expect(card.get_by_role("button", name="Press again to remove Garden probe")).to_be_visible()
                card.get_by_role("button", name="Press again to remove Garden probe").click()
                expect(card).to_be_hidden()
                for shown in (group, theirs):
                    expect(shown).to_contain_text("None yet")

    def test_aprs_s_settings_show_its_transmit_functions_greyed_and_why(self):
        # Radiolack does not transmit (outputs-and-transmit.md, The interface): APRS's settings list its five
        # transmit functions, each switch off and greyed yet focusable, which a press leaves off; Why? opens a
        # card named by its heading, which Close, Escape or a press outside closes; on a phone, a sheet.
        server = LocalServer()
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("aprs")
        for browser in BROWSERS:
            for options in ({}, PHONE):
                with (self.subTest(browser=browser, phone=bool(options)),
                      self.interfaces(browser, server.url, 1, **options) as [page]):
                    page.keyboard.press("Escape")       # the Receivers menu lies over the readout on a phone
                    if options:
                        page.locator("#pane-handle").tap()
                    expect(page.locator('#pane-tabs [role="tab"]')).to_contain_text("APRS")
                    page.get_by_role("button", name="APRS's settings").click()
                    sheet = page.locator("#pane-settings")
                    expect(sheet).to_contain_text("Off: Radiolack does not transmit.")
                    boxes = sheet.locator("input[data-transmit]")
                    expect(boxes).to_have_count(5)
                    beacon = sheet.get_by_role("checkbox", name="Position beacon")
                    expect(beacon).to_have_attribute("aria-disabled", "true")
                    expect(beacon).to_have_accessible_description(
                        "Your position every 30 min Off: Radiolack does not transmit.")
                    beacon.click(force=True)       # Playwright waits for an aria-disabled box otherwise
                    expect(beacon).not_to_be_checked()
                    beacon.focus()
                    page.keyboard.press("Space")
                    expect(beacon).not_to_be_checked()
                    # The beacon's settings under it, and the messages' path, at their defaults, greyed.
                    interval = sheet.get_by_role("textbox", name="Interval")
                    expect(interval).to_have_value("30 min")
                    expect(interval).to_have_attribute("aria-disabled", "true")
                    expect(interval).not_to_be_editable()
                    expect(sheet.get_by_role("textbox", name="Symbol")).to_have_value("House")
                    expect(sheet.get_by_role("textbox", name="Comment")).to_have_value("")
                    expect(sheet.get_by_role("textbox", name="Path")).to_have_count(2)
                    expect(sheet.locator(".transmit-settings")).to_have_count(2)
                    why = sheet.get_by_role("button", name="Why?")
                    card = page.get_by_role("dialog", name="Transmission is off")
                    why.click()
                    expect(card).to_be_visible()
                    expect(card).to_contain_text("needs an amateur radio licence and a call sign")
                    expect(why).to_have_attribute("aria-expanded", "true")
                    if options:     # a sheet risen from the bottom edge
                        box = card.bounding_box()
                        self.assertAlmostEqual(box["y"] + box["height"], options["viewport"]["height"], delta=0.5)
                    card.get_by_role("button", name="Close").click()
                    expect(card).to_be_hidden()
                    expect(why).to_be_focused()
                    expect(why).to_have_attribute("aria-expanded", "false")
                    why.click()
                    expect(card).to_be_visible()
                    page.keyboard.press("Escape")
                    expect(card).to_be_hidden()
                    expect(sheet).to_be_visible()       # Escape closes the card alone
                    expect(why).to_be_focused()
                    if not options:
                        why.click()
                        expect(card).to_be_visible()
                        sheet.locator(".pane-settings-head h3").click()      # a press outside the card
                        expect(card).to_be_hidden()

    def test_lora_s_settings_show_lora_aprs_s_functions_greyed(self):
        # plugins.md, LoRa APRS's transmission, greyed: APRS's five functions, off and greyed, a press leaving each
        # off, then their frequency and spreading factor; the note and Why?'s card say what is received only.
        server = LocalServer()
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("lora")
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu
                page.get_by_role("button", name="LoRa's settings").click()
                sheet = page.locator("#pane-settings")
                boxes = sheet.locator("input[data-transmit]")
                expect(boxes).to_have_count(5)
                for name in ("Position beacon", "Acknowledgements", "Messages", "Digipeating", "Frames from KISS"):
                    box = sheet.get_by_role("checkbox", name=name)
                    expect(box).to_have_attribute("aria-disabled", "true")
                    box.click(force=True)       # Playwright waits for an aria-disabled box otherwise
                    expect(box).not_to_be_checked()
                expect(sheet.get_by_role("checkbox", name="Position beacon")).to_have_accessible_description(
                    "Your position every 30 min LoRa APRS alone. Radiolack does not transmit.")
                part = sheet.locator(".transmit-settings.shared")
                expect(part.locator("label")).to_have_text(["Frequency", "Spreading factor"])
                for name, value in (("Frequency", "433.775 MHz"), ("Spreading factor", "12, 4/5")):
                    field = part.get_by_role("textbox", name=name)
                    expect(field).to_have_value(value)
                    expect(field).to_have_attribute("aria-disabled", "true")
                    expect(field).not_to_be_editable()
                sheet.get_by_role("button", name="Why?").click()
                card = page.get_by_role("dialog", name="Transmission is off")
                expect(card).to_contain_text("needs an amateur radio licence and a call sign")
                expect(card).to_contain_text("Meshtastic and LoRaWAN are received only.")

    def test_sstv_s_settings_show_send_an_image_greyed(self):
        # plugins.md, Sending an image, greyed: under SSTV's own settings, its one transmit function, off and
        # greyed, which a press leaves off, its Mode and Image at their defaults, and Why?'s card.
        server = LocalServer()
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("sstv")
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu
                page.get_by_role("button", name="SSTV's settings").click()
                sheet = page.locator("#pane-settings")
                expect(sheet.get_by_label("Save every image", exact=True)).to_be_visible()
                boxes = sheet.locator("input[data-transmit]")
                expect(boxes).to_have_count(1)
                send = sheet.get_by_role("checkbox", name="Send an image")
                expect(send).to_have_attribute("aria-disabled", "true")
                expect(send).to_have_accessible_description(
                    "An image with your call sign over it and in its FSK ID Off: Radiolack does not transmit.")
                send.click(force=True)       # Playwright waits for an aria-disabled box otherwise
                expect(send).not_to_be_checked()
                mode = sheet.get_by_role("textbox", name="Mode")
                expect(mode).to_have_value("Robot 36")
                expect(mode).not_to_be_editable()
                expect(sheet.get_by_role("textbox", name="Image")).to_have_value("None chosen")
                sheet.get_by_role("button", name="Why?").click()
                expect(page.get_by_role("dialog", name="Transmission is off")).to_be_visible()

    def test_settings_show_the_station_s_transmit_part_greyed(self):
        # Settings' Transmit part (outputs-and-transmit.md, Settings): Call sign, the band plan's amateur
        # bands and Power, greyed at their defaults, which presses and keys leave; Why? opens its card
        # under the part, which Close or Escape closes, the menu staying open; on a phone too.
        server = LocalServer()
        server.start()
        self.addCleanup(server.stop)
        for browser in BROWSERS:
            for options in ({}, PHONE):
                with (self.subTest(browser=browser, phone=bool(options)),
                      self.interfaces(browser, server.url, 1, **options) as [page]):
                    page.keyboard.press("Escape")       # the Receivers menu
                    self.open_menu(page, "settings")
                    part = page.locator("#st-transmit-section")
                    expect(part).to_contain_text("Off: Radiolack does not transmit.")
                    call = part.get_by_role("textbox", name="Call sign")
                    expect(call).to_have_value("")
                    expect(call).not_to_be_editable()
                    # FT8's locator (plugins.md, FT8 and WSPR's transmission): empty, its button greyed too.
                    locator = part.get_by_role("textbox", name="Locator")
                    expect(locator).to_have_value("")
                    expect(locator).not_to_be_editable()
                    fill = part.get_by_role("button", name="From the antenna's position")
                    expect(fill).to_have_attribute("aria-disabled", "true")
                    fill.click(force=True)
                    expect(locator).to_have_value("")
                    bands = part.get_by_role("group", name="Bands your licence allows").get_by_role("checkbox")
                    expect(bands).to_have_count(21)         # Europe's plan, the default
                    expect(bands.first).to_have_accessible_name("2200 m")
                    expect(bands.last).to_have_accessible_name("3 cm")
                    two = part.get_by_role("checkbox", name="2 m", exact=True)
                    two.click(force=True)
                    expect(two).not_to_be_checked()
                    two.focus()
                    page.keyboard.press("Space")
                    expect(two).not_to_be_checked()
                    power = part.get_by_role("slider", name="Power: lowest")
                    expect(power).to_have_value("0")
                    power.focus()
                    page.keyboard.press("ArrowRight")
                    page.keyboard.press("End")
                    expect(power).to_have_value("0")
                    why = part.get_by_role("button", name="Why?")
                    card = part.get_by_role("region", name="Transmission is off")
                    why.click()
                    expect(card).to_be_visible()
                    expect(why).to_have_attribute("aria-expanded", "true")
                    card.get_by_role("button", name="Close").click()
                    expect(card).to_be_hidden()
                    expect(why).to_be_focused()
                    why.click()
                    page.keyboard.press("Escape")
                    expect(card).to_be_hidden()
                    expect(page.locator("#menu")).to_be_visible()       # Escape closes the card alone
                    expect(why).to_have_attribute("aria-expanded", "false")
                    # The voice's settings (outputs-and-transmit.md, Part 3): off, and Identification's defaults.
                    for name, checked in (("Voice", False), ("Allow paired devices to transmit", False),
                                          ("Reminder to say the call sign", True), ("Log of transmissions", True)):
                        box = part.get_by_role("checkbox", name=name, exact=True)
                        expect(box).to_have_attribute("aria-disabled", "true")
                        box.click(force=True)
                        expect(box).to_be_checked(checked=checked)
                    for name, value in (("Interval", "10 min"), ("Automatic identification", "Off"),
                                        ("CW speed", "20 words a minute"), ("Format", "Text")):
                        expect(part.get_by_role("textbox", name=name, exact=True)).to_have_value(value)

    def test_tx_and_the_voice_card_show_greyed_and_never_ask_for_the_microphone(self):
        # The VFO's voice (outputs-and-transmit.md, Part 3): TX beside the mode, and on a phone a large TX in the
        # bottom bar, greyed with its note; a press, or the arrow, opens the Voice card at the engine's defaults,
        # greyed, with Why?'s card; Escape closes them in turn. The microphone is never asked for: a stand-in
        # counts the page's requests, and no ptt message nor binary frame goes to the engine.
        url = self.serve()
        watch = ("window.mediaAsks = 0; if (navigator.mediaDevices) navigator.mediaDevices.getUserMedia = () => {"
                 " window.mediaAsks += 1; return Promise.reject(new DOMException('refused', 'NotAllowedError')); };")
        for browser in BROWSERS:
            for options in ({}, PHONE):
                with self.subTest(browser=browser, phone=bool(options)):
                    context = self.browsers[browser].new_context(**options)
                    self.addCleanup(context.close)
                    context.add_init_script(watch)      # before the interface's scripts
                    errors: list[str] = []
                    page = self.watched_page(context, browser, errors)
                    sent: list[str | bytes] = []
                    page.on("websocket", lambda socket: socket.on("framesent", lambda frame: sent.append(frame)))
                    page.goto(url)
                    expect(page.locator("#m-mode")).not_to_be_empty()
                    tx = page.locator("#tx-pad" if options else "#tx")
                    expect(tx).to_be_visible()
                    expect(tx).to_have_attribute("aria-disabled", "true")
                    expect(tx).to_have_accessible_description("Off: Radiolack does not transmit.")
                    if options:
                        tx.tap(force=True)      # Playwright waits for an aria-disabled button otherwise
                    else:
                        tx.click(force=True)
                    card = page.get_by_role("dialog", name="Voice")
                    expect(card).to_be_visible()
                    expect(page.locator("#tx-arrow")).to_have_attribute("aria-expanded", "true")
                    expect(card.locator("#voice-line")).to_contain_text("TX ")
                    expect(card.get_by_role("radio", name="Automatic")).to_have_attribute("aria-checked", "true")
                    expect(card.get_by_role("radio", name="Hold")).to_have_attribute("aria-checked", "true")
                    toggle = card.get_by_role("radio", name="Toggle")
                    toggle.click(force=True)        # Playwright waits for an aria-disabled button otherwise
                    expect(toggle).to_have_attribute("aria-checked", "false")
                    for name, value in (("Tone", "None"), ("Longest transmission", "3 min"),
                                        ("Transmit through", "The receiver shown"), ("Mic level", "0 dB")):
                        field = card.get_by_role("textbox", name=name, exact=True)
                        expect(field).to_have_value(value)
                        expect(field).not_to_be_editable()
                    expect(card.get_by_role("button", name="1750 Hz")).to_have_attribute("aria-disabled", "true")
                    expect(card.get_by_role("img", name="Microphone level: closed")).to_be_visible()
                    card.get_by_text("Advanced", exact=True).click()
                    expect(card.get_by_role("radio", name="Light")).to_have_attribute("aria-checked", "true")
                    expect(card.get_by_role("radio", name="2.5 kHz")).to_have_attribute("aria-checked", "true")
                    vox = card.get_by_role("checkbox", name="VOX", exact=True)
                    vox.click(force=True)
                    expect(vox).not_to_be_checked()
                    why = card.get_by_role("button", name="Why?")
                    why.click()
                    expect(card.get_by_role("region", name="Transmission is off")).to_be_visible()
                    page.keyboard.press("Escape")
                    expect(card.get_by_role("region", name="Transmission is off")).to_be_hidden()
                    expect(card).to_be_visible()
                    page.keyboard.press("Escape")
                    expect(card).to_be_hidden()
                    if not options:
                        expect(tx).to_be_focused()
                        page.keyboard.down(" ")         # held, as push to talk takes it
                        page.keyboard.up(" ")
                        page.locator("#tx-arrow").click()
                        expect(card).to_be_visible()
                        page.mouse.click(5, page.viewport_size["height"] - 5)       # a press outside closes it
                        expect(card).to_be_hidden()
                    self.assertEqual(page.evaluate("() => window.mediaAsks"), 0)
                    self.assertFalse([frame for frame in sent if isinstance(frame, bytes) or '"ptt"' in frame])
                    self.assertEqual(errors, [])

    def test_the_suggestion_starts_aprs_on_its_channel_and_opens_ads_b_s_card(self):
        # Where the band plan names a decoder within the span, a button follows the chips: APRS's starts it at
        # once on its channel, for every interface, and comes back after Stop; Decode's Suggestions switch
        # turns it off on its own interface alone. ADS-B's opens a card that decodes while listening. AIS's, on
        # its band's centre, starts it on its channel too, the receiver left where it was. On 2 m, FT4's
        # 144.170 MHz within the span brings FT8, FT4 and WSPR's button beside APRS's.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for device, name, button, source in (
                ("aprs", "APRS", "Decode APRS 144.800", {}), ("adsb", "ADS-B", "Decode ADS-B", {}),
                ("ais", "AIS", "Decode AIS 162.000", {"centre_hz": 162_300_000, "sample_rate_hz": 1_024_000})):
            server = LocalServer(source=RtlSdrSource(device, program=FAKE_RTL_TCP, **source))
            server.start()
            self.addCleanup(server.stop)
            for browser in BROWSERS:
                with self.subTest(browser=browser, device=device), \
                        self.interfaces(browser, server.url, 2) as [first, second]:
                    for page in (first, second):
                        page.keyboard.press("Escape")       # the Receivers menu

                    def suggestion(page):
                        return page.locator("#plugin-chips .plugin-suggest").filter(has_text=button)
                    if device == "adsb":                    # the receiver starts at 2 m: to 1090 MHz
                        first.locator("#freq").dblclick()
                        first.locator("#freq input").fill("1090")
                        first.locator("#freq input").press("Enter")
                    for page in (first, second):
                        expect(suggestion(page)).to_have_text(button)
                    suggestion(first).click()
                    if device == "adsb":
                        card = first.locator("#plugin-card")
                        expect(card).to_contain_text("Decode while listening")
                        expect(card.get_by_role("button", name="Reserve the receiver")).to_be_enabled()
                        card.get_by_role("button", name="Decode while listening").click()
                        expect(card).to_be_hidden()
                    for page in (first, second):
                        expect(page.locator("#plugin-chips .plugin-chip")).to_have_text(name)
                        expect(suggestion(page)).to_have_count(0)
                    expect(first.locator("#pane")).to_be_visible()
                    if device == "aprs":
                        expect(first.locator("#pane-head")).to_contain_text("The 144.800 MHz channel of the span")
                        first.get_by_role("button", name="APRS's settings").click()
                        # Given by the press, its frequency stays as typed would.
                        expect(first.get_by_label("Frequency (MHz)", exact=True)).to_have_value("144.800")
                        expect(first.get_by_label("Width", exact=True)).to_have_value("12.5")
                    elif device == "ais":
                        expect(first.locator("#pane-head")).to_contain_text("The 162.000 MHz channel of the span")
                        first.get_by_role("button", name="AIS's settings").click()
                        expect(first.get_by_label("Frequency (MHz)", exact=True)).to_have_value("162.000")
                    else:
                        expect(first.locator("#pane-head")).not_to_contain_text("reserved")
                    first.get_by_role("button", name=f"Stop {name}").click()
                    for page in (first, second):
                        expect(suggestion(page)).to_have_text(button)
                    first.keyboard.press("5")
                    first.locator("#decode-tabs").get_by_role("button", name="Options").click()
                    first.get_by_label("Suggestions", exact=True).set_checked(False)
                    expect(first.locator("#plugin-chips .plugin-suggest")).to_have_count(0)
                    expect(suggestion(second)).to_have_text(button)
                    first.get_by_label("Suggestions", exact=True).set_checked(True)
                    expect(suggestion(first)).to_have_text(button)

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_the_suggestion_starts_sstv_from_the_vfo_on_an_image_modes_centre(self):
        # plugins.md, SSTV's band plan and suggestion: the VFO on 144.500 MHz, the plan's image modes centre,
        # SSTV's button comes first, before APRS's channel of the span; a press starts it from the VFO, and its
        # chip takes the button's place. Off the entry, no button. FT4's 144.170 MHz within the span brings FT8,
        # FT4 and WSPR's button after APRS's, farther from the VFO.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP))
        ft8_button = "Decode FT8, FT4 and WSPR"
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu lies over the frequency
                buttons = page.locator("#plugin-chips .plugin-suggest")
                expect(buttons).to_have_text(["Decode APRS 144.800", ft8_button])
                page.locator("#freq").dblclick()
                page.locator("#freq input").fill("144.5")
                page.locator("#freq input").press("Enter")
                expect(buttons).to_have_text(["Decode SSTV 144.500", "Decode APRS 144.800", ft8_button])
                expect(buttons.first).to_have_attribute("title", "Start SSTV from the VFO")
                buttons.first.click()
                expect(page.locator("#plugin-chips .plugin-chip")).to_have_text("SSTV")
                expect(buttons).to_have_text(["Decode APRS 144.800", ft8_button])
                expect(page.locator("#pane-head")).to_contain_text("SSTV")
                page.get_by_role("button", name="Stop SSTV").click()
                expect(buttons).to_have_text(["Decode SSTV 144.500", "Decode APRS 144.800", ft8_button])
                page.locator("#freq").dblclick()
                page.locator("#freq input").fill("144.51")
                page.locator("#freq input").press("Enter")
                expect(buttons).to_have_text(["Decode APRS 144.800", ft8_button])

    def test_on_a_phone_the_map_and_its_aircraft_show_one_at_a_time(self):
        # On a phone, ADS-B's map fills the results and its table is one press away (Map | Aircraft); a
        # call sign's press there brings the map back with that aircraft's details at its foot, which its close
        # button closes. A tap that covers several aircraft asks which; a double tap zooms in where it lands.
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        server = LocalServer(source=RtlSdrSource("adsb", program=FAKE_RTL_TCP))
        server.start()
        self.addCleanup(server.stop)
        server.start_plugin("adsb")
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, server.url, 1, **PHONE) as [page]:
                page.keyboard.press("Escape")       # the Receivers menu lies over the readout
                page.locator("#pane-handle").tap()
                body = page.locator("#pane-body")
                canvas = body.locator(".map canvas")
                expect(canvas).to_be_visible()
                expect(body.locator(".map-note")).to_be_hidden()      # the map's files loaded
                expect(body.locator(".results-area")).to_be_hidden()
                shows_map = page.get_by_role("button", name="Map", exact=True)
                shows_table = page.get_by_role("button", name="Aircraft", exact=True)
                expect(shows_map).to_have_attribute("aria-pressed", "true")
                # The map's buttons stay at the right, halfway up, 36 px drawn and wider to a finger: 4 px beyond
                # their outer edges, + and − sharing the line between them (map-settings.md, The buttons).
                box = canvas.bounding_box()
                controls = body.locator(".map-controls").bounding_box()
                self.assertAlmostEqual(controls["x"] + controls["width"], box["x"] + box["width"] - 10, delta=0.5)
                self.assertAlmostEqual(controls["y"] + controls["height"] / 2, box["y"] + box["height"] / 2,
                                       delta=0.5)
                for name in ("Zoom in", "Zoom out", "Centre on the antenna: set its position in Map settings first",
                             MAP_SETTINGS):
                    button = page.get_by_role("button", name=name).bounding_box()
                    self.assertEqual((button["width"], button["height"]), (36, 36))
                zoom_in_box = page.get_by_role("button", name="Zoom in").bounding_box()
                hit = page.evaluate(
                    "([x, y]) => document.elementFromPoint(x, y)?.closest('button')?.getAttribute('aria-label') ?? null",
                    [zoom_in_box["x"] - 3, zoom_in_box["y"] - 3])
                self.assertEqual(hit, "Zoom in")
                hit = page.evaluate(
                    "([x, y]) => document.elementFromPoint(x, y)?.closest('button')?.getAttribute('aria-label') ?? null",
                    [zoom_in_box["x"] + 18, zoom_in_box["y"] + 35])
                self.assertEqual(hit, "Zoom in")
                shows_table.tap()
                expect(shows_table).to_have_attribute("aria-pressed", "true")
                expect(canvas).to_be_hidden()
                flight = FLIGHTS[0]
                pick = page.get_by_role("button", name=f"{flight.callsign}: select and centre the map on it")
                expect(pick).to_be_visible(timeout=CALLSIGN_WAIT_MS)
                pick.tap()
                expect(canvas).to_be_visible()
                expect(shows_map).to_have_attribute("aria-pressed", "true")
                foot = body.locator(".map-foot")
                expect(foot.locator("h3")).to_have_text(flight.callsign)
                expect(foot.locator("dl")).to_contain_text("Altitude")
                foot.get_by_role("button", name="Close the details").tap()
                expect(foot).to_be_hidden()
                # Zoomed out to the world, − dimmed there, a tap at its centre covers both aircraft. (A dimmed
                # button is aria-disabled, which Playwright waits on: force taps on.)
                zoom_out = page.get_by_role("button", name="Zoom out")
                for _ in range(12):
                    zoom_out.tap(force=True)
                expect(zoom_out).to_have_attribute("aria-disabled", "true")
                page.wait_for_timeout(400)      # the glide ends: a press would stop it where it is
                cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                page.touchscreen.tap(cx, cy)
                expect(foot.locator("h3")).to_have_text("Which aircraft?")
                choices = foot.locator(".map-choices button")
                expect(choices).to_have_count(len(FLIGHTS))
                other = FLIGHTS[1].callsign
                choices.filter(has_text=other).tap()
                expect(foot.locator("h3")).to_have_text(other)
                foot.get_by_role("button", name="Close the details").tap()
                expect(foot).to_be_hidden()
                # Quick taps gather while the zoom glides: eleven from the widest zoom, 2, reach 13, one level
                # short of the highest, and a twelfth dims + there. One level below it, where the world's lines are
                # few (drawing them all may hold a slow runner's taps further apart than a double tap's), a double
                # tap zooms in.
                zoom_in = page.get_by_role("button", name="Zoom in")
                for _ in range(11):
                    zoom_in.tap()
                page.wait_for_timeout(400)      # the glide ends
                expect(zoom_in).not_to_have_attribute("aria-disabled", "true")
                zoom_in.tap()
                expect(zoom_in).to_have_attribute("aria-disabled", "true")
                zoom_out.tap()
                expect(zoom_in).to_have_attribute("aria-disabled", "false")
                page.touchscreen.tap(cx, cy - 150)
                page.touchscreen.tap(cx, cy - 150)
                expect(zoom_in).to_have_attribute("aria-disabled", "true")
                # Map settings rises as a sheet; a tap on its text keeps the focus in it, and a keyboard's Escape
                # closes it, the focus back on Map settings.
                settings = page.get_by_role("button", name=MAP_SETTINGS)
                settings.tap()
                sheet = page.get_by_role("dialog", name="Map settings")
                expect(sheet).to_be_visible()
                sheet.locator(".map-settings-part").first.tap()
                expect(sheet).to_be_focused()
                # A keyboard's keys there stay in the sheet: nothing tunes or changes the mode behind it.
                vfo = page.locator("#freq").get_attribute("aria-valuenow")
                mode = page.locator("#m-mode").text_content()
                for key in ("ArrowLeft", "ArrowRight", "+", "m"):
                    page.keyboard.press(key)
                page.wait_for_timeout(500)          # the interface shows a change within its 400 ms refresh
                expect(page.locator("#freq")).to_have_attribute("aria-valuenow", vfo)
                expect(page.locator("#m-mode")).to_have_text(mode)
                expect(sheet).to_be_focused()
                page.keyboard.press("Escape")
                expect(sheet).to_be_hidden()
                expect(settings).to_be_focused()

    @staticmethod
    def readout_at(page: Page, fraction: float) -> tuple[float, str]:
        """The readout under the pointer, moved over the spectrum at ``fraction``
        of the way from its first pixel to its last: its frequency in MHz, and
        its text."""
        box = page.locator("#specwrap").bounding_box()
        page.mouse.move(box["x"] + 1 + (box["width"] - 2) * fraction, box["y"] + box["height"] * 0.3)
        text = page.locator("#hoverinfo").inner_text()
        return float(text.split(" ", 1)[0]), text

    def view_edges(self, page: Page) -> tuple[float, float]:
        """The frequencies, in MHz, at the spectrum's first and last pixels."""
        return self.readout_at(page, 0)[0], self.readout_at(page, 1)[0]

    @staticmethod
    def band_title_at(page: Page, fraction: float) -> str:
        """The band strip's title with the pointer over it at ``fraction`` of
        the way from its first pixel to its last."""
        box = page.locator("#band").bounding_box()
        page.mouse.move(box["x"] + 1 + (box["width"] - 2) * fraction, box["y"] + box["height"] / 2)
        return page.locator("#band").get_attribute("title")

    @staticmethod
    def overview_point(page: Page, frequency_hz: float) -> tuple[float, float]:
        """The middle of the overview bar's height over ``frequency_hz``, to
        the nearest whole px, which every browser's pointer events give as
        it is: the bar spans the band plan from 1 kHz to its end, 10.5 GHz,
        on a logarithmic scale, where 40 m is 2 px wide."""
        box = page.locator("#overview").bounding_box()
        share = (math.log10(frequency_hz) - 3) / (math.log10(10.5e9) - 3)
        return round(box["x"] + box["width"] * share), round(box["y"] + box["height"] / 2)

    def test_the_overview_bar_frames_a_band_from_any_view(self):
        # The bar above the band strip shows the whole band plan: a click
        # frames the band under it, whatever the view, and a drag each band
        # it passes, the last one framed when it ends; its tooltip names the
        # band and its edges. Display hides it, and so does the band plan.
        url = self.serve()      # the simulated band, 2.4 MHz around 145 MHz
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                page.keyboard.press("Escape")       # the Receivers menu lies over the views
                bar = page.locator("#overview")
                expect(bar).to_be_visible()
                self.assertEqual(bar.bounding_box()["height"], 10)        # with a mouse
                for frequency_hz, title, (low, high) in (
                        (math.sqrt(7e6 * 7.2e6), f"40 m amateur {DOT} 7.000\N{EN DASH}7.200 MHz", (6.984, 7.216)),
                        (10.25e9, f"3 cm amateur {DOT} 10000.000\N{EN DASH}10500.000 MHz", (9920, 10500))):
                    page.mouse.move(*self.overview_point(page, frequency_hz))
                    expect(bar).to_have_attribute("title", title)
                    page.mouse.down()
                    page.mouse.up()
                    # A margin on each side, within the plan's end. The readout lies a pixel inside each
                    # edge: a pixel of the 3 cm view is about 0.45 MHz.
                    edges, pixel = self.view_edges(page), (high - low) / page.locator("#specwrap").bounding_box()["width"]
                    self.assertAlmostEqual(edges[0], low, delta=max(0.01, 1.5 * pixel))
                    self.assertAlmostEqual(edges[1], high, delta=max(0.01, 1.5 * pixel))
                # From 3 cm to FM broadcast, through the bands between: the view frames FM broadcast.
                page.mouse.move(*self.overview_point(page, 10.25e9))
                page.mouse.down()
                page.mouse.move(*self.overview_point(page, 97e6), steps=8)
                page.mouse.up()
                low, high = self.view_edges(page)
                self.assertAlmostEqual(low, 85.86, delta=0.02)
                self.assertAlmostEqual(high, 109.64, delta=0.02)
                self.open_menu(page, "display")
                choice, band_plan = page.locator("#ov-overview"), page.locator("#ov-plan")
                expect(choice).to_be_checked()
                choice.uncheck()
                expect(bar).to_be_hidden()
                choice.check()
                expect(bar).to_be_visible()
                band_plan.uncheck()
                expect(bar).to_be_hidden()
                expect(choice).to_be_disabled()
                band_plan.check()
                expect(bar).to_be_visible()
                expect(choice).to_be_enabled()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_the_view_goes_past_the_span_of_a_receiver_that_tunes(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP))     # 2.4 MHz around 145 MHz, the VFO on 145.6
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(f"RTL-SDR {DOT} 2.400 MS/s")
                page.keyboard.press("Escape")       # the Receivers menu lies over the spectrum
                (low, low_text), (high, high_text) = self.readout_at(page, 0), self.readout_at(page, 1)
                self.assertAlmostEqual(low, 143.8, delta=0.01)
                self.assertAlmostEqual(high, 146.2, delta=0.01)
                self.assertRegex(low_text, rf" MHz {DOT} -?\d+ dB")      # levels: in the span
                self.assertTrue(self.band_title_at(page, 0.75).startswith(
                    f"2 m amateur {DOT} Repeater outputs {DOT} 145.575\N{EN DASH}145.794 MHz"))
                page.keyboard.press("-")    # one step out passes the detent at the span's width
                (low, low_text), (high, high_text) = self.readout_at(page, 0), self.readout_at(page, 1)
                self.assertAlmostEqual(high - low, 2.4 * 1.5 / 1.15, delta=0.01)
                for text in (low_text, high_text):
                    self.assertIn(f" MHz {DOT} outside the span", text)
                page.keyboard.press("+")    # one step in stops at the span, which it frames
                low, high = self.view_edges(page)
                self.assertAlmostEqual(low, 143.8, delta=0.01)
                self.assertAlmostEqual(high, 146.2, delta=0.01)
                for _ in range(9):
                    page.keyboard.press("-")
                low, high = self.view_edges(page)
                self.assertAlmostEqual(high - low, 2.4 / 1.15 * 1.5 ** 9, delta=0.2)      # past ten spans
                expect(page.locator("#span-fit")).to_be_visible()
                # Zoomed out, a band whose ranges would be too narrow shows as one block.
                where = (145 - low) / (high - low)
                self.assertEqual(self.band_title_at(page, where),
                                 f"2 m amateur {DOT} 144.000\N{EN DASH}146.000 MHz {DOT} drag: spectrum height")
                page.mouse.down()
                page.mouse.up()             # a click frames the band
                low, high = self.view_edges(page)
                self.assertAlmostEqual(low, 143.84, delta=0.01)
                self.assertAlmostEqual(high, 146.16, delta=0.01)
                page.keyboard.press("0")    # frames the span
                low, high = self.view_edges(page)
                self.assertAlmostEqual(low, 143.8, delta=0.01)
                self.assertAlmostEqual(high, 146.2, delta=0.01)
                expect(page.locator("#span-fit")).to_be_hidden()
                expect(page.locator("#src-center")).to_have_value("145.000")     # the view alone moved
                expect(page.locator("#freq")).to_have_attribute("aria-valuenow", "145600000")

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_a_click_outside_the_span_moves_it_for_every_interface(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        for browser in BROWSERS:
            url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP))     # each browser starts on 145 MHz
            with self.subTest(browser=browser), self.interfaces(browser, url, 2) as [first, second]:
                expect(first.locator("#status")).to_contain_text(f"RTL-SDR {DOT} 2.400 MS/s")
                for page in (first, second):
                    page.keyboard.press("Escape")   # the Receivers menu lies over the spectrum
                for _ in range(7):
                    first.keyboard.press("-")       # about 35.6 MHz wide, from 118.9 MHz
                view = self.view_edges(first)
                _, text = self.readout_at(first, 0.08)
                self.assertRegex(text, rf"^\d+\.\d+ MHz {DOT} outside the span {DOT} Airband$")
                expect(first.locator("#tune-tip")).to_have_text("Click: tune here")
                expect(first.locator("#span-preview")).to_be_visible()
                first.mouse.down()
                first.mouse.up()
                expect(first.locator("#tune-tip")).to_be_hidden()      # at once, with the preview
                expect(first.locator("#span-preview")).to_be_hidden()
                for page in (first, second):        # once frames come from there, the airband's mode
                    expect(page.locator("#m-mode")).to_have_text("AM")
                vfo = int(first.locator("#freq").get_attribute("aria-valuenow"))
                centre = in_use(vfo - 75_000) / 1e6     # asked a 32nd of the span below the VFO, on the grid
                for page in (first, second):
                    expect(page.locator("#freq")).to_have_attribute("aria-valuenow", str(vfo))
                    expect(page.locator("#src-center")).to_have_value(mhz(vfo - 75_000))
                expect(first.locator("#span-next")).to_be_hidden()
                low, high = self.view_edges(first)  # a view looking elsewhere stays
                self.assertAlmostEqual(low, view[0], delta=0.001)
                self.assertAlmostEqual(high, view[1], delta=0.001)
                low, high = self.view_edges(second)     # one that framed the span frames the new one
                self.assertAlmostEqual(low, centre - 1.2, delta=0.01)
                self.assertAlmostEqual(high, centre + 1.2, delta=0.01)

    def waterfall_readout_at(self, page: Page, frequency_mhz: float, age: int) -> str:
        """The readout under the pointer, moved over the waterfall at
        ``frequency_mhz``, which the view shows, on the line ``age`` lines
        below the newest."""
        low, high = self.view_edges(page)
        box = page.locator("#wfwrap").bounding_box()
        page.mouse.move(box["x"] + 1 + (box["width"] - 2) * (frequency_mhz - low) / (high - low), box["y"] + age + 0.5)
        return page.locator("#hoverinfo").inner_text()

    @unittest.skipUnless(os.name == "posix", "the fake rtl_tcp program stops on SIGTERM")
    def test_a_step_into_the_edge_moves_the_span_once_and_the_waterfall_slides_with_it(self):
        FakeRtlTcpRuns(self)    # where the fake rtl_tcp program imports from
        age = 60                # a waterfall line older than the move: 2.4 s at 25 lines a second
        for browser in BROWSERS:
            url = self.serve(RtlSdrSource(program=FAKE_RTL_TCP))     # each browser starts on 145 MHz, the VFO on 145.6
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(f"RTL-SDR {DOT} 2.400 MS/s")
                self.open_menu(page, "radio")
                page.locator("#dm-step").select_option("25000")
                page.keyboard.press("Escape")       # closes the menu, which lies over the spectrum
                deadline = time.monotonic() + TIMEOUT_MS / 1000
                while " ago" not in self.waterfall_readout_at(page, 145.5, age):
                    self.assertLess(time.monotonic(), deadline, f"the waterfall has no line {age} lines down")
                    page.wait_for_timeout(100)
                freq = page.locator("#freq")
                freq.focus()
                for _ in range(4):      # steps of 250 kHz: the second goes past 145.96 MHz, into the span's upper tenth
                    freq.press("Shift+ArrowUp")
                deadline = time.monotonic() + TIMEOUT_MS / 1000
                # The view frames the new span, asked at 146.025 MHz, on the grid 15 kHz below.
                self.assertEqual(in_use(146_025_000), 146_010_000)
                while abs(self.view_edges(page)[0] - 144.81) > 0.005:
                    self.assertLess(time.monotonic(), deadline, "the span did not move")
                    page.wait_for_timeout(50)
                # The waterfall's older lines keep their frequencies, within the new span only.
                self.assertNotIn(" dB", self.waterfall_readout_at(page, 146.7, age))
                self.assertRegex(self.waterfall_readout_at(page, 145.5, age), rf"^145\.\d+ MHz {DOT} -?\d+ dB {DOT} \d+ s ago")
                # One move, 75 kHz below the step that went past: the steps made meanwhile add up.
                expect(page.locator("#src-center")).to_have_value("146.025")
                expect(freq).to_have_attribute("aria-valuenow", "146600000")
                centres = [message["centre_hz"] for message in map(json.loads, self.sent[page]) if "centre_hz" in message]
                self.assertEqual(centres, [146_025_000])
                low, high = self.view_edges(page)
                self.assertAlmostEqual(high, 147.21, delta=0.005)

    def test_the_waterfall_draws_each_line_at_its_frequencies(self):
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                up, down, half, fine, again = page.evaluate(WATERFALL_PROBE)
                self.assertEqual(up, [[1, 2, 3, 4, 5, 6, 7, 8], [40, 50, 60, 70, 80, 0, 0, 0]])
                self.assertEqual(down, [[0, 0, 1, 2, 3, 4, 5, 6], [20, 30, 40, 50, 60, 70, 80, 0]])
                self.assertEqual(half[1], [30, 40, 50, 60, 70, 80, 0, 0])
                self.assertEqual(fine, [[0, 0, 31, 41, 51, 61, 0, 0], [0] * 8])
                self.assertEqual(again, half)

    @staticmethod
    def spectrum_at(page: Page, x: float) -> tuple[float, int]:
        """The readout with the pointer over the spectrum ``x`` pixels from
        its left edge: the frequency in MHz and the level in dB."""
        box = page.locator("#specwrap").bounding_box()
        page.mouse.move(box["x"] + x, box["y"] + box["height"] * 0.3)
        text = page.locator("#hoverinfo").inner_text()
        found = re.match(rf"^(\d+\.\d+) MHz {DOT} (-?\d+) dB", text)
        if not found:
            raise AssertionError(f"no level in the readout: {text}")
        return float(found.group(1)), int(found.group(2))

    @staticmethod
    def edges_apart(page: Page, width_hz: float) -> float:
        """How far apart, in Hz, ``view_edges`` reads the edges of a view
        ``width_hz`` wide: from the spectrum's first pixel to its last."""
        width = page.locator("#specwrap").bounding_box()["width"]
        return width_hz * (width - 2) / width

    @staticmethod
    def spectrum_x(page: Page, view: tuple[float, float], frequency_hz: float) -> float:
        """Where ``frequency_hz`` lies on the spectrum, in pixels from its left
        edge, in ``view``, whose edges are given in MHz."""
        width = page.locator("#specwrap").bounding_box()["width"]
        return 1 + (width - 2) * (frequency_hz / 1e6 - view[0]) / (view[1] - view[0])

    def bins_drawn(self, page: Page, view: tuple[float, float], carriers: tuple[int, int]) -> dict:
        """What the spectrum shows of two carriers, as the readout gives it:
        the strongest level within 3 Hz of each, the level halfway between
        them and 40 Hz below the first, and, in pixels, where the bin that
        holds the first gives way to the next one up."""
        def level(frequency_hz: float) -> int:
            return self.spectrum_at(page, self.spectrum_x(page, view, frequency_hz))[1]

        first, second = carriers
        found = {"peaks": [max(level(f + offset) for offset in range(-3, 4)) for f in carriers],
                 "between": level((first + second) / 2), "beyond": level(first - 40), "edge": None}
        x, end = self.spectrum_x(page, view, first - 2.5), self.spectrum_x(page, view, first + 4.5)
        start = self.spectrum_at(page, x)[1]
        while found["edge"] is None and x < end:
            x += 1
            if self.spectrum_at(page, x)[1] != start:
                found["edge"] = x
        return found

    def test_the_zoom_goes_on_into_the_fine_spectrum_of_the_vfo_s_channel(self):
        # Two carriers 20 Hz apart, either side of the VFO: within one bin of
        # the wide spectrum, 293 Hz wide, and apart among the fine one's.
        carriers = (145_601_000, 145_601_020)
        always = Schedule(((0.0, 1e9),), 2e9)
        url = self.serve(SyntheticBand(emitters=[Emitter(f, -40.0, always, "cw") for f in carriers]))
        narrowest_hz = 16 * 48_000 / 8192      # 16 bins of the fine spectrum
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                page.keyboard.press("Escape")       # the Receivers menu lies over the spectrum
                resolution, freq = page.locator("#ds-resolution"), page.locator("#freq")
                expect(resolution).to_have_text(WIDE_RESOLUTION)
                freq.dblclick()
                page.locator("#freq input").fill("145.60101")
                page.locator("#freq input").press("Enter")
                expect(freq).to_have_attribute("aria-valuenow", "145601010")
                for _ in range(30):                 # past the wide spectrum's narrowest view, to the fine one's
                    page.keyboard.press("+")
                expect(resolution).to_have_text(FINE_RESOLUTION)
                self.assertIn({"type": "fine", "on": True}, map(json.loads, self.sent[page]))
                view = self.view_edges(page)
                self.assertAlmostEqual((view[1] - view[0]) * 1e6, self.edges_apart(page, narrowest_hz), delta=2)
                self.assertLess(view[0] * 1e6, carriers[0] - 40)
                self.assertGreater(view[1] * 1e6, carriers[1])
                pixel_hz = (view[1] - view[0]) * 1e6 / (page.locator("#specwrap").bounding_box()["width"] - 2)

                def drawn(vfo_hz: int, edge: float | None = None) -> dict:
                    """Waits until three fine frames of the channel at
                    ``vfo_hz`` came and the spectrum shows the carriers apart,
                    and, given ``edge``, the first carrier's bin edge 1 Hz
                    above it."""
                    deadline = time.monotonic() + TIMEOUT_MS / 1000
                    while True:
                        found = None
                        if sum(abs(centre - vfo_hz) < 0.01 for centre in self.fine[page]) >= 3:
                            found = self.bins_drawn(page, view, carriers)
                            apart = (found["between"] <= min(found["peaks"]) - 10
                                     and found["beyond"] <= min(found["peaks"]) - 20 and found["edge"] is not None)
                            moved = edge is None or (found["edge"] is not None
                                                     and abs((found["edge"] - edge) * pixel_hz - 1) < 0.35)
                            if apart and moved:
                                return found
                        self.assertLess(time.monotonic(), deadline, f"the carriers do not show as expected: {found}")
                        page.wait_for_timeout(100)

                before = drawn(145_601_010)
                freq.focus()
                freq.press("ArrowUp")               # the Automatic step: 1 Hz
                freq.blur()
                expect(freq).to_have_attribute("aria-valuenow", "145601011")
                # The fine frames' bins move up 1 Hz with the VFO, the carriers stay where they are, and so does the view.
                drawn(145_601_011, before["edge"])
                self.assertEqual(self.view_edges(page), view)
                for _ in range(16):                 # out, past the hysteresis
                    page.keyboard.press("-")
                expect(resolution).to_have_text(WIDE_RESOLUTION)
                asked = [message["on"] for message in map(json.loads, self.sent[page]) if message.get("type") == "fine"]
                self.assertEqual(asked[-1], False)
                low, high = self.view_edges(page)
                self.assertGreater((high - low) * 1e6, 72 * 293)

    def test_an_engine_without_the_fine_spectrum_keeps_the_wide_one_s_zoom(self):
        self.enterContext(mock.patch("radiolack.server.SPECTRA", ()))    # an engine older than the fine spectrum
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                page.keyboard.press("Escape")       # the Receivers menu lies over the spectrum
                for _ in range(30):
                    page.keyboard.press("+")
                low, high = self.view_edges(page)
                narrowest = self.edges_apart(page, 16 * 2_400_000 / 8192)     # 16 wide bins
                self.assertAlmostEqual((high - low) * 1e6, narrowest, delta=2)
                expect(page.locator("#ds-resolution")).to_have_text(WIDE_RESOLUTION)
                self.assertNotIn("fine", [json.loads(message).get("type") for message in self.sent[page]])
                self.assertEqual(self.fine[page], [])

    def test_steps_stop_at_the_edge_of_the_simulated_span(self):
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                self.open_menu(page, "radio")
                page.locator("#dm-step").select_option("25000")
                page.keyboard.press("Escape")       # closes the menu, which lies over the spectrum
                span = self.view_edges(page)
                freq = page.locator("#freq")
                freq.focus()
                for _ in range(8):      # steps of 250 kHz, from 145.6 MHz: a source that does not tune keeps its span
                    freq.press("Shift+ArrowUp")
                expect(freq).to_have_attribute("aria-valuenow", "146200000")
                self.assertEqual(self.view_edges(page), span)
                self.assertEqual([message for message in self.sent[page] if "centre_hz" in message], [])

    def test_the_view_leaves_the_simulated_span_and_comes_back_to_the_vfo_or_the_span(self):
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                page.keyboard.press("Escape")       # the Receivers menu lies over the spectrum
                fit = page.get_by_role("button", name="Show the whole span")
                expect(fit).to_be_hidden()          # the view frames the span
                span = self.view_edges(page)
                for _ in range(3):
                    page.keyboard.press("-")        # past the span, as with a receiver that tunes
                low, high = self.view_edges(page)
                self.assertAlmostEqual(high - low, 2.4 / 1.15 * 1.5 ** 3, delta=0.02)
                expect(fit).to_be_visible()
                page.keyboard.press("0")
                self.assertEqual(self.view_edges(page), span)
                for _ in range(3):
                    page.keyboard.press("+")
                box = page.locator("#specwrap").bounding_box()
                y = box["y"] + box["height"] * 0.3
                page.mouse.move(box["x"] + box["width"] * 0.1, y)
                page.mouse.down()
                page.mouse.move(box["x"] + box["width"] * 0.9, y, steps=10)     # the view goes down, the VFO stays
                page.mouse.up()
                vfo = int(page.locator("#freq").get_attribute("aria-valuenow"))
                back = page.locator("#vfo-return")
                expect(back).to_have_text(f"{mhz(vfo)} MHz")
                self.assertEqual(back.evaluate("(back) => back.lastChild.nodeName"), "svg")    # its arrow, on the right
                expect(back).to_have_attribute("aria-label", f"Show the VFO, at {mhz(vfo)} MHz")
                back.click()
                expect(back).to_be_hidden()
                low, high = self.view_edges(page)   # around the VFO, at the same zoom
                self.assertAlmostEqual((low + high) / 2, vfo / 1e6, delta=0.001)
                self.assertAlmostEqual(high - low, (span[1] - span[0]) / 1.5 ** 3, delta=0.01)
                fit.click()
                expect(fit).to_be_hidden()
                self.assertEqual(self.view_edges(page), span)

    def test_the_view_visits_the_whole_plan_and_tunes_nothing_beyond_reach(self):
        # The simulated band, whose reach is its span: zooming out holds at
        # the span's width, then goes on to the whole plan, from 0 Hz. Beyond
        # the span nothing tunes: a mouse sees why before the click, and the
        # status line says it after; the context menu there disables Tune and
        # Ignore and keeps the rest.
        url = self.serve()      # the simulated band, from 143.8 to 146.2 MHz, the VFO on 145.6 MHz
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                expect(page.locator("#status")).to_contain_text(FRAME_RATE)
                page.keyboard.press("Escape")       # the Receivers menu lies over the spectrum
                span = self.view_edges(page)
                page.keyboard.press("-")            # one step out passes the detent at the span's width
                low, high = self.view_edges(page)
                self.assertAlmostEqual(high - low, 2.4 * 1.5 / 1.15, delta=0.01)
                for _ in range(25):
                    page.keyboard.press("-")        # out to the whole plan, and no further
                width = page.locator("#specwrap").bounding_box()["width"]
                low, high = self.view_edges(page)   # the spectrum's second pixel and its last but one
                self.assertAlmostEqual(low, PLAN_END_MHZ / width, delta=0.05)
                self.assertAlmostEqual(high, PLAN_END_MHZ * (width - 1) / width, delta=0.05)
                _, text = self.readout_at(page, 0.5)
                self.assertIn(f" MHz {DOT} out of reach", text)
                expect(page.locator("#tune-tip")).to_have_text("Beyond the receiver's range: a click tunes nothing")
                expect(page.locator("#span-preview")).to_be_hidden()
                demods = len([m for m in map(json.loads, self.sent[page]) if m.get("type") == "demod"])
                page.mouse.down()
                page.mouse.up()
                expect(page.locator("#status")).to_have_text(re.compile(
                    rf"^\d+\.\d+ MHz is beyond this receiver's range \(143\.800 to 146\.200 MHz\) {DOT} Synthetic source"))
                expect(page.locator("#freq")).to_have_attribute("aria-valuenow", "145600000")
                self.assertEqual(len([m for m in map(json.loads, self.sent[page]) if m.get("type") == "demod"]), demods)
                ctx = page.locator("#ctx")
                page.mouse.click(*self.spectrum_point(page, 0.5), button="right")
                expect(ctx).to_be_visible()
                for name in ("Tune here", "Ignore in the scanner"):
                    expect(ctx.get_by_role("menuitem", name=name)).to_be_disabled()
                for name in ("Add to bookmarks", "Centre the view here", "Zoom to the segment"):
                    expect(ctx.get_by_role("menuitem", name=name)).to_be_enabled()
                expect(ctx.get_by_role("menuitem", name="Add to bookmarks")).to_be_focused()
                page.keyboard.press("Escape")
                expect(ctx).to_be_hidden()
                page.keyboard.press("0")            # frames the span: there, Tune is back
                self.assertEqual(self.view_edges(page), span)
                page.mouse.click(*self.spectrum_point(page, 0.3), button="right")
                expect(ctx.get_by_role("menuitem", name="Tune here")).to_be_enabled()
                expect(ctx.get_by_role("menuitem", name="Ignore in the scanner")).to_be_enabled()
                page.keyboard.press("Escape")

    @staticmethod
    def spectrum_point(page: Page, fraction: float) -> tuple[float, float]:
        """The point of the spectrum ``fraction`` of the way from its first
        pixel to its last, where readout_at puts the pointer."""
        box = page.locator("#specwrap").bounding_box()
        return box["x"] + 1 + (box["width"] - 2) * fraction, box["y"] + box["height"] * 0.3

    def test_a_span_too_narrow_to_see_shows_as_a_marker(self):
        # Seen from far, the span shows as a marker 2 px wide in the spectrum
        # and the waterfall, which holds no measurement.
        url = self.serve()
        for browser in BROWSERS:
            with self.subTest(browser=browser), self.interfaces(browser, url, 1) as [page]:
                found = page.evaluate(SPAN_MARKER_PROBE)
                self.assertEqual(found["marker"], [3, 5])
                self.assertIsNone(found["wide"])                # 3 px wide: the span itself
                self.assertEqual(found["doubled"], [1.5, 5.5])  # 2 CSS px at twice the scale
                plain, marked = found["spectrum"]
                for x in (3, 4):
                    self.assertGreater(marked[x], plain[x] + 50)
                for x in (0, 1, 2, 5, 6, 7):
                    self.assertEqual(marked[x], plain[x])
                self.assertEqual([found["waterfall"][x] > 90 for x in range(8)], [False] * 3 + [True] * 2 + [False] * 3)
                self.assertEqual([found["waterfall"][x] for x in (0, 1, 2, 5, 6, 7)], [0] * 6)
                self.assertEqual(found["extents"], [[-0.7e6, 6.425e9], [0, 146.2e6], [0, 6.425e9]])
                self.assertEqual(found["fitted"], [[0, 4], [0, 100], [98, 100]])
                self.assertEqual(found["inView"], [[0, 0], [0, 2], [2, 2], [1, 3], [3, 3], [0, 3]])
                self.assertEqual(found["decimals"], [0, 0, 0, 1, 2, 3, 6, 6])
                self.assertEqual(found["note"], "5760.000 MHz is beyond this receiver's range (0.000 to 1767.200 MHz)")


if __name__ == "__main__":
    unittest.main()
