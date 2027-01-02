<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/identity/radiolack-dark.svg">
    <img src="docs/identity/radiolack-light.svg" alt="Radiolack">
  </picture>
</h1>

Receive-only SDR receiver. Radiolack reads I/Q samples from an SDR receiver,
shows a full-screen spectrum and waterfall, demodulates the signal and scans
the bands. It covers every frequency its receiver tunes, and a colour strip
under the spectrum names what each range is used for, with detailed plans
inside the amateur bands. It is a desktop application whose interface is a
web page, so that a phone, a tablet or another computer can also control it
and listen to it over the local network.

**Status: early rewrite.** Radiolack reads an RTL-SDR receiver through
rtl_tcp, which it runs itself for a receiver plugged into this computer,
other receivers through SoapySDR ([SoapySDR receivers](#soapysdr-receivers)),
or simulates a 2 m band (synthetic I/Q computed in memory). The
engine computes the spectrum and streams it to the interface, which draws the
spectrum and the waterfall with WebGL2 and keeps every setting in one menu
([The menu](#the-menu)). The Receivers menu switches between the
simulated band and the receivers, sets the receiver's
centre frequency, sample rate, gain and frequency correction, changes the
address of an rtl_tcp server, and turns the removal of the DC spike and
the antenna power on or off. The engine
demodulates NFM, AM, synchronous AM (SAM), USB, LSB, CW and WFM,
broadcast FM in mono, decodes DRM, Digital Radio Mondiale, in its four
robustness modes and widths from 4.5 to 20 kHz ([DRM](#drm)), with an automatic notch for whistles in AM, SAM and
SSB and a noise blanker for crackle in every mode, and the interface plays
the audio. The engine also
finds the signals in the span, which every interface lists, watches the
ticked bookmarks, outside the span too with a receiver that tunes, and
scans a range, stopping to listen to each signal it finds if asked, across
windows with such a receiver ([Scanners](#scanners)), from an interface
or, with `--scan`, at each start. It decodes ADS-B, the aircraft within
reach of a receiver tuned to 1090 MHz, with `--decode adsb`, APRS,
the stations heard on its frequency, 144.800 MHz in Europe, with
`--decode aprs`, predicts the satellites' passes with `--decode
satellites`, receives SSTV's images with `--decode sstv`, and the
weather stations, probes, remotes, tyres and meters of the ISM bands,
433.920 MHz in Europe,
with `--decode ism`, the ships, base stations and aids to
navigation that AIS shows around 162 MHz, with `--decode ais`, and
the pages that POCSAG's and FLEX's pagers receive, with `--decode pagers`,
the Meteor-M weather satellites' images, decoded after each pass, with
`--decode meteor`, and the amateur stations' FT8 and FT4 messages and
WSPR beacons, with `--decode ft8` ([Decoding](#decoding)). Any interface records the
audio into WAV files and the receiver's raw I/Q into SigMF files, and lists
the recordings, which it downloads or deletes ([Recording](#recording)).
Levels are in
dBFS, so the S-meter is not calibrated. Settings and
bookmarks are kept from one start to the next, and Radiolack installs as a
package on Debian and Ubuntu. Remote access, off at each start unless
`--remote` turns it on, lets a phone or a tablet on the local network
control Radiolack and hear it, over HTTPS with an access code
([Remote access](#remote-access)). The plan, the
milestones and the decisions are in
[docs/design/scoping.md](docs/design/scoping.md).

**Receive-only.** Radiolack never transmits. It records the audio and the
receiver's raw I/Q only when an interface asks, never at start, and records
no transcription.

**English only.** The interface, the code and the documentation are in
English, with no translations.

## Requirements

- Python 3.11 or later, aiohttp 3.8 or later, NumPy 1.24 or later and, for
  remote access, cryptography 38 or later.
- For the desktop window on Linux: PyGObject with GTK 3 and WebKitGTK 2.40 or
  later, the first to draw WebGL2. Debian and Ubuntu: `sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1`.
  Without them, Radiolack shows its interface in a web browser instead.
- The interface draws with WebGL2. Without it, its status line says so and
  the spectrum and the waterfall stay empty.
- The interface writes in the fonts installed on the computer, and loads none
  from the network: Nimbus Sans (Debian and Ubuntu: `fonts-urw-base35`),
  else Liberation Sans, Helvetica or Arial.
- For an RTL-SDR receiver: rtl_tcp, which comes with librtlsdr. Debian and
  Ubuntu: `sudo apt install rtl-sdr`.
- For the satellites' predictions, optional: SGP4's Python module, `sgp4`
  2.15 or later. Debian and Ubuntu: `python3-sgp4`, which the Debian package
  recommends; pip: the `satellites` extra.
- For a receiver through SoapySDR (`--soapy`), optional: SoapySDR's Python
  module and the driver's module. Debian and Ubuntu: `python3-soapysdr` and,
  for instance, `soapysdr-module-hackrf`, which the Debian package suggests
  and never installs ([SoapySDR, for other
  receivers](#soapysdr-for-other-receivers)).
- Windows and macOS, each with its own installer, are planned for the public
  release.

## Installation

### Debian and Ubuntu package

On Debian 12 or later and Ubuntu 24.04 or later, Radiolack installs as a
Debian package for the system's Python, with the `radiolack` command, its
manual page (`man radiolack`), a menu entry and an icon. apt also installs
what Radiolack needs (aiohttp, cryptography, NumPy, PyGObject, GTK 3,
WebKitGTK, and the certificates that apt needs to read its APT repository
over HTTPS) and the packages it recommends: rtl-sdr, and python3-sgp4 for
the satellites' predictions ([Decoding](#decoding)). SoapySDR's packages, for
other receivers, are only suggested: apt installs none of them unless asked
([SoapySDR, for other receivers](#soapysdr-for-other-receivers)). So is
`radiolack-drm`, the compiled component that DRM's decoding
needs (docs/design/later-milestones.md, section 6), built for amd64 and
arm64: the Viterbi decoder of DRM's channel decoder, which the DRM mode
uses ([DRM](#drm)), and a self-test, which `python3 -m radiolack.drmlib` runs; it
installs with `sudo apt install radiolack-drm` once the APT repository
carries it, and brings `libfaad2`, whose DRM build decodes DRM's AAC
audio. DRM's newer audio coding, xHE-AAC, plays only where FFmpeg is 7.1
or later (Debian 13 and Ubuntu 26.04), through its `libavcodec`; no
xHE-AAC broadcast has been received to check it.

DRM and patents: AAC, HE-AAC and xHE-AAC are covered by patent pools, and
DRM30 had a pool of its own, which Via LA no longer offers. Radiolack holds
no AAC code: it uses the system's `libfaad2` and FFmpeg. Depending on your
country, you are responsible for how you use them. This is no legal
advice.

Each release on the repository's Releases page carries its package,
`radiolack_VERSION_all.deb`, `radiolack-drm_VERSION_amd64.deb` and
`radiolack-drm_VERSION_arm64.deb` from the release that brings them, and the
packages' checksums, `SHA256SUMS`, which GitHub Actions built and checked
([Versions and releases](#versions-and-releases)). Download both into one
folder, check the package, then install it:

```bash
sha256sum --check --ignore-missing SHA256SUMS
```

```bash
sudo apt install ./radiolack_VERSION_all.deb
```

Radiolack then shows in the applications menu. The package also adds
Radiolack's APT repository, so that apt installs each later release with the
system's other updates ([APT repository](#apt-repository)), and Radiolack
says when one is out ([Updates](#updates)). It also installs a service for
a computer without a display, which it never enables
([As a service](#as-a-service)). `sudo apt remove radiolack` removes
Radiolack but leaves your settings and bookmarks, and the repository's
source and key; `sudo apt purge radiolack` also removes the source and the
key, and the service's settings and History. The release notes also give
the command that checks the attestation of the package's build.

To install the latest commit instead, build the package from the
repository, with your name and address as its maintainer; building needs
only Python and dpkg-deb:

```bash
python3 packaging/build_deb.py --maintainer "Your Name <you@example.org>"
```

It prints the package's path, `dist/radiolack_VERSION_all.deb`, to install
with apt as above; a package built from a later commit installs over an
earlier one. DEBFULLNAME and DEBEMAIL, as Debian's tools read them, can give
the maintainer instead of `--maintainer`. The build is reproducible: from
the same commit, with the same maintainer and the same version of dpkg-deb,
it makes the same package, byte for byte, whatever dpkg-deb's own settings
in the environment, such as DPKG_DEB_COMPRESSOR_LEVEL, so that anyone can
rebuild a release's package and compare. Its files carry the commit's date,
or SOURCE_DATE_EPOCH when that is set: leave it unset to rebuild a release.

`radiolack-drm` builds the same way, with this computer's C compiler, for
its own architecture:

```bash
python3 packaging/build_drm_deb.py --maintainer "Your Name <you@example.org>"
```

A release builds it in a container instead, Debian 12's image named by its
digest, with the compilers of Debian's archive on one date, which it
fetches from snapshot.debian.org, arm64 cross-compiled there too, so that
the same commit gives the same packages, byte for byte, on any computer
with Podman (or Docker, `--container docker`):

```bash
python3 packaging/build_drm_deb.py --container podman --maintainer "Your Name <you@example.org>"
```

`radiolack-drm` depends on the `radiolack` of the same version and on
`libfaad2`, and Radiolack checks the library's interface before it uses it. From a
checkout, `RADIOLACK_DRM_LIBRARY` names a library built there instead of
the package's, `/usr/lib/TRIPLET/radiolack/libradiolack-drm.so`.

### From the repository

For development, install Radiolack from the repository, in a virtual
environment that can see the system's PyGObject:

```bash
python3 -m venv --system-site-packages .venv
```

```bash
.venv/bin/pip install -e .
```

The `radiolack` command is then `.venv/bin/radiolack`. On Debian and Ubuntu,
`sudo apt install python3-aiohttp python3-cryptography python3-numpy`
provides aiohttp, cryptography and NumPy from the system, and
`.venv/bin/pip install --no-build-isolation -e .` then installs without
downloading anything. To run without installing, use
`PYTHONPATH=src python3 -m radiolack` from the repository. Radiolack reads
its interface's files when it starts: restart it to see a change to
`src/radiolack/web/`.

### SoapySDR, for other receivers

Radiolack reads receivers other than RTL-SDRs through SoapySDR
([SoapySDR receivers](#soapysdr-receivers)), which is optional: the
Debian package suggests its packages and installs none of them. Install
SoapySDR's Python module and the module of the receiver's driver, for a
HackRF for instance:

```bash
sudo apt install --no-install-recommends python3-soapysdr soapysdr-module-hackrf
```

`--no-install-recommends` keeps apt to the packages named and what they
need. Without it, apt also installs what SoapySDR's library recommends,
every SoapySDR module: about 33 packages and 50 MB on Debian 12 for
`python3-soapysdr` alone, among them the remote module and UHD's.
Radiolack needs none of them beyond the receiver's, and never
lets SoapySDR search without a driver, so that the remote module's search
does not run.

The Debian package suggests the drivers' modules that Debian 12 and 13 and
Ubuntu 24.04 and 26.04 all have under the same name, as read in their
package indexes on 2026-11-18:

| Receiver | Module's package |
|---|---|
| HackRF | `soapysdr-module-hackrf` |
| Airspy R2, Airspy Mini | `soapysdr-module-airspy` |
| LimeSDR | `soapysdr-module-lms7` |
| bladeRF | `soapysdr-module-bladerf` |
| RTL-SDR, through SoapySDR rather than rtl_tcp | `soapysdr-module-rtlsdr` |

`soapysdr-module-airspyhf`, for an Airspy HF+, exists on Ubuntu 26.04
only, so the package does not suggest it; install it there by name. On
Debian 12, each module's package brings its driver's library, and with it
the device rules that let users open the receiver, except a LimeSDR's,
which are in `limesuite-udev`, a package that the library only
recommends: name it too with `--no-install-recommends`. Unplug the
receiver and plug it in again once the rules are installed. Not every
driver's rules let the service's user in: see [As a
service](#as-a-service).

An SDRplay needs SDRplay's own API, a closed library with a service of its
own, from SDRplay, and the SoapySDRPlay3 module, built by the user from its
source: Radiolack ships and installs neither. Once they are installed, the
list of devices found shows an SDRplay ([SoapySDR
receivers](#soapysdr-receivers)).

SDRplay's service registers each receiver with SDRplay over the network: its
program, in the API's version 3.15.2, sends the receiver's serial number,
unencrypted, to SDRplay's server, which SDRplay's licence allows. Radiolack
neither asks for it nor needs it: to keep the service off the network, add
to it, with `sudo systemctl edit sdrplay` (the unit's name as SDRplay's
installer gives it):

```ini
[Service]
IPAddressDeny=any
```

then `sudo systemctl restart sdrplay`. An RSPdx-R2 was found, opened and
read at 8 MS/s with that block in place.

## Usage

```bash
radiolack
```

opens the interface in a desktop window, on the source used last: the
simulated 2 m band the first time. In the Receivers menu, "Change
device…" switches to a receiver ([RTL-SDR receivers](#rtl-sdr-receivers)). Closing the window
stops Radiolack.

| Option | Effect |
| --- | --- |
| `--ui window` | Desktop window (default). When it cannot open (no display, no GTK or WebKitGTK), Radiolack says why, keeps running and prints the interface's address. |
| `--ui browser` | Opens the interface in the default web browser. |
| `--ui none` | Only prints the interface's address. |
| `--port PORT` | Listens on this port instead of any free one. |
| `--remote [PORT]` | Turns remote access on at start, on PORT (default: the port used last, 8443 the first time), and prints the addresses that devices open, the certificate's fingerprint and the access code: see [Without a window](#without-a-window). |
| `--scan memory`, `--scan sweep`, `--scan signals` | Starts a scan at start without waiting for an interface: the memory scan, the range scan with its saved settings (`sweep`), or the range scan over the current window, stopping to listen (`signals`): see [Without a window](#without-a-window). When it cannot start, Radiolack says why and runs on without it. |
| `--decode PLUGIN` | Starts a decoder at start without waiting for an interface, `adsb`, which reserves the receiver at 1090 MHz, `aprs`, which decodes its channel at the band plan's APRS frequency, `satellites`, which predicts the satellites' passes, `sstv`, which receives SSTV's images in the VFO's audio, `ism`, which reserves the receiver centred 200 kHz above the ISM sensors' channel at the band plan's frequency, `ais`, which reserves the receiver centred 256 kHz above its channel at the band plan's 162.000 MHz, between AIS 1 and AIS 2, `pagers`, which reserves the receiver centred 256 kHz above its channel at the Frequency set in its settings or given by the band plan and decodes that channel, `meteor`, which holds no receiver and decodes each pass that the schedule gives it after its set, `ft8`, which decodes FT8, FT4 and WSPR on the band plan's dial frequencies within the span or on the VFO, as its Listen setting chooses, and reserves the receiver to follow WSPR's band hopping when its saved settings do, `lora`, which decodes the formats ticked in its settings, LoRa APRS at first, on the band plan's frequencies within the span, and the free channel typed there, on the span as it is, neither reserving nor tuning the receiver, `navtex`, which decodes NAVTEX's messages on 518, 490 and 4209.5 kHz and the frequency typed in its settings, those within the span, likewise, `fax`, which reserves the receiver for the weather fax's station chosen in its settings, or `acars`, which decodes ACARS's messages on the band plan's channels and the frequency typed in its settings, those within the span, neither reserving nor tuning the receiver: see [Decoding](#decoding). Given several times, it starts each one. When one cannot start, Radiolack says why and runs on without it. |
| `--output PLUGIN:FORMAT[:PORT]` | Turns a decoder's local output on at start, and saves it, as ADS-B's Local outputs do: `adsb:beast`, Beast on port 30005, `adsb:avr`, AVR on port 30002, `adsb:sbs`, SBS on port 30003, `aprs:kiss`, APRS's frames as a KISS TNC on port 8001, `ism:json`, the ISM sensors' frames as JSON lines on port 8434, `ais:nmea`, AIS's `!AIVDM` sentences on port 10110, `ais:json`, AIS's messages as JSON lines on port 8435, `pagers:multimonng`, the pagers' pages as multimon-ng's lines on port 8437, `pagers:json`, the pagers' pages as JSON lines on port 8436, `ft8:json`, FT8's, FT4's and WSPR's messages as JSON lines on port 8438, `ft8:wsjtx`, those messages as WSJT-X's network messages sent to port 2237, `lora:kiss`, LoRa APRS's frames as a KISS TNC on port 8002, `lora:json`, every LoRa frame as JSON lines on port 8439, `navtex:json`, NAVTEX's messages as JSON lines on port 8440, or `acars:json`, ACARS's messages as JSON lines on port 8441, unless `PORT` or a port saved before says otherwise, served on 127.0.0.1 alone while the decoder runs, which it does not start: see [Decoding](#decoding). Given several times, it turns on each one. When a value is not one, or one cannot be turned on, Radiolack says why and runs on without it. |
| `--bias-tee` | Turns the antenna power on at start (4.5 V on the antenna socket of an RTL-SDR Blog V3 or V4, or a SoapySDR device's own, once it opens) for the first receiver given or reopened: see [Antenna power](#antenna-power). Off without it; never saved. The simulated band and a SoapySDR device without antenna power ignore it, which Radiolack says. |
| `--rtl-sdr [DEVICE]` | Reads the RTL-SDR receiver plugged into this computer instead of the sources used last, through an rtl_tcp that Radiolack runs. DEVICE is the receiver's index or serial number (default 0, the first one): see [RTL-SDR receivers](#rtl-sdr-receivers). |
| `--rtl-tcp [ADDRESS]` | Reads an RTL-SDR receiver through an rtl_tcp server you run, at ADDRESS (default: the address used last, 127.0.0.1:1234 the first time), instead of the sources used last. The Receivers menu can change the address. One rtl_tcp server at a time. |
| `--soapy ARGS` | Reads a receiver through SoapySDR instead of the sources used last, by its device arguments, which must name a driver, such as `driver=sdrplay`: see [SoapySDR receivers](#soapysdr-receivers). |
| `--version` | Prints the version. |

`--rtl-sdr`, `--rtl-tcp` and `--soapy` may come together, and `--rtl-sdr`
and `--soapy` more than once, up to four receivers: each receiver given
is read on its own, in the order given, with its own spectrum, VFO,
scans and recordings, and `--scan`, `--decode` and `--bias-tee` apply to the first.
Without them, Radiolack opens the receivers used last. The Receivers menu
adds and removes receivers and chooses the one an interface shows
([Several receivers](#several-receivers)); the bookmarks and the History
are common to them. Each receiver after the first runs in a process of its own, so that
two receivers at 2.4 MS/s fit on a laptop's processor; the first
stays as long as Radiolack runs. Should a receiver's process stop, the
receiver goes away and Radiolack says so. A receiver's process ends with
Radiolack, however Radiolack ends: one whose receiver does not answer
within 10 seconds ends all the same, which releases the receiver. A
SoapySDR receiver that does not answer, the first included, holds
Radiolack's stop 5 seconds at most: the other receivers still close and
the settings are still saved.

Radiolack keeps the memory that its processing frees instead of handing
it back to the system and asking for it again at every block of samples,
thirty times a second, which took nearly a third of its processor time:
it holds a few megabytes more per receiver at 2.4 MS/s for it, and 25 to
30 MB at 8 MS/s. As it starts, in its own process and in each receiver's,
it sets glibc's allocator for that, unless the environment already sets
it (`MALLOC_TRIM_THRESHOLD_`, `MALLOC_MMAP_THRESHOLD_`, `MALLOC_TOP_PAD_`
or `MALLOC_MMAP_MAX_`, or the same in `GLIBC_TUNABLES`), whose settings
then stand.

Without a desktop window, stop Radiolack with Ctrl+C.

Radiolack listens on 127.0.0.1 only, unless Settings or `--remote` turns
remote access on ([Remote access](#remote-access)). It answers only requests addressed to
127.0.0.1 or localhost, which keeps web pages from reaching it through DNS
rebinding. The desktop window stays on the interface: it opens no other page
and no new window. When WebKit's process that draws the page ends, after a
crash in WebKitGTK for instance, the window loads the page again, which
comes back as it was since the engine carried on, and Radiolack says so on
its error output (when the menu entry started it, the system journal with
GNOME, for instance). If it ends again within a minute, the window says
that the interface stopped, with a button that reloads it. WebKit paints
the page on the processor rather than the graphics card: its GPU painting
crashed WebKitGTK 2.50 (Debian 12), and on the processor it costs no more,
as the spectrum and the waterfall still draw on the graphics card (WebGL2).
To have WebKit paint on the graphics card, start Radiolack with
`WEBKIT_SKIA_ENABLE_CPU_RENDERING=0`.

The interface receives the spectrum, the audio, the receiver state, the
demodulation settings, the bookmarks and the signals found from the engine,
and sends its changes, over a
WebSocket on the same address
([docs/design/protocol.md](docs/design/protocol.md)), which the server
accepts only from the interface's own origin. The engine computes nothing
while no interface is connected and neither a scan nor a recording runs,
and the interface closes
its stream while
its page is hidden, in a background browser tab for instance, unless it
plays audio.

Exit codes: 0 after a normal stop (window closed, Ctrl+C or SIGTERM), 1 when
the port cannot be used, when `--rtl-sdr` finds no rtl_tcp installed, when
`--soapy` finds no SoapySDR Python module or when `--remote` cannot turn
remote access on, 2 for invalid options.

### The menu

The spectrum, the waterfall and the readout, the frequency with its mode
and its S-meter, take the whole window. A click or a tap on the mode or the
filter width under the frequency opens the Mode and filter panel
([Demodulation and audio](#demodulation-and-audio)). Everything else is in one menu,
behind an icon: a small square at the top left with a mouse, a round button
between the step buttons at the bottom on a touch screen. The menu lists
nine menus beside the one it shows:

- Radio: the mode, the band plan's mode and step, the squelch, the volume,
  the automatic notch, the noise blanker, the filter width and the tuning
  step.
- Bookmarks: the bookmarks, the band plan's ranges and known frequencies
  in view and the memory scan ([Settings and bookmarks](#settings-and-bookmarks)).
- Scan: the signals found, the range scan and the History, in three tabs
  ([Scanners](#scanners)).
- Record: the recordings and, on this computer, their folder
  ([Recording](#recording)).
- Decode: two tabs, Decoders, the decoders that ship with Radiolack, each
  one's icon, state, Show and switch, and Options, the Suggestions switch
  and the Units ([Decoding](#decoding)).
- Receivers: one card per receiver ([Several receivers](#several-receivers)),
  then the settings of the one this window shows, under Device (its
  device, its name, "Change device…" and Remove), Tuning, Gain, Input and Advanced
  ([RTL-SDR receivers](#rtl-sdr-receivers)): the SoapySDR devices found,
  with a device's antenna sockets and, under Advanced, its gain stages
  and settings ([SoapySDR receivers](#soapysdr-receivers)).
- Display: the spectrum's height, the spectrum, the waterfall, and the band
  plan, the bookmarks and the channels and known frequencies on the
  spectrum.
- Settings: the interface's behaviour, the storage, remote access and the
  gestures and keys.
- About: the version that runs, on every device; on this computer, the
  updates ([Updates](#updates)) and a problem report ([Problem
  reports](#problem-reports)); Suggest an idea and Radiolack on GitHub,
  which open GitHub's pages in your web browser; and the legal notice
  ([Legal notice](#legal-notice)).

The keys 1 to 9 open these menus in this order, or close the one that
shows; in a field they type as usual, and with Ctrl, Alt or Meta they do
nothing. Escape, a click outside the menu or its close button closes it,
and the icon opens the last menu shown again. In a window 600 px wide or
less, the list of menus comes first, and a menu takes its place with an
arrow back to the list. A dot on the icon tells that a recording runs, in
red, or that the memory scan, the range scan or a plugin runs, in green,
on any receiver.

## Several receivers

Radiolack reads up to four receivers at once, each with its own
spectrum, VFO, scans and recordings; the bookmarks and the History are
common to them. An interface shows one receiver at a time: two windows,
or a window and a phone, show two receivers side by side. The Receivers
menu opens on one card per receiver, numbered from 1:

- Each card names the device and its serial number, or an rtl_tcp
  server's address, and says whether it is receiving, with its own
  centre frequency, waits for its device or is idle,
  read by no interface and running nothing. A tag tells a scan, a
  recording or a plugin that runs on it, such as "Memory scan",
  "Recording audio" or "ADS-B"; an amber tag with a lock, the plugin that
  holds its receiver, beside Release, which lets it go
  ([Decoding](#decoding)).
- The card of the receiver this window shows has a cream bar along its
  left edge and its number in cream, and says
  "Shown here"; the others have "Show here", which shows that receiver in
  this window alone; the others go on with their scans and recordings.
- "Add a receiver", under the cards, says how many more devices are
  plugged in, up to four receivers, and lists the devices that no
  receiver reads: the simulated band, each RTL-SDR receiver plugged in,
  an rtl_tcp server and the SoapySDR devices found. Choosing one opens it
  in a new receiver, which this window then shows, with the settings kept
  for that device.

The settings below, headed "Receiver N" with the device's name, apply to
the receiver shown. Under Device, Name gives the device a name of your
own, such as "V3 ADS-B" or "Nooelec 2 m", 40 characters at most: the
cards, the chip beside the frequency and the device lists show it in
place of the device's own name, on every interface, a phone included,
and it stays with the device, by its serial number (a SoapySDR device's
driver and serial number, an rtl_tcp server's address), whichever
receiver reads it later. Emptied, the field gives the device its own
name back. "Change device…" shows the list of
devices: one that another receiver reads shows "read by receiver N" and
cannot be chosen. Remove stops the receiver's scan and its recordings,
releases its device and keeps its settings; the interfaces that showed it
show receiver 1, which stays as long as Radiolack runs and cannot be
removed. While a scan, a recording or a plugin runs on it, a second
press confirms, saying what stops.

With several receivers, a chip beside the frequency, such as "2
RTL2838UHIDIR", names the receiver this window shows; a press on it opens
the Receivers menu. A device is named by the name you gave it, or else as
it names itself: an RTL-SDR's product, such as RTL2838UHIDIR for the chip
it carries, or a SoapySDR device's label, once the Receivers menu has
listed it; its kind before.

Each device remembers the receiver it chose or added last, and shows it
again at its next connection while Radiolack still runs it; this
computer's windows share that choice, the last one made. Radiolack
reopens the receivers at its next start, unless a receiver option is
given. The protocol calls them radios ([docs/design/protocol.md](docs/design/protocol.md)).

## RTL-SDR receivers

Radiolack reads RTL-SDR receivers through rtl_tcp. The Receivers menu's
device list, which "Change device…" shows, switches between the simulated band ("Synthetic band (2 m)"),
each receiver plugged into this computer, such as "RTL-SDR · NESDR SMArt
v5 · 59196661" (its name and serial number), a receiver behind an rtl_tcp
server ("RTL-SDR · rtl_tcp"), for every open interface, and a receiver
read through SoapySDR ("SoapySDR device",
[SoapySDR receivers](#soapysdr-receivers)). Each keeps its own
settings, demodulation included, and Radiolack opens the one used last at
the next start. "RTL-SDR · rtl_tcp" connects to the address used last. The
options below choose one on the command line.

The receivers plugged in:

- Radiolack lists them each time the Receivers menu shows, and again every
  2 seconds while it shows, so that a receiver plugged in meanwhile
  appears, and at the rise of some satellites' passes
  ([Decoding](#decoding)); never otherwise. It reads what Linux tells of the USB devices
  (`/sys/bus/usb/devices`) and opens none of them, so the list never
  disturbs a receiver that another program uses. It knows the receivers
  that librtlsdr opens, by their USB IDs.
- Choosing one opens it by its serial number, and its settings are kept
  under it: the next start without an option opens that receiver again,
  wherever it is plugged in. The first time you choose the only receiver
  plugged in, it starts from the settings kept for the first receiver,
  `--rtl-sdr` without a device, which were its own.
- A device that another of Radiolack's receivers reads shows "read by
  receiver N" ([Several receivers](#several-receivers)), and so does one
  that a receiver reads through SoapySDR (`driver=rtlsdr`), the receiver
  shown included. A receiver that
  another program holds stays listed, with "in use by
  another program" (Gqrx or an rtl_tcp, for instance), or "held by the DVB
  driver" when Linux took it as a TV tuner (the rtl-sdr package's
  blacklist file prevents that). Choosing it makes Radiolack wait until
  the receiver is free. The receiver in use stays listed even unplugged,
  with "not found".
- rtl_tcp finds a receiver by its serial number only when no other has the
  same, and when the number cannot be read as an index: with two
  receivers plugged in, rtl_tcp reads `00000001` as the second receiver.
  Such receivers stay listed but cannot be chosen, and the menu says why:
  give each its own serial number with `rtl_eeprom -s`, from the rtl-sdr
  package, with one receiver plugged in at a time (it writes the
  receiver's EEPROM; unplug and plug it in again afterwards). Radiolack
  never guesses which index is which: librtlsdr's order need not follow
  the list's.
- A device that remote access serves sees the same list and may choose
  among the receivers, as it may switch between receivers.
- When none can be chosen (none plugged in, receivers that rtl_tcp cannot
  tell apart, or a system other than Linux), "RTL-SDR · this computer"
  opens the receiver used last, the first one plugged in the first time.

For a receiver plugged into this computer, Radiolack runs rtl_tcp itself:

```bash
radiolack --rtl-sdr
```

- Radiolack starts rtl_tcp, on 127.0.0.1 and a free port, when an interface
  opens or a scan starts, `--scan` at start included, and stops it once no
  interface is open and no scan runs, or when Radiolack stops:
  the receiver then stays free for other programs, such as Gqrx. Once it
  has been read, rtl_tcp 0.6.0 heeds the request to stop only about 5 s
  later: Radiolack ends it after a second instead. On Linux,
  should Radiolack end without stopping rtl_tcp, killed for instance, the
  system stops it (through setpriv, from util-linux).
- `--rtl-sdr 1` reads the second receiver, and `--rtl-sdr SERIAL` the one
  with that serial number, as rtl_tcp's `-d` option takes them. The
  Receivers menu lists the receivers plugged in with their serial
  numbers.
- When rtl_tcp cannot open the receiver, the status line says why: no
  receiver found, in use by another program, or no permission (the udev
  rules of the rtl-sdr package give it). Radiolack tries again by itself,
  so plugging the receiver in or closing the other program is enough.

For a receiver behind an rtl_tcp that you run, on this computer or another
one, start rtl_tcp first, then Radiolack:

```bash
rtl_tcp -a 127.0.0.1
```

```bash
radiolack --rtl-tcp
```

`--rtl-tcp PORT`, `--rtl-tcp HOST` and `--rtl-tcp HOST:PORT` read the
rtl_tcp at that address, with an IPv6 address in brackets (`[::1]:1234`).
`--rtl-tcp` alone reads the address used last, on the command line or in the
Receivers menu, and rtl_tcp's default address, 127.0.0.1:1234, the first time.
rtl_tcp has no access control: anyone who reaches it can use the receiver,
so keep it on 127.0.0.1, or on a network you trust when the receiver is on
another computer.

The Receivers menu's "Server address" field changes the address while
Radiolack runs, for instance when the receiver's computer answers at another
address on another network: type HOST, PORT or HOST:PORT and press Enter.
Radiolack hangs up and connects there with the same settings, and every open
interface follows; the field shows the full address, HOST:1234 for a host
alone. An address Radiolack cannot read is refused, with the reason in the
menu, and the field shows the address in use again. When nobody answers
there, the status line says why and Radiolack tries again by itself until
you give another address.

rtl_tcp sends every sample, two bytes each: 4.8 MB/s at 2.4 MS/s, about
17 GB an hour, 2 MB/s at 1.024 MS/s and 0.48 MB/s at 0.240 MS/s. Over a
slow or metered link, such as a phone's connection, lower the sample rate.

The two lowest sample rates, 0.240 and 0.300 MS/s, come from librtlsdr's
lower range of rates, 225,001 to 300,000 samples per second: a span as wide
as a shortwave band, 29 and 37 Hz per bin of the spectrum, and less work
for the computer. WFM's channel is 320 kHz wide: at these rates WFM plays
nothing, the mode stays, and the status line and Radio's audio note say
"WFM needs a sample rate of 1.024 MS/s or more". The finest view stays
4 kHz wide whatever the rate.

With either option:

- At each connection, Radiolack sends its own settings, since rtl_tcp keeps
  those of its previous client: 145 MHz, 2.4 MS/s, automatic gain and no
  frequency correction at first, then the latest ones.
- The Receivers menu names the tuner and sets the centre frequency, the sample
  rate (0.240 and 0.300 MS/s, or 1.024 to 2.88 MS/s), the gain and the
  frequency correction. "Tuner
  AGC" gives automatic gain; otherwise the gain is one of those the tuner
  offers. The frequency correction, in ppm from -100.00 to +100.00 to the
  hundredth, makes up for a receiver whose clock is off, which shifts every
  signal by as many millionths of its frequency (10 ppm: 1.45 kHz at
  145 MHz): set it so that a known signal sits on its frequency
  ([Frequency correction](#frequency-correction)). A change shows in every
  open interface. Once you press Enter or leave a field, it shows the
  setting in use: as the receiver took it, a correction rounded to the
  hundredth for instance, or the previous one when the change is refused, such as a frequency the tuner cannot reach,
  with the reason in the menu.
- "Remove the DC spike", on when Radiolack starts, takes the receiver's
  constant offset off the samples before the spectrum is computed; without
  it, the offset shows as a spike at the centre frequency. A signal exactly
  on the centre frequency goes with it. Every open interface shares this
  setting, which the engine applies to any source.
- Tuning outside the received span, with a click on the spectrum zoomed out
  past it ([Spectrum view](#spectrum-view)), a typed frequency, a bookmark,
  the Signals list, the History or the context menu, moves the span so that
  the frequency sits a 32nd of the span above its centre, 75 kHz at
  2.4 MS/s, with the channel at least 5 kHz from the centre: clear of the
  receiver's DC spike. The frequency shows at once, and the VFO goes there
  once frames come from the new span. An R820T or R828D puts the span's
  centre on its grid, up to 56.25 kHz away ([The tuner's
  grid](#the-tuners-grid)); when that would bring the channel within 5 kHz
  of the centre, the span goes to the grid's point below. Beyond the
  receiver's reach nothing tunes, and the status line says why.
- Stepping (the wheel, the arrow keys, the − and + buttons) moves the span
  by the same rule when a step would enter the outer tenth of the span on
  either side, which the receiver's filter dims: about every megahertz at
  2.4 MS/s. One move at a time: steps made while the receiver settles add
  up, and the VFO goes there with the new span. Dragging the filter stays
  within the span, and so does stepping with a source that does not tune,
  such as the simulated band.
- After a change of frequency, sample rate or frequency correction, the
  display waits 0.4 s for the receiver to settle.
- Radiolack keeps half a second of samples for the computer to catch up.
  When it falls further behind, the oldest samples go, and the audio skips:
  their count, in samples and in seconds of signal, goes to the error
  output at most once a minute, among the warnings of a [problem
  report](#problem-reports).
- When rtl_tcp cannot be reached, stops sending or drops the connection, the
  status line says why and Radiolack tries again by itself, keeping its
  settings: after half a second at first, then waiting longer each time, up
  to 5 s between attempts. rtl_tcp serves one program at a time: while
  another one uses it, Radiolack waits.
- While no interface is open and no scan runs, Radiolack hangs up, which
  leaves rtl_tcp free for another program, and connects again when an
  interface opens or a scan starts. The
  first samples then take a moment, a little longer with `--rtl-sdr`, which
  starts rtl_tcp again.
- Tuners: Rafael Micro R820T and R828D (24 to 1766 MHz), Elonics E4000,
  Fitipower FC0012 and FC0013, FCI FC2580. Shortwave comes through direct
  sampling or a tuner that covers it (below), and antenna power through the
  bias tee (below). A converter in front of the receiver, such as an
  upconverter or a satellite LNB, moves its range (below).

### Antenna power

An RTL-SDR Blog V3 or V4 can power an active antenna or a preamplifier
through its antenna socket: 4.5 V, at most 180 mA, with its bias tee. The
Receivers menu's "Antenna power (bias tee)" shows whether it is on, on every
interface. Turning it on takes two presses: the first one makes the button
say "Confirm: 4.5 V on the antenna socket" for 5 s, and the second one turns
the power on; turning it off takes one.

A SoapySDR receiver whose module declares a setting that powers its antenna
socket, such as a HackRF's, an SDRplay's or an RTL-SDR's, has the same
control, under the same rules, whose first press says "Confirm: power on
the antenna socket": the module does not say the voltage. See [SoapySDR
receivers](#soapysdr-receivers).

The antenna power is off at each start, unless Radiolack was started with
`--bias-tee`, and it is never saved. Radiolack sends its state at each
connection to rtl_tcp, since rtl_tcp keeps that of its previous client, and
turns it off before it closes the receiver: when it stops, when another
receiver of the list takes its place, and before it leaves an rtl_tcp server
for another address.

Limits:

- Power into an antenna that is a short circuit for direct current, such as
  a loop or a folded dipole, or into a receiver's input that is not made
  for it, may damage the dongle or what is connected to it.
- An rtl_tcp older than 0.5.4 ignores the command, and Radiolack cannot read
  the state back from the receiver.
- A crash, a power cut or a killed Radiolack leaves the power as it was.
- An rtl_tcp server that Radiolack did not start may set the power by
  itself, for instance with its `-T` option.
- It is not enough for a satellite LNB, which needs 13 to 18 V.

### Shortwave

The Receivers menu's "Shortwave" list says what a receiver uses below its
tuner's range, and is kept with that receiver's settings; the line under
it says what the choice needs:

- "None": the tuner alone, as before.
- "Direct sampling, Q input (RTL-SDR Blog V3)": below the tuner's range,
  the RTL2832 samples its Q input, which the V3 wires to its antenna
  socket, at 28.8 MS/s without the tuner; above it, the tuner takes over.
  The centre frequency goes down to half the sample rate, so that the span
  starts at 0 Hz: 1.2 MHz at 2.4 MS/s.
- "Direct sampling, I input": the same on the I input, for a dongle
  modified for it.
- "Tuner (RTL-SDR Blog V4)": a tuner that covers shortwave by itself, as
  the V4's does; the centre frequency goes down to half the sample rate.
  Offered with an R820T or R828D tuner only.

Radiolack switches by itself: a centre frequency below the tuner's range
samples directly, another uses the tuner. Another choice in the list, or
another sample rate, brings the centre frequency within the new reach. While
the receiver samples directly, the menu says so under the list: the gain
controls are disabled ("Direct sampling: no gain control"), the gain set
before comes back with the tuner, and "RTL2832 AGC while sampling directly",
off by default, turns on the RTL2832's own AGC, to try when shortwave is too
quiet or too loud.

Limits:

- Direct sampling receives nothing below about 500 kHz on a V3, and covers
  up to 28.8 MHz at most: signals above and below 14.4 MHz mirror each
  other, a signal at f also showing at 28.8 MHz − f. It has no gain
  control.
- A dongle other than a V3 needs a hardware modification for direct
  sampling, and Radiolack cannot tell whether it has one.
- With an E4000 or FC2580 tuner, whose range starts above what direct
  sampling reaches, the centre frequencies in between are refused, with the
  two ranges in the menu.
- The V4 setting has not been checked on a V4. With an rtl-sdr that does
  not know the V4 (0.6.0, Debian 12's), a V4 tunes wrong on every band, and
  Radiolack cannot see it: rtl_tcp announces a V4 as any R828D.
- A tuner asked for a frequency it cannot reach says nothing: with the
  wrong setting, the band is silent, not refused.

### Converter

A converter in front of the receiver moves a range of frequencies into the
tuner's: an upconverter brings shortwave above 24 MHz, and a satellite LNB
brings the 3 cm band down to a few hundred megahertz. The Receivers menu's
"Converter" list says which one is there, and "Converter oscillator" its
oscillator's frequency, typed as any frequency (125 for 125 MHz, 9750,
9.75 GHz); both are kept with the receiver's settings:

- "None": nothing between the antenna and the receiver, as before.
- "Upconverter": the receiver tunes the frequency plus the oscillator's,
  such as 125 MHz: 7.1 MHz on the air is 132.1 MHz for the receiver.
- "Downconverter (LNB)": the receiver tunes the frequency minus the
  oscillator's, such as 9750 MHz: 10,489.5 MHz on the air is 739.5 MHz for
  the receiver.
- "Downconverter, inverted spectrum": the receiver tunes the oscillator's
  frequency minus the frequency, for an oscillator above the band, which
  mirrors the spectrum. Radiolack swaps I and Q as the samples arrive, so
  that the spectrum, the audio and an I/Q recording show the band as it is
  on the air.

Every frequency Radiolack shows and keeps is the one on the air: the
spectrum, the VFO, the bookmarks, the scans, the History and the
recordings' names. Only the frequency asked of the receiver is converted.
The converter applies on top of the tuner and of direct sampling alike. The
centre frequency reaches what the receiver tunes, converted, and stays at or
above half the sample rate, so that the span never goes below 0 Hz.

Changing the converter or its oscillator keeps the receiver where it is
tuned: the frequencies shown change, and the signals stay where they are on
the screen. The VFO stays on the signal it was on, at its new frequency,
the signals found are found again at theirs, and the bookmarks keep their
frequencies on the air. A change that would put the receiver's centre
frequency out of reach on the air, below half the sample rate for instance,
is refused, with the reason in the menu: tune elsewhere first, or type the
oscillator before choosing the converter. As with a change of centre
frequency, a scan stops; an I/Q recording stops too, as its metadata
describes one converter, while an audio recording goes on.

Limits:

- The frequency correction in ppm is the receiver's crystal's, not the
  converter's: type the oscillator's true frequency in its field, measured
  if you can.
- An LNB's oscillator moves with temperature, by far more than the
  receiver's crystal: a few hundred kilohertz is common for a cheap one.
- An LNB needs 13 to 18 V on its cable, which no dongle's antenna power
  gives: power it through a bias tee of its own, and keep the dongle's
  antenna power off.
- No converter has been checked on hardware.

### Frequency correction

The receiver's crystal sets every frequency it tunes and its sample rate:
a crystal 10 ppm fast shows a signal 1.45 kHz too low at 145 MHz, and
71 Hz too low at 7.1 MHz. The Receivers menu's "Frequency correction (ppm)"
takes it to the hundredth of a ppm, from -100.00 to +100.00: a hundredth
is worth 0.07 Hz at 7 MHz and 1.45 Hz at 145 MHz, where a whole ppm was
145 Hz. A correction saved by an earlier Radiolack, a whole number, reads
as it is.

librtlsdr takes whole ppm only: the receiver gets the nearest whole number,
-3 for -2.6, as before, and Radiolack corrects the rest itself by asking
the receiver for a slightly different frequency, so that it truly tunes the
one shown. A change of the hundredths alone retunes the receiver like a
change of centre frequency. This applies on the tuner, in direct sampling
and through a converter alike, to the frequency the receiver itself tunes:
the converter's oscillator is taken as typed.

An R820T or R828D, the tuner of most dongles, gets no correction at all,
since a corrected crystal would move its grid ([The tuner's
grid](#the-tuners-grid)): Radiolack takes the whole of it, by the frequency
it asks for, by where it says the samples were taken, and by the VFO's
distance from the centre frequency, scaled as the receiver's sample rate is.

Limits:

- The sample rate keeps the rest, at most half a ppm: a signal at the edge
  of a 2.4 MS/s span shows up to 0.6 Hz off. With an R820T or R828D it
  keeps the whole correction, which Radiolack makes up for at the VFO
  only: elsewhere in the span, a signal shows up to the correction times
  its distance from the centre off, 72 Hz at the edge of a 2.4 MS/s span
  for a crystal 60 ppm off.
- In direct sampling, the RTL2832's mixer tunes in steps of 6.87 Hz,
  rounded down: up to 6.9 Hz below the frequency asked.
- Within half a ppm of the tuner's range's edges, the frequency asked
  stays within the range, so that the receiver does not switch to direct
  sampling by itself or lose its lock: a centre frequency there may be up
  to 12 Hz off at 24 MHz and 883 Hz off at 1766 MHz.
- A crystal drifts with temperature, by up to 1 ppm (145 Hz at 145 MHz)
  as the receiver warms up: hundredths hold only after a calibration on a
  known signal ([Calibration](#calibration)), once the receiver is warm,
  and the next calibration may differ.
- The tuner's own PLL may add an error of its own, fixed for each centre
  frequency, which the correction does not include: an R820T's or R828D's
  is the same at every centre frequency of a range on its grid, and gone
  once its driver is set ([The tuner's grid](#the-tuners-grid)).

### The tuner's grid

The PLL of an R820T or R828D cannot set every frequency exactly, and how
far it misses depends on the driver behind rtl_tcp: rtl-sdr up to 2.0.1
(Debian 12's 0.6.0) and the RTL-SDR Blog driver err by another amount at
each centre frequency, from -172 to +78 Hz at 2 m and from -1376 to
+621 Hz at 23 cm, so that a signal moved each time the span did. Where the
tuner's oscillator, the frequency asked plus 1.815 MHz at 2.4 MS/s, is a
multiple of 112.5 kHz, both drivers come out the same at every centre
frequency: rtl-sdr 2.0.2 and later exactly, the older ones one constant low,
110 Hz from 111 to 221 MHz, 220 Hz up to 442 MHz and 879 Hz above 885 MHz.

So Radiolack asks such a tuner for the nearest centre frequency on that
grid, at most 56.25 kHz from the one you set, and shows it under the
Receivers menu's centre frequency ("In use: 144.9975 MHz, where the tuner
sits"). The spectrum, the VFO, the scans and the recordings follow it: you
tune as before. A new centre frequency set there moves the VFO by the
difference between the centres you set, so that it comes back where it was
with the centre.

The Receivers menu's "rtl-sdr driver" tells Radiolack which driver runs,
and Radiolack saves it with the receiver:

- "Unknown", the default: Radiolack takes the tuner as exact on its grid.
  With an older driver, every signal then shows the same amount high at
  every centre frequency of a range, 110 Hz at 2 m, until Calibrate
  identifies the driver.
- "rtl-sdr up to 2.0.1, RTL-SDR Blog": Radiolack takes that constant off
  everywhere.
- "rtl-sdr 2.0.2 and later": the tuner sits where Radiolack places it.

Calibrate identifies the driver on a steady carrier and saves it with the
receiver, and checks it again at every calibration ([Calibration](#calibration)).
You may also choose it here: the rtl-sdr package that provides rtl_tcp
gives the version, and the RTL-SDR Blog driver computes as 2.0.1 does. A
choice changes only where Radiolack says the samples were taken: nothing
is asked of the receiver.

A converter changes nothing: it is the frequency the receiver itself tunes
that goes on the grid.

Limits:

- Not on the grid, and taken as exact: direct sampling, other tuners, any
  R828D below 28.8 MHz, where an RTL-SDR Blog V4's driver adds 28.8 MHz,
  and an oscillator below 27.66 MHz, a centre frequency below about
  25.8 MHz at 2.4 MS/s.
- At the very edges of the tuner's range, the centre frequency may move by
  up to 112.5 kHz, 102.5 kHz at 1766 MHz.
- At 0.240 MS/s, the part of a span that the scans search, 96 kHz on
  either side of its centre, falls short of the grid's next point: the
  sweep and the memory scan cannot search 3 kHz on either side of each
  point of the grid, every 112.5 kHz. From 0.300 MS/s they search everything.
- The constant comes from the driver's code, read for rtl-sdr 2.0.1 and
  2.0.2 and the RTL-SDR Blog fork, and was measured on one RTL-SDR Blog V3
  with rtl-sdr 0.6.0 near 111 MHz, at the tuner's divider 16, which covers
  111 to 221 MHz: there, with the driver identified, a carrier stayed within
  0.2 Hz across 53 centre frequencies, where it moved by 203 Hz before. A
  driver that computes otherwise keeps the error it has, and Calibrate then
  names neither computation; a driver changed without changing the setting
  may put signals up to twice the constant off until the next calibration.

For developers, `tools/measure_pll.py`, run from a checkout, measures how
well a Radiolack already running on such a receiver labels its samples: it
moves the centre frequency for a few minutes, off the grid and on it,
measures one steady carrier at each, and says whether the driver set holds
or which to choose. Its `--help` says what it needs; the Debian package does
not install it.

Also for developers, `tools/measure_listening.py` measures the processor
time that synchronous AM, Radiolack's SAM, the automatic notch, the noise
blanker and the fine spectrum ([Spectrum view](#spectrum-view)) each add to
the engine at 2.4 MS/s, the fine spectrum with the blanker too, on
synthetic samples, without a receiver; it takes about three minutes,
`--output FILE` keeps its table and `--without-impulses` leaves the
scene's impulses out, the usual case for the blanker.

`tools/measure_radios.py` measures several radios in one Radiolack (the
Several receivers at once milestone,
[docs/design/later-milestones.md](docs/design/later-milestones.md),
section 5): each reads synthetic samples at 2.4 MS/s with a listener
playing its audio, for ten minutes, and the tool reports Radiolack's
processor time and whether the audio ran dry; `--radios` sets how many,
one to four. Linux only.

`tools/measure_plugins.py` measures the plugins' decoders
([docs/design/plugins.md](docs/design/plugins.md)). By default, the
decoding core of ADS-B, the plugins' first: on a synthetic sky of 1,000
Mode S frames a second at 2, 2.4 and 3.2 MS/s, the processor time it
takes, back to back and paced, the frames it finds at each level over the
noise, and any frame it returns that was not sent; about four minutes.
With `--plugin aprs`, APRS's decoding, on fictitious stations' packets
at C/N from 6 to 20 dB: the processor time, the packets found on its own
channel and from the VFO's audio, with the squelch open and automatic,
and any packet returned that was not sent, over an hour of noise alone
too; about ten minutes. With `--plugin sstv`, SSTV's decoding, on test
pictures sent in every mode the decoder knows, from Martin, Scottie,
Robot and PD to Wraase SC-2, Pasokon, MMSSTV's and the black-and-white
ones: the processor
time, the images found at S/N and C/N from 6 to 15 dB as SSB's audio and
through the NFM demodulator, any image started over an hour of noise
alone, and how straight and true to their colours whole images come out
with the transmitter's clock and tuning off; about thirty-five minutes.
With `--plugin ism`, the ISM sensors' chain, with the protocols that
`--protocols` chooses, `default`, those ticked at first, `spike`, the
spike's five (a remote's OOK by pulse width, a probe's by pulse
position, a weather station's Manchester, a tyre's FSK and a meter's
Wireless M-Bus T1), or `all`, on fictitious sensors' frames of their
codings at C/N from 6 to 20 dB: the processor time on
a busy channel of 20 transmissions a second, 250 kHz and 1 MHz wide, the
channel's filter included, the frames found alone and two at once at
different frequencies, and any frame returned that was not sent, over an
hour of noise alone too; `--frames` and `--pairs` set how many each run
sends; about fifteen minutes with `--protocols spike`, longer with the
default. With `--plugin ais`, AIS's decoding, on
fictitious vessels' messages on both AIS channels at once, at C/N from
6 to 20 dB: the processor time on a busy scene of 40 messages a second,
the channel's filter included, the messages found alone with the FM
discriminator, the coherent demodulation and both, the one its rule
keeps, and any message returned that was not sent, over an hour of noise
alone too; `--messages` sets how many each run sends at each C/N; about
six minutes. With `--plugin pagers`, POCSAG's decoding, on fictitious
pages at 512, 1200 and 2400 bauds in both polarities, at C/N from 6 to
20 dB: the processor time on a busy channel, the channel's filter
included, the pages found with a codeword corrected of no bit, of one
and of two at most, the most that its rule keeps, and any page returned
that was not sent, over an hour of noise alone too; `--pages` sets how
many each run sends at each C/N and rate; about ten minutes. With
`--plugin flex`, FLEX's decoding, on fictitious messages at 1600 and
3200 bit/s in 2-FSK and 3200 and 6400 bit/s in 4-FSK, in both
polarities, at C/N from 6 to 24 dB: the processor time with POCSAG's
decoding on a busy channel, the channel's filter included, the messages
found with a codeword corrected of no bit, of one and of two at most,
the most that its rule keeps, and any message returned that was not
sent, over an hour of noise alone too, or any page that POCSAG's
decoding returns meanwhile; `--messages` sets how many each
run sends at each C/N and mode; about eleven minutes. With
`--plugin meteor`, the decoding of Meteor-M's LRPT, on a test picture's
passes in the 72k and 80k modes, at C/N from 2 to 10 dB in 150 kHz, with
a pass's Doppler and the clock off: the processor time of recording the
satellite's channel and of decoding a 12-minute pass, the image's lines
found at each C/N, and anything returned over an hour of noise alone in
each mode; `--seconds` sets how long each pass lasts; about two and a
half hours. With `--plugin ft8`, the decoding of FT8 and WSPR, on
fictitious stations' messages with the clock 2 s off, at SNRs in
2,500 Hz from -24 to -12 dB in FT8 and -31 to -22 dB in WSPR: the
processor time of a busy FT8 slot, of a busy WSPR two minutes and of a
band's channel, the messages found at each SNR, how far the SNR that
the decoder reports lies from the one sent, and any message returned
that was not sent, over an hour of noise alone in each mode too;
`--slots` sets how many slots each run sends at each SNR; about seven
minutes. With `--plugin ft4`, the decoding of FT4 likewise, the clock
1 s off, at SNRs from -17 to -10 dB: the processor time of a busy slot,
the messages found at each SNR, and any message returned that was not
sent, over an hour of noise alone too; `--slots` likewise; about
four minutes. With `--plugin lora`, LoRa's demodulation, on fictitious
frames at spreading factors 7 to 12: the processor time of one channel
and of six, the frames found around the limit of a LoRa chip's
datasheet, and any frame returned that was not sent, over an hour of
noise alone too; `--frames` sets how many each run sends at each
spreading factor and SNR; about fourteen minutes. With
`--plugin navtex`, the decoding of NAVTEX, on fictitious coast stations' messages at SNRs in 500 Hz from -2 to
10 dB, their carriers and clocks off: the processor time of four
channels, the characters read right, lost and wrong at each SNR, and any
message returned that was not sent, over an hour of noise alone too;
`--messages` sets how many each run sends at each SNR; about four
minutes. With `--plugin fax`, the decoding of the weather
fax, on made-up charts at SNRs in 3 kHz from 0 to 20 dB,
their carriers and clocks off: the processor time of a chart, the charts
started, framed and ended by their tones, the black, white and grey
points right, the charts joined late, and any chart returned that was not
sent, over an hour of noise alone and of a carrier at rest too;
`--charts` sets how many each run sends at each SNR; about four
minutes. With `--plugin acars`, the decoding of classic ACARS, the
aircraft's data link, on fictitious aircraft's messages at C/N in 25 kHz
from 2 to 16 dB, their carriers and clocks off: the processor time of five
busy channels, the messages found with no wrong bit put right, one and two
at most, and any message returned that was not sent, over an hour of noise
alone too; `--messages` sets how many each run sends at each C/N; about
six minutes. With `--plugin vdl2`, the decoding of VDL Mode 2, ACARS's
faster link, on fictitious aircraft's messages at C/N in 25 kHz from 10 to
20 dB, their carriers and clocks off: the processor time of six busy
channels, the messages found, and any message returned that was not sent,
over an hour of noise alone too;
`--messages` sets how many each run sends at each C/N; about twelve
minutes. None of them needs a receiver.

`tools/measure_drm.py` measures DRM's channel decoder on I/Q recordings
that Radiolack made of DRM broadcasts
([docs/design/later-milestones.md](docs/design/later-milestones.md),
section 6): for each number of decoding iterations, the multiplex frames
decoded, the audio frames decoded among those sent, AAC through Debian's
`libfaad_drm` where its package, `libfaad2`, is installed, xHE-AAC
through FFmpeg 7.1 or later, or why the audio cannot play, and the
processor time of the channel decoder and of the audio. It
needs radiolack-drm's library, or one that `RADIOLACK_DRM_LIBRARY` names,
and `--frequency`, the station's frequency in hertz, when the recording's
centre lies elsewhere. Broadcasts are other people's works: keep such
recordings to yourself.

`tools/build_map.py` builds the map's files, `map-lines.bin` and
`map-places.json` in the interface's folder, from four of Natural Earth's
1:10m layers, whose download its help gives; the same layers give the
same files, byte for byte.

Three more developer tools prepare SoapySDR receivers (the Any receiver
milestone, [docs/design/later-milestones.md](docs/design/later-milestones.md),
section 1). `tools/measure_rates.py` measures the processor time of the
engine and of bringing a device's samples in at sample rates from 2.4 to
10 MS/s, on synthetic samples, in about ten minutes: back to back, the
work to do, then paced as a receiver delivers its blocks, what a system
monitor shows while Radiolack runs and whether each block fits its 1/30 s.
`tools/check_search.py`
runs SoapySDR's search for each driver named in a network namespace of its
own, every socket refused and reported, and says which searches stay off
the network; it needs `unshare`, a C compiler and the SoapySDR Python
module, never searches for `rtlsdr` and opens no device.
`tools/measure_reader.py` reads a SoapySDR receiver from a Python thread
for a minute and reports the samples lost, taking the device's timestamps
into account only where they count samples (some modules' do not): it
opens and reads the receiver named, so run it only on a receiver that
nothing else uses. Their `--help`
says more; the Debian package installs none of them.

### Calibration

The Receivers menu's Calibrate finds the frequency correction on the
standard-frequency stations, by itself, or on a carrier whose frequency you
know. Either way Radiolack measures the strongest line near the frequency
to a tenth of a hertz, over two seconds, which the display, at 293 Hz per
bin at 2.4 MS/s, could never show.

On the stations, once the receiver has warmed up for a quarter of an
hour, "Calibrate on the stations" tunes the receiver to each
standard-frequency and time-signal station of the band plan within its
reach, twelve at most, lowest first, the VFO on the station in AM, and
measures its carrier within 200 ppm of the station, 2 kHz at most; then the
receiver and the VFO come back where they were. A run takes a few seconds
per station, for every interface, and goes on when the dialog closes; the
Receivers menu says while it runs, and Stop ends it. The table shows, for
each station, how far its carrier lies from the station's frequency, how
far it stands above the noise, and the correction it implies, or why it
gave none. "Proposed correction" is the median of the corrections that
agree within 0.3 ppm, from two stations at least, or from one alone, the
only one received, standing 30 dB or more above the noise, which the
dialog flags; stations outside that group show greyed. A proposal that
moves the correction by more than 10 ppm, more than a crystal drifts, comes
with a warning: a device nearby, such as a computer, can put the harmonics
of its oscillator on the stations' frequencies, most of them multiples of
2.5 MHz, and they then agree as true stations do. Check such a proposal
first on a broadcast carrier, as below. "Apply the proposal" sends it as a
change in the Receivers menu would. Otherwise it says why it proposes
nothing: no station received, one too weak, stations that disagree, or a
correction beyond -100 to 100 ppm. A run stopped with
Stop proposes from the stations it measured; one ended by a change of the
receiver's settings, other than its gains, antenna and DC spike, or of the
VFO, by a scan or a recording, proposes nothing; choosing another receiver
forgets the latest proposal. A change that ends a run applies once the
receiver and the VFO are back: a press on the spectrum while it shows a
station tunes the VFO there, outside the span the receiver comes back to,
where it reads nothing until the receiver is tuned there too.

The stations lie on shortwave and below: set the shortwave input first
([Shortwave](#shortwave)). In direct sampling at 2.4 MS/s the receiver
reaches the stations from 2.5 MHz up; a lower sample rate reaches lower,
though a V3 in direct sampling does not reach the long-wave stations,
below 500 kHz. Which stations come in depends on
the hour and the season; some days none does: try again at another hour,
or check the antenna. The run does not start while a recording runs, nor
behind a converter, whose oscillator would pass for the crystal's error,
nor on a receiver that does not tune; it stops a scan, as tuning by hand
does. While it runs, the measure on a known carrier waits for its end.

On a known carrier:

1. Let the receiver warm up for a quarter of an hour.
2. Tune the VFO onto a steady carrier whose frequency you know, in AM or
   CW, and keep it off the centre frequency, where removing the DC spike
   takes a carrier out.
3. Open Receiver > Calibrate. Every two seconds it shows the carrier
   measured, how far it stands above the noise, and how far it lies from
   "True frequency of this carrier", which starts from the VFO's frequency
   rounded to the kilohertz: type the true frequency if it differs. On an
   R820T or R828D, it first identifies the rtl-sdr driver (below).
4. Apply sends "Correction to apply", the correction that brings the
   carrier to its true frequency, as a change in the Receivers menu would,
   and tunes the VFO there, where the carrier then lies. The next measures
   show it there, within about a hertz.

Good references are carriers whose frequency is kept exact on purpose: the
standard-frequency and time-signal stations of the shortwave bands, on
round frequencies such as 5, 10 or 15 MHz, and the carriers of AM
broadcasters, most of which hold their frequency closely; check a station's
frequency in a current source before you rely on it. A signal whose carrier
is not its strongest line gives no reference: NFM and SSB have none to
measure, and a CW signal that keys on and off moves between measures.

Calibrate in direct sampling ([Shortwave](#shortwave)) to measure the
crystal alone: on the tuner, the result also takes in the tuner's own error
at that centre frequency, which another centre frequency does not share.
An R820T's or R828D's own error is the same at every centre frequency of a
range on its grid, and none is left once its driver is set ([The tuner's
grid](#the-tuners-grid)).

On an RTL-SDR whose tuner is an R820T or R828D, the first steady carrier
that Calibrate measures also identifies the rtl-sdr driver: the receiver's
centre frequency moves for about ten seconds, for every interface, by up to
2 kHz off the tuner's grid at three points, and comes back. How far the
carrier moves from one point to the next tells the driver's two
computations apart, whatever the crystal's error, the correction, the
driver set and the true frequency. "rtl-sdr driver" then says what it
found, which is saved with the receiver; at the next calibration it says
"confirmed", or that it changed, as when the driver was upgraded. The
correction comes only from the measures taken once the driver is known.

The check is not made, and the calibration goes on with the driver set,
while a scan runs or an I/Q recording is made, in direct sampling, on
other tuners, where Radiolack does not place the tuner on its grid, or
with the VFO within 3 kHz of the centre frequency or near the span's edge:
the dialog says why. A measure spoilt at a point, by a burst of voice on
an AM carrier or samples lost for a computer behind, is made again, for up
to 6 s a point. It names no driver when the carrier fades or moves during
the check, or follows neither computation within 5 Hz; the driver set
stays. An audio recording goes on through it, as through any change of
the centre frequency, and while the tuner is off its grid what it hears
may sit off by the tuner's own error there, under 200 Hz at 2 m.

The dialog says why it shows no frequency: nothing received at the VFO, no
line standing 20 dB above the noise within the filter, two lines of nearly
equal strength, or a line that moved by more than 1 Hz between two
measures. It refuses a correction beyond -100 to 100 ppm, which a typo
gives, and warns before a change of more than 10 ppm, more than a crystal
drifts: check the true frequency and that the VFO is on that carrier. The
simulated band has no correction to calibrate.

Limits:

- The result is as true as the frequency you type.
- On shortwave, the ionosphere moves a carrier by up to about 1 Hz, and
  more when the path changes: measure a few times and at a quiet hour.
- Behind a converter, the converter's oscillator is taken as exact, and
  the correction is the receiver's own.
- The receiver corrects its sample rate by whole ppm only: a carrier far
  from the centre frequency measures up to half a ppm of that distance off,
  0.6 Hz at the edge of a 2.4 MS/s span. An R820T or R828D corrects none of
  it, but Radiolack scales the VFO's distance from the centre: the carrier
  measured at the VFO keeps no more.

## SoapySDR receivers

Radiolack reads other receivers through SoapySDR, such as an SDRplay, a
HackRF or an Airspy, and an RTL-SDR too, with SoapySDR's Python module
(`python3-soapysdr`) and the driver's own module installed ([SoapySDR, for
other receivers](#soapysdr-for-other-receivers)). Name the receiver by its
SoapySDR device arguments, which must name a driver:

```bash
radiolack --soapy driver=sdrplay
```

- `driver=rtlsdr,serial=00000001` picks one receiver among several of a
  driver. A driver is required so that no search reaches the network:
  without one, SoapySDR asks every module to search, its remote module
  included.
- Or choose the receiver in the Receivers menu: "SoapySDR device" in the
  device list, under "Change device…", shows the SoapySDR devices found, a "Search again" button
  and the "SoapySDR device arguments" field. The first time the menu shows
  them, Radiolack searches for HackRF, Airspy, Airspy HF+, LimeSDR,
  bladeRF and SDRplay devices, one driver at a time, never without a
  driver and never for RTL-SDR receivers, which have the list's entries of
  their own; "Search again" searches once more, after plugging a receiver
  in for instance. Choosing a device found opens it, by its driver and
  serial number; any other device, an RTL-SDR for instance, opens by its
  arguments, typed in the field as `--soapy` takes them, such as
  `driver=rtlsdr`, which Radiolack checks as `--soapy` does, saying why it
  refuses them. The list shows the device in use first, whether a search
  found it or not; a search leaves the drivers of the devices in use alone,
  so as not to disturb it, and no receiver opens while a search runs.
  Radiolack never searches at start, nor while no interface of this
  computer asks; a search opens no receiver's stream, but each driver's
  search talks to the devices plugged in. Without the Python module, the
  list says which package brings it, and nothing is searched. Once a device
  was chosen, "SoapySDR device" in the device list opens it again at
  once.
- A device that remote access serves sees the list and may choose among
  the devices found, but neither searches nor sees or gives arguments:
  this computer's interface does.
- Radiolack opens the receiver when an interface opens or a scan starts,
  and releases it once none is open and no scan runs, as for an RTL-SDR
  on this computer. Once found, the receiver is known by its driver and
  serial number: its settings are saved under them, and the next start
  without `--soapy` opens that receiver again.
- The Receivers menu shows "SoapySDR device", with the receiver's name and
  driver once it opens. Its sample rates are those the receiver offers, up
  to 8 MS/s, which the engine holds; where the receiver has an analogue
  filter, Radiolack sets it to the nearest bandwidth at or below 0.8 times
  the sample rate, or, while a plugin that needs a wider one holds the
  receiver, to the narrowest at or above what it needs: ADS-B's 2 MHz
  gives an SDRplay 5 MHz at 2.4 MS/s rather than 1.536 MHz. The frequency
  correction: a receiver that corrects
  itself takes the nearest whole ppm, as an RTL-SDR does, and Radiolack the
  rest by where it says the samples were taken, never by asking for a
  slightly different frequency as it does through rtl_tcp: a tuner moves in
  steps of its own, an R820T's about 110 Hz near 111 MHz, which a frequency
  asked a few hertz off would not follow. A correction measured on a
  carrier through SoapySDR also takes in the tuner's step at that
  frequency: elsewhere an R820T may sit up to one step off, which rtl_tcp
  avoids by placing it on its grid ([The tuner's grid](#the-tuners-grid)).
- Gains: "Tuner gain" moves the receiver's one gain stage, or with several
  its overall gain, which the receiver's SoapySDR module spreads across
  them; "Tuner AGC" turns automatic gain on where the receiver has it,
  and is greyed where it has none.
  With several stages, the Receivers menu's Advanced section, at its
  bottom, has one slider per stage, under the receiver's names for them,
  such as a HackRF's LNA, AMP and VGA, or an SDRplay's IFGR and RFGR,
  which are gain reductions: more is less gain. "Tuner gain" stays a
  gain there, more being more gain: its highest is the stages' least
  reduction. Radiolack spreads it over IFGR first, then RFGR, each within
  its range. A stage's change shows in the overall gain, and the other way
  round, as the receiver holds them.
  A HackRF's input amplifier, AMP, is off at each first opening, whatever
  the receiver's default, and only its own slider turns it on: the overall
  gain moves LNA and VGA alone, around the amplifier as it is. The gains
  are saved with the receiver.
- Antenna sockets: a receiver with several, such as an SDRplay RSPdx's,
  shows "Antenna socket" with the receiver's names for them; the
  receiver's own choice until changed, then saved with it.
- The receiver's other settings, as its module describes them, show under
  Advanced, each with the module's description: a box, a list or a number
  within its range, such as an SDRplay's notch filters or an RTL-SDR's
  direct sampling, offset tuning and digital AGC. Each starts at the
  receiver's own value, is saved with the receiver once changed, and is
  written between two reads of the receiver, then read back: one that the
  receiver refuses keeps its value, and the note under Device
  says why. Radiolack leaves out the settings that are free text, which
  the module would read as it likes, those named for transmission, those
  that set what a gain stage sets, such as an SDRplay's "RF Gain Select",
  which RFGR sets, and more than 32. For shortwave on an RTL-SDR, the device list's RTL-SDR
  entries' Shortwave list does more than the
  module's direct sampling ([Shortwave](#shortwave)).
- Antenna power: a setting whose key or name speaks of a bias tee or
  antenna power, such as `biastee`, `bias_tx` or `biasT_ctrl`, is the
  Receivers menu's "Antenna power (bias tee)", under the rules of an
  RTL-SDR's ([Antenna power](#antenna-power)): off at each opening of the
  receiver, whatever the receiver or a saved file says, unless Radiolack
  was started with `--bias-tee` or an interface turned it on since; never
  saved; off before Radiolack releases the receiver, however it stops
  reading it. Never a plain box under Advanced. A receiver with several
  such settings has them all off, and the control drives one: its receive
  channel's before the receiver's own, then the first declared.
- Without the Python module, `--soapy` says which package to install and
  exits; a SoapySDR receiver reopened at start waits, saying the same, and
  tries again by itself once it is installed. An unplugged or silent
  receiver is a wait too, with its reason in the Receivers menu and the
  status line, tried again by itself.
- Radiolack opens the receiver's receive stream and nothing else. Its
  overflows, the samples dropped when the computer falls behind (in
  seconds of signal too) and the samples that an I/Q recording did not get
  go to the error output at most once a minute, with the blocks that took
  longer than their period in that minute: alone, those lose nothing, the
  receiver's buffer absorbing them, and are not reported.
- Record I/Q keeps the receiver's samples in the format Radiolack reads
  them in, 8 or 16-bit integers or 32-bit floats, as the receiver gives
  them ([Recording](#recording)).
- The service runs a SoapySDR receiver too, with `--soapy` in its command
  ([As a service](#as-a-service)).
- Checked on a receiver so far: an RTL-SDR through `driver=rtlsdr`, which
  opens, takes its gain and sample rates, plays WFM, is released when no
  interface is open, and stops; and an SDRplay RSPdx-R2, which the search
  finds, and whose samples a reading thread took at 8 MS/s for a minute
  without losing any (`tools/measure_reader.py`). Their frequency
  correction, the Advanced section's stages and settings, their antenna
  power and an I/Q recording are not yet checked on a receiver, nor is a
  HackRF, which comes next. Other receivers work as far as SoapySDR and
  their modules do. The tests run against a stand-in for SoapySDR's
  Python module ([Tests](#tests)).

## Demodulation and audio

The engine demodulates one VFO, which every interface shows: a click on the
spectrum, the wheel, the keyboard or a bookmark tunes it, and a change made
in one interface shows in the others, the last change winning. The Radio
menu sets the mode, the filter width and the squelch, and every mode
plays.

The mode and the filter width under the frequency open the Mode and filter
panel, under them, or rising from the bottom edge on a phone: the modes by
family (FM: NFM and WFM; AM: AM and SAM; Sideband: USB and LSB; Morse: CW;
Digital: DRM),
the band plan's mode at the VFO marked "plan", then the filter width, with
Narrow, Normal and Wide (0.6 times, once and 1.5 times the width the mode
opens with, within its limits), and the band plan's box, the Radio menu's
own. A mode chosen there keeps the panel open, for its width; Escape or a
press outside it closes it, without tuning. The M key still steps to the
next mode. NFM audio is de-emphasized, its CTCSS tone is removed and its band
stops at 3.5 kHz. AM audio follows the carrier's level: its loudness depends
on the modulation, not on the signal's strength. USB and LSB keep their own
sideband, and CW sounds a carrier on the VFO at 700 Hz, through a filter
centred on the VFO, 500 Hz wide by default. A slow AGC brings SSB and CW
signals to the same level: it takes the gain down as soon as a signal
arrives and lets it come back at 10 dB per second. AM, SAM, SSB and CW
audio runs from 100 Hz to 5 kHz.

SAM, synchronous AM, is for AM stations that fade, as on shortwave. It
follows the station's carrier and detects the audio along it, so that
selective fading, which takes the carrier down below its sidebands and
makes AM's envelope distort, leaves the audio clear; it plays as loud as
AM. SAM takes AM's filter widths and comes after AM in the Radio menu and
with the M key. It looks for the strongest line within 1 kHz of the VFO,
so it needs no exact tuning, and once it holds it, follows it within 40 Hz
on each side, so that a sideband growing over a fading carrier does not
take its place. The line under the frequency says "locked" while it holds
the carrier, the same on every interface, and "no lock" otherwise: it
takes a carrier from 10 dB over the noise (within 80 Hz around it, over
half a second) and keeps it until it has stayed under 7 dB for a second
and a half, so that a carrier that fades for a moment does not lose it;
without one it plays the envelope, as AM does, and takes the carrier again
once it comes back, the switch fading over 5 ms. Its limits: one carrier, the strongest within
1 kHz, so a stronger station or heterodyne nearer the VFO takes the lock;
both sidebands, never one alone; and no lock on a weak carrier, where it
sounds as AM. SAM adds about a twelfth to the engine's processing of a
2.4 MS/s receiver.

The automatic notch, Radio > "Automatic notch", takes whistles out of the
audio, such as the heterodyne of a carrier beside an AM station or a tuning
tone on an SSB voice. It acts in AM, SAM, USB and LSB; not in CW, whose
signal is itself a steady tone, nor in NFM and WFM, where the box is greyed
with a note. It is off at first, shared by every interface as the mode is,
saved with the receiver's settings and kept when the mode changes; a
bookmark does not carry it. It looks ten times a second at the audio
before the squelch and the audio filter, and removes the lines between
100 Hz and 5 kHz that stand 15 dB or more over the audio around them, are
at most 30 Hz wide and have stayed for half a second: 45 Hz on each side of
each, through the audio filter, which the audio fades into over 5 ms
without a click. A whistle goes within about a second of its start, and
comes back a second after it stops; one that drifts slowly is followed.
The note under the box says how many lines it removes now, the same on
every interface, while an interface listens or a recording runs. Its
limits: it is automatic only, with no manual notch; it removes four lines
at most, those that stand highest over their surroundings first, and keeps
those it took while they last, even when stronger ones come; a whistle
crossed by a voice's harmonic during its first half second may take a
little longer; and a note held longer than half a second, in music or a
long vowel, is taken for a whistle while it lasts and for a second after.
The recordings take the notched audio. It
adds about 4% to the engine's processing of a 2.4 MS/s receiver.

The noise blanker, Radio > "Noise blanker", thins crackle: the short
impulses of ignition, electric fences, switching supplies and distant
lightning. It acts in every mode, on the receiver's samples before the
VFO's channel is made of them, where an impulse is still a few samples
long rather than spread over the channel's filter. It is off at first,
shared by every interface as the mode is, saved with the receiver's
settings and kept when the mode changes; a bookmark does not carry it. In
every block of samples, a thirtieth of a second, it zeroes the samples
whose magnitude is more than six times the block's median, with two
samples on each side. What is longer than 16 samples over that limit is a
signal, such as a strong carrier keyed on, and is left as it is, and so is
a block where it would zero more than 2% of the samples; a strong AM
station at full modulation, a broadcast FM station or a carrier that
fills the block never cross the limit. The note under the box says how
many impulses it zeroed in the latest second, the same on every interface,
at most once a second. The audio, its recordings, the S-meter and the
squelch take the blanked channel, so crackle no longer opens the squelch;
the spectrum, the waterfall, the signals found, the scans' search, the I/Q
recordings and Calibrate, its measure and its check of the driver, take
what the receiver sent, so that they show and measure the same with the
blanker on or off. Its limits: the
threshold is fixed, with no strength to set; it removes only impulses
shorter than a few samples at the receiver's rate, 16 at most, 7 µs at
2.4 MS/s, and those that stand six times over the median of everything the
receiver takes in, which a strong station elsewhere in the span raises; it
does nothing against steady noise, hiss or hum, nor against impulses
longer than that, such as a lightning crash; and a strong signal that
starts or stops within the last or first 16 samples of a block loses
those, with two more. It adds about an eighth to the engine's processing
of a 2.4 MS/s receiver while impulses come, less without them.

Frequencies are exact to the hertz. They show in MHz with as many decimals
as they have, from 3 to 6 (145.500, 145.6125, 7.074001); measurements keep
their rounding: the signals found and the History's channels to 100 Hz, the
readout under the pointer to 10 Hz. A double-click on the frequency, or a
tap on a touch screen, opens it whole for typing: Enter or leaving the
field tunes there, unless it is unchanged, and Escape cancels. Every
frequency field (the VFO's, a bookmark's, the range scan's range, the centre
frequency) takes a point or a comma, and a unit in any case: Hz, k or kHz,
M or MHz, G or GHz; without one, a number below 100,000 is in MHz and
another in Hz, from 1 Hz to 100 GHz. A typed frequency beyond the
receiver's reach tunes nothing, and the status line says so. The wheel over
a digit of the frequency changes that digit, and so does dragging it up or
down with any pointer, by one for every 16 px; both move the span when the
frequency leaves it.

The tuning step, in the Radio menu, is Automatic or one of 1, 10, 50, 100
and 500 Hz, 1, 5, 6.25, 8.33 (25 kHz / 3, the airband's), 9, 10, 12.5, 25,
50 and 100 kHz, which applies whatever the zoom. Automatic is the channel
spacing where the band plan gives one, such as 12.5 kHz on the 2 m
repeaters or 9 kHz on medium wave, while the view shows two channels or
more; elsewhere it follows the view's width: 100 kHz from 200 MHz wide,
10 kHz from 20 MHz, 1 kHz from 2 MHz, 100 Hz from 200 kHz, 10 Hz from
20 kHz, and 1 Hz in a narrower view. Beside a set of numbered channels
([Band plan](#band-plan)), Automatic goes from channel to channel, wherever
they lie: a click lands on the nearest channel, and a step past the set's
last channel, or into a gap of more than two channels, moves by the spacing.
The line under the frequency names the known frequency or the channel the
VFO is on, else its range, and shows the step in use: "PMR446 · ch 3 ·
step 12.5 kHz". A
click, dragging the filter, the wheel, the arrow keys and the − and +
buttons land on the step's grid, and Shift with an arrow key steps ten
times as far; a typed frequency, a bookmark and a digit do not.

WFM plays broadcast FM in mono, through a filter 180 kHz wide by default,
from 50 to 250 kHz. Its audio has the de-emphasis of the band plan in use,
50 µs in Europe and 75 µs in the Americas ([Band plan](#band-plan)), and runs
from 40 Hz to 15 kHz, without the stereo pilot; it comes at 32 kHz, while
the other modes' audio comes at 12 kHz. The band plan gives FM broadcast
WFM, so tuning into 87.5 to 108 MHz (88 to 108 MHz in the Americas, 87 to 108 MHz in Asia-Pacific) selects it, with Radio > "Mode and step
from the band plan". Where the plan gives AM, SAM counts as AM: tuning
there in SAM keeps SAM.

The squelch is automatic by default: it opens 8 dB above the noise around
the VFO, which the engine estimates from the spectrum, and closes 3 dB
lower. In WFM, whose station fills the spectrum around the VFO, the engine
reads the noise beyond the channel's edges, on the side that a neighbouring
station leaves quieter. Unticking "Automatic" sets the threshold by hand, starting from where
the automatic one stood. The S-meter shows the channel's level in dBFS as
a row of twenty dots, each 4.7 dB of its scale and in the colour of its
strength, green, then amber from about S9, red from about S9+25: the dots
that the level reaches light up, at half their light while the squelch is
closed. A cream ring marks the dot that holds the threshold. The S-meter
sets the threshold too: a notch of the wheel over it moves the threshold
1 dB, up raising it, so the ring moves once every few notches, and a click
or a tap on its dots puts the threshold at that point of its scale, from
-104 dB at the left end to -10 dB at the right, within the threshold's
range of -130 to -20 dB. Either sets the
threshold by hand, the wheel starting from the automatic one in use. In
SSB, whose level follows the voice, the squelch closes between words: a
threshold set by hand below the noise keeps it open.

Each interface plays the audio itself, at its own volume, about a quarter of
a second after the antenna; at volume 0 it receives none. The desktop window
plays it as soon as it opens. A web browser may hold it until the first
click, tap or key press on the page, as Safari does on an iPhone each time
the page loads; the Radio menu then says so. A speaker at the top right,
mirroring the menu's icon (under it in a window 420 pixels wide or less,
with a mouse), shows whether the page plays sound: crossed out
while the browser holds the audio or the volume is 0, with waves while it
plays. A click or a tap on it starts held audio, mutes playing audio by
setting the volume to 0, or brings the volume back. It sets the volume at
hand too, with a gauge under it while the volume changes: a press dragged up
or down follows the gauge, the whole range in 160 pixels, and a notch of the
wheel over it, or its Up and Down arrow keys, move the volume 5%. With a
mouse, the gauge also shows while the pointer is over the speaker or the
gauge, and stays as long as it is: a click on the gauge's track sets the
volume there, a drag along it follows the pointer, and the wheel over it
moves the volume 5% a notch. While the decoders' pane is folded, the gauge
opens under its handle, which stays within reach. Brought
down to 0 that way, a click or a tap brings back the volume the gesture began
from. The Radio menu's Volume slider stays. On an iPhone, Safari keeps playing the audio
with the screen locked and with the ringer switch on silent. The Record
menu records the audio and the receiver's raw I/Q
([Recording](#recording)).

A faint λ beside the frequency opens the lengths of an antenna for it, in a
dialog that follows the VFO while it shows: the wavelength, a half-wave
dipole, end to end and for each arm, and a quarter-wave vertical, whose
radials take the same length. They are lengths to cut, 5% shorter than the
free-space wavelength gives (the classic 143/f metres for a dipole and
71.3/f for a quarter wave, f in MHz), to 3 significant digits: cut a little
longer, then trim. Listening needs no resonant antenna, though: below 30 MHz
a long wire often does as well.

### DRM

DRM, Digital Radio Mondiale, is the digital broadcasting of shortwave and
medium wave. Radiolack decodes it in the DRM mode, Digital in the Mode and
filter panel and the last mode in the Radio menu and with the M key: put
the VFO on the station's centre, as the broadcast schedules give it, such
as 5.990 MHz. It needs radiolack-drm, `sudo apt install radiolack-drm`,
and decodes so far the four robustness modes, B, shortwave's usual mode,
A, medium wave's, and C and D, made for harder paths, at every width
that each takes, from 4.5 to 20 kHz, and its audio services, AAC or
xHE-AAC, played in mono. Modes A, C and D, the widths other than
10 kHz and a station's several services have been checked on test
signals alone, never on a broadcast received on the air. Of the data
that a station sends, Radiolack shows Journaline's pages and the
slideshow's images, checked on test signals alone too, and a station's
website is named but never shown, a broadcaster's web pages having no
place in Radiolack's window.
Hierarchical modulation, which the standard has reserved since its
version 4 and no station sends, is refused by name.

The chip beside the mode says what it does: "searching", "no DRM", "AM,
not DRM" for an AM station, "not supported", "not installed", "no audio"
when the station's audio cannot play, or the signal to noise in dB while
it plays, highlighted. Pointing at it, or pressing it on a phone, gives
its details: the station, the signal to noise, the audio's coding, the
frames lost, and why nothing plays. A station that sends several audio
services, up to four, plays the first; pressing the chip lists them by
name, and pressing one plays it on every interface, until the VFO moves.
The details also name the data that the station sends. Journaline,
news and information pages of text, opens in a DRM tab of the decoders'
pane, beside the spectrum, or on its own view on a phone: its handle
under the speaker appears once the first pages come, and "Show the
pages" in the chip's details opens it; the pane never opens by itself.
The tab opens on the station's main menu; pressing an entry opens its
page, Back goes back, and an entry whose page has not come yet shows
in brackets until the station sends it again. The pages are kept until
the VFO moves.
A station's slideshow, the images that it sends beside its audio, shows
in the same tab, "Show the slideshow" in the chip's details opening it,
or "Show the pages and the slideshow" when the station sends both,
Pages and Slideshow at the tab's head then choosing what it shows. The
tab shows the latest image alone, as the station times it, until the
next comes or the VFO moves; Save writes it to the Downloads folder,
named as the recordings are, after the time it came, in UTC, and the
frequency, such as `2026-12-11_19-05-07Z_5.990000MHz_DRM-slide.jpg`,
and nothing is written otherwise. Only JPEG and PNG images show, told
by their bytes; the details say "image format not shown" for another.
While it plays, the station's name
takes the band's place under the frequency and its text message heads
the status line. The filter sets itself: 10 kHz around the VFO while it
searches, then the width that the station announces, 4.5 or 5 kHz above
the VFO, 9 or 10 kHz around it, or 18 or 20 kHz from 4.5 or 5 kHz below
it, which the spectrum's filter and its width show, until the VFO moves.
The squelch does not act: the audio plays a few seconds after the VFO lands on the
station, once its frames decode and 1.6 s of audio are held, as they come
three at a time every 1.2 s; the decoder starts again whenever the VFO
moves. On a receiver whose antenna takes shortwave, such as an RSPdx or an
RTL-SDR's direct sampling, the evening brings the most stations.

## Spectrum view

The spectrum and the waterfall show the received span, or a part of it:
Ctrl + wheel, a pinch or the + and − keys zoom, and dragging the background
scrolls. While the view does not show the whole span, a small button at the
bottom right of the spectrum, two bars with an arrow between them, shows it
again, as the 0 key does. Settings lists every gesture and shortcut. The
readout at the window's bottom right gives the frequency and the level under
the pointer.

The bookmarks in view show their names along the bottom of the spectrum,
each with a short line down to its frequency on the scale: a click on one
tunes there in its mode, and Display > Bookmarks hides them. A name that
would cover the one on its left, or the button that shows the whole span,
is left out. At the top, the frequency, the line under it and the S-meter
stand on a dark, softly blurred backdrop that follows each of their lines,
so that the signals passing behind them do not get in the way.

The view also goes past the span, whatever the receiver, the simulated band
included: zooming out holds at the span's width, then goes on out to the
whole band plan, from 0 Hz to its end, or to the end of the receiver's
reach where that is higher. Nothing is measured outside the span, and the
view shows no level there: the span stands out like a lit window whose
light fades away from it, the grid goes on, blurred, and the band plan's
colours tint the background. Beyond the receiver's reach the background is
hatched, under a band strip that stays readable. The readout says "outside
the span" or "out of reach" there. Seen from far, where the span would be
narrower than 3 pixels, a marker 2 pixels wide shows its place in the
spectrum and the waterfall. The frequency scale drops its decimals as the
view widens, down to whole megahertz.

Clicking outside the span, within the receiver's reach, tunes there
([RTL-SDR receivers](#rtl-sdr-receivers)); the simulated band, which does
not tune, reaches its span alone. Beyond the reach nothing tunes: a click,
a tap, a typed frequency, a bookmark, a signal found or a channel of the
History there leaves the VFO where it is, and the status line says why,
with the receiver's range. With a mouse, a tip says so before the click.
Right-clicking there, or a long press, disables Tune here and Ignore in the
scanner, and keeps Add to bookmarks, for another receiver, Centre the view
here and Zoom to the segment.

Within reach, with a mouse, an outline first shows where the span would go,
and a tip says what the click does and whether it stops a scan. Until frames come from
there, a dashed outline marks the new span and the old span's spectrum
dims. Then a view that showed the whole span shows the new one; another view
stays where it is if it shows the VFO, and otherwise follows it at the same
zoom. When the VFO lies outside the view, a label at that edge gives its
frequency: clicking it brings the view back to the VFO, at the same zoom.

When the span moves by less than its width, as a step past its edge moves
it, the waterfall moves with it: each line stays at its own frequencies,
within the span only, so what leaves the span goes and the new part starts
empty. The peak hold moves the same way. A longer move, another sample
rate or FFT size, or another receiver starts them again.

The waterfall draws a line per pixel row, newest at the top, and covers
the time its height shows. A handle on its right edge sets that time
without the menu: drag it down to show more time, or up for less, or
turn the wheel over it, 15% a notch; its Up and Down arrow keys do the
same, and a double click brings back the default, 25 lines a second.
With a mouse, the time shown stays written beside the handle as long as
the pointer is over it. Display's Time shown sets it too, from 10 seconds to 20 minutes. While
the time changes, the waterfall stretches the lines it holds; once it
stops, it draws them again at the new speed, each new line taking the
highest level of the lines it replaces, so that brief signals stay, and
a shorter time after a longer one leaves the past as coarse as it was. A
line that spans four spectrum frames or more keeps the highest level of
each bin among them, so that a slow waterfall keeps brief signals too; a
faster one keeps their mean, as before. The timestamps come every 10
seconds, or at a longer step, up to 10 minutes, without the seconds from
a minute up, when the time shown would crowd them. The speed is kept
with each interface's preferences: a taller window shows more time. On
a touch screen, the handle stops above the step button.

Around the VFO, the zoom goes on into a fine spectrum of the VFO's
channel, a few hertz per bin. The spectrum shows 8192 bins over the
receiver's span, 293 Hz each at an RTL-SDR's 2.4 MS/s, and its narrowest
view is 16 of them, 4.7 kHz (and never under 4 kHz). The engine also
computes, before the demodulator, 8192 bins over the channel's 48 kHz,
5.9 Hz each (320 kHz and 39 Hz in WFM), about ten times a second, the
samples as received whatever the noise blanker; 19.2 kHz on each side of
the channel's centre show the air (128 kHz in WFM), the rest the channel
filter's edge. The channel's centre is the VFO, or 700 Hz below it in CW.
Once the view is narrower than 48 bins of the spectrum, 14 kHz at 2.4 MS/s,
and lies within those 19.2 kHz, the interface asks for the fine spectrum,
and the spectrum and the waterfall show it in the same place, down to 16
of its bins: 94 Hz (625 Hz in WFM). The view goes back to the spectrum
once it is 72 bins of the spectrum wide, 21 kHz, or the fine spectrum
shows less than half of it, and the interface stops asking. Zooming in
elsewhere stops at 4.7 kHz, and a narrower view dragged towards the edge
of the fine spectrum stops there. Display gives the spectrum shown and its
hertz per bin.

The fine spectrum's edges look like the span's, a lit window, and nothing
is drawn beyond them: the readout says "beyond the fine spectrum" there,
and gives the frequency to the hertz once a pixel spans less than 10 Hz.
Until its first frame comes, about a fifth of a second after the zoom, the
spectrum stays on show. Its waterfall is its own, apart from the
spectrum's, which goes on: it starts empty at each zoom in, follows the
VFO's small moves, starts again after a longer one, and pauses rather
than stretch while no frame comes, as while the VFO moves by drag or
wheel. The fine spectrum needs a receiver as fast as the channel (320 kHz
in WFM), and an engine as recent as the interface; an older one keeps the
zoom at 4.7 kHz. A hidden page asks for none. A device paired through
remote access gets 2048 bins, 23 Hz each, each the strongest of the four
it groups, about 0.17 Mbit/s before compression, and zooms in down to
375 Hz ([Remote access](#remote-access)).

## Scanners

The engine looks for signals in the spectrum it computes, whatever each
interface shows, and every interface lists the same ones: the Scan menu's
Signals tab gives each signal's frequency, how far it rises above the
noise around it and when it was last found. A signal is found when it rises
at least the threshold above that noise (12 dB by default, from 6 to 50 dB)
over a third of a second, twice in a row, away from the outer tenth of the
span on each side and from the 3 kHz on each side of the centre, where a
receiver's DC spike shows. The list runs by frequency, the lowest first,
so that a signal keeps its place as others come and go: those found within
the last 1.5 s show as active. It shows 50 signals at most: the active
ones, the strongest of them if more than 50 are active, then the latest
found. The list keeps the signals of the spans the receiver left, and
empties when detection is turned off or another receiver is chosen. In a
channelized range of the band plan, a signal shows on its channel, and the
signals found on one channel share its row, as a broadcast station's
narrow and wide signals do: the row shows the strongest active one, or
else the one found latest, and its Ignore leaves them all out. In the FM
broadcast band, every signal shows on its nearest channel, however narrow:
a station whose sound goes quiet narrows as it does. A station there keeps
one row: the parts of its spectrum that show apart, up to 90 kHz from its
strongest, half the WFM filter's width, count for it, so that the range
scan listens to it once and the History keeps one channel for it.

A click on a frequency tunes to it. Ignore leaves its frequency out of the
list, for every interface, until Restore brings the ignored frequencies
back, with the signals found later on its channel, a station's narrow
ones included; in the FM broadcast band, it leaves out the whole station,
90 kHz on either side of it, half the WFM filter's width, as a station's
signals may split across it. The spectrum's context menu ignores a
frequency too. Whether detection
is on, its threshold and the ignored frequencies, up to 200, are the same
for every interface, a paired device's included, and kept for the next
start. "Mark on the spectrum" is each interface's own: it marks the signals
found within the last 1.5 s on the spectrum.

The memory scan, at the foot of the Bookmarks menu, runs in the engine,
the same for every interface. It watches every ticked bookmark of the receiver's span at once,
in the part that detection searches. A bookmark is active when the power
in its mode's filter would open the squelch, with the squelch's settings:
8 dB above the noise around it with the automatic squelch, or beyond its
edges for a WFM bookmark. The scan tunes
the VFO to the active bookmark furthest above its noise, with the
bookmark's mode and that mode's usual filter width, and stays while the
squelch opens within a quarter of a second and stays open. Once the squelch
closes, it waits the resume time (2 s by default, from 0 to 8 s), then
watches every bookmark again.

With a receiver that tunes, such as an RTL-SDR, the memory scan also visits
the ticked bookmarks outside the span. They take as few windows of the
receiver as the scan finds, each bookmark in the part of a window that
detection searches, and it visits them in turn, from the window nearest
the receiver, the lowest after the highest. Once the receiver's samples
come from a window and the noise there is known, 0.33 s later, it watches
that window's bookmarks for 1 s, and for 1 s again after each one it stayed
on, then moves on; it also moves on when, 2 s after asking for a window,
the samples still come from elsewhere. At 2.4 MS/s, a window holds
1.92 MHz, nearly all of the 2 m band; the whole 70 cm band takes six. Each
visit leaves the bookmarks unwatched for about 0.75 s, the 0.4 s the
receiver takes to settle and the noise's 0.33 s, and a bookmark is watched
only while the scan is on its window: with N windows, a transmission
shorter than about 1.75 × N − 1 s may be missed, 2.5 s with two windows
and 6 s with four. Under the scan's button, the menu says so whenever the ticked
bookmarks take several windows: how many, how long a tour takes, the
shortest transmission it cannot miss, and the width that bookmarks must
fit within to take one window, which the scan watches without a break. While every ticked bookmark within the receiver's reach
lies in the span, the scan never tunes the receiver. The spectrum and the
waterfall show each window, and the VFO stays inside it, as with the
sweep. The list marks the ticked bookmarks beyond the receiver's reach,
which the scan leaves out; with a source that does not tune, such as the
simulated band, it watches the span's alone, and the list marks the
others as outside the span.

Any interface starts and stops the memory scan, a paired device's included,
and every interface shows where it stands, with the window it is at; their
status lines add "memory scan" while it runs. It goes on with no interface
open, keeping the receiver open, until an interface stops it. A stop brings
the receiver and the VFO back where they were when the scan started, once
it moved the receiver, unless it is on a bookmark, where they stay; so do
no ticked bookmark left within reach and a receiver that refuses a window,
which stop it too. Tuning by hand from any interface (the VFO, the centre
frequency or the sample rate) or choosing another receiver stops it,
leaving them where they are. While it runs, the receiver's settings saved
are those of its start. Whether it runs is never saved: none runs at start,
unless `--scan memory` starts it ([Without a window](#without-a-window)).
The resume time is the same for every interface and kept for the next
start.

The Range tab's range scan runs in the engine too, the same for every
interface. It searches a range, 430 to 440 MHz by default, pass after
pass, with detection's threshold, which the Range tab shows too: the
signals found there join the Signals list and the History. "Current
window" sets the range to the part of the receiver's span that detection
searches, its centre frequency plus or minus 0.4 times the sample rate,
within it to the kHz. A range within that part of the span, when the scan
starts, takes that one window and never tunes the receiver: it runs with
any source, the simulated band included. A wider range needs a receiver
that tunes, such as an RTL-SDR: the scan steps it across the range, window
after window.
The windows lie a quarter of the sample rate apart at most, the first and
the last a tenth of the rate inside the range, so that every frequency of
the range lies in the part that detection searches of a window, even one at
the centre of another window, where the DC spike shows. Once the
receiver's samples come from a window, the scan stays there the time per
window (0.5 s by default, from 0.25 to 2 s), long enough for detection to
find a signal there twice in a row, then asks for the next one; it also
moves on when, 2 s after asking for a window, the samples still come from
elsewhere. At 2.4 MS/s, a pass of the 17 windows of 430 to 440 MHz takes
about 16 s, the receiver taking 0.4 s to settle at each. The spectrum and
the waterfall show each window, and the VFO stays inside it; the waterfall
keeps the lines of the windows before it at their frequencies, where they
overlap it ([Spectrum view](#spectrum-view)). Passes are endless by
default, until the scan is stopped; with Endless unticked, the scan stops
by itself after the number of passes set, from 1 to 99, and brings the
receiver and the VFO back where they were when it started.

With "Stop to listen", once a window's searches end the scan takes the
signals active there within its range as the window's queue (a window
reaches a little past the range's ends: the signals there are left out)
and listens to each in turn, the strong and the weak alike, with the VFO
alone, then goes on to the next window. It tunes the VFO to the signal
that waited longest, one it
never tuned to first, the lowest of them, then the one it tuned to least
recently, so that each takes its turn; the VFO lands on the frequency the
list shows, in the mode that the band plan gives there, as the History's
Bookmark button does (NFM on a 2 m repeater, USB in the SSB part, AM in
the airband, WFM on broadcast FM), taking that mode's usual filter width
when the mode changes, and keeps its mode where the plan gives none. It
stays while the squelch opens within a quarter of a second and stays open,
then waits "Resume after silence" once it closes, as the memory scan does.
After "Listen at most" (10 s by default, from 2 to 60 s), it leaves the
signal for another one of the queue, even while the squelch is open, so
that a signal on the air all the time does not hold the scan; once each
signal of the queue was tuned to, it goes on. A signal heard in one
window is not queued again in the windows that overlap it during the same
pass, and a signal found after a window's searches waits for the next
pass. The Range tab says the pass, the window and the signal it is on,
Signals' list marks that signal, and the VFO's marker moves on the
spectrum of every interface. One VFO hears one signal at a time, and while
the scan listens, the other windows are not searched: a short transmission
may end before its turn comes, but it still joins the list and the
History. Ignoring the signal it listens to moves it on at once. Listening
needs detection: the scan does not start while detection is off, and
stops when it is turned off.

Any interface starts and stops the range scan, a paired device's
included, and every interface shows where it stands; their status lines
add "range scan" while it runs. One scan runs at a time: starting the
memory scan or the range scan stops the one that runs. A range wider than
the current window starts only when the receiver tunes to every window of
the range. The scan goes on with no interface open until an interface
stops it, which brings the receiver back to its centre frequency and the
VFO where they were when it started, unless it is on a signal it listens
to, where they stay; a receiver that refuses a window and the passes set
bring them back too. Tuning by hand from any interface (the VFO, the
centre frequency or the sample rate) or choosing another receiver stops
it, leaving the receiver where it is. While it runs, the receiver's
settings saved are those it comes back to, and the memory scan's windows
are those it would take from that span, where a memory scan started then
begins. A new range starts a running scan again from its first window.
Whether it runs is never saved: none runs at start, unless `--scan sweep`
starts it with its settings, or `--scan signals` over the current window,
stopping to listen, without end, its settings left as they are ([Without a
window](#without-a-window)). Its range, time per window, passes,
listening, longest listening time and resume time are the same for every
interface and kept for the next start.

Each range scan is kept, under the name typed in the Range tab's Name
field when it starts (60 characters at most, on one line), or else under
its range and start, as "430.000-440.000 MHz, 2026-11-20 14:05". A kept
scan holds its start and end, its range, whether it stopped to listen, the
passes set and done, and why it ended; and each channel it found within
its range, on the frequency the Signals list shows it on: when it was
first and last found, how many searches found it, its highest level above
the noise and, when the scan listened, how long the squelch stayed open
there. A signal found within 1.5 kHz of a channel counts for it. Nothing
else is kept: no audio and no samples. The engine keeps 100 scans at most,
the oldest leaving first, and 1000 channels in each, the least recently
found leaving first; a scan on the simulated band is not kept.

The Range tab's "Past scans" lists them, the latest first, the running
one included, with their start, range and how many channels each found,
for every interface, a paired device's included; while a scan runs, the
list follows it at most every 10 s. A click on a scan opens its channels,
by frequency: a click on a frequency tunes to it, its tooltip giving when
it was first and last found, and Bookmark adds a bookmark there with the
band plan's mode, as in the History. Rename gives the scan another name,
and Delete forgets it, once it no longer runs; "Clear all", under the
list, forgets every scan but the running one. Delete and Clear all
forget for every interface, and each waits for a second press within 5 s.
A scan that ran when Radiolack stopped ends there; one that ran when the
computer lost power comes back as interrupted, at its latest channel
found.

The engine keeps the channels where it found signals for 90 days: for each
one, when it was first and last heard, how many transmissions, how long it
was active, how far it rose above the noise at most and how many
transmissions began in each hour of the day, in the local time of the
computer that runs Radiolack. A signal found within 1.5 kHz of a channel,
or within a quarter of its own width, counts for that channel, and a pause
longer than 1.5 s begins a new transmission. It keeps at most 2000
channels, the least recently heard leaving first. Neither the simulated
band nor the ignored frequencies are recorded, and nothing else is kept: no
audio and no samples.

The History tab lists these channels, the latest heard first, and asks the
engine for them again every 30 s while it shows. A click on a frequency
tunes to it; its tooltip gives when it was first and last heard, its
highest level and its busiest hour. Bookmark adds a bookmark there, with
the band plan's mode. Clear forgets one channel and Clear all forgets them
all, for every interface, a paired device's included: each waits for a
second press within 5 s. The other interfaces show the change when they
next ask.

## Decoding

Radiolack decodes what its receivers hear with decoders of its own,
written in Python and shipped with it, which it calls plugins
([docs/design/plugins.md](docs/design/plugins.md)): ADS-B, APRS, the
satellites, SSTV, the ISM sensors, AIS, the pagers, Meteor-M's images,
FT8, FT4 and WSPR, LoRa, NAVTEX, the weather fax, and ACARS so far. A
plugin runs beside its receiver, without any interface, until stopped,
and none runs at start unless `--decode` starts it, or an interface's
Decode menu. Its results show in a pane beside the spectrum, on every
interface, remote devices included, ADS-B's and APRS's on a map too.

**The Decode menu** (key 5) has two tabs: Decoders, and Options, which
holds the Suggestions switch and the Units. Decoders has a line per
plugin: its icon, its name, its state while it runs (Running, and
Reserved when it holds its receiver; Waiting, and why; or Stopped by an
error, and why), what it takes, such as "A whole receiver · 1090.000 MHz"
or "The 144.800 MHz channel of the span", Show once it runs, and its
switch, green while it runs and amber while it waits. Turned on, the
switch starts the plugin at once where it has one way to start, on the
receiver this window shows, that reserves nothing, as SSTV on the VFO's
audio; otherwise it waits half way and says first, for each receiver,
what will happen there, such as "Reserved and set to 1090.000 MHz.", or
why it cannot start there, a receiver that another plugin holds for
instance, with Cancel. A press on a receiver starts the plugin there,
shows that receiver if this window showed another, closes the menu and
opens the plugin's tab; once the plugin starts, the menu closes and its
tab opens likewise. Turned off, the switch stops the plugin. A plugin
that runs on a receiver this window does not show says where, its switch
greyed, and Show goes there.

**The pane** comes at the right of the spectrum and waterfall with the
first plugin that runs on the receiver this window shows, and goes with
the last one stopped. It has a tab per plugin, with the count of its
results, and a tab for each plugin that runs on another receiver, with
that receiver's number and no count: a press on it shows that receiver
and the plugin's tab, as Show does; + opens Decode. The tabs keep the
order they opened in, as a browser's do, whichever receiver is shown. Stop
stops the plugin shown alone and shows the next tab, on its receiver. The divider between the spectrum and the pane
drags to share the width, or takes the arrow keys. A row's count of
frames, packets, messages or pages goes on through a change of its
plugin's settings, and starts again when the plugin starts. In the pane's head,
the next button gives the whole window to the pane, or shares it again,
and the arrow folds the pane under the speaker into a handle that counts
the results and opens it again. On a phone, and in a window narrower
than 720 px, the results and the spectrum show one at a time: a plugin
that starts elsewhere leaves the spectrum, and the handle under the
speaker counts its results; the handle, a start from Decode, Show or a
plugin's chip open them over the whole screen, and Spectrum, at the
start of the tabs, goes back; + gives the screen back to Decode. A
plugin keeps 5,000 results at most, such as stations, the oldest
without news leaving first beyond them, which its log says. A
plugin's tab shows its state, its receiver and, while it holds it, the
centre frequency and the sample rate, Stop, and the icon that opens its
settings over the results, rising from the bottom edge on a phone, where
a press above them closes them; a change there applies at once and shows
on every interface, and the settings stay saved with the receiver. A
frequency there is typed in MHz; one that the band plan gives shows
empty, the plan's value in its place, and emptied it goes back to the
plan. Its results show as a table, one
row per entity, such as an aircraft, its columns in an order that does
not depend on which entity came first, sorted by a press on a column's
heading, with how long ago each was heard, or as a journal of messages,
the latest 200, the newest first, each with the frame as its standard format writes it
under it, such as APRS's TNC2 line. A plugin with a map, a table and a
journal shows one of the two under its map, chosen there, such as
Stations | Journal, and both beside the map when the pane takes the
whole window. Each tab keeps the view chosen in it.

**Save**, in the tab's head of a plugin that runs and writes its frames
in a standard format, such as APRS's TNC2 or ADS-B's AVR, saves its journal into the
recordings folder, from any interface, a paired device's included: a
line per frame from then on, each led by its UTC time to the
millisecond, such as `2026-12-06T14:30:05.123Z QX0AA>APRS:>On the air`.
While it saves, a red dot and the file's size stand beside Save, and the
menu icon's dot and the receiver's card say so; a second press stops it,
as stopping the plugin, by you or after an error, or Radiolack does. It
never starts by itself, nor at start, and never on the simulated band,
which stops it. The file is named after its start in UTC and its
plugin, such as `2026-12-06_14-30-00Z_aprs.txt`, and the Record menu
lists, downloads and deletes it as a recording ([Recording](#recording)),
with the same checks of free space: when it stops by itself, the tab's
head says why.

**Save I/Q**, beside **Save journal** in the tab's head of a plugin that
decodes a channel, its own or the VFO's, such as APRS, AIS, the ISM
sensors or the pagers, saves that channel's samples into the recordings
folder as an I/Q recording, as the plugin's filter gives them: 32-bit
floats at the channel's rate, about 11 MiB a minute for APRS's 24 kS/s,
66 MiB for AIS's 144 kS/s and 469 MiB for the ISM sensors' 1.024 MS/s,
its tooltip says how much. It shows and stops as Save does, from any
interface, never on the simulated band, and by itself when the
channel's rate changes; the file is named after its start, the
channel's frequency and its rate, such as
`2026-12-19_10-00-00Z_144.800000MHz_0.024000MSps.sigmf-data`. On a phone,
the head's words take a row of their own above the buttons.

**On a recording…**, on this computer's interface, decodes an I/Q
recording of the recordings folder rather than the receiver: Radiolack's
own, the receiver's or a plugin's channel, or another program's SigMF
recording copied there. A decoder that takes the receiver or a channel
offers it in its start's choices whenever the folder holds a recording
whose centre and rate, which its name gives, hold the decoder's channel
or frequency, or at least one of the channels of FT8, FT4 and WSPR or of
LoRa; its switch then asks where it starts rather than start
at once. The choice lists those recordings, newest first, each with its
start, centre, rate, length and size and a **Decode** button, and says
how many others do not. While FT8, FT4 and WSPR listens to the VFO, the
choice lists them all: it decodes its own channels on a recording, and
says why one that holds none is refused. The recording is read as
fast as the decoder takes it, the receiver left as it is: the spectrum
and the audio stay the receiver's. The tab says **Recording**, and its
head names the recording and how far it was read, a cream bar under it;
Seen and the map's tracks count on the recording's time. Read whole,
the tab says **Decoded to its end** and keeps the results until
**Close**; **Decode again** reads it once more. A decoder set to
listen to the VFO decodes its own channel on a recording, for that time
alone: its **Listen** stays as it was. A decoder that runs must
be stopped first, and one that takes the VFO's audio alone, such as
SSTV, or no samples, as the satellites', decodes no recording. Its
journal may be saved meanwhile, each line at its frame's time.

**The map**, in ADS-B's and APRS's tabs above their results, or beside
them when the pane takes the whole window, draws the coastlines, borders, places and
airports of Natural Earth's public-domain data, which ship with
Radiolack: by default it works offline and fetches nothing. Another
background, chosen under Map settings (below), online or from a file, draws its
tiles over Natural Earth's lines, dimmed so that the aircraft stand out
(Dimming, below),
with its attribution at the top right, and lets the map zoom three levels
deeper. Each aircraft is drawn after the category that it declares: a
light aircraft, a small, large or heavy jet, a fast jet, a helicopter, a
glider, a balloon, a parachutist, a drone, a space vehicle, a vehicle on
the ground or an obstacle; an aircraft that declares none is an arrow.
It points along its track, or its heading, with its call sign and its
track over the latest two minutes, which goes on beyond the map's edge
where it crosses the antimeridian; a balloon, a parachutist, a drone and
an obstacle stand upright. The mouse drags the map, the wheel zooms at the pointer and
a double click zooms in; + and −, joined, the antenna's button and Map
settings, at the right, zoom, centre the map on the antenna and open the
map's settings, + and − dimmed at the zoom's limits, and the arrow keys
move the focused map, + and − zooming.
The zoom, the recentring and the arrow keys' moves glide in a fraction of
a second, quick presses adding up, and none of them glides when the
system asks to reduce motion. A click on an aircraft, or on its call
sign in the table, selects it, its altitude beside its call sign and its
row lit; the call sign in the table also centres the map on it. The
selection is this window's own. On a touch screen, a finger drags the
map, and carries on a little when lifted while moving, a pinch zooms
and a double tap zooms in; the map's buttons grow to a finger's size; a
tap chooses an aircraft
within a finger's width, and when several lie under it, a list at the
map's foot asks which, the nearest first, six at most. On a phone, and in
a window narrower than 720 px, the map fills the results and Map |
Aircraft, above it, shows its table instead (Map | Stations | Journal
for APRS): a call sign's press there
brings the map back, centred on that aircraft, with its details at the
map's foot, as a tap on an aircraft opens them; the close button or a
tap elsewhere on the map closes them.

**Map settings**, the map's last button, opens its settings in a card
beside the buttons, or rising from the bottom edge on a phone; the close
button, Escape or the button again closes it, and the keys pressed in it never
tune, zoom or change the mode behind it. Its first part is the map shown's
own, such as ADS-B's map: Background, below, chooses what the map draws
under the aircraft, Range rings spaces its five rings, Automatic,
at first, to a round step that follows the zoom, None, or every 10, 25,
50 or 100 of the distance unit, and Ring colour draws them and their
distances in Blue, at first, White, Yellow, Orange, Red, Green or Black.
Dimming darkens an online background's or a tile file's tiles under the
map's drawing, Strong, at first, Light or None, greyed over Natural
Earth, which has no tiles. Labels shows each aircraft's name, at first,
the selected one's altitude beside it; Names and altitudes, each one's
altitude too, wherever it covers no other label, the name alone
elsewhere; or None, the selected aircraft's label alone. Tracks draws
each track as long as its plugin keeps it, named by that length, 2 min
for ADS-B and 1 h for APRS, a quarter of it, 30 s or 15 min, or None.
Each plugin's map keeps its own, and each interface its own, a remote
device's included, kept with its other preferences, the background
excepted, which this computer chooses for every interface; a map whose rings
were never chosen takes those chosen before each map had its own. Over
an online background or a tile file, each ring and its distance take a
dark outline, or a light one under Black, which sets them apart from
light and dark tiles alike; over Natural Earth's dark background they
stay faint, Black alone outlined. Its second part, Every map, holds the
antenna's position, and the custom tile server and the tile file that
any map may show, below.

**The antenna's position**, under Map settings, centres the maps and
draws five range rings around the antenna. Type its latitude and longitude in decimal degrees, north
and east positive (a comma counts as a decimal point, and a trailing N,
S, E or W gives the sign, N or S for the latitude alone, E or W for the
longitude), or paste "latitude, longitude" into either field to fill
both, a pair whose letters name the longitude first, such as "7.26E,
43.70N", read in order; Escape brings back the position in use, and Forget
removes it. Radiolack keeps it, to about a metre, in its settings on this
computer, and sends it only to its own interfaces, never in a problem
report: it is set from this computer alone, and a remote device shows it
read-only. Without it, the map follows the aircraft or stations as they
come until you move it.

**The background**, each plugin's map's own, is Natural Earth
(offline), by default, OpenStreetMap (online), Satellite (online), a
custom tile server (online), or a tile file (offline): ADS-B's map may show OpenStreetMap
while APRS's shows Natural Earth, and a background chosen before each
map had its own shows under every map until another is chosen. For a
custom server, choose Custom tile server, then, under Every map, give its tile address, with `{z}`, `{x}`
and `{y}` for the zoom, the column and the row in the order the server
takes them, such as `https://server/tile/{z}/{y}/{x}`, and the
attribution that its terms ask for, then Use this server; a server on
the local network, such as one of your own for a computer without the
Internet, may be `http://`. Radiolack keeps one custom server for every
map, while no map shows it. The address may hold a key: it stays on
this computer, never on a remote device nor in the log or a problem
report, which says only whether each map is online. Radiolack fetches
the tiles itself, only those that a map shows, never ahead, with its name
and version as its user agent, and serves them to its interfaces, remote
devices included, which never reach the tile server: the server then
learns this computer's address and the places the maps show. It keeps
them in `~/.cache/radiolack/tiles` (`$XDG_CACHE_HOME/radiolack/tiles`),
200 MiB at most, the tiles used longest ago leaving first, each as long
as its server's caching headers say, a week without them; a tile that
the server cannot give comes from the cache however old, so that the
places seen before still show offline, and Natural Earth's lines show
where no tile does. The backgrounds are chosen from this computer alone; a
remote device shows them. OpenStreetMap's tiles are run by volunteers and
donations, under a usage policy that Radiolack follows; using those of
another service is up to its terms and to you.

**Satellite** shows EOX's Sentinel-2 cloudless imagery of 2016, made
from the Copernicus programme's Sentinel-2 data, under the Creative
Commons Attribution 4.0 licence, which the map credits at its top right.
Its pixels are about 10 m wide, and it shows the ground as it was in
2016: its tiles reach zoom 14, and past it the map enlarges
them, asking EOX's service for nothing finer. Radiolack fetches them
from EOX by HTTPS, as it fetches OpenStreetMap's, and keeps them in the
same cache. A sharper or newer imagery, such as EOX's later years, under
a non-commercial licence, is yours to give as a custom tile server,
under its own terms.

**A tile file** brings a detailed map to a computer without the
Internet: an MBTiles file of raster tiles, PNG, JPEG or WebP, such as
those that map tools export for a region. Choose Tile file, give the
file's full path, such as `~/Maps/region.mbtiles`, then Use this file.
Radiolack reads it on this computer, never reaching the network, and
serves its tiles to every interface, remote devices included; the maps
show the attribution that the file gives, else its name. The file's
zooms are its own: past its deepest, the map enlarges its tiles, and in
a view wider than its widest, Natural Earth's lines and places show
alone. A file of vector tiles (`pbf`) is refused, as drawing it would
need a renderer of its own. Radiolack keeps one file for every map,
while no map shows it, and reads it again at each start: if it
cannot, after the file moved or a disk was unplugged, the maps show
Natural Earth and Map settings says why, until Use this file reads it again. A
file replaced under the same path shows once chosen again. The path
stays on this computer, as a custom server's address does.

**The units**, under Units on the Decode menu's Options tab, are each
interface's own, kept with its other preferences: Distance (nautical
miles, kilometres or miles), Altitude (feet or metres), Speed (knots,
km/h or mph), Vertical rate (feet a minute or metres a second) and
Tyre pressure (kPa, bar or psi), aviation's units at first, and kPa for
the tyres. The decoders' tables, journals and details,
and the maps' labels and scale, show their values in them, converted and
rounded; a table still sorts by the values themselves. The range rings
follow the distance unit.

**The chips** under the frequency, after the receiver's, name each plugin
that runs on the receiver shown, a green dot before its name; a press
shows its tab. The plugin that holds the receiver has an amber lock in
place of the dot: a press opens a card that says what it holds, with Show
and Release, rising from the bottom edge on a phone, and the chip pulses
when a gesture is refused because of it.

**The suggestion**: where the band plan names a decoder within reach of
the receiver shown, a button outlined in cream follows the chips, such as
"Decode APRS 144.800", on a line of its own under the S-meter on a phone. APRS's shows while one of
the plan's APRS frequencies, such as 144.800 MHz in Europe, lies within
the span, its channel 12.5 kHz from the span's edges; a press starts it
there, on its own channel, without touching the VFO or the receiver,
12.5 kHz wide, or 20 kHz on a satellite's frequency, and sets its
Listen, Frequency and Width settings so: the button names the frequency
it starts on, as it replaces a frequency typed there or "The VFO". ADS-B's shows while the span
overlaps the ADS-B segment, 1087.7 to 1092.3 MHz: a press opens a card
that decodes while listening, which takes nothing and waits while
1090 MHz lies outside the span, or reserves the receiver, as Decode's
switch does; Reserve is greyed while another plugin holds the receiver, and
absent where the receiver does not tune. SSTV's shows, first, while the
VFO is within 50 Hz of one of the plan's image modes' centres, such as
"Decode SSTV 14.230" in USB on 20 m or 144.500 MHz in Europe, and while
Follow holds the VFO on a satellite's SSTV downlink, such as an ISS
event's on 437.550 MHz, wherever the Doppler puts it: a press starts it
on the VFO's audio, touching neither the VFO nor the squelch. The ISM
sensors' shows, as APRS's does, while one of the plan's ISM frequencies,
such as "Decode ISM sensors 433.920" in Europe, lies within the span: a
press starts them on their channel; the button shows only while the
whole channel fits within the span, 220 kHz or a meter's 880 kHz at a
rate of 1 MS/s or above, so that a press never starts them waiting.
AIS's, "Decode AIS 162.000", shows while its channel, the centre of the
plan's AIS band between AIS 1 and AIS 2, lies within the span, 40 kHz
from its edges, at a rate of 144 kS/s or above: a press starts it on
that channel, touching neither the VFO nor the receiver. The weather
fax's, such as "Decode Weather fax 7880", shows while the VFO is within
3 kHz of a frequency of its stations' list, the signal's middle or a
receiver's dial in USB: a press starts it on that station.
With several plugins within reach, each has its button, on its frequency nearest the VFO. Once the
plugin runs, its chip takes the button's place; after Stop, the button
comes back. A start from it opens the pane beside the spectrum on a
computer, and leaves the spectrum on a phone, the handle counting the
results. The Suggestions switch, on Decode's Options tab, on by default and kept for
each device, turns the buttons off.

**ADS-B** shows the aircraft that a receiver at 1090 MHz hears: their
address, call sign, category (such as Light, Heavy, Rotorcraft or
Glider), barometric altitude, speed over the ground or
through the air, track or heading, vertical rate, position, signal
level and frames heard, each aircraft gone after a minute without a
frame; its altitude, speed, track or heading and vertical rate are each
cleared a minute after the latest frame that told them, as its position
is. It reads the extended squitters that aircraft and other
transmitters send unasked (DF 17, and DF 18 with an ICAO or another
address), the altitude of those without a position among them, and the
acquisition squitters (DF 11) for the addresses heard,
and corrects one wrong bit of an extended squitter from an aircraft
heard in the last minute. A position needs two frames, an even and an
odd one, within ten seconds; then each frame places the aircraft on its
own. A position a minute old is no longer shown: the aircraft leaves the
map, its table row shows no position, and it comes back once frames
place it again. An aircraft on the ground, taxiing or parked with its
transponder on, sends surface positions: the table's On ground column
reads yes, its altitude and vertical rate are cleared, its speed and
track over the ground come from those frames, and the map draws it
fainter, its label reading "ground" where it shows the altitude. A
landing aircraft keeps its position from frame to frame; one first heard
on the ground needs a reference to be placed, as surface positions are
ambiguous: the antenna's position, set in Map settings, or else any
aircraft that Radiolack placed in the air; without either, it shows in
the table without a position. A position from a single frame near the
antenna and the other messages come later. Radiolack keeps no database of
registrations or types, and sends nothing anywhere: the aircraft stay in
memory.

```bash
radiolack --ui none --rtl-sdr --decode adsb
```

`--decode adsb` reserves the first receiver for ADS-B: Radiolack tunes it
to 1090 MHz at 2.4 MS/s, a SoapySDR receiver's analogue filter at least
2 MHz wide, and from then on refuses, from every interface,
whatever would move it, saying that the receiver is reserved for ADS-B:
another centre frequency, sample rate, converter or receiver, the VFO
outside the span, the scans and the calibration. The gain, the antenna
power, the frequency correction and the recordings stay yours. Every
interface, a phone's included, shows the reserved receiver as one that
does not tune: the VFO tunes within the span, and beyond it, zoomed out,
the view is hatched, where the pointer's tip says "Reserved for ADS-B: a
click tunes nothing". A frequency typed or a bookmark outside the span,
or a step past its edge, tunes nothing, and the head of the status line
says why for six seconds, such as "Refused: receiver 1 is reserved for
ADS-B; 145.500 MHz lies outside its span"; the status line ends with
"reserved for ADS-B" as long as the reservation lasts, and the lock's
chip pulses. In the Receivers
menu, the centre frequency, the sample rate, the converter, the
shortwave input, the rtl-sdr driver, an rtl_tcp server's address and
"Change device…" are greyed, as are the scans'
Start and Calibrate, each saying "Receiver 1 is reserved for ADS-B:
release it to …". The receiver's card carries an amber tag with a lock,
"ADS-B", and Release, from any interface, whichever receiver it shows,
as does the lock's card under the frequency: Release lets the receiver go
and keeps ADS-B running while you listen, as below. A plugin that runs without holding its receiver gives its card a
tag, and the dot on the menu's icon is green while any plugin
runs. The
receiver must tune and reach 1090 MHz, as an RTL-SDR does; otherwise
Radiolack says why and runs on without ADS-B. Stopping ADS-B, or
releasing the receiver, brings back the centre frequency, the sample
rate and the VFO it had; the settings saved meanwhile are those it had.
ADS-B's settings are saved with its receiver: Correct one bit, on, and
the sample rate when reserved, 2.4 MS/s, or 3.2 MS/s, which finds more
weak frames on a receiver that keeps that rate without losing samples
(an RTL-SDR plugged into the same computer, often not over a network);
its tab's settings change them, and a new sample rate moves the
receiver at once while ADS-B holds it, the release still bringing back
what it had before the reservation. ADS-B also runs on a receiver it does not
reserve, after Release for instance, while the span holds 1090 MHz at 2.4
to 3.2 MS/s, and waits otherwise, saying "Waiting: 1090.000 MHz lies
outside the span".

In a terminal, while Radiolack runs, with its interface on port 8080 for
instance:

```bash
python3 tools/watch_plugin.py 8080 adsb
```

prints the aircraft each time they change, at most once a second, until
Ctrl-C; `--radio` names another receiver than the first. It only reads:
it starts, stops and sets nothing.

Save, in ADS-B's tab's head, saves its journal: every frame it accepts,
those of aircraft that the table leaves out included, such as TIS-B's,
written raw as AVR writes them after the time that heads every line,
`2026-12-06T14:30:05.123Z *8D4840D6202CC371C32CE0576098;`. A busy sky
writes about 50 kB a second. Mode S decoders read bare AVR lines: cut
the time with

```bash
cut -d' ' -f2- 2026-12-06_14-30-00Z_adsb.txt > frames.txt
```

and dump1090's raw input, on port 30001, or readsb's, on the port its
`--net-ri-port` gives, takes them, as `nc localhost 30001 < frames.txt`
sends them, as frames heard at that moment.

**Local outputs** serve ADS-B's frames as they come to the programs of
this computer that read them, such as the feeder of a site that gathers
ADS-B: ADS-B's settings, the sliders button in its tab's head, list them
under Local outputs, each with its box and its port, off by default:

- **Beast**, on port 30005: readsb's and dump1090's binary format, each
  frame with its signal level, which piaware, fr24feed, the feeders of
  ADS-B Exchange, adsb.lol and airplanes.live, and readsb read;
- **AVR**, on port 30002: a line of text per frame,
  `*8D4840D6202CC371C32CE0576098;`;
- **SBS**, on port 30003: BaseStation's lines of text, which programs
  such as Virtual Radar Server read, one per message decoded, as readsb
  writes them, `MSG,3,1,1,4B1A2C,1,...`, each with the time it was
  heard, in UTC: `MSG,1` the call sign, `MSG,2` a surface position's
  speed and track over the ground and, once placed, its position, on the
  ground, `MSG,3` the altitude and, once placed,
  the position, `MSG,4` the speed and track over the ground and the
  vertical rate, `MSG,8` an all-call reply, the address alone. An
  address that is not the aircraft's own, from a DF 18 frame, starts
  with `~`. The last field, on the ground, reads `-1` on the ground, `0`
  airborne, and stays empty where the frame says neither, as readsb
  writes it. Radiolack writes no squawks, which its decoder does not
  read.

An output turned on listens on 127.0.0.1 alone, never on the network,
while ADS-B runs, however it started; the line under it says where,
"Serves 127.0.0.1:30005 · 1 program connected", or why it does not, such
as a port that another program, a readsb or a dump1090 already running,
holds: choose another port, ADS-B decoding on meanwhile. Each output
serves 16 programs at once: the next is closed as it connects, and
Radiolack's output says so at most once a minute. The outputs are
saved with the receiver, and set on this computer alone: a remote device
shows them and cannot change them. `--output adsb:beast` turns one on at
start, and saves it, `--output adsb:beast:40005` on another port; it
starts no decoder, which `--decode adsb` does.

Radiolack itself sends nothing to any site and keeps no account: the
feeder, which you install and configure as its site says, connects to
Radiolack as it would to a readsb on the same computer. For instance:

- **piaware**: `sudo piaware-config receiver-type other`,
  `sudo piaware-config receiver-host 127.0.0.1` and
  `sudo piaware-config receiver-port 30005`, then
  `sudo service piaware restart`;
- **readsb**, to relay Radiolack's frames to other feeders or to its own
  map: `readsb --net-only --net-connector 127.0.0.1,30005,beast_in`;
- **the other feeders**, such as those of Flightradar24, ADS-B Exchange,
  adsb.lol and airplanes.live: where their setup asks for a receiver or
  decoder that serves Beast over TCP, give `127.0.0.1` and port `30005`,
  as for a readsb on the same computer.

Beast's timestamps count Radiolack's samples at 12 MHz, which tells the
frames' order and spacing but no time that a site can trust: they serve
no multilateration (MLAT), so turn MLAT off in the feeder, or leave it
off. readsb reading Beast from Radiolack writes SBS too, with
`--net-sbs-port` and a port that Radiolack's SBS does not hold, for
those who already run it.

**APRS** shows the stations that send APRS packets within reach, as
AFSK at 1200 bauds, and the objects and items they place: each one's
call sign, symbol, position, altitude, speed and course, comment and
status, a weather station's wind, temperature, rain, humidity, pressure
(left out when no weather has it, such as the zeros of a station without
a barometer) and luminosity, a station's telemetry, named and scaled as it describes
it, the digipeaters of its latest packet and the packets heard, in the
units that Decode's Units chooses. Its journal has a line per packet, the packet as TNC2
writes it and what it says, such as a position or a message to another
station, its speeds and altitude in those units too, every copy that
digipeaters repeat included. It reads
positions, uncompressed, compressed and Mic-E, with their ambiguity and
the DAO extension, objects and items, which a kill removes at once,
messages, bulletins and announcements, status, weather and telemetry;
what it does not read stays in the journal as text. A station goes
after an hour without a packet. It only listens: it never digipeats,
acknowledges a message or sends anything to APRS-IS.

```bash
radiolack --ui none --rtl-sdr --decode aprs
```

`--decode aprs` starts APRS on the first receiver without tuning it:
APRS decodes a channel of the span, 12.5 kHz wide, at its Frequency,
whatever the VFO does, and waits while that channel lies outside the
span, saying "Waiting: its channel, 144.800 MHz, lies outside the
span". Its settings, saved with its receiver, change in its tab:
Listen, its channel or the VFO's audio, which it decodes in NFM alone,
waiting in any other mode, the automatic squelch losing no packet; Frequency, the
band plan's APRS frequency until you give one, 144.800 MHz in Europe's
and France's plans, 144.390 MHz in the Americas', whose 145.010 MHz
APRS frequency a suggestion offers too, and 144.800 MHz in
Asia-Pacific's, following the plan when it changes, typed in MHz, and empty
while the plan gives it, which emptying it again brings back; and Width, 12.5 kHz, or 20 kHz, which holds a satellite's
Doppler, about 2 dB less sensitive near the centre. Its tab's head says
where it decodes, "The 144.800 MHz channel of the span" or "The VFO's
audio in NFM". Its map draws each station after its symbol's family: a
vehicle, a house, a weather station, a digipeater, a balloon, an
aircraft, a boat, a person, an emergency, or a point for the others,
an object or an item hollow, with its call sign and its track over the
latest hour; Stations | Journal, under the map, shows its table or its
journal. Save, in its tab's head, saves its journal as TNC2 lines, each
packet's bytes as they came, after the time that heads every line: for
a program that reads bare TNC2 lines, cut the time with
`cut -d' ' -f2- 2026-12-06_14-30-00Z_aprs.txt > packets.txt`. `python3 tools/watch_plugin.py 8080 aprs` prints its stations
in a terminal.

APRS's **local output**, **KISS** under Local outputs in its settings,
off by default, makes Radiolack a KISS TNC over TCP on 127.0.0.1, port
8001, where Direwolf serves it: every frame that APRS hears, each
digipeated copy included, reaches the APRS programs of this computer as
a TNC would give it, the frame's bytes as they came. Connect them as to
Direwolf on the same computer: add to its ports or interfaces a KISS
TNC over TCP, which YAAC, Xastir and the iGates call KISS over TCP or a
networked KISS TNC, at host `127.0.0.1` and port `8001`; in aprx's
configuration, an `<interface>` with `tcp-device 127.0.0.1 8001 KISS`.

Radiolack does not transmit: a frame that one of them sends to the TNC
to transmit, a beacon or a message, and the TNC's parameters, such as
TXDELAY, are refused, never sent on the air, and the program stays
connected, still receiving, unless it sends more than 100 frames in a
second, which closes it. The settings count them under KISS, "Frames
to transmit refused: 3 · Radiolack does not transmit", and Radiolack's
output says so at most once a minute. Turn off the beacons and the
transmission in the program to keep them out. `--output aprs:kiss` turns
it on at start, and saves it.

Under its outputs, APRS's settings list its **Transmit** functions:
Position beacon, Acknowledgements, Messages, Digipeating and Frames from
KISS, each with a line of what it would do, its switch off and greyed,
which no press turns on: "Off: Radiolack does not transmit." **Why?**
beside the part's name opens a card that says why: transmitting on the
amateur bands needs a licence and a call sign, and this version of
Radiolack does not transmit, whatever the settings say; Close, Escape or
a press outside closes it, and on a phone it rises from the bottom edge.
Under Position beacon, its settings show at their defaults, greyed:
Interval, 30 min, Symbol, House, Comment, empty, and Path, `WIDE1-1`;
under Messages, its Path, `WIDE1-1`. In its journal, a message from one
station to another has **Reply**, greyed, which opens the same card;
acknowledgements, bulletins and the other lines have none.
The same part shows on remote devices, and on every plugin that has
transmit functions ([docs/design/outputs-and-transmit.md](docs/design/outputs-and-transmit.md)).

Settings, after Remote access, has a **Transmit** part too, greyed on
every device, with the same note and Why?, whose card opens under it:
the station's Call sign, empty, its Locator, empty, for FT8's messages,
with **From the antenna's position**, which would fill it, the Bands
your licence allows, a box per
amateur band of the band plan in use, none ticked, and Power, at its
lowest. Nothing personal ships, nothing there can change while
Radiolack does not transmit, and Radiolack saves none of it. Below
them come the voice's settings: **Voice**, off, **Allow paired devices
to transmit**, off, and **Identification**: the reminder to say the
call sign, its interval and form, the automatic identification in CW
or in a recording of your voice, and the log of transmissions, in text
or CSV.

**TX**, beside the mode, is the VFO's voice: push to talk through the
computer's or the phone's microphone, in NFM, USB, LSB or AM. It shows
greyed, with the note "Off: Radiolack does not transmit.", and never
asks for the microphone. A press on TX, or on the arrow beside it,
opens the **Voice** card, greyed at its defaults: where TX would
transmit, the band plan's repeater input with its shift under
Automatic, or simplex; Shift, Tone and the 1750 Hz burst, Push-to-talk
mode, Longest transmission, Transmit through, Mic level with its meter,
**Advanced** (Compression, Bass, Treble, FM deviation and VOX), and
Voice identification. Why? says why; Escape, Close or a press outside
closes the card. On a phone, a large TX sits in the bottom bar between
the step down and the menu, and the card rises from the bottom edge
([docs/design/outputs-and-transmit.md](docs/design/outputs-and-transmit.md), Part 3).

**Satellites**, the third plugin, comes in steps
([docs/design/plugins.md](docs/design/plugins.md), Satellites, the third
plugin): the next passes over the antenna and the VFO following a
satellite's Doppler, the ISS first. So far its plugin runs in the
engine, started from Decode as the others are, or at start with
`--decode satellites`, on a receiver that tunes or not: it reads no
samples. Its tab lists each listed satellite: those up first, with their
azimuth and elevation from the antenna, then the others by their next
rise, each with its pass's time and highest elevation, the downlink
that Follow takes, named by its use (Voice 145.800 NFM), and its
Doppler, and a Follow button; the line above
the table counts the satellites, those up and those without elements,
and says how old the oldest elements are, worth replacing past a week,
or that they are dated ahead of this computer's clock.
A satellite with several downlinks, such as the ISS, shows them in a
list, voice first, then the repeater, APRS, SSTV, a beacon and
telemetry, whatever their order in its file: the one you choose is the
one that Follow takes, and the interface keeps it for that satellite
with its own settings, each device its own, until you choose another.
A narrow pane leaves out the azimuth, elevation and downlink, but for
that list, on a line of its own under the satellite's. When a
pass rises within five minutes, its notice shows above the table and at
the start of the status line, each with a Follow button. The plugin
waits, saying why, without the antenna's position, without any
satellite's elements, or without SGP4; a satellite whose elements SGP4
can no longer propagate, such as one that reentered, alone leaves the
table. Its settings hold the Minimum
elevation of the passes, 5° by default, the satellites and their
orbital elements, and the antenna's position, which every map shares.

Above the table stand its views. The **sky plot** shows the selected
satellite's pass under way or its next one as seen from below, north
up and east at the right: rings at 0°, 30° and 60°, the Minimum
elevation dashed, the rise and set times at the ends of its way, and
where each satellite up stands now. The **timeline** shows the next
24 hours, a row per satellite by name and a block per pass, taller the
higher the pass, with a line at the current time and the hours every
three. The **map** is the plugin's own world map, with every map's
settings (Map settings, its buttons and keys): each satellite where it
stands, the selected one's ground track for one orbit and the circle
within which it is seen above the horizon; Map settings' Tracks keeps
its usual meaning, the way each satellite came. The selected satellite
is the one you chose, by a press on its name in the table, its pass on
the timeline, its dot in the sky plot or on the map; else the one
followed, else the table's first. Beside the spectrum, **Sky | Map**
switches the view above the timeline; in the whole window the sky plot
and the map stand side by side. On a phone, **Passes | Map** shows one
at a time: Passes holds the sky plot, the timeline and the table, and
Map the map with the selected satellite's details at its foot. Each
satellite's way across the sky and its ground track come with its
results, about 1.6 KB a second for each satellite with elements.

**Follow** moves the VFO with a satellite's Doppler: it takes the
downlink's mode, with that mode's usual filter width when the mode
changes (the width you set stays when it does not), and stands on its
frequency plus the Doppler, ten times a second. Another downlink chosen in the list while it follows
takes the VFO there at once, the offset back to zero. The chip under the frequency says the Doppler and the
offset, with Stop, the row's button reads Following, and the status
line says until when the pass lasts. While it follows, the mouse wheel,
a drag of the spectrum and the arrow keys add an offset to the Doppler,
by the tuning step, or 100 Hz in NFM and 10 Hz otherwise with the
Automatic step, up to 50 kHz either way, to correct a transmitter that
is off. A satellite whose one downlink is LRPT is not followed, its
Follow greyed: Meteor-M decodes it (below).
`python3 tools/watch_plugin.py 8080 satellites` prints the
satellites and the one followed. A channel that APRS takes on one of
the satellite's downlinks follows that downlink's
Doppler; tuning the VFO another way, by a typed frequency, a bookmark
or the band plan, ends it, and so do a scan and the pass's set, which
Radiolack searches two hours ahead, and again as that time comes for a
pass that lasts longer. It
ships the ISS's frequencies, as
ARISS gives them (voice on 145.800 MHz, the repeater, APRS on
437.825 MHz and SSTV on 437.550 MHz), and those of the FM satellites
that AMSAT reported heard in the week before the release
([docs/design/band-plan.md](docs/design/band-plan.md), The satellites'
file); your own satellites, added from any interface, remote devices
included, are saved beside them, and one that carries a shipped
satellite's catalogue number replaces it, so that a frequency that
changed is fixed before a release brings it: the settings' Add a
satellite, and each satellite's Change, open a form with its catalogue
number, name and frequencies, each with its direction, mode, use, an
uplink's CTCSS tone and APRS's uplink's path, up to eight call signs
or aliases, each with an SSID from 0 to 15 or none, checked as you save;
Remove takes one of yours away, and Restore brings a shipped one back,
each at a second press. Their orbital elements come from a file that
this computer's interfaces import by its path, under the settings' File
of elements: OMM in
JSON or XML, as CelesTrak writes them (`FORMAT=json` or `FORMAT=xml`),
or two-line elements, which cannot write the catalogue numbers above
339999; Radiolack keeps the latest elements of each satellite it lists,
with their age, and leaves out those dated more than 30 days after this
computer's clock, which the import says, as CelesTrak's status does;
elements kept that far ahead give way to the next ones. Fetching them from CelesTrak, once a day at most and for
the listed satellites alone, is an option of this computer, off by
default (the settings' Fetch them from CelesTrak once a day), which a problem report mentions without the satellites:
while it is on and the satellites' plugin runs, Radiolack asks CelesTrak
for the listed satellites' elements, at most once a day, and the
satellites message says when the latest fetch began and why it stopped
short, if it did. SGP4 (`python3-sgp4`, which
the Debian package recommends) computes the passes; without it, none
is computed, and the error names the package to install.

**SSTV**, the fourth plugin, receives the images that slow-scan
television sends, in the VFO's audio: USB or LSB on shortwave, NFM on
2 m and from the ISS, AM and SAM too
([docs/design/plugins.md](docs/design/plugins.md), SSTV, the fourth
plugin). It reads every mode that the design lists, Robot, Martin,
Scottie, PD, Wraase SC-2, Pasokon, MMSSTV's MP, MR and ML and the
black-and-white modes, by the VIS code that starts an image or, when
its start was missed, by its sync pulses, correcting the slant and, in
SSB, the tuning; its setting Mode imposes one. Started from Decode, or
at start with `--decode sstv`, it touches neither the VFO nor the
squelch. Changing its Mode, or the VFO's mode to one that carries no
image, ends the image being received, kept as incomplete; Save every
image changes nothing in it. Its journal has a line per image, its mode, how it was found
and whether it is complete, and the call sign of its FSK ID when the
station sends one after it. It keeps the latest 50 images in memory,
until it stops; its setting Save every image, off by default, saves each
image into the recordings folder as it ends, complete or not, as a PNG
file that the Record menu lists and downloads. Its tab shows the image
being received, large, its lines drawn as they come, with Live, then
the info line, its mode and how it was found, its line, the time left
and the tuning and slant corrected, and, in NFM, how long the squelch
cut the audio during the image (or "audio silent" in another mode),
whose rows read as white: open the squelch for a weak image. Audio lost
on the way, by a computer held up or a receiver that drops out, leaves
white rows too, which the line tells ("0.5 s of audio lost"); the image
goes on after it, unless eight of its lines or more were lost, whose rest
comes as another image. Then the tuning indicator, the
audio's spectrum from 1000 to 2500 Hz with the sync's 1200 Hz, black's
1500 Hz and white's 2300 Hz marked, so that a tuning by hand in SSB
puts the sync on its mark. Gallery | Journal at its foot shows the
images that ended, newest first, with their time in UTC, their mode and
"incomplete" or "Saved", or the journal. A press on an image shows it
large, where it stays while the next image comes, until Live or Latest;
Save writes it into the recordings folder, and Download gives it to the
device that shows the tab, a phone included, under the same name. In
the whole window the gallery is a grid at the right, above the journal.
On the simulated band, and
when less than 2 GiB would stay free on the folder's disk, no image is
saved, and Radiolack's output says why. `python3
tools/watch_plugin.py 8080 sstv` prints the images kept and the one
being received. Under its settings, SSTV's **Transmit** part shows Send
an image, greyed and off, with the note and Why?: an image chosen, sent
in its Mode, Robot 36 by default, with the station's call sign over it
and in its FSK ID. It would go out as TX's voice does: in the VFO's
mode, NFM, USB, LSB or AM, at the VFO's frequency plus the Voice card's
shift, one transmission at a time and within Longest transmission, and
in the log of transmissions. Radiolack does not transmit: nothing there
can be turned on ([docs/design/outputs-and-transmit.md](docs/design/outputs-and-transmit.md)).

**The ISM sensors**, the fifth plugin, decode what weather stations,
temperature and humidity probes, remote controls and doorbells, tyres
and meters send in the licence-free bands
([docs/design/plugins.md](docs/design/plugins.md), ISM sensors, the
fifth plugin), received only. It takes a channel of the span, as APRS
does, without tuning the receiver: its Frequency, the band plan's
433.920 MHz in Europe's and France's plans and 915 MHz in the Americas'
until one is typed, none in Asia-Pacific's, and its Width: Automatic at
first, 1 MHz while a meter's box is ticked and 250 kHz otherwise, as the
sensors' cheap crystals stray up to 100 kHz, or one of the two chosen,
which then stays whatever is ticked. It waits
while that channel lies outside the span. Decode's switch also offers,
under each receiver's own line, "Receiver 1, reserved", for a receiver
given to the sensors: reserved, the receiver is centred 200 kHz above
the Frequency, so that its DC line leaves the sensors' frequency, at its
lowest rate of 1 MS/s or above that keeps the channel off the span's
edges, 1.024 MS/s for 250 kHz on an RTL-SDR and 2 MS/s for 1 MHz, or
2.5 MS/s for either on an Airspy R2, the channel filtered from it as
before, and follows the Frequency, the
Width and the band plan until Release or Stop brings it back, as ADS-B's
does; `--decode ism` reserves it at start. So far it reads weather
sensors: at 433.92 MHz, by on-off keying, Oregon Scientific's THGR810,
Nexus's probes, Rubicson's, inFactory's, LaCrosse's TX141TH-Bv2, Fine
Offset's WH2 and WH1080, Ambient Weather's F007TH and Acurite's 592TXR;
at 868.3 MHz, by FSK, LaCrosse's TX29-IT and TX35DTH-IT, Bresser's
5-in-1 and 6-in-1 and Fine Offset's WH1080, for which 868.300 is typed
in Frequency; and the sensors that share their frames under other
brands. It also reads the remote controls and doorbells at 433.92 MHz:
those with a fixed code, whose PT2262 or EV1527 encoder, or a copy,
sends the same pulses, so one box, "PT2262/EV1527", reads both, the
identifier the remote's 20-bit code, the button, and the PT2262 code in
"0", "1" and "F" (Tri-state) when the frame is one; and those with a
rolling code, KeeLoq's (Microchip's HCS200 to HCS301 and their copies),
their serial number, buttons and battery alone: the encrypted part of a
rolling code is never read, kept, shown nor saved. A remote's count is
its presses, a key held counting once however long it is held. It reads the tyres'
pressure sensors (TPMS), at 433.92 MHz, or 315 MHz typed in
Frequency in the Americas: Renault's, Citroen's and Peugeot's, Ford's,
Toyota's, the PMV-107J of Toyota's in the Americas, Hyundai's of VDO,
Kia's, Schrader's EG53MA4 (Opel's, Vauxhall's and GM's) and SMD3MA4
(Subaru's), Nissan's, BMW's with Audi's pressure alert, Jeep's and
Honda's of TRW, each with its pressure, in the unit chosen in Decode's
Units, its temperature and its state as the sensor sends it, its
battery where it sends one. Jeep's sensors send Citroen's frames, only
the pressure read twice as high: tick the one that fits the car, as both
ticked show each frame twice, a sensor of each model. It reads the
water, gas, heat and electricity meters that send Wireless M-Bus, in
modes T1 and C1 at 868.95 MHz, the band plan's in Europe's and France's
plans, and S1 at 868.3 MHz: each meter's manufacturer's code, its
identifier, version and kind ("Water meter"), the mode, and from its
header, its access number, status, security mode and whether its
content is encrypted, with, for a radio adapter, the meter behind it
(Meter). An encrypted meter's content is never read, kept nor
decrypted, and no setting takes a key. A meter in the clear, in C1's
format A or B, gives every value that rtl_433 reads of it, each a column
with its unit: its volume in m³, energy in kWh or MJ, power, flows,
flow, return and external temperatures, pressure, a heat cost
allocator's units, on and operating times, humidity, its date and time,
its versions, and the stored values, the due date's (Storage 1) and the
previous months' (Volume month 1 to 12), maxima and minima among them,
and a tariff's or subunit's registers in columns of their own (Volume
tariff 1). A frame that holds only a fragment of a meter's message
shows its headers and its Fragment alone. Its line says "Water meter, T1, encrypted" or "Water meter, C1, in the
clear, 123.456 m³".
Its table has a section per family of sensors, Weather, Tyres, Meters
and Remotes, each under its heading with its own columns, in the same
order whichever sensor was heard first: the model, identifier and
channel, the values (temperature, humidity, pressure, wind, rain…), the
battery, then Frequency, Signal and Frames. Its
settings list its protocols under their family's heading, "Weather
protocols", "Tyres protocols", "Meters protocols" and "Remotes
protocols", a box each, all ticked at first but the tyres' and the
meters', under the line "They identify vehicles and homes: personal
data in many countries.": tick or untick them, saved with the receiver;
with none ticked it waits. A box changed counts each sensor's frames again.
A press on a sensor's row opens its card, its fields and its Name: type
a name and press Save or Enter, and every interface shows it in a Name
column, first; an empty name forgets it. A sensor with a channel switch
keeps its name when its battery's change gives it a new identifier, as
the name belongs to its model and channel: two sensors of one model on
one channel share it. The names stay on this computer, with its
settings, never in a journal or a problem report.
Each sensor is a row of its table, named after its model, its
identifier and its channel, "Nexus-TH 147 ch 3" or "Acurite-Tower 5120
ch A", with its temperature, in °C whatever the sensor sends, humidity
and battery, a weather station's wind, in the speed's unit chosen in
Decode's Units, its direction, its rain total, in mm, a counter that
the station keeps, and its UV index, its frequency, its level over the
noise and its frames, and leaves after an hour without a frame; its
journal has a line per frame, what it says: "-2 °C, 41 %, battery OK". Started from Decode, or at start with `--decode ism`. `python3
tools/watch_plugin.py 8080 ism` prints the sensors heard. It transmits
nothing, and shows no transmit function.

Its saved journal, Save in its tab, is in JSON lines, as rtl_433 writes
them for the programs that read sensors: one JSON object per frame, a
line each, its time first, in UTC to the millisecond, then `model`,
`id` and `channel`, its values under rtl_433's names where they exist
(`temperature_C`, `humidity`, `wind_avg_km_h`, `battery_ok`), and its
frequency in MHz (`freq`) and level over the noise in dB (`snr`), never
the name given to a sensor:
`{"time": "2026-12-14T14:30:05.123Z", "model": "Nexus-TH", "id": "147",
"channel": 3, "temperature_C": -2.0, "humidity": 41, "battery_ok": 1,
"freq": 433.921, "snr": 24.5}`. An encrypted meter's line holds
its header alone. Its **local output**, **JSON** under Local outputs in
its settings, off by default, gives the same lines on 127.0.0.1, port
8434, rtl_433's HTTP server keeping its 8433: `nc 127.0.0.1 8434` shows
them, and a bridge of your own may publish them to MQTT for a home
automation; Radiolack connects to no broker. `--output ism:json` turns
it on at start.

A sensor that no box reads can be **described** in its settings, under
"Described protocols": "Describe a protocol…" opens a card that asks how
its frames are sent and what their bits say. Its Name, the sensors'
model; its Modulation, OOK or FSK; its Coding, PWM (a short and a long
pulse), PPM (a pulse and a short or long gap), Manchester or NRZ, with
their times in µs and the gap that ends a row; whether its bits are
inverted; a Preamble, the bits after which the frame starts, or none;
the Frame's length in bits; and its Check: none, a frame then counting
once it comes twice, the sum or XOR of its bytes, or a CRC-8 or CRC-16
with its Polynomial and Initial value, on its last byte or two, a byte
of the frame at least before it. Then a
row per field, "Add a field" adding one and its close button removing
it: its Name, in lower case, its First bit and Bits, Signed, a Scale and an Offset that
turn the number read into its value, its Unit, which the table and
Decode's Units show, and its Role: a Value, the sensor's Identifier or
Channel, or its Latitude or Longitude, which go together. Save checks
the card, then the decoder, which says why it refuses one, the card
keeping what was typed; once saved, the protocol has a box, ticked to
read it, and its Edit, whose Remove, pressed twice, removes it. Twenty
at most, saved with the receiver, from any interface, an iPhone's
included. A described sensor's frames show in a Described section of
the table, a row per model, identifier and channel, with a line in the
journal and the JSON. A description is data alone, never run. Once a
sensor gives its position, a described one whose fields hold a Latitude
and a Longitude, ISM's **map** shows beside its table, each such sensor
a dot, with Map settings as the other maps; until then, its tab shows
the table and the journal alone. A press on a sensor's row then selects
it on the map, centred, and opens its card with its Name; on an iPhone
the card rises over the table, and Map shows the sensor selected.

**AIS**, the sixth plugin, decodes what ships, base stations, aids to
navigation and SAR aircraft broadcast on AIS 1 and AIS 2, 161.975 and
162.025 MHz ([docs/design/plugins.md](docs/design/plugins.md), AIS, the
sixth plugin), received only. It takes a channel of the span, as APRS
does, without tuning the receiver: 80 kHz wide at its Frequency, the
band plan's 162.000 MHz between the two channels until one is typed,
both channels read at once. It waits while that channel lies outside
the span. Decode's switch also offers "Receiver 1, reserved", for a
receiver given to the ships: reserved, the receiver is centred 256 kHz
above the Frequency, at its lowest rate of 1 MS/s or above, 1.024 MS/s
on an RTL-SDR, 2.5 MS/s on an Airspy R2, so that neither its DC nor its image of one AIS channel
falls on the other, the channel filtered from it as before, and follows the Frequency and the band plan until Release or
Stop brings it back, as the ISM sensors' does; `--decode ais` reserves
it at start. Each station is an entity, keyed by its MMSI, with what its
messages give: a ship's position, speed, course, heading, rate of turn
and navigation status, its name, call sign, IMO number, type, length,
beam, draught, destination and ETA, class A or B, an auxiliary craft its
mothership's MMSI instead of a size; a ship that sends "position not
available" leaves the map until it gives one again; a base station's
time; an aid to navigation's type, name, and whether it is virtual or
off its position; a SAR aircraft's altitude; the channel and the
signal level of its latest message and the messages heard; it leaves
after 30 minutes without a message, and the 5,000 stations heard most
recently are kept at most. A meteorological and hydrographic
station, which a base station or an aid to navigation sends for (message
8, IMO SN.1/Circ.289's), is an entity of its own, keyed by its sender
and position: the time of its data, its wind, gusts and their
directions, air temperature, relative humidity, dew point, pressure and
its tendency, visibility, water level and its trend, currents at three
depths, waves, swell, sea state, water temperature, precipitation,
salinity and ice, whichever it sends; one without a position gives its
journal line alone. The other broadcasts of IMO SN.1/Circ.289 that it
reads: a ship's extended static and voyage data joins the ship (air
draught, last, next and second ports of call, SOLAS equipment working
and out of order, ice class, power, VHF working channel, Lloyd's ship
type, gross tonnage, loading, bunkers and persons on board); each
target that a VTS centre places is an entity of its own under VTS
targets, drawn hollow; a traffic signal station, with its signal, the
next one and when it changes, is one under Traffic signals; a ship's
weather observation is one under Weather beside the ship, WMO's coded
values shown as their codes; a text description goes to the journal.
An area notice, such as a warning of divers down or an area to avoid,
is an entity under Area notices with its start, duration and text,
drawn on the map as its circles, rectangles, sectors, lines and
polygons; a route, recommended or planned, is one under Routes, drawn
as the line of its waypoints; a cancellation removes either at once,
and 100 at most are kept. Each site of an environmental sensor message
is a weather station of its own, with its name, wind, water level,
currents, sea state, salinity, weather and air gap. Selecting an area
notice or a route, from its row or by a press on its mark, draws its
shapes in the selection's colour.
It also reads the older international broadcasts: a broadcast text goes
to the journal; the older meteorological and hydrographic format joins
the same weather station as the current one; the older VTS targets are
read as the current ones; and a ship's dangerous cargo broadcast shows
on its row as raw codes (report, class, category, identifier and
quantity), uninterpreted, since no public table describes it.
On rivers and canals it reads Inland AIS (CESNI's ES-RIS): a vessel's
inland data (ENI, inland type, blue cones, loading, persons on board)
on its row; each water gauge, under Weather, and each bridge clearance
and signal station, with its lights, under Traffic signals, as rows
that the map does not place, since these messages give a place on the
waterway rather than a position; an older signal station on the map;
a geographic notice drawn on the map as an area notice is; a convoy's
formation code and barges, by ENI and load, on the vessel's row; and a
waterway text, a weather warning or a control message in the journal.
It also reads regional broadcasts: on the Saint Lawrence Seaway, each
weather, wind, water level and water flow station under Weather, on the
map, and each lock under Traffic signals with its lockage order, the
vessels' lock times and the messages' version going to the journal; in
the United Kingdom and Ireland, an aid to navigation's monitoring data
(its supply voltage, its RACON's, light's and health's states, its
digital inputs and whether it is off position) on its row; a few
countries' broadcast texts in the journal; the United States Coast
Guard's geographic notices, drawn on the map as Inland AIS's are, its
environmental sensor sites as weather stations, each waterway's lock,
gate, bridge or narrows under Traffic signals with the vessels waiting
there, each lock's status (its state, stoppage, queues, waits and
pools) as a row that the map does not place, and its linked texts in
the journal; and Denmark's intended routes, drawn as routes. A US
Coast Guard message of a version other than its document's says so in
the journal ("version 1, not read") and is left unread.
Another binary broadcast names its DAC and FI there. Its table has a
section per family, Vessels, Base stations, Aids to navigation, SAR
aircraft, Weather, VTS targets, Traffic signals, Area notices and
Routes, a ship's sizes and
the water level in metres whatever the units chosen, and a press on a row opens
the station's card, where Name gives it a name of yours, kept for its
MMSI, which the table and the map show in place of the name that the
vessel sends; its card keeps that one as Broadcast name, and an empty
Name gives it back. Its journal has a line per message, its
MMSI, its channel and what it says: "200000101, AIS 1: Position report,
Under way using engine, -30.50000, -120.25000, 12.3 kt, course 45°,
heading 46°"; an addressed message names its addressee alone, its
content never shown. Its map draws each station with a silhouette of
its type, turned to its heading, else its course, a dot without either:
a cargo ship, a tanker with a rounded bow, a passenger ship, a fishing
vessel with its outriggers, a pleasure craft, a sailing vessel with its
boom, a tug or service vessel, a high-speed craft, a hull for a vessel
of no known type yet, a diamond for an aid to navigation, hollow when
virtual, a mast for a base station, a light aircraft for SAR, a
cloud for a weather station and a signal on its post for a traffic
signal station; each type has its colour too, never the
only sign of it.
Started from Decode or its suggestion, or at start with `--decode ais`. `python3
tools/watch_plugin.py 8080 ais` prints the stations heard. It transmits
nothing, and shows no transmit function.

Its saved journal, Save in its tab, holds every frame received as the
`!AIVDM` sentences that AIS programs read (gpsd, OpenCPN, pyais,
AIS-catcher), each led by NMEA 4.10's tag block of its time, in whole
seconds of Unix time, in a `.nmea` file:
``\c:1797345000*53\!AIVDM,1,1,,A,12vg2I@01soIRPQfS3`3Jjht018l,0*34``; an
addressed message's sentences stay as received there, as AIS programs
read them. Its **local outputs**, under Local outputs in its settings,
off by default, listen on 127.0.0.1 alone and discard what their
clients send: **NMEA**, the bare sentences on port 10110, as NMEA over
IP gives them, which OpenCPN reads as a network connection (TCP,
127.0.0.1, 10110); and **JSON**, a line per message, its time first,
then `type`, `mmsi` and `channel`, its fields under gpsd's names where
they exist (`lat`, `lon`, `speed`, `course`, `heading`, `shipname`,
`callsign`, `shiptype`), Radiolack's keys otherwise, and its level in
dBFS, on port 8435, never the name given to a station:
`{"time": "2026-12-15T14:30:05.123Z", "type": 1, "mmsi": 200000101,
"channel": "A", "class": "A", "status_text": "Under way using engine",
"turn": 0.0, "speed": 12.3, "lat": -30.5, "lon": -120.25, "course": 87.5,
"heading": 88, "level_dbfs": -42.1}`. `--output ais:nmea` and `--output ais:json` turn
them on at start. Radiolack feeds no online service.

**Pagers**, the seventh plugin, decodes POCSAG, the pages that pagers
receive, at 512, 1200 and 2400 bauds at once, and FLEX, at 1600 and
3200 bit/s in 2-FSK and 3200 and 6400 bit/s in 4-FSK, all of them at
once, in either polarity, without a setting
([docs/design/plugins.md](docs/design/plugins.md), Pagers, the seventh
plugin, and FLEX in Pagers), received only. Pages are private correspondence: Decode lists
Pagers under its own heading, Private correspondence, with the line
"Intercepting, using or disclosing private correspondence is an
offence in many countries.", which its settings repeat; it is never
suggested. It takes a channel of the span, 17 kHz wide, as its
**Listen** setting chooses: **The VFO**, the default, the channel at
the VFO's frequency, which it follows as the VFO moves, whatever the
VFO's mode, so that you hear the channel while it decodes, waiting
while the channel lies outside the span; or **Its channel**, at the
Frequency in its settings, waiting while none is set or the channel
lies outside the span. The channel's filter keeps out a voice channel
12.5 kHz away, and the pages come with the VFO or the Frequency within
3.5 kHz of the carrier. The band plan gives the Frequency until you
type one: 439.9875 MHz, the amateur paging frequency that IARU Region
1's plan names as a national usage, in Europe's and France's plans,
and 152.240 MHz, the lowest of the FCC's paging channels, in the
Americas'; Asia-Pacific's names none. Decode's switch also offers "Receiver
1, reserved": the receiver centred 256 kHz above the Frequency, at its
lowest rate of 1 MS/s or above, 1.024 MS/s on an RTL-SDR, 2.5 MS/s on
an Airspy R2, so that neither its DC nor its image falls on the channel,
until Release or
Stop brings it back, as AIS's does; `--decode pagers` reserves it at
start, with the Frequency saved. Reserved, it decodes its channel:
Listen goes to Its channel, and The VFO waits for the Release. Its tab
shows **Messages | Addresses**, one at a time, Messages first: each
page a line, its protocol and rate, "1000003, POCSAG 1200, function
3, alphanumeric: TEST PAGE", or "tone only" for a page without a
message, the latest first; a FLEX message, its fragments put back
together, shows its capcodes, its protocol and its mode, "1200001,
FLEX 1600/2, alphanumeric: TEST", without a function, a group's
message one line naming each capcode, a short message's three digits
as numeric and a binary message's words in hexadecimal, a line for each
of its fragments. A page shows only once whole: one cut short by
samples that the receiver lost, or by the VFO moved further than 1 kHz,
to another channel, is left out, and a setting changed meanwhile cuts
none. So is a FLEX message, alphanumeric or numeric, whose own check
fails: a line under the tab's head counts them once there is one,
"FLEX: 3 of 44 messages dropped, their check failed", whatever Only
these addresses keeps, in amber beyond half. Nearly all of them dropped
on a clear signal would mean that Radiolack misreads that network's
checks: please report it. FLEX's long addresses, of two words, and its
network and information service addresses are not decoded: their
messages do not show, nor does anything say or count that they came, so
that a busy FLEX channel may show few messages, or none.
A POCSAG page without a message shows only when its address came
without an error, as nothing else confirms it.
Addresses lists each address that receives a page, from 0 to 2097151,
and each FLEX capcode, apart from a POCSAG address of the same number:
its latest page's message, cut to the place that the other columns
leave, its **Protocol**, "POCSAG 1200" or "FLEX 3200/4", function, type
and count of pages since the decoder started, kept through a change of
its settings, and when it was last seen; it leaves after an hour without
one. A press on an address's
row opens its card, which shows the message whole and whose **Name** replaces its number in the first
column, in every interface, as the ISM sensors' names do; a name stays
on this computer and never goes into a saved journal or an output. **Read messages as**, Automatic by default, reads a
message as numeric or alphanumeric: Automatic keeps the reading whose
characters make text, digits, spaces, hyphens and a leading U for numeric,
printable characters for alphanumeric, and where both or neither do,
the function, 0 for numeric, any other for alphanumeric; Numeric or
Alphanumeric imposes one. A control character shows by its name, such
as `<CR>` or `<LF>`. **Only these addresses**, empty for every address,
keeps the addresses and ranges listed, separated by commas, such as
`1000003, 1000010-1000020`, POCSAG's addresses and FLEX's capcodes
alike: a page to another address is dropped where it is decoded, a
group's FLEX message kept for its capcodes listed alone, and shows nowhere, neither in a saved journal nor in an
output. Set while pages show, it also takes those to the other
addresses off the screen, with their counts, in every interface; one
widened or emptied takes nothing away and brings nothing back. What a
saved journal's file already holds stays there. **Save**, under Messages, saves the pages into the recordings
folder as multimon-ng's lines, each led by its time in UTC,
`2026-12-17_14-30-00Z_pagers.txt`, so that pager programs such as
PagerMon and BOSWatch read them once the time is cut:
`POCSAG1200: Address: 1000003  Function: 3  Alpha:   TEST PAGE`,
`Numeric:` for a numeric message, and nothing after the function for a
tone-only page; a FLEX message as multimon-ng writes it by default,
with its own time in UTC, mode, fragment flag, always `K` as the
message comes whole, phase, cycle and frame:
`FLEX|2026-12-17 14:30:05|1600/2/K/A|00.005|001200001|ALN|TEST`, a
group's capcodes one after another, and
`FLEX: 2026-12-17 14:30:05 1600/2/A 00.005 [001200002] NUM 0123` for
a numeric message, `TON` for a short message or a tone, `UNK` for a
binary one. Its **Local outputs**, off by default, on 127.0.0.1
alone while it runs, discarding what clients send: **multimon-ng**,
the same lines without the time, on port 8437, as pager programs read
multimon-ng's output (`nc 127.0.0.1 8437 | your-program`); and
**JSON**, an object a line, on port 8436:
`{"time": "2026-12-17T14:30:05.123Z", "protocol": "POCSAG", "rate":
1200, "address": 1000003, "function": 3, "type": "alphanumeric",
"message": "TEST PAGE"}`, or for FLEX `{"time": …, "protocol": "FLEX",
"mode": "1600/2", "phase": "A", "cycle": 0, "frame": 5, "capcodes":
[1200001], "type": "alphanumeric", "message": "TEST"}`. Neither ever holds the names given to the
addresses. `--output pagers:multimonng` and `--output pagers:json`
turn them on at start. The plugin logs neither an address nor a
message, and decrypts nothing. `python3 tools/watch_plugin.py 8080
pagers` prints the addresses paged.

Below Pagers' settings, their **Transmit** part shows **Send a page**,
greyed and off, with the note and Why?: a page that you write, numeric
or alphanumeric, to an address, on the amateur paging frequency that
the band plan names, 439.9875 MHz in Europe's and France's plans, or
one typed within your licence's bands, followed by an identification
page to the same address that carries your call sign. Never through
DAPNET, and never outside the amateur bands. Radiolack does not
transmit: nothing there can be turned on
([docs/design/outputs-and-transmit.md](docs/design/outputs-and-transmit.md)).

Below the satellites' settings, their **Transmit** part shows the APRS
uplink, greyed and off, with the note and Why?: APRS's beacon, messages
and KISS programs' frames sent through the satellite followed, at its
APRS uplink's frequency corrected for the Doppler, with the path that
its operators give (`ARISS` for the ISS); digipeating stays on the
ground. Radiolack does not transmit: nothing there can be turned on
([docs/design/outputs-and-transmit.md](docs/design/outputs-and-transmit.md)).

**Meteor-M**, the eighth plugin, decodes the images that the Meteor-M
weather satellites, N2-3 and N2-4, send in LRPT on 137 MHz
([docs/design/plugins.md](docs/design/plugins.md), Meteor-M, the eighth
plugin). It takes a channel 140 kHz wide at its **Downlink**, 137.900 MHz
or 137.100 MHz, from the span or from the receiver reserved for a pass,
centred 256 kHz above it at its lowest rate of 1 MS/s or above,
1.024 MS/s on an RTL-SDR: a pass that the schedule gives
it (below), or a pass under way, which Start… reserves the receiver for
until its set, the channel following the satellite's Doppler.
`--decode meteor` starts it holding no receiver, waiting for the passes
that the schedule gives. While a satellite of the satellites' list that
sends LRPT on that Downlink is above the horizon, by its orbital
elements and the antenna's position, which the satellites' settings
hold, it writes the channel to a file of its own in Radiolack's cache
folder, about 1.2 MB a second, deleted once decoded whatever ends it,
with silence in the place of any samples that a busy computer loses, so
that the image lacks no more than these, and shows whether a signal is
locked and its level every 5 seconds. At
the set, the receiver given back or not, it decodes the pass in a thread
of its own, about half the pass's length on one core and some 350 MB of
memory for a pass of 12 minutes, showing its progress; a pass that comes
meanwhile is recorded, then decoded in turn.
A pass whose receiver leaves earlier, given back or unplugged, is decoded
at its set from what was recorded. Between passes it waits,
naming the next rise in UTC. Of two satellites up at once, it records
the one whose pass holds the receiver, or, from the span, keeps to the
first that rose until its set. Its **Rate**, Automatic, 72k or 80k,
is the satellite's: Automatic reads the 30 s of the pass where its
signal shows the most.
Each pass decoded is one image of several views: its colour composite,
chosen by itself from the channels sent, natural colour (red from
channel 3, green from 2, blue from 1, or 2, 2 and 1 without channel 3)
by day and the thermal infrared, inverted, the coldest clouds brightest,
by night, and each channel in grey, each stretched from its own levels.
Its journal has a line at each rise, each set and each pass decoded,
with its rate, channels and lines lost, or why it could not be decoded,
as without enough memory. It keeps the latest passes in memory until
it stops, 20 at most and 256 MB of images, which four or five passes of
12 minutes fill; **Save every pass**,
on by default, saves each pass as it is decoded into the recordings
folder, a PNG file per view, named after its start, the satellite and
the view (`2026-12-19_09-12-00Z_meteor_n24-colour.png`,
`…_n24-ch1.png`); a pass that gives no image saves nothing. **Keep the
pass's I/Q**, off by default, also records the pass's channel into the
recordings folder, from its rise to its set, as Save I/Q does, about
1.2 MB a second; ticked or unticked during a pass, it starts or stops
there. Decode's **On a recording…** decodes an I/Q recording
of the folder that holds the Downlink: its images come once the
recording is read whole and decoded, minutes later, of its first 20
minutes alone, as its tab and its journal then say. Its tab shows the
pass chosen in **Passes**, else what the plugin does, else the latest
pass, large, with its satellite, time, its day when it is not today's,
and view, Save, with why it could not be saved, and Download, and
its views under it: **Colour** or **Infrared**, and each channel's
number. Download gives the view shown under the name that Save writes.
The gallery shows small images, and only the pass shown large comes
whole, some 20 MB for one of 12 minutes: on a slow link, it takes a
minute or so while the sound goes on, and stops when you close the tab or
choose another pass.
A pass is placed on the Earth from its lines' times, which the satellite
sends, its orbital elements and the scan of its imager, 54° each side of
its track: a pass that goes north is turned half a turn, north up, and
the coastlines and borders of the offline map are drawn over it in
amber while **Borders**, beside its views, is pressed, as the setting
**Coastlines and borders**, on by default, has it at first. The saved
composite has the lines drawn in while that setting is on; the channels
are saved without them. A pass whose satellite, elements or times are
not known is shown as it came, its info line saying why it is not
placed; a pass decoded from a recording is placed when its satellite is
in the list with its elements, the highest above the antenna where the
recording's signal shows the most. Orbital elements more than 7 days
from the pass place it roughly, and the info line says how many days;
beyond 21 days, they do not place it: import elements of its days. The lines may stand a few kilometres off: the
satellites' small offsets of time and attitude are not yet measured.
**Image | Map**, at the top of the tab, shows a placed pass's composite
laid on the plugin's map over its background, warped by where its
pixels lie, with its ground track, dashed, and the antenna; the view
fits the pass as another one shows, and Map settings gives the map its
own background, range rings and dimming, as every plugin's map. Over
the whole window, the map stands beside the image, over the passes and
the journal.
The line under it gives the pass's highest elevation, rate, channels,
lines and the share lost; during a pass, the lock, the signal, the
elevation and the time recorded; while it decodes, its progress; while
it waits, the next pass. **Passes**, at the foot, begins with the pass
being recorded or decoded, or the next one, then the passes decoded,
newest first; **Journal** beside it.
`python3 tools/watch_plugin.py 8080 meteor` prints
the passes kept and the one being recorded or decoded. Received only:
no transmit function.

**FT8, FT4 and WSPR**, the ninth plugin, decodes the amateur stations'
FT8 messages, every 15 s of UTC, their FT4 messages, every 7.5 s, and
the WSPR beacons' spots, every even minute
([docs/design/plugins.md](docs/design/plugins.md), FT8 and WSPR, the
ninth plugin, and FT4's spike). **Listen** chooses where: **Its
channels**, by default, the dial frequencies that the band plan names
for FT8, FT4 and WSPR within the span, a channel each from the dial to 3 kHz above it, as a
USB receiver hears it, six at most, the lowest first, without tuning
the receiver; or **The VFO**, the VFO's frequency taken as a dial,
whatever its mode. The band plans name the conventional dial
frequencies of FT8 and WSPR from 160 m to 6 m, the same in every
region, such as 14.074 MHz for FT8 and 14.0956 MHz for WSPR on 20 m,
and FT4's from 80 m to 2 m, such as 14.080 MHz on 20 m; on the
bands that they do not name, such as 60 m, tune the VFO to the dial
frequency and choose The VFO, whose slot under way goes on as the VFO
moves by up to 50 Hz at once, as Follow moves it with a satellite's
Doppler. While one of them lies within the span,
**Decode FT8, FT4 and WSPR** follows the chips under the frequency: a
press starts it on its channels, every mode ticked. **FT8**, **FT4**
and **WSPR**, all ticked by default, say which modes it decodes. Each slot is decoded once it has been heard whole, in
a thread of its own, so that its messages come a second or two after
its end; one whose signals were over when its audio stopped, at a
recording's end or as the receiver hops to another band, is decoded too.
Each message gives a line in its journal, FT8's and FT4's as
WSJT-X writes its band activity (`120430 -12  0.4 1234 ~  CQ Q1ABC
HM73`: the slot's time in UTC, the signal-to-noise ratio in 2,500 Hz,
the time offset in seconds, the audio frequency, `~` for FT8 or `+` for
FT4, and the message), WSPR's as
wsprd writes its spots (`1204 -24  0.7  14.097138  -1  Q7WS HJ40 37`:
the frequency on the air in MHz, the drift in Hz, then the call sign,
locator and power in dBm), and each station that sent one an entity
of its table, by its call sign, every mode together, kept an hour:
its mode, band, or its dial outside every band, latest message and
level, a beacon's power, its count of decodes and, once a message
carries its locator, the locator, with its distance and bearing from
the antenna's position, which the map's settings hold. Its tab shows
the map first, with Stations | Journal under it: each station placed
at its square's centre, FT8's as a dot, FT4's as a square and WSPR's as
a diamond, in its
band's colour, which the legend at the map's top left names, with the
great circle from the antenna to it; over the whole window, the map at
the left and the list at the right; on a phone, Map | Stations |
Journal, one at a time. A line under its head shows each mode's slot
of UTC under way, FT4's to the half second (**FT4 12:04:52.5**), how
far it went and the seconds left, then the
clock: the time offset is where the signals start against the slot by
this computer's clock, and once three stations have been heard over the
latest two minutes, the median of each one's latest offset moves the
next slots, so that a clock up to 2.5 s off still decodes FT8 and WSPR,
and one up to 1.25 s off FT4. The line says it (**Clock +0.4 s on 12
stations**), in amber beyond 2 s with **set the computer's time**, as
Radiolack never sets the clock. With a clock further off nothing is
decoded, and nothing tells how far it is: once the tab has shown no
message for five minutes, its line says that the band is quiet or the
clock that far off.
A computer held up for a moment, or
samples lost while it falls behind, cost messages of the slots under way
at most: the next ones stay in step. While none of its frequencies lies
within the span, the line says to tune to one or to Listen to the VFO.
Six frequencies at most are decoded at once: where the span holds more,
as 160, 80 and 40 m at 6 MS/s, the tab names those decoded and says to
untick a mode for the others.
A message from a hashed call sign not yet heard in full, or known by a
short hash that other stations share, free text and
telemetry give no station; a message that no station sends, such as a CQ
with a report, is a false decode, left out. Some messages are not read,
and leave neither a line nor a station: in FT8 and FT4, the exchanges of
Field Day, of the RTTY Roundup and of the European VHF contests, and
DXpedition mode's messages to two stations at once, so that a station
heard only through them, which WSJT-X would show, does not appear; and
in WSPR, the message that gives a call sign with a prefix or a suffix.
Such a beacon's other message, which carries its locator, then shows as
`<...>` with the locator and power, and gives no station. `--decode ft8` starts it on its channels.
`python3 tools/watch_plugin.py 8080 ft8` prints the stations heard.
**Save**, under its journal, saves its messages into the recordings
folder in two files, as WSJT-X keeps them, each made at its first
message: FT8's and FT4's together as WSJT-X's `ALL.TXT`,
`2026-12-21_14-30-00Z_ft8-ft8.txt`, a line each,
`261221_143015    14.074 Rx FT8    -12  0.4 1234 CQ Q1ABC HM73` (the
slot's start in UTC, the dial in MHz, the mode, FT8 or FT4, the signal-to-noise
ratio, the time offset, the audio frequency and the message), and
WSPR's as wsprd's `ALL_WSPR.TXT`, `2026-12-21_14-30-00Z_ft8-wspr.txt`,
`261221 1432 -24  0.70  14.0971380  Q7WS HJ40 37           -1` (the
even minute, the signal-to-noise ratio, the time offset, the frequency
on the air in MHz, the message and the drift), the figures that wsprd
adds after the drift, its decoder's own, left out; programs that read
WSJT-X's files read them. Its **Local output** JSON, off by default, on
127.0.0.1 alone while it runs, discarding what clients send, gives an
object a line on port 8438, with the fields that WSJT-X's network
messages name: `{"time": "2026-12-21T14:30:15.000Z", "mode": "FT8",
"dial_hz": 14074000, "snr": -12, "delta_time_s": 0.4,
"delta_frequency_hz": 1234, "message": "CQ Q1ABC HM73"}`, and for WSPR
`frequency_hz`, `drift_hz`, `callsign`, `grid` and `power_dbm` in
place of the last two. `--output ft8:json` turns it on at start. Its
**Local output** WSJT-X (UDP), off by default, sends the messages as
WSJT-X itself sends them on its network, to port 2237 of 127.0.0.1,
where GridTracker, JTAlert and other programs written for WSJT-X
listen: in each such program, choose WSJT-X's UDP server on 127.0.0.1
and that port (the settings say "Sends to 127.0.0.1:2237" while FT8,
FT4 and WSPR runs). Each mode comes as a WSJT-X of its own, `Radiolack
FT8`, `Radiolack FT4` and `Radiolack WSPR`, a receiver without a call sign that never
transmits; a message decoded from a recording comes marked off air.
Radiolack sends to this computer alone, never to another address, and
what it sends while no program listens is lost, without a word; one
opened since shows the messages that come from 15 s later at most. What those
programs send back to have WSJT-X answer a station, stop transmitting
or send a free text is refused and counted beside the settings, its
content neither kept nor logged; the rest is ignored. `--output
ft8:wsjtx` turns it on at start. **Follow WSPR's band hopping**, off
by default, under **Band hopping**, moves a receiver reserved for it
every two minutes as WSPR's coordinated schedule does, the band of each
two minutes of UTC from the minute: 160 m at minutes 0 and 20 of each
hour, then 80 m, 60 m, 40 m, 30 m, 20 m, 17 m, 15 m, 12 m and 10 m, two
minutes each, as WSJT-X follows it, among the bands ticked below it, all
by default. Start it with the receiver reserved (**This receiver,
reserved** in its Start choices, refused while the box is off): the
receiver is tuned 100 kHz below the band's WSPR dial, at 1.024 MS/s or
the lowest rate it takes above, its band's FT8, FT4 and WSPR channels
decoded, and it moves 3.5 s before each even minute, after the WSPR
slot that ends and before the slots that begin, so that FT8's and FT4's
last slots of the two minutes are lost at each move and no slot is decoded half on
one band and half on another. A band unticked, or 60 m, which the band
plans leave out, keeps the receiver on the band before; so does a band
that the receiver cannot reach, such as shortwave on a receiver without
direct sampling, whose boxes are best unticked: a start during one of
their two minutes is refused, saying why. The line under the tab's head says where it is and
where it goes next (**Hopping: 40 m, 20 m at 12:10**), with a band
skipped in amber and why; while the box is on and the receiver is not
reserved for it, the line says so, as the box then moves nothing.
Changing the boxes moves the receiver at once when the band in use
changes. While the receiver is reserved, unticking the hopping or the
last band ticked is refused: release the receiver first. Releasing the
receiver, or stopping the decoder, brings it
back where the reservation found it; a scheduled satellite pass that
takes the receiver stops the hopping until its end, the receiver then
going to the band of that time, and no scan or calibration starts while
the receiver is reserved. `--decode ft8` reserves the receiver when the
saved settings follow the band hopping. Its transmit functions show
greyed under Transmit in its settings, as Radiolack does not transmit.
**QSO**: FT8's or FT4's six standard messages from the station's call
sign and locator, the CQ, the answer, the report, R and the report,
RR73 and 73, a **Call CQ** in its **Mode**, FT8 by default, or FT4, or
a **Reply** on a CQ in its journal, FT8's or FT4's, which answers in
the CQ's mode, shows on each CQ from a standard call sign and opens why
transmission is off, then **Auto Seq** to the 73, its audio frequency,
1500 Hz, its slots, even, of 15 s in FT8 and 7.5 s in FT4, and **Stop
after**, 6 minutes. **WSPR beacon**: the
station's call sign and locator with the power announced, 0 dBm, a
figure of the message that sets no transmitter, on a **Share of slots**
of 20%, 25% at most, drawn as WSJT-X draws them and never two in a row,
at 1500 Hz within WSPR's 200 Hz, and **On the hopping bands**, off,
which keeps it to the band that WSPR's band hopping gives.

**LoRa**, the tenth plugin, decodes the frames that LoRa's chirps carry
([docs/design/plugins.md](docs/design/plugins.md), LoRa), with a decoder
of Radiolack's own, ported from the free gr-lora_sdr; LoRa itself is
patented by Semtech. It listens to LoRa APRS's
frequencies of the band plan at once, at 125 kHz and every spreading
factor from 7 to 12: 433.775 MHz, 433.900 MHz, from gateways, and
439.9125 MHz, a national use, in Europe's and France's plans, 433.775
MHz alone in the others. **Decode LoRa**, under the frequency, starts it
while one of them fits in the span. Beside them, one **free channel**,
off until its **Frequency** is typed in its settings, has its
**Bandwidth**, 62.5, 125, 250 or 500 kHz, and its **Spreading factor**,
7 to 12, which must be the senders'. A channel must lie within the span,
whole. In **Decode**, its switch offers the span as it is or the receiver
reserved for it, tuned to the channels of its **Band**: **Automatic**, LoRa
APRS's while it is ticked, otherwise the free channel's, Meshtastic's or
LoRaWAN's, or one of the bands where the band plan in use names LoRa, 433,
440 or 868 MHz in France's. The receiver comes back at **Release**; where it takes no
rate wide enough for them all, the tab says how many lie beyond its
span. Six channels at most are decoded at once, to take under half a
core of the laptop that measured them: LoRa APRS's count for one,
LoRaWAN's for 1.3, Meshtastic's for two, and the free one for one, or two
at 500 kHz. The first within the span are kept, LoRa APRS's,
then the free one, Meshtastic's and LoRaWAN's, one that no longer fits
left out alone: four of LoRaWAN's, or three of Meshtastic's. Around
868 MHz, with **Meshtastic** and **LoRaWAN** both ticked, 869.525,
868.100, 868.300 and 868.500 MHz are decoded, all that France's plan
names there; Europe's adds 868.900 and 869.100 MHz, which are left out.
The tab says so, in amber: "4 of the 6 channels in the span are
decoded", which they are, and the sample rate that the others need where
the receiver gives less ("1 needs 500 kS/s"). A receiver reserved for LoRa is tuned for the channels that it
decodes, which come first. **LoRa APRS**, ticked by default,
reads its packets as the APRS plugin does, without starting it: a
station, object or item an entity of its table and of its map, kept an
hour, with the frequency, spreading factor, bandwidth, coding rate, SNR
and level it was last heard with. Any other frame shows raw under
**Other**, an entity for each sync word heard at those settings, with
its frames counted, and a line per frame in the journal, its bytes in
hexadecimal; frames of LoRaWAN and of Meshtastic, while they are not
ticked, show so on the free channel alone, not read. A frame whose CRC
fails is left out; one that carries none may hold wrong bytes, and its
line ends with "(no CRC)". A sender is heard while its error and the
receiver's stay together under 13% of the channel's bandwidth: at
125 kHz, about 36 ppm at 433 MHz and 18 ppm at 868 MHz. Beyond, nothing
shows and the tab does not say why: where LoRa hears nothing, set the
receiver's frequency correction first ([Calibration](#calibration)).

Under **Private correspondence**, off at first and beside a line on the
law, **Meshtastic** adds its default preset's frequencies, 433.875 and
869.525 MHz in Europe's and France's plans, 906.875 and 903.875 MHz in
the Americas', eight in Asia-Pacific's, one per country or so, and shows
its nodes by their number, with their hops and their channel's hash,
"encrypted". **Its default channel, whose key is public** reads the
packets of the channel that every Meshtastic device starts on: texts,
names, positions, battery and weather. A packet of another channel, or a
direct message, stays encrypted; Radiolack never guesses a key. A packet
that other nodes repeat shows once in the journal, its frames counted.
Many nodes round their position before they send it, to a cell a few
kilometres wide, and send its middle: such a node's mark is hollow, its
card and its journal's lines say how far it may be, "within 1.9 NM" for
instance, in the unit of distance chosen in Decode, and the map draws the
cell of the node selected. A position rounded by less than 100 m shows as
an exact one. A packet that came through the internet, sent again by a
gateway, says "via the internet": the position that it gives shows in the
journal alone, and never places nor moves a node on the map, as your
antenna did not hear it. A node of which every packet came so says it in
the table too, until your antenna hears it.

**LoRaWAN** adds the channels of the networks of connected objects: the
default ones, such as 868.1, 868.3 and 868.5 MHz in Europe, and the
uplink channels of the Americas', Australia's and China's plans, those
that a public network uses first. A device
shows by its address, with its frames' counter, port and size,
"encrypted"; the network's answers show too, and a request to join gives
the device's identifiers. The frequencies that a network adds, and its
channels of 500 kHz, go through the free channel, which reads LoRaWAN too
while it is ticked. A private network's frames, sent with LoRa APRS's sync
word, 0x12, show raw under Other, even with their device's keys typed.

Under **Keys**, **Add a key…** takes the keys of your own channels and
devices. **Meshtastic**: a channel's name and key, both as its
application shows them; with **Meshtastic** ticked, its packets are read
as the default channel's are. **LoRaWAN**: a name of your choice, the
device's address and its two session keys, **NwkSKey** and **AppSKey**,
as the network's console shows them, most significant byte first; with
**LoRaWAN** ticked, the device shows under that name, and its content in
hexadecimal, and as text where it is one. Or, under **AppKey**, its
**DevEUI** and its **AppKey**: Radiolack reads the device from the next
time that it joins its network, once it has heard its request and the
network's answer, a few seconds later, and keeps the session's keys until
the device joins again, or until you remove the AppKey or type it again. A
device may go months without joining: switch it off and on. In the
Americas', Australia's and China's plans the answer comes on other
frequencies, most often beyond the receiver's span: type the session keys
there. In the line of a device read, "counter back from 57" says that its
frames' counter, which only goes up, went down: someone sent an old frame
again, or the device started again. Once saved, a key is never shown again:
its name alone stays, to replace or remove it. If the connection is lost
before Radiolack answers **Save**, the form stays open and asks you to press
it again. In an ordinary browser, its password manager may offer to keep the
key: decline it. Radiolack's own window has none. Keys are typed on the
computer that runs Radiolack alone, 50 at most;
paired devices see their names, and what they decrypt. They stay in a
file that only you can read ([Settings and bookmarks](#settings-and-bookmarks)), as they are: whoever
can read your files can read them.

LoRa's tab names the channels it decodes under its head; once a station
gives its position, its map stands over **Stations | Journal**, each
format in its colour, named in the map's corner. The table keeps the
same columns for every format, a heading before each: the name, what it
is, its frequency, spreading factor and SNR, the latest it said and when
it was seen; a press on a row opens its card, which gives every field.
**Save**, in the tab, writes a line per frame into the recordings folder, the
repeats included: its time, format, frequency, settings and SNR, then its
sender and what it says, or LoRa APRS's packet as TNC2 writes it. Two
local outputs, off at first, serve this computer's programs: **KISS, LoRa
APRS alone**, on port 8002, for the programs that read APRS's packets,
which refuses and counts what they send to transmit, and leaves out the
packets that AX.25 cannot carry and those sent without a CRC, whose bytes
nothing proves right; and **JSON, every frame**, on port
8439, an object a line with the frame's bytes as received (`nc 127.0.0.1
8439`). What your keys decrypt is in the clear in the journal and in
JSON: what you save or serve so is yours to protect.
Under **Transmit**, LoRa APRS's position beacon, acknowledgements,
messages, digipeating and KISS programs' frames show greyed, as APRS's do:
Radiolack does not transmit. Meshtastic and LoRaWAN are received only.
Its decoder has been tested on synthetic signals alone: no real LoRa
signal has been received with it yet. `--decode lora` starts it at
start, on the span as it is, and `python3 tools/watch_plugin.py 8080 lora` prints what it
hears.

**NAVTEX**, the eleventh plugin, decodes the safety messages that coast
stations send to ships as text: navigational warnings, weather, search
and rescue ([docs/design/plugins.md](docs/design/plugins.md), NAVTEX).
**It is not for navigation: it does not replace a ship's approved
receiver.** It listens to NAVTEX's three frequencies at once, those that
lie within the span, the VFO left free: 518 kHz, international and in
English, 490 kHz and 4209.5 kHz, national and in each country's
language. Each has its box in the settings, ticked at first. **Another
frequency**, off while empty, takes a national service elsewhere, such
as China's on 486 kHz or Japan's on 424 kHz, or a station on shortwave;
it reads only the messages laid out as NAVTEX's, between `ZCZC` and
`NNNN`, and shows nothing of the others. The Latin letters alone are
read: a station that writes another alphabet shows as the letters
received.

**Decode NAVTEX**, under the frequency, starts it while one of the three
lies within the span. In **Decode**, its switch offers the span as it is
or the receiver reserved for it, tuned to 612 kHz, which holds 518 and
490 kHz together, or beside the first frequency ticked; 4209.5 kHz lies
too far from them to be held too. A station sends for ten minutes every
four hours, so leave it running for a few hours, at night above all, when
these waves carry the farthest. An RTL-SDR reaches them through its
**Shortwave** setting ([Shortwave](#shortwave)) or a converter: sampling
directly, a V3 hears nothing below about 500 kHz, so 518 kHz and not 490.

Each message is a line: its station's letter, its type, its number, its
frequency and its text. A repeat updates its line, which counts the
receptions and keeps the best copy whole; two copies are never mixed. A
character lost shows as `*`, never guessed, and a message cut short says
so. The same number with a text that plainly differs is another message,
on a line of its own. A message leaves 72 hours after its latest
reception, or when NAVTEX stops. One whose identity did not come whole
shows in the journal alone, with its text. With the antenna's position
set, a letter also names its probable station: the nearest one of that
letter on that frequency, in the list of 267 that Radiolack ships, from
the IMO's circular GMDSS.1/Circ.22 of 30 July 2018. The list ages and a
farther station may be the one heard, at night above all.

Its tab names the frequencies it decodes under its head, and those that
lie outside the span. Once a station has a place, the map shows a mast per
station heard, above **Messages | Journal**; pressing one highlights its
messages. The messages come under a heading per type, search and rescue
first, the latest first in each. A press on one opens its card: its whole
text, line for line, the characters lost in amber, when it was received,
and the station's name, which you may change. The journal has a line per
reception.

**Save**, at the tab's head, writes the journal in the recordings folder,
in a text file such as `2026-12-27_14-30-00Z_navtex.txt`: a line per
reception, with its time in UTC, its frequency, its identity, its station,
its type, what was lost and its text, whose line breaks become spaces.
**JSON**, in its settings' Local outputs, off at first, gives each
reception to a program on this computer, on 127.0.0.1's port 8440, an
object a line, its text's line breaks kept (`nc 127.0.0.1 8440`). Both
hold each reception as it came, not the best copy, and the messages whose
identity did not come whole.

Its decoder has been tested on synthetic signals alone: no real NAVTEX
station has been received with it yet. It is received only. `--decode
navtex` starts it at start, on the span as it is, and `python3
tools/watch_plugin.py 8080 navtex` prints the messages.

**The weather fax**, the twelfth plugin, draws the weather charts that
some twenty stations in the world send by fax on shortwave
([docs/design/plugins.md](docs/design/plugins.md), Weather fax). Choose a
**Station**, a name and a frequency, in its settings; it decodes that
station alone while it lies within the span, the VFO left free, and waits
until one is chosen. **Another frequency** takes the signal's middle, as
the lists of stations give it; a receiver in USB is tuned 1.9 kHz lower.
**Listen** may take the VFO's audio in USB instead. In **Decode**, its
switch offers the span as it is or the receiver reserved for it, tuned
beside the station. An RTL-SDR reaches shortwave through its
**Shortwave** setting ([Shortwave](#shortwave)) or a converter.

A chart starts, is framed and ends by the station's own tones, at 60 to
240 lines a minute; **Speed** and **Index of cooperation**, automatic,
may be imposed. A chart takes about ten minutes, and comes line by line.
One joined late is kept, not framed, and marked incomplete. The latest 50
charts stay in memory until the weather fax stops; **Save every chart**,
off at first, saves each as a PNG file such as
`2026-12-27_14-30-00Z_fax_hamburg.png` in the recordings folder as it
ends. Fading and interference show as noise: a fax has no error
correction.

Its tab shows the chart being received, line after line, with the audio's
spectrum under it, its black at 1500 Hz and its white at 2300 Hz, and the
charts received in the **Gallery**; a press on one shows it large, with
Save and Download. **Fit** shows the whole chart, **Full size** each of
its pixels, moved by the mouse or a finger. **Adjust** corrects a chart by
hand, being received or not: **Shift** moves it sideways, as one joined
late begins anywhere in its line, and **Straighten** moves its foot, for
one that leans. Both are kept with the chart, on every device, and in the
file saved; **Reset** gives the lines back as received. Every chart
leaning the same way tells a receiver's clock a little off: set its
frequency correction, which the lines follow.

The list of 21 stations comes from the United States' National Weather
Service, of 7 March 2025, which says itself that it may be incomplete or
wrong; each station has a schedule of its own, which Radiolack does not
hold. The decoder has been tested on synthetic signals alone: no real
station has been received with it yet. It is received only. `--decode fax`
starts it at start, reserving the receiver for the station chosen in its
settings, and `python3 tools/watch_plugin.py 8080 fax` prints the charts
received.

**ACARS**, the thirteenth plugin, decodes the short messages that aircraft
and their airlines exchange by radio
([docs/design/plugins.md](docs/design/plugins.md), ACARS). They travel over
two links, classic ACARS, around 131 MHz, and VDL Mode 2, faster, just
under 137 MHz, and Radiolack shows both together. They are private
correspondence: Decode lists it under that heading with the line on the
law, and never suggests it. It listens to the channels that the band plan
in use names, those within the span, the VFO left free:

| Region | ACARS | VDL Mode 2 |
| --- | --- | --- |
| Europe, France | 131.525, 131.725 and 131.825 MHz | 136.675 to 136.975 MHz, every 25 kHz |
| Americas | 131.450, 131.550, 131.725 and 131.825 MHz | 136.850 MHz, and 136.900 to 136.975 MHz, every 25 kHz |
| Asia-Pacific | 128.800, 131.450, 131.550, 131.725 and 131.850 MHz | 136.900 to 136.975 MHz, every 25 kHz |

Its settings have a box for each of them, and **Another channel** for one
more frequency, decoded over both links: only channels that an official
document names are in the band plans, and others are in use. Radiolack
decodes six channels at once at most: the frequency typed first, which
counts for two, then in the settings' order. So no more than six of VDL
Mode 2's are ticked at first, from 136.975 MHz down, the channel that the
whole world shares. Beyond six, the tab names in amber those left out.

The two links lie 5 MHz apart, more than an RTL-SDR hears at once. In
**Decode**, its switch offers the span as it is or the receiver reserved
for it, which then holds together the channels of one link, as **Band**
chooses in its settings: 131 MHz at first, without 128.800 MHz, or
136 MHz. A receiver more than about 10 ppm off may hear nothing of
classic ACARS: set its [frequency correction](#frequency-correction)
first.

Each message shows its aircraft's registration, its flight, who sent it,
its type in words and its text as it came. A type that no public document
names shows as it is, "Label 5Z". Only messages whose check passes show.
One sent in several blocks is joined. When a block never came, the rest
shows after a wait, 11 minutes for an aircraft's and a minute and a half
for the ground's, in its place among the others by the time that it was
sent, with `[part missing]` where the block is missing. A message sent
again is counted on its aircraft, not shown twice. You hear mostly the
aircraft: a ground station only when one is near.

Its tab says under its name which channels it decodes, then shows
**Messages**, the latest first, "To" before the aircraft for the ground's,
one without a text dimmed on one line, or **Aircraft**, a row each with its
flight, its messages counted and its latest one, in words where
**Messages** has words for it. A press on a row opens
the aircraft's card, with that message whole, the channel that it came on
and a **Name** to give it, which the messages then show. After a message
over VDL Mode 2, the card also gives the aircraft's **ICAO address**, by
which ADS-B's list names it too. An aircraft leaves the list after an hour
without a message.

Some aircraft report when they left the gate, took off, landed and reached
the gate. **Messages** says it in words above the text, "Took off at 12:14
· ZZAA to ZZBB", and the aircraft's card shows its flight's route and
times. The time is as the aircraft sent it, which nothing says is UTC. Only
the four types that two open decoders read alike are read, QP, QQ, QR and
QS: airlines use others, which stay text, so many flights show no times.

Some also report their position to a control centre, mostly over the
oceans. **Messages** then says where the aircraft is, its altitude, the
time in UTC and its next waypoint, "Emergency" first if it signals one, and
the aircraft's card adds its speed and track. A map appears with the first
position, above the messages, or as **Map** on a phone, with a line to the
aircraft's next two waypoints. A position is the latest reported, perhaps
long before: the card's **Reported at** says when. Many aircraft never send
one by ACARS, so the map may not appear.

Far from the coasts, controllers and pilots also write to each other
(CPDLC). **Messages** then says it in words above the text, a phrase a line,
"CLIMB TO AND MAINTAIN FL370", with the message that it **Answers** when
that one was received too, and a pilot's MAYDAY or PAN PAN PAN in amber. The
aircraft's card says it too. Its altitudes and speeds stay in the units
sent, whatever units you chose. A message that does not read whole shows
only its text as received, never a part of it in words.

**Only these aircraft**, in its settings, keeps the messages of the
registrations listed, with commas between them, and drops the others as
they are decoded, the ground stations' own broadcasts too.

**Save** writes the messages in the recordings folder, in a text file such
as `2026-12-28_14-30-00Z_acars.txt`, a line each. **JSON**, in its
settings' Local outputs, off at first, gives them to a program on this
computer, on 127.0.0.1's port 8441, an object a line (`nc 127.0.0.1
8441`), with its link, the aircraft's ICAO address where VDL Mode 2 gives
it, and a report's event, time and route, its position, or what a
controller or a pilot says. Nothing is kept unless you save it.

Its decoder has been tested on synthetic signals alone: no real aircraft
has been received with it yet. VDL Mode 2 also carries other exchanges,
such as those of the link itself and of the ATN, the network that some
controllers write over: they are not shown. It is received only.
`--decode acars` starts it at start, on the span as it is, and `python3
tools/watch_plugin.py 8080 acars` prints the aircraft.

**The schedule** receives satellites automatically, whether or not an
interface is open or any decoder runs, as long as Radiolack runs
([docs/design/plugins.md](docs/design/plugins.md), Scheduling): a
satellite of the satellites' list is ticked on a receiver, with a
minimum elevation, 20° by default, and every pass whose highest point
reaches it takes that receiver from its rise to its set. An imaging
satellite's pass, Meteor-M's, reserves the receiver for Meteor-M,
started if it does not run, on the satellite's first LRPT downlink or the
one chosen, its channel following the Doppler; any
other satellite's pass starts the satellites' plugin if it does not
run, tunes the receiver once and follows the satellite's downlink, the
first by its use or the one chosen, recording the audio that the VFO
plays if asked, off by default. A pass takes the receiver whatever it
does: a scan stops, a recording stops and is kept, Follow by hand ends,
and a decoder that held the receiver waits, saying why, until the set
gives it back; until then, every change that would move the receiver
is refused, naming the pass. A Follow stopped during its pass, or ended
as you tuned the VFO, starts again on that satellite alone. At the set,
the receiver and the VFO come
back where they were, with its mode and filter, and Meteor-M's Downlink
with them; a decoder that the pass
started runs on, holding
no receiver. While no interface is open, Radiolack then closes the
receiver once Meteor-M decoded the pass and saved its image, unless a
scan, a recording or a decoder that you started uses it; the next pass
opens it again, and an interface that you open later finds the image in
Meteor-M's tab. Any pass may be skipped, or one below the minimum
scheduled, from any interface, remote devices included. Of two passes
that overlap on one receiver, the first to rise keeps it, and the
other is skipped, its end included, unless you schedule it: the
receiver then takes it once the first has set. A pass whose receiver was
removed by its rise, or does not tune to it, is skipped too and stops
nothing. Radiolack's output says each pass skipped so. A receiver
unplugged at the rise keeps its pass, as it may come back: if it gave
nothing until the set, Radiolack's output and Meteor-M's journal say so.
The satellites
ticked are saved with the settings, each with its receiver, and need
the satellites' orbital elements and the antenna's position, which
CelesTrak's option fetches while one is ticked too. When you ticked them
on an RTL-SDR chosen by its serial number in the Receivers menu and
Radiolack starts with `--rtl-sdr` alone, as the service does, Radiolack
looks at the rise which RTL-SDR receivers are plugged in, opening none:
if the one ticked is alone there, it takes the pass. With several plugged in, nothing tells
which one `--rtl-sdr` opens, and the pass is skipped: give the serial
number in the command (`--rtl-sdr 00000042`).

In the satellites' tab, **Auto** on a satellite's row receives it
automatically on the receiver shown; unticked, it is no longer. The
timeline then draws each pass by the schedule: scheduled, filled in
cream; skipped, faint and struck through in red; the others outlined.
A press on a pass opens its card: its times, highest elevation and
directions, what will happen ("Scheduled on Receiver 1: Meteor-M
decodes it.", "Below the minimum elevation of 20°."), with **Skip** or
**Schedule**; on a phone, the card rises from the bottom edge, with
**Skip this pass**. A pass skipped because another holds the receiver
first takes it, once scheduled, from the other's set, and one skipped at
its rise, its receiver missing or held, may still be scheduled until its
set. On a phone, each satellite of the table takes two lines, its
downlink and **Follow** on the second. The satellites'
settings list the satellites
**Received automatically**, each with its **Receiver**, its minimum
elevation (**Above 20° of elevation**), the downlink that Follow takes
(**Follows**) or that Meteor-M decodes (**Decodes**) and, without
images, **Record the audio**. A minute before a
pass takes the receiver shown, the status line says so, "Meteor-M N2-4
takes Receiver 1 in 58 s, until 14:46", with **Skip**, as does the
satellites' tab; during the pass, the status line says until when it
holds the receiver, and the tab what it does with it, with **Show**
for Meteor-M's. Once its Follow stopped, both say "Follow stopped:
ISS's pass holds Receiver 1 until 14:46", with **Follow**, which takes
it up again, and **Skip**, which gives the receiver back. Meteor-M's
journal says when a pass of its satellites
takes the receiver, and when one is skipped and why.

## Recording

The Record menu records the audio that the VFO plays, and the receiver's
raw I/Q: Record audio and Record I/Q each start a recording and Stop ends
it, from any interface, a paired device's included. Both may run at once,
and every interface shows the recordings that run, with a red dot on its
menu's icon and in its status line. A recording goes on without any interface,
like a scan, until an interface stops it. It never starts at start, and
whether one runs is not saved. The simulated band is not recorded: choosing
it ends an audio recording, which another receiver does not, while another
receiver, the simulated band included, ends an I/Q recording.

Each audio recording is a WAV file, 16-bit mono at the audio rate: 12 kHz, about
82 MiB per hour, or 32 kHz in WFM and DRM, about 220 MiB per hour. A new
audio rate, into or out of WFM or DRM, ends the recording as soon as the mode changes,
even when the new mode gives no audio yet, such as DRM without a station; a retune, another mode at the
same rate or a squelch that closes does not, and the squelch's silences are
recorded. A file is named after its start in UTC, the VFO's frequency and
its mode, such as `2026-11-14_15-30-45Z_145.500000MHz_NFM.wav`, with `-2`,
`-3` and so on when the name is taken. Its header follows the audio, so that
a crash leaves a file that plays. A recording stopped before any audio came
leaves no file.

An I/Q recording keeps the receiver's samples as the receiver gives them,
before Radiolack removes their DC offset or converts them, in
[SigMF](https://sigmf.org) files: Inspectrum and SDRangel open them, and
GNU Radio's File Source reads their data. The `.sigmf-data` file holds
the I/Q pairs, I first, in the receiver's format, which the metadata's
`core:datatype` names:

| Receiver | Format | 2.4 MS/s | 8 MS/s |
|---|---|---|---|
| RTL-SDR through rtl_tcp | `cu8`, 8-bit unsigned | 4.8 MB/s, 17 GB an hour | |
| SoapySDR: RTL-SDR, HackRF | `ci8`, 8-bit signed | 4.8 MB/s, 17 GB an hour | 16 MB/s, 58 GB an hour |
| SoapySDR: SDRplay, Airspy, bladeRF | `ci16_le`, 16-bit signed | 9.6 MB/s, 35 GB an hour | 32 MB/s, 115 GB an hour |
| SoapySDR: any other | `cf32_le`, 32-bit floats | 19.2 MB/s, 69 GB an hour | 64 MB/s, 230 GB an hour |

(`_be` instead of `_le` on a big-endian computer.) A receiver whose
integers stop short of their type's full scale, such as an SDRplay's or
an Airspy's at 32767 or a bladeRF's 12 bits at 2048, has that full scale
in the metadata's `radiolack:full_scale` field, which the metadata declares
as an optional extension: divide the samples by it for levels in full-scale
units. The samples themselves are never scaled. The `.sigmf-meta` file
beside the data gives the sample rate, the receiver and the captures: where
each starts in the data, its centre frequency and its start in UTC. Behind
a [converter](#converter), the receiver's description names it, with its
oscillator's frequency, and the centre frequencies are those on the air;
behind an inverted one, I and Q are swapped, so that the data too holds
the band as it is on the air. A retune or a new frequency correction
starts a new capture, as does a lost rtl_tcp or an unplugged SoapySDR
receiver that comes back, or samples that the receiver or the computer
lost; the samples that come while the receiver settles, for 0.4 s after a
change, are left out, as from the spectrum. A new sample rate, another
receiver, another rtl_tcp address or another converter ends the
recording. Its files are named after its start in
UTC, the receiver's centre frequency and the sample rate, such as
`2026-11-14_15-30-45Z_145.000000MHz_2.400000MSps.sigmf-data`, with `-2`,
`-3` and so on when a name is taken. The metadata follows the captures
within 5 s, and at the end, so that a crash leaves files that read.

A plugin's saved journal ([Decoding](#decoding)) is a text file in the
same folder, `2026-12-06_14-30-00Z_aprs.txt`, which the menu lists as
"APRS journal", with its size, and downloads as text; the ISM sensors'
is in JSON lines, `2026-12-14_14-30-00Z_ism.jsonl`, AIS's in NMEA,
`2026-12-16_14-30-00Z_ais.nmea`, and FT8, FT4 and WSPR's in two files,
`2026-12-21_14-30-00Z_ft8-ft8.txt`, FT8's and FT4's, and `…_ft8-wspr.txt`, as WSJT-X's.
A plugin's saved
image is a PNG file there, `2026-12-08_14-30-00Z_sstv_pd120.png`, named
after its start, the plugin and its mode, which the menu lists as "SSTV
image", with its size.

The recordings go to `~/.local/share/radiolack/recordings`
(`$XDG_DATA_HOME/radiolack/recordings` when that variable is set), which
Radiolack makes when needed; the folder and the files are readable by the
user only. Record > Folder, on this computer only, chooses another
folder, which must exist and which Radiolack must be able to write into;
`~` stands for the home folder. The folder changes only while nothing
records and no journal is saved, and the recordings made before stay where they are: the list, the
downloads and the deletions follow the new folder. An empty field, or
Default folder, comes back to the default one.

The menu lists the folder's latest 500 recordings, the newest first, with
their start, length and size, an I/Q recording's sample rate too, and the
space left on its disk; it asks the engine for them again every 30 s while
it shows. Download fetches a recording from the computer that records, as
Data and Metadata fetch an I/Q recording's two files: the desktop window
saves it in the Downloads folder (`~/Downloads`, or the folder that
xdg-user-dirs names in the system's language) without asking, adding `(2)`,
`(3)` and so on to a name already there, and the menu says where it went;
a browser, a paired device's included, saves it as it saves any download.
Delete removes a recording, an I/Q recording's two files together, for every
interface, once pressed again within 5 s. Download, Data, Metadata and
Delete take only the files that the list shows, and none of a recording
that runs.

A recording stops by itself when its next write would leave less than
2 GiB free on its disk, which it checks before each write, an audio
recording when its file reaches the WAV format's limit of 4 GiB (about 49
hours, or 18 in WFM), and either on a disk error, such as a disk too slow
for it: an I/Q recording writes from 4.8 MB/s (8 bits at 2.4 MS/s) to
64 MB/s (32-bit floats at 8 MS/s), in writes of 4 MiB, and stops once
more than 2 s of samples, and at least 64 MiB, wait for the disk. The menu
and the status line then say why, as does Radiolack's output.

**Law.** Local law may forbid recording what some radio services carry,
such as air traffic, emergency services or private networks, or disclosing
it: check the rules where you listen before you record.

## Settings and bookmarks

Radiolack keeps its settings and bookmarks in `~/.config/radiolack`
(`$XDG_CONFIG_HOME/radiolack` when that variable is set):

- `settings.json` holds each receiver's settings: the Receivers menu's and the
  demodulation settings (VFO, mode, filter width, squelch, automatic notch,
  noise blanker). The simulated
  band and each receiver plugged into this computer, by index or serial
  number, have their own; rtl_tcp has one set whatever its address, which is
  saved with them. It also records the source in use, for the next start,
  and the scanners' settings: whether detection is on, its threshold, the
  ignored frequencies, the memory scan's and the range scan's resume
  time, and the range scan's longest listening time, range, time per
  window, passes and listening ([Scanners](#scanners)), and the band plan
  in use ([Band plan](#band-plan)), and the names given to the devices
  ([Several receivers](#several-receivers)). It also holds the own
  settings of this computer's interfaces: the display, waterfall and
  overlay settings, the volume, the tuning step, the band plan's choice of
  mode and whether the spectrum marks the signals found. Last, it records whether Radiolack checks for updates at start
  ([Updates](#updates)), the recordings folder chosen in Settings
  ([Recording](#recording)), the antenna's position and each plugin's
  map's background, with a custom tile server's address and attribution
  and a tile file's path, and whether the satellites' orbital elements
  come from CelesTrak ([Decoding](#decoding)).
- `bookmarks.json` holds the bookmarks and, once one is made, their
  categories, listed beside the bookmarks: an older Radiolack reads the
  same bookmarks, and loses only the categories when it saves them.
- `satellites.json` holds your satellites, and `elements.json` the
  latest orbital elements of each satellite listed, with where they came
  from ([Decoding](#decoding)).
- `lora-keys.json` holds the keys typed for LoRa ([Decoding](#decoding)),
  unencrypted: do not share it, nor a backup that holds it, with anyone
  who should not read your channels. A key there that does not read, saved
  by a later Radiolack or changed by hand, stays there unused, and
  Radiolack's output says how many at start.
- `observations.json` holds the channels of the History
  ([Scanners](#scanners)). It reaches the disk at most every 10 minutes, a
  few seconds after a Clear, and when Radiolack stops.
- `scans.json` holds the kept range scans and their channels
  ([Scanners](#scanners)). It reaches the disk when a scan starts or ends,
  is renamed or deleted, every 10 s while a running scan finds channels or
  listens, and when Radiolack stops.
- `remote.json` holds what remote access keeps: its port, its access code,
  the paired devices, each with its own interface settings, and its local
  authority, but never whether it is on: it is off at each start, unless
  `--remote` turns it on ([Remote access](#remote-access)).

The window keeps no browser data on disk: WebKit's cache and storage stay in
memory.

Every interface shows the same bookmarks, receiver settings and signals
found. An
interface on this computer, the window or a browser, opens with the own
settings of this computer's interface that changed one last, and a paired
device with its own ([Remote access](#remote-access)); changing them in one
interface leaves the other open ones as they are. A change reaches the disk
a few seconds later at most, and when Radiolack stops.

The Bookmarks menu lists the bookmarks, which its filter narrows down. A
click on one tunes to it with its mode, its box ticks it for the memory
scan, which the menu starts at its foot ([Scanners](#scanners)), and Edit
opens its name and its frequency, to change, or removes it: Enter or
leaving the row keeps the changes, and Escape cancels them. A frequency
that is not one, or lies outside 1 Hz to 100 GHz, keeps the row open with a
note. "Add current frequency" adds one at the VFO, in its mode, and opens
its name selected, ready to type over: Enter or leaving the row keeps the
new name, and Escape the one it was given, Bookmark 1 or the next free
number. The spectrum's context menu adds one anywhere.

Bookmarks sort into categories, one level deep. "New category" opens a
field for its name, up to 40 characters and unlike any other category's,
whatever the case: Enter keeps it and Escape leaves it. Once a category
exists, the list shows the uncategorized bookmarks first, under
Uncategorized, then each category by name, its bookmarks indented under
a heading that shows how many it holds and hides or shows them on a click;
what each interface hides is its own, and not saved. The heading's box
ticks all its bookmarks for the memory scan, or unticks them all when all
are ticked, and shows a dash when some are. Rename opens the name as
New category does, and Remove asks to confirm; its bookmarks then become
uncategorized. A bookmark moves in three ways: dragged with the mouse onto
a category's heading, or Uncategorized's, which asks "Move … to …?" with
Confirm and Cancel; by the Category choice that Edit opens beside its name
and frequency, which moves it at once; or in the Select mode, where each
row's box selects a bookmark, and the bar under the toolbar moves the
selected ones to the category chosen when Move is pressed. Done ends the
Select mode. The filter keeps the headings where a bookmark matches, and
shows all the bookmarks of a category whose name matches.

Settings > Storage says where the files are and what went wrong with them;
the status line adds "changes not saved" while some changes do not reach
the disk. Each file is written whole, through a temporary file, so that a
crash or a power cut leaves the previous version. Radiolack keeps its files
readable by you alone, and cleans up old temporary ones. A file that it
cannot read as its own, damaged or edited by hand with a mistake, is renamed
`settings.json.invalid-<date>-<time>` (or `bookmarks.json…`, and so on) and Radiolack
starts without it. A file that cannot be opened, or that a newer Radiolack
wrote, is left as it is and not saved until the next start. To start again
from the defaults, delete the folder while Radiolack is stopped.

## Remote access

Remote access lets a phone, a tablet or another computer on the same local
network control Radiolack and hear it in its web browser. It is off at each
start, and only this computer turns it on: its interface, in Settings >
Remote access, or the `--remote` option at start
([Without a window](#without-a-window)). Radiolack then also listens over
HTTPS, on port 8443 or the port chosen in Settings while remote access is
off or given to `--remote` (1024 to 65535), on this computer's addresses
on its local networks: the private IPv4 ranges (10.0.0.0/8, 172.16.0.0/12,
192.168.0.0/16), the range that Tailscale uses (100.64.0.0/10) and
link-local addresses. It answers only devices whose own address is in these
ranges, and only requests addressed to this computer's name or one of these
addresses, which keeps web pages from reaching it through DNS rebinding.
Never make its port reachable from the Internet. Radiolack never changes the
firewall: when this computer runs one, let the local network reach the port,
for instance `sudo ufw allow from 192.168.1.0/24 to any port 8443 proto tcp`
with ufw.

Settings shows the addresses to open: first `https://ADDRESS:8443/` with
this computer's private addresses, home networks' ranges first, which work
wherever the device reaches them; then `https://NAME.local:8443/` with its
host name, which works on networks where mDNS resolves such names (Avahi on
Linux; iOS, macOS, Android and Windows resolve them), unless this computer
also has an IPv6 address: the name then leads there too, where remote access
does not listen, and an iPhone opens it slowly or not at all.

Remote access follows this computer's addresses while it is on: within
about ten seconds of a change, such as a new address from the router or a
VPN that comes up, it listens on the new ones, and Settings shows them.
Devices on an address that remains reconnect by themselves; on a new
address, a device enters the code again. While this computer has no address
on a local network, remote access stays on and listens nowhere, as Settings
says, until it has one. It also listens on any private network that this
computer joins while it is on, such as a hotel's Wi-Fi: turn it off before
joining a network you do not trust. On each device, once:

1. Open the address. The browser warns that the connection is not private:
   Radiolack's certificate comes from Radiolack's own local authority, which
   the device does not know yet. Go on to the page.
2. Download Radiolack's certificate from that page and install it as a
   trusted authority, as the page explains for iPhone and iPad, Android and
   other devices. Before trusting it, check that its SHA-256 fingerprint,
   in the certificate's details on the device, is the one that Settings >
   Remote access shows. The browser then trusts Radiolack's pages without
   warning.
3. Enter the access code that Settings shows. The device stays paired: it
   then opens the interface at that address directly.

A device that still warns each time it opens the address does not trust the
certificate yet. On an iPhone or iPad, installing the profile is not enough:
full trust for it must also be turned on, in Settings, General, About,
Certificate Trust Settings. Going on past the warning is not trust: the
device accepts at most the certificate it was shown, and Radiolack gives
itself a new one each time remote access turns on. An iPhone without that
trust warns at each opening, and its Home Screen app does not reconnect by
itself after Radiolack restarts. Each computer that runs Radiolack has a
local authority of its own, whose certificate names it, "Radiolack on NAME":
a device installs and trusts the certificate of each computer it reaches.

On an iPhone or iPad, Safari's Share > Add to Home Screen then puts
Radiolack on the Home Screen. An iPhone with iOS 26.6.1 shows it there as
the letter R rather than Radiolack's icon: the part of iOS that makes the
Home Screen icon refuses Radiolack's certificate, which Safari trusts, so
it never gets the icon. Opened from the Home Screen as a web app,
Radiolack runs apart from Safari: it asks for the code once more, then
stays paired too. It draws under the status bar, as in Safari: a Home
Screen icon added with Radiolack 0.29.3 or older kept a status bar of its
own, below which iOS 26 placed every touch about a button's height lower
than the buttons drawn. Remove such an icon and add it again. iOS 26 still
gives the app a page shorter than the screen by about the status bar's
height: the page, its step buttons and the menu's icon included, ends that
much above the bottom edge, and an empty band stays below the waterfall.
Safari shows the whole page.

The local authority vouches only for private addresses and for names ending
in `.local`, `.home.arpa` or `.internal`: name constraints, in the
certificate that signs Radiolack's, keep it from vouching for any other
website, and the root's key was destroyed as soon as it signed that
certificate. Radiolack gives itself a new certificate, for this computer's
current addresses, each time remote access turns on and each time they
change.

A paired device gets the interface, the spectrum and the audio, and shares
the receiver with every other interface: its changes to the VFO, the mode,
the receiver's settings, the source, the bookmarks and the scanners reach
everyone, and it may clear the History. A memory scan or a sweep started
from a phone goes on with the phone locked ([Scanners](#scanners)). It
cannot change what belongs to this computer, remote access itself, the update
check, the rtl_tcp server's address, the antenna's position and the maps'
backgrounds, and does not see where the settings are saved nor a custom tile
server's address or a tile file's path.

A paired device keeps interface settings of its own, such as the display,
the palette and the volume: it starts from this computer's, follows them
until it changes one, then opens with its own each time, even when the
browser reloads the page, as Safari on an iPhone often does. Its changes
leave this computer's settings and the other devices' as they are. A device
that opens Radiolack by two addresses, at home and through a VPN for
instance, is paired once at each, with settings of its own at each.

A device's link may be slower than this computer's own, so a device gets a
lighter spectrum: about 15 frames a second instead of 30, in at most 2048
bins, each showing the strongest of the bins it groups, so that narrow
signals stay visible; its waterfall keeps its speed. The stream is also
compressed, as every current browser offers. With the audio, a device
receives about 0.3 Mbit/s instead of about 2.2 Mbit/s; in WFM, about
0.65 Mbit/s, as its 32 kHz audio takes 0.5 Mbit/s. Its finest zoom is
coarser: 18.75 kHz wide at 2.4 MS/s, instead of 4.7 kHz, and 375 Hz
instead of 94 Hz around the VFO, where the fine spectrum shows
([Spectrum view](#spectrum-view)). On a slower link,
the spectrum comes less often and the sound arrives late, by about 5 s at
0.25 Mbit/s, but no later: Radiolack drops what the link cannot carry.

Settings > Remote access lists the paired devices, says which are connected
and when each was last used, and forgets one on request; a new code forgets
them all. A forgotten device must enter the code again, and so must a device
unused for 90 days; Radiolack forgets its settings with it, and it starts
again from this computer's. A wrong code is answered after a second, and
after 10 wrong codes the code no longer works until Settings makes a new
one.
Turning remote access off closes the devices' connections; their interfaces
wait for it to be on again. A change of this computer's addresses closes
them too, and the interfaces reconnect by themselves. Radiolack keeps a hash
of each device's session, never the session itself, in `remote.json`, which
only you can read.

### Without a window

On a computer without a display, such as one next to the receiver,
`--remote` turns remote access on at start, as Settings does:

```bash
radiolack --ui none --remote
```

Radiolack then prints what Settings would show: the addresses to open, the
SHA-256 fingerprint of its certificate and the access code. The code also
lands wherever the output goes, a service's journal for instance, which this
computer's administrators can read. `--remote PORT` listens on PORT, which
remote access keeps for the next starts. When remote access cannot turn on,
on a port in use or without an address on a local network yet, Radiolack
says why and exits with status 1, so that a service manager can start it
again, as systemd's `Restart=on-failure` does. Away from home, devices reach
it through a VPN that gives this computer an address in the ranges above,
such as WireGuard on a private range or Tailscale. Once on, remote access
follows this computer's addresses: within about ten seconds, it also listens
on a VPN that comes up after the start. The output then says only when
remote access listens nowhere, or cannot listen on new addresses; Settings
shows the addresses.

Settings stays on this computer's own interface, on 127.0.0.1: to turn
remote access off, forget a device or make a new code, reach it through SSH
with the same port on both ends, for instance after
`radiolack --ui none --remote --port 8080`:

```bash
ssh -L 8080:127.0.0.1:8080 COMPUTER
```

then open `http://127.0.0.1:8080/` on the computer that runs ssh.

`--scan memory` or `--scan sweep` starts the memory scan or the range scan
at each start, with its saved settings, as an interface starts it, and
`--scan signals` the range scan over the current window, stopping to
listen to each signal, without end, so that after a power
cut or an upgrade the computer goes on scanning, and the History fills,
without any interface:

```bash
radiolack --ui none --rtl-sdr --scan memory
```

The receiver then opens at start, not once an interface opens. When the
scan cannot start, as the memory scan without a ticked bookmark within the
receiver's reach, a range wider than the current window with a source that
does not tune, or listening with detection turned off, Radiolack
says why in its output and in the menu that starts that scan, and runs on
without it: an interface can start it later. A receiver's range is known once it
answers: the output also says when the memory scan then stops because no
ticked bookmark lies within that range, and when a scan stops because the
receiver refused a window. Without `--scan`, no scan runs at start.

`--decode adsb` likewise decodes ADS-B from each start, its receiver
reserved at 1090 MHz, and `--output adsb:beast` serves its frames to a
feeder on the same computer ([Decoding](#decoding)).

### As a service

On a computer without a display, next to the receiver, the Debian package's
systemd service runs Radiolack from boot, with remote access on. The package
installs it and never enables or starts it: enabling it is the
administrator's choice, as giving `--remote` at start is.

```bash
sudo systemctl enable --now radiolack
```

It runs `radiolack --ui none --rtl-sdr --remote --port 8080`: the receiver
plugged into that computer, remote access on the port it used last (8443
the first time), and that computer's own interface on 127.0.0.1:8080, which
the SSH tunnel above reaches, with Settings, the update notice and the full
spectrum. The addresses to open, the certificate's fingerprint and the
access code go to the system's journal, which root and the members of the
adm and systemd-journal groups read:

```bash
sudo journalctl -u radiolack
```

The service starts once the network is up, and again 10 s after a failure,
such as remote access without an address on a local network yet. The
package restarts it after an upgrade when it runs, and stops it before its
removal; `sudo systemctl disable --now radiolack` stops it and keeps it from
starting at boot. `sudo systemctl edit radiolack` changes its command, for
instance to start the memory scan at each start or to take another local
port, with an empty `ExecStart=` before the new one:

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/radiolack --ui none --rtl-sdr --remote --port 8080 --scan memory
```

The service's command leaves out `--bias-tee`: for an active antenna that
needs the receiver's power, add it there; and `--decode adsb`, which
would keep the receiver at 1090 MHz: add it for a receiver given to
ADS-B, with `--output adsb:beast` for a feeder on that computer.

With several receivers ([Several receivers](#several-receivers)), give
each in the service's command, an RTL-SDR by its serial number, which the
Receivers menu's device list shows: the receivers given at start replace
the receivers used last, so a receiver added from an interface lasts until
the service restarts. `--scan`, `--decode` and `--bias-tee` apply to the first receiver
given:

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/radiolack --ui none --rtl-sdr 00000001 --rtl-sdr 00000002 --remote --port 8080 --scan memory
```

Each radio after the first runs in a process of its own, under the
service's user and within its sandbox; stopping the service stops them
all, each releasing its receiver first. Two receivers at 2.4 MS/s, each
with a listener, took 56% of one core of a Core i7-7500U in all (spike 9
in [docs/design/scoping.md](docs/design/scoping.md)), and each radio added
takes 56 MB of memory before it reads a sample. Several receivers are not
yet checked under the service.

For a receiver read through SoapySDR, install SoapySDR's packages first
([SoapySDR, for other receivers](#soapysdr-for-other-receivers)), then put
`--soapy ARGS` in place of `--rtl-sdr`, with the receiver's device
arguments, its serial number too when several receivers of its driver are
plugged in, and restart the service:

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/radiolack --ui none --soapy driver=hackrf --remote --port 8080
```

Without `python3-soapysdr`, `--soapy` exits, saying which package to
install, and systemd tries again every 10 s. The service with a SoapySDR
receiver is not yet checked on a receiver.

- The service's user opens the receiver as it opens an RTL-SDR: through
  the plugdev group, when the driver's device rules give the receiver to
  plugdev. In Debian 12's packages, an RTL-SDR's and a HackRF's rules do,
  and a LimeSDR's let every user in; an Airspy's, an Airspy HF+'s and a
  bladeRF's give the receiver only to the user sitting at the computer
  (`uaccess`), which the service's user never is. For those, add a rule of
  your own that gives the receiver to plugdev, with the vendor and product
  of the driver's rule in `/usr/lib/udev/rules.d` (or `/lib/udev/rules.d`),
  for an Airspy in `/etc/udev/rules.d/70-radiolack-airspy.rules`:

  ```text
  SUBSYSTEM=="usb", ATTR{idVendor}=="1d50", ATTR{idProduct}=="60a1", MODE="0660", GROUP="plugdev"
  ```

  then `sudo udevadm control --reload` and plug the receiver in again.
- The sandbox lets the service reach USB devices (`DevicePolicy=closed`
  with `DeviceAllow=char-usb_device rw`), which a driver that opens its
  receiver itself through libusb, as the modules above do, needs.
- An SDRplay is not checked as the service, and may not work there: its
  driver talks to SDRplay's own service, which opens the receiver, by
  means that Radiolack has not read, as SDRplay's API is closed. An
  administrator who tries it would look first at the settings that may
  stand in the way: `DynamicUser` (a user made at each start, and the
  `RemoveIPC` it implies), `PrivateTmp`, `RestrictAddressFamilies`,
  `SystemCallFilter`, `MemoryDenyWriteExecute` and `DevicePolicy`, and
  would start the service after SDRplay's own (`After=`), loosening only
  what the journal shows failing, with `systemctl edit`.

It runs as a user of its own, which systemd makes at each start
(`DynamicUser`), in the plugdev group that an RTL-SDR's device rules let
in, within systemd's sandbox: without any privilege, the users' homes
hidden, the system's files read-only, a temporary folder of its own, and
only the devices, address families and system calls that Radiolack and
rtl_tcp need, so that a flaw in remote access reaches neither a user's
account nor the system; `systemd-analyze security radiolack` details it.
Its settings, bookmarks and History live in its state directory,
`/var/lib/radiolack`, which only the service and root read, its
recordings in `/var/lib/radiolack/recordings`, and the maps' online
tiles, once an online background is chosen, in its cache directory,
`/var/cache/radiolack/tiles`; `sudo apt purge radiolack` removes them.
The sandbox hides the home folders from the service: for a tile file,
copy it into its state directory, `sudo cp region.mbtiles
/var/lib/radiolack/`, and choose `/var/lib/radiolack/region.mbtiles`;
a purge removes it too. The sandbox lets the service write nowhere else: to record
into another folder, such as a disk mounted on `/media/radio`, which I/Q
recordings, about 17 GB an hour, may well need, make it
writable by the plugdev group, open it to the service with
`sudo systemctl edit radiolack`, restart the service, then choose the folder
in Record > Folder, through the SSH tunnel above. The files stay
readable by the service only.

```ini
[Service]
ReadWritePaths=/media/radio
```

Its interface on 127.0.0.1:8080 answers every account and program on that
computer, as Radiolack's interface does on any computer: give that
computer's accounts only to those who may use the receiver. A receiver
serves one program at a time: an rtl_tcp service or another Radiolack on
the same receiver must stay stopped, or the service's interfaces wait,
saying that another program uses the receiver.

## Updates

Installed from its Debian package, Radiolack checks at each start whether
its APT repository has a newer version, and then says so at the top of the
waterfall until you close the notice: the system's software updates, or
`sudo apt update && sudo apt upgrade`, install it, and it runs once
Radiolack restarts. Until then, Radiolack keeps serving the interface it
started with, so that a page reloaded meanwhile, in its window or on a
remote device, still matches it. About > Updates, on this computer, shows
what the latest check found, checks again on request, and turns the check
at start off, a choice saved with the settings. About shows the version
that runs on every device, remote ones included.

The check needs no password and installs nothing. It runs apt as you, with
Radiolack's APT source alone and none of the system's apt configuration, in
a temporary folder that it then removes: apt downloads the repository's
signed index from GitHub Pages, checks it against the repository's key, and
compares the latest version with the installed package's. The check is the
only connection Radiolack makes besides the receiver and its interfaces,
and it carries no identifier: GitHub Pages sees your address and apt's
version, as for any download. apt's own proxy settings do not apply to it,
but the `https_proxy` environment variable does. A check that gets no
answer within 30 seconds fails, and About > Updates says why; the notice
shows only for a newer version.

A Radiolack that does not run from the package (from the repository or
pip), or whose APT source is missing or turned off, does not check, and
About > Updates says why. On Debian 12, whose apt checks signatures
through apt-key, each check leaves an empty folder in `/run/user/UID/gnupg`,
which the end of your session removes.

## Problem reports

When Radiolack misbehaves, About > Report a problem, on this computer,
prepares a report of what it runs on: its version, and whether it came from
the Debian package; Python's, aiohttp's and NumPy's; the system and its
kernel; GTK's and WebKitGTK's in the desktop window; the web browser, the
views' WebGL2, the window's size and the audio it lost since it loaded
(the times playback ran dry, its frames late or paused, as a retune pauses
them, the seconds that the engine dropped for it, the computer or the
network behind, and the seconds it skipped, the device behind); the
receiver's kind and state, with its
tuner, its shortwave input and sample rate but neither its address nor its
frequency; whether each map's background and the satellites' orbital
elements reach the network, without a tile server's address or the
satellites; how long
Radiolack has run; and its latest 50 warnings and errors, in UTC, with your
home folder written `~`. It leaves out those of the satellites' passes, of
Meteor-M's decoder and of the satellites' one, and then says so: Radiolack's
output has them. Radiolack sends nothing by itself. Read the report
first, as its warnings may name files, folders, frequencies or addresses.
Open a GitHub issue then shows GitHub's page for a new issue in your web
browser, with the report as its description, where you say what happened
above it and submit it with your GitHub account; Copy puts it on the
clipboard instead, for an email for instance. When the warnings would make
the page's address too long for GitHub, the issue leaves out the oldest
ones; a copy keeps them all. Radiolack keeps its warnings and errors in
memory only, from its start, and still writes them on its error output.

For an idea or a question, About > Suggest an idea shows GitHub's page for
a new issue, and Radiolack on GitHub the project's page, on every device.
Both open in your web browser, where posting needs a GitHub account. The
desktop window opens Radiolack's pages on GitHub there, and no other page.

## Band plan

The strip under the spectrum shows what each range is used for, from 0 Hz to
10.5 GHz: broadcasting, aviation, shipping, mobile networks, satellites,
short-range devices, radar, amateur bands and more, with nothing allocated
below 8.3 kHz. Inside the amateur bands, from 2200 m to 3 cm, it follows
the IARU band plans of its region, a few segments per band. Hovering the strip names a
range and its edges, and clicking it zooms to the range. Zoomed out, where a
band's ranges would be too narrow to read, the band shows as one block of
its colour, named in full, by a short name or not at all as room allows,
and clicking it zooms to the band. With Radio > "Mode
and step from the band plan", tuning into a range selects its usual mode,
SAM staying where the plan gives AM.
The Automatic tuning step takes the channel spacing of the ranges that have
channels ([Demodulation and audio](#demodulation-and-audio)).

The plan also numbers channels and names known frequencies. Europe's
channel sets are those that a regulation or the IARU Region 1 plans number
across Europe: CB, PMR446, maritime VHF, the amateur FM and repeater channels of
10 m, 6 m, 2 m, 70 cm and 23 cm, the DAB blocks of Band III, the UHF
television channels and DECT. The Americas' are CB, FM broadcast, maritime
VHF, and FRS and GMRS; Asia-Pacific's is maritime VHF. The known frequencies are the distress and
safety frequencies, the time signals and standard frequencies, the radio
astronomy lines, Galileo's carriers and the amateur centres of activity and
calling frequencies, and in the Americas MURS and the weather radio
frequencies. No broadcaster, operator or local repeater is named. Zoomed in, the strip draws a set's channels as ticks along
its lower edge once they lie 6 px apart, with their numbers once they lie
28 px apart, and each known frequency as a small mark along its upper edge,
with its name where it fits; the ranges' names come first, then the known
frequencies', then the numbers. Hovering a tick or a mark names it, and
clicking or tapping it tunes there, in the known frequency's or the set's
mode, within the receiver's reach: the marks answer in the strip's upper
half, the ticks in its lower half, and a name or a number anywhere it is
drawn; elsewhere the click zooms to the range. Display > "Channels and
known frequencies" hides the ticks, the marks and their names; the line
under the frequency still names them. A bookmark added on a channel or a
known frequency takes its name.

Bookmarks > Plan names the band plan in use and chooses another, for every
interface at once, as the bookmarks are; Radiolack remembers it. The plan
gives the strip, the modes and steps, the channels that the signals found
show on, the stations of the automatic calibration and WFM's de-emphasis.
Four plans so far: Europe (ITU Region 1), used unless another is chosen;
the Americas (ITU Region 2), whose FM broadcast has 75 µs of de-emphasis,
with the IARU Region 2 band plan in the amateur bands, 1.25 m and 33 cm
among them, and medium wave by 10 kHz; Asia-Pacific (ITU Region 3), with
the IARU Region 3 band plan in the amateur bands, 80 m up to 3900 kHz, 40 m
up to 7200 kHz and 2 m up to 148 MHz, FM broadcast from 87 MHz and maritime
VHF as its one channel set; and France (metropolitan), which is
Europe's changed where France's
national table of frequency allocations differs: no 4 m or 9 cm amateur
band, 160 m up to 1850 kHz, Band III up to 225 MHz, and a few utility
ranges. Below 30 MHz, where signals cross borders, the parts of a band
that France does not allocate but its neighbours use stay, as segments
named "outside France".

The Bookmarks menu lists the ranges in view, each with the known
frequencies inside it; a click on a range frames it, and a click on a known
frequency tunes there in its mode. Its filter also searches the whole
plan's ranges, channel sets and known frequencies, and a click on a set
frames it. The list holds at most 200 rows: zoom in or refine the filter
for the others. Display > "Band plan" hides the strip.

A thin bar above the strip, the overview bar, shows the whole plan at
once, from 1 kHz to its end on a logarithmic scale, seven decades, in the
bands' colours, with a tick at each decade: 10 kHz, 100 kHz, 1 MHz and on.
The bands within the receiver's reach are brighter; a light box marks the
span, a bracket the view and a blue line the VFO. Hovering the bar names
the band under the pointer and its edges; clicking or tapping it frames
that band, whatever the view, and dragging along it frames each band it
passes, the last one staying framed. Narrow bands stay narrow there: on a
bar 1280 px wide, 40 m takes about 2 px, which the tooltip, or a drag,
finds. The bar is 10 px high with a mouse and 14 px on a touch screen.
Display > "Overview bar" hides it, and it hides with the strip. Nothing
below 1 kHz shows on it, though the view still starts at 0 Hz; the
spectrum and the waterfall stay linear.

The plan is a detailed guide, not a legal reference: Europe's is written by
hand from the ITU Radio Regulations, the CEPT's European table and the IARU
Region 1 band plans, France's from Europe's and the ANFR's national table
(TNRBF), the Americas' from the Radio Regulations' Region 2 column and the
IARU Region 2 band plan, with its channel sets and some steps from the
United States' rules, which are national, Asia-Pacific's from the Radio
Regulations' Region 3 column and the IARU Region 3 band plan; each is read
a second time
against its sources. National tables
differ and are the reference, and local law may
forbid listening to some services or disclosing what they carry. Its format,
its sources with their editions, and what could not be checked are in
[docs/design/band-plan.md](docs/design/band-plan.md).

## Tests

```bash
python3 -m pytest
```

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -t .
```

The tests need no receiver and open no window or browser (the browser tests
below run only on request); their servers listen on ephemeral ports, and
they use a temporary settings folder, recordings folder and GnuPG home,
never yours; they record only the fake rtl_tcp and synthetic signals.
SoapySDR receivers are tested against a stand-in for SoapySDR's Python
module (`tests/soapysdr/SoapySDR.py`): within the tests, `import SoapySDR`
finds the stand-in or nothing, never the real module, and a test fails if
anything asks the stand-in for a transmit direction. Where
dpkg-deb is installed, they also build the Debian package twice in a
temporary folder, compare the builds and run the package's command, check
its service with systemd-analyze where it is installed, and run its
maintainer scripts on a copy of its files, with stand-ins for the commands
that would act on your system; where
git is, they make releases in temporary repositories, never in yours; where
GnuPG is too, they build APT repositories, sign them with throwaway keys and
read them with apt-get, run as you in a folder of its own, away from your
system's apt, check them for updates as Radiolack does, and publish
releases in them as the owner does, with a stand-in for GitHub's
downloads. They also check the APT repository's key
that the package carries: the one that [APT repository](#apt-repository)
gives, whose signing subkey has more than a year left, so that they fail a
year before it expires.

DRM's channel decoder is tested on a test transmitter's signals, written
for the tests, as broadcasts are other people's works: its Viterbi decoder,
radiolack-drm's C source, is compiled for the run where a C compiler is
installed, and those tests are skipped without one. Its audio is silent
AAC frames written field by field, no AAC encoder being at hand, which
`libfaad2`'s `libfaad_drm.so.2` decodes where it is installed, and
xHE-AAC access units, which FFmpeg 7.1 or later reads: the tests that
need either library are skipped without it. Its data is packets of
made-up Journaline pages and slideshow images, written from the
standards apart from the decoder.

The satellites' predictions are tested with SGP4's Python module, against
its published test vectors and known positions; without the module those
tests are skipped. In a virtual environment: `.venv/bin/pip install -e
'.[satellites]'`. CelesTrak's option is tested against a stand-in of its
service on 127.0.0.1.

The interface's JavaScript carries JSDoc types, which TypeScript checks
without producing any file. The check needs Node.js and downloads TypeScript
on its first run:

```bash
npx --yes --package=typescript@7.0.2 -- tsc -p jsconfig.json
```

The browser tests drive the interface in headless Chromium, Firefox and
WebKit through Playwright, against the simulated band, the fake rtl_tcp
program and rtl_tcp addresses where nothing listens: the stream, the menu,
its keys and its layout from a phone to a computer, the Receivers menu and
its list, a change made in one interface showing in another, the bookmarks,
their names and a click that tunes, the S-meter's squelch, the signals
found, the memory scan, in the span and
across windows, the range scan, over the current window and across
windows, listening and its passes, the named scans kept, the History, the recordings, their downloads and
their folder, the view past the span and tuning outside it, and the saved
interface settings. They
launch browsers, so they run only when
`RADIOLACK_BROWSER_TESTS=1` is set. They need the `browser` extra, which
pins Playwright's version, in the virtual environment of
[Installation](#installation), and Playwright's browsers: about 900 MB in
`~/.cache/ms-playwright`. On a system that lacks their libraries,
`.venv/bin/python -m playwright install-deps` installs them, with sudo.

```bash
.venv/bin/pip install -e ".[browser]"
```

```bash
.venv/bin/python -m playwright install --only-shell chromium firefox webkit
```

```bash
RADIOLACK_BROWSER_TESTS=1 .venv/bin/python -m unittest tests.test_browser -v
```

`RADIOLACK_BROWSERS` keeps them to some of the browsers, separated by
commas, such as `RADIOLACK_BROWSERS=firefox` or `chromium,webkit`: CI runs
one job per browser.

On a computer without a display or a GPU, such as a server, run the last
command under `xvfb-run -a` (Debian and Ubuntu: `sudo apt install xvfb`):
headless Firefox then needs a display to draw with WebGL2.

Chromium draws WebGL2 through the system's EGL: on the GPU where there is
one, otherwise with Mesa's software renderer, llvmpipe (Debian and Ubuntu:
`sudo apt install libegl1 libegl-mesa0 libgl1-mesa-dri`), which draws the
interface about three times as fast as Chromium's own, SwiftShader. Without
them, Chromium falls back to SwiftShader. The tests' log gives each
browser's WebGL2 renderer as a page reads it, as their durations depend on
it (in WebKit, a page always reads Apple GPU).

Firefox plays audio only through a sound server, PipeWire or PulseAudio:
without one, as on a server, its audio test fails. PulseAudio with only a
null sink gives it a silent output (Debian and Ubuntu:
`sudo apt install pulseaudio`), and `pulseaudio --kill` stops it:

```bash
pulseaudio --start --exit-idle-time=-1 -n --load=module-native-protocol-unix --load=module-null-sink
```

`packaging/smoke_test.py` checks a Radiolack from the outside: it starts it
on the simulated band, in settings and data folders of its own and on a free port,
then checks that it listens on 127.0.0.1 only, refuses requests addressed to
other hosts and streams from other origins, serves the interface with its
Content-Security-Policy and every file the interface loads, streams the
spectrum, ends its update check without failing, starts with remote access
off, and stops on SIGTERM. After installing the Debian package, it checks
the installed `radiolack`; with `--check-updates`, its update check must
also reach the APT repository, which needs the network:

```bash
python3 packaging/smoke_test.py --check-updates
```

With `--remote`, it also turns remote access on for a few seconds, on an
ephemeral port of this computer's local network addresses, and checks it as
a phone would: the certificate, the pairing page, a wrong code and the right
one, the stream, and the port released once off. It then starts Radiolack
again with `--remote`, and checks that remote access is on at the addresses
printed, with the certificate whose fingerprint is printed, and that the
code printed pairs a device.

### Continuous integration

GitHub Actions runs these workflows (`.github/workflows/`), without secrets,
services or radio hardware:

- Tests: the tests above, against Radiolack installed with pip with its
  `satellites` extra and with `libfaad2`, for DRM's AAC, on Python 3.11
  and 3.15, for every push to `main` and every pull request.
- Interface: the type check and the browser tests, one job per browser,
  under Xvfb, with that silent output and Mesa's EGL, when the package, the
  tests or `pyproject.toml` change.
- Package: builds the Debian package twice and compares the builds, builds
  `radiolack-drm` for amd64 and arm64 twice in its container and compares
  those, and puts the three in an APT repository signed with a key made for
  the run; installs both with apt from that repository on Debian 12 and 13
  and Ubuntu 24.04 and 26.04, on amd64 and on arm64, checks that apt reads
  the source that `radiolack` adds, runs it there with
  `packaging/smoke_test.py`, whose update check reads the published APT
  repository with the source and key that the package adds, and which pairs
  a device with remote access on the container's network, checks that
  Radiolack loads `radiolack-drm`'s library and that it
  installs its service without enabling it, removes it, which keeps the
  source and its key and the service's enabling and state,
  then purges it, which removes them, and checks both with lintian; when the
  packages, the DRM component or the packaging change.
- Workflows: actionlint and zizmor check the workflows themselves when they
  change.
- Release: publishes each release (see
  [Versions and releases](#versions-and-releases)).

Each action is pinned to a commit, and Dependabot proposes updates once a
week, for versions out for a week or more (`.github/dependabot.yml`). The
workflows' token can only read the repository, except in the job that
publishes a release.

## Versions and releases

Versions have three numbers, X.Y.Z: the middle one grows with new features,
the last one with fixes. `src/radiolack/__init__.py` holds the version that
pip, `radiolack --version` and the Debian package read. Each release is an
annotated tag `vX.Y.Z` on `main`. Between two releases, `main` holds the
next version as a development version, such as 0.2.1.dev0 after 0.2.0: a
package built from it installs over the release, and the next release
installs over it.

To make a release, on a `main` without changes and at the commit of
`origin/main`:

```bash
python3 packaging/release.py 0.2.1
```

It commits the version, tags that commit `v0.2.1`, then commits the next
development version. It pushes nothing, and prints the command that
publishes the two commits and the tag together:

```bash
git push --atomic origin main v0.2.1
```

On GitHub, the tag starts the Release workflow. It checks that the tag is
annotated, is on `main` and names the version its commit holds, then runs
the Tests, Interface and Package workflows on that commit, without any
cache. Once they pass, its last job, in the repository's `release`
environment, publishes the packages that the Package workflow built and
checked, `radiolack` and `radiolack-drm` for amd64 and arm64, with their
checksums, on the tag's release page, and, while the repository is public,
an attestation of their builds. It never replaces a
release that exists. The package's Maintainer field is the repository's
`DEB_MAINTAINER` variable when set, else the owner's GitHub no-reply
address.

`v0.1.0` marks the previous Radiolack, the airband explorer, and `v0.2.0`
the rewrite's first release.

### APT repository

Radiolack's APT repository, which GitHub Pages serves, carries the releases,
so that apt installs each new one with the system's other updates. The
package adds it, as two configuration files: its source,
`/etc/apt/sources.list.d/radiolack.sources`, and its key,
`/etc/apt/keyrings/radiolack-archive-keyring.gpg`, against which apt checks
every index and package. The source names the repository's architectures,
`all` for `radiolack`, amd64 and arm64 for `radiolack-drm`: without them, as
in the source of Radiolack 0.3.0 and 0.4.0, `apt update` notes each time
that the repository has no index for the computer's architecture, on any
other architecture. Until the release that brought `radiolack-drm`, the
source named `all` alone: apt finds `radiolack-drm` once that release, whose
source names the three, is installed.
An upgrade replaces that source, unless you changed it: dpkg then asks
which one to keep. To stop using the repository, change `Enabled: yes`
to `Enabled: no` in the source: Radiolack then stops checking for updates
too. `sudo apt remove radiolack` keeps both
files, so that the source still checks out, and `sudo apt purge radiolack`
removes them. The key is the owner's:

```text
FD76 A620 CA60 3AD5 9DE3  62B1 6D45 6D30 0682 367A
```

Its primary key stays offline and only certifies; a subkey signs the
repository. apt refuses a signature by an expired key: a year before the
signing subkey expires, the tests fail and the command below warns. The
owner then extends its expiry with the primary key, puts the new public key
in `packaging/radiolack-archive-keyring.gpg`, and publishes a release with
it, which installations receive while the old expiry still holds.

The owner publishes each release in the repository once the Release
workflow has published it on GitHub, from a computer that holds the signing
subkey:

```bash
python3 packaging/publish_apt.py 0.3.0
```

The command fetches the repository from the `gh-pages` branch and checks its
signature with the package's key; downloads the release's packages, those
that its `SHA256SUMS` lists, and checks them against it; builds the packages
again from the release's tag, `radiolack-drm` in its container through
Podman, and checks that both builds are identical, byte for byte, so that
the key signs only what the tagged source makes; adds the packages to the
repository, GnuPG asking for the key's passphrase; and checks the new
signatures with the package's key. It then shows the commit it made on
`gh-pages` and pushes it once the owner agrees: nothing reaches GitHub
before. GitHub Pages publishes the branch as it is (Settings > Pages: deploy
from the `gh-pages` branch, at its root). The command needs Python, git,
dpkg-deb and GnuPG, and a dpkg-deb that builds the same package as the
Release workflow's, as Debian 12's does; for a release with `radiolack-drm`,
Podman (`sudo apt install podman`), which runs the container without root
and fetches its image and Debian's tools.

`packaging/apt_repository.py` builds the repository. It adds the packages
it is given to the repository's pool, writes the index of every package
there and signs it with the owner's GnuPG key, which asks for the key's
passphrase as usual:

```bash
python3 packaging/apt_repository.py --key FINGERPRINT REPOSITORY radiolack_0.2.1_all.deb
```

The repository has one suite, `stable`, and one component, `main`, with
an index for each architecture, `all` for `radiolack` and amd64 and arm64
for `radiolack-drm`, empty while it lists nothing. Before it signs, the tool checks
that the repository's index carries the key's signature and lists exactly
the packages in the pool: the key signs only what it signed before, and the
packages it is given. A published version never changes. Without packages,
the command signs the repository again, as it must with a new signing
subkey before the old one expires. It needs Python, dpkg-deb and GnuPG (gpg
and gpgv).

## Logo

Radiolack's logo is the Peak, a signal's trace that rises from a flat floor
to a sharp peak, and the name in Saira Italic (Copyright 2020 The Saira
Project Authors, SIL Open Font License 1.1), drawn as outlines: no font
ships with Radiolack or loads in its interface. The icons show the Peak in
the VFO's blue on the screens' black: the favicon, the Home Screen icon of
an iPhone or iPad, the menu entry's and the window's icon, and the social
preview. Beside the name, the logo takes the text's colour: on the pairing
page and at the top of this README, in GitHub's light or dark theme. The
interface names Radiolack in its window's title alone, which leaves the
frequency its room on a narrow screen.

`packaging/identity.py` draws them all from the font, which stays out of
the repository: its docstring names the file to download and the
programs it needs (fontTools, Inkscape and ImageMagick).
`tests/test_identity.py` checks that the copies agree. GitHub shows
`docs/identity/social-preview.png` where the repository's link is shared,
once the repository's owner uploads it in Settings > General > Social
preview.

## Documentation

- [docs/design/scoping.md](docs/design/scoping.md): purpose, decisions,
  architecture, milestones, spikes and open questions.
- [docs/design/coverage-and-precision.md](docs/design/coverage-and-precision.md):
  the design of the next milestone, shortwave, tuning to the hertz and the
  band plan from 0 Hz to 10.5 GHz, with its limits.
- [docs/design/later-milestones.md](docs/design/later-milestones.md): the
  milestones after it, up to the public release.
- [docs/design/protocol.md](docs/design/protocol.md): the stream between the
  engine and the interface.
- [docs/design/band-plan.md](docs/design/band-plan.md): the band plan's
  scope, sources and file format.
- [docs/design/ui-mockup.html](docs/design/ui-mockup.html): the validated
  visual reference, with simulated data; it opens directly in a browser.
  The menu has since replaced its toolbar and panels.
- [docs/design/lessons.md](docs/design/lessons.md): what the rewrite reuses
  from the airband explorer.

## Previous version

The first milestone replaced the previous Radiolack, a Gqrx-driven explorer
of the VHF airband, on `main`. Its code stays in the history under the tag
`v0.1.0` (`git checkout v0.1.0`), and its personal data in `data/` stays
untouched (see [data/README.md](data/README.md)).

## Project layout

```text
src/radiolack/
  cli.py        command line
  allocator.py  glibc's allocator, set to keep the memory that the
                processing frees at every block
  server.py     local web server (aiohttp): interface files, the stream and
                the recordings' downloads, and remote access's HTTPS
                listener
  engine.py     holds the radios and what they share with the
                interfaces: the bookmarks, the band plan, the
                observations, the kept scans, the preferences, the update
                check's findings and remote access's state; saves the
                settings and the observations
  radio.py      one receiver's radio: reads its source, removes its DC
                offset, shares spectrum frames, the demodulation
                settings, the signals found and the recording state,
                sends audio and the fine spectrum to those that ask, and
                records the audio and the receiver's raw I/Q
  recordings.py the audio's WAV files, the raw I/Q's SigMF files and the
                plugins' saved journals, each recording written by a thread
                of its own, their folder and its list
  scanners.py   detection: the signals in the receiver's span, their list
                and the ignored frequencies; the memory scan, its windows
                and its visits; the range scan's windows, passes and
                listening, and its turns among a window's signals
  bandplan.py   the band plan's modes and channels, as the engine reads
                them for the range scan and the lists of signals
  observations.py
                the channels where signals were found, for the History
  keptscans.py  the range scans kept under their names, with the channels
                each found
  remote.py     remote access: access code, paired devices and their
                interface settings, local authority and certificates,
                addresses to listen on
  store.py      settings, bookmarks, observations, kept scans and remote
                access files
  bookmarks.py  bookmarks, their categories and their checks
  preferences.py
                the interfaces' own settings and their checks
  demod.py      one VFO: channel level, squelch and the audio of each mode
  dsp.py        FIR filter design and FFT filters that shift and resample
  fine.py       the fine spectrum of the VFO's channel, for the deep zoom
  rtldevices.py the RTL-SDR receivers plugged in, read from sysfs without
                opening them, with librtlsdr's table of their USB IDs
                (GPL-2.0-or-later)
  rtltcp.py     RTL-SDR receivers through rtl_tcp, run by Radiolack or by you,
                an R820T's or R828D's grid, and their raw samples for an I/Q
                recording
  soapy.py      receivers through SoapySDR: device arguments, what the
                device offers, its gain stages, sockets, settings and
                antenna power, the reading thread and its buffer, and the
                raw samples for an I/Q recording
  soapysearch.py
                the search for SoapySDR devices, one listed driver at a
                time, for the Receivers menu
  r82xx.py      rtl-sdr's two computations of an R820T's PLL, ported from
                rtl-sdr (GPL-2.0-or-later), and the tuner's grid
  converter.py  a converter in front of a receiver: frequencies on the air
                and for the receiver
  correction.py the frequency correction in hundredths of ppm, split between
                the receiver and Radiolack
  carrier.py    the measure of a carrier, to a tenth of a hertz, for the
                calibration
  sources.py    opens each kind of source, for the device list and at start
  spectrum.py   display FFT, and the noise level around the VFO
  synthetic.py  simulated 2 m band
  updates.py    update check: asks the APT repository for a newer version
  drmlib.py     DRM's compiled component, radiolack-drm's library: found,
                loaded and checked
  drm/          DRM's channel decoder: the OFDM symbols found and
                followed, the channel's estimate, the FAC, SDC and MSC
                decoded, the Viterbi decoder compiled in radiolack-drm;
                and its audio: AAC through libfaad2, xHE-AAC through
                FFmpeg 7.1 or later, the text message; the data
                applications' packets and data groups, Journaline's
                pages and the slideshow's MOT images; and the VFO's DRM mode, the decoder in a thread of
                its own, its audio at 32 kHz and its state
  satellites.py the satellites: the shipped file's and yours, their
                checks and limits
  elements.py   the satellites' orbital elements: OMM in JSON and XML and
                two-line elements read, and the latest of each kept
  orbits.py     SGP4 through python3-sgp4, a satellite seen from the
                antenna, its Doppler and its passes
  celestrak.py  the orbital elements from CelesTrak, an option
  sky.py        what the radios share of the satellites, and Follow's
                Doppler
  tiles.py      the maps' backgrounds: their choice and checks, the tiles
                fetched from their server and kept in a cache on disk, and
                those read from an MBTiles file
  report.py     problem reports: the latest warnings and errors, kept in
                memory, and GitHub's page for a new issue
  window.py     desktop window (GTK 3 and WebKitGTK), which saves downloads
                and opens GitHub's page for a new issue in the web browser
  plugins/      the plugins: core.py declares and runs one, host.py keeps
                a radio's, mode_s.py finds Mode S frames, adsb.py reads
                ADS-B's aircraft from them, afsk.py and ax25.py find
                AX.25 frames in AFSK, aprs.py reads APRS's stations
                from them, satellites.py predicts the satellites' passes
  web/          interface: ES modules served as they are, no build step
drm/            the C source of radiolack-drm's library, DRM's compiled
                component
tests/          tests without hardware
tools/          measure_pll.py: measures how well Radiolack labels an
                R820T's samples; measure_listening.py: the cost of each
                listening tool; measure_rates.py: the sample rates the
                engine holds; check_search.py: whether a SoapySDR search
                stays off the network; measure_reader.py: whether a
                Python thread reads a SoapySDR receiver without losing
                samples; measure_radios.py: several radios in one
                Radiolack; measure_plugins.py: the plugins' decoders;
                measure_drm.py: DRM's channel decoder and audio on
                recordings;
                watch_plugin.py: a plugin's results in a terminal;
                build_map.py: the map's files from Natural Earth;
                run from a checkout
docs/design/    design documents
docs/identity/  the logo for this README and the social preview
packaging/      Debian packages (build scripts, radiolack-drm's in its
                pinned container, manual page, menu entry,
                icon, systemd service, licence notice, APT source and
                key), its smoke test, the release script, the APT
                repository's tools and the logo's generator
.github/        GitHub Actions workflows, their settings and Dependabot's
jsconfig.json   settings of the interface's type check
LICENSE         GNU General Public License, version 3
```

## Legal notice

**Licence.** Radiolack is free software, copyright 2026 OGD09. You may run it
for any purpose, study it, share it and modify it under the terms of the GNU
General Public License, version 3 or, at your option, any later version. If
you distribute Radiolack or a modified version of it, you must do so under
the same licence and make its source code available. This notice explains
the licence and your responsibilities: it adds no condition to the licence,
which prevails over it. [Read the licence](LICENSE).

**No warranty.** Radiolack is provided "as is", without warranty of any
kind, express or implied, including the warranties of merchantability,
fitness for a particular purpose, accuracy and non-infringement. The author
does not warrant that it works without errors or interruption, or that what
it shows, plays, records, decodes or calculates is accurate or complete:
frequencies, levels, measurements, audio, detected signals, decoded messages
and positions, the maps, the History and calculations may be wrong. Do not
rely on it where an error could harm people or property, such as for safety
of life, distress or emergency communications, or navigation.

**Limitation of liability.** To the fullest extent permitted by applicable
law, the author and the contributors are not liable for any damage arising
from the use of Radiolack or from the inability to use it, whether direct,
indirect, incidental, special or consequential, including loss of data or
recordings, damage to equipment or property, interference, fines,
penalties, legal costs and claims by third parties, even if advised of the
possibility of such damage.

**Your responsibility.** Radio is regulated differently from one country to
another, and sometimes within a country. You alone are responsible for
making sure that the way you install and use Radiolack, your receiver, your
antennas and any other equipment complies with every law and regulation
that applies to you, including those on:

- the use of radio frequencies and radio equipment, to receive or to
  transmit, and the licences, certificates, call signs and conditions that
  some uses require, such as the frequencies, power, modes and
  identification allowed;
- the reception of some services, which some countries restrict or forbid;
- the secrecy of communications: intercepting communications not intended
  for the general public, or recording, using, publishing or disclosing
  their content, or even their existence;
- privacy and personal data;
- harmful interference to other users of the radio spectrum.

Where the law forbids something, do not do it with Radiolack. The author
does not encourage or endorse any unlawful use.

**Guidance, not a reference.** The band plans, the modes and steps they
suggest, the antenna lengths and every other piece of guidance in Radiolack
may be incomplete, outdated or wrong where you are: the band plans are a
guide written from regional and national documents, which change. They are
not legal references. The frequency allocation tables, licence conditions
and regulations of your country, and its radio authority, are.

**Equipment and safety.** Installing and using antennas and radio equipment
can be dangerous. Keep antennas and masts well away from power lines,
protect your installation against lightning, follow the instructions of
your equipment's makers and the local rules on installations and, wherever
equipment transmits, the limits on exposure to radio-frequency fields.

**Transmission.** Radiolack does not transmit: any transmit function it
shows is greyed and disabled. Should a later version enable one, you alone
will be responsible for holding the licence that it requires, for
transmitting only on the frequencies, at the power and in the modes that
your licence allows, for identifying your station, for filtering your
transmitter's harmonics and spurious emissions, and for any harmful
interference that you cause.

**Other people's communications and data.** What you receive, decode, record
or keep, such as recordings, the plugins' results and journals, and the
History, may contain other people's communications, voices, call signs,
positions or personal data. You are responsible for keeping, using, sharing
and deleting them lawfully. If you pass any of it on to other programs or to
networks that publish it, such as flight-tracking or APRS networks, you are
also responsible for doing so under their terms.

**Remote access.** You choose the devices you let in, and you are
responsible for what is done through them. Keep the access code to
yourself, and reach Radiolack from outside your local network only through
a private network that you control, such as your own VPN.

**Privacy.** Radiolack has no telemetry and no account. It connects only to
your receiver, to the devices you let in, for its update check, which you
can turn off, to its APT repository and, for the maps' online backgrounds,
if you choose one, to OpenStreetMap's, EOX's or another tile server, which then
learns this computer's address and the places the maps show, under its own
terms. If you turn on CelesTrak's orbital elements, it also connects to
CelesTrak, at most once a day while the satellites' plugin runs, which then
learns this computer's address and the satellites you list. Links to GitHub
open in your web browser, where GitHub's terms and privacy statement apply. A problem report leaves only if you send it
yourself. Your settings, bookmarks, History, recordings and journals stay on
the computer that runs Radiolack, unless you download them.

**Third parties.** Radiolack is not affiliated with, or endorsed by, the
makers of the receivers and software it works with, radio authorities,
amateur radio organisations, map and data providers such as OpenStreetMap,
EOX, the Copernicus programme or CelesTrak, or GitHub. Names such as
RTL-SDR, SoapySDR, Debian, Ubuntu, OpenStreetMap, EOX, Copernicus, CelesTrak
and GitHub belong to their owners.

**Your rights.** Some countries do not allow some of the exclusions and
limitations above, or give rights that cannot be waived, to consumers in
particular. There, they apply only as far as the law allows, and nothing in
this notice limits those rights. If a court holds part of this notice
unenforceable, the rest still applies.

## Licence

Copyright 2026 OGD09

Radiolack is free software: you can redistribute it and/or modify it under
the terms of the GNU General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later
version.

Radiolack is distributed in the hope that it will be useful, but WITHOUT ANY
WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR
A PARTICULAR PURPOSE. See the GNU General Public License, in
[LICENSE](LICENSE), for more details.
