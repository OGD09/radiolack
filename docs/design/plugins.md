# Plugins

Designed with the owner on 2026-12-03, one question at a time, after
0.29.6, and its interface the same day, on mock-ups
([Interface](#interface)); APRS, its second plugin, on 2026-12-06
([APRS, the second plugin](#aprs-the-second-plugin)); the satellites,
its third, on 2026-12-08
([Satellites, the third plugin](#satellites-the-third-plugin)); SSTV,
its fourth, the same day ([SSTV, the fourth plugin](#sstv-the-fourth-plugin));
the ISM sensors, its fifth, on 2026-12-14
([ISM sensors, the fifth plugin](#ism-sensors-the-fifth-plugin)); AIS,
its sixth, on 2026-12-15 ([AIS, the sixth plugin](#ais-the-sixth-plugin));
the pagers, its seventh, on 2026-12-17
([Pagers, the seventh plugin](#pagers-the-seventh-plugin)); Meteor-M,
its eighth, with the scheduling, on 2026-12-19
([Meteor-M, the eighth plugin](#meteor-m-the-eighth-plugin)); FT8 and
WSPR, its ninth, on 2026-12-20
([FT8 and WSPR, the ninth plugin](#ft8-and-wspr-the-ninth-plugin)); LoRa,
its tenth, on 2026-12-23
([LoRa, the tenth plugin](#lora-the-tenth-plugin)); NAVTEX and the
weather fax, its eleventh and twelfth, on 2026-12-27
([NAVTEX, the eleventh plugin](#navtex-the-eleventh-plugin),
[Weather fax, the twelfth plugin](#weather-fax-the-twelfth-plugin)); ACARS,
its thirteenth, on 2026-12-28
([ACARS, the thirteenth plugin](#acars-the-thirteenth-plugin)).
[`scoping.md`](scoping.md) holds its summary among the milestones, and
its decisions. ADS-B is built, as the "Where … stands" sections say.

Goal: decoders that Radiolack ships, each tied to the parts of the band
plan where its signals live, which turn what the receivers hear into
data: the aircraft around the antenna on a map, the sensors of the ISM
bands, APRS's packets, the images of weather satellites. Adding one
should mostly be assembling parts that the others already use.

Why: the owner sees the plugins as one of Radiolack's major features.
Radiolack shows, plays, scans and records signals today, but reads none
of the data they carry.

Rules it keeps:

- Receive-only (2026-11-08, kept as behaviour on 2026-12-06). A plugin
  never transmits, never opens a receiver itself and never turns antenna
  power on. The transmit functions that an amateur licence allows are
  built behind the one gate, `radiolack.transmit.ENABLED`, False, and
  shown greyed in its settings; whatever asks to transmit, a KISS
  program's frames included, is refused at `transmit.request`
  ([`outputs-and-transmit.md`](outputs-and-transmit.md), Part 2).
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
  other, but every plugin usable there. It was designed the same day
  ([Interface](#interface)).
- **Offline by default, the network as options.** Every plugin works
  without the Internet. Each use of the network is a setting of its own,
  off by default, which only this computer's interfaces change: the
  map's online tiles, fetched by Radiolack and kept in its cache, from
  OpenStreetMap or a tile server that the user names (2026-12-06), and the
  satellites' orbital elements. Feeding community sites (FlightAware,
  ADS-B Exchange, APRS-IS) is left out, to decide apart.
- **Everything feasible, in the clear.** The owner chose to leave what
  is decoded to the user's responsibility, after the risks were laid out:
  pagers and the digital voice of private networks carry private
  correspondence, which French law protects (Code pénal, article
  226-15). Radiolack never decrypts: what is encrypted stays out of
  scope, but in LoRa's plugin, since 2026-12-23, with a key that the
  user types ([LoRa's decisions](#loras-decisions-2026-12-23)). The
  plugins that decode private correspondence keep the
  defaults of [Private correspondence](#private-correspondence).
- **ADS-B first**, as the owner chose over APRS, knowing that its first
  step brings the reserved receiver, the map and a decoding cost at
  2.4 MS/s that the spike measures. The milestone comes after DRM and
  before v4; its interface's design may start at once. The owner chose
  the same day to run its spike at once, before DRM's milestone ends.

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
  or 32 kHz in WFM: signals modulated in audio, such as APRS's AFSK,
  which may take a channel of its own instead, as its setting chooses.
- **A channel of the span**: a `dsp.FftFilter` shifts and resamples a
  part of the receiver's samples, as the VFO's front filter does,
  without moving the receiver or the VFO. The ISM sensors at 433.92 MHz
  then decode while the owner listens within the 70 cm band, and APRS
  at 144.800 MHz within the 2 m band. The plugin
  names the channel's frequency, width and rate; a channel outside the
  span waits. It comes at that rate exactly from every rate that the
  receivers offer, by a ratio whose denominator may reach 8,192
  (`core.channel_ratio`, 48/3125 from 2.5 MS/s to the pagers'
  38.4 kS/s), since a decoder that counts its symbols' samples takes no
  other; from another rate, as near as the VFO's filters come.
- **The whole receiver**: its samples as the radio reads them, at its
  rate, for a plugin that needs the span itself, such as ADS-B at
  1090 MHz and 2.4 MS/s. A passive plugin takes the span as it is; a
  reserved one sets it ([Reserved receivers](#reserved-receivers)).
- **A recording**: an I/Q recording (SigMF) of the recordings folder,
  decoded after the fact, such as a satellite's pass, in place of the
  radio's samples, by any plugin that takes the receiver or a channel
  (the owner, 2026-12-19, during Meteor-M's pull request 3): a plugin
  whose settings choose the VFO's channel or audio takes its own
  channel, one that takes the VFO's audio alone, as SSTV, or no samples
  decodes none. It is read as fast as the decoder takes it, nothing
  dropped, each stretch with its centre frequency and each block at its
  time, on which the entities age; read whole, the plugin stops, its
  results kept until it starts again. Remote devices, which do not see
  the recordings folder, start none. The receiver is neither read nor
  reserved for it.
- **A plugin's channel recorded**, beside its journal's Save, for every
  plugin that takes a channel, its own or the VFO's (the owner, the same
  day): the samples as its channel filter gives them, a far smaller I/Q
  recording than the receiver's, which it decodes again later; a
  channel that follows a satellite's Doppler is labelled with its own
  frequency and the Doppler that it followed noted beside, so that it
  decodes again as it was followed. Meteor-M records its pass so.

### Where a plugin runs

- In its radio's process, where the samples are: Radiolack's process for
  the first radio, the radio's own process for the others
  ([`later-milestones.md`](later-milestones.md), section 5).
- In a thread of its own, fed through a queue that holds a second of its
  input at most, the oldest blocks dropped when it falls behind: a slow
  plugin never delays the radio's blocks, its audio or its spectrum. Its
  losses are counted, shown with its state and logged at most once a
  minute, as the sources' are (`rtltcp.Losses`), and told to its decoder
  ([Lost samples](#lost-samples-2026-12-24)).
- An exception stops that plugin alone, which says why in its state and
  in the log; the radio goes on.
- A radio keeps its receiver open while one of its plugins runs, as it
  does for a scan or a recording: a plugin runs without any interface.

### Lost samples (2026-12-24)

Four plugins' audits found the same cause: a decoder read the samples on
either side of a loss as one signal, so that a page reached an address
never sent, FT8's slots shifted, a LoRa frame without a CRC joined two
halves and a loss of 33 ms took 18 s of a Meteor-M image at 80k. The core
now tells each decoder how much it missed, with each block:

- **`Block.lost_s`**, the seconds of its input missing before the block,
  since the previous one of the same input, each channel of a plugin of
  several channels being an input of its own. It is 0.0 exactly while the
  samples follow and for the first block; above 0 as soon as they do not,
  however little. Each loss is told once.
- **What counts**: what the source lost (`engine.Source.lost_s`): the
  oldest samples that its buffer of half a second drops for an engine
  held up, a SoapySDR device's overflow, a read that failed, a retune
  with the time it settles, a new connection or session, another
  receiver. What the plugin's queue dropped. A block that did not reach
  the decoder, whole, as while its channel lies outside the span or the
  VFO is in a mode that it does not decode. And the samples that a
  channel's filter held when it is made again, for a new rate or centre
  frequency, one at least.
- **Channels that come and go** beside a channel cost it nothing: its
  filter goes on in the next ones', in phase (LoRa's audit, 2026-12-25). It
  is made again, and the loss told, only where the filters, each on a
  transform of its own for want of a common measure of their rates, come to
  share one. A channel that leaves and comes back starts in a new filter,
  and is told what it missed.
- **What does not**: the VFO that moves, or changes mode, whose samples
  follow (`Block.frequency_hz` and `mode` tell it); and what nobody tells
  Radiolack: a receiver that loses samples without a word, a computer
  asleep, or rtl_tcp's own queue, whose oldest buffers go once Radiolack
  has not read it for longer than it holds, about 5 s at 2.4 MS/s for the
  rtl_tcp that Radiolack starts (`rtltcp._QUEUED_BUFFERS`).
- **How exact**: to a sample where Radiolack had the samples, in the
  source's buffer or the plugin's queue; by the clock elsewhere, to some
  tens of milliseconds, one sample at least.
- **Where**: before the block's first sample; in a channel, whose filter
  holds and delays the samples, up to 3 ms after it, 10 ms in the pagers'
  from 62.5 kS/s. A SoapySDR device's overflow and a loss in the VFO's
  audio may lie anywhere in the block.
- **Without a limit**: hours, after a night outside the span. A decoder
  bounds what it does with it.
- **From a recording**, 0.0 always, as nothing is dropped: what the
  recording itself lacks shows by its blocks' times, `Block.time_s` being
  there exactly the time of the block's last sample, whatever the
  channel's filter holds.
- **A late block tells no loss.** Live, `time_s` is when the radio read
  the block's last sample: after the computer was held up, the blocks
  that waited, half a second of them at most, come one after another,
  late, with nothing missing between them.

A decoder made again for new settings or a new rate goes on from the
previous one's latest block if it takes from it (`carry`), and otherwise
begins, with 0.0. What a decoder does with a loss is its own:

- **one that follows symbols** starts its search again at any loss, `if
  block.lost_s:`, what it was receiving being cut, and keeps what it had
  read whole;
- **one whose frames may come without a check** leaves out those that a
  loss cuts;
- **one that counts time or symbols far apart** puts as much silence in
  its place, `round(block.lost_s * block.rate_hz)` zeros, the remainder
  kept for the next loss where several may add up, up to a few seconds,
  and starts again beyond.

FT8, FT4 and WSPR's, the first to use it, does the last
([Where FT8 and WSPR's audit stands](#where-ft8-and-wsprs-audit-stands-2026-12-24)),
as does SSTV's
([Where SSTV's lost audio stands](#where-sstvs-lost-audio-stands-2026-12-24)),
LoRa's the last two
([Where LoRa's audit stands](#where-loras-audit-stands-2026-12-24)),
the pagers' the first
([Where Pagers' audit stands](#where-pagers-audit-stands-2026-12-24)), and
Meteor-M's writes the silence in its pass's file, up to the 18 s that the
80k mode's interleaver spans
([Where Meteor-M stands](#where-meteor-m-stands-2026-12-19)).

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
  packets, pages); images (SSTV's, a satellite's pass); and, on the map, the
  entities that have a position.
- **Views that every plugin shares** show them: a table of the
  entities, a journal of the messages, a gallery of the images, the map.
  A plugin with a need of its own may add a view, since it lives in the
  repository. Where the views sit is in [Interface](#interface).
- **Kept in memory, within limits** that each plugin sets: an entity
  leaves after a time without a frame (an aircraft after 60 s), and a
  journal keeps its latest messages (1,000 by default), of which a tab
  shows the latest 200.
- **What lasts is saved** when the user asks, or when a plugin's own
  setting asks (the satellite's images), into the recordings folder:
  journals and images, named after their start and their plugin, so that
  the folder's list, downloads and deletions take them, with the same
  checks of free space as the recordings. The journals' rule came with
  APRS ([Saved journals](#saved-journals)).
- **The antenna's position**, for the map and for ADS-B's positions
  decoded from a single frame, is typed by hand on this computer's
  interfaces and kept in its settings: never in a problem report, on the
  network or in the repository.

### The band plan's link

- An optional field, `decoder`, on the band plan's bands, known
  frequencies and unshown channels (`decoded`), names the plugin that decodes there: the ADS-B
  band (1087.7 to 1092.3 MHz), the known frequencies of APRS (144.800 MHz
  in Europe's plan, 144.390 MHz in the Americas'), AIS 1 and 2. The plans
  keep each region's frequencies, and the plugins know none.
  `tests/test_bandplan.py` checks that each field names a plugin that
  exists.
- When the VFO or the span covers an entry with a decoder, a discreet
  button in the line under the frequency, such as "Decode APRS", starts
  its plugin; where the plugin takes the whole receiver, the button
  offers to reserve it ([The suggestion](#the-suggestion)).
- A plugin may start by itself whenever its entries come within reach:
  a setting of each plugin on each radio, off by default.
- The plugins of private correspondence are never suggested and never
  start by themselves, whatever the plan says.

### Reserved receivers

- The user reserves a receiver for a plugin from the menu or from its
  suggestion. The plugin then sets the centre frequency and the sample
  rate it needs, within the receiver's reach and rates, the gain staying
  the user's; a receiver that cannot give them refuses the reservation
  and says why. A plugin may also name the narrowest analogue bandwidth
  its signals need: a receiver whose filter Radiolack chooses for the
  rate, a SoapySDR device's, takes the narrowest at or above it, or its
  widest, until the release gives the rate's own back; others keep
  theirs.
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
  recordings ([A reserved receiver](#a-reserved-receiver)).

### Scheduling

Designed on 2026-12-03 in outline, decided with the owner on
2026-12-19 with Meteor-M, its first user
([Meteor-M, the eighth plugin](#meteor-m-the-eighth-plugin)), on the
satellites plugin's passes
([Satellites, the third plugin](#satellites-the-third-plugin)).

- **The engine's scheduler**, not a plugin's: it runs whether or not an
  interface is open and whether or not any plugin runs, the satellites'
  plugin included, as long as Radiolack runs (the service next to the
  receivers). It computes the passes from the sky that the radios share
  (`sky.py`): the orbital elements, SGP4 (`orbits.py`) and the antenna's
  position. CelesTrak's option fetches the elements while a satellite is
  received automatically too, as it does while the satellites' plugin
  runs or waits.
- **A satellite received automatically**, the owner's choice over
  schedules pass by pass and over every pass without exception: an Auto
  box on the satellite's row ticks it, on a receiver, with a minimum
  elevation, 20° by default. Every pass whose highest point reaches it
  is scheduled; on the timeline, a pass may be skipped, or one below
  the minimum scheduled by hand. Saved with the settings, kept until the
  user unticks it: the satellite by its catalogue number, the receiver
  as the radios' list names it, the minimum elevation, its downlink, for
  a satellite without images whether its audio is recorded, and the
  passes skipped or added, each by its rise, forgotten once set.
- **A pass takes its receiver from its rise to its set**, above the
  horizon, as a reservation does
  ([Reserved receivers](#reserved-receivers)): nobody moves it, naming
  the pass, and its set brings back the receiver's settings and the
  VFO. A pass that the receiver does not tune to stops nothing: it is
  skipped, saying why. An imaging satellite's pass is Meteor-M's, started on
  that radio if it does not run, on the LRPT downlink chosen for that
  satellite, by default its first that Meteor-M receives, as the two
  Meteor-M that send do not always send on the same one (the owner,
  2026-12-24); any other satellite's pass is Follow by
  itself, the satellites' plugin started on that radio if it does not run:
  the receiver tuned so that the downlink lies within the span, Follow on
  the downlink that the schedule names (by default the first by its use, as
  [Follow's downlink](#follows-downlink) orders them), the plugins that run
  on the radio decoding as they do during Follow (APRS's channel, SSTV's VFO
  audio), and, when its box asks, the VFO's audio recorded through the pass
  as a user's recording is, off by default. A Follow that ends before the
  set, stopped or the VFO tuned by hand, leaves the receiver to the pass:
  the user takes it up again on that satellite alone, and Skip gives the
  receiver back (the owner, 2026-12-24). The scheduler starts no other
  plugin, and a plugin that it started goes on once the pass has set,
  holding no receiver, its results kept, until the user stops it.
  Meteor-M started so keeps the radio reading no longer than its work
  lasts: while no interface is open, the receiver closes once the pass is
  decoded and its image saved, where Save every pass asks (the owner,
  2026-12-25, over leaving it open), and opens at the next pass. A
  client's scan, recording or plugin keeps it open, a Meteor-M that a
  client started or reserved included; its images stay in its tab for the
  interfaces that open later. `PluginHost` tells its rest from its live
  field `busy` and the images being saved, 5 s after the last of them.
- **A minute before**, every interface that shows the receiver says so,
  in the status line and the satellites' tab, with Skip, which any
  client presses, remote devices included: "Meteor-M N2-4 takes
  Receiver 1 in 58 s, until 14:46". Without a Skip, the pass takes the
  receiver whatever it does, the owner's choice over giving way to a
  receiver in use and over taking it without a word: a scan stops, a
  recording stops and is kept, Follow by hand ends, a plugin that held
  the receiver waits, saying why, and takes it back at the set. Two
  passes that overlap on one receiver: the first to rise keeps it, the
  other is skipped and logged, whole: once the first has set, what is
  left of it is not received either, unless a client schedules it (the
  owner, 2026-12-24, over taking its end without being asked).
- **A receiver that is not there** at the rise: its radio removed, the
  pass is skipped, which the log and Meteor-M's journal say; the
  scheduler opens no receiver by itself. Its device gone, its radio
  still there, the pass is taken and waits for it, as it may come back
  meanwhile; when it gave nothing until the set to Meteor-M, or to the
  audio recording asked for, the log says so, and Meteor-M's journal of
  its own pass, with why the receiver waits. A SoapySDR device given
  without its serial number, as in the service's command, tells it once
  open, which nothing does before the rise when no interface shows it:
  until then the one radio of that driver counts as reading the
  satellite's receiver. Once it told, the pass goes on with the settings
  saved for that receiver, or, for another one, is given back. The
  satellites ticked before it told follow the receiver, as those ticked
  on the first RTL-SDR follow the one chosen by its serial number, alone
  plugged in. The other way round, an RTL-SDR ticked by its serial number
  and a Radiolack started again with `--rtl-sdr` alone, as the service:
  at the rise, and only then, the list of the RTL-SDR receivers plugged
  in is read from sysfs, none opened (the owner, 2026-12-25). That
  receiver alone there, the radio that opens the first one reads it and
  takes the pass; with several, librtlsdr's order is not the list's, so
  nothing is guessed and the pass is skipped. A pass skipped at its
  rise stays so, though its receiver comes back, unless a client
  schedules it.
- **The problem reports**, which the user may make public, leave out what
  is logged of the passes (one taken, skipped or given back, and its
  recordings), of Meteor-M's decoder and of the satellites' one, and say
  so; Radiolack's output has it all.
- **Interface** (chosen on clickable mock-ups on 2026-12-19): an Auto
  column in the satellites' table; on the timeline, a scheduled pass
  filled in cream, one skipped struck through, the others outlined, and
  a press on a pass opens its card, its times, highest elevation and
  directions, what will happen, with Skip or Schedule; in the
  satellites' settings, "Received automatically", each ticked satellite
  with its receiver, its minimum elevation, its downlink and, without
  images, Record the audio. On the iPhone, the pass's card is a
  sheet in Passes, with "Skip this pass". Added on mock-ups that the
  owner approved on 2026-12-25: an imaging satellite's downlink;
  Schedule on the card of a pass skipped for an overlap; Follow and Skip
  while a pass whose Follow stopped holds the receiver. Set aside: the settings in a
  card under the row; a card over the spectrum during the minute.
- **The protocol** carries the schedules, the next scheduled passes, the
  minute's notice and the commands that tick, skip and schedule, any
  client's, refused with their reason as the scans' are.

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
- A page may ask for one plugin's results without the spectrum and the
  audio, for a plugin's own window
  ([A plugin in its own window](#a-plugin-in-its-own-window)).
- A remote device starts, stops, reserves and releases plugins, changes
  their settings and sees their results, as it starts scans and
  recordings; the network options, the antenna's position and the
  local outputs ([Local outputs](#local-outputs)) stay with this
  computer's interfaces, as the recordings folder does.
- [`protocol.md`](protocol.md) changes with each of these.

### Network options

- **The map's online tiles**: off by default. Radiolack then fetches
  them from OpenStreetMap's tile servers, under their tile usage policy,
  read again on 2026-12-06, or from a tile server that the user names,
  with Radiolack's name and version as its user agent; keeps them in a
  bounded cache in `$XDG_CACHE_HOME/radiolack`; and serves them to the
  interfaces. A remote device never reaches the tile server, and the
  Content-Security-Policy stays as it is. The map then shows the tiles'
  attribution ([Where the online backgrounds stand](#where-the-online-backgrounds-stand-2026-12-06)).
- **The orbital elements**: off by default; CelesTrak's, for the
  satellites listed, the shipped file's and the user's
  ([Satellites, the third plugin](#satellites-the-third-plugin)).
- Both are settings of this computer's interfaces alone, and the problem
  report says whether each is on. No plugin sends anything else: no
  feeding, no lookups. The local outputs serve this computer's programs
  on 127.0.0.1 alone ([Local outputs](#local-outputs)): a feeder that
  the user runs may send what it reads there, Radiolack never.

### Local outputs

Decided on 2026-12-06, on the owner's word, for ADS-B first and APRS's
KISS next ([`outputs-and-transmit.md`](outputs-and-transmit.md), Part
1): a plugin serves the frames it decodes in a standard format,
on 127.0.0.1 alone, to the programs of this computer that read that
format, such as the feeders of the sites that gather ADS-B (piaware,
fr24feed, those of ADS-B Exchange, adsb.lol and airplanes.live) or a
readsb that relays them. Radiolack itself reaches no site and keeps no
account or key: the user installs, configures and runs the feeder.

- **Declared by the plugin** (`core.LocalOutput`): each output's name,
  that of its format, its label, its default port, the function that
  writes a block's frames in the format, and `connect`, which gives each
  client that connects a connection of its own for the bytes it sends
  (`OutputConnection`: `receive` for each read, which returns False to
  have the client closed, `close` once as the client goes, however it
  goes), so that a frame cut across reads is read whole, client by
  client; `Discard`, which takes everything, by default. The clients
  closed for a refused read are logged at most once a minute, with
  their count. The core keeps none of what clients send, each read
  going straight to the connection: the design's 64 KiB bound on a
  client's unread bytes is the connection's own, APRS's KISS connection
  refusing a read past 64 KiB pending, a frame past 1 KiB or more than
  100 frames within a second, reading no further in that read. The
  plugin hands the block's frames to the core in one batch
  (`Output.frames`), which writes them only while a client listens, in
  the plugin's thread.
- **Its listener** (`plugins/outputs.py`): a TCP listener per output
  turned on, on 127.0.0.1 and the port chosen, on the radio's event
  loop, so in a radio's own process too, while its plugin runs or
  waits, however it started. Each client may let 256 KiB wait at most:
  one that does not keep up is closed, never the decoder slowed, and the
  clients closed so are logged at most once a minute. An output serves
  16 clients at once (`MAX_CLIENTS`): the next is closed as it connects,
  logged likewise, so that no program spends the process's file
  descriptors. A port that
  another program holds, or that the system refuses, leaves the output
  off with the reason in its state, and the plugin decodes on.
- **A UDP output** (`core.UDP`, since FT8 and WSPR's pull request 6b):
  a format whose readers listen rather than connect, WSJT-X's network
  messages, declares a `session` in place of the writer and `connect`
  (`core.DatagramSession`), which writes a block's frames, its pulses
  and its last datagrams, and reads what comes back. Its sender
  (`outputs.DatagramSender`) sends from a port of its own on 127.0.0.1,
  connected to the port chosen on 127.0.0.1 alone, never a broadcast
  nor a multicast group, while its plugin runs or waits; port 0, which
  names no program, leaves it off and says so. A datagram sent while
  nothing listens is lost without a word; one that comes back and that
  the session refuses or fails on is left unread and logged at most
  once a minute, never its content.
- **Its settings**: off by default; on or off and the port, per output,
  saved with the radio under the plugin's settings; changed from this
  computer's interfaces alone, in the plugin's settings (Local
  outputs), or by `--output PLUGIN:FORMAT[:PORT]` at start, which saves
  them likewise; a remote device sees them and cannot change them.
- **What comes in**: read and discarded, unless the output's
  connection takes it: KISS's frames to transmit go to
  `transmit.request`, which
  refuses them while `radiolack.transmit.ENABLED` is False
  ([`outputs-and-transmit.md`](outputs-and-transmit.md), The seam).
- **ADS-B's** (`adsb.beast`, `adsb.avr`, `adsb.sbs`): Beast's binary format on port
  30005, readsb's and dump1090's, each frame with a 12 MHz count and a
  signal level, the byte that readsb squares into its power, the
  frame's pulses' amplitude against full scale; and AVR's text format on
  port 30002, `*8D4840D6202CC371C32CE0576098;` a line, without a time.
  Beast's count is the decoder's samples since the plugin started, at
  12 MHz, true across a block's frames and between blocks, but tied to
  no clock and starting again with the plugin: it serves no
  multilateration (MLAT), which needs a receiver's clock the feeders
  trust; a feeder must have MLAT off for Radiolack. And BaseStation's
  SBS lines on port 30003, as readsb writes them (`adsb.sbs_line`), a
  line per message that the decoder reads, ended by a carriage return
  and a line feed: `MSG,1` the identification's call sign, `MSG,2` the
  surface position's speed and track over the ground and, once placed,
  its position, `MSG,3` the
  airborne position's barometric altitude and, once placed, its
  position, `MSG,4` the airborne velocity's speed and track over the
  ground and vertical rate, an airspeed and a heading left out as readsb
  leaves them, `MSG,8` DF 11's all-call reply; each with when it was
  heard and when its block was read, in UTC, `~` before an address
  that is not ICAO's, and its on-the-ground flag as readsb writes it:
  `-1` for a surface position, else from DF 11's and DF 17's
  capability, `-1` on the ground, `0` airborne, and empty where it says
  neither and for DF 18. The other types, the
  surveillance replies (`MSG,5` to `MSG,7`), which the decoder does not
  read, are not written, nor are TIS-B's and ADS-R's frames, which the
  table leaves out. A frame reaches the outputs as a `Heard`, its ticks,
  its times and what the decoder read of it. readsb reading Beast from
  Radiolack stays an alternative for SBS.
- **APRS's** (`aprs.kiss`, `aprs.KissClient`): a KISS TNC over TCP on
  port 8001, where Direwolf serves it, for YAAC, Xastir, aprx and the
  iGates: every frame heard, each digipeated copy included, a KISS data
  frame on port 0 (`ax25.kiss_frame`), the frame's bytes as received
  (`ax25.Packet.frame`), FCS left out, FEND and FESC escaped. Each
  client's bytes are read as KISS frames (`ax25.KissDecoder`), each
  frame, data or a TNC's parameter, handed to `transmit.request`
  ([`outputs-and-transmit.md`](outputs-and-transmit.md), The seam),
  which refuses it, counts it in the plugins state's `refused` since the
  plugin started, which the settings show under KISS, and logs it at
  most once a minute, by `Losses`, without its content; a client that
  keeps to KISS stays connected, one that sends a frame beyond 1 KiB,
  escaped, 64 KiB without an FEND or more than 100 frames within a
  second (`KISS_FRAMES_PER_S`) is closed. `connect` takes the
  radio's id, which the seam counts by.
- `tests/test_plugin_outputs.py` serves real sockets on port 0: every
  client served, a slow one closed and logged once a minute, what
  clients send handled or discarded, a taken port, the outputs of a
  plugin that runs alone, a remote device refused, the saved outputs.
  `tests/test_adsb.py` reads Beast, AVR and SBS back apart from the
  plugin, on the test modulator's sky, and each SBS transmission type
  that it writes; `tests/test_radioproc.py` reads Beast
  from a radio's process on the fake rtl_tcp's sky, and APRS's KISS from
  its fake band, a beacon sent back refused and counted.
  `tests/test_ax25.py` writes and reads KISS against an encoder of its
  own, `tests/test_aprs.py` refuses what clients send, and
  `tests/test_transmit.py` checks the gate and the seam.

### Private correspondence

The plugins that decode what is addressed to someone (pages, the digital
voice of private networks and the like) keep these defaults:

- they start only from the menu: never suggested, never by themselves;
- their results stay in memory unless the user saves them, never go to
  the network, and never appear in the log or in a problem report: a
  decoder's error is logged and shown by its type and code lines alone,
  as its message may quote what was received;
- their description says, in one factual line, that intercepting, using
  or disclosing private correspondence is an offence in many countries;
- nothing encrypted is decrypted, but by LoRa's plugin with a key that
  the user types, which it never guesses ([LoRa's keys](#loras-keys)).

README.md says, in its section on the plugins, that what Radiolack
decodes is the user's responsibility.

### The map

- Offline, from Natural Earth's vector data, which is in the public
  domain: coastlines, borders, populated places and airports, simplified
  for the map's zooms into a file of `web/` of a few megabytes at most,
  its size weighed in the map's pull request.
- Drawn by the interface, with the antenna's position and range rings
  when the position is known, each aircraft with its heading and a short
  track; the online tiles go beneath when their option is on. Its
  controls are in [The map on a touch screen](#the-map-on-a-touch-screen).
- Its settings, set from the map itself since 2026-12-07, some shared
  by every map and some each plugin's, its buttons and its satellite
  background: [`map-settings.md`](map-settings.md).

### An entity's geometry

Since AIS's pull request 6b-2 (2026-12-16), an entity may carry, beside
its position, lines and areas that the map draws under its mark: an
AIS area notice's circle, rectangle, sector, polyline or polygon, or a
route's waypoints.

- **The engine computes the shapes**, the interface draws them: a
  plugin gives each as a `line` or an `area` of points, latitude and
  longitude, in its `geometry` field (`core.GEOMETRY_FIELD`). A circle
  is 36 points, a sector's arc a point every 10°, all on a sphere of
  the Earth's mean radius.
- **The core bounds them for every plugin** (`core.check_geometry`): 10
  shapes at most, a line of 2 to 64 points, an area of 3 to 64, each a
  pair of finite numbers within ±90° and ±180°. A plugin that gives any
  other stops, as one that gives a result JSON cannot carry does,
  rather than reach the interfaces with a shape that they cannot draw.
  They cross a radio's own process unchanged.
- **The map draws them** in the entity's colour over the map's halo,
  an area faintly filled, the selected entity's last and in the
  selection's colour; each step between two points the shorter way
  round, so that a shape across the antimeridian goes on past ±180°,
  copied 360° back to show its other part at the map's other edge
  (`map.js`'s `shapeCopies`). The table leaves the field out.
- **A rounded position's cell** is drawn while its entity is selected
  alone: one whose `position_within_km` field says how far from its mark
  it may be, LoRa's Meshtastic nodes (LoRa's audit). Several nodes share a
  cell, and their areas laid over one another would tell nothing.
- **The mark selects**, as any entity's, by a press or a finger's tap
  (24 px), and the list that asks which when a tap covers several: a
  shape is never a target of its own, so that a large area never hides
  the entities inside it.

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

## Interface

Designed with the owner on 2026-12-03, one question at a time, on
clickable mock-ups with simulated data, as the menus were (2026-11-15).
The mock-ups stay outside the repository: this section says what was
chosen. It follows the owner's direction: tabs hold every result and
visual, the results show together with the spectrum and waterfall, and
on an iPhone one or the other shows, every plugin usable there. While no
plugin runs, nothing changes: the spectrum and waterfall fill the window
(2026-11-08), and the menu icon stays where it is (2026-11-15).

### The pane

- The running plugins' tabs live in a pane at the right of the spectrum
  and waterfall, in the same window: one tab per running plugin,
  whichever receiver runs it, with the count of its results. The pane
  comes with the first plugin started and goes with the last one
  stopped.
- ADS-B's tab holds the map and the aircraft's table, one above the
  other, side by side when the pane takes the whole window. A click on
  an aircraft, on the map or in the table, selects it in both.
- The divider between the spectrum and the pane drags, so that the user
  shares the width. The pane's head ends with three buttons: the whole
  window for the pane, ⧉ ([A plugin in its own
  window](#a-plugin-in-its-own-window)), and the arrow that folds the
  pane into a handle under the speaker, which counts the results and
  opens the pane again.
- On an iPhone the pane never shares the screen: the handle opens the
  results full screen, "‹ Spectrum" goes back to the spectrum, and ADS-B
  shows its map or its table (Map | Aircraft).
- Set aside: a tab bar along the top, which takes 40 px of the
  spectrum's height while a plugin runs and shows the results beside the
  spectrum only once a tab is detached; and a rail at the left, a tab
  bar at the bottom on an iPhone, which takes 64 px of the width.

### Decode and the plugin's tab

- **Decode**, a menu entry after Record, key 5, starts the plugins;
  Receivers, Display, Settings and About move to keys 6 to 9. The name
  says what it does, where "Plugins" would suggest something to install
  apart, while every plugin ships with Radiolack.
- Decode is a launcher, one line per plugin: its state (off; running,
  and on which receiver; waiting, and why; stopped by an error, and
  why), what it takes (a whole receiver, the VFO's audio, a channel of
  the span), Start…, then Show and Stop once it runs, and the "Start by
  itself" box at the line's end, which works whether the plugin runs or
  not.
- Start… asks on which receiver, and says first what happens to each:
  reserved and set to 1090 MHz, a channel within its span decoded, a
  channel outside its span that waits; nothing tunes the VFO
  (2026-12-06). A receiver that another plugin holds is
  greyed.
- The plugins of private correspondence stand apart, under the line on
  the law, without the box: they start from Decode alone.
- Since 2026-12-19 ([scoping.md](scoping.md)), Decode has two tabs,
  Decoders and Options, the Suggestions switch and the Units on the
  second. Each line opens with the plugin's icon (`web/icons.js`,
  `decoderIcon`: the plugin's object, an aeroplane, a pin, a satellite,
  a picture, a thermometer, a ship, a pager, and a cloud for
  Meteor-M), and a switch replaces Start…, Show and Stop's Stop: on, it
  starts the plugin at once where its one way to start runs it on the
  receiver shown without reserving it; otherwise it waits half way over
  Start…'s choices, with Cancel, so that a reservation, which tunes the
  receiver, is always said before it is made; off, it stops the plugin.
  Green while the plugin runs, amber while it waits, greyed while it
  runs on another receiver alone, where Show leads. Elsewhere in this
  document, Start… names those choices.
- At Decode's foot, the Map part holds the antenna's position and the
  online tiles, which serve every map and belong to no plugin: settings
  of this computer's interfaces alone, as the recordings folder in
  Record. A remote device's Decode says where they are set.
- A start from Decode opens the pane on the plugin's tab; on an iPhone
  the menu closes and the results come to the front. Stopping the last
  plugin takes the pane away. The menu icon's dot says that plugins run.
- **A plugin's own settings live in its tab, and there alone**: the icon
  at the right of the tab's head opens them in a panel over the results,
  a sheet at the bottom on an iPhone, as the Mode and filter panel does,
  and the results follow each change at once. A plugin that does not run
  has no tab: its settings change while it runs, and stay saved with its
  radio. Stop sits in the tab's head as on the launcher's line, so that
  a plugin stops without looking for its tab; a + after the pane's last
  tab opens Decode.
- This is an exception to the decision of 2026-11-15, every setting
  behind the one menu icon: a plugin's settings stay with the results
  they act on. Decode keeps what must work while a plugin is off, its
  start and its start by itself, and what serves every map.
- Set aside: every setting in Decode, the tab's head opening the
  plugin's line there, which takes two presses to stop a plugin from its
  results; and a first form of this choice, where Decode also held a
  plugin's settings while it was off, which put them in two places.

### A plugin in its own window

- On the computer, ⧉ in the pane's head opens the shown plugin alone in
  a window of its own: from Radiolack's window, a second window of the
  application (`window.py`), which stays on Radiolack's pages and writes
  nothing to disk, as the first does; through remote access, a browser
  window. The main window folds its pane, whose handle opens it again
  with the plugin's tab still there: two views of one plugin.
- One window per plugin, ADS-B on one screen and APRS on another; ⧉
  never opens a second window for the same plugin.
- The window shows the plugin's results alone: no spectrum and no sound,
  which stays in the main window, and no menu, the plugins starting from
  Decode in the main window. The plugin's head keeps Stop and its
  settings, which are the plugin's and not the window's: every window
  follows a change.
- Stop, in the window or in Decode, stops the plugin and closes its
  window; closing the window changes nothing else, the plugin running on
  with its tab in the pane.
- Each window is a page of its own, which asks the engine for one
  plugin's results and rebuilds alone after a reload: the windows share
  no state. Closing Radiolack's main window closes the others, as
  Radiolack stops, and no plugin's window opens again at the next start.
- Nothing of it on an iPhone: no ⧉, one view at a time.
- Set aside: the whole pane moving into a window, with a chip in the
  main window that brings it back: one window with every tab, but a
  state that both windows must agree on, after a reload too, when
  WebKit's web process ends and takes both pages with it.

### The suggestion

- The button sits at the end of the line under the frequency, after the
  receiver's chip, outlined in cream with Decode's icon; nothing moves or
  blinks. On an iPhone it takes a line of its own.
- It shows on the VFO's frequency for a plugin of the VFO's audio, and
  as soon as the span covers the entry for a plugin of a channel of the
  span (ISM, and APRS, which listens on its channel by default since
  2026-12-06) or of the whole receiver (ADS-B); never for private
  correspondence. Several plugins within reach get a button
  each, the VFO's first.
- **A press starts APRS or ISM at once**: they take neither the receiver
  nor the VFO, and Stop is one press away. **ADS-B opens a card** under
  the button, as it takes the whole receiver: decode while listening,
  which takes nothing and waits when the span leaves 1090 MHz, or
  reserve the receiver; the card has its "Start by itself" too. A plugin
  that starts by itself never reserves.
- Once the plugin runs, the button becomes its chip, a green dot and its
  name, whose press shows its results; after Stop, the suggestion comes
  back.
- After a start, the pane opens beside the spectrum on a computer; on an
  iPhone the spectrum stays, and the handle counts the results.
- A switch in Decode, Suggestions, on by default, which each device
  keeps for itself, turns the buttons off.
- Europe's plan had no entry at 433.920 MHz: the ISM plugin added one,
  with its source, suggested there ([Where ISM stands](#where-ism-stands-2026-12-14)).
- Set aside: a card at every press, saying what the plugin takes, with
  Start, Cancel and "Start by itself", which takes two presses every
  time, even for APRS.

### A reserved receiver

- A receiver that nobody may move shows as one that does not tune, which
  the interface already draws: the VFO tunes within the span; zoomed
  out, beyond the span is hatched, as beyond a receiver's reach is
  today, and the pointer's tip there says "Reserved for ADS-B: a click
  tunes nothing".
- Refused, each naming the plugin: a frequency typed or a bookmark
  outside the span, a step past its edge, the scans, a mode that needs
  another rate. In Receivers, the centre frequency and the rate are
  greyed; the gain stays the user's. The status line ends with "reserved
  for ADS-B".
- **The plugin's chip takes an amber lock** in place of its green dot
  while the shown receiver is reserved, whatever the suggestions'
  switch. A press opens a card, a sheet on an iPhone, that says what the
  reservation holds, with Show ADS-B and Release. A refused gesture
  pulses the chip, and the status line says why for 6 s, as it does
  today for a frequency typed beyond a receiver's reach.
- In Receivers, the receiver's card carries an amber tag with a lock and
  the plugin's name, and Release, even while another receiver is shown;
  a plugin that decodes while listening gets a tag there.
- Release keeps the plugin running while listening, waiting when the
  span leaves its frequency; Stop, in its tab or in Decode, stops it.
  Both bring back the receiver's settings.
- The menu icon's dot shows running plugins, as it shows scans and
  recordings.
- The same on an iPhone and on remote devices, a tap in place of the
  pointer's tip.
- Set aside: a bar at the top of the waterfall, where the update notice
  shows, for as long as the reservation lasts, hours for ADS-B, with
  Show and Release and the refusals written in it.

### The map on a touch screen

- On an iPhone, ADS-B's map fills the screen, and its table is one press
  away (Map | Aircraft).
- A pinch zooms in or out, a drag moves the map, a double tap zooms in.
- A tap on an aircraft chooses it, within a finger's width: its details
  open at the screen's foot, and × or a tap elsewhere closes them. When
  several aircraft lie under the finger, a short list asks which,
  nearest to the finger first, six at most.
- **+, − and back to the antenna** stay at the right, halfway up, always
  shown, 44 px each: one finger does everything, the thumb of the hand
  that holds the phone too, and the pinch, a gesture of two fingers, has
  the one-finger equivalent that WCAG 2.5.1 asks for.
- North stays up, without rotation; the scale sits at the bottom left.
- On the computer, the mouse drags, the wheel zooms, a double click
  zooms in, and the same three buttons stay.
- Set aside: gestures alone, a two-finger tap zooming out and the button
  back to the antenna shown once the map has moved, which clears the map
  as phones' map applications do but takes two fingers to zoom out.

## ADS-B, the first plugin

- **Input**: the whole receiver, reserved, tuned to 1090 MHz at 2.4 MS/s,
  or 3.2 MS/s where the receiver keeps that rate without losing samples
  (an RTL-SDR or a SoapySDR device), or passive, on a span that covers
  1090 MHz at 2.4 MS/s at least: 2 MS/s is out (the spike's
  [Result](#result-2026-12-03)). Reserved, it asks for 2 MHz of analogue
  bandwidth at least: on an RSPdx-R2 at 2.4 MS/s, with the antenna and
  the gain unchanged, the 1.536 MHz filter that the rate alone gives
  decoded 32 frames of one aircraft and 5 MHz 78, the two alternated
  every 2.5 s for three minutes (2026-12-05); the SDRplay's own DC
  correction changed nothing.
- **Decoding**: Mode S frames, found by their preamble in the samples'
  magnitude, their bits read from their pulses' positions and checked by
  their CRC-24. The extended squitters (DF 17 and 18): identification,
  airborne position (CPR, from an even and an odd frame, or from one
  frame near the antenna's position), airborne velocity, altitude; DF 11
  for the addresses heard; one bit of an extended squitter corrected,
  within the spike's limits; surface positions since 2026-12-10
  ([Where ADS-B's surface positions stand](#where-ads-bs-surface-positions-stand-2026-12-10)).
  Comm-B comes later.
- **Results**: one entity per aircraft (address, call sign, altitude,
  speed, heading, vertical rate, position, signal level, frames, last
  seen), gone after 60 s without a frame; the positions on the map with a
  short track. Since 2026-12-17, each of its fields a minute after the
  latest message that told it
  ([Where ADS-B's audit stands](#where-ads-bs-audit-stands-2026-12-17)).
- **Not in it**: no database of registrations and types, whose data
  would need a licence and a size of their own; no feeding.
- **Tests**: a modulator of Mode S frames, written for the tests, with
  fictitious aircraft at the rates the spike keeps; a device of the fake
  rtl_tcp program that serves them.
- **The owner's check**: on the computer next to the receivers, with its
  ADS-B antenna, Radiolack started with `--decode adsb`; the aircraft show
  in the table and on the map, on the desktop and on the owner's iPhone,
  at the positions that a public tracker gives them.

## After ADS-B

One plugin per step, each bringing a block or a level of its own, each
with its own pull requests, and a spike first where a cost is unknown:

1. **APRS**: the VFO's audio or a channel of its own as input; AFSK at
   1200 bauds, AX.25 and APRS's formats; the band plan's `decoder` field
   and the suggestion's button; the journal and its saving; the
   stations on the map. Designed on 2026-12-06
   ([APRS, the second plugin](#aprs-the-second-plugin)).
2. **The map's online tiles**, as an option: brought forward on the
   owner's choice, OpenStreetMap's, a custom server's and a tile file's
   done on 2026-12-06 ([Where the online backgrounds stand](#where-the-online-backgrounds-stand-2026-12-06)).
3. **The satellites**: the propagator, the orbital elements from a file
   or, as an option, from CelesTrak, the passes and the VFO following
   the Doppler, the ISS first, and the APRS uplink greyed; brought
   forward on 2026-12-08, from the owner's wish to listen to the ISS
   ([Satellites, the third plugin](#satellites-the-third-plugin)).
4. **SSTV**, right after the satellites, on the owner's word
   (2026-12-08): the ISS's events, shortwave and 2 m, and the gallery of
   images; designed the same day
   ([SSTV, the fourth plugin](#sstv-the-fourth-plugin)).
5. **ISM sensors** at 433.92 and 868 MHz, and 315 and 915 MHz in the
   Americas' plan: a channel of the span as input, or the receiver
   reserved; on-off keying and FSK through one chain of pulses; weather
   stations, probes, tyres, meters and remote controls, written from
   public documents or ported from rtl_433 file by file; a decoder that
   the user describes; the grouped table. Designed on 2026-12-14
   ([ISM sensors, the fifth plugin](#ism-sensors-the-fifth-plugin)).
6. **AIS**: two channels of the span, or the receiver reserved; GMSK at
   9600 bauds; the ships on the map, coloured by type; NMEA and JSON
   outputs. Designed on 2026-12-15
   ([AIS, the sixth plugin](#ais-the-sixth-plugin)).
7. **Pagers**: POCSAG, the first plugin of private correspondence,
   with its defaults; a flat channel that follows the VFO; FLEX after
   it in the same plugin, designed apart. Designed on 2026-12-17
   ([Pagers, the seventh plugin](#pagers-the-seventh-plugin)).
8. **Scheduling and Meteor-M**: the schedules and Follow by itself, on
   the satellites' passes, each pass's I/Q recorded and then decoded
   into images (QPSK, Viterbi, Reed-Solomon, the image's
   decompression). Python may not decode as the pass goes; decoding
   after it is enough. The NOAA satellites, whose APT ended in August
   2025, are not in it. Designed on 2026-12-19
   ([Meteor-M, the eighth plugin](#meteor-m-the-eighth-plugin),
   [Scheduling](#scheduling)).

The VFO's voice transmission follows SSTV, on the owner's word
(2026-12-08): a design step that amends
[`outputs-and-transmit.md`](outputs-and-transmit.md), behind
`transmit.ENABLED` and greyed as its safeguards require; the
satellites' voice uplinks wait for it
([`outputs-and-transmit.md`](outputs-and-transmit.md)).

Candidates after them, each decided when its turn comes: digital voice in
the clear, whose vocoders' patents are checked first. Weather fax and
NAVTEX on shortwave, FT8 and WSPR, and ACARS were among them, and have
been chosen since:

9. **FT8 and WSPR**, the first of them, chosen by the owner on
   2026-12-20: its own channels on every FT8 and WSPR frequency of the
   span, several for one plugin, the slots on UTC and the clock that
   the signals correct, the stations on the map with their great
   circles, WSJT-X's UDP output, WSPR's band hopping, and FT8's and
   WSPR's transmission built and greyed; FT4 after them
   ([FT8 and WSPR, the ninth plugin](#ft8-and-wspr-the-ninth-plugin)).
10. **LoRa**, added on the owner's word on 2026-12-14, during ISM's
    design: LoRa APRS, then Meshtastic and LoRaWAN, with the keys that
    the user types, which the entry of 2026-12-14 left out; LoRa APRS's
    transmission built and greyed. Designed on 2026-12-23
    ([LoRa, the tenth plugin](#lora-the-tenth-plugin)).
11. **NAVTEX**, then 12. **the weather fax**, chosen by the owner and
    designed on 2026-12-27: the coast stations' messages, and the weather
    charts, received only
    ([NAVTEX, the eleventh plugin](#navtex-the-eleventh-plugin),
    [Weather fax, the twelfth plugin](#weather-fax-the-twelfth-plugin)).
13. **ACARS**, chosen by the owner and designed on 2026-12-28: the
    messages between aircraft and their airlines, classic then VDL Mode 2,
    of the private family, received only
    ([ACARS, the thirteenth plugin](#acars-the-thirteenth-plugin)).

Added on the owner's word on 2026-12-14 too, each to be designed apart
before any code:

- **Scripting**, the user's code run on the frames in a tab of the
  user's own, with maps: how such code is confined, what paired devices
  may do with it, and the decision that the plugins live in the
  repository alone, settled first.
- **AI agents** that help the user script inside Radiolack, the owner's
  wish for the future: with scripting, and with the network's option
  that an online model would need, Radiolack staying offline by
  default.

## Spike, first pull request

It answers three questions with a decoder of ADS-B's core and its
modulator, and each answer is decided here.

| Question | Passes when | If it fails |
| --- | --- | --- |
| Does a Python decoder hold ADS-B at 2.4 MS/s? | Paced at 2.4 MS/s on a scene of 1,000 frames a second, a busy sky, the decoder takes under 20% of one core, on the owner's laptop and on the computer next to the receivers. | The measure is made again at 2 MS/s, two samples a bit. If that fails too, the owner chooses between a compiled part, as DRM's, and APRS first. |
| Does it find the frames? | It decodes at least 95% of the frames that stand 12 dB above the noise. | The demodulator is reworked within the spike, twice at most; then the owner decides. |
| Does it decode anything that was not sent? | No frame passes with content that the modulator did not send, over the whole measure. | The checks are tightened until none passes. |

### Result (2026-12-03)

Measured on the owner's laptop and on the computer next to the receivers
([`scoping.md`](scoping.md), Spike 11 result, for the scene and the
tables). The owner settled its rules on 2026-12-04.

- **Nothing that was not sent.** None of the 70,189 frames returned, the
  2,900 corrected included, carried content that the modulator did not
  send: the third rule passes.
- **The frames found fail the second rule at 2.4 MS/s**: 69.2% of the
  frames alone 12 dB over the noise, 83.0% with one bit corrected,
  against 95%, after the two reworks that the rule allows; 98.7% from
  15 dB. The frames lost are lost in their bits: a half bit spans 1.2
  samples there, and even told every neighbouring bit and the frame's
  amplitude, the same reading of the magnitudes finds 76% at 12 dB.
  3.2 MS/s finds 98.3% at 12 dB, 99.3% with the correction.
- **2 MS/s is out**: 41.0% at 12 dB, and 90.9% even at 30 dB.
- **The processor time passes the first rule's 20% back to back** on both
  computers, 8.2 and 6.0% of one core at 2.4 MS/s, and fails it paced on
  the laptop, 34.6%, where the processor slows down between blocks: kept
  at speed by a busy loop on its other core, the paced decoder took 8.5%.
  Spike 7 decided that back to back measures the work; the rule's
  "paced" went against that decision. Every paced block fitted its
  33 ms but one, 34.1 ms.
- **The correction**, `FrameFinder(rate, correct=True)`, which the design
  left for later, is built: one bit of an extended squitter, among the
  frame's three closest decisions, for an address heard without
  correction in the last minute. It adds 14 points at 12 dB.

Decided on 2026-12-04 by the owner: the first rule reads the work, back
to back, as spike 7 decided, and paced tells whether a block fits its
period; the second asks 95% of the frames 15 dB over the noise at
2.4 MS/s, and ADS-B takes 3.2 MS/s where a receiver keeps it without
losing samples; ADS-B's first step keeps the correction; the decoder
stays Python. So read, the spike passes its three rules.

### Where the core's audit stands (2026-12-17)

The audit of the plugins' shared core (pull request `fix/socle-audit`)
changed what follows; the owner chose the bound and the map's fit.

- **Entities**: 5,000 at most per plugin (`core.ENTITIES_MAX`), those
  without news the longest leaving first, the log saying how many at
  most once a minute, never which: a flood of made-up stations, AIS's
  random MMSIs for one, no longer grows the results past what a radio's
  process may send (16 MiB), which ended that process. A message beyond
  that bound is now left out and logged by its sender rather than
  ending the channel.
- **An interface behind**: the results and what a plugin shows that
  wait to go out merge into one message per plugin
  (`engine.Subscription`), never dropped as the eight replies kept are:
  no journal line, reset or image row is lost.
- **A stopped plugin**: one stopped by an error keeps its entities until
  it starts again; a start waits a fifth of a second at most for the
  block that a stopped run still decodes, and is refused, saying so,
  while a decoder stuck in it holds its thread, so that threads never
  pile up.
- **A reservation**: kept, with the band plan's frequency, once the
  source learns which receiver it reads; a plugin whose settings give
  no frequency waits, saying why, and the plugins state stays whole.
- **A text setting**: 61,440 bytes at most written in JSON, so that the
  command that carries it fits a client's message; the described
  protocols' card says so before sending.
- **Private plugins**: a decoder's error logged and shown by its type and
  code lines alone ([Private correspondence](#private-correspondence)).
- **Tiles**: refused to another site's page (`Sec-Fetch-Site`).
- **The map**: drawn again only when what it shows changes; fitted to
  the entities until the user moves it, as the map's design says; a
  position's letters tie each number to its axis, a pair given longitude
  first read in order; its data loaded again after a failure; focus,
  keys, contrast and the pane's Escape and focus fixed.

### Where the core stands (2026-12-04)

- `plugins/core.py` declares a plugin (`Plugin`, its `Setting`s, the
  channel it takes, `ChannelInput`), loads those that `PLUGINS` names,
  each a module whose `PLUGIN` declares it, and runs one
  (`PluginRun`): its thread, its queue of a second, its losses through
  `rtltcp.Losses`, its decoder made again for a new rate or new settings,
  but Save every image, which the host alone reads, a decoder dropped
  while its plugin runs giving what it still holds through its `finish`
  (SSTV's image being received, cut short), and the next one made while
  it runs taking, once that one is finished, what outlasts a decoder
  through its own `carry`, an opt-in (the counts of ADS-B's frames,
  APRS's packets, the ISM sensors' frames, AIS's messages and the
  pagers' pages, which restart only with the plugin, with what they know
  of each entity: an aircraft's positions and frames to pair, a
  station's telemetry names and a vessel's look, within the same bounds
  and times, an aircraft's frames to pair at their times, which a new
  rate leaves right; what serves the decoding alone starts again: SSTV's
  image that ended, which an FSK ID after a change of Mode no longer
  amends, AIS's NMEA sequential ID and its unread frames' log line,
  ADS-B's count of samples for Beast's ticks, and the ISM chain's frames
  read again within `SAME_FRAME_S`), and one whose work outlasts its
  input going on with it through its own `idle`, an opt-in too, called
  once a second while no block reaches it (Meteor-M's pass, which its
  receiver leaves at the set),
  a channel's `dsp.FftFilter` in the plugin's thread, what each input
  missed between two blocks (`_Missed`, since 2026-12-24,
  [Lost samples](#lost-samples-2026-12-24)), its states, and its
  results (`Results`): entities by key, gone after the plugin's time
  without news, 5,000 at most, and its latest messages.
- `plugins/host.py` holds a radio's plugins: the plugins state, the
  `plugin` message and its refusals, the settings saved with the radio,
  and the results sent to the interfaces that follow them, at once, then
  at most once a second when they changed, every entity and the messages
  since. The radio hands it each block as read and the VFO's audio, which
  it computes while an audio plugin runs, and reads without any interface
  while a plugin runs or waits. A radio in a process of its own loads the
  same modules and runs its plugins there; their results cross to
  Radiolack's process as its other replies do.
- Reserved receivers, in the engine and the protocol (pull request 5,
  its first half): a `receiver` plugin declares where it tunes a
  receiver of its own (`Reservation`: a centre frequency and its rates,
  the one it prefers first, and since 2026-12-05 the narrowest analogue
  bandwidth it needs, `engine.Source.widen_bandwidth`), which its settings may place. The
  `plugin` message's `reserve` starts it if off and tunes the receiver
  at the first rate the receiver takes, or refuses saying why; the radio
  then refuses, from every interface and naming the plugin, whatever
  would move the receiver ([Reserved receivers](#reserved-receivers)),
  and the plugins state and the radios' list name the plugin that holds
  it. Release, the plugin's stop, after an error too, the radio's
  removal and Radiolack's end bring back the centre frequency, the rate
  and the VFO's frequency; the settings saved meanwhile are those of the
  reservation's start. Settled while building it: the VFO, outside the
  new span, comes a quarter of it above the centre, as a receiver's
  first VFO; the holder's settings that would tune it elsewhere were
  refused until it was released, then move the receiver in place since
  the owner's first try of 0.30.0 (2026-12-04), where ADS-B's sample rate
  was refused while it held the receiver, its home staying that of the
  reservation's start and a move the receiver refuses changing nothing;
  an I/Q recording keeps its rate, so a
  reservation that needs another is refused; a receiver whose source
  learns, once reserved, which receiver it reads, as an RTL-SDR's does
  once rtl_tcp answers, comes back where it was, takes its own saved
  settings, which become the reservation's home, and is reserved again,
  or released, the plugin running on, when it refuses (changed with
  ADS-B, whose `--decode` reserves before rtl_tcp answers).
- `PLUGINS` offers ADS-B ([Where ADS-B stands](#where-ads-b-stands-2026-12-04)).
  `tests/probe_plugins.py`, never shipped, declares a plugin for each
  input, one that a test holds back to fill its queue and one that
  reserves its receiver.
- Left for later: the recording input (the satellite), the band plan's
  `decoder` field and the suggestion, the start by itself, and what
  lasts saved in the recordings folder; the views and Decode came with
  pull request 7a ([Where the pane stands](#where-the-pane-stands-2026-12-04)).

### Where ADS-B stands (2026-12-04)

- `plugins/adsb.py` reads the frames that `mode_s.FrameFinder` finds,
  now with each frame's amplitude: DF 17, DF 18 with CF 0 or 1 (another
  address, its key starting with "~"; TIS-B and ADS-R, of others, left
  out) and DF 11; the call sign, the barometric altitude in 25 ft steps
  or Gillham's code, the airborne position by CPR, the velocity over
  the ground or through the air, supersonic included, and the vertical
  rate. The GNSS height of type codes 20 to 22 is left out, their
  position read.
- A position comes from an even and an odd frame within 10 s, then from
  each frame near the aircraft's latest position, within a minute; one
  farther than 1,000 kt and 2 NM allow is left out, and a pair starts
  again. A position placed a minute ago or longer is stale, as readsb
  and tar1090 hold it (2026-12-09, after an aircraft at the edge of
  reach stayed minutes where its positions stopped coming): the entity
  loses `latitude` and `longitude` through `Output.cleared`, keeping its
  other fields, so that the map no longer draws it, its track ends, and
  the table shows no position; a jump left out keeps the latest position
  until then. A single frame near the antenna waits: Decode's Map part sets
  the antenna's position since 8a, but a pair comes within a second or
  two from an aircraft heard well, and a single frame decoded near the
  antenna is wrong for an aircraft beyond 180 NM, a reach that a good
  antenna on a hill exceeds, which the pair's global decoding never is
  ([Where the map stands](#where-the-map-stands-2026-12-05)).
- Each aircraft is an entity keyed by its address: `address`,
  `callsign`, `altitude_ft`, `speed_kt` with `speed_type`,
  `track_deg` or `heading_deg`, `vertical_rate_ft_min`, `latitude`,
  `longitude`, `level_dbfs`, the pulses' amplitude below full scale, and
  `frames`; aviation's units, which the interface may convert. No
  message: a busy sky brings hundreds of frames a second, which a
  journal would not show. Its views are the map and the table (8a).
- Its settings: Correct one bit, on, and the sample rate when reserved,
  2.4 MS/s, or 3.2 MS/s then 2.4 MS/s where the receiver refuses it: the
  engine cannot know beforehand whether a receiver keeps 3.2 MS/s
  without losing samples, an RTL-SDR over a network rarely does, so the
  owner chooses, on the owner's yes to the outline. Passive, it takes a
  span holding 1090 MHz at 2.4 to 3.2 MS/s.
- `--decode PLUGIN`, repeated for several, starts each on the first
  radio at start, reserving the receiver for a plugin that may reserve
  it, and says why one cannot start; the service's command leaves it
  out, which would reserve every installation's receiver.
- The test modulator writes the call sign, CPR positions, altitudes and
  velocities apart from the plugin, the longitude zones from their
  formula where the plugin reads a table of their edges, and flies
  fictitious aircraft (`Flight`, `Traffic`), which the fake rtl_tcp
  program's `adsb` device serves at 1090 MHz.
- Until the pane, `tools/watch_plugin.py` prints a plugin's entities
  from a Radiolack that runs, reading only, for the owner's check on the
  computer next to the receivers; the table and the map of the
  [Done when](#done-when) come with 7 and 8.

### Where the reserved receiver's interface stands (2026-12-04)

- `web/reservation.js` names the plugin that holds the receiver shown,
  from the radios' `reserved` and the hello's `plugins`, and what is
  said of it; the interface then draws the receiver as one that does
  not tune ([A reserved receiver](#a-reserved-receiver)): the VFO
  within the span, beyond it hatched, the pointer's tip "Reserved for
  ADS-B: a click tunes nothing", and the status line ending with
  "reserved for ADS-B".
- A frequency typed or a bookmark outside the span, or a step past its
  edge, is refused before anything is sent, the head of the status line
  saying why for 6 s; a refusal from the engine that names a
  reservation goes there too, beside its usual place.
- In Receivers, the source settings that a reservation holds are
  greyed, the engine's `RESERVATION_KEEPS` alone left, which the tests
  compare, with "Change device…" and the device list; the scans' Start,
  Current window and Calibrate are greyed too, saying "Receiver 1 is
  reserved for ADS-B: release it to scan.", rather than send what the
  engine refuses: a departure from the design's list, which named the
  scans among the refusals, as a greyed control that says why is
  plainer than a refusal after a press.
- Each card carries the holder's amber tag with its lock and Release,
  and a tag per plugin that runs without holding it; Remove's
  second press names the plugins it stops. Release on another
  receiver's card needed the protocol: the `radio` message's `release`,
  which the engine passes to that radio as the plugin message's
  `reserve` false, its process's included.
- The menu icon's dot is green while a plugin runs on any receiver, as
  for a scan.
- The plugin's chip, its lock, its card and the pulse at a refused
  gesture came with the pane (7a), as decided.

### Where the pane stands (2026-12-04)

Pull request 7a, the computer's half of 7 ([Interface](#interface)):

- `web/plugins.js` says what the interface shows of the plugins, with no
  DOM: Decode's lines, the receivers that Start… offers and what happens
  to each, the results kept, the table's columns, cells and order, the
  journal's lines, a setting's value as typed, the chips and the lock's
  card. `web/pane.js` draws them and sends the plugin messages.
  `stream.js` decodes the hello's whole entries, the plugins state and a
  plugin's results, and follows every plugin's results on the radio
  shown, again once it shows another.
- **Decode**, after Record, key 5, Receivers to About moving to 6 to 9:
  a line per plugin, its state, its input and where it decodes, then
  Start…, or Show and Stop. Start… lists the receivers, each with what
  happens there or why it cannot start: reserved and set to the
  plugin's frequency, a receiver that does not tune decoding its span,
  another plugin holding it. The plugins state gained each plugin's
  `frequency_hz` for that, the centre of the receiver it reserves or its
  channel's, an addition that an older interface ignores.
- **The pane** at the right of the window, `--pane-w` wide, the
  spectrum and waterfall taking the rest: one tab per plugin that runs,
  waits or stopped after an error, the count of its results, + for
  Decode, the divider that drags and takes the arrow keys, the whole
  window and the fold into the handle under the speaker. Below 720 px the
  pane took the whole window, its arrow giving it back to the spectrum,
  until 7b ([Where the iPhone's pane stands](#where-the-iphones-pane-stands-2026-12-04)). The tab's head: the state, the receiver and, while held,
  its centre and rate, Stop and the settings' icon, whose panel lies over
  the results; a field being typed in keeps its text while another
  interface changes a setting. The views: the table, sortable, with how
  long ago each entity was heard, and the journal, the latest first.
- **The chips** after the receiver's, a green dot or the holder's amber
  lock, whose card says what the reservation holds, with Show and
  Release; a refused gesture, the interface's or the engine's, pulses it.
- **A press holds what it lands on** (`#startPress`, 2026-12-25): a
  button drawn again between a press and its release loses its click, so
  that Decode's lines, the tabs, the head, the results, the settings, the
  chips, the handle and the cards wait for the press's end, 3 s at most
  (`PRESS_HOLD_MS`), then are drawn again. The click acts by what its
  button showed, and does nothing once another tab, or another
  receiver, took its place.
- Departures, on the owner's choice (2026-12-04): the pane shows the
  plugins of the receiver shown only, where the design gave a tab to each
  plugin whichever receiver runs it, as the protocol's plugin message,
  plugins state and results are the radio shown's; Decode says on which
  receiver another runs, and Show and Start… show that receiver first.
  With one receiver per Radiolack, the owner's case, nothing differs.
  "Start by itself", which needs the engine's start at start, waits for
  its own pull request, and the pane's width, fold and whole window are
  the page's, not saved.
- Fixed with it: a plugin that may reserve its receiver, released or
  started passive, now waits while its frequency lies outside the span,
  "1090.000 MHz lies outside the span", as the design says, where it
  said it ran.
- Left for 7b and later: the iPhone's layout, the suggestion's button,
  the map (8) and a plugin's window (9).

### Where the iPhone's pane stands (2026-12-04)

Pull request 7b, the iPhone's half of 7 ([The pane](#the-pane)):

- One view at a time, the results or the spectrum, on a phone and in any
  window narrower than 720 px, a phone on its side included (a touch
  screen less than 500 px high): `pane.js`'s `ONE_VIEW`, which sets the
  page's `one-view` class that the style sheet follows.
- There the results come only when this interface asks for them: a
  start from Decode, Show, a plugin's chip, the lock's card's Show or
  the handle, which opens them over the whole screen. A plugin started
  elsewhere, by `--decode` or another interface, or already running when
  the page loads, leaves the spectrum, and the handle under the speaker,
  a finger's size on a touch screen, counts its results: the design said
  so of the suggestion's start, and a start that another device made
  would otherwise take this one's screen.
- "‹ Spectrum" opens the tab bar and goes back to the spectrum, in place
  of the whole window's button and the fold's arrow.
- The plugin's settings and the lock's card rise from the bottom edge,
  the width of the screen, over a scrim that a press closes them on and
  that keeps the press from the spectrum, as the Mode and filter panel
  does; the settings put the focus on their close button on a touch
  screen, where a field would bring the keyboard up over them.
- A menu that opens while the pane takes the whole window, from + or a
  key, would lie under it, unseen: the pane gives way, folded on one
  view and sharing the window again on a computer, which fixes 7a's +
  in the whole window.
- Map | Aircraft came with the map's touch screens (8b,
  [Where the map's touch screens stand](#where-the-maps-touch-screens-stand-2026-12-05)):
  a tab without a map shows its results as on the computer, ADS-B's
  table scrolling sideways.

### Where the map stands (2026-12-05)

Pull request 8a, the map on the computer and in remote browsers ([The
map](#the-map)), split from its touch screens (8b) on the owner's choice:

- **The data**: Natural Earth's 1:10m coastlines, land borders,
  populated places and airports, public domain, taken from the
  repository `nvkelso/natural-earth-vector` at a commit that
  `tools/build_map.py` names, which reduces them into `web/map-lines.bin`
  (1.65 MB: the lines within 0.002 degrees, and within 0.05 degrees for
  views wider than 30 degrees of longitude, in steps of 0.0001 degrees
  as varints) and `web/map-places.json` (270 kB: 7,342 places and 893
  airports, names in ASCII). The owner chose 1:10m over 1:50m, whose
  coasts are coarser near the antenna for the third of the size. The
  interface reads them once, at the first map shown; the package grows
  by about 2 MB.
- **The antenna's position**, typed in Decode's Map part on this
  computer's interfaces, in decimal degrees, a pasted "latitude,
  longitude" filling both fields: the protocol's `antenna_position`
  command, refused from a remote device, and state, sent to every
  interface, remote ones included, whose Decode shows it read-only and
  says where it is set. Rounded to five decimals, about a metre, kept in
  `settings.json` alone: never in a problem report, the repository or
  any request to the network. The online tiles came with their own pull
  request (2026-12-06).
- **The drawing**: Web Mercator on a canvas, north up, drawn again only
  when something changed, as WebKitGTK paints on the processor; the
  coasts and borders, the places by rank as the view narrows, the major
  airports from zoom 6 and the others from 8, their labels never over
  one another; the antenna with range rings at 50, 100, 150, 200 and
  250 NM; each aircraft an arrow along its track, or its heading
  without one, a circle without either, with its call sign and, once
  selected, its altitude, the labels that would cover another's left
  out, the selected one's first; its track over the latest two minutes;
  the scale in nautical miles; Natural Earth's credit.
- **The view**: centred on the antenna at its first position; without
  one, fitted to the aircraft until the user moves it. The mouse drags,
  the wheel zooms at the pointer, a double click zooms in; +, − and back
  to the antenna, 44 px each, at the right halfway up; the arrow keys
  move the focused map by a quarter of its size, + and − zoom.
- **The selection**, in this interface alone: a click within 12 px of
  an aircraft selects it, a click elsewhere clears it, and the row's
  call sign, a button, selects it from the table and centres the map on
  it, which answers WCAG 2.2's criterion 2.5.7 without a drag.
- **Left for later**: the single frame near the antenna ([Where ADS-B
  stands](#where-ads-b-stands-2026-12-04)). The touch screens came with
  8b, the next section, and the online tiles on 2026-12-06 ([Where the
  online backgrounds stand](#where-the-online-backgrounds-stand-2026-12-06)).

### Where the map's touch screens stand (2026-12-05)

Pull request 8b, [The map on a touch screen](#the-map-on-a-touch-screen):

- **One view at a time** (`ONE_VIEW`): Map | Aircraft above ADS-B's
  results shows the map, which takes the rest of the screen, or its
  table; the map first. A call sign's press in the table brings the map
  back, centred on that aircraft in the part that its details leave
  clear.
- **The gestures**, on the map's canvas through pointer events: a finger
  drags; a second finger starts a pinch, whose zoom follows the
  distance between them and whose midpoint keeps the world point that
  lay under it (`pinchView`), the finger left dragging on without
  choosing; a double tap zooms in where it lands, its second press
  within 300 ms of the first lift and 30 px of it (`isDoubleTap`), the
  measure that phones use, as a lift-to-lift measure failed when a busy
  page delayed the lift; the browser's own double click, which a double
  tap may also bring, zooms only after a mouse's press.
- **+ and −** dim at the zoom's limits through `aria-disabled`, which,
  unlike `disabled`, leaves a focused button its focus.
- **A tap** chooses within 24 px; one aircraft there is selected, and
  several, six at most, the nearest first, fill a list at the map's
  foot, "Which aircraft?", none selected meanwhile; a press elsewhere on
  the map, or ×, closes it. A mouse's click still selects the nearest
  within 12 px, without a list.
- **The details**, on one view while the map shows: the selected
  aircraft's call sign, or else its address, and the table's columns
  that it has, with when it was last heard, at the map's foot, clear of
  the buttons at the right; × or a tap elsewhere closes them. The foot's
  head and its × stay while "Seen" moves every second, which would
  otherwise take the focus away from ×.
- **The range rings' labels** show only 14 px clear of the ring's
  inside them, which 8a piled onto one another as the view widened.

### Where the online backgrounds stand (2026-12-06)

Asked by the owner after ADS-B's step, as a choice in Decode's Map part
that keeps Natural Earth by default; designed with the owner the same day
in two pull requests, this one first:

- **The choice**: Background, under the antenna's position: Natural
  Earth (offline), OpenStreetMap (online) or a custom tile server
  (online), set from this computer's interfaces alone, as the network
  options are, and shown read-only on a remote device. A custom server is
  an address holding `{z}`, `{x}` and `{y}`, in the order the server
  takes them (Esri's `{z}/{y}/{x}` for one), `http://` allowed for a
  server on the local network, and the attribution that its terms ask
  for, required; no other placeholder, such as `{s}` or `{-y}`. The
  owner asked for the custom server at once, for other plugins later and
  for providers such as Esri: Radiolack names none but OpenStreetMap,
  whose use the user's own terms govern. The protocol's `map_tiles`
  state and command; the custom server is kept while another background
  is in use.
- **The address may hold a key**: it stays on this computer, in
  `settings.json`; a remote device's state names the tiles by a key, the
  first 16 hexadecimal digits of the address's SHA-256, and their
  attribution alone; the log names the server's host at most, and the
  problem report says only "Map background: OpenStreetMap, online", "a
  custom tile server, online" or "Natural Earth, offline".
- **The fetching** (`tiles.py`), as OpenStreetMap's policy asks, for
  every server: `Radiolack/VERSION (+PROJECT_URL)` as the user agent, no
  Referer; only the tiles that a map shows, which the interface asks for,
  six at a time from the page and four from the server, the nearest to the
  centre first, never ahead nor in bulk; each tile kept as its server's
  `Cache-Control` or `Expires` say, seven days without them, `no-store`
  never kept, then asked again with `If-None-Match` and
  `If-Modified-Since`; one fetch for a tile that several interfaces ask
  for at once. The policy advises against a caching proxy in front of
  its servers; Radiolack's cache is the application's own, for one user's
  interfaces, honouring the headers, which the policy then allows.
- **The cache**: `$XDG_CACHE_HOME/radiolack/tiles`, by the tiles' key,
  zoom, column and row, one file each with its headers, readable by the
  user alone, 200 MiB at most, the tiles used longest ago leaving first
  down to 90%; the service's in `/var/cache/radiolack` (`CacheDirectory`),
  which the purge removes. A tile whose server cannot be reached comes
  from the cache however old, so that a map seen before shows offline;
  the warning comes once a minute at most.
- **What is served**: PNG, JPEG and WebP alone, recognised by their
  first bytes whatever the server calls them, 2 MiB each at most, under
  `/tiles/KEY/Z/X/Y` on both listeners, a paired device's only, for the
  background in use alone, zoom 19 at most: never an SVG, which could
  carry a script. Never to another site's page, which its browser's
  `Sec-Fetch-Site` names: a page elsewhere cannot have Radiolack fetch
  tiles for it, against the servers' usage policies.
- **The drawing**: the tiles over Natural Earth's lines, which show
  where a tile is missing, an ancestor's part enlarged while a tile
  loads, five zooms up at most; the tiles dimmed so that the aircraft
  stand out in the dark interface; Natural Earth's places and airports
  left out, the tiles naming their own; the map three zooms deeper, to
  17; the attribution at the top right, on a dark ground, clear of the
  map's foot. 400 tiles kept in the page, a failed one asked again after
  30 s.
- **The tile file**, the second pull request, asked by the owner for a
  computer without the Internet: an MBTiles file of raster tiles that
  the user provides, Tile file (offline) in Background, by its full
  path, `~` standing for the home folder, typed on this computer, as
  the recordings folder is, a browser's file picker giving no path.
  The engine reads it in a worker thread when chosen, and again at each
  start: its `metadata` and `tiles` tables through SQLite, from
  Python's standard library, read only; its tiles' type from a tile,
  PNG, JPEG or WebP; its zooms from its tiles, 19 at most; and its
  attribution from its metadata, without markup, else its name, else
  the file's. A file of vector tiles (`pbf`) is refused, as drawing it
  would need a renderer of its own, and so is any other. A file that
  cannot be read when chosen is refused, the background unchanged; one
  that cannot be read at start stays chosen without tiles, Decode saying
  why, until chosen again. The same route serves its tiles, one
  read-only connection kept while the same file is in use, the row
  counted from the south as MBTiles does, without the network or the
  cache; the key follows the path, size and modification time, so that
  a file replaced shows once chosen again. The map draws no tiles in a
  view wider than the file's widest zoom, Natural Earth's places
  showing again, and enlarges its deepest past it, to 17. The path, as
  a custom server's address, stays on this computer; the problem
  report says "Map background: a file of tiles, offline". The
  service's sandbox hides the home folders: its file goes into
  `/var/lib/radiolack`.

### Where the units stand (2026-12-06)

Asked by the owner after the tile file: the maps' distance unit and
range rings, and then every unit that the results show, altitude and
speed included. The units leave the plugins for the interface:

- **Decode's Units part**, under Map: Distance (NM, km or mi), Altitude
  (ft or m), Speed (kt, km/h or mph) and Vertical rate (ft/min or m/s),
  aviation's units by default; and the maps' Range rings, Automatic by
  default, None, or every 10, 25, 50 or 100 of the distance unit. Each
  interface's own, kept with its preferences, a remote device's
  included: neither the engine nor the protocol changes.
- **The conversion** (`units.js`) follows a field's key's end, as the
  table's units already did: `_nm`, `_km`, `_mi`, `_ft`, `_m`, `_kt`,
  `_km_h`, `_mph`, `_ft_min` and `_m_s`, a plugin giving its values in
  any of them; a value in the unit chosen shows as it is, another
  converted and rounded, a distance to a tenth, an altitude and a speed
  to the unit, a speed under 10 to a tenth since AIS's audit (a
  current's, `smallDecimals`), a vertical rate to the unit in ft/min
  and a tenth in m/s.
  The table, the journal, the details and the map's labels convert; the
  sort keeps the values as the plugin gave them. A journal's line that a
  plugin writes itself (`says`) names such a value by its key between
  braces, `{speed_km_h}`, and the message carries the value under that
  key, which the interface converts in place: APRS's speeds and
  altitudes, its temperatures, humidity, pressure and rain staying as it
  writes them (protocol 8, 2026-12-06). A column's name has no
  unit, each cell its own.
- **The range rings**: five around the antenna. Automatic gives them the
  round step, 1, 2 or 5 times a power of ten, 0.1 at least, that spreads
  them across half the view's larger side, so that they follow the zoom; a
  fixed step keeps them where they are. The scale bar follows the
  distance unit.
- Set aside: a unit per plugin, which ADS-B and APRS would set apart;
  the rings' step typed freely; units that a plugin's settings choose.

### Where the rings' colour stands (2026-12-06)

Asked by the owner once the online backgrounds came: the range rings
could hardly be seen on some of them. They were the map's one drawing
without a casing, a 1 px line of the accent at 28% and its label at 70%,
over tiles dimmed at 45%: a light tile dims to a middle grey of nearly
the same luminance, 1.05 to 1.2:1 for the line and 1.15 to 1.5:1 for the
labels on a street map's land, water, parks and roads, where WCAG's
non-text contrast asks 3:1. Natural Earth's dark background and dark
tiles kept them visible, faint by design. Of the options measured and
drawn on synthetic tiles, the owner chose a colour of their own with
the casing:

- **Ring colour**, in Decode's Units part beside Range rings: Blue, the
  accent, by default, White, Yellow, Orange, Red, Green or Black, each
  interface's own, kept with its preferences, a remote device's
  included, an unknown value giving Blue. The labels take the colour
  too. A list rather than a colour picker: WebKitGTK's and the
  iPhone's `<input type=color>` are uncertain, and a list keeps each
  colour's casing known (`units.js`, `ringColour`).
- **The casing**, over tiles: a 3 px line under each ring and a 3 px
  halo under its label, the map's dark halo under a light colour and a
  light one under a dark colour, Black alone, whichever sets it apart
  better by WCAG's contrast; the ring then drawn at 75% and its label
  opaque, 3.6:1 at least against its casing whatever the colour and the
  tile, which `tests/test_units.py` checks apart from the module.
- **Natural Earth's background** keeps the rings as they were, faint and
  without a casing, in the colour chosen; Black, which would vanish
  there, takes its light casing.
- Set aside: a stronger dimming, 1.3 to 1.4:1 at 65% and the background
  darker; a colour following the tiles' mean luminance, lost on busy
  tiles, changing as the view moves and reading the canvas back at each
  drawing; the casing alone, without a choice.

### Where the aircraft's shapes stand (2026-12-06)

Asked by the owner with the units: aircraft drawn differently by kind,
small and large aircraft, helicopters, balloons. ADS-B carries no model;
it carries the emitter category that the aircraft declares in its
identification message, which this step reads. The aircraft's model
would need a database of registrations, which Radiolack does not ship;
a radiosonde sends no ADS-B, on 400 to 406 MHz, a plugin of its own.

- **The category** (`adsb.py`): the identification's type code names
  the set, 4 for A, 3 for B and 2 for C, and its three bits the
  category, as DO-260B names them: Light, Small, Large, High vortex
  large, Heavy, High performance, Rotorcraft; Glider, Lighter than air,
  Parachutist, Ultralight, Drone, Space vehicle; Emergency vehicle,
  Service vehicle, Point, Cluster and Line obstacle. "No information",
  the reserved ones and set D give none. The entity's `category` field
  holds the name, which the table and the details show, and its `shape`
  field the map's shape.
- **The shapes** (`shapes.js`): Radiolack's own drawings, filled and
  outlined as the arrow was: a light aircraft with a straight wing,
  which ultralights share; a swept-wing jet at three sizes, small,
  large (high vortex large included) and heavy; a delta for high
  performance; a helicopter with its rotor; a glider's long wings; a
  balloon, a parachute, a quadcopter, a rocket, a vehicle and a warning
  triangle for obstacles. The aircraft's shapes turn with its track or
  heading, a dot without either; the balloon, the parachute, the drone
  and the obstacle stand upright. An aircraft without a category keeps
  the arrow.
- **Shared with every plugin**: `shape` is a field for the map alone,
  which the table leaves out; a plugin names one of `shapes.js`'s, and
  an unknown name draws the arrow, so that APRS's stations' families
  ([The map's stations](#the-maps-stations)) add their shapes there.
- Set aside: the aircraft's model, by a database of registrations; a
  colour per category, which the selection's colour would compete with.

### Where ADS-B's journal stands (2026-12-06)

On the owner's word, alongside APRS's pull request 5 and plugged in
after it, the saved journals ([Where the saved journals stand](#where-the-saved-journals-stand-2026-12-06)),
whose hook it takes as it is:

- **Every frame**: each frame that the finder accepts, DF 17, DF 18 of
  every control field and DF 11, those that the table leaves out
  included, such as TIS-B's and ADS-R's, and a corrected frame with its
  bit corrected. The owner chose every frame over the table's alone.
- **AVR's line** (`adsb.avr_line`): the frame's bytes in upper-case
  hexadecimal between an asterisk and a semicolon,
  `*8D4840D6202CC371C32CE0576098;`, after the time that heads every
  journal's line, the owner's choice among three: bare AVR lines, which
  lose the time; the time and AVR's line; and AVR with a timestamp,
  `@` and a 12 MHz counter, which Mode S decoders read as a receiver's
  clock for multilateration, not as a time of day.
- **Its time**: the block's time is when the radio read it, which its
  last sample ends; a frame's is that many samples before it, from its
  start, which the finder places to a tenth of a sample. Each block
  carries its own time, so no error builds up across blocks.
- **Its readers**: dump1090's and readsb's raw inputs take a line that
  starts with `*`, `@`, `%`, `<` or `:` and refuse any other, the time's
  head included (their `decodeHexMessage`, read in their sources), so
  the time is cut first: `cut -d' ' -f2-`. They take the frames as
  heard when they come.
- **Its rate**: about 50 bytes a line, 50 to 100 kB a second for 1,000
  to 2,000 frames a second, within the 16 MiB that a journal may wait
  for the disk.
- `tests/test_adsb.py` finds every frame of the test modulator's sky
  once, in time order, within a tenth of a microsecond of its start, a
  TIS-B frame in the journal without an entity, and AVR's lines of the
  long and short frames.

### Where ADS-B's surface positions stand (2026-12-10)

Asked by the owner, who wondered whether ADS-B hid the aircraft on the
ground: it filtered nothing, but read no surface position, so that a
landed aircraft lost its position a minute later and left the map.
Decided with the owner one question at a time on 2026-12-10:

- **The decoding** (`adsb.py`): type codes 5 to 8, DO-260B's layout:
  the movement, the track with its status bit, and the position in
  surface CPR, whose zones divide 90 degrees where the airborne ones
  divide 360, so that a pair's position is ambiguous by 90 degrees of
  longitude and between the hemispheres. Each frame alone is placed
  near the aircraft's latest position within a minute, as an airborne
  one, which keeps a landing aircraft on the map without any reference;
  otherwise an even and an odd surface frame within 25 s, or 50 s at
  25 kt or less or an unknown speed, as DO-260B allows, never an
  airborne frame with a surface one, are placed near a reference.
- **The reference**, the owner's choice among three: the antenna's
  position, set in Map settings, else the latest position that the
  decoder placed of any aircraft, which this receiver heard, so within
  the 45 degrees that the ambiguity needs; without either, the aircraft
  shows on the ground in the table without a position. Set aside: the
  antenna alone; the antenna and the aircraft's own latest position
  alone.
- **On the ground**: the entity's `on_ground` field, true from a
  surface position, false from an airborne one, the table's On ground
  column, yes or no; the first surface position clears `altitude_ft`
  and `vertical_rate_ft_min` (`Output.cleared`), those of the approach,
  unless a later frame of the same block gives them again; the speed
  over the ground from the movement's table, the lower edge of each
  code's band, stopped as 0 kt and "175 kt or more" as 175, and the
  track when its status bit says it is valid, the latest otherwise
  kept. The protocol is unchanged: the fields are the plugin's own.
- **On the map** (`plugins.js`, `mapview.js`): the same shape, its
  category's, drawn fainter (`dimmed`, at 45%) unless selected, its
  label reading "ground" where it shows the altitude; the owner chose
  the dimming over the shape alone, to lighten an airport's crowd.
  Set aside: the altitude cell written "ground", which would mix text
  and numbers in a column that sorts.
- **Kept as they come**: the surface vehicles and obstacles of set C,
  drawn with their shapes since 2026-12-06.
- **SBS** (`adsb.sbs_line`): `MSG,2`, as readsb writes it: the speed
  and track over the ground, the position once placed, no altitude, the
  on-the-ground flag `-1`.
- **Tests**: the test modulator writes surface positions apart from the
  decoder, the movement quantized from DO-260B's table, the CPR in its
  surface form, and flies a `Flight` on the `ground`, which sends them
  with capability 4 and no velocity; `tests/test_adsb.py` places
  aircraft near references up to 40 degrees off, in both hemispheres,
  reads the movement's table both ways, lands, parks and takes off an
  aircraft, pairs within the times allowed, finds a taxiing aircraft in
  a sky whose airborne aircraft give the reference, and writes `MSG,2`.
  The fake rtl_tcp's sky is unchanged.

### Where ADS-B's audit stands (2026-12-17)

The plugins' audit of 2026-12-17 found what follows in ADS-B, fixed at
the owner's request the same day:

- **Stale fields** (`adsb.py`): the altitude, vertical rate, speed and
  its type, track and heading stayed on an aircraft as long as it was
  heard. Each now goes stale `LOCAL_S`, a minute, after the latest
  message that told it, as the position does, and is cleared
  (`EXPIRING`); a velocity over the ground clears the heading, one
  through the air the track, so that the map's direction is never
  another kind's older one.
- **Type code 0**: its barometric altitude, without a position, is
  read unless the aircraft is on the ground, as readsb reads it; no SBS
  line, as readsb writes none.
- **DF 11's level** (`mode_s.py`): an acquisition squitter's amplitude
  took in the 56 bit periods after its end and read about 6 dB low; it
  now fits its own 56 bits, and weak DF 11 frames are found a little
  more often.
- **Samples that are not numbers**: they count as silence, never
  poisoning the noise, the sums or the next block.
- **SBS's on the ground**: from DF 11's and DF 17's capability, `-1`
  for 4, `0` for 5, empty for the others and DF 18, and `-1` for a
  surface message, as readsb writes it.
- **Tracks across the antimeridian** (`map.js`, `trackCopies`): drawn
  beyond the edge and copied a world's width back, as the shapes are,
  never across the map.
- **The table's columns** in a fixed order, ADS-B's included:
  [Where APRS's audit stands](#where-aprss-audit-stands-2026-12-17).

## APRS, the second plugin

Designed with the owner on 2026-12-06, one question at a time, after
0.32.1. It brings what ADS-B did not need: the VFO's audio as input, a
channel of the span chosen by a setting, the band plan's `decoder` field
and the suggestion's button, the journal as a view, and the journals
saved on demand, which every plugin then follows.

### Decisions (2026-12-06)

Taken with the owner, in this order:

- **Two ways to listen, a setting of the plugin, Listen**: "Its channel",
  the default, where APRS takes a channel of the span and demodulates its
  FM itself, decoding while the owner listens to anything else within
  the span; or "The VFO", where it decodes the VFO's audio, what the
  owner hears. The step list said the VFO's audio alone; the owner chose
  both, knowing the cost: an FM demodulator of the plugin's own, a
  channel's filter on the receiver's samples, and the channel's
  frequency, a problem that ISM must solve too.
- **The channel's frequency is a setting**, Frequency, which the band
  plan in use fills until the user types one: its lowest entry whose
  `decoder` names APRS, 144.800 MHz in Europe's and Asia-Pacific's plans,
  144.390 MHz in the Americas'. Once typed, or set by the suggestion, it
  stays as given, saved with the radio. Set aside: the plan's APRS entry
  nearest the span's centre, chosen anew without a setting, which follows
  a receiver moved to 70 cm but may choose the ISS's 145.825 MHz, within
  the same 2.4 MHz, over 144.800; and 144.800 MHz written in the plugin,
  against the decision that the plugins know no frequency.
- **The suggestion starts its channel**: the button shows as soon as the
  span covers an entry with APRS as its decoder, and a press starts APRS,
  listening on its channel at that entry's frequency, without touching
  the VFO or the receiver. "The VFO" is chosen in the plugin's settings.
  Nothing ever tunes the VFO for APRS: Start… no longer says "its VFO
  tuned to 144.800 MHz" ([Decode and the plugin's tab](#decode-and-the-plugins-tab)).
- **Every format that carries data, telemetry included**: positions,
  uncompressed, compressed and Mic-E; objects and items; messages, their
  acknowledgements and bulletins; status; weather; telemetry. Raw NMEA,
  queries and user-defined formats stay text, and a third-party packet
  (`}`) too.
- **The stations drawn with shapes of Radiolack's own**, about ten
  families, as ADS-B's aircraft are, the symbol's name written out in
  the table and the details. Set aside: a point for every station, less
  legible on a busy map; and a set of icons by others, under Creative
  Commons licences that would each need checking against
  GPL-3.0-or-later, and some 200 images to ship.
- **The journal saved on demand, the rule for every plugin**: a button in
  the tab's head starts and stops writing the journal into the
  recordings folder ([Saved journals](#saved-journals)). Set aside: memory
  alone at this step; and writing whenever the plugin runs, which would
  write unasked, against the rule of the recordings (scoping.md,
  2026-11-14).
- **Each plugin's own standard format** behind that shared button: APRS
  as TNC2 lines, ADS-B as its raw frames, each line led by its UTC time,
  so that other programs read the files. Set aside: one JSON Lines format
  for every plugin, uniform but unread by APRS's and ADS-B's programs;
  and both files side by side.

### Its input

- **Its channel** (`input` "channel"): 12.5 kHz wide at the setting's
  frequency, at 24 kS/s, filtered from the receiver's samples by the
  core (`ChannelInput`), waiting while it lies outside the span. The
  plugin demodulates its FM: the phase's difference between samples,
  without squelch or de-emphasis, then band-passes it from 600 Hz to
  3 kHz and halves its rate to 12 kHz. The
  ISS's Doppler, up to 3.5 kHz on 145.825 MHz, needed a wider
  channel: a setting, Width, 12.5 kHz or 20 kHz, settles it
  ([Its spike's result](#its-spikes-result-2026-12-06)).
- **The VFO** (`input` "audio"): the VFO's audio at 12 kHz, as the
  listener gets it, after the 750 µs de-emphasis and the squelch's gate;
  waiting, "it decodes NFM: the VFO is in USB", in any other mode,
  WFM's 32 kHz included. Whether the squelch's gate loses packets is the
  spike's fourth question.
- **The core changes for it**: a plugin's input may be a function of its
  settings, among those it declares, which the plugins state gives each
  plugin as `input`; an audio block carries the VFO's mode, and a plugin
  names the modes it decodes; a setting's default may come from the band
  plan, the lowest entry whose `decoder` names the plugin, the setting
  then saved only once given.

### Decoding

- **AFSK at 1200 bauds** (Bell 202: mark 1200 Hz, space 2200 Hz), in a
  block that later plugins share (`plugins/afsk.py`): each tone's energy
  over a bit, from its own correlator, their difference low-passed, each
  tone's level followed apart so that the difference holds whatever the
  twist between them, up to 9 dB either way: a transmitter with or
  without pre-emphasis, heard through the VFO's de-emphasis or the
  channel's flat discriminator. The bit clock is recovered from the
  transitions by a digital phase-locked loop. The spike settles the
  filters, and whether several slicers, each for a twist, find more.
- **HDLC and AX.25** (`plugins/ax25.py`, shared with AIS later): NRZI,
  the flags, the stuffed bits removed, the frame's FCS (CRC-16, as
  HDLC's), then the address field's checks before any frame is
  kept: two to ten addresses of six characters, capitals, digits and
  spaces shifted left, their extension bit on the last alone, then a UI
  frame (control 0x03) whose protocol is 0xF0. A frame that fails any
  check is dropped silently, as noise brings candidates between flags
  every few seconds.
- **No bit corrected**: one bit's correction multiplies by the frame's
  length, about a thousand bits, the noise frames that a 16-bit FCS lets
  through; ADS-B's correction stood on an address heard before and a
  frame of 112 bits.
- **APRS** (`plugins/aprs.py`), the information field after the APRS
  specification 1.0.1 and its 1.1 and 1.2 addenda, each read again for
  the plugin's pull request:
  - positions, uncompressed (`!`, `=`, `/`, `@`), compressed (base 91)
    and Mic-E (the destination's latitude, the information's longitude,
    speed and course, its standard message); position ambiguity, the
    position taken at its box's centre; the DAO extension's extra digits;
    course and speed, and the altitude (`/A=`), the rest of the comment
    kept as text, PHG and RNG included;
  - objects (`;`) and items (`)`), each an entity of its own, which a
    kill removes at once: the core's `Output` gains the keys that leave;
  - messages (`:`), with their number, acknowledgements and rejections,
    and bulletins and announcements (`BLN`), in the journal only;
  - status (`>`);
  - weather, alone (`_`) or after a position with the weather symbol:
    wind's direction, speed and gust, temperature, rain over the hour,
    the day and since midnight, humidity, `h00` being 100 %, pressure
    and luminosity; a pressure outside 1 to 1,100 hPa, such as the
    `b00000` of a station without a barometer, which the specification
    does not name as unknown (dots or spaces do), is left out;
  - telemetry: `T#` reports, and the `PARM.`, `UNIT.`, `EQNS.` and
    `BITS.` messages that a station sends itself to name, scale and
    label them, kept with the station; the base-91 telemetry of a
    comment (`|…|`);
  - kept as text: raw NMEA, queries, user-defined formats, a
    third-party packet's content, and anything that does not parse,
    which never stops the plugin.

### Results

- **A station per entity**, keyed by its call sign and SSID (`QX0AA-9`
  in the tests): `callsign`,
  `symbol`, the symbol's name, `latitude`, `longitude`, `altitude_m`,
  `speed_km_h`, `course_deg`, `comment`, `status`, the weather's fields
  (`wind_direction_deg`, `wind_speed_km_h`, `wind_gust_km_h`,
  `temperature_c`, `rain_1h_mm`, `rain_24h_mm`, `rain_midnight_mm`,
  `humidity_pct`, `pressure_hpa`, `luminosity_w_m2`), `telemetry`, its
  values named and scaled as one line of text, `path`, the latest
  packet's digipeaters, and `packets`. Metric units throughout, which
  the owner reads: APRS's knots, feet, miles per hour, degrees
  Fahrenheit and hundredths of an inch are converted.
- **Objects and items** are entities too, keyed by their name after an
  asterisk, which no call sign starts with, with the station that sent
  them (`by`).
- **A station leaves after an hour without a packet**: a fixed station
  beacons every 10 to 30 minutes, a mobile every minute or two.
- **A message per frame**, the journal's line: its time, the frame as
  TNC2 writes it (`SOURCE>DESTINATION,PATH:information`, the bytes
  outside printable ASCII as `<0xNN>`), and what it says, one line
  ("Position -30.50000, -120.00000, 24 kt", "Message to QX0AB: …"),
  its speeds and altitude in the units chosen
  ([Where the units stand](#where-the-units-stand-2026-12-06)).
  Every copy that digipeaters repeat is a line of its own: their path is
  what the journal shows of them. 1,000 kept, the core's default.
- **Its views**: the map, the table and the journal.

### Saved journals

The rule for every plugin, which the owner set on 2026-12-06, built with
APRS and taken up by ADS-B:

- **A button in the tab's head**, Save, starts writing the plugin's
  journal into the recordings folder, and its second press stops it;
  while it writes, a red dot and the file's size stand beside it, and the
  menu icon's dot says so, as for a recording. Remote devices start and
  stop it too, as they start recordings; the folder stays this
  computer's choice.
- **One file per saving**, named after its start and its plugin,
  `2026-12-06_14-30-00Z_aprs.txt`, `-2` and on for those of the same
  second, which the folder's list, downloads and deletions take as they
  take the recordings; written by a thread of its own, in batches, with
  the recordings' checks of free space, and stopped by the disk as a
  recording is.
- **Never at start**, never by itself: stopping the plugin, or Radiolack,
  stops the file. A plugin that stopped after an error closes it too.
- **The plugin's own standard format, one line per frame**, each line led
  by its UTC time in ISO 8601 to the millisecond and a space
  (`2026-12-06T14:30:05.123Z `): APRS writes TNC2 lines, which APRS's
  programs read; ADS-B writes its frames raw, as AVR does (`*8D4840D6…;`),
  which Mode S decoders read. A plugin declares its format, which the
  core writes; the line's head is common, but where the format holds
  its time: the ISM sensors' JSON lines (`.jsonl`) and AIS's NMEA
  sentences, each led by its tag block (`.nmea`), and FT8 and WSPR's
  lines as WSJT-X writes them, in `.txt` files. LoRa's formats share no
  file format: its lines are its own, LoRa APRS's TNC2 within them.
- **A journal in parts**, FT8 and WSPR's since its pull request 6a: a
  plugin may name its journal's parts (`Plugin.journal_parts`), each
  line then naming its own, a file per part, its part after the
  plugin's id, `2026-12-21_14-30-00Z_ft8-wspr.txt`, a part's name
  lower-case letters and digits, a letter first, so that no part's
  file takes another's name nor a count's; each made at its part's
  first line, so that a mode that gives none, or is not ticked, makes
  no file. The parts are one saving: one Save, one thread, one size,
  all the files together, stopped together by the disk, which the
  output says once. The plugins state's `journal` gives `file`, the
  first file made, as before, and `files`, every one.
- What the user saved belongs to the user: the files never go to the
  network, and a problem report says neither their names nor their
  content.

### The map's stations

- The map that ADS-B shows ([The map](#the-map)), in the units that the
  interface chose for every plugin
  ([Where the units stand](#where-the-units-stand-2026-12-06)), which
  replace the metric units first designed for APRS.
- Each station a shape of Radiolack's own, one per family of symbols: a
  vehicle, a house, a weather station, a digipeater or gateway, a
  balloon, an aircraft, a boat, a person, an emergency; a point for the
  others; an object's shape outlined, the shapes added to those that the
  aircraft use ([Where the aircraft's shapes stand](#where-the-aircrafts-shapes-stand-2026-12-06)),
  named in the entity's `shape` field. Its call sign beside it, its track
  over the hour for those that move. The symbols' names are written for
  Radiolack from the APRS specification's table.
- Selection, details, touch screens and the antenna's button as ADS-B's
  ([Where the map stands](#where-the-map-stands-2026-12-05),
  [Where the map's touch screens stand](#where-the-maps-touch-screens-stand-2026-12-05)).

### Its tab

- The map above, Stations | Journal under it; with the whole window, the
  map at the left and the two at the right. On one view, Map | Stations
  | Journal, as ADS-B's Map | Aircraft, whose names now come from the
  plugin: what its entities are called, "Aircraft", "Stations".
- Its settings: Listen (Its channel, The VFO), Frequency, in MHz, as
  every frequency is typed, and Width, 12.5 kHz or 20 kHz, for its
  channel; the tab's head says where it decodes, "the
  144.800 MHz channel" or "the VFO's audio".
- Decode's line and Start… say the same: "decodes 144.800 MHz within the
  span", "waits: 144.800 MHz lies outside the span", "decodes the VFO's
  audio in NFM".

### The band plan and the suggestion

- `decoder: "aprs"` on the plans' APRS entries: 144.800 MHz in Europe's,
  France's and Asia-Pacific's, 432.500 MHz in Europe's and France's,
  144.390 MHz and 145.010 MHz in the Americas', and Asia-Pacific's
  satellite APRS on 145.825 MHz; `decoder: "adsb"` on the ADS-B band. No entry is added:
  the ISS's 145.825 MHz in the other plans waits for its source to be
  read (band-plan.md). `tests/test_bandplan.py` checks that each names a
  plugin that exists.
- The suggestion as designed ([The suggestion](#the-suggestion)), for
  every plugin: one button per plugin, for its entry nearest the VFO
  when the span holds several; APRS's press starts it on that entry's
  channel, 20 kHz wide on a satellite's entry and 12.5 kHz on the
  others; ADS-B's opens its card. The Suggestions switch in Decode.
- "Start by itself" stays for its own pull request.

### Not in it

- Transmitting in any form: no digipeating, no gateway to APRS-IS, no
  acknowledgement of a message, all of which are built behind the gate
  and shown greyed
  ([`outputs-and-transmit.md`](outputs-and-transmit.md)); feeding
  stays decided apart.
- 300 bauds on shortwave and 9600 bauds (G3RUH) on 70 cm, rare in the
  owner's region: a later step if asked.
- The transmitters' models, which the destination names: their table is
  others' work, of its own licence.
- A modulator for the simulated band: its APRS bursts stay tones, and
  only the tests make packets for reception; the transmit path's
  modulator, behind the gate, never feeds the simulated band.
- Two channels at once, as 144.800 and 145.825 MHz within one span: one
  APRS per radio.

### Its tests

- **A modulator written for the tests** (`tests/afsk_modulator.py`),
  apart from the plugin's code as ADS-B's is: AX.25 frames built bit
  after bit with their FCS and bit stuffing, the APRS information fields
  written from the specification with fictitious call signs under the Q
  prefix, which the ITU gives no country, and positions far out at sea;
  NRZI, AFSK at 1200 bauds, with or without pre-emphasis, then FM with
  3 kHz of deviation, a frequency offset and noise at a given C/N in
  12.5 kHz, as audio, as a channel or as a receiver's samples.
- **The blocks alone**: the FCS against known frames, bit stuffing,
  every APRS format on frames the modulator writes, Mic-E's table from
  its formula, telemetry's scaling, the weather's conversions.
- **End to end**: a device of the fake rtl_tcp program, `aprs`, serves
  noise and, at 144.800 MHz, a few fictitious stations' packets, among
  them a mobile with Mic-E, a weather station, telemetry, an object that
  is killed and a message, while its band holds it; `--decode aprs` and
  both listening modes decode them through the radio, its process too.
- **The views** in the browsers, the saved journal's file and its list.
- `tools/measure_plugins.py` gains APRS ([Its spike](#its-spike)).

### Its spike

The first pull request after this design: the AFSK and AX.25 blocks, the
test modulator and the measure, which answers four questions on the
owner's laptop. The rules are the owner's to settle with this design.

| Question | Passes when | If it fails |
| --- | --- | --- |
| Does Python hold it? | Back to back, decoding takes under 5% of one core from the VFO's audio, and under 10% from its channel, the channel's filter on 2.4 MS/s included. | The blocks are vectorised further; then the owner chooses between a compiled part, as DRM's, and less. |
| Does it find the packets? | It decodes at least 95% of the packets at a C/N of 12 dB in 12.5 kHz, in both modes, from transmitters with and without pre-emphasis, within 1 kHz of the channel's centre; the curve from 6 to 20 dB and at 3.5 kHz off reported. | The demodulator is reworked within the spike, twice at most; then the owner decides. |
| Does it decode anything that was not sent? | No frame passes that the modulator did not send, over the whole measure and an hour of noise alone in each mode. | The checks are tightened until none passes. |
| Does the squelch lose packets? | From the VFO, with the automatic squelch, it decodes at least 90% of what its channel decodes at 12 dB. | The owner chooses: the VFO's input taken before the gate, or the state telling to open the squelch. |

### Its spike's result (2026-12-06)

Measured on the owner's laptop, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin aprs` at its defaults: five runs of
60 packets near the channel's centre and 60 at 3.5 kHz off, then an hour
of noise alone, in about ten minutes. The four rules pass at the first
measure, without a rework:

- **Processor time**: 0.82% of one core from the VFO's audio, the AFSK
  demodulator alone; 6.19% from its channel, the channel's filter from
  2.4 MS/s making most of it.
- **Packets found**: 100% at 12 dB, on its channel and from the VFO,
  squelch open or automatic, from both kinds of transmitter; 96 to 100%
  at 10 dB, about half at 8 dB, none at 6 dB, where FM's threshold
  lies.
- **Nothing that was not sent**: none of the 1,106 packets returned, and
  nothing over an hour of noise alone on its channel, 12.5 and 20 kHz
  wide, and from the VFO with the squelch open.
- **The squelch**: from the VFO with the automatic squelch, exactly what
  its channel finds; the 30 flags before a packet leave the squelch time
  to open.
- **The ISS's Doppler**: at 3.5 kHz off and 12 dB, 10% on the 12.5 kHz
  channel and none from the VFO, whose NFM filter is 10 kHz wide; 84% on
  a channel 20 kHz wide, which costs about 2 dB near the centre (52% for
  96% at 10 dB from a transmitter that pre-emphasises). The channel's FM
  audio is band-passed from 600 Hz, as the offset that a carrier off the
  centre leaves in the discriminator's output otherwise reaches the
  tones' correlators.

Decided on 2026-12-06 by the owner: the rules read so, the spike passes,
and the decoder stays Python. The channel's width becomes a setting,
Width, 12.5 kHz by default, 20 kHz when the suggestion starts APRS on a
satellite's entry; Asia-Pacific's 145.825 MHz keeps its `decoder`. Set
aside: no ISS until the satellites' step, which brings their Doppler;
and 20 kHz always, about 2 dB lost on every station on the ground.

### Where APRS's plugin stands (2026-12-06)

Its pull request 3, the plugin, with the core's changes:

- **The core**: `Plugin.input_setting` names the `choice` setting whose
  options' values are inputs, and `Plugin.inputs` lists them, the
  hello's `inputs`; the plugins state gives each plugin the `input`
  that its settings choose, the blocks of the other that its queue
  still holds left out. `Plugin.modes` names the VFO's modes that an
  `audio` input decodes, an audio block carrying the mode, and the
  plugin waits, "it decodes NFM: the VFO is in USB", in any other. A
  channel whose function gives none waits, "its channel's frequency is
  not set". `Setting.planned`, for a number alone, takes its value from
  the band plan in use (`BandPlan.decoder_frequency`), the lowest
  frequency whose `decoder` names the plugin, until the user gives one,
  even the plan's own; its default, 0, gives it back to the plan; the
  host saves it only once given, and follows a change of plan in the
  radios' processes too. `Output.gone` names the entities that leave at
  once, after the block's updates, and `Output.cleared` the fields that
  an entity loses then, without news of it (2026-12-09, ADS-B's stale
  positions).
- **The band plan's `decoder`**, brought forward from pull request 6, as
  Frequency's default needs it: `decoder: "aprs"` on the APRS entries
  listed in [The band plan and the suggestion](#the-band-plan-and-the-suggestion),
  checked by `tests/test_bandplan.py` against the shipped plugins.
  ADS-B's `decoder` and the suggestion stay in pull request 6.
- **`plugins/aprs.py`**, its settings Listen, Frequency and Width, its
  stations, objects and items, and its journal, as
  [Results](#results) says; the formats read again in the APRS 1.2
  specification's working draft, which gathers 1.0.1 and its addenda.
  A packet that does not parse is kept as text; the stations beyond
  5,000 are forgotten oldest first. `tests/test_aprs.py` reads every
  format on packets that the test modulator writes, the
  specification's own examples, and 4,000 random packets that never
  stop it.
- **The fake rtl_tcp's `aprs` device** serves, at 144.800 MHz, the
  packets of `afsk_modulator.stations()`, a mobile with Mic-E, a fixed
  station, a weather station, telemetry with its names, an object then
  killed and a message, one every 0.8 s, round and round
  (`afsk_modulator.Beacons`); `tests/test_radioproc.py` decodes them in
  a radio's process from its channel at the plan's frequency and from
  the VFO's audio in NFM, and `tests/test_watch_plugin.py` prints them
  with `tools/watch_plugin.py`.
- **`--decode aprs`** starts it at start on the first radio, on its
  channel at the plan's frequency.
- **The interface** decodes the hello's `inputs` and `planned` and the
  state's `input`, which Decode's line and Start's choices follow; the
  pane's settings show Frequency as a number, 0 for the plan's. Its
  views are the table and the journal: the map joins them with pull
  request 4, which draws stations rather than aircraft.

### Where APRS's tab stands (2026-12-06)

Its pull request 4, the tab and the map's stations:

- **The core**: `Plugin.entity_names`, what its entities are called,
  one and several, "entity" and "entities" unless it says, and
  `Plugin.track_s`, how long the map's tracks of them last, two minutes
  unless it says; the hello carries them, with `modes`, as
  `entity_names`, `track_s` and `modes`. The plugins state's
  `from_plan` lists the keys of the settings that the band plan gives.
  ADS-B's entities are "aircraft"; APRS's "station" and "stations",
  with tracks of an hour, `STATION_S`.
- **The units per plugin** are those that every plugin shares
  ([Where the units stand](#where-the-units-stand-2026-12-06)): APRS's
  metric keys, `_m`, `_km_h` and the others, convert as ADS-B's do, and
  no setting of its own was added; `plugins.js` names the weather's
  `_mm`, `_hpa` and `_w_m2`.
- **The shapes**: `shapes.js` adds the house, the weather station (a
  cloud), the digipeater (a lattice mast), the boat, which turns, the
  person, the emergency (a cross) and the point; the vehicle, the
  balloon and the aircraft's shapes were there. APRS's `SHAPES` names
  them by family of symbols, its light aircraft, helicopter, airliner,
  glider, small aircraft and space station drawn with the aircraft's,
  in the entity's `shape` field, and an object or an item is `outlined`:
  the map draws its outline over a wider halo, unfilled.
- **The map** takes the direction from `track_deg`, then `heading_deg`,
  then `course_deg`, and the altitude from `altitude_ft` or `altitude_m`.
  The tracks are kept for each plugin by the pane, while its results
  come, whichever tab shows, as long as the plugin's `track_s`, with as
  many more positions as it lasts beyond two minutes; `MapView` draws
  those it is given. ADS-B's tracks no longer start again when another
  tab showed meanwhile.
- **The tab**: the map, then a switch of its views under it, Stations |
  Journal, named after the plugin's entities, outside the whole window
  and only for a plugin with both; with the whole window, the map at the
  left and the two at the right. On one view, Map | Stations | Journal,
  as ADS-B's Map | Aircraft. A row's press on one view brings the map
  back, and the foot asks "Which station?". The tab's head says where it
  decodes: "The 144.800 MHz channel of the span" or "The VFO's audio in
  NFM", which Decode's line says too, and Start… says "Decodes its VFO's
  audio in NFM, wherever the VFO is."
- **The journal's lines**: a message's `says`, the plugin's own line,
  when it sends one, else its fields; and its `frame`, the TNC2 line for
  APRS, under it in a monospace font.
- **Its settings**: Listen, Frequency (MHz) and Width. A number whose
  key ends with `_hz` is shown and typed in MHz, as every frequency is;
  a planned one that the band plan gives shows empty, "144.800, the
  band plan's" in its place, and emptied it goes back to the plan.
- `tests/test_browser.py` runs APRS on the fake rtl_tcp's `aprs`
  device: the head, the map, Stations | Journal with its TNC2 frames,
  and Frequency typed and given back to the plan.
- The map does not fit its view again when another plugin's tab shows:
  it keeps the view the user left.

### Where APRS's audit stands (2026-12-17)

The plugin's audit found ten points, all fixed in one pull request:

- **What a station sends never stops the plugin**: a telemetry `BITS.`
  of other than eight bits leaves the default senses.
- **A KISS program cannot hold the radio's loop**: more than 100 frames
  within a second (`KISS_FRAMES_PER_S`) close the client, and the
  decoder stops reading past them (`KissDecoder.push`'s `most`); every
  local output serves 16 clients at once (`outputs.MAX_CLIENTS`).
- **The table's columns** no longer depend on which station came first:
  a table without groups, APRS's and ADS-B's, has its own fixed order
  (`plugins.js`' `PLAIN_VALUES`).
- **The formats**: `s` is the wind's speed only right after `c` without
  a position, the snowfall elsewhere; a weather value that is not digits
  (`nan`, `inf`, `1e3`) ends the weather; a DAO whose digits are neither
  digits nor base 91 adds nothing; minutes beyond 59 make a position
  unreadable.
- **The band plan**: 145.010 MHz, the Americas' second APRS frequency,
  names the plugin; Frequency's default stays 144.390 MHz.
- **The tests**: the AFSK modulator's test counts the packets found, and
  the check against aprslib, run nowhere, is gone.

### Where the saved journals stand (2026-12-06)

APRS's pull request 5, the rule for every plugin
([Saved journals](#saved-journals)):

- **The core's hook**: a plugin that may save its journal names its
  format, `Plugin.journal`, "TNC2" for APRS, which the hello carries as
  `journal`; null for one that may not, which shows no Save button. Its
  decoder gives a block's lines apart from its results,
  `Output.journal`, each its frame's Unix time and its line in that
  format, without the common head: never kept with the results, never
  sent to a client, so that ADS-B's hundreds of frames a second fit.
  While the run holds a writer (`PluginRun.save`), its thread hands it
  a block's lines in one batch, and drops them otherwise; a writer that
  can take no more, more than `PENDING_LIMIT_BYTES` waiting for the
  disk, is let go, and the journal stops ("disk", "the disk did not
  keep up"). A malformed line stops the plugin, as a malformed result
  does. A radio in a process of its own writes the file in that process,
  where its decoders run: the lines never cross the socket.
- **APRS's lines** are its packets as TNC2 writes them, their
  information's bytes as they came (`Packet.tnc2(raw=True)`), Mic-E's
  0x1C to 0x1F included, which an APRS program needs; its tab still
  shows them `<0xNN>`. Once its time is cut, `cut -d' ' -f2-`, each line
  is a TNC2 line: `tests/test_aprs.py` reads every packet of the test
  stations back from a saved file with a TNC2 parser of its own, and
  with aprslib where it is installed, never a dependency.
- **The protocol**: the `plugin` command's `journal`, true or false, any
  client's, remote devices' included, as they start recordings. True
  needs a plugin that names its format and runs, or starts with the same
  command; refused on the simulated band, without a recordings folder,
  and never at start. The plugins state gives each plugin's `journal`,
  its file, null until its first frame, its start and its size, sent
  again every second while it grows, and `journal_stopped`, why the
  latest stopped by itself: `plugin` (after an error), `source` (the
  simulated band chosen), `space` or `disk`, with its detail.
- **The file**: `recordings.JournalRecording`, a thread of its own as the
  recordings', `2026-12-06_14-30-00Z_aprs.txt`, readable by the user
  only, the line's head the UTC time to the millisecond, a frame's
  carriage returns and line feeds written as spaces, its other bytes as
  they came. The folder's list gives it as `kind`
  "journal", without a frequency, its `mode` the plugin's id; it
  downloads as `text/plain`, and a journal that runs is neither
  downloaded nor deleted. The folder may not change while one is saved.
- **The radio**: the radios' list says `journal` among what records, so
  that the menu icon's dot and the receiver's card ("saving a journal")
  show it, and a radio in a process of its own saves its journals there.
  Stopping the plugin, by the user or after an error, or Radiolack, or
  removing its radio, stops its journal.
- **The interface**: Save in the tab's head, with a red dot and the
  file's size while it saves, and "Saving stopped: …" there once it
  stopped by itself; the Record menu lists the file as "APRS journal",
  "Saving" while it runs. The head keeps the button's focus as it
  changes, and the size changes in place.
- The output names the plugin whose journal stopped by itself, never the
  file, which a problem report would repeat.
- ADS-B's raw frames, AVR's lines, followed in ADS-B's own work: its
  decoder's `Output.journal` and its plugin's `journal`, nothing more
  ([Where ADS-B's journal stands](#where-ads-bs-journal-stands-2026-12-06)).

### Where the other receivers' tabs stand (2026-12-06)

The pane showed the plugins of the receiver shown alone (Departures, 7a),
so that, with ADS-B on one receiver and APRS on another, the owner's
case, the other plugin could be reached through Decode alone. On the
owner's word, the lighter of two fixes:

- After the tabs of the receiver shown, a tab for each plugin that runs
  on another receiver, from the radios' list, in the receivers' order and
  then the hello's (`plugins.js`'s `elsewhereTabs`): its name, the
  receiver's number and no count, as this interface does not follow that
  receiver's results; its title says "ADS-B on Receiver 2 · …: show that
  receiver". A press shows that receiver and opens the plugin's tab, as
  Decode's Show does.
- The pane still comes with a plugin on the receiver shown: a receiver
  shown without one keeps the whole window, and Decode reaches the
  others.
- Set aside: every receiver's results followed by every interface, which
  the design gave and which would send each plugin's results to every
  client, remote ones included, whichever receiver it shows.

### Where the tabs' order stands (2026-12-07)

The owner found two things wrong with the tabs above. A press on another
receiver's tab showed that receiver, whose tabs came first: the tab
pressed jumped to the front. And Stop seemed to stop every plugin: it
stopped the plugin shown alone, as the `plugin` message names one, but
with the receiver shown left without a plugin the pane went, though
another receiver's plugin ran on. On the owner's word, as a browser's
tabs:

- **The tabs keep the order they opened in**, the receiver shown's and
  the others' together, whichever receiver is shown (`plugins.js`'s
  `tabOrder`, over `runningTabs`, by receiver and plugin): a plugin that
  starts adds its tab at the end, one that stops takes its tab away, and
  one started again comes at the end. A page that loads, or connects
  again, starts from the receivers' order and then the hello's. The
  order is this interface's own, never sent or saved.
- **Stop stops the plugin shown alone** and shows the next tab, or the
  one before for the last (`nextTab`), whichever receiver runs it: on
  another receiver, the interface shows that receiver, as a press on its
  tab does. With no tab left, the pane goes. Decode's Stop does the same
  for the plugin whose tab shows, and stops another without moving the
  pane. A plugin that another interface stops leaves this one on its
  receiver, its tab giving way to that receiver's first, as before.
- No "stop all": Decode's lines stop each plugin.
- The spectrum and the waterfall are the receiver shown's: a tab of a
  plugin on another receiver shows that receiver, whose waterfall starts
  again, as at any change of centre or rate, while every plugin keeps
  decoding on its own receiver. Kept so on the owner's word
  (2026-12-08): keeping each receiver's waterfall would send every
  receiver's spectrum frames to every interface, remote ones included.

### Where the suggestion stands (2026-12-06)

APRS's pull request 6, the suggestion for every plugin
([The suggestion](#the-suggestion),
[The band plan and the suggestion](#the-band-plan-and-the-suggestion)),
with the owner's answers of 2026-12-06 on what the design left open:

- **The band plan**: `decoder: "adsb"` on the ADS-B segment of the four
  plans, 1087.7 to 1092.3 MHz (footnote 5.328AA), a band's or a
  segment's `decoder` checked by `bandplan.py` and read by `bandplan.js`
  for the suggestion alone; `tests/test_bandplan.py` checks that each
  names a shipped plugin.
- **What a press sets**: `Plugin.suggested`, the hello's `suggested`,
  gives the settings that a press sets by the band plan's type of the
  entry, `""` for any other; its `planned` setting takes the entry's
  frequency besides. APRS's: Listen on its channel, 12.5 kHz, or 20 kHz
  on a `satellite` entry, Asia-Pacific's 145.825 MHz. A press therefore
  gives back "Its channel" to an APRS set to "The VFO", and the
  frequency it gives stays, as one typed would: APRS's button names that
  frequency, "Decode APRS 144.800", and its accessible name says where it
  starts (the owner's addition).
- **When a button shows**, on the receiver shown (`suggestions.js`): a
  plugin of a channel of the span while its channel's centre lies
  `CHANNEL_MARGIN_HZ`, 12.5 kHz, within the span's edges, so that a press
  never starts a plugin that waits; one of the whole receiver while the
  span overlaps its range; one of the VFO's audio while the VFO is on its
  entry, first. One button per plugin, on its entry nearest the VFO;
  none for a plugin that runs, waits or stopped there, whose chip shows
  instead, nor for private correspondence.
- **ADS-B's card**, under its button, or a sheet on a phone: "Decode
  while listening" and "Reserve the receiver", as Start… offers them on
  the receiver shown: Reserve greyed, "Reserved for APRS: release it
  first.", while another plugin holds the receiver, and absent on one
  that does not tune. Another plugin's reservation leaves the other
  buttons as they are: a reserved span never moves.
- **Nothing else remembered**: no "not now" per frequency; the
  Suggestions switch in Decode, on by default, a preference of each
  interface, this computer's and each paired device's. Remote devices
  see the buttons and press them, as they start plugins from Decode.
- After a press, the pane opens beside the spectrum on a computer; on
  one view the spectrum stays and the handle counts the results.
- **Where the buttons sit**: never moving the readout's lines, which
  the menu leaves clear at every width: at the end of the line under the
  frequency, within its height; on one view, on a line of their own
  under the S-meter, out of the readout's flow, which an open menu may
  cover.
- No protocol version: the press sends the `plugin` message's
  `settings` and `run`, or `reserve`, as Decode does.
- Left for its own pull request: "Start by itself".

### Its pull requests

1. This design, with its decisions in [`scoping.md`](scoping.md).
2. The spike: `plugins/afsk.py` and `plugins/ax25.py`, the test
   modulator, `tools/measure_plugins.py`'s APRS, the measure and the
   owner's decisions: done on 2026-12-06
   ([Its spike's result](#its-spikes-result-2026-12-06)).
3. The plugin: the core's changes (an input chosen by a setting, the
   audio's mode, a default from the band plan, the keys that leave),
   `plugins/aprs.py`, its entities and messages, the fake rtl_tcp's
   `aprs` device, `--decode aprs`; `tools/watch_plugin.py` prints its
   stations; and the band plan's `decoder` on APRS's entries, which
   Frequency's default needs: done on 2026-12-06
   ([Where APRS's plugin stands](#where-aprss-plugin-stands-2026-12-06)).
4. Its tab and the map's stations: the views' names from the plugin, the
   units per plugin, the shapes, the journal's lines, Listen, Frequency
   and Width: done on 2026-12-06
   ([Where APRS's tab stands](#where-aprss-tab-stands-2026-12-06)).
5. Saved journals, for every plugin: the protocol's command and state,
   the files, the folder's list, the button; APRS's TNC2. ADS-B's raw
   frames followed in ADS-B's own work
   ([Where ADS-B's journal stands](#where-ads-bs-journal-stands-2026-12-06)): done on 2026-12-06
   ([Where the saved journals stand](#where-the-saved-journals-stand-2026-12-06)).
6. The suggestion, for every plugin, ADS-B's card included, with
   ADS-B's `decoder` (APRS's came with pull request 3): done on
   2026-12-06 ([Where the suggestion stands](#where-the-suggestion-stands-2026-12-06)).

### APRS's done when

APRS's step is done when the owner, on the owner's laptop with a 2 m
dipole on the RSPdx-R2, starts APRS from the suggestion at
144.800 MHz and sees the stations within reach in the table, the
journal and on the map, on the desktop and the iPhone, at the positions
a public APRS site gives them, and saves a journal whose lines an APRS
program reads; or when the spike's report closes the step and says why.

## Satellites, the third plugin

Designed with the owner on 2026-12-08, one question at a time, after
0.37.1, from the owner's wish to listen to the International Space
Station. It brings forward the first half of the satellites' step
([After ADS-B](#after-ads-b)): the passes and the Doppler, for every
satellite, the ISS first; the scheduling stays with Meteor-M. It brings
what the plugins did not have: a plugin that reads no samples, the
orbital elements and their propagator, the VFO moved by a plugin, a
satellites' file beside the band plans, and two views of its own.

### Decisions (2026-12-08)

Taken with the owner, in this order:

- **One plugin for every satellite, not one for the ISS**: the ISS
  brings no decoder of its own, its voice being NFM and its digipeater
  APRS, which Radiolack already reads; what it lacks, the passes and
  the Doppler, every satellite needs, Meteor-M included, which then adds
  its images alone. Set aside: an ISS plugin.
- **Passes and Doppler first**: the next passes over the antenna, and
  the VFO following a satellite's Doppler while the user listens.
  Scheduling, a receiver taken at a pass's time without an interface,
  comes with Meteor-M, which sets its needs
  ([Scheduling](#scheduling)).
- **Views of its own**, the owner's choice over the table and the map
  alone: a timeline of the passes and a sky plot, both chosen on
  clickable mock-ups before their code, beside the table, which carries
  Follow and the figures, and the map, which costs almost nothing.
- **Follow keeps the nominal frequency**: the VFO's marker moves with
  the signal on the spectrum, while the readout shows the satellite's
  frequency, 145.800.000, with a chip beside it, "Doppler +2.1 kHz";
  the wheel or a drag during Follow adds an offset, kept until the pass
  ends, which corrects stale elements or a receiver's crystal, and the
  chip says it, "Doppler +2.1 kHz, offset −0.3 kHz". The pass's end or
  Stop brings the VFO back to the nominal frequency. APRS's channel,
  when its Frequency is one of the followed satellite's, follows too.
  Set aside: the received frequency in the readout, any tuning by hand
  ending Follow.
- **A satellites' file that ships, and the user's own**: the plugins
  know no frequency, and a satellite's change (the ISS's APRS, long on
  145.825 MHz, is on 437.825 MHz in ARISS's status of 2026-11-24): `web/satellites.json` ships the
  satellites and their frequencies, updated with Radiolack's versions;
  the user adds satellites of their own, saved as the bookmarks are.
- **The propagator is `python3-sgp4`**, Vallado's reference code under
  the MIT licence, compatible with GPL-3.0-or-later, in Debian 12
  (2.15) and 13 (2.22) and in Ubuntu 24.04 and 26.04 (2.22, universe),
  read in their indexes on 2026-12-08. The package recommends it, which
  apt installs by default, rather than depending on it: without it, the
  plugin waits and names it, as a SoapySDR source names its module.
  Set aside: a port of SGP4, a thousand lines of orbital mechanics to
  validate for the same result. It is no decoder: the homemade
  decoders' rule (Q1) does not reach it.
- **A notice before a pass, no Follow by itself**: five minutes before a
  pass rises above the minimum elevation, the status line and the tab
  say "ISS rises in 5 min, NW, max 18°", with Follow; the VFO never
  moves without the user. Follow by itself, for the satellites ticked,
  comes with the scheduling.
- **SSTV is a plugin of its own**, right after this step: it serves the
  ISS's SSTV events, shortwave's 14.230 MHz and 2 m alike, and brings
  the gallery of images that Meteor-M takes up; it decodes the VFO's
  audio, which Follow keeps on the satellite.
- **The uplinks in this step, APRS's alone**, built behind the gate and
  shown greyed ([`outputs-and-transmit.md`](outputs-and-transmit.md)):
  APRS's transmit functions toward a satellite's APRS uplink, its
  frequency corrected for the Doppler. The voice uplink to a
  satellite's FM repeater needs the VFO's voice transmitted, a
  microphone, a push to talk and an FM modulator, which the transmit
  design left for a design of its own: it comes with that design, which
  the owner wants soon after this step, and which serves the repeaters
  on the ground and shortwave too.

### Listening to the ISS without it

What the owner was told on 2026-12-08, from ARISS's pages (its
stations' status of 2026-11-24, its contacts and SSTV events), for a
pass before this plugin exists:

- The voice downlink is 145.800 MHz in NFM, worldwide, during school
  contacts and the crew's own contacts; the repeater's downlink
  437.800 MHz (uplink 145.990 MHz with a 67 Hz tone); APRS on
  437.825 MHz from the Service Module's radio, no longer 145.825 MHz; SSTV during its events, on 437.550 MHz in
  Robot 36 for the latest.
- The Doppler reaches about ±3.5 kHz at 145.800 MHz and ±10 kHz at
  437.825 MHz, from the rise to the set. At 145.800 MHz, NFM's Wide
  filter, 15 kHz, holds it without retuning; the VFO moved by 3 kHz
  steps at the pass's ends otherwise.
- APRS's plugin decodes the ISS at 437.825 MHz with its Frequency typed
  and a Width of 20 kHz, around the pass's middle only, where the
  Doppler lies within the channel; or from the VFO's audio, the VFO
  tuned by hand.
- Europe's plan already names 145.794 to 145.806 MHz "Space
  communication", in NFM.

### What it is

- **A plugin, `satellites`**, started from Decode as the others are, on
  a radio: its predictions need no samples, a new kind of input, none,
  which the core gains; Follow acts on its radio's VFO, through the
  radio, which checks it as it checks a client's tuning.
- **Its satellites**: the shipped file's and the user's, each with its
  NORAD catalogue number, its name and its frequencies, each one a
  downlink or an uplink, its mode (NFM, USB, LSB, CW), its use (voice,
  APRS, repeater, beacon, telemetry, SSTV) and an uplink's tone. A
  user's satellite that carries a shipped one's number replaces it, so
  that a frequency that changed is fixed before a release brings it.
  The shipped file follows the band plans' rules: generic, every
  frequency from a primary document read (ARISS, AMSAT and the
  satellites' operators), named in [`band-plan.md`](band-plan.md)'s
  fashion, checked by its own test.
- **The user's satellites**, kept in the settings folder by the store,
  with its rules and limits (a few dozen satellites, a few frequencies
  each), added, changed and removed from any client, as bookmarks are.
- **The orbital elements**: a file that this computer's interfaces
  import, in OMM, CelesTrak's JSON and XML, or as two-line elements,
  since catalogue numbers now pass 99,999, which two-line elements
  cannot write; or, as the option of this computer that Q6 designed,
  off by default, CelesTrak's, at most once a day while the plugin runs,
  for the listed satellites' numbers alone, with Radiolack's user agent.
  Kept with the settings, each with its age, which the table shows and
  which warns past a week; a problem report says whether the option is
  on, never which satellites.
- **The passes** over the next 24 hours, from the antenna's position,
  which Decode already holds, above the minimum elevation, a setting of
  the plugin, 5° by default: each one's rise, highest point and set,
  their times, azimuths and elevation. Without the antenna's position
  or the elements, the plugin waits and says which it needs.
- **A satellite per entity**, keyed by its number, with its latest
  figures: azimuth, elevation, range, its Doppler at each of its
  frequencies, its next pass, its position under it; on the map, its
  shape, its track over the ground and the circle within which it is
  seen.

### Follow

- **On a satellite's row**, while it is above the horizon or during the
  notice's five minutes, for one of its downlinks, the one its row's
  list shows, the first by its use by default (Follow's downlink,
  below): the VFO takes the downlink's mode and frequency plus
  its Doppler, computed again ten times a second, steps of 20 Hz at
  most at 70 cm, and the offset that the user adds.
- **The receiver stays**: the Doppler lies within the span. Where the
  frequency lies outside it, Follow tunes the receiver once, as a
  bookmark does, which a reserved receiver or a receiver that does not
  tune refuses, saying why.
- **One Follow per radio**; Stop in the chip and in the tab ends it, and
  so does the pass's set, the VFO brought back to the nominal frequency;
  starting a scan ends it, and starting Follow stops a scan, as tuning
  by hand does.
- **Every client** starts and stops it, remote devices included, as they
  tune; the readout's chip shows on each interface that shows the radio.

### Follow's downlink

Decided with the owner on 2026-12-10, one question at a time, after a
pass where Follow on the ISS put the VFO near 437 MHz: it took the
downlink nearest the VFO, which listening to AO-123 had left near
435 MHz, and the line above the table that named it went unnoticed.

- **A list in the row's Downlink cell**, for a satellite with several
  downlinks, each named by its use, frequency and mode ("Voice
  145.800 NFM"); Follow, in the row and in the notice, takes the one it
  shows. A satellite with one downlink shows it as text. On one view,
  the list stands on a line of its own under the satellite's, across
  the table, as the Downlink column is left out there.
- **By default, by use**: voice, then the repeater, APRS, SSTV, a
  beacon and telemetry, those of one use in the file's order, whatever
  the VFO's frequency; the engine takes the same when a `follow`
  message names no downlink.
- **Remembered per satellite, by each interface**, with its
  preferences, as the units and the maps' settings are: this computer's
  interfaces one set, each paired device its own. The one followed
  shows on every interface while it is followed.
- **Another downlink chosen during Follow** takes the VFO there at
  once, Follow going on, the offset back to zero, as it held for the
  other frequency.
- Set aside: a menu beside Follow, which makes two small targets side
  by side for a finger; a Follow per downlink under the sky plot; the
  downlink nearest the VFO, or the file's first, as the default; one
  choice shared by every interface, which the protocol and the store
  would have to carry; a list held still during Follow.

### The satellites' interface

Chosen by the owner on clickable mock-ups on 2026-12-08: layout A on
the computer, Passes | Map on the iPhone.

- **The tab, in the pane beside the spectrum**: from the top, the sky
  plot or the map, which a switch, Sky | Map, chooses, then the
  timeline, then the table. In the whole window, the sky plot and the
  map side by side, without the switch, the timeline and the table
  under them.
- **The sky plot**: the selected satellite's pass seen from below,
  rings at 0°, 30° and 60° of elevation, the minimum elevation dashed,
  the rise's and the set's times written at their ends, and where the
  satellite stands now while it is up.
- **The timeline**: the next 24 hours, a row per satellite, a block per
  pass whose height follows its highest elevation, a line at the
  current time; a press on a pass selects its satellite, as a press on
  its row does.
- **The map**: the plugin's own, its settings as every plugin's map's,
  with the selected satellite's track over the ground for one orbit and
  the circle within which it is seen.
- **The table**: a row per satellite, its name, its next pass (its rise
  and in how long, or "up, sets" and the set's time), its highest
  elevation, its azimuth and elevation while up, the downlink that
  Follow takes, its use, frequency and mode, a list where it has
  several, its Doppler while up, and Follow, enabled while the satellite is up
  or within the notice's five minutes, "Following" while it follows.
  Above it, the number of satellites, how many are up and the
  elements' age.
- **Follow's chip**, in the readout beside the frequency: "Doppler" and
  its value in kHz, the offset after it once the user adds one with
  the wheel or a drag over the spectrum, and Stop. The status line says
  which satellite is followed until it sets.
- **The notice**, in the status line and the tab: the satellite, when
  it rises and from where, its highest elevation, and Follow.
- **On the iPhone, one view at a time**: Passes | Map. Passes holds the
  sky plot, the timeline and the table one under the other, so that
  where to look, when, and Follow fit on one screen; the table leaves
  out the azimuth and elevation and the downlink to fit 390 points, but
  for a satellite's list of downlinks, on a line of its own under its
  row.
  "‹ Spectrum" shows the spectrum with Follow's chip, and the pane's
  handle, named after the plugin, brings the tab back.
- **Its settings**, in the tab's settings as every plugin's: the
  minimum elevation, the user's satellites, the elements' import and
  CelesTrak's option, this computer's alone for the last two; the
  greyed APRS uplink below them.

### The uplinks, greyed

- APRS's functions, frames from KISS programs, the position beacon and
  messages, toward a satellite's APRS uplink, with the path that its
  operators give (`ARISS` for the ISS), at the uplink's frequency
  corrected for the Doppler so that it reaches the satellite on its
  own: through `transmit.request`, which refuses them while `ENABLED` is
  False ([`outputs-and-transmit.md`](outputs-and-transmit.md),
  Inventory), shown greyed in the plugin's settings, without personal
  defaults: the station's call sign empty, no band, the lowest power,
  each function off.
- Their tests read the frames back with Radiolack's own decoders, into
  a collecting sink, never through the seam nor a device, as APRS's
  are.

### Not in it

Each left for a later step, the owner's goal being a complete SDR
toolbox:

- Scheduling and Follow by itself: with Meteor-M.
- SSTV: its own plugin, right after this step
  ([SSTV, the fourth plugin](#sstv-the-fourth-plugin)).
- The voice uplink to an FM repeater: with the VFO's voice transmission,
  designed on 2026-12-13 ([`outputs-and-transmit.md`](outputs-and-transmit.md),
  Part 3, Repeaters): TX during Follow takes the repeater's uplink, its
  Doppler's correction and its tone.
- A rotator's control, the antenna pointed at the satellite: later, its
  own design.
- The satellites' telemetry and the ISS's Ham TV at 2.395 GHz: later,
  each a plugin of its own.

### The satellites' tests

- The predictions against `python3-sgp4`'s own test vectors and fixed
  elements, the passes for a fictitious position at sea, the Doppler
  against its formula; no network: the CelesTrak option against a
  stand-in server on 127.0.0.1, as the map's tiles are.
- A device of the fake rtl_tcp program that serves a satellite's NFM
  carrier, its Doppler following fictitious elements, on which Follow
  keeps the VFO; the satellites' file and the user's checked as the band
  plans are.
- pip takes `sgp4` as an optional extra, `satellites`, which CI
  installs; the package's tests pin its Recommends.

### The satellites' pull requests

1. This design, with its decisions in [`scoping.md`](scoping.md).
2. The interface's design: clickable mock-ups of the tab, the timeline,
   the sky plot, the table, Follow's chip and the iPhone's one view at
   a time, the owner's choice written here
   ([The satellites' interface](#the-satellites-interface)). No interface code
   before it.
3. The data and the predictions: `web/satellites.json` and its sources,
   the user's satellites in the store, the elements' import and
   CelesTrak's option, the passes, the package's Recommends.
4. The plugin: the core's input without samples, its entities, the
   notice, Follow and APRS's channel following it, the protocol,
   `--decode satellites`, the fake rtl_tcp's device and
   `tools/watch_plugin.py`. Split by the owner on 2026-12-09 into 4a,
   the engine, and 4b, the interface: the table with Follow, Follow's
   chip, the notice in the status line and the plugin's settings
   ([Where the satellites' plugin stands](#where-the-satellites-plugin-stands-2026-12-09)).
5. Its views: the timeline, the sky plot, the satellites on the map
   ([Where the satellites' views stand](#where-the-satellites-views-stand-2026-12-09)).
6. The APRS uplink, greyed.

No spike: SGP4's cost is a few microseconds a position, and its
accuracy is the library's, which the tests check.

### The satellites' done when

The satellites' step is done when the owner, on the laptop with a 2 m
dipole, sees the ISS's next passes in the table, the timeline and the
sky plot at the times a public tracker gives within a minute, gets the
notice before one, presses Follow and hears its voice, or sees its
packets decoded by APRS, through the pass without touching the VFO, on
the desktop and the iPhone; and sees the APRS uplink greyed.

### Where the satellites' data stands (2026-12-09)

Their pull request 3, the data and the predictions, the engine and the
protocol alone, the owner's choice: no interface before pull requests 4
and 5.

- **`web/satellites.json`** (`satellites.py`): the ISS, its voice, its
  repeater, APRS and SSTV, and the FM satellites that AMSAT reported
  heard in the week before, SO-50, AO-123, RS95S and SO-131, each line
  sourced in [`band-plan.md`](band-plan.md), The satellites' file. The
  user's satellites, 50 at most, are saved as `satellites.json`, one
  that carries a shipped satellite's catalogue number replacing it; the
  `satellite` command adds, changes and removes them from any client.
- **The orbital elements** (`elements.py`): OMM in JSON and in XML, a
  document type refused, and two-line elements with their checksums and
  Alpha-5 numbers, 16 MiB at most, imported from a file by its full
  path from this computer's interfaces alone (`satellite_elements`), as
  the map's tile file is, read in a worker thread; the latest set of
  each listed satellite kept with its source in `elements.json`, the
  others forgotten.
- **CelesTrak's option** (`celestrak.py`): off by default, saved with
  the settings and named in a problem report without the satellites;
  the client asks the GP service for the listed numbers alone, once a
  day at most, and stops at the first answer other than 200. Nothing
  calls it before pull request 4, the owner's choice; it is tested
  against a stand-in on 127.0.0.1.
- **The predictions** (`orbits.py`): SGP4 through `python3-sgp4`,
  imported when first used, propagated in minutes from the epoch kept
  to the microsecond; TEME to Earth-fixed by IAU 1982's sidereal time;
  the look from the antenna, the Doppler of a downlink and an uplink's
  correction, and the passes above 5° over 24 hours, a pass under way
  searched back an hour. `tests/test_orbits.py` checks SGP4 against
  its published test vectors (within 4 mm), the frame against
  Vallado's example and the looks and passes against Skyfield's,
  computed apart (passes within 0.15 s).
- **The package** recommends `python3-sgp4`; the `satellites` extra
  installs `sgp4` for pip and CI.
- **The protocol**: the `satellites` message, to every client, and the
  `satellite` and `satellite_elements` commands, added without raising
  its version.

### Where the satellites' plugin stands (2026-12-09)

Their pull request 4a, the plugin in the engine, then 4b, its interface,
the owner's split. 4b holds the whole interface, the editor of the
user's satellites included, the owner's choice of 2026-12-09. The
timeline, the sky plot and the map wait for pull request 5.

- **The core's input without samples**, `none` (`core.py`): the plugin's
  thread calls its decoder once a second, at its first rate, with an
  empty block that carries the time and the engine's sky, and a plugin
  that takes it takes no other. A decoder that raises `Waiting` puts
  its plugin in the `waiting` state with the reason it gives.
- **The sky** (`sky.py`): the satellites listed, their kept elements and
  the antenna's position, one snapshot that the engine replaces whole
  at each change and sends to the radios' processes; each radio keeps
  its own SGP4 propagators.
- **The plugin** (`plugins/satellites.py`): one entity per listed
  satellite with elements, keyed by its catalogue number, kept 30 s:
  its name, `up` above the minimum elevation, its azimuth, elevation,
  range and range rate, the point under it and its height, each
  downlink with its Doppler, the current or next pass's rise, highest
  point and set, with their times and azimuths, the next 24 hours'
  passes, `notice` during the five minutes before a rise, `followable`
  while up or noticed, and the elements' epoch. Its setting, Minimum
  elevation, 0 to 60°, 5° by default. It waits, saying why, without the
  antenna's position, without any listed satellite's elements, or
  without `python3-sgp4`. The passes are computed again each hour, at
  each change of the sky or the setting, and once the first has set.
- **Follow** (`radio.py`, the protocol's `follow` message and state): on
  a radio where the plugin runs, for a satellite up or noticed, on one
  of its downlinks, by default the first by its use (`sky.py`,
  `default_downlink`, Follow's downlink, above). The VFO takes
  the downlink's mode, with its usual filter width when the mode
  changes, the user's width kept otherwise, and stands on its frequency plus its Doppler and
  the user's offset, ten times a second, which the clients learn
  without a save at each step. The receiver tunes once, as the design
  says. **Tuning the VFO another way ends Follow**, the owner's choice
  on 2026-12-09: a typed frequency, a bookmark or the band plan, and an
  older interface's tuning, which knows no offset; the wheel and a drag
  send an offset (4b, below), and the mode and the filter leave Follow
  running. A scan, a reserved, calibrated, checked or replaced
  receiver, the plugin's stop, the satellite unlisted or without
  elements and the pass's set end it too; all but a tuning and a scan
  bring the VFO back to the downlink's frequency.
- **APRS's channel follows**: a channel that a plugin takes on one of the
  followed satellite's downlinks moves by that downlink's own Doppler
  and the offset scaled to it, its filter shifted without being built
  again.
- **Its phase goes on** (`dsp.FftFilter.set_shift`, 2026-12-26). The
  filter shifts by whole bins of its transform, then by what is left, and
  until then its output turned by up to half a cycle each time a shift
  moved from one bin to the next: 14 times in the minute around a pass's
  highest point on Meteor-M's channel, whose bins are 125 Hz wide at
  1.024 MS/s. The effect, on the test modulators' signals, the shift
  following the Doppler ten times a second, the same samples through both:

  | Meteor-M, 72k, C/N in 150 kHz | Lines, jumping | Lines, going on | Frames lost at a move, jumping | going on | Frames lost elsewhere, jumping | going on |
  |---|---|---|---|---|---|---|
  | 3 dB, four passes of a minute | 90.2% | 91.2% | 8 of 112 | 3 of 112 | 56 of 1996 | 54 of 1996 |
  | 4 dB, four | 99.0% | 99.1% | 3 of 112 | 0 of 112 | 3 of 1996 | 5 of 1996 |
  | 10 dB, one | 97.5% | 100% | 3 of 28 | 0 of 28 | 0 of 499 | 0 of 499 |

  The frames at a move are the one that it falls in and the next. At
  10 dB, where noise loses nothing, every frame lost was at a move; at 3
  and 4 dB, the frames lost there fall to about the share that noise
  loses elsewhere, which is most of what is lost in both. APRS on a
  downlink at 435 MHz lost nothing to it: 119 packets of 120 at 10 dB in
  12.5 kHz and 120 of 120 at 14 dB, with the jumps and without them. A
  channel's recording holds the same samples, its phase whole since.
- **CelesTrak's option fetches** (`engine.py`): while it is on and the
  plugin runs or waits on a radio, once a day at most, checked each
  hour, the start of the latest fetch saved with the settings and sent
  with the satellites message, with the reason a fetch stopped short.
  The legal notice names CelesTrak.
- **`--decode satellites`** starts it at start, on a receiver that
  tunes or not.
- **Tests**: `tests/satellite_sky.py` places a fictitious satellite's
  circular orbit so that its pass is highest over a fictitious position
  at sea at a given time, writes its elements as CelesTrak's JSON and
  makes its NFM downlink, off by its Doppler; the fake rtl_tcp program's
  `satellite` device serves it at 145.880 MHz.
  `tests/test_satellites_plugin.py` checks the core's input, the sky,
  the decoder, Follow on the fake rtl_tcp, the VFO within 25 Hz of the
  carrier, the channel's shift and CelesTrak's fetches against a
  stand-in; `tests/test_radioproc.py` follows from a radio's process,
  and `tools/watch_plugin.py` prints the satellites and the one
  followed.
- **The tab** (4b, `satellitetab.js`, `pane.js`): the table, a row per
  satellite with elements, those up first by their set, then by their
  rise, those without a pass last: the pass's time or "up, sets", the
  time to its rise, its highest elevation, the azimuth and elevation
  while up, the downlink followed or the one that Follow takes, named
  by its use, in a list where the satellite has several, with its
  Doppler, and Follow, greyed while the satellite is neither up nor
  noticed or the plugin does not run, Following while it follows, whose
  press stops it. A pane narrower than 520 px, and one view at a time,
  leave out the azimuth, elevation and downlink, a satellite's list of
  downlinks then on a line of its own under its row. The downlink
  chosen in a list is kept per satellite with the interface's
  preferences, one text, `downlinks`, "NUMBER:HZ" pairs, the latest
  first, the oldest left out beyond a preference's 100 characters, a
  choice of the default removed; one chosen during Follow is followed
  at once, the offset back to zero. The table's figures, the selection
  and the notice's text change in place while its rows, downlinks and
  Follow's buttons stay, so that an open list stays open as the table
  changes every second. The line above the
  table counts the satellites, those up and those without elements,
  and says the oldest elements' age, worth replacing past a week. The
  notice, while none is followed, shows above the table and at the
  start of the status line, each with Follow.
- **Follow's chip and the offset** (4b, `main.js`): under the frequency,
  the Doppler and the offset with Stop; the status line says the
  satellite followed and its set, and why Follow ended. The wheel, a
  drag of the spectrum and the arrow keys, the owner's choice of
  2026-12-09 for the last, send an offset rather than end Follow, by
  the fixed tuning step, or with Automatic 100 Hz in NFM and 10 Hz
  otherwise, within ±50 kHz, the notches that come before the engine
  answers added up.
- **The settings** (4b, `satelliteform.js`): beside Minimum elevation,
  the satellites listed, each with Change, the user's with Remove, or
  Restore over a shipped one, at a second press; Add a satellite and
  Change open a form, its checks the engine's, a satellite of the
  user's keeping its catalogue number; the elements' file imported by
  its path and CelesTrak's option, this computer's alone; and the
  antenna's position, the maps' own fields (`AntennaFields`), since the
  satellites' tab has no map before pull request 5, the owner's choice
  of 2026-12-09.
- **CI**: the interface's workflow installs the `satellites` extra, so
  that the browser tests follow the fake receiver's satellite.

### Where the satellites' views stand (2026-12-09)

Their pull request 5, as [The satellites' interface](#the-satellites-interface)
lays them out. Where it was silent:

- **The data** (`satellites.py`): each entity carries `path`, the way
  across the sky of its pass under way or its next one, [azimuth,
  elevation] in tenths of a degree from its rise to its set, 40 points
  at most, at least 10 s apart, and `ground_track`, one orbit's
  [latitude, longitude] in hundredths, centred on now, at most 120
  points, at least 90 s apart, on a grid of whole steps. Each is
  computed again only at a new pass or a new step, about 10 ms for a
  track; both come with the results each second, about 1.6 KB for each
  satellite with elements. The plugin declares the views `table` and
  `map`.
- **The selection** (`satelliteviews.js`): the satellite the user chose,
  by a press on its name in the table, a pass on the timeline, its dot
  in the sky plot or on the map, while it is listed; else the one
  followed; else the table's first. Each interface keeps its own.
- **The sky plot**: a canvas drawn again only when what it shows
  changes, north up and east at the right, the selected pass's way,
  its rise and set times, every satellite up where it stands, named,
  the selected one brighter; its label says the pass in words.
- **The timeline**: the satellites by name, eight rows shown and the
  rest scrolled, each pass from its rise to its set, at least 3 px
  wide, the selected satellite's row brighter and its next pass
  outlined, the hours every three on the clock, local, and a line at
  now, drawn again each minute. A press within 4 px of a pass on its
  row selects its satellite.
- **The map**: the plugin's map, one `MapView` with the other plugins'
  (`setKind`), which keeps each kind's view apart. It opens on the
  whole world's width, its zoom going out to the whole world, and the
  antenna's button keeps that zoom while deeper. Every satellite where
  it stands, as the other maps draw their entities, the selected one's
  ground track and its circle at 0° of elevation, cut at the
  antimeridian. Map settings' Tracks keeps its meaning, the way each
  satellite came, beside the ground track that is always drawn, the
  owner's choice of 2026-12-09. The range rings, drawn wider than ever
  on the world map, are cut at the antimeridian too.
- **One view at a time**: Passes | Map; the map's foot gives the
  selected satellite's next pass, highest elevation, azimuth and
  elevation, downlink and Doppler, with × to close it; Follow stays in
  Passes' table.
- **Tests**: `tests/test_satelliteviews.py` runs the geometry in Node;
  `tests/test_satellites_plugin.py` checks the way and the track
  against the orbit; the browser tests switch the views, select by the
  timeline, check the whole window's side by side and the phone's
  Passes | Map.

### Where the uplink stands (2026-12-09)

Their pull request 6, the APRS uplink, greyed, as the owner chose on a
mock-up on 2026-12-09: one switch, APRS uplink, below the satellites'
settings, rather than one per APRS function, which APRS's settings
already hold; under it, greyed, the satellite (the one followed), the
uplink (its APRS uplink, corrected for the Doppler) and the path (its
operators', `ARISS` for the ISS). Behind the gate,
`aprsfunctions.uplink` reads a satellite's APRS uplink from the
satellites' list, the first whose use is `aprs` and that has a path,
and `aprsfunctions.through` gives the frequency to send at,
`orbits.uplink_correction_hz` from the range rate, and APRS's frames
re-addressed to that path, the beacon's, the messages' and
acknowledgements', and KISS programs', each with its function's id,
the digipeated ones left on the ground. Nothing calls them while
`transmit.ENABLED` is False: the satellites' plugin declares the
function, `aprs_uplink`, and the frames would go through
`transmit.request` as APRS's do, with the licence's band check on the
corrected frequency. `tests/test_transmit_functions.py` drives them
into a list, reads a frame back through the AFSK decoder, checks the
band and, with SGP4, the Doppler of a fictitious pass, below the
frequency while the satellite rises and above it as it sets.

### Where the satellites' audit stands (2026-12-17)

The plugins' audits of 2026-12-17 found twelve points in the
satellites' plugin, fixed in one pull request on the owner's word:

- A radio in a process of its own follows the band plan's changes
  again (`radioproc`, the plan's copy calling `plan_changed`).
- A satellite that SGP4 can no longer propagate, such as one past its
  decay, leaves the table alone rather than making the plugin wait; a
  pass cut short by SGP4's decay sets where SGP4 still places it
  (`orbits._edge`, `_highest`); passes due are searched again within
  `REFRESH_BUDGET_S` of each second, one at least, rather than all at
  once every hour.
- An XML elements file is read as a stream, an `omm` within another
  and elements nested deeper than `MAX_XML_DEPTH`, 16, refused.
- A set of elements dated more than 30 days after this computer's clock
  (`elements.AHEAD_S`) is left out of an import, which says so in the
  outcome's `ahead`, and of CelesTrak's fetch, which its problem says;
  one kept that far ahead keeps no newer set out, and nothing is
  forgotten at start, as the clock may be the one that is wrong. Their
  age reads "dated ahead".
- Follow searches its pass's set again each time it reaches the end of
  the two hours that it searched (`Followed.search_set`).
- Follow ended by its satellite names what may have changed; an APRS
  uplink's path takes eight hops at most, each written as AX.25 writes
  an address; the log names no satellite.

## SSTV, the fourth plugin

Designed with the owner on 2026-12-08, one question at a time, right
after the satellites, as their design decided: SSTV is a plugin of its
own, which serves the ISS's SSTV events, shortwave's image centres and
2 m alike, and brings the images, the kind of result that no plugin
gave yet, with the gallery that Meteor-M takes up. It decodes the VFO's audio, which Follow
keeps on a satellite ([Satellites, the third plugin](#satellites-the-third-plugin)).

### SSTV's decisions (2026-12-08)

Taken with the owner, in this order:

- **Every known mode**, the owner's choice over the common modes alone
  and over the ISS's first: Robot (12, 24, 36 and 72), Martin (1 to 4),
  Scottie (1 to 4 and DX), PD (50, 90, 120, 160, 180, 240 and 290),
  Wraase SC2 (30 to 180), Pasokon (P3, P5 and P7), MMSSTV's narrow
  modes (MR, MP and ML) and the black-and-white modes, each from its
  published timing, read again for its pull request. Set aside: the
  common modes alone; the ISS's (PD120, PD180 and Robot 36) first.
- **The images kept in the gallery, a button and a setting**: the
  gallery keeps the latest images in memory, each with Save, which
  writes it into the recordings folder; a setting, Save every image,
  off by default and saved with the radio, writes each image as it
  ends, for an ISS event followed without watching. Set aside: every
  image written while the plugin runs, which fills the folder with
  noisy and cut images; Save alone, which loses what came while the
  user was away.
- **Sending an image built behind the gate and greyed**: the encoder,
  an image into SSTV's audio, is written in this step, read back by the
  plugin's own decoder, and asked through `transmit.request`, which
  refuses it; the audio's way to a transmitter, an SSB or FM modulator,
  comes with the VFO's voice transmission, designed right after this
  step ([`outputs-and-transmit.md`](outputs-and-transmit.md),
  Inventory). Set aside: the inventory's line alone, the encoder
  written with the voice; no transmission shown, which the owner's rule
  of 2026-12-06 excludes for a function that an amateur licence allows.
- **Suggested on the band plan and on the satellites' SSTV downlinks**:
  `decoder: "sstv"` on the four plans' "Image modes centre" entries,
  and the button during Follow of a satellite's downlink whose use is
  SSTV, an ISS event's. Set aside: the band plan alone; no suggestion.
- **Automatic, with a forced mode**: the mode from the VIS code, else
  from the period of the sync pulses; the slant corrected from the
  sync pulses; the tuning's error, in SSB, measured on the 1200 Hz sync
  tone and corrected; a setting, Mode, Automatic or one mode imposed.
  An image cut short is kept, marked incomplete. Set aside: the audio
  of the latest images kept to decode them again with another mode or
  a slant set by hand, as MMSSTV does, a few megabytes an image; the
  VIS alone without corrections, which loses the images whose start
  was missed, many of an ISS pass.
- **A spike first**, its rules set before the measure
  ([SSTV's spike](#sstvs-spike)): the cost is small, the audio at
  12 kHz, but the quality against the noise is unknown.
- **Its tab, layout A**, chosen on a clickable mock-up
  ([SSTV's tab](#sstvs-tab)).

### What SSTV is

- **A plugin, `sstv`**, of the VFO's audio, in every mode of the VFO
  that carries it: USB and LSB on shortwave, as the plans' image
  centres give, NFM for the ISS and on 2 m. Its tab's head says where
  it decodes, "the VFO's audio, USB".
- **Decoding** (`plugins/sstv.py`'s blocks, apart from the plugin and
  tested alone): the audio's instantaneous frequency, from its analytic
  signal; the VIS code, its leader, start bit, seven bits and parity,
  or MMSSTV's two bytes;
  the sync pulses, whose period names a mode without its VIS; each
  family's line, its colours in their order (Martin's and Scottie's
  green, blue and red; Robot's and PD's luminance and chrominance;
  Wraase's, Pasokon's and MMSSTV's), the pixels placed by the line's
  time from the sync pulses; the slant, the line's period fitted to the
  sync pulses as they come; the tuning's error from the sync tone's
  frequency; and the FSK ID, the call sign that a station sends after
  its image, when it does.
- **What it never does**: it touches neither the VFO nor the squelch.
  In NFM, the info line says when the VFO's squelch cuts the audio
  during an image (since the plugins' audit, SSTV-03: "squelch cut the
  audio for 0.6 s"); in every mode, how much audio was lost during it
  ("0.5 s of audio lost").

### SSTV's images

- **A new kind of result**, which the core gains with SSTV and Meteor-M
  takes up: an image, its time, mode, size, frequency, FSK ID, and
  whether it is complete. The image being received goes to the clients
  that follow the plugin, its new lines a few times a second; an image
  that ended goes on demand, as a PNG, as a recording's download does.
- **The gallery keeps the latest 50**, in memory, as a journal keeps
  its messages; stopping the plugin empties it.
- **Save**, on each image, writes it into the recordings folder as a
  PNG, named after its time, the plugin and its mode
  (`2026-12-08_14-30-00Z_sstv_pd120.png`), which the folder's list,
  downloads and deletions take as they take the recordings, with their
  checks of free space; the button then says Saved. **Save every
  image** writes each image as it ends, complete or not, the setting
  saved with the radio, off by default; never at start without it.
  Remote devices press Save as they start recordings; the folder stays
  this computer's choice.
- **Download**, on each image, gives it to the device that looks at
  it, an iPhone included, without writing it on the computer.
- **A message per image**, the journal's line: its time, mode,
  frequency and FSK ID. No saved journal: the images are the files.
- What the user saved belongs to the user: the files never go to the
  network, and a problem report says neither their names nor their
  content.

### SSTV's tab

Chosen by the owner on a clickable mock-up on 2026-12-08: layout A,
in the pane, the whole window and on the iPhone.

- **The image being received**, large, at the top, its lines drawn as
  they come, with Live; once it ends, the latest image stays there with
  Save and Download. A press on an image of the gallery shows it there
  instead, with Save, Download and Live, which brings the image being
  received back.
- **The info line** under it: the mode and how it was found (VIS or
  sync), the line and the lines in all, the time left, the tuning's
  error corrected, the slant corrected; while none comes, "Waiting for
  an image: VIS or sync" and the Mode setting.
- **The tuning indicator** under the info line: the audio's spectrum
  from 1000 to 2500 Hz, the sync's 1200 Hz marked, black's 1500 Hz and
  white's 2300 Hz dashed, so that a tuning by hand in SSB lands the
  sync on its mark.
- **The gallery**, a strip at the tab's foot, newest first, the image
  being received first with its progress; each thumbnail with its time
  and mode, and "incomplete" or "Saved" when they apply.
- **The journal**, chosen by the owner on 2026-12-11: Gallery | Journal
  at the tab's foot, the gallery shown first; a line per image and one
  per FSK ID, which keeps a trace of an image cut too short to be kept.
- **An image chosen stays** while a new image comes, the owner's choice
  of 2026-12-11: the thumbnail of the image being received shows it
  growing, and Live brings it back large; with none being received,
  Latest shows the latest.
- **In the whole window**, the image, the info line and the indicator
  at the left, the gallery a grid at the right over the journal.
- **On the iPhone, one view at a time**, as every plugin: the tab holds
  the same stack, the image, the info line, the indicator and the
  gallery's strip, which fit 390 points; "‹ Spectrum" goes back.
- **Its settings**, in the tab's settings as every plugin's: Mode
  (Automatic or one mode), Save every image, and below them the greyed
  Send an image.
- Set aside: Live | Gallery, one view at a time, which hides the images
  received during a reception; the gallery's grid first, the image
  being received a thumbnail that fills.

### Sending an image, greyed

- **Send an image**, in the plugin's settings, greyed with Why?'s card
  ([`outputs-and-transmit.md`](outputs-and-transmit.md), The
  interface): an image chosen, its mode, the station's call sign in its
  FSK ID and over the image, without personal defaults (no call sign,
  no band, the lowest power, the function off).
- **The encoder** (`plugins/sstv.py`'s writer, apart from the tests'
  modulator): an image into SSTV's audio, its VIS, sync pulses and
  lines, continuous in phase, for every mode the decoder reads, and the
  FSK ID; its tests read it back with the plugin's own decoder, into a
  collecting sink, never through the seam nor a device.
- **Through `transmit.request`**, which refuses it while `ENABLED` is
  False; past it, the audio would go through the VFO's voice
  transmission (`voice.Voice.image`), in the VFO's mode at the VFO's
  frequency plus the shift, push to talk's one transmission at a time
  and the log, since the voice's pull request 5
  ([`outputs-and-transmit.md`](outputs-and-transmit.md), Part 3).

### SSTV's band plan and suggestion

- `decoder: "sstv"` on the "Image modes centre" entries that the plans
  already hold, from their primary documents: 3.735, 7.165, 14.230,
  21.340 and 28.680 MHz in every plan, 3.845 MHz in the Americas' and
  Asia-Pacific's, 144.500 and 1296.500 MHz in Europe's and France's.
  `tests/test_bandplan.py` checks that each names a plugin that exists.
- The suggestion as designed for a plugin of the VFO's audio
  ([The suggestion](#the-suggestion)): the button on the VFO's
  frequency, whose press starts SSTV at once, as it takes neither the
  receiver nor the VFO.
- **During Follow** of a satellite's downlink whose use is SSTV, in
  `web/satellites.json` or the user's satellites, the same button shows
  under the frequency, an ISS event's.

### SSTV's limits

- Re-decoding an image with another mode or slant: no audio is kept.
- MMSSTV's narrow modes (MP-N and MC-N), whose sync and video tones no
  source gives whole ([SSTV's other modes](#sstvs-other-modes-2026-12-11)).
- The deduced modes (Robot 12 and 24, Wraase SC-2 30, 60 and 120, the
  black-and-white 8, 24 and 36): built from what their sources give,
  their gaps deduced, never checked against a station's image.
- The FSK ID in MMSSTV's format alone, which no standard fixes.
- Fax on shortwave (HF fax): its own plugin
  ([Weather fax, the twelfth plugin](#weather-fax-the-twelfth-plugin)).
- The ISS's Ham TV at 2.395 GHz: later, a plugin of its own.
- Sending, until the gate opens and the VFO's voice transmission brings
  its modulators.

### SSTV's spike

`tools/measure_plugins.py --plugin sstv`, on the tests' modulator, its
rules set with the owner on 2026-12-08 before the measure:

1. **Cost**: 5% of one core at most, back to back, as spike 7's rule
   reads the work.
2. **Modes found**: 95% of the images of each family at least, by VIS
   or by sync, at 10 dB of S/N in 3 kHz as SSB's audio, and at 10 dB
   of C/N in 12.5 kHz through the NFM demodulator with the squelch
   automatic.
3. **Nothing started** over an hour of noise alone.
4. **Corrections**: with the transmitter's clock off by 0.1% either way
   and the tuning off by 100 Hz either way, the image straight within a
   pixel over its height, and its colours' mean error under 5% of the
   full scale at 20 dB; that error read as the colours' cast, on the
   owner's word after the measure ([SSTV's spike's
   result](#sstvs-spikes-result-2026-12-10)).

The spike decodes the three main families, Martin and Scottie, Robot
and PD, with the VIS and the sync; its report says whether the decoder
stays Python, as APRS's did.

### SSTV's spike's result (2026-12-10)

Measured on the owner's laptop, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin sstv` at its defaults, in about
eleven minutes on an idle computer: four runs, each sending, each way
and at 6, 8, 10, 12 and 15 dB, five images of each family with their
VIS and one without, from its fourth line, 12 s of lines each, then
every mode once, whole, at 20 dB with its clock and tuning off, and an
hour of noise alone each way. SSB's audio is the modulator's through
the VFO's USB passband, 100 to 2700 Hz, its tones within 100 Hz;
NFM's, FM of 3 kHz' deviation, its carrier within 1 kHz, through
Radiolack's NFM demodulator with the squelch automatic, open over the
noise alone. The blocks decode Martin 1 to 4, Scottie 1 to 4 and DX,
Robot 36 and 72, and PD 50 to 290 (`src/radiolack/plugins/sstv.py`).

- **Processor time**: 1.24% of one core on SSB's audio and 1.28% on
  NFM's, back to back, the decoder alone; 2.3% with the computer's
  other work at a load of 5 to 7.
- **Images found**: 100% of each family at 10 dB, both ways, every one
  by its VIS; 100% without their VIS, by their pulses, at 8 dB and
  above, and at 6 dB but for one Martin and Scottie image in four as
  SSB's audio. No image returned that was not sent, nor any twice, among
  719.
- **Nothing started over an hour of noise**, as SSB's audio and through
  NFM with the squelch open. The first measure started 47 images
  through the open squelch: its noise makes dozens of chance pulses a
  second, which at times line up a long line apart (Martin 1 and 2,
  Scottie DX). A chain of pulses now names a mode only when its
  pulses' tones agree, all but one within 20 Hz of their median: real
  chains stay within 14 Hz at 6 dB (99% of them), the chance ones
  spread over 30 to 100 Hz; 30 Hz still let one image start in an
  hour. The same measure found that a tone from the very first sample
  stopped the decoder with an error, the band-pass filter's start read
  as a pulse before the first frequency kept, as when decoding begins
  within an image; such a pulse is now left out.
- **Corrections**: the 72 images whole, the clock found to the 0.001%
  and the tuning within 5.3 Hz, the largest slant 0.97 px (PD 120;
  0.8 px without any error), the colours' cast 0.48% at most. Their
  mean absolute error, 1.2 to 4.2% in Martin's and Scottie's RGB modes,
  is 5.0 to 6.8% in Robot's and PD's YCbCr modes, but for PD 90: the
  noise's, as the same images without any error give the same figures
  (Robot 36, 6.54% without, 6.41% with), 2.0 to 3.3% at 30 dB and 0.7
  to 2.3% at 60 dB; their fast colour-difference scans give a pixel
  few samples (Robot 36's colours, 1.65 a pixel).

Decided on 2026-12-10 by the owner: rule 4's colours read as their
cast, each colour's mean error, which a tuning wrongly corrected moves,
the mean absolute error staying in the measure's table; so read, the
four rules pass, and the decoder stays Python. Set aside: 7% for Robot
and PD; rule 4 at 30 dB; smoothing the colours in the decoder, an
uncertain gain for a sharpness lost.

### SSTV's other modes (2026-12-11)

Pull request 3 brings the other modes and the FSK ID, written from
their published descriptions, no other program's code:

- **The sources**: Martin Bruchanov's "Image Communication on Short
  Waves", chapters 3 to 5, in their version of 2025-11-13, for every
  mode's timing and VIS code; JL Barber's "Proposal for SSTV Mode
  Specifications" (Dayton, 2000), for Wraase SC-2 180's and Pasokon's
  lines; and, for the FSK ID, the description that MMSSTV's author
  gives of its format (its `fskid.txt`), with other programs' notes,
  read as prose.
- **The modes added**, 30: Robot 12 and 24; Wraase SC-2 30, 60, 120 and
  180; Pasokon P3, P5 and P7; MMSSTV's MP73, MP115, MP140 and MP175,
  MR73, MR90, MR115, MR140 and MR175, and ML180, ML240, ML280 and
  ML320, whose VIS has two bytes, 0x23 first, each with an odd parity
  bit; Robot's black-and-white 8, 12, 24 and 36, a VIS code for each
  colour, each naming the mode. The decisions called MMSSTV's MP, MR
  and ML its narrow modes: those are MP-N and MC-N, left out below.
- **Decided on 2026-12-11 by the owner: the modes whose sources are
  incomplete are built, their gaps deduced and marked** (`Mode.deduced`):
  Robot 12, the handbook's table as it reads, without a porch; Robot 24,
  Robot 72's line in 200 ms, one line for two rows; Wraase SC-2 30, 60
  and 120, SC-2 180's sync and porch, the handbook's scans and line
  rate, the rest of the line after blue; the black-and-white 8's line
  from its line rate, and 24's and 36's sync and porch as the colour
  modes'. A shift of a pixel or two, or a tint, that only a station's
  image would show, the slant still fitted to the pulses. Set aside:
  leaving them out until a complete source appears.
- **Decided on 2026-12-11 by the owner: the FSK ID from those
  descriptions**, MMSSTV's format, which no standard fixes, its bits
  read in either order, as the descriptions disagree, the start marker
  telling which; checked on a station's image later. Set aside: no FSK
  ID until a specification is published.
- **Left out**: MMSSTV's narrow modes (MP-N and MC-N), whose sync and
  video tones no source gives whole.
- **Modes found by their pulses**: pulses up to 15% longer than another
  mode's are sought at its length, then placed at their own, which
  keeps the search's cost near the spike's; Wraase SC-2 30 and the
  black-and-white 12, 24 and 36, whose lines another mode's are, are
  named by their VIS alone. A chain's pulses must now also lie on its
  fitted line, 1.5 ms root mean square at most, the fit's own margin:
  real chains, 17,196 of them from 6 to 15 dB, stay within 0.83 ms,
  while the first measure started an MP175 over the hour of noise
  through the open squelch, its chance pulses 2.19 ms from their line,
  MP's 1.37 s line letting them wander 5.5 ms each. And a chain whose
  line holds pulses at its half or its third is the shorter line's,
  every second or third pulse taken: the first measure named Robot 24,
  whose line is three of the black-and-white 8's, five black-and-white
  8 images sent without their VIS at 6 to 12 dB.
- **The measure**, `tools/measure_plugins.py --plugin sstv` at its
  defaults, on the owner's laptop, an Intel Core i7-7500U, in about 35
  minutes, the seven families and their 44 modes, the same seeds as the
  first: 2.2% of one core back to back, both ways (the spike's three
  families, 1.24%); every image found at 10 dB, each family and way,
  every one by its VIS, and those sent without it by their pulses at
  10 dB and above, three in four at least at 6 and 8 dB; nothing
  started over an hour of noise, each way, and no image returned that
  was not sent, nor any twice, among 1,667; the 176 corrections whole,
  the largest slant 0.97 px (PD 120), the colours' cast 0.50% at most
  (Robot 12), the tuning found within 5.4 Hz and the clock to the
  0.001%. The colours' mean absolute error is the noise's, as in the
  spike, the highest Robot 12's, 7.7%, whose colour-difference scans
  last 30 ms. The four rules pass.

### Where SSTV stands (2026-12-11)

- Pull request 2, the spike, brought the decoding blocks alone, and pull
  request 3 the other modes and the FSK ID.
- Pull request 4, the plugin: `plugins/sstvplugin.py`, in `PLUGINS` and
  `--decode sstv`, the VFO's audio in NFM, AM, SAM, USB or LSB, its
  settings Mode and Save every image, a message per image and one per
  FSK ID heard after its image, the journal's lines. The core gains
  images (`core.Picture`, `core.Live`, `Output.live`, `pictures` and
  `amended`, `Plugin.images` and `save_images`): what the plugin shows,
  the image being received copied row by row and sent to the
  interfaces that follow it, four times a second at most, each the rows
  it lacks (`plugin_live`); the images that ended, the latest 50,
  encoded as PNG files (`pngfile.py`, the standard library alone) in
  the plugin's thread and listed in its results; one sent to the
  interface that asks (`plugin_image`), one saved by any interface
  (`save`) and each as it ends while Save every image is on, into the
  recordings folder from a worker thread, named after its start, the
  plugin and its mode (`recordings.save_image`), listed, downloaded and
  deleted as the recordings are; the plugins state's `image_problem`
  says why one was not saved, naming no file. Protocol 9, as an older
  interface's recordings list would refuse an image. The fake rtl_tcp's
  `sstv` device serves a test picture in FM at 145.800 MHz, and
  `tools/watch_plugin.py PORT sstv` prints the images kept and the one
  being received.
- Pull request 5, the tab ([SSTV's tab](#sstvs-tab)), for any plugin
  whose views name `images`: `web/imagesview.js` draws it, and
  `pane.js` keeps for each plugin the image being received, which
  `plugin_live`'s rows fill, and asks for the PNG files of the images
  that ended while its tab shows, newest first, two at a time, one
  unanswered asked again after 10 s, held as object URLs until they
  leave its results; Download gives an image under the name that Save
  writes, from this interface's copy; the gallery's and the info line's
  times are in UTC, as the files' names, the journal's in local time,
  as every plugin's journal. The tab's count is its images.
- `tests/sstv_modulator.py` and `tests/test_sstv_decoding.py` test the
  blocks; `tools/measure_plugins.py --plugin sstv` measures them;
  `tests/test_sstv.py` tests the plugin and the PNG files,
  `tests/test_plugins_core.py` the core's images,
  `tests/test_plugins_radio.py` their sending and saving through
  `tests/probe_plugins.py`'s `IMAGING`, `tests/test_recordings.py` the
  images' names and saving, `tests/test_radioproc.py` SSTV on the fake
  band from a radio in its own process, and
  `tests/test_watch_plugin.py` the tool, `tests/test_imagesview.py`
  the tab's functions in Node, `tests/test_plugins_view.py` the
  messages' decoding, and `tests/test_browser.py` the tab on the fake
  band, Save and Download included.

- Pull request 6, the band plan's `decoder: "sstv"` on the 26 image
  modes' centres that the four plans held, each checked again on
  2026-12-12 in the IARU's editions that band-plan.md names, and the
  suggestion: `suggestions.js` offers SSTV while the VFO is within 50 Hz
  of one, as any plugin of the VFO's audio, and, through
  `followedEntries`, while Follow holds the VFO on a satellite's downlink
  whose use names a plugin of the VFO's audio, SSTV's on the ISS's
  437.550 MHz, wherever the Doppler and the offset put the VFO. Left
  out: 433.400 MHz, "SSTV (FM/AFSK)" in the VHF Handbook, a channel of
  the 70 cm set (U272), which carries no `decoder`.
  `tests/test_suggestions.py` checks the entries and both suggestions in
  Node, and `tests/test_browser.py` a press on 144.500 MHz.
- Pull request 7, Send an image, greyed: `sstv.encode`, the writer, an
  image into SSTV's audio at any rate, the calibration header and the
  VIS, MMSSTV's of 16 bits included, Scottie's first pulse, the lines
  laid out from the decoder's table of each mode, the porches at 1500
  Hz and Robot's separators and porches as the Dayton paper gives them,
  continuous in phase, each sample's phase the frequency's integral up
  to its time, and the FSK ID after the image, its bits the least
  significant first, as MMSSTV's code sends them and MMSSTV, QSSTV and
  slowrx read them (the plugins' audit, SSTV-04: fskid.txt lists them
  the other way; the decoder reads both orders).
  `plugins/sstvsend.py`, the function: the image fitted to the mode
  (`fit`, covered and cut about its centre), the call sign over it,
  white on a black box in its top left corner, in a font of its own,
  five pixels by seven, drawn for Radiolack and copied from no font nor
  program (`caption`), and `send`, which refuses while the
  function is off, without a call sign or outside the licence's bands
  (`licensed`, as `transmit.check` reads them), then hands the
  audio to `transmit.request`, which refuses it, named "SSTV's Send an
  image" in the log; nothing calls it. Its settings, the function off
  and Robot 36, ship without anything personal; the plugin declares it,
  and the interface shows it greyed with Mode and Image ("None
  chosen"). `tests/test_sstv_send.py` reads the writer's audio back with
  `SstvDecoder` for every mode, its first lines by its VIS, whole images
  of each family with their FSK ID, their errors within a tenth of the
  tests' modulator's plus a level, and checks the refusals;
  `tests/test_browser.py` the greyed function in SSTV's settings.

### Where SSTV's audit stands (2026-12-17)

The plugins' audit of 2026-12-17 found five points in SSTV, fixed at
the owner's request the same day:

- **An image survives the settings** (`core.PluginRun`): Save every
  image, which the host alone reads, no longer makes the decoder again,
  and the image being received stays whole. A decoder made again for
  another Mode, or dropped as the VFO leaves NFM, AM, SAM, USB and LSB,
  gives its image through its `finish`, cut short and marked
  incomplete in the gallery, as the decisions keep it; meanwhile
  nothing shows as being received.
- **One key per image** (`sstvplugin.py`): the fit moved the image's
  start at every pulse, and with it its key, which sent the whole image
  again to every interface and drew the gallery anew, up to eight times
  an image's size under 15 dB; the key and the start are now fixed at
  the image's first sight.
- **The squelch's cut said**: the decoder counts the silent audio
  within the image's lines (`Image.muted_s`), which reads as white; the
  info line says "squelch cut the audio for 0.6 s" in NFM, "audio
  silent" in the other modes, for the image being received and those
  that ended.
- **The FSK ID sent B0 first**, as MMSSTV's code sends it and MMSSTV,
  QSSTV and slowrx read it, rather than as fskid.txt lists it; behind
  the gate, the decoder reading both orders.
- **An image sent a slice at a time** (`voice.Voice.image`): a quarter
  of a second at once, half a second ahead of push to talk's clock,
  rather than whole, which took 650 MB at 96 kS/s for Robot 36; behind
  the gate.

### Where SSTV's lost audio stands (2026-12-24)

Audio lost during an image, 33 ms of it even, cut the image in two: the
lines after the loss came too soon, eight went by without their pulse,
and the rest became a second image, found by its pulses and begun at the
wrong row. Now the image goes on:

- **Silence in its place**: the decoder hears as silence what
  `Block.lost_s` says is missing ([Lost samples](#lost-samples-2026-12-24)),
  14 s at most (`KEEP_S`), beyond which nothing heard before counts. The
  lines after it keep their place, and the images their time.
- **The pulses after it sought wider**: the clock tells some losses some
  tens of milliseconds off, as a SoapySDR device's overflow, and 10 ms
  were enough to cut the image all the same. After any loss, told as one
  sample even, each pulse is sought within 50 ms, or a third of a line,
  until two lie as far from the fit, within 1.5 ms: the pulses before the
  loss then move by as much. One alone, as noise gives at times, moves
  nothing.
- **What it gives**, on the test modulator's images at 30, 10 and 6 dB
  of S/N in 3 kHz, 33 ms to 1 s lost, told up to 45 ms off: the image
  whole, the rows of the loss alone white, the others as straight as
  without it.
- **Eight lines lost end the image** (1.2 s in Robot 36, 3.6 s in Martin
  1), as a transmitter that stops does: what came before is kept,
  incomplete, and the rest comes as an image found by its pulses.
- **The loss said** apart from the squelch's cut: `Image.lost_s`, "0.5 s
  of audio lost" in the info line.

### SSTV's tests

- `tests/sstv_modulator.py`, importing NumPy alone, as the measure loads
  it from its file: images of its own drawing, fictitious call signs
  under the Q prefix, into SSTV's audio for every mode, written from the
  modes' timing apart from the decoder and from the encoder; at a clock
  error, a tuning error and a S/N, as SSB's audio or through FM.
- A device of the fake rtl_tcp program that serves an SSTV image in FM
  at 145.800 MHz, through `FakeRtlTcp`'s `sky`, which the plugin decodes
  from the VFO's audio in NFM; `tests/test_sstv.py` end to end, and
  `tests/test_radioproc.py` for a radio in its own process.
- The images' saving, its name and its checks of free space, as the
  journals' are; the gallery's views in Node and in the three browsers.

### SSTV's pull requests

1. This design, with its decisions in [`scoping.md`](scoping.md) and the
   inventory's line in [`outputs-and-transmit.md`](outputs-and-transmit.md).
2. The spike: the decoding blocks of the three main families, the VIS
   and the sync, the tests' modulator, the measure and its decisions.
3. The other modes and the FSK ID.
4. The plugin: the core's images, the protocol, Save and Save every
   image, Download, `--decode sstv`, the fake rtl_tcp's device and
   `tools/watch_plugin.py`.
5. Its tab: layout A, the tuning indicator, the gallery, the iPhone.
6. The band plan's `decoder` and the suggestion, the satellites' SSTV
   downlinks included.
7. Sending an image, greyed: the encoder and its read-back.

### SSTV's done when

SSTV's step is done when the owner sees, saves and downloads, on the
desktop and on the iPhone, an image received on 14.230 MHz in USB,
started from the suggestion, and an image of an ISS event received
with Follow on the 2 m dipole; and sees Send an image greyed.

## ISM sensors, the fifth plugin

Designed with the owner on 2026-12-14, one question at a time, after the
VFO's voice: the sensors and remote controls of the ISM and short-range
device bands, received only. It brings what no plugin needed yet: a
chain of pulses shared by many protocols, on-off keying and FSK, a
decoder that the user describes without code, names that the user gives
to the entities, and the JSON lines that the sensors' programs read.

### ISM's decisions (2026-12-14)

Taken with the owner, in this order:

- **Mixed sources**: a protocol is written for Radiolack from a public
  document where one exists (the PT2262 and EV1527 encoders'
  datasheets, OMS's specification of Wireless M-Bus, a description
  that a manufacturer or an author published), each named in its
  module's docstring; otherwise ported from rtl_433 file by file, into
  Python and the shared chain, as the decision of 2026-12-03 allows,
  each file's licence header read before (GPL-2.0-or-later), as `r82xx`
  and `rtldevices` were: each ported module names rtl_433's version and
  commit in its docstring and keeps its copyright notice there, which
  `packaging/copyright` repeats; rtl_433 is ported, never run. Its tests
  check it against the test modulator written apart, never against data
  taken from rtl_433, its samples, tables or expected outputs. Set aside: public documents alone, which leave most
  weather stations and tyre sensors out, their only detailed
  description being rtl_433's code; rtl_433 alone, a single source
  whose test modulator would check the port against itself.
- **The bands, from documents read**: a known frequency with
  `decoder: "ism"` at 433.92 MHz in Europe's and France's plans, the
  centre of the ISM band of footnote 5.138 of the ITU's Radio
  Regulations, and at 868.3 MHz, the centre of ERC Recommendation
  70-03's 868.0 to 868.6 MHz; at 915 MHz in the Americas', the centre
  of footnote 5.150's band, and at 315 MHz, after reading 47 CFR
  15.231, added to the Americas' sources (none, as it names no 315 MHz:
  [Where ISM stands](#where-ism-stands-2026-12-14)). Asia-Pacific's plan gets
  none: the frequency is typed. Set aside: 315 MHz typed, no document
  read giving it; 433.92 MHz alone at first.
- **Five families in this milestone**, the owner's choice over the
  weather stations and remote controls first: weather stations,
  temperature and humidity probes, tyre pressure sensors (TPMS), meters
  (Wireless M-Bus) and remote controls and doorbells with fixed codes.
  Set aside: weather and remotes first, TPMS and meters in a step of
  their own; weather alone.
- **One chain for every protocol**: a block finds the bursts in the
  channel and turns each into pulses and gaps, by its envelope for
  on-off keying (OOK) and by an FM discriminator for FSK, both tried on
  each burst; shared slicers read bits from them, by pulse width (PWM),
  pulse position (PPM), Manchester or NRZ; each protocol gives only its
  timings, its fields and its check. Set aside: a demodulator per
  protocol, each reading the whole channel, the cost multiplied by the
  protocols.
- **Every protocol tried, a list to untick**: each burst goes to every
  protocol ticked; a frame is kept only when its check passes, and a
  protocol without a check, such as PT2262's and EV1527's codes, only
  when the same frame repeats identically within the burst. The
  settings list the protocols by family, each with a box. Set aside:
  the user's choice alone, which finds no sensor nobody named; no list,
  with nothing to do against a protocol that invents sensors.
- **Its channel, or the receiver reserved**: by default a channel of the
  span, as APRS's, waiting while its frequency lies outside the span;
  Start… in Decode also offers to reserve the receiver, centred on the
  frequency, for a receiver given to the sensors or the service with
  `--decode ism`. One channel per radio. Set aside: the channel alone,
  as APRS; the reservation alone, which forbids listening within the
  70 cm band while decoding on the same receiver.
- **A decoder described without code**, the owner's answer to a tab of
  one's own with maps and scripts: the user describes an unknown
  protocol, its modulation, timings, fields and check, latitude and
  longitude among the fields when it carries a position, and its frames
  join the table and the journal, and the map when they have a
  position. LoRa, its own plugin, and scripting and AI agents, each
  designed apart, go on the roadmap
  ([After ADS-B](#after-ads-b), [`scoping.md`](scoping.md), Later
  milestones). Set aside: scripts in this milestone, Python code of the
  user's run by Radiolack on the receiver's computer, which Python
  cannot confine, reachable from paired devices, against the decision
  that the plugins live in the repository alone; all of it later.
- **The grouped table**: Sensors | Journal, the map above only when an
  entity has a position, the table grouped by family. Set aside: a tab
  per family, six views to go through, narrow on an iPhone; a map where
  the user places sensors by hand.
- **JSON lines, and a local output**: the saved journal is one JSON
  object per frame and per line, the time inside the object, rtl_433's
  field names where they exist, so that the sensors' programs read the
  file as it is, an exception to the journals' common head; the same
  lines on a local output, JSON, off by default. Set aside: the common
  head before the object, which no program reads without cutting it;
  Radiolack publishing to an MQTT broker itself, a client where its
  outputs only listen, to design apart.
- **Names that follow the sensor**: the user may name a sensor; for a
  model with a channel switch, the name belongs to the model and the
  channel, and moves by itself to the new identifier that a probe draws
  at its battery's change; otherwise to the model and the identifier.
  Set aside: names tied to the identifier, given again after each
  battery change; no names.
- **Tyres and meters unticked by default**: their families stay unticked
  in the list, beside a factual line, until the user ticks them; an
  encrypted meter shows its header alone, its content marked encrypted,
  without any setting of a key, even for one's own meter. Set aside:
  everything ticked, the neighbours' cars and meters shown from the
  start; their identifiers masked on screen, which the journal and the
  output would have to give whole anyway.
- **A spike first, with the stricter rules**, the owner's choice over
  the rules first proposed and over no spike ([ISM's
  spike](#isms-spike)).
- **Pull requests, the weather first** ([ISM's pull
  requests](#isms-pull-requests)).

### What ISM is

- **A plugin, `ism`**, of a channel of the span: 250 kHz wide at
  250 kS/s for the sensors, whose cheap crystals stray up to 100 kHz,
  or 1 MHz at 1 MS/s for Wireless M-Bus, a setting, Width, Automatic
  by default, 1 MHz while a meter's box is ticked (pull request 7a); at the
  setting Frequency, which the band plan fills until the user types
  one, as APRS's ([Its input](#its-input)); filtered from the
  receiver's samples by the core (`ChannelInput`).
- **Reserved**, from Start… or `--decode ism`: the receiver centred
  200 kHz above the frequency, its DC line off the sensors' frequency
  (the audit's ISM-04, 2026-12-17), at its lowest rate of 1 MS/s or
  above that keeps the channel off the span's edges, as the core's
  reservation sets it ([Reserved receivers](#reserved-receivers)); the
  channel then filtered from it as before.
- **Its tab's head** says where it decodes, "the 433.920 MHz channel,
  250 kHz", as APRS's does, and Decode's line and Start… the same, with
  "waits: 433.920 MHz lies outside the span".
- **The family is open correspondence**: the suggestion offers it
  ([The suggestion](#the-suggestion)); its private defaults are the
  tyres' and meters' ([ISM's privacy](#isms-privacy)).

### The chain

The building blocks of [Building blocks](#building-blocks), in
`plugins/pulses.py`, apart from the plugin and tested alone:

- **Signals**: the channel's spectrogram, in tiles of a quarter of a
  millisecond and bins of about 4 kHz, each bin against its own noise,
  followed slowly; the active cells, some decibels above it, beside
  another and not far under the strongest nearby, joined into tracks
  over time, each following the band where it is busiest, and ending
  after a gap longer than any protocol's, or after 1.2 s on a channel
  that never falls quiet; a signal cut at a block's edge joined to the
  next block. Two sensors that send at once at different frequencies
  give signals of their own (ISM's spike's result: a burst's single
  spectrum, the first design, merged a busy channel into one burst).
- **Pulses and gaps**: OOK's from the envelope of the 36 kHz around a
  signal's strongest bin, each bin's power over its own noise summed
  over the signal's tiles (its busiest bins until the audit of
  2026-12-17, ISM-01: above about 25 dB, the keying's splash made every
  bin of the channel as busy as the carrier, and the band left it),
  brought to 0 Hz by a decimating filter, against a threshold
  set between its level and the floor; FSK's from the phase's
  difference between samples over the band of a signal's solid pieces,
  where a carrier stays without a break, its two tones found in the
  histogram and the threshold between them, which follows a carrier off
  the channel's centre; the pieces of two signals that start together
  read as one, as an FSK signal's two tones may make two. FSK sent in
  NRZ (pull request 3c) holds a tone through a run of the same bits, so
  that its two tones make two signals, each broken, without a solid
  piece of the frame's length: each signal's bursts, the stretches of
  its span without a gap of 5 ms, are read too, those of signals that
  start together as one, and a burst alone where its carrier stayed, as
  a track that a noise blip began, or that the transmission before
  joined in the same bins, would otherwise start too early.
- **Slicers**, each given a protocol's timings and tolerance: PWM (a
  short or long pulse), PPM (a short or long gap), Manchester and
  differential Manchester, NRZ at a bit rate, the clock taken from the
  signal's own transitions; rows of bits split at a long gap, as a frame
  repeated within a transmission gives rows that should agree.
- **Checks**: sums, XOR, CRC-8 and CRC-16 with their polynomial and
  initial value, and the 3-of-6 coding and CRC of Wireless M-Bus,
  shared with the described decoder.
- **Protocols**, `plugins/ism_*.py` by family, each a declaration: its
  name, its family, its modulation and slicer with their timings, its
  frame's length, its check and the function that reads the fields.
  Each names its source in its docstring.

### The families

The protocols of each family, a dozen at most for the weather and some
fewer for the others, chosen in their pull request among the most sold
in Europe and in the Americas, each with its source:

- **Weather stations and probes**: temperature, humidity, wind's speed,
  gust and direction, rain, pressure, UV and light where the station
  sends them, the battery's state; Oregon Scientific, LaCrosse, Fine
  Offset, Bresser, Nexus and Acurite's among the first.
- **Remote controls and doorbells**: the fixed codes of PT2262 and
  EV1527 and their copies, from their datasheets; each press an entity's
  update, its code, its button and its presses. Rolling codes (KeeLoq
  and the like) are shown as such, their encrypted part never read.
- **Tyres** (TPMS): pressure, temperature, the sensor's state; FSK and
  Manchester mostly, at 433.92 MHz in Europe and 315 MHz in the
  Americas.
- **Meters**, Wireless M-Bus at 868.3 and 868.95 MHz, modes S1, T1 and
  C1, from OMS's specification, which names EN 13757-4: the link layer's
  header, the manufacturer, the meter's identifier, version and type,
  and, when the application layer is in the clear, its values; an
  encrypted one's content marked encrypted, never decrypted.
- **Described**, the user's ([The described decoder](#the-described-decoder)).

### The described decoder

- **The user describes a protocol** in the plugin's settings: its name,
  its modulation (OOK or FSK), its slicer and timings, its frame's
  length in bits, its check (none, which then needs a repeat within the
  burst, or one of the chain's), and its fields: each a name, its bits,
  integer or signed, a scale and an offset, a unit among the units'
  quantities, and whether it is the sensor's identifier, its channel,
  or a latitude or a longitude.
- **Its frames** join the others: an entity per identifier, in the
  Described family, its fields in the table and the details, a line in
  the journal and the JSON, and a point on the map when it has a
  latitude and a longitude.
- **No code**: a description is data, checked as a SoapySDR device's
  settings are, saved with the radio's plugin settings; 20 at most, each
  field's bits within the frame. Any interface describes one, as any
  changes a plugin's settings.
- Set aside: a script per protocol, the scripting of the roadmap.

#### Where the described decoder stands (2026-12-15)

The owner chose, on 2026-12-15, a card with a form: under a "Described
protocols" heading in ISM's settings, a box per protocol described,
ticked to read it, its Edit, and "Describe a protocol…", which open a
card of guided fields, a row per field of the frame, added and removed.
Pull request 9 comes in two:

- **9a, the engine** (`plugins/ism_described.py`). The plugin core
  gains a setting of type `text`, checked by its plugin
  ([protocol.md](protocol.md), the hello's `settings`): ISM's
  `described`, a JSON list, `[]` by default, saved with the radio's
  plugin settings as the others, a saved text that is no longer right
  left at its default. Each description: `name` (32 characters at most,
  the sensors' model), `on`, its box, `modulation` (`ook` or `fsk`),
  `slicer` with its timings in microseconds, from 20 to 100,000
  (`pwm`: `short_us`, `long_us` and `gap_us`, which ends a row and is
  longer than both; `ppm`: `pulse_us`, `short_us`, `long_us` and
  `gap_us`; `manchester` and `nrz`: `bit_us`), `invert`, `preamble`, 64
  bits at most after which the frame starts, `bits`, from 8 to 1,024,
  `check` (`none`, a frame then kept only when it comes twice in its
  transmission; `sum8`, `xor8`, `crc8` and `crc16` with `poly` and
  `init`, on the frame's last byte or two, over the bytes before them,
  the frame then whole bytes, a byte at least before its check, as a
  check over none lets one frame alone pass: the audit's ISM-17,
  2026-12-17), and `fields`, 1 to 32, each a `name`
  (lower case, 24 characters at most), its `first` bit and `bits`, 64
  at most, within the frame, `signed`, `scale`, not 0, `offset`, `unit`,
  the end of its key that the interface reads (`c`, `pct`, `hpa`,
  `kpa`, `bar`, `psi`, `mm`, `km_h`, `deg`, `m`, `s`, `w`, `kwh`, `m3`,
  `db`, or none) and `role`: `value`, `id`, `channel`, `latitude` or
  `longitude`, one field at most for each but `value`, a latitude and a
  longitude together. A value's key may not be one of the plugin's own
  (`model`, `frequency_hz`, …), nor one that the core or the interface
  reads otherwise (`geometry`, which stopped the plugin, `shape`,
  `colour`, `outlined`, `broadcast_name` and `name`, which the table
  hid or took for the user's name: the audit's ISM-06); `battery_ok`, 1 or 0, gives the battery
  in words as the shipped sensors' do. An NRZ row ends at a run of 32
  bits, where the chain's protocols end it at 8, as a field of zeros or
  ones runs longer. Its frames: the Described family, its own section
  of the table, an entity per model, identifier and channel (the model
  alone without them), its values in the message, the units converted
  between braces, its latitude and longitude among its fields, and a
  line in the JSON journal and output, without `id` where it has none.
  A description is data alone, JSON read against this schema, never
  run, no expression or pattern of the user's; any client, a remote one
  included, sends it through the same checks, and a refusal, the whole
  text refused, tells that client why and changes nothing; the text
  never reaches the log, nor a problem report, which the log feeds.
- **9b, the card** (`web/described.js`, `web/describedform.js`): the
  hello's setting of type `text`, which the interface decodes, and ISM's
  "Described protocols" part, a box per description, its line
  (modulation, coding, bits and check) and its Edit, then "Describe a
  protocol…", greyed past 20. Edit and "Describe a protocol…" open a
  card, the window's width at most, at its top, a sheet on one view, a
  press elsewhere leaving it open: Name, Modulation, Coding and the
  timings that it takes, the others' kept while it changes, Bits
  inverted, Preamble, Frame (bits), Check, with Polynomial and Initial
  value for a CRC, then a row per field (Name, First bit, Bits, Signed,
  Scale, Offset, Unit, Role), "Add a field" and each row's ×. Save
  checks what a form tells at once, the engine's checks for the rest,
  whose refusal the card says while it keeps what was typed; it closes
  once the plugin keeps the new text, the focus on the protocol's Edit.
  Remove asks a second press. A box, Save and Remove send the whole
  text, the setting's value; any interface does, a remote one included.
- **9c, the map** of ISM's sensors that give a position: the owner chose
  on 2026-12-15 that it shows beside the table once a sensor has given
  one, and not before, and that a press on a row then selects the
  sensor on the map and opens its card. The core's `map_once_placed`
  says it in the hello: ISM's views are the map, the table and the
  journal, its map shown while one of its entities has a latitude and a
  longitude (`plugins.js`' `showsMap`), each such sensor a dot (`shape`
  `point`). Its map has the maps' settings, its own background among
  them. A press on a row selects its sensor on the map, centred, and
  opens its card, with its name; on one view the card rises as a sheet
  over the table, Map showing the sensor selected. Closing the card
  leaves the sensor selected. The fake rtl_tcp program's `ism-tracker`
  device serves a fictitious tracker at sea, ism_modulator.py's
  `TRACKER`, every 2 s, for the browser tests.
- **10, the reservation and the suggestion**: the core lets a plugin of
  a channel reserve its receiver too, then takes its channel from the
  receiver as before. ISM's reservation centres the receiver on its
  Frequency at the first of `RESERVED_RATES_HZ` that the receiver takes,
  where the channel takes at most `RESERVED_SHARE`, 65 %, of the span,
  its edges off the receiver's own decimating filter and aliasing:
  1.024 MS/s for 250 kHz, 1.4 MS/s for 1 MHz; its analogue bandwidth the
  channel's; without a Frequency it is refused, saying why. Start… gives
  each receiver two lines, its channel, "Decodes the channel at
  433.920 MHz, waiting while it lies outside the span.", then "Receiver
  1, reserved", "Reserved and set to 433.920 MHz.", refused while
  another plugin holds the receiver and on the simulated band, which
  does not tune; `--decode ism` reserves. Reserved, its own settings and
  the band plan's Frequency, which it follows until one is typed, move
  the receiver in place; a plan that gives none leaves it where it is,
  the plugin waiting. The receiver centred on the channel put the
  RTL-SDR's DC line at its centre: the chain measures each bin against
  its own noise, so a steady line raised its floor without making a
  signal, but the audit of 2026-12-17 (ISM-04) found that a line as
  strong as the noise lost the weak sensors within a few kHz of it, on
  synthetic samples. The receiver is therefore centred
  `RESERVED_OFFSET_HZ`, 200 kHz, above the Frequency, as AIS's is, at
  the first of `RESERVED_RATES_HZ` where the channel's far edge lies
  within `RESERVED_SHARE` of half the span: 1.024 MS/s for 250 kHz,
  its DC line and the channel's IQ image in its filter's stop band, and
  2 MS/s for 1 MHz, its DC line still within the channel but 200 kHz
  from its centre; its analogue bandwidth reaching that far edge on
  either side, 620 kHz and 1.28 MHz. Since the pagers' audit
  (2026-12-24), the rates go on to 2.5, 3 and 6 MS/s, an Airspy's, which
  it refused. The shared
  suggestion asked 12.5 kHz within the span's edges of every channel,
  APRS's widest: the plugins state now gives each plugin's `channel`,
  its width and rate, and the suggestion asks half the width, ISM's
  110 kHz or 440 kHz, and the rate, so that a press never starts ISM
  waiting; a press still starts it at once on its channel.

### ISM's results

- **A sensor per entity**, keyed by its model, identifier and channel
  where it has one (`Nexus-TH 0x5A ch 2`), with its latest fields, its
  level, its frames and the time of its last frame; gone after an hour
  without a frame, a probe sending every minute or so and a tyre only
  while it rolls. Its fields carry their units through their keys
  ([Where the units stand](#where-the-units-stand-2026-12-06)), which
  gain the tyres' kPa, bar and psi.
- **A name**, which the user gives in the sensor's details: kept with
  this computer's settings, as the devices' names are (`devicenames`),
  never in a problem report, and sent to every client; tied to the
  model and channel for a model with a channel, so that it follows the
  probe's new identifier after its battery's change, the older entity
  leaving after its hour, and to the model and identifier otherwise.
- **A message per frame**, the journal's line: its time, the model, the
  identifier and what it says, one line ("22.4 °C, 61 %, battery
  good"), and the repeats of a burst as one frame. 1,000 kept.
- **Its views**: Sensors | Journal; the table grouped by family,
  Weather, Tyres, Meters, Remotes, Described, a family without a sensor
  hidden, a row per sensor with its family's columns, a press opening
  all its fields and its name; the map above them, as APRS's, only once
  an entity has a position. On one view, Sensors | Journal, and Map
  first when it shows.

### Saved journal and output

- **The saved journal** ([Saved journals](#saved-journals)): one JSON
  object per frame on each line, its `time` first, in UTC ISO 8601 to
  the millisecond, then `model`, `id`, `channel` and the fields under
  rtl_433's names where they exist (`temperature_C`, `humidity`,
  `wind_avg_km_h`, `pressure_kPa`, `battery_ok`), Radiolack's names for
  the others, never the user's names of the sensors. An exception to
  the common head, which the core takes as a format's own: the line is
  the object alone. `2026-12-14_14-30-00Z_ism.jsonl`.
- **A local output, JSON** ([Local outputs](#local-outputs)): the same
  lines over TCP on 127.0.0.1, port 8434 by default, rtl_433's HTTP
  server keeping its 8433; off by default; what clients send discarded.
  A bridge that the user runs may publish them to MQTT for a home
  automation; Radiolack connects to no broker.

### ISM's privacy

- **Tyres and Meters unticked** in the protocol list by default, beside
  a factual line: "They identify vehicles and homes: personal data in
  many countries." Ticking them is the user's, saved with the radio.
- **Nothing encrypted is decrypted**: an encrypted meter's or rolling
  code's content is marked encrypted, and no setting takes a key, even
  for the user's own meter.
- As every plugin's: the results stay in memory unless the user saves
  them, never go to the network, and never appear in the log or a
  problem report, nor do the sensors' names.

### Not in it

- Transmitting in any form, even greyed: no ISM transmission is built or
  shown, as AGENTS.md's safety rules require, and the plugin declares
  no transmit function.
- LoRa, whose chirps the chain does not read: a plugin of its own
  ([LoRa, the tenth plugin](#lora-the-tenth-plugin)).
- Wireless M-Bus's N mode at 169 MHz, and its other modes than S1, T1
  and C1.
- Two channels at once on one radio, as 433.92 and 868.3 MHz lie apart.
- Scripts and MQTT, each designed apart.
- A modulator for the simulated band: only the tests make sensors.

### ISM's tests

- **A modulator written for the tests** (`tests/ism_modulator.py`),
  importing NumPy alone, apart from the plugin's code: each protocol's
  frame written from its source with fictitious identifiers and values,
  its checks computed bit after bit apart from the decoder's tables,
  never from rtl_433's samples, tables or expected outputs,
  then OOK or FSK at the protocol's timings, a carrier offset up to
  100 kHz, noise at a C/N in the channel's width, and several sensors
  at once at different offsets.
- **The blocks alone**: signals, pulses, slicers and checks on the
  modulator's frames; each protocol's fields; the described decoder's
  checks and fields.
- **End to end**: a device of the fake rtl_tcp program, `ism`, serving
  fictitious probes, a remote's presses, a tyre and a meter at
  433.92 MHz and 868.3 MHz while its band holds them; `--decode ism`,
  its channel and its reservation, a radio's own process too; the names
  that follow a new identifier; the unticked families; the JSON journal
  and output read back by `json`.
- **The views** in Node and in the three browsers.

### ISM's spike

The first pull request after this design: the chain, one protocol per
coding (OOK by PWM, OOK by PPM, OOK by Manchester, a tyre's FSK by
Manchester, Wireless M-Bus's T1), the test modulator and
`tools/measure_plugins.py --plugin ism`, on the owner's laptop, on a
busy scene of 20 bursts a second. Its rules, set with the owner on
2026-12-14 before the measure, the stricter of those proposed:

| Question | Passes when | If it fails |
| --- | --- | --- |
| Does Python hold it? | Back to back, under 10% of one core on the 250 kHz channel and under 20% on the 1 MHz one, the channel's filter from 2.4 MS/s included. | The chain is vectorised further, twice at most; then the owner chooses between a compiled part, as DRM's, and fewer protocols. |
| Does it find the frames? | At least 95% of each coding's frames at 10 dB of C/N in the channel's width, within 100 kHz of its centre; and two sensors sending at once at different frequencies of the channel both decoded. | The chain is reworked within the spike, twice at most; then the owner decides. |
| Does it decode anything that was not sent? | No frame passes that the modulator did not send, over the whole measure and an hour of noise alone, the remotes without a check included. | The checks are tightened, the repeat rule first, until none passes. |

### ISM's spike's result (2026-12-14)

Measured on the owner's laptop, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin ism` at its defaults, in fifteen
minutes, while the owner's own Radiolack took about 2.4 of its four
logical processors (a load of 5 to 7): three runs, each sending 20
frames of each coding at each C/N from 6 to 20 dB, 20 pairs at 10 dB on
each channel and 10 s of a busy scene of 20 transmissions a second,
then an hour of noise alone on each channel. The chain is
`src/radiolack/plugins/pulses.py`; the protocols, one per coding,
EV1527, Nexus, Oregon Scientific v3's THGR810, Renault's tyres and
Wireless M-Bus T1.

- **Processor time**: 15.6% of one core on the sensors' channel and
  28.8% on Wireless M-Bus's, back to back, the core's channel filter from
  2.4 MS/s included, 6.1% and 7.8% of it: over the rule's 10% and 20%.
  The same load put APRS's published 6.19% at 7.8%, about 1.26 times
  as much: on an idle computer, about 12.4% and 22.8%, still over.
- **Frames found**: 100% of every coding at 10 dB; 98 to 100% at 8 dB
  but Wireless M-Bus's 80%; two sensors at once both decoded in 117 of
  120 pairs, 97.5%. On the busy scene, where nearly every transmission
  meets another within 20 kHz, 8 to 10% of the frames, without a rule.
- **Nothing that was not sent**: none of the 2,046 frames returned, none
  twice, and nothing over an hour of noise alone on each channel.
- **The two reworks** that the rule allows: the first design's bursts,
  the channel's power over time with one spectrum each, merged a busy
  channel into one burst; a spectrogram followed in time replaced them
  ([The chain](#the-chain)). The second read FSK over the solid pieces
  where a carrier stays, OOK over a signal's busiest 36 kHz, and
  decimated in pieces that stay in the processor's cache. On the way,
  the measure found three faults, fixed: a noise floor taken from the
  first few tiles, which found false signals at the start; two FSK
  sensors that started together read as one signal; a probe's 0.9 s of
  rows, split by the longest signal, returned twice.
- **Where the time goes**: the core's channel filter, 39% of it on the
  sensors' channel and 27% on Wireless M-Bus's, then
  the spectrogram and its tracks, then the candidates' decimation; the
  protocols' slicers and checks take little, so that fewer protocols
  would save little.

Decided on 2026-12-14 by the owner, given the figures against the
rules: the chain stays Python, its cost accepted as measured, about 13%
of one core on the 250 kHz channel and 25% on the 1 MHz one on an idle
computer. Set aside: a compiled part, as DRM's, with a library and a
package dependency that ISM would need; fewer protocols, which saves
little; a second measure on an idle computer.

### Where ISM stands (2026-12-14)

- Pull request 2, the spike, brought the chain and one protocol per
  coding ([ISM's spike's result](#isms-spikes-result-2026-12-14)).
- Pull request 3 is split in two. 3a, the plugin: `plugins/ism.py`, in
  `PLUGINS` and `--decode ism`, a channel of the span, its settings
  Frequency, planned, and Width, 250 kHz or 1 MHz, the core's channel
  at 250 or 1,000 kS/s; the spike's two weather protocols, Nexus and
  Oregon Scientific v3's THGR810, through `pulses.Chain`; an entity per
  sensor, keyed by its model, identifier and channel ("Nexus-TH 147 ch
  3"), with its temperature (`temperature_c`), humidity
  (`humidity_pct`), battery ("OK" or "Low"), frequency to the kHz,
  level over the noise (`level_db`) and frames, gone after an hour
  without a frame; a message per frame, which says its values in one
  line. The table and journal are the shared ones until its tab, pull
  request 4. The fake rtl_tcp's `ism` device serves three fictitious
  probes at 433.92 MHz, one frame a second in turn
  (`ism_modulator.Probes`), and `tools/watch_plugin.py PORT ism` prints
  the sensors. The chain's track now takes the middle of its busiest
  bins, rather than the lowest of them, for a sensor's frequency (since
  the audit's ISM-01, its strongest bin).
- 3b ports six weather protocols sent by on-off keying from rtl_433's
  files at commit 9abb1f4, each with its notice, which
  `packaging/copyright` repeats: Rubicson's, inFactory's, LaCrosse's
  TX141TH-Bv2 (alone of its file), Fine Offset's WH2 and the frames that
  share it (WH2A, WH5, Telldus's, TFA 30.3225.10), Ambient Weather's
  F007TH and Acurite's 592TXR tower (alone of its file), with
  bit_util.c's CRC-4, LFSR digests and parity (`ism_rtl433_bits`). A
  sensor's channel may be a letter (Acurite's A, B and C), and a
  temperature that a sensor sends in Fahrenheit (inFactory's, Ambient
  Weather's) reaches the results in Celsius; inFactory's button is the
  others' `test`. The test modulator writes their frames from each
  file's description, apart from the ports, outside the measure's
  codings, so that the spike's measure stays comparable; they decode
  among all the plugin's protocols, and 600 s of noise alone and 60 s
  of a busy channel of every coding gave no false frame. Prologue is
  left out: its file carries no licence notice, so it falls under
  rtl_433's COPYING, GPLv2 alone, which GPL-3.0-or-later cannot take;
  inFactory took its place. The rule holds for every port to come: a
  file of rtl_433 is ported only when its own notice says "or later",
  its notice and the commit kept in the port's docstring and repeated
  in `packaging/copyright`; a file without it is written again apart,
  from a public description, never ported. Fine Offset's WH1080
  and the 868 MHz sensors sent by FSK, LaCrosse's TX29 and TX35 and
  Bresser's 5-in-1 and 6-in-1, are left to 3c.
- 3c ports four more of rtl_433's files at commit 9abb1f4, each with
  its notice, which `packaging/copyright` repeats: Fine Offset's WH1080
  (`fineoffset_wh1080.c`, its weather message alone, by on-off keying
  and by FSK, the time and the WH3080's UV and light messages left out),
  LaCrosse's TX29-IT and TX35DTH-IT (`lacrosse_tx35.c`) and Bresser's
  5-in-1 and 6-in-1 (`bresser_5in1.c`, `bresser_6in1.c`), with
  bit_util.c's 16-bit LFSR digest. The 868 MHz ones send by FSK in NRZ;
  their files say neither which tone stands for a 1, so that both are
  tried, nor their deviation, which the test modulator draws from 20 to
  50 kHz. A weather station's wind reaches the results in km/h, as
  APRS's, which the interface shows in the speed's unit chosen, its
  direction in degrees, its rain total in mm (`rain_total_mm`), a
  counter that the station keeps, and its UV index; one
  change from rtl_433: where the 6-in-1's flag says that its bytes hold
  the rain, they give no temperature, humidity or moisture, which
  rtl_433 reads from them whenever they look like BCD. The chain reads
  NRZ's tones, two broken signals, by their bursts ([The
  chain](#the-chain)), and `Nrz` keeps the last run of a row, which the
  envelope's edge lengthens. Measured on the test modulator's frames
  alone among all the plugin's protocols, 60 of each at each C/N:
  WH1080 by on-off keying 100% from 6 dB; by FSK, every coding 96.7% at
  least at 10 dB, the rule of [ISM's spike](#isms-spike), and 93.3% at
  least from 8 to 20 dB, Bresser's the lowest, where the transmission
  before or a tone that the finder misses joins a frame's track; none
  that was not sent, nor over an hour of noise alone and a minute of a
  busy channel of every coding. The spike's measure
  (`measure_plugins.py --plugin ism`, 3 runs) before and after: every
  coding at 10 dB 100% both times; at 8 dB, Renault's 98.3% then 100%
  and Wireless M-Bus T1's 80% then 95%; both of a pair 117 then 119 of
  120; nothing that was not sent either time; the processor time,
  measured in turns on the same load, within its spread at 250 kHz and
  3 to 5% higher at 1 MHz.
- Pull request 4 is split in two. 4a, the tab: the table in a section
  per family that has a sensor, Weather, Tyres, Meters, Remotes, each
  under its heading with its own columns, the family's column left out,
  in an order that does not depend on which sensor came first (`plugins.js`'
  `columns`, fixed for a table of groups after 0.44.0's acceptance, and
  for every table since APRS's audit (`tableColumns`): the model,
  identifier and channel, the known values in a fixed order, the others
  by name, the battery, then Frequency, Signal and Frames),
  a family that the plugin does not name under Other (the core's
  `Plugin.groups`, the hello's `groups`); the settings' protocol list, a
  box per protocol under its family's heading, "Weather protocols",
  ticked by default and saved with the radio, the plugin waiting while
  none is ticked, "no protocol is ticked in its settings" (the core's
  `Setting.group`). The tyres' units come with the tyres, pull request
  6. A box changed makes a new decoder, as any setting does, so each
  sensor's frame count starts again. 4b, the names that follow a
  sensor: a press on a sensor's row opens its card, the owner's choice
  on 2026-12-14 over a Name column typed in place, its fields and its
  Name, which Save or Enter gives, under its row on the computer and a
  sheet on one view; the name then shows in a Name column, first. A
  name belongs to the model and channel for a sensor with a channel, to
  the model and identifier otherwise (the plugin's `name_key`); two
  sensors of one model on one channel share it. The engine keeps the
  names, 200 at most, with the settings, sends them to every client
  (the entity names message) and takes them from any (the
  `entity_names` message); the core's `Plugin.names`, the hello's
  `names`.
- Pull request 5, the remote controls and doorbells (`ism_remotes`),
  ticked by default under "Remotes protocols". PT2262 and EV1527 send
  the same pulses, PT2262's tri-state bits each two of EV1527's ("0"
  00, "1" 11, "f" 01), so a frame cannot say which encoder sent it: one
  protocol, "PT2262/EV1527", the owner's choice on 2026-12-14 over two
  boxes that would guess, whose readings give the 20-bit code as the
  identifier, the four data bits as the button and the tri-state code
  where every pair is one, from Princeton Technology's PT2262 datasheet
  (V3.8) and EV1527's; three identical rows, as before. KeeLoq, from
  Microchip's HCS301 datasheet (DS21143B): the 66-bit code word after
  its preamble of 12 pulses and its header, the serial number, the
  buttons S0 to S3 and VLOW read, the 32-bit hopping code never read,
  kept nor shown, the reading's bytes the fixed part alone, the repeat
  bit aside, so that a key held is one frame; accepted on its preamble's
  row of pulses before exactly 66 bits, as no check exists without the
  key. A remote's count is its presses (`presses`), a key held counting
  once however long it is held, as each repeat within `SAME_FRAME_S` of
  the one before it is that one (the audit's ISM-13, 2026-12-17); its
  line says its button, and a rolling
  code's "rolling code". The fake rtl_tcp's probes are unchanged: the
  tests send remotes through `Probes`' codings, their codes drawn at
  random. Nothing of this is sent or replayable by Radiolack: the plugin
  declares no transmit function, and a remote's code, fixed or rolling,
  reaches no transmit path (AGENTS.md, Safety rules). A test sends a
  rolling code whose encrypted part carries a pattern and looks for it,
  in every form, in all that the plugin gives: its entities, their keys,
  its messages, its journal's lines and its frames.
- Pull request 6, the tyres, split in two as the weather was, the twelve
  original sensors of Europe and the Americas that the owner chose on
  2026-12-15 over fewer or every rtl_433 file: 6a, Renault's (the
  spike's), Citroen's (Peugeot's and other VDO types'), Ford's,
  Toyota's, the PMV-107J (Toyota's at 315 MHz) and Hyundai's of VDO and
  Kia's; 6b, Schrader's (EG53MA4 and SMD3MA4), Nissan's, BMW's, Jeep's
  and Honda's of TRW. Each is ported from its rtl_433 file at commit
  9abb1f4, its notice in its docstring and `packaging/copyright`, on
  `pulses.Nrz`'s chips, bitbuffer.c's Manchester and differential
  Manchester decodings ported with them (`ism_rtl433_bitbuffer`), each
  row tried in either tone as the files seldom say which is a 1
  (`ism_tyres`). "Tyres protocols" are unticked by default, with the line
  "They identify vehicles and homes: personal data in many countries."
  under their heading (the core's `Plugin.notes`, the hello's `notes`),
  as [ISM's privacy](#isms-privacy) decided; ticking them is the
  user's, saved with the radio. A tyre's entity has its pressure,
  `pressure_kpa`, a sensor's psi converted, shown in Tyre pressure, kPa,
  bar or psi, in Decode's Units, kPa by default as most sensors send it,
  its temperature, its `state`, the sensor's flags or mode as its file
  reads them in one text, and its battery where it sends one; its line
  says its pressure between braces. The test modulator writes each
  frame from its file's description, its check bit after bit, apart
  from the port, and the tests read each in both tones and refuse a bit
  changed. Nothing is sent: no tyre frame reaches any transmit path.
  6b's particulars: Schrader's two, by on-off keying, the EG53MA4 in
  Manchester and the SMD3MA4 in chips, the file's NIS315G3, which reads
  the SMD3MA4's frames at another pressure's scale, and its other two
  decoders left out; Audi's pressure alert, BMW's file's shorter frame,
  read with BMW's; BMW's chips of 25 us read on the 250 kHz channel, at
  its rate, as they decode from 10 dB of C/N, which costs a busy
  channel's chain about 12 % more at 250 kHz and 14 % at 1 MHz with
  BMW's box ticked; Jeep's frames are
  Citroen's, which rtl_433 leaves off by default: a box of its own,
  unticked, both boxes ticked giving a sensor of each model (the owner's
  choice, 2026-12-15). Nissan's frame is the SMD3MA4's sent by FSK, and
  one tone of an FSK frame, keyed as its bits change, reads as on-off
  keying: the chain leaves out an OOK frame that starts within 1 ms of
  an FSK frame read with it and within its span (`pulses.TONE_KEYED_S`),
  as rtl_433 never reads an FSK signal by on-off keying.
- Pull request 7, the meters, split in two: 7a, Wireless M-Bus's modes
  T1, C1 and S1, from public documents alone (`ism_meters`): TI's AN067
  for T1 and S1 and SWRA522E for C1, the radio links, and OMS's volume
  2, issue 5.0.1, the frames' fields, which leaves the radio links to
  EN 13757-4 and keeps mode C alone of them; and 7b, format B and what a
  frame in the clear says, its data records, ported from rtl_433's
  `m_bus.c`, as EN 13757-3, which codes them, is not public. 7a's
  particulars: format A in the three modes, C1's synchronisation word
  for format B left to 7b; S1's Manchester, whose note does not say
  which half carries a bit, read both ways, the CRCs choosing; the
  chips' polarity tried both ways in every mode; C1's runs, which no
  coding bounds, kept up to 64 bits; a meter's entity by its link
  layer's identifier, with its manufacturer, version, device type by
  OMS's tables 2 to 4, mode, and from the transport layer's header,
  short or long, after an extended link layer's, its access number,
  status byte, security mode and whether its content is encrypted, and
  from a long header that names another meter, the meter behind a radio
  adapter (`meter`); an encrypted meter's content never read, nor
  decrypted, no key taken, its reading's bytes the frame's headers
  alone, as KeeLoq's are its fixed part, so that no journal, output or
  client ever holds the encrypted bytes (`ism_meters.kept`), likewise a
  frame whose transport layer OMS does not list; its line "Water meter,
  T1, encrypted". Width
  gains Automatic, its default: the 1 MHz channel while a ticked
  protocol needs it, the meters', the 250 kHz one otherwise, so that
  ticking the meters is enough (the owner's choice, 2026-12-15, over a
  press of the suggestion at 868.95 MHz that sets 1 MHz, which a band
  plan type of its own would take, and a note alone); a width chosen
  stays, and an unknown one counts as Automatic. The band plan's
  868.950 MHz in Europe's and France's plans, from TI's AN067, radio
  link B's carrier, and SWRA522E, which sets it for the C and T modes.
  S1's frames, Manchester at 32.768 kchips, were read by BMW's tyres
  too, whose slicer took their chips for its own 25 us ones: BMW's
  spread narrowed to 5 % of a chip, its decoding from 10 dB unchanged.
  Measured with every protocol ticked, 20 frames a mode: T1, C1 and S1
  20/20 from 10 dB and 100/100 at 12 dB, C1 19/20 at 8 dB, no frame of
  another protocol.
  7b's particulars, ported from rtl_433's `m_bus.c` (`ism_rtl433_m_bus`),
  whose notice says "or later": every value that the file reads of a
  meter in the clear (the owner's choice, 2026-12-15, over the current
  values alone or one main value), its data records after the CI-fields
  72h, 7Ah and 78h, never an encrypted one's, each a field under a key
  of its function (`max_`, `min_`, `error_`), quantity, storage number
  (`_storage_N`, the previous months' volumes `volume_month_N`), tariff
  and subunit (`_tariff_N`, `_subunit_N`, where not 0, so that a tariff's
  register never replaces the total; the audit's ISM-11, 2026-12-17) and
  unit, which the table shows by its key's end (`plugins.js`' units),
  a pressure in bar converted as the tyres'; C1's format B; the extended
  link layers 8Dh and 8Fh, encrypted by their session number's mode,
  and the authentication and fragmentation layer; the CI-field 78h and
  Qundis's walk-by frames. The file's errors corrected, each in the
  port's docstring: a mass given as an energy, a volume flow in l/s a
  thousand times too large and a variable length miscounted; the
  energy in kWh or MJ rather than a prefix chosen by the size; a
  meter's line says its total. KNX-RF's frames and the R and F modes
  stay out: no meter of these channels; KNX-RF's, which share S1's and
  format A's link layer, are told by their M-field FF 03, as the file
  does (the audit's ISM-03). A frame that carries a fragment of a
  message, other than its first or followed by others, by the
  authentication and fragmentation layer's fragment control, gives its
  headers alone and its `fragment`, never values, as its content may be
  encrypted under the first fragment's header (ISM-12). A real is
  rounded as the file's `llround`, the FD 3A counter is signed and a
  tenth extension ends the records, as in the file (ISM-19).
- **Pull request 8, the saved journal in JSON and the local output**:
  the journal's format `JSON` (`core.JSON_LINES`), which the core saves
  without the common head, each line a frame's object alone, in a
  `.jsonl` file (`2026-12-14_14-30-00Z_ism.jsonl`), listed, downloaded
  and deleted as the other journals, as text; the object
  (`ism.json_line`): `time`, the frame's, from its block's time, its last
  sample's, and how far before it the frame lies (a block late, 33 ms, or
  100 ms from a recording, until 2026-12-26), `model`, `id`, as a text, the
  protocols' own, and `channel` where it has one, then the protocol's
  fields as it read them, rtl_433's names where it has them, Radiolack's
  for the others, the meters' values among them, then `freq` in MHz and
  `snr` in dB, as rtl_433's `-M level` names them; never a name that
  the user gave. The local output JSON, port 8434, the same lines, off by
  default, what clients send discarded. A frame of an encrypted meter
  gives its header alone, a KeeLoq's never its hopping code, as the
  results: the tests look for them in the lines too.
- The band plan's entries: 433.920 MHz and 868.300 MHz in Europe's and
  France's plans, with 868.950 MHz since pull request 7a, 915 MHz in the
  Americas', licence-free, `decoder:
  "ism"`, from the documents that [ISM's decisions](#isms-decisions-2026-12-14)
  name, which the suggestion offers as APRS's, its channel 12.5 kHz
  within the span's edges, the plugin waiting until its 250 kHz fit.
  47 CFR 15.231, read on 2026-12-14, gives ranges for periodic
  transmitters (40.66 to 40.70 MHz, 70 to 130, 130 to 174, 174 to 260,
  260 to 470 and above 470 MHz) and names neither 315 MHz nor
  433.92 MHz; Report ITU-R SM.2153-10 (06/2026), read the same day,
  names 312 to 316 MHz in Region 3 (China, Japan, some APT countries)
  and the UAE alone. Decided by the owner on 2026-12-14: no entry at
  315 MHz, the frequency typed ([`scoping.md`](scoping.md)). Set aside:
  315 MHz in Asia-Pacific's plan, where it would become ISM's default
  against Australia's and New Zealand's 433.92 MHz.
- Received only: no transmit function; since pull request 8, the
  saved journal in JSON lines and the local output JSON on port 8434.

### ISM's pull requests

1. This design, with its decisions in [`scoping.md`](scoping.md), and
   LoRa, scripting and AI agents on the roadmap.
2. The spike: `plugins/pulses.py`, one protocol per coding, the test
   modulator, the measure and the owner's decisions.
3. The plugin with the weather stations and probes: `plugins/ism.py`,
   their protocols, its entities and messages, Frequency and Width, the
   fake rtl_tcp's `ism` device, `--decode ism`,
   `tools/watch_plugin.py`; the band plan's `decoder` entries, 47 CFR
   15.231 read for 315 MHz (3a), six weather protocols sent by on-off
   keying ported from rtl_433 (3b), and the 868 MHz ones sent by FSK
   (3c).
4. Its tab: the grouped table, the journal, the protocol list, the
   names that follow, the units of the tyres.
5. The remote controls and doorbells.
6. The tyres, unticked by default.
7. Wireless M-Bus, unticked by default, the 1 MHz width and its known
   frequency at 868.95 MHz from the document that gives it.
8. The saved journal in JSON and the local output.
9. The described decoder and the map.
10. The reservation from Start…, and the suggestion's button for ISM
    where the shared one needs a change.

### ISM's done when

ISM's step is done when the owner, on the owner's laptop with an antenna
for 433 MHz, starts ISM from the suggestion at 433.92 MHz and sees the
probes and weather stations within reach in the table, names a probe of
the owner's own and sees its name follow a battery's change, sees a
doorbell's or remote's press, ticks the tyres and sees a car's, saves a
journal that a JSON program reads, on the desktop and the iPhone; and
decodes a frame of a protocol described in the settings.

### Where ISM's audit stands (2026-12-17)

The plugin's audit found nineteen points; one pull request fixes them,
but the clients of a local output, which APRS's audit had capped:

- **The chain**: OOK is read around a signal's strongest bin, so that
  a sensor 30 or 40 dB over the noise is read again (ISM-01); two
  helpers only the tests called, gone.
- **The reserved receiver** is centred 200 kHz above the channel, its
  DC line off the sensors' frequency (ISM-04, the owner's go).
- **Weather**: TX141TH-Bv2 keeps rtl_433's repeat rule, so that a row
  whose errors pass its 8-bit digest no longer makes a sensor that does
  not exist (ISM-02); the THGR810 reads its channel nibble as it comes
  and its identifiers F?24 and F8B4, as rtl_433 does, a sensor that
  sends 4 showing "ch 4" (ISM-05), and, since 2026-12-24, its
  temperature's sign in one bit and its bounds, -50 to 70 degrees
  Celsius, likewise; Bresser's rows keep rtl_433's lengths.
- **Tyres**: SMD3MA4's window of 90 to 115 chips, rtl_433's without
  its four trailing zeros (ISM-07); Renault's chips read as the other
  tyres', its preamble found anywhere (ISM-08); Hyundai-VDO's and Kia's
  frame read without its last chip, as rtl_433 does (ISM-09); Kia's
  check, the CRC's first five bits, follows the file's comment rather
  than its code until real frames decide (ISM-10); BMW's and Audi's
  models named as rtl_433 names them, "BMW-GEN5" and
  "Audi-PressureAlert", a name given to one lost once.
- **Meters**: KNX-RF's frames left out (ISM-03); a tariff's and a
  subunit's registers under keys of their own (ISM-11); a fragment of
  a message gives its headers alone (ISM-12).
- **Described protocols**: the names that the core or the interface
  reads refused (ISM-06), and a byte at least before a check (ISM-17).
- **The measure**: `--protocols`, the shipped protocols by default
  (ISM-14); whether the cost accepted on 2026-12-14 holds for them
  stays the owner's question.
- **The texts**: a held key counts once (ISM-13); each port names the
  rtl_433 fields it leaves out and the ways it reads more leniently
  than its file (ISM-18, ISM-19).

## AIS, the sixth plugin

Designed with the owner on 2026-12-15, one question at a time, after
ISM: the Automatic Identification System of ships, received only, on
its two channels of the maritime VHF band. It brings what no plugin
needed yet: GMSK at 9600 bauds, two channels decoded from one channel
of the span, the ITU's binary messages, and colours on the map.

### AIS's decisions (2026-12-15)

Taken with the owner, in this order:

- **One channel of the span for both, or the receiver reserved**: a
  channel about 100 kHz wide, centred between AIS 1 (161.975 MHz) and
  AIS 2 (162.025 MHz), both decoded at once, waiting while they lie
  outside the span; Start… also offers to reserve the receiver,
  as ISM's, for a receiver given to the ships or the service with
  `--decode ais`, centred on that channel at first, 256 kHz above it
  since pull request 8 ([What AIS is](#what-ais-is)). Set aside: the channel alone, as
  APRS's; the reservation alone, which forbids listening elsewhere on
  that receiver; the VFO's audio, whose NFM filter and de-emphasis
  spoil GMSK at 9600 bauds and which would hold one channel of the two.
- **The messages that carry an identity or a position, field by
  field**: 1 to 3 (class A positions), 4 and 11 (base stations), 5
  (static and voyage data), 9 (SAR aircraft), 18, 19 and 24 (class B),
  21 (aids to navigation) and 27 (long range); the broadcast safety
  texts (14) as messages; the meteorological and hydrological message
  (8, DAC 1, FI 31), its stations and buoys placed on the map, the
  owner's choice over the identities and positions alone. Set aside:
  the ships alone (1 to 3, 5, 18, 19, 24), without beacons, base
  stations or SAR.
- **Mixed sources, the most complete**, the owner's words: written
  from public documents where they exist, ITU-R M.1371-6 for the link
  and every message, IMO SN.1/Circ.289 for the meteorological and
  hydrological message, gpsd's description of AIVDM for the NMEA
  sentences, whose standard, IEC 61162-1, is not public; AIS-catcher,
  under GPL-3.0-or-later (its LICENSE and its files' headers, checked
  on 2026-12-15), ported file by file for what they lack, its more
  sensitive demodulation and every other binary
  message that it reads (area notices, inland AIS's DAC 200 and the
  others), each ported module naming AIS-catcher's version and commit
  and keeping its notice, which `packaging/copyright` repeats; the test
  modulator written apart from the same documents, never from
  AIS-catcher's code, samples or outputs. Set aside: documents alone,
  AIS-catcher consulted for its conventions only; documents and
  nothing consulted; AIS-catcher ported whole.
- **Two demodulations measured, one kept by a rule**: an FM
  discriminator whose bits are decided at several sampling phases at
  once, a frame kept on its CRC; and a coherent demodulation, the
  carrier estimated on the training sequence with a few hypotheses of
  its phase, as AIS-catcher's. The coherent one is kept when it gains
  at least 1 dB at the spike and the whole stays under 10% of a core;
  the discriminator alone otherwise. No bit is corrected: a frame
  passes on its CRC or not at all. Set aside: the discriminator alone
  without measuring; both always, whatever their cost.
- **The map beside a grouped table**: Vessels | Journal (built as
  Stations | Journal, its entities named stations, which the owner kept
  on 2026-12-17), the map
  beside them as ADS-B's, the table grouped by family as ISM's
  (Vessels, Base stations, Aids to navigation, SAR aircraft, Weather),
  each family's columns, a press opening all its fields; an entity per
  MMSI, gone after 30 minutes without a message, as a ship at anchor
  reports every 3 minutes and its static data every 6; tracks an hour
  long; names that the user gives, as ISM's. Set aside: one table for
  every family, its columns mostly empty; 1 hour and tracks of 3 hours.
- **Silhouettes of Radiolack's own, coloured by type**, the owner's
  choice over one colour: about six hulls by the ship's type, rotated
  to the true heading or else the course over ground, a dot without
  either, and shapes for the other families, each entity's colour
  naming its type, as the tracking sites do; colour new to the maps,
  each checked against every background. Set aside: the hulls in one
  colour, as the other maps; the hull drawn to its size at a high
  zoom; one hull for every ship.
- **NMEA, and JSON beside it**: the saved journal holds the `!AIVDM`
  sentences as received, each led by an NMEA 4.10 tag block that
  carries its time, which gpsd, pyais and AIS-catcher read as they
  are; a local output, NMEA, gives the bare sentences on port 10110;
  and a second, JSON, the decoded fields, a line per message as ISM's,
  on port 8435, the owner's choice over NMEA alone. Set aside: a
  journal in JSON lines, which no AIS program reads.
- **Its frequency from the band plan, typed if need be**: the plan's
  band "AIS (ship tracking)", which holds AIS 1 and AIS 2, carries
  `decoder: "ais"`; the setting Frequency, the channel's centre, takes
  the band's centre, the midpoint of the two channels, 162.000 MHz,
  until the user types one, where an authority moves the channels
  (pull request 3 built it so, [Where AIS
  stands](#where-ais-stands-2026-12-15)). Set aside: the plan alone without a setting; following
  message 22's channel changes, rare and hard to test.
- **A spike first, its rules set before the measure** ([AIS's
  spike](#aiss-spike)), 95% at 12 dB.
- **Eight pull requests**, the core messages first ([AIS's pull
  requests](#aiss-pull-requests)).

### What AIS is

- **A plugin, `ais`**, of a channel of the span: 80 kHz wide,
  at the setting Frequency, AIS 1 and AIS 2 25 kHz on either side of
  its centre;
  filtered from the receiver's samples by the core (`ChannelInput`),
  then each AIS channel shifted to zero and filtered by the plugin at
  a few samples per bit.
- **Reserved**, from Start… or `--decode ais`: the receiver centred
  256 kHz above the frequency, a quarter of 1.024 MS/s, at the first
  of `RESERVED_RATES_HZ` that it takes, 1.024 to 2.4 MS/s, then 2.5, 3
  and 6 MS/s, an Airspy's, the channel then filtered from it as before,
  as ISM's. Centred on the channel, as first designed, a receiver's IQ
  image would put each AIS channel on the other: on the test
  modulator, with a ship at a C/N of 40 dB on one channel, the other
  channel's ships at 6 to 20 dB were all decoded without the image,
  none up to 12 dB with an image rejection of 30 dB, a zero-IF
  receiver's, and a few at 6 dB with 40 dB; the DC itself, 30 dB over
  the noise in 25 kHz with flicker noise around it, cost none, 25 kHz
  from each channel beyond its filter. 256 kHz above, the channel, 216
  to 296 kHz below the centre, keeps within 65% of the span, its image
  apart and the DC clear of its edge (the owner's choice, 2026-12-17).
- **Its tab's head** says where it decodes, "AIS 1 and 2, 162.000 MHz",
  and Decode's line and Start… the same, with "waits: 162.000 MHz lies
  outside the span".
- **The family is open correspondence**, the ships' broadcasts made to
  be received by all: the suggestion offers it. The messages addressed
  to one station (6 and 12) are private correspondence: their sender,
  addressee and type shown, their content never
  ([AIS's privacy](#aiss-privacy)).

### AIS's decoding

The building blocks of [Building blocks](#building-blocks), in
`plugins/`, apart from the plugin and tested alone:

- **GMSK at 9600 bauds** (`gmsk`): each AIS channel at 48 kS/s, five
  samples a bit; the carrier's offset found, as AIS-catcher finds it,
  in the spectrum of the squared samples, over 10 ms centred on each
  1.7 ms, so that a message that follows another closely takes its own;
  the FM discriminator and, if the spike keeps it, the coherent
  demodulation, each sampling phase's bits decided apart, NRZI undone.
- **HDLC as AIS writes it** (`ais_link`): the span's channel split into
  AIS 1 and AIS 2, the training sequence's last six bits and the start
  flag found in each phase's bits, stuffed bits, each byte's bits least
  significant first, the FCS, CRC-16-CCITT as AX.25's, `ax25.fcs`, one
  to five slots of 26.67 ms a frame, its length agreeing with its
  message type. The same frame decided at two phases or by both
  demodulations is returned once.
- **The messages** (`ais_messages`): each message's fields from
  M.1371-6's tables, in its units (a speed in tenths of a knot, a
  position in 1/10,000 of a minute), the values that mean "not
  available" left out rather than shown, message 24's parts A and B
  joined by MMSI, the six-bit ASCII of names and texts, the binary
  messages by DAC and FI: SN.1/Circ.289's meteorological and
  hydrological message written from the circular, the others from
  their public documents, ES-RIS and IALA's collection, AIS-catcher read
  for which DACs carry which layout, none of its code ported but
  `gmsk`'s; any other kept raw with its DAC and FI.
- **The NMEA sentences** (`aivdm`): each frame's payload armoured in
  six bits, cut into sentences of 82 characters at most with their
  count, number, sequence, channel A or B and fill bits, and the
  checksum; and the tag block of NMEA 4.10 with its time.

### AIS's results

- **An entity per MMSI**, its family read from the message and the
  MMSI's digits (a base station's 00, an aid to navigation's 99, a
  SAR aircraft's 111), with its latest fields, its level, its messages
  and the time of the last; gone after 30 minutes without one. A
  meteorological and hydrological station is an entity of its own,
  keyed by its sender and position, under Weather.
- **Vessels**: name, call sign, IMO number, type in words, navigation
  status, speed, course, heading, rate of turn, size from its
  reference point, draught, destination and ETA, class A or B; Base
  stations: their time and position; Aids to navigation: name, type,
  virtual or real, off position; SAR aircraft: altitude, speed and
  course; Weather: wind, gusts, pressure, air and water temperatures,
  water level, visibility, and the others that the station sends.
- **Units through the fields' keys** ([Where the units stand](#where-the-units-stand-2026-12-06)),
  knots and nautical miles by default as aviation's, the user's choice
  converting them.
- **A name**, which the user gives in the entity's details, tied to its
  MMSI, kept with this computer's settings as the devices' names are,
  never in a problem report.
- **A message per AIS message**, the journal's line: its time, channel,
  type, MMSI and what it says; a safety text (14) in full; a message
  without fields of its own its type alone. 1,000 kept.

### AIS's map

- **The vessels' silhouettes**, Radiolack's own in `shapes.js`: a hull
  pointed at its bow for cargo and tankers, passenger ships, fishing,
  pleasure craft and sailing, tugs, pilots and service vessels, and
  high-speed craft, turned to the true heading, else the course over
  ground, a dot without either; a diamond for an aid to navigation, a
  tower for a base station, the light aircraft's shape for SAR, a
  symbol for a weather station.
- **A colour by type**, which an entity's field names among a few
  that the interface defines, each with at least 3:1 of contrast
  against Natural Earth's, OpenStreetMap's and the satellite's
  backgrounds as their halo draws it, a test checking it; never the
  only sign of a type, which the shape and the table give too
  (WCAG 1.4.1).
- **Tracks an hour long**; the map's settings, background, rings,
  dimming, labels and tracks, AIS's own as every plugin's
  ([`map-settings.md`](map-settings.md)).
- **Area notices and routes** drawn as their areas and lines under
  their marks ([An entity's geometry](#an-entitys-geometry)), since
  6b-2.

### AIS's saved journal and outputs

- **The saved journal** ([Saved journals](#saved-journals)): the
  `!AIVDM` sentences as received, each led by its tag block,
  `\c:1797345000*hh\!AIVDM,1,1,,A,…,0*hh`, the time in whole seconds
  of UTC, an exception to the common head as ISM's;
  `2026-12-15_14-30-00Z_ais.nmea`.
- **A local output, NMEA** ([Local outputs](#local-outputs)): the bare
  sentences over TCP on 127.0.0.1, port 10110 by default, NMEA over
  IP's, which OpenCPN offers first; off by default; what clients send
  discarded.
- **A local output, JSON**: an object per message and per line, gpsd's
  names for AIS's fields where they exist (`mmsi`, `lat`, `lon`,
  `speed`, `course`, `heading`, `shipname`), the time inside, on port
  8435 by default, beside ISM's 8434; off by default.
- A relay that the user runs may read either output and feed an online
  service; Radiolack feeds none ([AIS's limits](#aiss-limits)).

### AIS's band plan and suggestion

- **`decoder: "ais"`** on the band "AIS (ship tracking)" in the four
  plans, 161.9625 to 162.0375 MHz, which holds AIS 1 and AIS 2, the
  channels that Appendix 18 gives, already listed and sourced
  ([`band-plan.md`](band-plan.md)).
- **Frequency planned from the band**: its centre, 162.000 MHz, the
  midpoint of AIS 1 and AIS 2, as the plan gives the centre of the
  lowest band or segment that names a plugin where no known frequency
  names it; pull request 3 chose this over a `decoder` on the two
  channels' entries and a core change, for the same frequency
  ([Where AIS stands](#where-ais-stands-2026-12-15)).
- **The suggestion** shows once the span covers both channels, and a
  press starts the plugin on its channel without touching the VFO or
  the receiver, as APRS's and ISM's.

### AIS's privacy

- **The addressed messages** (6 and 12): their sender, addressee and
  type in the journal, their content never shown, saved or sent to an
  output, the private correspondence's rule
  ([Private correspondence](#private-correspondence)); the raw
  sentences that carry them stay in the NMEA journal and output, as
  received, as every AIS program reads them.
- As every plugin's: the results stay in memory unless the user saves
  them, never go to the network, and never appear in the log or a
  problem report, nor do the names that the user gives.

### AIS's limits

- Transmitting in any form, even greyed: no AIS transmission is built
  or shown, as AGENTS.md's safety rules require, and the plugin
  declares no transmit function.
- Message 22's channel management, and the long-range channels 75 and
  76 of satellite AIS.
- Feeding online aggregators, and any lookup online (a vessel's photo
  or record).
- A modulator for the simulated band: only the tests make ships.

### AIS's tests

- **A modulator written for the tests** (`tests/ais_modulator.py`),
  importing NumPy alone, apart from the plugin's code and from
  AIS-catcher's: each message written from M.1371-6's tables, with
  fictitious MMSIs, names and call signs and positions far out at sea,
  the FCS bit after bit, HDLC, NRZI, GMSK of BT 0.4 at 9600 bauds, a
  carrier offset up to ±1 kHz, noise at a C/N in 25 kHz, on both
  channels at once and in their slots.
- **The blocks alone**: GMSK, HDLC and each message's fields on the
  modulator's frames; the NMEA sentences and their checksums.
- **End to end**: a device of the fake rtl_tcp program, `ais`, serving
  fictitious vessels, a base station, an aid to navigation and a
  weather station on AIS 1 and AIS 2 while its band holds them;
  `--decode ais`, its channel and its reservation, a radio's own
  process too; the journal and both outputs read back.
- **The views** in Node and in the three browsers, the colours'
  contrast among them.

### AIS's spike

The first pull request after this design: the GMSK, HDLC and CRC
blocks, both demodulations, the test modulator and
`tools/measure_plugins.py --plugin ais`, on the owner's laptop, on the
modulator's fictitious vessels on both channels at once, a busy
scene of 40 messages a second across both channels, 20 on each, about
half of a channel's 37.5 slots a second, each transmitter up to ±1 kHz
off.
Its rules, set with the owner on 2026-12-15 before the measure:

| Question | Passes when | If it fails |
| --- | --- | --- |
| Does Python hold it? | Back to back, under 10% of one core, the channel's filter from 2.4 MS/s included. | The blocks are vectorised further, twice at most; then the owner chooses between a compiled part, as DRM's, and less demanding rules. |
| Does it find the messages? | At least 95% of the messages at 12 dB of C/N in 25 kHz, on each channel, the curve from 6 to 20 dB reported; the coherent demodulation kept when it gains at least 1 dB within the first rule. | The demodulation is reworked within the spike, twice at most; then the owner decides. |
| Does it decode anything that was not sent? | No message passes that the modulator did not send, over the whole measure and an hour of noise alone. | The checks are tightened until none passes. |

### AIS's spike's result (2026-12-15)

Measured on the owner's laptop, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin ais` at its defaults, in six minutes,
the computer otherwise idle (a load of about 1): three runs, each
sending 40 messages on each channel at each C/N from 6 to 20 dB, both
channels at once, and 60 s of the busy scene, then an hour of noise
alone. The blocks are `src/radiolack/plugins/gmsk.py` and
`src/radiolack/plugins/ais_link.py`; the modulator,
`tests/ais_modulator.py`, sends class A and B positions and two-slot
static data, each carrier up to 1 kHz and each clock up to 50 ppm off.

- **Processor time**: 9.0% of one core with both demodulations, 8.0%
  with the discriminator alone and 8.3% with the coherent one, back to
  back, the core's channel filter from 2.4 MS/s included, 3.0% of it:
  within the rule's 10%.
- **Messages found**: with both, 100% at 12 dB on each channel, and
  97.5 to 99.2% already at 6 dB; the discriminator alone reaches 95% at
  11.9 dB, so that the coherent demodulation gains 5.9 dB at least, the
  lowest level measured bounding it. On the busy scene, 98.6% with
  both, 92.2% with the discriminator alone, without a rule.
- **Nothing that was not sent**: none of the 17,420 messages returned
  over the three configurations, none twice, and nothing over an hour
  of noise alone, where 96,603 flags were read and refused.
- **Kept by the rule**: the coherent demodulation, which gains more
  than 1 dB, with the discriminator beside it, together within 10% of a
  core: the plugin runs both, a message found by either returned once.
- **Two faults found by the measure, fixed**: the carrier's offset,
  estimated block after block, took the mean of two messages that
  followed each other closely, and about one message in nine was lost
  on the busy scene; the window now centres on each 1.7 ms. And static
  data's padding, alternating bits, made a strong line at twice the
  offset, which a sum of the two lines paired with a weak one 2,400 Hz
  off: a product of the two picks the true pair, and no two-slot
  message is lost at 20 dB any more (`tests/test_gmsk.py`).
- **Where the time goes**: the core's channel filter, a third of it,
  then each AIS channel's own filter to 48 kS/s, the offset's
  estimates, the coherent demodulation's line and the flags' search,
  each 0.8 to 1.6% of a core.

### Where AIS stands (2026-12-15)

- Pull request 2, the spike, brought `gmsk`, `ais_link`, both
  demodulations kept, the test modulator and the measure
  ([AIS's spike's result](#aiss-spikes-result-2026-12-15)).
- Pull request 3, the plugin: `plugins/ais.py`, in `PLUGINS` and
  `--decode ais`, a channel of the span, 80 kHz at 144 kS/s, its one
  setting Frequency, planned. The band plan's band "AIS (ship
  tracking)" names `ais` in the four plans, and `BandPlan.
  decoder_frequency` gives the centre of the lowest band or segment
  that names a plugin where no known frequency names it: 162.000 MHz
  for AIS, and 1090 MHz for ADS-B, which plans no setting. A channel
  plugin's suggestion needed a known frequency (`suggestions.js`), so
  that AIS's band brought none until pull request 8.
- `ais_messages` reads messages 1, 2, 3, 4, 5, 9, 11, 14, 18, 19, 21,
  24 and 27 from M.1371-6's tables, the dimensions' split from its
  Figure 38 (A and B 9 bits, C and D 6), the others by their type
  alone, 6, 7, 12 and 13 with their addressee and never their content.
  The values that mean "not available" are left out and named, and the
  plugin clears them from its entity (`Output.cleared`), a position
  not available included since AIS's audit, the station then leaving
  the map. A ship's length, beam and draught come in metres under keys
  that end in `_metres`, which the interface does not convert; a SAR
  aircraft's `altitude_m` is converted as an aircraft's.
- An entity per MMSI, its family read from its messages, else from the
  MMSI's digits (`family_of`): a station heard by its message 24 alone
  stands under its MID's family; its fields, its latest AIS channel and
  its messages heard, gone after 30 minutes; tracks an hour long. A
  message per frame, "MMSI, AIS 1: kind, what it says", the speed
  between braces. The table, journal and map are the shared ones until
  pull requests 4 and 5; the level of each message, which the link
  layer does not measure yet, comes with the tab.
- The fake rtl_tcp's `ais` device serves eight messages of five
  fictitious stations at sea, one every 0.4 s round and round
  (`ais_modulator.Fleet`), whose writers for messages 4, 9, 14, 19, 21,
  24 and 27 join those of the spike, written from the Recommendation
  apart from the reader; `tools/watch_plugin.py PORT ais` prints the
  stations.
- Pull request 4, the tab: the table in a section per family through
  the core's groups (`GROUPS`), "Other" for a station of no family,
  such as an AIS-SART's 970; the names that the user gives, each
  following its MMSI (`names`, `NAME_KEY_FIELD`), in the station's
  card, which a press on its row opens. The columns in a fixed order
  (`plugins.js`' `VALUES`): the name, the MMSI, then what identifies
  the station, its type, class and status, its movement, its sizes, its
  voyage, its position, and last its AIS channel (`ais_channel`, "AIS
  1" or "AIS 2"), its latest message's level and the messages heard. A
  ship's sizes come under keys that end in `_metres`, shown in metres
  and never converted, the rate of turn in °/min. Each frame's level is
  the mean power of its AIS channel's samples over its data, in dBFS
  (`ais_link._Power`).
- Pull request 5, the map: each station's `shape` and `colour`,
  shapes.js's names, from its type of ship's code (`ais.look`), else
  its family's (`FAMILY_LOOKS`), kept between its static data; a
  vessel of no known type a small hull, `vessel`. The silhouettes, bow
  up: `ship`, cargo, long and pointed; `tanker`, its bow rounded, so
  that a tanker is told from a cargo ship without its colour;
  `passenger`; `fishing`, its outriggers; `pleasure`; `sailing`, its
  boom; `tug`, tugs, pilots and service vessels; `high-speed`, wing in
  ground craft too; `aton`, a diamond, hollow when virtual
  (`outlined`); `tower`, the digipeaters' mast; SAR's `light`. The
  colours (`COLOURS`, the entity's `colour` field, a field any plugin
  may give): cargo green, tanker red, passenger violet, fishing orange,
  pleasure and sailing pink, high-speed yellow, service cyan, the
  others the aircraft's grey; blue stays the selection's. Each at least
  5.2:1 against the halo composited over white, the worst background,
  which `tests/test_shapes.py` computes against 3:1 (WCAG 1.4.11). The
  direction is the heading, else the course over ground.
- Pull request 6a, the meteorological and hydrographic data (8, DAC 1,
  FI 31), written from IMO SN.1/Circ.289 itself (2 June 2010, Annex,
  section 1, Tables 1.1 and 1.2, read in the IMO's PDF): 360 bits, the
  position in thousandths of a minute, the time of the data as its day,
  hour and minute, then each measure, a value "not available" or
  reserved left out and cleared; a value at the top of its range
  stands for that value or more, as the circular says (126 kt,
  1,201 hPa, 25.1 kn or m, 50.1 per mille), and 799 hPa for 799 or
  less; the visibility's most significant bit, the equipment's range
  reached, as `visibility_beyond_range`. Its keys: speeds in knots and
  the visibility in nautical miles, converted by the units chosen; the
  temperatures in °C, the humidity in %, the pressure in hPa, the
  salinity in per mille (`_ppt`), the water level, the currents'
  depths and the waves' and swell's heights in metres (`_metres`),
  never converted; `wind_from_deg` and `relative_humidity_pct`, which
  keep the ISM sensors' columns in their order. Each station is an
  entity keyed by its sender and position (`Report.station` since 6b-1), as a
  base station or an aid to navigation sends for several, under
  Weather, drawn as APRS's cloud; one without a position, which the
  circular says is not sent, gives its journal line alone. Its line
  names the message and its main values, the wind and visibility by
  their keys between braces. Another binary broadcast names its DAC
  and FI in its line, its content left for 6b. The test modulator
  writes the message from the same table, its fields' codes given
  (`weather`); the fleet stays as it was.
- Pull request 6b-1, the circular's other broadcasts, the owner's
  scope (IMO's applications, then the inland ones, then
  the regional ones, none left out for a region, as Radiolack is used
  anywhere in the world), each written from its table in the
  circular, its fields and codes taken as facts, its labels Radiolack's
  own words: `plugins/ais_applications.py`, where 6a's reader moves,
  reads the extended static and voyage data (FI 24), the VTS targets
  (FI 17), the traffic signals (FI 19), a ship's weather observation in
  its own variant and WMO's (FI 21) and the text description (FI 29).
  The owner's presentation ("everything, areas and routes"): FI 24's
  fields join the sender's own entity, its row and card (air draught,
  ports of call by UN/LOCODE, SOLAS equipment working and out of order,
  ice class, power, VHF working channel, Lloyd's type, gross tonnage,
  loading, bunkers, persons on board); each VTS target is an entity
  under VTS targets, keyed by its sender and identifier, else its place
  in the message, drawn hollow as a vessel; each traffic signal station
  an entity under Traffic signals, keyed by its sender and position,
  drawn as a signal on its post; a ship's observation an entity under
  Weather beside the ship (`<MMSI> observation`); the text to the
  journal alone. The circular's misprints read as their fields' widths
  say: FI 24's air draught in 0.01 m steps over its 13 bits, as FI 26's
  and gpsd read it (since AIS's audit, 0.1 m before), WMO's
  latitude as an offset of 90° like its integer range. WMO's code
  tables, which the circular names without giving, stay as their codes
  (`_code`). The area notices (FI 22), the routes (FI 27) and the
  environmental sensors (FI 26) follow in 6b-2 with the map's geometry
  that they need.
- Pull request 6b-2 (2026-12-16), the circular's area notices (FI 22),
  routes (FI 27) and environmental sensors (FI 26), and the map's
  geometry ([An entity's geometry](#an-entitys-geometry)). Each area
  notice is an entity under Area notices, keyed by its sender and
  linkage ID, else its first place (`<MMSI> notice <ID>`): its
  description (Table 11.11's 126 codes, in Radiolack's words), start
  and duration, its text sub-areas joined, and its sub-areas as
  shapes, up to ten: a circle, a point where its radius is 0, a
  rectangle turned about its south-west corner, a sector clockwise from
  its left boundary, polylines and polygons chained from the sub-area
  before them across sub-areas, as the circular lays them out, a chain
  without a place to start from or a reserved shape left out. A
  cancellation (description 126 or a duration of 0) removes its notice
  at once, as one re-announced in the same block stays. Each route is
  an entity under Routes (`<MMSI> route <ID>`): its type, sender,
  start, duration and waypoints, up to 16, drawn as a line; one of
  type 31 or a duration of 0 removes it. The plugin keeps 100 notices
  and routes at most, the one heard longest ago leaving first. Each environmental sensor site is a
  Weather entity of its own (`<MMSI> site <ID>`), from up to eight
  reports a message: its place, owner and timeout, its name, wind,
  water level (0.01 m, as the tables' ranges need), currents in two
  and three dimensions and horizontal, sea state, salinity, weather and
  air gap (0.01 m too), each with the report's time. A message cut
  short, or whose lengths and counts disagree, gives what it holds and
  nothing invented. The fake rtl_tcp's fleet adds the base station's
  area notice, a circle of 3 km among the stations, which the browser
  tests select by a tap on a phone. The protocol keeps version 9
  ([`protocol.md`](protocol.md)).
- Pull request 6b-3 (2026-12-16), the international applications that
  the circular gives no broadcast table for, read in message 8 alone,
  a message 6's content never read whatever its FI (FI 16 there being
  a ship's persons on board):
  - **FI 0, ITU-R M.1371's text in 6-bit ASCII**: its text, 154
    characters at most, to the journal alone (`Text`), as AIS-catcher
    reads it, gpsd's page giving none.
  - **FI 11, SN/Circ.236's meteorological and hydrographic data**,
    which FI 31 replaced, as gpsd's AIVDM page (1.58) and AIS-catcher
    lay it out alike: the same station, under Weather and keyed by
    its position, as FI 31's from the same place, its latitude read
    before its longitude, its temperatures, dew point and water level
    as tenths above their lowest value, its pressure above 800 hPa.
  - **FI 16 broadcast**, the VTS targets that FI 17 replaced, read as
    FI 17's, as AIS-catcher reads it.
  - **FI 25 broadcast**, which the circular and gpsd give only
    addressed: its 40 bits as AIS-catcher alone reads them (v0.71),
    their meaning without a public table, kept as raw codes on the
    ship's own entity, uninterpreted (`cargo_report_code`,
    `cargo_class_code`, `cargo_category_code`,
    `cargo_identifier_code`, `cargo_quantity` in tenths without a
    unit), the owner's choice of 2026-12-16 over naming it alone.
  The test modulator writes each from those layouts apart from the
  reader (`text_telegram`, `legacy_weather`, `vts_targets`' `fi`,
  `dangerous_cargo`).
- Pull request 6c-1 (2026-12-16), Inland AIS's broadcasts, DAC 200,
  read by `plugins/ais_inland.py` from CESNI's European Standard for
  River Information Services, ES-RIS, edition 2027/1 (Part II, Chapter
  3, and Annex 15), its fields and codes taken as facts, its labels
  Radiolack's own words, in message 8 alone, a message 6's content never
  read:
  - **FI 10, inland static and voyage data**, on the ship's own entity:
    its ENI, length and beam to the decimetre, inland vessel and
    convoy type named from Annex 10, whose maritime type of ship also
    gives the map's look, blue cones, draught to the centimetre,
    loading (ES-RIS: 1 loaded, 2 unloaded, where gpsd's page says the
    reverse) and its sensors' quality.
  - **FI 55, persons on board**, broadcast as Table 15-1 allows: the
    crew, passengers and shipboard personnel, on the ship's own entity.
  - **FI 25, bridge clearance** (version 2), **FI 26, water levels**
    (version 0) and **FI 41, signal station** (version 1): a bridge, up
    to three gauges and a signal station told by their place in the
    ISRS Location Code, sent without a position: each an entity of the
    table that the map does not place, the owner's choice of
    2026-12-16 over the journal alone, gauges under Weather, bridges
    and signal stations under Traffic signals. Another version is named
    alone.
  - **FI 44, waterway text** (version 1), to the journal alone with
    its place, "@@" first withdrawing it, its sender heard without its
    fields (`ais.JOURNAL_ONLY`).
  - VTT 1.2's older **FI 40, signal status**, placed on the map by its
    position as FI 19's, and **FI 23, EMMA warning**, to the journal
    alone, as gpsd's AIVDM page (1.58) lays them out, which ES-RIS no
    longer describes; the warning's minimum and maximum values left
    out, their coding and meaning open on that page. **FI 24**, VTT
    1.2's older water levels, is named alone: gpsd's page and
    AIS-catcher code its level's sign differently, and the standard
    that settles it could not be read.
  The test modulator writes each from the same tables apart from the
  reader (`inland_static`, `inland_persons`, `bridge_clearance`,
  `water_levels`, `signal_station`, `isrs_text`, `signal_status`,
  `emma_warning`), with fictitious places under the user-assigned
  country code ZZ.
- Pull request 6c-2 (2026-12-16), the rest of ES-RIS's broadcasts,
  in `plugins/ais_inland.py`:
  - **FI 42, geographic notice** (version 0, Tables 15-12 to 15-21),
    drawn on the map as FI 22's area notice is, under Area notices, by
    the same key, its sender and message linkage ID, which ES-RIS makes
    unique across a station's messages, and cancelled likewise. Its own
    table of notice descriptions, its action (advisement or directive),
    sub-areas of 96 bits with positions to the ten-thousandth of a
    minute, and its accurate polylines and polygons, points of radius 0
    linked one to the next, alone or mixed with the chains' sub-areas
    (the table's notes i) to m)). The lines between points follow rhumb
    lines, as its note n) asks; circles and sectors keep FI 22's
    outlines. A notice without a start or a duration goes to the
    journal alone, undrawn, as its note c) asks.
  - **FI 11, convoy** (version 0), on the ship's own entity: the
    formation's code as a number, since the XML file that gives its
    meaning (Appendix 1) is distributed apart, and the barges, each
    by its ENI, eight digits, with its load.
  - **FI 1, control message** (version 1), to the journal alone: the
    fairway, its kilometres, the application enabled or disabled, its
    reporting interval and timeout.
  The test modulator writes each from the same tables (`convoy`,
  `control_message`, `geographic_notice` with `inland_circle`,
  `inland_rectangle`, `inland_sector`, `inland_chain` and
  `inland_text`). A message 6's content stays unread, whatever its FI.
- Pull request 6d-1 (2026-12-16), the first regional broadcasts, in
  `plugins/ais_regional.py`, each written from its table in IALA's
  collection of application specific messages (www.iala.int/asm),
  which registers them as message 6 alone; stations broadcast them in
  message 8 too, as gpsd's AIVDM page and AIS-catcher read them, and
  only that broadcast is read:
  - **The Saint Lawrence Seaway's messages**, DAC 316 (Canada) or 366
    (the United States). FI 1's weather station, wind, water level and
    water flow reports, up to four or six a message, each station an
    entity of its own under Weather by its seven characters' ID, or its
    position without one, placed on the map: the wind in tenths of a
    knot, the pressure, the temperatures, the visibility in kilometres,
    which the interface converts, the water level and its datum,
    and the flow in cubic metres a second. FI 2's lockage order, the
    lock an entity under Traffic signals with up to six vessels, each
    its direction and ETA; its estimated lock times for one vessel, and
    FI 32's version, to the journal alone.
  - **The aids to navigation's monitoring data** of the General
    Lighthouse Authorities of the United Kingdom and Ireland, DAC 235
    and 250, FI 10, on the sending aid's own entity: its supply and
    analogue voltages, its RACON's, light's and health's states (message
    21's status bits), the digital inputs that are on and whether it is
    off position. DAC 366's FI 10, absent from IALA's collection, is
    read alike, as AIS-catcher reads it.
  - **A text under DAC 210, 248 and 353, FI 0**, which no public table
    describes, read as IMO's FI 0, as AIS-catcher reads it.
  The test modulator writes each from the same tables apart from the
  reader (`seaway`, `seaway_weather`, `seaway_wind`, `seaway_level`,
  `seaway_flow`, `lockage_order`, `lock_times`, `seaway_version`,
  `aton_monitoring`), with fictitious stations, locks and vessels. No
  code is ported: AIS-catcher was read for which DACs carry which
  layout in message 8. DAC 265's FI 1, a Swedish route that
  AIS-catcher reads, is named alone, no public table describing it.
- Pull request 6d-2 (2026-12-16), the United States Coast Guard's
  broadcasts and Denmark's intended route, in `plugins/ais_regional.py`,
  each from its own document in IALA's collection:
  - **The Geographic Notice**, DAC 367, FI 22, version 2: ES-RIS's FI
    42 (6c-2) after a version of six bits, the same notices' table, the
    same 96-bit sub-areas and rhumb lines, read and drawn by
    `ais_inland`'s reader. Its polyline's point 0 is a rectangle of no
    size, which `ais_inland` now takes as a point too, for both.
  - **The Linked Text**, FI 29, version 1: up to 160 characters, to the
    journal alone with the message linkage ID of the message that it
    completes.
  - **The Environmental Message**, FI 33, version 3: IMO's FI 26 (6b-2),
    the same sites and readers where its tables are the same, its own
    site location (the version, a signed altitude, more owners and a
    5-minute timeout), 3D current (signed components), horizontal
    current (one bearing), weather (no precipitation, and the dew point
    above -20 °C), air gap (its data's description), and a second wind
    report with its averaging time.
  - **The Waterways Management message**, FI 35: a lock's, gate's,
    bridge's or narrows' place and name (subtype 1, version 2) and the
    vessels waiting there (subtype 0), each its MMSI or what stands for
    one, direction, state, chamber, lockage and time, the same entity
    under Traffic signals by its message linkage ID; a vessel's name
    for its number (subtype 2) to the journal alone.
  - **The Lock Status Report**, FI 19, version 0, under DAC 366 while
    in testing and 367 once final: a lock or a chamber by its
    navigation unit ID under Traffic signals, the table's alone as it
    sends no position, its state, stoppage, instructions, queues and
    waits, pools, temperatures, weather, and a planned stoppage and its
    end. Its pools' 24-hour changes are read in 0.1 m steps, as their
    range in metres says, where the table's text also names feet.
  - **Denmark's intended route**, DAC 219, FI 1: the sender's route,
    its next waypoint's ETA and up to 16 waypoints, drawn as FI 27's
    route is, none cancelling it.
  The US Coast Guard's messages name their version: another is named in
  the journal ("version N, not read") and left unread, as their usage
  notes ask, an Environmental Message's site location alone among its
  reports. The test modulator writes each from its document apart from
  the reader (`uscg_notice`, `linked_text`, `uscg_site_location`,
  `uscg_sensor_report`, `uscg_environmental`, `waterway_place`,
  `waterway_vessels`, `waterway_vessel_name`, `lock_status`,
  `intended_route`). No code is ported.
- Pull request 7 (2026-12-16), the saved journal and the local outputs
  ([AIS's saved journal and outputs](#aiss-saved-journal-and-outputs)):
  `plugins/aivdm.py` writes each frame as its `!AIVDM` sentences, 60
  characters of payload at most, a sequential ID of 0 to 9 shared by
  the sentences of one frame, the fill bits on the last, and NMEA
  4.10's tag block of its time, from the standards' layout. Every frame
  that passes its checks has its sentences, an addressed message's
  included, as received. A frame's time is its first data bit's, counted
  back from its block's last sample, whose time the block carries (a
  block late, 33 ms, or 100 ms from a recording, until 2026-12-26). The
  saved journal (`.nmea`) leads each with its tag block, without the common head, the core's `NMEA` format beside
  `JSON_LINES`, `recordings` naming a journal by its format's suffix;
  the NMEA output gives the bare sentences, ended by CR LF, on port
  10110; the JSON output, a line per message that reads, its `time`,
  then gpsd's `type`, `mmsi` and `channel`, its fields under gpsd's names
  where it has them (`lat`, `lon`, `speed`, `course`, `heading`, `turn`,
  `status_text`, `shipname`, `callsign`, `shiptype`, `shiptype_text`,
  `draught`, `alt`, `aid_type_text`, `virtual_aid`, `dest_mmsi`),
  Radiolack's keys otherwise, a binary broadcast's `dac` and `fi`, the
  stations that it speaks for, its shapes and its text, and its level
  (`level_dbfs`), on port 8435; an addressed message's addressee alone,
  never a name that the user gave. Both outputs are off by default and
  discard what their clients send; no shipped plugin's default port is
  another's (`tests/test_plugin_outputs.py`).
- Pull request 8 (2026-12-16), the suggestion and the reservation
  ([AIS's band plan and suggestion](#aiss-band-plan-and-suggestion),
  [What AIS is](#what-ais-is)): a channel plugin's suggestion on a range
  takes the range's centre, as the engine plans its Frequency
  (`suggestions.js`' `centreOf`), so that "Decode AIS 162.000" shows
  while half the channel's 80 kHz lies within the span's edges at a
  rate of 144 kS/s or above, and a press starts AIS there, the VFO and
  the receiver untouched; ADS-B's range, a receiver plugin's, still
  names no frequency. `ais._reservation` centres the receiver reserved
  from Start… or `--decode ais` `RESERVED_OFFSET_HZ`, 256 kHz, above
  the Frequency ([What AIS is](#what-ais-is)), at the first of
  `RESERVED_RATES_HZ` that it takes, 1.024 MS/s on an RTL-SDR, its
  analogue bandwidth reaching the channel's far edge, 592 kHz;
  `--decode ais` now reserves, as `--decode ism` does. The pane no longer closes an
  entity's card or a described protocol's when the chips under the
  frequency change: only the chips' own cards, the lock's and a
  suggestion's, go with their chip.

### Where AIS's audit stands (2026-12-17)

The plugins' audit of 2026-12-17 found twelve points in AIS, fixed in
one pull request, the owner choosing where a choice was theirs:

- **No frame stops the plugin**: an area notice's point on a pole no
  longer takes the great circle's arcsine out of its domain, nor a
  rhumb line from 90° S divides by zero; and a reader that raises on a
  frame that passed its FCS leaves that frame unread, its sentences
  still journalled and served, the frames left so logged at most once
  a minute by the exception's type alone (`ais.UNREAD_LOG_S`), never
  their content.
- **The entities are bounded**: the core keeps 5,000 entities at most
  (`ENTITIES_MAX`, the shared code's audit), and AIS's decoder its
  stations alike (`STATIONS_MAX`), whatever a sender within reach
  makes up. Sending only what changed, rather than every entity each
  second, is left to the shared code's audit.
- **The fields**: a position not available clears the station's, which
  leaves the map (the owner's choice over keeping it marked as old); an
  auxiliary craft's message 24 B, its MMSI 98MIDXXXX, gives its
  mothership's MMSI (`mothership_mmsi`) instead of a size; FI 24's air
  draught in 0.01 m (the owner's choice, as gpsd reads it); FI 26's
  3D current keeps 361, 361 m or more, as the 2D one.
- **The reservation** also takes 2.5, 3 and 6 MS/s, an Airspy's.
- **The units**: a speed converted to km/h or mph keeps its tenth
  under 10, a current's or a drifting ship's.
- **The tests**: `test_ais_robustness.py` reads the poles' shapes and
  random data of every message and application, from a fixed seed, as
  the core checks them.
- **The design** says 80 kHz, what is ported and the `_metres` keys;
  the view's switch stays Stations | Journal (the owner's choice).

### AIS's pull requests

1. This design, with its decisions in [`scoping.md`](scoping.md).
2. The spike: `gmsk`, `ais_link`, both demodulations, the test
   modulator, the measure and the owner's decisions.
3. The plugin with the core messages: `plugins/ais.py`, its entities
   and messages, Frequency planned from the band plan, the fake
   rtl_tcp's `ais` device, `--decode ais`, `tools/watch_plugin.py`, the
   band plan's `decoder` entries.
4. Its tab: the grouped table, the journal, the card, the names.
5. Its map: the silhouettes, the colours by type and their contrast.
6. The meteorological and hydrological message on the map (6a), then
   the other binary broadcasts: IMO SN.1/Circ.289's (6b-1, then 6b-2,
   the area notices, routes and environmental sensors, drawn on the
   map), the international ones that the circular gives no broadcast
   table for, FI 0, 11, 16 and 25 (6b-3: FI 16 and 25 read in their
   broadcast form alone, message 8, where a public source or
   AIS-catcher gives one, else named by their DAC and FI in the
   journal; an addressed message's content, message 6's whatever its
   application, is never read), the inland ones, DAC 200, from
   CESNI's ES-RIS (6c-1, the fields of the static data, persons on
   board, bridges, gauges, signal stations, waterway texts and VTT
   1.2's older signal status and EMMA warning; 6c-2, the geographic
   notice drawn on the map, FI 42, the convoy, FI 11, and the control
   message, FI 1), and the regional ones (6d-1, the Saint Lawrence
   Seaway's, the GLA's monitoring of aids to navigation and the
   national texts; 6d-2, the United States Coast Guard's notices,
   linked texts, environmental sites, waterways and locks, and
   Denmark's intended route).
7. The saved journal in NMEA, and the NMEA and JSON local outputs.
8. The suggestion, and the reservation from Start….

### AIS's done when

AIS's step is done when the owner, on the owner's laptop with an
antenna for 2 m, starts AIS from the suggestion and sees the vessels
within reach, with their names and types, in the table and on the
map, coloured and turned to their heading, names one, saves a journal
that an AIS program reads and sees OpenCPN show the ships from the
NMEA output, on the desktop and the iPhone; or the spike's report
closes the step and says why.

## Pagers, the seventh plugin

Designed with the owner on 2026-12-17, one question at a time, after
AIS: the pages that paging networks send to pagers, POCSAG first, the
first plugin of private correspondence
([Private correspondence](#private-correspondence)). It brings what no
plugin needed yet: the private family's defaults, a channel that
follows the VFO, an error-correcting code that noise can satisfy, and
a filter that keeps only the addresses the user names.

### Pagers' decisions (2026-12-17)

Taken with the owner, in this order:

- **The content in the clear**, with the defaults of private
  correspondence decided on 2026-12-03 and nothing more: started from
  Decode alone, never suggested nor started by itself, the results in
  memory unless the user saves them, never on the network, in the log
  or in a problem report, the line on the law, nothing decrypted
  ([Pagers' privacy](#pagers-privacy)). Pages carry medical, fire and
  personal messages: what is decoded is the user's responsibility, as
  decided. Set aside: the content hidden by default behind a setting,
  one press that protects nothing; the addresses alone, never the
  content.
- **Every message, every rate**: numeric, alphanumeric and tone-only
  pages (an address without content), at 512, 1200 and 2400 bauds
  decoded at once, both polarities tried, as transmitters invert them.
  Whether a page is numeric or alphanumeric is read from its function
  bits, which networks use as they please: a setting, Read messages
  as, settles it, Automatic by default (from the content), Numeric or
  Alphanumeric. Set aside: one rate chosen in the settings; the
  alphanumeric pages alone.
- **A plugin named Pagers**, id `pagers`, POCSAG in these pull
  requests, FLEX after them in the same plugin, designed apart, so
  that the user need not know which protocol a channel carries.
  FLEX is Motorola's, its specification (FLEX-93001) not public;
  multimon-ng's `demod_flex.c`, under GPL-3.0-or-later as Debian's
  copyright file gives it, may be ported as AIS-catcher was, its
  header read first. Set aside: a plugin for POCSAG alone, FLEX left a
  candidate; FLEX in these pull requests, which would about double
  them.
- **Two ways to listen, a setting, Listen**: "The VFO", the default, a
  flat channel at the VFO's frequency that follows the VFO, demodulated
  by the plugin's own FM discriminator whatever the VFO's mode, never
  the audio heard, whose NFM de-emphasis of 750 µs and high-pass at
  280 Hz spoil POCSAG's NRZ, at 512 bauds above all; or "Its channel",
  at a setting, Frequency, which the band plan fills until the user
  types one, as APRS's. Start… also offers to reserve the receiver,
  for a receiver given to a pager, and `--decode pagers` starts it, a
  command that the user gives, as "never by itself" names the
  suggestion and Start by itself. The reason: pagers' frequencies are
  mostly national and found by ear, seldom in a band plan. Set aside:
  its channel or the receiver alone, as ISM's and AIS's; its channel or
  the VFO's audio as heard, as APRS's.
- **The band plan's entries, sourced only**, read in their pull
  request: the amateur paging frequency, 439.9875 MHz, which DAPNET's
  transmitters use, where a regional amateur plan names it (IARU
  Region 1's gave it as a national usage, whose deletion was proposed
  in 2013: its current handbook is read again), and the paging bands
  that each region's documents name (in Europe 169.4 to 169.8125 MHz,
  ECC Decision (05)02; in the Americas the FCC's paging channels at
  152, 158, 454 and 459 MHz and 929 to 932 MHz; in Asia-Pacific what
  its sources name), each with `decoder: "pagers"`, which never
  suggests a plugin of the private family and gives Frequency its
  default. What no document names stays out, as 315 MHz did for ISM.
  Set aside: the amateur frequency alone; no entry, Frequency always
  typed.
- **Messages | Addresses, without a map**: the messages first, each
  with its time, address, function, rate, type and content, 1,000
  kept; an entity per address (RIC), with the name that the user gives
  it, as ISM's, its latest message, its count and when it was last
  heard, gone after an hour without a page. A setting, Only these
  addresses, a list of addresses, empty by default for all: the pages
  of the others are dropped as they are decoded, never shown, kept,
  saved or served, which serves a receiver given to the user's own
  pager and the others' privacy. Set aside: the views without the
  filter; the messages alone, without addresses or names.
- **multimon-ng's lines, and JSON beside them**: the saved journal
  holds multimon-ng's lines, which pager programs such as PagerMon and
  BOSWatch read (`POCSAG1200: Address: 1234567  Function: 3  Alpha:
  …`), each led by the common UTC time (`_pagers.txt`); a local output,
  multimon-ng, gives those lines on port 8437, and a second, JSON, an
  object per page on port 8436, beside ISM's 8434 and AIS's 8435; both
  off by default, on 127.0.0.1 alone; never the names given to the
  addresses. Set aside: the JSON output alone; the journal alone.
- **One transmit function, Send a page, greyed**
  ([`outputs-and-transmit.md`](outputs-and-transmit.md), Inventory):
  the POCSAG encoder and the FSK modulator built behind the gate, pure,
  read back by the plugin's own decoder in the tests; its form (the
  address, the function, the text, numeric or alphanumeric, the rate,
  1200 bauds by default, and the frequency, the band plan's amateur
  paging frequency or one typed); the checks of every function (the
  call sign, the licence's bands, the channel within them, an
  identification page that carries the call sign), then the refusal
  at `transmit.request`. Never a DAPNET transmitter, which would need
  the network and an account, and nothing outside the amateur bands,
  not even greyed. Set aside: a DAPNET transmitter greyed beside it;
  the function declared without its encoder, against the decision of
  2026-12-06.
- **A spike first, its rules set before the measure**
  ([Pagers' spike](#pagers-spike)): its risk is less the processor
  than the code, whose correction of two bits a codeword lets noise
  pass for a page.
- **Eight pull requests**, FLEX after them
  ([Pagers' pull requests](#pagers-pull-requests)).

### What Pagers is

- **A plugin, `pagers`, of the private family** (`core.FAMILIES`):
  never suggested, without Start by itself, listed in Decode under the
  heading Private correspondence, which gains its line on the law with
  this first plugin of the family: "Intercepting, using or disclosing
  private correspondence is an offence in many countries." The tab's
  settings repeat it (`Plugin.notes`).
- **The VFO** (Listen's default): a channel of the span at the VFO's
  frequency, filtered from the receiver's samples by the core as
  `ChannelInput` filters any channel, which moves with the VFO as a
  channel moves with Follow's Doppler; the core's change of pull
  request 4. The VFO's mode and filter change nothing: the user
  listens in NFM, or in any mode, while the plugin decodes.
- **Its channel**: at the setting Frequency, waiting while it lies
  outside the span, as APRS's.
- **The channel**: about 20 kHz wide, as POCSAG's deviation is
  ±4.5 kHz, its rate at a whole number of samples per bit at 2400
  bauds; the spike settles both. 17 kHz since the audit
  ([Where Pagers' audit stands](#where-pagers-audit-stands-2026-12-24)).
- **Reserved**, from Start… or `--decode pagers`: the receiver centred
  near Frequency, the channel clear of its DC and of its image, as
  AIS's; it decodes its channel, The VFO needing no reservation, as
  the VFO lies within the span.
- **Its tab's head** says where it decodes, "the VFO, 466.075 MHz" or
  "the 439.9875 MHz channel", and Decode's line and Start… the same,
  with "waits: 439.9875 MHz lies outside the span".

### Pagers' decoding

The building blocks of [Building blocks](#building-blocks), in
`plugins/`, apart from the plugin and tested alone, written from
Recommendation ITU-R M.584-2, Codes and formats for radio paging,
whose Radiopaging Code No. 1 is POCSAG, a public document:

- **2-FSK at 512, 1200 and 2400 bauds**: the channel's FM
  discriminator, flat, its offset followed, and a bit clock per rate,
  each rate's bits decided in both polarities.
- **The batches**: the synchronisation codeword found in each stream
  of bits, a few bits wrong at most, then its 16 codewords, eight
  frames of two; each codeword's BCH(31,21) code and its even parity,
  one or two bits corrected as the spike decides; an address codeword's
  18 bits and its frame's three making the 21 bits of the address
  (RIC), its two function bits (0 to 3); the message codewords that
  follow it, across batches, until an idle codeword or the next
  address.
- **The content**: numeric, four bits a character (digits, space,
  hyphen, brackets, U for urgent); alphanumeric, seven bits a
  character, ITU-T T.50's; tone-only, an address without message
  codewords. Read messages as: Automatic keeps the reading whose
  characters make text, the function bits breaking a tie; Numeric or
  Alphanumeric imposes one.
- **Nothing that was not sent**: the checks that keep noise from
  passing for a page, the number of bits corrected first, are the
  spike's ([Pagers' spike](#pagers-spike)).

### Pagers' results

- **An entity per address**, keyed by its RIC: its name, which the user
  gives in its details, kept with this computer's settings as the
  devices' names are (`devicenames`), never in a problem report, sent to
  every client; its latest page, its function, rate and type, its count
  of pages, which new settings keep and a start begins again, and when
  it was last heard; gone after an hour without a page.
- **A message per page**, the journal's line: its time, address,
  function, rate, type and content; a tone-only page says "tone only".
  1,000 kept, the core's default.
- **Its views**: Messages | Addresses, the messages first; on one view
  the same two. No map: a page's content may hold a place, never a
  position that the plugin reads.
- **Only these addresses**: addresses from 0 to 2,097,151, separated by
  commas, a range written with a hyphen; empty, every address. A page
  to another address is dropped where it is decoded: no message, no
  entity, no journal line, no output.

### Pagers' saved journal and outputs

- **The saved journal** ([Saved journals](#saved-journals)): multimon-ng's
  lines, `POCSAG1200: Address: 1234567  Function: 3  Alpha:   …`, each
  led by the common UTC head, `2026-12-17_14-30-00Z_pagers.txt`, so
  that pager programs read them once the head is cut.
- **A local output, multimon-ng** ([Local outputs](#local-outputs)):
  the same lines without the head, over TCP on 127.0.0.1, port 8437 by
  default, as pager programs read multimon-ng's output; off by
  default; what clients send discarded.
- **A local output, JSON**: an object per page and per line, its time
  inside, `protocol`, `rate`, `address`, `function`, `type` and
  `message`, on port 8436 by default; off by default.
- Neither ever holds the names given to the addresses, nor the pages
  that Only these addresses drops.

### Pagers' band plan

- **`decoder: "pagers"`** on the entries that the band plan's pull
  request reads in primary documents
  ([Pagers' decisions](#pagers-decisions-2026-12-17)), each source
  named in [`band-plan.md`](band-plan.md), names written for Radiolack,
  no operator or network named.
- **Frequency planned**, for "Its channel": the lowest known frequency
  that names the plugin, else the centre of the lowest band that does,
  as for every plugin.
- **Never suggested**: `suggestions.js` leaves the private family out,
  whatever the plan says.

### Pagers' privacy

- **The private family's defaults**
  ([Private correspondence](#private-correspondence)): started from
  Decode or `--decode` alone, never suggested nor started by itself;
  the line on the law in Decode and in the tab's settings.
- **In memory unless saved**: the messages and entities stay in the
  plugin's memory and go only to Radiolack's own clients; the saved
  journal and the local outputs, on 127.0.0.1 alone, are the user's to
  turn on, each off by default.
- **Never in the log or a problem report**: the plugin logs neither an
  address nor a content, its errors neither; the names given to the
  addresses stay out of the report as the devices' names do.
- **Only these addresses** keeps what the user does not ask for out of
  every view, file and output.
- **Nothing encrypted is decrypted**: a page whose sender encrypted its
  content shows as the characters received, and no setting takes a key.

### Sending a page, greyed

- **Declared** (`Plugin.transmit`): Send a page, "A page to a pager on
  the amateur paging frequency", in the Transmit section of Pagers'
  settings, greyed with its note and Why?'s card, as every transmit
  function ([`outputs-and-transmit.md`](outputs-and-transmit.md), The
  interface).
- **Behind the gate, pure**: the POCSAG encoder, the preamble of 576
  bits, the batches, the address and message codewords with their BCH
  code and parity, idle codewords to fill; then 2-FSK of ±4.5 kHz, the
  NRZ bits through FM without pre-emphasis (`modulate.fm`), as I/Q at
  the device's rate and an offset.
- **Its settings**, never changed nor saved while the gate is shut,
  their defaults generic: Address (none), Function (0), Message
  (empty), Rate (1200 bauds), Frequency (the band plan's amateur paging
  frequency, else empty).
- **Its checks**, `transmit.check`'s: the call sign, the function's
  switch, the frequency's channel within the licence's bands among the
  band plan's amateur bands, and identification, the call sign sent in
  an alphanumeric page with each transmission; then `transmit.request`,
  which refuses, counts and logs at most once a minute, never the
  page's content.
- **The tests read it back**: the modulator's I/Q through the plugin's
  channel and decoder, into a collecting sink, never through the seam
  or the keying point.

### Pagers' limits

- POCSAG alone until FLEX's design; no ERMES, Golay (GSC) or two-way
  paging.
- One channel per radio.
- Transmitting only as greyed: Send a page on the amateur bands, never
  a page outside them, never a DAPNET transmitter, nothing enabled.
- No database of addresses or networks, no lookup online, no feeding.
- Nothing encrypted is decrypted.
- A modulator for the simulated band: only the tests make pages.

### Pagers' tests

- **A modulator written for the tests** (`tests/pocsag_modulator.py`),
  importing NumPy alone, written from ITU-R M.584-2 apart from the
  plugin's code: fictitious addresses and made-up content, numeric,
  alphanumeric and tone-only; the BCH code bit after bit, by the
  generator polynomial's division, apart from the decoder's tables;
  the preamble, batches and idle codewords; 2-FSK of ±4.5 kHz at each
  rate, in both polarities, a carrier offset up to 2.5 kHz, a clock a
  little off, noise at a C/N in 12.5 kHz; a channel or a receiver's
  samples.
- **The blocks alone**: the code's correction and its refusals, the
  batches, each type's content, both polarities and the three rates.
- **End to end**: a device of the fake rtl_tcp program, `pagers`,
  serving fictitious pages at each rate around 439.9875 MHz while its
  band holds them; `--decode pagers`, The VFO, its channel and its
  reservation, a radio's own process too; Only these addresses; the
  journal and both outputs read back; nothing in the log.
- **The views** in Node and in the three browsers.
- **Send a page** read back through the decoder, into a collecting
  sink; the gate's tests unchanged.

### Pagers' spike

The first pull request after this design: the POCSAG blocks, the test
modulator and `tools/measure_plugins.py --plugin pagers`, on the
owner's laptop, roamer, on the modulator's pages at the three rates,
in both polarities, up to 2.5 kHz off. Its rules, set with the owner
on 2026-12-17 before the measure:

| Question | Passes when | If it fails |
| --- | --- | --- |
| Does Python hold it? | Back to back, under 10% of one core, the three rates and both polarities at once, the channel's filter from 2.4 MS/s included. | The blocks are vectorised further, twice at most; then the owner chooses between a compiled part, as DRM's, and less demanding rules. |
| Does it find the pages? | At least 95% of the pages at 12 dB of C/N in 12.5 kHz at each rate, up to 2.5 kHz off, the curve from 6 to 20 dB reported. | The demodulation is reworked within the spike, twice at most; then the owner decides. |
| Does it decode anything that was not sent? | No page passes that the modulator did not send, over the whole measure and an hour of noise alone; the bits corrected a codeword, 0, 1 or 2, the most that this rule allows. | The checks are tightened until none passes. |

### Pagers' spike's result (2026-12-17)

Measured on the owner's laptop, roamer, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin pagers` at its defaults, in ten
minutes, the computer otherwise idle (a load of about 1): three runs,
each sending 40 pages at each C/N from 6 to 20 dB at each rate, one to
four a transmission, in both polarities, and 60 s of a busy channel,
then an hour of noise alone. The blocks are
`src/radiolack/plugins/pocsag.py`; the modulator,
`tests/pocsag_modulator.py`, sends numeric, alphanumeric and tone-only
pages to fictitious addresses, each carrier up to 2.5 kHz and each
clock up to 50 ppm off.

- **Processor time**: 6.3% of one core with a bit corrected, back to
  back, the three rates and both polarities at once, the core's channel
  filter from 2.4 MS/s included, 4.1% of it: within the rule's 10%. The
  bits corrected hardly change it, 6.6% without, 6.2% with two.
- **Pages found**: with a bit corrected, 100% at 12 dB at each rate,
  and already at 6 dB at 512 and 1200 bauds; 2400 bauds reaches 95% at
  7.4 dB, 84.2% at 6 dB. Two bits find 99.2% at 6 dB at 2400 bauds;
  none, 33.3% at 6 dB and 88.3% at 8 dB. On the busy channel, all of
  the 214 pages that ended within it, in each configuration, without a
  rule.
- **Nothing that was not sent**: none of the 2,722 pages returned with
  a bit corrected, nor of the 2,638 without or the 2,740 with two, none
  twice. Over an hour of noise alone, the search found 98
  synchronisation codewords, which neither a preamble nor the next
  batch's codeword confirmed: no transmission opened.
- **The owner's choice**: the third rule keeps two bits corrected, the
  most that passes it; the owner chose one (2026-12-17), for a margin on
  the air that the measure does not simulate. With one bit, a codeword
  received four bits wrong, by a burst or a fade, is never taken for
  another, and a random word passes for a codeword one time in 62
  rather than about one in four, should a transmission be opened
  wrongly. The cost: 84% rather than 99% of the pages at 2400 bauds at
  6 dB, the same from 8 dB. `pocsag.CORRECTIONS` is the receiver's.
- **A fault found by the measure, fixed**: a first measure returned
  three pages that were not sent with two bits corrected, none with one
  or none: tone-only pages at 1200 bauds, each from a transmission that
  the 1200-baud receiver had opened without a preamble inside one at
  2400 bauds, three of about 345 such transmissions. A bit at 1200
  bauds sums two at 2400, and where they differ, the sum is near zero
  and the noise decides it: without noise, a transmission at 2400 bauds
  comes within five or six bits of the synchronisation codeword in many
  places, and its codewords there come back a 1200-baud batch later,
  which confirmed it. A codeword found alone now opens no transmission
  while another rate follows one (`others_follow`), as a channel
  carries one at a time; the same measure then returned none.
- **Where the time goes**: the core's channel filter, two thirds of it;
  then the search for the synchronisation codeword at every sample, at
  each rate and in both polarities.

### Where Pagers stands (2026-12-17)

- Pull request 2, the spike, brought `pocsag`, a bit corrected by the
  owner's choice, the test modulator and the measure
  ([Pagers' spike's result](#pagers-spikes-result-2026-12-17)).
- Pull request 3, the plugin: `plugins/pagers.py`, in `PLUGINS` and
  `--decode pagers`, of the private family; its channel of the span,
  20 kHz at 38.4 kS/s, 17 kHz since the audit, at its Frequency,
  planned, which no band plan
  names until pull request 5: it waits, "its channel's frequency is not
  set", until one is typed, and `--decode pagers` reserves with the
  Frequency saved, or says that none is. Reserved, the receiver is
  centred 256 kHz above the channel at the first of AIS's rates that it
  takes, 1.024 MS/s on an RTL-SDR (`RESERVED_RATES_HZ`), the channel's
  width within 65% of its half band, as AIS's 80 kHz.
- Read messages as, Automatic by default, reads a message's words both
  ways and keeps the reading whose characters make text: the
  alphanumeric one when every character is printable ASCII, a line feed
  or a carriage return; the numeric one when its characters are digits,
  spaces, hyphens and a U only first, its brackets and the codes that
  networks leave unassigned counting against it. Where both or neither
  do, the function decides, 0 numeric and the others alphanumeric. On
  the modulator's pages, this rule read 99 to 100% of them right with
  the usual functions; a numeric reading that took the brackets too
  read only 81% of the alphanumeric pages sent with function 0, hence
  their leaving out. The ties left are short pages with an unusual
  function. An alphanumeric message's control characters show by their
  names, `<CR><LF>`, so that a page stays one line.
- Only these addresses, a setting of type `text`, is the first that the
  pane shows as a field of its own: its plugin checks it, keeps it
  written alike, `1000003, 1000010-1000020`, and refuses anything else,
  naming the part it could not read. The core's `Setting.hint`, the
  protocol's `hint`, shows "Every address" in the field while empty, a
  number's or a text's, never a planned frequency's, which shows the
  band plan's. A page to another address gives no message nor entity:
  no journal line and no output will hold it either.
- An entity per address, keyed by its decimal address, with its latest
  page's function, rate ("1200 bauds", text, so that the table writes
  no thousands separator), type and message, and its count of pages,
  gone after an hour. A message per page, "1000003, function 3, 1200
  bauds, alphanumeric: TEST PAGE", "…: tone only", or "…, numeric,
  empty" for a message without characters. The table and journal were
  the shared ones until pull request 6.
- The line on the law: `pagers.LAW`, under the settings' heading
  Private correspondence (`Plugin.notes`), and `plugins.js`'s
  `PRIVATE_LAW`, under Decode's heading of the family, the same text,
  which `tests/test_pagers.py` compares.
- Pull request 4, Listen: "The VFO", its default, or "Its channel" at
  its Frequency. The core's input `vfo`, the VFO's channel
  (`Plugin.vfo_channel`): the same width and rate, filtered from
  the receiver's samples, the filter made once and shifted to the VFO
  at each block, so that changing the VFO's mode, filter or squelch, or
  moving it by up to 1 kHz, neither stops nor restarts the decoding, and
  the user hears the channel while it decodes; further, it is another
  channel, on which the decoding begins again
  ([Where Pagers' audit stands](#where-pagers-audit-stands-2026-12-24)).
  It waits while the VFO's channel lies
  outside the span ("the VFO's channel, 466.075 MHz, lies outside
  the span"); the Decode menu's line and the pane's head say "The VFO's
  channel", and its state gives no `frequency_hz`. Start… still offers
  the receiver reserved, tuned for its channel at its Frequency, or
  says that none is set: reserved, by Start… or `--decode pagers`,
  Listen goes to "Its channel", which it decodes while it holds the
  receiver, "The VFO" refused meanwhile ("Pagers decodes its channel
  while it holds the receiver: release it first"); released, it keeps
  "Its channel" until the user chooses again.
- Pull request 5, the band plan's entries, read on 2026-12-17: the
  design's sources did not all say what it expected. IARU Region 1's
  VHF Handbook 10.03 names 439.9875 MHz, "POCSAG (Paging)", among the
  430 MHz band's national usages, a known frequency in Europe's and
  France's plans; Regions 2 and 3's plans name no paging. ECC Decision
  (05)02 leaves the existing paging systems out of its plan for 169.4
  to 169.8125 MHz, letting them remain while their licences run, and
  ERMES's designation was withdrawn: no entry there. The FCC's paging
  channels are 22.531's, 20 kHz wide: 152.24, 152.84, 158.10 and
  158.70 MHz, and 931.0125 to 931.9875 MHz, a segment of 931 to
  932 MHz, with 90.494's five shared channels at 929 MHz; 454 and
  459 MHz are not paging's there, and the 32 channels at 35 and 43 MHz
  stay out ([band-plan.md](band-plan.md), Americas, Left out). Neither
  document names a format. Frequency's default is then 439.9875 MHz in
  Europe and France, 152.240 MHz in the Americas, and none in
  Asia-Pacific. The entries give the Frequency alone: the suggestion
  leaves the private family out.
- Pull request 6, the tab: Messages | Addresses, a switch at the head
  of the results, Messages first, the journal under the name that the
  core's `Plugin.journal_name` gives it, the protocol's `journal_name`;
  views that begin with the journal, `("journal", "table")`, show one
  at a time, never beside a map (the core refuses a map with them).
  Addresses is the shared table, an address a row; a press on its row
  opens its card, whose Name the user gives, as the ISM sensors', keyed
  by the address (`NAME_KEY_FIELD`), the name shown in the first column
  in place of the number, in every interface, the engine keeping the
  names. A name never leaves the interfaces: no journal line nor output
  will hold one.
- Pull request 7, the saved journal and the local outputs, as
  multimon-ng's `pocsag.c` prints them, read on 2026-12-17 at its
  commit 0d0fdba (2026-09-21, after its tag 1.6.2), whose header says
  GPL-2.0-or-later; its line format alone is matched, none of its code
  or comments taken:
  `POCSAG1200: Address: 1000003  Function: 3  Alpha:   …`, the address
  right-aligned on seven characters, `Numeric: ` after two spaces for a
  numeric message, `Alpha:   ` for an alphanumeric one, and a single
  space after the function for a tone-only page; its control characters
  by the names that multimon-ng writes too, `<CR>`, `<LF>`. The journal,
  `journal="multimon-ng"`, has the common head (`_pagers.txt`); the
  multimon-ng output, named `multimonng`, the core's names being letters
  and digits alone, gives the lines on 8437; the JSON output, an object
  per page, `time`, `protocol`, `rate` in bauds, `address`, `function`,
  `type` and `message`, on 8436. A page that Only these addresses
  drops reaches neither. multimon-ng's Skyper reading, its certainty and
  its `<LOST SYNC>` are left out: Radiolack returns only whole pages.
- Pull request 8, Send a page, greyed (`plugins/pagersend.py`): the
  encoder writes M.584-2's preamble and batches, each address codeword
  in the first free codeword of its frame, as the test modulator does,
  whose codewords the tests compare; an alphanumeric message ends with
  End of Transmission, a numeric one with spaces, an empty one makes a
  tone-only page; 80 characters at most. The identification page is an
  alphanumeric page with function 3 to the same address, carrying the
  call sign, in the same transmission, so that whoever reads the page
  reads who sent it. The frequency is the one typed, else the band
  plan's pagers frequency where it lies within an amateur band:
  439.9875 MHz in Europe and France, none in the Americas, whose
  paging channels are not amateur, nor in Asia-Pacific. The channel
  checked against the licence's bands is the shift plus half the rate
  on each side. Past its own checks, `send` hands the bits to
  `transmit.request`, origin `page`, which refuses and logs "the
  pagers' Send a page" at most once a minute, never the address nor
  the text. Its I/Q is read back through the plugin's channel and
  decoder at the three rates.
- The fake rtl_tcp's `pagers` device serves four pages at 439.9875 MHz,
  at 1200 bauds, 512 bauds inverted and 2400 bauds with a tone-only page
  before an alphanumeric one, round and round every 5.8 s
  (`pocsag_modulator.Pagers`); `tools/watch_plugin.py PORT pagers`
  prints the addresses.

### Pagers' pull requests

1. This design, with its decisions in [`scoping.md`](scoping.md).
2. The spike: the POCSAG blocks, the test modulator, the measure and
   the owner's decisions.
3. The plugin: `plugins/pagers.py`, the private family's line on the
   law, Its channel at Frequency, the reservation from Start…, Read
   messages as, Only these addresses, an entity per address and a
   message per page, `--decode pagers`, the fake rtl_tcp's `pagers`
   device, `tools/watch_plugin.py`.
4. Listen's "The VFO": the core's channel that follows the VFO.
5. The band plan's entries, read in their sources.
6. Its tab: Messages | Addresses, the names.
7. The saved journal in multimon-ng's lines, and the multimon-ng and
   JSON local outputs.
8. Send a page, greyed.

FLEX follows, designed apart with the owner ([FLEX in Pagers](#flex-in-pagers-decided-2026-12-18)).

### Pagers' done when

Pagers' step is done when the owner, on the owner's laptop with an
antenna for the band, starts Pagers from Decode with the VFO on a
paging frequency within reach, the owner's choice, sees its pages in
Messages with their addresses, names an address and sees the name in
Addresses, keeps one address with Only these addresses, saves a
journal whose lines a pager program reads and reads the JSON output,
on the desktop and the iPhone; or the spike's report closes the step
and says why.

### FLEX in Pagers (decided 2026-12-18)

Designed with the owner one question at a time on 2026-12-18, after
Pagers' eight pull requests.

- **Without a FLEX signal known to be in reach**: the owner does not
  know whether FLEX transmitters can be heard where the owner listens,
  and wants FLEX anyway. Its test transmitter therefore carries the
  whole validation; the acceptance on the owner's laptop may check only
  the interface unless a FLEX signal turns up. How to tell one on the
  waterfall: bursts on a steady 1.875 s rhythm (a frame), often
  simulcast, four tones in 4-FSK, where Pagers finds no POCSAG.
- **Ported from multimon-ng's `demod_flex.c`**, at its commit 1885e75
  (2026-09-27), whose header gives GPL-3.0-or-later, adapted from GNU
  Radio's decoder: its structure (the synchronisation, the frame
  information word, the BCH code, 4-FSK's symbols, the phases'
  deinterleaving, the messages and their fragments), named in the
  module's docstring and in `packaging/copyright`, as AIS-catcher's
  coherent demodulation was. FLEX's specification, Motorola's, is not
  public. The test transmitter is written apart, from public
  descriptions, so that it does not share the port's mistakes. Set
  aside: public sources alone, whose gaps nothing would catch without
  a real signal; GNU Radio's older decoder.
- **Every mode, by itself**: 1600 bit/s in 2-FSK, 3200 bit/s in 2-FSK
  or 4-FSK and 6400 bit/s in 4-FSK, which each frame's
  synchronisation names, every phase, A to D, read; on Pagers' channel,
  20 kHz at 38.4 kS/s, 17 kHz since Pagers' audit, POCSAG and FLEX
  searched at once, no setting.
  Set aside: 2-FSK alone; 1600 bit/s alone.
- **The same tab**: Messages | Addresses unchanged, a field Protocol,
  POCSAG or FLEX, and FLEX's mode, such as 3200/4. A message split
  across frames is shown once whole, as POCSAG's pages are; a group
  message is one line naming its capcodes, each counted in Addresses;
  a binary message in hexadecimal; Only these addresses holds for both
  protocols. Any change to the interface's look is shown to the owner
  as mock-ups first. Set aside: a view per protocol; binary messages
  left out.
- **The same journal and outputs**: FLEX's messages in multimon-ng's
  own FLEX lines (`FLEX|time|1600/2/K/A|frame|capcode|ALN|message`),
  which pager programs read, in the saved journal and on the
  multimon-ng output, port 8437; on the JSON output, port 8436,
  `"protocol": "FLEX"` with the mode, phase and frame. No new port.
  Set aside: FLEX in JSON alone; ports of FLEX's own.
- **The spike's rules**, set before the measure: POCSAG and FLEX
  searched together under 10% of a core, the core's channel filter
  included; 95% of the messages read whole at 12 dB of C/N in 12.5 kHz
  in 1600/2 and 3200/2, and at 18 dB in 3200/4 and 6400/4, 4-FSK
  needing about 6 dB more; nothing that was not sent, over the measure
  and an hour of noise. Set aside: 12 dB for every mode; no rule.
- **Nothing sent in FLEX**: Send a page stays POCSAG's, as the amateur
  pager networks send POCSAG.
- **The private family's rules unchanged**: nothing decrypted, nothing
  logged, nothing on the network.

### FLEX's pull requests

1. This design, with its decisions in [`scoping.md`](scoping.md).
2. The spike: the blocks ported from `demod_flex.c`, the FLEX test
   transmitter written apart (the four modes, noise, a carrier offset
   and a clock a little off), and `tools/measure_plugins.py`'s measure,
   its rules set with the owner before it.
3. FLEX in Pagers' decoder; the fake rtl_tcp's `pagers` device sending
   FLEX too.
4. The Protocol field in the views, mock-ups first.
5. FLEX's lines in the saved journal and the local outputs.

### FLEX's done when

FLEX's step is done when the test transmitter's messages of every mode
are read whole through Pagers' channel, end to end, and the owner, on
the owner's laptop, sees the interface's Protocol field and FLEX's
lines from the fake rtl_tcp's device in the journal and outputs; or,
should a FLEX signal be in reach, its messages in Messages.

### FLEX's spike's result (2026-12-18)

Measured on the owner's laptop, roamer, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin flex` at its defaults, in about
eleven minutes, at a load of about 1.2: three runs, each sending 30
messages at each C/N from 6 to 24 dB in each mode, in both polarities,
and 60 s of a busy channel, then an hour of noise alone. The blocks are
`src/radiolack/plugins/flex.py`, ported from `demod_flex.c`; the test
transmitter, `tests/flex_modulator.py`, written apart from ITU-R
M.584-2's Annex 2, TI's SPRA193, McCulley's thesis and US patent
6,396,411, sends alphanumeric, numeric, short, tone-only and binary
messages, some in fragments and some to groups, to fictitious capcodes,
each carrier up to 2.5 kHz and each clock up to 50 ppm off. The rate
words, which no public document gives, are the port's in both.

- **Processor time**: 8.5% of one core, back to back, POCSAG's and
  FLEX's receivers together, the core's channel filter from 2.4 MS/s
  included, 4.2% of it, and POCSAG's 3.0%: within the rule's 10%. FLEX
  takes about 1.3%; the bits corrected do not change it. A first
  measure, while another session's browser tests loaded the laptop to
  about 5, gave 12%: the figure holds on an otherwise idle computer.
- **Messages found**: with a bit corrected, 100% at 12 dB in 2-FSK and
  at 18 dB in 4-FSK, and already at 12 dB in every mode; 95% reached
  at 6 dB or below at 1600 bit/s, 7.4 dB at 3200 bit/s in 2-FSK, 9.6 dB
  at 3200 bit/s in 4-FSK and 9.7 dB at 6400 bit/s, 4-FSK needing about
  3 dB more. Two bits find 95% 1 to 2 dB lower in 4-FSK; none, about
  2 dB higher. On the busy channel, all of the 445 messages that ended
  within it, in each configuration.
- **Nothing that was not sent**: none of the 3,519 messages returned
  with a bit corrected, nor of the 3,286 without; four of the 3,628
  with two, at 3200 bit/s in 4-FSK, each a codeword four bits wrong
  taken for another. Over an hour of noise alone, the search found 318
  markers, none whose Frame Information Word passed. The third rule
  keeps a bit corrected, the most that passes it, as POCSAG's
  `CORRECTIONS`, which `flex.CORRECTIONS` follows.
- **A group's message to some of its capcodes**: once in each of the
  configurations that pass, a group's message came back whole to two of
  its three capcodes, the short instruction to the third lost. The
  decoder returns it so, its text being the one sent; the measure counts
  it apart, neither found nor not sent.
- **A fault found by the tests, fixed**: with small blocks, the search
  chose a frame's timing among those that had arrived, before the best
  one came, and the frame's information word then failed; it now waits
  for a bit's timings beyond the first that passes.
- **Where the time goes**: the core's channel filter, half of it, then
  POCSAG's search; FLEX's search for its marker at every sample, in
  both polarities, is the rest.

### Where FLEX stands (2026-12-18)

- Pull request 2, the spike, brought `flex`, the FLEX test transmitter
  and the measure ([FLEX's spike's result](#flexs-spikes-result-2026-12-18)).
- Pull request 3, FLEX in Pagers' decoder: `PagersDecoder` runs
  `flex.Receiver` beside POCSAG's on the same channel, a bit corrected a
  codeword, as the spike kept. A FLEX message gives a message on the
  fields that POCSAG's pages give, its capcodes as its address, "FLEX"
  and its mode, multimon-ng's "3200/4", as its rate, without a function,
  so that the views' look waits for pull request 4's mock-ups; its type
  from its vector: alphanumeric, its control characters by their names
  as POCSAG's; numeric; a short message's three digits as numeric and a
  tone alone as tone only; binary, its words in hexadecimal. A group's
  message is one message naming its capcodes. Each capcode is an entity
  keyed and named "FLEX 1200001" (`flex_key`), so that a POCSAG address
  of the same number, another pager, keeps its own row and name. Only
  these addresses holds for both, a group's message kept for its
  capcodes listed alone. FLEX's messages give neither a journal line nor
  a frame until pull request 5. The fake rtl_tcp's `pagers` device
  sends FLEX's round after POCSAG's (`tests/fakes.py`'s `Turns`): an
  alphanumeric message at 1600 bit/s, a numeric one at 3200 bit/s in
  phase C, inverted, a group's message to three capcodes at 6400 bit/s,
  a short message and a tone at 3200 bit/s in 4-FSK, and a message in
  two fragments, inverted (`flex_modulator.Pagers`).
- Pull request 4, the Protocol field, from the owner's choice among
  three mock-ups on 2026-12-18 (a Protocol column beside Rate, the
  columns' order kept, or one column): one field, `protocol`, the
  protocol and its rate or mode, "POCSAG 1200" or "FLEX 3200/4"
  (`pagers.protocol`), in place of the rate, in Messages' lines,
  "1000003, POCSAG 1200, function 3, alphanumeric: TEST PAGE", and in
  Addresses' table, whose columns come Address, Protocol, Function,
  Type, Pages, Seen and Message, last as the widest, so that the narrow
  ones show in the pane's default width (after the address since Pagers'
  audit, [Where Pagers' audit stands](#where-pagers-audit-stands-2026-12-24)). A table without groups takes
  its columns' order from `plugins.js`'s `PLAIN_VALUES`, where the
  pagers' keys join ADS-B's and APRS's, and a column that `AFTER_SEEN`
  names comes after Seen (`seenAt`). The ISM sensors' `protocol`,
  ordered by their groups' `VALUES`, keeps its place.
- Pull request 5, FLEX's lines: the saved journal and the multimon-ng
  output write a FLEX message as multimon-ng's FLEX decoder prints it by
  default (`flex_multimon_lines`), its own time in UTC to the second
  inside the line, as the design wrote: an alphanumeric message on
  multimon-ng's newer line, `FLEX|time|1600/2/K/A|00.005|001200001|ALN|TEXT`,
  a group's capcodes one after another, separated by spaces; a numeric,
  short, tone or binary message on the older line that multimon-ng keeps
  for them, `FLEX: time 1600/2/A 00.005 [001200002] NUM 0123`, `TON` or
  `UNK`, a line per capcode. Three differences: the message coming
  whole, the fragment flag is always `K`; a group's line names its
  capcodes alone, without the temporary address that multimon-ng prints
  first; and a binary message's words are on six hexadecimal digits, the
  21 bits that each carries, where multimon-ng writes eight. A binary
  message sent in fragments gives a line for each, the header that
  numbers them not being read.
  The JSON output gives an object per message, `"protocol": "FLEX"`,
  with its `mode`, `phase`, `cycle`, `frame`, `capcodes`, `type` and
  `message` (`flex_json_line`). Only these addresses holds there too:
  a group's line names its capcodes kept alone.

### Where Pagers' audit stands (2026-12-24)

The plugin's audit found eighteen points in POCSAG and FLEX. Fixed so
far, each measured on the test modulators' transmissions:

- **Samples lost** (PAGERS-01). Neither code tells them: read a bit
  late, half a POCSAG message's codewords still pass, and nine addresses
  in ten, and two of the radio's blocks are five whole codewords at 2400
  bauds. A loss of up to a second within a transmission gave a wrong page
  8 to 10 times in a hundred, most often to an address never sent, and
  within a FLEX frame a wrong message one time in four. `PagersDecoder`
  now tells both
  receivers of it (`Receiver.restart`), as `Block.lost_s` says
  ([Lost samples](#lost-samples-2026-12-24)), or, on a recording, as a
  block's time that its samples do not fill, half a sample at least
  (`HOLE_S`). They give the pages that had arrived whole, a FLEX frame's
  by its blocks, drop the page being read, and find the next ones by
  their synchronisation. A FLEX group's instructions, which name their
  message's frame, are kept, and so are the messages that wait for a
  fragment, unless a frame or more is missing: the fragments' numbers go
  round by three. Of 3,800 losses up to 12 ms into the block that told
  them, none gave a wrong page. Of 1,980 anywhere in that block, as a
  SoapySDR device's overflow may lie, three did, all at 2400 bauds and
  aimed at a transmission's first synchronisation.
- **The VFO moved to another channel** (PAGERS-02). A FLEX network's
  channels send their frames at the same time: a message begun on one
  went on with another's, and a group announced on one took the other's
  message. Further than 1 kHz (`MOVED_HZ`) from where the receivers
  began, they are made again, what had arrived whole given first. Up to
  there, nothing was lost nor wrong at any rate and mode; FLEX in four
  levels lost messages from 1.25 kHz on and gave wrong ones from
  1.5 kHz, and POCSAG gave wrong ones from 4.25 kHz.
- **A setting changed** (PAGERS-09), Only these addresses or Read
  messages as, made the decoder again and lost the page, the fragments
  and the groups being received, which no setting changes: the next
  decoder takes the receivers from the one before it (`carry`).
- **What Only these addresses leaves on the screen** (PAGERS-13). It
  dropped the others' pages as they were decoded, but those received
  before stayed shown, and went to any device that opened the tab, up to
  a thousand messages. As the owner decided on 2026-12-25, new settings
  now take them away at once, addresses and counts included, from every
  interface, whether the plugin runs, waits or stopped by itself
  (`Plugin.still_shown`, `Results.withdraw`, the results sent again with
  `reset`); a group's FLEX message keeps the capcodes that remain. A
  filter widened or emptied takes nothing away. A saved journal's file
  keeps what it holds, as do the programs that read the outputs.
- **FLEX's empty messages and checksums** (PAGERS-03, PAGERS-05). A vector that gives an alphanumeric message
  no word stopped the plugin (IndexError), and an idle block's words, all
  0 and all 1, both valid codewords, read as one after a loss. Such a
  page is left out, and the checksum that ITU-R M.584-2 gives the Block
  Information Word and every vector (Annex 2, 1.4.1), which an idle word
  fails, is checked. The FLEX test transmitter now fills its idle blocks
  with the reversals that the Recommendation gives them.
- **A FLEX message's own check** (PAGERS-05). TI's SPRA193 gives an
  alphanumeric or secure message's fragment a check of 10 bits (2.4.1,
  2.5.1) and a numeric message one of 6 bits (2.2.2), which multimon-ng
  does not read. A message whose check fails, though its codewords pass,
  is dropped whole, as the owner decided on 2026-12-25
  (`flex.message_ok`). SPRA193 gives no worked example. The sample
  frames of Tinyflex (github.com/Theldus/tinyflex, public domain, commit
  e0496db6), an encoder that cites FLEX's own specification, give four,
  two of them numeric: all pass, and a test holds them. The first
  reading of the numeric check, without the fold of its sum's two
  highest bits, fails both. **Not validated on a real signal**: only
  encoders have sent such checks. Were they misread, real messages would
  go without a word: those dropped are counted since the plugin's start,
  of those checked, apart from ordinary losses (`PagersDecoder.dropped`),
  never logged, and the tab says so under its head, "FLEX: 3 of 44
  messages dropped, their check failed", in amber beyond half
  (`plugins.js`'s `droppedLine`), nothing while there is none: the
  owner's choice on 2026-12-25, between two mock-ups, over the head's
  own words. The count takes every capcode's, whatever Only these
  addresses keeps, as it tells of the reading, and goes with the results
  (`Output.dropped`, `plugin_results`' `dropped`) rather than with the
  plugins state, which every interface gets, whichever tab it shows. On 284 frames each
  cut by a loss, a carrier's jump and the VFO moved, the receiver told
  of none of them, 8 numeric messages come wrong instead of 271 and 10
  alphanumeric ones instead of 68; none of 3,051 sent whole is dropped.
  A binary message has a check of 12 bits too (2.3.1), which Radiolack
  does not read: such messages stay as they were, 222 wrong on the same
  frames.
- **FLEX's groups** (PAGERS-06). Sixteen temporary addresses serve every
  group: kept by address alone, as multimon-ng does, two groups announced
  for two frames became one, and a message sent in another frame took
  their place. They are kept by address and frame.
- **Bounds** (PAGERS-08 and PAGERS-18). The counts kept every address of
  the hour, copied at each page, 103 ms of work for a block of 33 ms at
  254,000 addresses: they keep as many as the results (`ENTITIES_MAX`),
  the address heard longest ago leaving first. A message beyond 2,000
  codewords (`MESSAGE_WORDS_MAX`), 28 s at 2400 bauds, is dropped, its
  transmitter no longer stopping.
- **A page's time**, in the saved journal and the JSON output, came one
  block late, 33 ms, or 100 ms from a recording, `Block.time_s` being
  that of a block's last sample: it is now the signal's, to a
  millisecond.
- **An Airspy's rates** (PAGERS-14). `RESERVED_RATES_HZ` ended at
  2.4 MS/s, so that an Airspy R2, 2.5 MS/s at its lowest, and an Airspy
  Mini, 3 MS/s, were refused: 2.5, 3 and 6 MS/s follow, in the ISM
  sensors' too, each of which brings the channel to its rate exactly.
- **A rate that does not suit** (PAGERS-18). At a sample rate typed that
  does not bring its channel to its rate exactly, a plugin said "it takes
  38.4 kS/s to 38.4 kS/s: its input comes at 38.2653 kS/s". It now says
  what to change (`core.rate_waits`): "its channel needs 38.4 kS/s:
  choose another sample rate than 2.34568 MS/s".
- **The addresses left out** (PAGERS-12). `flex.phase_pages` reads
  FLEX's short addresses, and the temporary ones of its groups, alone:
  not the long addresses, of two words, nor the network and information
  service ones (ITU-R M.584-2, Annex 2, 1.4.2.3), as multimon-ng for the
  long ones. A message to one of them goes without a word, neither shown
  nor counted, on a channel that is plainly active. The owner chose on
  2026-12-25 to say so in README.md rather than to decode them, as no
  real signal is at hand to check their decoding on.
- **Long messages** (PAGERS-11), on the same mock-ups. A line of a
  journal keeps its spaces and cuts a word too long for it, every
  plugin's: a long page went out of the pane. In Addresses, the message
  comes right after its address, in the place that the other columns
  leave, 110 px at least, 180 px on one view, where the others scroll,
  and ends with an ellipsis; last, it was out of sight on a phone. The
  address's card shows it whole, across it (`isLongText`,
  `cardDetails`). FT8's message, short, stays last, after Seen.
- **The view of each tab** (PAGERS-16). One choice served every tab: the
  pagers' opened on Addresses after a tab whose table showed, and on a
  phone APRS's opened on its journal after the pagers' Messages. Each
  plugin now keeps the view chosen in its tab, its first until one is.
- **FLEX's measure** counts the pages that POCSAG's receiver returns on
  its scenes, which send none.
- **A page that fills its last batch** (PAGERS-04). Some transmitters,
  UniPager among them by its source, send no idle codeword after it:
  with nothing to end it, the page was dropped at any level, about one
  length in sixteen of a page sent alone. The transmission's clean end
  now ends it too, as the owner decided on 2026-12-25 (`_Rate.stops`):
  every word right up to the batch's sixteenth, the next synchronisation
  codeword missing, and the channel's power a quarter of the batch's at
  least (`END_LEVEL`) and steady to the last bits, then under half
  within four bits (`END_RAMP_BITS`) and for the rest of that codeword's
  time. A fade within a longer page still drops it, as do samples lost
  there. So does a transmitter that keeps its carrier on after the last
  bit, which nothing tells from a page that goes on. On 1,324 pages of
  twelve batches through Rayleigh fading, 2 to 40 Hz of Doppler at a
  mean C/N of 25 dB, at the three rates, 494 came whole, and no page
  that a fade cut was taken for one that ended; five came wrong, each by
  a codeword misread within a fade and corrected into another, four of
  them pages cut or to another address, as before. Without `END_LEVEL`,
  a fade of 24 dB just where a batch ended let one page in 900 through
  cut.
- **A tone-only page's address** (PAGERS-07). A codeword at random
  passes the code once in 62 with a bit corrected, and one that begins
  with 0 made a page to an address never sent, with nothing else to
  vouch for it. As the owner decided on 2026-12-25, a page without a
  message is returned only when its address codeword needed no
  correction, whatever ends it, the transmission's clean end included; a
  page with a message is as before. Under bursts of interference (3 to
  40 ms, 3 dB stronger, three a second, 1,840 s), 10 of the 13 wrong
  pages go, and 4 of the 217 tone-only pages sent; without bursts, none
  of 354 at 10, 12 and 15 dB, and 2 of 123 at 8 dB. Beside the voice 30
  dB stronger, the transmissions that gave three wrong pages give none.
- **The channel's filter** (PAGERS-15) was 20 kHz wide, its edges as
  gentle as the rate allows, 9.2 kHz (the core's default), so that a
  channel 12.5 kHz away came in. It is 17 kHz wide with edges of 6 kHz
  (`pocsag.CHANNEL_WIDTH_HZ`, `CHANNEL_TRANSITION_HZ`, the core's
  `ChannelInput.transition_hz`): half gain 8.5 kHz off, nothing from
  11.5 kHz. The same transmissions through both, at 25 dB, 32 pages at
  least in each case, beside a neighbour 12.5 kHz away:

  | Neighbour | Pages | 20 kHz | 17 kHz |
  | --- | --- | --- | --- |
  | NFM voice, 20 dB stronger | POCSAG 512, 1200, 2400 | 69, 3, 0% | 100, 100, 94% |
  | | FLEX 1600/2, 1600/4, 3200/2, 3200/4 | 0% | 100, 75, 91, 78% |
  | 4-FSK data, 10 dB stronger | POCSAG 512, 1200, 2400 | 100, 100, 69% | 100% |
  | | FLEX 1600/2, 1600/4, 3200/2, 3200/4 | 88, 34, 38, 6% | 100% |

  Near the threshold it finds as many pages or more: 86% rather than 69%
  at 1200 bauds and 3 dB, 92% rather than 86% at 2400 bauds and 6 dB.
  What it costs: a carrier may be 3.5 kHz off, the 2.5 kHz of the
  spike's rule and the VFO's 1 kHz, where 96% at least of the pages
  still come at 12 dB, 14 dB in FLEX, rather than 4 to 5 kHz. Three
  limits: another pager transmission 12.5 kHz away and 10 dB stronger
  still hides the pages, whatever the filter; a voice neighbour 30 dB
  stronger, beside which hardly a page is read at 2400 bauds, gave 3
  wrong pages in 250 transmissions, 7 minutes of signal, each tone-only,
  to an address never sent, one bit corrected (PAGERS-07), none in as
  many at 20 dB, where the former filter gave one; and a transmission 4
  to 10 kHz off gives a wrong page about once in 2,000, as before.
  Steeper edges, 18 kHz with 4 kHz, gave one in 30 at 2400 bauds,
  tone-only pages to addresses never sent, and were set aside for that.
- **Processor time on the new channel**, measured again on 2026-12-25
  on roamer, whose two cores run four threads, at a load of 3 to 4: a
  Radiolack that received took about a core, SDRplay's service and its
  window two thirds of one more. POCSAG and FLEX together, the filter
  included, took 11.0% of one core, the median of five runs of 60 s of
  FLEX's busy channel (10.2 to 11.2%), over the spike's rule of 10%; the
  former filter, block by block in turn, 11.5%. The spike's own code,
  8.5% on 2026-12-18 on the same laptop otherwise idle, was then run in
  turn with this one: 12.1, 12.8 and 11.7%, where this one took 12.0,
  12.8 and 11.6%; then, as other tests began, 14.9 and 16.5%, and 15.0
  and 16.5%. So it is the computer's other work, not the code, that goes
  beyond the rule, which stands as it was: the code costs what it did
  when it passed. Its 11.0% are 5.4 for the filter, 3.9 for POCSAG and
  1.7 for FLEX.

On 400 transmissions drawn at random, of both codes, at every rate and
mode, each cut by one such event or by none, the former code gave 69
wrong pages, 68 of them at a move to another channel, and the present one
none. Around a loss, 293 of the 483 pages sent now come whole rather than
208; around a changed setting, all 261 rather than 100; around a move to
another channel, 188 of 261 rather than 198.

## Meteor-M, the eighth plugin

Designed with the owner on 2026-12-19, one question at a time, with
the scheduling ([Scheduling](#scheduling)): the last step of the
plugins' list ([After ADS-B](#after-ads-b), step 8). It decodes the
images that the Meteor-M weather satellites send in LRPT on 137 MHz,
after each pass, from the pass's I/Q recorded while it went over. It
brings what no plugin had: a receiver taken at a pass's time without
an interface, the core's recording input, decoding after the signal
rather than as it comes, codes that correct a stream's errors
(Viterbi, Reed-Solomon), an image's decompression, and images laid on
the map.

### Meteor-M's decisions (2026-12-19)

Taken with the owner, in this order, after the satellites' state was
read on the web that day: Meteor-M N2-3 and N2-4 send LRPT on
137.900 MHz, 137.100 MHz as their backup, at 72k as a rule, 80k after
a launch and in tests; N2-3's antenna is not fully deployed, which
makes its signal weaker; N2-5's launch is announced for 2027 at the
earliest, with LRPT at 80 kbps (WMO OSCAR, updated 2026-01-23);
Meteor-M N2's LRPT has been silent since December 2022.

- **Meteor-M N2-3 and N2-4, 72k and 80k**, the owner's choice over 72k
  alone and over N2-4 alone: 80k costs a setting and readies N2-5
  without new code.
- **Each channel in grey and one composite chosen by itself**, the
  owner's choice over the channels alone and over composites that the
  user ticks: LRPT carries three of the MSU-MR imager's six channels,
  the visible and near infrared 1, 2 and 3 by day as a rule, one or two
  thermal infrared by night; the composite is natural colour from 1, 2
  and 3 (or 2, 2 and 1) by day, the infrared inverted by night, the
  coldest clouds brightest, after the channels present.
- **North up, the coastlines and borders drawn over it, and the image
  laid on the map**, the owner's choice of the most complete over the
  image north up alone and over the lines alone: the image turned north
  up, the offline map's Natural Earth lines drawn over it from the orbit
  and each line's time, a setting to hide them, and the image
  reprojected onto the plugin's map over its background, a raster layer
  that the map gains.
- **The satellite's channel recorded, deleted once decoded unless a
  setting keeps it**, the owner's choice over keeping every pass and
  over keeping none: the channel alone, about 150 kHz, some 0.8 GB for
  a 12-minute pass; Keep the pass's I/Q, off by default; and Decode,
  on any SigMF I/Q recording of the folder whose band covers 137.100 or
  137.900 MHz, the core's recording input
  ([Inputs](#inputs)), designed with the plugins and built now.
- **Satellites received automatically**, **the minute's notice and the
  pass that takes its receiver**, **Follow by itself for every
  satellite** and **the engine's scheduler**: in
  [Scheduling](#scheduling).
- **A plugin of its own, `meteor`**, the owner's choice over a view of
  the satellites' tab and over a plugin that schedules its own passes:
  its tab holds its images and its map; it starts by hand on a
  recording or a pass under way, and by the scheduler for a pass.
- **Save every pass, on by default**, unlike SSTV's Save every image,
  as nobody watches a scheduled pass: a pass that gives no image saves
  nothing. The gallery keeps the latest 20 passes in memory at most, as
  many as the images' 256 MiB hold, each with Save and Download.
- **Written from public documents, its demodulator ported**, the
  owner's choice over documents alone and over SatDump's chain ported:
  the frames, codes, packets and image from CCSDS's recommendations, the
  operator's description of LRPT and JPEG's standard; the demodulator
  ported from meteor_demod; the test modulator written apart from both.
- **meteor_demod, MIT**, at its latest commit, `bf8f6eb` of 2021-06-03,
  its notice in `packaging/copyright`, the owner's choice once told the
  difference: SatDump's files are GPL-3.0 only, as Debian's copyright
  file declares them, without headers of their own, and Radiolack
  shipped with them would be GPL-3.0 only in fact, where meteor_demod
  binds nothing. SatDump is reconsidered only if the spike finds
  meteor_demod short of sensitivity.
- **A spike first, its three rules set before the measure**
  ([Meteor-M's spike](#meteor-ms-spike)).
- **Its tab, layout A**, chosen on clickable mock-ups
  ([Meteor-M's tab](#meteor-ms-tab)); the scheduling's interface as the
  mock-ups showed it ([Scheduling](#scheduling)).
- **Eight pull requests, the scheduling last**, once Meteor-M decodes
  what it brings ([Meteor-M's pull requests](#meteor-ms-pull-requests)).

Set aside: 72k alone; N2-4 alone; the channels alone; composites to
tick; the image north up without lines, or without the map; every
pass's I/Q kept, or none and no recordings decoded; schedules pass by
pass; every pass without exception; giving way to a receiver in use;
taking it without a word; Meteor-M alone scheduled; Follow by itself
only while an interface is open; Meteor-M within the satellites' plugin;
a scheduler per plugin; Save every pass off by default, or always on;
documents alone; SatDump ported; layout B, the map first with the
passes as a list.

### What Meteor-M is

- **A plugin, `meteor`**, of the open family, its satellites those of
  the satellites' file whose downlink's use is `lrpt`: `web/satellites.json`
  gains Meteor-M N2-3 (catalogue number 57166) and N2-4 (59051), each
  with its two LRPT downlinks, 137.900 and 137.100 MHz, from the
  operator's and WMO OSCAR's pages, read again for the pull request.
  The use `lrpt` names no mode of the VFO, which plays none: Follow does
  not take such a downlink, whose Doppler Meteor-M's channel follows.
- **Its input**, by moment: during a pass, a channel of the span, about
  150 kHz around the downlink, which follows the Doppler (the satellites'
  `Followed`, as APRS's channel follows a followed satellite), on a
  receiver reserved for it at the first of `RESERVED_RATES_HZ` that it
  takes, 1.024 MS/s on an RTL-SDR, the channel's filter then
  costing half what it does from 2.4 MS/s (the owner's choice after the
  spike), centred off the channel so that its DC and
  image stay clear, as ISM's and AIS's reservations are; between passes,
  none, its gallery kept, holding no receiver; on a recording, the
  core's recording input, a SigMF file of the recordings folder.
- **During a pass**, the channel written to a temporary file without a
  name in Radiolack's cache folder, with the recordings' check of free
  space, and, while Keep the pass's I/Q is on, to a SigMF file in the
  recordings folder too, its centre, rate and the Doppler that it
  followed in its metadata; every
  few seconds the line that its samples to the fourth power show, for
  the tab's lock and level, without a constellation: a second
  demodulated costs 17 to 28 s of one core, the demodulator running fast
  only on many chunks at once (the owner's choice after the spike).
  Nothing else is decoded as the pass goes.
- **After the set**, in a thread of its own, the recording decoded from
  its start, its progress shown, the images then given; the file
  deleted unless Keep the pass's I/Q is on. A new pass while one still
  decodes is recorded, then decoded in turn.
- **Started by hand**, from Decode as every plugin: on a recording that
  its settings choose, or on a pass under way of one of its
  satellites, which reserves the receiver from Start… as other plugins
  reserve theirs. It takes a receiver for a pass to come only through
  the scheduler. `--decode meteor` starts it on the first radio,
  waiting for the passes that the scheduler gives it.
- **Received only**: LRPT is a satellite's downlink, which no amateur
  licence lets anyone send; no transmit function, not even greyed.

### Meteor-M's decoding

The chain, each block apart from the plugin and tested alone, in
`src/radiolack/plugins/`, its details read again from the documents for
the spike's pull request:

- **Demodulation**, ported from meteor_demod: the channel filtered by
  a root-raised-cosine, the carrier recovered by a Costas loop within
  the Doppler's few kilohertz, the symbol clock recovered, soft symbols
  out; OQPSK at 72,000 symbols a second, and the 80k mode with its
  interleaving, as meteor_demod reads them. Rate: Automatic, or one
  imposed. Automatic reads the 30 s of the recording where a signal
  shows the most, the nearest to its middle, where the pass is highest,
  of several alike (`lrpt.strongest`), rather than its first minute, low
  and weak: the 80k mode where its markers stand out in any part of
  them, 72k otherwise, then the differential coding or none, whichever
  corrects more frames (`lrpt.choose`).
- **The channel coding**, from CCSDS 131.0-B: the attached sync marker
  sought in the soft symbols under each of QPSK's phase ambiguities,
  the convolutional code of rate 1/2 and constraint length 7 decoded by
  Viterbi on soft decisions, the pseudo-random sequence removed, and
  Reed-Solomon (255, 223), interleaved by four, correcting each frame;
  a frame that it cannot correct is dropped and counted. Before it, the
  N2-x satellites' differential coding undone, I and Q apart, and in the
  80k mode, the markers removed and the 36 branches deinterleaved. The
  branches' delays count the markers' groups, over 18 s: the markers are
  sought again every half second, and neither a stretch without any, as
  in a fade, nor a few bits lost changes the count (2026-12-24). On 45 s
  of the test modulator's 80k pass, 238 frames whole, half a second of
  samples lost, the clock 50 ppm fast, costs none with silence in their
  place and 129 when the samples close up; a fade of 1 s costs none and
  one of 4 s 71 to 83, against about 20 and 131 to 136 with the markers
  sought every 2 s and their groups not counted.
  Reed-Solomon's basis: CCSDS 131.0-B requires the dual basis, which
  meteor_decode does not use, reading Meteor-M's in the conventional
  one; the decoder reads the conventional basis and keeps the dual one
  only where it corrects more of the first frames, so that a satellite
  that follows the recommendation decodes too.
- **The frames and packets**, from CCSDS 732.0-B (AOS) and 133.0-B: the
  virtual channel data units, their packets put back together across
  frames, each virtual channel's apart, a unit of idle data passed over,
  each image packet by its application identifier, 64 to 69 for the
  MSU-MR's channels 1 to 6, with its time of day, the other
  applications' left aside.
- **The image**, from the operator's description of LRPT's format and
  JPEG's standard (ITU-T T.81, its Annex K's tables): each packet's
  blocks of 8 by 8 pixels, their Huffman codes, quantisation by the
  packet's quality factor and inverse DCT, into lines 1,568 pixels
  wide; a line lost left black and counted. A packet's lines come from
  its sequence count, which turns every 7.6 minutes: a turn that a gap
  hides is found again by the channel's place among the 43 packets of
  each 8 lines, which each turn moves by one. No public description of
  LRPT's format was complete: CGMS 04 gives the frames, the codes and
  the interleaver without its marker, the MSU-MR's documents are not
  published, and WMO OSCAR gives 1,540 pixels where the receivers read
  1,568. The owner chose on 2026-12-19 to take what the documents lack
  from meteor_decode (MIT, commit e7ca456), its facts read and the code
  written for Radiolack: the image packets' header and quality factor's
  scaling, the 80k mode's marker 0x27 and interleaver, the differential
  coding, and Reed-Solomon's basis; `packaging/copyright` credits it.
- **The geometry** (pull request 5): each line's time from its packets,
  the satellite's position and velocity from SGP4 at that time, and
  the MSU-MR's scan across the track, from its published field of
  view, placing each pixel on the ground; the image turned north up
  for a pass going north; the offline map's coastlines and borders
  (`web/map-lines.bin`) projected into the image. A small offset of
  time and roll per satellite, fitted on the owner's passes against
  the coastlines, never taken from another program, corrects what the
  elements and the satellite's attitude leave.
- **Where it runs**: the demodulator and the codes in NumPy, which
  holds: the spike found no part that needs compiling
  ([Meteor-M's spike's result](#meteor-ms-spikes-result-2026-12-19)).

### Meteor-M's images

- **A pass is one entry of the gallery**: its channels, each in grey,
  and its composite, which the core's images gain as several views of
  one picture; its satellite, rise, highest elevation, rate, channels,
  lines decoded and lines lost.
- **The composite, chosen by itself**: natural colour from the channels
  1, 2 and 3, or 2, 2 and 1 where channel 3 is missing, by day; the
  thermal infrared inverted by night; each channel's levels stretched
  from its own histogram, the same rule for every pass.
- **Coastlines and borders**, a setting on by default, drawn over the
  image as the user looks at it, and Borders over the image switches
  them for that view.
- **Save every pass**, on by default, writes each pass's images as it
  ends into the recordings folder, as PNG files named after the pass's
  rise, the plugin, the satellite and the channel
  (`2026-12-19_09-12-00Z_meteor_n24-colour.png`, `…_n24-ch1.png`, as
  the recordings' names allow, pull request 4a): each
  channel without lines, the composite as shown, lines included while
  the setting is on; a pass without an image writes nothing. Save on a
  pass of the gallery does the same; Download gives the view shown to
  the device that looks at it.
- **The gallery keeps the latest 20 passes** at most, in memory, until
  the plugin stops: as many as 256 MiB of images hold, a pass of
  12 minutes taking some 58 MiB, four or five of them; a message per
  pass in the journal, with the scheduler's events on its radio: a pass
  taken, skipped, decoded, saved.
- **On the map**, the selected pass's composite reprojected under the
  map's marks, over its background, by a mesh of points placed by the
  geometry, which the interface warps (`mapview.js`'s raster layer, new),
  with the ground track of the pass and the antenna's position.
- What the user saved belongs to the user, as SSTV's images: never on
  the network, and a problem report names neither the files nor the
  satellites received.

### Meteor-M's tab

Chosen by the owner on clickable mock-ups on 2026-12-19: layout A,
SSTV's tab carried over.

- **Image | Map** at the top. Image: the selected pass large, a label
  with its satellite, time and view at the top left, Save and Download
  at the top right, the views Colour (or Infrared), 1, 2, 3 and Borders
  at the bottom. Map: the plugin's map with the image laid on it.
- **The info line** under it: the satellite, the pass's time and
  highest elevation, the rate, the channels, the lines and those lost,
  and Saved; during a pass, the lock, the rate, the level and the
  elevation, and "decoded after the set"; while it decodes, its progress; while it waits, the
  next scheduled pass.
- **Passes | Journal** at the foot: the gallery of passes, newest first,
  led by the pass being recorded or decoded with its progress, or the
  next scheduled one while it waits; each with its time, satellite and
  highest elevation, and Saved or incomplete.
- **In the whole window**: the image at the left, the map at the right
  with the gallery and the journal under it.
- **On the iPhone, one view at a time**: Image | Map, the views under
  the image, the passes' strip at the foot; "‹ Spectrum" goes back.
- **Its settings**: Rate (Automatic, 72k, 80k), Save every pass, Keep
  the pass's I/Q with its size, Coastlines and borders, Decode a
  recording with the folder's recordings that cover its frequencies,
  and a line that points to the satellites' tab for the passes received
  automatically.
- **During a pass**, the receiver shows as reserved for Meteor-M, the
  amber lock of [A reserved receiver](#a-reserved-receiver), its
  refusals naming the pass.
- Set aside: layout B, the map first with the image on it, its opacity
  set by a slider, and the passes as a list under it.

### Meteor-M's band plan

- No `decoder` field: Meteor-M's frequencies are the satellites' file's,
  not the band plan's, and it is reached through the scheduling and
  Decode rather than by a suggestion under the VFO's frequency.
  Europe's plan's 137 to 138 MHz "Weather and other satellites" stays
  as it is.

### Meteor-M's limits

- Images decoded after the pass, not as it goes; LRPT alone, neither
  HRPT at 1.7 GHz nor the NOAA satellites' APT, which ended in 2025.
- One pass at a time per receiver; the scheduler needs Radiolack
  running and the receiver open at the rise, and opens none by itself.
- The image placed by the orbital elements and a fitted offset, without
  the satellite's attitude: a few pixels off at the swath's edges.
- No rotator; the antenna stays where it is.
- N2-5 and the 80k mode checked on the test modulator alone until a
  satellite sends them in reach.

### Meteor-M's tests

- `tests/lrpt_modulator.py`, written apart from the decoder and from
  meteor_demod, importing NumPy alone, as the measure loads it from its
  file: test pictures of fictitious ground and clouds compressed as
  MSU-MR's packets, the CCSDS packets, frames, Reed-Solomon, the
  pseudo-random sequence and the convolutional code bit after bit,
  OQPSK at 72k and the 80k mode, a pass's Doppler, the clock off and
  white noise at a C/N in 150 kHz; and a device of the fake rtl_tcp
  program, `meteor`, which serves a fictitious satellite's pass at
  137.900 MHz, its elements from `tests/satellite_sky.py`.
- The blocks against the modulator; the images against the pictures
  sent; the geometry against a fictitious pass over a position at sea;
  the scheduler on its own clock: the pass taken and given back, the
  minute's notice, Skip, a scan stopped, a reserving plugin's wait, two
  passes overlapping, a receiver missing; `tests/test_radioproc.py` for
  a radio in its own process. No real receiver, no network.

### Meteor-M's spike

Measured on the owner's laptop, on the test modulator's signal: OQPSK
at 72k and the 80k mode, a pass's Doppler, the clock 50 ppm off,
white noise. Its rules, set with the owner before the measure:

| Question | Passes when | If it fails |
| --- | --- | --- |
| What does it cost? | Recording the channel during a pass takes under 5% of one core, and decoding a 12-minute pass ends within 12 minutes of one core. | A compiled part, as DRM's. |
| Does it decode weak passes? | 95% of the image's lines are found at a C/N of 4 dB in 150 kHz. | SatDump's demodulator is reconsidered, with its licence. |
| Does it invent? | Nothing is returned over an hour of noise alone. | The decoder's checks are tightened until nothing is. |

`tools/measure_plugins.py --plugin meteor` runs it, needing no
receiver; `tests/test_measure_plugins.py` runs it briefly, never
reading its figures.

### Meteor-M's spike's result (2026-12-19)

Measured on the owner's laptop, roamer, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin meteor` at its defaults, in about two
and a half hours, at a load of about 2 to 3: two runs, each 60 s of
frames at each C/N from 2 to 10 dB in each mode around a pass's highest
point, with its Doppler, the carrier within 1.5 kHz and the clock 50 ppm
off, then an hour of noise alone in each mode. The blocks are
`lrpt_demod` (ported from meteor_demod), `ccsds`, `lrpt` and `msumr`;
the test transmitter, `tests/lrpt_modulator.py`, written apart from them
and from meteor_demod, sends a test picture's three channels,
differentially coded.

- **Processor time**: recording the channel, the core's filter and the
  file's writes, 3.1% of one core from the receiver reserved at
  1.024 MS/s, within the rule's 5%; 6.4% from 2.4 MS/s, over it, the
  filter taking all but 0.2%. A first measure, at 2.4 MS/s alone, failed
  the rule; the owner chose then to reserve the receiver at 1.024 MS/s,
  as ISM's and AIS's reservations do, rather than seek a compiled part,
  which would not touch the core's filter. A 12-minute pass decodes in
  6.5 minutes of one core in 72k and 5.6 in 80k, the choice of the mode
  and coding included (21 to 44 s), within the rule's 12. A first
  measure, at a load of 5 to 10, gave 10.1 minutes: the margin holds on
  a computer that does little else.
- **Lines found**: at 4 dB, 98.0% in 72k and 96.3% in 80k, within the
  rule's 95%; 99.5% and 100% from 5 dB. Below, 72k still finds 94% at
  3 dB and half at 2 dB, while 80k finds none at 3 dB, a fall that its
  symbols' 0.5 dB less energy does not explain alone; the spike did not
  seek its cause, the rule being met. The lines lost at 4 dB are those of the few frames whose
  sync marker or Reed-Solomon fails, each costing one or two strips.
- **Nothing invented**: over an hour of noise alone in each mode, linked
  with and without the differential coding, no frame corrected and no
  image packet read; over the passes, no strip returned that differs
  from the one sent.
- **The tab's lock**: a second demodulated for the lock and a
  constellation took 17 to 28 s of one core, the demodulator running
  fast only on many chunks at once; the owner chose the lock and level
  from the line that the samples to the fourth power show, 4 ms every
  5 s, without a constellation.
- **Faults found by the tests, fixed**: the link's search for the sync
  marker placed each frame 12 bits late; and the 80k mode's markers,
  sought block after block, took each block's sign pattern by the parity
  of the stream rather than the block's, which swapped the signs of
  every other block.
- **Reed-Solomon's basis**: every frame of the test transmitter in the
  conventional basis, as meteor_decode reads Meteor-M's; the decoder
  takes the dual basis too, and the tests check both.

### Meteor-M's pull requests

1. This design, with its decisions in [`scoping.md`](scoping.md).
2. The spike: `tests/lrpt_modulator.py`, the decoding blocks (the
   demodulator ported from meteor_demod, Viterbi, Reed-Solomon, the
   CCSDS packets, MSU-MR's decompression), the measure and its rules.
3. The core's recording input, the channel's I/Q recorded while it
   follows the Doppler, and Decode on a recording, in two (the owner,
   2026-12-19): 3a, the engine, for every plugin that takes the
   receiver or a channel, and the protocol (#340); 3b, the interface,
   Decode's Start… on a recording and the channel's Save, on mock-ups
   ([Where decoding a recording stands](#where-decoding-a-recording-stands-2026-12-19)).
4. The plugin, in two (2026-12-19): 4a, the engine, the channels and
   the composite, the passes as images of several views, Save every
   pass and Keep the pass's I/Q, `--decode meteor`, the satellites'
   file's Meteor-M entries and the use `lrpt`, the fake rtl_tcp's
   device and `tools/watch_plugin.py`; 4b, its tab (layout A)
   ([Where Meteor-M stands](#where-meteor-m-stands-2026-12-19)).
5. The geometry: north up, the coastlines and borders on the image.
6. The image on the plugin's map, the map's raster layer.
7. The scheduling, split as the satellites' plugin was: 7a, the
   engine's scheduler, the passes taken and given back, the minute's
   notice, the conflicts, Follow by itself and the recorded audio, the
   protocol; 7b, its interface in the satellites' tab and on the
   iPhone.

### Where Meteor-M stands (2026-12-19)

Pull request 4a, the engine, `plugins/meteor.py`:

- **Its channel**: 140 kHz at 150 kS/s at its Downlink, a choice of
  137.900 MHz or 137.100 MHz, 137.900 MHz by default, taken from the
  span or from the receiver reserved, centred `RESERVED_OFFSET_HZ`,
  256 kHz, above it at the first of `RESERVED_RATES_HZ` that it takes,
  1.024 MS/s on an RTL-SDR. Until pull request 7a it held its
  receiver while it ran, and the channel did not follow the Doppler:
  about ±3.5 kHz at 137 MHz, which the demodulator's loop takes; since
  7a, a pass holds it, its channel on the Doppler.
- **A pass**: the satellites listed whose downlink of use `lrpt` is on
  the Downlink, through the radio's sky (`sky.py`), looked at every
  5 s and at each change of the sky, the plugin waiting, saying why,
  without them, their elements or the antenna's position, and naming
  the next rise within 24 hours, a satellite that SGP4 cannot place
  leaving the others. Of two satellites up at once, the one whose pass
  holds the receiver is recorded alone, whichever is higher, as the
  channel is on its Doppler: the radio names it in the sky that it gives
  its plugins (`Sky.held`), and a pass recorded meanwhile ends there,
  decoded as it stands. From the span, without such a pass, the first to
  rise keeps its pass until its set. From the rise above 0° to the set, the
  channel goes to a `Spool`, an unlinked temporary file in
  `$XDG_CACHE_HOME/radiolack/meteor`, about 1.2 MB a second, stopped
  after 20 minutes or short of 2 GiB free, deleted once decoded
  whatever ends it; a sample that is no number is written as silence, and
  so is what was lost before a block
  ([Lost samples](#lost-samples-2026-12-24)), to the sample, 18 s at
  most, as samples closed up over a loss of 33 ms would cost an 80k pass
  the 18 s that its interleaver spans. The demodulator takes the level and
  the carrier of each of its chunks from what came alone, so that this
  silence costs a 72k pass no more than samples closed up: 252 of 263
  frames either way at 6 dB, a second lost. The lock, every 5 s: the
  fourth power's line over 4096 samples, 27 ms, within ±6 kHz over the
  spectrum's median, locked from 14 dB, which noise alone stays under
  (11 dB at most measured) and a signal at 4 dB of C/N passes (18 dB at
  least).
- **The decoding**, in a thread of its own (`Decoding`), one pass at a
  time, a pass that comes meanwhile queued: `lrpt.decode` with its
  progress, the mode imposed by Rate or chosen on the 30 s where the
  signal shows the most, and the coding read on the same 30 s, a pass
  shorter than 5 s or without an image giving only a message, as one
  whose decoding goes wrong, for want of memory for instance, which says
  why, the passes after it decoded all the same. A plugin stopped cancels it
  (the core's `Decoder.cancel`, new); a decoder made again for new
  settings carries it, and the pass under way when the Downlink stays
  (`carry`), another Downlink ending that pass, which is decoded as it
  stands. A pass ends at its set wherever the receiver is then, which
  a scheduled pass gives back at that moment: the core calls the
  decoder's `idle` while its channel does not come, which ends the pass
  and gives its images. A receiver that leaves the channel before the
  set, or stops, leaves the pass open until then, as the channel may
  come back; it is decoded from what was recorded. On a recording (pull
  request 3a), the channel goes to a spool as it is read, and `finish`
  decodes it at its end.
- **A decode's memory and its stop** (2026-12-25): the recording is read
  from its file as the demodulator reaches it, a few chunks' filters at
  once (`lrpt_demod.ROWS`), the symbols turned into soft bits as they
  come (`SYMBOLS`), and the link reads the stream a slice, a block or a
  batch of frames at a time (`lrpt.SLICE_BITS`, `VITERBI_ROWS`,
  `ccsds.CODEWORDS`), so that a pass costs a byte or two per bit of its
  stream and little more. On the test modulator's passes, on roamer, a
  12-minute one in 72k takes 322 MB at most, where it took 3.5 GB, and a
  7-minute one in 80k 258 MB, where it took 2 GB; eight passes, strong,
  weak, in each mode, with and without the differential coding, and noise
  alone, give the same bits, frames and images as before, bit for bit.
  The progress is told every few seconds, nine apart at most, where 86 s
  could pass, and a plugin stopped ends its decode there. One decode runs
  at a time in the process (`DECODES`): a plugin started again waits for
  the one that it cancelled, rather than hold as much memory beside it.
- **The images**: a pass is one `Picture` of several views
  (`Picture.views`, new): its composite first, `colour`, `infrared` or
  the one channel in grey, then each channel in grey, `ch1` to `ch6`,
  each stretched from 0.5% to 99.5% of its own levels, lines lost
  black, the latest 8192 lines at most; PNG files grey or RGB
  (`pngfile`), 8192 pixels a side at most, the images kept 256 MiB at
  most (`MAX_IMAGE_BYTES`), the oldest leaving first; each view saved
  in its own file, `…_meteor_n24-colour.png`, `…_n24-ch1.png`.
- **Keep the pass's I/Q**: a decoder asks for its channel's recording
  through its output (`Output.record`, new), true at the rise and
  false at the set, or as the setting changes during a pass, which the
  host turns into the `plugin` message's `channel_iq`; refused,
  `channel_iq_stopped` says `refused`.
- **Its live fields**, for 4b's info line: the state, the satellite,
  seconds recorded and why the spool stopped short, the elevation, the
  line's level and lock, the channel's level, the decoding and its
  progress, the passes queued, the next rise and `busy`, whether a pass
  is being recorded or decoded, or its image not given yet, false told
  once as it ends.
- **The tests**: `tests/test_meteor.py`, the composite, the spool, a
  short pass decoded, one whose decoding goes wrong, an 80k one that lost
  samples, the decoder's waits, two satellites up at once, a live pass
  through the thread with Keep the pass's I/Q, one whose channel leaves
  before its set, a recording, carry and cancel;
  `tests/lrpt_modulator.py`'s `Broadcast`, a pass round and round,
  which the fake rtl_tcp program's `meteor` device serves at
  137.900 MHz, `tests/satellite_sky.py`'s `weather_entry` telling when
  it is up; `tests/test_radioproc.py` records it reserved, and
  `tools/watch_plugin.py` prints its passes.

Pull request 4b, its tab, layout A, `web/meteortab.js` and SSTV's
`imagesview.js`, which draws it:

- **The large view**: the pass chosen in the gallery, which stays while
  another is recorded or decoded, else, while the plugin records, reads
  or decodes a pass, what it does, else the latest pass; its label, the
  satellite, the time in UTC and the view; Save, or Saved, and
  Download, which gives the view shown under the name that Save writes
  (`…_meteor_n24-ch1.png`); a button that brings back what the plugin
  does, or the latest pass; and the pass's views under it, Colour or
  Infrared, then each channel's number. A pass chosen shows in its
  composite, as the mock-ups did. The other views' PNG files are asked
  for (the `plugin` message's `view`) as one shows, and let go once
  another pass shows: the gallery holds the composites alone.
- **The info line**: a pass's satellite, time, with its day and year when
  it is not today's, highest elevation, rate,
  channels, lines and the share lost, and Saved; while it records, the
  lock, the line's level, the elevation, the time recorded and "decoded
  after the set", or why it stopped short; while it reads a recording,
  the time read; while it decodes, the progress and the passes waiting;
  while it waits, the next pass.
- **Passes | Journal** at the foot, the gallery led by the pass being
  recorded, read or decoded, a press on it bringing it back, with the
  decoding's progress, or by the next pass, only said; each pass with
  its time, its day when it is not today's, without the year, which would
  not fit, satellite in short, highest elevation, incomplete and Saved.
  The whole window and the iPhone as SSTV's tab, without the tuning
  indicator.
- **Not yet**: the line that points to the satellites' tab, pull
  request 7.
- **The tests**: `tests/test_meteortab.py` in Node, in UTC, the names of
  Download against the engine's; `tests/test_plugins_view.py`, the
  results' `views` and `plugin_image`'s `view` as `stream.js` decodes
  them; `tests/test_browser.py`, a pass decoded from a channel
  recording of the test modulator, shown in its views and downloaded.

Pull request 5, the geometry, `plugins/swath.py`:

- **The lines' times**: each strip of 8 lines takes the time of day
  that its packets carry (`msumr.Channel.times`), the median of its
  channels'; the zone, which no document names, is found by whole
  hours against the recording's middle by the clock, whatever left the
  channel meanwhile, then a start and a step fitted
  by medians, a strip whose time is wrong left out; a step outside
  0.5 s to 5 s, or fewer than two strips, places nothing.
- **The scan**: the satellite's position by SGP4 at each line's time,
  in Earth-fixed axes; the nadir towards the Earth's centre, the track
  along the inertial velocity, and the 1568 pixels at equal angles
  across ±54° (`SCAN_HALF_ANGLE_DEG`, MSU-MR's published field of
  view, a swath of about 2,800 km), pixel 0 on the right of the track
  (`FIRST_PIXEL_RIGHT`); each look met with WGS 84.
- **The lines**: `web/map-lines.bin`'s fine coastlines and borders,
  read once, projected into the image by a search over its lines on
  each point's side of their plane, then the angle across, each
  segment drawn at every half pixel, clipped at the image's edges, one
  longer than 64 pixels left out; a mask of the image's size, a pixel
  wide, about 0.2 s a pass.
- **North up**: a pass going north turned half a turn, its views and
  its mask together; the fields `placed`, `northbound` or `unplaced`,
  why not, which the info line says.
- **The offsets of time and roll** (`OFFSETS`, by catalogue number):
  empty until fitted on the owner's passes, never taken from another
  program.
- **The overlay** (`Picture.overlay`, `Picture.overlay_rgb`, new in
  the core): the mask's PNG file, asked for as the view `overlay`,
  which no image may name, and the first view with the lines drawn in
  `LINES_RGB`, the screens' amber, saved in its place while
  **Coastlines and borders**, on by default, is on; the channels saved
  without.
- **The tab**: **Borders**, beside the views, `aria-pressed`, following
  the setting until pressed, the lines a pixel of the screen wide at
  least over the image, in the screens' amber.
- **A recording**: its run takes the radio's sky (the host), and its
  satellite is the listed LRPT satellite highest above the antenna where
  its signal shows the most, as the recording names none: a recording
  started long before the pass, or stopped long after it, has its middle
  outside it. Orbital elements beyond 7 days from the pass
  (`elements.STALE_S`) place it roughly, and beyond 21 (`TOO_OLD_S`) not
  at all, as SGP4's error grows with the days.
- **The tests**: `tests/test_swath.py`, the times, the scan against a
  sphere's formula, the pixels and back, roll, a south pass, the mask
  and the lines' file; `tests/test_meteor.py`, a pass placed north up
  with its lines and a recording's satellite; `tests/test_meteortab.py`
  the lines' thickness and colour against `LINES_RGB`;
  `tests/test_browser.py`, Borders over every view and the composite
  saved with its lines.

Pull request 6, the image on the plugin's map:

- **The mesh** (`swath.Swath.mesh`, the core's `Mesh` and
  `Picture.mesh`, new): the latitude and longitude of the image's
  pixels every 128 lines and the last, across 41 columns, a pixel between
  two of them then within 8 km of its place, of the image
  as it stands, north up, 4,096 points at most
  (`MESH_POINTS_MAX`), sent with the `plugin_image` message of its first
  view alone, once a pass for each interface, rather than with every
  result.
- **The raster layer** (`mapview.js`'s `setRaster`, new, and
  `map.js`'s `meshWorld`, `meshStrides`, `strided`,
  `triangleTransform` and `widened`): each cell of the mesh in view two
  triangles, the image's part under each carried by its own affine
  transform, clipped and widened by 0.6 px against the seams, drawn on
  a layer of their own, then laid at once at 0.9 over the background
  and under the marks; zoomed out, cells of several rows and columns,
  16 px at least, from a copy 2,048 pixels tall; the longitudes taken
  the shorter way, an image across the antimeridian whole, and copied a
  world's width away; the ground track, dashed, along the middle
  column; the view fitted to the pass as a new one shows. Around a pole,
  each triangle's corners are brought together on their own
  (`unrolled`), the one that holds the pole, which the map does not
  show, is left out, and the view frames half a world at most.
- **The tab**: Image | Map at its head, the map in place of the image;
  over the whole window, no switch, the map beside the image over
  Passes | Journal and the strip of passes, as the mock-ups had it.
  Meteor-M's views name `map` (`map`, `images`, `journal`), so that its
  map has a background, rings and dimming of its own; the pane's other
  maps take the raster off.
- **The tests**: `tests/test_swath.py`, the mesh, turned too;
  `tests/test_plugins_core.py`, its checks and its JSON;
  `tests/test_plugins_radio.py`, sent with the first view alone;
  `tests/test_map.py`, the raster's geometry in Node;
  `tests/test_plugins_view.py`, the mesh as `stream.js` decodes it;
  `tests/test_browser.py`, the pass on the map, its pixels drawn, and
  the whole window.

Pull request 7a, the engine's scheduler ([Scheduling](#scheduling)),
the engine alone, its interface left to 7b:

- **`schedule.py`**, new: the satellites received automatically
  (`Auto`), 20 at most (`AUTO_MAX`), each by its catalogue number, the
  receiver by its settings' key, the minimum elevation, 20° by default
  from 0° to 80°, a satellite without images' downlink, null for the
  default one by its use, and Record the audio, off by default, and the
  passes skipped or added, 50 each at most, a pass being the one whose
  rise lies within ten minutes (`MATCH_S`), as new elements move it by
  seconds, forgotten an hour after its rise (`KEPT_S`), once it has set;
  saved with the settings under `schedule`, an entry that does not read
  left out and logged. `plan`, in a worker thread: each satellite's passes above
  the horizon over 24 hours from the radios' sky, one up for hours on a
  high orbit included, and why a satellite has none. `settled`: each
  scheduled, skipped or below the minimum, and when it takes its
  receiver, by the satellites ticked now and by what became of the
  passes that rose (`Outcome`): of two scheduled passes on one receiver,
  the second to rise is skipped for the overlap and logged, or taken once
  the first has set when a client scheduled it. `Scheduler`: planned
  again at each change of the sky or of the satellites ticked, every 10
  minutes and once the computer's clock goes back, ticked every second,
  it gives a pass that rose to the radio that reads its receiver, once,
  takes it back at its set, once skipped, unticked or moved to another
  receiver, skips a pass whose receiver is not there, or whose radio
  refuses it, saying why, its receiver then free for the next one, a
  radio in its process refusing a moment later (`refused`), and
  tells the clients as the minute's notice begins and ends.
- **The engine**: the scheduler from start to close, whether or not an
  interface is open; the schedule message and the `schedule` command,
  any client's, remote devices included; CelesTrak's fetch while a
  satellite is ticked too.
- **The radio** (`take_pass`, `end_pass`, through a radio's process
  too): once the receiver is known to tune to it (`Source.check`), a pass
  stops a scan, the recordings, kept, Follow by hand, a
  calibration and the driver's check, and a plugin that held the
  receiver lets it go without it coming back, waiting, its state naming
  the pass, until the set (`PluginHost.suspend`, `resume`). An imaging
  pass reserves the receiver for Meteor-M on the satellite's LRPT
  downlink, started if it does not run, its channel following the
  Doppler ten times a second, its Downlink the pass's until the receiver
  is given back, the settings saved meanwhile holding the user's
  (2026-12-24); any other starts the satellites' plugin
  if it does not run and follows the pass's downlink above the horizon,
  tuning the receiver once, and records the VFO's audio when asked.
  Until the set, every refusal to move the receiver, start a scan,
  follow another satellite or reserve it names the pass; the set brings
  back the receiver, the VFO, its mode and filter, Meteor-M's Downlink
  and the plugin that held the
  receiver, a plugin that the pass started running on holding none;
  Radiolack stopped during the pass saves them as the pass found them. A
  recording that a client starts during the pass goes on after it, and a
  pass that a client reserved Meteor-M for stays the client's until its
  set, whatever the schedule says of it. The radios message gains `pass`.
- **Meteor-M** no longer holds its receiver while it runs: `--decode
  meteor` starts it holding none, and a client's reservation holds the
  receiver for a pass under way of one of its satellites alone, the
  first to rise of several, given back at its set, refused otherwise.
- **Out of the problem reports** (`report.unreported`, since 2026-12-24):
  what a thread logs within it stays on Radiolack's output alone, and a
  report says that such lines are left out. Within it run the scheduler's
  tick, a pass that a radio takes and gives back, a plugin whose
  `Plugin.unreported` says that it works at the passes, Meteor-M and the
  satellites', with its saved journal, its channel's recording and its
  images, and a recording that a pass started or stopped, to its end
  (`Recording.unreported`). A radio's process sends each log record with
  whether it is left out. What is logged at any other time stays
  reported: the saved schedule and elements that do not read, the passes
  that could not be planned.
- **The tests**: `tests/test_schedule.py`, the plan and the scheduler on
  its own clock with stand-in radios: the minute's notice, a pass taken
  and given back, Skip, untick, a pass below the minimum scheduled by
  hand, two passes overlapping, the second scheduled by hand, an imaging
  satellite's downlink, a receiver
  missing, or back during the pass, a radio that refuses, a clock that goes
  back and the refused commands; `tests/test_scheduled_pass.py`, a pass on
  the fake rtl_tcp: Follow by itself and its audio, Follow taken up again,
  a scan and a recording
  stopped, a reserving plugin's wait, a receiver that does not tune to the
  pass, the VFO back as it was, the refusals, an imaging pass on its
  Doppler, on a downlink of its own, the user's back after it, two that
  give their images after their sets with the receiver
  back home, Meteor-M by hand and from `--decode`, the engine's scheduler
  and the saved settings; `tests/test_radioproc.py`, a pass given to a radio
  in its process; the three, what they log of a pass, out of the problem
  reports, and `tests/test_report.py`, every warning and error of the
  package on the passes, read in its source: within `unreported`, or listed
  there with why a report may give it.

Pull request 7b, the scheduler's interface, as the mock-ups of
[Scheduling](#scheduling) showed it:

- **`web/schedule.js`**, new: the schedule message's satellites and
  passes as the interface reads them, a pass of the satellites'
  plugin matched with the schedule's by its rise within `MATCH_S`, its
  kind on the timeline, its card's words and Skip or Schedule, the
  minute's notice on the receiver shown, counted to when the pass takes
  it, the pass that holds it, its Follow stopped or not, the
  satellites received automatically as their settings show them, and
  the commands. `stream.js` decodes the schedule message and the radios'
  `pass`, and sends `schedule`.
- **The satellites' tab** (`pane.js`, `satelliteviews.js`): the Auto
  column, ticked on the receiver shown; the timeline's passes by the
  schedule, scheduled filled in cream, skipped faint and struck through
  in red (`palette.js`' `cream` and `red`, style.css's `--accent` and
  `--rec`), the others outlined, the selected satellite's row lit; a
  press on a pass opens its card, which stands above the timeline when
  there is no room under it, a sheet on one view with "Skip this pass";
  the minute's notice, with Skip, and during a pass what it does with
  the receiver, with Show for Meteor-M's, or, once its Follow stopped,
  that it keeps the receiver, with Follow, on the pass's downlink while
  the plugin runs, and Skip, in place of Follow's notice.
- **The satellites' settings** (`satelliteform.js`, `AutoSettings`):
  "Received automatically", each satellite's Receiver, minimum
  elevation, downlink, among its LRPT ones for one that sends images,
  and without images Record the audio, each change sent at once.
- **On a phone** (2026-12-26): each satellite takes two rows of the
  table, its downlink and Follow on the second, nothing cut off at
  360 px.
- **The status line** (`main.js`): the minute's notice of a pass that
  takes the receiver shown, with Skip, "and stops the range scan" while
  one runs, counted down each second; during the pass, "reserved for
  Meteor-M until 14:46", or the pass's own words, or the tab's once its
  Follow stopped, with Follow and Skip; Follow ended by a
  pass says so.
- **Meteor-M's journal**: a pass of one of its satellites taking the
  receiver, and one skipped at its rise, for the user, for the overlap,
  for a receiver missing or a radio's refusal, while it runs on the
  receiver or, without one, on any radio
  (`Scheduler._skip`, `Radio.pass_skipped`, `PluginHost.note`).
- **The tests**: `tests/test_schedule_view.py`, `schedule.js` and the
  decoding in Node, the engine's message included;
  `tests/test_schedule.py`, the journal's notes once at a rise;
  `tests/test_scheduled_pass.py`, the notes in Meteor-M's results;
  `tests/test_radioproc.py`, a radio's process that ends during a pass,
  its next rise skipped; `tests/test_browser.py`, Auto, a pass's card,
  the settings and the minute's notice with Skip, then a pass's Follow
  stopped and taken up again, one overlapped scheduled by hand and an
  imaging satellite's downlink.

### Where decoding a recording stands (2026-12-19)

Pull request 3b, on mock-ups that the owner approved on 2026-12-19,
variants A and A, kept outside the repository:

- **The start**: a decoder's start, in Decode, ends with "On a
  recording…" on this computer's interface while the recordings folder
  holds an I/Q recording that it may decode, which lists them under "I/Q
  recordings that hold 144.800 MHz", or "I/Q recordings that LoRa can
  decode" for a decoder of several channels, newest first, each with its
  start, centre, rate, length, size and Decode, and counts the others. Its
  switch then opens its choices even where one alone is open: one more
  press, the owner's choice over a link of its own beside the switch.
  `plugins.js`' `recordingsHeld` reads the list as the engine checks a
  recording, from the centre and rate that its name gives: a channel
  that its rate and span hold, from the plugins state's `channel`, one
  at least of several channels, from its `channels`, since FT8's audit,
  or the frequency of a receiver that the plugin reserves, any span for
  one that does not; the engine checks again, each stretch included, and
  says why it refuses. A plugin that listens to the VFO's channel or
  audio and has a channel of its own takes that channel, at its planned
  frequency; one that has several takes them, every recording listed, as
  its state gives no channel then. The interface asks for the recordings
  list as Decode shows, as Record does.
- **The tab**: tagged Recording; its head names the recording by its
  name's start, centre and rate, says "17 of 44 s" and draws a cream bar
  of the share read over its rule, both moved in place; "Decoded to its
  end" once read whole, with Decode again and Close, the results kept.
  Seen, the entity's card and the map's tracks count on the recording's
  clock, the latest entity or message that it gave (`resultsClock`).
- **Listen stays as it was** (the owner, 2026-12-25). A recording is
  decoded on the plugin's own channel, or channels, whatever its Listen
  says: APRS's, the pagers' and FT8, FT4 and WSPR's. That is for this run
  alone: until 0.49.0, Listen went to "Its channel" for good, saved, and
  the next start on the radio left the VFO without a word. The settings
  that the state gives and that are saved are the user's; one changed
  while a recording is decoded is kept, and reaches the run too, but
  Listen, which is for the next one.
- **Save I/Q**: beside Save, then called Save journal, for a plugin that
  runs on its radio's samples and takes a channel, its own or the VFO's;
  its tooltip gives the channel's rate and the size a minute, its stop by
  itself the head's "I/Q saving stopped: …", the journal's then
  "Journal saving stopped: …". On one view the head's words take their
  own row above the buttons. The Record menu lists the channel's
  recording as it grows.

### Meteor-M's images over a slow link (2026-12-25)

A 12-minute pass's composite is a PNG file of about 20 MB. Sent through
the stream, in base64, it held up the sound and the spectrum of a device
on a slow link for as long as it took to send, and one through a second
receiver never came, beyond what a message from its process may hold.

- **The files by HTTP** (`server.py`, `/plugin-images/...`, protocol.md):
  each read part by part (`Results.image_part`) from the one copy that
  the plugin keeps, across a radio's process too
  (`RadioProcess.plugin_image`), so that a client that reads slowly holds
  32 KiB, not a file. Two at once to a client, six in all, eight more of
  a client's waiting. An image that leaves the plugin meanwhile, a client
  that takes nothing for 20 s, a device forgotten or remote access off
  end the download; nothing logged names the image or the pass.
- **The sound first**: TCP alone would fill the link's queue with the
  image, the sound waiting behind it. What is on its way to a device of
  an image, sent and not acknowledged, stays within what its link carries
  in its round trip and 20 ms, both measured as it goes, 8 KiB at least
  (`_Pace`, from Linux's sockets): the sound waits 20 ms behind it, and a
  link with a long round trip carries it as fast.
- **A thumbnail** (`THUMBNAIL_VIEW`), the first view averaged to 384
  pixels on its longest side, made in the plugin's thread and counted in
  the 256 MiB: three device pixels for each of the gallery's on a phone.
  It goes by HTTP too: the 90 KB of a pass's would take longer on such a
  link than the player's 150 ms.
- **The mesh alone** (`MESH_VIEW`), for the map, through the stream.
- **The stream still gives whole images**, to an interface that asks for
  them so; one beyond a process's bound is now answered by an error.

Measured on roamer, a device's link held to a rate by Linux's `tc`,
four 12-minute passes in the tab, the sound through a model of the
player, which holds 150 ms:

| Link | Receiver | Before | Now |
| --- | --- | --- | --- |
| 0.5 MB/s | first | no sound nor spectrum for the 120 s measured, first image after 46 s | thumbnails in 0.8 s, the image in 45 s, the reserve 48 ms at least, 59 without images |
| 0.5 MB/s | second | no image, the sound cut once | the same times, 35 ms, 57 without images |
| 1 MB/s | first | no sound nor spectrum for 120 s, first image after 24 s | thumbnails in 0.4 s, the image in 22 s, 20 ms |
| 1 MB/s | second | no image, the sound cut once | the same times, 50 ms |

No frame of the sound was lost now, and the player never ran dry. The
same with a round trip of 50 ms more at 0.5 MB/s: the image in 47 s, 56 ms.
A real phone on Wi-Fi was not measured.

The interface (`web/imagefiles.js`, `ImageFiles`) takes them this way,
from an image that has a thumbnail:

- **What it takes**: the thumbnails that the gallery lacks, the newest
  first, then the image shown large alone, in its view, its lines while
  Borders is on, and its composite for the map while the map shows; two
  files at once, one large at most, each once. Until its file comes, the
  large view says "Asking for the image…", as before.
- **What ends it**: the tab closed or another shown, another pass or view
  chosen, another receiver shown, or the connection lost ends the download
  at once. A file that did not come is asked for again after 10 s.
- **The mesh** comes alone through the stream.
- **Other images**: a small one, without a thumbnail, such as Robot 36's,
  and every image from an engine older than these files, come through
  the stream as before.
- **The tests**: `tests/test_imagefiles.py`, in Node;
  `tests/test_browser.py`, a pass's files, the tab closed and another view
  chosen meanwhile, and an engine that gives no thumbnail.

### Meteor-M's done when

Meteor-M's step is done when the owner, with an antenna for 137 MHz on
the computer next to the receivers, ticks Auto for Meteor-M N2-3 and
N2-4 and for the ISS, closes every interface, and later finds each
pass above the minimum elevation saved in the recordings folder, the
colour composite north up with its coastlines where the land's edges
are, the image on the map, and the ISS's pass followed with its audio
recorded when asked; sees the minute's notice and skips a pass with
Skip, on the desktop and the iPhone; or the spike's report closes the
step and says why.

## FT8 and WSPR, the ninth plugin

Designed with the owner on 2026-12-20, one question at a time, after
0.47.0: the first of the candidates after the plugins' list
([After ADS-B](#after-ads-b), step 9). It decodes the weak-signal modes
that radio amateurs use most on shortwave: FT8, whose stations call and
answer each other in slots of 15 s, and WSPR, the propagation beacons,
in slots of two minutes. It brings what no plugin had: several channels
of the span for one plugin, slots tied to UTC and a clock that the
decoded signals correct, a low-density parity-check code and a
sequential decoder, lines on the map from the antenna to each station,
an output sent to a UDP port, and a receiver that hops between bands on
a schedule.

### FT8 and WSPR's decisions (2026-12-20)

Taken with the owner, in this order:

- **FT8 and WSPR, FT4 after them in the same plugin**, the owner's
  choice over the three at once, FT8 alone first and FT4 never: FT4
  shares FT8's message and code, its signal and synchronisation alone
  differ, and comes in a pull request of its own, as FLEX came after
  POCSAG. Set aside: FT4 in the first pull requests; FT8 alone, WSPR
  designed later; FT4 left out.
- **One plugin, both modes**, the owner's choice over two plugins: the
  modes share the slots' clock, the locators, the map and a table of
  stations by call sign; both decode at once, each a box in the
  settings, the table with a Mode column. Set aside: an FT8 plugin and
  a WSPR plugin.
- **Its own channels by default, the VFO as an option**, the owner's
  choice over the VFO by default, its channels alone and the VFO alone:
  a channel on every FT8 and WSPR frequency of the band plan within the
  span, all at once, the VFO free to listen elsewhere; a setting,
  Listen, takes the VFO's channel instead, tuned by hand in USB; Start…
  offers to reserve the receiver too. The core gains several channels
  for one plugin ([FT8 and WSPR's input](#ft8-and-wsprs-input)). Set
  aside: the VFO by default, as Pagers; its channels alone; the VFO
  alone, as WSJT-X listens.
- **The clock corrected by the signals**, the owner's choice over the
  computer's clock alone with its offset shown and over an offset typed
  by hand: the median time offset of the signals decoded moves
  Radiolack's slots, never the computer's clock; the tab shows the
  offset and warns beyond 2 s; README.md advises keeping the computer's
  clock on time through the network (NTP). Set aside: the computer's
  clock as it is; an offset typed.
- **FT8 ported from ft8_lib, WSPR written from its description**, the
  owner's choice over everything written from the documents and over
  WSJT-X ported: FT8 from the protocol's paper (Franke, Somerville and
  Taylor, "The FT4 and FT8 Communication Protocols", QEX,
  July/August 2020) and ft8_lib, MIT, ported, its notice in
  `packaging/copyright`; WSPR from G4JNT's "The WSPR Coding Process",
  its non-normative specification, and the Fano algorithm of the
  textbooks. WSJT-X is neither ported nor copied: Debian's copyright
  file for wsjtx (3.3.0~beta8+dfsg-2) declares it `GPL-3`, without
  "or any later version", its WSPR decoder included, which would make
  Radiolack GPL-3.0 only in fact, as SatDump would have for Meteor-M.
  Its further passes, the subtraction of the signals decoded and the
  decoding with what a QSO leads to expect, may come later, written
  from the paper. Set aside: everything written from the documents,
  ft8_lib read for its facts alone; WSJT-X ported.
- **A table, a journal and a map with lines**, the owner's choice of
  the lines over the stations alone and over no map: a row per call
  sign heard, its mode, band, locator, distance and bearing from the
  antenna, signal level, latest message and when it was last heard,
  kept an hour; the journal a line per decode in WSJT-X's layout; on
  the map each station at its locator square's centre and a great
  circle from the antenna to it, as PSK Reporter draws them, coloured
  by band. Set aside: the stations alone on the map; no map.
- **The saved journal in WSJT-X's files' layouts, WSJT-X's UDP output
  and JSON**, the owner's choice over the journal and JSON alone and
  over the journal alone: the saved journal as WSJT-X's `ALL.TXT` and
  wsprd's lines; a local output in WSJT-X's UDP protocol, sent to
  127.0.0.1, which GridTracker and JTAlert read, its requests that would
  transmit refused and counted as KISS's frames are; and JSON over TCP
  as ISM's, AIS's and Pagers'. All off by default. Set aside: the
  journal and JSON alone; the journal alone.
- **FT8 and WSPR's transmission built and greyed**, the owner's choice
  over nothing now and over the WSPR beacon alone, after the objection
  that it amends the decision of 2026-12-06, which left FT8 and WSPR
  out of the plugins' transmit functions, "not now"
  ([`outputs-and-transmit.md`](outputs-and-transmit.md), Inventory,
  amended): FT8's QSO as WSJT-X makes it, the six standard messages
  from the station's call sign and locator, Reply on a CQ of the
  journal, Auto Seq, the slot and the audio frequency, a watchdog; and
  WSPR's beacon as WSJT-X sends it, the call sign, locator and power,
  on a share of the slots, 20% by default, at a frequency within its
  200 Hz, on the hopping bands too. Set aside: nothing greyed, the
  decision of 2026-12-06 kept; the WSPR beacon alone; FT8's messages
  chosen by hand or a CQ alone.
- **Band hopping, in reception and for the beacon**, the owner's choice
  over neither and over reception alone: with the receiver reserved,
  the plugin follows WSPR's coordinated schedule, which moves every
  station to the next band every two minutes by UTC, among the bands
  ticked; the greyed beacon follows it too. Set aside: no hopping, a
  candidate for later; hopping in reception alone.
- **The frequencies from WSJT-X's and WSPRnet's documents**, the owner's
  choice over IARU's documents alone and over a table in the plugin:
  FT8's and WSPR's frequencies are worldwide usages that WSJT-X and
  WSPRnet set, not IARU's band plans (read again for VHF in their pull
  request); each region's plan gains the known frequencies, with
  `decoder: "ft8"`, from those public documents and from IARU's where
  it names some, each source in [`band-plan.md`](band-plan.md), only
  those within one of the region's amateur bands. Set aside: IARU's
  documents alone, the rest typed by the user; a table in the plugin,
  against the rule that the plugins know no frequency.
- **A spike first, its three rules set before the measure**
  ([FT8 and WSPR's spike](#ft8-and-wsprs-spike)).
- **Its tab, layout A**, chosen on clickable mock-ups kept outside the
  repository ([FT8 and WSPR's tab](#ft8-and-wsprs-tab)). Set aside:
  layout B, the band's activity first, as WSJT-X shows it.
- **Eleven pull requests, FT4 last**
  ([FT8 and WSPR's pull requests](#ft8-and-wsprs-pull-requests)).

### What FT8 and WSPR is

- **A plugin, `ft8`**, named FT8 and WSPR, of the open family: amateur
  stations' calls and beacons, meant to be heard by all, so it is
  suggested and may start by itself as APRS does.
- **FT8**: 8-tone frequency shift keying with Gaussian smoothing,
  6.25 Hz between tones, about 50 Hz wide, 79 symbols of 0.16 s
  starting 0.5 s into each 15 s slot of UTC, three Costas arrays of 7
  symbols for synchronisation; a message of 77 bits with a CRC of 14,
  coded by a (174, 91) low-density parity-check code. A band's
  stations share 200 to 3,000 Hz above the dial frequency in USB.
- **WSPR**: 4-tone frequency shift keying, 1.4648 Hz between tones,
  about 6 Hz wide, 162 symbols of 0.683 s starting 1 s into each
  even minute of UTC, a synchronisation vector on one bit of each
  symbol; a message of 50 bits, the call sign, a locator of four
  characters and the power in dBm (or a hashed call sign and a locator
  of six in a second message), coded by a convolutional code of
  constraint length 32 and rate 1/2, interleaved, without a CRC. A
  band's beacons share 200 Hz centred 1,500 Hz above the dial
  frequency.
- **Received, and its transmission built behind the gate, greyed**
  ([FT8 and WSPR's transmission, greyed](#ft8-and-wsprs-transmission-greyed)).

### FT8 and WSPR's input

- **Its channels**, by default: for each FT8 and WSPR frequency of the
  band plan within the span, the dial frequency of its entry, a channel
  of the span from the dial frequency to 3 kHz above it, at 12 kS/s,
  the rate at which WSJT-X decodes, its spectrum the USB audio's
  (`decoder: "ft8"` names the plugin, the entry's name its mode, as the
  band plan's pull request settles). Each channel decodes its mode.
  None within the span: the plugin waits, and says so.
- **Several channels for one plugin**, which the core gains in its own
  pull request: today a plugin takes one channel. The channels of one
  plugin share a transform of each block where the spike shows that one
  filter each costs too much; a recording decodes every channel that it
  holds.
- **The VFO**, when Listen says so: the VFO's channel at its frequency
  as the dial frequency, in USB, whatever the band plan gives; FT8 and
  WSPR both sought in it.
- **The receiver reserved**, from Start… or for band hopping: centred so
  that the band's channels stand clear of its DC and image, as ISM's
  and AIS's reservations are, at a rate that the spike's cost settles.
- **The clock**: each block's time from its source, a recording's from
  its metadata. The slots start on UTC's 15 s and even minutes, moved by
  the offset measured: the median of the time offsets of the signals
  decoded over the latest two minutes, once five have been decoded; the
  decoder searches 2.5 s on either side of the slot's start so moved.
  The offset shows in the tab, a warning beyond 2 s; none is ever
  written to the computer's clock.

### FT8 and WSPR's decoding

Each block apart from the plugin and tested alone, in
`src/radiolack/plugins/`, the details read again from the documents for
the spike's pull request:

- **FT8**, ported from ft8_lib and checked against the paper: each
  slot's 12 kS/s audio into a waterfall of tone powers at two times and
  two frequencies a symbol; candidates where the Costas arrays stand out;
  each candidate's soft bits from its tones; the parity-check code
  decoded by belief propagation; the CRC of 14 checked; the 77 bits
  unpacked into their message, its call signs, locator, report and
  free text; a hashed call sign resolved from those heard in full.
- **WSPR**, written from G4JNT's description, the second message from
  the facts that WSJT-X's wsprcode.f90 encodes: each two minutes' audio,
  candidates in the 200 Hz window, their frequency, drift and start
  fitted to the synchronisation vector; soft bits from the symbols'
  tones, deinterleaved; the code decoded by Fano's sequential algorithm
  within a bounded number of steps; the 50 bits unpacked; a message
  whose call sign or locator does not parse dropped, as no CRC guards
  it, the spike tightening the checks if noise passes.
- **The locators**: Maidenhead's squares into a position at their
  centre, the distance and bearing from the antenna on a sphere, the
  great circle's points for the map.
- **Where it runs**: NumPy, Fano's decoder in Python unless the spike
  shows that a compiled part is needed, as DRM's Viterbi is.

### FT8 and WSPR's results

- **An entity per call sign**, both modes together: its mode, band and
  dial frequency, locator, position at the square's centre, distance
  and bearing from the antenna, signal level, time offset and audio
  frequency, its latest message, its count and when it was last heard;
  kept an hour (`ENTITIES_MAX` as every plugin); a station whose
  messages carry no locator yet has no position. Each placed station's
  great circle from the antenna in its `geometry` field, 64 points at
  most, as [An entity's geometry](#an-entitys-geometry) bounds it.
- **A message per decode**, 1,000 kept: FT8's as WSJT-X writes its
  band activity (`120430 -12  0.4 1234 ~  CQ Q1ABC HM73`), WSPR's as
  wsprd writes its spots (`1204 -24  0.7  14.097138  -1  Q7WS HJ40 37`);
  a CQ's Reply opens the Transmit part, greyed.
- **The map**: each placed station, FT8's a dot and WSPR's a diamond,
  its great circle from the antenna, both in its band's colour; the
  selected station's mark, name and great circle in the selection's
  blue, its locator's square not drawn.

### FT8 and WSPR's tab

Chosen by the owner on clickable mock-ups on 2026-12-20: layout A,
APRS's tab carried over.

- **The map first**, Stations | Journal under it, the selected station's
  details at the map's foot.
- **A line under the head**: each mode's slot with its progress and
  the seconds left, and the clock's offset, "Clock +0.4 s on 12
  stations", in amber with "set the computer's time" beyond 2 s; while no
  frequency lies within the span, what to do instead.
- **In the whole window**: the map at the left, Journal | Stations at
  the right.
- **On the iPhone, one view at a time**: Map | Stations | Journal, a
  station's sheet from the bottom edge.
- **Its settings**: FT8 and WSPR, a box each; Listen, Its channels or
  The VFO; Band hopping, Follow WSPR's band hopping and the bands, a box
  each; the journal's Save; the local outputs, WSJT-X (UDP) on 2237 and
  JSON on 8438, with the requests to transmit refused; and the Transmit
  part, greyed.

### FT8 and WSPR's saved journal and outputs

- **The saved journal**, on the core's Save, in a file per mode as
  WSJT-X's own: FT8's lines as its `ALL.TXT` writes them, with the dial
  frequency, the mode and Rx, and WSPR's as wsprd's `ALL_WSPR.TXT`; each
  layout read again from WSJT-X's files for its pull request, as facts.
  wsprd writes after the drift eight figures of its own decoder, its
  sync, pass, block size, jitter, decode type, hard errors, cycles and
  metric, which Radiolack's decoder does not measure: Radiolack writes
  the first seven columns alone, from the date to the drift, rather
  than figures it would invent.
- **WSJT-X (UDP)**, a local output of a new kind: Radiolack sends to a
  UDP port on 127.0.0.1, 2237 by default, never another address nor a
  multicast group, rather than listening. Its messages, in WSJT-X's
  network protocol, whose layout its header file `NetworkMessage.hpp`
  documents and is read as facts, no code copied: Heartbeat, Status,
  Decode, WSPRDecode, Clear and Close. What its readers send back to
  the port that Radiolack sends from is read: Reply, Free Text and Halt
  Tx, which ask WSJT-X to transmit or to change what it transmits, go
  to `transmit.request`, which refuses them, counted in the plugins
  state's `refused`; the rest is discarded.
- **JSON**, on port 8438, beside Pagers' 8437: an object per decode,
  WSJT-X's names where it has them.

### FT8 and WSPR's transmission, greyed

Built behind `transmit.ENABLED`, False, and shown greyed, as
[`outputs-and-transmit.md`](outputs-and-transmit.md)'s safeguards
require, amending its Inventory:

- **FT8's QSO**: the six standard messages from the station's call sign
  and locator, Transmit's settings: Tx1, the CQ, `CQ CALL LOC`; Tx2,
  the answer, `THEM CALL LOC`; Tx3, the report; Tx4, `R` and the report;
  Tx5, `RR73`; Tx6, `73`. Reply on a CQ of the journal fills them and
  takes Tx2 next; Auto Seq moves to the next as the other station's
  messages come, a report at once in answer to the CQ, without the
  locator, taking Tx4; Tx5 goes once, and again only when the other
  station repeats its report; Tx6, or the other station's 73 at any
  step, ends the QSO; Call CQ and Halt; the slot, even or odd, and the
  audio frequency; Stop after, the watchdog, 6 minutes by default. The
  encoder (the message packed, the CRC, the code) and the 8-tone
  modulator, written behind the gate, read back by the plugin's own
  decoder in the tests. Since pull request 9c, FT4's too: a Mode, FT8
  or FT4, for Call CQ, and a Reply in the CQ's mode, FT4's encoder and
  4-tone modulator in slots of 7.5 s.
- **WSPR's beacon**: the call sign, the locator and the power, 0 dBm
  by default, its lowest; Share of slots, 20% by default, the slots
  drawn as WSJT-X draws them; the frequency within the 200 Hz window;
  On the hopping bands, following the schedule. Its encoder and 4-tone
  modulator likewise.
- **The station**: Transmit's call sign, empty, and a locator, a new
  setting of the station, empty by default, which a press may fill
  from the antenna's position, four characters; never a default.
- **Their path**: the checks of every function (the call sign, the
  licence's bands, the channel within them, the power), then the
  refusal at `transmit.request`; past it, the audio through the voice's
  USB modulator without its chain, as SSTV's images
  (`voice.Voice.image`), one transmission at a time.
- Nothing calls them while the gate is shut; WSJT-X's UDP requests that
  would transmit reach the same refusal.
- **A limit to lift before any transmission**: an FT8 slot is decoded
  once its audio is whole for a clock 2.5 s off either way, 15.72 s
  after its start, 0.2 s after the next slot's signals begin, and the
  decoding itself takes a second or two: a QSO's answer would go out
  late. The slot must then be decoded sooner, on the audio heard so far.
  An FT4 slot's audio is whole 1.2 s before the next one's signals.

### FT8 and WSPR's band plan and suggestion

- The known frequencies, `decoder: "ft8"`, from WSJT-X's and WSPRnet's
  public documents, and IARU's where it names some, read for their pull
  request, in each region's plan, only within its amateur bands: FT8's
  and WSPR's dial frequencies from 160 m to 70 cm as the documents give
  them, FT4's from its 2019 document with its pull request, 9b.
- The suggestion, "Decode FT8 and WSPR", when the VFO or the span covers
  one; Start by itself, off by default, as every open plugin.
- WSPR's coordinated hopping schedule, the band of each two minutes of
  the hour, from a public document read for its pull request, as a
  fact, in the plugin's data rather than the band plan's.

### FT8 and WSPR's limits

- One pass per slot: no subtraction of the signals decoded nor decoding
  with what a QSO leads to expect, WSJT-X's further passes, until a
  later pull request written from the paper; a few dB short of WSJT-X
  at the weakest.
- FT8, FT4 and WSPR alone: neither JT65, JT9, Q65, MSK144 nor
  FST4.
- No upload to PSK Reporter or WSPRnet: Radiolack feeds no site; a
  program that reads its UDP output may.
- The positions are the locators' squares, about 100 by 200 km at four
  characters.
- Band hopping needs a receiver that reaches each band ticked; a band
  that it does not reach is skipped and said.
- Nothing transmits while the gate is shut.

### FT8 and WSPR's tests

- `tests/ft8_modulator.py`, written apart from the decoder and from
  ft8_lib, importing NumPy alone, as the measure loads it from its file:
  FT8's messages of fictitious stations, call signs under the Q prefix
  and locators at sea, packed from the paper, the CRC bit after bit,
  the code's generator computed from its parity-check matrix apart from
  the decoder's tables, the 8 tones with their smoothing; WSPR's
  messages from G4JNT's description, the code and interleaver bit after
  bit, the 4 tones; a busy slot, the clock off, drift and white noise at
  an SNR in 2,500 Hz, as WSJT-X reports it; and a device of the fake
  rtl_tcp program, `ft8`, which serves a band's FT8 and WSPR stations at
  their dial frequencies.
- The blocks against the modulator; the plugin end to end, the channels,
  the clock's offset, Listen on the VFO, a recording; the UDP output and
  JSON read back apart from the plugin, Reply refused and counted;
  the band hopping on its own clock; the greyed functions read back by
  the plugin's decoder, never through `transmit`;
  `tests/test_radioproc.py` for a radio in its own process. No real
  receiver, no network.

### FT8 and WSPR's spike

Measured on the owner's laptop, roamer, on the test modulator's signal:
fictitious stations, white noise, the clock off. Its rules, set with
the owner before the measure:

| Question | Passes when | If it fails |
| --- | --- | --- |
| What does it cost? | A busy FT8 slot, 50 signals, decodes within 5 s of one core; a WSPR slot, 20 signals, within 30 s; a band's channel from 2.4 MS/s takes under 8% of one core. | A compiled part, as DRM's. |
| Does it decode weak signals? | 90% of FT8's messages are found at −17 dB of SNR in 2,500 Hz, and 90% of WSPR's at −25 dB, the clock 2 s off. | The demodulator is reworked within the spike, twice at most; then the owner decides. |
| Does it invent? | Nothing is returned over an hour of noise alone. | The checks are tightened until nothing is: WSPR, without a CRC, is the risk. |

`tools/measure_plugins.py --plugin ft8` runs it, needing no receiver;
`tests/test_measure_plugins.py` runs it briefly, never reading its
figures.

### FT8 and WSPR's spike's result (2026-12-20)

Measured on the owner's laptop, roamer, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin ft8` at its defaults, in about seven
minutes, at a load of about 3: three runs, each at every SNR ten FT8
slots of 20 stations and two WSPR two minutes of 10 beacons, all 2 s
early or late, then a busy slot of each mode, then an hour of noise
alone in each mode. The blocks are `ft8`, `ft8_ldpc` and `ft8_message`
(ported from ft8_lib), `wspr` and `maidenhead`; the test transmitter,
`tests/ft8_modulator.py`, written apart from them and from ft8_lib,
sends fictitious stations' messages, call signs under the Q prefix and
locators at sea.

- **Processor time**: a busy FT8 slot of 50 stations decodes in 0.41 s
  of one core at most, within the rule's 5 s; a busy WSPR two minutes of
  20 beacons in 5.0 s, within the rule's 30 s; a band's channel, the
  core's filter from 2.4 MS/s into USB's audio, 6.2 to 7.4% of one core,
  within the rule's 8% but close to it: the core's filter takes it all,
  as Meteor-M's measure found, and several bands at once will cost as
  many channels. Fano's decoder runs in Python: no compiled part is
  needed.
- **Messages found**: with the clock 2 s off, 91.7% of FT8's at
  −17 dB, 90% reached from −17.1 dB, and 100% of WSPR's at −25 dB, 90%
  reached from −27.2 dB, within the rule's 90%. Two reworks within the
  spike: FT8's soft bits from the tones' amplitudes rather than their
  power in dB, ft8_lib's, found 4 points more at −18 dB; WSPR's
  candidates kept down to a correlation of 0.1 rather than 0.25 found
  18 of 20 beacons at −25 dB rather than 8, nothing more over the noise.
  In the busy slots, 58.7% of FT8's stations and 90% of WSPR's beacons
  are found: their SNRs reach below the threshold, and FT8's overlap in
  frequency, which one pass without subtraction leaves (FT8 and WSPR's
  limits).
- **Nothing invented**: over an hour of noise alone in each mode,
  nothing returned; over the signals, no message returned that was not
  sent.
- **The SNR reported**, apart from the rules, within 1 dB of the one
  sent at the median, in both modes: FT8's noise taken from its bins
  while the signal is off the air and its power over a symbol's share of
  the window, WSPR's noise from the band through a Hann window, the
  signals decoded left out; both first read up to 9 dB low on strong
  signals, their own power raising the noise.
- **Sources**: G4JNT's "The WSPR Coding Process", reached over plain
  HTTP, gives the first message, the code, the interleaver and the
  synchronisation vector, which the decoder's matches; the second
  message, its locator of six and its call sign's hash, which G4JNT does
  not describe, comes from the facts that WSJT-X's wsprcode.f90 encodes,
  none of its code copied.

### FT4's spike

FT4 shares FT8's message and code; its signal differs: 105 symbols of
48 ms, four tones 20.833 Hz apart, GFSK of BT 1.0, about 83 Hz wide, a
ramp symbol at each end, four different Costas arrays of four symbols,
87 data symbols of two bits, the message XORed with a pseudo-random
sequence before the CRC, in slots of 7.5 s ("The FT4 and FT8
Communication Protocols", QEX, July and August 2020). Its spike, pull
request 9a, measures FT4's decoder before the plugin takes it, on the
test modulator's signal, as FT8's did. Its rules, set with the owner on
2026-12-21 before the measure:

| Question | Passes when | If it fails |
| --- | --- | --- |
| What does it cost? | A busy FT4 slot, 50 signals, decodes within 2.5 s of one core, a third of its 7.5 s as FT8's rule is of its 15 s. | A compiled part, as DRM's. |
| Does it decode weak signals? | 90% of the messages are found at −13 dB of SNR in 2,500 Hz, the clock 1 s off. | The demodulator is reworked within the spike, twice at most; then the owner decides. |
| Does it invent? | Nothing is returned over an hour of noise alone. | The checks are tightened until nothing is. |

The sensitivity's threshold follows FT8's: the paper's Table 5 gives
one pass of belief propagation on single symbols 50% of the messages
at −19.6 dB in FT8 and −15.3 dB in FT4; FT8's decoder found 90% at
−17.1 dB, 2.5 dB above its figure, which puts FT4's near −12.8 dB. The
owner first chose −14 dB, from WSJT-X's −17.5 dB with every pass,
then −13 dB once that comparison was corrected.

`tools/measure_plugins.py --plugin ft4` runs it, needing no receiver;
`tests/test_measure_plugins.py` runs it briefly, never reading its
figures.

### FT4's spike's result (2026-12-21)

Measured on the owner's laptop, roamer, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin ft4` at its defaults, in about four
minutes, at a load of about 1: three runs, each at every SNR ten slots
of 10 stations, all 1 s early or late, then a busy slot of 50 stations,
then an hour of noise alone. The decoder is `ft4`, FT4's layout ported
from ft8_lib and run by `ft8`'s decoder (`ft8.Protocol`); the test
transmitter, `tests/ft8_modulator.py`, sends FT4 written from the paper,
apart from the decoder and from ft8_lib.

- **Processor time**: a busy slot of 50 stations decodes in 0.30 s of
  one core at most, within the rule's 2.5 s; a slot of 10, 0.32 s at
  the median. FT4's channel is FT8's, whose cost FT8's measure gives.
- **Messages found**: with the clock 1 s off, 97.0% at −13 dB, 90%
  reached from −13.5 dB, within the rule's 90%. One rework within the
  spike: ft8_lib's waterfall of two steps a symbol and two bins a tone
  found 73% at −13 dB, and 100% where each signal sat on its grid; four
  steps a symbol and four bins a tone place the candidates closer and
  found the 97%, for little more processor time. In the busy slot,
  43.3% of the stations are found: 50 signals 83 Hz wide cannot fit
  apart in 2.7 kHz, and one pass without subtraction leaves those that
  overlap (FT8 and WSPR's limits).
- **Nothing invented**: over an hour of noise alone, nothing returned;
  over the signals, no message returned that was not sent.
- **The SNR reported**, apart from the rules, 1 dB above the one sent
  at the median, from −1 to +3 dB.
- **FT4's frequencies**, for pull request 9b: "The FT4 Protocol for
  Digital Contesting" (K1JT, K9AN and G4WJS, 2019-04-22), the
  protocol's first public document, suggests the default dial
  frequencies 3.595, 7.090, 10.140, 14.140, 18.104, 21.140, 24.919,
  28.180, 50.318 and 144.170 MHz; the QST article of 2017 that gave
  FT8's predates FT4. Three have changed since
  ([Where FT8 and WSPR's audit stands](#where-ft8-and-wsprs-audit-stands-2026-12-24)).

### FT4's decisions (2026-12-21 and 2026-12-22)

Taken with the owner after the spike, one question at a time:

- **Reception, then FT4's QSO greyed**, in two pull requests: 9b takes
  FT4 into the plugin, received only; 9c adds an FT8 or FT4 choice to
  the QSO, built behind the gate with FT4's encoder and modulator.
  Set aside: FT4 received alone; both in one pull request.
- **The plugin named "FT8, FT4 and WSPR"**, its id still `ft8`, so that
  saved settings, `--decode ft8` and the outputs stay; **FT4** a box
  beside FT8 and WSPR, **ticked by default**.
- **FT4's dial frequencies** from "The FT4 Protocol for Digital
  Contesting" (2019): 80 m to 6 m, and 2 m's **144.170 MHz for FT4
  alone**, FT8 still without 2 m; on 40 m, FT4's 7.090 MHz lies on the
  SSB QRP centre's line, and two of the plans' lines may not stand
  within 100 Hz of each other: **one line for both**, "SSB QRP centre,
  FT4", in LSB, which names the plugin. Since 2026-12-24, 80 m, 40 m
  and 20 m take WSJT-X's frequencies, and 40 m's a line of its own
  ([Where FT8 and WSPR's audit stands](#where-ft8-and-wsprs-audit-stands-2026-12-24)).
- **Band hopping's window widened to 60 kHz** above the WSPR dial, from
  40 kHz, as 10 m's FT4 dial lies 55.4 kHz above it.
- **FT4 on the map as a small square**, beside FT8's dot and WSPR's
  diamond; the mock-ups approved as they were.

### Where FT8 and WSPR stands (2026-12-21)

- **Pull requests 1 and 2**: the design, and the spike, whose result
  is above.
- **Pull request 3, several channels for one plugin**: the core's input
  `channels` (`core.Plugin.channels`). A plugin names its channels from
  its settings and the band plan's known frequencies that name it, each
  with its name (`BandPlan.decoder_frequencies`), which its run reads
  at each block, so that a new plan's come at once; each channel
  carries a label, what its decoder knows it by. Those within the span
  are filtered, a filter each, as a `channel` plugin's, as the spike
  found one filter a band cheap enough, `MAX_DECODED` of them at most,
  six, each counting for one (LoRa's count by their cost), the lowest first, as each filter costs 6 to 7% of one core from
  2.4 MS/s and six fit the bands that 8 MS/s spans; one decoder takes one block of
  each in turn, the block naming its channel (`Block.channel`). They
  share one rate, unless the plugin takes several, as LoRa does, and no
  two are the same, `MAX_CHANNELS` named at most, 256 since LoRa's pull
  request 3: a plugin that gives others stops. None within the span, the plugin
  waits, saying why; none named, likewise. Such a plugin may reserve its
  receiver, Listen's VFO then going to its channels, and decodes those
  of its channels that a recording holds, refused where it holds none;
  none of its channels is recorded. The plugins state lists them
  (`channels`). FT8 and WSPR's, since pull request 4a, takes them.
- **Pull request 4a, the plugin in the engine** (2026-12-21):
  `plugins/ft8plugin.py`, the plugin `ft8`, FT8 and WSPR, of the open
  family. Listen's Its channels, its default, takes the core's
  `channels`: the band plan's known frequencies that name it, each a
  dial whose name says its mode (`mode_of`), those of the modes ticked,
  FT8 and WSPR, a box each, a channel each 3,200 Hz wide centred
  1,500 Hz above the dial at 12 kS/s, labelled by its mode, the band
  plans' since pull request 5; while none lies within the span, it
  waits, saying so.
  Listen's The VFO takes the VFO's channel, its frequency the dial, both
  modes ticked sought there. Each channel's samples become USB's audio,
  kept against the clock (`_Stream`); each slot of UTC, FT8's 15 s and
  WSPR's even minutes, is cut once whole, from `SEARCH_S` before its
  signals, and decoded by `ft8` and `wspr` in a thread of its own,
  24 slots waiting at most, the oldest let go and logged (`_Work`), a
  recording's slots decoded at once in the plugin's thread. A message's
  `dt_s` is its start against the slot by the computer's clock; their
  median over the latest two minutes, once five came, moves the next
  slots (`Ft8Decoder.offset_s`), which no core change needed, the tab of
  4b showing it from the messages; each slot's cut and the median have
  changed since
  ([Where FT8 and WSPR's audit stands](#where-ft8-and-wsprs-audit-stands-2026-12-24)).
  A message per decode, its line as
  WSJT-X's band activity or wsprd's spots; an entity per call sign, its
  sender, kept an hour, with its band, its count of decodes, counted on
  through new settings, and, from its locator, its position, distance
  and bearing. Its views are the generic map, table and journal. `--decode ft8` starts it on its channels. The fake rtl_tcp's `ft8`
  device serves `tests/ft8_modulator.py`'s `Band`, three stations in
  every slot and two beacons every even minute at 6 m's dials, its
  samples paced on the clock (`FakeRtlTcp`'s `paced`), which
  `tests/test_radioproc.py` and `tests/test_watch_plugin.py` decode.
- **Pull request 4b, its tab** (2026-12-21), layout A as the owner chose
  it: the generic map, table and journal of a plugin whose views name a
  map, the map first with Stations | Journal under it, beside it over
  the whole window, Map | Stations | Journal on one view, so that no
  layout of its own was needed. The station keeps its latest alone, its
  call sign, mode, band, or its dial outside every band, message, level,
  a beacon's power, decodes and locator, the message's audio frequency,
  time offset and drift staying in its line; its map's shape, `point`
  for FT8, `diamond` for WSPR, a new shape of `web/shapes.js`, in its
  band's colour, `band-20m` (`band_colour`), fifteen colours of
  `shapes.COLOURS`, each 3:1 against the halo as `tests/test_shapes.py`
  computes; and, once placed with the antenna's position known, the
  great circle from the antenna in its `geometry`, a line of 64 points,
  the core's bound, drawn in that colour. The table leaves the latitude
  and longitude to the map where the locator says where
  (`plugins.js`'s `tableColumns`). `web/ft8tab.js` gives the line under
  the head, `#pane-slots`: each mode decoded, its slot of UTC, its share
  gone and the seconds left, then the clock, the median of the latest
  two minutes' `dt_s`, as the plugin's, "Clock +0.4 s on 12 stations",
  amber beyond 2 s, "corrected · set the computer's time", or, on its
  channels with none within the span, what to do; the head names the
  frequencies within the span, "FT8 14.074 · WSPR 14.0956 MHz"; and the
  map's legend, the bands heard and the modes, which `MapView.setLegend`
  draws at the map's top left. Decode's line and its start say the
  `channels` input in words, from the plugins state's `channels`, which
  `stream.js` decodes.
- **Pull request 5, its band plan and suggestion** (2026-12-21): the
  conventional dial frequencies of FT8 and WSPR that Table 1 of "Work
  the World with WSJT-X, Part 1" (QST, October 2017, by WSJT-X's
  authors) gives the world over, 160 m to 6 m, known frequencies named
  `FT8` and `WSPR` in USB with `decoder: "ft8"`, the same in the four
  plans, each within their amateur bands (band-plan.md, Sources). No
  document read gives 60 m's, 4 m's, 2 m's or 70 cm's: they are left
  out, the WSJT-X User Guide's table a partial screenshot and IARU
  Region 1's VHF Handbook naming none, rather than taken from
  secondary pages or from WSJT-X's own frequency list, another
  program's band plan. Listen's Its channels now decodes them. The
  suggestion, "Decode FT8 and WSPR", shows while one of them lies
  within the span by the channels' margin, 12.5 kHz from its edges
  (`suggestions.js`, a plugin of several channels), and names no
  frequency, as a press decodes every dial within the span: it sets
  Its channels, FT8 and WSPR (the plugin's `suggested`), whatever
  Listen and the boxes said.
- **Pull request 6a, its saved journal and JSON** (2026-12-21): the
  core's journals in parts ([Saved journals](#saved-journals)), the
  format `WSJT-X`, without the common head, its lines holding their
  time, and FT8 and WSPR's journal in two parts, `ft8` and `wspr`:
  FT8's lines as WSJT-X's `ALL.TXT` (`all_txt_line`), the slot's start
  `YYMMDD_HHMMSS`, the dial in MHz to the kilohertz, `Rx`, the mode
  padded to six, then the band activity's columns without its tilde;
  WSPR's as wsprd's `ALL_WSPR.TXT`, its first seven columns
  (`all_wspr_line`), read in WSJT-X's sources at the commit that
  `WSJTX_COMMIT` names, `mainwindow.cpp`'s `write_all` and `wsprd.c`,
  as facts. Its local output JSON on port 8438, an object per message,
  `time`, `mode` and `dial_hz`, then the fields of WSJT-X's network
  messages Decode and WSPRDecode, read in `NetworkMessage.hpp`, in
  Radiolack's names (`json_line`).
- **Pull request 6b, WSJT-X (UDP)** (2026-12-21): the core's UDP
  outputs, `LocalOutput`'s `kind`, `udp`, and its `session`, a
  `DatagramSession` that writes a block's frames, its pulses every
  `pulse_s` and its last datagrams, and reads what comes back;
  `outputs.DatagramSender` sends from a port of its own on 127.0.0.1,
  connected to the port chosen on 127.0.0.1, the address a constant
  that no setting names, never a broadcast nor a multicast group, a
  datagram while nothing listens lost without a word, one that comes
  back malformed left unread and logged at most once a minute, its
  content never; the hello's outputs carry their `kind`, which the
  settings' status reads, "Sends to 127.0.0.1:2237". FT8 and WSPR's
  output `wsjtx`, port 2237 (`WSJTX_PORT`): `plugins/wsjtx.py` writes
  WSJT-X's messages of schema 3 from `NetworkMessage.hpp`, as facts,
  each mode a WSJT-X of its own, `Radiolack FT8` and `Radiolack WSPR`,
  its Heartbeat and Status at its first message and every 15 s, a
  Status again when its dial moves, saying a receiver without a call
  sign that never transmits, its messages as Decode and WSPRDecode, off
  air from a recording, and Clear and Close as the output closes. Of
  what comes back, Reply, Halt Tx and Free Text, checked whole, go to
  `transmit.request` under the origin `wsjtx`, which refuses them and
  counts them for `refused`, their content neither kept nor logged;
  every other message, Configure included, which prepares a
  transmission without making one, is discarded, as WSJT-X's rule for
  the types it does not know.
- **Pull request 7, band hopping in reception** (2026-12-21): the
  core's `Plugin.hops`, a reservation that follows the clock, a `Hop`
  of the reservation now and the next with its slots' start, and
  `Reservation.label`, the band's name; the host asks a plugin that
  hops and holds the receiver for it at each tick, once a second, and
  moves the receiver in place when it changes, through the radio's
  reservation as a plugin's own settings do, a refusal keeping the
  receiver where it was and the plugins state's `hop` naming the band
  skipped and why until the clock gives another, `hop` saying too why
  its settings give no receiver to reserve; a pass that suspends it
  stops its hops, the plugin taking the reservation of the time back
  at its end, and no scan nor calibration starts while it holds the
  receiver; releasing it brings the receiver home. FT8 and WSPR's
  schedule (`HOPPING_BANDS`), read in WSJT-X's
  `WSPR/WsprTxScheduler.cpp`, `next_hopping_band`, and
  `WSPR/WSPRBandHopping.cpp`, `coordinated_bands`, at `WSJTX_COMMIT`,
  as facts: the band of each two minutes of UTC, (minute mod 20) div 2
  among 160, 80, 60, 40, 30, 20, 17, 15, 12 and 10 m, each with its
  WSPR dial, 60 m none, the band plans leaving it out. Follow WSPR's
  band hopping, off by default, and a box per band but 60 m, ticked by
  default, under Band hopping; Reserved refused while the box is off,
  or no band is ticked, the owner's choice over a band of its own to
  reserve without hopping. The receiver centred 100 kHz below the
  band's WSPR dial (`RESERVED_OFFSET_HZ`), every FT8 and WSPR dial of
  the band within 51 kHz below it and 36 kHz above it, at the first of
  AIS's rates that it takes; moved `HOP_LEAD_S`, 3.5 s, before each
  even minute, after the WSPR slot that ends and before the FT8 and
  WSPR slots that begin, FT8's last slot of each two minutes lost, a
  slot begun on another band never decoded. A band unticked, absent or
  refused keeps the receiver on the band before, the owner's choice
  over another band drawn at random as WSJT-X does. The line under the
  tab's head: "Hopping: 40 m, 20 m at 12:10", a band skipped in amber
  with why, and, the box on without a reserved receiver, that it moves
  nothing then; the Start choices of a plugin of several channels that
  reserves, "This receiver, reserved", refused saying why while its
  settings give none. `--decode ft8` reserves the receiver when its
  saved settings follow the band hopping, and runs on its channels
  otherwise, as before.
- **Pull request 8a, FT8's QSO, greyed** (2026-12-21):
  `ft8send`, behind the gate: the standard message's 77 bits packed
  from the QEX paper's Table 1, standard call signs alone, a prefix, a
  suffix, a hash or 3X's packing refused, the reports from -30 to
  +49 dB; the CRC; the code's parity bits from a generator that
  Gaussian elimination finds from ft8_ldpc.py's parity-check matrix;
  the tones; GFSK of BT 2.0, the phase continuous, its ends ramped;
  the six messages, Tx1 to Tx6 as listed above; `Qso`, on its caller's
  clock, which decides and sends nothing: Call CQ and Reply alone arm
  it, Reply reading its CQ's sender's call sign alone, packed and read
  back through ft8_message.py, and answering in the other parity's
  slots with the SNR heard as the report; Auto Seq moves on while armed
  only; Halt, the end of the QSO and Stop after, counted from the last
  Call CQ or Reply, Auto Seq's steps not holding it off, disarm it.
  `send` refuses first, off, without a standard call sign or a locator
  of four characters, outside the QSO's slots, or the signal's 50 Hz
  outside the licence's bands, then through `transmit.request`; past
  it, `voice.Voice.image` with its `function`, `ft8`, USB at the dial
  without the chain, and without the automatic identification, as every
  message carries the call sign. `transmit.Station.locator`, empty,
  never logged nor in a problem report, which Settings' Transmit part
  shows greyed with From the antenna's position. The plugin declares
  QSO with its defaults as text, and a CQ from a standard call sign
  carries `reply`, its journal's Reply, as APRS's messages do. The
  owner chose no mock-ups: the parts take the greyed Transmit parts'
  form. Tests read the audio back through the plugin's decoder, alone
  and through the voice's USB and demod's, compare the codewords and
  tones with the test modulator's, and drive the QSO on their clock.
- **Pull request 8b, WSPR's beacon, greyed** (2026-12-21):
  `wsprsend`, behind the gate: the standard message's 50 bits, a
  standard call sign, a locator of four characters and the power
  announced, 0 to 60 dBm ending in 0, 3 or 7, packed from G4JNT's
  description; the convolutional code, the interleaving and the sync
  vector as `wspr` reads them; the four tones, 1.4648 Hz apart, the
  phase continuous. The power announced is a figure of the message: it
  never sets the transmitter, whose gain, were it ever set, would be
  the station's Power, at its lowest by default. `Beacon` draws the
  slots on its caller's clock and random generator, by WSJT-X's rule
  for 25% or less, read in `WSPR/WsprTxScheduler.cpp` as a fact: each
  two hours a table of sixty slots, the first never taken, the next
  after each taken coming `1 + int(100/share - 2 + 3x)` slots later, x
  drawn in hundredths below 1; the owner kept 0 to 25% as the whole
  range, WSJT-X's tables above it left out. `send` refuses first, off,
  without a standard call sign or a locator, in a slot not drawn, off
  the hopping's band while On the hopping bands is on, or the signal
  outside the licence's bands, then through `transmit.request`; past
  it, `voice.Voice.image` with its `function`, `wspr`, USB at the dial,
  without the chain or the automatic identification. The plugin
  declares WSPR beacon with its defaults as text. Tests read the audio
  back through the plugin's decoder, alone and through the voice's USB
  and demod's, compare the bits and symbols with the test modulator's,
  and draw the slots from a seeded generator.
- **Pull request 9a, FT4's spike** (2026-12-21): `ft4`, FT4's layout
  ported from ft8_lib, run by `ft8`'s decoder, now on a mode's layout
  (`ft8.Protocol`), FT8's unchanged; the test modulator's FT4; the
  measure, `--plugin ft4`, whose result is above: every rule passes.
  The plugin takes FT4 in pull request 9b.
- **Pull request 9b, FT4 in the plugin** (2026-12-22): FT8, FT4 and
  WSPR, its decisions above. FT4's channels, a slot of 7.5 s each cut
  whole and decoded by `ft4.Decoder`, which shares FT8's call signs
  heard, its line and `ALL.TXT`'s with FT4's `+` and mode, in the same
  journal part as FT8's (`PARTS`), its JSON lines and WSJT-X's Decode
  in a WSJT-X of its own, `Radiolack FT4`; the tab's line shows its
  slot to the half second; the map's `square`. The QSO stays FT8's
  until 9c. The fake rtl_tcp's `ft8` device sends FT4 stations at 6 m's
  50.318 MHz too. In the same pull request, Status's T/R period becomes
  not applicable in every mode, where it gave 15 s in FT8 and 120 s in
  WSPR: WSJT-X hides its T/R period box in FT8, FT4 and WSPR and then
  sends it so (`mainwindow.cpp`'s `statusUpdate` and `displayWidgets`).
- **Pull request 9c, FT4's QSO, greyed** (2026-12-22): the owner's
  choices, one question at a time: a **Mode** setting in QSO, FT8 by
  default, or FT4, Call CQ's, rather than a second function; a
  **Reply** in the mode of the CQ heard, whatever Mode says, as WSJT-X
  answers where it listens, Auto Seq moving on the QSO's mode's
  messages alone; no mock-ups, the setting taking the greyed parts'
  form. `ft8send`'s FT4, from the QEX paper: the 77 bits XORed with
  FT4's sequence before the CRC, FT8's code, the 105 tones
  (`ft4.tones_of`), GFSK of BT 1.0 with its ramp symbols ramped over
  their length, 83 Hz wide, its audio frequency up to 2,917 Hz, in
  slots of 7.5 s (`Layout`); `send` hands it to `transmit.request`,
  which refuses it, and past it to `voice.Voice.image` as `ft4`, which
  the log names. Tests read it back through the plugin's FT4 decoder,
  alone and through the voice's USB and demod's, and compare its
  codewords and tones with the test modulator's.

### Where FT8 and WSPR's audit stands (2026-12-24)

The plugin's audit found seventeen points, all answered:

- **The messages that are not read** (FT8-15, 2026-12-25): README.md
  says so, rather than reading them for now. `ft8_message.unpack` drops
  Field Day's, the RTTY Roundup's and the European VHF contests'
  exchanges, and DXpedition mode's messages to two stations at once:
  no line, no station. `wspr.unpack` drops the message that gives a
  call sign with a prefix or a suffix, so that the beacon's other
  message, its call sign by its hash alone, shows as `<...>` with its
  locator and power, and gives no station.
- **The hopping unticked while reserved** (FT8-12, 2026-12-25).
  Unticking Follow WSPR's band hopping, or the last band ticked, while
  the receiver is reserved for it was refused by asking to tick it. It
  stays refused, the receiver being reserved for the hopping alone, but
  the refusal says to release the receiver first
  (`PluginHost._move_held`).
- **Slots after a loss** (FT8-02). A channel's audio followed the clock
  by a twentieth of each block's lateness, whatever made the block late:
  after a loss under half a second, or a computer held up for longer,
  whose blocks come late with nothing missing, the audio stood in the
  wrong place for seconds, and so did the slots cut meanwhile. Now the
  samples' count places it (`_Stream`): what `Block.lost_s` says is
  missing ([Lost samples](#lost-samples-2026-12-24)), or what the times
  of a recording's blocks show beyond 20 ms (`HOLE_S`), is filled with
  silence up to 3 s (`GAP_S`), more starting again. The clock moves it by
  the earliest blocks alone, never by a late one: at once for a block
  earlier than the count says, and the other way by the least lateness
  over 2 s of audio (`FOLLOW_S`); a move beyond half a second
  (`TOLERANCE_S`), the clock having been set, finds the slots again. Of
  the test modulator's stations, 20 in a slot, FT8 found none after a
  loss of 0.2 to 0.4 s and FT4 none after one of 0.1 to 0.4 s, nor
  either after the computer was held up for 0.55 to 2 s; both now find
  the 20 after any loss up to 1 s and any hold-up up to 2 s, live and
  from a recording.
- **Slots whose audio stops** (FT8-07). A slot was decoded with 2.5 s of
  audio after its signals' end, the margin of its search, and lost
  without it. Once audio ended 2 s ago (`LATE_S`), as when the receiver
  hops to another band, or with the recording that it comes from, the
  slots whose signals are over are decoded, silence in place of the
  rest: a recording's last FT8 slot from 13.2 s after its start rather
  than 15.7 s, and WSPR's beacons of the band that the hopping leaves
  with a clock 2.4 s ahead, where they were lost from 1.8 s. Its limits:
  on a recording, new settings within those last 2.5 s, or, on a
  receiver, a computer held up for more than 2 s then, put silence there
  too, which may cost the stations that started more than a second late.
- **The VFO's slots** (FT8-08). Listen's The VFO kept an audio for each
  frequency, to the hertz, and each set of modes: moving the VFO by 1 Hz
  or ticking a mode lost the slot under way, and Follow, which moves the
  VFO ten times a second, every message of a satellite's pass. One audio
  now goes on, whatever the modes ticked, while the VFO moves by 50 Hz
  at once at most (`VFO_MOVE_HZ`); a message's dial is the VFO's in the
  middle of its slot's signals.
- **The clock's offset** (FT8-16) was the median of the latest two
  minutes' messages, five at least: a station heard in every slot could
  set it alone, and once the computer's clock was set right, the
  messages dated by the old one kept their weight for minutes. It is
  now the median of each station's latest, three stations at least
  (`OFFSET_COUNT`), forgotten once the clock is set; the tab counts the
  stations, "Clock +0.4 s on 12 stations".
- **The SNR beside silence** (FT8-10) read up to 7 dB too high where
  silence stood in place of a slot's missing audio, as in the first slot
  after Start: the signal and the noise are now taken where there was
  audio alone (`ft8.sounding`).
- **What no station sends** (FT8-11). A false decode whose CRC passes by
  chance gave a message, and a station: WSJT-X's own rules, read in its
  `packjt77.f90` as facts, now refuse a call sign with a blank inside, a
  CQ followed by R, a report, RRR, RR73 or 73, and a CQ from a call sign
  known by its hash, and the call signs of what is refused are not kept.
  A report field beyond +50 reads from -50 to -31 dB, as WSJT-X's; one
  beyond that, which WSJT-X shows, is refused too.
- **A sender known by 12 bits** (FT8-16). A nonstandard message gives
  one of its two call signs by a hash of 12 bits, which others share: of
  the call signs never heard, 2.7% fall on another once 100 are kept,
  and 21% once 1,000 are. The message still names it between angle
  brackets, as WSJT-X does, but it gives no station any more.
- **Portugal's CQ call signs** (FT8-14), CQ7ABC and the like, were taken
  for a CQ: the journal's Reply, and the greyed QSO's, answer a CQ alone
  (`ft8_message.calls_cq`).
- **WSJT-X (UDP)'s Status** (FT8-03) went at a mode's first message and
  when its dial moved, not every 15 s. GridTracker leaves out the
  messages of a WSJT-X whose Status it has not received: opened after
  Radiolack, it showed nothing. A Status now follows each Heartbeat.
- **The work** (FT8-16): keeping two minutes of audio cost 2.4% of a
  core for each WSPR channel, and costs 0.15%, its blocks no longer
  copied together at each one; the slots let go while the processor is
  behind are logged as the core's queues log theirs. Left as it is: on a
  paired device, the line of the slots follows that device's clock.
- **A recording, from Decode** (FT8-04): the engine decoded a recording
  that holds one of a plugin's several channels, but "On a recording…"
  never offered one to FT8 nor to LoRa, `plugins.js`' `recordingInput`
  knowing the receiver and one channel alone. It now lists those that
  hold one of them
  ([Where decoding a recording stands](#where-decoding-a-recording-stands-2026-12-19)).
- **More frequencies than it decodes** (FT8-06, LORA-11): the head and
  the slots named every frequency within the span, where the engine
  decodes the first six alone: 160, 80 and 40 m at 6 MS/s hold eight.
  LoRa's line counted those left out, but not the channels that need
  more samples than the receiver gives: Meshtastic's, at 500 kS/s,
  showed as decoded at 300 kS/s. Both tabs now follow the engine's rule
  (`plugins.js`' `channelsWithin` and `firstDecoded`, which the tests
  compare with `core`'s), name the channels decoded alone and say in
  amber how many are left out: FT8's to untick a mode for them, LoRa's
  with the sample rate that they need.
- **A clock too far off** (FT8-09): beyond 2.5 s, or 1.25 s for FT4,
  nothing is decoded, so nothing measured the clock and the tab stayed
  silent. Once it has shown no message for five minutes, which it counts
  itself, as the engine gives no start, its line says in amber: "Nothing
  decoded yet: a quiet band, or the computer's clock more than 2.5 s
  off."
- **The greyed QSO's endings** (FT8-13): Auto Seq ignored a report sent
  at once in answer to its CQ, and went on calling, ignored a 73 in
  place of RR73, and repeated RR73 until Stop after when no 73 came. It
  now follows the three
  ([FT8 and WSPR's transmission, greyed](#ft8-and-wsprs-transmission-greyed)),
  whose last point says what would still make its answers late.
- **Rates without FT8** (FT8-01): at 5, 7 and 8 MS/s the channels came
  0.8% off 12 kS/s, and the plugin waited; they now come at that rate
  ([Inputs](#inputs)).
- **FT4's frequencies on 80, 40 and 20 m** (FT8-05): 3.575, 7.0475 and
  14.080 MHz in the four plans, WSJT-X's own, rather than the 3.595,
  7.090 and 14.140 MHz that its authors suggested in 2019 and that
  WSJT-X no longer gives: the owner's choice, an exception that stops
  at these three (band-plan.md, What could not be checked). 7.090 MHz
  is the SSB QRP centre alone again.
- **The documents** (FT8-17): this design named 64 channels at most and
  a square outlined on the map, and the manual page said that
  `--decode ft8` never tunes the receiver, which it does while its saved
  settings follow the band hopping.

### FT8 and WSPR's pull requests

1. This design, with its decisions in [`scoping.md`](scoping.md) and
   the amended Inventory of
   [`outputs-and-transmit.md`](outputs-and-transmit.md).
2. The spike: `tests/ft8_modulator.py`, the decoding blocks (FT8 ported
   from ft8_lib, WSPR, the locators), the measure and its rules.
3. The core: several channels for one plugin, in the engine and the
   protocol.
4. The plugin, in two: 4a, the engine, the stations and the journal,
   the clock's offset, Listen, `--decode ft8`, the fake rtl_tcp's
   device and `tools/watch_plugin.py`; 4b, its tab, layout A, the great
   circles on the map.
5. The band plans' frequencies, in the four plans, and the suggestion.
6. The saved journal and the local outputs, in two: 6a, the saved
   journal, a file per mode, the core's journals in parts, and JSON;
   6b, WSJT-X (UDP), a local output of a new kind.
7. Band hopping in reception.
8. The transmission, greyed, in two: 8a, FT8's QSO, the messages, Auto
   Seq, the encoder and modulator, and the station's locator; 8b,
   WSPR's beacon with band hopping.
9. FT4, in the same plugin, in three: 9a, its spike; 9b, its
   reception; 9c, its QSO, greyed.

### FT8 and WSPR's done when

The owner, on roamer with an antenna for shortwave, the RTL-SDR V3 in
direct sampling or the RSPdx-R2, starts FT8 and WSPR from the
suggestion on 20 m or 40 m, and sees the stations within reach in the
table, the journal and on the map with their lines, the calls that a
public site such as PSK Reporter gives as heard near the owner at that
time, the clock's offset shown; on the desktop and the iPhone; saves a
journal; follows WSPR's band hopping with the receiver reserved; and
sees the transmission's settings greyed.

## LoRa, the tenth plugin

Designed with the owner on 2026-12-23, one question at a time, after
0.48.0. It decodes what LoRa's chirps carry: LoRa APRS, the amateur
stations' positions and messages; Meshtastic, the mesh of small radios;
LoRaWAN, the networks of connected objects; and, for any other LoRa
frame, that it was heard, where and how strongly. It brings what no
plugin had: a chirp spread spectrum demodulator, channels of several
widths at once, and keys that the user types, the first and only
decryption in Radiolack.

### LoRa's decisions (2026-12-23)

Taken with the owner, in this order:

- **A generic plugin**, nothing in it specific to one user's or one
  maker's devices: a private protocol over LoRa shows raw, as any
  unknown format does.
- **Three formats, one after the other**: LoRa APRS, then Meshtastic,
  then LoRaWAN; any other LoRa frame shown raw, with its frequency,
  settings and level.
- **Decryption with a key that the user types, for LoRa alone**: a
  Meshtastic channel's or a LoRaWAN device's. Radiolack never guesses a
  key, tries a list of them nor breaks one. This amends, for this plugin
  alone, the rule of 2026-12-03 that nothing encrypted is decrypted,
  which stays every other plugin's, and the roadmap's entry of
  2026-12-14, which left LoRaWAN's payloads and Meshtastic out
  ([Decisions](#decisions), [Private correspondence](#private-correspondence)).
- **Transmission: LoRa APRS alone**, in the clear, on the amateur bands,
  built behind `transmit.ENABLED` and shown greyed. Meshtastic, LoRaWAN
  and anything else are received only, without even a greyed function.
- **Meshtastic's default channel**, whose key is published, a box of its
  own, unticked at first; ticked, its messages are read without typing
  a key. Set aside: read by default; not offered.
- **The known channels, all at once, and one free channel**: every
  known channel of the formats ticked within the span, as FT8's, plus
  one channel whose frequency, bandwidth and spreading factor the user
  types; the spike may bound how many are decoded at once. Set aside:
  one channel at a time.
- **The messages everywhere, the keys here alone**: what is decrypted
  shows on this computer and on the paired devices; the keys are typed
  on this computer alone, kept in a file that the user alone reads,
  never shown again once saved (their names only, to replace or remove)
  and never sent to a paired device; neither goes in the log or in a
  problem report. Set aside: the content on this computer alone.
- **One tab, LoRa, for every format**: its table grouped by format, its
  map and its journal, LoRa APRS's stations included, read with APRS's
  existing reader and without starting APRS; a station heard both ways
  shows in both tabs. Set aside: LoRa APRS in APRS's tab.
- **A saved journal and local outputs**, all off at first, on 127.0.0.1
  alone: APRS's frames for APRS programs, LoRa APRS's alone, and JSON,
  every frame. What is decrypted is written there in the clear once the
  user turns them on, as Pagers' pages are. Set aside: never writing it.
- **At first, LoRa APRS alone is ticked**: Meshtastic and LoRaWAN stay
  unticked beside the line on private correspondence, as ISM's tyres and
  meters; the suggestion's button shows on LoRa APRS's frequencies
  alone; the free channel is off until a frequency is typed. Set aside:
  the three ticked.
- **Semtech's patents, a risk taken knowingly** ([What LoRa
  is](#what-lora-is)): the owner goes on as planned, after the facts
  found. Set aside: reception alone, without a LoRa modulator in the
  code; waiting for legal advice.
- **LoRaWAN's session keys and its AppKey**, the owner's choice over the
  session keys alone, knowing that the AppKey needs the whole join
  heard, the network's answer included, and more code.
- **The receiver reserved too, with a Band setting**, the owner's choice
  over the span alone.
- **APRS's five transmit functions for LoRa APRS** ([LoRa APRS's
  transmission, greyed](#lora-aprss-transmission-greyed)). Set aside:
  the beacon and the messages alone.
- **A spike first, its three rules set before the measure**
  ([LoRa's spike](#loras-spike)). Set aside: 90% of the frames at the
  chips' own limit; at 3 dB above it.

What these leave open is this design's own choice, told to the owner
with its pull request: the open family with the private one's rules on
errors, the keys' file, the ports, the channels' order, the limits.

### What LoRa is

- **A plugin, `lora`**, named LoRa, of the open family, as LoRa APRS is
  meant to be heard by all; its Meshtastic and LoRaWAN settings sit
  under a heading of their own with the line on private correspondence,
  and what they give keeps that family's rules ([LoRa's
  privacy](#loras-privacy)).
- **The modulation**: each symbol a chirp that sweeps the bandwidth,
  shifted cyclically by one of 2^SF values, SF, the spreading factor,
  from 7 to 12, over 2^SF / bandwidth seconds; a preamble of plain
  chirps, two symbols of a sync word, two chirps and a quarter the other
  way, then a header, whose length, coding rate and CRC flag a checksum
  guards, and the payload, whitened, interleaved diagonally, Gray coded
  and guarded by a Hamming code of 4/5 to 4/8 and, most often, a CRC of
  16 bits.
- **Its sources**: Semtech published no full description of this layer.
  The spike's decoder is ported from gr-lora_sdr (EPFL,
  github.com/tapparelj/gr-lora_sdr, at commit 862746d, read on
  2026-12-23), whose LICENSE file is the GNU GPL version 3 and whose
  MANIFEST.yml and CITATION.cff say GPL-3.0-or-later, compatible with
  Radiolack's; its notice goes in the module's docstring and in
  `packaging/copyright`. Its files are read again one by one before
  each is ported, as they carry no header of their own.
- **Patents**, as facts read on Google Patents on 2026-12-23, without
  legal advice: EP2449690B1 (filed 2010-07-02) claims a demodulator that
  multiplies by the conjugate chirp and takes a discrete Fourier
  transform, and EP2763321B1 (filed 2013-02-05) a receiver of cyclically
  shifted chirps, what the decoder designed here does; twenty years from
  their filing end in July 2030 and February 2033.
  US9252834B2 (filed 2014-01-31) claims the transmitter, and US7791415B2
  a chirp generator, given as expiring on 2028-08-21. All are given as
  active, the European ones lapsed in some countries. Not checked: the
  patent offices' own registers, France's state among them, and
  Semtech's other patents. README.md says in a sentence, with the
  plugin, that LoRa is patented.

### LoRa's channels

- **The band plan names them**, `decoder: "lora"`, the entry's name its
  format, as FT8's name their modes: LoRa APRS's and Meshtastic's as
  known frequencies, LoRaWAN's as channels that no interface shows, a
  list of the plan's own (`decoded`), in the order in which to decode
  them. The design meant channel sets: pull request 8a set them aside, as
  a known frequency at 868.300 MHz is already the ISM sensors', the
  433 MHz channels are already 70 cm FM's, and a set there would have
  made the Automatic step 200 kHz for every other use of these bands.
- **On a known channel, every spreading factor from 7 to 12** is sought
  at once in the format's bandwidth, 125 kHz for LoRa APRS and LoRaWAN,
  250 kHz for Meshtastic's default preset: the settings of LoRa APRS
  differ from country to country, and LoRaWAN's from frame to frame. The
  header gives the coding rate.
- **The free channel**: Frequency, empty at first, Bandwidth, 62.5, 125,
  250 or 500 kHz, and Spreading factor, 7 to 12. Every format is read
  there if ticked, raw otherwise. It serves Meshtastic's other presets,
  the countries whose frequency no document gives, and the unknown.
- **Channels of several widths**: the core gives a `channels` plugin
  channels of one rate alone, 64 named and 6 decoded at most; LoRa needs
  each at twice its bandwidth or so, and the Americas' LoRaWAN plan
  alone names 64 uplink channels of 125 kHz, of which 2.4 MHz hold 12. The
  core's change, a pull request of its own, gives each channel its rate,
  names more, and lets the plugin order them: LoRa APRS's first, then
  the free channel, Meshtastic's and LoRaWAN's, up to the bound that the
  spike sets. The tab says how many of those within the span are
  decoded, never silently fewer.
- **The receiver reserved**, from Start…: a setting, Band, says where,
  Automatic, LoRa APRS's frequency, by default, or one of the bands
  where the plan in use has a channel of the formats (433, 440, 470,
  486, 865 or 868 MHz, and from 902 to 928 MHz six narrower ones, 903,
  907, 912, 918, 920 and 923 MHz, so that an RTL-SDR holds the first
  channels of any); the receiver centred so that its channels stand clear of
  its DC, at a rate that holds them where it has one, the tab saying how
  many lie beyond its span otherwise. A band without a channel of the
  formats ticked refuses the reservation, saying so. `--decode lora`
  decodes the span as it is.

### LoRa's frequencies, by region

Read on 2026-12-23, never one region's alone; each source named in
[`band-plan.md`](band-plan.md) by the pull request that adds its
entries, which reads it again.

- **LoRa APRS**, `<`, 0xFF, 0x01, then APRS's text as TNC2 writes it, at
  a bandwidth of 125 kHz, sync word 0x12:

  | Where | Frequency | SF, coding | Source |
  | --- | --- | --- | --- |
  | Region 1 | 433.775 MHz, to the gateways, and 433.900 MHz, back | 12, 4/5 | IARU Region 1's VHF Handbook 8.50 (July 2019), note p of its 430 MHz plan, both, 125 kHz each; DARC's plan of May 2025 and OeVSV's, as served, still give both; the settings from LoRa APRS firmwares |
  | Americas, Asia-Pacific | 433.775 MHz, a common usage, no plan's assignment | 12, 4/5 | https://lora-aprs.org/settings/, read on 2026-12-23: "Most of World", North America and Asia-Pacific among them |
  | United Kingdom | 439.9125 MHz | 12, 4/5 | The RSGB's band plan of 2026, note 9 of its 430 MHz sheet, low-power LoRa of 125 kHz at most, naming no APRS; its use for LoRa APRS from the same page |
  | Poland, left out | 434.855 MHz | 9, 4/7, or 12, 4/5 | A LoRa APRS firmware's settings, then the same page, which disagree on the settings |
  | Americas, an alternative, left out | 915.000 MHz | 12, 4/5 | A LoRa APRS firmware's settings; the same page says that no frequency is agreed there |

  The handbook 11.01 (December 2026) keeps the table's "LORA (p)", as
  10.03 did, and a limit of 125 kHz in a note now lettered k, and names
  neither frequency. No plan read for Regions 2 and 3 names LoRa: the
  IARU's two, the ARRL's page and the WIA's plan of 2026, read on
  2026-12-23. A plan takes only what lies within its region's amateur
  bands.
  Poland's 434.855 MHz and the Americas' 915 MHz are in no plan: no
  society's plan read names them, only firmwares' settings and that
  page. The free channel takes them.
- **Meshtastic**, sync word 0x2B, from its firmware's region table and
  its frequency rule, read as facts at commit 069a8b4 of
  meshtastic/firmware: a channel's name, the preset's by default, gives
  the slot, a hash of it modulo the slots of the region. The default
  preset, LongFast (SF 11, 250 kHz, 4/5), falls at 869.525 MHz in
  EU_868, where every 250 kHz preset falls, and 433.875 MHz in EU_433;
  906.875 MHz in the US, 903.875 MHz in Brazil; 919.875 MHz in
  Australia and New Zealand, 923.375 MHz in Japan, 922.875 MHz in Korea
  and Malaysia, 923.875 MHz in Taiwan and Thailand, 917.875 MHz in
  Singapore, 865.875 MHz in India, 478.875 MHz in China. The plans take
  each region's default preset; the others go through the free channel,
  their slots computed by a test of the pull request. The narrower
  defaults of EU_866 and EU_N_868, 125 and 62.5 kHz wide, go through it
  too.
- **LoRaWAN**, sync word 0x34 for the public networks, 125 kHz, from
  the LoRa Alliance's Regional Parameters, RP002-1.0.3 read for the
  design and RP002-1.0.5 for pull request 8a: 868.1, 868.3 and 868.5 MHz in Europe; 64 uplink channels in
  the 902 to 928 MHz of the US and as many in Australia's 915 to
  928 MHz, each plan's 8 of 500 kHz left to the free channel; 923.2 and
  923.4 MHz, and their three offsets, for AS923; 922.1, 922.3 and
  922.5 MHz in Korea; 865.0625, 865.4025 and 865.985 MHz in India; China's 470 to 510 MHz. A network adds
  channels of its own, which the free channel reaches one at a time.

### LoRa's decoding

Each block apart from the plugin and tested alone, in
`src/radiolack/plugins/`:

- **The preamble**: for each channel and spreading factor, windows of a
  symbol times the conjugate chirp, transformed; a peak that stays in
  its bin over several of them opens a frame, its up-chirps and
  down-chirps together giving the carrier's offset and the symbols'
  timing apart. LoRaWAN's downlinks, sent with the chirps reversed, are
  sought too while LoRaWAN is ticked.
- **The symbols**: each window's transform, soft values from its bins,
  the drift of the sender's clock corrected from its carrier's offset,
  both coming from one crystal; a frame whose CRC then fails, or that
  carries none, is read again by the clock that its own symbols tell, for
  a carrier trimmed alone or a channel typed beside its frequency; the
  low data rate option from the symbol's length, as the chips' datasheet
  recommends.
- **The frame**: Gray coding, interleaving, the Hamming code decoded
  soft, the whitening, the header's checksum, the payload's CRC. **A
  payload whose CRC fails is dropped** and never shown, counted for the
  measure alone. A frame without one (its header says so, as LoRaWAN's
  downlinks) is kept only with a sync word known, and marked "no CRC";
  one that lost samples, or a recording's end, cuts is left out.
- **The format**, from the sync word and the first bytes: LoRa APRS's
  prefix, Meshtastic's header, LoRaWAN's; one that does not parse is
  raw, its bytes in hexadecimal.
- **LoRa APRS**: the text into an `ax25.Packet`, read by APRS's reader
  (`aprs.read`), units, symbols and objects included.
- **Meshtastic**: its header in the clear, the sender, the addressee,
  the packet's id, the hops and the channel's hash; then, with a key
  whose channel hash matches, AES in counter mode, or CCM for a channel
  that uses it, through `cryptography`, already a dependency; the
  Protocol Buffers read by a small reader of Radiolack's own, without a
  new dependency: texts, positions, node names, telemetry, and the port
  alone of any other. Counter mode proves nothing: a content that does
  not parse whole stays "encrypted". Direct messages, encrypted for
  their addressee's own key, are never read. Its firmware and message
  definitions, GPL-3.0 without "or later" found, are read as facts,
  nothing copied.
- **LoRaWAN**: the type, device address, counter, port and, in a join
  request, the identifiers, in the clear; with a device's keys, the MIC
  checked first, then the payload decrypted, shown in hexadecimal and as
  text where it is one. Version 1.0.x, from the LoRa Alliance's
  specification. With an AppKey, a join request and its answer, both
  heard and their MICs checked, give the session keys, kept with the
  device's.

### LoRa's keys

- **Two kinds, named by the user**: a Meshtastic channel, its name and
  its key, 16 or 32 bytes in base64 as its application shows it, or its
  short form; and a LoRaWAN device, either its address, NwkSKey and
  AppSKey, or its DevEUI and AppKey, 16 bytes each in hexadecimal. 50 at
  most.
- **A file of their own**, `lora-keys.json`, beside the settings,
  readable by the user alone, the keys in it as they are, since
  Radiolack has no password to guard them with; never in the settings'
  file, which a user may share. An entry that a version does not read,
  of a kind that a later one adds, goes back to the file as it came.
- **One way in**: the command that adds, replaces or removes a key is
  this computer's interfaces' alone, refused from any paired device; no
  message to any interface, this computer's included, carries a key
  back, only its name and kind. A radio in a process of its own gets
  the keys over its socket pair, never on a command line or in the
  environment.
- **Never by accident**: a refused key's error does not repeat it, and
  the log, the problem report, the journal, JSON and
  `tools/watch_plugin.py` never hold one; a test looks for a made-up key
  in each. The interface forgets what was typed as soon as the key is
  kept, or its form or the settings close.
- **Never lost without a word**: the form closes once the engine answers
  what Save sent. When the connection is lost before that, it stays open
  with what was typed, even as the pane comes back, and asks to press
  Save again; on the next connection, only a name that no key had before
  shows that the key arrived. When LoRa stopped meanwhile, or another
  receiver shows, the settings close and forget what was typed, which the
  Keys part says when they next open. A connection begins on the first
  receiver, so on any other the form does not last over it.
- **A password field**, though an ordinary browser's password manager may
  offer to keep a key, which README.md tells the user to decline;
  Radiolack's window has none. A text field shown as dots
  (`-webkit-text-security`), tried on 2026-12-26 in its place, brings no
  such offer but hides the key less: under X11, Firefox gives a selection
  of it in the clear to a middle click, and Chrome gives its value in the
  clear to screen readers, where a password field gives dots.

### LoRa's results

- **An entity per station, node or device**, its format the table's
  group: LoRa APRS's stations as APRS's tab shows them; Meshtastic's
  nodes by their number, their names once a message read gives them;
  LoRaWAN's devices by their address; and Other, an entity per channel
  and settings. Each with its frequency, spreading factor, SNR, level,
  count of frames and when it was last heard, kept an hour, the user
  naming Meshtastic's and LoRaWAN's.
- **A message per frame**, 1,000 kept: what it says, or "encrypted"; a
  Meshtastic packet that other nodes repeat within ten minutes told
  once, or again once a key given since reads it, each frame counted.
- **The map**: LoRa APRS's stations with their symbols' shapes, and
  Meshtastic's nodes whose position was read; shown once one is placed.
- **Its tab and its settings** are chosen on mock-ups before any
  interface code: the tab, the keys' settings and the greyed functions.

### LoRa's saved journal and outputs

- **The saved journal**: a line per frame after the common head, its
  format, frequency, settings and SNR, then what it says; LoRa APRS's as
  a raw TNC2 line.
- **KISS**, on port 8002, beside APRS's 8001: LoRa APRS's frames alone,
  as AX.25 frames for the programs that read APRS's. A call sign that
  AX.25 cannot carry (longer than six characters, or an SSID beyond 15),
  which LoRa APRS's text allows, is left out and counted, and so is a
  packet sent without a CRC: those programs take every frame for one whose
  check passed, and one of them may be a gateway. What the
  programs send goes to `transmit.request`, which refuses it.
- **JSON**, on port 8439, beside FT8's 8438: an object per frame, every
  format, what is decrypted in the clear. Clients' bytes discarded.
- Both on 127.0.0.1 alone, off at first, turned on from this computer
  alone, as every output.

### LoRa APRS's transmission, greyed

Built behind `transmit.ENABLED`, False, and shown greyed, as
[`outputs-and-transmit.md`](outputs-and-transmit.md) requires:

- **APRS's five functions**: Position beacon, Acknowledgements,
  Messages, Digipeating and Frames from KISS programs, their frames
  built by `aprsfunctions` as APRS's are, then written as LoRa APRS's
  text and modulated by a LoRa modulator of its own, read back in the
  tests by the plugin's decoder. The journal's Reply on LoRa APRS's
  messages alone.
- **Never encrypted**: the ITU's Radio Regulations, 25.2A, forbid
  amateur stations of different countries to encode their transmissions
  to obscure their meaning, and the United States' 47 CFR 97.113(a)(4)
  forbids such messages to its amateurs, both read on 2026-12-23.
- **Its checks** are every function's, the whole 125 kHz channel within
  the licence's bands; then the refusal at `transmit.request`. Nothing
  calls them while the gate is shut.
- **Nothing for the other formats**: no function, no modulator that
  writes their frames outside the tests, no replay.

### LoRa's privacy

- **Meshtastic and LoRaWAN keep the private family's defaults**
  ([Private correspondence](#private-correspondence)): unticked at
  first, never suggested, under the line "Intercepting, using or
  disclosing private correspondence is an offence in many countries.";
  their results in memory unless the user saves them, never on the
  network beyond Radiolack's own clients, never in the log or a problem
  report. An error of the plugin is logged and shown by its type and
  code lines alone, as the private family's, whatever its format.
- **Decryption is this plugin's alone**: with a key typed by the user,
  or Meshtastic's published one, the only key that Radiolack holds, when
  its box is ticked.
- **A frame of a format that is not ticked** shows raw on the free
  channel alone, never decrypted.

### LoRa's limits

- SF 7 to 12 and 62.5 to 500 kHz: neither SF 5 and 6, nor Meshtastic's
  narrower amateur presets (15.6 kHz), nor LoRa at 2.4 GHz, nor LoRaWAN's
  FSK and LR-FHSS.
- Frames with an explicit header alone: LoRaWAN's beacons are not read.
- Six channels at once at most, counted by what they cost, so that they
  stay under the spike's rule of half a core at any rate that Radiolack
  takes: LoRa APRS's count for one, LoRaWAN's, heard both ways, for 1.3,
  Meshtastic's, twice as wide, for two, and the free one, which seeks one
  spreading factor, for one, or two at 500 kHz. So four of LoRaWAN's at
  once, or three of Meshtastic's (LoRa's spike's result). At 868 MHz,
  Meshtastic's and LoRaWAN's three default channels are all decoded, and
  the two others that Europe's plan names there left out, as the tab
  says; at 433 MHz, with every format ticked, one of LoRaWAN's three is
  decoded. Each is taken in the plugin's order while it fits; one that
  does not is left out alone, and a cheaper one after it may still be
  taken.
- **The carrier's offset**: a frame is found while its carrier lies
  within 13% of the bandwidth of the channel's centre, as the receiver
  sees it (`lora_phy.MAX_OFFSET`), the sender's error and the receiver's
  together. At 125 kHz, that is some 36 ppm at 433.775 MHz, 18 at
  868.3 MHz and 17 at 915 MHz; at 62.5 kHz, 9 at 868.3 MHz; at 250 kHz,
  36 at 869.525 MHz. Beyond, nothing is heard at any spreading factor,
  and the tab does not say why: a receiver without a frequency
  correction, some 40 ppm off as cheap ones are, hears nothing at
  868 MHz until it is calibrated.
- A frame sent without a CRC may carry wrong bytes when it is weak.
- Lost samples take a frame with them, unless its code makes up for the
  symbols that miss, one in a block of five at 4/5, up to three in a block
  of eight at 4/8, and its CRC passes. One without a CRC is left out, and
  so is one that only shares the loss's block, some 40 ms, as the loss's
  place in it is not known.
- A channel that comes or goes, by a setting or the receiver's centre,
  has the core make the others' filters again, which cuts a frame under
  way as a short loss does.
- A payload of one byte with a CRC never shows, as nothing published says
  what its CRC is; an empty one is refused.
- With LoRaWAN ticked, a receiver whose I and Q are unbalanced may show a
  strong frame's image, on the other side of its centre, as a raw frame.
- A device read by its AppKey is read from a join heard whole: its
  request, on its channel, and the network's answer 5 or 6 seconds later.
  In Europe, Asia and Korea the answer's first window is on the request's
  channel; in the 902 to 928 MHz of the Americas and Australia, and in
  China, it is on others, 500 kHz wide in the first two, most often
  beyond the span. Networks answer in the second window at times, on a
  frequency of their own. The session keys typed do without a join.
- An AppSKey typed wrong beside a right NwkSKey shows a wrong content:
  the MIC proves the NwkSKey alone.
- LoRaWAN 1.1's keys, and Meshtastic's direct messages, are not taken.
- A private LoRaWAN network's frames, whose sync word is 0x12, LoRa
  APRS's, show raw, even with their device's keys typed.
- A device's counter that goes back does not say why, a frame sent again
  by someone else or a device that started again, and shows only once its
  keys read it.
- No gateway: nothing sent to APRS-IS, a Meshtastic server or a LoRaWAN
  network.
- Two frames at the same frequency, spreading factor and time: the
  stronger one at best.
- Nothing transmits while the gate is shut.

### LoRa's tests

- `tests/lora_modulator.py`, written apart from the decoder and from
  gr-lora_sdr, importing NumPy alone: frames with their header, coding,
  whitening and CRC computed bit after bit, chirps at a carrier offset
  with the clock off by the same crystal, noise at an SNR in the
  bandwidth; LoRa APRS's text of stations under the Q prefix, at sea;
  Meshtastic's and LoRaWAN's frames encrypted with made-up keys; and a
  device of the fake rtl_tcp program, `lora`. A decoder and a modulator
  written from one source can share a mistake: the frames that
  gr-lora_sdr's or a specification's own examples give, where one is
  published, check both.
- The blocks alone; the plugin end to end, several widths at once, the
  free channel, a recording, a reservation, a radio's own process; the
  keys' file, its permissions and refusals from a paired device; the
  outputs read back; the greyed functions read back by the decoder.
- No real receiver, no network, no frame received by anyone.

### LoRa's spike

Measured on the owner's laptop, roamer, on the test modulator's signal.
Its rules, set with the owner on 2026-12-23 before the measure:

| Question | Passes when | If it fails |
| --- | --- | --- |
| What does it cost? | From 2.4 MS/s, back to back, the channel's filter included, one LoRa APRS channel, SF 7 to 12 at once, takes under 12% of one core, and six channels under 50%. | Fewer channels are decoded at once; for one channel alone, the blocks are reworked twice at most, then the owner decides. |
| Does it decode weak signals? | At each SF from 7 to 12, 90% of the frames are found at 1 dB above the SNR that Semtech's datasheet of the SX1276 gives its demodulator (-7.5 dB at SF 7, 2.5 dB less at each step, -20 dB at SF 12), so from -6.5 to -19 dB, the senders up to 10 ppm off. | The demodulator is reworked within the spike, twice at most; then the owner decides. |
| Does it invent? | Nothing is returned that was not sent, over the whole measure and an hour of noise alone. | The checks are tightened until nothing is. |

At the datasheet's limit, an ideal receiver, perfectly
synchronised, loses about 3% of the frames at SF 7, by a simulation made
for the design, and almost none at 1 dB above it: the rule leaves 1 to
2 dB to the synchronisation and the senders' offsets. The six channels
are three of LoRaWAN's, where reversed chirps are sought too, one of
Meshtastic's, 250 kHz wide, LoRa APRS's and the free one at 125 kHz.

`tools/measure_plugins.py --plugin lora` runs it, needing no receiver;
`tests/test_measure_plugins.py` runs it briefly, never reading its
figures.

### LoRa's spike's result (2026-12-23)

Measured on the owner's laptop, roamer, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin lora` at its defaults, in about
fourteen minutes, at a load of 2 to 4: three runs, each 12 s of busy
channels, then 60 frames at each spreading factor and SNR, their senders
10 ppm off, then an hour of noise alone. The decoder is `lora_phy` and
`lora_coding`, ported from gr-lora_sdr; the test transmitter,
`tests/lora_modulator.py`, is written from EPFL's report, apart from
both. The three rules pass:

- **Processor time**: one LoRa APRS channel, half its time on the air,
  takes 7.3% of one core at the median, 8.9% at most, within the rule's
  12%; the six channels 35.2%, 38.3% at most, within its 50%, and 25.7%
  while nothing is heard. Six channels at once stand.
- **Frames found**: at 1 dB above the datasheet's limit, 98.3% at SF 7,
  the lowest, and 99.4% or 100% from SF 8 to 12, within the rule's 90%;
  1 dB under the limit, 92.8% at SF 7. On the busy channels, whose
  frames overlap at times, 92.4%.
- **Nothing invented**: over an hour of noise alone, nothing returned;
  over the signals, no frame returned that was not sent.
- **The SNR reported**, apart from the rules, 0.2 dB under the one sent
  at the median, up to 1.4 dB over it, and far under where another frame
  overlaps.

Two reworks came before this measure, on trials. A chip taken a fraction
late sets the two parts of a chirp that folds against each other, and
about 57% of the frames were found at SF 7: each chip is now taken at its
own time, through a filter of the chirps' band. And six channels took 86%
of one core: the search now works on many symbols at once, and the
channels' filters share one transform of the receiver's samples
(`dsp.FilterBank`), without which they still took 56%, over the rule.
`dsp.FftFilter`'s own outputs are unchanged.

A frame sent without a CRC, as LoRa allows, has nothing to check its
bytes by: apart from this measure, whose frames all carry one, trials
within 1 dB of the limit returned a few whose bytes were wrong. The
plugin marks such a frame "no CRC".

**The processor time varies from one session to the next.** Measured
again the same day on the same laptop, its owner's Radiolack reading a
receiver beside, at a load of 2 to 4, the spike's own commit took 48.7%
to 52.2% of a core for six channels and main 50.4% to 53.7%, run after
run: the code did not slow down. With a pause of a minute before each
run for the processor to cool, main took 46.0% to 49.7%, 48.3% at the
median, where the spike gave 35.2%. Two other spikes' own commits,
measured then with a pause too, moved both ways: AIS's took 12.4% at the
median for 9.0% recorded, FT8's channel 4.7% for 6.2 to 7.4% recorded.
So a figure of one session does not compare with another's on this
laptop, and why is not known: the processor reached 85 to 92 °C within
the runs, its throttling counters rising, which FT8's lower figures do
not follow. Both figures stand: 35.2%, within the rule's 50%, and about
48% that evening, still within it with a pause, at or above it in five
of six runs without one, a seventh, beside other tests, set aside.

**The channels count by their cost**, since a measure of the same day:
six channels of the costliest kinds broke the rule. Six of LoRaWAN's
took 54.9% of a core at 2.4 MS/s, in one run, and five of Meshtastic's
64.6% at 10 MS/s, the filters alone 24%. On noise, without the filters,
a channel heard both ways takes 1.8 times one of LoRa APRS's, one of
250 kHz 1.8 times too and one of 500 kHz 3.6 times; at a single
spreading factor, both ways, the free channel takes half of one up to
125 kHz, 0.9 at 250 kHz and 1.8 at 500 kHz. Their filters cost about the
same whatever their kind. Hence LoRa's limits' costs, up to six
(`core.first_decoded`), LoRaWAN's set lower than its ratio, as the
measure leaves room for it: at 1.5, Europe's 868 MHz lost a channel for
nothing. They are checked on busy channels as the spike's, three runs of
8 s, a pause of 30 s before each, at 8 MS/s, the highest rate that
Radiolack takes, medians and extremes. The owner's Radiolack read a
receiver beside throughout, taking about 1.3 cores of the four with the
receiver's service, at a load of 2 to 4:

| Channels at once | Cost | Of one core |
| --- | --- | --- |
| Four of LoRaWAN's | 5.2 | 42.7% (39.7 to 43.4) |
| Three of Meshtastic's | 6 | 42.1% (42.0 to 42.7) |
| Meshtastic's and three of LoRaWAN's | 5.9 | 43.3% (41.5 to 44.2) |
| Two of LoRa APRS's, three of LoRaWAN's | 5.9 | 46.0% (42.4 to 46.5) |
| LoRa APRS's, Meshtastic's, two of LoRaWAN's | 5.6 | 43.2% (42.6 to 43.8) |
| Two of LoRa APRS's, Meshtastic's, one of LoRaWAN's | 5.3 | 39.8% (36.4 to 41.7) |
| Six of LoRa APRS's | 6 | 42.8% (41.5 to 45.2) |
| One of 500 kHz at every spreading factor, LoRa APRS's, LoRaWAN's | | 46.6% (45.5 to 48.0) |
| Five of LoRaWAN's, over the bound | 6.5 | 49.6% (49.1 to 53.9) |

Three of Meshtastic's had first taken 40.5 to 53.9%, 41.6% at the
median: the 53.9% was read while the suite ran beside, and the three
were measured again without it.

At 2.4 MS/s, four of LoRaWAN's took 39.5% (37.2 to 42.0), Meshtastic's
and three of LoRaWAN's 40.4% (38.1 to 43.2), two of LoRa APRS's and
three of LoRaWAN's 42.8% (39.1 to 45.6), and the spike's own six
channels, 7.9 by their costs, which the bound no longer lets in
together, 48.6% (46.7 to 53.4).

### LoRa's pull requests

1. This design, with its decisions in [`scoping.md`](scoping.md), the
   amended rule on decryption and the Inventory of
   [`outputs-and-transmit.md`](outputs-and-transmit.md).
2. The spike: the decoding blocks, `tests/lora_modulator.py`, the
   measure and its rules.
3. The core: channels of several rates for one plugin, their order and
   their bound, a channel set's `decoder`, which 8a replaced by `decoded`.
4. The plugin with LoRa APRS, the raw frames and the free channel, in
   two: 4a, the engine, `--decode lora`, the fake rtl_tcp's device and
   `tools/watch_plugin.py`; 4b, its tab, on mock-ups of the tab, the
   keys' settings and the greyed functions.
5. LoRa APRS's frequencies in the four band plans, and the suggestion.
6. The reservation and its Band.
7. The keys, their file, command and settings, and Meshtastic, its
   default channel and its frequencies, in two: 7a, Meshtastic's packets,
   its default channel under its published key, its frequencies and their
   bands; 7b, the keys, their file, command and settings.
8. LoRaWAN, in two: 8a, its frames, channels and session keys; 8b, the
   AppKey and the joins.
9. The saved journal and the local outputs.
10. LoRa APRS's transmission, greyed.

### Where LoRa stands (2026-12-23)

Its ten pull requests are written; what remains is the owner's reception
([LoRa's done when](#loras-done-when)). Everything below was tested on
synthetic signals of fictitious stations: no real LoRa APRS, Meshtastic or
LoRaWAN frame has been received with it yet.

- **Pull requests 1 and 2**: the design, and the spike, whose result is
  above.
- **Pull request 3, channels of several rates for one plugin**: a
  plugin that takes several channels may take each at its own rate
  (`Plugin.several_rates`), within its declared rates: each block says
  its own, and its decoder is made for the receiver's rate, so that a
  channel that comes or goes leaves it what it holds. 256 are named at
  most, from 64, and the first within the span, in the plugin's order,
  are decoded, up to six by their costs (`ChannelInput.cost`, 1 unless
  the plugin says more). Their filters share one transform of the
  receiver's samples (`dsp.FilterBank`), FT8, FT4 and WSPR's too, or
  run apart where their rates have no common measure. A channel set of
  the band plan may name a plugin, its channels then coming to it with
  the known frequencies, each with the set's name; it gives no default
  frequency, and the interface never suggests a plugin from it. The first
  are LoRaWAN's, with pull request 8a.
- **Pull request 4a, the plugin's engine**: `lora`, LoRa APRS's stations
  through APRS's own reader (`aprs.Stations`), any other frame raw, and
  the free channel; the band plans name no LoRa frequency until pull
  request 5, so that the free channel alone receives, its tab saying to
  type its frequency until then (`Plugin.no_channels`). Frames of Meshtastic and LoRaWAN, known by their sync words,
  show raw on the free channel alone, and are left out of a known one
  while their format is unticked. The user's frequency correction puts
  the carriers right, not the receiver's clock, which a long frame's last
  symbols come out of place by from a few ppm: the core gives each block
  the clock's error that the correction implies (`Block.rate_scale`), and
  the demodulator brings the samples to twice the bandwidth. An
  uncorrected receiver's error is followed as a sender's, both showing in
  the carrier, up to the offset that the search reaches (LoRa's limits).
  Its errors are logged by
  their type and code lines alone, though the plugin is of the open
  family, as it may hear private correspondence.
- **Pull request 4b, its tab** (`loratab.js`): layout A of the mock-ups,
  the owner's choice on 2026-12-23, the map first, then Stations |
  Journal under it, the list taking the whole height until a station
  gives its position; set aside: B, the messages first, as the pagers'.
  The line under the head names the channels decoded, by format, and
  says in amber when none lies within the span or when more do than it
  decodes. The table has the same columns for every format, name, what,
  MHz, SF, SNR, latest and seen, the frames too over the whole window,
  and name, what, SNR and seen on a phone, a heading before each format;
  a press on a row opens a card with every field, without a name to type
  until pull request 7. Each line of the journal begins with its format,
  left out on a phone, and its sender. The map draws LoRa APRS's
  stations with their symbols' shapes, in their format's colour, which
  its legend names. A card is placed once its fields fill it, and
  scrolls within the window where it is taller, the ISM sensors', AIS's
  and the pagers' too: a long one ran past the window's bottom. The
  keys' settings and the greyed functions of the same mock-ups come with
  pull requests 7 and 10.
- **Pull request 5, LoRa APRS's frequencies**: known frequencies of the
  band plans that name `lora`, 433.775, 433.900 and 439.9125 MHz in
  Europe's and France's, 433.775 MHz alone in the Americas' and
  Asia-Pacific's, whose sources and doubts band-plan.md gives; the
  plugin decodes those within the span from its start, every spreading
  factor at once. The suggestion shows "Decode LoRa" while one of its
  channels fits whole in the span, by the channel's own width, 140 kHz,
  rather than FT8's margin, so that a press never starts it waiting; a
  press ticks LoRa APRS. Without LoRa APRS ticked nor a free channel,
  its tab says to do either. In the Americas' and Asia-Pacific's plans
  its entry says "common usage", as no plan read assigns it there.
  Poland's 434.855 MHz and the Americas' 915 MHz stay out (LoRa's
  frequencies, by region); the free channel takes them. The ISM sensors'
  suggestion and reservation stay as they were, though 433.900 MHz's
  channel overlaps theirs at 433.920 MHz: each keeps its button.
- **Pull request 6, the reservation and its Band**: the core's
  `Plugin.reserve_planned`, a reservation given the band plan's
  frequencies as `channels` is, and `Plugin.offered`, the options that
  they leave to a choice, both in the plugins state's `reservation`; the
  other plugins' reservations are unchanged. Band offers Automatic, 433
  MHz and, in Europe's and France's plans, 440 MHz, for 439.9125 MHz,
  too far from the others for one reservation; a band where the free
  channel lies is offered too, its channel then held with the plan's.
  Automatic takes LoRa APRS's band while it is ticked, else the free
  channel's, or that channel alone where Band has no band for it, such
  as 915 MHz. The receiver is centred 50 kHz at least from its channels'
  edges, above them, below them or between two, wherever the farthest
  edge is the nearest, at the lowest of AIS's rates where they lie
  within 65% of half the span: 434.020 MHz at 1.024 MS/s in Europe,
  433.895 MHz in the Americas. Where it takes none of those, it takes
  its highest, and the tab says in amber how many of the band's channels
  lie beyond the span; the bound of those decoded at once stands,
  the ones that the receiver was tuned for first (`core.held_first`), as
  its span may hold the next band's too. Another band,
  format, free channel or band plan moves the receiver in place, or
  leaves it where it is where the plan gives none, the log saying so; a
  refusal, the release, the plugin's stop and a pass that takes the
  receiver bring it back as any other plugin's.
- **Pull request 7a, Meshtastic's packets** (`meshtastic.py`): two
  boxes, unticked at first, under Private correspondence and its line on
  the law: Meshtastic, and Its default channel, whose key is public. The
  first brings its channels and its nodes, an entity each by its number,
  with the packet's hops and its channel's hash, "encrypted"; the second
  tries the published key on the packets of the channel named after the
  frame's preset, and shows their texts, names, positions, battery and
  weather, and the port alone of any other. A content is shown only
  where it reads whole: a known port, its fields in order, once each and
  of their types, its payload read; 3,000 contents under wrong keys whose
  hash agreed gave none. A content sent in the clear shows without a
  key. The frequencies come from the firmware's region table, whose
  presets' slots `tests/test_bandplan.py` computes again: 433.875 and
  869.525 MHz in Europe's and France's plans, 906.875 and 903.875 MHz in
  the Americas', eight in Asia-Pacific's. Those of a single country say
  "national use" and come after the others, so that Automatic takes
  907 MHz in the Americas; in Europe, without LoRa APRS, it takes
  433 MHz, the lowest, and Band gives 868 MHz. The suggestion stays on
  LoRa APRS's frequencies: a plugin that declares its suggested settings
  for some types of entry alone is suggested on those alone. Without
  `python3-cryptography`, each line says that it is missing. A position's
  course is read in 1e-5 degrees, as the firmware's GPS.cpp writes it,
  though its message definition says hundredths. No real packet has been received yet,
  and the test transmitter was written from the same facts as the
  reader.
- **Pull request 7b, the keys** (`lorakeys.py`, `web/lorakeys.js`):
  under Private correspondence, Keys lists the Meshtastic channels typed,
  by name, with Replace and Remove, a second press removing, and Add a
  key…, on the computer that runs Radiolack; a paired device sees the
  names alone, and the engine refuses its commands. A key is 16 or 32
  bytes in base64 or hexadecimal, or the short form of one byte; the
  channel's name must be the application's, as the packet's hash is made
  of both. A packet is tried with each key whose channel's hash is its
  own, then with the default channel's when ticked, and shows only where
  its content reads whole, so that a wrong key whose hash agrees shows
  nothing. `lora-keys.json` is created readable by the user alone; one
  that does not read is set aside without its content in the log. The
  test that looks for a made-up key, as typed, in base64 and in
  hexadecimal, runs LoRa on the fake receiver with a radio in a process
  of its own, and searches every message to a local and a paired
  interface, the log, the problem report, the processes' arguments and
  environment, every other file written and `tools/watch_plugin.py`'s
  print; the saved journal and the outputs joined it with pull request 9.
  LoRaWAN's kinds come with pull request 8.
- **Pull request 8a, LoRaWAN's frames and session keys** (`lorawan.py`):
  a box, unticked at first, under Private correspondence. It brings its
  channels, after the other formats', and seeks inverted chirps on them
  and on the free channel, for the networks' downlinks. The channels
  come from RP002-1.0.5: the default ones, and the uplinks of the
  Americas', Australia's and China's plans, whose eight in use by a
  public network come first, as four are decoded at most. They stay out
  of the frequency's line and of the band strip (LoRa's channels). Band
  gains 486 and 912 MHz, and its edges moved so that none parts those
  eight nor a pair of AS923's; between channels 200 kHz apart the
  receiver's centre stands 30 kHz from their edges rather than 50. A
  frame reads only where its header is version 1.0's and its direction
  agrees with its chirps and its CRC, a relay's staying raw. Without
  keys, a device is an entity by its address, "encrypted", with its
  counter, port and size; a request to join, by its DevEUI; a join's
  answer, a line alone, as it names nobody in the clear. Keys takes a
  second kind, LoRaWAN: a name, the device's address, NwkSKey and
  AppSKey. A frame is the device's only where its MIC passes, the
  counter's high half, which the air does not carry, tried from the
  last one known, then from 0 to 255; it then shows under the device's
  name, its content in hexadecimal and as text where it is one, or as
  network commands. A frame sent again as it was shows once, its frames
  counted. The test that looks for a made-up key everywhere looks for
  these too. No real LoRaWAN frame has been received yet; the test
  transmitter computes the MIC and the encryption apart from the reader.
- **Pull request 8b, the AppKey and the joins**: the form's LoRaWAN takes
  Session keys or AppKey, a DevEUI and its key, as the mock-ups show. A
  request to join names the device where its MIC passes under that key;
  the network's answer within 10 seconds, whose MIC passes too, gives its
  address and its session keys. They are kept beside the AppKey, in the
  keys' file, only once a frame has passed under them: a request missed
  between the two would make wrong ones. Another start, and every other
  radio, then reads the device without another join; a join heard later
  replaces them, and typing the key again forgets them. A radio in a
  process of its own hands them to Radiolack's through their socket pair,
  no interface learning of it, and a recording decoded keeps none, as it
  may be older. An answer heard without its request gives the address
  alone, and says so. Of several devices that share an AppKey, as
  development kits do, the latest whose request was heard is let in, as
  the answer names none. The test that looks for made-up keys everywhere
  hears a fictitious device join, and looks for its session keys too.
- **Pull request 9, the saved journal and the outputs**: a line per frame,
  the repeats that the tab tells once included, such as `LoRa APRS,
  433.775 MHz, SF 12, 125 kHz, SNR -5.0 dB: ` and the raw TNC2 line, or
  the sender and what the frame says; `, no CRC` after the SNR of one sent
  without. KISS on port 8002, LoRa APRS's packets written as AX.25, their
  digipeaters marked, for APRS's programs; those that AX.25 does not
  carry, for a call sign or an information field too long, are left out,
  their count logged at most once a minute while a program listens, and
  those sent without a CRC with them, since the audit. What
  the programs send goes through APRS's own connection, with its bounds,
  to `transmit.request`, counted for LoRa. JSON on port 8439: `time`,
  `format`, `frequency_hz`, `spreading_factor`, `bandwidth_hz`, `coding`,
  `sync_word`, `snr_db`, `level_dbfs`, `crc`, `sender`, `address`,
  `encrypted`, `repeat`, `text` and `payload`, the bytes as received; for
  Meshtastic alone, `via_mqtt`, whether the packet came through the
  internet before a gateway sent it, and `precision_bits`, the bits that a
  node kept of each coordinate of its position, 32 for all, where it says;
  `address`, `encrypted` and `repeat` for Meshtastic and LoRaWAN alone, no
  `sender` for a raw frame, null for a join's answer that names nobody. Once a key is typed, the settings say that
  what it decrypts is written there in the clear, as the mock-ups show.
  APRS's own journal and output are unchanged. The test that looks for
  made-up keys everywhere reads the journal and both outputs too: what the
  keys decrypt is there, the keys are not.
- **Pull request 10, LoRa APRS's transmission, greyed** (`lorasend.py`):
  APRS's five functions under Transmit, off and greyed, then the Frequency
  and the Spreading factor that they share, `Plugin.transmit_part`, whose
  note and line in Why?'s card say that LoRa APRS alone is concerned. An
  AX.25 frame of `aprsfunctions` is written as LoRa APRS's text, then as
  LoRa's chirps, I/Q at a device's rate and an offset, a block at a time.
  The tests compare its symbols with the test modulator's, written apart,
  at every spreading factor and coding rate, and read each function's
  frame back through the plugin's channel and decoder. `send` refuses
  first where the 125 kHz channel leaves the licence's bands, then as
  `transmit.check` does, then `transmit.request` refuses. Nothing calls
  it. The journal's Reply shows on LoRa APRS's messages alone, and opens
  Why?'s card. The path stays `WIDE1-1`, which the mock-ups do not show.
  Left for the enabling, for APRS as for LoRa APRS: `transmit.check`
  refuses every frame whose source is another station's, a digipeated one
  included, so that Digipeating needs a check of its own, on the
  digipeater's call sign in the path.

### Where LoRa's audit stands (2026-12-24)

What the plugin's audit found, fixed so far, in the reception, then in
the formats:

- **Clocks and carriers off apart** (LORA-06). A sender's clock was taken
  to be off by what its carrier is, both from one crystal, as gr-lora_sdr
  does. A carrier trimmed alone, as Meshtastic's `frequency_offset` does,
  or a free channel typed beside its frequency, breaks that, and a long
  frame's last symbols came out of place. Now a frame whose CRC fails, or
  that carries none, is read a second time by the clock that its own
  symbols tell (`lora_phy._Path._by_its_symbols`): how late each comes
  shows in its phase along the band, measured on the header, then on
  longer and longer stretches, up to 50 ppm from what the carrier tells
  (`MAX_CLOCK`). At 433.775 MHz, 2 dB above the datasheet's limit, of 48
  frames of 60 bytes at SF 7 and 9 to 12, whose carrier was 7.5 kHz off
  and whose clock was right, 12 were found, all at SF 7; the 48 are now.
  From one crystal, the first reading is the one of before: at the limit
  and 1 dB on either side, no fewer frames are found. The decoder takes
  up to 6% more processor time on a busy channel, as much as before on a
  quiet one.
- **Samples lost** (LORA-02). What is missing
  ([Lost samples](#lost-samples-2026-12-24)), or what the times of a
  recording's blocks show beyond a millisecond (`lora.EXACT_S`), is
  replaced with silence, up to 0.3 s (`lora_phy.LONGEST_LOSS_S`), so that
  the symbols after it keep their places. A frame whose CRC passes all
  the same is whole: 10 dB over the noise, one at SF 12 comes with 33 ms
  missing wherever that falls, one at SF 7 with 4 ms at most. One without
  a CRC, which showed wrong bytes, a wrong counter or port among them, is
  left out, and so is one that a recording's end cuts.
- **A setting changed during a frame** (LORA-07) lost it on every
  channel, 2.3 s of listening at SF 12. The new decoder now takes the
  channels' receivers from the previous one, with the frames under way:
  the free channel alone starts again for another spreading factor, and
  the channels where LoRaWAN seeks inverted chirps when it is ticked or
  unticked. The core made every channel's filter again too when the list of
  channels changed, which cut a frame without a CRC, a network's answer for
  instance, on a channel that had not changed; that filter now goes on
  (`core._Channels`).
- **What the formats' lines show**. A Meshtastic text shows as sent
  (LORA-04): only control characters, line separators and the marks that
  turn the reading order become spaces, where an emoji newer than Python's
  Unicode did too, and one of them alone made the packet "encrypted"; a
  text with nothing to show says "empty". Braces typed in a text stay as
  typed, where `{altitude_m}` became the node's altitude (LORA-16). The
  default channel's box also reads a radio whose LoRa settings are typed by
  hand, whose unnamed channel the firmware calls "Custom" (LORA-16). LoRa
  APRS's addresses read in small letters too, and an APRS symbol of no
  table, in APRS's plugin as well, shows by its characters' codes where
  they would not show (LORA-19).
- **Networks' answers** are sought on the free channel wherever it is
  typed: on LoRa APRS's or Meshtastic's own channel too, which then counts
  1.3 times as much among those decoded (LORA-19).
- **LoRaWAN's devices** (LORA-13, LORA-17). An AppKey removed, or typed
  again, is forgotten with its session by the plugin that runs, not by the
  file alone. A frame read by its device's keys whose counter is lower
  than the latest one's says "counter back from 57". A session completed
  in the block that the plugin decodes as it is stopped is kept. JSON gives
  a join's answer a null `sender` and `address`.
- **Meshtastic's rounded positions** (LORA-01, the owner's choice on
  mock-ups, 2026-12-25). A node may cut its latitude and longitude to a few
  bits and send the middle of the cell that is left, a rectangle, 5.8 km
  high at 13 bits, and says so (`precision_bits`,
  PositionPrecision.cpp); it showed as an exact point. Its mark is now
  hollow (`outlined`), its line and its card say "within", the distance to
  the cell's furthest corner, rounded up to a tenth of a kilometre, in the
  unit chosen, and the map draws its cell while it is selected. Under
  0.1 km nothing is said; a cell of less than 4 bits is told and not drawn.
- **What came through the internet** (LORA-03, likewise): the header's
  `via_mqtt`, which a gateway sets, was not read, and such a node, which
  may be on another continent, showed as if the antenna had heard it there.
  Its line ends with "via the internet", and a node of which every packet
  came so says it under What and in its card (`heard`), until the antenna
  hears it once. A position that
  came so is told and never placed, nor its speed and altitude kept; one
  heard by radio places the node, and stays.
- **Meshtastic's names** (LORA-12, likewise) are cut to the bytes that the
  firmware lets them have, 39 and 4 for the short one, never within a
  character. LoRa's table and journal cut a long name with an ellipsis; its
  card shows it whole.
- **KISS** (LORA-10) leaves out LoRa APRS's packets sent without a CRC,
  counted with those that AX.25 does not carry.
- **Saved keys that do not read** (LORA-08), of a later version's kind,
  changed by hand, of a name twice or beyond 50, were left out without a
  word, then lost at the next change of the keys. The log now counts them,
  no more, and they stay in their file as they came, never sent to a
  radio's process.
- **The time spent forgetting** (LORA-15): each block of each channel went
  through every node, packet and device kept, up to 1.9 ms with full
  tables, more than noise takes to decode at 125 kHz; it now stops at the
  first that is recent.
- **The reach of the search** (LORA-05), and two frames never shown
  (LORA-18), are now among [LoRa's limits](#loras-limits). The room that
  a long frame's samples took, up to 32 MB a channel, is given back after
  it.

### LoRa's done when

The owner, on roamer with an antenna for 70 cm, starts LoRa from the
suggestion at LoRa APRS's frequency and sees the stations within reach
in the table, the journal and on the map; ticks Meshtastic and its
default channel and reads a node's message, or a node of the owner's own
with its key; ticks LoRaWAN and sees devices' headers; finds no key in
the interface, the log or a problem report; on the desktop and the
iPhone; saves a journal; and sees LoRa APRS's transmission greyed.

## NAVTEX, the eleventh plugin

Designed with the owner on 2026-12-27, one question at a time, with the
weather fax ([Weather fax, the twelfth plugin](#weather-fax-the-twelfth-plugin)):
the safety messages that coast stations send to ships as text,
navigational warnings, weather and search and rescue, received only.
Its spike's three rules passed the same day
([NAVTEX's spike's result](#navtexs-spikes-result-2026-12-27)); what is
built is under [Where NAVTEX stands](#where-navtex-stands-2026-12-27).
The owner agreed on the order: a spike, a
mock-up of the tab, then the code.

### NAVTEX's decisions (2026-12-27)

Taken with the owner, in this order:

- **Two plugins, NAVTEX first**: text and images have neither signal nor
  view in common. Set aside: one marine weather plugin, one line in
  Decode but two sets of settings and a tab that mixes messages and
  charts.
- **Three frequencies and a free one**: 518, 490 and 4209.5 kHz, every
  one within the span decoded at once, the VFO free, plus one frequency
  that the user types, empty at first, for the same signal elsewhere on
  shortwave. Set aside: the three alone; a box for each shortwave
  frequency of maritime safety information, most of them silent in most
  places.
- **A line per message**: its time, station, type in words, number and
  the start of its text, a press opening it whole. A repeat updates the
  line: the best copy is kept, the receptions counted. The characters
  lost are marked, never guessed. The journal keeps each reception. Set
  aside: the messages as they come, repeats included, as a ship's
  printer gives them.
- **The stations named from a shipped list**: a letter shows the nearest
  station of that letter to the antenna, as probable, which the user may
  rename; the stations heard are on a map. Without the antenna's
  position, the letter alone. Set aside: the letter alone, which means
  nothing without a list at hand.
- **In one lot**: the table by type, search and rescue then navigational
  warnings first, without a filter; a message kept three days after its
  last reception, in memory; a saved journal in text and a JSON output,
  both off at first; the three frequencies ticked and suggested; the
  Latin alphabet alone at first; no transmit function; README.md saying
  that Radiolack does not replace a ship's approved receiver.

### What NAVTEX is

From ITU-R M.540-2, M.476-5 and M.625-4, and the IMO's NAVTEX Manual,
2023 edition (MSC.1/Circ.1403/Rev.2), read on 2026-12-27:

- **The signal**: frequency-shift keying at 100 bauds, 170 Hz between
  its tones, F1B, the frequency of the plans being the middle of the
  two; a transmitter's tones within 10 Hz and its clock within 30 parts
  per million.
- **The code**: seven bits a character, four of them the higher tone, so
  that one wrong bit always shows. Each character is sent twice, four
  characters between the two: the receiver takes the copy that is
  right, and counts as lost a character whose two copies are wrong, or
  right but different.
- **A message**: phasing signals, `ZCZC`, a space, four characters
  (`B1B2B3B4`), the text, `NNNN`. `B1` is the station's letter, `B2` the
  type, `B3B4` the number, 01 to 99; 00 is an urgent message, shown at
  each reception.
- **The types**: A navigational warnings, L more of them; B weather
  warnings; C ice; D search and rescue, piracy, tsunamis; E forecasts; F
  pilots and traffic services; the others from the manual's Table 1,
  read again for the plugin.
- **The frequencies**: 518 kHz, international, in English; 490 and
  4209.5 kHz, national, in the country's language. Each letter has a
  slot of ten minutes every four hours, its start known from the letter.
- **On shortwave**, some stations send maritime safety information in
  the same code outside NAVTEX (GMDSS.1/Circ.22, Annex 9): the free
  frequency receives them, their layout to check in the spike's reading.

### NAVTEX's channels

- **The core's `channels` input** ([Building blocks](#building-blocks)),
  as FT8's: the band plan's known frequencies that name the plugin, 518,
  490 and 4209.5 kHz, already in the four plans, a box each, and the free
  frequency; those within the span decoded at once, by one decoder that
  tells them apart. It waits while none lies there.
- **What a receiver reaches**: an RTL-SDR in direct sampling hears
  nothing below about 500 kHz, so 518 kHz and not 490; the tab says
  which frequencies it decodes, as FT8's does.
- **Tuning errors**: the search for the two tones covers the transmitter's
  10 Hz and a receiver without a correction, tens of hertz on shortwave.

- **It may reserve the receiver** (the owner, 2026-12-27), as AIS's and
  FT8's do: a station sends for ten minutes every four hours, so that it
  listens for hours, which a stray tuning would cut. The receiver is then
  tuned where 518 and 490 kHz lie within its span, its centre clear of
  both, or, with neither ticked, the frequency that is; 4209.5 kHz lies too
  far from them to be held too.

### NAVTEX's messages

- **A message is an entity**, its key the channel, the station's letter,
  the type and the number. A repeat within three days updates it. As a
  number comes back once 72 hours have passed, or for another message by
  a station's mistake, a text that plainly differs starts a new line
  instead of replacing the first.
- **The best copy** is the one with the fewest characters lost; a
  message cut short is kept and says so. Two copies are never mixed: a
  text made of two receptions could say what no station sent.
- **The identity comes first**: a message whose `B1B2B3B4` did not come
  whole goes to the journal alone, as a ship's receiver would not print
  it, and never into the table under a guessed name.
- **Three days** from the last reception, the IMO manual's 72 hours,
  while the plugin runs; nothing is kept once it stops, as for the other
  plugins, unless the journal is saved.

### NAVTEX's stations

- **The list**, `web/navtex-stations.json`: each station's name, country,
  letter, frequency, position and language, from GMDSS.1/Circ.22, Annex
  7 (30 July 2018), the newest public list found: about 260 lines over
  the three frequencies. Its facts alone are taken, from every
  region, in the document's own names.
- **It ages**: a report to the IHO of 2024 calls stations out of service
  that the list calls operational. A station out of service does no harm
  while no other has its letter nearby; the list's date is in the file
  and in README.md, and a newer document replaces it.
- **Probable**: the nearest station of that letter on that frequency.
  The manual places two stations of one letter too far apart to be heard
  together from a ship; at night, inland, the farther may be the one
  heard, so that the name never shows as certain. The user's own name
  for a station replaces it ([names](#isms-decisions-2026-12-14)).
- The list stays out of the band plans, which name no station
  ([`band-plan.md`](band-plan.md)).

### NAVTEX's tab

Chosen by the owner on a mock-up kept outside the repository, approved as
it was on 2026-12-27, before any code of the interface:

- **The line under the head** says which frequencies it decodes and which
  lie outside the span: "518 and 490 kHz decoded · 4209.5 kHz outside the
  span".
- **The map** of the stations heard comes above the results once one is
  placed, a mast each, with its name; Messages | Journal under it. A
  station chosen there highlights its messages.
- **Messages**: one table, a heading's row before each type, search and
  rescue, navigational warnings, weather warnings, forecasts, then the
  others, the latest first in each. Its columns are Station, Identity
  ("SA45"), kHz, Copy ("Whole", "4 lost", "23 lost, cut short"), Seen, in
  hours beyond 90 minutes, and Message, the start of the text on one line.
- **A message's card**, on a press on its row: its type, number and
  frequency, its station's letter, said to be probable, how many times it
  was received and when last, its best copy, then its whole text as
  sent, line for line, in the fixed-width font, each lost character an
  amber `*`. Under it, the station's name, which the user may change.
- **Journal**: a line per reception, with its time, frequency, identity,
  station, type and what was lost. A message whose identity did not come
  whole shows here alone, with its text.
- **On one view**, a phone's: Map | Messages | Journal, the table keeping
  Station, Seen and Message; the card is a sheet.
- **Its settings**: a box per frequency, all ticked, Another frequency,
  off while empty, the note that it does not replace a ship's approved
  receiver, and the JSON output, off.

### NAVTEX's journal and output

- **The saved journal**, a text file: each reception with its time,
  frequency, identity and text, the lost characters marked.
- **The JSON output**, on 127.0.0.1 alone, off at first: an object per
  reception, its fields settled in its pull request.

### NAVTEX's limits

- National alphabets: the ITU's code holds the Latin letters. Stations
  that write another language in it, by a convention of their own, show
  as the Latin letters received, until an official document of that
  convention is read.
- Never for navigation: README.md and the plugin's settings say that it
  does not replace a ship's approved receiver.
- NAVDAT, its digital successor on 500 kHz: not this plugin's.
- Nothing is transmitted nor shown greyed: no amateur licence allows it.

### NAVTEX's spike

On the test modulator's signal, needing no receiver
(`tools/measure_plugins.py --plugin navtex`). Its rules, set with the
owner on 2026-12-27 before the measure:

| Question | Passes when | If it fails |
| --- | --- | --- |
| What does it cost? | From 2.4 MS/s, back to back, the channels' filters included, four channels at once take under 20% of one core. | The blocks are reworked, twice at most, then the owner decides. |
| Does it decode weak signals? | 99% of the characters are right at 3 dB of SNR in 500 Hz, the carrier up to 50 Hz off and the clock 30 parts per million off, and 95% of the messages have their identity. | The demodulator is reworked, twice at most, then the owner decides. |
| Does it invent? | No message is returned that was not sent, over the whole measure and an hour of noise alone; under one character in a thousand is shown wrong without being marked. | The checks are tightened until it holds. |

An ideal non-coherent receiver has 0.3% of its bits wrong at 3 dB in
500 Hz in white noise, which leaves both copies of a character wrong 6
times in 10,000. The IMO's circular plans a station's range on 8 dB in
500 Hz: the rule asks for 5 dB less. White noise is kinder than the
crackles of medium waves, which the measure does not reproduce; the
owner's reception tells.

`tests/test_measure_plugins.py` runs the measure briefly, never reading
its figures.

### NAVTEX's spike's result (2026-12-27)

Measured on the owner's laptop, roamer, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin navtex` at its defaults, in about four
minutes, at a load of 2 to 3: three runs, each 20 s of four busy
channels, then 20 messages at each of eight SNRs, then an hour of noise
alone. The decoder is `navtex`, written from the recommendations; the
test transmitter, `tests/navtex_modulator.py`, is written from them too,
apart from it. The three rules pass:

- **Processor time**: four channels take 11.4% of one core at the
  median, 11.7% at most, within the rule's 20%, their filters about 6.5%
  of it.
- **Weak signals**: at 3 dB, 99.99% of the characters right and every
  message with its identity, within the rule's 99% and 95%. At 1 dB,
  98.1% and 96.7%; at 0 dB, 82.4% and 90%; at -1 dB, 42.2% and 33.3%.
- **Nothing invented**: no message returned that was not sent, over the
  signals nor the hour of noise alone, where no station was found
  either. 22 characters of 77,034 shown wrong without a mark, 0.029%,
  within the rule's 0.1%: all of them at 0 dB and under, none from 1 dB
  up. At -2 dB alone they are 0.16%, among 89% lost and marked.

| SNR in 500 Hz | Right | Lost, marked | Wrong, not marked | Messages with their identity |
| --- | --- | --- | --- | --- |
| -2 dB | 10.9% | 88.9% | 0.16% | 5.0% |
| -1 dB | 42.2% | 57.7% | 0.05% | 33.3% |
| 0 dB | 82.4% | 17.6% | 0.03% | 90.0% |
| 1 dB | 98.1% | 1.9% | 0 | 96.7% |
| 2 dB | 99.1% | 0.9% | 0 | 98.3% |
| 3 dB | 99.99% | 0.01% | 0 | 100% |
| 6 and 10 dB | 100% | 0 | 0 | 100% |

A character is one of a text as sent, compared with the one shown at its
time; those of a message missed count as lost.

**One rework** came before this measure, on brief trials that failed two
rules:

- **Four channels took 30% of a core**, 24% for their filters alone: a
  channel brought to 2 kS/s at once needs 15,000 taps. It now comes at
  12 kS/s, and the decoder brings it to 2 kS/s itself.
- **3% of the characters were wrong**, nearly all in the wrong case: a
  shift lost left what followed it in letters for figures, or the
  reverse. A text is now read once its message ends: what stands between
  two signals lost takes the case that the shifts around it agree on,
  and is lost too where nothing tells it.

A third fault showed on the trials: a station that began soon after
another's end could be read at the first one's timing, where
some signals exist by chance, and its message was missed. It now takes
the first one's place as soon as its signals come back twice as often.

**The two copies are read together**, where M.476-5 has a receiver take
the copy that exists: each element is weighed by how sure it is, over
both copies, and a signal is kept only when it is clearly likelier than
any other. Trials compared the two on the same signals, one by one, with
margins on both sides of the one kept. At -2 dB the recommendation's way
was wrong without a mark on 10 to 14% of the signals, this one on under
0.5%; from 1 dB up, this one was right more often too. While a station
faded, each copy alone existing one time in four, the recommendation's
way made up a signal about four times in ten, this one less than one
time in a hundred.

White noise alone is measured. On trials with crackles laid over the
signal, a few signals in a thousand came wrong without a mark, by either
way: what medium waves give is for the owner's reception to tell.

### NAVTEX's pull requests

1. This design, with the fax's and their decisions in
   [`scoping.md`](scoping.md).
2. The spike: the decoding blocks, `tests/navtex_modulator.py`, the
   measure against its rules
   ([NAVTEX's spike's result](#navtexs-spikes-result-2026-12-27)).
3. The plugin's engine: `--decode navtex`, its messages, the stations'
   list, the plans' `decoder`, the suggestion, the fake rtl_tcp's device
   and `tools/watch_plugin.py`.
4. Its tab, on the mock-up that the owner approved.
5. The saved journal and the JSON output.

### NAVTEX's done when

The owner, on roamer with the RSPdx-R2, starts NAVTEX from the suggestion
at 518 kHz and reads a station's message whole, sees its repeat update
the line, its probable station and its place on the map, on the desktop
and the iPhone, and saves a journal.

### Where NAVTEX stands (2026-12-27)

Everything below was tested on synthetic signals of fictitious stations:
no real NAVTEX station has been received with it yet.

- **Pull requests 1 and 2**: the design, and the spike, whose result is
  above.
- **Pull request 3, the plugin's engine**: `navtexplugin`, on the
  spike's blocks.
  - **Its channels**: the three frequencies, which every band plan now
    names (`decoder`), and the free one. The free frequency reads only
    what is laid out as NAVTEX's, between `ZCZC` and `NNNN`:
    GMDSS.1/Circ.22's Annex 9 lists shortwave stations that send in the
    same code without saying whether they lay their messages out so.
  - **Reserved**, the receiver is tuned 94 kHz above the highest
    frequency held, 612 kHz for 518 and 490 kHz. An RTL-SDR in direct
    sampling tunes no lower than half its rate, 512 kHz; and the images
    of the two, 706 and 734 kHz, fall there between medium wave's
    channels, whether 9 or 10 kHz apart.
  - **A message** is keyed by its frequency and identity. Another
    reception is the same message unless more than two words, and more
    than a tenth of them, came whole in both copies and differ, so that a
    corrected word or a lost one starts no new line. The best copy is the
    one that misses the fewest characters, what a copy cut short lacks
    beside the other counted; the later one among equals. 500 messages
    are kept at most.
  - **Lost samples** are replaced with silence: the station stays
    followed and what was missed shows lost. After 16 s without a
    sample, or at a recording's end, the message under way ends, cut
    short.
  - **The stations' list**: 267 lines, 166 on 518 kHz, 81 on 490, 8 on
    4209.5, 7 of China's national service on 486 and 5 of Japan's on 424,
    from the circular's 271, those that it gives twice merged, and Surt,
    in Libya, left out, as it has no position there. The probable
    station's position goes with the message, and is placed again as the
    antenna's changes.
- **Pull request 4, its tab** (`navtextab.js`), as the approved mock-up
  shows it, and its icon in Decode's menu, a coast station's mast.
  - **The map** opens on its stations and the antenna together, rather
    than on the antenna alone, as they stand hundreds of miles away, and
    follows them until the user moves it. Its view is kept apart from the
    other plugins' maps' (`mapview.js`, `setKind`).
  - **A mast** is a station, by its place, whatever its messages, letters
    and frequencies. One without a position is not drawn.
  - **A row pressed** opens the message's card and turns its station blue;
    the view moves only when the station is out of sight. The card
    closed, the rows of all the station's messages stay highlighted, as
    after a press on its mast.
  - **Seen** counts from the latest reception. The card gives it in UTC,
    with its day once 12 hours have passed.
  - **The name** given is that of one letter on one frequency; two names
    given to one place show side by side on its mast.
- **Pull request 5, its journal and output**, both off at first, a
  reception as it came in each, not the best copy, and one whose identity
  did not come whole too.
  - **The saved journal**, a text file with the common head, the time of
    the message's last character: `518 kHz, SA45, Port Alder (probable),
    Navigational warning, 2nd reception, 4 characters lost: ` then the
    text on the same line, its line breaks written as spaces.
  - **JSON** on port 8440, beside LoRa's 8439: `time`, `frequency_hz`,
    `identity`, `letter`, `type`, `kind`, `number`, `probable_station`
    (`name`, `country`), `reception`, counted from 1, `lost`, `complete`
    and `text`, its line breaks kept. Without its whole identity,
    `identity` is null and `heard` gives the characters that came. The
    names that the user gives stay in the interface.

## Weather fax, the twelfth plugin

Designed with the owner on 2026-12-27, right after NAVTEX: the weather
charts that some twenty stations send by fax on shortwave, received only.
Its spike's rules passed the same day
([The fax's spike's result](#the-faxs-spikes-result-2026-12-27)), and its
engine and its tab are built
([Where the fax stands](#where-the-fax-stands-2026-12-27)).

### The fax's decisions (2026-12-27)

Taken with the owner, in this order:

- **A station from a list, or the VFO**: one station at a time, chosen
  in a shipped list or its frequency typed, decoded on its own channel
  while the receiver covers it, the VFO free, Radiolack working out the
  1.9 kHz between a station's frequency and the dial; or the audio that
  the VFO plays. Set aside: the VFO alone, as SSTV, which holds it for
  hours and leaves the 1.9 kHz to the user.
- **Two corrections by hand**: a chart may be shifted sideways and
  straightened, during its reception or after it, the image saved
  keeping both. Set aside: automatic alone, which loses a chart joined
  late.
- **In one lot**: each chart started, framed and ended by its tones; one
  joined late kept and marked incomplete; the speed and the index of
  cooperation automatic, or imposed; SSTV's gallery, the latest 50 in
  memory, with Save, Download and Save every image, off at first; no
  stations' programme and no scheduled reception at first; the weather
  text that a station also sends by radioteletype left to a plugin of
  its own.
- **No sending, an exception**: an amateur licence allows a fax on the
  amateur bands, so that the owner's rule of 2026-12-06 would have it
  built and greyed. Asked by name, the owner agreed to leave it out:
  SSTV already has Send an image, greyed
  ([`outputs-and-transmit.md`](outputs-and-transmit.md), Inventory).
- **The receiver reserved**, asked with the tab's mock-up: it may be, as
  for AIS and NAVTEX, tuned beside the station chosen.
- **A suggestion near a station**: the button under the frequency shows
  while the VFO is within 3 kHz of a frequency of the list, the signal's
  middle or the dial, and starts the decoder on that station. Set aside:
  none, as the band plans name no fax; and one whenever a frequency of
  the list lies within the span, which on shortwave is nearly always.

### What the fax is

From the WMO's Manual on the Global Telecommunication System (WMO-No.
386, Volume I, 2009 edition), Part III, section 5, read on 2026-12-27:

- **The signal**: a tone whose frequency is the grey, 1500 Hz black, 2300
  Hz white, 1900 Hz the middle; on shortwave, the carrier 400 Hz either
  side of the station's frequency. Germany's service gives 425 Hz.
- **A chart**: a tone of 300 Hz for 5 to 10 s, for the index of
  cooperation 576, or 675 Hz for 288; 30 s of phasing, black and white
  once a line, which gives the speed and the line's start; the lines;
  450 Hz for 5 s, then 10 s of black.
- **The lines**: 60, 90, 120 or 240 a minute; the length of one is pi
  times the index, 1810 pixels at 576 and 905 at 288. The United States'
  list of the world's stations gives 120 lines and 576 for all its charts
  but four, at 90 lines.
- **No sync per line**: a clock's error adds up. Over ten minutes at 120
  lines a minute, one part per million slants a chart by 2 pixels, 30 by
  65. The manual allows a station 5.

### The fax's input

- **Listen**, as APRS's: a station's channel, FM-demodulated from the
  receiver's samples, or the VFO's audio in USB.
- **The list**, `web/fax-stations.json`: each station's name, country
  and frequencies, from the United States' National Weather Service,
  "Worldwide Marine Radiofacsimile Broadcast Schedules" (7 March 2025),
  which says itself that it may be incomplete or wrong, each checked
  against its own service's document where one is read. Most of its
  frequencies are the signal's middle; a few are the dial's, 1.9 kHz
  below: each entry says which, and the interface shows the middle, with
  the dial beside it.
- The band plans name no fax frequency: each is one station's.

### The fax's charts

- **Automatic**: the tones start, frame and end a chart. Without the end's
  tone, it ends at the next start, or once no signal has come for a
  while, or at the longest chart that an image may hold (8192 lines).
- **Joined late**: the lines are kept from the first ones that look like
  a chart, at the setting's speed or at 120 lines a minute, marked
  incomplete.
- **The slant**: the receiver's frequency correction applied to the
  lines' clock first, as LoRa's (`Block.rate_scale`), then the hand's.
- **By hand**: Shift and Straighten under the chart, kept with it, for
  every client; the lines are kept as received, so that a correction may
  be taken back.

### The fax's tab

Chosen by the owner on a mock-up kept outside the repository, on a
desktop and an iPhone, approved on 2026-12-27 before any code of the
interface, the buttons never over the chart on the iPhone:

- **The line under the head** says the station, its frequency, a
  receiver's dial in USB and what is heard: "Hamburg, 7880 kHz (USB dial
  7878.1) · station heard", "a chart starts" or "nothing heard".
- **The chart** stands between its buttons, above and below it: Live, or
  its time, and Adjust, Live, Save and Download; under it, Fit, the whole
  chart, or Full size, a pixel of the chart a pixel of the screen, which
  the mouse or a finger moves. The one being received shows as high as it
  has come, from the top; at its own size, it follows its latest line.
- **The info line**: the line being received and since when, the speed and
  the index, the tuning's error; for one that ended, its station,
  frequency, lines and time. In amber, incomplete, and joined late, which
  Adjust frames.
- **Adjust** opens Shift, half a chart's width either way, and Straighten,
  400 pixels at the chart's last line either way, a slider each from its
  middle, − and + a pixel at a time, and Reset. The chart follows the
  slider at once, every other interface once it is released.
- **The tuning indicator**, from 1000 to 2800 Hz, marks black and white.
- **The gallery** and the journal are SSTV's, each chart by its time and
  station, drawn as corrected, without a progress bar, as nothing tells a
  chart's length.

### The fax's limits

- Fading and interference show as noise in the chart: a fax has no error
  correction.
- One station at a time.
- The 60 and 240 lines a minute, and the index 288: written from the WMO's
  manual, no station of the list uses them.

### The fax's spike

On the test modulator's made-up charts, needing no receiver
(`tools/measure_plugins.py --plugin fax`). Its rules, set with the owner
on 2026-12-27 before the measure, each SNR in 3 kHz; if one fails, the
blocks are reworked, twice at most, then the owner decides:

| Question | Passes when |
| --- | --- |
| What does it cost? | From 2.4 MS/s, back to back, the channel's filter included, receiving a chart takes under 10% of one core. |
| Are the charts framed? | At 3 dB, 95% of the charts are started by their tone, at the right speed, framed within 5 points of 1810, and stopped at their end. |
| Is the image right? | At 10 dB, 95% of the black points and 95% of the white ones are right; at 20 dB, the greys are right within 2% on average; a chart of ten minutes, once straightened, stays straight within one point. |
| Is a chart joined late kept? | At 10 dB, 95% of them are, begun within 30 s and marked incomplete. |
| Does it invent? | No chart over an hour of noise alone, nor from a station at rest, its carrier alone, and no chart cut in two. |

White noise is kinder than shortwave, whose fading and interference the
measure does not reproduce; the owner's reception tells.

`tests/test_measure_plugins.py` runs the measure briefly, never reading
its figures.

### The fax's spike's result (2026-12-27)

Measured on the owner's laptop, roamer, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin fax` at its defaults, in about four
minutes, at a load of 1 to 2: three runs, each 20 s of a chart from
2.4 MS/s, 8 short charts at each of five SNRs, of every speed, index and
phasing, a chart of ten minutes at 10 and at 20 dB and 8 charts joined
late; then an hour of noise alone and an hour of a carrier at rest. Each
carrier is up to 50 Hz off, each clock 30 parts per million. The decoder
is `fax`, written from the WMO's manual; the test transmitter,
`tests/fax_modulator.py`, is written from it too, apart from it. The five
rules pass:

- **Processor time**: a chart being received takes 5.8% of one core at
  the median, 6.5% at most, within the rule's 10%, the channel's filter
  about 5% of it.
- **Framing**: at 3 dB, the 24 charts sent were all started by their tone,
  at the right speed, framed within 3.6 points and ended by their tone.
  At 0 dB, 23 of 24.
- **The image**: at 10 dB, 99.3% of the black points and 99.9% of the
  white ones right, within the rule's 95%; at 20 dB, all of them, the
  greys within 0.2%, for the rule's 2%. Straightened by the clock's
  error, the last lines of a chart of ten minutes are in line with the
  first ones, to the point.
- **Joined late**: the 24 charts were all kept, marked incomplete, and
  shown 16 s at most after they were joined.
- **Nothing invented**: no chart returned that was not sent, over the
  noise nor the carrier, and none in two.

| SNR in 3 kHz | Charts framed | Farthest from their first point |
| --- | --- | --- |
| 0 dB | 95.8% | 5.2 points |
| 3 dB | 100% | 3.6 points |
| 6 dB | 100% | 3.4 points |
| 10 dB | 100% | 1.9 points |
| 20 dB | 100% | 1.7 points |

**How a point is judged.** A received point is compared with what the
station sent while it lasted, and left out where that was two greys. A
received line never begins exactly with a sent point: compared one for
one instead, after the shift and the straightening that a hand gives,
94.2% of the black points are right at 10 dB and 92.1% at 20 dB, under
the rule's 95%. That is half a point's place at the edges of strokes two
points wide, not noise, since it does not fall as the signal rises; no
eye sees it. The rule was read the first way, which tells what the
reception does.

**Before this measure**, brief trials set the thresholds, so that a tone
and a phasing are found at 0 dB, and tried a wider channel, 5.6 kHz, which
costs more and gives no better an image. On trials apart from the rules,
charts through two paths of 0.5 to 2 ms fading 0.2 to 1 time a second,
from 10 to 20 dB, were framed and never cut, 12 of 12, and
radioteletype at 50 and 75 bauds, which the same stations send, started
no chart.

### The fax's pull requests

After NAVTEX's, the owner's mock-up approval before the tab's:

1. The spike: the decoding blocks, `tests/fax_modulator.py`, and a measure
   whose rules are settled with the owner first
   ([The fax's spike's result](#the-faxs-spikes-result-2026-12-27), #426).
2. The plugin's engine, its list, `--decode fax`, after what the core
   lacked for it, images in grey that grow while received (#427)
   ([Where the fax stands](#where-the-fax-stands-2026-12-27)).
3. Its tab: the gallery, the chart being received, Shift and Straighten,
   and the suggestion ([The fax's tab](#the-faxs-tab)).

### The fax's done when

The owner, on roamer, chooses a station of the list, receives a chart
whole without touching the VFO, saves it, then joins one late, shifts and
straightens it, on the desktop and the iPhone.

### Where the fax stands (2026-12-27)

Pull request 2, the engine, in `faxplugin`:

- **The list**: 21 stations on 71 frequencies, in
  `web/fax-stations.json`, from the United States' list of 7 March 2025.
  Two stations' frequencies are given as the dial's, Athens' and
  Bangkok's, and Hamburg's are those of its service's own document. A
  station and a frequency are one choice of the setting, its value both,
  as two stations share 17146.4 kHz. A list that does not read leaves
  Another frequency, and the output says why.
- **No station is chosen at first**: the plugin waits and says so, as it
  does when started with `--decode fax`. Another frequency, the signal's
  middle, wins over the station while typed.
- **The channel**: 3 kHz at 12 kS/s around the middle, or the VFO's audio
  in USB, brought down by 1.9 kHz, which the same decoder reads.
- **The receiver reserved** is centred 94 kHz above the station, at AIS's
  rates; below 506 kHz, further above, so that an RTL-SDR sampling
  directly, which tunes no lower than half its rate, still takes it.
- **The chart being received** goes to the interfaces in grey, its room
  growing by 512 lines. It goes on over samples lost, their place grey,
  and ends after a minute without any.
- **What ends a chart** is told with it: its tone, the next chart, the
  silence, the longest image or the plugin's stop; only the tone, on a
  chart framed by its phasing, makes it complete. The end's tone places
  the last line within one, at 240 lines a minute, and exactly at 120.

Pull request 3, the tab ([The fax's tab](#the-faxs-tab)), in
`web/faxtab.js` and `web/imagesview.js`:

- **Shift and Straighten**: the engine keeps two numbers per chart, its
  shift in pixels and its slant in parts per million of a line, by the
  chart's key, the same while it is received and once it ended
  (`Plugin.adjust`, `Results.adjust`). Its lines and its files stay as
  received, and each interface draws them corrected, so that a slider is
  followed at once and no file goes round again; `tests/test_faxtab.py`
  checks that both draw the same pixels. The engine corrects the file
  that it saves, in the thread that writes it. A chart saved, then
  corrected again, may be saved again, a file of its own.
- **Its cost**, as a remote device may ask for it: a correction is two
  bounded numbers. Saving the longest chart, 8192 lines of noise, takes
  10 ms to correct and 4 MiB, line by line, then 1.7 s to compress; one
  corrected chart is saved at a time on each radio, as the samples are
  processed in the same worker threads. On a four-core laptop, USB
  playing, 744 corrections and 147 saves of such charts asked for in
  25 s cut no audio.
- **Kept with the chart** in memory, as long as the chart is.
- **The suggestion** takes its stations from the Station setting's
  choices, not from the band plan; of two stations on nearly the same
  frequency, the nearest. It shows only where the whole channel fits
  within the span, so that a press never starts it waiting.

- Tested on the test modulator's charts and the fake rtl_tcp's `fax`
  device alone: no real station has been received with it yet.

## ACARS, the thirteenth plugin

Designed with the owner on 2026-12-28, one question at a time, after the
weather fax: the messages that aircraft and their airlines exchange by
radio, received only, the second plugin of private correspondence
([Private correspondence](#private-correspondence)). It is built, over
classic ACARS and VDL Mode 2
([Where ACARS stands](#where-acars-stands-2026-12-31)). The order was
NAVTEX's: a spike, the engine, a mock-up of the tab, then its code; then
the same for each step after it.

### ACARS's decisions (2026-12-28)

Taken with the owner, in this order:

- **One plugin, classic ACARS then VDL Mode 2**, id `acars`, in the same
  table, as FLEX came to Pagers: both carry the same messages, and the
  user need not know which one a channel uses. Set aside: classic ACARS
  alone; both from the first version.
- **Two views, Messages then Aircraft**: a line per message, its time,
  aircraft, flight, type in words and text; a row per registration, its
  flight, latest message and count, a press opening its card. Set aside:
  the aircraft alone; the messages alone.
- **The text as received, the public formats read further**: the text
  always shows as it came, its type in words. The out, off, on and in
  times are read, then, in a step of their own, the controllers' messages
  (CPDLC) and the position reports (ADS-C), ported from libacars. A map
  shows only once a position came, as the ISM sensors'. Set aside: the
  text alone, without a map; the airlines' own formats read by deduction,
  which could show wrong positions.
- **Every known channel within the span at once, and a free one**: the
  VFO stays free, and the receiver may be reserved, as NAVTEX's. A
  frequency enters the band plans only from an official document; the
  free channel serves for the others. Set aside: the VFO's channel alone;
  no free channel.
- **In one lot**: the private family's rules, as Pagers'; only messages
  whose check passes, the correction set by the spike; the blocks of one
  message joined; a retransmission counted, not shown again; an aircraft
  kept an hour after its latest message, 1,000 messages kept; a name given
  by the user to an aircraft; a setting, Only these aircraft, empty at
  first, the others dropped as they are decoded; a saved journal in text
  and a JSON output on 127.0.0.1, port 8441, both off at first; no link
  with ADS-B's aircraft at first, as ADS-B gives the ICAO address and
  ACARS the registration, and no shipped list ties the two; no
  transmission, not even greyed, as no amateur licence allows it.

### What ACARS is

ARINC Specification 618, which defines the messages, is sold. The copies
found on third parties' servers were not used. What follows comes from
public documents and, where none gives it, from open decoders' sources,
read as facts:

- **The signal** (WAVECOM's public help on ACARS): 2400 bits a second as
  audio, minimum-shift keying between 1200 and 2400 Hz, on an ordinary
  AM carrier of the aeronautical band. A bit equal to the one before is
  a whole period of 2400 Hz, a bit that changes half a period of
  1200 Hz, which `acarsdec`'s demodulator confirms.
- **A block** (the same help): 16 characters of ones, `+*`, two `SYN`,
  `SOH`; then a mode, the aircraft's registration on 7 characters, an
  acknowledgement, a label of 2 characters, a block identifier, `STX`, a
  text of 220 characters at most, `ETX`, or `ETB` when another block
  follows; then a check of 16 bits and `DEL`. A character is 7 bits, the
  lowest first, then an odd parity bit.
- **The check** (`libacars`, MIT): the CCITT polynomial, 0x1021, the
  lowest bit first, from zero, over the characters with their parity from
  the mode to `ETX` or `ETB`.
- **The direction** (the same help): a digit as the block identifier is
  an aircraft's message, a letter the ground's. An aircraft's text begins
  with a message number, three characters and a letter that counts the
  blocks, then the flight on 6 characters.
- **VDL Mode 2** (ICAO Annex 10, Volume III, Part I, chapter 6): 31,500
  bits a second, D8PSK, on channels of 25 kHz, 136.975 MHz being the
  common signalling channel of the whole world. It carries the same
  blocks. Read whole for its own spike, on the 2007 consolidation:
  - **The signal** (6.4.2): 10,500 symbols a second, each a change of phase
    by eighths of a turn that says three bits, through a raised cosine of
    0.6, all of it at the transmitter. A carrier within 5 ppm for an
    aircraft and 2 ppm for the ground, the symbols within 50 ppm.
  - **A burst** (6.4.3.1): five symbols of ramp-up, a unique word of
    sixteen, then, scrambled, a reserved symbol, the length on 17 bits with
    five of parity, and the octets, in rows of 249 with six check octets of
    a Reed-Solomon code, interleaved; a short last row is sent with four
    check octets, two or none.
  - **The frames** in it, HDLC's between flags, are in ICAO's Doc 9776,
    which was not read. Facts from dumpvdl2's source (GPL-3.0-or-later)
    take its place, nothing of it copied: two addresses of 28 bits, three
    of them the type and 24 the address, an aircraft's being its ICAO
    address, a control octet and a check; an information frame that begins
    with `FF FF 01` carries an ACARS block, whose end is as on the classic
    carrier (libacars, MIT).

### ACARS's channels

Read on 2026-12-28, for the plugin's pull request, which adds them to the
band plans ([`band-plan.md`](band-plan.md)) with `decoder: "acars"`:

| Region | Classic ACARS | Document |
| --- | --- | --- |
| Europe, France | 131.525, 131.725, 131.825 MHz | ICAO EUR Doc 011, edition 2025, Part II, table of 2.1: "reserved for ACARS data link"; Regulation (EU) 1079/2012, article 2 |
| Americas | 131.450, 131.550, 131.725, 131.825 MHz | 47 CFR 87.173 and 87.287: the frequencies of the aircraft data link test stations |
| Asia-Pacific | 128.800, 131.450, 131.550, 131.725, 131.850 MHz | ICAO's Asia-Pacific office, Seminar on Frequency Use, SP/05, September 2024 |

- **What these documents do not say**: the FCC names the frequencies on
  which data links are tested, not every one in service, nor the link of
  each: those of 136 MHz are taken as VDL Mode 2's. The Asia-Pacific
  paper lists its frequencies as registered for a data link, and says that
  those under 136 MHz may in fact carry ACARS; 128.800 MHz is China's
  alone. Secondary sources give more channels in the United States,
  129.125, 130.025, 130.450 and 131.125 MHz among them: the free channel
  serves for those, decoded over both links.
- **VDL Mode 2**: 136.700 to 136.975 MHz every 25 kHz in Europe (EUR Doc
  011, 2.2), 136.675 MHz until the end of 2027, when it leaves the plans;
  136.850 and 136.900 to 136.975 MHz in 47 CFR 87.287; 136.900 to
  136.975 MHz in Asia-Pacific.
- **What a receiver reaches**: the two groups lie some 5 MHz apart, so
  that an RTL-SDR hears one at a time. The classic channels of a region
  fit within 1.024 MS/s, but for 128.800 MHz.
- **The core's `channels` input**, as FT8's and NAVTEX's: a box per
  channel, the classic ones all ticked, and the free one; the tab says
  which are decoded and which lie outside the span. It waits while none
  lies within it.
- **Six of VDL Mode 2's at once** (the owner, 2026-12-31): Europe has
  thirteen, and Radiolack decodes six channels together. The user ticks
  those they want, the first six from 136.975 MHz down at first, and the
  tab names those left out beyond. Set aside: all of them at once, the
  limit of six raised, for about 47% of one core by the spike's measure.
- **Never suggested**, as every plugin of the private family, whatever
  the band plan says.

### ACARS's messages

- **A message** has its time, direction, aircraft, flight, type in words,
  frequency, level and text. A label that no public source explains shows
  as it is, "Label 5Z", never guessed.
- **The types' names** come from public documents, Eurocontrol's Datalink
  Performance and Capacity Analysis, 2024 report, first: the general
  response, the link test, the airport information, the weather requests,
  the messages of the aircraft's own systems with the system that sends
  them.
- **The out, off, on and in times**: no public document found gives the
  layout of an aircraft's report. OAG's public note gives that of the
  messages between ground stations alone. Two open decoders were read as
  facts, `acarsdec` (GPL-2.0-only, nothing copied) and
  `acars-decoder-typescript` (MIT): they agree on four labels, QP, out,
  QQ, off, QR, on, and QS, in, each the departure and the destination,
  four letters each, then the hour and the minute. They differ on QA to
  QF, and the numbered labels are airlines' own: those stay text, never
  guessed. Nothing read says that a time is UTC: it shows as sent.
- **The position reports** are ADS-C's, which an aircraft sends to a
  control centre over ACARS under the labels B6 and H1. Their public
  documents, ARINC 622 and 745, are sold and were not read: libacars
  (MIT), read and ported from, gives their layout. Each has its own check,
  apart from ACARS's.
- **The controllers' and pilots' messages** are CPDLC's, in the FANS 1/A
  form that ACARS carries, under the labels AA and BA, and H1. ICAO's
  Global Operational Data Link Document (second edition, 26 April 2013),
  Appendix A, which it publishes, prints the phrases with their numbers.
  How their bits are laid out is in ARINC 622 and RTCA DO-219, sold and not
  read: libacars (MIT), read and ported from, gives it.
- **A retransmission** is the same block, from the same aircraft or to it,
  within the minutes that a sender goes on trying: it is counted.
- **Several blocks** are joined by the message's number and letter from an
  aircraft, and by the block identifiers that follow each other from the
  ground, each block's check having passed. A message that lacks a block
  shows once it was waited for, marked incomplete.
- **An aircraft** is an entity keyed by its registration. The ground's
  messages name the aircraft that they are for, so that they join its row.
  The ground stations' own broadcasts name none: they stay among the
  messages.
- **Lost samples** ([Lost samples](#lost-samples-2026-12-24)): a loss
  ends the block under way, which could not pass its check.

### ACARS's privacy

The private family's defaults: started from Decode or `--decode` alone;
the line on the law in Decode and in the settings; in memory unless saved;
nothing received in the log or a problem report, neither a registration
nor a name given; nothing decrypted, an encrypted text showing as the
characters received. Only these aircraft keeps the others out of every
view, file and output.

### ACARS's limits

- A receiver on the ground hears the aircraft, and the ground stations
  only when one is near: conversations often show one side.
- The airlines' own formats stay text.
- ACARS by satellite and on shortwave (HFDL) are not in it.
- No database of aircraft, no lookup online, no feeding of a community
  site.
- Nothing is transmitted nor shown greyed.

### ACARS's tests

- **A modulator written for the tests** (`tests/acars_modulator.py`),
  importing NumPy alone, apart from the decoder: fictitious registrations
  and flights, made-up texts, the check computed bit after bit, the
  tones, AM at several depths, a carrier offset, a clock a little off and
  white noise.
- **End to end**: two devices of the fake rtl_tcp program, `acars` and
  `acars-vdl2`; the journal and the output read back; nothing received in
  the log.
- **VDL Mode 2's own modulator** (`tests/vdl2_modulator.py`), likewise.

### ACARS's spike

On the test modulator's fictitious blocks, needing no receiver
(`tools/measure_plugins.py --plugin acars`), their carriers within 1 kHz
of the channel's centre, their clocks within 100 parts per million and
their modulation depths from 60 to 90%. Its rules, set with the owner on
2026-12-28 before the measure, each C/N that of the carrier in 25 kHz; if
one fails, as in the other spikes, the blocks are reworked, twice at most,
then the owner decides:

| Question | Passes when |
| --- | --- |
| What does it cost? | From 2.4 MS/s, back to back, the channels' filters included, five busy channels at once, a region's four and the free one, take under 20% of one core. |
| Does it find the blocks? | At 8 dB, 95% of them. |
| How many wrong bits are put right? | Of none, one and two at most in a block, the most that return nothing that was not sent. |
| Does it invent? | No block returned that was not sent, over the whole measure and an hour of noise alone. |

White noise is kinder than the air, whose fading, reflections and
colliding aircraft the measure does not reproduce; the owner's reception
tells.

`tests/test_measure_plugins.py` runs the measure briefly, never reading
its figures.

### ACARS's spike's result (2026-12-28)

Measured on the owner's laptop, roamer, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin acars` at its defaults, in about six
minutes, at a load of 1.6 to 1.9: three runs, each 300 blocks at each of
ten C/N, their texts of none to 220 characters, and 20 s of five busy
channels from 2.4 MS/s; then an hour of noise alone. The decoder is
`acars_link`, written for Radiolack; the test transmitter,
`tests/acars_modulator.py`, is written apart from it. The four rules pass,
one wrong bit put right at most:

- **Processor time**: five busy channels take 15.2% of one core at the
  median, 16.0% at most, within the rule's 20%, their filters about half
  of it.
- **Blocks found**: all 900 at 8 dB, for the rule's 95%, and 95.6% at
  4 dB.
- **Nothing invented**: no block returned that was not sent, over the
  measure nor the hour of noise, whatever the bits put right.
- **One wrong bit put right, not two**: over the measure, two returned
  nothing false either (16.9% of one core at the median, 17.9% at most),
  which alone would have kept two. A trial apart from the measure, on
  138,000 made-up blocks with 0.2 to 1% of their bits wrong, told them
  apart: two returned 3 false blocks beside 30,347 right ones, one none
  beside 18,693. A false block is a message that nobody sent, shown as
  received; two would find 98.6% of the blocks at 4 dB rather than 95.6%,
  and nothing more from 6 dB.

| C/N in 25 kHz | None put right | One at most | Two at most |
| --- | --- | --- | --- |
| 2 dB | 39.4% | 59.8% | 70.1% |
| 3 dB | 63.2% | 82.6% | 91.3% |
| 4 dB | 86.0% | 95.6% | 98.6% |
| 5 dB | 94.9% | 99.3% | 99.9% |
| 6 dB | 99.4% | 100% | 100% |
| 8 dB and above | 100% | 100% | 100% |

**What it does not tell**: one correction is not proven never to be
wrong, only not seen to be on those trials. Fading, reflections, two
aircraft at once and a receiver's own faults are not in the measure.

### ACARS's tab

Chosen by the owner on a mock-up kept outside the repository, approved as
it was on 2026-12-30, before any code of the interface:

- **The line under the head** says which channels it decodes and which lie
  outside the span: "131.525, 131.725 and 131.825 MHz decoded".
- **Messages | Aircraft**, the messages first.
- **Messages**, the latest sent first: its time, the aircraft, by the name
  that the user gave it, "To" before it for the ground's, its flight and
  its type in words on one line, then its text under it as sent, line for
  line, in the fixed-width font. `[part missing]` is amber. A message
  without a text, a link test or a general response, is one dimmed line.
- **Aircraft**: Aircraft, Flight, Messages, Seen, how long ago its latest
  message came, and Message, that message on one line, its type first; the
  latest heard first until a column is chosen.
- **An aircraft's card**, on a press on its row: its name, which the user
  may change, its registration and flight, its messages and how many were
  sent again, then its latest message, with its time, who sent it, its
  type and label, its channel and its whole text.
- **On one view**, a phone's: the table keeps Aircraft, Seen and Message;
  the card is a sheet.

The times, on a second mock-up approved as it was the same day:

- **Messages**: a report's line above its text, "Took off at 12:14 · ZZAA
  to ZZBB", or "Left the gate", "Landed" and "Reached the gate"; its text
  stays under it.
- **The card**: the flight's Route, and the times told so far, each under
  its event's words, before the latest message.
- **ACARS's icon** in Decode: a message with an aircraft in it.

The positions and the map, on a third mock-up approved as it was the same
day:

- **The map** shows once an aircraft reported its position: above
  **Messages | Aircraft** beside the spectrum; last on one view,
  **Messages | Aircraft | Map**. Without a position, the tab stays as it
  was.
- **On the map**, an aircraft where its latest report put it, and the line
  to its next two waypoints when it told them.
- **Messages**: the report in words above its text, "45.6200, -34.3500 ·
  37,000 ft at 11:52:07 UTC · next 46.5000, -40.0000 at 12:21 UTC",
  "Emergency" first when the aircraft signals one.
- **The card**: Position, Reported at, Altitude, Speed, Track and Next
  point, before the latest message; what a report did not tell is left
  out, and an emergency's Report says so.

The controllers' and pilots' messages, on a fourth mock-up approved as it
was the same day:

- **Messages**: each phrase on a line of its own above the text, then
  "Answers:" and the words of the message that it answers, dimmed, when
  that one came; a pilot's MAYDAY or PAN PAN PAN in amber.
- **Aircraft**: those words in the Message column, rather than the text.
- **The card**: Says and Answers, across it, before the text.

The reports in the Message column, said yes to by the owner on 2027-01-02,
on lines written out as they would show:

- **Aircraft**: while an aircraft's latest message is a report, its words
  rather than its text, "Position report: 45.6200, -34.3500 · 37,000 ft at
  11:52:07 UTC", "Emergency" first for an emergency's, or "Off: Took off at
  12:14 · ZZAA to ZZBB". The next waypoint stays in **Messages** and in the
  card, and the text in the card.
- An aircraft's entity keeps what its reports told after they came: its
  `report` field says that the latest message is itself one, and the next
  message, which shows its own text, clears it.

VDL Mode 2's channels, on a fifth mock-up approved as it was on
2026-12-31:

- **The settings**: a box per channel in two columns, the classic ones,
  then VDL Mode 2's from the top, those of the band plan in use alone;
  **Another channel**, decoded over both links; and **Band**, the link
  that a reserved receiver is set to, 131 MHz or 136 MHz.
- **The line under the head**: channels that follow each other by their
  ends, "136.850 to 136.975 MHz decoded"; in amber once more than six lie
  within the span, "136.725 MHz left out, six at once at most".
- **An aircraft's card**: its ICAO address, and the link after its
  channel, "136.925 MHz, VDL Mode 2".
- **Messages** and **Aircraft** stay as they were: the link is in the card
  alone.

### VDL Mode 2's spike

On the test modulator's fictitious messages, needing no receiver
(`tools/measure_plugins.py --plugin vdl2`), a burst each, their texts of
none to 220 characters, their carriers within 1 kHz of the channel's
centre and their clocks within 50 parts per million. Its rules, set with
the owner on 2026-12-30 before the measure, each C/N that of the burst in
25 kHz; if one fails, the blocks are reworked, twice at most, then the
owner decides:

| Question | Passes when |
| --- | --- |
| What does it cost? | From 2.4 MS/s, back to back, the channels' filters included, six busy channels at once, as many as Radiolack decodes together, take under 25% of one core. |
| Does it find the messages? | At 16 dB, 95% of them. |
| Does it invent? | No message returned that was not sent, over the whole measure and an hour of noise alone. |

VDL Mode 2 needs a stronger signal than classic ACARS: three bits a symbol
lie closer together than one. On white noise, a perfect decoder that
compares each symbol with the one before finds 95% of the messages of
150 octets near 14 dB.

`tests/test_measure_plugins.py` runs the measure briefly, never reading
its figures.

### VDL Mode 2's spike's result (2026-12-30)

Measured on the owner's laptop, roamer, an Intel Core i7-7500U, with
`tools/measure_plugins.py --plugin vdl2` at its defaults, in about twelve
minutes, at a load of 1.7 to 2.7: three runs, each 300 messages at each of
ten C/N, and 20 s of six busy channels from 2.4 MS/s; then an hour of noise
alone. The decoder is `vdl2_link`, written for Radiolack from Annex 10; the
test transmitter, `tests/vdl2_modulator.py`, is written apart from it. The
three rules pass, after one rework:

- **Processor time**: six busy channels take 21.7% of one core at the
  median, 22.4% at most, within the rule's 25%, their filters a third of
  it.
- **Messages found**: all 900 at 16 dB, for the rule's 95%, and 98.4% at
  13 dB. It does better than a decoder that compares each symbol with the
  one before, as it takes the carrier's phase from many symbols.
- **Nothing invented**: no message returned that was not sent, over the
  measure nor the hour of noise.
- **The rework**: a first short run, 20 messages at each C/N, had failed
  two rules, 25.8% of one core and 80% of the messages at 16 dB. The
  receiver let real bursts go when it was handed a whole second at once;
  it now takes its samples in short pieces, and its search and its
  carrier's phase cost less.

| C/N in 25 kHz | Messages found |
| --- | --- |
| 10 dB | 19.0% |
| 11 dB | 60.2% |
| 12 dB | 91.7% |
| 13 dB | 98.4% |
| 14 dB | 99.8% |
| 15 dB | 99.9% |
| 16 dB and above | 100% |

The decoder also reads the model signal published with dumpvdl2: one burst
of two frames, their checks right, neither of them ACARS.

**What it does not tell**: the frames' layout and the way ACARS stands in
them come from other decoders' sources, not from ICAO's manual, for the
decoder and the test transmitter alike: a mistake there would show only on
real aircraft. Fading, reflections, two bursts at once and a receiver's own
faults are not in the measure. More than six VDL Mode 2 channels exist in
Europe, and Radiolack decodes six at once: which ones is the user's choice
([ACARS's channels](#acarss-channels)).

### Where ACARS stands (2026-12-31)

Everything below was tested on synthetic signals of fictitious aircraft:
no real one has been received with it yet.

- **Pull requests 1 and 2**: the design, and the spike, whose result is
  above.
- **Pull request 3, the plugin's engine**: `acars`, on the spike's
  blocks.
  - **Its channels**: a box for each of the seven that the band plans
    name, those of the plan in use alone being decoded and, since pull
    request 9, shown, and the free one.
  - **Reserved**, the receiver is tuned 50 kHz above the highest channel
    held, at 1.024 MS/s first: 131.875 MHz for Europe's three,
    131.900 MHz for Asia-Pacific's four around 131 MHz. 128.800 MHz is
    then left out, as it needs a rate that a small receiver may not take.
  - **A message's blocks**: an aircraft's are placed by the letter of
    their number, in whatever order they come, so that a block that never
    came is known. The ground's follow each other by their identifiers, A
    to W in a ring; nothing tells that the first of them was missed.
  - **A message that lacks a block** shows after 660 s from an aircraft,
    90 s from the ground, libacars's own waits, marked incomplete, with
    `[part missing]` where a block never came.
  - **A retransmission** is the same block again within 660 s, or 90 s
    for one without a text, whose identifier soon comes round again. It
    is counted on its aircraft's entity: a message already shown does
    not change.
  - **The types in words** are those that Eurocontrol's report, WAVECOM's
    help and libacars's sources name, sixteen labels, with three systems
    of the aircraft's own; pull request 5 adds its reports' four.
  - **Only these aircraft** ignores hyphens, which some aircraft leave
    out, and drops the ground stations' own broadcasts too, as they name
    no aircraft.
  - **The saved journal** has a line per message, and the JSON output,
    on port 8441, an object, its text as received; neither holds the
    names given.
- **Pull request 4, its tab** (`acarstab.js`), as the approved mock-up
  shows it.
  - **A message that lacks a block** is told minutes after those that
    followed it: Messages puts it back where it was sent, and it leaves a
    later message as its aircraft's latest one.
  - **An aircraft known by a message under way alone** has its row, whose
    card counts what was sent again, without a latest message yet.
  - **The line under the head** is NAVTEX's, shared (`decodedLine`).
- **Pull request 5, the out, off, on and in times** (`Message.report`),
  under the four labels alone.
  - **A report that is not laid out so**, without its time for instance,
    stays text; so does one that lacks a block or that the ground sent.
  - **A flight's times** stay on its aircraft until another flight's
    report: another number or route, or a departure after an arrival. A
    gate's time corrected drops those that followed it, and a report told
    late changes nothing.
  - **The JSON output** gives `event`, `event_time`, `departure` and
    `destination`, null for any other message. The saved journal keeps the
    text as received, the type in words before it.

- **Pull request 6, the position reports and the map**
  (`acars_adsc.py`, ported from libacars, MIT; `Message.position`). 300
  random fictitious reports read the same as by libacars itself.
  - **A report that does not read whole**, whose check fails, whose
    registration is not its message's or whose accuracy says that the
    position is lost, stays text. So do the ground's requests.
  - **Its time** is told in seconds past the hour: its hour is that of its
    reception, or the one before. Unlike a flight's times, it is UTC.
  - **An aircraft's latest report** replaces all that the one before told.
    It stays while the aircraft does, an hour after its latest message:
    Reported at says how old a position is.
  - **The map** is NAVTEX's kind, opening on the aircraft and the antenna
    together rather than on the antenna alone: such reports come from far.
    A plugin whose views begin with its journal may now have a map.
  - **The JSON output** gives the report as `position`, null for any other
    message.
- **Pull request 7, the controllers' and pilots' messages**
  (`acars_cpdlc.py`, `Message.exchange`). 6,312 random fictitious messages,
  every phrase among them, read the same as by libacars itself.
  - **Where it comes from**: 248 of the 263 phrases are in ICAO's document,
    compared one by one; it leaves the 15 others undefined, and libacars
    alone gives them. The types, their ranges and their units are ported
    from libacars's C code, which asn1c made from definitions that its
    author does not publish. Nothing of asn1c is copied: the bits are read
    by Radiolack's own code.
  - **A message that does not read whole**, to its last bit and its check,
    or that names another aircraft than its own, stays text, as a clearance
    read in part misleads. So do the withdrawn uM178 and the numbers past
    dM80.
  - **What a message answers** is the latest of that number from the other
    side, to or from the same control centre since their latest connection
    received, while its aircraft stays in the list. Nothing is said of one
    that never came. Numbers run from 0 to 63, then again: a message missed
    after such a turn would leave the older one named.
  - **Its values** are never converted: they are what was said.
  - **The saved journal** gives the words before the text, and the JSON
    output `cpdlc`, null for any other message.
- **Pull request 8, VDL Mode 2's spike** (`vdl2_link`), whose result is
  above.
- **Pull request 9, VDL Mode 2 in the plugin** (`Link`): each channel comes
  at its link's rate, 12 or 42 kS/s, to a receiver of its own; what follows
  a block is the same whatever its link.
  - **The order of the six**: the free channel first, over both links,
    which counts for two; then the classic boxes; then VDL Mode 2's from
    the top. A receiver of 2.4 MHz holds one link's alone. At 8 MS/s
    around 134.2 MHz both lie within the span: Europe's three classic
    channels then leave room for three of VDL Mode 2's, more once some are
    unticked.
  - **Reserved**, Band chooses the link, the two too far apart for a small
    receiver: 137.025 MHz for Europe's 136.850 to 136.975 MHz. It holds
    the channels that are decoded, six at most.
  - **What is left out**: a frame without an ACARS block, the link's own
    exchanges and the ATN's, is neither shown nor counted.
  - **The ICAO address** is the one that the frame gives the aircraft,
    whichever side sends. It ties a registration to ADS-B's aircraft;
    nothing uses it so yet.
  - **The JSON output** gives `link` and `icao_address`, null over classic
    ACARS; the saved journal names VDL Mode 2 after the frequency.
  - **A receiver off frequency**: in a check outside the repository, at
    20 dB, all the test modulator's messages came with their carrier 4 kHz
    off over VDL Mode 2, 29 ppm, and none 2 kHz off, 15 ppm, over classic
    ACARS, whose carrier is sought within 1.5 kHz.

### ACARS's pull requests

1. This design, with its decisions in [`scoping.md`](scoping.md) (#430).
2. The spike: the decoding blocks, `tests/acars_modulator.py`, the measure
   against its rules
   ([ACARS's spike's result](#acarss-spikes-result-2026-12-28)).
3. The plugin's engine: the channels, the reservation, the band plans,
   `--decode acars`, the saved journal and the JSON output, the fake
   rtl_tcp's device and `tools/watch_plugin.py`.
4. Its tab, on the approved mock-up ([ACARS's tab](#acarss-tab)).
5. The out, off, on and in times, on a second mock-up approved first.
6. The position reports, ported from libacars, with the map, on a third
   mock-up approved first.
7. The controllers' messages, ported from libacars, apart as their coding
   is much larger, on a fourth mock-up approved first.
8. VDL Mode 2's spike, its rules settled with the owner first: the
   decoding blocks, `tests/vdl2_modulator.py` and the measure
   ([VDL Mode 2's spike's result](#vdl-mode-2s-spikes-result-2026-12-30)).
   Nothing of dumpvdl2 needed porting.
9. VDL Mode 2 in the plugin, its channels, its reservation and its tab, on
   a fifth mock-up approved first.

`acarsdec` is under GPL-2.0-only as a whole: nothing of it is ported, and
the classic decoder is written for Radiolack.

### ACARS's done when

The owner, on roamer, starts ACARS from Decode on their region's channels,
reads the messages of the aircraft within reach, whole and with their
types in words, sees each aircraft's row and gives one a name, on the
desktop and the iPhone, and saves a journal; then does the same on VDL
Mode 2's channels. Or a spike's report closes a step and says why.

## Adding a plugin

What ADS-B's and APRS's pull requests took, as a checklist for the next
plugin, written on 2026-12-08 for a session that starts from this file
alone. The design comes first: each plugin is designed with the owner
one question at a time, its decisions written in a section of its own
here and a line in [`scoping.md`](scoping.md)'s table, and a spike
measures its decoding before any plugin code where the cost is unknown
(`tools/measure_plugins.py --plugin ID`, rules set before the measure).
Then one pull request per step, as APRS's were
([Its pull requests](#its-pull-requests)):

1. **The decoding blocks**, in `src/radiolack/plugins/`, apart from the
   plugin and tested alone, as `mode_s`, `afsk` and `ax25` are; a
   block taken from another project only under a licence compatible
   with GPL-3.0-or-later, named in its docstring and in
   `packaging/copyright`. One that goes on from a block of samples to the
   next, for a symbol, a frame or a slot, must say what it does when some
   are missing in between
   ([Lost samples](#lost-samples-2026-12-24)).
2. **The test modulator**, in `tests/` as `mode_s_modulator.py` and
   `afsk_modulator.py` are, importing NumPy alone: the signal from
   known content with noise, fictitious identifiers only, its checksums
   computed apart from the decoder's tables; and a device of the fake rtl_tcp program
   (`tests/fake_rtl_tcp.py`, `FakeRtlTcp`'s `sky` in `tests/fakes.py`)
   that serves it at the plugin's frequency.
3. **The plugin**, `src/radiolack/plugins/ID.py`, whose `PLUGIN` (the
   `core.Plugin` declaration: input, rates, settings, some of them
   `planned` by the band plan, `entity_names`, `track_s`, `journal`,
   `suggested`, local outputs, for one that reserves its receiver,
   where it tunes it, and, for one that works at the satellites' passes,
   `unreported`) is named in
   `PLUGINS` (`plugins/__init__.py`); `--decode ID` in `cli.py`, the
   manual page (`packaging/radiolack.1`) and `tests/test_cli.py`;
   `tests/test_ID.py` end to end on the modulator's samples, and
   `tests/test_radioproc.py` for a radio in its own process.
   `tests/test_channel_rates.py` takes the plugin by itself and checks
   that its channels come at the rate it asks for, whatever the
   receiver's; it lists the plugins that reserve one.
4. **The band plan**: the `decoder` field on the entries that the
   plugin decodes, in every `bandplan-*.json` from the primary
   documents ([`band-plan.md`](band-plan.md)), which gives its planned
   frequency and the suggestion's button (`suggestions.js`,
   `tests/test_suggestions.py`, `tests/test_bandplan.py`).
5. **The views**: the table's columns and the journal in `plugins.js`,
   the entities on the map with their shapes in `shapes.js` (the arrow
   by default), units through a field's key between braces in `says`
   (protocol version 8); `tests/test_plugins_view.py` in Node and
   `tests/test_browser.py` in the three browsers. A map's settings,
   background, rings, dimming, labels and tracks, are each plugin's own
   with nothing to add ([`map-settings.md`](map-settings.md)).
6. **The saved journal and the local outputs**, if the plugin has
   them: the journal's format beside the format's own programs, each
   output on 127.0.0.1 alone, and anything that would transmit through
   `transmit.request`, which refuses it
   ([`outputs-and-transmit.md`](outputs-and-transmit.md)).
7. **In every pull request**: [`protocol.md`](protocol.md) with any
   message or field, its version raised for an incompatible change;
   README.md for anything the user sees; AGENTS.md's layout for each new
   module, test and tool; a "Where … stands" section here; and
   `tools/watch_plugin.py PORT ID` to read the entities from a
   Radiolack running on the fake rtl_tcp. A new plugin also joins the
   states and the maps that `tests/test_engine.py`,
   `tests/test_server.py` and `tests/test_remote_server.py` list one by
   one, the outputs' ports of `tests/test_plugin_outputs.py` and the
   journals' files of `tests/test_recordings.py`: run the five before
   pushing.

The safety rules of AGENTS.md hold throughout: no real receiver, no
rtl_tcp and no SoapySDR search unless the owner asks in the
conversation, tests on ephemeral ports without the network, and never
a transmission that no amateur licence allows, even greyed.

## Pull requests

1. This design, with its decisions in [`scoping.md`](scoping.md).
2. The interface's design: mock-ups, the owner's choice, written into
   this file. No code before it.
3. The spike: ADS-B's decoding core, its modulator,
   `tools/measure_plugins.py`, the measure and its decisions: measured
   on 2026-12-03 ([Result](#result-2026-12-03)), its rules settled on
   2026-12-04.
4. The plugins' core: a plugin and its radio, the thread and its queue,
   the inputs, `PLUGINS`, the protocol's states and commands, the
   settings and `--decode`, with a plugin made for the tests. Built on
   2026-12-04 without three of them, on the owner's yes: the recording
   input comes with the satellite, the first plugin that needs it;
   `--decode` with ADS-B, the first plugin it can start; and the
   results' views with the pane (7), while the results already cross the
   protocol ([Where the core stands](#where-the-core-stands-2026-12-04)).
5. Reserved receivers, and how the interface shows them: the engine
   and the protocol done on 2026-12-04
   ([Where the core stands](#where-the-core-stands-2026-12-04)); the
   interface done the same day, after ADS-B, with the hatched span, the
   greyed centre and rate, the amber tag with Release and the refusals
   named, the chip's lock and its card moving to 7
   ([Where the reserved receiver's interface stands](#where-the-reserved-receivers-interface-stands-2026-12-04)).
6. ADS-B: the spike's decoder completed, its results, the fake rtl_tcp's
   device, `--decode`: done on 2026-12-04, with `tools/watch_plugin.py`
   for the check before the pane
   ([Where ADS-B stands](#where-ads-b-stands-2026-12-04)).
7. The pane, its tabs and the views, Decode and the plugins' settings
   in their tabs ([Interface](#interface)), remote devices and the
   iPhone included; split in two on the owner's choice (2026-12-04): 7a,
   the computer's, remote browsers included, done the same day
   ([Where the pane stands](#where-the-pane-stands-2026-12-04)); 7b,
   the iPhone's: the results full screen from the handle, "‹ Spectrum",
   and the settings and the lock's card as sheets at the bottom, done
   the same day
   ([Where the iPhone's pane stands](#where-the-iphones-pane-stands-2026-12-04)).
8. The offline map, with the antenna's position and its controls on
   touch screens; split in two on the owner's choice (2026-12-05): 8a,
   the data, the antenna's position and the map on the computer and in
   remote browsers, done the same day
   ([Where the map stands](#where-the-map-stands-2026-12-05)); 8b, its
   touch screens, done the same day
   ([Where the map's touch screens stand](#where-the-maps-touch-screens-stand-2026-12-05)).
9. A plugin in its own window, on the computer.

Then the plugins after ADS-B, in their order.

## Done when

ADS-B's step is done when Radiolack, started with `--decode adsb` on
the computer next to the receivers, shows the aircraft within reach of
its ADS-B antenna in a table and on the offline map, on the owner's
desktop and iPhone, at the positions a public tracker gives them; or when
the spike's report closes the step and says why. Each plugin after it
gets its own "done when", written when its turn comes: APRS's is in
[its section](#aprss-done-when), the satellites' in
[theirs](#the-satellites-done-when), SSTV's in
[its own](#sstvs-done-when), ISM's in
[its own](#isms-done-when), AIS's in [its own](#aiss-done-when), the
pagers' in [theirs](#pagers-done-when), Meteor-M's in
[its own](#meteor-ms-done-when), FT8 and WSPR's in
[its own](#ft8-and-wsprs-done-when), LoRa's in
[its own](#loras-done-when), ACARS's in
[its own](#acarss-done-when).

## Limits

- No decoder of another project runs beside Radiolack: it decodes what
  its own code decodes, fewer ISM sensors than rtl_433 knows, for one.
- No plugin from outside the repository.
- Nothing encrypted is decrypted, but by LoRa's plugin with a key that
  the user types.
- Radiolack feeds no community site: its local outputs serve a feeder
  that the user runs, and Beast's timestamps serve no MLAT.
- A reserved receiver serves nothing else, and ADS-B takes one whole.
- APRS decodes one channel per radio, at 1200 bauds only, and never
  answers: no digipeating, no gateway, no acknowledgement, which are
  built behind the gate and shown greyed.
- The offline map is coarse: coastlines, borders, places and airports;
  an online background or a tile file, chosen by the user, shows more.
- A satellite's images decode after its pass, not as it goes: Meteor-M's
  LRPT alone ([Meteor-M's limits](#meteor-ms-limits)).
- A scheduled pass takes its receiver from whatever uses it, after a
  minute's notice that any interface may answer with Skip; the
  scheduler opens no receiver by itself ([Scheduling](#scheduling)).
- ISM decodes one channel per radio, the protocols that Radiolack
  writes or ports and those that the user describes; it decrypts
  nothing, neither a meter's content nor a rolling code, and transmits
  nothing, not even greyed.
- Pagers decodes POCSAG on one channel per radio, FLEX designed to
  follow (FLEX in Pagers),
  shows only the addresses that the user keeps when the user names
  some, decrypts nothing, and sends a page only as a greyed function
  on the amateur bands.
- FT8 and WSPR decode in one pass per slot, a few dB short of WSJT-X
  at the weakest, upload nothing to PSK Reporter or WSPRnet, and
  transmit only as greyed functions on the amateur bands
  ([FT8 and WSPR's limits](#ft8-and-wsprs-limits)).
- LoRa reads frames of SF 7 to 12, a few channels at once; Meshtastic's
  direct messages stay unread, whatever the keys, and LoRa APRS alone
  gets transmit functions, greyed ([LoRa's limits](#loras-limits)).
- SSTV decodes the VFO's audio alone, one image at a time per radio,
  and keeps no audio to decode an image again; its gallery holds the
  latest 50 images until the plugin stops.
- The satellites' plugin moves the VFO alone, and the receiver once at
  most; it points no antenna, and sends nothing to a satellite while
  the gate is closed, its voice uplinks waiting for the voice's design.
- On an iPhone, the results and the spectrum show one at a time, and no
  plugin gets a window of its own.
- With the Orca screen reader on, WebKitGTK 2.54.3's page process
  crashes as soon as the focus reaches ADS-B's map, in Radiolack's
  window and in a bare WebKit view of the same page alike, not with the
  map's markup alone nor without ADS-B: a fault of WebKit's that the
  page's content sets off, which ARIA change is still to find. Left for
  later on the owner's word (2026-12-08).

## Open questions

- A database of aircraft registrations and types: its source, licence
  and size.
- A plugin's own window on Windows and macOS, whose window shells are
  chosen before v4.
