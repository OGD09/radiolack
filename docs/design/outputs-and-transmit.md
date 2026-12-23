# Local outputs and transmission

Designed with the owner on 2026-12-06, one question at a time, after
0.33.0. Two things: the plugins' **local outputs**, which hand what the
plugins decode to the user's own programs on this computer; and
**transmission built and greyed**: the transmit functions that an
amateur licence allows, built behind one gate, shown in the interface
greyed, and none of them able to transmit until the owner, licensed,
decides otherwise. On 2026-12-13, the VFO's voice joined them,
designed apart ([Part 3](#part-3-the-vfos-voice)).
[`scoping.md`](scoping.md) holds the decisions, and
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
  not now (the voice designed on 2026-12-13, [Part 3](#part-3-the-vfos-voice);
  FT8's QSO, FT4's since 2026-12-22, and WSPR's beacon built and greyed
  with their plugin, the owner's choice on 2026-12-20, amending this answer:
  [`plugins.md`](plugins.md), FT8 and WSPR's transmission, greyed; LoRa
  APRS's five functions with LoRa's plugin, decided on 2026-12-23); and
  never, not even greyed, what no amateur licence allows.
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
| Pagers (with its plugin, [`plugins.md`](plugins.md), Pagers; designed on 2026-12-17) | Send a page | Sends a POCSAG page that the user writes, numeric or alphanumeric, to an address on the amateur paging frequency, 439.9875 MHz where the band plan names it, with an identification page that carries the call sign. Never as a DAPNET transmitter, which would need the network and an account, and never outside the amateur bands. Built and shown greyed since Pagers' pull request 8 (plugins/pagersend.py): the POCSAG encoder and the FSK modulator, read back by the plugin's own channel and decoder in the tests, and its request, which `transmit.request` refuses. |
| Satellites (with their plugin, [`plugins.md`](plugins.md), Satellites) | APRS uplinks | Transmits APRS's frames, beacon and messages to amateur satellites' APRS digipeaters, the ISS's included, on the uplink corrected for the Doppler. |
| Satellites (with the VFO's voice, [Part 3](#part-3-the-vfos-voice)) | Voice uplinks | Transmits the voice to amateur satellites' FM repeaters, with their tone and the Doppler's correction. |
| SSTV (with its plugin, [`plugins.md`](plugins.md), SSTV; its modulator with the VFO's voice) | Send an image | Transmits an image in an SSTV mode, with the station's call sign over it and in its FSK ID, through the SSB or FM modulator that the VFO's voice transmission brings ([Part 3](#part-3-the-vfos-voice), pull request 5). Built and shown greyed since SSTV's pull request 7 (plugins/sstvsend.py): the image's audio, read back by the plugin's own decoder in the tests, and its request, which `transmit.request` refuses; past it, since the voice's pull request 5, the voice's push to talk, modulators and log (`voice.Voice.image`), read back through `demod` and the decoder. |
| FT8, FT4 and WSPR (with their plugin, [`plugins.md`](plugins.md), FT8 and WSPR; designed on 2026-12-20, built greyed in its pull request 8a on 2026-12-21, FT4's in 9c on 2026-12-22, through `voice.Voice.image`) | FT8's and FT4's QSO | Transmits FT8's or FT4's six standard messages from the station's call sign and locator, a CQ in the Mode chosen or a Reply to one from the journal in the CQ's mode, Auto Seq moving to the next as the other station answers, in the slot and at the audio frequency chosen, stopped by a watchdog; WSJT-X's UDP requests that would transmit reach the same refusal. |
| FT8 and WSPR (the same; built greyed in its pull request 8b on 2026-12-21) | WSPR beacon | Transmits WSPR's beacon, the call sign, locator and power, on a share of the slots, 20% by default, within WSPR's 200 Hz, following WSPR's band hopping if asked. |
| LoRa (with its plugin, [`plugins.md`](plugins.md), LoRa APRS's transmission, greyed; designed on 2026-12-23) | LoRa APRS's position beacon, acknowledgements, messages, digipeating and frames from KISS programs | APRS's five functions above, their frames written as LoRa APRS's text and sent by a LoRa modulator, on the amateur bands and in the clear alone, never encrypted. Built and shown greyed since LoRa's pull request 10 (plugins/lorasend.py): the frames as LoRa's chirps, read back by the plugin's own channel and decoder in the tests, and their request, which `transmit.request` refuses. |

**Not a plugin's**: the VFO's voice, in FM, USB, LSB and AM, designed
on 2026-12-13 ([Part 3](#part-3-the-vfos-voice)); for a design of its
own, not built: the VFO's CW. The digital modes' beacons, FT8 and WSPR,
left here on 2026-12-06, became their plugin's on 2026-12-20, the
owner's choice ([`plugins.md`](plugins.md), FT8 and WSPR, the ninth
plugin).

**Never built, never shown, not even greyed**, whatever is decided
later, as no amateur licence allows them: ADS-B, Mode S and Mode A/C,
AIS, the ISM sensors' protocols, LoRaWAN, pagers outside the amateur bands,
anything outside the amateur bands, and the re-emission of signals
received outside the amateur service (a replay). A digipeater's
re-emission of amateur frames is the amateur service's own, and stays
in the first table. Meshtastic is left out too, by the owner's choice
(2026-12-23): its networks are encrypted by default, which the amateur
service forbids, and amateurs' use of it in the clear is not taken up.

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
  1 KiB, a client's unread bytes to 64 KiB and its frames to 100 within
  a second, which 1200 bauds never reach, drops a client beyond,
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
  remote access: Call sign (empty), Locator (empty, four characters,
  for FT8's messages, which From the antenna's position would fill since
  FT8's pull request 8a), the bands the licence allows, among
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
  Locator, Bands and Power, greyed, with the same note and Why?.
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
- **The questions left for then**: any local program's right to
  transmit through the KISS port; and the check of a digipeated frame,
  which `transmit.check` refuses today as its source is another station,
  though the digipeater identifies by its call sign in the path. Remote devices' rights and the log of
  every transmission were settled with the voice on 2026-12-13
  ([Part 3](#part-3-the-vfos-voice), decisions 6 and 9).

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

# Part 3: the VFO's voice

Designed with the owner on 2026-12-13, one question at a time, after
0.43.0, as the satellites' design placed it on 2026-12-08, right after
SSTV. The voice transmitted at the VFO's frequency, in its mode, from
the microphone of the page that presses TX: built now behind the same
gate, `transmit.ENABLED`, and shown greyed, as Part 2's functions are.
It brings the modulators that SSTV's Send an image and the satellites'
voice uplinks wait for. Every rule of Part 2 holds: one gate, the seam
refusing first, the keying point refusing again, nothing personal by
default, the amateur bands alone, and nothing ever transmitted.

Why: the owner wants the voice there the day a licence comes, on the
repeaters on the ground, the satellites' FM repeaters and shortwave,
and complete: every choice a setting the user may change, with safe
defaults.

## The voice's decisions (2026-12-13)

Taken with the owner, in this order:

1. **Everything built now, the microphone included**, the owner's
   choice over building all but the microphone's path (its capture in
   the page and its stream to the engine, the largest dormant part
   yet, written at the enabling) and over the modulators alone. The
   microphone never opens while the gate is shut: the page never asks
   for it ([The voice's safeguards](#the-voices-safeguards)).
2. **The microphone of the page that presses TX**: this computer's
   window, a remote browser or the iPhone, through the browser's own
   capture, sent over the stream that already carries the audio. Set
   aside: a sound file sent on the same button, a form of replay;
   the computer's sound card read by the engine, a new dependency that
   no remote device could use.
3. **FM, USB, LSB and AM**, the VFO's modes that transmit, the owner
   adding AM, knowing that an unfiltered SDR transmitter's steady
   carrier heats and radiates more. In any other mode of the VFO (WFM,
   SAM, CW, DRM), TX stays greyed and says why. Set aside: FM and SSB
   alone.
4. **Repeaters: the shift automatic, settable by hand**: on a
   repeater's output that the band plan names, TX transmits on its
   input; the shift may be set to none or to a value typed; a CTCSS
   tone, none by default, and a 1750 Hz tone burst. The readout always
   shows the frequency transmitted on. Set aside: the shift and tone by
   hand alone, which transmits on the repeater's output when the user
   forgets; the shift and tone kept in each bookmark, which would
   extend the bookmarks' file.
5. **Push to talk in two modes**: held, by default, the mouse, a
   finger or Space on the focused button; and pressed once to start and
   again to stop, a setting. In both: a longest transmission, 3 minutes
   by default, from 30 s to 10 min; the engine ending a transmission
   that no audio reaches for half a second, whatever the page does; a
   change of the VFO's frequency, mode or receiver ending it; one
   device transmitting at a time. Set aside: a fixed longest
   transmission.
6. **Paired devices transmit when this computer allows it**: a switch,
   Allow paired devices to transmit, off by default, in Settings'
   Transmit part, this computer's alone; the station's settings and the
   voice's switch stay this computer's; while a remote device
   transmits, this computer's interface shows it with Stop. Set aside:
   this computer alone; every paired device without a switch.
7. **The audio's chain fixed, with Advanced settings**: a fixed chain
   and one setting, Mic level, with a meter, the owner asking for an
   Advanced section beside it: compression, bass and treble, FM's
   deviation (2.5 or 5 kHz) and VOX, every one at the fixed chain's
   value by default, VOX off. Set aside: the fixed chain alone; VOX
   left out.
8. **TX beside the mode chip**, always shown, greyed with Why?; an
   arrow beside it opens the Voice card, which holds the voice's
   settings; on the iPhone, a large TX within the thumb's reach. The
   station's settings stay in Settings' Transmit part. Set aside: a
   Voice tab in the plugins' pane, hidden with the pane; everything in
   Settings, a menu to open for a repeater's tone.
9. **Identification, complete and chosen by the user**, the owner
   asking for every choice to be a setting: a reminder to say the call
   sign, on by default; an automatic identification, off by default,
   in CW or in the user's own recorded voice; and a log of every
   transmission, on by default, the voice's, APRS's and SSTV's, the
   voice itself never kept. Set aside: a logbook of contacts with ADIF's
   export, a program of its own, for a design of its own, which may read
   this log.
10. **The device that transmits: the shown receiver's, or another
    chosen**: by default the shown receiver's device, half-duplex, its
    reception paused while it transmits; a setting, Transmit through,
    chooses another receiver whose device transmits, so that one
    receiver listens while another transmits, a satellite's downlink
    heard during its uplink. Follow of a satellite takes its FM
    repeater's uplink, its Doppler's correction and its tone. Set
    aside: the shown receiver's device always.

## The voice's path

Part 2's path, with a stream in place of frames:

1. **The page's capture** (`web/voicecapture.js`): the microphone
   through `getUserMedia`, audio alone, never video, asked at TX's
   press, or while VOX is armed, and closed at the release; an
   AudioWorklet that resamples it to 12 kHz, mono, and sends it in
   blocks of 20 ms over `/stream`, a binary message of its own beside
   the received audio's. The only module of the interface that names
   `getUserMedia`; its first statement returns while the hello's
   `transmit` is false.
2. **The window's permission** (`window.py`): WebKitGTK asks the
   application for a page's microphone; Radiolack's handler refuses
   while `transmit.ENABLED` is False, and grants the audio alone, to
   Radiolack's own page alone, once enabled. A remote browser asks its
   user, as browsers do; the iPhone's Safari needs a secure context,
   which remote access's HTTPS gives, checked on the iPhone in the
   interface's pull request; where it refuses, TX says why.
3. **The seam**: TX's press is the protocol's `ptt` command, which
   `transmit.request("voice", "vfo", radio, b"")` refuses first, as
   every request; the audio's blocks that reach the engine without a
   transmission open are dropped, which while the gate is shut is all
   of them, and none is sent.
4. **The checks** (`transmit.check`, extended): the call sign set, the
   voice's switch on, the device allowed to transmit, the VFO's mode
   among FM, USB, LSB and AM, and the whole channel transmitted, the
   frequency after the shift or the Doppler with the mode's occupied
   band, within a band that the licence names.
5. **Push to talk** (`transmit.Ptt`): the session's state, held or
   pressed, its device, its longest time, the half second without
   audio, the reason it ended; one at a time per transmitting device.
6. **The audio's chain and the modulators** (`modulate.py`), pure:
   below.
7. **The keying point**, `transmit.Key`, unchanged: Part 2's pull
   request 5, `soapytx.py`, which switches a half-duplex device between
   its two streams through its reading thread.

Stages 4 to 6 take the next stage as a parameter, as Part 2's do: the
tests drive them on a clock of their own into a collecting sink.

## The modulators

`src/radiolack/modulate.py`, shared by the voice, SSTV's Send an image,
the satellites' voice uplink and APRS's FM, pure functions of audio at
12 kHz into I/Q at the device's rate and the channel's offset, the
level left to the gain:

- **FM**: pre-emphasis of 750 µs, the deviation limited to 2.5 kHz,
  5 kHz with Advanced's setting, the CTCSS tone added after the
  pre-emphasis at 10% of the deviation, and the 1750 Hz burst. APRS's
  `afsk.fm` becomes a call to it, its tests unchanged.
- **USB and LSB**: the audio band-passed, its analytic signal by a
  Hilbert filter, the other sideband suppressed by 40 dB at least.
- **AM**: the carrier and both sidebands, modulated at 90% at most, its
  peaks clipped there.
- **The chain before them**, the fixed one: a band-pass from 300 Hz to
  2700 Hz, 3000 Hz in FM; an automatic level, slow to rise and quick to
  fall; a peak limiter, so that no mode exceeds its channel or the
  power set. Advanced's settings change it: Compression (Off, Light by
  default, Strong), Bass and Treble (−6 to +6 dB, 0 by default).
- **CW identification's audio**: the call sign in Morse as a keyed
  tone, its edges shaped over 5 ms, at the speed and pitch set, through
  the same modulator as the voice.
- **Their tests** read every output back through Radiolack's own
  demodulators, `demod`'s NFM, USB, LSB and AM: the audio's correlation
  with the audio sent, the CTCSS tone and the 1750 Hz burst at their
  frequencies, the CW's call sign by its timing, the occupied band
  within the mode's (FM 11 kHz at 2.5 kHz of deviation, SSB 2.7 kHz,
  AM 6 kHz) and the other sideband's suppression; never through the
  seam nor the keying point.

## Repeaters

- **Shift**: Automatic, by default, None, or a value typed in kHz, plus
  or minus. Automatic reads the band plan: on an
  `amateur-repeater-output` entry that carries `shift_hz`, TX
  transmits on the frequency plus that shift, its input; elsewhere,
  simplex. The four plans gain `shift_hz` on their repeaters' outputs,
  from the primary documents that band-plan.md names, as every edge
  is; an output without it stays simplex under Automatic, and the Voice
  card says so.
- **Tone**: None, by default, or a CTCSS tone among the standard 50,
  67.0 to 254.1 Hz, as the satellites' file reads them.
- **1750 Hz**: a button in the Voice card that transmits the burst
  while held, 3 s at most, through the same checks and push to talk.
- **The readout** shows, while TX is held and in the Voice card, the
  frequency transmitted on, `TX 145.000.000`, and the time left before
  the longest transmission ends it. While the engine transmits, its
  lamp shows at the frequency's left: a red dot with the letters TX, so
  that colour alone never says it, appearing in 0.12 s and leaving in
  0.25 s (the owner, 2026-12-18, among five lamps). The engine's
  transmit state alone lights it, never a press on TX.
- **Satellites**: during Follow of a satellite whose list gives an FM
  repeater's uplink, TX takes that uplink, corrected for the Doppler as
  `orbits.uplink_correction_hz` gives it, and its tone, in place of the
  shift and tone set; the readout shows the corrected uplink; the
  band's check reads it.

## Push to talk

- **Push-to-talk mode**: Hold, by default, or Toggle, a press to start
  and another to stop.
- **Longest transmission**: 3 min by default, from 30 s to 10 min, in
  steps of 30 s. At its end the transmission stops, and a held TX must
  be released and pressed again.
- **The engine ends a transmission** whatever the page does: half a
  second without the audio's blocks (the page closed or hidden, the
  iPhone locked, the connection lost, the microphone unplugged); the
  VFO's frequency, mode or receiver changed; the device lost; the
  longest time reached; Stop pressed on this computer.
- **One device at a time**: while one transmits, TX on the others shows
  "Transmitting from roamer", the device's name as remote access gives
  it, and refuses.
- **Half-duplex**: on the shown receiver's device, its reception paused
  while it transmits, the spectrum and the waterfall holding a
  Transmitting mark, the audio silent, and back at the release.
  **Transmit through**, in the Voice card: the shown receiver, by
  default, or another receiver whose device transmits
  (`TRANSMIT_DRIVERS`), which then transmits while the shown one keeps
  listening; a receiver whose device cannot transmit is listed greyed,
  with why.

## Identification

In Settings' Transmit part, this computer's alone, as the station's
settings are:

- **Reminder**: On, by default, or Off; Interval, 5, 10 (by default),
  15 or 30 minutes; Form, the call sign blinking beside TX (by
  default), a line in the status line, or both. At TX's first press
  after the interval without transmitting, the reminder shows; it
  sends nothing.
- **Automatic identification**: Off, by default, CW or Voice. When: at
  the end of each transmission, every N minutes while transmitting, or
  both. CW: Speed, 15 to 30 words a minute, 20 by default; Pitch, 600
  to 1000 Hz, 800 by default; Level against the voice. Voice: the
  user's own call sign, recorded once from the Voice card's Record
  button, 5 s at most, listened to again and kept on this computer,
  `$XDG_CONFIG_HOME/radiolack/voice-id.wav`; the user's own
  announcement alone, never a replay of what was received. Both
  refuse without a call sign set.
- **Log of transmissions**: On, by default, or Off; Format, text (by
  default) or CSV; one file a month in the recordings folder,
  `transmissions-YYYY-MM.txt` or `.csv`, a line per transmission: its
  start in UTC, the function (voice, APRS, SSTV), the frequency
  transmitted on, the mode, the shift, the tone, how long, the device
  that pressed and why it ended. Never the voice, nor a frame's
  content beyond its function.

## The voice's settings

- **The station's**, Settings' Transmit part, this computer's alone:
  Call sign, Bands and Power, as Part 2 has them; **Voice**, the
  function's switch, off; **Allow paired devices to transmit**, off;
  and Identification, above.
- **The Voice card's**, behind the arrow beside TX: Shift, Tone, the
  1750 Hz button, Push-to-talk mode, Longest transmission, Transmit
  through, Mic level with its meter, and Advanced, folded: Compression,
  Bass, Treble, FM deviation and VOX. The radio's settings, saved with
  the radio once enabled, changed from this computer, or from a paired
  device while it may transmit; Mic level and VOX are each interface's
  own, kept with its preferences, as each device's microphone differs.
- **VOX**: Off, by default; Threshold, the microphone's level that
  keys; Hang, 0.5 to 3 s, 1 s by default. While armed, the microphone
  stays open and the page shows "VOX armed" beside TX at all times;
  the longest transmission and the engine's half second hold; VOX
  disarms when its page closes or hides, and is never armed at start
  nor saved armed.
- **While `ENABLED` is False**, all of them greyed at their defaults,
  the engine refusing their command at `transmit.configure`, the store
  neither reading nor writing them, as Part 2's.

## The voice's interface

- **TX**, a button beside the mode chip under the frequency, always
  shown, greyed (`aria-disabled`, focusable, its note by
  `aria-describedby`), Why? opening Part 2's card; an arrow beside it
  opens the Voice card, as the mode chip opens the Mode and filter
  panel. Held, `aria-pressed` in Toggle.
- **The iPhone**: TX large in the bottom bar, within the thumb's reach,
  the Voice card a sheet rising from the bottom edge over a scrim, as
  the pane's settings do.
- **While transmitting** (once enabled): TX lit with its label, the
  readout's lamp, its `TX` frequency and the time left; on this computer, a
  banner "Transmitting from iPhone" with Stop when a remote device
  transmits; on every other device, "Transmitting from …".
- **The meter**: the microphone's level beside Mic level, empty while
  the microphone is closed, which it always is while greyed.
- No emoji, no microphone icon in place of a label: the text says TX,
  VOX armed and Transmitting, in the mockup's style.

## The voice's safeguards

Part 2's seven hold; added:

1. **The microphone never opens while the gate is shut**: `web/voicecapture.js`
   alone names `getUserMedia`, its first statement returns while the
   hello's `transmit` is false; a Node test runs it with a stand-in
   `navigator.mediaDevices` and finds no call; the browser tests find
   none either. `window.py`'s permission handler refuses while
   `ENABLED` is False, a test reading it.
2. **No test or check opens a real microphone**: the capture's tests
   run on a stand-in stream, the browser tests on no media device.
3. **The audio's blocks are dropped** without an open transmission,
   counted, never kept nor written.
4. **The engine ends every transmission by itself**: the half second,
   the longest time, the VFO's changes; tested on the state's own clock.
5. **The voice identification's recording** is the user's own call
   sign, recorded from the Voice card alone, greyed with the rest while
   the gate is shut.
6. **The readout's lamp lights from the engine's transmit state
   alone**, never from TX pressed or held. Nothing carries that state
   while the gate is shut, so the lamp is built with it, once the owner
   enables transmission. A browser test then presses and holds TX with
   the gate shut and finds the lamp off.

## The voice's pull requests

1. **This design**, the rule's sentence on the microphone in AGENTS.md,
   scoping.md's row and plugins.md's pointers. Done when merged.
2. **The modulators**: `modulate.py`, the fixed chain and Advanced's
   settings as parameters, FM with pre-emphasis, CTCSS and 1750 Hz,
   USB, LSB, AM, the CW identification's audio; `afsk.fm` through it.
   Done when every output reads back through `demod`'s demodulators
   within its occupied band, APRS's tests unchanged.
3. **The engine's voice, behind the gate**: `transmit.Ptt`, its two
   modes, its longest time, its half second and its end's reasons; the
   checks for the voice; the shift, Automatic from the four plans'
   `shift_hz`, sourced, None or typed, the tone and the burst; Follow's
   uplink; Transmit through; the identification's reminder and
   automatic identification's timing; the log's lines in text and
   CSV; the protocol's `ptt`, `voice` and the audio's binary message,
   refused first, its settings unsaved. Done when the tests drive it on
   its own clock into a list, `transmit.request` refusing every
   request, and `protocol.md` says the messages.
4. **The interface, greyed**: TX and its Why?, the Voice card and
   Advanced, the meter, the banners, Settings' Transmit part's Voice,
   Allow paired devices and Identification, the iPhone's TX and sheet;
   `web/voicecapture.js` and `window.py`'s handler, never asking while
   the gate is shut. May be split, as earlier interfaces were, into the
   desktop's and the iPhone's. Done when every control shows greyed at
   its default, on the desktop and the iPhone, with Why?'s card, and
   safeguard 1's tests pass.
5. **SSTV's Send an image through the modulators**: its audio in the
   VFO's mode, at the VFO's frequency with the shift, through push to
   talk's one transmission at a time and the log; still refused. Done
   when the image's I/Q reads back through the demodulator and the
   SSTV decoder.

Part 2's pull request 5, the keying point and `soapytx.py`, stays
Part 2's, and brings the half-duplex switch that the voice uses.

## Where the voice stands

- Pull request 1, this design, merged as #256.
- Pull request 2, the modulators: `src/radiolack/modulate.py`. The
  chain's automatic level follows the voice's peaks, each millisecond's,
  quick to follow a louder one (2 ms) and slow to let it go (0.5 s);
  Compression's Off, Light and Strong divide the distance to −6 dBFS by
  1, 2 and 4, the gain within −30 and +20 dB, nothing quieter than
  −40 dBFS raised further. FM's clipper sits after the pre-emphasis,
  followed by a filter of 3 kHz; the burst is 80% of the deviation
  after the pre-emphasis. SSB's and AM's envelopes are limited and
  filtered twice, under full scale by the filters' overshoot, so that a
  voice far beyond full scale keeps the other sideband 40 dB down and
  AM within 90%. The step to the device's rate goes through 192 kHz,
  then a straight line between samples, about 0.4 s of computation for
  a second at 8 MS/s. `afsk.fm` calls `modulate.fm`, APRS's tests
  unchanged. `tests/test_modulate.py` reads every mode back through
  `demod`'s demodulators, the CTCSS tone through the discriminator
  before NFM's high-pass, and the CW's call sign by its timing.
  Merged as #258.
- Pull request 3, the engine's voice behind the gate:
  `transmit.Ptt`, `transmit.check_voice`, `transmit.voice_audio` and
  `src/radiolack/voice.py`. The four plans' repeater outputs carry
  `shift_hz` where their documents give the input (band-plan.md, The
  repeaters' shifts): Europe's and France's on 6 m, 2 m, 70 cm and
  23 cm, the Americas' on 10 m, 6 m, 2 m, 1.25 m, 33 cm and 23 cm,
  Asia-Pacific's none, its plan naming no shift. Automatic takes it, an
  output without one simplex. The channel checked within the licence's
  bands is the mode's: FM's by Carson's rule, the deviation plus 3 kHz
  and the filter's edge, SSB's and AM's to 2.9 kHz. Push to talk's
  session is one device's at a time; a held TX that reached the
  longest time must be released before a press starts another. The
  reminder shows at the first press and at the first press once the
  interval has passed since it last showed, so that it comes back every
  interval during a long contact too. The automatic identification
  every interval counts from the latest one, the first transmission's
  start standing for one; at the end, it follows the release, the
  silence or the longest time, never a lost device; while
  transmitting, it takes the voice's place for its length. The log
  writes the month's file in the recordings folder, readable by the
  user alone, a CSV file starting with its header, the device's name
  in printable characters. The protocol's `ptt` and `voice` messages
  and the voice's audio, kind 4, are refused and counted
  (protocol.md); the hello gives the settings' defaults and choices
  (`voice`). Nothing builds `voice.Voice` while the gate is shut: the
  tests drive it on their own clock into a list, read back through
  `demod`'s NFM. Merged as #259.
- Pull request 4, the interface, greyed: `web/voice.js` (TX, the Voice
  card and Advanced), `web/voicecapture.js` and `web/voice-worklet.js`
  (the microphone, never asked for while the hello's `transmit` is
  false), the Settings menu's Transmit part's Voice, Allow paired
  devices to transmit and Identification (`web/transmitsettings.js`),
  and `window.py`'s `permission-request` handler, which refuses every
  permission while the gate is shut. TX sits beside the mode, with an
  arrow that opens the Voice card too; on a touch screen a large TX
  takes the bottom bar's place between the step down and the menu's
  icon, and the card rises from the bottom edge as a sheet. The card's
  line says where TX would transmit, by the band plan's shift as the
  engine reads it (`bandplan.js`' `shift`), against `voice.planned` in
  the tests. Its controls show the hello's defaults; a press or a key
  leaves them. The meter stays empty, "The microphone is closed.". The
  banners, the reminder's and the time left's, wait for a transmission
  state, which the protocol does not carry while the gate is shut: the
  enabling adds them with it. `tests/test_voice_interface.py` drives
  the capture in Node against a stand-in for the browser's media
  devices, which a shut gate never asks, and checks that
  `voicecapture.js` alone names the microphone's call; the browser
  tests count the page's requests for the microphone, none, on the
  desktop and a phone. Merged as #260.
- Pull request 5, SSTV's Send an image through the modulators:
  `sstvsend.send` checks the VFO's mode and the mode's channel at the
  VFO's frequency plus the shift, or a followed satellite's uplink,
  within the licence's bands, then asks `transmit.request`, which
  refuses; past it, `voice.Voice.image` would take the image's audio,
  at 0.4 of full scale, where FM read back best, unclipped: the voice's
  checks, push to talk's one transmission at a time for the image's
  length, an image longer than Longest transmission refused rather than
  cut, TX's press and release left out meanwhile, the mode's modulator
  without the voice's chain, which an image's steady tones need not,
  the CTCSS tone kept, its audio modulated a quarter of a second at a
  time, half a second ahead of push to talk's clock, so that what it
  holds stays small whatever the image's length and the device's rate
  (the plugins' audit, SSTV-05), the automatic identification at its
  end, and the log's `sstv`, ended "the image sent". `tests/test_sstv_send.py` reads
  Robot 36 back through `demod`'s NFM, a repeater's input with its
  tone, and USB on 20 m, then `SstvDecoder`, the FSK ID included.

## The voice's done when

TX shows greyed beside the mode chip with Why?'s card, its Voice card
and Advanced at their defaults, and Settings' Transmit part with Voice,
Allow paired devices and Identification, greyed, on the desktop and the
iPhone; the modulators read back through Radiolack's demodulators; push
to talk's rules pass on their clock; no page asks for the microphone;
and `ENABLED` is the literal False.

## What the voice's enabling adds

To [What enabling takes](#what-enabling-takes), each after the
owner's licence:

- the microphone's permission checked in the window and on the iPhone;
- the HackRF into a dummy load, never an antenna, its modulators'
  spectrum measured there: FM's deviation and tone, SSB's other
  sideband, AM's depth, and the harmonics behind the filter;
- SSTV's FSK ID's bit order checked against MMSSTV's reading, which
  [`plugins.md`](plugins.md), Where SSTV stands, leaves open;
- the law's word on unattended keying, for VOX.
