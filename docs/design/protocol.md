# Interface protocol

How the engine and the interface talk. Protocol version 9; a change names
the version that brought it.

The interface opens one WebSocket to `/stream` on the server that served it.
The server accepts the connection only when its `Host` header names the
server (`127.0.0.1:<port>` or `localhost:<port>`) and its `Origin` header is
the interface's own origin (`http://127.0.0.1:<port>` or
`http://localhost:<port>`). Browsers always send `Origin` with a WebSocket
handshake, so a page from another site cannot read the stream.

A device that remote access serves, a remote client, opens its stream on
remote access's HTTPS server instead, with its session cookie
([Remote access](#remote-access)). It receives the same messages, apart
from this computer's own states, with lighter spectrum frames, and may not
change this computer's own settings nor ask for a problem report: the engine keeps its device's
preferences apart from this computer's.

## From the engine

1. First, one JSON text message:

   ```json
   {"type": "hello", "protocol": 9, "version": "0.13.0", "remote": false,
    "scanners": ["peaks", "memory", "history", "sweep", "signals", "scans"], "recording": ["audio", "iq"],
    "measures": ["carrier", "driver_pll", "calibration"], "spectra": ["fine"],
    "band_plans": [{"id": "europe", "name": "Europe (ITU Region 1)"}, {"id": "france", "name": "France (metropolitan)"},
                   {"id": "americas", "name": "Americas (ITU Region 2)"},
                   {"id": "asia-pacific", "name": "Asia-Pacific (ITU Region 3)"}],
    "listings": ["rtl_sdr"],
    "radios": [{"id": 1, "kind": "rtl_sdr", "device": "0", "tuner": "Rafael Micro R820T", "status": "idle",
                "centre_hz": 145000000, "scan": null, "recording": [], "plugins": [], "reserved": null}],
    "plugins": [], "transmit": false, "voice": {"settings": {...}, "identification": {...}, "choices": {...}}}
   ```

   `version` is the version of the Radiolack that runs, which About shows on
   every interface, remote clients included; an engine older than About
   sends none.

   `remote` is true for a remote client. `scanners` lists the scanners that
   the engine runs: `peaks`, which finds the signals in the span (the
   scanner state and the signals found, below), `memory`, the memory scan
   (the scanner state's `scan` and `memory`, below), `history`, which
   keeps the channels where signals were found (the observations, below),
   `sweep`, the range scan, which the protocol calls the sweep (the
   scanner state's `sweep_low_hz`, `sweep_high_hz`, `sweep_window_s`,
   `stopped_scan` and `sweep`, below), and `signals`, the range scan over
   the current window that a `scanner` message's `scan` value `signals`
   starts (the scanner state's `listen_s` and `signals`, below), and
   `scans`, which keeps each range scan under a name with the channels it
   found (the kept scans, below).
   An engine older than the scanners sends no `scanners`: it runs none.
   `recording` lists what the engine records: `audio`, the audio of the
   VFO, and `iq`, the receiver's raw I/Q (the recording state and the
   recordings, below). An engine older than the recordings sends no
   `recording`: it records nothing; one older than the I/Q recordings lists
   `audio` alone. `measures` lists what the engine measures when an
   interface asks: `carrier`, the carrier at the VFO (the carrier's
   measure, below), `driver_pll`, the check of the rtl-sdr driver's
   computation on that carrier (the driver's check, below), and
   `calibration`, the automatic calibration (the calibration state,
   below). An engine older than the calibration sends no `measures`: it
   measures nothing; one older than the driver's check lists `carrier`
   alone, and one older than the automatic calibration does not list
   `calibration`. `spectra` lists
   the spectra that the engine sends, besides the spectrum frames, to an
   interface that asks: `fine`, the fine spectrum of the VFO's channel (the
   fine frames, below). An engine older than the fine spectrum sends no
   `spectra`: it sends none. `band_plans` lists the band plans that the
   engine offers, in the order the Bookmarks menu shows them: each `id`,
   which names it in the band plan message and in the `band_plan` message
   and names its file, `bandplan-ID.json`, served beside the interface,
   and the `name` that the plan gives itself, or its `id` for a file the
   engine cannot read. An engine older than the choice of plan sends no
   `band_plans`: it uses Europe's, `bandplan-europe.json`. `listings`
   lists the receivers that the engine lists when an interface asks:
   `rtl_sdr`, the RTL-SDR receivers plugged in (the RTL-SDR receivers,
   below), with sources that open them. An engine older than the list
   sends no `listings`: it lists none. `radios` lists the engine's radios,
   as the radios message does (below); an engine older than several
   radios sends none: it has one. `plugins` lists the plugins that every
   radio offers (docs/design/plugins.md), ADS-B and APRS so far, each as:

   ```json
   {"id": "adsb", "name": "ADS-B", "family": "open", "input": "receiver", "inputs": ["receiver"], "modes": [],
    "reserves": true, "views": ["map", "table"], "entity_names": ["aircraft", "aircraft"], "track_s": 120.0,
    "journal": "AVR", "settings": [{"key": "correct", "name": "Correct one bit", "type": "bool", "default": true,
                  "options": [], "range": null, "integer": false, "planned": false, "group": "",
                  "hint": ""},
                 {"key": "rate", "name": "Sample rate when reserved", "type": "choice", "default": "2.4",
                  "options": [{"value": "2.4", "name": "2.4 MS/s"},
                              {"value": "3.2", "name": "3.2 MS/s, or 2.4 MS/s where refused"}],
                  "range": null, "integer": false, "planned": false, "group": "", "hint": ""}],
    "suggested": {}, "outputs": [{"name": "beast", "label": "Beast", "port": 30005, "kind": "tcp"},
                                 {"name": "avr", "label": "AVR", "port": 30002, "kind": "tcp"},
                                 {"name": "sbs", "label": "SBS", "port": 30003, "kind": "tcp"}],
    "transmit": [], "transmit_part": null, "images": 0, "groups": [], "names": false, "notes": [], "map_once_placed": false,
    "journal_name": "Journal", "keys": false}
   ```

   `id` names it in the plugins state, the results and the `plugin`
   message; `name` is what an interface shows. `family` is `open`, or
   `private` for a plugin that decodes private correspondence. `input` is
   what it decodes: `audio`, the VFO's audio; `channel`, a channel of the
   span, which the plugin's settings place; `channels`, several channels
   of the span at once, at the band plan's known frequencies that name
   the plugin (FT8, FT4 and WSPR's dial frequencies), those within the span
   decoded; `vfo`, the VFO's channel, a
   channel of the span at the VFO's frequency wherever it moves, whatever
   its mode (the pagers' Listen's "The VFO"); `receiver`, the receiver's
   samples; `none`, nothing of the radio, the plugin computing from what
   Radiolack keeps, once a second (the satellites' plugin, which predicts
   from the satellites listed, their orbital elements, the antenna's
   position and the clock). `inputs` lists every input that it may take: one, its
   `input`, unless one of its settings, a `choice` whose options' values
   are inputs, chooses among them (APRS's Listen: its channel or the
   VFO's audio; the pagers' Listen: the VFO's channel or its channel);
   the plugins state's `input` then says which it takes.
   `modes` lists the VFO's modes whose audio it decodes, for an `audio`
   input, APRS's `["NFM"]`, or none for any mode.
   `reserves` is true for a `receiver`, `channel` or `channels` plugin that may reserve
   its receiver, tuning it where it decodes, the ISM sensors' centred on
   their channel, which they then take from it (the `plugin` message's
   `reserve`, below). `views` lists the shared views that show its results:
   `table`, its entities, `journal`, its messages, `images`, its images
   (protocol 9), and `map`, its
   entities with a `latitude` and a `longitude` on the offline map, with
   their `track_deg`, `heading_deg` or `course_deg`, their `altitude_ft`
   or `altitude_m`, the `shape` and the `colour` that draw them and
   `outlined`, true for one drawn hollow, such as an APRS object or a
   virtual aid to navigation, which the table leaves out (the
   interface's `shapes.js`; an unknown shape draws an arrow, an unknown
   or missing colour the default one, AIS's types of vessel naming the
   others), and `geometry`, the lines and areas drawn under the entity's
   mark in its colour, such as an AIS area notice's circle or a route,
   which the table leaves out too: a list of 10 shapes at most, each
   `{"kind": "line" | "area", "points": [[latitude, longitude], ...]}`,
   a line of 2 to 64 points, an area of 3 to 64 that closes back to its
   first, each latitude within ±90° and longitude within ±180°, finite
   numbers; the plugins' core stops a plugin that gives any other
   (plugins.md, An entity's geometry). The interface draws a step
   between two points as the shorter way round, across the antimeridian
   where it is shorter, and an entity is still selected by its mark. One
   whose `position_within_km` says how far from its mark it may be, a
   Meshtastic node that rounds its position (LoRa's), has its `geometry`,
   the cell that holds it, drawn while it is selected alone. An
   interface leaves out a view it does not know. `entity_names` says what
   its entities are called, one and several, ADS-B's `aircraft`, APRS's
   `station` and `stations`, and `track_s` how many seconds of their
   positions the map's tracks keep, two minutes unless the plugin sets
   another, APRS's an hour. `journal` names the standard format of the
   lines of the journal that it may save, APRS's `TNC2`, ADS-B's `AVR`,
   the ISM sensors' `JSON` (JSON lines, each a frame's object alone, its
   time inside, in a `.jsonl` file: a new value, which an older
   interface shows as it shows any format's name), AIS's `NMEA`
   (`!AIVDM` sentences, each led by its tag block of time, in a `.nmea`
   file, likewise), or is null for
   one that saves none; the lines go to the file alone, never to an
   interface (the `plugin` message's `journal`,
   below). `settings`
   describes each setting: its `key` in the plugins state and the
   `plugin` message, its `name`, its `type`, `bool`, `choice`,
   `number` or `text`, its `default`, a choice's `options`, each a `value` and a
   `name`, a number's `range`, its lowest, its highest and its step, 0 for
   none, and whether it is an `integer`. A `planned` number takes its
   value from the band plan in use, the lowest frequency whose `decoder`
   names the plugin, until the user gives it one, and follows the plan
   when it changes; its `default`, 0 for APRS's Frequency, gives it back
   to the plan, and is its value where the plan has none. A setting's
   `group`, "" for none, is the heading that it shows under, with the
   settings beside it that share it: the ISM sensors' protocols, a box
   each, under "Weather protocols"; none from an engine older than the
   field. A `text`, 61,440 bytes at most once written in JSON, so that
   the `plugin` command that carries it fits within a client's message,
   is checked by its plugin,
   which refuses it whole, saying why, or keeps it written its own way:
   the ISM sensors' `described`, "Described protocols", a JSON list of
   the protocols that the user describes
   ([plugins.md, The described decoder](plugins.md#the-described-decoder)),
   whose `default` is `"[]"`, under "Described protocols", and the
   pagers' `only`, "Only these addresses", the addresses and ranges that
   they keep, `"1000003, 1000010-1000020"`, `""` for every address,
   under "Private correspondence". A new type,
   compatible: an interface older than it leaves the setting out, as any
   setting of a type it does not know, and keeps its value in the
   plugins state, a string. A number's or a text's `hint`, `""` for
   none, is what its field shows while empty, 40 characters at most:
   the pagers' "Every address"; never a `planned` number's, which shows
   the band plan's frequency, nor a box's or a choice's. `suggested`
   gives the settings that a press on the plugin's suggestion sets, by the
   band plan's `type` of the entry that it suggests the plugin on, `""`
   for any other type: APRS's `{"": {"listen": "channel", "width":
   "12.5"}, "satellite": {"listen": "channel", "width": "20"}}`, its
   `planned` setting taking the entry's frequency besides; none for a
   plugin whose suggestion opens a card, ADS-B's, nor from an engine older
   than the field (docs/design/plugins.md, The suggestion). `outputs`
   lists its local outputs (docs/design/plugins.md, Local outputs), each
   its `name`, that of its format, which the plugins state and the
   `plugin` message name it by, its `label` and its default `port`:
   ADS-B's Beast, AVR and SBS, APRS's KISS, the ISM sensors' JSON (on
   8434, a value of its own that an older interface lists as any), AIS's NMEA (on 10110) and JSON (on
   8435) likewise, the pagers' multimon-ng (`multimonng`, on 8437) and
   JSON (on 8436) likewise, FT8, FT4 and WSPR's JSON (on 8438) and WSJT-X
   (`wsjtx`, on 2237), LoRa's KISS (on 8002) and JSON (on 8439), NAVTEX's JSON (on 8440), ACARS's JSON (on 8441), none from an engine older
   than the field. Each also gives its `kind`: `tcp`, for one that
   listens on its port, or `udp`, for one that sends datagrams to its
   port of 127.0.0.1, where a program listens, FT8, FT4 and WSPR's WSJT-X,
   whose plugins state's `listening` is then the port that it sends
   to and its `clients` 0; an engine older than the field gives none,
   which counts as `tcp`, and an older interface, which ignores it,
   shows a UDP output as one that listens. `transmit` lists its transmit functions
   (docs/design/outputs-and-transmit.md, The interface), each its `id`,
   its `name`, its `line`, what it does, and its `settings`, each a
   `label` and its `value` as text, the defaults: APRS's `{"id": "beacon",
   "name": "Position beacon", "line": "Your position every 30 min",
   "settings": [{"label": "Interval", "value": "30 min"}, {"label":
   "Symbol", "value": "House"}, {"label": "Comment", "value": ""},
   {"label": "Path", "value": "WIDE1-1"}]}`, its acknowledgements,
   messages, with their Path, digipeating and frames from KISS; none for
   ADS-B, nor from an engine older than the field, nor settings from one
   older than them. `transmit_part` is what the functions of a plugin that
   transmits a part of what it hears alone share, LoRa's: its `note`, "LoRa
   APRS alone.", before the interface's own, its `why`, a line that Why?'s
   card adds, and its `settings`, every function's; null for the others,
   and from an engine older than the field. An interface shows them greyed in the plugin's
   settings, off, each function's settings under it, and sends nothing
   for them. `images` is how many images it keeps, SSTV's 50 (protocol
   9), or 0 for a plugin that gives none, and from an engine older than
   the field: its results then carry its images, what it shows comes in
   the `plugin_live` message, and the `plugin` message's `image` and
   `save` take them. `groups` names the sections of its table, in their
   order, each the `value` of its entities' `family` field and its
   `name`, the heading: the ISM sensors' `[{"value": "weather", "name":
   "Weather"}, {"value": "tyres", "name": "Tyres"}, ...]`, and AIS's by
   the kind of station; an interface
   shows a table per group that has an entity, without the `family`
   column, then the entities of no group under "Other"; none, a table in
   one piece, for the other plugins and from an engine older than the
   field. `names` is true for a plugin whose entities the user may name,
   the ISM sensors' and AIS's, each by its `name_key` field, a text that the plugin
   chooses so that a name follows its entity, which the table and an
   entity's details leave out (the entity names message, below); false
   for the others and from an engine older than the field. `notes` are
   lines that an interface shows under a heading of the plugin's
   settings, each the `group` and its `text`: the ISM sensors' `[{"group":
   "Tyres protocols", "text": "They identify vehicles and homes: personal
   data in many countries."}]`; none for the others and from an engine
   older than the field. `map_once_placed` is true for a plugin whose
   `views` hold `map` but whose map shows only while one of its entities
   has a `latitude` and a `longitude`: the ISM sensors', whose described
   protocols alone may give a position, each such sensor drawn with the
   `shape` `point`. False for the others; from an engine older than the
   field, whose ISM sensors had no map, false too. An interface older
   than the field shows the ISM sensors' map from the start, empty until
   a sensor is placed: compatible. `journal_name` is what the
   interface calls the plugin's journal, `Journal`, the pagers'
   `Messages`; `Journal` from an engine older than the field. A plugin
   whose `views` begin with `journal`, the pagers' `["journal",
   "table"]`, shows its journal and its table one at a time, its
   journal first, a switch between them: Messages | Addresses. With a
   `map` too, ACARS's `["journal", "table", "map"]`, whose
   `map_once_placed` is true, that switch goes under the map, or before
   it on a phone; an interface older than that shows ACARS's map above its
   table, its journal second: compatible. An
   interface older than the field shows both, one under the other, and
   calls the journal Journal: compatible. `keys` is true for a plugin
   that reads with the keys that the user types, LoRa's, whose settings
   list them by name (the LoRa keys message, below); false for the
   others and from an engine older than the field.
   An engine older than the plugins sends no `plugins`: it offers none.

   `transmit` is transmission's gate, `radiolack.transmit.ENABLED`, false:
   Radiolack does not transmit, and no message changes it. An engine
   older than the field does not send it: it does not transmit either.

   `voice` gives the VFO's voice's settings at their defaults
   (docs/design/outputs-and-transmit.md, Part 3, The voice's settings),
   which an interface shows greyed while `transmit` is false:
   `settings`, the Voice card's, `{"shift": "automatic", "shift_hz": 0,
   "tone_hz": null, "push": "hold", "longest_s": 180.0, "through": null,
   "compression": "Light", "bass_db": 0.0, "treble_db": 0.0,
   "deviation_hz": 2500.0}`; `identification`, Settings' Transmit
   part's, `{"reminder": true, "interval_min": 10, "form": "blink",
   "automatic": "off", "when": "end", "cw_speed_wpm": 20,
   "cw_pitch_hz": 800.0, "cw_level_db": -6.0, "log": true,
   "log_format": "text"}`; and `choices`, what each may be: `modes`, the
   VFO's modes that transmit (`NFM`, `USB`, `LSB`, `AM`), `shifts`
   (`automatic`, `none`, `typed`), `tones_hz`, the 50 CTCSS tones,
   `push_modes` (`hold`, `toggle`), `longest_range_s`, `[lowest,
   highest, step]`, `compressions` (`Off`, `Light`, `Strong`),
   `tone_range_db`, Bass's and Treble's `[lowest, highest]`,
   `deviations_hz`, `burst_s`, the 1750 Hz burst's longest,
   `intervals_min`, `forms` (`blink`, `status`, `both`), `automatic`
   (`off`, `cw`, `voice`), `when` (`end`, `interval`, `both`),
   `cw_speed_range_wpm`, `cw_pitch_range_hz`, `cw_level_range_db`,
   `log_formats` (`text`, `csv`) and `voice_id_max_s`. An engine older
   than the field does not send it: it has no voice.

2. Then the source state, a JSON text message, sent again whenever it
   changes, whichever interface changed it. It also carries `dc_removal`, a
   setting of the engine's own that applies to any source:

   ```json
   {"type": "source", "kind": "rtl_tcp", "status": "streaming", "detail": "",
    "address": "127.0.0.1:1234", "tuner": "Rafael Micro R820T", "driver": null,
    "centre_hz": 145000000.0, "centre_in_use_hz": 144997500.0, "sample_rate_hz": 2400000.0,
    "sample_rates_hz": [240000.0, 300000.0, 1024000.0, 1536000.0, 2048000.0, 2400000.0, 2880000.0],
    "gain_db": null, "ppm": 0,
    "gains_db": [0.0, 0.9, 1.4, 2.7, 49.6], "range_hz": [24000000.0, 1766000000.0],
    "hf_input": "none", "hf_inputs": ["none", "q", "i", "tuner"], "direct": false,
    "rtl_agc": false, "bias_tee": false, "converter": "none", "converter_lo_hz": 125000000.0,
    "driver_pll": "unknown", "tuner_grid": true, "dc_removal": true,
    "settable": ["address", "hf_input", "converter_lo_hz", "converter", "sample_rate_hz", "centre_hz",
                 "gain_db", "ppm", "driver_pll", "tuner_grid", "rtl_agc", "bias_tee", "dc_removal"],
    "kinds": ["synthetic", "rtl_sdr", "rtl_tcp", "soapy"]}
   ```

   (`gains_db` shortened here.)

   | Field | Meaning |
   | --- | --- |
   | `kind` | The source: `synthetic` for the simulated 2 m band, `rtl_sdr` for an RTL-SDR receiver on the engine's computer, through an rtl_tcp that the engine runs, `rtl_tcp` for an RTL-SDR receiver behind an rtl_tcp server that the user runs, `soapy` for a receiver that SoapySDR reads on the engine's computer, such as an SDRplay, a HackRF or an RTL-SDR. The engine switches to `soapy` only once a device was chosen, in the Receiver menu (the `devices` message) or by `--soapy`; before that it refuses the switch, saying so. |
   | `status` | `streaming` while samples arrive. Otherwise `connecting`, `waiting` (to try again; see `detail`) or `idle` (no interface listened and no scan ran, so the source hung up). |
   | `detail` | Why the source waits, such as `connection refused`, `connection lost`, `no samples`, `not an rtl_tcp server`, `no receiver found` or `the receiver is in use by another program`, and for a `soapy` source the SoapySDR module or device's reason, such as `the SoapySDR Python module is not installed (on Debian and Ubuntu: python3-soapysdr)`, `no sdrplay device found with the arguments given` or `no samples: the device stopped answering`; empty otherwise. |
   | `address` | `host:port` of the rtl_tcp server of an `rtl_tcp` source (an IPv6 host in brackets), which an interface may change; null for the other sources. |
   | `tuner` | Name of the receiver's tuner once known, or null; for a `soapy` source, the device's hardware key, such as `RSPdx-R2`. |
   | `driver` | The SoapySDR driver of a `soapy` source, such as `sdrplay`, known from the start; null for the other sources. |
   | `centre_hz`, `sample_rate_hz` | The settings asked of the receiver, the centre frequency on the air, through the converter if there is one. Each frame carries the sample rate it was taken with and the centre in use (`centre_in_use_hz`): after a change, frames follow a moment later. |
   | `centre_in_use_hz` | Where the receiver sits on the air for `centre_hz`, which labels the samples: the frames' centre, the carrier's measure, the I/Q recordings' captures. An RTL-SDR whose tuner is an R820T or R828D, on that tuner, is placed on its grid: the frequency asked of it moves, by 56.25 kHz at most (up to 112.5 kHz at the very edges of its range), to one whose oscillator, the frequency plus the IF of the sample rate, is a multiple of 112.5 kHz, where the driver's error is the same at every one. It is then labelled where `driver_pll` puts the tuner, and the correction moves it too. Within half a hertz of `centre_hz` for every other source and setting: direct sampling, another tuner, an RTL-SDR Blog V4 below 28.8 MHz, an oscillator below 27.66 MHz. A float, as the frames' centre: the two are equal. |
   | `sample_rates_hz` | The sample rates the Receiver menu offers, lowest first, `sample_rate_hz` among them for a `soapy` source: an RTL-SDR's usual ones, or those a SoapySDR device lists, or the common ones within the ranges it gives, up to 8 MS/s, which the engine holds; empty for a source whose rate does not change. An RTL-SDR source takes other rates within librtlsdr's ranges; a `soapy` source only those its device offers. |
   | `gain_db` | Manual tuner gain in dB, or null for automatic gain (and for a source without a gain setting). A `soapy` source has one for a device with a gain stage or more, and lists `gain_db` among `settable` then: the one stage's gain, or with several the overall gain, which SoapySDR's module spreads across the stages, read back from the device after each change, its stages' too. On a device with a held stage (`gain_stages`), the overall gain never moves it: the engine spreads what is left over the other stages itself. On a device whose stages are gain reductions, an SDRplay's, it is the mirror of SoapySDR's overall gain within its range, so that more is more gain there too, and the engine spreads it itself, IFGR first, then RFGR, each stage within its range. |
   | `automatic_gain` | A `soapy` source alone: whether the device has automatic gain, which a null `gain_db` asks for; null until the device first opens. Other sources leave it out, an interface reading its absence as automatic gain offered. The Receiver menu greys its Tuner AGC box for a device without it, unless automatic gain is on. |
   | `ppm` | Frequency correction of the receiver's clock, in parts per million to the hundredth, such as 37.42; null for a source without one. An RTL-SDR takes its nearest whole number itself, and the engine the rest, by scaling the frequency it asks for: `centre_hz` stays the frequency asked. An R820T or R828D takes none, since a corrected crystal would move its grid: the engine takes the whole of it, by the frequency it asks for, the samples' label and the VFO's distance from the centre, scaled by as much, as the receiver samples that much faster. A `soapy` source corrects the same way: a device that declares a correction of its own takes the nearest whole number, any other none, and the engine the rest. An interface older than the hundredths takes whole numbers only, and drops a source state that holds another until it is reloaded. |
   | `gains_db` | Manual gains the tuner offers, lowest first; empty when it offers automatic gain only. For a `soapy` device with several stages, the overall gains it offers, in steps of 1 dB unless it declares others, with each held stage at its gain: they move when a held stage does. |
   | `range_hz` | Lowest and highest centre frequency the source takes, with its shortwave input, converter and sample rate. With direct sampling and a tuner whose range starts above 28.8 MHz (E4000, FC2580), the centre frequencies between the two are refused. Through a converter, it is the receiver's range converted to frequencies on the air, from half the sample rate at the lowest, so that the span never goes below 0 Hz, to 100 GHz less half the sample rate at the highest. |
   | `hf_input` | What an RTL-SDR uses for shortwave: `none`; `q` or `i`, direct sampling on that input of the RTL2832, by itself below the tuner's range; `tuner`, a tuner that covers shortwave, as an RTL-SDR Blog V4's does. Null for a source without it. |
   | `hf_inputs` | The values of `hf_input` the receiver offers: all four for an R820T or R828D tuner and while the tuner is unknown, the first three for another; empty for a source without them. |
   | `direct` | Whether the receiver samples directly, without its tuner: its gain does not apply meanwhile, and signals mirror each other about 14.4 MHz. |
   | `rtl_agc` | Whether the RTL2832's own AGC runs while the receiver samples directly; null for a source without it. |
   | `bias_tee` | Whether the antenna power is on: 4.5 V on the antenna socket of an RTL-SDR Blog V3 or V4, or for a `soapy` device the setting that powers its antenna socket, found by its key or name (`bias`, `antenna power` or `ant power` in it, whatever the case and punctuation, such as `biastee`, `bias_tx` or `biasT_ctrl`), which the device's settings never show. Off at each start, and for a `soapy` device at each opening, whatever the device or a saved file says, unless Radiolack was started with `--bias-tee` or an interface turned it on since; never saved, and turned off before the engine releases the receiver, however its session ends. A device with several such settings has them all off, and `bias_tee` drives the first: its receive channel's before the device's own, one not named for transmission before one that is, then in the order declared. Null for a source without it, and for a `soapy` device until it opens. |
| `gain_stages` | A `soapy` device's gain stages, when it has several, each as `{"name": "LNA", "gains_db": [0.0, 8.0, ...]}`, under the device's names, with the gains each offers, lowest first; empty otherwise. A held stage, the HackRF's `AMP`, starts at its lowest at each opening without saved gains, whatever the device's default, and only its own change moves it. SDRplay's `IFGR` and `RFGR` are gain reductions, shown under those names: more is less gain. |
| `stage_gains_db` | Each stage's gain as the device holds it, by name: `{"LNA": 16.0, "AMP": 0.0, "VGA": 16.0}`; empty without several stages. Saved with the device. |
| `antenna` | The antenna socket in use, by the device's name for it, for a `soapy` device that has several; the device's own until changed, then saved with the device. Null otherwise. |
| `antennas` | The sockets, as the device names them, when it has several (16 at most); empty otherwise. |
| `device_settings` | The values the device holds of its own settings (`device_setting_info`), by key: true or false for a box, the option's value for a choice, a number. Saved with the device; the device's own until changed. Empty for a source without them. |
| `device_setting_info` | A `soapy` device's settings as it describes them, its own and its receive channel's, 32 at most, each as `{"key": "rfnotch_ctrl", "name": "RF Notch Filter", "description": "...", "type": "bool", "options": [], "range": null, "integer": false}`: `type` `bool`, a box; `choice`, one of `options`, each `{"value": "1", "name": "I-ADC"}`; `number`, within `range`, `[lowest, highest, step]`, a whole number when `integer`. Names and descriptions are the device's texts, printable, cut at 64 and 300 characters, which an interface shows as text, never as markup. Left out: a free text, which the device's module would parse; a number without a range; a choice whose options are not short printable names; a setting named for transmission (a word starting with `tx` or `transmit`); antenna power (`bias_tee`). An RTL-SDR's direct sampling, `direct_samp`, is one of them, a choice: for shortwave with every behaviour, its `rtl_tcp` and `rtl_sdr` entries' shortwave input. |
| `device_refusal` | What the device refused at the last change of its gains, socket, settings or antenna power, such as `the device refused HDR Mode: ...`; the state then holds what the device kept. Null otherwise, and again at the next change. |
   | `converter` | What stands in front of the receiver: `none`; `up`, an upconverter, the receiver tuning the frequency plus the oscillator's; `down`, a downconverter such as a satellite LNB, the frequency minus the oscillator's; `down_inverted`, a downconverter whose oscillator lies above the band, the oscillator's frequency minus the frequency, which mirrors the spectrum: the engine swaps I and Q as the samples arrive, before the spectrum, the audio and an I/Q recording. Every frequency the engine gives and takes is the one on the air. Null for a source without it. |
   | `converter_lo_hz` | The converter's oscillator, in whole Hz, kept without a converter too; null for a source without it. |
   | `driver_pll` | How the driver behind rtl_tcp computes an R820T's or R828D's PLL, which the user chooses for each receiver and the engine saves with it: `unknown`, the default, labels the samples as if the tuner were exact; `truncating`, rtl-sdr up to 2.0.1 and the RTL-SDR Blog fork, which sit one constant low per divider of the tuner on its grid and otherwise err by another amount at each centre frequency; `rounding`, rtl-sdr 2.0.2 and later, exact on the grid. Known, the label is where the ported computation puts the tuner. It changes the label alone, never what is asked of the receiver. Settable on every RTL-SDR source, used for an R820T or R828D only; null for a source without it. |
   | `tuner_grid` | Whether an R820T or R828D is placed on its grid: true at each start, never saved, and changed only by tools that measure the tuner (`tools/measure_pll.py`), which need centres off it; the interface neither shows nor changes it. Off, the frequency asked is the centre asked, and a known `driver_pll` labels it with that centre's own error. Null for a source without it. |
   | `dc_removal` | Whether the engine takes each block's mean off the samples before the FFT, so that a constant offset, such as an RTL-SDR's, does not show as a spike at the centre frequency; a signal exactly on the centre frequency goes with it. True when Radiolack starts. |
   | `settable` | Settings an interface may change; only `dc_removal` for the synthetic source. Never `address` for a remote client. |
   | `kinds` | Kinds of source the engine may switch to, `kind` among them; empty when it reads one source only. |

3. Then the demodulation settings, a JSON text message, sent again whenever
   they change, whichever interface changed them. They are the same for
   every interface, apart from `acknowledged`:

   ```json
   {"type": "demod", "frequency_hz": 145600000.0, "mode": "NFM", "bandwidth_hz": 10000.0,
    "squelch_db": -80.0, "squelch_auto": true, "notch": false, "blanker": false, "sam_locked": null,
    "notch_lines": null, "blanker_impulses": null, "drm": null,
    "modes": ["NFM", "AM", "SAM", "USB", "LSB", "CW", "WFM", "DRM"],
    "audio_modes": ["NFM", "AM", "SAM", "USB", "LSB", "CW", "WFM", "DRM"], "acknowledged": 0}
   ```

   | Field | Meaning |
   | --- | --- |
   | `frequency_hz` | The VFO, a whole number of Hz. It starts a quarter of the span above the centre frequency. When the span changes, a VFO left outside it moves to its nearest edge once that span's samples come; a VFO that an interface sets outside the span asked at that moment reads nothing and stays silent, and stays there when that span's samples come, as after an automatic calibration that its change ended. |
   | `mode` | One of `modes`. |
   | `bandwidth_hz` | Width of the channel filter: centred on the VFO for NFM, AM, SAM, CW, WFM and DRM, above it for USB, below it for LSB. SAM takes AM's widths; DRM takes 10 kHz alone, which its filter does not follow: that filter passes the channel that its decoder reads, `drm`'s `passband_hz`, its cutoff 600 Hz beyond each edge. |
   | `squelch_db` | The squelch threshold set by hand, in dBFS of channel power. |
   | `squelch_auto` | Whether the threshold follows the noise instead: 8 dB above the noise power in the channel, which the engine estimates from the median of the spectrum's bins within 100 kHz of the VFO. In WFM, whose channel fills those bins, it takes the median of the bins from the channel's edge to 100 kHz beyond it, on the quieter side, as a neighbouring station may fill the other. |
   | `notch` | Whether the automatic notch is on: off by default, saved with the receiver's settings, kept across modes, and acting in AM, SAM, USB and LSB only, not in CW, whose signal is a steady tone, nor in NFM and WFM. While it acts it removes from the audio the lines that stand 15 dB or more over their surroundings, are at most 30 Hz wide, are found at every analysis, ten times a second, for half a second, and lie between 100 Hz and 5 kHz, four at most, those that stand highest first; each one leaves a second after it was last found. A bookmark does not carry it. |
   | `blanker` | Whether the noise blanker is on: off by default, saved with the receiver's settings, kept across modes, and acting in every mode, on the samples that make the VFO's channel alone, before its filters. In each block of samples it zeroes the impulses, samples whose magnitude exceeds six times the block's median, estimated on every 16th sample, with two samples on each side, an impulse at a block's end reaching two samples into the next. Samples over that limit whose zeroed spans touch make one impulse; one that spans more than 16 samples is a signal, left as it is, and a block where impulses would zero more than 2% of its samples is left whole. The channel level, the squelch, SAM's search, the notch's analysis, the audio and its recordings take the blanked channel; the spectrum frames, the fine frames, the signals found, the scans' search, the carrier's measure, the driver's check and the I/Q recordings take the samples as received. A bookmark does not carry it. |
   | `sam_locked` | In SAM, synchronous AM, whether it holds a carrier: true while a line within 1 kHz of the VFO, once held followed within 40 Hz of it, stands 10 dB or more over the noise within 80 Hz, sought ten times a second and judged on the mean of the latest five searches, a lock held staying until that mean has been under 7 dB for 1.5 s; false otherwise, when the audio is AM's envelope. Null in the other modes. The state is sent again whenever it changes, to every interface; it is the engine's, never saved, and found whether or not an interface asked for audio. |
   | `notch_lines` | While the notch acts, the lines it removes now, 0 to 4; null when it is off, in the modes where it does not act, and from an engine older than the notch. The engine finds them in the audio it makes: 0 while no interface asks for audio and nothing is recorded. The state is sent again whenever it changes, to every interface; it is the engine's, never saved. |
   | `blanker_impulses` | While the blanker is on, the impulses it zeroed in the latest second of samples, counted over the whole blocks that make it up and scaled to a second, 0 before the first second; null when it is off, and from an engine older than the blanker. It changes at most once a second, whether or not an interface asked for audio, and the state is sent again whenever it changes, to every interface; it is the engine's, never saved. |
   | `drm` | In DRM, Digital Radio Mondiale, its decoder's state, below; null in the other modes, until DRM's first block, and from an engine older than DRM. The decoder takes the VFO's channel at 48 kHz whether or not an interface asked for audio, in a thread of its own, starts again when the VFO moves, and stops when the mode leaves DRM. Its audio ignores the squelch, and the S-meter's squelch shows open while it plays. The state is sent again whenever it changes, at most once a multiplex frame, 0.4 s, to every interface; it is the engine's, never saved. |
   | `modes` | The modes the engine takes. |
   | `audio_modes` | The modes it demodulates to audio; the others are measured, level and squelch, but silent. All eight for now. |

   DRM's state, the demodulation state's `drm`:

   | Field | Meaning |
   | --- | --- |
   | `state` | `unavailable`: radiolack-drm's library is missing or refused, `why` saying why; `searching`: no DRM signal found yet; `no signal`: the signal was lost or none stands over the noise; `am`: an AM broadcast at the VFO, not DRM; `unsupported`: a DRM signal that the decoder does not take yet, `why` naming it, such as an MSC mode that the standard reserves; `synchronised`: the decoder follows its frames. |
   | `why` | Why nothing plays, or null: the library's absence, a signal not supported, or, while synchronised, an audio service that cannot play, such as AAC without libfaad2 or xHE-AAC without FFmpeg 7.1. |
   | `snr_db` | While synchronised, the signal to noise ratio of its cells, whole dB; null otherwise. |
   | `frames_lost` | The multiplex frames lost since the decoder started, 0.4 s each, their audio faded out and in again. |
   | `incomplete` | Whether part of the channel does not reach the decoder, such as cells beyond the receiver's span. |
   | `label` | While synchronised, the label of the audio service that plays, from the SDC, else null. Never saved, nor in a problem report. |
   | `text` | While synchronised, the station's text message, the latest whole one, else null. Never saved, nor in a problem report. |
   | `coding` | While synchronised, its audio's coding once the SDC names it, `AAC` or `xHE-AAC`; null otherwise. |
   | `sbr` | While synchronised, with AAC, whether it carries SBR; null otherwise. |
   | `audio_mode` | While synchronised, `mono`, `parametric stereo` or `stereo`, which the engine plays in mono; null otherwise. |
   | `playing` | Whether its audio plays: once 1.6 s of it are held, as a superframe's three multiplex frames come together every 1.2 s, the engine handing it out at the channel's pace. |
   | `passband_hz` | The channel that the decoder reads, `[low, high]` in Hz from the VFO, which the VFO's filter passes: `[-5000, 5000]` while it searches, or until the VFO moves again, then the spectrum occupancy that the signal's FAC announces: `[0, 4500]` or `[0, 5000]` above the VFO, `[-4500, 4500]` or `[-5000, 5000]` around it, `[-4500, 13500]` or `[-5000, 15000]`. Absent from an engine older than 2026-12-10's occupancies, whose filter is 10 kHz around the VFO. |
   | `services` | While synchronised, the station's audio services as its SDC lists them, each `{"id": short id, 0 to 3, "label": its label or null}`, in the order of their ids; `[]` otherwise. Never saved, nor in a problem report. Absent from an engine older than 2026-12-10's services. |
   | `service` | While synchronised, the `id` of the one that plays: the first unless an interface chose another (the `demod` message's `drm_service`); null otherwise. |
   | `applications` | While synchronised, the data applications that the SDC announces (its type 5), each `{"service": short id, "name": its name, "label": that service's label or null}`: `Journaline`, `Slideshow`, `Broadcast website`, `TPEG`, `Service and programme information`, `Filecasting`, `Traffic messages (TMC)` or `Data application`, in the SDC's order; `[]` otherwise. Absent from an engine older than 2026-12-11's Journaline. |
   | `journaline` | While synchronised, each Journaline service whose pages have come, `{"service": short id, "label": its label or null, "entry": the object it opens on, "objects": the pages kept, "revision": a count of their changes}`, in the order of their ids; `[]` otherwise. The engine keeps a service's pages, 2,048 at most, until a page's timeout, the station's signalling changes or the decoder starts again; a `drm` message asks for one. Never saved, nor in a problem report. Absent from an engine older than 2026-12-11's Journaline. |
   | `slideshow` | While synchronised, each slideshow that shows an image, or whose latest image was of a format not shown, `{"service": short id, "label": its label or null, "id": a count of the images it showed, the latest's, from 1, or null before one shows, "kind": "jpeg" or "png", as the image's first bytes tell, or null, "refused": whether its latest image was of another format, such as GIF or SVG}`, in the order of their ids; `[]` otherwise. The engine keeps a service's latest image, as TS 101 499's simple profile does, shown at its TriggerTime and dropped at its ExpireTime, when the station's signalling changes or the decoder starts again; an object whose segments stop coming for 10 minutes is let go; a `drm` message asks for the image. Never saved, nor in a problem report, nor the station's names for its images anywhere. Absent from an engine older than 2026-12-11's slideshow. |
   | `acknowledged` | The `id` of this interface's last `demod` message that the engine handled, 0 before any (see "From the interface"). |

4. Then the bookmarks, a JSON text message, sent again whenever they
   change, whichever interface changed them:

   ```json
   {"type": "bookmarks", "bookmarks": [
     {"id": 2, "frequency_hz": 145500000.0, "name": "FM calling", "mode": "NFM", "scan": true, "category": 1}],
    "categories": [{"id": 1, "name": "Local"}]}
   ```

   | Field | Meaning |
   | --- | --- |
   | `id` | Names the bookmark in `bookmark` messages while the engine runs; the engine numbers the bookmarks again at each start. |
   | `frequency_hz` | A whole number of Hz, from 1 Hz to 100 GHz. |
   | `name` | 1 to 60 characters on one line. |
   | `mode` | One of the demodulation settings' `modes`. |
   | `scan` | Whether the memory scan stops on it. |
   | `category` | The `id` of its category, or null: uncategorized. |

   They come in frequency order, then by name, ignoring case: at most 2000.
   `categories` lists the categories that the bookmarks are sorted into
   ([bookmark-categories.md](bookmark-categories.md)), by name, ignoring
   case, at most 100: each `id`, which names it in `bookmark` messages
   while the engine runs, numbered again at each start, and its `name`, 1
   to 40 characters on one line, which no other category has, ignoring
   case. A category holds bookmarks alone.

   Then the band plan in use, a JSON text message, sent again whenever it
   changes, whichever interface changed it:

   ```json
   {"type": "band_plan", "plan": "europe"}
   ```

   `plan` is the `id` of one of the hello's `band_plans`. The interface
   loads that plan's file, and the engine takes from it the channels that
   the signals found show on, the modes of the range scan, the stations of
   the automatic calibration and WFM's de-emphasis.

   Then the antenna's position, a JSON text message, sent again whenever
   it changes, to every interface, remote ones included, for their maps:

   ```json
   {"type": "antenna_position", "latitude": 48.85837, "longitude": 2.29448}
   ```

   `latitude`, from -90 to 90, and `longitude`, from -180 to 180, are in
   degrees, rounded to five decimals, both null when no position is set.
   The engine saves it with the other settings; it never goes into a
   problem report (plugins.md, Results).

   Then the maps' backgrounds, a JSON text message, sent again whenever
   one changes, to every interface, remote ones included (plugins.md,
   Where the online backgrounds stand, and map-settings.md, Where each
   setting is kept):

   ```json
   {"type": "map_tiles", "source": "custom", "key": "3f9a0c1d2e4b5a6f", "attribution": "Tiles from Example",
    "min_zoom": null, "max_zoom": null,
    "maps": {"adsb": {"source": "custom", "key": "3f9a0c1d2e4b5a6f", "attribution": "Tiles from Example",
                      "min_zoom": null, "max_zoom": null},
             "aprs": {"source": "none", "key": null, "attribution": null, "min_zoom": null, "max_zoom": null}},
    "custom_url": "https://tiles.example/{z}/{y}/{x}?key=...", "custom_attribution": "Tiles from Example",
    "file": "/home/user/Maps/region.mbtiles", "file_problem": null}
   ```

   `maps` gives each plugin's map's background, by the id of each plugin
   whose `views` hold `map`, with the five fields below; the message's
   own five are the first such plugin's, for an older interface, and
   Natural Earth's without one. `source` is `none`, Natural Earth's lines alone, offline, `osm`,
   OpenStreetMap's tiles, `satellite`, EOX's Sentinel-2 cloudless imagery
   of 2016 (map-settings.md, The satellite background), `custom`, a custom
   tile server's, or `file`, an MBTiles file's, offline. `key`, sixteen lower-case hexadecimal
   digits, names the tiles that the server then serves (`GET
   /tiles/<key>/<z>/<x>/<y>`, below), and changes with the server, or
   with the file's path, size and modification time; `attribution` is
   what the maps credit for them; both null offline, and for a file that
   cannot be read. `min_zoom` and `max_zoom`, from 0 to 19, are a file's
   zooms, or the satellite's, 0 and 14, null otherwise: the interface draws no tiles in a wider view
   than the first, and enlarges those of the second in a deeper one.
   `custom_url` and `custom_attribution` give the custom server kept, and
   `file` the tile file's path, for every map, even while no map shows
   them, null without one; `file_problem` says why the file that a map
   shows cannot be read, null otherwise. A remote device's message leaves
   out these four, as the address may hold a key and the path names this
   computer's folders. The engine saves the backgrounds with the other
   settings; a problem report says only whether each map is online.

5. Then the scanner state, a JSON text message, sent again whenever it
   changes, whichever interface or scan changed it. The engine saves its
   settings with the other settings, but never whether a scan runs:

   ```json
   {"type": "scanner", "detection": true, "threshold_db": 12.0, "ignored_hz": [144800000.0],
    "resume_s": 2.0, "listen_s": 10.0, "sweep_low_hz": 430000000.0, "sweep_high_hz": 440000000.0,
    "sweep_window_s": 0.5, "sweep_listen": false, "sweep_passes": null, "scan": "memory", "stopped": null,
    "stopped_scan": null,
    "memory": {"watched": [3, 7, 12], "windows": 1, "window": 0, "state": "listening", "bookmark_id": 7},
    "sweep": {"windows": null, "window": null, "passes": null, "passes_set": null},
    "signals": {"state": null, "frequency_hz": null}}
   ```

   | Field | Meaning |
   | --- | --- |
   | `detection` | Whether the engine looks for signals in its spectra. |
   | `threshold_db` | How far a signal's highest bin must rise above the local noise, from 6 to 50 dB. |
   | `ignored_hz` | Frequencies whose signals are not listed, lowest first, each a whole number of Hz: at most 200. A signal is left out when its centre lies within 1.5 kHz of one, or within a quarter of its width, or when it shows on one's channel (`channel_hz` below, the ignored frequency taken as a signal narrower than 4 kHz), or, when one lies in a range whose mode is WFM, within half the WFM filter's width of it, 90 kHz, over which a broadcast station spreads. |
   | `resume_s` | How long the memory scan and the listening sweep wait, once the squelch closed, before they watch again, from 0 to 8 s. |
   | `listen_s` | How long the listening sweep stays on a signal of a window at most, from 2 to 60 s. |
   | `sweep_low_hz`, `sweep_high_hz` | The range the sweep steps the receiver across, the lowest below the highest, each a whole number of Hz from 1 Hz to 100 GHz: 430 to 440 MHz until an interface changes it. |
   | `sweep_window_s` | How long the sweep reads each window, once the receiver's samples come from there, from 0.25 to 2 s. |
   | `sweep_listen` | Whether the sweep listens to each window's active signals once it read the window: false until an interface changes it. |
   | `sweep_passes` | How many passes the sweep makes before it stops by itself, from 1 to 99, or null for endless: null until an interface changes it. |
   | `scan` | The scan that runs: `memory`, `sweep`, or null; an engine older than the range scan's interface (below) also sends `signals` for its signals scan. |
   | `stopped` | Why the latest scan stopped by itself: `tuned` (an interface tuned the VFO elsewhere, or changed the centre frequency or the sample rate), `source` (an interface chose another kind of source), `bookmarks` (no ticked bookmark lies within the receiver's reach any more), `range` (the receiver refused a window of the memory scan or of the sweep's range), `detection` (an interface turned detection off while a listening sweep ran), `done` (the sweep made its `sweep_passes` passes), `pass` (a satellite's pass took the receiver, the schedule) or `start` (the scan given at start, by `--scan`, could not start: Radiolack's output says why); null while a scan runs, when an interface stopped it and before any. An older interface shows a reason it does not know as a plain stop. |
   | `stopped_scan` | The scan that `stopped` is about: `memory` or `sweep`, `sweep` too when `signals` could not start at start; null when `stopped` is. An older engine also sends `signals`. |
   | `memory.watched` | The ids of the ticked bookmarks that the memory scan watches, whether it runs or not, in frequency order: those in the part of the span that detection searches, or, with a receiver that tunes when others lie within its reach, those it can bring into that part of its span. While a scan runs, the span is the one it started from. |
   | `memory.windows` | How many windows of the receiver they take: 1 when they all lie in the span, 0 when there is none. |
   | `memory.window` | The window the receiver is asked for, from 0, in frequency order; null while the memory scan does not run. |
   | `memory.state` | The memory scan's state: `watching` the bookmarks, `checking` that the squelch opens on the one just tuned to, `listening` while it stays open, `waiting` for `resume_s` since it closed; null while the memory scan does not run. |
   | `memory.bookmark_id` | The bookmark tuned to; null while watching, and while the memory scan does not run. |
   | `sweep.windows` | How many windows the sweep's range takes at the sample rate; null while the sweep does not run, as are the next two. |
   | `sweep.window` | The window the receiver is asked for, from 0. |
   | `sweep.passes` | The passes done since the sweep started, or since its range last changed. |
   | `sweep.passes_set` | The passes it makes before it stops, as `sweep_passes` stood when it started or last changed; null while it is endless. |
   | `signals.state` | The listening sweep's state while it listens in a window: `watching` the active signals, `checking` that the squelch opens on the one just tuned to, `listening` while it stays open, `waiting` for `resume_s` since it closed; null while the sweep does not listen. |
   | `signals.frequency_hz` | The signal tuned to, at the frequency it shows on among the signals found (their `channel_hz`), a whole number of Hz; null while watching, and while the sweep does not listen. |

   The memory scan watches every ticked bookmark of the span at once, in
   every block of samples: the power in the passband of its mode's filter,
   once tuned (NFM 10 kHz, AM 8 kHz, USB and LSB 2.7 kHz, CW 500 Hz, WFM
   180 kHz; USB above the frequency, LSB below it, the others around it),
   against the local noise there, as detection finds it, or for WFM the
   local noise beyond the passband's edges, on the quieter side, as the
   automatic squelch reads it; the engine knows that noise 10 blocks after
   the scan starts or the span changes. A bookmark is active
   when its power would open the
   squelch, with its settings: 8 dB above that noise with the automatic
   squelch, `squelch_db` otherwise. While watching, the engine tunes the
   VFO to the active bookmark furthest above its noise, with that
   bookmark's mode and the mode's filter width, for every interface. It
   then checks that the squelch opens there within 0.25 s, or it watches
   again without that bookmark for 1 s; it listens while the squelch stays
   open, waits `resume_s` once it closes, listens again if it reopens
   meanwhile, and then watches again.

   With a receiver that tunes, one whose source state lists `centre_hz` in
   `settable`, the memory scan also visits the ticked bookmarks outside the
   span, when some lie within the receiver's reach (its `range_hz`). They
   take as few windows as the engine finds, each bookmark at most 0.4 times
   the sample rate from a window's centre frequency, and more than 3 kHz
   from it, as detection searches; the bookmarks of the span take windows
   like the others. The scan visits the windows in turn, in frequency
   order, the lowest after the highest, from the one nearest the receiver's
   centre frequency at its start: the engine asks the receiver for a
   window's centre frequency, which every interface then receives in the
   source state, and once the samples come from there and the noise is
   known, it watches that window's bookmarks for 1 s, and again for 1 s
   after each one it stopped on, before it asks for the next window. It
   also moves on when, 2 s after asking for a window, the samples still
   come from another centre frequency, and it watches only while they come
   from the window asked for. A scan with one window, as when every ticked
   bookmark within reach lies in the span, never tunes the receiver. The
   VFO stays inside each window, as it does whenever the span changes. The
   windows change with the ticked bookmarks and the receiver's range: a
   running scan then visits the new ones from the one nearest the receiver.

   The sweep steps a receiver that tunes, one whose source state lists
   `centre_hz` in `settable`, across its range, window after window: their
   centres lie a quarter of the sample rate apart at most, the first and
   the last a tenth of the rate inside the range, rounded to the Hz; a
   range narrower than that gets two windows, an eighth of the rate on each
   side of its middle. The engine asks the receiver for a window's centre
   frequency, which every interface then receives in the source state, and
   once the samples come from there, reads `sweep_window_s` of them as two
   searches of detection in a row, before it asks for the next window; after
   the last one, a new pass begins with the first. It also moves on when,
   2 s after asking for a window, the samples still come from another
   centre frequency. The VFO stays inside each window, as it does whenever
   the span changes. A range that lies within the part of the receiver's
   span that detection searches, its centre frequency plus or minus 0.4
   times the sample rate, when the sweep starts takes that one window, the
   span itself: the sweep then never tunes the receiver, and runs with any
   source. After `sweep_passes` passes, the sweep stops by itself (`done`).

   With `sweep_listen`, once the engine read a window, it takes the
   window's active signals of that moment as the window's queue, leaving
   out those it tuned to earlier in the pass, which another window that
   overlaps this one held, and listens to each in turn (below), the one
   that waited longest first across windows and
   passes; once `listen_s` has passed on a signal of the queue, it leaves
   it, whether another waits or not. Once every signal of the queue was
   tuned to, or is no longer active, and the scan left the last, it asks
   for the next window. A signal found after the window was read waits for
   the next pass. While it listens, `signals` gives its state and the
   signal tuned to. A listening sweep needs detection, and stops when
   detection turns off (`detection`).

   The listening sweep listens to the active signals of its queue in
   turn, with the VFO alone: those found within the last 1.5 s (the
   signals found, below) in the part of the span that detection searches,
   each at the frequency it shows on (`channel_hz`), those within 1.5 kHz
   of each other counting as one; the ignored frequencies are never
   listed, so never tuned to. While watching, the engine tunes the VFO,
   for every interface, to the active signal of the queue that waited
   longest: one it never tuned
   to first, the lowest of them, then the one it tuned to least recently,
   remembering the latest 200 it tuned to. The VFO takes the mode that the
   band plan gives that frequency, as the History's Bookmark button does (a
   known frequency's, else a channel set's, else its range's; SAM stays
   where it gives AM), and that mode's filter width when the mode changes;
   where the plan gives none, the mode stays. The engine then checks that
   the squelch opens there within 0.25 s, or it watches again without that
   signal for 1 s; it listens while the squelch stays open, waits
   `resume_s` once it closes, listens again if it reopens meanwhile, and
   then watches again. Once `listen_s` has passed since it tuned to a
   signal, it leaves it, listening or waiting, so that a signal on the air
   all the time does not keep the others from their turn. Ignoring a
   frequency moves the scan on at once when it is on a signal there.

   `scan` value `signals`, which an older interface sends, and `--scan
   signals`, start the sweep over the current window: one window at the
   receiver's centre frequency, listening, without end, whatever
   `sweep_low_hz`, `sweep_high_hz`, `sweep_listen` and `sweep_passes`
   say, which stay as they are; `scan` then shows `sweep`. A `scanner`
   message's `sweep_listen` or `sweep_passes` applies to it at once, and a
   new range makes it the sweep of the saved settings. `scan` value
   `sweep` while it runs starts the sweep of the saved settings instead,
   and `signals` while the sweep of the saved settings runs starts it
   instead.

   One scan runs at a time: starting one stops the other. A scan runs on
   without any interface, until an interface stops it, or it stops by
   itself (`stopped`). An interface's change of the centre frequency or
   the sample rate stops it at once, before the samples show the change.
   When an interface stops a scan, or it stops with `bookmarks` or
   `range`, the engine asks the receiver for its centre frequency at the
   scan's start again and puts the VFO back: after a sweep, and after a
   memory scan that asked the receiver for another centre frequency and
   stops while watching; on a bookmark, they stay. A sweep that stops by
   itself after its passes (`done`) comes back too, and a listening sweep
   on a signal (checking, listening or waiting) stays there. Tuning by hand (`tuned`) or another kind of source
   (`source`) leaves them as they are. While a scan runs, the receiver's
   settings that the engine saves are its centre frequency, and the VFO's
   frequency, mode and filter width, at the scan's start.

6. Then the signals found, a JSON text message, sent again when the list
   changes, at most once a second, and at once when a `scanner` message or
   a switch to another kind of source changed it:

   ```json
   {"type": "peaks", "peaks": [
     {"frequency_hz": 145637800, "channel_hz": 145637500, "width_hz": 5273, "margin_db": 30.1, "active": true,
      "age_s": 0.0},
     {"frequency_hz": 144300120, "channel_hz": 144300100, "width_hz": 2344, "margin_db": 20.6, "active": false,
      "age_s": 12.4}]}
   ```

   | Field | Meaning |
   | --- | --- |
   | `frequency_hz` | The signal's centre of power, a whole number of Hz. |
   | `channel_hz` | The frequency it shows on, a whole number of Hz: where the band plan's step is 12.5 kHz or more, the nearest channel of that step, for a signal 4 kHz wide or more, within 1.5 kHz of it, or in a range whose mode is WFM; elsewhere its frequency to the 100 Hz. |
   | `width_hz` | The width of the bins it covered, in Hz, when last found. |
   | `margin_db` | How far its highest bin rose above the local noise when last found, in dB. |
   | `active` | Whether it was found within the last 1.5 s. |
   | `age_s` | Seconds since it was last found, when the message was sent. |

   While detection is on, the engine looks for signals in the bin powers
   it computes for the frames, at their full resolution whatever the
   client. It averages those of 10 blocks of one capture, a third of a
   second, or while the sweep runs those of half `sweep_window_s` (at
   least one block), then keeps each run of bins whose highest rises at least
   `threshold_db` above the local noise, the median of the bins within
   50 kHz, with the bins around it that stay within 4 dB of the threshold.
   It leaves out the outer tenth of the span on each side and 3 kHz on each
   side of the centre frequency, and levels below -150 dBFS count as
   -150 dBFS. A signal is listed once found in two searches in a row;
   a later detection within 1.5 kHz of it, or within a quarter of its
   width, updates it, its frequency moving 30% of the way to the
   detection's. In a range of the band plan whose mode is WFM, where a
   broadcast station's detections may split across the WFM filter's
   width, a detection within 90 kHz of a signal there, half that width,
   belongs to it: it keeps the signal active, and moves it to its own
   frequency only when stronger than any detection that placed it. The
   engine keeps the 200 signals found last, in the spans
   the receiver left too, and sends 50: the active ones first, strongest
   first, then the others, latest found first. The list changes when a
   signal comes or goes, becomes active or inactive, or moves by 100 Hz or
   1 dB: the time since a signal was found does not change it, so an
   interface counts that time on from `age_s`. The list empties when
   detection turns off and when the engine switches to another kind of
   source.

7. Then the preferences, a JSON text message sent once: the latest that an
   interface of this computer gave the engine (`preferences` message), or
   to a remote client, the latest that an interface of its device gave,
   and this computer's while its device has given none; they are kept for
   the next start. They are the interface's own settings, which the engine
   stores without knowing their meaning: up to 100 values, named by 1 to 40
   characters, each a number, true or false, a text of at most 100
   characters or null.

   ```json
   {"type": "preferences", "values": {"palette": "gray", "volume": 70, "showPlan": true}}
   ```

8. Then the recording state, a JSON text message, sent again whenever it
   changes, and every second while a recording runs:

   ```json
   {"type": "recording",
    "audio": {"file": "2026-11-14_15-30-45Z_145.500000MHz_NFM.wav", "started": 1794670245,
              "frequency_hz": 145500000, "mode": "NFM", "rate_hz": 12000, "seconds": 61.4, "bytes": 2947244},
    "iq": {"file": "2026-11-14_15-31-02Z_145.000000MHz_2.400000MSps.sigmf-data", "started": 1794670262,
           "frequency_hz": 145000000, "rate_hz": 2400000, "seconds": 44.2, "bytes": 212160000},
    "stopped": null,
    "folder": "~/.local/share/radiolack/recordings", "default_folder": "~/.local/share/radiolack/recordings"}
   ```

   | Field | Meaning |
   | --- | --- |
   | `audio` | The audio recording that runs, or null. `file` is its file's name, null until the first audio makes the file; `started` its start, in Unix time, to the second; `frequency_hz` and `mode` the VFO's when it started, which name the file; `rate_hz` the audio rate, null until the first audio; `seconds` its length, to the tenth; `bytes` its file's size, 0 until the file is made. |
   | `iq` | The I/Q recording that runs, or null. `file` is its data file's name, null until the first samples make the files; `started` its start, in Unix time, to the second; `frequency_hz` and `rate_hz` the receiver's centre frequency and sample rate when it started, which name the files; `seconds` its length, to the tenth; `bytes` its data's size, 0 until the files are made. |
   | `stopped` | Why the latest recording stopped by itself, until a recording of its kind starts: `kind` (`audio` or `iq`), `reason` and `detail`, a sentence for the user with `disk`, otherwise empty. Null when an interface stopped it, or none ran since the engine started. When both recordings stop at once, as when the disk fills, it tells of the latter. |
   | `folder` | To this computer's interfaces only: the folder the recordings go to, `~` standing for the home folder, or null when the engine does not record (a server started without a recordings folder, as in tests). |
   | `default_folder` | To this computer's interfaces only: the folder they go to unless another was chosen, `$XDG_DATA_HOME/radiolack/recordings`, or null as `folder`. |

   A recording stops by itself for one of these `reason`s:

   | Reason | When |
   | --- | --- |
   | `rate` | Audio: the audio rate changed, into or out of WFM or DRM: at the change of mode, whether or not audio comes at the new rate. |
   | `source` | Audio: the simulated band was chosen; another receiver goes on recording. |
   | `sample_rate` | I/Q: the receiver's sample rate changed. |
   | `receiver` | I/Q: another kind of source, or another rtl_tcp address, was chosen. |
   | `converter` | I/Q: another converter, or another oscillator behind one, was chosen. |
   | `space` | Less than 2 GiB is free on its disk, at its start or later. |
   | `full` | Audio: its file reached the WAV format's limit of 4 GiB. |
   | `disk` | A disk error, such as a folder that went, or a disk too slow for the recording: `detail` says which. |
   | `pass` | A satellite's pass took the receiver (the schedule): the recording is kept. |

   A recording writes 16-bit mono WAV at the audio rate, from the block
   after it started, squelched silences included: the file is made with
   the first audio, readable by its owner only, and named after the start
   in UTC, the frequency and the mode, such as
   `2026-11-14_15-30-45Z_145.500000MHz_NFM.wav`, with `-2` to `-999`
   before `.wav` when the name is taken. Its header follows each write, so
   that a crash leaves a file that plays. A recording stopped before any
   audio leaves no file. It goes on without any client, like a scan, and
   never starts at start: whether one runs is not saved.

   An I/Q recording keeps the receiver's samples as the receiver gives
   them, before the DC removal and any conversion, from the samples that
   arrive after it started, whether the engine reads them or not, in a
   SigMF recording: a `.sigmf-data` file of I/Q pairs, I first, in the
   receiver's format, and a `.sigmf-meta` file, both readable by their owner only and named after the
   start in UTC, the receiver's centre frequency and its sample rate, such
   as `2026-11-14_15-31-02Z_145.000000MHz_2.400000MSps.sigmf-data`, with
   `-2` to `-999` before the extension when either name is taken. Its
   metadata, SigMF 1.0.0, gives `core:datatype`, the format: `cu8` for
   rtl_tcp's unsigned 8-bit pairs, and for a SoapySDR receiver the format
   the engine reads it in, `ci8`, `ci16_le` or `cf32_le` (`_be` on a
   big-endian computer); `core:sample_rate`; `core:hw` (the receiver, such
   as `RTL-SDR, Rafael Micro R820T` or `SoapySDR sdrplay, RSPdx-R2`, and
   the converter in front of it, such as `RTL-SDR, Rafael Micro R820T,
   behind a downconverter with its oscillator at 9750 MHz`);
   `core:recorder` (`Radiolack` and its version); and, for a receiver
   whose integers stop short of their type's full scale, such as an
   SDRplay's at 32767 or a bladeRF's at 2048, `radiolack:full_scale`, that
   full scale, with `core:extensions` declaring the optional extension
   `radiolack` 1.0.0: the samples are never scaled. Then a
   capture for each stretch of samples: `core:sample_start`,
   `core:frequency`, the receiver's centre frequency on the air, and `core:datetime`,
   the time of its first sample, in UTC to the millisecond; no annotation.
   A retune, by an interface or a scan, starts a capture, as do a change of
   frequency correction and the samples that come after a gap, such as
   when rtl_tcp's connection drops and comes back, a SoapySDR receiver is
   unplugged and back or reports an overflow, or the engine's event loop
   falls more than a second behind a SoapySDR receiver's reading thread. The engine writes the
   metadata whole, renaming a new file over the old one, with the first
   samples, then at most every 5 s while the captures change, and at the
   end: a crash leaves a recording that reads. It takes about 17 GB an hour
   at 2.4 MS/s in 8 bits, twice that in 16 bits and four times in 32-bit
   floats: up to 230 GB an hour at 8 MS/s. The engine writes in batches of
   4 MiB at most, checking before each write that it leaves 2 GiB free,
   and stops the recording (`disk`) once more than 2 s of samples, and at
   least 64 MiB, wait for the disk. Like the audio's, it goes on without any client, never
   starts at start and never runs on the simulated band; both may run at
   once.

9. Then the radios, a JSON text message, sent again whenever one is added
   or removed, or what one reads or runs changes, and when the interface
   shows another radio. Each radio reads a receiver of its own; an
   interface shows one radio at a time, the first until it chooses
   another (the `radio` message), and receives that radio's source state,
   demodulation settings, scanner state, signals found, recording state,
   devices state and calibration state, its frames, its audio and its fine
   frames. The bookmarks, the band plan, the observations, the kept scans,
   the preferences and the other states are common to the radios:

   ```json
   {"type": "radios", "radios": [
     {"id": 1, "kind": "rtl_sdr", "device": "59196661", "tuner": "Rafael Micro R820T", "status": "streaming",
      "centre_hz": 145000000, "scan": "memory", "recording": [], "plugins": [], "reserved": null, "pass": null},
     {"id": 2, "kind": "rtl_sdr", "device": "RTLSDR1", "tuner": "Rafael Micro R820T", "status": "streaming",
      "centre_hz": 1090000000, "scan": null, "recording": ["audio"], "plugins": ["adsb"], "reserved": "adsb",
      "pass": null}],
    "shown": 2, "max": 4, "names": {"rtl_sdr:RTLSDR1": "V3 ADS-B"}}
   ```

   | Field | Meaning |
   | --- | --- |
   | `radios` | The radios, in the order they were added, the first first. |
   | `id` | The radio's number, a whole number from 1 that the engine never gives twice while it runs: a removed radio's is not given again. |
   | `kind`, `tuner`, `status` | Its source state's. |
   | `device` | Which receiver it reads: an `rtl_sdr` source's index or serial number, an `rtl_tcp` source's address, a `soapy` source's driver and serial number, or its device arguments until known; null for the simulated band. |
   | `centre_hz` | The centre frequency that its source state gives, in whole hertz, or null when it gives none. |
   | `scan` | The scan that runs on it, as the scanner state's `scan`. |
   | `recording` | The recordings that run on it: `audio`, `iq`, `journal` while a plugin's journal is saved, and `channel` while a plugin's channel is recorded, or none. An older interface names `channel` by its kind. |
   | `plugins` | The plugins that run or wait on it, by `id`, in the hello's order. |
   | `reserved` | The `id` of the plugin that holds its receiver, as the plugins state's `holder`, or null. |
   | `pass` | The satellite's pass that holds its receiver from its rise to its set (the schedule, below), or null: its `number`, `name`, `rise_s` and `set_s`, and `by_hand`, true when Meteor-M reserved the receiver by an interface's `plugin` message during a pass under way, false when the scheduler gave it. An older interface ignores it. |
   | `shown` | The `id` of the radio that this interface shows. |
   | `max` | The most radios the engine runs at once: 4. |
   | `names` | The names that the user gave the devices, which the interface shows in place of their own (the `radio` message's `rename`), by device: the radio's `kind` and `device` joined by a colon, `""` for a null `device` (`"rtl_sdr:RTLSDR1"`, `"soapy:hackrf 0001"`, `"rtl_tcp:127.0.0.1:1234"`, `"synthetic:"`). The devices that no radio reads keep theirs, which the device lists show; 64 at most, the latest named kept. |

   A receiver, by its saved settings, belongs to one radio: the simulated
   band, the rtl_tcp server and each RTL-SDR or SoapySDR device are read
   by one radio at most. A radio reads its receiver only while an
   interface shows it or one of its scans, its calibration or its
   recordings runs. Each radio's memory scan watches the ticked bookmarks
   within its own receiver's reach.

10. Then the kept scans, a JSON text message, sent again whenever they
   change: at once when a range scan starts or ends, or an interface
   renames or deletes one, and at most every 10 s while one that runs
   finds channels, listens or ends a pass. The latest first, those that
   run included, one at most for each radio:

   ```json
   {"type": "scans", "scans": [
     {"id": 2, "name": "2 m repeaters", "start_s": 1795000000, "end_s": null, "low_hz": 145575000,
      "high_hz": 145800000, "listen": true, "passes_set": 3, "passes": 1, "ended": null, "channels": 4}]}
   ```

   | Field | Meaning |
   | --- | --- |
   | `id` | The kept scan's number, a whole number that the engine never gives twice while the scan is kept. |
   | `name` | Its name: the one given when it started (the `scanner` message's `name`), or one given since, or else its range and start, as `430.000-440.000 MHz, 2026-11-20 14:05`; 60 characters at most, on one line. |
   | `start_s`, `end_s` | When it started and ended, in Unix time, to the second; `end_s` is null while it runs. |
   | `low_hz`, `high_hz` | Its range, in Hz: the sweep's, or the part of the span that detection searches for a scan over the current window. |
   | `listen` | Whether it stopped to listen when it started. |
   | `passes_set`, `passes` | The passes set when it started, null for endless, and those done. |
   | `ended` | Why it ended: `stopped` (an interface stopped it, or started another scan), the scanner state's `stopped` reasons `tuned`, `source`, `range`, `detection` and `done`, `closed` (Radiolack stopped) or `interrupted` (it ran at the latest write before Radiolack started again, a power cut for instance; its `end_s` is its latest channel's); null while it runs. |
   | `channels` | How many channels it found. |

   The engine keeps each range scan that starts, but not on the simulated
   band; one that a new receiver's settings start again goes on as the
   same scan. It keeps at most 100 scans, the oldest leaving first, in
   `scans.json`, written with each change sent at once, every 10 s while
   one runs and when it stops.

11. Then, when the engine opens SoapySDR devices (`soapy` among the source
    state's `kinds`), the SoapySDR devices, a JSON text message, sent again
    whenever it changes:

    ```json
    {"type": "devices", "search": "done", "detail": "",
     "drivers": ["hackrf", "airspy", "airspyhf", "lime", "bladerf", "sdrplay"],
     "devices": [{"driver": "hackrf", "serial": "0001", "label": "HackRF One #0 0001", "in_use": true},
                 {"driver": "airspy", "serial": "0002", "label": "airspy 0002", "in_use": false}],
     "chosen": true, "args": "driver=hackrf,serial=0001"}
    ```

    | Field | Meaning |
    | --- | --- |
    | `search` | The search's state: `never` (none since the engine started), `searching`, `done`, `failed` (a driver's search failed; the others' findings are listed) or `unavailable` (the SoapySDR Python module is missing, and nothing was searched). |
    | `detail` | Why, with `failed` and `unavailable`, a sentence for the user, such as `the SoapySDR Python module is not installed (on Debian and Ubuntu: python3-soapysdr)` or `the airspy search failed: …`; otherwise empty. |
    | `drivers` | The drivers that a search asks, in its order, each alone: never `rtlsdr`, whose receivers have the Receiver list's entries of their own. |
    | `devices` | The SoapySDR device in use first, with `in_use` true, whether a search found it or not (an RTL-SDR opened by `driver=rtlsdr`, for instance), then those that the latest search found, at most 64. `driver` and `serial` name a device; `label` is its module's label, or its driver and serial. Nothing else of a module's listing is kept, such as a position on the bus. |
    | `chosen` | Whether a SoapySDR device was ever chosen, so that the source message's `kind` `soapy` opens it again rather than being refused. |
    | `args` | To this computer's interfaces only: the device arguments of the SoapySDR device in use, or null while another source is in use; always null for a remote client. |

    The engine searches only when one of this computer's interfaces asks
    (the `devices` message, below): never at start, never for a remote
    client, never without a driver, one driver at a time and one search at a
    time, in a thread of its own. The drivers of the SoapySDR devices in
    use, on every radio, are not searched again, so that no search disturbs
    a device that streams: those drivers' devices stay as the previous
    search found them. A search
    opens no stream, but each module's search talks to the devices plugged
    in. The list lives in memory only.

12. Then the calibration state, a JSON text message, sent again whenever
    it changes: as the automatic calibration starts, at each station
    measured and as it ends. The calibration that runs, or the latest
    since Radiolack started, which another replaces as it starts; another
    receiver forgets the latest, unless it ended it (`source`), as its
    proposal was for the receiver before:

    ```json
    {"type": "calibration", "running": false, "stations": [2500000, 5000000, 10000000],
     "results": [
       {"frequency_hz": 2500000, "carrier_hz": null, "margin_db": 14.2, "ppm": null, "agrees": false,
        "reason": "no_signal"},
       {"frequency_hz": 5000000, "carrier_hz": 4999978.9, "margin_db": 38.5, "ppm": 4.22, "agrees": true,
        "reason": null},
       {"frequency_hz": 10000000, "carrier_hz": 9999958.1, "margin_db": 44.0, "ppm": 4.19, "agrees": true,
        "reason": null}],
     "proposal": {"ppm": 4.21, "stations": 2}, "reason": null, "ended": "done"}
    ```

    | Field | Meaning |
    | --- | --- |
    | `running` | Whether a calibration runs. |
    | `stations` | Its stations, in Hz, in the order it measures them: the band plan's standard-frequency stations (`"reference": true`) within the receiver's reach, lowest first, twelve at most; empty before the first calibration. |
    | `results` | What it measured at each station so far, in the order of `stations`: `frequency_hz`, the station's; `carrier_hz`, the carrier on the air, to the tenth of a hertz, or null when none was measured, and `reason` says why; `margin_db`, as in the carrier's measure; `ppm`, the correction that brings that carrier to the station, to the hundredth, or null; `agrees`, whether it is among those the proposal comes from; `reason`, null with a carrier, otherwise the carrier's measure's `silent`, `no_signal`, `several` or `unstable` (`silent` and `unstable` also when no measure ended within 6 s), or `refused`, the receiver refused the station's centre frequency. |
    | `proposal` | Once it ended with `done` or `stopped`, the correction it proposes, `ppm`, in ppm to the hundredth, and `stations`, how many agreed on it: 1 when one station alone was received, which an interface flags. Null otherwise, and while it runs. |
    | `reason` | Once it ended with `done` or `stopped` without a proposal, why: `none`, no station was received; `weak`, one alone, less than 30 dB above the noise; `disagree`, the corrections received do not agree; `range`, they agree on a correction beyond -100 to 100 ppm. Null otherwise. |
    | `ended` | Why the latest calibration ended: `done`, every station was measured; `stopped`, an interface stopped it; `tuned`, an interface changed the source's settings, other than its gains, `rtl_agc`, `bias_tee`, `antenna` and `dc_removal`, or the VFO's frequency, mode or filter; `source`, another receiver was chosen; `scan`, a scan started; `recording`, a recording started. Null while it runs and before the first. |

    A calibration starts only when an interface asks (the `calibration`
    message, below), never at start, and goes on without any client.
    It stops a scan, and a check of the driver's computation, first. At
    each station, for every interface, it tunes the receiver a quarter of
    the sample rate below the station, or above it where the receiver
    does not reach below or where the centre in use would lie within 3 kHz
    of the station's filter, or the filter beyond 40 % of the rate from
    it, and
    the VFO onto the station in AM, with a filter 2.5 times the window
    wide, 100 Hz at least; once the receiver's samples come from there,
    it measures, as the carrier's measure does, the strongest line within
    the window: 200 ppm of the station's frequency, 2 kHz at most, on
    each side of it. The correction a carrier implies is
    (1 + p) × f / c − 1, where p is the correction in use, f the
    station's frequency and c the carrier's, as the Calibrate dialog
    computes it. The proposal is the median of the largest group of
    corrections within 0.3 ppm of each other, of two or more stations,
    or the correction of the one station received, alone, at 30 dB or
    more; two such groups that share no station leave none, and of two
    that overlap the tightest proposes. Whatever ends it, the receiver's
    centre frequency and the VFO's frequency, mode and filter come back
    where it found them, before the change that ended it applies, except
    with `source`, where the new receiver's settings apply. While it
    runs, the settings saved for the receiver are those of its start, a
    carrier's measure waits for its end and is then taken where the VFO
    is back, and a driver's check is refused. It runs neither behind a
    converter, whose oscillator would pass for the crystal's error, nor
    while a recording runs, nor on a source without a frequency
    correction or that does not tune. It is never saved: the latest
    calibration is forgotten when Radiolack stops. The proposal is applied
    as any change of the correction (`ppm`, below).

13. Then the plugins state, a JSON text message, sent again whenever it
    changes: as a plugin starts, stops, waits, or stops after an error, as
    its settings change, as its journal or its channel's recording starts
    or stops, and, at most once a second, as its losses, its requests to
    transmit refused, its journal, its channel's recording or the share
    read of the recording it decodes grow.
    Each plugin that the hello lists, on the radio that the interface
    shows, in the hello's order:

    ```json
    {"type": "plugins", "plugins": [
      {"id": "adsb", "state": "running", "why": null, "settings": {"correct": true, "rate": "2.4"}, "lost_s": 0.0,
       "frequency_hz": 1090000000.0, "input": "receiver", "channel": null, "channels": null, "from_plan": [],
       "journal": null,
       "journal_stopped": null, "outputs": [
         {"name": "beast", "on": true, "port": 30005, "listening": 30005, "clients": 1, "why": null},
         {"name": "avr", "on": false, "port": 30002, "listening": null, "clients": 0, "why": null},
         {"name": "sbs", "on": false, "port": 30003, "listening": null, "clients": 0, "why": null}],
       "refused": 0, "image_problem": null},
      {"id": "aprs", "state": "running", "why": null,
       "settings": {"listen": "channel", "frequency_hz": 144800000.0, "width": "12.5"}, "lost_s": 0.0,
       "frequency_hz": 144800000.0, "input": "channel", "channel": {"width_hz": 12500.0, "rate_hz": 24000.0}, "channels": null,
       "from_plan": ["frequency_hz"],
       "journal": {"file": "2026-12-06_14-30-00Z_aprs.txt", "started": 1796567400, "bytes": 5120},
       "journal_stopped": null, "outputs": [
         {"name": "kiss", "on": true, "port": 8001, "listening": 8001, "clients": 1, "why": null}],
       "refused": 3, "image_problem": null}],
     "holder": "adsb"}
    ```

    | Field | Meaning |
    | --- | --- |
    | `state` | `off`; `running`; `waiting`, its input does not fit, and `why` says why: a rate outside those its decoder takes, its channel outside the span or above the receiver's rate, the VFO's channel likewise, for a `vfo` input ("the VFO's channel, 466.075 MHz, lies outside the span"), its channel's frequency not set ("its channel's frequency is not set": APRS's, with a band plan that has none), none of its channels within the span, for a `channels` input ("none of its channels lies within the span", "the band plan names none of its channels", or the plugin's own words, as LoRa's "no channel to decode: tick LoRa APRS, or type the free channel's Frequency, in its settings"), the VFO in a mode that it does not decode, for an `audio` input ("it decodes NFM: the VFO is in USB"), or, for a plugin that may reserve its receiver and does not hold it, its frequency outside the span ("1090.000 MHz lies outside the span"), or, for a plugin without input, what it lacks (the satellites' plugin: the antenna's position, or every listed satellite's orbital elements); `stopped`, its decoder failed, and `why` gives the error, or it read the whole recording that it decoded, and `why` says "it decoded the recording to its end". |
    | `why` | Null when off or running. |
    | `settings` | Each setting's value, by its key, as the hello describes them: saved with the radio, a saved value that is not among its values replaced by its default; a `planned` setting that the user has not given, the band plan's, which is not saved. |
    | `lost_s` | The seconds of its input dropped since it started, because it fell behind. |
    | `frequency_hz` | Where it decodes, for its settings: its channel's centre, for a plugin that takes a `channel`, reserved or not, or the centre frequency of the receiver it reserves, for another plugin that the hello says `reserves`; null for the others, which decode the receiver's span, the VFO's channel or the VFO's audio wherever they are, and for a channel whose frequency is not set. An engine older than the field does not send it. |
    | `input` | The input it takes, among the hello's `inputs`: the one its settings choose, or its own channel's, or channels', while it decodes a recording. An engine older than the field does not send it: the hello's `input`. |
    | `channel` | The channel of the span that its settings choose, its `width_hz`, the filter's passband, and its `rate_hz`, for a plugin that takes a `channel`: an interface's suggestion shows only while it fits within the span (plugins.md, ISM sensors, pull request 10). Null for another input and while its frequency is not set. An engine older than the field (2026-12-15) does not send it: null, the suggestion then asking 12.5 kHz within the span's edges. |
    | `channels` | The channels that its settings and the band plan choose, for a plugin that takes `channels`, in the plugin's order, those that it holds the receiver for first, within the span or not, 256 at most, of which those within the span are decoded in that order, each while the sum of their `cost` stays within six, one that no longer fits left out alone, each its `frequency_hz`, its centre, its `width_hz` and `rate_hz`, as `channel`'s, and its `label`, what the plugin knows it by, such as "WSPR", and its `cost`, how many of the six it counts for, 1 or more, 1 from an engine older than it (2026-12-23, without a new version): `[]` while the plan names none. Null for another input. An engine older than the field (2026-12-20) does not send it: null. |
    | `from_plan` | The keys of its `planned` settings that the band plan gives, those that the user has not given, or gave their default: an interface shows them as the plan's rather than as typed. An engine older than the field does not send it: none. |
    | `journal` | The journal it saves (the `plugin` message's `journal`, below): its `file` in the recordings folder, null until its first frame, its start (`started`, in Unix time), its size in `bytes`, and its `files`, in the order they were made: a journal in parts, FT8 and WSPR's, is a file per part, each made at its first line, `file` the first and `bytes` their size together; null when it saves none. An engine older than the field does not send it: none; one older than `files` sends `file` alone, read as its one file. |
    | `journal_stopped` | Why its latest journal stopped by itself, until another starts: `reason`, `plugin` (it stopped after an error), `source` (the simulated band was chosen), `space` (less than 2 GiB free) or `disk` (a disk error, or a disk that did not keep up), and `detail`, a sentence for the user with `disk`, otherwise empty. Null when an interface stopped it, its plugin was stopped, or none stopped by itself since the radio started. |
    | `outputs` | Each of its local outputs that the hello lists, in the hello's order: its `name`; `on`, true when it is turned on; its `port` on 127.0.0.1, saved with the radio; `listening`, the port it listens on, which only `port` 0 makes differ, or null when it does not listen: turned off, its plugin neither running nor waiting, or its port refused; `clients`, the programs connected to it; and `why`, null, or why it does not listen although on and its plugin running, such as "port 30005 is in use by another program: decoding goes on without this output". It is sent again as clients come and go. An engine older than the field does not send it: none. |
    | `refused` | The requests to transmit that it made since it started, all refused, as Radiolack does not transmit (docs/design/outputs-and-transmit.md, The seam): the frames and the TNC's parameters that APRS's KISS clients sent; 0 while it is off. An engine older than the field does not send it: 0. |
    | `recording` | The I/Q recording that it decodes (the `plugin` message's `recording`, below), until it starts again: its file's `name`, its length in `seconds`, to the tenth, the share of it `read`, from 0 to 1, and `ended`, true once read whole; null while it decodes its radio's samples, or is off. An engine older than the field (2026-12-19) does not send it: null. |
    | `channel_iq` | Its channel's recording (the `plugin` message's `channel_iq`, below): its `file`, the data file, null until its first samples, its start (`started`, in Unix time) and its data's size in `bytes`; null when it records none. An engine older than the field (2026-12-19) does not send it: null. |
    | `channel_iq_stopped` | Why its channel's latest recording stopped by itself, until another starts, as `journal_stopped` says it, `rate`: its channel's rate changed, with the receiver's or its settings, and `refused`: the plugin asked for it itself and the engine refused, why in `detail`. An engine older than the field does not send it: null. |
    | `hop` | For a plugin whose reservation follows the clock, FT8 and WSPR's band hopping (docs/design/plugins.md, Where FT8 and WSPR stands, pull request 7), each place by its label, such as "20 m": while it holds the receiver, `band`, where it tuned it, `next`, the next place, with `next_s`, the start of its slots in Unix time, the receiver moving there a little before, or null while none follows, and `skipped`, the place that the receiver refused, with `why`, while the clock gives it, the receiver staying on `band`, or null; while it holds none, those null and `reserve_why`, why its settings give it no receiver to reserve, such as "tick Follow WSPR's band hopping first", or null when they give one. Null for every other plugin. An engine older than the field (2026-12-21) does not send it: null. |
    | `reservation` | For a plugin whose reservation follows the band plan's frequencies, LoRa's (docs/design/plugins.md, Where LoRa stands, pull request 6), NAVTEX's or ACARS's: `label`, where it tuned the receiver it holds, or would tune one with its settings and the plan in use, such as "433 MHz", and `frequencies_hz`, the centres of the channels that it is to hold, which a receiver without a rate for them all may leave outside its span; or, both none, `why` they give it none, such as "no channel to decode at 440 MHz: choose another Band in its settings"; and `offered`, by a choice setting's key, the values that they leave to it, which an interface shows alone, with the one chosen, or, by a box's key, an empty list for a box that they leave without a use, which it hides: ACARS's channels that the band plan in use does not name (2026-12-31; an older interface shows them, and the engine decodes none of them: compatible). Null for every other plugin. An engine older than the field (2026-12-23) does not send it: null. |
    | `image_problem` | Why its latest image was not saved, by the `plugin` message's `save` or by its setting that saves each image, such as "less than 2 GiB would stay free on its disk" or "the simulated band is not recorded", naming no file; null once one is saved, when it starts again, and for a plugin that gives no images. An engine older than the field (protocol 9) does not send it: null. |
    | `image_problem_number` | That image's `number` in the results' `images`, while `image_problem` is not null alone: the interface says why beside that image and no other. An engine older than the field (2026-12-26, without a new version) does not send it. |
    | `holder` | The `id` of the plugin that holds the radio's receiver, which runs or waits, or null when none does (the `plugin` message's `reserve`, below). |

    A plugin starts only when an interface asks (the `plugin` message,
    below), never at start, and goes on without any client: the radio
    reads while one of its plugins that takes samples runs or waits, and computes the VFO's
    audio while one takes it. Each runs in a thread of its own, fed
    through a queue that holds a second of its input at most: the oldest
    blocks go when it falls behind, never slowing the radio, and the
    engine's log says so at most once a minute. An exception stops that
    plugin alone. A `receiver` plugin takes the samples as the radio reads
    them, before the DC removal; a `channel` plugin, the channel that its
    settings place, shifted and resampled from them, wherever the VFO is;
    a `channels` plugin, each of its channels within the span likewise,
    a filter each, one block of each in turn;
    an `audio` plugin, the audio that the VFO plays, whether or not an
    interface listens, in the modes it decodes. A plugin whose input a
    setting chooses takes the one chosen, the blocks of the other that
    its queue still holds left out.

    Then the follow state, a JSON text message, sent again whenever it
    changes: as Follow starts and ends, and at each of its steps, ten a
    second, as the Doppler moves (plugins.md, Where the satellites'
    plugin stands):

    ```json
    {"type": "follow", "number": 25544, "name": "ISS", "frequency_hz": 145800000, "mode": "NFM",
     "doppler_hz": -2150, "offset_hz": 0, "set_s": 1796567890.5, "ended": null}
    {"type": "follow", "number": null, "ended": "set"}
    ```

    | Field | Meaning |
    | --- | --- |
    | `number` | The satellite that the radio follows, by its catalogue number, or null when it follows none; the other fields but `ended` then go. |
    | `name` | Its name, as the satellites message gives it. |
    | `frequency_hz` | The downlink followed, as the satellite's frequencies give it: the VFO stands on it plus `doppler_hz` plus `offset_hz`. |
    | `mode` | The downlink's mode, which the VFO took as Follow started. |
    | `doppler_hz` | The downlink's Doppler shift now, as the antenna receives it, a whole number of Hz. |
    | `offset_hz` | What the user added to it, by the wheel, a drag or the arrow keys, within ±50 kHz, scaled to each other downlink by its frequency. |
    | `set_s` | When the pass sets below the satellites' plugin's minimum elevation, in seconds since 1970, which ends Follow; null while it sets more than two hours ahead, the engine searching it again every two hours, or never, as a geostationary satellite. |
    | `ended` | Why the latest Follow ended, while none runs: `stopped` (a `follow` message, or a pass of the schedule that gave its receiver back before its set, skipped or unticked), `set` (the pass set), `plugin` (the satellites' plugin stopped), `satellite` (it is no longer listed, its downlink was removed, it lost its elements or the antenna's position, or SGP4 can no longer place it), `receiver` (the receiver moved for another reason: a plugin reserved it, a calibration, a driver's check, another receiver), `tuned` (the VFO tuned by hand: a typed frequency, a bookmark, the band plan), `scan` (a scan started) or `pass` (a satellite's pass took the receiver, the schedule); null when none ended since the radio started, or while one runs. All but `tuned` and `scan` bring the VFO back to the downlink's frequency; those two leave it where it went. |

14. Then, to this computer's interfaces only, the storage state, a JSON text
    message, sent again whenever it changes:

    ```json
    {"type": "storage", "directory": "~/.config/radiolack", "saving": true, "problem": ""}
    ```

    | Field | Meaning |
    | --- | --- |
    | `directory` | The settings folder, `~` standing for the home folder; null when the engine saves nothing (a server started without a settings folder, as in tests). |
    | `saving` | False while some changes do not reach the disk: a file could not be written, and the engine tries again at the next change, or a file is left as it is until the next start, as it cannot be read or comes from a newer Radiolack. |
    | `problem` | What went wrong with the files, in sentences for the user, or empty. A file that could not be read and was set aside shows here while `saving` stays true. |

15. Then, to this computer's interfaces only, the update state, a JSON text
    message, sent again whenever it changes:

    ```json
    {"type": "update", "status": "available", "version": "0.3.0", "latest": "0.4.0", "detail": "", "check_at_start": true}
    ```

    | Field | Meaning |
    | --- | --- |
    | `status` | What the latest check for a newer Radiolack found: `idle` (no check yet), `checking`, `current` (the latest version is installed, and runs), `available` (a newer version is in the APT repository), `installed` (a newer version was installed since Radiolack started, and runs once it restarts), `failed`, or `unavailable` (no check can run, such as for a Radiolack that does not run from its Debian package). |
    | `version` | The version of the Radiolack that runs. |
    | `latest` | The newer version with `available` and `installed`; otherwise null. |
    | `detail` | Why, with `failed` and `unavailable`, in a sentence for the user; otherwise empty. |
    | `check_at_start` | Whether the engine checks when it starts. |

    Then, to every interface, remote ones included, the satellites, a
    JSON text message, sent again whenever they or their orbital elements
    change, whichever interface changed them (plugins.md, Satellites, the
    third plugin; their predictions come with its plugin):

    ```json
    {"type": "satellites", "celestrak": false, "celestrak_s": null, "celestrak_problem": null, "satellites": [
      {"number": 25544, "name": "ISS", "own": false, "shipped": true,
       "frequencies": [{"frequency_hz": 145800000, "direction": "downlink", "mode": "NFM", "use": "voice",
                        "tone_hz": null, "path": null}],
       "elements": {"epoch": "2026-12-08T11:56:35.123456Z", "source": "file"}}]}
    ```

    | Field | Meaning |
    | --- | --- |
    | `celestrak` | Whether the satellites' elements come from CelesTrak, an option of this computer's interfaces, off by default (plugins.md, Network options). |
    | `celestrak_s` | When the latest fetch from CelesTrak began, in seconds since 1970, saved with the settings, or null before the first. The engine fetches while the option is on and the satellites' plugin runs or waits on a radio, a day after the latest fetch at the soonest, whatever it brought. An engine older than the field does not send it. |
    | `celestrak_problem` | Why the latest fetch stopped short, in a sentence for the user, such as CelesTrak's answer other than 200 or a satellite without elements there; null when it brought every satellite's, or before the first. An engine older than the field does not send it. |
    | `satellites` | The satellites listed, by name, ignoring case, then by number: those of `web/satellites.json`, which ships with Radiolack, and the user's, at most 50, one of which replaces a shipped one that carries its number. |
    | `number` | Its NORAD catalogue number, from 1 to 999999999, which names it in `satellite` messages. |
    | `name` | 1 to 40 characters on one line. |
    | `own` | Whether it is one of the user's satellites, which the `satellite` message changes and removes. |
    | `shipped` | Whether `web/satellites.json` lists its number: a user's satellite that is also shipped replaces the shipped one, which comes back once the user's is removed. |
    | `frequencies` | 1 to 16, each a whole number of Hz from 1 Hz to 100 GHz, `frequency_hz`; its `direction`, `downlink` or `uplink`; its `mode`, `NFM`, `USB`, `LSB`, `CW` or, for LRPT alone, `OQPSK`; its `use`, `voice`, `aprs`, `repeater`, `beacon`, `telemetry`, `sstv` or `lrpt`, a downlink in `OQPSK`, which Follow does not take; an uplink's CTCSS tone `tone_hz`, from 67 to 254.1 Hz, or null; and APRS's uplink's `path`, the call signs or aliases that the satellite's operators give, separated by commas, such as `ARISS`, or null. |
    | `elements` | Its latest orbital elements: their `epoch`, in UTC to the microsecond, which tells their age, and their `source`, `file`, imported by a `satellite_elements` message, or `celestrak`; null when the engine has none. Elements older than a week are worth replacing. |

    Then, to every interface, remote ones included, the names that the
    user gave the plugins' entities, a JSON text message, sent again
    whenever one changes, whichever interface changed it (plugins.md,
    ISM's results):

    ```json
    {"type": "entity_names", "names": {"ism:Nexus-TH ch 3": "Garden"}}
    ```

    Each name, 1 to 40 characters without control characters, under its
    plugin's `id` and its entity's `name_key` field, joined by a colon;
    200 at most, the oldest let go first. An interface shows an entity's
    name before its other fields, as its `name`. The engine saves them
    with the other settings; they never go into a problem report, the log,
    a plugin's messages or its saved journal. An engine older than the
    names sends none.

16. Then, to this computer's interfaces only, remote access's state, a JSON
    text message, sent again whenever it changes:

    ```json
    {"type": "remote", "on": true, "port": 8443,
     "urls": ["https://192.168.1.20:8443/", "https://studio.local:8443/"],
     "code": "K7PM-3XQH", "blocked": false,
     "devices": [{"id": "5f0c2a91", "label": "iPhone · Safari", "paired": 1794000000,
                  "seen": 1794003600, "connected": true}],
     "fingerprint": "3A 4B … 9F", "problem": ""}
    ```

    (`fingerprint` shortened here.)

    | Field | Meaning |
    | --- | --- |
    | `on` | Whether remote access is on: it then listens on the addresses that `urls` gives, unless it has none. False at each start. |
    | `port` | The port it listens on, or will. |
    | `urls` | What a device opens: by each address it listens on, then by this computer's mDNS name, when its host name is a valid one. The name also leads to the computer's IPv6 addresses, if any, where remote access does not listen. Empty while off, and while on without an address to listen on, as `problem` then says. |
    | `code` | The access code, in two groups of four characters, while on; null while off. |
    | `blocked` | Too many wrong codes were entered (10): the code no longer works until a new one is made. |
    | `devices` | The paired devices, in the order they were paired: `id`, which a `remote` message names; `label`, such as `iPhone · Safari`, made of known words only; `paired` and `seen`, when it was paired and last used, in Unix time, the latter to the hour; `connected`, whether it has a stream open. |
    | `fingerprint` | The SHA-256 fingerprint of the local authority's root certificate, which devices install, as upper-case hex bytes separated by spaces; null before remote access first turns on. |
    | `problem` | Why remote access could not turn on, or, while on, why it listens nowhere, in sentences for the user; or empty. |

    Then, to every interface, remote ones included, the schedule, a JSON
    text message (plugins.md, Scheduling, Meteor-M's pull request 7a):
    the satellites received automatically and their passes over the next
    24 hours, sent again whenever they change: a `schedule` message, new
    elements, a satellite or the antenna's position, a radio added or
    removed, a pass taken, a pass skipped at its rise, and as a pass
    enters its minute's notice:

    ```json
    {"type": "schedule", "notice_s": 60,
     "auto": [{"number": 59051, "name": "Meteor-M N2-4", "radio": 1, "min_elevation_deg": 20,
               "frequency_hz": null, "record_audio": false, "imaging": true, "problem": null}],
     "passes": [{"number": 59051, "name": "Meteor-M N2-4", "radio": 1, "rise_s": 1796567400.2,
                 "set_s": 1796568360.8, "takes_s": 1796567400.2, "highest_s": 1796567880.5, "highest_deg": 54.3,
                 "rise_azimuth_deg": 12, "set_azimuth_deg": 168, "imaging": true, "frequency_hz": null,
                 "record_audio": false, "state": "scheduled", "why": null, "added": false, "noticed": true}]}
    ```

    | Field | Meaning |
    | --- | --- |
    | `notice_s` | How long before a rise every interface that shows its receiver says so: 60. |
    | `auto` | The satellites received automatically, 20 at most: `number` and `name`, its catalogue number and name, the name null once it is no longer listed; `radio`, the `id` of the radio that reads its receiver, or of the one that may, when it is alone, a SoapySDR device of that driver given without its serial number, which it tells once open, null while none does; `min_elevation_deg`, from 0 to 80, 20 by default, which a pass's highest point reaches to be scheduled; `frequency_hz`, the downlink that its passes take, null for the default: the first by its use (the `follow` message's), or, for an imaging satellite, the first of its LRPT downlinks that Meteor-M receives (2026-12-24, without a new version: an older engine lets none be chosen for it, and always gives null); `record_audio`, whether its passes record the VFO's audio, always false for an imaging satellite; `imaging`, whether it sends LRPT, its passes then Meteor-M's; and `problem`, why it has no passes, such as the antenna's position or its elements missing, or null. |
    | `passes` | The passes of those satellites that set after now and rise within 24 hours, above the horizon from `rise_s` to `set_s`, by rise, each with `highest_s` and `highest_deg`, its highest point, and its azimuths at its rise and set, in degrees from north, `imaging`, `frequency_hz` and `record_audio` as its satellite's, `takes_s`, when it takes its receiver: its rise, or, for one scheduled by hand that overlaps another, that one's set (2026-12-24, without a new version: an older engine gives none, the rise standing for it), `added` when scheduled by hand alone, below the minimum or over such an overlap, and `noticed`, true within its minute's notice, before `takes_s`. |
    | `state`, `why` | `scheduled`; `skipped`, `why` saying why: `skipped`, by an interface, `overlap`, as another pass that rises first holds its receiver, `receiver`, no radio reading its receiver at its rise, or `refused`, the radio could not take it, `refused` then saying why in a sentence; or `unscheduled`, `why` being `below`, its highest point below the minimum. |

    A pass takes its receiver from its rise to its set: the radios
    message's `pass` names it, and every refusal to move the receiver
    names it too. An engine older than the schedule sends none.

    Then, to every interface, remote ones included, the keys typed for
    LoRa, by name and kind alone, a JSON text message (plugins.md, LoRa's
    keys), sent again whenever they change:

    ```json
    {"type": "lora_keys", "keys": [{"id": 1, "name": "Boats", "kind": "meshtastic"}], "limit": 50}
    ```

    `id` is what a `lora_keys` message names, given again at each start;
    `kind` is `meshtastic`, a Meshtastic channel's, or
    `lorawan_session`, a LoRaWAN device's session keys, or
    `lorawan_join`, a LoRaWAN device's AppKey; `limit`, how many the
    engine keeps at most. No message carries a key to an interface, this
    computer's included.

17. Binary spectrum frames, about 30 per second while the source streams.
    Each frame is a 40-byte little-endian header followed by one byte per FFT
    bin:

    | Offset | Type | Field |
    | --- | --- | --- |
    | 0 | uint8 | kind: 1, a spectrum frame |
    | 1 | uint8 | frame format version: 2 |
    | 2 | uint16 | flags: bit 0 set while the squelch is open; the other bits are 0 |
    | 4 | uint32 | sequence number, wrapping at 2^32 |
    | 8 | float64 | centre frequency, Hz: the source state's `centre_in_use_hz` when the samples were taken |
    | 16 | float64 | sample rate, Hz: the width of the frame |
    | 24 | float32 | level of code 0, dBFS |
    | 28 | float32 | level step per code, dB |
    | 32 | float32 | channel level, dBFS: NaN when nothing is received there |
    | 36 | float32 | squelch threshold in use, dBFS: NaN while unknown |
    | 40 | uint8[] | one code per bin, lowest frequency first |

    With `n` bins, bin `i` is centred on `centre - rate / 2 + i * rate / n`,
    and code `c` stands for `level0 + c * step` dBFS. Code 0 also stands for
    every lower level. A full-scale tone centred on a bin reads 0 dBFS; levels
    are not calibrated in dBm.

    A frame averages a few FFTs of the latest samples, after DC removal when
    it is on. The interface smooths successive frames for its spectrum trace
    and its waterfall.

    A remote client, whose link may be slower, gets about 15 frames per
    second, with at most 2048 bins: each of its frames gives the mean power
    of two of the frames above, each bin the highest of the bins it groups,
    so that narrow signals stay visible, with the channel level and squelch
    of the latter. Its frames have a sequence of their own.

    The channel level is the mean power, over the same samples, in the VFO's
    channel: a full-scale carrier on the VFO reads 0 dBFS. It is NaN when
    the VFO lies outside the span. With the noise blanker (`blanker`) it is
    that of the blanked channel, as the squelch's, while the frame's bins
    show the samples as received. The squelch opens once the power averaged
    over 10 ms reaches the threshold and closes 3 dB below it; the flag gives
    its state at the end of the samples. The threshold is `squelch_db`, or
    the automatic one, which is NaN while the engine has no noise estimate
    (the VFO outside the span); the squelch then stays closed.

18. Binary audio frames, about 30 per second, only to an interface that asked
    for audio (`audio` message). Each frame is a 16-byte little-endian header
    followed by 16-bit samples:

    | Offset | Type | Field |
    | --- | --- | --- |
    | 0 | uint8 | kind: 2, an audio frame |
    | 1 | uint8 | audio format version: 1 |
    | 2 | uint16 | reserved, 0 |
    | 4 | uint32 | position of the first sample, counted at the audio rate, wrapping at 2^32 |
    | 8 | float64 | audio rate, Hz |
    | 16 | int16[] | mono samples, full scale 32767 |

    The audio rate is 12 kHz, or 32 kHz in WFM, for the usual receiver
    rates; at an unusual sample rate it comes within 0.5% of it, such as
    12026.2 Hz at 2345678 Hz. In DRM it is 32 kHz whatever the sample
    rate. It changes as the mode goes into or out of WFM or DRM. A frame follows the previous one when its position is the previous
    position plus the previous number of samples; otherwise samples are
    missing, such as frames the engine dropped for a slow client.

    In NFM the audio is the FM discriminator's output, full scale at 5 kHz of
    deviation, with a 750 µs de-emphasis (unit gain at 1 kHz), a high-pass
    filter at 280 Hz that removes CTCSS tones and a low-pass filter at
    3.5 kHz. In AM it is the envelope over the carrier's level, less one:
    the modulation, 0.8 of full scale at 100%, whatever the signal's
    strength. In USB and LSB it is the channel's real part, and in CW too,
    with the VFO at 700 Hz in the channel, so that a carrier on the VFO
    sounds at 700 Hz; an AGC brings a steady signal to 0.4 of full scale and
    lets the gain come back at 10 dB per second. In SAM it is the channel
    turned by the phase of its carrier, which a band-pass 80 Hz wide
    follows, along the carrier, less the carrier, over a level that follows
    the carrier's at once and falls at 10 dB per second: unfaded, as loud as
    AM, and the sidebands' audio stays as it is while the carrier fades
    alone. Without a lock (`sam_locked`) it is AM's, the switch fading over
    5 ms. With the noise blanker (`blanker`), in every mode, each of these
    takes the channel of the samples with their impulses zeroed. AM, SAM,
    USB, LSB and CW audio runs from 100 Hz to 5 kHz; with
    the notch (`notch`), in AM, SAM, USB and LSB, less 45 Hz on each side of
    each line it removes, the audio fading over 5 ms from the filter before
    a change to the filter after it. In WFM the audio is the FM discriminator's
    output too, full scale at 75 kHz of deviation, broadcast's peak, with a
    50 µs de-emphasis (unit gain at the lowest frequencies) and a band from
    40 Hz to 15 kHz: mono, without the stereo pilot at 19 kHz or what lies
    above it. The audio is silent while the squelch is closed, with 5 ms
    fades, and in the modes not in `audio_modes`. It lags its samples by the
    filters' delay and the squelch's look-ahead: about 40 ms in NFM, AM, SAM
    and WFM, 45 ms in USB and LSB, 60 ms in CW.

19. Binary fine frames, about 10 per second, only to an interface that asked
    for the fine spectrum (`fine` message): the spectrum of the VFO's
    channel before the demodulator, at a few hertz per bin. Each frame has
    the spectrum frames' 40-byte little-endian header, of another kind,
    followed by one byte per bin:

    | Offset | Type | Field |
    | --- | --- | --- |
    | 0 | uint8 | kind: 3, a fine frame |
    | 1 | uint8 | fine format version: 1 |
    | 2 | uint16 | flags: 0 |
    | 4 | uint32 | sequence number, wrapping at 2^32 |
    | 8 | float64 | centre frequency, Hz: the frequency on the air of the channel's 0 Hz, bin `n / 2` |
    | 16 | float64 | width, Hz: the channel's rate on the air |
    | 24 | float32 | level of code 0, dBFS |
    | 28 | float32 | level step per code, dB |
    | 32 | float32 | NaN: a fine frame carries no channel level |
    | 36 | float32 | NaN: a fine frame carries no squelch threshold |
    | 40 | uint8[] | one code per bin, lowest frequency first: 8192 |

    As in a spectrum frame, with `n` bins, bin `i` is centred on
    `centre - width / 2 + i * width / n`, and code `c` stands for
    `level0 + c * step` dBFS, code 0 every lower level too; the levels are
    the spectrum frames' (a full-scale tone centred on a bin reads 0 dBFS),
    and so are `level0` and `step`.

    The engine takes the channel from the demodulator's front filter, which
    brings the VFO's neighbourhood to the channel's rate, before the mode's
    filter: 48 kHz in every mode but WFM, 320 kHz in WFM, or within 0.5% of
    it at an unusual sample rate, as the width tells. A bin is then 5.9 Hz
    wide, or 39 Hz in WFM. The centre is the VFO's frequency, and in CW the
    VFO's less the CW pitch, 700 Hz, where the channel's 0 Hz lies. Both
    the centre's distance from the VFO and the width are scaled, as every
    frequency on the air, when the receiver's samples are labelled with a
    rate that differs from the rate asked (an R820T or R828D whose tuner is
    placed on its grid, with a correction). The cover, where the front
    filter passes the signal, is 0.4 times the width on each side of the
    centre (19.2 kHz at 48 kHz, 128 kHz in WFM): flat to 16 kHz, 0.8 dB
    down at 18 kHz and 3.1 dB at the edge at 48 kHz, within 0.1 dB in WFM;
    the bins beyond it show the filter's stopband, not the air.

    Each FFT is Hann-windowed, over 8192 samples of the channel (0.17 s at
    48 kHz, 0.026 s in WFM), and a frame is the mean power of the FFTs that
    ended since the previous frame: at 48 kHz one FFT every 4800 samples,
    which overlap, a frame each; in WFM one every 8192 samples, three or
    four to a frame. The first frame comes once 8192 samples came, 0.17 s
    at 48 kHz, 0.1 s in WFM, then one every 0.1 s. A frame never mixes two
    settings: a change of the VFO's frequency or mode, of the source's
    settings, of DC removal (`dc_removal`) or of the source starts the FFTs
    again, dropping the samples gathered, and the frames of a block
    processed while such a change came are dropped. While the VFO moves,
    as it does block after block during a drag, no frame comes; nor while
    the VFO's channel receives nothing (the VFO outside the span, WFM below
    320 kHz, or a sample rate below the channel's). With the noise blanker
    (`blanker`), a fine frame shows the samples as received, as the
    spectrum frames do.

    The engine computes the fine spectrum only while at least one interface
    asked for it, once for all of them, and every interface's frames take
    the same sequence: a gap in it is frames dropped for a slow interface,
    or sent while it had not asked. A remote client gets every frame, with
    2048 bins, each the highest of the four it groups, so that narrow lines
    stay visible.

20. The observations, a JSON text message, to one interface only, when it
    asks for them (`observations` message): the channels where the engine
    found signals, the latest found first.

    ```json
    {"type": "observations", "channels": [
      {"frequency_hz": 145500000, "channel_hz": 145500000, "first_s": 1794000000, "last_s": 1794350000,
       "transmissions": 12,
       "active_s": 95.0, "margin_db": 31.0,
       "hours": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 10, 0, 0, 0, 0]}]}
    ```

    | Field | Meaning |
    | --- | --- |
    | `frequency_hz` | The channel's frequency, a whole number of Hz: it moves 30% of the way to each signal found there. |
    | `channel_hz` | The frequency it shows on, as a signal found narrower than 4 kHz would (`channel_hz` there); `observations.json` keeps none. |
    | `first_s`, `last_s` | When a signal was first and last found there, in Unix time, to the second. |
    | `transmissions` | How many transmissions: a signal found there more than 1.5 s after the previous one begins a new one. |
    | `active_s` | How long signals were found there, in seconds, to the tenth: the time between detections at most 1.5 s apart. |
    | `margin_db` | How far the strongest rose above the local noise, in dB, to the tenth. |
    | `hours` | 24 counts: how many transmissions began in each hour of the day, from 0:00, in the local time of the engine's computer. |

    The engine records the signals listed in each search (the signals
    found, above), with every kind of source but the simulated band: the
    ignored frequencies, which are not listed, never are. A signal within
    1.5 kHz of a channel, or within a quarter of its own width, counts for
    the nearest; any other begins a channel. The engine keeps at most 2000
    channels, the least recently found leaving first, and forgets a channel
    not found for 90 days. It keeps them in `observations.json`, written at
    most every 10 minutes, a second after a client clears some, and when it
    stops.

21. A kept scan with its channels, a JSON text message, to one interface
    only, when it asks for it (`scans` message's `get`): the kept scan's
    fields, as in the kept scans, with its channels, by frequency, in
    place of their count.

    ```json
    {"type": "scan", "id": 2, "name": "2 m repeaters", "start_s": 1795000000, "end_s": null,
     "low_hz": 145575000, "high_hz": 145800000, "listen": true, "passes_set": 3, "passes": 1, "ended": null,
     "channels": [{"frequency_hz": 145600000, "first_s": 1795000012, "last_s": 1795000340, "searches": 9,
                   "margin_db": 25.0, "open_s": 41.5}]}
    ```

    | Field | Meaning |
    | --- | --- |
    | `frequency_hz` | The channel, on the frequency that the signals found show it on (their `channel_hz`). A signal found within 1.5 kHz of a channel counts for it. |
    | `first_s`, `last_s` | When a search first and last found it, in Unix time, to the second. |
    | `searches` | How many searches found it. |
    | `margin_db` | How far it rose above the local noise at most, in dB, to the tenth. |
    | `open_s` | How long the squelch stayed open there while the scan listened to it, in seconds, to the tenth; 0 for a scan that did not listen. |

    The engine records the signals found within the running scan's range,
    the ignored frequencies never, and keeps at most 1000 channels in each
    scan, the least recently found leaving first.

22. The recordings, a JSON text message, to one interface only, when it
    asks for them or deleted one (`recordings` message): the latest 500
    recordings of the recordings folder, the newest first.

    ```json
    {"type": "recordings", "files": [
      {"name": "2026-11-14_15-31-02Z_145.000000MHz_2.400000MSps.sigmf-data", "kind": "iq",
       "started": 1794670262, "frequency_hz": 145000000, "mode": "I/Q", "bytes": 212161024, "seconds": 44.2,
       "running": false, "rate_hz": 2400000, "meta": "2026-11-14_15-31-02Z_145.000000MHz_2.400000MSps.sigmf-meta"},
      {"name": "2026-11-14_15-30-45Z_145.500000MHz_NFM.wav", "kind": "audio", "started": 1794670245,
       "frequency_hz": 145500000, "mode": "NFM", "bytes": 2947244, "seconds": 61.4, "running": false},
      {"name": "2026-11-14_15-20-00Z_aprs.txt", "kind": "journal", "started": 1794669600,
       "frequency_hz": null, "mode": "aprs", "bytes": 48213, "seconds": null, "running": false}],
     "more": 0, "free_bytes": 52613349376, "problem": ""}
    ```

    | Field | Meaning |
    | --- | --- |
    | `files` | The regular files of the folder named as the engine names its recordings, links excluded: WAV files, I/Q recordings' data files, plugins' saved journals, `.txt` or, in JSON lines, `.jsonl`, or, in NMEA, `.nmea`, and plugins' saved images. Each gives its `name`, its `kind` (`audio`, `iq`, `journal` or `image`, protocol 9), its start (`started`, in Unix time), `frequency_hz` and `mode` as its name tells them (`I/Q` for an I/Q recording; for a journal or an image, null and its plugin's `id`), its size in `bytes` and its length in `seconds`, to the tenth, from its WAV header, or its data's size and the format that its metadata's `core:datatype` names, within the metadata's first 64 KiB; both are null when the file cannot be read, and `seconds` for a file that is not Radiolack's WAV and for an I/Q recording whose metadata is missing or names no format that the engine knows. `running` is true for a recording that runs. An I/Q recording also gives `rate_hz`, its sample rate as its name tells it, and `meta`, its metadata file, which `bytes` includes, or null when it is missing. |
    | `more` | How many older recordings the folder holds besides. |
    | `free_bytes` | The space free on the folder's disk, or on its nearest folder that exists; null when it cannot be known. |
    | `problem` | Why the folder could not be read, in a sentence for the user, or empty. A folder not made yet holds no recording. |

23. The RTL-SDR receivers plugged into this computer, a JSON text
    message, to one interface only, when it asks for them or chose one
    (`rtl_devices` message), from an engine whose hello's `listings` names
    `rtl_sdr`. The engine reads them from sysfs
    (`/sys/bus/usb/devices`) as it answers, never otherwise, and opens
    none of them: the USB devices whose vendor and product IDs librtlsdr
    opens, in the bus's order, at most 32, then the receiver that the
    source in use reads when the list does not hold it.

    ```json
    {"type": "rtl_devices", "listing": "sysfs", "devices": [
      {"device": "RTLSDR1", "name": "RTL2838UHIDIR", "manufacturer": "Realtek", "drivers": ["usbfs"],
       "shared": false, "reads_as_index": false, "in_use": true, "radio": 1, "found": true},
      {"device": "59196661", "name": "NESDR SMArt v5", "manufacturer": "Nooelec", "drivers": [],
       "shared": false, "reads_as_index": false, "in_use": false, "radio": null, "found": true}]}
    ```

    | Field | Meaning |
    | --- | --- |
    | `listing` | `sysfs`, or `unavailable` where the engine cannot read sysfs (a system other than Linux): `devices` then holds the receiver in use alone, if any. |
    | `devices` | The receivers. `device` is what opens one, its serial number, or null for a receiver without one; for the receiver in use when the list does not hold it, what it was opened by, a serial number or an index. `name` is its USB product string, or librtlsdr's name for its IDs, and `manufacturer` its USB manufacturer string, either empty when it gives none; both are empty when not found. `drivers` lists the kernel drivers bound to its interfaces: `usbfs` while a program holds it through libusb (rtl_tcp, Gqrx, or Radiolack itself for the source in use), `dvb_usb_rtl28xxu` when the kernel's DVB driver took it. `shared` is true when another receiver listed has the same serial number, and `reads_as_index` when rtl_tcp's `-d` would read `device` as an index among the receivers listed, as C's `strtol` in base 0 reads it (`00000001` with two receivers): neither can be chosen, as rtl_tcp could open another receiver. `in_use` is true for the receiver that the source in use reads through rtl_tcp: the one with its serial number, or, opened by index 0, the only receiver listed. `radio` is the id of the radio that reads it, the interface's own or another, through rtl_tcp or through SoapySDR's `rtlsdr` driver with the serial number in its arguments (its `usbfs` driver is then Radiolack's), or null; one that the interface's own radio reads through SoapySDR has `radio` without `in_use`, and cannot be chosen. `found` is false for the receiver in use when the list does not hold it: unplugged, or opened by an index while several are plugged in. |

    Remote clients may ask for the list too: it names the receivers
    plugged in, as the source state names the tuner.

24. A problem report, a JSON text message, to one interface of this
    computer only, when it asks for one (`report` message): what its user
    may share, or not, when Radiolack misbehaves (README.md, Problem
    reports).

    ```json
    {"type": "report", "text": "Radiolack 0.12.0 (Debian package)\nPython 3.11.2, aiohttp 3.8.4, NumPy 1.24.2\n...",
     "issue_url": "https://github.com/OGD09/radiolack/issues/new?body=..."}
    ```

    | Field | Meaning |
    | --- | --- |
    | `text` | The report, in plain text: Radiolack's version, Python's, aiohttp's and NumPy's, the system, the desktop window's toolkit when the window runs, what the interface told of itself, the receiver's kind, state, tuner and sample rate, how long Radiolack has run, then its latest 50 warnings and errors, in UTC, oldest first, but those of the satellites' passes, which it then says it leaves out; the home folder is written `~`. |
    | `issue_url` | GitHub's page for a new issue of Radiolack, with the report as its description, under a heading for the user's own: the oldest warnings and errors left out, as many as needed to keep the address under 7000 characters. |

25. A carrier's measure, a JSON text message, to one interface only, when
    it asks for one (`carrier` message), about two seconds later: the
    strongest line within the VFO's filter, as the receiver gives the
    channel, before the demodulator, and unblanked whether the noise
    blanker is on or not: the measure does not change with it.

    ```json
    {"type": "carrier", "id": 12, "frequency_hz": 9999987.3, "margin_db": 47.2, "reason": null}
    {"type": "carrier", "id": 13, "frequency_hz": null, "margin_db": 12.4, "reason": "no_signal"}
    ```

    | Field | Meaning |
    | --- | --- |
    | `id` | The `id` of the interface's latest `carrier` message, or null when it gave none. |
    | `frequency_hz` | The line's frequency on the air, to the tenth of a hertz, in every mode, through direct sampling and a converter alike; null when there is none, and `reason` says why. |
    | `margin_db` | How far the line stands above the median of the filter's bins, in dB, to the tenth; null when nothing was measured, or no line stands out within the filter. |
    | `reason` | Null with a frequency. Otherwise `silent`: the VFO's channel receives nothing, outside the span, in WFM below a sample rate of 320 kHz, or no samples came for 6 s; `no_signal`: no line stands 20 dB above the median within the filter, or the strongest bin there is no peak, its line lying beyond the filter's edge; `several`: another line, more than 5 Hz from the strongest, comes within 6 dB of it; `unstable`: two seconds in a row disagree by more than 1 Hz, or the measure, which starts again whenever the receiver's settings, the VFO's frequency, mode or filter, or the span change, could not finish within 6 s. An interface shows a reason it does not know as a failed measure. |

    The engine measures one second of the channel, at the channel rate, 48
    or 320 kHz (bins of 1 Hz), through a Hann window and an FFT, places the
    strongest bin within the filter between its neighbours with a parabola
    through their levels in dB, then measures the next second: the result
    is their mean. A second without a line, or whose line stands too low or
    has a rival, ends the measure at once. In CW the channel's 0 Hz lies
    the CW pitch below the VFO; the frequency given is the one on the air
    either way. The engine gathers the channel only while an interface
    waits for a measure: the interfaces that ask while one runs share it,
    and each receives it alone, with its own latest `id`; one that goes
    away stops waiting, and once none waits nothing more is measured.
    While an automatic calibration runs, a measure waits for its end.

26. A driver's check, a JSON text message, to the interfaces that asked
    for it (`carrier` message with the action `identify`) only: which of
    the rtl-sdr driver's two computations an R820T's or R828D's PLL
    follows, or why none was named.

    ```json
    {"type": "driver_pll", "id": 3, "driver_pll": "truncating", "previous": "unknown", "reason": null}
    {"type": "driver_pll", "id": 4, "driver_pll": null, "previous": "rounding", "reason": "scan"}
    ```

    | Field | Meaning |
    | --- | --- |
    | `id` | The `id` of the interface's `identify` message, or null when it gave none. |
    | `driver_pll` | `truncating` or `rounding`: the computation the carrier followed, now the source's `driver_pll`, saved with the receiver; null when none was named, and `reason` says why. |
    | `previous` | The source's `driver_pll` when the check began: `unknown`, `truncating` or `rounding`; null for a source without it. An answer equal to it confirms it; another replaced it. |
    | `reason` | Null with a computation. Otherwise, before anything moved: `receiver`, the source is not an RTL-SDR whose tuner is an R820T or R828D; `direct`, it samples directly; `range`, the tuner is not placed on its grid there (`centre_in_use_hz`); `scan`, a memory scan or a sweep runs; `calibration`, an automatic calibration runs; `iq`, an I/Q recording runs; `position`, the VFO lies within 3 kHz of the centre in use, or nearer the span's edge than the filter's width and 2 kHz, where a move of the centre would bring the DC residue onto the carrier or take it out of the span; `indistinct`, no centre within 2 kHz of the centre in use lets the two computations differ by 40 Hz or more. `lost`, before anything moved, the VFO's channel receives nothing at this sample rate (WFM below 320 kHz), or, after the check moved the receiver, a point had no steady carrier within 6 s (the carrier's measure's `silent`, `no_signal`, `several` or `unstable`, or no samples). Once every point is measured: `neither`, the carrier's moves followed neither computation within 5 Hz at every point; `both`, they followed both. And `stopped`: the check stopped before its end: an interface changed the source's settings or the VFO's frequency, mode or filter, a scan, an automatic calibration or an I/Q recording started, every interface that asked went away, or Radiolack stopped. A failed check leaves `driver_pll` as it was. An interface shows a reason it does not know as a failed check. |

    The engine measures the carrier, as for a carrier's measure, on the
    channel unblanked whether the noise blanker is on or not, at the
    centre in use, then at three centres off the tuner's grid
    (`tuner_grid` false), within 2 kHz of it, chosen where the two
    computations put the carrier 40 Hz apart at least, and compares how
    far the carrier moved from one centre to the next with what each
    computation predicts: what the crystal's error, the correction, the
    `driver_pll` set and the true frequency add is the same at every point,
    and cancels out. Whatever ends the check, the receiver goes back to its
    centre and its grid, with the computation found in the same change,
    and the source state goes out to every interface before the answer.
    The check takes about ten seconds, and every interface sees the
    centre move. The interfaces that ask while it runs wait for the same
    one; each receives the answer with its own latest `id`. While it runs,
    a carrier's measure waits for its end, and is then taken from the
    receiver as it is back. An interface that goes away stops waiting;
    once none waits, the check stops.

27. A plugin's results, a JSON text message, to the interfaces that
    follow them only (the `plugin` message's `results`, below): at once
    for a plugin that runs, waits or stopped on an error, then at most
    once a second, when they changed. For an interface that falls behind,
    a plugin's results that wait to go out merge into one message, never
    dropped: their messages added up, the latest thousand alone, sent
    then with `reset`, beyond them; a `reset` among them wins.

    ```json
    {"type": "plugin_results", "id": "adsb", "reset": false,
     "entities": [{"key": "3c6586", "first_s": 1764850000.2, "last_s": 1764850012.9, "news": 14,
                   "fields": {"altitude_ft": 36000}}],
     "messages": [{"sequence": 41, "time_s": 1764850012.9, "fields": {"df": 17}}]}
    {"type": "plugin_results", "id": "sstv", "reset": false, "entities": [],
     "messages": [{"sequence": 7, "time_s": 1797005962.4,
                   "fields": {"says": "Robot 36, by its VIS, complete", "mode": "Robot 36", "found": "VIS",
                              "complete": true, "frequency_hz": 145800000.0, "fsk_id": null}}],
     "images": [{"number": 3, "started_s": 1797005926.1, "label": "Robot 36", "width": 320, "height": 240,
                 "fields": {"mode": "Robot 36", "found": "VIS", "rows": 240, "lines": 240, "line": 240,
                            "complete": true, "tuning_hz": 0.6, "clock_error": 0.0, "fsk_id": "QX0SSTV",
                            "frequency_hz": 145800000.0, "vfo_mode": "NFM"},
                 "bytes": 212131, "saved": false}]}
    ```

    | Field | Meaning |
    | --- | --- |
    | `id` | The plugin. |
    | `reset` | True when these results replace those the interface kept: in the first message after it follows the plugin, after the plugin starts again, once its new settings took messages out, as the pagers' `only` does (since 2026-12-25), and as the plugin stops, with no entity and no message. False when they add to them. |
    | `entities` | Every entity that the plugin keeps: its `key`, the plugin's own; `first_s` and `last_s`, when the samples that first and last told of it were read, in seconds since 1970; `news`, how many blocks told of it; `fields`, the latest value of each of its fields, the plugin's own; a field may leave, as an aircraft's position once stale, and is then missing from the next results. An entity leaves once the plugin has had no news of it for its time, a minute unless the plugin sets another, or as soon as the plugin says it is gone (an APRS object killed): it is then missing from the next results. |
    | `messages` | With `reset`, every message the plugin keeps, its latest thousand unless it sets another limit; otherwise those that came since the previous results. Each has its `sequence`, which grows by one from the plugin's start, those of the messages taken out missing, `time_s`, when its samples were read, and its `fields`, the plugin's own: a text `says`, when it sends one, is the journal's line, where a field's key between braces that the message carries as a number, such as `{speed_km_h}` beside `"speed_km_h": 77.8`, shows that value in the units the interface chooses, as the table converts it (protocol 8; other braces show as they are), and a text `frame`, the frame as its standard format writes it, such as APRS's TNC2, shows under it. APRS's message from one station to another carries `reply`, its sender, such as `"QX0AA-9"`, the station that the journal's Reply, greyed, would answer, and so does FT8's CQ from a standard call sign, such as `"Q1ABC"` (FT8 and WSPR's pull request 8a); no other line does. |
    | `images` | For a plugin whose hello's `images` is above 0 alone (protocol 9), in every message: the images that ended that it keeps, its latest `images` at most, the newest first, each with its `number`, which grows by one from the plugin's start, its `key`, the same as while it was received (since 2026-12-27), `started_s`, when its first row's samples were read, its `label`, such as SSTV's mode, its `width` and `height` in pixels, its `fields`, the plugin's own, which may change after it ended, as SSTV's FSK ID heard after its image, the size in `bytes` of its PNG file, which the `plugin` message's `image` gives, and whether it was `saved` into the recordings folder. SSTV's fields: `mode`, `found` (`VIS` or `sync`), `rows`, the rows received, `lines`, the mode's lines, and `line`, those received, `complete`, `tuning_hz` and `clock_error`, the tuning's and the clock's errors that the decoder corrected, `fsk_id`, the call sign of its FSK ID or null, `muted_s`, the seconds of silent audio within its lines, which NFM's squelch cuts, `lost_s`, those of the audio that was lost within them, heard as silence too (2026-12-24, without a new version), and `frequency_hz` and `vfo_mode`, the VFO's as it ended. The weather fax's (2026-12-27, without a new version): `station`, its name or null, `frequency_hz`, the signal's middle, `speed`, in lines a minute, `index`, the index of cooperation, `lines` and `seconds`, those received and what they last, `found`, by its `tones`, its `phasing` or its `lines` alone, `framed`, whether its phasing gave its lines' start, `tuning_hz`, `lost_s`, `shift` and `slant_ppm`, its correction by hand, absent while it has none, and once it ended `complete` and `ended`, why: `tone`, `next`, `quiet`, `longest` or `stopped`. An image seen several ways, such as a Meteor-M pass's colour composite and channels, also lists its `views`, their names, small letters and digits, 16 at most, the one that `width`, `height` and `bytes` describe first, such as `["colour", "ch1", "ch2"]`, and `views_bytes`, each one's PNG size in the same order; an image of one view has neither (2026-12-19, without a new version). Meteor-M's fields: `satellite`, `frequency_hz`, `recorded_s`, the pass's seconds recorded, `mode`, `72k` or `80k`, `coded`, whether the differential coding was undone, `frames` and `frames_failed`, the frames corrected and those that Reed-Solomon could not, `channels`, the numbers of the channels sent, `lines` and `lines_lost`, `complete`, whether no line was lost nor any packet left out, and `elevation_deg`, the pass's highest elevation, or null, and `placed`, whether the pass was placed on the Earth, with `northbound`, or `unplaced`, why not, `elements_days`, how many days away its orbital elements were, beyond 7 alone, and `short`, why only its beginning was kept, or null (both 2026-12-26, without a new version: an older engine gives neither). An image that a plugin draws lines over, such as a Meteor-M pass's coastlines and borders, also gives `overlay_bytes`, the size of the lines' PNG file, grey, the lines white over black, of the image's size, which the view `overlay` gives; 0 or absent without lines, and no image names a view `overlay` (2026-12-20, without a new version). An image larger than 384 pixels on its longest side also gives `thumbnail_bytes`, the size of its thumbnail's PNG file, its first view averaged down to that side, and one placed on the Earth, `mesh`, true (2026-12-25, without a new version): no image names a view `image`, `thumbnail` or `mesh`. Images are at most 8192 pixels a side, and the images that a plugin keeps weigh 256 MiB at most, the oldest leaving first. Kept in memory alone, and emptied as the plugin stops. |
    | `dropped` | Only from a plugin that dropped messages because their own check failed, the pagers' FLEX ones, then in every message until it stops: their `count` since it started and `of`, those checked, whole numbers. An engine older than the field (2026-12-25) does not send it. |

    A plugin keeps 5,000 entities at most: beyond them, those without
    news the longest leave first, which the log says at most once a
    minute, never naming them. A plugin that the user stops takes its
    results away; one stopped by an error keeps them, its entities
    leaving no more, until it starts again. An interface that shows
    another radio follows nothing until it asks again.

    What a plugin that gives images shows, a JSON text message, to the
    interfaces that follow its results (protocol 9): at once, then at most
    four times a second, when it changed.

    ```json
    {"type": "plugin_live", "id": "sstv",
     "fields": {"spectrum_hz": [1000.0, 2500.0], "spectrum": [-92.1, -88.4], "mode": null},
     "image": {"key": "120412", "started_s": 1797005926.1, "label": "Robot 36", "width": 320, "height": 240,
               "rows": 96, "first_row": 81,
               "fields": {"mode": "Robot 36", "found": "VIS", "rows": 96, "lines": 240, "line": 96,
                          "complete": false, "tuning_hz": 0.6, "clock_error": 0.0, "fsk_id": null,
                          "left_s": 21.6},
               "pixels": "AAAA..."}}
    ```

    `fields` are the plugin's own: SSTV's `spectrum`, the audio's levels
    in dB from `spectrum_hz`'s first frequency to its last, about 12 Hz
    apart, for the tuning indicator, and `mode`, the one imposed by its
    Mode setting, or null in Automatic. The weather fax's: `spectrum` and
    `spectrum_hz` likewise, `station`, its name or null, `frequency_hz`,
    the signal's middle, `dial_hz`, a receiver's in USB, `signal`, whether
    a station is heard, and `stage`, `waiting`, `tone`, `phasing` or
    `chart`. `image` is null while none is
    being received; otherwise its `key`, which changes with each image
    and stays the same while it is received,
    `started_s`, `label`, `width` and `height` as the results' images
    give them, `rows`, those received so far, and `pixels`, in base64,
    the rows from `first_row` to `rows`, RGB, 8 bits a colour, row after
    row: the rows that this interface lacks of that image, from the one
    before the latest it received, which a mode may finish with its next
    line, or those from the first of an image it has not received, 128 KiB
    of them at most: `rows` is then the last of those sent, and the next
    ones follow in the next messages, a few a second. `grey`, true for an
    image in grey, a weather chart, whose `pixels` are then one byte each;
    absent for the others. `height` may grow from a message to the next
    for an image whose length nothing tells beforehand, the rows received
    staying. Its `fields`, the
    plugin's own, are those of the results' images, SSTV's with
    `left_s`, the seconds the image has left, and `vfo_mode`, the VFO's.
    As the plugin stops, an empty `fields` and a null `image` go to the
    interfaces that follow it; likewise as its decoder is made again
    (its Mode changed, the VFO out of its modes), the image being
    received then ending cut short among the results' images. For an
    interface that falls behind, what waits to go out merges into one
    message, the rows of the same image that each carries joined.

    One of a plugin's images, a JSON text message, to one interface only,
    when it asks for it (the `plugin` message's `image`, below; protocol
    9):

    ```json
    {"type": "plugin_image", "id": "sstv", "number": 3, "data": "iVBORw0KGgo..."}
    ```

    `data` is the image's PNG file in base64, RGB or grey, 8 bits a
    colour, as saving writes it; `view`, present when asked for, names
    the view that it holds. A message goes out whole before the next one:
    a 12-minute pass, 27 MB of base64, holds up all that follows it, the
    sound included, 27 s at 1 MB/s, so that an interface takes the files
    by HTTP instead (`GET /plugin-images/...`,
    [From the interface](#from-the-interface)) from an engine whose
    images may give `thumbnail_bytes`. A receiver after the first, in a
    process of its own, sends no message beyond 16 MiB, a pass of about
    7 minutes: the interface gets an `error` message instead, and the
    file by HTTP. An image placed on the Earth, a
    Meteor-M pass, gives with its first view, or alone, without `data`,
    for the view `mesh`, its `mesh`: `rows` and
    `columns`, pixel coordinates, each growing from the image's first
    to its last, and `latitude` and `longitude`, in degrees, one a
    point, row after row, null where the point shows no ground, 4,096
    points at most.

    The outcome of an import of orbital elements, a JSON text message, to
    the interface of this computer that sent the `satellite_elements`
    message, once the file is read:

    ```json
    {"type": "satellite_elements", "imported": 3, "unlisted": 120, "older": 0, "ahead": 0, "invalid": 1}
    ```

    `imported` is how many satellites got newer elements, which every
    interface then receives with the satellites message; `unlisted`, how
    many of the file's element sets named no satellite listed, which the
    engine does not keep; `older`, how many were no newer than those kept
    or than another of the file's for the same satellite; `ahead`, how
    many were dated more than 30 days after this computer's clock, which
    the engine does not keep either, a set kept that far ahead keeping no
    newer one out; `invalid`, how
    many the file held that were not valid elements. A file that cannot
    be read, or holds no valid elements, gets an error instead.

28. A DRM station's Journaline page, a JSON text message, to one
    interface only, when it asks for one (`drm` message):

    ```json
    {"type": "drm_page", "service": 0, "id": 0, "page": {"id": 0, "kind": "menu", "title": "Main",
     "body": null, "items": [{"id": 1, "text": "First", "received": true}], "rows": [], "revision": 0}}
    {"type": "drm_page", "service": 0, "id": 2, "page": null}
    ```

    | Field | Meaning |
    | --- | --- |
    | `service`, `id` | The Journaline service and the object asked for. |
    | `page` | Null while that object has not come, or once its timeout passed. Otherwise its `kind`, TS 102 979's `menu`, `text` (a plain text message), `title` (a title alone, as a ticker) or `list`; its `title`; a plain text message's `body`, its line breaks as `\n`, else null; a menu's `items`, each the object that it opens, its text and whether that object has come; a list message's `rows`, each its columns' texts; and its `revision`, 0 to 7. |

29. A DRM slideshow's image, a JSON text message, to one interface only,
    when it asks for one (`drm` message with `slide`):

    ```json
    {"type": "drm_slide", "service": 0, "id": 3, "kind": "png", "data": "iVBORw0KGgo..."}
    {"type": "drm_slide", "service": 0, "id": null, "kind": null, "data": null}
    ```

    | Field | Meaning |
    | --- | --- |
    | `service` | The slideshow asked for. |
    | `id`, `kind` | The image's, as `drm`'s `slideshow` lists it, or null when the slideshow shows none any more. |
    | `data` | The image's bytes as the station sent them, a JPEG or PNG file of 460,800 bytes at most, in base64; null with `id`. An interface tells its kind from its first bytes, whatever `kind` says, and shows it only as a JPEG or a PNG, through an object URL of that type. |

30. An error, to one interface only, when the engine refuses a message from
    it. `command` is the message's type, or null when it is not a JSON
    object of a known type:

    ```json
    {"type": "error", "command": "source", "message": "the receiver tunes from 24 to 1766 MHz"}
    ```

What is waiting for an interface goes out in this order: the source state,
the demodulation settings, the bookmarks, the scanner state, the signals
found, the recording state, the kept scans, the SoapySDR devices, the
calibration state, the plugins state, the follow state, the storage state, the update state,
the satellites and remote access's state, each when it changed (and the preferences
at the start), then the observations, the kept scans' channels, the
recordings, the reports, the DRM pages and slides, the carrier's
measures, the driver's checks, the plugins' results, the imports' outcomes and errors, in the
order they came, then audio frames, then fine frames,
then spectrum frames. A client that reads too slowly loses its oldest
frames: the engine keeps the latest four spectrum frames, fifteen audio
frames (half a second) and two fine frames (a fifth of a second) for it and
never slows down for one client; it keeps its latest states, and up to
eight observations, kept scans' channels, recordings, reports, DRM pages and slides, carrier's
measures, driver's checks, plugins' results and errors together: one that
loses a plugin's results misses the messages they carried. When
Radiolack stops, the server closes the stream with code 1001 (going away).

## From the interface

A `source` text message changes the settings it names, among those listed in
`settable`, or switches to another kind of source; the others stay as they
are:

```json
{"type": "source", "centre_hz": 433500000}
```

| Field | Value |
| --- | --- |
| `kind` | Another kind of source, among `kinds`, alone in its message. The source in use closes, keeping its settings for when it comes back, and the engine opens the receiver used last of that kind (the first RTL-SDR plugged in, the first time; the `rtl_devices` message chooses another) with the settings saved for it, the demodulation settings included. Frames resume once the previous receiver is released. A receiver that another radio reads is refused, saying so. `soapy` is refused, with an error that says so, until a SoapySDR device was chosen once, by the `devices` message or `--soapy` (the devices message's `chosen`), and while a search for SoapySDR devices runs. |
| `address` | For an `rtl_tcp` source: the rtl_tcp server to read, as `HOST`, `PORT` or `HOST:PORT` (an IPv6 host in brackets), the missing part being `127.0.0.1` or `1234`. Another address hangs up and connects there with the same settings; the tuner is unknown until the server answers. |
| `centre_hz` | Centre frequency in Hz, within `range_hz`, rounded to the Hz. |
| `sample_rate_hz` | Sample rate in Hz. rtl_tcp takes librtlsdr's two ranges: 225001 to 300000 Hz and 900001 to 3200000 Hz; a `soapy` source the rates its device offers up to 8 MS/s, and before the device is first found any rate up to 8 MS/s, which the device then brings to the nearest it offers. Below 320000 Hz, WFM's channel rate, WFM gives no channel level and no audio. |
| `gain_db` | Tuner gain in dB, or null for automatic gain. A gain becomes the nearest in `gains_db`. |
| `ppm` | Frequency correction in parts per million, from -100 to 100, rounded to the hundredth; a whole number, as an older interface sends, is taken as it is. The receiver retunes: frames follow a moment later, as after a change of `centre_hz`; an R820T or R828D whose request stays on the same point of its grid does not, and only the label changes. |
| `hf_input` | One of `hf_inputs`. Without a `centre_hz` in the same message, the centre frequency moves to the nearest the new input reaches, as it does after a new `sample_rate_hz`. Entering or leaving direct sampling retunes: frames follow a moment later. |
| `rtl_agc` | `true` or `false`; applies while the receiver samples directly. |
| `bias_tee` | `true` or `false`. The interface asks for a second press before it sends `true`. A `soapy` device not yet opened takes it, and turns its antenna power on once it opens, or ignores it, saying so in the engine's log, if it has none. |
| `stage_gains_db` | Some of a `soapy` device's stages, by name, each to a gain in dB, which becomes the nearest the stage offers: `{"LNA": 24}`. A stage the device does not have is ignored. The overall gain is then read back. Before the device first opens, any stage, which its opening fits. |
| `antenna` | One of `antennas`; before the device first opens, any name, which its opening fits. |
| `device_settings` | Some of the device's settings, by key, each to a value its `device_setting_info` takes: `{"rfnotch_ctrl": true, "agc_setpoint": -40}`. A number becomes the nearest on its steps. A key the device does not declare is ignored. The engine writes them between two reads of the device and reads each back: a setting that the device refuses keeps its value, and `device_refusal` says why. |
| `converter` | `none`, `up`, `down` or `down_inverted`. Without a `centre_hz` in the same message, the receiver stays where it is tuned: the centre frequency on the air moves, and the VFO moves with it, so as to stay on the same signal. The change is refused when that centre frequency would be out of the new `range_hz`, or when the receiver would reach nothing on the air. Another converter, or another oscillator behind one, stops a scan (`tuned`) and an I/Q recording (`converter`), and empties the signals found, which detection finds again at their new frequencies; frames follow a moment later. |
| `converter_lo_hz` | The oscillator's frequency, from 1 Hz to 100 GHz, rounded to the Hz; as `converter` for the rest. |
| `driver_pll` | `unknown`, `truncating` or `rounding`. The label of the samples changes, and frames carry the new `centre_in_use_hz`; nothing is asked of the receiver. |
| `tuner_grid` | `true` or `false`. Off, the next centre is asked as it is, which retunes when it moves the frequency asked. |
| `dc_removal` | `true` or `false`. |

The engine applies a valid message at once and sends the new state to every
interface: the last change wins. It refuses a whole message, changing
nothing, when one of its settings is unknown, not settable or invalid, and
answers the sender with an error. It also answers with an error any text
message that is not a JSON object of a known type. Binary messages are
ignored, and messages may be up to 64 KiB.

A `demod` message changes the demodulation settings it names, the same way:

```json
{"type": "demod", "id": 12, "frequency_hz": 145500000, "mode": "NFM"}
```

| Field | Value |
| --- | --- |
| `frequency_hz` | The VFO in Hz, from 1 Hz to 100 GHz, rounded to the Hz. Outside the span it reads nothing. |
| `mode` | One of `modes`. |
| `bandwidth_hz` | From 100 to 25000 Hz, in WFM from 50000 to 250000 Hz, or in DRM 10000 Hz alone: the range of the mode that the message leaves. A new mode that the width in use does not suit, into or out of WFM or DRM, takes its width once tuned to a bookmark (NFM 10 kHz, AM 8 kHz, USB and LSB 2.7 kHz, CW 500 Hz, WFM 180 kHz, DRM 10 kHz), unless the message gives one. |
| `squelch_db` | From -160 to 0 dBFS. |
| `squelch_auto` | `true` or `false`. |
| `notch` | `true` or `false`. |
| `blanker` | `true` or `false`. |
| `drm_service` | In DRM, which the message leaves, the audio service to play, an `id` among `drm`'s `services`, or `null` for the first. Not a setting: it is never saved and goes when the VFO moves, every interface hearing the one chosen. |
| `id` | Optional: a whole number from 1 to 2^53 - 1, which the engine returns in `acknowledged`. |

The engine handles an `id` even when it refuses the changes: the sender then
receives the settings, unchanged, before the error. An interface that sends
changes faster than the settings come back, while the VFO is dragged for
instance, gives each message a higher `id` and ignores settings whose
`acknowledged` is lower than its last one: they would undo its latest change
on screen. Settings that carry its last `id` include every change before it,
from any interface. A refused `id`, which is not such a number, refuses the
whole message.

A `bookmark` message adds, changes or removes one bookmark:

```json
{"type": "bookmark", "action": "add", "frequency_hz": 145500000, "name": "FM calling", "mode": "NFM", "scan": true}
{"type": "bookmark", "action": "change", "id": 2, "name": "Calling"}
{"type": "bookmark", "action": "change", "ids": [2, 5, 7], "category": 1}
{"type": "bookmark", "action": "remove", "id": 2}
{"type": "bookmark", "action": "add_category", "name": "Local"}
{"type": "bookmark", "action": "rename_category", "id": 1, "name": "Local repeaters"}
{"type": "bookmark", "action": "remove_category", "id": 1}
```

`add` needs `frequency_hz`, `name` and `mode`; `scan` is true unless given,
and `category` null. `change` names a bookmark by its `id` and sets the
fields it gives; with `ids`, a list of 1 to 2000 bookmark ids, each named
once, it sets `category`, `scan` or both, and nothing else, on all of them
at once. `remove` takes only the `id`. `add_category` makes a category
with its `name`, `rename_category` gives the category `id` a new `name`,
and `remove_category` removes the category `id`, whose bookmarks become
uncategorized. The fields take the values listed under the
bookmarks message: the frequency is rounded to the Hz, and a name loses its
spaces at both ends and keeps single spaces between words. The engine
refuses the whole message, changing nothing, when a field is missing,
unknown or invalid, when the `id` is unknown (another interface may have
removed the bookmark), a `category` that names no category, a category's
name that another has, ignoring case, or when there are already 2000
bookmarks or 100 categories. Otherwise every interface receives the
bookmarks.

A `band_plan` message chooses the band plan in use, for every interface:

```json
{"type": "band_plan", "plan": "europe"}
```

`plan` is the `id` of one of the hello's `band_plans`. The engine refuses
another field or plan, changing nothing; otherwise it saves the choice,
and every interface receives the band plan message, then the signals
found, on the new plan's channels. Choosing the plan in use changes
nothing. Remote clients may choose it. An engine older than the choice of
plan refuses the message as one of an unknown type: an interface sends it
only for a plan that the hello lists.

An `antenna_position` message sets the antenna's position, for every
interface, or forgets it:

```json
{"type": "antenna_position", "latitude": 48.85837, "longitude": 2.29448}
```

Both fields are required: numbers of degrees, the latitude from -90 to
90 and the longitude from -180 to 180, or both null to forget the
position. The engine refuses another field or value, and a remote
device's message, changing nothing; otherwise it rounds them to five
decimals, saves them and every interface receives the antenna position
message. Setting the position in use changes nothing.

An `entity_names` message gives a plugin's entity a name, or forgets it,
for every interface:

```json
{"type": "entity_names", "plugin": "ism", "key": "Nexus-TH ch 3", "name": "Garden"}
```

The three fields are required: `plugin`, the `id` of a plugin whose
`names` the hello says true; `key`, the entity's `name_key` field, 1 to
120 printable characters; and `name`, a text of 40 characters at most
without control characters, its outer spaces removed, "" forgetting the
name. The engine refuses another field or value, changing nothing;
otherwise it saves the names and every interface receives the entity
names message. Remote clients may name entities, as they name devices.
Giving the name in use changes nothing. An engine older than the names
refuses the message as one of an unknown type.

A `lora_keys` message adds, replaces or removes a key typed for LoRa,
one at a time, from this computer's interfaces alone (plugins.md, LoRa's
keys):

```json
{"type": "lora_keys", "add": {"kind": "meshtastic", "name": "Boats", "key": "AQ=="}}
{"type": "lora_keys", "replace": 1, "with": {"kind": "meshtastic", "name": "Boats", "key": "AQ=="}}
{"type": "lora_keys", "add": {"kind": "lorawan_session", "name": "Tide gauge", "address": "0BADF00D",
                              "network_key": "000102030405060708090A0B0C0D0E0F",
                              "application_key": "101112131415161718191A1B1C1D1E1F"}}
{"type": "lora_keys", "remove": 1}
```

`name` is the channel's as its application shows it, 1 to 32 printable
characters, no two keys with the same; `key`, 16 or 32 bytes in base64 or
in hexadecimal, or Meshtastic's short form of one byte in base64, `AQ==`
in the examples, which stands for its published key. A LoRaWAN device's
`name` is the user's own; its `address`, 8 hexadecimal digits,
`network_key`, its NwkSKey, and `application_key`, its AppSKey, 32 each,
are written most significant byte first, alone or between spaces, colons
or dashes. The kind `lorawan_join` gives instead the device's `dev_eui`,
16 hexadecimal digits, and its `app_key`, 32, with its `name`. The engine
refuses
any other field or value, and more than 50 keys, without repeating what
was typed, changing nothing; otherwise it saves them, reads the packets
that follow with them, and every interface receives the LoRa keys
message.

A `schedule` message ticks a satellite to receive automatically,
changes or unticks it, or skips or schedules one of its passes, for
every interface, remote ones included, one at a time (plugins.md,
Scheduling):

```json
{"type": "schedule", "auto": {"number": 59051, "radio": 1, "min_elevation_deg": 20}}
{"type": "schedule", "auto": {"number": 25544, "radio": 2, "frequency_hz": 145800000, "record_audio": true}}
{"type": "schedule", "untick": 25544}
{"type": "schedule", "pass": {"number": 59051, "rise_s": 1796567400.2, "on": false}}
```

`auto` names a listed satellite and the radio whose receiver its passes
take, required when it is not ticked yet; `min_elevation_deg`, from 0 to
80, 20 by default; `frequency_hz`, one of its downlinks that Follow
takes, or, for an imaging satellite, one of its LRPT downlinks, or null
for the default; for a satellite without images, `record_audio`, false by
default; a field left out keeps its value. The
receiver is kept as the radios' list names it, so that the satellite
stays with it when its radio is removed and added again. `untick`
forgets the satellite and its passes skipped or added, a pass under way
giving its receiver back. `pass` skips (`on` false) or schedules (`on`
true) the pass of a ticked satellite whose rise lies within ten minutes
of `rise_s`, one below the minimum included, until its set; a pass under
way skipped gives its receiver back at once, and one scheduled again is
taken anew, as is one that its receiver missed at its rise. One skipped
for an overlap, scheduled so, takes the receiver once the pass that holds
it has set (`takes_s`). The engine refuses another field or
value, an unlisted satellite, a downlink that is none of those, an
imaging satellite's audio, a pass that it does not know, that has set or that sets before the one
that holds its receiver, and more than 20
satellites, saying why, changing nothing; otherwise it saves them with
the settings and every interface receives the schedule. A pass that
rises takes its receiver whatever it does: a scan stops (the scanner
state's `stopped` `pass`), a recording stops and is kept (the recording
state's `stopped` reason `pass`), Follow by hand ends (`ended` `pass`),
and a plugin that held the receiver waits, its state's `why` naming the
pass, until the set gives it back. An engine older than the schedule
refuses the message as one of an unknown type.

A `satellite` message adds, changes or removes one of the user's
satellites, for every interface:

```json
{"type": "satellite", "action": "add", "number": 90001, "name": "Test sat", "frequencies": [
  {"frequency_hz": 436500000, "direction": "downlink", "mode": "NFM", "use": "repeater"},
  {"frequency_hz": 145850000, "direction": "uplink", "mode": "NFM", "use": "repeater", "tone_hz": 67}]}
{"type": "satellite", "action": "change", "number": 90001, "name": "Renamed"}
{"type": "satellite", "action": "remove", "number": 90001}
```

`add` needs `number`, `name` and `frequencies`, with the values listed
under the satellites message, `tone_hz` and `path` being optional; a
number that a shipped satellite carries makes the user's replace it.
`change` names one of the user's satellites by its `number` and sets its
`name`, its `frequencies` or both. `remove` takes the `number` alone, and
brings back the shipped satellite that it replaced, if any. A name loses
its spaces at both ends and keeps single spaces between words; a tone is
rounded to the tenth of a Hz. The engine refuses the whole message,
changing nothing, when a field is missing, unknown or invalid, when the
number is already one of the user's (`add`) or is not (`change`,
`remove`), when a frequency appears twice, a tone is given to a
downlink or a path to anything but APRS's uplink, or when the user
already has 50 satellites. Otherwise it saves them, forgets the elements
of a satellite no longer listed, and every interface receives the
satellites message. Remote clients may send it.

A `satellite_elements` message imports the satellites' orbital elements
from a file, or turns CelesTrak's option on or off, for every interface:

```json
{"type": "satellite_elements", "path": "~/Downloads/amateur.json"}
{"type": "satellite_elements", "celestrak": true}
```

It takes one field. `path` is the file's full path, `~` standing for the
home folder, 4096 characters at most, which the engine reads in a worker
thread, 16 MiB at most: OMM in JSON, as CelesTrak's `FORMAT=json` writes
it, an array of objects or one object, their values numbers or numbers
written as text; OMM in XML, CCSDS's NDM/XML, as CelesTrak's
`FORMAT=xml` writes it, a document type refused; or two-line elements,
each pair with its checksums, a name line before it or not. The engine
keeps the latest of each listed satellite's sets, unless it already has
newer elements, saves them, and the interface that sent the message gets
the import's outcome (above), every interface the satellites message when
any satellite got newer elements; a file that cannot be read, or holds
no valid elements, gets an error naming why. `celestrak`, `true` or
`false`, sets the option, which the engine saves and every interface
learns with the satellites message; setting the option in use changes
nothing. While the option is on and the satellites' plugin runs or waits
on a radio, the engine fetches the listed satellites' elements from
CelesTrak at most once a day (the satellites message's `celestrak_s`),
one request per satellite, and keeps the latest of each with the source
`celestrak`, a set dated more than 30 days after this computer's clock
left out, as an import leaves it out, which `celestrak_problem` says.
The engine refuses another field, value or a relative path, changing
nothing, and a remote device's message.

A `follow` message starts or stops Follow on the radio that the
interface shows, or changes its offset (plugins.md, Where the
satellites' plugin stands), for every interface, remote ones included:

```json
{"type": "follow", "number": 25544, "frequency_hz": 145800000, "offset_hz": 0}
{"type": "follow", "offset_hz": 600}
{"type": "follow", "number": null}
```

`number` names a listed satellite, which the satellites' plugin must
run on that radio to follow; `frequency_hz`, optional, one of its
downlinks, by default the first by its use, voice, then the repeater,
APRS, SSTV, a beacon and telemetry, the satellite's order among those
of one use; `offset_hz`, optional,
within ±50 kHz, 0 by default. The satellite must be up, or rise within
five minutes, above the plugin's minimum elevation, with its orbital
elements and the antenna's position known. The VFO then takes the
downlink's mode and stands on it plus its Doppler and the offset, moved
ten times a second until the pass sets; the receiver tunes once, the
downlink a quarter of the sample rate above its centre, when the
downlink and its greatest Doppler would not lie within the span, unless
it does not tune or a plugin holds it. `offset_hz` alone changes the
offset of the Follow under way, `number` null stops it. Every channel
that a plugin takes on one of the satellite's downlinks, such as APRS's
on 145.825 MHz, follows that downlink's own Doppler. While a pass of the
schedule holds the receiver, its Follow alone runs: once stopped or
ended, its satellite, and no other, may be followed again until the
pass's set, whatever the minimum elevation, on the pass's downlink by
default, the receiver tuning if another asks for it; an imaging pass has
no Follow (2026-12-24, without a new version: an older engine refuses it,
naming the pass). Tuning the VFO
another way, a typed frequency, a bookmark or the band plan, a scan,
or a receiver that moves for another reason ends Follow (the follow
state's `ended`); the mode and the filter do not. The engine refuses
another field, a satellite that it cannot follow, saying why, and a
start whose downlink lies outside the span of a receiver that does not
tune or that a plugin holds, changing nothing.

A `transmit` message would change the station's settings (call sign,
bands, power) or a plugin's transmit functions' settings
(docs/design/outputs-and-transmit.md, Settings):

```json
{"type": "transmit", "station": {"call_sign": "QX0ST"}}
```

Radiolack does not transmit: the engine refuses every one, whatever
its fields, with "Radiolack does not transmit" from this computer's
interfaces and as any local command from a remote device, changing
nothing. The settings keep their defaults, empty, none and the lowest,
and the store neither reads nor writes them.

A `voice` message would change the VFO's voice's settings, the fields
of the hello's `voice.settings`:

```json
{"type": "voice", "shift": "typed", "shift_hz": -600000, "tone_hz": 88.5}
```

Radiolack does not transmit: the engine refuses every one, whatever
its fields, from this computer and from remote devices alike, with
"Radiolack does not transmit", changing nothing; the settings keep
their defaults, and the store neither reads nor writes them. The
identification's settings would come in a `transmit` message's
`identification`, refused likewise.

A `ptt` message is TX pressed (`"on": true`) or released (`"on":
false`) on the VFO of the radio shown, from any interface; `burst`,
true, is the Voice card's 1750 Hz button:

```json
{"type": "ptt", "on": true}
```

A press is a request to transmit, which the engine refuses, from this
computer and from remote devices alike, with "Radiolack does not
transmit", counting it and logging it at most once a minute as "the
VFO: the voice's TX sent N frames to transmit". A release changes
nothing and gets no answer. `on` and `burst` that are not true or false
are refused with "TX is pressed or released: true or false", another
field with "unknown ptt field: …". An engine older than the voice
refuses both messages as ones of an unknown type: an interface sends
them only while the hello's `transmit` is true.

The voice's audio, a binary message from an interface, would carry the
microphone's audio while TX is pressed, every 20 ms: an 8-byte
little-endian header followed by 16-bit samples:

| Offset | Type | Field |
| --- | --- | --- |
| 0 | uint8 | kind: 4, the voice's audio |
| 1 | uint8 | format version: 1 |
| 2 | uint16 | reserved, 0 |
| 4 | uint32 | position of the first sample, counted at 12 kHz, wrapping at 2^32 |
| 8 | int16[] | mono samples at 12 kHz, full scale 32767 |

Radiolack does not transmit: the engine drops every one, counting it
and logging it at most once a minute as "the VFO: the voice's audio
sent N frames to transmit", never keeping nor writing it, and answers
none. It ignores a binary message of another kind. An interface sends
none while the hello's `transmit` is false, and its page never asks for
the microphone then.

A `map_tiles` message chooses a map's background, for every interface:

```json
{"type": "map_tiles", "plugin": "aprs", "source": "custom", "custom_url": "https://tiles.example/{z}/{y}/{x}",
 "custom_attribution": "Tiles from Example"}
```

`source`, required, is `none`, `osm`, `satellite`, `custom` or `file`, which the map
of `plugin` then shows, the id of a plugin whose `views` hold `map`; or
every map without `plugin`, as an older interface asks. `custom_url` and
`custom_attribution`, together or not at all, replace the custom server
kept, whatever the source: the address an `http` or `https` one naming a
host, 2048 characters at most, holding `{z}`, `{x}` and `{y}`, outside
its host, and no other placeholder, nor any space or control character;
the attribution one line of 1 to 200 characters. `custom` without them
takes the server kept, and needs one. `file` replaces the tile file
kept, a full path, `~` standing for the home folder, 4096 characters at
most; `file` as the source without it takes the file kept, and needs
one. The engine refuses another field or value, and a remote device's
message, changing nothing; otherwise it saves the background and every
interface receives the map tiles message. Choosing the background in
use changes nothing. A file given, or chosen again for a map that did
not show it, while a map shows it, is read first, in a
worker thread: an MBTiles file whose `metadata` and `tiles` tables can
be read, holding PNG, JPEG or WebP tiles within zooms 0 to 19, a
`format` of `pbf` refused as vector tiles. The interface that asked then
gets an `error` message naming the problem, the background unchanged,
or every interface the map tiles message, that interface even when
nothing changed; a choice made meanwhile wins over the file read.

The map tiles are fetched by HTTP, on the loopback server and on remote
access's: `GET /tiles/<key>/<z>/<x>/<y>` answers the tile of a
background that a map shows, `key` its key, `z` a zoom from 0 to 19, `x` and `y`
its column and row from 0 to 2^z - 1, as a PNG, JPEG or WebP image of
that type, with `Cache-Control: no-store`; the engine fetches it from its
server through its cache, or reads it from the tile file, its row
counted from the south there as MBTiles does (tiles.py). It answers 404
offline, for another key, a tile outside the world, outside a file's
or the satellite's zooms, or that the file lacks, 502 when neither the server nor the cache
gives the tile, or the file cannot be read, 403 when another site's
page asks for it (`Sec-Fetch-Site` neither `same-origin` nor `none`),
never fetched for it, and 405 for `HEAD`. One
map's choice keeps the tiles of the others' backgrounds served. Remote access answers paired
devices alone: 403 for the others.

The plugins' images are fetched by HTTP too, on the loopback server and
on remote access's: `GET /plugin-images/<radio>/<plugin>/<number>/<view>`
answers a PNG file of the image `number` that the plugin of the radio
`radio` keeps, `view` being `image`, its first view whatever its name,
another of its `views`, `overlay` or `thumbnail`, as `image/png`, with
`Cache-Control: no-store` and `X-Content-Type-Options: nosniff`. It
answers 404, saying nothing more, for a radio, a plugin, an image or a
view that there is not, 403 when another site's page asks for it
(`Sec-Fetch-Site` neither `same-origin` nor `none`) and 405 for `HEAD`.
The engine sends the file part by part from the only copy that it keeps:
two images at once to one device, or to this computer, six at once in all,
and eight more of a device's may wait for their turn, the next answered
503. To a device it sends little ahead of what the device acknowledged,
so that the stream's sound goes on over a slow link. The file ends short,
its connection closed, when the image leaves meanwhile, when the client
takes nothing for 20 s, or when remote access turns off or the device is
forgotten; an interface that closes the connection ends it at once.
Remote access answers paired devices alone: 403 for the others.

A `scanner` message changes the signal detection, the memory scan or the
range scan (the sweep), the same for every interface:

```json
{"type": "scanner", "detection": false}
{"type": "scanner", "threshold_db": 18}
{"type": "scanner", "resume_s": 4}
{"type": "scanner", "listen_s": 20}
{"type": "scanner", "sweep_low_hz": 1240000000, "sweep_high_hz": 1300000000}
{"type": "scanner", "sweep_window_s": 1}
{"type": "scanner", "sweep_listen": true, "sweep_passes": 3}
{"type": "scanner", "ignore": 144800000}
{"type": "scanner", "restore": true}
{"type": "scanner", "scan": "memory"}
{"type": "scanner", "scan": "sweep"}
{"type": "scanner", "scan": "sweep", "name": "2 m repeaters"}
{"type": "scanner", "scan": "signals"}
{"type": "scanner", "scan": null}
```

| Field | Value |
| --- | --- |
| `detection` | `true` or `false`. Turning detection off empties the list of the signals found and stops a listening sweep. |
| `threshold_db` | A number from 6 to 50. |
| `resume_s` | A number from 0 to 8. |
| `listen_s` | A number from 2 to 60. |
| `sweep_low_hz`, `sweep_high_hz` | Frequencies from 1 Hz to 100 GHz, rounded to the Hz, the lowest below the highest once the message applies: one may come without the other. A new range starts a running sweep again from its first window. |
| `sweep_window_s` | A number from 0.25 to 2. A running sweep takes it at once. |
| `sweep_listen` | `true` or `false`. A running sweep takes it at once: turned off while it listens, it goes on to the next window. |
| `sweep_passes` | A whole number from 1 to 99, or null for endless. A running sweep takes it at once, the passes done counting: it stops at the end of a pass once they reach it. |
| `ignore` | A frequency from 1 Hz to 100 GHz, rounded to the Hz: the signals within 1.5 kHz of it, or within a quarter of their width, and those that show on its channel (`ignored_hz`), leave the list and are not listed again. A frequency within 1.5 kHz of one already ignored adds none. |
| `restore` | `true`: no frequency is ignored any more. The signals left out come back once found again. |
| `scan` | `memory` starts the memory scan, `sweep` the sweep with its saved settings, `signals` the sweep over the current window, listening, without end (above), unless it runs, stopping the scan that runs; null stops the scan that runs, if any. |
| `name` | With `scan` value `sweep` or `signals` alone: the name the sweep that starts is kept under (the kept scans, above), 60 characters at most, on one line, with no control character; an empty one, or none, gives its range and start. |

`detection`, `threshold_db`, `resume_s`, `listen_s`, `sweep_low_hz`,
`sweep_high_hz`, `sweep_window_s`, `sweep_listen` and `sweep_passes` may come together; `ignore`, `restore` and `scan`
come alone in their message, `scan` with `name` at most. The engine refuses the whole message,
changing nothing, when it has no setting, an unknown or invalid one, a new
frequency to ignore while 200 are ignored already, the memory scan to start
while it would watch no bookmark (`memory.watched` is empty), the sweep
to start over the current window (`signals`), or with `sweep_listen`,
while detection is off, `sweep_listen` turned on while a
sweep runs and detection is off, the sweep to start with a source that does
not tune and a range wider than its span, or the sweep to start or
a running sweep's new range when the receiver cannot tune to every window
of the range (its `range_hz`). Otherwise every interface receives the
scanner state, and the signals found at once if they changed.

A `scans` message asks for a kept scan's channels, or renames or deletes
kept scans for every interface:

```json
{"type": "scans", "get": 2}
{"type": "scans", "rename": 2, "name": "2 m repeaters"}
{"type": "scans", "delete": 2}
{"type": "scans", "clear_all": true}
```

| Field | Value |
| --- | --- |
| `get` | A kept scan's `id`: the engine answers the sender alone with that scan and its channels. |
| `rename` | A kept scan's `id`, with `name`, its new name: 60 characters at most, on one line, with no control character, and not empty. |
| `delete` | A kept scan's `id`, not the running one's: it is forgotten. |
| `clear_all` | `true`: every kept scan but the running one is forgotten. |

`get`, `rename` with `name`, `delete` and `clear_all` come alone in their
message. The engine refuses the whole message, changing nothing, when it
has an unknown or invalid field, or names a scan it does not keep. After a
rename or a deletion, every interface receives the kept scans.

An `observations` message asks for the observations, or forgets some of
them for every interface:

```json
{"type": "observations"}
{"type": "observations", "clear": 145500000}
{"type": "observations", "clear_all": true}
```

| Field | Value |
| --- | --- |
| `clear` | A frequency from 1 Hz to 100 GHz: the channel nearest to it, within 1.5 kHz, is forgotten; none is when no channel lies that close. |
| `clear_all` | `true`: every channel is forgotten. |

`clear` and `clear_all` come alone in their message. The engine refuses
the whole message, changing nothing, when it has an unknown or invalid
field. Otherwise it answers the sender alone with the observations, after
the change if any: the other interfaces see it when they next ask.

A `recording` message starts or stops a recording, the same for every
interface, or chooses the recordings folder, one setting at a time:

```json
{"type": "recording", "audio": true}
{"type": "recording", "audio": false}
{"type": "recording", "iq": true}
{"type": "recording", "folder": "~/Music/Radiolack"}
{"type": "recording", "folder": null}
```

| Field | Value |
| --- | --- |
| `audio` | `true` starts recording the audio, unless an audio recording runs; `false` stops the audio recording that runs, if any: its file is complete a moment later. |
| `iq` | `true` starts recording the receiver's raw I/Q, unless an I/Q recording runs; `false` stops the I/Q recording that runs, if any: its files are complete a moment later. |
| `folder` | The folder that the recordings go to from now on, a full path, `~` standing for the home folder, up to 4096 characters; null or an empty text for the default folder. Only while nothing records. The engine checks, in the background, that the folder exists and that it may write into it, then saves it with its settings: this computer's interfaces receive the recording state, or the sender an error. Recordings made before stay where they are. |

The engine refuses a message without a setting or with more than one, an
unknown or invalid setting, a recording on the simulated band ("the
simulated band is not recorded"), an I/Q recording from a source without
raw samples, a recording or a folder when it has no recordings folder
("this Radiolack does not record"), and a folder while a recording runs;
it answers the sender with an error. A recording that
cannot go on, such as with less than 2 GiB free, starts and stops at once:
the recording state's `stopped` says why.

A `recordings` message asks for the recordings, or deletes one:

```json
{"type": "recordings"}
{"type": "recordings", "delete": "2026-11-14_15-30-45Z_145.500000MHz_NFM.wav"}
```

`delete` takes a recording as the list names it, named as the engine names
them, but not a recording that runs: a WAV file, or an I/Q recording's data
file, whose metadata goes first. The engine refuses the whole message,
changing nothing, when it has an unknown or invalid field. Otherwise it
deletes the file in the background, when it is a regular file, and answers
the sender alone with the recordings, after the deletion: an error comes
first when the file could not be deleted, and a file already gone is no
error. The other interfaces see the change when they next ask.

Recordings are downloaded by HTTP, on the loopback server and on remote
access's: `GET /recordings/<file>` answers a recording of the list, or an
I/Q recording's metadata, which the engine names so, a regular file that is
not one of a recording that runs, as an attachment with its length, of
type `audio/wav` for a WAV file, `text/plain; charset=utf-8` for a
journal and `application/octet-stream` for SigMF's files, which a browser then saves under their own name, and
`Cache-Control: no-store`, `X-Content-Type-Options: nosniff` and
`Referrer-Policy: no-referrer`. It answers 404 for any other name, a link
included, 403 for a recording that cannot be read, and 405 for `HEAD`.
The loopback server answers requests addressed to it alone (`Host`), as for
the interface's files; remote access, paired devices alone: 403 for the
others.

A `preferences` message gives the engine this interface's preferences,
which replace the ones it kept for this computer's interfaces, or for the
remote client's device:

```json
{"type": "preferences", "values": {"palette": "gray", "volume": 70, "showPlan": true}}
```

The engine saves them and sends them to the interfaces of the same
computer or device that connect later; open interfaces receive nothing, so
each keeps its own. It refuses values that do not fit the preferences
message, and those of a device forgotten meanwhile.

An `update` message asks the engine to check for a newer Radiolack now, or
turns its check at start on or off, for the next starts:

```json
{"type": "update", "check": true}
{"type": "update", "check_at_start": false}
```

The engine starts a check unless one is running, saves the check at start
with its settings, and this computer's interfaces receive the update state
as it changes. It refuses other fields, and values other than true or false.

A `report` message asks the engine for a problem report, which comes to the
sender alone, with what the interface tells of itself, if it does:

```json
{"type": "report", "page": "Mozilla/5.0 (X11; Linux x86_64) ...; WebGL2 views; 1280x800 at 1x; audio since load: ran dry 2, 0.0 s dropped by the engine, 0.0 s skipped"}
```

`page`, a line of text of 300 characters at most, goes into the report as
it is. The engine refuses other fields and another `page`, and the message
of a remote client. Radiolack's interface tells its web engine, whether its
views draw, its window's size and the audio it lost since it loaded, last,
shortening the web engine's name to keep the rest within the limit.

A `carrier` message asks the engine to measure the carrier at the VFO,
which comes to the sender alone (the carrier's measure, above):

```json
{"type": "carrier", "action": "measure", "id": 12}
```

```json
{"type": "carrier", "action": "identify", "id": 3}
```

`action` is `measure`, or `identify`, which asks for the driver's check
on the carrier at the VFO (the driver's check, above) instead; `id`,
optional, a whole number from 1 to 2⁵³ − 1, which the measure or the check
repeats. An interface that asks again before its measure comes waits for
the same one, which carries its new id; likewise for a check. The engine
refuses other fields and values.

A `drm` message asks for a Journaline page of the DRM station at the VFO,
which comes to the sender alone (a DRM station's Journaline page, above),
or with `slide` for the image that one of its slideshows shows (a DRM
slideshow's image, above):

```json
{"type": "drm", "service": 0, "page": 0}
{"type": "drm", "service": 0, "slide": true}
```

`service` is a Journaline service's short id among those that the
demodulation state's `drm` lists in `journaline`, and `page` the object
asked for, 0 to 65535: its `entry` first, then those that a menu's
`items` name. The engine refuses other fields and values, outside DRM,
and for a service that `journaline` does not list. With `slide`, which
is `true`, alone beside `service`, `service` is a slideshow's short id
among those that `drm`'s `slideshow` lists with an `id`, and the engine refuses it
otherwise likewise. Remote clients may ask. An engine older than
2026-12-11's Journaline refuses the message as one of an unknown type:
an interface sends it only when `journaline` lists a service, or with
`slide` when `slideshow` lists one, which an engine older than the
slideshow never does.

A `calibration` message starts the automatic calibration, or stops the
one that runs, for every interface (the calibration state, above):

```json
{"type": "calibration", "action": "start"}
{"type": "calibration", "action": "stop"}
```

`action` is `start` or `stop`. Starting while a calibration runs, or
stopping while none does, changes nothing. The engine refuses other
fields and values, and refuses to start, with an error that says why, on
a source without a frequency correction or that does not tune, behind a
converter, while a recording runs, and when no standard-frequency
station lies within the receiver's reach. Remote clients may start and
stop it. An engine older than the automatic calibration refuses the
message as one of an unknown type: an interface sends it only when the
hello lists `calibration` among its `measures`.

A `plugin` message starts or stops a plugin of the radio that the
interface shows, changes its settings, or chooses the plugins whose
results the interface follows (the plugins state and a plugin's results,
above):

```json
{"type": "plugin", "id": "adsb", "run": true}
{"type": "plugin", "id": "adsb", "settings": {"correct": false}}
{"type": "plugin", "id": "adsb", "settings": {"correct": true}, "run": true}
{"type": "plugin", "id": "adsb", "reserve": true}
{"type": "plugin", "id": "adsb", "reserve": false}
{"type": "plugin", "id": "aprs", "journal": true}
{"type": "plugin", "id": "aprs", "run": true, "journal": true}
{"type": "plugin", "id": "ais", "run": true, "recording": "2026-12-19_10-00-00Z_162.000000MHz_2.400000MSps.sigmf-data"}
{"type": "plugin", "id": "ais", "channel_iq": true}
{"type": "plugin", "id": "adsb", "outputs": {"beast": {"on": true}}}
{"type": "plugin", "id": "adsb", "outputs": {"avr": {"on": true, "port": 40002}}}
{"type": "plugin", "id": "sstv", "image": 3}
{"type": "plugin", "id": "sstv", "save": 3}
{"type": "plugin", "id": "fax", "adjust": {"key": "120412", "shift": -120, "slant_ppm": -57.5}}
{"type": "plugin", "results": ["adsb"]}
```

`id` names a plugin that the hello lists. `run`, true or false, starts
or stops it; starting one that runs or waits, or stopping one that is
off, changes nothing, and one stopped by an error starts again.
`settings` changes the settings it names, each checked as the hello
describes it, which a plugin that runs takes from its next block; they
apply before `run`. `reserve`, true, reserves the radio's receiver for a
plugin that the hello says `reserves`, starting it if off: the engine
tunes the receiver to the plugin's centre frequency at the first of the
plugin's rates that the receiver takes, and brings the VFO a quarter of
the span above the centre when it lies outside, or refuses, naming the
plugin and saying why, changing nothing: a receiver that does not tune,
none of the rates or the frequency within its reach, a scan, a
calibration or a check of the driver's computation that runs, an I/Q
recording at another sample rate, another plugin holding the receiver.
Reserving the receiver that the plugin holds changes nothing; `run`
false with `reserve` true is refused. While a plugin holds the receiver,
the engine refuses, from every interface, remote devices included, and
with an error that names the plugin ("the receiver is reserved for
ADS-B"): a `source` message that changes anything but the gains, the
antenna power, the antenna, the correction, the device's settings or the
DC removal; a `demod` message that tunes the VFO outside the span; a
`scanner` message that starts a scan; a `calibration` message that
starts one; a `carrier` message that checks the driver's computation;
an `rtl_devices` message's `choose`; a `devices` message's `choose` or
`args`. The holder's own settings that tune it elsewhere move the
receiver in place, still reserved, its home that of the reservation's
start; one that the receiver refuses changes nothing and is refused,
"ADS-B cannot reserve the receiver: …". The
audio and I/Q recordings go on and start as usual. `reserve` false
releases the receiver, the plugin running on; stopping the plugin, by
`run` false or after an error, releases it too, as do removing the radio
and closing the engine. Released, the receiver comes back to the centre
frequency and sample rate it had, and the VFO to its frequency, as after
a scan; meanwhile the settings saved for the receiver are those of the
reservation's start. A receiver that goes away while reserved is a
waiting state, which holds the reservation. `journal`, true or false,
starts or stops saving the plugin's journal into the recordings folder,
one file per saving named after its start and the plugin
(`2026-12-06_14-30-00Z_aprs.txt`), a line per frame decoded from then
on in the format that the hello's `journal` names: its UTC time to the
millisecond, a space and the frame, or, for `JSON` and `NMEA`, the line
alone with its time inside, a JSON object in a `.jsonl` file (the ISM
sensors') or NMEA sentences led by their tag block in a `.nmea` file
(AIS's); any client's, remote devices'
included, as for the recordings. The engine refuses it, changing
nothing, for a plugin whose `journal` is null, one that neither runs,
waits nor starts with the same message ("APRS does not run: start it to
save its journal"), on the simulated band ("the simulated band is not
recorded") and without a recordings folder. Saving a journal that is
saved, or stopping one that is not, changes nothing. The journal stops
when an interface stops it, when its plugin stops, by `run` false or
after an error, when its radio goes or the engine closes, and by itself
on the simulated band and as a recording does on the disk (the plugins
state's `journal_stopped`). While one is saved, the recordings folder
may not change, as while a recording runs, and the radios message's
`recording` says `journal`. `recording`, with `run` true, starts the
plugin on an I/Q recording of the recordings folder, named by its data
file as the recordings list names it, in place of its radio's samples
(plugins.md, Inputs): the engine reads it as fast as the decoder takes
it, each stretch with its centre frequency and each block at its time,
on which the plugin's entities age, the receiver neither read for it
nor reserved; a plugin whose settings choose the VFO's channel or audio
takes its channel for that run alone, which the plugins state's `input`,
`channel` or `channels` and `frequency_hz` say meanwhile, its `settings`
staying the user's. Read whole, the plugin
stops, `why` saying so, its results kept until it starts again; `run`
false stops it before. The engine refuses it, changing nothing, from a
remote device ("a recording is decoded from this computer alone"), with
`reserve` or without `run` true, for a plugin that runs or waits ("ADS-B
runs: stop it to decode a recording"), that takes the VFO's audio or no
samples, for a file that is not an I/Q recording of the folder or does
not read, saying why, at a rate that the plugin does not take, and for
a recording that holds the plugin's channel or frequency nowhere ("the
recording does not hold AIS's channel, 162.000 MHz"), or none of
its channels, for a `channels` plugin, which decodes those that the
recording holds ("the recording holds none of FT8, FT4 and WSPR's
channels"). Its journal
may be saved meanwhile, each line at its frame's time. `channel_iq`,
true or false, starts or stops recording the plugin's channel into the
recordings folder as an I/Q recording, its samples as the plugin's
channel filter gives them, in `cf32_le`, at that filter's rate, named
after its start, the channel's frequency and that rate
(`2026-12-19_10-00-00Z_162.000000MHz_0.144000MSps.sigmf-data`): a
channel that follows a satellite's Doppler is labelled with its own
frequency, the Doppler that it followed noted beside, in annotations
of Radiolack's namespace, `radiolack:doppler_hz`, once a second at
most while it changes. Any client's, remote devices' included, as for
the journal. A `channels` plugin records none of its channels, refused
("FT8, FT4 and WSPR takes several channels: none is recorded alone"). A plugin may start and stop it itself, as Meteor-M's Keep
the pass's I/Q does from a pass's rise to its set; when the engine
refuses it, the plugins state's `channel_iq_stopped` says `refused`
with the refusal as its `detail`, and the plugin decodes on. The engine refuses it, changing nothing, for a plugin that
takes no channel, its own or the VFO's ("ADS-B takes no channel: it
decodes the receiver's samples"), one that neither runs, waits nor starts with the
same message, one that decodes a recording, on the simulated band and
without a recordings folder. It stops as the journal does, and by
itself when the channel's rate changes (the plugins state's
`channel_iq_stopped`); while one runs, the recordings folder may not
change and the radios message's `recording` says `channel`. The
recordings list shows it as any I/Q recording. `outputs` turns on or off, or moves, the
local outputs that it names, each by the hello's `name`, with `on`, true
or false, and `port`, a whole number from 1 to 65535, or 0 for any free
port, and saves them with the radio: an output that is on listens on
127.0.0.1 alone while its plugin runs or waits, whatever started it, and
a port that another program holds leaves the output off, with its
`why`, the plugin decoding on. Only this computer's interfaces may send
it: the engine refuses it from a remote device ("a plugin's local
outputs are changed on this computer alone"), changing nothing.
`image`, alone with `id`, asks for one of the images that the plugin's
results list, by its `number`, with `view`, one of the image's `views`,
`overlay`, its lines, for an image whose `overlay_bytes` is above 0,
`thumbnail`, for one whose `thumbnail_bytes` is, `mesh`, its mesh alone,
for one whose `mesh` is true, `image`, the first,
or the first when absent, which comes to this interface alone, as
the `plugin_image` message, above; `save`, alone with `id`, saves one
into the recordings folder as a PNG file named after its start, the
plugin and its label (`2026-12-08_14-30-00Z_sstv_pd120.png`), readable by
the user alone, which the recordings list, downloads and deletes as it
does the recordings; any client's, remote devices' included, as for the
recordings (protocol 9). The engine refuses both, changing nothing, for
an image that the plugin no longer keeps ("SSTV no longer keeps that
image"), and `save` on the simulated band ("the simulated band is not
recorded") and without a recordings folder; saving an image saved, or
being saved, changes nothing. The file is written in the background:
its results then say `saved`, or, when less than 2 GiB would stay free
on the folder's disk or the disk fails, the plugins state's
`image_problem` says why and the interface that asked receives an error
("not saved: less than 2 GiB would stay free on its disk"). While the
plugin's setting that saves each image is on (SSTV's Save every image),
each image is saved as it ends, within a second, the plugins state's
`image_problem` saying why one was not.
`adjust`, alone with `id`, corrects by hand one of the images of a plugin
that allows it, a weather chart (the weather fax's Shift and
Straighten), being received or ended, for every interface: `key`, the
image's, `shift`, the pixels by which its lines move to the right, a
whole number, 8192 at most either way, and `slant_ppm`, the parts per
million of a line by which each line leans to the right against the one
before, taken away, 100000 at most either way; both 0 take the
correction back. The engine keeps the two numbers alone, which the
image's `fields` then carry: its rows and its PNG file go to the
interfaces as received, and each interface draws them corrected, line
after line as one long line, wrapped. The file that `save` writes is
corrected, and an image saved, then corrected again, is no longer
`saved`. The engine refuses it for any other plugin and for an image that
the plugin no longer keeps. Remote devices may send it.
`results`, alone in its message, lists the plugins
whose results the interface follows from now on, on that radio: the
others no longer, and an empty list none. The engine refuses other
fields and values, an unknown setting and a value outside its setting's,
changing nothing. Remote clients may send it all but `outputs`. An engine older than
the plugins refuses the message as one of an unknown type: an interface
sends it only when the hello lists plugins.

A `remote` message changes remote access ([Remote access](#remote-access)),
one setting at a time:

```json
{"type": "remote", "on": true}
{"type": "remote", "port": 8444}
{"type": "remote", "new_code": true}
{"type": "remote", "forget": "5f0c2a91"}
```

| Field | Value |
| --- | --- |
| `on` | `true` or `false`. Turning on gives remote access a new server certificate, for this computer's current addresses, and listens; turning off closes the remote streams, then releases the port. Both go on in the background: the remote access state tells how it went, with a `problem` when remote access could not turn on. While on, remote access looks at this computer's addresses every 10 s: once they change, it closes the remote streams with code 1012, then listens on the new addresses with a new certificate. It stays on, listening nowhere, while there are none or while it cannot listen on them, and tries again at each check where it could not listen; `problem` says why. |
| `port` | From 1024 to 65535, for the next turn-on: only while remote access is off. |
| `new_code` | `true`: a new access code, which no wrong code has been tried against. Every device is forgotten, and its streams close. |
| `forget` | A paired device's `id`: the device is forgotten, and its streams close. |

The engine refuses a message without a setting or with more than one, an
unknown or invalid setting, or a device it does not know, and answers the
sender with an error. This computer's interfaces receive remote access's
state as it changes.

A `devices` message, to an engine that sends the SoapySDR devices, searches
for them or opens one, one field at a time:

```json
{"type": "devices", "search": true}
{"type": "devices", "choose": {"driver": "hackrf", "serial": "0001"}}
{"type": "devices", "args": "driver=rtlsdr"}
```

| Field | Value |
| --- | --- |
| `search` | `true`: a search, unless one runs, which it leaves to end. The devices state says `searching`, then what it found. |
| `choose` | A device that the latest search found, by its `driver` and `serial`, both text: the engine opens it by those two, as `driver=hackrf,serial=0001`, and saves that as the SoapySDR device to open again. The device in use changes nothing. |
| `args` | SoapySDR device arguments, `KEY=VALUE` separated by commas, naming a driver, as `--soapy` takes them, `driver=rtlsdr` included: the engine opens the device they name and saves them. The arguments in use change nothing. |

Opening a device switches to it as the source message's `kind` does,
the SoapySDR device in use closing first; its settings are those saved
for its driver and serial number. The engine refuses a message without a
field or with more than one, an unknown or invalid field, a device the
latest search did not find (search again), arguments that `--soapy` would
refuse, which it says why, and opening a device while a search runs.

An `rtl_devices` message, to an engine whose hello's `listings` names
`rtl_sdr`, asks for the RTL-SDR receivers plugged in, or opens one, one
field at a time; the engine answers the sender with the receivers, read
again:

```json
{"type": "rtl_devices", "list": true}
{"type": "rtl_devices", "choose": "59196661"}
```

| Field | Value |
| --- | --- |
| `list` | `true`. The interface asks when its Receiver menu shows, then every 2 s while it shows, and when the source state's `kind` or `status` changes meanwhile. |
| `choose` | A serial number, text: the engine reads the receivers again and opens the one with this serial number, through rtl_tcp's `-d`, as the source message's `kind` switches, and saves it as the RTL-SDR receiver to open again. The receiver in use changes nothing. |

Its settings are those saved for its serial number. The first time a
receiver is chosen, alone plugged in, without settings saved for its
serial number, it starts from those saved for the first receiver opened
by its index, `--rtl-sdr` without a device: they were its own. The engine
refuses a message without a field or with more than one, an unknown or
invalid field, a serial number that no receiver plugged in has, or one
that another receiver shares or that rtl_tcp would read as an index (the
receivers' `shared` and `reads_as_index`), saying why.

A `radio` message chooses the radio that this interface shows, adds a
radio, removes one, names the device that one reads or releases one's
receiver, one field at a time:

```json
{"type": "radio", "id": 2}
{"type": "radio", "add": {"kind": "rtl_sdr", "device": "RTLSDR1"}}
{"type": "radio", "add": {"kind": "soapy", "driver": "sdrplay", "serial": "1234"}}
{"type": "radio", "remove": 2}
{"type": "radio", "rename": {"id": 2, "name": "V3 ADS-B"}}
{"type": "radio", "release": 2}
```

| Field | Value |
| --- | --- |
| `id` | A radio's `id`: the interface shows it from now on, and receives its states again, then its frames. Its audio and fine frames follow if the interface asked for them: the request stays with the interface. |
| `add` | A source, among the source state's `kinds`: `{"kind": KIND}` and, for an `rtl_sdr` source, its `device`, an index or a serial number; for a `soapy` source, a device among those found, by its `driver` and `serial`, or its device arguments, `args`. A new radio reads it, starting from the settings saved for its receiver, and the interface that added it shows it. |
| `remove` | A radio's `id`, any but the first: the radio's scan and recordings stop, its receiver is released, its settings saved for when it comes back, and the interfaces that showed it show the first radio. |
| `rename` | A radio's `id` and a `name` for the device that it reads, a text of 40 characters at most without control characters, its outer spaces removed; `""` forgets the name, and the interfaces show the device's own again. The name stays with the device, whichever radio reads it later, and is saved; every interface receives the radios again. |
| `release` | A radio's `id`, whose receiver a plugin holds (the radios' `reserved`): the plugin lets it go and runs on, as the `plugin` message's `reserve` false does on the radio that the interface shows, from any interface, whichever radio it shows. |

The engine refuses a message without a field or with more than one, an
unknown or invalid field, an unknown radio, a name that is not one, releasing a radio whose receiver no plugin holds, a fifth radio, a source that
cannot open, a receiver that another radio reads, a SoapySDR device while
a search runs, and removing the first radio, which stays, saying why. The radios after
the first are saved with their sources and scanner settings, and open
again at the next start unless sources are given (`--rtl-sdr`,
`--rtl-tcp`, `--soapy`).

Each radio after the first runs in a process of its own
(later-milestones.md, section 5). Nothing changes in the messages, but
a refusal of a message to such a radio (`source`, `demod`, `scanner`,
`recording`, `carrier`, `calibration`, `plugin`, `follow`, `drm`,
`devices` with a choice, `rtl_devices` with `choose`) comes as its `error`
once that process has read it, after messages sent meanwhile, to the
interface that sent it. Should that process end unasked,
the radio goes away: the interfaces that showed it receive an `error`
whose `command` is `radio` and whose message begins "receiver N
stopped", as the interface calls the radios receivers, then show the
first radio, and every interface receives the radios' summary without
it.

A remote client may send `source`, `demod`, `bookmark`, `band_plan`,
`scanner`, `scans`, `observations`, `preferences`, `recording`,
`recordings`, `carrier`, `calibration`, `audio`, `fine`, `devices`,
`rtl_devices`, `radio`, `plugin`, `entity_names`, `satellite`, `follow`
and `drm` messages, and `ptt` and `voice`, which the transmit gate
refuses as it does from this computer, but neither `update`, `remote`,
`report`, `antenna_position`, `map_tiles`, `satellite_elements`,
`lora_keys` nor `transmit` messages, nor a `source` message that names `address`, nor a
`recording` message that names `folder`, nor a `devices` message that
names `search` or `args`, nor a `radio` message that adds a device by
its `args`: the engine refuses them with the error "only Radiolack's
interface on the computer may change this". Nor may it send a `plugin`
message that names `outputs`, which the engine refuses with "a plugin's
local outputs are changed on this computer alone". It may choose among the
SoapySDR devices found, as it may switch to another kind of source. Its `preferences` are its
device's own: they change neither this computer's nor another device's.
Its recording state comes without `folder` and `default_folder`, and its
devices state with `args` null.

An `audio` message starts or stops the audio frames for this interface; they
are off when the stream opens:

```json
{"type": "audio", "on": true}
```

The engine demodulates audio only while at least one interface asked for it,
but always measures the channel for the spectrum frames.

A `fine` message starts or stops the fine frames for this interface; they
are off when the stream opens:

```json
{"type": "fine", "on": true}
```

The engine computes the fine spectrum only while at least one interface
asked for it, and forgets what it gathered once none does. Asking twice
changes nothing, nor does stopping without having asked. A message
without `on`, or whose `on` is not `true` or `false`, is refused with the
error "the fine spectrum must be turned on or off: true or false", and one
with another field with "unknown fine setting: …". An engine older than
the fine spectrum refuses the message as one of an unknown type: an
interface sends it only when the hello lists `fine` among its `spectra`.

While an `rtl_sdr` or `rtl_tcp` source waits, changes are kept and sent when
it connects. Until its first connection, and after a change of address, the
tuner is unknown: `range_hz` spans every frequency an rtl_tcp command can
carry, any gain and any shortwave input pass, and the source brings them
within what the tuner can do once it connects, `none` replacing an input it
does not offer.

## Remote access

While on, remote access serves the interface and the stream over HTTPS, with
a server certificate from Radiolack's local authority, on the port and the
addresses its state gives. It answers only peers whose own address is
private (the ranges README.md lists, under Remote access), and only requests
whose `Host` header names it as one of its `urls` does; while off, turning
off or moving to new addresses, it answers every request with 503. Its
answers carry `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`
and `Referrer-Policy: no-referrer`.

| Request | Answer |
| --- | --- |
| `GET /` | The interface, `index.html`, to a paired device; the pairing page, `pair.html`, to any other. |
| `GET /certificate` | The local authority's root certificate, in PEM, as an attachment of type `application/x-x509-ca-cert`, which a device installs. |
| `GET /<file>` | An interface file, as on the loopback server. Before pairing, only `pair.js`, `pair.css`, `style.css`, `favicon.svg` and `apple-touch-icon.png`: 403 for the others. |
| `POST /pair` | Checks an access code, below. |
| `GET /stream` | The stream, to a paired device. |
| `GET /recordings/<file>` | A recording, or an I/Q recording's metadata, to a paired device, as on the loopback server ([From the interface](#from-the-interface)); 403 to any other. |
| `GET /tiles/<key>/<z>/<x>/<y>` | A map tile, to a paired device, as on the loopback server ([From the interface](#from-the-interface)); 403 to any other. |
| `GET /plugin-images/<radio>/<plugin>/<number>/<view>` | A plugin's image's PNG file, to a paired device, as on the loopback server ([From the interface](#from-the-interface)); 403 to any other. |

A device is paired while it sends the `__Host-radiolack` cookie that the
right code gave it. The engine keeps only the cookie's SHA-256, forgets a
device unused for 90 days and pairs up to 20 devices; a forgotten device's
preferences go with it. A device that opens remote access by two of its
`urls` gets a cookie for each, and is paired, with preferences of its own,
by each.

`/pair` takes a JSON body of up to 4 KiB, such as `{"code": "k7pm 3xqh"}`,
from a page of the same origin: its `Origin` header must be `https://`
followed by its `Host` header. The code ignores case, spaces and dashes.
Codes are checked one at a time, and the answer is JSON, with a sentence for
the user in `error`:

| Status | Body | When |
| --- | --- | --- |
| 200 | `{"paired": true}` | The right code, with the session cookie (`Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/`, 400 days), or a device paired already, whatever the code, with its cookie set again. Not `Strict`: Safari leaves such cookies out of the pages it restores, its WebSocket included, and a Home Screen web app reopened would be asked for the code again. |
| 400 | `{"error": "Send the access code."}` | No `code` text in the body. |
| 403 | `{"error": "Wrong code."}` | A wrong code, answered after a second. |
| 409 | `{"error": …}` | 20 devices are paired already. |
| 429 | `{"error": …}` | 10 wrong codes were entered: the code no longer works until a new one is made. |

Other refusals are plain text: 403 for another origin, 413 for a larger
body, 415 for a body that is not `application/json`, and 503 while off or
moving.

The stream needs the same origin too. Its handshake succeeds whatever the
cookie, so that the page learns why the stream closes: with code 4001 at
once for a device that is not paired, and later when the device is
forgotten or a new code is made; with code 4002 when remote access turns
off; with code 1012 (Service Restart) when it moves to this computer's new
addresses. The server pings a remote client every 20 s, and drops one that
stops answering.

The stream accepts permessage-deflate (RFC 7692), which browsers offer and
which halves the spectrum frames; a message from the device must stay
within 64 KiB once inflated. The loopback server's stream does not compress.
On a link slower than the stream, the server keeps at most about 16 KiB
unsent in the socket (`TCP_NOTSENT_LOWAT`, where the system has it) and in
its transport: the engine then drops the device's oldest frames, as for any
client that reads too slowly, instead of the device hearing the radio later
and later.

## Connection life

- The engine computes frames only while at least one client listens, a
  scan runs, a recording does, or a plugin runs or waits. The `rtl_sdr` and `rtl_tcp` sources connect at the first read
  and hang up 2 s after the last one; the `rtl_sdr` source starts rtl_tcp
  before connecting and stops it on hanging up.
- A source that waits sends no frames, but the stream stays open: the source
  state says why (`status` and `detail`). This differs from the stream itself
  dropping, which the interface shows as waiting for the engine.
- The interface ignores binary frames until the hello, and any frame of
  another kind or format version, without bins, or whose centre, rate, level
  or step is not a finite number; the rate and the step must also be
  positive. It ignores audio frames while it has not asked for audio, and
  those with an odd number of sample bytes or a rate that is not a positive
  number; fine frames while it has not asked for them, and those whose
  centre, width, level or step is not a finite number, or whose width or
  step is not positive. An interface older than the fine spectrum never
  asks for fine frames, and would ignore them as frames of another kind.
  It ignores a source state, demodulation settings, bookmarks, a
  scanner state, a list of signals found, observations, kept scans or a
  kept scan's channels, a recording state,
  recordings, a storage state, an update state or a remote access state
  with a missing or malformed field, apart from the recording state's
  folders, which it reads as null, and leaves
  out source settings it does not know and preferences that are not
  numbers, true or false, texts or null.
- An interface whose hello does not list `peaks` among its `scanners`, as
  an older engine's, shows that signal detection needs Radiolack to
  restart, and offers none of its settings; one whose hello does not list
  `memory` does the same for the memory scan, one whose hello does not
  list `history` for the History, asking for no observations, and one whose
  hello does not list `sweep` for the range scan, and one whose hello does
  not list `scans` neither names a range scan nor lists the kept scans,
  saying that Past scans need Radiolack to restart. An interface reads a
  scanner state without the sweep's fields, as an older engine's, as one
  without a range scan, one without `sweep_listen` or `listen_s` as one
  whose range scan neither listens nor counts its passes, and `scan` value
  `signals` as the range scan; it shows signals found and observations without `channel_hz` on
  their `frequency_hz`.
- An interface whose hello does not list `carrier` among its `measures`,
  as an older engine's, disables Calibrate and says that it needs
  Radiolack to restart. While its Calibrate dialog is open, the interface
  asks for a carrier's measure, with a new `id` each time, as soon as the
  previous one came and two seconds after it went at the earliest, and
  again after 10 s without an answer; it asks again at once, and ignores
  the measures of older ids, after a change of the source's settings or
  of the VFO's frequency, mode or filter, so that no measure taken before
  the change computes a correction. Closing the dialog asks for no more.
  When the hello lists `driver_pll` and the receiver has an R820T or R828D
  on its tuner, the dialog asks for the driver's check once per opening,
  at the first carrier measured, and offers no correction until the check
  answers: then it measures again, so that the correction comes from a
  measure labelled with the computation found. A check answered `stopped`
  is asked again at the next carrier measured; any other failure lets the
  calibration go on with the computation set. Closing the dialog during a
  check ignores its answer, but the check runs to its end and saves what
  it found.
- The Calibrate dialog's calibration on the stations, when the hello lists
  `calibration`: its button sends `start`, or `stop` while one runs,
  whichever interface started it, and shows the calibration state as it
  comes, whether or not this interface started it: each station's carrier
  offset, margin and correction, the proposal, flagged when one station
  alone gives it, and why none otherwise. Apply sends the proposal as a
  `ppm` change of the source, offered unless it is the correction in use.
  The button does not offer `start` behind a converter, while a recording
  runs, or on a source whose `settable` lacks `centre_hz`; the engine
  refuses those anyway. While one runs, the Receiver menu says so beside
  Calibrate, the dialog's carrier's measure shows that it waits, and the
  true frequency no longer follows the VFO; a driver's check refused with
  `calibration` is asked again at the next carrier measured, as one
  `stopped`. Closing the dialog leaves the calibration running.
- The interface asks for the observations when its History shows, then
  every 30 s while it shows and its page is visible.
- An interface whose hello does not list `audio` in its `recording`, as an
  older engine's, shows that recording needs Radiolack to restart, and
  asks for no recordings; one whose hello does not list `iq` offers no I/Q
  recording, and reads a recording state without `iq` as one without an
  I/Q recording. The interface asks for the recordings when its Record
  menu shows, when a recording that runs makes its file or stops, when
  the folder changes, and every 30 s while the menu shows and its page is
  visible; a recording that runs takes its length and size from the
  recording state.
- An interface asks for the fine frames only when the hello lists `fine`
  among its `spectra`, and asks again after a reconnection, as the engine
  forgets what a stream asked when it closes.
- The interface applies the preferences of its page's first connection
  only: after a reconnection, its own stand. It gives the engine its
  preferences within a second of a change, and when its page hides.
- The interface asks for audio while it can play it, with its volume above
  0. It keeps about 150 ms buffered, follows the engine's clock within 0.5%,
  fills a gap of up to 0.5 s with silence, and starts again, buffering
  first, after a longer gap, a change of audio rate or running dry.
- A hello with another protocol version stops the interface, which asks for a
  reload: the page and the engine come from different versions. As a running
  Radiolack serves the interface it read at start, this happens only to a
  page loaded before Radiolack restarted, which the reload replaces.
- When the stream drops, the interface shows a waiting state and reconnects
  after 250 ms, then after twice as long each time, up to 4 s.
- A remote client whose stream closes with code 4001 stops. If its stream
  had opened, it reloads its page, which is then the pairing page;
  otherwise, as reloading would bring the same page back, it asks for a
  reload. One whose stream closes with code 4002 reconnects in the same way
  as after a drop, saying that remote access is off on the computer, until
  a hello comes. One whose stream closes with code 1012 reconnects as after
  a drop: on an address that remains, it finds remote access again.
- While its page is hidden, the interface closes the stream, unless it plays
  audio; it opens it again when the page shows.

## Versions

- 9 (2026-12-11): a plugin's images (plugins.md, SSTV's pull request
  4): the hello's `images` and its `images` view, the plugins state's
  `image_problem`, the results' `images`, the `plugin_live` and
  `plugin_image` messages, the `plugin` message's `image` and `save`,
  and the recordings list's `kind` `image`, whose `frequency_hz` is
  null. A new version, as an older interface's recordings list would
  refuse an image's null frequency, and show no recording at all.
  On 2026-12-13, the VFO's voice behind the gate
  (outputs-and-transmit.md, Part 3, pull request 3), without a new
  version: the hello's `voice`, the `ptt` and `voice` messages and the
  voice's audio, kind 4, from an interface, all refused. An older
  interface ignores `voice`; an older engine refuses the messages as
  ones of an unknown type and ignores the binary message, as it ignores
  any.
  On 2026-12-14, the ISM sensors' tab (plugins.md, ISM sensors, pull
  request 4a), without a new version: a setting's `group` and the hello's
  `groups`. An older interface ignores them and shows the settings in one
  list and the table in one piece; a newer one reads their absence as
  settings without a heading and a table without sections.
  The same day, the names of the ISM sensors (plugins.md, ISM sensors,
  pull request 4b), without a new version: the hello's `names`, an
  entity's `name_key` field, the entity names message, after the
  satellites, and the `entity_names` message. An older interface ignores
  the field and the message, and shows `name_key` as a column; an older
  engine refuses the message as one of an unknown type, which an
  interface sends only for a plugin whose `names` is true.
  On 2026-12-15, the ISM sensors' tyres (plugins.md, ISM sensors, pull
  request 6), without a new version: the hello's `notes`. An older
  interface ignores them and shows the boxes without the line; a newer
  one reads their absence as no line. A tyre's pressure comes as
  `pressure_kpa`, a key whose end names its unit, which an older
  interface shows unconverted. The same day, the described protocols
  (plugins.md, ISM sensors, pull request 9), without a new version: a
  setting of type `text`, which an older interface leaves out, and the
  ISM sensors' map, the hello's `map_once_placed` and `map` among their
  `views`, with its background in the map tiles message's `maps`; an
  older interface shows that map from the start, empty until a sensor
  gives its position. The same day, the ISM sensors' reservation
  (plugins.md, ISM sensors, pull request 10), without a new version:
  the hello's `reserves` true for a `channel` plugin, which an older
  interface ignores for such a plugin, offering its channel alone in
  Start…, and the plugins state's `channel`, which an older
  interface ignores and a newer one reads as absent from an older
  engine.
  On 2026-12-16, AIS's area notices and routes (plugins.md, Where AIS
  stands, pull request 6b-2), without a new version: an entity's
  `geometry` on the map. An older interface breaks nothing on it: it
  draws the entity's mark alone and shows the field as a column of its
  JSON, untidy but readable; a newer one reads its absence, from an older
  engine, as an entity without shapes. A new version would refuse every
  older interface for a field that it can still show.
  On 2026-12-17, the satellites' audit, without a new version: the
  import's outcome's `ahead`, which an older interface ignores, leaving
  those sets out of its count, and a newer one reads as 0 from an older
  engine; and the follow state's `set_s`, null while the pass sets more
  than two hours ahead, as an older engine already sent it, now searched
  again every two hours.
  On 2026-12-17, the pagers (plugins.md, Where Pagers stands, pull
  request 3), without a new version: a setting's `hint`, the pagers'
  `family` `private`, and their text setting `only`, which an interface
  shows as a field. An older interface ignores `hint`, lists the pagers
  under Decode's private heading as it would any private plugin, and
  leaves out `only`, whose value, every address by default, it keeps; a
  newer one reads the hint's absence as none.
  On 2026-12-17, the pagers' Listen (plugins.md, Where Pagers stands,
  pull request 4), without a new version: the input `vfo`, the pagers'
  default, and their choice `listen`. An older interface names that
  input "Its own input", says that Start… "Decodes its input" and offers
  no reservation from Start… for it, which `--decode pagers` still
  makes, and shows Listen as any choice.
  On 2026-12-19, the plugins' recordings (plugins.md, Inputs and
  Meteor-M's pull request 3a), without a new version: the `plugin`
  message's `recording` and `channel_iq`, the plugins state's
  `recording`, `channel_iq` and `channel_iq_stopped`, and the radios
  message's `recording` `channel`. An older interface ignores the
  fields and names `channel` by its kind; an older engine refuses the
  `plugin` message's new fields as unknown ones, which an interface
  sends only to an engine that gives the plugins state's `recording`.
  On 2026-12-19 too, an image's views (plugins.md, Meteor-M's pull
  request 4), without a new version: the results' images' `views` and
  `views_bytes`, the `plugin` message's `view` and `plugin_image`'s,
  `channel_iq_stopped`'s `refused`, and images up to 8192 pixels a
  side, rather than 4096. An older interface shows an image's first
  view alone, names `refused` by its key, and leaves out an image
  taller than 4096 pixels; an older engine refuses `view` as an unknown
  field, which an interface sends only for an image that lists views.
  On 2026-12-20, an image's overlay (plugins.md, Meteor-M's pull
  request 5), without a new version: the results' images'
  `overlay_bytes` and the view `overlay`. An older interface ignores
  them and shows the image without its lines; an older engine sends no
  overlay, which an interface reads as none.
  On 2026-12-20 too, an image's mesh (plugins.md, Meteor-M's pull
  request 6), without a new version: the `plugin_image` message's
  `mesh`, and Meteor-M's map among the map tiles message's `maps`. An
  older interface ignores it and shows no map for Meteor-M; an older
  engine sends none, which an interface reads as a pass that it cannot
  lay on the map.
  On 2026-12-20 too, the engine's scheduler (plugins.md, Meteor-M's
  pull request 7a), without a new version: the schedule message, after
  remote access's state, the `schedule` message, the radios message's
  `pass`, and the stops' reason `pass` (the scanner state's `stopped`,
  the recording state's, the follow state's `ended`). An older
  interface ignores the message and the field, shows a scan or a
  recording stopped by a pass as a plain stop and Follow's end without
  its reason; an older engine refuses the `schedule` message as one of
  an unknown type.
  On 2026-12-20 too, several channels for one plugin (plugins.md, FT8
  and WSPR's pull request 3), without a new version: the input
  `channels` and the plugins state's `channels`. No plugin that
  Radiolack ships takes that input yet; an older interface would name
  it "Its own input", and ignores the field, and a newer one reads the
  field's absence, from an older engine, as null.
  On 2026-12-23, LoRa's keys (plugins.md, LoRa's pull request 7b),
  without a new version: the hello's `keys`, the LoRa keys message,
  after the schedule, and the `lora_keys` message. An older interface
  ignores the first two and shows LoRa's settings without its keys; an
  older engine refuses the third as one of an unknown type, which an
  interface sends only for a plugin whose `keys` is true.
  LoRaWAN's session keys, the kind `lorawan_session`, followed with pull
  request 8a, without a new version either: an older interface lists
  them as "Key", and an older engine refuses the kind; the AppKeys,
  `lorawan_join`, with pull request 8b, likewise.
  On 2026-12-25, a plugin's results' `dropped`, without a new version
  either: an older interface ignores it. The same day, a plugin's
  `settings` stay the user's while it decodes a recording on its own
  channel, which its `input` gives. The same day, the plugins' images by
  HTTP (plugins.md, Meteor-M's images over a slow link), without a new
  version either: `GET /plugin-images/...`, the results' images'
  `thumbnail_bytes` and `mesh`, and the views `image`, `thumbnail` and
  `mesh`. An older interface ignores the fields and asks for the files
  through the stream, which still gives them; an older engine gives no
  such field, and an interface then asks it through the stream.
  On 2026-12-27, an image being received in grey, `grey`, one whose
  `height` grows, and 128 KiB of its rows at most in a message
  (plugins.md, Weather fax), without a new version: only the weather fax
  sends the first two, which an older interface does not decode, and an
  older engine sends every row at once. The same day, the `plugin`
  message's `adjust`, the results' images' `key`, and the weather fax's
  images' `shift` and `slant_ppm`, without a new version either: an older
  interface shows a chart as received, and no older engine has a plugin
  whose images are adjusted.
- 8 (2026-12-06): a field's key between braces in a plugin's message's
  `says`, such as `{speed_km_h}`, which the message carries as a number
  beside it and which the interface shows in the units it chooses, as
  the table converts it (APRS's journal, its speeds, altitude and wind).
  A new version, as an older interface would show the braces as they
  are.
  On 2026-12-07, each plugin's map's background (map-settings.md, pull
  request 4), without a new version: the map tiles message's `maps`, the
  `map_tiles` message's `plugin`, and the tiles of every background that
  a map shows. An older interface ignores `maps` and draws the first
  map's background under every map; an older engine refuses `plugin` as
  an unknown field, which a newer interface shows as any refusal.
  The same day, the `satellite` source (map-settings.md, pull request
  5), without a new version: an older interface refuses a map tiles
  message that names it, and keeps the background it drew; an older
  engine refuses it as an unknown background.
  On 2026-12-09, the satellites (plugins.md, Satellites, the third
  plugin, pull request 3), without a new version: the satellites
  message, the import's outcome, and the `satellite` and
  `satellite_elements` messages. An older interface ignores the
  messages it does not know; an older engine refuses the commands as
  of an unknown type.
  The same day, the satellites' plugin (plugins.md, pull request 4a),
  without a new version: the hello's `none` input, the follow state,
  the `follow` message, and the satellites message's `celestrak_s` and
  `celestrak_problem`. An older interface shows the plugin with its
  table as it shows any plugin's, ignores the follow state and the new
  fields, and sends no `follow` message; an older engine refuses one as
  of an unknown type.
  On 2026-12-10, the DRM mode (later-milestones.md, section 6, pull
  request 5), without a new version, as SAM came: `modes` and
  `audio_modes` gain DRM, its 32 kHz audio, the demodulation state's
  `drm` and the recording's `rate` stop into or out of DRM. An older
  interface lists DRM in no menu and drops every demodulation state in
  DRM, as it did SAM's, plays the audio at the rate its frames give and
  ignores `drm`; a newer one reads its absence as no DRM state.
  The same day, DRM's other spectrum occupancies (pull request 6c),
  without a new version: `drm`'s `passband_hz`. An older interface
  draws the filter 10 kHz around the VFO whatever the signal's width; a
  newer one draws it so where the field is absent.
  The same day, a DRM station's several services (pull request 6e),
  without a new version: `drm`'s `services` and `service`, and the
  `demod` message's `drm_service`. An older interface plays the first
  audio service and offers no other; a newer one offers none where the
  fields are absent, and so sends no `drm_service` to an older engine,
  which would refuse it as an unknown setting.
  On 2026-12-11, DRM's data applications and Journaline (pull request
  7a), without a new version: `drm`'s `applications` and `journaline`,
  the `drm` message and the `drm_page` message. An older interface
  ignores the fields and the message; a newer one reads their absence as
  no data and so sends no `drm` message to an older engine, which would
  refuse it as of an unknown type.
  The same day, DRM's slideshow (pull request 7b), without a new
  version: `drm`'s `slideshow`, the `drm` message's `slide` and the
  `drm_slide` message. An older interface ignores them; a newer one
  asks for an image only while `slideshow` lists one. The interface's
  Content-Security-Policy gains `img-src 'self' blob:`, for the object
  URLs that it makes of the images.
- 7 (2026-12-06): the plugins' saved journals (plugins.md, APRS, pull
  request 5): the hello's `journal`, the `plugin` message's `journal`,
  the plugins state's `journal` and `journal_stopped`, the radios
  message's `recording` `journal`, the recordings list's `kind`
  `journal`, whose `frequency_hz` is null, and a journal's download as
  text. A new version, as an older interface's recordings list would
  refuse a journal's null frequency, and show no recording at all. On
  2026-12-06 also, without a new version: the plugins' local outputs,
  the hello's `outputs`, the plugins state's `outputs` and the `plugin`
  message's `outputs`, which an older interface ignores and never sends,
  and which an interface reads as none from an older engine.
- 6 (2026-11-11): remote access: the hello's `remote`, remote access's
  state, the `remote` message, the HTTPS server, remote clients and their
  close codes 4001 and 4002. The storage and update states go to this
  computer's interfaces only. On 2026-11-12, a remote client's
  `preferences` message, which the engine keeps for its device, and the
  preferences that it sends a remote client, its device's, without a new
  version: the messages are the same, an interface that does not send its
  preferences as a remote client keeps its changes to itself as before,
  and one that sends them to an engine that refuses them receives an
  error, the rest working. A new version would stop the interface that a
  running Radiolack serves, which it then read from the disk at each
  request, from the installation of a newer package until Radiolack
  restarts (since 2026-11-14, it serves the interface it read at start). On
  2026-11-12 also, for the same reason and without a new version: the
  hello's `scanners`, the scanner state, the signals found and the
  `scanner` message, as detection moved from the interface to the engine.
  An older interface ignores messages of unknown types and finds signals
  itself, as before; a newer one learns from the hello whether the engine
  finds them. Later that day, as the memory scan moved to the engine too:
  the hello's `memory` scanner, the scanner state's `resume_s`, `scan`,
  `stopped` and `memory`, and the `scanner` message's `resume_s` and
  `scan`. An older interface ignores the fields it does not know and scans
  the bookmarks itself, as before. Later that day again, the hello's
  `history` scanner, the observations and the `observations` message: an
  older interface never asks for them. Later still, the hello's `sweep`
  scanner, the scanner state's `sweep_low_hz`, `sweep_high_hz`,
  `sweep_window_s`, `stopped_scan` and `sweep`, its `scan` value `sweep`
  and its `stopped` value `range`, and the `scanner` message's
  `sweep_low_hz`, `sweep_high_hz`, `sweep_window_s` and `scan` value
  `sweep`: an older interface ignores the fields it does not know, shows no
  sweep that runs, and may show why a sweep stopped as if the memory scan
  had. Later again, as the memory scan visits the ticked bookmarks outside
  the span with a receiver that tunes, `memory.watched` lists them, with
  the scanner state's `memory.windows` and `memory.window`, and `stopped`
  may be `range` for the memory scan: an older interface ignores the
  fields it does not know, shows no window, and marks the ticked bookmarks
  beyond the receiver's reach as outside the span. On 2026-11-14, the WFM
  mode, without a new version either: `modes` and `audio_modes` gain WFM,
  with its filter widths and its 32 kHz audio. An older interface ignores
  the settings of a mode it does not know, keeping those it shows, and
  plays the audio at the rate its frames give, as before. The same day, the
  scanner state's `stopped` value `start`, for a scan given at start that
  could not start, which an older interface shows without a reason; and
  remote access that follows the computer's addresses: close code 1012,
  which an older interface takes for a drop, and a remote access state
  that is on with empty `urls` and a `problem`, which an older interface
  shows as on, with an empty address. Later that day, the recordings: the
  hello's `recording`, the recording state, the recordings, the
  `recording` and `recordings` messages and the downloads, which an older
  interface ignores, as it does any message of an unknown type. Later
  still, the I/Q recordings: the hello's `recording` value `iq`, the
  recording state's `iq`, its `stopped` kind `iq` and reasons
  `sample_rate` and `receiver`, the `recording` message's `iq`, the
  recordings' I/Q entries, with `rate_hz` and `meta`, and the downloads of
  SigMF files. An interface that records audio only ignores `iq`, shows an
  I/Q recording's stop as a plain stop of its recording and lists an I/Q
  recording as one of mode `I/Q`, which it downloads as its data file. On
  2026-11-15, the problem report: the `report` messages, which an older
  interface never sends, and so never receives. On 2026-11-16, the hello's
  `version`, which an older interface ignores; the same day, the source
  state's `hf_input`, `hf_inputs`, `direct` and `rtl_agc`, settable in a
  `source` message, which an older interface leaves out: it neither shows
  nor changes them; and `bias_tee`, likewise; and `converter` and
  `converter_lo_hz`, likewise, with the recording state's `stopped` reason
  `converter`, which an older interface shows as a plain stop. An older
  interface behind a converter shows and takes the frequencies on the air,
  as every interface does. Later that day, the calibration: the hello's
  `measures`, which an older interface ignores, and the `carrier`
  messages, which an older interface never sends, and so never receives.
  Later, the driver's check (coverage-and-precision.md, pull request 14b):
  `driver_pll` in the hello's `measures`, the `carrier` message's action
  `identify` and the `driver_pll` answer, which an older interface never
  asks for, and so never receives. It sees another interface's check as
  the centre in use moving for about ten seconds, then `driver_pll`
  changing in the source state.
  Later, the tuner's grid (coverage-and-precision.md, pull request 14a):
  the source state's `centre_in_use_hz`, `driver_pll` and `tuner_grid`,
  the last two settable in a `source` message, which an older interface
  leaves out: it neither shows nor changes them. The frames of an R820T or
  R828D then carry the centre in use, up to 56.25 kHz from the centre
  asked: an older interface shows the span where it is, and a retune it
  asks for waits for frames from the centre asked, which never come, so
  that the VFO stays where it was instead of going to the frequency
  clicked, until the next retune; a reload brings a newer interface.
  On 2026-11-17, the SAM mode (later-milestones.md, section 2, pull
  request 2), without a new version: `modes` and `audio_modes` gain SAM,
  and the demodulation state gains `sam_locked`, which an older interface
  ignores. An older interface lists SAM in no menu and drops every
  demodulation state whose mode it does not know: while the engine is in
  SAM, it keeps showing the VFO, mode, filter width and squelch it showed
  last, though the VFO moves for another interface, and catches up once
  the mode is one it knows. Its own changes, made from what it shows,
  still reach the engine: a tune moves the VFO in SAM, a mode other than
  the one it shows replaces SAM, while the one it shows sends nothing.
  Its audio, its frames and its S-meter are SAM's, as for any interface.
  A bookmark or a recording in SAM shows with its mode's name; tuning to
  such a bookmark there moves the VFO and leaves the engine's mode as it
  is. A reload brings a newer interface.
  Later that day, the automatic notch (later-milestones.md, section 2,
  pull request 3), without a new version: the demodulation state gains
  `notch` and `notch_lines`, and the `demod` message `notch`. An older
  interface ignores both fields and never sends `notch`: it shows no box,
  its changes leave the notch as another interface set it, and it plays
  the notched audio, as every interface does. A reload brings a newer
  interface. A newer interface reads a demodulation state without
  `notch`, an older engine's, as one without the notch, and greys its box.
  Later that day, the noise blanker (later-milestones.md, section 2, pull
  request 4), without a new version: the demodulation state gains
  `blanker` and `blanker_impulses`, and the `demod` message `blanker`. An
  older interface ignores both fields and never sends `blanker`: it shows
  no box, its changes leave the blanker as another interface set it, and
  its audio, S-meter and squelch are those of the blanked channel, as
  every interface's. A reload brings a newer interface. A newer interface
  reads a demodulation state without `blanker`, an older engine's, as one
  without the blanker, and greys its box with a note.
  Later that day, the fine spectrum (later-milestones.md, section 2, pull
  request 5), without a new version: the hello's `spectra`, the `fine`
  message and the fine frames, of kind 3. An older interface ignores
  `spectra` and never sends `fine`, and so never receives a fine frame;
  it would ignore one anyway, as it reads a binary frame by its kind and
  drops the kinds it does not know. A newer interface asks only an engine
  whose hello lists `fine`, so an older engine never receives `fine`.
  Later that day, SoapySDR sources (later-milestones.md, section 1, pull
  request 2), without a new version: the source state's kind `soapy`, in
  `kind` and `kinds`, and its fields `driver` and `sample_rates_hz`, which
  every source sends. An older interface ignores both fields; for a
  `soapy` source its Receiver list, which has no such entry, shows none
  selected and its note stays empty, while the spectrum, the audio, the
  centre frequency, the correction and the other settings that `settable`
  lists work as for any source; its sample rates are its own list's, to
  which it adds the rate in use, and the engine refuses one the device
  does not offer, saying which it offers. A newer interface reads a state
  without either field, an older engine's, as one without a driver whose
  rates are the interface's own.
  Later that day, the Receiver menu's SoapySDR devices (later-milestones.md,
  section 1, pull request 3), without a new version: the devices state and
  the `devices` message. An older interface ignores the devices state, as
  it ignores every message of a type it does not know, and never sends
  `devices`: its Receiver list's entries work as before, and choosing
  `soapy` there opens the device chosen last, or is refused, as before,
  until one was chosen by a newer interface or `--soapy`. A reload brings
  a newer interface. A newer interface shows no devices part for an older
  engine, which sends no devices state, and never sends it `devices`: its
  `soapy` entry then sends `kind` at once, which such an engine opens or
  refuses as before.
  On 2026-11-18, a SoapySDR device's gains, sockets, settings and antenna
  power (later-milestones.md, section 1, pull request 4), without a new
  version: the source state's `gain_stages`, `stage_gains_db`, `antenna`,
  `antennas`, `device_settings`, `device_setting_info` and
  `device_refusal`, with `stage_gains_db`, `antenna` and
  `device_settings` settable in a `source` message; and a `soapy` source's
  `gain_db` for several stages and its `bias_tee`, which were not
  settable before. An older interface
  leaves out the settings it does not know and ignores the fields: its
  Tuner gain slider moves the overall gain of a device with several
  stages, as it does an RTL-SDR's, and its antenna power button works,
  though its second press names an RTL-SDR's 4.5 V; it shows neither the
  stages, the sockets nor the device's settings, which stay as another
  interface or the saved file set them. A reload brings a newer interface.
  A newer interface reads a state without these fields, an older
  engine's, as a device without them, and shows no Advanced section.
  The same day, a `soapy` source's `automatic_gain` (later-milestones.md,
  section 1, after pull request 4), without a new version: an older
  interface ignores it and leaves its Tuner AGC box enabled, the engine
  refusing automatic gain for a device without it, as before; a newer
  interface reads its absence, an older engine's or another source's, as
  automatic gain offered.
  On 2026-11-19, the signals scan, without a new version: the hello's
  `signals` scanner, the scanner state's `listen_s` and `signals`, its
  `scan` and `stopped_scan` value `signals` and its `stopped` value
  `detection`, the `scanner` message's `listen_s` and `scan` value
  `signals`, and the `channel_hz` of the signals found and of the
  observations. An older interface ignores the fields it does not know:
  it shows a signals scan that runs as no scan, though its VFO follows
  it, and starting its memory scan or sweep stops it; it shows the
  signals found and the observations where it did, finding the same
  channels itself. A newer interface offers no signals scan to an older
  engine.
  On 2026-11-20, the detection threshold's range widened from 6-30 dB to
  6-50 dB, without a new version: an older interface's slider stops at
  30 dB and shows a threshold above it at its end, and an older engine
  refuses a threshold above 30 dB with an error, keeping its own.
  The same day, the range scan's engine (range-scan.md, pull request 2),
  without a new version: the scanner state's `sweep_listen`,
  `sweep_passes` and `sweep.passes_set`, the `signals` object while the
  sweep listens, `stopped`'s value `done`, the `scanner` message's
  `sweep_listen` and `sweep_passes`, and the one window of a range within
  the span. An older interface ignores the fields it does not know, starts
  the sweep with the saved settings, shows `done` as a plain stop and a
  listening sweep as a sweep, its VFO following it.
  The same day, the range scan's interface (range-scan.md, pull request
  3), without a new version: the engine's separate signals scan goes, and
  `scan` value `signals` starts the sweep over the current window,
  listening; `scan` and `stopped_scan` no longer take the value `signals`.
  An older interface's Scan the signals button starts that sweep, which it
  shows as a sweep that runs, its VFO following it, its Signals tab
  showing no scan.
  The same day, the named scans (range-scan.md, pull request 4), without
  a new version: the hello's `scans` scanner, the kept scans, a kept
  scan's channels, the `scans` message and the `scanner` message's
  `name`. An older interface ignores the kept scans and never asks for a
  scan's channels; the scans it starts are kept under their range and
  start.
  The same day, the bookmarks' categories (bookmark-categories.md, pull
  request 2), without a new version: the bookmarks message's `categories`
  and each bookmark's `category`, and the `bookmark` message's `category`,
  `ids`, `add_category`, `rename_category` and `remove_category`. An
  older interface ignores the categories and shows one list; the
  bookmarks it adds are uncategorized, and its changes leave a bookmark's
  category as it is.
  On 2026-11-21, the automatic calibration (later-milestones.md, section
  3, pull request 1), without a new version: `calibration` in the hello's
  `measures`, the calibration state, the `calibration` message, and the
  driver's check's `reason` `calibration`. An older interface ignores the
  state and never sends the message; it sees another interface's
  calibration as the receiver and the VFO moving, in AM, from station to
  station for a minute or two, then coming back, and its Calibrate dialog
  waits for the end of it for a carrier's measure, and shows a driver's
  check refused with `calibration` as a failed check. A newer interface
  reads a hello without `calibration`, an older engine's, as one without
  the automatic calibration.
  The same day, with pull request 2, the engine forgets the latest
  calibration when another receiver is chosen, unless that ended it,
  without a new version: an interface then receives the state of no
  calibration, as before the first.
  The same day, the choice of band plan (later-milestones.md, section 4,
  pull request 1), without a new version: the hello's `band_plans`, the
  band plan message and the `band_plan` message. An older interface
  ignores them and loads Europe's plan, whichever plan the engine uses
  (France's since pull request 4 of that section, the Americas' since
  pull request 2, Asia-Pacific's since pull request 3). A newer interface reads a hello without `band_plans`, an older
  engine's, as one that uses Europe's plan.
  On 2026-11-22, the RTL-SDR receivers plugged in, without a new
  version: the hello's `listings`, the RTL-SDR receivers message and the
  `rtl_devices` message. An older interface ignores `listings`, never
  asks, and its "RTL-SDR · this computer" entry opens the receiver used
  last, as before, which may now be one chosen by its serial number. A
  newer interface reads a hello without `listings`, an older engine's, as
  one that lists none, and shows that entry alone.
  The same day, several receivers at once (later-milestones.md, section
  5, pull request 3), without a new version: the hello's `radios`, the
  radios message, the `radio` message, and a kept scan running on each
  radio. An older interface ignores them and shows the first radio, as
  every interface does until it chooses another. A newer interface reads
  a hello without `radios`, an older engine's, as one with a single
  radio.
  The same day, the devices' names and each radio's centre frequency,
  without a new version: the radios message's `names` and `centre_hz`,
  the hello's `centre_hz`, and the `radio` message's `rename`. An older
  interface ignores them; a newer one reads a radios message without
  `names`, an older engine's, as one that cannot name the devices, and
  hides the Name field, and a radio without `centre_hz` as one without a
  centre frequency.
  On 2026-12-04, the plugins' core (plugins.md, pull request 4), without
  a new version: the hello's `plugins`, the plugins state, a plugin's
  results and the `plugin` message. An older interface ignores them; a
  newer one reads a hello without `plugins`, an older engine's, as one
  that offers none. The same day, the reserved receivers (plugins.md,
  pull request 5), without a new version: the hello's `reserves`, the
  plugins state's `holder`, the radios message's `plugins` and
  `reserved`, and the `plugin` message's `reserve`. An older interface
  ignores them, and shows a refusal as any other; a newer one reads
  their absence as no plugin reserving anything. The same day, ADS-B
  (plugins.md, pull request 6), the first plugin offered, without a new
  version: its results are entities alone, an aircraft each (plugins.md,
  ADS-B). The same day, the `radio` message's `release` (plugins.md,
  pull request 5, its second half), without a new version: an older
  engine refuses it as an unknown field, and its interface does not send
  it. The same day, the plugins state's `frequency_hz`, for the Decode
  menu (plugins.md, Where the pane stands), without a new version: an
  older interface ignores it.
  On 2026-12-05, the antenna's position (plugins.md, pull request 8a),
  without a new version: the antenna position message and the
  `antenna_position` message. An older interface ignores the first; an
  older engine refuses the second as one of an unknown type, which a
  newer interface shows as any refusal. The same day, the `map` view, in
  ADS-B's `views`, without a new version: an older interface shows the
  table alone.
  On 2026-12-06, the maps' background (plugins.md, Where the online
  backgrounds stand), without a new version: the map tiles message, the
  `map_tiles` message and `GET /tiles/...`. An older interface ignores
  the first and draws Natural Earth alone; an older engine refuses the
  second as one of an unknown type. The same day, the tile file, before
  any release of the background: the `file` source, the message's
  `min_zoom`, `max_zoom`, `file` and `file_problem`, and the command's
  `file`. The same day, APRS (plugins.md, APRS, pull request 3), without
  a new version: the hello's `inputs` and a setting's `planned`, the
  plugins state's `input`, and an entity that leaves as soon as its
  plugin says so. An older interface ignores the fields, and shows
  APRS's input as the hello's `input` whatever its Listen setting
  chooses; a newer one reads their absence as a plugin of one input
  whose settings the plan does not give.
  The same day, APRS's tab (plugins.md, APRS, pull request 4), without a
  new version: the hello's `modes`, `entity_names` and `track_s`, the
  plugins state's `from_plan`, an entity's `course_deg`, `altitude_m` and
  `outlined` on the map, and a message's `says` and `frame` in the
  journal. An older interface ignores them; a newer one reads their
  absence as a plugin of any mode, whose entities are called entities,
  with tracks of two minutes, none of whose settings the plan gives.
- 5 (2026-11-10): the update state and the `update` message.
- 4 (2026-11-09): the bookmarks, the preferences and the storage state, and
  the `bookmark` and `preferences` messages. The same day, an `rtl_tcp`
  source's `address` became settable, without a new version: an interface
  leaves out the settings it does not know, and changes only those listed
  in `settable`. On 2026-11-10, the source state's `kinds` and a `source`
  message's `kind`, also without a new version: an interface that does not
  know them reads the state as before and never switches.
- 3 (2026-11-09): the demodulation settings, the `demod` and `audio`
  messages, audio frames, the channel level and squelch in spectrum frames
  (frame format 2), and the command's type in errors.
- 2 (2026-11-09): the source state, the `source` message from the interface,
  and errors. The hello no longer names the source: the state does.
- 1 (2026-11-09): hello and spectrum frames.
