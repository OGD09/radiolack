# Milestones after Coverage and precision

Designed with the owner on 2026-11-16, in the order they come, before v4,
the public release. [`scoping.md`](scoping.md) holds their summaries and
[`coverage-and-precision.md`](coverage-and-precision.md) the milestone
before them.

The owner asked for every one of them to be designed now. Where a choice
needs a measure that nobody has made yet, the milestone starts with a
spike, and this file fixes beforehand what the spike measures and what each
result decides: nothing waits for a new question.

Rules they share:

- Receive-only. Radiolack never transmits, whatever the receiver can do
  (decision of 2026-11-08, kept as behaviour on 2026-12-06): the
  transmit functions that an amateur licence allows are built behind
  the one gate, `radiolack.transmit.ENABLED`, False, and shown greyed
  ([`outputs-and-transmit.md`](outputs-and-transmit.md), Part 2).
  Nothing opens a transmit stream until the owner enables it.
- Tests need no receiver and reach no network; the owner checks on
  hardware.
- Protocol version 6 stays wherever a new field or message does: an older
  page ignores what it does not know, and the hello lists what the engine
  can do.
- Each pull request brings its documentation and tests.

## 1. Any receiver

Goal: the owner's SDRplay RSPdx-R2, 1 kHz to 2 GHz, and HackRF One, 1 MHz
to 6 GHz, and other receivers, through SoapySDR. An RTL-SDR keeps rtl_tcp.
The RSPdx-R2 joined on 2026-11-18, the day before the owner received it:
it is the first device checked after the V3, the HackRF One following
when it is back.

### Decisions

- **Gains**: one overall slider, and an Advanced section with one slider
  per stage of the receiver (a HackRF has three: AMP, LNA, VGA). The
  HackRF's input amplifier starts off: strong signals can damage it.
- **Devices listed**: those of the local USB drivers Radiolack knows
  (`hackrf`, `airspy`, `airspyhf`, `lime`, `bladerf`, `sdrplay`), searched
  one driver at a time, so that no search reaches the network: Radiolack
  talks only to its receiver, its clients and its APT repository. Any other
  device opens through a field, "SoapySDR device arguments", on this
  computer's interfaces only, as the rtl_tcp server's address.
- An RTL-SDR is not listed there: it has its own entries. The arguments
  field takes `driver=rtlsdr`, which is how the milestone is first checked,
  on the owner's V3, before the RSPdx-R2's driver is installed.
- **What a device declares beyond gains, antennas and antenna power** (an
  RSPdx-R2 has notch filters for the broadcast bands and a high dynamic
  range mode below 2 MHz): shown in the Advanced section as the device
  describes each, a box or a choice under the device's own name for it,
  saved with the device, at the device's default until changed. A setting
  that puts power on an antenna socket, whatever the device calls it,
  follows the antenna power's rules instead.

### Design

- **Source.** `soapy.py`, a source like the others: its range, its sample
  rates, its gains and what is settable come from the device, and the
  interface shows what the state describes, as since Coverage and
  precision. The `SoapySDR` Python module is imported when a SoapySDR
  source is asked for; without it, the Receiver menu says which package
  brings it.
- **Samples**: the device's native format among CS8, CS16 and CF32, read
  by a thread into the same buffer rules as the rtl_tcp client's: a reader
  that falls behind loses the oldest, and an overflow that the device
  reports is logged at most once a minute. A device unplugged is a waiting
  state, tried again, not an error.
- **Receive only**: the source opens a receive stream and has no code that
  names a transmit direction; a test fails if the stand-in module sees one.
- **Sample rates**: those of the device that the first spike allows.
- **Analogue bandwidth**, where the device has one: the nearest at or below
  0.8 times the sample rate.
- **Correction**: in software, by the scaling of Coverage and precision,
  with the whole ppm to the device only where it takes one.
- **Settings read from the device**: a direct-sampling setting becomes the
  shortwave input, an antenna-power setting becomes `bias_tee`, with the
  same rules (off at each start unless `--bias-tee`, never saved, a second
  press), several antenna sockets become a choice.
- **Each device keeps its settings**, under its driver and serial number.
- **`--soapy ARGS`** opens a device at start, as `--rtl-sdr` does; the
  service's administrator puts it in the unit with `systemctl edit`.
- **I/Q recordings** take the device's format: SigMF's `ci8`, `ci16_le` or
  `cf32_le`.
- **Package**: `Suggests: python3-soapysdr` and the drivers' modules,
  under the names that the four supported systems all give them; nothing
  of SoapySDR's is recommended. The owner's decision of 2026-11-18
  ([`scoping.md`](scoping.md)), in place of `Recommends: python3-soapysdr`:
  measured on Debian 12, `libsoapysdr0.8` recommends
  `soapysdr0.8-module-all`, so that with apt's default a recommended
  `python3-soapysdr` would install every SoapySDR module at each install
  and upgrade of Radiolack, about 33 packages and 50 MB beyond Radiolack's
  own dependencies, SoapyRemote's module and UHD among them, against 2
  packages and 2 MB for `python3-soapysdr` without that chain. Suggested,
  nothing is installed unasked, and the Receiver menu and `--soapy` already
  name the package when it is missing. A suggested name that a system
  lacks is harmless, apt ignoring it: `package.yml` does not check the
  names, which a test pins instead, and the design and README.md say when
  and where they were read.

### Spikes, first pull request

| Question | Measure | Decides |
| --- | --- | --- |
| Which sample rates can the engine hold? | The engine on synthetic samples at 4, 5, 8 and 10 MS/s on the owner's laptop, with one NFM channel and detection. | A rate is offered when it stays under 50% of one core; above 3.2 MS/s otherwise none is. |
| Does a search by driver stay off the network? | The search run in a network namespace of its own (`unshare -rn`), with the remote module installed, and the module's code. | If a driver's search sends anything, that driver leaves the list and goes through the arguments field. |
| Does a Python thread read 2.4 MS/s without losing samples? | With the owner's V3 through `driver=rtlsdr`, at the owner's request. | If not, the reader moves to a process of its own before anything else is built. |

Measured on 2026-11-18 ([`scoping.md`](scoping.md), spike 7, with the
tables): the first two questions on the owner's laptop, with
`tools/measure_rates.py` and `tools/check_search.py`; the third the same
day, on the owner's word, with the owner's V3 on that laptop and
`tools/measure_reader.py`: no sample lost over 60 s, so the reader stays a
thread, and pull request 2 builds the source that way.

As built, where the spikes settle or put in question a point of this
section; pull requests 2 to 6 rely on these:

- **Sample rates.** The engine's processing of one receiver, one NFM
  channel with audio and detection, and the intake together took 33 to
  38% of one core at 8 MS/s and 48 to 54% at 10 MS/s, by the format and
  the measure: a device's rates up to 8 MS/s are offered, those above are
  not, 10 MS/s staying under 50% in neither every measure nor every run,
  and a rate between two measured ones costing no more than the higher. The RSPdx-R2
  gets its rates up to 8 MS/s, the HackRF One 2 to 8 MS/s. Nothing else
  changes with the rate: the block stays the rate over 30, the display's
  FFTs 8192 samples, whose bins widen to 977 Hz at 8 MS/s, and the deep
  zoom's 48 wide bins, 47 kHz there, exceed the fine spectrum's cover, so
  that the cover alone decides, as on a paired device. Most of the cost at
  the higher rates is the demodulator's front filter, whose transition
  stays 8 kHz; a first stage of decimation would lower it, should 10 MS/s
  be wanted later. Those figures are back to back, the rule's measure
  (below, Back to back and paced); 8 MS/s, to confirm on a receiver at
  that rate, was confirmed on the RSPdx-R2 on 2026-12-04: a reading thread
  took its samples for a minute without losing any, the engine's
  processing at 32% of one core (scoping.md, Spike 7 result).
- **The intake.** `NativeBuffer` (tools/measure_rates.py) is the buffer
  that pull request 2 starts from: the samples kept as bytes in the
  device's format, half a second at most, the oldest dropped and counted,
  converted to complex64 when the engine takes a block, as the rtl_tcp
  client converts its bytes; reads of the stream's MTU into one array.
- **The native format and its full scale.** SoapySDR 0.8's Python binding
  cannot call `getNativeStreamFormat`, which takes the full scale as a C++
  reference. The source takes the first format the device lists among
  CS8, CS16 and CF32, as the modules of the RTL-SDR (CS8), the HackRF
  (CS8) and SDRplay (CS16) list their native one first. The full scale,
  which sets the levels in dBFS, comes from a table of the listed drivers'
  native formats, read in their modules' code: 128 for the RTL-SDR's and
  the HackRF's CS8, 32767 for SDRplay's and the Airspy's CS16, and 2048
  for bladeRF's CS16, 12 bits, whose levels a full scale of 32768 would put
  24 dB low. A driver outside the table reads CF32, which its module scales
  itself, at the intake's highest cost, still within the rule.
- **The search.** `Device.enumerate` with a `driver` runs that driver's
  search alone, in the calling thread, after loading every installed
  module at the first call; without one it runs every module's,
  SoapyRemote's included, which asks avahi-daemon over D-Bus to search the
  network, a way out that a network namespace does not close. Pull request
  3 searches the listed drivers one by one, in a worker thread, never
  without a driver; its tests check, through the stand-in's `searches`,
  that every search names one of them.
- **The drivers listed**: `hackrf`, `airspy`, `lime` and `bladerf`, whose
  searches made no socket; `airspyhf`, by its code (libusb's listing);
  `sdrplay` once `tools/check_search.py sdrplay` had run on the owner's
  laptop with SDRplay's API and module installed: SDRplay's closed API
  speaks to SDRplay's service on the same computer, which the rule, about
  the network, does not exclude. It ran on 2026-12-04 with an RSPdx-R2
  plugged in (SDRplay's API 3.15, SoapySDRPlay3): no socket, the device
  found, and two lines written to the system log, which the tool's trap
  now replaces rather than refusing their socket.
- **The stand-in module**, `tests/soapysdr/SoapySDR.py`, which
  `tests.fakes.stand_in_soapysdr` puts first on the import path whether
  the real module is installed or not: SoapySDR 0.8's names and values for
  what Radiolack uses, devices that a test declares (driver, serial,
  formats, rates, frequency range, MTU, timestamps, which may advance at a
  multiple of the samples as the rtlsdr module's do), found by
  `enumerate`, which keeps every search's arguments, made by
  `Device(args)`, giving a tone in their native format at their rate,
  paced by the wall clock, which a test may replace, with the overflows
  (and the samples they lose, which the timestamps skip), silent losses,
  time-outs and stream errors that a test scripts by read; a device can
  fail to open. Every call that takes a direction refuses any but
  `SOAPY_SDR_RX`, and `writeStream` refuses all, recording the request, so
  that the test fails on the way out even if the code caught the refusal.
  Pull request 2 adds what the source needs: gains, antennas, the settings
  a device declares.
- **The reading thread.** The binding releases Python's lock in
  `readStream` (SWIG's `-threads`): the engine's processing runs while the
  reader waits. The tool reads as the source will, and reports the device's
  overflows, the gaps in its timestamps and the samples dropped for an
  engine behind, three different losses. On the owner's V3 through the
  rtlsdr module, at 2.4 MS/s for 60 s with the engine's processing beside
  it: 144179200 samples in 1100 reads of the MTU, 131072, as many as the
  wall clock expects within a millisecond, no overflow, no read that timed
  out or failed, nothing dropped; the reading thread took 1.2% of one
  core. The reader stays a thread in the engine's process.
- **Timestamps.** The rtlsdr module 0.3.3's timestamps advance by twice the
  samples read, at every read: they count the I and Q bytes. Read as
  samples, they made the tool's first verdict wrong. A device's timestamps
  are not always a count of samples: should the source use them, it checks first
  how they advance, as the tool now does; otherwise it relies on the
  device's overflows and its own buffer's count.
- **Back to back and paced.** The rule's figures are back to back, the
  blocks processed one after the other: the work to do. Processed one
  every 33 ms, as a receiver delivers them, on the owner's laptop, whose
  processor slows down between blocks, the engine took about 40% of one
  core at every rate from 2.4 to 10 MS/s, against 9 to 32% back to back,
  and what grew with the rate was the time a block takes: at 8 and
  10 MS/s, 3 blocks of 69 took longer than their 33 ms, 37 ms at most;
  `tools/measure_rates.py`, which now measures both, found 7 and 10 of
  750 there, 54 ms at most, and a few from 3.2 MS/s up, which the
  half-second buffer absorbs while the mean stays under half the period
  (scoping.md, spike 7, for the tables). The
  decision stands, rates up to 8 MS/s offered and 10 MS/s not; a share of
  a core read on a system monitor while Radiolack runs is the paced one.
  Pull request 2's source therefore reports, as it runs, the blocks that
  took longer than their period and the samples its buffer dropped, an
  engine or a reader behind, beside the device's overflows (logged at
  most once a minute, with their count), so that a rate that a computer
  does not hold shows on that computer. 8 MS/s, which remained to be
  confirmed with a receiver at that rate, was on the RSPdx-R2 on
  2026-12-04, through `tools/measure_reader.py`, which reads it as pull
  request 2's source does.

### Pull requests

1. The spikes and their results.
2. The source, a stand-in `SoapySDR` module for the tests, and `--soapy`.
3. The Receiver menu: the devices found, Search again, the arguments field.
4. Gains (overall and per stage), antenna choice, antenna power.
5. I/Q recordings in the device's format.
6. Package, service notes, README.md: SoapySDR's packages suggested,
   CI unchanged (the owner's decision of 2026-11-18, under Design).

As built, pull request 2 (`soapy.py`, `--soapy`, the stand-in's
additions); pull requests 3 to 6 rely on these:

- **The module.** `SoapySDR` is imported when a SoapySDR source first
  opens its device, in its reading thread, and when `--soapy` is given.
  Missing, `--soapy` exits with status 1, saying that `python3-soapysdr`
  brings it, as `--rtl-sdr` does without rtl_tcp; a SoapySDR source
  reopened at start waits, with that text as its detail, which the
  Receiver menu and the status line show, and tries again, so that
  installing the package is enough. Radiolack starts, runs and passes its
  tests without it: within the tests, `import SoapySDR` finds the stand-in
  or nothing (`tests/__init__.py`), never the real module.
- **Arguments and identity.** `--soapy ARGS` takes SoapySDR device
  arguments that must name a driver (`soapy.parse_args`), so that no search
  runs every module's. The source searches with them and opens the first
  device found; from then on it searches by that device's serial number,
  and its settings key becomes `soapy DRIVER SERIAL`, its `reopen`
  `{"kind": "soapy", "args": "driver=DRIVER,serial=SERIAL"}`, an `index`
  given dropped. Since the key is known only once the device opens, the
  engine, told by the source's change, then restores the settings saved
  for that device, as at a switch, drops what it kept under the former key,
  and starts again a scan started meanwhile, such as `--scan`'s, from those
  settings (`Engine._identified`). The detail of a device not found names
  its driver alone, not its serial number nor the other arguments: it goes
  into problem reports.
- **Reading.** One thread per session, `radiolack-soapy`, alone calls the
  device: it opens it, reads what it offers, applies the settings between
  reads of the stream's MTU (100 ms time-out each) and keeps the samples in
  a `NativeBuffer`, which moved from `tools/measure_rates.py` to `soapy.py`
  and gained `take_now`, for the engine's read, which waits in the event
  loop for the thread's signal. After a change of rate, frequency or
  correction it drops 0.4 s, as the rtl_tcp client. The device not found,
  failing to open, without a usable format or rate, a stream that cannot be
  set up, ten stream errors in a row (an unplugged device) or 5 s without
  samples (a silent one) end the session: the source waits with the reason
  as its detail and tries again after 0.5 s, then twice as long each time
  up to 5 s. Nobody reading for 2 s ends it too, releasing the device. Its
  `finally`, whatever ends it, deactivates and closes the stream and
  releases the device; a close repeated, or coming during that stop, only
  waits for it (`wait_closed`, up to 5 s, then a warning), a thread stuck
  in a module's C code included: the engine then closes the other radios
  and saves all the same (2026-11-29).
- **Receive only.** The source names `SOAPY_SDR_RX` alone (the transmit
  path's `soapytx.py`, behind the gate, is the one module that names
  another, [`outputs-and-transmit.md`](outputs-and-transmit.md)); the stand-in
  refuses any other direction and `writeStream`, and records the request,
  which fails the test even when the code caught the refusal; a test reads
  `soapy.py` for any transmit name.
- **Formats.** As the spikes found, with one addition: a driver outside the
  table whose device gives no CF32 reads its native CS8 or CS16 at the
  nominal full scale, which a warning says; a device with none of the
  three waits, saying so. The table goes by the driver that the device
  arguments name, not by the key that the device gives for itself, which
  modules write otherwise: the rtlsdr module's is "RTLSDR", and the first
  check on a receiver found the V3 read in CF32 for it, fixed since.
- **Sample rates**: those the device lists up to 8 MS/s, or, for a device
  that gives ranges only, the common ones within them (0.25, 1.024, 2.048,
  2.4, 3.2, 4, 5, 6 and 8 MS/s) for the menu, any rate within a range being
  accepted; at its first opening, the rate asked becomes the nearest the
  device offers. The source state gains `sample_rates_hz`, which the menu
  lists, and `driver`; the rtl_tcp sources send their usual seven rates and
  null, the simulated band an empty list and null.
- **Analogue bandwidth**: the nearest at or below 0.8 times the rate among
  the listed ones and the ranges' steps, the narrowest if all are wider,
  set with each new rate; while a plugin holds the receiver and names a
  wider one, the narrowest at or above it, or the widest
  ([plugins.md](plugins.md), Reserved receivers).
- **Correction.** A device declares one of its own by
  `hasFrequencyCorrection`, or by a `CORR` frequency component where the
  binding lacks that call. It takes the whole ppm by
  `setFrequencyCorrection` (or `setFrequency(..., "CORR", ppm)`), and each
  overall `setFrequency` then passes `{"CORR": ppm}` as its arguments:
  SoapySDR's default spreads the overall frequency across the components
  and would otherwise set the correction to the remainder. The label takes
  the device's correction to correct its sampling clock too, as librtlsdr's
  does; a device without one takes none, and Radiolack the whole ppm, by
  the label and `rate_scale`. The frequency asked stays the one tuned,
  whatever the correction: a tuner moves in steps of its own, an R820T's
  about 110 Hz near 111 MHz with rtl-sdr's driver, and while Radiolack's
  part went to the frequency asked, as it first did, the owner's Calibrate
  on the V3 through the rtlsdr module could not bring a carrier home
  (2026-11-18; changed in 0.16.1). `grid_hz` is 0, and `driver_pll` and
  `tuner_grid` are null.
- **Gain.** One gain stage: `gain_db` is that stage's, by name, with
  automatic gain where the device has a gain mode (its default then), or
  else the device's own gain at its opening. Several stages, as a HackRF's
  or an SDRplay's: the device's own gains, `gain_db` not settable and
  null, `gains_db` empty, until pull request 4: one overall value spread
  across stages would be a choice that pull request makes (made since:
  pull request 4, below).
- **`--bias-tee` with `--soapy`** is refused at parse time (status 2):
  the source has no antenna power yet, and a service started so would run
  without the power it asks for. A SoapySDR source reopened from the saved
  record with `--bias-tee` alone is ignored, saying so, as the simulated
  band is. Pull request 4 accepts it (below).
- **Reporting.** Device overflows, samples the buffer dropped and blocks
  that took the engine longer than their period (the time between one read
  that gave samples and the next, under 2 s, a longer one being a pause)
  are logged at most once a minute, with their counts since the previous
  line, and once more when the source stops. The blocks that took longer
  join a line only beside a loss (decided 2026-11-24): alone, the buffer
  absorbs them, and about one block in twenty took longer on the owner's
  laptop in WFM without losing a sample, a warning that said nothing. The device's timestamps are
  not used (module docstring).
- **I/Q recordings** are refused by the source's `tap`, which the engine
  calls before any file is written: the interface shows the refusal, and
  no file says the wrong format. Pull request 5 brings them (below).
- **The Receiver menu** before pull request 3: the entry "SoapySDR device"
  in the list, selected while a SoapySDR source is in use; its note, such
  as "R820T through SoapySDR, driver rtlsdr.", with "Waiting: ..." and the
  reason while it waits; the sample rates the device offers; the centre
  frequency, the correction, Calibrate, the converter and its oscillator
  as for any receiver; the gain slider for a device with one gain stage
  only. Choosing the entry from another source works once `--soapy` has
  named a device; before that the engine refuses, saying to start with
  `--soapy` (pull request 3 adds the list and the field). An interface older than this pull request shows no entry
  selected, an empty note and its own rate list, and otherwise works
  (protocol.md, Versions).
- **Not checked on a receiver**: everything above runs against the
  stand-in only. The owner's V3 through `driver=rtlsdr` checks the rest:
  the rtlsdr module's correction and its CORR component, its gain stage
  (`TUNER`) and gain mode, and 2.4 MS/s held without loss.

As built, pull request 3 (`soapysearch.py`, the devices state and the
`devices` message, `devices.js`); pull requests 4 to 6 rely on these:

- **The drivers searched**: `hackrf`, `airspy`, `airspyhf`, `lime`,
  `bladerf` and `sdrplay` (`soapysearch.LISTED_DRIVERS`), in that order,
  each alone with `driver=NAME`; `sdrplay` joined last once
  `tools/check_search.py sdrplay` had run on the owner's laptop
  (2026-12-04, The drivers listed above). A search that names no driver
  or `rtlsdr` raises before reaching the module.
- **When a search runs.** Only when one of this computer's interfaces
  asks: the first time when the Receiver menu shows the SoapySDR part
  while no search has run since the engine started, then on "Search
  again". Never at start, nor at a connection, nor for a remote client:
  the searches talk to the devices plugged in (some modules open a device
  to read its serial number), so they run when someone looks at the list,
  not on their own. One search at a time, in a daemon thread
  (`radiolack-soapy-search`), its result handed to the event loop; a
  request while one runs is ignored, and the interface disables Search
  again meanwhile. A search waits for a source being released to finish
  closing; the engine's close stops waiting for it, up to 5 s, then warns.
- **While a SoapySDR device streams**, its driver is not searched again,
  and that driver's devices stay as the previous search found them: a
  module whose search opens its devices could disturb the one in use. The
  other drivers are searched. Opening a device, by the list, the arguments
  or the `soapy` entry, is refused while a search runs.
- **What is kept**: a device's driver, serial number and label, the label
  on one line and cut at 100 characters, a serial number of 64 characters
  at most and without `,` or `=`, or none; at most 64 devices, duplicates
  merged; nothing else of a module's listing, such as a bus position. The
  list lives in memory only. A driver's search that raises leaves the
  others' findings, and the state says `failed` with the driver and its
  module's message; without the module nothing is searched, `unavailable`
  with the text that names `python3-soapysdr`.
- **The device in use** heads the list, `in_use` true, whether a search
  found it or not (an RTL-SDR through `driver=rtlsdr`, for instance), with
  the label its listing gave when it opened, or its hardware key.
- **Choosing.** A device found opens by `driver=DRIVER,serial=SERIAL`,
  which `soapy.parse_args` checks and the engine saves as the `soapy`
  record, as `--soapy` would; the device then keeps its settings under
  `soapy DRIVER SERIAL`. The arguments field takes what `--soapy` takes,
  with its refusal texts, shown under the Receiver list as the source's
  refusals are. The same arguments, or the device in use, change nothing.
- **The Receiver menu.** A second list, "SoapySDR device", under the
  Receiver list, then "Search again" and the "SoapySDR device arguments"
  field, shown while a SoapySDR device is in use, or once "SoapySDR device"
  is picked in the Receiver list while none was ever chosen: the part then
  shows without switching anything until a device is chosen. Once one was
  chosen (the devices state's `chosen`), the entry opens it again at once,
  as before. The list, Search again and the field are disabled while a
  search runs.
- **Remote clients** receive the devices state, without the arguments in
  use, and may choose among the devices found, as they may switch the
  kind of source; neither search nor arguments: the server refuses
  `search` and `args` from them (`engine.LOCAL_DEVICE_FIELDS`), and their
  interface shows neither Search again nor the field.
- **Protocol**: version 6 stays (protocol.md, Versions). The devices state
  goes only to engines whose sources include `soapy`, after the recording
  state.
- **Not checked on a receiver**: the stand-in only. The owner's V3 through
  the arguments field's `driver=rtlsdr` checks that the field opens it and
  that the list shows it in use; the listed drivers' searches with real
  modules await their receivers.

As built, pull request 4 (gains, sockets, settings and antenna power in
`soapy.py`, the stand-in's devices, `advanced.js`); pull requests 5 and 6
rely on these:

- **Gains.** One stage: as pull request 2 built it. Several: `gain_db`
  becomes the overall gain, through SoapySDR's `setGain(RX, 0, value)`,
  which the device's module spreads across its stages, and
  `stage_gains_db` each stage's, by the device's names; after either, the
  reading thread reads back every stage and the overall gain, which the
  state then shows. A message that changes stages moves them, and the
  overall gain follows; the overall gain moves when no stage changed. At
  an opening, only the stages that differ from what the device holds are
  written. The overall range is the module's `getGainRange(RX, 0)`, or
  the stages' sum where the binding lacks it, offered in 1 dB steps unless
  it declares others. Automatic gain where the device has a gain mode, as
  for one stage. The gains are saved with the device; a saved stage that
  the module no longer declares is ignored.
- **The HackRF's amplifier**, the decision left to this pull request: a
  stage named in `soapy.HELD_STAGES`, `AMP` alone, starts at its lowest at
  every opening without saved gains, whatever the device's default, and
  only its own slider moves it. SoapyHackRF's overall gain turns AMP on
  above 51 dB, as its code was remembered, so on a device with a held
  stage the overall gain never goes through the module's spread: the
  source spreads the value less the held stages' gain over the other
  stages itself, each in the order the device lists them taking what the
  next ones leave, as SoapySDR's default spread does (`_overall`). This
  departs from "no distribution of Radiolack's own" for that case only: a
  first version that let the module spread the gain and then put AMP back
  wrote AMP on for a moment, which the stand-in's log of writes showed.
  The overall gains offered then run from the held stages' gain to the
  other stages' highest plus it: 0 to 102 dB with AMP off, 14 to 116 dB
  with it on. Whether SoapyHackRF spreads as remembered, and lists its
  stages as LNA, AMP and VGA with those ranges, is for the owner's check.
- **SDRplay's stages**, `IFGR` and `RFGR` in SoapySDRPlay3 as remembered,
  are gain reductions: the Advanced section shows them under those names,
  where more is less gain. What the module makes of an overall gain, which
  it may take as a reduction or spread otherwise, is to read on the
  RSPdx-R2, as are its stages' ranges and its settings' keys and types.
  Read on 2026-12-04: `IFGR` 20 to 59 and `RFGR` 0 to 27, the LNA's
  states, both without steps, at 50 and 0 when the device opened; the
  module leaves the overall gain to SoapySDR, whose range, 0 to 66, is
  the sum of the stages' spans and whose value, 30 then, the sum of each
  stage's gain above its lowest: a sum of reductions, so that a higher
  overall gain is less gain. Its settings, in their order: `rfgain_sel`,
  "RF Gain Select", a choice from 0 to 27 that the module ties to `RFGR`,
  `iqcorr_ctrl`, `agc_setpoint`, from -60 to 0 dBFS, `biasT_ctrl`,
  `rfnotch_ctrl`, `dabnotch_ctrl` and `hdr_ctrl`; no setting of the
  channel. The stand-in declares them so.
- **Antenna sockets**: `listAntennas` with more than one name becomes
  `antenna` and `antennas` (16 at most), the device's own choice until
  changed, then saved; one socket or none shows nothing.
- **Settings.** `getSettingInfo()`, the device's, then
  `getSettingInfo(RX, 0)`, the receive channel's, become
  `device_setting_info` and `device_settings`, 32 at most: a boolean is a
  box; a setting with options, a choice, kept only when every option is a
  printable name of 64 characters at most, named by `optionNames` or by
  its value; an integer or a float with a range, a number on its steps. A
  free text without options is left out, the decision left to this pull
  request: the module parses it as it likes, so no check of Radiolack's
  can make it harmless, and none of the three modules checked declares
  one that matters; a number without a range is left out too. A setting
  named for transmission (a word of its key or name starting with `tx` or
  `transmit`) is never shown nor written, nor anything of a transmit
  channel; antenna power never shows there. Names and descriptions are
  cleaned of control characters and cut at 64 and 300 characters, and
  the interface sets them as text. Each starts at the device's value,
  read at its opening; the state, and so the saved record, holds every
  value the device shows, and a later opening writes those that differ.
  The reading thread writes a change between two reads, as text
  (`true`/`false`, the option, the number), reads it back and keeps what
  the device gives; a refusal keeps the value the device holds and shows
  in `device_refusal`, which the Receiver menu's note shows as the other
  refusals, until the next change. A key or a stage that the device does
  not declare is ignored once the device is known, so that a saved record
  outlives a module's update; before, anything of a JSON type passes,
  which the opening fits.
- **Antenna power.** A setting whose key or name, lower case with its
  letters and digits alone, holds `bias`, `antennapower` or `antpower`
  (`soapy.is_antenna_power`; wide on purpose, erring towards power) is
  antenna power: `biastee` (RTL-SDR), `bias_tx` (HackRF, which powers the
  socket in reception too) and `biasT_ctrl` (SDRplay). Off is a boolean's
  `false`, a choice's option that says off (`off`, `0`, `false`, `no`,
  `disabled`), or 0 within a number's range, on likewise; one whose off
  value cannot be told is left as it is, with a warning, and never
  written. Every such setting is written off as soon as the capabilities
  are read, before the stream is set up, and in the session's `finally`
  before the stream and the device are closed: at a close, when nobody
  reads, after an error, an unplugged device included. `bias_tee` is on
  only when asked: the interface's second press, or `--bias-tee`, now
  accepted with `--soapy`, which the engine gives the source before the
  device opens and the source applies once it does, or ignores with a
  warning for a device without antenna power. Asked since the start, it
  comes back on at the next opening, after the off. Never saved: the
  engine's `UNSAVED_SETTINGS`, and a `biastee` in a saved record's
  `device_settings` is dropped as an unknown key. Several such settings,
  the other decision left here: all are off at the opening and at the
  release, and `bias_tee` drives one, the receive channel's before the
  device's, one not named for transmission before one that is, then the
  first declared; the log names the others.
- **Shortwave input**, the decision left here: an RTL-SDR's
  `direct_samp` stays a choice in the Advanced section (Off, I-ADC,
  Q-ADC) rather than becoming `hf_input`. The shortwave input's rules (the
  centre brought within the new reach, the RTL2832's AGC, the tuner's gain
  greyed, the range below the tuner's) rest on what librtlsdr does behind
  rtl_tcp; through the module they would depend on how SoapyRTLSDR
  declares its range and treats `setFrequency` in direct sampling, which
  nothing here can read: out of proportion for a receiver that has the
  rtl_tcp entries with the whole behaviour. The source reads the range
  once, at opening: whether the module's range lets a centre below
  24 MHz be asked while `direct_samp` is on is for the owner's check, and
  until then shortwave on an RTL-SDR goes through those entries.
- **Protocol**: version 6 stays (protocol.md, Versions): the new fields
  are optional, an older interface leaves out the settings it does not
  know and ignores the fields, and its gain slider and antenna power
  button keep working, the second press naming an RTL-SDR's 4.5 V.
- **Remote clients** receive the same state and may change the gains, the
  socket, the settings and the antenna power, as they may an RTL-SDR's:
  `engine.LOCAL_SETTINGS` stays `address` alone.
- **The Receiver menu**: "Antenna socket" under the converter for a
  device with several; the Advanced section at the menu's bottom, one
  slider per stage then the settings, each with its description as a
  note; "Tuner gain" for the overall gain; the antenna power's second
  press says "Confirm: power on the antenna socket", without a voltage.
  `advanced.js` (typed) holds the view and builds the controls, made anew
  only when the device's controls change, their values written only where
  they differ; `main.js` wires them.
- **The stand-in** declares stages with ranges, steps and gains at
  opening, an overall spread (SoapySDR's default or a module's), a gain
  mode, sockets, settings of each type, the device's and the channel's,
  refusals, and the order of writes and closes (`events`). Its three
  shapes: `hackrf_one`, `rspdx_r2` and `rtl_sdr`. The RTL-SDR's settings
  are those SoapyRTLSDR 0.3.3 declared on the owner's V3 (keys, names,
  types, values and options; one antenna, `RX`; driver key `RTLSDR`),
  their descriptions and `direct_samp`'s option names as the module's code
  was remembered; the HackRF's and the RSPdx-R2's are remembered, to be
  read on the devices. The RSPdx-R2's were read on 2026-12-04 and the
  stand-in follows them (SDRplay's stages, above).
- **The order of the first settings** at an opening, sample rate,
  correction, then frequency, for which librtlsdr printed "[R82XX] PLL
  not locked!" twice, harmlessly, as its sample rate sets the tuner's
  filters and tunes it to the frequency it holds, none at first: since
  pull request 5 the frequency is asked first as well, then the same
  sequence as before. The first request is best effort, its refusal
  logged at debug level and ignored: a module that takes no frequency
  before its sample rate gets it after, as before, and every device ends
  in the same state. Whether the messages are gone is for the V3's check
  through `driver=rtlsdr`.
- **Not checked on a receiver**: the stand-in only. The owner's V3
  through `driver=rtlsdr` checks the TUNER slider and automatic gain, the
  settings that show (direct sampling, offset tuning, I/Q swap, digital
  AGC) and that `biastee` is the antenna power, off at opening, on at the
  second press, off at release; the HackRF and the RSPdx-R2 the rest when
  they come.
- **Left for later**: I/Q recordings in the device's format (pull request
  5); the package, the service notes and CI (pull request 6); `sdrplay`
  among the searched drivers. The "Tuner AGC" box was enabled for a
  SoapySDR device without a gain mode, whose engine then refused
  automatic gain, saying so: fixed with pull request 5, the source state's
  optional `automatic_gain` (a `soapy` source's alone, null until the
  device opens; absent reads as offered, so that the rtl_tcp sources and
  older engines keep the box as it was) greys the box for such a device,
  unless automatic gain is on, so that it can be turned off.

As built, pull request 5 (I/Q recordings in the device's format:
`soapy.py`'s tap, `recordings.py`'s formats, the engine's `raw_format`);
pull request 6 relies on these:

- **The tap.** The reading thread hands the tap the samples it keeps, as
  the device gives them, in the format the source reads it in, before the
  DC removal and the conversion to complex64: at the same moments as
  rtl_tcp's tap, nothing while the device settles after a change (0.4 s),
  then the new label's centre in use, on the air, and sample rate. It
  copies each kept read into a queue and posts one drain at a time to the
  event loop, which hands the samples to the engine: the engine's
  recording code runs in the event loop, as for rtl_tcp, and its contract
  (`data, centre_hz, rate_hz, joined`) is unchanged. The thread never
  waits for the disk nor for the event loop: once more than a second of
  samples (`soapy.TAP_S`) waits for the event loop, a read's samples are
  not queued, counted in the losses' line ("samples not recorded, the
  event loop behind"), and the next start a new capture. A gap, and so a
  new capture, also follows a new session (an unplugged device back), a
  failed read or an overflow, a new label (retune, correction) and a new
  tap. A tap that raises is left, logged, and the source goes on.
- **Disk falling behind.** The recording's thread writes as soon as
  4 MiB wait (`WRITE_BATCH_BYTES`), so that at 32 or 64 MB/s it does not
  wait for its 1 s tick; the engine stops the recording, `disk`, "the
  disk did not keep up", once more than 2 s of samples at the recording's
  rate and format (`IQ_PENDING_S`), and at least 64 MiB, wait: 128 MiB at
  64 MB/s. Memory stays bounded by that, and the reading thread is never
  slowed: the device's samples, the spectrum and the audio go on.
- **Free space** is checked before each write, against the batch about to
  be written: a write that would leave less than 2 GiB free is not made,
  and the recording stops, `space`. The former check, every second
  whatever was written, could overshoot by a second of samples, 64 MB at
  the highest rate, and more if the thread fell behind; it stays for a
  recording that writes nothing meanwhile.
- **The format** is SigMF's: `ci8` for CS8, `ci16_le` for CS16, `cf32_le`
  for CF32 (`_be` on a big-endian computer, as the samples are the
  machine's), set by the first samples handed (`raw_format`, which the
  source sets before each call) and fixed for the recording: samples in
  another format end it, `receiver`, as another receiver does. rtl_tcp's
  stays `cu8`, its tests as they were.
- **The full scale**, the decision left here: SigMF's core has no field
  for it, and a description in free text is read by no program. A device
  whose integers stop short of their type's full scale (`FULL_SCALES`:
  SDRplay and Airspy at 32767, bladeRF at 2048) gets
  `radiolack:full_scale` in the global object, declared in
  `core:extensions` as `{"name": "radiolack", "version": "1.0.0",
  "optional": true}`, as SigMF asks of any namespace other than `core`:
  readers that do not know it may ignore it, and the samples themselves
  are never rescaled, which would lose the device's bits. A format at its
  type's full scale (CS8 at 128, CF32 at 1.0) writes neither field.
- **Behind an inverted converter** the tap swaps I and Q, as rtl_tcp's
  does, so that the data holds the band as it is on the air, as the
  captures' frequencies are; a swap loses nothing in any format.
- **Names**: unchanged, start, centre frequency and sample rate. The
  format stays out of the name: the metadata gives it, and a name that
  changed with the format would break the list's and the downloads'
  rules for no reader that needs it. The list reads `core:datatype` from
  the metadata's first 64 KiB to compute an I/Q recording's length; a
  recording without readable metadata, or whose datatype the engine does
  not know, lists its size without a length (formerly the length took
  `cu8`).
- **`core:hw`** is the source's `hardware`: "SoapySDR DRIVER", the
  device's hardware key, and the converter, never a serial number nor an
  address. The captures' `core:datetime` is taken when the event loop
  hands the samples, within milliseconds of their arrival.
- **Refusals**: the source's `tap` no longer refuses. The simulated band,
  and a recording at start, stay refused as before. A recording started
  before the device opens takes the sample rate asked, which the opening
  may fit to another: its first samples then end it, `sample_rate`.
- **Protocol**: version 6 stays. No message changes: an I/Q recording's
  format is in its metadata, and the list's `seconds` comes from it.
- **Tests**: `tests/sigmf_check.py` checks every recording the tests
  write against SigMF 1.0.0's rules for the fields Radiolack writes,
  without a dependency; the soapy tests compare each format's data, bit
  for bit, with the samples the stand-in gave.
- **Not checked on a receiver**: the stand-in only. The owner's V3
  through `driver=rtlsdr` checks a `ci8` recording at 2.4 MS/s, the
  RSPdx-R2 a `ci16_le` one with its full scale, the HackRF its `ci8` at
  8 MS/s and what the disk does at 16 MB/s.

As built, pull request 6 (the package's `Suggests`, README.md's
installation and service notes, the manual page):

- **The control file**: `Suggests: python3-soapysdr,
  soapysdr-module-hackrf, soapysdr-module-airspy, soapysdr-module-lms7,
  soapysdr-module-bladerf, soapysdr-module-rtlsdr`
  (`build_deb.SUGGESTS`); `Recommends: rtl-sdr` and `Depends` unchanged.
  The names are those that Debian 12 (its apt), Debian 13, Ubuntu 24.04
  and Ubuntu 26.04 (their package sites) all list, read on 2026-11-18;
  `soapysdr-module-airspyhf` exists on Ubuntu 26.04 only and stays out,
  which README.md says; SDRplay's module is in none.
  `tests/test_packaging.py` pins the field: changing it means reading the
  four systems' indexes again. The description says in a line that other
  receivers are read through SoapySDR, optional; it also gained SAM and
  lost "simplified", which the band plan dropped on 2026-11-16.
- **CI**: unchanged. `package.yml` installs the package with apt's
  defaults, which install no suggested package, and lintian on Debian 13
  reads the new field.
- **Installation** (README.md, SoapySDR, for other receivers):
  `--no-install-recommends` with the one module wanted, which keeps out
  the chain above. On Debian 12, a LimeSDR's device rules are in
  `limesuite-udev`, which `liblimesuite22.09-1` only recommends, so that
  option leaves them out unless named: README.md names it. An SDRplay
  needs SDRplay's API and SoapySDRPlay3, the user's to install.
- **Device rules and the service**, read in Debian 12's packages:
  librtlsdr0's and libhackrf0's give the receiver to `plugdev` (mode
  0660), limesuite-udev's to every user (0666), and libairspy0's,
  libairspyhf1's and libbladerf2's only to the user at the computer's
  seat (`TAG+="uaccess"`), which the service's dynamic user never is. The
  design's assumption, that a module's rules let `plugdev` in as for an
  RTL-SDR, holds for the first two only: README.md's service section
  gives the rule an administrator adds for the others, an Airspy's as
  its example. The unit is unchanged but for the comment on `plugdev`,
  which said that every receiver's rules give it to that group; its
  sandbox's tests are as they were.
- **SDRplay as the service**: not checked. Its closed API talks to
  SDRplay's own service by means not read here; README.md names the
  sandbox settings an administrator would look at (`DynamicUser` and the
  `RemoveIPC` it implies, `PrivateTmp`, `RestrictAddressFamilies`,
  `SystemCallFilter`, `MemoryDenyWriteExecute`, `DevicePolicy`) and the
  ordering after SDRplay's service, without changing the unit.
- **Documentation found out of date and brought up to date**: the manual
  page's modes (SAM), its I/Q recordings (any receiver's, in its format)
  and what a paired device may not do (search for SoapySDR devices, give
  their arguments); README.md's "antenna power comes next" and "its other
  entries are not available yet" in the Receiver list, both delivered
  since.
- **Not checked**: lintian here (not installed: CI's run on Debian 13
  is the check); the device rules on Debian 13 and the two Ubuntus; the
  service with `--soapy` on any receiver.

### Done when

On the owner's laptop, the V3 opened through SoapySDR tunes, plays and
scans as it does through rtl_tcp. With the RSPdx-R2: Radiolack lists it,
tunes from shortwave to 2 GHz, chooses among its antenna sockets, plays a
shortwave broadcast station on the owner's loop with less hiss than the
V3's direct sampling gives, shows its other settings in the Advanced
section, and never powers an antenna socket unasked. With the HackRF One:
Radiolack lists it,
tunes from 1 MHz to 6 GHz, plays a broadcast station, shows a signal above
2 GHz, sweeps a band, records I/Q that opens in another program at the
right frequency, runs as the service with `--soapy`, and never transmits.

### Limits

- Only the RSPdx-R2, the HackRF One and the V3 are checked on hardware;
  other devices work as far as SoapySDR and their modules do.
- SDRplay's module, SoapySDRPlay3 (MIT), needs SDRplay's own closed
  library, its API, version 3.15 or later for an RSPdx-R2 (read on the
  module's page on 2026-11-18), which Radiolack neither ships nor installs:
  the user installs SDRplay's API from SDRplay and builds the module.
  SDRplay tests its Linux installer on Ubuntu's long-term releases only.
- The HackRF's crystal is ordinary: the correction and its calibration
  matter more than with a V3.
- Network devices (SoapyRemote, USRP, PlutoSDR over IP) open through the
  arguments field only.

### Where the milestone stands

On 2026-11-18, after pull request 6:

- **Built**: pull request 1, the spikes (#76, with the reading thread's
  measure, #77); 2, the source and `--soapy` (#78); 3, the Receiver menu's
  devices and the arguments field (#80), followed by the native format's
  fix (#81); 4, gains, antenna sockets, settings and antenna power (#82);
  5, I/Q recordings in the device's format (#83); 6, the package's
  `Suggests`, the installation and service notes (#84).
- **Checked on a receiver**: the owner's RTL-SDR through `driver=rtlsdr`
  on 2026-11-18: it opens, takes its gain and the sample rates, plays WFM,
  is released when no interface is open, and stops. That check found the
  device read in CF32 rather than its native CS8, the format table going
  by the device's own driver key: fixed by #81.
- **Not yet checked**: the correction on a carrier (Calibrate through
  SoapySDR); pull request 4's gains and settings, the Advanced section and
  the antenna power; an I/Q recording; the service with `--soapy`; the
  RSPdx-R2 and the HackRF One altogether. `sdrplay` joins the searched
  drivers only once `tools/check_search.py sdrplay` has run with SDRplay's
  API and module installed. Done when is therefore not yet met.

On 2026-12-04, with the RSPdx-R2 plugged in on the owner's laptop:

- **Checked on the receiver**: `tools/check_search.py sdrplay` found it
  without making a socket, once its trap replaced the system log, so
  `sdrplay` joined the searched drivers, last; its declarations, read
  through SoapySDR, which the stand-in now follows; and 8 MS/s read for a
  minute without losing a sample (`tools/measure_reader.py`), which
  confirms the rates offered. SDRplay's service was kept off the network
  meanwhile (README.md, Installation).
- **Found**: the overall gain of an SDRplay, SoapySDR's sum of its
  reductions, is less gain as it rises; and `rfgain_sel` shows in the
  Advanced section beside `RFGR`, the same LNA state twice. Both are for
  the owner's checks of the gains and settings to decide.
- **Not yet checked**: the RSPdx-R2 in Radiolack itself, its gains,
  antennas, settings, correction and antenna power, which the owner's
  acceptance checks take; the HackRF One.

The same day, the owner's acceptance checks P6 to P11, P13 and P14 passed
on the RSPdx-R2 with 0.30.1, P12, its correction, waiting for a clear
spot. The owner then decided both findings:

- **The overall gain runs as a gain**: for a driver of
  `soapy.REDUCTION_DRIVERS`, `sdrplay`, the source's `gain_db` is the
  mirror of SoapySDR's overall gain within its range, `low + high -
  value`, both ways, so that the highest, 66 dB on the RSPdx-R2, is the
  stages' least reduction. The stages keep their own values, reductions
  under their names. A gain saved before the change reads as its mirror.
  Since 2026-12-05 the source spreads it itself, IFGR first, then RFGR,
  each within its range, as SoapySDR does when every stage holds what it
  is asked: SoapySDR's spread hands a stage what remains less the gain
  the previous one reads back, and an RSPdx-R2 whose IFGR read back 50 dB
  as its automatic gain had written it got RFGR -30, stored by the module
  as LNA state 226, which the API refused (`OutOfRange`).
- **`rfgain_sel` is left out** (`soapy.LEFT_OUT_SETTINGS`): `RFGR` sets
  the same LNA state.

## 2. Listening tools

Goal: what shortwave listening lacks after Coverage and precision: a zoom
that goes on to a few hertz per bin, synchronous AM, a notch and a noise
blanker. The notch and the blanker come back to the Radio menu, which
dropped them as dead controls on 2026-11-15.

### Decisions

- **The zoom goes on**: below the widest spectrum's limit, the spectrum
  and the waterfall pass to a fine spectrum of the VFO's channel, without a
  panel of its own, as the owner chose over an inset.
- The notch is automatic, one box. The blanker is one box.

### Design

- **Fine spectrum.** The engine computes an FFT of 8192 bins of the VFO's
  channel, before the demodulator: 5.9 Hz per bin at the channel's 48 kHz
  (39 Hz in WFM), about ten frames a second, each the mean of those since
  the last. It sends them, as a binary frame of a new type with the
  spectrum frames' header, to the interfaces that asked
  (`{"type": "fine", "on": true}`), and computes nothing when none did.
  Paired devices get 2048 bins, each the highest of those it groups.
- **Deep zoom.** Once the view is narrower than 48 bins of the wide
  spectrum and lies within the fine spectrum's cover, 0.4 times the
  channel's rate on each side of the VFO (19.2 kHz), the interface asks for
  the fine frames and draws them in the spectrum and the waterfall. The
  finest view becomes 16 fine bins, 94 Hz. Panning past the cover, or
  zooming out, returns to the wide frames. The waterfall keeps a history
  for each, at its own resolution; the fine one starts empty and realigns
  when the VFO moves, as the wide one does when the span moves. The cover's
  edges take the lit window's decor, and Display's resolution line says
  which spectrum shows.
- **SAM**, a mode beside AM with AM's filter widths: a band-pass 80 Hz
  wide follows the strongest line within 1 kHz of the VFO, the channel is
  turned by that carrier's phase, and its real part is the audio. Under
  10 dB of carrier over the noise it detects the envelope, as AM, and the
  state says that it has no lock. It is computed block by block, without a
  loop per sample. The band plan still names AM: SAM counts as AM for the
  mode that the plan chooses, so tuning within AM ranges keeps SAM.
  Bookmarks and recordings take it.
- **Notch**, in AM, SAM, USB and LSB: in the audio, lines at least 15 dB
  over their surroundings, at most 30 Hz wide and steady for half a
  second, between 100 Hz and 5 kHz, are removed, four at most, through the
  audio filter's response, and released a second after they stop.
- **Noise blanker**, on the samples that go to the VFO's channel, never on
  the display, which shows what is received: samples over six times the
  block's median magnitude are zeroed, with two samples on each side.
- The demodulation state gains `notch`, `blanker` and SAM's lock; they are
  saved with the receiver's settings, and shared by every interface, as the
  mode is.

### Spike, first pull request

Each tool on the owner's laptop at 2.4 MS/s. Together they may add 6% of
one core, 1.5% each, as the planning session set the shares. A tool over
its share is reworked once; still over, it is kept and its measured cost
documented, as the owner decided on 2026-11-16 ([`scoping.md`](scoping.md),
Decisions).

Measured on 2026-11-17 ([`scoping.md`](scoping.md), spike 8, with the
tables), with `tools/measure_listening.py` and the prototypes of
`tools/listening.py`, which pull requests 2 to 5 start from: on the
owner's laptop (Intel Core i7-7500U, Python 3.11, NumPy 1.24), the engine's
processing of one receiver at 2.4 MS/s, the VFO in AM, takes 12.5 to 13.9%
of one core. Added to it, the median of seven runs:

| Tool | First version | After its rework | Rule |
| --- | --- | --- | --- |
| Synchronous AM | 2.14% (1.48 to 3.45) | 1.00% and 1.01% | reworked once, within its share; 1.58% in a third, busier measure, kept with that cost |
| Automatic notch | 0.46% | 0.43% and 0.37% | within its share |
| Noise blanker | 4.60% (3.50 to 5.95) | 1.40% and 1.54% | reworked once, at its share: kept, with this cost |
| Fine spectrum | 0.52% | 0.36% and 0.42% | within its share |
| The four together | 7.90% | 3.16% and 3.27% | within 6% |

The first version's figures are those of a measure made under the same
load as the reworked version's two (load average about 2 on four logical
processors); a measure made earlier under heavier load (about 7) gave
2.93% and 5.83% for the two tools reworked, against a baseline of 18.9%.

As built, where the prototypes left a choice open or showed a point of
this section wrong; pull requests 2 to 5 rely on these:

- **SAM holds its carrier.** "The strongest line within 1 kHz" finds the
  carrier, but cannot follow it: in a selective fade, where the carrier
  falls below its sidebands, a sideband's steady line outgrows it, and the
  prototype jumped to it. Once locked, the search keeps to the band-pass,
  40 Hz on each side of the carrier followed; it searches the whole 1 kHz
  again only without a lock.
- **SAM's lock.** Every 0.1 s, an FFT of 4096 samples of the channel
  (11.7 Hz per bin at 48 kHz, Hann): the carrier's power is that of the
  five bins of its main lobe, less the noise in them; the noise is the
  median of the bins within 1 kHz over ln 2, scaled to 80 Hz. Under 10 dB,
  no lock, and the envelope as AM, the switch made at a block's start; a
  short crossfade there is for pull request 2.
- **SAM's band-pass is three moving averages in cascade**, of 439 samples
  each at 48 kHz, by cumulative sums: half gain at 40 Hz, at least 39 dB
  down from 100 Hz, where AM's audio starts, a lag of 657 samples. A Kaiser
  filter of 1441 taps through `dsp.FftFilter`, the first version's, took
  more than half of SAM's time and put it over its share. Within AM's audio path
  delay of 720 samples (10 ms of squelch and a 5 ms fade), the rest is a
  plain delay: SAM keeps AM's delay, and the squelch's gate stays in step.
- **SAM's audio**: the real part of the channel turned by the carrier's
  phase, less the carrier's amplitude, over a level that follows the
  carrier's mean amplitude at once when it rises and falls at the SSB
  AGC's 10 dB a second. Unfaded, it plays as loud as AM; a carrier that
  fades alone leaves the sidebands' audio as it is, where the envelope
  folds.
- **A notch through the audio filter's response is wider than the line.**
  The audio filter's transition is 60 Hz: a zero 30 Hz wide in its
  response would take a few decibels off the line. Each notch zeroes the
  line's 30 Hz and half the transition on each side, 90 Hz in all, which
  removed a whistle by more than 50 dB and a voice-like sound around it by
  less than 0.1 dB on test signals (the tests ask for 20 dB and 1 dB). The filter keeps its length, so a notch
  costs no filtering; computing the taps takes about 2 ms, when a notch
  comes, goes or follows its line by 5 Hz or more. `demod.audio_taps`
  gains the notches.
- **The notch reads the detector's output**, at 48 kHz before the gate and
  the audio filter, so that a notched line is still seen while it lasts:
  every 0.1 s, an FFT of 8192 samples (5.9 Hz per bin, Hann). "At most
  30 Hz wide": the line's level falls by 15 dB within 17.6 Hz on both
  sides; "its surroundings": the median of the bins within 300 Hz beyond
  that; "steady": found within 9 Hz at every analysis for half a second.
  The release comes 1.0 to 1.2 s after the line stops, as the analysis's
  0.17 s still holds it for a while. On AM's envelope a heterodyne gives a
  second, weaker line at twice its pitch, which is notched too.
- **The blanker's median is taken from every 16th sample**, 5000 of a
  block at 2.4 MS/s, which estimates the block's median within about 1% for
  noise; the impulses are sought in the samples' real and imaginary parts,
  and only those over the limit over the square root of 2 have their
  magnitude computed. A whole block's median took most of the first
  version's time. The figure is the worst case, impulses in every
  block (100 a second): a block without them is given back as it is,
  without a copy. An impulse at a block's start does not reach back into
  the previous block, two samples (0.8 µs) at most. It acts on the samples
  that the demodulator receives, after the display's FFT has read them, so
  that Calibrate's carrier measure, which taps the channel, reads the
  blanked samples too.
- **The fine spectrum reads the front filter's output**, the 48 kHz before
  the channel filter: the channel that Calibrate's tap gives is the mode's
  passband only. The demodulator gains a second tap. The cover's edges,
  19.2 kHz from the VFO, lie in the front filter's transition: flat to
  16 kHz, 0.8 dB down at 18 kHz and 3.1 dB at 19.2 kHz. Kept as designed:
  the lit window's decor marks the edge, and narrowing the cover to 16 kHz
  would shrink the deep zoom for a level that only the last 3 kHz lose.
  In CW the channel's 0 Hz is the VFO less the CW pitch, which the frames'
  labels take into account.
- **The fine spectrum's FFTs**: Hann, not the wide spectrum's
  Blackman-Harris, whose main lobe, 4 bins (23 Hz) on each side, merges
  two carriers 20 Hz apart, which Hann shows apart. One FFT every 4800
  samples at 48 kHz, overlapping, each a frame; at WFM's 320 kHz one every
  8192 samples, a frame the mean of about four. At 320 kHz the prototype
  alone took 0.7% of one core, against 0.2% at 48 kHz; the engine's
  processing was measured in AM only.

As built in pull request 2, SAM, where it departs from the prototype or
settles what it left open:

- **SAM lives in `demod.py`**: `CarrierSearch` finds the carrier and holds
  the lock, `SyncDetector` follows it, `MovingAverages` is the band-pass;
  `tools/listening.py` keeps no copy, and `tools/measure_listening.py`
  measures SAM as the VFO's mode, which puts it where the prototype was,
  in place of AM's detector, with the search on the channel.
- **The search belongs to the demodulator**, not to the detector, and runs
  in SAM whether or not an interface asked for audio, so that every
  interface learns the lock: an FFT of 4096 samples every 0.1 s.
- **A lock gained waits for the band-pass.** Before a lock, the turn runs
  at the latest carrier found, 0 Hz at first, and the band-pass holds what
  that leaves of the carrier; the carrier found takes the band-pass's span,
  1315 samples (27 ms), to fill it. The prototype switched at once, and on
  a test station its audio leapt to 27 times full scale, before the audio
  filter, in the block after its first lock. SAM now gives the envelope
  until the span has passed, a block at 2.4 MS/s.
- **The level after a lock gained** starts from the larger of the
  carrier's mean amplitude and the channel's, which is AM's level, then
  follows the carrier as designed. The prototype's level rose across the
  block from what the band-pass held before the lock, too loud for that
  block; and a lock gained during a fade of the carrier alone would start
  from the faded carrier, far louder than AM.
- **The switch between the detectors** fades linearly over 5 ms, the
  squelch's fade, from one output to the other: both have AM's delay, so
  they are in step, and the audio moves no more from one sample to the
  next than either output does, plus their difference spread over 240
  samples. A test switches by hand in a selective fade, where the two
  differ by more than 0.2 of full scale, and checks that bound and that
  the step stays under a third of their difference.
- **The lock goes by half a second, and holds a little lower.** One
  search's margin scatters by 1 to 2 dB around the carrier's: by the
  design's 10 dB alone, search by search, a carrier at 10 dB gained and
  lost the lock five times a second, and one at 12 dB once a second. The
  lock goes by the mean of the latest five searches' margins, gained from
  10 dB and lost under 7 dB, which leaves under one change a minute from
  8.5 to 12 dB. A lock is then gained 0.2 s after a carrier comes. The
  demodulation state follows, and goes to the interfaces only when it
  changes.
- **A lock holds through a fade** (after 0.15.0, on real stations). On
  shortwave broadcast stations, on 2026-11-18, a V3 in direct sampling on
  a small loop: locked without a change on strong stations, but on one
  whose carrier fades around the lock's level the mean alone gained and
  lost the lock 52 times in 90 s. A lock is now lost only once that mean
  stayed under 7 dB for 15 searches in a row, 1.5 s, about 2 s after a
  carrier goes, and through a weak search the carrier stays where it was
  found. In alternate runs of 25 s on four stations, the changes fell from
  55 to 14, and to none on the station that had 10 and 6. A synthetic
  carrier fading across the level every other second reproduces it in the
  tests.
- **The plan's AM.** The interface's `planMode` (bandplan.js) gives SAM
  where the plan names AM and the VFO is in SAM: a range tuned into, a
  known frequency or a channel pressed, and the mode of a bookmark added
  from the plan, the History or the spectrum's menu.
- **Its cost** is the prototype's. The measure's tool, run before and
  after the move on the owner's laptop under a far heavier load than
  spike 8's, its baseline about twice as long, gave SAM 2.35% of one core
  over a baseline of 27.17% before (load average 4.2, 9.0 at the end) and
  2.94% over 25.76% after (8.5, then 7.3): a twelfth, then a ninth. The
  other tools, unchanged, rose as well (the four together from 7.63% to
  8.52%), and the detector with its search, timed in turn with the
  prototype's on the same channel, takes the same time within 1%: the
  difference is the load's.

As built in pull request 3, the notch, where it departs from the prototype
or settles what it left open:

- **The notch lives in `demod.py`**: `AutoNotch` is the prototype's,
  which now says whether its notches changed, and `audio_taps` takes the
  notches; the audio path holds the notch, reading its detector's output
  before the squelch's gate. `tools/listening.py` keeps no copy, and
  `tools/measure_listening.py` measures it as the VFO's setting.
- **Where the taps are computed**: in the audio path, in the worker thread
  that processes the engine's block, never in the event loop. A change
  takes 3 to 5 ms there with the fade below, measured on the owner's
  laptop, against a block of 33 ms of signal at 2.4 MS/s and the 150 ms
  that each interface keeps buffered: it never stalls the audio.
- **No click at a change.** The filter keeps the samples it remembers, so
  new taps would take over between two samples and the audio would step by
  what they remove, up to the line's amplitude. A copy of the filter keeps
  the old taps for 5 ms, the squelch's fade, and the audio fades linearly
  from its output to the new one, in step: from one sample to the next it
  moves no more than either does, plus their difference, the removed line,
  spread over 60 samples. A test checks that bound at a change and at the
  notch turned off, against the same taps switched at once.
- **The setting and the state.** `notch`, off by default, is a
  demodulation setting, saved with the receiver's and kept across modes,
  acting in AM, SAM, USB and LSB only; a bookmark carries only its mode, as
  before. The state's `notch_lines` is the number of lines removed now
  while the notch acts, null otherwise: enough to tell the user that the
  notch works on what is heard, and it changes at most when a notch comes
  or goes, while the frequencies would change each time one moves. It
  counts only while audio is made, for an interface or a recording,
  since the notch reads the audio path.
- **"The strongest" is the highest over its surroundings**, the margin the
  analysis measures, not the line's level: a weaker whistle in a quiet part
  of the audio counts before a stronger one inside the voice. A notched line
  keeps its notch while it lasts, whatever comes after.
- **Steady means found at every analysis.** A single miss starts the half
  second again, which keeps keyed tones (Morse from 12 to 30 words a
  minute), tones held a quarter of a second, a vibrato and beeps of 0.4 s
  out of the notch, as the tests check. The cost: a voice's harmonic that
  crosses a whistle during its first half second makes it wait a little
  longer, 1.1 s from its start in one test against 0.6 to 0.7 s otherwise.
- **Calm at the threshold.** A line found by about a quarter, half or three
  quarters of the analyses changed the taps once a minute at most, in nine
  minutes of noise: gained only after half a second found every time,
  held while it is found once a second, and read before the filter, the
  notch neither comes and goes nor moves.
- **Its cost.** The measure, run before and after the move on the owner's
  laptop under a light load (load average 0.7 to 1.4), gave the notch
  0.32% of one core over a baseline of 10.64% before, and 0.48% over
  11.13% and 0.50% over 10.89% after: a thirtieth, then a twenty-second of
  the baseline, against spike 8's 2.9 to 4.1%. Timed in turn on the same
  blocks, the prototype added 0.42% and the package's notch 0.47%, over
  10.41%: the fade, a copy of the filter and one block filtered twice at
  each of the scene's four changes in ten seconds, adds about 0.05%, and
  the rest of the difference between the measures is theirs.

As built in pull request 4, the noise blanker, where it departs from the
prototype or settles what it left open:

- **The blanker lives in `demod.py`**: `NoiseBlanker` is the prototype's,
  with the two bounds below and a count, and the demodulator runs it on
  the samples it receives, after the display's FFT has read them, where
  the prototype was measured, while the demodulation settings' `blanker`
  is on. `tools/listening.py` keeps no copy, and
  `tools/measure_listening.py` measures it as the VFO's setting, and
  without the scene's impulses with `--without-impulses`.
- **Every mode, WFM included.** Nothing argued against WFM: broadcast FM's
  envelope is steady and never crosses six times the median, and a
  station's neighbours in the span cross it no more. On impulses over a
  weak signal the tests take the audio's error down by more than 15 dB in
  each of the seven modes (21 to 60 dB on the test signals), while a
  signal without impulses comes out the same sample for sample.
- **A strong signal is not an impulse.** The rule alone blanks a strong
  signal that fills less than half a block, whose median is then the
  noise's: a carrier keyed on during a block lost every sample it had
  there, up to 16 ms. Two bounds, which the tests check on a carrier keyed
  abruptly 7 ms in 23 at 34 dB over the noise, an AM station at full
  modulation, with a tone and with a voice-like sound, and a broadcast FM
  station with three neighbours, none of which loses a sample: samples
  over the limit whose zeroed spans touch make one impulse, and one that
  spans more than 16 samples is a signal, left as it is; and a block where
  the impulses would zero more than 2% of its samples, or more than one
  impulse's reach in a block of fewer than 1000, is left whole. The
  fraction blanked is then at most 2% of a block, plus the two samples
  that an impulse at the end of the block before reaches; a strong signal
  that starts within the last 16 samples of a block, or ends within the
  first 16 of one, loses those and two more, 7.5 µs at 2.4 MS/s.
- **Across blocks**, as the prototype: an impulse at a block's end zeroes
  the next block's first two samples; one at a block's start does not
  reach back into the block before, which the channel's filters took
  already. Reaching back would delay every block by two samples, and copy
  every one, where a block without an impulse is not copied.
- **Calibrate's measure and the driver's check take the channel
  unblanked.** Where the prototype sat, they read the blanked samples. A
  measure must not change with a listening setting: blanking leaves a
  carrier where it is, but impulses raise the noise within the filter, and
  blanking them raised a measured margin by about 9 dB in the tests,
  enough for the same carrier to pass the measure's 20 dB with the blanker
  and fail it without. While the blanker is on and a measure or a check
  runs, the demodulator keeps copies of its front and channel filters,
  made at the first block blanked since the measure began, which filter
  the samples as received for the measure: a second pair of filters for
  the measure's few seconds, or the check's ten. Until a block is blanked
  the measure takes the channel itself, which is then the same. The tests
  check the measure's channel bit for bit against the blanker off, from
  the block after the copies' first (that block's filters remember the
  blanked block before the measure, a few hundred microseconds), and
  through the engine a measure's margin and every point of a check
  within 1 dB and 1.5 dB of the measure without the blanker, while the
  blanked channel's would be 8.7 and 9 dB higher. (Since pull request 5
  the front filter's copy is a filter of the samples zeroed alone, and the
  measure's channel the same within rounding: below.)
- **What takes the blanked channel**: the channel level, the S-meter and
  the squelch, which crackle no longer opens; SAM's search, the notch's
  analysis, the audio and its recordings. The memory scan holds on a
  channel while the VFO's squelch is open, which crackle then no longer
  holds; its search of the channels, as detection and the display, reads
  the spectrum of the samples as received, as do the I/Q recordings.
- **The state's `blanker_impulses`**, null while the blanker is off, is
  the impulses zeroed in the latest second of samples, the whole blocks
  that make it up scaled to a second: a count rather than a flag, which
  tells the user how thick the crackle is and that the blanker catches
  it, and a second rather than a block, so that the state changes at most
  once a second. It is found with or without audio, as the blanker acts
  on the channel itself. Over 60 s of samples at 2.4 MS/s through the
  demodulator, impulses every 10 ms, the measure's, changed it once, from
  0 to 100, and impulses every 7.3 ms, out of step with the seconds,
  once too, from 0 to 137: the count scaled to a second rounds away the
  impulse more or less that a second's blocks catch. Random crackle can
  change it every second, never more often.
- **Its cost** is spike 8's. The measure, run on the owner's laptop
  before the move under a light load (load average 0.5 at the start, 1.3
  at the end), gave the prototype 1.24% of one core over a baseline of
  11.28%, an eleventh; after it (0.4, then 1.5), the package's blanker
  1.38% over 11.02%, an eighth, against spike 8's 1.40% over 12.54% and
  1.54% over 12.71%. The impulses' grouping and the count add little to
  the prototype's work, within what the runs spread. Without the scene's
  impulses, the usual case, the blanker added 0.90% over 10.96% (load
  average 1.5 to 1.6), a twelfth: the median and the search for impulses
  remain, the copy of the block goes. The tables are in the pull
  request.

As built in pull request 5, the fine spectrum in the engine and the
protocol, where it departs from the prototype or settles what it left
open, and what pull request 6 needs to draw it:

- **The fine spectrum lives in `fine.py`**: `FineSpectrum` is the
  prototype's, which starts again at another key, and `encode_fine`
  makes the frame. `tools/listening.py`, which held no other prototype
  any more, is gone (the history keeps it), and
  `tools/measure_listening.py` measures the package's fine spectrum as
  the engine gives it a block, coded and encoded as the frames are.
- **Computed only while asked**: the engine makes the spectrum when the
  first interface asks (`{"type": "fine", "on": true}`), drops it with its
  partial mean when none does, and the demodulator's `front_tap` exists
  only then; without it a block's processing is unchanged, filter for
  filter, as a test counts. One spectrum serves every interface, with one
  sequence; a remote client's frames take 2048 bins, each the highest of
  the four it groups, and it gets every frame, about 0.17 Mbit/s. A slow
  client keeps the latest two.
- **A frame never mixes two settings.** Each block gives the spectrum a
  key: the count of the source's changes (a switch of source included),
  the VFO's frequency and mode, DC removal, the samples' centre in use
  and rate, and `rate_scale`. Another key drops the samples and the
  partial mean and starts again; and as the block is processed in a
  worker thread, its frames are dropped if the engine's setting changed
  meanwhile, or the spectrum was dropped and made again. The filter width
  is not in the key: the front filter does not depend on it.
- **The samples as received, cheaply.** With the blanker on, the
  prototype read the blanked front. A copy of the front filter fed the
  samples as received, as pull request 4 did for the measure, took 5.2%
  of one core over the blanker alone, as much as the front filter itself,
  which is half the engine's processing: over the fine spectrum's 1.5%.
  Reworked once: the filters are linear, so the samples as received
  filter to the blanked samples' output plus that of the samples zeroed
  alone, a few in a block. `FftFilter.process_sparse` filters those: only
  the segments that read one, and of each only the bins that the output
  takes, by a direct transform while the samples are few (an FFT beyond
  that), the same within rounding as `process` on the samples with their
  zeros, and the blanker gives the indices it zeroed. Calibrate's measure
  and the driver's check take it too, for their channel: the same within
  rounding as the blanker off, no longer bit for bit, which the tests now
  check to a millionth of the largest sample and a carrier to a
  microhertz; a fine frame's codes may differ by one in a few bins in ten
  thousand, a level on a code's edge.
- **Its cost.** Measured on the owner's laptop, seven runs each, under a
  light load (load average 0.6 to 1.1); spike 8's figures above stay as
  they were. Before the move, the prototype added 0.29% of one core over
  a baseline of 10.46%, reading the blanked front, and the four tools
  2.79%. After it, with the copy of the front filter, the fine spectrum
  added 0.40% over 10.45%, and 5.20% over the blanker alone with the
  blanker on, the four 7.70%; after the rework, 0.52% over 10.30%, a
  twentieth, 1.19% over the blanker alone with the blanker on, and the
  four 3.76%, about a third, with the scene's impulses in every block,
  the worst case. Without them, the usual case, 0.42% over 11.35%, 0.47%
  over the blanker, and the four 2.52%, a fifth. The fine spectrum alone
  costs more than the prototype as the measure now codes and encodes each
  frame, as the engine does; with the blanker it adds what filtering the
  samples zeroed costs, about 0.2 ms a block, most of it NumPy's calls
  rather than arithmetic. The tables are in the pull request.
- **What pull request 6 needs.** The frame: the spectrum frames' header,
  kind 3, version 1, flags 0, no level and no squelch (NaN), the levels
  coded as the spectrum frames' (the same `level0` and step), 8192 bins,
  or 2048 for a remote client; the hello's `spectra` lists `fine`, and
  `EngineStream.setFine(true)` asks for the frames, again after a
  reconnection, `onFine` receives them decoded (`decodeFine`).
  The centre is the frequency on the air of the channel's 0 Hz, bin
  `n / 2`: the VFO, and in CW the VFO less the CW pitch, 700 Hz, so the
  VFO lies 700 Hz above the frame's centre; both that distance and the
  width are scaled by the receiver's `rate_scale`, and the width is the
  channel's rate on the air, 48 kHz or WFM's 320 kHz, within 0.5% at an
  unusual sample rate. The cover is `FINE_COVER`, 0.4 of the width on
  each side of the centre, not of the VFO: in CW it reaches 700 Hz
  further below the VFO than above. Within it the front filter is flat to
  16 kHz, 0.8 dB down at 18 kHz and 3.1 dB at the edge, 19.2 kHz; in WFM
  within 0.1 dB to 128 kHz; beyond it the bins show the filter's
  stopband, which the interface must not draw as the air. About ten
  frames a second, one every tenth of a second of the channel's samples
  (one FFT of 8192 each at 48 kHz, overlapping; three or four averaged in
  WFM). After any retune,
  a step, a mode or a change of the receiver's settings, the first frame
  comes 0.17 s later at 48 kHz (0.1 s in WFM), and while the VFO moves
  block after block, as in a drag, none comes: the waterfall's fine
  history should wait rather than stretch. Nothing comes either while
  the VFO's channel receives nothing (outside the span, WFM below
  320 kHz, a receiver slower than the channel). The level of a carrier
  on a bin reads within 1 dB of the wide spectrum's in the tests; two
  carriers 20 Hz apart show apart in every mode.

As built in pull request 6, the deep zoom in the interface, where it
settles what the design left open:

- **The decisions in typed modules.** `deepzoom.js` decides when the
  interface asks, which spectrum shows, the cover, the narrowest view and
  where a frequency lies among a frame's bins; `history.js` keeps a
  spectrum's frames (trace, peak hold, waterfall lines with their time and
  centre), one for the wide spectrum and one for the fine; `waterfall-gl.js`
  holds a history for each, and draws a line within a window of its bins,
  so that the fine lines' stopband never shows. `tests/test_deepzoom.py`
  runs the first two in Node, skipped where Node is missing; main.js wires
  them. The protocol stays at version 6.
- **The switch.** The interface predicts the cover from the VFO and the
  mode, before any frame: the frame's centre, the VFO or 700 Hz below it
  in CW, and its width, 48 or 320 kHz. It asks once the view is narrower
  than 48 wide bins and lies wholly within the cover, and stops once the
  view is 72 wide bins wide, one key's zoom step past 48, or the cover
  takes less than half of it, so that the view never flips at one width or
  one edge. On a paired device, 48 wide bins (56 kHz) are wider than the
  cover (38.4 kHz): the cover alone decides there. A hidden page never
  asks; the wide frames go on feeding the wide history, as before.
- **What shows.** The fine spectrum shows once a frame came since the
  asking began and that frame's cover takes at least half the view;
  otherwise the wide spectrum shows, at its own bins: before the first
  frame, about 0.17 s, and after a long move of the VFO until the next
  frame. Each is drawn at its own frames' centre, never at the VFO's. The
  automatic scale and the noise floor follow the spectrum shown, and snap
  to it at the switch rather than glide.
- **The narrowest view** is 16 bins of the spectrum it may show: 94 Hz,
  625 Hz in WFM, 375 Hz on a paired device. A view narrower than the wide
  spectrum's narrowest, 4.7 kHz at 2.4 MS/s, must lie within the cover:
  zooming in from a view elsewhere stops at 4.7 kHz, a narrow view dragged
  past the cover stops at its edge, and the view never jumps to the cover.
  A narrower view widens by itself only when it must: to 625 Hz on a change
  to WFM, to 4.7 kHz when the fine frames can no longer come (an engine
  without them after a restart, the VFO outside the span, a receiver
  slower than the channel).
- **The fine waterfall** starts empty at each asking, rather than show
  lines from an earlier zoom; slides when the VFO moves by less than its
  width and starts again otherwise, on a lost stream and on another
  source. Its lines repeat the latest frame for at most 150 ms, against
  250 ms for the wide one, as its frames come every 0.1 s, then wait.
- **The wide spectrum moved by half a bin**: it drew bin i from its low
  edge, 146 Hz high at 2.4 MS/s, whereas the protocol centres it there;
  the deep zoom would show the shift. Both spectra and both waterfalls now
  draw bins at their centres.
- **The readout** gives the hertz once a pixel spans less than 10 Hz, the
  fine spectrum's level under the pointer, and "beyond the fine spectrum"
  within the span but outside the cover.
- **A 1 Hz step**, at 94 Hz across, moves the VFO's line about 13 pixels
  on a window 1280 pixels wide, and the fine bins with it, as the frame's
  centre follows the VFO; a carrier stays at its frequency on the air. The
  browser tests check that a bin's edge moves 1 Hz while two carriers
  20 Hz apart stay apart at their frequencies.

### Pull requests

1. The spike and its figures.
2. SAM.
3. The notch.
4. The noise blanker.
5. The fine spectrum in the engine and the protocol.
6. The deep zoom in the interface.

### Done when

On shortwave, on the owner's receiver: SAM holds a fading broadcast
station without the distortion AM gives; the notch removes a whistle on a
voice; the blanker thins a crackle; and the zoom goes on to less than
100 Hz across, where a 1 Hz step moves a carrier visibly.

### Limits

- The fine spectrum covers 19 kHz on each side of the VFO, no more.
- The notch does not act in CW, where the signal is a steady tone, nor in
  NFM and WFM.
- The blanker's threshold is fixed, against the median of the whole span
  that the receiver takes in; it removes impulses of 16 samples at most,
  in blocks where they take 2% of the samples at most, and nothing of a
  steady noise.

Set aside: a manual notch, a blanker strength, SAM on one sideband, noise
reduction.

## 3. Automatic calibration

Goal: the correction found by Radiolack, on the standard-frequency
stations that the band plan marks `reference`.

### Decisions

- **On demand only**: a button in the Calibrate dialog; the owner applies
  the result. No option at start.
- **Standard-frequency stations only**: no mobile network, no GPS.

### Design

- **A run**, by the engine, like a scan: the stations within the
  receiver's reach, twelve at most, lowest first. At each it tunes, waits
  for the settling, and measures the strongest carrier within 200 ppm of
  the station, 2 kHz at most, twice, as the calibration tool does. It then
  brings the receiver and the VFO back, as the sweep does.
- **Result**: for each station received, the carrier and the correction it
  implies. The proposal is the median of those that agree within 0.3 ppm:
  it needs two stations, or one alone at 30 dB or more, which the dialog
  flags. Otherwise it proposes nothing and says that no station was
  received, to try at another hour or to check the antenna.
- **What it stops and refuses**: it stops a scan, as tuning by hand does;
  it does not start while a recording runs, nor with a converter set, whose
  oscillator would pass for the crystal's error, nor on a source without a
  correction.
- **Protocol**: a `calibration` state for every interface (the run, its
  progress, its results, its proposal), since the receiver is shared, and
  start and stop commands. Apply is the ordinary correction.
- **Fixed with pull request 1** (protocol.md, the calibration state): the
  receiver tunes a quarter of the sample rate below a station, or above
  it, clear of the DC residue and of the span's edges; the VFO goes onto
  the station in AM, its filter 2.5 windows wide; a station whose
  carrier is not measured within 6 s gives none. "Agree within 0.3 ppm"
  is the largest group whose corrections lie within 0.3 ppm of each
  other: two such groups that share no station propose nothing, and of
  overlapping ones the tightest proposes. "One alone" is the only station
  received. Without a proposal the state says why: no station, one too
  weak, stations that disagree, or a correction beyond ±100 ppm. A change
  of the gains, `rtl_agc`, antenna power, antenna socket or DC removal
  leaves the run going; any other change of the source's settings, or of
  the VFO's frequency, mode or filter, stops it, the receiver and the VFO
  coming back before the change applies. A stopped run proposes from
  what it measured; one stopped by a change, a scan, a recording or
  another receiver proposes nothing. While it runs, a carrier's measure
  waits and a driver's check is refused.
- **Fixed with pull request 2**: the dialog's section "On the stations"
  above the measure on a known carrier, with its button, a table of the
  stations (the carrier's offset, its margin and the correction, those
  outside the proposal's group greyed), the proposal and "Apply the
  proposal"; the run goes on when the dialog closes, and the Receiver
  menu says while it runs. Choosing another receiver forgets the latest
  calibration, whose proposal was for the receiver before.

### Pull requests

1. The run, its state and its commands, on the fake rtl_tcp, which gains
   carriers on reference frequencies and a crystal error.
2. The dialog and README.md.

### Done when

On the owner's V3 with its shortwave antenna, a run finds at least two
stations when propagation allows, proposes a correction, and a second run
after Apply proposes a change under 0.1 ppm.

### Limits

- Which stations come in depends on the hour and the season; some days
  none does.
- The ionosphere moves a carrier by up to about 1 Hz: the result is good
  to about 0.1 ppm.
- A V3 in direct sampling does not reach the long-wave stations, below
  500 kHz.
- It measures the crystal: on the tuner, a centre frequency's PLL error is
  not in it.
- A device nearby whose oscillator's harmonics fall within a station's
  window passes for the stations: most standard frequencies are multiples
  of 2.5 MHz, and all the harmonics of one oscillator imply the same
  correction, so they agree as true stations do. Seen on 2026-11-24 with
  the V3 indoors: lines at 10 and 15 MHz, 42.6 ppm below, proposed 38 ppm
  where broadcast carriers gave -4.6. Decided that day: the dialog warns
  when a proposal moves the correction by more than 10 ppm, more than a
  crystal drifts, as the measure on a known carrier already did, and
  sends the user to a broadcast carrier; nothing tells such lines apart
  automatically (checking the proposal against broadcast carriers is the
  fix, should it come back).

## 4. Band plans for other regions

Goal: the Americas, Asia-Pacific, and France, beside Europe.

### Decisions

- **The region is the engine's setting**, shared by every interface: it is
  where the receiver is. Europe unless chosen otherwise.
- The FM de-emphasis and the channel spacings follow the plan.

### Design

- **Files**, in format 2: `bandplan-americas.json` (ITU Region 2),
  `bandplan-asia-pacific.json` (Region 3), `bandplan-france.json`.
- **A plan's `wfm_deemphasis_us`**, 50 or 75: the engine reads it from the
  file of the plan in use, the one place that says it.
- **Setting**: `band_plan` in `settings.json`; the state tells every
  interface, which loads that file; the Bookmarks menu, which names the
  plan, chooses it, on every interface, as the bookmarks.
- **Sources**: Article 5 for each region and the IARU Region 2 and
  Region 3 band plans, in their current editions, by the rules of the
  European plan: names written for Radiolack, a second reading. A regional
  plan names what is common to its region; national differences are left
  out and said to be.
- **France**: the national table of frequency allocations, once its
  licence is read and allows it; otherwise that pull request stops there
  and says why.

### Pull requests

1. The choice of plan: setting, state, menu, de-emphasis from the plan,
   with Europe alone.
2. The Americas.
3. Asia-Pacific.
4. France.

### Done when

The Bookmarks menu changes the plan on every interface at once; WFM's
de-emphasis follows it; each file passes the structure tests and carries
its second reading's record; and the owner finds the French plan true to
what they know of their bands.

### Limits

- The owner cannot check the two other regions by listening: they rest on
  their sources and their second reading.
- A regional plan is coarser than a national one, and neither is a legal
  reference.

### Where the milestone stands

On 2026-11-21, pull request 1 is built: the engine's `band_plan` setting,
saved and shared, Europe's unless chosen otherwise, among the plans that
`bandplan.PLANS` lists, which the hello's `band_plans` names; the band
plan message and the `band_plan` message; the interface loads the plan
that the engine names, which Bookmarks > Plan chooses; and WFM's
de-emphasis read from the plan, `wfm_deemphasis_us`, 50 in Europe's.
With Europe's plan alone, the choice stays greyed out.

The same day, pull request 4, France, is built before 2 and 3, as the
owner chose. The national table's licence was read first: the ANFR
publishes the table, the annex of the Prime Minister's order, on its site
alone, whose terms allow it reproduced only whole and unchanged; French
law on public information (the CRPA, articles L321-1 to L322-1) lets it be
reused with its source and date, its meaning kept. The owner chose to take
its facts alone, as the plan takes the Radio Regulations' (scoping.md,
2026-11-21): France's plan is Europe's, changed where the table's Region 1
columns differ, every name Radiolack's own, the table named with its
edition and address (band-plan.md, France).

The same day, pull request 2, the Americas, is built: Region 2's column of
Article 5 and the IARU Region 2 band plan of September 2020, the newest
published (its 2025 revisions were not), WFM's de-emphasis 75 µs, and
Region 2's time signals and standard frequencies for the automatic
calibration. No regional document numbers CB, FRS, GMRS or MURS or gives
broadcast and airband spacings for the region: those come from the United
States' rules, national, and band-plan.md says so (Americas).

The same day, pull request 3, Asia-Pacific, is built: Region 3's column
of Article 5 and the IARU Region 3 band plan (R3-004 Rev. 2, November
2024), Region 3's time signals and standard frequencies for the automatic
calibration, maritime VHF as its one channel set, national channel plans
left out, and WFM's de-emphasis 50 µs, a choice that band-plan.md states
(Asia-Pacific). The milestone's four plans are built. The choice of plan
and France were checked on 2026-11-21, the Americas and Asia-Pacific on
2026-11-22.

## 5. Several receivers at once

Goal: one Radiolack with more than one receiver, such as the V3 watching
the bookmarks of 2 m while the owner listens to shortwave on the HackRF.

### Decisions

- **Each interface shows one receiver at a time.** The others go on with
  their scans and recordings. Two browser windows show two receivers side
  by side; one window never shows two.
- Bookmarks and the History are common to the receivers.
- **A process per radio**, as the owner chose on 2026-11-22 after the
  spike: each radio added runs in a process of its own (Processes below).
- **Done when with the receivers at hand**, as the owner chose the same
  day, the HackRF being away until mid-January 2027: the owner's laptop
  and its two RTL-SDRs (Done when below).

### Design

- **A radio** is what the engine is today for one receiver: its source,
  its reading loop, its VFO, its scanner, its recordings. The engine
  becomes the radios and what they share: the bookmarks, the observations,
  the preferences, remote access, updates, storage.
- **Four radios at most.** Each opens its receiver only while an interface
  shows it or one of its scans or recordings runs, as today. A receiver
  belongs to one radio.
- **Protocol**: the hello lists the radios; an interface chooses one
  (`{"type": "radio", "id": ...}`) and then receives that radio's states,
  frames and audio. A page that never chooses gets the first.
- **Interface**: the Receiver menu lists the radios, switches between
  them, adds one from the sources not in use and removes one. The menu
  icon's dot counts every radio's scans and recordings, and the list says
  which radio runs what. Each device remembers the radio it showed.
- **Scans**: each radio watches the ticked bookmarks within its own reach.
- **Start**: `--rtl-sdr`, `--rtl-tcp` and `--soapy` may come together and
  more than once, a radio each, in order; `--scan` and `--bias-tee` apply
  to the first. Without them Radiolack reopens the radios used last.

### Processes

- **The first radio runs in Radiolack's process**, as the one radio does
  today: with one receiver, nothing changes and no process is added. Each
  radio added runs in a process of its own, which Radiolack starts with
  its own Python and import path (`python3 -m radiolack.radioproc`): it
  opens the radio's receiver, processes its samples, and runs its scans,
  measures, calibration and recordings, the radio's code unchanged.
- **Radiolack's process keeps what the radios share and the clients.** It
  relays a child's states, spectrum frames, fine frames and audio to the
  interfaces that show its radio, and their commands to it. It keeps each
  child's states as last sent, for local and for remote clients, so that
  an interface that turns to that radio gets them at once; a frame, the
  audio or the fine spectrum crosses once, whatever the number of
  interfaces, which the parent copies to each.
- **What a child needs of what is shared comes as copies** whenever it
  changes: the bookmarks, the band plan, the receivers that the other
  radios read, the recordings folder. **What it changes there goes back
  as messages**: the signals it found for the History, its kept scan, its
  receiver's settings to save, its recordings' files.
- **One socket pair per child**, messages framed by their length, a JSON
  header and binary data: nothing on the network, no port.
- **A command answers its error later**, to the interface that sent it,
  where one radio answers at once: the child checks it. One that fails
  otherwise is answered "the command failed" and logged, as the first
  radio's: it never ends the child.
- **A receiver belongs to one radio**: a child refuses a receiver that the
  copies say another radio reads. Two children opening the same receiver
  at the same moment are not told apart: the second waits, as for a
  receiver that another program holds.
- **Logs**: a child's records go to Radiolack's logger, with its radio's
  number, so that the error output and problem reports keep them; each
  says whether the reports leave it out, as they do a satellite's pass's
  ([`plugins.md`](plugins.md), Scheduling). The child's event loop alone
  writes them, whatever thread logs, as it alone writes to the socket.
- **Ending**: Radiolack asks the child to close; it releases its receiver
  as a radio does, the antenna power off and rtl_tcp stopped, then exits.
  A child whose socket closes, or that receives SIGTERM, as the service's
  stop sends it to every process, does the same; it ignores the
  terminal's Ctrl-C, which Radiolack handles. One that has not exited ten
  seconds after it was asked to close is killed. Its socket closes when
  Radiolack's process ends, however it ends, even before that kill: the
  child then ends itself ten seconds after it starts to close, from a
  thread of its own, whatever a module stuck in its C code waits for, so
  that no orphan keeps a receiver's device open (seen on 2026-11-29 with
  a SoapySDR module stuck opening a device). A child that ends unasked,
  after an error, takes its radio away, saying why, its interfaces moving
  to the first.

### Spike, first pull request

Two radios on synthetic samples at 2.4 MS/s, each with a listener, for ten
minutes, on the owner's laptop and on the computer next to the receivers.
They pass when the audio never runs dry and Radiolack stays under 60% of
two cores. If they fail, each radio gets a process of its own, and the
spike's report says what that changes before the refactoring starts.

Measured on 2026-11-22 with `tools/measure_radios.py` (scoping.md,
[Spike 9 result](scoping.md#spike-9-result-2026-11-22)): on the computer
next to the receivers two radios pass, 29% of two cores, the audio never
short; on the owner's laptop, busy with its desktop, they are at the
limit, a listener running dry once in ten minutes in two measures of
three, and two radios in a process each run there as one radio alone
does. The owner chose a process per radio on 2026-11-22.

### Pull requests

1. The spike and its figures.
2. The radio, split from the engine, with one radio and no change in
   behaviour.
3. Several radios: engine, protocol, start options, each radio added in
   a process of its own.
4. The Receiver menu's radios, the dot, each device's radio.
5. Service notes and README.md.

### Done when

On the owner's laptop, with the Nooelec on the 2 m dipole and the V3 on
the ADS-B antenna: the Nooelec's memory scan stops on a 2 m bookmark and
the History records it while a second interface listens on the V3 to a
broadcast FM station in WFM; two interfaces show both radios; and a
restart brings both back. The iPhone, through remote access, is the
owner's to check.

### Limits

- Each radio costs what one engine costs: 12 to 15% of one core at
  2.4 MS/s on the owner's laptop. Each radio added adds a process: 56 MB
  before it reads a sample.
- One interface plays one radio's audio.

Set aside: a split view, audio from two radios mixed, a scan option per
radio.

## 6. DRM

Goal: play the digital broadcasts of long, medium and short wave (DRM
below 30 MHz): the audio, the station's label and its text message, and
in the end its data services and slideshow.

### Decisions

- **A compiled component is allowed**, as the owner chose: decoding is too
  heavy for Python alone.
- To keep its cost apart, it ships as a second Debian package,
  `radiolack-drm`, for each architecture, which `radiolack` suggests. The
  main package stays independent of the architecture, built as it is and
  reproducible. Without the second package, the DRM mode is greyed and says
  which package brings it.
- **The compiled component is the Viterbi decoder alone**, as the owner
  chose on 2026-12-04 after the spike measured it: a C library that the
  main package loads through `ctypes`, called once per frame, one build
  per architecture serving every supported Python (the owner, 2026-12-09).
  Everything else stays in NumPy.
- **All of DRM below 30 MHz**, as the owner chose on 2026-12-08: the
  robustness modes A to D, the spectrum occupancies from 4.5 to 20 kHz,
  every protection level, equal and unequal, hierarchical modulation,
  several services, the data services and the slideshow. The milestone
  builds first what the spike checked on real broadcasts (Pull requests,
  3 to 5), then each other case in a pull request of its own, checked on
  the test modulator's signals and against Dream's reading of them where
  that is possible; README.md says which cases have never been received
  on the air. A user who receives one may attach an I/Q recording to an
  issue.
- **The best reception from the first decoder**, as the owner chose on
  2026-12-08: a channel estimate in time and frequency together, as
  Dream's, and decoding iterations, their number set by measuring the
  frames decoded against the processor time on the owner's recordings.
- **A mode of the VFO, not a plugin** (the owner, 2026-12-08). The data
  services and the slideshow, at their own pull requests, may show in a
  pane like the plugins'; their display is designed then.

### Spike, first pull request

It answers three questions, and each answer is decided here.

| Question | Passes when | If it fails |
| --- | --- | --- |
| Which audio coding do the stations received in Europe use, and which libraries decode it? | AAC decodes with a library in Debian's `main`, under a licence that fits GPL-3.0-or-later. Debian 12's `libfaad2` ships a DRM build of its decoder; its licence and its use are to confirm. | The milestone closes on the report. |
| Does the same hold for xHE-AAC, which newer broadcasts use? | A library that fits the licence is packaged on the supported systems. | xHE-AAC stations show "audio coding not supported"; the rest goes on. |
| Does a real broadcast decode in real time? | An I/Q recording of each of two stations, made by the owner, decodes under 60% of one core on the owner's laptop, with the hot loops in the compiled component. | The milestone closes on the report. |

The spike also says whether the channel decoder is written for Radiolack
or taken from a program whose licence fits, and records the state of the
patents on these codings for the public release.

### Where the spike stands

Answered on 2026-12-09 with a throwaway prototype kept out of the
repository, on the owner's recordings, made with an RSPdx-R2 and a loop
antenna, 150 s each, and on public KiwiSDRs' I/Q for cases that did not
reach the owner. Broadcasts are other people's works: none is committed.

**AAC passes.** Debian's `libfaad2` ships `libfaad_drm.so.2` on the four
supported systems (GPL-2.0-or-later, `main`). Through `ctypes`, it decoded
the audio frames whose bits came through, its own check rejecting the
others: AAC with SBR and parametric stereo at 24 kHz, and AAC mono at
12 kHz without SBR.

**xHE-AAC: only where FFmpeg is 7.1 or later.** FFmpeg's own decoder reads
USAC from 7.1, which Debian 13 and Ubuntu 26.04 ship and Debian 12 and
Ubuntu 24.04 do not; libxaac is not packaged and FDK is not free. No
xHE-AAC broadcast was recorded. Elsewhere, such a station shows "audio
coding not supported" and the rest goes on, as planned.

**Real time passes.** Two broadcasters recorded by the owner decoded to
audio, all in robustness mode B at 10 kHz: the first from two
transmitter sites, once in 64-QAM with a 16-QAM SDC and once in 16-QAM,
the second in 64-QAM with AAC mono at 12 kHz in the first of two streams,
a data stream beside it. A public KiwiSDR's recording of a third
broadcaster added unequal protection and a 4-QAM SDC. Processor time on
the owner's laptop (Intel Core i7-7500U), per second of signal, for the
first broadcaster's 64-QAM:

| Stage | NumPy | With the Viterbi compiled |
| --- | --- | --- |
| Channel at 48 kHz | the radio's own front filter | same |
| OFDM, channel estimate, common phase | 0.4% | 0.4% |
| FAC | 0.5% | under 0.1% |
| SDC | 0.75% | under 0.1% |
| MSC, one iteration | 53% (27% without) | 2.75% |
| AAC (libfaad_drm) | 0.75% | 0.75% |
| Total | about 55% (about 30% without the iteration) | about 5% |

The Viterbi is the only loop that needs compiling: 2 ms per 400 ms frame
for the three levels of 64-QAM, against 106 ms in NumPy. In NumPy, the
chain's many small calls would also hold the GIL against the radio's own
processing, in a process whose receiver already takes about half a core.
The second broadcaster's 64-QAM took 20 ms per frame and its AAC 1.2 ms,
about 5% of a core too; 16-QAM, 15 ms per frame; unequal protection, 30 to
60 ms, its metrics not yet optimised.

**Signal.** At the owner's place, the modulation error ratio on the FAC
cells reached 12-13 dB at best and fell to 2-7 dB in fades; 64-QAM at
protection level 1 decoded only above about 13 dB. One decoding
iteration recovered frames at that threshold: 75 audio frames of 100
with it, 62 without, on the same 16 seconds. On the second broadcaster,
a fifth of the superframes came through whole, the channel changing
fast. A whole broadcast will play with dropouts at such levels, hence
the decisions above: the best reception from the first decoder, and a
state that says why the audio drops.

**The channel decoder is written for Radiolack**: synchronisation,
equalisation, metrics and deinterleavers in NumPy, the Viterbi compiled.
Dream (GPL-2.0-or-later) served as the reference for the standard's
conventions; the tables' values come from ETSI ES 201 980.

**Patents.** AAC, HE-AAC and xHE-AAC are in Via LA's patent pool, whose
royalties bear on selling encoders and decoders. Debian distributes faad2
in `main`, and Radiolack is not sold. This is no legal advice: the owner
judges it before the public release.

### What the recordings taught

The owner chose on 2026-12-09 to build these in from pull requests 3 to 5:

- **Every setting comes from the FAC and the SDC, none is assumed**: the
  audio's rate, SBR and channels, the streams and which one carries the
  audio, the protection, the SDC's 4-QAM or 16-QAM.
- **The decoder resynchronises by itself** after samples lost or
  repeated, as a KiwiSDR's stream does every few seconds and the radio's
  when the engine falls behind: it follows the symbol timing symbol by
  symbol, detects a jump and resynchronises frame, superframe and cell
  deinterleaver, losing at most the deinterleaver's five frames.
- **Acquisition tolerates a carrier about 100 Hz off and sample clocks
  tens of ppm off**, then tracks them.
- **"DRM present?" is decided against a control**: the guard interval's
  correlation tells DRM from noise in a tenth of a second, but only
  against the same measure at a wrong lag, never a fixed threshold, as
  filtered noise correlates too.
- **The state names AM**: a centre carrier with two matching sidebands is
  an AM broadcast, which the state says instead of staying silent.
- **The mode sets the filter to the signal's width and says when the
  channel arrives incomplete**: a good FAC does not prove that the whole
  channel arrives, its cells sitting on a quarter of the carriers. Two
  KiwiSDR recordings held a third of the channel, with a perfect FAC and
  no SDC.
- **The state shows the signal-to-noise ratio and the frames lost.**

And for pull request 3's tests:

- A 4-QAM SDC is one level at rate 1/2, interleaved over 2N like the FAC.
  Under unequal protection, part A's cells come first, then part B's,
  each punctured and bit-interleaved on its own, part A's bytes first in
  the multiplex, and the AAC superframe puts each frame's protected bytes
  and CRC before its less protected part.
- The frequency correction's phase accumulates from symbol to symbol;
  restarting it at each symbol breaks the channel's interpolation in
  time.
- The integer frequency offset is chosen together with the frame start,
  on the time pilots' score; the frequency pilots alone choose wrong on a
  fading signal.
- A common phase per symbol, from the frequency pilots smoothed over
  about 25 symbols, is needed on a skywave signal.
- The QAM points are indexed 2 y0 + y1 (16-QAM) and 4 y0 + 2 y1 + y2
  (64-QAM): the level 0 bit separates neighbouring points, not the sign.
- The MSC's multiplex frames do not align with the transmission frames:
  a superframe's MSC cells are cut into three frames of N_MUX cells, the
  remainder being dummy cells.

### Design

- **A mode, DRM**: its filter takes the signal's width, its audio plays at
  32 kHz as WFM's does, and it is silent until it locks.
- **State**: lock, signal-to-noise ratio, frames lost, the station's
  label, its text message, the audio coding, or why nothing plays: no
  DRM, AM rather than DRM, a channel incomplete, an audio coding not
  supported, the second package missing.
- **The compiled part** holds only the Viterbi decoder; synchronisation,
  equalisation and the rest stay in NumPy.
- **Tests**: broadcasts are other people's works and cannot be committed,
  so a modulator written for the tests makes the signals, with silent
  audio, for every case the milestone builds.
- **Packaging**: the APT repository and its tools gain architectures
  beside `all`; the release builds `radiolack-drm` reproducibly in a pinned
  container; the source's `Architectures` line, a configuration file,
  changes with a release of its own.

### Pull requests

1. The spike and its decisions.
2. The second package, with an empty component that tests itself: CI, the
   APT repository's tools, the release.
3. The channel decoder in robustness mode B at 10 kHz, MSC in 16-QAM and
   64-QAM with equal and unequal protection, SDC in 4-QAM and 16-QAM, one
   service, with the channel estimate and the iterations, and the test
   modulator.
4. The audio decoding.
5. The mode, its state, the interface and README.md.
6. Then a pull request for each case, in this order: robustness mode A;
   modes C and D; the other occupancies, 4.5 to 20 kHz; hierarchical
   modulation, dropped (below); several services.
7. Last, a pull request each: the data services, then the slideshow.

### Done when

A DRM broadcast on shortwave plays on the owner's computer with its label,
from the two packages installed from the APT repository; each case of
pull requests 6 and 7 decodes the test modulator's signals.

### Limits

- No DRM on VHF (DRM+).
- The cases that no broadcast received here uses are checked on the test
  modulator alone, and README.md says so.
- xHE-AAC plays only where FFmpeg is 7.1 or later.
- A second package to build and sign for each architecture.

### Where the milestone stands

Pull request 2 builds the second package, as the owner chose on
2026-12-09: for amd64 and arm64, both built on amd64 in Debian 12's image
named by its digest, with the compilers of Debian's archive on that
image's date (snapshot.debian.org), arm64 cross-compiled, and installed and
run on GitHub's amd64 and arm64 machines; `publish_apt.py` builds them again
in that container through Podman, without root, which the owner installs
before the first release that carries `radiolack-drm`, and signs them only
when they are identical. The library, `/usr/lib/TRIPLET/radiolack/libradiolack-drm.so`,
holds its interface's version, which Radiolack compares with its own
(`radiolack.drmlib`), and a self-test; `radiolack-drm` depends on the
`radiolack` of the same version, which suggests it. The APT repository
gains the indexes of amd64 and arm64, empty until a release fills them,
and the APT source names `all amd64 arm64`: an installation finds
`radiolack-drm` once it runs the release that brings that source.

Pull request 3 brings the channel decoder, `radiolack.drm`, which no mode
uses yet: robustness mode B at 10 kHz, the MSC in 16-QAM and 64-QAM with
equal and unequal protection, the SDC in 4-QAM and 16-QAM, one service,
the other modes and occupancies refused by name. The library's interface
rises to version 2 with its Viterbi decoder, called once per block, each
step's puncturing given as a mask. The channel's estimate is Wiener's in
time then in frequency, as Dream's; the symbols' timing and the clocks'
difference follow the delay that it measures, and the frequency the slope
of the common phase, a jump after samples lost found again by the guard's
correlation. Without DRM, a carrier 30 dB above the channel with two
sidebands of matching power is named AM; on shortwave, the sidebands'
spectra do not mirror each other, the channel fading differently on
either side. The test transmitter, `tests/drm_modulator.py`, written apart
from the decoder, makes every case that the decoder reads, through noise,
frequency and clock offsets, an echo and samples lost.

`tools/measure_drm.py` set the decoding iterations on the owner's
recordings on 2026-12-09, the AAC frames counted by `libfaad_drm`'s own
check, on one core of the owner's laptop:

| Iterations | Second broadcaster, 150 s: AAC frames | First, 16 s | Processor, second |
| --- | --- | --- | --- |
| 0 | 1,462 of 1,715 | 207 of 230 | 3.8% |
| 1 | 1,568 | 219 | 5.3% |
| 2 | 1,593 | 219 | 7.0% |
| 3 | 1,593 | 219 | 8.1% |

Two iterations it is. The first broadcaster's other recordings, at 6 to
12 dB, give multiplex frames but no audio frame at any number of
iterations, as the spike found: they sit below 64-QAM's threshold.

Pull request 4 brings the audio, `radiolack.drm.audio`, which pull
request 5's mode plays: the first audio service's stream, as the SDC's audio entity
describes it, into samples at the codec's own rate, which the mode will
bring to 32 kHz. AAC goes to libfaad2's `libfaad_drm.so.2`, which
`radiolack-drm` depends on, as the owner chose on 2026-12-09, frame by
frame with its CRC byte, its own check deciding which frames pass; a
border beyond 4,095 bytes, sent as its 12 low bits, is restored. xHE-AAC,
built in this pull request though unverified, as the owner chose the same
day, goes to FFmpeg's decoder where its libavcodec is 61.19 (FFmpeg 7.1)
or later, loaded through ctypes: the frames are gathered across super
frames, delayed borders included, each checked by its CRC-16, and the
SDC's xHEAACStaticConfig is written as the AudioSpecificConfig that FFmpeg
reads, its tests checking that FFmpeg reads each configuration whole.
FFmpeg 7.1 decodes SBR at 2:1 alone, and reads MPS212's parametric stereo
without decoding it; a station that needs more shows why. The text
message comes from the stream's last four bytes, segment after segment,
each with its CRC-16. A frame that fails its check is replaced by the
last good frame fading out, then silence, the next good frame fading in
(ES 201 980, 5.4.4.2), and so are the multiplex frames that the receiver
lost. On the owner's recordings, the second broadcaster's audio decodes
as the measure above counted, 1,593 frames of 1,715 at two iterations,
with its text message, for 0.2% of a core; the first's, with SBR and
parametric stereo at 48 kHz, plays too. The test transmitter sends
silent AAC frames written field by field, no AAC encoder being at hand,
and random xHE-AAC access units, which reach FFmpeg but carry no sound.

Pull request 5 brings the mode, DRM, as the owner chose on 2026-12-10:
a chip beside the mode, its details under a pointer or a press, the
station's label in the band's place under the frequency and its text
message at the head of the status line, and the audio in mono. The VFO's
channel, its filter's cutoff 600 Hz beyond the signal's 10 kHz, goes at
48 kHz to `radiolack.drm.mode`, whose thread runs the receiver and the
audio decoding, as a superframe's three multiplex frames come together
and would hold up the radio's blocks; a queue of 4 s stands between,
dropping new blocks when the thread falls behind. Its audio, the two
channels averaged, is brought to 32 kHz through 96 kHz, and handed out
at the channel's pace once 1.6 s are held, as frames that come every
1.2 s would otherwise run the interfaces' 0.5 s of buffer dry; past
3.6 s held, the oldest goes. The decoder runs whether or not an
interface asks for audio, so that the state shows, and starts again
whenever the VFO moves; the squelch does not act, and the meter shows
it open while the audio plays. The demodulation state's `drm` carries
the state, sent again when it changes, at most once a multiplex frame;
DRM's 10 kHz is its one width. On the second broadcaster's recording,
played at its own pace, the mode handed out 33.9 s of audio over 40 s,
the rest its acquisition and prefill, without a block dropped.

Pull request 6a brings robustness mode A at 10 kHz, medium wave's usual
mode, which no broadcast received here uses: as the owner chose on
2026-12-10, the test transmitter's signals alone check it, and README.md
says so. Its tables are the standard's, as Dream writes them, three
carriers around the centre unused; the receiver takes the layout of the
mode that the guard's correlation finds, A or B, at each acquisition,
and with it the channel's estimate, whose filters follow the mode's
pilots, so that a station in one mode after one in the other decodes.
The test transmitter writes either mode from tables typed apart, which
the decoder's layout matches cell for cell, and the cells' counts agree
with the standard's tables: 405 SDC cells and 2,959 MSC cells a
multiplex frame in mode A.

Pull request 6b brings robustness modes C and D at 10 kHz, checked on
the test transmitter's signals alone, as mode A. Their tables are the
standard's, as Dream writes them; mode D's gain references, on every
carrier, leave out its centre, which carries nothing. With the four
modes read, the guard's correlation picks among them alone, and a
signal of a mode's timing without DRM's pilots stays unsynchronised.
Their cells' counts agree with the standard's: 288 SDC and 1,844 MSC
cells in mode C, 152 and 1,226 in mode D. Mode D decodes an echo 6.25 ms
late, beyond mode B's guard, where mode B decodes nothing. Two limits
found on the way, the channel estimate's in every mode: an echo nearly
as strong as the signal, 0.7 of it and 4 ms late, defeats it (fixed
since, below); and in
mode D, among four noise draws, one multiplex frame just after samples
lost came out at 9 dB of MER with two bytes wrong, which the audio
frames' CRCs then refuse.

Pull request 6c brings the other spectrum occupancies, 4.5 to 20 kHz: 0
to 5 in modes A and B, 3 and 5 in modes C and D, the others refused by
name. As the owner chose on 2026-12-10, the VFO's filter follows the
signal by itself: the receiver searches on 10 kHz around the VFO, where
every occupancy's pilots and FAC lie, reads the signal's occupancy in
its FAC, and finds its symbols again on that occupancy's layout; the
demodulation state's `drm` names the channel that it reads, which the
channel filter passes, 600 Hz beyond each edge, and the interface draws,
until the VFO moves and the search starts again on 10 kHz. A station
keeps the VFO on the frequency that the schedules give, its signal
above it at 4.5 and 5 kHz and from 4.5 or 5 kHz below it at 18 and
20 kHz. The tables are the standard's, as Dream writes them, and the
cells' counts agree with the standard's at every occupancy. Checked on
the test transmitter alone: no broadcast received here uses another
width. A limit found on the way, in every mode and occupancy: samples
lost within about two seconds of an acquisition could bring out
multiplex frames wrong, at about -12 dB of MER, for some seconds, or
lose the signal while it lasted; the audio frames' CRCs refused what
came out.

Two fixes follow pull request 6c, a pull request each, before pull
request 6d: the tracker after samples lost soon after an acquisition;
and the channel estimate under an echo nearly as strong as the signal,
0.7 of it and 4 ms late, which pull request 6b found.

The first came as its own pull request. After samples lost, the tracker
finds the jump by the guard and moves its timing at once, but the
symbols' places in the frame stay unknown until the time pilots name a
frame's first symbol again: the receiver equalised them meanwhile on
the wrong pilots, and the channel's estimate, its delay and its phase
then steered the timing, the clocks' difference and the frequency
astray, the more so as a jump soon after an acquisition found a frame
start from before the jump still standing higher, which kept the place
unknown for frames. The receiver now leaves those symbols out of the
channel's estimate, which starts again once the place is known, and the
tracker, when the frame start from before the jump keeps the current
symbol from standing out, folds two frames' symbols since the jump frame
upon frame, as an acquisition does, to name it. Checked on the test
transmitter with samples lost from 0.2 to 1.5 s after the acquisition,
with an echo and without: no frame comes out wrong, and the frames
come again from the next superframe or the one after. One more limit
found then, apart: samples lost within the second that an acquisition
reads may, rarely, make it choose the integer frequency offset four
carriers off, and the receiver searches again only once ten frames
have gone without a FAC, about four seconds later.

The second, the strong echo, came as its own pull request too. Two
causes, each measured on the test transmitter: the tracker followed the
channel's mean delay, which an echo 0.7 of the signal and 4 ms late
moves 35 to 60 samples after the first path, beyond the FFT window's
32 samples of margin, so that the first path's next symbol entered the
window; and the acquisition chose the integer frequency offset on the
time pilots' differences between neighbouring carriers, which such an
echo turns from carrier to carrier, two carriers off in mode C. The
tracker now follows the first path of the channel's impulse response,
from the channel's estimate on every carrier through a Hann window, the
earliest peak within 10 dB of the strongest, read from a guard before
the timing so that mode D's echoes beyond half its useful part stay
late; and the acquisition takes the integer offset under which the
frequency pilots, which ES 201 980 places on the same carriers in every
symbol for the frequency's synchronisation, stay the same from one
symbol to the next, the time pilots still naming the frame's first
symbol; both methods written here from the standard, none of Dream's
code read for them. Their margin, measured once in each mode with
and without such an echo and a Doppler of 1 Hz: the right offset's
coherence 0.94 to 0.98, the others' 0.25 at most. An echo 0.7 of the
signal and 4 ms late now decodes in modes B, C and D, still or fading at
1 Hz, and an echo half as strong from 2.5 ms on, which defeated mode B
before. The impulse response costs an inverse FFT a symbol, about half
a point of a core in mode B and three quarters in mode D on the owner's
laptop. Still beyond reach, as a limit: an echo 0.9 of the signal and
4.8 ms late, or as strong as the signal and 4 ms late fading at 1 Hz.
The offset four carriers off after samples lost within the second that
an acquisition reads, found with the first fix, now comes from the
frequency pilots too; it was not measured again.

Hierarchical modulation, the next case, was dropped on 2026-12-10 by
the owner: ES 201 980 has reserved the FAC's MSC modes 1 and 2, which
named it, since its version 4, and no station sends them. The receiver
refuses them by name, "an MSC mode that the standard reserves", as it
refuses every other reserved code; the test transmitter sends them for
that refusal's test alone. Several services come next.

Pull request 6e brings a station's several audio services, as the owner
chose on 2026-12-10: the chip's details list them by their SDC labels,
"Service N" before a label comes, while a station sends two or more,
and a press on one plays it, the first playing by default. The choice
goes through the `demod` message, `drm_service`, for every interface,
and is no setting: never saved, it goes with the decoder's restart as
the VFO moves. The audio decoder then takes that service's stream and
SDC audio entity, its text message its own, and the audio held for the
previous one is dropped, so that the next plays within a superframe and
the pacer's prefill. The label under the frequency is the service's
that plays. Data services, listed by the FAC, wait for pull request 7.
The test transmitter sends up to four audio services, each with its
label and audio entity in the SDC and a stream of its own, the FAC
describing one in turn; no broadcast received here sends two, so these
are checked on its signals alone.

Pull request 7 splits in two, as the owner chose on 2026-12-11, one
question at a time: 7a, the packet mode and Journaline, then 7b, MOT and
the slideshow. The Broadcast Website, user application type 0x003, which
TS 101 756 has since retired, is named and never shown: a broadcaster's
HTML in Radiolack's window would be a risk. What shows goes in a "DRM"
tab of the plugins' pane, beside the spectrum, its own view on one view
at a time; it appears as the first pages come, without opening the pane
or changing the tab that shows, and opens from the chip's details, "Show
the pages", or from the tab; the chip's details name the data that the
station sends. The standards were read from ETSI's free copies, kept out
of the repository: ES 201 980 (6.4.3.6 and 6.6), TS 101 968, EN 300 401
(5.3.3, the MSC data groups), TS 101 756 and TS 102 979 (Journaline);
nothing comes from another implementation.

Pull request 7a: the SDC's type 5 read into each data application, its
service, stream, packet id and length, domain and user application type
(`sdc.Application`); the packet mode's packets, their CRC and padding,
gathered by packet id into data units, a broken or missing packet
dropping its unit, and the MSC data groups with their CRC and session
header (`packets`); Journaline's objects, deflated or not, read into
menus, plain text, title-only and list messages, line breaks kept, the
other escape sequences read for their length, a page's timeouts kept,
2,048 pages at most, the management data left out (`journaline`). The
demodulation state's `drm` names the data applications and the
Journaline services with their pages' count; a `drm` message asks for a
page, which comes to that interface alone. On TDF's 5,990 kHz,
recorded on 2026-12-09, the packets and data groups decode with their
CRCs whole: its one data application is the Broadcast Website. No
recording here carries Journaline, which is checked on the test
transmitter's made-up pages alone.

Pull request 7b, the slideshow, as the owner chose on 2026-12-11: the
latest image alone, in memory, shown in the DRM tab beside the pages,
Pages | Slideshow at its head when the station sends both, until the
next comes or the VFO moves, and Save, which writes it to the Downloads
folder only when pressed. `mot` reads MOT header mode, EN 301 234's
headers, their core and parameters, and the segments of the headers
(data group 3) and bodies (data group 4) gathered under their
TransportId, a new one leaving the object under way out; the
slideshow keeps one image as TS 101 499's simple profile does in its
normal mode, JPEG and PNG of 460,800 bytes at most, their kind told by
their first bytes alone and never by the declared MOT type, another
format refused and said, an object whose segments stop for 10 minutes
let go, shown at its TriggerTime, "NOW" at once, a time to come
then, a time past or none held until a header update sets one, and
dropped at its ExpireTime. Left out: the MOT directory, scrambled or
compressed objects, the interactive mode's categories and the URLs,
which Radiolack never follows. The demodulation state's `drm` lists the
slideshows that show an image, with a count that names it; a `drm`
message with `slide` asks for it, which comes to that interface alone
in base64, and the interface makes an object URL of it, of the type
that its bytes tell, revoked at the next image and when the tab goes,
which the Content-Security-Policy's `img-src 'self' blob:` lets show,
`blob:` in no other directive, as the orchestrator set on 2026-12-11.
Save names the file as the recordings are, the time and the frequency,
never the station's ContentName; WebKitGTK 2.54 saves from such an
object URL, checked under Xvfb on 2026-12-11. No recording
here carries a slideshow: it is checked on the test transmitter's
made-up PNG images alone.

## 7. Logarithmic overview

Goal: see the whole band plan at once. On the linear axis, from 0 Hz to
10.5 GHz, shortwave is narrower than a pixel.

### Decision

**An overview bar**, as the owner chose over a logarithmic axis for every
view: the spectrum and the waterfall stay linear, as a measuring display
is.

### Design

- **A thin bar**, 10 px with a mouse and 14 px on a touch screen, above
  the band strip: the plan from 1 kHz to its end on a logarithmic scale,
  seven decades, in the bands' colours, with a tick at each decade.
- **On it**: the receiver's reach, brighter; the span; the view, as a
  bracket; the VFO, as a line.
- **A click or a tap** frames the band under it; a drag frames each band
  it passes; a tooltip names the band and its edges.
- **Display > "Overview bar"**, each interface's preference, on by
  default; it hides with the band plan.
- A typed module, `overview.js`; the engine and the protocol do not
  change.

### Pull request

One: the bar, its tests and README.md.

### Done when

From any view, one click on the bar frames the 40 m band, and another the
3 cm band, and the bar shows where the reach, the span and the view lie.

### Limit

Nothing below 1 kHz shows on the bar; the view itself still starts at
0 Hz.

### Where the milestone stands

On 2026-11-23, the pull request is built. `overview.js` holds the scale,
the band under a point, the tooltip and what the bar draws, and
`tests/test_overview.py` checks them in Node; `main.js` draws the bar on a
canvas of its own, in a grid row between the spectrum and the band strip,
again only when the reach, the span, the view, the VFO or the bar's size
changes. The details the design left open:

- The bands are drawn at 30% of their colour outside the reach and 90%
  within, the span as a light box, 2 CSS px wide at least, the view as a
  bracket, 5 CSS px wide at least, and the VFO as a line in its blue; the
  ticks mark the decades inside the bar, 10 kHz to 10 GHz with the plans
  so far, along its lower half.
- A band is framed as the band strip frames it, with 8% of its width on
  each side, within the view's limits, but a second click frames it again
  rather than the span: a drag that comes back to a band frames it again.
  The press frames the band under it at once, and the drag each new band
  under the pointer; the release ends the drag.
- The bar lies over the VFO's and the span's lines, which belong to the
  linear views.
- Display > "Overview bar" is greyed out while "Band plan" is off; the bar
  also hides while no plan is loaded.
- Narrow bands stay narrow: on a bar 1280 px wide, 40 m takes about 2 px.
  The tooltip, or a drag, finds them; on a touch screen the drag does.
  The bar takes no keyboard focus, as the band strip takes none: the
  Bookmarks menu's band plan list frames a band from the keyboard.
