# Radiolack agent guide

Receive-only SDR receiver for every frequency its receivers cover, with
ham-focused band plans (Python 3.11+, aiohttp; web interface shown in a
native window), rewritten from scratch: v0 replaced the airband explorer on
`main` on 2026-11-10, and work continues there. User documentation is in
README.md. Design decisions, milestones and open questions are in
docs/design/scoping.md: read it before substantive work. The milestones
after v3 are designed in docs/design/coverage-and-precision.md (shortwave,
tuning to the hertz, the band plan from 0 Hz to 10.5 GHz: each pull
request's rules and limits) and docs/design/later-milestones.md (SoapySDR
and those that follow, up to v4); docs/design/range-scan.md designs the
range scan that replaces the sweep and the signals scan,
docs/design/bookmark-categories.md the bookmarks' categories,
docs/design/plugins.md the plugins, the decoders that Radiolack ships,
and their interface, with what adding one takes (Adding a plugin), docs/design/map-settings.md the maps' settings,
set from each map, their buttons and the satellite background, and
docs/design/outputs-and-transmit.md the transmit functions built behind
one gate and shown greyed, the VFO's voice among them (its Part 3).
docs/design/ui-mockup.html is the layout's first reference (the look's
is Conventions' Visual direction), and docs/design/lessons.md
keeps what the rewrite reuses from the airband explorer, whose code stays in
the history under the tag `v0.1.0`.

## Layout

- `src/radiolack/`: `cli` (entry point: `--ui`, `--port`, `--remote`,
  `--scan`, `--decode`, repeated, the plugins started on the first radio
  at start, `--output`, repeated, their local outputs turned on and
  saved there before, `--bias-tee`, `--rtl-sdr`, `--rtl-tcp`, `--soapy`, the last
  three together and repeated, a radio each, four at most, one rtl_tcp),
  `allocator` (glibc's allocator, set as Radiolack's process and each
  radio's start so that it keeps the memory that the blocks' arrays free,
  which it otherwise hands back to the system and takes again at every
  block, about 900 page faults a block at 2.4 MS/s: its mapping and trim
  thresholds through `mallopt`, both or neither, as either alone makes
  more page faults than neither, above what a block needs at 8 MS/s, and
  never where the environment sets glibc's allocator itself; the
  measuring tools set it as Radiolack does; `tests/test_allocator.py`
  counts the page faults of a program of its own),
  `server` (aiohttp on 127.0.0.1,
  own event loop in a background thread; interface files, read once at
  start, the `/stream` WebSocket, the recordings' downloads
  (`/recordings/<file>`), the maps' tiles (`/tiles/<key>/<z>/<x>/<y>`)
  and the plugins' images
  (`/plugin-images/<radio>/<plugin>/<number>/<view>`), part by part, few
  at once (`_ImageDownloads`) and to a device little ahead of what it
  acknowledged (`_Pace`), so that none holds up its sound,
  on both listeners; starts the scan given at start;
  remote access's HTTPS listener, a second application with a runner of
  its own, in the same loop, which follows the computer's addresses while
  on), `remote` (remote access: the
  local certificate authority, with `cryptography`, the access code, paired
  devices with their sessions and interface preferences, the private
  addresses to listen on), `engine` and `radio` (the engine holds its
  radios, four at most, each the engine of one receiver, in `radio`, a
  receiver read by one radio at most, which any client adds and removes,
  but the first, which stays, each radio after the first in a process of
  its own (`radioproxy`, `radioproc`),
  the radios given at start or those used last, saved with their sources
  and scanner settings, and the radios' list for every client, with
  each one's centre frequency and the names given to the devices, which
  any client changes, and a radio's receiver released from the plugin
  that holds it for any client, whichever radio it shows, and what
  they share: the clients, each showing one radio, the first until it
  chooses another, the bookmarks, the
  band plan, the observations, the kept scans, the preferences, the
  satellites, the user's ones changed by any client, their orbital
  elements, imported from a file's path by this computer's interfaces
  alone in a worker thread, and CelesTrak's option, theirs alone too,
  remote
  access's and the update check's states, the search for SoapySDR
  devices, the recordings folder, its list and deletions, and the store;
  the rest is each radio's: reads a source, removes the DC offset, shares spectrum frames, the source
  state, the demodulation settings, the bookmarks, the scanner state, the
  signals found, the recording state, the SoapySDR devices found and the
  update check's findings with
  clients, sends audio to those that ask, and the fine spectrum of the
  VFO's channel, computed once while at least one asks, remote clients'
  with fewer bins, passes their changes on,
  switches between kinds of
  sources, restores and saves the settings and the source in use, a
  receiver's own once its source learns which it reads; lists the RTL-SDR
  receivers plugged in for the interface that asks, reading sysfs then,
  and at the rise of a pass whose receiver, ticked by its serial number, no
  radio is known to read (`Scheduler._seek`), never otherwise, and opens one by its serial number for any client;
  searches for
  SoapySDR devices when this computer's interface asks, never at start
  nor for a remote client, never the drivers of the devices in use, and
  opens one chosen among them, by its driver and serial number, or by the
  device arguments that this computer's interfaces alone give, never
  while a search runs; sends a
  problem report to this computer's interface that asks; measures the
  carrier at the VFO for the interfaces that ask, gathering the VFO's
  channel, unblanked, only while one waits, and sends each the result
  alone; checks
  the rtl-sdr driver's computation on that carrier for the interfaces that
  ask, moving an R820T's or R828D's centre off its grid for a few points,
  then back whatever ends the check, and saves what it found; runs the
  automatic calibration for any client, on demand only, tuning the
  receiver and the VFO to each standard-frequency station within reach
  and back, whatever ends it, and sends every client its state, the
  latest forgotten with another receiver; keeps the
  interfaces' preferences, this computer's
  and each paired device's, and the antenna's position, which this
  computer's interfaces alone set and every client gets, and the names
  given to the plugins' entities, which any client changes and every
  client gets; runs the memory scan, which tunes the VFO for
  every client and, with a receiver that tunes, visits the ticked
  bookmarks outside the span window after window, and the range scan
  (the protocol's sweep), which steps such a receiver across a range, or
  searches the current window alone without tuning it, for a number of
  passes or without end, and may tune the VFO alone to each window's
  active signals in turn, in the band plan's mode ("signals" starts it
  over the current window, listening), one scan at a time on each radio, saving the
  receiver's settings of its start and bringing the receiver back once
  stopped, unless on a signal or a bookmark; sends each signal found and each observed channel
  with the frequency it shows on, the band plan's channel or the 100 Hz;
  keeps the observations, the simulated band's excepted, and
  sends them to the client that asks; keeps each range scan, the
  simulated band's excepted, under the name given at its start, sends
  the kept scans to every client and a kept scan's channels to the
  client that asks, and renames and deletes them for any client; records the VFO's audio, and an
  RTL-SDR's raw I/Q, when a client asks, never on the simulated band,
  until a client stops it or a new audio rate (the audio), a new sample
  rate or another receiver (the I/Q), the disk or the WAV limit does,
  lists the recordings folder and deletes from it for the client that
  asks; runs each radio's plugins for any client, remote ones included,
  and sends their results to the clients that follow them, and saves a
  plugin's journal while it runs, when a client asks, never on the
  simulated band, until a client, the plugin's stop or the disk stops
  it, the recordings folder unchanged meanwhile, and a plugin's channel
  likewise, until its rate changes too; runs a plugin on an I/Q
  recording of the folder in place of its radio's samples, for this
  computer's interfaces alone, whatever the source; reserves a
  radio's receiver for a plugin, tuning it where the plugin asks, then
  refuses from every client, naming the plugin, whatever would move it,
  but the plugin's own settings, which move it in place, and brings the receiver and the VFO back at the release, the settings
  saved meanwhile those of the reservation's start; idle without
  clients unless a scan, a recording or a plugin that takes samples
  runs, a scheduled pass reading through the Meteor-M or the audio
  recording that it starts, nothing read before its rise, nor once that
  Meteor-M decoded and saved it; remote clients get neither
  the storage, update nor remote access states, nor the recordings
  folder, which they may not change, nor the SoapySDR device arguments,
  which they may not give, may not search for SoapySDR devices, and get
  lighter spectrum frames),
  `recordings` (the audio's WAV files, the plugins' saved journals,
  text files of a line per frame, or JSON lines (`.jsonl`) or NMEA
  sentences (`.nmea`) with their time inside (`HEADLESS_SUFFIXES`), or
  `.txt` lines that hold it (`headless`), a journal in parts a file per
  part, named after its part too, made at its first line, the parts
  stopped together (`JournalRecording`'s `parts`, `files`), the
  plugins' saved images, PNG files
  written at once from a worker thread (`save_image`), named after their
  start, plugin and label, and a view's name after them for an image
  seen several ways, and the raw I/Q's SigMF files, data
  and metadata, the I/Q in the receiver's format, `cu8`, `ci8`,
  `ci16_le` or `cf32_le`, with `radiolack:full_scale`, a declared optional
  extension, where an integer format's full scale is not its type's;
  each recording written by a thread of its own, in batches of 4 MiB at
  most, that checks the free space before each write, and the WAV limit
  for the audio, the I/Q waiting for the disk bounded by its rate and
  format; named after their start, frequency and mode, or sample rate for
  the I/Q, or their start and plugin for a journal; what is logged of one
  that a satellite's pass started or stopped out of the problem reports
  (`Recording.unreported`); the recordings folder, `$XDG_DATA_HOME/radiolack/recordings`
  unless the user chose another, its checks and its list; opening a
  recording's file to download it, and deleting a recording, with an I/Q
  recording's metadata, only for the files named as recordings; an I/Q
  recording's length from the format its metadata names; an I/Q
  recording of the folder read back for a plugin, whatever program
  wrote it, its metadata read whole, 16 MiB at most, its stretches'
  centres and times, its samples as the sources give theirs
  (`IQReader`, `iq_samples`); and a plugin's channel recorded, in
  `cf32_le`, a channel that follows a satellite labelled with its own
  frequency, the Doppler that it followed noted in annotations,
  `radiolack:doppler_hz`, once a second at most (`ChannelRecording`)),
  `radioproxy` and `radioproc` (a radio in a process of its own,
  later-milestones.md, section 5: `RadioProcess`, the engine's stand-in
  for the radio, starts `python3 -m radiolack.radioproc` over a socket
  pair, keeps its states and hands its frames to the clients; the
  process runs the unchanged `Radio` against copies of what the radios
  share, sent again when they change, and sends back its states, frames,
  refusals, settings, kept scan, observations and log records, each with
  whether the problem reports leave it out, written by its event loop
  alone, whatever thread logs, and the parts of its plugins' images that
  the server asks for (`plugin_image`), one at a time each; a call that fails is answered and logged,
  never ending it; framed
  JSON headers with binary data, the frames dropped for a parent behind,
  a message beyond the bounds left out and logged by its sender, a reply
  then an error for the interface that asked;
  closed, it releases its receiver, killed after 10 s; its socket closed,
  as when Radiolack's process ends however it ends, it releases its
  receiver too, ending itself 10 s later whatever a call stuck in a
  module's C code waits for (`_Deadline`), so that no orphan keeps the
  device open; one that ends unasked takes its radio away),
  `pngfile` (PNG files, RGB or grey of 8 bits a colour, 8192 pixels a
  side at most (`MAX_SIDE`), with the standard library alone, for the
  plugins' images, and those that it wrote read back),
  `report` (problem reports: the latest warnings and errors of the
  `radiolack` logger, kept in memory from `cli`'s start, which still writes
  them on the error output; those logged within `unreported`, a context
  manager and a decorator that covers its own thread alone, never around
  an `await`, are left out, as whatever logs something of a satellite's
  pass must do: a report, which the user may make public, gives neither
  the text nor the time of such a line, and says that it leaves some
  out; `tests/test_report.py` reads the package's syntax trees and fails
  on a warning or an error on the passes, or of a module that knows them
  (`KNOWING`), neither within it nor listed with why a report may give
  it (`REPORTED`); the report's facts, without the receiver's
  address or frequency, the home folder written `~`; GitHub's page for a
  new issue with it, the oldest messages left out to keep its address
  short; Radiolack sends nothing itself), `transmit` (transmission's
  gate and seam, outputs-and-transmit.md, Safeguards and The seam:
  `ENABLED`, the literal False, and `request`, the one function through
  which anything asks to transmit, a KISS program's frames and WSJT-X's
  readers' replies included,
  which refuses first, counts the refusals by radio and plugin for the
  plugins state's `refused`, logs them at most once a minute by
  `Losses`, never a frame's content, and refuses again past the gate
  until the enabling, the voice's TX, the protocol's `ptt`, one of them
  for `VFO`; `voice_audio`, each block of the voice's audio that an
  interface sends, refused first, counted and logged likewise, never
  kept; `configure`, the protocol's `transmit` and `voice` commands,
  refused first likewise, counting nothing; and behind the gate, never
  run while it is shut, each stage driven by the tests into a list of
  their own: `Station` and `STATION`, the station's settings, their
  defaults empty, none and the lowest, never read from a file, its
  `locator`, for FT8's messages, never logged; `check`,
  pure, the call sign, the function's switch, identification, the band
  among the licence's (the band plan's `amateur` bands) and the rate
  (`Rate`); `check_voice`, the voice's, its switch, a paired device
  allowed (`Station.allow_paired`), the mode and the whole channel
  within the licence's bands; `Ptt`, the voice's push to talk, held or
  toggled, one device at a time, ended by the release, half a second
  without audio, the longest time or the engine, on its caller's clock;
  `Channel`, a radio's channel access, a queue of a few
  frames, CSMA with p-persistence and slot time on a detector of a busy
  channel, one transmission at a time within a time-out;
  `tests/test_transmit.py` reads its syntax tree and the package's, never
  changes the gate, and `tests/test_transmit_functions.py` drives the
  stages), `modulate` (the modulators, outputs-and-transmit.md, Part 3,
  The modulators, behind the gate, pure: audio at 12 kHz into I/Q at a
  device's rate and an offset, block after block, the level left to the
  gain; `Chain`, the voice's fixed chain, its band-pass, automatic level
  and peak limiter, and `Advanced`, its Compression, Bass, Treble and
  FM's deviation; `FmModulator`, its pre-emphasis, CTCSS tone and
  1750 Hz burst, and `fm`, which `afsk.fm` calls; `SsbModulator`, USB
  or LSB from a complex band-pass; `AmModulator`; `morse`, the CW
  identification's audio; 12 kHz to 192 kHz filtered, then linearly to
  the device's rate, and the offset by a table of turns;
  `tests/test_modulate.py` reads every output back through `demod`'s
  NFM, USB, LSB and AM, never through `transmit`), `voice` (the VFO's
  voice, outputs-and-transmit.md, Part 3, behind the gate: `VoiceSettings`
  and `Identification` with their defaults, `VOICE` and
  `IDENTIFICATION`, and their `choices`, which the hello gives; where
  it would transmit, `planned`, the shift Automatic from the band plan's
  `repeater_shift`, None or typed, or a followed satellite's FM
  repeater uplink corrected for the Doppler with its tone
  (`satellite_uplink`); the mode's channel (`occupied_hz`); Transmit
  through (`through`); the reminder's and automatic identification's
  timing, CW by `modulate.morse` or the user's recording,
  `voice-id.wav`, 5 s at most (`read_voice_id`, `write_voice_id`); the
  log of transmissions, a line in text or CSV in the month's file of
  the recordings folder (`Logged`, `log_line`, `append_log`); and
  `Voice`, the checks, push to talk, the chain and the modulator handing
  I/Q to a `send` of its caller's, and SSTV's images (`image`), and
  FT8's and FT4's messages and WSPR's beacon through it (its
  `function`, `ft8`, `ft4` or `wspr`, which take no automatic
  identification, `NAMED`): the
  same checks, push to talk's one transmission at a time for the
  image's length, which Longest transmission bounds, the modulator
  without the chain, a slice at a time ahead of the clock
  (`IMAGE_AHEAD_S`, `IMAGE_SLICE_S`), and the log's `sstv`, `ft8`, `ft4` or `wspr`, which nothing builds while
  the gate is shut; `tests/test_voice.py` drives it on its own clock into a list,
  read back through `demod`'s NFM), `drmlib` (DRM's compiled component,
  later-milestones.md, section 6: radiolack-drm's library,
  `/usr/lib/TRIPLET/radiolack/libradiolack-drm.so`, or the file that
  `RADIOLACK_DRM_LIBRARY` names, loaded through ctypes, its interface's
  version, `ABI`, compared with `drm/radiolack_drm.c`'s and its self-test
  run, or `Unavailable` saying why; `python3 -m radiolack.drmlib` says
  which), `drm` (DRM's channel decoder, later-milestones.md, section 6,
  pull request 3: robustness mode B at 10 kHz, mode A since pull
  request 6a and modes C and D since 6b, the layout of the mode found at
  each acquisition, and since 6c every occupancy that a mode takes, the
  search on 10 kHz then the FAC's occupancy, its symbols found again on
  its layout (`Status.occupancy`), the others refused by name; `tables`, ETSI ES 201 980's, Dream
  consulted for the conventions, none of its code; `layout`, a frame's
  pilots and cells; `coding`, the convolutional code, its puncturing and
  tails, the interleavers, the energy dispersal, the CRCs and `Viterbi`,
  the compiled decoder called once per block; `mlc`, the multilevel
  decoding with its iterations; `fac`, `sdc` and `msc`, the three
  channels, part A's streams before part B's; `ofdm`, DRM told from noise
  against a control lag, the robustness modes' timings, an AM broadcast
  named, the frequency pilots choosing the integer offset and the time
  pilots the frame, and the symbols followed by the first path of the
  channel's impulse response and the common phase, a jump
  after samples lost found by the guard, the frame's first symbol named
  again by the time pilots, two frames since the jump folded where a
  start from before it stands higher, the symbols meanwhile kept out of
  the channel's estimate; `channel`, the 2D Wiener
  estimate, in time then in frequency, as Dream's; `receiver`, the VFO's
  channel at 48 kHz in, the multiplex frames and `Status` out; pull
  request 4, the audio: `audio`, the audio
  service's stream into samples, the first or the one chosen since pull
  request 6e (`playing`), at the codec's rate, by the SDC's audio
  entity, its text bytes apart, AAC's super frame and its borders beyond
  4,095 bytes, xHE-AAC's frames gathered across super frames with their
  delayed borders, each frame's CRC, the concealment's fades and the
  multiplex frames lost (`lost`), and why the audio cannot play; `aac`,
  libfaad2's `libfaad_drm.so.2` through ctypes, `Unavailable` naming the
  package; `usac`, xHE-AAC through FFmpeg's libavcodec 61.19 (7.1) or
  later through ctypes, its log silenced, the SDC's xHEAACStaticConfig
  written as the AudioSpecificConfig that FFmpeg reads, unchecked on a
  broadcast; `text`, the text message's segments and their CRC; pull
  request 7a, the data: `sdc`'s `Application`, type 5's data
  applications; `packets`, the packet mode's packets, their data units
  by packet id and the MSC data groups, EN 300 401's, with their CRCs,
  and `DataStreams`, each application's groups frame after frame;
  `journaline`, TS 102 979's objects into pages, kept until their
  timeout, 2,048 at most; pull request 7b, `mot`, EN 301 234's MOT
  header mode, its headers and segments, and TS 101 499's slideshow,
  the latest JPEG or PNG image, its kind told by its first bytes, shown
  at its TriggerTime until its ExpireTime, another format refused, an
  object stopped for `STALE_S` let go, the directory, compressed
  objects and URLs left out, the station's names for its images
  never logged; pull
  request 5, the VFO's DRM mode: `mode`, `DrmMode`, the receiver and the
  audio in a thread of their own behind a queue of 4 s that drops the
  newest blocks, started again when the VFO moves, its state for the
  demodulation state's `drm`, with the channel that the decoder reads
  (`passband_hz`, by `tables.OCCUPANCY_BANDS_HZ`) and the station's
  audio services and the one that plays (`services`, `service`, which
  `choose` sets for every client, dropped at a restart), the data
  applications (`applications`) and the Journaline services whose pages
  came (`journaline`), whose pages `page` gives for the radio's `drm`
  command, and the slideshows that show an image (`slideshow`), whose
  image `slide` gives likewise, in base64, kept until a restart, or `unavailable`
  without radiolack-drm,
  the audio in mono at 32 kHz (`Resampler`) handed out at the channel's
  pace once 1.6 s are held (`Pacer`), as a superframe's frames come
  three at a time every 1.2 s),
  `updates` (update check: apt run
  as the user, with Radiolack's APT source alone and none of the system's
  apt configuration, in a temporary folder; only for the Debian package's
  Radiolack), `store` (settings, bookmarks, observations, kept scans, LoRa's
  keys, `lora-keys.json`, whose content a failure never logs, and
  remote access files in
  `$XDG_CONFIG_HOME/radiolack`: whole-file writes, readable by the user
  only, unreadable files set aside), `devicenames` (the names the user
  gives the devices, by kind and receiver read, and the plugins'
  entities, by plugin and the entity's name key, `ENTITY_NAMES_MAX`,
  their checks and their limits), `bookmarks` (bookmarks, their categories, one level deep, and their checks; the file keeps the bookmarks as an older Radiolack reads them and the categories beside them),
  `scanners` (detection on the engine's FFTs, averaged over a third of a
  second, against the local noise; the list of the signals found and the
  ignored frequencies; the memory scan's watch of the ticked bookmarks'
  channels in the same FFTs, and its states; the windows that the ticked
  bookmarks take and the memory scan's visits; the range scan's windows
  across a range, the one window of a range within the span, its passes
  and progress, and its turns among a window's active signals, the one
  that waited longest first, and their states),
  `bandplan` (the band plans as the engine reads them, `PLANS`, each in
  `web/bandplan-ID.json`, the file the interface loads once the engine
  names it, Europe's, France's, the Americas' and Asia-Pacific's so far, the engine's `band_plan` setting
  choosing the one in use: the mode the
  History's Bookmark button gives a frequency, for the range scan, and
  the channel a signal shows on, for the lists, the standard-frequency
  stations, for the automatic calibration, and WFM's de-emphasis,
  `wfm_deemphasis_us`, and the frequency that a plugin's planned setting
  takes, the lowest known frequency whose `decoder` names it, else the
  centre of the lowest band or segment that names it, AIS's
  162.000 MHz, a range's `decoder` also read by the interface's
  suggestion, the known frequencies and the channels that no interface shows (`decoded`, LoRaWAN's) that
  name a plugin, with their entries' names, the channels of a plugin
  that takes several, FT8, FT4 and WSPR's dials (`decoder_frequencies`), and its amateur bands by short name (`amateur`), for
  the transmit path's band check, and a repeater output's shift to its
  input (`shift_hz`, `repeater_shift`), for the voice's Automatic shift;
  an unreadable plan gives
  no mode and Europe's 50 µs, which the output says; `tests/test_bandplan.py` checks in Node
  that its modes agree with the interface's), `observations` (the channels
  where signals were found, for the History: how signals join a channel,
  its counters, the limits and the checks of the saved file), `keptscans`
  (the range scans kept under their names, range-scan.md, pull request 4:
  each scan's channels within its range, on the lists' frequency, its
  passes and ending, the squelch's open time while it listened, the
  limits, names and checks of the saved file, a scan that ran read back as
  interrupted, one running on each radio at most),
  `preferences` (the interfaces' preferences and their checks),
  `position` (the antenna's position: its checks, rounded to five
  decimals, and its saved form; never in a problem report),
  `satellites` (the satellites, plugins.md, Satellites, the third
  plugin: `web/satellites.json`, the shipped file, whose sources
  band-plan.md, The satellites' file, names, and the user's, at most
  50, saved by the store as `satellites.json`, one that carries a
  shipped one's catalogue number replacing it until removed; their
  checks: names, frequencies, directions, modes, uses, `lrpt` a
  downlink in `OQPSK` and the one use of it, an uplink's tone
  and APRS's uplink's path), `elements` (the satellites' orbital
  elements: OMM in JSON and in XML, a document type refused, the XML
  read as a stream, an `omm` within another and a depth beyond
  `MAX_XML_DEPTH` refused, and
  two-line elements with their checksums and Alpha-5 numbers, read
  alike, 16 MiB at most; the latest set of each listed satellite kept
  with its source, `file` or `celestrak`, saved as `elements.json`, a
  set dated more than `AHEAD_S` after the clock left out and one kept
  that far ahead giving way to the next),
  `orbits` (SGP4 through `python3-sgp4`, which the package recommends,
  imported when first used, `SGP4_MISSING` naming it, propagated in
  minutes from the epoch kept to the microsecond; TEME to Earth-fixed by
  IAU 1982's sidereal time, UTC standing for UT1, polar motion left out;
  a satellite seen from the antenna on WGS 84 at height zero, the point
  under it, the Doppler of a downlink and an uplink's correction, and
  the passes above a minimum elevation over 24 hours by default, a pass
  under way searched back an hour; `tests/test_orbits.py` checks SGP4
  against its published test vectors, the frame against Vallado's
  example and the looks and passes against Skyfield's, computed apart
  and written in the test), `celestrak` (the elements from CelesTrak's
  GP service, plugins.md, Network options: the listed numbers alone,
  one request each in OMM's JSON, at most once a day (`due`), with
  `tiles.USER_AGENT`, stopping at the first answer other than 200 as
  CelesTrak asks, the log naming no satellite; the engine calls it while
  the option is on and the satellites' plugin runs or waits on a radio,
  checked each hour, the latest fetch's start saved with the settings
  (`celestrak_s`) and why it stopped short sent with the satellites;
  `tests/test_celestrak.py` against a stand-in of the service on
  127.0.0.1), `sky` (what the radios share of the satellites, plugins.md,
  Where the satellites' plugin stands: `Sky`, the satellites listed,
  their elements and the antenna's position, replaced whole at each
  change and sent to the radios' processes, the one that a radio gives its
  plugins naming the satellite whose pass holds its receiver (`held`);
  `Tracker`, a radio's SGP4
  propagators; Follow's checks, refusals and Doppler, `Followed`, a
  downlink followed with the user's offset, scaled to each other
  downlink), `schedule` (the engine's scheduler, plugins.md,
  Scheduling and Meteor-M's pull request 7a: the satellites received
  automatically, `Auto`, 20 at most, each on a receiver by its
  settings' key with a minimum elevation, a downlink, an imaging
  satellite's among its LRPT ones, and Record the
  audio, and its passes skipped or added by their rise, within
  `MATCH_S`, saved with the settings as `schedule`; `plan`, in a
  worker thread, each one's passes above the horizon over 24 hours;
  `settled`, each scheduled, skipped, below the minimum or, the second
  to rise on one receiver, skipped for the overlap, or taken once the
  first has set when a client scheduled it (`takes_s`), after what
  became of those that rose (`Outcome`); `Scheduler`, run by the engine
  from start to close, planned again at each change, every
  `PLAN_EVERY_S` and once the clock goes back, ticked every `TICK_S`, what a
  tick logs out of the problem reports (`report.unreported`), as what a
  radio logs of a pass taken or given back: a pass that rose given to the
  radio that reads its receiver, once, `Radio.take_pass`, through a radio's
  process too, taken back at its set, skipped, unticked or moved
  (`end_pass`), a receiver not there or a radio's refusal skipping it, one
  in its process refusing a moment later (`refused`), a SoapySDR device
  given without its serial number, which it tells once open, found by its
  driver when alone (`Radio.may_read`), an RTL-SDR ticked by its serial
  number, alone plugged in, found at the rise on the radio that opens the
  first by its index (`_seek`), the satellites ticked following
  the receiver that a radio learns (`receiver_learnt`), the
  clients told as the minute's notice, `NOTICE_S`, begins and ends; the
  schedule message and the `schedule` command, any client's; the radio's
  side: once the receiver is known to tune to the pass (the sources'
  `check`), a scan, the recordings, kept, Follow by hand, a calibration and
  the driver's check stopped, a plugin that held the receiver suspended
  until the set (`PluginHost.suspend`, `resume`), an imaging pass Meteor-M's
  reservation on the pass's Downlink and its Doppler, any other Follow by
  itself with the
  satellites' plugin and, when asked, the VFO's audio recorded, every
  refusal to move the receiver naming the pass, but Follow of the pass's
  own satellite, taken up again once it ended, the set bringing back the
  receiver, the VFO, its mode and filter, and Meteor-M's Downlink, the
  settings saved meanwhile holding the user's; Meteor-M's journal told of a pass
  of its satellites taken and, at its rise, of one skipped and why, on its
  receiver's radio or else every radio where it runs (`Scheduler._skip`,
  `Radio.pass_skipped`, through a radio's process too, and
  `PluginHost.note`), and the log and that journal, at the set, of one
  that brought nothing, its receiver giving no sample; `tests/test_schedule.py` on its own clock with
  stand-in radios, `tests/test_scheduled_pass.py` on the fake rtl_tcp),
  `tiles` (the
  maps' backgrounds, plugins.md, Where the online backgrounds
  stand, each plugin's map's own, map-settings.md, Where each setting
  is kept, a file saved before read as every map's: Natural Earth
  offline, OpenStreetMap, EOX's Sentinel-2 cloudless of 2016, by
  HTTPS, its tiles to zoom 14 alone, map-settings.md, The satellite
  background, a custom tile server,
  whose address, which may hold a key, never reaches a remote device, the
  log or a problem report, or an MBTiles file of raster tiles, by a path
  that stays on this computer too, read through SQLite, read only, when
  chosen and at start, its row counted from the south, vector files
  refused, the server and the file kept once for every map, chosen
  from this computer alone; the tiles of every background that a map
  shows served, fetched under OpenStreetMap's tile usage policy for every server, only
  those that a map asks for, never for another site's page
  (`Sec-Fetch-Site`), honouring their caching headers, and kept in
  `$XDG_CACHE_HOME/radiolack/tiles`, 200 MiB at most, served stale when
  the server cannot be reached; PNG, JPEG and WebP alone), `spectrum`
  (display FFT with NumPy, in double precision, noise estimate around the
  VFO, or beyond a WFM channel), `dsp` (FIR design and overlap-save FFT
  filters that shift and resample, several of them on the same samples
  sharing one transform (`FilterBank`), which filters that run go on into,
  in phase, as they do when their shift or taps change, their segments
  gathered from the
  samples straight into double precision, which NumPy 2 transforms faster
  than single, a few samples among zeros filtered alone, the ratio from
  one rate to another, near (`rate_ratio`, the VFO's) or exact
  (`exact_ratio`, the plugins' channels'), the Hann window),
  `fine` (the fine spectrum of the VFO's channel for the deep zoom: FFTs
  of 8192 bins of the front filter's output, about ten frames a second,
  started again at each change of setting, and the binary fine frame),
  `demod` (one VFO: channel level, squelch,
  audio at 12 kHz, or 32 kHz in WFM and DRM; DRM, its channel at 48 kHz, the
  filter on the band that its decoder reads (`channel_taps`' `band_hz`),
  handed to `drm.mode`, with or without audio, the squelch aside,
  `Meter.drm` its state, `close` ending its thread; SAM, synchronous AM: the carrier's
  search and lock, sought with or without audio, and the detector that
  follows it, AM's envelope without a lock, the switch faded; the
  automatic notch in AM, SAM, USB and LSB: the lines found in the
  detector's output, before the gate, and the audio filter's taps without
  them, computed again in the block's worker thread only when a notch
  comes, goes or moves, the audio faded from the old taps to the new; the
  noise blanker in every mode: the impulses of the receiver's samples
  zeroed before the front filter, a signal longer than an impulse and a
  block where it would zero too much left whole, the impulses of the
  latest second counted, and the samples as received for the taps, the
  measure's channel and the fine spectrum's front filter output, while it
  blanks: the blanked front's output plus that of the samples zeroed,
  filtered alone), `rtldevices` (the RTL-SDR receivers plugged in, read
  from sysfs, its root a parameter for the tests' fake trees, without
  opening any: the USB IDs of librtlsdr's table, GPL-2.0-or-later, whose
  docstring names the version and keeps the notice that
  `packaging/copyright` repeats; the strings and the drivers bound; the
  serial numbers that rtl_tcp's `-d` would read as an index, and those
  that several share, which cannot be chosen), `rtltcp` (rtl_tcp client: `RtlTcpSource` for an
  rtl_tcp the user runs, whose address the interface can change,
  `RtlSdrSource` runs rtl_tcp itself while it connects; a lost server is a
  waiting state; the samples dropped for an engine behind logged at most
  once a minute, by `Losses`, which `soapy`, the plugins' queues and
  `transmit`'s refusals share, a span under a second left out; the
  seconds missing before the samples of each read, `lost_s`, as every
  source tells them (`engine.Source`), by the count of those dropped or by
  the clock; `check`, as `soapy`'s, whether settings would be taken,
  changing nothing; direct sampling below the tuner's range for shortwave;
  the antenna power, off at each connection unless turned on, never saved,
  turned off before the source closes; the converter in front of the
  receiver, converting only the frequency it sends and swapping I and Q
  behind an inverted one; the correction's whole ppm by command 0x05 and
  the rest by the frequency it asks for; an R820T or R828D on its tuner
  placed on its grid, none of the correction by 0x05, its samples labelled
  with the centre in use, where the driver's computation that the
  receiver's `driver_pll` names puts the tuner, and the VFO's shift scaled
  by the correction (coverage-and-precision.md, pull request 14a); the
  request in use and the centre that reaches a request off the grid, for
  the driver's check (14b); hands the raw samples to an I/Q recording's
  tap),
  `r82xx` (rtl-sdr's two computations of an R820T's or R828D's PLL, ported
  from the driver, GPL-2.0-or-later, whose docstring names the versions
  and commits and keeps the notice that `packaging/copyright` repeats; the
  tuner's IF for the sample rate, and the grid where the error is the same
  at every centre frequency),
  `calibration` (the automatic calibration, later-milestones.md, section
  3: the band plan's standard-frequency stations within reach, twelve at
  most, lowest first, where the receiver tunes for each, the window where
  the carrier is sought, the correction a carrier implies and the
  proposal, apart from the engine),
  `correction` (the frequency correction in hundredths of ppm: its checks,
  the whole part a receiver takes itself and the frequency to ask for the
  rest), `carrier` (the measure of a carrier in the VFO's channel, before
  the demodulator: Hann window, FFT of one second, the strongest line
  within the filter placed by a parabola, its margin over the median, two
  seconds that must agree within 1 Hz; apart from the engine and the
  interface, for later runs across several stations), `pllcheck` (the
  check of the driver's computation: the centres off the grid where the
  two computations differ, and the computation that the carrier's moves
  between them follow, whatever the crystal and the label; apart from the
  engine), `converter` (a converter in front of a receiver: its kinds and
  oscillator, the frequency the receiver tunes for one on the air and the
  other way round, the reach on the air),
  `soapy` (receivers through SoapySDR, later-milestones.md, section 1,
  pull request 2: the `SoapySDR` module imported only when such a source
  opens its device or `--soapy` is given, a waiting state naming
  `python3-soapysdr` without it; device arguments that must name a
  driver; the device's range, rates up to 8 MS/s, analogue bandwidth,
  widened while a reserving plugin asks for more (`widen_bandwidth`), one
  gain stage, correction (the whole ppm to a device that takes one, the
  rest by the label alone, the frequency asked staying the one tuned) and
  native format with the drivers' full scales;
  pull request 4: several gain stages, the overall gain through the
  module's spread, or the source's own around a held stage (the HackRF's
  AMP, at its lowest at each opening without saved gains, never moved by
  the overall gain), each read back, an SDRplay's overall gain the mirror
  of SoapySDR's sum of its reductions (`REDUCTION_DRIVERS`), spread by the
  source too, each stage within its range; the antenna sockets; the device's
  settings as it describes them, boxes, choices and numbers, bounded, free
  texts, transmit-named ones and those that set what a gain stage sets
  (`LEFT_OUT_SETTINGS`, SDRplay's `rfgain_sel`) left out, written between reads and read
  back, a refusal shown; antenna power by key or name, `bias_tee`, off as
  soon as the device opens and before it is released, on only when asked,
  never saved;
  a reading thread per session that alone calls the device, into a
  `NativeBuffer` that drops the oldest, and closes the stream and the
  device whatever ends it, the source's close waiting `STOP_S` at most
  for it, even stuck in a module's C code, so that the engine still
  closes the other radios and saves; settings under driver and serial number, the
  engine restoring them once the device is found; overflows, drops and,
  beside a loss, late blocks logged at most once a minute, and what they
  leave out told with each read (`lost_s`, `NativeBuffer.lost`); pull request 5: the samples
  kept, in the device's format, handed to an I/Q recording's tap through
  the event loop, a second at most waiting for it, those beyond left out
  and counted, I and Q swapped behind an inverted converter, and
  `raw_format`, SigMF's datatype and the full scale where it is not the
  format's; receive stream only), `soapysearch` (the search for SoapySDR devices,
  pull request 3: the listed local USB drivers, `LISTED_DRIVERS`, `sdrplay`
  last, one at a time with `driver=NAME` alone, never without a
  driver nor `rtlsdr`, in a thread of its own, one search at a time; each
  device's driver, serial number and label alone, in memory only; the
  search's state, a failed driver's and the missing module's),
  `sources` (opens each kind of source from its saved
  record, for the device list and at start, and lists the RTL-SDR
  receivers plugged in from its sysfs folder), `synthetic` (simulated 2 m
  band), `window` (GTK 3 and WebKitGTK through PyGObject; the main thread
  runs GTK; an ephemeral WebKit context writes nothing to disk; every
  permission a page asks for, the microphone's included, refused while
  `transmit.ENABLED` is False (`_permission`); downloads
  go to the user's Downloads folder without asking, under a name not taken
  there, and a `radiolack-download` event tells the page where; when
  WebKit's web process ends, after a crash in WebKitGTK for instance, the
  page loads again, unless it ended less than a minute before: a message
  with a Reload button then takes its place; WebKit paints on the CPU,
  `WEBKIT_SKIA_ENABLE_CPU_RENDERING=1` unless the user set it, as Skia's
  GPU painting crashed WebKitGTK 2.50's web process; Radiolack's pages on
  GitHub, under `PROJECT_URL` (`__init__`), alone open in the user's web
  browser), `plugins` (the plugins, docs/design/plugins.md; `PLUGINS`
  names the modules whose `PLUGIN` the engine offers, ADS-B's, APRS's,
  the satellites', SSTV's, the ISM sensors', AIS's, the pagers',
  Meteor-M's, FT8, FT4 and WSPR's, LoRa's, NAVTEX's, the weather
  fax's and ACARS's; `core`
  declares a plugin, its settings, a text among them checked by the
  plugin (`Setting.check`, `TEXT_LIMIT`), what a number's or a text's
  field shows while empty (`Setting.hint`, `HINT_LIMIT`), input and rates, the VFO's channel
  (`vfo`, `Plugin.vfo_channel`), its filter shifted as the VFO moves,
  several channels at once (`channels`, `Plugin.channels`, FT8 and
  WSPR's pull request 3), named from its settings and the band plan's
  known frequencies and unshown channels that name it, read at each block,
  those within the span filtered a filter each, one transform shared
  (`_Channels`), a channel's going on while others come and go, and handed
  in turn to one decoder by
  `Block.channel`, labelled, of one rate, or each of its own
  (`Plugin.several_rates`), `MAX_CHANNELS` named and
  `MAX_DECODED` decoded at most, the first that the plugin names, each
  counting by its cost (`ChannelInput.cost`, `first_decoded`), never
  recorded, a channel's rate exactly the one asked whatever the
  receiver's (`channel_ratio`), its filter's edges as steep as the plugin
  asks (`ChannelInput.transition_hz`), a setting's group,
  the heading that it shows under (`Setting.group`), the sections of its
  table by its entities' `family` (`Plugin.groups`, `GROUP_FIELD`),
  whether the user may name its entities, each by its `name_key`
  (`Plugin.names`, `NAME_KEY_FIELD`), the lines shown under its
  settings' headings (`Plugin.notes`), whether it works at the
  satellites' passes, Meteor-M and the satellites', all that is logged of
  it then out of the problem reports (`Plugin.unreported`), whether its map shows only while
  an entity has a position (`Plugin.map_once_placed`), what its
  journal's view is called (`Plugin.journal_name`), views that begin
  with the journal shown one at a time, the pagers' without a map, ACARS's
  under its own, an entity's lines
  and areas for the map (`GEOMETRY_FIELD`), bounded for every plugin by
  `check_geometry`, 10 shapes of 64 points at most, a plugin that gives
  any other stopped (plugins.md, An entity's geometry), the inputs that a setting chooses
  among, the VFO's modes that its audio input decodes,
  the settings that the band plan gives (`planned`), what its entities
  are called (`entity_names`), how long the map's tracks of them last
  (`track_s`), the format of its saved journal (`journal`), `JSON_LINES`,
  `NMEA` and `WSJTX` saved without the common head (`HEADLESS_JOURNALS`),
  a journal in parts, a file each, each line naming its own
  (`journal_parts`), the settings
  that a press on its suggestion sets by the band plan's type of the
  entry (`suggested`), its local outputs (`LocalOutput`: a format's
  name, label, default port, writer of a block's frames and maker of
  each client's connection, `connect`, given the radio's id, or a UDP
  output's (`kind`, `UDP`) maker of its `session`, a `DatagramSession`
  that writes its datagrams and reads those sent back), its transmit
  functions (`TransmitFunction`), with their settings' defaults as
  text, which the hello lists and the
  interface shows greyed, and what they share, LoRa's (`TransmitPart`), and where it tunes a
  receiver it reserves, a receiver plugin's or a channel plugin's, the
  ISM sensors' (its channel then taken from it), its centre frequency, rates and narrowest
  analogue bandwidth, and, for one whose reservation follows the clock
  (`Plugin.hops`, `Hop`), FT8 and WSPR's band hopping, it now and next
  with its slots' start, labelled (`Reservation.label`), or, for one whose
  reservation follows the band plan's frequencies, LoRa's
  (`Plugin.reserve_planned`), the channels that it is to hold and the
  options that they leave to its choices, or the boxes that they leave
  without a use, ACARS's (`Plugin.offered`), loads them and runs
  one in a thread of its own, behind a queue of a second that drops the
  oldest, its losses logged at most once a minute, each block saying how
  much of its input its decoder missed before it, whatever lost it
  (`Block.lost_s`, `_Missed`, plugins.md, Lost samples), an exception stopping
  it alone, a private plugin's logged and shown by its type and code
  lines alone, its start refused while a stopped run's thread still
  decodes a block (`host._check_ended`), or on an I/Q recording, read in
  its thread as fast as its decoder takes it, the entities ageing on the
  recording's clock, a plugin whose settings choose the VFO's channel
  or audio taking its channel for that run alone, its settings kept as
  they were, one that takes the audio alone or none
  refused, as one whose channel or frequency the recording holds
  nowhere, and stopping once read whole, its decoder's `finish` given,
  its results kept (`RECORDING_ENDED`), its channel handed while asked
  to a writer at its rate, with the Doppler it followed
  (`PluginRun.record_channel`), its decoder made again for new
  settings but the one that saves its images, and for a new rate, a
  decoder dropped while it runs giving what it holds through its
  `finish` (`Decoder`), and the next one taking from it through its
  `carry`, one whose work outlasts its input called once a second
  through its `idle` while no block reaches it, a stopped plugin's
  decoders told through their `cancel`, a
  block read from a recording marked (`Block.recorded`), its channel's
  recording asked for by the decoder itself (`Output.record`,
  `PluginRun.record_asked`), the counts of ADS-B, APRS, ISM, AIS and the
  pagers, whose receivers go on too, its image being received cleared, what new settings no longer show
  taken out of its results, from every interface (`Plugin.still_shown`,
  `Results.withdraw`), one that may
  reserve its receiver waiting while it does not
  hold it and its frequency lies outside the span, a channel's filter in its thread, the
  blocks of an input no longer chosen left out, a plugin without input
  (`none`) called once a second with an empty block that carries the
  engine's sky, `Waiting` raised by its decoder its waiting state, a
  channel moved by the Doppler that its radio's Follow gives its
  frequency, and keeps its results,
  entities by key that leave after its time without news, while it runs,
  5,000 at most (`ENTITIES_MAX`), or when the
  plugin says so (`Output.gone`), their fields that it clears
  (`Output.cleared`), and its latest
  messages, handing each block's journal lines (`Output.journal`),
  never kept nor sent to clients, to its journal's writer in one batch
  while it holds one, which it lets go when it can take no more, and
  each block's frames (`Output.frames`) to its local outputs, written in
  their format only while a client listens, and, for a plugin that gives
  images (`Plugin.images`, plugins.md, SSTV's images), what it shows
  (`Live`), the image being received copied row by row, RGB or grey, one
  whose length nothing tells beforehand growing, `LIVE_BYTES` of it sent
  at once at most, and its images
  that ended (`Picture`), the latest few, 256 MiB at most
  (`MAX_IMAGE_BYTES`), each seen one way or several, its `views`, each
  a PNG file of its own, encoded in its thread, and the lines drawn over
  it (`Picture.overlay`), their mask's PNG file asked for as the view
  `overlay` (`OVERLAY_VIEW`), and the first view saved with them drawn
  in, in `Picture.overlay_rgb`, and where an image placed on the Earth
  lies (`Picture.mesh`, `Mesh`, `MESH_POINTS_MAX`), sent with its first
  view, or alone (`MESH_VIEW`), and a thumbnail of one larger than
  `THUMBNAIL_SIDE` (`THUMBNAIL_VIEW`), their files given part by part to
  the server (`Results.image_part`), their fields changed later by `Output.amended`; `outputs`, the local
  outputs (plugins.md, Local outputs): a TCP listener per output turned
  on, on 127.0.0.1 alone and the port chosen, on the radio's event loop,
  each client let 256 KiB wait at most, one behind closed and logged at
  most once a minute, 16 clients at once (`MAX_CLIENTS`), the next
  closed as it connects and logged likewise, a refused port the output's `why`, each client's
  bytes taken by a connection of its own, which the output's `connect`
  makes, which may refuse a read to have the client closed, logged at
  most once a minute, the 64 KiB bound on unread bytes its own, closed once
  as the client goes, discarding by default, and a UDP output's sender
  (`DatagramSender`), from a port of its own on 127.0.0.1 to the port
  chosen on 127.0.0.1 alone, its session's datagrams and pulses, a
  datagram while nothing listens lost without a word, one sent back that
  the session refuses left unread and logged at most once a minute,
  never its content; `host` holds a radio's
  plugins: their state, with where each decodes, the input it takes and a channel's width and rate, the `plugin` command, the settings saved with
  the radio, those that the band plan gives following it, the receiver that their plugin holds with them, and saved only once given, the radio reading while one runs or waits, but one that a satellite's pass started, once its work is done (`started_by_pass`, `_rest`), the plugin that
  holds the receiver, one at most, released when it stops, reserved
  again on the receiver's own settings once its source learns which it
  reads, moved in place at each tick when the reservation of a plugin
  that hops changes, a refusal keeping it there, the place skipped and
  why in the state's `hop`, which says too why its settings give none
  (`_hop`, `_hop_state`), the journals saved, one per plugin, opened by the radio, stopped
  with their plugin, by the simulated band and by the disk, the output
  naming the plugin and never the file, the local outputs, on or off and
  their ports, saved with the radio under `outputs`, changed from this
  computer's interfaces alone, each listening while its plugin runs or
  waits, the requests to transmit refused since each plugin started
  (`refused`, from `transmit`), and the
  results sent at most once a second to the
  clients that follow them, through a radio's process too, merged for
  a client behind rather than dropped (`engine.Subscription`), and what a
  plugin that gives images shows four times a second at most, each
  client the rows it lacks (`plugin_live`), one of its images to the
  client that asks (`plugin_image`), and its images saved by any client
  or each as it ends while the setting that `save_images` names is on,
  by the radio's `save_image`, why the latest was not saved in its state
  (`image_problem`), naming no file, and, for a plugin that declares how
  (`Plugin.adjust`), the weather fax, its images shifted and straightened
  by any client for every one (`Results.adjust`), two numbers kept by the
  image's key and carried by its fields, its rows and files as received,
  the file saved corrected in the thread that writes it, one at a time
  on each radio; `mode_s`,
  ADS-B's decoding core from the
  plugins' spike: Mode S frames found by their preamble in the samples'
  magnitude, against the median of the latest magnitudes, placed to a
  tenth of a sample, their bits read in two passes, the second with the
  neighbours' pulses and the frame's amplitude, fitted to a short
  frame's 56 bits alone, samples that are not numbers read as silence, the extended and
  acquisition squitters accepted on their parity, from byte tables, and,
  on request, one bit of an extended squitter corrected within the limits
  that its docstring gives, each frame with its pulses' amplitude;
  `adsb`, the ADS-B plugin (plugins.md, Where ADS-B stands): DF 17, DF 18
  with CF 0 or 1 and DF 11 read into one entity per aircraft, kept a
  minute, without messages: the call sign, the emitter category's name
  and the map's shape for it, the altitude in 25 ft steps or
  Gillham's code, the airborne position by CPR from an even and an odd
  frame within 10 s, then near the latest within a minute, a jump beyond
  1,000 kt starting a pair again, cleared once a minute old, as is each
  field a minute after the latest message that told it (`EXPIRING`), a
  velocity of the other kind clearing the track or heading at once,
  type code 0's altitude, the longitude zones from a table of
  their edges, the surface position (plugins.md, Where ADS-B's surface
  positions stand), `on_ground`, the altitude and vertical rate cleared
  at the first, the movement's table and the track, by surface CPR near
  the aircraft's latest position, or a pair near the antenna's position
  or else the latest that it placed of any aircraft, the velocity and
  vertical rate, in aviation's units; its
  settings, the correction and the rate when reserved at 1090 MHz, where
  it asks for 2 MHz of analogue bandwidth at least; its saved journal,
  every frame accepted as AVR writes it, placed in time from its block's
  and its start among the samples; its local outputs, Beast on port
  30005, each frame with a 12 MHz count of the samples since its start,
  which serves no MLAT, and its pulses' amplitude as the signal level,
  AVR on port 30002, and SBS on port 30003, a line per message read,
  MSG,1, 2, 3, 4 and 8, as readsb writes them, in UTC, on the ground
  from the capability (`sbs_ground`), each frame handed to
  the outputs as a `Heard`; `ax25`, from APRS's
  spike (plugins.md, APRS, the second plugin), HDLC's frames from tones
  decided one bit period after another, NRZI, flags, stuffed bits and
  aborts, the FCS from a byte table, and AX.25's UI frames of APRS's
  layout alone, each a `Packet` with its addresses, its information, its
  TNC2 line and its frame's bytes as received, and KISS's framing: a
  frame written on port 0 (`kiss_frame`), and the frames that a program
  sends read back (`KissDecoder`), a frame beyond 1 KiB escaped dropped
  and said, the rest of a read unread past the frames asked (`most`),
  and the transmit path's writers (outputs-and-transmit.md,
  The path, step 4), which reach no device: an address read
  (`address`), a UI frame laid out (`ui_frame`), HDLC's bits with flags
  and FCS (`hdlc_bits`), NRZI (`nrzi`) and the frame that a digipeater
  sends again, its call sign marked or `WIDE1-1` traced (`digipeated`);
  `afsk`, 1200 bauds' AFSK from audio at 12 kHz, each
  tone's amplitude over 1.2 bits divided by its own highest over eight,
  whatever the twist, and a phase-locked bit clock, its loop in Python,
  and `FmAudio`, a channel's FM as that audio, band-passed, without
  de-emphasis or squelch, and the transmit path's modulator (step 5),
  pure, its output read back by the tests alone: AFSK's audio of frames
  with TXDELAY's and TXTAIL's flags, the phase continuous (`modulate`),
  and how long they take on the air (`airtime`), and FM's I/Q of 3 kHz' deviation at an offset (`fm`, through `modulate.fm`); `aprs`, the APRS
  plugin (plugins.md, Where
  APRS's plugin stands): its channel at the band plan's frequency or the
  VFO's audio in NFM, its Listen setting, and each packet's information
  field read into one entity per station, object or item, kept an hour,
  a kill removing an object at once, positions uncompressed, compressed
  and Mic-E with ambiguity and DAO, weather, telemetry with the names a
  station sends, status and messages, in metric units, each with the
  map's shape of its symbol's family, an object or item `outlined`, and
  one message per packet, its TNC2 line and what it says, a message
  from one station to another its sender (`reply`), its speeds
  and altitude by their keys between braces with their values beside,
  which the interface converts, a packet that does not parse kept as
  text; its entities are stations, its tracks an
  hour long, its saved journal raw TNC2 lines, the packets' bytes as they
  came, and its local output, a KISS TNC over TCP on port 8001, every
  frame heard as received, each client's frames, data and the TNC's
  parameters, handed to `transmit.request`, which refuses them, a client
  that keeps to KISS kept connected, one that sends a frame beyond 1 KiB,
  64 KiB without an FEND or more than 100 frames within a second
  (`KISS_FRAMES_PER_S`) closed (`KissClient`), and the transmit
  path's information fields, an uncompressed position, a message and
  an acknowledgement, checked as APRS allows (`position_field`,
  `message_field`, `ack_field`); `tests/test_transmit_path.py` reads
  the writers and the modulator back through the decoders, the plugin's
  channel included, never through `transmit`); `aprsfunctions`, APRS's
  transmit functions behind the gate (outputs-and-transmit.md, The path,
  step 1): the frames that the beacon, the acknowledgements, the
  messages, sent again until acknowledged, and the digipeating, each
  frame once within 30 s, would send, with their function's id, for a
  station's call sign, which none has, and their settings' defaults,
  `aprs`'s `SETTINGS`, never changed nor saved, and the satellites'
  APRS uplink: a satellite's APRS uplink and path (`uplink`) and the
  frames re-addressed to it at its frequency corrected for the Doppler,
  digipeated ones left out (`through`); `sstv`, SSTV's decoding blocks
  (plugins.md, SSTV's spike and SSTV's other modes), apart from the
  plugin: the VFO's audio at 12 kHz into
  images of the Martin, Scottie, Robot, PD, Wraase SC-2, Pasokon,
  MMSSTV's MP, MR and ML and Robot's black-and-white modes, each from
  its published timing, the gaps deduced and marked (`MODES`,
  `Mode.deduced`), through the audio's instantaneous frequency
  (`FrequencyTrack`), the VIS code, of 8 bits or MMSSTV's 16
  (`VisReader`), the sync pulses placed by their trailing edge, whose
  chains name a mode without its VIS (`SyncFinder`), the line's period
  and the tuning's error fitted to them (`Reception`), MMSSTV's FSK ID
  (`FskReader`), and `SstvDecoder`, a mode imposed or not, an image cut
  short kept incomplete, its `finish` too, the call sign sent after it
  attached (`Image.fsk_id`), the silent audio within its lines
  (`Image.muted_s`), the audio lost before a block heard as silence, its
  seconds within the lines told (`Image.lost_s`) and the pulses after it
  sought wider, and the writer, behind the transmit gate
  (plugins.md, Sending an image, greyed): `encode`, an image into
  SSTV's audio at any rate, its header, VIS, lines and FSK ID, B0
  first as MMSSTV sends it, continuous in phase; `sstvsend`, SSTV's transmit function, Send an
  image: the image fitted to the mode, the call sign over it in a font
  of its own and in its FSK ID, its settings' defaults, off and Robot
  36, never changed nor saved, and `send`, which refuses while off,
  without a call sign, in a mode that does not transmit or where the
  mode's channel, at the VFO's frequency plus the voice's shift
  (`voice.planned`), lies outside the licence's bands, then hands the
  audio to `transmit.request`, which refuses it, and only past it, at
  `LEVEL`, to the radio's `voice.Voice` (`Voice.image`), nothing calling
  it; `tests/test_sstv_send.py` reads the writer back with `SstvDecoder`,
  and an image through `Voice.image` back through `demod`'s NFM and USB
  and `SstvDecoder`;
  `sstvplugin`, the SSTV plugin (plugins.md, Where
  SSTV stands): the VFO's audio in NFM, AM, SAM, USB or LSB through
  `SstvDecoder`, its Mode and Save every image settings, what it shows,
  the audio's spectrum from 1000 to 2500 Hz for the tuning indicator
  and the image being received with its mode, lines, time left and
  silent audio, its key and start fixed at its first sight, the
  images that ended, the latest 50, with the VFO's frequency and mode,
  a late FSK ID amending its image, a message per image and per
  FSK ID, and Send an image declared, shown greyed; `pulses`, the ISM
  sensors' chain from their plugin's spike (plugins.md, ISM sensors, The
  chain), apart from the plugin: the channel's spectrogram in tiles of a
  quarter of a millisecond, each bin against its own noise, its active
  cells joined into tracks over time, each closed into a signal
  (`SignalFinder`), each signal read as OOK over the 36 kHz around its
  strongest bin, by each bin's power over its noise summed over the
  signal's tiles (`Keyed`) and its solid pieces, gathered across signals, read as FSK
  (`Piece`), by clusters of those that start together, then each alone
  where its cluster gives nothing, and its bursts, the stretches of its
  span without a gap of 5 ms (`Burst`), read as FSK sent in NRZ, whose
  two tones make two signals, by clusters of those that start together,
  or alone where its carrier stayed, cut at a lower rate by a decimating
  filter in pieces that
  stay in the processor's cache (`cut`, `decimate`), the runs of an
  envelope or an FM discriminator, the slicers (`Pwm`, `Ppm`,
  `Manchester`, `Nrz`, which keeps the last run that the envelope's edge
  lengthens), the checks, sums, XOR, CRCs from byte tables
  and Wireless M-Bus's 3-of-6 coding, the repeat rule of a protocol
  without a check (`repeated`), and `Chain`, every protocol tried on its
  modulation's candidates, but those that need a faster channel
  (`Protocol.least_rate_hz`), a frame read again within `SAME_FRAME_S`
  returned once, an OOK frame read from one tone of an FSK frame read
  with it left out (`TONE_KEYED_S`); the spike's protocols by family,
  `ism_remotes` (PT2262's and EV1527's fixed codes, one protocol, with
  the tri-state code where a frame is one, since pull request 5, and
  KeeLoq's rolling codes, the HCS301's code word after its preamble,
  its hopping code never read, kept nor shown, the reading's bytes the
  fixed part alone), `ism_weather` (Oregon Scientific v3's
  THGR810) and `ism_meters` (Wireless M-Bus T1, and since pull request
  7a C1 and S1, format A, from TI's AN067 and SWRA522E, the link layer
  and, from OMS's volume 2, the transport layer's header after an
  extended link layer's, its access number, status, security mode and
  whether the content is encrypted, never decrypted, the reading's bytes
  its headers alone (`kept`), the meter behind a
  radio adapter and the device types, `transport`), from public documents,
  and `ism_rtl433_nexus` and `ism_rtl433_tpms_renault`, ported from
  rtl_433's files, GPL-2.0-or-later, at the commit that their docstrings
  name, with the notices that `packaging/copyright` repeats, rtl_433
  never run, and likewise pull request 3b's weather sensors,
  `ism_rtl433_rubicson`, `ism_rtl433_infactory`,
  `ism_rtl433_lacrosse_tx141x` (TX141TH-Bv2 alone),
  `ism_rtl433_fineoffset` (WH2 and the frames that share it),
  `ism_rtl433_ambient_weather` (F007TH) and `ism_rtl433_acurite` (the
  592TXR tower alone), with `ism_rtl433_bits`, bit_util.c's CRC-4, LFSR
  digests of 8 and 16 bits and parity, and pull request 3c's,
  `ism_rtl433_fineoffset_wh1080` (WH1080's weather message, by on-off
  keying and by FSK), `ism_rtl433_lacrosse_tx35` (TX29-IT and TX35DTH-IT)
  and `ism_rtl433_bresser` (5-in-1 and 6-in-1, the 6-in-1's rain without
  a temperature), the FSK ones trying both tones for a 1, and pull
  request 6's tyres, `ism_rtl433_tpms_citroen`, `ism_rtl433_tpms_ford`,
  `ism_rtl433_tpms_toyota`, `ism_rtl433_tpms_pmv107j`,
  `ism_rtl433_tpms_hyundai_vdo`, `ism_rtl433_tpms_kia`,
  `ism_rtl433_tpms_schrader` (EG53MA4 and SMD3MA4, by on-off keying),
  `ism_rtl433_tpms_nissan`, `ism_rtl433_tpms_bmw` (and Audi's pressure
  alert), `ism_rtl433_tpms_jeep` (Citroen's frames, a box of its own) and
  `ism_rtl433_tpms_honda`, with
  `ism_rtl433_bitbuffer`, bitbuffer.c's Manchester and differential
  Manchester decodings on `pulses.Nrz`'s chips, and `ism_tyres`, the
  tyres' family and their rows read in either tone after a preamble, and
  pull request 7b's `ism_rtl433_m_bus`, from m_bus.c: C1's format B
  (`unblock_b`), the extended link layers with a session number and the
  authentication and fragmentation layer (`link_layers`), the CI-field
  78h and Qundis's walk-by frames (`walk_by`), and the data records of a
  meter in the clear (`records`, `values`), every value that the file
  reads, under keys of their function, storage number and unit, a few of
  the file's errors corrected where its docstring says; `ism_described`,
  the protocols that the user describes (plugins.md, Where the described
  decoder stands, pull request 9a): their JSON text checked and written
  alike (`checked`), 20 at most, and the chain's protocols of those
  ticked (`protocols`), in the Described family, their fields read by
  bit, scale, offset, unit and role, a latitude and a longitude together
  the sensor's position; `ism`, the ISM sensors' plugin (plugins.md, Where
  ISM stands): a channel of the span, or the receiver reserved, centred
  `RESERVED_OFFSET_HZ`, 200 kHz, above it, its DC line off the sensors'
  frequency, at the first of `RESERVED_RATES_HZ` that it takes where the
  channel's far edge lies within `RESERVED_SHARE` of half the span,
  1.024 MS/s for 250 kHz, 2 MS/s for 1 MHz (`_reservation`, pull request 10), its Frequency planned by the band
  plan's `decoder: "ism"` entries and its Width, 250 kHz or 1 MHz, or
  Automatic, its default, 1 MHz while a ticked protocol needs it, the
  meters', 250 kHz otherwise, an unknown value counting as it
  (`width_of`), the
  weather, tyres', meters' and remotes' protocols through `pulses.Chain`, an entity per
  sensor keyed
  by its model, identifier and channel, a number or a letter, with its
  values under keys of their units, a temperature in Fahrenheit given in
  Celsius, a wind in m/s in km/h and a pressure in psi in kPa, its
  frequency, level and frames,
  its protocols a box each under their family's heading, ticked by
  default but the tyres' and meters' (`UNTICKED`), beside the privacy
  line under their heading (`PRIVATE`, the core's `Plugin.notes`)
  (`protocol_key`, `PROTOCOL_SETTINGS`), and the described protocols,
  a text setting (`DESCRIBED`), read beside them, waiting while none is,
  its table in a section per family (`FAMILIES`), each sensor's name's
  key, its model and channel, or its model and identifier without a
  channel (`name_key`),
  kept an hour, and a message per frame that says them, the wind's
  speeds and a tyre's pressure by their keys between braces, a meter's
  device, mode and whether it is encrypted, and its total in the clear
  (`METER_TOTALS`); its saved journal in JSON lines, a frame's object
  each, rtl_433's names where they exist (`json_line`), and its local
  output JSON, the same lines, on port 8434 (`JSON_PORT`); its map,
  shown once a sensor gives its position (`map_once_placed`), each such
  sensor a `point`; received
  only, no transmit function; `gmsk`, AIS's GMSK from AIS's spike
  (plugins.md, AIS's decoding), apart from the plugin: each AIS
  channel at 48 kS/s, five samples a bit, the carrier's offset from the
  squared samples' spectrum over 10 ms centred on each 1.7 ms
  (`FrequencyCorrection`), and each sampling phase's bits by an FM
  discriminator and a coherent demodulation (`Demodulator`), the
  latter's structure ported from AIS-catcher, GPL-3.0-or-later, at the
  version and commit that its docstring names, with the notice that
  `packaging/copyright` repeats; `ais_link`, AIS's link layer: the
  span's channel, 80 kHz at 144 kS/s, split into AIS 1 and AIS 2, the
  training sequence's last six bits and the start flag found in each
  phase's bits, the frame unstuffed, its FCS by `ax25.fcs` and its
  length by its message type (`LENGTHS`), a frame found at several
  phases or by both demodulations returned once (`Receiver`), each
  with its level, its channel's mean power over its data in dBFS
  (`_Power`);
  `ais_messages`, AIS's messages from M.1371-6's tables: 1 to 5, 9, 11,
  14, 18, 19, 21, 24 and 27 read field by field (`read`, `Report`),
  the values not available left out and named (`absent`), the
  addressed messages' content never read, a binary broadcast's DAC and
  FI (`Report.application`), read further by `ais_applications`;
  `ais_applications`, message 8's applications from IMO
  SN.1/Circ.289's broadcast tables, their fields and codes as facts,
  their labels Radiolack's own words: the meteorological and
  hydrographic data (FI 31), the extended static and voyage data
  (FI 24), the VTS targets (FI 17, `Report.targets`), the traffic
  signals (FI 19), a ship's weather observation in its own variant and
  WMO's, WMO's code tables' values as their codes (FI 21), and the
  text description (FI 29), the area notices (FI 22), their sub-areas
  as lines and areas on a sphere (`Report.geometry`), and the routes
  (FI 27), a cancellation of either `Report.cancels`, and the
  environmental sensors (FI 26), a weather station per site, and the
  international applications without a broadcast table in the
  circular, message 8's alone: the text (FI 0), SN/Circ.236's
  meteorological and hydrographic data (FI 11) from gpsd's layout, the
  older VTS targets (FI 16) read as FI 17's, and the dangerous cargo
  (FI 25) as AIS-catcher's raw codes, a station
  that the sender speaks for told apart by `Report.station`, DAC 200
  handed to `ais_inland`; `ais_inland`, Inland AIS's broadcasts from
  CESNI's ES-RIS 2027 (plugins.md, Where AIS stands, 6c-1), message 8's
  alone: the inland static data (FI 10), its type named from Annex 10
  with the maritime type that gives the map's look, the persons on
  board (FI 55), the bridge clearance (FI 25), the water levels (FI 26),
  a gauge each, and the signal station (FI 41), told by their ISRS
  place without a position, the table's alone, the waterway text
  (FI 44), the convoy (FI 11), the control message (FI 1), the
  geographic notice (FI 42, 6c-2), drawn as FI 22's, its points linked
  into polylines and polygons and its lines along rhumb lines
  (`_rhumb`), and VTT 1.2's older signal status (FI 40) and EMMA warning
  (FI 23) from gpsd's layout, FI 24 named alone; `ais_regional`, the
  regional broadcasts from IALA's collection of application specific
  messages (plugins.md, Where AIS stands, 6d-1), message 8's alone:
  the Saint Lawrence Seaway's, DAC 316 and 366, its weather, wind,
  water level and water flow stations (FI 1), each a target under
  Weather by its ID, its lockage order, the lock under Traffic signals,
  its lock times (FI 2) and version (FI 32), the GLA's monitoring data
  of an aid to navigation (DAC 235, 250 and 366, FI 10), on the aid's
  own entity, and the national texts (DAC 210, 248 and 353, FI 0), and
  (6d-2) the US Coast Guard's, DAC 367, each message's version checked,
  another named (`unexpected_version`) and left unread: the geographic
  notice (FI 22), read and drawn by `ais_inland.notice`, the linked
  text (FI 29), to the journal alone, the environmental message (FI
  33), FI 26's readers with its own (`USCG_SENSOR_READERS`), the
  waterways management (FI 35), a place and its vessels under Traffic
  signals by its linkage ID, and the lock status (FI 19, DAC 366 and
  367), a lock without a position, and Denmark's intended route (DAC
  219, FI 1), drawn as FI 27's (`ais_applications._waypoints`),
  `ais_applications.REGIONAL_DACS` handed to it; `ais`, the AIS plugin
  (plugins.md, Where AIS stands): a channel of the span, 80 kHz at
  144 kS/s, at its Frequency planned from the band plan's AIS band,
  162.000 MHz, or the receiver reserved, centred `RESERVED_OFFSET_HZ`
  above it, its image and DC off the channel, at the first of
  `RESERVED_RATES_HZ` that it takes (`_reservation`), both AIS
  channels through `ais_link`, an entity per
  MMSI, its family from its messages or its MMSI's digits
  (`family_of`), its table's section (`GROUPS`), named by its MMSI,
  with its AIS channel and level, its map's shape and colour by its
  type (`look`, `FAMILY_LOOKS`), a station that its sender speaks for,
  a weather station, a traffic signal, a ship's observation, an area
  notice or a route, and each VTS target, drawn hollow, an entity of its
  own by its sender and `Report.station`, a notice's or route's shapes
  in its `geometry` field, 100 notices and routes at most
  (`DRAWN_MAX`), a cancellation removing its own at once, the fields that a
  message marks not
  available cleared, a position's included, an auxiliary craft's
  mothership (`mothership_mmsi`), a ship's sizes under keys that end in `_metres`,
  never converted, kept 30 minutes, `STATIONS_MAX` at most, a frame whose
  reader raises left unread and logged at most once a minute
  (`UNREAD_LOG_S`), and a message per frame; its saved
  journal, every frame's sentences by `aivdm`, each led by its tag
  block (the core's `NMEA`, a `.nmea` file), and its local outputs, NMEA,
  the bare sentences, on port 10110, and JSON, a line per message that
  reads, gpsd's names where it has them (`json_line`, `GPSD_NAMES`), on
  port 8435, both discarding what clients send, each frame handed to
  them as a `Heard`; received
  only, no transmit function; `aivdm`, AIS's NMEA sentences (plugins.md,
  Where AIS stands, pull request 7): a frame's bits armoured six at a
  time, cut into sentences of 60 characters of payload at most with a
  sequential ID of 0 to 9 (`Sentences`), the fill bits on the last,
  the checksum, and NMEA 4.10's tag block of time (`tagged`); `pocsag`,
  POCSAG's blocks from the pagers' spike (plugins.md, Pagers' decoding
  and Pagers' spike), apart from the plugin, written from ITU-R
  M.584-2: the codewords' BCH code from byte tables of syndromes, one
  or two bits corrected, the parity bit counted, three never taken for
  another codeword (`correct`), the numeric and alphanumeric contents
  (`numeric`, `alphanumeric`), and `Receiver`, a channel at 38.4 kS/s,
  17 kHz wide, its FM discriminator summed over each rate's bit at
  every sample, 512, 1200 and 2400 bauds and both polarities at once,
  the synchronisation codeword found a few bits wrong at most, a
  transmission opened by the preamble before it or by the next batch's
  codeword after it while no other rate follows one (`others_follow`,
  as a transmission at twice a rate comes close to its codeword), each
  batch read and the next codeword found where it should come, each
  codeword corrected of one bit at most, the owner's choice at the
  spike (`CORRECTIONS`), a tone-only page's address codeword of none, a
  page returned only whole, every codeword
  passing and an address or idle codeword ending it (`Page`), or the
  transmission's clean end after a batch's last codeword, by the
  channel's power (`_Rate.stops`), of
  `MESSAGE_WORDS_MAX` codewords at most, and samples lost told by
  `Receiver.restart`, which gives the pages arrived whole before them;
  `flex`, FLEX's blocks from its spike (plugins.md, FLEX in Pagers),
  which `pagers` reads since FLEX's pull request 3, ported from
  multimon-ng's demod_flex.c, GPL-3.0-or-later, at the commit that its
  docstring names, with the notice that `packaging/copyright` repeats,
  and from ITU-R M.584-2's Annex 2: the codewords through `pocsag`'s
  correction, bit-reversed, the checksum of the Frame and Block
  Information Words and of each vector (`checksum_ok`), a
  phase's pages from its Block Information Word, addresses and vectors,
  short and temporary addresses alone (`phase_pages`, `Page`), a
  message's own check from TI's SPRA193, a binary one's left unread
  (`message_ok`), the messages that fail it dropped and counted
  (`refused`, of `checked`), the
  numeric, short, alphanumeric and binary contents, `Assembler`, a
  message's fragments put back together and a group's message sent to
  the capcodes that short instructions assigned to its temporary
  address in its frame, a message returned only whole (`Message`), and
  `Receiver`, begun again after samples lost as POCSAG's (`restart`),
  Pagers' channel at 38.4 kS/s, the marker sought at every sample in
  both polarities, the rate words naming 1600 or 3200 symbols a second
  in two or four levels, the symbols summed from the FM discriminator,
  their timing followed block after block, the phases' bits;
  `pagers`, the pagers' plugin (plugins.md, Where Pagers stands), the
  first of the private family: a channel of the span, 17 kHz wide at
  38.4 kS/s, as Listen chooses, the VFO's, its default, the core's
  `vfo` input (`_vfo_channel`), or its own at its Frequency, planned, the
  band plan's `decoder: "pagers"` entries' until one is typed, waiting
  while none is, or the receiver reserved, its channel then taken
  whatever Listen said, centred `RESERVED_OFFSET_HZ` above it at the first
  of `RESERVED_RATES_HZ` that it takes (`_reservation`), through
  `pocsag.Receiver` and `flex.Receiver` at once, kept through new
  settings (`carry`), told of the samples lost, on a recording by its
  blocks' times, and made again for another channel, further than
  `MOVED_HZ` (`_follow`), each page's protocol
  and rate, or mode, one field (`protocol`, "POCSAG 1200", "FLEX
  3200/4"), a FLEX message on POCSAG's fields, its capcodes as its
  address, without a function, its type from its vector (`flex_reading`, `flex_says`), an
  entity per capcode keyed and named apart from POCSAG's addresses
  (`flex_key`), its journal lines and frame as multimon-ng's FLEX
  decoder writes them by default (`flex_multimon_lines`) and a JSON
  object (`flex_json_line`), since FLEX's pull request 5; Read messages as (`reading`), Automatic keeping the
  reading whose characters make text, the function breaking a tie, an
  alphanumeric message's control characters written by their names
  (`shown`); Only these addresses, a text setting of addresses and
  ranges written alike (`address_ranges`, `addresses_text`), the others'
  pages dropped where they are decoded, and those shown before taken out
  (`still_shown`); an entity per address, its
  latest page and count, kept an hour, as many as the results keep, named by its address
  (`NAME_KEY_FIELD`), a message per page (`says`), shown as Messages |
  Addresses, the messages first (`journal_name`); its saved journal
  in multimon-ng's lines with the common head (`multimon_line`), and its
  local outputs, multimon-ng, the same lines, on port 8437
  (`MULTIMON_PORT`), and JSON, an object per page (`json_line`), on
  port 8436 (`JSON_PORT`), each page handed to them as a `Heard`; the
  line on the law under its settings' heading (`LAW`, `PRIVATE`, the
  core's `Plugin.notes`), as Decode's under the family's; it logs
  nothing; Send a page declared, shown greyed (`pagersend`);
  `pagersend`, the pagers' transmit function, Send a page, behind the
  gate (plugins.md, Sending a page, greyed): POCSAG's bits written from
  ITU-R M.584-2 (`encode`), the preamble, the batches, each address in
  its frame, BCH(31,21) by the generator's division and the parity, a
  numeric or alphanumeric message, then 2-FSK of ±4.5 kHz through
  `modulate.fm` as I/Q at a device's rate and an offset (`iq`); its
  settings' defaults (`SETTINGS`), off, no address, function 0,
  numeric, empty, 1200 bauds, the band plan's amateur paging frequency
  (`paging_frequency`), never changed nor saved; and `send`, which
  refuses while off, without a call sign, an address or a frequency, or
  where the channel lies outside the licence's bands, then hands the
  page and an identification page to the same address carrying the call
  sign to `transmit.request`, which refuses them, nothing calling it;
  `tests/test_pagers_send.py` compares its codewords with the test
  modulator's and reads its I/Q back through the plugin's channel and
  decoder;
  Meteor-M's decoding blocks from its spike (plugins.md, Meteor-M's
  decoding and Meteor-M's spike), apart from the plugin:
  `lrpt_demod`, LRPT's OQPSK demodulator ported from meteor_demod, MIT,
  at the commit that its docstring names, with the notice that it and
  `packaging/copyright` keep: its root-raised-cosine filter, automatic
  gain, Costas loop and Mueller and Muller clock on Q, run by NumPy on
  chunks of a second, each with a quarter second before it, half a
  symbol of every chunk at each step, each chunk's gain and carrier from
  its own samples, but the silence in the place of samples lost
  (`heard`), the fourth power's line, which also tells a signal
  locked (`line_db`, `LOCK_DB`), and the chunks' soft bits
  joined where they overlap under a shift and the signs of I and Q
  (`demodulate`, `Splicer`); `ccsds`, CCSDS 131.0-B's, 732.0-B's and
  133.0-B's layers: the convolutional code and its sync marker's coded bits,
  `viterbi` on soft bits, many frames at once, the randomiser, and
  Reed-Solomon (255, 223) interleaved by four, in the conventional or
  the dual basis, its failures counted, never a wrong correction kept
  (`ReedSolomon`), the units (`Vcdu`) and the space packets put back
  together across them, each virtual channel's apart, a counter's gap or
  a pointer that disagrees resynchronising (`Packets`); `lrpt`,
  Meteor-M's link: the 80k mode's
  marker 0x27 and its interleaver of 36 branches, the groups counted over
  a fade or bits lost (`deinterleave`), the
  N2-x satellites' differential coding (`differential`), each frame's
  sync marker sought under the four sign patterns at every offset
  (`frames`), Viterbi with margins, the randomiser and Reed-Solomon,
  the dual basis kept only where it corrects more of the first frames
  (`decode_frames`, `link`), and a recording's mode and coding chosen
  on the `DETECT_S` where its signal shows the most (`strongest`,
  `choose`) and decoded into images (`decode`, `Decoded`); and `msumr`,
  the MSU-MR's image packets from
  ITU-T T.81's Annex K tables and procedures: the Huffman codes through
  a table of 16-bit prefixes, the quality factor's scaling, the inverse
  DCT, and each channel's strips of 8 lines placed by the packets'
  sequence counts, 43 to a period, the count's turns that a gap hides
  found again, a packet lost left black (`Channels`, `Channel`), each
  strip's time of day from its packets
  (`Channel.times`); `swath`, a pass placed on the Earth (plugins.md,
  Meteor-M's pull request 5): its lines' times fitted from the strips'
  whatever their zone (`line_times`), the MSU-MR's scan of ±54° from
  SGP4's positions met with WGS 84 (`Swath`), `web/map-lines.bin`'s
  fine coastlines and borders read once (`map_lines`) and projected
  into a mask of the image's size, the mesh of the image's pixels on the
  Earth for the map (`Swath.mesh`), and the offsets of time and roll by
  satellite, empty until fitted on the owner's passes (`OFFSETS`);
  where no public document describes LRPT, the
  facts that `lrpt` and `msumr` read come from meteor_decode, MIT, as
  their docstrings and `packaging/copyright` say, none of its code
  copied; `meteor`, Meteor-M's plugin (plugins.md, Where Meteor-M
  stands): a channel of 140 kHz at 150 kS/s at its Downlink, 137.900
  or 137.100 MHz, from the span or the receiver reserved for a pass,
  the scheduler's or one under way that a client reserves it for, of
  several the first to rise,
  centred `RESERVED_OFFSET_HZ` above it at the first of
  `RESERVED_RATES_HZ` that it takes, its channel on
  the pass's Doppler (`radio`'s `take_pass`), `--decode meteor`
  holding none; the listed satellites whose `lrpt` downlink is on it, up
  by the radio's sky, the one whose pass holds the receiver alone, or
  else the first to rise, which keeps its pass until its set,
  their passes from the rise to the set written to an unlinked file of
  the cache, silence in the place of samples lost (`Spool`,
  `cache_folder`), the lock by `lrpt_demod`'s line,
  each pass decoded
  after its set by `lrpt.decode` in a thread of its own, one at a time
  in the process (`Decoding`, `decode_pass`, `DECODES`), one that goes wrong told by a message, the
  next ones going on (`decode_or_tell`), its receiver given back by then or not
  (`idle`), a recording's in `finish`, its satellite
  the listed one highest above the antenna where its signal shows the
  most, placed roughly beyond 7 days of its elements and not at all
  beyond 21 (`TOO_OLD_S`), into one
  `Picture` whose views are its composite, chosen by itself, and its
  channels (`composite`, `stretched`), placed by `swath`, turned north
  up and its coastlines and borders its overlay while Coastlines and
  borders is on (`place`, `LINES_RGB`), its mesh for its map, whose
  views name `map`, saved while Save every pass is
  on, the pass's channel recorded while Keep the pass's I/Q is
  (`Output.record`), the latest 20 kept, the next rise named while it
  waits; received only, no transmit function;
  FT8's and WSPR's decoding blocks from their spike (plugins.md, FT8
  and WSPR's decoding and FT8 and WSPR's spike), apart from the plugin
  that comes after it: `maidenhead`, the locators' checks, a square's
  centre, the distance and bearing on a sphere and the great circle
  between two positions; `ft8_ldpc`, FT8's CRC of 14 bits and the
  (174, 91) code's belief propagation, many candidates at once, ported
  from ft8_lib, MIT, at the commit that its docstring names, with the
  notice that it and `packaging/copyright` keep, the parity-check
  matrix the one published with the QEX paper; `ft8_message`, the
  messages' 77 bits from ft8_lib's message.c, standard, nonstandard,
  free text and telemetry, the call signs heard kept by their hashes,
  2,000 at most (`Hashes`), the others refused, and what no station
  sends, by WSJT-X's rules, read in its packjt77.f90 as facts, and
  whether a message calls CQ (`calls_cq`); `ft8`, a slot's audio
  at 12 kS/s, beginning `SEARCH_S` before its signals' start, into its
  messages: ft8_lib's waterfall, every half symbol and half tone, the
  Costas arrays' scores at every position at once, the soft bits from
  the tones' amplitudes, each message's tone 0, time against the slot's
  0.5 s and SNR in 2,500 Hz against its bins' noise while it is off the
  air, the silence in place of missing audio left out (`sounding`)
  (`Decoder`, `Decode`), on a mode's layout (`Protocol`), FT8's by
  default; `ft4`, FT4's spike (plugins.md, FT4's spike): FT4's layout
  ported from ft8_lib, 105 symbols of 48 ms, four Costas arrays of four,
  two bits a symbol and the paper's XOR sequence undone after the CRC,
  run by `ft8`'s decoder with four steps a symbol and four bins a tone
  (`PROTOCOL`, `Decoder`); `wspr`, two minutes' audio into the
  beacons' messages in the 200 Hz around 1,500 Hz, written for
  Radiolack from G4JNT's "The WSPR Coding Process", the second message
  from the facts that WSJT-X's wsprcode.f90 encodes: the audio at 375 S/s, the synchronisation vector's
  candidates with their drift, refined, Fano's algorithm on each bit's
  log-likelihood, the standard and second messages, lookup3's hash of
  15 bits, the call signs heard kept by it (`Hashes`), the messages
  with a prefix or suffix not read, the SNR against the band's noise
  through a Hann window, the signals decoded left out; `ft8plugin`, FT8,
  FT4 and WSPR's plugin (plugins.md, Where FT8 and WSPR stands), of the
  open family: Listen's Its channels, the core's `channels`, the band
  plan's known frequencies that name it, each a dial whose name says its
  mode (`mode_of`), of the modes ticked (`ticked`), FT8, FT4 and WSPR,
  a channel each
  `WIDTH_HZ` wide centred `AUDIO_CENTRE_HZ` above the dial at 12 kS/s,
  labelled by its mode, or The VFO, its frequency the dial; each
  channel's USB audio kept against the clock (`_Stream`), what is
  missing filled with silence, the blocks that come late moving nothing,
  the VFO's going on as the VFO moves by `VFO_MOVE_HZ` at once at most, each slot of
  UTC, FT4's of 7.5 s (`SLOTS`), cut once whole, or, the audio ended
  `LATE_S` ago, once its signals are over, silence in place of the rest,
  and decoded in a thread
  of its own, FT4's by `ft4.Decoder` on FT8's call signs heard, `MAX_WAITING`
  waiting at most (`_Work`), a recording's at once; each message's
  `dt_s` against the slot by the clock, the median of each station's
  latest over `OFFSET_S`, once `OFFSET_COUNT` stations are heard, moving
  the next slots, forgotten once the clock is set
  (`Ft8Decoder.offset_s`); a message per decode, its line as WSJT-X
  writes its band activity, FT4's with its `+`, or wsprd its spots (`ft8_line`,
  `wspr_line`), and an entity per sender's call sign (`sender`), none
  for one known by 12 bits of its hash, kept
  `STATION_S`, its latest alone, its band (`band_of`), count, and
  position, distance and bearing from its locator, its map's shape by
  its mode (`SHAPES`) in its band's colour (`band_colour`) and the
  great circle from the antenna in its geometry; its saved journal in
  two parts, FT8's and FT4's lines as WSJT-X's ALL.TXT (`PARTS`) and WSPR's as wsprd's
  ALL_WSPR.TXT, its first seven columns (`all_txt_line`,
  `all_wspr_line`, `WSJTX_COMMIT`), and its local output JSON, on port
  8438 (`JSON_PORT`), WSJT-X's network messages' fields in its own names
  (`json_line`), and WSJT-X (UDP), those network messages sent to port
  2237 (`WSJTX_PORT`), each message handed to the outputs as a `Heard`,
  its JSON line and its `spot`; and its band hopping, pull request 7,
  Follow WSPR's band hopping and a box per band, with the receiver
  reserved alone: WSPR's coordinated schedule from WSJT-X's sources as
  a fact (`HOPPING_BANDS`), the band of each two minutes of UTC among
  those ticked, the band before kept for one unticked or 60 m,
  centred `RESERVED_OFFSET_HZ` below its WSPR dial at AIS's rates,
  moved `HOP_LEAD_S` before each even minute, between slots (`hops`),
  Reserved refused while the box is off; and its transmit functions,
  QSO and WSPR beacon, declared greyed with their defaults
  (`TRANSMIT`), a CQ from a standard call sign carrying its sender as
  `reply` (`_answerable`);
  `ft8send`, FT8's and FT4's QSO, behind the gate (plugins.md, FT8 and
  WSPR's transmission, greyed, pull request 8a, and FT4's 9c): the standard message's 77
  bits from the QEX paper's Table 1, standard call signs alone
  (`pack`, `pack_call`, `checked_call`, read back through
  `ft8_message`), the CRC, the parity bits from a generator found from
  `ft8_ldpc`'s parity-check matrix (`generator`, `codeword`), the
  tones and GFSK of BT 2.0 as audio at 12 kHz (`audio`), and FT4's,
  the bits XORed with its sequence, its 105 tones and GFSK of BT 1.0
  (`Layout`, `LAYOUTS`); the six
  messages (`messages`); `Qso`, on its caller's clock, sending nothing:
  Call CQ in the settings' Mode, FT8 or FT4, Reply on a CQ in the CQ's
  mode, its sender's call sign alone, Auto Seq while
  armed, RR73 sent again only when the other station repeats its report
  and its 73 ending the QSO at any step, Halt and Stop after, the
  watchdog, Auto Seq's steps never
  holding it off; and `send`, which refuses while off, without a
  standard call sign or a locator, outside the QSO's slots, or where
  the signal lies outside the licence's bands, then hands the audio to
  `transmit.request`, which refuses it, and only past it, at `LEVEL`,
  to the radio's `voice.Voice` in USB at the dial, nothing calling it;
  `tests/test_ft8_send.py` reads it back through the plugin's FT8 and
  FT4 decoders, alone and through the voice's USB and `demod`'s;
  `wsprsend`, WSPR's beacon, behind the gate (plugins.md, pull request
  8b): the standard message's 50 bits from G4JNT's description, a
  standard call sign, a locator of four and the power announced, a
  figure of the message that sets no transmitter (`pack`), the code,
  interleaving and sync as `wspr` reads them (`symbols`), the four
  tones as audio at 12 kHz (`audio`); `Beacon`, the slots drawn on its
  caller's clock and random generator by WSJT-X's rule for 25% or
  less, `WsprTxScheduler.cpp` read as a fact, a table each two hours
  (`table`), a share above 25% refused; and `send`, which refuses
  while off, without a standard call sign or a locator, in a slot not
  drawn, off the hopping's band while On the hopping bands is on, or
  where the signal lies outside the licence's bands, then hands the
  audio to `transmit.request`, which refuses it, and only past it, at
  `LEVEL`, to the radio's `voice.Voice` in USB at the dial, nothing
  calling it; `tests/test_wspr_send.py` reads it back through the
  plugin's decoder, alone and through the voice's USB and `demod`'s;
  `wsjtx`, WSJT-X's network messages from `NetworkMessage.hpp`, as facts:
  schema 3's Heartbeat, Status, Decode, WSPRDecode, Clear and Close of
  a receiver that never transmits, a WSJT-X of its own per mode
  (`Session`), a Status after each Heartbeat for the readers opened
  since, and of what readers send back, Reply, Halt Tx and Free
  Text handed to `transmit.request`, which refuses them, their content
  never kept nor logged, the rest discarded, a malformed one refused
  for the output to count; received only so far;
  LoRa's demodulation from its spike (plugins.md, LoRa's decoding and
  LoRa's spike), apart from the plugin, ported from
  gr-lora_sdr, GPL-3.0-or-later, at the commit that their docstrings
  name, with the notice that `packaging/copyright` repeats: `lora_phy`, a
  channel at twice its bandwidth into its frames, SF 7 to 12 at once and
  either sense of the chirps (`Receiver`, `Frame`): the up-chirps found
  by five windows' power in one bin, `BATCH` chips at a time, the
  carrier's offset and the symbols' timing from them and the
  down-chirps, the sender's clock from its carrier's offset, then, for a
  frame whose CRC fails or that has none, from its own symbols
  (`_by_its_symbols`), each chip taken at its own time through a filter
  of the chirps' band, the soft bits from the bins' amplitudes, a frame
  whose CRC fails dropped and counted (`failed`), one without a CRC
  returned as such, unless a loss cuts it, silence in the lost samples'
  place (`process`'s `lost_s`), the frames received whole that wait at a
  recording's end or a change of settings by `finish`, after which it may
  go on, none given twice; and `lora_coding`, the symbols' soft bits into
  the explicit header and the payload: the interleaving, the Hamming code
  decoded soft, the whitening, the header's checksum and the CRC; samples
  whose rate on the air is a little off twice the bandwidth, by the
  receiver's clock or its filter's step, are brought to it first
  (`_Stretch`), as a long frame's last symbols come out of place at a few
  ppm; `lora`, LoRa's plugin (plugins.md, Where LoRa stands), of the open
  family, its errors shown by their type and
  code lines alone, as the private family's (`Plugin.private_errors`):
  the known channels that the band plan names, every spreading factor at
  once, LoRa APRS's first, then the free channel typed in its settings,
  at its own, then Meshtastic's, a national use's last, then LoRaWAN's in
  the plan's order (`_channels`), each at twice its bandwidth on
  the air (`Block.rate_scale`), or the receiver reserved, Band's channels
  held clear of its centre (`_reservation`, `_held`, `_offered`, `BANDS`); LoRa
  APRS's text into an `ax25.Packet`
  (`packet_of`), read by APRS's reader (`aprs.Stations`), its channels'
  receivers carried on by the decoder that new settings make, Meshtastic's
  packets by `meshtastic`, LoRaWAN's frames by `lorawan`, whose inverted
  chirps are sought while it is ticked, on its channels and the free one,
  a known one's place included, any other
  frame raw, an entity per channel, settings and sync word; its saved
  journal, a line per frame (`journal_line`), and its local outputs, KISS
  on port 8002 (`KISS_PORT`), LoRa APRS's packets alone as AX.25's
  (`ax25.packet_frame`), those that it does not carry and those sent
  without a CRC left out and counted
  (`LeftOut`), its clients `aprs.KissClient`s, and JSON on port 8439
  (`JSON_PORT`), an object per frame (`json_line`), each frame handed to
  them as a `Heard`; an
  unticked LoRaWAN's or Meshtastic's by their sync words on the free channel
  alone, a frame
  without a CRC kept only with a known sync word and marked, and what to
  do while it has no channel (`Plugin.no_channels`); its
  transmit functions LoRa APRS's alone, shown greyed, and what they share
  (`Plugin.transmit_part`); `lorasend`, LoRa APRS's five transmit
  functions, behind the gate (plugins.md, LoRa APRS's transmission,
  greyed): `aprsfunctions`' AX.25 frames written as LoRa APRS's text
  (`payload`), coded (`symbols`, through `lora_coding`'s tables) and sent
  as chirps, I/Q at a device's rate and an offset, a block at a time
  (`iq`); its settings' defaults (`SETTINGS`), every function off, the band
  plan's LoRa APRS frequency (`aprs_frequency`), SF 12 and 4/5, never
  changed nor saved; and `send`, which refuses where the 125 kHz channel
  leaves the licence's bands and as `transmit.check` does, then hands the
  frame to `transmit.request`, which refuses it, nothing calling it;
  nothing writes Meshtastic's or LoRaWAN's frames outside the tests;
  `tests/test_lora_send.py` compares its symbols with the test
  modulator's and reads its I/Q back through the plugin's channel and
  decoder; `meshtastic`, Meshtastic's packets, its firmware's facts,
  nothing copied: the header in the clear (`packet_of`), a channel's
  hash, AES by `python3-cryptography`, imported when a packet needs it,
  the default channel under its preset's name or `CUSTOM`
  (`default_channels`), its published key (`DEFAULT_KEY`), the one key that
  Radiolack ships, a key as typed (`channel_key`), a small reader of Protocol Buffers (`parse`), a
  content shown only where it reads whole (`message_of`, `read`), a text as
  sent but for what would turn or break its line (`_text`), a rounded
  position's cell and how far it reaches (`_cell`), and
  the nodes, a packet repeated told once, a position that came through the
  internet told and never placed (`Nodes`); `lorawan`, LoRaWAN
  1.0's frames, from the LoRa Alliance's TS001-1.0.4 and RP002-1.0.5:
  the header in the clear, its direction's chirps and CRC checked
  (`frame_of`), a device's session keys (`Device`), the MIC checked
  before anything is decrypted, the counter's high half found by it
  (`opened`), a device known by its AppKey (`Joiner`), whose join heard
  whole, the request (`asked`) and the network's answer (`session`),
  gives its session keys, kept once a frame has passed under them
  (`Told.learned`, the core's `Output.learned`, the engine's
  `learn_lora_key`, through a radio's process too, never from a
  recording), forgotten with an AppKey removed or typed again
  (`forget_sessions`), and the devices, a frame sent again told once, a
  counter that goes back said so (`Devices`);
  `lorakeys`, the keys
  that the user types for LoRa (plugins.md, LoRa's keys), held by the
  engine and handed to a plugin that declares `Plugin.keys` with each
  block (`Block.keys`), through a radio's process too: their checks,
  whose errors never repeat what was typed, the one command that adds,
  replaces or removes one, this computer's interfaces' alone, and their
  names and kinds, all that any interface gets, and the entries of the
  file that do not read, counted and written back as they came
  (`LoraKeys.left_out`); no `repr`, log line,
  message, argument or environment variable may hold one, which
  `tests/test_lorakeys.py` checks by looking for a made-up key
  everywhere: a new place where a key could go joins that test;
  `navtex`, NAVTEX's decoding blocks from its spike (plugins.md, NAVTEX,
  the eleventh plugin), apart from the plugin, written for Radiolack from ITU-R M.476-5, M.625-4 and the IMO's NAVTEX
  Manual: a channel 600 Hz wide at 12 kS/s, brought to 2 kS/s, into
  signals (`Receiver`, `Signal`), each tone's amplitude over an element
  at every sample and 21 carriers, a station found by the signals that
  come back five signals later, at any timing, and read from the first of
  them, another taking its place when it repeats twice as often, each
  signal read from its two copies together and lost unless `MARGIN`
  likelier than any other; and signals into messages (`Reader`,
  `Message`), `ZCZC` and `NNNN` with one letter lost at most, an
  identity whole or none, a signal lost `LOST`, never guessed, and the
  characters whose case nothing tells, a shift perhaps lost, lost too
  (`_shown`), and the identity's characters as they came
  (`Message.heard`); `navtexplugin`, NAVTEX's plugin (plugins.md, Where
  NAVTEX stands), of the open family: a channel per frequency ticked that
  the band plan names, 518, 490 and 4209.5 kHz, and the free one
  (`_channels`), or the receiver reserved, 518 and 490 kHz held together
  from 612 kHz, their images between medium wave's channels
  (`_reservation`), each channel's receiver and reader against the clock,
  the samples lost replaced with silence, `SILENCE_S` ending them
  (`_Listening`), a recording's holes told by its blocks' times and its
  end by `finish`; an entity per message, by frequency and identity, its
  receptions counted, its best copy whole (`better`), another text under
  its number an entity of its own (`plainly_differs`), told gone by the
  decoder `KEPT_S` after its latest reception, 72 hours, its family by
  its type (`KINDS`, `GROUPS`), an identity not whole in the journal
  alone, and the probable station, the nearest of its letter on its
  frequency in `web/navtex-stations.json` (`stations`,
  `probable_station`), named by the user under `name_key`; its saved
  journal, a line per reception (`journal_line`), and its local output,
  JSON, an object per reception (`json_line`), on port 8440
  (`JSON_PORT`); received only,
  no transmit function;
  `fax`, the weather fax's decoding blocks from its spike (plugins.md,
  Weather fax, the twelfth plugin), apart from the plugin, written for
  Radiolack from WMO-No. 386: a station's channel 3 kHz wide at 12 kS/s
  into charts (`FaxDecoder`, `Chart`), the frequency over any span from a
  running sum of each sample times the conjugate of the one before
  (`_Track`), the start's tones, 300 and 675 Hz, and the end's, 450 Hz
  (`_Tones`), the phasing, which gives the speed, the first line and the
  levels (`_phasing_in`, `_frame`), a chart joined late found by its lines
  alike (`_search_lines`), kept, not framed, one without its end's tone
  ended by the next one, a minute without lines or `LINES_MAX`, the
  samples lost replaced with silence, more than `QUIET_S` ending the chart
  (`_forget`), the receiver's correction its `clock`, and a chart's lines
  shifted and straightened by hand, those received left as they are
  (`corrected`);
  `acars_link`, classic ACARS's decoding blocks from its spike
  (plugins.md, ACARS, the thirteenth plugin), apart from the plugin that
  comes after it, written for Radiolack from public descriptions, none of
  acarsdec's code, GPL-2.0-only, copied: an AM channel 10 kHz wide at
  12 kS/s into blocks (`Receiver`, `Block`), the carrier's line found
  within 1.5 kHz in each frame (`_audio`), the audio's filter matched to a
  bit (`_extend`), the synchronisation sought at every sample (`_search`),
  the bits read as the sender's clock drifts (`_advance`), a block
  returned only whole, its structure, its parities and its check passing
  (`check`), or `CORRECTIONS` wrong bits at most put right (`corrected`),
  and samples lost told by `restart`;
  `vdl2_link`, VDL Mode 2's decoding blocks from its spike (plugins.md,
  VDL Mode 2's spike), apart from the plugin too, written for
  Radiolack from ICAO's Annex 10, the facts that it leaves to a manual read
  in dumpvdl2 and libacars, nothing copied: a D8PSK channel 19 kHz wide at
  42 kS/s into the frames of its bursts (`Receiver`, `Frame`), the unique
  word sought at every sample by the phase from each symbol to the next
  (`_search`), then all its symbols together (`_together`), a burst read
  once whole, its timing a straight line (`_late`) and its carrier's phase
  from the symbols' eighth power (`_carrier`); its length with one wrong bit
  put right (`length_of`), its rows by Reed-Solomon's code on `ccsds`'
  field (`put_right`), its frames each by its check (`frames_of`), an
  ACARS block in one as `acars_link`'s `Block` (`acars_of`), and samples
  lost told by `restart`;
  `acars`, ACARS's plugin (plugins.md, Where ACARS stands), of the
  private family, over two links, classic ACARS and VDL Mode 2 (`Link`,
  `LINKS`): a channel per box ticked that the band plan in use names
  (`BOXES`, `_offered`), each at its link's rate, the first six of VDL
  Mode 2's ticked, and the free one over both links, first (`_channels`),
  or the receiver reserved, the most of one link's, as Band chooses, held
  from 50 kHz above (`_reservation`), each channel's
  receiver against the clock (`_Listening`), a recording's holes told by
  its blocks' times and its end by `finish`; a message's blocks joined
  (`_Joining`, `_join`), an aircraft's by the letter of their number, the
  ground's by identifiers that follow each other (`GROUND_IDS`), one that
  lacks a block told after `JOINED_S`, incomplete, `MISSING` in its place;
  the out, off, on and in reports read under four labels alone
  (`REPORTS`, `Message.report`), an aircraft's row keeping its flight's
  (`_Leg`); the position reports by `acars_adsc` (`Message.position`),
  whose latest one places its aircraft on the map with the line to its next
  waypoints (`position_fields`, `_place`); what controllers and pilots say
  by `acars_cpdlc` (`Message.exchange`), with the message that one answers
  (`AcarsDecoder._exchanged`, `SAYING`); an aircraft's `report` while its
  latest message is one (`EVENTS`, `POSITION`);
  the same block within `REPEATED_S` a retransmission, counted; the types
  in words that a public source names alone (`KINDS`, `SYSTEMS`); Only
  these aircraft (`registrations`, `still_shown`); an entity per
  registration, kept an hour, with the ICAO address that VDL Mode 2's
  frames give it (`_icao_address`), and a message each (`Message.says`); its
  saved journal (`journal_line`), and its local output, JSON
  (`json_line`), on port 8441 (`JSON_PORT`); it logs nothing; received
  only, no transmit function, not even greyed;
  `acars_adsc`, ADS-C's position reports as ACARS carries them, ported
  from libacars, MIT, at the commit that its docstring names, with the
  notice that it and `packaging/copyright` keep (`read`, `Report`,
  `Point`), one that does not read whole, its check included, left to its
  text, and the envelope that CPDLC shares (`enveloped`);
  `acars_cpdlc`, the messages that controllers and pilots exchange, CPDLC's
  in FANS 1/A's form (`read`, `Message`): ICAO's published phrases, by
  number (`UPLINKS`, `DOWNLINKS`), and their values' types, ported from
  libacars likewise, a reader each by the name that the phrase gives it
  (`READERS`), one that does not read whole, to its last bit, never shown in
  part;
  `faxplugin`, the weather fax's plugin (plugins.md, Where the fax
  stands), of the open family: a station's channel, chosen among
  `web/fax-stations.json`'s (`stations`, `Station`, its signal's middle,
  a dial's frequency raised by `CENTRE_HZ`), or another frequency typed,
  waiting while neither is (`NO_CHANNEL`, its `Plugin.no_channels`), the receiver reserved beside
  it (`_reservation`), or the VFO's audio in USB brought to the same
  place (`_brought_down`), through one `FaxDecoder`; what it shows, the
  spectrum from 1000 to 2800 Hz, the stage and the chart being received
  in grey, its room growing by `ROOM` lines, its key and start fixed at
  its first sight; the charts that ended, the latest 50, and a message
  each (`_line`), one ended by a minute without samples (`idle`), a
  recording's holes told by its blocks' times; received only, no
  transmit function, not even greyed (the owner's exception);
  `satellites`, the
  satellites' plugin (plugins.md, Where the satellites' plugin stands):
  no input, one entity per listed satellite with elements, its look
  from the antenna, each downlink's Doppler, its current or next pass and
  the next 24 hours' passes above its Minimum elevation, the way
  across the sky of its current or next pass and its ground track for
  one orbit, each computed again only at a new pass or a new step of
  90 s, the passes due within `REFRESH_BUDGET_S` of each call, one at
  least, a satellite that SGP4 cannot propagate left out alone, the notice
  five minutes before a rise and whether it may be followed, its APRS
  uplink, a transmit function shown greyed, waiting
  without the antenna's position, the elements or SGP4; Follow itself
  is the radio's (`radio`: the `follow` command and state, the VFO on
  the downlink plus its Doppler and the offset ten times a second, the
  clients told without a save, the receiver tuned once when the
  downlink would leave the span, ended by another tuning of the VFO, a
  scan, the receiver moved, the plugin's stop, the satellite lost or the
  pass's set, searched again at the end of each two hours' search that
  did not find it)).
- `src/radiolack/web/`: interface files, served as they are: ES modules, no
  build step. `stream.js` (stream client, which decodes the fine frames it
  asks for, and the plugins' states and results, following every
  plugin's results on the radio shown), `audio.js` and
  `audio-worklet.js` (audio output, AudioWorklet playback, and the audio
  lost since the page loaded, which a problem report tells), `gl.js`,
  `spectrum-gl.js` and `waterfall-gl.js` (WebGL2 views; the waterfall
  holds the wide spectrum's history and the fine spectrum's, each line
  drawn within a window of its bins), `history.js` (a spectrum's frames as
  the interface keeps them: trace, peak hold and waterfall lines with
  their time and centre, the highest of their frames once a line spans
  four, and the lines drawn again at another speed), `wfscale.js` (the
  waterfall's time scale: the time its height shows, the handle's and
  Display's reach and steps, and the timestamps' step), `overview.js`
  (the overview bar, later-milestones.md, section 7: the band plan from
  1 kHz to its end on a logarithmic scale, where a frequency lies on it
  and the other way round, the band under a point, its tooltip, and what
  it draws: the bands, brighter within the reach, the decades' ticks, the
  span, the view and the VFO), `deepzoom.js` (the deep zoom, later-milestones.md,
  section 2: when to ask for the fine frames, which spectrum shows, the
  cover, the narrowest view and where a frequency lies among a frame's
  bins), `bandplan.js`
  (band plan loader, each band with its type, and the mode the plan gives, SAM counting as AM,
  and each range's type and repeater shift),
  `transmitsettings.js` (the Settings menu's Transmit part, greyed: Call
  sign, Locator and From the antenna's position, the plan's amateur bands, a box each, Power at its lowest, the
  note and Why?'s card under it, and the voice's Voice, Allow paired
  devices to transmit and Identification, from the hello's `voice`; it
  sends nothing), `voice.js` (the VFO's voice, greyed,
  outputs-and-transmit.md, Part 3: TX beside the mode and its arrow,
  the phone's TX in the bottom bar, TX's note, the Voice card, its line
  of where TX would transmit by the band plan's shift, its controls at
  the hello's defaults, Advanced and Why?'s card, a sheet on a phone),
  `voicecapture.js` and `voice-worklet.js` (the microphone, the one
  module that names `getUserMedia`, its start refusing first while the
  hello's `transmit` is false; past the gate, mono audio at 12 kHz sent
  as the protocol's kind 4, `voiceFrame`), `antenna.js` (antenna lengths for the VFO's
  frequency), `frequency.js` (the one formatter and the one reader of
  exact frequencies), `icons.js` (the icons that the modules build, a
  close button's cross and a back button's chevron, the menu's, a
  sorted column's arrows, the arrow of the VFO's marker at the view's
  edge and each decoder's, `decoderIcon`, the object that it decodes,
  which Decode's lines show), `palette.js` (the screens' palette for the
  canvases and the shaders, scoping.md, 2026-12-18: their colours,
  `SCREEN`, which repeat style.css's tokens of the screens, the
  waterfall's palettes, `WATERFALL`, the maps'
  halo, `HALO`, and the font, `FONT_FAMILY` and `font`, a colour written
  for a canvas, `rgba`, or for a shader, `vec3` and `unitRgba`),
  `shortwave.js` (the Receivers menu's shortwave
  input), `power.js` (the antenna power's second press), `converter.js`
  (the Receivers menu's converter, and the view that follows its change), `tunerpll.js` (the
  Receivers menu's rtl-sdr driver, the centre in use, and the grid's point
  a retune takes to keep the VFO's channel clear of the centre), `tuning.js` (the
  Automatic step), `rtldevices.js` (the device list's entries: one per
  RTL-SDR receiver plugged in, under the name given to it if any, what
  they say of those that cannot be chosen, and the entry that opens the one used last without a list),
  `radios.js` (the Receivers menu's receivers, the protocol's radios:
  one card each, its device's name as given or as the lists name it, its
  state, its centre frequency and what runs on it, the plugin that holds
  its receiver an amber tag beside Release, the one shown framed;
  the shown receiver's heading and Name field; the "Add a receiver" row and
  the devices a receiver may be added from, the second press that
  removes a busy one, the chip beside the frequency, the menu dot across
  the receivers, and the receiver a device chose last),
  `reservation.js` (a receiver reserved for a plugin, plugins.md, A
  reserved receiver: the plugin that holds the receiver shown, the source
  settings it leaves, the engine's `RESERVATION_KEEPS`, and what the
  status line, the pointer's tip and the refusals say; the interface
  draws such a receiver as one that does not tune),
  `plugins.js` (what the Decode menu and the plugins' pane say: a
  plugin's state, the input its settings choose, the choices of its Start, a channel's or channels' and its reservation's on each receiver, refused saying why while a plugin that hops has none, the tabs of the
  plugins that run on other receivers, the order that the tabs keep
  and the tab that a Stop shows, its results' columns, in an order
  whatever entity came first (`tableColumns`), where Seen goes among
  them (`seenAt`), a text that may be long, the pagers' message, right
  after its address (`isLongText`), the FLEX messages dropped by their
  own check, the line under the pagers' head (`droppedLine`), cells,
  order and journal, the table's sections by group
  (`tableSections`), the entities with the names the user gave them and
  what an entity's card shows (`namedEntities`, `nameKey`,
  `cardDetails`), a line's own text, its values between braces in
  the units chosen, and frame, and the station its Reply would answer, a frequency setting
  shown and typed in MHz, empty while the band plan gives it, a local
  output's status and the port typed for it, the frames to transmit
  refused, the Transmit part's note and Why?'s card, the chips,
  an entity's name and details, the entities that a map draws, whether
  a tab shows its map (`showsMap`), the line on the law under Decode's
  heading of private correspondence (`PRIVATE_LAW`), the
  Save button of a plugin's journal, its size and why it stopped, and
  Save I/Q's, its channel's (`iqButton`), and, plugins.md, Where
  decoding a recording stands, the I/Q recordings of the folder that a
  plugin may decode (`recordingsHeld`), what its tab says of the one it
  decodes (`decodedText`) and the clock of its results meanwhile
  (`resultsClock`), and those of a plugin's several channels that a
  receiver's samples, or a recording's, give and that are decoded at
  once, by `core`'s rule (`channelsWithin`, `firstDecoded`)) and
  `pane.js` (the plugins' pane,
  plugins.md, Where the pane stands: the Decode menu's lines, a
  decoder's start on a recording of the folder, the pane
  beside the spectrum or the whole window, its tabs, head, results, a
  table per group, an entity's card, its fields and its Name, which a
  press on its row opens for a plugin whose entities take names, and
  settings, under their group's heading with its note, a text setting's
  field with its hint while empty, the ISM sensors'
  described protocols and their card, their Transmit part, each function's switch and settings
  greyed and Why?'s card, which a message's Reply in the journal opens
  too, outputs-and-transmit.md, The interface, the handle that folds it, the chips and the lock's card that
  releases a reserved receiver; on a phone or in a narrow window, one
  view at a time, `ONE_VIEW`, Spectrum with its back chevron and the settings and the
  card rising from the bottom edge over a scrim, Where the iPhone's pane
  stands; a plugin's map beside its results and the selection they
  share, the ISM sensors' once one is placed, where a row's press also
  opens its card, the map's tracks kept for each plugin while its results come,
  the switch of its views, named after its entities, Stations | Journal
  under APRS's map, Messages | Addresses at the pagers' results' head,
  each plugin's view kept as chosen in its tab, the map's foot that asks which entity a finger
  meant, and on one view Map | Aircraft, or Map | Stations | Journal,
  and the selected entity's details at the map's foot, Where the map's
  touch screens stand and Where APRS's tab stands; the satellites' tab,
  Where the satellites' views stand: Sky | Map above the timeline and
  the table, the sky plot and the map side by side in the whole window,
  Passes | Map on one view, and the satellite they all select),
  `map.js` (the offline map's geometry and data, plugins.md, Where the
  map stands: Web Mercator, the lines file's decoding, the places file,
  the places and airports labelled at each zoom, the antenna's position
  typed, the range rings, the scale, the entities' tracks, as long as
  their plugin keeps them, and labels, each the first of its texts,
  with or without the altitude, that covers no other,
  the aircraft under a press and the view fitted to them, the view
  during a pinch and the double tap, the glides of the zoom, the
  recentring and the arrow keys and a finger's flick, map-settings.md,
  The buttons, the online tiles in view and a tile's ancestor, and an
  entity's shapes, their steps the shorter way round and copied across
  the antimeridian, `shapeCopies`, which `mapview.js` draws under the
  marks, and the tracks likewise, `trackCopies`, and an image laid on
  the map by its mesh, its points on the world the shorter way round
  (`meshWorld`), a triangle at a time around a pole (`unrolled`), the
  cells drawn zoomed out (`meshStrides`, `strided`)
  and each triangle's transform and widening (`triangleTransform`,
  `widened`)),
  `mapview.js`
  (the map drawn on a canvas, only when something changed or while it
  glides, its mouse, fingers, keys and buttons, + and − joined, Map
  settings, which opens the card that its owner gives, a sheet on one
  view, the foot that its owner fills, the kinds of map (`setKind`),
  whose views it keeps apart, the satellites' out to the whole world and
  NAVTEX's and ACARS's fitted to their far stations and aircraft, and
  the ground track and circle that its owner gives (`setOrbit`), an
  image laid on the map over its background, warped triangle by
  triangle on a layer of its own, with its ground track, the view
  fitted to it as a new one comes (`setRaster`),
  `map-lines.bin` and `map-places.json` loaded once, and an online
  background's tiles, dimmed, asked from the server a few at a time,
  with their attribution, within a tile file's zooms),
  `mapsettings.js` (map-settings.md, The settings in the map: the card
  that the map's Map settings opens, the map shown's background,
  Natural Earth, OpenStreetMap, Satellite, the custom tile server or the
  tile file,
  each plugin's own, read-only on a remote device, and its range rings
  and their colour, Dimming, Labels and Tracks, map-settings.md, Three
  more settings, each plugin's own and each interface's, kept with its
  preferences as `map.ID`, its text read and written, the tracks'
  lengths named, and every
  map's antenna's position typed or pasted, read-only on a remote
  device, and custom tile server and tile file, this computer's alone,
  the position's fields, `AntennaFields`, which the satellites'
  settings show too),
  `satellitetab.js` (plugins.md, Where the satellites' plugin stands:
  the satellites' table, its rows' order and texts, the downlink that
  Follow takes, voice first by default, each satellite's list of
  downlinks and the one chosen, kept as one preference's text, the line
  above it, the notice, Follow's chip and status,
  why Follow ended, and the offset's step and bounds),
  `satelliteviews.js` (plugins.md, Where the satellites' views stand:
  the sky plot and the timeline drawn on canvases, again only when what
  they show changes, the selection, the timeline's rows, blocks, presses
  and hours, and the ground track and the circle within which a
  satellite is seen, cut at the antimeridian, for the map) and
  `lorakeys.js` (the settings' Keys part, LoRa's: the keys by name and
  kind, the form that adds or replaces one, which forgets what was typed
  as it closes and stays open while what Save sent has no answer, a
  connection lost included, Remove's second press, and the names alone on
  a paired device) and
  `satelliteform.js` (the satellites' settings: the satellites listed,
  the form that adds or changes one, its checks the engine's, Remove's
  second press, the elements' file, CelesTrak's option and the
  antenna's position, and those Received automatically, `AutoSettings`,
  each one's receiver, minimum elevation, downlink and, without images,
  Record the audio),
  `schedule.js` (the schedule's interface, plugins.md, Scheduling and
  Meteor-M's pull request 7b: a pass of the satellites' plugin matched
  with the schedule's, its kind on the timeline, scheduled, skipped or
  neither, its card's words and Skip or Schedule, the minute's notice on
  the receiver shown, for the status line and the satellites' tab, the
  pass that holds a receiver, its Follow stopped or not, the satellites
  received automatically as their settings show them, the minimum
  elevation typed and the `schedule` commands; `pane.js` draws the Auto
  column, the card, a sheet on one view, and the tab's notice, `main.js`
  the status line's, with Skip, and Follow for a pass whose Follow
  stopped),
  `shapes.js` (plugins.md, Where the aircraft's shapes stand and Where
  APRS's tab stands: the maps' shapes, the aircraft's, APRS's stations'
  and AIS's vessels' and stations', FT8's dot, FT4's square and WSPR's diamond, which
  an entity's `shape` field names, the arrow by default, and the colours
  that its `colour` field names, AIS's types, FT8 and WSPR's bands
  and LoRa's formats, `tests/test_shapes.py` computing their contrast against the map's
  halo, the grey by default),
  `units.js` (plugins.md, Where the units stand: each quantity's units,
  a tyre's pressure among them, kPa, bar or psi,
  the interface's own, kept with its preferences, aviation's by default,
  a field's value converted from its key's unit, the range rings'
  distances, Automatic following the view or a fixed step, and their
  colour, the interface's own too, and the casing, dark or light, that
  sets it apart over tiles, Where the rings' colour stands),
  `described.js` (the ISM sensors' described protocols, plugins.md, Where
  the described decoder stands, 9b: the setting's text read, the card's
  form read back into a description with the checks that a form tells
  at once, and the texts that a box, Save and Remove send) and
  `describedform.js` (the card's guided fields, a row per field of the
  frame, and the form read from them, which `pane.js` opens, draws again
  and sends),
  `categories.js` (the Bookmarks menu's categories: the
  list's sections, a category's box, the questions that moving bookmarks
  and removing a category ask, and a category's name's check),
  `suggestions.js` (the suggestion, plugins.md, Where the suggestion
  stands: the band plan's entries that name a plugin, the buttons under
  the frequency for the receiver shown, one per plugin within reach, on
  its entry nearest the VFO, a channel's by the width and rate that the
  plugins state gives (`channel`), on a known frequency or a range's
  centre, AIS's (`centreOf`), a plugin of several channels, FT8 and
  WSPR's, while one of its entries lies within the span, without a
  frequency, what a press sets, and ADS-B's card),
  `channels.js` (the band plan's channels and known
  frequencies: what the VFO is on, the Automatic step along a set's
  channels, what the band strip draws of them and what a press there lands
  on), `planlist.js` (the Bookmarks menu's band plan list: the view, or the
  filter across the plan, at most 200 rows), `rates.js` (what a mode needs of the sample rate),
  `modepanel.js` (the Mode and filter panel's Narrow, Normal and Wide widths),
  `veil.js` (the readout's backdrop: the shapes under its lines, dark and
  blurred over the spectrum blurred, scoping.md, 2026-12-07),
  `volume.js` (the volume at hand: the speaker's drag, wheel and arrow keys, a press on its gauge, and its gauge's text),
  `memorytour.js` (what the Bookmarks menu says of the memory scan's tour
  across several windows), `signalrows.js` (the Signals list's rows, one
  per channel),
  `view.js` (the view's limits up to the band plan's end, what lies beyond
  the receiver's reach, and what the view draws as it widens) and
  `correction.js` (the frequency correction's field), `drmstate.js`
  (DRM's chip beside the mode, its details, the station's label under the
  frequency and its text message at the head of the status line, the
  audio services that its card lists to choose among, and the
  demodulation state's `drm` decoded, with the channel that the VFO's
  filter follows, and the data that the station sends),
  `imagesview.js` (plugins.md, SSTV's tab: a plugin's images, the
  image being received filled from its rows, the image that the large
  view shows, the chosen one staying while another comes, the info
  line, the captions, the name that Download gives, Save's, the tuning
  indicator and the PNG files asked for through the stream, a few at a time, and the view
  that `pane.js` shows for a plugin whose views name `images`, Meteor-M's
  passes among them, each in the view chosen under it, the other views'
  PNG files asked for as one shows), `imagefiles.js` (plugins.md,
  Meteor-M's images over a slow link: the images' files by HTTP, the
  thumbnails first, then the image shown large alone, once, ended when the
  tab closes or shows another, `ImageFiles`, `wantedFiles`), `meteortab.js` (plugins.md,
  Meteor-M's tab: the plugins whose images are passes, `PASSES_PLUGINS`,
  the views' names, what the plugin does from its live fields, the info
  line for it or for a pass, the pass that the large view shows and its
  view, the button that brings back what the plugin does, the viewer's
  words while it shows no pass, the gallery's first item, a pass's
  caption and label; `imagesview.js` draws Image | Map at its head and
  the map, which `pane.js` gives with the pass laid on it, in place of
  the image or, over the whole window, beside it),
  `ft8tab.js` (plugins.md, Where FT8 and WSPR stands, pull request 4b:
  the line under the head, `#pane-slots`, each mode's slot of UTC, FT4's
  to the half second, with
  its share gone and the seconds left, the clock's offset, the median of
  each station's latest `dt_s` as the plugin's, amber beyond 2 s, or what
  to do while none of its frequencies lies within the span, more do than
  it decodes at once or nothing was decoded for five minutes, and its
  band hopping, where the receiver is and goes next, a band skipped in
  amber, or that it needs a reserved receiver (`hopText`); the
  frequencies it decodes, for the head; and the map's legend, the bands
  heard and the modes, which `mapview.js`'s `setLegend` draws),
  `loratab.js` (plugins.md, Where LoRa stands, pull request 4b: the line
  under the head, in `#pane-slots` too, the channels it decodes within
  the span, by format, how many it leaves out and the sample rate that
  they need, or that none lies there (`channelsLine`); its
  table, one set of columns for every format (`loraRow`,
  `loraColumns`), which `pane.js` draws in one piece, a heading's row
  before each format; an entity's card, its format then all its fields
  (`loraDetails`); each journal line's format and sender (`lineHead`);
  and the map's legend, a colour per format),
  `navtextab.js` (plugins.md, Where NAVTEX stands, pull request 4: the
  line under the head, the frequencies decoded and those outside the span
  (`frequenciesLine`); its table, one set of columns for every type
  (`navtexRow`), drawn as LoRa's, the latest first; the stations that the
  map draws in place of the entities, a mast each, made from the messages
  (`navtexStations`, `stationKey`), one of which picks out its messages'
  rows; a message's card, its text with the characters lost apart
  (`navtexDetails`, `lostParts`); and each journal line's frequency,
  identity and station (`navtexHead`)),
  `acarstab.js` (plugins.md, ACARS's tab: the line under the head, the
  channels decoded, those left out beyond six at once and those outside
  the span (`acarsChannelsLine`, `plugins.js`' `decodedLine`, NAVTEX's
  too); its messages in the order
  that they were sent (`latestSent`), each with its aircraft, its type and
  what a report of a flight's times or of its position says, or a
  controller or a pilot, a phrase each, its text in
  parts, what never came apart (`acarsLine`); its table, a row per
  aircraft, the latest first, what its latest message reports in words
  (`acarsRow`, `latestReport`); an aircraft's card, its
  flight's route and times, its position, its ICAO address and the link of
  its channel among it (`acarsDetails`); and
  the map's foot (`acarsFlight`)),
  `faxtab.js` (plugins.md, The fax's tab: the line under the head, the
  station and what is heard (`stationLine`); a chart's info line
  (`chartInfo`); a chart drawn as corrected by hand, pixel for pixel as
  the engine's `fax.corrected` (`corrected`), and Straighten's value;
  its stations as the settings group them (`stationGroups`) and the one
  near the VFO, for the suggestion (`stationNear`); `imagesview.js` draws
  its Adjust strip and Fit | Full size),
  `journaline.js` (DRM's Journaline pages: the `drm_page` message
  decoded, the path through the pages and what the pane's DRM tab
  shows, which `pane.js` draws beside the plugins' tabs, appearing as
  the pages come, never opening by itself), `slideshow.js` (DRM's
  slideshow: the `drm_slide` message decoded, its bytes checked as JPEG
  or PNG by their first bytes, the DRM tab's views, Pages and
  Slideshow, and a saved image's name, the time and frequency as the
  recordings', never the station's; `pane.js` shows it from an object
  URL of that type, revoked at the next image and when the tab goes,
  which the Content-Security-Policy's `img-src 'self' blob:` alone
  allows, `blob:` in no other directive (`tests/test_server.py` pins
  the whole policy), and Save downloads it), `calibration.js`
  (the Calibrate dialog: the calibration on the stations, its stations'
  table, its proposal and why none; the correction from a carrier
  measured and its true frequency, with its derivation, the driver's
  check and what the dialog shows), `devices.js` (the Receivers menu's SoapySDR devices:
  the list, under the names given, Search again and the arguments field, this computer's alone
  for the last two, and when the first search is asked) and `advanced.js`
  (a SoapySDR device's antenna sockets and Advanced section: a slider per
  gain stage and its settings, the device's texts set as text) carry JSDoc
  types; `main.js`
  still holds the mockup's code under `// @ts-nocheck` and gets types as it
  is rewritten. `tests/test_deepzoom.py` runs `deepzoom.js` and
  `history.js` in Node, `tests/test_devices.py` `devices.js` and the
  devices state's decoding, `tests/test_rtldevices_list.py`
  `rtldevices.js` and the RTL-SDR receivers message's decoding,
  `tests/test_radios.py` `radios.js` and the radios message's decoding,
  `tests/test_reservation.py` `reservation.js` and the hello's plugins'
  decoding,
  `tests/test_plugins_view.py` `plugins.js` and the plugins state's and
  results' decoding, `tests/test_suggestions.py` `suggestions.js` on the
  shipped band plans and plugins,
  `tests/test_transmitsettings.py` `transmitsettings.js`'s bands against the engine's,
  `tests/test_voice_interface.py` `voicecapture.js` against a stand-in
  for the browser's media devices, `voice.js`' line against
  `voice.planned` and the hello's `voice` decoding,
  `tests/test_described_view.py` `described.js`, its descriptions kept
  as they are by the engine's checks and its choices the engine's,
  `tests/test_categories.py` `categories.js`
  and the bookmarks message's decoding, `tests/test_memorytour.py` `memorytour.js`, `tests/test_signalrows.py` `signalrows.js`,
  `tests/test_modepanel.py` `modepanel.js`, `tests/test_veil.py` `veil.js`, `tests/test_volume.py` `volume.js`,
  `tests/test_wfscale.py` `wfscale.js` and `history.js`'s lines and rescale,
  `tests/test_overview.py` `overview.js`,
  `tests/test_map.py` `map.js`, on lines that `tools/build_map.py`
  encodes and on the shipped ones, and the online tiles in view, an
  image laid on the map, and stream.js's decoding of the map tiles
  message,
  `tests/test_units.py` `units.js`, Decode's Units part's choices and
  the rings' colours' contrast against their casing,
  `tests/test_mapsettings.py` `mapsettings.js`'s `map.ID` texts,
  `tests/test_satellitetab.py` `satellitetab.js` and the follow state's,
  satellites message's and import's decoding, in UTC,
  `tests/test_satelliteviews.py` `satelliteviews.js`, in UTC,
  `tests/test_satelliteform.py` `satelliteform.js`'s checks against the
  engine's, `tests/test_lorakeys_view.py` `lorakeys.js`, the engine taking
  what it sends, and the LoRa keys message's decoding, `tests/test_schedule_view.py` `schedule.js`, the schedule
  message's and the radios' pass's decoding, the engine's message
  included, in UTC,
  `tests/test_shapes.py` `shapes.js` and the shapes that ADS-B names,
  `tests/test_calibration_dialog.py` `calibration.js`'s calibration on
  the stations and the calibration state's decoding, `tests/test_advanced.py` `advanced.js`,
  the antenna power's warning and the device's fields' decoding, and
  `tests/test_audio.py` `audio-worklet.js`'s losses, `tests/test_drmstate.py`
  `drmstate.js` and the demodulation state's `drm` as stream.js decodes it,
  `tests/test_journaline_view.py` `journaline.js` on the engine's pages,
  `tests/test_slideshow_view.py` `slideshow.js` on the engine's answers,
  `tests/test_imagesview.py` `imagesview.js`, its names against the engine's,
  `tests/test_imagefiles.py` `imagefiles.js`, on stand-in downloads,
  `tests/test_meteortab.py` `meteortab.js`, in UTC, its views' names against the
  engine's, `tests/test_ft8tab.py` `ft8tab.js`, in UTC, its constants against
  the plugin's, `tests/test_loratab.py` `loratab.js`, its constants against
  the engine's, `tests/test_navtextab.py` `navtextab.js` and `tests/test_acarstab.py` `acarstab.js` likewise,
  `tests/test_faxtab.py` `faxtab.js`, its corrected chart against the engine's, skipped where Node is missing. `tests/test_style.py` computes the contrast of
  style.css's colour tokens on the grounds that they sit on, checks that
  the rules of style.css and pair.css take their colours from the tokens
  alone, through `var()`, or at another opacity through `rgba()` of a
  token's `-rgb` twin, which must repeat the token's channels, the
  dialogs' `::backdrop` excepted, that no other file of `web/` writes a
  colour out, or names one where a colour goes, but `palette.js` and the
  files whose colours are data, which it lists with their reasons
  (`DATA_COLOURS`), that no file uses `color-mix()`, that nothing but the
  tokens and `palette.js` names a font, that no file holds an emoji or a
  character drawn as an icon, its escapes and character references read,
  and the pages' theme colours, and, in Node, that `palette.js` repeats
  the screens' tokens and the font; `ReadersTest` tries its readers on
  samples.
  `bandplan-europe.json`, `bandplan-france.json`,
  `bandplan-americas.json` and `bandplan-asia-pacific.json` are the band
  plans' data, Europe's, France's, Europe's changed where France's
  national table differs, the Americas', ITU Region 2's, and
  Asia-Pacific's, ITU Region 3's ([docs/design/band-plan.md](docs/design/band-plan.md)).
  `map-lines.bin` and `map-places.json` are the map's data, Natural
  Earth's, public domain, which `tools/build_map.py` writes: never edit
  them by hand; `packaging/copyright` names them, and the server serves
  `.bin` files as `application/octet-stream`. `navtex-stations.json` is
  the NAVTEX stations' list, an entry a line, the facts of the IMO's
  GMDSS.1/Circ.22, Annex 7, whose date it gives; a newer edition replaces
  it whole (`tests/test_navtex_plugin.py` checks it). `fax-stations.json`
  is the weather fax's stations' list, an entry a line, the facts of the
  United States' National Weather Service's list, whose date it gives,
  each saying whether its frequencies are the signal's middle or a
  receiver's dial (`tests/test_fax_plugin.py`).
  `pair.html`, `pair.css` and `pair.js` (typed) are the pairing page that
  remote access serves to a device that is not paired, with `style.css`
  and the icons. `favicon.svg` and `apple-touch-icon.png` (the iPhone's
  Home Screen) are the icons, and `pair.html` inlines the logo in the
  text's colour: `packaging/identity.py` draws them. The interface names
  Radiolack in its title only, and keeps its settings in one menu
  (scoping.md, 2026-11-15), whose last entry, About, shows the version
  that runs, the updates, the links to GitHub and the legal notice:
  README.md repeats the notice word for word, which
  `tests/test_legal_notice.py` checks (scoping.md, 2026-11-16).
- `drm/`: `radiolack_drm.c`, the C source of radiolack-drm's library, the
  DRM decoder's compiled component (later-milestones.md, section 6), the
  Viterbi decoder alone (`radiolack_drm_viterbi`, a block's metrics and
  each step's puncturing mask in, its bits out); its
  `RADIOLACK_DRM_ABI` rises with every change that an older Radiolack would
  call wrongly, with `drmlib.ABI`.
- `packaging/`: `build_deb.py` (Debian package, built with dpkg-deb from the
  Python package as it is; it recommends rtl-sdr alone and suggests
  radiolack-drm, and SoapySDR's Python module and the drivers' modules under the names the
  four supported systems all give them, `SUGGESTS`, which the tests pin:
  read the four systems' indexes again before changing them, and never
  recommend them, as libsoapysdr recommends every SoapySDR module
  (scoping.md, 2026-11-18); reproducible: every file carries the last
  commit's date, or SOURCE_DATE_EPOCH, and dpkg-deb's own settings in the
  environment change nothing), `build_drm_deb.py` (radiolack-drm, for
  amd64 and arm64: the library, depending on the radiolack of the same
  version and on libfaad2; a release's build runs in Debian 12's image named by its digest,
  `IMAGE`, with Debian's archive on that image's date, `SNAPSHOT`, from
  snapshot.debian.org, arm64 cross-compiled there, through Podman or
  Docker (`--container`); change both together; without a container, this
  computer's compilers build its own architecture, whose bytes differ from a
  release's; the tests run no container: a stand-in for Podman),
  `radiolack.1` (manual page, whose
  version and date the build fills in; the tests check that it documents
  every option of `cli.build_parser()` and no other), `smoke_test.py`
  (checks a Radiolack from the outside: listening on 127.0.0.1 only, Host
  and Origin refusals, interface files and Content-Security-Policy, stream,
  update check, remote access off at start, stop on SIGTERM; `--window`
  checks that the window's toolkit loads, `--check-updates` that the update
  check reaches the APT repository, `--remote` that remote access turns on
  on the computer's private addresses, refuses plain HTTP, other hosts and
  unpaired devices, pairs one and turns off, then that Radiolack started
  with `--remote` prints addresses, a fingerprint and a code that work;
  run it only where its network is the check's own),
  `release.py` (tags a release on `main` and starts the next development
  version), `apt_repository.py` (builds and signs the APT repository: it
  checks the repository's signature with gpgv, then signs only what the key
  signed before and the packages it is given; radiolack for `all` and
  radiolack-drm for amd64 and arm64, an index for each, empty while it
  lists nothing, a repository signed before radiolack-drm, with the index
  of `all` alone, read too), `publish_apt.py` (publishes a
  release in the APT repository on the `gh-pages` branch, which GitHub Pages
  serves: it rebuilds the release's packages, those that its SHA256SUMS
  lists, from its tag, radiolack-drm in its container through Podman
  (`CONTAINER`, which the tests set to `none`), and compares them with
  GitHub's, signs through `apt_repository.py`, checks the signatures with
  the package's key and pushes once the owner agrees), `throwaway_key.py`
  (package.yml's key for its test APT repository, Ed25519 like the
  owner's: a key whose self-signature has an MPI with a leading zero
  byte, which Ubuntu 24.04's GnuPG writes about once in 128 keys and
  Debian 13's sqv refuses, deleted and made again; `tests/test_throwaway_key.py`),
  `radiolack.sources`
  and `radiolack-archive-keyring.gpg` (the APT source and the owner's public
  key, which the package installs as conffiles in /etc/apt; README.md gives
  the key's fingerprint, which the tests check; the source names
  `all amd64 arm64`, which a release of its own brought: an installation
  finds radiolack-drm once it runs it), `radiolack.service` (the
  systemd service, under a dynamic user in systemd's sandbox, which the
  package installs in /usr/lib/systemd/system and never enables or starts;
  `build_deb.py` writes the maintainer scripts that debhelper would, and
  the tests pin the unit's sandbox), `radiolack.desktop` (menu
  entry), `radiolack.svg` (icon), `identity.py` (draws the logo and the
  icons, run by hand: the name's outlines come from the font Saira
  Italic, kept out of the repository; no font ships or loads) and
  `copyright` (the package's licence notice). The window's program name,
  `window.PROGRAM`, matches the menu entry's and the icon's names: change
  them together.
- `docs/identity/`: README.md's logo, for GitHub's light and dark themes,
  and the social preview, which the owner uploads in GitHub's settings.
- `docs/design/protocol.md`: the stream between engine and interface. Change
  it with the engine, the server and `stream.js`, and raise the protocol
  version for any incompatible change.
- `tests/`: unittest tests without hardware; pytest runs them too.
  `test_browser.py` drives the interface in headless browsers, on request.
  `tests/__init__.py` points `XDG_CONFIG_HOME`, `XDG_DATA_HOME` (the
  recordings) and `XDG_CACHE_HOME` (the map tiles) at a temporary folder
  for the whole run, and `GNUPGHOME` at
  an empty GnuPG home in it, which the
  programs the tests start inherit; those that import the package too keep
  it rather than make their own, and the run removes it at its end. It
  also lets `import SoapySDR` find the stand-in alone
  (`tests.fakes.stand_in_soapysdr`), the real module being missing for
  the tests even where it is installed. `tests.fakes.captured_log` tells
  what is logged meanwhile and what the problem reports leave out of it,
  and `watch_report`, called first in a `setUp`, fails a test whose
  problem report would tell of a satellite's pass. `tests/test_soapy.py` tests the
  SoapySDR source against the stand-in, whose `hackrf_one`, `rspdx_r2`
  and `rtl_sdr` declare devices shaped as their modules declare them, and
  whose `events` log the order of settings written and closes.
  The fake rtl_tcp's optional tuner error takes `radiolack.r82xx`'s
  computations, as `tools/measure_pll.py` does; the fake rtl_tcp
  program's `references` device serves a carrier on every
  standard-frequency station through a crystal that is off, for the
  automatic calibration (`tests/test_calibration.py`), and its `numbered`
  device gives samples that count up (`fakes.sample_numbers`), by which
  `tests/test_lost_samples.py` checks what `Block.lost_s` tells, from the
  receiver to the decoder, a radio's process held up included.
  `tests/test_plugin_images.py` downloads a plugin's images from the
  server: the route's refusals, the turns, a client that stalls or
  leaves, an image that goes meanwhile.
  `tests/test_channel_rates.py` checks every shipped plugin's channels at
  every rate that a receiver may give.
  `tests/mode_s_modulator.py` makes Mode S frames of fictitious aircraft
  as a receiver's samples, each pulse averaged over each sample, and a
  busy sky of them, importing NumPy alone so that
  `tools/measure_plugins.py` loads it from its file; its parity is
  computed bit after bit, apart from the decoder's tables, which
  `tests/test_mode_s.py` tests against it; it also writes ADS-B's
  messages apart from the plugin, the longitude zones from their
  formula, surface positions with the movement quantized from DO-260B's
  table, and flies fictitious aircraft (`Flight`, `Traffic`), in the air
  or on the `ground`, far out at sea, which `tests/test_adsb.py` decodes and the fake rtl_tcp program's
  `adsb` device serves at 1090 MHz, through `FakeRtlTcp`'s `sky`, while
  its band holds it (`tests/test_radioproc.py` runs `--decode`'s path on
  it). `tests/afsk_modulator.py` makes APRS's packets of fictitious
  stations, call signs under the Q prefix and positions far out at sea,
  importing NumPy alone, as the measure loads it from its file: the FCS
  bit after bit, apart from `ax25`'s table, AX.25's addresses, HDLC's
  bits, NRZI, AFSK with the space tone's twist, FM of 3 kHz' deviation
  at a carrier offset and a C/N in 12.5 kHz, over white noise
  (`Scene`, `traffic`); `tests/test_ax25.py` and `tests/test_afsk.py`
  test the blocks against it. It also writes APRS's information fields
  apart from the plugin, uncompressed, compressed, Mic-E and weather,
  and a few stations' packets (`stations`), which `tests/test_aprs.py`
  decodes and the fake rtl_tcp program's `aprs` device serves at
  144.800 MHz, one every 0.8 s (`Beacons`, through `FakeRtlTcp`'s
  `sky`). `tests/sstv_modulator.py` makes SSTV's images of test
  pictures with fictitious call signs, importing NumPy alone, as the
  measure loads it from its file: each mode's lines laid out as tones
  from the published timing, apart from the decoder's table, BT.601's
  YCbCr from its weights, the VIS of 8 or 16 bits, the FSK ID in
  either bit order, the clock and the tuning off, as SSB's audio
  over noise in 3 kHz or as FM of 3 kHz' deviation at a C/N in 12.5 kHz
  (`Scene`, `traffic`), an image and its FSK ID sent round and round
  in FM (`Pictures`), which the fake rtl_tcp program's `sstv` device
  serves at 145.800 MHz, Robot 36 unless `FAKE_RTL_TCP_SSTV_MODE` names
  another, and the checks of an image received against the
  picture sent, as a receiver should show it (`expected`: grey in the
  black-and-white modes, each row pair's mean in Robot 24): its rows'
  shifts, its slant, its colours' error and their cast;
  `tests/test_sstv_decoding.py` tests the blocks against it, and
  `tests/test_sstv.py` the plugin and the PNG files.
  `tests/ism_modulator.py` makes the ISM sensors' transmissions of
  fictitious sensors, importing NumPy alone, as the measure loads it
  from its file: each protocol's frame written from its source, apart
  from the decoder, its CRCs bit after bit, its identifier and values
  as drawn (`Sent`), OOK as runs and FSK as chips at a carrier offset
  and a C/N in the channel's width (`Transmission`), over white noise
  block after block (`Scene`), and the measure's scenes: each coding
  alone, two at once at different frequencies and a busy channel
  (`alone`, `pairs`, `busy`), the ported weather sensors' frames beside
  the measure's codings (`WEATHER_CODINGS`, `WEATHER_WRITERS`, and pull
  request 3c's `WH1080` and `FSK_WEATHER_CODINGS`, `FSK_WEATHER_WRITERS`,
  the FSK ones as NRZ chips at a deviation drawn from 20 to 50 kHz, as
  their files give none), their CRC-4, digests, parities and sums bit
  after bit, pull request 5's remotes, PT2262's code words and an
  HCS301's, its hopping code drawn at random (`REMOTE_CODINGS`,
  `REMOTE_WRITERS`), pull request 6's tyres, Manchester and
  differential Manchester chips from their files' descriptions, their
  checks bit after bit, Schrader's by on-off keying (`TYRE_CODINGS`,
  `TYRE_WRITERS`, `TYRE_RUN_WRITERS`), pull request 7a's meters,
  Wireless M-Bus's T1, C1 and S1 with a short header in the clear, a
  radio adapter's long one or one encrypted by security mode 5, as OMS's
  volume 2 lays them out (`MBUS_CODINGS`, `METER_WRITERS`,
  `wmbus_frame`), and pull request 7b's C1 in format B (`format_b`) and
  a frame in the clear's data records by the meter's type, coded as
  m_bus.c's comments describe them (`meter_records`), and three fictitious
  probes sending in turn, one frame a second, or the transmitters of
  the codings given (`Probes`, `PROBES`), which the fake rtl_tcp
  program's `ism` device serves at 433.92 MHz, and a fictitious tracker
  that a described protocol reads, at sea (`TRACKER`, `tracker`), which
  its `ism-tracker` device serves every 2 s, never rtl_433's
  samples, tables or outputs; `tests/test_pulses.py` tests the chain
  against it, `tests/test_ism_protocols.py` each protocol's fields and
  refusals, the weather sensors among all the plugin's protocols,
  `tests/test_ism_described.py` the described protocols' checks and
  frames written from their descriptions, and `tests/test_ism.py` the plugin on its channel
  (`tests/test_radioproc.py` runs `--decode`'s path on the device).
  `tests/satellite_sky.py` places a fictitious satellite's
  circular orbit, found by Newton's method through SGP4, so that its
  pass is highest over a fictitious position at sea at a given time
  (`overhead`), writes its elements as CelesTrak's JSON (`omm`) and
  makes its NFM downlink, off by its Doppler at the wall clock's time
  (`Downlink`), which `tests/test_satellites_plugin.py` follows and the
  fake rtl_tcp program's `satellite` device serves at 145.880 MHz, its
  pass highest when `FAKE_RTL_TCP_SATELLITE_S` says, two minutes after
  its start otherwise. `tests/ais_modulator.py` makes AIS's messages
  of fictitious vessels, MID 200, which no country has, names and call
  signs of their own and positions far out at sea, importing NumPy
  alone, as the measure loads it from its file, written from ITU-R
  M.1371-6 apart from the decoder and from AIS-catcher: class A and B
  positions and static data, the FCS bit after bit, HDLC's stuffing,
  NRZI, GMSK of BT 0.4 at 9600 bauds with the clock up to 50 ppm off,
  on AIS 1 and AIS 2 at a carrier offset up to 1 kHz and a C/N in
  25 kHz, over white noise (`Transmission`, `Scene`), and the measure's
  scenes: messages alone on both channels at once, a busy scene in
  free slots drawn at random, and noise alone (`alone`, `busy`,
  `quiet`); `tests/test_gmsk.py` and `tests/test_ais_link.py` test the
  blocks against it, and `tests/test_aivdm.py` reads `aivdm`'s
  sentences of its messages back by their six-bit table and checksum,
  apart from the writer. It also writes messages 4, 9, 11, 14, 19, 21, 24
  and 27, the dimensions from Figure 38, the meteorological and
  hydrographic data from SN.1/Circ.289, its fields' codes given
  (`weather`), and the circular's other broadcasts from its tables,
  message 8 carrying an application (`application`): FI 24, 17, 19, 21
  in both variants and 29 (`extended_static`, `vts_targets`,
  `traffic_signal`, `ship_weather`, `wmo_weather`,
  `text_description`), and FI 22, 27 and 26 (`area_notice` with its
  sub-areas, `circle`, `rectangle`, `sector`, `chain` and
  `associated_text`, `route`, `environmental` with `sensor_report`,
  `site_location` and `station_id`), FI 0, 11, 16 and 25
  (`text_telegram`, `legacy_weather`, `vts_targets`' `fi`,
  `dangerous_cargo`), which
  `tests/test_ais_applications.py` reads, Inland AIS's from ES-RIS and
  gpsd's page (`inland_static`, `inland_persons`, `isrs_bits`,
  `bridge_clearance`, `water_levels`, `signal_station`, `isrs_text`,
  `signal_status`, `emma_warning`, `convoy`, `control_message`,
  `geographic_notice` with `inland_circle`, `inland_rectangle`,
  `inland_sector`, `inland_chain` and `inland_text`), with places under the country code
  ZZ, which `tests/test_ais_inland.py` reads, the regional ones from
  IALA's collection (`seaway`, `seaway_weather`, `seaway_wind`,
  `seaway_level`, `seaway_flow`, `lockage_order`, `lock_times`,
  `seaway_version`, `aton_monitoring`, and the US Coast Guard's and
  Denmark's, `uscg_notice`, `linked_text`, `uscg_site_location`,
  `uscg_sensor_report`, `uscg_environmental`, `waterway_place`,
  `waterway_vessels`, `waterway_vessel_name`, `lock_status` and
  `intended_route`), which
  `tests/test_ais_regional.py` reads, and five stations' messages,
  the base station's area notice among them, a circle of 3 km
  (`fleet`), which `tests/test_ais_messages.py` reads,
  `tests/test_ais.py` decodes through the plugin and the fake rtl_tcp
  program's `ais` device serves around 162.000 MHz, one every 0.4 s
  (`Fleet`, through `FakeRtlTcp`'s `sky`; `tests/test_radioproc.py`
  runs the plugin on it); `tests/test_ais_robustness.py` reads the area
  notices' shapes at the poles, and random data of every message and
  application from a fixed seed, as the core checks them. `tests/pocsag_modulator.py` makes POCSAG's
  pages to fictitious addresses, numeric, alphanumeric and tone-only,
  importing NumPy alone, as the measure loads it from its file,
  written from ITU-R M.584-2 and M.539-3 apart from the decoder: the
  check bits from a shift register, the parity, each address codeword
  in its frame, idle codewords between and after, the preamble and the
  batches, 2-FSK of ±4.5 kHz, NRZ, a binary 1 a negative shift or the
  opposite, at a carrier offset up to 2.5 kHz and a clock up to 50 ppm
  off, its phase computed at each sample's time, at a C/N in 12.5 kHz
  over white noise (`Transmission`, `Scene`), and the measure's
  scenes: pages at each C/N and rate one transmission after another, a
  busy channel and noise alone (`alone`, `busy`, `quiet`), and four
  pages at the three rates sent round and round (`Pagers`), which the
  fake rtl_tcp program's `pagers` device serves at 439.9875 MHz,
  taking turns with FLEX's (`tests.fakes.Turns`, each sky's round then
  the next's);
  `tests/test_pocsag.py` tests the blocks against it, and
  `tests/test_pagers.py` the plugin (`tests/test_radioproc.py` runs it
  on the device, on its channel and reserved). `tests/flex_modulator.py`
  makes FLEX's frames of fictitious capcodes' messages, alphanumeric,
  numeric, short, tone-only and binary, in fragments and to groups,
  importing NumPy alone, as the measure loads it from its file, written
  from ITU-R M.584-2's Annex 2, TI's SPRA193, McCulley's thesis and US
  patent 6,396,411 apart from the decoder: the check bits from a shift
  register, the words' checksums, the phases' words and interleaving,
  an idle block's reversals, the synchronisation with the rate words that the port gives
  (`RATE_WORDS`), the four modes' 2-FSK and 4-FSK of ±4.8 kHz and
  ±1.6 kHz, at a carrier offset up to 2.5 kHz and a clock up to 50 ppm
  off, at a C/N in 12.5 kHz over white noise (`Transmission`, `Scene`),
  and the measure's scenes (`alone`, `busy`, `quiet`), and six
  messages of every mode, a group's and one in two fragments among them,
  sent round and round (`Pagers`), which the fake rtl_tcp program's
  `pagers` device serves after POCSAG's; `tests/test_flex.py` tests the
  blocks against it, and `tests/test_pagers.py` the plugin's FLEX.
  `tests/lrpt_modulator.py` makes Meteor-M's LRPT passes of a test
  picture of fictitious land, sea and clouds, importing NumPy alone, as
  the measure loads it from its file, written from CGMS 04, CCSDS 131.0-B,
  732.0-B and 133.0-B and ITU-T T.81 apart from the decoder and from
  meteor_demod, with meteor_decode's facts where no document gives them:
  the three channels' strips compressed as MSU-MR's packets, the space
  packets, the units, Reed-Solomon in either basis, the randomiser and
  the convolutional code bit after bit, the differential coding, the 80k
  mode's interleaver and markers, OQPSK of a root-raised-cosine read from
  a table, at 72k or 80k, a pass's Doppler, a carrier offset and a clock
  off, at a C/N in 150 kHz over white noise (`Pass`), noise alone
  (`noise_samples`), and what a receiver should find: the frames and
  strips that a pass carries whole (`frames_carried`, `strips_carried`)
  and each strip as it should show (`expected_strip`);
  It also sends a pass round and round without its noise, at any rate
  and offset (`Broadcast`), which the fake rtl_tcp program's `meteor`
  device serves at 137.900 MHz, up when `tests/satellite_sky.py`'s
  orbit, as a weather satellite (`weather_entry`), is;
  `tests/test_lrpt.py` tests the blocks against it, the demodulator and
  a short pass into images included, `tests/test_meteor.py` the plugin,
  a pass placed included, `tests/test_swath.py` `swath` on SGP4's
  orbits of `tests/satellite_sky.py`, and `tests/test_radioproc.py` its
  pass recorded on the device, and the scheduler's pass given to a
  radio in its process.
  `tests/ft8_modulator.py` makes FT8's and WSPR's transmissions of
  fictitious stations, call signs under the Q prefix, a digit after it,
  and locators in fields of open sea (`SEA_FIELDS`), importing NumPy
  alone, as the measure loads it from its file, written from the QEX
  paper and G4JNT's description, apart from the
  decoders and from ft8_lib: FT8's messages packed by Table 1, the CRC
  by long division, the code's generator from its own copy of the
  parity-check matrix by Gaussian elimination, the tones and GFSK of BT
  2.0, and FT4's, its XOR sequence, ramp symbols, four Costas arrays
  and GFSK of BT 1.0 (`ft4_codeword`, `ft4_tones`, `ft4_audio`,
  `Ft4Station`); WSPR's two messages, lookup3 written again, the convolutional
  code bit after bit and the interleaver by bit reversal, four tones
  with a linear drift; laid over white noise at an SNR in 2,500 Hz as a
  slot's audio (`Station`, `Beacon`, `slot_audio`), and the measure's
  scenes (`ft8_stations`, `busy_slot`, `wspr_beacons`, `busy_wspr`,
  `ft4_stations`, `busy_ft4`); `tests/test_ft8.py`, `tests/test_ft4.py`,
  `tests/test_ft8_message.py` and
  `tests/test_wspr.py` test the blocks against it, and
  `tests/test_maidenhead.py` the locators. It also sends a band's FT8
  and FT4 stations in every slot of UTC and WSPR beacons every even minute, by
  the clock, at 6 m's dials (`Band`), which the fake rtl_tcp program's
  `ft8` device serves, its samples paced on the clock (`FakeRtlTcp`'s
  `paced`), and `tests/test_ft8_plugin.py` tests the plugin
  (`tests/test_radioproc.py` runs it on the device).
  `tests/lora_modulator.py` makes LoRa's frames of fictitious stations,
  call signs under the Q prefix and positions far out at sea, importing
  NumPy alone, as the measure loads it from its file, written from
  EPFL's report "Complete Reverse Engineering of LoRa PHY" (2019), apart
  from the decoder and from gr-lora_sdr: the header's checksum, the
  whitening from its register, the CRC by long division, the Hamming
  code and the interleaver, the chirps, their preamble and sync word at a
  carrier offset with the clock off by the same crystal, inverted or
  not, at an SNR in the bandwidth (`Transmission`), over white noise, on
  one channel or several (`Scene`), and the measure's scenes (`alone`,
  `busy`, `quiet`); `tests/test_lora_coding.py` and
  `tests/test_lora_phy.py` test the blocks against it. It also sends
  three fictitious stations' LoRa APRS packets and a frame of an unknown
  format round and round (`Band`), which the fake rtl_tcp program's
  `lora` device serves at 433.775 MHz, and `tests/test_lora.py` tests the
  plugin (`tests/test_radioproc.py` runs it on the device). It lays out
  Meshtastic's packets too, apart from the reader, of fictitious nodes
  under a made-up key and the published one (`mesh_packet`, `mesh`),
  which `tests/test_meshtastic.py` reads and the `lora-mesh` device
  serves at 433.875 MHz, and LoRaWAN's frames of fictitious devices, their
  MIC computed step by step from RFC 4493 (`wan_frame`,
  `wan_join_request`, `wan_join_accept`, `cmac`, `wan`, `wan_joined`),
  which `tests/test_lorawan.py` reads and the `lora-wan` and
  `lora-wan-join` devices serve at 868.1 MHz; lora-packet's published
  examples check both there (`PublishedTest`). `tests/test_lora_outputs.py`
  reads its journal's lines and its outputs back.
  `tests/navtex_modulator.py` makes NAVTEX's broadcasts of fictitious
  messages, positions far out at sea, importing NumPy alone, as the
  measure loads it from its file, written from ITU-R M.476-5 and M.625-4
  apart from the decoder: the signals as the recommendation prints them,
  their two positions, the phasing and idle signals, frequency-shift
  keying at a carrier offset with the clock off, at an SNR in 500 Hz over
  white noise (`Transmission`, `Scene`), and the measure's scenes
  (`alone`, `busy`, `quiet`); `tests/test_navtex.py` tests the blocks
  against it. It also sends four fictitious messages on 518 and 490 kHz
  round and round (`Broadcasts`), which the fake rtl_tcp program's
  `navtex` device serves, and `tests/test_navtex_plugin.py` tests the
  plugin (`tests/test_radioproc.py` runs it on the device, reserved).
  `tests/fax_modulator.py` makes weather charts of a weather that never
  was, importing NumPy alone, as the measure loads it from its file,
  written from WMO-No. 386 apart from the decoder: the drawing (`chart`),
  the tones, the phasing and the lines at every speed and index, a
  carrier offset and the clock off, at an SNR in 3 kHz over white noise,
  a carrier alone at rest (`Transmission`, `Scene`), and the measure's
  scenes (`framed`, `whole`, `joined`, `resting`, `quiet`);
  `tests/test_fax.py` tests the blocks against it. It also sends two
  short charts round and round (`Charts`), which the fake rtl_tcp
  program's `fax` device serves at 7.880 MHz, and
  `tests/test_fax_plugin.py` tests the plugin (`tests/test_radioproc.py`
  runs it on the device, reserved).
  `tests/acars_modulator.py` makes classic ACARS's blocks of fictitious
  aircraft, registrations under `QQ` and flights under `XX`, importing
  NumPy alone, as the measure loads it from its file, written from public
  descriptions apart from the decoder: the parity, the check from a shift
  register, the keyed audio of an AM carrier at an offset, a modulation
  depth and a clock off, at a C/N in 25 kHz over white noise
  (`Transmission`, `Scene`), and the measure's scenes (`alone`, `busy`,
  `quiet`); `tests/test_acars_link.py` tests the blocks against it. It
  writes ADS-C's reports too, positions far out at sea
  (`position_report`), which `tests/test_acars_adsc.py` reads, and CPDLC's
  messages, their bits laid out (`cpdlc`), which
  `tests/test_acars_cpdlc.py` reads. It
  also sends a few fictitious aircraft's messages on three channels round
  and round (`Traffic`), which the fake rtl_tcp program's `acars` device
  serves around 131.725 MHz, and `tests/test_acars.py` tests the plugin
  (`tests/test_radioproc.py` runs it on the device, reserved).
  `tests/vdl2_modulator.py` makes VDL Mode 2's bursts of fictitious
  aircraft's ACARS messages, their addresses in the block that ICAO keeps for
  temporary ones, importing NumPy alone, as the measure loads it from its
  file, written from ICAO's Annex 10 apart from the decoder: the frames'
  check and stuffing bit after bit, Reed-Solomon's octets by division, the
  interleaving, the header and the scrambling, D8PSK through the whole raised
  cosine at a carrier offset and with the clock off, at a C/N in 25 kHz over
  white noise (`Transmission`, `Scene`), and the measure's scenes (`alone`,
  `busy`, `quiet`); `tests/test_vdl2_link.py` tests the blocks against it.
  It also sends `tests/acars_modulator.py`'s messages (`carried`) on three
  channels round and round (`Traffic`), which the fake rtl_tcp program's
  `acars-vdl2` device serves around 136.925 MHz, and which
  `tests/test_radioproc.py` decodes on it, reserved.
  `tests/drm_modulator.py` is DRM's test
  transmitter, written apart from the decoder: robustness modes A to D
  at every occupancy that each takes (`Service.robustness`,
  `Service.occupancy`, `ROBUSTNESS`, `frame_map`), one
  audio service, random streams, the FAC, SDC and MSC coded bit after
  bit, and a channel with noise, frequency and clock offsets, an echo and
  samples lost (`Channel`), plus AM and OFDM without DRM's pilots, and its
  audio: the SDC's audio entity given (`AudioEntity`), the streams given
  (`source`), silent ER AAC frames written field by field, AAC super
  frames under equal or unequal protection, xHE-AAC super frames with
  delayed borders and the text message's pieces, and its data: a data
  application's SDC entity, a packet stream's packets, MSC data groups
  and Journaline's objects of made-up pages (`DataApplication`,
  `PacketStream`, `msc_data_group`, `jml_object`), which
  `tests/test_drm_data.py` reads back, and the slideshow's MOT objects
  in header mode with made-up PNG images (`mot_header`, `mot_object`,
  `png_image`), which `tests/test_drm_mot.py` reads back;
  `tests/test_drm.py` decodes it with `drm/radiolack_drm.c` compiled for
  the run, skipped without a C compiler, and `tests/test_drm_audio.py`
  its audio, with libfaad2 and FFmpeg 7.1 where installed, skipped
  without them, and `tests/test_drm_mode.py` the VFO's DRM mode, its
  resampler, pacer and thread, and the demodulator in DRM, skipped
  likewise. `tests/probe_plugins.py`
  declares plugins made for the tests, never shipped, one per input,
  one that a test holds back to fill its queue, one that reserves its
  receiver, and `LISTENING`, outside `NAMES`, whose setting chooses its
  channel or the VFO's audio in NFM, at a planned frequency, and
  `OUTPUTTING`, outside `NAMES` too, with two local outputs, which
  `tests/test_plugin_outputs.py` serves on port 0, never on the
  declared ports, reading them through real sockets on 127.0.0.1, and
  `IMAGING`, outside `NAMES` too, which gives small images, a row every
  0.1 s, which `tests/test_plugins_radio.py` sends and saves, and
  `LARGE`, outside `NAMES` too, whose one image weighs more than a
  message between processes may, which `tests/test_radioproc.py` crosses,
  `SELF_RECORDING`, outside `NAMES` too, which asks for its channel's
  recording itself and stops it, which `tests/test_plugin_recordings.py`
  runs, `NUMBERED`, outside `NAMES` too, which compares what it is told
  missing with its samples' own numbers, and `HOPPING`, outside `NAMES` too, whose reservation follows a
  clock that a test moves, which `tests/test_plugins_radio.py` hops,
  which `tests/test_plugins_core.py`, `tests/test_plugins_radio.py`,
  `tests/test_plugin_outputs.py` and `tests/test_radioproc.py` give an
  engine through its `plugins` parameter.
- `tools/`: development tools, run from a checkout and never installed:
  the Debian package and pip take `src/radiolack` alone.
  `measure_pll.py` (coverage-and-precision.md, pull requests 13 and 14a)
  measures how well a Radiolack already running on a receiver with an
  R820T or R828D labels its samples, through its stream on 127.0.0.1,
  moving only the centre frequency and the tuner's grid (`tuner_grid`,
  never saved), which it restores, and names the driver's computation to
  choose; `tests/test_measure_pll.py` runs it against the fake rtl_tcp.
  `measure_listening.py` (spike 8, later-milestones.md, section 2) times
  the engine's block processing on synthetic samples at 2.4 MS/s without
  the four listening tools, with each, with the fine spectrum and the
  blanker together, and with the four, all of them the package's: SAM as
  the VFO's mode, the notch and the blanker as its settings and the fine
  spectrum as the engine gives it a block, needing no receiver, with the
  scene's impulses or without them (`--without-impulses`);
  `tests/test_listening.py` runs the measure briefly, never reading its
  figures, `tests/test_sam.py` checks SAM, `tests/test_notch.py` the
  notch, `tests/test_blanker.py` the blanker and `tests/test_fine.py`
  the fine spectrum. Spike 7 (later-milestones.md, section 1, Any
  receiver): `measure_rates.py` times the engine's block processing, one
  NFM channel with audio and detection, and a SoapySDR source's intake
  (CS8, CS16 or CF32 into the buffer that drops the oldest, `NativeBuffer`,
  and to complex64) at 2.4 to 10 MS/s on synthetic samples, needing no
  receiver, back to back (the work, on which its rule decides) and then
  paced, the engine's blocks one every 1/30 s (what a system monitor shows
  on a processor that slows down between blocks, and the blocks that take
  longer than their period); `check_search.py` runs `SoapySDR.Device.enumerate` for each
  driver named under `unshare -rn`, with a preloaded library, compiled at
  each run, whose seccomp filter refuses and reports every socket but
  netlink's, whose stand-ins for librtlsdr's listing find no receiver,
  and whose stand-ins for the system log write its messages on the error
  output, counted, rather than through a socket;
  it refuses `rtlsdr` and a search without a driver; `measure_reader.py`
  opens a SoapySDR receiver, reads it from a thread into a `NativeBuffer`
  while the engine's processing takes its blocks, and reports the samples
  lost, leaving out timestamps that run at a constant multiple of the
  samples read, as the rtlsdr module's do: only when the owner asks for it
  in the current conversation, on the receiver the owner names.
  `tests/test_measure_rates.py` (the paced measure on a clock of its
  own, never waiting),
  `tests/test_check_search.py` (its trap, where `unshare -rn` and a C
  compiler work, never a search) and `tests/test_measure_reader.py` test
  them, the last against `tests/soapysdr/SoapySDR.py`, the stand-in for
  SoapySDR's Python module (`tests.fakes.stand_in_soapysdr`), which fails
  a test that asks it for a transmit direction, and whose wall clock a
  test may replace. `measure_radios.py` (spike 9, later-milestones.md,
  section 5) runs one to four engines in one Radiolack process, each
  reading a stand-in rtl_tcp at 2.4 MS/s from a process of its own, with
  a listener that plays its audio as the AudioWorklet does, for ten
  minutes, and reports Radiolack's processor time from /proc and whether
  the audio ran dry, needing no receiver; `tests/test_measure_radios.py`
  runs it briefly, never reading its figures. `measure_plugins.py`
  (spike 11, plugins.md) measures the plugins' decoders: by default
  ADS-B's decoding core, on a busy sky of the test modulator's Mode S
  frames at 2, 2.4 and 3.2 MS/s: the processor time back to back and
  paced, the frames found at each level over the noise, with and without
  one bit corrected, and any frame returned that was not sent; with
  `--plugin aprs`, APRS's spike (plugins.md, APRS, Its spike), on the
  AFSK test modulator's packets at C/N from 6 to 20 dB, on its channel,
  12.5 and 20 kHz wide, and through the NFM demodulator as the VFO's
  audio, squelch open and automatic: the processor time back to back,
  the channel's filter from 2.4 MS/s included, the packets found near
  the centre and 3.5 kHz off, any packet returned that was not sent, over
  an hour of noise alone too; with `--plugin sstv`, SSTV's spike
  (plugins.md, SSTV's spike), on the SSTV test modulator's images at S/N
  and C/N from 6 to 15 dB, as SSB's audio through the VFO's USB passband
  and through the NFM demodulator with the automatic squelch: the
  decoder's processor time back to back, the images found by VIS or by
  their pulses, with and without their VIS, any image started over an
  hour of noise alone, as SSB's audio and through NFM with the squelch
  open, and whole images of every mode at 20 dB with the clock 0.1% and
  the tuning 100 Hz off, their slant, colours' error and cast; with
  `--plugin ism`, the ISM sensors' spike (plugins.md, ISM's spike), on
  the protocols that `--protocols` chooses, `default` those ticked by
  default, `spike` the spike's five, `all` every one, and the ISM test
  modulator's frames of their codings at C/N from 6 to
  20 dB, on the sensors' channel, 250 kHz, and Wireless M-Bus's, 1 MHz:
  the processor time back to back on a busy channel of 20 transmissions
  a second, the channel's filter from 2.4 MS/s included, the frames found
  alone and two at once at different frequencies, and any frame returned
  that was not sent, over an hour of noise alone too; with `--plugin
  ais`, AIS's spike (plugins.md, AIS's spike), on the AIS test
  modulator's messages on both channels at once, at C/N from 6 to 20 dB
  in 25 kHz, with the FM discriminator, the coherent demodulation and
  both: the processor time back to back on a busy scene of 40 messages
  a second, the channel's filter from 2.4 MS/s included, the messages
  found alone at each C/N, the configuration that the rule keeps, and
  any message returned that was not sent, over an hour of noise alone
  too; with `--plugin pagers`, the pagers' spike (plugins.md, Pagers'
  spike), on the POCSAG test modulator's pages at 512, 1200 and 2400
  bauds in both polarities, at C/N from 6 to 20 dB in 12.5 kHz,
  through the core's channel filter, a codeword corrected of no bit, of
  one and of two at most: the processor time back to back on a busy
  channel, the channel's filter from 2.4 MS/s included, the pages found
  at each C/N and rate, the configuration that the rule keeps, and any
  page returned that was not sent, over an hour of noise alone too;
  with `--plugin flex`, FLEX's spike (plugins.md, FLEX in Pagers), on
  the FLEX test modulator's messages in its four modes, in both
  polarities, at C/N from 6 to 24 dB in 12.5 kHz, through Pagers'
  channel, a codeword corrected of no bit, of one and of two at most:
  the processor time back to back with POCSAG's receiver on a busy
  channel, the channel's filter from 2.4 MS/s included, the messages
  found at each C/N and mode, the configuration that the rule keeps,
  any message returned that was not sent, over an hour of noise
  alone too, and the pages that POCSAG's receiver returns on the same
  scenes, which send none; with `--plugin meteor`, Meteor-M's spike (plugins.md,
  Meteor-M's spike), on the LRPT test modulator's passes in the 72k and
  80k modes, at C/N from 2 to 10 dB in 150 kHz, around a pass's highest
  point with its Doppler and the clock 50 ppm off: the processor time of
  recording the channel through the core's filter from 2.4 MS/s and of
  decoding a 12-minute pass, the mode chosen first, the image's lines
  found at each C/N, the frames found and corrected, the tab's lock apart
  from the rules, and anything returned over an hour of noise alone in
  each mode, with and without the differential coding; with `--plugin
  ft8`, FT8 and WSPR's spike (plugins.md, FT8 and WSPR's spike), on the
  FT8 test modulator's stations and beacons, the clock 2 s off, at SNRs
  in 2,500 Hz from -24 to -12 dB in FT8 and -31 to -22 dB in WSPR: the
  processor time of a busy FT8 slot of 50 stations, of a busy WSPR two
  minutes of 20 beacons and of a band's channel from 2.4 MS/s, the
  messages found at each SNR, the SNR reported apart from the rules, and
  any message returned that was not sent, over an hour of noise alone in
  each mode too; with `--plugin ft4`, FT4's spike (plugins.md, FT4's
  spike), on the test modulator's FT4 stations, the clock 1 s off, at
  SNRs in 2,500 Hz from -17 to -10 dB: the processor time of a busy slot
  of 50 stations, the messages found at each SNR, and any message
  returned that was not sent, over an hour of noise alone too; with
  `--plugin lora`, LoRa's spike (plugins.md, LoRa's spike), on the test
  modulator's frames at SF 7 to 12, their senders 10 ppm off, from 1 dB
  under the SX1276 datasheet's limit to 2 dB above it: the processor
  time of one channel and of six from 2.4 MS/s, busy and quiet, the
  frames found at each SNR, and any frame returned that was not sent,
  over an hour of noise alone too; with `--plugin navtex`, NAVTEX's
  spike (plugins.md, NAVTEX's spike), on the test modulator's messages at
  SNRs in 500 Hz from -2 to 10 dB, their carriers up to 50 Hz and their
  clocks 30 ppm off: the processor time of four channels from 2.4 MS/s,
  the characters right, lost and wrong and the messages with their
  identity at each SNR, and any message returned that was not sent, over
  an hour of noise alone too; with `--plugin fax`, the weather fax's spike
  (plugins.md, The fax's spike), on the test modulator's charts at SNRs in
  3 kHz from 0 to 20 dB, their carriers up to 50 Hz and their clocks
  30 ppm off: the processor time of a chart from 2.4 MS/s, the charts
  started, framed and ended by their tones, the points right, the charts
  joined late kept, and any chart returned that was not sent, over an hour
  of noise alone and of a carrier at rest too; with `--plugin acars`,
  ACARS's spike (plugins.md, ACARS's spike), on the test modulator's
  blocks at C/N in 25 kHz from 2 to 16 dB, their carriers up to 1 kHz and
  their clocks up to 100 ppm off: the processor time of five busy channels
  from 2.4 MS/s, the blocks found at each C/N with no wrong bit put right,
  one and two at most, and any block returned that was not sent, over an
  hour of noise alone too; with `--plugin vdl2`, VDL Mode 2's spike
  (plugins.md, VDL Mode 2's spike), on the test modulator's messages at C/N
  in 25 kHz from 10 to 20 dB, their carriers up to 1 kHz and their clocks up
  to 50 ppm off: the processor time of six busy channels next to each other
  from 2.4 MS/s, the messages found at each C/N, and any message returned
  that was not sent, over an hour of noise alone too; needing no
  receiver; `tests/test_measure_plugins.py` runs the fifteen briefly,
  never reading their figures. `watch_plugin.py` (plugins.md, pull request 6) prints a
  plugin's entities, such as ADS-B's aircraft, APRS's stations, the
  ISM sensors, AIS's stations, the pagers' addresses, FT8 and
  WSPR's stations, LoRa's, NAVTEX's messages, or ACARS's aircraft, or its
  images, such as SSTV's, with the one being received, or Meteor-M's
  passes, with the one recorded or decoded, from a Radiolack that
  runs, through its stream on 127.0.0.1, reading only: it starts, stops
  and sets nothing, a list or an object as the number of its items, a text of
  several lines on one, and the satellite that the radio follows; `tests/test_watch_plugin.py`
  runs it against a Radiolack on the fake rtl_tcp's sky, its APRS
  packets, the fictitious satellite, SSTV's test pictures, the ISM
  probes, AIS's fictitious stations, the fictitious pagers, the
  fictitious FT8 and LoRa APRS stations, the fictitious weather
  satellite's pass and NAVTEX's fictitious messages. `build_map.py` (plugins.md, Where
  the map stands) writes `web/map-lines.bin` and `web/map-places.json`
  from four of Natural Earth's 1:10m GeoJSON layers, at the commit that
  `SOURCE_COMMIT` names, downloaded only on the owner's yes, the same
  layers giving the same files; `tests/test_build_map.py` builds small
  files of its own and checks the shipped ones. `measure_drm.py`
  (later-milestones.md, section 6) runs DRM's channel decoder on the
  owner's SigMF recordings for each number of iterations: the multiplex
  frames, the audio frames that `drm.audio` decodes among those sent, or
  why it cannot, and the processor time, which set
  `receiver.ITERATIONS`; `tests/test_measure_drm.py` runs
  it on the test transmitter's signal written as a recording, never
  reading its figures. Broadcasts are other people's works: never commit
  a recording or the labels it prints.

## Commands

- Tests: `python3 -m pytest` or `PYTHONPATH=src python3 -m unittest discover -s tests -t .`
- Type check of the interface: `npx --yes --package=typescript@7.0.2 -- tsc -p jsconfig.json`
  (needs Node.js).
- Browser tests: `RADIOLACK_BROWSER_TESTS=1 python3 -m unittest tests.test_browser -v`,
  with the `browser` extra (Playwright, pinned in pyproject.toml) and its
  browsers installed (README.md, Tests); `RADIOLACK_BROWSERS=firefox`
  (comma-separated) keeps them to some browsers.
- Run without installing: `PYTHONPATH=src python3 -m radiolack` (window) or
  `--ui none` (address only). The server reads `web/` at start: restart it
  to see a change there.
- Debian package: `python3 packaging/build_deb.py --maintainer "Name <address>"`
  writes `dist/radiolack_VERSION_all.deb` (needs dpkg-deb);
  `tests/test_packaging.py` builds one twice in a temporary folder, compares
  them and runs `packaging/smoke_test.py` on the package's files. On an
  installed package: `python3 packaging/smoke_test.py`. radiolack-drm:
  `python3 packaging/build_drm_deb.py --maintainer "Name <address>"` for this
  computer's architecture with its compilers (`tests/test_drm_package.py`),
  or `--container podman` as a release builds both architectures, which
  fetches Debian's image and tools: only when the owner asks; on an
  installed package, `python3 -m radiolack.drmlib`.
- Local checks that mirror CI, run before pushing when the change calls for
  them, where the tool is installed (none of them is required):
  - `.github/` changed: `actionlint` and `zizmor --offline .github/`, at the
    versions that `.github/workflows/workflows.yml` pins, actionlint with
    shellcheck installed, as CI's runner has it (without it, actionlint
    skips the run scripts).
  - `packaging/`, `pyproject.toml` or the files the package ships changed
    (its layout, its maintainer scripts, its service, its icons): build the
    package into a temporary folder (`build_deb.py --output DIR`), then
    `lintian --fail-on error,warning --display-info --info DIR/*.deb`, as
    package.yml does on Debian 13.
  - The interface (`web/`), the server or the stream changed: the browser
    tests of the area touched, at least on one browser, before CI runs the
    three (Several sessions at once, Faster changes).
  - After installing a release: `xvfb-run -a python3
    packaging/smoke_test.py --window` checks the installed package and its
    window's toolkit, never with `--remote` (remote access on the owner's
    network) nor `--check-updates` unless the owner asks (it reaches the
    APT repository).
  - Running the tests in parallel (pytest-xdist) was measured on a
    four-core laptop on 2026-12-09: slower than one process and two
    timing-bound tests failed; keep the suite in one process.
- Logo and icons: `python3 packaging/identity.py --font PATH`, with the font
  file that its docstring names, fontTools, Inkscape and ImageMagick;
  replace the inlined logo in `pair.html` with the one it prints.
  `tests/test_identity.py` checks that every copy agrees.
- PLL measure, only when the owner asks for it in the current
  conversation, against the Radiolack the owner started on the receiver:
  `python3 tools/measure_pll.py PORT [--output FILE]` (its `--help` says
  what to set first). It tunes that receiver.
- Sample rates' cost: `python3 tools/measure_rates.py [--runs N] [--seconds S]
  [--rates 2.4,4,...] [--output FILE]`, synthetic samples only; about ten
  minutes with its defaults, back to back then paced. Its paced figures
  depend on the processor's governor and the computer's other work.
- SoapySDR search: `python3 tools/check_search.py [DRIVER ...]`, the
  design's drivers by default. Run a SoapySDR search only through it,
  never without a driver nor for `rtlsdr`: a search without a driver runs
  SoapyRemote's, which asks avahi-daemon, through D-Bus, to search the
  network, even from a network namespace of its own.
- Reading thread, only when the owner asks for it in the current
  conversation, on the receiver the owner names: `python3
  tools/measure_reader.py ARGS [--rate MS/S] [--seconds S] [--output
  FILE]`. It opens and reads that receiver.
- Several radios' cost: `python3 tools/measure_radios.py [--radios N]
  [--seconds S] [--output FILE]`, synthetic samples only, Linux; ten
  minutes with its defaults. Two runs of `--radios 1` at once measure a
  process per radio.
- Listening tools' cost: `python3 tools/measure_listening.py [--runs N]
  [--seconds S] [--without-impulses] [--output FILE]`, synthetic samples only; about three
  minutes with its defaults. Figures depend on the computer's other work:
  compare configurations within one measure, not across measures.
- Plugins' cost: `python3 tools/measure_plugins.py [--runs N] [--seconds S]
  [--rates 2,2.4,3.2] [--frames-per-s F] [--seed N] [--output FILE]`,
  synthetic samples only; about four minutes with its defaults. Its paced
  figures depend on the processor's governor and the computer's other
  work, as `measure_rates.py`'s do. APRS's: `python3
  tools/measure_plugins.py --plugin aprs [--runs N] [--packets P]
  [--seconds S] [--noise-s S] [--seed N] [--output FILE]`; about
  ten minutes with its defaults. SSTV's: `python3
  tools/measure_plugins.py --plugin sstv [--runs N] [--images I]
  [--image-s S] [--noise-s S] [--seed N] [--output FILE]`; about
  thirty-five minutes with its defaults. ISM's: `python3
  tools/measure_plugins.py --plugin ism [--protocols default|spike|all]
  [--runs N] [--frames F] [--pairs P] [--seconds S] [--noise-s S]
  [--seed N] [--output FILE]`; about fifteen minutes with
  `--protocols spike`, longer with its defaults, the shipped protocols'
  codings sending about three times as much. AIS's: `python3
  tools/measure_plugins.py --plugin ais [--runs N] [--messages M]
  [--seconds S] [--noise-s S] [--seed N] [--output FILE]`; about
  six minutes with its defaults. The pagers': `python3
  tools/measure_plugins.py --plugin pagers [--runs N] [--pages P]
  [--seconds S] [--noise-s S] [--seed N] [--output FILE]`; about
  ten minutes with its defaults. FLEX's: `python3
  tools/measure_plugins.py --plugin flex [--runs N] [--messages M]
  [--seconds S] [--noise-s S] [--seed N] [--output FILE]`; about
  eleven minutes with its defaults. Meteor-M's: `python3
  tools/measure_plugins.py --plugin meteor [--runs N] [--seconds S]
  [--noise-s S] [--seed N] [--output FILE]`; about two and a half hours
  with its defaults, the hour of noise alone in each mode more than half
  of it. FT8 and WSPR's: `python3 tools/measure_plugins.py --plugin ft8
  [--runs N] [--slots N] [--seconds S] [--noise-s S] [--seed N]
  [--output FILE]`; about seven minutes with its defaults. FT4's:
  `python3 tools/measure_plugins.py --plugin ft4 [--runs N] [--slots N]
  [--noise-s S] [--seed N] [--output FILE]`; about four minutes with
  its defaults. LoRa's: `python3 tools/measure_plugins.py --plugin lora
  [--runs N] [--frames F] [--seconds S] [--noise-s S] [--seed N]
  [--output FILE]`; about fourteen minutes with its defaults. NAVTEX's:
  `python3 tools/measure_plugins.py --plugin navtex [--runs N]
  [--messages M] [--seconds S] [--noise-s S] [--seed N] [--output FILE]`;
  about four minutes with its defaults. The weather fax's: `python3
  tools/measure_plugins.py --plugin fax [--runs N] [--charts C]
  [--seconds S] [--noise-s S] [--seed N] [--output FILE]`; about four
  minutes with its defaults. ACARS's: `python3
  tools/measure_plugins.py --plugin acars [--runs N] [--messages M]
  [--seconds S] [--noise-s S] [--seed N] [--output FILE]`; about six
  minutes with its defaults. VDL Mode 2's: `python3
  tools/measure_plugins.py --plugin vdl2 [--runs N] [--messages M]
  [--seconds S] [--noise-s S] [--seed N] [--output FILE]`; about twelve
  minutes with its defaults.
- DRM's decoder on recordings: `python3 tools/measure_drm.py RECORDING ...
  [--frequency HZ] [--iterations 0,1,2] [--seconds S] [--output FILE]`,
  with radiolack-drm's library or `RADIOLACK_DRM_LIBRARY`; recordings stay
  out of the repository.
- The map's files: `python3 tools/build_map.py FOLDER [--output DIR]`, with
  the four Natural Earth GeoJSON files that its docstring names in
  `FOLDER`, downloaded only on the owner's yes; it writes into
  `src/radiolack/web/` by default, in about five seconds.
- A plugin's results in a terminal: `python3 tools/watch_plugin.py PORT
  PLUGIN [--radio ID] [--seconds S] [--clear|--no-clear]`, against a
  Radiolack that runs; it reads only, the plugin started by `--decode` or
  an interface.
- Release, only when the owner asks: `python3 packaging/release.py X.Y.Z` on
  a `main` without changes and at the commit of `origin/main`. It commits
  the version, tags it `vX.Y.Z` and commits the next `.dev0`; it pushes
  nothing. `tests/test_release.py` runs it in temporary repositories.
  Pushing a `vX.Y.Z` tag publishes a release on GitHub
  (`.github/workflows/release.yml`): never push one unless the owner asks
  for that push. That workflow runs on the tag's push alone: if no run
  appears, check GitHub's status, and if the push was lost, never delete
  or push the tag again, but release the next patch version, on the
  owner's yes (scoping.md, 2026-12-08: `v0.37.0` has no release).
- APT repository: `python3 packaging/apt_repository.py --key FINGERPRINT
  REPOSITORY [PACKAGE.deb ...]` signs with the owner's key, so only the
  owner runs it on the real repository. `tests/test_apt_repository.py`
  signs with throwaway keys in a GnuPG home of its own, through a stand-in
  pinentry, and reads the repositories with apt-get run as the current user
  in a folder of its own.
- APT publication, only when the owner asks, and only the owner runs it:
  `python3 packaging/publish_apt.py X.Y.Z` signs with the owner's key and
  pushes `gh-pages`. `tests/test_publish_apt.py` runs it in temporary
  repositories, with throwaway keys and a stand-in for GitHub's downloads,
  and fails a year before the real key's signing subkey expires.
- CI (GitHub Actions, `.github/workflows/`): `tests.yml` runs the unittest
  command against the package installed with pip, with its `satellites`
  extra (SGP4) and libfaad2 from Ubuntu's archive, for DRM's AAC, on
  Python 3.11 and 3.15;
  `interface.yml` runs the type check and the browser tests, one job per
  browser, with the `satellites` extra, when the package, the tests or pyproject.toml change; `package.yml`
  builds the Debian package twice and compares the builds, builds
  radiolack-drm for amd64 and arm64 twice in its container with Docker and
  compares those, puts the three in an APT
  repository signed with a key made for the run (`throwaway_key.py`), then installs radiolack
  and radiolack-drm from
  there, checks that apt reads its APT source, runs it (`smoke_test.py
  --window --check-updates --remote` under Xvfb: its update check reads the
  published APT repository, and remote access listens on the container's
  network), checks that Radiolack loads radiolack-drm's library and that it
  installs its service without enabling it,
  removes it (its source and key, and the service's enabling and state,
  stay) and purges it
  on Debian 12 and 13
  and Ubuntu 24.04 and 26.04, on amd64 and on arm64 (`ubuntu-24.04-arm`),
  with lintian on both packages on Debian 13, when the package, `drm/` or
  packaging change; `workflows.yml` runs actionlint
  (`.github/actionlint.yaml`) and zizmor when `.github/` changes;
  `release.yml`, on a `vX.Y.Z` tag, checks the tag, calls tests.yml,
  interface.yml and package.yml (`workflow_call`) and publishes the
  packages, radiolack and radiolack-drm for amd64 and arm64, their
  SHA256SUMS and, for a public repository, an attestation, from the
  `release` environment. Dependabot (`.github/dependabot.yml`) updates the
  actions and Playwright weekly, after a seven-day cooldown. Keep: every
  action pinned to a full commit with its version in a comment, and this
  repository's workflows called through `$/`, not `./`; checkouts
  with `persist-credentials: false`; read-only permissions except the
  publish job's; `${{ }}` values passed to scripts through `env`, never
  inside `run`; job and step timeouts; concurrency cancellation, with
  literal group prefixes (in a called workflow, `github.workflow` names the
  caller); the path filters; `cache-mode: none` in release.yml; and the
  cache of the browsers' system packages (the runners' Ubuntu mirror is at
  times too slow for them). The TypeScript version appears in
  interface.yml, README.md and here.

## Safety rules (non-negotiable)

- Radiolack never transmits (scoping.md, 2026-12-06, which keeps the
  behaviour of 2026-11-08). Its one gate, `radiolack.transmit.ENABLED`
  (docs/design/outputs-and-transmit.md, Safeguards), is the literal
  False and stays so until the owner, licensed, decides otherwise in
  scoping.md: only the owner changes it, never an agent, and no setting,
  file, start option, environment variable, client or test reads into
  it or changes it. While it is False, the transmit functions that an
  amateur licence allows may be built, as that design lays them out,
  and appear in the interface greyed: anything that asks to transmit, a
  KISS program's frames included, goes through `transmit.request`,
  which refuses it first; samples reach a device only through
  `transmit.Key`, which refuses first; `soapytx.py` alone names a
  transmit direction or writes a transmit setting. Tests read the
  modulator's output back with Radiolack's own decoders, into a
  collecting sink, never through those two points. Never transmit, and
  never open a transmit stream, in a check, a test or a tool, on any
  device, the stand-in SoapySDR module's included. The page never asks
  for the microphone while the gate is shut (`web/voicecapture.js`
  alone names `getUserMedia`), and no check, test or tool opens a real
  microphone. Never build or show,
  even greyed, a transmission that no amateur licence allows: ADS-B,
  Mode S, AIS, the ISM sensors' protocols, anything outside the amateur
  bands, a replay of signals received outside the amateur service.
  Transmit settings ship without personal defaults: no call sign, no
  band, the lowest power. A SoapySDR receive source (`soapy`)
  names the receive direction alone, reads and writes only the device's
  own settings and its receive channel's, never a transmit channel's,
  and neither shows nor writes a setting named for transmission; a
  HackRF's `bias_tx` powers its socket in reception too, and is antenna
  power, under the rule below, nothing else.
- Antenna power, an rtl_tcp source's or a SoapySDR device's setting that
  powers its socket (`soapy.is_antenna_power`), is off at each opening
  whatever the device or a saved file says, turned on only by the user's
  second press or `--bias-tee` at start, never saved, and turned off
  before the receiver is released: never power an antenna socket unasked,
  and never turn it on in a check on real hardware.
- Never open the SDR receiver, start `rtl_tcp` or tune real hardware unless
  the user asks for it in the current conversation. Running the interface
  without a receiver is fine. `radiolack --rtl-sdr` starts rtl_tcp, which
  opens the receiver, as soon as an interface opens (the default window
  included), or at start with `--scan`, and `radiolack --rtl-tcp` tunes
  the receiver behind a running rtl_tcp, as `tools/measure_pll.py` tunes
  the receiver behind the Radiolack it drives: tests and checks use the
  fake rtl_tcp server of `tests/fakes.py` or the fake rtl_tcp program
  `tests/fake_rtl_tcp.py` instead. `radiolack --soapy ARGS` searches for
  and opens a SoapySDR device, an RTL-SDR included with `driver=rtlsdr`,
  just as `--rtl-sdr` opens its receiver, and so do choosing a device in
  the Receivers menu's SoapySDR list and its "SoapySDR device arguments"
  field; the menu's search, at its first showing and on "Search again",
  opens no stream but has each listed driver's module talk to the devices
  plugged in, some opening them to read their serial number: never run
  them, nor call `SoapySDR.Device`, `SoapySDR.Device.enumerate` or
  `SoapySDRUtil`, outside the stand-in module of `tests/soapysdr/` unless
  the owner asks for it in the current conversation, on the receiver the
  owner names. To look at the interface, run Radiolack with temporary
  `XDG_CONFIG_HOME` and `XDG_DATA_HOME` through a launcher that puts
  `tests/soapysdr` first on the import path and declares stand-in
  devices, never the plain command, which would find the real module.
  `radiolack` without any of these options
  reopens the source used last, which may be a receiver, a SoapySDR device
  included, read at start
  with `--scan`, and choosing a receiver in the Receivers menu's device list opens
  it: a check started with a temporary `XDG_CONFIG_HOME` begins on the
  simulated band. That list shows the RTL-SDR receivers plugged in, read
  from sysfs, which opens none and is always fine; choosing one opens it.
  Tests give `Sources` a fake sysfs tree (`tests.fakes.plug_usb_device`),
  never the real one where they choose.
- Never install, upgrade or remove the Debian package, or any system
  package: that needs sudo, which the owner runs.
- Never enable, start, restart or edit `radiolack.service`, or any other
  system service: that needs sudo, which the owner runs, and the service
  opens the receiver and turns remote access on, on the owner's network.
  The unit is checked with `systemd-analyze` and the tests, which run the
  maintainer scripts on a copy of the package's files, with stand-ins for
  the commands that act on this computer.
- Never use, export or change the owner's GnuPG keys (`~/.gnupg`), never
  sign anything with them and never handle a passphrase: the owner signs
  the APT repository. Tests and checks sign with throwaway keys in a
  temporary `GNUPGHOME`. Never push to the `gh-pages` branch: the owner
  publishes the APT repository there. Replace
  `packaging/radiolack-archive-keyring.gpg` only with a public key that the
  owner exported.
- Never connect to Gqrx (it may be running: connecting to its remote control
  starts its DSP) and never write its configuration (`~/.config/gqrx/`).
- Tests use ephemeral ports, never fixed ones (in particular not 1234, 1235,
  7356 or 8443), never open a window and never reach the network: the
  update check's tests use stand-ins for apt, or `file:` repositories signed
  with throwaway keys. Only `tests/test_browser.py`
  launches browsers: headless, and only when `RADIOLACK_BROWSER_TESTS=1` is
  set, as in CI.
- The server listens on 127.0.0.1 only. Only remote access listens on other
  interfaces: off at each start, HTTPS and access code, and turned on only by
  this computer: its interface, in Settings, or the `--remote` option given
  at start. Never turn it on implicitly (no other option, setting or saved
  state turns it on), and never on the owner's network for a check,
  `radiolack --remote` included: the tests make it listen on 127.0.0.1,
  or move to 127.0.0.2, loopback too on Linux (`remote_addresses`), and
  `smoke_test.py --remote` runs in CI's containers or in a network
  namespace of its own (`unshare -rn` with a dummy interface).
- `data/` holds the airband explorer's personal data: apart from its README,
  never write, replace, regenerate or delete anything there, above all
  `data/airband-peaks.json`. `profiles/` holds personal files: leave them
  untouched and untracked.
- `~/.config/radiolack` (or `$XDG_CONFIG_HOME/radiolack`) holds the owner's
  settings and bookmarks, and `~/.local/share/radiolack` (or
  `$XDG_DATA_HOME/radiolack`) the owner's recordings: never read, write or
  delete them. A check that runs Radiolack sets `XDG_CONFIG_HOME` and
  `XDG_DATA_HOME` to temporary folders.
- Never modify or delete anything in `~/code/pc_repair`.
- Recording (scoping.md, 2026-11-14, for v3): the audio and the raw I/Q
  only when a user starts it, never at start and never on the simulated
  band; never transcriptions. Tests and checks record only synthetic
  signals, the fake rtl_tcp or the stand-in SoapySDR module's devices,
  into temporary folders, never a real receiver.
- Only stop processes that Radiolack started itself.
- Versioned files stay generic: no personal frequencies, places, call signs
  or data.

## Conventions

- English only, everywhere in the repository: code, identifiers, comments,
  documentation, tests and the interface (labels, messages, tooltips,
  accessibility text). No other language and no translation layer (decided
  2026-11-09). Chat with the owner may be in French; nothing in French lands
  in the repository.
- Radiolack is used anywhere in the world: never narrow a choice (a
  decoder's messages, a band plan, a default, a scope) to the owner's
  region (the owner, during AIS's pull request 6b).
- Visual direction (scoping.md, 2026-12-18 and 2026-12-19): a night
  studio, the graphite console of the interface's chrome, its greys a
  little cool, around its screens (the
  spectrum, the waterfall, the band plan strip, the overview bar, the
  maps, the sky plot, the timeline and the images), which keep their own
  palette. One accent on the chrome, cream; the VFO's blue on the screens
  alone. Panels set apart by their tone, without outlines; buttons raised
  with a fine outline and a soft shadow, the primary one cream; tags
  tonal; tabular figures for numbers. Its tokens are style.css's `:root`
  variables, where alone colours are written: a rule takes a token by
  `var(--name)`, or at another opacity by `rgba(var(--name-rgb),
  opacity)`, `--name-rgb` repeating the token's channels in `:root`,
  never by `color-mix()`, which needs Safari 16.2. The canvases and the
  shaders take the screens' colours, the waterfall's palettes and the
  font from `web/palette.js`, which repeats them, a shader through
  `vec3()`: no test tells a colour among a shader's other vectors.
  `tests/test_style.py` fails on any other colour written out in `web/`,
  or named where a colour goes, but in the files whose colours are data,
  which it lists with their reasons (`DATA_COLOURS`): a new one is a
  deliberate change.
  Local fonts alone, Nimbus Sans first, none from the network. No emoji,
  and no character drawn as an icon, which `tests/test_style.py` checks
  too: the interface's SVG icons
  (`web/icons.js` and the menu's in `index.html`), stroked in
  `currentColor` on a 24-unit grid, a close button's cross and a back
  button's chevron among them. Text at 4.5:1 at least against its
  background, large text and a component that its outline alone shows at
  3:1: compute it, as `tests/test_style.py` does for the tokens. UI copy
  short and factual, never an assistant's voice; a note two short
  sentences at most, saying what would surprise, the rest in README.md.
  A card or dialog that closes keeps its head, with its close button, in
  sight while its body scrolls under it (`.pinned-scroll`, scoping.md,
  2026-12-19), and every scroll bar takes style.css's one look. A menu
  that holds several kinds of things splits them into tabs, a
  `.segmented` row at its head, as Scan's and Decode's (the owner,
  2026-12-19): take it up as each menu's next change comes.
- The interface's Content-Security-Policy forbids inline scripts and inline
  style attributes: style through classes or `element.style`.
- Code that runs every animation frame writes to the DOM only when a value
  changes: in WebKitGTK, rewriting an unchanged text still repaints.
- Disk errors stay distinct from receiver errors; recoverable disconnections
  are waiting states, not errors.
- Keep the server compatible with aiohttp 3.8 (Debian 12) and the latest
  release (CI).
- The band plan is a detailed guide, not a legal reference: keep
  `bandplan-*.json` generic (no operators, broadcasters, call signs,
  places or local data), sourced from the primary documents that
  docs/design/band-plan.md names, every edge and name from a document read,
  names written for Radiolack and nothing copied from another program's
  band plan, one entry per line and in English (ASCII);
  `tests/test_bandplan.py` checks its structure.
- Update README.md, and docs/design/ when relevant, with every user-facing
  change.
- Radiolack is GPL-3.0-or-later (`LICENSE`): a new dependency, or code or
  data taken from elsewhere, needs a licence compatible with it.
  `pyproject.toml` leaves the licence out while a supported system's
  setuptools cannot read its SPDX form (setuptools 77; Debian 12 has 66).
- Versions have three numbers, X.Y.Z (Y for new features, Z for fixes). A
  release is an annotated tag `vX.Y.Z` on `main` that matches `__version__`;
  between releases `main` holds the next `.dev0`. A published tag never
  moves.
- Check for yourself, every time, whatever a command can tell you: CI
  results, a release's run, a publication, a merge state, an installed
  package. Never ask the owner whether checks have passed: wait for running
  ones with one bounded watch (`gh pr checks N --watch`, `gh run watch ID
  --exit-status`), then read their outcome. Ask the owner only for what needs
  them: a decision, their approval of the `release` environment, sudo, their
  key (decided 2026-11-15).
- The interface's intuitiveness comes first, across the whole project
  (the owner, 2026-11-13).
- Mock-ups before any change to the interface's look or layout (the owner,
  2026-12-17). A session shows the owner mock-ups of what it proposes: a
  page they can open, outside the repository, unless the owner asks for one
  inside. It builds nothing, and records no decision, until the owner
  approves what the mock-ups show.
- Security as infallible as it can be, and CI as complete as it can be
  (the owner, 2026-11-10).

## Several sessions at once

Decided by the owner on 2026-12-08 (scoping.md):

- One session, the orchestrator ("Orchestration et synchronisation des
  sessions"), alone tags releases, on the owner's request, and keeps the
  milestones' state in scoping.md and docs/design up to date. It keeps git
  coherent: main, the worktrees and the branches. It keeps parallel
  sessions off each other's files, and forwards the acceptance tests to the
  session "Acceptance plan", which alone edits the acceptance plan. It
  relays no message between the owner and another session.
- Finished sessions (the owner, 2026-12-08): the orchestrator archives,
  without asking, each session that it started once that session's task
  is done and its results handed over (its pull requests merged, its
  acceptance tests sent to the orchestrator, its findings in files). It
  archives no other session, nor one still waiting on the owner or on
  work to come. It archives a session only when doing so makes sense,
  never by force (the owner, 2026-12-17). The session must be idle, its
  work truly finished, and nothing left for it to do. While it still
  works, the orchestrator does not try to archive it, and it does not
  retry in a loop. A session that the owner says must wait for their
  satisfaction stays until they say they are satisfied.
- Fixes found during acceptance (the owner, 2026-12-09): the session that
  runs the acceptance tests with the owner starts a session of its own
  for each fix, follows it until it ends, and checks the result itself:
  the pull request merged and main's runs on its commit green. It then
  archives that session without asking, records the outcome on the
  acceptance page, and sends the orchestrator the merge and what remains,
  so that it keeps the fix in step with the other work.
- Acceptance tests (the owner, 2026-12-08): none is skipped or lost. The
  orchestrator lists each merged pull request's tests as they arrive, and
  sends them to "Acceptance plan" only once their version is released,
  published on GitHub and in the APT repository, and installed on roamer,
  so that every test runs on the components it checks.
- Every other session works in a worktree of its own, on a
  `<type>/<slug>` branch from main. Before its first commit, it tells the
  orchestrator its branch and the files it will change; the orchestrator
  answers when another session holds some of them.
- Faster changes (the owner, 2026-12-10): before pushing, a session runs
  the tests of what it changed, the type check when `web/` changed and,
  for the interface, the server or the stream, the browser tests of the
  area it touched on one browser; CI runs the whole suite on both Pythons
  and the three browsers before any merge, so the whole suite is not run
  locally first unless the change reaches across the package. On this
  repository, which the owner owns, a session pushes its branch and opens
  its pull request without asking the owner, once those checks pass; it
  still stops for the owner on a design question, a release, sudo or the
  owner's key.
- It opens its pull request and waits until every check is green. Once
  the branch holds the latest main, it merges the PR itself by git (the
  owner, 2026-12-14: `gh pr merge` asks the owner's leave at every pull
  request, a push to main does not): `git fetch origin`; the branch on
  origin must be the head SHA whose checks passed and hold origin/main
  (`git merge-base origin/main SHA` gives origin/main's commit), or else
  it takes main in and waits for the checks again; then `git checkout
  --detach origin/main`, `git merge --no-ff --no-edit -m "Merge pull
  request #N from OGD09/BRANCH" SHA` and `git push origin HEAD:main`,
  which GitHub marks as the PR's merge. A push refused because main
  moved starts again from the fetch, never forced. It then reads main's
  push runs found by their head SHA. It removes its worktree and branch, and
  sends the orchestrator the merge and, for a user-facing change, its
  acceptance tests, at the merge: in French, each as what to do and what
  to expect, with the interface's labels and the machine, never straight
  to "Acceptance plan". It tags no release.
- Sessions that stall (the owner, 2026-12-14): the orchestrator watches
  the pull request of each session that it started, with one bounded
  watch in the background, and relaunches that session without waiting
  for the owner whenever it stops short of its task's end, for a reason
  or none: its checks green and no merge, a check failed and left
  unanswered, a turn ended with no watch of its own running, the next
  pull request of its plan not begun. It tells the session the facts
  that it checked itself (the pull request's checks, main's runs), never
  the owner's words, and stops for the owner only on what needs them: a
  design question, a release, sudo or the owner's key.
- New work, a plugin or a design, is discussed with the owner one
  question at a time before any code (docs/design/plugins.md, Adding a
  plugin).
- Each new plugin has a session of its own, which the orchestrator starts
  and follows (the owner, 2026-12-27, as for Pagers, Meteor-M, FT8 and
  LoRa): at the latest from its spike, that session writes its code, the
  orchestrator none of it.
