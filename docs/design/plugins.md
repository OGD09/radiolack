# Plugins

Designed with the owner on 2026-12-03, one question at a time, after
0.29.6. [`scoping.md`](scoping.md) holds its summary among the milestones,
and its decision of 2026-12-03. Nothing is built yet, and the interface
gets a design of its own, with mock-ups, before any implementation
([Interface](#interface-to-design-with-mock-ups)).

Goal: decoders that Radiolack ships, each tied to the parts of the band
plan where its signals live, which turn what the receivers hear into
data: the aircraft around the antenna on a map, the sensors of the ISM
bands, APRS's packets, the images of weather satellites. Adding one
should mostly be assembling parts that the others already use.

Why: the owner sees the plugins as one of Radiolack's major features.
Radiolack shows, plays, scans and records signals today, but reads none
of the data they carry.

Rules it keeps:

- Receive-only (2026-11-08). A plugin never transmits, never opens a
  receiver itself and never turns antenna power on.
- No other radio program (2026-11-08): Radiolack starts no decoder of
  another project; its plugins are its own code.
- Tests need no receiver and reach no network; the owner checks on
  hardware.
- Protocol version 6 stays wherever a new field or message does: an
  older page ignores what it does not know, and the hello lists what the
  engine can do.
- Each pull request brings its documentation and tests.

## Decisions

Taken with the owner on 2026-12-03, in this order.

- **Homemade decoders, in Python.** A plugin is Radiolack's own code: no
  decoder of another project runs beside it (rtl_433, readsb, dump1090,
  SatDump, multimon-ng, direwolf), which keeps the decision of
  2026-11-08. Code whose licence fits GPL-3.0-or-later may be ported
  into Radiolack, as `r82xx` was from rtl-sdr: rtl_433's device
  decoders, for instance, which Debian's copyright file declares GPL-2+,
  each file's own header read before it is ported.
- **In the repository only.** The plugins ship with Radiolack and are
  tested as the rest of its code is: no plugin dropped into a folder, no
  catalog. Their interface stays internal, free to change from one
  version to the next. What differs from one Radiolack to another is
  which plugins run.
- **Three levels, all designed now.** A plugin decodes what Radiolack
  already receives (passive); the user may reserve a whole receiver for
  it (reserved); it may take a receiver at set times (scheduled). The
  owner wants the most complete system in the end: scheduling is
  designed here and built last, with its first user, the satellite
  plugin, whose needs will show what it must do.
- **The band plan says where, the plugin says how.** The band plan's
  entries name the plugin that decodes their signals. When the VFO or
  the span covers one, a discreet button suggests the plugin, and each
  plugin may be set to start by itself there, off by default. The menu
  starts any plugin anywhere.
- **The interface gets its own design, with mock-ups, before any
  implementation.** The owner's direction: tabs at the side or the top
  hold every result and visual, and can be detached to see the results
  and the spectrum and waterfall together; on an iPhone one or the
  other, but every plugin usable there.
- **Offline by default, the network as options.** Every plugin works
  without the Internet. Each use of the network is a setting of its own,
  off by default, which only this computer's interfaces change: the
  map's online tiles, fetched by Radiolack and kept in its cache, and the
  satellites' orbital elements. Feeding community sites (FlightAware,
  ADS-B Exchange, APRS-IS) is left out, to decide apart.
- **Everything feasible, in the clear.** The owner chose to leave what
  is decoded to the user's responsibility, after the risks were laid out:
  pagers and the digital voice of private networks carry private
  correspondence, which French law protects (Code pénal, article
  226-15). Radiolack never decrypts: what is encrypted stays out of
  scope. The plugins that decode private correspondence keep the
  defaults of [Private correspondence](#private-correspondence).
- **ADS-B first**, as the owner chose over APRS, knowing that its first
  step brings the reserved receiver, the map and a decoding cost at
  2.4 MS/s that the spike measures. The milestone comes after DRM and
  before v4; its interface's design may start at once.

## Design

### What a plugin is

- A Python module in `src/radiolack/plugins/`, listed in one tuple of
  the package, `PLUGINS`, as the band plans are in `bandplan.PLANS`.
- It declares its id (`adsb`) and name; its family, open or private
  correspondence; the input it takes ([Inputs](#inputs)) and the rates it
  accepts; its settings, boxes, choices and numbers with their limits,
  as a SoapySDR device's are; the results it gives and the views that
  show them.
- It receives blocks and returns results. It never touches the radio,
  the source, the files or the network itself: what it asks of the radio
  (a centre frequency, a sample rate) goes through the radio, which
  checks it.

### Inputs

- **The VFO's audio**, after the demodulator, at the audio rate, 12 kHz
  or 32 kHz in WFM: signals modulated in audio, such as APRS's AFSK.
- **A channel of the span**: a `dsp.FftFilter` shifts and resamples a
  part of the receiver's samples, as the VFO's front filter does,
  without moving the receiver or the VFO. The ISM sensors at 433.92 MHz
  then decode while the owner listens within the 70 cm band. The plugin
  names the channel's frequency, width and rate; a channel outside the
  span waits.
- **The whole receiver**: its samples as the radio reads them, at its
  rate, for a plugin that needs the span itself, such as ADS-B at
  1090 MHz and 2.4 MS/s. A passive plugin takes the span as it is; a
  reserved one sets it ([Reserved receivers](#reserved-receivers)).
- **A recording**: an I/Q recording (SigMF), decoded after the fact,
  such as a satellite's pass.

### Where a plugin runs

- In its radio's process, where the samples are: Radiolack's process for
  the first radio, the radio's own process for the others
  ([`later-milestones.md`](later-milestones.md), section 5).
- In a thread of its own, fed through a queue that holds a second of its
  input at most, the oldest blocks dropped when it falls behind: a slow
  plugin never delays the radio's blocks, its audio or its spectrum. Its
  losses are counted, shown with its state and logged at most once a
  minute, as the sources' are (`rtltcp.Losses`).
- An exception stops that plugin alone, which says why in its state and
  in the log; the radio goes on.
- A radio keeps its receiver open while one of its plugins runs, as it
  does for a scan or a recording: a plugin runs without any interface.

### Building blocks

The developer's side of the "lego": each plugin assembles blocks that
the others share, each tested alone, in `src/radiolack/plugins/`, added
as the plugins need them:

- pulses and their magnitudes: ADS-B's pulse position modulation, the
  ISM sensors' on-off keying;
- an FM discriminator; AFSK, FSK and GMSK detectors; the recovery of the
  symbol clock;
- NRZI, HDLC's frames and their bit stuffing, Manchester and pulse
  width codings;
- CRC-16 (AX.25, AIS), CRC-24 (Mode S), BCH (POCSAG), and later Viterbi
  and Reed-Solomon (the satellite).

A new decoder writes what is its own, its frames' fields and its
protocol, and takes the rest. The blocks stay in NumPy wherever it holds
the rate; a compiled part, where a spike shows one needed, follows DRM's
second package ([`later-milestones.md`](later-milestones.md), section 6).

### Results and views

- **Four kinds of results**, which each plugin uses as it needs:
  entities, kept by a key with their latest fields (an aircraft by its
  address, a sensor by its model and number), with a position when they
  have one; messages, one per frame decoded, in time order (APRS's
  packets, pages); images (a satellite's pass); and, on the map, the
  entities that have a position.
- **Views that every plugin shares** show them: a table of the
  entities, a journal of the messages, a gallery of the images, the map.
  A plugin with a need of its own may add a view, since it lives in the
  repository. Where the views sit is the interface's design.
- **Kept in memory, within limits** that each plugin sets: an entity
  leaves after a time without a frame (an aircraft after 60 s), and a
  journal keeps its latest messages (1,000 by default).
- **What lasts is saved** when the user asks, or when a plugin's own
  setting asks (the satellite's images), into the recordings folder:
  journals and images, named after their start and their plugin, so that
  the folder's list, downloads and deletions take them, with the same
  checks of free space as the recordings.
- **The antenna's position**, for the map and for ADS-B's positions
  decoded from a single frame, is typed by hand on this computer's
  interfaces and kept in its settings: never in a problem report, on the
  network or in the repository.

### The band plan's link

- An optional field, `decoder`, on the band plan's bands, channel sets
  and known frequencies, names the plugin that decodes there: the ADS-B
  band (1087.7 to 1092.3 MHz), the known frequencies of APRS (144.800 MHz
  in Europe's plan, 144.390 MHz in the Americas'), AIS 1 and 2. The plans
  keep each region's frequencies, and the plugins know none.
  `tests/test_bandplan.py` checks that each field names a plugin that
  exists.
- When the VFO or the span covers an entry with a decoder, a discreet
  button in the line under the frequency, such as "Decode APRS", starts
  its plugin; where the plugin takes the whole receiver, the button
  offers to reserve it.
- A plugin may start by itself whenever its entries come within reach:
  a setting of each plugin on each radio, off by default.
- The plugins of private correspondence are never suggested and never
  start by themselves, whatever the plan says.

### Reserved receivers

- The user reserves a receiver for a plugin from the menu or from its
  suggestion. The plugin then sets the centre frequency and the sample
  rate it needs, within the receiver's reach and rates, the gain staying
  the user's; a receiver that cannot give them refuses the reservation
  and says why.
- While it is reserved, nobody moves the receiver: tuning, rate changes
  and scans are refused on it, from this computer and from remote
  devices, naming the plugin that holds it. Its spectrum, waterfall and
  recordings go on, and its VFO tunes within the span, which never moves.
- Releasing the receiver, or stopping its plugin, brings back the
  settings it had, as a scan's end does. Removing the radio or closing
  Radiolack stops the plugin; a receiver lost while reserved is a waiting
  state, as for a scan.
- The receivers' list shows the plugin that holds each receiver, and the
  menu icon's dot shows running plugins as it shows scans and
  recordings.

### Scheduling

Designed now, built last, with the satellite plugin.

- A schedule is a reservation with a start and an end: the plugin takes
  the receiver at the start, sets it and does its work (the satellite
  records the pass's I/Q), then releases it at the end, which brings the
  receiver back.
- A satellite's passes come from its orbital elements, a propagator
  (SGP4) and the antenna's position. The elements come from a file that
  the user imports or, as an option of this computer, from CelesTrak, at
  most once a day while a schedule needs them.
- Schedules are saved and kept until the user removes them; they run
  whether or not an interface is open.
- What a pass does to a receiver in use is decided with the satellite
  plugin ([Open questions](#open-questions)).

### Start without an interface

- `--decode PLUGIN` starts a plugin at start on the first radio,
  reserving its receiver when the plugin takes the whole receiver, and it
  goes on without any interface, as `--scan` does: for the service next
  to the receiver. When it cannot start, Radiolack says why and runs on
  without it. The manual page documents it, as the tests require of
  every option.
- Without it, no plugin runs at start: one that ran when Radiolack closed
  does not come back by itself, as scans and recordings do not. Each
  plugin's settings, its start by itself included, are saved with its
  radio.

### Protocol

- The hello lists the engine's plugins with their id, name, family,
  input and views; an older page ignores the list.
- A `plugins` state per radio: each plugin's state (off, running,
  waiting for its signal, stopped by an error, and why), its settings,
  its losses, and which plugin holds the receiver.
- Commands from the interfaces: start, stop, reserve, release, the
  settings and the start by itself, each refused with its reason, as the
  scans' are.
- Results go only to the interfaces that ask for them, once a second at
  most and only when they change, as the signals found do; an image goes
  on demand, as a recording's download does.
- A page may ask for results without the spectrum and the audio, for a
  detached tab.
- A remote device starts, stops, reserves and releases plugins, changes
  their settings and sees their results, as it starts scans and
  recordings; the network options and the antenna's position stay with
  this computer's interfaces, as the recordings folder does.
- [`protocol.md`](protocol.md) changes with each of these.

### Network options

- **The map's online tiles**: off by default. Radiolack then fetches
  them from OpenStreetMap's tile servers, under their tile usage policy,
  read again before that pull request, with Radiolack's name and version
  as its user agent; keeps them in a bounded cache in
  `$XDG_CACHE_HOME/radiolack`; and serves them to the interfaces. A
  remote device never reaches the tile server, and the
  Content-Security-Policy stays as it is. The map then shows
  OpenStreetMap's attribution.
- **The orbital elements**: off by default; CelesTrak's, for the
  satellites that the plugins name ([Scheduling](#scheduling)).
- Both are settings of this computer's interfaces alone, and the problem
  report says whether each is on. No plugin sends anything else: no
  feeding, no lookups.

### Private correspondence

The plugins that decode what is addressed to someone (pages, the digital
voice of private networks and the like) keep these defaults:

- they start only from the menu: never suggested, never by themselves;
- their results stay in memory unless the user saves them, never go to
  the network, and never appear in the log or in a problem report;
- their description says, in one factual line, that intercepting, using
  or disclosing private correspondence is an offence in many countries;
- nothing encrypted is decrypted.

README.md says, in its section on the plugins, that what Radiolack
decodes is the user's responsibility.

### The map

- Offline, from Natural Earth's vector data, which is in the public
  domain: coastlines, borders, populated places and airports, simplified
  for the map's zooms into a file of `web/` of a few megabytes at most,
  its size weighed in the map's pull request.
- Drawn by the interface, with the antenna's position and range rings
  when the position is known, each aircraft with its heading and a short
  track; the online tiles go beneath when their option is on.

### Tests

- Each plugin comes with a modulator written for the tests, which makes
  its signals from known content, with noise: frames with fictitious
  identifiers (aircraft addresses, call signs, sensors), never a
  recording of real transmissions, which belong to other people and may
  be private.
- The blocks are tested alone, and each plugin end to end on its
  modulator's samples through the fake rtl_tcp program
  (`tests/fake_rtl_tcp.py`), which gains a device that serves them, as
  its `references` device serves the stations' carriers.
- The views are tested in the browsers (`tests/test_browser.py`), as the
  rest of the interface.
- `tools/measure_plugins.py` times each plugin on synthetic samples at
  its input's rate, back to back and then paced, as
  `tools/measure_listening.py` does; only the spikes read its figures.

### Packaging and platforms

- The plugins are Python and ship in the main package, which stays
  independent of the architecture; they come to Windows and macOS with
  Radiolack at v4.
- Their data files, such as the map's, ship in `web/`.
- Ported code names its source, version, commit and licence in its
  docstring, and `packaging/copyright` repeats its notice, as for
  `r82xx`.

## Interface (to design with mock-ups)

Before any implementation, the interface gets a design of its own, with
mock-ups among which the owner chooses, as for the menus (2026-11-15).
It starts from the owner's direction:

- tabs at the side or the top hold every result and visual: the tables,
  the journals, the galleries, the map;
- a tab can be detached, to see the results and the spectrum and
  waterfall together;
- on an iPhone, one or the other at a time, and every plugin usable
  there.

It settles:

- where the tabs sit, and how they share the screen with the spectrum and
  waterfall, which fill it today (2026-11-08), and with the one menu
  (2026-11-15);
- where the plugins are managed (started, stopped, reserved, set): a
  Decode menu beside Scan and Record, as proposed, or the tabs;
- what detaching is: a second native window that `window.py` opens on
  the desktop, a second window in a remote browser, each a page that asks
  the engine for results alone;
- the suggestion's button and the way a reserved receiver shows;
- the map's controls on a touch screen.

## ADS-B, the first plugin

- **Input**: the whole receiver, reserved, tuned to 1090 MHz at 2.4 MS/s
  (an RTL-SDR or a SoapySDR device), or passive, on a span that covers
  1090 MHz at 2 MS/s at least. The spike settles the rates.
- **Decoding**: Mode S frames, found by their preamble in the samples'
  magnitude, their bits read from their pulses' positions and checked by
  their CRC-24. The extended squitters (DF 17 and 18): identification,
  airborne position (CPR, from an even and an odd frame, or from one
  frame near the antenna's position), airborne velocity, altitude; DF 11
  for the addresses heard. Surface positions, Comm-B and error
  correction come later.
- **Results**: one entity per aircraft (address, call sign, altitude,
  speed, heading, vertical rate, position, signal level, frames, last
  seen), gone after 60 s without a frame; the positions on the map with a
  short track.
- **Not in it**: no database of registrations and types, whose data
  would need a licence and a size of their own; no feeding.
- **Tests**: a modulator of Mode S frames, written for the tests, with
  fictitious aircraft at the rates the spike keeps; a device of the fake
  rtl_tcp program that serves them.
- **The owner's check**: on lenovuntu, with its ADS-B antenna,
  Radiolack started with `--decode adsb`; the aircraft show in the table
  and on the map, on the desktop and on the owner's iPhone, at the
  positions that a public tracker gives them.

## After ADS-B

One plugin per step, each bringing a block or a level of its own, each
with its own pull requests, and a spike first where a cost is unknown:

1. **APRS**: the VFO's audio as input; AFSK at 1200 bauds, AX.25 and
   APRS's positions and messages; the band plan's `decoder` field and
   the suggestion's button; the journal; the stations on the map.
2. **ISM sensors** at 433.92 and 868 MHz, and 315 and 915 MHz in the
   Americas' plan: a channel of the span as input; on-off keying and FSK;
   a first set of sensors, written or ported from rtl_433 file by file;
   the table.
3. **AIS**: two channels of the span; GMSK at 9600 bauds; the ships on
   the map.
4. **POCSAG**: the first plugin of private correspondence, with its
   defaults.
5. **The map's online tiles**, as an option.
6. **Scheduling and Meteor-M**: the propagator, the orbital elements from
   a file or, as an option, from CelesTrak, the schedules, each pass's
   I/Q recorded and then decoded into images (QPSK, Viterbi,
   Reed-Solomon, the image's decompression). Python may not decode as
   the pass goes; decoding after it is enough. The NOAA satellites, whose
   APT ended in August 2025, are not in it.

Candidates after them, each decided when its turn comes: SSTV, weather
fax and NAVTEX on shortwave, FT8 and WSPR, ACARS, and digital voice in
the clear, whose vocoders' patents are checked first.

## Spike, first pull request

It answers three questions with a decoder of ADS-B's core and its
modulator, and each answer is decided here.

| Question | Passes when | If it fails |
| --- | --- | --- |
| Does a Python decoder hold ADS-B at 2.4 MS/s? | Paced at 2.4 MS/s on a scene of 1,000 frames a second, a busy sky, the decoder takes under 20% of one core, on the owner's laptop and on lenovuntu. | The measure is made again at 2 MS/s, two samples a bit. If that fails too, the owner chooses between a compiled part, as DRM's, and APRS first. |
| Does it find the frames? | It decodes at least 95% of the frames that stand 12 dB above the noise. | The demodulator is reworked within the spike, twice at most; then the owner decides. |
| Does it decode anything that was not sent? | No frame passes with content that the modulator did not send, over the whole measure. | The checks are tightened until none passes. |

## Pull requests

1. This design, with its decisions in [`scoping.md`](scoping.md).
2. The interface's design: mock-ups, the owner's choice, written into
   this file. No code before it.
3. The spike: ADS-B's decoding core, its modulator,
   `tools/measure_plugins.py`, the measure and its decisions.
4. The plugins' core: a plugin and its radio, the thread and its queue,
   the inputs, `PLUGINS`, the protocol's states and commands, the
   settings and `--decode`, with a plugin made for the tests.
5. Reserved receivers.
6. ADS-B: the spike's decoder completed, its results, the fake rtl_tcp's
   device.
7. The views and the tabs, as the interface's design chose, remote
   devices included.
8. The offline map, with the antenna's position.
9. Detached tabs, if the interface's design does not bring them earlier.

Then the plugins after ADS-B, in their order.

## Done when

ADS-B's step is done when Radiolack, started with `--decode adsb` on
lenovuntu, shows the aircraft within reach of its ADS-B antenna in a
table and on the offline map, on the owner's desktop and iPhone, at the
positions a public tracker gives them; or when the spike's report closes
the step and says why. Each plugin after it gets its own "done when",
written when its turn comes.

## Limits

- No decoder of another project runs beside Radiolack: it decodes what
  its own code decodes, fewer ISM sensors than rtl_433 knows, for one.
- No plugin from outside the repository.
- Nothing encrypted is decrypted.
- No feeding of community sites, for now.
- A reserved receiver serves nothing else, and ADS-B takes one whole.
- The offline map is coarse: coastlines, borders, places and airports.
- A satellite's images decode after its pass, not as it goes.

## Open questions

- Feeding community sites: whether, which ones and how, decided apart.
- What a scheduled pass does to a receiver in use. Proposed: the
  interfaces that show it are told a minute before and may skip the
  pass; otherwise the pass takes the receiver. Decided with the
  satellite plugin.
- A database of aircraft registrations and types: its source, licence
  and size.
- Detached tabs on Windows and macOS, whose window shells are chosen
  before v4.
