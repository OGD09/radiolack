# Local outputs and transmission

Designed with the owner on 2026-12-06, one question at a time, after
0.33.0. Two things: the plugins' **local outputs**, which hand what the
plugins decode to the user's own programs on this computer; and
**transmission built and greyed**: the transmit functions that an
amateur licence allows, built behind one gate, shown in the interface
greyed, and none of them able to transmit until the owner, licensed,
decides otherwise. [`scoping.md`](scoping.md) holds the decisions, and
[`plugins.md`](plugins.md) the plugins this design extends.

Why: the owner wants the decoded aircraft and APRS packets in the
programs that the sites and the amateur community already use; and
wants the transmit functions there now, so that the day a licence comes
they are a decision away, not a project away.

Rules it keeps:

- **Radiolack never transmits.** The owner lifted on 2026-12-06 the rule
  that kept transmission out of the code, not its effect: no version
  transmits while `radiolack.transmit.ENABLED` is False
  ([Safeguards](#safeguards)), and enabling it takes a decision of its
  own ([What enabling takes](#what-enabling-takes)).
- Nothing ever opens a transmit stream, in a test, a check or a tool, on
  any device, the stand-in SoapySDR module's included.
- Radiolack talks to no site and keeps no credentials.
- Versioned files stay generic: no call sign, place or personal value as
  a default; the tests' call signs are fictitious, under the Q prefix.
- Tests need no receiver and reach no network.
- Protocol version 6 stays: an older page ignores the new fields.
- Each pull request brings its documentation and tests.

## Decisions

Taken with the owner on 2026-12-06, in this order:

- **Transmission's rule**: lifted as a rule of code, kept as a rule of
  behaviour. The owner's words: the functions visible and greyed, with a
  popup that explains, never active until the owner enables them later,
  "the same for every future plugin that could transmit".
- **Local outputs**, then to implement at once, for both plugins:
  ADS-B in Beast, AVR and SBS, APRS as a KISS TNC over TCP, on
  127.0.0.1 ([Part 1](#part-1-local-outputs)).
- **Everything built now, behind the gate** (question 1): the owner chose
  to write the whole transmit path now, frames, modulator and the
  device's transmit stream, after the risks were laid out (dormant code
  never exercised on hardware, a bug or a flag away from transmitting
  without a licence, AGENTS.md's rule against code that nothing calls).
  This design contains them: the gate at both ends of the path, every
  part but the last tested on synthetic samples read back by
  Radiolack's own decoders, and the device's part refused by the gate
  before it touches anything. Set aside: the gate, the greyed interface
  and the refusal point alone, the rest written at the enabling; the
  frames' builders alone.
- **Which functions** (question 2), approved by the owner: the five
  APRS functions of the [Inventory](#inventory)'s first table, built now
  behind the gate; POCSAG's amateur paging and the satellites' uplinks
  later, with their own plugins; the VFO's voice and CW, FT8 and WSPR
  not now; and never, not even greyed, what no amateur licence allows.
  Set aside: showing ADS-B's or AIS's transmission greyed, which would
  promise what no amateur licence gives.

# Part 1: local outputs

Implemented directly in the plugins' pull requests, on the owner's word
of 2026-12-06, and documented in [`plugins.md`](plugins.md) by them:
ADS-B's frames in Beast (port 30005), AVR (30002) and SBS (30003), APRS
as a KISS TNC over TCP (8001), on 127.0.0.1 alone, off by default, set
from this computer, a slow client dropped rather than waited for, in a
radio's own process too. What this design asks of them:

- **The KISS output's frames from its clients go to
  [`transmit.request`](#the-seam-transmitrequest)**, and nowhere else:
  data frames and the TNC's parameters alike. It is the seam where the
  transmit path attaches.
- Beast's timestamps are said unfit for multilateration, and the README
  tells the feeders to run with MLAT off.

# Part 2: transmission, built and greyed

## Who could transmit

- **The owner's devices**: the RTL-SDR Blog V3 and the SDRplay RSPdx-R2
  have no transmitter; the HackRF One transmits, half-duplex, from
  1 MHz to 6 GHz at a few milliwatts, unfiltered: its harmonics need a
  band-pass or low-pass filter before any antenna.
- **Through SoapySDR** in general: LimeSDR, bladeRF, ADALM-Pluto and
  USRP transmit; Airspy and SDRplay devices do not.
- Radiolack tells a device that transmits **by its driver's name**,
  `TRANSMIT_DRIVERS` (`hackrf`, `lime`, `bladerf`, `plutosdr`, `uhd`),
  never by asking the device about a transmit direction, which the
  receive source never names and the stand-in refuses.
- A transceiver keyed through a sound card and its PTT is not in this
  design: a later one, if asked.

## Inventory

**Functions that an amateur licence allows**, built and shown greyed,
APRS's now and the others with their plugins (question 2):

| Plugin | Function | What it does once enabled |
| --- | --- | --- |
| APRS | Frames from KISS programs | Transmits the frames that YAAC, Xastir or an iGate send to the TNC, whose source is the station's call sign. |
| APRS | Position beacon | Transmits the station's position, from the antenna's position, at an interval, with its symbol, comment and path. |
| APRS | Acknowledgements | Answers with an `ack` the messages addressed to the station's call sign. |
| APRS | Messages | Sends a message, or replies to one from the journal. |
| APRS | Digipeating | Repeats the frames whose path asks for it: `WIDE1-1` (fill-in) and the station's call sign. |
| POCSAG (with its plugin) | Amateur paging | Sends pages on the amateur paging frequencies, as DAPNET's transmitters do. |
| Satellites (with their plugin, [`plugins.md`](plugins.md), Satellites) | APRS uplinks | Transmits APRS's frames, beacon and messages to amateur satellites' APRS digipeaters, the ISS's included, on the uplink corrected for the Doppler. |
| Satellites (with the VFO's voice, designed apart) | Voice uplinks | Transmits the voice to amateur satellites' FM repeaters, with their tone and the Doppler's correction. |
| SSTV (with its plugin, [`plugins.md`](plugins.md), SSTV; its modulator with the VFO's voice) | Send an image | Transmits an image in an SSTV mode, with the station's call sign over it and in its FSK ID, through the SSB or FM modulator that the VFO's voice transmission brings. Built and shown greyed since SSTV's pull request 7 (plugins/sstvsend.py): the image's audio, read back by the plugin's own decoder in the tests, and its request, which `transmit.request` refuses. |

**Not a plugin's**, each for a design of its own, not built: the VFO's
voice and CW, the digital modes' beacons (FT8, WSPR).

**Never built, never shown, not even greyed**, whatever is decided
later, as no amateur licence allows them: ADS-B, Mode S and Mode A/C,
AIS, the ISM sensors' protocols, pagers outside the amateur bands,
anything outside the amateur bands, and the re-emission of signals
received outside the amateur service (a replay). A digipeater's
re-emission of amateur frames is the amateur service's own, and stays
in the first table.

## The path

One direction, from what asks to transmit to the device, each stage a
module of its own:

1. **Origins**: a KISS client's frame (APRS's output), or one of the
   plugin's own functions (beacon, acknowledgement, message,
   digipeating).
2. **The seam, `transmit.request`**: every request to transmit passes
   through it ([below](#the-seam-transmitrequest)).
3. **Checks** (`transmit.check`), pure: the station's settings, the
   function's switch, identification, the band, the rate.
4. **Frames** (`plugins/ax25.py`, `plugins/aprs.py`'s writers): AX.25 UI
   frames with their FCS, bit stuffing, NRZI, flags; APRS's position,
   message and acknowledgement fields; a digipeated frame's path with its
   H bit and the station's call sign, `WIDE1-1` used up.
5. **Modulation** (`plugins/afsk.py`'s modulator), pure: AFSK at
   1200 bauds, 1200 and 2200 Hz, continuous phase, a preamble of flags
   (TXDELAY) and a tail; then FM of 3 kHz' deviation, as I/Q at the
   device's rate, at the channel's offset; never the receive path's
   modulator of the tests, which stays apart.
6. **Channel access** (`transmit.Channel`): one transmission at a time
   per radio, a queue of a few frames, CSMA, p-persistence and slot
   time, on the plugin's own detector of a busy channel, and a time-out
   that ends any transmission.
7. **The keying point, `transmit.Key`**: the one place where samples
   reach a device ([below](#the-keying-point)).

Stages 3 to 6 take the next stage as a parameter: the tests drive them
into a collecting sink of the tests' own, never through the seam and
never into the keying point.

### The seam, `transmit.request`

- `request(origin, plugin, radio, frame)`: the one function through
  which anything asks to transmit. Its first statement refuses while
  `ENABLED` is False: it counts the request for the plugin's state
  (`refused`), logs at most once a minute ("APRS: a KISS program sent 3
  frames to transmit; Radiolack does not transmit"), by `Losses`, and
  returns the refusal. Nothing after it runs.
- The KISS output's reader keeps the stream's framing, bounds a frame to
  1 KiB and a client's unread bytes to 64 KiB, drops a client beyond,
  and keeps a well-behaved client connected, so that an iGate that
  beacons goes on receiving. The TNC's parameters (TXDELAY,
  persistence, slot time, TX tail, full duplex, hardware) are refused at
  the same point: once enabled, Radiolack's own channel settings rule.
- Once enabled, it runs the checks, builds and queues; still, the
  keying point checks the gate again.

### The keying point

- `transmit.Key.send(samples)`: the only code that hands samples to a
  device, and the only caller of `soapytx`'s functions. Its first
  statement raises `TransmitDisabled` while `ENABLED` is False, before
  any other line, any device call or any import of the device's module.
- **`soapytx.py`**, the one module of the package that names
  `SOAPY_SDR_TX`, `setupStream` in that direction and `writeStream`:
  half-duplex on the radio's own device, through its reading thread,
  which alone calls the device: between two reads, the receive stream
  deactivated, the transmit stream set up, its gain set, written,
  closed, the receive stream back. Its functions check the gate as
  their first statement too.
- The transmit gain starts at the device's lowest, the HackRF's AMP off,
  and never goes above the station's power setting.
- **Never exercised before the enabling**: the tests check that the
  gate refuses it before anything, and the stand-in records nothing; its
  first run is the enabling's, on a dummy load. That is the risk the
  owner accepted; the gate's two checks, the static tests and the
  stand-in hold it.

## Settings

- **The station**, in Settings, this computer's interfaces alone, as
  remote access: Call sign (empty), the bands the licence allows, among
  the band plan's amateur bands (none), and Power, the device's
  transmit gain (its lowest). Empty, none and lowest are the defaults:
  nothing personal ships, and an empty call sign refuses every
  transmission, enabled or not.
- **Each function's**, in the plugin's settings, with generic defaults:
  the beacon's interval (30 min, 10 min at least), comment (empty),
  symbol and path (`WIDE1-1`); a switch per function, off.
- **Only this computer's interfaces change them**, the functions'
  switches included; a remote device sees them.
- **While `ENABLED` is False**, none is changeable: the interface greys
  them, and the engine refuses their command at the seam's refusal; the
  store neither reads nor writes them, so that a file written by a
  later version changes nothing.
- No setting, file, start option, environment variable or client
  changes `ENABLED`: there is no `--transmit`.

## The interface

- **In the plugin's settings panel**, after its own settings and its
  outputs, a section **Transmit**: one line per function of the
  inventory, its switch off and greyed (`disabled`, at the interface's
  disabled opacity, as the other greyed controls), and a short line of
  what it does. The section's head holds a text button, **Why?**, and
  its note.

  ```
  Transmit                                                   Why?
  ( ) Position beacon         Your position every 30 min
  ( ) Acknowledgements        Answer messages sent to you
  ( ) Messages                Send and reply from the journal
  ( ) Digipeating             Repeat frames that ask for it
  ( ) Frames from KISS        Transmit what KISS programs send
  Off: Radiolack does not transmit.
  ```

- **In Settings**, a part **Transmit**, after Remote access: Call sign,
  Bands and Power, greyed, with the same note and Why?.
- **The journal's message lines** get Reply, greyed, with the same
  Why?.
- **Why?** opens a card under the section, a sheet on a phone, as the
  lock's card opens, which Escape, a press outside or Close closes:

  > **Transmission is off**
  >
  > Transmitting on the amateur bands needs an amateur radio licence
  > and a call sign. This version of Radiolack does not transmit, and
  > no setting can change that: a later version will turn these
  > functions on, once its owner holds a licence and has decided so.
  >
  > This receiver cannot transmit. *(or, on a device of
  > `TRANSMIT_DRIVERS`: This device can transmit, through a filter,
  > once transmission is turned on.)*
  >
  > [Close]

- The same section, wording and card for **every plugin** that has
  transmit functions: a plugin declares them, `Plugin.transmit`, each an
  id, a name and its line, which the hello carries with `transmit`, the
  gate's value; the interface draws them. A plugin without any shows no
  section.
- **Accessibility**: the switches are `aria-disabled` and stay
  focusable, so that a screen reader reads them and their note
  (`aria-describedby`); Why? has `aria-expanded`; the card is a
  non-modal dialog named by its heading. No colour alone says off.
- No emoji and no lock icon: the greyed switches and the note say it,
  in the mockup's style; the amber lock stays the reserved receiver's.
- The same on a remote device.
- The plugins state gives each plugin's `refused`, the requests refused
  since it started; the tab's head shows "Frames to transmit refused:
  3" under KISS's output once there are some, with Why?.

## Safeguards

1. **One gate, in the code**: `radiolack/transmit.py` holds
   `ENABLED: Final = False`, a literal. Only a commit to the source,
   reviewed, then a release, changes it. A test reads the package's
   syntax trees: `ENABLED` is assigned once, to the literal `False`; no
   module assigns to it, imports it under another name, reaches it
   through `setattr`, `globals()` or `importlib`; no test does either:
   **no test ever sets it True**.
2. **Checked at both ends**: first statement of `transmit.request` and
   of `transmit.Key.send`, and of each of `soapytx`'s functions. Tests
   call each directly, with every argument well formed and the stand-in
   module loaded: each refuses, and the stand-in records nothing.
3. **No other path to a device**: a test reads the package for
   `SOAPY_SDR_TX`, a transmit direction's value, `writeStream`, a
   transmit-named setting written (`soapy.transmit_named`) and a PTT,
   and finds them in `soapytx.py` alone; it finds `soapytx` imported by
   `transmit.py` alone, and `transmit.Key` built by `transmit.py`
   alone. The receive source stays as it is: `SOAPY_SDR_RX` alone, its
   static test unchanged. The stand-in still refuses any direction but
   receive and `writeStream`, and records the request, which fails the
   test even when the code caught the refusal.
4. **Synthetic outputs only**: the frames' builders, the modulator and
   channel access are tested into a collecting sink, and Radiolack's own
   decoders read back what they made: AFSK audio into `afsk` and `ax25`,
   FM I/Q into APRS's channel input, each frame field for field; the
   modulated spectrum stays within its channel. Never through the seam
   or the keying point, which refuse.
5. **One refusal point**: every request to transmit, a KISS client's or
   a function's, a protocol command for a transmit setting included,
   ends at the seam's refusal, counted and logged at most once a
   minute.
6. **Nothing personal, nothing by default**: an empty call sign, no
   band, the lowest power, every switch off; a call sign that the
   station did not set refuses even once enabled.
7. **Never by an agent**: AGENTS.md says that only the owner changes
   `ENABLED`, that no check, test or tool transmits on any device, and
   that the code stays receive-only until this wording is merged.

## What enabling takes

Not designed here; the list that its decision starts from:

- **The owner's licence and call sign**, typed into the station's
  settings on this computer; every transmission identifies with it
  (AX.25's source address).
- **A decision row in [`scoping.md`](scoping.md)**, the owner's, naming
  the functions enabled, and a **review of AGENTS.md's safety rule**.
- **`ENABLED` set True** in a commit of its own, reviewed, released.
- **The law**: the amateur bands alone, those of the licence; its power;
  spurious emissions within limits, the HackRF's harmonics filtered;
  identification; and unattended operation (a digipeater, a beacon
  while nobody watches), which some administrations authorise apart.
- **Tests on a dummy load**: the transmitter into a dummy load, or an
  attenuator into a receiver, never an antenna, until its frequency,
  level, deviation and spectrum are checked; the stand-in SoapySDR
  module then learns a transmit direction behind the gate.
- **The questions left for then**: remote devices' rights, any local
  program's right to transmit through the KISS port, a station log of
  every transmission.

## Pull requests

After the local outputs' pull requests:

1. This design, and the rule's new wording in AGENTS.md, scoping.md,
   plugins.md and later-milestones.md.
2. The gate and the seam: `transmit.py` with `ENABLED`, `request` and
   its refusal (the KISS output's clients already routed there), the
   static tests of safeguards 1 to 3, `Plugin.transmit`, the hello's
   `transmit`, the plugins state's `refused`, the greyed Transmit
   sections and Why?'s card.
3. Frames and modulation: AX.25's and APRS's writers, the AFSK and FM
   modulator, their round trips through Radiolack's decoders.
4. APRS's functions and channel access, into the collecting sink; the
   station's and the functions' settings, greyed, refused, unsaved.
5. The keying point and `soapytx.py`, `TRANSMIT_DRIVERS` and the
   card's device line; its tests only of the refusal.

## Done when

The Transmit sections show greyed, with their card, on the desktop and
the iPhone; a beacon that YAAC sends to the KISS output is counted as
refused, nothing transmitted; every safeguard's test passes; and
`ENABLED` is the literal False.

## Where transmission stands (2026-12-09)

- Pull request 1, this design, merged as #182.
- Pull request 2: the gate, the seam and the KISS output's refusal
  merged with the local outputs (#184 to #186); its interface in a
  pull request of its own: `Plugin.transmit` (`TransmitFunction`), the
  hello's `transmit` and each plugin's, APRS's five functions, the
  settings' Transmit part greyed with Why?'s card, and safeguard 3's
  static test, which finds no `SOAPY_SDR_TX`, `writeStream` or PTT in
  the package, `soapytx` imported nowhere and `transmit.Key` made
  nowhere, as none exists yet. Why?'s card says nothing of the device
  until pull request 5 brings `TRANSMIT_DRIVERS`; the Settings menu's
  Transmit part, Call sign, Bands and Power, comes with pull request 4,
  with the station's settings it shows, and the journal's Reply with
  APRS's messages.
- Pull request 2's interface merged as #221.
- Pull request 3: AX.25's writers in `plugins/ax25.py` (`ui_frame`,
  `hdlc_bits`, `nrzi`, `digipeated`), APRS's in `plugins/aprs.py`
  (`position_field`, uncompressed, `message_field`, `ack_field`), the
  modulator in `plugins/afsk.py` (`modulate`, TXDELAY 300 ms and TXTAIL
  100 ms by default, the tones at equal levels; `fm`, 3 kHz of
  deviation at an offset, unit amplitude, the level left to the gain),
  read back in `tests/test_transmit_path.py` through `AfskDemodulator`
  and APRS's channel and decoder, field for field, and the FM's 99% of
  power within 12.5 kHz. A digipeater traces `WIDE1-1` as the New-N
  paradigm does, `CALL*,WIDE1*`; the destination's command bit is set,
  as AX.25 2.0 writes a command. Which frames a digipeater repeats, and
  how often, is channel access's, pull request 4.
- Pull request 4, split by the owner on 2026-12-09 into the engine (4a)
  and the interface (4b). 4a: `transmit.check` (an empty call sign
  refuses first, then the function's switch, the frame's source against
  the call sign, the frequency against the band plan's amateur bands that
  the licence names, `BandPlan.amateur`, and 20 frames a minute at most);
  `transmit.Channel` (a queue of 8 frames, KISS's default p-persistence
  63/256 and slot time 100 ms, one transmission at a time grouping the
  frames that fit within 10 s, `afsk.airtime` measuring them);
  `plugins/aprsfunctions.py`, the five functions' frames (the beacon
  every 30 minutes, 10 at least, a house symbol by default, path
  `WIDE1-1`; an acknowledgement to every copy of a numbered message to
  the call sign, SSID 0; a message sent again 30 s after, then twice as
  long each time, five sends in all, until acknowledged; a digipeated
  frame once within 30 s, as Direwolf does; KISS's frames as they come),
  their destination `APZRLK`, APRS's experimental prefix; and the
  protocol's `transmit` command, refused first by `transmit.configure`,
  this computer's alone. Nothing runs them: no plugin builds its
  functions, which need a call sign, until the enabling; the tests drive them into a list, read
  back through APRS's decoder. 4a merged as #225. 4b, chosen by the owner
  on mock-ups on 2026-12-09: each function's settings under its switch,
  greyed at their defaults, which the hello carries
  (`TransmitFunction.settings`: the beacon's Interval, Symbol, Comment and
  Path, the messages' Path); the journal's Reply, greyed, on a message from
  one station to another alone (the message's `reply`), always shown, as a
  touch screen has no hover, opening Why?'s card; and the Settings menu's
  Transmit part after Remote access, Call sign, Bands, a small box per
  amateur band of the plan in use, and Power, a slider at its lowest, all
  greyed, with the note and Why?, whose card opens under the part
  (`web/transmitsettings.js`). None of them sends anything to the engine.
- Pull request 5: the satellites' APRS uplink
  ([`plugins.md`](plugins.md), The uplinks, greyed, and Where the uplink
  stands): one greyed switch below the satellites' settings, the
  frames' path and the Doppler's correction behind the gate
  (`aprsfunctions.uplink`, `through`).

## Open questions

None left for this design: the enabling's are in
[What enabling takes](#what-enabling-takes).
